# ggsynth CLI 项目设计与实施规范

**版本 0.1.1 · 2026-12-25 · 实现与验收规范**

命令名 `ggsynth`，发行包名 `ggsynth-cli`，Python 模块名 `ggsynth_cli`。六条命令、测试和 wheel 的使用方法见[安装说明](../README.md)。第 10 节列出引擎实验与平台差异，各阶段结果见[验收记录](verification.md)。

## 1. 产品目标与边界

用户是能编辑代码、调用命令、读取 JSON 和试听文件的 AI Agent，以及希望复用这些 Patch 的声音设计者。最小闭环是创建短音效、检查、渲染、定位问题、扫描参数、挑选结果并复跑。优先解决 0.1 至 10 秒的游戏、视频和交互音效。运行无需声卡、GUI、常驻服务、网络或模型 API。

**核心决策**　Csound 负责全部 DSP、信号速率、反馈、复音、包络、效果器状态和事件调度。CLI 负责文件契约、显式参数、运行隔离、样本采集、检查、批量调用和结果交付。Agent 直接编辑原生 Orchestra 与 Score。禁止为 MVP 实现自定义 DSP DSL、源码解析器、Graph IR、拓扑优化器或多后端抽象。

| 设计原则 | v0.1 的可验证含义 |
|---|---|
| Everything is a signal | 使用 Csound 自带的 i/k/a 速率和 Opcode 签名，宿主只在首块前写静态控制值 |
| Everything is composable | Patch 内用原生 UDO、Instrument 和 Bus 组合。公开接口以已声明的通道为边界 |
| Everything is inspectable | 明确暴露的参数、主输出和探针可读。内部局部变量由作者按需插桩 |
| Everything is reproducible | 记录引擎、源码、参数和精确帧数，在锁定环境下复跑确定性 Patch |
| Everything is searchable | 有有效范围且允许搜索的数值控制通道可做一维扫描。Agent 负责结构改写 |

### 功能分界

| MVP 必须交付 | 延后 |
|---|---|
| init、inspect、check、render、analyze、sweep 六条命令 | describe、自动优化、相似度搜索、MCP、实时服务 |
| 目录 Patch、原生 .orc 与 .sco、固定长度单声道或立体声渲染 | 任意单文件 .csd 导入、实时 MIDI、自动尾音停止、动态参数曲线 |
| 多个具名控制参数、主输出和多个单声道探针 | 任意变量自动探测、每个 Voice 自动分轨、跨 Patch 数据流 |
| 简单原生模块与素材随目录存放 | 外部输入映射、模块市场、插件安装、依赖下载 |
| 结构化诊断、基本信号指标、一维批量扫描 | 音色主观打分、LUFS、真峰值、频谱图片、多维搜索 |

首版不要求移植 Serum 预设或复刻其特定算法。验证标准是能做出并反复修改原生 Csound 音效。支持环境先定为 Linux x86_64 与 Windows x64，先在 Linux 完成真实引擎集成，再通过 Windows 原生运行验收。仅验证一端时须标明另一端未验证。

## 2. Agent 使用流程

以下是目标 CLI 的端到端验收脚本。每行可单独在 Bash 或 PowerShell 中执行。示例假设工作目录为空且已安装引擎，所有命令在当前目录运行。

```shell
ggsynth init ping --json
ggsynth inspect ping --json
ggsynth check ping --json
ggsynth render ping --set freq=660 --probe dry -o take-01 --json
ggsynth analyze take-01/master.wav --json
ggsynth sweep ping --vary freq --steps 5 --set level=0.4 -o trials --json
ggsynth render ping --set freq=880 --set level=0.4 -o chosen --json
```

Agent 首先读取 inspect 返回的参数表，修改声音结构时直接编辑 main.orc 或 events.sco，随后重新 check。只改公开参数时直接 render 或 sweep。扫描的第 4 个候选（索引 3）对应 880 Hz。最终结果连同源目录和运行记录保留。扫描候选的特征用于比较，不自动断言哪个更好听。

## 3. Patch 规范 v1

### 3.1 目录和路径

```text
ping/
  patch.toml       必需，公开接口和默认渲染长度
  main.orc         必需，原生 Csound Orchestra
  events.sco       必需，原生 Score
  modules/         可选，本地 UDO 和 include
  assets/          可选，本地素材
```

文件名固定以消除入口歧义。文本使用 UTF-8，允许 CRLF。路径参数相对调用方当前目录，父进程先转绝对路径。Worker 单独以 Patch 根目录为工作目录，使 Csound 的相对路径可用。示例 `#include "modules/drive.udo"`。要求素材引用相对且在目录内，宿主拒绝符号链接、目录联接和其他明确的路径逃逸。此约定不能约束原生代码动态构造的文件路径，见第 8 节。

输出目录必须在 Patch 树外且不存在。禁止覆盖、原地写入及通过通道名形成路径。Patch 名称、公开参数名、探针简称统一匹配 `[A-Za-z][A-Za-z0-9_]{0,47}`，同类名字忽略大小写后也须唯一，保留大小写精确寻址。拒绝 Windows 设备文件名。探针文件固定加前缀。建议资源上限为每个 Patch 256 MiB、1024 个普通文件，超限在启动 Worker 前失败。

