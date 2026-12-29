# FastScope — Simulink 高速波形查看器

**R2016a 离线专版：请使用上一级目录的 `INSTALL_FastScope.bat`，无需单独安装 Python 或编译器。以下为原始源码版开发说明，仅供维护参考，不是本专版的安装步骤；其它 MATLAB 版本暂不支持。**

独立的多通道波形查看器和 Simulink 库模块，面向纯 Simulink 电源电路仿真。用于接收 Voltage Measurement、Current Measurement、控制逻辑输出等普通信号；不要求使用 ModelSim 或 PLECS，不访问用户现有模型。

**交付形式：源码 + 一次性安装脚本，而不是已编译的 Windows 安装包。** 需要正常授权的 MATLAB/Simulink、兼容的 C/C++ MEX 编译器，以及独立 Python 环境（或按脚本生成 Viewer EXE）。不额外依赖 PLECS License。兼容优先级：R2016a 64 位 Windows 为主力和首要验收环境；R2021b 为次目标，可独立安装并测试。两个版本均须在实际 MATLAB 上验证生成库、MEX 和仿真行为。

## 安装后如何使用

1. 将整个项目解压到一个长期不变的目录（建议不含空格，例如 `C:\Tools\FastScope`）。
2. 按 Viewer 的安装说明准备 Python 环境，可选择独立 EXE 发布。
3. 在 MATLAB 中进入 `matlab` 目录，运行 `fastscope_install`，生成库和 MEX，并注册库路径。使用与所装 MATLAB 版本兼容的编译器。
4. 打开 Library Browser，从 FastScope 库拖入 Scope 模块，连接已有测量信号；可直接接 Mux 向量或多个输入端口。
5. 在模块参数设置端口及名称（自动推断不可靠时，请显式命名）。仿真后按说明打开当前/最近一次保存的 run。不同项目引用同一个安装好的库，不需要复制 MEX / Viewer。

现有 Scope 和 FastScope 可以在同一验证模型中并列运行，验收完成后再移除原 Scope，不建议直接批量修改生产模型。

## 数据设计

```
固定/变步长输入、Mux  ─→ C MEX 接收 ─→ 批量写原始数据
                                      │
                                      └→ 独立 Viewer（根据当前视窗读取）
```

- 原始数据使用 double 保存；显示降采样采用保留极值的方法，不改变原始采样。
- 信号可能来自不同端口和不同采样节奏，协议允许每组单独时间轴。原始样本的时间戳是仿真时间，不是计算机墙钟时间。
- 读取时只使用完整的记录；不要求一次把全历史读到 MATLAB 或 Python 的内存中。
- 采样、记录、显示解耦。窗口关闭不代表禁用记录；磁盘不足或 I/O 失败不得静默丢数。
- 详细格式见 [PROTOCOL.md](PROTOCOL.md)。不依赖 CSV 逐点传输。

## 无 MATLAB 的独立查看器测试

在项目目录中执行（示例使用已安装依赖的同一 Python）：

```powershell
python examples/make_demo.py demo_run --points 1000000 --channels 8 --variable
python viewer/launch_fastscope.py demo_run
```

`make_demo.py` 仅生成模拟数据（非实验、非实际 AHB），并在中间添加一个单采样的 525 V 窄峰。放大局部时应仍能看到这个峰。默认每 10 ns 一点，可加 `--live` 模拟批量写入以及 `--variable` 模拟变步长。

## 验收方案

所有验证只在独立示例或复制模型上执行。不要改变现有电路结构、求解器、时钟或控制策略以获得较好图形性能。

