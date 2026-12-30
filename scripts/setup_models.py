"""Optional Windows x64 local inference. Download only on an explicit invocation."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import sys
import tempfile
import urllib.request
import zipfile

from wishboard.models import CATALOG, model_files

TAG = "b13368"
RUNTIME = f"llama-{TAG}-bin-win-cpu-x64.zip"
RUNTIME_HASH = "6ddc1b22f4d41c191097cb1474e6ccc64d76f006c2b178cb04c61e64cddc103f"


def console(message):
    print(message, flush=True)


def confirm(file, expected, report=console):
    report("正在校验 " + file.name)
    with file.open("rb") as stream:
        actual = hashlib.file_digest(stream,"sha256").hexdigest()
    if actual != expected:
        raise RuntimeError(f"{file.name} 校验失败。已保留文件，未覆盖或执行。")
    report("校验通过 " + file.name)


def download(url, path, expected, check, report=console, stop=None):
    def check_stop():
        if stop and stop.is_set():
            raise RuntimeError("已停止下载。已下载部分保留在模型目录，可再次点击下载续传。")

    check_stop()
    if path.is_file():
        confirm(path,expected,report)
        return
    if check:
        raise FileNotFoundError(f"缺少 {path.name}")
    report("正在连接，准备下载 " + path.name)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(path.suffix+".partial")
    start = partial.stat().st_size if partial.exists() else 0
    if start:
        with partial.open("rb") as f:
            complete = hashlib.file_digest(f,"sha256").hexdigest() == expected
        if complete:
            check_stop()
            partial.rename(path)
            report("续传文件校验通过 " + path.name)
            return
    headers = {"User-Agent":"WishBoard-Setup/1"}
    if start:
        headers["Range"] = f"bytes={start}-"
    req = urllib.request.Request(url,headers=headers)
    with urllib.request.urlopen(req, timeout=100) as response:
        if not response.url.startswith("https://"):
            raise RuntimeError("重定向到了非 HTTPS 站点")
        resume = start and response.status == 206
        if resume and not response.headers.get("Content-Range","").startswith(f"bytes {start}-"):
            raise RuntimeError("服务器续传位置与本地文件不一致")
        written = start if resume else 0
        size = int(response.headers.get("Content-Length",0))
        total = written + size if size else 0
        with partial.open("ab" if resume else "wb") as out:
            while True:
                check_stop()
                chunk=response.read(1024*1024)
                if not chunk:
                    break
                out.write(chunk)
                written += len(chunk)
                if written//(8*1024*1024) != (written-len(chunk))//(8*1024*1024) or written==total:
                    pct = f"  {100*written/total:.0f}%" if total else ""
                    report(f"{path.name}  {written/1e6:.1f} MB" + pct)
        if total and written != total:
            raise RuntimeError("下载中断，已保留临时文件。请重试以继续下载。")
    check_stop()
    confirm(partial, expected, report)
    check_stop()
    partial.rename(path)


def runtime(root, check, report=console, stop=None):
    directory = root / "tools/llama.cpp" / TAG
    archive = directory / RUNTIME
    download("https://github.com/ggml-org/llama.cpp/releases/download/"+TAG+"/"+RUNTIME,
             archive,RUNTIME_HASH,check,report,stop)
    dest = directory/"bin"
    with zipfile.ZipFile(archive) as z:
        items = [i for i in z.infolist() if not i.is_dir()]
        if any(Path(i.filename).name != i.filename or ":" in i.filename for i in items):
            raise ValueError("压缩包目录结构异常")
        if not dest.exists() and not check:
            with tempfile.TemporaryDirectory(dir=directory) as temp:
                p = Path(temp)/"bin"
                p.mkdir()
                for item in items:
                    with z.open(item) as src,(p/item.filename).open("xb") as out:
                        shutil.copyfileobj(src,out)
                p.rename(dest)
        for item in items:
            target = dest/item.filename
            if not target.is_file() or target.read_bytes() != z.read(item):
                raise RuntimeError("运行文件与已验证发布包不符，未覆盖 " + item.filename)
    report("运行时已核对 " + TAG)


def setup(model, *, check, report=console, stop=None):
    if model not in (*CATALOG, "both"):
        raise ValueError("请选择受支持的模型。")
    if os.name != "nt" or os.environ.get("PROCESSOR_ARCHITECTURE","").upper() not in ("AMD64","X86_64"):
        raise RuntimeError("该安装脚本面向 Windows x64。其他平台请根据文档配置本机服务。")
    if os.getenv("WISHBOARD_GGUF") or os.getenv("WISHBOARD_LLAMA_SERVER"):
        raise RuntimeError("安装时请使用 WISHBOARD_AI_HOME 指定整套工具根目录，勿单独覆盖文件路径。")
    root = Path(os.environ.get("WISHBOARD_AI_HOME","D:/AI"))
    if not root.is_absolute():
        raise ValueError("模型根目录应为绝对路径")
    if not root.parent.exists() and not Path(root.anchor).is_dir():
        raise ValueError("模型所在的盘符不可用，请设置 WISHBOARD_AI_HOME 后重启。")
    runtime(root,check,report,stop)
    for key in (list(CATALOG) if model=="both" else [model]):
        vendor, name, filename, revision, expected = CATALOG[key]
        url = f"https://huggingface.co/{vendor}/{name}/resolve/{revision}/{filename}"
        _, file = model_files(key)
        download(url,file,expected,check,report,stop)


def main():
    parser=argparse.ArgumentParser(description="下载或检查官方 llama.cpp 运行时和指定的 GGUF 权重")
    parser.add_argument("model", choices=["qwen","liquid","both"])
    parser.add_argument("--check",action="store_true",help="仅读取并核对已安装文件，全程离线")
    opts=parser.parse_args()
    setup(opts.model,check=opts.check)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError,RuntimeError,OSError,zipfile.BadZipFile) as err:
        print("未完成。",str(err),file=sys.stderr)
        raise SystemExit(1)
