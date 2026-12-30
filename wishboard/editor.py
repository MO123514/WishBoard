"""Small, explicit adapter for a private EasyEDA Pro command-line session."""
import json
import os
import shutil
import subprocess
from pathlib import Path

SCRIPTS = Path(__file__).parent / "eda"


class EdaError(RuntimeError):
    pass


class EdaTimeout(EdaError):
    """Completion is unknown. Only an explicitly read-only action may be retried."""


def executable():
    binary = os.environ.get("WISHBOARD_EDA") or shutil.which("lceda-pro") or shutil.which("easyeda-pro")
    if not binary:
        raise EdaError("找不到嘉立创 EDA CLI。请把可执行文件加入 PATH 或设置 WISHBOARD_EDA。")
    return binary


def call(*args, timeout=90, source=None):
    try:
        run = subprocess.run(
            [executable(), *map(str, args)], input=source, capture_output=True,
            encoding="utf-8", errors="replace", timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as error:
        raise EdaTimeout(f"EDA {args[0]} 等待超时。先核对会话和已保存结果，再决定是否重试。") from error
    try:
        result = json.loads(run.stdout)
    except ValueError as error:
        diagnostic = (run.stderr or run.stdout)[:500]
        raise EdaError(f"EDA {args[0]} 未返回 JSON，退出码 {run.returncode}。{diagnostic}") from error
    if run.returncode or not result.get("ok"):
        message = result.get("error", result)
        if isinstance(message,dict) and message.get("code") == "REQUEST_TIMEOUT":
            raise EdaTimeout(f"EDA {args[0]} 等待超时，执行结果未知。请核对保存状态。")
        raise EdaError(f"EDA {args[0]} 失败。{json.dumps(message, ensure_ascii=False)[:1500]}")
    return result.get("value")


def invoke(session, script, args=None, timeout=120):
    # Pass data as a JSON literal on stdin, avoiding the Windows command-line size limit.
    body = "const input = " + json.dumps(args or {}, ensure_ascii=True, allow_nan=False) + ";\n" + script
    return call("invoke", "--session", session, "--code-file", "-", "--timeout", timeout * 1000,
                timeout=timeout + 30, source=body)


def execute(session, name, args=None, timeout=120):
    return invoke(session, (SCRIPTS / name).read_text(encoding="utf-8"), args, timeout)
