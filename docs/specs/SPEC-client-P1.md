# Dot Bridge 客户端 · P1 实现规格

依据：`SPEC-client.md` §2、§4.1、§4.2、§4.3、§8.1、§11 的 P1 一行。已定：**P1 只做完整客户端和已有功能**；记忆树、AI 讲解、提醒模式、API 后端、聊天框发信都不做（不画、不留空按钮）。

客户端与 P0 托盘功能共用同一基线。P0 正在改 `webui.py`、`app.js`、`i18n.py`、`main.py`、`scan.py`、`health.py`、`state.py`，所以 **P1 尽量只加新文件**，对这些文件的改动只限下面"接入点"一节列出的几处小改，方便以后合并。

---

## 1. 范围

| 做 | 不做（以后） |
|---|---|
| 完整客户端三栏里的左栏（群组列表）和中栏（聊天区） | 右栏记忆树、树和聊天联动（P3，树还没设计） |
| 气泡：收起 / 展开要点 / 查看全文 | AI 讲解（P3） |
| 多群组：`config["repos"]` 每个仓库一个群，左栏切换，未读数 | 提醒模式切换（P3） |
| 安全墙状态横幅（只取 `verdict`） | 聊天框输入、AI 代写新信、发送（P2） |
| 弹窗 ⇄ 完整客户端：同一窗口切换 | API 后端（P3） |
| 设置面板：语言、分析后端、转到去处、界面深浅色 | 托盘显示方式、开机启动（P0-b 的设置，P0 合进来后再加到这个面板） |
| 待审信从聊天区进入现在的审核视图（回信、已读、转到、忽略照旧） | 对非待审信做任何新的 AI 调用 |

## 2. 数据：`swall/history.py`（新文件）

只读。**只看安全墙最近一次扫描完的提交**（`gitio.checked_sha(state["repos"][group])`），不读工作区、不读远端最新提交（§8.1）。没有 checked sha 的群组返回空列表并带 `reason: "not_scanned"`。

### 2.1 `list_letters(repo_cfg, record, *, limit=2000) -> dict`

- 用 `gitio.Git(repo)` 在 `sha` 上列 `.bridge/inbox/` 和 `.bridge/archive/` 两个目录（只列一层的 `*.md`，`TEMPLATE.md`、`README.md` 之类不合格文件名直接跳过：用 `parser.valid_filename`）。
- 名单：`git.roster(sha)`（该提交上的 `contracts.md`）。
- 每封：`parser.parse_letter(filename, blob, roster)`。
  - 合格：`{key, group, filename, folder: "inbox"|"archive", from, to: [..], type, mention: bool, reply_to, title, summary, time, read_by_me: bool|null, unread: bool}`
    - `title`：文件名去掉时间戳和 `.md` 后的部分（和现在 `_caption` 一样的取法，复用它的逻辑；不要改 `webui.py` 里的函数，在 history 里调用或照抄成纯函数）。
    - `summary`：正文中 `## 一句话摘要` 下面第一段的纯文本，最多 200 字；没有这一节就是空字符串。
    - `time`：文件名里的 `YYYYMMDD-HHMM`，转成 ISO 字符串（本机时区不换算，原样当本地时间）；排序按它，再按文件名。
    - `read_by_me`：收件人里有我时取我那一行回执；不是收件人时 `null`。
    - `unread`：`folder == "inbox"` 且 `read_by_me is False`。
  - 格式错误：`{key, group, filename, folder, format_error: true, error: <i18n 后的原因>, time}`，不带发件人等字段（信头没法信）。
- `key`：`"<group>/<folder>/<filename>"`。只作界面定位用，不和队列的 `item_key` 混用。
- 超过 `limit` 封时只留最新的 `limit` 封，返回 `truncated: N`。
- 结果按 `(group, sha)` 缓存在进程内（字典即可）；sha 不变不重读。

### 2.2 `get_body(repo_cfg, record, folder, filename) -> dict`

- 先核对 `folder`、`filename` 合法，且该文件确实在 `checked_sha` 的对应目录里；否则 `{"ok": false, "error": ...}`。
- 返回 `{"ok": true, "body": richtext.parse(正文), "commit": sha, "path": ".bridge/<folder>/<filename>"}`。正文 = 信头之后、`## 已读确认` 之前。格式错误的信返回原文作为一个 `code` 块（同现在弹窗的做法）。
- 正文超过 200 KB 截断并标 `truncated: true`。

### 2.3 和待审队列对上

- `pending_index(store)`：从 `store.snapshot()` 取待审项，按 `(repo, filename)` 建索引，值是 `{"queue_key": store.item_key(item), "handed_off": bool}`。
- 列表里每封信若在索引中，加 `pending: true`、`queue_key`、`handed_off`。
- 风险标签：**只在已有缓存分析时**显示，取 `analyze.cached_analysis(item, reader, lang)` 的风险等级；非待审信不显示风险（P1 不为它们新做分析）。

