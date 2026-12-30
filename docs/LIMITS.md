# 尺寸与反向改版实测

三次操作使用 Qwen2.5-1.5B-Instruct-GGUF，执行了原理图、PCB、版图回读、原生 DRC 和制造文件复核。最小尺寸案例先做光照与状态灯，随后增加温湿度传感器。最大尺寸案例一次装入三个可选模块。

| 工程与报告 | 尺寸 | 器件数 | 线长 | 线段 | 地过孔 |
| --- | --- | ---: | ---: | ---: | ---: |
| [光照加状态灯](../examples/limits/low/report.json) | 46 × 30 mm | 16 | 203.28 mm | 65 | 6 |
| [补装温湿度](../examples/limits/low-revision/report.json) | 46 × 30 mm | 18 | 213.65 mm | 76 | 7 |
| [首版装三个模块](../examples/limits/high/report.json) | 65 × 45 mm | 18 | 264.83 mm | 77 | 7 |

三份原理图的检查项、PCB 违规、未布通、底层信号线、锐角分支和小于 0.5 mm 的线段均为零。反向改版只新增 U3 和 C6，旧版 65 段走线的几何路径全部保留，增加一个接地过孔。按新增线段实际长度求和为 10.36475 mm，视图显示 10.36 mm。报告按表中两版线长相减为 10.37 mm，差异来自取整顺序。这里验证了三个具体设计，其他尺寸与器件组合仍要逐次运行检查。

三个可分发工程分别复制到独立目录，用专业版重新打开，核对几何信息、网络和 DRC。源文件均未改动。查看 [光照板](../cases/results/limits/reopen-low.json)、[反向改版](../cases/results/limits/reopen-low-revision.json) 和 [最大板](../cases/results/limits/reopen-high.json) 的重开记录。

## 状态灯的极性与图层

状态灯选用 C2286（KT-0603R），1 脚为阳极，经 R4 接 PA4，2 脚接地。专业版 4.1.123 读取某版符号时会返回空的引脚列表。遇到这种情况，程序从原理图器件重新取引脚，逐一核对料号、型号、极性、旋转角和两个连接点。缺一个引脚或坐标不符时，程序会在连线前停止。

该器件的新封装把两个引脚外形放在自定义层 `LeadShapeLayer`。在空白 PCB 上直接导入可能停在图层映射，界面里已经出现的器件重开后会消失。工具只在首版且封装标识匹配时，用专业版 API 预建同名图层，确认导入成功后隐藏该层。遇到已占用的不同图层时停止，不覆盖已有图层。原生导出的 `Gerber_CustomLayer1.GCL` 只画两块引脚外形。软件检查两处轮廓是否分别落在 D1 的焊盘内，制板铜层和钻孔独立检查。

## 复现

在仓库根目录先完成 [模型配置](MODELS.md) 并运行 `python -X utf8 -m wishboard doctor`。运行以下命令可自动生成并独立重开三份工程。目标目录须为新目录，过程会实际调用本机千问和专业版。

```powershell
python -X utf8 -m scripts.check_limits -o runs/limits-check
```

若要逐步操作，检查每步的方案、变更清单与状态，确认 ready 后再执行对应 build。

```powershell
python -X utf8 -m wishboard plan "5 V 供电，46×30 mm，测量环境光，配一个状态灯。" --provider local --model qwen -o runs/min-plan.json
python -X utf8 -m wishboard build runs/min-plan.json -o runs/min
python -X utf8 -m wishboard plan "保留已有接口，增加一颗 AHT20 采集温湿度。" --source runs/min --provider local --model qwen -o runs/min2-plan.json
python -X utf8 -m wishboard build runs/min2-plan.json -o runs/min2
python -X utf8 -m wishboard plan "65×45 mm，5 V 供电，测温湿度和光照，并加一个状态灯。" --provider local --model qwen -o runs/max-plan.json
python -X utf8 -m wishboard build runs/max-plan.json -o runs/max
```

| 46 × 30 mm 增配后 | 65 × 45 mm 三模块首版 |
| --- | --- |
| ![小板](../examples/limits/low-revision/exports/PCB.png) | ![大板](../examples/limits/high/exports/PCB.png) |

开发者也可以在装有 Node.js 的环境中运行 `node tests/led_pins.js` 和 `node tests/led_layer.js`。两组离线测试使用模拟输入，检查缺引脚、极性错误、图层占用和导入失败等分支，不生成 EDA 工程。

[核心四个案例](../cases/README.md) · [布局与布线规则](layout/README.md)
