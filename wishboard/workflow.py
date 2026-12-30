"""An isolated editor session, one-way exports, and a manifest written last."""
import base64
from contextlib import contextmanager
from pathlib import Path
import shutil
import tempfile
import threading
import time
import uuid

from .audit import check_copper, compare, check_exports
from .board import circuit
from .checks import check_sheet, check_board, check_drc, require
from .editor import EdaTimeout, call, execute
from .legend import compare_plots, plot_signatures, simplify_staged_legend
from .planner import signature
from .project import dump, read, digest, filemap, index_of, publishable_copy, validate_format
from .trunks import plan_copper
from . import trace_report
from .widths import analyze
from .validation import run_checks, verify_output

_lock = threading.Lock()
EXPORTS = {"schematic": {"Schematic.png", "Schematic.svg"}, "viewport": {"PCB.png"},
           "manufacture": {"BOM.tsv", "PickPlace.tsv", "Gerber.zip", "Test.ipc"}}


@contextmanager
def _session(index=None):
    args = ("--path", str(index.resolve())) if index is not None else ()
    handle = call("open", "--headless", *args, timeout=150)
    sid = handle["sessionId"]
    try:
        require(sid and handle.get("headless"), "不能确认专用的无界面会话")
        state = call("doctor")
        require(all(state.get(k) for k in ("connected", "versionMatch", "resultChannel")), "EDA CLI 状态不完整")
        yield sid, state["bridgeVersion"]
    finally:
        # Never close a session discovered via 'session list', or any user window.
        if sid and handle.get("headless"):
            call("session", "close", "--session", sid, "--destroy")


def _read_context(sid, blank):
    # Only context.js is read-only. A late response cannot write a second project.
    deadline = time.monotonic() + 140
    probe, retried = True, False
    while True:
        try:
            if probe:
                execute(sid, "context.js", {"probe":True}, timeout=45)
                probe = False
            ctx = execute(sid, "context.js", {"blank":blank}, timeout=75)
            if blank or ctx.get("project"):
                return ctx
        except EdaTimeout:
            if retried:
                raise
            retried = True
        require(time.monotonic() < deadline, "专业版未能加载工程副本，请检查客户端的登录与工程打开状态。")
        time.sleep(.5)


def _open(sid, name, index):
    ctx = _read_context(sid, index is None)
    if index is None:
        require(not ctx.get("project"), "编辑器没有提供空白会话，已停止新建。")
        ctx = execute(sid, "create.js", {"name":name})
        parent = Path(ctx["project"]["teamUuid"]).resolve()
        require(parent in [Path(p).resolve() for p in ctx["roots"]], "EDA 工程路径未通过检查")
        index = index_of(parent / name)
    require(ctx["project"]["friendlyName"].lower() == name.lower(), "编辑器未打开指定的工作副本")
    b = ctx["boards"][0]
    page = b["schematic"]["page"][0]
    return index, dict(projectId=ctx["project"]["uuid"], page=page["uuid"], pcb=b["pcb"]["uuid"],
                       schematic=b["schematic"]["uuid"], pageName=page["name"], schematicName=b["schematic"]["name"])


def _sheet_excerpt(sheet):
    parts = {}
    for uid, row in sheet["netlist"]["components"].items():
        props = {k:row["props"][k] for k in ("Designator","Supplier Part","Footprint","Symbol")}
        pins = {k:{"net":v.get("net")} for k,v in row["pinInfoMap"].items()}
        parts[uid] = {"props":props,"pinInfoMap":pins}
    return {"drc":sheet["drc"],"netlist":{"components":parts}}


def _export(sid, context, folder, kind):
    batch = execute(sid, "export.js", dict(context,kind=kind), timeout=180)
    require(set(batch) == EXPORTS[kind], "原生导出文件不全")
    for name, value in batch.items():
        (folder/name).write_bytes(base64.b64decode(value,validate=True))


def _check_final_legend(index, root, design, board, version, log):
    """Re-export the exact staged project; compare drawings before accepting it."""
    exp = root/"exports"
    before = plot_signatures(exp/"Gerber.zip")
    log("重开丝印调整后的副本，复查网络、走线、DRC 和光绘图层")
    with tempfile.TemporaryDirectory(prefix="wishboard-legend-") as temp:
        copy = Path(temp)/index.parent.name
        shutil.copytree(index.parent,copy)
        require(filemap(copy) == filemap(index.parent), "待复核副本不完整")
        trial = index_of(copy)
        with _session(trial) as (sid, live_version):
            require(live_version == version, "编辑器版本发生变化，请重新生成")
            _, context = _open(sid, copy.name, trial)
            sheet = execute(sid,"schematic.js",context)
            check_sheet(design,sheet)
            require(_sheet_excerpt(sheet) == read(exp/"Netlist.json"), "丝印调整后原理图网络发生变化")
            live = execute(sid,"readboard.js",context)
            check_board(design,live)
            compare(board,live)
            compare(live,board)
            drc = execute(sid,"drc.js",context,timeout=180)
            check_drc(drc)
            dump(root/"evidence/drc.json",drc)
            live.update(width=design["width"],height=design["height"],spec=board["spec"])
            dump(exp/"Board.json", live)
            _export(sid,context,exp,"viewport")
            _export(sid,context,exp,"manufacture")
    compare_plots(before,plot_signatures(exp/"Gerber.zip"))
    dump(root/"evidence/legend-before.json",before)
    log("已清理 U4 的重复小字，文档层保留标注，其余制板图层及钻孔检查通过")


