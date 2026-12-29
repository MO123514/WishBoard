"""Keep optional model credentials inside this session and its one-shot planning child."""
import json
import multiprocessing as mp
import os
from urllib.parse import urlsplit


def settings(data):
    url = data.get("url","").strip().rstrip("/")
    name = data.get("model","").strip()
    key = data.get("key","")
    if not url or not name or len(url)>1024 or len(name)>180 or len(key)>4096:
        raise ValueError("请填写完整的模型服务地址和模型名。")
    parts = urlsplit(url)
    local = parts.hostname in ("127.0.0.1", "localhost", "::1")
    if not parts.hostname or parts.username or parts.password or parts.query or parts.fragment:
        raise ValueError("服务地址不能包含账户、密码、查询参数或片段。")
    if parts.scheme != "https" and not (parts.scheme=="http" and local):
        raise ValueError("远程模型服务必须使用 HTTPS。本机服务可使用 http://127.0.0.1。")
    if any(c in url+name+key for c in ("\n","\r","\x00")):
        raise ValueError("模型设置包含无效字符。")
    return {"url":url, "model":name, "key":key}


def _plan_in_child(out, cfg, wish, source):
    try:
        # This is a fresh process. No changes to the parent or machine environment.
        os.environ.update(WISHBOARD_BASE_URL=cfg["url"],WISHBOARD_MODEL=cfg["model"],
                          WISHBOARD_API_KEY=cfg["key"])
        from wishboard.api import plan
        result=plan(wish,source=source,provider="api")
        if cfg["key"] and len(cfg["key"])>=6 and cfg["key"] in json.dumps(result,ensure_ascii=False):
            raise ValueError("服务响应中包含密钥，已拒绝保存。")
        out.send((True,result))
    except Exception as exc:
        reason=str(exc)
        if cfg["key"]:
            reason=reason.replace(cfg["key"],"[已隐藏]")
        out.send((False,reason[:1000]))
    finally:
        out.close()


def plan_in_session(cfg, wish, source):
    ctx=mp.get_context("spawn")
    incoming,outgoing=ctx.Pipe(duplex=False)
    proc=ctx.Process(target=_plan_in_child,args=(outgoing,cfg,wish,source))
    proc.start()
    outgoing.close()
    try:
        if not incoming.poll(240):
            raise RuntimeError("模型服务等待超时。请检查配置，或改用本地规则。")
        ok,result=incoming.recv()
        if not ok:
            raise ValueError(result)
        return result
    except EOFError as error:
        raise RuntimeError("模型进程意外退出，请检查本机服务或改用本地规则。") from error
    finally:
        incoming.close()
        proc.join(timeout=2)
        if proc.is_alive():
            proc.terminate()
            proc.join(timeout=5)
