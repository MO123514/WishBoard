"""Run three prescribed boundary designs and reopen each from its deliverable copy."""
import argparse
from pathlib import Path
import sys

from wishboard.api import plan, build, verify
from wishboard.checks import require
from wishboard.project import dump, filemap
from .reopen import reopen

CASES = (
    ("low", "5 V 供电，46×30 mm，测量环境光，配一个状态灯。", [46, 30], 16),
    ("low-revision", "保留已有接口，增加一颗 AHT20 采集温湿度。", [46, 30], 18),
    ("high", "65×45 mm，5 V 供电，测温湿度和光照，并加一个状态灯。", [65, 45], 18),
)


def log(message):
    print(message, flush=True)


def run(target):
    target.mkdir(parents=True, exist_ok=False)
    records = target/"records"
    records.mkdir()
    for name, text, size, count in CASES:
        log(f"[{name}] {text}")
        source = target/"low" if name == "low-revision" else None
        original = filemap(source) if source else None
        p = plan(text, source, provider="local",model="qwen")
        dump(records/(name+".json"), {k:v for k,v in p.items() if k not in ("fingerprint","source")})
        log(p["summary"])
        require(p["status"] == "ready" and p["spec"]["size_mm"] == size, "模型或规格与预期不符")
        expected = {"VEML7700","LED"} | ({"AHT20"} if count == 18 else set())
        require(set(p["spec"]["modules"]) == expected, "模块不符，停止生成")
        dest = target/name
        build(p, dest, progress=log)
        checks = verify(dest)["checks"]
        require(checks["pcb"]["parts"] == count, "器件数不符")
        if source:
            require(original == filemap(source), "源工程被改动")
            require(checks["revision"]["preserved"]["lines"] == 65, "旧走线未全部保留")
        result = reopen(dest)
        dump(records/f"reopen-{name}.json",result)
        for key in ("schematic","pcb","rules","routing"):
            require(result[key] == checks[key],f"独立重开结果不符 {key}")
        log(f"{name} 生成与独立重开检查通过。")


def main():
    parser = argparse.ArgumentParser(description="验证板框上下限、反向改版、灯与传感器组合")
    parser.add_argument("-o","--output",type=Path,required=True, help="新的输出目录")
    args = parser.parse_args()
    try:
        run(args.output)
    except (ValueError, RuntimeError, OSError) as error:
        print("边界测试未完成。"+str(error),file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
