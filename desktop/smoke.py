"""Exercise this application's own isolated Chrome window. Dev dependency: websockets."""
import argparse
from contextlib import contextmanager
import json
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from urllib.request import urlopen

from websockets.sync.client import connect

from desktop.launch import chrome, server_for
from desktop.studio import Studio


class PlannerPreview:
    """Real inference and route preview, independent of the production EDA build."""
    def doctor(self):
        return {"ok":False,"message":"仅测试规划，不启动编辑器"}

    def plan(self,wish,source,provider,model=None):
        from wishboard.planner import make_plan
        if source:
            raise ValueError("请使用完整模式测试改版。")
        return make_plan(wish,None,None,None,provider,None,model)


class Browser:
    def __init__(self, websocket):
        self.ws = websocket
        self.n = 0
        self.errors = []

    def send(self, method, **params):
        self.n += 1
        self.ws.send(json.dumps({"id": self.n, "method": method, "params": params}))
        while True:
            reply = json.loads(self.ws.recv(timeout=15))
            if reply.get("method") == "Runtime.exceptionThrown":
                self.errors.append(reply["params"]["exceptionDetails"])
            if reply.get("id") == self.n:
                if "error" in reply:
                    raise RuntimeError(reply["error"])
                return reply.get("result", {})

    def js(self, expression):
        r = self.send("Runtime.evaluate", expression=expression, returnByValue=True, awaitPromise=True)
        if r.get("exceptionDetails"):
            raise RuntimeError(str(r["exceptionDetails"])[:700])
        return r["result"].get("value")

    def wait(self, expr, timeout=10):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.js(expr):
                return
            time.sleep(.12)
        raise RuntimeError(expr + " " + str(self.js("document.body.innerText"))[-480:] + str(self.errors)[:500])

    def click(self, selector):
        sel = json.dumps(selector)
        self.wait(f"!!document.querySelector({sel})")
        pos = self.js(f"""(()=>{{
            let element = document.querySelector({sel});
            element.scrollIntoView({{block:'nearest',inline:'nearest'}});
            const rect=element.getBoundingClientRect();
            return {{x:rect.x+rect.width/2,y:rect.y+rect.height/2}};
        }})()""")
        for kind in ("mousePressed", "mouseReleased"):
            self.send("Input.dispatchMouseEvent", type=kind, button="left", clickCount=1, **pos)

    def shot(self, name, width=1440, height=900):
        import base64
        self.send("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1, mobile=False)
        time.sleep(.3)
        raw = self.send("Page.captureScreenshot", format="png")["data"]
        (OUT / (name + ".png")).write_bytes(base64.b64decode(raw))

    def check_width_report(self, path):
        self.send("Runtime.enable")
        self.send("Page.navigate", url=path.resolve().as_uri())
        self.wait("!!document.querySelector('.wr-grid')")
        assert self.js("active.trace.widths_mil.output===18")
        self.click(".wr-net[data-name=VCC3V3] > summary")
        self.shot("offline-widths")
        self.click("[data-wire=VCC3V3]")
        self.wait("document.querySelector('#netname').value==='VCC3V3'")
        self.shot("offline-copper")
        self.click("#stats")
        self.click("#modalBody .primary")
        self.wait("document.querySelector('.wr-net[data-name=VCC3V3]').open")
        for i, width in enumerate((18,16,18,22)):
            self.js(f"document.querySelector('#boardlist').selectedIndex={i};"
                    "document.querySelector('#boardlist').dispatchEvent(new Event('change'))")
            self.wait(f"active.trace.widths_mil.output==={width} && !!document.querySelector('.wr-grid')")
        self.click("#wrLoads")
        self.wait("!!document.querySelector('.wr-source a')")
        self.shot("offline-loads")
        self.click("#wrNets")
        self.shot("offline-narrow",390,850)
        assert self.js("document.documentElement.scrollWidth<=innerWidth")
        self.click("#mode")
        self.wait("!!document.querySelector('#copperMap')")

    def check_report(self,path):
        self.send("Runtime.enable")
        self.send("Page.navigate",url=path.resolve().as_uri())
        self.wait("document.querySelectorAll('#copperMap path').length>0")
        self.shot("report")
        if self.js("!!document.querySelector('#delta')"):
            self.check_delta("report")
        self.click('[data-name=I2C_SDA]')
        self.wait("document.querySelector('#netname').value==='I2C_SDA'")
        self.shot("report-sda")
        self.click("#stats")
        self.wait("document.querySelector('dialog').open")
        self.click("#close")
        self.click("#theme")
        self.js("document.querySelector('#boardlist').selectedIndex=document.querySelector('#boardlist').options.length-1;document.querySelector('#boardlist').dispatchEvent(new Event('change'))")
        self.shot("report-last")

    def check_delta(self, prefix):
        self.click("#delta")
        self.wait("document.querySelector('#delta').getAttribute('aria-pressed')==='true'")
        assert self.js("document.querySelectorAll('[data-added=line]').length===active.diff.paths.length")
        assert self.js("document.querySelectorAll('[data-added=via]').length===active.diff.vias_new")
        assert self.js("document.querySelectorAll('[data-added=part]').length===active.diff.components.length")
        assert self.js("document.querySelector('#footer').innerText.includes('新增')")
        self.shot(prefix+"-added")
        if prefix=="report":
            assert self.js("document.querySelector('#net-title').innerText.includes('新增')")
            self.shot(prefix+"-added-narrow", 390, 840)
            assert self.js("document.querySelector('.layerbar').getBoundingClientRect().right<=innerWidth")
            self.shot(prefix+"-added",1440,900)
        self.js("document.querySelector('#layer').value='2';document.querySelector('#layer').dispatchEvent(new Event('change'))")
        assert self.js("!document.querySelector('[data-added=line]') && document.querySelector('#footer').innerText.includes('0.00 mm')")
        self.js("document.querySelector('#layer').value='both';document.querySelector('#layer').dispatchEvent(new Event('change'))")
        self.click("#stats")
        self.wait("document.querySelector('dialog').open")
        assert self.js("document.querySelector('#modalTitle').innerText.includes('新增')")
        self.click("#close")
        self.js("document.querySelector('#netname').value='I2C_SDA';document.querySelector('#netname').dispatchEvent(new Event('change'))")
        self.shot(prefix+"-added-sda")
        assert self.js("!!document.querySelector('path[data-added=line][data-net=I2C_SDA][opacity=\\\"1\\\"]')")
        self.js("document.querySelector('#netname').value='';document.querySelector('#netname').dispatchEvent(new Event('change'))")
        self.click("#delta")
        self.wait("!document.querySelector('[data-added]')")

    def check_widths(self, url, build=False, model="rules"):
        self.send("Runtime.enable")
        self.send("Page.navigate", url=url)
        self.wait("document.querySelectorAll('[data-example]').length===3 && !!state.path")
        self.click("#settings")
        self.js("document.querySelector('#provider').value="+json.dumps(model))
        self.click("#apply")
        self.click("[data-example='0']")
        self.click("#submit")
        self.wait("!!active?.trace && !processing", 125)
        self.click("[data-tab=widths]")
        self.wait("document.querySelectorAll('.wr-net').length===10")
        assert self.js("active.trace.widths_mil.output===16")
        self.shot("widths")
        self.click("#wrLoads")
        self.wait("document.querySelector('#wrLoadList').innerText.includes('980')")
        self.shot("loads")
        self.click("#wrMath")
        self.wait("document.querySelector('#wrTheory').innerText.includes('IPC')")
        self.click("#wrNets")
        self.click("[data-name=VCC3V3] > summary")
        self.shot("budget")
        self.click("#wrEdit")
        self.wait("!document.querySelector('#wrSave').disabled")
        def field(name, value):
            self.js(f"document.querySelector('[name={name}]').value={value};"
                    f"document.querySelector('[name={name}]').dispatchEvent(new Event('input',{{bubbles:true}}))")
        field("drop_mv", .1)
        self.wait("document.querySelector('#wrSample').innerText.includes('无法生成')")
        assert self.js("document.querySelector('#wrSave').disabled")
        self.shot("budget-blocked")
        field("drop_mv", .45)
        self.wait("document.querySelector('#wrSample').innerText.includes('16 → 18 mil')")
        self.shot("tune")
        self.click("#wrSave")
        self.wait("!processing && active?.trace?.widths_mil.output===18 && tab==='widths'")
        assert self.js("active.planned.lines.some(t=>t.net==='VCC3V3' && t.width===18)")
        self.click("[data-name=VCC3V3] > summary")
        self.shot("tuned")
        self.click("#theme")
        self.shot("tuned-dark", 1152, 800)
        self.click("#theme")
        self.shot("tuned-phone", 414, 868)
        self.shot("tuned-wide", 1440, 900)
        if build:
            self.click("#build")
            self.wait("!processing && (active.built || !!failed)", 850)
            assert self.js("active.built"), self.js("failed")
            self.click("[data-tab=widths]")
            self.click("[data-name=VCC3V3] > summary")
            self.wait("active.trace.stage==='readback'&&active.files.includes('widths_md')")
            self.shot("verified")
            self.click("[data-wire=VCC3V3]")
            self.wait("document.querySelector('#netname').value==='VCC3V3'")
            self.shot("highlight")
        self.click("#out")
        if build:
            self.wait("!!document.querySelector('[data-file=widths]')")
        self.click("#close")
        self.click('[data-sample="widths/combined"]')
        self.wait("active?.built && tab==='widths' && active.trace.nets.length===12",40)
        self.wait("active.trace.widths_mil.output===22 && active.trace.widths_mil.mcu===13")
        self.click("[data-name=VCC3V3] > summary")
        self.shot("combined-readback")
        self.click("#wrEdit")
        self.wait("document.querySelector('#wrSample').innerText.includes('22 mil')",20)
        self.click("#close")
        self.click("[data-wire=VCC3V3]")
        self.wait("document.querySelector('#netname').value==='VCC3V3'")
        self.shot("combined-copper")

    def check(self, url, home, sample, build, board, model):
        self.send("Runtime.enable")
        self.send("Page.navigate", url=url)
        self.wait("document.querySelectorAll('[data-example]').length===3 && !!state.path")
        self.shot("home")
        self.click("#theme")
        self.shot("dark", 1140, 730)
        self.click("#theme")
        self.click("#guide")
        self.click("#temp")
        self.click("#options button")
        self.wait("document.querySelector('#guideError').innerText.length>0")
        self.click("#light")
        self.click("#led")
        self.click("#options button")
        self.wait("!document.querySelector('dialog').open")
        assert "光照" in self.js("document.querySelector('#wish').value")
        assert "温湿度" not in self.js("document.querySelector('#wish').value")
        self.click("#settings")
        self.wait("document.querySelector('dialog').open")
        self.click("#modelManager")
        self.wait("!!document.querySelector('#setup-qwen')")
        self.shot("models")
        if model in ("qwen","liquid"):
            assert self.js("!!state.local["+json.dumps(model)+"]"), "未检测到指定模型，只能校验已安装的模型"
            self.click("#setup-"+model)
            self.wait("!!document.querySelector('#setupOk')&&!processing", 80)
            self.shot("models-checked")
        elif self.js("!state.local.qwen"):
            self.click("#setup-qwen")
            self.wait("!!document.querySelector('#confirmSetup')")
            self.shot("confirm-download")
            self.click("#cancelSetup")
            assert self.js("!state.job.active")
        self.click("#modelBack")
        self.js("document.querySelector('#provider').value="+json.dumps(model))
        assert self.js("document.querySelector('#provider').value")==model
        self.click("#apply")
        self.click("[data-example='0']")
        assert "温湿度" in self.js("document.querySelector('#wish').value")
        if home:
            return
        if sample:
            self.click("#projects button")
            self.wait("!!active?.built", 40)
        else:
            self.click("#submit")
            self.wait("!!active && !processing", 125)
            if not self.js("!!active.design"):
                self.shot("planner-error")
                raise RuntimeError(self.js("active.preview.summary"))
        if build:
            self.click("#build")
            self.wait("state.job.active&&!!document.querySelector('#pause')",40)
            self.click("#pause")
            self.wait("state.job.paused",15)
            self.shot("progress")
            self.click("#pause")
            self.wait("!state.job.paused",15)
            self.wait("!processing && (active.built || !!failed)", 850)
            assert self.js("active.built"), self.js("failed")
        if board:
            data = json.loads(board.read_text("utf-8-sig"))
            self.js("active.board=" + json.dumps({k:data[k] for k in ("components","lines","vias","holes")}) + ";draw('tracks')")
        if self.js("!!active.planned"):
            self.click("[data-tab=proposal]")
            self.shot("preview")
            self.click("[data-tab=layout]")
        if self.js("!!active.board"):
            self.click("[data-tab=tracks]")
            self.shot("tracks")
            import base64
            clip = self.js("(()=>{let {x,y,width,height}=document.querySelector('.canvas').getBoundingClientRect();return {x,y,width,height,scale:1.4}})()")
            raw = self.send("Page.captureScreenshot",format="png",clip=clip)["data"]
            (OUT/"map.png").write_bytes(base64.b64decode(raw))
            self.js("document.querySelector('#netname').value='I2C_SDA';document.querySelector('#netname').dispatchEvent(new Event('change'))")
            self.shot("sda")
            self.click("#stats")
            self.click("#close")
            self.click("#labels")
            self.click("[data-tab=layout]")
        if sample or build:
            self.wait("!processing")
            expected = self.js("active.id")
            self.js("""(async()=>{
                const zip=await api('file',{id:active.id,name:'archive'},true);
                if((await zip.slice(0,2).text())!=='PK')throw Error('archive failed');
                const report=await api('file',{id:active.id,name:'review'},true);
                if(!(await report.text()).includes('copperMap'))throw Error('report failed');
            })()""")
            self.click("[data-tab=results]")
            self.wait("document.querySelectorAll('.checkgrid .card').length>=3")
            self.shot("checks")
            self.click("[data-tab=pcb]")
            self.wait("document.querySelector('.stage img')?.naturalWidth > 0")
            self.shot("pcb")
            self.click("[data-tab=sheet]")
            self.wait("document.querySelector('.stage img')?.naturalWidth > 0")
            self.shot("sheet")
            self.click("[data-tab=layout]")
        self.shot("layout")
        assert self.js("document.querySelectorAll('.part').length") == 14
        self.click("[data-part=U1]")
        self.wait("document.querySelector('#modalBody').innerText.includes('I2C_SDA')")
        self.click("#locate")
        self.click("[data-tab=bom]")
        self.js("document.querySelector('#filter').value='AHT20';document.querySelector('#filter').dispatchEvent(new Event('input'))")
        assert self.js("document.querySelectorAll('tbody tr').length") == 1
        self.click("[data-tab=nets]")
        self.click("[data-tab=angled]")
        self.click("#larger")
        self.click("#fit")
        self.click("#out")
        self.click("#close")
        self.click("#history")
        self.click("#close")
        self.click("[data-tab=layout]")
        self.shot("compact", 1000, 700)
        self.shot("phone", 412, 860)
        if self.js("document.querySelector('#rail').hidden"):
            self.click("#collapse")
        self.wait("!document.querySelector('#rail').hidden")
        self.shot("restored")
        if sample or build:
            self.click("[data-hint='1']")
            self.click("#edit .primary")
            self.wait("active?.preview.status==='blocked'&&!processing", 45)
            self.shot("blocked")
            self.click("#history")
            self.click("#modalBody button:last-child")
            self.wait("active?.built")
            self.click("[data-hint='0']")
            self.click("#edit .primary")
            self.wait("active?.design?.parts.length===16&&!processing", 45)
            self.shot("revision")
            if build:
                self.click("#build")
                self.wait("!processing && (active.built || !!failed)",850)
                assert self.js("active.built"),self.js("failed")
                assert self.js("active.origin")==expected
                assert self.js("active.diff.lines_removed===0&&active.diff.vias_removed===0")
                self.click("[data-tab=results]")
                self.shot("revised-checks")
                self.click("[data-tab=tracks]")
                self.shot("revised-pcb")
                self.check_delta("revised")
            elif sample:
                self.click("#projects button:last-child")
                self.wait("active?.built && !!active.diff && !processing", 45)
                self.click("[data-tab=tracks]")
                self.check_delta("imported")
                assert self.js("active.diff.lines_kept===63 && active.diff.paths.length===7")
        self.click("#new")
        self.wait("!document.querySelector('#home').hidden")


@contextmanager
def target(args):
    data=OUT / "runs" / str(time.time_ns())
    if args.exe:
        if args.planner or args.fixture or args.report or args.board:
            raise ValueError("EXE 测试仅使用实际程序数据")
        proc=subprocess.Popen([str(args.exe.resolve()),"--data",str(data),"--test-session"],
                              creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        ticket=data/".desktop-test"
        try:
            for _ in range(600):
                if ticket.is_file() and ticket.stat().st_size>32:
                    break
                if proc.poll() is not None:
                    raise RuntimeError("EXE 未能启动")
                time.sleep(.1)
            yield ticket.read_text("ascii")
        finally:
            ticket.unlink(missing_ok=True)
            if proc.wait(timeout=45):
                raise RuntimeError("EXE 退出失败")
        return
    backend = None
    if args.planner:
        backend=PlannerPreview()
    if args.fixture:
        from desktop.test_studio import ContractFixture
        backend = ContractFixture()
    app = Studio(data, Path("examples").resolve(), backend)
    if not args.report:
        threading.Thread(target=app.doctor, daemon=True).start()
    with server_for(app) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield server.origin + "/#" + server.key
        finally:
            server.shutdown()


def main(args):
    OUT.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=OUT, ignore_cleanup_errors=True) as tmp:
        profile = Path(tmp)
        with target(args) as url:
            process = subprocess.Popen([chrome(), "--headless=new", "--no-first-run", "--disable-sync",
                "--disable-background-networking", "--disable-default-apps", "--disable-extensions",
                "--remote-debugging-port=0", "--window-size=1440,900", "--user-data-dir=" + str(profile), "about:blank"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                portfile = profile / "DevToolsActivePort"
                for _ in range(130):
                    if portfile.exists() or process.poll() is not None:
                        break
                    time.sleep(.1)
                port = portfile.read_text().splitlines()[0]
                with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=4) as response:
                    page = next(x for x in json.load(response) if x["type"] == "page")
                with connect(page["webSocketDebuggerUrl"], max_size=20000000, proxy=None) as ws:
                    browser = Browser(ws)
                    if args.report and getattr(args, "widths", False):
                        browser.check_width_report(args.report)
                    elif args.report:
                        browser.check_report(args.report)
                    elif args.widths:
                        browser.check_widths(url, args.build, args.model)
                    else:
                        browser.check(url, args.home, args.sample, args.build, args.board,args.model)
                    assert not browser.errors, str(browser.errors)[:600]
                    ws.send(json.dumps({"id": 10000, "method": "Browser.close"}))
                print("Chrome UI smoke passed", OUT)
            finally:
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.terminate()
                    process.wait(timeout=4)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path("runs/desktop-tests"))
    parser.add_argument("--exe",type=Path)
    parser.add_argument("--board",type=Path)
    parser.add_argument("--report",type=Path)
    parser.add_argument("--widths",action="store_true",help="Exercise the trace budget view and changed copper")
    parser.add_argument("--model",choices=("rules","qwen","liquid"),default="rules")
    group = parser.add_mutually_exclusive_group()
    for option in ("home", "sample", "build", "fixture","planner"):
        group.add_argument("--" + option, action="store_true")
    args=parser.parse_args()
    OUT=args.out.resolve()
    main(args)
