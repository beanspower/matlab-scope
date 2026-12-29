# FastScope · 面向 MATLAB/Simulink R2016a 的快速波形查看器

**从整段录波放大到一个开关沿。** 把门极、电压和电流接进同一个 Scope：先在全时段找到尖峰，再框选几微秒，看清开关沿与电流变化的先后。FastScope 为多通道、长时间录波设计：浏览时按视窗取数，测量时回到原始采样。

**Windows x64 · MATLAB/Simulink R2016a · Hotfix 26**　|　[快速安装](#install) · [为什么快](#speed) · [看图上手](#gallery)

![FastScope H26 多通道概览：在同一时间轴查看门极、开关节点、电流与输出电压](docs/images/fastscope-overview.png)

<a id="speed"></a>
## 为什么长波形也适合这样看？

- **看全局，保留尖峰。** 概览索引保存每段数据的极值，而不是简单地每隔若干点取一个值。即使尖峰只占一个采样点，也有机会在整段波形中被发现。
- **放大局部，只画眼前这一段。** 查看器根据可见时间范围和绘图点数预算读取数据。放大到足够窄的范围，就能看原始采样点；已完成的录波再次打开时可复用有效索引。
- **边仿真，边查看。** Simulink 端的 C MEX 分批写入原始数据，独立 Qt 查看器负责绘图。关掉实时跟随即可冻结当前快照，测量时不用暂停仿真。采集依然有磁盘写入开销。

**一个有量纲的参考：** 在[早期数据层测试](FastScope/internal/template/payload/VALIDATION.md)中，32 路 × 每路 1000 万点的合成录波约 **2.64 GB**。首次全局读取（含建索引）耗时 **4.1–6.7 秒**；索引建好后，读取全部 32 路的概览数据耗时 **15–19 毫秒**，每路最多返回 1600 个绘图点。这是 Linux 云端数据查询计时，可能受文件缓存影响，**不含 Qt 绘图或 Simulink 求解，不是 Windows 实机帧率或加速倍数**。

<a id="install"></a>
## 快速安装

1. 下载或克隆**完整仓库**，如为 ZIP 先解压；关闭 MATLAB 和 FastScope。
2. 双击 [`FastScope/FastScope_Setup.bat`](FastScope/FastScope_Setup.bat)。新装会准备依赖；已有安装直接累计升级，无需逐个安装旧补丁。
3. 打开 R2016a，从 **Simulink Library Browser → FastScope** 拖入 **Scope**，接上标量或 Mux 信号并启动仿真。双击块看波形；改变输入端口数时，右键选 **FastScope 参数设置**。

首次安装需要联网或完整依赖缓存。不能联网？在联网的 Windows 机器运行 [`BUILD_Offline.bat`](FastScope/tools/BUILD_Offline.bat)，把生成的完整 ZIP 拷到目标机安装。多套 R2016a 的路径选择等细节见[安装说明](FastScope/使用说明.txt)。

<a id="gallery"></a>
## 看图上手

### 一个周期有多长？两条游标就能读出来

把 X 双游标拖到两个相邻开关周期的同一边沿：图上直接读 **Δt** 和 **1/Δt**，读数表中可以比较多个通道在两个时刻的值。要看整段的平均值、占空比等数据，打开区间统计，只选关心的信号。

![FastScope 双游标实图：时间差 12.5 µs，对应 80 kHz，并列显示通道读数](docs/images/fastscope-cursors.png)

### 改了参数，前后两次波形差在哪里？

载入两次录波，把对应输出放到同一组，直接看负载阶跃后的压降和恢复过程。如果用多个窗口查看同一轮仿真，可只同步时间轴，让电压和电流各自保留合适的纵轴。

![FastScope 对比实图：两组负载阶跃示例的输出电压叠加显示](docs/images/fastscope-compare.png)

*以上为 FastScope 实际查看器界面，使用合成信号演示，并非真实电路实测。*

### 常用操作

| 想做什么 | 操作 |
| --- | --- |
| 看局部 / 回到全图 | 左键拖动平移，右键拖框放大；`H` 恢复全时段，`V` 适配纵轴，`F` 适配两轴 |
| 分析一个固定时刻的录波 | 关闭实时跟随；`F5` 刷新一次快照，不改变跟随开关 |
| 计算或导出结果 | 波形计算器、FFT、区间统计；`Ctrl+C` 可复制当前波形视图 |
| 调整波形位置 | 拖动左侧 Y 轴组名。橙线指示新的插入位置；原地松手不改变布局 |

## 工作原理与兼容性

![FastScope 数据流：Simulink 输入、MEX 采集、本地原始录波与索引、独立查看器](docs/images/fastscope-data-flow.png)

- 本版本主要支持有合法授权的 **Windows x64 + MATLAB/Simulink R2016a**，不承诺兼容其他发行版。安装后请先在示例或模型副本中确认本机采集与显示正常。
- 支持常用实数、布尔、整数、定长向量/矩阵及部分定点/复数类型。超过 53 位有效精度的定点数据以双精度显示，不宜用于逐位校验。
- 实际交互速度取决于通道数、采样率、可见区间、存储设备及机器配置。概览索引用于显示，不替代原始数据。仓库中带校验的安装文件请勿更改换行符或编码。

[MATLAB 采集端](FastScope/internal/template/payload/matlab/) · [查看器源码](FastScope/internal/template/payload/viewer/fastscope/) · [录波格式](FastScope/internal/template/payload/PROTOCOL.md) · [用例与验收](FastScope/internal/template/payload/tests/) · [累计升级测试](FastScope/internal/tests/) · [打包工具](FastScope/internal/dev/) · [第三方组件说明](FastScope/internal/template/payload/THIRD_PARTY_NOTICES.md)
