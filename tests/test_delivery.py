"""Use real, sanitized readbacks and mutate copies to exercise failure paths."""
import copy
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from wishboard.api import plan, verify, build
from wishboard.audit import check_copper, compare, check_routes
from wishboard.board import circuit
from wishboard.checks import CheckError, check_drc, check_board, check_sheet
from wishboard.local_intent import local_prompt, local_selection
from wishboard.models import CATALOG
from wishboard.planner import make_plan
from wishboard.project import read, filemap, dump, digest, check_links, publishable_copy
from firmware.build import configuration

REPO=Path(__file__).resolve().parents[1]
BASE=REPO/"examples/base"
LIGHT=REPO/"examples/light"


class Delivery(unittest.TestCase):
    def test_public_comparison_uses_the_distributed_readbacks(self):
        from desktop.report import snapshot
        page=(REPO/"docs/layout/compare.html").read_text(encoding="utf8")
        rows=json.JSONDecoder().raw_decode(page.split("const records=",1)[1])[0]
        self.assertEqual(len(rows),4)
        for i,name in enumerate(("light","base")):
            before=read(LIGHT/"evidence/before.json") if name=="light" else None
            self.assertEqual(rows[i],snapshot(read(REPO/"examples"/name/"exports/Board.json"),
                                              rows[i]["name"],before=before))
            self.assertEqual(rows[i+2]["board"],read(REPO/"docs/layout"/f"early-{name}.json"))

    def test_board_size_limits_and_reverse_edit(self):
        folder=REPO/"examples/limits"
        for name, mm, parts in (("low",[46,30],16),("low-revision",[46,30],18),("high",[65,45],18)):
            info=read(folder/name/"manifest.json")
            live=read(REPO/"cases/results/limits"/f"reopen-{name}.json")
            self.assertEqual(live["manifest_sha256"],digest(folder/name/"manifest.json"))
            self.assertTrue(live["source_unchanged"] and live["bidirectional_geometry_match"])
            for key in ("schematic","pcb","rules","routing"):
                self.assertEqual(live[key],info["checks"][key])
            self.assertEqual(info["spec"]["size_mm"],mm)
            self.assertTrue(configuration(verify(folder/name))["WB_LED"])
            self.assertEqual(info["checks"]["pcb"]["parts"],parts)
            self.assertEqual(info["checks"]["rules"]["ratlines"],0)
            self.assertEqual(info["checks"]["routing"]["short_segments"],0)
        edit=read(folder/"low-revision/manifest.json")
        self.assertEqual(edit["source_id"],digest(folder/"low/manifest.json"))
        self.assertEqual(edit["checks"]["revision"]["added_refs"],["C6","U3"])
        self.assertEqual(edit["checks"]["revision"]["preserved"]["lines"],65)

    def test_real_model_transcripts(self):
        cases=read(REPO/"cases/requests.json")
        for key in ("qwen","liquid"):
            testdir=REPO/"cases/results"/key
            models=read(testdir/"summary.json")
            self.assertEqual(len(models),len(cases))
            examples=REPO/"examples" if key=="qwen" else REPO/"examples/liquid"
            source=read(examples/"base/manifest.json")
            for case, summary in zip(cases,models):
                name=case["id"]
                path=testdir/(name+".json")
                result=read(path)
                self.assertEqual(case,result["case"])
                self.assertEqual(summary["record_sha256"],digest(path))
                vendor, model, _, rev, sha = CATALOG[key]
                info=result["model"]
                self.assertEqual((info["provider"],info["name"],info["version"],info["sha256"]),
                                 (vendor,model,rev,sha))
                self.assertEqual(info["mode"],"local")
                self.assertEqual(result["evidence"]["messages"],local_prompt(key,case["wish"])["messages"])
                prev=source["spec"] if case.get("source") else None
                self.assertEqual(result["decision"],local_selection(key,result["evidence"]["raw"],prev))
                self.assertGreater(result["evidence"]["usage"]["total_tokens"],0)
                if prev:
                    self.assertTrue(result["source_unchanged"])
                    self.assertEqual(result["source_id"],digest(examples/"base/manifest.json"))
                replay=make_plan(case["wish"],None,prev,result["source_id"],"host",result["decision"],info)
                for field in ("status","spec","summary"):
                    self.assertEqual(replay[field],result[field],name)
                self.assertEqual(result["status"],case["expected"])
                self.assertIn(case.get("reason",""),result["summary"])
                if summary["built"]:
                    root=examples/name
                    check=verify(root)
                    self.assertTrue(verify(check["project"])["ok"])
                    self.assertEqual(result["generation"]["manifest_sha256"],digest(root/"manifest.json"))
                    self.assertEqual(result["generation"]["checks"],check["checks"])
                    reopened=read(testdir/("reopen-"+name+".json"))
                    self.assertEqual(reopened["manifest_sha256"],digest(root/"manifest.json"))
                    self.assertTrue(reopened["source_unchanged"] and reopened["bidirectional_geometry_match"])
                    for field in ("rules","schematic","pcb","routing"):
                        self.assertEqual(reopened[field],check["checks"][field])
                else:
                    self.assertIsNone(result["generation"])

    def test_conflict_writes_nothing(self):
        before=filemap(BASE)
        p=plan("同一条 I2C 总线再接一颗 AHT20。",source=BASE,provider="rules")
        self.assertEqual(p["status"],"blocked")
        with patch("wishboard.workflow.run") as runner, tempfile.TemporaryDirectory() as root:
            out=Path(root)/"bad"
            with self.assertRaises(CheckError):
                build(p,out)
            self.assertFalse(out.exists())
            runner.assert_not_called()
        self.assertEqual(filemap(BASE),before)

    def test_no_in_place_revision(self):
        p=plan("增加光照",source=BASE,provider="rules")
        with self.assertRaises(CheckError):
            build(p,BASE/"new-version")

    def test_source_change_after_review(self):
        with tempfile.TemporaryDirectory() as root:
            src=Path(root)/"copy"
            shutil.copytree(BASE,src)
            p=plan("增加光照",source=src,provider="rules")
            (src/"exports/BOM.tsv").write_text("bad",encoding="utf-8")
            dst=Path(root)/"bad"
            with self.assertRaises(CheckError):
                build(p,dst)
            self.assertFalse(dst.exists())

    def test_owner_redaction_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            src=next(LIGHT.rglob("*.eprj3"))
            first=publishable_copy(src,Path(tmp)/"first")
            pcb=next(first.parent.rglob("*.epcb2"))
            sample="a"*32
            value=pcb.read_text("utf8").replace("|"+"0"*32+'"',"|"+sample+'"',1)
            self.assertIn(sample,value)
            pcb.write_text(value,encoding="utf8",newline="\n")
            with self.assertRaises(CheckError):
                check_links(first)
            second=publishable_copy(first,Path(tmp)/"second")
            check_links(second)
            self.assertNotIn(sample,next(second.parent.rglob("*.epcb2")).read_text("utf8"))
            third=publishable_copy(second,Path(tmp)/"third")
            self.assertEqual(filemap(second.parent),filemap(third.parent))

    def test_wrong_pin(self):
        board=read(BASE/"exports/Board.json")
        sheet=read(BASE/"exports/Netlist.json")
        design=circuit(board["spec"])
        for row in sheet["netlist"]["components"].values():
            if row["props"]["Designator"]=="C2":
                row["pinInfoMap"]["2"]["net"]="$1N4"
        with self.assertRaises(CheckError):
            check_sheet(design,sheet)
        for item in board["components"]:
            if item["ref"]=="J2":
                item["pads"][1]["net"]="SWDIO"
        with self.assertRaises(CheckError):
            check_board(design,board)

    def test_incomplete_editor_report(self):
        drc=read(BASE/"evidence/drc.json")
        drc["rats"]["hasMore"]=True
        with self.assertRaises(CheckError):
            check_drc(drc)
        drc["rats"]["hasMore"]=False
        drc["drc"]["state"]="pending"
        with self.assertRaises(CheckError):
            check_drc(drc)

    def test_resegmentation_and_drift(self):
        old=read(BASE/"exports/Board.json")
        new=read(LIGHT/"exports/Board.json")
        delta=compare(old,new)
        self.assertEqual(delta["preserved"]["lines"],63)
        self.assertEqual(delta["added_refs"],["C7","U4"])
        change=copy.deepcopy(old)
        t=change["lines"].pop()
        middle=[(a+b)/2 for a,b in zip(t["a"],t["b"])]
        change["lines"].extend([dict(t,b=middle,id="one"),dict(t,a=middle,id="two")])
        self.assertEqual(compare(old,change)["resegmented"],1)
        change["lines"][-1]["width"]+=1
        with self.assertRaises(CheckError):
            compare(old,change)
        new["components"][0]["at"][0]+=.5
        with self.assertRaises(CheckError):
            compare(old,new)

    def test_copper_faults(self):
        b=read(LIGHT/"exports/Board.json")
        for field,prop,value in (("lines","layer",2),("vias","net","VIN_5V")):
            broken=copy.deepcopy(b)
            broken[field][0][prop]=value
            with self.assertRaises(CheckError):
                check_copper(broken)
        broken=copy.deepcopy(b)
        broken["lines"].append(dict(broken["lines"][0],a=[0,0],b=[1,1],id="sliver"))
        with self.assertRaises(CheckError):
            check_copper(broken)
        b["lines"][0]["width"]+=.5
        with self.assertRaises(CheckError):
            check_routes(b,circuit(b["spec"]))

    def test_board_bound_firmware(self):
        for name, count in (("base",6),("light",8)):
            case=REPO/"examples"/name
            folder=REPO/"firmware/verified"/name
            info=read(folder/"build.json")
            report=read(folder/"simulation.json")
            self.assertFalse(info["hardware_tested"] or report["hardware_tested"])
            self.assertEqual(info["manifest_sha256"],digest(case/"manifest.json"))
            self.assertEqual(configuration(verify(case)),info["config"])
            for f in ("main.c","stm32g030f6.ld","wishboard.hex","wishboard.bin","wishboard_config.h"):
                self.assertEqual(digest((folder/f) if (folder/f).exists() else REPO/"firmware"/f),info["files"][f])
            self.assertEqual(report["image_sha256"],digest(folder/"wishboard.bin"))
            self.assertEqual(len(report["tests"]),count)
            self.assertTrue(all(t["passed"] for t in report["tests"]))
