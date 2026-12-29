# STM32G030F6P6TR 上电测试固件

本目录给 WishBoard 用户提供一个能在板上逐个检查接口的起点。程序从已验证的工程读取规格，检查芯片的焊盘网络和模块组合，然后编译同一份 C 源码。程序没有引导加载器，不写选项字节。当前完成了交叉编译和指令级模拟，尚未连接实板。

| 示例 | 预编译文件 | 固件长度 | 模拟记录 |
| --- | --- | ---: | --- |
| 温湿度板 | [Intel HEX](verified/base/wishboard.hex) · [BIN](verified/base/wishboard.bin) | 1,768 B | [6 个场景](verified/base/simulation.json) |
| 温湿度加光照 | [Intel HEX](verified/light/wishboard.hex) · [BIN](verified/light/wishboard.bin) | 1,960 B | [8 个场景](verified/light/simulation.json) |

## 按实际工程编译

在仓库根目录执行。需要 Python 3.11+ 和包含 gcc、objcopy、size 的 [Arm GNU Toolchain](https://developer.arm.com/downloads/-/arm-gnu-toolchain-downloads)。把工具链 bin 目录加入 PATH，或用 `--toolchain` 指定。已编译版本为 GNU Tools for Arm Embedded Processors 7.2.1，选项见各自的 build.json。不同编译器的二进制大小可能不同。

```powershell
python -X utf8 -m firmware.build examples/base -o runs/firmware/base
python -X utf8 -m firmware.build examples/light -o runs/firmware/light
```

每次选择新的输出目录。程序在编译前检查原工程及 U1 引脚，编译后检查闪存容量、初始栈指针、Thumb 复位向量和入口范围。输出 `wishboard.elf`、`wishboard.hex`、`wishboard.bin`、链接映射、编译参数及 `wishboard_config.h`。配置里的 WB_TAG 对应 manifest.json 的 SHA-256 前 12 位，可与串口首行对照。

## 运行模拟

可选的 [Unicorn 2.1.4](https://pypi.org/project/unicorn/2.1.4/) 运行编译出的 Thumb 指令。测试脚本给内存映射外设提供合成的传感器帧、状态位和时钟节拍。它检查实际的 GPIO 设置、外设使能、访问地址、命令顺序、数据换算、超时退出和下一次读数。模拟不验证电气、真实时序、校准或传感器精度。

```powershell
python -m pip install --target D:\DevTools\STM32\simulation\unicorn-2.1.4 unicorn==2.1.4
$env:PYTHONPATH = 'D:\DevTools\STM32\simulation\unicorn-2.1.4'
python -X utf8 -m firmware.simulate firmware/verified/base
python -X utf8 -m firmware.simulate firmware/verified/light
```

正常合成帧对应 25.00 °C 和 50.00 %RH，第二轮为 −12.50 °C 和 75.00 %RH，光照通道使用字节 34、12（十六进制），预期为 4660。异常覆盖 NACK、无事件超时、CRC 错误、忙状态、校准标志异常。双模块另对光照设备分别注入 NACK 和超时。校准异常时只报告 `CAL_REQUIRED`，不尝试写入厂商校准区。

## 接线与台架检查

1. 断电状态核对器件方向、短路、J1 与 J2 的 1 脚。比照本次 [原理图](../examples/light/exports/Schematic.png) 和 [板图](../examples/light/exports/PCB.png)。早期试验板的两排接口位置及 J2 的 2、3 脚顺序与这里不同。
2. J1 从 1 到 4 为稳压 5 V 输入、GND、TX、RX。使用限流直流源，先量 U2 输出与 U1 电源脚，记录实测电压和空载电流。出现短路、异常发热或输出异常时断电排查。串口用 3.3 V 逻辑，共地，TX 与适配器 RX 相连。避免电源反灌。
3. J2 从 1 到 5 为 VTref、SWCLK、SWDIO、NRST、GND。VTref 用于感知目标板 3.3 V。确认供电正确后，使用 SWD 调试器与 [STM32CubeProgrammer](https://www.st.com/en/development-tools/stm32cubeprog.html) 识别目标。若板上已有其他固件，请先留存备份并确认允许覆盖。选择匹配的 HEX，或将 BIN 置于 0x08000000，写入后执行校验。仓库脚本只生成固件，不执行烧录。
4. 使用 115200、8N1 查看启动标识。每轮结束后等待约 2 秒。AHT20 的 `T_centiC` 和 `RH_centiPct` 除以 100 后分别为摄氏度和相对湿度百分数。遮挡和照亮光照器件，观察 `ALS_raw` 的趋势。饱和、开窗、透光率与实际照度标定需在实物上确认。
5. 用示波器或逻辑分析仪复核 PB6、PB7 上升时间与时钟，检查 0x38 和选装的 0x10 是否应答。将串口原始日志、供电实测、固件标识、板号、参考仪表和异常结果填到 [实测记录表](../docs/BENCH.md)。

## 实现依据

- [STM32G030 数据手册](https://www.st.com/resource/en/datasheet/stm32g030f6.pdf) 与 [ST 器件头文件](https://github.com/STMicroelectronics/cmsis-device-g0/blob/master/Include/stm32g030xx.h) 用于核对 TSSOP20 脚位、复用和寄存器。复位后使用内部 HSI16，按 32 KiB Flash、8 KiB SRAM 链接。PB6、PB7 使用 AF6 开漏，PA2、PA3 使用 AF1，PA13、PA14 保留给 SWD。可选 PA4 指示灯只在 D1 装配时启用。
- [ST RM0454](https://www.st.com/resource/en/reference_manual/dm00463896-stm32g0x0-advanced-armbased-32bit-mcus-stmicroelectronics.pdf) 用于复核 I²C、时钟和 USART。I²C 采用标准模式，时序参数按 16 MHz 外设时钟配置，实际频率取决于总线与器件，仍需测量。
- [奥松 AHT20 产品手册](https://www.aosong.com/userfiles/files/media/AHT20%E4%BA%A7%E5%93%81%E8%A7%84%E6%A0%BC%E4%B9%A6%28%E4%B8%AD%E6%96%87%E7%89%88%29%20A5.pdf) 用于核对测量命令、等待时间、校准位、20 位原始值与 CRC-8。
- [Vishay VEML7700 数据手册](https://www.vishay.com/docs/84286/veml7700.pdf) 用于核对 7 位地址、低字节在前的寄存器、1 倍增益与 100 ms 积分时间。
