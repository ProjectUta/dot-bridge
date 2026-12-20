# Dot Bridge 托盘 · 最初版（P0-a）

依据：SPEC-client §3、§9、§11 P0；SPEC.md §10（判定、`tray.json` 读者、`tray.lock`）。

**分两步做**：第一步（§1–§7）托盘进程本身，手动 `main.py tray` 可跑；第二步（§8）开机自启动、安装时问、卸载清理，先把 安装保护改动 合进本分支再做（已定）。设置窗口、显示方式（常驻 / 只在有事时显示）、本体坏了的系统通知、深浅色自动切换也留到 P0-b。

**暂停提醒和灰色图标这一版不做**（已定）：不写 `pause_until_wall`，扫描不改，菜单里没有暂停。`verdict.pause_until` 等已有的读者代码不动（没有写者，它永远返回 None）。

## 1. 进程

- `main.py tray`：和 `health` 一样**在读 config.json 之前分派**（config 坏了托盘也要起来、显示红色）。只用标准库，加上 Mac 上已有的 pyobjc（requirements-ui.txt 里已锁定）；**不新增任何依赖**（不用 pystray、Pillow）。
- 单实例：`swall.health.hold(data/tray.lock)` 拿不到 → 立刻以 0 退出，什么都不写。
- 不写 git、不 fetch、不拿 `scan.lock`、不 import `swall.scan`/`webui`/`analyze`。只读 `data/health.json`、`data/tray.json`、`data/state.json`（待审集合），只写 `data/tray.json`。
- Windows 用 `pythonw`（没有控制台窗口）；Mac 一启动就设 `NSApplicationActivationPolicyAccessory`（不进 Dock）。
- 代码放 `swall/tray/`：`core.py`（与平台无关：状态、闪烁、菜单动作、`tray.json`、门铃接收）、`win.py`（ctypes：隐藏窗口 + `Shell_NotifyIconW` + `TrackPopupMenu` + 消息循环）、`mac.py`（pyobjc：`NSStatusItem` + `NSMenu`）。`core.py` 必须能在没有图形环境时导入和单测。

## 2. 写 `data/tray.json`

字段按 `verdict.tray_status()` / `_borrowed_anchor()` 的读法写（以代码为准，对不上就改写者不改读者）：

- `status`：`"ok"`；平台层导入失败时写 `"import_error"` 和 `error`（原文截 200 字）后以非 0 退出。
- `last_check`：`swall.health.now()` 的结果。启动时、每次重新判定时、至少每 `health.TRAY_WRITE_EVERY`（120 s）写一次。
- `code`：`health.install_code(<安装根>)`。
- `starts`：本次启动的墙钟时间追加进去，只保留 `health.STARTS_WINDOW` 内的。
- `icon_ok`：图标真的加上了（`Shell_NotifyIconW(NIM_ADD)` 成功 / `NSStatusItem` 建好了）为 `true`。Windows 收到 `TaskbarCreated` 广播（Explorer 重启）时重新加图标并更新这个值。改显示缩放时 Explorer 也发这条广播，这时图标还在、`NIM_ADD` 会失败，改用 `NIM_MODIFY`，成功也算加上了。
- `port`：门铃 UDP 端口（§4）。
- `hotkey_failed`（Windows）：全局快捷键被别的程序占着、没注册上时写那个组合键（如 `"Alt+Z"`），注册上或关掉快捷键时去掉。`drawer_data` 的 `hotkey_ready` 看它：占着的就不在页面上提示。窗口看到这个字段变了就刷新页面（tray.json 别的变化不刷新）。
- 用 `swall.state.write_json`（原子替换，已处理 Windows 被读者打开的情况）。读用 `swall.health.read`。写之前先读，保留不认识的键。

## 3. 判定与图标

- **只从 `verdict` 取**，不另算。和 `main.py health` 用同一个入口（`verdict.one_shot` 等，照 `health_command` 的调用方式）；托盘自己的锚点、迟滞等（verdict 注释里的"B1"）这一版不做，在代码里留 TODO。
- 三种图标，优先级从高到低：
  1. **红**：判定里有红色。
  2. **琥珀点**：`attention.letters + attention.warnings > 0`（来自 health.json，判定给出的数字；数字是旧的也照样显示）。
  3. **正常**：其余情况，包括"正在确认"和只有提示。
