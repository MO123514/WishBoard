"""Build a bare-metal STM32G030F6 bring-up image only for a checked WishBoard."""
import argparse
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys

from wishboard.api import verify
from wishboard.board import SENSORS, MCU
from wishboard.checks import require, keyed
from wishboard.project import digest, dump, read

ROOT = Path(__file__).resolve().parent


def configuration(result):
    root=Path(result["output"])
    spec=read(root/"manifest.json")["spec"]
    parts=keyed(read(root/"exports/Board.json")["components"],"ref")
    nets={k:{p["num"]:p["net"] for p in v["pads"]} for k,v in parts.items()}
    require(spec["mcu"]==MCU and spec["uart_baud"]==115200 and spec["i2c_hz"]==100000,
            "芯片、串口或总线配置不符")
    led="LED" in spec["modules"]
    pins={1:"I2C_SDA",20:"I2C_SCL",9:"UART_TX",10:"UART_RX",18:"SWDIO",19:"SWCLK",6:"NRST"}
    if led:
        pins[11]="LED_IO"
    for num,net in pins.items():
        require(nets["U1"][str(num)]==net,f"固件引脚与焊盘不匹配 U1.{num}")
    require(nets["J2"]["2"]=="SWCLK" and nets["J2"]["3"]=="SWDIO","需要新版 SWD 接口")
    require(("U3" in parts)==("AHT20" in spec["modules"]) and
            ("U4" in parts)==("VEML7700" in spec["modules"]) and ("D1" in parts)==led, "传感器实装清单不符")
    config={"WB_AHT":int("U3" in parts),"WB_VEML":int("U4" in parts),"WB_LED":int(led),
            "WB_AHT_ADDR":SENSORS["AHT20"],"WB_VEML_ADDR":SENSORS["VEML7700"],
            "WB_BAUD":spec["uart_baud"],"WB_TAG":digest(root/"manifest.json")[:12]}
    return config


def toolchain(location=None):
    directory = location or os.environ.get("WISHBOARD_ARM_BIN")
    def find(name):
        command="arm-none-eabi-"+name
        path=shutil.which(command, path=str(directory)) if directory else shutil.which(command)
        if not path and os.name=="nt" and not directory:
            path=shutil.which(command,path="D:/DevTools/PlatformIO/core/packages/toolchain-gccarmnoneeabi/bin")
        if not path:
            raise RuntimeError(f"找不到 {command}。通过 --toolchain 指定 Arm GNU Toolchain 的 bin 目录。")
        return str(Path(path).resolve())
    return find("gcc"),find("objcopy"),find("size")


def build(source,output,tools=None):
    result=verify(source)
    config=configuration(result)
    gcc,copy,size=toolchain(tools)
    folder=Path(result["output"])
    target=Path(output).resolve()
    require(not target.is_relative_to(folder) and not target.exists(), "请选择原工程之外的新固件目录")
    target.mkdir(parents=True)
    for file in ("main.c","stm32g030f6.ld"):
        shutil.copyfile(ROOT/file,target/file)
    header="".join(f"#define {k} {json.dumps(v)}\n" for k,v in config.items())
    (target/"wishboard_config.h").write_text(header,encoding="ascii",newline="\n")

    def run(cmd):
        return subprocess.run(cmd,cwd=target,check=True,timeout=90,stdout=subprocess.PIPE,
                              encoding="utf8",errors="replace").stdout.strip()
    version=run([gcc,"--version"]).splitlines()[0]
    flags=["-mcpu=cortex-m0plus","-mthumb","-Os","-std=gnu11","-ffreestanding","-fno-builtin",
           "-fdata-sections","-ffunction-sections","-Wall","-Wextra","-Werror",
           "-fno-unwind-tables","-fno-asynchronous-unwind-tables","-nostdlib","-nostartfiles",
           "-Wl,--gc-sections","-Wl,-Map=wishboard.map","-T","stm32g030f6.ld",
           "main.c","-lgcc","-o","wishboard.elf"]
    run([gcc,*flags])
    run([copy,"-O","binary","wishboard.elf","wishboard.bin"])
    run([copy,"-O","ihex","wishboard.elf","wishboard.hex"])
    data=(target/"wishboard.bin").read_bytes()
    sp,reset=struct.unpack_from("<II",data)
    require(len(data)<=32768 and sp==0x20002000 and (reset & 1) == 1 and
            0x080000C0 <= (reset & ~1) < 0x08000000+len(data), "镜像大小、栈或复位入口无效")
    report={"toolchain":version,"flags":flags,"manifest_sha256":digest(folder/"manifest.json"),
            "config":config,"size":run([size,"wishboard.elf"]).splitlines()[-1].split()[:3],
            "image_bytes":len(data),"flash_base":"0x08000000","initial_sp":f"0x{sp:08X}",
            "reset_vector":f"0x{reset:08X}","hardware_tested":False,
            "files":{n:digest(target/n) for n in ("main.c","stm32g030f6.ld","wishboard_config.h",
                                                  "wishboard.elf","wishboard.bin","wishboard.hex")}}
    dump(target/"build.json",report)
    return report


def main():
    parser=argparse.ArgumentParser(description="根据已核验工程编译 STM32G030F6 裸机测试固件")
    parser.add_argument("source",type=Path)
    parser.add_argument("-o","--output",type=Path,required=True)
    parser.add_argument("--toolchain",type=Path,help="Arm GCC 工具的 bin 目录")
    args=parser.parse_args()
    try:
        info=build(args.source,args.output,args.toolchain)
        print(info["toolchain"])
        print(f"板卡 {info['config']['WB_TAG']}，固件 {info['image_bytes']} B，复位入口 {info['reset_vector']}")
    except (RuntimeError,ValueError,OSError,subprocess.SubprocessError) as error:
        print(f"编译未完成。{error}",file=sys.stderr)
        return 1
    return 0


if __name__=="__main__":
    raise SystemExit(main())
