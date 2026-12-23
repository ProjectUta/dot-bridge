#!/bin/bash
set -euo pipefail

input_script_dir=${BASH_SOURCE[0]}
[[ $input_script_dir == */* ]] && input_script_dir=${input_script_dir%/*} || input_script_dir=.
input_script_dir=${input_script_dir:-/}
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
source "$input_script_dir/install_mac.sh"

# 认本安装的审核窗口只用 install_mac.sh 的 owns_mac_python 一处：安装与卸载认的一样，
# 含 Dot Bridge.app 用 ui --wait 打开的窗口（原来这里另有一份，不认 --wait，--remove-files 会在窗口开着时删目录）。
is_review_window() {
    owns_mac_python "$1" ui
}

stop_review_windows() {
    local candidates pid i
    candidates=$(/usr/bin/pgrep -U "$EUID" -f 'main\.py[[:space:]]+ui([[:space:]]|$)') ||
        [[ $? == 1 ]] || die_local "无法查询审核窗口" "Cannot look up review windows" "確認画面を一覧できません"
    for pid in $candidates; do
        is_review_window "$pid" || continue
        printf "$(install_text '停止本安装的审核窗口 PID %s\n' "Stopping this installation's review window, PID %s\n" "このインストールの確認画面を終了します（PID %s）\n")" "$pid"
        (( ! dry_run )) || continue
        kill -TERM "$pid" 2>/dev/null || ! is_review_window "$pid" ||
            die_local "无法停止审核窗口 PID $pid" "Cannot stop review window PID $pid" "確認画面（PID ${pid}）を終了できません"
        for ((i=0; i<50; i++)); do
            is_review_window "$pid" || break
            /bin/sleep 0.1
        done
        ! is_review_window "$pid" || die_local "审核窗口 PID $pid 没有退出" "Review window PID $pid did not exit" "確認画面（PID ${pid}）が終了しませんでした"
    done
}

uninstall_main() {
    local action=卸载 remove_files=0 dry_run=0 confirmation answer change_lock='' mode='' note='' language
    local home_dir script_dir install_dir label agent_dir marker plist_path record domain owned loaded
    init_mac_paths "$input_script_dir"
    # When run from a deployed copy, default to its own verified location and label.
    if [[ -f $script_dir/.safety-wall-install && ! -L $script_dir/.safety-wall-install ]]; then
        install_dir=$script_dir
        label=$(/usr/bin/sed -n '2p' "$script_dir/.safety-wall-install")
    fi
    while (( $# )); do
        case "$1" in
            -h|--help)
                install_text '用法：bash uninstall_mac.sh (--leave | --no-notify) [--note 附言] [--install-dir 绝对路径] [--label 名称] [--language zh|en|ja] [--remove-files] [--dry-run]
从安装目录运行时默认卸载本安装，保留程序和数据。
保留文件时也停止本安装的托盘，清理其 LaunchAgent 和登记的 Dot Bridge.app。
--leave 退出群聊：先通知其余成员，名单里本人平台标为“已退出”，本人名下未读统一标为已读。
--no-notify 只是重装或换电脑：不通知群里。两者必选其一；在终端运行且未指定时会询问。
退出群聊推不出去时，在终端里可以选重试，或不通知直接卸载；不在终端就停下，什么都不删。
两者都会撤掉本安装写进关联工作目录设置的 Claude 钩子和 BRIDGE_ME（你自己写的 BRIDGE_ME 保留）。
--remove-files 需从终端输入完整安装路径确认，再删除工具、venv、安装时下载的 Python、配置、数据、设备私钥和本安装的 API 密钥。
--language 提示语言（zh、en 或 ja）；本安装存的界面语言优先。
--dry-run 校验目录和安装记录并显示操作（含将推送的通知信全文），无需确认。' \
"Usage: bash uninstall_mac.sh (--leave | --no-notify) [--note text] [--install-dir path] [--label name] [--language zh|en|ja] [--remove-files] [--dry-run]
Run from an installation folder, it uninstalls that installation and keeps the program and data.
Even when keeping files, it stops this installation's tray and removes its LaunchAgents and the registered Dot Bridge.app.
--leave leaves your group chats: notifies the other members first, marks you as left in the member list and marks your unread letters as read.
--no-notify is for only reinstalling or moving to another computer: notifies no one. Choose one of the two; in a terminal you are asked if neither is given.
If leaving cannot be pushed, in a terminal you can retry or uninstall without notifying; without a terminal it stops and deletes nothing.
Both remove the Claude hooks and BRIDGE_ME this installation wrote into the settings of your linked work folders (a BRIDGE_ME you set yourself stays).
--remove-files, once you type the full installation path in a terminal, also deletes the tools, venv, the Python downloaded during install, configuration, data, device private keys and this installation's API keys.
--language sets the language of the messages (zh, en or ja). The language saved in the installation comes first.
--dry-run checks the folder and the installation record and shows what would be done (including the full notice letter to be pushed), with no confirmation." \
'使い方：bash uninstall_mac.sh (--leave | --no-notify) [--note 追記] [--install-dir 絶対パス] [--label 名前] [--language zh|en|ja] [--remove-files] [--dry-run]
インストール先から実行すると、そのインストールをアンインストールし、プログラムとデータは残します。
ファイルを残す場合も、このインストールのトレイを終了し、LaunchAgent と登録済みの Dot Bridge.app を片付けます。
--leave グループチャットを退出します。先にほかのメンバーに通知し、メンバー名簿であなたを退出済みにして、あなた宛ての未読をすべて既読にします。
--no-notify 再インストールやパソコンの移行だけのときに使います。通知しません。2 つのうちどちらかを必ず指定します。ターミナルで指定しなかった場合は確認します。
退出をプッシュできなかったときは、ターミナルなら再試行か、通知せずにアンインストールを選べます。ターミナルでなければ中止し、何も削除しません。
どちらでも、このインストールが関連付けた作業フォルダーの設定に書き込んだ Claude フックと BRIDGE_ME を片付けます（ご自身で設定した BRIDGE_ME は残します）。
--remove-files は、ターミナルでインストール先のフルパスを入力して確認すると、ツール、venv、インストール時にダウンロードした Python、構成、データ、端末の秘密鍵、このインストールの API キーも削除します。
--language メッセージの言語（zh、en、ja）を指定します。インストールに保存された言語が優先されます。
--dry-run フォルダーとインストール記録を確認し、実行内容（プッシュする通知の手紙の全文を含む）を表示します。確認は不要です。'
                printf '\n'
                return 0
                ;;
            --install-dir|--label|--language)
                [[ -n ${2:-} && $2 != --* ]] || die_local "$1 需要非空参数" "$1 requires a value" "$1 の値を指定してください"
                case "$1" in
                    --install-dir) install_dir=$2 ;;
                    --label) label=$2 ;;
                    --language) export DOTBRIDGE_LANG=$(normal_language "$2") ;;
                esac
                shift 2
                ;;
            --remove-files) remove_files=1; shift ;;
            --leave|--no-notify)
                [[ -z $mode ]] || die_local "--leave、--no-notify 只能选一个" "Choose only one of --leave and --no-notify" "--leave、--no-notify はどちらか 1 つだけ指定してください"
                mode=${1#--}; shift ;;
            --note)
                [[ -n ${2:-} && $2 != --dry-run ]] || die_local "--note 需要非空参数" "--note requires a value" "--note の値を指定してください"
                note=$2; shift 2 ;;
            --dry-run) dry_run=1; shift ;;
            *) die_local "未知参数 $1，请查看 --help" "Unknown argument $1. See --help." "不明な引数 $1。--help を確認してください" ;;
        esac
    done

    check_target_path
    # 提示语言：本安装存的界面语言 → --language（命令行给的）→ DOTBRIDGE_LANG → 系统语言，认不出的按英文。
    # 通知、设置清理等辅助进程用同一种。
    language=$(saved_language "$install_dir")
    [[ -z $language ]] || DOTBRIDGE_LANG=$language
    DOTBRIDGE_LANG=$(install_text zh en ja)
    export DOTBRIDGE_LANG
    check_ownership
    if (( remove_files && ! owned )); then
        die_local "删除目录需要与安装记录匹配的安装标记" "Deleting the folder needs an installation marker that matches the receipt" "フォルダーを削除するには、記録と一致するインストールマーカーが必要です"
    fi
    if [[ -z $mode ]]; then
        [[ -t 0 ]] || die_local "非交互卸载请指定 --leave（退出群聊）或 --no-notify（只是重装或换电脑，不通知）" "Without a prompt, specify --leave (leave your group chats) or --no-notify (only reinstalling or moving to another computer: notify no one)" "対話なしでアンインストールするときは、--leave（グループチャットを退出）か --no-notify（再インストールやパソコンの移行だけ。通知しない）を指定してください"
        printf '%s' "$(install_text '这次卸载是退出群聊，还是只是重装或换电脑？
  1) 退出群聊：先通知其余成员，名单里你标为“已退出”，你名下的未读统一标为已读
  2) 只是重装或换电脑：不通知群里，你仍是成员
请输入 1 或 2：' 'Are you leaving your group chats, or only reinstalling or moving to another computer?
  1) Leave your group chats: notify the other members first, mark you as left in the member list and mark your unread letters as read
  2) Only reinstalling or moving to another computer: no group is told and you stay a member
Enter 1 or 2: ' 'グループチャットを退出しますか。それとも再インストールやパソコンの移行だけですか？
  1) グループチャットを退出：先にほかのメンバーに通知し、メンバーリストであなたを退出済みにして、あなた宛ての未読をすべて既読にします
  2) 再インストールやパソコンの移行だけ：グループには通知せず、メンバーのままです
1 または 2 を入力してください：')" >&2
        IFS= read -r answer || die_local "已取消" "Cancelled" "キャンセルしました"
        case "$answer" in
            1) mode=leave ;;
            2) mode=no-notify ;;
            *) die_local "无效选择，已取消，什么都没有改动" "Invalid choice. Cancelled; nothing was changed" "無効な選択です。キャンセルしました。何も変更していません" ;;
        esac
    fi
    local python notify_args=() unmerge_args=()
    python=$(dotbridge_python "$install_dir")
    [[ -z $note ]] || notify_args=(--note "$note")
    unmerge_args=(--unmerge-settings "$install_dir")
    # 每种卸载都撤掉本安装写进工作目录的钩子，并按记录收回本安装加的 BRIDGE_ME（使用者自己写的不动）。
    # 没有安装记录的目录只用 --no-notify 走得到这里，没有可清理的。
    local has_python=0 clean_settings=0
    if (( remove_files || owned )) || [[ $mode != no-notify ]]; then
        clean_settings=1
        if [[ -x $python ]] && "$python" -ISB -c pass >/dev/null 2>&1; then has_python=1; fi
    fi
    if [[ $mode != no-notify ]] && (( ! has_python )); then
        die_local "venv 的 Python 无法运行：${python}。请先恢复基础 Python，在原安装目录重建 venv，再重新运行卸载脚本。若手动清理，请在各关联工作目录的 .claude/settings.local.json 中删除 hooks.SessionStart、hooks.UserPromptSubmit、hooks.SessionEnd、hooks.FileChanged 下调用本安装 $install_dir/main.py session-report、session-start、handoff-inbox、session-end、handoff-wake 的命令条目。" \
            "The venv Python cannot run · ${python}. Restore the base Python, rebuild the venv in the installation folder, then run the uninstaller again. To clean up by hand, delete the command entries under hooks.SessionStart, hooks.UserPromptSubmit, hooks.SessionEnd and hooks.FileChanged that call this installation's $install_dir/main.py session-report, session-start, handoff-inbox, session-end and handoff-wake from .claude/settings.local.json in each linked work folder." \
            "venv の Python を実行できません · ${python}。基になる Python を復元し、インストール先で venv を作り直してから、アンインストールスクリプトを再実行してください。手動で片付ける場合は、関連付けた各作業フォルダーの .claude/settings.local.json で、hooks.SessionStart、hooks.UserPromptSubmit、hooks.SessionEnd、hooks.FileChanged の下にあるこのインストールの $install_dir/main.py session-report、session-start、handoff-inbox、session-end、handoff-wake を呼ぶコマンド項目を削除してください。"
    fi
    # 旧版安装没有卸载通知和设置清理。设置清理可借用本脚本旁边（同一仓库）的新版；通知必须先更新安装。
    # 还不会按记录收回 BRIDGE_ME 的旧版（没有 claude-identity.json）也借用旁边的新版。
    local snapshot_py="$install_dir/install_snapshot.py"
    if ! grep -qF -- 'claude-identity.json' "$snapshot_py" 2>/dev/null &&
            grep -qF -- 'claude-identity.json' "$script_dir/install_snapshot.py" 2>/dev/null; then
        snapshot_py="$script_dir/install_snapshot.py"
    fi
    if [[ $mode != no-notify ]] && ! grep -qF 'add_parser("farewell"' "$install_dir/main.py" 2>/dev/null; then
        die_local "安装的安全墙版本还不支持卸载通知；请先更新安装再卸载，或改用 --no-notify 并自己给群里发信。什么都没有改动" \
            "The installed safety wall does not support uninstall notices yet. Update it before uninstalling, or use --no-notify and write to your groups yourself. Nothing was changed" \
            "インストール済みの安全ウォールはまだアンインストール通知に対応していません。更新してからアンインストールするか、--no-notify を使ってご自身でグループに手紙を送ってください。何も変更していません"
    fi
    if (( clean_settings && has_python )) && ! grep -qF -- '--unmerge-settings' "$snapshot_py" 2>/dev/null; then
        (( ! remove_files )) || die_local "安装的安全墙版本还不能清理 Claude 设置；请先更新安装，或用仓库里新版的 uninstall_mac.sh 运行。什么都没有改动" \
            "The installed safety wall cannot clean up Claude settings yet. Update it first, or run the newer uninstall_mac.sh from the repository. Nothing was changed" \
            "インストール済みの安全ウォールはまだ Claude の設定を片付けられません。先に更新するか、リポジトリにある新しい uninstall_mac.sh で実行してください。何も変更していません"
        printf '%s\n' "$(install_text '警告：找不到可用的 Claude 设置清理脚本，请手动核对关联工作目录的 .claude/settings.local.json。' \
            'Warning: No usable Claude settings cleanup script was found. Check .claude/settings.local.json in your linked work folders by hand.' \
            '警告：使える Claude 設定の片付けスクリプトが見つかりません。関連付けた作業フォルダーの .claude/settings.local.json を手動で確認してください。')" >&2
        clean_settings=0
    fi
    printf '%s\n' "$(install_text '卸载保留共享的 gh 登录。删除安装目录时一并删除设备私钥、runtime/ 和 data/gitconfig。' \
        'Uninstalling keeps the shared gh login. Deleting the installation folder also deletes the device private keys, runtime/ and data/gitconfig.' \
        'アンインストールしても共有の gh ログインは残ります。インストール先を削除すると、端末の秘密鍵、runtime/、data/gitconfig も削除します。')"
    if (( dry_run )); then
        notify_args+=(--dry-run)
        unmerge_args+=(--dry-run)
    elif [[ -d $agent_dir ]]; then
        trap '[[ -z $change_lock ]] || /bin/rmdir -- "$change_lock"' EXIT
        trap 'exit 1' HUP INT TERM
        lock_changes
    fi
    check_target_path
    check_ownership
    check_service
    check_dotbridge
    if (( remove_files && ! dry_run )); then
        (( owned )) || die_local "删除目录需要与安装记录匹配的安装标记" "Deleting the folder needs an installation marker that matches the receipt" "フォルダーを削除するには、記録と一致するインストールマーカーが必要です"
        [[ -t 0 ]] || die_local "删除安装目录需要从终端确认" "Deleting the installation folder needs confirmation in a terminal" "インストール先を削除するには、ターミナルでの確認が必要です"
        printf "$(install_text '此操作会删除工具、venv、安装时下载的 Python、配置、数据、设备私钥和本安装的 API 密钥。请输入完整路径 %s 确认：' \
            "This deletes the tools, venv, the Python downloaded during install, configuration, data, device private keys and this installation's API keys. Type the full path %s to confirm: " \
            'ツール、venv、インストール時にダウンロードした Python、構成、データ、端末の秘密鍵、このインストールの API キーを削除します。確認のためフルパス %s を入力してください：')" "$install_dir" >&2
        if ! IFS= read -r confirmation || [[ $confirmation != "$install_dir" ]]; then
            die_local "确认未通过，已取消卸载" "Confirmation failed. Uninstall cancelled" "確認できなかったため、アンインストールをキャンセルしました"
        fi
        check_target_path
        check_ownership
        [[ $confirmation == "$install_dir" && $owned == 1 ]] || die_local "安装目录身份发生变化" "The installation folder's identity changed" "インストール先の識別情報が変わりました"
        check_service
    fi

    # 退出群聊推不出去时：在终端里让用户选重试，或不通知直接卸载（已推送的通知不会重复发）；不在终端就停下，什么都不删。
    while [[ $mode == leave ]] &&
            ! PATH=$(agent_search_path) "$python" -IB "$install_dir/main.py" farewell --leave ${notify_args[@]+"${notify_args[@]}"}; do
        [[ -t 0 ]] || die_local "通知群里失败，卸载已停止，什么都没有删除。检查网络和 gh 登录后重试（已推送的通知不会重复发），或改用 --no-notify" \
            "Could not notify your groups. Uninstall stopped and nothing was deleted. Check the network and your gh login and retry (notices already pushed are not sent twice), or use --no-notify" \
            "グループへの通知に失敗したため、アンインストールを中止しました。何も削除していません。ネットワークと gh のログインを確認して再試行するか（プッシュ済みの通知は二重に送られません）、--no-notify を使ってください"
        printf '%s' "$(install_text '退出群聊没有推送出去，还什么都没删。
  1) 重试
  2) 不通知，直接卸载
请输入 1 或 2：' 'Leaving your group chats could not be pushed. Nothing has been removed yet.
  1) Retry
  2) Uninstall without notifying
Enter 1 or 2: ' 'グループチャットの退出をプッシュできませんでした。まだ何も削除していません。
  1) 再試行する
  2) 通知せずにアンインストール
1 または 2 を入力してください：')" >&2
        IFS= read -r answer || die_local "已取消，什么都没有删除" "Cancelled; nothing was deleted" "キャンセルしました。何も削除していません"
        case "$answer" in
            1) ;;
            2) mode=no-notify ;;
            *) die_local "已取消，什么都没有删除" "Cancelled; nothing was deleted" "キャンセルしました。何も削除していません" ;;
        esac
    done
    if (( loaded )); then
        printf "$(install_text '卸载任务 %s\n' 'Unloading job %s\n' 'タスク %s を解除します\n')" "$domain/$label"
        (( dry_run )) || /bin/launchctl bootout "$domain/$label" || die_local "无法卸载任务" "Cannot unload job" "タスクを解除できません"
    fi
    stop_dotbridge_tray
    printf "$(install_text '清理托盘任务 %s 和 Dot Bridge 入口 %s\n' 'Removing tray job %s and Dot Bridge entry %s\n' 'トレイタスク %s と Dot Bridge の項目 %s を片付けます\n')" "$tray_label" "$dotbridge_app"
    if exists "$dotbridge_app" && (( ! app_owned )); then
        printf '%s\n' "$(install_text '保留与本安装记录不匹配的 Dot Bridge.app。' "Keeping Dot Bridge.app, which does not match this installation's receipt." 'このインストールの記録と一致しない Dot Bridge.app は残します。')" >&2
    fi
    if (( legacy_app_owned )); then
        printf "$(install_text '清理旧版入口 %s\n' 'Removing legacy app %s\n' '旧アプリ %s を片付けます\n')" "$legacy_app"
    elif (( legacy_owned )) && exists "$legacy_app"; then
        printf "$(install_text '保留与本安装记录不匹配的旧版入口 %s\n' 'Keeping unverified legacy app %s\n' '未確認の旧アプリを残します %s\n')" "$legacy_app" >&2
    fi
    if (( ! dry_run && dotbridge_owned )); then
        /bin/rm -f -- "$tray_plist"
        if (( app_owned )); then
            [[ $(dotbridge_app_digest "$dotbridge_app") == "$app_digest" ]] || die_local "Dot Bridge.app 内容已更改" "Dot Bridge.app has changed" "Dot Bridge.app の内容が変更されています"
            /bin/rm -rf -- "$dotbridge_app"
        fi
        if (( legacy_app_owned )); then
            [[ $(dotbridge_app_digest "$legacy_app" "$legacy_name") == "$legacy_digest" ]] || die_local "旧版应用内容已更改" "The legacy app has changed" "旧アプリの内容が変更されています"
            /bin/rm -rf -- "$legacy_app"
        fi
        if (( legacy_owned )); then /bin/rm -f -- "$legacy_record"; fi
        /bin/rm -f -- "$dotbridge_record"
    fi
    if (( owned )); then
        printf "$(install_text '移除任务文件「%s」\n' 'Removing job file %s\n' 'タスクファイル「%s」を削除します\n')" "$plist_path"
        (( dry_run )) || /bin/rm -f -- "$plist_path"
    fi
    if (( clean_settings )); then
        if (( has_python )); then
            if ! "$python" -IB "$snapshot_py" "${unmerge_args[@]}"; then
                (( ! remove_files )) || die_local "Claude 设置清理失败，没有删除安装目录；处理后用 --no-notify --remove-files 重跑" \
                    "Claude settings cleanup failed, so the installation folder was not deleted. Fix it and run again with --no-notify --remove-files" \
                    "Claude 設定の片付けに失敗したため、インストール先は削除していません。対処してから --no-notify --remove-files で再実行してください"
                printf '%s\n' "$(install_text '警告：Claude 设置清理失败，请手动核对。' 'Warning: Claude settings cleanup failed. Check them by hand.' '警告：Claude 設定の片付けに失敗しました。手動で確認してください。')" >&2
            fi
        else
            printf "$(install_text '警告：venv 的 Python 无法运行：%s。请手动删掉各关联工作目录的 .claude/settings.local.json 中 hooks.SessionStart、hooks.UserPromptSubmit、hooks.SessionEnd、hooks.FileChanged 下调用本安装 %s/main.py session-report、session-start、handoff-inbox、session-end、handoff-wake 的命令条目。\n' \
                "Warning: The venv Python cannot run · %s. Delete by hand the command entries under hooks.SessionStart, hooks.UserPromptSubmit, hooks.SessionEnd and hooks.FileChanged that call this installation's %s/main.py session-report, session-start, handoff-inbox, session-end and handoff-wake from .claude/settings.local.json in each linked work folder.\n" \
                '警告：venv の Python を実行できません · %s。関連付けた各作業フォルダーの .claude/settings.local.json で、hooks.SessionStart、hooks.UserPromptSubmit、hooks.SessionEnd、hooks.FileChanged の下にあるこのインストールの %s/main.py session-report、session-start、handoff-inbox、session-end、handoff-wake を呼ぶコマンド項目を手動で削除してください。\n')" "$python" "$install_dir" >&2
            # BRIDGE_ME 也没收回。记录在 data 里，--remove-files 会把它一起删掉，所以先把内容打出来。
            local identity_records="$install_dir/data/claude-identity.json"
            if [[ -f $identity_records ]]; then
                printf "$(install_text '警告：BRIDGE_ME 也没有收回。本安装写过的文件夹记在 %s（内容见下）：before 为 absent 的，请删掉该文件夹设置里的 env.BRIDGE_ME；为 other 的，请改回 value 里的原值；其余的不用动。\n' \
                    "Warning: BRIDGE_ME was not taken back either. The folders this installation wrote it into are recorded in %s (shown below). Where before is absent, delete env.BRIDGE_ME from that folder's settings; where it is other, set it back to the value recorded; leave the rest.\n" \
                    '警告：BRIDGE_ME も元に戻していません。このインストールが書き込んだフォルダーは %s に記録されています（内容は下記）。before が absent のものはそのフォルダーの設定から env.BRIDGE_ME を削除し、other のものは value の元の値に戻してください。それ以外はそのままにしてください。\n')" "$identity_records" >&2
                /bin/cat -- "$identity_records" >&2 || true
            fi
            # CLAUDE.local.md 和全局 AI 说明文件里的段落、排除文件里的行也没撤掉；登记表同样在 data 里，先打出来。
            local hook_records="$install_dir/data/hook_folders.json"
            if [[ -f $hook_records ]]; then
                printf "$(install_text '警告：CLAUDE.local.md 和全局 AI 说明文件里 Dot Bridge 写的段落、Git 排除文件里它加的行也没有撤掉。记录在 %s（内容见下）：请删掉各 folder 的 CLAUDE.local.md 与 globals 各 path 里 <!-- BEGIN Dot Bridge --> 到 <!-- END Dot Bridge --> 之间的内容，以及各 exclude 文件里 lines 列出的行。\n' \
                    "Warning: The sections Dot Bridge wrote in CLAUDE.local.md and the global AI instruction files, and the lines it added to Git exclude files, were not taken back either. They are recorded in %s (shown below): delete what is between <!-- BEGIN Dot Bridge --> and <!-- END Dot Bridge --> in the CLAUDE.local.md of each folder and in each path under globals, and the lines listed under lines from each exclude file.\n" \
                    '警告：CLAUDE.local.md とグローバルな AI 説明ファイルに Dot Bridge が書いた説明、Git の除外ファイルに追加した行も元に戻していません。記録は %s にあります（内容は下記）。各 folder の CLAUDE.local.md と globals の各 path にある <!-- BEGIN Dot Bridge --> と <!-- END Dot Bridge --> の間と、各 exclude ファイルの lines にある行を削除してください。\n')" "$hook_records" >&2
                /bin/cat -- "$hook_records" >&2 || true
            fi
        fi
    fi
    stop_review_windows
    if (( dry_run )); then
        if (( remove_files )); then
            printf "$(install_text '终端确认后删除「%s」和安装记录「%s」\n' 'After confirmation in a terminal, deleting %s and the receipt %s\n' 'ターミナルで確認後、「%s」と記録「%s」を削除します\n')" "$install_dir" "$ownership_record"
        else
            printf "$(install_text '保留安装目录「%s」\n' 'Keeping the installation folder %s\n' 'インストール先「%s」を残します\n')" "$install_dir"
        fi
        return 0
    fi
    if (( remove_files )); then
        (
            cd -P -- "${install_dir%/*}/"
            check_target_path
            check_ownership
            [[ $confirmation == "$install_dir" && $owned == 1 &&
               ! -L ./${install_dir##*/} && ./${install_dir##*/} -ef $install_dir ]] ||
                die_local "安装目录身份发生变化" "The installation folder's identity changed" "インストール先の識別情報が変わりました"
            if (( has_python )); then
                "$python" -IB "$script_dir/install_snapshot.py" --remove-api-credentials "$install_dir" ||
                    die_local "无法清理本安装的 API 密钥，已保留安装目录" "Could not remove this installation's API keys. The installation folder was kept" "このインストールの API キーを削除できなかったため、インストール先は残しました"
            else
                printf '%s\n' "$(install_text '警告：Python 无法运行，请在钥匙串中手动清理本安装的 API 密钥。' "Warning: Python cannot run. Remove this installation's API keys from Keychain by hand." '警告：Python を実行できません。キーチェーンからこのインストールの API キーを手動で削除してください。')" >&2
            fi
            if ! /bin/rm -rf -- "./${install_dir##*/}" || exists "$install_dir"; then
                die_local "未能完整删除安装目录，请检查残留路径「${install_dir}」。安装记录保留在「${ownership_record}」" \
                    "Could not delete the whole installation folder. Check what is left at ${install_dir}. The receipt is kept at ${ownership_record}" \
                    "インストール先を完全には削除できませんでした。残っている「${install_dir}」を確認してください。記録は「${ownership_record}」に残しています"
            fi
        )
        /bin/rm -f -- "$ownership_record"
    elif (( owned )); then
        if [[ $ownership_record == "$record" ]]; then
            ownership_record=$(retained_receipt) || die_local "无法读取安装目录身份" "Cannot identify installation folder" "インストール先を識別できません"
            ! exists "$ownership_record" || die_local "保留文件的归属记录已存在" "A receipt for the kept files already exists" "残したファイルの記録がすでにあります"
            /bin/mv -- "$record" "$ownership_record"
            printf "$(install_text '保留文件的安装记录已改名为 %s\n' 'Renamed the receipt of the kept files to %s\n' '残したファイルの記録の名前を %s に変更しました\n')" "$ownership_record"
        fi
        printf "$(install_text '以后要删除安装目录和安装记录，请运行：\nbash %q --install-dir %q --label %q --no-notify --remove-files\n' \
            'To delete the installation folder and the receipt later, run:\nbash %q --install-dir %q --label %q --no-notify --remove-files\n' \
            '後でインストール先と記録を削除するには、次を実行してください：\nbash %q --install-dir %q --label %q --no-notify --remove-files\n')" \
            "$script_dir/uninstall_mac.sh" "$install_dir" "$label"
        printf "$(install_text '如果已手动删除安装目录，请手动删除安装记录「%s」。\n' 'If you already deleted the installation folder by hand, delete the receipt %s by hand too.\n' 'インストール先を手動で削除済みの場合は、記録「%s」も手動で削除してください。\n')" "$ownership_record"
    fi
    printf "$(install_text '已卸载 %s。\n' 'Uninstalled %s.\n' '%s をアンインストールしました。\n')" "$label"
    exit 0
}

uninstall_main "$@"
