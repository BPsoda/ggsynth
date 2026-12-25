# v0.1 验收记录

测试环境为 Windows x64 Python 3.12.2 与 WSL2 Ubuntu 22.04.4 x86_64 Python 3.12.16。使用同一份 uv.lock、官方 [Csound 7.0.0](https://github.com/csound/csound/releases/tag/7.0.0) 双精度包和随附插件。两份 ZIP 均按发行页 SHA-256 核验。

| 平台 | 文件 | SHA-256 |
|---|---|---|
| Windows | csound-windows-7.0.0.zip | ec90bd6e4d4374158c442712763ab7e43c260c8c610869b7c6c0e5aeedc4f3b0 |
| Linux | csound-linux-minimal-x86_64-7.0.0.zip | f74e897cbd1f266d85aaa0dc9d331dfb8fe4b976d8724b44aefe7eb5f4f6a43f |

## M0

`python -m pytest -q tests/integration/test_m0.py` 每端 2 项通过，重复创建、释放实例。首次 Windows compile 和 Linux start 误报失败。最小复现和修正见[规范 §10.1](Synth-CLI-MVP.md#101-m0-复核与-700-消息差异)。复测版本和样本宽度 7000 / 8，标志 17、17、34，hints 3、2。默认值须显式写入，写 2000 未被引擎夹紧。263 个块产生 16832 帧，取前 16800 帧，峰值 0.5 ± 0.001，主输出与干声逐样本完全相同。

## M1

两端各运行 `python -m pytest -q`，142 项通过。随后加入一项超长 TOML 整数回归，两端复跑 `python -m pytest -q tests/unit` 各 125 项通过。CLI 的 16 项测试覆盖 A01 已有命令、A02–A06、A15 的缺库与符号拒绝、A16。A05 实际导出最长 60 秒并读取 WAV 头。M1 为复读指标提前接入 analyze。缺符号使用系统动态库，错误版本和精度使用只提供两项 ABI 查询的替身。

集成首轮未失败。独立探测发现 libsndfile 会把少 16 字节的 2048 帧 FLOAT 文件视为 2044 帧，现先核对 RIFF 声明长度。Python 3.12 的 tomllib 对 5000 位整数抛出普通 ValueError，已归入 MANIFEST_INVALID。进程测试用真实子进程模拟超时、中断、崩溃和双流刷屏，扫描中途失败留待 M3。

## M2

`python -m pytest -q --tb=short` 在两端各通过 188 项。A07–A09、A13 的单任务部分、A17 均通过。A10 干声与延迟声最后一个绝对值大于 1e-6 的帧为 9151、12991（190.646、270.646 ms），平移 3840 帧后完全相等。A18 每端各连续运行 10 次，输出完全相同，前五个值为 0.5、0.25、0.125、0.0625、0.03125。

A13 初次在每端均有 2/16 项失败。Python 的 True 与 1、False 与 0 相等，导致版本和状态的布尔值通过整数检查。现在先核对类型，再核对值，16 项复跑通过。示例初测遇到并行改动中 Worker 请求缺 source 和 open_engine 签名不匹配，接口同步后两端复测通过。非法原生 hints 在不同阶段报错的证据见规范 §10.2。A13 批次回滚留待 M3。

## M3

| 初测现象 | 原因和修正 | 复核 |
|---|---|---|
| A11 两端各差 46 / 16800 个样本，最大绝对差约 1.23e-13 | 双精度 log/exp 的第 4 点为 879.9999999999998。中间值改用 50 位 Decimal，最后转换为 double，保留原公式和端点 | `tests/cli/test_m3.py` 与 `tests/unit/test_grid.py` 两端各 21 项通过，候选 003 与 880 Hz 单独复跑逐样本相同 |
| A14 扩展用例中 Windows CP936 下中文素材文件名打不开 | 普通 include 与音频打开路径使用不同的系统 API。仅在 Windows 私有工作副本建立必要的兼容名称并记录映射，拒绝冲突 | 中文目录、中文 UDO、带空格英文素材及中文素材、跨 cwd、CRLF 均通过。绕过 CLI 的复现仍可观察底层失败，见规范 §10.3 |
| Windows 首轮全量 229 通过、2 失败，Linux 231 通过 | 帮助测试把 Windows 文本流 CRLF 与 JSON 字符串内 LF 做字节比较 | 改为逐行比较人类帮助，保留 stdout 单行 JSON 检查，Windows 调用契约测试 11 项通过 |

两端额外使用未配置动态库的环境对 wheel 运行 `ggsynth inspect examples/ping --json`，均为 ENGINE_MISSING（4）。分别设置官方 Windows 6.18.1 DLL、Ubuntu Jammy 的 libcsound64-6.0（6.17.0）后均为 ABI_UNSUPPORTED（4）。Windows 也验证了移除显式路径后从 PATH 发现官方 7.0.0 DLL。以上原生库均安装或解压在项目外。

## 0.1.0 最终验收

在仓库根目录用 uv 0.14.0 执行 `uv build --wheel`。产物 `dist/ggsynth_cli-0.1.0-py3-none-any.whl` 的 SHA-256 为 `7c39d4eeae26cf6177d8e234ff7fb4480c41c5788a114a29add32d8a9fcf517a`。解包核对三个模板、console entry point 和依赖声明，不含引擎、插件或 WAV。两端分别创建全新虚拟环境，安装同一份 wheel 和 pytest 8.4.2，确认导入路径来自该环境的 site-packages。使用新环境解释器运行 `python -I -m pytest -q --tb=short`。第 2 节的七行命令由测试直接读取文档，在空临时目录逐行执行。

| 平台 | 通过 | 失败 | 跳过 | 用时 |
|---|---:|---:|---:|---:|
| Windows x64，Python 3.12.2 | 233 | 0 | 0 | 78.75 s |
| WSL2 Ubuntu 22.04.4 x86_64，Python 3.12.16 | 233 | 0 | 0 | 34.70 s |

| 已通过 | 覆盖项 | 测试入口 |
|---|---|---|
| A01、A11 | 七条命令、扫描顺序、逐样本复跑 | [test_m3.py](../tests/cli/test_m3.py) |
| A02–A06、A16 | hints、主声道和探针、测频、四种长度、覆盖错误、读回指标 | [test_m1.py](../tests/cli/test_m1.py) |
| A07–A09 | 静音、严格模式、反相、原生错误、早停、非有限值 | [test_m2.py](../tests/cli/test_m2.py)、[test_render.py](../tests/unit/test_render.py) |
| A10、A18 | 双声部尾音、单样本反馈连续 10 次 | [test_examples.py](../tests/cli/test_examples.py) |
| A12、A14 | 快照和素材哈希、并发不覆盖、路径与编码 | [test_paths.py](../tests/cli/test_paths.py) |
| A13 | 进程树清理、双流限量、崩溃恢复、损坏结果、候选中途崩溃或严格检查失败时整批回滚 | [test_process.py](../tests/unit/test_process.py)、[test_recovery.py](../tests/integration/test_recovery.py)、[test_batch.py](../tests/integration/test_batch.py)、[test_m3.py](../tests/cli/test_m3.py) |
| A15 | 无库时六条命令的行为、错误符号、版本与精度守卫，另见上述真实旧版对照 | [test_m1.py](../tests/cli/test_m1.py)、[test_m3.py](../tests/cli/test_m3.py)、[test_abi.py](../tests/unit/test_abi.py) |
| A17 | 严格 TOML、缺失探针、无 hints、内部总线、无参数 | [test_channels.py](../tests/cli/test_channels.py) |

**未通过**　A01–A18 无剩余失败。直接调用官方 Windows CP936 引擎、绕过 Worker 时，中文 WAV 名称的最小复现仍失败。这是独立的底层限制。

**未验证**　独立物理机 Linux、Windows 其他代码页和无硬链接支持的临时文件系统、其他 Csound 7 版本、真实单精度构建、第三方插件组合、跨平台 PCM 位级一致性及性能基准。对确定性 Patch 的复跑比较均在同一平台和配置下完成。未将 Worker 当作不可信代码沙箱进行安全验收。

### 复跑

按 [README](../README.md) 配置引擎和当前 Python 环境。在仓库根目录执行以下命令。缺少原生库时，真实引擎测试会失败。

```sh
python -m pytest -q tests/integration/test_m0.py
python -m pytest -q tests/cli/test_m1.py
python -m pytest -q tests/cli/test_m2.py tests/cli/test_channels.py tests/cli/test_examples.py tests/integration/test_recovery.py
python -m pytest -q tests/cli/test_m3.py tests/cli/test_paths.py tests/integration/test_batch.py
python -I -m pytest -q --tb=short
```

## 0.1.1 详细分析与 A19

2026-12-25 在两端的新环境安装同一份分析功能验证包 `dist/ggsynth_cli-0.1.1-py3-none-any.whl`（SHA-256 `bc862f6db00a238b8d3f3c02b3e44dac0930e66fb04ef618d83aa72634175f98`），确认从 site-packages 导入，再执行 `python -I -m pytest -q --tb=short`。该构建早于 MIT 许可和发布流程，发布附件应以同次构建的 SHA256SUMS 为准。

| 平台 | 通过 | 失败 | 跳过 | 用时 |
|---|---:|---:|---:|---:|
| Windows x64，Python 3.12.2 | 258 | 0 | 0 | 69.76 s |
| WSL2 Ubuntu 22.04.4 x86_64，Python 3.12.16 | 258 | 0 | 0 | 31.83 s |

新增的 [15 项数值测试](../tests/unit/test_details.py) 和 [10 项 CLI 测试](../tests/cli/test_detailed.py) 可用 `python -I -m pytest -q tests/unit/test_details.py tests/cli/test_detailed.py` 单独运行。覆盖反相通道、分频点归属、直流和奈奎斯特点、双边 DFT 对照、跨块尾部补零、峰值并列、非整帧窗长、静音、警告与错误契约。详细模式在缺少引擎时可用。

**失败与修正**　功能加入前，0.1.0 对新选项返回 USAGE。Windows 首次同步时运行中的 ggsynth.exe 被锁定，待测试退出后重新同步成功。另在 Windows 用 60 秒、192 kHz、反相双声道的 55 Hz 正弦测试 1 ms 窗。初次按双精度信号预测首峰在第 9600 帧，实际第 6109 帧的 −0.4999999933 写成 FLOAT32 后已是 −0.5。按 WAV 解码值核对后通过，返回 60000 窗，并加入舍入后并列峰值的回归测试。

### 历史音效复核

Windows 读取仓库外的 12 份主稿（激光、提示音、重物各四版）、12 份探针、25 份扫描候选及 9 份滤波对照。逐文件核对 run.json 的 WAV SHA-256。58 份默认 `analyze --json` 的 stdout 与 0.1.0 逐字节一致。详细模式去掉 `data.details` 后与默认响应相同。逐样本查找峰值、用双边 FFT 独立复算分频段能量、按时域样本核对全部 5745 个 20 ms 窗口，均通过。

| 重物版本 | 30–120 Hz 占比 | 该段 RMS（dBFS） | 样本峰值时刻（ms） | 200–400 ms 全频 RMS（dBFS） |
|---|---:|---:|---:|---:|
| 第一稿 | 80.40% | −23.22 | 5.23 | −19.77 |
| 第二稿 | 5.91% | −37.38 | 216.50 | −14.49 |
| 第三稿 | 45.25% | −26.58 | 318.48 | −12.34 |
| 定稿 | 50.50% | −25.99 | 318.48 | −12.22 |
| 第二稿仅改 28 Hz 高通 | 53.52% | −24.15 | 325.15 | −11.42 |
| 第二稿仅旁路此级滤波 | 54.65% | −23.95 | 325.17 | −11.32 |

第一稿从开头撞击，后续三稿约 192 ms 首次接触、201 ms 主撞击。第一稿的 200–400 ms 已在衰减期。第二稿以原生 Csound 复渲染，解码样本与存档一致。单独把地板总线的 `aDry dcblock2 .84*tanh(aFloor*1.17),128` 换成 `aDry butterhp .84*tanh(aFloor*1.17),28`，其余代码、事件与参数保持一致。全段低频 RMS 增加 13.22 dB，样本峰值只增加 0.24 dB。干声探针的全段低频 RMS 已增加 13.18 dB，说明差异在混响前就存在。

用 `--window-ms 200` 核对撞击窗全频 RMS 增加 3.07 dB。另取两份 48 kHz 原音的帧区间 [9600, 19200)，保留 FLOAT32 样本并单独分析，窗内低频 RMS 从 −27.62 升至 −14.69 dBFS。以上差值均用未舍入读数计算。旁路实验得到相近结果，支持第二稿的这一级滤波是主要低频损失来源。后续稿件也改了共振和余震，未将稿间全部听感差异归因于单个处理步骤。

**范围**　历史文件和单变量复渲染仅在 Windows 验证。未做响度匹配盲听或跨系统位级一致性验证。复跑时可将以下路径替换为本地存档。

```powershell
$archive = "$HOME\Music\ggsynth\agent-audition-20261225-231507"
$wav = "$archive\v2\impact\render\master.wav"
.\.venv\Scripts\ggsynth.exe analyze $wav --detailed --json
.\.venv\Scripts\ggsynth.exe analyze $wav --window-ms 200
```

## 0.1.1 发布演练

按[发布指南](releasing.md)在 Linux 以 uv 0.14.0 从 sdist 构建 wheel。新环境先安装锁定依赖，再安装同一个 wheel 并检查导入路径。两端先分别通过真实引擎 M0 两项，再运行完整套件（含 M0）。

| 平台 | 通过 | 失败 | 跳过 | 用时 |
|---|---:|---:|---:|---:|
| Windows x64，Python 3.12.2 | 266 | 0 | 0 | 86.06 s |
| WSL2 Ubuntu x86_64，Python 3.12.16 | 266 | 0 | 0 | 40.57 s |

新增三项[试听示例测试](../tests/cli/test_examples.py)检查立体声、探针、时长和重物低频，两项[教程测试](../tests/cli/test_handbook.py)实际运行文档站与 skill 中的指令，三项[发布测试](../tests/unit/test_release.py)覆盖版本不一致、缺失文件、误带引擎及音频、校验清单和防覆盖。

脚本实测拒绝错误标签，wheel 元数据为 MIT 并带三份许可及声明文件。Ruff、uv 锁检查、actionlint 1.7.12 和 skill 校验通过。首次在 WSL 的 9p 挂载盘直接渲染失败，复现和修正见发布指南。修改后站点可在同一挂载盘构建。用静音无头 Edge 检查本地文件与 HTTP 项目子路径、320 至 1440 像素宽度、三份试听、复制和下载。核对 Windows 剪贴板时按 CRLF 与 LF 等价处理。

以上为本地演练。未在 GitHub 仓库中实跑托管工作流、配置环境权限、部署 Pages 或上传 Release。
