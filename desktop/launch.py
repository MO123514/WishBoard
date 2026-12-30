"""Loopback-only application shell. No installed Python needed in the frozen build."""
import argparse
import ctypes
import http.client
import json
import multiprocessing
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE = Path(sys._MEIPASS)/"desktop" if getattr(sys,"frozen",False) else Path(__file__).resolve().parent
if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(BASE.parent))
from desktop.studio import Studio, describe
from desktop.report import snapshot, render

ASSETS = {"": ("index.html", "text/html"), "app.js": ("app.js", "text/javascript"),
          "tracks.js": ("tracks.js", "text/javascript"),
          "widths.js": ("widths.js", "text/javascript"),
          "widths.css": ("widths.css", "text/css"),
          "views.js": ("views.js", "text/javascript"), "style.css": ("style.css", "text/css"),
          "mark.svg": ("mark.svg", "image/svg+xml")}


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def log_message(self, *args):
        pass

    def send(self, body, mime="application/json", code=200):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False, allow_nan=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", mime + ("; charset=utf-8" if mime.startswith("text/") else ""))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' blob:; "
                         "style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; "
                         "frame-ancestors 'none'; form-action 'none'")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        if self.headers.get("Host") != self.server.host or self.path[1:] not in ASSETS:
            return self.send({}, code=404)
        name, mime = ASSETS[self.path[1:]]
        self.send((BASE / "ui" / name).read_bytes(), mime)

    def do_POST(self):
        try:
            size = int(self.headers.get("Content-Length", "-1"))
            if not 0 <= size <= 32768:
                raise ValueError()
            raw = self.rfile.read(size)
        except (OSError, ValueError):
            return self.send({"error": "请求大小无效"}, code=400)
        if (self.headers.get("Host") != self.server.host
                or self.headers.get("Origin", self.server.origin) != self.server.origin
                or not secrets.compare_digest(self.headers.get("X-Wish-Key", "").encode(), self.server.key.encode())):
            return self.send({"error": "会话无效，请重新启动 WishBoard。"}, code=403)
        try:
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError("请求格式无效")
            app = self.server.studio
            self.server.last = time.monotonic()
            route = self.path[1:]
            if route == "state":
                return self.send(app.state())
            if route == "ping":
                return self.send({})
            if route == "detail":
                return self.send(app.detail(data["id"]))
            if route == "sizing":
                preview = app.recalculate(data)
                if not preview.get("trace"):
                    raise ValueError(preview["summary"])
                return self.send({"trace":preview["trace"],"status":preview["status"]})
            if route == "width-report":
                from wishboard.trace_report import markdown
                result = app.detail(data["id"]).get("trace")
                if not result:
                    raise ValueError("暂无可导出的线宽记录。")
                return self.send(markdown(result).encode("utf-8"), "application/octet-stream")
            if route == "describe":
                return self.send({"wish": describe(data["spec"],include_routing=True)})
            if route == "model":
                return self.send(app.configure(data))
            if route == "pause":
                return self.send(app.pause(data["pause"]))
            if route == "cancel-download":
                return self.send(app.cancel_download(data["ticket"]))
            if route in ("file", "folder", "open"):
                key = data["id"]
                if not app.read(key)["built"]:
                    raise ValueError("当前版本尚未生成")
                if route == "file":
                    if data["name"]=="archive":
                        return self.send(app.archive(key),"application/zip")
                    if data["name"]=="review":
                        record=app.read(key)
                        raw = app.files(key)["board"]
                        if raw.stat().st_size > 8_000_000:
                            raise ValueError("回读文件过大。")
                        entry = snapshot(json.loads(raw.read_text(encoding="utf-8-sig")),record["title"],
                                         before=app.baseline(key))
                        if (app.output(key)/"manifest.json").is_file():
                            entry["trace"] = app.backend().trace_report(app.output(key))
                            entry["retrospective"] = "trace" not in record.get("checks",{})
                        return self.send(render([entry]).encode(),"application/octet-stream")
                    path = app.files(key)[data["name"]]
                    if path.stat().st_size > 128 * 1024 * 1024:
                        raise ValueError("文件较大，请从工程目录查看。")
                    return self.send(path.read_bytes(), "image/png" if path.suffix == ".png" else "application/octet-stream")
                folder = app.output(key)
                if route == "folder":
                    os.startfile(str(folder))
                else:
                    from wishboard.editor import executable
                    match = list((folder / "project").glob("*/*.eprj3"))
                    if len(match) != 1 or not match[0].resolve().is_relative_to(folder.resolve()):
                        raise ValueError("未找到唯一的 .eprj3 工程，请在输出目录中查看。")
                    editable = app.root / "editable" / (key+"-"+secrets.token_hex(3))
                    shutil.copytree(match[0].parent, editable)
                    subprocess.Popen([executable(), "open", "--path", str(editable / match[0].name)])
                return self.send({})
            return self.send(app.start(route, data))
        except (OSError, RuntimeError, KeyError, TypeError, ValueError) as exc:
            return self.send({"error": str(exc)[:800]}, code=400)


