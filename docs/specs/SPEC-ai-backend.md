# 安全墙：可切换的 AI 后端（Claude / Codex / Antigravity）

状态：已实现。
分工：后端与文档交给 Codex（第 2、4、5 节），前端交给 Antigravity（第 3 节）。接口在第 3.1 节冻结，两边可以同时开工。

## 0. 目标

成员用的 AI 不一样。安全墙里调用 AI 的只有两处：

1. **只读分析**：分析来信和文件改动，见 `analyze.run_analysis`，`changes.py` 也调用它。
2. **交接**：生成交接单，按设置打开桌面应用、终端里的 CLI 或交接单所在文件夹，见 `handoff.open_handoff`。

审核窗口的设置里分别选分析后端和交接去处。分析可用 `claude`、`codex` 或 `agy`（Antigravity CLI），交接去处见第 2.5 节。git 检查、解析信件、发信这些流程都不改。

不在本次范围内：给 Codex 或 agy 写 SessionStart 类 hook 的安装脚本（第 5 节只写文档）。

## 1. 本机实测事实（2026-12-06，Windows）

| | 版本 | 位置 | 无头调用 | 结构化输出 | 关闭工具 |
|---|---|---|---|---|---|
| Claude | — | `%USERPROFILE%\.local\bin\claude.exe`（原生 exe） | `-p` | `--json-schema`，从 `structured_output` 取结果 | `--tools=` |
| Codex | codex-cli 0.172.0 | `%APPDATA%\npm\codex.cmd`（npm 包装脚本） | `codex exec`（不带提示词参数时从 stdin 读） | `--output-schema <文件>`，`-o <文件>` 写出最后一条消息 | `--sandbox read-only`；另有 `--ephemeral`、`--skip-git-repo-check`、`--json`（输出事件流） |
| Antigravity | agy 1.5.25 | `%LOCALAPPDATA%\agy\bin\agy.exe`（原生 exe，官方安装脚本） | `-p`；**text 模式不读 stdin**（实测）；stdin 输入须用 `--input-format stream-json --output-format stream-json`，且提示词写成空的 `-p=` 放在最后（否则报错退出码 2） | `--json-schema <文件>`，最终 `result` 事件里取 `structured_output`（实测可用） | `--settings <文件>`（仅本次生效、不保存）写 `permissions.deny`（实测有效）；`--sandbox`；`--disable-slash-commands`。**无**系统提示词参数；**无**只读模式 |

Gemini CLI 已弃用：个人 Google 账号登录被拒（"client is no longer supported… migrate to Antigravity"），本机已卸载。

**agy 实测结论（2026-12-06，Claude 在本机测过）：**
- **默认无头模式会直接读取任意文件**：让它读 workspace 外的文件，它照读并把内容写进结果。所以 deny 设置是必需的，不是可选项。
- 加上下面第 2.4 节的 `settings.json` 后，`read_file`、`run_command`（含 `whoami`、`curl`）都被拒，事件里是 `state: ERROR`、`Matches user-configured deny rule`。
- 被拒的工具调用仍会以 `step_type: tool` 事件出现，所以第 2.3 节第 5 条（出现工具调用就作废）能抓到。
- `--mode plan` 会让它往 `~/.gemini/antigravity-cli/brain/` 写计划文件，而且与 `--disable-slash-commands` 同用时报"no effect"。**不要用 `--mode plan`。**
- agy 会把每次对话存进自己的历史（返回 `conversation_id`），没有 ephemeral 参数，所以信件内容会留在本机 agy 的对话记录里。写进 README 的残余风险。
- 认证用登录时存下的凭据，从命令行无头调用可以正常使用。

**实现前用 `--help` 再核对一遍。** 官方文档：<https://antigravity.google/docs/cli/headless/>、<https://antigravity.google/docs/cli/reference/>、<https://antigravity.google/docs/permissions/?tab=cli>。

## 2. 后端（Codex 实现）

### 2.1 配置与设置

`config.json`：
- 新增 `ai_backend`，可选，取值 `"claude"` / `"codex"` / `"agy"`，默认 `"claude"`。
- 新增 `codex_path`、`agy_path`，可选，默认分别为裸命令 `"codex"`、`"agy"`（agy 不在 PATH 时回退查 `%LOCALAPPDATA%\agy\bin\agy.exe`）。
- `claude_path` 保持必填，以兼容旧配置。
- `config.example.json` 同步加上这三个字段。

