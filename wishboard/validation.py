"""Re-check a self-contained result without relying on installed EDA software."""
import struct
from pathlib import Path
from zipfile import BadZipFile

from .audit import check_exports, check_copper, check_routes, compare
from .board import circuit
from .checks import check_board, check_drc, check_sheet, require
from .legend import compare_plots, plot_signatures
from .planner import validate_spec, signature
from .project import read, filemap, index_of, check_links
from . import trace_report

FILES = {
    "schematic": "exports/Schematic.png", "svg": "exports/Schematic.svg",
    "pcb": "exports/PCB.png", "bom": "exports/BOM.tsv", "pickplace": "exports/PickPlace.tsv",
    "gerber": "exports/Gerber.zip", "ipc": "exports/Test.ipc", "board": "exports/Board.json",
    "netlist": "exports/Netlist.json", "report": "report.json",
    "model": "evidence/model.json", "drc": "evidence/drc.json",
    "format": "evidence/format.json",
}


def run_checks(root, spec, source_id=None):
    design = circuit(spec)
    board = read(root / FILES["board"])
    require(board["spec"] == spec and all(design[k] == board[k] for k in ("width", "height")),
            "PCB 回读与设计规格不一致")
    sheet = read(root / FILES["netlist"])
    result = {"schematic": check_sheet(design, sheet), "pcb": check_board(design, board),
              "rules": check_drc(read(root / FILES["drc"])), "routing": check_copper(board)}
    require(result["schematic"]["pins"] == result["pcb"]["pads"], "符号和封装引脚总数不符")
    check_routes(board, design)
    if (root/trace_report.FILES["widths"]).exists():
        result["trace"] = trace_report.verify(root, design, board)
    try:
        result["manufacture"] = check_exports(root / "exports", design, board)
        legend = root/"evidence/legend-before.json"
        if legend.exists():
            result["legend"] = compare_plots(read(legend),plot_signatures(root/FILES["gerber"]))
    except BadZipFile as exc:
        raise ValueError("无效的 Gerber 文件") from exc
    fmt = read(root / FILES["format"])
    require(all(any(p.endswith(ext) for p in fmt) for ext in (".epcb2", ".esch2")) and
            all(v["ok"] and v["summary"]["error"] == 0 for v in fmt.values()), "缺少有效的工程格式校验")
    result["format"] = {k:sum(v["summary"][k] for v in fmt.values()) for k in ("error", "warning", "info")}
    for kind in ("pcb", "schematic"):
        head = (root / FILES[kind]).read_bytes()[:24]
        require(len(head) == 24 and head[:8] == b"\x89PNG\r\n\x1a\n" and
                min(struct.unpack(">II", head[16:])) > 100, "工程截图缺失或无效")
    require("<svg" in (root / FILES["svg"]).read_text("utf-8")[:2000], "原理图 SVG 无效")
    if source_id:
        before = read(root / "evidence/before.json")
        validate_spec(before["spec"])
        check_board(circuit(before["spec"]), before)
        check_copper(before)
        if "routing" in spec or "routing" in before["spec"]:
            from .widths import analyze
            baseline = analyze(circuit(before["spec"]), before, readback=True)
            require(spec.get("width_locks") == baseline["widths_mil"], "改版锁定宽度与原板回读不符。")
        require(before["spec"]["size_mm"] == spec["size_mm"], "原始板框发生变化")
        result["revision"] = compare(before, board)
        require(result["revision"]["added_refs"], "改版缺少新增元件")
    else:
        require("width_locks" not in spec, "新建工程不能指定原板锁定线宽。")
    return result


def verify_output(source):
    name = Path(source).expanduser().resolve()
    root = name if name.is_dir() else name.parents[2] if name.suffix.lower() == ".eprj3" and len(name.parents)>2 else name
    require((root / "manifest.json").is_file(), "找不到 manifest.json，请选择完整的 WishBoard 输出目录。")
    size = 0
    for path in root.rglob("*"):
        require(not path.is_symlink() and not getattr(path, "is_junction", lambda: False)()
                and path.resolve().is_relative_to(root), "输出含链接或外部路径，不能直接复核。")
        if path.is_file():
            size += path.stat().st_size
            require(size <= 256 * 1024**2, "结果目录超过 256 MB，请核对所选目录。")
    manifest = read(root / "manifest.json")
    require(manifest.get("schema") in ("wishboard/1", "wishboard/2") and manifest.get("fingerprint") == signature(manifest),
            "工程清单无效或有变化，请使用完整的原始输出。")
    inventory = filemap(root)
    inventory.pop("manifest.json")
    files = FILES.copy()
    if manifest["schema"] == "wishboard/2":
        files.update(trace_report.FILES)
    else:
        require("routing" not in manifest["spec"] and "width_locks" not in manifest["spec"]
                and not set(trace_report.FILES.values()).intersection(inventory), "旧版工程不能携带新版线宽约束。")
    require(set(files.values()).issubset(inventory), "缺少检查所需的输出文件")
    modified = sorted(k for k in set(inventory).union(manifest["files"]) if inventory.get(k) != manifest["files"].get(k))
    require(not modified, f"输出文件已变动，请使用未经修改的副本。变化项 {modified[:4]}")
    indices = list((root / "project").rglob("*.eprj3"))
    require(len(indices) == 1 and indices[0].parent.parent == root/"project", "缺少唯一的 .eprj3 工程索引")
    project = index_of(indices[0].parent)
    require(project.relative_to(root).as_posix() == manifest["project"] and name in (root, project),
            "工程索引与清单不匹配")
    require(read(project).get("content") == "WishBoard / STM32 sensor node", "工程标识不符")
    check_links(project)
    require(all(len(list(project.parent.rglob("*"+ext))) == 1 for ext in (".epcb2",".esch2")), "工程页数不符")
    validate_spec(manifest["spec"])
    checks = run_checks(root, manifest["spec"], manifest.get("source_id"))
    report = read(root / FILES["report"])
    evidence = read(root / FILES["model"])
    require(report["checks"] == checks == manifest["checks"] and report["spec"] == manifest["spec"],
            "复核数据与初次生成报告不符")
    require(all(evidence[k] == manifest[k] for k in ("wish","model","decision")), "解析记录与清单不符")
    return dict(ok=True, output=str(root), project=str(project), checks=checks,
                files={k:str(root / path) for k,path in files.items()},
                message="文件完整性、设计规格、回读网络、布线和制造数据复核通过。")
