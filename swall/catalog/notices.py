"""Notice center, tray and announcement texts. Pure data."""

MESSAGES = {
    "tray_hidden": ("Dot Bridge 仍在托盘运行，可从托盘菜单退出。",
                    "Dot Bridge is still running. To quit, use the tray menu.",
                    "Dot Bridge は引き続き動作しています。トレイメニューから終了できます。"),
    "tray_migrated": ("已移除旧计划任务，沿用原来的登录启动设置。退出 Dot Bridge 后将停止扫描。",
                      "Old scheduled tasks removed. Your sign-in preference is unchanged. Quitting Dot Bridge stops scans.",
                      "以前のタスクを削除し、ログイン時の起動設定を引き継ぎました。Dot Bridge を終了するとスキャンが停止します。"),
    "tray_restart": ("重启 Dot Bridge", "Restart Dot Bridge", "Dot Bridge を再起動"),
    "scan_alerts": ("有 {n} 项新安全告警，请打开 Dot Bridge 查看。", "New security alerts: {n}. Open Dot Bridge to review them.",
                    "新しいセキュリティ警告が {n} 件あります。Dot Bridge で確認してください。"),
    "scan_mail_from": ("收到 {n} 封新信。发件人包括 {names}。", "New letters: {n}. Senders include {names}.",
                       "新着の手紙が {n} 件あります。差出人には {names} が含まれます。"),
    "scan_mail": ("收到 {n} 封新信。", "New letters: {n}.", "新着の手紙が {n} 件あります。"),
    "session_recheck": ("（确认前请打开 Dot Bridge，或在托盘菜单点“立即扫描”）",
                        " (Before confirming, open Dot Bridge or choose Scan now in the tray menu.)",
                        "（確認前に Dot Bridge を開くか、トレイメニューで「今すぐスキャン」を選択してください）"),
    # The tray: the balloon title, and the tooltip: the status line (a whole sentence) with the pending count, which
    # comes first when the two do not fit in the Windows notification area.
    "notice_tray_title": ("Dot Bridge 通知", "Dot Bridge notification", "Dot Bridge の通知"),
    "notice_tray_tooltip": ("{line}待审 {n} 封。", "{line} {n} to review.", "{line}レビュー待ち {n} 件。"),
    "notice_tray_tooltip_count_first": ("待审 {n} 封。{line}", "{n} to review. {line}", "レビュー待ち {n} 件。{line}"),

    # Notice titles by kind (notices.TITLES keeps the Chinese that older versions store and compare).
    "notice_title_invite_accepted": ("邀请已接受", "Invitation accepted", "招待が承諾されました"),
    "notice_title_invite_declined": ("邀请已结束", "Invitation ended", "招待が終了しました"),
    "notice_title_member_joined": ("成员加入", "Member joined", "メンバーが参加しました"),
    "notice_title_member_left": ("成员退出", "Member left", "メンバーが退出しました"),
    "notice_title_write_granted": ("已获得写权限", "Write access granted", "書き込み権限を取得しました"),
    "notice_title_joined_group": ("已加入群组", "Joined the group", "グループに参加しました"),
    "notice_title_announcement": ("管理员公告", "Admin announcement", "管理者からのお知らせ"),
    "notice_title_update": ("更新", "Update", "更新"),
    "notice_title_delivery_failed": ("投递失败", "Delivery failed", "送信できませんでした"),
    "notice_title_read_unsynced": ("已读未同步", "Read receipt not synced", "既読確認を同期できませんでした"),
    "notice_title_letter_unsent": ("信件未发出", "Letter not sent", "手紙を送信できませんでした"),
    "notice_title_handoff": ("转交后还没标为已读", "Handed off, not marked as read", "引き継ぎ後、まだ既読にしていません"),
    "notice_title_delivery_stuck": ("长时间没能推送", "Not pushed for a long time", "長い間プッシュできていません"),

    # Notice texts. The Chinese is what the writers store in "text"; old rows are matched against it.
    "notice_invite_accepted": ("{login} 已接受邀请", "{login} accepted the invitation", "{login} が招待を承諾しました"),
    "notice_invite_not_found": ("未查到 {login} 的邀请或访问权限，可重新邀请",
                                "No invitation or access found for {login}. You can invite them again.",
                                "{login} の招待またはアクセス権が見つかりません。もう一度招待できます。"),
    "notice_invite_not_accepted": ("{login} 没有接受邀请", "{login} did not accept the invitation",
                                   "{login} は招待を承諾しませんでした"),
    "notice_invite_access_lost": ("{login} 已不能访问仓库，不再升为写权限",
                                  "{login} can no longer access the repository, so write access was not granted",
                                  "{login} はリポジトリにアクセスできなくなったため、書き込み権限は付与しません"),
    "notice_invite_expired": ("{login} 的邀请已过期", "The invitation for {login} expired", "{login} への招待の期限が切れました"),
    "notice_handoff_unread": ("「{filename}」转交 24 小时了，还没标为已读。处理完请在 Dot Bridge 里点“标为已读”。",
                              "“{filename}” was handed off 24 hours ago and is not marked as read yet. When it is done, mark it as read in Dot Bridge.",
                              "「{filename}」を引き継いでから 24 時間たちましたが、まだ既読にしていません。処理が済んだら Dot Bridge で既読にしてください。"),
    "notice_delivery_stuck": ("「{filename}」的已读确认或信件试了 {n} 次还没推送出去（{detail}）。网络恢复后会自动推送；也可以在聊天卡片上立即重试或取消。",
                              {"one": "The read receipt or letter “{filename}” was tried {n} time and is not pushed yet ({detail}). It goes out by itself once the network is back; you can also retry now or cancel it on the chat card.",
                               "other": "The read receipt or letter “{filename}” was tried {n} times and is not pushed yet ({detail}). It goes out by itself once the network is back; you can also retry now or cancel it on the chat card."},
                              "「{filename}」の既読確認または手紙は {n} 回試しましたが、まだプッシュできていません（{detail}）。ネットワークが戻ると自動でプッシュします。チャットカードで今すぐ再試行するか取り消すこともできます。"),
    "notice_handoff_legacy": ("旧版转交时自动排上的 {n} 个已读回执已撤下，这些信回到待审。处理完请自己标为已读。",
                              {"one": "The read receipt that an older version queued on handoff was withdrawn ({n} letter), and the letter is back in To review. Mark it as read yourself when it is done.",
                               "other": "The {n} read receipts that an older version queued on handoff were withdrawn, and the letters are back in To review. Mark them as read yourself when they are done."},
                              "旧バージョンが引き継ぎ時に自動で予約した既読確認 {n} 件を取り下げ、手紙をレビュー待ちに戻しました。処理が済んだらご自身で既読にしてください。"),
    "notice_member_joined": ("{name} 已加入群 {label}", "{name} joined {label}", "{name} が {label} に参加しました"),
    "notice_member_left": ("{name} 于 {date} 退出群聊", "{name} left the group chat on {date}",
                           "{name} は {date} にグループチャットを退出しました"),
    "notice_write_granted": ("你已获得 {label} 的写权限", "You now have write access to {label}",
                             "{label} の書き込み権限を取得しました"),
    "notice_joined_group": ("你已正式加入群 {label}", "You have officially joined {label}", "{label} に正式に参加しました"),
    "notice_protocol_auto_updated": ("已把 {label} 的协议自动更新到 {version}",
                                     "Updated the protocol of {label} to {version} automatically",
                                     "{label} のプロトコルを {version} に自動更新しました"),
    "notice_protocol_updated": ("{label} 协议已更新到 {version}（与本机 Dot Bridge 自带模板一致）",
                                "{label} protocol updated to {version} (matches the template that comes with this "
                                "Dot Bridge)",
                                "{label} のプロトコルが {version} に更新されました（この端末の Dot Bridge に付属するテンプレートと一致）"),
    "notice_delivery_failed": ("{filename}：{detail}", "{filename}: {detail}", "{filename}：{detail}"),
}

