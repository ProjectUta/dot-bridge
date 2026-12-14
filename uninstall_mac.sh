#!/bin/bash
set -euo pipefail

input_script_dir=${BASH_SOURCE[0]}
[[ $input_script_dir == */* ]] && input_script_dir=${input_script_dir%/*} || input_script_dir=.
input_script_dir=${input_script_dir:-/}
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
source "$input_script_dir/install_mac.sh"

is_review_window() {
    local pid=$1 owner status executable line suffix cwd launcher
    read -r owner status < <(/bin/ps -p "$pid" -o uid= -o stat=) || return 1
    [[ $owner == "$EUID" && $status != Z* ]] || return 1
    executable=$(/bin/ps -ww -p "$pid" -o comm=) || return 1
    [[ ${executable##*/} =~ ^[Pp]ython([0-9]+(\.[0-9]+)*t?)?$ ]] || return 1
    line=$(/bin/ps -ww -p "$pid" -o command=) || return 1
    while [[ $line == *" --stay" || $line == *" --client" ]]; do line=${line% *}; done
    case "$line" in
        *" $install_dir/main.py ui") suffix=" $install_dir/main.py ui" ;;
        *" main.py ui"|*" ./main.py ui")
            cwd=$(/usr/sbin/lsof -a -p "$pid" -d cwd -Fn 2>/dev/null | /usr/bin/sed -n 's/^n//p') || return 1
            [[ $cwd -ef $install_dir ]] || return 1
            suffix=" main.py ui"
            [[ $line != *" ./main.py ui" ]] || suffix=" ./main.py ui"
            ;;
        *) return 1 ;;
    esac
    launcher=${line%"$suffix"}
    while [[ $launcher =~ [[:space:]]-[IBSEsu]+$ ]]; do launcher=${launcher% *}; done
    [[ $launcher == "$executable" || $launcher -ef $executable || $launcher == "$install_dir/venv/bin/python" ||
       $launcher =~ ^[Pp]ython([0-9]+(\.[0-9]+)*t?)?$ ]]
}

stop_review_windows() {
    local candidates pid i
    candidates=$(/usr/bin/pgrep -U "$EUID" -f 'main\.py[[:space:]]+ui([[:space:]]|$)') ||
        [[ $? == 1 ]] || die "无法查询审核窗口"
    for pid in $candidates; do
        is_review_window "$pid" || continue
        printf '停止本安装的审核窗口 PID %s\n' "$pid"
        (( ! dry_run )) || continue
        kill -TERM "$pid" 2>/dev/null || ! is_review_window "$pid" || die "无法停止审核窗口 PID $pid"
        for ((i=0; i<50; i++)); do
            is_review_window "$pid" || break
            /bin/sleep 0.1
        done
        ! is_review_window "$pid" || die "审核窗口 PID $pid 没有退出"
    done
}

uninstall_main() {
    local action=卸载 remove_files=0 dry_run=0 confirmation change_lock='' mode='' note=''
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
                cat <<'EOF'
用法：bash uninstall_mac.sh (--leave | --stay | --no-notify) [--note 附言] [--install-dir 绝对路径] [--label 名称] [--remove-files] [--dry-run]
从安装目录运行时默认卸载本安装，保留程序和数据。
保留文件时也停止本安装的托盘，清理其 LaunchAgent 和登记的 Dot Bridge.app。
--leave 退出群聊：先通知其余成员，名单里本人平台标为“已退出”，本人名下未读统一标为已读。
--stay 留在群里，只卸载安全墙：先通知其余成员。
--no-notify 不通知（例如马上重装）。三者必选其一；在终端运行且未指定时会询问。
--leave 和 --stay 都会清理本安装的 Claude 钩子；--leave 同时清除关联工作目录设置中的 BRIDGE_ME。
--remove-files 也会清理钩子，并需从终端输入完整安装路径确认删除工具、venv、安装时下载的 Python、配置、数据、设备私钥和本安装的 API 密钥。
--dry-run 校验目录和安装记录并显示操作（含将推送的通知信全文），无需确认。
EOF
                return 0
                ;;
            --install-dir|--label)
                [[ -n ${2:-} && $2 != --* ]] || die "$1 需要非空参数"
                case "$1" in
                    --install-dir) install_dir=$2 ;;
                    --label) label=$2 ;;
                esac
                shift 2
                ;;
            --remove-files) remove_files=1; shift ;;
            --leave|--stay|--no-notify)
                [[ -z $mode ]] || die "--leave、--stay、--no-notify 只能选一个"
                mode=${1#--}; shift ;;
            --note)
                [[ -n ${2:-} && $2 != --dry-run ]] || die "--note 需要非空参数"
                note=$2; shift 2 ;;
            --dry-run) dry_run=1; shift ;;
            *) die "未知参数 $1，请查看 --help" ;;
        esac
    done

    check_target_path
    check_ownership
    if (( remove_files && ! owned )); then
        die "删除目录需要与安装记录匹配的安装标记"
    fi
    if [[ -z $mode ]]; then
        [[ -t 0 ]] || die "非交互卸载请指定 --leave（退出群聊）、--stay（留在群里）或 --no-notify（不通知）"
        printf '卸载后你还留在群里吗？
  1) 退出群聊
  2) 留在群里，只卸载安全墙
  3) 不通知（马上重装）
