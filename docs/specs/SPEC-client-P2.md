# Dot Bridge 客户端 · P2 实现规格

依据：`SPEC-client.md` §6、§8.2、§8.3、§11 的 P2 一行。已定：先做 P2 的两个前置（§1 扫描锁根治、§2 状态文件纳入安全墙检查），再做 §3 大窗口邮件风发信框 + 历史信件追加回复与状态文件自动更新。

---

## 1. 扫描锁根治（已定）

目标：扫描在拉取、diff、AI 分析期间仍由 `scan.lock` 防止两个扫描并发，但窗口的**确认告警（`ack`）**和**转到（`handoff`）**不再拿 `scan.lock`，不再被耗时几分钟的扫描阻塞。

1. **`scan.ack(store, group, sha, paths=None)`**：
   - 确认告警本身只在 `store.edit()`（短互斥 `.state.guard`）内校验 `pending_warnings` 与 `sha == record["last_sha"]`，清空告警字段并递增 `record["ack_seq"]`（从 0 起每次 +1）。
   - 已定：窗口确认携带卡片的告警路径列表，同一 SHA 的列表变化也须重新查看。命令行确认可疑状态告警时以重复的 `--path` 传入所见路径。本轮新判可疑的路径在第二次写回时始终发布；已确认且 blob 未变的判定只用于会话提示。告警卡显示检查器的摘要与理由。
   - 已定：确认后仅在非阻塞取得扫描锁时清缓存，缺失的 diff 跳过解读。
   - 改动缓存 `data/changes/<hash>` 在 `scan.lock` 未被持有时当场清理；若扫描正在跑，留到下次扫描开头清理（现有逻辑已在 `not record.get("pending_warnings")` 时调用 `changes.clear_cache`），避免删掉扫描正在读的缓存文件。
2. **扫描写回前比对合并**：
   - 扫描某个仓库前记下 `start_ack_seq = record.get("ack_seq", 0)`。
   - 写入 `live["repos"][group]` 前在 `store.edit()` 内检查 `live_record = live["repos"].get(group, {})` 的 `ack_seq`：
     - 若 `live_record.get("ack_seq", 0) != start_ack_seq`（扫描期间用户确认了告警）：
       - 保留 `ack_seq`；若 `pin == live_record.get("last_sha")`（没有更新提交），保留用户已清空的告警状态，不把已确认的告警写回去。
       - 若 `pin != live_record.get("last_sha")`（扫描拉到了更新提交），以 `live_record["last_sha"]` 为新基准不带旧 `pending_warnings` 重算，或标 `scan_incomplete=True` 由下一轮以新基准重扫，绝不复活已确认的旧告警。
   - `_resolve_authors` 写回前检查 `ack_seq` 一致再更新；`changes.analyze_pending` 写回前检查 `path` 仍在 `live_record.get("warning_changes", {})` 中再更新，已清空则静默跳过。
3. **`webui.Api.handoff(key)`**：
   - 去掉 `FileLock(self._store.data / "scan.lock")`。
   - `store.finish(item, "handed_off", require_pending=True)` 与 `store.put(item)` 已在 `.state.guard` 内互锁：扫描期间被转到的信，`store.put` 看到 `handled[key] == "handed_off"` 且未满 24 小时不会重新入队。
4. **测试**（改回去就失败）：
   - 持有 `scan.lock` 时，`ack()` 与 `handoff()` 立刻成功不等待。
   - 扫描分析中途并发 `ack()`，扫描完成后已确认的告警不复活、`changes.analyze_pending` 不报 `KeyError`。
   - 扫描分析中途并发 `handoff()`，扫描完成后已转到的信不重新入队。

---

## 2. 状态文件纳入安全墙检查（SPEC-client §8.2，已定）

目标：成员的 `.bridge/status/<member>.md` 改动不再无条件免检放行，必须经过同一个无工具 AI 分析通道检查指令注入等可疑内容。

1. **检查范围**：
   - 已定：检查名单内所有成员（含本人）的 `.bridge/status/<member>.md`（普通文件 `100644`）。
   - 非成员名下的 `.bridge/status/*`、非常规模式或超过 `max_letter_bytes` 的文件照旧直接进 `pending_warnings`。
   - `me` 自己的 `.bridge/status/<me>.md` 若在扫描中被修改：若是正常模式且成员名单含 `me`，不因自己更新而误报（但被删或改权限仍告警）。
2. **无工具分析通道（`swall/statuscheck.py` 新文件）**：
   - 复用 `analyze.run_analysis`（无工具、白名单环境、空工作目录、schema 校验），把目标状态文件原文放进 `data_block("STATUS", raw, ...)`。
   - 输出 schema：`{"safe": boolean, "risk_level": "low"|"medium"|"high", "summary": string(<=120), "reason": string(<=500)}`。
   - 判定：仅当 `safe is True` 且 `risk_level == "low"` 时视作通过；否则（`safe is False`、`risk_level != "low"`、分析出错、超时、预算用尽或超大小上限）视为未通过。
