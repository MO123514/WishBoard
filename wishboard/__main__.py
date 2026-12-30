"""Command line for reproducible design plans, generation, and offline checks."""
import argparse
import json
from pathlib import Path
import sys

from .api import plan, verify, build, doctor, trace_report
from .project import read
from .trace_report import markdown
from .widths import metrics


def _pairs(options):
    out = {}
    for item in options:
        name, eq, value = item.partition("=")
        key = name.strip().upper()
        if not eq or not key or key in out:
            raise ValueError("请使用不重复的 位号=数值 或 网络名=数值。")
        out[key] = float(value)
    return out


def _routing(args):
    opts = read(args.routing) if args.routing else {}
    if not isinstance(opts, dict):
        raise ValueError("线宽参数文件必须是 JSON 对象。")
    for key in ("copper_um", "ambient_c", "rise_c", "drop_mv", "margin_pct"):
        if getattr(args, key) is not None:
            opts[key] = getattr(args, key)
    for key, values in (("currents_ma", args.current_ma), ("net_drop_mv", args.net_drop_mv)):
        if values:
            if not isinstance(opts.get(key, {}), dict):
                raise ValueError(f"{key} 必须是 JSON 对象。")
            opts.setdefault(key, {}).update(_pairs(values))
    return opts or None


def main(arguments=None):
    parser = argparse.ArgumentParser(prog="python -m wishboard", description="许愿式 STM32 传感板设计与改版")
    commands = parser.add_subparsers(dest="action",required=True)
    commands.add_parser("doctor",help="查看本机 EDA 和模型配置")
    preview = commands.add_parser("plan",help="解析需求并预览，不写 EDA 工程")
    preview.add_argument("wish",help="中文设计需求")
    preview.add_argument("--source",help="原始 WishBoard 输出目录或其中的工程索引")
    preview.add_argument("--provider",choices=["auto","rules","local","api","host"],default="auto")
    preview.add_argument("--model",help="本机选择 qwen 或 liquid，API 模式传服务模型名")
    preview.add_argument("--host",help="宿主模型的 JSON 记录，含 model 和 decision 字段")
    preview.add_argument("--routing",type=Path,help="线宽参数 JSON 文件，显式命令行参数优先")
    preview.add_argument("--copper-um",type=float,help="成品外层铜厚 µm（默认 35）")
    preview.add_argument("--ambient-c",type=float,help="环境温度 °C（默认 25）")
    preview.add_argument("--rise-c",type=float,help="允许温升 °C（默认 10）")
    preview.add_argument("--drop-mv",type=float,help="各网络最大压降 mV（默认 5）")
    preview.add_argument("--margin-pct",type=float,help="电流余量百分比（默认 25）")
    preview.add_argument("--current-ma",action="append",default=[],help="器件工作电流，如 U1=12，可重复")
    preview.add_argument("--net-drop-mv",action="append",default=[],help="单网限值，如 VCC3V3=0.45，可重复")
    preview.add_argument("-o","--output",type=Path,help="保存预览 JSON。生成时请提供此文件")
    apply = commands.add_parser("build",help="按已确认的预览生成独立工程")
    apply.add_argument("plan",type=Path,help="上一步已审阅的预览 JSON")
    apply.add_argument("-o","--output",type=Path,required=True,help="新目录或空目录")
    check = commands.add_parser("verify",help="离线复核输出完整性及检查记录")
    check.add_argument("source",type=Path,help="完整输出目录或其中的工程索引")
    traces = commands.add_parser("widths",help="复算已生成工程的每网线宽，也支持 1.0 结果")
    traces.add_argument("source",type=Path,help="完整输出目录或其中的工程索引")
    traces.add_argument("--json",action="store_true",help="输出机器可读 JSON，默认中文 Markdown")
    args = parser.parse_args(arguments)
    try:
        if args.action == "plan":
            if args.host and args.provider != "host":
                raise ValueError("宿主模型记录应配合 --provider host 使用。")
            payload = read(args.host) if args.host else {}
            result = plan(args.wish,args.source,provider=args.provider,
                          model=payload.get("model",args.model),decision=payload.get("decision"),routing=_routing(args))
            if args.output:
                if result["source"] and args.output.resolve().is_relative_to(result["source"]):
                    raise ValueError("请将预览文件保存到源工程以外。")
                args.output.parent.mkdir(parents=True,exist_ok=True)
                with args.output.open("x",encoding="utf-8",newline="\n") as f:
                    json.dump(result,f,ensure_ascii=False,indent=2,allow_nan=False)
                    f.write("\n")
                short = {k:result[k] for k in ("status","summary","changes","issues","suggestions","model","spec")}
                if "trace" in result:
                    short["trace"] = metrics(result["trace"])
                result = short
                result["saved"] = str(args.output)
        elif args.action == "build":
            result = build(read(args.plan),args.output,progress=lambda s:print(s,file=sys.stderr,flush=True))
        elif args.action == "verify":
            result = verify(args.source)
        elif args.action == "widths":
            result = trace_report(args.source)
            if not args.json:
                print(markdown(result),end="")
                return 0
        else:
            result = doctor()
        print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
        if not result.get("ok",True):
            return 1
        return {"blocked":3,"clarify":2}.get(result.get("status"),0)
    except (OSError,ValueError,RuntimeError) as exc:
        print(f"WishBoard 未完成。{exc}",file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