## 3. 接口：`swall/clientapi.py`（新文件）

一个 mixin `ClientApi`，由 `webui.Api` 继承（接入点见 §6）。全部是只读方法，**不进写操作锁**，但要防止并发重入导致的重复 git 调用（一把普通 `threading.Lock` 包住缓存更新即可）。

| 方法 | 返回 |
|---|---|
| `client_groups()` | `[{group, me, unread, pending, scanned_at, not_scanned: bool}]`，顺序同 config |
| `client_letters(group)` | `{group, sha, letters: [...], truncated}`（§2.1 + §2.3） |
| `client_body(group, folder, filename)` | §2.2 |
| `client_status()` | `{level: "ok"|"amber"|"red"|"checking", line: <首行去掉 "[bridge] ">, extra: [...]}`，来自 `verdict.one_shot` + `verdict.first_line`（照 P0 `--stay` 里的写法）。`level` 由 verdict 结果映射，界面里不另算 |
| `client_theme()` / `set_theme(id)` | `id ∈ {"system","light","dark"}`，存 `data/settings.json` 的 `theme`；`set_theme` 走写操作锁，同现有 `set_language` 的写法 |
| `client_open_review(queue_key)` | 切到审核视图并选中这封：内部调用现有 `select(queue_key)`，返回 `{"ok": true}`；不在队列里返回错误 |
| `set_window_mode(mode)` | `"popup"`（约 560×780）或 `"client"`（约 1280×800），调整窗口大小并保持中心；记在内存，`get_state()` 里通过 `mode` 带出（见 §6） |

所有字符串字段都是不可信文本：接口不拼 HTML。

## 4. 界面

### 4.1 文件

- 新文件 `swall/web/client.js`、`swall/web/client.css`。不引入任何框架、不加载远程资源；沿用 `index.html` 的 CSP。
- 客户端自己的界面文字放在 `client.js` 里自己的 `I18N` 表（zh / en / ja 三份），不往 `app.js` 的表里加。
- 所有信件内容、标题、名字、错误原因一律 `textContent` 或现有富文本渲染函数，不用 `innerHTML` 拼不可信内容。

### 4.2 布局（参照早期界面原型，但去掉右栏和输入框）

- **左栏**（约 200px）：标题 "Group"；群组列表（名字 + 未读数徽标；`not_scanned` 显示灰色"还没扫描过"）；底部"设置"齿轮。不放提醒模式下拉框。
- **中栏**：
  - 顶栏：群名、成员名单（名字即可，不要头像图片，用首字母圆形色块）、右侧"收起"按钮（回到弹窗）。
  - 状态横幅：`client_status().level != "ok"` 时在顶栏下显示 `line`（红 / 琥珀 / 灰）；这时不显示"没有新信"之类的空态。
  - 聊天流：按时间排，日期分隔条；别人的靠左（首字母圆 + 气泡），我的（`from == me`）靠右。
  - 气泡收起时：`发件人 → 收件人`（全体收件人时写"全体"）、类型标签、@ 标、风险标签（有才显示）、时间；下面一行 `summary`（空时用 `title`）。
  - 状态标：未读（我未勾）、待审（`pending`）、已转到（`handed_off`）。格式错误的信是灰色气泡，只写文件名和"格式错误"。
  - 点气泡展开：显示标题、`reply_to` 一行（"回复「<被回复信的标题>」"，找不到就写文件名），按钮"查看全文"。再点收起。
  - "查看全文"：在中栏上叠一个阅读层，调 `client_body`，用现有弹窗的正文渲染方式（同样的富文本块）；右上角关闭回到聊天流，滚动位置保持。
  - 待审信的气泡上多一个"审核"按钮：调用 `client_open_review(queue_key)` 再 `set_window_mode("popup")`，进入现在的审核视图。
  - 首次打开滚到底部；有未读时滚到第一封未读。
  - 不做输入框。
- **设置**：在窗口内打开“更多设置”。首页列出健康提示和三个入口。登录设置包含 GitHub 登录、分析方式、转交默认去处、暂停全部自动交给 AI 和项目及全局 AI 说明文件开关。常规包含语言、快捷键、关闭窗口时的操作、开机时启动和在本机发现后忽略的群。关于包含软件更新和卸载。`get_settings().options` 列出本机检测到的 CLI、已配置的 API 和跳过分析选项，当前后端不可用时仍列出并写明原因。

### 4.3 深浅色

