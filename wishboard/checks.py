"""Fail closed on missing editor evidence, wrong connectivity, or mechanical drift."""
from collections import Counter
from math import dist, isclose


class CheckError(RuntimeError):
    pass


def require(ok, reason):
    if not ok:
        raise CheckError(reason)


def keyed(items, key):
    by_key = {x[key]: x for x in items}
    require(len(items) == len(by_key), f"{key} 存在重复值")
    return by_key


def check_sheet(design, result):
    require(result.get("drc") == [], f"原理图检查未通过。{str(result.get('drc'))[:400]}")
    components = result["netlist"]["components"]
    parts = keyed(design["parts"], "ref")
    require(len(components) == len(parts), "原理图器件数有变化")
    found = set()
    for uid, item in components.items():
        props = item["props"]
        ref = props["Designator"]
        require(ref in parts and ref not in found, f"原理图位号异常 {ref}")
        found.add(ref)
        require(props.get("Supplier Part") == parts[ref]["code"], f"{ref} 料号不符")
        require(props.get("Footprint") and props.get("Symbol"), f"{ref} 缺符号或封装")
        nets = {k: pin.get("net") or None for k, pin in item["pinInfoMap"].items()}
        require(nets == parts[ref]["pins"], f"{ref} 原理图网络与设计不符 {nets}")
    return {"parts": len(found), "pins": sum(len(p["pins"]) for p in parts.values()), "issues": 0}


def check_board(design, board):
    by_ref = keyed(board["components"], "ref")
    require(set(by_ref) == {p["ref"] for p in design["parts"]}, "PCB 器件集合不符")
    count = 0
    for p in design["parts"]:
        ref = p["ref"]
        c = by_ref[ref]
        require(c["code"] == p["code"], f"{ref} 的 PCB 料号不符")
        require(c["layer"] == 1 and c["rotation"] % 360 == p["rotation"] and dist(c["at"], p["at"]) < 0.12,
                f"{ref} 位置或方向改变")
        require(not ref.startswith("J") or c["locked"], f"{ref} 接口未锁定")
        nets = {pad["num"]: pad["net"] or None for pad in c["pads"]}
        require(nets == p["pins"] and len(c["pads"]) == len(nets), f"{ref} 焊盘网络不符 {nets}")
        count += len(nets)
    require(len(board["holes"]) == len(design["holes"]) == 4, "安装孔数量不符")
    for xy in design["holes"]:
        hits = [h for h in board["holes"] if dist([h["x"], h["y"]], xy) <= 0.1]
        require(len(hits) == 1, f"安装孔位置不符 {xy}")
        h = hits[0]
        require(h["locked"] and not h["metal"] and h["layer"] == 12 and h["hole"][0] == "ROUND"
                and isclose(h["hole"][1], design["hole_diameter"], abs_tol=0.01), "安装孔类型或孔径不符")
    w, h = design["width"], design["height"]
    contours = [b for b in board["outlines"] if b["layer"] == 11]
    require(len(contours) == 1 and contours[0]["locked"], "板框数量或锁定状态不符")
    path = contours[0]["path"]
    require(path == [0, 0, "L", 0, h, w, h, w, 0, 0, 0] or
            path == [0, 0, "L", w, 0, w, h, 0, h, 0, 0], f"板框尺寸不符 {path}")
    return {"parts": len(by_ref), "pads": count, "mounts": len(board["holes"])}


def check_drc(result):
    drc, rats = result["drc"], result["rats"]
    require(drc.get("failedItems") == 0 and drc.get("violations") == [] and
            drc.get("totalCount") == 0 and drc.get("state") == "passed",
            f"PCB DRC 未通过或未完成。{Counter(x.get('errorType') for x in drc.get('violations', []))}")
    require(rats.get("total") == 0 and rats.get("items") == [] and rats.get("hasMore") is False,
            "仍有飞线，或没有取得完整飞线结果")
    return {"drc": drc["state"], "violations": 0, "ratlines": 0}
