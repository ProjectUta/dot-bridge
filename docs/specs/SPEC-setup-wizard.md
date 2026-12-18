# 安装引导与 API 后端

API 部分沿用 `SPEC-client.md` §7。运行时方案依据[调研](research-setup-runtime.md)。

## 0. 已定

- 安装脚本先准备 Python、装好 Dot Bridge，再打开安装引导补齐其余前置（Git、GitHub CLI、GitHub 登录、AI 后端）；之后可从 Dot Bridge 设置里重新打开引导（只含第二段）。
- 前置都按"自带一份、只给 Dot Bridge 用"的做法：下载官方固定版本，核对写死的 SHA-256，放进安装目录 `runtime/`，不改系统 PATH、不要管理员、`--remove-files` 卸载时一起删。核对不符即拒装。每个包只用一个官方来源，不加镜像。
- Windows 没有 Python 时由安装器自动安装。
- 12-13 按调研改定：两端 Python 都用 python-build-standalone；Git 凭据只在 Dot Bridge 子进程里生效，不改用户全局配置；终端 AI 助手通过 Dot Bridge 的核对命令验信，不直接跑 git；Mac Git 用 GitHub Desktop 项目的 dugite-native；固定版本先做"随发版更新 + 满 90 天提醒"。
- AI 后端保留三个 CLI（Claude / Codex / Antigravity），另提供一个「模型 API」入口，可接入兼容三种协议的服务。

## 1. 第一段：Python（安装器内，Dot Bridge 启动前）

Dot Bridge 本身是 Python 程序，这一段只能在安装器里用系统自带界面做。

1. Windows（`install_windows.ps1`）：只认本安装 `runtime/` 里已验证、版本和架构匹配的私有 Python（以及显式 `-Python` 指定的开发用解释器）；去掉"系统里有合格 Python 就用"的默认。没有时弹 PowerShell 原生对话框（WinForms），说明"将从 GitHub 下载 Python X.Y.Z（python-build-standalone，约 N MB）放进 Dot Bridge 安装目录，不改 PATH、不写注册表"，用户确认后下载 PBS `x86_64-pc-windows-msvc-install_only.tar.gz`（版本、构建号、SHA-256 写死），核对后用系统 `tar.exe` 解到私有暂存区，检查 `python.exe`、`pythonw.exe`、`venv`、`ensurepip`、`ssl` 可用，再原子移到 `runtime/<包名>`，最后建 venv。之后重装优先用这一份。已有的旧安装（用系统 Python 建的 venv）原样保留、不强制迁移。卸载 `-RemoveFiles` 时随安装目录删除，无需注销。
   - Windows ARM64：pywebview 依赖的 clr_loader 只有 x64，原生 ARM64 Python 不能用；Windows 11 ARM64 用 x64 包在仿真下运行（界面注明），Windows 10 ARM64 不支持、给出说明。
   - 打开引导窗口前检查 .NET Framework 4.8+ 和 WebView2（Win10/11 通常自带）；缺失时原生对话框给出官方下载链接和"重新检测"，不代为安装。
2. macOS：沿用已合入的 python-build-standalone 下载，不加对话框；终端里已有确认与进度。两端用同一个 PBS 版本和构建号。
3. 非交互运行（测试、`-NoTask`、无桌面会话、`-DryRun`）不弹窗：缺 Python 时按参数 `-InstallPython` 决定下载还是直接报错；`-DryRun` 只下载核对不安装。
4. 测试：哈希不符拒装且不留文件；取消不留文件；重装优先用 `runtime/` 里那份；系统里有 Python 也不用（除非显式指定）；旧安装升级不被迁移；卸载清理。验收需在干净的 Windows 上走一遍：无系统 Python、无管理员、断网重试、按两份锁装依赖后 `pip check`、导入 clr / WinForms / webview、由 venv 的 pythonw 打开本地 WebView2 页面完成一次 JS 往返。

## 2. 第二段：引导窗口（安装完成后）

安装脚本装好程序、登记计划任务、托盘和入口之后，打开一个与 Dot Bridge 同风格的 pywebview 引导窗口（`main.py setup`），逐步检测、每步可"重新检测"、可跳过可选项。共五步：使用偏好、Git 与 gh、登录 GitHub、AI 后端、完成。引导没有完成时，从入口或托盘打开 Dot Bridge 都先进引导。窗口里所有安装动作都先给用户看要下载什么、从哪下、多大，确认后才执行。

