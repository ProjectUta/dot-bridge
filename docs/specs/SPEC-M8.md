# M8 公开版拆分（dot-bridge）

历史方案，依据 `SPEC-multigroup.md` §10.4。当前打包流程见[贡献指南](../../CONTRIBUTING.md)。

## 0. 已定

- 公开仓：`ProjectUta/dot-bridge`，许可证 Apache-2.0（根目录 `LICENSE` 全文 + `NOTICE`）。
- 全新历史：公开仓从一个经审查的文件快照起步，不带示例群的任何提交、作者元数据或子树历史。
- 改造在多群组分支上做（示例群照常使用）；导出、审查通过后才建公开仓、推送。
- 保留计划任务名 `GroupchatSafetyWall`、Windows AppID、macOS LaunchAgent Label、默认安装目录和 `.safety-wall-install` 标记。Dot Bridge 升级时根据安装记录迁移桌面入口与登录启动项，macOS Bundle ID 使用 Dot Bridge 专属后缀。

## 1. 目标

1. 公开仓以 Dot Bridge 程序目录为根，只含：`main.py`、`swall/`、`bridge-template/`、安装 / 卸载器、`install_snapshot.py`、`install_venv.py`、requirements、`tests/`（全虚构数据）、改写后的文档、`LICENSE`、`NOTICE`、`.gitignore`、`.gitattributes`。
2. 不含任何群的信件、状态、成员名单、真实登录名 / 邮箱、本机路径、群内决定记录、内部评审、原型图和截图。
3. 从公开仓（或其 zip）全新安装能成功，装完时没有任何群，用户再通过"添加群组"加入。
4. 示例群现有安装照常升级，配置、数据、已审基准不丢。

## 2. 工作包

每包交 Codex（前端文字改动若有，另给 Antigravity），每项配"改回去就失败"的测试，只跑相关测试；全套最后由 Claude 跑。所有包都不碰仓库根目录 `.bridge/`、不起草信件。

### A. 安装器与群解耦

1. 程序来源与群分开：安装器只用所在 Git 工作树（或解压目录）定位**程序文件**，不再把它当第一个群：不从祖先仓读 `contracts.md`、不按程序 SHA 查名单、不把程序 remote 填进 `repos`、不要求"先登记自己"。
2. 程序根可以是仓库根，也可以是子目录：Windows 快照导出和 Mac 一样按"脚本所在目录相对仓库根"计算前缀，不写死子目录名；也支持没有 `.git` 的解压目录（按文件清单复制）。
3. `config.example.json` 的 `repos` 为空；全新安装后 `repos: []`，自检只查程序本身（Python、venv、gh、AI 后端），并提示"去添加群组"。
4. 已有安装升级：保留用户 `config.json` 里已有的群及其 `me`、`scope`、`path`，不用示例覆盖；收尾的名单检查只对已配置的群做，且以该群已审基准为准。
5. 钩子（`.claude/settings.local.json`）只写进用户明确关联的工作目录，不再默认写进程序所在仓库。
6. 测试：程序放在临时独立根（不在任何群仓里）全新安装成功且 `repos` 为空；在子目录布局下升级保留原配置；无 `.git` 的解压目录可装；程序仓没有 `.bridge/` 时不报错。

### B. 测试数据全部虚构

1. 删除 `tests/fixtures/inbox/` 三封真实来信，从零构造三封虚构信（虚构人名、主题、时间、提交号），覆盖原来的格式点：单收件人 / 缺省 mention / 未勾回执、多人部分已读、`mention: 否`。`test_three_real_inbox_letters` 改名。
2. `test_bridgeadmin`、`test_install_docs` 不再越出程序目录读群文件（`parents[2]`、`.bridge/ONBOARDING.md`）；改为自带夹具。
3. 测试里的真实登录名、评审归属、内部主题和仓库名全换成虚构数据或删掉注释。
4. README 里"把 fixtures 第一封信交给三个后端"的示例改成显式的合成文本。

### C. 代码与界面文字去群化

1. 代码注释、提示词、界面文案、`mock.js` 里的真实人名、群名、仓库名、本机路径、"某某 某日定"字样：删除或换虚构。`mock.js` 演示数据全部虚构。
2. 交接提示（三语）不再写死"推送到 main"，改为该群配置的分支，并按 Dot Bridge 的预览确认流程描述。
3. 安装链接：`INSTALL_URL_PLACEHOLDER` 换成常量 `https://github.com/ProjectUta/dot-bridge`（集中一处）；邀请评论、预览、文档一致。
4. 更新源默认值（M7 才实现）在文档里写 `ProjectUta/dot-bridge`。

### D. 文档

1. 改写：`README.md`（从公开版安装 → 添加群组 → 确认桥 → 可选关联工作目录 → 退出群）、`SPEC.md`、`docs/API-client-v2.md`、公开版 `docs/specs/SPEC-multigroup.md`（只留行为与接口，去掉决定记录、分工、排期）、`docs/icon/make_icon.py` 用法。
2. 原样保留：`docs/icon/make_tray_icons.py`、`docs/icon/dotbridge-vase.json`。
3. 其余 45 个文档文件、`SPEC-M8.md`、排查报告不导出（留在示例群）。
4. 新增 `LICENSE`（Apache-2.0 全文）、`NOTICE`（`Copyright 2026 ProjectUta contributors`）。`.gitignore` 补 `config.json`、`data/`、`venv/`、安装暂存、`.claude/settings.local.json*`。

### E. 导出与审查（Claude）

1. `release-manifest.txt`（留在示例群，不导出）：显式列出要导出的文件 / 目录；导出脚本按它复制到一个全新目录并 `git init`，生成唯一的初始提交（作者用组织统一身份，由用户定）。
2. 导出后全文检查成员登录名、私有仓库名、本机路径和个人邮箱等禁用内容。图片文件逐个人工检查，确认历史只有一个提交。
3. 在导出目录跑全套测试（Windows；Mac 请 成员 B），并从导出目录做一次全新安装。
4. 用户审过后：建 `ProjectUta/dot-bridge`（先私有，用户确认后再公开），推送。

### F. 过渡（导出之后）

1. 公开仓发布后只在 dot-bridge 开发。示例群转为普通群（scope 为 bridge）。已装用户按 §10.4 通过过渡版本迁移。
2. 更新源切换属于 M7。

## 3. 顺序

A → B（可与 A 并行，文件不重叠时）→ C → D → E → F。每包完成后 Claude 审 diff、跑相关测试；E 前跑一次全套。