- **闪烁**：待审集合里出现了托盘上次"看过"之后的新项时，**整个图标**亮灭交替：琥珀点图标和空白（全透明）图标每 0.5 s 交替（已定）。待审集合 = `state.json` 里各仓库队列的 (仓库, 文件名, 指纹) 加告警路径（读法照 scan.py 第 6 步记录"上次启动时待审集合"的那段代码，抽一个只读函数共用，不复制）。左键点击、待审清空时停止闪烁并把当前集合记为"看过"（存在 `tray.json` 的 `seen`）。红色时不闪。
- **悬停文字**：`verdict.first_line(...)` 去掉 `[bridge] ` 前缀，按界面语言写；有待审时后面接"；待审 N 封"。Windows 的提示最多 127 个 UTF-16 单元，放不下时待审封数移到最前（"待审 N 封；"），后面的状态行截断并以"…"结尾，保证封数总能看到，中文也一样。macOS 没有这个上限，不截断。
- 图标文件：新写 `docs/icon/make_tray_icons.py`（只用标准库，复用 `make_icon.py` 的函数），由 `dotbridge-vase.json` 生成：Windows `swall/web/tray/{normal,amber,red}{,-dark}.ico`（16/20/24/32/40/48 档；角标是右下角实心圆点，红色时整个图标染红）；Mac `swall/web/tray/mac-{normal,amber,red}.png` 和 `@2x`（单色模板图，叶子挖空；琥珀加实心点；红色由代码设 `contentTintColor = systemRed`，模板图本身不变）。生成的文件提交进仓库，`tests/test_icon.py` 照现有做法核对和源稿一致。
- 深浅色：这一版 Windows 启动时按注册表 `SystemUsesLightTheme` 选一套就行，Mac 模板图自动跟。
- 闪烁的灭相在 Windows 使用两套主题共用的全透明 `blank.ico`，在 Mac 清空固定宽度状态项的图像。两端都保留点击区域。

## 4. 门铃（不轮询）

- 托盘绑 `127.0.0.1` 上的 UDP 随机端口，写进 `tray.json` 的 `port`。后台线程 `recvfrom`；收到任何数据报（内容忽略、不解析）都只是"去重读一次状态"，转到 UI 主线程执行（Windows `PostMessage` 自定义消息；Mac `performSelectorOnMainThread`）。1 秒内多次门铃合并成一次。
- 实现 `swall.health.ring(data)`（现在是空函数，`finish()` 已经在调）：读 `tray.json` 的 `port`，向 `127.0.0.1:port` 发 1 字节，超时 0.2 s；任何异常都吞掉，绝不影响扫描。只用标准库。
- 切换界面语言、第一次存下界面语言时也敲门铃，托盘马上用新语言重画提示。
- 除门铃外只有一个 60 s 定时器（重判、写 `last_check`）。另外：Windows `WM_POWERBROADCAST`（`PBT_APMRESUMEAUTOMATIC`）、Mac `NSWorkspaceDidWakeNotification` 时立刻重判。

## 5. 点击与菜单

- **左键**：停止闪烁 → 启动 `main.py ui --stay`（同一个解释器；Windows 用 pythonw，`DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP`；Mac `start_new_session=True`，参数和环境照扫描启动 ui 的那段代码，抽成共用函数）。`ui.lock` 已被持有（窗口开着）时这一版什么都不做（"跳到最前面"留到 P1）。
- `main.py ui --stay`：只有一点改动——没有待审时**不自动关窗**，空状态的副标题换成安全墙状态那一行（`verdict.first_line` 去前缀）。后端在 `get_state`（或现有的初始数据接口）里多给 `stay: true` 和 `status_line`；`app.js` 只改逻辑（`stay` 为真时跳过自动关闭、副标题用 `status_line`），**不改样式和布局**。不带 `--stay` 时行为完全不变。
- **右键菜单**（文字走 `swall.i18n`，中 / 英 / 日三套，语言取 `settings.json` 的设置，没存过时用系统显示语言，同审核窗口）：
  - 展开或收起侧边栏（同左键；只在 Windows，macOS 的菜单不重复左键的功能）
  - 立即扫描：启动 `main.py scan`（同上的分离方式）；扫描自己的锁会挡住重复。
  - 退出 Dot Bridge：窗口和图标都消失，不再扫描，直到下次打开（§18）。不改登录时启动的设置。

