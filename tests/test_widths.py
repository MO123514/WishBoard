"""Independent arithmetic, routing and sealed design checks. No editor or model required."""
import json
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from wishboard import api, electrical, planner, trace_report, widths
from wishboard.__main__ import main
from wishboard.audit import check_plot_widths
from wishboard.board import circuit
from wishboard.checks import CheckError
from wishboard.project import digest, dump, read
from wishboard.trunks import plan_copper

BASE = Path(__file__).resolve().parents[1] / "examples" / "base"


def plan(wish="5V 温湿度", **cfg):
    return api.plan(wish, provider="rules", routing=cfg or None)


def net(result, name):
    return next(n for n in result["trace"]["nets"] if n["net"] == name)


class Formulas(unittest.TestCase):
    def test_reference_cross_section(self):
        # 10 mil wide, 1.5 mil thick. Invert a synthetic current at 15 K rise.
        current_a = .048 * 15**.44 * 15**.725
        self.assertAlmostEqual(electrical.thermal_mil(current_a*1000, 38.1, 15), 10)
        self.assertAlmostEqual(electrical.thermal_mil(current_a*1000, 76.2, 15), 5)
        self.assertGreater(electrical.thermal_mil(current_a*1000, 38.1, 10), 10)

    def test_hot_resistance(self):
        rho = electrical.copper_rho(15, 5)
        self.assertAlmostEqual(rho, 1.7241e-8, places=14)
        # 25.4 mm by 10 mil = 100 squares of 35 µm copper.
        self.assertAlmostEqual(electrical.resistance_ohm(25.4, 10, 35, rho), .04926)
        self.assertAlmostEqual(electrical.copper_rho(65, 5)/rho, 1.195)

    def test_budget_margin_applied_once(self):
        p = plan("5V 温湿度、光照、LED")
        t = p["trace"]
        resistors = (1/4.7*2 + 1/10 + 1) * 3.3*1.02/.99
        expected = (10+2+.1+.1+2+resistors)*1.25
        self.assertAlmostEqual(t["output_ma"], expected)
        self.assertAlmostEqual(t["input_ma"], expected + .00375)
        self.assertEqual(net(p, "LED_A")["current_ma"], net(p, "LED_IO")["current_ma"])
        self.assertEqual(len(t["nets"]), 12)
        self.assertEqual(sum(p["ref"]=="R4" for p in t["loads"]), 1)
        self.assertEqual(next(x for x in t["loads"] if x["ref"]=="U3")["kind"], "设计预留")

    def test_path_drop_and_tree_taps(self):
        p = plan("5V 温湿度、光照、LED", currents_ma={"U3":3.2, "U4":.9}, margin_pct=30)
        ps = {n["to"]: n for n in net(p,"VCC3V3")["paths"]}
        # Bus current falls after the pull-ups, AHT20 and VEML7700 tap off.
        currents = [l["current_ma"] for l in ps["J2.1"]["legs"] if l["section"] == "bus"]
        self.assertEqual(len(currents), 4)
        for actual, expected in zip(currents[1:], (4.2,1,.1)):
            self.assertAlmostEqual(actual, expected*1.3)
        self.assertAlmostEqual(ps["U3.2"]["legs"][-1]["current_ma"], 3.2*1.3)
        self.assertAlmostEqual(ps["U4.2"]["legs"][-1]["current_ma"], 1.3)
        for path in ps.values():
            mv = sum(x["current_ma"] * 1.7241e-8 * 1.0585 * x["length_mm"]/1000 /
                     (35e-6 * x["width_mil"]*.0000254) for x in path["legs"])
            self.assertAlmostEqual(path["drop_mv"], mv)

    def test_inputs_fail_closed(self):
        for data in ({"drop_mv":0}, {"margin_pct":-1}, {"drop_mv":float("inf")},
                     {"copper_um":True}, {"rise_c":-1}, {"ambient_c":float("nan")},
                     {"drop_mV":.5}, {"currents_ma":{"U4":1}}, {"currents_ma":{"U1":0}},
                     {"currents_ma":{"Z2":12}}, {"net_drop_mv":{"BAD":.4}},
                     {"net_drop_mv":{"VIN_5V":"5"}}, {"net_drop_mv":False}):
            with self.subTest(data=data), self.assertRaises(CheckError):
                plan(**data)

    def test_natural_language_scope(self):
        p = plan("5V 供电，测光照，环境温度 25℃，铜厚 0.5 oz，允许温升 10 °C，"
                 "U1 电流 0.015 A，U4 100 µA，压降 5mV，VCC3V3 压降 1.3mV，VIN_5V 压降 1mV")
        self.assertEqual(p["status"], "ready")
        self.assertEqual(p["spec"]["modules"], ["VEML7700"])
        c = p["trace"]["config"]
        self.assertEqual(c["copper_um"], 17.5)
        self.assertEqual(c["currents_ma"], {"U1":15, "U4":.1})
        self.assertEqual(c["net_drop_mv"], {"VCC3V3":1.3, "VIN_5V":1})
        self.assertEqual(c["drop_mv"], 5)
        self.assertEqual(plan("5V 温湿度，3.3V 压降 0.00045V")["trace"]["widths_mil"]["output"], 18)
        for text in ("铜厚 1oz，铜厚 2oz", "温升10", "电流20mA", "压降 5"):
            with self.subTest(text=text), self.assertRaises(CheckError):
                plan("5V 光照，"+text)


