# 线宽如何算出来

[离线对比四块 PCB](https://raw.githubusercontent.com/MO123514/WishBoard/main/docs/widths/compare.html) · [18 mil 实例的逐网计算](../../examples/widths/strict/exports/TraceWidths.md) · [全模块板的计算数据](../../examples/widths/combined/exports/TraceWidths.json)

## 一分钟复现

在桌面版点「自动线宽 · 18 mil」，展开 VCC3V3，主干一行能看到热约束约 0.0531 mil，压降约束约 17.694 mil，布线范围 16–22 mil。这里起决定作用的是压降。程序向上取整，嘉立创 EDA 回读确认主干采用 18 mil，即 0.4572 mm。点「高亮走线」可在板上定位。热约束的小数只是经验式的输出，不能当作可制造线宽。

点击「调整参数」，将每网允许压降从 0.45 mV 改回 5 mV，预览会显示主干恢复 16 mil。把限值收紧到 0.1 mV，当前布线通道无法满足要求，程序会指出受限端点。对已完成的工程调整预算时，工作台用原器件清单另建一份方案。原工程不会被覆盖。

![真实 PCB 回读与分段压降依据](readback.png)

## 三份实际工程与对照

下表均为 50 × 32 mm 双层板，按环境 25 °C、温升 10 °C、设计电流余量 25% 计算。限值是本次测试输入，特意选得很紧以展示选宽变化。压降列是对已回读铜线的计算值，尚无实板电压测量。

| 设计 | 铜厚 | U2 输出预算 | 3.3 V 主干 / MCU 引出 | 3.3 V 最差路径 / 限值 | 复核 |
| --- | ---: | ---: | ---: | ---: | --- |
| [原版温湿度板](../../examples/base/) | 35 µm | 19.859 mA | 16 / 12 mil | 0.476829 / 5 mV | 历史工程按默认参数回算 |
| [温湿度板收紧压降](../../examples/widths/strict/) | 35 µm | 19.859 mA | 18 / 12 mil | 0.445689 / 0.45 mV | [重开记录](../../cases/widths/strict-reopen.json) |
| [保留 18 mil 主干增设光照](../../examples/widths/revision/) | 35 µm | 19.984 mA | 18 / 12 mil | 0.453422 / 0.5 mV | [重开记录](../../cases/widths/revision-reopen.json) |
| [温湿度、光照、状态灯](../../examples/widths/combined/) | 17.5 µm | 30.484 mA | 22 / 13 mil | 1.098290 / 1.1 mV | [重开记录](../../cases/widths/combined-reopen.json) |

后三份由本机千问规划，嘉立创 EDA 专业版 4.1.123 生成。在临时副本中再次打开，三份工程均无 PCB DRC 违规和飞线。程序还检查顶层 Gerber 的走线端点和光圈直径。光照改版保留原有 63 段走线。若沿用 0.45 mV 预算，通往 U3.2 的路径约为 0.450091 mV，通往 J2.1 的路径约为 0.453422 mV，程序拒绝写入。本例明确调整为 0.5 mV 后才重新生成。程序不会自行放宽用户限值。

## 每次只改一个参数

在「自动线宽 · 18 mil」样板点「调整参数」。以下每一行均从原样板重新开始，只修改表中列出的那一项。表中为生成前的试算值，便于复核哪个条件改变了设计。0.45 mV 是演示选宽用的严格限值，请根据实际用电器件的电压容差分配预算。

| 修改项 | 3.3 V 主干 | MCU 引出 | 到最差端点 J2.1 的估算压降 |
| --- | ---: | ---: | ---: |
| 保持原输入 | 18 mil | 12 mil | 0.445689 mV |
| U1 余量前电流由 10 增至 12 mA | 21 mil | 12 mil | 0.447261 mV |
| 最小成品铜厚由 35 降至 30 µm | 22 mil | 13 mil | 0.444622 mV |
| 允许温升由 10 升至 20 °C | 19 mil | 12 mil | 0.448515 mV |
| 环境温度由 25 升至 40 °C | 20 mil | 12 mil | 0.444032 mV |
| 每网压降限值由 0.45 放宽到 5 mV | 16 mil | 12 mil | 0.476829 mV |

允许温升更高，为什么这里反而要加宽？热约束会放宽，同时程序会按更高的铜温估算电阻。样板的主导条件是压降，在更高的电阻率下，主干需要多 1 mil。这项试算没有预测走线一定会升温 20 °C。

## 从器件到支路

支持范围限定为 WishBoard 的 STM32G030 传感板。器件资料按已核对的立创料号与位号匹配。当前使用内置的手册摘录和设计预算，支持手动录入实测值。更换成其他芯片需要补充该型号的资料和电流路径。

| 负载 | 余量前取值 | 依据 |
| --- | ---: | --- |
| U1 STM32G030F6P6TR | 10 mA | [ST 表 25，第 44 页](https://www.st.com/resource/en/datasheet/stm32g030f6.pdf#page=44) 在 64 MHz、Flash、85 °C 且外设关闭的条件下给出 8.3 mA 上限。这里预留 10 mA 给内核和外设，外部驱动另计。 |
| U2 XC6206P332MR-G | 0.003 mA | [Torex 第 4–5 页](https://product.torexsemi.com/system/files/series/xc6206.pdf#page=4) 的自身供电电流上限。输入按线性稳压器的输出总电流加自耗计算。 |
| U3 AHT20 | 2 mA | [奥松表 3](https://www.aosong.com/userfiles/files/media/Data%20Sheet%20AHT20.pdf#page=3) 给出测量典型值 980 µA，未给该行最大值，按 2 mA 预留。 |
| U4 VEML7700 | 0.1 mA | [Vishay 第 2 页](https://www.vishay.com/docs/84286/veml7700.pdf#page=2) 在 3.3 V、节能关闭、100 ms 刷新时给出典型值 45 µA，按 100 µA 预留。 |
| J2.1 | 0.1 mA | 只作调试电压参考，实际负载由调试器决定。 |
| R1、R2、R3 | 按阻值求解 | 分别按 SCL、SDA、NRST 同时拉低，取 3.3 V × 1.02 和标称电阻 × 0.99 构造估算。 |
| R4、D1 | 共 3.4 mA | 1 kΩ 限流，LED 正向压降按零取上界。两条网络串联，供电只计一次。 |
| 串口与 SWD | 每线 1 mA | 电流为直流预留。TX、SWDIO 按本板驱动计入 U2，RX、SWCLK 按外部驱动计入局部回流。 |

上拉与 LED 计入 3.3 V 负载，稳压器自耗只在 5 V 侧计入。附加电流余量只乘一次。分叉点按中心线位置分段，扣除已经分流的支路电流。光照芯片的 VDD 焊盘落在已有主线上，即使没有新画电源线，也会改变上游预算。

长直线穿过焊盘或分叉点时，只在计算模型中分段，保留原有铜线形状。供电沿各端点路径累加。信号网使用全部直线铜长作为保守上界。去耦电容稳态负载取零，C4 旁路单独按整条电源的预算检查。地线只估算顶层接地支路，对局部回流取上界。VSS 附近计入外部驱动的两路电流，因此其预算可以高于 J1 输入。

## 从电流到线宽

1. 成品铜厚优先使用板厂给出的最小保证值。输入 oz 时按每盎司约 35 µm 换算，仅作名义估计。例中 17.5 µm 是测试条件，订板前需向板厂确认可实现的成品铜厚。
2. 外层热约束按 [KiCad 计算器所列 IPC-2221 经验式](https://docs.kicad.org/master/en/pcb_calculator/pcb_calculator.pdf#page=7) 初筛。计算截面 `A = (I / (0.048 × ΔT^0.44))^(1/0.725)`。电流 I 的单位是安培，允许温升 ΔT 的单位是 °C，截面积 A 的单位是 mil²。热约束宽度为 `A / (铜厚 µm / 25.4)`。
3. 按 [TI DN-71](https://www.ti.com/lit/an/slua236/slua236.pdf#page=1) 在允许温升上限处估算铜的电阻率。取 `ρ = 1.7241 × 10⁻⁸ × [1 + 0.0039 × (环境温度 + 允许温升 − 20)] Ω·m`。以米为单位计算 `R = ρL / (wt)`。每个端点取沿线各段 `I × R` 之和。各网分别设限，完整供电回路还需核算电源线与返回路径的总压降。
4. 区段从热约束和布线下限的较大者起步。每次在尚有空间的区段中，选择增加 1 mil 对该路径压降改善最大的一段。满足全部端点后复查能否减去多余宽度。这个方法追求可复核的整数解，不保证全局铜面积最小。
5. 报告里的「压降要求」对应其他区段保持最终宽度时该段所需的最小宽度。每条路径都有长度、电流、电阻和分段压降。改版时旧宽度固定，只能在新增支路中选宽。任一温升、压降、器件限值或几何检查失败都会停止生成。
6. 线宽等于布局允许上限也要经过原生 DRC。检查器双向覆盖每段同层、同网、同宽的中心线，再按宽度比对实际铜长，最后对照 Gerber 顶层走线。离线复核会重新计算并核对 Markdown 和 JSON 两份报告。

## 命令行

在仓库根目录运行。以下前两条只读，不需要编辑器。

```powershell
python -X utf8 -m wishboard widths examples/widths/combined
python -X utf8 -m wishboard verify examples/widths/revision
python -X utf8 -m wishboard plan "5V 温湿度板" --provider rules --copper-um 35 --rise-c 10 --drop-mv 0.45 -o runs/example-width.json
python -X utf8 -m wishboard plan "5V 温湿度、光照、状态灯" --provider rules --copper-um 17.5 --current-ma U1=15 --net-drop-mv VCC3V3=1.1 -o runs/example-thin.json
```

「本地规则」适合复算选宽。实际模型路径可将 `--provider rules` 换成 `--provider local --model qwen`。也可直接输入「5V 温湿度板，铜厚 35 µm，环境温度 25 °C，允许温升 10 °C，压降 0.45 mV，U1 电流 10 mA」。在预览 JSON 中查看 `trace.nets` 后，选择空目录生成。

```powershell
python -X utf8 -m wishboard build runs/example-width.json -o runs/example-width
python -X utf8 -m scripts.reopen runs/example-width
```

详细配置见 [Python 接口](../INTERFACE.md)。计算实现在 [电流资料与公式](../../wishboard/electrical.py)、[端点求解](../../wishboard/widths.py)、[布线](../../wishboard/trunks.py) 和 [光绘核对](../../wishboard/audit.py)。

## 验证范围

- [IPC-2152](https://www.ipc.org/TOC/IPC-2152.pdf) 涉及实际板材、散热环境和允许温升。这里没有完成该标准的热验证。经验式对极小电流和极低温升的外推仅供筛查。
- 200 mA 是 XC6206 对应档位、特定输出电压条件下的电流筛查值。STM32 引脚按 [ST 表 19](https://www.st.com/resource/en/datasheet/stm32g030f6.pdf#page=40) 拦截达到绝对最大值的预算。两者均不能替代工作温度、压差和封装热耗散校核。
- 目前没有对过孔、铜皮、接插件、焊盘、启动浪涌、信号完整性或实际铜厚做物理仿真。请按 [台架清单](../BENCH.md) 记录样板测量结果。