- `client.css` 用 CSS 变量写两套颜色（参照 `client-full.png` 和 `client-full-dark.png`）。`<html data-theme="light|dark">`；`system` 时跟 `prefers-color-scheme`。
- 弹窗视图在 P1 也要跟着变深：在 `client.css` 里对现有弹窗的主要容器加深色变量覆盖即可，不动 `app.css`。做不全的地方列出来，不要硬改 `app.css`。

### 4.4 弹窗 ⇄ 完整客户端

- 弹窗左边缘中部一个竖向把手"展开"（参照早期界面原型），悬停提示"展开完整客户端"。点它：`set_window_mode("client")`，切到完整布局，选中当前信所在的群并滚到这封信（按 `(repo, filename)` 对）。
- 完整客户端顶栏的"收起"：`set_window_mode("popup")`，回到审核视图；队列空时弹窗显示现有的空态。
- 弹窗顶栏改成"群组：发件人"（如 `示例群：成员 C`），这是草图里的要求；群组显示名就是 config 里的 `name`。
- 两种模式共用一个页面、一个进程；切换不重新加载页面。

## 5. 打开方式

- `main.py ui --client`：直接以完整客户端模式打开，即使没有待审信和告警也不自动关（P0 的 `--stay` 解决的是弹窗模式下不关，这里的 `--client` 隐含它）。P0 的托盘以后在"不闪烁时左键"调用这个。
- `main.py ui`（扫描拉起的）：照旧以弹窗模式打开，照旧没事就不开。

## 6. 接入点（只允许改这些已有文件，改动尽量少）

1. `swall/webui.py`：`class Api(ClientApi)`；`get_state()` 返回值里加 `"mode"`；`run_ui(..., client=False)` 时初始 `mode="client"`、不因空队列返回、窗口初始大小用 client 尺寸。
2. `swall/web/index.html`：加 `client.css`、`client.js` 两个标签（`client.js` 在 `app.js` 之后）。
3. `swall/web/app.js`：只加挂钩：渲染弹窗时插入"展开"把手；顶栏标题改"群组：发件人"；暴露一个 `window.DotBridgeApp`（至少有 `refresh()`、当前信的 `(repo, filename)`），供 `client.js` 用。弹窗的其他逻辑不动。
4. `main.py`：`ui` 子命令加 `--client`。
5. `docs/API-client-v2.md`：加一节"完整客户端接口"，写 §3 的方法。

这几处和 P0 的改动会在合并时冲突，属正常；冲突面越小越好。

## 7. 测试

- `tests/test_history.py`：用临时 git 仓库造提交：
  - 只读 checked sha：工作区里新加的信、远端更新的提交都不出现。
  - inbox / archive 都列出；格式错误的信返回 `format_error`；不合法文件名跳过。
  - `read_by_me` / `unread`：收件人 / 非收件人 / 已勾 / 未勾。
  - `summary` 取一句话摘要；没有时为空。
  - `limit` 截断与 `truncated`；按 `(group, sha)` 缓存（第二次不调 git，用计数桩核对）。
  - `get_body`：路径不在 checked sha 里时拒绝；`../`、绝对路径、非 `.md` 拒绝。
  - 和待审队列对上：`pending`、`queue_key`、`handed_off`；非待审信不带风险。
- `tests/test_client_api.py`：
  - `client_status` 直接来自 `verdict`（桩掉 verdict，断言原样映射）。
  - `set_theme` 只接受三个 id，写 settings.json，走写操作锁。
  - `client_open_review` 对不在队列里的 key 报错。
  - `run_ui(client=True)` 在队列空时也打开窗口（桩掉 webview）。
- 前端：现有 `tests/test_ui.py` 若有对 `app.js` 的静态检查，照样加对 `client.js` 的：不出现 `innerHTML =` 拼接变量、不出现 `http://` / `https://`、`fetch(`、`eval(`。
- 每个修复类断言都要"改回去就失败"。
- 全套 `python -m unittest` 在 Windows 通过；Mac 由 成员 B 跑。

## 8. 验收（实机）

1. `main.py ui --client` 打开完整客户端：左栏列出 config 里每个群；示例群的历史信都在，和 GitHub 上 checked sha 的 inbox + archive 一致。
2. 气泡收起 / 展开 / 查看全文都正常；自己的信靠右；未读和待审标得对。
3. 有待审信时点"审核"进入现在的审核视图，回信、标已读、转到、忽略都和现在一样；点"展开"回到完整客户端并定位到这封。
4. 断网或让安全墙出错时，顶部横幅和 `main.py health` 首行一致。
5. 设置里切语言、后端、转到去处、深浅色都生效；深色下完整客户端和弹窗都可读。
6. 扫描拉起的弹窗行为和现在一致（没事不开，有事才开）。
