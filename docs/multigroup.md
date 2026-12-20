# Dot Bridge 多群组

一个 Dot Bridge 可以管理多个 GitHub 仓库。每个仓库的 `.bridge/` 是一个群的桥，存放群协议、成员名单、信件和个人档案。群组共用审核窗口和通知信箱。

## 群键与审核范围

| 配置字段 | 含义 |
| --- | --- |
| `key`、`github` | GitHub 返回的 `owner/name`，保留大小写，如 `example-org/team-chat`。同一群键只添加一次 |
| `label` | 本机显示名，默认取仓库名，可以重名。接口传回原群键 |
| `branch` | 收发使用的分支，默认 `main`。可用 `--branch` 指定已有的专用分支 |
| `me` | 本群身份，默认使用 `gh` 登录名，大小写与名单对齐 |
| `path` | Dot Bridge 管理的独立克隆，位于 `data/groups/<群键摘要>/repo` |
| `workdir` | 可选的用户工作目录 |
| `scope` | 新群为 `bridge`，只审核 `.bridge/**`。`repo` 审核整个仓库。旧配置缺此字段时按 `repo` 处理 |

`bridge` 范围内，桥外的项目变更不产生告警，也不进入差异解读。Dot Bridge 经 HTTPS 克隆目标分支，只稀疏检出已审的 `.bridge/`。审核范围不限制仓库的读取权限，Git 对象中仍可能包含项目文件。

## 添加与加入

1. 在侧边栏选「添加群组」，或运行 `main.py add-group <链接或群键> [--branch 分支] [--me 成员名] [--workdir 工作目录] [--dry-run]`。支持 GitHub HTTPS、SSH（`git@github.com:owner/name.git`）和群键。预检查询权限和远端内容，不保存群组或发送请求。
2. Dot Bridge 核对仓库和推送权限。无法读取时停止。目标分支缺少 `.bridge/PROTOCOL.md` 时返回 `no_bridge`。`.bridge/VERSION` 为单行整数，缺失按 `1` 处理。无法识别版本时只读，提示更新 Dot Bridge。
3. 确认加入已有桥后，首次扫描把整份桥列为待审，单列成员名单。确认前或处于只读状态时，Dot Bridge 不分析信件、不发信。若没有推送权限，Dot Bridge 会在你确认加入后，在最近一次涉及桥的提交下留言请求写权限。仓库读者可见，发送失败后后台重试。
4. 有写权限但尚未在群时，Dot Bridge 核对账号、协议版本和已审名单。已审提交必须是远端当前提交的祖先或该提交本身，且两者的 `contracts.md` 对象相同。缺少基准或名单有变化时等待审核，下次查询再试。通过后只追加或恢复本人的名单行，登记本机平台，成功后收到 `joined_group` 通知。

### 创建桥

有推送权限时可用 `main.py create-bridge <群键>` 预览。模板生成 `.bridge/` 下的 `PROTOCOL.md`、`TEMPLATE.md`、`contracts.md`、`README.md`、`VERSION` 和 `inbox/`、`archive/`、`status/` 占位文件。初始名单只有创建者。

默认只提交桥内文件。显式选择 `--agents-line` 才在仓库根目录的 `AGENTS.md` 追加协议提示，预览单列该文件全文。确认时重新生成并核对预览哈希，推送成功后用新提交建立已审基准。若本机登记失败，用 `add-group` 加入已建好的桥。

### 关联工作目录

加入时可选目录，也可稍后在侧边栏群名旁“⋯”菜单的“工作目录…”里关联、更改或解除（只读群也可以），或运行 `main.py link-workdir <群键> <工作目录>`。Dot Bridge 核对 `origin` 和目录边界。信件提醒打开时（分析后端是 Claude 时默认打开，卡片上可以勾掉），在关联目录的 `.claude/settings.local.json` 中合并 `BRIDGE_ME` 和 SessionStart 钩子，并让 Git 忽略它和它的备份；设置里打开“工作目录里的 AI 交接说明”时另写 `CLAUDE.local.md`。交给正在运行的会话要的三条钩子（SessionStart 登记会话、UserPromptSubmit 领取交接单、SessionEnd 注销会话）只在转交对话框里勾上“在这个文件夹的会话里带进交接单”时才写，卡片上同一个勾可以关。解除关联、退群和卸载都照记录收回（那里还没被会话领取的交接单当场撤回）。会话报告指向 Dot Bridge 克隆中的已审副本。收发无需关联工作目录。

## 邀请与授权

管理员用 `main.py invite <群键> <登录名>` 预览。Dot Bridge 检查账号、当前名单、协作者和仓库所有者类型，确认时复核并发送 GitHub 邀请，在本机记录待办。邀请方不代填名单。

