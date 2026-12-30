"""Interpret intent with a model and independently enforce the supported board envelope."""
from collections import Counter
import hashlib
import json
import math
import re
import unicodedata

from . import models
from .board import SENSORS, MCU, circuit
from .checks import require
from .electrical import parse_requirements, settings
from .widths import analyze
from .local_intent import positive_clauses

CHANNELS = {
    "AHT20": r"aht\s*20|温湿|温度|湿度|测温|测湿|干燥|冷暖|干湿|干不干|湿不湿|冷不冷|热不热|气温|室温",
    "VEML7700": r"veml\s*7700|光照|环境光|照度|明暗|光强|亮度|采光",
    "LED": r"(?<![a-z])led(?![a-z])|状态灯|指示灯|提示灯",
}
UNAVAILABLE = r"bme\d+|dht\d+|sht\d+|bh1750|esp32|8266|usb|type[- ]?c|锂电|电池|wifi|wi-fi|蓝牙|以太网|继电器|屏幕|oled|电机|马达|蜂鸣器|交流电|市电|摄像|气压|二氧化碳|co2|gps|485|can总线|无线|气体传感|pm2\.5|防水|充电|光敏电阻"
DEFAULT_SIZE = [50, 32]
LABELS = {"AHT20":"温湿度（AHT20）", "VEML7700":"光照（VEML7700）", "LED":"状态灯（LED）"}


def _normalize(wish):
    if not isinstance(wish, str) or not 1 <= len(wish.strip()) <= 1600:
        raise ValueError("请输入 1 至 1600 字的硬件需求。")
    return unicodedata.normalize("NFKC", wish).lower().strip()


def known_modules(text, old):
    result = []
    for name, pattern in CHANNELS.items():
        for phrase in positive_clauses(text).split("，"):
            if not re.search(pattern, phrase):
                continue
            explicit = re.search(r"新增|增设|增加|再[装接加放连]|第二|再来|加上|再一|再配|加一|另[加接]|两[颗个只路]|2[颗个只路]", phrase)
            if name in old and (not explicit or re.search(r"(保留|原有|保持|现有).*(和|并|再|增加)",phrase)):
                continue
            result.append(name)
            if not old and re.search(r"(两|二|2)[颗个只路]",phrase):
                result.append(name)
            break
    return result


