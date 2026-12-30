"""Electrical inputs for the supported two-layer STM32 node. SI at formula boundaries."""
import math
import re
import unicodedata

from .board import CLK, DIO, G, RST, RX, SCL, SDA, TX, V, VIN
from .checks import require

# These are budgets, NOT a database of guaranteed component maxima. Sources and
# conditions travel with the result so an engineer can override the estimates.
PROFILES = {
    "U1": ("C529330", 10, "STM32G030x6 表 25，第 44 页。64 MHz、Flash、85 °C、外设关闭时最大 8.3 mA。"
           "按 10 mA 预留内核和外设，外部驱动另计。", "https://www.st.com/resource/en/datasheet/stm32g030f6.pdf#page=44"),
    "U2": ("C5446", 0.003, "XC6206 第 4–5 页。IDD 最大 3 µA，仅计稳压器自身消耗。"
           "3.3 V 档 E-4 为 200 mA，条件为输出不低于实测值的 90%。",
           "https://product.torexsemi.com/system/files/series/xc6206.pdf#page=4"),
    "U3": ("C2757850", 2, "AHT20 第 3 页表 3。3.3 V 测量典型 980 µA，未给测量最大值。"
           "预留 2 mA，峰值待实测。", "https://www.aosong.com/userfiles/files/media/Data%20Sheet%20AHT20.pdf#page=3"),
    "U4": ("C504893", 0.1, "VEML7700 第 2 页。3.3 V、关闭节能、100 ms 刷新时典型 45 µA，"
           "预留 0.1 mA，峰值待实测。", "https://www.vishay.com/docs/84286/veml7700.pdf#page=2"),
    "J2": ("C124379", 0.1, "只给调试器检测 3.3 V 参考电压，预留 0.1 mA。禁止作为外设电源或反向供电。", ""),
}
SOURCES = [
    ["外层线温升经验式 · KiCad 计算器", "https://docs.kicad.org/master/en/pcb_calculator/pcb_calculator.pdf#page=7"],
    ["铜电阻温度系数 · TI DN-71", "https://www.ti.com/lit/an/slua236/slua236.pdf#page=1"],
    ["电流与温升验证范围 · IPC-2152", "https://www.ipc.org/TOC/IPC-2152.pdf"],
]
DEFAULTS = dict(copper_um=35, ambient_c=25, rise_c=10, drop_mv=5, margin_pct=25)
LIMITS = {"copper_um": (5, 210, "成品铜厚 µm"), "ambient_c": (-40, 85, "环境温度 °C"),
          "rise_c": (0.01, 100, "允许温升 °C"), "margin_pct": (0, 500, "电流余量 %"),
          "drop_mv": (0.001, 300, "允许压降 mV")}
LOGIC_MA = 1.0
REGULATOR_MA = 200
NETS = (VIN, V, G, SCL, SDA, CLK, DIO, TX, RX, RST, "LED_IO", "LED_A")


def _number(value, low, high, label):
    require(type(value) in (int, float) and low <= value <= high and math.isfinite(value),
            f"{label} 应在 {low:g} 至 {high:g} 之间。")
    return float(value)


def settings(data, design, inherit=None):
    """Normalize user inputs. Missing or misspelled currents must not vanish."""
    result = {**DEFAULTS, "currents_ma": {}, "net_drop_mv": {}}
    parts = {p["ref"] for p in design["parts"]}
    nets = {n for p in design["parts"] for n in p["pins"].values() if n}
    for overrides in (inherit, data):
        if overrides is None:
            continue
        require(isinstance(overrides, dict), "线宽参数应为对象。")
        for key, value in overrides.items():
            require(key in result, f"未知线宽参数 {key}。")
            if key in LIMITS:
                result[key] = _number(value, *LIMITS[key])
                continue
            require(isinstance(value, dict), f"{key} 应为按名称填写的对象。")
            for name, n in value.items():
                if key == "currents_ma":
                    require(name in PROFILES and name in parts, f"{name} 不是本板可设置电流的器件。")
                    n = _number(n, 0.000001, 35000, f"{name} 电流 mA")
                else:
                    require(name in nets, f"本板没有网络 {name}。")
                    n = _number(n, *LIMITS["drop_mv"])
                result[key][name] = n
    return result


