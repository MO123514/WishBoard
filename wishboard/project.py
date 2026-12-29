"""WishBoard projects are directories. Staging, inspection and public copies."""
from pathlib import Path
import hashlib
import json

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
        for row in path.read_text(encoding="utf-8").split("\n"):
            if row.startswith(('{"type":"DOCHEAD"', '{"type":"PREFERENCE"', '{"type":"PRIMITIVE"')) and "||" in row:
                head, body = row.split("||", 1)
                if body and body != "|":
                    entry = json.loads(body[:-1])
                    kind = json.loads(head)["type"]
                    if kind == "DOCHEAD":
                        entry.pop("user", None)
                        entry["client"] = CLIENT
                    # 4.1.123 can omit UI defaults that its strict validator requires.
                    elif kind == "PREFERENCE":
                        entry.setdefault("preferenceConfig", "")
                    elif kind == "PRIMITIVE":
                        entry.setdefault("display", True)
                    row = head + "||" + json.dumps(entry, ensure_ascii=False, separators=(",", ":")) + "|"
            for identity in identities:
                row = row.replace(identity, OWNER)
            rows.append(row)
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
