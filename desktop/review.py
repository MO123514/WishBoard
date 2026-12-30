"""Read-only route review. Geometric observations never replace native DRC."""
import math
from collections import Counter
from wishboard.audit import covered, metrics, uncovered


def summary(board):
    measured=metrics(board)
    bottom=sum(math.dist(t["a"],t["b"])*.0254 for t in board["lines"] if t["layer"]==2)
    return {"length_mm":measured["length_mm"],"segments":measured["segments"],
            "under_0_5_mm":measured["short_segments"],"bottom_mm":round(bottom,2),
            "vias":measured["vias"],"via_nets":measured["via_nets"],
            "other_angles":measured["off_axis"],
            "acute_junctions":[{"net":a["net"],"mil":a["mil"],"degrees":a["angle"]}
                               for a in measured["acute"]]}


def additions(before, after):
    def tracks(data):
        return [{"locked":False,**t} for t in data["lines"]]
    def hole(v):
        return (v["net"],round(v["x"],3),round(v["y"],3),
                round(v["drill"],3),round(v["diameter"],3))
    a,b=tracks(before),tracks(after)
    c,d=(Counter(map(hole,board["vias"])) for board in (before,after))
    kept=sum(covered(t,b) for t in a)
    # Geometry only. Never include editor IDs, filenames or a copy of the source design.
    paths=[{"index":i,"a":start,"b":end} for i,t in enumerate(b) for start,end in uncovered(t,a)]
    pending=d-c
    vias=[]
    for i,v in enumerate(after["vias"]):
        key=hole(v)
        if pending[key]:
            vias.append(i)
            pending[key]-=1
    previous={item["ref"] for item in before.get("components",[])}
    components=[i for i,item in enumerate(after.get("components",[])) if item["ref"] not in previous]
    return {"lines_kept":kept, "lines_new":len({p["index"] for p in paths}), "lines_removed":len(a)-kept,
            "vias_kept":(c&d).total(), "vias_new":len(vias), "vias_removed":(c-d).total(),
            "paths":paths, "vias":vias, "components":components}


if __name__=="__main__":
    import argparse
    import json
    from pathlib import Path
    parser=argparse.ArgumentParser()
    parser.add_argument("board",type=Path,nargs="+")
    for path in parser.parse_args().board:
        print(path, json.dumps(summary(json.loads(path.read_text("utf-8-sig"))),ensure_ascii=False))