| 项目 | 验收条件 |
|---|---|
| 采样一致 | 与原生 Scope/信号记录同工况对比完整原始时间/数据序列；记录任何非预期的行/时间点变化 |
| Mux | Mux 的颜色、名称及独立显示均正确；顺序和维度不变 |
| 多速率 | 每端口按正确有效采样点记录，检查单独的时轴、重复时刻和丢样 |
| 窄脉冲 | 全轴概览保留极值；缩放到尖峰可查看原始点 |
| 运行结束 | 完整原始文件留在 run 目录；重新打开可恢复布局/数据 |
| 仿真终止/错误 | 不把部分文件误认为完整，不因关闭 Viewer 而静默停止记录 |
| 性能 | 对比无 Scope、原生 Scope、FastScope；记录仿真耗时、峰值 RAM、文件大小、实时恢复能力、全局/局部缩放时延 |

性能规划：32～64 通道、10^7～10^8 点/通道（取决于 SSD 容量、采样率、时间索引及实际记录配置），10～20 UI FPS、常用缩放低于 100 ms、相对关闭 Scope 的仿真增量尽量低于 10%。这些是目标，不能视为真实电路或 Windows 版已实现的指标。

### 容量估算

每组有 N 个 double 通道，原始每行大约 `8*(N+1)` 字节。单组 32 路 × 1000 万点约 2.64 GB，10000 万点约 26.4 GB，不含索引。多组各自有独立时间戳。默认临时目录下的数据需自行按用途保留或迁移；不会自动删除旧运行以释放空间。布局目前是独立 JSON 文件，需手动保存/读取，不写入 SLX。

### 第三方资源

- [MathWorks C MEX S-Function](https://www.mathworks.com/help/simulink/sfg/c-mex-s-function-examples.html) 
- [PyQtGraph](https://pyqtgraph.readthedocs.io/) 
- [PySide6](https://doc.qt.io/qtforpython-6/)

依赖需遵循各自的再分发许可；内部源码使用无需另购商业绘图库许可，不代表 MATLAB/Simulink 也无需授权。

### Windows 一键安装 Viewer

双击根目录 `install_viewer.bat`，需要预装 64 位 Python 3（建议 3.10–3.13）并能从 PyPI 或已有镜像下载依赖。脚本只创建 FastScope 自己的 `viewer/.venv`，不安装到系统 Python，不修改代理或网络。也可手工执行相同依赖安装。旧版 MATLAB 不需要调用 Python Integration API；由 MATLAB 的命令启动外部进程，因此 Viewer Python 版本不受 R2016a 的 MATLAB-Python ABI 约束。

随后在 MATLAB 里运行 `mex -setup C` 选择正常可用的 MEX 编译器，再 `fastscope_install`，`fastscope_smoketest`。详见 `matlab/CAPTURE_zh.md`。

## 初版验证结果（云端）

- **实际执行**：Python 数值分析和原始数据读取单元测试；C 采集核心的记录、批写、不同数值类型、重复时间和倒序告警测试；Qt 无屏幕窗口实时读取追加数据、叠加与分轨切换。
- 32 路 × 1000 万点（2.64 GB）模拟数据，云端工作盘上的首个全局索引 + 数据查询约 4.1 s；索引建成后 32 路全局查询合计约 0.019 s（每路最多 1600 绘制点）。这是读取/预处理时间，未计入 UI 绘图、实际仿真或生成数据；操作系统可能缓存文件页。
- 单采样 525 V 尖峰、缩放后的 1000 个左右原始点已在合成数据验证保留。显示概览下孤立的非有限值可能被相邻有限极值掩盖，放大至原始数据后才能看到。
- 多级峰值索引目前是会话临时磁盘缓存（大约为原始信号量的 5.4%，退出清理），重开需要重新索引。大文件建议设置环境变量 `FASTSCOPE_INDEX_DIR` 指向有足够空间的 SSD 目录。
- **未验证**：真实 MATLAB R2016a 及其他版的 MEX/SLX 构建、用户真实电路的 solver 调度/精度及全量样本一致性、Windows EXE 编译、Windows GUI 性能、长时间仿真墙钟开销。安装后首先执行采集端自检，不要直接替换生产模型。
