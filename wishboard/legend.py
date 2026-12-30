"""Recognise a specific duplicated footprint legend in a staged WishBoard copy."""
import hashlib
import json
from pathlib import Path
import re
from zipfile import ZipFile

from .checks import require

FOOTPRINT = "LED-SMD_4P-L6.8-W2.4_VEML7700-TR"
# The eight vectors that draw GND and VDD also exist on the document layer.
# Match their actual geometry. Matching just the part number or IDs would be unsafe.
GLYPHS = "ef4a3f412c47cb79643434b7730ca8cc71b27718fbce5909b0cc86bf3dc2d833"


def _matching_rows(rows):
    in_footprint = selected = False
    silk, document = {}, []
    instances = 0
    for i, row in enumerate(rows):
        if not row.startswith(('{"type":"DOCHEAD"', '{"type":"META"', '{"type":"FILL"')):
            continue
        header, raw = row.split("||", 1)
        kind = json.loads(header)["type"]
        data = json.loads(raw.removesuffix("|"))
        if kind == "DOCHEAD":
            in_footprint = data["docType"] == "FOOTPRINT"
            selected = False
        elif kind == "META":
            selected = in_footprint and data.get("title") == FOOTPRINT
            instances += int(selected)
        elif selected and data.get("layerId") == 3:
            silk[i] = data
        elif selected and data.get("layerId") == 13:
            document.append(data.get("path"))
    if instances != 1 or len(silk) != 8:
        return set()
    if any(item.get("locked") is not False or item.get("netName") or item.get("refs")
           or item.get("networkList") or item.get("isBridgingCopper") or item.get("groupId")
           or item.get("fillStyle") != "SOLID" or item.get("path") not in document
           for item in silk.values()):
        return set()
    paths = [item["path"] for item in silk.values()]
    fingerprint = hashlib.sha256(json.dumps(paths, separators=(",", ":")).encode()).hexdigest()
    return set(silk) if fingerprint == GLYPHS else set()


def simplify_staged_legend(index):
    """Only call on a fresh, closed working copy. Unknown footprints pass through."""
    index = Path(index)
    require(json.loads(index.read_text(encoding="utf8")).get("content") == "WishBoard / STM32 sensor node",
            "只能清理本工具生成的工程副本")
    # Both documents embed the same footprint. Leaving either one unmodified
    # can cause the client to reload the old vectors from that document.
    changes = {}
    for ext in ("*.epcb2", "*.esch2"):
        files = list(index.parent.rglob(ext))
        require(len(files) == 1 and not files[0].is_symlink(), "期望独立的单板工程副本")
        rows = files[0].read_text(encoding="utf8").split("\n")
        remove = _matching_rows(rows)
        if not remove:
            return 0
        changes[files[0]] = "\n".join(row for i, row in enumerate(rows) if i not in remove)
    for file, result in changes.items():
        file.write_text(result, encoding="utf8", newline="\n")
    return len(remove)


def _drawing(archive, name):
    """Compare the 4.1.123 plot commands, resolving local aperture numbers."""
    commands, apertures = [], {}
    for line in archive.read(name).splitlines():
        if line.startswith((b"G04 EasyEDA Pro v", b";EasyEDA Pro Client v")):
            continue
        aperture = re.fullmatch(rb"%ADD(\d+)(.+)\*%", line)
        tool = re.fullmatch(rb"G54D(\d+)\*", line)
        if aperture:
            apertures[aperture[1]] = aperture[2]
            continue
        if tool:
            require(tool[1] in apertures, "光绘引用了未定义光圈")
            line = b"SELECT:" + apertures[tool[1]]
        if line:
            commands.append(line)
    return b"\n".join(commands)


def plot_signatures(path):
    """Keep unused aperture declarations and export timestamps out of the comparison."""
    with ZipFile(path) as z:
        files = {name: _drawing(z, name) for name in z.namelist()
                 if name.endswith((".GTL",".GBL",".GTO",".GBO",".GTS",".GBS",".GTP",".GKO",".GDL",".DRL"))}
    top = files.pop("Gerber_TopSilkscreenLayer.GTO")
    require(len(files) == 11, "丝印复核所需的制板图层不完整")
    regions = re.findall(rb"G36\*\n.*?G37\*\n", top, re.S)
    require(len(regions) == top.count(b"G36*") == top.count(b"G37*"), "顶层丝印区域未闭合")
    other = re.sub(rb"G36\*\n.*?G37\*\n", b"", top, flags=re.S)
    sha = lambda data: hashlib.sha256(data).hexdigest()
    return {"layers":{n:sha(v) for n,v in files.items()}, "top_strokes":sha(other),
            "top_regions":[sha(r) for r in regions]}


def compare_plots(before, after):
    from collections import Counter
    require(before["layers"] == after["layers"], "处理丝印时其他制板图层发生变化")
    require(before["top_strokes"] == after["top_strokes"], "顶层丝印文字或封装线条发生额外变动")
    old, new = Counter(before["top_regions"]), Counter(after["top_regions"])
    require(not (new-old) and sum((old-new).values()) == 8, "未能确认仅去除八个重复的丝印图形")
    return {"footprint":FOOTPRINT, "removed_regions":8, "unchanged_layers":len(before["layers"])}
