param(
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA 'GroupchatSafetyWall'),
    [string]$Commit = 'HEAD',
    [switch]$DryRun,
    [switch]$Detect,
    [switch]$OpenWizard,
    [switch]$NoTask,
    [switch]$Tray,
    [switch]$NoTray,
    [switch]$DesktopShortcut,
    [switch]$NoDesktopShortcut,
    [ValidateSet('claude', 'codex', 'agy', 'none', 'api-openai', 'api-anthropic', 'api-gemini')]
    [string]$Backend,
    [string]$Me,
    [switch]$AllowDowngrade,
    [switch]$PendingChoice,
    # 源码安装指定开发用解释器（完整路径或命令名）。
    [string]$Python = $env:SAFETY_WALL_PYTHON,
    [string]$Language = $env:DOTBRIDGE_LANG
)

$ErrorActionPreference = 'Stop'
# How long an update waits for a scan that is already running (it usually takes well under a minute).
$ScanWaitSeconds = 180
$installLanguage = $Language
# Get-DotBridgeText：三语提示，按 $installLanguage 选一种。与卸载、托盘脚本共用，下面的一切（含出错提示）都要用。
. (Join-Path $PSScriptRoot 'swall\tray\text_windows.ps1')
# 同卸载脚本：输出被管道接走时（例如 AI 代跑），非中文代码页会把中文变成乱码；临时改用 UTF-8，结束时（含 exit、报错）还原。
$consoleEncoding = [Console]::OutputEncoding
if ([Console]::IsOutputRedirected) { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false }
function Exit-Install([int]$Code) {
    [Console]::OutputEncoding = $consoleEncoding
    exit $Code
}
trap {
    # 未捕获的错误要等脚本结束、编码还原之后才打印，会变乱码；在这里先用 UTF-8 打印。
    [Console]::Error.WriteLine((Get-DotBridgeText "安装没有完成：$($_.Exception.Message)（install_windows.ps1 第 $($_.InvocationInfo.ScriptLineNumber) 行）" "Setup failed. $($_.Exception.Message) (install_windows.ps1 line $($_.InvocationInfo.ScriptLineNumber))" "インストール失敗。$($_.Exception.Message)（install_windows.ps1 $($_.InvocationInfo.ScriptLineNumber) 行）"))
    # 自检（--finish --check-only）没通过时退出码为 3：安装程序（run-setup.ps1）据此附上自检输出，不看提示的文字（提示随语言变）。
    Exit-Install $(if ($selfTestFailed) { 3 } else { 1 })
}
function Write-DotBridgePhase([string]$Phase) {
    Write-Host "PHASE $Phase"
}
function Read-SafetyWallBackend([string[]]$Available) {
  # 每行是“编号名 显示名”，由 install_snapshot.py --available-backends 给出，只有检测到的。
  $menu = ''
  for ($i = 0; $i -lt $Available.Count; $i++) { $menu += "$($i + 1)) $(($Available[$i] -split ' ', 2)[1])  " }
  $skip = $Available.Count + 1
  while ($true) {
    $choice = Read-Host (Get-DotBridgeText "选择你使用的 AI 助手：${menu}${skip}) 先跳过（不做 AI 分析，本地检查照常运行）" "Choose AI · ${menu}${skip}) Skip AI analysis and keep local checks" "AI を選択 · ${menu}${skip}) AI 分析をスキップ（ローカル確認は継続）")
    if ($choice -ceq "$skip") { return 'none' }
    if ($choice -cmatch '^[1-9]$' -and [int]$choice -lt $skip) { return ($Available[[int]$choice - 1] -split ' ', 2)[0] }
    Write-Warning (Get-DotBridgeText "无效选择，请输入 1 到 ${skip} 之间的数字。" "Enter a number from 1 to ${skip}." "1 から ${skip} までの番号を入力してください。")
  }
}
$taskName = 'GroupchatSafetyWall'
if (-not $NoTask -and $Tray -and $NoTray) { throw (Get-DotBridgeText '-Tray 和 -NoTray 只能选一个。' "Choose either -Tray or -NoTray." "-Tray と -NoTray は併用できません。") }
if (-not $NoTask -and $DesktopShortcut -and $NoDesktopShortcut) { throw (Get-DotBridgeText '-DesktopShortcut 和 -NoDesktopShortcut 只能选一个。' "Choose either -DesktopShortcut or -NoDesktopShortcut." "-DesktopShortcut と -NoDesktopShortcut は併用できません。") }
. (Join-Path $PSScriptRoot 'swall\tray\startup_windows.ps1')

function Get-SafetyWallPython {
    # 仅限开发用显式指定。探测只输出 ASCII JSON，避免代码页损坏路径。
    $command = Get-Command -Name $Python -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $command) { throw (Get-DotBridgeText "找不到指定的解释器：$Python" "Interpreter not found · $Python" "指定のインタープリターが見つかりません · $Python") }
    $probe = @'
import json
import sys
from pathlib import Path
if not (3, 11) <= sys.version_info[:2] <= (3, 14):
    sys.exit(1)
print(json.dumps(str(Path(sys._base_executable).resolve())))
'@
    $lines = @(& $command.Source -I -S -B -c $probe)
    if ($LASTEXITCODE -eq 0 -and $lines.Count -eq 1 -and $lines[0] -match '^"') {
        $path = ConvertFrom-Json $lines[0]
        if ($path -is [string] -and $path -and (Test-Path -LiteralPath $path -PathType Leaf)) {
            $windowPath = Join-Path (Split-Path -Parent $path) 'pythonw.exe'
            if (Test-Path -LiteralPath $windowPath -PathType Leaf) { return $path }
        }
    }
    throw (Get-DotBridgeText "需要带 pythonw.exe 的 Python 3.11 至 3.14：$Python" "Python 3.11–3.14 with pythonw.exe required · $Python" "pythonw.exe を含む Python 3.11～3.14 が必要です · $Python")
}