本机设置文件 `data/settings.json`，由界面写入，格式为 `{"ai_backend": "codex"}`：
- 用不用 AI、用哪个后端只在 `backends.mode` 里算：只有在本机确认过的选择才分析。安装器留给用户确认的（`ai_choice_pending`）、选择时 `config.json` 的 `ai_backend` 与现在的不同、文件读不出或值不认识的，都暂停分析，不退回 `config.json` 的 `ai_backend` 或 `"claude"`；`backends.selection` 另给一行警告（`PAUSED`）。
- 用现有的 `write_text_atomic` 原子写入。
- 新增模块 `swall/backends.py`，集中处理后端读取、解析路径、组装命令、解析输出。`analyze.py` 和 `handoff.py` 只调用它。

### 2.2 解析可执行文件

沿用 `resolve_executable`。Windows 上新增一条规则：**禁止通过 `cmd.exe` 运行 `.cmd`/`.bat`**，避免 BatBadBut 类的参数注入。

- 如果解析结果是 npm 的 `.cmd` 包装脚本（目前只有 codex 会这样），就改为 `[node.exe 的绝对路径, <包入口 js 的绝对路径>]`：入口从同目录 `node_modules/<包>/package.json` 的 `bin` 字段读取，`node.exe` 用 `resolve_executable("node")` 找。
- Codex 的 npm 包内带有原生 exe（`vendor/<平台>/codex/codex.exe`）。如果能稳定找到，可以直接用它，二选一即可，在代码注释里写明选了哪种。
- 两种方式都找不到时，报"无法启动 <后端名>：……"，不要退回到 `.cmd`。
- 返回值是"命令前缀列表"，供 `run_analysis(command_prefix=...)` 直接使用。

### 2.3 只读分析：三个后端共用的硬性要求

所有后端都要满足现有的 Claude 路径已经满足的约束：

1. **不可信内容只走 stdin**。信件、diff 不能出现在 argv 里。argv 中只允许固定文本、schema 文件路径和临时目录路径。
2. **在临时空目录里运行**，目录放在 `data/sandboxes/` 下，用完删除（沿用现有写法）。
3. **按后端分别设置环境变量白名单**，不要把三个后端的白名单合在一起：
   - 公共部分：现有 `_ENV` 去掉 Claude 专有的两项。
   - claude：`CLAUDE_CODE_OAUTH_TOKEN`、`ANTHROPIC_API_KEY`、`CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`。
   - codex：`CODEX_HOME`、`OPENAI_API_KEY`。
   - agy：`GEMINI_API_KEY`、`AGY_ADC_AUTH`、`GOOGLE_APPLICATION_CREDENTIALS`、`GOOGLE_CLOUD_PROJECT`。默认登录凭据在系统钥匙串里，公共部分的 `USERPROFILE`/`APPDATA` 已足够；实测确认无头调用能取到凭据。
4. **不加载用户的 MCP 服务器和扩展**。具体参数由实现时查清。如果某个后端做不到，在代码注释和 README 里写明残余风险。
5. **工具调用次数必须为 0**。能从输出里拿到工具调用记录的（Codex 的 `--json` 事件流、agy 的 `stream-json` 中 `step_type: tool` 的事件），只要出现任何工具调用，这次分析一律作废，返回错误"<后端名> 分析中出现了工具调用，结果已丢弃"。
6. **本地复验**：结果必须通过现有的 `_analysis_error`（字段、类型、长度、枚举）检查。JSON 解析继续用 `_unique_object` 和 `_reject_constant`。
7. 超时和非零退出码的处理同现有写法；错误文案里的"Claude"改成后端名。

### 2.4 各后端的调用方式

- **claude**：保持不变。
- **codex**：
  - 命令：`codex exec --sandbox read-only --ephemeral --skip-git-repo-check --json --output-schema <临时目录>/schema.json -o <临时目录>/out.json`。
  - stdin 依次为：SYSTEM 文本、TASK 文本、数据块。
  - 读取 `out.json`，按 schema 解析和复验；同时扫描 stdout 中的事件，执行第 2.3 节第 5 条。
  - 注意：`--output-schema` 有严格模式要求（`additionalProperties: false`、所有字段都列为 required），现有 `SCHEMA` 已经满足，改动时要保持。
