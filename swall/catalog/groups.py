"""Group administration texts: adding, inviting, leaving, bridges and protocol upgrades. Pure data."""

MESSAGES = {
    # The mute card (bridgeadmin.mute), each said once (design §4.2): what the others do, what this device does, the
    # review each member does. The unmute card's one line.
    "grp_mute_others": (
        "别人：不再默认发给你、不 @ 你、不等你的回执；群里的决定视为你同意。仍用旧版 Dot Bridge 的成员照旧 @ 你、等你，"
        "他们的信要你标已读才能归档。",
        "Others: letters no longer go to you by default, you are not @mentioned and no one waits for your read receipt; "
        "the group's decisions count as agreed by you. Members still on an older Dot Bridge @mention you and wait for "
        "you as before: their letters are archived only once you mark them as read.",
        "ほかのメンバー：既定の宛先に含めず、メンションせず、既読も待ちません。グループの決定には同意したものとみなします。"
        "旧バージョンの Dot Bridge を使うメンバーはこれまでどおりメンションして待つため、その手紙はあなたが既読にするまで"
        "アーカイブされません。",
    ),
    "grp_mute_here": (
        "本机：信照收，不提醒、不算待办（待审里的 {n} 封会移出）；安全告警照常。",
        {"one": "This device: letters still come, with no reminders and not as to-dos ({n} letter waiting to be "
                "reviewed leaves the list); security warnings as before.",
         "other": "This device: letters still come, with no reminders and not as to-dos ({n} letters waiting to be "
                  "reviewed leave the list); security warnings as before."},
        "この端末：手紙は届きますが通知せず、対応待ちにもしません（レビュー待ちの {n} 件は一覧から外れます）。"
        "セキュリティ警告はこれまでどおりです。",
    ),
    "grp_mute_review": (
        "每位成员要审一次这条名单改动。",
        "Every member reviews this change of the member list once.",
        "メンバーはそれぞれ、このメンバーリストの変更を一度レビューします。",
    ),
    "grp_unmute_note": (
        "静音期间到的信留在聊天里，算未读，不标新、不提醒；之后的新信照常提醒。",
        "Letters that came while muted stay in the chat, unread, not marked new and not reminded of; new letters from "
        "now on remind you as before.",
        "ミュート中に届いた手紙はチャットに未読のまま残り、新着の表示も通知もしません。これから届く手紙はこれまでどおり通知します。",
    ),
    # Leaving a group that is not the repository's default one (groupadmin.leave_group), after grp_leave_also.
    "grp_leave_subgroup": (
        "同一个仓的其他群不受影响",
        "The other groups of the same repository are not affected.",
        "同じリポジトリのほかのグループには影響しません。",
    ),
    # A new group in a repository (bridgeadmin.subgroup_preview_lines): said in every preview, also on the command line.
    "grp_subgroup_shared": (
        "这个仓库的所有协作者都能读这个群的信。",
        "Everyone with access to this repository can read this group's letters.",
        "このリポジトリにアクセスできる人は全員、このグループの手紙を読めます。",
    ),
    "grp_subgroup_old_versions": (
        "仍用旧版 Dot Bridge 的成员会把这个群的每次改动当作告警。",
        "Members still on an older Dot Bridge will see every change in this group as a warning.",
        "古い Dot Bridge を使っているメンバーには、このグループの変更がすべて警告として表示されます。",
    ),
    # Access to a repository is to all of its groups (bridgeadmin.reads_every_group): an invitation says so.
    "grp_reads_every_group": (
        "{name} 将能读这个仓库里所有群的信。",
        "{name} will be able to read the letters of every group in this repository.",
        "{name} はこのリポジトリのすべてのグループの手紙を読めるようになります。",
    ),
    "grp_invite_note_shared": ("{text}{more}", "{text} {more}", "{text}{more}"),
    # Inviting someone who can read the repository already into another group of it: nothing to send.
    "grp_invite_collaborator": (
        "{name} 已经能访问 {repo}，不用再发邀请：请他在 Dot Bridge 的“添加”里粘贴仓库链接，从这个仓库的群里选择“{group}”加入。"
        "他加入并审核后，Dot Bridge 会把他登记进本群名单。",
        "{name} can access {repo} already, so no invitation is needed. Ask them to paste the repository link under Add "
        "in Dot Bridge and join “{group}” from the groups of the repository. Once they have joined and reviewed it, Dot "
        "Bridge adds them to this group's member list.",
        "{name} は既に {repo} にアクセスできるため、招待は不要です。Dot Bridge の「追加」にリポジトリのリンクを貼り付け、"
        "このリポジトリのグループから「{group}」を選んで参加するよう伝えてください。参加して確認が済むと、Dot Bridge "
        "がこのグループのメンバーリストに登録します。",
    ),
    # The same for the default group of a repository that has others too: its row in that list has the repository's key.
    "grp_invite_collaborator_default": (
        "{name} 已经能访问 {repo}，不用再发邀请：请他在 Dot Bridge 的“添加”里粘贴仓库链接，从这个仓库的群里选择默认群（{repo}）加入。"
        "他加入并审核后，Dot Bridge 会把他登记进本群名单。",
        "{name} can access {repo} already, so no invitation is needed. Ask them to paste the repository link under Add "
        "in Dot Bridge and join the default group ({repo}) from the groups of the repository. Once they have joined and "
        "reviewed it, Dot Bridge adds them to this group's member list.",
        "{name} は既に {repo} にアクセスできるため、招待は不要です。Dot Bridge の「追加」にリポジトリのリンクを貼り付け、"
        "このリポジトリのグループから既定のグループ（{repo}）を選んで参加するよう伝えてください。参加して確認が済むと、"
        "Dot Bridge がこのグループのメンバーリストに登録します。",
    ),
    "grp_leave_readonly": (
        "只读群无法通知其他成员，只会从本机移除",
        "This group is read-only, so other members cannot be notified. It will only be removed from this device.",
        "読み取り専用のグループのため、ほかのメンバーには通知できません。この端末から削除するだけです。",
    ),
    "grp_leave_absent": (
        "本人不在群中，只会从本机移除",
        "You are not a member of this group. It will only be removed from this device.",
        "このグループのメンバーではないため、この端末から削除するだけです。",
    ),
    "grp_leave_departed": (
        "将 {name} 的名单平台改为已退出（{date}），随后清理本机群组",
        "{name} will be marked as left ({date}) in the member list, then the group will be removed from this device.",
        "メンバーリストで {name} を退出済み（{date}）にしてから、この端末のグループを削除します。",
    ),
    # What leaving also takes back from the group's working folder (as unlinking does), after one of the above.
    "grp_leave_workdir": (
        "还会撤掉 {folder} 里会话开头的信件提醒，账号是 Dot Bridge 加的就删掉或改回原样，你自己写的保留",
        "The reminder at the start of each session is also taken out of {folder}; the account goes, or goes back to "
        "what it was, if Dot Bridge added it, and stays if you wrote it.",
        "{folder} からセッション開始時の手紙のリマインダーも削除します。アカウントは Dot Bridge が追加したものなら"
        "削除するか元に戻し、ご自身で書いたものは残します。",
    ),
    # The same when the reminder is out already (the user took it out) and only the account may go back.
    "grp_leave_workdir_account": (
        "还会收回 {folder} 里的账号：是 Dot Bridge 加的就删掉或改回原样，你自己写的保留",
        "The account in {folder} also goes, or goes back to what it was, if Dot Bridge added it, and stays if you "
        "wrote it.",
        "{folder} のアカウントも、Dot Bridge が追加したものなら削除するか元に戻し、ご自身で書いたものは残します。",
    ),
    # And the section of CLAUDE.local.md there (the AI handoff instructions in working folders were on).
    "grp_leave_workdir_rules": (
        "{folder} 里 CLAUDE.local.md 中 Dot Bridge 写的交接说明也会删掉，你自己写的内容不动",
        "The handoff section Dot Bridge wrote in CLAUDE.local.md in {folder} also goes; what you wrote there stays.",
        "{folder} の CLAUDE.local.md に Dot Bridge が書いた引き継ぎ説明も削除します。ご自身の内容はそのままです。",
    ),
    "grp_leave_also": ("{text}；{more}", "{text} {more}", "{text}{more}"),
    "grp_invite_note": (
        "给 {name} 发只读仓库邀请；接受后自动 @ 他并附安装链接；装好 Dot Bridge 加入后自动升为写权限。",
        "Sends {name} a read-only repository invitation. Once it is accepted, Dot Bridge @mentions them with "
        "the install link. After they install Dot Bridge and join, they get write access automatically.",
        "{name} に読み取り専用のリポジトリ招待を送ります。承諾されると、インストール用リンクを付けて自動で "
        "@メンションします。Dot Bridge をインストールして参加すると、自動で書き込み権限に切り替わります。",
    ),
    "grp_invite_note_personal": (
        "个人仓库在 GitHub 上只能给写权限，对方接受后直接能写。接受后自动 @ {name} 并附安装链接。",
        "A personal repository on GitHub can only grant write access, so they can write as soon as they accept. "
        "Once it is accepted, Dot Bridge @mentions {name} with the install link.",
        "GitHub の個人リポジトリでは書き込み権限しか付与できないため、承諾するとすぐに書き込めます。"
        "承諾後、インストール用リンクを付けて {name} に自動で @メンションします。",
    ),
    "grp_invite_sent": ("已邀请：{name}", "Invitation sent to {name}.", "{name} に招待を送りました。"),
    "grp_overwrite_warning": (
        "未找到原模板，将整份覆盖本群对 PROTOCOL.md 或 TEMPLATE.md 的改动",
        "The original template was not found. This group's changes to PROTOCOL.md or TEMPLATE.md "
        "will be overwritten in full.",
        "元のテンプレートが見つかりません。このグループによる PROTOCOL.md または TEMPLATE.md の変更は"
        "すべて上書きされます。",
    ),
    "grp_merge_summary": (
        "保留 {keep} 处本群改动，加入 {add} 处新内容，有 {conflict} 处需要你选。",
        "This group's changes kept: {keep}. New parts added: {add}. Choices needed: {conflict}.",
        "このグループの変更を {keep} か所残し、新しい内容を {add} か所追加します。{conflict} か所は選択が必要です。",
    ),
    "grp_merge_summary_received": (
        "保留 {keep} 处本群改动，加入 {add} 处新内容，发布者已选择 {conflict} 处冲突。",
        "This group's changes kept: {keep}. New parts added: {add}. Conflicts resolved by the publisher: {conflict}.",
        "このグループの変更を {keep} か所残し、新しい内容を {add} か所追加しました。"
        "{conflict} か所の競合は公開者が選択済みです。",
    ),
    # Who can read the repository of a group being joined or bridged (repoinfo.preview_lines).
    "grp_exposure_public": (
        "公开仓库：信件、成员名单和状态全世界都能看到，删掉了也会留在历史里。",
        "Public repository: anyone can see the letters, member list and status, and deleting them leaves them in "
        "the history.",
        "公開リポジトリ：手紙、メンバーリスト、ステータスは誰でも見られ、削除しても履歴に残ります。",
    ),
    "grp_exposure_internal": (
        "企业内所有成员都能读这个仓库。",
        "Every member of the enterprise can read this repository.",
        "エンタープライズのメンバー全員がこのリポジトリを読めます。",
    ),
    "grp_exposure_unknown": (
        "未能确认这个仓库是否公开。",
        "Could not confirm whether this repository is public.",
        "このリポジトリが公開かどうか確認できませんでした。",
    ),
    "grp_public_ok_hint": (
        "确认时加 --public-ok，表示你知道这是公开仓库。",
        "Add --public-ok when you confirm, to say you know the repository is public.",
        "確定するときに --public-ok を付けて、公開リポジトリであることを承知していると示してください。",
    ),
    # An announcement to a public repository (main.py announce): a comment anyone can read.
    "grp_announce_public": (
        "公开仓库：这条公告全世界都能看到，删掉了也会留在历史里。",
        "Public repository: anyone can see this announcement, and deleting it leaves it in the history.",
        "公開リポジトリ：このお知らせは誰でも見られ、削除しても履歴に残ります。",
    ),
    "grp_diff_original": ("原文", "Original", "元の内容"),
    "grp_diff_group": ("本群", "This group", "このグループ"),
    "grp_diff_template": ("新模板", "New template", "新しいテンプレート"),
    "grp_notice_joined_group": ("你已正式加入群 {group}", "You have joined {group}.", "{group} に正式に参加しました。"),
    "grp_notice_protocol_updated": (
        "已把 {group} 的协议自动更新到 {version}",
        "The protocol of {group} was updated to {version} automatically.",
        "{group} のプロトコルを {version} に自動で更新しました。",
    ),
    "grp_notice_invite_accepted": ("{name} 已接受邀请", "{name} accepted the invitation.", "{name} が招待を承諾しました。"),
    "grp_notice_invite_unconfirmed": (
        "未查到 {name} 的邀请或访问权限，可重新邀请",
        "No invitation or access was found for {name}. You can invite them again.",
        "{name} への招待もアクセス権も見つかりません。もう一度招待できます。",
    ),
    "grp_notice_invite_declined": (
        "{name} 没有接受邀请",
        "{name} did not accept the invitation.",
        "{name} は招待を承諾しませんでした。",
    ),
    "grp_notice_access_lost": (
        "{name} 已不能访问仓库，不再升为写权限",
        "{name} can no longer access the repository and will not get write access.",
        "{name} はリポジトリにアクセスできなくなったため、書き込み権限には切り替えません。",
    ),
    "grp_notice_write_granted": (
        "你已获得 {group} 的写权限",
        "You now have write access to {group}.",
        "{group} の書き込み権限を取得しました。",
    ),
    "grp_notice_invite_expired": (
        "{name} 的邀请已过期",
        "The invitation for {name} expired.",
        "{name} への招待の期限が切れました。",
    ),
    # Console lines of main.py farewell, shown by the uninstall scripts in their language (DOTBRIDGE_LANG).
    # The letter, its commit message and the log stay Chinese; {me} and {sha} are not translated.
    "grp_bye_owed": (
        "[{group}] 已通知过（{sha}），不重复发信",
        "[{group}] Already notified ({sha}); no second letter is sent",
        "[{group}] 通知済みです（{sha}）。手紙は二重に送りません",
    ),
    "grp_bye_owed_mention": (
        "[{group}] 已通知过（{sha}）；@ 仍未发出：{detail}",
        "[{group}] Already notified ({sha}); the @ mention is still not sent: {detail}",
        "[{group}] 通知済みです（{sha}）。@ メンションはまだ送信できていません：{detail}",
    ),
    "grp_bye_offline": (
        "；联网失败，没能检查退出后新到的信（{detail}）",
        "; could not connect, so letters that arrived after you left were not checked ({detail})",
        "。接続できなかったため、退出後に届いた手紙は確認していません（{detail}）",
    ),
    "grp_bye_dry_notified": (
        "[{group}] 干跑：已通知过（{sha}），具体内容请在审核窗口查看。",
        "[{group}] Dry run: already notified ({sha}). See the details in the review window.",
        "[{group}] プレビュー：通知済みです（{sha}）。詳しくはレビュー画面で確認してください。",
    ),
    "grp_bye_dry_found": (
        "[{group}] 干跑：远端已有本人的通知（{sha}），具体内容请在审核窗口查看。",
        "[{group}] Dry run: the remote already has your notice ({sha}). See the details in the review window.",
        "[{group}] プレビュー：リモートには自分の通知が既にあります（{sha}）。詳しくはレビュー画面で確認してください。",
    ),
    "grp_bye_dry_nothing_new": (
        "[{group}] 干跑：已通知过（{sha}），也没有新的未读。具体内容请在审核窗口查看。",
        "[{group}] Dry run: already notified ({sha}), and nothing new is unread. See the details in the review window.",
        "[{group}] プレビュー：通知済みで（{sha}）、新しい未読もありません。詳しくはレビュー画面で確認してください。",
    ),
    "grp_bye_departed": (
        "[{group}] {me} 已是“已退出”，也没有未读，不再通知",
        "[{group}] {me} is already marked as left and has nothing unread. No notice is sent.",
        "[{group}] {me} は既に退出済みで未読もないため、通知しません。",
    ),
    "grp_bye_dry_head": (
        "[{group}] 干跑，以 {base} 为基准将提交：",
        "[{group}] Dry run. Based on {base}, this would be committed:",
        "[{group}] プレビュー。{base} を基準に次の内容をコミットします：",
    ),
    "grp_bye_recipients": ("收件人：{names}", "Recipients: {names}", "宛先：{names}"),
    "grp_bye_plan_departed": (
        "修改成员名单中的本人退出状态",
        "Mark yourself as left in the member list",
        "メンバーリストで自分を退出済みにする",
    ),
    "grp_bye_plan_ticked": (
        "勾选本人回执 {n} 封，其中归档 {archived} 封",
        {"one": "Mark your read receipt in {n} letter (archived: {archived})",
         "other": "Mark your read receipts in {n} letters (archived: {archived})"},
        "自分の既読欄にチェック：{n} 通（うちアーカイブ {archived} 通）",
    ),
    "grp_bye_plan_letter_ticked": ("  - 勾选：{name}", "  - Mark as read: {name}", "  - 既読にする：{name}"),
    "grp_bye_plan_letter_archived": ("  - 勾选并归档：{name}", "  - Mark as read and archive: {name}",
                                     "  - 既読にしてアーカイブ：{name}"),
    "grp_bye_plan_letter_kept": ("  - 不勾（--keep）：{name}", "  - Left unread (--keep): {name}",
                                 "  - 既読にしない（--keep）：{name}"),
    # The uninstall scripts do not pass --keep: said so, for their dry run shows this too.
    "grp_bye_plan_keep_hint": (
        "直接运行 main.py farewell 时，加 --keep <文件名> 可以剔除其中某封（可写多次）；卸载时不能剔除。",
        "Running main.py farewell yourself, add --keep <file name> to leave a letter out (as many times as needed); "
        "uninstalling cannot leave any out.",
        "main.py farewell を直接実行するときは --keep <ファイル名> で手紙を外せます（複数回指定できます）。"
        "アンインストールでは外せません。",
    ),
    "grp_bye_plan_skipped": (
        "无法勾选（格式错误或过大）{n} 封",
        {"one": "Cannot mark (malformed or too large): {n} letter",
         "other": "Cannot mark (malformed or too large): {n} letters"},
        "チェックできない手紙（形式エラーまたはサイズ超過）：{n} 通",
    ),
    "grp_bye_plan_notify": (
        "将通知 {n} 位收件人",
        {"one": "Notify {n} recipient", "other": "Notify {n} recipients"},
        "{n} 人の宛先に通知する",
    ),
    "grp_bye_plan_no_letter": ("不发通知信", "No notice letter", "通知の手紙は送らない"),
    "grp_bye_plan_details": (
        "具体内容请在审核窗口查看。",
        "See the details in the review window.",
        "詳しくはレビュー画面で確認してください。",
    ),
    "grp_bye_pushed_leave": (
        "[{group}] 已推送 {sha}：{me} 退出群聊",
        "[{group}] Pushed {sha}: {me} left the group chat",
        "[{group}] {sha} をプッシュしました：{me} がグループチャットを退出",
    ),
    "grp_bye_pushed_stay": (
        "[{group}] 已推送 {sha}：{me} 卸载了安全墙",
        "[{group}] Pushed {sha}: {me} uninstalled the safety wall",
        "[{group}] {sha} をプッシュしました：{me} が安全ウォールをアンインストール",
    ),
    "grp_bye_pushed_ticked": (
        "[{group}] 已推送 {sha}：{me} 退出后补勾 {n} 封",
        {"one": "[{group}] Pushed {sha}: after leaving, {me} marked {n} more read receipt",
         "other": "[{group}] Pushed {sha}: after leaving, {me} marked {n} more read receipts"},
        "[{group}] {sha} をプッシュしました：{me} が退出後に届いた {n} 通にチェック",
    ),
    "grp_bye_mention_failed": (
        "警告：@ 提醒没有发出（{detail}）。信已在 inbox，大家开会话或扫描时会看到；也可以稍后在仓库里运行 main.py mention {path}",
        "Warning: the @ mention was not sent ({detail}). The letter is in the inbox, and members see it when they "
        "start a session or scan. You can also run main.py mention {path} in the repository later.",
        "警告：@ メンションを送信できませんでした（{detail}）。手紙は inbox にあり、各メンバーがセッションを始めたときや"
        "スキャンしたときに表示されます。後でリポジトリで main.py mention {path} を実行することもできます。",
    ),
    "grp_bye_failed": (
        "[{group}] 通知失败：{detail}",
        "[{group}] Notice failed: {detail}",
        "[{group}] 通知できませんでした：{detail}",
    ),
    # Leaving every group skips one that nothing can be pushed to however often it is tried ({detail}: why).
    "grp_bye_skipped": (
        "[{group}] 推送不了，跳过、不通知：{detail}",
        "[{group}] Skipped without a notice, as it cannot be pushed to: {detail}",
        "[{group}] プッシュできないため、通知せずにスキップしました：{detail}",
    ),
    # Leaving every group skips one whose member list does not have the user ({detail} says so): nothing to leave.
    "grp_bye_not_listed": (
        "[{group}] 不用退出，跳过、不通知：{detail}",
        "[{group}] Skipped without a notice, as there is nothing to leave: {detail}",
        "[{group}] 退出する必要がないため、通知せずにスキップしました：{detail}",
    ),
    "grp_bye_error": ("安全墙：{detail}", "Safety wall: {detail}", "安全ウォール：{detail}"),
    "grp_bye_dry_failed": (
        "干跑未完成，具体内容请在审核窗口查看。",
        "The dry run did not finish. See the details in the review window.",
        "プレビューを完了できませんでした。詳しくはレビュー画面で確認してください。",
    ),
}