class Routing(unittest.TestCase):
    def test_width_changes_in_editor_data(self):
        for drop, expected in ((5,16), (.45,18), (.42,21)):
            p = plan(drop_mv=drop)
            d = circuit(p["spec"])
            actual = plan_copper({"components":d["parts"]}, d)
            widths_used = {line["width"] for line in actual["lines"] if line["net"]=="VCC3V3"}
            self.assertEqual(widths_used, {12, expected})
            self.assertLessEqual(net(p,"VCC3V3")["drop_mv"], drop)
            self.assertEqual({n["net"] for n in p["trace"]["nets"]}, {line["net"] for line in actual["lines"]})
            self.assertTrue(all("section" not in t for t in actual["lines"]))

    def test_thickness_current_temperature_independently_change_copper(self):
        baseline = plan(drop_mv=1)
        thin = plan(copper_um=17.5,drop_mv=1)
        self.assertAlmostEqual(net(thin,"VIN_5V")["drop_mv"],2*net(baseline,"VIN_5V")["drop_mv"])
        more = plan(copper_um=17.5,drop_mv=1,currents_ma={"U1":12})
        self.assertGreater(more["trace"]["widths_mil"]["output"],thin["trace"]["widths_mil"]["output"])
        warm = plan(drop_mv=.5,ambient_c=55)
        self.assertGreater(warm["trace"]["widths_mil"]["output"],baseline["trace"]["widths_mil"]["output"])
        # Mathematical stress test of the thermal bound, not a suggested operating point.
        t = plan(copper_um=17.5, rise_c=.01, currents_ma={"U1":18})
        self.assertEqual(t["status"], "ready")
        self.assertEqual(t["trace"]["widths_mil"]["mcu"],13)
        self.assertEqual(t["trace"]["widths_mil"]["mcu_g"],14)
        self.assertIn("温升", [s["reason"] for s in net(t,"GND")["sections"]])

    def test_signal_limit_targets_one_net(self):
        p = plan(net_drop_mv={"UART_TX":.026})
        self.assertEqual(p["status"], "ready")
        self.assertGreater(p["trace"]["widths_mil"]["UART_TX"],8)
        self.assertEqual(p["trace"]["widths_mil"]["UART_RX"],8)
        self.assertEqual(net(p,"UART_RX")["target_mv"],5)

    def test_impossible_demands_cannot_build(self):
        for cfg, reason in (({"drop_mv":.1},"压降"),({"currents_ma":{"U1":200}},"U2"),
                            ({"currents_ma":{"U1":85}},"100 mA"),
                            ({"rise_c":.01,"copper_um":17.5,"currents_ma":{"U1":20}},"温升")):
            p = plan(**cfg)
            self.assertEqual(p["status"], "blocked")
            self.assertIn(reason, p["summary"])
            with self.assertRaises(CheckError), patch("wishboard.workflow.run") as run:
                api.build(p, "should-never-run")
            run.assert_not_called()

    def test_reviewed_plan_cannot_be_relabelled(self):
        p = plan(drop_mv=.45)
        p["trace"]["widths_mil"]["output"] = 16
        p["fingerprint"] = planner.signature(p)
        with self.assertRaisesRegex(CheckError,"线宽方案"):
            api.build(p, "unused")

    def test_legacy_revision_checks_locked_width(self):
        p = api.plan("加光照", BASE, provider="rules", routing={"drop_mv":.45})
        self.assertEqual(p["status"],"blocked")
        self.assertIn("原线锁定", p["summary"])
        q = api.recalculate(p, {"drop_mv":.5})
        self.assertEqual(q["status"],"ready")
        self.assertEqual(q["spec"]["width_locks"]["output"],16)
        self.assertEqual(p["model"],q["model"])

    def test_cli_roundtrip(self):
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            file = Path(tmp)/"a.json"
            self.assertEqual(main(["plan","5V 温湿度","--provider","rules","--copper-um","35",
                                   "--current-ma","U1=10","--net-drop-mv","VCC3V3=0.45","-o",str(file)]),0)
            p = read(file)
            self.assertEqual(p["trace"]["widths_mil"]["output"],18)
            self.assertEqual(p["fingerprint"], planner.signature(p))
            with patch("wishboard.workflow.run",return_value={"ok":True}) as run:
                self.assertEqual(main(["build",str(file),"-o",str(Path(tmp)/"out")]),0)
            run.assert_called_once()
            out=StringIO()
            with redirect_stdout(out):
                self.assertEqual(main(["widths",str(BASE),"--json"]),0)
            self.assertEqual(json.loads(out.getvalue())["stage"],"readback")


