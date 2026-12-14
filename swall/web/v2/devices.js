/* Dot Bridge v2: My Devices (drawer section, device chat mode, and preview/confirm modals).
 * All device names, bodies, notes, warnings, notices, and analysis fields are
 * untrusted text and must be rendered with textContent only. */
(function () {
  "use strict";

  var STRINGS = {
    zh: {
      section_title: "我的设备",
      disabled_hint: "在其他电脑间互传消息",
      enable_btn: "开启",
      local_tag: "本机",
      menu_aria: "我的设备操作菜单",
      menu_add: "添加设备",
      menu_manage: "管理设备",
      collapse_aria: "展开或收起我的设备",
      req_title: "新设备『{name}』申请加入",
      req_hint: "两台电脑上的码一致再点允许",
      approve_btn: "允许",
      reject_btn: "拒绝",
      waiting_title: "等待其他设备批准",
      waiting_hint: "请在已加入的电脑上核对这个 6 位配对码一致后再点允许。",
      reapply_btn: "重新申请",
      reset_link: "旧设备都不在身边？重置设备名单",
      status_rejected: "申请已被拒绝或删除，可以重新申请。",
      status_expired: "申请已超过 24 小时过期，请重新申请。",
      status_removed: "本机已被移出设备名单，已停止收发。",
      status_reset_title: "设备名单已被重置",
      status_alarm_title: "设备名单状态异常",
      sending_paused: "当前状态已暂停收发消息，仅保留名单供查看。",
      activity_just_now: "刚刚",
      activity_min: "{n} 分钟前",
      activity_hour: "{n} 小时前",
      activity_day: "{n} 天前",
      activity_tooltip: "最近同步活动：{time}",
      activity_none: "尚无活动记录",
      /* Conversation & composer */
      to_prefix: "发给：",
      task_toggle: "任务",
      task_toggle_title: "作为任务交给对方电脑上的 AI（收件方绝不会自动执行）",
      dir_label: "工作目录说明（不授予访问权限）",
      dir_placeholder: "可选：填写希望对方 AI 关注的项目或目录说明（最多 1000 字，不会授予路径权限）",
      composer_placeholder: "给「{name}」写消息…",
      composer_task_placeholder: "写下要交给「{name}」AI 的任务要求…",
      composer_locked_placeholder: "当前状态已暂停发送消息",
      send_btn: "发送",
      back_to_edit: "返回修改",
      confirm_send_btn: "确认发送",
      empty_feed_title: "与「{name}」开始互传",
      empty_feed_tip: "在下方输入文字，点「发送」核对信封后再发出。打开「任务」可把事项交给对方电脑的 AI。",
      task_card_banner: "这是你自己从『{name}』发来的任务",
      task_sent_tag: "任务",
      handoff_btn: "转到 AI",
      handoff_wait_analysis: "等待分析完成",
      handoff_already_read: "已读",
      mark_read_btn: "标为已读",
      delivery_pending: "发送中",
      delivery_failed: "发送失败",
      delivery_read: "已读",
      delivery_sent_unread: "已发送 · 未读",
      receipt_pending: "已读 · 同步中",
      receipt_failed: "回执同步失败",
      unread_badge: "未读",
      /* Analysis */
      analysis_head: "安全墙分析",
      analysis_pending: "安全墙分析中…",
      analysis_error_title: "AI 分析暂不可用",
      analysis_manual_badge: "待人工审核",
      analysis_manual_notice: "未经 AI 分析，请直接核对原文后再决定是否转交。",
      risk_low: "AI 判断 · 低风险",
      risk_medium: "需留意",
      risk_high: "高风险",
      risk_unknown: "风险未知",
      prior_risk_note: "此前扫描风险：{risk}",
      kp_did: "做了什么：",
      kp_situation: "影响：",
      kp_said: "说了什么：",
      translated_label: "译文：",
      suspicious_prefix: "可疑指令提醒：",
      /* Send preview */
      send_preview_title: "发送前确认",
      send_preview_task_title: "任务 · 发送前确认",
      send_preview_meta: "发给 {name}（{system}）· 仅设备仓库成员可见",
      send_preview_envelope: "查看完整消息信封",
      send_preview_dir_note: "工作目录说明（不授予访问权限）：{dir}",
      send_warning_prefix: "提醒（{kind}）：{matches}",
      send_warning_default_kind: "内容检查",
      send_queued: "已确认 · 发送中",
      send_empty_err: "请输入消息正文",
      send_dir_too_long: "工作目录说明不能超过 1000 个字符",
      /* Modals common */
      cancel: "取消",
      close: "关闭",
      preview_btn: "预览",
      confirm_btn: "确认",
      processing: "处理中…",
      copy_code: "复制配对码",
      copied: "已复制",
      op_failed: "操作失败，请重试",
      /* Enable / Discover modal */
      enable_title: "开启「我的设备」",
      enable_checking: "正在检查当前 GitHub 账号下是否已有设备仓库…",
      discover_found: "发现你已有 {count} 台设备（{names}），要把这台加进去吗？",
      discover_repo_label: "设备仓库",
      discover_join_btn: "申请加入",
      discover_or_new: "新建独立设备仓库",
      enable_name_label: "这台电脑的名称",
      enable_name_hint: "1 至 40 个可显示字符，用于在多台电脑间区分。",
      enable_repo_label: "私有仓库名称（可选）",
      enable_repo_hint: "留空使用默认名称：{repo}。已有同名仓库不会被覆盖。",
      enable_preview_title: "确认开启「我的设备」",
      enable_preview_note: "确认后将在你的 GitHub 账号下新建私有仓库并写入以下初始化文件。",
      kv_account: "GitHub 账号",
      kv_repo: "仓库",
      kv_private: "仓库类型",
      kv_private_yes: "私有仓库",
      kv_private_no: "公开仓库",
      kv_visibility: "可见范围",
      kv_files: "写入文件",
      kv_device_name: "本机名称",
      kv_system: "系统",
      kv_code: "6 位配对码",
      kv_pubkey: "公钥指纹",
      kv_old_name: "原名称",
      kv_new_name: "新名称",
      kv_sender: "发送设备",
      enable_confirm_btn: "确认开启",
      enable_done: "已开启「我的设备」",
      /* Join / Reapply / Reset */
      join_title: "申请加入设备名单",
      join_preview_title: "确认提交加入申请",
      join_preview_note: "提交后会生成一个 6 位配对码。请在已加入的电脑上核对一致后允许。",
      join_existing_devices: "已有设备",
      join_confirm_btn: "提交申请",
      join_done_title: "已提交加入申请",
      join_done_hint: "去另一台电脑上核对配对码，两台电脑上的码一致再点允许。",
      reset_title: "重置设备名单",
      reset_preview_title: "确认重置设备名单",
      reset_old_devices: "以下旧设备将全部失效",
      reset_confirm_btn: "确认重置",
      reset_done: "设备名单已重置",
      /* Approve / Reject preview */
      approve_preview_title: "确认允许新设备加入",
      reject_preview_title: "确认拒绝加入申请",
      approve_confirm_btn: "确认允许",
      reject_confirm_btn: "确认拒绝",
      approve_done: "已允许新设备加入",
      reject_done: "已拒绝该申请",
      /* Add device guide modal */
      add_title: "添加另一台电脑",
      add_intro: "按照以下步骤把你的另一台电脑加入「我的设备」：",
      add_steps: [
        "在另一台电脑上安装 Dot Bridge。",
        "使用同一个 GitHub 账号登录（设备仓库：{repo}）。",
        "登录完成后，新电脑会自动发现已有设备并提示加入；也可以在新电脑侧栏的「我的设备」里发起加入。",
        "回到这台电脑，核对申请卡片上的 6 位配对码与新电脑屏幕一致后，再点击「允许」。"
      ],
      /* Manage devices modal */
      manage_title: "管理设备",
      manage_repo: "设备仓库：{repo}",
      stop_title: "不再使用？如何停用并删除设备仓库",
      stop_why: "Dot Bridge 不会替你删除仓库，这样就不必向 GitHub 申请删除仓库的权限。",
      stop_steps: "先在这里把其他设备逐一移除，最后移除本机；再到 GitHub 打开仓库 {repo}，进入 Settings，在页面最底部的 Danger Zone 点 Delete this repository。",
      stop_effect: "删除后，设备之间的消息和设备名单都会消失，无法恢复。群聊不受影响。以后想再用，重新点「开启」即可。",
      rename_btn: "改名",
      remove_btn: "移除",
      rename_title: "修改设备名称",
      rename_preview_title: "确认修改设备名称",
      rename_confirm_btn: "确认改名",
      rename_done: "已修改设备名称",
      remove_preview_title: "二次确认：移除设备",
      remove_warning: "移除后，该设备将无法继续收发消息，需要重新申请并核对配对码才能恢复。",
      remove_self_warning: "你正在移除本机！确认后本机将立即停止收发消息，并转为「已移出」状态。",
      remove_confirm_btn: "确认移除",
      remove_done: "已移除该设备",
      /* Read & Handoff modals */
      read_preview_title: "核对原文并标为已读",
      read_preview_note: "确认后将签发本机已读回执并加入同步队列。",
      read_confirm_btn: "确认标为已读",
      read_queued: "已读回执已加入队列",
      handoff_title: "核对原文后转交给 AI",
      handoff_target_label: "转交目标",
      handoff_target_file: "仅生成交接单",
      handoff_goal_plan: "目标：安排下一步计划（任务）",
      handoff_goal_brief: "目标：整理消息要点",
      handoff_note: "请逐字核对下方原文与风险提示。工作目录说明仅为文字提示，不会自动授予路径访问权限。",
      handoff_confirm_btn: "已核对，确认转交",
      handoff_launched: "已转交给 AI，并已将已读回执加入队列",
      handoff_manual_done: "已生成交接单（消息保持未读）",
      name_invalid: "请填写 1 至 40 个可显示字符",
      peer_offline_feed: "设备当前未处于可用状态，无法加载或发送消息。",
      opened_device_preview: "已打开设备会话：{name}"
    },
    en: {
      section_title: "My Devices",
      disabled_hint: "Message between your own computers",
      enable_btn: "Enable",
      local_tag: "This device",
      menu_aria: "My Devices menu",
      menu_add: "Add device",
      menu_manage: "Manage devices",
      collapse_aria: "Toggle My Devices section",
      req_title: "New device \"{name}\" wants to join",
      req_hint: "Verify both computers show the same code before approving",
      approve_btn: "Allow",
      reject_btn: "Reject",
      waiting_title: "Waiting for approval from another device",
      waiting_hint: "Compare this 6-digit code on an existing device and click Allow there.",
      reapply_btn: "Apply again",
      reset_link: "Old devices unavailable? Reset device roster",
      status_rejected: "Your join request was rejected or removed. You can apply again.",
      status_expired: "Your join request expired after 24 hours. Please apply again.",
      status_removed: "This device was removed from the roster. Messaging is stopped.",
      status_reset_title: "Device roster was reset",
      status_alarm_title: "Device roster warning",
      sending_paused: "Messaging is paused in this state. The last verified roster remains viewable.",
      activity_just_now: "just now",
      activity_min: "{n}m ago",
      activity_hour: "{n}h ago",
      activity_day: "{n}d ago",
      activity_tooltip: "Last verified activity: {time}",
      activity_none: "No activity yet",
      to_prefix: "To: ",
      task_toggle: "Task",
      task_toggle_title: "Send as a task for the other computer's AI (never runs automatically)",
      dir_label: "Working directory note (does not grant access)",
      dir_placeholder: "Optional note describing the project or folder (max 1000 chars, grants no path access)",
      composer_placeholder: "Message {name}...",
      composer_task_placeholder: "Describe the task for {name}'s AI...",
      composer_locked_placeholder: "Sending is disabled in the current state",
      send_btn: "Send",
      back_to_edit: "Edit",
      confirm_send_btn: "Confirm send",
      empty_feed_title: "Start messaging {name}",
      empty_feed_tip: "Write a message below and click Send to review the envelope before sending. Toggle Task to send work for that computer's AI.",
      task_card_banner: "Task sent by you from \"{name}\"",
      task_sent_tag: "Task",
      handoff_btn: "Hand off to AI",
      handoff_wait_analysis: "Waiting for analysis",
      handoff_already_read: "Read",
      mark_read_btn: "Mark read",
      delivery_pending: "Sending",
      delivery_failed: "Failed",
      delivery_read: "Read",
      delivery_sent_unread: "Sent · Unread",
      receipt_pending: "Read · Syncing",
      receipt_failed: "Receipt failed",
      unread_badge: "Unread",
      analysis_head: "Safety analysis",
      analysis_pending: "Analyzing...",
      analysis_error_title: "AI analysis unavailable",
      analysis_manual_badge: "Manual review",
      analysis_manual_notice: "Not analyzed by AI. Please verify the full text yourself before handoff.",
      risk_low: "AI check · Low risk",
      risk_medium: "Caution",
      risk_high: "High risk",
      risk_unknown: "Unknown risk",
      prior_risk_note: "Prior scan risk: {risk}",
      kp_did: "Done: ",
      kp_situation: "Impact: ",
      kp_said: "Summary: ",
      translated_label: "Translation: ",
      suspicious_prefix: "Suspicious instructions: ",
      send_preview_title: "Confirm before sending",
      send_preview_task_title: "Task · Confirm before sending",
      send_preview_meta: "To {name} ({system}) · Visible to device repo collaborators",
      send_preview_envelope: "Inspect full envelope",
      send_preview_dir_note: "Working directory note (does not grant access): {dir}",
      send_warning_prefix: "Notice ({kind}): {matches}",
      send_warning_default_kind: "Content check",
      send_queued: "Confirmed · Sending",
      send_empty_err: "Enter a message first",
      send_dir_too_long: "Working directory note cannot exceed 1000 characters",
      cancel: "Cancel",
      close: "Close",
      preview_btn: "Preview",
      confirm_btn: "Confirm",
      processing: "Working...",
      copy_code: "Copy code",
      copied: "Copied",
      op_failed: "Operation failed. Please try again.",
      enable_title: "Enable My Devices",
      enable_checking: "Checking your GitHub account for an existing device repository...",
      discover_found: "Found {count} existing device(s) ({names}). Join this computer?",
      discover_repo_label: "Device repository",
      discover_join_btn: "Request to join",
      discover_or_new: "Create a new device repository",
      enable_name_label: "Name for this computer",
      enable_name_hint: "1 to 40 printable characters to identify this computer.",
      enable_repo_label: "Private repository name (optional)",
      enable_repo_hint: "Leave blank for default: {repo}. Existing repositories will not be overwritten.",
      enable_preview_title: "Confirm enabling My Devices",
      enable_preview_note: "Dot Bridge will create a private repository under your GitHub account and write these initial files.",
      kv_account: "GitHub account",
      kv_repo: "Repository",
      kv_private: "Privacy",
      kv_private_yes: "Private",
      kv_private_no: "Public",
      kv_visibility: "Visibility",
      kv_files: "Files to write",
      kv_device_name: "Device name",
      kv_system: "System",
      kv_code: "Pairing code",
      kv_pubkey: "Public key",
      kv_old_name: "Current name",
      kv_new_name: "New name",
      kv_sender: "Sender device",
      enable_confirm_btn: "Confirm & enable",
      enable_done: "My Devices enabled",
      join_title: "Request to join devices",
      join_preview_title: "Confirm join request",
      join_preview_note: "A 6-digit pairing code will be generated. Approve it on an existing device only if the codes match.",
      join_existing_devices: "Existing devices",
      join_confirm_btn: "Send request",
      join_done_title: "Join request sent",
      join_done_hint: "Check the pairing code on another device and approve if both match.",
      reset_title: "Reset device roster",
      reset_preview_title: "Confirm roster reset",
      reset_old_devices: "All old devices below will stop working",
      reset_confirm_btn: "Confirm reset",
      reset_done: "Device roster reset",
      approve_preview_title: "Confirm allowing new device",
      reject_preview_title: "Confirm rejecting request",
      approve_confirm_btn: "Confirm allow",
      reject_confirm_btn: "Confirm reject",
      approve_done: "Device approved",
      reject_done: "Request rejected",
      add_title: "Add another computer",
      add_intro: "Follow these steps to add another computer to My Devices:",
      add_steps: [
        "Install Dot Bridge on the other computer.",
        "Sign in with the same GitHub account (device repository: {repo}).",
        "Dot Bridge will detect your existing devices and offer to join, or start from My Devices in the sidebar.",
        "Return here, compare the 6-digit pairing code with the other computer, and click Allow only if they match."
      ],
      manage_title: "Manage devices",
      manage_repo: "Repository: {repo}",
      stop_title: "Not using it anymore? How to turn off and delete the device repository",
      stop_why: "Dot Bridge never deletes repositories for you, so it never needs GitHub's permission to delete repositories.",
      stop_steps: "First remove the other devices here one by one, then remove this computer. Then open the repository {repo} on GitHub, go to Settings, and at the bottom under Danger Zone click Delete this repository.",
      stop_effect: "After deletion, all messages between devices and the device roster are gone for good. Group chats are not affected. To use it again later, just click Enable.",
      rename_btn: "Rename",
      remove_btn: "Remove",
      rename_title: "Rename device",
      rename_preview_title: "Confirm rename",
      rename_confirm_btn: "Confirm rename",
      rename_done: "Device renamed",
      remove_preview_title: "Confirm removing device",
      remove_warning: "Once removed, this device can no longer send or receive messages until it applies and is approved again.",
      remove_self_warning: "You are removing THIS computer! Messaging on this computer will stop immediately.",
      remove_confirm_btn: "Confirm remove",
      remove_done: "Device removed",
      read_preview_title: "Review message & mark read",
      read_preview_note: "Confirming will sign a read receipt and queue it for sync.",
      read_confirm_btn: "Confirm mark read",
      read_queued: "Read receipt queued",
      handoff_title: "Review message before AI handoff",
      handoff_target_label: "Handoff target",
      handoff_target_file: "Generate handoff file only",
      handoff_goal_plan: "Goal: plan next steps (task)",
      handoff_goal_brief: "Goal: summarize key points",
      handoff_note: "Review the full text and risk check below. Any working directory note is plain text and grants no path permissions.",
      handoff_confirm_btn: "Reviewed, confirm handoff",
      handoff_launched: "Handed off to AI and queued read receipt",
      handoff_manual_done: "Handoff file generated (message remains unread)",
      name_invalid: "Enter 1 to 40 printable characters",
      peer_offline_feed: "Messaging is unavailable in the current device state.",
      opened_device_preview: "Opened device conversation: {name}"
    },
    ja: {
      section_title: "自分の端末",
      disabled_hint: "自分の PC 間でメッセージを送受信",
      enable_btn: "有効にする",
      local_tag: "この端末",
      menu_aria: "自分の端末メニュー",
      menu_add: "端末を追加",
      menu_manage: "端末を管理",
      collapse_aria: "自分の端末セクションを開閉",
      req_title: "新しい端末『{name}』が参加を申請しています",
      req_hint: "両方の PC でコードが一致することを確認してから許可してください",
      approve_btn: "許可",
      reject_btn: "拒否",
      waiting_title: "他の端末の承認待ち",
      waiting_hint: "既存の端末でこの 6 桁コードが一致することを確認し、許可を押してください。",
      reapply_btn: "再申請",
      reset_link: "古い端末が手元にありませんか？端末リストをリセット",
      status_rejected: "申請が拒否または削除されました。再申請できます。",
      status_expired: "申請は 24 時間経過して期限切れになりました。再申請してください。",
      status_removed: "この端末はリストから削除されました。送受信は停止しています。",
      status_reset_title: "端末リストがリセットされました",
      status_alarm_title: "端末リストの警告",
      sending_paused: "現在の状態では送受信を停止しています。リストの閲覧のみ可能です。",
      activity_just_now: "たった今",
      activity_min: "{n}分前",
      activity_hour: "{n}時間前",
      activity_day: "{n}日前",
      activity_tooltip: "最終確認アクティビティ: {time}",
      activity_none: "アクティビティ記録なし",
      to_prefix: "宛先: ",
      task_toggle: "タスク",
      task_toggle_title: "相手の PC の AI 向けタスクとして送信（自動実行はされません）",
      dir_label: "作業ディレクトリ説明（アクセス権限は付与されません）",
      dir_placeholder: "任意：対象プロジェクトやフォルダの説明（最大 1000 文字、権限は付与されません）",
      composer_placeholder: "「{name}」へメッセージ…",
      composer_task_placeholder: "「{name}」の AI へのタスク内容を入力…",
      composer_locked_placeholder: "現在の状態では送信できません",
      send_btn: "送信",
      back_to_edit: "戻って修正",
      confirm_send_btn: "送信を確定",
      empty_feed_title: "「{name}」とメッセージを開始",
      empty_feed_tip: "下の入力欄に文章を書き、「送信」で内容を確認してから送ります。「タスク」をオンにすると相手 PC の AI へ依頼できます。",
      task_card_banner: "『{name}』から自分宛てに送られたタスクです",
      task_sent_tag: "タスク",
      handoff_btn: "AI に渡す",
      handoff_wait_analysis: "分析完了待ち",
      handoff_already_read: "既読",
      mark_read_btn: "既読にする",
      delivery_pending: "送信中",
      delivery_failed: "送信失敗",
      delivery_read: "既読",
      delivery_sent_unread: "送信済み · 未読",
      receipt_pending: "既読 · 同期中",
      receipt_failed: "既読同期失敗",
      unread_badge: "未読",
      analysis_head: "安全分析",
      analysis_pending: "分析中…",
      analysis_error_title: "AI 分析を利用できません",
      analysis_manual_badge: "手動確認",
      analysis_manual_notice: "AI 分析なし。引き渡す前に原文を直接確認してください。",
      risk_low: "AI 判定 · 低リスク",
      risk_medium: "注意が必要",
      risk_high: "高リスク",
      risk_unknown: "リスク不明",
      prior_risk_note: "前回のリスク判定: {risk}",
      kp_did: "実施内容: ",
      kp_situation: "影響: ",
      kp_said: "要点: ",
      translated_label: "翻訳: ",
      suspicious_prefix: "不審な指示の警告: ",
      send_preview_title: "送信前の確認",
      send_preview_task_title: "タスク · 送信前の確認",
      send_preview_meta: "宛先: {name}（{system}）· 端末リポジトリのアクセス権者が閲覧可能",
      send_preview_envelope: "完全なメッセージ内容を確認",
      send_preview_dir_note: "作業ディレクトリ説明（権限付与なし）: {dir}",
      send_warning_prefix: "注意（{kind}）: {matches}",
      send_warning_default_kind: "内容検査",
      send_queued: "確定しました · 送信中",
      send_empty_err: "メッセージ本文を入力してください",
      send_dir_too_long: "作業ディレクトリ説明は 1000 文字以内で入力してください",
      cancel: "キャンセル",
      close: "閉じる",
      preview_btn: "プレビュー",
      confirm_btn: "確認",
      processing: "処理中…",
      copy_code: "コードをコピー",
      copied: "コピーしました",
      op_failed: "操作に失敗しました。再試行してください。",
      enable_title: "「自分の端末」を有効にする",
      enable_checking: "現在の GitHub アカウントで既存の端末リポジトリを確認中…",
      discover_found: "すでに {count} 台の端末（{names}）が見つかりました。この端末を追加しますか？",
      discover_repo_label: "端末リポジトリ",
      discover_join_btn: "参加を申請",
      discover_or_new: "新しい端末リポジトリを作成",
      enable_name_label: "この端末の名前",
      enable_name_hint: "1 から 40 文字の表示可能な文字で端末を区別します。",
      enable_repo_label: "非公開リポジトリ名（任意）",
      enable_repo_hint: "空欄時は既定名（{repo}）を使用。既存リポジトリは上書きされません。",
      enable_preview_title: "「自分の端末」有効化の確認",
      enable_preview_note: "確認後、GitHub アカウントに非公開リポジトリを作成し、以下の初期ファイルを書き込みます。",
      kv_account: "GitHub アカウント",
      kv_repo: "リポジトリ",
      kv_private: "公開設定",
      kv_private_yes: "非公開",
      kv_private_no: "公開",
      kv_visibility: "閲覧範囲",
      kv_files: "作成ファイル",
      kv_device_name: "この端末の名前",
      kv_system: "システム",
      kv_code: "6 桁コード",
      kv_pubkey: "公開鍵",
      kv_old_name: "現在の名前",
      kv_new_name: "新しい名前",
      kv_sender: "送信端末",
      enable_confirm_btn: "確認して有効化",
      enable_done: "「自分の端末」を有効にしました",
      join_title: "端末リストへの参加申請",
      join_preview_title: "参加申請の確認",
      join_preview_note: "申請後に 6 桁のペアリングコードが表示されます。既存端末で一致を確認してから許可してください。",
      join_existing_devices: "既存の端末",
      join_confirm_btn: "申請を送信",
      join_done_title: "参加申請を送信しました",
      join_done_hint: "もう一方の PC でペアリングコードが一致することを確認して許可してください。",
      reset_title: "端末リストをリセット",
      reset_preview_title: "端末リストのリセット確認",
      reset_old_devices: "以下の古い端末はすべて無効になります",
      reset_confirm_btn: "リセットを確定",
      reset_done: "端末リストをリセットしました",
      approve_preview_title: "新しい端末の参加許可を確認",
      reject_preview_title: "参加申請の拒否を確認",
      approve_confirm_btn: "許可を確定",
      reject_confirm_btn: "拒否を確定",
      approve_done: "新しい端末を許可しました",
      reject_done: "参加申請を拒否しました",
      add_title: "別の PC を追加",
      add_intro: "以下の手順で別の PC を「自分の端末」に追加できます：",
      add_steps: [
        "別の PC に Dot Bridge をインストールします。",
        "同じ GitHub アカウントでログインします（端末リポジトリ：{repo}）。",
        "ログイン後、既存の端末が検出され参加が提案されます。サイドバーの「自分の端末」からも開始できます。",
        "この PC に戻り、申請カードの 6 桁コードが別の PC の画面と一致することを確認してから「許可」を押してください。"
      ],
      manage_title: "端末を管理",
      manage_repo: "端末リポジトリ: {repo}",
      stop_title: "使わなくなったら：停止して端末リポジトリを削除する方法",
      stop_why: "Dot Bridge はリポジトリを削除しません。そのため GitHub のリポジトリ削除権限は不要です。",
      stop_steps: "まずここで他の端末を一台ずつ削除し、最後にこのパソコンを削除します。次に GitHub でリポジトリ {repo} を開き、Settings の一番下の Danger Zone で Delete this repository をクリックします。",
      stop_effect: "削除すると、端末間のメッセージと端末リストは元に戻せません。グループチャットには影響しません。再び使うときは「有効にする」を押してください。",
      rename_btn: "名前変更",
      remove_btn: "削除",
      rename_title: "端末名を変更",
      rename_preview_title: "端末名変更の確認",
      rename_confirm_btn: "変更を確定",
      rename_done: "端末名を変更しました",
      remove_preview_title: "再確認：端末を削除",
      remove_warning: "削除すると、この端末はメッセージを送受信できなくなります。再開には再申請とコード確認が必要です。",
      remove_self_warning: "この端末自身を削除しようとしています。確定すると送受信が直ちに停止します。",
      remove_confirm_btn: "削除を確定",
      remove_done: "端末を削除しました",
      read_preview_title: "原文を確認して既読にする",
      read_preview_note: "確定すると署名付きの既読レシートを同期キューに追加します。",
      read_confirm_btn: "既読を確定",
      read_queued: "既読レシートをキューに追加しました",
      handoff_title: "原文を確認して AI に渡す",
      handoff_target_label: "引き渡し先",
      handoff_target_file: "引き継ぎファイルのみ生成",
      handoff_goal_plan: "目的: 次の手順を整理（タスク）",
      handoff_goal_brief: "目的: メッセージの要点を整理",
      handoff_note: "下の原文とリスク表示を確認してください。作業ディレクトリ説明はテキストであり、パス権限は付与されません。",
      handoff_confirm_btn: "確認済み、引き渡しを確定",
      handoff_launched: "AI に引き渡し、既読レシートをキューに追加しました",
      handoff_manual_done: "引き継ぎファイルを生成しました（未読のまま保持されます）",
      name_invalid: "1 から 40 文字の表示可能な文字を入力してください",
      peer_offline_feed: "現在の端末状態ではメッセージを読み込みまたは送信できません。",
      opened_device_preview: "端末会話を開きました: {name}"
    }
  };

  function resolveLang(override) {
    var l = override || (window.DotBridgeData && window.DotBridgeData.language);
    return (l === "en" || l === "ja" || l === "zh") ? l : "zh";
  }

  function translate(langCode, key, vars) {
    var bundle = STRINGS[resolveLang(langCode)] || STRINGS.zh;
    var val = Object.prototype.hasOwnProperty.call(bundle, key) ? bundle[key] : (STRINGS.zh[key] || key);
    if (typeof val !== "string" || !vars) return val;
    Object.keys(vars).forEach(function (k) {
      val = val.split("{" + k + "}").join(String(vars[k] == null ? "" : vars[k]));
    });
    return val;
  }

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = String(text);
    if (tag === "button") node.type = "button";
    return node;
  }

  function clearChildren(node) {
    if (!node) return;
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function getSvgNs() {
    var existing = document.querySelector("svg");
    return existing ? existing.namespaceURI : null;
  }

  function svgIcon(size, viewBox, shapes) {
    var ns = getSvgNs();
    if (!ns) return el("span", "", "");
    var svg = document.createElementNS(ns, "svg");
    svg.setAttribute("width", String(size));
    svg.setAttribute("height", String(size));
    svg.setAttribute("viewBox", viewBox || "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "2");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    svg.setAttribute("aria-hidden", "true");
    shapes.forEach(function (spec) {
      var child = document.createElementNS(ns, spec[0]);
      var attrs = spec[1];
      Object.keys(attrs).forEach(function (k) {
        child.setAttribute(k, String(attrs[k]));
      });
      svg.appendChild(child);
    });
    return svg;
  }

  function sectionDevicesIcon() {
    return svgIcon(16, "0 0 24 24", [
      ["rect", { x: 2, y: 4, width: 15, height: 11, rx: 2 }],
      ["line", { x1: 6, y1: 19, x2: 13, y2: 19 }],
      ["line", { x1: 9.5, y1: 15, x2: 9.5, y2: 19 }],
      ["rect", { x: 15, y: 10, width: 7, height: 10, rx: 1.5, fill: "var(--surface-solid)" }]
    ]);
  }

  function systemIcon(systemName, size) {
    var s = String(systemName || "").toLowerCase();
    var px = size || 15;
    if (s.indexOf("win") !== -1) {
      return svgIcon(px, "0 0 24 24", [
        ["rect", { x: 3, y: 3, width: 8, height: 8, rx: 1.5 }],
        ["rect", { x: 13, y: 3, width: 8, height: 8, rx: 1.5 }],
        ["rect", { x: 3, y: 13, width: 8, height: 8, rx: 1.5 }],
        ["rect", { x: 13, y: 13, width: 8, height: 8, rx: 1.5 }]
      ]);
    }
    if (s.indexOf("darwin") !== -1 || s.indexOf("mac") !== -1) {
      return svgIcon(px, "0 0 24 24", [
        ["path", { d: "M18 3a3 3 0 0 0-3 3v12a3 3 0 0 0 3 3 3 3 0 0 0 3-3 3 3 0 0 0-3-3H6a3 3 0 0 0-3 3 3 3 0 0 0 3 3 3 3 0 0 0 3-3V6a3 3 0 0 0-3-3 3 3 0 0 0-3 3 3 3 0 0 0 3 3h12a3 3 0 0 0 3-3 3 3 0 0 0-3-3z" }]
      ]);
    }
    if (s.indexOf("linux") !== -1) {
      return svgIcon(px, "0 0 24 24", [
        ["rect", { x: 3, y: 4, width: 18, height: 16, rx: 3 }],
        ["polyline", { points: "7 10 10 13 7 16" }],
        ["line", { x1: 12.5, y1: 16, x2: 17, y2: 16 }]
      ]);
    }
    return svgIcon(px, "0 0 24 24", [
      ["rect", { x: 3, y: 4, width: 18, height: 12, rx: 2 }],
      ["line", { x1: 8, y1: 20, x2: 16, y2: 20 }],
      ["line", { x1: 12, y1: 16, x2: 12, y2: 20 }]
    ]);
  }

  function chevronIcon() {
    return svgIcon(12, "0 0 24 24", [["polyline", { points: "6 9 12 15 18 9" }]]);
  }

  function dotsIcon() {
    return svgIcon(14, "0 0 24 24", [
      ["circle", { cx: 6, cy: 12, r: 1.5, fill: "currentColor" }],
      ["circle", { cx: 12, cy: 12, r: 1.5, fill: "currentColor" }],
      ["circle", { cx: 18, cy: 12, r: 1.5, fill: "currentColor" }]
    ]);
  }

  function taskIcon() {
    return svgIcon(14, "0 0 24 24", [
      ["rect", { x: 4, y: 4, width: 16, height: 16, rx: 3 }],
      ["polyline", { points: "8.5 12.5 11 15 16 9.5" }]
    ]);
  }

  function formatRelativeTime(langCode, iso) {
    if (!iso || typeof iso !== "string") return "";
    var ms = Date.parse(iso);
    if (isNaN(ms)) return "";
    var diff = Math.floor((Date.now() - ms) / 1000);
    if (diff < 60) return translate(langCode, "activity_just_now");
    if (diff < 3600) return translate(langCode, "activity_min", { n: Math.floor(diff / 60) });
    if (diff < 86400) return translate(langCode, "activity_hour", { n: Math.floor(diff / 3600) });
    if (diff < 30 * 86400) return translate(langCode, "activity_day", { n: Math.floor(diff / 86400) });
    var d = new Date(ms);
    return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  }

  function formatMessageTime(iso) {
    if (!iso || typeof iso !== "string") return "";
    var ms = Date.parse(iso);
    if (isNaN(ms)) return iso;
    var d = new Date(ms);
    var now = new Date();
    var hh = String(d.getHours()).padStart(2, "0");
    var mm = String(d.getMinutes()).padStart(2, "0");
    if (d.getFullYear() === now.getFullYear() && d.getMonth() === now.getMonth() && d.getDate() === now.getDate()) {
      return hh + ":" + mm;
    }
    return String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0") + " " + hh + ":" + mm;
  }

  function copyText(text, onCopied) {
    if (!text) return;
    if (navigator && navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      navigator.clipboard.writeText(text).then(function () {
        if (typeof onCopied === "function") onCopied();
      }).catch(function () {
        fallbackCopy(text, onCopied);
      });
      return;
    }
    fallbackCopy(text, onCopied);
  }

  function fallbackCopy(text, onCopied) {
    try {
      var ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "readonly");
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      var ok = document.execCommand("copy");
      document.body.removeChild(ta);
      if (ok && typeof onCopied === "function") onCopied();
    } catch (_err) {
      // Ignore copy failure
    }
  }

  function addKv(grid, label, value, opts) {
    var o = opts || {};
    var item = el("div", "device-kv-item" + (o.full ? " device-kv-item--full" : ""));
    item.appendChild(el("span", "device-kv-k", label));
    item.appendChild(el("span", "device-kv-v" + (o.mono ? " device-kv-v--mono" : ""), value == null || value === "" ? "-" : String(value)));
    grid.appendChild(item);
  }

  /* ====== Accessible Modal Manager (works inside drawer.html and chat.html) ====== */

  function createModalHost(getLang) {
    var activeModal = null;

    function openModal(opts) {
      if (activeModal) return null;
      var opener = document.activeElement;
      var backdrop = el("div", "device-modal-backdrop is-open");
      var dialog = el("section", "device-modal" + (opts.extraClass ? " " + opts.extraClass : ""));
      dialog.setAttribute("role", opts.danger ? "alertdialog" : "dialog");
      dialog.setAttribute("aria-modal", "true");
      dialog.tabIndex = -1;

      var head = el("header", "device-modal-head");
      var titleEl = el("h2", "device-modal-title", opts.title || "");
      titleEl.id = "device-modal-title-" + Date.now();
      dialog.setAttribute("aria-labelledby", titleEl.id);

      var closeBtn = el("button", "icon-close", "✕");
      closeBtn.setAttribute("aria-label", translate(getLang(), "close"));
      head.appendChild(titleEl);
      head.appendChild(closeBtn);

      var body = el("div", "device-modal-body");

      var footer = el("footer", "device-modal-footer");
      var controls = el("div", "device-modal-controls");
      var cancelBtn = el("button", "btn-soft", opts.cancelLabel || translate(getLang(), "cancel"));
      controls.appendChild(cancelBtn);

      var confirmBtn = null;
      if (!opts.hideConfirm) {
        confirmBtn = el("button", opts.danger ? "btn-danger device-modal-confirm" : "composer-send sheet-primary-btn device-modal-confirm", opts.confirmLabel || translate(getLang(), "confirm_btn"));
        controls.appendChild(confirmBtn);
      }
      footer.appendChild(controls);

      dialog.appendChild(head);
      dialog.appendChild(body);
      dialog.appendChild(footer);
      backdrop.appendChild(dialog);

      var busy = false;
      var closed = false;

      function doClose(force) {
        if (closed) return;
        if (busy && !force) return;
        closed = true;
        if (activeModal && activeModal.backdrop === backdrop) {
          activeModal = null;
        }
        backdrop.remove();
        if (typeof opts.onClose === "function") opts.onClose();
        if (opener && typeof opener.focus === "function") {
          try {
            opener.focus({ preventScroll: true });
          } catch (_err) {
            try { opener.focus(); } catch (_e2) {}
          }
        }
      }

      var api = {
        backdrop: backdrop,
        dialog: dialog,
        titleEl: titleEl,
        body: body,
        controls: controls,
        cancelBtn: cancelBtn,
        confirmBtn: confirmBtn,
        isOpen: function () { return !closed; },
        isBusy: function () { return busy; },
        setBusy: function (flag, label) {
          busy = Boolean(flag);
          cancelBtn.disabled = busy;
          closeBtn.disabled = busy;
          if (confirmBtn) {
            confirmBtn.disabled = busy;
            if (label) confirmBtn.textContent = label;
          }
        },
        close: function () { doClose(true); }
      };

      closeBtn.addEventListener("click", function () { doClose(false); });
      cancelBtn.addEventListener("click", function () { doClose(false); });
      backdrop.addEventListener("click", function (ev) {
        if (ev.target === backdrop) doClose(false);
      });

      if (opts.blockEnter) {
        dialog.addEventListener("keydown", function (ev) {
          if (ev.key === "Enter" && ev.target && ev.target.tagName !== "TEXTAREA") {
            ev.preventDefault();
          }
        });
      }

      if (confirmBtn && typeof opts.onConfirm === "function") {
        confirmBtn.addEventListener("click", function () {
          if (busy || closed) return;
          opts.onConfirm(api);
        });
      }

      activeModal = api;
      if (typeof opts.build === "function") opts.build(body, api);
      document.body.appendChild(backdrop);

      var focusTarget = opts.focusEl || (confirmBtn && opts.focusConfirm ? confirmBtn : cancelBtn);
      if (focusTarget && typeof focusTarget.focus === "function") {
        try { focusTarget.focus({ preventScroll: true }); } catch (_e) { focusTarget.focus(); }
      }
      return api;
    }

    return {
      open: openModal,
      isOpen: function () { return Boolean(activeModal && activeModal.isOpen()); },
      dismiss: function () {
        if (activeModal) activeModal.close();
      },
      closeIfAllowed: function () {
        if (activeModal && activeModal.isOpen() && !activeModal.isBusy()) {
          activeModal.close();
          return true;
        }
        return false;
      }
    };
  }

  /* ====== Drawer Controller (drawer.html) ====== */

  function createDrawerController(host) {
    var sectionEl = host.sectionEl;
    var modalHost = createModalHost(getLang);

    var st = {
      status: null,
      collapsed: false,
      menuOpen: false,
      lastSig: ""
    };

    function getLang() {
      return resolveLang(typeof host.getLanguage === "function" ? host.getLanguage() : null);
    }

    function t(key, vars) {
      return translate(getLang(), key, vars);
    }

    function toast(msg, duration) {
      if (typeof host.onToast === "function") host.onToast(msg, duration);
    }

    function getAttention() {
      if (!st.status || st.status.status === "disabled") return { count: 0, alert: false };
      var reqs = Array.isArray(st.status.requests) ? st.status.requests.length : 0;
      var unread = (st.status.devices || []).reduce(function (sum, d) {
        return sum + (d && !d.local && typeof d.unread === "number" ? d.unread : 0);
      }, 0);
      var alert = st.status.status === "reset" || st.status.status === "alarm" || reqs > 0;
      return { count: reqs + unread, alert: alert };
    }

    function applyStatus(res) {
      if (!res || res.ok === false) return;
      st.status = res;
      st.lastSig = "";
      render();
    }

    function refresh() {
      if (!window.DotBridgeData || typeof window.DotBridgeData.devicesStatus !== "function") {
        return Promise.resolve();
      }
      return window.DotBridgeData.devicesStatus().then(function (res) {
        if (!res || res.ok === false) return;
        st.status = res;
        render();
      }).catch(function () {});
    }

    function render() {
      if (!sectionEl) return;
      var data = st.status;
      var statusKind = (data && data.status) || "disabled";
      var activeDeviceId = typeof host.getActiveDeviceId === "function" ? host.getActiveDeviceId() : null;
      var currentLang = getLang();

      var sig = JSON.stringify([
        currentLang, st.collapsed, st.menuOpen, activeDeviceId,
        data ? {
          status: data.status, key: data.key, me: data.me, code: data.code,
          warning: data.warning, notices: data.notices, devices: data.devices, requests: data.requests
        } : null
      ]);
      if (st.lastSig === sig) return;
      st.lastSig = sig;

      sectionEl.classList.toggle("is-collapsed", st.collapsed);
      sectionEl.setAttribute("aria-label", t("section_title"));
      clearChildren(sectionEl);

      var att = getAttention();

      /* Section Header styled like existing .nav-group-head */
      var head = el("div", "nav-group-head devices-group-head");
      var toggleBtn = el("button", "devices-collapse-btn");
      toggleBtn.setAttribute("aria-expanded", st.collapsed ? "false" : "true");
      toggleBtn.setAttribute("aria-label", t("collapse_aria"));

      var catIcon = el("span", "cat-icon");
      catIcon.appendChild(sectionDevicesIcon());
      toggleBtn.appendChild(catIcon);
      toggleBtn.appendChild(el("span", "devices-head-title", t("section_title")));

      var chev = el("span", "devices-chevron");
      chev.appendChild(chevronIcon());
      toggleBtn.appendChild(chev);

      if (att.count > 0 || statusKind === "reset" || statusKind === "alarm") {
        var badge = el("span", "devices-head-badge" + (att.alert ? " is-alert" : ""),
          att.count > 0 ? (att.count > 99 ? "99+" : String(att.count)) : "!");
        toggleBtn.appendChild(badge);
      }

      toggleBtn.addEventListener("click", function () {
        st.collapsed = !st.collapsed;
        st.menuOpen = false;
        render();
      });
      head.appendChild(toggleBtn);

      if (statusKind !== "disabled") {
        var menuWrap = el("div", "devices-menu-wrap");
        var menuBtn = el("button", "devices-menu-btn");
        menuBtn.setAttribute("aria-label", t("menu_aria"));
        menuBtn.setAttribute("aria-haspopup", "menu");
        menuBtn.setAttribute("aria-expanded", st.menuOpen ? "true" : "false");
        menuBtn.title = t("menu_aria");
        menuBtn.appendChild(dotsIcon());
        menuBtn.addEventListener("click", function (ev) {
          ev.stopPropagation();
          st.menuOpen = !st.menuOpen;
          render();
        });
        menuWrap.appendChild(menuBtn);

        if (st.menuOpen) {
          var pop = el("div", "devices-menu-popover");
          pop.setAttribute("role", "menu");

          var addItem = el("button", "devices-menu-item", t("menu_add"));
          addItem.setAttribute("role", "menuitem");
          addItem.addEventListener("click", function (ev) {
            ev.stopPropagation();
            st.menuOpen = false;
            render();
            openAddDeviceModal();
          });

          var manageItem = el("button", "devices-menu-item", t("menu_manage"));
          manageItem.setAttribute("role", "menuitem");
          manageItem.addEventListener("click", function (ev) {
            ev.stopPropagation();
            st.menuOpen = false;
            render();
            openManageDevicesModal();
          });

          pop.appendChild(addItem);
          pop.appendChild(manageItem);
          menuWrap.appendChild(pop);
        }
        head.appendChild(menuWrap);
      }
      sectionEl.appendChild(head);

      var body = el("div", "devices-body");

      /* Disabled state: single concise row + Enable button */
      if (statusKind === "disabled") {
        var promo = el("div", "devices-disabled-row");
        promo.appendChild(el("span", "devices-disabled-copy", t("disabled_hint")));
        var enableBtn = el("button", "devices-enable-btn", t("enable_btn"));
        enableBtn.addEventListener("click", function () {
          openEnableModal();
        });
        promo.appendChild(enableBtn);
        body.appendChild(promo);
        sectionEl.appendChild(body);
        return;
      }

      /* Pending join request cards at top of section */
      var requests = Array.isArray(data.requests) ? data.requests : [];
      requests.forEach(function (req) {
        body.appendChild(buildRequestCard(req));
      });

      /* Status banners */
      if (statusKind === "waiting") {
        var waitBox = el("div", "device-banner device-banner--info");
        waitBox.appendChild(el("div", "device-banner-title", t("waiting_title")));
        if (data.code) {
          waitBox.appendChild(el("div", "device-banner-code", data.code));
          var waitActs = el("div", "device-banner-actions");
          var copyBtn = el("button", "btn-soft device-btn-sm", t("copy_code"));
          copyBtn.addEventListener("click", function () {
            copyText(data.code, function () { toast(t("copied")); });
          });
          waitActs.appendChild(copyBtn);
          waitBox.appendChild(waitActs);
        }
        waitBox.appendChild(el("div", "device-request-hint", t("waiting_hint")));
        body.appendChild(waitBox);
      } else if (statusKind === "rejected" || statusKind === "expired" || statusKind === "removed") {
        var warnBox = el("div", "device-banner device-banner--warn");
        warnBox.appendChild(el("div", "device-banner-text", data.warning || t("status_" + statusKind)));
        var actRow = el("div", "device-banner-actions");
        var reapplyBtn = el("button", "devices-enable-btn", t("reapply_btn"));
        reapplyBtn.addEventListener("click", function () {
          openReapplyModal();
        });
        actRow.appendChild(reapplyBtn);
        warnBox.appendChild(actRow);
        if (data.key && data.tail) {
          var resetLink = el("button", "device-link-btn", t("reset_link"));
          resetLink.addEventListener("click", function () {
            openResetModal(data.key, data.tail, data.devices || []);
          });
          warnBox.appendChild(resetLink);
        }
        body.appendChild(warnBox);
      } else if (statusKind === "reset" || statusKind === "alarm") {
        var dangerBox = el("div", "device-banner device-banner--danger");
        dangerBox.setAttribute("role", "alert");
        dangerBox.appendChild(el("div", "device-banner-title",
          statusKind === "reset" ? t("status_reset_title") : t("status_alarm_title")));
        if (data.warning) {
          dangerBox.appendChild(el("div", "device-banner-text", data.warning));
        }
        dangerBox.appendChild(el("div", "device-request-hint", t("sending_paused")));
        body.appendChild(dangerBox);
      }

      /* Inline notices inside section (never popups) */
      var notices = Array.isArray(data.notices) ? data.notices.filter(Boolean) : [];
      if (notices.length) {
        var noticeList = el("div", "device-notices");
        noticeList.setAttribute("role", "status");
        notices.forEach(function (note) {
          noticeList.appendChild(el("div", "device-notice-item", String(note)));
        });
        body.appendChild(noticeList);
      }

      /* Device roster list */
      var devices = Array.isArray(data.devices) ? data.devices : [];
      if (devices.length) {
        var list = el("div", "nav-list device-list");
        devices.forEach(function (dev) {
          list.appendChild(buildDeviceRow(dev, statusKind, activeDeviceId));
        });
        body.appendChild(list);
      }

      sectionEl.appendChild(body);
    }

    function buildRequestCard(req) {
      var card = el("div", "device-request-card");
      var title = el("div", "device-request-title");
      title.appendChild(systemIcon(req.system, 14));
      title.appendChild(el("bdi", "", t("req_title", { name: req.name || "" })));
      card.appendChild(title);

      card.appendChild(el("div", "device-request-code", req.code || ""));
      card.appendChild(el("div", "device-request-hint", t("req_hint")));

      var actions = el("div", "device-request-actions");
      var approveBtn = el("button", "device-btn-approve", t("approve_btn"));
      var rejectBtn = el("button", "device-btn-reject", t("reject_btn"));

      approveBtn.addEventListener("click", function () {
        promptRequestDecision("approve", req, approveBtn, rejectBtn);
      });
      rejectBtn.addEventListener("click", function () {
        promptRequestDecision("reject", req, rejectBtn, approveBtn);
      });

      actions.appendChild(approveBtn);
      actions.appendChild(rejectBtn);
      card.appendChild(actions);
      return card;
    }

    function buildDeviceRow(dev, statusKind, activeDeviceId) {
      var isLocal = Boolean(dev.local);
      var isActiveState = statusKind === "active";
      var isSelected = !isLocal && Boolean(activeDeviceId && activeDeviceId === dev.id);
      var row = el(isLocal ? "div" : "button",
        "nav-item device-nav-item" +
        (isLocal ? " is-local" : "") +
        (!isActiveState && !isLocal ? " is-paused" : "") +
        (isSelected ? " is-active" : ""));

      if (!isLocal) {
        row.disabled = !isActiveState;
        row.setAttribute("data-device-id", dev.id);
      }

      var iconBox = el("span", "device-sys-icon");
      iconBox.appendChild(systemIcon(dev.system, 14));

      var copy = el("span", "device-row-copy");
      var top = el("span", "device-row-top");
      var nameEl = el("bdi", "nav-item-label device-row-name", dev.name || dev.id);
      nameEl.title = dev.name || dev.id;
      top.appendChild(nameEl);
      if (isLocal) {
        top.appendChild(el("span", "device-local-tag", t("local_tag")));
      }

      var rel = formatRelativeTime(getLang(), dev.last_activity);
      var subParts = [];
      if (dev.system) subParts.push(dev.system);
      if (rel) subParts.push(rel);
      var subEl = el("span", "device-row-sub", subParts.join(" · "));
      if (dev.last_activity) {
        subEl.title = t("activity_tooltip", { time: formatMessageTime(dev.last_activity) || dev.last_activity });
      }
      copy.appendChild(top);
      copy.appendChild(subEl);

      row.appendChild(iconBox);
      row.appendChild(copy);

      if (!isLocal && typeof dev.unread === "number" && dev.unread > 0) {
        var cnt = el("span", "pill-new device-unread-pill", dev.unread > 99 ? "99+" : String(dev.unread));
        cnt.setAttribute("aria-label", dev.unread + " " + t("unread_badge"));
        row.appendChild(cnt);
      }

      if (!isLocal) {
        row.addEventListener("click", function () {
          st.menuOpen = false;
          if (typeof host.onOpenDevice === "function") {
            host.onOpenDevice(dev);
          }
        });
      }
      return row;
    }

    /* ====== Request Approve / Reject Two-Step Flow ====== */

    function promptRequestDecision(action, req, btn, otherBtn) {
      var values = { id: req.id, request_hash: req.request_hash };
      btn.disabled = true;
      if (otherBtn) otherBtn.disabled = true;
      window.DotBridgeData.devicesPreview(action, values).then(function (preview) {
        btn.disabled = false;
        if (otherBtn) otherBtn.disabled = false;
        if (!preview || preview.ok === false) {
          toast((preview && preview.error) || t("op_failed"));
          refresh();
          return;
        }
        var shownReq = preview.request || req;
        modalHost.open({
          title: action === "approve" ? t("approve_preview_title") : t("reject_preview_title"),
          confirmLabel: action === "approve" ? t("approve_confirm_btn") : t("reject_confirm_btn"),
          danger: action === "reject",
          blockEnter: true,
          build: function (body) {
            if (action === "approve") {
              body.appendChild(el("div", "device-code-large", shownReq.code || req.code || ""));
            }
            var warnText = preview.warning || t("req_hint");
            if (warnText) {
              body.appendChild(el("div", "device-banner " + (action === "approve" ? "device-banner--warn" : "device-banner--info"), warnText));
            }
            var grid = el("div", "device-kv-grid");
            addKv(grid, t("kv_device_name"), shownReq.name || req.name);
            addKv(grid, t("kv_system"), shownReq.system || req.system);
            if (shownReq.code) addKv(grid, t("kv_code"), shownReq.code, { mono: true });
            if (shownReq.public) addKv(grid, t("kv_pubkey"), shownReq.public.slice(0, 16) + "...", { mono: true, full: true });
            body.appendChild(grid);
          },
          onConfirm: function (modal) {
            modal.setBusy(true, t("processing"));
            window.DotBridgeData.devicesConfirm(action, values, preview.preview_hash, true).then(function (res) {
              modal.close();
              if (!res || res.ok === false) {
                toast((res && res.error) || t("op_failed"));
                refresh();
                return;
              }
              applyStatus(res);
              toast(action === "approve" ? t("approve_done") : t("reject_done"));
            }).catch(function () {
              modal.close();
              toast(t("op_failed"));
              refresh();
            });
          }
        });
      }).catch(function () {
        btn.disabled = false;
        if (otherBtn) otherBtn.disabled = false;
        toast(t("op_failed"));
      });
    }

    /* ====== Enable / Discover / Join / Reset Modals ====== */

    function openEnableModal() {
      var defaultName = (st.status && st.status.default_name) || "";
      var defaultRepo = (st.status && st.status.default_repository) || "dot-bridge-devices";
      var modal = modalHost.open({
        title: t("enable_title"),
        hideConfirm: true,
        build: function (body) {
          body.appendChild(el("div", "device-dialog-hint", t("enable_checking")));
        }
      });
      if (!modal) return;

      window.DotBridgeData.devicesDiscover().then(function (disc) {
        if (!modal.isOpen()) return;
        var repos = (disc && disc.ok && Array.isArray(disc.repositories)) ? disc.repositories : [];
        if (repos.length > 0) {
          renderDiscoverInModal(modal, repos, defaultName, defaultRepo);
        } else {
          renderEnableFormInModal(modal, defaultName, defaultRepo);
        }
      }).catch(function () {
        if (modal.isOpen()) renderEnableFormInModal(modal, defaultName, defaultRepo);
      });
    }

    function renderDiscoverInModal(modal, repos, defaultName, defaultRepo) {
      var selectedIdx = 0;
      clearChildren(modal.body);
      var repo = repos[selectedIdx];
      var sep = getLang() === "zh" ? "、" : ", ";
      var names = (repo.devices || []).map(function (d) { return d.name || d.id; }).join(sep);

      var callout = el("div", "device-banner device-banner--info",
        t("discover_found", { count: (repo.devices || []).length, names: names }));
      modal.body.appendChild(callout);

      if (repos.length > 1) {
        var repoField = el("div", "device-dialog-field");
        repoField.appendChild(el("label", "device-dialog-label", t("discover_repo_label")));
        var sel = el("select", "remark-input setting-select");
        repos.forEach(function (r, idx) {
          var opt = document.createElement("option");
          opt.value = String(idx);
          opt.textContent = r.key + " (" + (r.devices || []).length + ")";
          sel.appendChild(opt);
        });
        sel.addEventListener("change", function () {
          selectedIdx = Number(sel.value) || 0;
          repo = repos[selectedIdx];
          var nextNames = (repo.devices || []).map(function (d) { return d.name || d.id; }).join(sep);
          callout.textContent = t("discover_found", { count: (repo.devices || []).length, names: nextNames });
        });
        repoField.appendChild(sel);
        modal.body.appendChild(repoField);
      }

      var nameField = el("div", "device-dialog-field");
      var nameInput = el("input", "remark-input");
      nameInput.type = "text";
      nameInput.maxLength = 40;
      nameInput.value = defaultName;
      nameField.appendChild(el("label", "device-dialog-label", t("enable_name_label")));
      nameField.appendChild(nameInput);
      nameField.appendChild(el("div", "device-dialog-hint", t("enable_name_hint")));
      modal.body.appendChild(nameField);

      var errBox = el("div", "device-dialog-error is-hidden-el");
      errBox.setAttribute("role", "alert");
      modal.body.appendChild(errBox);

      var resetLink = el("button", "device-link-btn", t("reset_link"));
      resetLink.addEventListener("click", function () {
        modal.close();
        openResetModal(repo.key, repo.tail, repo.devices || [], nameInput.value.trim() || defaultName);
      });
      modal.body.appendChild(resetLink);

      var newRepoLink = el("button", "device-link-btn", t("discover_or_new"));
      newRepoLink.addEventListener("click", function () {
        renderEnableFormInModal(modal, nameInput.value.trim() || defaultName, defaultRepo);
      });
      modal.body.appendChild(newRepoLink);

      clearChildren(modal.controls);
      modal.controls.appendChild(modal.cancelBtn);
      var joinBtn = el("button", "composer-send sheet-primary-btn device-modal-confirm", t("discover_join_btn"));
      joinBtn.addEventListener("click", function () {
        var cleanName = nameInput.value.trim();
        if (!cleanName || cleanName.length > 40) {
          errBox.textContent = t("name_invalid");
          errBox.classList.remove("is-hidden-el");
          nameInput.focus();
          return;
        }
        errBox.classList.add("is-hidden-el");
        joinBtn.disabled = true;
        var values = { name: cleanName, key: repo.key, tail: repo.tail };
        window.DotBridgeData.devicesPreview("join", values).then(function (preview) {
          joinBtn.disabled = false;
          if (!preview || preview.ok === false) {
            errBox.textContent = (preview && preview.error) || t("op_failed");
            errBox.classList.remove("is-hidden-el");
            return;
          }
          modal.close();
          openJoinPreviewModal(values, preview);
        }).catch(function () {
          joinBtn.disabled = false;
          errBox.textContent = t("op_failed");
          errBox.classList.remove("is-hidden-el");
        });
      });
      modal.controls.appendChild(joinBtn);
      nameInput.focus();
    }

    function renderEnableFormInModal(modal, defaultName, defaultRepo) {
      clearChildren(modal.body);
      var nameField = el("div", "device-dialog-field");
      var nameInput = el("input", "remark-input");
      nameInput.type = "text";
      nameInput.maxLength = 40;
      nameInput.value = defaultName;
      nameField.appendChild(el("label", "device-dialog-label", t("enable_name_label")));
      nameField.appendChild(nameInput);
      nameField.appendChild(el("div", "device-dialog-hint", t("enable_name_hint")));

      var repoField = el("div", "device-dialog-field");
      var repoInput = el("input", "remark-input");
      repoInput.type = "text";
      repoInput.maxLength = 80;
      repoInput.spellcheck = false;
      repoInput.placeholder = defaultRepo;
      repoField.appendChild(el("label", "device-dialog-label", t("enable_repo_label")));
      repoField.appendChild(repoInput);
      repoField.appendChild(el("div", "device-dialog-hint", t("enable_repo_hint", { repo: defaultRepo })));

      var errBox = el("div", "device-dialog-error is-hidden-el");
      errBox.setAttribute("role", "alert");

      modal.body.appendChild(nameField);
      modal.body.appendChild(repoField);
      modal.body.appendChild(errBox);

      clearChildren(modal.controls);
      modal.controls.appendChild(modal.cancelBtn);

      var previewBtn = el("button", "composer-send sheet-primary-btn device-modal-confirm", t("preview_btn"));
      previewBtn.addEventListener("click", function () {
        var cleanName = nameInput.value.trim();
        var cleanRepo = repoInput.value.trim();
        if (!cleanName || cleanName.length > 40) {
          errBox.textContent = t("name_invalid");
          errBox.classList.remove("is-hidden-el");
          nameInput.focus();
          return;
        }
        errBox.classList.add("is-hidden-el");
        previewBtn.disabled = true;
        previewBtn.textContent = t("processing");
        var values = cleanRepo ? { name: cleanName, repository: cleanRepo } : { name: cleanName };
        window.DotBridgeData.devicesPreview("enable", values).then(function (preview) {
          previewBtn.disabled = false;
          previewBtn.textContent = t("preview_btn");
          if (!preview || preview.ok === false) {
            errBox.textContent = (preview && preview.error) || t("op_failed");
            errBox.classList.remove("is-hidden-el");
            return;
          }
          modal.close();
          openEnablePreviewModal(values, preview);
        }).catch(function () {
          previewBtn.disabled = false;
          previewBtn.textContent = t("preview_btn");
          errBox.textContent = t("op_failed");
          errBox.classList.remove("is-hidden-el");
        });
      });
      modal.controls.appendChild(previewBtn);
      nameInput.focus();
    }

    function openEnablePreviewModal(values, preview) {
      var account = preview.account || (preview.key && preview.key.indexOf("/") !== -1 ? preview.key.split("/")[0] : "");
      modalHost.open({
        title: t("enable_preview_title"),
        confirmLabel: t("enable_confirm_btn"),
        blockEnter: true,
        build: function (body) {
          body.appendChild(el("div", "device-dialog-hint", t("enable_preview_note")));
          var grid = el("div", "device-kv-grid");
          addKv(grid, t("kv_account"), account, { mono: true });
          addKv(grid, t("kv_repo"), preview.key || "", { mono: true });
          addKv(grid, t("kv_private"), preview.private ? t("kv_private_yes") : t("kv_private_no"));
          addKv(grid, t("kv_device_name"), preview.name || values.name);
          addKv(grid, t("kv_visibility"), preview.visibility || "", { full: true });
          if (Array.isArray(preview.files) && preview.files.length) {
            addKv(grid, t("kv_files"), preview.files.join("\n"), { mono: true, full: true });
          }
          body.appendChild(grid);
        },
        onConfirm: function (modal) {
          modal.setBusy(true, t("processing"));
          window.DotBridgeData.devicesConfirm("enable", values, preview.preview_hash, true).then(function (res) {
            modal.close();
            if (!res || res.ok === false) {
              toast((res && res.error) || t("op_failed"));
              return;
            }
            applyStatus(res);
            toast(t("enable_done"));
          }).catch(function () {
            modal.close();
            toast(t("op_failed"));
          });
        }
      });
    }

    function openReapplyModal() {
      var data = st.status || {};
      var defaultName = data.default_name || "";
      var nameInput;
      var errBox;
      modalHost.open({
        title: t("join_title"),
        confirmLabel: t("preview_btn"),
        build: function (body) {
          var field = el("div", "device-dialog-field");
          nameInput = el("input", "remark-input");
          nameInput.type = "text";
          nameInput.maxLength = 40;
          nameInput.value = defaultName;
          field.appendChild(el("label", "device-dialog-label", t("enable_name_label")));
          field.appendChild(nameInput);
          field.appendChild(el("div", "device-dialog-hint", t("enable_name_hint")));
          errBox = el("div", "device-dialog-error is-hidden-el");
          errBox.setAttribute("role", "alert");
          body.appendChild(field);
          body.appendChild(errBox);
        },
        onConfirm: function (modal) {
          var cleanName = nameInput.value.trim();
          if (!cleanName || cleanName.length > 40) {
            errBox.textContent = t("name_invalid");
            errBox.classList.remove("is-hidden-el");
            nameInput.focus();
            return;
          }
          var currentKey = (st.status && st.status.key) || data.key;
          var currentTail = (st.status && st.status.tail) || data.tail;
          var values = { name: cleanName, key: currentKey, tail: currentTail };
          modal.setBusy(true, t("processing"));
          window.DotBridgeData.devicesPreview("join", values).then(function (preview) {
            if (!preview || preview.ok === false) {
              modal.setBusy(false, t("preview_btn"));
              errBox.textContent = (preview && preview.error) || t("op_failed");
              errBox.classList.remove("is-hidden-el");
              refresh();
              return;
            }
            modal.close();
            openJoinPreviewModal(values, preview);
          }).catch(function () {
            modal.setBusy(false, t("preview_btn"));
            errBox.textContent = t("op_failed");
            errBox.classList.remove("is-hidden-el");
          });
        }
      });
      if (nameInput) nameInput.focus();
    }

    function openJoinPreviewModal(values, preview) {
      modalHost.open({
        title: t("join_preview_title"),
        confirmLabel: t("join_confirm_btn"),
        blockEnter: true,
        build: function (body) {
          body.appendChild(el("div", "device-dialog-hint", t("join_preview_note")));
          var grid = el("div", "device-kv-grid");
          addKv(grid, t("kv_repo"), preview.key || values.key, { mono: true, full: true });
          addKv(grid, t("kv_device_name"), preview.name || values.name, { full: true });
          var existing = Array.isArray(preview.devices) ? preview.devices : [];
          if (existing.length) {
            addKv(grid, t("join_existing_devices"), existing.map(function (d) {
              return (d.name || d.id) + (d.system ? " (" + d.system + ")" : "");
            }).join(", "), { full: true });
          }
          body.appendChild(grid);
        },
        onConfirm: function (modal) {
          modal.setBusy(true, t("processing"));
          window.DotBridgeData.devicesConfirm("join", values, preview.preview_hash, true).then(function (res) {
            modal.close();
            if (!res || res.ok === false) {
              toast((res && res.error) || t("op_failed"));
              refresh();
              return;
            }
            applyStatus(res);
            if (res.code) {
              modalHost.open({
                title: t("join_done_title"),
                hideConfirm: true,
                cancelLabel: t("close"),
                build: function (doneBody) {
                  doneBody.appendChild(el("div", "device-code-large", res.code));
                  var copyWrap = el("div", "device-banner-actions");
                  var copyBtn = el("button", "btn-soft", t("copy_code"));
                  copyBtn.addEventListener("click", function () {
                    copyText(res.code, function () { toast(t("copied")); });
                  });
                  copyWrap.appendChild(copyBtn);
                  doneBody.appendChild(copyWrap);
                  doneBody.appendChild(el("div", "device-dialog-hint", t("join_done_hint")));
                }
              });
            }
          }).catch(function () {
            modal.close();
            toast(t("op_failed"));
          });
        }
      });
    }

    function openResetModal(repoKey, tail, knownDevices, presetName) {
      var defaultName = presetName || (st.status && st.status.default_name) || "";
      var nameInput;
      var errBox;
      modalHost.open({
        title: t("reset_title"),
        confirmLabel: t("preview_btn"),
        danger: true,
        build: function (body) {
          var field = el("div", "device-dialog-field");
          nameInput = el("input", "remark-input");
          nameInput.type = "text";
          nameInput.maxLength = 40;
          nameInput.value = defaultName;
          field.appendChild(el("label", "device-dialog-label", t("enable_name_label")));
          field.appendChild(nameInput);
          errBox = el("div", "device-dialog-error is-hidden-el");
          errBox.setAttribute("role", "alert");
          body.appendChild(field);
          body.appendChild(errBox);
        },
        onConfirm: function (modal) {
          var cleanName = nameInput.value.trim();
          if (!cleanName || cleanName.length > 40) {
            errBox.textContent = t("name_invalid");
            errBox.classList.remove("is-hidden-el");
            nameInput.focus();
            return;
          }
          var values = { name: cleanName, key: repoKey, tail: tail };
          modal.setBusy(true, t("processing"));
          window.DotBridgeData.devicesPreview("reset", values).then(function (preview) {
            if (!preview || preview.ok === false) {
              modal.setBusy(false, t("preview_btn"));
              errBox.textContent = (preview && preview.error) || t("op_failed");
              errBox.classList.remove("is-hidden-el");
              refresh();
              return;
            }
            modal.close();
            modalHost.open({
              title: t("reset_preview_title"),
              confirmLabel: t("reset_confirm_btn"),
              danger: true,
              blockEnter: true,
              build: function (pBody) {
                var warn = el("div", "device-banner device-banner--danger", preview.warning || "");
                warn.setAttribute("role", "alert");
                pBody.appendChild(warn);

                var grid = el("div", "device-kv-grid");
                addKv(grid, t("kv_repo"), preview.key || repoKey, { mono: true, full: true });
                addKv(grid, t("kv_device_name"), preview.name || cleanName, { full: true });
                pBody.appendChild(grid);

                var oldList = Array.isArray(preview.devices) ? preview.devices : knownDevices;
                if (oldList && oldList.length) {
                  pBody.appendChild(el("div", "device-dialog-label", t("reset_old_devices")));
                  var ul = el("ul", "device-steps-list");
                  oldList.forEach(function (d) {
                    ul.appendChild(el("li", "", (d.name || d.id) + (d.system ? " (" + d.system + ")" : "")));
                  });
                  pBody.appendChild(ul);
                }
              },
              onConfirm: function (pModal) {
                pModal.setBusy(true, t("processing"));
                window.DotBridgeData.devicesConfirm("reset", values, preview.preview_hash, true).then(function (res) {
                  pModal.close();
                  if (!res || res.ok === false) {
                    toast((res && res.error) || t("op_failed"));
                    refresh();
                    return;
                  }
                  applyStatus(res);
                  toast(t("reset_done"));
                }).catch(function () {
                  pModal.close();
                  toast(t("op_failed"));
                });
              }
            });
          }).catch(function () {
            modal.setBusy(false, t("preview_btn"));
            errBox.textContent = t("op_failed");
            errBox.classList.remove("is-hidden-el");
          });
        }
      });
      if (nameInput) nameInput.focus();
    }

    /* ====== Section Menu Modals: Add Device & Manage Devices ====== */

    function openAddDeviceModal() {
      var repo = (st.status && st.status.key) || (st.status && st.status.default_repository) || "dot-bridge-devices";
      modalHost.open({
        title: t("add_title"),
        hideConfirm: true,
        cancelLabel: t("close"),
        build: function (body) {
          body.appendChild(el("div", "device-dialog-hint", t("add_intro")));
          var ol = el("ol", "device-steps-list");
          var steps = t("add_steps");
          if (Array.isArray(steps)) {
            steps.forEach(function (line) {
              ol.appendChild(el("li", "", String(line).split("{repo}").join(repo)));
            });
          }
          body.appendChild(ol);
        }
      });
    }

    function openManageDevicesModal() {
      var data = st.status || {};
      var isActive = data.status === "active";
      var modal = modalHost.open({
        title: t("manage_title"),
        hideConfirm: true,
        cancelLabel: t("close"),
        build: function (body) {
          if (data.key) {
            body.appendChild(el("div", "device-dialog-hint", t("manage_repo", { repo: data.key })));
          }
          if (!isActive && data.warning) {
            body.appendChild(el("div", "device-banner device-banner--danger", data.warning));
          }
          var list = el("div", "device-manage-list");
          var devs = Array.isArray(data.devices) ? data.devices : [];
          devs.forEach(function (dev) {
            var row = el("div", "device-manage-row");
            var info = el("div", "device-manage-info");
            var icon = el("span", "device-sys-icon");
            icon.appendChild(systemIcon(dev.system, 14));

            var copy = el("div", "device-row-copy");
            var top = el("div", "device-row-top");
            top.appendChild(el("bdi", "device-row-name", dev.name || dev.id));
            if (dev.local) top.appendChild(el("span", "device-local-tag", t("local_tag")));

            var rel = formatRelativeTime(getLang(), dev.last_activity);
            var meta = [dev.system, rel || t("activity_none")].filter(Boolean).join(" · ");
            copy.appendChild(top);
            copy.appendChild(el("span", "device-row-sub", meta));
            info.appendChild(icon);
            info.appendChild(copy);
            row.appendChild(info);

            var acts = el("div", "device-manage-actions");
            var renameBtn = el("button", "btn-soft device-btn-sm", t("rename_btn"));
            renameBtn.disabled = !isActive;
            renameBtn.addEventListener("click", function () {
              modal.close();
              openRenameModal(dev);
            });
            var removeBtn = el("button", "device-btn-danger device-btn-sm", t("remove_btn"));
            removeBtn.disabled = !isActive;
            removeBtn.addEventListener("click", function () {
              modal.close();
              promptRemoveDevice(dev);
            });
            acts.appendChild(renameBtn);
            acts.appendChild(removeBtn);
            row.appendChild(acts);
            list.appendChild(row);
          });
          body.appendChild(list);
          if (data.key) {
            var stop = el("details", "device-stop-help");
            stop.appendChild(el("summary", "device-dialog-label", t("stop_title")));
            [t("stop_why"), t("stop_steps", { repo: data.key }), t("stop_effect")].forEach(function (line) {
              stop.appendChild(el("p", "device-dialog-hint", line));
            });
            body.appendChild(stop);
          }
        }
      });
    }

    function openRenameModal(dev) {
      var input;
      var errBox;
      modalHost.open({
        title: t("rename_title"),
        confirmLabel: t("preview_btn"),
        build: function (body) {
          var field = el("div", "device-dialog-field");
          input = el("input", "remark-input");
          input.type = "text";
          input.maxLength = 40;
          input.value = dev.name || "";
          field.appendChild(el("label", "device-dialog-label", t("kv_new_name")));
          field.appendChild(input);
          field.appendChild(el("div", "device-dialog-hint", t("enable_name_hint")));
          errBox = el("div", "device-dialog-error is-hidden-el");
          errBox.setAttribute("role", "alert");
          body.appendChild(field);
          body.appendChild(errBox);
        },
        onConfirm: function (modal) {
          var cleanName = input.value.trim();
          if (!cleanName || cleanName.length > 40) {
            errBox.textContent = t("name_invalid");
            errBox.classList.remove("is-hidden-el");
            input.focus();
            return;
          }
          var values = { id: dev.id, name: cleanName };
          modal.setBusy(true, t("processing"));
          window.DotBridgeData.devicesPreview("rename", values).then(function (preview) {
            if (!preview || preview.ok === false) {
              modal.setBusy(false, t("preview_btn"));
              errBox.textContent = (preview && preview.error) || t("op_failed");
              errBox.classList.remove("is-hidden-el");
              return;
            }
            modal.close();
            modalHost.open({
              title: t("rename_preview_title"),
              confirmLabel: t("rename_confirm_btn"),
              blockEnter: true,
              build: function (pBody) {
                var grid = el("div", "device-kv-grid");
                addKv(grid, t("kv_old_name"), (preview.target && preview.target.name) || dev.name);
                addKv(grid, t("kv_new_name"), preview.name || cleanName);
                pBody.appendChild(grid);
              },
              onConfirm: function (pModal) {
                pModal.setBusy(true, t("processing"));
                window.DotBridgeData.devicesConfirm("rename", values, preview.preview_hash, true).then(function (res) {
                  pModal.close();
                  if (!res || res.ok === false) {
                    toast((res && res.error) || t("op_failed"));
                    return;
                  }
                  applyStatus(res);
                  toast(t("rename_done"));
                }).catch(function () {
                  pModal.close();
                  toast(t("op_failed"));
                });
              }
            });
          }).catch(function () {
            modal.setBusy(false, t("preview_btn"));
            errBox.textContent = t("op_failed");
            errBox.classList.remove("is-hidden-el");
          });
        }
      });
      if (input) {
        input.focus();
        input.select();
      }
    }

    function promptRemoveDevice(dev) {
      var values = { id: dev.id };
      window.DotBridgeData.devicesPreview("remove", values).then(function (preview) {
        if (!preview || preview.ok === false) {
          toast((preview && preview.error) || t("op_failed"));
          return;
        }
        var target = preview.target || dev;
        var isSelf = Boolean(dev.local || (st.status && target.id === st.status.me));
        modalHost.open({
          title: t("remove_preview_title"),
          confirmLabel: t("remove_confirm_btn"),
          danger: true,
          blockEnter: true,
          build: function (body) {
            var warn = el("div", "device-banner device-banner--danger",
              isSelf ? t("remove_self_warning") : t("remove_warning"));
            warn.setAttribute("role", "alert");
            body.appendChild(warn);

            var grid = el("div", "device-kv-grid");
            addKv(grid, t("kv_device_name"), target.name || dev.name);
            addKv(grid, t("kv_system"), target.system || dev.system);
            if (target.public) addKv(grid, t("kv_pubkey"), target.public.slice(0, 16) + "...", { mono: true, full: true });
            body.appendChild(grid);
          },
          onConfirm: function (modal) {
            modal.setBusy(true, t("processing"));
            window.DotBridgeData.devicesConfirm("remove", values, preview.preview_hash, true).then(function (res) {
              modal.close();
              if (!res || res.ok === false) {
                toast((res && res.error) || t("op_failed"));
                refresh();
                return;
              }
              applyStatus(res);
              toast(t("remove_done"));
            }).catch(function () {
              modal.close();
              toast(t("op_failed"));
            });
          }
        });
      }).catch(function () {
        toast(t("op_failed"));
      });
    }

    document.addEventListener("click", function (ev) {
      if (st.menuOpen && sectionEl && !sectionEl.contains(ev.target)) {
        st.menuOpen = false;
        render();
      }
    });

    return {
      refresh: refresh,
      syncActiveHighlight: function () { render(); },
      onLanguageChange: function () {
        st.lastSig = "";
        render();
      },
      closeMenu: function () {
        if (!st.menuOpen) return false;
        st.menuOpen = false;
        render();
        return true;
      },
      isMenuOpen: function () { return st.menuOpen; },
      isModalOpen: function () { return modalHost.isOpen(); },
      closeModal: function () { return modalHost.closeIfAllowed(); },
      getStatus: function () { return st.status; }
    };
  }

  /* ====== Chat Controller (chat.html) ====== */

  function createChatController(host) {
    var modalHost = createModalHost(getLang);

    var st = {
      activePeerId: null,
      status: null,
      messages: [],
      messagesError: "",
      taskOn: false,
      dirText: "",
      pendingSend: null,
      sendSerial: 0,
      actionSerial: 0,
      refreshSerial: 0,
      sending: new Map(),
      peerDrafts: new Map(),
      lastFeedSig: "",
      scrollToLatest: false
    };

    function getLang() {
      return resolveLang(typeof host.getLanguage === "function" ? host.getLanguage() : null);
    }

    function t(key, vars) {
      return translate(getLang(), key, vars);
    }

    function toast(msg, duration) {
      if (typeof host.onToast === "function") host.onToast(msg, duration);
    }

    function findDevice(id) {
      if (!st.status || !Array.isArray(st.status.devices) || !id) return null;
      for (var i = 0; i < st.status.devices.length; i += 1) {
        if (st.status.devices[i] && st.status.devices[i].id === id) return st.status.devices[i];
      }
      return null;
    }

    function canSend() {
      var peer = findDevice(st.activePeerId);
      return Boolean(st.status && st.status.status === "active" && peer && !peer.local);
    }

    function isSending() {
      return st.sending.has(st.activePeerId);
    }

    function leavePeer() {
      if (!st.activePeerId) return;
      // A late response must not revive a dialog, even after switching back to this peer.
      st.actionSerial += 1;
      st.refreshSerial += 1;
      modalHost.dismiss();
      clearChildren(host.chatFeedEl);
      st.peerDrafts.set(st.activePeerId, {
        text: host.composerInputEl.value,
        taskOn: st.taskOn,
        dirText: st.dirText
      });
    }

    function restoreDraft(peerId) {
      var saved = st.peerDrafts.get(peerId);
      host.composerInputEl.value = saved ? saved.text : "";
      st.taskOn = saved ? Boolean(saved.taskOn) : false;
      st.dirText = saved ? (saved.dirText || "") : "";
      if (host.deviceDirInputEl) host.deviceDirInputEl.value = st.dirText;
      hideSendConfirm(false);
    }

    function enter(peerId) {
      if (!peerId) return;
      var changed = st.activePeerId !== peerId;
      if (changed) leavePeer();
      st.activePeerId = peerId;
      if (host.chatWindowEl) host.chatWindowEl.classList.add("is-device-mode");
      if (changed) {
        st.messages = [];
        st.messagesError = "";
        st.lastFeedSig = "";
        st.scrollToLatest = true;
        restoreDraft(peerId);
      }
      renderComposer();
    }

    var origChrome = {
      placeholder: host.composerInputEl ? host.composerInputEl.placeholder : "",
      sendBtn: host.composerSendEl ? host.composerSendEl.textContent : "",
      sendCancel: host.sendCancelBtnEl ? host.sendCancelBtnEl.textContent : "",
      sendConfirm: host.sendConfirmBtnEl ? host.sendConfirmBtnEl.textContent : ""
    };

    function exit() {
      if (!st.activePeerId) return;
      leavePeer();
      st.activePeerId = null;
      st.lastFeedSig = "";
      hideSendConfirm(false);
      if (host.chatWindowEl) host.chatWindowEl.classList.remove("is-device-mode");
      if (host.chatBadgeEl) host.chatBadgeEl.classList.remove("device-head-badge");
      if (host.composerInputEl) {
        host.composerInputEl.disabled = false;
        host.composerInputEl.placeholder = origChrome.placeholder;
      }
      if (host.composerSendEl) {
        host.composerSendEl.disabled = false;
        host.composerSendEl.textContent = origChrome.sendBtn || "发送";
      }
      if (host.sendCancelBtnEl && origChrome.sendCancel) {
        host.sendCancelBtnEl.textContent = origChrome.sendCancel;
      }
      if (host.sendConfirmBtnEl && origChrome.sendConfirm) {
        host.sendConfirmBtnEl.textContent = origChrome.sendConfirm;
      }
    }

    function refresh(peerId) {
      var target = peerId || st.activePeerId;
      if (!target) return Promise.resolve(false);
      enter(target);
      var ticket = ++st.refreshSerial;
      return window.DotBridgeData.devicesStatus().then(function (statusRes) {
        if (ticket !== st.refreshSerial) return false;
        st.status = statusRes && statusRes.ok !== false ? statusRes : null;
        if (!canSend()) {
          st.actionSerial += 1;
          modalHost.dismiss();
          hideSendConfirm(false);
          st.messages = [];
          st.messagesError = (st.status && st.status.warning) || t("peer_offline_feed");
          renderConversation();
          return true;
        }
        return window.DotBridgeData.devicesMessages(target).then(function (msgRes) {
          if (ticket !== st.refreshSerial) return false;
          if (!msgRes || msgRes.ok === false) {
            st.messagesError = (msgRes && msgRes.error) || t("peer_offline_feed");
          } else {
            st.messagesError = "";
            st.messages = Array.isArray(msgRes.messages) ? msgRes.messages : [];
          }
          renderConversation();
          return true;
        });
      }).catch(function () {
        if (ticket === st.refreshSerial) {
          st.messagesError = t("peer_offline_feed");
          renderConversation();
        }
        return false;
      });
    }

    function renderComposer() {
      if (!st.activePeerId) return;
      var dev = findDevice(st.activePeerId);
      var peerName = (dev && dev.name) || st.activePeerId;
      var writable = canSend();

      if (host.deviceToChipEl) {
        host.deviceToChipEl.textContent = t("to_prefix") + peerName;
      }
      if (host.deviceTaskChipEl) {
        host.deviceTaskChipEl.textContent = t("task_toggle");
        host.deviceTaskChipEl.title = t("task_toggle_title");
        host.deviceTaskChipEl.classList.toggle("is-on", st.taskOn);
        host.deviceTaskChipEl.setAttribute("aria-pressed", st.taskOn ? "true" : "false");
        host.deviceTaskChipEl.disabled = !writable || isSending();
      }
      if (host.deviceDirBarEl && host.deviceDirLabelEl && host.deviceDirInputEl && host.deviceDirCountEl) {
        host.deviceDirBarEl.classList.toggle("is-hidden-el", !st.taskOn || !writable);
        host.deviceDirLabelEl.textContent = t("dir_label");
        host.deviceDirInputEl.placeholder = t("dir_placeholder");
        if (document.activeElement !== host.deviceDirInputEl) {
          host.deviceDirInputEl.value = st.dirText;
        }
        host.deviceDirInputEl.disabled = !writable || isSending();
        host.deviceDirCountEl.textContent = st.dirText.length + " / 1000";
      }
      if (host.deviceLockedNoticeEl) {
        host.deviceLockedNoticeEl.classList.toggle("is-hidden-el", writable);
        if (!writable) {
          host.deviceLockedNoticeEl.textContent = (st.status && st.status.warning) || t("sending_paused");
        }
      }

      host.composerInputEl.disabled = !writable || isSending();
      host.composerInputEl.placeholder = !writable
        ? t("composer_locked_placeholder")
        : (st.taskOn ? t("composer_task_placeholder", { name: peerName }) : t("composer_placeholder", { name: peerName }));

      if (host.composerSendEl) {
        host.composerSendEl.disabled = !writable || isSending();
        host.composerSendEl.textContent = t("send_btn");
      }
      if (host.sendCancelBtnEl) host.sendCancelBtnEl.textContent = t("back_to_edit");
      if (host.sendConfirmBtnEl) host.sendConfirmBtnEl.textContent = t("confirm_send_btn");
      if (typeof host.onUpdateJumpLatest === "function") host.onUpdateJumpLatest();
    }

    function renderConversation() {
      if (!st.activePeerId) return;
      var dev = findDevice(st.activePeerId);
      var peerName = (dev && dev.name) || st.activePeerId;
      var statusKind = (st.status && st.status.status) || "disabled";

      host.chatTitleEl.textContent = peerName;
      host.chatTitleEl.title = peerName;
      clearChildren(host.chatBadgeEl);
      host.chatBadgeEl.appendChild(systemIcon(dev && dev.system, 17));
      host.chatBadgeEl.classList.add("device-head-badge");
      document.title = "Dot Bridge · " + peerName;

      var subParts = [t("section_title")];
      if (dev && dev.system) subParts.push(dev.system);
      var rel = dev && formatRelativeTime(getLang(), dev.last_activity);
      if (rel) subParts.push(rel);
      host.chatMembersEl.textContent = subParts.join(" · ");

      renderComposer();

      var feedSig = JSON.stringify([getLang(), st.activePeerId, statusKind, st.status && st.status.warning, st.messagesError, st.messages]);
      if (st.lastFeedSig === feedSig) return;
      st.lastFeedSig = feedSig;

      var feed = host.chatFeedEl;
      var savedScroll = feed.scrollTop;
      var wasAtBottom = feed.scrollHeight - feed.scrollTop - feed.clientHeight < 40;
      clearChildren(feed);

      if (statusKind !== "active") {
        var warnBanner = el("div", "device-feed-banner device-feed-banner--danger",
          (st.status && st.status.warning) || st.messagesError || t("sending_paused"));
        warnBanner.setAttribute("role", "alert");
        feed.appendChild(warnBanner);
      } else if (st.messagesError) {
        var errBanner = el("div", "device-feed-banner device-feed-banner--danger", st.messagesError);
        errBanner.setAttribute("role", "alert");
        feed.appendChild(errBanner);
      }

      if (!st.messages.length && statusKind === "active") {
        var empty = el("div", "feed-empty device-feed-empty");
        empty.appendChild(el("strong", "device-empty-title", t("empty_feed_title", { name: peerName })));
        empty.appendChild(el("p", "device-empty-tip", t("empty_feed_tip")));
        feed.appendChild(empty);
      } else if (st.messages.length) {
        st.messages.forEach(function (msg) {
          feed.appendChild(buildMessageCard(msg, peerName));
        });
      }

      if (st.scrollToLatest || (wasAtBottom && savedScroll > 0)) {
        if (st.messages.length) st.scrollToLatest = false;
        feed.scrollTop = feed.scrollHeight;
      } else {
        feed.scrollTop = savedScroll;
      }
      if (typeof host.onUpdateJumpLatest === "function") host.onUpdateJumpLatest();
    }

    function riskLabel(level) {
      return t(level === "high" || level === "medium" || level === "low" ? "risk_" + level : "risk_unknown");
    }

    function riskFlags(report) {
      var flags = report.suspicious_instructions;
      return Array.isArray(flags) && flags.length ? "\n" + t("suspicious_prefix") + flags.join("; ") : "";
    }

    function priorRiskNote(report) {
      return t("prior_risk_note", { risk: riskLabel(report.risk_level) }) + riskFlags(report);
    }

    function buildAnalysisBlock(msg) {
      var aState = msg.analysis_state;
      var analysis = msg.analysis;
      if (!aState && !analysis) return null;

      var wrap = el("div", "ai-digest is-no-anim");
      var head = el("div", "ai-digest-head");
      head.appendChild(el("span", "", t("analysis_head")));

      if (aState === "none" || aState === "pending" || aState === "error") {
        if (aState === "none") {
          head.appendChild(el("span", "device-manual-badge", t("analysis_manual_badge")));
        } else if (aState === "pending") {
          head.appendChild(el("span", "safe-tiny is-warn", t("analysis_pending")));
        } else {
          head.appendChild(el("span", "safe-tiny is-high", t("analysis_error_title")));
        }
        wrap.appendChild(head);
        if (aState === "none") {
          wrap.appendChild(el("div", "device-manual-notice", msg.analysis_notice || t("analysis_manual_notice")));
        } else if (aState === "error" && msg.analysis_error) {
          wrap.appendChild(el("div", "msg-format-error", String(msg.analysis_error)));
        }
        if (msg.prior_risk) {
          wrap.appendChild(el("div", "device-manual-notice", priorRiskNote(msg.prior_risk)));
        }
        return wrap;
      }

      if (analysis && typeof analysis === "object") {
        var risk = analysis.risk_level;
        if (risk) {
          var riskSpan = el("span", "safe-tiny" + (risk === "high" ? " is-high" : risk === "medium" ? " is-warn" : ""));
          riskSpan.textContent = riskLabel(risk);
          head.appendChild(riskSpan);
        }
        wrap.appendChild(head);

        var groups = el("div", "digest-groups");
        var hasGroup = false;
        [["did", "kp_did"], ["situation", "kp_situation"], ["said", "kp_said"]].forEach(function (pair) {
          var val = analysis[pair[0]];
          if (typeof val === "string" && val.trim()) {
            hasGroup = true;
            var sec = el("div", "digest-group");
            sec.appendChild(el("div", "digest-group-title", t(pair[1])));
            sec.appendChild(el("div", "device-task-dir-val", val.trim()));
            groups.appendChild(sec);
          }
        });
        if (typeof analysis.translated_body === "string" && analysis.translated_body.trim()) {
          hasGroup = true;
          var tSec = el("div", "digest-group");
          tSec.appendChild(el("div", "digest-group-title", t("translated_label")));
          tSec.appendChild(el("div", "device-task-dir-val", analysis.translated_body.trim()));
          groups.appendChild(tSec);
        }
        if (hasGroup) wrap.appendChild(groups);

        if (Array.isArray(analysis.suspicious_instructions) && analysis.suspicious_instructions.length) {
          wrap.appendChild(el("div", "digest-warning", t("suspicious_prefix") + analysis.suspicious_instructions.join("; ")));
        }
        return wrap;
      }

      return null;
    }

    function buildMessageCard(msg, peerName) {
      var me = (st.status && st.status.me) || "";
      var isMine = Boolean(me && msg.from === me);
      var isTask = Boolean(msg.task);
      var senderDev = findDevice(msg.from);
      var senderName = isMine ? t("local_tag") : ((senderDev && senderDev.name) || peerName);

      var card = el("article", "msg-card device-msg-card" + (isMine ? " is-mine" : "") + (!isMine && isTask ? " device-task-card" : ""));

      if (!isMine && isTask) {
        var taskBanner = el("div", "device-task-banner");
        taskBanner.appendChild(taskIcon());
        taskBanner.appendChild(el("bdi", "", t("task_card_banner", { name: senderName })));
        card.appendChild(taskBanner);
      }

      var meta = el("div", "msg-meta");
      var who = el("span", "msg-who");
      who.appendChild(el("span", "who-dot " + (isMine ? "who-dot--teal" : "who-dot--blue")));
      who.appendChild(el("bdi", "", senderName));

      if (isMine && isTask) {
        who.appendChild(el("span", "device-task-tag", t("task_sent_tag")));
      }

      if (isMine) {
        var dPill = el("span", "device-delivery-pill");
        if (msg.delivery === "pending") {
          dPill.classList.add("device-delivery-pill--pending");
          dPill.textContent = t("delivery_pending");
        } else if (msg.delivery === "failed") {
          dPill.classList.add("device-delivery-pill--failed");
          dPill.textContent = t("delivery_failed");
        } else if (msg.read) {
          dPill.classList.add("device-delivery-pill--read");
          dPill.textContent = t("delivery_read");
        } else {
          dPill.classList.add("device-delivery-pill--sent");
          dPill.textContent = t("delivery_sent_unread");
        }
        who.appendChild(dPill);
      } else {
        if (msg.read) {
          who.appendChild(el("span", "device-delivery-pill device-delivery-pill--read", t("delivery_read")));
        } else if (msg.receipt === "pending") {
          who.appendChild(el("span", "device-delivery-pill device-delivery-pill--pending", t("receipt_pending")));
        } else if (msg.receipt === "failed") {
          who.appendChild(el("span", "device-delivery-pill device-delivery-pill--failed", t("receipt_failed")));
        } else {
          who.appendChild(el("span", "pill-new", t("unread_badge")));
        }
      }

      var metaRight = el("span", "msg-meta-right");
      metaRight.appendChild(el("span", "msg-time", formatMessageTime(msg.at)));
      meta.appendChild(who);
      meta.appendChild(metaRight);
      card.appendChild(meta);

      card.appendChild(el("div", "device-msg-body", msg.body || ""));

      if (msg.directory) {
        var dirBox = el("div", "device-task-dir");
        dirBox.appendChild(el("div", "device-task-dir-label", t("dir_label")));
        dirBox.appendChild(el("div", "device-task-dir-val", msg.directory));
        card.appendChild(dirBox);
      }

      if (!isMine) {
        var analysisBlock = buildAnalysisBlock(msg);
        if (analysisBlock) card.appendChild(analysisBlock);
      }

      if (!isMine && msg.delivery === "published") {
        var acts = el("div", "msg-actions");
        var hasActs = false;

        if (isTask) {
          var handoffBtn = el("button", "device-handoff-btn", t("handoff_btn"));
          var ready = Boolean(msg.handoff_ready);
          handoffBtn.disabled = !ready;
          if (!ready) {
            if (msg.read || msg.receipt === "pending") {
              handoffBtn.title = t("handoff_already_read");
            } else if (msg.analysis_state === "pending") {
              handoffBtn.title = t("handoff_wait_analysis");
            }
          }
          handoffBtn.addEventListener("click", function (ev) {
            ev.stopPropagation();
            if (!handoffBtn.disabled) openHandoffModal(msg, handoffBtn);
          });
          acts.appendChild(handoffBtn);
          hasActs = true;
        } else if (msg.handoff_ready) {
          var softHandoff = el("button", "btn-soft", t("handoff_btn"));
          softHandoff.addEventListener("click", function (ev) {
            ev.stopPropagation();
            if (!softHandoff.disabled) openHandoffModal(msg, softHandoff);
          });
          acts.appendChild(softHandoff);
          hasActs = true;
        }

        if (!msg.read && msg.receipt !== "pending") {
          var readBtn = el("button", "btn-soft", t("mark_read_btn"));
          readBtn.addEventListener("click", function (ev) {
            ev.stopPropagation();
            if (!readBtn.disabled) promptMarkRead(msg, readBtn);
          });
          acts.appendChild(readBtn);
          hasActs = true;
        }

        if (hasActs) card.appendChild(acts);
      }

      return card;
    }

    /* ====== Incoming Message Actions: Mark Read & Handoff ====== */

    function promptMarkRead(msg, btn) {
      if (msg.from !== st.activePeerId || modalHost.isOpen()) return;
      var ticket = ++st.actionSerial;
      var values = { id: msg.id };
      btn.disabled = true;
      window.DotBridgeData.devicesPreview("read", values).then(function (preview) {
        btn.disabled = false;
        if (ticket !== st.actionSerial) return;
        if (!preview || preview.ok === false) {
          toast((preview && preview.error) || t("op_failed"));
          return;
        }
        modalHost.open({
          title: t("read_preview_title"),
          confirmLabel: t("read_confirm_btn"),
          blockEnter: true,
          build: function (body) {
            body.appendChild(el("div", "device-dialog-hint", t("read_preview_note")));
            body.appendChild(el("pre", "device-raw-pre", preview.raw || msg.body || ""));
          },
          onConfirm: function (modal) {
            modal.setBusy(true, t("processing"));
            window.DotBridgeData.devicesConfirm("read", values, preview.preview_hash, true).then(function (res) {
              if (!modal.isOpen()) return;
              modal.close();
              if (!res || res.ok === false) {
                toast((res && res.error) || t("op_failed"));
                return;
              }
              toast(t("read_queued"));
              refresh();
            }).catch(function () {
              if (!modal.isOpen()) return;
              modal.close();
              toast(t("op_failed"));
            });
          }
        });
      }).catch(function () {
        btn.disabled = false;
        if (ticket === st.actionSerial) toast(t("op_failed"));
      });
    }

    function fetchHandoffTargets() {
      var req = (window.DotBridgeData && typeof window.DotBridgeData.preferences === "function")
        ? window.DotBridgeData.preferences()
        : window.DotBridgeData.getSettings();
      return Promise.resolve(req).then(function (res) {
        var opts = (res && Array.isArray(res.handoff_options)) ? res.handoff_options.slice() : [];
        var def = (res && (res.handoff_target || res.handoff)) || (opts[0] && opts[0].id) || "file";
        if (!opts.some(function (o) { return o && o.id === "file"; })) {
          opts.push({ id: "file", label: t("handoff_target_file") });
        }
        if (!opts.some(function (o) { return o && o.id === def; })) {
          def = (opts[0] && opts[0].id) || "file";
        }
        return { options: opts, target: def };
      }).catch(function () {
        return { options: [{ id: "file", label: t("handoff_target_file") }], target: "file" };
      });
    }

    function openHandoffModal(msg, btn) {
      if (msg.from !== st.activePeerId || modalHost.isOpen()) return;
      var ticket = ++st.actionSerial;
      btn.disabled = true;
      fetchHandoffTargets().then(function (cfg) {
        if (ticket !== st.actionSerial) {
          btn.disabled = false;
          return;
        }
        var currentTarget = cfg.target;
        var currentValues = { id: msg.id, target: currentTarget };
        return window.DotBridgeData.devicesPreview("handoff", currentValues).then(function (firstPreview) {
          btn.disabled = false;
          if (ticket !== st.actionSerial) return;
          if (!firstPreview || firstPreview.ok === false) {
            toast((firstPreview && firstPreview.error) || t("op_failed"));
            return;
          }
          var activePreview = firstPreview;
          var reqSeq = 0;

          var selectEl = el("select", "remark-input setting-select device-handoff-select");
          selectEl.setAttribute("aria-label", t("handoff_target_label"));
          cfg.options.forEach(function (opt) {
            var o = document.createElement("option");
            o.value = opt.id;
            o.textContent = opt.label || opt.id;
            selectEl.appendChild(o);
          });
          selectEl.value = currentTarget;

          var goalEl = el("div", "device-dialog-hint");
          var cautionEl = el("div", "device-handoff-caution");
          var rawEl = el("pre", "device-raw-pre");
          var errEl = el("div", "device-dialog-error is-hidden-el");
          errEl.setAttribute("role", "alert");

          function paintPreview(p) {
            var goal = p.goal || (msg.task ? "plan" : "brief");
            goalEl.textContent = goal === "plan" ? t("handoff_goal_plan") : t("handoff_goal_brief");
            // An explicit null in the review means manual review, even if the card still has an old analysis.
            var analysis = p.analysis === undefined ? msg.analysis : p.analysis;
            if (!analysis) {
              var manualText = t("analysis_manual_notice");
              if (p.prior_risk || msg.prior_risk) {
                manualText += "\n" + priorRiskNote(p.prior_risk || msg.prior_risk);
              }
              cautionEl.textContent = manualText;
              cautionEl.classList.remove("is-low");
            } else {
              var risk = analysis.risk_level || "unknown";
              var flags = riskFlags(analysis);
              cautionEl.textContent = riskLabel(risk) + flags;
              cautionEl.classList.toggle("is-low", risk === "low" && !flags);
            }
            rawEl.textContent = p.raw || msg.body || "";
          }
          paintPreview(activePreview);

          modalHost.open({
            title: t("handoff_title"),
            confirmLabel: t("handoff_confirm_btn"),
            blockEnter: true,
            build: function (body, modal) {
              var senderName = (activePreview.sender && activePreview.sender.name) || "";
              if (senderName) {
                var senderGrid = el("div", "device-kv-grid");
                addKv(senderGrid, t("kv_sender"), senderName, { full: true });
                body.appendChild(senderGrid);
              }
              var row = el("div", "device-handoff-row");
              row.appendChild(el("span", "device-dialog-label", t("handoff_target_label")));
              row.appendChild(selectEl);
              body.appendChild(row);
              body.appendChild(goalEl);
              body.appendChild(cautionEl);
              body.appendChild(rawEl);
              body.appendChild(el("div", "device-dialog-hint", t("handoff_note")));
              body.appendChild(errEl);

              selectEl.addEventListener("change", function () {
                if (!modal.isOpen() || selectEl.disabled) return;
                var nextTarget = selectEl.value;
                var nextValues = { id: msg.id, target: nextTarget };
                var ticket = ++reqSeq;
                errEl.classList.add("is-hidden-el");
                modal.setBusy(true, t("processing"));
                window.DotBridgeData.devicesPreview("handoff", nextValues).then(function (nextP) {
                  if (ticket !== reqSeq || !modal.isOpen()) return;
                  modal.setBusy(false, t("handoff_confirm_btn"));
                  if (!nextP || nextP.ok === false) {
                    errEl.textContent = (nextP && nextP.error) || t("op_failed");
                    errEl.classList.remove("is-hidden-el");
                    if (modal.confirmBtn) modal.confirmBtn.disabled = true;
                    return;
                  }
                  currentTarget = nextTarget;
                  currentValues = nextValues;
                  activePreview = nextP;
                  paintPreview(activePreview);
                }).catch(function () {
                  if (ticket !== reqSeq || !modal.isOpen()) return;
                  modal.setBusy(false, t("handoff_confirm_btn"));
                  errEl.textContent = t("op_failed");
                  errEl.classList.remove("is-hidden-el");
                  if (modal.confirmBtn) modal.confirmBtn.disabled = true;
                });
              });
            },
            onConfirm: function (modal) {
              if (!activePreview || !activePreview.preview_hash || selectEl.value !== currentTarget) return;
              selectEl.disabled = true;
              modal.setBusy(true, t("processing"));
              window.DotBridgeData.devicesConfirm("handoff", currentValues, activePreview.preview_hash, true).then(function (res) {
                if (!modal.isOpen()) return;
                modal.close();
                if (!res || res.ok === false) {
                  toast((res && res.error) || t("op_failed"));
                  return;
                }
                toast(res.launched ? t("handoff_launched") : t("handoff_manual_done"), 4000);
                refresh();
              }).catch(function () {
                if (!modal.isOpen()) return;
                modal.close();
                toast(t("op_failed"));
              });
            }
          });
        });
      }).catch(function () {
        btn.disabled = false;
        if (ticket === st.actionSerial) toast(t("op_failed"));
      });
    }

    /* ====== Send Preview & Confirm (Reuses #send-confirm) ====== */

    function hideSendConfirm(restoreFocus) {
      st.sendSerial += 1;
      st.pendingSend = null;
      if (host.sendConfirmEl) host.sendConfirmEl.classList.add("is-hidden-el");
      if (host.sendConfirmWarningsEl) {
        clearChildren(host.sendConfirmWarningsEl);
        host.sendConfirmWarningsEl.classList.add("is-hidden-el");
      }
      if (host.sendConfirmStatusEl) {
        host.sendConfirmStatusEl.textContent = "";
        host.sendConfirmStatusEl.classList.add("is-hidden-el");
      }
      if (restoreFocus && host.composerInputEl && !host.composerInputEl.disabled) {
        host.composerInputEl.focus();
      }
      if (typeof host.onUpdateJumpLatest === "function") host.onUpdateJumpLatest();
    }

    function invalidateDraft() {
      if (st.sending.delete(st.activePeerId)) renderComposer();
      st.sendSerial += 1;
      if (st.pendingSend) hideSendConfirm(false);
    }

    function openSendPreview() {
      if (!st.activePeerId || isSending()) return;
      if (!canSend()) {
        toast((st.status && st.status.warning) || t("sending_paused"));
        return;
      }
      var bodyVal = host.composerInputEl.value.trim();
      if (!bodyVal) {
        toast(t("send_empty_err"));
        host.composerInputEl.focus();
        return;
      }
      var dirVal = st.taskOn ? st.dirText.trim() : "";
      if (dirVal.length > 1000) {
        toast(t("send_dir_too_long"));
        if (host.deviceDirInputEl) host.deviceDirInputEl.focus();
        return;
      }
      var values = {
        to: st.activePeerId,
        body: bodyVal,
        task: Boolean(st.taskOn),
        directory: dirVal
      };

      hideSendConfirm(false);
      var ticket = ++st.sendSerial;
      var targetPeer = st.activePeerId;
      window.DotBridgeData.devicesPreview("send", values).then(function (preview) {
        if (ticket !== st.sendSerial || st.activePeerId !== targetPeer) return;
        if (!preview || preview.ok === false) {
          toast((preview && preview.error) || t("op_failed"));
          return;
        }
        st.pendingSend = { peer: targetPeer, values: values, preview: preview };

        var recip = preview.recipient || findDevice(targetPeer) || { name: targetPeer, system: "" };
        var env = preview.envelope || values;
        host.sendConfirmTitleEl.textContent = env.task ? t("send_preview_task_title") : t("send_preview_title");
        host.sendConfirmMetaEl.textContent = t("send_preview_meta", {
          name: recip.name || targetPeer,
          system: recip.system || "-"
        });

        clearChildren(host.sendConfirmWarningsEl);
        if (Array.isArray(preview.warnings) && preview.warnings.length) {
          preview.warnings.forEach(function (w) {
            var matches = Array.isArray(w.matches) ? w.matches.join("、") : "";
            var item = el("div", "send-confirm-warning-item", t("send_warning_prefix", {
              kind: w.kind || t("send_warning_default_kind"),
              matches: matches
            }));
            host.sendConfirmWarningsEl.appendChild(item);
          });
          host.sendConfirmWarningsEl.classList.remove("is-hidden-el");
        } else {
          host.sendConfirmWarningsEl.classList.add("is-hidden-el");
        }

        if (host.sendConfirmStatusEl) {
          if (env.task && env.directory) {
            host.sendConfirmStatusEl.textContent = t("send_preview_dir_note", { dir: env.directory });
            host.sendConfirmStatusEl.classList.remove("is-hidden-el");
          } else {
            host.sendConfirmStatusEl.textContent = "";
            host.sendConfirmStatusEl.classList.add("is-hidden-el");
          }
        }

        clearChildren(host.sendConfirmPreviewEl);
        host.sendConfirmPreviewEl.appendChild(el("div", "device-confirm-body-text", env.body || bodyVal));
        var details = el("details", "device-envelope-details");
        details.appendChild(el("summary", "device-envelope-summary", t("send_preview_envelope")));
        details.appendChild(el("pre", "device-envelope-pre", JSON.stringify(env, null, 2)));
        host.sendConfirmPreviewEl.appendChild(details);

        host.sendConfirmEl.classList.remove("is-hidden-el");
        if (host.sendCancelBtnEl) {
          try { host.sendCancelBtnEl.focus({ preventScroll: true }); } catch (_e) {}
        }
        if (typeof host.onUpdateJumpLatest === "function") host.onUpdateJumpLatest();
      }).catch(function () {
        if (ticket === st.sendSerial) toast(t("op_failed"));
      });
    }

    function confirmSend() {
      if (!st.pendingSend || isSending() || !canSend()) return;
      var draft = st.pendingSend;
      st.sending.set(draft.peer, draft);
      hideSendConfirm(false);
      renderComposer();

      function finish(res) {
        if (st.sending.get(draft.peer) !== draft) return;
        st.sending.delete(draft.peer);
        var sent = res && res.ok !== false;
        if (sent) st.peerDrafts.delete(draft.peer);
        if (st.activePeerId !== draft.peer) return;
        if (!sent) {
          renderComposer();
          toast((res && res.error) || t("op_failed"));
          return;
        }
        host.composerInputEl.value = "";
        st.taskOn = false;
        st.dirText = "";
        if (host.deviceDirInputEl) host.deviceDirInputEl.value = "";
        st.scrollToLatest = true;
        renderComposer();
        host.composerInputEl.focus();
        toast(t("send_queued"));
        refresh();
      }
      window.DotBridgeData.devicesConfirm("send", draft.values, draft.preview.preview_hash, true)
        .then(finish, function () { finish(null); });
    }

    if (host.deviceTaskChipEl) {
      host.deviceTaskChipEl.addEventListener("click", function () {
        if (!canSend() || isSending()) return;
        st.taskOn = !st.taskOn;
        invalidateDraft();
        renderComposer();
        if (st.taskOn && host.deviceDirInputEl) host.deviceDirInputEl.focus();
      });
    }

    if (host.deviceDirInputEl) {
      host.deviceDirInputEl.addEventListener("input", function () {
        st.dirText = host.deviceDirInputEl.value.slice(0, 1000);
        if (host.deviceDirInputEl.value !== st.dirText) {
          host.deviceDirInputEl.value = st.dirText;
        }
        if (host.deviceDirCountEl) {
          host.deviceDirCountEl.textContent = st.dirText.length + " / 1000";
        }
        invalidateDraft();
      });
    }

    return {
      enter: enter,
      exit: exit,
      isActive: function () { return Boolean(st.activePeerId); },
      activePeerId: function () { return st.activePeerId; },
      refresh: refresh,
      openSendPreview: openSendPreview,
      confirmSend: confirmSend,
      cancelSendPreview: hideSendConfirm,
      invalidateDraft: invalidateDraft,
      onLanguageChange: function () {
        st.lastFeedSig = "";
        if (st.activePeerId) renderConversation();
      },
      isModalOpen: function () { return modalHost.isOpen(); },
      closeModal: function () { return modalHost.closeIfAllowed(); }
    };
  }

  window.DotBridgeDevices = {
    t: translate,
    systemIcon: systemIcon,
    createDrawerController: createDrawerController,
    createChatController: createChatController
  };
})();
