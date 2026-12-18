# Dot Bridge v2 界面细节第三轮（已定）

只改前端：`swall/web/v2/` 下的 `drawer.html`、`drawer.js`、`chat.html`、`chat.js`、`dotbridge.css`（需要时 `mock.js`）。不改 Python 后端。
SPEC-client §8 安全约束照旧：页面只用 `textContent` 写数据（不用 innerHTML 拼数据）、不加内联脚本 / 内联样式（`style=""` 属性也不行）、不放宽 CSP；深浅两套主题都要正确；颜色用 `dotbridge.css` 现有变量（如 `--blue`、`--surface-hover`），动效风格与现有一致（ease，约 0.15–0.25 s）。

第 1–3 项已完成，第 4–5 项待做。

## 1. 侧边栏左边缘的收起把手（已完成）

- 侧边栏（`drawer.html` 的 `#drawer`）**内部**贴左边缘、垂直居中放一个把手 `button#drawer-collapse-handle`（不能溢出到窗口外：真实环境里窗口宽度就是侧边栏宽度）。
- 平时：一根细长竖条，约 4 px 宽、56 px 高，圆角，低对比度。鼠标移上去：向右展开成约 22 px 宽、72 px 高的 `--blue` 小标签，中间显示指向右的 »。
- 点击：`window.DotBridgeData.toggleDrawer(false)`；失败时 toast；无后端时 `setDrawerOpen(false)`。

## 2. 深浅主题开关挪到右上角（已完成）

## 3. 聊天卡片"回到最新"按钮（已完成）

- 消息区离底部超过约 240 px 时，输入框上方水平居中浮出圆形 `button#jump-latest-btn`（向下箭头），点击直接跳到最底部。

## 4. New = 没点开过（后端已就绪）

后端新字段 / 方法（见 `docs/API-client-v2.md`）：
- `chat_data` 每条 inbox 信件有 `unread`（我在回执里还没勾）和 `seen`（本机已点开过）。
- `drawer_data` 每个群组有 `new`（未读且没点开过的封数）；待审项 `is_new` 现在表示"没点开过"。
- `window.DotBridgeData.markSeen(group, filename)` → 记为已点开，后端随后刷新侧边栏。

前端要做：
- 聊天卡片里**展开**一封信（`state.expandedId` 变成这封）时，若 `msg.folder === "inbox"`、`msg.unread` 为真且 `msg.seen` 不为真，调用 `markSeen(group, msg.filename)`；成功后把本地 `msg.seen` 置真（不必整页重绘）。失败静默（不 toast）。同一封信不重复调用。
- 聊天卡片里，未读且未点开过的信在标题行显示一个小 "New" 标记（样式与侧边栏现有 New 徽标一致）；点开后消失。已点开但未读的信不显示 New。
- 侧边栏群组项的徽标改用 `g.new`：`g.new > 0` 时显示 "`{new}` New"，否则不显示（原来用 `g.unread`）。待审项 New 徽标仍按 `is_new`。

## 5. 显眼的"标为已读"按钮

- 聊天卡片里每封 `msg.folder === "inbox"` 且 `msg.unread` 为真的信，在**标题行右侧、星标按钮左边**放一个小胶囊按钮"标为已读"（不用展开就能看到和点击；`btn-soft` 风格的缩小版，深浅主题都清楚）。点击时 `ev.stopPropagation()`，不展开 / 收起卡片。
- 点击后的调用：
  - 有 `msg.pending && msg.queue_key` → `window.DotBridgeData.markRead(msg.queue_key)`；
  - 否则 → `window.DotBridgeData.clientMarkRead(group, msg.filename)`。
  - `res.ok === false` → `showToast(res.error || "标记已读失败")`；成功 → 刷新（`refreshLocal()`；2026-12-17 起不再弹提示，卡片上的"已读"标记就看得出）。请求进行中按钮禁用，防止连点；2026-12-17 起只变灰、不换字，右上角的在信展开后收起，只留底部那排的。
- 展开后底部那排里原来的"仅标已读"改名为"标为已读"，走同样的两种调用（不在队列里的未读信也显示）。
- 已读（`unread` 为假）的信不显示这两个按钮；正展开着的那封标为已读后，底部那个变灰留到收起为止（2026-12-17）。

## 验收

- 以上各项在浅色、深色主题下都正确；浏览器直接打开 `drawer.html`、`chat.html`（mock 数据，`mock.js` 已有 `markSeen` / `clientMarkRead` 的 mock 实现）能看到效果。
- 不新增内联样式或内联脚本；数据仍只经 `textContent` 写入。
- 不改动与这些项无关的行为。
- 交给 AI 助手即算看过：交接成功时同时记下“已点开”，该信不再显示 New（已定）。
