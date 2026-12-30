"""Trace sizing for WishBoard's routed reference design, in mil, mm, mA and mV."""
from collections import defaultdict
from math import ceil, dist, isclose

from .board import CLK, DIO, G, RST, RX, SCL, SDA, TX, V, VIN
from .checks import require
from .electrical import (NETS, REGULATOR_MA, SOURCES, check_limits, copper_rho, load_tree,
                         resistance_ohm, settings, thermal_mil)
from .trunks import geometry

# Minimum by routing role, maximum for this footprint breakout. These are policy
# constraints, not ampacity claims or promises about a manufacturer's process.
ROLES = {
    VIN: ("J1.1 → C1 → U2.3 输入", 20, 32),
    "output": ("U2.2 → C2 → C3 主干", 16, 22),
    "mcu": ("C3 → U1.4 与 C4 去耦", 12, 14),
    "bias": ("U1.4 → 分叉 → R3", 12, 14),
    "pull": ("R1 / R2 上拉支路", 12, 16),
    "bus": ("传感器及 J2.1 电压参考", 12, 16),
    "aht": ("U3.2 供电支路", 12, 16),
    "input_g": ("C1 输入旁路回地", 16, 22),
    "reg_g": ("U2 / C2 就近回地", 16, 22),
    "mcu_g": ("U1.5 / C3 / C4 就近回地", 12, 14),
    "reset_g": ("C5 复位回地", 14, 18),
    "aht_g": ("U3 / C6 就近回地", 14, 16),
    "light_g": ("U4 / C7 就近回地", 14, 18),
    "led_g": ("D1 指示灯回地", 14, 20),
    SCL: ("I²C 时钟，R1 拉低电流", 8, 12),
    SDA: ("I²C 数据，R2 拉低电流", 8, 12),
    CLK: ("SWD 时钟输入，外部驱动", 8, 12),
    DIO: ("SWD 双向数据，预留驱动电流", 8, 12),
    TX: ("串口发送，预留驱动电流", 8, 12),
    RX: ("串口接收，外部驱动", 8, 12),
    RST: ("低有效复位，R3 拉低电流", 8, 12),
    "LED_IO": ("U1.11 → R4，状态灯驱动", 8, 12),
    "LED_A": ("R4 → D1，状态灯限流", 8, 12),
}
NOTES = {
    VIN: "线性稳压器输入按 3.3 V 全部负载加 U2 自耗估算，电容充电浪涌未计。",
    V: "按各分支同时工作汇总。共享线段只计一次，沿每个供电端点累加压降，取最大值。",
    G: "上下层覆地，底层留作回流。对每条显式接地线单独取全长上界，未建模地平面与过孔电阻。",
    SCL: "100 kHz 开漏时钟。按 R1 持续拉低和全部铜线长度取压降上界。",
    SDA: "100 kHz 开漏数据。按 R2 持续拉低和全部铜线长度取压降上界。",
    RST: "按 R3 持续拉低计算，未计 C5 的充放电瞬态。",
    "LED_IO": "R4 和 D1 串联。两条网络承载同一电流，在电源树中只计一次。",
    "LED_A": "与 LED_IO 串联。按 R4 阻值下限和零正向压降估算电流上界。",
}
CAVEATS = [
    "这是外层铜线的直流估算。IPC-2221 经验式用于初筛，未做 IPC-2152 热验证、实测或阻抗仿真。",
    "只计算显式走线。焊盘、过孔、地平面、接插件、启动浪涌、开关瞬态和稳压器热耗散需另行复核。",
    "成品铜厚是设计输入，无法从走线回读确认。下单前请核对板厂叠层、蚀刻公差、最小线距及实物负载。",
    "压降限值按每个网络分别约束，电源往返的总压降还需计入回流与其他串联网络。",
]


def _length(lines):
    return sum(dist(t["a"], t["b"]) for t in lines) * .0254


def _tap(lines, origin, x, y):
    """Centre-line distance to a branch. Splits the DC model without adding PCB corners."""
    point = [origin[0]+x, origin[1]+y]
    length = 0.
    for t in lines:
        size = dist(t["a"], t["b"])
        start = dist(t["a"], point)
        if isclose(start+dist(point, t["b"]), size, abs_tol=.0001):
            return (length + start) * .0254
        length += size
    raise ValueError(f"供电分叉 {x}, {y} 已离开参考路线，请更新电流路径。")