def signature(data):
    fields = {k:v for k,v in data.items() if k != "fingerprint"}
    body = json.dumps(fields, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(body.encode()).hexdigest()


def _numbers(text, current):
    raw = re.findall(r"(?<![\d.])([负−-]?\s*\d+(?:\.\d+)?)\s*(?:v(?:dc)?\b|v(?=[\u4e00-\u9fa5])|伏)",text)
    raw = [re.sub(r"\s+","",token).replace("−","-").replace("负","-") for token in raw]
    volts = list(map(float, raw))
    # The UART level and the input voltage are different constraints.
    if 5 in volts and 3.3 in volts and re.search(r"3\.3\s*v\s*(?:逻辑|串口|电平|uart|输出)", text):
        volts = [v for v in volts if v != 3.3]
    v = volts[0] if volts else (current or {}).get("input_v")
    matches = re.findall(r"(\d+(?:\.\d+)?)\s*(mm|毫米|cm|厘米)?\s*[x*×乘]\s*(\d+(?:\.\d+)?)\s*(mm|毫米|cm|厘米)?", text)
    dimensions = []
    for a, unit_a, b, unit_b in matches:
        if not unit_a and not unit_b and a == "0":
            continue
        scale = lambda u: 10 if u in ("cm","厘米") else 1
        dimensions.append([round(float(a)*scale(unit_a or unit_b), 3),
                           round(float(b)*scale(unit_b or unit_a), 3)])
    size = dimensions[0] if dimensions else (current or {}).get("size_mm", DEFAULT_SIZE)
    return v, size, len(set(volts)) > 1 or any(i != size for i in dimensions)


def _unsupported_setting(text):
    """An explicitly requested variant must never silently become the reference board."""
    if re.search(r"\d+(?:\.\d+)?\s*(?:v|伏)?\s*(?:[-~–—−±]|至|到)\s*\d+(?:\.\d+)?\s*(?:v|伏)",text):
        return "输入电压范围尚未验证，请确认能否提供固定的稳压 5 V。"
    allowed = {"stm32","stm32g030","stm32g030f6","stm32g030f6p6","stm32g030f6p6tr"}
    if any(m not in allowed for m in re.findall(r"stm32[a-z0-9]*",text)):
        return "指定型号或封装不匹配，当前仅验证了 STM32G030F6P6TR。"
    if any(n not in ("2","两","二","双") for n in re.findall(r"(\d+|[单双一二两三四五六七八九十多]+)\s*层",text)):
        return "指定层数不匹配，当前仅验证双层板。"
    rates = re.findall(r"(?:波特率|串口|us?art(?:\d(?!\d))?)\s*(?:速率|波特率)?\s*(?:为|设为|=|:)?\s*(\d{3,})",text)
    rates += re.findall(r"(\d{3,})\s*(?:baud|波特|bps)",text)
    if any(int(n) != 115200 for n in rates):
        return "串口配置不匹配，当前测试固件使用 115200 波特。"
    for clause in re.split(r"[,，。;；\n]",text):
        if not re.search(r"i2c|总线|scl",clause):
            continue
        for hz, unit in re.findall(r"(\d+(?:\.\d+)?)\s*([km]?)hz",clause):
            if float(hz)*{"":1,"k":1000,"m":1000000}[unit] != 100000:
                return "总线频率不匹配，当前仅验证了 I²C1 的 100 kHz 配置。"
    return None


def validate_spec(spec):
    require(spec.get("mcu") == MCU and spec.get("input_v") == 5 and spec.get("layers") == 2,
            "仅支持 STM32G030F6P6TR、5 V 输入和双层板。")
    size = spec["size_mm"]
    require(isinstance(size, list) and len(size) == 2 and all(type(n) in (int, float) and math.isfinite(n) for n in size)
            and 46 <= size[0] <= 65 and 30 <= size[1] <= 45, "板框限宽 46–65 mm、高 30–45 mm。")
    modules = spec["modules"]
    require(isinstance(modules, list) and all(k in CHANNELS for k in modules)
            and len(set(modules)) == len(modules) and bool(set(SENSORS).intersection(modules)),
            "请选择至少一款传感器，各模块限一颗。")
    require(spec.get("i2c_hz") == 100000, "当前设计只支持 100 kHz 总线。")
    require(spec.get("logic_v") == 3.3 and spec.get("uart_baud") == 115200, "串口仅支持 3.3 V 逻辑、115200 波特。")
    if "routing" in spec:
        require(settings(spec["routing"], circuit(spec)) == spec["routing"], "线宽参数不完整。")
    if "width_locks" in spec:
        require("routing" in spec and isinstance(spec["width_locks"], dict), "旧线宽记录无效。")


def review_choices(stated, chosen):
    omitted = [LABELS[k] for k in CHANNELS if k in stated and k not in chosen]
    extra = [LABELS[k] for k in CHANNELS if k in chosen and k not in stated]
    advice = []
    if omitted:
        advice.append("需求里提到了" + "、".join(omitted) + "，模型没有选择。")
    if extra:
        advice.append("模型额外选择了" + "、".join(extra) + "，这项还需要你确认。")
    if advice and stated:
        names = [LABELS[k].split("（")[0] for k in CHANNELS if k in stated]
        excluded = [LABELS[k].split("（")[0] for k in CHANNELS if k in chosen and k not in stated]
        advice.append("如果只需要已提到的部分，可补充“只需要" + "和".join(names) +
                      ("，不加" + "和".join(excluded) if excluded else "") + "”。")
    return advice


def make_plan(wish, source, current, source_id, provider, decision, model, routing=None):
    text = _normalize(wish)
    text, stated_routing = parse_requirements(text)
    old = (current or {}).get("modules", [])
    stated = known_modules(text, old)
    v, size, ambiguous = _numbers(text, current)
    if provider == "auto":
        provider = "api" if models.configured() else ("local" if models.available(model or "qwen") else "rules")
    evidence = {}
    action = "extend" if current else "create"
    if provider == "rules":
        intent = {"action": action, "add": stated}
        info = {"name":"受限规则预览", "provider":"rules", "mode":"rules", "version":"1"}
    elif provider == "host":
        if not isinstance(model, dict) or not all(model.get(k) for k in ("provider","name","version")):
            raise ValueError("宿主模式需要提供真实厂商、名称和版本。")
        intent = decision
        info = {k: model[k] for k in ("provider","name","version")} | {"mode": "host"}
        evidence = {"raw":json.dumps(decision,ensure_ascii=False)}
    elif provider in ("api", "local"):
        # A constraint such as 环境温度 25 °C is not a request for a temperature sensor.
        module_wish = text if stated_routing else wish
        intent, info, evidence = models.infer(module_wish, current, model, local=(provider == "local"))
        if stated_routing:
            evidence["module_wish"] = module_wish
    else:
        raise ValueError("未知解析模式。")
    if (not isinstance(intent,dict) or set(intent) != {"action","add"}
            or intent["action"] not in ("clarify","create","extend","unsupported")
            or not isinstance(intent["add"],list) or len(intent["add"]) > 4
            or not all(isinstance(k,str) and k in CHANNELS for k in intent["add"])):
        raise ValueError("模型返回的决策不符合约定，未改动工程。")
    new = intent["add"]
    advice = review_choices(stated, new)
    modules = old + new
    spec = {"mcu":MCU,"input_v":v,"layers":2,"size_mm":size, "modules":modules,
            "i2c_hz":100000,"logic_v":3.3,"uart_baud":115200}
    out = {"version":1, "wish":wish, "source":source, "source_id":source_id, "spec":spec,
           "model":info,"decision":intent,"evidence":evidence,"changes":[],"issues":[],"suggestions":[]}

    def done(status, summary, *suggestions):
        out.update(status=status, summary=summary, suggestions=list(suggestions))
        if status != "ready":
            out["issues"].append(summary)
        out["fingerprint"] = signature(out)
        return out

    setting = _unsupported_setting(text)
    if setting:
        return done("blocked", setting)
    if ambiguous:
        return done("clarify","输入包含多组电压或尺寸，请确认唯一的电源输入与板框。")
    if v is not None and v != 5:
        return done("blocked",f"指定输入 {v:g} V 超出本版供电约束，停止生成。","请使用稳压 5 V 输入。")
    if current and size != current["size_mm"]:
        return done("blocked","改版已锁定板框，无法同时更改尺寸。","保留尺寸，或新建设计。")
    if not (46 <= size[0] <= 65 and 30 <= size[1] <= 45):
        return done("blocked","当前布线模板支持宽 46–65 mm、高 30–45 mm。","可选 50 × 32 mm。")
    if re.search(UNAVAILABLE,positive_clauses(text)) or re.search(r"单面板|双总线|第二条总线|400\s*khz|移除|拆除|删除|换成|改用",text):
        return done("blocked","包含当前没有验证的器件、供电或改版要求。","支持 AHT20、VEML7700，首版可加 PA4 指示灯。")
    if not v:
        extra = advice or ["请在补充说明中写明电源输入。"]
        return done("clarify","请确认是否使用稳压 5 V 输入。",*extra)
    for name, addr in SENSORS.items():
        if Counter(stated+old)[name] > 1:
            ref = "U3" if name=="AHT20" else "U4"
            return done("blocked",f"I²C1 地址冲突。{ref} 和新增的 {name} 共用固定 7 位地址 0x{addr:02X}。",
                        "保留一颗并共享读数。","需独立测点时，另设计带总线开关或独立总线的版本。")
    if intent["action"] == "unsupported":
        return done("blocked","模型判断本次请求超出可验证模块范围。","请列明具体传感器或采集量。")
    if intent["action"] == "clarify":
        return done("clarify","请说明测量温湿度、环境光，还是两者都测。",*advice)
    if intent["action"] != action or (not current and re.search(r"原板|现有板|^再加|改版",text)):
        return done("clarify","请确认是新建还是在原设计上扩展，并选择对应的源工程。")
    if advice:
        return done("clarify","请核对本轮需要新增的功能。",*advice)
    if not new or not set(modules).intersection(SENSORS):
        return done("clarify","需要明确新增的传感功能。","可以添加温湿度或环境光采集。")
    if current and "LED" in new:
        return done("blocked","新增指示灯会改动原板 PA4 的未连接标记。","请在新建时选配指示灯。")
    if len(modules) != len(set(modules)):
        return done("blocked","同一模块不能重复安装。")
    validate_spec(spec)
    design = circuit(spec)
    inherited = (current or {}).get("routing")
    if stated_routing or routing is not None or inherited:
        config = settings(stated_routing, design, inherit=inherited)
        # A full form replaces previous overrides (including emptied maps).
        replace = isinstance(routing, dict) and set(routing) == set(config)
        spec["routing"] = settings(routing, design, inherit=None if replace else config)
        if current:
            # The new population may demand more current. Check the original
            # widths as hard constraints rather than replacing locked tracks.
            spec["width_locks"] = analyze(circuit(current))["widths_mil"]
        design = circuit(spec)
    out["trace"] = analyze(design)
    if out["trace"]["issues"]:
        out["issues"].extend(out["trace"]["issues"][1:])
        return done("blocked", out["trace"]["issues"][0],
                    "请复核电流、成品铜厚和压降预算。原线无法满足时，请按新规格新建工程。")
    count = len(design["parts"])
    out["changes"] = [f"加入 {k}，I²C1 地址 0x{SENSORS[k]:02X}" if k in SENSORS else "使用 PA4 驱动状态灯" for k in new]
    if current:
        out["changes"].append("锁定原有元件、走线、过孔、安装孔、接口和板框，保存到新目录。")
    else:
        out["changes"].append("配置 3.3 V 稳压、I²C 上拉、串口、SWD 和四个安装孔。")
    return done("ready",f"{'改版' if current else '新建'} {size[0]:g} × {size[1]:g} mm 双层板，"
                f"5 V 输入，{' + '.join(modules)}，共 {count} 个器件。")
