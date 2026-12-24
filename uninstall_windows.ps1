param(
    [string]$InstallDir,
    [switch]$Leave,
    [switch]$NoNotify,
    [switch]$RemoveFiles,
    [ValidateSet('zhCN','zh','en','ja')][string]$Language,
    [switch]$FromApps,
    [string]$Note,
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'
# 输出被管道接走时（例如 AI 代跑），非中文代码页会把中文变成乱码：临时改用 UTF-8，结束时还原。
$consoleEncoding = [Console]::OutputEncoding
$previousLanguage = $env:DOTBRIDGE_LANG
try {
    if ([Console]::IsOutputRedirected) { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false }

    $taskName = 'GroupchatSafetyWall'
    # 提示（含托盘脚本清理桌面入口等）的语言：本安装存的界面语言 → -Language（从“应用”卸载时由安装程序按所选语言传）
    # → DOTBRIDGE_LANG → Windows 显示语言，认不出的按英文。存的语言要等下面定了安装目录才读得到。
    $installLanguage = if ($Language) { $Language } else { $env:DOTBRIDGE_LANG }
    . (Join-Path $PSScriptRoot 'swall\tray\startup_windows.ps1')
    $interactive = -not ($MyInvocation.ExpectingInput -or [Console]::IsInputRedirected -or -not [Environment]::UserInteractive -or
                          [Environment]::GetCommandLineArgs() -contains '-NonInteractive')

    function Get-FullPath([string]$Path) {
        $full = [IO.Path]::GetFullPath($ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Path))
        return $full.TrimEnd('\')
    }

    # 安装目录：参数 > 本脚本所在的安装副本 > 安装脚本的默认位置。
    if ($InstallDir) {
        $dir = Get-FullPath $InstallDir
    } elseif (Test-Path -LiteralPath (Join-Path $PSScriptRoot 'installed_commit.txt') -PathType Leaf) {
        $dir = Get-FullPath $PSScriptRoot
    } else {
        $dir = Get-FullPath (Join-Path $env:LOCALAPPDATA 'GroupchatSafetyWall')
    }
    $savedLanguage = Get-DotBridgeSavedLanguage $dir
    if ($savedLanguage) { $installLanguage = $savedLanguage }
    # 设置清理、清理 API 密钥等辅助进程（install_snapshot.py）用同一种语言，结束时还原。
    $env:DOTBRIDGE_LANG = Get-DotBridgeLanguage
    $isInstall = (Test-Path -LiteralPath (Join-Path $dir 'installed_commit.txt') -PathType Leaf) -and
                 (Test-Path -LiteralPath (Join-Path $dir 'main.py') -PathType Leaf)
    $python = Get-DotBridgePython $dir
    $hasConfig = Test-Path -LiteralPath (Join-Path $dir 'config.json') -PathType Leaf

    # 卸载后还在不在群里：退出群聊（先通知群里），或只是重装或换电脑（不通知）。
    $chosen = @()
    if ($Leave) { $chosen += 'leave' }
    if ($NoNotify) { $chosen += 'none' }
    if ($chosen.Count -gt 1) { throw (Get-DotBridgeText '-Leave、-NoNotify 只能选一个。' 'Choose only one of -Leave and -NoNotify.' '-Leave、-NoNotify はどちらか 1 つだけ指定してください。') }
    if ($chosen.Count -eq 1) {
        $mode = $chosen[0]
    } elseif (-not $interactive) {
        throw (Get-DotBridgeText '非交互卸载请指定 -Leave（退出群聊）或 -NoNotify（只是重装或换电脑，不通知）。' 'Without a prompt, specify -Leave (leave your group chats) or -NoNotify (only reinstalling or moving to another computer: notify no one).' '対話なしでアンインストールするときは、-Leave（グループチャットを退出）か -NoNotify（再インストールやパソコンの移行だけ。通知しない）を指定してください。')
    } else {
        Write-Output (Get-DotBridgeText '这次卸载是退出群聊，还是只是重装或换电脑？' 'Are you leaving your group chats, or only reinstalling or moving to another computer?' 'グループチャットを退出しますか。それとも再インストールやパソコンの移行だけですか？')
        Write-Output (Get-DotBridgeText '  1) 退出群聊：先通知其余成员，名单里你标为“已退出”，你名下的未读统一标为已读' '  1) Leave your group chats: notify the other members first, mark you as left in the member list and mark your unread letters as read' '  1) グループチャットを退出：先にほかのメンバーに通知し、メンバーリストであなたを退出済みにして、あなた宛ての未読をすべて既読にします')
        Write-Output (Get-DotBridgeText '  2) 只是重装或换电脑：不通知群里，你仍是成员' '  2) Only reinstalling or moving to another computer: no group is told and you stay a member' '  2) 再インストールやパソコンの移行だけ：グループには通知せず、メンバーのままです')
        Write-Output (Get-DotBridgeText '换目录时请保留旧文件并在空目录重装，重新关联工作目录、加入群组并重新输入 API 密钥。不要复制 config.json 或 data。核实新安装后再删除原件。' 'To move to another folder, keep the old files and reinstall into an empty folder, then link your work folders, join your groups and enter your API keys again. Do not copy config.json or data. Delete the originals only after checking the new installation.' '別のフォルダーへ移すときは、古いファイルを残したまま空のフォルダーに再インストールし、作業フォルダーの関連付け、グループへの参加、API キーの入力をやり直してください。config.json や data はコピーしないでください。新しいインストールを確認してから元のファイルを削除してください。')
        $mode = switch (Read-Host (Get-DotBridgeText '请输入 1 或 2' 'Enter 1 or 2' '1 または 2 を入力してください')) {
            '1' { 'leave' }
            '2' { 'none' }
            default { throw (Get-DotBridgeText '无效选择，已取消，什么都没有改动。' 'Invalid choice. Cancelled; nothing was changed.' '無効な選択です。キャンセルしました。何も変更していません。') }
        }
    }

    # 要不要删除本机全部文件。
    if ($RemoveFiles -and -not $DryRun) {
        if (-not $interactive) { throw (Get-DotBridgeText "删除必须由本人在交互终端输入完整安装路径：$dir" "To delete, type the full installation path yourself in an interactive terminal · $dir" "削除するには、ご自身で対話型のターミナルにインストール先のフルパスを入力してください · $dir") }
    }
    if ($interactive -and !$DryRun -and $isInstall) {
        $prompt = Get-DotBridgeText "将删除 ${dir}及本安装的 API 密钥（含 runtime 里的私有 Python、venv、配置，以及 data 里的设备私钥、信件副本、交接单、分析结果和日志）。请输入完整路径确认" "This deletes ${dir} and this installation's API keys (including the private Python in runtime, the venv and configuration, and the device private keys, letter copies, handoff files, analysis results and logs in data). Type the full path to confirm" "${dir} とこのインストールの API キーを削除します（runtime 内の専用 Python、venv、構成と、data 内の端末の秘密鍵、手紙のコピー、引き継ぎファイル、分析結果、ログを含みます）。確認のためフルパスを入力してください"
        if (!$RemoveFiles) { $prompt += (Get-DotBridgeText '（回车 = 保留）' ' (Enter = keep)' '（Enter で残します）') }
        $typed = Read-Host $prompt
        if ($typed -or $RemoveFiles) {
            if (!$typed -or $typed -ine $dir) { throw (Get-DotBridgeText '确认未通过，已取消。' 'Confirmation failed. Cancelled.' '確認できなかったため、キャンセルしました。') }
            $RemoveFiles = $true
        }
    }
    if ($RemoveFiles -and -not $isInstall) {
        throw (Get-DotBridgeText "$dir 不是安全墙安装目录（缺少 installed_commit.txt 或 main.py），不会删除它。" "$dir is not a safety wall installation folder (installed_commit.txt or main.py is missing). It will not be deleted." "$dir は安全ウォールのインストール先ではありません（installed_commit.txt または main.py がありません）。削除しません。")
    }
    # 删整个目录前还要确认目录归属：安装时写的标记里记着安装目录本身（目录被复制或挪走就对不上）。
    # 标记之前的旧版安装，改认指向本目录的计划任务（在下面算）。两样都没有就不删。
    $markerFile = Join-Path $dir '.safety-wall-install'
    $markerOk = $false
    if (Test-Path -LiteralPath $markerFile -PathType Leaf) {
        $markerItem = Get-Item -LiteralPath $markerFile -Force
        if (-not ($markerItem.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            $markerLines = @([IO.File]::ReadAllLines($markerFile, (New-Object System.Text.UTF8Encoding $false)))
            $markerOk = $markerLines.Count -ge 2 -and $markerLines[0] -ceq 'GroupchatSafetyWall install' -and
                        (Get-FullPath $markerLines[1]) -ieq $dir
        }
    }
    if ($FromApps -and (!$markerOk -or !$isInstall)) { throw (Get-DotBridgeText '安装标记与应用记录不符，请先核实安装目录。' 'The installation marker does not match the Apps entry. Check the installation folder first.' 'インストールマーカーがアプリの登録と一致しません。先にインストール先を確認してください。') }
    $task = Get-DotBridgeTask $taskName
    $ownTask = Test-DotBridgeScanTask $task $dir
    $owned = $markerOk -or $ownTask
    if ($RemoveFiles -and -not $owned) {
        throw (Get-DotBridgeText "$dir 里没有记着本目录的安装标记（.safety-wall-install），计划任务 $taskName 也不指向这里，确认不了这是安全墙的安装目录，不会删除它，什么都没有改动。旧版安装请先更新安装（重跑安装命令）再卸载；或者自己核对后手动删除这个目录。" "$dir has no installation marker (.safety-wall-install) that records this folder, and the scheduled task $taskName does not point here, so it cannot be confirmed as a safety wall installation folder. It will not be deleted; nothing was changed. Update an older installation first (run the install command again) and then uninstall, or check the folder yourself and delete it by hand." "$dir にはこのフォルダーを記録したインストールマーカー（.safety-wall-install）がなく、タスク $taskName もここを指していないため、安全ウォールのインストール先か確認できません。削除せず、何も変更していません。古いインストールは先に更新（インストールコマンドを再実行）してからアンインストールするか、ご自身で確認してこのフォルダーを手動で削除してください。")
    }

    # 每种卸载都撤掉本安装写进工作目录的钩子，并按记录收回本安装加的 BRIDGE_ME（使用者自己写的不动）。
    # 不是安装目录（-NoNotify 才会走到这里）就没有可清理的。
    $cleanSettings = $isInstall
    $hasPython = $false
    if ($cleanSettings -and $isInstall -and (Test-Path -LiteralPath $python -PathType Leaf)) {
        try {
            & $python -ISB -c pass 2>$null
            $hasPython = $LASTEXITCODE -eq 0
        } catch { $hasPython = $false }
    }
    if ($mode -ne 'none' -and $isInstall -and -not $hasPython) {
        throw (Get-DotBridgeText "venv 的 Python 无法运行：$python。请先恢复基础 Python，在原安装目录重建 venv，再重新运行卸载脚本。若手动清理，请在各关联工作目录的 .claude/settings.local.json 中删除 hooks.SessionStart、hooks.UserPromptSubmit、hooks.SessionEnd、hooks.FileChanged 下调用本安装 $dir\main.py session-report、session-start、handoff-inbox、session-end、handoff-wake 的命令条目。" "The venv Python cannot run · $python. Restore the base Python, rebuild the venv in the installation folder, then run the uninstaller again. To clean up by hand, delete the command entries under hooks.SessionStart, hooks.UserPromptSubmit, hooks.SessionEnd and hooks.FileChanged that call this installation's $dir\main.py session-report, session-start, handoff-inbox, session-end and handoff-wake from .claude/settings.local.json in each linked work folder." "venv の Python を実行できません · $python。基になる Python を復元し、インストール先で venv を作り直してから、アンインストールスクリプトを再実行してください。手動で片付ける場合は、関連付けた各作業フォルダーの .claude/settings.local.json で、hooks.SessionStart、hooks.UserPromptSubmit、hooks.SessionEnd、hooks.FileChanged の下にあるこのインストールの $dir\main.py session-report、session-start、handoff-inbox、session-end、handoff-wake を呼ぶコマンド項目を削除してください。")
    }
    if ($mode -ne 'none' -and -not ($isInstall -and $hasConfig)) {
        throw (Get-DotBridgeText "在 $dir 找不到可运行的安全墙，无法自动通知群里。请修复安装后重试，或改用 -NoNotify。" "No working safety wall in $dir, so your groups cannot be notified automatically. Repair the installation and retry, or use -NoNotify." "$dir に実行できる安全ウォールがないため、グループに自動で通知できません。インストールを修復して再試行するか、-NoNotify を使ってください。")
    }

    # 旧版安装没有卸载通知和设置清理。设置清理可以借用本脚本旁边（同一仓库）的新版；通知必须先更新安装。
    function Test-Supports([string]$File, [string]$Text) {
        (Test-Path -LiteralPath $File -PathType Leaf -ErrorAction SilentlyContinue) -and
            [bool](Select-String -LiteralPath $File -SimpleMatch $Text -Quiet -ErrorAction SilentlyContinue)
    }
    $mainPy = Join-Path $dir 'main.py'
    $snapshotPy = Join-Path $dir 'install_snapshot.py'
    # 还不会按记录收回 BRIDGE_ME 的旧版（没有 claude-identity.json）也借用旁边的新版。
    if (-not (Test-Supports $snapshotPy 'claude-identity.json')) {
        $sibling = Join-Path $PSScriptRoot 'install_snapshot.py'
        if (Test-Supports $sibling 'claude-identity.json') { $snapshotPy = $sibling }
    }
    if ($mode -ne 'none' -and -not (Test-Supports $mainPy 'add_parser("farewell"')) {
        throw (Get-DotBridgeText "$dir 装的安全墙版本还不支持卸载通知。请先按 README 更新安装（拉取后重跑安装命令，带上新的 -Commit），再运行本脚本；或改用 -NoNotify，自己给群里发信说明。什么都没有改动。" "The safety wall installed in $dir does not support uninstall notices yet. Update it first as the README describes (pull, then run the install command again with the new -Commit) and run this script again, or use -NoNotify and write to your groups yourself. Nothing was changed." "$dir の安全ウォールはまだアンインストール通知に対応していません。README のとおり先に更新（取得してから新しい -Commit を付けてインストールコマンドを再実行）してからこのスクリプトを実行するか、-NoNotify を使ってご自身でグループに手紙を送ってください。何も変更していません。")
    }
    if ($cleanSettings -and $hasPython -and -not (Test-Supports $snapshotPy '--unmerge-settings')) {
        if ($RemoveFiles) { throw (Get-DotBridgeText "$dir 装的安全墙版本还不能清理 Claude 设置。请先更新安装，或运行仓库里新版的卸载脚本（加 -InstallDir）。什么都没有改动。" "The safety wall installed in $dir cannot clean up Claude settings yet. Update it first, or run the newer uninstaller from the repository (with -InstallDir). Nothing was changed." "$dir の安全ウォールはまだ Claude の設定を片付けられません。先に更新するか、リポジトリにある新しいアンインストールスクリプトを -InstallDir を付けて実行してください。何も変更していません。") }
        Write-Warning (Get-DotBridgeText "找不到可用的 Claude 设置清理脚本，请手动核对关联工作目录的 .claude\settings.local.json。" "No usable Claude settings cleanup script was found. Check .claude\settings.local.json in your linked work folders by hand." "使える Claude 設定の片付けスクリプトが見つかりません。関連付けた作業フォルダーの .claude\settings.local.json を手動で確認してください。")
        $cleanSettings = $false
    }

    $prefix = $dir + '\'
    function Get-OwnProcesses {
        # 只认本安装的进程，不碰其他程序，也不碰本卸载脚本自己的 PowerShell：
        # 包括 runtime 内的 git、gh 和子进程。只有 Python 还认命令行中的 main.py（旧 venv 背后的真解释器）。
        # WebView2 只认用户数据目录在本安装 data\webview 下的。别的程序只是在命令行里提到这个目录，不算。
        $mainPy = Join-Path $dir 'main.py'
        Get-CimInstance Win32_Process | Where-Object {
            $line = if ($_.CommandLine) { $_.CommandLine.Replace('/', '\') } else { '' }
            $_.ProcessId -ne $PID -and (
                ($_.ExecutablePath -and $_.ExecutablePath.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase)) -or
                ($_.Name -in 'python.exe','pythonw.exe' -and
                    $line.IndexOf($mainPy, [StringComparison]::OrdinalIgnoreCase) -ge 0))
        }
        Get-DotBridgeWebViewProcesses $dir
    }
    Write-Output (Get-DotBridgeText '卸载保留共享的 gh 登录。删除安装目录时一并删除设备私钥、runtime/ 和 data/gitconfig。' 'Uninstalling keeps the shared gh login. Deleting the installation folder also deletes the device private keys, runtime/ and data/gitconfig.' 'アンインストールしても共有の gh ログインは残ります。インストール先を削除すると、端末の秘密鍵、runtime/、data/gitconfig も削除します。')
    if ($DryRun) {
        Write-Output $(if ($isInstall) { Get-DotBridgeText "干跑：安装目录 $dir（已安装）" "Dry run · installation folder $dir (installed)" "プレビュー · インストール先 $dir（インストール済み）" }
                       else { Get-DotBridgeText "干跑：安装目录 $dir（不是安装目录）" "Dry run · $dir (not an installation folder)" "プレビュー · $dir（インストール先ではありません）" })
        Write-Output $(if ($markerOk) { Get-DotBridgeText '    归属：安装标记记着本目录' '    Ownership · the installation marker records this folder' '    所有者 · インストールマーカーにこのフォルダーが記録されています' }
                       elseif ($ownTask) { Get-DotBridgeText '    归属：没有安装标记（旧版安装），计划任务指向本目录' '    Ownership · no installation marker (older installation); the scheduled task points to this folder' '    所有者 · インストールマーカーなし（古いインストール）、タスクがこのフォルダーを指しています' }
                       else { Get-DotBridgeText '    归属：确认不了' '    Ownership · cannot be confirmed' '    所有者 · 確認できません' })
    }
    $dotBridgeLock = if (-not $DryRun) { Enter-DotBridgeChange }
    $dotBridgePaths = Get-DotBridgePaths $dir $taskName
    function Get-DesktopForRemoval {
        try { Get-DotBridgeObjects $dotBridgePaths } catch {
            Write-Warning (Get-DotBridgeText "无法核对 Dot Bridge 桌面记录，保留开始菜单入口、桌面快捷方式和托盘任务。$($_.Exception.Message)" "Cannot check the Dot Bridge desktop record. Keeping the Start menu entry, desktop shortcut and tray task. $($_.Exception.Message)" "Dot Bridge のデスクトップ記録を確認できないため、スタートメニュー項目、デスクトップのショートカット、トレイタスクは残します。$($_.Exception.Message)")
        }
    }
    $dotBridgeObjects = Get-DesktopForRemoval
    if ($mode -ne 'none') {
        $notifyArgs = @('-I', '-B', $mainPy, 'farewell', "--$mode")
        if ($Note) { $notifyArgs += @('--note', $Note) }
        if ($DryRun) { $notifyArgs += '--dry-run' }
        & $python @notifyArgs
        $failed = $LASTEXITCODE -ne 0
        # 推不出去时：在终端里让用户选重试，或不通知直接卸载（已推送的通知不会重复发）；不在终端就停下，什么都不删。
        while ($failed) {
            if (-not $interactive) {
                throw (Get-DotBridgeText '通知群里失败，卸载已停止，什么都没有删除。请检查网络和 gh 登录后重试（已推送的通知不会重复发），或改用 -NoNotify。' 'Could not notify your groups. Uninstall stopped and nothing was deleted. Check the network and your gh login and retry (notices already pushed are not sent twice), or use -NoNotify.' 'グループへの通知に失敗したため、アンインストールを中止しました。何も削除していません。ネットワークと gh のログインを確認して再試行するか（プッシュ済みの通知は二重に送られません）、-NoNotify を使ってください。')
            }
            Write-Output (Get-DotBridgeText '退出群聊没有推送出去，还什么都没删。' 'Leaving your group chats could not be pushed. Nothing has been removed yet.' 'グループチャットの退出をプッシュできませんでした。まだ何も削除していません。')
            Write-Output (Get-DotBridgeText '  1) 重试' '  1) Retry' '  1) 再試行する')
            Write-Output (Get-DotBridgeText '  2) 不通知，直接卸载' '  2) Uninstall without notifying' '  2) 通知せずにアンインストール')
            switch (Read-Host (Get-DotBridgeText '请输入 1 或 2' 'Enter 1 or 2' '1 または 2 を入力してください')) {
                '1' { & $python @notifyArgs; $failed = $LASTEXITCODE -ne 0 }
                '2' { $failed = $false }
                default { throw (Get-DotBridgeText '已取消，什么都没有删除。' 'Cancelled; nothing was deleted.' 'キャンセルしました。何も削除していません。') }
            }
        }
        # Sending may take time. Recheck the task and shortcut before removing either.
        if ($dotBridgeObjects -and -not $DryRun) { $dotBridgeObjects = Get-DesktopForRemoval }
    } else {
        Write-Output (Get-DotBridgeText '不通知群里。' 'Not notifying your groups.' 'グループには通知しません。')
    }

    # 先删扫描任务：托盘先被结束的话，下一次扫描会当它是意外停止，又把它启动。
    if (-not $task) {
        Write-Output (Get-DotBridgeText "计划任务 $taskName 不存在。" "Scheduled task $taskName does not exist." "タスク $taskName はありません。")
    } elseif ($ownTask) {
        Write-Output (Get-DotBridgeText "删除计划任务 $taskName。" "Removing scheduled task $taskName." "タスク $taskName を削除します。")
        if (-not $DryRun -and (Test-DotBridgeScanTask (Get-DotBridgeTask $taskName) $dir)) { Unregister-ScheduledTask -TaskName $taskName -TaskPath '\' -Confirm:$false }
    } else {
        Write-Warning (Get-DotBridgeText "计划任务 $taskName 指向别的安装目录，没有删除。" "Scheduled task $taskName points to another installation folder and was not removed." "タスク $taskName は別のインストール先を指しているため、削除しませんでした。")
    }
    if ($dotBridgeObjects) { Remove-DotBridgeDesktop $dotBridgePaths $dotBridgeObjects -Preview:$DryRun }

    if ($cleanSettings) {
        if ($hasPython) {
            $unmergeArgs = @('-I', '-B', $snapshotPy, '--unmerge-settings', $dir)
            if ($DryRun) { $unmergeArgs += '--dry-run' }
            try {
                & $python @unmergeArgs
                if ($LASTEXITCODE -ne 0) { throw (Get-DotBridgeText "退出码 $LASTEXITCODE" "exit code $LASTEXITCODE" "終了コード $LASTEXITCODE") }
            } catch {
                if ($RemoveFiles) { throw (Get-DotBridgeText "Claude 设置清理失败，没有删除安装目录。请按提示处理后重试。$_" "Claude settings cleanup failed, so the installation folder was not deleted. Follow the messages above and retry. $_" "Claude 設定の片付けに失敗したため、インストール先は削除していません。表示に従って対処してから再試行してください。$_") }
                Write-Warning (Get-DotBridgeText "Claude 设置清理失败，请手动核对。$_" "Claude settings cleanup failed. Check them by hand. $_" "Claude 設定の片付けに失敗しました。手動で確認してください。$_")
            }
        } else {
            Write-Warning (Get-DotBridgeText "venv 的 Python 无法运行：$python。请手动删掉各关联工作目录的 .claude/settings.local.json 中 hooks.SessionStart、hooks.UserPromptSubmit、hooks.SessionEnd、hooks.FileChanged 下调用本安装 $dir\main.py session-report、session-start、handoff-inbox、session-end、handoff-wake 的命令条目。" "The venv Python cannot run · $python. Delete by hand the command entries under hooks.SessionStart, hooks.UserPromptSubmit, hooks.SessionEnd and hooks.FileChanged that call this installation's $dir\main.py session-report, session-start, handoff-inbox, session-end and handoff-wake from .claude/settings.local.json in each linked work folder." "venv の Python を実行できません · $python。関連付けた各作業フォルダーの .claude/settings.local.json で、hooks.SessionStart、hooks.UserPromptSubmit、hooks.SessionEnd、hooks.FileChanged の下にあるこのインストールの $dir\main.py session-report、session-start、handoff-inbox、session-end、handoff-wake を呼ぶコマンド項目を手動で削除してください。")
            # BRIDGE_ME 也没收回。记录在 data 里，-RemoveFiles 会把它一起删掉，所以先把内容打出来。
            $identityRecords = Join-Path $dir 'data\claude-identity.json'
            if (Test-Path -LiteralPath $identityRecords -PathType Leaf) {
                Write-Warning (Get-DotBridgeText "BRIDGE_ME 也没有收回。本安装写过的文件夹记在 $identityRecords（内容见下）：before 为 absent 的，请删掉该文件夹设置里的 env.BRIDGE_ME；为 other 的，请改回 value 里的原值；其余的不用动。" "BRIDGE_ME was not taken back either. The folders this installation wrote it into are recorded in $identityRecords (shown below). Where before is absent, delete env.BRIDGE_ME from that folder's settings; where it is other, set it back to the value recorded; leave the rest." "BRIDGE_ME も元に戻していません。このインストールが書き込んだフォルダーは $identityRecords に記録されています（内容は下記）。before が absent のものはそのフォルダーの設定から env.BRIDGE_ME を削除し、other のものは value の元の値に戻してください。それ以外はそのままにしてください。")
                try { Write-Output ([IO.File]::ReadAllText($identityRecords, (New-Object System.Text.UTF8Encoding $false))) } catch { Write-Warning $_.Exception.Message }
            }
            # CLAUDE.local.md 和全局 AI 说明文件里的段落、排除文件里的行也没撤掉；登记表同样在 data 里，先打出来。
            $hookRecords = Join-Path $dir 'data\hook_folders.json'
            if (Test-Path -LiteralPath $hookRecords -PathType Leaf) {
                Write-Warning (Get-DotBridgeText "CLAUDE.local.md 和全局 AI 说明文件里 Dot Bridge 写的段落、Git 排除文件里它加的行也没有撤掉。记录在 $hookRecords（内容见下）：请删掉各 folder 的 CLAUDE.local.md 与 globals 各 path 里 <!-- BEGIN Dot Bridge --> 到 <!-- END Dot Bridge --> 之间的内容，以及各 exclude 文件里 lines 列出的行。" "The sections Dot Bridge wrote in CLAUDE.local.md and the global AI instruction files, and the lines it added to Git exclude files, were not taken back either. They are recorded in $hookRecords (shown below): delete what is between <!-- BEGIN Dot Bridge --> and <!-- END Dot Bridge --> in the CLAUDE.local.md of each folder and in each path under globals, and the lines listed under lines from each exclude file." "CLAUDE.local.md とグローバルな AI 説明ファイルに Dot Bridge が書いた説明、Git の除外ファイルに追加した行も元に戻していません。記録は $hookRecords にあります（内容は下記）。各 folder の CLAUDE.local.md と globals の各 path にある <!-- BEGIN Dot Bridge --> と <!-- END Dot Bridge --> の間と、各 exclude ファイルの lines にある行を削除してください。")
                try { Write-Output ([IO.File]::ReadAllText($hookRecords, (New-Object System.Text.UTF8Encoding $false))) } catch { Write-Warning $_.Exception.Message }
            }
        }
    }
    function Remove-DotBridgeLocation {
        $key = 'HKCU:\Software\ProjectUta\DotBridge'
        $registered = (Get-ItemProperty -LiteralPath $key -Name InstallDir -ErrorAction SilentlyContinue).InstallDir
        if (-not $DryRun -and $registered -and $registered -ieq $dir) {
            $apps = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\ProjectUta.DotBridge_is1'
            $entry = Get-ItemProperty -LiteralPath $apps -ErrorAction SilentlyContinue
            if (!$FromApps -and $entry.DotBridgeRoot -ieq $dir -and $entry.DisplayName -eq 'Dot Bridge') {
                Remove-Item -LiteralPath $apps -Force
            }
            Remove-ItemProperty -LiteralPath $key -Name InstallDir
        }
    }
    if (-not $RemoveFiles) {
        Remove-DotBridgeLocation
        Write-Output (Get-DotBridgeText '保留设备私钥、凭据管理器中的 API 密钥及外部工作目录。' 'Keeping the device private keys, the API keys in Credential Manager and external work folders.' '端末の秘密鍵、資格情報マネージャーの API キー、外部の作業フォルダーを残します。')
        Write-Output (Get-DotBridgeText "保留 $dir（含 runtime 里的私有 Python、venv、配置和 data 里的信件副本、交接单、日志）。" "Keeping $dir (including the private Python in runtime, the venv and configuration, and the letter copies, handoff files and logs in data)." "$dir を残します（runtime 内の専用 Python、venv、構成と、data 内の手紙のコピー、引き継ぎファイル、ログを含みます）。")
        Write-Output (Get-DotBridgeText "以后要删除安装目录，请运行：powershell -ExecutionPolicy Bypass -File `"$dir\uninstall_windows.ps1`" -NoNotify -RemoveFiles" "To delete the installation folder later, run · powershell -ExecutionPolicy Bypass -File `"$dir\uninstall_windows.ps1`" -NoNotify -RemoveFiles" "後でインストール先を削除するには、次を実行してください · powershell -ExecutionPolicy Bypass -File `"$dir\uninstall_windows.ps1`" -NoNotify -RemoveFiles")
        exit 0
    }
    if ($DryRun) {
        # 列表分隔：英文用逗号，中文、日文用顿号（U+3001）。
        $separator = if ((Get-DotBridgeLanguage) -eq 'en') { ', ' } else { [string][char]0x3001 }
        $running = @(Get-OwnProcesses | ForEach-Object { "$($_.Name)($($_.ProcessId))" }) -join $separator
        Write-Output $(if ($running) { Get-DotBridgeText "停止本安装正在运行的进程：$running" "Stopping this installation's running processes · $running" "このインストールで実行中のプロセスを終了します · $running" }
                       else { Get-DotBridgeText '停止本安装正在运行的进程：无' "Stopping this installation's running processes · none" 'このインストールで実行中のプロセスを終了します · なし' })
        Write-Output (Get-DotBridgeText "删除 $dir 整个目录和本安装的 API 密钥" "Deleting the whole $dir folder and this installation's API keys" "$dir フォルダー全体と、このインストールの API キーを削除します")
        exit 0
    }

    # 4. 核对进程启动时间，防止误停复用同一 PID 的其他程序。
    $running = @(Get-OwnProcesses | Sort-Object { $_.ProcessId } -Unique)
    foreach ($process in $running) {
        Stop-DotBridgeProcess $process
    }

    # Use the helper beside this uninstaller so it can also remove keys from older installs.
    if ($hasPython) {
        & $python -IB (Join-Path $PSScriptRoot 'install_snapshot.py') --remove-api-credentials $dir
        if ($LASTEXITCODE -ne 0) { throw (Get-DotBridgeText '无法清理本安装的 API 密钥，已保留安装目录。' "Could not remove this installation's API keys. The installation folder was kept." 'このインストールの API キーを削除できなかったため、インストール先は残しました。') }
    } else {
        Write-Warning (Get-DotBridgeText 'Python 无法运行，请在 Windows 凭据管理器中手动清理本安装的 API 密钥。' "Python cannot run. Remove this installation's API keys from Windows Credential Manager by hand." 'Python を実行できません。Windows 資格情報マネージャーからこのインストールの API キーを手動で削除してください。')
    }

    # 5. 删除整个安装目录。先离开它，被占用的文件重试几次。
    Set-Location -LiteralPath $env:SystemRoot
    [Environment]::CurrentDirectory = $env:SystemRoot
    for ($attempt = 1; $attempt -le 5 -and (Test-Path -LiteralPath $dir); $attempt++) {
        try { Remove-Item -LiteralPath $dir -Recurse -Force -ErrorAction Stop } catch {
            if ($attempt -eq 5) { Write-Warning (Get-DotBridgeText "删除时出错：$($_.Exception.Message)" "Error while deleting · $($_.Exception.Message)" "削除中にエラーが発生しました · $($_.Exception.Message)") }
            Start-Sleep -Seconds 1
        }
    }
    if (Test-Path -LiteralPath $dir) {
        $left = @(Get-ChildItem -LiteralPath $dir -Force -Recurse -ErrorAction SilentlyContinue)
        if ($left.Count -eq 0) {
            Write-Warning (Get-DotBridgeText "$dir 里的文件已删完，但目录本身被占用（可能有终端正停在这个目录里）。离开它后手动删除这个空目录即可。" "All files in $dir were deleted, but the folder itself is in use (a terminal may still be in it). Leave it, then delete the empty folder by hand." "$dir 内のファイルはすべて削除しましたが、フォルダー自体が使用中です（ターミナルがこのフォルダーにいる可能性があります）。そこから移動してから、空のフォルダーを手動で削除してください。")
        } else {
            Write-Warning (Get-DotBridgeText "$dir 还剩 $($left.Count) 项没删掉（可能被其他程序占用）。关掉相关程序后重跑：-NoNotify -RemoveFiles" "Items left undeleted in $dir · $($left.Count) (other programs may be using them). Close those programs and run again with -NoNotify -RemoveFiles" "$dir に削除できなかった項目が $($left.Count) 件残っています（ほかのプログラムが使用中の可能性があります）。そのプログラムを閉じてから -NoNotify -RemoveFiles で再実行してください。")
        }
        exit 1
    }
    Remove-DotBridgeLocation
    Write-Output (Get-DotBridgeText "已删除 $dir。" "Deleted $dir." "$dir を削除しました。")
    Write-Output (Get-DotBridgeText '本脚本不会也不应清理的：任务计划程序的系统运行日志；群聊仓库的克隆（不再需要可自行删除整个文件夹）；远端仓库里已推送的提交。' "Left alone by design: Task Scheduler's system run history; your clones of group chat repositories (delete the whole folder yourself if you no longer need it); commits already pushed to remote repositories." 'このスクリプトでは片付けない（片付けるべきでない）もの：タスクスケジューラのシステム実行履歴、グループチャットのリポジトリのクローン（不要ならフォルダーごとご自身で削除してください）、リモートリポジトリにプッシュ済みのコミット。')
} catch {
    # 未捕获的错误要等脚本结束、编码还原之后才打印，会变乱码；在这里先用 UTF-8 打印。
    # 三语提示的函数（text_windows.ps1）没载入时（例如托盘脚本缺失）退回英文。
    $where = "$($_.InvocationInfo.ScriptName) $($_.InvocationInfo.ScriptLineNumber)"
    $message = if (Get-Command Get-DotBridgeText -ErrorAction SilentlyContinue) {
        Get-DotBridgeText "卸载没有完成：$($_.Exception.Message)（$($_.InvocationInfo.ScriptName) 第 $($_.InvocationInfo.ScriptLineNumber) 行）" "Uninstall did not finish. $($_.Exception.Message) ($($_.InvocationInfo.ScriptName) line $($_.InvocationInfo.ScriptLineNumber))" "アンインストールが完了しませんでした。$($_.Exception.Message)（$($_.InvocationInfo.ScriptName) $($_.InvocationInfo.ScriptLineNumber) 行）"
    } else { "Uninstall did not finish. $($_.Exception.Message) ($where)" }
    [Console]::Error.WriteLine($message)
    exit 1
} finally {
    if ($dotBridgeLock) { $dotBridgeLock.ReleaseMutex(); $dotBridgeLock.Dispose() }
    $env:DOTBRIDGE_LANG = $previousLanguage
    [Console]::OutputEncoding = $consoleEncoding
}
