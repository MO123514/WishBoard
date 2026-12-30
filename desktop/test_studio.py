"""UI contract tests only. The fixture never ships in the desktop executable."""
import json
import io
import zipfile
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from http.client import HTTPConnection
from pathlib import Path

from desktop.launch import server_for
from desktop.studio import Studio, describe
from desktop.review import summary, additions
from desktop.report import snapshot, render
from wishboard.board import circuit
from wishboard.trunks import plan_copper


class ContractFixture:
    calls = 0

    def doctor(self):
        return {"ok": False, "message": "UI 合约测试，不连接 EDA", "version": "fixture"}

    def plan(self, wish, source, provider):
        if provider == "api":
            raise RuntimeError("模型未配置")
        return {"status": "blocked" if "再加一颗" in wish else "ready",
                "summary": "界面测试 · 检查供电、I²C 地址和板框约束。",
                "model": {"name": "UI Test Fixture"},
                "spec": {"input_v": 5, "size_mm": [50, 32], "modules": ["AHT20"]},
                "issues": [], "changes": [], "suggestions": [], "source": source}

    def build(self, preview, output, progress):
        self.calls += 1
        root = Path(output)
        root.mkdir()
        progress("fixture")
        (root / "report.json").write_text("{}", encoding="utf-8")
        return {"ok": True}

    def verify(self, output):
        if not (Path(output) / "report.json").exists():
            raise ValueError("缺少报告")
        return {"ok": True, "checks": {"fixture": True}}


