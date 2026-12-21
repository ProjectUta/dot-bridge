# Dot Bridge 0.12 安装与更新（重做设计，待确认）

## 0. 为什么重做

- 旧版（0.10.2）：Setup 3.2 MB，更新 zip 1 MB。更新只换代码；软件自己发起更新并告诉 Setup 装在哪；手动 Setup 读 Inno 的安装登记找到旧版。
- 0.12 便携版（test.8）的问题：
  - 把运行环境全塞进包里，每次更新都下载完整的 548 MB（Setup 约 400 MB，安装后 1.2 GB，其中 WebView2 占 940 MB）；
  - 去掉了安装登记，手动运行 Setup 时找不到旧版；后来补的“读旧注册表”在迁移后就失效了；
  - 设置窗口的 WebView2 也出了问题。
- 原则：运行环境和代码分开，各装一次。更新只换变了的部分。安装位置由软件自己知道，不靠注册表去找。

## 1. 安装目录布局（一个文件夹，自包含）

| 层 | 内容 | 谁改它 |
|---|---|---|
| 启动器 | `Dot Bridge.exe`、`Uninstall.exe` | 安装 / 更新 |
| 代码 | `main.py`、`swall\`、`bridge-template\`、`docs\`、说明文件、`swall\update_snapshot.json`（本版文件清单和哈希） | 安装 / 更新 |
| 运行环境 | `runtime\cpython\`、`runtime\git-*\`、`runtime\gh-*\`、`runtime\portable.json`（各组件的版本） | 只有组件版本变了才换 |
| 用户 | `config.json`、`data\`、`cache\`、`tmp\` | 只有软件运行时写，安装和更新从不覆盖 |

- 不再自带 WebView2，改用系统的 Evergreen WebView2，见第 4 节。
- 不建计划任务、服务或 Run 键。只在对方软件指定的位置写带标记的最小内容：快捷方式、开机启动快捷方式（可关）、AI 集成段；注册表只写 Windows 标准的安装登记（第 5 节，待确认）。

## 2. 发布产物（每个版本，全部签名）

1. `DotBridge-Setup-X.exe`：完整安装包，含启动器、代码和运行环境，预计约 100 MB。用于第一次安装，或者手动重装。
2. `dot-bridge-windows-X.zip`：**只含代码和启动器**，约 1 到 2 MB。Windows 便携版的软件内更新只下载它。
   `dot-bridge-X.zip` 是 macOS 的包（代码加 `install_mac.sh` 等安装脚本，见 `release/package-manifest-mac.txt`）：用来在 Mac 上安装，所有版本的 Mac（含 0.11 以前的）应用内更新都按这个名字下载它，再运行其中的 `install_mac.sh`，所以名字不能给 Windows 用。release.json 的 `files` 是 Windows 代码包的清单，`mac_files` 是 macOS 包的清单（更新预览用）。
3. `runtime-<组件>-<版本>.zip`：每个运行环境组件单独一个包，比如 `runtime-cpython-3.13.18+<12 位摘要>.zip`（Python 组件的版本带归档与 `requirements-ui*.txt` 的摘要，依赖变了版本也变）。只在组件升级的那个版本发布，之后的版本在 release.json 里引用同一个包。
4. `release.json` 和 `release.json.sig`：已签名。列出版本号、代码文件哈希，以及运行环境各组件的版本、包名和哈希。

## 3. 软件内更新（主路径）

1. 托盘按现有节奏检查签过名的 `release.json`。有新版时提示，你点“更新”才开始。
2. 下载代码 zip。把 release.json 里的组件版本和本机 `runtime\portable.json` 对比，只下载版本不同的组件包。组件都没变时，总共只下几 MB。
3. 每个包都按 release.json 里的哈希校验，再解压到 `data\update\stage\`。
4. 停托盘，然后按文件清单替换启动器、代码和有变化的组件；删掉旧清单里有、新清单里没有的代码文件；失败时整体回滚。这一步沿用 `replace_portable.py`，由运行环境的一份临时副本执行，副本放在 `data\update\` 下（更新从不替换 `data\`），做完自删。卸载的那份副本必须在安装目录外，放在安装目录旁边，卸载对话框里写明位置，做完自删。
5. 重启托盘，显示“已更新到 X”。

**下载规矩：** 只在你点了更新之后，只下载本项目签名发布的包，并且逐个校验。这和下载代码更新是同一件事，不算“偷偷下载运行环境”。

## 4. WebView2 用系统的

- 删除 `runtime\webview2` 和 `WEBVIEW2_BROWSER_EXECUTABLE_FOLDER`，pywebview 走系统 Evergreen WebView2，和旧版一样。
- Setup 结束时和软件启动时都检查系统有没有 WebView2。没有的话，弹出系统原生提示框（中英日三语）问你：“需要 Microsoft Edge WebView2 运行时，是否现在下载安装？”
  - 选“是”：从微软官方地址下载 Evergreen Bootstrapper，核对微软的数字签名后运行，并显示进度；装好后继续启动。这是微软的系统组件，会装到系统位置，由微软自己负责更新，属于“只能装在对方指定位置”的例外，提示框里会写清楚。
  - 选“否”：软件不打开窗口，下次启动再问。
  - 只在征得你同意后才下载，绝不悄悄下载。
- 窗口的用户数据目录仍然放在 `data\webview\` 下，不写 C 盘。

## 5. 手动运行 Setup：Windows 标准安装登记

**登记：** Setup 在当前用户下写一条标准的“应用和功能”登记：`HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\ProjectUta.DotBridge_is1`。不需要管理员权限，这是注册表里唯一写的一项。
- 登记的内容：`DisplayName`、`DisplayVersion`、`Publisher`、`InstallLocation`（安装目录）、`UninstallString`（指向 `<安装目录>\Uninstall.exe`）、`DisplayIcon`。
- Dot Bridge 因此会出现在“设置 → 应用”里，可以从那里卸载。
- 软件内更新成功后，同步改写 `DisplayVersion`。改不了（登记缺失、被另一次 Setup 改写）不算更新失败、不回滚。
- 文件夹整个搬走后（README 允许），软件下次启动时把登记跟到新位置；登记缺失时补写。登记指向的文件夹里仍有一份安装时不动它（每个用户只支持一份）。`Uninstall.exe` 也删掉指向已没有安装的文件夹的登记。
- `Uninstall.exe` 卸载时删掉这条登记。
- Setup 和设置页里写明“会在 Windows 应用列表登记”。

**找已有安装：** 读这条登记的 `InstallLocation`，并确认那个文件夹里确实有 `installed_commit.txt` 和 `main.py`。
- 找到：选目录页直接显示“检测到 Dot Bridge 已安装在 X（版本 a），将升级到 b”，你也可以改到别处。
- 没找到：默认 `<Setup 所在盘>:\Dot Bridge`，由你自己选。选中的文件夹如果已经是一个安装，也按升级处理。
- 不再靠正在运行的程序或快捷方式去猜。

**升级时的复制：**
- 复制前，先停用从这个目录运行的计划任务，再关掉从这个目录运行的程序（现有代码保留）。
- 运行环境各组件按 `runtime\portable.json` 比对，版本相同就跳过不复制，所以升级很快。
- 代码区里清单之外的旧文件，交给软件首次启动时清理（第 6 节）。

**界面语言：** Setup 的语言跟随系统语言。

## 6. 从旧版升级的一次性清理（软件首次启动时自动做）

沿用 bce45b9 已经做好、测试过的迁移，这部分本来就是“导入旧版”，不是补丁。再加两项：

- 删除旧计划任务；删除旧版的 `HKCU\Software\ProjectUta\DotBridge`，只限指向本目录的；
- 旧版的 `ProjectUta.DotBridge_is1` 登记**不删**，交给 Setup 改写成第 5 节的新内容。迁移只负责去掉旧版特有的字段，比如 `DotBridgeRoot` 和指向旧卸载程序的命令；如果这条登记缺失，迁移会补写一条，让“设置 → 应用”里始终有 Dot Bridge；
- 快捷方式改为指向 `Dot Bridge.exe`；
- AI 集成段和 hooks 改成调用 `runtime\cpython`；
- 导入原来的 GitHub 登录，令牌只经过标准输入；
- 按清单删除旧文件，包括 `venv\`；
- **新增：** 删除旧版放在 C 盘的卸载程序目录 `%LOCALAPPDATA%\ProjectUta\DotBridge\`，只删旧登记 `UninstallString` 所指的那个目录，而且要确认里面只有 Inno 卸载文件；
- **新增：** 删除 `runtime\webview2\`（test 版留下的 940 MB）和旧的 `data\setup-webview`；
- **新增：** 汇总只显示一次，失败项可以重试。

## 7. 你这台电脑怎么恢复

按新设计打出的 Setup：
1. 你电脑上的旧登记里已经没有安装目录了（只剩版本号 0.11.0-test.4 和一个 C 盘的旧卸载程序），所以这一次要点“浏览”，手动选 `<原安装目录>`。装好后就有了新登记，以后不用再选。
2. 装完打开，第 6 节自动清理，接上 GitHub 登录，扫描恢复。
3. 之后用软件里的“更新”，几 MB，不用再跑 Setup。

## 8. 验收标准

- Setup 不超过 130 MB；代码更新 zip 不超过 5 MB；安装后（不含用户数据）不超过 350 MB。
- 在临时目录里模拟 X 升到 X+1：运行环境没变时，只下载代码 zip；改了一个组件时，只下载那一个组件包；任何一步失败都完整回滚。
- 手动 Setup 的登记读写，在 Inno 静默模式下用临时 HKCU 测试，或者用静态检查加注册表重定向：首次安装会写登记，升级会改写，`Uninstall.exe` 会删除；登记缺失时让你自己选；登记指向无效目录时也不会误用。
- 在临时目录里用 0.10.2 安装和 test.6 安装各模拟升级一次：清理汇总全部成功，旧文件和 `runtime\webview2` 都删干净，扫描可用。
- 静态检查：注册表只写上面那一条安装登记，不建计划任务，安装目录外只写允许的位置；UI 写死检查保持 0。
- 没有 WebView2 时：先问你，同意后才下载，并核对微软签名；你拒绝时不崩溃。
- 真实设备测试由你来做；我和 Codex 不碰 `<原安装目录>`。

## 9. 这次不做

- 不做差分补丁（只换变了的文件）；代码 zip 本身只有 1 到 2 MB，没有必要。
- macOS 不做便携布局：仍用 `dot-bridge-X.zip` 加 `install_mac.sh`（自己下载固定版本的 Python、建 venv），安装、应用内更新、卸载见 README。