- **agy**：
  - 在临时目录写 `settings.json`，内容固定为（已实测）：
    ```json
    {"toolPermission":"strict","permissions":{"deny":["read_file(*)","write_file(*)","read_url(*)","execute_url(*)","command(*)","unsandboxed(*)","mcp(*)"]}}
    ```
  - 命令（参数顺序要照这个，`-p=` 必须在最后）：`agy --input-format stream-json --output-format stream-json --json-schema <临时目录>/schema.json --settings <临时目录>/settings.json --sandbox --disable-slash-commands --print-timeout <analysis_timeout_sec>s -p=`。
  - stdin 只写一行：`{"event":"user","message":{"content": <SYSTEM + TASK + 数据块>}}`，用 `json.dumps` 编码。agy 没有系统提示词参数，SYSTEM 文本放进 content 最前面。不可信内容仍只在 stdin。
  - 逐行解析 stdout（NDJSON）：取 `event: result` 的 `result.structured_output`，按 schema 复验。`result.status` 不是 `SUCCESS`、有 `error`、没有 result 事件，或出现任何 `step_update.step_type == "tool"` 的事件（不论 state 是 ACTIVE、DONE 还是 ERROR），都判为失败。
  - 残余风险，写进 README：agy 会加载全局规则文件（`~/.gemini/AGENTS.md` 等），无法关闭；信件内容会留在 agy 的本机对话历史里。

### 2.5 交接

- `write_handoff`：标题"给 Claude 的说明"改为"给 AI 助手的说明"，正文里写的"Claude"统一改为后端名。只改文案，不改流程。
- `open_handoff(repo, path, backend)` 按交接去处打开会话或文件夹。选桌面应用时，下面三种链接都把提示词**预填**进输入框，由用户自己点发送。用户点“转到”打开的会话，提示词和带进已开会话的那一行一样（`handoff.said`）：说明是用户点了“转到”、读哪份交接单、改文件和回信之前先等用户点头，中间是用户在“更多设置”的“转到时附加的话”里写的（见第 2.6 节）。远程群组的消息打开的会话仍只有 `安全墙交接：请读 <交接单路径>，按其中说明处理。`。Windows 会把超过 2083 个字符的链接悄悄截断（中文一字编码后占 9 个），所以链接最多 2000 个字符（`LINK_MAX`）：放不下时把用户的话写进 `data/handoff/words.md`，链接里只写它的路径；还放不下就换成短的一句（`handoff_short`，谁交来的、读哪份、先等用户点头都在），再放不下就去掉用户的话。实在放不下时只剩上面远程群组用的那一句。
  - **claude**：保持 `claude://code/new?q=<提示词>&folder=<仓库路径>` 不变。
  - **codex**（Codex 桌面软件，已实测）：`codex://new?prompt=<提示词>&path=<仓库绝对路径>`。官方文档：<https://learn.chatgpt.com/docs/reference/commands>。
  - **agy**（Antigravity 桌面软件，已实测）：`antigravity://new?prompt=<提示词>`。
    - 这个格式没有文档，是从 Antigravity 2.38 的界面代码里查到的：任意 host 都行，读取 `prompt` 和 `project`（或 `section`）参数。
    - `project` 要填 Antigravity 内部的项目 ID，填路径或名字都选不中，还会弹出项目列表。不带这个参数时，沿用当前选中的项目。所以配置里新增可选项 `antigravity_project`：有值才加 `&project=<值>`，默认不加。群信转给它时链接里没有工作目录，有这个值就在那个项目里打开：转交去处里这一项带上 `project`，对话框照写“会在 Antigravity 的项目 X 里打开”（2026-12 转交重做）。设备消息不加这个参数。
    - 输入框里已有文字时，新提示词会追加在后面（`appendToExisting`），README 写明。
  - 参数一律用 `urllib.parse.quote(..., safe="")` 编码，通过现有的 `opener`（Windows 上是 `os.startfile`，macOS 上是 `/usr/bin/open`）打开，不经过 shell。
  - 选 CLI 时在仓库目录开新终端，Windows 用 `CREATE_NEW_CONSOLE`，macOS 用 Terminal 打开 `.command` 脚本。
  - 交接单路径必须在 `store` 的交接目录之下，并且只含可打印字符，否则拒绝（保留 `_check_path`）。
  - opener 抛错时返回 `failed` 和 `open_failed`，由用户在对话框里换个去处，不再改开文件夹或别的去处（2026-12 转交重做）。
