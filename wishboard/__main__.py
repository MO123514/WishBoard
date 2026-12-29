"""Command line for reproducible design plans, generation, and offline checks."""
import argparse
import json
from pathlib import Path
import sys

from .api import plan, verify, build, doctor
from .project import read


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
    preview.add_argument("-o","--output",type=Path,help="保存预览 JSON。生成时请提供此文件")
    apply = commands.add_parser("build",help="按已确认的预览生成独立工程")
    apply.add_argument("plan",type=Path,help="上一步已审阅的预览 JSON")
    apply.add_argument("-o","--output",type=Path,required=True,help="新目录或空目录")
    check = commands.add_parser("verify",help="离线复核输出完整性及检查记录")
    check.add_argument("source",type=Path,help="完整输出目录或其中的工程索引")
    args = parser.parse_args(arguments)
    try:
        if args.action == "plan":
            if args.host and args.provider != "host":
                raise ValueError("宿主模型记录应配合 --provider host 使用。")
            payload = read(args.host) if args.host else {}
            result = plan(args.wish,args.source,provider=args.provider,
                          model=payload.get("model",args.model),decision=payload.get("decision"))
            if args.output:
                if result["source"] and args.output.resolve().is_relative_to(result["source"]):
                    raise ValueError("请将预览文件保存到源工程以外。")
                args.output.parent.mkdir(parents=True,exist_ok=True)
                with args.output.open("x",encoding="utf-8",newline="\n") as f:
                    json.dump(result,f,ensure_ascii=False,indent=2,allow_nan=False)
                    f.write("\n")
                result = {k:result[k] for k in ("status","summary","changes","issues","suggestions","model","spec")}
                result["saved"] = str(args.output)
        elif args.action == "build":
            result = build(read(args.plan),args.output,progress=lambda s:print(s,file=sys.stderr,flush=True))
        elif args.action == "verify":
            result = verify(args.source)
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
