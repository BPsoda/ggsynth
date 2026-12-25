---
name: ggsynth
description: 用 ggsynth CLI 设计、迭代和诊断原生 Csound 短音效，或分析已有 WAV。Use when the user requests ggsynth or works with its patches to synthesize one-shot sound effects, sweep parameters, compare renders, or diagnose WAV audio.
---

# ggsynth 短音效

按用户语言回复。制作音效时用 Csound Orchestra 和 Score 实现声音与处理，用 ggsynth 离线渲染。只分析现有 WAV 时直接运行 `analyze`。

## 找到可用的命令

- 优先用用户指定的程序或环境。查 `Get-Command ggsynth` 或 `command -v ggsynth`，再查项目的 `.venv/Scripts/ggsynth.exe` 或 `.venv/bin/ggsynth`。在 ggsynth 源码项目中也可用 `uv run --locked ggsynth`。运行 `ggsynth --version` 和相应子命令的 `--help`。下文按 0.1.1 编写，0.1.0 缺少详细分析。
- 此 skill 不含程序或引擎。若未安装，可在 Python 3.12 虚拟环境用 `python -m pip install 路径/ggsynth_cli-0.1.1-py3-none-any.whl` 安装可信本地包。缺少依赖时说明具体缺项，继续可做的编写或分析。
- `init`、`analyze` 无需引擎。其他命令需要 **Csound 7.0.0 双精度版**。若自动发现失败，核实 `GGSYNTH_CSOUND_LIB` 指向动态库文件，`OPCODE7DIR64` 指向插件目录，均用 Patch 外的绝对路径。显式错误路径会阻止自动发现。
- 只运行来源可信的 Patch。`inspect` 也会执行原生初始化代码，Worker 仍可读写文件和联网。遇到未知来源先静态查看文本。

## 编写与迭代

以下示例使用 `init` 自带参数和探针。已有 Patch 跳过初始化，按 `inspect` 的 `data.parameters` 和 `data.probes` 替换名称。每个输出目录都要在 Patch 外且尚不存在。遇到 `OUTPUT_EXISTS` 就换新目录，保留旧结果。

```sh
ggsynth init ping --json
ggsynth inspect ping --json
ggsynth check ping --json
ggsynth sweep ping --vary freq --steps 5 --set level=0.4 -o grid01 --json
ggsynth render ping --set freq=880 --set level=0.4 --probe dry --strict -o take01 --json
ggsynth analyze take01/master.wav --detailed --json
```

- 先把听感目标拆成可调整的声音事件。例如重物可分成下坠气流、触地瞬态、地板共振和远处反射。改变材质、包络或相对时序来修正辨识度。随机源固定种子，结构改动保留独立版本。
- `patch.toml` 指定 `schema_version = 1`、`name` 和整数 `duration_ms`（1–60000）。Patch 和公开名以英文字母开头，后接字母、数字或下划线，最长 48 字符。`main.orc` 保持 `sr=48000`、`ksmps=64`、`0dbfs=1`、`nchnls=1` 或 `2`。`events.sco` 用秒编排单段 i、f 事件，不写 e、s、t。
- 参数在全局声明，如 `chn_k "cutoff", 1, 3, 1200, 100, 10000`。刻度 1、2、3 分别为整数、线性、指数，随后是默认值、上下界。在乐器内用 `kCutoff chnget "cutoff"` 读取。TOML 的 `[parameters.cutoff]` 只放 `unit`、`description`、`searchable` 等展示与搜索信息。
- 分离直达声和效果声时，在全局声明 `chn_a "probe.wet", 2`，在 TOML 的 `[probes]` 下映射 `wet = "probe.wet"`。各声部用 `chnmix` 汇入总线，由排序靠后的混音乐器每块读取、处理、用 `chnset aWet, "probe.wet"` 写单声道探针并 `chnclear` 清总线。该乐器需覆盖尾音。用 `render --probe dry --probe wet` 导出已声明的探针。
- 改结构后先 `check`。只调值时用 `--set 名称=数字`，不带单位。`sweep` 一次只扫一个 `searchable` 参数（2–32 点）。要扫第二维就循环固定另一个 `--set` 并换输出目录。按 `sweep.json` 找候选，用候选 `run.json` 的 `resolved_params` 和 `duration_ms` 复跑。

## 看懂结果并验证判断

分别捕获退出码、stderr 和 stdout。只把 stdout 当作一个 UTF-8 JSON 对象解析。检查 `ok`、`warnings` 与 `errors[].code/stage/context`，编译失败查 `native_log`。定稿用 `check` 或 `render --strict` 复核主输出。浮点 WAV 允许超幅，检查 `data.metrics.over_full_scale_samples`。遇到 `TAIL_ACTIVE` 检查末 20 ms、释放和效果乐器时长，单独增大 `--duration-ms` 不会延长音符。

- `analyze WAV --detailed --json` 在 `data.details` 返回整段 `bands`、峰值时刻 `peak_time_ms` 和默认 20 ms 的全频 `rms_windows`。换用 `--window-ms 200` 也开启详细分析。按 `rms` 找最强窗，用 `start_ms` 对齐事件。单样本峰值和最强窗可能不同。静音时部分字段为 `null`。
- 例如排查撞击变轻，按 `low_hz=30`、`high_hz=120` 定位频段，同时看 `rms_dbfs` 和 `energy_fraction`（乘 100 得百分比）。占比变小也可能是其他频段变响。窗长只影响全频 RMS。要比较特定时段的频段能量，分别分析同一时段的等长片段。
- 比较同轮 `probe.dry.wav`、`probe.wet.wav` 和 `master.wav`，再固定声源、事件和增益，只改一个可疑处理做对照。避免把多处修改的差异归因于单个参数。
- 核验同环境复跑时比较解码后的 PCM 样本。WAV 头的时间戳可能变化，整文件哈希用于核对归档文件的完整性。
- 有可用的音频感知工具时试听并对比候选，说明听到的差别与取舍。未能试听就明确说明，只报告测量与推断。不要擅自通过扬声器播放。交付选中的 WAV、可复跑 Patch 和 `run.json`，按需求附分析或候选。
