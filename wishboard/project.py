"""WishBoard projects are directories. Staging, inspection and public copies."""
from pathlib import Path
import hashlib
import json
import re

from .checks import require
from .editor import call

SOURCE_TYPES = (".esch2", ".epcb2", ".ecfg", ".epan2", ".evar")
OWNER = "0" * 32
CLIENT = "0" * 16


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def dump(path, obj):
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                          encoding="utf-8", newline="\n")


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def filemap(root):
    root = Path(root)
    return {p.relative_to(root).as_posix(): digest(p) for p in sorted(root.rglob("*")) if p.is_file()}


def index_of(folder):
    files = list(Path(folder).glob("*.eprj3"))
    require(len(files) == 1, "工程目录应含一个 .eprj3 索引")
    return files[0]


def _complete_canvas(rows):
    """Add missing view defaults in the exported copy only. Units and geometry stay intact."""
    start = None
    section = ""
    ticket = 0
    has_canvas = False
    for pos in range(len(rows)+1):
        line = rows[pos] if pos < len(rows) else ""
        if line.startswith('{"type":"CANVAS"'):
            has_canvas = True
        if pos < len(rows) and not line.startswith('{"type":"DOCHEAD"'):
            continue
        if start is not None and not has_canvas and section in ("PANEL", "SCH_PAGE"):
            view = dict(originX=0, originY=0)
            if section == "PANEL":
                # TPanelCanvas is the editor's empty acrylic-panel document, not the PCB.
                view.update(material="acrylic", thickness="0.8mm", print="Bottom Side", craft="Transparent",
                            coverColor="white", width="393mm", height="579mm", desc="",
                            orderWidth="0mm", orderHeight="0mm")
            else:
                view.update(yAxisDirection="up")
            header = dict(type="CANVAS", ticket=ticket, id="CANVAS")
            encode = lambda obj: json.dumps(obj, separators=(",", ":"))
            rows.insert(start+1, encode(header)+"||"+encode(view)+"|")
            # The exporter handles one schematic page or panel per file.
            return
        if line:
            head, body = line.split("||", 1)
            start, has_canvas = pos, False
            ticket = json.loads(head)["ticket"]
            section = json.loads(body.removesuffix("|"))["docType"]


def publishable_copy(index, target, name=None):
    """Strip account-level fields from copies of our own generated projects only."""
    src = Path(index)
    meta = read(src)
    require(meta.get("content") == "WishBoard / STM32 sensor node", "仅支持本工具创建的工程")
    title = name or src.parent.name
    dest = Path(target) / title
    require(title.isascii() and title.replace("-", "").isalnum(), "工程名只允许英文、数字和连字符")
    require(not dest.exists(), "复制目标已存在")
    dest.mkdir(parents=True)
    identities = {meta.get(k) for k in ("owner_uuid", "creator_uuid", "modifier_uuid")}
    identities.discard(None)
    identities.discard("")
    identities.discard(OWNER)
    meta["name"] = title
    for key in ("owner_uuid", "creator_uuid", "modifier_uuid"):
        meta[key] = OWNER
    meta["profile"]["owner"] = {"uuid": OWNER}
    new_index = dest / (title.lower()+".eprj3")
    dump(new_index, meta)
    for path in sorted(src.parent.rglob("*")):
        require(not path.is_symlink(), "请移除工程中的链接再导出")
        if not path.is_file() or path.suffix not in SOURCE_TYPES:
            continue
        out = dest / path.relative_to(src.parent)
        out.parent.mkdir(parents=True, exist_ok=True)
        rows = []
        section = None
        for row in path.read_text(encoding="utf-8").split("\n"):
            # Incremental projects may already have a neutral owner. A newly
            # inserted library item can still carry "part UUID|account UUID".
            if row.startswith('{"type":"META"'):
                row = re.sub(r'("source"\s*:\s*"[\da-fA-F]{32}\|)[\da-fA-F]{32}(")',
                             lambda match: match[1]+OWNER+match[2], row)
            hidden_attr = (section == "FOOTPRINT" and row.startswith('{"type":"ATTR"')
                           and '"valueVisible":false' in row and ('"bold":' not in row or '"italic":' not in row))
            missing_length = section == "FOOTPRINT" and row.startswith('{"type":"PAD"') and '"padLen":' not in row
            defaults = row.startswith(('{"type":"DOCHEAD"', '{"type":"PREFERENCE"',
                                       '{"type":"PRIMITIVE"', '{"type":"TEXT"'))
            if (hidden_attr or missing_length or defaults) and "||" in row:
                head, body = row.split("||", 1)
                if body and body != "|":
                    # The last record in a native document can omit the separator.
                    entry = json.loads(body.removesuffix("|"))
                    kind = json.loads(head)["type"]
                    if kind == "DOCHEAD":
                        section = entry["docType"]
                        entry.pop("user", None)
                        entry["client"] = CLIENT
                    # 4.1.123 can omit UI defaults that its strict validator requires.
                    elif kind == "PREFERENCE":
                        entry.setdefault("preferenceConfig", "")
                    elif kind == "PRIMITIVE":
                        entry.setdefault("display", True)
                    elif kind == "TEXT" and section == "SCH_PAGE":
                        entry.setdefault("strikeout", False)
                    elif hidden_attr and entry.get("keyVisible") is False and entry.get("valueVisible") is False:
                        # Some footprint revisions omit style fields on invisible labels.
                        entry.setdefault("bold", False)
                        entry.setdefault("italic", False)
                    elif missing_length and entry.get("layerId") == 1 and all(
                            (entry.get("hole") or {}).get(k) == 0 for k in ("width", "height")):
                        # A surface pad with no drilled lead has zero pin length.
                        entry["padLen"] = 0
                    row = head + "||" + json.dumps(entry, ensure_ascii=False, separators=(",", ":"))
                    if body.endswith("|"):
                        row += "|"
            for identity in identities:
                row = row.replace(identity, OWNER)
            rows.append(row)
        if path.suffix in (".esch2", ".epan2"):
            _complete_canvas(rows)
        out.write_text("\n".join(rows), encoding="utf-8", newline="\n")
    require(len(list(dest.rglob("*.epcb2"))) == 1 and len(list(dest.rglob("*.esch2"))) == 1,
            "工程页数不符")
    return new_index