def _paths(groups, origin, ma):
    """Build source-to-sink lists of (width group, length mm, design current mA)."""
    lengths = {k: _length(lines) for k, lines in groups.items()}
    paths = defaultdict(list)

    def path(net, name, *legs):
        paths[net].append((name, legs))

    for key in groups:
        if key in ma:
            path(key, ROLES[key][0], (key, lengths[key], ma[key]))
    # Regulator → junction at C3 → U1 → reset and sensor rails.
    mcu = _tap(groups["mcu"], origin, -54, -201)
    split = _tap(groups["bias"], origin, -38, 0)
    pull = _tap(groups["bus"], origin, -310, 0)
    aht = _tap(groups["bus"], origin, -600, 0)
    als = _tap(groups["bus"], origin, -690, 290)
    u3, u4, sense = ma.get("U3", 0), ma.get("U4", 0), ma["J2"]
    sensors = u3 + u4 + sense
    i2c = sensors + ma[SCL] + ma[SDA]
    supply = [("output", lengths["output"], ma[V])]
    feed = supply + [("mcu", mcu, ma[V])]
    fork = feed + [("bias", split, i2c + ma[RST])]
    bus = fork + [("bus", pull, i2c)]
    tap_aht = bus + [("bus", aht-pull, sensors)]
    tap_als = tap_aht + [("bus", als-aht, u4+sense)]
    path(V, "U1.4", *feed)
    # C4 has no steady-state DC drain. Screen its short local stub separately at full rail current.
    path(V, "C4.1 旁路上界", *supply, ("mcu", lengths["mcu"]-mcu, ma[V]))
    path(V, "R3.1", *fork, ("bias", lengths["bias"]-split, ma[RST]))
    for ref in ("R1", "R2"):
        path(V, ref+".1", *bus, ("pull", lengths["pull"]/2, ma[ref]))
    if u3:
        path(V, "U3.2", *tap_aht, ("aht", lengths["aht"], u3))
    if u4:
        path(V, "U4.2", *tap_als)
    path(V, "J2.1", *tap_als, ("bus", lengths["bus"]-als, sense))

    # Do not model a ground fill as one long, skinny series conductor.
    returns = {"input_g": ma[VIN], "reg_g": ma[VIN], "mcu_g": ma[V]+ma[CLK]+ma[RX],
               "reset_g": ma[RST], "aht_g": u3+ma[SDA], "light_g": u4+ma[SDA],
               "led_g": ma.get("LED_A", 0)}
    for key, current in returns.items():
        if key in groups:
            path(G, ROLES[key][0], (key, lengths[key], current))
    return paths


def _solve(net, paths, lengths, cfg, locks, rho):
    """Integer sizing on each net. Never silently clip a required width to a channel."""
    limit = cfg["net_drop_mv"].get(net, cfg["drop_mv"])
    thickness = cfg["copper_um"]
    peak = defaultdict(float)
    coeffs = []
    for _, legs in paths:
        coeff = defaultdict(float)
        for key, mm, ma in legs:
            require(mm > 0 and ma > 0, f"{net} 电流路径无效。")
            peak[key] = max(peak[key], ma)
            coeff[key] += ma * resistance_ohm(mm, 1, thickness, rho)
        coeffs.append(coeff)
    thermal = {k: thermal_mil(ma, thickness, cfg["rise_c"]) for k, ma in peak.items()}
    low = {k: max(ROLES[k][1], ceil(thermal[k])) for k in peak}
    high = {k: locks.get(k, ROLES[k][2]) for k in peak}
    sizes = {k: locks.get(k, min(low[k], high[k])) for k in peak}
    issues = []
    for k in peak:
        if low[k] > high[k]:
            why = "原线锁定" if k in locks else "布局上限"
            issues.append(f"{net} 的{ROLES[k][0]}温升要求至少 {low[k]} mil，{why}为 {high[k]} mil。")

    def drop(c):
        return sum(m / sizes[k] for k, m in c.items())

    for (name, _), c in zip(paths, coeffs):
        # Add a mil where it gives the greatest reduction in this endpoint's IR drop.
        while drop(c) > limit + 1e-12:
            options = [k for k in c if sizes[k] < high[k]]
            if not options:
                reason = "原线锁定" if any(k in locks for k in c) else "已到布局线宽上限"
                issues.append(f"{net} 到 {name} {reason}，最小估算压降 {drop(c):.6g} mV 超过 {limit:g} mV。")
                break
            best = max(options, key=lambda k: c[k] / (sizes[k]*(sizes[k]+1)))
            sizes[best] += 1
    # A later path can widen shared copper. Remove any now-redundant increments.
    if not issues:
        for k in reversed(sizes):
            while k not in locks and sizes[k] > low[k]:
                sizes[k] -= 1
                if any(drop(c) > limit + 1e-12 for c in coeffs):
                    sizes[k] += 1
                    break

    branches = []
    for (name, legs), c in zip(paths, coeffs):
        segments = []
        for k, mm, ma in legs:
            r = resistance_ohm(mm, sizes[k], thickness, rho)
            segments.append(dict(section=k, length_mm=mm, current_ma=ma, resistance_mohm=r*1000,
                                 width_mil=sizes[k], drop_mv=ma*r))
        branches.append(dict(to=name, drop_mv=drop(c), legs=segments))
    worst = max(branches, key=lambda b: b["drop_mv"])
    sections = []
    for k, ma in peak.items():
        title, floor, cap = ROLES[k]
        # Conditional bound: other groups retain their final chosen widths.
        required = 0.
        for c in coeffs:
            if k not in c:
                continue
            left = limit - sum(a/sizes[j] for j, a in c.items() if j != k)
            if left <= 0:
                required = None
                break
            required = max(required, c[k]/left)
        reason = "原板保留" if k in locks else ("压降" if sizes[k] > low[k] else
                 "温升" if thermal[k] > floor else "布线下限")
        sections.append(dict(id=k, label=title, current_ma=ma, length_mm=lengths[k],
                             thermal_mil=thermal[k], drop_mil=required, floor_mil=floor, cap_mil=cap,
                             width_mil=sizes[k], width_mm=sizes[k]*.0254, reason=reason, locked=k in locks))
    note = NOTES.get(net, "按每路 1 mA 直流预留及电流余量计算，未评价信号边沿和阻抗。")
    return dict(net=net, current_ma=max(peak.values()), length_mm=sum(lengths[k] for k in peak),
                drop_mv=worst["drop_mv"], target_mv=limit, worst=worst["to"], note=note,
                sections=sections, paths=branches, widths_mil=sorted(set(sizes.values())),
                issues=issues)


