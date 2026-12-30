# WishBoard · 许愿式 STM32 传感板设计与改版

#嘉立创EDA AI生态热身赛

> “原板接口和安装孔都不要动，增加光照强度采集。”

WishBoard 把中文需求变成嘉立创 EDA 专业版可编辑的 STM32 传感板工程。你先看方案，再决定是否生成。第二次提出修改时，Agent 在原板副本中接出支路，并从编辑器读回每一段线，检查原来的设计有没有被移动。

**[下载 Windows x64 便携版](https://raw.githubusercontent.com/MO123514/WishBoard/main/downloads/WishBoard-Windows-x64.zip)**　·　[观看 89 秒普通话演示](https://raw.githubusercontent.com/MO123514/WishBoard/main/docs/demo/WishBoard.mp4)　·　[目标验收表](docs/GOALS.md)　·　[复现四个案例](cases/README.md)

![WishBoard 桌面工作台，按网络查看真实 PCB 回读数据](docs/demo/workbench.png)

## 这条线为什么是 18 mil？

在工作台左侧点「自动线宽 · 18 mil」，展开 **VCC3V3**。同一块温湿度板，35 µm 铜厚、允许温升 10 °C、每网压降 5 mV 时，3.3 V 主干采用 16 mil。压降收紧到 0.45 mV 后，计算需要约 17.694 mil，程序取整为 18 mil。嘉立创 PCB 和顶层 Gerber 均核到了这条线，最差端点估算为 0.445689 mV。

点击「调整参数」可以修改器件电流、铜厚、温升、电流余量和压降。新建时自动选宽，改版时复算原线是否足够。超出布局空间、器件限值或锁线预算就停止生成。支持的参考设计使用内置器件资料，典型值与设计预留分列。温升使用 IPC-2221 外层经验式初筛，尚未进行实板温升、压降或 IPC-2152 热验证。

[下载四板线宽对比页，在 Chrome 离线打开](https://raw.githubusercontent.com/MO123514/WishBoard/main/docs/widths/compare.html) · [计算方法与数据来源](docs/widths/README.md) · [12 个网络的完整设计依据](examples/widths/combined/exports/TraceWidths.md)

## 一块板，两次需求

50 × 32 mm 的基础板用 AHT20 采集温湿度。增加光照后，只多了 VEML7700、去耦电容、25.51 mm 铜迹和一个接地过孔。原来的 14 个器件、两个接口、四个安装孔、五个过孔和 63 段走线都留在原处。编辑器在新增焊盘处拆分了一段线，程序按同层、同网、同宽的实际几何路径核对保留情况。

| 真实工程 | 器件 / 焊盘 | 走线总长 | 线段 / 过孔 | 原理图问题 / PCB 违规 / 飞线 |
| --- | ---: | ---: | ---: | ---: |
| [温湿度基础板](examples/base/) | 14 / 56 | 187.09 mm | 63 / 5 | 0 / 0 / 0 |
| [增加光照采集](examples/light/) | 16 / 62 | 212.60 mm | 72 / 6 | 0 / 0 / 0 |

两版信号和正电源都走顶层，底层保留地平面。与同尺寸早期试验相比，基础板线长减少 28.6%，双传感器版减少 39.5%。双传感器版的过孔从 12 个减少到 6 个，小于 0.5 mm 的线段从 19 个降到 0。线长按中心线统计，不含覆铜。

[布局、线宽与丝印规则](docs/layout/README.md) · [下载四版走线交互对比，保存为 HTML 后双击](https://raw.githubusercontent.com/MO123514/WishBoard/main/docs/layout/compare.html) · [尺寸与反向改版实测](docs/LIMITS.md)

![光照改版的实际 PCB，左侧为两个传感器，上方为 SWD 接口，下方为供电和串口](examples/light/exports/PCB.png)

## 运行桌面版

1. 将 [便携包](https://raw.githubusercontent.com/MO123514/WishBoard/main/downloads/WishBoard-Windows-x64.zip) 解压到可写目录，双击 `WishBoard.exe`。程序未做代码签名，可先核对 [SHA-256](downloads/SHA256SUMS.txt)。无需另装 Python。工作台默认使用本机 Chrome，数据保存在程序旁的 `WishBoardData`。
2. 先点左侧的「增设光照工程」，打开「走线 → 看新增」。选择 `I2C_SDA` 或 `I2C_SCL`，查看新支路和走线统计。查看与离线复核示例不需要模型或 EDA。
3. 要让模型参与规划，打开「工作台设置 → 管理本机模型」选择千问或 LiquidAI，也可以配置可信的模型 API。下载默认位置为 `D:\AI`。未安装模型时的「本地规则」只用于调试，界面会标明未调用模型。
4. 要实际生成工程，请安装嘉立创 EDA 专业版，登录并使用半离线模式，确保 CLI 与器件库可用。实测版本为 `4.1.123.e61f456f`。若自动检测失败，将环境变量 `WISHBOARD_EDA` 设为 `lceda-pro.exe` 的完整路径，重新启动工作台。
5. 选择「温湿度采集板」，确认供电和板框后生成方案，检查布局预览，再点「确认并生成工程」。后续修改请从版本历史选择源板。人工编辑时用「打开可编辑副本」，留存完整原目录供后续复核。

[桌面详细用法](desktop/README.md) · [模型下载、版本和隐私说明](docs/MODELS.md) · [视频简介与字幕](docs/demo/README.md)

## 四个案例怎么判定

两家厂商分别使用 **Qwen2.5-1.5B-Instruct-GGUF** 与 **LiquidAI LFM2.5-1.2B-Instruct-GGUF**，均为 Q4_K_M。两轮使用相同的 [中文输入](cases/requests.json)。前者直接处理中文，后者通过测量量词表和英文组合菜单选择模块。模型负责选型，程序独立检查约束。按下确认后，程序查询真实符号、封装和引脚，执行布局布线并复读工程。

| 输入 | 应看到的行为 | 实际记录 |
| --- | --- | --- |
| 5 V 温湿度板，50 × 32 mm，留串口和 SWD | 预览 14 个器件，确认生成 `.eprj3` 文件夹工程 | [千问](cases/results/qwen/base.json) · [LiquidAI](cases/results/liquid/base.json) |
| 在原板上加光照，保留接口和安装孔 | 增加 U4、C7，核对原走线与机械约束 | [千问](cases/results/qwen/light.json) · [LiquidAI](cases/results/liquid/light.json) |
| 同一条 I²C 总线再接一颗 AHT20 | 报告 0x38 地址冲突，原工程不变 | [千问](cases/results/qwen/conflict.json) · [LiquidAI](cases/results/liquid/conflict.json) |
| 教室温湿度板，未说输入电压 | 要求确认是否使用稳压 5 V，暂不写入 | [千问](cases/results/qwen/supply.json) · [LiquidAI](cases/results/liquid/supply.json) |

千问在最后一例中额外选择了光照，工作流识别到偏差并暂停。真实输入、模型原始输出、运行参数与重开报告都保存在 [案例目录](cases/README.md)。这些结果只说明列出的案例可复核。

## 从源码复核

在仓库根目录运行，使用 Python 3.11 或更新版本。下面四条命令只需标准库，不启动 EDA，也不下载模型。

```powershell
python -X utf8 -m wishboard verify examples/base
python -X utf8 -m wishboard verify examples/light
python -X utf8 -m unittest discover -s tests -v
python -X utf8 -m unittest desktop.test_studio -v
```

两次 `verify` 应返回 `ok` 为 true，测试应全部通过。离线检查会校验工程文件清单、原理图和 PCB 连接、走线、已保存的原生检查结果与制造文件。要重新调用编辑器和本机模型，请先配置好上述 Windows 环境，再在新目录执行以下命令。

```powershell
python -X utf8 -m wishboard doctor
python -X utf8 -m scripts.setup_models qwen --check
python -X utf8 -m scripts.replay --model qwen --build -o runs/my-qwen
python -X utf8 -m scripts.reopen runs/my-qwen/light -o runs/my-qwen/records/reopen-light.json
```

预期四个案例符合判据，生成两个工程，重开时 `source_unchanged` 与 `bidirectional_geometry_match` 为 true。也可用 `python -X utf8 -m desktop.launch` 启动工作台。查看 [全部复现命令](cases/README.md) 和 [Python 接口](docs/INTERFACE.md)。

## 交付与边界

- 支持 STM32G030F6P6TR、5 V 输入、3.3 V 逻辑、双层板，板宽 46–65 mm，板高 30–45 mm。AHT20、VEML7700 至少选一种，首版可加 PA4 状态灯。改版只接收完整、未改动的 WishBoard 输出，当前支持增加另一种传感器。
- [工程目录](examples/light/) 包含可编辑原理图与 PCB、[图纸](examples/light/exports/Schematic.png)、[BOM](examples/light/exports/BOM.tsv)、[贴片坐标](examples/light/exports/PickPlace.tsv)、[Gerber](examples/light/exports/Gerber.zip)、IPC 测试文件和 [复核报告](examples/light/report.json)。请保留整个目录。提交的两家模型工程均在专业版中用副本独立重开过。
- **接线注意**　与早期试验板相比，J1、J2 位置变更，J2 第 2 脚为 SWCLK、第 3 脚为 SWDIO。J1 接稳压 5 V，串口使用 3.3 V 逻辑。电气和装配请在打样前复核。
- [测试固件](firmware/README.md) 完成交叉编译和 14 个合成外设模拟场景。**尚未打样或实板上电**，真实温湿度、照度、供电与装配结果须按 [台架记录表](docs/BENCH.md) 另测。

[开发计划](docs/PLAN.md) · [项目目标与验收表](docs/GOALS.md) · [连续开发记录](https://github.com/MO123514/WishBoard/commits/main/) · [参赛资料](docs/ENTRY.md)
