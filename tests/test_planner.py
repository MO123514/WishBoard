import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from wishboard import api, planner, models
from wishboard.board import circuit
from wishboard.checks import CheckError
from wishboard.local_intent import local_selection
from wishboard.trunks import plan_copper
from wishboard.audit import metrics

WISH = "做一块 50×32 mm 的 STM32G030 温湿度采集板，5V 供电，保留串口和 SWD。"


def rules(wish=WISH):
    return api.plan(wish, provider="rules")


def revise(wish):
    return planner.make_plan(wish, "example", rules()["spec"], "hash", "rules", None, None)


class Planning(unittest.TestCase):
    def test_base(self):
        p = rules()
        self.assertEqual(p["status"], "ready")
        self.assertEqual(p["spec"]["modules"], ["AHT20"])
        self.assertEqual(len(circuit(p["spec"])["parts"]), 14)
        self.assertEqual(p["fingerprint"],planner.signature(json.loads(json.dumps(p))))

    def test_scale(self):
        for text,size in (("5V 5×3.2厘米 光照", [50,32]),("5伏，６５ｍｍ×４５ｍｍ 测温", [65,45]),
                          ("5V 供电，3.3 V 串口，测温 0x38", [50,32])):
            p=rules(text)
            self.assertEqual((p["status"],p["spec"]["size_mm"]),("ready",size))

    def test_safety(self):
        for text in ("12V 温度", "5V 温湿度+ESP32", "5V 温湿度加 OLED", "5V 温度 25×32", "5V 光照 66×33",
                     "5V 两颗 AHT20", "5V 光照还要 USB", "5V 测温 400 kHz"):
            self.assertEqual(rules(text)["status"],"blocked",text)
        for text in ("做一块温湿度板", "5V 采集板", "5V 3.3V 测温", "5V 50x32或60x35 温度"):
            self.assertEqual(rules(text)["status"], "clarify",text)
        self.assertEqual(rules("5V 光照，不要状态灯")["spec"]["modules"],["VEML7700"])

    def test_revision(self):
        p=revise("原板接口和安装孔都不要动，增加光照强度采集。")
        self.assertEqual(p["status"],"ready")
        self.assertEqual(p["spec"]["modules"],["AHT20","VEML7700"])
        self.assertEqual(revise("保留温湿度，增加环境光")["status"],"ready")
        self.assertEqual(revise("增加光照，调整板框为60×40")["status"],"blocked")
        self.assertEqual(revise("新增指示灯")["status"],"blocked")
        conflict=revise("同一条 I2C 总线再接一颗 AHT20。")
        self.assertEqual(conflict["status"],"blocked")
        self.assertIn("0x38",conflict["summary"])

    def test_explicit_setting_never_silently_replaced(self):
        for wish in ("输入 -5V 测温", "输入负5伏 测温", "−5V 测温", "3~5V 光照",
                     "3.3 至 5 V 测温", "5V STM32G030K8 温湿度板", "5V 三层板 测湿",
                     "5V I²C 1MHz 测湿", "5V 用串口 9600 测温", "5V 用UART57600 测温",
                     "5V 测温，USART2 波特率设为38400"):
            self.assertEqual(rules(wish)["status"],"blocked",wish)
        for wish in ("稳压 +5 V，I²C1 100 kHz，UART2 115200，双层板，测温",
                     "5V STM32G030F6P6TR，2 层，I2C 0.1 MHz 温湿度",
                     "5 V STM32G030F6，温度，不需要 WiFi"):
            self.assertEqual(rules(wish)["status"],"ready",wish)
        self.assertEqual(rules("5V 测温不要光照但加状态灯")["spec"]["modules"],["AHT20","LED"])

    def test_constrained_model(self):
        model={"provider":"test","version":"fixture","name":"mock"}
        for modules in (["AHT20","LED"], [], ["VEML7700"]):
            p=api.plan(WISH,provider="host",decision={"action":"create","add":modules},model=model)
            self.assertEqual(p["status"],"clarify")
            self.assertTrue(p["suggestions"])
        p=api.plan("教室温湿度记录板",provider="host",
                   decision={"action":"create","add":["AHT20","VEML7700"]},model=model)
        self.assertEqual(p["status"],"clarify")
        self.assertTrue(any("光照" in msg for msg in p["suggestions"]))
        duplicate=planner.make_plan("增加光照","EXAMPLE",rules()["spec"],"id","host",
                                    {"action":"extend","add":["AHT20","VEML7700"]},model)
        self.assertEqual(duplicate["status"],"clarify")
        self.assertNotIn("地址冲突",duplicate["summary"])
        for bad in (None,{"action":"create","add":["other"]},{"action":"create","add":[],"run":"shell"}):
            with self.assertRaises(ValueError):
                api.plan(WISH,provider="host",decision=bad,model=model)
        self.assertEqual(local_selection("qwen",'{"category":"VEML7700"}',True)["action"], "extend")
        self.assertEqual(local_selection("liquid",'B',None)["add"], ["AHT20"])

    def test_api_is_explicit(self):
        with patch.dict("os.environ",{},clear=True), self.assertRaises(ValueError):
            api.plan(WISH,provider="api")
        for url in ("http://example.org/v1","https://user@localhost","https://example.org/?key=test"):
            with self.assertRaises(ValueError):
                models.request(url,"/health")

    def test_no_early_writes(self):
        with tempfile.TemporaryDirectory() as temp, patch("wishboard.workflow.run") as start:
            dst=Path(temp)/"never"
            a=rules()
            b=copy.deepcopy(a)
            b["spec"]["input_v"]=15
            c=copy.deepcopy(a)
            c["spec"]["modules"].append("LED")
            c["fingerprint"]=planner.signature(c)
            for invalid in (rules("5V"),rules("12V 温度"),b,c):
                with self.assertRaises(CheckError):
                    api.build(invalid,dst)
            self.assertFalse(dst.exists())
            dst.mkdir()
            (dst/"mine").touch()
            with self.assertRaises(CheckError):
                api.build(a,dst)
            start.assert_not_called()


