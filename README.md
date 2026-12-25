# <img src="skills/ggsynth/assets/ggsynth.png" width="36" height="36" alt=""> ggsynth 0.1.1

[安装与快速使用](#安装) · [试听文档站](#文档站与-agent-skill) · [Agent skill](skills/ggsynth/SKILL.md) · [发布指南](docs/releasing.md) · [版本记录](CHANGELOG.md) · [MIT](LICENSE)

用原生 Csound Orchestra 和 Score 设计短音效。`ggsynth` 提供六条离线命令，负责参数检查、精确帧数导出、信号测量和一维扫描。乐器、事件调度、音频处理和反馈全部交给 libcsound。无需声卡或网络服务。

**只运行可信本地 Patch。** `inspect` 也会执行原生初始化代码。Worker 具有进程和超时隔离，仍可访问本机文件、联网或启动程序。工具不会自动播放音频，浮点输出允许超过满幅。

## 安装

已测试 Python 3.12、Windows x64 和 Linux x86_64。普通用户可在 GitHub Releases 下载 wheel，在下载目录的 Python 3.12 虚拟环境运行 `python -m pip install ./ggsynth_cli-0.1.1-py3-none-any.whl`。从源码开发则在仓库根目录使用 [uv](https://docs.astral.sh/uv/) 安装锁定的 Python 依赖。

```sh
uv sync --locked --python 3.12
uv run --locked ggsynth --version
```

也可以在 Python 3.12 虚拟环境运行 `python -m pip install .`。下文假设已激活环境，或在命令前加 `uv run --locked`。Windows PowerShell 可直接把 `.venv\Scripts` 加入当前会话的 PATH。

```powershell
$env:Path = "$PWD\.venv\Scripts;$env:Path"
```

Linux 使用 `source .venv/bin/activate`。`init` 和 `analyze` 可独立运行。其余命令需要用户安装 [Csound 7.0.0 双精度版](https://github.com/csound/csound/releases/tag/7.0.0)，引擎不随 wheel 分发。按实际安装位置设置环境变量，路径须为绝对路径且位于 Patch 外。

**Windows PowerShell**，以下使用官方 x64 安装器的默认目录。

```powershell
$env:GGSYNTH_CSOUND_LIB = "$env:ProgramFiles\Csound7\bin\csound7_64.dll"
$env:OPCODE7DIR64 = "$env:ProgramFiles\Csound7\plugins64"
```

**Linux Bash**，以下假定官方 minimal ZIP 已解压到主目录。

```bash
CSOUND_HOME="$HOME/csound-linux-minimal-x86_64-7.0.0"
export GGSYNTH_CSOUND_LIB="$CSOUND_HOME/libcsound64.so.7.0"
export OPCODE7DIR64="$CSOUND_HOME/plugins"
```

若未指定库，程序按系统发现结果和常见安装位置查找。显式路径出错时直接失败。仅允许实测版本号 7000 且样本宽度 8 字节，实际 ABI 检查先于实例创建。Linux 发布依赖支持 `renameat2(RENAME_NOREPLACE)` 的 libc 和文件系统。

## 快速使用

从仓库根目录运行以下示例。每次使用新的输出目录。

```sh
ggsynth init ping --json
ggsynth inspect ping --json
ggsynth check ping --json
ggsynth render ping --set freq=660 --probe dry -o take-01 --json
ggsynth analyze take-01/master.wav --json
ggsynth sweep ping --vary freq --steps 5 --set level=0.4 -o trials --json
ggsynth render ping --set freq=880 --set level=0.4 -o chosen --json
```

`take-01` 含 16800 帧的 `master.wav`、同长度 `probe.dry.wav` 和 `run.json`。扫描结果在 `trials/sweep.json`，索引 3 的 880 Hz 候选在 `trials/003`。省略 `--json` 可读摘要，用 `ggsynth render --help` 查看参数。

用 `ggsynth analyze take-01/master.wav --detailed` 查看峰值出现的时刻、各频段的能量占比和每 20 ms 的 RMS。改用 `--window-ms 100 --json` 可按 100 ms 分段读取 `data.details`。不带这两个选项时，JSON 与 0.1.0 相同。详见[分析定义](docs/Synth-CLI-MVP.md#51-详细分析)。

| 示例 | 运行方式 | 观察点 |
|---|---|---|
| [短音模板](examples/ping) | `ggsynth check examples/ping` | 指数频率和线性音量 |
| [双声部共享延迟](examples/echo) | `ggsynth render examples/echo --probe dry --probe wet -o echo-take` | 40 ms 释放，延迟 3840 帧 |
| [局部单样本反馈](examples/feedback) | `ggsynth render examples/feedback --set gain=0.5 -o feedback-take` | 全局块长 64，UDO 内块长 1 |
| [激光发射](examples/laser) | `ggsynth render examples/laser --set pitch=1490 -o laser-take` | 放电、掠过与反射 |
| [系统提示](examples/notice) | `ggsynth render examples/notice --set glint=0.6 -o notice-take` | 玻璃泛音和起音 |
| [重物落地](examples/impact) | `ggsynth render examples/impact --probe dry --probe wet -o impact-take` | 首次触地、地板共振与回响 |

## 文档站与 Agent skill

文档站可试听三个完整音效、下载 WAV 和源 Patch，按系统复制安装命令，查阅六条命令及诊断示例。配置好 Csound 后在仓库根目录运行以下命令，打开 `build/site/index.html` 即可。请使用新的构建目录。

```sh
uv run --locked python tools/package_release.py --out build/release
uv run --locked python tools/build_site.py --release build/release --out build/site
```

推荐给 Codex 使用 [ggsynth skill](skills/ggsynth/SKILL.md)。将发布包 `ggsynth-skill.zip` 中的 `ggsynth/` 文件夹解压到 `~/.agents/skills/`，也可以把仓库的 `skills/ggsynth` 整个复制到目标项目的 `.agents/skills/`。已有同名目录时先核对版本。确认 agent 进程能找到 CLI 和引擎。试着发送以下请求。

> 用 $ggsynth 做一声玻璃质感的确认提示音，比较三个起音版本，保留最清脆的一版。交付 WAV、可复现的 Patch 和参数，说明依据。

主分支与 PR 自动构建并测试。启用 Pages、打版本标签发布到 GitHub Releases 的步骤见[发布指南](docs/releasing.md)。

## 测试和打包

配置引擎后执行。缺引擎将使集成测试失败。独立单测用 `uv run --locked python -m pytest -q tests/unit`。Windows 与 WSL 并用时应分别设置独立的 `UV_PROJECT_ENVIRONMENT`。

```sh
uv run --locked python -m pytest -q
uv run --locked ruff check src tests tools
uv build --wheel
uv venv --python 3.12 .venv-wheel
```

在全新虚拟环境验证 wheel。以下测试逐行执行[规范第 2 节](docs/Synth-CLI-MVP.md)的七条命令，工作目录为空，且会比较 WAV 解码样本。每次使用全新环境目录。

```powershell
uv pip install --python .venv-wheel\Scripts\python.exe dist/ggsynth_cli-0.1.1-py3-none-any.whl pytest==8.4.2
.\.venv-wheel\Scripts\python.exe -m pytest -q tests/cli/test_m3.py -k quickstart
```

```bash
uv pip install --python .venv-wheel/bin/python dist/ggsynth_cli-0.1.1-py3-none-any.whl pytest==8.4.2
.venv-wheel/bin/python -m pytest -q tests/cli/test_m3.py -k quickstart
```

## 依赖与许可

项目原创代码、示例、文档和 skill 使用 [MIT 许可证](LICENSE)。[Csound Library](https://github.com/csound/csound/blob/7.0.0/include/csound.h) 及其使用受 [LGPL 2.1](licenses/LGPL-2.1.txt) 或后续版本约束。运行时通过 `ctypes` 加载独立安装的、可替换的兼容动态库。发布物不捆绑引擎或插件。第三方依赖保留其各自许可，详见 [NOTICE](NOTICE.md)。

[Patch 编写](docs/patch-v1.md) · [Agent 快速指南和 JSON](docs/agent-quickstart.md) · [实现规范](docs/Synth-CLI-MVP.md) · [平台差异与验收记录](docs/verification.md)