class TestDesktop(unittest.TestCase):
    def test_setup_requires_consent_and_a_known_model(self):
        for data in ({"model":"qwen","mode":"download"}, {"model":"qwen","mode":"download","confirmed":"yes"},
                     {"model":"../qwen","mode":"check"}, {"model":"liquid","mode":"install"}):
            with self.assertRaises(ValueError):
                self.app.start("setup",data)
        self.assertFalse(self.app.job["active"])
        self.assertFalse(self.app.job["paused"])
        with self.assertRaises(ValueError):
            self.app.cancel_download("old")

    def test_check_has_no_network_or_project_write(self):
        with patch("desktop.studio.setup") as configure, patch("desktop.studio.available",return_value=True):
            job=self.run_job("setup",mode="check",model="qwen")
            self.assertFalse(job["error"])
            self.assertTrue(configure.call_args.kwargs["check"])
            self.assertIn("qwen",self.app.state()["local"])
            self.assertEqual(self.app.state()["projects"],[])

    def test_download_can_only_cancel_matching_ticket(self):
        began = threading.Event()
        def download(key,check,report,stop):
            self.assertFalse(check)
            began.set()
            self.assertTrue(stop.wait(4))
            raise RuntimeError("已停止下载")
        with patch("desktop.studio.setup",side_effect=download):
            ticket=self.app.start("setup",dict(mode="download",model="qwen",confirmed=True))["ticket"]
            self.assertTrue(began.wait(2))
            with self.assertRaises(ValueError):
                self.app.cancel_download("another")
            self.app.cancel_download(ticket)
            for _ in range(200):
                if not self.app.job["active"]:
                    break
                time.sleep(.01)
            self.assertEqual(self.app.job["error"],"已停止下载")

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.backend = ContractFixture()
        self.app = Studio(self.root, api=self.backend)

    def run_job(self, action, **params):
        self.app.start(action, params)
        for _ in range(200):
            if not self.app.job["active"]:
                return self.app.job.copy()
            time.sleep(.01)
        self.fail("任务没有退出")

    def test_save_trace_variant_and_restore_defaults(self):
        self.app = Studio(self.root)
        original = self.run_job("plan", wish="5V 温湿度，U1 15 mA，压降 1.3mV，铜厚 0.5oz")["id"]
        prior = self.app.record(original).read_bytes()
        detail = self.app.detail(original)
        self.assertEqual(detail["trace"]["config"]["currents_ma"], {"U1":15})
        params = dict(detail["trace_defaults"], currents_ma={}, net_drop_mv={})
        p = self.app.recalculate({"id":original, "routing":params})
        self.assertEqual(p["trace"]["config"], params)
        self.assertEqual(len(self.app.state()["projects"]),1)
        params["drop_mv"] = .45
        job = self.run_job("tune", id=original, routing=params)
        self.assertFalse(job["error"])
        tuned = self.app.detail(job["id"])
        self.assertEqual(tuned["trace"]["widths_mil"]["output"],18)
        self.assertIn(18, [t["width"] for t in tuned["planned"]["lines"]])
        self.assertEqual(self.app.record(original).read_bytes(),prior)

    def test_import_retains_electrical_spec(self):
        from wishboard.api import plan
        cfg = {"currents_ma":{"U1":14,"U2":.003},"net_drop_mv":{"VIN_5V":.34,"VCC3V3":1.5},
               "copper_um":17.5,"ambient_c":-15,"rise_c":4,"margin_pct":23,"drop_mv":3}
        p = plan("温湿度 5V", provider="rules", routing=cfg)
        q = plan(describe(p["spec"], include_routing=True), provider="rules")
        self.assertEqual(p["trace"], q["trace"])

    def test_import_old_board_recompute_as_new_without_modifying_original(self):
        self.app = Studio(self.root, Path(__file__).resolve().parents[1]/"examples")
        first = self.run_job("example", name="base")
        self.assertFalse(first["error"])
        item = self.app.detail(first["id"])
        self.assertTrue(item["retrospective"])
        self.assertEqual(item["trace"]["stage"],"readback")
        next_plan = self.app.recalculate({"id":first["id"],"routing":{"drop_mv":.45}})
        self.assertIsNone(next_plan["source"])
        self.assertEqual(next_plan["trace"]["widths_mil"]["output"],18)
        self.assertEqual(len(self.app.state()["projects"]),1)

    def test_new_revision_block(self):
        original = self.run_job("plan", wish="温湿度")["id"]
        self.assertEqual(len(self.app.detail(original)["design"]["parts"]), 14)
        self.assertFalse(self.run_job("build", id=original)["error"])
        original_bytes = self.app.record(original).read_bytes()
        blocked = self.run_job("plan", wish="再加一颗", id=original)["id"]
        self.assertEqual(self.app.read(blocked)["origin"], original)
        self.assertIsNone(self.app.detail(blocked)["design"])
        self.assertTrue(self.run_job("build", id=blocked)["error"])
        self.assertTrue(self.run_job("build", id=original)["error"])
        self.assertEqual(self.backend.calls, 1)
        self.assertEqual(original_bytes, self.app.record(original).read_bytes())
        self.assertTrue(self.app.detail(original)["built"])
        self.assertEqual(self.app.detail(original)["files"], ["report"])
        self.assertEqual(len(self.app.state()["projects"]), 2)

    def test_drafts_and_errors(self):
        self.assertTrue(self.run_job("plan", wish="")["error"])
        self.assertTrue(self.run_job("plan", wish="温湿度", provider="api")["error"])
        key = self.run_job("plan", wish="温湿度")["id"]
        revision = self.run_job("plan", wish="加光照", id=key)["id"]
        self.assertIn("AHT20", self.app.read(revision)["wish"])
        self.assertIsNone(self.app.read(revision)["preview"]["source"])
        self.assertEqual(len(self.app.state()["projects"]), 2)
        self.app.record(key).write_text("{")
        self.assertEqual(self.app.state()["broken"], 1)

    def test_path_and_spec_validation(self):
        for key in ("", "not-valid", "../0000000000000000", "a"*32):
            with self.assertRaises(ValueError):
                self.app.record(key)
        with self.assertRaises(ValueError):
            describe({"modules": ["unknown"], "size_mm": [50, 32]})
        with self.assertRaises(ValueError):
            describe({"modules": ["LED"], "size_mm": [0, 1]})

    def test_serial_queue(self):
        fired, release = threading.Event(), threading.Event()
        def doctor():
            fired.set()
            release.wait(1)
            return {}
        self.backend.doctor = doctor
        self.app.start("doctor", {})
        self.assertTrue(fired.wait(1))
        with self.assertRaises(ValueError):
            self.app.start("doctor", {})
        release.set()

    def test_copper_plan_and_increment(self):
        for size in ([50,32],[55,36],[60,40]):
            for modules in (["AHT20"],["VEML7700"],["AHT20","VEML7700","LED"]):
                design = circuit({"size_mm":size,"modules":modules})
                data = plan_copper({"components":design["parts"]},design)
                r = summary(data)
                self.assertEqual(r["other_angles"],0)
                self.assertEqual(r["acute_junctions"],[])
                self.assertEqual(r["bottom_mm"],0)
                self.assertEqual(list(r["via_nets"]),["GND"])
                self.assertGreater(r["segments"],0)
        ref = circuit({"modules":["AHT20"],"size_mm":[50,32]})
        alt = circuit({"modules":["AHT20","VEML7700"],"size_mm":[50,32]})
        initial = plan_copper({"components":ref["parts"]},ref)
        incr = plan_copper({"components":alt["parts"]},alt,old_refs={p["ref"] for p in ref["parts"]})
        merged = {k:initial[k]+incr[k] for k in ("lines","vias")}
        diff = additions(initial,merged)
        self.assertEqual(diff["lines_removed"]+diff["vias_removed"],0)
        self.assertGreater(diff["lines_new"],0)
        self.assertEqual(summary(merged)["acute_junctions"],[])

    def test_shape_audit(self):
        def trace(a,b):
            return {"a":a,"b":b,"net":"I2C_SDA","width":8,"layer":1}
        board={"lines":[trace([0,0],[100,0]), trace([30,0],[40,10])],"vias":[]}
        self.assertEqual(summary(board)["acute_junctions"],
                         [{"net":"I2C_SDA","mil":[30,0],"degrees":45}])
        board["lines"][1]=trace([30,0],[30,10])
        self.assertEqual(summary(board)["acute_junctions"],[])
        original={"lines":[trace([0,0],[100,0])],"vias":[]}
        sliced={"lines":[trace([100,0],[30,0]),trace([30,0],[0,0])],"vias":[]}
        diff=additions(original,sliced)
        self.assertEqual((diff["lines_kept"],diff["lines_removed"],diff["lines_new"]),(1,0,0))
        self.assertEqual(diff["paths"],[])

    def test_increment_on_both_ends_and_inside_merged_trace(self):
        def wire(a,b,**change):
            return dict({"a":[a,0],"b":[b,0],"net":"I2C_SDA","layer":1,"width":8},**change)
        old={"lines":[wire(35,10),wire(50,75),wire(30,20)],"vias":[]}
        new={"lines":[wire(100,0)],"vias":[]}
        delta=additions(old,new)
        self.assertEqual((delta["lines_kept"],delta["lines_new"],delta["lines_removed"]),(3,1,0))
        self.assertEqual([(x["a"][0],x["b"][0]) for x in delta["paths"]],[(100,75),(50,35),(10,0)])
        for change in (dict(width=10),dict(layer=2),dict(net="OTHER"),dict(locked=True)):
            different=additions(old,dict(new,lines=[wire(100,0,**change)]))
            self.assertEqual(different["lines_removed"],3)
            self.assertEqual(different["paths"],[dict(index=0,a=[100,0],b=[0,0])])

    def test_imported_board_has_same_focus_as_the_offline_report(self):
        examples=Path(__file__).resolve().parents[1]/"examples"
        with tempfile.TemporaryDirectory() as scratch:
            app=Studio(Path(scratch),examples=examples)
            app.attach("example",{"name":"light"})
            key=app.job["id"]
            item=app.detail(key)
            self.assertFalse(item["origin"])
            self.assertEqual(sorted(item["added"]),["C7","U4"])
            self.assertEqual(item["diff"]["lines_kept"],63)
            self.assertEqual(len(item["diff"]["paths"]),7)
            self.assertEqual(item["diff"]["vias_new"],1)
            after=json.loads((examples/"light/exports/Board.json").read_text(encoding="utf-8"))
            prior=app.baseline(key)
            self.assertEqual(prior["spec"]["modules"],["AHT20"])
            result=snapshot(after,"增配",before=prior)
            self.assertEqual(item["diff"],result["diff"])
            self.assertNotIn(prior["components"][0]["id"],render([result]))
            self.assertNotIn(after["lines"][0]["id"],json.dumps(result))
            app.attach("example",{"name":"base"})
            self.assertNotIn("diff",app.detail(app.job["id"]))

    def test_partial_failure_preserved(self):
        key=self.run_job("plan",wish="温湿度")["id"]
        root=self.app.output(key)
        root.mkdir()
        sentinel=root/"evidence"
        sentinel.write_text("original")
        self.assertTrue(self.run_job("build",id=key)["error"])
        self.assertEqual(sentinel.read_text(),"original")
        self.assertEqual(self.backend.calls,0)

    def test_private_model_configuration(self):
        cfg = {"model":"sample","url":"http://127.0.0.1:8080/v1","key":"test-credential"}
        self.app.configure(cfg)
        self.assertNotIn(cfg["key"],json.dumps(self.app.state()))
        self.assertFalse(list(self.root.iterdir()))
        for url in ("http://example.test","https://account@example.test","https://example.test?v=1"):
            with self.assertRaises(ValueError):
                self.app.configure(dict(cfg,url=url))
        self.app.configure({"clear":True})
        self.assertFalse(self.app.state()["model"])

    def test_archive_isolated(self):
        key=self.run_job("plan",wish="温湿度")["id"]
        with self.assertRaises(ValueError):
            self.app.archive(key)
        self.assertFalse(self.run_job("build",id=key)["error"])
        (self.root/"private").write_text("private")
        with zipfile.ZipFile(io.BytesIO(self.app.archive(key))) as archive:
            self.assertEqual(archive.namelist(),["WishBoard-"+key[:8]+"/report.json"])

    def test_portable_report_minimal_data(self):
        board={"lines":[{"net":"GND","a":[10,20],"b":[25,20],"width":10,"layer":1,"id":"private-id"}],
               "outlines":[{"layer":11,"path":[0,0,"L",100,0,100,90,0,90,0,0]}],
               "holes":[], "vias":[], "components":[], "account":"private-name"}
        report=render([snapshot(board,"</script><span>")])
        self.assertNotIn("private-id",report)
        self.assertNotIn("private-name",report)
        self.assertNotIn("</script><span>",report)
        self.assertNotIn("{{records}}",report)
        self.assertNotIn("{{tracks.js}}",report)
        self.assertEqual(report.count("</script>"),1)

    def test_offline_width_report_has_only_recomputed_data(self):
        from wishboard.api import trace_report
        root = Path(__file__).resolve().parents[1]
        page = (root/"docs/widths/compare.html").read_text(encoding="utf8")
        entries = json.JSONDecoder().raw_decode(page.split("const records=",1)[1])[0]
        for entry, name in zip(entries, ("widths/strict","base","widths/revision","widths/combined"),strict=True):
            self.assertEqual(entry["trace"],trace_report(root/"examples"/name))
            self.assertNotIn("evidence",entry)
            self.assertNotIn("model",entry)
        self.assertNotIn("{{",page)
        self.assertEqual(page.count("</script>"),1)

    def test_loaded_geometry_kept(self):
        spec={"input_v":5,"size_mm":[50,32],"modules":["AHT20"]}
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        sample=Path(temp.name)
        path=sample/"base"
        path.mkdir()
        self.app.examples=sample
        (path/"manifest.json").write_text(json.dumps({"spec":spec}))
        (path/"report.json").write_text("{}")
        result=self.run_job("example",name="base")
        self.assertFalse(result["error"])
        key=result["id"]
        self.assertNotEqual(self.app.output(key),path)
        (path/"report.json").write_text("different")
        self.assertEqual((self.app.output(key)/"report.json").read_text(),"{}")
        self.assertTrue(self.app.detail(key)["built"])

    def test_loopback(self):
        with server_for(self.app) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                def req(method, name, body=None, **headers):
                    c = HTTPConnection("127.0.0.1", server.server_port, timeout=4)
                    try:
                        c.request(method, name, json.dumps(body or {}) if method=="POST" else None, headers=headers)
                        with c.getresponse() as response:
                            response.read()
                            return response.status
                    finally:
                        c.close()
                key = {"X-Wish-Key": server.key}
                self.assertEqual(req("GET", "/"), 200)
                self.assertEqual(req("GET", "/../studio.py"), 404)
                self.assertEqual(req("POST", "/state"), 403)
                self.assertEqual(req("POST", "/state", Origin="https://example.test", **key), 403)
                self.assertEqual(req("POST", "/state", Host="example.test", **key), 403)
                self.assertEqual(req("POST", "/state", **key), 200)
                self.assertEqual(req("POST", "/file", {"id": "../", "name": "bom"}, **key), 400)
            finally:
                server.shutdown()


if __name__ == "__main__":
    unittest.main()