class Geometry(unittest.TestCase):
    def test_height_sweep(self):
        # Height moves both headers relative to the MCU and changes the VIN turn.
        # Sweep its transition at 0.1 mm. Width translates the entire trace bundle.
        for h in range(300, 451):
            design=circuit({"size_mm":[46,h/10],"modules":["AHT20","VEML7700","LED"]})
            tracks=plan_copper({"components":design["parts"]},design)
            score=metrics(tracks)
            for key in ("bottom_tracks","off_axis","short_segments","acute"):
                self.assertFalse(score[key],(h/10,key))
            self.assertTrue(all(0 < p[0] < design["width"] and 0 < p[1] < design["height"]
                                for t in tracks["lines"] for p in (t["a"],t["b"])), h/10)

    def test_stack_and_angle_for_board_envelope(self):
        for size in ([46,30],[50,32],[55,34.6],[65,45]):
            for mods in (["AHT20"],["VEML7700"],["AHT20","VEML7700","LED"]):
                design=circuit({"size_mm":size,"modules":mods})
                tracks=plan_copper({"components":design["parts"]},design)
                score=metrics(tracks)
                for name in ("bottom_tracks","off_axis","short_segments","acute"):
                    self.assertFalse(score[name], (size,mods,name))
                self.assertEqual(set(score["via_nets"]),{"GND"})
                self.assertTrue(all(t["width"] in (8,12,14,16,20) for t in tracks["lines"]))

    def test_revision_only_adds(self):
        old=circuit(rules()["spec"])
        full=circuit(revise("加光照")["spec"])
        existing=[p["ref"] for p in old["parts"]]
        new=plan_copper({"components":full["parts"]},full,existing)
        self.assertEqual(len(new["vias"]),1)
        self.assertEqual({l["net"] for l in new["lines"]},{"I2C_SCL","I2C_SDA","GND"})

    def test_ground_and_headers(self):
        parts={p["ref"]:p for p in circuit(rules()["spec"])["parts"]}
        self.assertEqual(parts["C2"]["pins"]["2"], "GND")
        self.assertEqual(list(parts["J1"]["pins"].values()),["VIN_5V","GND","UART_TX","UART_RX"])
        self.assertEqual(list(parts["J2"]["pins"].values()),["VCC3V3","SWCLK","SWDIO","NRST","GND"])
        self.assertIsNone(parts["U3"]["pins"]["6"])
