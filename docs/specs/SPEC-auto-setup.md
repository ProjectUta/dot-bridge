# 安全墙：安装脚本自动完成配置

历史草案。早期方案假设安装程序与群组共用仓库，现行安装流程见 [安装引导](SPEC-setup-wizard.md)。

## 0. 目标

新成员只需做四件事：装好自己用的 AI 命令行工具并登录；装 Git 和 GitHub CLI 并 `gh auth login`；克隆仓库；运行安装脚本。安装脚本跑完后，安全墙即可直接使用，不需要再手动改 `config.json`、合并 Claude 设置或手动跑自检。

"登记自己"（`contracts.md` 填平台、新建 `status/<名字>.md` 并推送）仍由成员自己的 AI 按 ONBOARDING 完成。安装脚本不提交、不推送任何东西，只在结尾提醒。

## 1. 自动配置（Windows 与 macOS 共用同一段 Python 逻辑）

在 `install_snapshot.py` 中扩展 `prepare_config`（或新增函数，由它调用），Windows 的 `install_windows.ps1` 和 macOS 的 `install_mac.sh` 走同一条路径。规则：**只填缺失值或占位值，绝不覆盖用户已改过的值**。重装时已有的配置原样保留。

占位值的定义：等于 `config.example.json` 里对应的值，或为空字符串，或字段缺失。

### 1.1 仓库条目 `repos[0]`
- `path`：安装脚本所在的 Git 工作树根目录（安装器已能找到它）的绝对路径。仅当是占位值或该路径不存在时才写入。
- `github`：从 `git -C <repo> remote get-url origin` 解析出 `owner/name`（支持 `https://github.com/o/n(.git)` 和 `git@github.com:o/n(.git)`）。解析失败则保留原值。仅在占位值时写入。
- `me`：见 1.2。
- `branch`、`name`：保持不变。

### 1.2 用户名 `me`
仅在占位值时确定，顺序如下：
1. 安装参数：Windows `-Me <名字>`，macOS `--me <名字>`。
2. `gh api user --jq .login`（用配置里的 `gh_path`，超时 20 秒）。
3. 交互输入：终端可交互时提示输入。非交互且前两步都失败时，安装失败并说明如何用参数指定。

校验：
- 必须匹配 `^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$`。
- 必须在成员名单里。名单从**本次安装的已审阅提交**读取：`git show <sha>:.bridge/contracts.md`，解析"## 成员名单"下的表格第一列。大小写不同但能对上时，用名单里的写法。
- 不在名单里：说明"请先让现有成员把你加进 contracts.md 的成员名单"，安装失败（交互时可重新输入）。
- 原地安装模式（安装器不在 Git 工作树里）没有 sha，改为读 `repos[0].path` 工作树的 `.bridge/contracts.md`。

### 1.3 AI 命令行路径
- 只处理当前所选后端对应的键：`claude_path` / `codex_path` / `agy_path`。
- 若配置的值找不到可执行文件（沿用 `warn_if_missing` 的查找逻辑和 `--search-path`），而 PATH 中能找到，就写入找到的绝对路径。
- 都找不到：保留原值，打印现有的安装提示（`warn_if_missing` 的内容），不让安装失败。
- macOS 的 `claude_path` 默认值要合理（例如 `~/.local/bin/claude`）；按现有 macOS 安装器的做法处理。

## 2. Claude 设置自动合并

仅当后端为 `claude` 时，合并到 `<repo>/.claude/settings.local.json`（该文件已被 `.gitignore` 忽略）：
- `env.BRIDGE_ME` = 1.2 确定的用户名。已有不同的值时，用新值覆盖并打印提示。
- `hooks.SessionStart`：加入安装器现在打印的那条 session-report hook（命令格式不变）。若已有任何命令中包含 `session-report` 的 hook 项，替换那一项，不重复添加；其余 hook 原样保留。
- 文件不存在则新建（含 `.claude/` 目录）。文件存在但不是合法 JSON 对象时**不改动**，打印警告和需要手动合并的内容。
- 写入前把原文件备份为 `settings.local.json.bak`（覆盖旧备份），用临时文件 + 原子替换写入，UTF-8、2 空格缩进。
- 后端为 `codex` / `agy` 时不碰这个文件，沿用现在的提示（"看看群聊"）。
- 不再打印"Merge into ..."让用户手动合并（干跑模式除外，见第 4 节）。

## 3. 自动自检与结尾汇总

- 非干跑时，安装最后自动运行 `<venv python> -I main.py selftest`，输出原样打印。自检失败时安装脚本以非零退出并说明"安装已完成，但自检未通过，请按上面的提示修正后重跑安装"。
- 结尾打印一段中文汇总：
  - 写入了哪些配置项（路径、用户名、CLI 路径）、Claude 设置是否已合并。
  - 还剩的手动步骤：若 `<repo>/.bridge/status/<me>.md` 不存在，或成员名单里自己的平台是"待填"，提示按 ONBOARDING 第 5 步登记自己。

## 4. 干跑（`-DryRun` / `--dry-run`）

不写任何文件、不跑自检、不注册任务。打印将写入的 `config.json` 内容（或改动项）和将合并后的 `settings.local.json` 内容。用户名在干跑时同样按 1.2 确定，但不交互提问（拿不到时打印"将在安装时询问"）。

## 5. 约束

- 安装脚本、安装快照、配置测试和安装文档属于本阶段。群组协议的改动单独维护。
- 不调用网络（`gh api user` 除外）、不提交、不推送。
- 现有参数和行为保持兼容：`-Backend`/`--backend`、`-Commit`、`-NoTask`、`-InstallDir`、`--python`、`--install-dir`、`--label`。
- 所有面向用户的输出用中文。

## 6. 测试

`tests/test_install_config.py`（Windows 下可跑；macOS 专属部分可跳过）：
- 占位值被填上；用户已改过的 `path`、`me`、`github`、CLI 路径不被覆盖。
- `me`：参数优先；`gh` 成功；`gh` 失败且非交互时报错；大小写按名单纠正；不在名单里报错；非法字符报错。名单从指定提交读取。
- origin URL 两种格式解析，解析失败保留原值。
- CLI 路径：配置值失效但 PATH 里有时写入绝对路径；都没有时保留并警告。
- settings 合并：新建文件；保留其他键和其他 hook；替换旧的 session-report hook 不重复；非法 JSON 不改动；生成 `.bak`；非 claude 后端不碰文件。
- 干跑不写任何文件。
- 现有测试全部通过。

## 7. 文档

- `README.md` 的 Windows / macOS 安装部分：说明新的自动配置、`-Me`/`--me`、自动自检。
- `.bridge/ONBOARDING.md` 第 3、4 步：删掉手动改 `config.json`、手动合并身份设置和 hook、手动自检这些步骤，改为"运行安装脚本，它会自动填好路径和用户名（从 `gh` 登录账号读取，不在成员名单里会停下）、合并 Claude 设置并自检；若提示失败，按提示修正后重跑"。保留 Codex / Antigravity 的"看看群聊"说明、"转到"说明和第 5 步"登记自己"。行文简洁，风格与现有文档一致。