def validate_format(index):
    result = {}
    root = index.parent
    for ext in (".esch2", ".epcb2", ".epan2", ".ecfg"):
        files = list(root.rglob("*" + ext))
        for file in files:
            report = call("format", "validate", "--file", file)
            require(report.get("ok") is True, "工程格式错误 " + file.name + " " + str(report.get("problems"))[:420])
            result[file.relative_to(root).as_posix()] = {k: report[k] for k in ("ok", "summary", "problems")}
    return result


def check_links(index):
    """Resolve page → schematic → board and PCB → board across the folder."""
    profile = read(index)["profile"]
    require(profile["owner"]["uuid"] == OWNER, "工程仍含账户所有者标识")
    require(len(profile["boards"]) == 1, "工程应含一块板")
    board_id = next(iter(profile["boards"]))
    require(profile["boards"][board_id]["uuid"] == board_id, "板标识异常")
    docs = {}
    for ext, kind, group in ((".esch2","SCH_PAGE","sheets"), (".ecfg","SCH","schematics"),
                             (".epcb2","PCB","pcbs"), (".epan2","PANEL","panels")):
        paths = list(index.parent.rglob("*"+ext))
        require(len(paths)==1 and len(profile[group])==1, f"{kind} 索引不唯一")
        active = False
        for line in paths[0].read_text(encoding="utf-8").split("\n"):
            if line.startswith('{"type":"META"'):
                source = json.loads(line.split("||",1)[1].removesuffix("|")).get("source")
                if isinstance(source,str) and "|" in source:
                    require(source.rsplit("|",1)[-1] == OWNER, "器件库来源仍含账户标识")
            if line.startswith('{"type":"DOCHEAD"'):
                header = json.loads(line.split("||",1)[1].removesuffix("|"))
                require("user" not in header and header.get("client") == CLIENT, "工程文档仍含用户或客户端标识")
                active = header["docType"] == kind
                if active:
                    require(header["uuid"] in profile[group] and kind not in docs, f"{kind} 引用不匹配")
                    docs[kind] = {"uuid":header["uuid"]}
            elif active and line.startswith('{"type":"META"'):
                docs[kind]["meta"] = json.loads(line.split("||",1)[1].removesuffix("|"))
        require("meta" in docs.get(kind,{}), f"{kind} 元数据缺失")
    require(docs["SCH_PAGE"]["meta"]["schematic"] == docs["SCH"]["uuid"] ==
            profile["sheets"][docs["SCH_PAGE"]["uuid"]]["schematic_uuid"], "图页与原理图不匹配")
    for kind,group in (("SCH","schematics"),("PCB","pcbs")):
        require(docs[kind]["meta"]["board"] == board_id == profile[group][docs[kind]["uuid"]]["board"],
                f"{kind} 与板引用不匹配")