Windows 7.0.0 对含非 ASCII 文件名的音频素材有平台差异。请将素材放在 `assets/` 下。仅在需要时，Worker 会在其独立副本内创建编码兼容的硬链接，并在结果及 run.json 的 `asset_aliases` 字段中记录原始相对路径到兼容名称的映射。碰撞时拒绝运行，见 §10.3。原始文件清单和哈希不含这些临时名称。

### 3.2 可直接使用的 init 模板

**patch.toml**

```toml
schema_version = 1
name = "ping"
duration_ms = 350

[parameters.freq]
unit = "Hz"
description = "Oscillator frequency"
searchable = true

[parameters.level]
unit = "linear"
description = "Peak amplitude before output"
searchable = true

[probes]
dry = "probe.dry"
```

**main.orc**

```csound
sr = 48000
ksmps = 64
nchnls = 1
0dbfs = 1
chn_k "freq", 1, 3, 440, 110, 1760
chn_k "level", 1, 2, 0.5, 0, 1
chn_a "probe.dry", 2

instr 1
  kFreq chnget "freq"
  kLevel chnget "level"
  aEnv linsegr 0, 0.005, 1, 0.04, 0
  aDry poscil kLevel * aEnv, kFreq
  chnset aDry, "probe.dry"
  out aDry
endin
```

**events.sco**

```csound
i 1 0 0.25
```

这个模板用一个短音验证控制和探针通路，主输出与干声完全相同。init 用目标目录名替换 name，若不合法应给出可操作的错误，提示用合法的英文目录名，父目录允许中文与空格。不得生成会自动调用外部程序或依赖外部样本的模板。

### 3.3 唯一事实来源

| 字段 | 来源和验证 |
|---|---|
| schema_version / name / duration_ms | TOML 必填。版本为整数 1，时长为 1 至 60000 的整数毫秒 |
| parameters | 可选表。键引用原生通道，仅补充可选 unit、description、searchable，缺省分别为 null、空字符串、true |
| probes | 可选表。键为公开简称，值必须等于 `probe.<简称>`，最多 8 个 |
| 通道类型、默认值、最小值、最大值、刻度 | 只读 Csound Channel Hints。TOML 禁止重复声明这些字段 |
| sr、ksmps、nchnls、0dbfs | 由 Orchestra 声明，启动后通过 C API 读回。v1 分别要求 48000、64、1 或 2、1 |
| 用户覆盖 | 命令行 --set 优先于通道默认值，仅影响本次运行，禁止修改源文件 |

TOML 按严格模式解析，拒绝未知键、错误类型及重复定义。参数元数据不需要重复列出所有原生参数。采用 `csoundListChannels` 查询启动时已声明的**全局单向输入控制通道**，即类型为 CONTROL 且方向恰为 INPUT，均为公开参数。禁止其他内部通道占用这一约定。无参数 Patch 合法。元数据引用不存在的参数应失败。

所有公开参数必须用全局 chn_k 或等价全局声明，带有效 hints。行为 1 为整数，2 为线性，3 为指数。上下界及默认值均须有限，min < max，默认值位于闭区间。整数范围和默认值必须整值，限制在可精确表示的安全整数范围。指数范围要求 min > 0。类型 0、无效范围、非有限数、超界、非整数转整数均报错，严禁静默截断。单位字段只用于展示，CLI 数值直接按原单位传入，不做 Hz、dB 等文本解析。

宿主校验的是 `csoundListChannels` 可见的 hints，作者应在 Orchestra 中直接写整值。7.0.0 在通道枚举前会转换部分整数提示或拒绝启动，原始字面量可能无法从 C API 恢复，见 §10.2。`--set` 的十进制原文由宿主严格检查。

**生命周期约定**　启动后宿主为所有公开输入写默认值或覆盖值，再执行第一块。全局初始化代码不得提前消费这些值，Patch 不得自行回写公开输入。时间变化的调制由 Orchestra 自行实现。原生 hints 在引擎里只是提示，不会自动初始化或强制夹紧。

**探针约定**　用全局 chn_a 声明单向输出音频通道。只允许导出 manifest 中列出的通道。每个探针必须有唯一最终写入者。多声部先在 Patch 内汇总，再由持续运行的最终 Instrument 每个块写一次，并清空聚合总线。最后一个声部结束后须显式输出零，避免保留上一块。宿主不推断总线语义，也不自动合并多个 chnset。

**事件与尾音**　Score 使用原生秒单位。只支持单段、普通时间基准的 i 和 f 事件。作者不写 e、s、t、提前停止、重复段或改写时间基准的语句。宿主拼接换行和 `f 0 61` 保持引擎运行超过最长请求，按请求帧数主动停止。它不会自动延长任何乐器。Release 用 linsegr 等实现，共享效果器由作者安排覆盖尾音的运行时长。宿主不解析 Score，不尝试提前证明这些约定。提前结束一律报告错误，尾音可能截断时报警。

## 4. CLI 契约

