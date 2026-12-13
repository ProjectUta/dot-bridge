# Dot Bridge 安装向导调研 · 应用私有运行时

2026-12-13（日本时间）｜供 [SPEC-setup-wizard.md](SPEC-setup-wizard.md) §1–§5 评审，未改动规格或实现。

本文把用户已定的私有安装规则用于 Dot Bridge 管理的 Python、Git 和 gh。固定上游、版本、架构和归档 SHA-256，用户确认后下载到本机，验证后才解包到 `runtime/`。不提权，不改用户或系统 PATH，删除安装文件时一并清理。[草案 §0](SPEC-setup-wizard.md)

**证据边界**　项目链接指向本仓库的对应文件，内容可能已更新。外部事实引用上游文档、源码和发行记录。“建议”和可粘贴条目属于设计决策。只做了静态核对，未下载或执行发行二进制，未重算归档散列，未在真实账户、计划任务或各架构上联调。文末的固定版本是候选基线，不能据此宣布平台验收通过。

## P1　Windows Python 怎么选

### 事实与判断

- [现有 Windows 安装器](../../install_windows.ps1)在判断安装目录和加锁前，从显式参数或命令搜索 Python 3.11–3.14，并检查同目录 `pythonw.exe`。[扫描任务](../../install_windows.ps1)实际依赖 `venv\Scripts\pythonw.exe`。[Mac 安装器](../../install_mac.sh)已固定 Astral 的 CPython 3.13.18+20261210，下载普通 `install_only` 包。[查找逻辑](../../install_mac.sh)仍允许显式解释器、已归属的私有副本及系统候选。两端都需要把默认选择改成私有版。
- [CPython 安装文档](https://docs.python.org/3.13/using/windows.html#the-full-installer)把 `TargetDir` 定义为目录设置，安装后有“程序和功能”维护入口和修改、修复、卸载流程。[安装包源码](https://github.com/python/cpython/blob/v3.13.17/Tools/msi/exe/exe_reg.wxs)使用 HKMU，结合 [Windows Installer 的用户安装语义](https://learn.microsoft.com/en-us/windows/win32/msi/registry-table)，应预期写 HKCU。[3.13.17 引导器源码](https://github.com/python/cpython/blob/v3.13.17/Tools/msi/bundle/bootstrap/PythonBootstrapperApplication.cpp#L2881-L2889)明确将检测到相同安装包已安装、且非重启恢复的 INSTALL 转为 MODIFY。更改 TargetDir 不能保证获得第二份独立副本。跨架构、不同安装范围和实际静默执行结果**未验证**。不能据目录推断卸载归属。另据 [Python 3.13.18 发布说明](https://www.python.org/downloads/release/python-31318/)，这个补丁已仅发源码，最后带官方二进制安装器的是 3.13.17。
- [Astral 构建脚本](https://github.com/astral-sh/python-build-standalone/blob/20261210/cpython-windows/build.py#L1380-L1474)启用 venv、Tcl/Tk 并安装 pip。[CPython 布局](https://github.com/python/cpython/blob/v3.13.18/PC/layout/main.py#L135-L240)包含 `pythonw.exe` 及 venv 的窗口启动器。[Astral 说明](https://gregoryszorc.com/docs/python-build-standalone/main/quirks.html)明确 Windows 包不提供 `pip.exe`，使用 `python.exe -m pip`。这里的发行方是 [Astral](https://github.com/astral-sh/python-build-standalone)，CPython 版本和发行构建号要分别锁定。
- [install_venv.py](../../install_venv.py)用两份锁文件摘要和底层解释器路径判复用，在最终路径建 venv，先装[构建锁](../../requirements-ui-build.txt)的 wheel，再以 `--no-build-isolation` 装[运行锁](../../requirements-ui.txt)，两次都有 `--isolated --no-cache-dir --require-hashes --no-deps`。运行锁含[源码包 proxy_tools 0.1.0](https://pypi.org/project/proxy_tools/0.1.0/#files)，不能直接对第二步强制只用 wheel。可对照 [pip 哈希校验](https://pip.pypa.io/en/stable/topics/secure-installs/)和 [venv 绝对路径限制](https://docs.python.org/3.13/library/venv.html#how-venvs-work)。

### 方案比较

把草案的安装器作为已排除的基准，比较四种替代方案。

| 方案 | 优点 | 限制与取舍 |
|---|---|---|
| [python-build-standalone（PBS）](https://github.com/astral-sh/python-build-standalone/releases/expanded_assets/20261210) 普通 `install_only` | Windows 两架构和 Mac 两架构同源，有逐包 SHA-256，支持现有 venv 设计 | 需要可信 tar 解包和独立测试。构建脚本不能证明每个归档的文件和 DLL 都可用 |
| [python.org 嵌入包](https://docs.python.org/3.13/using/windows.html#the-embeddable-package) | 小，含 `pythonw.exe`，自带隔离路径 | 缺 pip、Tcl/Tk，常规 pip 管理不受支持。[embed 预设](https://github.com/python/cpython/blob/v3.13.18/PC/layout/support/options.py#L87-L97)未选 venv，[布局](https://github.com/python/cpython/blob/v3.13.18/PC/layout/main.py#L38-L95)将 ensurepip 一并排除。与两份锁的安装方式不合 |
| [NuGet python / pythonarm64](https://docs.python.org/3.13/using/windows.html#the-nuget-org-packages) | 面向 CI，按目录使用。[nuget 预设](https://github.com/python/cpython/blob/v3.13.18/PC/layout/support/options.py#L59-L70)含 pip、venv，标准布局有 pythonw | 不含 Tcl/Tk 预设。该补丁的实际包、pythonw 均未验证。[NuGet 目录](https://learn.microsoft.com/en-us/nuget/api/catalog-resource)公布 SHA-512，未核到所需官方 SHA-256 |
| [uv 托管 Python](https://docs.astral.sh/uv/guides/install-python/) | 复用 PBS，能[指定安装位置](https://docs.astral.sh/uv/reference/environment/#uv_python_install_dir) | [默认注册](https://docs.astral.sh/uv/concepts/python-versions/#registration-in-the-windows-registry)，要用 [`--no-registry --no-bin`](https://docs.astral.sh/uv/reference/cli/#uv-python-install)并隔离缓存、工具目录。还要锁定 uv 自身并验证选中的 PBS 构建，收益有限 |

### 推荐与 Windows 图形界面门槛

**选 PBS 3.13.18+20261210 的普通 GIL 版。** 默认 x64。Windows 11 ARM64 先做整套 x64 Python、venv、进程内 DLL 的仿真测试。通过才开放，界面明示仿真。Windows 10 ARM64 不走这条路径。[微软仿真支持表](https://learn.microsoft.com/en-us/windows/arm/apps-on-arm-x86-emulation)

1. [pywebview 6.2.1 的 WinForms 后端](https://github.com/r0x0r/pywebview/blob/6.2.1/webview/platforms/winforms.py#L10-L143)先导入 `clr`，检测 .NET Framework 和 WebView2，可能回退 MSHTML。[Dot Bridge](../../swall/webui.py)只接受 `edgechromium`。按 [pywebview 引擎说明](https://pywebview.flowrl.com/guide/web_engine)和 [pythonnet 3.2.1](https://pypi.org/project/pythonnet/3.2.1/)，建议基线为已可用的 .NET Framework 4.8 或更新版本及 WebView2。Tkinter 不在此界面验收链上。
2. [运行锁](../../requirements-ui.txt)中的 cffi 2.0.0 已含 [PyPI 的 cp313 x64 和 ARM64 两个 wheel 摘要](https://pypi.org/project/cffi/2.0.0/#files)。但 [clr_loader 0.3.1](https://github.com/pythonnet/clr-loader/blob/v0.3.1/clr_loader/ffi/__init__.py#L49-L60)按位宽把 64 位进程指向 `amd64/ClrLoader.dll`，[项目文件](https://github.com/pythonnet/clr-loader/blob/v0.3.1/netfx_loader/ClrLoader.csproj)只构建 x86/x64。即便 [.NET 4.8.1 支持 ARM64](https://learn.microsoft.com/en-us/dotnet/framework/whats-new/#net-framework-481)，也不能据此放行原生 ARM64。CoreCLR 回退能否工作未验证。
3. [微软分发指南](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution)说明 Evergreen 即使按用户安装也受共享更新器管理。Fixed Version 可指定私有目录，但二进制超过 250 MB，官网仅保留最近两代的最新补丁，Windows 10 上某些版本还要求目录权限调整，不能从 UNC 运行。[pywebview 支持指定目录](https://github.com/r0x0r/pywebview/blob/6.2.1/webview/platforms/edgechromium.py#L45-L74)，目录缺失时仍可能转用系统运行时。未在[微软下载页](https://developer.microsoft.com/en-us/microsoft-edge/webview2/)核到可长期固定的包和官方 SHA-256。

### 可粘贴到 §1、§2.4、W1

- 默认仅复用本安装已验证、版本及架构匹配的私有 Python。移除 TargetDir、注册/反注册与“系统 Python 合格即通过”。已有用户安装原样保留。Mac 沿用 PBS 校验流程。开发用显式解释器与标准安装分开，绝不接管或删除外部路径。
- Windows 原生引导先确认目标目录归属、取得安装锁，再显示版本、来源、大小与架构。使用已检查的系统 tar 处理经 SHA-256 核对的包，先在私有暂存区检查归档和解释器，发布到最终路径后重新验证，最后建 venv。非交互缺包须显式允许下载，DryRun 仅下载校验并清除临时文件。取消或失败保留旧安装。
- 在打开 pywebview 向导前检查 .NET 和 WebView2。首版只检测已有平台组件，不运行系统安装器，缺失时由原生界面给出诊断和重试入口。若产品要求 WebView2 本身也完全私有，在 Fixed Version 的来源、摘要和更新方案通过前阻止该配置发布。
- 验收须覆盖无系统 Python、已有同版、无管理员、断网重试、哈希不符及删除重装。检查 `python.exe`、`pythonw.exe`、`venv`、`ensurepip`、`ssl`、venv 两种启动器和底层身份，按两锁安装后运行 `python -m pip check`，导入 `clr`、WinForms 和 webview，再由 venv 的 pythonw 打开本地 WebView2 页，完成 JS 往返并关闭。无桌面时记为待验，首次交互补测。

**剩余风险**　以上验收尚未执行。要在干净机器排查 VC 运行库、证书链、代理和 WebView2 实际加载路径。PBS 未通过时保留旧版或停止安装，禁止临时换源、解除哈希校验或自动改用系统解释器。

## P2　Windows 是否要为 AI 多带一份 Bash

### 事实与判断

- [Anthropic 当前 Windows 安装说明](https://code.claude.com/docs/en/setup#install-on-native-windows)将 Git for Windows 列为可选。没有它可用 PowerShell。Bash、Monitor 工具需要 Git Bash。WSL 是另一套环境。[环境变量文档](https://code.claude.com/docs/en/env-vars)支持用 `CLAUDE_CODE_GIT_BASH_PATH` 指向 PATH 外的 Git Bash，且说明 v2.1.219 前后的无效路径行为不同。据此推断，可以只给启动的 Claude 进程传 `<PortableGit>\bin\bash.exe`。[打包脚本](https://github.com/git-for-windows/build-extra/blob/main/portable/release.sh#L99-L106)确实生成这个入口。Anthropic 未明确担保该便携包在无系统 Git、无注册项时的完整功能，须实测。变量控制 shell 选择，Git 命令解析和认证还需另外处理。
- [OpenAI 安装说明](https://github.com/openai/codex#installing-and-running-codex-cli)提供 Windows、npm 等入口，[Windows 文档](https://developers.openai.com/codex/windows/)说明原生沙箱选项。[非交互模式](https://developers.openai.com/codex/noninteractive/#git-repository-required)默认检查 Git 仓库，`--skip-git-repo-check` 只跳过这项检查。未查到原生 CLI 一律强制 Git Bash 的要求，也不能推断所有功能都无需 Git。
- [Google 的 Windows 安装与验证](https://antigravity.google/docs/getting-started/?tab=cli)提供 PowerShell、CMD 和 `agy --version`，未列强制 Git Bash。[沙箱文档](https://antigravity.google/docs/sandbox/?tab=cli)要求 Windows 11 24H2 或以上，补丁级别至少为 2026 年 8 月，且从 v1.4.4 起沙箱不可用时 `--sandbox` 可能无效。须分别核实 CLI 启动、登录和沙箱生效。
- [Dot Bridge 后端解析](../../swall/backends.py)在 Windows 对 npm 的 Codex 入口另找 Node，原生可执行文件不走此分支。[分析调用](../../swall/backends.py)限制 Claude 工具、Codex shell 并请求 agy 沙箱。[子进程环境白名单](../../swall/backends.py)不会自动传入上述 Bash 变量。分析和用户终端里的交互会话要分开验收。

### 方案比较

同一 [v2.56.1.windows.2 发布](https://github.com/git-for-windows/git/releases/tag/v2.56.1.windows.2)，下列为[官方资产显示的下载体积](https://github.com/git-for-windows/git/releases/expanded_assets/v2.56.1.windows.2)，依次为 x64 / ARM64，单位 MB。

| 方案 | 大小 | 优点 | 限制 |
|---|---:|---|---|
| [普通 MinGit ZIP](https://gitforwindows.org/mingit) | 50.2 / 48.3 | 为其他应用非交互调用设计，提供 Git 和 `/bin/sh`，直接解包 | 缺完整 Git Bash、`/usr/bin/bash`、Perl 等。需实测 sh 启动凭据助手，不能拿 sh 冒充完整 Bash |
| [PortableGit 7z.exe](https://github.com/git-for-windows/build-extra/blob/main/portable/release.sh) | 66.4 / 63.8 | 完整 Bash 入口，适合确实需要 Bash 的交互会话 | 自解压器涉及执行与后处理，体积更大，路径和初始化要单测 |
| [Git for Windows 安装器](https://github.com/git-for-windows/build-extra/blob/main/installer/install.iss#L107-L199) | 71.8 / 69.5 | Git Bash、系统集成及用户维护入口 | 涉及注册表、快捷方式或文件关联等安装状态，生命周期超出 Dot Bridge 目录 |

**许可与解包**　三个形态的 Git 核心均按 [Git for Windows 的 GPL v2 说明](https://github.com/git-for-windows/git/blob/v2.56.1.windows.2/COPYING)审查。[MinGit](https://github.com/git-for-windows/build-extra/blob/main/mingit/release.sh#L72-L91)和 [PortableGit](https://github.com/git-for-windows/build-extra/blob/main/portable/release.sh#L72-L106)打包许可证。保留原始声明及组件清单，各附带组件的许可逐项核对。建议用户从上游直接下载。若以后重分发，另审 GPL 第 3 条对应源码提供方式及第三方条款，未做整体法律合规认定。

[旧版安静解压文档](https://gitforwindows.org/zip-archives-extracting-the-released-archives.html)给过 `-y -gm2 -InstallPath=…`。[当前 SFX 分支源码](https://github.com/git-for-windows/7-Zip/blob/v26.06-VS2022-sfx/CPP/7zip/Bundles/SFXSetup/SfxSetup.cpp#L139-L264)解析 `-y`、`-o<目录>`，且读取 `RunProgram`。[PortableGit 的配置](https://github.com/git-for-windows/build-extra/blob/main/portable/release.sh#L176-L190)会要求 Git Bash 跑 [post-install.bat](https://github.com/git-for-windows/build-extra/blob/main/post-install.bat)。静默参数仍会执行下载的 EXE。**未验证**该版本 SFX 具体开关及有无仅解压模式。若需无执行解包，仅把已校验的文件交给另行信任和固定的解档器作为数据读取，例如评估 [7-Zip](https://www.7-zip.org/) 的 `7z x`。须核对嵌入格式和跳过后处理的差异，不直接补跑脚本。首版用 ZIP 避免这个依赖。

### 推荐与可粘贴到 §2.1、§2.3、W2

- Windows 默认仅装普通 MinGit，按主机架构选包。解出后验证约定入口（候选 `cmd\git.exe`，实际目录待验）、`--version`、`--exec-path`、HTTPS、sh 凭据助手及临时仓库读写。无独立 Bash 不阻塞 Dot Bridge。
- AI CLI 是用户选配。向导分列可执行、登录、受限分析、交互 Bash 四项。原生 Claude 先试 PowerShell，旧版或明确需要 Bash 才提示兼容方案。若日后验证 PortableGit，通过当前 Claude 子进程的绝对路径设置 Bash，禁止修改用户 settings.json、全局环境或静默安装完整 Git。
- Codex 原生和 npm+Node 分别测。agy 先验平台和隔离能力。用不含真实信件的测试输入验证受限调用。正常退出不足以证明隔离生效。无法满足分析限制时停用该后端，允许用户改选其他可用后端。

**剩余风险**　CLI 版本、组织策略及沙箱可能改变行为。须在无 Git、已有其他 Git、含空格的便携路径和 ARM 设备上重复验证，记录 CLI 版本。终端交接遵循 P4。

## P3　让 Git 只在 Dot Bridge 进程里使用 gh

### 事实与判断

- [gitio.py](../../swall/gitio.py)仍从 `git` 命令名解析入口，清除继承的 `GIT_*`，禁终端询问和 GCM 交互，指定空 hooks、禁 fsmonitor、自动维护、外部驱动等。只有 `https_only` 分支限制 HTTPS 和重定向。[新群 clone](../../swall/groupadmin.py)用了该分支，[fetch / ls-remote](../../swall/gitio.py)没有。未清用户 Git 配置或重置凭据助手。[配置生成](../../install_snapshot.py)和 [gh 子进程](../../swall/send.py)已涉及 `gh_path`，后者仍继承环境。[gh 自身](https://github.com/cli/cli/blob/v2.107.0/git/client.go#L894-L910)还会从 PATH 解析 git。
- **便携 Git 也可能读系统配置。** [MinGit 主线打包脚本](https://github.com/git-for-windows/build-extra/blob/main/mingit/release.sh#L100-L117)向随包 gitconfig 写入了两个 Program Files 下的 Git 配置 include。候选 ZIP 的实际内容未解包验证。只把 Git 放进 `runtime/` 不能作为配置隔离措施。
- [gh auth setup-git](https://cli.github.com/manual/gh_auth_setup-git) 调用[配置逻辑](https://github.com/cli/cli/blob/v2.107.0/pkg/cmd/auth/setupgit/setupgit.go)，[具体实现](https://github.com/cli/cli/blob/v2.107.0/pkg/cmd/auth/shared/gitcredentials/helper_config.go#L18-L60)对主机执行 `git config --global`，先置空再写含自身路径的 `!… auth git-credential`。卸载后该用户的其他 Git 访问对应主机时可能指向已删除文件，原有 helper 也可能被覆盖。[登录入口](https://github.com/cli/cli/blob/v2.107.0/pkg/cmd/auth/login/login.go#L125-L156)与[登录流程](https://github.com/cli/cli/blob/v2.107.0/pkg/cmd/auth/shared/login_flow.go#L119-L278)表明交互式 HTTPS 登录也可能设置 helper。不能只删掉显式 setup-git 一步。
- [gh auth login](https://cli.github.com/manual/gh_auth_login)默认优先用系统凭据库，写入失败可退回明文。该版经过 [gh keyring](https://github.com/cli/cli/blob/v2.107.0/internal/keyring/keyring.go) 调用 [go-keyring](https://github.com/zalando/go-keyring/blob/v0.2.8/README.md) 访问 Windows 凭据管理器或 macOS 钥匙串。[gh 登录持久化](https://github.com/cli/cli/blob/v2.107.0/internal/config/config.go#L497-L529)和 [go-gh 路径](https://github.com/cli/go-gh/blob/v2.17.1/pkg/config/config.go#L233-L271)说明明文可能写入 `hosts.yml`，文件存在本身不能判断令牌是否明文。
- [gh 环境规则](https://cli.github.com/manual/gh_help_environment)为 `GH_CONFIG_DIR` 优先，否则依次考虑 `$XDG_CONFIG_HOME/gh`、Windows 的 `%AppData%\GitHub CLI`、`$HOME/.config/gh`。`GH_TOKEN`、`GITHUB_TOKEN` 优先于存储的登录。[凭据库键](https://github.com/cli/cli/blob/v2.107.0/internal/config/config.go#L650-L739)使用 `gh:<hostname>` 和用户名或空的活动账号键。据此推断，同一用户在配置目录和凭据库权限一致、版本兼容时通常共享登录，移动 gh 二进制不构成隔离。另设 `GH_CONFIG_DIR` 可分开配置、账号列表和明文文件，不能保证凭据库分离，可能出现找不到账号或相互覆盖。

### 方案比较

| 方案 | 优点 | 限制 |
|---|---|---|
| 每次传两个 [`-c` helper 设置](https://git-scm.com/docs/gitcredentials) | 空值清掉前面的列表，再限定 HTTPS 主机。参数可检查，不留配置 | 必须覆盖所有网络入口，`!` 内容由 shell 执行，不能插入未经处理的路径 |
| [`GIT_CONFIG_COUNT`、`GIT_CONFIG_KEY_n/GIT_CONFIG_VALUE_n`](https://git-scm.com/docs/git-config#ENVIRONMENT) | 可统一提供给嵌套调用，优先于文件，低于显式 `-c` | 环境可传给后代。现有 gitio 会先清除，需重新构造，调试不如参数直观 |
| [`GIT_CONFIG_GLOBAL` 指向私有文件，配合 `GIT_CONFIG_NOSYSTEM`](https://git-scm.com/docs/git) | 前者替代用户及 XDG 全局文件，后者跳过系统层，可隔离 gh 的全局写入 | 不隔离仓库层。可能丢作者、代理和 CA 配置。只写私有文件仍可被更高层影响，固定路径易随升级过期 |
| [GH_TOKEN](https://cli.github.com/manual/gh_help_environment) 与 [GIT_ASKPASS](https://git-scm.com/docs/gitcredentials#_requesting_credentials) | 已有短期令牌的自动化可用，能自定义询问响应 | Git 不会因此自动获得 gh 的认证流程，需额外传递秘密或编写适配，还要处理提示与主机限制，不选为桌面默认 |

### 推荐与可粘贴到 §2.1–§2.2、W2

**推荐按次传 helper，同时限定子进程配置来源。** 让 gh 负责取令牌，Dot Bridge 负责选定程序、用户确认过的账号和目标仓库。程序私有，登录默认经告知后共享。

- 删除 `gh auth setup-git`。所有 Git/gh 调用共用受控启动器，覆盖安装、群管理、后台、发送、交接验证、升级及卸载通知。以绝对路径启动。仅子进程 PATH 放已验证的 Git 入口目录及必要系统目录。先清外来的 `GIT_*`、`GH_*`、`GITHUB_TOKEN`、`GITHUB_ENTERPRISE_TOKEN`、`SSH_ASKPASS`，后重建必要项。保留现有 hooks、驱动、超时和协议限制。AI 进程不继承这个凭据环境。
- 登录用隔离的工作目录和非交互管道，`gh auth login --hostname github.com --git-protocol https --web` 的 Git 子进程设 `GIT_CONFIG_GLOBAL=<本次私有空文件>`、`GIT_CONFIG_NOSYSTEM=1`。关闭 stdin，读取并脱敏 stdout、stderr。界面仅短暂显示设备码和官方验证地址，不记录原始输出，退出即清理临时配置。优先复用现有登录。新登录前说明账号和该主机的协议设置可能影响系统 gh，允许取消。[协议范围](https://cli.github.com/manual/gh_auth_login)
- 明确设定 `GH_CONFIG_DIR` 为用户确认的现有配置目录，供前后台和 helper 共用，拒绝仓库内路径。用 `gh auth status --active --hostname github.com --json hosts` 检查活动账号、`state=success`、`login` 和 `tokenSource`。[JSON 模式即使认证有误也可能返回 0](https://cli.github.com/manual/gh_auth_status)，按[该版字段](https://github.com/cli/cli/blob/v2.107.0/pkg/cmd/auth/status/status.go#L24-L46)判断。禁止 `--show-token`。发现明文回退或无法确认存储时暂停引导，说明 gh 可能已写文件，提示用户修复系统凭据库并重新登录。不得宣称能阻止 gh 首次写明文。
- 日常 Git 和 gh 的环境均设 `GIT_CONFIG_GLOBAL=<安装目录内的私有配置文件>`，文件不得含令牌。MinGit 默认设 `GIT_CONFIG_NOSYSTEM=1`。若需要随包 TLS 等配置，改设 `GIT_CONFIG_SYSTEM` 指向核准的无外部 include 文件，并移除 NOSYSTEM。用仅含来源与键名的配置检查确认未混入系统项，实测 HTTPS。显式配置作者和企业信任链，不复制用户整份 gitconfig。[提交使用 commit-tree](../../swall/send.py)，[作者姓名、邮箱与认证分开](https://git-scm.com/docs/git-config)，首次写入前确认，避免擅用本机邮箱。
- 对已核准的 GitHub HTTPS 网络操作，按顺序把下列四个元素放在子命令前。`DOTBRIDGE_GH_EXE` 是拟新增的单次进程变量，只含已验证的 gh 绝对路径，Windows 使用正斜杠。下框每行一个 argv 元素，外层不经 shell。Git 自己解释固定片段、追加 get/store/erase。引号属于片段，不插入用户字符串。[Git helper 执行规则](https://git-scm.com/docs/gitcredentials#_custom_helpers)

```text
-c
credential.helper=
-c
credential.https://github.com.helper=!"$DOTBRIDGE_GH_EXE" auth git-credential
```

- 同步设置 `credential.interactive=false`、`GIT_TERMINAL_PROMPT=0`、`GH_PROMPT_DISABLED=1`、`GIT_ALLOW_PROTOCOL=https`、`http.followRedirects=false`。重置继承的 `http.extraHeader`，拒绝不受信的本地 askpass、重写及传输配置。[Git 配置语义](https://git-scm.com/docs/git-config)及[主机匹配](https://git-scm.com/docs/gitcredentials#_credential_contexts)不替代仓库身份校验。clone 检查有效 URL，fetch、ls-remote、push 前分别用 [remote get-url --all 及 --push](https://git-scm.com/docs/git-remote)核对唯一目标和允许的 owner/repo，拒绝附带 userinfo、其他主机或不符的重写。沿用[现有 origin 核对](../../swall/send.py)。已有 SSH 群独立保留其认证路径，不注入 gh，不静默改写 origin。缺 SSH 能力时提示用户选择迁移。
- 测试已有多个 helper、URL 专属 helper、不同活动账号、账号切换、代理、错误主机及私有仓库。用记录型假 helper 验证仅目标收到请求，不输出令牌。前后逐字节比对用户 Git 配置。卸载不执行 logout，不清用户凭据，不盲删旧配置。若发现历史遗留路径，仅列出位置供用户核对。

**剩余风险**　固定片段经 MinGit sh 和 macOS sh 的实际路径转换、登录设备码输出格式、后台钥匙串授权、刷新令牌和共享账号切换竞态均未实测。每次写操作前复核预期账户，漂移即暂停。若以后要求令牌严格私有，应另行设计 Dot Bridge 自有授权与凭据库服务名。

## P4　终端助手怎么复核交接单

### 事实与判断

[交接单生成](../../swall/handoff.py)通过[中英日模板](../../swall/i18n.py)要求先 fetch，再对远端原信或归档做 rev-parse，特定回执变化可仅在内存还原后经 hash-object 复核。[会话报告](../../swall/scan.py)另有整仓确认后 `merge --ff-only` 和仅限已审副本的分支。[Windows 新控制台、Mac Terminal 脚本、桌面 URL 和手动打开文件](../../swall/handoff.py)是不同入口。[子进程环境](https://docs.python.org/3.13/library/subprocess.html#subprocess.Popen)只能直接控制自己启动的进程，不能假设既有终端能找到 Dot Bridge 的 Git。

### 方案比较

| 方案 | 优点 | 限制 |
|---|---|---|
| 写 Git 绝对路径，或给新终端临时加 PATH | 改动小，便于手工定位 | 版本目录会过期，裸 Git 缺少 P3 参数。跨 shell 引号和沙箱访问另有问题 |
| 固定位置的窄接口，交接文本写其调用方式 | 可复用 P3、现有指纹规则和归属校验，工具升级不必改交接单 | 需定义输入、输出、授权和旧单过期规则，不能做任意 Git 透传 |
| 依赖系统 Git | 熟悉的用户环境，可自行使用 SSH | 无 Git 的新机会中断，用户 helper、hooks、代理与 Dot Bridge 的行为可能不同 |

### 推荐与可粘贴到 §2.1、§2.4、W2

**推荐稳定的 Dot Bridge 验证入口。** 第一版可直接复用安装目录下的 venv 控制台 Python 和固定 main.py，避免另发二进制。下面的子命令是接口提案，当前不能直接执行。

- 交接单、批量单和会话报告都给出可复制的本机命令。PowerShell 用 `& '<安装目录>\venv\Scripts\python.exe' -I '<安装目录>\main.py' verify-handoff --id '<本机编号>'`，macOS 用 `'<安装目录>/venv/bin/python' -I '<安装目录>/main.py' verify-handoff --id '<本机编号>'`。实际生成时填真实绝对路径，按目标 shell 分别引用，编号使用固定字符集。不得照抄信件文本、文件名或模型提供的命令。即使手动打开或桌面客户端复用旧进程也给同一入口。[PowerShell 调用运算符](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_operators#call-operator-)、[POSIX 引用](https://docs.python.org/3.13/library/shlex.html#shlex.quote)
- 从本机受控记录解析群、仓库、分支、文件、已审提交和预期 blob，拒绝传任意目录、URL、Git 参数或凭据。复用 [Git.fetch](../../swall/gitio.py) 将指定分支更新到远端跟踪引用，锁定这次读到的提交，按原信、归档次序用 [rev-parse](https://git-scm.com/docs/git-rev-parse) 核对普通 blob。仅对协议准许的本人回执做逐字节还原，保持 BOM、换行及结尾字节，用 [hash-object --stdin](https://git-scm.com/docs/git-hash-object) 核验，不加 `-w`。
- 返回匹配、仅回执变化、冲突、记录过期或无法验证及必要的对象 ID。失败一律暂停并返回 Dot Bridge 重新审核，禁止读未审内容、自动发送或降级到裸 Git。说明 [fetch 会更新本地引用及可能写 FETCH_HEAD](https://git-scm.com/docs/git-fetch)，验信不改工作树。
- 会话报告另给受限的同步入口，整仓仅在用户确认后对本次已审 SHA 做 [快进合并](https://git-scm.com/docs/git-merge)，分叉或审核失效即停。仅信件范围不开放合并。覆盖三种语言、旧交接单、无系统 Git、私库、已归档、只改回执、额外一字节变化以及沙箱拒绝访问。

**剩余风险**　用户终端可能看不到安装目录或没有网络授权，交接单可能随复制暴露本机用户名。提供 Dot Bridge 内等价验证按钮和不含绝对路径的分享视图。不得为助手放宽沙箱。搬迁或卸载后旧入口失效，重新生成交接单。

## P5　没有自动更新时怎样补安全修复

### 事实与判断

[草案 §5](SPEC-setup-wizard.md)把选择版本留到实现阶段。[CPython 3.13 已在安全维护期](https://devguide.python.org/versions/)。[PBS 20261210](https://github.com/astral-sh/python-build-standalone/releases/tag/20261210)还更新了 pip 并调整链接方式，[20261211](https://github.com/astral-sh/python-build-standalone/releases/tag/20261211)已有后续构建，核对时说明仅为 TBD。因此不能只比较 `python --version`，也不能把发行日期当漏洞结论。[GitHub Releases API](https://docs.github.com/en/rest/releases/releases)提供版本、预发布标记、发布时间、资产及 digest，匿名访问有[速率限制](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api)。这些字段不能证明新包适用于 Dot Bridge。

### 方案比较

| 方案 | 优点 | 限制 |
|---|---|---|
| 仅每次 Dot Bridge 发版时更新清单 | 可复现，离线可用，改动小 | 两次发版之间没有提示，紧急修复可能延误 |
| 清单随 Dot Bridge 发布，加本地年龄提醒和可选补丁检查 | 不换受信版本即可提示维护风险，支持紧急小版本 | 需要维护负责人、版本比较规则、告警去重和失败状态 |
| 发现更高版本就优先用系统工具 | 部分机器可更早拿到修复 | 违反私有固定版本约束，无法保证任务、终端、venv 和手工运行使用同一组程序 |

### 推荐与可粘贴到 §2.4、§5

**选第二项。** 以下时间属于初始产品建议，可调，和厂商安全保证无关。

- 清单随经审核的 Dot Bridge 版本发布，记录发行方、版本、构建、平台、架构、日期、官方 URL、完整 SHA-256、入口、校验出处和最近复核日。安装器的引导常量和运行时清单同源生成并做一致性检查，启动前不依赖待安装的 Python 来读取信任根。
- 维护者每周检查 [Python 安全公告](https://www.python.org/dev/security/)、[PBS](https://github.com/astral-sh/python-build-standalone/security/advisories)、[Git](https://github.com/git/git/security/advisories)、[Git for Windows](https://github.com/git-for-windows/git/security/advisories)、[dugite-native 发布](https://github.com/desktop/dugite-native/releases)、[gh](https://github.com/cli/cli/security/advisories) 以及锁定的图形依赖。适用的严重风险当天分级和告知，独立发 Dot Bridge 修复版，不等下次功能发布。公告核对应覆盖包内依赖。
- 本机按上游发布日期计龄，满 90 天提示复核，同时展示最近复核时间。用户可主动检查或开启每 7 天一次的匿名元数据检查。分别比较 CPython 补丁与 PBS 构建号、Git 主版本与 Windows 重打包序号、Mac Git 构建、gh 稳定版本。排除预发布和缺目标架构的包。缺元数据、限流、离线或时钟异常显示“暂无法检查”，不阻塞离线使用。相同提示可延后 7 天。
- “上游有新版”“已知风险适用”“Dot Bridge 修复版可用”分开展示。仅允许从受信的 Dot Bridge 发布入口由用户确认升级。不把网络返回的 URL 或 digest 自动写入清单，不用 latest 下载，不自动切换系统安装。
- 更新前加锁并停用相关任务、托盘和 WebView2，按版本并排暂存，核验完整包后发布新目录。底层 Python 或锁文件变动在最终路径重建 venv。通过窗口、Git/gh、账号、任务探测后才提交版本选择。失败恢复旧配置、venv 和任务。已明确禁止继续用的旧版回滚后暂停受影响操作。成功后清理未占用且归属明确的旧包。测试断电恢复、文件占用、过期、相同版本不同构建及重复提醒。

**剩余风险**　长期离线用户可能收不到紧急通知。清单本身若遭替换，归档散列不能单独建立信任。发布前复核签名、来源和安装脚本，保留审阅记录。旧包下架时只提示升级，不找镜像。

## P6　首次安装、后台运行与跨平台风险

### 事实与判断

| 环节 | 已查到的约束 | 对设计的影响 |
|---|---|---|
| 安装顺序 | [Windows](../../install_snapshot.py) 从仓库安装时先调 [Git](../../install_snapshot.py) 读提交，独立解压包另走无 Git 分支。[首次目录白名单](../../install_snapshot.py)没有 runtime。[Mac](../../install_mac.sh) 仓库分支先调 `/usr/bin/git`，另有[独立发行分支](../../install_mac.sh) | 全新机器不能靠第二段才装的 Git 完成第一段仓库快照。先塞 runtime 再跑现有目录检查也会被拒 |
| 定时与卸载 | [Windows 任务](../../install_windows.ps1)用交互令牌、低权限和绝对路径，[Task Scheduler](https://learn.microsoft.com/en-us/windows/win32/taskschd/execaction)可缓存环境变量。[Mac 脚本](../../install_mac.sh)写入 [LaunchAgent](https://developer.apple.com/library/archive/documentation/MacOSX/Conceptual/BPSystemStartup/Chapters/CreatingLaunchdJobs.html) 的参数及自定 PATH。[Windows](../../uninstall_windows.ps1)和 [Mac](../../uninstall_mac.sh)卸载在清目录前还有可选通知与设置清理 | 不能依赖登录 shell 或先删除运行时。要同时验证前台、任务、卸载三个启动环境 |
| Windows 信任 | [SmartScreen](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation)可对已签名的新文件警告。[Defender](https://learn.microsoft.com/en-us/defender-endpoint/restore-quarantined-files-microsoft-defender-antivirus)可隔离文件。[Mark-of-the-Web](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.utility/unblock-file) 与 `Zone.Identifier` 数据流有关 | 下载器和解档器对标记的传播未实测。哈希通过后仍要处理被策略阻止、解压后缺文件和进程启动失败 |
| macOS 信任 | [Apple Gatekeeper](https://support.apple.com/en-us/102445)评估来源、签名、公证等。[gh 生产发布工作流](https://github.com/cli/cli/blob/v2.107.0/.github/workflows/deployment.yml#L153-L168)有 Mac ZIP 公证步骤，[打包配置](https://github.com/cli/cli/blob/v2.107.0/.goreleaser.yml#L16-L81)也有两端签名步骤，Mac ZIP 多一层目录 | 不据工作流推断每个实际二进制已通过。PBS、Git 和 gh 都要查实际签名及隔离状态，考虑 [Dot Bridge.app 本地生成的链接](../../install_snapshot.py) |
| 路径 | [Win32 常规路径上限](https://learn.microsoft.com/en-us/windows/win32/fileio/maximum-file-path-limitation)为 260 字符，放宽涉及系统设置及应用清单。[core.longpaths](https://gitforwindows.org/git-cannot-create-a-file-or-directory-with-a-long-path.html)不能覆盖所有脚本。[现有解析器](../../swall/executable.py)会展开变量、检查链接目标并拒绝仓库内程序 | 使用短、本地、当前用户可写的绝对路径并提前测最长成员。安装器生成的字面路径勿再展开 `%…%` 或 `$…` |
| 架构 | [现有 Mac 探测](../../install_mac.sh)看 `hw.optional.arm64`。[Apple](https://developer.apple.com/documentation/apple-silicon/about-the-rosetta-translation-environment)给出 `sysctl.proc_translated` 判断翻译进程。[微软](https://learn.microsoft.com/en-us/windows/win32/api/wow64apiset/nf-wow64apiset-iswow64process2)区分进程和本机架构 | 同时记录主机、进程、包架构，验实际启动结果。外部 Git、gh 可独立选原生构建，进程内 DLL 遵循 P1 |

### macOS Git 的三种方案

[Git 官网](https://git-scm.com/install/mac)说明 macOS 非源码发行来自第三方，列出 Xcode Command Line Tools。[GitHub Desktop 的 dugite-native](https://github.com/desktop/dugite-native/tree/v2.56.1)面向应用内调用，使用符号链接、裁剪部分工具。[v2.56.1](https://github.com/desktop/dugite-native/releases/tag/v2.56.1)同时发布 Apple Silicon、Intel 归档和哈希。它是该打包项目的官方产物，不能标成 git-scm 官方二进制。

| 方案 | 优点 | 限制 |
|---|---|---|
| 采用 GitHub Desktop 项目的固定归档 | 符合按目录安装及删除，双架构均有官方摘要 | 需认可该上游，验证签名、内部链接、动态库、git-remote-https 与 helper |
| 沿用已装 Apple Git，缺失则请求 CLT | 省去维护单独的 Git 包 | 共享系统组件，版本和卸载归属不受 Dot Bridge 控制，可能受安装权限影响，不符合已定默认流程 |
| 固定 [Git 源码](https://git-scm.com/install/mac)并自行构建分发 | 能自行控制依赖和签名 | 增加双架构构建、许可和发布工作，不再是直接下载上游二进制 |

**推荐**　以“由选定发行项目官方发布”为口径，优先验证 dugite-native，禁止自动触发 CLT。若仅接受 Git 核心团队原发二进制，或无法通过 macOS 信任检查，将 Mac 私有 Git 列为发布阻塞项。不得自动切成系统安装。

### 企业网络与证书

| 组件 | 依据与边界 |
|---|---|
| 安装器 | [Mac 现在用 curl 并限制 HTTPS 重定向](../../install_mac.sh)。[GitHub 资产 API](https://docs.github.com/en/rest/releases/assets)可返回 302。区分允许的官方交付跳转和备用镜像。Windows 下载器的代理行为待实测 |
| Git | [http.proxy](https://git-scm.com/docs/git-config)可覆盖 `http_proxy/https_proxy/all_proxy`。替换配置层时须重新验证代理、客户端证书和 TLS 后端 |
| gh | [gh HTTP 客户端](https://github.com/cli/cli/blob/v2.107.0/api/http_client.go#L56-L94)经 [go-gh](https://github.com/cli/go-gh/blob/v2.17.1/pkg/api/http_client.go#L50-L74)默认用 [Go HTTP 传输](https://pkg.go.dev/net/http#ProxyFromEnvironment)，支持 `HTTP_PROXY/HTTPS_PROXY/NO_PROXY` 及小写形式。不能据此保证企业单点、PAC 或浏览器 OAuth 全程可用 |
| Python / pip / AI | [urllib](https://docs.python.org/3.13/library/urllib.request.html#urllib.request.getproxies)先查环境，找不到时可查 macOS 系统配置或 Windows 注册表。[ssl 默认信任](https://docs.python.org/3.13/library/ssl.html#ssl.SSLContext.load_default_certs)涉及 OpenSSL 路径，Windows 另加载 CA/ROOT。未验证 Mac PBS 会自动信任企业钥匙串。[pip 代理](https://pip.pypa.io/en/stable/user_guide/#using-a-proxy-server)、[隔离模式](https://pip.pypa.io/en/stable/cli/pip/#cmdoption-isolated)、[证书行为](https://pip.pypa.io/en/stable/topics/https-certificates/)需按实际 venv 版本测试，不能只依赖用户 pip.ini。现有 [AI 白名单](../../swall/backends.py)未列代理变量 |

### 可粘贴到 §1、§2.1、§2.4、§3、W1/W2

- 默认发布独立包。把 §2.1 的“配置 → runtime → 系统 PATH”改为“清单匹配且归属本安装的程序 → 提示修复或安装”。版本最低要求只用于兼容性检查，不能代替固定版本与摘要。在无 Python、无 Git 的系统上，先用原生安装器检查目标和锁，再引导私有 Python 与 venv，完成界面预检后再开向导装 Git/gh。源码安装在读取提交之前从已审阅的引导清单准备私有 Git，将同一入口交给 Windows 快照和 Mac 取 SHA、归档流程。若该分支尚未完成，明确引导改用独立发行包。
- 首装先校验目标，再在同卷受控区解包。Windows 让新引导阶段与快照阶段共享安装锁和本次暂存凭据，目录检查只认可本次登记的 runtime 条目或归属已验证的旧安装，不把任意同名目录加入白名单。临时 Python 不得作为最终 venv 的底层路径。原生引导与升级均应记录本次创建的目录，失败按记录清理。
- 下载只接受清单指定 HTTPS URL，限定经审核的交付跳转、大小、次数和超时，跨主机不转发令牌。核对归档 SHA-256 后再解包。Windows 先探测可信系统目录的 [tar](https://learn.microsoft.com/en-us/windows/tar/)，不从工作目录找同名程序。拒绝绝对路径、越界、重复名、大小写冲突、[Windows 保留名](https://learn.microsoft.com/en-us/windows/win32/fileio/naming-a-file)和[重解析点](https://learn.microsoft.com/en-us/windows/win32/fileio/reparse-points)。限定展开总量，禁止沿链接写入。Mac 仅允许清单审核过、最终仍在包内的相对链接，检查可执行位。参照 [tar 风险](https://docs.python.org/3.13/library/tarfile.html#extraction-filters)和 [ZIP 风险](https://docs.python.org/3.13/library/zipfile.html#zipfile.ZipFile.extractall)设计测试。
- 程序入口用版本化安装记录定位。Mac 按 [dugite 参考实现](https://github.com/desktop/dugite/blob/main/lib/git-environment.ts#L43-L121)验证 `bin/git`、`libexec/git-core`、模板与系统配置需求，清理外来环境后再设可信 `GIT_EXEC_PATH` 等。保留 Dot Bridge 的空模板限制和 P3 隔离。Windows、Mac 的 gh ZIP 依清单分别处理目录层级。任务、托盘、CLI、修复、卸载通知共用解析器，禁止回退到系统同名程序。
- Windows 为 Dot Bridge 发行入口签名，核对有签名组件的预期发布者及有效性。分别记录归档与解出文件的来源标记及系统拒绝类别。Mac 按 [Apple 公证指引](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution)处理 Dot Bridge 入口，测试[带隔离属性的首次下载](https://developer.apple.com/forums/thread/130560)、签名有效性、公证、首次交互和后台启动。遇阻展示证据和修复入口，不自动清 Mark-of-the-Web 或 quarantine，不要求关防护、加排除项或临时重签上游文件。
- 启动参数使用[绝对路径与参数数组](https://docs.python.org/3.13/library/subprocess.html#subprocess.Popen)，明确工作目录、编码和任务 XML/plist 转义。限制路径的是完整解包、备份、venv 和仓库路径预算。超限先提示选择短目录，不改系统长路径策略。验收含中文、日文、空格、单引号、`&`、`%`、`$`、接近长度上限和无登录 shell 的真实用户会话。
- 显式传递经确认的必要代理变量，处理大小写冲突、NO_PROXY 及本地回环，代理认证不得写入命令行、日志、交接单或明文配置。分别探测下载及跳转、pip、Git HTTPS、gh API、设备登录、Python API 和用户所选 CLI。认证失败、代理拒绝、证书不受信、超时分别提示，不禁 TLS 校验。
- 发布矩阵包括 Windows x64、Windows 11 ARM64 的 x64 GUI 与原生 Git/gh 组合、Mac Intel、Apple Silicon 原生及 Rosetta 启动安装器。测试干净机和冲突系统安装、登录后计划任务、唤醒、断网、钥匙串锁定、升级回滚和卸载。先完成用户所选通知与入口清理，停进程，核验归属后才移除文件，未清干净给出可重试路径。验证用户 PATH、Git 配置、其他安装及共享登录保持预期状态。

**剩余风险**　目标设备的应用控制、杀毒策略、TLS 拦截、应用沙箱和 macOS 公证状态依赖实机。未经验证的组合在兼容表标“待验”，不承诺仅解包即可运行。

## 总体建议

两端都用 Astral 的独立 Python 构建和 GitHub 官方的 gh 压缩包。Windows 默认配 MinGit，macOS 优先验证 GitHub Desktop 的 dugite-native。仅在 Dot Bridge 调用 Git 时指定 gh 凭据助手，复用登录前告知用户，卸载保留共享账号。终端助手通过固定的 Dot Bridge 入口验信。版本随 Dot Bridge 发布，另加过期提醒和紧急修复流程。

首版只检测已有的 .NET 和 WebView2。Windows ARM64 先验证 Windows 11 上的 x64 界面，Mac 先验证私有 Git 的签名和未安装 Xcode 命令行工具时的启动情况。发布资产与官方摘要已核对，二进制和端到端兼容性尚未实测。

## 建议固定的归档与官方校验出处

下表记录上游发布资产显示的 SHA-256，按原始归档文件名配对。下载链接取自相应项目的发布资产列表。本次网页工具能读取列表、摘要和链接，无法直接读取这些附件，**未**将校验文件内容与实际下载字节做三方复核。发版前须补齐该步骤，固定核准的摘要，安装时禁止联网替换期望值。

- PBS 选 [Mac 已锁定的构建](../../install_mac.sh)，两项 Mac 摘要与脚本一致。Windows 11 ARM64 试用 x86_64 Python 搭配原生 Git 和 gh，aarch64 Windows Python 一行仅供后续验证。PortableGit、uv、系统安装器和选配 AI CLI 不在默认下载清单。
- Mac Git 选 [dugite-native 发布的 Git 2.56.1](https://github.com/desktop/dugite-native/releases/tag/v2.56.1)，须先过 P6。WebView2 和 .NET 按 P1 只做平台检查。Python 包沿用[构建锁](../../requirements-ui-build.txt)及[运行锁](../../requirements-ui.txt)，本表只列独立运行时。

| 项目及版本 | 官方归档直链 | 官方 SHA-256 出处 | 发布方列出的 SHA-256 |
|---|---|---|---|
| PBS 3.13.18+20261210 | [cpython-3.13.18+20261210-x86_64-pc-windows-msvc-install_only.tar.gz](https://github.com/astral-sh/python-build-standalone/releases/download/20261210/cpython-3.13.18%2B20261210-x86_64-pc-windows-msvc-install_only.tar.gz) | [发布资产](https://github.com/astral-sh/python-build-standalone/releases/expanded_assets/20261210) · [SHA256SUMS](https://github.com/astral-sh/python-build-standalone/releases/download/20261210/SHA256SUMS) | `574ba73ee3938dca850fa6962721f4a4fb93b40c837c7fae8ea09e6a35598ee3` |
| PBS 3.13.18+20261210（仅研究） | [cpython-3.13.18+20261210-aarch64-pc-windows-msvc-install_only.tar.gz](https://github.com/astral-sh/python-build-standalone/releases/download/20261210/cpython-3.13.18%2B20261210-aarch64-pc-windows-msvc-install_only.tar.gz) | [发布资产](https://github.com/astral-sh/python-build-standalone/releases/expanded_assets/20261210) · [SHA256SUMS](https://github.com/astral-sh/python-build-standalone/releases/download/20261210/SHA256SUMS) | `4f9e42ccb80836338c958e5b076e86b5fa50a130290ac88d1ee54c4812c8a79b` |
| PBS 3.13.18+20261210 | [cpython-3.13.18+20261210-aarch64-apple-darwin-install_only.tar.gz](https://github.com/astral-sh/python-build-standalone/releases/download/20261210/cpython-3.13.18%2B20261210-aarch64-apple-darwin-install_only.tar.gz) | [发布资产](https://github.com/astral-sh/python-build-standalone/releases/expanded_assets/20261210) · [SHA256SUMS](https://github.com/astral-sh/python-build-standalone/releases/download/20261210/SHA256SUMS) | `0456916ef8313e4d40a058d37220d164f74826c2cae6f519d0b4329a8474c902` |
| PBS 3.13.18+20261210 | [cpython-3.13.18+20261210-x86_64-apple-darwin-install_only.tar.gz](https://github.com/astral-sh/python-build-standalone/releases/download/20261210/cpython-3.13.18%2B20261210-x86_64-apple-darwin-install_only.tar.gz) | [发布资产](https://github.com/astral-sh/python-build-standalone/releases/expanded_assets/20261210) · [SHA256SUMS](https://github.com/astral-sh/python-build-standalone/releases/download/20261210/SHA256SUMS) | `0507f9185a86ce1178326d63eb55464fc042e27fcdcafab3c0cbbcb3d9adf5b4` |
| MinGit 2.56.1.windows.2 | [MinGit-2.56.1.2-64-bit.zip](https://github.com/git-for-windows/git/releases/download/v2.56.1.windows.2/MinGit-2.56.1.2-64-bit.zip) | [发布正文](https://github.com/git-for-windows/git/releases/tag/v2.56.1.windows.2) | `e9a9cad9be796c049d2bf709aadb728d85615011675b8e0c67548bda66f30d28` |
| MinGit 2.56.1.windows.2 | [MinGit-2.56.1.2-arm64.zip](https://github.com/git-for-windows/git/releases/download/v2.56.1.windows.2/MinGit-2.56.1.2-arm64.zip) | [发布正文](https://github.com/git-for-windows/git/releases/tag/v2.56.1.windows.2) | `84ae1d8b39131a6ad363004a3681cc9fa7490ce8eb82bc4f956fa047a2701caf` |
| dugite-native v2.56.1 | [dugite-native-v2.56.1-238326e-macOS-arm64.tar.gz](https://github.com/desktop/dugite-native/releases/download/v2.56.1/dugite-native-v2.56.1-238326e-macOS-arm64.tar.gz) | [发布正文](https://github.com/desktop/dugite-native/releases/tag/v2.56.1) · [.sha256](https://github.com/desktop/dugite-native/releases/download/v2.56.1/dugite-native-v2.56.1-238326e-macOS-arm64.tar.gz.sha256) | `a882ec6882416b57d212a22bac845ae27944f96cf73453a864f6a12c17863a79` |
| dugite-native v2.56.1 | [dugite-native-v2.56.1-238326e-macOS-x64.tar.gz](https://github.com/desktop/dugite-native/releases/download/v2.56.1/dugite-native-v2.56.1-238326e-macOS-x64.tar.gz) | [发布正文](https://github.com/desktop/dugite-native/releases/tag/v2.56.1) · [.sha256](https://github.com/desktop/dugite-native/releases/download/v2.56.1/dugite-native-v2.56.1-238326e-macOS-x64.tar.gz.sha256) | `3fdb0c2f102fe0273d64b5d5fb77315c19f2b4648a154593723cb9ed98f2bc7d` |
| gh 2.107.0 | [gh_2.107.0_windows_amd64.zip](https://github.com/cli/cli/releases/download/v2.107.0/gh_2.107.0_windows_amd64.zip) | [发布资产](https://github.com/cli/cli/releases/expanded_assets/v2.107.0) · [checksums.txt](https://github.com/cli/cli/releases/download/v2.107.0/gh_2.107.0_checksums.txt) | `c3614688f33174151507c695fecdcf6cb66455106a6c6bcd765d6b1ef71c2135` |
| gh 2.107.0 | [gh_2.107.0_windows_arm64.zip](https://github.com/cli/cli/releases/download/v2.107.0/gh_2.107.0_windows_arm64.zip) | [发布资产](https://github.com/cli/cli/releases/expanded_assets/v2.107.0) · [checksums.txt](https://github.com/cli/cli/releases/download/v2.107.0/gh_2.107.0_checksums.txt) | `1c5eb26bb083ac483871170dfeefb535803b69a327bbebee9b0baa0ca83b3a20` |
| gh 2.107.0 | [gh_2.107.0_macOS_amd64.zip](https://github.com/cli/cli/releases/download/v2.107.0/gh_2.107.0_macOS_amd64.zip) | [发布资产](https://github.com/cli/cli/releases/expanded_assets/v2.107.0) · [checksums.txt](https://github.com/cli/cli/releases/download/v2.107.0/gh_2.107.0_checksums.txt) | `fdaeb8bc75e2af94ef5beb57723c9d7521e546070479dffa370f98de95f006be` |
| gh 2.107.0 | [gh_2.107.0_macOS_arm64.zip](https://github.com/cli/cli/releases/download/v2.107.0/gh_2.107.0_macOS_arm64.zip) | [发布资产](https://github.com/cli/cli/releases/expanded_assets/v2.107.0) · [checksums.txt](https://github.com/cli/cli/releases/download/v2.107.0/gh_2.107.0_checksums.txt) | `91e143fc21df77ec3130b7e68711f71075dd6aae330296f25fc8819a2f574fbe` |
