(function () {
  "use strict";

  var API_FORMATS = {
    openai: { name: "OpenAI Chat Completions", path: "/chat/completions" },
    anthropic: { name: "Anthropic Messages", path: "/messages" },
    gemini: { name: "Gemini generateContent", path: "/models/{model}:generateContent" }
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
      opt_badge: "可选",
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
        "设置界面语言、转交去处、工作文件夹与 AI 说明，随时可以修改。",
        "Dot Bridge 使用独立的私有 Git 与 GitHub CLI，不修改全局 Git 配置。",
        "登录 GitHub 账号以便收发群聊信件，并确认用于提交的署名信息。",
        "选择本机已有的 AI 命令行工具，或模型 API。",
        "核对全部必需项，然后完成。"
      ],
      step_meta_done: "已完成",
      step_meta_pending: "待配置",
      step_meta_ready: "已就绪",
      step_meta_needed: "需要处理",
      step_meta_skipped: "已跳过",
      /* Step 1 */
      pref_lang_label: "界面语言",
      pref_lang_hint: "Dot Bridge 主界面也会一起切换。",
      pref_handoff_hint: "选好一个，转交就直接转到那里；选“{ask}”则每次弹出来选。以后在侧边栏和聊天窗口里也能改。",
      pref_workdir_label: "默认工作文件夹（可选）",
      pref_workdir_placeholder: "留空，或填绝对路径",
      pref_workdir_choose: "选择文件夹…",
      pref_workdir_picker_unavailable: "当前环境暂不支持选择文件夹对话框，请直接在上方输入框手动输入路径。",
      pref_workdir_picker_failed: "无法打开文件夹选择窗口，请直接在上方输入框手动输入路径。",
      pref_workdir_clear: "清空",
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
      tool_install_fail: "安装失败",
      tool_failed_away: "{tool} 安装失败，原因写在第 2 步。",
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
      gh_auth_desc_in: "添加群组时默认使用这个账号。",
      gh_auth_desc_out: "点击下方按钮启动 GitHub 浏览器设备授权；完成后将自动重新检测账号。",
      gh_account_label: "用户名",
      gh_login_btn: "登录 GitHub",
      gh_retry_btn: "重新登录 GitHub",
      gh_cancel_btn: "取消登录",
      gh_cancelling: "正在取消…",
      gh_local_note: "每个安装单独登录。GitHub 令牌由 Windows 为当前用户加密，保存在 data 中。",
      gh_local_points: ["仅授权本安装，不影响系统 gh。", "登录时 gh 临时写入令牌，完成后加密保存。卸载会删除本地登录。"],
      tools_local: "Git 和 GitHub CLI 随安装包提供，不修改系统 PATH。",
      ai_local: "密钥加密保存在 data 目录中，更换地址后请重新输入。",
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
      gh_login_fail: "GitHub 登录失败",
      gh_failed_away: "GitHub 登录失败，原因写在第 3 步。",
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
      ai_choice_cli_desc: "用你的订阅登录，不需要 API 密钥。",
      ai_choice_api_title: "模型 API",
      ai_choice_api_desc: "填写接口地址、模型名和密钥。",
      ai_mode_ready_count: " 个可用",
      ai_mode_none_ready: "暂未就绪",
      ai_mode_configured_count: " 个已配置",
      ai_mode_none_configured: "暂未配置",
      ai_api_add: "添加 · ",
      ai_cli_heading: "命令行 AI 工具",
      ai_cli_recheck_hint: "已在终端登录？请点击右上角“重新检测”。",
      ai_cli_none_found: "本机没有检测到可用的 AI 命令行工具。",
      /* {names}: the supported AIs, from the backend; the last two are joined with ai_names_pair or, in a longer
         list, ai_names_last */
      ai_none_note: "这台电脑上还没有检测到 AI 工具。Dot Bridge 是配合 AI 订阅使用的辅助工具，目前支持 {names}。装好其中一个后，点右上角“重新检测”。",
      ai_none_short: "还没有检测到 AI 工具，目前支持 {names}。装好其中一个后，点右上角“重新检测”。",
      ai_names_pair: " 和 ",
      ai_names_last: " 和 ",
      ai_cli_logged_in: "已登录",
      ai_cli_not_logged_in: "未登录",
      ai_cli_login_unknown: "登录状态需确认",
      ai_cli_login_btn: "在终端中登录",
      ai_cli_confirm_login_title: "确认在终端中登录 ",
      ai_cli_confirm_intro: "Dot Bridge 不会在后台静默运行命令。确认后将打开一个新的终端窗口并执行以下命令：",
      ai_cli_confirm_btn: "打开终端运行",
      ai_cli_opened_toast: "已请求打开终端，完成后请点击“重新检测”",
      ai_api_billing_note: "请使用可信的接口。服务商会收到待分析的信件、上下文和改动，可能按用量收费。",
      ai_api_saved_tag: "已保存",
      ai_api_unsaved_tag: "未配置",
      ai_api_delete_btn: "删除 API",
      ai_api_key_label: "API 密钥",
      ai_api_key_placeholder: "输入 API 密钥",
      ai_api_key_hint: "密钥仅保存在系统凭据库。更换地址或接口格式后，请重新输入密钥。",
      ai_api_model_label: "模型名称",
      ai_api_url_label: "接口地址（Base URL）",
      ai_api_protocol: "已有 API 或添加提供商",
      ai_api_url_hint: "HTTPS 地址填到版本号即可。程序会自动追加 {path}。",
      ai_api_model_required: "请填写服务商提供的模型名。",
      ai_api_no_secret: "请勿在地址或模型名中填写密钥。",
      ai_api_stored_key: "留空则使用已保存的密钥",
      ai_api_replace: "仅更新此 API，密钥留空时保留原密钥。",
      ai_api_test_btn: "测试连接",
      ai_api_testing: "测试中…",
      ai_api_save_btn: "保存配置",
      ai_api_saving: "保存中…",
      ai_api_test_ok: "连接测试成功",
      api_reset: "恢复官方地址",
      api_destination: "请确认密钥的目标主机",
      ai_api_err_need_key: "请先输入 API 密钥。",
      ai_api_err_https: "请填写 HTTPS 基础地址，不含账号、查询参数、片段或末尾的接口路径。",
      ai_api_delete_body: "删除此 API 及其密钥？若正在使用，分析将暂停。",
      ai_api_delete_confirm: "确认删除",
      ai_default_title: "默认 AI 分析后端",
      ai_skip_desc: "也可以先不用 AI 分析，之后随时在设置中开启。",
      ai_skip_btn: "暂时跳过",
      ai_skip_active_title: "当前已选择：不使用 AI 分析",
      ai_skip_active_body: "本地安全检查仍会照常执行并拦截，转交信件将标注“未经 AI 分析”。",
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
      finish_age_title: "建议更新 Dot Bridge",
      finish_age_body: "检测到部分内置运行时的上游发布日期已满 90 天，建议尽快更新 Dot Bridge 以获取最新安全修复。",
      sum_released: "{date} 发布",
      sum_released_aged: "{date} 发布，已 {n} 天",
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
      later_unsaved_hint: "点“稍后再说”或右上角的关闭键将不保存这些更改，直接关闭引导。",
      window_minimize: "最小化安装引导",
      window_close: "关闭安装引导，稍后再继续",
      window_minimize_failed: "无法最小化安装引导",
      dev_title: "远程会话",
      dev_repo_label: "设备仓库",
      dev_name_label: "这台电脑的名称",
      dev_name_hint: "1 至 40 个可显示字符，用于区分不同电脑。",
      dev_name_invalid: "请填写 1 至 40 个可显示字符。",
      dev_join_btn: "连接这台电脑",
      dev_skip_btn: "跳过",
      dev_reset_link: "旧设备都不在身边？重置设备名单",
      dev_join_confirm_title: "连接这台电脑",
      dev_join_confirm_intro: "发送连接请求后，这台电脑会显示一个 8 位配对码，请到已连好的电脑上输入。",
      dev_join_confirm_btn: "发送连接请求",
      dev_existing_label: "已有设备",
      dev_code_heading: "连接请求已发送",
      dev_code_hint: "请到已连好的电脑上，在「远程会话」里输入这个配对码，再点「允许」。那边没出现请求的话，先把那台的 Dot Bridge 更新到最新版。你可以继续完成安装。",
      dev_join_sending: "正在发送连接请求…",
      dev_connected: "已连接，可以互发消息了",
      dev_pill_disconnected: "已断开",
      dev_pill_not_connected: "未连接",
      dev_reconnect: "重新连接",
      dev_reset_confirm_title: "确认重置设备名单",
      dev_reset_old_heading: "以下旧设备将全部失效：",
      dev_reset_confirm_btn: "确认重置设备名单",
      dev_reset_done: "已重置设备名单，本机已启用「远程会话」。",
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
      opt_badge: "Optional",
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
        "Choose your interface language, default handoff target, default working folder and AI instructions. You can change them anytime later.",
        "Dot Bridge uses isolated private copies of Git and GitHub CLI without modifying your global Git config.",
        "Sign in to GitHub to send and receive group letters, and verify your Git commit identity.",
        "Choose an AI command-line tool on this device, or a model API.",
        "Check that everything required is ready, then finish."
      ],
      step_meta_done: "Done",
      step_meta_pending: "Pending",
      step_meta_ready: "Ready",
      step_meta_needed: "Action needed",
      step_meta_skipped: "Skipped",
      /* Step 1 */
      pref_lang_label: "Interface language",
      pref_lang_hint: "Dot Bridge itself switches too.",
      pref_handoff_hint: "Pick one and handoffs go straight there. With “{ask}”, a dialog lets you choose every time. You can change this later in the sidebar and the chat window.",
      pref_workdir_label: "Default working folder (optional)",
      pref_workdir_placeholder: "Leave empty, or a full path",
      pref_workdir_choose: "Choose folder…",
      pref_workdir_picker_unavailable: "Folder picker is unavailable here. Enter the folder path manually above.",
      pref_workdir_picker_failed: "Could not open the folder picker. Enter the folder path manually above.",
      pref_workdir_clear: "Clear",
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
      tool_install_fail: "Installation failed",
      tool_failed_away: "{tool} could not be installed. Step 2 says why.",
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
      gh_auth_desc_in: "Used by default when you add a group.",
      gh_auth_desc_out: "Click below to sign in via GitHub browser device authentication. Status refreshes automatically once complete.",
      gh_account_label: "Username",
      gh_login_btn: "Sign in to GitHub",
      gh_retry_btn: "Sign in to GitHub again",
      gh_cancel_btn: "Cancel sign-in",
      gh_cancelling: "Cancelling…",
      gh_local_note: "Each installation signs in separately. Windows encrypts the GitHub token for this user in data.",
      gh_local_points: ["Only this installation signs in. System gh is unaffected.", "gh briefly writes the token during sign-in. It is then encrypted and removed on uninstall."],
      tools_local: "Git and GitHub CLI are included. System PATH stays unchanged.",
      ai_local: "Keys are encrypted in the data folder. Re-enter after changing the URL.",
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
      gh_login_fail: "GitHub sign-in failed",
      gh_failed_away: "GitHub sign-in failed. Step 3 says why.",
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
      ai_choice_cli_desc: "Uses your subscription. No API key.",
      ai_choice_api_title: "Model API",
      ai_choice_api_desc: "Uses a provider’s URL, model and key.",
      ai_mode_ready_count: " ready",
      ai_mode_none_ready: "None ready",
      ai_mode_configured_count: " configured",
      ai_mode_none_configured: "Not configured",
      ai_api_add: "Add · ",
      ai_cli_heading: "AI command-line tools",
      ai_cli_recheck_hint: "Signed in via terminal? Click Re-check.",
      ai_cli_none_found: "No AI command-line tool was found on this device.",
      ai_none_note: "No AI tool was found on this computer yet. Dot Bridge is a companion to your AI subscription and currently supports {names}. Once you have set one up, click Re-check at the top right.",
      ai_none_short: "No AI tool was found yet. Dot Bridge currently supports {names}. Once you have set one up, click Re-check at the top right.",
      ai_names_pair: " and ",
      ai_names_last: ", and ",
      ai_cli_logged_in: "Signed in",
      ai_cli_not_logged_in: "Not signed in",
      ai_cli_login_unknown: "Sign-in status unknown",
      ai_cli_login_btn: "Sign in in terminal",
      ai_cli_confirm_login_title: "Sign in in terminal: ",
      ai_cli_confirm_intro: "Dot Bridge never runs commands silently in the background. Confirm to open a new terminal window running this exact command:",
      ai_cli_confirm_btn: "Open terminal",
      ai_cli_opened_toast: "Terminal requested. Click Re-check once finished.",
      ai_api_billing_note: "Your endpoint receives messages, context and changes for analysis. Use a trusted service. Usage charges may apply.",
      ai_api_saved_tag: "Saved",
      ai_api_unsaved_tag: "Not configured",
      ai_api_delete_btn: "Delete API",
      ai_api_key_label: "API key",
      ai_api_key_placeholder: "Enter API key",
      ai_api_key_hint: "Keys stay in the system credential store. Re-enter the key after changing the URL or the API format.",
      ai_api_model_label: "Model",
      ai_api_url_label: "Base URL",
      ai_api_protocol: "Saved API or new provider",
      ai_api_url_hint: "HTTPS URL up to the version prefix. Dot Bridge adds {path}.",
      ai_api_model_required: "Enter the model name provided by your service.",
      ai_api_no_secret: "Keep the key out of the URL and model name.",
      ai_api_stored_key: "Leave blank to use the saved key",
      ai_api_replace: "Updates only this API. Leave the key blank to keep it.",
      ai_api_test_btn: "Test connection",
      ai_api_testing: "Testing…",
      ai_api_save_btn: "Save",
      ai_api_saving: "Saving…",
      ai_api_test_ok: "Connection successful",
      api_reset: "Reset to official endpoint",
      api_destination: "Confirm destination host for this key",
      ai_api_err_need_key: "Enter an API key first.",
      ai_api_err_https: "Enter an HTTPS base URL without credentials, query, fragment or the operation path.",
      ai_api_delete_body: "Delete this API and its key? Analysis pauses if this API is selected.",
      ai_api_delete_confirm: "Delete",
      ai_default_title: "Default AI backend",
      ai_skip_desc: "You can also skip AI analysis for now and turn it on anytime in Settings.",
      ai_skip_btn: "Skip for now",
      ai_skip_active_title: "Currently selected: No AI analysis",
      ai_skip_active_body: "Local checks still run and can block letters. Handed-off letters are marked as not analyzed by AI.",
      ai_skip_dialog_title: "Skip AI analysis for now?",
      ai_skip_dialog_points: [
        "No AI analysis will run and no AI analysis cards will be shown.",
        "Local checks (member list, change scope, repository warnings, protocol version, receipt restore) still run and can block letters.",
        "Letters and handoff files will be clearly marked: Not analyzed by AI, please verify content yourself.",
        "You can switch to a CLI or API backend anytime later in Settings."
      ],
      ai_skip_dialog_confirm: "Confirm skip (no AI analysis)",
      /* Step 5 */
      finish_checklist_title: "Setup checklist",
      finish_age_title: "Updating Dot Bridge is recommended",
      finish_age_body: "One or more bundled runtimes are 90+ days past their upstream release date. Consider updating Dot Bridge for the latest fixes.",
      sum_released: "released {date}",
      sum_released_aged: "released {date}, {n} days ago",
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
      later_unsaved_hint: "Later or the close button at the top right closes Setup without saving these changes.",
      window_minimize: "Minimize Setup",
      window_close: "Close Setup and continue later",
      window_minimize_failed: "Could not minimize Setup",
      dev_title: "Remote Sessions",
      dev_repo_label: "Device repository",
      dev_name_label: "Name for this computer",
      dev_name_hint: "1 to 40 printable characters, to tell your computers apart.",
      dev_name_invalid: "Enter 1 to 40 printable characters.",
      dev_join_btn: "Connect this computer",
      dev_skip_btn: "Skip",
      dev_reset_link: "Old devices unavailable? Reset device list",
      dev_join_confirm_title: "Connect this computer",
      dev_join_confirm_intro: "After you send the request, this computer shows an 8-character pairing code. Enter it on a computer that is already connected.",
      dev_join_confirm_btn: "Send connection request",
      dev_existing_label: "Existing devices",
      dev_code_heading: "Connection request sent",
      dev_code_hint: "On a computer that is already connected, open Remote Sessions, enter this code and click Allow. If no request appears there, update Dot Bridge on that computer first. You can continue setup.",
      dev_join_sending: "Sending connection request…",
      dev_connected: "Connected. You can send messages now.",
      dev_pill_disconnected: "Disconnected",
      dev_pill_not_connected: "Not connected",
      dev_reconnect: "Reconnect",
      dev_reset_confirm_title: "Reset the device list?",
      dev_reset_old_heading: "All old devices below will stop working:",
      dev_reset_confirm_btn: "Reset list",
      dev_reset_done: "Device list reset. This device is now active in Remote Sessions.",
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
      opt_badge: "任意",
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
        "表示言語、既定の引き継ぎ先、デフォルト作業フォルダー、AI 説明を設定します。後からいつでも変更できます。",
        "Dot Bridge 専用の Git と GitHub CLI を利用します。グローバル Git 設定は変更しません。",
        "グループの手紙の送受信に必要な GitHub ログインとコミット作成者情報を確認します。",
        "この端末にある AI のコマンドラインツールか、モデル API を選びます。",
        "必須項目がそろっていることを確認して完了します。"
      ],
      step_meta_done: "完了",
      step_meta_pending: "未設定",
      step_meta_ready: "準備完了",
      step_meta_needed: "要対応",
      step_meta_skipped: "スキップ",
      /* Step 1 */
      pref_lang_label: "表示言語",
      pref_lang_hint: "Dot Bridge 本体の表示も切り替わります。",
      pref_handoff_hint: "選んでおくと、そのままそこに引き継ぎます。「{ask}」を選ぶと、引き継ぐたびに選択画面が開きます。あとからサイドバーとチャットウィンドウで変更できます。",
      pref_workdir_label: "デフォルト作業フォルダー（任意）",
      pref_workdir_placeholder: "空欄、または絶対パス",
      pref_workdir_choose: "フォルダーを選択…",
      pref_workdir_picker_unavailable: "この環境ではフォルダー選択ダイアログを利用できません。上の入力欄にパスを直接入力してください。",
      pref_workdir_picker_failed: "フォルダー選択ダイアログを開けませんでした。上の入力欄にパスを直接入力してください。",
      pref_workdir_clear: "クリア",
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
      tool_install_fail: "インストールに失敗しました",
      tool_failed_away: "{tool} をインストールできませんでした。理由はステップ 2 に表示しています。",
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
      gh_auth_desc_in: "グループを追加するとき、既定でこのアカウントを使います。",
      gh_auth_desc_out: "下のボタンからブラウザのデバイス認証を開始します。認証完了後に自動で再検出します。",
      gh_account_label: "ユーザー名",
      gh_login_btn: "GitHub にログイン",
      gh_retry_btn: "GitHub に再ログイン",
      gh_cancel_btn: "ログインをキャンセル",
      gh_cancelling: "キャンセル中…",
      gh_local_note: "インストールごとにログインします。GitHub トークンは Windows がこのユーザー用に暗号化し data に保存します。",
      gh_local_points: ["このインストール先のみでログインします。システムの gh には影響しません。", "gh が一時保存したトークンは暗号化され、アンインストール時に削除されます。"],
      tools_local: "Git と GitHub CLI は同梱されます。システムの PATH は変更しません。",
      ai_local: "キーは data 内で暗号化されます。URL 変更後は再入力してください。",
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
      gh_login_fail: "GitHub ログインに失敗しました",
      gh_failed_away: "GitHub ログインに失敗しました。理由はステップ 3 に表示しています。",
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
      ai_choice_cli_desc: "サブスクリプションで利用。キーは不要です。",
      ai_choice_api_title: "モデル API",
      ai_choice_api_desc: "接続先、モデル名、キーを入力します。",
      ai_mode_ready_count: " 件利用可",
      ai_mode_none_ready: "未準備",
      ai_mode_configured_count: " 件設定済み",
      ai_mode_none_configured: "未設定",
      ai_api_add: "追加 · ",
      ai_cli_heading: "CLI AI ツール",
      ai_cli_recheck_hint: "ターミナルでログインしたら、右上の「再検出」を押してください。",
      ai_cli_none_found: "この端末では AI のコマンドラインツールが見つかりませんでした。",
      ai_none_note: "この PC ではまだ AI ツールが見つかっていません。Dot Bridge は AI のサブスクリプションと組み合わせて使う補助ツールで、現在 {names} に対応しています。いずれかを使えるようにしたら、右上の「再検出」を押してください。",
      ai_none_short: "AI ツールがまだ見つかっていません。現在 {names} に対応しています。いずれかを使えるようにしたら、右上の「再検出」を押してください。",
      ai_names_pair: "、",
      ai_names_last: "、",
      ai_cli_logged_in: "ログイン済み",
      ai_cli_not_logged_in: "未ログイン",
      ai_cli_login_unknown: "ログイン状態未確認",
      ai_cli_login_btn: "ターミナルでログイン",
      ai_cli_confirm_login_title: "ターミナルでログイン：",
      ai_cli_confirm_intro: "Dot Bridge はバックグラウンドでコマンドを自動実行しません。確認すると新しいターミナルで次のコマンドを実行します：",
      ai_cli_confirm_btn: "ターミナルを開く",
      ai_cli_opened_toast: "ターミナルの起動を要求しました。完了後に「再検出」を押してください。",
      ai_api_billing_note: "分析対象のメッセージ、関連情報、変更内容が送信され、従量料金が発生する場合があります。信頼できる接続先を指定してください。",
      ai_api_saved_tag: "保存済み",
      ai_api_unsaved_tag: "未設定",
      ai_api_delete_btn: "API を削除",
      ai_api_key_label: "API キー",
      ai_api_key_placeholder: "API キーを入力",
      ai_api_key_hint: "キーはシステムの認証情報ストアにのみ保存されます。接続先や形式を変更したら、キーを再入力してください。",
      ai_api_model_label: "モデル名",
      ai_api_url_label: "接続先（ベース URL）",
      ai_api_protocol: "保存済み API または新規プロバイダー",
      ai_api_url_hint: "バージョン部分までの HTTPS URL を入力します。{path} は自動で追加されます。",
      ai_api_model_required: "サービスで指定されたモデル名を入力してください。",
      ai_api_no_secret: "接続先やモデル名にキーを含めないでください。",
      ai_api_stored_key: "空欄なら保存済みのキーを使用",
      ai_api_replace: "この API だけを更新します。キーが空欄なら以前のキーを保持します。",
      ai_api_test_btn: "接続テスト",
      ai_api_testing: "テスト中…",
      ai_api_save_btn: "保存",
      ai_api_saving: "保存中…",
      ai_api_test_ok: "接続に成功しました",
      api_reset: "公式 URL に戻す",
      api_destination: "キーの送信先ホストを確認",
      ai_api_err_need_key: "先に API キーを入力してください。",
      ai_api_err_https: "認証情報、クエリ、フラグメント、末尾の操作パスを除いた HTTPS ベース URL を入力してください。",
      ai_api_delete_body: "この API とキーを削除しますか？使用中の場合は分析が一時停止します。",
      ai_api_delete_confirm: "削除する",
      ai_default_title: "既定の AI 分析バックエンド",
      ai_skip_desc: "AI 分析を今はスキップして、後で設定からいつでも有効にすることもできます。",
      ai_skip_btn: "今はスキップ",
      ai_skip_active_title: "現在の選択：AI 分析なし",
      ai_skip_active_body: "ローカル検査は通常どおり動作し、手紙をブロックできます。引き継ぐ手紙には「AI 分析なし」と明記されます。",
      ai_skip_dialog_title: "AI 分析をスキップしますか？",
      ai_skip_dialog_points: [
        "AI 分析は実行されず、分析結果カードも表示されません。",
        "AI を使わないローカル検査（メンバーリスト・変更範囲・リポジトリ警告・プロトコル版・既読復元）は通常どおり動作し、必要に応じて手紙をブロックします。",
        "引き継ぐ手紙と引き継ぎファイルの冒頭に「AI 分析なし・内容はご自身で確認してください」と明記されます。",
        "後からいつでも Dot Bridge の設定で CLI または API に切り替えられます。"
      ],
      ai_skip_dialog_confirm: "スキップを確定（AI 分析なし）",
      /* Step 5 */
      finish_checklist_title: "セットアップ確認一覧",
      finish_age_title: "Dot Bridge の更新をおすすめします",
      finish_age_body: "一部の内蔵ランタイムが公式リリース日から 90 日以上経過しています。最新の修正のため Dot Bridge の更新をご検討ください。",
      sum_released: "{date} リリース",
      sum_released_aged: "{date} リリース（{n} 日前）",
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
      later_unsaved_hint: "「後で行う」か右上の閉じるボタンを押すと、この変更を保存せずにセットアップを閉じます。",
      window_minimize: "セットアップを最小化",
      window_close: "セットアップを閉じて後で続ける",
      window_minimize_failed: "セットアップを最小化できませんでした",
      dev_title: "リモートセッション",
      dev_repo_label: "端末リポジトリ",
      dev_name_label: "この PC の名前",
      dev_name_hint: "端末を見分けるための名前（表示できる文字で 1～40 文字）",
      dev_name_invalid: "1 から 40 文字の表示可能な文字を入力してください。",
      dev_join_btn: "この PC を接続",
      dev_skip_btn: "スキップ",
      dev_reset_link: "古い端末が手元にありませんか？端末リストをリセット",
      dev_join_confirm_title: "この PC を接続",
      dev_join_confirm_intro: "リクエストを送信すると、この PC に 8 文字のペアリングコードが表示されます。接続済みの PC で入力してください。",
      dev_join_confirm_btn: "接続リクエストを送信",
      dev_existing_label: "既存の端末",
      dev_code_heading: "接続リクエストを送信しました",
      dev_code_hint: "接続済みの PC の「リモートセッション」でこのコードを入力し、「許可」を押してください。リクエストが表示されない場合は、その PC の Dot Bridge を最新版に更新してください。このままセットアップを続けられます。",
      dev_join_sending: "接続リクエストを送信中…",
      dev_connected: "接続しました。メッセージを送信できます。",
      dev_pill_disconnected: "接続解除",
      dev_pill_not_connected: "未接続",
      dev_reconnect: "再接続",
      dev_reset_confirm_title: "端末リストのリセット確認",
      dev_reset_old_heading: "以下の古い端末はすべて無効になります：",
      dev_reset_confirm_btn: "リセットする",
      dev_reset_done: "端末リストをリセットし、この端末を有効にしました。",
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
  var setupBodyEl = document.getElementById("setup-body");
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
  var prefHandoffListEl = document.getElementById("pref-handoff-list");
  var prefHandoffHintEl = document.getElementById("pref-handoff-hint");
  var prefHandoffNoneNoteEl = document.getElementById("pref-handoff-none-note");
  var prefWorkdirLabelEl = document.getElementById("pref-workdir-label");
  var prefWorkdirInputEl = document.getElementById("pref-workdir-input");
  var prefWorkdirChooseBtnEl = document.getElementById("pref-workdir-choose-btn");
  var prefWorkdirChooseLabelEl = document.getElementById("pref-workdir-choose-label");
  var prefWorkdirClearBtnEl = document.getElementById("pref-workdir-clear-btn");
  var prefWorkdirHintEl = document.getElementById("pref-workdir-hint");
  var prefWorkdirPickerNoteEl = document.getElementById("pref-workdir-picker-note");
  var prefRulesErrorEl = document.getElementById("pref-rules-error");
  var prefRulesBtnEls = {   /* the switch of each of the two settings, and the words for it (i18n/rules.js) */
    project_instructions: { btn: document.getElementById("pref-proj-rules-btn"),
      label: document.getElementById("pref-proj-rules-label"), labelKey: "rules.label",
      desc: document.getElementById("pref-proj-rules-desc"), descKey: "rules.desc" },
    global_instructions: { btn: document.getElementById("pref-global-rules-btn"),
      label: document.getElementById("pref-global-rules-label"), labelKey: "rules.global_label",
      desc: document.getElementById("pref-global-rules-desc"), descKey: "rules.desc_global" }
  };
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
  var ghLoginActionsEl = document.getElementById("gh-login-actions");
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
  var aiApiDeleteRowEl = document.getElementById("ai-api-delete-row");
  var aiApiDeleteNoteEl = document.getElementById("ai-api-delete-note");
  var aiApiDeleteCancelEl = document.getElementById("ai-api-delete-cancel");
  var aiApiDeleteConfirmEl = document.getElementById("ai-api-delete-confirm");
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
  var aiDefaultOptionsEl = document.getElementById("ai-default-options");
  var aiSkipRowEl = document.getElementById("ai-skip-row");
  var aiSkipDescEl = document.getElementById("ai-skip-desc");
  var aiSkipBtnEl = document.getElementById("ai-skip-btn");

  /* Step 5 */
  var finishAgeBannerEl = document.getElementById("finish-age-banner");
  var finishChecklistTitleEl = document.getElementById("finish-checklist-title");
  var finishSummaryListEl = document.getElementById("finish-summary-list");
  var finishFoldersCardEl = document.getElementById("finish-folders-card");
  var finishFoldersTitleEl = document.getElementById("finish-folders-title");
  var finishFoldersListEl = document.getElementById("finish-folders-list");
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
      /* per item: not saved yet; why it could not be saved (a text or a key) */
      dirty: { handoff: false, workdir: false },
      errors: { handoff: "", workdir: "" },
      round: 0,   /* a folder picker opened before a preset of the preview was chosen has no part in what is shown now */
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
      errorByTool: {}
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
    backendChoice: null, /* the default AI backend just chosen, until its answer is back */
    aiTab: null, /* "cli" | "api" | null */
    selectedProviderId: null,
    deletingApi: null,
    apiFormDrafts: {}, /* providerId -> { model, base_url } (NEVER stores API key!) */
    apiBusy: false,  /* "test" or "save" while that request is out */
    apiFeedback: { kind: "", text: "" },
    defaultOffered: null, /* whether the AI step had a backend to choose when it was last drawn */
    finishing: false,     /* from Finish until the final check refuses; when it accepts, the window goes */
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
      justConnected: false,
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
    if (key.startsWith("pf_")) return DotBridgeI18n.message("wizard", key, null, state.lang);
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

  /* A redraw leaves alone what has not changed: what is drawn anew loses the keyboard focus, the pointer and a
     running transition, and a screen reader reads it again. */
  function setText(el, text) {
    if (el.textContent !== text) el.textContent = text;
  }

  /* Draws what is in an element again only when `data`, everything it shows, is different from the last time. */
  var drawn = new Map();
  function redraw(el, data, draw) {
    var now = JSON.stringify(data);
    if (drawn.get(el) === now) return;
    drawn.set(el, now);
    clearChildren(el);
    draw();
  }

  /* A button that says what it is doing: `other` is its other label, for the width it keeps (setup.css). It can be
     several, one to a line. */
  function setLabel(el, text, other) {
    setText(el, text);
    el.setAttribute("data-room", other);
  }

  /* A button that is off while it works has lost the keyboard focus. It gets it back, if it went nowhere else. */
  var heldFocus = null;
  function setDisabled(el, off) {
    if (off && !el.disabled && document.activeElement === el) heldFocus = el;
    el.disabled = off;
    if (!off && heldFocus === el) returnFocus(el);
  }

  function returnFocus(el) {
    heldFocus = null;
    if (!document.activeElement || document.activeElement === document.body) el.focus();
  }

  /* `to` has come in the place of `from`, and gets the keyboard focus that went away with it. */
  function passFocus(from, to) {
    if (document.activeElement === from) to.focus();
    else if (heldFocus === from) returnFocus(to);
  }

  /* One of several. The buttons stay; choosing only moves the mark. options: [{ id, label, detail }]. The detail, a
     version or a model, goes to the next line as a whole: such names have hyphens, where a line would break. */
  function renderChoices(listEl, options, chosen, pick) {
    redraw(listEl, options, function () {
      options.forEach(function (opt) {
        var btn = document.createElement("button");
        btn.type = "button";
        btn.className = "setup-option-chip";
        btn.setAttribute("role", "radio");

        var textEl = document.createElement("span");
        textEl.className = "setup-option-text";
        textEl.textContent = opt.label + (opt.detail ? " " : "");
        if (opt.detail) {
          var detailEl = document.createElement("span");
          detailEl.className = "setup-option-detail";
          detailEl.textContent = "(" + opt.detail + ")";
          textEl.appendChild(detailEl);
        }
        var dotEl = document.createElement("span");
        dotEl.className = "setup-option-dot";

        btn.appendChild(textEl);
        btn.appendChild(dotEl);
        btn.disabled = Boolean(opt.disabled);
        btn.addEventListener("click", function () { if (!opt.disabled) pick(opt.id); });
        listEl.appendChild(btn);
      });
    });
    markChosen(listEl, options, chosen);
  }

  // Nothing saved: every handoff asks where it goes (as the sidebar and the chat window say).
  function handoffAskLabel() {
    return DotBridgeI18n.T("shell.handoff_ask");
  }

  // Where a handoff can go (the backend's TargetView): the AI tools of this device, then the fixed ones.
  function handoffOptions() {
    var view = (state.prefs && state.prefs.handoff_targets) || {};
    return Array.isArray(view.options) ? view.options : [];
  }

  /* This computer has none of the AI tools, neither an app nor a command line (the backend's none_detected). A saved
     choice brings targets newer than that check: with an AI among them there is one after all (reloadPrefs). */
  function noAiTool() {
    return Boolean(state.status && state.status.none_detected) &&
      !handoffOptions().some(function (opt) { return opt.kind === "app" || opt.kind === "cli"; });
  }

  // ai_none_note or ai_none_short, with the AIs the backend supports: "A", "A and B", "A, B, and C".
  function noAiText(key) {
    var names = (state.status && state.status.supported) || [];
    var last = names.slice(-1).join("");
    var list = names.length < 2 ? last
      : names.slice(0, -1).join(DotBridgeI18n.listSep()) + t(names.length > 2 ? "ai_names_last" : "ai_names_pair") + last;
    return t(key).replace("{names}", list);
  }

  function markChosen(listEl, options, chosen) {
    options.forEach(function (opt, idx) {
      var on = opt.id === chosen;
      listEl.children[idx].classList.toggle("is-active", on);
      listEl.children[idx].setAttribute("aria-checked", on ? "true" : "false");
    });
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

  /* What came of something is said on its own step. When that is not the one on screen, a notice says it. */
  function sayAway(stepId, text) {
    if (STEP_IDS[state.stepIndex] !== stepId) showToast(text, 3400);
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
    setLabel(dialogConfirmBtnEl, opts.confirmLabel || t("confirm"), opts.busyLabel || "");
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

  /* keepLanguage: one was chosen since the preferences were asked for, and is still on its way to the backend. */
  function syncDraftsFromLoadedData(resetWorkdirDraft, keepLanguage) {
    if (state.prefs) {
      if (!keepLanguage && ["zh", "en", "ja"].includes(state.prefs.language)) {
        state.lang = state.prefs.language;
      }
      var draft = state.prefDraft;
      if (resetWorkdirDraft) {
        draft.dirty = { handoff: false, workdir: false };
        draft.errors = { handoff: "", workdir: "" };
      }
      if (!draft.dirty.handoff) draft.handoff_target = (state.prefs.handoff_targets || {}).default || null;
      if (!draft.dirty.workdir) draft.default_workdir = state.prefs.default_workdir || "";
    }
  }

  /* The icon turns, and that says it. The words are for a screen reader. */
  function setChecking(on) {
    state.loading = on;
    setDisabled(recheckBtnEl, on);
    recheckBtnEl.classList.toggle("is-busy", on);
    recheckBtnEl.setAttribute("aria-busy", on ? "true" : "false");
    renderRecheckButton();
    renderFinishButton();
  }

  function renderRecheckButton() {
    setText(recheckBtnLabelEl, t("recheck"));
    if (state.loading) recheckBtnEl.setAttribute("aria-label", t("rechecking"));
    else recheckBtnEl.removeAttribute("aria-label");
  }

  function renderFinishButton() {
    setDisabled(finishBtnEl, !canFinish());
  }

  var checksAsked = 0;
  var checkShown = 0;
  var choicesMade = 0;  // of any preference: a check asked for before one has the older value
  var devicesDue = false;  // a check that looks at the devices again was asked for, and none has been used since
  /* quiet: the check runs without a sign of it on the page (refreshStatusAndProviders). It follows a change that no
     earlier check knows of, so the answers to those are not used any more. */
  function loadAllData(opts) {
    var options = opts || {};
    var number = checksAsked += 1;
    var choices;
    if (options.forceDevices) devicesDue = true;
    if (options.quiet) checkShown = number;
    else setChecking(true);

    return Promise.all([
      // After what is still being saved: the preferences from before it would undo the choice on screen.
      writesSettled().then(function () {
        choices = choicesMade;
        return window.DotBridgeData.preferences();
      }),
      window.DotBridgeData.setupStatus()
    ]).then(function (results) {
      if (!options.quiet) setChecking(false);
      if (number < checkShown) return;  // a later check was faster: this answer is the older one
      checkShown = number;
      state.loaded = true;

      var prefs = results[0];
      var status = results[1];
      var outdated = choices !== choicesMade && state.prefs !== null;
      if (!outdated) state.prefs = prefs && prefs.ok !== false ? prefs : null;
      state.status = status && status.ok !== false ? status : null;
      if (isStepComplete("github")) state.ghLogin.error = "";
      setGlobalError((prefs && prefs.error) || (status && status.error) || "");

      syncDraftsFromLoadedData(Boolean(options.resetDrafts), outdated);

      /* Setup opens on the kind of backend that is the default already (never preselect skip!). Only when it opens:
         choosing a default later does not unfold a form. */
      if (options.resetDrafts && state.aiTab === null && state.prefs && state.prefs.backend && state.prefs.backend !== "none") {
        if (state.prefs.backend.indexOf("api-") === 0) {
          state.aiTab = "api";
          state.selectedProviderId = state.prefs.backend;
        } else {
          state.aiTab = "cli";
        }
      }

      renderAll();
      var lookAgain = devicesDue;
      devicesDue = false;
      checkDevicesAfterGithubLogin(lookAgain);
    }).catch(function () {
      if (!options.quiet) setChecking(false);
      if (number < checkShown) return;
      checkShown = number;
      state.loaded = true;
      state.status = null;
      renderAll();
      setGlobalError(t("setup_failed"));
    });
  }

  /* A check nobody asked for, after a change that is on screen already: to have what the backend says about it. */
  function refreshStatusAndProviders() {
    return loadAllData({ quiet: true });
  }

  /* ====== Step Status Calculations ====== */

  function aiReady() {
    var id = getCurrentBackendId();
    return id === "none" || Boolean(id && state.status && state.status.options &&
      state.status.options.some(function (o) { return o.id === id && o.available === true; }));
  }

  function allReady() {
    return Boolean(state.status && state.status.ready && aiReady());
  }

  function canFinish() {
    return allReady() && !state.apiBusy && !state.loading && !state.finishing;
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
      return allReady();
    }
    return false;
  }

  function getStepMetaLabel(stepId) {
    if (stepId === "ai" && getCurrentBackendId() === "none") {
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

    redraw(setupStepListEl, STEP_IDS, function () {
      STEP_IDS.forEach(function (stepId, idx) {
        var li = document.createElement("li");
        var btn = document.createElement("button");
        btn.type = "button";

        var num = document.createElement("span");
        num.className = "setup-step-num";

        var copy = document.createElement("span");
        copy.className = "setup-step-copy";

        var nameEl = document.createElement("span");
        nameEl.className = "setup-step-name";

        var metaEl = document.createElement("span");
        metaEl.className = "setup-step-meta";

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
    });

    var names = t("step_names");
    STEP_IDS.forEach(function (stepId, idx) {
      var btn = setupStepListEl.children[idx].children[0];
      var copy = btn.children[1];
      var active = idx === state.stepIndex;
      var done = isStepComplete(stepId);
      var warn = !done && (stepId === "tools" || stepId === "github") && state.status !== null;
      var meta = state.loaded ? getStepMetaLabel(stepId) : "";
      // On a narrow window only the open step shows its name (setup.css).
      btn.title = [names[idx] || stepId, meta].filter(Boolean).join(" · ");
      btn.setAttribute("aria-label", btn.title);
      btn.className = "setup-step-btn" +
        (active ? " is-active" : "") +
        (!active && done ? " is-done" : "") +
        (!active && warn ? " is-warn" : "");
      if (active) {
        btn.setAttribute("aria-current", "step");
      } else {
        btn.removeAttribute("aria-current");
      }
      setText(btn.children[0], (!active && done) ? "✓" : String(idx + 1));
      setText(copy.children[0], names[idx] || stepId);
      setText(copy.children[1], meta);
    });
  }

  function renderHeaderAndFooter() {
    var titles = t("step_titles");
    var descs = t("step_descs");
    stepHeadingEl.textContent = titles[state.stepIndex] || "";
    stepSubheadingEl.textContent = descs[state.stepIndex] || "";
    renderRecheckButton();

    STEP_IDS.forEach(function (id, idx) {
      if (panes[id]) {
        panes[id].classList.toggle("is-hidden-el", idx !== state.stepIndex || !state.loaded);
      }
    });

    // Before the first check is back the steps are empty: one line says what is going on, and Later is the only
    // button that could do anything.
    setText(loadingNoteEl, t("detecting"));
    loadingNoteEl.classList.toggle("is-hidden-el", state.loaded || state.notConnected);

    var isFirst = state.stepIndex === 0;
    var isLast = state.stepIndex === STEP_IDS.length - 1;

    backBtnEl.textContent = t("back");
    backBtnEl.classList.toggle("is-hidden-el", isFirst || !state.loaded);

    /* Later stays on every step: the frameless wizard window has no title bar of its own. */
    renderLaterButton();

    setLabel(nextBtnEl, t("next"), t("finish"));  // as wide as Finish, which takes its place on the last step
    nextBtnEl.classList.toggle("is-hidden-el", isLast || !state.loaded);

    setLabel(finishBtnEl, t("finish"), t("next"));
    finishBtnEl.classList.toggle("is-hidden-el", !isLast || !state.loaded);

    nextBtnEl.disabled = state.stepIndex === 3 && !aiReady();
    renderFinishButton();
    // Only when something is missing. While something is checked or saved, Finish is off without a word.
    if (isLast && state.loaded && !allReady()) {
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
    prefHandoffLabelEl.textContent = DotBridgeI18n.T("shell.settings_handoff_label");
    prefWorkdirLabelEl.textContent = t("pref_workdir_label");
    prefWorkdirInputEl.placeholder = t("pref_workdir_placeholder");
    prefWorkdirHintEl.textContent = DotBridgeI18n.T("groupadmin.workspace_hint");
    if (prefWorkdirChooseLabelEl) {
      prefWorkdirChooseLabelEl.textContent = t("pref_workdir_choose");
    } else if (prefWorkdirChooseBtnEl) {
      prefWorkdirChooseBtnEl.textContent = t("pref_workdir_choose");
    }
    prefWorkdirClearBtnEl.textContent = t("pref_workdir_clear");

    /* Languages */
    var langs = (state.prefs && Array.isArray(state.prefs.languages) && state.prefs.languages.length)
      ? state.prefs.languages
      : [
          { id: "zh", label: "中文" },  // i18n: lang-name
          { id: "en", label: "English" },
          { id: "ja", label: "日本語" }  // i18n: lang-name
        ];
    redraw(prefLangGridEl, langs, function () {
      langs.forEach(function (item) {
        var btn = document.createElement("button");
        btn.type = "button";
        btn.className = "setup-lang-btn";
        btn.setAttribute("role", "radio");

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
    });
    markChosen(prefLangGridEl, langs, state.lang);

    /* Where a handoff goes without asking (the backend's TargetView, its labels and its order), in the sidebar's
       words. Nothing saved: it asks each time. A saved one this device no longer has is shown as such and cannot
       be chosen. */
    var handoffView = (state.prefs && state.prefs.handoff_targets) || {};
    prefHandoffHintEl.textContent = t("pref_handoff_hint").replace("{ask}", handoffAskLabel());
    setText(prefHandoffNoneNoteEl, noAiTool() ? noAiText("ai_none_short") : "");
    prefHandoffNoneNoteEl.classList.toggle("is-hidden-el", !noAiTool());
    var handoffChoices = handoffOptions().map(function (opt) {
      return { id: opt.id || null, label: opt.label };
    }).concat([{ id: null, label: handoffAskLabel() }]);
    var handoffChosen = state.prefDraft.handoff_target || null;
    // Once shown it stays, last and greyed, for as long as the page is open: choosing another moves nothing.
    if (handoffView.default_missing) {
      state.handoffGone = { id: handoffView.default_missing,
        label: handoffView.default_missing_label || handoffView.default_missing };
    }
    if (state.handoffGone) {
      handoffChoices.push({ id: state.handoffGone.id, disabled: true,
        label: DotBridgeI18n.T("shell.handoff_missing", { label: state.handoffGone.label }) });
      if (handoffView.default_missing && !state.prefDraft.dirty.handoff) handoffChosen = handoffView.default_missing;
    }
    renderChoices(prefHandoffListEl, handoffChoices, handoffChosen, function (id) {
      changePref("handoff", id);
      renderPrefsStep();
      savePreferences();
    });

    renderRules();
    renderPrefStatus();
  }

  /* ====== The two switches of the AI instructions ====== */

  var rulesBusy = false;
  var rulesError = "";

  function renderRules() {
    Object.keys(prefRulesBtnEls).forEach(function (key) {
      var row = prefRulesBtnEls[key];
      var on = Boolean(state.prefs && state.prefs[key] === true);
      row.label.textContent = DotBridgeI18n.T(row.labelKey);
      row.desc.textContent = DotBridgeI18n.T(row.descKey);
      row.btn.classList.toggle("is-on", on);
      row.btn.setAttribute("aria-checked", on ? "true" : "false");
      row.btn.disabled = rulesBusy || !state.prefs;
    });
    setText(prefRulesErrorEl, rulesError);
    prefRulesErrorEl.classList.toggle("is-hidden-el", !rulesError);
  }

  /* Saved on the click, like the other choices of this page. Resolves once the preferences are as the backend has them
     now, saved or refused (the switch goes back then, and why is said under it). */
  function saveRules(key, on, confirm) {
    var values = {};
    values[key] = on;
    if (confirm) values.global_confirm = confirm;
    choicesMade += 1;
    rulesBusy = true;
    rulesError = "";
    state.prefs[key] = on;
    renderRules();
    return queueWrite(function () { return window.DotBridgeData.setPreferences(values); }).then(function (res) {
      if (!res || res.ok === false) {
        choicesRefused += 1;
        rulesError = (res && res.error) || t("pref_save_fail");
        if (state.prefs) state.prefs[key] = !on;
      }
      return reloadPrefs();
    }).then(function () {
      rulesBusy = false;
      renderRules();
      if (rulesError) reveal(prefRulesErrorEl);
    });
  }

  /* The global files, turned on again: first which files get what, as they would be written now. Agreeing sends that
     preview's value (the backend refuses anything else), as the sidebar's settings do. */
  function askGlobalRules() {
    rulesBusy = true;
    rulesError = "";
    renderRules();
    reloadPrefs().then(function () {
      var shown = state.prefs && state.prefs.global_instructions_preview;
      rulesBusy = false;
      if (!window.DotBridgeRulesDialog.lines(shown)) rulesError = DotBridgeI18n.T("rules.toggle_fail");
      renderRules();
      if (rulesError) return;
      openDialog({
        title: DotBridgeI18n.T("rules.global_title"),
        confirmLabel: DotBridgeI18n.T("rules.global_confirm"),
        buildBody: function (body) { window.DotBridgeRulesDialog.fill(body, shown); },
        onConfirm: function () {
          setDialogBusy(true);
          saveRules("global_instructions", true, shown.confirm).then(function () { closeDialog(true); });
        }
      });
    });
  }

  Object.keys(prefRulesBtnEls).forEach(function (key) {
    prefRulesBtnEls[key].btn.addEventListener("click", function () {
      if (rulesBusy || !state.prefs) return;
      var on = state.prefs[key] !== true;
      if (on && key === "global_instructions") askGlobalRules();
      else saveRules(key, on);
    });
  });

  /* What could not be saved, and the folder field. Nothing is said of a choice that was saved: it is on screen.
     A save starts when the folder field is left, which is the press on the next button or chip; drawing those anew
     before the mouse button comes up would lose the click. */
  function renderPrefStatus() {
    var draft = state.prefDraft;
    ["handoff", "workdir"].forEach(function (item) {
      var box = prefErrorEls[item];
      var reason = draft.errors[item] ? t(draft.errors[item]) : "";
      /* With a failed save on screen, Later does not retry it: say so under the reason. */
      redraw(box, reason ? [reason, t("later_unsaved_hint")] : [], function () {
        box.textContent = reason;
        if (!reason) return;
        var laterHint = document.createElement("div");
        laterHint.textContent = t("later_unsaved_hint");
        box.appendChild(laterHint);
      });
      box.classList.toggle("is-hidden-el", !reason);
    });

    if (!draft.errors.workdir) prefWorkdirField.clear();
    var picking = prefWorkdirField.sync(false);
    prefWorkdirChooseBtnEl.setAttribute("aria-busy", picking ? "true" : "false");
    if (prefWorkdirPickerNoteEl) {
      setText(prefWorkdirPickerNoteEl, draft.pickerNoteKey ? t(draft.pickerNoteKey) : "");
      prefWorkdirPickerNoteEl.classList.toggle("is-hidden-el", !draft.pickerNoteKey);
    }
    if (document.activeElement !== prefWorkdirInputEl) {
      prefWorkdirInputEl.value = draft.default_workdir || "";
    }
    prefWorkdirClearBtnEl.disabled = !prefWorkdirInputEl.value.trim() || picking;
    renderLaterButton();
  }

  function changePref(item, value) {
    var draft = state.prefDraft;
    if (item === "handoff") draft.handoff_target = value; else draft.default_workdir = value;
    draft.dirty[item] = true;
    choicesMade += 1;
    draft.errors[item] = "";
    if (item === "workdir") draft.pickerNoteKey = "";
  }

  function prefsDirty() {
    return state.prefDraft.dirty.handoff || state.prefDraft.dirty.workdir;
  }

  // The default working folder's field (workdir_field.js, as the sidebar's three): "Choose folder…" opens the picker
  // where the backend says; the folder picked goes into the field and is saved, as one typed there is.
  var prefWorkdirField = window.DotBridgeWorkdirField.attach({
    input: prefWorkdirInputEl,
    choose: prefWorkdirChooseBtnEl,
    owner: function () { return state.prefDraft.round; },
    draw: renderPrefsStep,
    pick: function () {
      state.prefDraft.pickerNoteKey = "";
      return window.DotBridgeData.setupChooseFolder();
    },
    typed: function () {
      changePref("workdir", prefWorkdirInputEl.value);
      renderPrefStatus();
    },
    picked: function (path) {
      changePref("workdir", path);
      renderPrefsStep();
      savePreferences();
    },
    cancelled: savePreferences,
    failed: function (res) {
      state.prefDraft.pickerNoteKey = res && res.unavailable ? "pref_workdir_picker_unavailable" : "pref_workdir_picker_failed";
      renderPrefsStep();
      reveal(prefWorkdirPickerNoteEl);
    },
    say: function (res) { sayUnsaved("workdir", res); }
  });

  // A language set elsewhere on this page (the handshake) redraws the wizard once it has data;
  // selectLanguage below changes state.lang first, so its own call to setLang finds nothing to do here.
  // What the backend wrote (a tool's error, a legacy label) is in the language it had then,
  // so the wizard asks again, as selectLanguage does.
  DotBridgeI18n.onChange(function (next) {
    if (next === state.lang) return;
    state.lang = next;
    choicesMade += 1;
    renderAll();  // before the first answer: the frame and the line that says it is checking
    if (state.prefs || state.status) refreshStatusAndProviders();
  });

  function selectLanguage(langId) {
    if (langId !== "zh" && langId !== "en" && langId !== "ja") return;
    if (langId === state.lang) return;
    state.lang = langId;
    choicesMade += 1;
    renderAll();

    queueWrite(function () { return window.DotBridgeData.setPreferences({ language: langId }); }).then(function (res) {
      if (!res || res.ok === false) {
        choicesRefused += 1;
        showToast((res && res.error) || t("pref_save_fail"));
        return;
      }
      refreshStatusAndProviders();
    });
  }

  /* Every choice on step 1 is saved when it is made: the language and the handoff target on click, the folder
     when it was picked or cleared, when its field is left, or on Enter. The backend takes one write at a time and
     refuses a second one, so they go out one after another, and so do the default AI backend and the API keys.
     Resolves to the answer, or to null when none came. */
  var writeQueue = Promise.resolve();
  var choicesRefused = 0;   /* a language or a default AI backend that could not be saved */
  var SAVE_WAIT = 300;   /* ms closing the window waits for a save (handleLater) */
  function queueWrite(request) {
    writeQueue = writeQueue.then(request).catch(function () { return null; });
    return writeQueue;
  }

  /* Resolves when nothing is on its way any more, what was chosen in the meantime included. */
  function writesSettled() {
    var last = writeQueue;
    return last.then(function () { return last === writeQueue ? null : writesSettled(); });
  }

  /* Saves what is not saved yet; resolves to whether all of it is. What was refused and has not changed since
     is not sent again (Next clears the refusal first, to try once more). */
  function savePreferences() {
    var saveHandoff = queueWrite(function () { return savePref("handoff"); });
    return queueWrite(function () { return savePref("workdir"); }).then(function (workdirSaved) {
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
    return Promise.resolve(item === "handoff" ? window.DotBridgeData.setHandoffDefault(value)
      : window.DotBridgeData.setPreferences({ default_workdir: value })).catch(function () { return null; }).then(function (res) {
      var done = Boolean(res && res.ok !== false);
      // Changed again while this was on its way: the newer choice saves itself, and this answer is not about it.
      if (current() !== value) return done;
      if (!done) {
        if (item === "workdir") prefWorkdirField.fail(res);
        else sayUnsaved(item, res);
        return false;
      }
      draft.dirty[item] = false;
      if (state.prefs && item === "handoff") state.prefs.handoff_targets = res.targets || state.prefs.handoff_targets;
      else if (state.prefs) state.prefs.default_workdir = value;
      return reloadPrefs();
    });
  }

  function sayUnsaved(item, res) {
    state.prefDraft.errors[item] = (res && res.error) || "pref_save_fail";
    renderPrefStatus();
    reveal(prefErrorEls[item]);
  }

  /* The saved values as the backend has them now. Only the preferences: a whole check takes seconds, and drawing
     the page anew here could lose a click (renderPrefStatus). */
  function reloadPrefs() {
    return Promise.resolve(window.DotBridgeData.preferences()).then(function (prefs) {
      if (prefs && prefs.ok !== false) {
        state.prefs = prefs;
        syncDraftsFromLoadedData(false, true);
        // An AI tool set up since the last check is among the targets: step 4 has to have it as well.
        if (state.status && state.status.none_detected && !noAiTool()) refreshStatusAndProviders();
      }
      renderPrefStatus();
      return true;
    }, function () { return true; });
  }

  function reveal(el, gently) {
    if (!el || typeof el.scrollIntoView !== "function") return;
    var smooth = gently && !(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
    el.scrollIntoView(smooth ? { block: "nearest", behavior: "smooth" } : { block: "nearest" });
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

    /* While the tool installs, the progress stands over the line about its package, and Cancel where Install was:
       the card keeps its height, and the one below its place (setup.css). */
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

    progressBox.appendChild(progressTop);
    progressBox.appendChild(progressBar);

    var btnRow = document.createElement("div");
    btnRow.className = "setup-btn-row";
    var installBtn = document.createElement("button");
    installBtn.type = "button";
    installBtn.className = "setup-btn setup-btn--primary";
    installBtn.addEventListener("click", function () {
      promptToolInstall(toolId);
    });
    var cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.className = "setup-btn setup-btn--soft";
    cancelBtn.addEventListener("click", function () {
      cancelToolInstall();
    });
    btnRow.appendChild(installBtn);
    btnRow.appendChild(cancelBtn);

    card.appendChild(head);
    card.appendChild(metaGrid);
    card.appendChild(ageBanner);
    card.appendChild(progressBox);
    card.appendChild(errorBanner);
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
      progressBox: progressBox,
      phaseSpan: phaseSpan,
      bytesSpan: bytesSpan,
      progressBar: progressBar,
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

  /* cells: the arguments of addMetaCell after the grid */
  function renderMeta(grid, cells) {
    redraw(grid, cells, function () {
      cells.forEach(function (cell) {
        addMetaCell(grid, cell[0], cell[1], cell[2]);
      });
    });
    grid.classList.toggle("is-hidden-el", !cells.length);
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

    var cells = [];
    if (avail) {
      cells.push([t("tool_version"), info.version || t("none_val"), { mono: true }],
        [t("tool_release_date"), info.release_date || t("none_val"), { mono: true }]);
      if (typeof info.age_days === "number") cells.push([t("tool_age"), String(info.age_days) + t("days_unit")]);
    } else if (dl) {
      /* One line, so that both tools and their buttons fit on the page. The file name and the address are in
         the dialog that asks before downloading. */
      cells.push([t("tool_dl_source"), toolSource(dl, toolId)],
        [t("tool_dl_version"), dl.version || t("none_val"), { mono: true }],
        [t("tool_dl_size"), typeof dl.size_mb === "number" ? ("~" + dl.size_mb + " MB") : t("none_val")]);
    }
    renderMeta(refs.metaGrid, cells);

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
    } else {
      refs.progressBox.classList.add("is-hidden-el");
    }

    var errText = "";
    if (isThisInstalling || !info) {
      errText = "";  // being put right, or not known: the check's own failure is at the top of the page
    } else if (state.installJob.errorByTool[toolId]) {
      errText = state.installJob.errorByTool[toolId];
    } else if (!avail && (!dl || (info.found && info.error))) {
      errText = info.error || t("tool_dl_unsupported");
    }
    refs.errorBanner.textContent = errText;
    refs.errorBanner.classList.toggle("is-hidden-el", !errText);

    /* Label and state are set on every render so the buttons are never a blank block. One stands where the other
       was, so both are as wide as the widest of the three labels. */
    var offerInstall = Boolean(!avail && dl && !isThisInstalling);
    var ending = isThisInstalling && state.installJob.cancelling;
    var labels = [t("tool_install_btn"), t("tool_cancel_btn"), t("tool_cancelling")].join("\n");
    setLabel(refs.installBtn, t("tool_install_btn"), labels);
    setLabel(refs.cancelBtn, t(ending ? "tool_cancelling" : "tool_cancel_btn"), labels);
    refs.installBtn.disabled = !offerInstall || anyJobBusy;
    setDisabled(refs.cancelBtn, !isThisInstalling || ending || !state.installJob.job || state.installJob.phase === "publish");
    refs.card.classList.toggle("has-install", offerInstall || isThisInstalling);
    refs.card.classList.toggle("is-installing", isThisInstalling);
    refs.btnRow.classList.toggle("is-hidden-el", !offerInstall && !isThisInstalling);
    refs.installBtn.classList.toggle("is-hidden-el", !offerInstall);
    refs.cancelBtn.classList.toggle("is-hidden-el", !isThisInstalling);
    if (offerInstall && !anyJobBusy) passFocus(refs.cancelBtn, refs.installBtn);
  }

  function renderToolsStep() {
    toolsIsolationNoteEl.textContent = t(state.status && state.status.portable ? "tools_local" : "tools_isolation_note");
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
    state.installJob.errorByTool[toolId] = "";
    return window.DotBridgeData.setupInstall(toolId, true).then(function (res) {
      if (!res || res.ok === false || !res.job) {
        state.installJob.errorByTool[toolId] = (res && res.error) || t("tool_install_fail");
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
      // The dialog gives the focus back to the button that opened it: Cancel stands there now.
      if (state.dialog.opener === toolCardRefs[toolId].installBtn) state.dialog.opener = toolCardRefs[toolId].cancelBtn;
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
        finishInstallJob(toolId, t("tool_install_fail"));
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
          finishInstallJob(toolId, "", true);
        } else {
          finishInstallJob(toolId, res.phase === "cancelled" ? "" : (res.error || t("tool_install_fail")));
        }
        return;
      }

      if (res.ok === false && res.error) {
        finishInstallJob(toolId, res.error);
        return;
      }

      renderToolsStep();
      scheduleInstallPoll(false);
    }).catch(function () {
      finishInstallJob(toolId, t("tool_install_fail"));
    });
  }

  function cancelToolInstall() {
    if (!state.installJob.job || state.installJob.cancelling) return;
    state.installJob.cancelling = true;
    stopInstallPoll();
    renderToolsStep();
    pollToolInstall(true);
  }

  /* error: why it failed. After a cancel the card is as it was before, and that says it. An installed tool keeps
     the progress on its card until the check is back; then the card turns into the installed tool, once. */
  function finishInstallJob(toolId, error, installed) {
    stopInstallPoll();
    state.installJob.job = null;
    state.installJob.cancelling = false;
    state.installJob.errorByTool[toolId] = error;
    function end() {
      state.installJob.active = false;
      state.installJob.tool = null;
      state.installJob.phase = null;
      renderToolsStep();
      renderGithubStep();
    }
    if (error) sayAway("tools", t("tool_failed_away").replace("{tool}", t(toolId === "git" ? "tool_git_title" : "tool_gh_title")));
    if (!installed) {
      end();
      refreshStatusAndProviders();
      return;
    }
    state.installJob.phase = "check";
    renderToolsStep();
    refreshStatusAndProviders().then(end);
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

    var fix = github.plaintext === true ? t("gh_fix") : (github.error || "");
    redraw(ghPlaintextCalloutEl, [fix, github.plaintext && github.logout], function () {
      ghPlaintextCalloutEl.textContent = fix;
      if (!github.plaintext || !github.logout) return;
      var logout = document.createElement("pre");
      logout.className = "setup-dialog-cmd";
      logout.textContent = github.logout;
      ghPlaintextCalloutEl.appendChild(logout);
    });
    ghPlaintextCalloutEl.classList.toggle("is-hidden-el", !plaintextIssue || !github.error);

    ghAuthTitleEl.textContent = t("gh_auth_title");
    ghSharedNoteEl.textContent = t(state.status && state.status.portable ? "gh_local_note" : "gh_shared_note");

    if (plaintextIssue) {
      ghAuthPillEl.className = "setup-pill setup-pill--danger";
      setText(ghAuthPillEl, t("gh_need_attention"));
      ghAuthDescEl.textContent = github.plaintext === true ? (github.error || "") : "";  // else the callout says it
    } else if (github.offline) {
      ghAuthPillEl.className = "setup-pill setup-pill--warn";
      setText(ghAuthPillEl, t("gh_need_attention"));
      ghAuthDescEl.textContent = t("gh_offline");
    } else if (github.logged_in) {
      ghAuthPillEl.className = "setup-pill setup-pill--ok";
      setText(ghAuthPillEl, t("gh_logged_in"));
      ghAuthDescEl.textContent = t("gh_auth_desc_in");
    } else if (unknown) {
      ghAuthPillEl.className = "setup-pill setup-pill--muted";
      setText(ghAuthPillEl, t("status_unknown"));
      ghAuthDescEl.textContent = t("check_failed_hint");
    } else {
      ghAuthPillEl.className = "setup-pill setup-pill--warn";
      setText(ghAuthPillEl, t("gh_logged_out"));
      ghAuthDescEl.textContent = github.error || t("gh_auth_desc_out");
    }

    ghAuthDescEl.classList.toggle("is-hidden-el", !ghAuthDescEl.textContent);

    var account = [];
    if (github.logged_in && github.login) {
      account.push([t("gh_account_label"), github.login, { mono: true }]);
    }
    renderMeta(ghAccountMetaEl, account);

    /* Device code box: visible ONLY during phase === "device" */
    if (state.ghLogin.active && state.ghLogin.phase === "device" && state.ghLogin.code) {
      setText(ghDeviceHeadingEl, t("gh_device_heading"));
      setText(ghDeviceCodeEl, state.ghLogin.code);
      setText(ghCopyCodeBtnEl, t("gh_copy_code"));
      setText(ghDeviceWarnEl, t("gh_device_warn"));
      setText(ghDeviceNoteEl, t("gh_device_note"));
      if (state.ghLogin.url) {
        setText(ghDeviceUrlEl, state.ghLogin.url);
        setText(ghCopyUrlBtnEl, t("gh_copy_url"));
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
    /* Label and state are set on every render so the button is never a blank block. While a sign-in runs it stays as
       it is, switched off: the line beside it says what is going on. */
    var again = Boolean(state.ghLogin.error);
    setLabel(ghLoginBtnEl, t(again ? "gh_retry_btn" : "gh_login_btn"), t(again ? "gh_login_btn" : "gh_retry_btn"));
    if (github.logged_in && !plaintextIssue && !state.ghLogin.active) {
      ghLoginBtnEl.classList.add("is-hidden-el");
      ghLoginBtnEl.disabled = true;
    } else {
      ghLoginBtnEl.classList.remove("is-hidden-el");
      ghLoginBtnEl.disabled = !ghToolOk || github.offline || plaintextIssue || anyJobBusy;
    }
    var ending = state.ghLogin.cancelling;
    setLabel(ghCancelBtnEl, t(ending ? "gh_cancelling" : "gh_cancel_btn"), t(ending ? "gh_cancel_btn" : "gh_cancelling"));
    setDisabled(ghCancelBtnEl, ending);
    ghCancelBtnEl.classList.toggle("is-hidden-el", !state.ghLogin.active);
    ghLoginActionsEl.classList.toggle("is-hidden-el", !state.ghLogin.active && ghLoginBtnEl.classList.contains("is-hidden-el"));
    renderLaterButton();

    if (state.ghLogin.active && !state.ghLogin.cancelling) {
      var pKey = "gh_phase_" + (state.ghLogin.phase || "starting");
      setText(ghLoginPhaseTextEl, t(pKey));
    } else {
      setText(ghLoginPhaseTextEl, "");
    }

    /* Commit identity card */
    ghIdentityTitleEl.textContent = t("gh_identity_title");
    var idReady = Boolean(identity.source && identity.source !== "missing");
    ghIdentityPillEl.className = "setup-pill " + (idReady ? "setup-pill--ok" : (unknown ? "setup-pill--muted" : "setup-pill--warn"));
    ghIdentityPillEl.textContent = t(idReady ? "gh_identity_ok" : (unknown ? "status_unknown" : "gh_identity_missing"));

    var srcLabel = identity.source === "imported"
      ? t("gh_id_src_imported")
      : (identity.source === "github" ? t("gh_id_src_github") : t("gh_id_src_missing"));
    renderMeta(ghIdentityMetaEl, !identity.name && !identity.email ? [] : [
      [t("gh_id_name"), identity.name || t("none_val")],
      [t("gh_id_email"), identity.email || t("none_val"), { mono: true }],
      [t("gh_id_source"), srcLabel, { full: true }]
    ]);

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
          state.devices.justConnected = true;
          sayAway("github", t("dev_connected"));
        }
        state.devices.status = next;
        if (next.status !== "waiting" || next.code !== waiting.code) renderDevicesCard();
      }).catch(function () {}).finally(function () {
        pairingTimer = null;
        watchPairing();
      });
    }, 1000);
  }

  // This computer was connected, or asked to be, and has to ask anew.
  function mustReconnect(dev) {
    return Boolean(dev) && ["removed", "expired", "rejected", "reset"].includes(dev.status);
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
    var done = devSt.status !== "active" ? "" : state.devices.justConnected ? "dev_connected"
      : state.devices.justReset ? "dev_reset_done" : "";
    var reconnect = mustReconnect(devSt);
    if (reconnect) repos = [devSt];
    var isDiscoverable = reconnect || (devSt.status === "disabled" && repos.length > 0);
    if (!isWaiting) {
      ghDevicesCodeEl.textContent = "";
      ghDevicesCodeBoxEl.classList.add("is-hidden-el");
    }

    if (!isWaiting && !done && !isDiscoverable) {
      ghDevicesCardEl.classList.add("is-hidden-el");
      return;
    }

    ghDevicesCardEl.classList.remove("is-hidden-el");
    ghDevicesTitleEl.textContent = t("dev_title");
    ghDevicesPillEl.classList.toggle("is-hidden-el", !reconnect);  // otherwise what is below says it
    ghDevicesErrorEl.textContent = state.devices.error || "";
    ghDevicesErrorEl.classList.toggle("is-hidden-el", !state.devices.error);

    if (isWaiting) {
      ghDevicesDescEl.textContent = "";
      ghDevicesDescEl.classList.add("is-hidden-el");
      ghDevicesRepoFieldEl.classList.add("is-hidden-el");
      ghDevicesNameFieldEl.classList.add("is-hidden-el");
      ghDevicesDoneBoxEl.classList.add("is-hidden-el");
      ghDevicesActionsEl.classList.add("is-hidden-el");
      ghDevicesResetRowEl.classList.add("is-hidden-el");

      setText(ghDevicesCodeHeadingEl, t("dev_code_heading"));
      setText(ghDevicesCodeEl, devSt.code || "");
      setText(ghDevicesCodeHintEl, t("dev_code_hint"));
      ghDevicesCodeBoxEl.classList.remove("is-hidden-el");
      watchPairing();
      return;
    }

    if (done) {
      ghDevicesDescEl.textContent = "";
      ghDevicesDescEl.classList.add("is-hidden-el");
      ghDevicesRepoFieldEl.classList.add("is-hidden-el");
      ghDevicesNameFieldEl.classList.add("is-hidden-el");
      ghDevicesCodeBoxEl.classList.add("is-hidden-el");
      ghDevicesActionsEl.classList.add("is-hidden-el");
      ghDevicesResetRowEl.classList.add("is-hidden-el");

      setText(ghDevicesDoneBoxEl, t(done));
      ghDevicesDoneBoxEl.classList.remove("is-hidden-el");
      return;
    }

    var repo = repos[state.devices.selectedRepoIdx] || repos[0];
    var devList = Array.isArray(repo.devices) ? repo.devices : [];
    var sep = DotBridgeI18n.listSep();
    var namesStr = devList.map(function (d) { return (d && (d.name || d.id)) || ""; }).filter(Boolean).join(sep);

    ghDevicesPillEl.textContent = t(["removed", "reset"].includes(devSt.status) ? "dev_pill_disconnected" : "dev_pill_not_connected");
    ghDevicesDescEl.textContent = reconnect && devSt.warning ? devSt.warning : DotBridgeI18n.TN("shell.devices_found", devList.length, { names: namesStr });
    ghDevicesDescEl.classList.remove("is-hidden-el");

    if (repos.length > 1) {
      ghDevicesRepoLabelEl.textContent = t("dev_repo_label");
      var repoNames = repos.map(function (r) {
        return DotBridgeI18n.TN("shell.devices_repo_option", Array.isArray(r.devices) ? r.devices.length : 0, { key: r.key });
      });
      redraw(ghDevicesRepoSelectEl, repoNames, function () {
        repoNames.forEach(function (name, idx) {
          var opt = document.createElement("option");
          opt.value = String(idx);
          opt.textContent = name;
          ghDevicesRepoSelectEl.appendChild(opt);
        });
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
    setDisabled(ghDevicesNameInputEl, state.devices.busy);
    ghDevicesNameFieldEl.classList.remove("is-hidden-el");

    ghDevicesCodeBoxEl.classList.add("is-hidden-el");
    ghDevicesDoneBoxEl.classList.add("is-hidden-el");

    ghDevicesJoinBtnEl.textContent = t(reconnect ? "dev_reconnect" : "dev_join_btn");
    ghDevicesSkipBtnEl.textContent = t("dev_skip_btn");
    setDisabled(ghDevicesJoinBtnEl, state.devices.busy);
    setDisabled(ghDevicesSkipBtnEl, state.devices.busy);
    ghDevicesActionsEl.classList.remove("is-hidden-el");

    ghDevicesResetBtnEl.textContent = t("dev_reset_link");
    setDisabled(ghDevicesResetBtnEl, state.devices.busy);
    ghDevicesResetRowEl.classList.remove("is-hidden-el");
  }

  function selectedDiscoveredRepo() {
    var dev = state.devices.status;
    if (mustReconnect(dev)) return dev;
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
        sayAway("github", state.devices.error);
        return;
      }
      renderDevicesCard();
      var isReset = action === "reset";
      openDialog({
        title: isReset ? t("dev_reset_confirm_title") : t("dev_join_confirm_title"),
        confirmLabel: isReset ? t("dev_reset_confirm_btn") : t("dev_join_confirm_btn"),
        busyLabel: isReset ? "" : t("dev_join_sending"),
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
          if (!isReset) setLabel(dialogConfirmBtnEl, t("dev_join_sending"), t("dev_join_confirm_btn"));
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
            reveal(ghDevicesCardEl, true);  // the code to compare, or what the list says now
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
        t(state.status && state.status.portable ? "gh_local_points" : "gh_confirm_points").forEach(function (pt) {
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
          renderGithubStep();  // the button to sign in is back: nothing else to say
          passFocus(ghCancelBtnEl, ghLoginBtnEl);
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
    renderGithubStep();
    if (!ok) sayAway("github", t("gh_failed_away"));
    loadAllData({ forceDevices: Boolean(ok) });
  }

  /* ====== Render & Logic: Step 4 (AI Backend) ====== */

  function getProviderList() {
    if (!state.status) return [];
    var saved = state.status.api || [];
    var templates = (state.status.catalog || []).map(function (p) {
      return { id: p.id, template: true, label: p.label, format: p.format, provider: p.id,
        base_url: p.base_url, model: (p.models || [])[0] || "" };
    });
    return saved.concat(templates);
  }

  function getSelectedProvider() {
    var list = getProviderList();
    for (var i = 0; i < list.length; i += 1) {
      if (list[i] && list[i].id === state.selectedProviderId) return list[i];
    }
    if (list.length) {
      if (state.selectedProviderId) aiApiKeyInputEl.value = "";
      state.selectedProviderId = list[0].id;
      return list[0];
    }
    return null;
  }

  function getCurrentBackendId() {
    if (state.backendChoice) return state.backendChoice;
    if (state.prefs && !state.prefs.choice_required && state.prefs.backend) {
      return state.prefs.backend;
    }
    return null;
  }

  function renderAiStep() {
    /* Only AI command-line tools found on this computer are listed. Missing ones get no row, no
       grey label and no install button, and the copy names no product. Only while the computer has no
       AI tool at all does the note say which ones are supported (the backend's list). */
    var cliList = ((state.status && Array.isArray(state.status.cli)) ? state.status.cli : [])
      .filter(function (c) { return c && c.installed === true; });
    var cliTab = cliList.length > 0 && state.aiTab === "cli";
    var providers = getProviderList();
    var currentBackend = getCurrentBackendId();
    var isSkipped = Boolean(currentBackend === "none");

    /* Two equal choice cards */
    var readyCliCount = cliList.filter(function (c) { return c && c.ready === true; }).length;
    var configuredApiCount = providers.filter(function (p) { return p && p.configured; }).length;

    setText(aiCliNoneNoteEl, noAiTool() ? noAiText("ai_none_note") : t("ai_cli_none_found"));
    // Without an answer (the check failed) nothing is said of what this computer has, as on step 1.
    aiCliNoneNoteEl.classList.toggle("is-hidden-el", !state.status || cliList.length > 0 || (state.aiTab === "api" && !noAiTool()));
    aiModeCliBtnEl.classList.toggle("is-hidden-el", !cliList.length);
    aiModeCliTitleEl.textContent = t("ai_choice_cli_title");
    aiModeCliDescEl.textContent = t("ai_choice_cli_desc");
    aiModeCliPillEl.textContent = readyCliCount > 0 ? (readyCliCount + t("ai_mode_ready_count")) : t("ai_mode_none_ready");
    aiModeCliPillEl.className = "setup-pill " + (readyCliCount > 0 ? "setup-pill--ok" : "setup-pill--muted");
    aiModeCliBtnEl.classList.toggle("is-active", cliTab);
    aiModeCliBtnEl.setAttribute("aria-expanded", cliTab ? "true" : "false");

    aiModeApiTitleEl.textContent = t("ai_choice_api_title");
    aiModeApiDescEl.textContent = t("ai_choice_api_desc");
    aiModeApiPillEl.textContent = configuredApiCount > 0 ? (configuredApiCount + t("ai_mode_configured_count")) : t("ai_mode_none_configured");
    aiModeApiPillEl.className = "setup-pill " + (configuredApiCount > 0 ? "setup-pill--ok" : "setup-pill--muted");
    aiModeApiBtnEl.classList.toggle("is-active", state.aiTab === "api");
    aiModeApiBtnEl.setAttribute("aria-expanded", state.aiTab === "api" ? "true" : "false");

    /* CLI Panel */
    aiCliPanelEl.classList.toggle("is-hidden-el", !cliTab);
    aiCliHeadingEl.textContent = t("ai_cli_heading");
    aiCliRecheckHintEl.textContent = t("ai_cli_recheck_hint");
    aiCliRecheckHintEl.classList.toggle("is-hidden-el", cliList.every(function (c) { return c.logged_in === true; }));

    /* Each tool and its sign-in. Which backend is the default is said and chosen in one place, the card below. */
    redraw(aiCliListEl, [state.lang, cliList], function () {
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

        row.appendChild(actionsCol);
        aiCliListEl.appendChild(row);
      });
    });

    /* API Panel */
    aiApiPanelEl.classList.toggle("is-hidden-el", state.aiTab !== "api");
    aiApiBillingNoteEl.textContent = t("ai_api_billing_note");

    var selectedProv = getSelectedProvider();
    aiApiProtocolLabelEl.textContent = t("ai_api_protocol");
    var formats = providers.map(function (p) {
      return { id: p.id, label: p.template ? t("ai_api_add") + p.label : p.label + " · " + p.model };
    });
    redraw(aiApiProtocolEl, formats, function () {
      formats.forEach(function (item) {
        var option = document.createElement("option");
        option.value = item.id;
        option.textContent = item.label;
        aiApiProtocolEl.appendChild(option);
      });
    });
    [aiApiProtocolEl, aiApiModelInputEl, aiApiUrlInputEl, aiApiKeyInputEl,
      aiApiResetEl, aiApiTestBtnEl, aiApiSaveBtnEl].forEach(function (control) {
      setDisabled(control, Boolean(state.apiBusy) || !selectedProv);
    });
    if (selectedProv) {
      aiApiProtocolEl.value = selectedProv.id;
      var format = API_FORMATS[selectedProv.format] || API_FORMATS.openai;
      var preset = (state.status.catalog || []).find(function (p) { return p.id === selectedProv.provider; });
      var base = preset ? preset.base_url : selectedProv.base_url;
      if (selectedProv.configured) {
        aiApiSavedPillEl.className = "setup-pill setup-pill--ok";
        setText(aiApiSavedPillEl, t("ai_api_saved_tag"));
      } else {
        aiApiSavedPillEl.className = "setup-pill setup-pill--muted";
        setText(aiApiSavedPillEl, t("ai_api_unsaved_tag"));
      }
      aiApiDeleteBtnEl.textContent = t("ai_api_delete_btn");
      aiApiDeleteBtnEl.disabled = Boolean(state.apiBusy);
      aiApiDeleteBtnEl.classList.toggle("is-hidden-el", Boolean(selectedProv.template));
      aiApiDeleteRowEl.classList.toggle("is-hidden-el", state.deletingApi !== selectedProv.id);
      aiApiDeleteNoteEl.textContent = t("ai_api_delete_body");
      aiApiDeleteCancelEl.textContent = t("cancel");
      aiApiDeleteConfirmEl.textContent = t("ai_api_delete_confirm");

      aiApiKeyLabelEl.textContent = t("ai_api_key_label");
      aiApiKeyHintEl.textContent = t(state.status && state.status.portable ? "ai_local" : "ai_api_key_hint");
      aiApiModelLabelEl.textContent = t("ai_api_model_label");
      aiApiUrlLabelEl.textContent = t("ai_api_url_label");

      var previous = state.apiFormDrafts[selectedProv.id];
      if (previous && previous.savedBase !== selectedProv.base_url) {
        // An edit made in the drawer changed the destination. Never carry over a typed key.
        aiApiKeyInputEl.value = "";
        clearApiFeedback();
        previous = null;
      }
      var draft = previous || {
        savedBase: selectedProv.base_url,
        model: selectedProv.model || "",
        base_url: selectedProv.base_url || ""
      };
      state.apiFormDrafts[selectedProv.id] = draft;

      if (!previous || document.activeElement !== aiApiModelInputEl) {
        aiApiModelInputEl.value = draft.model;
      }
      aiApiModelInputEl.placeholder = selectedProv.model || "";

      if (!previous || document.activeElement !== aiApiUrlInputEl) aiApiUrlInputEl.value = draft.base_url;
      updateKeyPlaceholder(selectedProv);
      aiApiUrlInputEl.placeholder = base;
      aiApiResetEl.classList.toggle("is-hidden-el", !preset);
      aiApiResetEl.textContent = t("api_reset");
      aiApiResetEl.onclick = function () {
        aiApiUrlInputEl.value = base;
        editApiAddress();
      };
      aiApiUrlHintEl.textContent = t("ai_api_url_hint").replace("{path}", format.path);

      setText(aiApiFeedbackEl, state.apiFeedback.text || "");
      aiApiFeedbackEl.className = "setup-api-test-msg setup-btn-note" +
        (state.apiFeedback.kind === "ok" ? " is-ok" : (state.apiFeedback.kind === "error" ? " is-error" : ""));

      var testing = state.apiBusy === "test";
      var saving = state.apiBusy === "save";
      setLabel(aiApiTestBtnEl, t(testing ? "ai_api_testing" : "ai_api_test_btn"), t(testing ? "ai_api_test_btn" : "ai_api_testing"));
      setLabel(aiApiSaveBtnEl, t(saving ? "ai_api_saving" : "ai_api_save_btn"), t(saving ? "ai_api_save_btn" : "ai_api_saving"));
    }

    /* Default backend chooser (shown whenever >= 1 CLI/API backend is available) */
    var availBackends = (state.status && Array.isArray(state.status.options))
      ? state.status.options.filter(function (o) { return o && o.id !== "none" && o.available; })
      : [];

    var offered = availBackends.length > 0;
    aiDefaultCardEl.classList.toggle("is-hidden-el", !offered);
    aiDefaultTitleEl.textContent = t("ai_default_title");
    if (offered) {
      renderChoices(aiDefaultOptionsEl, availBackends.map(function (opt) {
        return { id: opt.id, label: opt.label, detail: opt.detail };
      }), currentBackend, chooseBackend);
    }

    /* Secondary skip row */
    aiSkipDescEl.textContent = t("ai_skip_desc");
    aiSkipBtnEl.textContent = t("ai_skip_btn");
    aiSkipRowEl.classList.toggle("is-hidden-el", isSkipped);
    var skipped = isSkipped ? [t("ai_skip_active_title"), t("ai_skip_active_body")] : [];
    redraw(aiSkipActiveBannerEl, skipped, function () {
      skipped.forEach(function (text, idx) {
        var line = document.createElement("div");
        if (idx === 0) line.className = "setup-callout-title";
        line.textContent = text;
        aiSkipActiveBannerEl.appendChild(line);
      });
    });
    aiSkipActiveBannerEl.classList.toggle("is-hidden-el", !isSkipped);

    /* The first backend there is to choose, once a key is saved or a tool signed in. Next waits for that choice, and
       the card can come up below what fits on the page. */
    if (offered && state.defaultOffered === false && !currentBackend && STEP_IDS[state.stepIndex] === "ai") {
      reveal(aiDefaultCardEl, true);
    }
    state.defaultOffered = offered;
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
            loadAllData();
          }
        });
      }
    });
    dialogConfirmBtnEl.disabled = !cmd;
  }

  function chooseBackend(backendId) {
    if (backendId !== getCurrentBackendId()) saveBackend(backendId, false);
  }

  /* The choice is on screen at once, and that is all there is to say. Refused, it is taken back and the reason is
     said. Choices go out one after another, and the last one counts. */
  var backendChoices = 0;
  function saveBackend(backendId, confirmed) {
    var number = backendChoices += 1;
    state.backendChoice = backendId;
    choicesMade += 1;
    renderAll();
    queueWrite(function () {
      return window.DotBridgeData.setSetupBackend(backendId, confirmed).catch(function () { return null; }).then(function (res) {
        var done = Boolean(res && res.ok !== false);
        if (done && state.prefs) {
          state.prefs.backend = backendId;
          state.prefs.choice_required = false;
        }
        if (number === backendChoices) {
          state.backendChoice = null;
          if (!done) choicesRefused += 1;
        }
        renderAll();
        if (!done) {
          showToast((res && res.error) || t("setup_failed"), 3400);
          return null;
        }
        return reloadPrefs().then(renderAll);  // the preferences as the backend has them now
      });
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
        closeDialog(true);
        saveBackend("none", true);
        aiSkipActiveBannerEl.focus({ preventScroll: true });  // it took the place of the button, and is read out
      }
    });
  }

  function confirmEndpoint(save) {
    var prov = getSelectedProvider();
    if (!prov || state.apiBusy) return;
    var key = aiApiKeyInputEl.value.trim();
    var model = aiApiModelInputEl.value.trim();
    var url = window.DotBridgeData.apiBaseUrl(prov.format, aiApiUrlInputEl.value.trim());
    if (!url || !model || (key && (url.includes(key) || model.includes(key)))) {
      state.apiFeedback = { kind: "error", text: t(!url ? "ai_api_err_https"
        : !model ? "ai_api_model_required" : "ai_api_no_secret") };
      renderAiStep();
      return;
    }
    if (!key && (!prov.configured || url !== prov.base_url)) {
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
        destination.className = "setup-api-host";
        destination.textContent = new URL(url).host;
        body.appendChild(destination);
        var details = document.createElement("div");
        details.className = "setup-api-destination";
        details.textContent = (API_FORMATS[prov.format] || API_FORMATS.openai).name + " · " + model + "\n" + url;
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
        var models = (prov.models || []).slice();
        if (!models.includes(model)) models.push(model);
        var entry = { label: prov.label, provider: prov.provider, format: prov.format,
          model: model, models: models, base_url: url };
        if (!prov.template) entry.id = prov.id;
        (save ? saveEndpoint : testEndpoint)(entry, key);
      }
    });
  }

  /* Update the choice list immediately. The hardware checks in the next refresh can take seconds. */
  function noteEntry(id, entry) {
    if (!state.status) return;
    var rows = state.status.api || [];
    var options = state.status.options || [];
    var existing = rows.find(function (r) { return r.id === id; });
    var option = options.find(function (r) { return r.id === id; });
    if (entry) {
      var saved = Object.assign(existing || {}, entry, { id: id, configured: true });
      var choice = Object.assign(option || {}, { id: id, label: entry.label, available: true, detail: entry.model });
      if (!existing) rows.push(saved);
      if (!option) options.push(choice);
    } else {
      state.status.api = rows.filter(function (r) { return r.id !== id; });
      state.status.options = options.filter(function (r) { return r.id !== id; });
      if (state.prefs && state.prefs.backend === id) {
        state.prefs.backend = null;
        state.prefs.choice_required = true;
      }
    }
    delete state.apiFormDrafts[id];
    state.selectedProviderId = entry ? id : null;
    state.deletingApi = null;
    aiApiKeyInputEl.value = "";
    clearApiFeedback();
    renderAll();
    refreshStatusAndProviders();
  }

  function handleApiTest() { confirmEndpoint(false); }
  function handleApiSave() { confirmEndpoint(true); }

  function testEndpoint(entry, keyVal) {
    state.apiBusy = "test";
    state.apiFeedback = { kind: "", text: "" };  // the button says it
    renderAiStep();

    window.DotBridgeData.apiTest(entry, keyVal || null).catch(function () { return null; }).then(function (res) {
      state.apiBusy = false;
      if (!res || res.ok === false) {
        state.apiFeedback = { kind: "error", text: (res && res.error) || t("setup_failed") };
        sayAway("ai", state.apiFeedback.text);
      } else {
        state.apiFeedback = { kind: "ok", text: t("ai_api_test_ok") };
      }
      renderAll();
    });
  }

  function saveEndpoint(entry, keyVal) {
    state.apiBusy = "save";
    state.apiFeedback = { kind: "", text: "" };
    renderAiStep();

    queueWrite(function () {
      return window.DotBridgeData.apiSave(entry, keyVal || null);
    }).then(function (res) {
      state.apiBusy = false;
      if (!res || res.ok === false) {
        state.apiFeedback = { kind: "error", text: (res && res.error) || t("setup_failed") };
        sayAway("ai", state.apiFeedback.text);
        renderAll();
        return;
      }
      delete state.apiFormDrafts[state.selectedProviderId];
      noteEntry(res.id, entry);
    });
  }

  function deleteApi() {
    var id = state.deletingApi;
    if (!id || state.apiBusy || state.selectedProviderId !== id) return;
    state.deletingApi = null;
    state.apiBusy = "delete";
    renderAiStep();
    queueWrite(function () { return window.DotBridgeData.apiDelete(id); }).then(function (res) {
      state.apiBusy = false;
      if (!res || res.ok === false) {
        renderAll();
        showToast((res && res.error) || t("setup_failed"), 3400);
        return;
      }
      noteEntry(id, null);
    });
  }

  /* ====== Render: Step 5 (Finish) ====== */

  function renderFinishStep() {
    var st = state.status || {};
    var pr = state.prefs || {};

    /* 90-day update recommendation banner */
    var anyAged = Boolean(
      (st.python && st.python.update_recommended) ||
      (st.git && st.git.update_recommended) ||
      (st.gh && st.gh.update_recommended)
    );
    redraw(finishAgeBannerEl, anyAged && [t("finish_age_title"), t("finish_age_body")], function () {
      if (!anyAged) return;
      var ageTitle = document.createElement("div");
      ageTitle.className = "setup-callout-title";
      ageTitle.textContent = t("finish_age_title");
      var ageBody = document.createElement("div");
      ageBody.textContent = t("finish_age_body");
      finishAgeBannerEl.appendChild(ageTitle);
      finishAgeBannerEl.appendChild(ageBody);
    });
    finishAgeBannerEl.classList.toggle("is-hidden-el", !anyAged);

    finishChecklistTitleEl.textContent = t("finish_checklist_title");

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
    var savedView = pr.handoff_targets || {};
    var handoffLabel = savedView.default_missing
      ? DotBridgeI18n.T("shell.handoff_missing", { label: savedView.default_missing_label || savedView.default_missing })
      : handoffAskLabel();
    if (savedView.default && Array.isArray(savedView.options)) {
      var matchH = savedView.options.find(function (h) { return h && h.id === savedView.default; });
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
        runtime: pyOk && st.python,
        detail: pyOk ? ("v" + (st.python.version || "")) : t(state.status ? "status_missing" : "status_unknown"),
        step: null
      },
      {
        name: t("sum_git"),
        required: true,
        state: gitOk ? "ok" : "missing",
        runtime: gitOk && st.git,
        detail: gitOk ? (st.git.version ? "v" + st.git.version : t("status_ready")) : ((st.git && st.git.error) || toolGap),
        step: 1
      },
      {
        name: t("sum_gh"),
        required: true,
        state: ghOk ? "ok" : "missing",
        runtime: ghOk && st.gh,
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

    redraw(finishSummaryListEl, [state.lang, rows], function () {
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
        headLine.appendChild(nameEl);
        if (!r.required) {  // all the others are required
          var tagEl = document.createElement("span");
          tagEl.className = "setup-req-tag";
          tagEl.textContent = t("opt_badge");
          headLine.appendChild(tagEl);
        }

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

        /* Dot Bridge's own copies say when their version came out; a tool of the system has no date here. */
        if (r.runtime && r.runtime.release_date) {
          var aged = Boolean(r.runtime.update_recommended) && typeof r.runtime.age_days === "number";
          var dateEl = document.createElement("span");
          if (aged) dateEl.className = "is-aged";
          dateEl.textContent = t(aged ? "sum_released_aged" : "sum_released")
            .replace("{date}", r.runtime.release_date).replace("{n}", String(r.runtime.age_days));
          detEl.textContent = r.detail + " · ";
          detEl.appendChild(dateEl);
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
    });
    redraw(finishFoldersListEl, [state.lang, st.project_folders, pr.project_instructions], function () {
      renderFinishProjectFolders(st.project_folders);
    });
  }

  // hooksOn: the reminder tick as the group's row offers it (client_group_project_folders' session_hooks, as the
  // working folder card opens with it).
  function promptSetupLinkFolder(groupKey, groupLabel, hooksOn) {
    if (!groupKey) return;
    function openConfirmLink(chosenPath) {
      var cleanPath = String(chosenPath || "").trim();
      if (!cleanPath) return;
      var rulesOn = Boolean(state.prefs && state.prefs.project_instructions === true);
      var hooksBox = null;
      openDialog({
        title: t("pf_link_title"),
        confirmLabel: t("pf_link_confirm"),
        buildBody: function (body) {
          var grid = document.createElement("div");
          grid.className = "setup-meta-grid";
          addMetaCell(grid, t("pf_link_group"), groupLabel || groupKey, { full: true });
          addMetaCell(grid, t("pf_link_path"), cleanPath, { mono: true, full: true });
          body.appendChild(grid);

          // The working folder card's tick: what goes into the folder's Claude settings is the user's to say.
          var tick = document.createElement("label");
          tick.className = "sheet-check-row";
          hooksBox = document.createElement("input");
          hooksBox.type = "checkbox";
          hooksBox.className = "sheet-checkbox";
          hooksBox.checked = hooksOn === true;
          var copy = document.createElement("span");
          copy.className = "sheet-check-copy";
          var label = document.createElement("span");
          label.className = "setting-label";
          label.textContent = DotBridgeI18n.message("groupadmin", "workdir_hooks_label", null, state.lang);
          var hint = document.createElement("span");
          hint.className = "sheet-hint";
          hint.textContent = DotBridgeI18n.message("groupadmin", "workdir_card_desc", null, state.lang);
          copy.appendChild(label);
          copy.appendChild(hint);
          tick.appendChild(hooksBox);
          tick.appendChild(copy);
          body.appendChild(tick);

          var note = document.createElement("div");
          note.className = "setup-callout setup-callout--info";
          note.textContent = t(rulesOn ? "pf_link_rules_on" : "pf_link_rules_off");
          body.appendChild(note);
        },
        onConfirm: function () {
          setDialogBusy(true);
          hooksBox.disabled = true;
          window.DotBridgeData.linkWorkdir(groupKey, cleanPath, true, hooksBox.checked).then(function (res) {
            closeDialog(true);
            if (!res || res.ok === false) {
              showToast((res && res.error) || t("pf_link_fail"), 3400);
              return;
            }
            showToast(t("pf_link_done"));
            loadAllData();
          }).catch(function () {
            closeDialog(true);
            showToast(t("pf_link_fail"), 3400);
          });
        }
      });
    }

    function openManualInput() {
      var inputEl = null;
      openDialog({
        title: t("pf_manual_title"),
        confirmLabel: t("confirm"),
        buildBody: function (body) {
          var field = document.createElement("div");
          field.className = "setup-field";
          var lbl = document.createElement("label");
          lbl.className = "setup-label";
          lbl.textContent = t("pf_link_path");
          inputEl = document.createElement("input");
          inputEl.className = "setup-input setup-input--mono";
          inputEl.type = "text";
          inputEl.spellcheck = false;
          inputEl.placeholder = t("pf_manual_placeholder");
          field.appendChild(lbl);
          field.appendChild(inputEl);
          body.appendChild(field);
        },
        onConfirm: function () {
          var val = inputEl ? inputEl.value.trim() : "";
          if (!val) {
            if (inputEl) inputEl.focus();
            return;
          }
          closeDialog(true);
          openConfirmLink(val);
        }
      });
      if (inputEl) inputEl.focus();
    }

    var picker = window.DotBridgeData && (window.DotBridgeData.setupChooseFolder || window.DotBridgeData.deviceChooseFolder);
    if (typeof picker !== "function") {
      openManualInput();
      return;
    }
    Promise.resolve(picker()).then(function (picked) {
      if (picked && typeof picked.path === "string" && picked.path.trim()) {
        openConfirmLink(picked.path.trim());
      } else if (picked && picked.unavailable) {
        openManualInput();
      } else if (picked && picked.error) {
        showToast(picked.error, 3400);
      }
    }).catch(function () {
      openManualInput();
    });
  }

  function renderFinishProjectFolders(folders) {
    if (!finishFoldersCardEl || !finishFoldersListEl) return;
    var list = Array.isArray(folders) ? folders : [];
    clearChildren(finishFoldersListEl);
    if (!list.length) {
      finishFoldersCardEl.classList.add("is-hidden-el");
      return;
    }
    finishFoldersCardEl.classList.remove("is-hidden-el");
    if (finishFoldersTitleEl) finishFoldersTitleEl.textContent = t("pf_title");

    list.forEach(function (info) {
      if (!info || !info.group) return;
      var linked = Boolean(info.linked && info.path);
      var exists = Boolean(linked && info.exists !== false);
      var groupLabel = info.label || info.group;

      var card = document.createElement("div");
      card.className = "project-folder-card";

      var head = document.createElement("div");
      head.className = "project-folder-head";
      var titleSpan = document.createElement("span");
      titleSpan.className = "project-folder-title";
      titleSpan.textContent = groupLabel;
      head.appendChild(titleSpan);

      if (linked && !exists) {
        var missPill = document.createElement("span");
        missPill.className = "setup-pill setup-pill--warn";
        missPill.textContent = t("pf_missing");
        head.appendChild(missPill);
      }
      card.appendChild(head);

      if (linked) {
        var pathEl = document.createElement("div");
        pathEl.className = "project-folder-path";
        pathEl.textContent = info.path;
        pathEl.title = info.path;
        card.appendChild(pathEl);

        var actions = document.createElement("div");
        actions.className = "project-folder-actions";

        var openBtn = document.createElement("button");
        openBtn.type = "button";
        openBtn.className = "setup-btn setup-btn--primary setup-btn--sm";
        openBtn.textContent = t("pf_open_btn");
        openBtn.disabled = !exists;
        openBtn.addEventListener("click", function () {
          if (!exists || !window.DotBridgeData || typeof window.DotBridgeData.openProjectFolder !== "function") return;
          window.DotBridgeData.openProjectFolder(info.group).then(function (res) {
            if (res && res.ok === false) {
              showToast(res.error || t("pf_open_fail"), 3200);
              return;
            }
            if (!window.DotBridgeData.hasBackend()) {
              showToast(t("pf_opened_preview"));
            }
          }).catch(function () {
            showToast(t("pf_open_fail"), 3200);
          });
        });
        actions.appendChild(openBtn);

        var copyBtn = document.createElement("button");
        copyBtn.type = "button";
        copyBtn.className = "setup-btn setup-btn--soft setup-btn--sm";
        copyBtn.textContent = t("pf_copy_btn");
        copyBtn.addEventListener("click", function () {
          copyText(info.path);
        });
        actions.appendChild(copyBtn);

        if (!exists) {
          var relinkBtn = document.createElement("button");
          relinkBtn.type = "button";
          relinkBtn.className = "setup-btn setup-btn--soft setup-btn--sm";
          relinkBtn.textContent = t("pf_change_btn");
          relinkBtn.addEventListener("click", function () {
            promptSetupLinkFolder(info.group, groupLabel, info.session_hooks);
          });
          actions.appendChild(relinkBtn);
        }

        card.appendChild(actions);

        var hint = document.createElement("div");
        hint.className = "project-folder-hint";
        hint.textContent = t("pf_hint");
        card.appendChild(hint);
      } else {
        var unlinked = document.createElement("div");
        unlinked.className = "project-folder-unlinked";
        unlinked.textContent = t("pf_unlinked");
        card.appendChild(unlinked);

        var chooseWrap = document.createElement("div");
        chooseWrap.className = "project-folder-actions";
        var chooseBtn = document.createElement("button");
        chooseBtn.type = "button";
        chooseBtn.className = "setup-btn setup-btn--soft setup-btn--sm";
        chooseBtn.textContent = t("pf_choose_btn");
        chooseBtn.addEventListener("click", function () {
          promptSetupLinkFolder(info.group, groupLabel, info.session_hooks);
        });
        chooseWrap.appendChild(chooseBtn);
        card.appendChild(chooseWrap);
      }

      finishFoldersListEl.appendChild(card);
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
        if (ok) showStep(clamped);
      });
      return;
    }

    showStep(clamped);
  }

  function showStep(idx) {
    state.stepIndex = idx;
    renderAll();
    setupBodyEl.scrollTop = 0;  // a step opens at its top, however far down the last one was
  }

  function handleFinish() {
    if (!canFinish()) return;
    var refused = choicesRefused;
    function stay(text) {
      state.finishing = false;
      renderFinishButton();
      showToast(text, 3400);
    }
    state.finishing = true;
    setChecking(true);
    /* A choice that is still being saved goes first: the final check is about it, and the backend takes one write at a
       time. The whole final check is one request: if the window is closed meanwhile, the backend still finishes it. */
    writesSettled().then(function () {
      return choicesRefused === refused ? window.DotBridgeData.setupFinish() : { taken_back: true };
    }).catch(function () { return null; }).then(function (res) {
      setChecking(false);
      if (res && res.taken_back) return stay("");  // the choice that was refused, and that was said
      if (res && res.ok !== false) return null;  // the window is going, and Dot Bridge opens in its place
      /* Something has changed since the last check: ask again, so the steps show what. */
      return loadAllData().then(function () { stay((res && res.error) || t("footer_finish_blocked")); });
    });
  }

  function handleLater() {
    /* Later, and the close button at the top right: close without finishing. Every other choice
       is saved when it is made; an unsaved handoff or work folder on step 1 is saved first. If
       that save is refused, the window stays: the reason is scrolled into view with a line that Later
       now closes without saving, and the next click does so (no toast, it would cover the
       footer). Whatever is still on its way, on any step, is waited for; a language or a default AI
       backend refused meanwhile keeps the window as well. The window does not stay open for an answer
       that takes longer than SAVE_WAIT (a folder on a network drive): the save goes on without it. The page
       cannot close its own window, so the backend does it; no toast on the way out. The window can
       come back while something is still running, so everything here is left as it was. */
    if (laterBtnEl.disabled) return;
    closeDialog(false);
    state.leaving = true;
    renderLaterButton();
    var refused = state.prefDraft.errors.handoff || state.prefDraft.errors.workdir;
    var mustSave = state.stepIndex === 0 && prefsDirty() && !refused;
    var refusals = choicesRefused;
    var saving = (mustSave ? savePreferences() : Promise.resolve(true)).then(function (saved) {
      return writesSettled().then(function () { return saved && choicesRefused === refusals; });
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
    state.installJob.errorByTool = {};
    state.ghLogin.active = false;
    state.ghLogin.job = null;
    state.ghLogin.phase = null;
    state.ghLogin.cancelling = false;
    state.ghLogin.error = "";
    state.selectedProviderId = null;
    state.deletingApi = null;
    aiApiKeyInputEl.value = "";
    state.apiFormDrafts = {};
    state.apiFeedback = { kind: "", text: "" };
    state.prefDraft.round += 1;
    state.prefDraft.pickerNoteKey = "";
    state.aiTab = null;
    state.devices.checkedForLogin = null;
    state.devices.status = null;
    state.devices.repositories = [];
    state.devices.selectedRepoIdx = 0;
    state.devices.nameDraft = "";
    state.devices.nameDirty = false;
    state.devices.skipped = false;
    state.devices.justReset = false;
    state.devices.justConnected = false;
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

  prefWorkdirInputEl.addEventListener("change", function () { savePreferences(); });  // the field is left
  prefWorkdirInputEl.addEventListener("keydown", function (ev) {
    if (ev.key !== "Enter" || ev.isComposing) return;
    ev.preventDefault();
    savePreferences();
  });

  prefWorkdirClearBtnEl.addEventListener("click", function () {
    prefWorkdirField.set("");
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

  /* Each card opens its part of the page and, pressed again, closes it. */
  aiModeCliBtnEl.addEventListener("click", function () {
    if (aiApiKeyInputEl) aiApiKeyInputEl.value = "";
    state.aiTab = state.aiTab === "cli" ? null : "cli";
    renderAiStep();
  });

  aiModeApiBtnEl.addEventListener("click", function () {
    state.aiTab = state.aiTab === "api" ? null : "api";
    renderAiStep();
  });

  function clearApiFeedback() {
    state.apiFeedback = { kind: "", text: "" };
    aiApiFeedbackEl.textContent = "";
  }

  function updateKeyPlaceholder(prov) {
    var saved = prov.configured && window.DotBridgeData.apiBaseUrl(prov.format, aiApiUrlInputEl.value.trim()) === prov.base_url;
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
    state.deletingApi = null;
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
  aiApiDeleteBtnEl.addEventListener("click", function () {
    state.deletingApi = state.selectedProviderId;
    renderAiStep();
  });
  aiApiDeleteCancelEl.addEventListener("click", function () {
    state.deletingApi = null;
    renderAiStep();
  });
  aiApiDeleteConfirmEl.addEventListener("click", deleteApi);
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

  window.addEventListener("setup-step", function (event) {
    var index = STEP_IDS.indexOf(event.detail);
    if (index !== -1) goToStep(index);
  });
  var initialStepParam = window.DotBridgeData.getQueryParam("step") ||
    new URLSearchParams((window.location.hash || "").split("?")[1] || "").get("step");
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
