"""Exercise the *compiled binary* with simulated USART and I2C data.

This is a processor-level test with synthetic peripherals. It does not model
waveforms, electrical margins, real time, or a physical sensor.
"""
from pathlib import Path
import argparse
import struct
import sys

from wishboard.checks import require
from wishboard.project import digest, read, dump

try:
    import unicorn as uc
    import unicorn.arm_const as reg
except ImportError:
    uc = None

FLASH, RAM, A, B = 0x08000000, 0x20000000, 0x50000000, 0x50000400
UART, I2C, SYST = 0x40004400, 0x40005400, 0xE000E010


def pack_air(h, t):
    # Build a synthetic 40-bit data field followed by CRC-8, initial value FF.
    payload = bytes([0x18])+((h<<20)|t).to_bytes(5,"big")
    checksum = 255
    for octet in payload:
        checksum ^= octet
        for _ in range(8):
            checksum = ((checksum << 1) ^ (0x131 if checksum & 0x80 else 0))
    return payload + bytes([checksum])


def word(value):
    return struct.pack("<I",value)


class Bus:
    """A minimal, deterministic slave. Fail once, then permit the next sample."""
    def __init__(self, config, fault):
        self.cfg, self.fault = config, fault
        self.status, self.count = 0, 0
        self.writes, self.uart, self.led = bytearray(),bytearray(),[]
        self.read = b""
        self.addresses = set()
        self.done = False
        self.transactions = []
        self.expect_restart = False
        self.ticks = 0
        self.bad_cycle = True
        self.injected = False

    def start(self, value):
        addr = (value>>1)&0x7f
        n = (value>>16)&255
        self.addresses.add(addr)
        rd = bool(value & (1<<10))
        self.auto = bool(value & (1<<25))
        self.count = n
        self.transactions.append((addr,rd,n))
        target_light = self.fault in ("light_nack","light_stall") and addr == 0x10
        if (self.fault in ("nack","stall") or target_light) and not self.injected:
            self.status = (1<<4)|(1<<5) if self.fault.endswith("nack") else 0
            self.injected=True
            return
        if self.expect_restart:
            require(rd and addr==0x10 and n==2, "VEML7700 重复起始错误")
            self.expect_restart=False
        if rd:
            require(self.auto,"读传输缺少自动 STOP")
            if addr==0x38 and n==1:
                self.read = bytes([0 if self.bad_cycle and self.fault=="cal" else 0x18])
            elif addr==0x38 and n==7:
                require(self.writes==bytes.fromhex("ac3300"), "AHT20 触发命令异常")
                self.read = pack_air(524288,393216) if self.bad_cycle else pack_air(786432,196608)
                if self.bad_cycle and self.fault=="crc":
                    self.read=self.read[:6]+bytes([self.read[6]^1])
                if self.bad_cycle and self.fault=="busy":
                    self.read=b"\x98"+self.read[1:]
            elif addr==0x10 and n==2:
                require(self.writes==b"\x04","光照寄存器选择错误")
                self.read=bytes.fromhex("3412")
            else:
                raise RuntimeError(f"意外的读操作 {addr:#x} {n}")
            self.status=4
        else:
            self.writes.clear()
            self.addr=addr
            self.status=2

    def access(self, cpu, kind, addr, size, value, _):
        if kind==uc.UC_MEM_READ:
            if addr==SYST:
                self.ticks+=1
                cpu.mem_write(addr,word(0x10005))
            elif addr==UART+0x1C:
                cpu.mem_write(addr,word(0x80))
            elif addr==I2C+0x18:
                cpu.mem_write(addr,word(self.status))
            elif addr==I2C+0x24:
                require(len(self.read)>0,"读取超出模拟帧")
                cpu.mem_write(addr,word(self.read[0]))
                self.read=self.read[1:]
                self.status=4 if self.read else 32
            return
        if addr==I2C+4 and value & (1<<13):
            self.start(value)
        elif addr==I2C+0x1C:
            self.status &= ~value
        elif addr==I2C+0x28:
            self.writes.append(value&255)
            self.count-=1
            if self.count==0:
                if self.addr==0x38:
                    require(self.writes==b"\xac\x33\x00" and self.auto,"AHT20 命令或 STOP 错误")
                else:
                    require(self.addr==0x10 and ((self.writes==b"\x00\x00\x00" and self.auto) or
                            (self.writes==b"\x04" and not self.auto)), "VEML7700 配置或重复起始错误")
                self.status=32 if self.auto else 64
                self.expect_restart=not self.auto
        elif addr==A+0x18:
            self.led.append(value)
        elif addr==UART+0x28:
            self.uart.append(value&0xff)
            if value==10:
                channels=self.cfg["WB_AHT"]+self.cfg["WB_VEML"]
                complete=self.uart.count(10)-1
                if complete>=channels:
                    self.bad_cycle=False
                if complete>=2*channels:
                    self.done=True
                    cpu.emu_stop()

    def run(self, image):
        if uc is None:
            raise RuntimeError("此项可选验证需要 Unicorn 2.1.4，请见 firmware/README.md。")
        cpu=uc.Uc(uc.UC_ARCH_ARM,uc.UC_MODE_THUMB|uc.UC_MODE_MCLASS)
        cpu.ctl_set_cpu_model(reg.UC_CPU_ARM_CORTEX_M0)
        cpu.mem_map(FLASH,32768)
        cpu.mem_write(FLASH,image)
        cpu.mem_protect(FLASH,32768,uc.UC_PROT_READ|uc.UC_PROT_EXEC)
        cpu.mem_map(RAM,8192)
        for region in (0x40004000,0x40005000,0x40021000,A,0xE000E000):
            cpu.mem_map(region,4096)
        cpu.mem_write(A,word(0xEBFFFFFF))
        cpu.mem_write(B,word(0xFFFFFFFF))
        cpu.hook_add(uc.UC_HOOK_MEM_READ|uc.UC_HOOK_MEM_WRITE,self.access,begin=0x40000000,end=0xE000EFFF)
        sp,pc=struct.unpack_from("<II",image)
        cpu.reg_write(reg.UC_ARM_REG_SP,sp)
        cpu.emu_start(pc,FLASH+len(image),timeout=6_000_000,count=750000)
        require(self.done,"未收到两轮完整串口数据，可能存在阻塞")
        def rd(address):
            return int.from_bytes(cpu.mem_read(address,4),"little")
        require(rd(A+32)&0xff00==0x1100 and rd(A)&0xf0==0xa0 and rd(UART+12)==139, "USART2 初始化不符")
        require(rd(B+32)&0xff000000==0x66000000 and rd(B+4)&0xc0==0xc0 and rd(B)&0xf000==0xa000,
                "PB6/PB7 复用功能或开漏配置不符")
        require(rd(A)&0xfc000000==0xEBFFFFFF&0xfc000000, "调试引脚被改动")
        require(rd(0x40021034)&3==3 and rd(0x4002103C)&0x220000==0x220000,"外设时钟未开启")
        require(rd(I2C+16)==0x30621214 and rd(I2C)==1,"I2C 初始化不符")
        require(rd(SYST+4)==15999 and self.ticks>2000,"缺少轮询间隔")
        require((16 in self.led) == bool(self.cfg["WB_LED"]), "LED 与装配选项冲突")
        want=({0x38} if self.cfg["WB_AHT"] else set()) | ({0x10} if self.cfg["WB_VEML"] else set())
        require(want==self.addresses, "实际访问地址和所选模块不符")
        expected=["WishBoard G030 "+self.cfg["WB_TAG"]]
        if self.cfg["WB_AHT"]:
            first={"ok":"T_centiC=2500 RH_centiPct=5000","crc":"CRC_ERROR","busy":"BUSY",
                   "cal":"CAL_REQUIRED","nack":"I2C_ERROR","stall":"I2C_ERROR"}
            expected.append("AHT20 "+first["ok" if self.fault.startswith("light_") else self.fault])
        lux="VEML7700 ALS_raw=4660 gain=1 it_ms=100"
        if self.cfg["WB_VEML"]:
            bad_light=self.fault.startswith("light_") or (not self.cfg["WB_AHT"] and self.fault in ("nack","stall"))
            expected.append("VEML7700 I2C_ERROR" if bad_light else lux)
        if self.cfg["WB_AHT"]:
            expected.append("AHT20 T_centiC=-1250 RH_centiPct=7500")
        if self.cfg["WB_VEML"]:
            expected.append(lux)
        lines=self.uart.decode("ascii").splitlines()
        require(expected==lines,f"串口响应与预期不符 {lines}")
        return {"test":self.fault,"uart":lines,"addresses":[f"0x{a:02X}" for a in sorted(self.addresses)],
                "transfers":len(self.transactions),"passed":True}


