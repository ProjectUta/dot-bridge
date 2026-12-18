(function () {
  "use strict";

  var HTTPS_PREFIX = "https:" + "//";
  var API_FORMATS = {
    "api-openai": { name: "OpenAI Chat Completions", base: HTTPS_PREFIX + "api.openai.com/v1", path: "/chat/completions" },
    "api-anthropic": { name: "Anthropic Messages", base: HTTPS_PREFIX + "api.anthropic.com/v1", path: "/messages" },
    "api-gemini": { name: "Gemini generateContent", base: HTTPS_PREFIX + "generativelanguage.googleapis.com/v1beta", path: "/models/{model}:generateContent" }
  };
  var STEP_IDS = ["prefs", "tools", "github", "ai", "finish"];

  var STRINGS = {
    zh: {
      page_title: "Dot Bridge · 安装引导",
      rail_subtitle: "安装引导",
      rail_theme: "主题",
      rail_aria: "安装步骤",
      progress_aria: "引导进度",
      ai_mode_aria: "AI 后端方式",
      theme_toggle_light: "当前深色主题，点击切换浅色",
      theme_toggle_dark: "当前浅色主题，点击切换深色",
      mock_state_label: "预览状态（仅浏览器）",
      recheck: "重新检测",
      rechecking: "检测中…",
      back: "上一步",
      next: "下一步",
      finish: "完成",
      later: "稍后再说",
      cancel: "取消",
      confirm: "确认",
      close: "关闭",
      copy: "复制",
      copied: "已复制",
      copy_failed: "复制失败，请手动选中复制",
      fix_now: "去处理",
      none_val: "-",
      days_unit: " 天",
      req_badge: "必需",
      opt_badge: "可选",
      active_key: "请先选择其他后端或确认跳过，再删除当前密钥。",
      cli_restart: "完成后请点击“重新检测”。",
      gh_offline: "无法验证 GitHub 登录。请检查网络后重新检测。",
      gh_fix: "请修复系统凭据库。在终端退出此共享账号，再重新检测、登录并复查。不要展示令牌或 hosts.yml 内容。",
      setup_failed: "操作失败，请重新检测后重试。",
      detecting: "正在检测 Git、GitHub CLI 和登录状态…",
      status_unknown: "未检测",
      check_failed_hint: "这次检测没有成功。点右上角“重新检测”再试。",
      status_ready: "已就绪",
      status_missing: "未就绪",
      status_optional: "可选",
      step_names: ["使用偏好", "Git 与 gh", "登录 GitHub", "AI 后端", "完成"],
      step_titles: [
        "使用偏好",
        "Git 与 GitHub CLI",
        "登录 GitHub",
        "AI 后端",
        "安装检查与完成"
      ],
      step_descs: [
        "先设置界面语言、默认转交软件与工作文件夹，后续随时可在设置中修改。",
        "Dot Bridge 使用独立的私有 Git 与 GitHub CLI，不修改系统 PATH 与全局 Git 配置。",
        "登录 GitHub 账号以便收发群聊信件，并确认用于提交的署名信息。",
        "选择本机已有的 AI 命令行工具或模型 API，也可以暂时跳过 AI 分析。",
        "核对全部必需项与内置运行时版本；必需项全部通过后即可完成引导。"
      ],
      step_meta_done: "已完成",
      step_meta_pending: "待配置",
      step_meta_ready: "已就绪",
      step_meta_needed: "需要处理",
      step_meta_skipped: "已跳过",
      /* Step 1 */
      pref_lang_label: "界面语言",
      pref_lang_hint: "切换后立即生效，引导页面与 Dot Bridge 主界面都会按所选语言显示。",
      pref_handoff_label: "转交给哪个软件",
      pref_handoff_hint: "仅列出本机检测到的桌面应用或 CLI；稍后可随时在设置中修改。",
      pref_handoff_none: "暂不设置",
      pref_handoff_none_hint: "当前未检测到可用的桌面应用或 CLI，将默认设为暂不设置，后续可在设置中修改。",
      pref_handoff_saved: "已保存",
      pref_handoff_auto: "自动推荐",
      pref_workdir_label: "默认工作文件夹（可选）",
      pref_workdir_placeholder: "留空，或填绝对路径",
      pref_workdir_hint: "请选择 GitHub 仓库的克隆根目录。添加匹配的群组时才会预填，此处不改动文件。",
      pref_workdir_choose: "选择文件夹…",
      pref_workdir_picker_unavailable: "当前环境暂不支持选择文件夹对话框，请直接在上方输入框手动输入路径。",
      pref_workdir_picker_failed: "无法打开文件夹选择窗口，请直接在上方输入框手动输入路径。",
      pref_workdir_clear: "清空",
      pref_saving: "保存中…",
      pref_save_fail: "没有保存成功，请再试一次。",
      /* Step 2 */
      tools_isolation_note: "所有下载均来自官方固定版本并核对 SHA-256，仅解压到 Dot Bridge 安装目录的 runtime/，不修改系统 PATH，卸载时可一并清理。",
      tool_git_title: "Git",
      tool_gh_title: "GitHub CLI (gh)",
      tool_ok: "已就绪",
      tool_missing: "未安装",
      tool_unusable: "不可用",
      tool_installing: "安装中",
      tool_private_tag: "Dot Bridge 专用",
      tool_system_tag: "系统已装",
      tool_version: "版本",
      tool_release_date: "上游发布日期",
      tool_age: "已发布天数",
      tool_update_hint: "已满 90 天，建议更新 Dot Bridge",
      tool_dl_source: "官方来源",
      tool_dl_version: "固定版本",
      tool_dl_archive: "安装包文件名",
      tool_dl_size: "预计大小",
      tool_dl_url: "官方下载地址",
      tool_dl_unsupported: "当前平台暂不支持自动下载此工具，请手动安装满足最低版本要求后点击重新检测。",
      tool_install_btn: "一键安装",
      tool_cancel_btn: "取消安装",
      tool_cancelling: "正在取消…",
      tool_dl_confirm_title: "确认下载并安装 ",
      tool_dl_confirm_intro: "即将从以下官方地址下载固定版本，核对 SHA-256 后安装到 Dot Bridge 私有目录 runtime/：",
      tool_dl_confirm_btn: "确认下载并安装",
      tool_install_ok: "安装完成并已通过自检",
      tool_install_cancelled: "已取消安装，未保留临时文件",
      tool_install_fail: "安装失败",
      phase_starting: "准备中…",
      phase_download: "正在下载…",
      phase_verify: "正在核对 SHA-256…",
      phase_extract: "正在解压…",
      phase_check: "正在自检入口与版本…",
      phase_publish: "正在写入私有目录…",
      phase_done: "已完成",
      phase_cancelled: "已取消",
      phase_failed: "失败",
      bytes_unknown: "已下载 ",
      /* Step 3 */
      gh_need_tool: "请先在上一步准备好 Git 和 GitHub CLI (gh)，再登录 GitHub。",
      gh_auth_title: "GitHub 账号",
      gh_logged_in: "已登录",
      gh_logged_out: "未登录",
      gh_need_attention: "需处理",
      gh_auth_desc_in: "当前已复用本机 GitHub CLI 登录账号，添加群组时将默认使用该身份。",
      gh_auth_desc_out: "点击下方按钮启动 GitHub 浏览器设备授权；完成后将自动重新检测账号。",
      gh_account_label: "GitHub 账号（默认身份）",
      gh_cred_store_label: "凭据存储",
      gh_cred_store_ok: "系统凭据库（安全）",
      gh_login_btn: "登录 GitHub",
      gh_retry_btn: "重新登录 GitHub",
      gh_logging_in: "授权中…",
      gh_cancel_btn: "取消登录",
      gh_cancelling: "正在取消…",
      gh_login_cancelled: "已取消 GitHub 登录",
      gh_shared_note: "Dot Bridge 要求 gh 使用系统凭据库。此登录与本机其他 gh 共用，卸载后仍会保留。",
      gh_confirm_title: "确认登录 GitHub",
      gh_confirm_body: "即将调用 GitHub CLI 进行浏览器设备授权。请注意：",
      gh_confirm_points: [
        "登录与本机其他 gh 共用。若 gh 将令牌保存为明文，须先修复凭据存储才能完成设置。",
        "GitHub CLI 的协议设置可能会同步为 HTTPS。",
        "卸载 Dot Bridge 时不会删除此 GitHub 登录。"
      ],
      gh_confirm_btn: "开始浏览器登录",
      gh_device_heading: "请在浏览器中输入以下一次性验证码",
      gh_copy_code: "复制验证码",
      gh_copy_url: "复制验证地址",
      gh_device_warn: "切勿将验证码交给助手。",
      gh_device_note: "已尝试在默认浏览器打开 GitHub 验证页面；若未自动打开，可复制上方地址前往验证。离开此阶段后验证码会立即清除。",
      gh_phase_starting: "正在启动设备授权…",
      gh_phase_device: "等待你在浏览器完成授权…",
      gh_phase_recheck: "授权已返回，正在核对登录状态与提交身份…",
      gh_login_done: "GitHub 登录成功",
      gh_login_fail: "GitHub 登录失败",
      gh_identity_title: "Git 提交身份",
      gh_identity_ok: "已就绪",
      gh_identity_missing: "缺失",
      gh_id_name: "提交姓名 (user.name)",
      gh_id_email: "提交邮箱 (user.email)",
      gh_id_source: "身份来源",
      gh_id_src_imported: "从全局 Git 配置导入",
      gh_id_src_github: "来自 GitHub 账号",
      gh_id_src_missing: "未设置",
      gh_identity_missing_note: "还没有 Git 提交姓名与邮箱。登录 GitHub 后会自动补全。",
      gh_identity_recheck_note: "还没有 Git 提交姓名与邮箱。点右上角“重新检测”再取一次。",
      /* Step 4 */
      ai_choice_cli_title: "订阅（CLI）",
      ai_choice_cli_desc: "使用本机已有的 AI 命令行工具和你的订阅登录，无需单独的 API 密钥。",
      ai_choice_api_title: "模型 API",
      ai_choice_api_desc: "填写服务商提供的接口地址、模型名和密钥，支持官方服务和兼容接口。",
      ai_mode_ready_count: " 个可用",
      ai_mode_none_ready: "暂未就绪",
      ai_mode_configured_count: " 个已配置",
      ai_mode_none_configured: "暂未配置",
      ai_cli_heading: "命令行 AI 工具",
      ai_cli_recheck_hint: "已在终端登录？请点击右上角“重新检测”。",
      ai_cli_none_found: "本机没有检测到可用的 AI 命令行工具。可以使用 API 密钥，或先跳过，以后在设置里修改。",
      ai_cli_logged_in: "已登录",
      ai_cli_not_logged_in: "未登录",
      ai_cli_login_unknown: "登录状态需确认",
      ai_cli_login_btn: "在终端中登录",
      ai_cli_use_btn: "设为默认",
      ai_cli_current_tag: "当前默认",
      ai_cli_confirm_login_title: "确认在终端中登录 ",
      ai_cli_confirm_intro: "Dot Bridge 不会在后台静默运行命令。确认后将打开一个新的终端窗口并执行以下命令：",
      ai_cli_confirm_btn: "打开终端运行",
      ai_cli_opened_toast: "已请求打开终端，完成后请点击“重新检测”",
      ai_api_billing_note: "请使用可信的接口。服务商会收到待分析的信件、上下文和改动，可能按用量收费。",
      ai_api_saved_tag: "已保存（{tail}）",
      ai_api_unsaved_tag: "未配置",
      ai_api_delete_btn: "删除密钥",
      ai_api_key_label: "API 密钥",
      ai_api_key_placeholder: "输入 API 密钥",
      ai_api_key_hint: "密钥仅保存在系统凭据库。更换地址或接口格式后，请重新输入密钥。",
      ai_api_model_label: "模型名称",
      ai_api_url_label: "接口地址（Base URL）",
      ai_api_protocol: "接口格式",
      ai_api_url_hint: "HTTPS 地址填到版本号即可。程序会自动追加 {path}。",
      ai_api_model_required: "请填写服务商提供的模型名。",
      ai_api_no_secret: "请勿在地址或模型名中填写密钥。",
      ai_api_stored_key: "留空可用已保存的密钥测试连接",
      ai_api_replace: "保存将替换此格式原有的地址、模型和密钥。",
      ai_api_test_btn: "测试连接",
      ai_api_testing: "测试中…",
      ai_api_save_btn: "保存配置",
      ai_api_saving: "保存中…",
      ai_api_test_ok: "连接测试成功",
      ai_api_save_ok: "密钥已存入系统凭据库，模型和地址已保存到 config.json。",
      api_reset: "恢复官方地址",
      api_destination: "请确认密钥的目标主机",
      ai_api_err_need_key: "请先输入 API 密钥。",
      ai_api_err_https: "请填写 HTTPS 基础地址，不含账号、查询参数、片段或末尾的接口路径。",
      ai_api_delete_title: "删除已保存的 API 密钥",
      ai_api_delete_body: "将删除此接口格式已保存的密钥，保留模型名和地址。确认删除吗？",
      ai_api_delete_confirm: "确认删除",
      ai_api_deleted_toast: "已删除该接口格式的密钥",
      ai_default_title: "默认 AI 分析后端",
      ai_default_desc: "请选择 Dot Bridge 分析来信时默认使用的后端：",
      ai_default_current: "当前默认：",
      ai_backend_switched: "默认 AI 后端已更新",
      ai_skip_desc: "也可以先不用 AI 分析，之后随时在设置中开启。",
      ai_skip_btn: "暂时跳过（不用 AI 分析）",
      ai_skip_active_title: "当前已选择：不使用 AI 分析",
      ai_skip_active_body: "本地安全检查仍会照常执行并拦截，转交信件将标注“未经 AI 分析”。你随时可以在下方或设置中启用 AI 分析。",
      ai_skip_dialog_title: "确认暂时跳过 AI 分析？",
      ai_skip_dialog_points: [
        "不进行 AI 分析，也不会弹出分析结果卡片。",
        "不依赖 AI 的本地检查（成员名单、改动范围、仓库告警、协议版本、回执还原）仍会照常执行并拦截。",
        "转交给其他软件的信件与交接单开头会明确标明“未经 AI 分析，请自己核对内容”。",
        "之后随时可以在 Dot Bridge 设置中切换回 CLI 或 API 后端。"
      ],
      ai_skip_dialog_confirm: "确认跳过（不用 AI 分析）",
      /* Step 5 */
      finish_checklist_title: "环境与配置核对",
      finish_ready_yes: "全部必需项已通过",
      finish_ready_no: "仍有必需项未通过",
      finish_runtime_title: "内置运行时版本与发布日期",
      finish_age_title: "建议更新 Dot Bridge",
      finish_age_body: "检测到部分内置运行时的上游发布日期已满 90 天，建议尽快更新 Dot Bridge 以获取最新安全修复。",
      rt_col_name: "组件",
      rt_col_version: "版本",
      rt_col_date: "上游发布日期",
      rt_col_age: "距今",
      rt_age_warn: "（满 90 天建议更新）",
      sum_python: "Python 运行时",
      sum_git: "Git",
      sum_gh: "GitHub CLI (gh)",
      sum_github: "GitHub 登录",
      sum_identity: "Git 提交身份",
      sum_ai: "AI 分析后端",
      sum_prefs: "使用偏好",
      sum_ai_unselected: "尚未选择（可在 AI 后端步骤选择或暂时跳过）",
      sum_ai_skipped: "不使用 AI 分析（已跳过，可随时在设置中更改）",
      sum_prefs_detail: "语言：{lang} · 转交：{handoff} · 默认工作文件夹：{workdir}",
      sum_workdir_empty: "未设置",
      footer_finish_blocked: "需先完成全部必需项才能点击完成",
      footer_ai_blocked: "先选一个默认 AI，或暂时跳过",
      finish_done_title: "安装引导已完成",
      finish_done_body: "所有必需项均已就绪。现在可以关闭此引导窗口并打开 Dot Bridge 添加群组。",
      later_unsaved_hint: "点“稍后再说”或右上角的关闭键将不保存这些更改，直接关闭引导。",
      window_minimize: "最小化安装引导",
      window_close: "关闭安装引导，稍后再继续",
      window_minimize_failed: "无法最小化安装引导",
      dev_title: "我的设备",
      dev_pill_found: "发现已有设备",
      dev_pill_waiting: "等待连接",
      dev_pill_reset: "已重置",
      dev_repo_label: "设备仓库",
      dev_name_label: "这台电脑的名称",
      dev_name_hint: "1 至 40 个可显示字符，用于区分不同电脑。",
      dev_name_invalid: "请填写 1 至 40 个可显示字符。",
      dev_join_btn: "连接这台电脑",
      dev_skip_btn: "跳过",
      dev_reset_link: "旧设备都不在身边？重置设备名单",
      dev_join_confirm_title: "连接这台电脑",
      dev_join_confirm_intro: "发送连接请求后，两台电脑将显示同一个 6 位配对码。",
      dev_join_confirm_btn: "发送连接请求",
      dev_existing_label: "已有设备",
      dev_code_heading: "连接请求已发送，等待另一台电脑收到",
      dev_code_hint: "在另一台电脑的「我的设备」里核对这 6 位数字，一致后点「允许」。你可以继续完成安装。",
      dev_join_sending: "正在发送连接请求…",
      dev_connected: "已连接，可以互发消息了",
      dev_pill_disconnected: "已断开",
      dev_pill_not_connected: "未连接",
      dev_reconnect: "重新连接",
      dev_reset_confirm_title: "确认重置设备名单",
      dev_reset_old_heading: "以下旧设备将全部失效：",
      dev_reset_confirm_btn: "确认重置设备名单",
      dev_reset_done: "已重置设备名单，本机已启用「我的设备」。"
    },
    en: {
      page_title: "Dot Bridge · Setup",
      rail_subtitle: "Setup",
      rail_theme: "Theme",
      rail_aria: "Setup steps",
      progress_aria: "Wizard progress",
      ai_mode_aria: "AI backend mode",
      theme_toggle_light: "Dark theme active, click for light",
      theme_toggle_dark: "Light theme active, click for dark",
      mock_state_label: "Mock state (browser)",
      recheck: "Re-check",
      rechecking: "Checking…",
      back: "Back",
      next: "Next",
      finish: "Finish",
      later: "Later",
      cancel: "Cancel",
      confirm: "Confirm",
      close: "Close",
      copy: "Copy",
      copied: "Copied",
      copy_failed: "Copy failed. Select and copy manually.",
      fix_now: "Configure",
      none_val: "-",
      days_unit: " days",
      req_badge: "Required",
      opt_badge: "Optional",
      active_key: "Choose another backend or confirm Skip before deleting the active key.",
      cli_restart: "Click Re-check when done.",
      gh_offline: "Cannot verify GitHub sign-in. Check your connection and re-check.",
      gh_fix: "Repair or unlock the system credential store. Sign out of this shared account in a terminal, re-check, sign in and re-check. Never display tokens or hosts.yml contents.",
      setup_failed: "Operation failed. Re-check and try again.",
      detecting: "Checking Git, GitHub CLI and your sign-in…",
      status_unknown: "Not checked",
      check_failed_hint: "This check did not succeed. Click Re-check at the top right to try again.",
      status_ready: "Ready",
      status_missing: "Not ready",
      status_optional: "Optional",
      step_names: ["Preferences", "Git & gh", "GitHub sign-in", "AI backend", "Finish"],
      step_titles: [
        "Preferences",
        "Git & GitHub CLI",
        "Sign in to GitHub",
        "AI backend",
        "Summary and finish"
      ],
      step_descs: [
        "Choose your interface language, default handoff target, and optional default working folder.",
        "Dot Bridge uses isolated private copies of Git and GitHub CLI without modifying your system PATH or global Git config.",
        "Sign in to GitHub to send and receive group letters, and verify your Git commit identity.",
        "Choose an AI command-line tool already on this device or a model API, or skip AI analysis for now.",
        "Review all required checks and bundled runtime versions before finishing setup."
      ],
      step_meta_done: "Done",
      step_meta_pending: "Pending",
      step_meta_ready: "Ready",
      step_meta_needed: "Action needed",
      step_meta_skipped: "Skipped",
      /* Step 1 */
      pref_lang_label: "Interface language",
      pref_lang_hint: "Applies immediately across this wizard and Dot Bridge.",
      pref_handoff_label: "Handoff target",
      pref_handoff_hint: "Only desktop apps and CLIs detected on this device are listed. You can change this later in Settings.",
      pref_handoff_none: "Not set",
      pref_handoff_none_hint: "No available desktop app or CLI was detected yet. Leaving unset for now; you can change this in Settings later.",
      pref_handoff_saved: "Saved",
      pref_handoff_auto: "Recommended",
      pref_workdir_label: "Default working folder (optional)",
      pref_workdir_placeholder: "Leave empty, or a full path",
      pref_workdir_hint: "The root folder of a GitHub clone. It is suggested when you add a matching group. Nothing is changed here.",
      pref_workdir_choose: "Choose folder…",
      pref_workdir_picker_unavailable: "Folder picker is unavailable here. Enter the folder path manually above.",
      pref_workdir_picker_failed: "Could not open the folder picker. Enter the folder path manually above.",
      pref_workdir_clear: "Clear",
      pref_saving: "Saving…",
      pref_save_fail: "Not saved. Please try again.",
      /* Step 2 */
      tools_isolation_note: "Downloads use pinned official releases verified with SHA-256 and extract only into Dot Bridge's private runtime/ directory. Uninstall can remove the private tools. System PATH stays unchanged.",
      tool_git_title: "Git",
      tool_gh_title: "GitHub CLI (gh)",
      tool_ok: "Ready",
      tool_missing: "Not installed",
      tool_unusable: "Not usable",
      tool_installing: "Installing",
      tool_private_tag: "Dot Bridge only",
      tool_system_tag: "System",
      tool_version: "Version",
      tool_release_date: "Upstream release date",
      tool_age: "Age",
      tool_update_hint: "More than 90 days old. Updating Dot Bridge is recommended.",
      tool_dl_source: "Source",
      tool_dl_version: "Pinned version",
      tool_dl_archive: "Archive",
      tool_dl_size: "Estimated size",
      tool_dl_url: "Download URL",
      tool_dl_unsupported: "Automatic download is not supported on this platform. Install a compatible version manually and click Re-check.",
      tool_install_btn: "Install",
      tool_cancel_btn: "Cancel",
      tool_cancelling: "Cancelling…",
      tool_dl_confirm_title: "Confirm download for ",
      tool_dl_confirm_intro: "Dot Bridge will download the pinned official archive below, verify its SHA-256 hash, and install it privately under runtime/:",
      tool_dl_confirm_btn: "Download and install",
      tool_install_ok: "Installed and verified",
      tool_install_cancelled: "Installation cancelled; no files kept",
      tool_install_fail: "Installation failed",
      phase_starting: "Starting…",
      phase_download: "Downloading…",
      phase_verify: "Verifying SHA-256…",
      phase_extract: "Extracting…",
      phase_check: "Running self-check…",
      phase_publish: "Publishing to runtime/…",
      phase_done: "Done",
      phase_cancelled: "Cancelled",
      phase_failed: "Failed",
      bytes_unknown: "Downloaded ",
      /* Step 3 */
      gh_need_tool: "Install Git and GitHub CLI (gh) in the previous step before signing in to GitHub.",
      gh_auth_title: "GitHub account",
      gh_logged_in: "Signed in",
      gh_logged_out: "Not signed in",
      gh_need_attention: "Attention needed",
      gh_auth_desc_in: "Reusing your active GitHub CLI login. This account is the default identity when adding groups.",
      gh_auth_desc_out: "Click below to sign in via GitHub browser device authentication. Status refreshes automatically once complete.",
      gh_account_label: "GitHub account (default identity)",
      gh_cred_store_label: "Credential storage",
      gh_cred_store_ok: "System credential store",
      gh_login_btn: "Sign in to GitHub",
      gh_retry_btn: "Sign in to GitHub again",
      gh_logging_in: "Signing in…",
      gh_cancel_btn: "Cancel sign-in",
      gh_cancelling: "Cancelling…",
      gh_login_cancelled: "GitHub sign-in cancelled",
      gh_shared_note: "Dot Bridge requires gh to use the system credential store. The login is shared with other gh installations and survives uninstall.",
      gh_confirm_title: "Confirm GitHub sign-in",
      gh_confirm_body: "Dot Bridge will start GitHub CLI browser device authentication. Please note:",
      gh_confirm_points: [
        "Other gh installations share this login. If gh saves a plaintext token, you must repair credential storage to finish setup.",
        "GitHub CLI protocol settings may be set to HTTPS.",
        "Uninstalling Dot Bridge will keep this GitHub login."
      ],
      gh_confirm_btn: "Continue in browser",
      gh_device_heading: "Enter this one-time code in your browser",
      gh_copy_code: "Copy code",
      gh_copy_url: "Copy URL",
      gh_device_warn: "Never give the code to an assistant.",
      gh_device_note: "Dot Bridge tried to open GitHub in your browser. If it did not open, copy the URL above. This code clears immediately once this phase ends.",
      gh_phase_starting: "Starting device authorization…",
      gh_phase_device: "Waiting for browser authorization…",
      gh_phase_recheck: "Authorization finished, re-checking account and commit identity…",
      gh_login_done: "Signed in to GitHub",
      gh_login_fail: "GitHub sign-in failed",
      gh_identity_title: "Git commit identity",
      gh_identity_ok: "Ready",
      gh_identity_missing: "Missing",
      gh_id_name: "Name (user.name)",
      gh_id_email: "Email (user.email)",
      gh_id_source: "Source",
      gh_id_src_imported: "Imported from global Git config",
      gh_id_src_github: "From GitHub account",
      gh_id_src_missing: "Missing",
      gh_identity_missing_note: "There is no commit name and email yet. They are filled in after you sign in to GitHub.",
      gh_identity_recheck_note: "There is no commit name and email yet. Click Re-check at the top right to look again.",
      /* Step 4 */
      ai_choice_cli_title: "Subscription (CLI)",
      ai_choice_cli_desc: "Use an AI command-line tool already on this device with your subscription sign-in. No separate API key.",
      ai_choice_api_title: "Model API",
      ai_choice_api_desc: "Use a provider’s URL, model and key to connect to an official or compatible API.",
      ai_mode_ready_count: " ready",
      ai_mode_none_ready: "None ready",
      ai_mode_configured_count: " configured",
      ai_mode_none_configured: "Not configured",
      ai_cli_heading: "AI command-line tools",
      ai_cli_recheck_hint: "Signed in via terminal? Click Re-check.",
      ai_cli_none_found: "No AI command-line tool was found on this device. You can use an API key, or skip for now and change this later in Settings.",
      ai_cli_logged_in: "Signed in",
      ai_cli_not_logged_in: "Not signed in",
      ai_cli_login_unknown: "Sign-in status unknown",
      ai_cli_login_btn: "Sign in in terminal",
      ai_cli_use_btn: "Set as default",
      ai_cli_current_tag: "Default",
      ai_cli_confirm_login_title: "Sign in in terminal: ",
      ai_cli_confirm_intro: "Dot Bridge never runs commands silently in the background. Confirm to open a new terminal window running this exact command:",
      ai_cli_confirm_btn: "Open terminal",
      ai_cli_opened_toast: "Terminal requested. Click Re-check once finished.",
      ai_api_billing_note: "Your endpoint receives messages, context and changes for analysis. Use a trusted service. Usage charges may apply.",
      ai_api_saved_tag: "Saved ({tail})",
      ai_api_unsaved_tag: "Not configured",
      ai_api_delete_btn: "Delete key",
      ai_api_key_label: "API key",
      ai_api_key_placeholder: "Enter API key",
      ai_api_key_hint: "Keys stay in the system credential store. Re-enter the key after changing the URL or the API format.",
      ai_api_model_label: "Model",
      ai_api_url_label: "Base URL",
      ai_api_protocol: "API format",
      ai_api_url_hint: "Include the version prefix in the HTTPS URL. Dot Bridge adds {path} automatically.",
      ai_api_model_required: "Enter the model name provided by your service.",
      ai_api_no_secret: "Keep the key out of the URL and model name.",
      ai_api_stored_key: "Leave blank to test with the saved key",
      ai_api_replace: "Saving replaces the URL, model and key saved for this format.",
      ai_api_test_btn: "Test connection",
      ai_api_testing: "Testing…",
      ai_api_save_btn: "Save",
      ai_api_saving: "Saving…",
      ai_api_test_ok: "Connection successful",
      ai_api_save_ok: "Key saved in the system credential store. Model and endpoint saved in config.json.",
      api_reset: "Reset to official endpoint",
      api_destination: "Confirm destination host for this key",
      ai_api_err_need_key: "Enter an API key first.",
      ai_api_err_https: "Enter an HTTPS base URL without credentials, query, fragment or the operation path.",
      ai_api_delete_title: "Delete saved API key",
      ai_api_delete_body: "Delete the saved key for this API format? The model and URL will be kept.",
      ai_api_delete_confirm: "Delete key",
      ai_api_deleted_toast: "Saved key deleted",
      ai_default_title: "Default AI backend",
      ai_default_desc: "Choose which configured backend Dot Bridge should use by default for analyzing letters:",
      ai_default_current: "Default: ",
      ai_backend_switched: "Default AI backend updated",
      ai_skip_desc: "You can also skip AI analysis for now and turn it on anytime in Settings.",
      ai_skip_btn: "Skip for now (no AI analysis)",
      ai_skip_active_title: "Currently selected: No AI analysis",
      ai_skip_active_body: "Local safety checks still run and block as usual. Handed-off letters are marked as not analyzed by AI. You can turn AI analysis on below or in Settings anytime.",
      ai_skip_dialog_title: "Skip AI analysis for now?",
      ai_skip_dialog_points: [
        "No AI analysis will run and no AI analysis cards will be shown.",
        "Local checks (member list, change scope, repository warnings, protocol version, receipt restore) still run and still block.",
        "Letters and handoff files will be clearly marked: Not analyzed by AI, please verify content yourself.",
        "You can switch to a CLI or API backend anytime later in Settings."
      ],
      ai_skip_dialog_confirm: "Confirm skip (no AI analysis)",
      /* Step 5 */
      finish_checklist_title: "Setup checklist",
      finish_ready_yes: "All required checks passed",
      finish_ready_no: "Required items incomplete",
      finish_runtime_title: "Bundled runtime versions and release dates",
      finish_age_title: "Updating Dot Bridge is recommended",
      finish_age_body: "One or more bundled runtimes are 90+ days past their upstream release date. Consider updating Dot Bridge for the latest fixes.",
      rt_col_name: "Component",
      rt_col_version: "Version",
      rt_col_date: "Released",
      rt_col_age: "Age",
      rt_age_warn: " (update recommended)",
      sum_python: "Python runtime",
      sum_git: "Git",
      sum_gh: "GitHub CLI (gh)",
      sum_github: "GitHub sign-in",
      sum_identity: "Git commit identity",
      sum_ai: "AI backend",
      sum_prefs: "Preferences",
      sum_ai_unselected: "Not chosen yet (choose or skip in the AI backend step)",
      sum_ai_skipped: "No AI analysis (skipped; changeable anytime in Settings)",
      sum_prefs_detail: "Language: {lang} · Handoff: {handoff} · Working folder: {workdir}",
      sum_workdir_empty: "Not set",
      footer_finish_blocked: "Complete all required items to enable Finish",
      footer_ai_blocked: "Choose a default AI, or skip for now",
      finish_done_title: "Setup complete",
      finish_done_body: "All required items are ready. You may now close this window and start using Dot Bridge.",
      later_unsaved_hint: "Later or the close button at the top right closes Setup without saving these changes.",
      window_minimize: "Minimize Setup",
      window_close: "Close Setup and continue later",
      window_minimize_failed: "Could not minimize Setup",
      dev_title: "My Devices",
      dev_pill_found: "Existing devices found",
      dev_pill_waiting: "Waiting to connect",
      dev_pill_reset: "Reset complete",
      dev_repo_label: "Device repository",
      dev_name_label: "Name for this computer",
      dev_name_hint: "1 to 40 printable characters, to tell your computers apart.",
      dev_name_invalid: "Enter 1 to 40 printable characters.",
      dev_join_btn: "Connect this computer",
      dev_skip_btn: "Skip",
      dev_reset_link: "Old devices unavailable? Reset device list",
      dev_join_confirm_title: "Connect this computer",
      dev_join_confirm_intro: "After you send the request, both computers will show a six-digit pairing code.",
      dev_join_confirm_btn: "Send connection request",
      dev_existing_label: "Existing devices",
      dev_code_heading: "Request sent. Waiting for the other computer to receive it.",
      dev_code_hint: "In My Devices on the other computer, compare the six digits and click Allow if they match. You can continue setup.",
      dev_join_sending: "Sending connection request…",
      dev_connected: "Connected. You can send messages now.",
      dev_pill_disconnected: "Disconnected",
      dev_pill_not_connected: "Not connected",
      dev_reconnect: "Reconnect",
      dev_reset_confirm_title: "Reset the device list?",
      dev_reset_old_heading: "All old devices below will stop working:",
      dev_reset_confirm_btn: "Reset list",
      dev_reset_done: "Device list reset. This device is now active in My Devices."
    },
    ja: {
      page_title: "Dot Bridge · セットアップ",
      rail_subtitle: "セットアップ",
      rail_theme: "テーマ",
      rail_aria: "セットアップの手順",
      progress_aria: "セットアップの進行状況",
      ai_mode_aria: "AI バックエンドの方式",
      theme_toggle_light: "ダークテーマ使用中、クリックでライトへ",
      theme_toggle_dark: "ライトテーマ使用中、クリックでダークへ",
      mock_state_label: "モック状態（ブラウザ用）",
      recheck: "再検出",
      rechecking: "検出中…",
      back: "戻る",
      next: "次へ",
      finish: "完了",
      later: "後で行う",
      cancel: "キャンセル",
      confirm: "確認",
      close: "閉じる",
      copy: "コピー",
      copied: "コピーしました",
      copy_failed: "コピーできませんでした。手動で選択してください。",
      fix_now: "設定する",
      none_val: "-",
      days_unit: " 日",
      req_badge: "必須",
      opt_badge: "任意",
      active_key: "別のバックエンドを選択するかスキップを確定してからキーを削除してください。",
      cli_restart: "完了したら「再検出」を押してください。",
      gh_offline: "GitHub のログイン状態を確認できません。接続を確認し再検出してください。",
      gh_fix: "認証情報ストアを修復するか、ロックを解除してください。次に、ターミナルで共有アカウントからログアウトし、再検出、ログイン、再確認の順に行ってください。トークンや hosts.yml の内容は表示しないでください。",
      setup_failed: "操作に失敗しました。再検出してから再試行してください。",
      detecting: "Git、GitHub CLI、ログイン状態を確認しています…",
      status_unknown: "未確認",
      check_failed_hint: "今回は確認できませんでした。右上の「再検出」でもう一度お試しください。",
      status_ready: "準備完了",
      status_missing: "未完了",
      status_optional: "任意",
      step_names: ["基本設定", "Git と gh", "GitHub ログイン", "AI バックエンド", "完了"],
      step_titles: [
        "基本設定",
        "Git と GitHub CLI",
        "GitHub にログイン",
        "AI バックエンド",
        "確認と完了"
      ],
      step_descs: [
        "表示言語、引き継ぎ先ソフト、デフォルト作業フォルダーを設定します。後からいつでも変更できます。",
        "Dot Bridge 専用の Git と GitHub CLI を利用します。システム PATH やグローバル Git 設定は変更しません。",
        "グループの手紙の送受信に必要な GitHub ログインとコミット作成者情報を確認します。",
        "この端末にある AI のコマンドラインツールかモデル API を選びます。AI 分析を今はスキップすることもできます。",
        "必須項目とランタイムのバージョンを確認します。必須項目がすべて揃うと完了できます。"
      ],
      step_meta_done: "完了",
      step_meta_pending: "未設定",
      step_meta_ready: "準備完了",
      step_meta_needed: "要対応",
      step_meta_skipped: "スキップ",
      /* Step 1 */
      pref_lang_label: "表示言語",
      pref_lang_hint: "選択すると即座にこのガイドと Dot Bridge 本体に反映されます。",
      pref_handoff_label: "引き継ぎ先ソフト",
      pref_handoff_hint: "この端末で検出されたデスクトップアプリまたは CLI のみ表示します。後で設定から変更できます。",
      pref_handoff_none: "設定しない",
      pref_handoff_none_hint: "利用可能なアプリや CLI が検出されていません。「設定しない」として進め、後で設定から変更できます。",
      pref_handoff_saved: "保存済み",
      pref_handoff_auto: "おすすめ",
      pref_workdir_label: "デフォルト作業フォルダー（任意）",
      pref_workdir_placeholder: "空欄、または絶対パス",
      pref_workdir_hint: "GitHub のクローン先フォルダーを選択してください。一致するグループだけに入力候補が表示されます。ここではファイルを変更しません。",
      pref_workdir_choose: "フォルダーを選択…",
      pref_workdir_picker_unavailable: "この環境ではフォルダー選択ダイアログを利用できません。上の入力欄にパスを直接入力してください。",
      pref_workdir_picker_failed: "フォルダー選択ダイアログを開けませんでした。上の入力欄にパスを直接入力してください。",
      pref_workdir_clear: "クリア",
      pref_saving: "保存しています…",
      pref_save_fail: "保存できませんでした。もう一度お試しください。",
      /* Step 2 */
      tools_isolation_note: "公式の固定バージョンを SHA-256 検証のうえ Dot Bridge 専用ディレクトリ runtime/ に展開します。システム PATH は変更せず、アンインストール時にまとめて削除できます。",
      tool_git_title: "Git",
      tool_gh_title: "GitHub CLI (gh)",
      tool_ok: "準備完了",
      tool_missing: "未インストール",
      tool_unusable: "使用不可",
      tool_installing: "インストール中",
      tool_private_tag: "Dot Bridge 専用",
      tool_system_tag: "システム",
      tool_version: "バージョン",
      tool_release_date: "公式リリース日",
      tool_age: "経過日数",
      tool_update_hint: "90 日以上経過しています。Dot Bridge の更新をおすすめします。",
      tool_dl_source: "配布元",
      tool_dl_version: "固定バージョン",
      tool_dl_archive: "アーカイブ名",
      tool_dl_size: "推定サイズ",
      tool_dl_url: "公式ダウンロードURL",
      tool_dl_unsupported: "このプラットフォームでは自動ダウンロードに未対応です。要件を満たすバージョンを手動導入後、再検出してください。",
      tool_install_btn: "インストール",
      tool_cancel_btn: "キャンセル",
      tool_cancelling: "キャンセル中…",
      tool_dl_confirm_title: "ダウンロードとインストールの確認：",
      tool_dl_confirm_intro: "以下の公式アーカイブをダウンロードし、SHA-256 検証後に Dot Bridge 専用の runtime/ へ配置します：",
      tool_dl_confirm_btn: "ダウンロードしてインストール",
      tool_install_ok: "インストールと自己検証が完了しました",
      tool_install_cancelled: "インストールをキャンセルしました。一時ファイルは残っていません。",
      tool_install_fail: "インストールに失敗しました",
      phase_starting: "開始しています…",
      phase_download: "ダウンロード中…",
      phase_verify: "SHA-256 を検証中…",
      phase_extract: "展開中…",
      phase_check: "動作確認中…",
      phase_publish: "専用ディレクトリへ配置中…",
      phase_done: "完了",
      phase_cancelled: "キャンセル済み",
      phase_failed: "失敗",
      bytes_unknown: "ダウンロード済み ",
      /* Step 3 */
      gh_need_tool: "先に前のステップで Git と GitHub CLI (gh) を準備してからログインしてください。",
      gh_auth_title: "GitHub アカウント",
      gh_logged_in: "ログイン済み",
      gh_logged_out: "未ログイン",
      gh_need_attention: "要確認",
      gh_auth_desc_in: "この端末の GitHub CLI ログインを再利用しています。グループ追加時のデフォルト ID になります。",
      gh_auth_desc_out: "下のボタンからブラウザのデバイス認証を開始します。認証完了後に自動で再検出します。",
      gh_account_label: "GitHub アカウント（デフォルト ID）",
      gh_cred_store_label: "認証情報の保存先",
      gh_cred_store_ok: "システム認証情報ストア",
      gh_login_btn: "GitHub にログイン",
      gh_retry_btn: "GitHub に再ログイン",
      gh_logging_in: "認証中…",
      gh_cancel_btn: "ログインをキャンセル",
      gh_cancelling: "キャンセル中…",
      gh_login_cancelled: "GitHub へのログインをキャンセルしました",
      gh_shared_note: "システム認証情報ストアの使用が必要です。ログインは他の gh と共有され、アンインストール後も残ります。",
      gh_confirm_title: "GitHub ログインの確認",
      gh_confirm_body: "GitHub CLI によるブラウザデバイス認証を開始します。以下をご確認ください：",
      gh_confirm_points: [
        "他の gh とログインを共有します。トークンが平文で保存された場合、完了前に認証情報ストアの修復が必要です。",
        "GitHub CLI のプロトコル設定が HTTPS に更新される場合があります。",
        "Dot Bridge をアンインストールしてもこの GitHub ログインは削除されません。"
      ],
      gh_confirm_btn: "ブラウザでログインを開始",
      gh_device_heading: "ブラウザで次のワンタイムコードを入力してください",
      gh_copy_code: "コードをコピー",
      gh_copy_url: "認証URLをコピー",
      gh_device_warn: "コードをアシスタントに渡さないでください。",
      gh_device_note: "ブラウザで GitHub を開こうとしました。開かない場合は上のURLをコピーしてください。この段階が終わるとコードは即座に消去されます。",
      gh_phase_starting: "デバイス認証を開始しています…",
      gh_phase_device: "ブラウザでの認証完了を待機中…",
      gh_phase_recheck: "認証が完了しました。アカウントと作成者情報を再確認中…",
      gh_login_done: "GitHub にログインしました",
      gh_login_fail: "GitHub ログインに失敗しました",
      gh_identity_title: "Git コミット作成者",
      gh_identity_ok: "準備完了",
      gh_identity_missing: "未設定",
      gh_id_name: "名前 (user.name)",
      gh_id_email: "メール (user.email)",
      gh_id_source: "取得元",
      gh_id_src_imported: "グローバル Git 設定から取り込み",
      gh_id_src_github: "GitHub アカウントから取得",
      gh_id_src_missing: "未設定",
      gh_identity_missing_note: "コミット作成者（名前・メール）はまだありません。GitHub にログインすると自動で入ります。",
      gh_identity_recheck_note: "コミット作成者（名前・メール）はまだありません。右上の「再検出」でもう一度取得してください。",
      /* Step 4 */
      ai_choice_cli_title: "サブスクリプション（CLI）",
      ai_choice_cli_desc: "この端末にある AI のコマンドラインツールを、サブスクリプションのログインで使います。別途 API キーは不要です。",
      ai_choice_api_title: "モデル API",
      ai_choice_api_desc: "公式サービスや互換 API の接続先、モデル名、キーを入力します。",
      ai_mode_ready_count: " 件利用可",
      ai_mode_none_ready: "未準備",
      ai_mode_configured_count: " 件設定済み",
      ai_mode_none_configured: "未設定",
      ai_cli_heading: "CLI AI ツール",
      ai_cli_recheck_hint: "ターミナルでログインしたら、右上の「再検出」を押してください。",
      ai_cli_none_found: "この端末では AI のコマンドラインツールが見つかりませんでした。API キーを使うか、今はスキップして後で設定から変更できます。",
      ai_cli_logged_in: "ログイン済み",
      ai_cli_not_logged_in: "未ログイン",
      ai_cli_login_unknown: "ログイン状態未確認",
      ai_cli_login_btn: "ターミナルでログイン",
      ai_cli_use_btn: "既定に設定",
      ai_cli_current_tag: "既定",
      ai_cli_confirm_login_title: "ターミナルでログイン：",
      ai_cli_confirm_intro: "Dot Bridge はバックグラウンドでコマンドを自動実行しません。確認すると新しいターミナルで次のコマンドを実行します：",
      ai_cli_confirm_btn: "ターミナルを開く",
      ai_cli_opened_toast: "ターミナルの起動を要求しました。完了後に「再検出」を押してください。",
      ai_api_billing_note: "分析対象のメッセージ、関連情報、変更内容が送信され、従量料金が発生する場合があります。信頼できる接続先を指定してください。",
      ai_api_saved_tag: "保存済み（{tail}）",
      ai_api_unsaved_tag: "未設定",
      ai_api_delete_btn: "キーを削除",
      ai_api_key_label: "API キー",
      ai_api_key_placeholder: "API キーを入力",
      ai_api_key_hint: "キーはシステムの認証情報ストアにのみ保存されます。接続先や形式を変更したら、キーを再入力してください。",
      ai_api_model_label: "モデル名",
      ai_api_url_label: "接続先（ベース URL）",
      ai_api_protocol: "API 形式",
      ai_api_url_hint: "バージョン部分までの HTTPS URL を入力します。{path} は自動で追加されます。",
      ai_api_model_required: "サービスで指定されたモデル名を入力してください。",
      ai_api_no_secret: "接続先やモデル名にキーを含めないでください。",
      ai_api_stored_key: "空欄なら保存済みのキーで接続テスト",
      ai_api_replace: "保存すると、この形式の接続先、モデル、キーが上書きされます。",
      ai_api_test_btn: "接続テスト",
      ai_api_testing: "テスト中…",
      ai_api_save_btn: "保存",
      ai_api_saving: "保存しています…",
      ai_api_test_ok: "接続に成功しました",
      ai_api_save_ok: "キーはシステム認証情報ストアに、モデルと URL は config.json に保存しました。",
      api_reset: "公式 URL に戻す",
      api_destination: "キーの送信先ホストを確認",
      ai_api_err_need_key: "先に API キーを入力してください。",
      ai_api_err_https: "認証情報、クエリ、フラグメント、末尾の操作パスを除いた HTTPS ベース URL を入力してください。",
      ai_api_delete_title: "保存済み API キーを削除",
      ai_api_delete_body: "この形式で保存したキーを削除しますか？モデル名と URL は残ります。",
      ai_api_delete_confirm: "削除する",
      ai_api_deleted_toast: "保存したキーを削除しました",
      ai_default_title: "既定の AI 分析バックエンド",
      ai_default_desc: "手紙の分析に使用する既定のバックエンドを選択してください：",
      ai_default_current: "既定：",
      ai_backend_switched: "既定の AI バックエンドを更新しました",
      ai_skip_desc: "AI 分析を今はスキップして、後で設定からいつでも有効にすることもできます。",
      ai_skip_btn: "今はスキップ（AI 分析なし）",
      ai_skip_active_title: "現在の選択：AI 分析なし",
      ai_skip_active_body: "ローカル安全検査は通常どおり動作しブロックします。引き継ぐ手紙には「AI 分析なし」と明記されます。下の選択肢や設定から、いつでも AI 分析を有効にできます。",
      ai_skip_dialog_title: "AI 分析をスキップしますか？",
      ai_skip_dialog_points: [
        "AI 分析は実行されず、分析結果カードも表示されません。",
        "AI を使わないローカル検査（メンバーリスト・変更範囲・リポジトリ警告・プロトコル版・既読復元）は通常どおり実行・ブロックされます。",
        "引き継ぐ手紙と引き継ぎファイルの冒頭に「AI 分析なし・内容はご自身で確認してください」と明記されます。",
        "後からいつでも Dot Bridge の設定で CLI または API に切り替えられます。"
      ],
      ai_skip_dialog_confirm: "スキップを確定（AI 分析なし）",
      /* Step 5 */
      finish_checklist_title: "セットアップ確認一覧",
      finish_ready_yes: "必須項目はすべて準備完了",
      finish_ready_no: "未完了の必須項目があります",
      finish_runtime_title: "内蔵ランタイムのバージョンとリリース日",
      finish_age_title: "Dot Bridge の更新をおすすめします",
      finish_age_body: "一部の内蔵ランタイムが公式リリース日から 90 日以上経過しています。最新の修正のため Dot Bridge の更新をご検討ください。",
      rt_col_name: "コンポーネント",
      rt_col_version: "バージョン",
      rt_col_date: "公式リリース日",
      rt_col_age: "経過",
      rt_age_warn: "（90日以上経過・更新推奨）",
      sum_python: "Python ランタイム",
      sum_git: "Git",
      sum_gh: "GitHub CLI (gh)",
      sum_github: "GitHub ログイン",
      sum_identity: "Git コミット作成者",
      sum_ai: "AI バックエンド",
      sum_prefs: "基本設定",
      sum_ai_unselected: "未選択（AI バックエンド画面で選択またはスキップできます）",
      sum_ai_skipped: "AI 分析なし（スキップ済み・設定からいつでも変更可能）",
      sum_prefs_detail: "言語：{lang} · 引き継ぎ先：{handoff} · 作業フォルダー：{workdir}",
      sum_workdir_empty: "未設定",
      footer_finish_blocked: "必須項目をすべて完了すると「完了」を押せます",
      footer_ai_blocked: "既定の AI を選ぶか、今はスキップしてください",
      finish_done_title: "セットアップが完了しました",
      finish_done_body: "必須項目がすべて準備完了です。このウィンドウを閉じて Dot Bridge を使い始められます。",
      later_unsaved_hint: "「後で行う」か右上の閉じるボタンを押すと、この変更を保存せずにセットアップを閉じます。",
      window_minimize: "セットアップを最小化",
      window_close: "セットアップを閉じて後で続ける",
      window_minimize_failed: "セットアップを最小化できませんでした",
      dev_title: "自分の端末",
      dev_pill_found: "既存の端末を検出",
      dev_pill_waiting: "接続待ち",
      dev_pill_reset: "リセット完了",
      dev_repo_label: "端末リポジトリ",
      dev_name_label: "この PC の名前",
      dev_name_hint: "端末を見分けるための名前（表示できる文字で 1～40 文字）",
      dev_name_invalid: "1 から 40 文字の表示可能な文字を入力してください。",
      dev_join_btn: "この PC を接続",
      dev_skip_btn: "スキップ",
      dev_reset_link: "古い端末が手元にありませんか？端末リストをリセット",
      dev_join_confirm_title: "この PC を接続",
      dev_join_confirm_intro: "リクエストを送信すると、両方の PC に 6 桁のペアリングコードが表示されます。",
      dev_join_confirm_btn: "接続リクエストを送信",
      dev_existing_label: "既存の端末",
      dev_code_heading: "接続リクエストを送信しました。もう一方の PC が受け取るのを待っています。",
      dev_code_hint: "もう一方の PC の「自分の端末」で 6 桁のコードが一致したら「許可」を押してください。このままセットアップを続けられます。",
      dev_join_sending: "接続リクエストを送信中…",
      dev_connected: "接続しました。メッセージを送信できます。",
      dev_pill_disconnected: "接続解除",
      dev_pill_not_connected: "未接続",
      dev_reconnect: "再接続",
      dev_reset_confirm_title: "端末リストのリセット確認",
      dev_reset_old_heading: "以下の古い端末はすべて無効になります：",
      dev_reset_confirm_btn: "リセットする",
      dev_reset_done: "端末リストをリセットし、この端末を有効にしました。"
    }
  };

  /* DOM refs */
  var railSubtitleEl = document.getElementById("rail-subtitle");
  var railThemeLabelEl = document.getElementById("rail-theme-label");
  var setupThemeBtnEl = document.getElementById("setup-theme-btn");
  var setupStepListEl = document.getElementById("setup-step-list");
  var setupRailEl = document.getElementById("setup-rail");
  var setupRailNavEl = document.getElementById("setup-rail-nav");
  var aiModeGridEl = document.getElementById("ai-mode-grid");
  var setupMockBarEl = document.getElementById("setup-mock-bar");
  var setupMockLabelEl = document.getElementById("setup-mock-label");
  var setupMockPresetEl = document.getElementById("setup-mock-preset");

  var stepHeadingEl = document.getElementById("step-heading");
  var stepSubheadingEl = document.getElementById("step-subheading");
  var recheckBtnEl = document.getElementById("recheck-btn");
  var recheckBtnLabelEl = document.getElementById("recheck-btn-label");
  var minimizeBtnEl = document.getElementById("setup-minimize-btn");
  var closeBtnEl = document.getElementById("setup-close-btn");
  var globalErrorBoxEl = document.getElementById("global-error-box");
  var loadingNoteEl = document.getElementById("setup-loading");

  var panes = {
    prefs: document.getElementById("pane-prefs"),
    tools: document.getElementById("pane-tools"),
    github: document.getElementById("pane-github"),
    ai: document.getElementById("pane-ai"),
    finish: document.getElementById("pane-finish")
  };

  /* Step 1 */
  var prefLangLabelEl = document.getElementById("pref-lang-label");
  var prefLangGridEl = document.getElementById("pref-lang-grid");
  var prefLangHintEl = document.getElementById("pref-lang-hint");
  var prefHandoffLabelEl = document.getElementById("pref-handoff-label");
  var prefHandoffBadgeEl = document.getElementById("pref-handoff-badge");
  var prefHandoffListEl = document.getElementById("pref-handoff-list");
  var prefHandoffHintEl = document.getElementById("pref-handoff-hint");
  var prefWorkdirLabelEl = document.getElementById("pref-workdir-label");
  var prefWorkdirInputEl = document.getElementById("pref-workdir-input");
  var prefWorkdirChooseBtnEl = document.getElementById("pref-workdir-choose-btn");
  var prefWorkdirChooseLabelEl = document.getElementById("pref-workdir-choose-label");
  var prefWorkdirClearBtnEl = document.getElementById("pref-workdir-clear-btn");
  var prefWorkdirHintEl = document.getElementById("pref-workdir-hint");
  var prefWorkdirPickerNoteEl = document.getElementById("pref-workdir-picker-note");
  var prefWorkdirBadgeEl = document.getElementById("pref-workdir-badge");
  var prefErrorEls = {
    handoff: document.getElementById("pref-handoff-error"),
    workdir: document.getElementById("pref-workdir-error")
  };

  /* Step 2 */
  var toolsIsolationNoteEl = document.getElementById("tools-isolation-note");
  var toolsCardsRootEl = document.getElementById("tools-cards-root");

  /* Step 3 */
  var ghNeedToolCalloutEl = document.getElementById("gh-need-tool-callout");
  var ghPlaintextCalloutEl = document.getElementById("gh-plaintext-callout");
  var ghAuthTitleEl = document.getElementById("gh-auth-title");
  var ghAuthPillEl = document.getElementById("gh-auth-pill");
  var ghAuthDescEl = document.getElementById("gh-auth-desc");
  var ghAccountMetaEl = document.getElementById("gh-account-meta");
  var ghDeviceBoxEl = document.getElementById("gh-device-box");
  var ghDeviceHeadingEl = document.getElementById("gh-device-heading");
  var ghDeviceCodeEl = document.getElementById("gh-device-code");
  var ghCopyCodeBtnEl = document.getElementById("gh-copy-code-btn");
  var ghDeviceUrlBoxEl = document.getElementById("gh-device-url-box");
  var ghDeviceUrlEl = document.getElementById("gh-device-url");
  var ghCopyUrlBtnEl = document.getElementById("gh-copy-url-btn");
  var ghDeviceWarnEl = document.getElementById("gh-device-warn");
  var ghDeviceNoteEl = document.getElementById("gh-device-note");
  var ghLoginErrorEl = document.getElementById("gh-login-error");
  var ghLoginBtnEl = document.getElementById("gh-login-btn");
  var ghCancelBtnEl = document.getElementById("gh-cancel-btn");
  var ghLoginPhaseTextEl = document.getElementById("gh-login-phase-text");
  var ghSharedNoteEl = document.getElementById("gh-shared-note");
  var ghIdentityTitleEl = document.getElementById("gh-identity-title");
  var ghIdentityPillEl = document.getElementById("gh-identity-pill");
  var ghIdentityMetaEl = document.getElementById("gh-identity-meta");
  var ghIdentityMissingNoteEl = document.getElementById("gh-identity-missing-note");
  var ghDevicesCardEl = document.getElementById("gh-devices-card");
  var ghDevicesTitleEl = document.getElementById("gh-devices-title");
  var ghDevicesPillEl = document.getElementById("gh-devices-pill");
  var ghDevicesDescEl = document.getElementById("gh-devices-desc");
  var ghDevicesRepoFieldEl = document.getElementById("gh-devices-repo-field");
  var ghDevicesRepoLabelEl = document.getElementById("gh-devices-repo-label");
  var ghDevicesRepoSelectEl = document.getElementById("gh-devices-repo-select");
  var ghDevicesNameFieldEl = document.getElementById("gh-devices-name-field");
  var ghDevicesNameLabelEl = document.getElementById("gh-devices-name-label");
  var ghDevicesNameInputEl = document.getElementById("gh-devices-name-input");
  var ghDevicesNameHintEl = document.getElementById("gh-devices-name-hint");
  var ghDevicesCodeBoxEl = document.getElementById("gh-devices-code-box");
  var ghDevicesCodeHeadingEl = document.getElementById("gh-devices-code-heading");
  var ghDevicesCodeEl = document.getElementById("gh-devices-code");
  var ghDevicesCodeHintEl = document.getElementById("gh-devices-code-hint");
  var ghDevicesDoneBoxEl = document.getElementById("gh-devices-done-box");
  var ghDevicesErrorEl = document.getElementById("gh-devices-error");
  var ghDevicesActionsEl = document.getElementById("gh-devices-actions");
  var ghDevicesJoinBtnEl = document.getElementById("gh-devices-join-btn");
  var ghDevicesSkipBtnEl = document.getElementById("gh-devices-skip-btn");
  var ghDevicesResetRowEl = document.getElementById("gh-devices-reset-row");
  var ghDevicesResetBtnEl = document.getElementById("gh-devices-reset-btn");

  /* Step 4 */
  var aiSkipActiveBannerEl = document.getElementById("ai-skip-active-banner");
  var aiCliNoneNoteEl = document.getElementById("ai-cli-none-note");
  var aiModeCliBtnEl = document.getElementById("ai-mode-cli-btn");
  var aiModeCliPillEl = document.getElementById("ai-mode-cli-pill");
  var aiModeCliTitleEl = document.getElementById("ai-mode-cli-title");
  var aiModeCliDescEl = document.getElementById("ai-mode-cli-desc");
  var aiModeApiBtnEl = document.getElementById("ai-mode-api-btn");
  var aiModeApiPillEl = document.getElementById("ai-mode-api-pill");
  var aiModeApiTitleEl = document.getElementById("ai-mode-api-title");
  var aiModeApiDescEl = document.getElementById("ai-mode-api-desc");
  var aiCliPanelEl = document.getElementById("ai-cli-panel");
  var aiCliHeadingEl = document.getElementById("ai-cli-heading");
  var aiCliRecheckHintEl = document.getElementById("ai-cli-recheck-hint");
  var aiCliListEl = document.getElementById("ai-cli-list");
  var aiApiPanelEl = document.getElementById("ai-api-panel");
  var aiApiBillingNoteEl = document.getElementById("ai-api-billing-note");
  var aiApiProtocolEl = document.getElementById("ai-api-protocol");
  var aiApiProtocolLabelEl = document.getElementById("ai-api-protocol-label");
  var aiApiResetEl = document.getElementById("ai-api-reset");
  var aiApiSavedPillEl = document.getElementById("ai-api-saved-pill");
  var aiApiDeleteBtnEl = document.getElementById("ai-api-delete-btn");
  var aiApiKeyLabelEl = document.getElementById("ai-api-key-label");
  var aiApiKeyInputEl = document.getElementById("ai-api-key-input");
  var aiApiKeyHintEl = document.getElementById("ai-api-key-hint");
  var aiApiModelLabelEl = document.getElementById("ai-api-model-label");
  var aiApiModelInputEl = document.getElementById("ai-api-model-input");
  var aiApiUrlLabelEl = document.getElementById("ai-api-url-label");
  var aiApiUrlInputEl = document.getElementById("ai-api-url-input");
  var aiApiUrlHintEl = document.getElementById("ai-api-url-hint");
  var aiApiFeedbackEl = document.getElementById("ai-api-feedback");
  var aiApiTestBtnEl = document.getElementById("ai-api-test-btn");
  var aiApiSaveBtnEl = document.getElementById("ai-api-save-btn");
  var aiDefaultCardEl = document.getElementById("ai-default-card");
  var aiDefaultTitleEl = document.getElementById("ai-default-title");
  var aiDefaultCurrentPillEl = document.getElementById("ai-default-current-pill");
  var aiDefaultDescEl = document.getElementById("ai-default-desc");
  var aiDefaultOptionsEl = document.getElementById("ai-default-options");
  var aiSkipRowEl = document.getElementById("ai-skip-row");
  var aiSkipDescEl = document.getElementById("ai-skip-desc");
  var aiSkipBtnEl = document.getElementById("ai-skip-btn");

  /* Step 5 */
  var finishDoneBannerEl = document.getElementById("finish-done-banner");
  var finishAgeBannerEl = document.getElementById("finish-age-banner");
  var finishChecklistTitleEl = document.getElementById("finish-checklist-title");
  var finishReadyPillEl = document.getElementById("finish-ready-pill");
  var finishSummaryListEl = document.getElementById("finish-summary-list");
  var finishRuntimeTitleEl = document.getElementById("finish-runtime-title");
  var rtColNameEl = document.getElementById("rt-col-name");
  var rtColVersionEl = document.getElementById("rt-col-version");
  var rtColDateEl = document.getElementById("rt-col-date");
  var rtColAgeEl = document.getElementById("rt-col-age");
  var finishRuntimeTbodyEl = document.getElementById("finish-runtime-tbody");

  /* Footer & Dialog */
  var backBtnEl = document.getElementById("back-btn");
  var laterBtnEl = document.getElementById("later-btn");
  var footerNoteEl = document.getElementById("footer-note");
  var nextBtnEl = document.getElementById("next-btn");
  var finishBtnEl = document.getElementById("finish-btn");

  var dialogBackdropEl = document.getElementById("setup-dialog-backdrop");
  var dialogTitleEl = document.getElementById("setup-dialog-title");
  var dialogBodyEl = document.getElementById("setup-dialog-body");
  var dialogCloseBtnEl = document.getElementById("setup-dialog-close");
  var dialogCancelBtnEl = document.getElementById("setup-dialog-cancel");
  var dialogConfirmBtnEl = document.getElementById("setup-dialog-confirm");
  var toastEl = document.getElementById("toast");

  var state = {
    stepIndex: 0,
    lang: "zh",
    theme: "light",
    loading: false,
    loaded: false,        // the first check has come back, with or without an answer
    notConnected: false,
    prefs: null,
    status: null,
    prefDraft: {
      handoff_target: null,
      default_workdir: "",
      /* per item: not saved yet; saved since the page opened; why it could not be saved (a text or a key) */
      dirty: { handoff: false, workdir: false },
      saved: { handoff: false, workdir: false },
      errors: { handoff: "", workdir: "" },
      saving: "",         // the item whose request is out
      picking: false,
      pickerSeq: 0,
      pickerNoteKey: ""
    },
    installJob: {
      active: false,
      tool: null,
      job: null,
      phase: null,
      received: 0,
      total: 0,
      cancelling: false,
      timer: null,
      lastResultByTool: {}
    },
    ghLogin: {
      active: false,
      job: null,
      phase: null,
      code: null,
      url: null,
      error: "",
      cancelling: false,
      timer: null
    },
    aiTab: null, /* "cli" | "api" | null */
    selectedProviderId: "api-openai",
    apiFormDrafts: {}, /* providerId -> { model, base_url } (NEVER stores API key!) */
    apiBusy: false,  /* "test" or "save" while that request is out */
    apiFeedback: { kind: "", text: "" },
    finished: false,
    leaving: false,
    devices: {
      checkedForLogin: null,
      loading: false,
      status: null,
      repositories: [],
      selectedRepoIdx: 0,
      nameDraft: "",
      nameDirty: false,
      skipped: false,
      justReset: false,
      busy: false,
      error: ""
    },
    dialog: {
      open: false,
      busy: false,
      onConfirm: null,
      opener: null
    }
  };

  var toastTimer = null;
  var toolCardRefs = {};

  function t(key) {
    var bundle = STRINGS[state.lang] || STRINGS.zh;
    if (Object.prototype.hasOwnProperty.call(bundle, key)) {
      return bundle[key];
    }
    return STRINGS.zh[key] || key;
  }

  function clearChildren(el) {
    if (!el) return;
    while (el.firstChild) {
      el.removeChild(el.firstChild);
    }
  }

  function showToast(text, duration) {
    if (!text) return;
    toastEl.textContent = String(text);
    window.DotBridgeData.placeToast(toastEl,
      [document.getElementById(state.dialog.open ? "setup-dialog-footer" : "setup-footer")]);
    toastEl.classList.add("is-show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      toastEl.classList.remove("is-show");
    }, typeof duration === "number" && duration > 0 ? duration : 2600);
  }

  function copyText(text) {
    if (!text) return;
    if (navigator && navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      navigator.clipboard.writeText(text).then(function () {
        showToast(t("copied"));
      }).catch(function () {
        fallbackCopy(text);
      });
      return;
    }
    fallbackCopy(text);
  }

  function fallbackCopy(text) {
    try {
      var ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "readonly");
      ta.className = "is-hidden-el";
      document.body.appendChild(ta);
      ta.classList.remove("is-hidden-el");
      ta.select();
      var ok = document.execCommand("copy");
      document.body.removeChild(ta);
      showToast(ok ? t("copied") : t("copy_failed"));
    } catch (_err) {
      showToast(t("copy_failed"));
    }
  }

  function formatBytes(bytes) {
    if (typeof bytes !== "number" || bytes <= 0) return "0 B";
    if (bytes < 1024) return bytes + " B";
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " KB";
    return (bytes / (1024 * 1024)).toFixed(1) + " MB";
  }

  function applyTheme(next) {
    var resolved = (next === "dark" || next === "light")
      ? next
      : (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
    state.theme = resolved;
    document.documentElement.setAttribute("data-theme", resolved);
    if (setupThemeBtnEl) {
      var isDark = resolved === "dark";
      setupThemeBtnEl.classList.toggle("is-dark", isDark);
      setupThemeBtnEl.setAttribute("aria-checked", isDark ? "true" : "false");
      setupThemeBtnEl.title = isDark ? t("theme_toggle_light") : t("theme_toggle_dark");
      setupThemeBtnEl.setAttribute("aria-label", setupThemeBtnEl.title);
    }
  }

  var i18nSynced = false;
  function applyHtmlLang(lang) {
    var map = { zh: "zh-CN", en: "en", ja: "ja" };
    document.documentElement.setAttribute("lang", map[lang] || "zh-CN");
    document.title = t("page_title");
    // Tell the other scripts at the first draw and on a change, not at every redraw.
    if (!i18nSynced || DotBridgeI18n.lang() !== lang) {
      i18nSynced = true;
      DotBridgeI18n.setLang(lang);
    }
  }

  /* ====== Dialog Manager (Esc closes) ====== */

  function openDialog(opts) {
    state.dialog.open = true;
    state.dialog.busy = false;
    state.dialog.onConfirm = typeof opts.onConfirm === "function" ? opts.onConfirm : null;
    state.dialog.opener = document.activeElement;

    dialogTitleEl.textContent = opts.title || "";
    clearChildren(dialogBodyEl);
    if (typeof opts.buildBody === "function") {
      opts.buildBody(dialogBodyEl);
    }
    dialogCancelBtnEl.textContent = opts.cancelLabel || t("cancel");
    dialogConfirmBtnEl.textContent = opts.confirmLabel || t("confirm");
    dialogConfirmBtnEl.className = "setup-btn " + (opts.danger ? "setup-btn--danger" : "setup-btn--primary");
    dialogConfirmBtnEl.disabled = false;
    dialogCancelBtnEl.disabled = false;
    dialogCloseBtnEl.disabled = false;

    dialogBackdropEl.classList.add("is-open");
    dialogBackdropEl.setAttribute("aria-hidden", "false");
    renderWindowButtons();
    dialogConfirmBtnEl.focus();
  }

  function closeDialog(force) {
    if (!state.dialog.open) return;
    if (state.dialog.busy && !force) return;
    state.dialog.open = false;
    state.dialog.busy = false;
    state.dialog.onConfirm = null;
    dialogBackdropEl.classList.remove("is-open");
    dialogBackdropEl.setAttribute("aria-hidden", "true");
    renderWindowButtons();
    var opener = state.dialog.opener;
    state.dialog.opener = null;
    if (opener && typeof opener.focus === "function") {
      try {
        opener.focus();
      } catch (_err) {
        // Ignore focus errors if element was detached
      }
    }
  }

  function setDialogBusy(busy) {
    state.dialog.busy = Boolean(busy);
    dialogConfirmBtnEl.disabled = state.dialog.busy;
    dialogCancelBtnEl.disabled = state.dialog.busy;
    dialogCloseBtnEl.disabled = state.dialog.busy;
  }

  /* ====== Polling Cleanup Helpers ====== */

  function stopInstallPoll() {
    if (state.installJob.timer) {
      clearTimeout(state.installJob.timer);
      state.installJob.timer = null;
    }
  }

  function clearGhDeviceSecrets() {
    state.ghLogin.code = null;
    state.ghLogin.url = null;
    if (ghDeviceCodeEl) ghDeviceCodeEl.textContent = "";
    if (ghDeviceUrlEl) ghDeviceUrlEl.textContent = "";
    if (ghDeviceBoxEl) ghDeviceBoxEl.classList.add("is-hidden-el");
    if (ghDeviceUrlBoxEl) ghDeviceUrlBoxEl.classList.add("is-hidden-el");
  }

  function stopGhPoll() {
    if (state.ghLogin.timer) {
      clearTimeout(state.ghLogin.timer);
      state.ghLogin.timer = null;
    }
  }

  /* ====== Data Loading ====== */

  function setGlobalError(msg) {
    var clean = typeof msg === "string" ? msg.trim() : "";
    globalErrorBoxEl.textContent = clean;
    globalErrorBoxEl.classList.toggle("is-hidden-el", !clean);
  }

  function syncDraftsFromLoadedData(resetWorkdirDraft) {
    if (state.prefs) {
      if (state.prefs.language === "zh" || state.prefs.language === "en" || state.prefs.language === "ja") {
        state.lang = state.prefs.language;
      }
      var draft = state.prefDraft;
      if (resetWorkdirDraft) {
        draft.dirty = { handoff: false, workdir: false };
        draft.saved = { handoff: false, workdir: false };
        draft.errors = { handoff: "", workdir: "" };
      }
      if (!draft.dirty.handoff) draft.handoff_target = state.prefs.handoff_target || null;
      if (!draft.dirty.workdir) draft.default_workdir = state.prefs.default_workdir || "";
    }
    if (state.status && Array.isArray(state.status.api)) {
      state.status.api.forEach(function (p) {
        if (!p || !p.id) return;
        if (!state.apiFormDrafts[p.id]) {
          state.apiFormDrafts[p.id] = {
            model: p.model || "",
            base_url: p.base_url || ""
          };
        }
      });
    }
  }

  function setChecking(on) {
    state.loading = on;
    recheckBtnEl.disabled = on;
    recheckBtnEl.classList.toggle("is-busy", on);
    recheckBtnLabelEl.textContent = t(on ? "rechecking" : "recheck");
  }

  function loadAllData(opts) {
    var options = opts || {};
    setChecking(true);

    return Promise.all([
      window.DotBridgeData.preferences(),
      window.DotBridgeData.setupStatus()
    ]).then(function (results) {
      setChecking(false);
      state.loaded = true;

      var prefs = results[0];
      var status = results[1];
      state.prefs = prefs && prefs.ok !== false ? prefs : null;
      state.status = status && status.ok !== false ? status : null;
      if (isStepComplete("github")) state.ghLogin.error = "";
      setGlobalError((prefs && prefs.error) || (status && status.error) || "");

      syncDraftsFromLoadedData(Boolean(options.resetDrafts));

      /* Decide default AI tab only if user already picked one (never preselect skip!) */
      if (state.aiTab === null && state.prefs && state.prefs.backend && state.prefs.backend !== "none") {
        if (state.prefs.backend.indexOf("api-") === 0) {
          state.aiTab = "api";
          state.selectedProviderId = state.prefs.backend;
        } else {
          state.aiTab = "cli";
        }
      }

      renderAll();
      checkDevicesAfterGithubLogin(Boolean(options.forceDevices));
    }).catch(function () {
      setChecking(false);
      state.loaded = true;
      state.status = null;
      renderAll();
      setGlobalError(t("setup_failed"));
    });
  }

  function refreshStatusAndProviders() {
    return loadAllData();
  }

  /* ====== Step Status Calculations ====== */

  function aiReady() {
    var id = getCurrentBackendId();
    return id === "none" || Boolean(id && state.status && state.status.options &&
      state.status.options.some(function (o) { return o.id === id && o.available === true; }));
  }

  function canFinish() {
    return Boolean(state.status && state.status.ready && aiReady() && !state.apiBusy && !state.loading);
  }

  function isStepComplete(stepId) {
    var st = state.status;
    var pr = state.prefs;
    if (stepId === "prefs") {
      return Boolean(pr && pr.language);
    }
    if (stepId === "tools") {
      return Boolean(st && st.git && st.git.available && st.gh && st.gh.available);
    }
    if (stepId === "github") {
      return Boolean(
        st &&
        st.github && st.github.logged_in && st.github.plaintext === false &&
        st.identity && st.identity.source && st.identity.source !== "missing"
      );
    }
    if (stepId === "ai") {
      return aiReady();
    }
    if (stepId === "finish") {
      return canFinish();
    }
    return false;
  }

  function getStepMetaLabel(stepId) {
    if (stepId === "ai" && state.prefs && state.prefs.backend === "none" && !state.prefs.choice_required) {
      return t("step_meta_skipped");
    }
    if (isStepComplete(stepId)) {
      return stepId === "finish" ? t("step_meta_ready") : t("step_meta_done");
    }
    if (stepId === "tools" || stepId === "github") {
      if (!state.status) return t("status_unknown");
      return t("step_meta_needed");
    }
    return t("step_meta_pending");
  }

  /* ====== Render: Chrome & Rail ====== */

  function renderRail() {
    applyHtmlLang(state.lang);
    railSubtitleEl.textContent = t("rail_subtitle");
    railThemeLabelEl.textContent = t("rail_theme");
    // Names that only screen readers say, for parts of the page that are always there.
    setupRailEl.setAttribute("aria-label", t("rail_aria"));
    setupRailNavEl.setAttribute("aria-label", t("progress_aria"));
    aiModeGridEl.setAttribute("aria-label", t("ai_mode_aria"));
    dialogCloseBtnEl.setAttribute("aria-label", t("close"));
    applyTheme(state.theme);

    if (setupMockLabelEl) {
      setupMockLabelEl.textContent = t("mock_state_label");
    }

    clearChildren(setupStepListEl);
    var names = t("step_names");
    STEP_IDS.forEach(function (stepId, idx) {
      var li = document.createElement("li");
      var btn = document.createElement("button");
      btn.type = "button";
      var active = idx === state.stepIndex;
      var done = isStepComplete(stepId);
      var warn = !done && (stepId === "tools" || stepId === "github") && state.status !== null;
      // On a narrow window only the open step shows its name (setup.css).
      btn.title = [names[idx] || stepId, state.loaded ? getStepMetaLabel(stepId) : ""].filter(Boolean).join(" · ");
      btn.setAttribute("aria-label", btn.title);
      btn.className = "setup-step-btn" +
        (active ? " is-active" : "") +
        (!active && done ? " is-done" : "") +
        (!active && warn ? " is-warn" : "");
      if (active) {
        btn.setAttribute("aria-current", "step");
      }

      var num = document.createElement("span");
      num.className = "setup-step-num";
      num.textContent = (!active && done) ? "✓" : String(idx + 1);

      var copy = document.createElement("span");
      copy.className = "setup-step-copy";

      var nameEl = document.createElement("span");
      nameEl.className = "setup-step-name";
      nameEl.textContent = names[idx] || stepId;

      var metaEl = document.createElement("span");
      metaEl.className = "setup-step-meta";
      metaEl.textContent = state.loaded ? getStepMetaLabel(stepId) : "";

      copy.appendChild(nameEl);
      copy.appendChild(metaEl);
      btn.appendChild(num);
      btn.appendChild(copy);
      btn.addEventListener("click", function () {
        goToStep(idx);
      });
      li.appendChild(btn);
      setupStepListEl.appendChild(li);
    });
  }

  function renderHeaderAndFooter() {
    var titles = t("step_titles");
    var descs = t("step_descs");
    stepHeadingEl.textContent = titles[state.stepIndex] || "";
    stepSubheadingEl.textContent = descs[state.stepIndex] || "";
    recheckBtnLabelEl.textContent = state.loading ? t("rechecking") : t("recheck");

    STEP_IDS.forEach(function (id, idx) {
      if (panes[id]) {
        panes[id].classList.toggle("is-hidden-el", idx !== state.stepIndex || !state.loaded);
      }
    });

    // Before the first check is back the steps are empty: one line says what is going on, and Later is the only
    // button that could do anything.
    loadingNoteEl.textContent = t("detecting");
    loadingNoteEl.classList.toggle("is-hidden-el", state.loaded || state.notConnected);

    var isFirst = state.stepIndex === 0;
    var isLast = state.stepIndex === STEP_IDS.length - 1;

    backBtnEl.textContent = t("back");
    backBtnEl.classList.toggle("is-hidden-el", isFirst || !state.loaded);

    /* Later stays on every step: the frameless wizard window has no title bar of its own. */
    renderLaterButton();

    nextBtnEl.textContent = t("next");
    nextBtnEl.classList.toggle("is-hidden-el", isLast || !state.loaded);

    finishBtnEl.textContent = t("finish");
    finishBtnEl.classList.toggle("is-hidden-el", !isLast || !state.loaded);

    nextBtnEl.disabled = state.stepIndex === 3 && !aiReady();
    var ready = canFinish();
    finishBtnEl.disabled = !ready;
    if (isLast && !ready && state.loaded) {
      footerNoteEl.textContent = t("footer_finish_blocked");
    } else if (nextBtnEl.disabled && state.loaded) {
      footerNoteEl.textContent = t("footer_ai_blocked");
    } else {
      footerNoteEl.textContent = "";
    }
  }

  function renderLaterButton() {
    laterBtnEl.textContent = t("later");
    laterBtnEl.classList.remove("is-hidden-el");
    /* Always there, whatever is running and even if the page never connects: the window goes at once, and
       the backend ends its process when the download or the device operation is done (a GitHub sign-in is
       cancelled). Only for the moment handleLater takes there is nothing more to press. */
    laterBtnEl.disabled = state.leaving;
    renderWindowButtons();
  }

  /* Minimize and close at the top right, in place of the title bar the frameless window lacks. Close is
     Later under another name: the same handler, disabled whenever Later is. Both stay above a dialog's
     backdrop, which covers Later: closing the window answers no to a dialog that waits for an answer. */
  function renderWindowButtons() {
    minimizeBtnEl.setAttribute("aria-label", t("window_minimize"));
    minimizeBtnEl.title = t("window_minimize");
    closeBtnEl.setAttribute("aria-label", t("window_close"));
    closeBtnEl.title = t("window_close");
    closeBtnEl.disabled = laterBtnEl.disabled;
  }

  function handleMinimize() {
    window.DotBridgeData.setupMinimize().then(function (res) {
      if (!res || res.ok === false) showToast((res && res.error) || t("window_minimize_failed"), 3400);
    }, function () {
      showToast(t("window_minimize_failed"), 3400);
    });
  }

  /* The window moves by the title area and the brand at the top of the rail, and while a dialog covers both by
     the strip above the dialog: pywebview's drag region, which
     works with easy_drag off and looks for its class on each press, after this capturing listener. Only a
     left press outside the controls keeps the class, so buttons, fields and popups keep their presses. */
  var DRAG_EXEMPT = "button, a, input, select, textarea, label, [role='button'], [role='switch'], " +
    "[contenteditable='true'], [role='dialog'], [role='listbox'], [role='menu']";

  function bindWindowDragRegion(region) {
    if (!region) return;
    region.addEventListener("mousedown", function (ev) {
      var control = ev.target && ev.target.closest ? ev.target.closest(DRAG_EXEMPT) : null;
      region.classList.toggle("pywebview-drag-region", ev.button === 0 && !(control && region.contains(control)));
    }, true);
    /* pywebview stops moving the window when the button comes up, and a text drag hides that from the page:
       the window would go on following the mouse. The text here cannot be selected (setup.css), but a
       selection made elsewhere can still cover it (select all), so no drag starts here at all. */
    region.addEventListener("dragstart", function (ev) { ev.preventDefault(); });
  }

  /* ====== Render: Step 1 (Preferences) ====== */

  function renderPrefsStep() {
    prefLangLabelEl.textContent = t("pref_lang_label");
    prefLangHintEl.textContent = t("pref_lang_hint");
    prefHandoffLabelEl.textContent = t("pref_handoff_label");
    prefWorkdirLabelEl.textContent = t("pref_workdir_label");
    prefWorkdirInputEl.placeholder = t("pref_workdir_placeholder");
    prefWorkdirHintEl.textContent = t("pref_workdir_hint");
    if (prefWorkdirChooseLabelEl) {
      prefWorkdirChooseLabelEl.textContent = t("pref_workdir_choose");
    } else if (prefWorkdirChooseBtnEl) {
      prefWorkdirChooseBtnEl.textContent = t("pref_workdir_choose");
    }
    prefWorkdirClearBtnEl.textContent = t("pref_workdir_clear");

    /* Languages */
    clearChildren(prefLangGridEl);
    var langs = (state.prefs && Array.isArray(state.prefs.languages) && state.prefs.languages.length)
      ? state.prefs.languages
      : [
          { id: "zh", label: "中文" },  // i18n: lang-name
          { id: "en", label: "English" },
          { id: "ja", label: "日本語" }  // i18n: lang-name
        ];
    langs.forEach(function (item) {
      var active = item.id === state.lang;
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "setup-lang-btn" + (active ? " is-active" : "");
      btn.setAttribute("role", "radio");
      btn.setAttribute("aria-checked", active ? "true" : "false");

      var labelSpan = document.createElement("span");
      labelSpan.textContent = item.label;
      var codeSpan = document.createElement("span");
      codeSpan.className = "setup-lang-code";
      codeSpan.textContent = item.id;

      btn.appendChild(labelSpan);
      btn.appendChild(codeSpan);
      btn.addEventListener("click", function () {
        selectLanguage(item.id);
      });
      prefLangGridEl.appendChild(btn);
    });

    /* Handoff targets */
    clearChildren(prefHandoffListEl);
    var handoffOpts = (state.prefs && Array.isArray(state.prefs.handoff_options))
      ? state.prefs.handoff_options
      : [];

    if (!handoffOpts.length) {
      prefHandoffHintEl.textContent = t("pref_handoff_none_hint");
      var emptyChip = document.createElement("div");
      emptyChip.className = "setup-option-chip is-active";
      var emptyText = document.createElement("span");
      emptyText.textContent = t("pref_handoff_none");
      var emptyDot = document.createElement("span");
      emptyDot.className = "setup-option-dot";
      emptyChip.appendChild(emptyText);
      emptyChip.appendChild(emptyDot);
      prefHandoffListEl.appendChild(emptyChip);
    } else {
      prefHandoffHintEl.textContent = t("pref_handoff_hint");

      var allChoices = handoffOpts.concat([{ id: null, label: t("pref_handoff_none") }]);
      allChoices.forEach(function (opt) {
        var selected = (state.prefDraft.handoff_target || null) === (opt.id || null);
        var btn = document.createElement("button");
        btn.type = "button";
        btn.className = "setup-option-chip" + (selected ? " is-active" : "");
        btn.setAttribute("role", "radio");
        btn.setAttribute("aria-checked", selected ? "true" : "false");

        var textEl = document.createElement("span");
        textEl.textContent = opt.label;
        var dotEl = document.createElement("span");
        dotEl.className = "setup-option-dot";

        btn.appendChild(textEl);
        btn.appendChild(dotEl);
        btn.addEventListener("click", function () {
          changePref("handoff", opt.id || null);
          renderPrefsStep();
          if (chosenHandoffBtn) chosenHandoffBtn.focus();  // the list was drawn anew
          savePreferences();
        });
        if (selected) chosenHandoffBtn = btn;
        prefHandoffListEl.appendChild(btn);
      });
    }

    renderPrefStatus();
  }
  var chosenHandoffBtn = null;

  /* What changes while a choice is being saved: the notes beside it, never the lists. A save starts when the
     folder field is left, which is the press on the next button or chip; drawing those anew before the mouse
     button comes up would lose the click. */
  function renderPrefStatus() {
    var draft = state.prefDraft;
    var saved = {
      handoff: draft.saved.handoff || Boolean(state.prefs && state.prefs.handoff_target && state.prefs.handoff_saved),
      workdir: draft.saved.workdir || Boolean(state.prefs && state.prefs.default_workdir)
    };
    [["handoff", prefHandoffBadgeEl], ["workdir", prefWorkdirBadgeEl]].forEach(function (pair) {
      var item = pair[0];
      var text = "";
      if (draft.saving === item) text = t("pref_saving");
      else if (draft.dirty[item]) text = "";
      else if (saved[item]) text = t("pref_handoff_saved");
      else if (item === "handoff" && draft.handoff_target) text = t("pref_handoff_auto");
      pair[1].textContent = text;
      pair[1].classList.toggle("is-hidden-el", !text);

      /* With a failed save on screen, Later does not retry it: say so under the reason. */
      var box = prefErrorEls[item];
      clearChildren(box);
      box.textContent = draft.errors[item] ? t(draft.errors[item]) : "";
      if (draft.errors[item]) {
        var laterHint = document.createElement("div");
        laterHint.textContent = t("later_unsaved_hint");
        box.appendChild(laterHint);
      }
      box.classList.toggle("is-hidden-el", !draft.errors[item]);
    });

    if (prefWorkdirChooseBtnEl) {
      prefWorkdirChooseBtnEl.disabled = draft.picking;
      prefWorkdirChooseBtnEl.setAttribute("aria-busy", draft.picking ? "true" : "false");
    }
    if (prefWorkdirPickerNoteEl) {
      prefWorkdirPickerNoteEl.textContent = draft.pickerNoteKey ? t(draft.pickerNoteKey) : "";
      prefWorkdirPickerNoteEl.classList.toggle("is-hidden-el", !draft.pickerNoteKey);
    }
    if (document.activeElement !== prefWorkdirInputEl) {
      prefWorkdirInputEl.value = draft.default_workdir || "";
    }
    prefWorkdirClearBtnEl.disabled = !prefWorkdirInputEl.value.trim() || draft.picking;
    renderLaterButton();
  }

  function changePref(item, value) {
    var draft = state.prefDraft;
    if (item === "handoff") draft.handoff_target = value; else draft.default_workdir = value;
    draft.dirty[item] = true;
    draft.saved[item] = false;
    draft.errors[item] = "";
    if (item === "workdir") draft.pickerNoteKey = "";
  }

  function prefsDirty() {
    return state.prefDraft.dirty.handoff || state.prefDraft.dirty.workdir;
  }

  function chooseWorkdirFolder() {
    if (state.prefDraft.picking) return;
    var seq = state.prefDraft.pickerSeq + 1;
    state.prefDraft.pickerSeq = seq;
    state.prefDraft.pickerNoteKey = "";

    var invoke;
    if (window.DotBridgeData && typeof window.DotBridgeData.setupChooseFolder === "function") {
      invoke = function () { return window.DotBridgeData.setupChooseFolder(); };
    } else {
      state.prefDraft.pickerNoteKey = "pref_workdir_picker_unavailable";
      renderPrefsStep();
      prefWorkdirInputEl.focus();
      return;
    }

    state.prefDraft.picking = true;
    renderPrefsStep();

    Promise.resolve().then(invoke).then(function (res) {
      if (state.prefDraft.pickerSeq !== seq) return;
      state.prefDraft.picking = false;
      if (!res || typeof res !== "object" || res.ok === false) {
        state.prefDraft.pickerNoteKey = (res && res.unavailable)
          ? "pref_workdir_picker_unavailable"
          : "pref_workdir_picker_failed";
        renderPrefsStep();
        reveal(prefWorkdirPickerNoteEl);
        return;
      }
      state.prefDraft.pickerNoteKey = "";
      if (typeof res.path === "string" && res.path.trim()) {
        changePref("workdir", res.path);
        prefWorkdirInputEl.value = res.path;
      }
      renderPrefsStep();
      savePreferences();
    }).catch(function () {
      if (state.prefDraft.pickerSeq !== seq) return;
      state.prefDraft.picking = false;
      state.prefDraft.pickerNoteKey = "pref_workdir_picker_failed";
      renderPrefsStep();
      reveal(prefWorkdirPickerNoteEl);
    });
  }

  // A language set elsewhere on this page (the handshake) redraws the wizard once it has data;
  // selectLanguage below changes state.lang first, so its own call to setLang finds nothing to do here.
  // What the backend wrote (a tool's error, provider names, the key's tail) is in the language it had then,
  // so the wizard asks again, as selectLanguage does.
  DotBridgeI18n.onChange(function (next) {
    if (next === state.lang) return;
    state.lang = next;
    renderAll();  // before the first answer: the frame and the line that says it is checking
    if (state.prefs || state.status) refreshStatusAndProviders();
  });

  function selectLanguage(langId) {
    if (langId !== "zh" && langId !== "en" && langId !== "ja") return;
    if (langId === state.lang) return;
    state.lang = langId;
    renderAll();

    queuePrefs(function () { return window.DotBridgeData.setPreferences({ language: langId }); }).then(function (res) {
      if (!res || res.ok === false) {
        languageRefusals += 1;
        showToast((res && res.error) || t("pref_save_fail"));
        return;
      }
      refreshStatusAndProviders();
    });
  }

  /* Every choice on step 1 is saved when it is made: the language and the handoff target on click, the folder
     when it was picked or cleared, when its field is left, or on Enter. The backend takes one write at a time,
     so they go out one after another. */
  var prefQueue = Promise.resolve();
  var languageRefusals = 0;
  var SAVE_WAIT = 300;   /* ms closing the window waits for a save (handleLater) */
  function queuePrefs(request) {
    prefQueue = prefQueue.then(request).catch(function () { return null; });
    return prefQueue;
  }

  /* Resolves when nothing is on its way any more, what was chosen in the meantime included. */
  function prefsSettled() {
    var last = prefQueue;
    return last.then(function () { return last === prefQueue ? null : prefsSettled(); });
  }

  /* Saves what is not saved yet; resolves to whether all of it is. What was refused and has not changed since
     is not sent again (Next clears the refusal first, to try once more). */
  function savePreferences() {
    var saveHandoff = queuePrefs(function () { return savePref("handoff"); });
    return queuePrefs(function () { return savePref("workdir"); }).then(function (workdirSaved) {
      return saveHandoff.then(function (handoffSaved) { return workdirSaved === true && handoffSaved === true; });
    });
  }

  function savePref(item) {
    var draft = state.prefDraft;
    if (!draft.dirty[item]) return true;
    if (draft.errors[item]) return false;
    function current() {
      return item === "handoff" ? (draft.handoff_target || null) : ((draft.default_workdir || "").trim() || null);
    }
    var value = current();
    draft.saving = item;
    renderPrefStatus();
    return Promise.resolve(window.DotBridgeData.setPreferences(item === "handoff"
      ? { handoff_target: value } : { default_workdir: value })).catch(function () { return null; }).then(function (res) {
      draft.saving = "";
      var done = Boolean(res && res.ok !== false);
      if (current() !== value) {
        // Changed again while this was on its way: the newer choice saves itself, and this answer is not about it.
        renderPrefStatus();
        return done;
      }
      if (!done) {
        draft.errors[item] = (res && res.error) || "pref_save_fail";
        renderPrefStatus();
        reveal(prefErrorEls[item]);
        return false;
      }
      draft.dirty[item] = false;
      draft.saved[item] = true;
      renderPrefStatus();
      return reloadPrefs();
    });
  }

  /* The saved values as the backend has them now. Only the preferences: a whole check takes seconds, and drawing
     the page anew here could lose a click (renderPrefStatus). */
  function reloadPrefs() {
    return Promise.resolve(window.DotBridgeData.preferences()).then(function (prefs) {
      if (prefs && prefs.ok !== false) {
        var shown = state.lang;  // a language chosen since is still on its way to the backend
        state.prefs = prefs;
        syncDraftsFromLoadedData(false);
        state.lang = shown;
      }
      renderPrefStatus();
      return true;
    }, function () { return true; });
  }

  function reveal(el) {
    if (el && typeof el.scrollIntoView === "function") el.scrollIntoView({ block: "nearest" });
  }

  /* ====== Render & Logic: Step 2 (Git & GitHub CLI) ====== */

  function ensureToolCardDom(toolId) {
    if (toolCardRefs[toolId]) return toolCardRefs[toolId];

    var card = document.createElement("div");
    card.className = "setup-card";
    card.setAttribute("data-tool", toolId);

    var head = document.createElement("div");
    head.className = "setup-card-head";
    var titleWrap = document.createElement("div");
    titleWrap.className = "setup-card-title-wrap";
    var titleEl = document.createElement("h2");
    titleEl.className = "setup-card-title";
    var sourcePill = document.createElement("span");
    sourcePill.className = "setup-pill setup-pill--muted is-hidden-el";
    titleWrap.appendChild(titleEl);
    titleWrap.appendChild(sourcePill);

    var statusPill = document.createElement("span");
    statusPill.className = "setup-pill";
    head.appendChild(titleWrap);
    head.appendChild(statusPill);

    var metaGrid = document.createElement("div");
    metaGrid.className = "setup-meta-grid setup-meta-grid--row";

    var ageBanner = document.createElement("div");
    ageBanner.className = "setup-callout setup-callout--warn is-hidden-el";

    var errorBanner = document.createElement("div");
    errorBanner.className = "setup-callout setup-callout--danger is-hidden-el";

    var okBanner = document.createElement("div");
    okBanner.className = "setup-callout setup-callout--ok is-hidden-el";

    /* Fixed-structure progress box to avoid layout jumps while polling */
    var progressBox = document.createElement("div");
    progressBox.className = "setup-progress-box is-hidden-el";
    var progressTop = document.createElement("div");
    progressTop.className = "setup-progress-top";
    var phaseSpan = document.createElement("span");
    phaseSpan.className = "setup-progress-phase";
    var bytesSpan = document.createElement("span");
    bytesSpan.className = "setup-progress-bytes";
    progressTop.appendChild(phaseSpan);
    progressTop.appendChild(bytesSpan);

    var progressBar = document.createElement("progress");
    progressBar.className = "setup-progress-bar";
    progressBar.max = 100;

    var progressActions = document.createElement("div");
    progressActions.className = "setup-progress-actions";
    var progressNote = document.createElement("span");
    progressNote.className = "setup-hint";
    var cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.className = "setup-btn setup-btn--soft setup-btn--sm";
    cancelBtn.addEventListener("click", function () {
      cancelToolInstall();
    });
    progressActions.appendChild(progressNote);
    progressActions.appendChild(cancelBtn);

    progressBox.appendChild(progressTop);
    progressBox.appendChild(progressBar);
    progressBox.appendChild(progressActions);

    var btnRow = document.createElement("div");
    btnRow.className = "setup-btn-row";
    var installBtn = document.createElement("button");
    installBtn.type = "button";
    installBtn.className = "setup-btn setup-btn--primary";
    installBtn.addEventListener("click", function () {
      promptToolInstall(toolId);
    });
    btnRow.appendChild(installBtn);

    card.appendChild(head);
    card.appendChild(metaGrid);
    card.appendChild(ageBanner);
    card.appendChild(progressBox);
    card.appendChild(errorBanner);
    card.appendChild(okBanner);
    card.appendChild(btnRow);

    toolsCardsRootEl.appendChild(card);

    var refs = {
      card: card,
      titleEl: titleEl,
      sourcePill: sourcePill,
      statusPill: statusPill,
      metaGrid: metaGrid,
      ageBanner: ageBanner,
      errorBanner: errorBanner,
      okBanner: okBanner,
      progressBox: progressBox,
      phaseSpan: phaseSpan,
      bytesSpan: bytesSpan,
      progressBar: progressBar,
      progressNote: progressNote,
      cancelBtn: cancelBtn,
      btnRow: btnRow,
      installBtn: installBtn
    };
    toolCardRefs[toolId] = refs;
    return refs;
  }

  function addMetaCell(grid, label, value, opts) {
    var o = opts || {};
    var item = document.createElement("div");
    item.className = "setup-meta-item" + (o.full ? " setup-meta-item--full" : "");
    var k = document.createElement("span");
    k.className = "setup-meta-key";
    k.textContent = label;
    var v = document.createElement("span");
    v.className = "setup-meta-val" + (o.mono ? " setup-meta-val--mono" : "");
    v.textContent = (value !== null && value !== undefined && String(value) !== "") ? String(value) : t("none_val");
    item.appendChild(k);
    item.appendChild(v);
    grid.appendChild(item);
  }

  function phaseLabel(phase) {
    var key = "phase_" + (phase || "starting");
    return t(key);
  }

  /* The names of the official packages, for the source ids of runtime_manifest.json. */
  var TOOL_SOURCES = { mingit: "Git for Windows", "dugite-native": "GitHub Desktop (dugite-native)", gh: "GitHub CLI" };
  function toolSource(dl, toolId) {
    var id = dl.source || toolId;
    return Object.prototype.hasOwnProperty.call(TOOL_SOURCES, id) ? TOOL_SOURCES[id] : id;
  }

  function renderToolCard(toolId, info) {
    var refs = ensureToolCardDom(toolId);
    refs.titleEl.textContent = toolId === "git" ? t("tool_git_title") : t("tool_gh_title");

    var isThisInstalling = state.installJob.active && state.installJob.tool === toolId;
    var anyJobBusy = state.installJob.active || state.ghLogin.active;
    var avail = Boolean(info && info.available);
    var dl = (info && info.download) || null;

    if (isThisInstalling) {
      refs.statusPill.className = "setup-pill setup-pill--info";
      refs.statusPill.textContent = t("tool_installing");
    } else if (avail) {
      refs.statusPill.className = "setup-pill setup-pill--ok";
      refs.statusPill.textContent = t("tool_ok");
    } else if (!info) {
      refs.statusPill.className = "setup-pill setup-pill--muted";
      refs.statusPill.textContent = t("status_unknown");
    } else {
      refs.statusPill.className = "setup-pill setup-pill--warn";
      refs.statusPill.textContent = t(info.found ? "tool_unusable" : "tool_missing");
    }

    if (avail) {
      refs.sourcePill.textContent = info.private ? t("tool_private_tag") : t("tool_system_tag");
      refs.sourcePill.classList.remove("is-hidden-el");
    } else {
      refs.sourcePill.classList.add("is-hidden-el");
    }

    clearChildren(refs.metaGrid);
    if (avail) {
      addMetaCell(refs.metaGrid, t("tool_version"), info.version || t("none_val"), { mono: true });
      addMetaCell(refs.metaGrid, t("tool_release_date"), info.release_date || t("none_val"), { mono: true });
      if (typeof info.age_days === "number") {
        addMetaCell(refs.metaGrid, t("tool_age"), String(info.age_days) + t("days_unit"));
      }
      refs.metaGrid.classList.remove("is-hidden-el");
    } else if (dl) {
      /* One line, so that both tools and their buttons fit on the page. The file name and the address are in
         the dialog that asks before downloading. */
      addMetaCell(refs.metaGrid, t("tool_dl_source"), toolSource(dl, toolId));
      addMetaCell(refs.metaGrid, t("tool_dl_version"), dl.version || t("none_val"), { mono: true });
      addMetaCell(refs.metaGrid, t("tool_dl_size"), typeof dl.size_mb === "number" ? ("~" + dl.size_mb + " MB") : t("none_val"));
      refs.metaGrid.classList.remove("is-hidden-el");
    } else {
      refs.metaGrid.classList.add("is-hidden-el");
    }

    if (avail && info.update_recommended) {
      refs.ageBanner.textContent = t("tool_update_hint");
      refs.ageBanner.classList.remove("is-hidden-el");
    } else {
      refs.ageBanner.classList.add("is-hidden-el");
    }

    /* Progress box update without rebuilding DOM */
    if (isThisInstalling) {
      refs.progressBox.classList.remove("is-hidden-el");
      refs.phaseSpan.textContent = phaseLabel(state.installJob.phase);
      var rec = state.installJob.received || 0;
      var tot = state.installJob.total || 0;
      if (state.installJob.phase === "download") {
        if (tot > 0) {
          var pct = Math.min(100, Math.max(0, Math.round((rec / tot) * 100)));
          refs.progressBar.max = 100;
          refs.progressBar.value = pct;
          refs.bytesSpan.textContent = formatBytes(rec) + " / " + formatBytes(tot) + " (" + pct + "%)";
        } else {
          refs.progressBar.removeAttribute("value");
          refs.bytesSpan.textContent = rec > 0 ? (t("bytes_unknown") + formatBytes(rec)) : "";
        }
      } else if (state.installJob.phase === "verify" || state.installJob.phase === "extract" || state.installJob.phase === "check" || state.installJob.phase === "publish") {
        refs.progressBar.removeAttribute("value");
        refs.bytesSpan.textContent = tot > 0 ? formatBytes(tot) : "";
      } else {
        refs.progressBar.removeAttribute("value");
        refs.bytesSpan.textContent = "";
      }
      refs.cancelBtn.textContent = state.installJob.cancelling ? t("tool_cancelling") : t("tool_cancel_btn");
      refs.cancelBtn.disabled = state.installJob.cancelling || state.installJob.phase === "publish";
      refs.progressNote.textContent = "";
    } else {
      refs.progressBox.classList.add("is-hidden-el");
    }

    var lastRes = state.installJob.lastResultByTool[toolId] || null;
    var errText = "";
    var cancelled = Boolean(lastRes && lastRes.kind === "cancelled");
    if (isThisInstalling || !info) {
      errText = "";  // being put right, or not known: the check's own failure is at the top of the page
    } else if (lastRes && (lastRes.kind === "error" || cancelled)) {
      errText = lastRes.text;
    } else if (!avail && (!dl || (info.found && info.error))) {
      errText = info.error || t("tool_dl_unsupported");
    }
    refs.errorBanner.textContent = errText;
    refs.errorBanner.className = "setup-callout" + (cancelled ? "" : " setup-callout--danger");
    refs.errorBanner.classList.toggle("is-hidden-el", !errText);

    var okText = (!isThisInstalling && lastRes && lastRes.kind === "ok") ? lastRes.text : "";
    refs.okBanner.textContent = okText;
    refs.okBanner.classList.toggle("is-hidden-el", !okText);

    /* Label and state are set on every render so the button is never a blank block. */
    var offerInstall = Boolean(!avail && dl && !isThisInstalling);
    refs.installBtn.textContent = t("tool_install_btn");
    refs.installBtn.disabled = !offerInstall || anyJobBusy;
    refs.card.classList.toggle("has-install", offerInstall);
    if (offerInstall) {
      refs.btnRow.classList.remove("is-hidden-el");
    } else {
      refs.btnRow.classList.add("is-hidden-el");
    }
  }

  function renderToolsStep() {
    toolsIsolationNoteEl.textContent = t("tools_isolation_note");
    var gitInfo = (state.status && state.status.git) || null;
    var ghInfo = (state.status && state.status.gh) || null;
    renderToolCard("git", gitInfo);
    renderToolCard("gh", ghInfo);
    renderLaterButton();
  }

  function promptToolInstall(toolId) {
    var info = state.status && state.status[toolId];
    var dl = info && info.download;
    if (!dl) return;
    var toolLabel = toolId === "git" ? t("tool_git_title") : t("tool_gh_title");

    openDialog({
      title: t("tool_dl_confirm_title") + toolLabel,
      confirmLabel: t("tool_dl_confirm_btn"),
      buildBody: function (body) {
        var p = document.createElement("div");
        p.textContent = t("tool_dl_confirm_intro");
        body.appendChild(p);

        var grid = document.createElement("div");
        grid.className = "setup-meta-grid";
        addMetaCell(grid, t("tool_dl_source"), toolSource(dl, toolId));
        addMetaCell(grid, t("tool_dl_version"), dl.version || t("none_val"), { mono: true });
        addMetaCell(grid, t("tool_dl_archive"), dl.archive || t("none_val"), { mono: true });
        addMetaCell(grid, t("tool_dl_size"), typeof dl.size_mb === "number" ? ("~" + dl.size_mb + " MB") : t("none_val"));
        addMetaCell(grid, t("tool_dl_url"), dl.url || t("none_val"), { mono: true, full: true });
        body.appendChild(grid);
      },
      onConfirm: function () {
        setDialogBusy(true);
        startToolInstall(toolId).then(function () {
          closeDialog(true);
        });
      }
    });
  }

  function startToolInstall(toolId) {
    state.installJob.lastResultByTool[toolId] = null;
    return window.DotBridgeData.setupInstall(toolId, true).then(function (res) {
      if (!res || res.ok === false || !res.job) {
        state.installJob.lastResultByTool[toolId] = {
          kind: "error",
          text: (res && res.error) || t("tool_install_fail")
        };
        renderToolsStep();
        return;
      }
      state.installJob.active = true;
      state.installJob.tool = toolId;
      state.installJob.job = res.job;
      state.installJob.phase = res.phase || "starting";
      state.installJob.received = 0;
      state.installJob.total = 0;
      state.installJob.cancelling = false;
      renderToolsStep();
      scheduleInstallPoll(false);
    });
  }

  function scheduleInstallPoll(immediate) {
    stopInstallPoll();
    if (!state.installJob.active || !state.installJob.job) return;
    state.installJob.timer = setTimeout(function () {
      pollToolInstall(false);
    }, immediate ? 120 : 1000);
  }

  function pollToolInstall(sendCancel) {
    if (!state.installJob.active || !state.installJob.job) return;
    var jobId = state.installJob.job;
    var toolId = state.installJob.tool;
    window.DotBridgeData.setupInstallPoll(jobId, Boolean(sendCancel)).then(function (res) {
      if (!state.installJob.active || state.installJob.job !== jobId) return;
      if (!res) {
        finishInstallJob(toolId, "error", t("tool_install_fail"));
        return;
      }
      if (typeof res.phase === "string") {
        state.installJob.phase = res.phase;
      }
      if (typeof res.received === "number") {
        state.installJob.received = res.received;
      }
      if (typeof res.total === "number") {
        state.installJob.total = res.total;
      }

      if (res.done === true) {
        if (res.ok === true && res.phase === "done") {
          finishInstallJob(toolId, "ok", t("tool_install_ok"));
        } else if (res.phase === "cancelled") {
          finishInstallJob(toolId, "cancelled", t("tool_install_cancelled"));
        } else {
          finishInstallJob(toolId, "error", res.error || t("tool_install_fail"));
        }
        return;
      }

      if (res.ok === false && res.error) {
        finishInstallJob(toolId, "error", res.error);
        return;
      }

      renderToolsStep();
      scheduleInstallPoll(false);
    }).catch(function () {
      finishInstallJob(toolId, "error", t("tool_install_fail"));
    });
  }

  function cancelToolInstall() {
    if (!state.installJob.active || state.installJob.cancelling) return;
    state.installJob.cancelling = true;
    stopInstallPoll();
    renderToolsStep();
    pollToolInstall(true);
  }

  function finishInstallJob(toolId, kind, text) {
    stopInstallPoll();
    state.installJob.active = false;
    state.installJob.tool = null;
    state.installJob.job = null;
    state.installJob.phase = null;
    state.installJob.cancelling = false;
    state.installJob.lastResultByTool[toolId] = { kind: kind, text: text };
    renderToolsStep();
    refreshStatusAndProviders();
  }

  /* ====== Render & Logic: Step 3 (GitHub Login & Identity) ====== */

  function renderGithubStep() {
    var ghToolOk = Boolean(state.status && state.status.git && state.status.git.available && state.status.gh && state.status.gh.available);
    var github = (state.status && state.status.github) || { logged_in: false, login: null, plaintext: false };
    var identity = (state.status && state.status.identity) || { name: null, email: null, source: "missing" };
    var plaintextIssue = Boolean(github.plaintext === true || (github.plaintext === null && github.error));

    ghNeedToolCalloutEl.textContent = t("gh_need_tool");
    var unknown = !state.status;  // the check failed: nothing can be said about the tools or the account
    ghNeedToolCalloutEl.classList.toggle("is-hidden-el", ghToolOk || unknown);

    ghPlaintextCalloutEl.textContent = github.plaintext === true ? t("gh_fix") : (github.error || "");
    if (github.plaintext && github.logout) {
      var logout = document.createElement("pre");
      logout.className = "setup-dialog-cmd";
      logout.textContent = github.logout;
      ghPlaintextCalloutEl.appendChild(logout);
    }
    ghPlaintextCalloutEl.classList.toggle("is-hidden-el", !plaintextIssue || !github.error);

    ghAuthTitleEl.textContent = t("gh_auth_title");
    ghSharedNoteEl.textContent = t("gh_shared_note");

    if (plaintextIssue) {
      ghAuthPillEl.className = "setup-pill setup-pill--danger";
      ghAuthPillEl.textContent = t("gh_need_attention");
      ghAuthDescEl.textContent = github.error || t("gh_need_attention");
    } else if (github.offline) {
      ghAuthPillEl.className = "setup-pill setup-pill--warn";
      ghAuthPillEl.textContent = t("gh_need_attention");
      ghAuthDescEl.textContent = t("gh_offline");
    } else if (github.logged_in) {
      ghAuthPillEl.className = "setup-pill setup-pill--ok";
      ghAuthPillEl.textContent = t("gh_logged_in");
      ghAuthDescEl.textContent = t("gh_auth_desc_in");
    } else if (unknown) {
      ghAuthPillEl.className = "setup-pill setup-pill--muted";
      ghAuthPillEl.textContent = t("status_unknown");
      ghAuthDescEl.textContent = t("check_failed_hint");
    } else {
      ghAuthPillEl.className = "setup-pill setup-pill--warn";
      ghAuthPillEl.textContent = t("gh_logged_out");
      ghAuthDescEl.textContent = t("gh_auth_desc_out");
    }

    clearChildren(ghAccountMetaEl);
    if (github.logged_in && github.login) {
      addMetaCell(ghAccountMetaEl, t("gh_account_label"), github.login, { mono: true });
      addMetaCell(ghAccountMetaEl, t("gh_cred_store_label"), plaintextIssue ? t("gh_need_attention") : t("gh_cred_store_ok"));
      ghAccountMetaEl.classList.remove("is-hidden-el");
    } else {
      ghAccountMetaEl.classList.add("is-hidden-el");
    }

    /* Device code box: visible ONLY during phase === "device" */
    if (state.ghLogin.active && state.ghLogin.phase === "device" && state.ghLogin.code) {
      ghDeviceHeadingEl.textContent = t("gh_device_heading");
      ghDeviceCodeEl.textContent = state.ghLogin.code;
      ghCopyCodeBtnEl.textContent = t("gh_copy_code");
      ghDeviceWarnEl.textContent = t("gh_device_warn");
      ghDeviceNoteEl.textContent = t("gh_device_note");
      if (state.ghLogin.url) {
        ghDeviceUrlEl.textContent = state.ghLogin.url;
        ghCopyUrlBtnEl.textContent = t("gh_copy_url");
        ghDeviceUrlBoxEl.classList.remove("is-hidden-el");
      } else {
        ghDeviceUrlEl.textContent = "";
        ghDeviceUrlBoxEl.classList.add("is-hidden-el");
      }
      ghDeviceBoxEl.classList.remove("is-hidden-el");
    } else {
      clearGhDeviceSecrets();
    }

    ghLoginErrorEl.textContent = state.ghLogin.error || "";
    ghLoginErrorEl.classList.toggle("is-hidden-el", !state.ghLogin.error);

    var anyJobBusy = state.installJob.active || state.ghLogin.active;
    /* Label and state are set on every render so the button is never a blank block. */
    ghLoginBtnEl.textContent = state.ghLogin.active && !state.ghLogin.cancelling ? t("gh_logging_in")
      : t(state.ghLogin.error ? "gh_retry_btn" : "gh_login_btn");
    if (github.logged_in && !plaintextIssue && !state.ghLogin.active) {
      ghLoginBtnEl.classList.add("is-hidden-el");
      ghLoginBtnEl.disabled = true;
    } else {
      ghLoginBtnEl.classList.remove("is-hidden-el");
      ghLoginBtnEl.disabled = !ghToolOk || github.offline || plaintextIssue || anyJobBusy;
    }
    ghCancelBtnEl.textContent = t(state.ghLogin.cancelling ? "gh_cancelling" : "gh_cancel_btn");
    ghCancelBtnEl.disabled = state.ghLogin.cancelling;
    ghCancelBtnEl.classList.toggle("is-hidden-el", !state.ghLogin.active);
    renderLaterButton();

    if (state.ghLogin.active && !state.ghLogin.cancelling) {
      var pKey = "gh_phase_" + (state.ghLogin.phase || "starting");
      ghLoginPhaseTextEl.textContent = t(pKey);
    } else {
      ghLoginPhaseTextEl.textContent = "";
    }

    /* Commit identity card */
    ghIdentityTitleEl.textContent = t("gh_identity_title");
    var idReady = Boolean(identity.source && identity.source !== "missing");
    ghIdentityPillEl.className = "setup-pill " + (idReady ? "setup-pill--ok" : (unknown ? "setup-pill--muted" : "setup-pill--warn"));
    ghIdentityPillEl.textContent = t(idReady ? "gh_identity_ok" : (unknown ? "status_unknown" : "gh_identity_missing"));

    clearChildren(ghIdentityMetaEl);
    var srcLabel = identity.source === "imported"
      ? t("gh_id_src_imported")
      : (identity.source === "github" ? t("gh_id_src_github") : t("gh_id_src_missing"));
    addMetaCell(ghIdentityMetaEl, t("gh_id_name"), identity.name || t("none_val"));
    addMetaCell(ghIdentityMetaEl, t("gh_id_email"), identity.email || t("none_val"), { mono: true });
    addMetaCell(ghIdentityMetaEl, t("gh_id_source"), srcLabel, { full: true });

    /* Signing in checks everything again by itself; only a signed-in account without a name needs the button. */
    ghIdentityMissingNoteEl.textContent = t(github.logged_in ? "gh_identity_recheck_note" : "gh_identity_missing_note");
    ghIdentityMissingNoteEl.classList.toggle("is-hidden-el", idReady || unknown);

    renderDevicesCard();
  }

  function checkDevicesAfterGithubLogin(force) {
    if (!window.DotBridgeData || typeof window.DotBridgeData.devicesStatus !== "function") return;
    var ghToolOk = Boolean(state.status && state.status.git && state.status.git.available && state.status.gh && state.status.gh.available);
    var github = (state.status && state.status.github) || { logged_in: false, login: null, plaintext: false };
    var cleanGh = Boolean(ghToolOk && github.logged_in && github.plaintext === false && !github.offline);
    if (!cleanGh) {
      state.devices.checkedForLogin = null;
      state.devices.status = null;
      state.devices.repositories = [];
      state.devices.loading = false;
      renderDevicesCard();
      return;
    }
    var loginKey = github.login || "__gh__";
    if (!force && state.devices.checkedForLogin === loginKey) return;
    state.devices.checkedForLogin = loginKey;
    state.devices.loading = true;
    state.devices.error = "";

    window.DotBridgeData.devicesStatus().then(function (devSt) {
      if (state.devices.checkedForLogin !== loginKey) return;
      state.devices.status = (devSt && devSt.ok !== false) ? devSt : null;
      if (!state.devices.nameDirty && state.devices.status && state.devices.status.default_name) {
        state.devices.nameDraft = state.devices.status.default_name;
      }
      if (state.devices.status && state.devices.status.status === "disabled" &&
          typeof window.DotBridgeData.devicesDiscover === "function") {
        return window.DotBridgeData.devicesDiscover().then(function (disc) {
          if (state.devices.checkedForLogin !== loginKey) return;
          state.devices.repositories = (disc && disc.ok && Array.isArray(disc.repositories)) ? disc.repositories : [];
          if (state.devices.selectedRepoIdx >= state.devices.repositories.length) {
            state.devices.selectedRepoIdx = 0;
          }
        });
      }
      state.devices.repositories = [];
    }).catch(function () {
      if (state.devices.checkedForLogin !== loginKey) return;
      state.devices.repositories = [];
    }).finally(function () {
      if (state.devices.checkedForLogin !== loginKey) return;
      state.devices.loading = false;
      renderDevicesCard();
    });
  }

  var pairingTimer = null;
  function watchPairing() {
    var waiting = state.devices.status;
    if (pairingTimer || !waiting || waiting.status !== "waiting" || !window.DotBridgeData.hasBackend()) return;
    // Only read the local snapshot. The native device worker handles the network.
    pairingTimer = setTimeout(function () {
      if (state.devices.status !== waiting) {
        pairingTimer = null;
        watchPairing();
        return;
      }
      window.DotBridgeData.devicesStatus().then(function (next) {
        if (state.devices.status !== waiting || !next || !next.ok) return;
        if (next.status === "active" && next.me === waiting.me && next.key === waiting.key) {
          showToast(t("dev_connected"));
        }
        state.devices.status = next;
        if (next.status !== "waiting" || next.code !== waiting.code) renderDevicesCard();
      }).catch(function () {}).finally(function () {
        pairingTimer = null;
        watchPairing();
      });
    }, 1000);
  }

  function renderDevicesCard() {
    if (!ghDevicesCardEl) return;
    var ghToolOk = Boolean(state.status && state.status.git && state.status.git.available && state.status.gh && state.status.gh.available);
    var github = (state.status && state.status.github) || { logged_in: false, login: null, plaintext: false };
    var cleanGh = Boolean(ghToolOk && github.logged_in && github.plaintext === false && !github.offline);
    var devSt = state.devices.status;
    var repos = state.devices.repositories || [];

    if (!cleanGh || state.devices.skipped || !devSt) {
      ghDevicesCardEl.classList.add("is-hidden-el");
      return;
    }

    var isWaiting = devSt.status === "waiting";
    var isJustReset = state.devices.justReset && devSt.status === "active";
    var reconnect = ["removed", "expired", "rejected"].includes(devSt.status);
    if (reconnect) repos = [devSt];
    var isDiscoverable = reconnect || (devSt.status === "disabled" && repos.length > 0);
    if (!isWaiting) {
      ghDevicesCodeEl.textContent = "";
      ghDevicesCodeBoxEl.classList.add("is-hidden-el");
    }

    if (!isWaiting && !isJustReset && !isDiscoverable) {
      ghDevicesCardEl.classList.add("is-hidden-el");
      return;
    }

    ghDevicesCardEl.classList.remove("is-hidden-el");
    ghDevicesTitleEl.textContent = t("dev_title");
    ghDevicesErrorEl.textContent = state.devices.error || "";
    ghDevicesErrorEl.classList.toggle("is-hidden-el", !state.devices.error);

    if (isWaiting) {
      ghDevicesPillEl.className = "setup-pill setup-pill--info";
      ghDevicesPillEl.textContent = t("dev_pill_waiting");
      ghDevicesDescEl.textContent = "";
      ghDevicesDescEl.classList.add("is-hidden-el");
      ghDevicesRepoFieldEl.classList.add("is-hidden-el");
      ghDevicesNameFieldEl.classList.add("is-hidden-el");
      ghDevicesDoneBoxEl.classList.add("is-hidden-el");
      ghDevicesActionsEl.classList.add("is-hidden-el");
      ghDevicesResetRowEl.classList.add("is-hidden-el");

      ghDevicesCodeHeadingEl.textContent = t("dev_code_heading");
      ghDevicesCodeEl.textContent = devSt.code || "";
      ghDevicesCodeHintEl.textContent = t("dev_code_hint");
      ghDevicesCodeBoxEl.classList.remove("is-hidden-el");
      watchPairing();
      return;
    }

    if (isJustReset) {
      ghDevicesPillEl.className = "setup-pill setup-pill--ok";
      ghDevicesPillEl.textContent = t("dev_pill_reset");
      ghDevicesDescEl.textContent = "";
      ghDevicesDescEl.classList.add("is-hidden-el");
      ghDevicesRepoFieldEl.classList.add("is-hidden-el");
      ghDevicesNameFieldEl.classList.add("is-hidden-el");
      ghDevicesCodeBoxEl.classList.add("is-hidden-el");
      ghDevicesActionsEl.classList.add("is-hidden-el");
      ghDevicesResetRowEl.classList.add("is-hidden-el");

      ghDevicesDoneBoxEl.textContent = t("dev_reset_done");
      ghDevicesDoneBoxEl.classList.remove("is-hidden-el");
      return;
    }

    var repo = repos[state.devices.selectedRepoIdx] || repos[0];
    var devList = Array.isArray(repo.devices) ? repo.devices : [];
    var sep = DotBridgeI18n.listSep();
    var namesStr = devList.map(function (d) { return (d && (d.name || d.id)) || ""; }).filter(Boolean).join(sep);

    ghDevicesPillEl.className = "setup-pill setup-pill--info";
    ghDevicesPillEl.textContent = t(!reconnect ? "dev_pill_found"
      : devSt.status === "removed" ? "dev_pill_disconnected" : "dev_pill_not_connected");
    ghDevicesDescEl.textContent = reconnect && devSt.warning ? devSt.warning : DotBridgeI18n.TN("shell.devices_found", devList.length, { names: namesStr });
    ghDevicesDescEl.classList.remove("is-hidden-el");

    if (repos.length > 1) {
      ghDevicesRepoLabelEl.textContent = t("dev_repo_label");
      clearChildren(ghDevicesRepoSelectEl);
      repos.forEach(function (r, idx) {
        var opt = document.createElement("option");
        opt.value = String(idx);
        var inRepo = Array.isArray(r.devices) ? r.devices.length : 0;
        opt.textContent = DotBridgeI18n.TN("shell.devices_repo_option", inRepo, { key: r.key });
        ghDevicesRepoSelectEl.appendChild(opt);
      });
      ghDevicesRepoSelectEl.value = String(state.devices.selectedRepoIdx);
      ghDevicesRepoSelectEl.disabled = state.devices.busy;
      ghDevicesRepoFieldEl.classList.remove("is-hidden-el");
    } else {
      ghDevicesRepoFieldEl.classList.add("is-hidden-el");
    }

    ghDevicesNameLabelEl.textContent = t("dev_name_label");
    ghDevicesNameHintEl.textContent = t("dev_name_hint");
    if (document.activeElement !== ghDevicesNameInputEl) {
      ghDevicesNameInputEl.value = state.devices.nameDraft;
    }
    ghDevicesNameInputEl.disabled = state.devices.busy;
    ghDevicesNameFieldEl.classList.remove("is-hidden-el");

    ghDevicesCodeBoxEl.classList.add("is-hidden-el");
    ghDevicesDoneBoxEl.classList.add("is-hidden-el");

    ghDevicesJoinBtnEl.textContent = t(reconnect ? "dev_reconnect" : "dev_join_btn");
    ghDevicesSkipBtnEl.textContent = t("dev_skip_btn");
    ghDevicesJoinBtnEl.disabled = state.devices.busy;
    ghDevicesSkipBtnEl.disabled = state.devices.busy;
    ghDevicesActionsEl.classList.remove("is-hidden-el");

    ghDevicesResetBtnEl.textContent = t("dev_reset_link");
    ghDevicesResetBtnEl.disabled = state.devices.busy;
    ghDevicesResetRowEl.classList.remove("is-hidden-el");
  }

  function selectedDiscoveredRepo() {
    var dev = state.devices.status;
    if (dev && ["removed", "expired", "rejected"].includes(dev.status)) return dev;
    var repos = state.devices.repositories || [];
    if (!repos.length) return null;
    return repos[state.devices.selectedRepoIdx] || repos[0];
  }

  function promptDeviceStartAction(action) {
    var repo = selectedDiscoveredRepo();
    if (!repo || state.devices.busy) return;
    var cleanName = (ghDevicesNameInputEl.value || "").trim();
    if (!cleanName || cleanName.length > 40) {
      state.devices.error = t("dev_name_invalid");
      renderDevicesCard();
      ghDevicesNameInputEl.focus();
      return;
    }
    state.devices.error = "";
    state.devices.busy = true;
    renderDevicesCard();
    renderLaterButton();

    var values = { name: cleanName, key: repo.key, tail: repo.tail };
    window.DotBridgeData.devicesStartPreview(action, values).then(function (preview) {
      state.devices.busy = false;
      renderLaterButton();
      if (!preview || preview.ok === false) {
        state.devices.error = (preview && preview.error) || t("setup_failed");
        renderDevicesCard();
        return;
      }
      renderDevicesCard();
      var isReset = action === "reset";
      openDialog({
        title: isReset ? t("dev_reset_confirm_title") : t("dev_join_confirm_title"),
        confirmLabel: isReset ? t("dev_reset_confirm_btn") : t("dev_join_confirm_btn"),
        danger: isReset,
        buildBody: function (body) {
          if (isReset) {
            var warnBox = document.createElement("div");
            warnBox.className = "setup-callout setup-callout--danger";
            warnBox.textContent = preview.warning || "";
            body.appendChild(warnBox);
          } else {
            var intro = document.createElement("div");
            intro.textContent = t("dev_join_confirm_intro");
            body.appendChild(intro);
          }

          var grid = document.createElement("div");
          grid.className = "setup-meta-grid";
          addMetaCell(grid, t("dev_repo_label"), preview.key || repo.key, { mono: true, full: true });
          addMetaCell(grid, t("dev_name_label"), preview.name || cleanName, { full: true });
          body.appendChild(grid);

          var oldDevices = Array.isArray(preview.devices) ? preview.devices : (repo.devices || []);
          if (oldDevices.length) {
            var heading = document.createElement("div");
            heading.className = "setup-label";
            heading.textContent = isReset ? t("dev_reset_old_heading") : t("dev_existing_label");
            body.appendChild(heading);

            var ul = document.createElement("ul");
            ul.className = "setup-dialog-list";
            oldDevices.forEach(function (d) {
              var li = document.createElement("li");
              li.textContent = (d.name || d.id) + (d.system ? " (" + d.system + ")" : "");
              ul.appendChild(li);
            });
            body.appendChild(ul);
          }
        },
        onConfirm: function () {
          setDialogBusy(true);
          if (!isReset) dialogConfirmBtnEl.textContent = t("dev_join_sending");
          window.DotBridgeData.devicesStartConfirm(action, values, preview.preview_hash, true).then(function (res) {
            closeDialog(true);
            if (!res || res.ok === false) {
              state.devices.error = (res && res.error) || t("setup_failed");
              renderDevicesCard();
              return;
            }
            state.devices.status = res;
            state.devices.repositories = [];
            state.devices.error = "";
            if (isReset) state.devices.justReset = true;
            renderDevicesCard();
          }).catch(function () {
            closeDialog(true);
            state.devices.error = t("setup_failed");
            renderDevicesCard();
          });
        }
      });
    }).catch(function () {
      state.devices.busy = false;
      renderLaterButton();
      state.devices.error = t("setup_failed");
      renderDevicesCard();
    });
  }

  function promptGhLogin() {
    openDialog({
      title: t("gh_confirm_title"),
      confirmLabel: t("gh_confirm_btn"),
      buildBody: function (body) {
        var intro = document.createElement("div");
        intro.textContent = t("gh_confirm_body");
        body.appendChild(intro);

        var ul = document.createElement("ul");
        ul.className = "setup-dialog-list";
        t("gh_confirm_points").forEach(function (pt) {
          var li = document.createElement("li");
          li.textContent = pt;
          ul.appendChild(li);
        });
        body.appendChild(ul);
      },
      onConfirm: function () {
        setDialogBusy(true);
        startGhLogin().then(function () {
          closeDialog(true);
        });
      }
    });
  }

  function startGhLogin() {
    state.ghLogin.error = "";
    clearGhDeviceSecrets();
    return window.DotBridgeData.setupGhLogin(true).then(function (res) {
      if (!res || res.ok === false || !res.job) {
        state.ghLogin.error = (res && res.error) || t("gh_login_fail");
        renderGithubStep();
        return;
      }
      state.ghLogin.active = true;
      state.ghLogin.cancelling = false;
      state.ghLogin.job = res.job;
      state.ghLogin.phase = res.phase || "starting";
      renderGithubStep();
      scheduleGhPoll(true);
    });
  }

  function scheduleGhPoll(immediate) {
    stopGhPoll();
    if (!state.ghLogin.active || !state.ghLogin.job) return;
    state.ghLogin.timer = setTimeout(function () {
      pollGhLogin();
    }, immediate ? 200 : 1000);
  }

  function pollGhLogin() {
    if (!state.ghLogin.active || !state.ghLogin.job) return;
    var jobId = state.ghLogin.job;
    window.DotBridgeData.setupGhPoll(jobId).then(function (res) {
      if (!state.ghLogin.active || state.ghLogin.job !== jobId) return;
      if (!res) {
        finishGhLogin(false, t("gh_login_fail"));
        return;
      }
      state.ghLogin.phase = res.phase || state.ghLogin.phase;

      if (res.phase === "device" && !state.ghLogin.cancelling) {
        state.ghLogin.code = res.code || null;
        state.ghLogin.url = res.url || null;
      } else {
        /* Immediately clear one-time code once leaving device phase */
        clearGhDeviceSecrets();
      }

      if (res.done === true) {
        if (res.github && state.status) {
          state.status.github = res.github;
        }
        if (res.identity && state.status) {
          state.status.identity = res.identity;
        }
        if (res.ok === true) {
          finishGhLogin(true, "");
        } else if (res.phase === "cancelled") {
          endGhLogin("");
          renderGithubStep();
          if (!state.leaving) showToast(t("gh_login_cancelled"));
        } else {
          finishGhLogin(false, res.error || t("gh_login_fail"));
        }
        return;
      }

      if (res.ok === false && res.error) {
        finishGhLogin(false, res.error);
        return;
      }

      renderGithubStep();
      scheduleGhPoll(false);
    }).catch(function () {
      finishGhLogin(false, t("gh_login_fail"));
    });
  }

  /* Asks the backend to stop gh. How the sign-in ended still comes through the poll: it may have
     succeeded in the browser a moment before, and then this computer is signed in. */
  function cancelGhLogin() {
    if (!state.ghLogin.active || state.ghLogin.cancelling) return;
    var jobId = state.ghLogin.job;
    state.ghLogin.cancelling = true;
    clearGhDeviceSecrets();
    renderGithubStep();
    window.DotBridgeData.setupGhCancel().then(function (res) {
      if (!state.ghLogin.active || state.ghLogin.job !== jobId) return;
      if (!res || res.ok === false) {
        state.ghLogin.cancelling = false;
        renderGithubStep();
        showToast((res && res.error) || t("setup_failed"), 3400);
      }
      scheduleGhPoll(true);
    });
  }

  function endGhLogin(error) {
    stopGhPoll();
    state.ghLogin.active = false;
    state.ghLogin.job = null;
    state.ghLogin.phase = null;
    state.ghLogin.cancelling = false;
    clearGhDeviceSecrets();
    state.ghLogin.error = error;
  }

  function finishGhLogin(ok, errMsg) {
    endGhLogin(ok ? "" : (errMsg || t("gh_login_fail")));
    if (ok) {
      showToast(t("gh_login_done"));
    }
    renderGithubStep();
    loadAllData({ forceDevices: Boolean(ok) });
  }

  /* ====== Render & Logic: Step 4 (AI Backend) ====== */

  function getProviderList() {
    if (state.status && Array.isArray(state.status.api) && state.status.api.length) {
      return state.status.api;
    }
    return [];
  }

  function getSelectedProvider() {
    var list = getProviderList();
    for (var i = 0; i < list.length; i += 1) {
      if (list[i] && list[i].id === state.selectedProviderId) return list[i];
    }
    if (list.length) {
      state.selectedProviderId = list[0].id;
      return list[0];
    }
    return null;
  }

  function getCurrentBackendId() {
    if (state.prefs && !state.prefs.choice_required && state.prefs.backend) {
      return state.prefs.backend;
    }
    return null;
  }

  function renderAiStep() {
    /* Only AI command-line tools found on this computer are listed. Missing ones get no row, no
       grey label and no install button, and the copy names no product. */
    var cliList = ((state.status && Array.isArray(state.status.cli)) ? state.status.cli : [])
      .filter(function (c) { return c && c.installed === true; });
    var cliTab = cliList.length > 0 && state.aiTab === "cli";
    var providers = getProviderList();
    var currentBackend = getCurrentBackendId();
    var isSkipped = Boolean(currentBackend === "none");

    /* Skip active banner */
    clearChildren(aiSkipActiveBannerEl);
    if (isSkipped) {
      var bannerTitle = document.createElement("div");
      bannerTitle.className = "setup-callout-title";
      bannerTitle.textContent = t("ai_skip_active_title");
      var bannerBody = document.createElement("div");
      bannerBody.textContent = t("ai_skip_active_body");
      aiSkipActiveBannerEl.appendChild(bannerTitle);
      aiSkipActiveBannerEl.appendChild(bannerBody);
      aiSkipActiveBannerEl.classList.remove("is-hidden-el");
    } else {
      aiSkipActiveBannerEl.classList.add("is-hidden-el");
    }

    /* Two equal choice cards */
    var readyCliCount = cliList.filter(function (c) { return c && c.ready === true; }).length;
    var configuredApiCount = providers.filter(function (p) { return p && p.configured; }).length;

    aiCliNoneNoteEl.textContent = t("ai_cli_none_found");
    aiCliNoneNoteEl.classList.toggle("is-hidden-el", cliList.length > 0 || isSkipped || state.aiTab === "api");
    aiModeCliBtnEl.classList.toggle("is-hidden-el", !cliList.length);
    aiModeCliTitleEl.textContent = t("ai_choice_cli_title");
    aiModeCliDescEl.textContent = t("ai_choice_cli_desc");
    aiModeCliPillEl.textContent = readyCliCount > 0 ? (readyCliCount + t("ai_mode_ready_count")) : t("ai_mode_none_ready");
    aiModeGridEl.classList.toggle("has-choice", state.aiTab !== null);
    aiModeCliPillEl.className = "setup-pill " + (readyCliCount > 0 ? "setup-pill--ok" : "setup-pill--muted");
    aiModeCliBtnEl.classList.toggle("is-active", cliTab);
    aiModeCliBtnEl.setAttribute("aria-selected", cliTab ? "true" : "false");

    aiModeApiTitleEl.textContent = t("ai_choice_api_title");
    aiModeApiDescEl.textContent = t("ai_choice_api_desc");
    aiModeApiPillEl.textContent = configuredApiCount > 0 ? (configuredApiCount + t("ai_mode_configured_count")) : t("ai_mode_none_configured");
    aiModeApiPillEl.className = "setup-pill " + (configuredApiCount > 0 ? "setup-pill--ok" : "setup-pill--muted");
    aiModeApiBtnEl.classList.toggle("is-active", state.aiTab === "api");
    aiModeApiBtnEl.setAttribute("aria-selected", state.aiTab === "api" ? "true" : "false");

    /* CLI Panel */
    aiCliPanelEl.classList.toggle("is-hidden-el", !cliTab);
    aiCliHeadingEl.textContent = t("ai_cli_heading");
    aiCliRecheckHintEl.textContent = t("ai_cli_recheck_hint");
    clearChildren(aiCliListEl);

    cliList.forEach(function (cli) {
      var row = document.createElement("div");
      row.className = "setup-cli-row";

      var infoCol = document.createElement("div");
      infoCol.className = "setup-cli-info";

      var topLine = document.createElement("div");
      topLine.className = "setup-cli-top";

      var nameEl = document.createElement("span");
      nameEl.className = "setup-cli-name";
      nameEl.textContent = cli.label || cli.id;
      topLine.appendChild(nameEl);

      if (cli.version) {
        var verEl = document.createElement("span");
        verEl.className = "setup-cli-ver";
        verEl.textContent = "v" + cli.version;
        topLine.appendChild(verEl);
      }

      var loginPill = document.createElement("span");
      if (cli.logged_in === true) {
        loginPill.className = "setup-pill setup-pill--ok";
        loginPill.textContent = t("ai_cli_logged_in");
      } else if (cli.logged_in === false) {
        loginPill.className = "setup-pill setup-pill--warn";
        loginPill.textContent = t("ai_cli_not_logged_in");
      } else {
        loginPill.className = "setup-pill setup-pill--muted";
        loginPill.textContent = t("ai_cli_login_unknown");
      }
      topLine.appendChild(loginPill);

      if (currentBackend === cli.id && cli.ready) {
        var defPill = document.createElement("span");
        defPill.className = "setup-pill setup-pill--info";
        defPill.textContent = t("ai_cli_current_tag");
        topLine.appendChild(defPill);
      }

      infoCol.appendChild(topLine);
      row.appendChild(infoCol);

      var actionsCol = document.createElement("div");
      actionsCol.className = "setup-cli-actions";

      if (cli.logged_in !== true) {
        var loginBtn = document.createElement("button");
        loginBtn.type = "button";
        loginBtn.className = "setup-btn setup-btn--soft setup-btn--sm";
        loginBtn.textContent = t("ai_cli_login_btn");
        loginBtn.addEventListener("click", function () {
          promptCliLogin(cli);
        });
        actionsCol.appendChild(loginBtn);
      }
      if (cli.ready === true && currentBackend !== cli.id) {
        var useBtn = document.createElement("button");
        useBtn.type = "button";
        useBtn.className = "setup-btn setup-btn--primary setup-btn--sm";
        useBtn.textContent = t("ai_cli_use_btn");
        useBtn.addEventListener("click", function () {
          chooseBackend(cli.id);
        });
        actionsCol.appendChild(useBtn);
      }

      row.appendChild(actionsCol);
      aiCliListEl.appendChild(row);
    });

    /* API Panel */
    aiApiPanelEl.classList.toggle("is-hidden-el", state.aiTab !== "api");
    aiApiBillingNoteEl.textContent = t("ai_api_billing_note");

    var selectedProv = getSelectedProvider();
    aiApiProtocolLabelEl.textContent = t("ai_api_protocol");
    clearChildren(aiApiProtocolEl);
    Object.keys(API_FORMATS).forEach(function (id) {
      var provider = providers.find(function (p) { return p.id === id; });
      if (!provider) return;
      var option = document.createElement("option");
      option.value = id;
      option.textContent = API_FORMATS[id].name + (provider.configured ? " ✓" : "");
      aiApiProtocolEl.appendChild(option);
    });
    [aiApiProtocolEl, aiApiModelInputEl, aiApiUrlInputEl, aiApiKeyInputEl,
      aiApiResetEl, aiApiTestBtnEl, aiApiSaveBtnEl].forEach(function (control) {
      control.disabled = state.apiBusy || !selectedProv;
    });
    if (selectedProv) {
      aiApiProtocolEl.value = selectedProv.id;
      var format = API_FORMATS[selectedProv.id];
      if (selectedProv.configured && selectedProv.masked_tail) {
        aiApiSavedPillEl.className = "setup-pill setup-pill--ok";
        aiApiSavedPillEl.textContent = t("ai_api_saved_tag").replace("{tail}", selectedProv.masked_tail);
        aiApiDeleteBtnEl.classList.remove("is-hidden-el");
      } else {
        aiApiSavedPillEl.className = "setup-pill setup-pill--muted";
        aiApiSavedPillEl.textContent = t("ai_api_unsaved_tag");
        aiApiDeleteBtnEl.classList.add("is-hidden-el");
      }
      aiApiDeleteBtnEl.textContent = t("ai_api_delete_btn");
      aiApiDeleteBtnEl.disabled = state.apiBusy;

      aiApiKeyLabelEl.textContent = t("ai_api_key_label");
      aiApiKeyHintEl.textContent = t("ai_api_key_hint");
      aiApiModelLabelEl.textContent = t("ai_api_model_label");
      aiApiUrlLabelEl.textContent = t("ai_api_url_label");

      var draft = state.apiFormDrafts[selectedProv.id] || {
        model: selectedProv.model || "",
        base_url: selectedProv.base_url || ""
      };
      state.apiFormDrafts[selectedProv.id] = draft;

      if (document.activeElement !== aiApiModelInputEl) {
        aiApiModelInputEl.value = draft.model;
      }
      aiApiModelInputEl.placeholder = selectedProv.model || "";

      if (document.activeElement !== aiApiUrlInputEl) aiApiUrlInputEl.value = draft.base_url;
      updateKeyPlaceholder(selectedProv);
      aiApiUrlInputEl.placeholder = format.base;
      aiApiResetEl.textContent = t("api_reset");
      aiApiResetEl.onclick = function () {
        aiApiUrlInputEl.value = format.base;
        editApiAddress();
      };
      aiApiUrlHintEl.textContent = t("ai_api_url_hint").replace("{path}", format.path);

      aiApiFeedbackEl.textContent = state.apiFeedback.text || "";
      aiApiFeedbackEl.className = "setup-api-test-msg" +
        (state.apiFeedback.kind === "ok" ? " is-ok" : (state.apiFeedback.kind === "error" ? " is-error" : ""));

      aiApiTestBtnEl.textContent = t(state.apiBusy === "test" ? "ai_api_testing" : "ai_api_test_btn");
      aiApiSaveBtnEl.textContent = t(state.apiBusy === "save" ? "ai_api_saving" : "ai_api_save_btn");
    }

    /* Default backend chooser (shown whenever >= 1 CLI/API backend is available) */
    var availBackends = (state.status && Array.isArray(state.status.options))
      ? state.status.options.filter(function (o) { return o && o.id !== "none" && o.available; })
      : [];

    if (availBackends.length > 0) {
      aiDefaultCardEl.classList.remove("is-hidden-el");
      aiDefaultTitleEl.textContent = t("ai_default_title");
      aiDefaultDescEl.textContent = t("ai_default_desc");

      var activeMatch = availBackends.find(function (o) { return o.id === currentBackend; });
      if (activeMatch) {
        aiDefaultCurrentPillEl.textContent = t("ai_default_current") + activeMatch.label;
        aiDefaultCurrentPillEl.classList.remove("is-hidden-el");
      } else {
        aiDefaultCurrentPillEl.classList.add("is-hidden-el");
      }

      clearChildren(aiDefaultOptionsEl);
      var visibleApi = selectedProv && selectedProv.configured ? selectedProv.id : currentBackend;
      if (!API_FORMATS[visibleApi]) {
        var firstApi = availBackends.find(function (opt) { return API_FORMATS[opt.id]; });
        visibleApi = firstApi && firstApi.id;
      }
      availBackends.forEach(function (opt) {
        if (API_FORMATS[opt.id] && opt.id !== visibleApi) return;
        var selected = opt.id === currentBackend;
        var btn = document.createElement("button");
        btn.type = "button";
        btn.className = "setup-option-chip" + (selected ? " is-active" : "");
        btn.setAttribute("role", "radio");
        btn.setAttribute("aria-checked", selected ? "true" : "false");

        var textEl = document.createElement("span");
        textEl.textContent = opt.label + (opt.detail ? (" (" + opt.detail + ")") : "");
        var dotEl = document.createElement("span");
        dotEl.className = "setup-option-dot";

        btn.appendChild(textEl);
        btn.appendChild(dotEl);
        btn.addEventListener("click", function () {
          chooseBackend(opt.id);
        });
        aiDefaultOptionsEl.appendChild(btn);
      });
    } else {
      aiDefaultCardEl.classList.add("is-hidden-el");
    }

    /* Secondary skip row */
    aiSkipDescEl.textContent = t("ai_skip_desc");
    aiSkipBtnEl.textContent = t("ai_skip_btn");
    aiSkipRowEl.classList.toggle("is-hidden-el", isSkipped);
  }

  function promptCliLogin(cli) {
    var cmd = cli.login_command;

    openDialog({
      title: t("ai_cli_confirm_login_title") + (cli.label || cli.id),
      confirmLabel: t("ai_cli_confirm_btn"),
      buildBody: function (body) {
        var intro = document.createElement("div");
        intro.textContent = t("ai_cli_confirm_intro");
        body.appendChild(intro);

        var pre = document.createElement("pre");
        pre.className = "setup-dialog-cmd";
        pre.textContent = cmd || "";
        body.appendChild(pre);

        var copyRow = document.createElement("div");
        copyRow.className = "setup-btn-row";
        var copyBtn = document.createElement("button");
        copyBtn.type = "button";
        copyBtn.className = "setup-btn setup-btn--soft setup-btn--sm";
        copyBtn.textContent = t("copy");
        copyBtn.addEventListener("click", function () {
          copyText(cmd || "");
        });
        copyRow.appendChild(copyBtn);
        body.appendChild(copyRow);

        /* The intro ends with a colon that leads into the command; what to do afterwards follows it. */
        var after = document.createElement("div");
        after.textContent = t("cli_restart");
        body.appendChild(after);
      },
      onConfirm: function () {
        setDialogBusy(true);
        window.DotBridgeData.setupOpenCli(cli.id, "login", true, cmd).then(function (res) {
          closeDialog(true);
          if (!res || res.ok === false) {
            showToast((res && res.error) || t("setup_failed"), 3600);
            return;
          }
          showToast(t("ai_cli_opened_toast"), 3200);
          if (!window.DotBridgeData.hasBackend()) {
            refreshStatusAndProviders();
          }
        });
      }
    });
    dialogConfirmBtnEl.disabled = !cmd;
  }

  function chooseBackend(backendId) {
    window.DotBridgeData.setSetupBackend(backendId, false).then(function (res) {
      if (!res || res.ok === false) {
        showToast((res && res.error) || t("setup_failed"), 3400);
        return;
      }
      showToast((res && res.message) || t("ai_backend_switched"));
      refreshStatusAndProviders();
    });
  }

  function promptSkipAi() {
    openDialog({
      title: t("ai_skip_dialog_title"),
      confirmLabel: t("ai_skip_dialog_confirm"),
      buildBody: function (body) {
        if (state.prefs && state.prefs.skip_notice) {
          var notice = document.createElement("div");
          notice.className = "setup-callout setup-callout--warn";
          notice.textContent = state.prefs.skip_notice;
          body.appendChild(notice);
        }
        var ul = document.createElement("ul");
        ul.className = "setup-dialog-list";
        t("ai_skip_dialog_points").forEach(function (pt) {
          var li = document.createElement("li");
          li.textContent = pt;
          ul.appendChild(li);
        });
        body.appendChild(ul);
      },
      onConfirm: function () {
        setDialogBusy(true);
        window.DotBridgeData.setSetupBackend("none", true).then(function (res) {
          closeDialog(true);
          if (!res || res.ok === false) {
            showToast((res && res.error) || t("setup_failed"), 3600);
            return;
          }
          showToast((res && res.message) || t("ai_skip_active_title"));
          refreshStatusAndProviders();
        });
      }
    });
  }

  function confirmEndpoint(save) {
    var prov = getSelectedProvider();
    if (!prov || state.apiBusy) return;
    var key = aiApiKeyInputEl.value.trim();
    var model = aiApiModelInputEl.value.trim();
    var url = window.DotBridgeData.apiBaseUrl(prov.id, aiApiUrlInputEl.value.trim());
    if (!url || !model || (key && (url.includes(key) || model.includes(key)))) {
      state.apiFeedback = { kind: "error", text: t(!url ? "ai_api_err_https"
        : !model ? "ai_api_model_required" : "ai_api_no_secret") };
      renderAiStep();
      return;
    }
    if (!key && (save || !prov.configured || url !== prov.base_url)) {
      state.apiFeedback = { kind: "error", text: t("ai_api_err_need_key") };
      renderAiStep();
      aiApiKeyInputEl.focus();
      return;
    }
    openDialog({
      title: t("api_destination"),
      confirmLabel: t(save ? "ai_api_save_btn" : "ai_api_test_btn"),
      buildBody: function (body) {
        var destination = document.createElement("strong");
        destination.style.overflowWrap = "anywhere";
        destination.textContent = new URL(url).host;
        body.appendChild(destination);
        var details = document.createElement("div");
        details.className = "setup-api-destination";
        details.textContent = API_FORMATS[prov.id].name + " · " + model + "\n" + url;
        body.appendChild(details);
        if (save && prov.configured) {
          var warning = document.createElement("div");
          warning.textContent = t("ai_api_replace");
          body.appendChild(warning);
        }
      },
      onConfirm: function () {
        closeDialog(true);
        if (state.apiBusy) return;
        (save ? saveEndpoint : testEndpoint)(prov, key, model, url);
      }
    });
  }

  function handleApiTest() { confirmEndpoint(false); }
  function handleApiSave() { confirmEndpoint(true); }

  function testEndpoint(prov, keyVal, modelVal, urlVal) {
    state.apiBusy = "test";
    state.apiFeedback = { kind: "", text: t("ai_api_testing") };
    renderAiStep();

    window.DotBridgeData.apiTest(
      prov.id,
      keyVal || null,
      modelVal || null,
      urlVal
    ).then(function (res) {
      state.apiBusy = false;
      if (!res || res.ok === false) {
        state.apiFeedback = { kind: "error", text: (res && res.error) || t("setup_failed") };
      } else {
        state.apiFeedback = { kind: "ok", text: t("ai_api_test_ok") };
      }
      renderAiStep();
    }).catch(function () {
      state.apiBusy = false;
      state.apiFeedback = { kind: "error", text: t("setup_failed") };
      renderAiStep();
    });
  }

  function saveEndpoint(prov, keyVal, modelVal, urlVal) {
    state.apiBusy = "save";
    state.apiFeedback = { kind: "", text: t("ai_api_saving") };
    renderAiStep();

    window.DotBridgeData.apiSave(
      prov.id,
      keyVal,
      modelVal || null,
      urlVal
    ).then(function (res) {
      state.apiBusy = false;
      if (!res || res.ok === false) {
        state.apiFeedback = { kind: "error", text: (res && res.error) || t("setup_failed") };
        renderAiStep();
        return;
      }
      /* Immediately clear API key field after successful save */
      aiApiKeyInputEl.value = "";
      delete state.apiFormDrafts[prov.id];
      state.apiFeedback = { kind: "ok", text: t("ai_api_save_ok") };
      refreshStatusAndProviders();
    }).catch(function () {
      state.apiBusy = false;
      state.apiFeedback = { kind: "error", text: t("setup_failed") };
      renderAiStep();
    });
  }

  function promptApiDelete() {
    var prov = getSelectedProvider();
    if (!prov || state.apiBusy) return;
    if (prov.id === getCurrentBackendId()) {
      state.apiFeedback = {kind: "error", text: t("active_key")};
      renderAiStep();
      return;
    }
    openDialog({
      title: t("ai_api_delete_title"),
      confirmLabel: t("ai_api_delete_confirm"),
      danger: true,
      buildBody: function (body) {
        var p = document.createElement("div");
        p.textContent = t("ai_api_delete_body");
        body.appendChild(p);
      },
      onConfirm: function () {
        setDialogBusy(true);
        window.DotBridgeData.apiDelete(prov.id).then(function (res) {
          closeDialog(true);
          if (!res || res.ok === false) {
            showToast((res && res.error) || t("setup_failed"), 3400);
            return;
          }
          aiApiKeyInputEl.value = "";
          state.apiFeedback = { kind: "", text: "" };
          showToast(t("ai_api_deleted_toast"));
          refreshStatusAndProviders();
        });
      }
    });
  }

  /* ====== Render: Step 5 (Finish) ====== */

  function renderFinishStep() {
    var st = state.status || {};
    var pr = state.prefs || {};
    var ready = canFinish();

    /* Completion banner */
    clearChildren(finishDoneBannerEl);
    if (state.finished && ready) {
      var doneTitle = document.createElement("div");
      doneTitle.className = "setup-callout-title";
      doneTitle.textContent = t("finish_done_title");
      var doneBody = document.createElement("div");
      doneBody.textContent = t("finish_done_body");
      finishDoneBannerEl.appendChild(doneTitle);
      finishDoneBannerEl.appendChild(doneBody);
      finishDoneBannerEl.classList.remove("is-hidden-el");
    } else {
      finishDoneBannerEl.classList.add("is-hidden-el");
    }

    /* 90-day update recommendation banner */
    var anyAged = Boolean(
      (st.python && st.python.update_recommended) ||
      (st.git && st.git.update_recommended) ||
      (st.gh && st.gh.update_recommended)
    );
    clearChildren(finishAgeBannerEl);
    if (anyAged) {
      var ageTitle = document.createElement("div");
      ageTitle.className = "setup-callout-title";
      ageTitle.textContent = t("finish_age_title");
      var ageBody = document.createElement("div");
      ageBody.textContent = t("finish_age_body");
      finishAgeBannerEl.appendChild(ageTitle);
      finishAgeBannerEl.appendChild(ageBody);
      finishAgeBannerEl.classList.remove("is-hidden-el");
    } else {
      finishAgeBannerEl.classList.add("is-hidden-el");
    }

    finishChecklistTitleEl.textContent = t("finish_checklist_title");
    finishReadyPillEl.className = "setup-pill " + (ready ? "setup-pill--ok" : "setup-pill--warn");
    finishReadyPillEl.textContent = ready ? t("finish_ready_yes") : t("finish_ready_no");

    /* Build checklist rows */
    var pyOk = Boolean(st.python && st.python.available);
    var gitOk = Boolean(st.git && st.git.available);
    var ghOk = Boolean(st.gh && st.gh.available);
    var ghLoginOk = Boolean(st.github && st.github.logged_in && st.github.plaintext === false);
    var idOk = Boolean(st.identity && st.identity.source && st.identity.source !== "missing");

    var toolGap = t(state.status ? "tool_missing" : "status_unknown");
    var currentBackend = getCurrentBackendId();
    var aiDetail = t("sum_ai_unselected");
    var aiState = "missing";
    if (currentBackend === "none") {
      aiDetail = t("sum_ai_skipped");
      aiState = "ok";
    } else if (currentBackend) {
      var matchOpt = (state.status && Array.isArray(state.status.options))
        ? state.status.options.find(function (o) { return o && o.id === currentBackend; })
        : null;
      aiDetail = matchOpt ? (matchOpt.label + (matchOpt.detail ? (" (" + matchOpt.detail + ")") : "")) : currentBackend;
      aiState = aiReady() ? "ok" : "missing";
    }

    var langMap = { zh: "中文", en: "English", ja: "日本語" };  // i18n: lang-name
    var handoffLabel = t("pref_handoff_none");
    if (pr.handoff_target && Array.isArray(pr.handoff_options)) {
      var matchH = pr.handoff_options.find(function (h) { return h && h.id === pr.handoff_target; });
      if (matchH) handoffLabel = matchH.label;
    }
    var prefsDetail = t("sum_prefs_detail")
      .replace("{lang}", langMap[state.lang] || state.lang)
      .replace("{handoff}", handoffLabel);

    var rows = [
      {
        name: t("sum_python"),
        required: true,
        state: pyOk ? "ok" : "missing",
        detail: pyOk ? ("v" + (st.python.version || "")) : t(state.status ? "status_missing" : "status_unknown"),
        step: null
      },
      {
        name: t("sum_git"),
        required: true,
        state: gitOk ? "ok" : "missing",
        detail: gitOk ? (st.git.version || t("status_ready")) : ((st.git && st.git.error) || toolGap),
        step: 1
      },
      {
        name: t("sum_gh"),
        required: true,
        state: ghOk ? "ok" : "missing",
        detail: ghOk ? ("v" + (st.gh.version || "")) : ((st.gh && st.gh.error) || toolGap),
        step: 1
      },
      {
        name: t("sum_github"),
        required: true,
        state: ghLoginOk ? "ok" : "missing",
        detail: ghLoginOk
          ? (st.github.login || t("gh_logged_in"))
          : ((st.github && st.github.error) || t(state.status ? "gh_logged_out" : "status_unknown")),
        step: 2
      },
      {
        name: t("sum_identity"),
        required: true,
        state: idOk ? "ok" : "missing",
        detail: idOk
          ? ((st.identity.name || "") + " <" + (st.identity.email || "") + ">")
          : t(state.status ? "gh_id_src_missing" : "status_unknown"),
        step: 2
      },
      {
        name: t("sum_ai"),
        required: true,
        state: aiState,
        detail: aiDetail,
        step: 3
      },
      {
        name: t("sum_prefs"),
        required: false,
        state: "ok",
        detail: prefsDetail,
        path: pr.default_workdir || "",
        step: 0
      }
    ];

    clearChildren(finishSummaryListEl);
    rows.forEach(function (r) {
      var row = document.createElement("div");
      row.className = "setup-summary-row";

      var left = document.createElement("div");
      left.className = "setup-summary-left";

      var icon = document.createElement("span");
      icon.className = "setup-summary-icon " +
        (r.state === "ok" ? "is-ok" : (r.state === "missing" ? "is-missing" : "is-optional"));
      icon.textContent = r.state === "ok" ? "✓" : (r.state === "missing" ? "!" : "·");

      var copy = document.createElement("div");
      copy.className = "setup-summary-copy";

      var headLine = document.createElement("div");
      headLine.className = "setup-summary-head";
      var nameEl = document.createElement("span");
      nameEl.className = "setup-summary-name";
      nameEl.textContent = r.name;
      var tagEl = document.createElement("span");
      tagEl.className = "setup-req-tag" + (r.required ? " setup-req-tag--required" : "");
      tagEl.textContent = r.required ? t("req_badge") : t("opt_badge");
      headLine.appendChild(nameEl);
      headLine.appendChild(tagEl);

      var detEl = document.createElement("div");
      detEl.className = "setup-summary-detail";
      detEl.textContent = r.detail;
      if (r.path !== undefined) {
        // The path, at the end of the sentence, in a face of its own: Japanese interface fonts draw the backslash
        // as a yen sign.
        detEl.textContent = r.detail.replace("{workdir}", "");
        var pathEl = document.createElement("span");
        if (r.path) pathEl.className = "setup-runtime-mono";
        pathEl.textContent = r.path || t("sum_workdir_empty");
        detEl.appendChild(pathEl);
      }

      copy.appendChild(headLine);
      copy.appendChild(detEl);
      left.appendChild(icon);
      left.appendChild(copy);
      row.appendChild(left);

      if (r.step !== null && r.state !== "ok") {
        var fixBtn = document.createElement("button");
        fixBtn.type = "button";
        fixBtn.className = "setup-btn setup-btn--soft setup-btn--sm";
        fixBtn.textContent = t("fix_now");
        fixBtn.addEventListener("click", function () {
          goToStep(r.step);
        });
        row.appendChild(fixBtn);
      }

      finishSummaryListEl.appendChild(row);
    });

    /* Runtime versions & upstream release dates table */
    finishRuntimeTitleEl.textContent = t("finish_runtime_title");
    rtColNameEl.textContent = t("rt_col_name");
    rtColVersionEl.textContent = t("rt_col_version");
    rtColDateEl.textContent = t("rt_col_date");
    rtColAgeEl.textContent = t("rt_col_age");

    clearChildren(finishRuntimeTbodyEl);
    var runtimes = [
      { label: "Python", data: st.python },
      { label: "Git", data: st.git },
      { label: "GitHub CLI (gh)", data: st.gh }
    ];
    runtimes.forEach(function (rt) {
      var tr = document.createElement("tr");
      var d = rt.data || {};

      var tdName = document.createElement("td");
      tdName.textContent = rt.label;

      var tdVer = document.createElement("td");
      tdVer.className = "setup-runtime-mono";
      tdVer.textContent = d.version || t("none_val");

      var tdDate = document.createElement("td");
      tdDate.className = "setup-runtime-mono";
      tdDate.textContent = d.release_date || t("none_val");

      var tdAge = document.createElement("td");
      if (typeof d.age_days === "number") {
        tdAge.textContent = String(d.age_days) + t("days_unit") + (d.update_recommended ? t("rt_age_warn") : "");
      } else {
        tdAge.textContent = t("none_val");
      }

      tr.appendChild(tdName);
      tr.appendChild(tdVer);
      tr.appendChild(tdDate);
      tr.appendChild(tdAge);
      finishRuntimeTbodyEl.appendChild(tr);
    });
  }

  /* ====== Navigation & Orchestration ====== */

  function renderAll() {
    renderRail();
    renderHeaderAndFooter();
    if (!state.loaded) return;
    renderPrefsStep();
    renderToolsStep();
    renderGithubStep();
    renderAiStep();
    renderFinishStep();
  }

  function goToStep(nextIdx) {
    var clamped = Math.max(0, Math.min(STEP_IDS.length - 1, nextIdx));
    if (clamped === state.stepIndex) return;

    /* Clear any unsaved API key input when leaving AI Backend step */
    if (state.stepIndex === 3 && aiApiKeyInputEl) {
      aiApiKeyInputEl.value = "";
    }

    /* Leaving step 1 while something is not saved (being saved, or refused): not before it is. */
    if (state.stepIndex === 0 && prefsDirty()) {
      state.prefDraft.errors = { handoff: "", workdir: "" };
      savePreferences().then(function (ok) {
        if (!ok) return;
        state.stepIndex = clamped;
        renderAll();
      });
      return;
    }

    state.stepIndex = clamped;
    renderAll();
  }

  function handleFinish() {
    if (!canFinish()) return;
    finishBtnEl.disabled = true;
    setChecking(true);
    /* The whole final check is one request: if the window is closed meanwhile, the backend still finishes it. */
    window.DotBridgeData.setupFinish().catch(function () { return null; }).then(function (res) {
      setChecking(false);
      if (res && res.ok !== false) {
        state.finished = true;
        renderAll();
        showToast(t("finish_done_title"), 3200);
        return null;
      }
      /* Something has changed since the last check: ask again, so the steps show what. */
      return loadAllData().then(function () {
        showToast((res && res.error) || t("footer_finish_blocked"), 3400);
      });
    });
  }

  function handleLater() {
    /* Later, and the close button at the top right: close without finishing. Every other choice
       is saved when it is made; an unsaved handoff or work folder on step 1 is saved first. If
       that save is refused, the window stays: the reason is scrolled into view with a line that Later
       now closes without saving, and the next click does so (no toast, it would cover the
       footer). A choice still on its way, the language too, is waited for; a language refused
       meanwhile keeps the window as well. The window does not stay open for an answer that takes
       longer than SAVE_WAIT (a folder on a network drive): the save goes on without it. The page
       cannot close its own window, so the backend does it; no toast on the way out. The window can
       come back while something is still running, so everything here is left as it was. */
    if (laterBtnEl.disabled) return;
    closeDialog(false);
    state.leaving = true;
    renderLaterButton();
    var refused = state.prefDraft.errors.handoff || state.prefDraft.errors.workdir;
    var mustSave = state.stepIndex === 0 && prefsDirty() && !refused;
    var refusals = languageRefusals;
    var saving = (mustSave ? savePreferences() : Promise.resolve(true)).then(function (saved) {
      return prefsSettled().then(function () { return saved && languageRefusals === refusals; });
    });
    var waited = new Promise(function (resolve) { setTimeout(function () { resolve(true); }, SAVE_WAIT); });
    Promise.race([saving, waited]).then(function (go) {
      if (!go) return { ok: false };
      return window.DotBridgeData.hasBackend() ? window.DotBridgeData.setupLater() : { ok: false };
    }).then(function (res) {
      state.leaving = false;
      renderLaterButton();
      if (res && res.error) showToast(res.error, 3400);
    }, function () {
      state.leaving = false;
      renderLaterButton();
      showToast(t("setup_failed"), 3400);
    });
  }

  /* ====== Preview-only Mock State Switcher ====== */

  function initMockPresetSwitcher() {
    if (window.DotBridgeData.hasBackend()) {
      setupMockBarEl.classList.add("is-hidden-el");
      return;
    }
    setupMockBarEl.classList.remove("is-hidden-el");
    var presets = window.DotBridgeData.listSetupMockPresets();
    clearChildren(setupMockPresetEl);
    presets.forEach(function (name) {
      var opt = document.createElement("option");
      opt.value = name;
      opt.textContent = name;
      setupMockPresetEl.appendChild(opt);
    });
    setupMockPresetEl.value = window.DotBridgeData.getSetupMockPreset();

    setupMockPresetEl.addEventListener("change", function () {
      applyMockPreset(setupMockPresetEl.value, true);
    });
  }

  function applyMockPreset(presetName, jumpToRelevantStep) {
    stopInstallPoll();
    stopGhPoll();
    clearGhDeviceSecrets();
    state.installJob.active = false;
    state.installJob.tool = null;
    state.installJob.job = null;
    state.installJob.phase = null;
    state.installJob.cancelling = false;
    state.installJob.lastResultByTool = {};
    state.ghLogin.active = false;
    state.ghLogin.job = null;
    state.ghLogin.phase = null;
    state.ghLogin.cancelling = false;
    state.ghLogin.error = "";
    state.selectedProviderId = "api-openai";
    state.apiFormDrafts = {};
    state.apiFeedback = { kind: "", text: "" };
    state.prefDraft.picking = false;
    state.prefDraft.pickerSeq += 1;
    state.prefDraft.pickerNoteKey = "";
    state.aiTab = null;
    state.finished = false;
    state.devices.checkedForLogin = null;
    state.devices.status = null;
    state.devices.repositories = [];
    state.devices.selectedRepoIdx = 0;
    state.devices.nameDraft = "";
    state.devices.nameDirty = false;
    state.devices.skipped = false;
    state.devices.justReset = false;
    state.devices.busy = false;
    state.devices.error = "";
    aiApiKeyInputEl.value = "";

    var activePreset = window.DotBridgeData.setSetupMockPreset(presetName);
    setupMockPresetEl.value = activePreset;

    if (jumpToRelevantStep) {
      if (activePreset === "missing") state.stepIndex = 0;
      else if (["downloading", "old-gh"].includes(activePreset)) state.stepIndex = 1;
      else if (activePreset === "logged-out" || ["plaintext", "offline", "missing-git"].includes(activePreset)) state.stepIndex = 2;
      else if (activePreset === "logged-in" || ["mixed", "active-api", "missing-npm"].includes(activePreset)) state.stepIndex = 3;
      else if (activePreset === "skip") state.stepIndex = 4;
    }

    loadAllData({ resetDrafts: true }).then(function () {
      if (activePreset === "downloading") {
        startToolInstall("git");
      }
    });
  }

  /* ====== Event Listeners ====== */

  setupThemeBtnEl.addEventListener("click", function () {
    applyTheme(state.theme === "dark" ? "light" : "dark");
  });

  recheckBtnEl.addEventListener("click", function () {
    if (state.loading) return;
    loadAllData({ forceDevices: true });
  });

  prefWorkdirInputEl.addEventListener("input", function () {
    changePref("workdir", prefWorkdirInputEl.value);
    renderPrefStatus();
  });
  prefWorkdirInputEl.addEventListener("change", function () { savePreferences(); });  // the field is left
  prefWorkdirInputEl.addEventListener("keydown", function (ev) {
    if (ev.key !== "Enter" || ev.isComposing) return;
    ev.preventDefault();
    savePreferences();
  });

  if (prefWorkdirChooseBtnEl) {
    prefWorkdirChooseBtnEl.addEventListener("click", chooseWorkdirFolder);
  }

  prefWorkdirClearBtnEl.addEventListener("click", function () {
    prefWorkdirInputEl.value = "";
    changePref("workdir", "");
    renderPrefsStep();
    prefWorkdirInputEl.focus();
    savePreferences();
  });

  ghLoginBtnEl.addEventListener("click", promptGhLogin);
  ghCancelBtnEl.addEventListener("click", cancelGhLogin);
  ghCopyCodeBtnEl.addEventListener("click", function () {
    if (state.ghLogin.code) copyText(state.ghLogin.code);
  });
  ghCopyUrlBtnEl.addEventListener("click", function () {
    if (state.ghLogin.url) copyText(state.ghLogin.url);
  });

  if (ghDevicesRepoSelectEl) {
    ghDevicesRepoSelectEl.addEventListener("change", function () {
      state.devices.selectedRepoIdx = Number(ghDevicesRepoSelectEl.value) || 0;
      state.devices.error = "";
      renderDevicesCard();
    });
  }
  if (ghDevicesNameInputEl) {
    ghDevicesNameInputEl.addEventListener("input", function () {
      state.devices.nameDraft = ghDevicesNameInputEl.value;
      state.devices.nameDirty = true;
      state.devices.error = "";
      ghDevicesErrorEl.classList.add("is-hidden-el");
    });
  }
  if (ghDevicesJoinBtnEl) {
    ghDevicesJoinBtnEl.addEventListener("click", function () {
      promptDeviceStartAction("join");
    });
  }
  if (ghDevicesSkipBtnEl) {
    ghDevicesSkipBtnEl.addEventListener("click", function () {
      state.devices.skipped = true;
      renderDevicesCard();
    });
  }
  if (ghDevicesResetBtnEl) {
    ghDevicesResetBtnEl.addEventListener("click", function () {
      promptDeviceStartAction("reset");
    });
  }

  aiModeCliBtnEl.addEventListener("click", function () {
    if (aiApiKeyInputEl) aiApiKeyInputEl.value = "";
    state.aiTab = "cli";
    renderAiStep();
  });

  aiModeApiBtnEl.addEventListener("click", function () {
    state.aiTab = "api";
    renderAiStep();
  });

  function clearApiFeedback() {
    state.apiFeedback = { kind: "", text: "" };
    aiApiFeedbackEl.textContent = "";
  }

  function updateKeyPlaceholder(prov) {
    var saved = prov.configured && window.DotBridgeData.apiBaseUrl(prov.id, aiApiUrlInputEl.value.trim()) === prov.base_url;
    aiApiKeyInputEl.placeholder = t(saved ? "ai_api_stored_key" : "ai_api_key_placeholder");
  }

  function editApiAddress() {
    var prov = getSelectedProvider();
    if (!prov) return;
    state.apiFormDrafts[prov.id].base_url = aiApiUrlInputEl.value;
    aiApiKeyInputEl.value = "";
    updateKeyPlaceholder(prov);
    clearApiFeedback();
  }

  aiApiProtocolEl.addEventListener("change", function () {
    if (state.apiBusy || state.selectedProviderId === aiApiProtocolEl.value) return;
    state.selectedProviderId = aiApiProtocolEl.value;
    aiApiKeyInputEl.value = "";
    clearApiFeedback();
    renderAiStep();
  });
  aiApiModelInputEl.addEventListener("input", function () {
    var prov = getSelectedProvider();
    if (prov) state.apiFormDrafts[prov.id].model = aiApiModelInputEl.value;
    clearApiFeedback();
  });
  aiApiUrlInputEl.addEventListener("input", editApiAddress);
  aiApiKeyInputEl.addEventListener("input", clearApiFeedback);

  aiApiTestBtnEl.addEventListener("click", handleApiTest);
  aiApiSaveBtnEl.addEventListener("click", handleApiSave);
  aiApiDeleteBtnEl.addEventListener("click", promptApiDelete);
  aiSkipBtnEl.addEventListener("click", promptSkipAi);

  backBtnEl.addEventListener("click", function () {
    goToStep(state.stepIndex - 1);
  });

  nextBtnEl.addEventListener("click", function () {
    goToStep(state.stepIndex + 1);
  });

  finishBtnEl.addEventListener("click", handleFinish);
  laterBtnEl.addEventListener("click", handleLater);
  closeBtnEl.addEventListener("click", handleLater);
  minimizeBtnEl.addEventListener("click", handleMinimize);
  bindWindowDragRegion(document.getElementById("setup-head"));
  bindWindowDragRegion(document.getElementById("setup-brand"));
  bindWindowDragRegion(document.getElementById("setup-dialog-drag"));

  dialogCloseBtnEl.addEventListener("click", function () { closeDialog(false); });
  dialogCancelBtnEl.addEventListener("click", function () { closeDialog(false); });
  dialogBackdropEl.addEventListener("click", function (ev) {
    if (ev.target === dialogBackdropEl) closeDialog(false);
  });
  dialogConfirmBtnEl.addEventListener("click", function () {
    if (state.dialog.busy || typeof state.dialog.onConfirm !== "function") return;
    state.dialog.onConfirm();
  });

  document.addEventListener("keydown", function (ev) {
    if (ev.key === "Escape" && state.dialog.open) {
      ev.preventDefault();
      closeDialog(false);
    }
  });

  /* ====== Boot ====== */

  window.DotBridgeData.applyInitialChrome();
  applyTheme(document.documentElement.getAttribute("data-theme") || "light");
  initMockPresetSwitcher();

  var initialStepParam = window.DotBridgeData.getQueryParam("step");
  if (initialStepParam) {
    var foundStepIdx = STEP_IDS.indexOf(initialStepParam);
    if (foundStepIdx !== -1) {
      state.stepIndex = foundStepIdx;
    } else {
      var parsedNum = parseInt(initialStepParam, 10);
      if (!isNaN(parsedNum) && parsedNum >= 1 && parsedNum <= STEP_IDS.length) {
        state.stepIndex = parsedNum - 1;
      }
    }
  } else if (!window.DotBridgeData.hasBackend()) {
    var initPreset = window.DotBridgeData.getSetupMockPreset();
    if (["downloading", "old-gh"].includes(initPreset)) state.stepIndex = 1;
    else if (initPreset === "logged-out" || ["plaintext", "offline", "missing-git"].includes(initPreset)) state.stepIndex = 2;
    else if (initPreset === "logged-in" || ["mixed", "active-api", "missing-npm"].includes(initPreset)) state.stepIndex = 3;
    else if (initPreset === "skip") state.stepIndex = 4;
  }

  // The frame in a language right away: the first check takes seconds, and an empty frame in Chinese is what
  // everybody saw meanwhile. The handshake corrects the guess.
  state.lang = window.DotBridgeData.startLanguage();
  renderAll();
  window.DotBridgeData.onConnectFailed(function () {
    state.notConnected = true;
    recheckBtnEl.disabled = true;  // nothing to ask yet; loadAllData enables it again
    renderAll();
  });

  /* The window was closed: an open confirmation is a no. What has been confirmed goes on. */
  window.DotBridgeV2 = { dismiss: function () { closeDialog(false); } };

  window.DotBridgeData.onReady(function () {
    state.notConnected = false;
    loadAllData({ resetDrafts: true }).then(function () {
      if (!window.DotBridgeData.hasBackend() && window.DotBridgeData.getSetupMockPreset() === "downloading") {
        startToolInstall("git");
      }
    });
  });
})();
