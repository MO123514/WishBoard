"""Stable, synchronous entry points for the desktop app and CLI."""
from pathlib import Path
import re
import subprocess

from . import editor, models, planner
from .checks import require
from .project import digest, read


def doctor():
    """Probe the installed command without opening a window or altering a project."""
    info = dict(ok=False, eda="", version="", message="", model_configured=models.configured(),
                local_models=[k for k in models.CATALOG if models.available(k)])
    try:
        info["eda"] = editor.executable()
        cmd = subprocess.run([info["eda"], "--help"], capture_output=True, timeout=15,
                             encoding="utf-8", errors="replace",
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        match = re.search(r"(?:JLCEDA|EasyEDA)\s+Pro\s+([\w.~-]+)", cmd.stdout + cmd.stderr, re.I)
        if not match or cmd.returncode:
            raise RuntimeError("未检测到可用的专业版 CLI。请检查 WISHBOARD_EDA。")
        info.update(version=match.group(1), ok=True,
                    message="已找到嘉立创 EDA 专业版。生成时将复核半离线模式与会话状态。")
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        info["message"] = str(exc)
    return info


def verify(source):
    """Read-only consistency check. No model, network or editor is needed."""
    from .validation import verify_output
    try:
        return verify_output(source)
    except (KeyError, IndexError, TypeError, AttributeError) as error:
        raise ValueError("工程数据缺失或类型异常，请重新导出完整目录。") from error


def _source(source):
    if source is None:
        return None, None, None
    result = verify(source)
    root = Path(result["output"])
    path = root / "manifest.json"
    return str(root), read(path)["spec"], digest(path)


def plan(wish, source=None, *, provider="auto", decision=None, model=None, routing=None):
    """Create a reviewable preview. This never opens or writes to an EDA project."""
    # Persist even the defaults for new API/CLI outputs, so they can be replayed
    # if a later release changes a recommended budget.
    return planner.make_plan(wish, *_source(source), provider, decision, model,
                             {} if routing is None else routing)


def trace_report(source):
    """Recalculate against a verified readback. Also works for 1.0 archives."""
    from .board import circuit
    from .widths import analyze
    root, spec, _ = _source(source)
    result = analyze(circuit(spec), read(Path(root)/"exports/Board.json"), readback=True)
    require(not result["issues"], " ".join(result["issues"]))
    return result


def recalculate(preview, routing):
    """Keep a reviewed model decision and recalculate its physics without model calls."""
    require(preview.get("fingerprint") == planner.signature(preview) and preview.get("trace"),
            "没有可复算的方案，请重新生成方案。")
    root, previous, source_id = _source(preview["source"])
    require(source_id == preview["source_id"], "源工程在预览后发生变化，请重新检查。")
    from .board import circuit
    from .electrical import settings
    before = preview["trace"]["config"]
    if isinstance(routing, dict) and set(routing) != set(before):
        routing = settings(routing, circuit(preview["spec"]), inherit=before)
    updated = planner.make_plan(preview["wish"], root, previous, source_id, "host",
                                preview["decision"], preview["model"], routing)
    for key in ("model", "evidence"):
        updated[key] = preview[key]
    updated["fingerprint"] = planner.signature(updated)
    return updated


def build(preview, output, *, progress=None):
    """Only apply a reviewed plan whose source is still the verified version."""
    require(isinstance(preview, dict) and preview.get("status") == "ready", "只有已通过预检的方案可生成。")
    require(preview.get("fingerprint") == planner.signature(preview), "方案有变化，请重新预览。")
    planner.validate_spec(preview["spec"])
    root, previous, source_id = _source(preview["source"])
    require(source_id == preview["source_id"], "源工程在预览后发生变化，请重新检查。")
    checked = planner.make_plan(preview["wish"], root, previous, source_id,
                                "host", preview["decision"], preview["model"], preview["spec"].get("routing"))
    require(checked["status"] == "ready" and checked["spec"] == preview["spec"], "规格复算不一致，请重新预览。")
    require(checked["trace"] == preview.get("trace"), "线宽方案已变化，请重新预览后确认。")
    target = Path(output).expanduser().resolve()
    require(not root or not target.is_relative_to(root), "不能把新版输出写到原工程内。")
    require(not target.exists() or (target.is_dir() and not any(target.iterdir())), "请选择新目录或空目录。")
    from .workflow import run
    return run(preview, target, progress or (lambda _: None))
