# WishBoard 桌面接入约定

核心入口为 `wishboard.api`。桌面端可直接导入下列 Python 函数，用工作线程执行耗时操作。核心仅依赖 Python 3.11+ 标准库，需包含 `wishboard/eda/*.js`。所有路径接受 str 或 Path。所有返回值都可以 JSON 序列化。

## 自动线宽

```python
from wishboard.api import plan, recalculate, trace_report

p = plan("5V 温湿度", provider="rules", routing={
    "copper_um": 35, "ambient_c": 25, "rise_c": 10, "drop_mv": 5,
    "margin_pct": 25, "currents_ma": {"U1": 10},
    "net_drop_mv": {"VCC3V3": 0.45}
})
assert p["status"] == "ready" and p["trace"]["widths_mil"]["output"] == 18
q = recalculate(p, {"net_drop_mv": {"VCC3V3": 0.1}})
assert q["status"] == "blocked"
verified = trace_report("examples/widths/combined")
assert len(verified["nets"]) == 12
```

新建时不填 `routing` 使用默认值。改版继承源板设置。需求中的明确数值覆盖继承值，函数参数优先于文本。传入全部七个字段表示整组替换，空的映射可清除旧覆盖项。传入部分字段时，仅合并指定键。器件电流在余量前填写，U2 只填稳压器自耗，J2 只计参考端负载。命令行用 `--routing` 读取同名字段的 JSON 对象，显式选项优先。

`recalculate` 复用原模型决策，重新核对源板且不调用模型。达到可计算阶段后，`trace.nets` 列出各网的区段和端点路径，`trace.issues` 列出阻断原因。缺少供电等前置条件时没有 `trace`。生成前将当前方案与重新计算的线宽逐项比较。修改文件后自行重算指纹也不能跳过复算。

新版生成的清单标记为 `wishboard/2`，新增 `exports/TraceWidths.md`、`exports/TraceWidths.json` 与 `checks.trace`。文件键为 `widths_md` 和 `widths`。离线复核时重新计算两份报告，并将 Gerber 顶层的走线光圈和坐标与 PCB 对照。旧清单 `wishboard/1` 可以导入并按默认值回算，原始目录保持不变。[计算规则与证据](widths/README.md)

## 建板与复核

```python
from wishboard.api import doctor, plan, build, verify

state = doctor()
preview = plan("50×32 mm，5V 供电，STM32G030 温湿度采集板，留串口和 SWD", provider="rules")
if preview["status"] == "ready":
    result = build(preview, "runs/001", progress=print)
    check = verify(result["output"])
    upgrade = plan("保留原有器件、接口和走线，加光照传感器", source=result["output"])
    conflict = plan("再加一颗 AHT20，共用同一条总线", source=result["output"])
```

- `doctor()` 返回 `{"ok": bool, "eda": "可执行文件路径或空串", "version": "版本或空串", "message": "说明", "model_configured": bool}`。只读。实际开始前还会检查专业版是否在半离线模式。
- `plan(wish, source=None, *, provider="auto", decision=None, model=None)` 只预览。source 为已生成的输出目录或其中的 .eprj3 文件，初版传 None。provider 可为 auto、rules、local、api、host。auto 在配置了 WISHBOARD_MODEL 和 WISHBOARD_BASE_URL 时走兼容 API，其次选已安装的本地模型，否则用明确标识的受限规则。local 模式指定 model 为 qwen 或 liquid。host 仅供模型宿主提供结构化 decision。可选环境变量 WISHBOARD_API_KEY。明确选用的模型不可用时会报错。
- 预览含 `status`（ready / clarify / blocked）、`summary`（中文）、`issues`（字符串列表）、`suggestions`（字符串列表）、`spec`（字典，含 size_mm 数组、modules 数组、input_v 数值）、`changes`（字符串列表）、`model`（字典，含 provider 和 name）、`source`（绝对路径或 null）。保留完整预览传给 build，勿自行拼接。
- `build(preview, output, *, progress=None)` 只接受 ready 预览，output 须为新的目录或空目录。progress 为接受一条中文字符串的回调。耗时约数分钟，同一时刻只运行一次。返回 `{"ok": true, "output": "绝对目录", "project": "绝对 .eprj3 路径", "files": {"schematic": "绝对 PNG 路径", "pcb": "绝对 PNG 路径", "bom": "绝对 TSV 路径", "gerber": "绝对 ZIP 路径", "pickplace": "绝对 TSV 路径", "report": "绝对 JSON 路径"}, "checks": {...}}`。
- `verify(source)` 本地只读复核，返回同 build，并补充 `message`。提供的工程须是本工具输出，纯第三方文件不支持改版。格式统一为 `目录/manifest.json`、`目录/project/<工程名>/*.eprj3`、`目录/exports/{Schematic.png,PCB.png,Gerber.zip,BOM.tsv,PickPlace.tsv,Test.ipc}`、`目录/report.json`。BOM 与贴片坐标为 UTF-16 制表符分隔。
- 异常时抛出 ValueError、RuntimeError 或 OSError 子类，界面显示 str(error)。用户选择导出文件应使用新的目标目录。不要在桌面端直接编辑原工程或设置全局环境变量。

可演示的四个输入是温湿度板、原板增设光照、同一总线添加第二颗 AHT20、供电不明时澄清。程序也支持单独光照和首版选配 PA4 状态灯。已验证的公开样例见 [基础板](../examples/base/) 和 [光照改版](../examples/light/)，含状态灯的组合见 [尺寸实测](LIMITS.md)。

每个 manifest.json 顶层都有 spec。每份输出都包含 `exports/Board.json`，使用 `wishboard/eda/readboard.js` 真实回读的字段，并在顶层补充 width、height（单位 mil）和 spec。坐标原点在板框左下方，X 向右，Y 向上。焊盘是世界坐标，shape 中的宽高需结合 angle。桌面端可按 net 高亮 lines、vias 和 components[].pads。files.board 指向此 JSON。

接口已实现，可用 `python -m wishboard doctor` 自检。checks 内含 schematic、pcb、rules、routing、manufacture、format，改版另有 revision。doctor 的 local_models 以字符串数组列出找到的本地模型。只有 build 会启动独立的 EDA 写入会话。已处理空白会话省略 project、文档末行没有分隔符以及 4.1.123 导出图页标题缺省 strikeout 的情况。核对工程摘要时包含所有文件，请将报告增补、视频及日志放在输出目录外。