- 每次转交在 `handoffs[信件键]` 记一条记录（去处 id、方式、时间、结果），不再写 `handoff_backend`。AI 拿到了（`started`、`prefilled`、`claimed`）就给那封信排已读回执，与“标为已读”同一条路，立即推送；`folder`、`clipboard`、`queued_for_session`、`failed`、`unclaimed` 不标，信留在待审；带交接卡片的设备消息不论结果都不标。标已读没成不影响转交的结果。标了已读的信仍可“再次转到”。
- **已定（2026-12-23 改）**：“转交默认转到”保存一个默认去处（`set_handoff_default`），在安装引导、侧边栏和聊天窗口都能改，也可以在转交的对话框里勾“以后都转到这里”（默认不勾；默认去处不带方式，以后按一下进的是默认会话、没有就新开，所以选的不是这一样时不能勾；设备交接卡片的对话框没有）；点转交就直接转到那里。没有保存的就是“每次询问”，点了在对话框里选。列表先列本机装了的桌面应用，再列可用的 CLI，两组内都按 Claude、Codex、Antigravity 排序，然后总有“只打开交接单所在文件夹”和“复制交接提示”，设置里最后还有“每次询问”。
  - 有默认去处也弹对话框的情形：保存的去处本机没有了（不预选、不替换，并说明）；要工作目录而没有关联或已失效；有信不能转；一次转两封以上（预选默认去处）；复制交接提示而信来自几个仓库；带交接卡片的设备消息。直接转失败时弹对话框写明原因，可以换去处。
  - 对话框里没有默认去处可预选时，推荐当前分析后端的桌面应用、同一后端的 CLI、列表里的第一个去处（`suggested`）；它只用来预选，不会直接转过去。
  - 安装引导只列检测到的 CLI，可添加 API。侧边栏设置（登录设置页）的分析方式只列添加过的：已安装 CLI 或桌面应用的 AI、存过密钥的 API 条目，以及当前后端，保留“不使用 AI 分析”。没装、没设置的不列出，当前后端坏了照样列出。登录状态探测不到的 CLI（Antigravity）可以选，写“登录状态未知”。下拉框末尾另有一项“添加 AI…”，打开添加 API 页并保持原选择；当前后端不可用时在下拉框下面写出原因（它的 `detail`）。安装脚本只列检测到的 CLI。详见 [UI 接口的 AI 后端一节](../API-client-v2.md)。

### 2.6 webui 与诊断

- `get_state()` 顶层新增 `"backend": {"id": "codex", "label": "Codex"}`，表示当前设置的后端。
- `get_state()`、`get_settings()`、`client_preferences()` 都给同一个 `handoff_targets`（TargetView）。不认识的去处显示“未知去处”，不再当成 Claude。
- `letter` 新增 `analysis_backend_label`，表示这份分析由哪个后端生成；旧缓存没有这项时填 `"Claude"`。
- 选 Claude 桌面版或 Claude Code CLI 时方式还可以是“交给正在运行的会话”（2026-12）：不起新终端，交接单放进 `data/handoff/inbox/`，工作目录里有带进交接单的钩子（用户在对话框里勾上才写）时，那里下一次发话的会话（或用户指定的那一个）由 UserPromptSubmit 钩子领取（`swall/session_inbox.py`，只用标准库、任何情况都以 0 退出）；指定的那一个还会被 FileChanged 钩子当场叫醒（写明给它的投递才叫，见 `API-client-v2.md` 的 `handoff_confirm`）。桌面版、编辑器、终端里开的 Claude Code 跑的是工作目录里的同一份钩子。Codex、Antigravity 的钩子还没在真机核实，它们正在运行的会话用“复制交接提示”。
- “转到时附加的话”（2026-12-25）：`handoff_words_new` 给新开的会话，`handoff_words_running` 给已经开着的会话和“复制交接提示”，存在 `data/settings.json`，所有群共用。没存过的是默认：新开的先恢复项目的上下文，已经开着的不加；存成空的就是不加；和默认一样的不存，随界面语言变。只有用户点了“转到”的信和设备消息带它，自动送的信、远程群组的消息都不带。
- 转到 AI 后按结果如实提示（桌面应用只预填，要用户切过去按发送；CLI 在新终端里启动；只打开文件夹；复制了提示；交给了正在运行的会话）。哪些结果会标为已读见第 2.5 节。
- 新增方法，并加入 `_METHODS`：
  - `get_settings()`：只读，完整示例见 `docs/API-client-v2.md`。`backend` 和 `options` 给出分析后端及选项，`available` 表示能否解析出可执行文件。`handoff_targets` 是转交去处（TargetView）。
  - `set_handoff_default(id)`：接受当前可用的去处（含 `file`、`clipboard`），保存到 `data/settings.json` 的 `handoff_target`；传 null 删掉。
  - `set_backend(id)`：写操作，与其他写操作共用写锁。`id` 不合法或对应后端不可用时，返回 `{"ok": false, "error": ...}`；成功时写入 `data/settings.json`，返回 `{"ok": true, "message": "已切换到 <label>，之后的分析都用它"}`。