class Evidence(unittest.TestCase):
    def test_three_editor_readbacks_include_the_sized_widths(self):
        names = (("strict", 10, 18, 12), ("combined", 12, 22, 13), ("revision", 10, 18, 12))
        for name, count, out, mcu in names:
            with self.subTest(name=name):
                folder = BASE.parent/"widths"/name
                reopened = read(BASE.parents[1]/"cases"/"widths"/(name+"-reopen.json"))
                self.assertEqual(reopened["manifest_sha256"],digest(folder/"manifest.json"))
                result = api.verify(folder)
                self.assertEqual(result["checks"]["rules"],reopened["rules"])
                self.assertTrue(reopened["source_unchanged"] and reopened["bidirectional_geometry_match"])
                report = read(result["files"]["widths"])
                self.assertEqual(len(report["nets"]),count)
                self.assertEqual(report["widths_mil"]["output"],out)
                self.assertEqual(report["widths_mil"]["mcu"],mcu)
                self.assertTrue(all(n["drop_mv"]<=n["target_mv"] for n in report["nets"]))
                self.assertEqual(result["checks"]["trace"],widths.metrics(report))
                actual = read(result["files"]["board"])["lines"]
                self.assertEqual({l["width"] for l in actual if l["net"]=="VCC3V3"}, {12,mcu,out})
        self.assertEqual(result["checks"]["revision"]["preserved"]["lines"],63)

    def test_tight_source_cannot_silently_rewrite_existing_tracks(self):
        source = BASE.parent/"widths"/"strict"
        p = api.plan("加光照", source, provider="rules")
        self.assertEqual(p["status"], "blocked")
        self.assertIn("原线锁定",p["summary"])
        self.assertEqual(p["trace"]["widths_mil"]["output"],18)
        q = api.recalculate(p, {"drop_mv":.5})
        self.assertEqual(q["status"], "ready")
        self.assertEqual(q["trace"]["widths_mil"]["output"],18)
        self.assertTrue(net(q,"VCC3V3")["sections"][0]["locked"])

    def test_legacy_offline_readback_and_corrupt_width(self):
        for name in ("base","light","limits/high"):
            root = BASE.parent/name
            result = api.trace_report(root)
            self.assertTrue(all(n["readback"] for n in result["nets"]))
            self.assertFalse(result["issues"])
        b = read(BASE/"exports/Board.json")
        b["lines"][0]["width"] += 1
        with self.assertRaisesRegex(CheckError,"回读"):
            widths.analyze(circuit(b["spec"]), b, readback=True)

    def test_invalid_plot_diameter_or_coordinate(self):
        with ZipFile(BASE/"exports/Gerber.zip") as z:
            g = z.read(next(p for p in z.namelist() if p.endswith(".GTL"))).decode()
        b = read(BASE/"exports/Board.json")
        check_plot_widths(g,b)
        for changed in (g.replace("C,0.508*%", "C,0.408*%"),g.replace("G04 Track Start*", "G04 Track Ignore*")):
            self.assertNotEqual(changed,g)
            with self.assertRaises(CheckError):
                check_plot_widths(changed,b)
        b["lines"][0]["a"][0] += 1
        with self.assertRaises(CheckError):
            check_plot_widths(g,b)

    def test_recompute_both_reports(self):
        b = read(BASE/"exports/Board.json")
        design = circuit(b["spec"])
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"exports").mkdir()
            self.assertEqual(trace_report.export(root, design, b), trace_report.verify(root, design, b))
            p = root/trace_report.FILES["widths"]
            doc = root/trace_report.FILES["widths_md"]
            body=doc.read_text(encoding="utf8")
            data=read(p)
            for n in data["nets"]:
                self.assertIn("### "+n["net"],body)
            doc.write_text(body.replace("mA","A"),encoding="utf8")
            with self.assertRaisesRegex(CheckError,"依据"):
                trace_report.verify(root, design, b)
            doc.write_text(body,encoding="utf8")
            data["nets"][0]["drop_mv"]=0
            dump(p,data)
            with self.assertRaisesRegex(CheckError,"复算"):
                trace_report.verify(root, design, b)


if __name__ == "__main__":
    unittest.main()