def server_for(app):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.host = "127.0.0.1:%s" % server.server_port
    server.origin = "http://" + server.host
    server.key = secrets.token_urlsafe(32)
    server.studio = app
    server.last = time.monotonic()
    server.timeout = 1
    return server


def chrome():
    for name in ("chrome", "msedge"):
        if shutil.which(name):
            return shutil.which(name)
        for var in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            prefix = "Google/Chrome" if name == "chrome" else "Microsoft/Edge"
            path = Path(os.environ.get(var, "")) / prefix / "Application" / (name + ".exe")
            if path.is_file():
                return str(path)
    return None


def self_check():
    """Exercise real resources in the installed layout, including a loopback request."""
    from wishboard.api import plan
    check=plan("50×32 mm，5V 供电，STM32G030 温湿度采集板，留串口和 SWD",provider="rules")
    if check["status"]!="ready" or check["spec"]["modules"]!=["AHT20"]:
        raise RuntimeError("规则自检失败")
    for name in ("create","readboard","copper","export"):
        if not (BASE.parent/"wishboard"/"eda"/(name+".js")).is_file():
            raise RuntimeError("缺少 EDA 脚本 " + name)
    if not (BASE/"ui"/"report.html").is_file():
        raise RuntimeError("缺少报告模板")
    with tempfile.TemporaryDirectory() as tmp:
        app=Studio(Path(tmp))
        app.store(check["wish"],check)
        with server_for(app) as server:
            threading.Thread(target=server.serve_forever,daemon=True).start()
            try:
                for asset in (*ASSETS,"detail"):
                    c=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=8)
                    try:
                        if asset=="detail":
                            c.request("POST","/detail",json.dumps({"id":app.job["id"]}),
                                      {"X-Wish-Key":server.key})
                        else:
                            c.request("GET","/"+asset)
                        with c.getresponse() as reply:
                            body=reply.read()
                            if reply.status!=200 or not body:
                                raise RuntimeError("资源自检失败 "+asset)
                            if asset=="detail" and len(json.loads(body)["design"]["parts"])!=14:
                                raise RuntimeError("布局自检失败")
                    finally:
                        c.close()
            finally:
                server.shutdown()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path)
    parser.add_argument("--serve", action="store_true", help="Print private URL and skip browser launch")
    parser.add_argument("--test-session", action="store_true",help=argparse.SUPPRESS)
    parser.add_argument("--check", action="store_true", help="Check packaged assets and planning in a temp directory")
    args = parser.parse_args()
    if args.check:
        self_check()
        return
    frozen = getattr(sys, "frozen", False)
    root = args.data or (Path(sys.executable).parent / "WishBoardData" if frozen
                         else BASE.parent / "runs" / "desktop")
    app = Studio(root, BASE.parent / "examples")
    threading.Thread(target=app.doctor, daemon=True).start()
    with server_for(app) as server:
        url = server.origin + "/#" + server.key
        ticket=None
        if args.test_session:
            if not args.data:
                raise ValueError("窗口测试需独立临时数据目录。")
            ticket=app.root/".desktop-test"
            with ticket.open("x",encoding="ascii") as f:
                f.write(url)
        elif args.serve:
            if sys.stdout:
                print(url, flush=True)
        elif chrome():
            subprocess.Popen([chrome(), "--app=" + url, "--window-size=1380,885"])
        else:
            webbrowser.open(url)
        while True:
            server.handle_request()
            idle = time.monotonic() - server.last
            if (idle > 150 and not args.serve) or (ticket and not ticket.exists()):
                if app.job["paused"]:
                    app.pause(False)
                if not app.job["active"]:
                    break
        if ticket:
            ticket.unlink(missing_ok=True)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    try:
        main()
    except Exception as error:
        if "--check" in sys.argv and getattr(sys,"frozen",False):
            raise SystemExit(1) from error
        if getattr(sys, "frozen", False) and sys.platform == "win32":
            ctypes.windll.user32.MessageBoxW(None, str(error), "WishBoard 启动失败", 16)
        else:
            raise
