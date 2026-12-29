# Simulink 采集端
**用途**：桌面 Simulink Normal 模式下记录电压、电流、门极信号；不要将本块部署至控制器或实时目标机。没有 PLECS 依赖。交付源码，不冒充已在 Windows 编译的 MEX 或已在各版本打开验证的 SLX。

**Windows 一键包请优先双击根目录 INSTALL_FastScope.bat，不必执行以下手动命令。** 本版仅面向 Windows x64 的 MATLAB/Simulink R2016a。安装器在该版本内生成 MEX、SLX 并运行双求解器测试；通过后才为当前用户登记库路径。若提供完整 TDM-GCC 工具链，安装流程会检查 gcc 是否为 TDM 4.9.2、目标是否为 x86_64-w64-mingw32；以临时 MW_MINGW64_LOC 定位编译器，用 MATLAB 自带的 mingw64.xml 单次编译，不改默认编译器和系统 PATH。没有配套工具链时只尝试 MATLAB 已支持的可用 C 编译器，完全不可用则报错。普通 MATLAB userpath 内的 startup.m 会先保存完整备份，再加入按 MATLAB 发行版选择路径的小段代码；遇到自定义函数式、站点级或不可编辑的启动文件会停止，不覆盖。重新安装不会覆盖未知或改过的 MEX/SLX。若已打开 MATLAB，请重新启动一次以加载新库。

**下列为源码开发者手动安装方式；一键包用户无需手工编译或配置 Python。**

1. 将整个包解压到固定位置（有写权限），首次在 MATLAB 中进入本目录，执行 `mex -setup C` 选一个**你的 MATLAB 版本支持的** C 编译器，然后执行 `fastscope_install`。它在本目录生成本机的 MEX 和 **FastScope.slx**，将本目录加入 MATLAB path 尝试保存；若保存失败，在自己的 startup.m 添加 `addpath('.../matlab')`。安装不会扫描或修改现有工程。不同 MATLAB 版本/平台应分别安装到独立目录。
2. 执行 `fastscope_smoketest` 作本机验收：生成临时新模型，在固定步长和变步长两个模式检查 2 路 Mux、另一采样率的 Digital Clock、布尔门极的时间戳、数值及收尾。不会打开 Python 或改你的模型。用例以 R2016a 时代的 MATLAB API 编写；未用持证 MATLAB 或真实 Windows 实测，不能当作该版本认证。
3. 执行 `open_system('FastScope')`，将 **Scope** 拖入任一模型即可。也可刷新 Library Browser 后在 FastScope 分类下添加。双击块，在面板点 **Open current / last recording** 重开本块最近一次记录，也可配置输入个数、通道标签和是否自动打开查看器。库链接依赖安装目录，搬移后需更新 path。模型内有多少个块，每次运行就产生多少个互相独立的 run 文件夹。
4. 接线：同速 `Vds/Ids/Vgs` 可经 Mux 进一个口（Mux 中各分量需同数据类型）；不同速的信号优先直连不同输入端口。不要求模型增设 Rate Transition 或改变步长。名称示例：两口宽度 [2,1]，填 `Vds,IL;Gate`。不填则尝试从线标签和简单 Mux 输入线取名，取不到用 P1[1] 等。直接支持固定宽、实数 double、single、boolean、8/16/32 位无/有符号整型；其他类型先显式转换，注意转换的精度。不是 Simscape 物理端口：物理传感器需先经过已有 PS-Simulink Converter。
5. 首次按主 README 安装查看器。可用 `setpref('FastScope','Python','C:\...\python.exe')` 指定已装依赖的 Python；若已有相容的独立查看器可用 `setpref('FastScope','ViewerExe','C:\...\viewer.exe')`。未显式指定 Python 时优先使用一键包自带的 viewer/runtime，其次查找开发环境 viewer/.venv，再回退；默认 Windows 使用 python，Linux/macOS 使用 python3。自动打开失败看 MATLAB 命令窗口和该 run 的 viewer.log；采集不依赖查看器是否运行。清除 ViewerExe 设置可用 `rmpref('FastScope','ViewerExe')`。
6. `fastscope_open` 打开最后启动的块最近一次记录；选中块后 `fastscope_open(gcb)` 打开该块的记录。在 MATLAB 偏好中保存最近 128 个块的目录指针，因此下次打开已保存的同一模型仍可从块重开。原始目录若迁移，请用显式路径；也可用 `fastscope_open('D:\...\run目录')`。默认保存到 `fullfile(tempdir,'FastScopeRuns')`（系统可能清理）；长期项目建议运行前 `setpref('FastScope','RunRoot','D:\FastScopeRuns')`。数据不自动删除。磁盘预算：每口每条记录为 8 × (1 + 通道数) 字节。不要用网盘同步文件夹或网络盘做高频采集。

**时基**：按每个输入口的编译采样时间记录：连续信号取仿真主步，离散信号只取本口命中，不记录求解器内部 minor step，不插值。同一仿真时刻可能有多个主步回调，原样保留等时间事件；出现倒序则报错，不偷偷丢点或排序。若不同速率已在上游合成同一个向量，则块不能从一个端口恢复原先各信号的采样时钟。绝对时间用每口任务时间，不用刷图频率。单点尖峰只有在模型实际采到的前提下才能保存。

**实时与收尾**：原始数据每口用约 64 KiB 批写缓冲；首帧、满批、该口下一次到达且距上次写入至少约 100 ms 时刷新，结束时写尾批。采样非常稀疏或已暂停时不承诺按墙钟刷新。done 只表示本块已正常关闭并刷出了数据（手动停止也可能正常关闭），不是整个模型达到 StopTime 或通过验收的证明。崩溃/断电时尾批可能未写入；写满/打开/序异常主动报错。不可避免有拷贝与磁盘吞吐成本；不会通过自动降低求解精度或把丢点包装成“更快”来解决。

**范围**：不支持总线、复数、可变尺寸、模型生成代码、快速加速/外部/实时模式；请在普通根模型或普通子系统使用。未承诺条件触发子系统、并行多实例 model reference、fast restart、仿真回滚的语义。不要将记录用于安全联锁。采集端只输出数据，布局和大数据缩放在查看器中实现。

采样时间 API 参考：[MathWorks: Specify S-Function Sample Times](https://www.mathworks.com/help/simulink/sfg/sample-times-cpp.html)、[输入口继承采样时间的边界](https://www.mathworks.com/help/simulink/sfg/mdlsetinputportsampletime.html)、[Task time](https://www.mathworks.com/help/simulink/sfg/ssgettasktime.html)。

R2016a 编译器依据：[MathWorks R2016a 支持矩阵第 3 页（Win64 Simulink S-Function）](https://www.mathworks.com/content/dam/mathworks/mathworks-dot-com/support/sysreq/files/SystemRequirements-Release2016a_SupportedCompilers.pdf#page=3)，[MathWorks Support 关于 TDM 4.9.2、无空格目录与进程级 MW_MINGW64_LOC](https://www.mathworks.com/matlabcentral/answers/313298-i-already-have-mingw-on-my-computer-how-do-i-configure-it-to-work-with-matlab)。