def _normalize(text):
    return unicodedata.normalize("NFKC", text).lower()


def parse_requirements(wish):
    """Pull explicit electrical quantities out before parsing temperature/voltage intent."""
    text = _normalize(wish)
    params = {}
    num = r"([-+]?(?:\d+(?:\.\d+)?|\.\d+))\s*"
    sep = r"\s*(?:不超过|上限|最多|设为|为|≤|<=|=|:)?\s*"
    rules = [
        ("copper_um", r"(?:成品)?铜厚" + sep + num + r"(μm|um|微米|oz|盎司)", {"oz": 35, "盎司": 35}),
        ("copper_um", num + r"(oz|盎司)(?:厚铜|铜厚|铜)?", {"oz": 35, "盎司": 35}),
        ("rise_c", r"(?:允许|最大)?温升" + sep + num + r"(?:°\s*c?|c|度|k)", {}),
        ("ambient_c", r"环境温度" + sep + num + r"(?:°\s*c?|c|度)", {}),
        ("margin_pct", r"电流(?:裕量|余量)" + sep + num + "%", {}),
        ("drop_mv", r"(?:允许|最大)?压降" + sep + num + r"(mv|毫伏|v|伏)", {"v": 1000, "伏": 1000}),
    ]

    def put(dest, k, v):
        require(k not in dest or math.isclose(dest[k], v), f"{k} 存在两组线宽参数，请只保留一组。")
        dest[k] = v

    def device(m):
        value = float(m[2]) * {"a": 1000, "μa": .001, "ua": .001, "微安": .001}.get(m[3], 1)
        put(params.setdefault("currents_ma", {}), m[1].upper(), value)
        return " "

    def net_limit(m):
        value = float(m[2]) * (1000 if m[3] in ("v", "伏") else 1)
        put(params.setdefault("net_drop_mv", {}), m[1].upper(), value)
        return " "

    text = re.sub(r"(?<![a-z0-9])([uj]\d+)\s*(?:设计|峰值|最大|负载)?(?:电流)?"+sep+num+
                  r"(ma|毫安|μa|ua|微安|a)(?![a-z])", device, text)
    text = re.sub(r"(?<![\w.])(?:3\.3\s*v|3v3)\s*(?:电源|网络|供电)?(?=\s*(?:允许|最大)?压降)",
                  "vcc3v3", text, flags=re.ASCII)
    text = re.sub(r"(?<![\w.])5\s*v\s*(?:电源|网络|输入)?(?=\s*(?:允许|最大)?压降)",
                  "vin_5v", text, flags=re.ASCII)
    text = re.sub(r"(?<![a-z0-9_])("+"|".join(n.lower() for n in NETS)+r")\s*(?:允许|最大)?压降"+sep+
                  num + r"(mv|毫伏|v|伏)", net_limit, text)
    for name, pattern, mult in rules:
        def consume(m):
            put(params, name, float(m[1]) * mult.get(m.groups()[-1], 1))
            return " "
        text = re.sub(pattern, consume, text)
    require(not re.search(r"(?:铜厚|温升|环境温度|压降|电流余量|电流裕量)\s*(?:设为|为|≤|=|:)?\s*[+.-]?\d"
                          r"|\d\s*(?:ma|ua|μa|毫安|微安|a)(?![a-z])", text),
            "无法确定线宽参数的单位或器件，请写成“铜厚 35 µm，温升 10 °C，压降 5 mV，U1 电流 10 mA”。")
    return text.strip(), params


def copper_rho(ambient_c, rise_c):
    """Ohm metre, TI DN-71, annealed copper. Calculate DC drop at the hot limit."""
    return 1.7241e-8 * (1 + .0039 * (ambient_c + rise_c - 20))