DIAGNOSTICS = {
    "子群名须为 1 至 40 个小写字母、数字或连字符，以字母或数字开头": (
        "A group's folder name is 1 to 40 lowercase letters, digits or hyphens, starting with a letter or digit.",
        "グループのフォルダー名は、英小文字・数字・ハイフンの 1～40 文字で、英字か数字で始めてください。",
    ),
    "子群必须写明 github 仓库": ("Another group of a repository needs its github repository.",
                         "リポジトリのほかのグループには github のリポジトリが必要です。"),
    "子群只能按桥目录审核（scope 须为 bridge）": (
        "Another group of a repository is reviewed in its own folder only (scope must be bridge).",
        "リポジトリのほかのグループは、そのフォルダーだけを確認します（scope は bridge にしてください）。",
    ),
    "这个仓库里没有这个群": ("This repository has no such group.", "このリポジトリにそのグループはありません。"),
    "不是子群的文件夹": ("That is not the folder of another group of the repository.",
                  "リポジトリのほかのグループのフォルダーではありません。"),
    "这个仓库还没有默认群（或是设备仓库），不能新建子群": (
        "This repository has no default group yet (or it is a device repository), so no group can be added to it.",
        "このリポジトリにはまだ既定のグループがない（または端末リポジトリの）ため、グループを追加できません。",
    ),
    "子群所在的文件夹不是普通目录": ("The folder that holds the repository's other groups is not a plain folder.",
                       "リポジトリのほかのグループを入れるフォルダーが通常のフォルダーではありません。"),
    "这个仓库里已有同名的群（不分大小写）": ("This repository has a group of that name already (in any case).",
                             "このリポジトリには同じ名前のグループが既にあります（大文字・小文字を区別しません）。"),
    "子群已推送，本机登记失败，请用 add-group --group 加入：{detail}": (
        "The group was pushed, but registering it on this device failed. Join it with add-group --group. {detail}",
        "グループはプッシュしましたが、この端末への登録に失敗しました。add-group --group で参加してください。{detail}",
    ),
    "小群需要独立的稀疏克隆，请留空克隆目录或选择新目录或空目录。已有工作树可以关联为工作目录。": (
        "A subgroup needs its own sparse clone. Leave the clone folder blank or choose a new or empty folder. "
        "You can link an existing worktree as the working folder.",
        "小グループには専用のスパースクローンが必要です。クローン先は空欄にするか、新しいフォルダーまたは空のフォルダーを選んでください。"
        "既存の Git ワークツリーは作業フォルダーとして連携できます。",
    ),
    "请选择新目录、空目录或此仓库的克隆根目录": (
        "Choose a new folder, an empty folder, or the root of a clone of this repository.",
        "新しいフォルダー、空のフォルダー、またはこのリポジトリのクローンのルートを選んでください。",
    ),
    "群组键无效": ("Invalid group key.", "グループキーが無効です。"),
    "GitHub 返回的仓库名称无效": ("GitHub returned an invalid repository name.", "GitHub から返されたリポジトリ名が無効です。"),
    "你没有这个仓库的管理员权限，请让仓库管理员邀请": (
        "You are not an admin of this repository. Ask a repository admin to send the invitation.",
        "このリポジトリの管理者権限がありません。リポジトリの管理者に招待を依頼してください。",
    ),
    "GitHub 未返回支持的仓库所有者类型": (
        "GitHub did not return a supported repository owner type.",
        "GitHub から対応しているリポジトリ所有者の種類が返されませんでした。",
    ),
    "已审提交无效": ("Invalid reviewed commit.", "確認済みコミットが無効です。"),
    "Claude 设置必须是 JSON 对象": ("Claude settings must be a JSON object.", "Claude の設定は JSON オブジェクトにしてください。"),
    "该仓库还没有桥，请使用 create-bridge 建桥": (
        "This repository has no bridge yet. Create one with create-bridge.",
        "このリポジトリにはまだブリッジがありません。create-bridge でブリッジを作成してください。",
    ),
    "无效的 GitHub 用户名": ("Invalid GitHub username.", "GitHub ユーザー名が無効です。"),
    "成员名单存在大小写重复的身份": (
        "The member list has names that differ only in letter case.",
        "メンバーリストに大文字と小文字だけが異なる名前があります。",
    ),
    "该群协议版本较新，请更新 Dot Bridge": (
        "This group uses a newer protocol. Update Dot Bridge.",
        "このグループは新しいプロトコルを使っています。Dot Bridge を更新してください。",
    ),
    "群组显示名须为单行文本": ("The group display name must be a single line.", "グループの表示名は 1 行で入力してください。"),
    "群组显示名须为 1 至 40 个可打印字符": (
        "The group display name must be 1–40 printable characters.",
        "グループの表示名は表示できる文字を 1～40 文字で入力してください。",
    ),
    "群组未添加": ("This group has not been added.", "このグループは追加されていません。"),
    "旧版全局备注无法归属到唯一群组": (
        "Nicknames saved by an older version cannot be assigned to a single group.",
        "旧バージョンで保存したニックネームを 1 つのグループに割り当てられません。",
    ),
    "工作目录与 Dot Bridge 克隆重叠": (
        "The working folder overlaps the Dot Bridge clone.",
        "作業フォルダーが Dot Bridge のクローンと重なっています。",
    ),
    "找不到该文件夹": ("Folder not found.", "フォルダーが見つかりません。"),
    "该文件夹不是 Git 工作树，它的下一层却有 Git 项目：写在这里的说明会被下面所有项目的会话读到。"
    "请选其中一个项目，或单独建一个文件夹": (
        "This folder is not a Git worktree, but there are Git projects right below it: instructions written here "
        "would be read by the sessions of all of them. Choose one of the projects, or make a folder of its own.",
        "このフォルダーは Git ワークツリーではなく、すぐ下に Git プロジェクトがあります。ここに書いた説明は、その下の"
        "すべてのプロジェクトのセッションに読まれます。いずれかのプロジェクトを選ぶか、専用のフォルダーを作成してください。",
    ),
    "该文件夹已关联另一个仓库的群，不同仓库的群不能共用一个文件夹": (
        "This folder is linked to a group of another repository. Groups of different repositories cannot share a folder.",
        "このフォルダーは別のリポジトリのグループに関連付けられています。異なるリポジトリのグループで同じフォルダーは使えません。",
    ),
    "你在该文件夹已关联的群里用的是另一个成员名，一个文件夹只能用一个成员名": (
        "You go by another member name in the group this folder is linked to. A folder can have only one member name.",
        "このフォルダーに関連付けたグループでは、別のメンバー名を使っています。1 つのフォルダーで使えるメンバー名は 1 つだけです。",
    ),
    "工作目录不能是用户主目录或磁盘根目录": (
        "The working folder cannot be your home folder or the root of a drive.",
        "作業フォルダーにホームフォルダーやドライブのルートは使えません。",
    ),
    "工作目录不能与 Dot Bridge 安装目录重叠": (
        "The working folder cannot overlap the Dot Bridge install folder.",
        "作業フォルダーを Dot Bridge のインストールフォルダーと重ねることはできません。",
    ),
    "Claude 设置无法自动清理，请检查 settings.local.json": (
        "Cannot clean up the Claude settings. Check settings.local.json.",
        "Claude 設定を自動で片付けられません。settings.local.json を確認してください。",
    ),
    "Git 已跟踪该文件夹的 .claude/settings.local.json 或其备份，Dot Bridge 不往里写，免得本机路径和账号被提交进群仓库。"
    "请先让 Git 不再跟踪它（git rm --cached），或关掉信件提醒": (
        "Git tracks .claude/settings.local.json or its backup in this folder, so Dot Bridge does not write into it: "
        "this device's paths and your account would be committed to the group's repository. Have Git stop tracking "
        "it (git rm --cached), or turn the reminder off.",
        "このフォルダーの .claude/settings.local.json またはそのバックアップは Git で管理されているため、Dot Bridge は"
        "書き込みません。この端末のパスとアカウントがグループのリポジトリにコミットされてしまいます。Git の管理から外す"
        "（git rm --cached）か、リマインダーをオフにしてください。",
    ),
    "找不到可用的 Git，无法确认该文件夹的设置不会进 Git": (
        "No usable Git was found, so Dot Bridge cannot make sure this folder's settings stay out of Git.",
        "使える Git が見つからないため、このフォルダーの設定が Git に入らないことを確認できません。",
    ),
    '该文件夹的 .gitignore 让 Git 不忽略 Dot Bridge 要写的文件，Dot Bridge 不往里写，免得本机路径和账号被提交进群仓库': (
        "This folder's .gitignore keeps Git from ignoring the files Dot Bridge would write, so Dot Bridge does not write them: this device's paths and your account would be committed to the group's repository.",
        'このフォルダーの .gitignore により、Dot Bridge が書き込むファイルが Git の対象外になりません。この端末のパスとアカウントがグループのリポジトリにコミットされてしまうため、書き込みません。',
    ),
    "会话钩子选项必须是布尔值": ("The session hook option must be true or false.",
                          "セッションフックのオプションは true か false で指定してください。"),
    "目标群组不符": ("The target group does not match.", "対象のグループが一致しません。"),
    "退出预览已变化，请重新预览": ("The leave preview changed. Preview again.", "退出のプレビューが変わりました。再プレビューしてください。"),
    "退出日期已变化，请重新预览": ("The leave date changed. Preview again.", "退出日が変わりました。再プレビューしてください。"),
    "预览哈希无效": ("Invalid preview hash.", "プレビューのハッシュが無効です。"),
    "预览基准无效，请重新预览": ("Invalid preview base. Preview again.", "プレビューの基準が無効です。再プレビューしてください。"),
    "远端历史已回退或替换，请重新预览": (
        "The remote history was rewound or replaced. Preview again.",
        "リモートの履歴が巻き戻されたか置き換えられました。再プレビューしてください。",
    ),
    "远端的小群文件夹已变更，请返回编辑并重新预览。若小群已存在，请在侧边栏的“添加”里选择该小群加入。": (
        "The remote subgroup folder changed. Go back to edit and preview again. If the subgroup exists, select it under Add in the sidebar to join.",
        "リモートの小グループのフォルダーが変更されました。編集に戻って再度プレビューしてください。既にある場合はサイドバーの「追加」で選んで参加してください。",
    ),
    "远端已有桥变更，请改用 add-group 加入": (
        "The remote already has bridge changes. Join with add-group instead.",
        "リモートに既にブリッジの変更があります。代わりに add-group で参加してください。",
    ),
    "远端成员名单已变化，请重新预览": (
        "The member list on the remote changed. Preview again.",
        "リモートのメンバーリストが変わりました。再プレビューしてください。",
    ),
    "群组已添加": ("This group is already added.", "このグループは追加済みです。"),
    "建桥提示选项必须是布尔值": (
        "The AGENTS.md hint option for a new bridge must be a boolean.",
        "ブリッジ作成時の AGENTS.md 案内オプションは真偽値で指定してください。",
    ),
    "群组已被另一个窗口加入": ("Another window already added this group.", "別のウィンドウがこのグループを既に追加しました。"),
    "群组配置已变化，请重新预览": ("The group settings changed. Preview again.", "グループの設定が変わりました。再プレビューしてください。"),
    "请先确认群组的已审基准": (
        "Confirm the group's reviewed baseline first.",
        "先にグループの確認済みの基準を承認してください。",
    ),
    "该群协议版本较新，只读加入，请更新 Dot Bridge": (
        "This group uses a newer protocol, so it was joined read-only. Update Dot Bridge.",
        "このグループは新しいプロトコルのため読み取り専用で参加しています。Dot Bridge を更新してください。",
    ),
    "远端成员名单已变化，请审核后重新预览": (
        "The member list on the remote changed. Review it, then preview again.",
        "リモートのメンバーリストが変わりました。確認してから再プレビューしてください。",
    ),
    # The group's own information (GROUP.md, swall/groupinfo.py) and the card that changes it.
    "远端群信息已变化，请审核后重新预览": (
        "The group info on the remote changed. Review it, then preview again.",
        "リモートのグループ情報が変わりました。確認してから再プレビューしてください。",
    ),
    "群信息没有变化": ("The group info is unchanged.", "グループ情報は変わっていません。"),
    # Muting the group (bridgeadmin.mute): who cannot, and a card that no longer fits the roster.
    "静音选项必须是布尔值": ("The mute option must be true or false.", "ミュートの指定は true か false にしてください。"),
    "只读群不能静音": ("A read-only group cannot be muted.", "読み取り専用のグループはミュートできません。"),
    "你不在成员名单里": ("You are not on the member list.", "あなたはメンバーリストにいません。"),
    "你还没有入群，不能静音": ("You have not joined the group yet, so you cannot mute it.",
                       "まだグループに参加していないため、ミュートできません。"),
    "你已退出该群": ("You have left this group.", "このグループは退出済みです。"),
    "你已静音该群": ("You have muted this group already.", "このグループはすでにミュートしています。"),
    "你没有静音该群": ("You have not muted this group.", "このグループはミュートしていません。"),
    "群组用途须为开发、闲聊或其他": (
        "The group's purpose must be Development, Chat or Other.",
        "グループの目的は開発、雑談、その他のいずれかにしてください。",
    ),
    "对应的项目须为 GitHub 的 owner/name 或 1 至 40 个字符的名字": (
        "The project must be a GitHub owner/name, or a name of 1–40 characters.",
        "対応するプロジェクトは GitHub の owner/name か、1～40 文字の名前にしてください。",
    ),
    "GROUP.md 过大": ("GROUP.md is too large.", "GROUP.md が大きすぎます。"),
    "GROUP.md 应以 --- 开始和结束": ("GROUP.md must start and end with ---.", "GROUP.md は --- で始まり --- で終わる必要があります。"),
    "GROUP.md 的每一行应为“字段: 值”": (
        "Each line of GROUP.md must read “field: value”.",
        "GROUP.md の各行は「項目: 値」の形にしてください。",
    ),
    "GROUP.md 有重复的字段": ("GROUP.md has a field twice.", "GROUP.md に同じ項目が 2 回あります。"),
    "GROUP.md 不是普通文件或过大": ("GROUP.md is not a regular file, or it is too large.",
                                "GROUP.md が通常のファイルでないか、大きすぎます。"),
    "无法验证 GitHub 用户，请检查账号和连接": (
        "Could not verify the GitHub user. Check the account and your connection.",
        "GitHub ユーザーを確認できません。アカウントと接続を確認してください。",
    ),
    "未找到该 GitHub 用户": ("GitHub user not found.", "GitHub ユーザーが見つかりません。"),
    "他已经在群里了": ("This person is already in the group.", "この人は既にグループに参加しています。"),
    "他已经能访问这个仓库": ("This person can already access the repository.", "この人は既にリポジトリにアクセスできます。"),
    "本机已有该成员的待办邀请": (
        "This device already has a pending invitation for this member.",
        "この端末には、このメンバーへの保留中の招待が既にあります。",
    ),
    "远端桥版本或成员名单已变化": (
        "The bridge version or member list on the remote changed.",
        "リモートのブリッジのバージョンまたはメンバーリストが変わりました。",
    ),
    "本机身份与 GitHub 登录用户不符": (
        "The identity on this device does not match the signed-in GitHub user.",
        "この端末の ID がログイン中の GitHub ユーザーと一致しません。",
    ),
    "需要有写权限的成员升级": (
        "A member with write access must upgrade this group.",
        "書き込み権限のあるメンバーが更新する必要があります。",
    ),
    "该群协议版本不受支持，请更新 Dot Bridge": (
        "This group's protocol version is not supported. Update Dot Bridge.",
        "このグループのプロトコルのバージョンには対応していません。Dot Bridge を更新してください。",
    ),
    "远端协议文件或历史已变化，请审核后重新预览": (
        "The protocol files or history on the remote changed. Review them, then preview again.",
        "リモートのプロトコルファイルまたは履歴が変わりました。確認してから再プレビューしてください。",
    ),
    "协议文件不是普通文件或超过预览上限": (
        "A protocol file is not a regular file or exceeds the preview limit.",
        "プロトコルファイルが通常のファイルでないか、プレビューの上限を超えています。",
    ),
    "冲突选择已变化，请重新预览": ("The conflict choices changed. Preview again.", "競合の選択が変わりました。再プレビューしてください。"),
    "该群没有可用的协议升级": ("No protocol upgrade is available for this group.", "このグループに利用できるプロトコル更新はありません。"),
    "预览后远端已变化，请重新预览": ("The remote changed after the preview. Preview again.", "プレビュー後にリモートが変わりました。再プレビューしてください。"),
    "升级提交只能修改指定协议文件": (
        "The upgrade commit may change only the listed protocol files.",
        "更新のコミットで変更できるのは指定したプロトコルファイルだけです。",
    ),
    "合并结果与本群协议相同，无需提交": (
        "The merged result matches this group's protocol. Nothing to commit.",
        "マージ結果はこのグループのプロトコルと同じです。コミットは不要です。",
    ),
    "已审基准变化，请重新预览": ("The reviewed baseline changed. Preview again.", "確認済みの基準が変わりました。再プレビューしてください。"),
    "推送失败，远端可能已变化，请重新预览": (
        "Push failed. The remote may have changed. Preview again.",
        "プッシュに失敗しました。リモートが変わった可能性があります。再プレビューしてください。",
    ),
    "首次发布标准桥模板，规定群聊协作流程和信件格式。": (
        "First standard bridge template. It sets how the group chat works and the letter format.",
        "標準のブリッジテンプレートの初版です。グループチャットの進め方と手紙の形式を定めています。",
    ),
    "AI 可通过 main.py send 展示完整预览，经用户同意后再确认发信。": (
        "AI can show the full preview with main.py send and confirm sending only after the user agrees.",
        "AI は main.py send でプレビュー全体を示し、ユーザーの同意を得てから送信を確定できます。",
    ),
    "冲突选择无效，请重新预览": ("Invalid conflict choices. Preview again.", "競合の選択が無効です。再プレビューしてください。"),
    "请逐处选择保留本群的或用新模板的，再确认升级": (
        "For each conflict, choose this group's version or the new template, then confirm the upgrade.",
        "競合ごとにこのグループの内容か新しいテンプレートを選んでから、更新を確定してください。",
    ),
    "解读条数不符": ("The number of explanations does not match.", "解説の数が一致しません。"),
    "群组配置已变化，请重新打开群组": ("The group settings changed. Open the group again.", "グループの設定が変わりました。グループを開き直してください。"),
    "github 应为 GitHub 所有者/仓库名": (
        "github must be a GitHub owner/repository name.",
        "github には GitHub の所有者/リポジトリ名を指定してください。",
    ),
    "github 仓库名后有重复的 .git": (
        "The github repository name ends with .git twice.",
        "github のリポジトリ名の末尾に .git が重複しています。",
    ),
    "旧仓库名无效": ("Invalid legacy repository name.", "旧形式のリポジトリ名が無効です。"),
    "缺少有效的旧仓库名": ("A valid legacy repository name is missing.", "有効な旧形式のリポジトリ名がありません。"),
    "群组显示名无效": ("Invalid group display name.", "グループの表示名が無効です。"),
    "群组 scope 无效": ("Invalid group scope.", "グループの scope が無効です。"),
    "GitHub 分页响应无效": ("GitHub returned an invalid paginated response.", "GitHub のページ分割された応答が無効です。"),
    "没有找到桥目录的提交": ("No commit was found for the bridge folder.", "ブリッジフォルダーのコミットが見つかりません。"),
    "本机邀请状态无效": ("The invitation state on this device is invalid.", "この端末の招待の状態が無効です。"),
    "群组已移除": ("This group was removed.", "このグループは削除されました。"),
    "身份不一致：config.json 的 me 是 {login}，{detail} 是 {identity}。请先核对是谁在卸载，改正后再重试；什么都没有改动": (
        "Identity mismatch: me in config.json is {login}, but {detail} is {identity}. Check who is uninstalling, "
        "correct it and try again. Nothing was changed.",
        "ID が一致しません：config.json の me は {login} ですが、{detail} は {identity} です。アンインストールして"
        "いるのが誰かを確認し、修正してから再試行してください。何も変更していません。",
    ),
    "环境变量 BRIDGE_ME": ("the BRIDGE_ME environment variable", "環境変数 BRIDGE_ME"),
    "{name} 的 BRIDGE_ME": ("BRIDGE_ME in {name}", "{name} の BRIDGE_ME"),
    "在 contracts.md 里找不到唯一的本人名单行": (
        "contracts.md must have exactly one member list row for you.",
        "contracts.md のメンバーリストに自分の行が 1 つだけ必要です。",
    ),
    "修改名单后核对失败，已取消": (
        "The member list check failed after the change. Cancelled.",
        "メンバーリストの変更後の確認に失敗したため、取り消しました。",
    ),
    # Errors of main.py farewell (farewell.py) and the results of send._post that it prints.
    "附言最多 {number} 字符": ("The note can have at most {number} characters.", "添え書きは {number} 文字までです。"),
    "附言不能以 --- 开头，也不能包含单独一行的已读确认标题": (
        "The note cannot start with --- or contain the read receipts heading on a line of its own.",
        "添え書きは --- で始められず、既読確認の見出しだけの行も含められません。",
    ),
    "{login} 不在成员名单里": ("{login} is not on the member list.", "{login} はメンバーリストにいません。"),
    "{login} 已是“已退出”，不能再以成员身份通知": (
        "{login} is already marked as left and cannot notify the group as a member.",
        "{login} は既に退出済みのため、メンバーとして通知できません。",
    ),
    "通知信格式自检失败：{detail}": (
        "The notice letter failed its own format check: {detail}",
        "通知の手紙が形式チェックに通りませんでした：{detail}",
    ),
    "通知信超过信件大小上限": ("The notice letter exceeds the letter size limit.", "通知の手紙が手紙のサイズ上限を超えています。"),
    "kind 必须是 leave 或 stay": ("kind must be leave or stay.", "kind には leave か stay を指定してください。"),
    "--keep 没对上要勾选的信：{detail}": (
        "--keep matches no letter that would be marked as read: {detail}",
        "--keep に既読にする予定の手紙と一致しないものがあります：{detail}",
    ),
    "--keep 要和 --repo 一起用：文件名按群算": (
        "--keep needs --repo: file names are per group.",
        "--keep は --repo と一緒に指定してください。ファイル名はグループごとです。",
    ),
    "远端已变化，请重新预览退出群聊": (
        "The remote changed. Preview leaving the group again.",
        "リモートが変わりました。グループからの退出をもう一度プレビューしてください。",
    ),
    "推送失败（远端一直在变或网络不通），什么都没有删除，请稍后重试": (
        "Push failed (the remote kept changing or the network is down). Nothing was deleted. Try again later.",
        "プッシュできませんでした（リモートが変わり続けているか、ネットワークにつながりません）。何も削除していません。"
        "しばらくしてから再試行してください。",
    ),
    "已发过 @，跳过重复提醒": ("The @ mention was already sent, so it is not repeated.", "@ メンションは送信済みのため、繰り返しません。"),
    "没有在群的提醒对象": ("No one in the group to mention.", "メンションする相手がグループにいません。"),
    "已向收件人发送 @": ("Sent the @ mention to the recipients.", "宛先に @ メンションを送信しました。"),
    "这是公开仓库，确认推送前请先勾选“我知道这是公开仓库”（命令行加 --public-ok）": (
        "This repository is public. Before you confirm the push, tick “I know this repository is public” (on the "
        "command line, add --public-ok).",
        "公開リポジトリです。プッシュを確定する前に「公開リポジトリであることを承知しています」にチェックを入れてください"
        "（コマンドラインでは --public-ok を付けます）。",
    ),
}
