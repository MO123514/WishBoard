"""Regression checks for the native exporter's optional footprint fields."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from wishboard.project import dump, filemap, publishable_copy


class DrawingCopy(unittest.TestCase):
    def export(self, entries):
        rows = []
        for i, (kind, data) in enumerate(entries):
            head = {"type": kind, "ticket": i, "id": str(i)}
            rows.append("||".join(json.dumps(d, separators=(",", ":")) for d in (head, data))+"|")
        with TemporaryDirectory() as scratch:
            location = Path(scratch)
            source = location/"Source"
            source.mkdir()
            index = source/"source.eprj3"
            dump(index, {"content": "WishBoard / STM32 sensor node", "profile": {}})
            for f in ("p1.esch2", "board.epcb2"):
                (source/f).write_text("\n".join(rows), encoding="utf-8")
            baseline = filemap(source)
            result = publishable_copy(index, location/"out").parent
            self.assertEqual(filemap(source), baseline)
            self.assertEqual((result/"p1.esch2").read_bytes(), (result/"board.epcb2").read_bytes())
            return [json.loads(s.split("||", 1)[1].removesuffix("|"))
                    for s in (result/"board.epcb2").read_text(encoding="utf-8").splitlines()]

    def test_only_hidden_attributes_get_missing_defaults(self):
        hidden = dict(valueVisible=False, keyVisible=False, bold=True)
        visible = [dict(hidden, keyVisible=True), dict(hidden, valueVisible=True), dict(valueVisible=False)]
        result = self.export([("DOCHEAD", dict(docType="FOOTPRINT")), ("ATTR", hidden),
                              *(("ATTR", v) for v in visible),
                              ("DOCHEAD", dict(docType="PCB")), ("ATTR", hidden)])
        self.assertEqual(result[1], dict(hidden, italic=False))
        self.assertEqual(result[2:5], visible)
        self.assertEqual(result[-1], hidden)

    def test_only_undrilled_surface_pads_get_zero_lead_length(self):
        smd = dict(layerId=1, hole=dict(holeType="ROUND", width=0, height=0),
                   centerX=-29.528, centerY=-0.002, num="2")
        unchanged = [dict(smd, padLen=17), dict(smd, layerId=12),
                     dict(smd, hole=dict(width=10, height=10)), dict(smd, hole={})]
        result = self.export([("DOCHEAD", dict(docType="FOOTPRINT")), ("PAD", smd),
                              *(("PAD", p) for p in unchanged),
                              ("DOCHEAD", dict(docType="PCB")), ("PAD", smd)])
        self.assertEqual(result[1], dict(smd, padLen=0))
        self.assertEqual(result[2:6], unchanged)
        self.assertEqual(result[-1], smd)
