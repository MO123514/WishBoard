# 选择模型和复现决策

模型从需求中选择本次新增的模块组合。程序基于源工程判定新建或扩展，提取显式电压和尺寸，独立限制电源、I²C 固定地址和结构变更。成功的模型输出也要经过器件库核对、工程回读和 DRC。模型没有运行任意脚本的入口。

| 本机选项 | 原始模型、权重与版本 | 输入适配 |
| --- | --- | --- |
| `qwen` | [Qwen2.5-1.5B-Instruct-GGUF](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF) · Q4_K_M · `91cad51170dc346986eccefdc2dd33a9da36ead9` | 直接输入中文需求，通过 JSON 枚举选择传感与指示功能 |
| `liquid` | [LiquidAI LFM2.5-1.2B-Instruct-GGUF](https://huggingface.co/LiquidAI/LFM2.5-1.2B-Instruct-GGUF) · Q4_K_M · `8ed288026e23958ad9dfa92d53ed773a8eee7125` | 将当前需求中的测量量翻译为英文短语，模型在八种硬件组合中选一项，记录原始字母与选项 |

两者使用 [llama.cpp b13368](https://github.com/ggml-org/llama.cpp/releases/tag/b13368) 的 CPU 版，温度 0，种子 42。本机服务只监听 127.0.0.1 的临时端口，单次解析结束后退出。权重、运行时和模型授权协议分别由原作者提供。仓库不打包模型文件。

## Windows x64 本地运行

Windows 桌面版可直接在「工作台设置 → 管理本机模型」中下载、停止与离线校验，无需另装 Python。模型 API 模式下先把选项切回本地规则。参见 [桌面操作](../desktop/README.md)。

使用源码时，在仓库根目录打开 PowerShell，使用 Python 3.11 或更新版本。安装前确认可用空间与上游许可。两个模型合计约 1.85 GB，解压运行时还会占用额外空间。

```powershell
python -X utf8 -m scripts.setup_models both
python -X utf8 -m scripts.setup_models both --check
python -X utf8 -m wishboard doctor
python -X utf8 -m wishboard plan "做一块 50×32 mm 的 STM32G030 温湿度采集板，5V 供电，保留串口和 SWD。" --provider local --model qwen
```

只下载一种时将 both 改为 qwen 或 liquid。安装脚本仅下载锁定版本，校验 SHA-256 后再解压。已有不匹配的文件会触发报错。检查命令完全离线。下载失败时可重新运行，若服务器支持断点续传则继续下载。

默认模型根目录为 `D:\AI`。其他盘符或已有模型目录可在当前终端设置 `$env:WISHBOARD_AI_HOME`。运行时位置为 `tools/llama.cpp/b13368/bin/llama-server.exe`，模型位置为 `models/<厂商>/<仓库名>/<文件名>`。单独指定 `WISHBOARD_LLAMA_SERVER` 或 `WISHBOARD_GGUF` 时自行准备文件，安装脚本不会覆盖。模型名称及摘要可查阅 [models.py](../wishboard/models.py)。

## 兼容模型服务与 Agent 宿主

- `--provider api` 读取 `WISHBOARD_BASE_URL`、`WISHBOARD_MODEL`、可选的 `WISHBOARD_API_KEY` 与 `WISHBOARD_VENDOR`。前者为包含版本路径的服务根地址，后端调用其 `/chat/completions`。服务需支持 JSON 对象输出。实际验收记录只涵盖表中两个本机模型。
- 云端会收到原始需求和已有的规格字段。请使用可信的 HTTPS 服务。本机 HTTP 只允许回环地址。密钥在终端环境或桌面临时设置中配置。避免把密钥、客户名或保密设计写进需求或上传日志。服务不通或输出格式错误时停止。
- `--provider host --host <文件>` 接收由宿主真实生成的 JSON。顶层 model 需包含 provider、name、version，decision 只含 action 与 add。action 为 create、extend、clarify 或 unsupported，add 只列本轮新增的 AHT20、VEML7700、LED。宿主身份为外部声明，不能代替独立复现证据。
- `--provider auto` 先选已配置的服务，再选指定的本机模型（默认 qwen），最后使用受限规则。`--provider rules` 用于无模型环境的工程调试，记录中清楚标注，不计入厂商兼容测试。

## 已知边界

小模型在强否定、含糊隐喻、多目标句子上会误选。系统保留原始结果并与独立词表比对。选择多于或少于已确认内容时，请重新表述本轮新增项。已有温湿度板加光照时，直接输入“原板接口和安装孔都不要动，增加光照强度采集。”即可。组合菜单和规格范围见 [本地适配](../wishboard/local_intent.py) 与 [规划器](../wishboard/planner.py)。

公开记录中提供原始需求、实际传给模型的消息、输出、调用参数、模型版本和校验值。它们证明指定用例的可复现性，不能用来估算不限领域的成功率。

[复跑案例](../cases/README.md) · [回到首页](../README.md)
