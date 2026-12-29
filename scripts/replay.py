"""Run the actual models on the same design / revision / refusal / clarification tasks."""
import argparse
from pathlib import Path
import sys

from wishboard.api import plan, build, verify
from wishboard.board import circuit
from wishboard.checks import require
from wishboard.project import read, dump, filemap, digest

REPO = Path(__file__).resolve().parents[1]


def log(msg):
    print(msg,flush=True)


def replay(target, provider, model, make_boards=False, base=None):
    require(not target.exists(), "请为每次复现选择一个新的目录。")
    cases = read(REPO / "cases/requests.json")
    source = target/"base" if make_boards else (base or REPO/"examples/base")
    if not make_boards:
        verify(source)
        require(not target.resolve().is_relative_to(source.resolve()), "不得在源工程内保存测试。")
    evidence = target / "records"
    evidence.mkdir(parents=True)
    records = []
    for case in cases:
        name = case["id"]
        require(name in ("base","light","conflict","supply"), "不支持的案例名")
        origin = source if case.get("source") else None
        old_files = filemap(origin) if origin else None
        log(f"[{name}] {case['wish']}")
        answer = plan(case["wish"], origin, provider=provider, model=model)
        record = {k:v for k,v in answer.items() if k not in ("source","fingerprint")}
        record["case"] = case
        record["generation"] = None
        dump(evidence/(name+".json"), record)
        log(f"  {answer['model']['name']}  {answer['status']}  {answer['summary']}")
        require(answer["status"] == case["expected"], f"{name} 实际状态与预期不符，已保留响应。")
        require(case.get("reason","") in answer["summary"], "未给出预期原因")
        if answer["status"] == "ready":
            require(case["modules"] == answer["spec"]["modules"], "选型不符，停止生成")
            require(len(circuit(answer["spec"])["parts"]) == case["parts"], "器件数量不符")
            if make_boards:
                out = build(answer, target/name, progress=log)
                verified = verify(out["project"])
                manifest_id = digest(target/name/"manifest.json")
                record["generation"] = {"checks": verified["checks"], "manifest_sha256":manifest_id}
                if origin:
                    delta = verified["checks"]["revision"]
                    require(delta["added_refs"] == ["C7","U4"], "改版增量与目标不符")
                    require(delta["preserved"]["components"] == 14, "未保留全部原有器件")
        else:
            require(not (target/name).exists(), "异常输入不应生成板子")
        if origin:
            require(old_files == filemap(origin), "源工程发生了变化")
            record["source_unchanged"] = True
        dump(evidence/(name+".json"), record)
        records.append({"case":name, "provider":answer["model"]["provider"],"name":answer["model"]["name"],
                        "version":answer["model"]["version"],"status":answer["status"],
                        "built":bool(record["generation"]),"record_sha256":digest(evidence/(name+".json"))})
    dump(evidence/"summary.json",records)
    log(f"共 {len(records)} 个案例符合预期，生成 {sum(r['built'] for r in records)} 个工程。")


def main():
    p=argparse.ArgumentParser(description="WishBoard 复现测试")
    p.add_argument("--output","-o",type=Path,required=True)
    p.add_argument("--provider",choices=["local","api","rules"],default="local")
    p.add_argument("--model",help="本机选 qwen 或 liquid，默认 qwen。API 模式遵循环境配置")
    mode=p.add_mutually_exclusive_group()
    mode.add_argument("--build",action="store_true",help="在独立会话生成两版工程")
    mode.add_argument("--base",type=Path,help="只运行模型时采用指定的真实基础板")
    args=p.parse_args()
    try:
        replay(args.output, args.provider, args.model, args.build, args.base)
    except (ValueError, RuntimeError, OSError) as error:
        print(f"复现未通过。{error}",file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
