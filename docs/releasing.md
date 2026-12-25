# ggsynth 发布指南

以下操作在 Git 工作副本中执行。`.github/workflows/ci.yml` 对 PR、`main` 推送和 `v*` 标签推送运行构建与测试。**只有推送匹配版本的标签才会发布到 GitHub Releases。** Pages 单独启用。流程不向 PyPI 上传。

## 首次连接 GitHub

运行 `git remote -v` 检查远端。若尚无远端，按 [GitHub 导入指南](https://docs.github.com/en/migrations/importing-source-code/using-the-command-line-to-import-source-code/adding-locally-hosted-code-to-github) 建空仓库，保留本地已有的 README 和许可证。确认要公开的文件都已提交到 `main`，替换仓库地址后执行。

```sh
git remote add origin https://github.com/OWNER/REPO.git
git push -u origin main
```

将 `main` 设为默认分支，确认 Actions 可运行。建议用[仓库规则集](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/creating-rulesets-for-a-repository) 要求合并前通过构建及两端测试，限制 `v*` 标签的创建者，禁止移动或删除发布标签。CI 会执行原生 Patch，审核外部贡献时请保留托管运行器和只读测试权限。

## 版本与本地预演

同步 [pyproject.toml](../pyproject.toml) 的 `project.version` 与 [包入口](../src/ggsynth_cli/__init__.py) 的 `__version__`，运行 `uv lock`，更新 [CHANGELOG](../CHANGELOG.md) 和 README 中的版本及文件名。以下用 `0.1.1` 示范，发布其他版本时同步替换。[打包脚本](../tools/package_release.py) 要求标签精确等于 `v` 加项目版本。

在新的工作副本根目录运行。使用项目虚拟环境之外的 [uv 0.14.0](https://docs.astral.sh/uv/getting-started/installation/)，保证 `build/release` 和 `build/site` 均不存在。若尚未按 [安装说明](../README.md#安装) 配置 [Csound 7.0.0 双精度版](https://github.com/csound/csound/releases/tag/7.0.0)，可在当前终端按平台选一段执行。脚本从上游下载、核对 SHA-256 并解压到新目录。

**Linux x86_64，Bash**

```bash
vars=$(bash .github/scripts/csound-linux.sh "$(mktemp -d)/csound") && eval "$vars"
```

**Windows x64，PowerShell 7.2+**

```powershell
./.github/scripts/csound-windows.ps1 (Join-Path $env:TEMP ([guid]::NewGuid().ToString()))
```

两端均可逐行运行以下命令。有失败时先排查，再继续。安装 wheel 后保持 `--no-sync`，确保测试期间使用刚构建的包。

```sh
uv sync --locked --no-install-project --python 3.12
uv run --no-sync ruff check src tests tools
uv run --no-sync ruff format --check src tests tools
uv run --no-sync python tools/package_release.py --out build/release --tag v0.1.1
uv pip install --no-deps ./build/release/ggsynth_cli-0.1.1-py3-none-any.whl
uv pip check
uv run --no-sync ggsynth --version
uv run --no-sync python -I -m pytest -q tests/integration/test_m0.py
uv run --no-sync python -I -m pytest -q --tb=short
uv run --no-sync python -I tools/build_site.py --release build/release --out build/site
```

打开 `build/site/index.html` 核对试听和下载。CI 在 Ubuntu 构建一次，将 `build/release` 作为 `release` 构件上传。Ubuntu 24.04 与 Windows 2025 校验同一批文件、安装同一个 wheel，先用 M0 验证真实引擎返回 `7000 / 8`，再跑全套测试。缺引擎会导致任务失败。Linux 还会渲染三个试听音效并校验站点。

| 发布文件 | 用途 |
|---|---|
| `ggsynth_cli-0.1.1-py3-none-any.whl` | Python 安装包 |
| `ggsynth_cli-0.1.1.tar.gz` | 源码与文档 |
| `ggsynth-examples.zip` | 六份原生 Patch |
| `ggsynth-skill.zip` | Agent skill |
| `SHA256SUMS` | 上面四个文件的 SHA-256 |

下载全部五个文件后，在同一目录用 Bash 或 Git Bash 运行 `sha256sum --check SHA256SUMS`。引擎和试听 WAV 不随这四个包分发。

WSL 下可把静态站写入 Windows 挂载盘。建站脚本先在系统临时目录渲染，再把 WAV 复制进站点。请让 `TMPDIR` 指向 Linux 原生文件系统。实测相同的 `renameat2(..., RENAME_NOREPLACE)` 目录操作在 ext4 的 `/tmp` 成功，在本机 9p 的 `/mnt/c` 返回 EINVAL（22）。直接调用 CLI 的 render 或 sweep 时也请将输出放在支持此操作的目录。

## 部署 Pages

在仓库 **Settings → Pages → Build and deployment → Source** 选择 [GitHub Actions](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site)。只有 `main` 的两端测试都成功后才可部署，PR 与标签不会更新站点。

- **自动部署**　在 Settings → Secrets and variables → Actions → Variables 添加[仓库变量](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-variables) `DEPLOY_PAGES`，值填 `true`。下一次 `main` 推送或手动运行即生效。
- **仅手动部署**　移除该变量或设为 `false`。在 Actions → CI, Pages and releases → [Run workflow](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow) 选择 `main`，勾选 `deploy_pages`。若变量仍为 `true`，取消勾选也会部署。

部署任务使用 `github-pages` 环境，需 `pages: write` 和 `id-token: write`。如有环境审批，批准后从任务摘要打开站点。

## 发布与重试

合入版本变更后，先执行 `git fetch origin --tags` 和 `git log -1 --oneline origin/main`，核对提交与通过 CI 的 SHA 一致。确认版本尚未发布，再创建并只推送这一个标签。

```sh
git tag -a v0.1.1 origin/main -m "ggsynth 0.1.1" && git push origin refs/tags/v0.1.1
```

标签任务重新验证版本、包和两端测试。发布任务使用 `contents: write`，通过 [gh release create --verify-tag](https://cli.github.com/manual/gh_release_create) 为已有标签创建 Release 并上传五个文件。发布后核对附件与清单。

网络或运行器故障可从原始运行[重试失败任务](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/re-run-workflows-and-jobs)。构件已过期时重跑全部任务。若上传中断，先检查同名 Release 和草稿，避免重复创建。修改代码后应发布新版本和新标签，保留已发布版本。手动运行工作流不会补发 Release。