## 6. 不能做的（安全）

- 托盘不读信件正文、标题、分析结果；悬停和菜单里只有数字、时间和判定文字。
- 不开任何监听在 `127.0.0.1` 以外的端口；门铃的数据报内容不用。
- 启动子进程只用固定参数（`ui --stay`、`scan`），不拼来自文件的字符串。

## 7. 验收

- 新单测（`tests/test_tray.py`，不需要图形环境）：图标状态三种优先级；闪烁的开始 / 停止条件；`tray.json` 写出后 `verdict.tray_status(data, now)` 在托盘健康时返回空列表；门铃 `ring()` 能唤醒接收端、端口不在 / tray.json 坏了时不抛异常；单实例（第二个 `hold` 拿不到）；`ui --stay` 的后端字段。每个测试改回去会失败。
- 全套 `python -m unittest` 通过（Windows；Mac 由 成员 B 跑）。
- Windows 实机：图标出现在通知区域，三种状态都能看到（可用假的 health.json），左键开窗、空队列不关、右键菜单各项可用，Explorer 重启后图标回来；记录托盘进程内存（工作集）。
- README "安全墙状态与托盘"一节补上怎么手动启动托盘和菜单说明；SPEC.md 加一小节指向本文件。

## 8. 开机自启动（第二步）

已定：登录时启动只管登录那一刻，开关它不影响当前的托盘；程序在不在运行见 §18。Windows 卸载先核对桌面记录再通知，即使缺安装文件也按记录清理；记录异常时警告并保留入口和托盘任务，继续其余卸载步骤。

- **一个开关**：`data/settings.json` 的 `tray_enabled`，含义是登录系统时启动 Dot Bridge。安装脚本、设置里的"开机时启动"、`main.py tray --enable/--disable` 改的都是它，并同时注册 / 注销启动项，不启动也不停掉当前的托盘。
- **Windows**：单独一个登录时运行的计划任务，名字 = 扫描任务名 + `-Tray`（默认 `GroupchatSafetyWall-Tray`），当前用户、只在登录时、`pythonw -I main.py tray`、工作目录安装目录；失败时 1 分钟后重启、最多 3 次；不设执行时限。写法照现有扫描任务的 XML 方式和归属检查（安装记录里记下这个任务）。
- **Mac**：单独一个 LaunchAgent，Label = 扫描的 Label + `.tray`；`RunAtLoad`；`KeepAlive` = `{SuccessfulExit: false}`（崩了才重启，主动关闭不拉起）；`ProcessType Interactive`；`venv/bin/python -I main.py tray`。归属检查、plist 摘要照扫描 LaunchAgent 的做法。
- **安装时问**："登录系统时自动启动 Dot Bridge 吗？[Y/n]"，默认是。
  - 参数：Windows `-Tray` / `-NoTray`，Mac `--tray` / `--no-tray`。
  - 非交互运行（没有终端，或 AI 代装）两者都没给 → 报错退出并说明要让人选，跟 `-Backend` 一样。
  - 重装 / 更新：已有 `tray_enabled` 的保持原值不问；没有这个键的老安装，交互时问一次，非交互时必须给参数。
  - 开了：写 `tray_enabled: true`、注册启动项。关了：写 false、删启动项。
  - 要不要现在就启动：全新安装照这个选择；升级照升级前恢复（§18），已有托盘先停掉再起，让新代码生效。
  - 干跑（`-DryRun`/`--dry-run`）照样列出这些步骤、不做。
- **卸载**：先删扫描的计划任务 / LaunchAgent，再停托盘进程（只认本安装的，规则同停扫描和审核窗口）：反过来的话，中间那次扫描会当托盘是意外停止，又把它启动。再删托盘的计划任务 / LaunchAgent；不加 `-RemoveFiles` 时也删。干跑列出。
- **托盘进程退出时**：都不改设置；在 `tray.json` 里写下为什么退出（§18）。
- **入口"Dot Bridge"**：点它 = 托盘没在跑就启动托盘（与 `tray_enabled` 无关，不改设置）并打开侧边栏；托盘已在跑就只管窗口。用一个命令 `main.py open` 实现，入口只调它。
  - Windows：当前用户开始菜单 `Programs\Dot Bridge.lnk`，目标 `venv\Scripts\pythonw.exe`，参数 `-I "<安装目录>\main.py" open`，图标 `swall\web\app.ico`。用 PowerShell 的 `WScript.Shell` COM 建。后来另在当前用户桌面放一个相同的 `Dot Bridge.lnk`（可设置，`desktop_shortcut`），两个都写上审核窗口的 AppUserModelID，见 SPEC.md §6。
  - Mac：`~/Applications/Dot Bridge.app`（用户级，不要管理员权限）：最小的 app 包，`Contents/MacOS/Dot Bridge` 是一段 shell 脚本 exec `venv/bin/python -I main.py open`，`Info.plist` 设 `LSUIElement`、图标由 `dotbridge-vase.json` 生成 `.icns`（标准库生成，或安装时用系统自带的 `iconutil`）。
  - 记进安装记录；卸载时删掉（只删本安装建的、内容对得上的）。干跑列出。