### 2.0 使用偏好（引导第一页）

1. 语言：中文 / English / 日本語，默认跟随系统语言；选了立即生效，后面各页和 Dot Bridge 都按它显示（写入现有的语言设置）。
2. 转交给哪个软件：只列本机检测到的桌面应用（Claude、Codex、Antigravity）和已可用的 CLI；都没有时显示"暂不设置"，以后在设置里改（写入现有的转交设置）。
3. 默认工作文件夹：选一个文件夹作为之后"添加群组"时预填的关联目录，可不选；添加群组时仍可改。只存路径，不在引导里改动该文件夹。
4. 三项都能在设置里随时修改；设置里有"重新打开引导"。
5. 选了就存，这一页没有"保存"按钮：语言和转交软件点了就存；工作文件夹在选好、清空、离开输入框或按回车时存。存好后在该项旁边显示"已保存"；存不了就在该项旁边写明原因，保留已输入的内容。"下一步"和"稍后再说"先等还没存完的存好。

### 2.1 Git 与 GitHub CLI

1. 检测顺序：配置里的路径 → 安装目录 `runtime/` → 系统 PATH。git 要 2.32 以上；gh 不比版本号，而是检查 `gh auth` 的 status、login、logout 是否支持要用的选项，缺少时提示安装清单里的版本。
2. 缺失时"一键安装"：
   - Windows：git-for-windows 官方 MinGit zip（按主机架构选 64-bit / arm64）；gh 官方 `gh_<ver>_windows_amd64.zip` / `arm64.zip`。
   - macOS：gh 官方 `gh_<ver>_macOS_arm64.zip` / `amd64.zip`；Git 用 GitHub Desktop 项目发布的 dugite-native 固定归档（Apple 芯片 / Intel 各一份，官方摘要），不触发 `xcode-select --install`。前提是在 Mac 上验证签名、Gatekeeper / 隔离属性、内部链接与 `git-remote-https` 可用；验证不过则 Mac 私有 Git 作为发布阻塞项，不自动改用系统 Git。
   - 版本号与 SHA-256 写死在清单文件 `swall/runtime_manifest.json`（安装器里的 Python 常量与它同源并做一致性测试），下载走 HTTPS、只认清单里的 URL，解压到私有暂存区、检查入口和 `--version` 后原子移到 `runtime/<名字>-<版本>/`。实现时 Claude 逐个下载文件亲自核对哈希。
3. 装好后写进配置 `git_path`、`gh_path`。Dot Bridge 所有 git / gh 子进程（安装、群管理、后台扫描、发送、交接核对、卸载通知）走同一个受控启动器：绝对路径启动；子进程 PATH 只含已验证的 Git 目录和必要系统目录；清掉继承的 `GIT_*`、`GH_*`、`GITHUB_TOKEN` 等后再设必要项；保留现有空 hooks、超时、HTTPS 限制。AI 子进程不继承这些设置。
4. 配置隔离：所有 git 调用设 `GIT_CONFIG_GLOBAL=<安装目录内的私有配置文件>`（不含令牌）和 `GIT_CONFIG_NOSYSTEM=1`（MinGit 自带配置会 include Program Files 下的系统 Git 配置）。测试用"只列来源与键名"的配置检查确认没有混入用户或系统配置。
5. 凭据：不运行 `gh auth setup-git`。对 GitHub HTTPS 网络操作，每次在子命令前加 `-c credential.helper=`（先清空）和 `-c credential.https://github.com.helper=!"<gh 绝对路径>" auth git-credential`，只对这次 Dot Bridge 调用生效。

### 2.2 GitHub 登录