def thermal_mil(current_ma, copper_um, rise_c):
    """IPC-2221 chart fit for external traces only: A in mil², current in amperes."""
    area = (current_ma / 1000 / (.048 * rise_c ** .44)) ** (1 / .725)
    return area / (copper_um / 25.4)


def resistance_ohm(length_mm, width_mil, copper_um, rho):
    return rho * length_mm * 1e-3 / (width_mil * 25.4e-6 * copper_um * 1e-6)


def load_tree(design, config):
    """Account for each physical DC load once, then apply margin once."""
    parts = {p["ref"]: p for p in design["parts"]}
    rows = []
    factor = 1 + config["margin_pct"] / 100

    def add(ref, title, base, note, kind, rail=V, url=""):
        custom = config["currents_ma"].get(ref)
        current = custom if custom is not None else base
        rows.append(dict(ref=ref, part=title, rail=rail, nominal_ma=current, design_ma=current*factor,
                         default_ma=base, kind="用户输入" if custom is not None else kind, source=note, url=url))

    for ref, (code, base, note, url) in PROFILES.items():
        if ref not in parts:
            continue
        require(parts[ref]["code"] == code, f"{ref} 料号变化，请更新电流资料。")
        add(ref, parts[ref]["value"], base, note, "手册上限" if ref == "U2" else "设计预留",
            VIN if ref == "U2" else V, url)
    for ref, net in (("R1", SCL), ("R2", SDA), ("R3", RST), ("R4", "LED_A")):
        if ref not in parts:
            continue
        p = parts[ref]
        require(p["value"].endswith("k") and net in p["pins"].values(), f"{ref} 阻值或网络变化。")
        # 2% output envelope and a 1% resistor assumption for these four BOM entries.
        kohm = float(p["value"][:-1])
        note = "LED 正向压降按 0 V 取上界，串联回路只计一次" if ref == "R4" else f"{net} 持续拉低"
        add(ref, p["value"], 3.3 * 1.02 / (kohm * .99),
            f"{note}。按 3.3 V × 1.02 ÷ ({kohm:g} kΩ × 0.99) 估算，电阻容差假设 1%。", "电路计算")
    for net in (TX, DIO):
        add(net, "U1 外部驱动", LOGIC_MA, f"{net} 按每路 1 mA 预留直流负载，接收端应为高阻。", "设计预留")
    ma = {r["ref"]: r["design_ma"] for r in rows}
    ma[V] = sum(r["design_ma"] for r in rows if r["rail"] == V)
    ma[VIN] = ma[V] + ma["U2"]
    ma[G] = ma[VIN]
    ma.update({RX: LOGIC_MA*factor, CLK: LOGIC_MA*factor, SCL: ma["R1"], SDA: ma["R2"], RST: ma["R3"]})
    if "R4" in ma:
        ma["LED_A"] = ma["LED_IO"] = ma["R4"]
    return ma, rows


def check_limits(ma):
    """Do not let copper width substitute for device current limits."""
    issues = []
    if ma[V] > REGULATOR_MA:
        issues.append(f"U2 设计输出 {ma[V]:.4g} mA 超过 XC6206 的 {REGULATOR_MA} mA 筛查上限，"
                      "加宽走线无法解决供电不足。")
    # DS12991 Rev 6 table 19 (pp. 40-41), absolute maxima, not operating targets.
    vdd = ma["U1"] + ma[TX] + ma[DIO] + ma.get("R4", 0)
    vss = ma["U1"] + ma[CLK] + ma[RX] + ma[DIO] + ma[SCL] + ma[SDA] + ma[RST]
    if max(vdd, vss) >= 100:
        issues.append(f"U1 供电或回流预算 {max(vdd,vss):.4g} mA 达到或超过数据手册表 19 的 100 mA 绝对最大值。")
    if ma.get("R4", 0) >= 15:
        issues.append("U1 的 PA4 驱动预算达到或超过表 19 的 15 mA 单引脚源电流绝对最大值。")
    return issues