function Get-DotBridgeArchitectureNote([string]$Architecture, [int]$Build) {
    if ($Architecture -in 'AMD64','x86_64') { return '' }
    if ($Architecture -eq 'ARM64') {
        if ($Build -lt 22000) { throw (Get-DotBridgeText 'Windows 10 ARM64 不支持 Dot Bridge 所需的 x64 仿真，请升级到 Windows 11。' "Windows 10 ARM64 lacks x64 emulation. Upgrade to Windows 11." "Windows 10 ARM64 には x64 エミュレーションがありません。Windows 11 に更新してください。") }
        return (Get-DotBridgeText 'Windows 11 ARM64 将通过仿真运行 x64 Python。' "Windows 11 ARM64 will emulate x64 Python." "Windows 11 ARM64 では x64 Python をエミュレートします。")
    }
    throw (Get-DotBridgeText "Dot Bridge 需要 x64 Windows 或 Windows 11 ARM64，检测到 $Architecture。" "Requires x64 Windows or Windows 11 ARM64. Detected $Architecture." "x64 Windows または Windows 11 ARM64 が必要です。検出結果 $Architecture")
}

function Get-DotBridgeMissingComponents {
    $net = Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full' -Name Release -ErrorAction SilentlyContinue
    if ([int]$net.Release -lt 528040) {
        (Get-DotBridgeText '.NET Framework 4.8 或更高版本 https://dotnet.microsoft.com/download/dotnet-framework/net48' ".NET Framework 4.8 or later https://dotnet.microsoft.com/download/dotnet-framework/net48" ".NET Framework 4.8 以降 https://dotnet.microsoft.com/download/dotnet-framework/net48")
    }
    # EdgeUpdate 的计算机级记录在 32 位视图，用户级记录在 HKCU。
    $machine = if ([Environment]::Is64BitProcess) { 'HKLM:\SOFTWARE\WOW6432Node' } else { 'HKLM:\SOFTWARE' }
    foreach ($root in $machine, 'HKCU:\SOFTWARE') {
        $key = "$root\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
        $edge = Get-ItemProperty -LiteralPath $key -Name pv -ErrorAction SilentlyContinue
        $version = $edge.pv -as [version]
        if ($version -and $version.Major -gt 0) { return }
    }
    'Microsoft Edge WebView2 Runtime https://developer.microsoft.com/microsoft-edge/webview2/#download-section'
}

function Assert-DotBridgeDesktopRuntime([bool]$Interactive) {
    while ($true) {
        $missing = @(Get-DotBridgeMissingComponents)
        if (-not $missing) { return }
        $message = (Get-DotBridgeText "请从微软官网下载并安装以下组件：`n$($missing -join "`n")`n完成后请重试以重新检测。" "Install these components from Microsoft and retry.`n$($missing -join "`n")" "以下を Microsoft からインストールして再試行してください。`n$($missing -join "`n")")
        if ($Interactive) {
            Add-Type -AssemblyName System.Windows.Forms
            if ([Windows.Forms.MessageBox]::Show($message, 'Dot Bridge', 'RetryCancel', 'Warning') -eq 'Retry') { continue }
        }
        throw $message
    }
}

function Assert-DotBridgePlainPath([string]$Path, [bool]$Directory) {
    $item = Get-Item -LiteralPath $Path -Force
    if ($item.PSIsContainer -ne $Directory -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw (Get-DotBridgeText "安装目录内不接受链接或类型不符的路径：$Path" "Link or unexpected path type in installation · $Path" "リンクまたは不正な種類のパスです · $Path")
    }
}

function Test-DotBridgeInstallMarker([string]$Root) {
    $path = Join-Path $Root '.safety-wall-install'
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { return $false }
    Assert-DotBridgePlainPath $path $false
    return [IO.File]::ReadAllText($path).Replace("`r`n","`n") -eq "GroupchatSafetyWall install`n$Root`n"
}

$installSids = @([Security.Principal.WindowsIdentity]::GetCurrent().User.Value, 'S-1-5-18', 'S-1-5-32-544')
function New-DotBridgeDirectoryAcl {
    $acl = [Security.AccessControl.DirectorySecurity]::new()
    $acl.SetAccessRuleProtection($true, $false)
    foreach ($sid in $installSids) {
        $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
            [Security.Principal.SecurityIdentifier]$sid, 'FullControl', 'ContainerInherit,ObjectInherit', 'None', 'Allow'))
    }
    return $acl
}

function Assert-DotBridgePrivateAcl([string]$Path) {
    Assert-DotBridgePlainPath $Path $true
    $actual = Get-Acl -LiteralPath $Path
    $rules = $actual.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier])
    $full = @($rules | Where-Object {
        $_.AccessControlType -eq 'Allow' -and $_.FileSystemRights -eq 'FullControl' -and
            $_.InheritanceFlags -eq 'ContainerInherit,ObjectInherit' -and $_.PropagationFlags -eq 'None'
    } | ForEach-Object { $_.IdentityReference.Value })
    if (!$actual.AreAccessRulesProtected -or $rules.Count -ne $installSids.Count -or
        $actual.GetOwner([Security.Principal.SecurityIdentifier]).Value -notin $installSids -or
        ($installSids | Where-Object { $_ -notin $full })) {
        throw (Get-DotBridgeText "无法确认目录权限：$Path" "Cannot verify directory permissions · $Path" "フォルダーの権限を確認できません · $Path")
    }
}

function New-DotBridgePrivateDirectory([string]$Path) {
    # Supply the DACL at creation. Never accept a pre-created directory on a shared parent.
    $acl = New-DotBridgeDirectoryAcl
    $collision = Get-DotBridgeText "目录已存在：$Path" "Directory already exists · $Path" "フォルダーが既に存在します · $Path"
    if (Test-Path -LiteralPath $Path) { throw $collision }
    if ($PSVersionTable.PSEdition -eq 'Core') {
        [IO.FileSystemAclExtensions]::CreateDirectory($acl, $Path) | Out-Null
    } else {
        [IO.Directory]::CreateDirectory($Path, $acl) | Out-Null
    }
    Assert-DotBridgePrivateAcl $Path
    if ([IO.Directory]::GetFileSystemEntries($Path).Length) { throw $collision }
}

