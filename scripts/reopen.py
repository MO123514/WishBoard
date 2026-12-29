"""Reopen a disposable copy of a distributed project and compare its live readback."""
import argparse
from pathlib import Path
import shutil
import sys
import tempfile
import uuid

from wishboard.api import verify
from wishboard.audit import compare, check_copper, check_routes
from wishboard.board import circuit
from wishboard.checks import check_drc, check_sheet, check_board, require
from wishboard.editor import execute
from wishboard.project import read, filemap, index_of, digest
from wishboard.workflow import _session, _open


def reopen(source, work=None):
    original = verify(source)
    folder = Path(original["output"])
    index = Path(original["project"])
    before = filemap(folder)
    manifest = read(folder/"manifest.json")
    design = circuit(manifest["spec"])
    saved = read(folder / "exports/Board.json")
    if work:
        work = Path(work).resolve()
        require(not work.is_relative_to(folder), "复核工作区不能在原工程内")
    with tempfile.TemporaryDirectory(prefix="wishboard-recheck-", dir=work) as tmp:
        # Keep the exact files (including the index and directory name).
        copy = Path(tmp)/uuid.uuid4().hex[:8]/index.parent.name
        shutil.copytree(index.parent, copy)
        path = index_of(copy)
        require(filemap(copy) == filemap(index.parent), "副本内容不符")
        with _session(path) as (sid,version):
            _, ctx = _open(sid, copy.name, path)
            schematic = check_sheet(design,execute(sid,"schematic.js",ctx))
            live = execute(sid,"readboard.js",ctx)
            pcb = check_board(design,live)
            routing = check_copper(live)
            check_routes(live,design)
            compare(saved,live)
            compare(live,saved)
            rules = check_drc(execute(sid,"drc.js",ctx,timeout=180))
    require(filemap(folder)==before,"复核过程中源文件发生变化")
    return dict(editor=version, manifest_sha256=digest(folder/"manifest.json"),
                schematic=schematic, pcb=pcb, routing=routing, rules=rules,
                source_unchanged=True, bidirectional_geometry_match=True)


def main():
    import json
    p=argparse.ArgumentParser(description="在专用临时副本中重开工程，执行 DRC 并逐项对照回读图元")
    p.add_argument("source",type=Path)
    p.add_argument("-o","--output",type=Path,help="保存本次核验结果 JSON，需为新文件")
    args=p.parse_args()
    try:
        root=Path(verify(args.source)["output"])
        if args.output:
            require(not args.output.resolve().is_relative_to(root) and not args.output.exists(),
                    "复核结果须保存到原工程外的新文件")
        value = reopen(root)
        text = json.dumps(value,ensure_ascii=False,indent=2)
        print(text)
        if args.output:
            args.output.parent.mkdir(parents=True,exist_ok=True)
            with args.output.open("x",encoding="utf8",newline="\n") as stream:
                stream.write(text+"\n")
        return 0
    except (RuntimeError,OSError,ValueError) as exc:
        print("重开核验失败。"+str(exc),file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