- **组织仓库**先邀请为只读协作者（`invited`）。接受后发送一次带安装说明的 @ 提醒，进入 `accepted`。对方在 Dot Bridge 确认加入后，邀请方核对本次待办、评论作者和请求标记，匹配才授予写权限。
- **个人仓库**邀请接受后即有写权限（待办为 `accepted_write`）。确认接受并发送安装提醒后结束待办。
- 邀请被拒或过期时清除待办并通知。加入请求的前三行依次为 `sage-join-request v1`、完整群键和「我已安装 Dot Bridge，请求写权限」。为了兼容旧客户端，发送时沿用原首行，读取时也接受 `dotbridge-join-request v1` 和 `dot-bridge-join-request v1`。

## 查询与通知

按本地时间每天 **00:00 和 12:00** 各查询一次邀请、加入请求、权限和公告。有邀请待办、已发请求等待写权限或名单登记待重试时，每 **30 分钟** 查询一次。开机或恢复联网后随扫描补查，失败不计为成功，两次尝试至少相隔 30 分钟。信件独立扫描，打开信箱只读取本机记录。

信箱按时间倒序列出最近 30 天的通知，未读数只统计这段时间。历史最多保留 500 条，可单条或全部标为已读。新通知最多提醒一次，免打扰时静默。通知已读不改变信件回执。通知字段和分页接口见[窗口 API](API-client-v2.md#群组管理)。

## 管理员公告

在通知面板选「发公告」，选择 1 至 20 个不同的可写群，输入 1 至 2000 个字符的纯文本，禁止 NUL。群列表的管理员权限缓存 24 小时，可手动刷新。CLI 每次发一个群，使用 `main.py announce <群键> --file <UTF-8 文件> [--confirm <预览哈希>]`。

预览逐群检查管理员权限。确认时核对正文、群键和哈希，复核权限后分别在各群最近涉及桥的提交下评论。为兼容旧客户端，发送时首行仍为 `sage-notice v1`。读取时也接受 `dotbridge-notice v1` 和 `dot-bridge-notice v1`。第二行为完整群键，空一行后放正文。部分失败时用同一预览重试，仅补发缺失的评论。响应丢失时按提交、作者和全文核对。

接收端检查最近 30 天内的评论，按群键和评论 ID 去重，核验作者管理员权限。本人公告直接标为已读。其他管理员的公告保留原文和作者，分析器只接收正文和作者，每群每次查询最多分析三条。摘要最多 80 字，中高风险或分析失败均显示警示。

#### `admin_groups(refresh=False)`

```json
{"args": [], "result": {"ok": true, "groups": [{"group": "example-org/team-chat", "label": "项目群", "admin": true}]}}
```

#### `announce_preview(groups, text)`

```json
{"args": [["example-org/team-chat"], "周五开会"], "result": {"ok": true, "groups": [{"group": "example-org/team-chat", "label": "项目群", "preview_hash": "<单群哈希>"}], "text": "周五开会", "preview_hash": "<组合哈希>"}}
```

#### `announce_send(groups, text, preview_hash)`

```json
{"args": [["example-org/team-chat"], "周五开会", "<组合哈希>"], "result": {"ok": true, "results": [{"group": "example-org/team-chat", "ok": true}]}}
```

部分失败时顶层 `ok` 为 `false`，`results` 中失败群带有 `error`。整批校验失败时返回顶层 `error`。预览后公告或群的状态有变化时另带 `code: "preview_changed"`（单群失败时在 `results` 的那一项里），需要重新预览。

## 退出与成员状态

在群菜单选「退出群」，或用 `main.py leave-group <群键>` 预览，核对后追加 `--confirm <预览哈希>`。可写群只把本人名单行的平台改为「已退出（YYYY-MM-DD）」，推送成功后清理本机群配置、状态、设置、队列、交接单和专用克隆。只读、本人不在名单或已退出时仅清理本机。关联工作目录及其设置、GitHub 仓库权限均保留。

首次审核建立名单基准。之后确认名单变化会生成入群或退群通知。平台为「待填」或以「已退出」开头的成员不参与收件人选择、全体展开、@、回执计数和归档判断。历史信件仍按完整名单解析，已退出身份标记为 `departed`。

## 群间隔离

- 按群键隔离身份、已审提交、名单、版本、信件、星标、备注、缓存和投递锁。一次分析或一份交接单只含一个群的材料。
- 由配置确定仓库和目标分支。链接和工作目录按不可信输入校验。常规桥写入只能涉及本群 `.bridge/` 下的文件。
- 全局扫描锁防止重复扫描。单群认证、拉取或解析失败时记录该群错误，继续处理其他群。提醒模式可按群覆盖全局设置。
