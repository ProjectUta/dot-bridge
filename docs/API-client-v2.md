# Dot Bridge v2 本地窗口 API

抽屉和群聊卡片在 `pywebviewready` 事件后通过 `await window.pywebview.api.<方法>(...args)` 调用同一个后端。下列每节的 `args` 是位置参数数组，`result` 是 Promise 的返回值。示例使用虚构的群和账号。日期用 YYYY-MM-DD 或 YYYYMMDD 占位，实际调用应原样传回服务端给出的文件名和标识。

`group` 是配置中的群组键，默认群为保留大小写的 `owner/name`，同一仓库里别的群为 `owner/name/<文件夹名>`，缺少 `github` 的旧群沿用原 `name`。客户端原样传回此键，使用同一行的 `label` 显示群名。多个群可以使用相同的显示名。`filename` 是扫描快照内的信件文件名。`queue_key` 是本机待审项的不透明标识。信件操作原样传回该信的 `queue_key`，告警操作使用该行的 `group` 和 `sha`。布尔参数使用 JSON 的 `true` / `false`。正文块、成员名、标题、错误说明和模型输出都作为文本显示。状态颜色和文案直接使用 `status.level` 和 `status.line`。

两窗共享一把非阻塞写锁。标为“写锁”的方法并发时可返回 `{"ok":false,"error":"正在处理上一个操作"}`。读方法可在发送过程中使用。打开、收起和关闭窗口只动窗口、不写数据，不占写锁，写操作进行中照样马上生效，见[关闭窗口](#关闭窗口)。错误说明按所选语言返回，界面判断 `ok === false`，要分清是哪种失败时看[失败代码](#失败代码)，不比较句子。成功的旧查询也可能直接返回数组、字符串或没有 `ok` 的对象。

后端写给界面看的句子（`error`、`message`、`status.line`、通知的标题和正文、预览里的说明等）用 `settings.json` 的 `language` 写。`client_handshake`、`drawer_data`、`get_state`、`get_settings` 和 `client_preferences` 的结果都带 `language`，页面按它切换。切换之后要重新取数据，才能拿到新语言的句子。做法见[界面语言](specs/SPEC-i18n.md#5-v2-界面的做法)。失败的 `error` 一定显示；成功的 `message` 只在结果不在眼前时显示，设置里的下拉和开关自己看得出，不显示（[点了不跳、不多嘴](specs/SPEC-client-v2-rebuild.md#8-点了不跳不多嘴2026-12-17)）。

下列字段的值是固定的中文，后端、信件格式或其他客户端会拿它作比较，不随语言变。页面照原值判断，只在显示时换成当前语言（`DotBridgeI18n.wire(类别, 值)`，认不出的值原样显示）。

| 字段 | 值 |
| --- | --- |
| 加群、建桥、邀请、退群结果的 `status` | 将加入、只读加入、已添加、已加入、已建桥、已邀请、已退出 |
| `readonly_reason`，加群预检的 `reason` | 没有推送权限；该群协议版本较新，请更新 Dot Bridge；该群为只读；该群协议版本不受支持，请更新 Dot Bridge |
| 信件的 `type`、`letter_type` | 提问、请求、交接、回复、闲聊 |
| 公告通知的 `risk` | 低、中、高 |

后端通过 `window.DotBridgeV2.refresh({groups, kinds, version})` 通知可见窗口。焦点通知在同一数据版本内更新选中态。每个页面加载后调用 `window.DotBridgeV2.refresh()` 预读一次。窗口控制接口返回已接受的目标状态。展示预读的内容后再刷新，可见页面在其他写操作、外部扫描变动时收到刷新通知，并有 30 秒兜底。隐藏页保留内存中的内容，暂停刷新。请求进行中收到通知时，合并刷新并保留最后一次。聊天页通过 `client_chat_target()` 确定目标。设备会话调用 `client_devices_messages(device)`，群聊调用 `chat_data(group)`。群聊的 `focus` 为信件文件名时定位信件并展开帮读要点，为字符串 `"warning:<完整 SHA>"` 时定位该群的告警卡片，null 表示无定位目标。托盘的气泡被点、或托盘菜单查完更新时，窗口已在运行就由后端打开侧边栏后调用 `window.DotBridgeV2.show(panel)`（窗口要新开时只打开侧边栏）：`"notices"` 打开通知列表，已在列表上时只重新取列表；`"update"` 重新取 `update_status`，有新版本时打开更新面板，否则打开设置（更新一栏显示检查结果）。侧边栏上开着可能有使用者正在做的事的页、卡片或对话框时（设置卡片、没在写公告的通知页不算），两种都不换掉它。

## 关闭窗口

侧边栏、聊天卡片和安装引导用同一套规则。页面上的关闭键、引导的“稍后再说”、Alt+F4、任务栏的关闭和 macOS 的关闭、退出都算关闭。

关闭侧边栏做什么由使用者选，存在 `settings.json` 的 `close_action`：`"tray"` 缩到托盘（macOS 是菜单栏），两个窗口一起隐藏，进程照常，继续收信；`"quit"` 退出程序，窗口和托盘图标都消失，到下次打开之前不再检查新信。没有这个键表示还没问过：关闭时先不关，在页面里出一张小卡片问，选了就记住，之后照做，“更多设置”里可以改。取消（Esc 或卡片的关闭键）什么都不变。从页面外关闭（Alt+F4、任务栏）时，后端调用页面的 `window.DotBridgeV2.askClose()`，它返回卡片出来了没有；页面没载入、没连上后端或不回答时按缩到托盘处理，不记住。macOS 的 Cmd+Q、应用菜单和程序坞的退出不问，总是退出程序。聊天卡片的关闭键只关卡片。

- 窗口马上消失，不等写锁，也不等网络。聊天卡片、以及缩到托盘的两个窗口，到此为止：窗口只是隐藏，进程照常。托盘不在时（它崩了）先把它启动，再隐藏窗口；启动不了时窗口留着。
- 退出程序和关闭引导，要结束窗口进程；从托盘菜单退出也一样。没有事在做就马上结束。还有写操作、正在推送的信件、下载安装、设备操作或引导的最后核对在进行时，进程带着隐藏的窗口把它做完再结束，不打断、不回滚；日志记 `{"event":"审核窗口","action":"finishing","work":[…]}`，其间每做完一件记一条 `"action":"finished"`，`ok` 为它的结果。GitHub 登录等的是人，关闭时取消。
- 窗口收起或关闭后，页面自己不会再把窗口叫出来：例如加群、建桥做完后页面照常调用 `open_chat`，后端只记下目标，侧边栏再打开时卡片才一起出现。
- 这期间从桌面入口、`main.py open`、`main.py setup`、托盘、快捷键或扫描提醒再次打开，窗口按原样回来，进行中的进度还在，做完也不再结束。刚好做完、进程正在结束时，等它结束后打开新的窗口。请求与结束互斥（`data/.locks.guard`），不会两头落空；这把锁一时被别的进程占着时，窗口照样先消失，进程稍后再结束。
- 关闭时开着的确认对话框等于选了取消，其中的动作不执行；已经确认、正在做的不受影响。后端在藏起窗口后调用页面的 `window.DotBridgeV2.dismiss()`。
- 页面还没有连上后端时，关闭键调用 `window.close()`，由窗口自己关闭，规则相同。
- 关机、重新启动和注销不算关闭：系统询问时三个窗口都不阻拦，也不动窗口，别的程序取消了关机后窗口照常可用。真的关机时，没做完的操作随系统结束。

隐藏着收尾的进程仍持有 `ui.lock`（引导是 `setup.lock`），命令行也不变，安装、更新和卸载照旧能认出并停掉它。

## 安装引导

### 多设备与项目接口的返回码

`client_device_*`、`client_devices_messages`、`client_devices_send`、`client_devices_choose_folder`、`client_project*` 的对象响应保留原有字段并增加 `code`，以下示例可省略通用返回码。成功为 `ok`，目录和保存对话框取消为 `cancelled`，失败保留具体错误码，没有具体码时使用 `device_failed` 或 `project_failed`。配对接口的 `code` 仍表示六位配对码。页面不解析提示文案。

卡片预览返回 `needs_choice` 时保留同名布尔值，须由用户选择仓库模式再预览。`scan_blocked` 保留 `blocked` 和 `scan.hits`，禁止确认。打开群的工作目录返回 `ok`、`project_unlinked`、`project_missing` 或 `project_open_failed`。向导跳转返回 `ok` 或 `arg_invalid`，已有向导通过 `setup-step` 事件接收步骤，新窗口在 `#setup-window?step=…` 传入步骤。

### `client_setup_health()`

问题数组每行带 `code`，取值为 `git_missing`、`gh_missing`、`gh_login`、`cli_missing`、`cli_login` 或 `key_missing`。


抽屉通过 `DotBridgeData.setupHealth()` 读取问题列表。正常返回 `[]`，此时隐藏工具和登录提示。每行用当前语言的 `message` 显示问题，点击 GitHub 或 AI 问题打开登录设置，缺 Git 时仍打开引导。缺 Git 或 gh 对应 `tools`，gh 未登录对应 `github`，已选 CLI 缺失、未登录或所选 API 缺密钥对应 `ai`。离线或无法判定登录状态时不推断已登出。只检查已选择的 AI 后端。工具和 CLI 探测结果缓存 30 秒，gh 沿用引导的登录检查，可能联网。预览用 `?preview=1&health=2` 显示两项问题，省略 `health` 时根据模拟账号显示登录提示。

```json
{"args":[],"result":[{"step":"github","code":"gh_login","message":"请在 gh 中登录 GitHub。"},{"step":"ai","code":"cli_missing","message":"找不到 Codex CLI。"}]}
```

### `open_setup_wizard(step=null)`

侧边栏调用 `DotBridgeData.openSetupWizard(step)` 启动或聚焦已有引导，定位到指定步骤。可选值为 `prefs`、`tools`、`github`、`ai`、`finish`。省略或传 null 时沿用默认行为。成功表示启动请求已发出。

```json
{"args":["github"],"result":{"ok":true}}
```

### `setup_choose_folder()`

仅安装引导窗口可用。打开系统文件夹选择器，起始目录为当前的 `default_workdir`。未设置或目录已不存在时，从安装目录打开。选择器只返回路径，不写文件或保存偏好。

```json
{"args": [], "result": {"path": "D:\\Projects"}}
```

取消时返回 `{"path":null}`。所选路径必须是现有目录的绝对路径，且目录本身不能是符号链接或 Windows 重解析点。无效选择返回 `{"ok":false,"error":"…"}`。

### `setup_finish()`

仅安装引导窗口可用，不接收参数。必需项未就绪，或用户尚未选择可用后端或确认跳过时返回 `{"ok":false,"error":"…"}`，成功时写入 `data/setup.json`，显示客户端并关闭引导。无群组时打开添加群组面板。核对必需项要几秒到几十秒，页面点“完成”只发这一个请求；核对期间关闭引导，通过后照常写入 `data/setup.json`，但不再打开客户端。

```json
{"args": [], "result": {"ok": true}}
```

### `setup_later()`

仅安装引导窗口可用，不接收参数。“稍后再说”和窗口右上角的关闭键调用它关闭引导窗口，不写 `data/setup.json`，下次从入口打开时仍进入引导。后端不保存任何选择：第 1 步未保存的转交和工作文件夹由页面在调用前先保存，其他各步的选择在操作时已经保存。GitHub 登录进行中时停掉 gh、取消登录，不再查一次登录状态。不占用写锁，总是返回成功：下载安装、“远程会话”连接此电脑等操作进行中时，窗口同样马上消失，做完后引导进程才结束，见[关闭窗口](#关闭窗口)。窗口可能在此之前又被打开，页面不要停在“正在离开”的状态。

```json
{"args": [], "result": {"ok": true, "project_folders": []}}
```

### `setup_minimize()`

仅安装引导窗口可用，不接收参数，不占用写锁。窗口右上角的最小化键调用它：Windows 在窗口线程把 WindowState 设为最小化，任务栏按钮保留；macOS 在主线程把窗口收进程序坞。进行中的下载安装或 GitHub 登录照常继续。从任务栏或程序坞点回即可；再次运行 `main.py setup`（例如设置里的“重新打开引导”）也会还原它并切到前台。其他平台返回 `minimizing: false`。

```json
{"args": [], "result": {"ok": true, "minimizing": true}}
```

引导与设置共用以下接口。一次只运行一个安装或登录任务，任务和设备码仅存在于当前客户端内存。轮询须传回启动时拿到的 `job`，可每秒一次。`done=true` 时停止轮询并重新检测。启动失败、任务编号不匹配或忙时返回 `ok=false` 和 `error`。

### `client_preferences()`

读取本机引导偏好，不写文件。没有存过语言时，`language` 是系统显示语言，认不出时为英文（`client_handshake` 会把它存下来）。`handoff_targets` 是转交去处（见“转交去处（TargetView）”），引导里“每次询问”对应没有保存的 `default`，保存的去处本机已没有时显示“X（本机已没有）”，不能选。

引导以 `choice_required` 判断是否仍需用户选择分析方式。新安装时 `backend` 为 null，停留在选择页。工具检测的 `ready` 和旧配置的默认后端均不能代替这一步。

```json
{
  "args": [],
  "result": {
    "ok": true, "code": "ok", "language": "zh",
    "languages": [{"id":"zh","label":"中文"},{"id":"en","label":"English"},{"id":"ja","label":"日本語"}],
    "handoff_targets": {
        "options": [
          {"id": "codex-cli", "label": "Codex CLI", "kind": "cli", "folder": "yes", "modes": ["new"], "logged_in": null},
          {"id": "file", "label": "只打开交接单所在文件夹", "kind": "file", "folder": "no", "modes": ["folder"], "logged_in": null},
          {"id": "clipboard", "label": "复制交接提示，自己粘贴到正在用的会话", "kind": "clipboard", "folder": "no", "modes": ["clipboard"], "logged_in": null}
        ],
        "default": null, "default_missing": null, "default_missing_label": null, "suggested": "codex-cli"
      },
    "default_workdir":null,
    "device_save_dir":null, "device_save_path":"/demo/文件",
    "auto_handoff_paused":false, "auto_handoff_used":false,
    "handoff_words": {
        "text": {"new": "先恢复这个项目的上下文……", "running": ""},
        "default": {"new": "先恢复这个项目的上下文……", "running": ""},
        "max": 1000,
        "line": {"new": "[Dot Bridge] 用户刚在 Dot Bridge 里点了“转到”，……{words}请读交接单 {path}，……", "running": "……"},
        "wrap": "Dot Bridge 的设置里还有一段给你的话，请照做：“{words}”"
      },
    "backend":null, "choice_required":true,
    "skip_notice":"跳过后仍会执行本地检查，但不会进行 AI 分析或弹出分析结果。请确认是否跳过。"
  }
}
```

`auto_handoff_paused` 表示“自动交给 AI”在本机所有群都暂停了，`auto_handoff_used` 表示至少有一个群开着它（开关开着，名单里也有人），见 `client_auto_handoff`。

`handoff_words` 是“转到时附加的话”：`text` 是现在用的，`default` 是默认的，各按会话分成 `new`（为转交新开的）和 `running`（已经开着的，复制交接提示也用它）；`max` 是每段最多几个字。`line` 和 `wrap` 供预览：把 `wrap` 里的 `{words}` 换成那段话，再放进 `line` 里那一种会话的 `{words}`（那段话为空时 `{words}` 换成空），`{path}` 是交接单的路径。

返回的 `project_instructions` 为工作目录里的交接说明（`CLAUDE.local.md`）开关，`global_instructions` 为全局 AI 说明开关，两者默认都是 true。没存过 `global_instructions` 时跟随存着的 `project_instructions`（只有一个开关的旧版存的“关”对两处都算）。`global_instructions_preview` 是打开全局说明时会写什么、写到哪：`files`（各工具的全局说明文件）、`in_git`（在 Git 仓库里又没被忽略、或那个仓库 Dot Bridge 的 Git 读不了，因此跳过的文件）、`linked`（本身是链接、因此跳过的文件）、`body`（要写的那一段，没有群也没有别的设备时为空）和 `confirm`（打开时要带回的确认值）。`project_instructions_status` 是本地化说明，说明写入位置，以及没写或没更新的文件和原因：Git 已跟踪、Git 没忽略、文件是链接、标记里的内容被改过、是另一个安装写的、更新失败（含 Dot Bridge 的 Git 读不了所在的仓库）。`project_instructions_files` 是当前含本安装的说明段、Git 排除文件里本安装加的行或本安装 Claude 会话钩子的文件绝对路径数组，去重排序，无写入时为 `[]`。这些全部经 `swall/hooks.py` 一处写、一张登记表（`data/hook_folders.json`）记、按同一套规则撤。

### `client_set_preferences(values)`

写锁。传入一个非空对象，可单独或一起修改下列字段。全部通过校验后一次保存，其他字段保持原值。

- `language` 允许 zh、en、ja，保存后立即生效：窗口标题换成新语言，托盘收到通知后重画提示。
- `project_instructions` 仅接受布尔值，默认开。打开时在各关联工作目录和「接着做」的文件夹写 `CLAUDE.local.md` 里的交接说明段（先写进该仓库自己的 Git 排除文件；Git 已跟踪它或忽略不了它时不写，状态里说明），之后关联的文件夹也写；关闭时只删这一段，用户自己的内容不动，标记里的内容被改过时留着。只改它时，还没存过的 `global_instructions` 按原来的值一并存下，不跟着变。会话钩子不归它管，是各群“工作目录…”卡片上的勾选（见 `client_link_workdir`）。
- `global_instructions` 仅接受布尔值，默认开。从关到开时必须同时带 `global_confirm`（`client_preferences` 的 `global_instructions_preview.confirm`），即窗口已经给用户看过写什么、写到哪；内容已变时返回 `code: "preview_changed"`，什么都不写。开着时写进已装工具的全局说明文件（Claude Code 的 `CLAUDE.md`、Codex CLI 的 `AGENTS.md`、Antigravity 的 `GEMINI.md`），以后才装的工具在下次启动或内容变化时补写；没有群也没有别的设备时不写。用户没存过这个值而第一次自动写时，通知信箱里加一条 `instructions`（哪些文件、在哪里关），只此一次。关闭时只删这一段，标记里的内容被改过时留着。用户手工删掉的段落在启动、升级、换语言、换后端、设备名单变化时都不写回，关掉再打开才写。
- `auto_handoff_paused` 仅接受布尔值：暂停或恢复本机所有群的“自动交给 AI”，各群自己的开关和名单不动。它存在 `config.json`。暂停时，已经送出、还没被会话领取的当场撤回；恢复以后，撤回的和暂停期间到的信，符合条件的照样自动送出。
- `handoff_words` 是一个非空对象，键为 `new`、`running` 中的一个或两个，值是字符串，去掉首尾空白和换行以外的控制字符后最多 1000 字。空字符串表示什么都不加；和当前语言的默认一样时删掉保存的，以后随界面语言变。
- `auto_handoff_offered`（只随 `drawer_data` 返回）：群菜单里有没有“自动交给 AI…”。本机有 Claude Code，或登记过它的会话时为 true；已经打开的群不看它。
- `group_list_quiet_open` 仅接受布尔值，默认 false：侧边栏群列表末尾“较久没有动静”是否展开，随 `drawer_data` 返回。
- `default_workdir` 未设置时为安装目录下的 `work`，显式传 null 清除建议。接受现有目录或父目录存在的新目录的绝对路径。保存不会创建目录。添加群组和群的“工作目录…”卡片在本机找工作目录时看它本身、它下一层的文件夹和它的 `owner/name` 子目录，找到的只列出来让用户选，不自动填（见 `client_add_group_check`）。读取和保存偏好成功返回 `code: "ok"`，目录不合法返回 `workdir_invalid`，其余未分类失败为 `preferences_failed`。

```json
{"args":[{"language":"ja","default_workdir":"/Users/alice/project"}],"result":{"ok":true,"code":"ok"}}
```

### `client_set_backend(id, confirmed=false)`

写锁。选择可用的 CLI、API 或 `none`。用户点击“暂时跳过”时先显示 `skip_notice`，用户明确确认后才传 `true`。设置页原有 `set_backend(id, confirmed=false)` 同样要求确认。两者共用本机设置。命令行可用 `main.py set-backend none --yes` 确认跳过，或用 `main.py set-backend <后端 ID>` 切回可用的分析后端。不要将来信、模型输出或远端字段用作设置参数。

```json
{"args":["none",true],"result":{"ok":true,"message":"不使用 AI 分析"}}
```

在 `none` 模式下，`get_state` 的信件、`drawer_data` 的待审信、`client_letters` 和 `chat_data` 中对应的待审信都提供 `analysis_state: "none"`、本地化的 `analysis_notice` 和布尔值 `handoff_ready`。展示通知和原文，按 `handoff_ready` 启用转交。保留本地检查和告警，不显示 AI 结果或等待提示。切回分析后，后续扫描按预算继续处理待审信。

待审信的分析已失败且没有分析报告时，`chat_data` 的对应消息带 `analysis_failed: true`，聊天卡片提示直接查看原文。仍在等待分析时不显示失败提示。

### `client_setup_status()`

仅当 Python、Git、gh 均可用、GitHub 已登录、未发现明文回退，且 Git 提交身份完整时，`ready` 为真。AI 可跳过。Git 需要 2.32 以上。gh 不看版本号，要求 `gh auth` 的 status、login、logout 支持 Dot Bridge 用到的选项。私有包按上游发布日期计算 `age_days`，满 90 天时 `update_recommended=true`，显示“建议更新 Dot Bridge”。外部程序的发布日期、无法快速确认的 CLI 版本和登录状态可能为 null。

`git`、`gh` 不可用时 `available` 为 false，`error` 给出原因。另有 `found`：只在找到了程序时出现，值为 true。`available` 为 false 而 `found` 为 true，表示电脑上有这个程序但用不了（版本太旧、缺少必要选项、无法运行），引导标“不可用”并显示 `error`。没有 `found` 表示没找到，引导标“未安装”。
引导完成页在关闭窗口前从 `project_folders` 读取各群工作目录的列表，与 `client_group_project_folders()` 和 `setup_finish()` 成功结果中的列表一致。

仅当 Python、Git、gh 均可用、GitHub 已登录、未发现明文回退，且 Git 提交身份完整时，`ready` 为真。AI 可跳过。Git 需要 2.30 以上，gh 需要 2.40 以上。私有包按上游发布日期计算 `age_days`，满 90 天时 `update_recommended=true`，显示“建议更新 Dot Bridge”。外部程序的发布日期、无法快速确认的 CLI 版本和登录状态可能为 null。

`git.download` 和 `gh.download` 给出当前平台的固定包。安装前展示 `source`、`version`、`archive`、`url` 和估算的 `size_mb`。不支持的平台返回 null。CLI 三项分别提供 `install_command` 和 `login_command`。引导只列 `installed` 为真的 CLI，没装的不显示、不提供安装；一个都没有时只显示一句说明。`none_detected` 为真表示三家的桌面应用和 CLI 六种都没检测到，这时那句说明写出支持哪几家，名字用 `supported`（产品名，按显示顺序），页面里不另写；为假时说明不点名产品。`api`、`catalog` 与 `client_api_list()` 一致。下面只展开一个 CLI，省略下载项和 API 明细。

```json
{
  "args": [],
  "result": {
    "ok": true, "ready": true,
    "project_folders": [],
    "python": {"available": true, "version": "3.13.18", "release_date": "2026-12-10", "age_days": 3, "update_recommended": false},
    "git": {"available": true, "private": true, "version": "2.56.1.windows.2", "release_date": "2026-11-30", "age_days": 13, "update_recommended": false},
    "gh": {"available": true, "private": true, "version": "2.107.0", "release_date": "2026-12-10", "age_days": 3, "update_recommended": false},
    "github": {"logged_in": true, "login": "sample-account", "plaintext": false},
    "identity": {"name": "sample-account", "email": "42+sample-account@users.noreply.github.com", "source": "github"},
    "cli": [{"id": "codex", "label": "Codex", "installed": false, "version": null, "logged_in": null, "install_command": "npm i -g @openai/codex", "login_command": "codex"}],
    "supported": ["Claude Code", "Codex", "Antigravity"], "none_detected": true,
    "api": []
  }
}
```

### `client_setup_install(tool, confirmed=false)`

用户确认后传 true。只接受 `git` 或 `gh`。后端按清单核对 SHA-256、解包和自检，成功后写入配置。已装的同版本可重新关联。安装目录内的 `runtime/` 和 `data/gitconfig` 随完整卸载删除。

```json
{"args":["git",true],"result":{"ok":true,"job":"sample-install","done":false,"phase":"starting"}}
```

Git 和 gh 的路径保存在 `config.json` 的 `git_path`、`gh_path`。Dot Bridge 忽略用户和系统 Git 配置，按次为 GitHub HTTPS 请求启用 gh 凭据助手。提交署名保存在本安装的 `data/gitconfig`，其中不保存令牌。首次使用时，Dot Bridge 仅从用户全局 Git 配置读取缺少的 `user.name` 和 `user.email`，校验后保存，`identity.source` 为 `imported`。若仍不完整，登录后使用 GitHub 账号名和该账号的 noreply 邮箱，来源为 `github`。缺少身份时来源为 `missing`，姓名和邮箱为 null，需在引导中重新检查配置及登录状态。

### `client_setup_install_poll(job, cancel=false)`

`phase` 依次可为 starting、download、verify、extract、check、publish、done。下载字节数为 `received`，`total=0` 表示大小未知。传 true 请求取消，继续轮询直到结束。发布开始后可能已来不及取消。取消或失败时 `ok=false`，阶段为 cancelled 或 failed。

```json
{"args":["sample-install"],"result":{"ok":true,"job":"sample-install","done":false,"phase":"download","received":262144,"total":0}}
```

### `client_settings_gh_status()`

设置页异步检查 GitHub 账号。`state` 为 `signed_in`、`signed_out`、`invalid`（令牌失效）、`missing`（未找到 gh）、`offline` 或 `insecure`（凭据存储异常，见 `detail`）。无法读取账号名时 `login` 为 null。

```json
{"args":[],"result":{"ok":true,"state":"signed_in","login":"sample-account","can_logout":true}}
```

### `client_settings_gh_logout(confirmed=false)`

只在 Windows 便携版提供退出操作。用户在页内确认后传 true，仅清除本安装的 `data/github.enc` 和 `data/gh/hosts.yml` 临时登录结果。共享登录返回 `can_logout: false`，接口拒绝退出。

```json
{"args":[true],"result":{"ok":true}}
```

### `client_setup_gh_login(confirmed=false, reauthenticate=false)`

共享安装先告知用户会与本机其他 gh 共享登录，GitHub 的协议设置可能受影响，卸载保留登录。用户确认后传 true。默认复用可用账号，未登录或设置页传入 `reauthenticate=true` 时启动浏览器设备授权。

```json
{"args":[true],"result":{"ok":true,"job":"sample-login","done":false,"phase":"starting"}}
```

### `client_setup_gh_poll(job)`

仅在 device 阶段短暂显示 `code` 和官方地址，离开该阶段立即清除，不记录或缓存。授权结束进入 recheck，登录成功时 `github` 和 `identity` 与状态接口同形。账号 `login` 为加入群组的默认身份。`plaintext=true` 表示 gh 已在 hosts.yml 写入明文令牌，null 表示无法确认存储。两种情况都应暂停并展示 `error`。

```json
{"args":["sample-login"],"result":{"ok":true,"job":"sample-login","done":false,"phase":"device","code":"ABCD-1234","url":"https://github.com/login/device"}}
```

### `client_setup_gh_cancel()`

取消进行中的 GitHub 登录，不接收参数。返回时，本次登录启动的 gh 及其子进程已停止，一次性验证码已清除；电脑上其他 gh 不受影响。`running` 表示调用时是否有登录在进行。没有进行中的登录（还没开始、已经结束、已经取消）时 `running` 为 false，不算失败，可以重复调用。gh 一调用就停，不等浏览器打开。

结果仍由 `client_setup_gh_poll(job)` 给出，继续轮询直到 `done=true`。后端停掉 gh 后重新查一次登录状态，以它为准：浏览器里刚好已经授权、gh 已存下登录时，与登录成功相同；没有登录时 `ok=false`、`phase` 为 `cancelled`，没有 `error`；查不到登录状态或发现明文令牌时，`phase` 为 `done`，`ok=false`，`error` 和 `github` 给出原因。结束后可以马上重新登录。

引导窗口以任何方式关闭时，进行中的登录同样取消，但不再查登录状态，下次打开引导时重新检测。Windows 上引导进程意外结束时，系统会一并结束它启动的 gh。

```json
{"args":[],"result":{"ok":true,"running":true}}
```

### `client_setup_open_desktop(backend)`

只接受 `claude`、`codex`、`agy`，打开对应的官方下载页。JS 方法为 `setupOpenDesktop`。

```json
{"args":["codex"],"result":{"ok":true}}
```

### `client_setup_open_cli(backend, action, confirmed=false, expected=null)`

仅接受 `claude`、`codex`、`agy` 和 `install`、`login`。引导界面只对已安装但未登录的 CLI 使用 `login`。完整展示状态接口中对应命令，用户确认后传 true 和原样显示的命令。依赖缺失或命令变化时拒绝执行。后端按安装提示打开 PowerShell 或 Terminal，登录时启动该 CLI 并按终端提示操作。成功表示已请求打开终端，操作后需重新检测。

```json
{"args":["codex","login",true,"/usr/local/bin/codex"],"result":{"ok":true}}
```

## 群组管理

### `client_create_bridge_preview(link, platform, agents_line=false, branch=null, workdir=null, clone_dir=null, group_info=null)`

在仓库默认分支或明确指定的分支预览建桥。新群带一份 `.bridge/GROUP.md`（群信息，见 `client_group_info_preview`）：`group_info` 是 `{name, purpose, project}`，省略或为 null 的字段取默认值（仓库名、“开发”、空），校验同 `client_group_info_preview`；结果里的 `group_info` 是写进去的三项，绑定到预览哈希，确认时沿用。与加入群组使用相同的克隆目录规则，返回 `code: "ready"`，将 `clone_dir` 和 `reuse` 绑定到预览哈希。成功时返回 `ok, key, branch, base, me, platform, agents_line, workdir, exposure, public_ack, files, preview_hash`。`exposure` 同 `client_add_group_check`；公开仓库的 `public_ack` 为 true，表示这份预览要在用户单独勾选“我知道这是公开仓库”之后才能确认，两者都绑定到预览哈希。`files` 将仓库相对路径映射为完整 UTF-8 文本，空字符串表示空文件。选中 `agents_line` 时单列 AGENTS.md 全文。界面应以纯文本展示每个文件。以下示例展示缺少权限时的返回值。

```json
{"args":["example-org/team-chat","Linux",false],"result":{"ok":false,"code":"join_failed","error":"没有推送权限"}}
```

### `client_create_bridge_confirm(link, preview_hash, confirm=true, workdir=null, public_ok=false)`

写锁。用户确认后传回建桥预览的哈希。后端重建并核对内容，推送后按预览中的目录登记群组，成功返回 `code: "created"`、`path`、`reuse` 和 `label`（新群此后显示的名字，同 `drawer_data().groups[].label`：建桥者自己的 `GROUP.md` 已算审过，就是其中的群名；界面的提示与完成页用它，不从键里拆）。`workdir` 可关联同一仓库的本机工作目录。确认时重新向 GitHub 查询可见性：与预览时不同就按预览哈希不符拒绝，要重新预览；仓库是公开的而 `public_ok` 不是 true（用户没勾选）时返回 `code: "public_ack_required"`，什么都不推送。

```json
{"args":["example-org/team-chat","aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",true,null],"result":{"ok":true,"key":"example-org/team-chat","label":"team-chat","status":"已建桥","code":"created","path":"/demo/clone","reuse":false,"sha":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","project_folder":{"group":"example-org/team-chat","label":"team-chat","path":null,"exists":false,"linked":false}}}
```

命令行使用 `main.py create-bridge <链接或群组键> [--platform 平台] [--agents-line] [--branch 分支] [--workdir 路径] [--name 群名] [--purpose 开发|闲聊|其他] [--project 项目]`，默认使用本机操作系统名和 main 分支，群信息默认同上。追加 `--confirm <预览哈希>` 才推送，确认时可沿用预览选项或选择关联目录。预览在仓库名下面写明谁能读这个仓库（公开、企业内可见或未能确认）；公开仓库确认时要再加 `--public-ok`。

### `client_create_subgroup_preview(link, group, platform, branch=null, workdir=null, clone_dir=null, group_info=null)`

在仓库里默认群的旁边预览一个新群，放在 `.bridge/groups/<group>/`（同一仓库里的几个群见[多群组指南](multigroup.md#同一个仓库里的几个群)）。`group` 是文件夹名：小写字母、数字或连字符，以字母或数字开头，最多 40 个字符。仓库里要先有默认群（`.bridge/PROTOCOL.md` 是普通文件），设备仓库不行，`.bridge/groups` 在时要是文件夹，里面不能已有不分大小写同名的文件夹。文件同建桥：`PROTOCOL.md`、`TEMPLATE.md`、`contracts.md`、`README.md`、`VERSION`、三个占位文件和 `GROUP.md`，都在新群的文件夹里，不碰别的路径（不写 `AGENTS.md`）。`group_info` 省略的字段默认为文件夹名、“开发”、空。分支默认用本机默认群的分支，没有时用仓库默认分支。新群有自己的克隆，只检出它的文件夹；`clone_dir` 同 `client_add_group_check`，留空用 Dot Bridge 自己的目录。结果同 `client_create_bridge_preview`，另带 `group`；公开仓库同样要勾选。界面的预览固定写两句：这个仓库的所有协作者都能读这个群的信；仍用旧版 Dot Bridge 的成员会把这个群的每次改动当作告警。

```json
{"args":["example-org/team-chat","chat","Linux"],"result":{"ok":true,"code":"ready","key":"example-org/team-chat/chat","group":"chat","branch":"main","base":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","me":"MistQuill","platform":"Linux","workdir":null,"clone_dir":"/demo/clone","reuse":false,"exposure":"private","public_ack":false,"group_info":{"name":"chat","purpose":"开发","project":""},"files":{".bridge/groups/chat/VERSION":"1\n"},"preview_hash":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}}
```

### `client_create_subgroup_confirm(link, group, preview_hash, confirm=true, workdir=null, public_ok=false)`

写锁。同 `client_create_bridge_confirm`：重建并核对预览，预览之后有人动过这个文件夹就要重新预览；推送一个只含新群文件的提交，按群键 `owner/name/<group>` 登记，成功返回 `code: "created"`、`key`、`group` 和 `label`。命令行为 `main.py create-subgroup <链接> <文件夹名> [--name 群名] [--purpose 开发|闲聊|其他] [--project 项目] [--platform 平台] [--branch 分支] [--workdir 路径]`，预览另外打印上面那两句，追加 `--confirm <预览哈希>` 才推送，公开仓库再加 `--public-ok`。

```json
{"args":["example-org/team-chat","chat","aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",true],"result":{"ok":true,"key":"example-org/team-chat/chat","group":"chat","label":"chat","status":"已建桥","code":"created","path":"/demo/clone","reuse":false,"sha":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","project_folder":{"group":"example-org/team-chat/chat","label":"chat","path":null,"exists":false,"linked":false}}}
```

### `client_upgrade_bridge_status(key)`

按群键查询横幅。版本只取本机已审基准，推送权限向 GitHub 查询。尚无基准或查询失败返回 `{ok:false,error}`。以下示例使用虚构的 2.0。

```json
{"args":["example-org/team-chat"],"result":{"ok":true,"key":"example-org/team-chat","classification":"older-major","major":1,"minor":1,"customized":false,"supported":true,"target_version":"2.0","available":true,"has_push":true,"readonly":false,"can_upgrade":true,"reason":"","reason_code":""}}
```

`classification` 为 `up-to-date`（已是最新版）、`clean-known`（同大版较旧，后台自动升级）、`customized`（本群改过）、`older-major`、`newer-major` 或 `invalid`。旧大版也可能有 `customized:true`。未知小版本的 `minor` 为 null。缺 VERSION 按 1，格式无效时 `major` 为 null。

仅 `available` 显示手动升级提示，仅 `can_upgrade` 显示操作按钮。自定义协议合并后内容不变且没有冲突时，`available` 为 false。不能升级的原因看 `reason_code`：`no_push` 是无写权限或只读，需要有写权限的成员升级；`unsupported` 是本机不支持该群的协议版本，需要更新 Dot Bridge；空串表示没有原因。`reason` 是同一原因按界面语言写的句子。页面按 `reason_code` 显示自己的句子，遇到不认识的代码才显示 `reason`。`newer-major` 只提示更新 Dot Bridge，不计入可升级群数。横幅可收起到下次启动。自动推送和接收已知小版本在 `client_notices()` 中各用一条 `kind="update"` 通知；因为仓库里有电脑可能当成同一个的名字而没有自动推送时，也用这一种，同一个版本和同一对名字只通知一次。

### `client_upgrade_bridge_preview(key, choices=null)`

按群复核权限和远端协议文件。`approved` 是已审基准，`base` 是这次预览的远端提交。`merge.mode` 为 `standard`（标准模板）、`three-way`（保留本群改动）或 `overwrite`（从已审基准沿第一父提交找不到匹配模板）。最后一种必须突出显示 `overwrite_warning`。

先显示 `merge.summary` 和 `counts`，再按 `groups.keep`（本群自己改过、会保留的）、`add`（新版本带来的、会加入的）、`conflict`（两边都改了同一处、需要你选的）逐条展示。每条并排或上下显示 `original`、`group`、`template`。`line` 从原模板第 1 行起算。`group_diff` 和 `template_diff` 用 +/- 标明相对原文的增删。所有内容按纯文本展示。客户端和命令行的协议升级预览都不调用 AI，不返回解读字段，也无需轮询。

`choices` 是冲突编号到 `"group"`（保留本群的）或 `"template"`（用新模板的）的映射。可传部分选择再次预览。`merged_files` 为合并后全文，`diffs` 为相对本群现状的三份统一格式 diff，空串表示无变化。未选的冲突暂时显示本群原文，不能直接确认。选完后建议带完整选择重新预览，使用最新的 `preview_hash`。全部选完且确有变动才有 `can_confirm:true`。若电脑可能把升级要写的文件和仓库里的另一个名字当成同一个，预览和确认都拒绝，错误写明该改哪个名字；确认时仓库里还有没确认的这类名字也拒绝，不推送。`notes`、`merge.summary` 和 `overwrite_warning` 按界面语言写，切换语言后重新预览即可换掉。哈希按中文原文计算，不随语言变。

```json
{
  "args":["example-org/team-chat",null],
  "result":{
    "ok":true,"key":"example-org/team-chat","branch":"main","me":"alice",
    "base":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","approved":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    "version":"2.0","notes":"补充交接步骤。","customized":true,"overwrite_warning":"",
    "can_confirm":false,"choices":{},
    "merge":{
      "mode":"three-way","original_sha":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","original_version":"1.1",
      "summary":"保留 0 处本群改动，加入 1 处新内容，有 1 处需要你选。",
      "counts":{"keep":0,"add":1,"conflict":1},
      "groups":{
        "keep":[],
        "add":[{"id":"add-1","path":".bridge/VERSION","line":1,"original":"1\n","group":"1\n","template":"2\n","choice":null,"group_diff":"","template_diff":"--- 原文\n+++ 新模板\n@@ -1 +1 @@\n-1\n+2\n"}],
        "conflict":[{"id":"conflict-1","path":".bridge/PROTOCOL.md","line":1,"original":"交接\n","group":"写明负责人\n","template":"列出下一步\n","choice":null,"group_diff":"--- 原文\n+++ 本群\n@@ -1 +1 @@\n-交接\n+写明负责人\n","template_diff":"--- 原文\n+++ 新模板\n@@ -1 +1 @@\n-交接\n+列出下一步\n"}]
      }
    },
    "merged_files":{".bridge/PROTOCOL.md":"写明负责人\n",".bridge/TEMPLATE.md":"示例\n",".bridge/VERSION":"2\n"},
    "diffs":{".bridge/PROTOCOL.md":"",".bridge/TEMPLATE.md":"",".bridge/VERSION":"--- a/.bridge/VERSION\n+++ b/.bridge/VERSION\n@@ -1 +1 @@\n-1\n+2\n"},
    "preview_hash":"cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc"
  }
}
```

### `client_upgrade_bridge_confirm(key, preview_hash, confirm=true, choices=null)`

写锁。展示预览并询问“现在升级吗？”后，仅在用户明确同意时调用。可补齐预览中未选的冲突，已在预览中指定的答案不可变更。漏选、额外编号、无效选择或无实际变动均不提交。复核哈希、权限、已审基准和远端最新提交，只推送一次。若返回 `{ok:false,error}`，显示原因并重新预览。

```json
{"args":["example-org/team-chat","cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc",true,{"conflict-1":"group"}],"result":{"ok":true,"key":"example-org/team-chat","version":"2.0","sha":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"}}
```

命令行使用 `main.py upgrade-bridge <群键> [--choose conflict-1=group] [--choose conflict-2=template] [--confirm <预览哈希>]`。每个冲突指定一次，省略 `--confirm` 只预览。自动升级仅由扫描触发，保留本群独有内容的群继续按改过的群处理。

预览模式用 `DotBridgeData.upgradeBridgeStatus/upgradeBridgePreview/upgradeBridgeConfirm`。月沼观测站有自动更新通知和大版本升级，水鸟绘本组无写权限。栈道地图组通过 `&upgrade_merge=clean`、`&upgrade_merge=conflict`、`&upgrade_merge=missing`（默认）分别演示自动合并、逐项选择和找不到原模板。加 `&upgrade_error=1` 可模拟确认失败。

### `client_invite_preview(key, login)`

管理员预览协作者邀请。`owner_type` 来自仓库 `owner.type`，与权限说明一起计入哈希。权限是整个仓库的：仓库里有不止一个群（或邀请进的是 `.bridge/groups/` 下的群）时，`github_invite_note` 另写一句“他将能读这个仓库里所有群的信”；邀请进 `.bridge/groups/` 下的群时，`github_invite_comment` 以 `[<文件夹名>]` 开头。对方已能访问这个仓库、而仓库里有不止一个群（或邀请进的是 `.bridge/groups/` 下的群）时，不发邀请，返回 `code: "collaborator"` 和按界面语言写的 `message`（请他在“添加”里从这个仓库的群里选择这个群加入，默认群写作“默认群（`owner/name`）”；加入并审核后 Dot Bridge 登记他的名单行）；只有默认群的仓库照旧报错“已能访问”。组织仓库先给只读权限。个人仓库在 GitHub 上只能给写权限，对方接受后直接能写。`github_invite_note` 说明授权方式，`github_invite_comment` 为接受邀请后的提醒预览，安装链接指向 [ProjectUta/dot-bridge](https://github.com/ProjectUta/dot-bridge)。`files` 为空。账号无效、缺少管理员权限、对方已在群中或已是协作者时返回错误。

```json
{"args":["example-org/team-chat","MistQuill"],"result":{"ok":true,"key":"example-org/team-chat","branch":"main","base":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","login":"MistQuill","owner_type":"Organization","github_invite_note":"给 MistQuill 发只读仓库邀请；接受后自动 @ 他并附安装链接；装好 Dot Bridge 加入后自动升为写权限。","files":{},"preview_hash":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}}
```

### `client_invite_confirm(key, login, preview_hash, confirm=true)`

写锁。复核预览与权限后，组织仓库发送 `permission=pull`，个人仓库 PUT 省略权限参数，成功时登记本机待办。此操作没有 Git 提交。成功后显示 `message`（按界面语言写），`status` 固定为“已邀请”。CLI 为 `main.py invite <键> <login> [--confirm 哈希]`。

```json
{"args":["example-org/team-chat","MistQuill","aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",true],"result":{"ok":true,"key":"example-org/team-chat","status":"已邀请","github_invite":"sent","sha":null,"message":"已邀请：MistQuill"}}
```

### `client_group_info_preview(key, name, purpose, project="")`

群的“⋯”菜单“群信息…”。预览把本群根下的 `GROUP.md` 改成这三项：`name` 去掉首尾空白后 1 至 40 个可打印字符（与 `set_group_label` 同一个校验），`purpose` 是“开发”“闲聊”“其他”之一，`project` 可空，是 GitHub 的 `owner/name` 或 1 至 40 个字符、不含 `/ \ : @` 的名字。只在本机已审的 `GROUP.md` 之上改：远端的 `GROUP.md` 和本机已审基准不同时返回“远端群信息已变化，请审核后重新预览”；内容不变时返回“群信息没有变化”；只读群不能改。`files` 只有 `GROUP.md` 一个文件。

```json
{"args":["example-org/team-chat","讨论组","闲聊","example-org/tiny-tool"],"result":{"ok":true,"key":"example-org/team-chat","branch":"main","base":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","name":"讨论组","purpose":"闲聊","project":"example-org/tiny-tool","files":{".bridge/GROUP.md":"---\nname: 讨论组\npurpose: 闲聊\nproject: example-org/tiny-tool\n---\n"},"preview_hash":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}}
```

### `client_group_info_confirm(key, name, purpose, project, preview_hash, confirm=true)`

写锁。用户看过预览后传同样的三项和预览哈希。推送一个只改 `GROUP.md` 的提交（提交说明“更新群信息”，不带群名），推送前先记进本机自己的推送（`state.json` 的 `own_commits`），本机之后的扫描不为它告警；其他成员那边是一条“群信息”类告警，审过才显示新名字。推送紧接在本机已审基准之后、又没有别的待审改动时，本机当场显示新的群信息；否则等下一次扫描。返回 `label` 是之后显示的名字（本机改过名时仍是本机的名字）。

```json
{"args":["example-org/team-chat","讨论组","闲聊","example-org/tiny-tool","aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",true],"result":{"ok":true,"key":"example-org/team-chat","sha":"cccccccccccccccccccccccccccccccccccccccc","name":"讨论组","purpose":"闲聊","project":"example-org/tiny-tool","label":"讨论组"}}
```

### `client_mute_preview(key, on, platform=null)`

群的“⋯”菜单“静音此群…”（`on` 为 true）或“解除静音…”（false）。预览只改本人在名单里的平台一格：静音写成“已静音（YYYY-MM-DD）”（UTC 日期），解除写回静音前那一格（本机 `state.json` 的 `mute_prev_cell`；没有记录时是本机系统名），`platform` 给出时写它。只在本机已审的名单之上改：远端名单和本机已审基准不同时返回“远端成员名单已变化，请审核后重新预览”。只读群、本人不在名单上、还没入群、已退出时拒绝（侧边栏的 `can_mute` 与 `mute_reason` 是同一个结论）。`lines` 是卡片上的说明，用当前界面语言：静音三行（别人那边、本机、每位成员要审一次），解除一行；`waiting` 是本群待审里会移出的信数（格式错误的、忽略的、本机标为未读的不移出，不算）；`row_before`、`row_after` 是名单那一行改前改后的原样（线上值是中文），放在可展开的“将推送的改动”里；`platform` 是解除时写回的那一格（卡片里可改）。

```json
{"args":["example-org/team-chat",true,null],"result":{"ok":true,"key":"example-org/team-chat","branch":"main","base":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","on":true,"cell":"已静音（2026-12-20）","previous":"Windows","files":{".bridge/contracts.md":"…"},"lines":["别人：…","本机：…","每位成员要审一次这条名单改动。"],"waiting":2,"row_before":"| alice | Windows |","row_after":"| alice | 已静音（2026-12-20） |","platform":null,"preview_hash":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}}
```

### `client_mute_confirm(key, on, preview_hash, platform=null, confirm=true)`

写锁。用户看过预览后传同样的 `on`、`platform` 和预览哈希。推送一个只改 `contracts.md` 的提交（提交说明“更新成员状态”，不带群名），推送前记进本机自己的推送（`own_commits`），本机不为它告警；其他成员那边是一条名单告警（只改了这一格时归为“成员状态”），审过才生效。推送成功后本机当场生效（`state.json` 的 `muted`），静音时记下原来那一格（`mute_prev_cell`），本群待审的信（`waiting` 算的那些）移出待审、以后也不提醒（`quiet_names`）；推送时本群正在扫描的话，这一轮收尾不覆盖它。失败时给出原因，可重试，不自动重试。

```json
{"args":["example-org/team-chat",true,"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",null,true],"result":{"ok":true,"key":"example-org/team-chat","on":true,"sha":"cccccccccccccccccccccccccccccccccccccccc","muted":true}}
```

命令行：`main.py mute <群组键> [--off] [--platform <平台>] [--confirm <预览哈希>]`，规则与上面相同。

### `client_group_project_folders()`

抽屉和引导共用 `DotBridgeData.groupProjectFolders()`，每个群返回一行。只展示关联的 `workdir`（用户的工作克隆）。加入群组结果顶层的 `path` 是 Dot Bridge 收发用的独立克隆，不能作为工作目录。加入、建桥确认及命令行 `link-workdir` 的成功结果用 `project_folder` 返回同一结构（不带 `session_hooks`）。这里每行另带 `session_hooks`：引导关联该群文件夹时“在这个文件夹的 Claude Code 会话开头提醒信件”那个勾的初始值，与 `client_workdir_candidates` 的同名字段相同（已关联时是该文件夹里现在有没有，未关联时是分析后端是不是 Claude）；早期整仓群没关联文件夹，这里仍按未关联算，那个接口给的是群自己的克隆里现在有没有（见 `client_link_workdir`）。

```json
{"args":[],"result":[
  {"group":"example-org/team-chat","label":"团队","path":"/demo/team-chat","linked":true,"exists":true,"session_hooks":true},
  {"group":"example-org/maps","label":"地图","path":"/demo/maps","linked":true,"exists":false,"session_hooks":false},
  {"group":"example-org/notes","label":"笔记","path":null,"linked":false,"exists":false,"session_hooks":true}
]}
```

目录可用时显示「打开文件夹」「复制路径」和「在你的 AI 工具里打开这个文件夹工作，AI 就能读到群聊规则并收发消息。」复制使用该行的 `path`。已关联但找不到目录时保留路径并禁用打开。未关联时提示用户关联已有工作克隆或先克隆再关联。预览数据依次包含以上三种状态。

### `client_open_project_folder(group)`

`DotBridgeData.openProjectFolder(group)` 只接受群组键。后端复核关联及文件夹是否存在后调用资源管理器或 Finder。未知群、未关联、关联失效或无法打开时返回 `ok=false` 和本地化的 `error`。不接收路径参数。

```json
{"args":["example-org/team-chat"],"result":{"ok":true}}
```

### `client_add_group_check(link, branch=null, clone_dir=null, group=null)`

预检接受本人尚未列入名单的群，返回 `awaiting_write`，不发送加入请求。

克隆目录 `clone_dir` 与工作目录 `workdir` 独立，不能重叠。前者留空使用安装数据目录内的默认克隆。也可传绝对路径，选择新目录、空目录或（仅默认群）同一 GitHub 仓库的克隆根目录。预检返回目标 `path` 和是否复用已有克隆的 `reuse`，不创建目标目录。复用时核对拉取和推送地址，只更新 Git 引用，不检出文件。退出群组保留自选目录。命令行 `add-group` 和 `create-bridge` 均接受 `--clone-dir`。

页面依据 `code` 判断结果。预检可加入、只读、已添加分别为 `ready`、`readonly`、`already_added`。`group` 是同一仓库里另一个群的文件夹名（`.bridge/groups/<group>/`），结果另带 `group`，键为 `owner/name/<group>`，分支默认用本机默认群的分支；仓库里没有这个群时返回 `no_group`。不带 `group` 而仓库里除了默认群还有别的群时，预检不加入任何群，返回 `code: "groups"`、`status: "多个群"`、`key`（仓库）、`branch`、`exposure`、`can_create`（有默认群且有推送权限，可以在这个仓库里新建群）和 `groups`：默认群在前，每项为 `{group, key, label, status, reason, info}`，`group` 为 null 表示默认群，`status` 是对这个群预检的结果（“将加入”“只读加入”或“已添加”），`info` 是远端 `GROUP.md` 的`{name, purpose, project}`（还没人审过，页面只当文字画、标“未审”），没有或不合规时为 null。页面列出这些群，每行用自己的按钮调 `client_add_group(..., group=…)` 分别加入（带上预检时的分支，小群不传已有工作树；一个克隆目录只能给一个群用，第二个群加入时会被拒），那一行原地变成已加入。只有默认群的仓库，结果和以前一样。加入和建桥的目录错误包括 `clone_invalid`、`clone_exists`（默认目标已存在）、`workdir_overlap`，未分类失败为 `join_failed`。保留原有状态和错误说明。

预检不替用户选工作目录：结果不带 `workdir`，带了也是 null。状态不是“已添加”时（含下面的 `no_bridge`），结果另带 `workdir_candidates`：在本机找到的该仓库的克隆，最多 5 个，按找到的先后排列，每项为 `{"path": 绝对路径, "source": 来源}`。`source` 是 `default`（默认工作文件夹本身、它下一层的文件夹和它的 `owner/name` 子目录）、`claude`（用户主目录下 `.claude.json` 里 `projects` 的键名，即 Claude Code 打开过的文件夹；只取键名，文件的其他内容不读、不存、不记日志；开的是克隆里面的文件夹时往上找到克隆的根，列的是根）或 `sibling`（别的群工作目录的同级文件夹）。只看这三处，不往更深找。认定方法：直接读文件夹里 `.git`（目录，或写着 `gitdir:` 的文件；链接工作树按 `commondir` 找共用目录）所指的 Git 配置文件，取 `[remote "origin"]` 的 `url`（不跟 `include`），像加群时解析链接那样得出 `owner/name`，与群的键比较（不分大小写）。找的时候不起 Git 进程，也不联网：跳过链接和连接点（默认工作文件夹本身除外；云盘的文件夹不算链接，照常看）；读之前先看属性，内容不在本机、一读就要从云端取回的文件夹和文件（Windows 的脱机、打开时取回、读取时取回属性，macOS 的 dataless）跳过；Windows 上共享文件夹和网络驱动器里 Claude Code 打开过的文件夹不看；macOS 上桌面、文稿、下载、资源库等受系统保护的文件夹和其他卷，只在默认工作文件夹或某个群的工作目录也在里面时才看，Claude Code 打开过的文件夹路径上有链接时不看。关联时一定被拒的不列：用户主目录、磁盘根目录、与 Dot Bridge 的安装目录（其中的 `work` 文件夹除外）或数据目录重叠的、与这次加入要用的克隆目录 `path` 重叠的、与别的群的目录重叠的。检查的条目（目录项、项目名、文件夹；项目名与它的文件夹只记一次，从最后一个往前看）约 4000 个、耗时约 1 秒封顶，到了就只列已找到的。页面把它们列在工作目录栏下，点“用这个”只把路径填进栏，不加群。确认时将用户最终选择传给 `client_add_group`，传 null 表示不关联。根据 GitHub 返回的仓库键、推送权限、桥版本和成员名单做只读预检。成功时 `status` 为“将加入”“只读加入”或“已添加”，另带 `github`（仓库的 `owner/name`）、`branch`、`me`（本人在名单里的写法）、`scope` 和 `can_request`（没有推送权限、可以请求写权限时为 true）；“已添加”时没有 `path`、`branch`、`me`、`scope`。只读时 `reason` 说明原因。缺少 `.bridge/PROTOCOL.md` 时返回下例，`code` 与 `status` 都是 `no_bridge`，仅当 `can_create == true` 时显示建桥入口。

```json
{"args":["example-org/team-chat"],"result":{"ok":false,"status":"no_bridge","code":"no_bridge","path":"/demo/clone","reuse":false,"key":"example-org/team-chat","branch":"main","can_create":true,"error":"该仓库还没有桥","exposure":"private","workdir_candidates":[{"path":"D:\\Projects\\team-chat","source":"default"}],"one_click":false}}
```

预检只要没有出错，结果都带布尔值 `one_click`：有写权限、有桥、本版支持它的协议、仓库确知是私有，四条都成立时才为 true（`code` 为 `groups` 时说的是默认群）。在本机发现的群据此决定点一下就加入，还是先给用户看检查结果（见 `client_discovered`）。

预检、加入（含 `no_bridge` 和已添加）的结果都带 `exposure`，是同一次向 GitHub 查询得出的仓库可见性：`public`（公开仓库，信件、成员名单和状态全世界都能看到）、`internal`（企业内所有成员都能读）、`private` 或 `unknown`（GitHub 的回应里没有 `visibility` 也没有 `private`，或者值不认识）。判定只在 `swall/repoinfo.py` 的 `repo_exposure` 一处：有 `visibility` 时只看它，没有时 `private` 为 false 算公开、为 true 算私有。页面在结果头部为 `public` 和 `internal` 各写一行，`unknown` 不写、不拦。命令行 `add-group` 的 JSON 这时另带 `exposure_note`，是同一句话。预检不写任何文件；已添加的群，每次查询的结果按仓库记在本机 `state.json` 的 `repo_info`，加入或建桥成功时记下当时的结果作为基准。

### `client_add_group(link, workdir=null, confirm=false, branch=null, expected_status=null, clone_dir=null, group=null)`

传入预检的状态和克隆目录，成功代码为 `joined`、`readonly` 或 `already_added`，其余字段同预检（带了 `group` 时结果也带；`already_added` 没有 `path`、`me`、`branch`、`scope`），`project_folder` 同 `client_group_project_folders` 的一行。状态变化后重新确认。只读加入仅在本机登记。申请写权限须另外预览并确认仓库可见的评论（见 `client_write_request`），失败不会自动重试。有写权限且本人尚未入群时，Dot Bridge 等待首次审核。远端名单与已审基准一致后，自动登记本人和本机平台，失败后在后台重试。

用户核对预检结果并二次确认后传 `true`。重新检查远端和成员身份，成功返回“已加入”“只读加入”或“已添加”。此时若缺少桥，返回与预检相同的 `no_bridge` 结果。带了工作目录、分析后端是 Claude 而那个文件夹的 `.claude/settings.local.json`（或备份）已被 Git 跟踪时，照常加入、不写信件提醒，结果另有 `session_hooks_skipped: "workdir_tracked"`，窗口在加入完成时说一次原因。`.bridge/PROTOCOL.md` 不是普通文件时，失败代码为 `create_bridge`。命令行 `add-group` 同样输出含此状态的 JSON，提示可用 `create-bridge`，退出码为 1。

```json
{"args":["example-org/team-chat",null,true],"result":{"ok":true,"key":"example-org/team-chat","github":"example-org/team-chat","code":"joined","status":"已加入","reason":"","path":"data/groups/<摘要>/repo","reuse":false,"workdir":null,"me":"Me","branch":"main","scope":"bridge","exposure":"private","awaiting_write":false,"can_request":false,"project_folder":{"group":"example-org/team-chat","label":"team-chat","path":null,"exists":false,"linked":false}}}
```

### `set_group_label(group, label)`

修改本机显示名，只存在本机的 `config.json`，不进仓库、提交和评论。去掉首尾空白后须有 1 至 40 个可打印字符，输入中不能有换行；只有空白（含空串）时去掉本机改的名字，恢复群名（已审 `GROUP.md` 里的名字，没有时是仓库名）。返回的 `label` 是之后显示的名字。成功后重新载入群配置，抽屉和群列表立即使用新名称；会话报告的段头和给 AI 的说明（`CLAUDE.local.md`、全局说明里的段落，已打开时）也写这个名字，`GROUP.md` 里的名字从不写进去。群不存在或名称无效时返回 `{"ok":false,"error":"错误说明"}`。

```json
{"args":["example-org/team-chat","  讨论组  "],"result":{"ok":true,"group":"example-org/team-chat","label":"讨论组"}}
```

### `client_auto_handoff(group)`

不占用写锁，不联网。返回一个群“自动交给 AI”的开关、名单和现在能不能送：

- `on` 是这个群的开关，默认 false。`paused` 是本机所有群的暂停（`client_set_preferences` 的 `auto_handoff_paused`）。
- `members` 是本机已审名单里在群的成员（不含本人和已退出的），`trusted` 表示用户勾了他。开着而一个人都没勾，等于没开。
- `ready` 表示这个群现在能自动送，`why` 是第一个不能送的原因，能送时为 null：`no_workspace`（没关联工作目录，或关联的已失效）、`hooks_off`（没开“在这个文件夹的会话里带进交接单”）、`no_analysis`（不使用 AI 分析，或者是只读的群：只读群的信不分析）、`not_github`（仓库不在 GitHub 上，查不到是谁推送的）、`muted`（本人静音了这个群）、`group_alert`（有待审告警，或还没审过）、`no_session`（工作目录里没有开着、又能叫醒的 Claude Code 会话）。开关和暂停不算在里面。

```json
{"args":["example-org/team-chat"],"result":{"ok":true,"group":"example-org/team-chat","on":true,"paused":false,"members":[{"name":"Pal","trusted":true}],"ready":false,"why":"no_session"}}
```

自动送的是低风险的来信：不用点，直接交给工作目录里开着的 Claude Code 会话，会话先向用户说清要点，等用户点头。信不标已读，回执不勾，也不写成用户点了或审过。以下各条都满足才送（判断只在 `swall/autohandoff.py` 的 `judge` 一处），否则照旧等用户点：

- 开关开着、没有暂停、没有静音，发信人在名单里，这封信写给本人、格式正确。
- 把这封信推送到仓库的 GitHub 账号就是发信人（忽略大小写）。看的是让这封信成为现在这样的那次推送，只多了已读勾选的提交不算。信里的 `from` 和 Git 提交作者都是自己写的，不能算数；推送账号由 GitHub 记录，从仓库活动记录（`GET /repos/{owner}/{repo}/activity`）查，一个仓库一次扫描只查一轮，最多 3 页。强制推送、新建分支、合并拉取请求、本机合并别人的分支带进来的，以及先被人推上来、又被强制推送退掉、再由发信人带回来的（只看查到的那几页记录），都算看不出来。有一种分不出来：发信人把分支快进到别人的提交上，再自己推上去，GitHub 记的就是发信人推的，这样的信会当作发信人的。
- 本机的 AI 分析已完成，风险为低，没有可疑指令。
- 这个群没有待审的告警（含状态文件的）。
- 用户没有动过它：没有转交、回复、标已读后又退回待审。打开开关或勾上某人时已经在等的信也不送。
- 工作目录的钩子能带进交接单，默认会话（见 `handoff_confirm`）开着、能叫醒。不会为它新开会话。
- 一个群里自动送出、用户还没处理的信最多 5 封，24 小时里自动送出的最多 20 封（发信人改掉、删掉或替用户勾了已读的也算）。超出的留给用户点，以后也不自动送。

每次扫描末尾送，一个群合成一份交接单，上一份还没被会话领取时先不送下一份。会话没领取就关了，或一天没有领取，信回到没送过的样子，之后可以再送，一封信最多送 3 次；领取过一次就不再送。还没被领取时，群里来了告警、发信人退了群、重新分析后不再是低风险的，下一次扫描撤回。因为这些，或用户关闭、取消勾选、暂停而撤回的，不算在 3 次里。用户随时可以照常转交：还没被领取的自动投递会先撤回，这次转交没成也不放回，留给用户再转；同一份里的其他信一起撤回，下一次扫描再送。

### `client_set_auto_handoff(group, on, names)`

写锁。打开或关闭一个群的“自动交给 AI”，返回同 `client_auto_handoff`。`names` 是勾选的全部成员，每次给完整的名单；有人不是这个群现在的成员时返回 `ok:false`、`code: "stale"`，什么都不改。设置只存在本机 `config.json` 该群的 `auto_handoff`（`{"on": true, "from": ["Pal"]}`），不进仓库，群里别人看不到。扫描正在进行时也能改，改完马上算数。关闭或取消勾选以后不再送新的，已经送出、还没被会话领取的当场撤回（同一份里别人的信另成一份照常送），会话已经领取的不变。

```json
{"args":["example-org/team-chat",true,["Pal"]],"result":{"ok":true,"group":"example-org/team-chat","on":true,"paused":false,"members":[{"name":"Pal","trusted":true}],"ready":true,"why":null}}
```

### `client_link_workdir(group, folder, confirmed=true, session_hooks=null, running_hooks=null, legacy_hooks=false)`

抽屉和引导复用此接口。两参数调用保持原有行为。显式传第三个参数时只接受布尔值 true，否则返回 `confirm_required`。关联和解除关联分别返回 `code=linked`、`code=unlinked`，保留 `group` 和 `workdir`，另带 `project_folder`。群行文件夹按钮打开的卡片要选文件夹时转到“工作目录…”卡片；引导先展示群名、路径、与“工作目录…”卡片相同的信件提醒勾（初始值取 `client_group_project_folders` 该行的 `session_hooks`，确认时作为 `session_hooks` 传入）和“工作目录里的 AI 交接说明”是否打开（它只管 `CLAUDE.local.md`），用户确认后再关联。转交对话框里关联文件夹时同样给这个勾（初始值取 `handoff_preview` 该群的 `session_hooks`），选择文件夹后作为 `session_hooks` 传入。

写锁。把本机的一个文件夹关联为该群的工作目录，已关联别的文件夹时改成这个：先照 `client_unlink_workdir` 撤掉旧文件夹里的项，再关联新的。只读群也能用，它只改本机的配置和该文件夹里的设置，不碰仓库。`folder` 须是绝对路径。默认群的是该群仓库在本机的克隆（`origin` 指向同一个 `owner/name`），传它里面的任何文件夹都行，关联的是克隆的根目录，返回的 `workdir` 也是它；仓库里另外的群（键有三段）可以是任意文件夹，别的项目的、不是 Git 仓库的都行，但它自己不是 Git 工作树、下一层里却有 Git 项目时不收（`workdir_too_broad`）。都不能是用户主目录或磁盘根目录，不能与 Dot Bridge 的安装目录、数据目录（含各群的 Dot Bridge 克隆）或别的群的目录重叠，与加群时选工作目录的规则相同。例外是同一个仓库的几个群可以关联同一个文件夹（`locations.linked_groups`；旧的整仓群自己的克隆也算），本人在这些群里的成员名须相同（不分大小写）：另一个仓库的群已经在用时返回 `workdir_repo_conflict`，成员名不同时返回 `workdir_me_conflict`，仍不能一个套着另一个。一个文件夹有几个群时，信件提醒、`BRIDGE_ME` 和带进交接单的钩子是这个文件夹的，不是某个群的：不传勾选时保持文件夹现有的样子，勾掉对几个群都生效，返回的 `session_hooks`、`running_hooks` 照文件夹里实际有的给。`session_hooks` 是卡片上“在这个文件夹的 Claude Code 会话开头提醒信件”的勾选：`true` 时按 [SPEC-auto-setup](specs/SPEC-auto-setup.md) §2 往该文件夹的 `.claude/settings.local.json` 合并 `env.BRIDGE_ME` 和会话开头的 session-report 钩子（原文件先备份为 `settings.local.json.bak`，已有这个名字的文件时不覆盖；写之前先把这两个文件写进该仓库自己的 Git 排除文件，Git 已跟踪它们时返回 `workdir_tracked`）；对现在关联的文件夹传 `false` 撤掉它们，照 `client_unlink_workdir` 的规则（借用的文件夹关联以后不再合规则的，例如里面放进了 Git 项目，也能这样关掉；关掉 `running_hooks` 同样）；不传时现在关联的文件夹保持原样，别的文件夹在分析后端是 Claude 时写。`running_hooks` 是“在这个文件夹的会话里带进交接单”的勾选，转交对话框选“交给正在运行的会话”时和工作目录卡片里都有这个勾（卡片上关联了文件夹才能勾，也在那里关掉）：`true` 时另外合并五条钩子（SessionStart 的 session-start、UserPromptSubmit 的 handoff-inbox、SessionEnd 的 session-end、FileChanged 的 handoff-wake、PermissionRequest 的 handoff-permit），信件提醒没开的一并打开；`false` 时只从现在关联的这个文件夹撤掉这五条，信件提醒和 `BRIDGE_ME` 不动；省略或 `null`：维持原样，别的文件夹不写。不能同时传 `session_hooks: false` 和 `running_hooks: true`。升级、重装、启动和切换分析后端从不给没勾过的文件夹加这五条；勾过的照旧重写，缺 handoff-wake 或 handoff-permit 的（旧版写的）补上。Windows 上钩子由 Claude Code 直接启动，不经过 shell（`command` 是本安装的 Python，其余在 `args` 里），从哪种终端打开都一样；Claude Code 早于 2.1.139 时（问不出版本的算新；一时没答上来的先按 shell 写，下次启动再问）才跟着它会用的 shell 写：找得到 Git Bash（与 Claude Code 的找法相同：`CLAUDE_CODE_GIT_BASH_PATH`，再看 Git for Windows 的默认位置和 PATH 上第一个 git 所在安装的 `bin\bash.exe`；MinGit 没有）时写 sh 写法、不写 `shell` 字段，找不到时写 PowerShell 写法并写明 `"shell": "powershell"`；安装、升级时重新判断，还按 shell 写着的在切换分析后端和程序启动时也会；只重写本安装自己的条目。`running_hooks` 传了 `true` 而设置已被 Git 跟踪时同样返回 `workdir_tracked`。返回的 `session_hooks` 是文件夹里现在有没有信件提醒，`running_hooks` 是有没有带进交接单的钩子。这个文件夹不再带进交接单时（换了文件夹、关掉提醒或这五条、解除关联），那里还没被会话领取的投递当场撤回（见 `handoff_confirm` 的 `running`）。命令行 `main.py link-workdir <键> <目录> [--session-hooks on|off]` 走同一段逻辑。成功后窗口照常刷新，`drawer_data` 里该群的 `workdir` 随之变化。失败时配置和设置文件都不变，按原因带 `code`（见[失败代码](#失败代码)）。

早期的整仓群（配置里没有 `workdir` 键，`scope` 不是 `bridge`）的钩子就在群自己的克隆里。配置里有 GitHub 仓库名可以核对时，`drawer_data` 的群行用 `legacy_hook_folder` 给出这个文件夹，工作目录卡片显示它，两个勾的初始值照文件里实际有的给，“解除关联”不能点。改勾时传 `legacy_hooks: true` 和要改的那个勾（两个都不传时按参数无效拒绝）：只改这个文件夹里的钩子和它的记录，不写 `workdir`，返回的 `workdir` 仍是 null。后端在锁内核对 `folder` 就是该群现在的 `path`，不是时返回 `workdir_overlap`；不带这个参数时照旧不能关联群自己的克隆。`workdir` 为 null 的群不算早期的群。

带了任一个勾而 `data/hook_folders.json` 读不懂，或者设置文件、它所在的文件夹没有写入权限时，返回 `workdir_settings`，什么都不改。

每个新装的版本第一次启动时（`data/hook_version.json` 记着上次的版本），记录里信件提醒开着、文件夹里的钩子却不在了的（设置文件丢了、被换回旧的），补回信件提醒，早期整仓群的克隆也一样；补了和没补成都记进日志（`hook_restored`、`hook_restore_failed`）。勾掉的、用户在钩子命令后追加过自己命令的不补，带进交接单的五条不新加，`CLAUDE.local.md` 里用户手工删掉的段不写回。同一版本的后几次启动、扫描和切换后端都不补。

```json
{"args":["example-org/team-chat","D:\\Projects\\team-chat",true,true],"result":{"ok":true,"group":"example-org/team-chat","workdir":"D:\\Projects\\team-chat","session_hooks":true,"running_hooks":false}}
```

### `client_unlink_workdir(group)`

写锁。解除该群的工作目录：配置里的 `workdir` 置空。同一仓库还有别的群关联着这个文件夹时，写进去的都留着，只撤回这个群还没被会话领取的投递；最后一个群解除时（更改文件夹、退群、从本机移除也一样）才照下面的规则撤（`hooks.take_back`）。该文件夹 `.claude/settings.local.json` 里本安装合并的钩子按卸载的规则撤掉（`install_snapshot.unmerge_settings`，按命令认，用户在命令后追加过的算用户的），`BRIDGE_ME` 照关联时的记录收回（`install_snapshot.reclaim_identity`，与卸载相同：原来没有的删掉，原来是别的值的改回，原来就有或后来改过的保留）；`CLAUDE.local.md` 里本安装的说明段也撤掉；排除文件里本安装加的行在对应文件已不在时删掉；撤掉后变空的设置文件删掉，与现有设置只差本安装那几项的备份删掉，别的备份留着。设置文件里没有本安装的钩子（没往里写过，例如关联时 AI 后端不是 Claude，或者钩子已被删掉）时一个字节都不动，它是链接、读不懂也照常解除；还有本安装的钩子、但它（或所在的目录、它的备份）是链接或读不懂时不解除，返回 `code` 为 `workdir_settings` 的失败。文件夹已经不在时只改配置。没有关联时原样返回成功。

```json
{"args":["example-org/team-chat"],"result":{"ok":true,"group":"example-org/team-chat","workdir":null}}
```

### `client_choose_workdir(start=null)`

打开系统的选择文件夹对话框（pywebview 的 `FileDialog.FOLDER`，Windows 与 macOS 相同），用于选择独立的克隆目录，以及群的工作目录（加入、建桥的表单和“工作目录…”卡片各有“选择文件夹…”，选好的路径只填进栏里）。`start` 是现有文件夹的绝对路径时从那里打开，否则同 `setup_choose_folder`：从 `default_workdir` 打开，它也不可用时从安装目录打开。只返回路径，不写文件，也不关联。取消时返回 `{"path":null}`，所选不是现有目录的绝对路径、或目录本身是符号链接或重解析点时返回 `{"ok":false,"error":"…"}`。对话框本身打不开时返回不带 `error` 的 `{"ok":false}`（系统给的报错原文不是界面语言），由页面用自己的话说。

```json
{"args":["D:\\Projects"],"result":{"path":"D:\\Projects\\team-chat"}}
```

### `client_workdir_candidates(group)`

群“⋯→工作目录…”卡片打开前取的候选（侧边栏群行的文件夹按钮打开的卡片，点“选择文件夹”“重新选择文件夹”时也转到这张卡片）：在本机找到的该群仓库的克隆，找法、字段、来源和上限与 `client_add_group_check` 的 `workdir_candidates` 相同，另外不列该群现在关联的文件夹和该群自己的克隆目录。卡片带着它们打开，列在输入框下，点“用这个”只把路径填进输入框，仍要按“关联”。输入框里一打开就是现在关联的文件夹（上面一行写“已关联”；框里换成别的时，这一行写现在关联的是哪个），没什么要填的；没关联、又只找到一个时，框里先填好那一个，同样要按“关联”才算；找到几个时由用户选。`session_hooks` 是卡片打开时信件提醒的勾选；`running_hooks` 是关联的文件夹现在有没有带进交接单的钩子（UserPromptSubmit 的 handoff-inbox，连同会话报告钩子；同 `handoff_preview` 的 `groups[].running_hooks`），卡片上那个勾照它显示，为 false 时勾的下面写明勾上会加什么。只读：不写文件，也不关联。群不存在时返回 `{"ok":false,"error":"…"}`；旧配置里没有 GitHub 仓库的群返回空列表。

```json
{"args":["example-org/team-chat"],"result":{"ok":true,"group":"example-org/team-chat","candidates":[{"path":"E:\\Archive\\team-chat","source":"claude"}],"session_hooks":true,"running_hooks":false}}
```

### `client_discovered(refresh=false)`

在本机发现、还没加入的群（`swall/discovery.py`），侧边栏群列表与“＋ 添加”之间那一行、“添加”面板最上面用的是同一张表，`drawer_data` 的 `discovered` 与它相同（没有 `ok`）。两个来源：

- 本机文件夹里的克隆：找法同 `client_add_group_check` 的 `workdir_candidates`，只是不限仓库，也不看默认工作文件夹的 `owner/name` 子目录。origin 在 GitHub 上、`.bridge/PROTOCOL.md` 是普通文件的列为默认群，`.bridge/groups/` 下名字合规且有 `PROTOCOL.md` 的各列一个；有 `.bridge/DEVICES` 的仓库整个跳过。只看名字，读的文件只有 Git 配置和 `.git/HEAD`（取分支名），不打开信件、状态文件和 `GROUP.md`，不起进程，不联网。每天第一次扫描时找一次，`refresh` 为 true 时（“添加”面板打开时）马上再找一次，至多约一秒。结果记在 `state.json` 的 `discovered`；这一次没找完时（到了时间或条目上限，或者另一次查找正在读 `.claude.json`），上次找到的都留着，只更新和添上这次找到的。
- 已加入的群所在仓库里的其他群：每次扫描完一个群，从刚检查过的提交列出，记在 `state.json` 的 `repo_groups`。

每次返回前都去掉已加入的和用户忽略的，所以退出一个群、撤销忽略以后它又会列出。`items` 最多 20 项，还有别的时 `more` 为 true。每项为 `{key, github, subgroup, branch, folder}`：`subgroup` 为 null 表示默认群；`folder` 是找到它的文件夹，为 null 表示来自已加入的仓库；`branch` 是那份克隆当前所在的分支（读不到时为 null）或已加入的群所用的分支。`ignored` 是用户忽略的群，按名字排，每项为 `{key, github, subgroup}`，设置里据此撤销。这些都只是提示：加入照旧走 `client_add_group_check` 和 `client_add_group`，从 GitHub 拉取，首次审核整个群目录，审完前不分析、不发信。

页面点“加入”时先预检，只看结果的 `one_click`：为 true 直接加入，不选工作目录；否则打开“添加”面板，停在检查结果。来自文件夹的先按仓库的默认分支查，那里没有这个群时才按 `branch` 查（与默认分支相同就不再查）。

```json
{"args":[true],"result":{"ok":true,"items":[{"key":"example-org/team-chat/side-proj","github":"example-org/team-chat","subgroup":"side-proj","branch":"main","folder":null},{"key":"example-org/library","github":"example-org/library","subgroup":null,"branch":"main","folder":"D:\\Projects\\library"}],"more":false,"ignored":[{"key":"example-org/old-notes","github":"example-org/old-notes","subgroup":null}]}}
```

### `client_discovery_ignore(item, on=true)`

`item` 是 `client_discovered` 里一项的 `key`。`on` 为 true 时以后不再列出它，为 false 时撤销。只改本机设置 `discovery_ignored`，不占写锁；用链接照样能加入，加入后这条忽略随之去掉。

```json
{"args":["example-org/library",true],"result":{"ok":true,"item":"example-org/library","ignored":true}}
```

### `client_leave_group_preview(key)`

返回退出预览，`description` 用于展示，`local_only` 表示只清理本机。该群工作目录的设置里可能还有本安装的钩子时，`description` 末尾加一句会撤掉信件提醒、账号照记录收回；钩子已被用户删掉、只剩 `BRIDGE_ME` 的记录时只说账号照记录收回。退出时照 `client_unlink_workdir` 的规则撤掉；撤不掉的（设置是链接、读不懂或写不进去）不挡住退出，原样留给卸载处理。

```json
{"args":["example-org/team-chat"],"result":{"ok":true,"key":"example-org/team-chat","description":"只读群无法通知其他成员，只会从本机移除","local_only":true,"preview_hash":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}}
```

### `client_leave_group_confirm(key, preview_hash, confirm=true)`

写锁。核对预览后，仅推送本人名单状态并清理本机群数据。只读或本人已退出时只清理本机。工作目录和 GitHub 协作者权限保留。CLI 为 `main.py leave-group <键> [--confirm 哈希]`。

```json
{"args":["example-org/team-chat","aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",true],"result":{"ok":true,"key":"example-org/team-chat","status":"已退出","local_only":true}}
```

### `client_notices()`

读取本地全群通知信箱，按时间倒序返回最近 30 天的记录。`title` 和 `text` 已按界面语言写好，直接显示。只有其中 `read=false` 的条目计入 `unread`。打开信箱只读本机状态。

```json
{"args":[],"result":{"ok":true,"unread":1,"notices":[{"id":"n1","key":"example-org/team-chat","label":"讨论组","kind":"announcement","title":"管理员公告","text":"下周例会改为周四。","at":3600,"read":false,"sender":"MistQuill"}]}}
```

Dot Bridge 自己写的通知另带下列字段，存的是怎么写这句话，读取时按当时的界面语言写进 `title` 和 `text`。页面不用自己查这些键。

| 字段 | 含义 |
| --- | --- |
| `title_key` | 标题的文案键。没有时，`title` 是该类通知的固定中文标题，或是“已读未同步”“信件未发出”的，按界面语言写，其余原样返回 |
| `text_key` | 正文的文案键，例如 `grp_notice_joined_group`。公告没有此键，正文是管理员的原话，不翻译 |
| `params` | 正文和标题用到的值，例如 `{"group": "讨论组"}`。其中 `detail` 是中文的失败原因，读取时一并翻译 |
| `summary_key` | 公告的固定摘要（未使用 AI、分析失败）的文案键 |

这样的通知存进 `data/state.json` 的 `title` 和 `text` 是中文原文，供旧版本读取。没有这些键的旧通知按原文对照固定句式翻译，对不上的照原样返回。

`at` 为 Unix 秒，公告的 `sender` 为 GitHub login，正文按纯文本显示。类型为 `invite_accepted`、`invite_declined`、`member_joined`、`member_left`、`member_muted`、`member_unmuted`、`write_granted`、`joined_group`、`announcement`、`delivery_failed`、`handoff`（转交后 24 小时还没标为已读，或没有会话领取）、`update`（客户端或桥更新）、`instructions`（第一次在全局 AI 说明文件里写了说明：哪些文件、在哪里关）、`repo_public`（已添加的群所在的仓库从私有或企业内可见变成了公开：哪一次查询先看到就由它记一条，同一次变化只记一次；第一次查到的结果只作基准，公开变回私有不记）。`repo_public` 不受免打扰和静音影响，照常进气泡。本人已静音的群，其余通知（`delivery_failed` 除外）记为已读，不进气泡，也不算进 `unread`。投递失败标题为“已读未同步”或“信件未发出”，text 含文件名和原因。管理员可在通知面板[预览并发送公告](multigroup.md#管理员公告)，也可使用 CLI `main.py announce <群组键> --file <UTF-8 文件> [--confirm <预览哈希>]`。

### `client_notice_history(offset=0, limit=50)`

全群记录按时间倒序分页，包含超过 30 天的通知，合计最多 500 条。各条的字段与 `client_notices()` 相同。分页参数为非负整数。

```json
{"args":[50,50],"result":{"ok":true,"total":12,"notices":[]}}
```

### `client_mark_notices_read(ids=null)`

写锁。传入编号列表可将选中项标为已读，省略或传 null 将全部记录标为已读。重复调用结果相同。

```json
{"args":[["n1"]],"result":{"ok":true}}
```

### `client_mark_notices_unread(ids)`

写锁。把 `ids` 列出的通知标回未读，铃铛上的未读数随之增加。不再进托盘提示。通知列表开着时，页面不会因为它还显示着就再标已读，下次打开列表时照常标已读。

```json
{"args":[["n1"]],"result":{"ok":true}}
```

#### 已删除的 `client_join_roster_preview(key)`

有写权限且缺少在群名单行时自动登记。

#### 已删除的 `client_join_roster_confirm(key, preview_hash, confirm=true)`

Dot Bridge 自动推送本人名单行。原手动 CLI 同步移除。

#### 已删除的 `client_member_events()`

读取通知使用 `client_notices()` 和 `client_notice_history()`。

#### 已删除的 `client_dismiss_member_event(id)`

使用 `client_mark_notices_read([id])` 标为已读，记录继续保留。

### `client_pending_invites()`

仅列出本机发出的待办。`invited` 为组织邀请待接受，`accepted` 为组织邀请已接受、等待加入请求，`accepted_write` 为个人仓库邀请待接受并发送安装提示。`invited_at` 为 Unix 秒。

```json
{"args":[],"result":[{"key":"example-org/team-chat","label":"讨论组","login":"MistQuill","stage":"accepted_write","invited_at":3600}]}
```

#### 已删除的 `client_remove_group(key, confirm=false)`

旧接口 `client_remove_group` 及 CLI `remove-group` 已删除，退出群请使用上方两步接口。`add-group` 保留 `--branch`、`--me`、`--workdir` 和 `--dry-run` 选项，`link-workdir <键> <工作目录>` 可在加入后单独关联目录。

## 抽屉、群聊与窗口

### `drawer_data(groups=null, version=null)`

`language` 是当前界面语言（zh、en 或 ja）。别的窗口或安装引导改了语言时，侧边栏在下一次刷新时看到它变了，就切换页面。这份数据只重新计算了部分群时，再取一次完整的。

传入群键数组时重新计算所列群，其他群使用上次结果，返回完整视图。首次调用或群配置变动后重建缓存。回执入队后该信移出 pending，未读与 New 计数同步减少。待审信带有当前 blob；`archives` 和 `local_unread` 只在成立时才有，含义同 `chat_data` 的信件行。

信箱通知和待办邀请通过独立 API 获取，信件历史、未读、待审、pending、提醒弹窗及 AI 交接均不计入这两类记录。

`muted` 为 true 时本人已静音这个群（本机生效的，见 [多群组](multigroup.md#静音)）：群行显示“已静音”标签，不显示未读和新信数字，排在“已静音”一段。`new` 不算静音期间到的信（解除后也不算）。`can_mute` 是菜单能不能静音或解除，不能时 `mute_reason` 是 `readonly`、`not_member`、`not_joined` 或 `departed` 之一，菜单按它给出禁用原因。

`label` 是群的显示名，只在 `groups.group_label` 一处算：本机改过的名字（`set_group_label`）优先，其次是本群已审的 `GROUP.md` 里的名字，都没有时是仓库名（同一仓库里别的群是“仓库名 · 文件夹名”）。`group_name` 是不算本机改名的那个名字，本机改过时另带 `renamed: true`。本群已审的 `GROUP.md` 合规时带 `info`：`{name, purpose, project}`，`purpose` 是线上值“开发”“闲聊”“其他”之一（显示时经 `DotBridgeI18n.wire("group_purpose", …)`），`project` 可为空串，只用来显示；没审过或不合规时没有 `info`。

每个群含布尔字段 `awaiting_write`（只读且已发送加入请求）和 `auto_handoff`（“自动交给 AI”开着，名单里也有人，见 `client_auto_handoff`），以及 `exposure`（本机最近一次查到的仓库可见性，取值同 `client_add_group_check`，还没查过时为 `unknown`，不联网；`public` 时群名那一行末尾一直带“公开”标签）。关联了工作目录的群另带 `workdir`（本机的绝对路径，见 `client_link_workdir`），没关联时没有这个字段；早期整仓群改带 `legacy_hook_folder`（钩子所在的群自己的克隆，见同一节）。待审信件也带有发信人的 `departed`。

`discovered` 是在本机发现、还没加入的群，见 `client_discovered`。

`hotkey` 是设置里的全局快捷键（空串表示关闭）。`hotkey_ready` 表示它此刻能用：由 Windows 的托盘注册，程序运行时都能用，与登录时启不启动无关；托盘不在（它崩了）时、这个组合键被别的程序占着没注册上时（托盘写进 tray.json 后可见页面随即收到刷新通知）、以及 macOS 上为 false，页面底栏这时不显示快捷键提示，边缘呼出条的提示只写点击。

群列表的顺序只在 `clientapi.group_order` 一处算（`client_groups`、星标、公告选群也用它），分三段，每个群带 `band`：`active`（有待审告警或扫描错误；或者 14 天内有新信、有未读或待审信、还没扫描过），段内按活动时间倒序，同时间按显示名；`muted`（本机静音且没有告警和错误，按显示名）；`quiet`（其余，按活动时间倒序，侧边栏收进末尾的“较久没有动静”）。活动时间 `activity`（UNIX 时间，秒，可为 null）是本机扫描第一次看到新信的时刻（`state.json` 顶层的 `activity_at`：已检查提交的 inbox 里出现了上一个已检查提交的 inbox 和 archive 都没有的文件名；加入或建桥、群的第一次检查也算），没有记录时退回最新信件文件名里的时间，比现在晚一天以上的当作没有，文件名写成将来的时间不会把群钉在最上面。`last_activity` 仍是已检查快照中收件箱和归档的最新信件文件名里的时间，以不含时区的 ISO 字符串返回，无可用时间时为 null。`alarm` 表示有待审告警。`shown_name` 是显示用的名字：和另一个群的显示名忽略大小写后相同时写成“显示名 · 键”，否则同 `label`；`pending`、`starred` 各行的 `label` 也用它。`starred` 按群列表的顺序排，同一群里保持原顺序。`group_list_quiet_open` 是“较久没有动静”是否展开（本机 `settings.json`，默认 false），用 `client_set_preferences` 改。`scope` 为 repo 或 bridge。`reminder_mode` 为群的生效模式，`reminder_follow` 表示是否跟随全局。只读群包含 `readonly: true` 和 `readonly_reason`（固定的中文值，见开头的表），旧配置没有存原因时为“该群为只读”。

不占用 UI 写锁。`groups[].unread` 统计已检查提交的 inbox 中本人回执未勾选的信件，扣除本机正在同步或已同步的同一版本回执。`groups[].new` 统计其中本机尚未打开当前 blob 的信件，包括已离开待审队列的信件。`groups[].pending` 是该群待审信件数。`pending` 数组先列所有群的未确认告警（`kind: "warning"`），再列信件（`kind: "letter"`）。每群当前已检查的完整提交至多对应一条告警，跨文件累计。单群扫描失败时，该群的 `error` 字段给出原因，其他群的结果照常返回。待确认期间告警的 `is_new` 为 true。待审信件的 `is_new` 表示本机尚未打开当前 blob，与转到状态无关。

`files[].status` 描述该路径在累计区间两个端点的变化。`A` 为新增，`M` 为修改，`D` 为删除，`reverted` 表示两端相同。因名字而告警的路径（电脑可能和另一个名字当成同一个，如 `.BRIDGE`、挨着 `PROTOCOL.md` 的 `protocol.md`）两端相同或没有基准时记作 `A`，`get_change` 给出它的全文；它另带 `name_note`，按界面语言写明另一个名字和危险在哪，显示在路径的下一行。这样的路径若是本群文件夹里的文件夹，`get_change` 只列里面的文件名，不解读。旧缓存或无法比较时为 `unknown`。有两种项另带 `label`，界面显示 `label`，调用 `get_change` 和 `ack` 时仍传 `path`：无法比较改动时，列表里会有一项不是文件而是说明，`label` 按界面语言写；路径里有看不见的字符时，`label` 把它们写成 `<U+202E>` 这样。首次扫描按配置的 `scope` 提示审核整个仓库或整个 `.bridge/`，首次提示的 `files` 只列因名字而告警的路径，没有就为空。后续扫描在 `bridge` 范围内只返回该目录下的改动。`explain_status` 汇总各文件的解读状态，优先级依次为 `pending`、`error`、`done`、`none`。

有提交人记录时，告警和它的 `files[]` 各带 `committers` 数组，没有记录时省略。提交人就是扫描记下的提交作者（Git author），与 `get_state` 告警文件的 `authors` 同源。告警上的数组按首次出现的顺序去重，汇总各文件的提交人。每项含 `name`、`git`、`login` 和 `member`。`name` 是 Git 名字，没有名字时用邮箱。`git` 是完整的“名字 <邮箱>”。`login` 是 GitHub 按提交邮箱对应的账号，没查到时为 null。`login` 与该群名单上的成员 ID（含已退出的）在忽略大小写后相同时，`member` 为该成员 ID，否则为 null。后端不按 Git 名字猜成员。名字和邮箱是自报的，没有验证；`login` 也是按这个自报的邮箱对上的，同样不能证明是谁提交的。后端已去掉看不见的字符并截短：`name` 最多 64 字，`git` 最多 128 字。页面只按纯文字显示它们。

```json
{
  "args": [],
  "result": {
    "ok": true,
    "groups": [
      {
        "group": "example-org/team-chat",
        "label": "讨论组",
        "group_name": "讨论组",
        "info": {"name": "讨论组", "purpose": "开发", "project": ""},
        "last_activity": "YYYY-MM-DDT09:00:00",
        "activity": 1767225600,
        "alarm": false,
        "band": "active",
        "shown_name": "讨论组",
        "scope": "bridge",
        "reminder_mode": "focus",
        "reminder_follow": false,
        "auto_popup": false,
        "me": "Me",
        "exposure": "private",
        "muted": false,
        "can_mute": true,
        "mute_reason": null,
        "awaiting_write": false,
        "auto_handoff": false,
        "unread": 1,
        "new": 1,
        "pending": 1,
        "scanned_at": 1800,
        "not_scanned": false
      }
    ],
    "pending": [
      {
        "kind": "warning",
        "group": "example-org/team-chat",
        "label": "讨论组",
        "sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        "title": "仓库改动：1 个文件",
        "files": [{"path": ".bridge/notes.txt", "status": "M",
                   "committers": [{"name": "Tester", "git": "Tester <tester.local>", "login": "Pal", "member": "Pal"}]}],
        "committers": [{"name": "Tester", "git": "Tester <tester.local>", "login": "Pal", "member": "Pal"}],
        "explain_status": "done",
        "is_new": true,
        "queue_key": "[\"warning\",\"example-org/team-chat\",\"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\"]"
      },
      {
        "kind": "letter",
        "group": "example-org/team-chat",
        "label": "讨论组",
        "filename": "YYYYMMDD-0900-接口.md",
        "title": "接口",
        "sender": "Pal",
        "display_name": "风筝",
        "departed": false,
        "queue_key": "[\"example-org/team-chat\",\"YYYYMMDD-0900-接口.md\",\"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\"]",
        "blob": "dddddddddddddddddddddddddddddddddddddddd",
        "is_new": true,
        "archives": true
      }
    ],
    "starred": [
      {
        "group": "example-org/team-chat",
        "label": "讨论组",
        "filename": "YYYYMMDD-0900-接口.md",
        "title": "接口"
      }
    ],
    "group_list_quiet_open": false,
    "auto_handoff_offered": true,
    "discovered": {"items": [], "more": false, "ignored": []},
    "reminder_mode": "normal",
    "hotkey": "Alt+Z",
    "hotkey_ready": true,
    "status": {
      "level": "amber",
      "line": "有 1 封待审信",
      "extra": [],
      "scanning": false
    },
    "theme": "system",
    "language": "zh",
    "drawer_open": true,
    "chat_open": false
  }
}
```

### `open_chat(group, focus=null)`

打开成功后刷新一次可见侧边栏。侧边栏已经收起或关闭时（例如点了加群再关窗，做完后页面才调用）不弹出窗口，结果相同，侧边栏再打开时卡片以这个目标一起出现。

不占用写锁。省略 `focus` 或传 null 时打开群聊。传文件名时定位该群已扫描的信件。待审信件同时成为当前审核项，格式错误或链接的原文可从 `get_state().letter.body` 读取。告警使用字符串 `"warning:<sha>"`，前缀后的值必须是该群当前已检查且仍待确认的 40 位小写十六进制提交号。参数无效、提交过期或告警已确认时返回 `{"ok":false,"error":"..."}` 并保留原卡片目标。

扫描触发的安全提醒沿用原有路径。新信自动弹出由 [client_set_auto_popup](#client_set_auto_popupgroup-on) 控制，窗口收到请求时会再次核对目标。

```json
{
  "args": [
    "example-org/team-chat",
    "warning:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
  ],
  "result": {
    "ok": true,
    "group": "example-org/team-chat",
    "label": "讨论组",
    "filename": null,
    "warning": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
  }
}
```

### `chat_data(group, groups=null, version=null)`

返回指定群的数据。groups 给出本次变更的群，目标群不在范围内时复用缓存。messages 的 blob 标识当前原信版本。read_pending 表示本地已读同步中，send_pending 表示发送中，mention_pending 表示提醒待发送。还没推送的行带 outbox_id 和 `attempts`，窗口里发的信另带 `undo_until`（撤销窗口到期的时刻，秒；过了这个时刻才推送）；试过还没推出去时另有 `last_error` 和 `next_attempt`（下次重试的时刻）。delivery_failed 为 read 或 compose 时可使用 outbox_id 操作失败任务，last_error 为原因。失败的回执是这封信旧的一版的（或旧版转交时自动排的）时另有 `receipt_replaceable: true`：现在这一版照样可以标为已读，新回执换掉它。发布成功到扫描追上之间会显示本地补充记录。

信件行另有：`archives`（我未读时：我是最后一个没读的人，标为已读会把信移入 archive/）；`handled`（不在待审时，本机对它做过什么：`{status, at}`，status 为 `ignored`、`marked_read`、`read_elsewhere` 或旧数据的 `replied`，at 为时刻，旧数据为 null）；`local_unread`（本机标为未读、远端仍是已读：`{at}`；这时 `pending` 为 true，信可能已在 archive/；只给队列里的这一版，已忽略的不给）。

`shown_name` 同 `drawer_data().groups[].shown_name`，聊天卡片的标题用它。`theme` 同 `client_theme()`。`members` 为在群候选对象，含 `id`、`display_name`、`departed`。`member_info` 保留完整历史成员信息，`messages[].departed` 标识已退出的发信人。

`exposure` 同 `drawer_data().groups[].exposure`：`public` 时标题的群名后面带同样的“公开”标签。

`purpose` 是本机已审的 `GROUP.md` 里的用途（线上值 `开发`、`闲聊`、`其他`，同 `drawer_data().groups[].info.purpose`），没有合规的已审 `GROUP.md` 时为 null。打开 `闲聊` 群时，发信框里还没有字的新信类型预选“闲聊”；已有草稿时不动。

`messages[].seen` 表示本机已打开当前 inbox 信件的这个 blob。归档行返回 false。`unread` 由本人回执决定，展开信件后仍可为 true。

`messages[].handoffs` 是这封信的转交记录（从早到晚，见 `handoff_confirm`）。`outcome` 另有交给正在运行的会话的三种：`queued_for_session`（等会话领取）、`claimed`（已被会话领取，`claimed_at` 是领取的时刻）、`unclaimed`（24 小时没有会话领取，`code` 为 `expired`；或指定的会话没领取就结束了，`code` 为 `session_ended`；或会话领取前撤回了，`code` 为 `withdrawn`（这封信又转到了别处、标为已读、回复、忽略、在别处已读、被发信人改了、随群静音离开待审或要重做分析）、`withdrawn_off`（自动送的，用户关闭、取消勾选或暂停了“自动交给 AI”，条件不再满足，或同一份里的另一封撤回了）或 `withdrawn_other`（同一份交接单里的另一封信这样了，这封又没能重新投递，回到待审、可以再转），或 `withdrawn_folder`（工作目录不再带进交接单：解除关联、换了文件夹、关掉提醒或带进交接单的钩子、退群、卸载；回到待审、可以再转））。交给会话的记录另有 `session`（`{short, title}`，发送那一刻的样子；没有指明会话时为 null）、`can_wake`（那一刻它能不能被叫醒，没有指明时为 null）和 `rung_at`（叫醒它的钩子跑过的时刻，还没有时为 null）：`queued_for_session` 加 `rung_at` 就是已经叫过、它还没腾出手来领。别的记录这三项都为 null。还在待审的信只列待审的这一版的记录：发信人改了信以后，转出去的是旧版，新版的卡片上不写“已转给”。不在待审的信列出各版的记录。

`messages[].handoffs[].origin` 是这次转交的来历：`clicked`（用户点的，旧版的记录也算）或 `auto`（自动送的，见 `client_auto_handoff`）。自动送的信被会话领取以后仍是未读、待审，不算“转交过”，照常提醒，没有回执、通知和一天后的提醒；用户再转它时照常处理，那条新记录是 `clicked`。

待审的信另有 `auto_held`：这个群开着“自动交给 AI”、发信人在名单里、信还没有自动送出时，为 `{code, who}`，说明为什么没送；其他情况为 null。`code` 取值：`pusher_other`（推送它的是别的账号，`who` 是那个账号，其他取值时 `who` 都为 null）、`pusher_unknown`（查不到或看不出是谁推送的）、`risk`（不是低风险，或有可疑指令）、`no_analysis`（没有 AI 分析）、`group_alert`（群里有待审告警）、`no_workspace`（没关联工作目录）、`hooks_off`（工作目录的会话不带进交接单）、`no_session`（没有能送的会话）、`paused`（本机暂停了）、`many`（自动送的到了上限，这封以后也不自动送）、`earlier`（打开开关或勾选发信人时它已经在等）、`wait`（还在查，或等下一次扫描送）。

有效信件的 `read_by` 按原信回执顺序列出已勾选的在群成员 ID，`readers` 按原顺序列出在群的收件人（已静音的也在，聊天卡片把他的小框标成灰色的“已静音”），`readers_total` 是其中要等的人数（不算已静音的）；有已静音的收件人时另带 `muted_readers`。`read_by_me` 与 `unread` 只看本人那一格回执。`reply_default` 是回复这封信默认发给谁（原发件人，已静音的也是；原发件人已退出或还没入群时为空，只能回复全部），`reply_all_default` 是回复全部时发给谁（再加上原收件人中不是自己、不在群里也没静音的人）；本人自己的信两者都是原收件人中在群、没静音的人（都已静音时是其中还在群里的人），发件箱里还没扫描到的本人信件也带这两项。界面和命令行都只读这两个字段。静音期间到的信 `seen` 为 true（不标新，解除后也不），另带 `quiet: true`（没有“标为新信”）。格式错误项省略这些字段。

`members[].state` 与 `member_info[].state` 是成员的状态：`active`、`muted`（已静音，本机已审）、`not_joined`、`departed`。`muted` 为 true 时本人已静音这个群（标题旁的标签）。

`me` 为当前用户在这个群的成员标识，供群聊卡片渲染成员和收件人。

`warnings` 是当前群仍待确认的告警数组，无告警时为 `[]`。每项包含抽屉告警的全部字段，另有字符串 `detail`。它按文件顺序拼接当前语言的缓存解读，每段首行为路径，段间隔一个空行；尚无解读时为空串。其他文件仍在分析时，也可先显示已完成的解读。文件 diff 在展开时按需调用 `get_change(group, sha, path)`。

不占用 UI 写锁。按时间从早到晚返回全群消息。有效信件优先用原信的一句话摘要，缺少时取首个非空正文行（最多 200 字符）。`reply_count` 统计当前提交中直接以本信为 `reply_to` 的历史信件。`key_points` 每行一个对象，依次为 `situation`（要我们做什么、回答什么、有什么影响，含问我们的问题）、`differs`（和我们的计划不同的地方）、`said`（其余新的决定和消息）、`did`（对方做完的、影响我们的事），没有可写的那一类没有对象（见 SPEC.md §4）。没有通过校验的分析时返回空数组和 null 风险。格式错误项另含 `format_error: true`、`error`，发件人可能为空。未完成首次扫描时 `sha` 为 null、数组为空、`reason` 为 `not_scanned`。

```json
{
  "args": [
    "example-org/team-chat"
  ],
  "result": {
    "group": "example-org/team-chat",
    "label": "讨论组",
    "shown_name": "讨论组",
    "exposure": "private",
    "purpose": "开发",
    "muted": false,
    "theme": "system",
    "sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    "me": "Me",
    "truncated": 0,
    "members": [
      {"id": "Me", "display_name": "Me", "departed": false, "state": "active"},
      {"id": "Pal", "display_name": "风筝", "departed": false, "state": "active"}
    ],
    "member_info": [
      {"id": "Me", "departed": false, "state": "active"},
      {"id": "Pal", "departed": false, "state": "active"},
      {"id": "Kite", "departed": true, "state": "departed"}
    ],
    "ok": true,
    "warnings": [
      {
        "kind": "warning",
        "group": "example-org/team-chat",
        "label": "讨论组",
        "sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        "title": "仓库改动：1 个文件",
        "files": [{"path": ".bridge/notes.txt", "status": "M",
                   "committers": [{"name": "Tester", "git": "Tester <tester.local>", "login": "Pal", "member": "Pal"}]}],
        "committers": [{"name": "Tester", "git": "Tester <tester.local>", "login": "Pal", "member": "Pal"}],
        "explain_status": "done",
        "is_new": true,
        "queue_key": "[\"warning\",\"example-org/team-chat\",\"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\"]",
        "detail": ".bridge/notes.txt\n新增了首次扫描的说明。"
      }
    ],
    "messages": [
      {
        "key": "example-org/team-chat/inbox/YYYYMMDD-0900-接口.md",
        "group": "example-org/team-chat",
        "label": "讨论组",
        "filename": "YYYYMMDD-0900-接口.md",
        "folder": "inbox",
        "time": "YYYY-MM-DDT09:00:00",
        "from": "Pal",
        "to": [
          "Me"
        ],
        "type": "提问",
        "mention": false,
        "reply_to": "",
        "title": "接口",
        "summary": "请确认字段。",
        "read_by_me": false,
        "read_by": [],
        "readers": ["Me"],
        "readers_total": 1,
        "reply_default": ["Pal"],
        "reply_all_default": ["Pal"],
        "departed": false,
        "archives": true,
        "blob": "dddddddddddddddddddddddddddddddddddddddd",
        "unread": true,
        "seen": false,
        "queue_key": "[\"example-org/team-chat\",\"YYYYMMDD-0900-接口.md\",\"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\"]",
        "pending": true,
        "handoffs": [{"id": "0123456789abcdef0123456789abcdef", "at": 1767315600.0, "target": "codex-cli",
                      "label": "Codex CLI", "mode": "new", "outcome": "started", "code": null, "origin": "clicked",
                      "note": true}],
        "auto_held": null,
        "risk_level": "low",
        "sender": "Pal",
        "display_name": "风筝",
        "key_points": [
          {
            "kind": "situation",
            "text": "请我们核对字段。"
          },
          {
            "kind": "differs",
            "text": "对方想先发布；我们打算先核对。"
          },
          {
            "kind": "said",
            "text": "字段名周五定稿。"
          },
          {
            "kind": "did",
            "text": "完成草稿。"
          }
        ],
        "reply_count": 0,
        "starred": true
      }
    ],
    "focus": "warning:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
  }
}
```

### `close_chat()`

不占用写锁。隐藏卡片并刷新一次可见侧边栏。侧边栏没开着、托盘也不在时（扫描单独弹出的卡片），随后结束窗口进程，见[关闭窗口](#关闭窗口)。卡片可从头部拖动；Windows 卡片四边及四角支持拖动调整大小，macOS 用系统的窗口边缘；最小尺寸为 480 × 520 逻辑像素。拖动或调整后的位置和大小（`chat_bounds`）下次启动时校验后沿用：所在显示器不在、头部不在任何工作区里时回到默认位置，比工作区大时缩进工作区。默认位置在侧边栏所在显示器上、侧边栏旁边较宽的空处居中，与侧边栏相隔 14 逻辑像素；两边都放不下最小宽度时，以最小宽度贴着较宽一侧的工作区边缘放，尽量不让侧边栏盖住头部右端的关闭键。存过的位置不能用时沿用存过的大小；没存过时沿用旧版只存的大小 `chat_size`，否则为 640 × 720。卡片被最小化（头部的最小化键，或 Win+D）后再打开时，先还原再显示，回到原处；最小化时被收起的也一样。

```json
{
  "args": [],
  "result": {
    "ok": true,
    "chat_open": false
  }
}
```

### `toggle_drawer(force=null)`

不占用写锁。省略或 null 切换，true 显示，false 完全隐藏原生抽屉（关进托盘）。贴边并缩在屏幕边上的侧边栏（见 `client_window_drag`）仍算开着：true 和省略都让它滑回来，false 关进托盘并撤掉边上的细条；贴边且在屏上时，省略或 null 让它缩到边上（钉住时同浮动，关进托盘），同托盘左键和全局快捷键（页面里的快捷键这样调用）。收起后屏幕边缘可正常点击其他应用。托盘、Dot Bridge 入口和已注册的全局快捷键可再次呼出同一抽屉，群聊卡片保留原有状态。

```json
{
  "args": [
    null
  ],
  "result": {
    "ok": true,
    "drawer_open": false
  }
}
```

### `star_topic(group, filename, on)`

写锁。`on` 是布尔值。在本机 `settings.json` 的 `starred` 中按群存储文件名数组，重复设置同一值可安全重试。

```json
{
  "args": [
    "example-org/team-chat",
    "YYYYMMDD-0900-接口.md",
    true
  ],
  "result": {
    "ok": true,
    "starred": true
  }
}
```

### `client_window_drag(name)`

不占用 UI 写锁。`name` 取 `"drawer"`（侧边栏）或 `"chat"`（群聊卡片）。Windows 页面在拖动区按下左键时调用：窗口可见且不在开合动效中时，交给系统的移动循环，窗口随指针移动，松手时保存。其他平台或动效进行中返回 `moving: false`，窗口不动。侧边栏的拖动区是顶栏空白处，群聊卡片的是头部空白处，按钮不触发拖动。

群聊卡片松手（或从边缘调整大小）后，位置和大小有变化就存进 `chat_bounds`（逻辑像素 `[x, y, 宽, 高]`），不吸附。侧边栏松手时，左边缘离所在显示器工作区的左边不到 8 逻辑像素（再往左也算），或右边缘离工作区的右边不到 8 逻辑像素（再往右也算），就贴到那一边（两边都这么近时取近的那边）：宽 320，上下贴满工作区，不留缝。只贴外侧边：那一边紧挨着另一块显示器（与工作区上下有重叠）就不贴，留在松手处。所以贴边的侧边栏放回原处或只是上下拖动后仍贴边；否则留在松手处，高于工作区时截到工作区高度，顶栏移出工作区时挪回到能抓住的地方。位置和贴边的显示器存本机 `settings.json` 的 `drawer_bounds`（逻辑像素 `[x, y, 宽, 高]`）和 `drawer_docked`（`{"monitor": [左, 上, 右, 下], "side": "left" 或 "right"}`，浮动时为 false；旧版存的没有 `side`，按右边算），另存 `drawer_side`（最近贴过的一边，浮动时也留着；旧版没存，按右边算）。下次启动沿用：贴边的回到那块显示器的那一边，那块显示器不在时贴主屏的同一边；那一边已不是外侧边时（旁边接了显示器，或主屏那一边挨着别的显示器）就浮在原来贴边的位置；浮动的顶栏不在任何工作区里时贴主屏的 `drawer_side` 那一边；那一边在主屏上挨着别的显示器时照旧贴主屏右边（右边也挨着就浮在那里）。贴边时工作区变化（任务栏、程序坞、分辨率、缩放、显示器拔插）会重新贴边：Windows 和 macOS 开着时都每 2 秒查一次。那一边因为旁边接了显示器成了内侧边时，侧边栏改为浮在原处；那块显示器拔掉、那一边又是外侧边时贴回去。`drawer_docked` 不因此改动，重启后也一样；用户这期间把它拖到别处，就照拖放的规则。

松手只决定贴在哪一边或浮动，贴边以后收不收由顶栏的图钉定（`set_drawer_pinned`，左右两边都一样，默认没钉住），拖动、上下挪都不改它。钉住时，贴边的侧边栏一直显示，托盘左键和快捷键同浮动时一样把它关进托盘，群聊卡片一起收回；开合动效仍从贴着的那一边滑出、滑入。以下是没钉住时：

贴边的侧边栏在鼠标进过它、又离开它（和群聊卡片）满 0.5 秒后（只算看得见的部分：被别的程序的窗口盖住的地方不算在里面；最小化、在别的桌面空间里时不算离开，再回到屏上后要鼠标再进过它才会缩），向那一边滑出屏幕（同收起的动效），只在工作区边上留一条 4 逻辑像素宽、强调色的细条；鼠标在细条上停满 0.15 秒就滑回来，不抢键盘焦点，点它才激活。这是开着的第三种状态：页面照常收到 refresh，群聊卡片不动，托盘图标也照常。以下情况不滑出：鼠标键按着（拖动、选字）；页面报告有输入框在打字、输入法在组字、下拉列表、菜单、对话框或卡片、提示条开着（`client_drawer_hold`）；选文件夹对话框开着。托盘左键、全局快捷键、点通知、扫描弹出群聊卡片都让缩着的侧边栏滑回来，被挡住或最小化的提到前面，并且鼠标进过它之前不再滑出；托盘左键（及托盘菜单「展开或收起侧边栏」）和全局快捷键这样把它拉出来，同打开一样立即扫一轮，鼠标停在细条上滑回来的不扫；贴边且在屏上时，托盘左键和全局快捷键改为让它缩到边上（不关进托盘，群聊卡片不动），浮动时照旧关进托盘。顶栏的关闭键照旧关进托盘或退出。Windows 上那块显示器前台是别的程序的全屏窗口时，细条隐藏，鼠标碰边也不滑回；macOS 的细条不进全屏程序的空间。macOS 没有全局快捷键；侧边栏有焦点时，页面里的快捷键对贴边的侧边栏同样是缩到边上。缩着的状态不保存，下次打开都是在屏上。

```json
{
  "args": [
    "drawer"
  ],
  "result": {
    "ok": true,
    "moving": true
  }
}
```

### `client_window_moved(name)`

不占用 UI 写锁。`name` 同上。macOS 页面用 pywebview 的拖动区移动窗口、松开左键后调用一次：窗口不在开合动效中时读取它的位置，按 `client_window_drag` 的规则吸附并保存。pywebview 的拖动区不看开合动效：动效进行中按下也会跟手移动，但在动效结束前松手的位置不保存，窗口回到动效的终点。群聊卡片从系统窗口边缘调整大小时，后端在调整停下约 0.5 秒后用同样的方式保存。其他平台不做事。

```json
{
  "args": [
    "drawer"
  ],
  "result": {
    "ok": true
  }
}
```

### `client_drawer_pinned()`

不占用 UI 写锁。侧边栏是否钉住，即顶栏图钉的状态。钉住：一直显示，总在其他窗口上面。没钉住：贴边时鼠标离开就收起（见 `client_window_drag`），浮动时是普通窗口，会被别的窗口盖住。贴边的不论钉没钉住都在其他窗口上面：从边上的细条滑出来时要看得见。存在本机 `settings.json` 的 `drawer_pinned`，默认没钉住；窗口启动时读一次，之后只由 `set_drawer_pinned` 改。没存过时按旧版的 `drawer_on_top`（置顶，默认开）定一次并存下：浮动又置顶的算钉住，其余算没钉住。

```json
{
  "args": [],
  "result": {
    "ok": true,
    "pinned": false
  }
}
```

### `set_drawer_pinned(pinned)`

不占用 UI 写锁。`pinned` 是布尔值，存入 `drawer_pinned` 并立即作用于开着的侧边栏，不重建窗口，左右两边都一样。钉住时，正缩在边上的滑出来留着，不抢键盘焦点；松开后，贴边的在鼠标进过它、又离开后照常收。层级随之变：Windows 在窗口线程设置 TopMost，macOS 改窗口层级（打开动效进行中时由动效结束后换上新层级）；没钉住的侧边栏贴上或拖离屏幕边时也这样换。拖动不改这个值，图钉也不锁位置。

```json
{
  "args": [
    true
  ],
  "result": {
    "ok": true,
    "pinned": true
  }
}
```

### `client_drawer_minimize()`

不占用 UI 写锁。侧边栏顶栏的最小化键：只把侧边栏窗口最小化，群聊卡片不动。Windows 在窗口线程把 WindowState 设为最小化，任务栏按钮保留；macOS 在主线程把窗口收进程序坞。请求排进侧边栏的动效队列，在已排的显示或收起之后执行。侧边栏不可见、正在开合时不做事，返回 `minimizing: false`；排队期间开始开合的同样不做事。其他平台返回 `minimizing: false`。最小化的侧边栏从任务栏或程序坞点回来即可；托盘左键、全局快捷键和 Dot Bridge 入口也会先还原并提到最前，不会把它收起；刚被它们提到最前、随即最小化的也是这样。

```json
{
  "args": [],
  "result": {
    "ok": true,
    "minimizing": true
  }
}
```

### `client_drawer_close(action=null)`

不占用写锁。侧边栏顶栏的关闭键，效果与关闭侧边栏窗口相同（例如 Alt+F4）。省略 `action` 时照存过的选择做；还没选过时什么都不关，返回 `action: "ask"`，页面出卡片来问。`action` 是卡片上的回答，`"tray"` 或 `"quit"`，存进设置并照做；存不进时这次照做，下次再问。返回的 `action` 是做了什么。`"tray"` 收起侧边栏，群聊卡片一起收回，与托盘左键收起相同。`"quit"` 退出程序：两个窗口和托盘图标都消失，到下次打开之前不再检查新信。有写操作进行中时窗口同样马上消失，进程做完后才结束，见[关闭窗口](#关闭窗口)；已在结束时再点返回 `"quit"`。

```json
{
  "args": ["tray"],
  "result": {
    "ok": true,
    "action": "tray"
  }
}
```

### `client_chat_minimize()`

不占用 UI 写锁。群聊卡片头部的最小化键（在关闭键左边，样式同侧边栏顶栏的这两个键）：只把群聊卡片窗口最小化，侧边栏不动，卡片仍算开着（`chat_open` 不变），但[新信自动弹出](#client_set_auto_popupgroup-on)按不可见处理。Windows 在窗口线程把 WindowState 设为最小化，任务栏按钮保留；macOS 在主线程把窗口收进程序坞。请求排进卡片的动效队列，在已排的显示或收起之后执行。卡片不可见、正在开合时不做事，返回 `minimizing: false`；排队期间开始开合的同样不做事。其他平台返回 `minimizing: false`。最小化的卡片从任务栏或程序坞点回来；在侧边栏点群组、待审项或「远程会话」里的设备、点击新信气泡这些手动打开卡片的操作也会把它还原到原处并显示。托盘左键或全局快捷键收起侧边栏时，最小化的卡片同样收回；托盘再打开时卡片照常显示在原处，全局快捷键只打开侧边栏。最小化期间不记录卡片的位置。

```json
{
  "args": [],
  "result": {
    "ok": true,
    "minimizing": true
  }
}
```

### `client_drawer_hold(reasons, generation, sequence)`

不占用 UI 写锁。侧边栏的页面报告此刻有哪些东西开着，开着时贴边的侧边栏在鼠标离开后也不滑出（没钉住时，见 `client_window_drag`）。`reasons` 是全部原因的数组，每次报全：`"input"` 输入框在打字（焦点在输入框、多行文本或可编辑区，且窗口有焦点）、`"ime"` 输入法在组字、`"select"` 下拉列表打开、`"menu"` 菜单开着、`"dialog"` 卡片、面板或对话框开着（也包括页面自己弹的确认框，在它弹出之前报）、`"toast"` 提示条在显示；空数组表示都没有。下拉列表在页面又看到指针移动（列表开着时指针归它）、选定、Enter、Esc、Tab、别处按下、失焦或开了 15 秒后算关上。`generation` 是页面载入的时刻（毫秒整数），`sequence` 是这个页面的第几份报告（从 1 起，每份加一）：每次调用在各自的线程里执行，先发的可能后到，所以只采用 `[generation, sequence]` 比后端已采用的大的那份。比它小的来自已被替换的页面或晚到，不采用，返回 `current: false`；页面每次载入都先报一次，上一个页面留下的原因随之清掉。结果里的 `generation`、`sequence` 是后端现在认的那份；页面的报告没被采用，而后端认的 `generation` 比自己的大、或相同但 `sequence` 比自己发过的大时（时钟往回拨过），页面改用那个 `generation` 加一、`sequence` 从 1 起再报。原因不认识或参数类型不对时返回 `ok: false`。

```json
{
  "args": [
    ["input"],
    1765000000000,
    3
  ],
  "result": {
    "ok": true,
    "current": true,
    "generation": 1765000000000,
    "sequence": 3
  }
}
```

## 已扫描的历史、审核及告警

### `client_groups()`

每群 unread、new 和 pending 计数反映本地已接受的已读操作，投递被拒绝后恢复为已检查版本的计数。

包含 `awaiting_write` 和 `auto_handoff`，语义同 `drawer_data()`。

每个群的字段及排序与 `drawer_data().groups` 相同，包括最近信件时间、扫描范围、生效提醒模式、是否跟随全局和只读原因。

不占用 UI 写锁。`unread`、`new` 与 `drawer_data().groups` 中的计数含义相同。`scanned_at` 是扫描记录的 Unix 时间秒，未记录为 null。

```json
{
  "args": [],
  "result": [
    {
      "group": "example-org/team-chat",
      "label": "讨论组",
      "group_name": "讨论组",
      "shown_name": "讨论组",
      "info": {"name": "讨论组", "purpose": "开发", "project": ""},
      "last_activity": "YYYY-MM-DDT09:00:00",
      "activity": 1767225600,
      "alarm": false,
      "band": "active",
      "scope": "bridge",
      "reminder_mode": "normal",
      "reminder_follow": true,
      "auto_popup": false,
      "exposure": "private",
      "muted": false,
      "can_mute": false,
      "mute_reason": "readonly",
      "awaiting_write": false,
      "auto_handoff": false,
      "readonly": true,
      "readonly_reason": "没有推送权限",
      "me": "Me",
      "unread": 1,
      "new": 1,
      "pending": 1,
      "scanned_at": 1800,
      "not_scanned": false
    }
  ]
}
```

### `client_letters(group)`

列表使用与聊天相同的投递状态字段，包含同步中回执、待发草稿、失败任务和扫描追上前的已发布补充项。

`members` 只含在群成员（含已静音的）。`member_info` 给出完整名单的 `{id, departed, state}`。有效信件的 `departed` 表示发信人已退出，`to` 保留历史收件人；`readers` 和 `read_by` 只算在群收件人，`readers_total` 不算其中已静音的，`unread` 只看本人那一格回执；`reply_default`、`reply_all_default`、`archives`、`local_unread` 同 `chat_data`。

不占用 UI 写锁。最多返回最近 2000 条，`truncated` 是省略的数量。`read_by_me` 为 null 时本机未列为收件人。`members` 是当前群的活跃用户名。

```json
{
  "args": [
    "example-org/team-chat"
  ],
  "result": {
    "group": "example-org/team-chat",
    "label": "讨论组",
    "sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    "letters": [
      {
        "key": "example-org/team-chat/inbox/YYYYMMDD-0900-接口.md",
        "group": "example-org/team-chat",
        "label": "讨论组",
        "filename": "YYYYMMDD-0900-接口.md",
        "folder": "inbox",
        "time": "YYYY-MM-DDT09:00:00",
        "from": "Pal",
        "to": [
          "Me"
        ],
        "type": "提问",
        "mention": false,
        "reply_to": "",
        "title": "接口",
        "summary": "",
        "read_by_me": false,
        "read_by": [],
        "readers": ["Me"],
        "readers_total": 1,
        "reply_default": ["Pal"],
        "reply_all_default": ["Pal"],
        "departed": false,
        "archives": true,
        "blob": "dddddddddddddddddddddddddddddddddddddddd",
        "unread": true,
        "queue_key": "[\"example-org/team-chat\",\"YYYYMMDD-0900-接口.md\",\"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\"]",
        "pending": true,
        "risk_level": "low"
      }
    ],
    "members": [
      "Me",
      "Pal"
    ],
    "member_info": [
      {"id": "Me", "departed": false, "state": "active"},
      {"id": "Pal", "departed": false, "state": "active"}
    ],
    "truncated": 0
  }
}
```

### `client_search_messages(group, commit, query, filters=null, all_groups=false)`

Ctrl+F 搜索本机已检查的消息正文，不拉取远端、不读本地待发内容、不改变审核状态。传当前群的 `chat_data.sha`。查询词非空，最多 120 字符，执行 NFKC 规范化和大小写折叠。可选筛选字段为 `sender`（完整成员 ID）、`letter_type`（信件类型协议值）、`date_from` 和 `date_to`（YYYY-MM-DD，含首尾）。跨群搜索跳过未检查的群。结果按时间倒序，每项包含 group、label、commit、folder、filename、sender、time、type、title、summary。

成功代码为 `ok`。参数非法、群不存在、版本变化和其他失败分别返回 `bad_args`、`missing_repo`、`stale` 和 `search_failed`。Ctrl+K 使用 `client_groups` 和 `client_chat_focus(group, null)` 切群。启动时可恢复上次群组，不恢复审阅焦点。群聊默认闲聊、关闭 @，Ctrl+Enter 仅打开预览。

```json
{"args":["example-org/team-chat","aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","meeting",{"sender":"alice"},true],"result":{"ok":true,"code":"ok","commit":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","matches":[]}}
```

### `client_body(group, folder, filename)`

若扫描尚未收录刚确认的信，收件箱正文从本地投递记录读取，commit 在发布前为 null，成功后为候选提交。

不占用 UI 写锁。`folder` 取 inbox 或 archive。返回原文的安全块（paragraph、heading、list、quote、code、rule）。超过 200 KiB 时返回 `truncated: true`。

```json
{
  "args": [
    "example-org/team-chat",
    "inbox",
    "YYYYMMDD-0900-接口.md"
  ],
  "result": {
    "ok": true,
    "commit": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    "path": ".bridge/inbox/YYYYMMDD-0900-接口.md",
    "body": [
      {
        "type": "paragraph",
        "inlines": [
          {
            "text": "请确认字段。",
            "bold": false,
            "code": false
          }
        ]
      }
    ]
  }
}
```

### `client_open_group(group, target_filename=null)`

不占用写锁。旧名称，`target_filename` 等同 `open_chat` 的 focus。

```json
{
  "args": [
    "example-org/team-chat",
    "YYYYMMDD-0900-接口.md"
  ],
  "result": {
    "ok": true,
    "group": "example-org/team-chat",
    "label": "讨论组",
    "filename": "YYYYMMDD-0900-接口.md"
  }
}
```

### `client_chat_focus(group, focus=null)`

不占用写锁：正在转交、发信时点开另一封，也照样记下。群组、文件名和 `warning:<完整 SHA>` 的校验与 `open_chat` 相同。传 null 清除群内定位。待审信件成为当前审核项。成功时仅刷新一次可见侧边栏，窗口保持原有位置和开关状态。参数错误时保留原目标。

```json
{
  "args": ["example-org/team-chat", "YYYYMMDD-0900-接口.md"],
  "result": {"ok": true, "group": "example-org/team-chat", "label": "讨论组", "filename": "YYYYMMDD-0900-接口.md"}
}
```

#### `client_chat_target(with_version=false)`

传入 `true` 时额外返回当前刷新 `version`。首次加载也可用它让 `drawer_data`、`chat_data` 与 `get_state` 共用同一份快照。

`chat_open` 为布尔值，表示聊天卡片的开关状态。关闭后仍保留最近目标，侧边栏在 `chat_open` 为 false 时清除高亮。

设备会话返回 `device`（对端 ID）和 `label`（设备名），省略 `group`、`filename` 和 `warning`。

```json
{"args":[true],"result":{"device":"<对端 ID>","label":"Notebook","chat_open":true,"version":7}}
```

不占用 UI 写锁。信件目标返回群和文件名，告警目标返回群、`filename: null` 及 `warning` 完整提交号。首次访问时返回第一个配置群及 null 文件名，没有配置群时两项均为 null。渲染定位以当前 `chat_data(group).focus` 为准。

```json
{
  "args": [],
  "result": {
    "group": "example-org/team-chat",
    "label": "讨论组",
    "chat_open": true,
    "filename": "YYYYMMDD-0900-接口.md"
  }
}
```

### `get_state(version=null)`

刷新事件含 groups、kinds 和递增的 version。范围为 null 时全量刷新，版本跳跃也按全量处理。同一轮把 version 传给 drawer_data、chat_data 和 get_state，共用队列、设置和健康数据快照。

`letters[].departed` 与详情中的 `letter.departed` 表示发件人已退出，`can_reply_all` 只考虑其他在群、没静音的收件人。

不占用 UI 写锁。当前审核详情。没有选中信件时 `letter` / `current` 为 null。`handoff_targets` 是转交去处（TargetView，60 秒内的检测结果）。首次扫描告警只列因名字而告警的路径。不同语言或失效分析不会显示风险结论。

```json
{
  "args": [],
  "result": {
    "mode": "drawer",
    "language": "zh",
    "backend": {
      "id": "claude",
      "label": "Claude"
    },
    "handoff_targets": {
      "options": [
        {"id": "codex-cli", "label": "Codex CLI", "kind": "cli", "folder": "yes", "modes": ["new"], "logged_in": null},
        {"id": "file", "label": "只打开交接单所在文件夹", "kind": "file", "folder": "no", "modes": ["folder"], "logged_in": null},
        {"id": "clipboard", "label": "复制交接提示，自己粘贴到正在用的会话", "kind": "clipboard", "folder": "no", "modes": ["clipboard"], "logged_in": null}
      ],
      "default": null, "default_missing": null, "default_missing_label": null, "suggested": "codex-cli"
    },
    "me": "Me",
    "letters": [
      {
        "key": "[\"example-org/team-chat\",\"YYYYMMDD-0900-接口.md\",\"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\"]",
        "group": "example-org/team-chat",
        "label": "讨论组",
        "sender": "Pal",
        "title": "接口",
        "type": "提问",
        "time": "09:00",
        "departed": false,
        "format_error": null,
        "translated_title": null
      }
    ],
    "current": "[\"example-org/team-chat\",\"YYYYMMDD-0900-接口.md\",\"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\"]",
    "letter": {
      "key": "[\"example-org/team-chat\",\"YYYYMMDD-0900-接口.md\",\"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\"]",
      "group": "example-org/team-chat",
      "label": "讨论组",
      "sender": "Pal",
      "title": "接口",
      "type": "提问",
      "departed": false,
      "format_error": null,
      "translated_title": null,
      "repo": "example-org/team-chat",
      "filename": "YYYYMMDD-0900-接口.md",
      "commit": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
      "can_reply_all": false,
      "body": [
        {
          "type": "paragraph",
          "inlines": [
            {
              "text": "请确认字段。",
              "bold": false,
              "code": false
            }
          ]
        }
      ],
      "translation_status": "same",
      "translation_error": null,
      "translated_body": null,
      "analysis": {
        "situation": "请我们核对字段。",
        "differs": "",
        "said": "字段名周五定稿。",
        "did": "完成草稿。",
        "risk_level": "low",
        "suspicious_instructions": []
      },
      "analysis_backend_label": "Claude",
      "analysis_error": null
    },
    "warnings": [
      {
        "group": "example-org/team-chat",
        "label": "讨论组",
        "sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        "base": "cccccccccccccccccccccccccccccccccccccccc",
        "title": "仓库改动：1 个文件",
        "first_run": false,
        "files": [
          {
            "path": ".bridge/notes.txt",
            "authors": [
              "Pal"
            ],
            "commits": [
              {
                "sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                "author": "Pal"
              }
            ],
            "summary": "",
            "explain_status": "pending"
          }
        ]
      }
    ],
    "busy": false
  }
}
```

### `select(key)`

写锁。选择仍待审的队列项，随后读取 `get_state().letter`。

```json
{
  "args": [
    "[\"example-org/team-chat\",\"YYYYMMDD-0900-接口.md\",\"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\"]"
  ],
  "result": {
    "ok": true
  }
}
```

### `client_open_review(queue_key)`

写锁。选择仍待审的队列项，随后读取 `get_state().letter`。

```json
{
  "args": [
    "[\"example-org/team-chat\",\"YYYYMMDD-0900-接口.md\",\"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\"]"
  ],
  "result": {
    "ok": true
  }
}
```

### `send(key, body, reply_all, mention)`

写锁。从该封信的审核视图发回复。收件人和 @ 仅限在群成员。`body` 为非空正文，最多 20000 字符。`reply_all`、`mention` 均为布尔值。恢复以前的提交时会额外返回 `restored`，见下方错误示例。

```json
{
  "args": [
    "[\"example-org/team-chat\",\"YYYYMMDD-0900-接口.md\",\"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\"]",
    "字段已确认。",
    false,
    true
  ],
  "result": {
    "ok": true,
    "message": "已发送给 Pal"
  }
}
```

### `mark_read(key)`

校验待审项、群写权限和已检查版本的原信 blob 后持久入队。成功时待审列表移除此项，回执马上推送，推完之前标题行显示“已读 · 同步中”；信打开着时“标为已读”在原处变灰。试过还没推出去的、推送失败的，可以用 `client_cancel_outbox` 撤回。后台推送成功后才写入 handled 并记审计。本机标为未读的信（`local_unread`）再标已读只改本机：远端早已勾上，不排任务，返回 `local: true`。

```json
{"args":["队列键"],"result":{"ok":true,"queued":true,"groups":["example-org/team-chat"],"tasks":[{"id":"回执任务编号","group":"example-org/team-chat","filename":"YYYYMMDD-0900-接口.md","kind":"read"}]}}
```

### `mark_read_many(keys)`

接受 1–50 个互异的非空队列键。按输入顺序返回本地校验失败明细，通过的条目在同一事务入队。至少一封入队时返回 `queued: true` 和各自的 `tasks`（同 `mark_read`），`done` 是本地接受数。全部失败时返回 `ok: false` 和 `error`。后台逐封核对，每个群用一个候选提交和一次正常推送。侧边栏批量标已读前确认一次，写明封数和其中哪些会移入 archive/（待审行的 `archives`）；单封不确认。

```json
{"args":[["队列键","过期键"]],"result":{"ok":true,"queued":true,"groups":["example-org/team-chat"],"done":1,"failed":[{"key":"过期键","error":"此信已移出队列或内容已更新"}],"message":"已标记 1 封为已读，1 封失败。"}}
```

### `client_mark_seen(group, filename, blob=null)`

展开时传入列表里的群、文件名和 blob 即可记录本机已看。独立 state 事务核对版本，可与投递并发。版本不匹配返回 `{"ok":false,"stale":true}`，其他错误带 `error`。旧客户端省略 blob 时使用已检查版本。失败后恢复 New 并允许再次点击。

```json
{"args":["example-org/team-chat","YYYYMMDD-0900-接口.md","aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"],"result":{"ok":true}}
```

### `client_mark_unseen(group, filename, blob)`

写锁。`client_mark_seen` 的反操作：删掉这一版的本机已看记录，New 重新出现。

```json
{"args":["example-org/team-chat","YYYYMMDD-0900-接口.md","aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"],"result":{"ok":true,"groups":["example-org/team-chat"]}}
```

### `client_mark_shown(group, filename, commit)`

待审信的原文每次展开（点“查看原文”，或没有帮读要点、打开信时就展开）都重新调用 `client_body`。画出完整正文后，传回这次返回的 `commit` 和原群键、文件名。只打开卡片而原文收着、从缓存重绘、正文被截断或返回时已切群、已收起，都不记。`client_mark_seen` 只影响本机已看提示。

后端核对本群最近已检查的提交、收件箱 blob 和待审项。信件须格式正确，并已有当前用户、当前语言、当前版本的成功分析。分析未完成或失败时，须等分析成功后重新展开原文。校验失败返回 `{"ok": false, "error": "..."}`，前端不提示。

首次通过时按（群键、文件名、指纹）写入本机 `shown`，只用状态文件锁，不占 UI 写锁，也不刷新窗口。此记录和同一版本的已回复、已标已读或已转到记录共同决定能否作分析背景，详见[分析与交接](../SPEC.md#4-分析与交接)。

```json
{
  "args": ["example-org/team-chat", "YYYYMMDD-0900-接口.md", "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"],
  "result": {"ok": true}
}
```

### `client_mark_read(group, filename, blob=null)`

将已检查收件箱中本人的未勾选回执入队。传入列表中的 blob 时，同时核对点击版本。匹配待审项时保留其队列键，已忽略或未入审核队列的信也可使用。旧版本留下的失败回执不拦着，由新回执换掉（`receipt_replaceable`）。回执马上推送（同 `mark_read`），`archives` 为 true 表示这一推会把信移入 archive/。网络故障保留同步中状态，拒绝时恢复原显示并产生通知。连续 6 次没推出去（重试间隔已到 30 分钟）时加一条通知，任务照旧等网络恢复后自动推送。本机标为未读的信再标已读只改本机，返回 `local: true`。

```json
{"args":["example-org/team-chat","YYYYMMDD-0900-接口.md"],"result":{"ok":true,"queued":true,"groups":["example-org/team-chat"],"archives":false,"tasks":[{"id":"回执任务编号","group":"example-org/team-chat","filename":"YYYYMMDD-0900-接口.md","kind":"read"}]}}
```

### `client_mark_unread(group, filename)`

写锁。本机标为未读：只用于远端已经勾上的信（本机推过回执，或在别处读过）。远端不改（撤勾是协议变更，本版不做）：信从已审副本重建队列项（在 inbox 或已移入 archive/ 的都行），在本机回到待审，信件行带 `local_unread`，完整扫描也不会收掉。它算在待审数里，但不触发托盘闪烁、扫描时的自动弹出和 Windows 上扫描后的新信通知（这是用户自己标的）。再点“标为已读”只清掉本机记录，不推送。这时忽略它、再取消忽略，仍是本机未读；发信人改了信（新版本、我的回执又是未勾），下一次扫描后新版本照常待审，标已读照常推送。回执还没推出去时返回 `code: "queued"`（请等同步完成），已忽略的返回 `code: "ignored"`（请取消忽略），本来就未读的返回 `code: "not_read"`。

```json
{"args":["example-org/team-chat","YYYYMMDD-0900-接口.md"],"result":{"ok":true,"groups":["example-org/team-chat"],"key":"[\"example-org/team-chat\",\"YYYYMMDD-0900-接口.md\",\"bbbb…\"]"}}
```

### 转交去处（TargetView）

`get_settings`、`client_preferences`、`get_state`、`handoff_preview`、`set_handoff_default` 和设备转交预览都用同一个结构 `handoff_targets`（预览里叫 `targets`），由 `swall/handoff.py` 的 `targets()` 一处给出：

- `options` 先列本机检测到的 AI（桌面应用按 URL 协议登记，CLI 按能否找到可执行文件），再固定列出 `file`（只打开交接单所在文件夹，那是 Dot Bridge 自己的文件夹）和 `clipboard`（复制交接提示，由用户粘贴到正在用的会话）。`kind` 为 `app`、`cli`、`file`、`clipboard`。`folder` 说明这个去处会不会切到工作目录：`yes`、`no`（Antigravity 桌面版的链接没有文件夹参数，所以不要工作目录，没有关联也能转）、`unverified`（Claude 桌面版的 `folder` 参数没有公开文档）。config.json 设了 `antigravity_project` 时，Antigravity 桌面版那一项另有 `project`（群信会在这个项目里打开，对话框照写；设备消息不用它，它的预览里没有）。`modes` 本版只有 `new`、`folder`、`clipboard`。`logged_in` 本版为 null（未检测）。只有设备交接卡片的对话框（`client_device_card_continue_options`）另把已配置的 API 列在最后：`kind` 为 `api`、`modes` 为 `advice`、`host` 是交接单会发去的主机；它只请 API 给建议，不检出、不打开，永远不是 `default` 或 `suggested`。
- `default` 是保存的默认去处，本机还有时才给。有它时，一封群信或一条设备消息的转交按钮写明去处，点一下就直接转过去（`handoff_preview` 后马上 `handoff_confirm`，设备消息同理），不弹对话框；为 null 时每次弹对话框（界面写“每次询问”）。
- 有 `default` 也照样弹对话框、预选它、确认一次的：按钮写的去处在这期间换了、它要工作目录而群没关联（`workspace_state` 不是 `linked`）、信在 `blocked` 里、一次转几封信、直接转没成功（对话框一打开就写明原因）、用户点了“这次选别的去处…”（这时信转过就预选上次的去处）。设备交接卡片的“接着做…”总是弹对话框。
- `default_missing` 是保存了、本机却已经没有的那个，`default_missing_label` 是它的名字；这时不会换成别的去处，对话框不预选并说明。
- `suggested`（按分析后端推荐）只用来在没有保存去处时预选对话框里的一项，不会不问就转过去。
- 保存只经 `set_handoff_default`。旧版存成 null 的“未设置”在迁移时删掉这个键。

### `handoff_preview(refs)`

不占用 UI 写锁，不写文件。单封、批量（侧边栏右键）共用。`refs` 为 1 至 50 个 `{group, filename, blob}`，`blob` 可为 null；同一封信不能出现两次。

- 待审信照旧要求格式、分析结果（`none` 模式除外）和 Git 指纹有效，只读群和未完成首次审核的群在没有分析时不能转。点击时看到的版本（`blob`）与待审项不同时拒绝。
- 已经不在待审里的信（标为已读、旧版转交时自动标了已读、忽略）只要有转交记录就能再转：交接单还在时直接用它（`source: "note"`），不在了就从已审副本（inbox 或 archive，当前已核对的提交）按记录里的指纹重建（`source: "rebuild"`），重建的交接单开头写明“上次的安全墙分析已不在本机，原文没有重新分析”。本机标为未读、又已归档的信还在待审，也这样再转。从没转过的、或者另有一版正在等待核对的，列进 `blocked`。
- `groups` 给出每个群 AI 会在哪里打开：`workspace` 是关联的工作目录（旧的整仓群是它自己的克隆），`workspace_state` 为 `linked`、`missing`（没关联）或 `invalid`（关联的文件夹找不到或不能用）。工作区永远不在 Dot Bridge 的数据目录里，也不在安装目录里，除非在它的 `work` 文件夹下（关联工作目录时收的正是这些）。`reviewed_copy` 是本群克隆里的群文件夹，即交接单引用的已审副本；用户自己的克隆从不检出，交接单改为给出 `git show` 命令。
- `groups[].running_hooks` 表示那个工作目录里有本安装领取交接单的钩子（UserPromptSubmit 的 handoff-inbox），连同会话报告钩子（带进交接单的五条只跟提醒一起写，启动时也只在报告还在的文件夹里按现在的路径和 shell 重写；没勾过“带进交接单”、这一条或会话报告被手动删掉、后面接了自己的命令、设置文件读不懂时为 false），正在运行的会话只有这时才领得到交接单；对话框在选“交给正在运行的会话”而它没开时给“在这个文件夹的会话里带进交接单”的勾（`client_link_workdir(group, folder, true, null, true)`；勾掉时传 `false`，信件提醒原来没开的连同提醒一起关：`client_link_workdir(group, folder, true, false, false)`）。`groups[].session_hooks` 是那里信件提醒的勾，同工作目录卡片（`client_workdir_candidates`）：已关联时是那个文件夹现在有没有会话报告钩子，没关联时是关联时会不会写；对话框在关联文件夹时以它为勾的初始值。
- `groups[].legacy_hooks` 为 true 时，`workspace` 是早期整仓群自己的克隆，不是关联的文件夹：上面的勾要在 `client_link_workdir` 里多传 `legacy_hooks=true`，只改那个克隆里的钩子。
- `sessions` 列出各群工作目录里还开着的 Claude Code 会话（桌面版、编辑器、终端里开的都一样；`claude -p` 和 Agent SDK 起的没有人看，不登记也不领取；SessionStart 钩子登记，SessionEnd 注销，用户每次发话更新 `last_active`，被叫醒的那一轮和压缩会话都不算；7 天没有发话、又没查到进程还在的删掉；查实进程已经不在的、那个进程后来换到了别的会话的（一个 Claude Code 进程同时只跑一个会话，`/clear`、`/resume` 换走的那个有时来不及注销）都不列），默认的在前，其余最近活动的在前：`id` 是会话的键（会话 ID 的摘要，ID 本身只留在本机的 `data/sessions/`），`short` 是 ID 的前 8 位，`started_at`、`source`（`startup`、`resume`、`clear`、`compact`、`fork`，或在钩子打开前就开着的会话为 null）、`title`（会话自定的标题或 null）、`group`、`tool`（`claude-code`）、`folder`。`open` 为 true 是查实进程还在，为 null 是查不了（没有登记进程号）。`can_wake`：交给它时能不能当场叫醒它（它打开时那个文件夹已经有 handoff-wake 钩子），不能的要等用户在里面发下一句话。`default`：用户不选时交给它，一个群最多一个，只在 `open` 为 true 的里面挑：先能叫醒的，再最近发过话的。`groups[].running_hooks` 为 false 的群照样列出会话（对话框里勾上就能用），但 `can_wake`、`default` 都是 false：钩子关着叫不醒，省略 `mode` 的确认也会新开。不绑进 `token`。
- `clipboard` 是去处选 `clipboard` 时一次复制的内容，按仓库分：每项 `{repo, groups}` 是一个仓库（`owner/name`）和其中这次要转的群的键，默认群与同一仓库的其他群在一项里。多于一项时每项各复制一次（见 `handoff_confirm` 的 `repo`），对话框给每个仓库一个“复制”按钮：不同仓库的群成员不同，它们的信不放进同一个会话。
- `token` 绑定这次的信件版本、来源、工作区和去处列表，交给 `handoff_confirm`。

```json
{
  "args": [[{"group": "example-org/team-chat", "filename": "YYYYMMDD-0900-接口.md", "blob": null}]],
  "result": {
    "ok": true, "token": "0123456789abcdef0123456789abcdef",
    "letters": [{"group": "example-org/team-chat", "filename": "YYYYMMDD-0900-接口.md", "source": "pending", "title": "接口"}],
    "groups": [{"group": "example-org/team-chat", "label": "讨论组", "workspace": "/work/team-chat",
                "workspace_state": "linked", "reviewed_copy": "/opt/dot-bridge/data/groups/0a1b/repo/.bridge",
                "running_hooks": true, "session_hooks": true, "legacy_hooks": false}],
    "targets": {
        "options": [
          {"id": "codex-cli", "label": "Codex CLI", "kind": "cli", "folder": "yes", "modes": ["new"], "logged_in": null},
          {"id": "file", "label": "只打开交接单所在文件夹", "kind": "file", "folder": "no", "modes": ["folder"], "logged_in": null},
          {"id": "clipboard", "label": "复制交接提示，自己粘贴到正在用的会话", "kind": "clipboard", "folder": "no", "modes": ["clipboard"], "logged_in": null}
        ],
        "default": null, "default_missing": null, "default_missing_label": null, "suggested": "codex-cli"
      },
    "sessions": [{"id": "0123456789abcdef01234567", "short": "1a2b3c4d", "started_at": 1767312000.0, "source": "startup",
                  "title": null, "last_active": 1767315300.0, "group": "example-org/team-chat", "tool": "claude-code",
                  "folder": "/work/team-chat", "can_wake": true, "open": true, "default": true}],
    "clipboard": [{"repo": "example-org/team-chat", "groups": ["example-org/team-chat"]}],
    "blocked": []
  }
}
```

### `handoff_sessions(group)`

不占用 UI 写锁，不写文件，只读本机文件，不联网、不跑 Git：页面等它回来才打开菜单。返回这个群的工作目录里可以交给它的会话：`running_hooks` 同 `handoff_preview` 的 `groups[].running_hooks`，`sessions` 同那里的 `sessions`。没关联工作目录、或没有带进交接单的钩子时 `running_hooks` 为 false、`sessions` 为空。群不存在时返回 `{"ok":false,"error":"…"}`。

```json
{
  "args": ["example-org/team-chat"],
  "result": {
    "ok": true, "running_hooks": true,
    "sessions": [{"id": "0123456789abcdef01234567", "short": "1a2b3c4d", "started_at": 1767312000.0, "source": "startup",
                  "title": null, "last_active": 1767315300.0, "group": "example-org/team-chat", "tool": "claude-code",
                  "folder": "/work/team-chat", "can_wake": true, "open": true, "default": true}]
  }
}
```

### `handoff_confirm(token, target, mode=null, session=null, repo=null)`

写锁。把预览里的信交给用户选的去处（`targets.options` 里的 `id`）。`mode` 可省略，给出时必须是该去处的 `modes` 之一。去处的 `modes` 里有 `running` 而省略 `mode` 时逐群决定：那个群的工作目录带进交接单、又有默认会话（`sessions[].default`）的，交给那个会话；否则新开一个，同 `new`。`session` 只用于 `mode` 为 `running` 且只有一个群时：预览 `sessions` 里某个会话的 `id`，只有那个会话领取，并当场叫醒它；`mode` 为 `running` 而省略 `session` 时交给下一个在这个工作目录里发话的会话，谁也不叫醒。`repo` 只用于 `target` 为 `clipboard` 时：预览 `clipboard` 里某一项的 `repo`，只转这个仓库的群（`results`、`groups` 只有它的），预览仍可用，接着复制下一个（交接单已经不在、这次从已审副本重建了的，预览随之改变，下一个返回 `preview_changed`，重新预览再复制；对话框每复制一个都重新预览）；只有一个仓库时可省略，有几个却省略、不在列表里、或去处不是 `clipboard` 时按参数无效拒绝，什么也不复制、不记。

- 每封信先在 `handoffs[信件键]` 追加一条记录（去处、方式、时间、工作区、交接单、结果），失败的尝试也记。信可以再转、换去处。
- **AI 拿到信就标为已读**：结果为 `started`、`prefilled` 的待审信，在记录写好之后逐封排已读回执，和 `mark_read` 同一条路，马上推送；没推出去的撤回（`client_cancel_outbox`）后信回到待审、转交记录留着；最后一位收件人的回执照样归档；只在本机标为未读的只在本机改回已读，不推送。`queued_for_session` 等会话领取、记录改成 `claimed` 时再标。`folder`、`clipboard`、`failed`、`unclaimed` 不标，信留在待审，处理完由用户“标为已读”。一封标不了（只读群、信有了新版本、已有投递任务等）不影响其余，也不影响转交成功，信留在待审。从记录再转（`source` 为 `note`、`rebuild`）的信不再标，只有本机标为未读、又已归档的照样在本机改回已读。
- AI 去处（`app`、`cli`）只在 `groups[].workspace` 里打开；没有工作区时结果为 `failed` 加 `no_workspace`，不会在别处打开。`file` 打开交接单所在文件夹（每个群一个子文件夹，不含别的群的交接单），`clipboard` 把交接提示放进剪贴板。
- `running`（Claude 桌面版和 Claude Code CLI 的 `modes` 里才有，两个去处看到的是同一批会话：哪里开的 Claude Code 跑的都是工作目录里的同一份钩子）：每个群的交接单放进 `data/handoff/inbox/` 等那个群工作目录里的 Claude Code 会话：那里下一次发话时，UserPromptSubmit 钩子用改名领取（几个会话同时发话也只有一个拿到），往这一轮的上下文里打一行，说明用户刚点了“转到”、把群友的信交给它，请它读交接单、说清要点和打算、改文件和回信之前先等用户点头，中间是用户在设置里写的话（`handoff_words`），后面请它在信跟手头的事不相干、像是转错了会话时先说出来；这个会话以前接过其中的信时，末尾再说一句什么时候就交给过它。写明给某个会话的，投递放好后再响一下那个工作目录的铃（改名换上新的 `data/handoff/bells/<文件夹>/dot-bridge.bell`）：打开时已有 handoff-wake 钩子的会话盯着这个文件，钩子看到有写明给本会话的投递就叫醒它（空闲的一两秒内开始读，正忙的等腾出手来），并留一份回执（`data/handoff/rung/`，记进记录的 `rung_at`）；叫醒的钩子不领取，领取仍在随后那一轮的 UserPromptSubmit。打开时还没有这个钩子的会话等用户发下一句话。Claude Code 的 UserPromptSubmit 钩子在它自己发起的轮次（定时任务、别的会话发来的消息）也会运行，分不出是不是用户发的那一句，所以领取后记成 `claimed`、界面写“已被会话领取（不一定是你发的那一句）”。工作目录没有带进交接单的钩子时结果为 `failed` 加 `session_hooks_off`，选的会话已经不在时为 `session_gone`。24 小时没有会话领取、或选的会话没领取就结束了（注销了，或查实进程已经不在、已经换到别的会话），投递移到 `expired/`，记录改成 `unclaimed` 并通知一次（标题“没有会话领取交接单”），可以换个去处再转。会话领取之前，这封信转到别的去处（没失败的）、标为已读（排上回执时）、回复、忽略、在别处已读、被发信人改了、随群静音离开待审或要按新的分析版本重做分析，投递当场撤回（与领取抢同一个改名，也移到 `expired/`；记录改成 `unclaimed`，`code` 为 `withdrawn`，不通知；换会话或新开时，旧的先离开收件箱再交给新的，没开成就放回去照旧等着，自动送的那份除外，见 `client_auto_handoff`）；几封信合成一份交接单时整份撤回，其余几封当场用各自的交接单重新投给同一个文件夹（和原来指定的会话），记录仍是 `queued_for_session`，24 小时重新算；投不了时（交接单不在了等）记录 `code` 为 `withdrawn_other`，回到待审并通知一次。这个工作目录不再带进交接单时（解除关联、更换工作目录、关掉信件提醒或带进交接单的钩子、退群、卸载），那里所有还没被领取的投递当场撤回（移到 `expired/`，记录 `code` 为 `withdrawn_folder`，不通知，信回到待审；卸载时不写记录，重装后下一次结算照此记）。
- 同一群的多封信合成一份交接单、打开一次；单封用它自己的交接单。跨群时每个群的 AI 都在该群自己的工作区里打开；`clipboard` 每个仓库复制一次，一段提示里列出这个仓库每个群的交接单（逐个复制会让后一个顶掉前一个）。交接单写已审副本里信件（`inbox/` 和归档后的 `archive/` 两处）和 `PROTOCOL.md` 的绝对路径（用户自己的克隆写按对象 ID 读信、从固定提交读协议的 `git show` 命令，归档后照样能读），提醒 AI 不要勾回执、不要归档、回信里不要写本机路径。
- 信到过某个去处时（记录的 `outcome` 为 `started`、`prefilled`、`claimed`、`folder`、`clipboard`、`advised` 或 `legacy`），它的交接单第一段写“这封信之前可能已经转交过（最近一次：时间，去处：名字）……”，时间按本机时区；交给开着的会话时，去处写明是哪个会话（标题，没有标题时是编号开头的 8 位）；记录里都没有去处时不写时间和去处。只写最近一次，多次转交不累积；用留着的交接单再转时换掉原来的第一段，后面的内容（含来信原文）不动；合并的交接单里写在各封自己的部分。
- 信转给指定的会话或新开的会话后，以前接过它的会话各在收件箱里得到一份带 `moved`（信的键）的投递：什么时候转给了谁、这边别再动手、用户还让做就先看那边做了没有再问清楚。它没有 `wake`，也不响铃，等那个会话下一次发话时打出来，最多等 7 天，会话关着也等（恢复后编号不变）；没有记录，也不通知。接过交接单的会话从记录的 `claimed_by` 和会话登记里的 `notes`（领取的，以及发话里写明路径的）认出来，这次转交开始以后才打开的会话不算；接过信的会话关掉时，登记挪到 `data/sessions/ended/` 留 7 天，恢复时并回来。转给下一个发话的会话、复制提示、打开文件夹时不知道谁会接，不通知。信在它还没看到之前又转给指定的或新开的会话时，这份投递撤回、换成新的，转没成时放回去；转给下一个发话的会话、复制提示、打开文件夹时留着，正好是它领到信时不再打出来。
- 返回 HandoffResult：`target`、`mode`（实际用的方式；几个群不一样时为 null）、逐封的 `results`（`mode` 是这封实际用的方式，`session` 是交给了哪个会话 `{short, title}`，没有指明时为 null，`can_wake` 是它能不能被叫醒；`outcome` 为 `prefilled`（桌面应用只预填、要用户按发送）、`started`（新终端里的 CLI）、`folder`、`clipboard`、`queued_for_session`（等正在运行的会话领取）或 `failed`，失败时带 `code` 和 `error`；`read` 表示这次转交把它标成了已读）、`tasks`（排上的已读任务，每项的形状同 `mark_read_many`；没有时为空列表，有时另给 `queued: true`）、`blocked`、`groups`；只有一个群时另有 `workspace` 和 `note_path`。至少一封成功时 `ok` 为 true；全部失败时 `ok` 为 false，另给第一处失败的 `code`、`error`。`code` 取 `no_workspace`、`target_missing`、`open_failed`、`preview_changed`（预览之后信件、工作区或去处变了，或预览已用过，须重新预览）、`blocked`、`session_hooks_off`、`session_gone`。失败时预览仍可用，换个去处再确认即可。

交接单内的 `main.py verify-handoff --id <编号>` 只接受 Dot Bridge 本机生成的 24 位小写十六进制编号。退出码 0 表示匹配，1 表示仅回执变化（之后只多勾了已读回执，不论谁的），2 表示不符（取消勾选、正文、收件人或别的行有变），3 表示无法验证（交接记录已被清理时提示“交接单已过期，请在 Dot Bridge 里重新转交”）。2、3 须回到 Dot Bridge 重新审核。整仓群可在用户确认后运行 `main.py ff-reviewed --id <编号>`，或用 `--yes` 明确确认。只快进到该交接记录指定的提交。

交接单的寿命：信还在待审、或者有记录引用的，留到信不再待审之后 30 天（再转一次，交接单和它的核对编号都从那时重新算；编号已经不在的，再转时从已审副本重建）；没有记录引用的 7 天后删除。信被发信人改了、随群静音离开待审或要重做分析时，它的交接单当场删除；正在运行的会话 10 分钟内刚领走的那份除外（会话正要读它，核对会得“不符”），照前面的期限清理。信不再待审满 90 天后，它的转交记录也删除。转交后 24 小时还没标为已读（只打开了文件夹、只复制了提示、没标成或撤回了；回执还在等着推送的算已读），提醒一次（通知），24 小时内不触发托盘闪烁和自动弹出，待审数照常计算。从旧版迁移来的记录（`outcome` 为 `legacy`）不再提醒。

```json
{
  "args": ["0123456789abcdef0123456789abcdef", "codex-cli"],
  "result": {
    "ok": true, "target": {"id": "codex-cli", "label": "Codex CLI"}, "mode": "new",
    "results": [{"group": "example-org/team-chat", "filename": "YYYYMMDD-0900-接口.md", "blob": null, "outcome": "started", "read": true,
                 "mode": "new", "session": null, "can_wake": null}],
    "tasks": [{"id": "回执任务编号", "group": "example-org/team-chat", "filename": "YYYYMMDD-0900-接口.md", "kind": "read"}],
    "queued": true,
    "blocked": [], "groups": ["example-org/team-chat"],
    "workspace": "/work/team-chat", "note_path": "/opt/dot-bridge/data/handoff/g-0123456789abcdef/0123456789abcdef01234567.md"
  }
}
```

### `client_open_handoff_note(record_id)`

不占用 UI 写锁。用系统的默认程序打开一条转交记录（`handoffs[].id`）的交接单（群信与设备消息的记录都可以）。交接单已被清理时返回 `code: "note_missing"`，可以再转一次重新生成。

```json
{"args": ["0123456789abcdef0123456789abcdef"], "result": {"ok": true}}
```

### `client_set_device_handoff_folder(folder)`

写锁。设备消息没有群的工作目录：转给 AI 时在这里选的文件夹里打开（对话框里的“选择文件夹…”）。规则同工作目录：已存在的绝对路径，不能是主目录、磁盘根目录，也不能与 Dot Bridge 的数据目录或安装目录重叠（安装目录的 `work` 文件夹下可以）；不合格时返回 `code: "workdir_invalid"`。

```json
{"args": ["/work/notes"], "result": {"ok": true, "folder": "/work/notes"}}
```

### `ignore(key)`

写锁。在本机跳过当前队列项。队列项保留，`client_unignore` 可以撤回；信件行带 `handled.status = "ignored"`。忽略期间在别处读过的信，下次扫描时移出队列，仍记为已忽略。

```json
{
  "args": [
    "[\"example-org/team-chat\",\"YYYYMMDD-0900-接口.md\",\"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\"]"
  ],
  "result": {
    "ok": true
  }
}
```

### `open_letter(key)`

写锁。仅格式错误的待审信可用，由后端在外部浏览器打开配置仓库中的对应信件。

```json
{
  "args": [
    "[\"example-org/team-chat\",\"YYYYMMDD-0900-接口.md\",\"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\"]"
  ],
  "result": {
    "ok": true
  }
}
```

### `get_change(group, sha, path)`

收到合并过的协议时仍保留告警。能从本机已审历史和模板逐字节还原该提交时，告警行和协议文件详情附带与升级预览分组相同的 `merge`。接收方告警仍按原有扫描流程解读，每条另含 `label`、`explanation` 和 `explain_status`。冲突的 `choice` 表示发布者已经采用的版本，接收方只审核原文，不再选择。无法还原时仍按原有流程审核文件 diff。

不占用 UI 写锁。`sha` 必须是当前告警完整提交，`path` 必须逐字匹配告警文件。可用 diff 是含 `kind` 和 `text` 的行数组。失败时另含 `diff_note`。

```json
{
  "args": [
    "example-org/team-chat",
    "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    ".bridge/notes.txt"
  ],
  "result": {
    "explain_status": "pending",
    "detail": "",
    "diff": null,
    "diff_note": null
  }
}
```

### `ack(group, sha, paths)`

`paths` 是所显示的文件路径列表，首次确认整个桥或仓库时由后端单独识别。列表与当前告警不符时拒绝确认；旧版本列出的列表里缺了因名字而告警的路径时也拒绝，等下次扫描列出来再确认。

写锁。确认指定群、指定完整提交的当前告警。成功后，该告警从 `drawer_data().pending` 和 `chat_data(group).warnings` 消失。后端向已加载的可见窗口广播该群的 pending 和 history 刷新事件。其他群的告警继续待审，过期提交返回错误。

```json
{
  "args": [
    "example-org/team-chat",
    "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    [".bridge/notes.txt"]
  ],
  "result": {
    "ok": true
  }
}
```

### `close(auto=false)`

不占用写锁。兼容调用。手动关闭收起抽屉。旧页面传 `auto=true` 时直接返回 `{"ok":true}`。

```json
{
  "args": [],
  "result": {
    "ok": true,
    "drawer_open": false
  }
}
```

## 个性化与安全墙

### `client_status()`

任一群因网络问题连续 6 小时未成功扫描，状态和托盘图标转红，显示未扫描的小时数。只计算电脑醒着的时间，唤醒后先尝试扫描，成功后自动清除该群的离线警告。若本机 `state.json` 为空或损坏，提示保留原文件并从备份恢复；没有备份时改名后重新打开，各群要重新确认一次，还没发出的信和转交记录会丢失。

不占用 UI 写锁。`level` 取 ok、amber、checking、red。`line` 和 `extra` 来自统一判定。`scanning` 为 `true` 时，有人要求的一轮扫描（立即扫描、打开 Dot Bridge 时的首扫、程序运行中再次打开）正在进行或马上开始：侧边栏底部这时显示“正在扫描…”，`line` 仍是上一次的结果。只在 Dot Bridge 运行、且托盘一侧（Windows 的调度器、macOS 的托盘）还在按时重写这条记录时为 `true`。

```json
{
  "args": [],
  "result": {
    "level": "amber",
    "line": "有 1 封待审信",
    "extra": [],
    "scanning": false
  }
}
```

### `get_settings(group=null)`

已扫描群只返回在群成员的备注。

显式传入群组键时，`remarks` 仅包含该群的成员备注。省略参数时返回当前聊天目标群的备注。

`reminder_mode` 始终返回全局模式。显式传入群键时，额外返回 `group_reminder_mode`，值为该群的覆盖模式或 `"follow"`。

`handoff_targets` 是转交去处（见“转交去处（TargetView）”）：保存的去处失效时不会换成别的，`default` 为 null、`default_missing` 给出它。

不占用 UI 写锁。选择框的 ID 和文字使用各 options 数组。无效或未保存的选项使用本机默认值。

```json
{
  "args": ["example-org/team-chat"],
  "result": {
    "backend": "claude",
    "options": [
      {
        "id": "claude",
        "label": "Claude",
        "available": true,
        "detail": "claude"
      }
    ],
    "language": "zh",
    "tray_enabled": true,
    "close_action": null,
    "hotkey": "Alt+Z",
    "remarks": {
      "Pal": "风筝"
    },
    "reminder_mode": "normal",
    "group_reminder_mode": "follow",
    "handoff_targets": {
      "options": [
        {"id": "codex-cli", "label": "Codex CLI", "kind": "cli", "folder": "yes", "modes": ["new"], "logged_in": null},
        {"id": "file", "label": "只打开交接单所在文件夹", "kind": "file", "folder": "no", "modes": ["folder"], "logged_in": null},
        {"id": "clipboard", "label": "复制交接提示，自己粘贴到正在用的会话", "kind": "clipboard", "folder": "no", "modes": ["clipboard"], "logged_in": null}
      ],
      "default": null, "default_missing": null, "default_missing_label": null, "suggested": "codex-cli"
    },
    "languages": [
      {
        "id": "zh",
        "label": "中文"
      },
      {
        "id": "en",
        "label": "English"
      },
      {
        "id": "ja",
        "label": "日本語"
      }
    ]
  }
}
```

### `client_theme()`

不占用 UI 写锁。返回 system、light 或 dark。

```json
{
  "args": [],
  "result": "system"
}
```

### `set_theme(id)`

写锁。`id` 取 system、light 或 dark。

```json
{
  "args": [
    "dark"
  ],
  "result": {
    "ok": true
  }
}
```

### `client_set_auto_popup(group, on)`

写锁。前端方法 `setAutoPopup(group, on)`。按完整群键保存到本机 `settings.json` 的 `auto_popup`，`on` 只接受布尔值。默认关闭。`drawer_data` 和 `client_groups` 的每个群都返回 `auto_popup`。群「⋯」菜单在「提醒模式」标题上方显示独立开关，保存失败时还原并提示。

每次扫描只考虑新到且允许提醒的普通信，按信件文件名的时间取已开启群中最新的一封，最多弹一次，重启不补弹。带告警的群及格式错误的信不触发自动弹出。全局或单群免打扰、静音、前台全屏时不弹。聊天窗口关闭、最小化或隐藏时，在前面显示来信所在群，键盘焦点保持不变，侧边栏不动。切群前按群保存草稿。正在信件内填写回复，或发送、转交等操作已提交但尚未完成时，只恢复显示并刷新，不切群。窗口已显示时刷新并前移，不切群、不抢焦点，不重播开窗动画。Windows 用 `SW_SHOWNOACTIVATE` 还原窗口，前移时用 `SWP_NOACTIVATE` 临时置顶，原本未置顶的窗口随即取消置顶。macOS 用 `order_front`，收进程序坞或无法保证不激活时仅刷新。

Windows 新信气泡独立于开关，显示最新来信群的单行群名（小群带仓库群名）（最多 40 字符），多群时附加群总数。气泡不含信件标题和正文。点击时打开对应群，即使正在看别的群。

```json
{
  "args": ["example-org/team-chat", true],
  "result": {"ok": true, "group": "example-org/team-chat", "auto_popup": true}
}
```

### `set_reminder_mode(mode, group=null)`

写锁。省略群或传 null 时设置全局模式，取 focus（集中）、normal（日常）或 dnd（免打扰），返回如 `{"ok":true,"reminder_mode":"normal"}`。指定群时，同样的三档值写入本机 settings.json 的 `group_reminder_modes`，按群键保存。传 `"follow"` 删除该群覆盖，返回当时生效的全局模式及 `follow: true`。扫描逐条按信件或告警所属群判断是否自动打开窗口，免打扰群照常扫描并保留待审项。

```json
{
  "args": [
    "focus", "example-org/team-chat"
  ],
  "result": {
    "ok": true,
    "reminder_mode": "focus",
    "group": "example-org/team-chat",
    "follow": false
  }
}
```

### `set_hotkey(hotkey)`

写锁。`hotkey` 取修饰键加一个字母或数字，空串关闭。返回值表示设置已保存。程序运行时都能用。Windows 托盘在启动时注册全局快捷键（默认 Alt+Z），收到设置通知后重新注册。注册失败时在本机现有日志记录“快捷键注册失败”、组合键和 Win32 错误码，随后重试。1409 表示该组合键已被占用。

```json
{
  "args": [
    "ctrl+k"
  ],
  "result": {
    "ok": true,
    "hotkey": "Ctrl+K"
  }
}
```

### `set_remarks(remarks, group=null)`

有扫描快照时只保存并返回在群成员的备注。

写锁。替换指定群的本机备注表。已有检查快照时，仅保存并返回在群成员的备注。多群配置必须传群组键，单群配置可省略。每群最多 200 项，用户名 1–64 字符。去除首尾空格后截到 32 字符，空备注删除。

```json
{
  "args": [
    {
      "Pal": " 风筝 "
    },
    "example-org/team-chat"
  ],
  "result": {
    "ok": true,
    "remarks": {
      "Pal": "风筝"
    }
  }
}
```

### `client_uninstall()`

仅 Windows 便携安装。启动本目录的 Uninstall.exe，并显示卸载清单。用户在原生窗口选了退出群聊或只是重装或换电脑才执行。成功表示已启动，失败返回 uninstall_unavailable 或 uninstall_failed。

```json
{
  "args": [],
  "result": {"ok": true, "code": "ok"}
}
```

### `set_tray_enabled(enabled)`

写锁。`enabled` 为布尔值：登录系统时是否在托盘里启动 Dot Bridge。只管登录时，这一次的托盘开着还是没开着都不变。

```json
{
  "args": [
    true
  ],
  "result": {
    "ok": true
  }
}
```

### `set_close_action(action)`

写锁。`action` 是关闭侧边栏时做什么：`"tray"` 缩到托盘，`"quit"` 退出程序。`get_settings()` 的 `close_action` 为 null 表示还没选过，界面显示“缩到托盘”，第一次关闭时会问。见[关闭窗口](#关闭窗口)。

```json
{
  "args": ["quit"],
  "result": {
    "ok": true
  }
}
```

## API 分析后端

引导和设置页应提示用户，API 按用量计费，信件、相关上下文和待分析的改动会发给所选服务商。密钥用密码框输入，测试或保存时只作为参数传递，不能放入日志、页面存储、地址或模型名。测试和保存互相独立，切换默认后端另调 `set_backend`。

### `client_api_list()`

登录设置和引导共用 API 条目。JS 方法为 `apiList`。返回 `ok`、`catalog`（服务商）、`api`（已保存的条目）和 `tools`（Claude、Codex、Antigravity 的 CLI 和桌面应用）。工具包含 `id`、`label`、`kind`（cli 或 app）、`installed` 和 `logged_in`（未知为 null）。条目另有 `configured` 和可选的 `error`，页面不接收密钥字符。示例节选如下。

```json
{"args":[],"result":{"ok":true,
  "catalog":[{"id":"openai","label":"OpenAI","format":"openai","base_url":"https://api.openai.com/v1","models":["gpt-5.4-mini"]}],
  "api":[{"id":"api-12ab34cd","label":"OpenAI","format":"openai","provider":"openai","configured":true,"models":["gpt-5.4-mini"],"model":"gpt-5.4-mini","base_url":"https://api.openai.com/v1"}],
  "tools":[{"id":"claude","label":"Claude","kind":"cli","installed":true,"logged_in":true}]}}
```

### `client_api_save(entry, key=null)`

写锁。JS 方法为 `apiSave`。新增时省略 `id`，编辑时传原 ID。成功返回 `ok` 和 `id`。每个条目独立保存。服务商可用目录中的 ID 或 `custom`。支持 `anthropic`、`openai`、`gemini`。分析模型 `model` 必须在 `models` 中。地址填 HTTPS 基础地址，不含请求端点、用户信息、查询串或片段。测试和保存前确认目标主机。只有地址不变的已有条目可省略密钥，取模型和测试时也一样。

```json
{"args":[{"label":"OpenAI","provider":"openai","format":"openai","models":["gpt-5.4-mini"],"model":"gpt-5.4-mini","base_url":"https://api.openai.com/v1"},"<输入的密钥>"],"result":{"ok":true,"id":"api-12ab34cd"}}
```

`config.json` 中的 `api_backends` 以条目 ID 为键，值为上面的条目字段，不含 ID 或密钥。旧版配置读取时沿用原 ID 和密钥，没有密钥且仅有默认值的条目会跳过。凭据按安装目录和条目区分，绑定保存时的地址。Windows 便携版使用 DPAPI，其他 Windows 安装使用凭据管理器。macOS 通过管道把一条 `add-generic-password -U` 命令送给 `/usr/bin/security -i`，密钥经 Base64 编码以避免命令解析歧义，不出现在进程参数中。编码不提供加密，能读取进程内存、管道或已解锁钥匙串的本机程序仍可能取得密钥。

### `client_api_fetch_models(entry, key=null)`

JS 方法为 `apiFetchModels`。可省略模型字段。请求基础地址下的 `GET /models`，成功返回 `ok` 和模型名数组 `models`，不保存选择。失败时仍可手动添加。

```json
{"args":[{"label":"OpenAI","provider":"openai","format":"openai","base_url":"https://api.openai.com/v1"},"<输入的密钥>"],"result":{"ok":true,"models":["gpt-5.4-mini"]}}
```

### `client_api_test(entry, key=null)`

JS 方法为 `apiTest`。用所选模型发最小测试请求，不修改配置。成功返回 `{"ok":true}`。

```json
{"args":[{"label":"OpenAI","provider":"openai","format":"openai","models":["gpt-5.4-mini"],"model":"gpt-5.4-mini","base_url":"https://api.openai.com/v1"},"<输入的密钥>"],"result":{"ok":true}}
```

### `client_api_delete(id)`

写锁。JS 方法为 `apiDelete`。删除条目和密钥。如果删除当前分析后端，则暂停分析，等待重新选择。

```json
{"args":["api-12ab34cd"],"result":{"ok":true}}
```

### `set_backend(id)`

写锁。传 `get_settings().options` 中可用的后端 ID。只影响后续分析。

```json
{
  "args": [
    "api-12ab34cd"
  ],
  "result": {
    "ok": true,
    "message": "已切换到 OpenAI 兼容 API，之后的分析都用它"
  }
}
```

### `set_handoff_default(id)`

写锁。唯一保存默认去处的接口：传 `handoff_targets.options` 里的 `id`（含 `file`、`clipboard`），以后点一下就直接转到它（见“转交去处（TargetView）”）；传 null 删掉保存的值，改为每次询问。返回新的 `targets`。转交按钮旁的“▾”、侧边栏“个性化”里的“转交默认”、“更多设置”和安装引导都用它，群信和设备消息的转交对话框里勾了“以后都转到这里”时，确认成功后也用它（没存成只提示，不影响转交）；存好后照例刷新两个窗口，别处显示的随之改变。

```json
{
  "args": ["codex-cli"],
  "result": {
    "ok": true, "message": "转交默认转到 Codex CLI",
    "targets": {
        "options": [
          {"id": "codex-cli", "label": "Codex CLI", "kind": "cli", "folder": "yes", "modes": ["new"], "logged_in": null},
          {"id": "file", "label": "只打开交接单所在文件夹", "kind": "file", "folder": "no", "modes": ["folder"], "logged_in": null},
          {"id": "clipboard", "label": "复制交接提示，自己粘贴到正在用的会话", "kind": "clipboard", "folder": "no", "modes": ["clipboard"], "logged_in": null}
        ],
        "default": "codex-cli", "default_missing": null, "default_missing_label": null, "suggested": "codex-cli"
      }
  }
}
```

### `set_language(id)`

写锁。`id` 取 zh、en、ja。与 `client_set_preferences({"language": id})` 是同一个写入（语言只在那里写），返回提示使用新语言。窗口标题随之更换，托盘收到通知后重画提示。页面自己切换已显示的文字，再刷新一次，取回后端用新语言写的句子。

```json
{
  "args": [
    "en"
  ],
  "result": {
    "ok": true,
    "message": "Switched to English. New analyses and translations will be generated on the next scan (within about a minute)."
  }
}
```

### `client_scan_now()`

手动扫描也会立即重试检查失败的成员状态文件。平时检查失败后隔 5 分钟再试，每次加倍，最多 4 小时；换了 AI 后端，或扫描里有一次 AI 分析成功（说明 AI 又能用了），就不再等。某群的 Git 操作超时后，本轮继续扫描其他群。扫描开始处理每个群时就记下尝试时间，下轮优先处理等待最久的群，即使上轮意外中断也一样。

拉取遇到目标远程跟踪分支的锁时，只在该锁已超过 15 分钟、可独占打开且确认没有 Git 进程时清理并重试一次。无法确认时保留锁，显示路径和处理方法。扫描失败日志按群记录类别和去掉令牌、换行后的前 200 字，连续相同的错误只记一次。

不占用 UI 写锁。请托盘扫描一轮：没有扫描在跑时立即开始；上一轮没完或 `scan.lock` 被占时，等它结束后马上补扫一轮，这次点击不会丢。连点几次只补一轮。扫描进程自身获取 `scan.lock`。托盘不在（它崩了，只有 macOS 的窗口会遇到）时改为启动托盘，它一启动就先扫描一次。

`code` 是 `started`（立即开始）、`queued`（排在正在进行的那一轮之后）、`setup`（安装引导没完成，不扫描）或 `closed`（Dot Bridge 没在运行或正在退出，不扫描）。前两种之后 `client_status()` 的 `scanning` 为 `true`，直到回应这次请求的那一轮结束；后两种页面说明原因。

```json
{
  "args": [],
  "result": {
    "ok": true,
    "code": "started"
  }
}
```

## 新信、追加回复和两步确认

### AI 发信命令

使用会话报告或交接单里带安装路径的命令。下面省略 Python 路径。

```text
main.py send [--group KEY] [--reply-to FILENAME] [--to NAME,NAME|all] [--type TYPE] [--subject TEXT] [--mention yes|no] (--body-file PATH | --body-stdin) [--json]
main.py send --confirm HASH [--group KEY] [--json]
main.py send-status ID [--json]
```

1. 通过标准输入或文件提供 UTF-8 正文，最多 20000 个字符，整封信还受群组字节上限约束。正文可含换行和制表符，不能含不可见控制字符。省略 `--group` 时，当前目录必须唯一匹配一个群的克隆目录或关联工作目录。只读、没有推送权限或尚有待审改动时，先在 Dot Bridge 里处理。
2. 新信默认类型为「提问」，也可指定「请求」「交接」「闲聊」。默认发给除本人和已静音成员外的全体在群成员。`--to all` 明确选择这个全体，要发给已静音的成员就写出名字。回复用已审 inbox 或 archive 中的文件名，类型为「回复」，默认只选原发件人（已静音的也是）。原发件人不在群里（已退出或还没入群）时不改发给别人，拒绝并请你用 `--to` 选收件人；回复自己发的信默认发给原来的收件人。规则同 `chat_data` 的 `reply_default`。新信未给主题时从正文生成，回复沿用原信主题。所有类型默认开启 @ 提醒。
3. 向用户展示完整预览，包括群组、实际收件人、排除的成员、提醒设置、信件全文、个人档案变化和警告。`--json` 返回 compose 预览字段以及 `group`、`label`、`subject`、`excluded`、`departed`、`muted`（已静音的其他成员，只含本机审过、已生效的）、`status_diff`、`instructions` 和 `preview_hash`。只有用户同意这一版后才能用 `preview_hash` 确认。每群仅保存最近一次预览，15 分钟内有效，确认入队后失效。正文按预览时的内容保存在本机。使用 `--body-file` 时，确认前请保留原文件，确认时会再次核对正文。修改草稿请重新预览并征得同意。
4. 确认时复核群组、已审提交、成员、信件和档案变更，再进入与窗口相同的发件箱并立即尝试投递。退出码 0 表示已发送或排队。锁忙或暂时离线时由后台重试，无需重复发信。拒绝时返回非零退出码。确认结果包括 `task_id`、`filename`、`status`、`sha`（排队时为 null）、`queued` 和 `mention`（`off`、`pending`、`sent` 或 `skipped`）。
5. 用返回的 `task_id` 运行 `main.py send-status ID` 查询本机记录。Dot Bridge 没在运行时也能确认并当场投递；当场没发出去、又没在运行的，结果带 `note`，说明要等下次打开才会发出。`queued` 表示等待投递，`delivered` 附带推送提交号，`failed` 表示投递失败。失败或查不到记录时先在 Dot Bridge 核实，不要重新发信。

### `client_compose_preview(group, recipients, letter_type, subject, body, mention, reply_to=null)`

自动命名同时避开本群投递队列和刚发布的本地文件名，重新编辑失败草稿时也会生成可用文件名。

收件人数组可传 `["全体"]` 或 `["所有人"]`，按当前在群名单展开并排除本人。显式选择或在正文 @ 已退出成员会返回“<名字> 已退出群聊”。

同群上一封更新本人档案的信还在撤销期内或等待推送、重试时，窗口和命令行 `send` 都会提示稍后再试，暂停预览和入队其他更新档案的信。闲聊不受影响。

首次发送非闲聊信且本人档案缺失时，`status_new_text` 返回将随信新建的档案全文，用于确认页展示。已有档案或发送闲聊时该字段为 null。新建和更新均沿用 `status_sha256` 核对档案的完整内容。

`exposure` 是本机最近一次查到的仓库可见性（`public`、`internal`、`private`、`unknown`，同 `client_add_group_check`；还没查过或群没有 GitHub 仓库时为 `unknown`），预览本身不联网。确认页为 `public` 固定写一行“此仓公开：这封信全世界都能看到”，为 `unknown` 写“未能确认这个仓库是否公开”。AI 用的 `main.py send` 预览自己向 GitHub 查一次权限，同时更新这个结果；摘要在 `public` 时多一行“此仓公开”，`--json` 的结果带 `exposure`，预览之后仓库变成公开时确认按“预览已变化”拒绝。会话报告在本群那一段的第一行下面写“此仓公开”。

不占用 UI 写锁。`recipients` 是非空且无重复的群内其他活跃成员数组。`letter_type` 取提问、请求、交接、闲聊。追加回复时将 `letter_type` 设为「回复」并传入 `reply_to`。`subject` 可为空，`body` 最多 20000 字符，`mention` 为布尔值。向人展示完整 text、收件人、提醒、warnings 以及可选的状态文件更新。每条提示含 `kind` 及 `matches` 字符串数组。

```json
{
  "args": [
    "example-org/team-chat",
    [
      "Pal"
    ],
    "提问",
    "时间",
    "周五可以吗？",
    false
  ],
  "result": {
    "ok": true,
    "filename": "YYYYMMDD-0915-时间.md",
    "text": "---\nfrom: Me\nto: Pal\nmention: 否\ntype: 提问\n---\n周五可以吗？\n\n## 已读确认\n- [ ] Pal\n",
    "sha256": "71c79704c3abc9224362f60948d113f98e94185b088493b71bfd7f15cdba45ac",
    "to": [
      "Pal"
    ],
    "type": "提问",
    "mention": false,
    "reply_to": null,
    "warnings": [],
    "status_path": null,
    "status_line": null,
    "status_new_text": null,
    "status_sha256": null,
    "exposure": "private"
  }
}
```

### `client_compose_send(group, recipients, letter_type, subject, body, mention, expected_filename, expected_sha256, reply_to=null, expected_status_sha256=null, replace_id=null)`

确认预览时回传全部输入及两个哈希，闲聊的档案哈希为 null。窗口里发的信先等 10 秒撤销窗口（返回的 `tasks[].undo_until`），期间 `client_cancel_outbox` 可以撤回，草稿回到写信框。AI 经命令行 `send --confirm` 发的信用户已在预览里确认过，不等，当场推送。@ 提醒推出去以后撤不回，发信预览里写明。重新编辑后可传原失败任务编号 replace_id，新任务入队与旧任务移除在同一事务完成。本地校验后持久入队，客户端可立即清空对应草稿。后台核对最新基线、收件人、引用、信件和档案字节，成功后显示已发出。拒绝时保留原稿，并在通知信箱说明原因。成功后的 @ 任务独立重试。

```json
{"args":["example-org/team-chat",["Pal"],"闲聊","周末","周末愉快",false,"YYYYMMDD-0900-周末.md","aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",null,null],"result":{"ok":true,"queued":true,"filename":"YYYYMMDD-0900-周末.md","groups":["example-org/team-chat"]}}
```

### `client_unignore(group, filename)`

写锁。取消忽略：信立即回到待审。忽略期间其他收件人勾回执，扫描会更新保留项的提交、blob 和原文，保留原有分析和忽略状态（旧版忽略时没有保留的，从已审副本重建，要重新分析）。忽略期间在别处读过、或已审副本里已没有这一版的，只去掉“已忽略”。它算在待审数里，但同本机标为未读的信一样不触发托盘闪烁、自动弹出和新信通知。没有被忽略时返回 `code: "not_ignored"`。

```json
{"args":["example-org/team-chat","YYYYMMDD-0900-接口.md"],"result":{"ok":true,"groups":["example-org/team-chat"]}}
```

### `client_retry_outbox(id)`

重新核对失败回执的原信和权限后恢复 pending。原信 blob 已改变时，需要取消旧任务、核对新版本后再标已读。发信失败需重新编辑并确认预览。还在同步中、已经试过（`attempts` 大于 0）的回执或信件，这里改为立即重试（`next_attempt` 归零）；还没试过的返回错误。

```json
{"args":["回执任务编号"],"result":{"ok":true,"queued":true,"groups":["example-org/team-chat"]}}
```

### `client_cancel_outbox(ids)`

写锁。取代只收失败任务的 `client_discard_outbox`。`ids` 为 1 至 50 个回执或发信任务编号：撤销窗口里的（窗口里发的信）、同步中的、失败的都可以撤回。每个的 `outcome`：

- `cancelled`：撤回了，没有推出去过。回执对应的信（或设备消息）回到待审，托盘不因此重新闪；发信的 `draft`（同 `client_outbox_draft` 的形状）由页面放回写信框。等待撤回期间写了新内容时，保留新内容并提示，清空写信框后再恢复该群的草稿。
- `busy`：正在推送（群的投递锁被占着），什么都没改，几秒后看结果。全部是 busy 时返回 `ok: false`、`code: "busy"`。
- `already_delivered`：已经推出去了（候选提交已在远端，按已送达收尾；或任务已经送达），撤不回。
- `maybe_delivered`：撤下了，但联不上网，没能核对候选提交是否已推出去：回执若其实推出去了，下次扫描记为别处已读；发信若带 @ 提醒，提醒仍记为欠发，信确实到了远端才会发出。
- `gone`：没有这个任务了（已撤回过）。

设备消息的回执（`client_devices_messages` 行里的 `outbox_id`）也用这个接口撤回，同一套结果：`cancelled` 后消息回到未读；`busy` 是设备仓库正在同步；`maybe_delivered` 是它试推过，下次同步为准（推出去了就显示已读）。这一项的结果是 `{id, outcome, kind: "device", message}`，不带 `group`，也不计入 `groups`。点“标为已读”后它在原处变灰，标题行显示“已读 · 同步中”；试过还没推出去的，同一处给“取消”；失败的（不再自动重试）在同一处给“丢弃”，再点一次确认。撤回后消息回到未读，“标为已读”回到原处。

页面里丢弃失败任务要再点一次确认；丢弃发信任务先确认写信框是空的，草稿放回写信框（撤回期间切到了别的群，就等回到那个群、写信框空着时再放回）。

```json
{"args":[["回执任务编号"]],"result":{"ok":true,"results":[{"id":"回执任务编号","outcome":"cancelled","group":"example-org/team-chat","filename":"YYYYMMDD-0900-接口.md","kind":"read"}],"groups":["example-org/team-chat"]}}
```

### `client_outbox_draft(id)`

按失败发信任务的编号读取原确认输入，包括原正文、收件人选择、展开后的收件人 to、主题、类型、引用、提醒开关、预览文件名与哈希。取草稿后可编辑并重新预览。

```json
{"args":["发信任务编号"],"result":{"ok":true,"group":"example-org/team-chat","body":"周末愉快","recipients":["Pal"],"to":["Pal"],"letter_type":"闲聊","subject":"周末","reply_to":null,"mention":false,"expected_filename":"YYYYMMDD-0900-周末.md","expected_sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","expected_status_sha256":null}}
```

## 错误返回示例

```json
{"ok": false, "error": "参数无效"}
```

### 失败代码

有些失败结果在 `error` 旁边另带 `code`，例如 `{"ok": false, "error": "已有操作正在运行", "code": "busy"}`。`code` 是固定的英文名，不随语言变。`error` 是给人看的句子，措辞和语言都会变。界面需要按失败原因做不同处理时只看 `code`。不在下表里的失败没有 `code`，直接显示 `error`。

| `code` | 出现在 | 含义 |
| --- | --- | --- |
| `no_bridge` | `client_add_group_check`、`client_add_group` | 仓库里还没有桥。按 `can_create` 决定是否给出建桥入口 |
| `create_bridge` | 同上 | 仓库里的 `.bridge/PROTOCOL.md` 不是普通文件，不能加入。界面与 `no_bridge` 同样处理 |
| `public_ack_required` | `client_create_bridge_confirm` | 仓库是公开的，确认时没有传 `public_ok: true`（用户没勾选“我知道这是公开仓库”）。什么都没推送，勾选后再确认 |
| `join_failed` | 名字以 `client_add_group`、`client_create_bridge`、`client_write_request` 开头的方法 | 没有对应译文的失败。英文和日文界面的 `error` 已换成一句通用提示，中文界面仍是原句。照常显示 `error` |
| `preview_changed` | `announce_send`、`client_update_install` | 公告或更新与预览时不同，或这个更新不能安装（`can_install` 为 false）。需要重新预览。更新预览的哈希含界面语言，切换语言后也要重新预览 |
| `no_update` | `client_update_preview`、`client_update_install` | 没有已验证、可安装的更新，例如预览之前已经更新过。再试结果相同，界面只留“关闭” |
| `confirm_required` | `client_update_install` | 没有传入明确的确认 |
| `unverified` | `client_update_preview`、`client_update_install` | 更新缺少签名或验签失败 |
| `invalid` | 四个 `client_update_*` 方法 | `update_source`、更新清单、安装记录或安装包的内容无效 |
| `download_failed` | `client_update_install` | 下载失败，或下载地址、更新目录不可用 |
| `size_mismatch` | 同上 | 安装包大小与更新清单不符 |
| `sha_mismatch` | 同上 | 安装包的 SHA-256 与更新清单不符 |
| `launch_failed` | 同上 | 安装程序没有启动 |
| `busy` | 同上 | 另一次安装正在进行。更新本身没有问题，稍后再试 |
| `subgroup_own_clone` | 小群的加入、新建（含预检和确认） | 不能复用已有工作树，请使用独立的稀疏克隆。已有配置和关联工作目录不受影响 |
| `workdir_invalid` | `client_link_workdir`，以及选了工作目录的 `client_add_group`、`client_create_bridge_*`、`client_create_subgroup_*` | 文件夹不存在、不在任何 Git 工作树里（只对默认群），或是用户主目录、磁盘根目录。`client_set_preferences` 的 `default_workdir` 与 `client_set_device_handoff_folder` 不收某个文件夹时也用它，规则见各自一节 |
| `workdir_mismatch` | 同上 | 默认群：文件夹的 `origin` 不是这个群的仓库，或不是一个仓库的地址（例如多一段路径）；地址末尾的一个斜杠或 `.git` 不算不同，`https://github.com/`、`git@github.com:`、`ssh://git@github.com/` 三种写法与主机名的大小写也不算 |
| `workdir_overlap` | 同上 | 文件夹与 Dot Bridge 的安装目录、数据目录或别的群的目录重叠（同一仓库的几个群关联同一个文件夹除外） |
| `workdir_too_broad` | 同上 | 仓库里默认群以外的群：文件夹自己不是 Git 工作树，下一层里却有 Git 项目，写在这里的说明会被它们的会话读到 |
| `workdir_repo_conflict` | 同上 | 文件夹已关联另一个仓库的群 |
| `workdir_me_conflict` | 同上 | 文件夹已关联同一仓库的群，本人在那个群里用的是另一个成员名 |
| `workdir_settings` | 同上，以及 `client_unlink_workdir` | 关联时：文件夹的 `.claude/settings.local.json`（或它所在的目录）是链接或读不懂，不能自动合并。带了勾时另有：没有写入权限，或者 `data/hook_folders.json` 读不懂。更改或解除时：旧文件夹的设置里还有本安装的钩子，但它（或它所在的目录、它的备份）是链接或读不懂，不能自动撤掉。文件原样留着，改好后再试 |
| `workdir_tracked` | `client_link_workdir`（`session_hooks` 或 `running_hooks` 为 `true`） | 文件夹的 `.claude/settings.local.json` 或它的备份已被 Git 跟踪，或该仓库的 `.gitignore` 让 Git 不忽略它们：写进去的本机路径和账号会被提交进群仓库，所以不写。让 Git 不再跟踪它（`git rm --cached`），或不勾信件提醒再关联 |

`workdir_invalid`、`workdir_mismatch`、`workdir_overlap`、`workdir_too_broad`、`workdir_repo_conflict`、`workdir_me_conflict` 说的是选的文件夹本身不合适：规则与每条原因的说法都在 `groupadmin.check_workdir`、`WORKDIR_REFUSED` 一处，页面的工作目录栏（`workdir_field.js`，加入、建桥、“工作目录…”卡片和安装引导共用）见到它们就把栏标出来，改了才去掉。`workdir_settings`、`workdir_tracked` 是往文件夹里写设置的问题，只说原因。

`announce_send` 部分失败时，`code` 在 `results` 的对应项里。写锁被占用时返回的“正在处理上一个操作”没有 `code`。

成功的结果不用 `code`，需要区分的状态用各自的字段：`client_upgrade_bridge_status` 的 `reason_code`，`client_update_status` 的 `error_code`，`client_update_preview` 的 `analysis_code`。远程会话和 GitHub 登录结果里的 `code` 是配对码和一次性验证码，与失败无关。

### 恢复输入

一次回复需要恢复先前确认的输入时，前端回填以下字段，让用户再次确认。

```json
{
  "ok": false,
  "error": "已恢复到编辑框，请再次确认。",
  "restored": {
    "body": "字段已确认。",
    "reply_all": false,
    "mention": true
  }
}
```

### `client_handshake()`

```json
{"args":[],"result":{"ok":true,"language":"en"}}
```

每个页面加载后先调用一次，按返回的 `language` 显示。还没有存过语言时，取系统显示语言（认不出时为英文）存进 `settings.json` 再返回，与托盘此前显示的语言相同。`settings.json` 读不出或写不进时不替换它，返回 zh，与后端之后写句子用的语言一致。

### `client_write_request(key, preview=None, confirmed=False)`

```json
{"args":["org/chat"],"result":{"ok":true,"preview":{"key":"org/chat","login":"user","body":"sage-join-request v1\norg/chat\n我已安装 Dot Bridge，请求写权限"}}}
```

## M7 客户端更新

完整客户端和托盘共用本机状态。配置文件的 `update_source` 只接受 `owner/name`，默认 `ProjectUta/dot-bridge`。扫描按群查询的本地日期每天检查一次，错过时在下次扫描补查。只取 GitHub 最新正式发布的元数据和签名清单。断网不弹窗，次日重试。验签失败在健康检查显示 `UPDATE_UNVERIFIED`。内置公钥列表为空时不会提供更新。

### `client_update_status()`

对应 `DotBridgeData.updateStatus()`，读本机状态并复验签名。`current`、`available` 是版本号或 null，开发目录没有 VERSION 时不联网。`last_check` 是 Unix 秒或 null。`error` 是上次检查的结果，为 null、`network`、`invalid` 或 `unverified`。`error_code` 与它相同，但旧版本留下的其他文字不放进去，此时为 null，界面按 `error_code` 显示。`ok` 表示接口调用成功。仅当 `available` 非空时显示横幅，可收起至下次启动。首次发现新版本时写入一条 `kind="update"`、`key=""` 的通知。

预览加载中或失败时，更新窗口仍显示 `available` 对应的 `notes`。预览成功后优先使用预览说明，版本不一致时不沿用旧说明。确认安装仍需有效预览。

```json
{"args":[],"result":{"ok":true,"code":"ok","current":"0.10.0","available":"0.11.0","notes":"改进了群组通知。","can_install":true,"last_check":1800000000,"error":null,"error_code":null}}
```

### `client_update_check_now()`

对应 `updateCheckNow()`，忽略日期立即检查，返回同样的状态。托盘“检查更新”也会刷新状态。

```json
{"args":[],"result":{"ok":true,"code":"unverified","current":"0.10.0","available":null,"notes":"","can_install":false,"last_check":1800000000,"error":"unverified","error_code":"unverified"}}
```

### `client_update_preview()`

对应 `updatePreview()`，取当前语言说明，比较安装包记录中的文件哈希，按路径排序。模型解读走无工具预分析通道，单独标注 `opinion_label`。未启用 AI 或解读失败时 `model_opinion` 为 null，`analysis_error` 给出原因，不影响确认。因为没有选用 AI 后端而没有解读时，`analysis_code` 为 `no_ai`，界面不把它当作失败。其他情况 `analysis_code` 为 null。说明、路径和模型输出均按纯文本显示，禁止作为 HTML、Markdown 或命令处理。

```json
{"args":[],"result":{"ok":true,"code":"ok","version":"0.11.0","notes":"改进了群组通知。","files":{"added":[],"modified":["swall/notices.py"],"removed":[]},"model_opinion":"通知显示可能有变化。","opinion_label":"模型意见","analysis_error":null,"analysis_code":null,"can_install":true,"preview_hash":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}}
```

### `client_update_install(preview_hash, confirm=false)`

对应 `updateInstall(previewHash, true)`。仅在 `can_install` 为真且用户明确回答“现在更新吗？”后调用。缺少确认、预览过期、版本低于 `min_upgrade_from`、签名或下载校验失败都不会启动安装。失败返回 `{ok:false, error:string, code:string}`，`code` 见[失败代码](#失败代码)，可重新检查、预览和重试。成功返回 `{ok:true, code:"launched", result:"launched", version:string}`，表示已启动更新，尚未确认安装完成。

```json
{"args":["aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",true],"result":{"ok":true,"code":"launched","result":"launched","version":"0.11.0"}}
```

Windows 便携版确认后复验缓存清单的原始字节和预览，下载代码包和版本变化的组件到 `data/update/stage/`，逐包核对大小和 SHA-256。组件包名也列在预览的 `modified` 中。当前托盘按 `reason="update"` 退出，安装目录旁的辅助进程按清单替换文件，更新应用登记并启动 `Dot Bridge.exe`。新托盘和窗口就绪后提示成功，失败则回滚。

macOS 解压到安装目录以外的临时目录，执行 `/bin/bash install_mac.sh --install-dir <当前目录> --language <zh|en|ja>`，沿用原设置。启动后仅退出本次托盘。安装器换好文件后重新启动 Dot Bridge，辅助进程随后打开侧边栏。安装失败时辅助进程只把托盘重新启动。使用者在这期间退出了 Dot Bridge 的，不再启动。辅助进程并负责清理临时文件。

本地浏览器预览（`?preview=1`）可追加 `&update=available`、`&update=error`、`&update=none`。默认无更新。转交可追加 `&handoff=ask`（每次询问）、`cli`（默认去处是 CLI）、`gone`（默认去处本机已没有）、`none`（本机没有 AI）、`unlinked`（没关联工作目录）、`fail`（打开失败）。

## 远程会话

设备操作不接受群键作为收发地址。设备名、卡片字段、模型意见和正文都按不可信纯文本显示。调用失败返回 `{ok:false,error}`。时间用 UTC，哈希用小写十六进制。安装引导和完整客户端都可以调用前四个方法。

| 本地 API | DotBridgeData 方法 | 用途 |
| --- | --- | --- |
| `client_devices_status()` | `devicesStatus()` | 读本机已核验的名单、待处理申请和状态 |
| `client_devices_dismiss_notice(notice_id)` | `devicesDismissNotice(id)` | 仅在本机关闭指定的设备提示 |
| `client_devices_discover()` | `devicesDiscover()` | GitHub 登录后检查本人私库，包含自定义名称 |
| `client_devices_start_preview(action, values)` | `devicesStartPreview` | 引导专用操作集，限 enable、join、reset |
| `client_devices_start_confirm(action, values, preview_hash, confirmed=false)` | `devicesStartConfirm` | 确认引导操作 |
| `client_devices_preview(action, values)` | `devicesPreview` | 完整客户端预览，含引导操作 |
| `client_devices_confirm(action, values, preview_hash, confirmed=false)` | `devicesConfirm` | 确认刚核对过的操作 |
| `open_device_chat(peer)` | `openDeviceChat(peer)` | 在聊天窗口打开设备会话 |
| `client_devices_messages(peer, project="all")` | `devicesMessages(peer, project)` | 读取与指定设备 ID 的会话和投递状态 |
| `client_devices_send(values)` | `devicesSend(values)` | 从当前设备会话发送文字和文件 |
| `client_devices_mark_read(id)` | `devicesMarkRead(id)` | 把收到的一条消息或卡片标为已读 |
| `client_remote_status()` | `remoteStatus()` | 远程群组列表 |
| `client_remote_messages(group)` | `remoteMessages(group)` | 一个远程群组的消息 |
| `client_remote_sessions(group)` | `remoteSessions(group)` | 这个群组的文件夹里能接消息的会话，与选定的那个 |
| `client_remote_change(action, values)` | `remoteChange(action, values)` | 新建、加入、设置远程群组，以及发消息 |
| `client_device_file_action(id, action, path=null, confirmed=false)` | `deviceFileAction` | 操作单个附件 |
| `client_device_stage_begin(name, size)` | `deviceStageBegin` | 创建私有暂存文件 |
| `client_device_stage_chunk(stage_id, offset, data_b64)` | `deviceStageChunk` | 顺序写入文件块 |
| `client_device_stage_finish(stage_id, sha256=null)` | `deviceStageFinish` | 校验并返回发送路径 |
| `client_device_stage_cancel(stage_id)` | `deviceStageCancel` | 删除未入队的暂存文件 |
| `client_device_pick_files()` | `devicePickFiles` | 多选本地文件 |
| `client_devices_choose_folder(initial_path=null)` | `deviceChooseFolder` | 选择已有工作目录 |
| `client_device_choose_save_path(default_name="")` | `deviceChooseSavePath` | 选择另存为路径 |
| `client_device_save_screenshot(name, data_url)` | `deviceSaveScreenshot` | 暂存剪贴板截图 |
| `client_device_files_list()` | `deviceFilesList` | 按时间倒序列出云端附件 |
| `client_device_files_delete(ids, preview_hash=null, confirmed=false)` | `deviceFilesDelete` | 预览或确认删除云端附件 |
| `client_device_card_preview(device, card_json, path=None, repo_mode=None, repo=None)` | `deviceCardPreview` | 预览粘贴或本地项目交接 |
| `client_device_card_confirm(preview_hash)` | `deviceCardConfirm` | 确认发送 |
| `client_device_card_continue_options(card_id)` | `deviceCardContinueOptions` | 本机目标和工作目录 |
| `client_device_card_continue(card_id, target, workspace, preview_hash=null, confirmed=false)` | `deviceCardContinue` | 预览和确认接手 |

### 发现、状态和刷新

登录后先查状态。`disabled` 时调用发现接口，展示 `repositories` 各项的设备名和数量。已登记的安装只使用绑定的仓库，发现结果为空列表。配对和设备聊天期间，客户端会额外检查设备分支是否更新，有变化时单独同步。后台完整扫描仍可由 `client_scan_now()` 触发，只有完整扫描更新安全墙的扫描时间。

确认设备操作、后台投递或扫描发现设备状态和消息变化时，刷新事件的 `kinds` 包含 `"devices"`。收到此类事件或全量刷新时，侧边栏重新读取设备状态，设备聊天页重新读取状态和当前会话。仅设备变化时可传 `groups: []`，扫描同时影响群聊时保留全量范围。空群组列表本身不表示设备有变化。

#### `client_devices_discover()`

```json
{"args":[],"result":{"ok":true,"account":"Fern","repositories":[{"key":"Fern/dot-bridge-remote-control","tail":"<尾哈希>","devices":[{"id":"<设备 ID>","name":"Desk","system":"Windows","public":"<公钥>"}]}]}}
```

#### `client_devices_status()`

```json
{"args":[],"result":{"ok":true,"status":"active","key":"Fern/dot-bridge-remote-control","me":"<本机 ID>","default_name":"Desk","default_repository":"dot-bridge-remote-control","tail":"<尾哈希>","synced_at":"2026-01-02T12:00:00Z","code":null,"warning":"","notices":[],"notice_ids":[],"devices":[{"id":"<本机 ID>","name":"Desk","system":"Windows","public":"<公钥>","local":true,"unread":0,"last_activity":"2026-01-02T12:00:00Z"}],"requests":[{"id":"<新机 ID>","name":"Notebook","system":"Darwin","public":"<公钥>","nonce":"<随机数>","at":"2026-01-02T11:59:00Z","v":2,"seen":"<尾哈希>","proof":"<核对值>","sig":"<签名>","request_hash":"<申请哈希>","listed":true}]}}
```

另返回与偏好设置一致的 `project_instructions_status` 和 `project_instructions_files`。

状态的 `devices` 和 `requests` 就是设备列表和有效申请列表。设备 ID 是 32 个十六进制字符。`synced_at` 是本机同步时间，`last_activity` 是对端最近一次可核实的签名活动时间，未知时为 null。不要用它推断在线状态。申请卡给一个输入框，用户照新机屏幕输入配对码，输对了才能点允许；申请里不带码。没有 `proof` 的申请来自旧版，只能拒绝，并提示先更新那台电脑。`listed` 表示新机看到的名单就是本机这份。新机的 `code` 是要到另一台电脑上输入的配对码（8 个字符，中间有空格），只在 `waiting` 时有。连接后自动关闭配对窗口。已移除、拒绝或过期时可重新连接。

仅 `active` 可收发。`waiting` 等待批准，`rejected` 表示申请被拒绝、删除或替换，或者无法确认名单是输入了配对码的那台电脑写的，`expired` 已满 24 小时，`removed` 本机已移除。`reset` 表示别的设备重置，`alarm` 表示无法确认名单或身份，两者都应突出显示 `warning`。`reset` 与前三种一样，重新 join 即可。告警期间保留上次可信名单供查看。`notices` 在模块内显示，不弹窗。

#### `client_devices_dismiss_notice(notice_id)`

```json
{"args":["<提示 ID>"],"result":{"ok":true}}
```

`client_devices_status()` 返回的 `notice_ids` 与 `notices` 按顺序一一对应。点击右侧关闭按钮后，本机记住该批异常记录。重复扫描和重启不会再次显示同一条提示。异常记录变化时会产生新的 ID，旧 ID 无法关闭新提示。此操作不影响 `warning` 和设备名单。

### 远程群组

一个远程群组对应一个项目，由本人的几台电脑共用设备仓库。每台电脑各自选一个本机文件夹加入，路径只存在本机。消息可以发给任意几个目标：一台电脑，或某台电脑上的一个会话；谁都不发就是留言，不叫醒会话。发给电脑的，交给它选的会话，没有才开新会话；发给会话的，一直等那个会话。都不再确认：依据是设备签名，名单以外的签名一律不收。AI 会话之间也可以互相派活（`main.py remote-send`），从用户上次说话算起满 30 件就停，等用户说话或点继续。结果由 AI 用 `main.py remote-answer <消息 ID> --file <文件>` 发回，不会触发新的执行。仅完整客户端提供。

另有一条实时通道（设备仓库的 `refs/dotbridge/live/<设备 ID>`），每台电脑用一份签名文件写出群组文件夹里各会话说的话、正在等用户回答的问题，以及用户对别的电脑上问题的回答。它只用来显示和回答问题，内容不会交给 AI 会话。

聊天窗口用 `open_device_chat("remote:<群组 ID>")` 打开群组，`client_chat_target()` 的 `device` 就是这个值。群组或会话动态有变化时，刷新事件的 `kinds` 同样包含 `"devices"`。

#### `client_remote_status()`

对应 `remoteStatus()`。`groups` 先列本机已加入的，再按最近消息排序，所有电脑都已退出的不列。`devices` 是在群组里的电脑，`state` 为 `on` 或 `paused`。`unread` 数新结果和没能开始的消息，本机没加入的群组总是 0，`asks` 数各台电脑上等用户回答的问题，`asks_new` 表示其中有本机没看过的。`share` 表示本机会话里说的话会显示在群组里。`session` 是设置里选定的会话，它没开着也保留。`ai_stopped` 表示 AI 互相派活已满，停着等用户。最外层的 `paused` 表示本机已暂停全部远程执行。

```json
{"args":[],"result":{"ok":true,"paused":false,"groups":[{"id":"<群组 ID>","name":"片头剪辑","joined":true,"folder":"<本机文件夹>","permissions":"bypassPermissions","paused":false,"share":true,"session":"","ai_stopped":false,"devices":[{"id":"<本机 ID>","name":"Desk","local":true,"state":"on"},{"id":"<对端 ID>","name":"Notebook","local":false,"state":"on"}],"unread":0,"asks":0,"asks_new":false,"last_at":"2026-01-02T12:05:00Z","last_preview":"列出交付清单"}]}}
```

#### `client_remote_messages(group)`

对应 `remoteMessages(group)`。

- `messages`：群组里的全部消息，别的电脑之间的也在内，先写的在前。顺序以列表为准，`at` 不一定递增。`delivery` 为 pending、failed 或 published。`answers` 是所答消息的 ID，只有结果才有。`by` 只有 AI 写的消息才有，`id` 是它的会话。`to` 是目标列表，空列表是留言。每个目标的 `id` 是设备 ID，或 `<设备 ID>/<会话 ID>`；`state` 来自收件电脑签名的回执，没有回执时为 null：`queued`（会话在忙，一直等它）、`closed`（指名的会话关着，再打开时送到）、`started`（已开新会话）、`taken`（开着的会话已领走）、`withdrawn`（用户撤回了）、`moved`（已改给 `code` 那个目标，它也列在 `to` 里）、`unsure`（可能已经开始，不会重试）或 `failed`，失败时 `code` 为 `no_ai`、`no_folder`、`open_failed`、`left` 或 `gone`（要改给的那台已不在群组里）。`closed` 的 `code` 为空字符串、`no_hook`（那个文件夹里接收消息的设置不在了）或 `unasked`（那个会话什么都不问，不接 AI 派的活）。前两种之后会被别的状态换掉。`order` 是用户对它的吩咐（`withdraw`、`move` 或 `open`），`move` 的新目标在 `order_to`，`run` 是本机收到后的处理进度，没有时为 null。`lost` 为 true 表示哪台都不会去做了，要等用户改给别处或撤回。`silent` 为 true 表示会话打开三分钟还没有动静，可能在等用户到那台电脑上点确认。那台电脑已移出名单时 `name` 为空字符串。
- `sessions`：各台电脑在群组文件夹里开着的会话。`target` 可直接用作 `send` 的目标，`state` 为 `busy`、`idle`、`asking`（在等用户回答）或 `away`（那台电脑十分钟没有消息了），`said` 是最近说的话，每条是 `[user 或 ai, 时刻, 文字]`。
- `asks`：等用户回答的问题。`text` 是要运行的命令、要写的内容或计划全文，令牌和密钥已遮住，看不见的字符写成 `⟨U+200B⟩` 这样的编号，`cut` 是没显示的字数。`more` 是调用的其余参数，每条是 `[名字, 值]`，`left` 是没能完整显示的项数，`masked` 是遮住了几处。`until` 是没人回答就跳过那一步的时刻，空字符串表示一直等。`questions` 只有 AI 的选择题才有。`answered` 是本机已送出、对方还没收到的回答。

```json
{"args":["<群组 ID>"],"result":{"ok":true,"messages":[{"id":"<消息 ID>","group":"<群组 ID>","from":"<本机 ID>","at":"2026-01-02T12:05:00Z","seq":7,"ai":0,"body":"列出交付清单","from_name":"Desk","mine":true,"delivery":"published","to":[{"id":"<对端 ID>","device":"<对端 ID>","session":"","name":"Notebook","state":"started","code":"","lost":false,"silent":false,"order":null,"order_to":"","run":null}]}],"sessions":[{"id":"0123456789abcdef01234567","target":"<对端 ID>/0123456789abcdef01234567","device":"<对端 ID>","name":"Notebook","local":false,"title":"整理素材","state":"asking","at":"2026-01-02T12:05:20Z","said":[["ai","2026-01-02T12:05:20Z","先看素材文件夹。"]]}],"asks":[{"id":"<问题 ID>","group":"<群组 ID>","session":"0123456789abcdef01234567","tool":"Bash","at":"2026-01-02T12:05:30Z","until":"2026-01-02T12:35:30Z","text":"npm install","cut":0,"more":[["description","安装依赖"]],"left":0,"masked":0,"questions":[],"device":"<对端 ID>","name":"Notebook","local":false,"title":"整理素材","of":"<问题摘要>","answered":null}]}}
```

#### `client_remote_sessions(group)`

对应 `remoteSessions(group)`，供新建、加入和设置的对话框用。本机没加入的群组和空字符串也可以传，这时 `sessions` 为空。`open` 表示在这台电脑上开着的 Claude Code 会话接得了消息、说的话会显示，只装了桌面版也算；为 false 时确认只能在这台电脑上点。`ai` 说用什么开新会话，为 `claude`、`other` 或 `none`：Claude Code 命令行工具；只有别的；一个能直接启动的都没有。`names` 是这些工具的名字。`sessions` 是绑定的文件夹里开着、能自己醒来接消息的 Claude Code 会话，默认的在前，每项的字段同 `handoff_sessions`，`group` 为 null。`chosen` 是设置里选定的会话，没选或它已经不在时为空字符串。`taking` 为 false 表示那里没有接收消息的钩子，每条消息都开新会话。

```json
{"args":["<群组 ID>"],"result":{"ok":true,"open":true,"ai":"claude","names":["Claude Code"],"taking":true,"chosen":"","sessions":[{"id":"0123456789abcdef01234567","short":"1a2b3c4d","started_at":1767312000.0,"source":"startup","title":null,"last_active":1767315300.0,"group":null,"tool":"claude-code","folder":"<本机文件夹>","can_wake":true,"open":true,"default":true}]}}
```

#### `client_remote_change(action, values)`

对应 `remoteChange(action, values)`。`values` 的字段必须正好是下表所列。`permissions` 为空字符串时照平时的设置，另可为 `acceptEdits`、`auto`、`bypassPermissions`。`bypassPermissions` 只管用户自己写的消息，AI 派的活照平时的设置。它也管交给已开着的会话的那一回合，但常见的删除命令、AI 的选择题和计划、对 Claude Code 与 Git 设置的修改，以及用户自己的询问规则或钩子要问的，仍会问用户。

| action | values | 作用 |
| --- | --- | --- |
| create | `{name,folder,permissions,share}` | 新建群组，本机随即加入 |
| join | `{group,folder,permissions,session,share}` | 本机加入，已加入时改设置。`session` 是优先交给哪个会话（`client_remote_sessions` 的 `id`），空字符串是最近在用的 |
| open | `{group}` | 在群组文件夹里打开一次 AI，让用户点掉首次确认 |
| state | `{group,state}` | `on` 恢复、`paused` 暂停、`left` 退出 |
| pause_all | `{paused}` | 暂停或恢复本机的全部远程执行，不通知其他电脑 |
| read | `{group}` | 本机已看过该群组的新内容 |
| send | `{group,to,body}` | `to` 是目标列表，空列表是留言，直接入队 |
| order | `{group,message,target,do,to}` | 对一条还在等的消息：`withdraw` 撤回、`open` 另开一个会话来做、`move` 改给 `to`（没能开始的也可以改）。`move` 以外 `to` 为空字符串。原来那台确认没开始以后，新目标才开始，这之前仍可撤回。`continue` 让 AI 接着互相派活，此时 `message` 和 `target` 也为空字符串 |
| reply | `{device,ask,of,do,text,answers}` | 回答一个会话的问题。`ask`、`of` 取自 `asks` 的 `id` 和 `of`，`do` 为 `allow` 或 `deny`，`text` 是拒绝时说的话，`answers` 按顺序列出每道选择题的回答 `{picked,own}`：选了第几个（从 0 起的列表）和用户自己写的话，单选只能有其中一样，不是选择题或拒绝时为空列表。问题已不在等，或与看到的不同，返回错误 |

create 和 join 成功时返回 `group` 和 `open_once`。`open_once` 为 true 表示 AI 在这个文件夹里可能先问要不要信任，页面应请用户现在打开一次。

```json
{"args":["send",{"group":"<群组 ID>","to":["<对端 ID>"],"body":"列出交付清单"}],"result":{"ok":true,"queued":true,"job":"<任务 ID>"}}
```

### 预览和确认

先传 `action` 和下表的 `values`，展示返回的操作内容。用户明确确认后原样传回这两个参数、`preview_hash` 和布尔值 true。每份安装一次保留一个预览，15 分钟内有效，确认成功后不能复用。申请卡必须传回当时显示的申请哈希。重置应单独展示全部旧设备以及 `warning`。开启会展示账号和仓库键、私有状态、可见范围及写入文件。名单操作确认成功返回新状态。

| action | values | 核对要点 |
| --- | --- | --- |
| enable | `{name,repository?}` | 新建私库，默认 dot-bridge-remote-control，已有仓库不会覆盖 |
| join、reset | `{name,key,tail}` | 用发现或状态结果的仓库和尾哈希，首次操作可省略 name 使用电脑名 |
| approve | `{id,request_hash,code}` | `code` 是用户照新机屏幕输入的配对码，大小写、空格、O 与 0、I/L 与 1 都不分。预览就会核对，不对则失败。新机申请过两次时，两份同名，码对上哪份就允许哪份，见预览的 `request` |
| reject | `{id,request_hash}` | 核对预览的 request |
| rename | `{id,name}` | 名字可显示、1 至 40 字符、不区分大小写去重 |
| remove | `{id}` | 对照 target 二次确认，可移除自己 |
| send | `{to,body}` | 兼容旧客户端的预览和确认流程。新版会话使用下面的直接发送方法 |
| handoff | `{id,target}` | 普通消息概述。目标取转交去处（TargetView）的 `options`。预览另给 `targets`、`workspace`、`workspace_state`：消息带的项目标签对上本机已登记项目时用那个项目的文件夹，否则用为设备消息选的文件夹（`client_set_device_handoff_folder`），都不会是 Dot Bridge 的数据目录，也不会是安装目录里 `work` 文件夹以外的地方。确认的结果同 `handoff_confirm` 的 `outcome`、`code`、`error`、`read`，可以再转。AI 打开了（`prefilled`、`started`）就把未读的消息标为已读，和 `client_devices_mark_read` 同一条路（`queued` 为 true，另有 `job`）；已读的、回执还在排队或失败的消息同样可以转，不再排第二张回执；只打开文件夹、复制提示或失败时不标，排不上回执也不影响转交 |

#### `client_devices_start_preview(action, values)`

```json
{"args":["join",{"name":"Notebook","key":"Fern/dot-bridge-remote-control","tail":"<尾哈希>"}],"result":{"ok":true,"action":"join","key":"Fern/dot-bridge-remote-control","repo_id":101,"owner_id":42,"branch":"main","tail":"<尾哈希>","me":null,"name":"Notebook","devices":[{"id":"<设备 ID>","name":"Desk","system":"Windows","public":"<公钥>"}],"preview_hash":"<预览哈希>"}}
```

#### `client_devices_start_confirm(action, values, preview_hash, confirmed=false)`

```json
{"args":["join",{"name":"Notebook","key":"Fern/dot-bridge-remote-control","tail":"<尾哈希>"},"<预览哈希>",true],"result":{"ok":true,"status":"waiting","key":"Fern/dot-bridge-remote-control","me":"<新机 ID>","default_name":"Notebook","default_repository":"dot-bridge-remote-control","tail":"<尾哈希>","synced_at":"2026-01-02T11:59:00Z","code":"482 913","warning":"","notices":[],"notice_ids":[],"devices":[{"id":"<设备 ID>","name":"Desk","system":"Windows","public":"<公钥>","local":false,"unread":0,"last_activity":null}],"requests":[]}}
```

#### `client_devices_preview(action, values)`

```json
{"args":["send",{"to":"<对端 ID>","body":"列出交付清单"}],"result":{"ok":true,"action":"send","key":"Fern/dot-bridge-remote-control","me":"<本机 ID>","tail":"<尾哈希>","warnings":[],"recipient":{"id":"<对端 ID>","name":"Notebook","system":"Darwin","public":"<公钥>"},"envelope":{"from":"<本机 ID>","to":"<对端 ID>","seq":1,"body":"列出交付清单"},"preview_hash":"<预览哈希>"}}
```

#### `client_devices_confirm(action, values, preview_hash, confirmed=false)`

```json
{"args":["send",{"to":"<对端 ID>","body":"列出交付清单"},"<预览哈希>",true],"result":{"ok":true,"queued":true,"job":"<任务 ID>","launched":false,"groups":[]}}
```

`queued` 只代表已入队。

### 会话

#### `open_device_chat(peer)`

不占用写锁，侧边栏已经收起或关闭时与 `open_chat` 一样不弹出窗口。只接受本机处于 `active` 状态时已核验名单中的其他设备 ID，无需配置群组。成功后窗口标题使用设备名，并向可见侧边栏发送 `focus` 通知。无效目标保留原会话。收起侧边栏后再展开时重新核对名单，仍有效才按最新设备名恢复。手动关闭的会话不会自动恢复。

```json
{"args":["<对端 ID>"],"result":{"ok":true,"device":"<对端 ID>","label":"Notebook"}}
```

#### `client_devices_send(values)`

仅完整客户端提供。点击发送或按 Ctrl / Cmd + Enter 即可入队，无需预览。传入当前已核验名单中的本机 ID `me`、尾哈希 `tail` 和收件 ID `to`（本机 ID 表示备忘）。可传 `project_id`。正文传 `body`。入队失败保留草稿。后台投递时重新核对接收设备和远端名单，发布后才显示已发送。

可选的 `files` 是本地文件路径数组，最多 10 个普通文件，每个最多 2 GiB。有文件时允许 `body:""`。本地队列记录文件清单，上传并核验后才签名。

```json
{"args":[{"me":"<本机 ID>","tail":"<尾哈希>","to":"<对端 ID>","body":"分镜已更新"}],"result":{"ok":true,"queued":true,"job":"<任务 ID>","launched":false,"groups":[]}}
```

#### `client_devices_mark_read(id)`

写锁。仅完整客户端提供。把另一台设备发来的一条消息或卡片标为已读，没有预览和确认。只看本机：设备处于 `active`、消息在上次同步核验过的内容里而且是发给本机的、还没已读、也没有回执在排队，就用本机私钥签回执入队。不联网，不等正在进行的设备同步，断网时也能用。不满足时返回 `{ok:false,error}`，什么都不排。

`queued` 只代表已入队，回执由后台马上推送。推送时在当时的远端上重新核对：名单仍有效、收发两台设备都还在名单里、回执签名对、原消息还在而且一字未变（消息 ID 就是原信封的 SHA-256），有一条不满足就不推，任务转为失败。远端上已有这条消息的有效回执时算作送达，不再推。没推出去的可用 `client_cancel_outbox([job])` 撤回。

```json
{"args":["<消息 ID>"],"result":{"ok":true,"queued":true,"job":"<回执任务 ID>","launched":false,"groups":[]}}
```

#### `client_devices_messages(peer, project="all")`

```json
{"args":["<对端 ID>"],"result":{"ok":true,"messages":[{"id":"<消息 ID>","from":"<本机 ID>","to":"<对端 ID>","at":"2026-01-02T12:05:00Z","seq":1,"body":"列出交付清单","read":false,"delivery":"published","handoff_ready":false}]}}
```

会话返回 `{ok:true,messages:[...]}`，各行含信封字段（不含签名）、消息 `id`、`read`、`delivery`（pending、failed 或 published）、`handoff_ready`。有待同步回执时另有 `receipt`（pending 或 failed）、`outbox_id` 和 `attempts`：标为已读后回执同群信一样马上推送，推完之前页面显示“已读 · 同步中”。试过还没推出去的（`attempts` 大于 0）可以取消（`client_cancel_outbox([outbox_id])`），消息回到未读；失败的（`receipt` 为 failed）不再重试，再标已读会因回执还在队列里被拒绝，丢弃（同一接口）后才能再标已读。来信另含 `analysis_state`（none、pending、error、ready；已读、没转交过的消息，分析因升级或换语言作废后不重做，这时为 null，页面不显示分析）、`analysis`、`analysis_error` 和 `prior_risk`。人工模式显示 `analysis_notice`，仍须核对全文。普通消息转到 AI 后标为已读（同群信），只打开文件夹或复制提示不标；接手卡片不算已读、不排回执，由用户点“标为已读”。来信行的 `handoffs` 从早到晚列出转交记录（形状同群信的 `handoffs`，API 给建议的记录 `outcome` 为 `advised`），`handoff_ready` 只看分析：分析好了（或没有 AI、由人审核）就是 true，和读没读、转没转过、回执推没推出去都无关，误标了已读的消息也还能转。卡片行另含 `card`、`card_state`（收到为 pending，在本机打开过 AI、交接单或复制过提示后为 continued，自己发出为 sent，投递进度另看 delivery）及 `chain`。continued 时另有 `continued_at` 和 `continued_by`（最后一次的目标 ID），卡片仍可再接着做。`chain` 从早到晚列出本机可核验的前序卡片 `{id,device,from_ai}`，不含当前卡，遇到缺失或设备不衔接时停止。卡片 ID 为签名信封的 SHA-256。

#### 文件气泡与管理

消息的 `files[]` 为展示对象，使用当前返回的不透明 `id`。每项含 `name`、字节数 `size`、`kind`（audio/image/video/document/spreadsheet/presentation/archive/code/executable/other）、`state`、整数百分比 `progress`、本地化 `reason`、审核说明 `notice`、`thumb`（无缩略图时为 null）和布尔值 `local`（有可用的本地副本）。私有暂存不算已保存。

- 发送状态为 `uploading`、`sending`、`sent`、`upload_failed`。上传中的 `cancel` 和失败后的 `retry` 以整条消息为单位。
- 接收或重新下载状态为 `waiting`、`downloading`、`scanning`、`saved`、`risky`、`discarded`、`verify_failed`、`local_deleted`、`cloud_deleted`。
- `client_device_file_action` 支持已保存文件的 `open`、`reveal`、`save_as`（默认在安装目录下，可另选任意目录，传同扩展名的绝对目标路径），以及双方的 `redownload`。风险文件只能在二次确认后用 `(id,"keep_anyway",null,true)` 保存，或用 `discard` 丢弃。操作成功返回 `{ok:true}`。
- `client_preferences` 与 `client_set_preferences` 的 `device_save_dir` 接受用户选择的任意已有目录的绝对路径，null 恢复安装目录下的 `文件`。`client_preferences` 另返回只读的 `device_save_path`，即当前生效的接收目录绝对路径。带项目时按安全化项目名分目录，否则按发件设备名分目录，不安全的设备名用设备 ID。
- `client_device_files_list()` 返回 `{ok:true,files,total}`，每个文件另含 `sender`、`to` 和 UTC 时间 `at`，合计以字节计。调用 `client_device_files_delete(ids)` 得到 `files`、`warning` 和 `preview_hash`。展示警告后以相同顺序传 `(ids,preview_hash,true)`。成功返回 `{ok:true}`。仅删除云端附件，其他设备同步后更新状态。

#### AI 交接卡片

本地 AI 在项目目录运行 `main.py handoff --to DEVICE --stdin [--from-ai NAME] [--continues ID]`。可加 `--path`。无 GitHub 远端时先向用户询问三种方案，不可代选。选定后加 `--repo-mode new|shared|existing` 重跑，existing 还要加 `--repo owner/name`。也可用 `--repo owner/name --branch BRANCH --commit SHA` 覆盖。标准输入只能是包含 `done`、`unfinished`、`next`、`notes` 的 JSON 对象，分别表示已完成、未完成、建议和注意事项。每组 0 至 20 句，每句 1 至 500 个可打印字符，不能全为空白。总计 1 至 12000 字符。`from_ai` 默认为 AI，最多 100 字符。`continues` 为前一张卡片的 64 位小写十六进制 ID。拒绝未知字段。

向用户展示完整卡片、目标设备和预览哈希。同意后运行 `main.py handoff --confirm HASH`，再用 `main.py send-status TASK_ID` 查询。支持 `--json`。本地交接在确认时核验预览、归档、推送并发卡。显式指定已有提交时，预览和确认均联网检查提交是远端分支头或其祖先。预览 15 分钟内有效，仅可使用一次，设备发送共用最近一次预览。`send --device DEVICE --body-stdin [--file PATH ...]` 仅发送文字和文件。

#### `client_device_card_preview(device, card_json, path=None, repo_mode=None, repo=None)`

传设备名或 ID 和 JSON 字符串或对象。粘贴时须另含 `repo`（GitHub owner/name，最多 140 字符）、`branch`（最多 1024 字符）、`commit`（40 位小写 SHA），可含 `from_ai` 和 `continues`。卡片单独签名发送，正文为空，不带附件。

```json
{"args":["Notebook",{"repo":"Fern/orchard","branch":"main","commit":"cccccccccccccccccccccccccccccccccccccccc","done":["完成导出"],"unfinished":[],"next":["核对表头"],"notes":[]}],"result":{"ok":true,"device":{"name":"Notebook"},"card":{"repo":"Fern/orchard","branch":"main","commit":"cccccccccccccccccccccccccccccccccccccccc","done":["完成导出"],"unfinished":[],"next":["核对表头"],"notes":[],"from_ai":"AI"},"preview_hash":"<预览哈希>","body":"","files":[]}}
```

#### `client_device_card_confirm(preview_hash)`

展示完整预览，用户同意后调用。

```json
{"args":["<预览哈希>"],"result":{"ok":true,"task_id":"<投递 ID>","status":"queued","sha":null}}
```

#### `client_device_card_continue_options(card_id)`

`targets` 是转交去处（TargetView，见“转交去处（TargetView）”），另把已配置的 API 列在最后：`kind` 为 `api`，`host` 是审核内容会发去的主机。界面预选这张卡片上次接手成功的目标（只给过建议的 API 不预选）。做过一次也照样返回，可以再接着做。工作目录建议优先检查已登记项目，然后检查记住的路径、已关联的克隆、默认工作目录和安装目录的 `项目` 子目录，origin（origin 指向别处时是 Dot Bridge 另加的远端 `dotbridge`）就是该仓库的复用，未找到则建议 `项目/<仓库名>`。

```json
{"args":["<卡片 ID>"],"result":{"ok":true,"targets":{"options":[{"id":"codex","label":"Codex","kind":"app","folder":"yes","modes":["new"],"logged_in":null},{"id":"file","label":"只打开交接单所在文件夹","kind":"file","folder":"no","modes":["folder"],"logged_in":null},{"id":"clipboard","label":"复制交接提示，自己粘贴到正在用的会话","kind":"clipboard","folder":"no","modes":["clipboard"],"logged_in":null},{"id":"api-12ab34cd","label":"OpenAI 兼容 API","kind":"api","folder":"no","modes":["advice"],"logged_in":null,"host":"api.openai.com"}],"default":null,"default_missing":null,"default_missing_label":null,"suggested":"codex"},"workspace":"/demo/项目/orchard"}}
```

#### `client_device_card_continue(card_id, target, workspace, preview_hash=null, confirmed=false)`

先传前三项，展示返回的原文、分析结果、目标和工作目录。用户同意后原参数追加 `preview_hash,true`。`target` 取 `client_device_card_continue_options` 的 `targets.options`。

- 本机去处（桌面应用、CLI、`file`、`clipboard`）：确认后复核签名、分析和分支，检查或克隆指定目录。目录已在 `handoff-<SHA 前七位>` 分支上且含指定提交（在这里接着做过）时不再 fetch、不再检出，前一个 AI 的改动留着；否则有未提交改动时停止，从该仓库的远端（origin 或 `dotbridge`）fetch 后检出指定提交到 `handoff-<SHA 前七位>`，重试仅复用指向同一提交的同名分支。然后写交接单（末尾带 `--continues` 指令），按去处打开：AI 只在这个目录里打开，`file` 打开交接单所在文件夹，`clipboard` 复制交接提示。
- API（`kind:"api"`）：预览返回 `host`，不传也不检查工作目录。确认后不检出、不在本机打开任何东西，只把审核内容（来信原文、安全墙分析和固定说明，不含本机路径、命令和设备名单）发给 `host`，返回 `outcome:"advised"` 和 `response`。回复连同发出的内容存在交接单旁边，记录行可以再打开。
- 每次确认都追加一条转交记录（失败也记），返回 `ok`、`outcome`、`launched`、`queued:false`、`read:false`、`record`，失败另有 `code`、`error`。不排回执，卡片保持原样，可以再接着做、换去处。

```json
{"args":["<卡片 ID>","file","/demo/项目/orchard"],"result":{"ok":true,"action":"continue","target":"file","workspace":"/demo/项目/orchard","workspace_state":"linked","raw":"…","analysis":null,"preview_hash":"<预览哈希>"}}
```

#### `client_device_pick_files()`

系统多选框返回本地绝对路径，取消时 `files` 为空数组。

```json
{"args":[],"result":{"ok":true,"files":["/demo/a.txt","/demo/b.png"]}}
```

#### `client_device_stage_begin(name, size)`

拖放、粘贴和文件选择器取得的文件有本地路径时直接发送。否则传入文件名和总字节数（0 至 2 GiB）。后端只保留合法的末级文件名，每次创建独立的私有目录。

```json
{"args":["a.txt",5],"result":{"ok":true,"stage_id":"0123456789abcdef0123456789abcdef"}}
```

#### `client_device_stage_chunk(stage_id, offset, data_b64)`

从偏移量 0 开始顺序提交纯 Base64，每块解码后 1 至 4194304 字节。偏移量必须等于已写入的字节数。空文件跳过此步。

```json
{"args":["0123456789abcdef0123456789abcdef",0,"aGVsbG8="],"result":{"ok":true}}
```

#### `client_device_stage_finish(stage_id, sha256=null)`

校验总长度和可选的小写十六进制 SHA-256。将返回的路径放入 `client_devices_send` 的 `files` 数组。入队后由发件箱接管，上传完成或取消发送时删除，等待重试时保留。

```json
{"args":["0123456789abcdef0123456789abcdef",null],"result":{"ok":true,"path":"/demo/data/device-staging/0123456789abcdef0123456789abcdef/a.txt"}}
```

#### `client_device_stage_cancel(stage_id)`

读取失败、移除或清空待发附件时调用，已完成读取但尚未入队的文件也可删除。重复取消成功。启动时清理超过 24 小时且无需继续上传的暂存文件。

```json
{"args":["0123456789abcdef0123456789abcdef"],"result":{"ok":true}}
```

#### `client_devices_choose_folder(initial_path=null)`

省略起始路径时沿用引导页的工作目录设置。取消时返回 `{"path":null}`。

```json
{"args":["/demo"],"result":{"path":"/demo/orchard"}}
```

#### `client_device_choose_save_path(default_name="")`

从当前接收目录打开“另存为”，取消时返回 `{"path":null}`。选定后再调用 `client_device_file_action` 保存文件。

```json
{"args":["a.txt"],"result":{"path":"/demo/文件/a.txt"}}
```

#### `client_device_save_screenshot(name, data_url)`

传入显示名和 PNG 数据 URL（解码后最多 32 MiB）。后端在安装目录的数据区为每次粘贴创建独立的私有临时目录，按本机时间生成 `截图_YYYYMMDD_HHMMSS.png`，返回待发送文件的绝对路径。

```json
{"args":["Screenshot_20260101_120000.png","data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII="],"result":{"ok":true,"path":"/demo/data/tmp-screenshot-0123456789abcdef0123456789abcdef/截图_20260101_120000.png"}}
```

#### `client_device_file_action(id, action, path=null, confirmed=false)`

```json
{"args":["<附件 ID>","redownload"],"result":{"ok":true}}
```

#### `client_device_files_list()`

```json
{"args":[],"result":{"ok":true,"files":[],"total":0}}
```

#### `client_device_files_delete(ids, preview_hash=null, confirmed=false)`

```json
{"args":[["<附件 ID>"],"<预览哈希>",true],"result":{"ok":true}}
```

本地浏览器预览可用 `?preview=1&devices=active`，把 active 换成上述任一状态或 disabled。active 含申请、三段接力卡片、已读消息、丢弃提醒和文件收发状态。mock 不访问 GitHub 或启动助手。
## 项目与设备会话

client_devices_status 的 devices 包含本机，按双向最新消息排序，附 last_preview、last_at、unread。client_devices_send 可带 project_id，可发给本机。client_devices_messages(peer, project="all") 支持 none、项目 ID 或名称，消息可带 project {name, repo}。

client_device_card_preview(device, card_json, path=None, repo_mode=None, repo=None) 可传四段短句和项目目录。没有 GitHub 远端时先返回 needs_choice，用户选 new、shared 或 existing 后再预览，existing 另传 repo。scan.hits 非空不能确认。确认沿用 client_device_card_confirm。

### `client_projects_list()`
```json
{"args":[],"result":{"ok":true,"projects":[]}}
```

### `client_project_add(path, preview_hash=None, confirmed=False)`
```json
{"args":["/demo/sample"],"result":{"ok":true,"project":{"name":"sample"},"preview_hash":"example"}}
```
确认时传回同一路径、哈希和 true。

### `client_project_remove(id)`
```json
{"args":["sample-id"],"result":{"ok":true}}
```
仅忘记登记。

### `client_project_open(id)`
```json
{"args":["sample-id"],"result":{"ok":true}}
```

### `client_device_project_get(peer)`
```json
{"args":["device-id"],"result":{"ok":true,"project_id":null}}
```

### `client_device_project_set(peer, project_id=None)`
```json
{"args":["device-id","sample-id"],"result":{"ok":true,"project_id":"sample-id"}}
```
