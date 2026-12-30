"""Constrain small, CPU-only models to a compact part-selection vocabulary."""
import re
import json
import unicodedata

CATEGORIES = ["none", "AHT20", "VEML7700", "LED", "AHT20+VEML7700", "AHT20+LED",
              "VEML7700+LED", "AHT20+VEML7700+LED"]
PROMPT = """Classify the request according to function. Return only one category. AHT20 = temperature and humidity (温度、湿度、温湿度、干燥), VEML7700 = ambient light (光照、明暗), LED = status indicator (指示灯, 状态灯). JSON format. Examples:
做一个光照检测板 -> {"category":"VEML7700"}
我需要测温度 -> {"category":"AHT20"}
增加一个指示灯 -> {"category":"LED"}
请同时测光照和湿度 -> {"category":"AHT20+VEML7700"}
没想好 -> {"category":"none"}"""
MENU = ["No specific need", "AHT20 (temperature and humidity)", "VEML7700 (light level)",
        "LED (status indicator)", "Both AHT20 and VEML7700", "Both AHT20 and LED",
        "Both VEML7700 and LED", "All three components"]
LETTERS = "ABCDEFGH"

# A short bilingual glossary for the English instruction model. Keep the actual
# quantities here. The model selects hardware from the menu, not from case IDs.
TERMS = (
    (r"温湿", "temperature and humidity"),
    (r"明暗|亮度|亮不亮|环境光", "ambient light"),
    (r"光照|照度|采光|光强", "light"),
    (r"指示灯|状态灯|提示灯|(?<![a-z])led(?![a-z])", "status LED"),
    (r"干不干|湿不湿|干燥|干湿|湿度|测湿", "humidity"),
    (r"冷不冷|热不热|室温|气温|冷暖|温度|测温", "temperature"),
    (r"veml\s*7700", "VEML7700 ambient light"),
    (r"aht\s*20", "AHT20 temperature and humidity"),
)


def positive_clauses(text):
    """Keep an affirmative clause either side of a negation, e.g. 不要光照但加灯."""
    parts = re.split(r"[,，。；;\n]|但是?|而要|改为需要",text)
    negation = r"不要(?!动|移动)|不用|无需|不加|去掉|不需要|不装|不含|不带|不接"
    return "，".join(p for part in parts if (p:=re.split(negation,part,maxsplit=1)[0].strip()))


def local_prompt(key, wish):
    if key == "qwen":
        schema = {"type":"object", "properties":{"category":{"enum":CATEGORIES}},
                  "required":["category"], "additionalProperties":False}
        return {"messages":[{"role":"system", "content":PROMPT},{"role":"user", "content":wish}],
                "response_format":{"type":"json_object","schema":schema}}
    text = unicodedata.normalize("NFKC",wish).lower()
    text = positive_clauses(text)
    needs = " ".join(en for term,en in TERMS if re.search(term,text)) or "no sensing requirements"
    menu = "\n".join(f"{k}. {v}" for k,v in zip(LETTERS,MENU))
    question = f"Which part should I add for {needs}? Select only the best answer for my need.\n" + menu
    return {"messages":[{"role":"user","content":question}],
            "grammar":'root ::= ' + ' | '.join('"'+a+'"' for a in LETTERS)}


def local_selection(key, raw, current):
    if key == "qwen":
        category = json.loads(raw)["category"]
    else:
        if len(raw.strip()) != 1:
            raise ValueError("Empty selection")
        category = CATEGORIES[LETTERS.index(raw.strip())]
    if category not in CATEGORIES:
        raise ValueError("Unknown hardware option")
    parts = [] if category == "none" else category.split("+")
    return {"action": ("extend" if current else "create") if parts else "clarify", "add": parts}