全局支持 `--help`、`--version`。六条子命令均接受末尾 `--json`。无此参数时显示人类可读摘要。有它时 stdout 严格为一个 UTF-8 JSON 对象和换行，参数解析失败也遵守。进度和引擎原始日志不得混入 stdout。下文 PATCH 均为目录，OUT 均为新建目录。

| 命令语法 | 成功结果 data 的必需字段 |
|---|---|
| `init DIR` | patch_dir、files。原子创建第 3 节的三个文件，无需引擎 |
| `inspect PATCH` | name、patch_hash、engine、audio、duration_ms、parameters、probes。执行编译和启动，不推进采样 |
| `check PATCH [--set K=V] [--duration-ms N] [--strict]` | resolved_params、frames、metrics、checks。完整试渲染到内存，丢弃音频，不创建结果目录 |
| `render PATCH -o OUT [--set K=V] [--duration-ms N] [--probe NAME] [--strict]` | output_dir、files、resolved_params、frames、metrics。输出主声道及请求的探针 |
| `analyze WAV [--detailed] [--window-ms N]` | audio、metrics。详细模式另含 details，见第 5.1 节。读取单声道或立体声 PCM16、PCM24 或 FLOAT32 WAV，最长 60 秒，采样率 8 至 192 kHz，无需引擎 |
| `sweep PATCH --vary K --steps N -o OUT [--set K=V] [--duration-ms N] [--strict]` | output_dir、vary、candidates。按固定顺序串行渲染，候选含 index、value、path、metrics、warnings |

- 所有引擎命令可带 `--timeout-s N`，正整数 1 至 300，默认 30，按单个 Worker 的墙钟时间计算。sweep 的初次发现和每个候选独立计时。analyze 对不合法文件和超限文件在读入全部音频前拒绝。
- --set 和 --probe 可重复，重复同名报错。数值只接受有限的十进制和科学计数法。无自动单位换算、环境配置继承或隐式 preset。未知参数返回可用名。--duration-ms 只改导出窗口，不改变事件或音高。
- --strict 将音频质量警告升级为失败，返回码 5。普通模式允许过峰输出，保留浮点值。所有模式下出现 NaN、Inf、引擎错误均失败。
- check 执行顺序为 manifest、编译启动、引擎配置、通道、赋值、完整渲染、音频检查。checks 是按顺序记录的阶段名称和状态数组，首个失败停止。成功阶段依次用 `manifest`、`compile_start`、`config`、`channels`、`parameters`、`render`、`analysis`，状态为 `ok` 或 `warning`。失败时 data 仍为 null，已知进度和失败的具体阶段记录在 `errors[0].context.checks`，最后一项状态为 `failed`。inspect 与 check 都可能执行原生初始化逻辑。
- sweep 仅支持一个 searchable 参数，禁止同时用 --set 指定它。steps 为 2 至 32。设 t=i/(N−1)，线性取 min+(max−min)t，指数取 exp(log(min)+(log(max)−log(min))t)，首末项直接使用上下界。整数取线性网格最近整数，半数向正无穷取整。若点数超过可用整数或结果有重复值则拒绝。每个候选使用全新引擎实例。任一失败返回其 index 和 value，整批不发布。v1 无打分、排序或并行调度。
- 指数网格用 50 位十进制精度求 log、插值和 exp，最后转换为 double。整数网格以整数算术处理半数。模板五点结果为 110、220、440、880、1760，索引 3 与直接传入 880 的解码样本完全一致。详见 A11 复测记录。

### 4.1 JSON 和退出码

成功与失败统一使用以下五个业务字段及版本号。所有字段固定存在，data 失败时为 null。禁止输出 JSON NaN 或 Infinity。具名对象和候选按名字或候选索引稳定排序，诊断按发生顺序排列。频段按频率递增，时间窗按起始帧递增。

```json
{
  "schema_version": 1,
  "command": "render",
  "ok": false,
  "data": null,
  "warnings": [],
  "errors": [{
    "code": "PARAM_RANGE",
    "message": "freq must be between 110 and 1760 Hz",
    "stage": "parameters",
    "context": {"name": "freq", "actual": 2200, "min": 110, "max": 1760}
  }]
}
```

每项诊断含 code、message、stage、context。只有可靠时才加入 file、line、column。保留截断后的引擎原文，格式变化时仍然返回通用错误码。Agent 依据 code 分支。可用的 inspect.parameters 单项如下，参数表以通道名为键。kind 依次为 integer、linear、exponential。probes 是简称到原生通道名的映射，engine 含 version、sample_bytes。

```json
{"freq":{"kind":"exponential","default":440,"min":110,"max":1760,"unit":"Hz","description":"Oscillator frequency","searchable":true}}
```