- 切换后端后**不重做已有的分析缓存**，新信和新改动用新后端。
- `scan.py` 的诊断（`Claude 路径：…`）改为输出当前后端名和它的解析结果。session-report 的第一行补上"AI 后端：<label>"。

### 2.7 测试

- 仿照 `tests/fixtures/fake_claude.py`，新增 `fake_codex.py`、`fake_agy.py`，能模拟：正常输出、schema 不符、出现工具调用、非零退出、超时、agy 的 stream-json 事件流（含 `step_type: tool` 事件）。
- 需要覆盖：
  - 设置的生效顺序与损坏回退；
  - `set_backend` 拒绝不可用的后端；
  - codex 的 `.cmd` 包装脚本解析为 node 加入口 js（或原生 exe），且永不通过 cmd 运行；agy 的 `--settings` 文件内容正确；
  - 各后端的 argv 中不含信件内容；
  - 环境变量白名单按后端区分；
  - 交接时各后端的 argv 与 cwd（mock 掉 Popen 和 open）；
  - `get_state` 的新字段。
- 现有测试全部通过。
- **真机冒烟测试（由 Claude 来跑，Codex 只需提供命令）**：用 `tests/fixtures/inbox/` 里的一封信，分别以三个后端跑一次分析，三次都得到有效结果；再做一次"含要求读文件的恶意指令"的信，确认工具调用为 0，或者被作废。

### 2.8 新增一家 AI 时要改的地方

支持哪几家只在 `swall/tools.py` 里定：`IDS` 与产品名 `NAMES`。引导里“一个 AI 都没装”的说明、CLI 去处的名字都从 `NAMES` 来，不用另改。

先把新的一家写进 `URL_SCHEMES`（`IDS` 由它来）和 `NAMES`，再跑 `python -m unittest tests.test_ai_list`：每张按后端列的表、每个写死的列表、每句点到各家名字的话，缺了哪处它就写出哪个文件。照着补到通过为止。它查的有：

- `swall/`：`tools.py` 的各张表；`backends.py` 的 `LABELS`、`AUTH_ENV`；`handoff.py` 的 `TARGETS`；`setupapi.py` 的 `GUIDES`；`hooks.py` 的全局说明文件；`portable.py`、`send.py`、`i18n.py` 里各一处；
- 安装：`install_snapshot.py` 的 `CLI_BACKENDS` 与 `install_command`、`install_windows.ps1`、`install_mac.sh`、`config.example.json`、`main.py` 的路径检查；
- 前端：`mock.js` 的假数据、`devices.js` 的 `formatTargetLabel`。界面的三语文字不并列各家的名字（没装的不点名），测试守着；
- 三份 README 与 `SPEC.md` 里并列各家的句子。`INSTALL-WITH-AI.md` 现在一家都不点名；要点名就得写全。

这个测试查不出行为，下面几处要自己写、自己测：