function Protect-DotBridgeInstallation([string]$Root, [bool]$Marked) {
    # Write, delete (including children), change permissions/owner, generic write/all.
    $writeMask = 0x500D0156
    $unsafe = @()
    $owned = $Marked -and $Root -ne [IO.Path]::GetPathRoot($Root)
    if ($owned) {
        $markerAcl = Get-Acl -LiteralPath (Join-Path $Root '.safety-wall-install')
        $owned = $markerAcl.GetOwner([Security.Principal.SecurityIdentifier]).Value -in $installSids
    }
    foreach ($path in $Root, (Join-Path $Root 'runtime')) {
        if (-not (Test-Path -LiteralPath $path)) { continue }
        Assert-DotBridgePlainPath $path $true
        $acl = Get-Acl -LiteralPath $path
        $ownerOk = $acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -in $installSids
        $owned = $owned -and $ownerOk
        $writers = $acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]) | Where-Object {
            $_.AccessControlType -eq 'Allow' -and ($_.FileSystemRights -band $writeMask) -and
                $_.IdentityReference.Value -notin ($installSids + 'S-1-3-4' + 'S-1-3-0')
        }
        if (!$ownerOk -or $writers) {
            Write-Warning (Get-DotBridgeText "其他账户可修改安装目录，可能替换程序：$path" "Other accounts may change installed programs in $path." "他のアカウントがプログラムを変更できます · $path")
            $unsafe += $path
        }
    }
    if (!$unsafe) { return }
    if (!$Marked -and $Root -ne [IO.Path]::GetPathRoot($Root) -and
        !(Test-Path -LiteralPath (Join-Path $Root '.safety-wall-install'))) {
        throw (Get-DotBridgeText '无法确认现有文件夹属于 Dot Bridge，无法安全收紧权限。请重新运行安装程序，选择尚不存在的新文件夹，或先将原文件夹改名再重试。' "Setup cannot verify that the existing folder belongs to Dot Bridge or safely restrict access. Run Setup again and choose a folder that does not yet exist, or rename the existing folder and retry." "既存のフォルダーが Dot Bridge のものか確認できないため、権限を安全に制限できません。セットアップを再実行して、まだ存在しないフォルダーを指定するか、既存のフォルダーの名前を変更してから再試行してください。")
    }
    if (!$owned -or $DryRun) {
        throw (Get-DotBridgeText '无法安全收紧目录权限，请先检查目录归属和写入权限。' "Cannot safely restrict access. Check ownership and write permissions." "権限を安全に制限できません。所有者と書き込み権限を確認してください。")
    }
    foreach ($path in $unsafe) {
        Assert-DotBridgePlainPath $path $true
        $acl = New-DotBridgeDirectoryAcl
        Set-Acl -LiteralPath $path -AclObject $acl
        Assert-DotBridgePrivateAcl $path
    }
}

function Resolve-DotBridgePython([string]$Root) {
    if (!$Python) {
        throw (Get-DotBridgeText '源码安装请用 -Python 指定解释器。' 'Specify -Python for a source install.' 'ソースからのインストールには -Python を指定してください。')
    }
    if (Test-Path -LiteralPath $Root) {
        Assert-DotBridgePlainPath $Root $true
        Protect-DotBridgeInstallation $Root (Test-DotBridgeInstallMarker $Root)
    }
    return Get-SafetyWallPython
}

$locationKey = 'HKCU:\Software\ProjectUta\DotBridge'

function Use-DotBridgeSavedLanguage($Directory) {
    if ($Language -or $Directory -isnot [string] -or $Directory -notmatch '^[A-Z]:\\') { return }
    # Read only a marked installation's ordinary files. Leave diagnostics to the regular checks.
    try {
        Assert-DotBridgePlainPath $Directory $true
        if (-not (Test-DotBridgeInstallMarker $Directory)) { return }
        $data = Join-Path $Directory 'data'
        Assert-DotBridgePlainPath $data $true
        $saved = (Read-DotBridgeMetadata (Join-Path $data 'settings.json')).language
        if ($saved -is [string] -and $saved -cin 'zh','ja','en') { $script:installLanguage = $saved }
    } catch { return }
}

function Get-DotBridgeInstallation {
    try {
        $script:registered = (Get-ItemProperty -LiteralPath $locationKey -ErrorAction Stop).InstallDir
    } catch [System.Management.Automation.ItemNotFoundException] { $script:registered = $null }
    Use-DotBridgeSavedLanguage $registered
    $script:scanTask = Get-DotBridgeTask $taskName
    $dir = $registered
    if ($scanTask) {
        $action = @($scanTask.Actions)[0]
        if ($action.Arguments -notmatch '^-I "([A-Z]:\\[^"]+)\\main\.py" scan$' -or
            -not (Test-DotBridgeScanTask $scanTask $Matches[1])) {
            throw (Get-DotBridgeText "无法核实计划任务 $taskName 的操作、路径或用户。请在任务计划程序中检查并修复，未覆盖任务。" "Cannot verify task $taskName. Repair its action, path and owner in Task Scheduler. Nothing overwritten." "タスク $taskName の操作、パス、所有者を確認できません。タスクスケジューラで修復してください。上書きしていません。")
        }
        $dir = $action.WorkingDirectory
        # A stale registry path can coexist with a verified task. Localize the conflict too.
        if (!$installLanguage -and $dir -ne $registered) { Use-DotBridgeSavedLanguage $dir }
        if ($registered -and $registered -ne $dir) { throw (Get-DotBridgeText '计划任务与安装记录不一致，请先修复。' "Scheduled task conflicts with installation record. Repair first." "タスクとインストール記録が一致しません。修復してください。") }
    }
    if ($null -eq $dir) { return }
    if ($dir -isnot [string] -or $dir -notmatch '^[A-Z]:\\' -or
        [IO.Path]::GetFullPath($dir) -ne $dir -or -not (Test-Path -LiteralPath $dir -PathType Container)) {
        throw (Get-DotBridgeText "安装记录无法核实，请修复路径 $dir。" "Cannot verify installation record. Repair $dir." "記録を確認できません。$dir を修復してください。")
    }
    Assert-DotBridgePlainPath $dir $true
    if (-not (Test-DotBridgeInstallMarker $dir)) { throw (Get-DotBridgeText "无法核实安装标记，请检查并修复 $dir。未覆盖计划任务。" "Cannot verify marker. Repair $dir. Task unchanged." "マーカーを確認できません。$dir を修復してください。タスクは変更していません。") }
    return $dir
}