1. 检测 `gh auth status --active --hostname github.com --json hosts`（用 2.1 的 gh），按字段判断登录状态与账号，不用 `--show-token`。已登录则直接复用。
2. 未登录时点"登录 GitHub"：运行 `gh auth login --hostname github.com --git-protocol https --web`（其 git 子进程同样走 §2.1 的隔离配置），关闭 stdin、读取并脱敏输出，在窗口里短暂显示一次性代码并打开官方验证页；完成后自动重新检测并显示账号。不记录原始输出。
3. 告知用户：gh 的登录存在系统凭据库，和电脑上其他 gh 共用同一个 GitHub 登录；卸载 Dot Bridge 时不删这个登录。若 gh 退回明文存储（hosts.yml），暂停并说明。
4. 登录账号即后续添加群组时的默认身份（`me`）。
5. 获取一次性代码限时 60 秒，等待授权限时 90 秒，超时后显示原因，可以重新登录。登录进行中显示"取消登录"：点了立即清掉一次性代码，停掉这次登录启动的 gh（连同它启动的进程，不碰电脑上别的 gh），回到未登录，可以马上重新登录。取消时浏览器里刚好已经授权的，以停掉 gh 后重新查到的登录状态为准。窗口关闭时也停掉登录，但不等浏览器打开、不再查登录状态，见 §2.5；Windows 上引导进程意外结束时，gh 由系统一并结束。
6. 同一页显示 Git 提交身份（姓名、邮箱和来源）：先从用户全局 Git 配置导入，没有时用 GitHub 账号名和该账号的 noreply 邮箱。两样都拿不到时不能完成引导。
7. 登录后发现该账号已有设备仓库时，同一页显示"我的设备"卡片，可以连接这台电脑、跳过或重置设备名单，见 [SPEC-devices §4.2](SPEC-devices.md#42-新电脑)。连接与否不影响完成引导。

### 2.3 AI 后端

这一步先问用户"用订阅（CLI）还是 API"，两个入口并列（本机一个 AI 命令行工具都没检测到时只有 API 入口，见下），用户自己选；两种都可以配置，都配了时选一个作为默认，以后在设置里随时切换。选了一种后另一种不再强制，可以跳过。

**CLI**：只列本机检测到的 AI 命令行工具，逐个显示"已登录 / 未登录"。没装的不出现：不列行、不标"未安装"、不给安装按钮，页面文字也不点名任何产品、不劝装。
- 未登录：点"在终端中登录"时先完整显示将要运行的登录命令，用户确认后打开一个新的终端窗口运行它（Dot Bridge 不在后台静默执行命令）。登录后点"重新检测"。
- 一个都没检测到时不显示 CLI 入口和列表，只显示一句中性说明：本机没有检测到可用的 AI 命令行工具，可以使用 API 密钥，或先跳过、以后在设置里修改。
- 检测方式沿用现有 `backends` 的可用性检查。转交去处只列检测到的桌面应用和可用的 CLI。设置里的分析后端只列可用的，只有一处例外：当前选中的后端已不可用时，这一项仍列出、标"不可用"并禁用，用来说明现状。这和"没装的不标灰"不一致，去留见 §5。

**模型 API** 使用一张表单。在下拉菜单中选择 OpenAI Chat Completions（初始默认）、Anthropic Messages 或 Gemini generateContent，再填写 HTTPS 基础地址、模型名和密钥。
- 三种协议都允许自定义服务地址。地址填到版本前缀，拒绝已附加操作路径的完整端点。切换协议或更改地址时清空密码框。
- 测试和保存前分别确认目标主机。测试只发最小请求，显示成功或错误原因。保存配置不会自动切换默认分析后端。
- key 只存系统凭据库：Windows 凭据管理器（`CredWriteW`/`CredReadW`，ctypes，不新增依赖）、macOS 钥匙串（`/usr/bin/security add-generic-password` / `find-generic-password`）。不写 `config.json`、不进日志、不进交接单、不回显；界面只显示"已保存（尾号 xxxx）"。可删除。
- 每种协议保存一份模型和基础地址配置。沿用原协议 ID 和系统凭据，改地址须重新输入密钥。
- 页面写明：API 按用量计费；信件内容会发给所选服务商。

**暂时跳过（不用 AI 分析）**：给暂时不想用 AI 分析的人。点"暂时跳过"时先说明后果并要用户确认：
- 后端记为"不使用 AI 分析"（`ai_backend: "none"`），设置里随时可以改成 CLI 或 API。
- 新信照常收进 Dot Bridge、照常显示原文和改动；不跑 AI 分析，也不弹分析结果卡片。
- 不靠 AI 的本地检查照常执行并照常拦截：成员名单、改动范围、仓库告警、协议版本、回执还原等。
- 信件可以直接转交给所选软件；信上、交接单开头写明"未经 AI 分析，请自己核对内容"（三种语言）。
- 不能默认就是跳过：全新安装默认停在选择页，必须用户主动点。

### 2.4 终端 AI 助手核对交接（不再直接跑 git）

1. 新增 `main.py verify-handoff --id <交接编号>`：从本机受控记录取群、分支、文件、已审提交和原信指纹，用 Dot Bridge 的 Git 拉取并核对（含"只把本人回执还原后再比"），返回 匹配 / 仅回执变化 / 不符 / 无法验证。不接受任意路径、URL、git 参数。失败一律让用户回 Dot Bridge 重新审核。
2. 交接单、会话报告里的核对步骤改为给出这条命令（PowerShell / Mac 各自正确引用的绝对路径），三种语言同步；不再要求助手运行 `git fetch`、`git rev-parse`、`git hash-object`。
3. 用户系统里没装 Git 也能完成交接核对。整仓群的"已审后快进合并"另给受控入口，只在用户确认后对本次已审提交做 ff-only，分叉即停。

### 2.5 完成

汇总各项状态（必需：Python、Git、gh、GitHub 登录、Git 提交身份；AI 后端要选好一个可用的，或确认跳过）；显示各私有运行时的版本和上游发布日期，满 90 天提示"建议更新 Dot Bridge"。点"完成"后记下引导已完成（`data/setup.json`），关闭引导并打开 Dot Bridge，没有群组时直接打开"添加群组"。必需项未通过不能完成，但可"稍后再说"退出，下次打开 Dot Bridge 时再继续。引导窗口没有系统标题栏，右上角放最小化键和关闭键，样式和离窗口上边、右边的距离（各 16 逻辑像素）与侧边栏顶栏的相同，标题行和窗口窄到左栏移到上方时的左栏第一行都给它们留出位置；标题区和左栏顶部的 Dot Bridge 标识区按住可拖动窗口，在按钮上按下不拖；这两处的文字不能选中（否则在选中的文字上按住拖会变成拖文字，窗口松开后仍跟着鼠标）。最小化键把引导收进任务栏或程序坞，下载、登录进行中也可以；从任务栏或程序坞点回，或再次运行 `main.py setup`，都会还原并切到前台。关闭键与"稍后再说"完全相同，提示写明稍后可继续。确认对话框打开时遮罩盖住整页（包括"稍后再说"和两处拖动区），对话框在窗口按钮那一行下面，按住这一行可以拖动窗口；右上角这两个键在遮罩之上：最小化键照常可用，关闭键置灰，用对话框自己的取消、关闭键或 Esc 关掉对话框后恢复；"我的设备"确认连接后，对话框要等后台的联网操作结束才关。每一步都显示"稍后再说"：第 1 步改过但未保存的转交和工作文件夹先保存（保存失败时窗口不关，把原因滚到眼前，原因下面注明"稍后再说"或关闭键将不保存这些更改；再点一次就直接关闭），然后由后端关闭窗口；下载安装或"我的设备"连接此电脑进行中不能点；GitHub 登录进行中可以点，后端先取消登录再关；偏好还在保存时可以点，先等存好再关。用别的办法关掉窗口（任务栏、Alt+F4、macOS 的退出）时，进行中的登录同样取消。"上一步"从第 2 步起显示，"完成"只在最后一步显示。

## 3. API 后端接入分析

1. 新增后端 id：`api-anthropic`、`api-openai`、`api-gemini`，与现有 CLI 后端同列在 `backends` 里，设置里可选。
2. 同一套提示词、输出 schema 和本地复验（`SPEC-ai-backend.md`）；API 请求要求 JSON 输出（各家的结构化输出参数），返回后照常本地校验，不合格按现有失败处理。
3. 超时、重试、并发沿用现有分析设置；网络错误、401/403、429、余额不足给出可读错误，不重试 401/403。
4. 只用标准库 `urllib.request`（HTTPS，系统证书），不新增依赖；不读代理以外的环境变量注入 key。
5. 测试：用假服务器覆盖三家请求格式、错误映射、schema 不合格、key 不进日志与异常文本、凭据库读写（Windows/Mac 各自 mock）。

## 4. 工作包

- **W1 Windows Python（Codex）**：§1（PBS、原生对话框、.NET / WebView2 检查、ARM64 规则），安装器 Python 常量与 `runtime_manifest.json` 同源。
- **W2 运行时工具与检测后端（Codex）**：§2.1、§2.2、§2.3 CLI 检测部分的后端接口（`main.py setup` 的 API：检测、下载安装、登录流程、打开终端），受控 git / gh 启动器与配置隔离、按次凭据，`git_path`/`gh_path` 全程生效，卸载清理，90 天提醒数据。接口写进 `API-client-v2.md`。
- **W3 API 后端（Codex）**：§2.3 API 部分与 §3，含凭据库。
- **W5 交接核对命令（Codex）**：§2.4。
- **W6 不用 AI 分析模式 + 偏好接口（Codex）**：§2.3 "暂时跳过"的后端行为（扫描、显示、转交、交接单文字、设置切换）；§2.0 三项偏好的读写接口和"默认工作文件夹"预填；接口写进 `API-client-v2.md`。
- **W7 发布包与给 AI 的安装指令（Codex）**：见 §6。
- **W4 引导窗口界面（Antigravity）**：§2 全部页面（含 §2.0 偏好页、"暂时跳过"），深浅色；设置里"重新打开引导"入口。依赖 W2、W3 的接口。
- 顺序：W1、W3 并行 → W2（与 W1 同改安装器）→ W5、W6 并行（文件不重叠时）→ W4；W7 可与 W5/W6 并行。每包配"改回去就失败"的测试；Windows 全套由 Claude 跑，Mac（含 dugite-native 验证）请 成员 B。

## 5. 待定

- 固定版本已定，写在 `swall/runtime_manifest.json`：PBS CPython 3.13.18+20261210、MinGit 2.56.1.windows.2、dugite-native Git 2.56.1、gh 2.107.0。
- 自动的"上游有新版"检查放到 M7 更新源时再做。
- 设置里当前选中的分析后端已不可用时（§2.3）：保留"列出并标'不可用'"，还是不列、改在别处说明当前后端已不可用。

## 6. 公开仓库的安装包与"给 AI 的安装指令"（已定）

1. 安装包：每次发版在 dot-bridge 的 GitHub Release 挂一个安装包 zip（由 `release/release.py` 按打包清单从该版本提交生成），附 SHA-256。README 开头给出下载、核对、解压、运行安装器的命令（Windows PowerShell、macOS 终端各一段）。
2. 给 AI 的安装指令：单独一个文件（如 `INSTALL-WITH-AI.md`），同时作为 Release 附件可单独下载，用户可以把它放在仓库最显眼处。内容是一段可整段复制给自己的 Claude / Codex / Antigravity 的话：只从官方 Release 地址下载、核对 SHA-256、只运行安装脚本、遇到确认窗口交给用户点、不改其他系统设置、出错就停下把输出给用户看。指令里写明此时安全墙还没装好。
3. 两样都随版本更新；版本号和 SHA-256 由发布脚本写入，不手填。

## 7. Windows 安装程序与逐步的 AI 安装（已定）

起因：已装过的人跑 README 的一键命令，会被装成第二份并顶掉原安装的计划任务；普通用户也更习惯双击安装程序。决定：Windows 出 `DotBridge-Setup-<版本>.exe`，**不做代码签名**（README 配图说明 SmartScreen"更多信息 → 仍要运行"）；Mac 暂不出安装包，仍用命令 + AI 逐步安装。

### 7.1 已有安装检测（两个安装脚本共用规则）

- 一个用户只有一份。检测依据：Windows 读计划任务 `GroupchatSafetyWall` 指向的 `main.py` 所在目录，并核对该目录的安装标记；Mac 读本安装的 LaunchAgent 记录。另在安装成功后写一处位置记录（Windows `HKCU\Software\ProjectUta\DotBridge` 的 `InstallDir`；Mac 沿用现有安装记录），检测时两者都看，不一致时按计划任务 / LaunchAgent 为准并提示。
- 新增只读查询：`install_windows.ps1 -Detect`、`install_mac.sh --detect`，输出一行 JSON：`{"installed": true|false, "dir": "...", "version": "...", "commit": "...", "backend": "...", "tray": true|false, "pending": true|false}`，不改任何东西。`pending` 表示还没有确认用哪个后端。Windows 另有 `desktop_shortcut`。exe 和 AI 都用它。
- 未指定目录时：检测到已有安装 → 在原位置升级（交互时先显示"将在原位置升级 <目录>"，回车继续）；没有安装 → 交互时问"安装到哪里？回车使用默认位置 <默认>"，非交互用默认位置。
- 指定了目录且与已有安装不同 → 报错停止："已安装在 <目录>，每个用户只能有一份。升级请省略目录或指定 <目录>；换位置请先卸载。"
- 后端：`-Backend` / `--backend` 增加 `none`（先跳过，到引导里再选，等同 §2.3"暂时跳过"）；交互选择增加"4) 先跳过"。升级时仍沿用已配置的后端。全新安装且非交互、未指定后端时，不再报错，按 `none` 处理并在输出里写明，同时标为待确认，引导里仍要选择或确认跳过。
- 语言：`-Language` / `--language`（zh、en、ja）决定这次的提示用哪种语言，全新安装时还存为界面语言。规则见 [SPEC-i18n §5.1](SPEC-i18n.md#51-用哪种语言)。

### 7.2 exe 安装程序（Inno Setup）

- 用 Inno Setup 6.7.4（固定版本，编译机安装，官方 jrsoftware.org 下载）。按用户安装，`PrivilegesRequired=lowest`，不弹 UAC。界面语言：简体中文、English、日本語（简体中文翻译文件随仓库附带并注明来源与许可），开头预选系统语言，都对不上时预选 English。所选语言经 `-Language` 交给安装脚本，全新安装时存为 Dot Bridge 的界面语言。
- 页面：欢迎 → 安装位置（启动时运行内置的检测；已安装则显示"将在原位置升级 <目录>"且不可改，否则默认位置可浏览更改）→ 选项（登录时启动托盘、在桌面放快捷方式，全新安装时默认都勾选；升级时显示原设置，桌面快捷方式只有仍在使用时才勾选）→ 安装（进度条 + "可能需要几分钟"，后台隐藏窗口运行发行包里的 `install_windows.ps1 -Language <语言> -InstallDir <目录> -InstallPython [-Backend <后端>] -Tray|-NoTray -DesktopShortcut|-NoDesktopShortcut`，完整输出写入日志文件；全新安装给 `-Backend none -PendingChoice`，升级时后端未定或已跳过就不给 `-Backend`，由安装脚本沿用原设置）→ 完成（勾选"启动 Dot Bridge"，全新安装时打开安装引导）。
- 比已装的版本旧时先问是否降级，默认否。
- 安装失败：显示安装脚本给出的原因和日志位置，可以重试或打开日志，不留下半装状态（沿用安装脚本现有的回滚）。自检失败（退出码 3）时附上自检的最后几行输出。
- exe 内嵌的就是同版本发行 zip 的文件，展开到临时目录再交给安装脚本；所有现有检查（私有 Python 的 SHA-256、目录归属、链接检查）照常生效。
- 卸载：在"设置 → 应用"注册"Dot Bridge"卸载项，调用安装目录里的 `uninstall_windows.ps1`，默认保留程序、配置和数据，也不通知群组。卸载时询问是否一并删除，选"是"后在脚本窗口里输入完整目录才删。exe 自己不另外记录或删除文件。
- 发布：`release.py` 增加 `--setup-exe <ISCC 路径>`（可选；不给就不出 exe），产出 `DotBridge-Setup-<版本>.exe` 与 `.sha256`，挂到 Release。README 把 exe 放在安装第一项，命令安装放第二项，AI 安装第三项。
- 测试：exe 编译由 Claude 在本机完成并实际跑一遍全新安装 + 升级 + 卸载；自动测试覆盖 `.iss` 的关键设置（按用户安装、调用参数、卸载调用）、检测输出、目录不一致报错、`none` 后端。

### 7.3 逐步的 AI 安装指令

`INSTALL-WITH-AI.md` 改成分步流程，要求 AI 每次只问一个问题、等回答再继续：
1. 确认系统；下载并核对 SHA-256、解压（此时还没安装）；运行 `-Detect` / `--detect`。
2. 已安装：告诉用户位置、版本、后端，问"在原位置升级吗？"；未安装：问安装位置（给默认值）。
3. 问 AI 后端：Claude / Codex / Antigravity / 先跳过，也可选三种 API（升级时可选沿用原设置）。
4. 问是否登录时启动托盘。
5. 汇总所有选择请用户确认后，带全部参数非交互运行安装脚本。
6. 任何系统确认窗口由用户自己点；出错立即停下，把输出给用户看；不改 PATH、不装别的软件。
7. 装完告诉用户安装引导窗口已打开，其余在窗口里完成（Windows 用户也可改用 exe）。
三种语言同步，版本号和 SHA-256 仍由发布脚本写入。

### 7.4 工作包

- **W8（Codex）**：§7.1 两个安装脚本的检测、目录询问、`none` 后端、位置记录；§7.2 `.iss`、release.py 的 exe 步骤、卸载项；§7.3 指令改写与 README 安装章节。测试同上。发布前用固定版本的 Inno Setup 编译并实测。