DIAGNOSTICS = {
    # announcements.py
    "公告须为 1 至 2000 字符的纯文本": ("The announcement must be plain text of 1 to 2,000 characters.",
                            "お知らせは 1～2000 文字のプレーンテキストにしてください。"),
    "公告预览已变化，请重新预览": ("The announcement preview changed. Preview it again.",
                      "お知らせのプレビューが変わりました。再プレビューしてください。"),
    "只读群组无法发公告": ("A read-only group cannot send announcements.", "読み取り専用のグループではお知らせを送信できません。"),
    "只有仓库管理员能发通知": ("Only repository admins can send announcements.",
                    "お知らせを送信できるのはリポジトリの管理者だけです。"),
    "分析失败": ("Analysis failed.", "分析に失敗しました。"),
    # tray/core.py
    "快捷键格式无效（示例：Alt+Z、Ctrl+Shift+S）": ("Invalid shortcut (examples: Alt+Z, Ctrl+Shift+S).",
                                        "ショートカットの形式が無効です（例：Alt+Z、Ctrl+Shift+S）。"),
    "快捷键至少需要一个修饰键和一个字母或数字（示例：Alt+Z）": (
        "A shortcut needs at least one modifier key and a letter or digit (example: Alt+Z).",
        "ショートカットには修飾キーと、英字または数字が 1 つずつ必要です（例：Alt+Z）。",
    ),
    "未知的托盘操作": ("Unknown tray action.", "不明なトレイ操作です。"),
}

# The Japanese title for a protocol update is the same 更新 as in Chinese.
SAME_OK = ("notice_title_update",)
