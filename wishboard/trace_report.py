"""Human-readable, deterministic companion to exports/TraceWidths.json."""
from .checks import require
from .project import read, dump
from .widths import analyze, metrics

FILES = {"widths": "exports/TraceWidths.json", "widths_md": "exports/TraceWidths.md"}


def fmt(v):
    return "余量不足" if v is None else f"{v:.6g}"


def markdown(report):
    c = report["config"]
    stage = "EDA 走线回读复算" if report["stage"] == "readback" else "布线预估"
    lines = ["# WishBoard 线宽设计依据", "", f"**{stage}** · {len(report['nets'])} 个网络 · "
             f"{len(report['issues'])} 项冲突", "",
             f"成品外层铜厚 {c['copper_um']:g} µm，环境 {c['ambient_c']:g} °C，允许温升 {c['rise_c']:g} °C，"
             f"每网默认压降 {c['drop_mv']:g} mV，电流余量 {c['margin_pct']:g}%。",
             "", "## 走线一览", "",
             "| 网络 | 设计电流 mA | 总铜长 mm | 线宽 mil | 最大压降 mV | 限值 mV | 最差端点或保守路径 |",
             "| --- | ---: | ---: | ---: | ---: | ---: | --- |"]
    for n in report["nets"]:
        w = " / ".join(map(str, n["widths_mil"]))
        lines.append(f"| {n['net']} | {fmt(n['current_ma'])} | {fmt(n['length_mm'])} | {w} | "
                     f"{fmt(n['drop_mv'])} | {fmt(n['target_mv'])} | {n['worst']} |")
    lines.extend(["", *["> " + i for i in report["issues"]], "", "## 器件与功耗预算", "",
                  f"J1 输入 {fmt(report['input_ma'])} mA，U2 输出 {fmt(report['output_ma'])} mA。"
                  f"输出以 {report['limit_ma']} mA 作为初筛上限，板上散热能力需另行评估。",
                  "", "电容稳态负载按零计算。上拉同时拉低，LED 串联支路只计一次。"
                  "外部驱动的 RX 与 SWCLK 不从本板重复取电。器件预算先求和，再统一计入一次余量。",
                  "", "| 位号或接口 | 电源 | 取值 mA | 含余量 mA | 取值类型 | 依据与适用条件 |",
                  "| --- | --- | ---: | ---: | --- | --- |"])
    for p in report["loads"]:
        title = f"{p['ref']} · {p['part']}"
        if p["url"]:
            title = f"[{title}]({p['url']})"
        lines.append(f"| {title} | {p['rail']} | {fmt(p['nominal_ma'])} | {fmt(p['design_ma'])} | "
                     f"{p['kind']} | {p['source']} |")
    lines += ["", "## 计算方法", "",
              "- 外层温升按 IPC-2221 经验式估算。截面积 A = (I / (0.048 × ΔT^0.44))^(1/0.725)，"
              "I 取 A，截面积取 mil²，再除以铜厚（mil）得到热约束线宽。",
              f"- 铜电阻率 ρ = 1.7241 × 10⁻⁸ × [1 + 0.0039 × (环境温度 + 允许温升 − 20)] Ω·m，"
              f"本次为 {fmt(report['rho_nohm_m'])} nΩ·m。",
              "- R = ρL / (wt)，各尺寸统一为米。每个端点的压降为沿途各段 I × R 之和。"
              "下表的压降线宽是其余线段保持所选宽度时，该段满足所有端点所需的最小宽度。",
              "- 从布线下限和热约束较大值向上取整，按每增加 1 mil 能减少的压降逐步加宽，"
              "复查所有路径后去除冗余。固定布线通道或锁定原线无法满足时拦截。",
              "- 1 mil = 0.0254 mm。表中小数为显示值。总铜长只用于统计，支路电压降按下列路径计算。",
              "", *["- " + x for x in report["notes"]], "", "## 逐网校核"]
    for n in report["nets"]:
        lines += ["", f"### {n['net']}", "", n["note"], "", "连接引脚为 " + "、".join(n["pins"]) + "。", ""]
        if "readback" in n:
            lines += ["EDA 实际走线为 " + "，".join(f"{p['width_mil']} mil × {fmt(p['length_mm'])} mm"
                     for p in n["readback"]) + "。", ""]
        lines += ["| 区段 | 电流 mA | 长度 mm | 温升要求 mil | 压降要求 mil | 布线范围 mil | 采用 mil / mm | 决定因素 |",
                  "| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |"]
        for s in n["sections"]:
            lines.append(f"| {s['label']} | {fmt(s['current_ma'])} | {fmt(s['length_mm'])} | "
                         f"{fmt(s['thermal_mil'])} | {fmt(s['drop_mil'])} | {s['floor_mil']}–{s['cap_mil']} | "
                         f"{s['width_mil']} / {fmt(s['width_mm'])} | {s['reason']} |")
        lines += ["", "各路径按 mA × mΩ ÷ 1000 累加。", ""]
        for p in n["paths"]:
            expr = " + ".join(f"{fmt(x['current_ma'])} × {fmt(x['resistance_mohm'])}" for x in p["legs"])
            lines.append(f"- {p['to']}　({expr}) ÷ 1000 ≈ {fmt(p['drop_mv'])} mV")
    lines += ["", "## 参考资料", ""] + [f"- [{name}]({url})" for name, url in report["sources"]]
    return "\n".join(lines) + "\n"


def export(root, design, board):
    report = analyze(design, board, readback=True)
    require(not report["issues"], " ".join(report["issues"]))
    dump(root/FILES["widths"], report)
    (root/FILES["widths_md"]).write_text(markdown(report), encoding="utf-8", newline="\n")
    return metrics(report)


def verify(root, design, board):
    result = analyze(design, board, readback=True)
    require(not result["issues"] and result == read(root/FILES["widths"]), "逐网线宽、电流或压降复算不符。")
    require(markdown(result) == (root/FILES["widths_md"]).read_text("utf-8"), "线宽设计依据与回读结果不符。")
    return metrics(result)
