# FastScope · MATLAB Scope

**面向 Windows 64 位 MATLAB / Simulink R2016a 的多通道示波器。** 在模型中接入一个 FastScope 块，就可以仿真时观察波形，仿真后重新打开同一次录波，缩放、比较和测量。当前累计版本：**Hotfix 26**。

## 快速开始

1. 下载或克隆整个仓库；如果下载 ZIP，请先完整解压。关闭 MATLAB 和正在运行的 FastScope 窗口。
2. 进入 [FastScope](FastScope/) 文件夹，双击 **`FastScope_Setup.bat`**。新装会准备所需依赖；已有安装则执行累计更新，不需逐个运行旧补丁。首次安装需要联网或有完整依赖缓存。
3. 安装完成后打开 R2016a，在 **Simulink Library Browser → FastScope** 中把 **Scope** 拖入模型，接入一个标量或 Mux 向量，然后运行仿真。双击块打开波形；需要改变端口数时，右键块选择 **FastScope 参数设置**。

如果同一台机器有多套 R2016a，可用 `FastScope_Setup.bat -MatlabRoot "D:\MATLAB\R2016a"` 指定。安装入口和源文件必须放在一起；单独下载 BAT 无法安装。

**离线机器：** 在联网的 Windows 机器上运行 [tools/BUILD_Offline.bat](FastScope/tools/BUILD_Offline.bat)，把生成的完整 ZIP 复制到离线机器，解压后运行其中的 `FastScope_Setup.bat`。仓库不保存编译器、Python 运行时或 Qt 二进制包。

## 看波形与测量

| 用途 | 操作或功能 |
| --- | --- |
| 浏览长时间录波 | 拖动平移、右键框选放大，`H` 恢复全时段、`V` 自适应纵轴、`F` 同时适配两轴 |
| 观察 PWM 和模拟信号 | 读取各通道的信号名称；可叠加分组、拆分显示、隐藏或调整通道样式 |
| 比较多个窗口 | 同一仿真轮次的 Scope 可同步时间轴，纵轴仍独立；也可载入历史录波 |
| 不打断仿真地检查某一段 | 关闭实时跟随以冻结可读快照；`F5` 单次刷新，不需要暂停求解器 |
| 测量与运算 | X/Y 双游标、区间统计、周期/频率/占空比、波形计算器、FFT 分析及截图复制 |

H26 改进了分组拖动：拖动中的组保留边框高亮，只有放开后**确实会改变顺序**的位置才显示插入线。回到原组紧邻的上下边界时，线即消失，松手不会改写布局。

## 实现与源码入口

采集端是 Simulink C MEX S-function，按通道组写入原始采样；查看器是独立的 Python / Qt 进程。概览索引用于显示，不能替代原始数据做精确测量。大量信号和很小的仿真步长仍会产生磁盘写入开销。

- [MATLAB 端与 C 采集器](FastScope/internal/template/payload/matlab/) · [数据格式](FastScope/internal/template/payload/PROTOCOL.md)
- [查看器与波形分析](FastScope/internal/template/payload/viewer/fastscope/) · [示例](FastScope/internal/template/payload/examples/)
- [查看器和安装验收测试](FastScope/internal/template/payload/tests/) · [兼容性和升级测试](FastScope/internal/tests/)
- [安装说明](FastScope/使用说明.txt) · [打包与测试](FastScope/internal/dev/) · [第三方组件说明](FastScope/internal/template/payload/THIRD_PARTY_NOTICES.md)

## 兼容性与注意事项

- 目标环境是有合法授权的 **Windows x64 + MATLAB/Simulink R2016a**。其他 MATLAB 版本不在本版本的支持承诺内，安装器不会为其他版本配置环境。
- 支持常用实数、布尔、整数、定长向量/矩阵及部分定点/复数类型；不应假定支持所有 Simulink 类型。超过 53 位有效精度的定点数以双精度显示，不能用于逐位校验。
- H26 在离屏 Qt 环境验证了拖动交互，并通过累计升级回归；该结果不能替代目标 Windows/R2016a 上的安装和模型验收。安装日志及 MATLAB 烟雾测试用于确认本机环境。
- 仿真产生的录波和个人配置不应提交到此仓库。发布包的文件受到校验保护，请勿让工具自动改变其换行符或编码。