def _rounded(value):
    if isinstance(value, float):
        return round(value, 10)
    if isinstance(value, list):
        return [_rounded(item) for item in value]
    if isinstance(value, dict):
        return {k: _rounded(v) for k, v in value.items()}
    return value


def analyze(design, board=None, *, readback=False):
    """Derive widths from component identities and real or predicted route geometry."""
    cfg = settings(design.get("routing"), design)
    locks = design.get("width_locks", {})
    ma, rows = load_tree(design, cfg)
    rho = copper_rho(cfg["ambient_c"], cfg["rise_c"])
    if board is None:
        board = {"components": design["parts"]}
    origin = next([round(v) for v in c["at"]] for c in board["components"] if c["ref"] == "U1")
    groups = defaultdict(list)
    for line in geometry(board)["lines"]:
        groups[line["section"]].append(line)
    require(isinstance(locks, dict) and all(k in groups and type(w) is int and ROLES[k][1] <= w <= ROLES[k][2]
                                           for k, w in locks.items()), "保留线宽超出当前布局范围。")
    paths = _paths(groups, origin, ma)
    pin_nets = {n for p in design["parts"] for n in p["pins"].values() if n}
    require(set(paths) == pin_nets == {t[0]["net"] for t in groups.values()}, "存在未建模的电气网络。")
    lengths = {k: _length(v) for k, v in groups.items()}
    nets = [_solve(net, paths[net], lengths, cfg, locks, rho) for net in NETS if net in paths]
    widths = {s["id"]: s["width_mil"] for n in nets for s in n["sections"]}
    require(set(widths) == set(groups), "存在未计算线宽的走线。")
    issues = check_limits(ma)
    for n in nets:
        n["pins"] = [p["ref"]+"."+pin for p in design["parts"] for pin, name in p["pins"].items()
                     if name == n["net"]]
        issues.extend(n["issues"])
    if readback:
        # Match every physical interval (including native EDA splits), in both directions.
        from .audit import covered
        planned = [dict(net=t["net"], a=t["a"], b=t["b"], layer=1, width=widths[k], locked=False)
                   for k, lines in groups.items() for t in lines]
        for a, b in ((planned, board["lines"]), (board["lines"], planned)):
            for line in a:
                require(covered(line, b), f"{line['net']} 回读位置、层或线宽与计算结果不符。")
        for n in nets:
            actual = [t for t in board["lines"] if t["net"] == n["net"]]
            n["readback"] = []
            for w in n["widths_mil"]:
                mm = _length([t for t in actual if t["width"] == w])
                expected = sum(s["length_mm"] for s in n["sections"] if s["width_mil"] == w)
                require(isclose(mm, expected, abs_tol=.0005), f"{n['net']} 实际铜长或线宽不符。")
                n["readback"].append(dict(width_mil=w, length_mm=mm))
    return _rounded(dict(schema="wishboard/trace-1", stage="readback" if readback else "plan",
                         config=cfg, loads=rows, input_ma=ma[VIN], output_ma=ma[V], limit_ma=REGULATOR_MA,
                         rho_nohm_m=rho*1e9, widths_mil=widths, nets=nets, issues=issues,
                         notes=CAVEATS[:], sources=SOURCES))


def metrics(result):
    worst = max(result["nets"], key=lambda n: n["drop_mv"]/n["target_mv"])
    return dict(nets=len(result["nets"]), input_ma=result["input_ma"], output_ma=result["output_ma"],
                copper_um=result["config"]["copper_um"], worst_net=worst["net"], drop_mv=worst["drop_mv"],
                target_mv=worst["target_mv"], widths_mil=sorted(set(result["widths_mil"].values())),
                readback=result["stage"] == "readback", issues=len(result["issues"]))
