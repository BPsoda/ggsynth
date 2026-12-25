# Agent 快速指南

按 [README](../README.md) 配置引擎。先确认 Patch 来源可信，再运行 `inspect` 或 `check`。给每次调用加 `--json`，单独捕获 stdout、stderr 和进程退出码。只解析 stdout 的一个 UTF-8 对象。

1. `ggsynth init ping --json` 创建目录。`ggsynth inspect ping --json` 返回原生参数表、探针、预计帧数、引擎版本和 `patch_hash`。按参数名精确匹配。
2. 改声音结构时直接编辑 Orchestra 与 Score，执行 `ggsynth check ping --json`。只调参数时用 `--set freq=660`。不要把 Hz 或 dB 写入数值。
3. `ggsynth render ping --set freq=660 --probe dry -o take --json` 导出音频。`ggsynth analyze take/master.wav --json` 复核指标。读 WAV 头可核对帧数和通道数。
4. `ggsynth sweep ping --vary freq --steps 5 --set level=0.4 -o trials --json` 按索引生成候选。只扫一个允许搜索的参数，2 到 32 点。查看各项 `metrics` 和 `warnings`。保留 `trials/sweep.json`、候选 `run.json` 和源目录。
5. `ggsynth render ping --set freq=880 --set level=0.4 -o chosen --json` 复跑索引 3 的候选。通用复跑应从候选的 `resolved_params` 生成各 `--set` 并使用原来的 `duration_ms`。校验 Patch 哈希、引擎、插件配置和解码 PCM。WAV 元数据可能变化。

## 比较音效版本

用 `ggsynth analyze take/master.wav --detailed --json` 读取 `data.details`。默认 20 ms 一窗，改用 `--window-ms 200` 可比较较长的撞击和衰减阶段。不需要加载 Csound。旧的 `data.metrics` 在两种模式下相同。

- 按 `low_hz` 和 `high_hz` 精确选择 `bands` 中的频段。检查重量感时同时比较 30–120 Hz 的 `rms_dbfs` 和 `energy_fraction`，避免将其他频段变响误读成低频变弱。
- `peak_time_ms` 标记单个样本峰值。按 `rms` 找出 `rms_windows` 中最强的时间窗，结合 `start_ms` 和 Score 对齐事件。峰值与最强时间窗可能落在不同位置。
- 分频段能量覆盖整段 WAV。若要进一步判断变化发生在哪个处理环节，可分别分析同一轮渲染的干声、湿声探针，再只改一个参数或处理步骤做对照。全零时峰值位置、能量比例和分贝读数均为 null。

## 读取结果

以下是模板默认 `inspect` 的完整成功示例，哈希对应仓库中 LF 格式的三个文件。

```json
{
  "schema_version": 1,
  "command": "inspect",
  "ok": true,
  "data": {
    "name": "ping",
    "patch_hash": "af06ec779ed2df13d5ed184a0358b69b1d26e98fbbd63cc45405cd30c2af4802",
    "engine": {"version": 7000, "sample_bytes": 8},
    "duration_ms": 350,
    "audio": {"sample_rate": 48000, "channels": 1, "ksmps": 64, "zero_dbfs": 1, "frames": 16800},
    "parameters": {
      "freq": {"kind": "exponential", "default": 440, "min": 110, "max": 1760, "unit": "Hz", "description": "Oscillator frequency", "searchable": true},
      "level": {"kind": "linear", "default": 0.5, "min": 0, "max": 1, "unit": "linear", "description": "Peak amplitude before output", "searchable": true}
    },
    "probes": {"dry": "probe.dry"}
  },
  "warnings": [],
  "errors": []
}
```

`ggsynth render ping --set freq=2000 -o bad --json` 返回 3，输出目录不会发布。

```json
{
  "schema_version": 1,
  "command": "render",
  "ok": false,
  "data": null,
  "warnings": [],
  "errors": [{
    "code": "PARAM_RANGE",
    "stage": "parameters",
    "message": "freq must be between 110.0 and 1760.0 Hz",
    "context": {"name": "freq", "actual": 2000, "min": 110, "max": 1760}
  }]
}
```

| 退出码 | 应对方式 |
|---|---|
| 0 | 检查警告。静音的 dB 与无能量的频谱质心用 null 表示 |
| 2 | 修正调用或换一个新目录，不删除已有结果 |
| 3 | 根据 `code` 和 `context` 修正源文件、参数或输入音频 |
| 4 | 确认动态库、精度与配置，按 `stage` 和 `native_log` 定位编译或启动错误 |
| 5 | 查看提前结束、非有限样本位置或严格模式警告 |
| 6 | 检查超时、进程崩溃、资源和文件系统。`--timeout-s` 为每个 Worker 独立计时，默认 30 秒 |
| 70 | 保留最小 Patch、调用和诊断以便复现宿主错误 |

`--strict` 适用于 check、render、sweep，把主输出质量警告升级为失败。扫描失败时在 `errors[0].context` 查找 `index` 和 `value`，整个批次都不会发布。`check` 的成功进度在 `data.checks`，失败进度在 `errors[0].context.checks`。