| 退出码 | 类别 | 代表性 code |
|---:|---|---|
| 0 | 成功，可带警告 | SILENT、PEAK_OVER_0DBFS、TAIL_ACTIVE |
| 2 | 调用和路径 | USAGE、OUTPUT_EXISTS、PATH_INVALID |
| 3 | Patch 或输入数据 | MANIFEST_INVALID、CHANNEL_INVALID、PROBE_UNKNOWN、PARAM_UNKNOWN、PARAM_TYPE、PARAM_RANGE、PARAM_NOT_SEARCHABLE、GRID_INVALID、AUDIO_FORMAT |
| 4 | 引擎和编译 | ENGINE_MISSING、ABI_UNSUPPORTED、COMPILE_FAILED、START_FAILED、ENGINE_CONFIG |
| 5 | 渲染和音频结果 | RENDER_FAILED、EARLY_END、NONFINITE、STRICT_FAILED |
| 6 | 运行环境 | WORKER_CRASH、WORKER_PROTOCOL、TIMEOUT、INTERRUPTED、IO_ERROR、RESOURCE_LIMIT |
| 70 | 未分类的宿主内部错误 | INTERNAL |

### 4.2 输出与复现

```text
take-01/
  master.wav
  probe.dry.wav
  run.json
trials/
  sweep.json
  000/master.wav
  000/run.json
  001/...
```

master.wav 和探针均为 48 kHz、32 位 IEEE 浮点 WAV，帧数相同。禁用自动归一化、限幅、淡出、重采样和抖动。run.json 存 schema_version、CLI 版本、引擎版本号与精度、平台、插件配置标识、patch_hash、文件清单及逐文件 SHA-256、resolved_params、duration_ms、frames、audio、metrics、warnings、输出文件相对路径及哈希。run.json 不包含自身哈希。时间、绝对路径和耗时不得参与音频一致性断言。sweep.json 存网格定义、共同覆盖参数及每个候选的相对目录和摘要。渲染 JSON 的 output_dir 是绝对路径，files 是相对文件名数组。

复制 Patch 到临时快照后按相对 POSIX 路径排序，记录每个文件的 path、size、sha256。patch_hash 为该数组规范 JSON 的 SHA-256（UTF-8、键排序、无空格、原始 Unicode）。整批扫描共享同一份基准快照，每个 Worker 使用独立副本。可复现性以固定环境、依赖和确定性源码为前提。随机 Patch 必须由作者固定各随机源，或公开整数种子并显式连接到实际算子。MVP 不提供会误导用户的全局 --seed 保证。

## 5. 信号分析与检查

分析对象固定为写入 WAV 的 float32 样本序列，统计时转换为 float64。check 使用同一转换路径，render 的 metrics 与重新 analyze 文件一致。解码 PCM 到归一化满幅。拒绝空文件、无法解码或非有限数据。先检查每个样本，再聚合各通道，避免反相立体声相加造成误判。

| 字段 | 定义 |
|---|---|
| audio | sample_rate、channels、frames。引擎配置另含 ksmps、zero_dbfs。inspect 尚未渲染时 frames 是预计值 |
| peak、peak_dbfs | 全通道 max(abs(x)) 及 20 log10(peak) |
| rms、rms_dbfs | 所有通道全部样本平方均值的平方根及其分贝值 |
| dc_offset | 每个声道的样本均值数组，保留符号 |
| over_full_scale_samples | abs(x)>1 的标量样本数。只表明过满幅，不推断是否已削波 |
| tail_rms_dbfs | 最后 20 ms 内所有通道 RMS 的分贝值。窗口取 min(frames, round(sr × 0.02)) |
| spectral_centroid_hz | 每声道分帧，2048 点对称 Hann 窗，步长 512，起点为小于帧数的所有步长倍数，尾部补零。先对所有帧和声道的 rFFT 幅值求和得到 M，再计算 Σ(f M)/ΣM。包含直流，分母为零时 null |

幅值为零的 dB 字段用 null。警告阈值统一按线性量比较。峰值小于 0.0001 触发 SILENT，峰值大于 1 触发 PEAK_OVER_0DBFS，尾部 RMS 大于 0.001 触发 TAIL_ACTIVE。TAIL_ACTIVE 表示窗口末端仍有信号，长持续音也可能触发。主输出决定质量警告；显式请求的探针须检查有限性，允许故意静音或超满幅的内部信号。亮度和主观好坏不得从单一指标推断。

### 5.1 详细分析

0.1.1 起，`analyze WAV --detailed --json` 在成功时增加 `data.details`，每 20 ms 计算一次全频 RMS。`--window-ms N` 单独使用也开启详细模式，N 是 1 到 60000 的整数毫秒数，重复或越界返回 USAGE（2）。省略两个选项时保留原始 JSON。两种模式的 `schema_version` 均为 1，`audio`、`metrics`、诊断和退出码遵守原有契约。render、check、sweep 及 run.json 不增加字段。

| details 字段 | 计算与单位 |
|---|---|
| peak_frame、peak_channel、peak_time_ms | 找到 `metrics.peak` 对应的第一个绝对值最大样本。同帧并列时取最小通道号。帧和通道从 0 开始，毫秒为帧号 × 1000 / 采样率。全零时三项均为 null |
| band_fft_frames | 每块 FFT 帧数，取文件帧数和 4 秒帧数中较小者。按此长度分块，矩形窗，无重叠，最后不足一块则右补零 |
| bands[] | 以 low_hz、high_hz 标明区间，左闭右开，最后一段含奈奎斯特频率。边界取 0、30、120、500、2000、6000、12000 Hz 中低于奈奎斯特频率的值，再以奈奎斯特频率收尾 |
| bands[].mean_square、energy_fraction、rms_dbfs | 每段的均方值、该段能量占总能量的比例（0 到 1）、该段 RMS 的分贝值。全零文件的比例为 null，零能量段的分贝为 null |
| window_ms、rms_windows[] | 请求的窗长及各窗的 start_frame、frames、start_ms、rms、rms_dbfs。第 k 条边界取 k × window_ms × 采样率 / 1000 的最近整数帧，恰好半帧向上取整。每窗左闭右开，最后一窗只算实际样本。start_ms 由实际起始帧换算 |

