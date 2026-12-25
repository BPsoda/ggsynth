# 更新记录

## 0.1.1

- `analyze --detailed` 可查看频段能量、峰值时刻和分窗 RMS。`--window-ms` 指定窗长。原有 JSON 与退出码保持兼容。
- 新增激光、系统提示、重物落地三份可编辑的 Csound Patch、可试听文档站与可独立安装的 ggsynth skill。
- 增加 Windows 与 Linux 的真实引擎测试流程、GitHub Pages 部署和按标签发布的 wheel、源码包、示例、skill 和 SHA-256 校验清单。
- 原创部分采用 MIT 许可证。Csound 单独安装，保留其 LGPL 许可。

## 0.1.0

- 提供 init、inspect、check、render、analyze、sweep 六条命令、原生 Csound 7.0.0 双精度适配、单声道探针、JSON v1 和可复现的运行记录。