function Get-DotBridgeVersion([string]$Root) {
    $file = Join-Path $Root 'swall\VERSION'
    if (Test-Path -LiteralPath $file) {
        Assert-DotBridgePlainPath $file $false
        $value = [IO.File]::ReadAllText($file).Trim()
        if ($value -notmatch '^\d+\.\d+\.\d+([+-][a-z0-9+.-]+)?$') { throw (Get-DotBridgeText "无效的版本文件 $file" "Invalid version file $file" "バージョンファイルが無効です $file") }
        return $value
    }
    return ''
}

function Read-DotBridgeMetadata([string]$File) {
    if (Test-Path -LiteralPath $File) {
        Assert-DotBridgePlainPath $File $false
        try {
            $value = [IO.File]::ReadAllText($File) | ConvertFrom-Json
            if ($value -isnot [pscustomobject] -or ($value.PSObject.Properties['tray_enabled'] -and
                $value.tray_enabled -isnot [bool]) -or ($value.PSObject.Properties['ai_choice_pending'] -and
                $value.ai_choice_pending -isnot [bool]) -or ($value.PSObject.Properties['ai_backend'] -and
                ($value.ai_backend -isnot [string] -or
                 $value.ai_backend -cnotin 'claude','codex','agy','none','api-openai','api-anthropic','api-gemini'))) {
                throw (Get-DotBridgeText '设置类型不正确' "Invalid settings type" "設定の型が無効です")
            }
            return $value
        } catch { throw (Get-DotBridgeText "无法读取 $File，已保留原文件。请先备份，确认后手动改名重设。$_" "Cannot read $File. Original retained. Back up and rename manually to reset. $_" "$File を読み取れません。元のファイルは残しました。バックアップ後に名前を変更してリセットしてください。$_") }
    }
}

# 安装程序按这一项预选桌面快捷方式，应用内静默更新不显示选项页，照它传参数，所以不能不问就添或删。
# 记着 true：本安装放的那个被删或被改了（ShortcutGone）就当不要了，同 --shortcut-choice --missing；核对不了
# （记录坏了、任务查不了）时照记的算，由安装时的同一项检查报错。没存过：多是有这个选择以前的安装，没放过，
# 按不放算；只有本安装放的那个还在桌面上（摘要相符，例如当时没写上选择）才算要。
function Get-DotBridgeShortcutChoice([string]$Directory, $Saved) {
    if ($Saved -is [bool] -and -not $Saved) { return $false }
    try { $objects = Get-DotBridgeObjects (Get-DotBridgePaths $Directory $taskName) } catch { return $Saved -is [bool] }
    if ($Saved -is [bool]) { return -not $objects.ShortcutGone }
    return [bool]$objects.OwnShortcut
}

function Write-DotBridgeDetection([string]$Directory) {
    $info = [ordered]@{installed=[bool]$Directory; dir=$Directory; version=''; commit=''; backend=''; tray=$false
                       desktop_shortcut=$false}
    if ($Directory) {
        $info.version = Get-DotBridgeVersion $Directory
        $sha = Join-Path $Directory 'installed_commit.txt'
        if (Test-Path -LiteralPath $sha -PathType Leaf) {
            Assert-DotBridgePlainPath $sha $false
            $info.commit = [IO.File]::ReadAllText($sha).Trim()
        }
        $settings = $null
        $data = Join-Path $Directory 'data'
        if (Test-Path -LiteralPath $data) {
            Assert-DotBridgePlainPath $data $true
            $settings = Read-DotBridgeMetadata (Join-Path $data 'settings.json')
        }
        # Detection reports an existing choice. Setup offers sign-in by default on a fresh install.
        $info.tray = $settings.tray_enabled -is [bool] -and $settings.tray_enabled
        if (Test-Path -LiteralPath (Join-Path $Directory 'data\startup.sha256')) {
            $startupPaths = Get-DotBridgePaths $Directory $taskName
            if ((Get-DotBridgeStartupState $startupPaths) -eq 'deleted') { $info.tray = $false }
        }
        # 存的值坏了就停（同 --shortcut-choice），不替使用者改。
        if ($settings -and $settings.PSObject.Properties['desktop_shortcut'] -and $settings.desktop_shortcut -isnot [bool]) {
            throw (Get-DotBridgeText 'settings.json 的 desktop_shortcut 必须为布尔值，请备份后修复设置。' "desktop_shortcut in settings.json must be true or false. Back up and repair the settings." "settings.json の desktop_shortcut は true か false にしてください。バックアップしてから設定を修復してください。")
        }
        $info.desktop_shortcut = Get-DotBridgeShortcutChoice $Directory $settings.desktop_shortcut
        $config = Read-DotBridgeMetadata (Join-Path $Directory 'config.json')
        if ($settings.ai_backend -eq 'none') { $info.backend = 'none' }
        elseif (!$settings.ai_choice_pending -and (!$settings -or !$settings.PSObject.Properties['ai_backend'])) {
            # Before 0.9.1 the installer stored the choice only in config.json.
            if ($config.ai_backend -and $config.ai_backend -ne 'none') { $info.backend = $config.ai_backend }
        }
        elseif ($settings.ai_backend -and -not $settings.ai_choice_pending) {
            $base = if ($settings.PSObject.Properties['ai_config_backend']) { $settings.ai_config_backend } else { $settings.ai_backend }
            if ($base -ceq $config.ai_backend) { $info.backend = $settings.ai_backend }
        }
    }
    $info.pending = !$info.backend -or [bool]$settings.ai_choice_pending
    $info | ConvertTo-Json -Compress
}