频段统计保留直流。对各通道分别做正交归一化实数 FFT，按频点中心归段，单边功率中直流和偶数长度的奈奎斯特点计一次，其余计两次。跨块、跨通道累加后除以原始帧数与通道数的乘积，得到每段的 mean_square。各段均方值之和等于 `metrics.rms²`（容许浮点舍入）。各时窗同样按全部通道样本取均方根。静音窗的 rms 为 0，rms_dbfs 为 null。

频段统计覆盖整个文件，调整 RMS 窗长不会改变频段划分或能量。短文件的频率分辨率有限。比较撞击瞬间的频带分布时，用相同时间范围的音频片段分别分析。

## 6. 工程架构与职责

**建议初始栈**　Python 3.12、argparse、tomllib、dataclasses、ctypes、NumPy、soundfile、pytest。通过 pyproject.toml 的 console script 安装 ggsynth，提交锁文件。选择 Python 便于复用本次验证过的 C API 路径和数值工具。音频块运算在 Csound 或 NumPy 中执行，禁止 Python 逐采样循环。首版无需 Rust、数据库、HTTP 服务、LLM SDK 或 GPU。

```mermaid
flowchart TD
    A["Agent / Shell"] --> B["CLI 与 JSON 协议"]
    B --> C["Patch 快照与运行计划"]
    C --> D["父进程调度"]
    D --> E["一次性 Worker"]
    E --> F["libcsound 7"]
    F --> G["主输出和探针缓冲区"]
    G --> H["音频分析与临时文件"]
    H --> D
    D --> I["发布产物和结构化结果"]
    B --> J["独立 WAV 分析"]
```

```text
pyproject.toml
src/ggsynth_cli/
  cli.py                 参数解析与退出码
  protocol.py            JSON 数据类型、错误码、序列化
  patch.py               文件检查、TOML、快照和哈希
  parameters.py          通道合并、默认值、覆盖与网格
  runner.py              子进程、超时、结果验证、目录发布
  process.py             进程组、Job Object、限量日志和进程树回收
  worker.py              单次引擎生命周期
  csound7.py             唯一允许直接调用 ctypes 的模块
  render.py              块采集、裁剪和探针
  analysis.py            纯函数指标
  artifacts.py           WAV 和运行记录
  templates/             init 所需文件，随 wheel 发布
tests/
  unit/
  integration/
  cli/
  fixtures/
docs/
  patch-v1.md
  agent-quickstart.md
```

**内部数据结构**　PatchSpec 只含文件入口、展示元数据和探针。ParamSpec 保存从通道合并得到的公开参数。RenderRequest 保存任务类型、快照路径、覆盖、时长、探针与临时输出路径。RenderResult 保存摘要、诊断和受控文件清单。内部 JSON 也必须包含协议版本。没有 Node、Edge、Graph 或自定义表达式 AST。

**父子协议**　使用当前 Python 解释器的模块入口启动 Worker，以参数数组调用，不经 shell。每个任务使用私有临时目录，request.json 和 result.json 使用绝对路径，放在 Patch 工作副本之外。Worker 先写临时结果再重命名。stdout 和 stderr 单独限量收集；不得靠解析 stdout 传业务结果。父进程检查退出状态、协议版本、命令、文件类型、路径和预期帧数。失败、缺结果或崩溃时只返回诊断，清理临时目录。成功时在输出同一文件系统中以不覆盖方式发布暂存目录，禁止把半成品当作成功。并发发布同名目标只允许一个成功。

## 7. libcsound 7 适配器

### 7.1 发现和 ABI

基准为 Csound 7.0.0 双精度版。按用户显式环境变量 GGSYNTH_CSOUND_LIB 的绝对路径、系统动态库发现、平台约定目录顺序寻找。显式路径无效时直接失败。只从可信安装位置加载，禁止从 Patch 工作目录查找。Linux 参考 libcsound64.so.7.0。Windows 允许用户指定 DLL 绝对路径，按需使用 os.add_dll_directory 并保持句柄有效。插件目录使用明确安装配置，例如 OPCODE7DIR64。CLI 不自动下载二进制文件。

