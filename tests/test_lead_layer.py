"""Check the two non-copper lead shapes against physical pad positions."""
from pathlib import Path
import unittest

from wishboard.audit import _check_lead_layer
from wishboard.checks import CheckError
from wishboard.project import read


def rectangle(x, y):
    right, top = x+30000, y+70000
    return "\n".join(["G36*", f"G01X{x}Y{y}D02*", f"G01X{right}Y{y}D01*",
                      f"G01X{right}Y{top}D01*", f"G01X{x}Y{top}D01*",
                      f"G01X{x}Y{y}D01*", "G37*"])


class LeadLayer(unittest.TestCase):
    def test_only_two_closed_polygons_with_one_per_pad(self):
        root = Path(__file__).resolve().parents[1]
        board = read(root/"examples/limits/low/exports/Board.json")
        led = next(c for c in board["components"] if c["ref"] == "D1")
        a, b = [rectangle(round(p["x"]*2540)-15000, round(p["y"]*2540)-35000)
                for p in led["pads"]]
        header, end = "%FSLAX45Y45*%\n%MOMM*%\n", "\nM02*"
        _check_lead_layer(header+a+b+end, board)
        for issue in (a, b+b, a+b+a, a+rectangle(0,0), a+b.replace("D02","D01"),
                      a+b+"G01X24Y61D01*", a+b.replace("G37*", "X21Y86D03*\nG37*")):
            with self.subTest(issue=issue), self.assertRaises(CheckError):
                _check_lead_layer(header+issue+end, board)
        with self.assertRaises(CheckError):
            _check_lead_layer(header+a+b+end, read(root/"examples/light/exports/Board.json"))