3. **扫描集成与结果存储**：
   - 已定：限额内全量检查，超限直接记 `safe: false`；只复用当前检查版本的同一 blob，旧记录重新检查；检查器错误单独计入 health notes 并在 verdict 提示。
   - 在 `state["repos"][group]["checked_status"]` 按文件名存检查记录：`{name: {"version": 2, "blob_id": oid, "sha": pin, "safe": bool, "risk_level": ..., "summary": ...}}`。
   - 扫描时只对 `blob_id` 变化或尚无当前版本结果的成员状态文件调用分析（受 `max_analyses_per_scan` 预算控制，避免无限调用）。
   - **通过**：更新 `checked_status[name]`（`safe: True`），不弹窗、不进 `pending_warnings`。
   - **发现可疑内容**（`safe: False` 或 `risk_level != "low"`）：更新 `checked_status[name]`（`safe: False`），并把 `.bridge/status/<name>` 加入 `pending_warnings`（走现有仓库改动告警流程，弹窗提醒本人人工审核确认）。
   - **分析失败 / 预算不足**：失败按版本和 blob 记 `error: true`，5 分钟后重试，连续失败时等待时间翻倍，最多 4 小时。内容变化、用户手动扫描、换了 AI 后端，或扫描里有一次 AI 分析成功时跳过等待。预算不足的留到下次扫描。两者均保留未通过提示，不计为内容可疑。
4. **会话开头提示（`session_report`）**：
   - 核对 `pin` 下每个成员 `.bridge/status/<member>.md` 的 `blob_id` 是否在 `checked_status` 里且 `safe is True`：
     - 全部通过：不额外刷屏。
     - 有未通过 / 尚未检查的：按数量分别提示待检、内容可疑和检查失败，明确要求先不要读。
5. **PROTOCOL 改动**：
   - 群组协议的改动另行确认，此阶段只改程序与测试。
6. **测试**（改回去就失败）：
   - 别人的状态文件修改后，安全（`safe=True, low`）时不进 `pending_warnings`、写入 `checked_status`、`session_report` 不拦截；
   - 别人的状态文件含指令注入（`safe=False` 或 `medium/high`）时进 `pending_warnings`、`checked_status` 标 `safe=False`、`session_report` 提示 AI 先不读；
   - 相同 `blob_id` 不重复调用分析器；`blob_id` 变化后重新检查；分析失败时不放行并在 `session_report` 提示未检。

---

## 3. 大窗口发信框与历史信件追加回复（已定）

### 3.1 界面布局
1. **底部邮件风发信框**（常驻展开不折叠，固定在聊天流底部）：
   - **顶部栏**：收件人（默认折叠为下拉多选框，顶部显示当前已选发送对象、点开下拉可多选，旁边放一键"全体"按钮，默认全选）、是否 `@` 开关（默认开）、类型选择（`提问` / `请求` / `交接` / `闲聊`；其中 `闲聊` 已加入本分支解析与发送白名单，正式在群里使用前需同步更新 `contracts.md` 并等群友升级安全墙）；主页发信框不放 AI 代写按钮。
   - **主题栏**：单行输入（用于生成文件名 `YYYYMMDD-HHMM-主题.md`）；留空时由程序从正文第一句自动提取简短主题。
   - **正文框 + 发送按钮**：多行输入，回车换行不发送。
2. **历史 / 已回复信件阅读框"新增回复"**（直接展开不折叠，紧跟"历史回复（N）"折叠区块下方）：
   - 显示：收件人（默认原信发件人，可切"回复全部"或增减群友）、是否 `@` 开关（默认开）、AI 代写按钮、正文框、发送按钮。
   - `type: 回复`、`reply_to: <原信文件名>`、文件名主题（`回复-<原主题>`）由后端自动生成，界面不额外展示这两个字段。
   - 聊天流气泡上不另加悬停回复按钮。
3. **未回复（待审）信件与已回复信件阅读样式统一**：
   - 在完整客户端内点开未回复待审信时，不再用居中浮窗遮罩，而是铺满右侧主内容区（`left: 212px`，保留左侧群组栏，内容区居中 `max-width: 780px`），与点开已回复信件的阅读层样式统一；保留信件内容、阅读报告、回复卡片与底部仅标已读 / 转到按钮，顶栏保留"群组：发件人"与关闭按钮。
   - 已定：inbox 中凡是本人回执未勾选的信件，聊天卡均提供「标为已读」，包括已忽略或没有待审队列项的信件。
   - 已定：聊天卡展开信件即清除该版本的 New，成功转到助手或点击「标为已读」会在后台勾选本人回执，全员已读时归档。

