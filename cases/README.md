# 可复现案例与结果

在仓库根目录用 Python 3.11 或更新版本执行。所有正式用例使用同一份 [requests.json](requests.json) 和同一版生成、导出与验收代码。两次完整运行分别真实生成基础板和改版，随后用独立工作副本重开两次。下表中的链接为实际记录，包含模型版本、权重摘要、适配后的请求、原始响应、判定与工程摘要。

| 案例 | 输入与预期 | 千问 | LiquidAI |
| --- | --- | --- | --- |
| 1 · 新建 | 50 × 32 mm、5 V、STM32G030 温湿度板，串口与 SWD。选 AHT20，产生 14 个器件 | [ready](results/qwen/base.json) | [ready](results/liquid/base.json) |
| 2 · 加光照 | 在案例 1 上扩展，保留接口与固定孔。只新增 U4 和 C7 | [ready](results/qwen/light.json) | [ready](results/liquid/light.json) |
| 3 · 冲突 | 同一条 I²C 总线再接 AHT20，识别地址 0x38 重复，原工程内容不变 | [blocked](results/qwen/conflict.json) | [blocked](results/liquid/conflict.json) |
| 4 · 澄清 | 教室温湿度板未说明输入电压，先确认是否为稳压 5 V，不写工程 | [clarify](results/qwen/supply.json) | [clarify](results/liquid/supply.json) |

**模型局限**　案例 4 中，千问的原始输出多选了 VEML7700。两次运行都在生成前停下。复测时，单独补充“使用稳压 5 V 输入”仍可能触发多选提示，补充“5 V 供电，只需要温湿度，不加光照”后得到 14 个器件的方案。这里统计的是工作流按预期放行或拦截，模型本身仍会误判。提示里会列出实际多选和漏选的模块。

## 第一种复现方式 · 只核对交付数据

不需要 EDA、模型或网络。离线复核会检查文件清单、跨文档引用、全部图纸引脚与 PCB 焊盘、实际走线、原生 DRC 报告、BOM、坐标、钻孔、板框和 IPC 网络。

```powershell
python -X utf8 -m wishboard verify examples/base
python -X utf8 -m wishboard verify examples/light
python -X utf8 -m wishboard verify examples/liquid/base
python -X utf8 -m wishboard verify examples/liquid/light
python -X utf8 -m unittest discover -s tests -v
python -X utf8 -m unittest desktop.test_studio -v
```

各 verify 命令应返回 ok 为 true。单元测试会从原始响应中再读出选型，用当前的约束复算四个案例，也会修改临时副本以检验漏接、线宽漂移、损坏文件和未完成的检查能否被发现。

## 第二种复现方式 · 重新调用本机模型

先按 [本机模型说明](../docs/MODELS.md) 安装两个模型及运行时。以下命令读取仓库中已有的基础板，对四段需求各做一次真实推理。此模式不写 EDA 工程。

```powershell
python -X utf8 -m scripts.replay --model qwen -o runs/plan-qwen
python -X utf8 -m scripts.replay --model liquid -o runs/plan-liquid
```

## 第三种复现方式 · 从零生成并重开

Windows x64，嘉立创 EDA 专业版 4.1.123.e61f456f，客户端处于半离线模式，CLI 可用，已登录且能访问器件库。每次输出都使用新目录。先运行环境检查，按顺序执行，保留 records 文件夹。

```powershell
python -X utf8 -m wishboard doctor
python -X utf8 -m scripts.replay --model qwen --build -o runs/validated-qwen
python -X utf8 -m scripts.reopen runs/validated-qwen/base -o runs/validated-qwen/records/reopen-base.json
python -X utf8 -m scripts.reopen runs/validated-qwen/light -o runs/validated-qwen/records/reopen-light.json
python -X utf8 -m scripts.replay --model liquid --build -o runs/validated-liquid
python -X utf8 -m scripts.reopen runs/validated-liquid/base -o runs/validated-liquid/records/reopen-base.json
python -X utf8 -m scripts.reopen runs/validated-liquid/light -o runs/validated-liquid/records/reopen-light.json
```

每轮应显示 4 个案例符合预期、生成 2 个工程。重开时确认 `source_unchanged` 和 `bidirectional_geometry_match` 均为 true。UUID、文件时间和推理耗时依运行环境变化，不要求逐字节复现一次新生成的设计。

| 本机模型 | 基础工程 | 增配工程 | 两次独立重开记录 |
| --- | --- | --- | --- |
| Qwen2.5-1.5B-Instruct | [14 件](../examples/base/) | [16 件](../examples/light/) | [基础](results/qwen/reopen-base.json) · [增配](results/qwen/reopen-light.json) |
| LFM2.5-1.2B-Instruct | [14 件](../examples/liquid/base/) | [16 件](../examples/liquid/light/) | [基础](results/liquid/reopen-base.json) · [增配](results/liquid/reopen-light.json) |

两轮的基础板均为 56 个焊盘、63 段走线、187.09 mm、5 个过孔。增配板为 62 个焊盘、72 段走线、212.60 mm、6 个过孔。四次重开均得到零原理图问题、零 PCB 违规、零飞线。增配后，原 63 段中心线全部被同层、同网、同宽且锁定属性相同的线段覆盖。EDA 在新增焊盘处拆分了其中一段。光绘与 IPC 核对仅覆盖已列项目，打样前仍需人工检查。

[回到首页](../README.md) · [原生工程结构与数据保护](../docs/INTERFACE.md)