- **测试**：`test_install_config` 一类的安装测试补上：交互默认开、`-NoTray`、非交互不给参数报错、老安装保持原值、干跑不写、卸载删任务和入口；`main.py open` 两种情况；`--enable/--disable` 改设置。Windows 实机：重新运行安装 → 注销再登录后托盘自己出现；关掉"开机时启动"后再登录不出现。

## 9. 窗口切到最前面；接上 P1 完整客户端

v2 的 Windows 托盘在取得窗口锁后预热抽屉和群聊卡片。首次从 Dot Bridge 入口启动时由同一个托盘进程接收首次显示请求。已有独立窗口持锁时，托盘继续向原窗口投递请求。当前窗口生命周期、动效与刷新行为见 [v2 客户端规格 §2.1](SPEC-client-v2-rebuild.md#21-窗口外壳swallwebuipy)。

**窗口切到最前面**（已定）：托盘左键、托盘菜单"打开审核窗口"、`main.py open` 在 `ui.lock` 已被持有时，不再什么都不做，而是把已开的窗口切到最前面，不改窗口当前的模式（弹窗 / 完整客户端）。
- Windows：从 `data/ui.lock` 读 pid（用 `health.read`，pid 必须还活着，且是本安装的 pythonw，规则同安装脚本认进程），`EnumWindows` + `GetWindowThreadProcessId` 找到这个 pid 的可见顶层窗口；最小化时 `ShowWindow(SW_RESTORE)`，再 `SetForegroundWindow`。托盘进程刚收到用户点击，有前台权限；`main.py open` 是用户从开始菜单启动的，也有。失败时静默。
- Mac：`NSRunningApplication.runningApplicationWithProcessIdentifier_(pid).activateWithOptions_(NSApplicationActivateIgnoringOtherApps)`。
- 抽成 `desktop.focus_review(data) -> bool`，托盘和 `open` 共用；单测桩掉平台调用，覆盖 pid 缺失 / 已死 / 不是本安装 / 找到窗口四种情况。

**合并客户端（P1）进本分支**，依据 `docs/specs/SPEC-client-P1.md`。冲突照下面合：
- `main.py`：`ui` 同时有 `--stay` 和 `--client`；`--client` 隐含不自动关。
- `webui.py`：只留一套"空了不自动关"的逻辑——P1 的 `close(auto=...)` + `_empty` + `_stay`；P0 的 `stay` 并进去（`Api(stay=..., client=...)`，`_stay = stay or client`）。空状态的状态行改用 P1 的 `client_status()`（同样来自 verdict），`get_state` 不再单独算 `status_line`，或保留但和 `client_status().line` 同源，二选一，别两份。
- `app.js`：P0 的两处（空状态显示状态行、`stay` 时不自动关）和 P1 的挂钩（展开把手、"群组：发件人"、`window.DotBridgeApp`）都留；自动关只在一处判断。
- `state.py`：`FileLock` 同时有 P0 的 `observed_active(read=...)`（托盘只读观察）和 P1 的 `wait=`。
- `scan.py`、测试：自动合并后核对。

**托盘接 P1**（SPEC-client 已定）：
- 托盘左键：图标在闪（有新信）→ `ui --stay`（弹窗，进审核视图）；不闪 → `ui --client`（完整客户端）。菜单"打开审核窗口"始终 `ui --stay`。
- `main.py open`（开始菜单 / Dot Bridge.app）→ `ui --client`。
- 窗口已开 → 只切到最前面（上面）。
- `desktop.launch` 增加 `"client"`。

**P1 设置面板加一项**"常驻托盘并开机启动"（开关）：读 `settings.json` 的 `tray_enabled`；切换时调用和 `main.py tray --enable/--disable` 同一个函数（`core.configure_startup`），当前的托盘不动，走写操作锁，失败时把错误显示在面板里并回到原值。文字放 `client.js` 自己的 I18N 表（中 / 英 / 日）。"托盘显示方式"不加。

**测试**：两边原有测试都要过；新增：左键按闪 / 不闪启动不同命令；`open` 启动 client；窗口已开时只 focus 不启动；设置开关调用 `configure_startup` 且失败时回滚显示。

## 10. 实测后的修改（已定）

1. **记住窗口模式**：窗口关闭时（以及在弹窗 ⇄ 完整客户端之间切换时）把当前模式写进 `data/settings.json` 的 `window_mode`（`"popup"` / `"client"`），走写操作锁。托盘**不闪时**左键、`main.py open`（开始菜单 / Dot Bridge.app）按 `window_mode` 打开（`popup` → `ui --stay`，`client` → `ui --client`；没有记录时 `client`）。**有新消息**时一律缩小版弹窗：托盘在闪时左键、扫描自动弹窗、菜单"打开审核窗口"。窗口已开时照旧只切到最前面。
2. **去掉琥珀点**：图标只有正常和红两种；有待审但已看过时就是正常图标。闪烁 = 正常图标和空白交替。删掉 `amber*.ico`、`mac-amber*.png` 及生成器、测试里的对应部分。
3. **切换键**：
   - 弹窗的"展开"把手：竖向位置不变（左边缘中部），紧贴窗口最左边缘、不留空隙，不压住正文卡片，箭头朝外（←）。
   - 完整客户端的"收起"：从顶栏移走，改成窗口**最右边缘**、竖向居中的细长条（约 14–16px 宽、60–80px 高，悬停时略加宽、高亮），箭头朝里（←，指向窗口内部），悬停提示"收起为弹窗"。深浅色都要可读。只改 `client.js` / `client.css` 的位置和样式，行为不变。
   - 两个把手都用"贴边滑出"：平时只露出贴着窗口边缘的一条细边（约 4–6px），鼠标靠近或悬停时向窗口内侧滑出到完整宽度（约 0.15s 过渡），离开后收回；键盘聚焦时也滑出。不另开窗口（已定，不做窗口外的独立小窗）。
4. **安装替换代码时关审核窗口**：安装脚本（Windows 和 Mac）只要会替换安装目录里的程序文件，就先停掉本安装的审核窗口（含 WebView2），不再只在替换 venv 时才停；干跑列出。原因：重装复用 venv 时旧窗口留着，跑旧代码却读新文件，窗口卡死。
5. **托盘点击日志**：托盘每次左键 / 菜单打开 / `main.py open`，往 `data/logs/<日期>.log` 写一行事件（同扫描日志格式）：`{"event": "托盘打开", "trigger": "click|menu|hotkey|key|show|notice|open|setup", "blinking": bool, "mode": "popup|client", "result": "focused|focus_failed|launched|launch_failed"}`，不写信件内容、路径或错误原文。

## 11. 把手外观（已定）

两个把手（弹窗左边缘"展开"、完整客户端右边缘"收起"）现在太不显眼，改为：
- **平时**：贴边竖长条，约 10px 宽、72px 高，竖向居中；背景和窗口要有明显色差（用强调色的浅底 `--c-accent-soft` 加 `--c-accent-border` 描边，深色主题用对应的深色变量，保证在两种主题下都一眼可见）；条内两道竖线做"握把"（纯 CSS，颜色取强调色）。
- **悬停 / 键盘聚焦**：0.15s 滑出成约 40px 宽、88px 高的方块（贴边那侧直角、朝内那侧圆角），握把换成双箭头 `«`：弹窗（左边缘）箭头朝外 = 向左；完整客户端（右边缘）箭头朝里 = 也向左。
- 只改 `client.css` / `client.js`；弹窗为把手预留的空间随宽度调整，不压住正文卡片。

## 12. 托盘在跑时不再 30 分钟重弹（已定）

扫描第 6 步：托盘在运行（`data/tray.lock` 有人持有）时，去掉"距上次启动满 30 分钟且仍有待审就再打开窗口"这一条——用户关掉弹窗后，同一批待审只由托盘图标闪烁提醒，不再主动弹出；待审集合出现新项时照样弹。托盘没在跑时扫描也不跑（§18）；只有托盘意外停止后、有人手动运行 `main.py scan` 时还会碰到这种情况，照旧 30 分钟提醒。

## 13. 完整客户端首次加载提速（12-09 实测：90 封信 6.9 秒）

原因：`history._load` 对每封信调一次 `git.blob()`（`git show`），每次一个子进程，Windows 上约 74 ms；缓存只在窗口进程里，每次开窗重来。
- `gitio.Git` 加 `blobs(oids) -> dict[oid, bytes]`：一个 `git cat-file --batch` 子进程，stdin 写入对象 ID（只接受 40/64 位小写十六进制，其他报错），按 `<oid> blob <size>\n<内容>\n` 读回；`missing` 或类型不是 `blob` 时报错。沿用 `Git.run` 的环境与 `-c` 安全参数（不要另写一套 subprocess 调用：给 `run` 加流式读取，或在 `run` 里一次性读完 stdout，再解析）。总输出上限同 `max_letter_bytes × 封数` 的量级，超限报错。
- `history._load`：用 `git.objects()`（已带 oid 和 size）取出要读的信件对象，超过 `max_letter_bytes` 的不读、直接记格式错误（同扫描），其余一次 `blobs()` 读完，再逐封解析。结果、字段、排序、格式错误判断全部不变。
- 测试：读 N 封信只起 1 次 `cat-file`（计数桩）；结果与逐封读取逐字段一致；非法 oid、missing、非 blob、超限都报错；`test_history` 原有测试全过。
- 验收：本机 90 封信 `client_groups` 从约 7 秒降到 1 秒以内（我来量）。

## 14. 快速关窗再开会卡死（已定）

原因（读 pywebview 6.2.1 源码确认）：所有窗口共用一个 WebView2 数据目录 `data/webview`。关窗时 pywebview 先隐藏窗口，再等 WebView2 浏览器进程退出（最多 3 秒），然后删掉整个数据目录。这期间：
- 新开的窗口如果拿到了同一个数据目录，会挂到正在退出的旧浏览器进程上，或者数据目录被删到一半，窗口白屏卡死；
- 旧窗口已隐藏但还拿着 `ui.lock`，托盘点击走"切到最前面"，找不到可见窗口，什么都不发生。

改为：
1. **每个窗口自己的数据目录**：`run_ui` 拿到 `ui.lock` 后，在 `data/webview/` 下新建 `s-<随机 12 位十六进制>` 作为本窗口的 `storage_path`；建之前把 `data/webview/` 下的其他内容全部删掉（拿着 `ui.lock` 时它们只可能属于已关或正在关的旧窗口；删不掉的忽略，下次再删；符号链接 / 目录联接只删链接本身）。关窗时 pywebview 照旧删本窗口的目录。
2. **关窗过程中的点击排队**：v2 收起抽屉使用原生 hide，托盘向通过进程身份检查的 ui.lock 所有者投递切换请求。Windows 同时尝试把前台激活权限授予该进程。关闭窗口时还有写操作或下载在进行，窗口只是藏起来，锁记录不变，点击照样能把它叫回来，做完后才真正关闭。真正关闭时，窗口在 `.locks.guard` 下一步完成两件事：看有没有投递来的请求，没有才在自己的锁记录上写入 `closing: true`。投递请求也在同一把锁下，所以每个请求要么被它看到、窗口回来，要么被拒绝。这把锁被占着时窗口只等 0.1 秒就先藏起来，之后再看；占着超过 10 秒就不再等，写上 `closing` 结束。被拒绝时点击会启动 `main.py ui --wait`，最多等 30 秒并记 `result: queued`；扫描的提醒同样启动一个等它结束的窗口进程。
3. **窗口生命周期日志**：`run_ui` 打开窗口时记 `{"event": "审核窗口", "action": "open", "mode": ...}`，`webview.start` 返回后记 `{"event": "审核窗口", "action": "closed", "mode": ..., "seconds": <关窗到进程收尾的秒数，一位小数>}`，便于下次卡住时对时间。窗口已关、等后台做完时记 `"action": "finishing"` 和 `"work": [<在做的操作>]`，其间每做完一件记 `"action": "finished"`、`"work"` 和 `"ok"`（成没成），做完前又被打开时记 `"action": "reopened"`；引导的 `mode` 为 `setup`。不写信件内容和路径。
- 测试：每次 `run_ui` 的 `storage_path` 都在 `data/webview/` 下且互不相同，旧目录被清掉、链接只删链接；隐藏中的抽屉收到切换请求，正在关闭的所有者返回 `None`；`open_review` 遇 `None` 启动带 `--wait` 的命令并记 `queued`、遇 `False` 不启动；`ui --wait` 在锁释放后打开、超时静默退出。关闭与重新打开的各种先后见 `tests/test_leaving.py`。

## 15. 小窗最大化 = 切成完整客户端（已定）

- 弹窗模式下点标题栏"最大化"：切成完整客户端（铺满屏幕），同展开把手的效果（选中当前信所在的群并定位）。
- 从最大化"还原"：回到最大化之前的模式。从弹窗最大化的 → 回到弹窗；本来就是完整客户端时最大化 / 还原只改大小，模式不变。
- 最大化状态下点"收起为弹窗"把手：先还原窗口再缩成弹窗大小。
- 实现：`window.events.maximized` / `restored` 回调里改 `_mode` 并写 `window_mode`（不调 resize，大小交给系统），再 `run_js` 通知页面立刻刷新（不等 2 秒轮询）。
- 测试：最大化回调把弹窗切成 client、还原回调回到 popup；client 模式最大化 / 还原模式不变；最大化时 `set_window_mode("popup")` 先 `restore()`。

## 16. 完整客户端里直接审核（已定）

- 完整客户端里点击待审信的气泡（或"审核"按钮）：**直接弹出页内审核框**，不再先展开下拉气泡，也不切回小窗（不另开窗口、不另起进程）；样式就是现在的小窗：信件内容、阅读报告（AI 分析）、回复三张卡片，底部"仅标已读"和"转到 …"。
- 点击非待审的历史 / 已回复信件气泡：**同样直接打开阅读框**（不再先展开下拉气泡）；阅读框正文下方若存在回复这封信的历史信件（`reply_to == 当前信文件名`），显示一个**默认折叠的"历史回复 (N)"**区块，点开按时间列出各条回复并可展开查看每条回复正文。
- 去掉小窗顶栏的信件选择下拉和设置按钮；页内弹窗自己的顶栏只有"群组：发件人"和关闭按钮（× / Esc / 点遮罩关闭）。
- 这封信处理完（回信、标已读、转到、忽略后不再是当前信）自动关掉页内弹窗，刷新聊天区。
- 实现：复用小窗的同一套渲染（`#app`），客户端模式下给它加页内弹窗的样式；`app.js` 只加挂钩（`DotBridgeApp.showLetters()` 切到信件视图并关掉下拉 / 设置），弹窗逻辑不动。窗口模式保持 `client`。
- 安全：和小窗同一套接口，转到仍只能在待审信的审核视图里点（§8.1 不变）。
- 测试：前端静态检查同 `client.js`；`client_open_review` 不再改窗口模式。

已定：抽屉和群聊按所列提交的同名 inbox 文件 blob 匹配待审项和计数。单群读取失败时保留群名，显示错误，计数为零，其余群正常显示。

## 17. 客户端性能优化（已定）

- **历史列表磁盘缓存**：`history.list_letters` 接受可选 `cache_dir`（由 `ClientApi` 传入 `store.data`），把已扫描提交 `checked_sha` 的解析结果（`rows`、`members`、`trees`、`roster`）原子写进 `data/history-cache.json`（按 `(group, path, me, sha, max_letter_bytes, version)` 精确匹配；不存信件正文）。`checked_sha` 未变时重开窗口零 git 子进程；缓存损坏或版本不符自动忽略并重读。仍只读 `checked_sha`，不碰工作区或远端（§8.1 不变）。
- **正文读取缓存与单次读取**：`history.get_body` 优先读进程内正文缓存（`_load` 批量读完时同步缓存，按 `(group, path, sha, folder, filename)` 键控）；未命中时复用已缓存的 `trees` 与 `roster`，只需 1 次 `git.blobs([oid])`（不再重复跑 2 次 `ls-tree` + 1 次 `roster` + 1 次 `show`）。
- **前端渲染与正文缓存**：`client.js` 按 `key@sha` 缓存 `client_body` 结果（重开信件和展开历史回复零 IPC）；轮询 `loadGroups` / `loadLetters` / `loadStatus` 数据未变时不重建整页 DOM；打开 / 关闭阅读框或折叠历史回复只更新阅读层，不重建聊天流。
- 测试：磁盘缓存命中时不调用 git、sha 变化或文件损坏时回退重读；`get_body` 命中缓存不调用 git、冷命中只调 1 次 `blobs`。

## 18. 程序开着就有托盘，退出就停（已定）

取代 §5、§8、§12 里与它不同的写法。实现在 `swall/running.py`、`swall/desktop.py`、`swall/tray/`。

1. **程序开着就有托盘图标**，与登录时启不启动无关。`main.py open`、引导点"完成"时，没有托盘就把它一起起来；托盘意外停止后，手动运行的扫描要弹窗时也一样。Windows 由托盘进程承载两个窗口，macOS 的菜单栏图标和窗口是两个进程，一起起、一起退。托盘一启动就先扫描一次：关着的时候可能来了信。
2. **在不在运行以 `data/tray.lock` 为准**，不另记状态。没人持有时，托盘留在 `tray.json` 的最后一笔说明为什么：
   - `left`：`quit` 使用者退出；`update` 为更新让路；`session` 注销或关机；`error` 出错。没写就没了，是意外停止。
   - `sign_in`：这次登录在系统里的标识。Windows 是会话号加登录时刻（快速启动下关机再开机，系统的钟不归零，靠它认出换过一次登录），macOS 是这次开机的 UUID。有它就不看墙钟：退出以后改了系统时间，或长期漂移，都不会被当成重新登录而自己打开。
   - `anchor`：这次启动的时刻。健康判定从它起算，关了很久再打开不会先报一阵红。
3. **退出后安静**：系统每分钟的扫描先看在不在运行。使用者退出了、这次登录后还没打开的，直接以 0 结束，不收信、不发信、不弹窗、不通知，也不写任何文件。意外停止的，或设了登录时启动而这次登录后没起来的，由它启动托盘、记日志"托盘重新启动"，扫描交给托盘起来后的那一次。为更新让路的不动，15 分钟还没装好才算意外停止。
   - Windows 计划任务的命令行不变（旧版安装器逐字核对它），按"三个标准流都没有"认出它来；macOS 的 LaunchAgent 和 Dot Bridge 自己起的扫描带环境变量 `DOTBRIDGE_UNASKED_SCAN`。
   - 人或 AI 助手手动运行的 `main.py scan` 照常扫描一次。使用者退出了、这次登录后还没打开的，它不弹窗口、不启动托盘，在命令行里说待审几封；没弹过的下次打开时照常弹。
   - 扫描途中退出的：在做的一步做完（同一个群排着几封信时，正在推送的那封推完），之后的信件分析、发信、@ 提醒、协议升级、弹窗、查更新和查邀请都留给下次打开，这次的结果照常记下。
   - 手动发信（`main.py send --confirm`）照常当场投递。当场发不出去的（例如断网）留在发件箱，下次打开时再投。
4. **健康判定与会话报告**：没在运行时，会话报告首行写明 Dot Bridge 未运行、新信和仓库改动没有经过检查、怎么打开。使用者退出、还没打开、正在更新都是提示；意外停止先是提示，5 分钟没有重新起来、或 1 小时内启动 3 次都停了，才报红。没在运行时不再报"多久没扫描"之类，卡住的扫描进程照报。
5. **退出**：托盘菜单最后一项"退出 Dot Bridge"、关闭窗口时选"退出程序"、macOS 的 Cmd+Q。窗口和图标马上消失；正在做的写操作藏着做完（[API 文档](../API-client-v2.md#关闭窗口)），正在推送的那封信推完；期间不再开始发别的信（同一个群里排着的也一样）、@ 提醒、收发设备消息，都留到下次打开。窗口在另一个进程里时，托盘向它投递 `quit` 请求；反过来由窗口写 `data/tray-quit.json` 并敲门铃。
6. **安装与更新**：安装器在停掉托盘之前先问在不在运行（`install_snapshot.py --app-state`），装完照原样恢复；装的是没有本节规则的旧版时（关掉托盘也每分钟扫描），一律在装完后启动。应用内更新装好后打开侧边栏（更新就是在那里点的），失败时只启动托盘，都与登录时启不启动无关；期间使用者退出了的不启动。
