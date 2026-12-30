"""Exercise the footprint filter against the documented VEML7700 artwork."""
import json
from copy import deepcopy
import unittest
from pathlib import Path

from wishboard.legend import FOOTPRINT, _matching_rows, compare_plots, plot_signatures
from wishboard.checks import CheckError
from wishboard.project import read

ROOT = Path(__file__).resolve().parents[1]


def record(kind, data):
    return json.dumps({"type":kind},separators=(",",":")) + "||" + json.dumps(data) + "|"


class Legend(unittest.TestCase):
    def setUp(self):
        pcb=next((ROOT/"examples/light/project").rglob("*.epcb2"))
        lines=pcb.read_text(encoding="utf8").splitlines()
        active=False
        letters=[]
        for row in lines:
            if row.startswith('{"type":"DOCHEAD"'):
                active=False
            elif row.startswith('{"type":"META"') and FOOTPRINT in row:
                active=True
            elif active and row.startswith('{"type":"FILL"'):
                h,b=row.split("||",1)
                obj=json.loads(b.removesuffix("|"))
                if obj["layerId"]==13 and json.loads(h)["id"] in {f"e{n}" for n in range(26,34)}:
                    letters.append(obj)
        self.assertEqual(len(letters),8)
        self.header=[record("DOCHEAD",{"docType":"FOOTPRINT"}),record("META",{"title":FOOTPRINT})]
        self.glyphs=[record("FILL",dict(obj,layerId=3)) for obj in letters]
        self.doc=[record("FILL",obj) for obj in letters]

    def test_only_exact_duplicates(self):
        rows=self.header+self.glyphs+self.doc+[record("DOCHEAD",{"docType":"PCB"})]+self.glyphs
        self.assertEqual(_matching_rows(rows),set(range(2,10)))
        self.assertFalse(_matching_rows(self.header+self.doc))
        self.assertFalse(_matching_rows(self.header+self.glyphs+self.doc[:-1]))
        self.assertFalse(_matching_rows(self.header+self.glyphs[:-1]+self.doc))
        self.assertFalse(_matching_rows(self.header+self.glyphs+self.doc+self.header))
        self.assertFalse(_matching_rows([self.header[0]]+self.glyphs+self.doc))

    def test_unknown_shapes_and_locked_art_stay(self):
        for field,value in (("locked",True),("refs",["anchor"]),("netName","SIGNAL"),
                            ("path",[[0,0,"L",1,1]])):
            doc=[*self.doc]
            glyphs=[*self.glyphs]
            for lines in (doc,glyphs):
                data=json.loads(lines[0].split("||",1)[1][:-1])
                data[field]=value
                lines[0]=record("FILL",data)
            self.assertFalse(_matching_rows(self.header+glyphs+doc),field)

    def test_real_gerber_comparison_and_mismatch(self):
        for root in (ROOT/"examples/light",ROOT/"examples/liquid/light"):
            before=read(root/"evidence/legend-before.json")
            after=plot_signatures(root/"exports/Gerber.zip")
            self.assertEqual(compare_plots(before,after),read(root/"manifest.json")["checks"]["legend"])
            self.assertEqual((len(before["top_regions"]),len(after["top_regions"])),(9,1))
            for key in ("layers","top_strokes","top_regions"):
                mismatch=deepcopy(after)
                if key=="layers":
                    mismatch[key]["Gerber_TopLayer.GTL"]="changed"
                elif key=="top_strokes":
                    mismatch[key]="changed"
                else:
                    mismatch[key]=[]
                with self.assertRaises(CheckError):
                    compare_plots(before,mismatch)
