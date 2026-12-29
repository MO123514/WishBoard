# WishBoard 桌面工作台

#嘉立创EDA AI生态热身赛

从一块 STM32 传感板开始。先在本地检查器件位置和预计走线，再让嘉立创 EDA 生成工程。初版完成后，可在保留接口、安装孔和既有走线的条件下增加光照采集。

## 第一次使用

1. 把 Windows 发行版的 `WishBoard.exe` 放在可写目录，例如 `D:\Projects\WishBoard`，双击启动。软件使用本机 Chrome 的独立应用窗口，未找到 Chrome 时尝试 Edge 或默认浏览器。窗口连接本机临时端口。
2. 在右上角查看嘉立创 EDA 专业版检测结果。实际生成使用半离线模式。已安装但检测不到时，在启动前将 `WISHBOARD_EDA` 指向专业版可执行文件。
3. 选择「温湿度采集板」，确认输入含 5 V 供电和板框尺寸，按 Enter 查看方案。Shift + Enter 可以换行。若检测到支持的本机模型会优先选中它，否则默认「本地规则」。规则模式没有调用大模型。
4. 在「工作台设置」中可切换到「模型 API」。填写兼容服务的基础地址、模型标识和可选密钥，也可沿用启动环境的配置。模型服务会收到本次需求及相关规格。仅使用可信服务，远程地址必须使用 HTTPS。临时配置随本地服务退出而清除。
5. 确认器件位置、位号和供电范围后，选择「确认并生成工程」。进度来自核心实际回调。暂停在下一个步骤边界生效。等待完成时请保持窗口开启。
6. 在「走线」中选择单个网络或点击走线，检查换层和端点。滚轮缩放，拖动平移，选择适应窗口按钮恢复视图。布局和立体视图用于理解位置，尺寸与装配请核对原始 EDA 工程。
7. 点击「打开可编辑副本」继续人工设计。软件把副本放在数据目录的 `editable` 下，原版保留用于复核。手工编辑不会回写到历史版本。

## 改版与检查

在已生成的版本中输入「保留原有器件、接口和走线，加光照传感器」。新器件在布局预览中以金色框标示。核对变更清单后再生成。上一版保留在「设计助手」右上角的版本历史中。

若在同一条总线上再加一颗 AHT20，检查地址冲突提示。遇到不完整的描述，补充缺少的约束后重新规划。任意阶段失败都不会覆盖已有成功版本。生成失败时保留输出目录，使用「复制方案后重试」建立新版本。

「统计」显示不同网络的直线铜迹长度、过孔数和短线段数。几何检查只统计线段中心线，铺铜与焊盘内部连接不计入长度。锐角分支按同层同网络的线段相交端点计算，阈值为 90°。编辑器有时会在焊盘和分支处拆段，因此规划和回读的段数可能不同。

实际工程可导出独立的「WishBoard-走线检查.html」。双击即可离线查看，不需要打开桌面程序。报告排除了账户、源路径和图元 ID，仍然包含设计信息，请自行决定分享范围。

## 数据目录

- EXE 版默认在程序旁创建 `WishBoardData`。源代码启动时默认使用仓库下的 `runs/desktop`。可用 `--data` 指定其他可写目录。
- 导入工程时选择包含 `manifest.json` 的 WishBoard 输出目录。程序复核后将其复制到数据目录。导入单个 JSON 只会回填需求。
- 关闭全部窗口后，本机服务会在空闲一段时间后退出。正在写入的任务会继续到结束。复制或备份时请保留整个数据目录。
- 程序不会自动提交工程、发布仓库或下单。PCB 检查通过不代表已完成实板测试。

## 从源码启动

在仓库根目录使用 Python 3.11 或更新版本运行以下命令。

```powershell
python -X utf8 -m desktop.launch
```

桌面程序使用 Python 标准库和仓库中的 `wishboard`。在可用的 Windows 构建环境中，安装有 PyInstaller、Pillow 时可运行打包命令。脚本会先执行单元测试和规划自检，随后对成品再次自检。输出位置为 `dist/desktop/WishBoard.exe`。

```powershell
python -X utf8 -m desktop.package
```

## 独立验证

```powershell
python -X utf8 -m unittest desktop.test_studio -v
python -X utf8 -m desktop.launch --check
python -X utf8 -m desktop.smoke
```

浏览器测试额外使用 Chrome 和 Python 的 websockets 包，在独立临时浏览器配置下执行。使用 `--fixture` 测试界面合约时不会调用 EDA，结果不计入真实工程验收。使用 `--build` 会创建独立的本机 EDA 工程并执行实际生成。测试截图写入 `runs/desktop-tests`。

可对已有的 Board.json 进行命令行检查。报告文件必须使用新文件名。

```powershell
python -X utf8 -m desktop.review examples/base/exports/Board.json
python -X utf8 -m desktop.report examples/base/exports/Board.json examples/light/exports/Board.json --title 温湿度 --title 增加光照 --output runs/板卡对比.html
```

[桌面调用约定](../docs/INTERFACE.md) · [项目目标与验收表](../docs/GOALS.md)