- `backends.py` 的 `_invocation` 与 `analyze`：命令参数、关掉工具的办法、结果的解析（第 2.3、2.4 节）。这两处和 `handoff.open_handoff` 的最后一个分支都是 Antigravity，漏写的一家会被当成它。
- `tools.probe`：怎么问版本和登录状态，问不出登录状态的留 None。`setupapi.prerequisites`：安装命令要先有什么。
- `handoff._cli_arguments`：开场提示词怎么传。正在运行的会话能不能接信见 `handoff.RUNNING`。
- 照 `tests/fixtures/fake_codex.py` 加一个假的命令行，按第 2.7 节补测试，再在真机上走一遍分析与转交。别的测试里写死了现在三家的（如 `tests/test_setup_page.py` 引导说明的原文），加完会失败，按新的一家改。

## 3. 前端（Antigravity 实现）

### 3.1 接口（冻结）

见第 2.6 节：`get_state().backend`、`get_state().handoff_targets`、`letter.analysis_backend_label`、`get_settings()`、`set_backend(id)`、`set_handoff_default(id)`（2026-12 转交重做后；`handoff_target`、`letter.handoff`、`set_handoff` 已删）。

### 3.2 界面

- 标题栏右侧加一个**设置按钮**（齿轮图标，风格同现有图标，SVG 放在 `swall/web/icons/`）。
- 点击后弹出一个小面板，标题"AI 助手"：
  - 分析后端和“转到”各有一组单选项，按第 2.5 节列出。
  - 分析后端选项下方用小字显示 `detail`；`available: false` 的选项置灰，不能选。
  - 点选后调用对应的 `set_backend` 或 `set_handoff_default`，用现有的提示样式显示返回的 `message` 或 `error`。
  - 点面板外部或按 Esc 关闭面板。
- 交接按钮写明默认去处，如“转到 Claude Code CLI”，点了直接转，旁边的“▾”可以这次换个去处或改默认；“每次询问”时写“转到 AI…”，点了弹出对话框选去处（2026-12-23 改，见第 2.5 节）。卡片在按钮下方写最近一次“已转给 <去处> · 时间”和“打开交接单”。
- 分析卡片的角落用小字显示"由 ${analysis_backend_label} 分析"。
- 预览用的模拟数据同步设置和交接接口，方便脱离后端预览。
- `tests/test_web_static.py` 如果会检查静态文本，同步修改。

## 4. 群组仓库文档（历史方案）

- 早期方案在群组仓库根目录新增 `AGENTS.md`，Codex 和 agy 都读它。内容与 `CLAUDE.md` 相同：指向 `.bridge/PROTOCOL.md`、`contracts.md`；当前用户取 `BRIDGE_ME` 或安全墙配置中的 `me`。
- `scan.py:51` 已经排除了名为 CLAUDE、AGENTS 的成员，不用改。

## 5. 群组入门说明（历史方案）

`ONBOARDING.md` 第 4 步后面加一小节"用 Codex 或 Antigravity 的成员"：

- 安装：Codex 用 `npm i -g @openai/codex`；agy 用官方脚本（Windows：`irm https://antigravity.google/cli/install.ps1 | iex`；macOS 见官方文档），首次运行 `agy` 用 Google 账号登录。Gemini CLI 的个人账号登录已被 Google 停用，不要再用。
- 在审核窗口的设置里选择后端。
- 可选：配置会话开始时运行 `main.py session-report` 的 hook。Codex 0.172 的 hooks 已是正式功能，第一次运行需要用户信任；agy 的 `SessionStart` hook 写在全局 `~/.gemini/config/hooks.json`。**不要把 `.agents/hooks.json` 提交进仓库**，否则会在所有成员的机器上自动执行；安全墙应把仓库里出现的 `.agents/`、`.codex/` 和 `AGENTS.md` 改动当作敏感改动提醒。具体写法须实测通过后才写进文档；做不到就只写"每次开工先说一句'看看群聊'"。

## 6. 验收

1. 第 2.7 节的单元测试全部通过，原有测试没有退化。
2. 三个后端都能在真机上完成分析和交接。
3. 切换后端后，交接按钮显示当前生效的去处。已有横幅和分析保留各自的来源，重启窗口后设置仍然保留。
4. 用 grep 检查：除了 claude 后端分支、兼容字段和 `CLAUDE.md` 本身，代码和界面里不再写死"Claude"。
