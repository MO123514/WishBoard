"""Local design history and a serial queue for the public WishBoard API."""
import importlib
import io
import json
import os
import re
import secrets
import shutil
import threading
import time
import zipfile
from pathlib import Path

from wishboard.board import circuit
from wishboard.electrical import DEFAULTS
from wishboard.trunks import plan_copper
from wishboard.models import available, CATALOG
from scripts.setup_models import setup
from desktop.review import summary, additions
from desktop.model_session import settings, plan_in_session

EXAMPLES = ("base", "widths/strict", "widths/combined", "light")


def core():
    return importlib.import_module("wishboard.api")


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(path, value):
    tmp = path.with_suffix(".pending")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def label(spec):
    modules = spec.get("modules", [])
    items = [name for code, name in (("AHT20", "温湿度"), ("VEML7700", "光照")) if code in modules]
    return "与".join(items or ["STM32"]) + "采集板" + (" · LED" if "LED" in modules else "")


def describe(spec, *, include_routing=False):
    modules = spec["modules"]
    size = spec["size_mm"]
    if (not isinstance(modules, list) or not modules or len(modules) != len(set(modules))
            or not set(modules) <= {"AHT20", "VEML7700", "LED"}
            or not isinstance(size, list) or len(size) != 2
            or any(type(t) not in (int, float) or not 0 < t <= 500 for t in size)
            or spec.get("input_v", 5) != 5):
        raise ValueError("规格必须包含支持的模块、5 V 输入和有效尺寸。")
    wish = f"STM32G030 采集板，{size[0]}×{size[1]} mm，5V 供电，带串口和 SWD，" + "、".join(modules)
    if include_routing and "routing" in spec:
        from decimal import Decimal
        from wishboard.electrical import settings
        config = settings(spec["routing"], circuit(spec))
        def number(value):
            return format(Decimal(str(value)), "f")
        params = [f"{label} {number(config[k])} {unit}" for k, label, unit in (
            ("copper_um","铜厚","µm"),("ambient_c","环境温度","°C"),("rise_c","温升","°C"),
            ("drop_mv","压降","mV"),("margin_pct","电流余量","%"))]
        params.extend(f"{ref} 电流 {number(value)} mA" for ref,value in config["currents_ma"].items())
        params.extend(f"{net} 压降 {number(value)} mV" for net,value in config["net_drop_mv"].items())
        wish += "，" + "，".join(params)
    return wish


def check_path(root, name):
    path = (root / name).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError("文件超出工程目录。")
    return path