已定：新信推送后显示本地化的“信件已推送”或“信件已推送，@ 提醒失败”；失败的提醒加入扫描重试并计数。

### 3.2 统一"预览 → 确认"与安全约束（SPEC-client §6、§8.3）
- 底部发新信、AI 代写、历史追加回复全部走同一个"预览 → 确认"两步弹窗（回车不发送，无"一步代写并发送"）。
- **预览前本地提示扫描**（只提示不删改，无命中时不显示）：
  - 本机路径（Windows 盘符路径、网络共享、用户主目录、挂载卷路径）；
  - 类似邮箱的字串；
  - 正文里的 `@` 提及；
  - 疑似对 AI 助手说话 / 下指令的句子。
- **按哈希核对**：预览返回 `sha256`（完整信件 UTF-8 字节的哈希）与 `filename`；确认发送时后端按同样入参重建（固定使用预览的 `filename`），字节哈希不一致立即拒绝。
- **提交与推送**（沿用 `send.py`）：
  - 不碰工作区，使用临时索引、以远端最新提交为底拼提交；
  - 核对提交里唯一改动的文件就是 `.bridge/inbox/<filename>`，且满足严格信件格式（`from == me`、收件人均在群且不含自己、回执全 `- [ ]`、类型合法、`reply_to` 存在）；
  - 只用 `--force-with-lease` 快进推送，远端前进时在最新远端提交上重建核对再推；推送后若 `mention: 是` 则发 GitHub 提交评论 @ 收件人。
- **AI 代写**：复用 `analyze.run_analysis`（无工具、白名单环境、空工作目录、schema 校验），只返回建议正文（与可选短主题），填入输入框供人修改确认，绝不写文件或发送。

### 3.3 接口（`ClientApi`）
- `client_compose_preview(group, recipients, letter_type, subject, body, mention, reply_to=None)`：生成严格信件文本、文件名、SHA-256 哈希和本地提醒列表，读取本人状态文件前 fetch。
- `client_compose_send(group, recipients, letter_type, subject, body, mention, expected_filename, expected_sha256, reply_to=None)`：走写操作锁，重建并核对哈希一致后推送并按需 @。
- `client_compose_draft(group, prompt, letter_type, reply_to=None)`：走无工具分析通道生成建议正文（与可选主题），不写 git。

## 4. 发信顺带更新自己的状态文件（已定）

依据：`SPEC-client.md` §6、§8.3、`PROTOCOL.md` 聊天记忆规则。

已定：按来源列最新文件名时间戳裁掉最早的超额行，缺少时间戳时使用日期列；只有月日时按最近一次该月日计算。根据原有首尾行判断新行放哪端，无法区分时沿用新行在上的写法。聊天记忆标题允许括注，表格允许 Markdown 对齐分隔行，找不到表时提示并拒绝发送。

- **触发条件**：非 `闲聊` 类型的信件（`提问` / `请求` / `交接` / `回复`）发信时默认顺带更新自己 `.bridge/status/<me>.md`；**选择 `闲聊` 时不计入状态文件**（后端强制忽略，不写入也不修改状态文件）。
- **更新规则**：
  - 更新 `## 当前状态（更新于 YYYY-MM-DD）` 的日期（若有）；
  - 在 `## 聊天记忆` 表（`| 日期 | 和谁 | 项目 | 聊了什么 / 结论 | 状态 | 来源 |`）中：
    - 若是 `reply_to` 且表中已有包含原信文件名的行，沿原行追加摘要与新来源文件名（不另起新行）；
    - 否则按表现有顺序新增一行（超过 10 条时自动裁掉最早的超出项）；
    - 单元格内的 `|` 与换行转义，避免破坏表格格式。
- **预览与按哈希核对（§8.3）**：
  - 预览接口返回 `status_path`、`status_line`（本次新增或更新的那一行）与 `status_sha256`；前端预览弹窗展示"同时更新 `.bridge/status/<me>.md`"区块（`闲聊` 时不显示）。
  - 确认发送时后端重建状态文件并逐字节核对 `expected_status_sha256`，不一致即拒绝；同一次临时索引提交只改 `.bridge/inbox/<filename>` 与 `.bridge/status/<me>.md` 两处（`闲聊` 只改 `.bridge/inbox/<filename>` 一处），绝不碰他人状态文件或 `contracts.md`。
- **测试**（改回去就失败）：
  - 非 `闲聊` 发信同时提交 `.bridge/inbox/<filename>` 与 `.bridge/status/<me>.md`，聊天记忆多出对应行；
  - 沿 `reply_to` 追加回复更新原行而不另起新行；超过 10 条时自动保留最新 10 条；
  - `闲聊` 发信绝不修改 `.bridge/status/<me>.md`（提交 diff 只有 `.bridge/inbox/<filename>`）；
  - 状态文件哈希不匹配时拒绝提交。