def simulate(folder):
    meta=read(folder/"build.json")
    require(digest(folder/"wishboard.bin")==meta["files"]["wishboard.bin"],"编译镜像已变化")
    image=(folder/"wishboard.bin").read_bytes()
    tests=["ok","nack","stall"]+(["crc","busy","cal"] if meta["config"]["WB_AHT"] else [])
    if meta["config"]["WB_AHT"] and meta["config"]["WB_VEML"]:
        tests.extend(["light_nack","light_stall"])
    records=[Bus(meta["config"],t).run(image) for t in tests]
    return {"engine":"Unicorn "+uc.__version__,"peripherals":"synthetic","hardware_tested":False,
            "image_sha256":meta["files"]["wishboard.bin"],"tests":records}


def main():
    parser=argparse.ArgumentParser(description="运行固件镜像，用合成外设数据复核串口输出和异常恢复")
    parser.add_argument("folder",type=Path)
    parser.add_argument("--output","-o",type=Path)
    args=parser.parse_args()
    result=simulate(args.folder)
    if args.output:
        require(not args.output.exists(),"请选择新报告文件")
        args.output.parent.mkdir(parents=True,exist_ok=True)
        dump(args.output,result)
    print("模拟外设验证通过", [x["test"] for x in result["tests"]])
    return 0


if __name__=="__main__":
    raise SystemExit(main())
