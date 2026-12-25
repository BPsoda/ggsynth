# Patch v1 编写指南

运行 `ggsynth init ping` 得到一份能直接渲染的[模板](../examples/ping)。目录名以英文字母开头，后接字母、数字或下划线，最多 48 个字符。父目录可含空格和中文。编辑 UTF-8 文本时可使用 LF 或 CRLF。

| 文件 | 作者在这里定义的内容 |
|---|---|
| `patch.toml` | 整数 `schema_version = 1`、`name`、整数 `duration_ms`（1 到 60000），可选参数说明和探针映射 |
| `main.orc` | `sr=48000`、`ksmps=64`、`nchnls=1` 或 `2`、`0dbfs=1`，全局通道、乐器和效果 |
| `events.sco` | 按原生秒数编排单段 i 和 f 事件 |
| `modules/` 与 `assets/` | 可选本地模块和素材，用相对路径引用 |

## 新增参数

在 `main.orc` 的全局区声明输入控制通道，在乐器内读取它。

```csound
chn_k "cutoff", 1, 3, 1200, 100, 10000
```

例如在现有乐器中用 `kCutoff chnget "cutoff"` 读取，再将它接到原生滤波器上。声明中第一个 1 表示单向输入，随后 3 表示指数刻度，最后三项依次为默认值、最小值、最大值。刻度 1 为整数，2 为线性。使用有限数、非空范围和区间内的默认值。指数下界必须为正。整数 hints 直接写整值，7.0.0 可能在枚举前转换字面量。

可以在 `patch.toml` 加展示信息。参数不用在 TOML 里重复列全，禁止写默认值、范围和刻度。

```toml
[parameters.cutoff]
unit = "Hz"
description = "Filter cutoff"
searchable = true
```

所有全局单向控制输入都将公开。宿主在启动后、第一块前写入默认值或命令行值。全局初始化不要提前读这些值，乐器不要回写公开输入。内部总线可使用双向通道。

## 导出探针和尾音

在全局区声明 `chn_a "probe.wet", 2`。在 TOML 的 `[probes]` 表中加入 `wet = "probe.wet"`。只会导出 `--probe wet` 指定的探针，最多声明 8 个。所有公开名称遵守与 Patch 名相同的规则，同类名称忽略大小写也须唯一，引用区分大小写。

参照[双声部示例](../examples/echo/main.orc)，各声部用 `chnmix` 汇入总线，排序靠后的乐器统一取值、处理、写探针并 `chnclear`。该乐器必须覆盖释放与延迟尾音，每块有唯一写入者，无声时显式写零。局部反馈参照[反馈 UDO](../examples/feedback/main.orc)，`setksmps 1` 只作用于局部计算。

宿主追加 `f 0 61` 并在目标帧数处截取。它不会延长音符。不要写 e、s、t、重复段或改变时间基准的语句。`TAIL_ACTIVE` 表示最后 20 ms 仍有信号，可先增加 `--duration-ms` 并检查效果乐器时长。

## 文件与信任

只使用可信 Patch。模块用 `#include "modules/drive.udo"`，音频文件可用 `diskin2 "assets/input.wav", 1`。Worker 的当前目录是一次性副本。Windows 窄字符文件读取兼容处理仅限 `assets/` 内，命中时 `asset_aliases` 给出映射，详见[规范第 10 节](Synth-CLI-MVP.md)。跨机器互换优先使用 ASCII 素材文件名。

源目录最多 1024 个普通文件、共 256 MiB。禁止设备名、链接、目录联接和外部路径。宿主检查目录及常见字面量路径，不解析动态路径和 Score。输出目录在源目录外，已有目录或文件都不会被覆盖。固定所有随机源才能期望在相同环境中逐样本复跑。
