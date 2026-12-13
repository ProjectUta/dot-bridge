param(
    [string]$InstallDir,
    [switch]$Leave,
    [switch]$Stay,
    [switch]$NoNotify,
    [switch]$RemoveFiles,
    [ValidateSet('zhCN','en','ja')][string]$Language,
    [switch]$FromApps,
    [string]$Note,
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'
# 输出被管道接走时（例如 AI 代跑），非中文代码页会把中文变成乱码：临时改用 UTF-8，结束时还原。
$consoleEncoding = [Console]::OutputEncoding
try {
    if ([Console]::IsOutputRedirected) { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false }

    $taskName = 'GroupchatSafetyWall'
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
    $isInstall = (Test-Path -LiteralPath (Join-Path $dir 'installed_commit.txt') -PathType Leaf) -and
                 (Test-Path -LiteralPath (Join-Path $dir 'main.py') -PathType Leaf)
    $python = Join-Path $dir 'venv\Scripts\python.exe'
    $hasConfig = Test-Path -LiteralPath (Join-Path $dir 'config.json') -PathType Leaf

    # 卸载后还在不在群里：决定要不要通知、通知什么。
    $chosen = @()
    if ($Leave) { $chosen += 'leave' }
    if ($Stay) { $chosen += 'stay' }
    if ($NoNotify) { $chosen += 'none' }
    if ($chosen.Count -gt 1) { throw '-Leave、-Stay、-NoNotify 只能选一个。' }
    if ($chosen.Count -eq 1) {
        $mode = $chosen[0]
    } elseif (-not $interactive) {
        throw '非交互卸载请指定 -Leave（退出群聊）、-Stay（留在群里，只卸载安全墙）或 -NoNotify（不通知，例如马上重装）。'
    } else {
        Write-Output '卸载后你还留在群里吗？'
        Write-Output '  1) 退出群聊：通知其余成员，名单里你的平台标为“已退出”，你名下的未读统一标为已读'
        Write-Output '  2) 留在群里，只卸载安全墙：通知其余成员'
        Write-Output '  3) 不通知：马上原地重装'
        Write-Output '换目录时请保留旧文件并在空目录重装，重新关联工作目录、加入群组并重新输入 API 密钥。不要复制 config.json 或 data。核实新安装后再删除原件。'
        $mode = switch (Read-Host '请输入 1、2 或 3') {
            '1' { 'leave' }
            '2' { 'stay' }
            '3' { 'none' }
            default { throw '无效选择，已取消，什么都没有改动。' }
        }
    }

    # 要不要删除本机全部文件。
    if ($RemoveFiles -and -not $DryRun) {
        if (-not $interactive) { throw "删除必须由本人在交互终端输入完整安装路径：$dir" }
    }
    if ($interactive -and !$DryRun -and $isInstall) {
        if (!$Language) { $Language = (Get-UICulture).TwoLetterISOLanguageName }
        $prompt = switch ($Language) {
            'ja' { "削除するには ${dir} を入力してください。設定、データ、専用 Python と API キーも削除します。" }
            'en' { "Type ${dir} to delete this folder, settings, data, private Python and API keys." }
            default { "将删除 ${dir}及本安装的 API 密钥（含 runtime 里的私有 Python、venv、配置，以及 data 里的信件副本、交接单、分析结果和日志）。请输入完整路径确认" }
        }
        if (!$RemoveFiles) { $prompt += ' [Enter = Keep / 保留 / 保持]' }
        $typed = Read-Host $prompt
        if ($typed -or $RemoveFiles) {
            if (!$typed -or $typed -ine $dir) { throw '确认未通过 / Cancelled / キャンセル' }
            $RemoveFiles = $true
        }
    }
    if ($RemoveFiles -and -not $isInstall) {
        throw "$dir 不是安全墙安装目录（缺少 installed_commit.txt 或 main.py），不会删除它。"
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
    if ($FromApps -and (!$markerOk -or !$isInstall)) { throw '安装标记与应用记录不符，请先核实安装目录。' }
    $task = Get-DotBridgeTask $taskName
    $ownTask = Test-DotBridgeScanTask $task $dir
    $owned = $markerOk -or $ownTask
    if ($RemoveFiles -and -not $owned) {
        throw ("$dir 里没有记着本目录的安装标记（.safety-wall-install），计划任务 $taskName 也不指向这里，" +
               '确认不了这是安全墙的安装目录，不会删除它，什么都没有改动。旧版安装请先更新安装（重跑安装命令）再卸载；' +
               '或者自己核对后手动删除这个目录。')
    }

    $cleanSettings = $RemoveFiles -or $mode -ne 'none'
    $hasPython = $false
    if ($cleanSettings -and $isInstall -and (Test-Path -LiteralPath $python -PathType Leaf)) {
        try {
            & $python -ISB -c pass 2>$null
            $hasPython = $LASTEXITCODE -eq 0
        } catch { $hasPython = $false }
    }
    if ($mode -ne 'none' -and $isInstall -and -not $hasPython) {
        throw "venv 的 Python 无法运行：$python。请先恢复基础 Python，在原安装目录重建 venv，再重新运行卸载脚本。若手动清理，请在各关联工作目录的 .claude/settings.local.json 中删除 hooks.SessionStart 下调用本安装 $dir\main.py session-report 的命令条目。"
    }
    if ($mode -ne 'none' -and -not ($isInstall -and $hasConfig)) {
        throw "在 $dir 找不到可运行的安全墙，无法自动通知群里。请修复安装后重试，或改用 -NoNotify。"
    }

    # 旧版安装没有卸载通知和设置清理。设置清理可以借用本脚本旁边（同一仓库）的新版；通知必须先更新安装。
    function Test-Supports([string]$File, [string]$Text) {
        (Test-Path -LiteralPath $File -PathType Leaf -ErrorAction SilentlyContinue) -and
            [bool](Select-String -LiteralPath $File -SimpleMatch $Text -Quiet -ErrorAction SilentlyContinue)
    }
    $mainPy = Join-Path $dir 'main.py'
    $snapshotPy = Join-Path $dir 'install_snapshot.py'
    if (-not (Test-Supports $snapshotPy '--unmerge-settings')) {
        $sibling = Join-Path $PSScriptRoot 'install_snapshot.py'
        if (Test-Supports $sibling '--unmerge-settings') { $snapshotPy = $sibling }
    }
    if ($mode -ne 'none' -and -not (Test-Supports $mainPy 'add_parser("farewell"')) {
        throw "$dir 装的安全墙版本还不支持卸载通知。请先按 README 更新安装（拉取后重跑安装命令，带上新的 -Commit），再运行本脚本；或改用 -NoNotify，自己给群里发信说明。什么都没有改动。"
    }
    if ($cleanSettings -and $hasPython -and -not (Test-Supports $snapshotPy '--unmerge-settings')) {
        if ($RemoveFiles) { throw "$dir 装的安全墙版本还不能清理 Claude 设置。请先更新安装，或运行仓库里新版的卸载脚本（加 -InstallDir）。什么都没有改动。" }
        Write-Warning "找不到可用的 Claude 设置清理脚本，请手动核对关联工作目录的 .claude\settings.local.json。"
        $cleanSettings = $false
    }

    $prefix = $dir + '\'
    function Get-OwnProcesses {
        # 只认本安装的进程，不碰其他程序，也不碰本卸载脚本自己的 PowerShell：
        # Python 要么程序本身在安装目录里（venv 的启动器），要么命令行带本安装的 main.py（venv 背后的真解释器）；
        # WebView2 只认用户数据目录在本安装 data\webview 下的。别的程序只是在命令行里提到这个目录，不算。
        $mainPy = Join-Path $dir 'main.py'
        Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" | Where-Object {
            $line = if ($_.CommandLine) { $_.CommandLine.Replace('/', '\') } else { '' }
            $_.ProcessId -ne $PID -and (
                ($_.ExecutablePath -and $_.ExecutablePath.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase)) -or
                $line.IndexOf($mainPy, [StringComparison]::OrdinalIgnoreCase) -ge 0)
        }
        Get-DotBridgeWebViewProcesses $dir
    }
    Write-Output '卸载保留共享的 gh 登录。删除安装目录时一并删除 runtime/ 和 data/gitconfig。'
    if ($DryRun) {
        Write-Output "干跑：安装目录 $dir（$(if ($isInstall) { '已安装' } else { '不是安装目录' })）"
        Write-Output "    归属：$(if ($markerOk) { '安装标记记着本目录' } elseif ($ownTask) { '没有安装标记（旧版安装），计划任务指向本目录' } else { '确认不了' })"
    }
    $dotBridgeLock = if (-not $DryRun) { Enter-DotBridgeChange }
    $dotBridgePaths = Get-DotBridgePaths $dir $taskName
    function Get-DesktopForRemoval {
        try { Get-DotBridgeObjects $dotBridgePaths } catch {
            Write-Warning "无法核对 Dot Bridge 桌面记录，保留开始菜单入口、桌面快捷方式和托盘任务。$($_.Exception.Message)"
        }
    }
    $dotBridgeObjects = Get-DesktopForRemoval
    if ($mode -ne 'none') {
        $notifyArgs = @('-I', '-B', $mainPy, 'farewell', "--$mode")
        if ($Note) { $notifyArgs += @('--note', $Note) }
        if ($DryRun) { $notifyArgs += '--dry-run' }
        & $python @notifyArgs
        if ($LASTEXITCODE -ne 0) {
            throw '通知群里失败，卸载已停止，什么都没有删除。请检查网络和 gh 登录后重试（已推送的通知不会重复发），或改用 -NoNotify。'
        }
        # Sending may take time. Recheck the task and shortcut before removing either.
        if ($dotBridgeObjects -and -not $DryRun) { $dotBridgeObjects = Get-DesktopForRemoval }
    } else {
        Write-Output '不通知群里。'
    }

    if ($dotBridgeObjects) { Remove-DotBridgeDesktop $dotBridgePaths $dotBridgeObjects -Preview:$DryRun }

    if (-not $task) {
        Write-Output "计划任务 $taskName 不存在。"
    } elseif ($ownTask) {
        Write-Output "删除计划任务 $taskName。"
        if (-not $DryRun -and (Test-DotBridgeScanTask (Get-DotBridgeTask $taskName) $dir)) { Unregister-ScheduledTask -TaskName $taskName -TaskPath '\' -Confirm:$false }
    } else {
        Write-Warning "计划任务 $taskName 指向别的安装目录，没有删除。"
    }

    if ($cleanSettings) {
        if ($hasPython) {
            $unmergeArgs = @('-I', '-B', $snapshotPy, '--unmerge-settings', $dir)
            if ($mode -eq 'leave') { $unmergeArgs += '--drop-identity' }
            if ($DryRun) { $unmergeArgs += '--dry-run' }
            try {
                & $python @unmergeArgs
                if ($LASTEXITCODE -ne 0) { throw "退出码 $LASTEXITCODE" }
            } catch {
                if ($RemoveFiles) { throw "Claude 设置清理失败，没有删除安装目录。请按提示处理后重试。$_" }
                Write-Warning "Claude 设置清理失败，请手动核对。$_"
            }
        } else {
            Write-Warning "venv 的 Python 无法运行：$python。请手动删掉各关联工作目录的 .claude/settings.local.json 中 hooks.SessionStart 下调用本安装 $dir\main.py session-report 的命令条目。"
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
        if ($mode -eq 'none') { Write-Output '保留 Claude SessionStart hooks 和 BRIDGE_ME。' }
        Write-Output '保留凭据管理器中的 API 密钥及外部工作目录。'
        Write-Output "保留 $dir（含 runtime 里的私有 Python、venv、配置和 data 里的信件副本、交接单、日志）。"
        Write-Output "以后要删除安装目录，请运行：powershell -ExecutionPolicy Bypass -File `"$dir\uninstall_windows.ps1`" -NoNotify -RemoveFiles"
        exit 0
    }
    if ($DryRun) {
        $running = @(Get-OwnProcesses)
        Write-Output "停止本安装正在运行的进程：$(if ($running) { ($running | ForEach-Object { "$($_.Name)($($_.ProcessId))" }) -join '、' } else { '无' })"
        Write-Output "删除 $dir 整个目录和本安装的 API 密钥"
        exit 0
    }

    # 4. 停掉本安装正在运行的扫描和审核窗口，否则文件被占用删不掉。
    $running = @(Get-OwnProcesses)
    foreach ($process in $running) {
        Stop-Process -Id $process.ProcessId -Force -ErrorAction SilentlyContinue
        Write-Output "已停止 $($process.Name)（$($process.ProcessId)）"
    }
    foreach ($process in $running) { Wait-Process -Id $process.ProcessId -Timeout 10 -ErrorAction SilentlyContinue }

    # Use the helper beside this uninstaller so it can also remove keys from older installs.
    if ($hasPython) {
        & $python -IB (Join-Path $PSScriptRoot 'install_snapshot.py') --remove-api-credentials $dir
        if ($LASTEXITCODE -ne 0) { throw '无法清理本安装的 API 密钥，已保留安装目录。' }
    } else {
        Write-Warning 'Python 无法运行，请在 Windows 凭据管理器中手动清理本安装的 API 密钥。'
    }

    # 5. 删除整个安装目录。先离开它，被占用的文件重试几次。
    Set-Location -LiteralPath $env:SystemRoot
    [Environment]::CurrentDirectory = $env:SystemRoot
    for ($attempt = 1; $attempt -le 5 -and (Test-Path -LiteralPath $dir); $attempt++) {
        try { Remove-Item -LiteralPath $dir -Recurse -Force -ErrorAction Stop } catch {
            if ($attempt -eq 5) { Write-Warning "删除时出错：$($_.Exception.Message)" }
            Start-Sleep -Seconds 1
        }
    }
    if (Test-Path -LiteralPath $dir) {
        $left = @(Get-ChildItem -LiteralPath $dir -Force -Recurse -ErrorAction SilentlyContinue)
        if ($left.Count -eq 0) {
            Write-Warning "$dir 里的文件已删完，但目录本身被占用（可能有终端正停在这个目录里）。离开它后手动删除这个空目录即可。"
        } else {
            Write-Warning "$dir 还剩 $($left.Count) 项没删掉（可能被其他程序占用）。关掉相关程序后重跑：-NoNotify -RemoveFiles"
        }
        exit 1
    }
    Remove-DotBridgeLocation
    Write-Output "已删除 $dir。"
    Write-Output '本脚本不会也不应清理的：任务计划程序的系统运行日志；群聊仓库的克隆（不再需要可自行删除整个文件夹）；远端仓库里已推送的提交。'
} catch {
    # 未捕获的错误要等脚本结束、编码还原之后才打印，会变乱码；在这里先用 UTF-8 打印。
    [Console]::Error.WriteLine("卸载没有完成：$($_.Exception.Message)（$($_.InvocationInfo.ScriptName) 第 $($_.InvocationInfo.ScriptLineNumber) 行）")
    exit 1
} finally {
    if ($dotBridgeLock) { $dotBridgeLock.ReleaseMutex(); $dotBridgeLock.Dispose() }
    [Console]::OutputEncoding = $consoleEncoding
}