if ($Detect) {
    Write-DotBridgeDetection (Get-DotBridgeInstallation)
    Exit-Install 0
}

$helper = Join-Path $PSScriptRoot 'install_snapshot.py'
if ($PSBoundParameters.ContainsKey('Me')) { Write-Warning (Get-DotBridgeText '已忽略 -Me，请在添加群组时指定身份。' "-Me ignored. Select your identity when adding a group." "-Me は無視されます。グループ追加時に指定してください。") }
$interactive = -not ($DryRun -or $NoTask -or $MyInvocation.ExpectingInput -or [Console]::IsInputRedirected -or
                      -not [Environment]::UserInteractive -or [Environment]::GetCommandLineArgs() -contains '-NonInteractive')
$lock = if (-not $DryRun) { Enter-DotBridgeChange }
function Save-DotBridgeState([string]$File) {
    if (!$File) { return }
    $bytes = $null
    if (Test-Path -LiteralPath $File) {
        Assert-DotBridgePlainPath $File $false
        $bytes = [IO.File]::ReadAllBytes($File)
    }
    $saved[$File] = $bytes
}

function Restore-DotBridgeState {
    if ($published) {
        & $python -ISB $helper --rollback $workingDir $transaction
        if ($LASTEXITCODE) { throw (Get-DotBridgeText '恢复程序文件失败。' "Program restore failed." "プログラムの復元に失敗しました。") }
    }
    if (Test-Path -LiteralPath "$transaction\environment\changed") {
        & $python -IB (Join-Path $PSScriptRoot 'install_venv.py') $workingDir --backup "$transaction\environment" --restore
        if ($LASTEXITCODE) { throw (Get-DotBridgeText '恢复 venv 失败。' "venv restore failed." "venv の復元に失敗しました。") }
    }
    if (!$NoTask -and $paths.Link -and !$objects.OwnLink -and (Test-Path -LiteralPath $paths.Link)) {
        if (!(Test-DotBridgeLink $paths (Get-DotBridgeRecord $paths))) { throw (Get-DotBridgeText "保留无法核实的快捷方式 $($paths.Link)" "Keeping unverified shortcut $($paths.Link)" "未確認のショートカットを残します $($paths.Link)") }
    }
    foreach ($file in $saved.Keys) {
        if (Test-Path -LiteralPath $file) {
            Assert-DotBridgePlainPath $file $false
            # An update replaces this installation's entry; unless it is still the recorded one, put the old one back
            # along with the old record.
            if (($file -eq $paths.Link -and $objects.OwnLink -and
                    (Get-FileHash -LiteralPath $file).Hash -ieq $objects.Record.sha256) -or $file -eq $paths.Legacy.Link) { continue }
        }
        if ($null -eq $saved[$file]) { if ([IO.File]::Exists($file)) { [IO.File]::Delete($file) } }
        else { [IO.File]::WriteAllBytes($file, $saved[$file]) }
    }
    if ($wroteLocation -and !$registered) { Remove-ItemProperty -LiteralPath $locationKey -Name InstallDir }
    if ($retiredTask) {
        Register-ScheduledTask -TaskPath '\' -TaskName $taskName -Xml $oldXml | Out-Null
    }
    if ($before -eq 'running') {
        $current = Get-DotBridgeObjects $paths
        if (-not $current.OwnTask) { Start-DotBridgeTray $paths }
        elseif ($current.Task.State -ne 'Running') { Start-ScheduledTask -TaskName $paths.Task -TaskPath '\' }
    }
}

$changes = @{}
$saved = @{}
$transaction = $null
$retiredTask = $published = $wroteLocation = $committed = $false
$before = $null
$previousLanguage = $env:DOTBRIDGE_LANG
try {
$existingDir = Get-DotBridgeInstallation
$sourceDir = (Resolve-Path -LiteralPath $PSScriptRoot).ProviderPath
$deployed = (Test-Path -LiteralPath (Join-Path $sourceDir 'installed_commit.txt') -PathType Leaf) -and
            (Test-DotBridgeInstallMarker $sourceDir)
if (-not $PSBoundParameters.ContainsKey('InstallDir')) {
    if ($existingDir -or $deployed) {
        $InstallDir = if ($existingDir) { $existingDir } else { $sourceDir }
    } elseif ($interactive) {
        $answer = Read-Host (Get-DotBridgeText "安装到哪里？回车使用默认位置 $InstallDir" "Installation folder (Enter for $InstallDir)" "インストール先（Enter で $InstallDir）")
        if ($answer.Trim()) { $InstallDir = $answer.Trim().Trim('"') }
    }
}
$workingDir = [IO.Path]::GetFullPath($ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($InstallDir))
if ($workingDir -ne [IO.Path]::GetPathRoot($workingDir)) { $workingDir = $workingDir.TrimEnd('\') }
if ($existingDir -and $workingDir -ne $existingDir) {
    throw (Get-DotBridgeText "已安装在 $existingDir，每个用户只能有一份。升级请省略目录或指定 $existingDir；换位置请先卸载。" "Already installed in $existingDir. One copy per user. Omit the folder for upgrades. Uninstall before relocating." "$existingDir に導入済みです。ユーザーごとに 1 件のみです。更新時は場所を省略し、移動前にはアンインストールしてください。")
}
$inPlace = $deployed -and $workingDir -eq $sourceDir
# 全新安装：没有已登记的安装，目标目录里也没有安装标记。只有全新安装才把 -Language 存为应用的界面语言（见自检一步）。
$newInstall = !$existingDir -and !(Test-Path -LiteralPath (Join-Path $workingDir '.safety-wall-install'))
if (!$existingDir) { Use-DotBridgeSavedLanguage $workingDir }
if ($interactive -and !$PSBoundParameters.ContainsKey('InstallDir') -and ($existingDir -or $deployed)) {
    [void](Read-Host (Get-DotBridgeText "将在原位置升级 $InstallDir，回车继续" "Upgrade in place at $InstallDir. Press Enter to continue" "$InstallDir で更新します。Enter で続行"))
}
# Keep Python's installer prompts in the same language as this script.
$env:DOTBRIDGE_LANG = Get-DotBridgeText 'zh' 'en' 'ja'
$wizardArgs = @()
if (($OpenWizard -or $interactive) -and -not $NoTask) { $wizardArgs = @('--wizard', 'upgrade') }
$oldVersion = Get-DotBridgeVersion $workingDir
$newVersion = Get-DotBridgeVersion $sourceDir
if ($oldVersion -and $newVersion -and [version]($oldVersion -split '[-+]')[0] -gt [version]($newVersion -split '[-+]')[0]) {
    Write-Warning (Get-DotBridgeText "Downgrade / 降级 $oldVersion -> $newVersion" "Downgrade $oldVersion -> $newVersion" "ダウングレード $oldVersion -> $newVersion")
    if (-not ($AllowDowngrade -or $DryRun -or ($interactive -and (Read-Host (Get-DotBridgeText '降级请输入 YES' "Type YES to downgrade" "ダウングレードするには YES を入力")) -ceq 'YES'))) {
        throw (Get-DotBridgeText '已取消降级。请在使用 -AllowDowngrade 前检查已安装版本。' "Downgrade cancelled. Check the installed version before using -AllowDowngrade." "ダウングレード中止。-AllowDowngrade の前にバージョンを確認してください。")
    }
}
Write-DotBridgePhase (Get-DotBridgeText 'Checking desktop components / 检查桌面组件' "Checking desktop components" "デスクトップ環境を確認中")
$arch = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
# x64 仿真下进程环境可能只报告 AMD64。
$native = Get-ItemProperty -LiteralPath 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Environment' -Name PROCESSOR_ARCHITECTURE -ErrorAction SilentlyContinue
if ($native.PROCESSOR_ARCHITECTURE -eq 'ARM64') { $arch = 'ARM64' }
$build = (Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion' -Name CurrentBuildNumber).CurrentBuildNumber
$note = Get-DotBridgeArchitectureNote $arch $build
if ($note) { Write-Host $note }
Assert-DotBridgeDesktopRuntime $interactive
Write-DotBridgePhase (Get-DotBridgeText 'Python / 检查解释器' "Checking Python" "Python を確認中")
$python = Resolve-DotBridgePython $workingDir
if ($DryRun -and -not $python) { Exit-Install 0 }
if (-not $PSBoundParameters.ContainsKey('Backend')) {
    $configured = & $python -ISB $helper --configured-backend $workingDir
    if ($LASTEXITCODE -ne 0) { throw (Get-DotBridgeText '读取 AI 后端失败。' "Cannot read AI backend." "AI 設定を読み取れません。") }
    if ($configured) {
        $Backend = $configured
        Write-Output (Get-DotBridgeText "沿用已配置的 AI 后端：$Backend" "Keeping AI backend $Backend" "既存の AI を維持します $Backend")
    } elseif ($interactive) {
        $available = @(& $python -ISB $helper --available-backends $workingDir)
        if ($LASTEXITCODE -ne 0) { throw (Get-DotBridgeText '检测 AI 助手失败。' "Cannot detect AI assistants." "AI を検出できません。") }
        if ($available.Count) {
            $Backend = Read-SafetyWallBackend $available
        } else {
            $PendingChoice = $true
            $Backend = 'none'
            # Names none of the AI assistants: nothing here suggests installing one (same sentence as install_mac.sh).
            Write-Output (Get-DotBridgeText '没有检测到 AI 助手，先跳过 AI 分析（none），可在安装引导中设置。' "No AI assistant found. AI analysis paused until Setup." "AI アシスタントが見つかりません。セットアップまで分析を停止します。")
        }
    } else {
        $PendingChoice = $true
        $Backend = 'none'
        Write-Output (Get-DotBridgeText '非交互安装未指定后端，先跳过 AI 分析（none），可在安装引导中选择。' "No backend specified. AI analysis paused until Setup." "AI 未指定。セットアップまで分析を停止します。")
    }
}
$Backend = $Backend.ToLowerInvariant()
if ($NoTask) {
    Write-Output (Get-DotBridgeText '-NoTask：跳过托盘选择、开始菜单入口、桌面快捷方式、扫描任务和托盘任务。' "-NoTask skips the shortcuts, tray and scan tasks." "-NoTask はショートカット、トレイ、スキャンタスクを省略します。")
} else {
    $paths = Get-DotBridgePaths $workingDir $taskName
    $choice = if ($Tray) { 'on' } elseif ($NoTray) { 'off' } else { 'ask' }
    $choiceArgs = @('--tray-choice', $workingDir, $choice)
    if ($MyInvocation.ExpectingInput -or [Console]::IsInputRedirected -or -not [Environment]::UserInteractive -or
            [Environment]::GetCommandLineArgs() -contains '-NonInteractive') { $choiceArgs += '--non-interactive' }
    $selected = & $python -ISB $helper @choiceArgs
    if ($LASTEXITCODE -ne 0 -or $selected -notin 'on','off') { throw (Get-DotBridgeText '请让使用者选择登录系统时是否启动 Dot Bridge，再指定 -Tray 或 -NoTray。' "Ask the user to choose -Tray or -NoTray." "利用者が -Tray または -NoTray を選択してください。") }
    $objects = Get-DotBridgeObjects $paths
    Assert-DotBridgeObjects $objects -CheckLink
    if (!$Tray -and $paths.Startup -and (Get-DotBridgeStartupState $paths) -eq 'deleted') { $selected = 'off' }
    # 升级完照升级前恢复：在用的接着用，使用者退出了的不替他打开。问不出时按在用算，免得装完没人收信。
    # 全新安装按登录时启动的选择。
    $before = if ($existingDir) { & $python -ISB $helper --app-state $workingDir }
    $startTray = if ($existingDir) { $before -ne 'off' } else { $selected -eq 'on' }
    $shortcutArgs = @('--shortcut-choice', $workingDir, $(if ($DesktopShortcut) { 'on' } elseif ($NoDesktopShortcut) { 'off' } else { 'auto' }))
    # 记录里有本安装放过的桌面快捷方式，现在却不在了（或已不是那个）：当作使用者删了。读不了的不算。
    if ($objects.ShortcutGone) { $shortcutArgs += '--missing' }
    $shortcut = & $python -ISB $helper @shortcutArgs
    if ($LASTEXITCODE -ne 0 -or $shortcut -notin 'on','off') { throw (Get-DotBridgeText '读取桌面快捷方式的选择失败。' "Cannot read the desktop shortcut choice." "デスクトップショートカットの設定を読み取れません。") }
    Write-Output (Get-DotBridgeText "Dot Bridge：tray_enabled=$selected；登记开始菜单 $($paths.Link)。" "Dot Bridge tray_enabled=$selected · Start menu $($paths.Link)" "Dot Bridge tray_enabled=$selected · スタートメニュー $($paths.Link)")
    if ($DryRun) { Set-DotBridgeShortcut $paths ($shortcut -eq 'on') $python -Preview }
    if ($DryRun -and $objects.Legacy) { Remove-LegacyDesktop $paths.Legacy -Preview }
    if ($DryRun -and $inPlace) { Write-Output (Get-DotBridgeText "如需更换 venv，先停止本安装的审核窗口和 WebView2：$workingDir" "Stop this review window and WebView2 before replacing venv · $workingDir" "venv 交換前に確認画面と WebView2 を終了します · $workingDir") }
    if ($DryRun) { Stop-DotBridgeTray $paths $objects -Preview }
}
if (-not $DryRun) {
    if ($NoTask -and $scanTask) { throw (Get-DotBridgeText '已有扫描任务，请用完整安装命令更新。' "Scan task exists. Use the full update command." "スキャンタスクがあります。通常の更新コマンドを使ってください。") }
    if (Test-Path -LiteralPath $workingDir) { Assert-DotBridgePlainPath $workingDir $true }
    else { New-DotBridgePrivateDirectory $workingDir; $changes.Root = $workingDir }
    $data = Join-Path $workingDir 'data'
    if (Test-Path -LiteralPath $data) { Assert-DotBridgePlainPath $data $true }
    $settings = Join-Path $data 'settings.json'
    $null = Read-DotBridgeMetadata $settings
    Save-DotBridgeState $settings
    if ($inPlace) { Save-DotBridgeState (Join-Path $workingDir 'config.json') }
    if (!$NoTask) {
        foreach ($file in $paths.Record, $paths.Link, $paths.Legacy.Record) { Save-DotBridgeState $file }
        if ($objects.Legacy -and (Test-DotBridgeLink $paths.Legacy $objects.Legacy)) { Save-DotBridgeState $paths.Legacy.Link }
    }
    $pending = Join-Path $workingDir ('.install-staging-' + [Guid]::NewGuid().ToString('N'))
    New-DotBridgePrivateDirectory $pending
    $transaction = $pending
    if ($scanTask) {
        $oldXml = Export-ScheduledTask -TaskName $taskName -TaskPath '\'
        $current = Get-DotBridgeTask $taskName
        if (!$oldXml -or !(Test-DotBridgeScanTask $current $workingDir)) {
            throw (Get-DotBridgeText '扫描任务已改变，请稍后重试。' "Scan task changed. Retry later." "スキャンタスクが変更されています。後ほど再試行してください。")
        }
        # The scan runs every minute. Pause new runs and let a running scan finish instead of giving up.
        if ($current.State -eq 'Running') {
            Write-DotBridgePhase (Get-DotBridgeText 'Waiting for the current scan / 等待本次扫描结束' "Waiting for the current scan to finish" "実行中のスキャンの終了を待っています")
            Disable-ScheduledTask -TaskName $taskName -TaskPath '\' | Out-Null
            Request-DotBridgeUpdateExit $paths
            $deadline = (Get-Date).AddSeconds($ScanWaitSeconds)
            do {
                Start-Sleep -Milliseconds 500
                $current = Get-DotBridgeTask $taskName
            } while ($current -and $current.State -eq 'Running' -and (Get-Date) -lt $deadline)
            if (!$current -or $current.State -eq 'Running') {
                if ($current) { Enable-ScheduledTask -TaskName $taskName -TaskPath '\' | Out-Null }
                throw (Get-DotBridgeText '扫描任务仍在运行，请稍后重试。' "Scan still running. Retry later." "スキャンがまだ実行中です。後ほど再試行してください。")
            }
        }
        if (!(Test-DotBridgeScanTask (Get-DotBridgeTask $taskName) $workingDir)) {
            throw (Get-DotBridgeText '扫描任务已改变，请稍后重试。' "Scan task changed. Retry later." "スキャンタスクが変わりました。後ほど再試行してください。")
        }
        Unregister-ScheduledTask -TaskName $taskName -TaskPath '\' -Confirm:$false
        $retiredTask = $true
    }
    if ($inPlace -and !$NoTask) { Stop-DotBridgeTray $paths $objects }
    Write-DotBridgePhase (Get-DotBridgeText 'Preparing files and UI dependencies / 准备文件和界面依赖' "Preparing files and UI dependencies" "ファイルと画面の依存関係を準備中")
}
if (-not $inPlace) {
    $argsCopy = @('--backend', $Backend)
    if (-not $NoTask) { $argsCopy += '--desktop' }
    if ($DryRun) { $argsCopy += '--dry-run' } else { $argsCopy += @('--transaction', $transaction) }
    & $python -I -S -B $helper @argsCopy -- $workingDir $Commit
    if ($LASTEXITCODE -ne 0) { throw (Get-DotBridgeText '安装快照失败。' "Snapshot installation failed." "スナップショット導入失敗。") }
    $published = !$DryRun
} else {
    Write-Output (Get-DotBridgeText "原地安装：$workingDir" "Installing in place · $workingDir" "現在の場所に導入 · $workingDir")
    if (-not $DryRun) {
        $previousCloseReview = $env:SAFETY_WALL_CLOSE_REVIEW
        try {
            $env:SAFETY_WALL_CLOSE_REVIEW = if ($NoTask) { '0' } else { '1' }
            & $python -I -B (Join-Path $workingDir 'install_venv.py') $workingDir --backup "$transaction\environment"
            if ($LASTEXITCODE -ne 0) { throw (Get-DotBridgeText '安装界面运行环境失败。' "UI runtime installation failed." "画面環境の導入失敗。") }
        } finally { $env:SAFETY_WALL_CLOSE_REVIEW = $previousCloseReview }
    }
    $configFile = Join-Path $workingDir 'config.json'
    $configArgs = @($workingDir, (Join-Path $workingDir 'config.example.json'), $Backend)
    if (-not $DryRun) { $configArgs += @('--output', $configFile) }
    & $python -I -B $helper --config-only @configArgs
    if ($LASTEXITCODE -ne 0) { throw (Get-DotBridgeText '配置失败。' "Configuration failed." "設定に失敗しました。") }
}
if ($DryRun -and -not $NoTask) {
    Write-Output (Get-DotBridgeText "登录启动快捷方式 $($paths.Startup)：$selected" "Startup shortcut $($paths.Startup) · $selected" "スタートアップ $($paths.Startup) · $selected")
} elseif (-not $DryRun) {
    Assert-DotBridgeDesktopRuntime $interactive
    Write-DotBridgePhase (Get-DotBridgeText 'Self-test / 检查 Python、venv 和界面' "Checking Python, venv and UI" "Python、venv、画面を確認中")
    $consent = if ($PendingChoice) { '--pending' }
               elseif ($PSBoundParameters.ContainsKey('Backend') -or ($interactive -and !$configured)) { '--confirmed' }
    $checkArgs = @('--finish', $workingDir, '--check-only')
    if ($consent) { $checkArgs += $consent }
    # 安装引导或命令行明确给的语言，全新安装时也存为应用的界面语言。升级（含应用内更新）只用它定提示的语言：
    # 应用内更新传的是应用自己的语言设置，没存过时只是兜底值，不能借升级存成使用者的选择；已存的也不改。
    if ($newInstall -and $PSBoundParameters.ContainsKey('Language')) { $checkArgs += @('--language', (Get-DotBridgeLanguage)) }
    & $python -I -B $helper @checkArgs
    if ($LASTEXITCODE -ne 0) {
        $script:selfTestFailed = $true
        throw (Get-DotBridgeText "安装自检失败，请查看上方输出（退出码 $LASTEXITCODE）。" "Self-test failed (exit $LASTEXITCODE). See above." "自己テスト失敗（終了コード $LASTEXITCODE）。上の出力を確認してください。")
    }
    if (-not $NoTask) {
        Write-DotBridgePhase (Get-DotBridgeText 'Registering shortcuts / 登记快捷方式' "Registering shortcuts" "ショートカットを登録中")
        Install-DotBridgeLink $paths
        if (-not (Test-Path -LiteralPath $locationKey)) { New-Item -Path $locationKey -Force | Out-Null }
        Set-ItemProperty -LiteralPath $locationKey -Name InstallDir -Value $workingDir
        $wroteLocation = $true
        Set-DotBridgeStartup $paths ($selected -eq 'on') $python -Install
        if ($retiredTask -or $objects.OwnTask) {
            try {
                $notice = [IO.File]::Open((Join-Path $workingDir 'data\startup-migrated'), 'CreateNew')
                $notice.Dispose()
            } catch { Write-Verbose $_.Exception.Message }
        }
        if ($startTray) { Start-DotBridgeTray $paths }
        # Last: the desktop shortcut only warns, so no rollback can leave behind one the restored record lacks.
        Set-DotBridgeShortcut $paths ($shortcut -eq 'on') $python
    }
    $committed = $true
    $changes.Clear()
    Write-Output (Get-DotBridgeText "Dot Bridge 已安装 / installed $workingDir" "Installed Dot Bridge in $workingDir" "Dot Bridge 導入完了 $workingDir")
    & $python -I -B $helper --activate $workingDir @wizardArgs
    if ($LASTEXITCODE) { Write-Warning (Get-DotBridgeText "已安装，设置未完成。请运行 & '$workingDir\venv\Scripts\python.exe' -I '$workingDir\main.py' setup" "Installed. Setup incomplete. Run & '$workingDir\venv\Scripts\python.exe' -I '$workingDir\main.py' setup" "導入済み。設定未完了。実行してください & '$workingDir\venv\Scripts\python.exe' -I '$workingDir\main.py' setup") }
}
} catch {
    $failure = $_
    if ($transaction -and !$committed) {
        try {
            Restore-DotBridgeState
            [Console]::Error.WriteLine((Get-DotBridgeText '安装已回滚 / Rolled back.' "Rolled back." "復元しました。"))
        } catch {
            $changes.Clear()
            $backup = $transaction
            $transaction = $null
            throw (Get-DotBridgeText "$failure 安装恢复未完成 / Rollback incomplete. $backup $_" "$failure Rollback incomplete. $backup $_" "$failure 復元未完了。$backup $_")
        }
    }
    throw $failure
} finally {
    $env:DOTBRIDGE_LANG = $previousLanguage
    try {
        if ($transaction) { Remove-Item -LiteralPath $transaction -Recurse -Force }
        # 快照或 venv 尚未发布时，只撤回本次创建的包和空目录。
        foreach ($dir in $changes.Root) {
            if ($dir -and [IO.Directory]::Exists($dir) -and -not [IO.Directory]::GetFileSystemEntries($dir).Length) {
                [IO.Directory]::Delete($dir)
            }
        }
    } finally { if ($lock) { $lock.ReleaseMutex(); $lock.Dispose() } }
}
[Console]::OutputEncoding = $consoleEncoding
