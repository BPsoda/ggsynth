# v0.1 验收记录

测试环境为 Windows x64 Python 3.12.2 与 WSL2 Ubuntu 22.04.4 x86_64 Python 3.12.16。使用同一份 uv.lock、官方 [Csound 7.0.0](https://github.com/csound/csound/releases/tag/7.0.0) 双精度包和随附插件。两份 ZIP 均按发行页 SHA-256 核验。

| 平台 | 文件 | SHA-256 |
|---|---|---|
| Windows | csound-windows-7.0.0.zip | ec90bd6e4d4374158c442712763ab7e43c260c8c610869b7c6c0e5aeedc4f3b0 |
| Linux | csound-linux-minimal-x86_64-7.0.0.zip | f74e897cbd1f266d85aaa0dc9d331dfb8fe4b976d8724b44aefe7eb5f4f6a43f |

## M0

`python -m pytest -q tests/integration/test_m0.py` 每端 2 项通过，重复创建、释放实例。首次 Windows compile 和 Linux start 误报失败。最小复现和修正见[规范 §10.1](Synth-CLI-MVP.md#101-m0-复核与-700-消息差异)。复测版本和样本宽度 7000 / 8，标志 17、17、34，hints 3、2。默认值须显式写入，写 2000 未被引擎夹紧。263 个块产生 16832 帧，取前 16800 帧，峰值 0.5 ± 0.001，主输出与干声逐样本完全相同。

## M1

两端各运行 `python -m pytest -q`，142 项通过。随后加入一项超长 TOML 整数回归，两端复跑 `python -m pytest -q tests/unit`。CLI 的 16 项测试覆盖 A01 已有命令、A02–A06、A15 的缺库与符号拒绝、A16。A05 实际导出最长 60 秒并读取 WAV 头。M1 为复读指标提前接入 analyze。缺符号使用系统动态库，错误版本和精度使用只提供两项 ABI 查询的替身。

集成首轮未失败。独立探测发现 libsndfile 会把少 16 字节的 2048 帧 FLOAT 文件视为 2044 帧，现先核对 RIFF 声明长度。Python 3.12 的 tomllib 对 5000 位整数抛出普通 ValueError，已归入 MANIFEST_INVALID。进程测试用真实子进程模拟超时、中断、崩溃和双流刷屏，扫描中途失败留待 M3。