def _generate(preview, root, work, log):
    source = Path(preview["source"]) if preview["source"] else None
    design = circuit(preview["spec"])
    exp, evidence = root/"exports", root/"evidence"
    exp.mkdir()
    evidence.mkdir()
    dump(evidence/"model.json", {k:preview[k] for k in ("model","wish","evidence","decision")})
    name = "WishBoard-" + uuid.uuid4().hex[:12]
    original, index, old = None, None, set()
    if source:
        log("复制已复核的源工程，原文件保持只读")
        original = read(source/"exports/Board.json")
        dump(evidence/"before.json", original)
        old = {c["ref"] for c in original["components"]}
        index = publishable_copy(source / read(source/"manifest.json")["project"], work, name)
    log("启动嘉立创 EDA 独立会话，核对版本和半离线模式")
    with _session(index) as (sid, version):
        index, context = _open(sid, name, index)
        data = dict(design, **context, initial=not source)

        def stage(script, **kw):
            return execute(sid, script+".js", dict(data, **kw), timeout=180)

        if original:
            before_design = circuit(original["spec"])
            opened = stage("readboard")
            check_board(before_design, opened)
            compare(original, opened)
            compare(opened, original)
            check_sheet(before_design, stage("schematic"))
            data.update(parts=[p for p in design["parts"] if p["ref"] not in old], notes=[])
        log(f"查找并核对 {len(data['parts'])} 个器件的立创料号、符号和封装")
        data.update(stage("insert"))
        # Library ownership IDs may match the local profile in half-offline mode.
        allowed = ("name", "model", "package", "footprint", "symbol", "pinNames")
        devices = {code:{k:item[k] for k in allowed if k in item} for code,item in data["devices"].items()}
        dump(evidence/"devices.json",devices)
        stage("names")
        log("按功能区连接原理图，复核各引脚网络和未连接标记")
        stage("connect")
        stage("frames")
        sheet = stage("schematic")
        check_sheet(design, sheet)
        dump(exp/"Netlist.json", _sheet_excerpt(sheet))
        _export(sid,context,exp,"schematic")

        log("导入 PCB，检查器件位置、接口锁定、板框和四个安装孔")
        stage("place")
        placed = stage("readboard")
        check_board(design, placed)
        stage("silk")
        log("按供电、总线和调试接口分区布线，底层保留给地平面")
        sizing = analyze(design, placed)
        require(sizing == preview["trace"], "实际布局与预览的线宽计算不一致，已停止布线。")
        log(f"复算 {len(sizing['nets'])} 个网络，U2 输出设计电流 {sizing['output_ma']:.3f} mA，"
            f"成品铜厚 {sizing['config']['copper_um']:g} µm")
        tracks = plan_copper(placed, design, old, analysis=sizing)
        stage("copper", **tracks)
        stage("reopen")
        log("重新打开 PCB，执行原生 DRC 并查询全部飞线")
        drc = stage("drc")
        dump(evidence/"drc.json", drc)
        check_drc(drc)
        board = stage("readboard")
        board.update(width=design["width"], height=design["height"], spec=preview["spec"])
        dump(exp/"Board.json", board)
        check_board(design, board)
        stats = check_copper(board)
        log(f"走线 {stats['length_mm']} mm，{stats['segments']} 段，{stats['vias']} 个地过孔，零飞线")
        if original:
            delta = compare(original, board)
            log(f"旧版 {len(old)} 个器件和 {delta['preserved']['lines']} 段走线已保留")
        log("导出并比对光绘、钻孔、物料、贴片坐标及 IPC 引脚网络")
        _export(sid,context,exp,"viewport")
        _export(sid,context,exp,"manufacture")
        check_exports(exp, design, board)
    log("移除账户标识，调用专业版校验工程文件格式")
    title = "WishBoard-" + "-".join(preview["spec"]["modules"])
    final = publishable_copy(index, root/"project", title)
    changed = "VEML7700" in preview["spec"]["modules"] and simplify_staged_legend(final)
    dump(evidence/"format.json", validate_format(final))
    if changed:
        _check_final_legend(final, root, design, board, version, log)
    widths = trace_report.export(root, design, read(exp/"Board.json"))
    log(f"实际铜线逐段复核通过，{widths['worst_net']} 最不利压降 {widths['drop_mv']:.4g} mV"
        f"（限值 {widths['target_mv']:g} mV）")
    checks = run_checks(root, preview["spec"], preview["source_id"])
    if source:
        verify_output(source)
        require(digest(source/"manifest.json") == preview["source_id"], "源工程在生成过程中发生变化。")
    report = {"editor":version, "spec":preview["spec"], "checks":checks,
              "status":"eda_verified", "hardware_tested":False}
    dump(root/"report.json",report)
    manifest = {k:preview[k] for k in ("spec","wish","model","decision","changes","source_id")}
    manifest.update(schema="wishboard/2",editor=version,project=final.relative_to(root).as_posix(),
                    checks=checks,files=filemap(root))
    manifest["fingerprint"] = signature(manifest)
    dump(root/"manifest.json",manifest)
    return verify_output(root)


def run(preview, target, log):
    if not _lock.acquire(blocking=False):
        raise RuntimeError("已有工程正在生成。请等本次运行完成。")
    try:
        target.mkdir(parents=True, exist_ok=True)
        require(not any(target.iterdir()), "目标已被其他任务占用。")
        with tempfile.TemporaryDirectory(prefix="wishboard-",dir=target.parent) as private:
            result = _generate(preview, target, Path(private), log)
        log("离线复核通过，可查看工程、制造文件和报告")
        return result
    finally:
        _lock.release()