先对照 [7.0.0 的 csound.h](https://github.com/csound/csound/blob/7.0.0/include/csound.h) 完整声明 argtypes 和 restype，包括 void、指针、结构体字段和释放函数。先调用 csoundGetVersion 与 csoundGetSizeOfMYFLT，基准返回 7000 和 8。初始允许列表只包含已测 ABI，其他版本明确拒绝，后续逐版本增加 CI 验证。不可仅凭 DLL 文件名认定兼容。Worker 内加载库，父进程和无需引擎的命令不加载。

### 7.2 调用顺序

以下伪代码定义顺序，错误处理和资源释放必须实现。每次创建新实例，不复用上一候选的状态。

```python
cs = csoundCreate(NULL, NULL)
try:
    create_message_buffer(cs)
    for opt in ["-n", "-d", "-m0"]:
        require_success(csoundSetOption(cs, opt))
    require_success(csoundCompileOrc(cs, orc_utf8, 0))
    csoundEventString(cs, score_utf8 + b"\nf 0 61\n", 0)
    require_success(csoundStart(cs))
    audio = verify_engine_config(cs)
    params, probes = snapshot_channels(cs)
    values = validate_and_resolve(params, overrides)
    if inspecting:
        return describe(audio, params, probes)
    for name, value in values.items():
        csoundSetControlChannel(cs, name, value)
    target = duration_ms * 48
    remaining = target
    while remaining > 0:
        rc = csoundPerformKsmps(cs)
        if rc != 0:
            fail("EARLY_END" if rc > 0 else "RENDER_FAILED")
        n = min(remaining, 64)
        copy_interleaved_spout(cs, n, audio.channels)
        copy_requested_audio_channels(cs, probes, n)
        remaining -= n
    finish_metrics_and_files()
finally:
    release_message_buffer_if_created(cs)
    csoundDestroy(cs)
```

- 创建失败不对空指针调用任何 API。Csound 7 的 csoundEventString 返回 void，必须结合启动返回码和引擎错误级消息判断失败。固定上限保留日志末尾 64 KiB，逐阶段和逐块排空消息缓冲。除第 10 节实测的两种启动通知外，出现错误级消息即失败，记录 stage 和能确认的原生位置。原始 stderr 单独收集。
- 用 csoundGetSr、csoundGetKsmps、csoundGetChannels(cs, 0)、csoundGet0dBFS 读回配置。csoundListChannels 的 type 按 TYPE_MASK 和方向位分别判断。使用列表中的 hints，复制名称和数值后调用 csoundDeleteChannelList；不要在释放后继续借用指针。若改用单独的 hints API，遵循其独立释放规则。
- 主输出 csoundGetSpout 为引擎所有的交错 double 缓冲区。每次调用 perform 后立即按 [64, channels] 复制前 n 帧。csoundGetAudioChannel 的目标必须始终分配完整的 64 个 double，最后一块也一样，取回后才裁剪。禁止跨块持有引擎视图。转 float32 前后都要检查有限性。
- 同一实例只在一个线程里推进。过早结束禁止悄悄补零，正常尾块禁止多写。目标 350 ms 对应 263 次成功推进，最后一块保留 32 帧。宿主精确保证导出长度，音符边界仍遵循 Csound 的调度语义。

## 8. 运行边界与错误恢复

Patch 是可执行的原生代码。**v0.1 只接受可信本地 Patch**，包括 inspect 和 check。Worker 进程用于防止崩溃污染父进程，无法阻止文件访问、网络操作或执行外部程序。不得宣传为不可信代码沙箱。接入公开服务之前必须另做操作系统级隔离、只读挂载、禁网和资源配额。不得把关键凭据传入 Worker。限定依赖路径和环境变量，保留系统运行及 Csound 必需配置。

超时、中断和异常时结束 Worker 及其子进程。Linux 使用独立会话和进程组，Windows 使用 Job Object 或有测试覆盖的等价进程树管理。先温和终止，短暂宽限后强制结束并回收。输出总时长、探针数、输入大小和扫描点数有硬限制。它们不构成对原生代码的内存硬限制。原始日志有界排空，避免子进程因管道写满死锁。不要自动播放可能超幅的音频。

## 9. 验收测试

单元测试不得依赖音频设备。真实引擎测试需要版本锁定，CI 缺少引擎时明确标记对应任务未通过，不能仅凭模拟测试宣布完成。

| 编号 | 输入或动作 | 通过条件 |
|---|---|---|
| A01 | 空目录运行第 2 节全部命令 | 退出码均为 0，stdout 各为一个合法 JSON，无引擎日志混入 |
| A02 | init 后 inspect | freq 指数范围 110 至 1760、默认 440；level 线性默认 0.5；只显示 dry 探针 |
| A03 | 模板无覆盖 render，导出 dry | master 和探针各 16800 帧，单声道，48 kHz，FLOAT32，两个文件逐样本相同，peak 在 0.499 至 0.501 之间 |
| A04 | freq=660、level=0.25 | 对 40 至 200 ms 稳态数据离线测频，误差小于 5 Hz，峰值约 0.25，源文件不变 |
| A05 | 1、4、350、60000 ms | 分别输出 48、192、16800、2880000 帧。检测块整除和非整除两条路径 |
| A06 | freq=2000、未知 key、重复 --set、NaN、整数参数传小数 | 分别返回确定的参数错误码，不生成输出；类型或范围错误为 3，重复同名 CLI 赋值为 2 |
| A07 | 模板 level=0，随后用 --strict 重跑 | 普通模式 SILENT，所有零幅度 dB 字段 null；严格模式退出 5，无发布目录 |
| A08 | 人工构造两个反相声道、幅值 1.2 的浮点 WAV | 峰值 1.2 ± 1e-6，RMS 大于零，过峰统计正确，不因混为单声道误判静音 |
| A09 | 注入坏 ORC、缺失 include、故意提前退出、非有限信号 | 分阶段失败，有可定位诊断。非有限值检测另用模拟缓冲单测，避免依赖引擎对 NaN 的行为 |
| A10 | 两个时长 100 ms 的声音相隔 50 ms 触发，释放 40 ms，共享 80 ms 延迟 | 干声和延迟声末次有效采样约为 190 与 270 ms，容差 2 ms，延迟偏移严格 3840 帧 |
| A11 | 模板 sweep freq 5 点 | 值约为 110、220、440、880、1760，索引稳定。第 3 号候选与单独复跑的解码样本一致 |
| A12 | 复跑确定性模板、只改素材、重复输出目录 | 同环境同参数 PCM 一致；素材改变使 patch_hash 改变；已有文件完全保留 |
| A13 | Worker 模拟崩溃、超时、日志刷屏、扫描中途失败 | 父进程存活，返回有效错误 JSON，超时后无遗留进程或可见残缺目录 |
| A14 | 带空格和中文的目录、不同当前目录、Windows CRLF | 两个平台通过。相对 include 和素材引用一致，不依赖调用方 cwd |
| A15 | 机器无 Csound、显式指定不兼容 ABI | init 与 analyze 仍可运行，其他命令返回 4，禁止尝试带错误签名的渲染 |
| A16 | render 后再 analyze，加入探针前后对比 | 两次主输出指标在 1e-6 容差内一致，探针读取不改变主输出，未知探针在推进前失败 |
| A17 | 仅更改未声明 TOML 键、缺失探针通道、无 hints、双向内部总线 | 前三项给明确诊断或按通道规则拒绝，内部总线不进入可搜索参数表 |
| A18 | 连续 10 次渲染含局部 setksmps 1 的脉冲反馈测试 | 全局 64，反馈增益 0.5，相邻脉冲间距为 1 帧，前 5 个值相对幅度依次为 1、0.5、0.25、0.125、0.0625 |
| A19 | 对反相立体声、边界频点、奇偶长度、跨块并列峰值及 11025 Hz 尾窗运行详细分析 | 分频段均方值守恒，峰值取最早帧，分窗无漂移。移除 details 后响应与普通模式相同，无引擎可运行 |

## 10. 已验证事实与未验证项

2026-12-25 在 Linux x86_64 使用官方 Csound 7.0.0 双精度构建，通过 Python ctypes 运行了第 3 节模板。使用 csoundCompileOrc、启动前 csoundEventString 加 f 0 61、csoundStart、枚举通道、写默认值、按块读取主输出与探针。结果如下。

| 项目 | 观测值 |
|---|---|
| 版本与浮点宽度 | 7000、8 字节 |
| freq / level 的通道标志 | 17 / 17，hints 行为分别为 3 / 2 |
| probe.dry 的通道标志 | 34 |
| 请求帧数 / 最后一个完整块累计帧数 | 16800 / 16832 |
| 写入默认值后峰值 | 约 0.5 |
| 探针与主输出最大逐样本差值 | 0 |

独立实验证实通道 hints 不主动应用默认值，也不拒绝越界写入。之前还验证了 A10 与 A18 对应的 Csound 基础行为。上述证据仅针对底层引擎。后续 CLI、故障恢复、WAV 和平台验证见[验收记录](verification.md)。

### 10.1 M0 复核与 7.0.0 消息差异

官方 Windows x64 包的 `include/csound/csound.h` 与标签文件忽略行尾后相同。[msg_attr.h](https://github.com/csound/csound/blob/7.0.0/include/msg_attr.h) 定义类型掩码为 `0x7000`、错误为 `0x1000`。在已安装本项目和配置动态库的环境运行 `python tests/integration/messages.py` 可逐条打印消息与返回码。Windows 和 Linux x86_64 均在 start 返回 0 时用错误属性发送完整版本横幅（版本行和 commit 行）。Windows 加载官方 plugins64 时，在 compile 和 start 返回 0 时另以同一属性发送 `using callback interface`。严格按属性会导致合法模板失败。因此仅在上述阶段完整匹配这些通知，仍保留原文，非零返回码始终失败。两个发行包实测均为 7000 / 8，ABI 允许列表不放宽。见[验收记录](verification.md)。

### 10.2 通道与调度的可观测边界

在两端运行 `python -m pytest -q tests/cli/test_channels.py tests/cli/test_m2.py` 可以复核以下情况。通道结构的 behav 为枚举，dflt、min、max 为 cs_float，语义以启动后的数值为准。

- `chn_k "knob", 1, 1, 0.5, 0, 2` 的整数默认值在枚举时已为 0。CLI 收到 `--set knob=0.5` 仍报 PARAM_TYPE（3）。无 hints 或列表中上下界相等报 CHANNEL_INVALID（3）。
- `chn_k "knob", 1, 2, 10, 0, 1` 以及 `chn_k "knob", 1, 3, 0.5, 0, 1` 在 csoundStart 已返回 -1，报 START_FAILED（4），保留原生错误。
- `i 23 0 0.1` 引用不存在的乐器时，首块返回 0 仍有错误级消息，报 RENDER_FAILED（5）。实际提前结束使用乐器内 `exitnow` 测试，首块返回正数，报 EARLY_END（5）。不得依赖不受支持的 Score 语句 `e` 一定导致提前结束。

### 10.3 Windows 音频文件名与 ABI 反例

在官方 Windows x64 版，安装包提供 `bin/csound7_64.dll`、`plugins64` 和 `include/csound`。随包 `csound.h` 的 csoundCompileOrc 参数为 `const char *str`，[7.0.0 filesys.c](https://github.com/csound/csound/blob/7.0.0/Engine/filesys.c) 的普通文件路径在 Windows 上用 CP_UTF8 转宽字符，音频文件描述符分支调用窄字符 open。用 `python tests/integration/unicode_asset.py` 直接绑定 libcsound，不经过 CLI 临时副本，可复现 Windows CP936 下 `input.wav` 峰值 0.25，内容相同的 `音符.wav` 在首块报 diskin2 INIT ERROR（rc=0，脚本退出 1）。仅设置 Python 的 LC_CTYPE 为 UTF-8 未解决。Linux 上两者均为 0.25。

运行 `python -m pytest -q tests/cli/test_paths.py -k a14` 验证 CLI。Windows Worker 为 `assets/` 中非 ASCII 路径按系统代码页解读 UTF-8 字节得到临时别名，只在名称不同时建立副本内硬链接。别名和原名指向同一份私有文件，不改写 Orchestra、Score 或原始素材，不依赖调用目录。两端现均能读取上述文件及含中文的 UDO。Windows 该兼容方式需要临时文件系统支持硬链接，其他系统代码页尚未逐一验证。

对照官方 Windows [6.18.1 头文件](https://github.com/csound/csound/blob/6.18.1/include/csound.h) 的单参数 csoundCreate 与 [7.0.0 头文件](https://github.com/csound/csound/blob/7.0.0/include/csound.h) 的双参数版本。将 GGSYNTH_CSOUND_LIB 指向 6 版动态库，运行 `ggsynth inspect examples/ping --json`。Windows 6.18.1 返回 6181 / 8，Linux 6.17.0 返回 6170 / 8，均在绑定渲染 API 前以 ABI_UNSUPPORTED（4）拒绝。只保留 7000 / 8。

## 11. Codex 实施顺序

| 里程碑 | 实现 | 合入条件 |
|---|---|---|
| M0 引擎打通 | 固定依赖，最小 C API 绑定、模板、内存读取、资源释放 | 独立真实引擎测试复现第 10 节，可重复运行 |
| M1 最小可用闭环 | init、inspect、render、运行记录、一次性 Worker、基本分析 | A01 中对应命令和 A02 至 A06、A15、A16 通过 |
| M2 可诊断性 | check、analyze、严格模式、故障恢复、生命周期和探针测试 | A07 至 A10、A13、A17、A18 通过 |
| M3 参数扫描与发布 | sweep、快照哈希、Windows 适配、文档和打包 | A01 至 A18 全部通过，记录平台和版本 |

每阶段提交可运行实现和测试。先闭合模板路径，再抽取复用函数。不要为未来后端创建通用编译框架。最终交付仓库须含安装说明、锁文件、wheel 构建方法、原生依赖与许可说明、三种示例（模板、带共享尾音的双声部、局部反馈）、CLI JSON 样例和 Agent 快速指南。以干净环境安装 wheel 后运行第 2 节作为最终验收。不得将引擎二进制、用户生成结果和大体积 WAV 纳入源码仓库。

### 可直接交给 Codex 的启动指令

> 依此文件实现 ggsynth v0.1。先读第 3、7、9、10 节，完成 M0 的真实引擎测试，再按 M1 至 M3 交付六条命令。保留原生 Csound，所有 DSP 都由 libcsound 执行。每阶段运行相应测试并记录失败原因。遇到平台或版本差异时，以实际头文件和最小复现为证据修正版本约束，更新本文及测试；不得静默改变接口。最终报告已通过、未通过和未验证的条目，以及可直接复制运行的命令。

## 12. 实现依据

- [Csound 7.0.0 发布与构建](https://github.com/csound/csound/releases/tag/7.0.0)
- [固定版本的 C API 头文件](https://github.com/csound/csound/blob/7.0.0/include/csound.h)
- [通道声明和参数提示](https://csound.com/manual/opcodes/chn/)
- [总线累加 chnmix](https://csound.com/manual/opcodes/chnmix/)
- [带 Release 的包络 linsegr](https://csound.com/manual/opcodes/linsegr/)
- [局部控制块 setksmps 的限制](https://csound.com/manual/opcodes/setksmps/)

API 签名与结构布局以实际锁定版本的头文件为准。旧版 Csound 6 示例仅作概念参考。