请输入 1、2 或 3：' >&2
        IFS= read -r confirmation || die "已取消"
        case "$confirmation" in
            1) mode=leave ;;
            2) mode=stay ;;
            3) mode=no-notify ;;
            *) die "无效选择，已取消，什么都没有改动" ;;
        esac
    fi
    local python="$install_dir/venv/bin/python" notify_args=() unmerge_args=()
    [[ -z $note ]] || notify_args=(--note "$note")
    unmerge_args=(--unmerge-settings "$install_dir")
    [[ $mode != leave ]] || unmerge_args+=(--drop-identity)
    local has_python=0 clean_settings=0
    if (( remove_files )) || [[ $mode != no-notify ]]; then
        clean_settings=1
        if [[ -x $python ]] && "$python" -ISB -c pass >/dev/null 2>&1; then has_python=1; fi
    fi
    if [[ $mode != no-notify ]] && (( ! has_python )); then
        die "venv 的 Python 无法运行：${python}。请先恢复基础 Python，在原安装目录重建 venv，再重新运行卸载脚本。若手动清理，请在各关联工作目录的 .claude/settings.local.json 中删除 hooks.SessionStart 下调用本安装 $install_dir/main.py session-report 的命令条目。"
    fi
    # 旧版安装没有卸载通知和设置清理。设置清理可借用本脚本旁边（同一仓库）的新版；通知必须先更新安装。
    local snapshot_py="$install_dir/install_snapshot.py"
    if ! grep -qF -- '--unmerge-settings' "$snapshot_py" 2>/dev/null &&
            grep -qF -- '--unmerge-settings' "$script_dir/install_snapshot.py" 2>/dev/null; then
        snapshot_py="$script_dir/install_snapshot.py"
    fi
    if [[ $mode != no-notify ]] && ! grep -qF 'add_parser("farewell"' "$install_dir/main.py" 2>/dev/null; then
        die "安装的安全墙版本还不支持卸载通知；请先更新安装再卸载，或改用 --no-notify 并自己给群里发信。什么都没有改动"
    fi
    if (( clean_settings && has_python )) && ! grep -qF -- '--unmerge-settings' "$snapshot_py" 2>/dev/null; then
        (( ! remove_files )) || die "安装的安全墙版本还不能清理 Claude 设置；请先更新安装，或用仓库里新版的 uninstall_mac.sh 运行。什么都没有改动"
        printf '警告：找不到可用的 Claude 设置清理脚本，请手动核对关联工作目录的 .claude/settings.local.json。\n' >&2
        clean_settings=0
    fi
    printf '卸载保留共享的 gh 登录。删除安装目录时一并删除设备私钥、runtime/ 和 data/gitconfig。\n'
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
        (( owned )) || die "删除目录需要与安装记录匹配的安装标记"
        [[ -t 0 ]] || die "删除安装目录需要从终端确认"
        printf '此操作会删除工具、venv、安装时下载的 Python、配置、数据、设备私钥和本安装的 API 密钥。请输入完整路径 %s 确认：' "$install_dir" >&2
        if ! IFS= read -r confirmation || [[ $confirmation != "$install_dir" ]]; then
            die "确认未通过，已取消卸载"
        fi
        check_target_path
        check_ownership
        [[ $confirmation == "$install_dir" && $owned == 1 ]] || die "安装目录身份发生变化"
        check_service
    fi

    if [[ $mode != no-notify ]]; then
        PATH=$(agent_search_path) "$python" -IB "$install_dir/main.py" farewell "--$mode" ${notify_args[@]+"${notify_args[@]}"} ||
            die "通知群里失败，卸载已停止，什么都没有删除。检查网络和 gh 登录后重试（已推送的通知不会重复发），或改用 --no-notify"
    fi
    if (( loaded )); then
        printf '卸载任务 %s\n' "$domain/$label"
        (( dry_run )) || /bin/launchctl bootout "$domain/$label" || die "无法卸载任务"
    fi
    stop_dotbridge_tray
    printf '清理托盘任务 %s 和 Dot Bridge 入口 %s\n' "$tray_label" "$dotbridge_app"
    if exists "$dotbridge_app" && (( ! app_owned )); then
        printf '保留与本安装记录不匹配的 Dot Bridge.app。\n' >&2
    fi
    if (( legacy_app_owned )); then
        printf '清理旧版入口 %s\n' "$legacy_app"
    elif (( legacy_owned )) && exists "$legacy_app"; then
        printf '保留与本安装记录不匹配的旧版入口 %s\n' "$legacy_app" >&2
    fi
    if (( ! dry_run && dotbridge_owned )); then
        /bin/rm -f -- "$tray_plist"
        if (( app_owned )); then
            [[ $(dotbridge_app_digest "$dotbridge_app") == "$app_digest" ]] || die "Dot Bridge.app 内容已更改"
            /bin/rm -rf -- "$dotbridge_app"
        fi
        if (( legacy_app_owned )); then
            [[ $(dotbridge_app_digest "$legacy_app" "$legacy_name") == "$legacy_digest" ]] || die "旧版应用内容已更改"
            /bin/rm -rf -- "$legacy_app"
        fi
        if (( legacy_owned )); then /bin/rm -f -- "$legacy_record"; fi
        /bin/rm -f -- "$dotbridge_record"
    fi
    if (( owned )); then
        printf '移除任务文件「%s」\n' "$plist_path"
        (( dry_run )) || /bin/rm -f -- "$plist_path"
    fi
    if (( clean_settings )); then
        if (( has_python )); then
            if ! "$python" -IB "$snapshot_py" "${unmerge_args[@]}"; then
                (( ! remove_files )) || die "Claude 设置清理失败，没有删除安装目录；处理后用 --no-notify --remove-files 重跑"
                printf '警告：Claude 设置清理失败，请手动核对。\n' >&2
            fi
        else
            printf '警告：venv 的 Python 无法运行：%s。请手动删掉各关联工作目录的 .claude/settings.local.json 中 hooks.SessionStart 下调用本安装 %s/main.py session-report 的命令条目。\n' "$python" "$install_dir" >&2
        fi
    fi
    stop_review_windows
    if (( dry_run )); then
        if (( remove_files )); then
            printf '终端确认后删除「%s」和安装记录「%s」\n' "$install_dir" "$ownership_record"
        else
            printf '保留安装目录「%s」\n' "$install_dir"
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
                die "安装目录身份发生变化"
            if (( has_python )); then
                "$python" -IB "$script_dir/install_snapshot.py" --remove-api-credentials "$install_dir" ||
                    die "无法清理本安装的 API 密钥，已保留安装目录"
            else
                printf '警告：Python 无法运行，请在钥匙串中手动清理本安装的 API 密钥。\n' >&2
            fi
            if ! /bin/rm -rf -- "./${install_dir##*/}" || exists "$install_dir"; then
                die "未能完整删除安装目录，请检查残留路径「${install_dir}」。安装记录保留在「${ownership_record}」"
            fi
        )
        /bin/rm -f -- "$ownership_record"
    elif (( owned )); then
        if [[ $ownership_record == "$record" ]]; then
            ownership_record=$(retained_receipt) || die "无法读取安装目录身份"
            ! exists "$ownership_record" || die "保留文件的归属记录已存在"
            /bin/mv -- "$record" "$ownership_record"
            printf '保留文件的安装记录已改名为 %s\n' "$ownership_record"
        fi
        printf '以后要删除安装目录和安装记录，请运行：\nbash %q --install-dir %q --label %q --no-notify --remove-files\n' \
            "$script_dir/uninstall_mac.sh" "$install_dir" "$label"
        printf '如果已手动删除安装目录，请手动删除安装记录「%s」。\n' "$ownership_record"
    fi
    printf '已卸载 %s。\n' "$label"
    exit 0
}

uninstall_main "$@"
