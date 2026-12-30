"""Portable, offline review of copper readbacks. No model, owner or project IDs."""
import argparse
import base64
import json
import re
from pathlib import Path

from desktop.review import summary, additions


UI = Path(__file__).resolve().parent / "ui"


def fields(item, names):
    return {k:item[k] for k in names.split()}


def snapshot(board, name, planned=False, *, before=None):
    result = {"name":name, "review":summary(board), "planned":planned}
    outline = next(o for o in board["outlines"] if o["layer"] == 11)["path"]
    if outline[:3] != [0,0,"L"] or len(outline) != 11:
        raise ValueError("仅支持本工具的矩形板框。")
    result["size"] = {"width":float(max(outline[3::2])), "height":float(max(outline[4::2]))}
    data = {"holes":[fields(p,"x y hole") for p in board["holes"]],
            "lines":[fields(t,"a b net width layer") for t in board["lines"]],
            "vias":[fields(v,"x y net drill diameter") for v in board["vias"]],
            "components":[]}
    for component in board["components"]:
        entry = fields(component,"ref code")
        entry["pads"] = [fields(p,"x y layer angle net shape num") for p in component["pads"]]
        data["components"].append(entry)
    def check(obj, key=""):
        if isinstance(obj, dict):
            for k,v in obj.items():
                check(v,k)
        elif isinstance(obj,list):
            for val in obj:
                check(val,key)
        elif isinstance(obj,str) and key in ("net","ref","num","code"):
            if not re.fullmatch(r"[a-zA-Z0-9_+.$-]{0,80}",obj):
                raise ValueError("不支持的网络或位号格式")
        elif isinstance(obj,str) and key in ("shape","hole"):
            if not obj.isalpha():
                raise ValueError("焊盘形状无效")
        elif type(obj) not in (int,float) or not -100000<obj<100000:
            raise ValueError("坐标或焊盘参数无效")
    check(data)
    result["board"] = data
    if before is not None:
        diff = additions(before, board)
        check(diff)
        result["diff"] = diff
    return result


def render(entries, *, show_widths=False):
    doc = (UI / "report.html").read_text(encoding="utf8")
    for name in ("style.css","widths.css","views.js","tracks.js","widths.js"):
        content = (UI/name).read_text(encoding="utf8")
        if name == "widths.js":
            content = content.split("function editWidths(",1)[0]
        doc = doc.replace("{{"+name+"}}",content)
    doc = doc.replace("{{show_widths}}",json.dumps(show_widths))
    logo = base64.b64encode((UI/"mark.svg").read_bytes()).decode()
    doc = doc.replace("{{logo}}",logo)
    text = json.dumps(entries, ensure_ascii=True, allow_nan=False, separators=(",",":"))
    return doc.replace("{{records}}",text.replace("<",r"\u003c"))


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("file",nargs="+",type=Path)
    parser.add_argument("--title",action="append",default=[])
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--widths",action="store_true", help="离线复核完整工程并嵌入逐网计算")
    opts=parser.parse_args()
    records=[]
    for i,path in enumerate(opts.file):
        title=opts.title[i] if i<len(opts.title) else "设计 "+str(i+1)
        baseline = path.parent.parent / "evidence" / "before.json"
        old = None
        if path.name == "Board.json" and path.parent.name == "exports" and baseline.is_file():
            if baseline.is_symlink() or not baseline.resolve().is_relative_to(path.parent.parent.resolve()):
                raise ValueError("改版前的回读文件超出工程目录。")
            old = json.loads(baseline.read_text(encoding="utf-8-sig"))
        record = snapshot(json.loads(path.read_text(encoding="utf-8-sig")),title,before=old)
        if opts.widths:
            from wishboard.api import trace_report
            if path.name != "Board.json" or path.parent.name != "exports":
                raise ValueError("线宽对比需要完整工程内的 exports/Board.json。")
            record["trace"] = trace_report(path.parent.parent)
            record["retrospective"] = not (path.parent/"TraceWidths.json").is_file()
        records.append(record)
    if opts.output.suffix.lower()!=".html" or opts.output.exists():
        raise ValueError("请选择尚不存在的 HTML 文件。")
    opts.output.parent.mkdir(parents=True,exist_ok=True)
    opts.output.write_text(render(records, show_widths=opts.widths), encoding="utf8",newline="\n")
    print("Report",opts.output)


if __name__=="__main__":
    main()