class Studio:
    def __init__(self, root, examples=None, api=None):
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.examples = examples
        self.api = api
        self.endpoint = None
        self.local = {key: details[1] for key,details in CATALOG.items() if available(key)}
        self.mutex = threading.RLock()
        self.job = {"active": False, "steps": [], "id": "", "error": "", "paused":False}
        self.env = {"ok": False, "message": "正在检查本机环境"}

    def backend(self):
        return self.api or core()

    def configure(self, data):
        with self.mutex:
            if self.job["active"]:
                raise ValueError("请在任务完成后切换模型。")
            self.endpoint = None if data.get("clear") else settings(data)
            return self.public_config()

    def public_config(self):
        return {k:self.endpoint[k] for k in ("model","url")} if self.endpoint else {}

    def doctor(self):
        try:
            status = self.backend().doctor()
        except Exception as error:
            status = {"ok": False, "message": str(error), "eda": shutil.which("lceda-pro") or ""}
        self.env = status

    def record(self, key):
        if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{16}", key):
            raise ValueError("请先选择有效版本。")
        return check_path(self.root, key + ".json")

    def read(self, key):
        item = load(self.record(key))
        if item["id"] != key:
            raise ValueError("版本编号不一致。")
        return item

    def output(self, key):
        self.record(key)
        return check_path(self.root, key)

    def state(self):
        # A job that has finished must already have a corresponding history row.
        with self.mutex:
            job = {**self.job, "steps": self.job["steps"][:]}
        rows = []
        broken = 0
        for path in self.root.glob("????????????????.json"):
            try:
                item = self.read(path.stem)
                rows.append({k: item[k] for k in ("id", "parent", "created", "title", "built", "wish")})
            except (OSError, KeyError, ValueError, TypeError):
                broken += 1
        with self.mutex:
            return {"projects": sorted(rows, key=lambda r: r["created"], reverse=True),
                    "env": self.env, "job": job,
                    "broken": broken, "path": str(self.root), "model":self.public_config(),
                    "local": self.local,
                    "model_home":str(Path(os.environ.get("WISHBOARD_AI_HOME","D:/AI"))),
                    "examples": [n for n in EXAMPLES if self.examples
                                 and (self.examples / n / "manifest.json").is_file()]}

    def detail(self, key):
        item = self.read(key)
        preview = item["preview"]
        spec = preview.get("spec") or {}
        design = item.get("geometry") or (circuit(spec) if preview["status"] == "ready" else None)
        result = {k: v for k, v in item.items() if k not in ("preview","geometry","external")}
        result["preview"] = {k: preview.get(k) for k in
                             ("status", "summary", "issues", "suggestions", "spec", "changes", "model","decision")}
        evidence = preview.get("evidence") or {}
        result["preview"]["evidence"] = {key:evidence[key] for key in
                                           ("raw","usage","model","elapsed_ms") if key in evidence}
        result["design"] = design
        if design and item.get("origin"):
            origin = self.read(item["origin"])
            old = {p["ref"] for p in origin["geometry"]["parts"]}
            result["added"] = [p["ref"] for p in design["parts"] if p["ref"] not in old]
        if design and not item["built"] and not item.get("origin"):
            try:
                if design == circuit(spec):
                    result["planned"] = plan_copper({"components":design["parts"]},design)
                    result["estimate"] = summary(result["planned"])
            except (KeyError, ValueError, RuntimeError):
                # Some planners require real pad geometry. Never invent pads to draw a preview.
                pass
        result["files"] = []
        result["trace"] = preview.get("trace")
        result["trace_defaults"] = DEFAULTS
        if item["built"]:
            result["trace"] = None
            result["files"] = [name for name, file in self.files(key).items() if file.is_file()]
            path = check_path(self.output(key), "exports/Board.json")
            if path.is_file() and path.stat().st_size <= 8_000_000:
                if (self.output(key)/"manifest.json").is_file():
                    result["trace"] = self.backend().trace_report(self.output(key))
                    result["retrospective"] = "trace" not in item.get("checks", {})
                data = load(path)
                if all(isinstance(data.get(k), list) for k in ("lines", "vias", "holes", "components")):
                    result["board"] = {k: data[k] for k in ("lines", "vias", "holes", "components")}
                    result["files"].insert(0,"review")
                    result["review"] = summary(data)
                    previous = self.baseline(key)
                    if previous is not None:
                        result["diff"] = additions(previous, data)
                        result["added"] = [data["components"][i]["ref"] for i in result["diff"]["components"]]
        return result

    def baseline(self, key):
        """Use the sealed pre-edit readback even for an imported standalone revision."""
        src = check_path(self.output(key), "evidence/before.json")
        if not src.is_file():
            return None
        if src.stat().st_size > 8_000_000:
            raise ValueError("改版前的回读文件过大。")
        return load(src)

    def files(self, key):
        root = self.output(key)
        names = {"pcb": "exports/PCB.png", "sheet": "exports/Schematic.png", "board":"exports/Board.json",
                 "bom": "exports/BOM.tsv", "pick": "exports/PickPlace.tsv",
                 "gerber": "exports/Gerber.zip", "test": "exports/Test.ipc",
                 "report": "report.json", "widths": "exports/TraceWidths.json",
                 "widths_md": "exports/TraceWidths.md"}
        return {name: check_path(root, file) for name, file in names.items()}

    def archive(self,key):
        """Export only the verified build directory, never sibling records or editable copies."""
        if not self.read(key)["built"]:
            raise ValueError("请先生成工程。")
        root=self.output(key)
        linked=lambda p:p.is_symlink() or getattr(p,"is_junction",lambda:False)()
        paths=list(root.rglob("*"))
        if any(linked(p) or not p.resolve().is_relative_to(root) for p in paths):
            raise ValueError("输出目录内含外部链接，请重新生成。")
        if sum(p.stat().st_size for p in paths if p.is_file())>256*1024**2:
            raise ValueError("工程太大，请直接打开工程目录。")
        if not self.backend().verify(root)["ok"]:
            raise ValueError("工程复核未通过，暂不导出压缩包。")
        out=io.BytesIO()
        with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED,compresslevel=4) as z:
            for path in sorted(paths):
                if path.is_file():
                    z.write(path,"WishBoard-"+key[:8]+"/"+path.relative_to(root).as_posix())
        return out.getvalue()

    def log(self, message):
        with self.mutex:
            self.job["steps"].append(str(message)[:1000])

    def start(self, action, data):
        if action not in {"plan", "build", "verify", "example", "doctor", "import", "setup", "tune"}:
            raise ValueError("未知操作")
        if action == "setup":
            if data.get("model") not in CATALOG or data.get("mode") not in ("check","download"):
                raise ValueError("请选择本机模型及操作。")
            if data["mode"] == "download" and data.get("confirmed") is not True:
                raise ValueError("请确认下载来源和保存位置。")
            data = {"model":data["model"],"mode":data["mode"]}
        with self.mutex:
            if self.job["active"]:
                raise ValueError("正在处理上一项任务，请稍后再试。")
            self.job = {"active": True, "action": action, "id": data.get("id", ""),
                        "steps": [], "error": "", "ticket": secrets.token_hex(8), "paused": False}
            if action == "example":
                self.job["showWidths"] = str(data.get("name","")).startswith("widths/")
            if action == "setup":
                self.job.update(model=data["model"],mode=data["mode"])
                self.stop_download = threading.Event()
            self.resume = threading.Event()
            self.resume.set()
            thread = threading.Thread(target=self.worker, args=(action, data), daemon=False)
            thread.start()
            return {"ticket": self.job["ticket"]}

    def pause(self, pause):
        with self.mutex:
            if not self.job["active"] or self.job["action"] != "build":
                raise ValueError("当前没有生成任务。")
            self.job["paused"] = bool(pause)
            (self.resume.clear if pause else self.resume.set)()
        return {}

    def cancel_download(self, ticket):
        with self.mutex:
            if (not self.job["active"] or self.job["action"]!="setup"
                    or self.job.get("mode")!="download" or self.job["ticket"]!=ticket):
                raise ValueError("没有对应的下载任务。")
            self.stop_download.set()
        return {}

    def progress(self, msg):
        self.log(msg)
        self.resume.wait()

    def worker(self, action, data):
        try:
            if action == "doctor":
                self.doctor()
            elif action == "setup":
                key = data["model"]
                setup(key,check=data["mode"]=="check",report=self.log,stop=self.stop_download)
                if not available(key):
                    raise ValueError("未找到已校验的模型文件。")
                with self.mutex:
                    self.local={k:v[1] for k,v in CATALOG.items() if available(k)}
                self.log("本机模型和运行时校验通过")
            elif action == "plan":
                self.plan(data)
            elif action == "tune":
                preview = self.recalculate(data)
                origin = self.read(data["id"]).get("origin", "") if preview["source"] else ""
                self.store(preview["wish"], preview, data["id"], origin)
            elif action in ("example", "import"):
                self.attach(action, data)
            else:
                self.generate(data["id"], action)
        except Exception as error:
            msg = str(error) or type(error).__name__
            secret = os.getenv("WISHBOARD_API_KEY")
            if secret:
                msg = msg.replace(secret, "[密钥已隐藏]")
            self.job["error"] = msg[:1600]
        finally:
            with self.mutex:
                self.job["active"] = self.job["paused"] = False

    def recalculate(self, data):
        item = self.read(data["id"])
        if not isinstance(data.get("routing"), dict):
            raise ValueError("请填写线宽参数。")
        api = self.backend()
        if item["built"]:
            # A width-only edit is intentionally a fresh board, never a patch
            # against frozen copper. Read the verified spec, not browser data.
            root = self.output(item["id"])
            api.verify(root)
            spec = load(root/"manifest.json")["spec"]
            return api.plan(describe(spec), provider="rules", routing=data["routing"])
        return api.recalculate(item["preview"], data["routing"])

    def plan(self, data):
        wish = data["wish"].strip()
        if not 1 <= len(wish) <= 1200:
            raise ValueError("请用 1 至 1200 个字描述设计。")
        provider = data.get("provider", "rules")
        if provider not in ("rules", "api") and provider not in self.local:
            raise ValueError("请选择本地规则或已配置的模型。")
        parent = data.get("id", "")
        origin = ""
        if parent:
            prev = self.read(parent)
            origin = parent if prev["built"] else prev.get("origin", "")
            if not origin and prev["preview"]["status"] == "ready":
                wish = describe(prev["preview"]["spec"]) + "。" + wish
            elif prev["preview"]["status"] == "clarify":
                wish = prev["wish"][:600] + "。补充说明：" + wish
        self.log("读取原版和设计约束" if origin else "解析需求和器件约束")
        source = str(self.output(origin)) if origin else None
        routing = data.get("routing")
        if not origin and parent and routing is None:
            routing = prev["preview"].get("spec",{}).get("routing")
            if routing is not None:
                from wishboard.electrical import parse_requirements
                _, changes = parse_requirements(wish)
                routing = {**routing, **changes}
                for key in ("net_drop_mv", "currents_ma"):
                    routing[key] = {**prev["preview"]["spec"]["routing"][key], **changes.get(key,{})}
        extra = {"routing":routing} if routing is not None else {}
        if provider in self.local:
            self.log("使用本机模型 " + self.local[provider])
            preview = self.backend().plan(wish, source=source, provider="local",model=provider,**extra)
        elif provider=="api" and self.endpoint:
            preview = plan_in_session(self.endpoint, wish, source)
            if routing is not None and preview.get("trace"):
                preview = self.backend().recalculate(preview, routing)
        else:
            preview = self.backend().plan(wish, source=source, provider=provider,**extra)
        self.store(wish, preview, parent, origin)

    def store(self, wish, preview, parent="", origin="", existing=None):
        key = secrets.token_hex(8)
        spec = preview.get("spec") or {}
        status = preview["status"]
        title = {"blocked": "约束冲突", "clarify": "待确认需求"}.get(status, label(spec))
        item = {"id": key, "parent": parent, "origin": origin, "title": title,
                "created": time.time_ns() // 1000000, "wish": wish, "preview": preview,
                "built": bool(existing), "checks": {}, "steps": []}
        if status == "ready":
            item["geometry"] = circuit(spec)
        if existing:
            # Bundle extraction directories expire when a single-file EXE exits.
            # Keep a private verified copy, never open or modify the imported original.
            src = existing[0]
            if self.root.is_relative_to(src) or any(
                    p.is_symlink() or getattr(p, "is_junction", lambda: False)()
                    for p in src.rglob("*")):
                raise ValueError("无法导入包含工作目录或链接的工程。")
            if sum(p.stat().st_size for p in src.rglob("*") if p.is_file()) > 256 * 1024**2:
                raise ValueError("导入目录超过 256 MB，请选择单个工程输出。")
            shutil.copytree(src, self.output(key))
            verified = self.backend().verify(self.output(key))
            if not verified["ok"]:
                raise ValueError("副本复核未通过。")
            item.update(checks=verified["checks"], verified=int(time.time()*1000))
        save(self.record(key), item)
        self.job["id"] = key

    def attach(self, action, data):
        if action == "example":
            if not self.examples or data["name"] not in EXAMPLES:
                raise ValueError("找不到该示例。")
            path = self.examples / data["name"]
        else:
            import tkinter as tk
            from tkinter import filedialog
            window = tk.Tk()
            window.withdraw()
            window.attributes("-topmost", True)
            try:
                name = filedialog.askdirectory(parent=window, title="选择含 manifest.json 的 WishBoard 输出目录")
            finally:
                window.destroy()
            if not name:
                return
            path = Path(name)
        result = self.backend().verify(path)
        if not result["ok"]:
            raise ValueError("工程未通过复核。")
        info = load(path / "manifest.json")
        spec = info["spec"]
        preview = {"status": "ready", "summary": "已载入并复核现有工程。", "spec": spec,
                   "model": info.get("model", {}), "decision":info.get("decision"),
                   "issues": [], "changes": [], "suggestions": []}
        proof = path/"evidence"/"model.json"
        if proof.is_file():
            preview["evidence"] = load(proof).get("evidence",{})
        self.store(info.get("wish") or describe(spec), preview, existing=(path.resolve(), result))

    def generate(self, key, action):
        item = self.read(key)
        root = self.output(key)
        api = self.backend()
        if action == "build":
            if item["built"] or item["preview"]["status"] != "ready":
                raise ValueError("当前版本不能生成。")
            if item.get("geometry") != circuit(item["preview"]["spec"]):
                raise ValueError("布局规则已更新，请复制方案后重新确认器件位置。")
            if root.exists() and any(root.iterdir()):
                raise ValueError("已保留上次运行现场。请复制方案后重试。")
            self.progress("创建独立工程版本")
            result = api.build(item["preview"], str(root), progress=self.progress)
            if not result["ok"]:
                raise ValueError("工程生成未通过检查。")
        elif not item["built"]:
            raise ValueError("请先生成工程。")
        self.log("复核输出文件与设计记录")
        result = api.verify(str(root))
        if not result["ok"]:
            raise ValueError("工程复核未通过。")
        item.update(built=True, checks=result["checks"], verified=int(time.time() * 1000))
        if action == "build":
            item["steps"] = self.job["steps"][:]
        save(self.record(key), item)
        self.log("复核完成")
