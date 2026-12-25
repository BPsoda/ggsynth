# v0.1 验收记录

测试环境为 Windows x64 Python 3.12.2 与 WSL2 Ubuntu 22.04.4 x86_64 Python 3.12.16。使用同一份 uv.lock、官方 [Csound 7.0.0](https://github.com/csound/csound/releases/tag/7.0.0) 双精度包和随附插件。两份 ZIP 均按发行页 SHA-256 核验。

| 平台 | 文件 | SHA-256 |
|---|---|---|
| Windows | csound-windows-7.0.0.zip | ec90bd6e4d4374158c442712763ab7e43c260c8c610869b7c6c0e5aeedc4f3b0 |
| Linux | csound-linux-minimal-x86_64-7.0.0.zip | f74e897cbd1f266d85aaa0dc9d331dfb8fe4b976d8724b44aefe7eb5f4f6a43f |

## M0

`python -m pytest -q tests/integration/test_m0.py` 每端 2 项通过，重复创建、释放实例。首次 Windows compile 和 Linux start 误报失败。最小复现和修正见[规范 §10.1](Synth-CLI-MVP.md#101-m0-复核与-700-消息差异)。复测版本和样本宽度 7000 / 8，标志 17、17、34，hints 3、2。默认值须显式写入，写 2000 未被引擎夹紧。263 个块产生 16832 帧，取前 16800 帧，峰值 0.5 ± 0.001，主输出与干声逐样本完全相同。
