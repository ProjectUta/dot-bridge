"""Notice center, tray and announcement texts. Pure data."""

MESSAGES = {
    # The tray: the balloon title and the pending count next to the status line in the tooltip.
    "notice_tray_title": ("Dot Bridge 通知", "Dot Bridge notification", "Dot Bridge の通知"),
    "notice_tray_pending_suffix": ("；待审 {n} 封", " {n} to review.", "レビュー待ち {n} 件。"),
    "notice_tray_pending_prefix": ("待审 {n} 封；", "{n} to review. ", "レビュー待ち {n} 件。"),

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
    "关闭托盘失败（退出码 {number}）": ("Could not close the tray (exit code {number}).",
                             "トレイを閉じられませんでした（終了コード {number}）。"),
}

# The Japanese title for a protocol update is the same 更新 as in Chinese.
SAME_OK = ("notice_title_update",)
