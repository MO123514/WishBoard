"""Manufacturing checks and comparisons against saved geometry (mil)."""
from collections import Counter
import csv
import itertools
import math
from pathlib import Path
import re
import zipfile

from .checks import require, keyed


def _table(path):
    with Path(path).open("r", encoding="utf-16", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def _check_lead_layer(content, board):
    """The revised 0603 package plots two lead outlines on a drawing layer."""
    led = keyed(board["components"], "ref").get("D1")
    require(led and led["code"] == "C2286" and led["rotation"] % 360 == 180,
            "引脚外形层与状态灯不匹配")
    require("%FSLAX45Y45*%" in content and "%MOMM*%" in content and content.strip().endswith("M02*"),
            "状态灯引脚外形层格式不完整")
    contours = re.findall(r"G36\*(.*?)G37\*", content, re.S)
    outside = re.sub(r"G36\*.*?G37\*|%FSLAX45Y45\*%", "", content, flags=re.S)
    require(len(contours) == content.count("G36*") == content.count("G37*") == 2 and
            not re.search(r"[XY]-?\d", outside),
            "状态灯引脚图形数不符")
    pads = keyed(led["pads"], "num")
    require(set(pads) == {"1", "2"}, "状态灯应有两个焊盘")
    matched = set()
    for contour in contours:
        records = re.findall(r"G01X(-?\d+)Y(-?\d+)D0([12])\*", contour)
        require([cmd for _,_,cmd in records] == list("21111") and
                not re.sub(r"G01X-?\d+Y-?\d+D0[12]\*|\s+", "", contour),
                "状态灯引脚绘制指令异常")
        points = [(int(x)/1e5, int(y)/1e5) for x,y,_ in records]
        require(len(points) == 5 and points[0] == points[-1] and len(set(points)) == 4,
                "状态灯引脚外形不闭合")
        xs, ys = (set(v) for v in zip(*points))
        require(len(xs) == len(ys) == 2 and abs(max(xs)-min(xs)-.30) < .001 and
                abs(max(ys)-min(ys)-.70) < .001 and
                all(a[0] == b[0] or a[1] == b[1] for a,b in zip(points,points[1:])),
                "状态灯引脚外形尺寸异常")
        for num, pad in pads.items():
            shape = pad["shape"]
            if shape[0] == "RECT" and all(abs(x-pad["x"]*.0254) <= shape[1]*.0127 and
                                          abs(y-pad["y"]*.0254) <= shape[2]*.0127 for x,y in points):
                matched.add(num)
    require(matched == set(pads), "状态灯引脚外形未对准焊盘")


def check_plot_widths(content, board):
    """Match each native top copper stroke, width and endpoints, to the readback."""
    require("%FSLAX45Y45*%" in content and "%MOMM*%" in content, "顶层光绘坐标格式异常。")
    # This is the explicit Track block written by the supported JLCEDA exporter.
    blocks = re.findall(r"G04 Track Start\*(.*?)G04 Track End\*", content, re.S)
    require(len(blocks) == 1, "缺少唯一的顶层走线光绘段。")
    apertures = re.findall(r"%ADD(\d+)C,([\d.]+)\*%", content)
    circles = {code: float(size) for code, size in apertures}
    require(len(circles) == len(apertures), "光绘圆形光圈重复。")
    width = previous = None
    observed = Counter()
    for cmd in blocks[0].split():
        selected = re.fullmatch(r"G54D(\d+)\*", cmd)
        if selected:
            width = circles.get(selected[1])
            require(width and math.isfinite(width), "顶层走线缺少圆形光圈。")
            width = round(width*100000)
            continue
        stroke = re.fullmatch(r"G01X(-?\d+)Y(-?\d+)D0([12])\*", cmd)
        require(stroke and width, "顶层光绘走线指令异常。")
        point = (int(stroke[1]),int(stroke[2]))
        if stroke[3] == "1":
            require(previous is not None, "光绘缺少走线起点。")
            observed[(width, *sorted((previous, point)))] += 1
        previous = point
    # Gerber uses 10^-5 mm coordinates. Allow one final decimal of rounding
    # on translated board sizes; a width mismatch is never tolerated.
    for line in board["lines"]:
        ends = [tuple(round(x*2540) for x in line[end]) for end in ("a", "b")]
        width = round(line["width"]*2540)
        key = (width, *sorted(ends))
        if not observed[key]:
            key = next((k for k in observed if observed[k] and k[0] == width and
                        all(abs(x-y) <= 1 for a,b in zip(k[1:], sorted(ends)) for x,y in zip(a,b))), None)
        require(key and line["layer"] == 1, f"{line['net']} 顶层 Gerber 走线位置或线宽与回读不符。")
        observed[key] -= 1
    require(not any(observed.values()), "顶层光绘存在额外走线。")


def check_exports(folder, design, board):
    expected = keyed(design["parts"], "ref")
    bom = {}
    for row in _table(folder / "BOM.tsv"):
        refs = [ref.strip() for ref in row["Designator"].split(",")]
        require(len(refs) == int(row["Quantity"]), "BOM 数量错误")
        for ref in refs:
            require(ref not in bom and ref in expected and row["Supplier Part"] == expected[ref]["code"],
                    f"物料位号或料号错误 {ref}")
            bom[ref] = row["Supplier Part"]
    require(bom.keys() == expected.keys(), "BOM 位号有遗漏")
    pick = keyed(_table(folder / "PickPlace.tsv"), "Designator")
    require(pick.keys() == expected.keys(), "坐标文件位号有遗漏")
    for ref, p in expected.items():
        row = pick[ref]
        coord = [float(row[k].removesuffix("mm")) for k in ("Mid X", "Mid Y")]
        require(math.dist(coord, [n*.0254 for n in p["at"]]) <= .005 and row["Layer"] == "T" and
                float(row["Rotation"]) % 360 == p["rotation"] and int(row["Pins"]) == len(p["pins"]),
                f"贴片坐标、层或方向不符 {ref}")

    # IPC-D-356A records from this editor. All pads, including N/C pads, must agree.
    ipc = (folder / "Test.ipc").read_text(encoding="utf-8").splitlines()
    require(ipc and ipc[-1].strip() == "999", "IPC 测试文件结尾不完整")
    recorded = {}
    for row in ipc:
        if not row.startswith(("317", "327")) or row[20:26].strip() in ("", "VIA"):
            continue
        key = row[20:26].strip(), row[27:31].strip()
        require(key not in recorded, f"IPC 重复引脚 {key}")
        recorded[key] = row[3:20].strip()
    pins = {(ref, num): net or "N/C" for ref, part in expected.items() for num, net in part["pins"].items()}
    require(recorded == pins, f"IPC 引脚不符 {list(pins.items() ^ recorded.items())[:4]}")
    with zipfile.ZipFile(folder / "Gerber.zip") as gerber:
        files = gerber.namelist()
        require(len(files) == len(set(files)) and gerber.testzip() is None, "Gerber 压缩包不完整")
        custom = [name for name in files if name.endswith(".GCL")]
        if custom:
            require(custom == ["Gerber_CustomLayer1.GCL"], "有未知的自定义光绘层")
            _check_lead_layer(gerber.read(custom[0]).decode("utf-8"), board)
        layers = ["GTL","GBL","GTO","GBO","GTS","GBS","GTP","GKO"]
        for ext in layers:
            paths = [n for n in files if n.endswith("."+ext)]
            require(len(paths) == 1, f"光绘层缺失或重复 {ext}")
            content = gerber.read(paths[0]).decode("utf-8","replace")
            require("M02*" in content and "%MOMM" in content, f"光绘层不完整 {ext}")
            if ext == "GTL":
                check_plot_widths(content, board)
            if ext == "GKO":
                require("%FSLAX45Y45*%" in content, "板框光绘精度与格式不符")
                contour = [(int(x)/1e5, int(y)/1e5) for x,y in re.findall(r"X(-?\d+)Y(-?\d+)D0[12]\*", content)]
                require(len(contour) == 5 and contour[0] == contour[-1], "Gerber 板框未闭合")
                corners = [(x,y) for x in (0,design["width"]*.0254) for y in (0,design["height"]*.0254)]
                require(all(min(math.dist(p,q) for p in contour) < .001 for q in corners), "光绘板框尺寸不符")
        drill_counts = {}
        vias = [(v["x"]*.0254, v["y"]*.0254) for v in board["vias"]]
        for filename, target in (("NPTH_Through", 4), ("PTH_Through", 9+len(vias)), ("PTH_Through_Via", len(vias))):
            content = gerber.read("Drill_" + filename + ".DRL").decode("utf-8")
            holes = [(float(x),float(y)) for x,y in re.findall(r"^X(-?[\d.]+)Y(-?[\d.]+)",content,re.M)]
            require("METRIC" in content and len(holes) == target, f"钻孔数不符 {filename}")
            if filename.startswith("PTH_"):
                require(all(any(math.dist(p,q) < .001 for p in holes) for q in vias), "过孔坐标不符")
            if filename == "NPTH_Through":
                sizes = [float(x) for x in re.findall(r"T\d+C([\d.]+)",content)]
                require(sizes and all(abs(v - 3.2) < .001 for v in sizes), "安装孔不是 3.2 mm")
                for x,y in design["holes"]:
                    require(any(math.dist(p,(x*.0254,y*.0254)) < .001 for p in holes), "安装孔坐标不符")
            drill_counts[filename] = len(holes)
    return {"bom_parts":len(bom),"bom_codes":len(set(bom.values())),"positions":len(pick),
            "ipc_pins":len(pins),"layers":layers,"drills":drill_counts}


def _xy(point):
    return tuple(round(a, 3) for a in point)


def _on(p, t):
    return abs(math.dist(t["a"],p) + math.dist(p,t["b"]) - math.dist(t["a"],t["b"])) < 1e-5


def metrics(board):
    lines = board["lines"]
    acute = []
    for net, side, p in {(t["net"],t["layer"],_xy(t[k])) for t in lines for k in ("a","b")}:
        rays = set()
        for t in lines:
            if t["net"] != net or t["layer"] != side or not _on(p, t):
                continue
            for q in (t["a"],t["b"]):
                if math.dist(p,q) > .001:
                    rays.add(round(math.degrees(math.atan2(q[1]-p[1],q[0]-p[0]))) % 360)
        for a,b in itertools.combinations(sorted(rays),2):
            angle = min(b-a,360+a-b)
            if angle < 90:
                acute.append({"net":net, "mil":list(p), "angle":angle})
    off = 0
    lengths = []
    for t in lines:
        dx, dy = [abs(a-b) for a,b in zip(t["a"], t["b"])]
        off += min(dx,dy,abs(dx-dy)) > .001
        lengths.append(math.hypot(dx,dy)*.0254)
    return {"length_mm":round(sum(lengths),2),"segments":len(lines),
            "short_segments":sum(n < .5 for n in lengths), "acute":acute, "off_axis":off,
            "bottom_tracks":sum(t["layer"] == 2 for t in lines),
            "via_nets":dict(Counter(v["net"] for v in board["vias"])), "vias":len(board["vias"])}


def check_copper(board):
    result = metrics(board)
    require(result["segments"] > 0 and result["vias"] > 0, "无有效布线")
    require(not result["bottom_tracks"] and set(result["via_nets"]) == {"GND"}, "信号走线或过孔占用地平面")
    require(not result["off_axis"] and not result["acute"] and not result["short_segments"],
            "存在小于 90° 的分支、非 45° 线路或不足 0.5 mm 的短段")
    require(sorted((p["net"],p["layer"]) for p in board["pours"]) == [("GND",1),("GND",2)], "双面覆铜不符")
    require(all(t["layer"] == 1 for t in board["lines"]), "存在顶层以外的显式走线")
    require(all(len(c["label"]) == 1 and c["label"][0]["visible"] and
                c["label"][0]["angle"] == 0 and c["label"][0]["size"] >= 30
                for c in board["components"]), "存在隐藏、倾斜或过小的位号")
    return result


def check_routes(board, design):
    """Check actual widths and full centreline coverage even when EDA splits a segment."""
    from .trunks import plan_copper
    proposed = plan_copper(board, design)
    for t in proposed["lines"]:
        t["locked"] = False
    for first, second in ((proposed,board), (board,proposed)):
        for line in first["lines"]:
            require(covered(line,second["lines"]), f"线路位置、层或线宽与规则不符 {line['net']}")
    require(metrics(proposed)["length_mm"] == metrics(board)["length_mm"], "存在缺失或重复走线")
    fields = ("net","x","y","drill","diameter")
    via = lambda v: tuple(v[k] for k in fields)
    require(Counter(map(via,board["vias"])) == Counter(map(via,proposed["vias"])), "过孔位置或孔径不符")


def norm(x):
    if isinstance(x, float):
        return round(x, 3)
    if isinstance(x, list):
        return [norm(v) for v in x]
    if isinstance(x, dict):
        return {k:norm(v) for k,v in x.items()}
    return x


def uncovered(line, candidates):
    """Yield only unshared centreline intervals, also for reversed and merged traces."""
    a,b = line["a"],line["b"]
    dx,dy = b[0]-a[0],b[1]-a[1]
    size = math.hypot(dx,dy)
    if size < 1e-6:
        yield a,b
        return
    spans = []
    for t in candidates:
        if any(t[k] != line[k] for k in ("net","layer","width","locked")):
            continue
        points = [(p[0]-a[0],p[1]-a[1]) for p in (t["a"],t["b"])]
        if any(abs(x*dy-y*dx)/size > .001 for x,y in points):
            continue
        lo,hi = sorted((x*dx+y*dy)/size for x,y in points)
        if hi > 0 and lo < size:
            spans.append((max(0,lo), min(size,hi)))
    def point(pos):
        if pos == 0:
            return a
        if pos == size:
            return b
        return [round(a[0]+dx*pos/size,6), round(a[1]+dy*pos/size,6)]
    progress = 0
    for begin,end in sorted(spans):
        if begin > progress+.001:
            yield point(progress),point(begin)
        progress = max(progress,end)
    if progress < size-.001:
        yield point(progress),b


def covered(line, candidates):
    """The editor may split a line at a new pad without removing any copper."""
    return next(uncovered(line,candidates),None) is None


def compare(before, after):
    kept = {}
    for kind in ("components","holes","outlines","vias","silk","pours"):
        new = keyed(after[kind],"id")
        for item in before[kind]:
            require(norm(new.get(item["id"])) == norm(item),
                    f"改版影响了原有 {kind}，请复核 {item.get('ref',item['id'])}")
        kept[kind] = len(before[kind])
    same = keyed(after["lines"],"id")
    split = 0
    for line in before["lines"]:
        if norm(same.get(line["id"])) != norm(line):
            require(covered(line,after["lines"]), f"原有走线几何或网络变化 {line['net']} {line['id']}")
            split += 1
    kept["lines"] = len(before["lines"])
    old_refs = {c["ref"] for c in before["components"]}
    return {"preserved":kept,"resegmented":split,
            "added_refs":sorted(c["ref"] for c in after["components"] if c["ref"] not in old_refs),
            "added_vias":len(after["vias"])-len(before["vias"]),
            "extra_mm":round(metrics(after)["length_mm"]-metrics(before)["length_mm"],2)}
