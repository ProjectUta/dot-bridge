param([ValidateSet('prepare','close-review','owns-review','enable','disable')][string]$Operation, [string]$Root,
      [int]$ReviewPid)

# Shared by install, uninstall and main.py tray. Always derive OS targets from
# the current installation and user. The record is evidence, never a command.
# 提示经 Get-DotBridgeText 按语言只显示一种：点源时随调用的脚本，独立运行时见文末。
. (Join-Path $PSScriptRoot 'text_windows.ps1')

function Enter-DotBridgeChange {
    $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    $mutex = [Threading.Mutex]::new($false, "Local\GroupchatSafetyWall-DotBridge-$sid")
    try {
        if (-not $mutex.WaitOne(0)) { throw (Get-DotBridgeText '另一个 Dot Bridge 安装或设置操作正在进行。' "Another Dot Bridge installation or settings change is in progress." "別の Dot Bridge のインストールまたは設定変更が実行中です。") }
    } catch [Threading.AbandonedMutexException] { } # previous owner exited
    return $mutex
}

function Get-DotBridgePaths([string]$Directory, [string]$ScanTask) {
    $directory = [IO.Path]::GetFullPath($Directory).TrimEnd('\')
    $programs = [Environment]::GetFolderPath('Programs')
    if (-not $programs) { throw (Get-DotBridgeText '找不到当前用户的开始菜单。' "Cannot find the Start menu of the current user." "現在のユーザーのスタートメニューが見つかりません。") }
    # Windows 桌面（跟随 OneDrive 等重定向）；找不到时跳过桌面快捷方式。
    $startup = [Environment]::GetFolderPath('Startup')
    $desktop = [Environment]::GetFolderPath('Desktop')
    # 开始菜单和桌面快捷方式共用的显示名，只在这里定义。改名不止改这一处：已有安装的记录里 link 是旧名字的路径，
    # Get-DotBridgeRecord 会判不匹配，所以还要像下面的 Legacy 那样认旧记录，并删掉旧名字的快捷方式。
    $name = 'Dot Bridge'
    [pscustomobject]@{
        Root = $directory
        Exe = Join-Path $directory 'venv\Scripts\pythonw.exe'
        Main = Join-Path $directory 'main.py'
        Task = "$ScanTask-Tray"
        Name = $name
        Link = Join-Path $programs "$name.lnk"
        # 桌面上的快捷方式。代码里的 “Desktop”（如 Remove-DotBridgeDesktop）指开始菜单入口加托盘任务，不是这个文件夹。
        Startup = $(if ($startup) { Join-Path $startup "$name.lnk" })
        Receipt = Join-Path $directory 'data\startup.sha256'
        Shortcut = $(if ($desktop) { Join-Path $desktop "$name.lnk" })
        Record = Join-Path $directory 'data\dotbridge-desktop.json'
        # 两个快捷方式都带上审核窗口进程的 AppUserModelID（swall/webui.py 的 _APP_ID，测试核对两处相同），
        # 任务栏才认得窗口属于本程序，显示快捷方式的名字和图标，而不是 pythonw.exe 的。
        AppId = 'ProjectUta.GroupchatSafetyWall'
        Legacy = [pscustomobject]@{
            Root = $directory
            Task = "$ScanTask-Tray"
            Link = Join-Path $programs 'Sage.lnk'
            Record = Join-Path $directory 'data\sage-desktop.json'
        }
    }
}

function Test-DotBridgePlainFile([string]$Path) {
    $item = Get-Item -Force -LiteralPath $Path -ErrorAction SilentlyContinue
    return $item -and -not $item.PSIsContainer -and -not ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)
}

function Get-DotBridgeRecord($Paths) {
    $dataDir = Get-Item -Force -LiteralPath (Split-Path -Parent $Paths.Record) -ErrorAction SilentlyContinue
    if ($dataDir -and (-not $dataDir.PSIsContainer -or $dataDir.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw (Get-DotBridgeText 'Dot Bridge 安装记录需要本安装的普通 data 目录。' "The Dot Bridge record needs a regular data folder in this installation." "Dot Bridge の記録には、このインストールの通常の data フォルダーが必要です。")
    }
    if (-not (Get-Item -Force -LiteralPath $Paths.Record -ErrorAction SilentlyContinue)) { return }
    if (-not (Test-DotBridgePlainFile $Paths.Record)) { throw (Get-DotBridgeText 'Dot Bridge 安装记录不是普通文件。' "The Dot Bridge record is not a regular file." "Dot Bridge の記録が通常のファイルではありません。") }
    $record = [IO.File]::ReadAllText($Paths.Record) | ConvertFrom-Json
    if ($record.root -ine $Paths.Root -or $record.task -ine $Paths.Task -or $record.link -ine $Paths.Link -or
            $record.registered -isnot [bool] -or $record.sha256 -notmatch '^(?:-|[a-f0-9]{64})$' -or
            ($null -ne $record.shortcut_sha256 -and $record.shortcut_sha256 -notmatch '^(?:-|[a-f0-9]{64})$')) {
        throw (Get-DotBridgeText 'Dot Bridge 安装记录与本目录或当前用户不匹配。' "The Dot Bridge record does not match this folder or the current user." "Dot Bridge の記録がこのフォルダーまたは現在のユーザーと一致しません。")
    }
    return $record
}

# $Shortcut：本安装放在桌面的快捷方式的摘要，'-' 或空表示没放（旧版记录没有这一项）。
function Write-DotBridgeRecord($Paths, [string]$Digest, [bool]$Registered, [string]$Shortcut) {
    $temp = $Paths.Record + '.' + [guid]::NewGuid()
    $record = @{root=$Paths.Root; task=$Paths.Task; registered=$Registered; link=$Paths.Link
                sha256=$(if ($Digest) { $Digest } else { '-' }); shortcut_sha256=$(if ($Shortcut) { $Shortcut } else { '-' })}
    try {
        [IO.File]::WriteAllText($temp, ($record | ConvertTo-Json))
        if ([IO.File]::Exists($Paths.Record)) { [IO.File]::Replace($temp, $Paths.Record, [NullString]::Value) }
        else { [IO.File]::Move($temp, $Paths.Record) }
    } finally { [IO.File]::Delete($temp) }
}

function Test-DotBridgeLink($Paths, $Record) {
    return $Record -and (Test-DotBridgePlainFile $Paths.Link) -and
        (Get-FileHash -LiteralPath $Paths.Link -Algorithm SHA256).Hash -ieq $Record.sha256
}

function Remove-LegacyDesktop($Paths, [switch]$Preview) {
    $record = Get-DotBridgeRecord $Paths
    if (-not $record) { return }
    if (Test-DotBridgeLink $Paths $record) {
        Write-Output (Get-DotBridgeText "清理旧版开始菜单入口 $($Paths.Link)" "Removing the old Start menu entry $($Paths.Link)" "旧版のスタートメニュー項目を削除します $($Paths.Link)")
        if (-not $Preview) { Remove-Item -LiteralPath $Paths.Link -Force }
    } elseif (Get-Item -LiteralPath $Paths.Link -Force -ErrorAction SilentlyContinue) {
        Write-Warning (Get-DotBridgeText "保留无法确认归属或内容已改的入口 $($Paths.Link)。" "Keeping an unverified or changed entry $($Paths.Link)." "所有者を確認できないか変更された項目を残します $($Paths.Link)")
    }
    if (-not $Preview) { Remove-Item -LiteralPath $Paths.Record -Force }
}

function Get-DotBridgeTask([string]$Name) {
    try {
        Get-ScheduledTask -TaskPath '\' -TaskName $Name -ErrorAction Stop
    } catch {
        if ($_.FullyQualifiedErrorId -like 'CmdletizationQuery_NotFound*') { return }
        throw (Get-DotBridgeText "无法核实计划任务 $Name，请检查任务计划程序的权限并修复后重试。$($_.Exception.Message)" "Cannot verify task $Name. Check Task Scheduler permissions, repair and retry. $($_.Exception.Message)" "タスク $Name を確認できません。タスクスケジューラの権限を確認し、修復してから再試行してください。$($_.Exception.Message)")
    }
}

function Test-DotBridgeOwner($Task) {
    if (-not $Task.Principal.UserId) { return $false }
    $owner = $Task.Principal.UserId
    if ($owner -notmatch '^S-1-') {
        try { $owner = [Security.Principal.NTAccount]::new($owner).Translate([Security.Principal.SecurityIdentifier]).Value }
        catch { return $false }
    }
    return $owner -eq [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
}

function Test-DotBridgeScanTask($Task, [string]$Directory) {
    $actions = @($Task.Actions)
    return $Task -and (Test-DotBridgeOwner $Task) -and $actions.Count -eq 1 -and
        $actions[0].Execute -ieq (Join-Path $Directory 'venv\Scripts\pythonw.exe') -and
        $actions[0].WorkingDirectory -ieq $Directory -and
        $actions[0].Arguments -ieq ('-I "{0}\main.py" scan' -f $Directory)
}

function Get-DotBridgeObjects($Paths) {
    $record = Get-DotBridgeRecord $Paths
    $legacy = Get-DotBridgeRecord $Paths.Legacy
    $recordPaths = $Paths
    $task = Get-DotBridgeTask $Paths.Task
    $link = Get-Item -LiteralPath $Paths.Link -Force -ErrorAction SilentlyContinue
    $actions = @($task.Actions)
    $taskMatches = $task -and (Test-DotBridgeOwner $task) -and $actions.Count -eq 1 -and
        $actions[0].Execute -ieq $Paths.Exe -and $actions[0].WorkingDirectory -ieq $Paths.Root -and
        $actions[0].Arguments -ieq ('-I "{0}" tray' -f $Paths.Main)
    # Both generations use the same tray task. A legacy hash can only
    # authorize the legacy path, even during an interrupted upgrade.
    $ownLink = Test-DotBridgeLink $Paths $record
    # The desktop shortcut likewise counts only through this generation's record.
    $shortcut = if ($Paths.Shortcut) { Get-Item -LiteralPath $Paths.Shortcut -Force -ErrorAction SilentlyContinue }
    $ownShortcut = $false
    $shortcutError = $null
    if ($shortcut -and $record.shortcut_sha256 -match '^[a-f0-9]{64}$' -and (Test-DotBridgePlainFile $Paths.Shortcut)) {
        # 桌面上的读不了（被独占打开、云端文件脱机等）就确认不了归属：调用方不动它，也不让安装、设置或卸载因此失败。
        try {
            $hash = (Get-FileHash -LiteralPath $Paths.Shortcut -Algorithm SHA256 -ErrorAction Stop).Hash
            $ownShortcut = $hash -ieq $record.shortcut_sha256
        } catch { $shortcutError = $_.Exception.Message }
    }
    # 本安装放过桌面快捷方式（记录里有摘要），现在却不在了或已不是那个：当作使用者删了。读不了的不算。
    $shortcutGone = $record.shortcut_sha256 -match '^[a-f0-9]{64}$' -and -not $ownShortcut -and -not $shortcutError
    if (-not $record -and $legacy) {
        $record = $legacy
        $recordPaths = $Paths.Legacy
    }
    [pscustomobject]@{
        Record = $record; Task = $task; Matches = $taskMatches; OwnTask = ($record.registered -and $taskMatches)
        Link = $link; OwnLink = $ownLink; RecordPaths = $recordPaths; Legacy = $legacy
        Shortcut = $shortcut; OwnShortcut = $ownShortcut; ShortcutError = $shortcutError; ShortcutGone = $shortcutGone
    }
}

function Assert-DotBridgeObjects($Objects, [switch]$CheckLink) {
    if ($Objects.Task -and -not $Objects.OwnTask) { throw (Get-DotBridgeText '同名托盘任务不属于本安装。' "The tray task of the same name does not belong to this installation." "同名のトレイタスクはこのインストールのものではありません。") }
    if ($CheckLink -and $Objects.Link -and -not $Objects.OwnLink) { throw (Get-DotBridgeText "开始菜单中的 $($Objects.Link.FullName) 与本安装记录不匹配。" "$($Objects.Link.FullName) in the Start menu does not match this installation's record." "スタートメニューの $($Objects.Link.FullName) がこのインストールの記録と一致しません。") }
}

function Get-DotBridgePythonProcesses($Paths, [ValidateSet('ui','tray')][string]$Command) {
    # An isolated venv launcher may have a second, base-Python process.
    $prefix = $Paths.Root + '\'
    $main = [regex]::Escape($Paths.Main)
    $invocation = '^\s*(?:"[^"]+"|\S+)\s+(?:-[IBSEsu]+\s+)*'
    $ending = if ($Command -eq 'ui') { '\s+ui(?:\s+--(?:stay|client|wait))*\s*$' } else { '\s+tray(?:\s+--autostart)?\s*$' }
    $absolute = $invocation + '(?:"' + $main + '"|' + $main + ')' + $ending
    $relative = $invocation + '"?(?:\.\\)?main\.py"?' + $ending
    $python = @(Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'")
    $venvIds = @($python | Where-Object { $_.ExecutablePath -and $_.CommandLine -and
        $_.ExecutablePath.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase) -and
        $_.CommandLine.Replace('/', '\') -match $relative } | ForEach-Object { $_.ProcessId })
    $python | Where-Object { $_.CommandLine -and (
        $_.CommandLine.Replace('/', '\') -match $absolute -or
        (($_.ProcessId -in $venvIds -or $_.ParentProcessId -in $venvIds) -and $_.CommandLine.Replace('/', '\') -match $relative)) }
}

function Get-DotBridgeWebViewProcesses([string]$Directory) {
    $profileDir = Join-Path $Directory 'data\webview'
    $option = '--user-data-dir='
    $engines = @(Get-CimInstance Win32_Process -Filter "Name='msedgewebview2.exe'")
    $owned = @{}
    $inherited = @()
    foreach ($engine in $engines) {
        if (-not $engine.CommandLine) { continue }
        # Read the switch as one argument even if the profile contains spaces.
        $value = $null
        foreach ($token in [regex]::Matches($engine.CommandLine, '(?:[^\s"]+|"[^"]*")+')) {
            $arg = $token.Value.Replace('"', '')
            if ($arg.StartsWith($option, [StringComparison]::OrdinalIgnoreCase)) { $value = $arg.Substring($option.Length) }
        }
        if ($null -eq $value) { $inherited += $engine; continue }
        if (-not [IO.Path]::IsPathRooted($value)) { continue }
        try { $dir = [IO.Path]::GetFullPath($value).TrimEnd('\') } catch { continue }
        if ($dir -ieq $profileDir -or $dir.StartsWith($profileDir + '\', [StringComparison]::OrdinalIgnoreCase)) {
            $owned[$engine.ProcessId] = $engine
        }
    }
    # Renderer/GPU children may omit the profile switch. Follow only WebView2
    # parents of this profile and never cross an explicit, different profile.
    do {
        $count = $owned.Count
        foreach ($engine in $inherited) {
            $parent = $owned[$engine.ParentProcessId]
            if ($parent -and $engine.CreationDate -ge $parent.CreationDate) {
                $owned[$engine.ProcessId] = $engine
            }
        }
    } while ($owned.Count -gt $count)
    $owned.Values
}

function Stop-DotBridgeProcess($Process) {
    $live = Get-Process -Id $Process.ProcessId -ErrorAction SilentlyContinue
    if (-not $live -or $live.HasExited) { return }
    $started = $live.StartTime
    if (-not $started) {
        if ($live.HasExited) { return }
        throw (Get-DotBridgeText "无法核对进程 $($Process.ProcessId) 的启动时间。" "Cannot check the start time of process $($Process.ProcessId)." "プロセス $($Process.ProcessId) の開始時刻を確認できません。")
    }
    if ([Math]::Abs(($started - $Process.CreationDate).TotalMilliseconds) -ge 1) { return }
    try { $live.Kill() } catch [InvalidOperationException] { if (-not $live.HasExited) { throw } }
    if (-not $live.WaitForExit(10000)) { throw (Get-DotBridgeText "进程 $($Process.ProcessId) 未能停止。" "Process $($Process.ProcessId) did not stop." "プロセス $($Process.ProcessId) を終了できませんでした。") }
}

function Stop-DotBridgeReview([string]$Directory) {
    $paths = @{Root=$Directory; Main=(Join-Path $Directory 'main.py')}
    $windows = @(Get-DotBridgePythonProcesses $paths ui)
    $ownerFile = Join-Path $Directory 'data\ui.lock'
    if (Test-DotBridgePlainFile $ownerFile) {
        try { $owner = [IO.File]::ReadAllText($ownerFile) | ConvertFrom-Json } catch { $owner = $null }
        if ($owner -and $owner.pid) {
            $windows += @(Get-DotBridgePythonProcesses $paths tray | Where-Object { $_.ProcessId -eq $owner.pid })
        }
    }
    $engines = @(Get-DotBridgeWebViewProcesses $Directory)
    foreach ($process in ($windows + $engines)) { Stop-DotBridgeProcess $process }
}

function Request-DotBridgeUpdateExit($Paths) {
    # Give a resident its normal exit sequence before falling back to stopping verified processes.
    $processes = @(Get-DotBridgePythonProcesses $Paths tray) + @(Get-DotBridgePythonProcesses $Paths ui)
    $record = Join-Path $Paths.Root 'data\tray.json'
    if ($processes -and (Test-DotBridgePlainFile $record)) {
        try {
            $app = [IO.File]::ReadAllText($record) | ConvertFrom-Json
            if ($app.pid -in $processes.ProcessId -and $app.session -match '^[a-f0-9]{32}$' -and !$app.left) {
                $request = Join-Path $Paths.Root 'data\tray-quit.json'
                $body = @{session=$app.session; reason='update'} | ConvertTo-Json
                $tmp = $request + '.' + [guid]::NewGuid()
                try {
                    [IO.File]::WriteAllText($tmp, $body)
                    if (![IO.File]::Exists($request)) { [IO.File]::Move($tmp, $request) }
                } finally { [IO.File]::Delete($tmp) }
                if ($app.port -gt 0 -and $app.port -le 65535) {
                    $bell = [Net.Sockets.UdpClient]::new()
                    try { [void]$bell.Send([byte[]]@(0), 1, '127.0.0.1', [int]$app.port) }
                    finally { $bell.Dispose() }
                }
                Wait-Process -Id $app.pid -Timeout 10 -ErrorAction SilentlyContinue
            }
        } catch { Write-Verbose $_.Exception.Message }
    }
}

function Stop-DotBridgeTray($Paths, $Objects, [switch]$Preview) {
    Write-Output (Get-DotBridgeText "停止本安装的托盘：$($Paths.Root)" "Stopping this installation's tray · $($Paths.Root)" "このインストールのトレイを終了します · $($Paths.Root)")
    if ($Preview) { return }
    if ($Objects.OwnTask -and $Objects.Task.State -eq 'Running') {
        Stop-ScheduledTask -TaskName $Paths.Task -TaskPath '\'
    }
    Request-DotBridgeUpdateExit $Paths
    foreach ($p in (Get-DotBridgePythonProcesses $Paths tray)) { Stop-DotBridgeProcess $p }
}

function Set-DotBridgeAppId([string]$Path, [string]$AppId) {
    # 写快捷方式的 System.AppUserModel.ID（propkey.h 的 PKEY_AppUserModel_ID），经 IPropertyStore。
    if (-not ('DotBridgeLink.AppId' -as [type])) {
        Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
namespace DotBridgeLink {
    [StructLayout(LayoutKind.Sequential, Pack = 4)]
    struct PropertyKey { public Guid FormatId; public int PropertyId; }
    [StructLayout(LayoutKind.Sequential)]
    struct PropVariant { public ushort Type; ushort reserved1, reserved2, reserved3; public IntPtr Value; IntPtr unused; }
    [ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IPropertyStore {
        void GetCount(out uint count);
        void GetAt(uint index, out PropertyKey key);
        void GetValue(ref PropertyKey key, out PropVariant value);
        void SetValue(ref PropertyKey key, ref PropVariant value);
        void Commit();
    }
    [ComImport, Guid("00021401-0000-0000-C000-000000000046")]
    class ShellLink { }
    public static class AppId {
        public static void Set(string path, string id) {
            object link = new ShellLink();
            try {
                ((IPersistFile)link).Load(path, 2);  // STGM_READWRITE
                var key = new PropertyKey { FormatId = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"), PropertyId = 5 };
                var value = new PropVariant { Type = 31, Value = Marshal.StringToCoTaskMemUni(id) };  // VT_LPWSTR
                try {
                    ((IPropertyStore)link).SetValue(ref key, ref value);
                    ((IPropertyStore)link).Commit();
                } finally { Marshal.FreeCoTaskMem(value.Value); }
                ((IPersistFile)link).Save(path, true);
            } finally { Marshal.ReleaseComObject(link); }
        }
    }
}
'@
    }
    [DotBridgeLink.AppId]::Set($Path, $AppId)
}

function Save-DotBridgeLink($Paths, [string]$Path, [switch]$Startup) {
    [IO.Directory]::CreateDirectory((Split-Path -Parent $Path)) | Out-Null
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut($Path)
    $shortcut.TargetPath = $Paths.Exe
    $shortcut.Arguments = if ($Startup) { '-I "{0}" tray --autostart' -f $Paths.Main }
                          else { '-I "{0}" open' -f $Paths.Main }
    $shortcut.WorkingDirectory = $Paths.Root
    $shortcut.IconLocation = (Join-Path $Paths.Root 'swall\web\app.ico') + ',0'
    $shortcut.Save()
    # 只影响任务栏显示，写不上不让安装失败。
    try { Set-DotBridgeAppId $Path $Paths.AppId } catch {
        Write-Warning (Get-DotBridgeText "没能给快捷方式写上 AppUserModelID，任务栏可能仍显示 Python：$($_.Exception.Message)" "Could not set the shortcut's AppUserModelID. The taskbar may still show Python. $($_.Exception.Message)" "ショートカットに AppUserModelID を設定できませんでした。タスクバーに Python と表示されることがあります。$($_.Exception.Message)")
    }
}

# 开始菜单入口；-Shortcut 时是桌面快捷方式。本安装的也换成新建的（旧版建的没有 AppUserModelID）。
function Install-DotBridgeLink($Paths, [switch]$Shortcut) {
    $objects = Get-DotBridgeObjects $Paths
    Assert-DotBridgeObjects $objects -CheckLink
    $record = $objects.Record
    # 旧名字那一代的记录（Legacy）只认旧名字的入口，它的摘要不带进本代的记录。
    $current = if ($objects.RecordPaths -eq $Paths) { $record }
    $path, $own = if ($Shortcut) { $Paths.Shortcut, $objects.OwnShortcut } else { $Paths.Link, $objects.OwnLink }
    [IO.Directory]::CreateDirectory((Split-Path -Parent $Paths.Record)) | Out-Null
    # 建在同一文件夹，才能整个换上。
    $temp = $path -replace '\.lnk$', ('-' + [guid]::NewGuid() + '.lnk')
    try {
        Save-DotBridgeLink $Paths $temp
        $digest = (Get-FileHash -LiteralPath $temp).Hash
        $linkDigest, $shortcutDigest = if ($Shortcut) { $current.sha256, $digest } else { $digest, $current.shortcut_sha256 }
        Write-DotBridgeRecord $Paths $linkDigest ([bool]$record.registered) $shortcutDigest
        try {
            if ($own) { [IO.File]::Replace($temp, $path, [NullString]::Value) } else { [IO.File]::Move($temp, $path) }
        } catch {
            # 换不上时记录退回原样，原来那个仍算本安装的；只是没换新就照旧用。
            $failure = $_
            if ($current) { Write-DotBridgeRecord $Paths $current.sha256 $current.registered $current.shortcut_sha256 }
            if (-not $own) { throw $failure }
            Write-Warning (Get-DotBridgeText "没能换新 $path，保留原来的：$($failure.Exception.Message)" "Could not replace $path. Keeping the existing one. $($failure.Exception.Message)" "$path を置き換えられなかったため、既存のものを使います。$($failure.Exception.Message)")
        }
        if (-not $Shortcut) { Remove-LegacyDesktop $Paths.Legacy }
    } finally {
        # 文件夹建不了时 Delete 也会抛错，盖掉真正的原因。
        if ([IO.File]::Exists($temp)) { [IO.File]::Delete($temp) }
    }
}

# 桌面快捷方式：只建、刷新、删本安装的，别人的不动。data/settings.json 的 desktop_shortcut 存使用者的选择，
# 安装记录的 shortcut_sha256 存本安装放了哪个。只提示，不让安装因桌面图标失败。
function Set-DotBridgeShortcut($Paths, [bool]$Enabled, [string]$Interpreter, [switch]$Preview) {
    try {
        if (-not $Paths.Shortcut) { Write-Output (Get-DotBridgeText '找不到当前用户的桌面，跳过桌面快捷方式。' "Cannot find the desktop of the current user. Skipping the desktop shortcut." "現在のユーザーのデスクトップが見つからないため、デスクトップのショートカットを省略します。"); return }
        $objects = Get-DotBridgeObjects $Paths
        if ($objects.ShortcutError) {
            Write-Warning (Get-DotBridgeText "读不了桌面上的 $($Paths.Shortcut)，确认不了归属，这次不改动它，也不改 desktop_shortcut：$($objects.ShortcutError)" "Cannot read $($Paths.Shortcut) on the desktop to verify its owner. Leaving it and desktop_shortcut unchanged this time. $($objects.ShortcutError)" "デスクトップの $($Paths.Shortcut) を読み取れず所有者を確認できないため、今回はそれも desktop_shortcut も変更しません。$($objects.ShortcutError)")
            return
        }
        $foreign = $objects.Shortcut -and -not $objects.OwnShortcut
        $plan = if ($foreign) { Get-DotBridgeText "桌面上的 $($Paths.Shortcut) 不属于本安装，不改动它" "$($Paths.Shortcut) on the desktop does not belong to this installation. Leaving it unchanged" "デスクトップの $($Paths.Shortcut) はこのインストールのものではないため変更しません" }
                elseif ($Enabled -and $objects.OwnShortcut) { Get-DotBridgeText "刷新桌面快捷方式 $($Paths.Shortcut)" "Refreshing the desktop shortcut $($Paths.Shortcut)" "デスクトップのショートカットを更新します $($Paths.Shortcut)" }
                elseif ($Enabled) { Get-DotBridgeText "在桌面建快捷方式 $($Paths.Shortcut)" "Creating a desktop shortcut $($Paths.Shortcut)" "デスクトップにショートカットを作成します $($Paths.Shortcut)" }
                elseif ($objects.OwnShortcut) { Get-DotBridgeText "删除本安装的桌面快捷方式 $($Paths.Shortcut)" "Removing this installation's desktop shortcut $($Paths.Shortcut)" "このインストールのデスクトップのショートカットを削除します $($Paths.Shortcut)" }
                else { Get-DotBridgeText '不建桌面快捷方式' "No desktop shortcut" "デスクトップのショートカットは作成しません" }
        $value = $Enabled.ToString().ToLowerInvariant()
        Write-Output (Get-DotBridgeText "$($Paths.Name)：desktop_shortcut=$value；$plan。" "$($Paths.Name) desktop_shortcut=$value · $plan" "$($Paths.Name) desktop_shortcut=$value · $plan")
        if ($Preview) { return }
        if ($Enabled -and -not $foreign) {
            Install-DotBridgeLink $Paths -Shortcut
        } else {
            if ($objects.OwnShortcut) { Remove-Item -LiteralPath $Paths.Shortcut -Force }
            if ($objects.RecordPaths -eq $Paths -and $objects.Record.shortcut_sha256 -notin $null, '-') {
                Write-DotBridgeRecord $Paths $objects.Record.sha256 $objects.Record.registered '-'
            }
        }
        $choice = if ($Enabled) { 'on' } else { 'off' }
        & $Interpreter -IB (Join-Path $Paths.Root 'install_snapshot.py') --shortcut-setting $Paths.Root $choice
        if ($LASTEXITCODE -ne 0) { throw (Get-DotBridgeText '写 desktop_shortcut 失败。' "Could not save desktop_shortcut." "desktop_shortcut を保存できませんでした。") }
    } catch {
        Write-Warning (Get-DotBridgeText "桌面快捷方式没有设好，安装照常继续：$($_.Exception.Message)" "The desktop shortcut was not set up. Installation continues. $($_.Exception.Message)" "デスクトップのショートカットを設定できませんでしたが、インストールは続行します。$($_.Exception.Message)")
    }
}

function Set-DotBridgePreference($Paths, [bool]$Enabled, [string]$Interpreter) {
    $choice = if ($Enabled) { 'on' } else { 'off' }
    & $Interpreter -IB (Join-Path $Paths.Root 'install_snapshot.py') --tray-setting $Paths.Root $choice
    if ($LASTEXITCODE -ne 0) { throw (Get-DotBridgeText '写 tray_enabled 失败。' "Could not save tray_enabled." "tray_enabled を保存できませんでした。") }
}

# 不经登录任务，现在就在托盘里启动本安装。没起来只提示：装好的照样能从开始菜单打开。
function Start-DotBridgeTray($Paths) {
    try { Start-Process -FilePath $Paths.Exe -ArgumentList ('-I "{0}" tray --autostart' -f $Paths.Main) -WorkingDirectory $Paths.Root -WindowStyle Hidden }
    catch {
        Write-Warning (Get-DotBridgeText "没能启动 Dot Bridge，请从开始菜单打开它：$($_.Exception.Message)" "Could not start Dot Bridge. Open it from the Start menu. $($_.Exception.Message)" "Dot Bridge を起動できませんでした。スタートメニューから開いてください。$($_.Exception.Message)")
    }
}

function Get-DotBridgeStartupState($Paths) {
    if (!$Paths.Startup -or !$Paths.Receipt) { return 'unknown' }
    try {
        $hash = $null
        if (Test-Path -LiteralPath $Paths.Receipt -ErrorAction Stop) {
            if (!(Test-DotBridgePlainFile $Paths.Receipt)) { return 'unknown' }
            $hash = [IO.File]::ReadAllText($Paths.Receipt).Trim()
            if ($hash -notmatch '^[a-f0-9]{64}$') { return 'unknown' }
        }
        if (!(Test-Path -LiteralPath $Paths.Startup -ErrorAction Stop)) {
            if ($hash) { return 'deleted' }
            return 'absent'
        }
        if (!(Test-DotBridgePlainFile $Paths.Startup)) { return 'foreign' }
        if ($hash -and (Get-FileHash -LiteralPath $Paths.Startup -ErrorAction Stop).Hash -ieq $hash) { return 'owned' }
        return 'foreign'
    } catch { return 'unknown' }
}

function Set-DotBridgeStartup($Paths, [bool]$Enabled, [string]$Interpreter, [switch]$Install) {
    $objects = Get-DotBridgeObjects $Paths
    Assert-DotBridgeObjects $objects
    $state = Get-DotBridgeStartupState $Paths
    $path = $Paths.Startup
    if ($state -in 'unknown','foreign') {
        $message = Get-DotBridgeText "无法确认启动快捷方式归属，保留 $path" "Cannot verify the Startup shortcut. Keeping $path" "スタートアップの所有者を確認できないため残します $path"
        if (!$Install) { throw $message }
        Write-Warning $message
    }
    $created = $false
    $temp = $null
    $oldXml = if ($objects.OwnTask) { Export-ScheduledTask -TaskName $Paths.Task -TaskPath '\' }
    if ($objects.OwnTask -and !$oldXml) {
        throw (Get-DotBridgeText '无法备份旧登录任务，已停止迁移。' 'Cannot back up the old sign-in task. Migration stopped.' '旧ログインタスクを保存できないため移行を中止しました。')
    }
    try {
        if ($objects.OwnTask) {
            Assert-DotBridgeObjects (Get-DotBridgeObjects $Paths)
            Unregister-ScheduledTask -TaskName $Paths.Task -TaskPath '\' -Confirm:$false
        }
        if ($objects.Record.registered) {
            Write-DotBridgeRecord $objects.RecordPaths $objects.Record.sha256 $false $objects.Record.shortcut_sha256
        }
        if ($state -notin 'unknown','foreign') {
            if ($Enabled -and $state -ne 'owned') {
                $temp = $path -replace '\.lnk$', ('-' + [guid]::NewGuid() + '.lnk')
                Save-DotBridgeLink $Paths $temp -Startup
                $hash = (Get-FileHash -LiteralPath $temp -ErrorAction Stop).Hash
                [IO.File]::Move($temp, $path)
                $created = $true
                [IO.File]::WriteAllText($Paths.Receipt, $hash)
            }
            Set-DotBridgePreference $Paths $Enabled $Interpreter
            if (!$Enabled) {
                if ($state -eq 'owned' -and (Get-DotBridgeStartupState $Paths) -eq 'owned') {
                    [IO.File]::Delete($path)
                }
                [IO.File]::Delete($Paths.Receipt)
            }
        }
    } catch {
        if ($created -and (Test-DotBridgePlainFile $path) -and (Get-FileHash -LiteralPath $path).Hash -ieq $hash) {
            [IO.File]::Delete($path)
            [IO.File]::Delete($Paths.Receipt)
        }
        if ($oldXml -and !(Get-DotBridgeTask $Paths.Task)) {
            Register-ScheduledTask -TaskName $Paths.Task -TaskPath '\' -Xml $oldXml | Out-Null
            Write-DotBridgeRecord $objects.RecordPaths $objects.Record.sha256 $true $objects.Record.shortcut_sha256
        }
        throw
    } finally {
        if ($temp -and [IO.File]::Exists($temp)) { [IO.File]::Delete($temp) }
    }
}

function Remove-DotBridgeDesktop($Paths, $Objects, [switch]$Preview) {
    Stop-DotBridgeTray $Paths $objects -Preview:$Preview
    $startup = Get-DotBridgeStartupState $Paths
    if ($startup -eq 'deleted' -and !$Preview) { [IO.File]::Delete($Paths.Receipt) }
    if ($startup -eq 'owned') {
        Write-Output (Get-DotBridgeText "删除启动快捷方式 $($Paths.Startup)" "Removing Startup shortcut $($Paths.Startup)" "スタートアップを削除します $($Paths.Startup)")
        if (!$Preview) {
            [IO.File]::Delete($Paths.Startup)
            [IO.File]::Delete($Paths.Receipt)
        }
    } elseif ($startup -in 'unknown','foreign') {
        Write-Warning (Get-DotBridgeText "保留未核实的启动快捷方式 $($Paths.Startup)" "Keeping unverified Startup shortcut $($Paths.Startup)" "未確認のスタートアップを残します $($Paths.Startup)")
    }
    Write-Output (Get-DotBridgeText "清理本安装的托盘任务 $($Paths.Task)、开始菜单入口 $($Paths.Link) 和桌面快捷方式 $($Paths.Shortcut)" "Removing this installation's tray task $($Paths.Task), Start menu entry $($Paths.Link) and desktop shortcut $($Paths.Shortcut)" "このインストールのトレイタスク $($Paths.Task)、スタートメニュー項目 $($Paths.Link)、デスクトップのショートカット $($Paths.Shortcut) を削除します")
    if ($objects.Task -and -not $objects.OwnTask) { Write-Warning (Get-DotBridgeText "保留无法确认归属的托盘任务 $($Paths.Task)。" "Keeping the unverified tray task $($Paths.Task)." "所有者を確認できないトレイタスクを残します $($Paths.Task)") }
    if ($objects.Link -and -not $objects.OwnLink) { Write-Warning (Get-DotBridgeText "保留无法确认归属或内容已改的入口 $($Paths.Link)。" "Keeping an unverified or changed entry $($Paths.Link)." "所有者を確認できないか変更された項目を残します $($Paths.Link)") }
    if ($objects.ShortcutError) {
        Write-Warning (Get-DotBridgeText "读不了桌面快捷方式 $($Paths.Shortcut)，确认不了归属，先保留它：$($objects.ShortcutError)" "Cannot read the desktop shortcut $($Paths.Shortcut) to verify its owner. Keeping it for now. $($objects.ShortcutError)" "デスクトップのショートカット $($Paths.Shortcut) を読み取れず所有者を確認できないため、いったん残します。$($objects.ShortcutError)")
    } elseif ($objects.Shortcut -and -not $objects.OwnShortcut) {
        Write-Warning (Get-DotBridgeText "保留不属于本安装或内容已改的桌面快捷方式 $($Paths.Shortcut)。" "Keeping the desktop shortcut $($Paths.Shortcut). It is not this installation's or was changed." "このインストールのものではないか変更されたデスクトップのショートカットを残します $($Paths.Shortcut)")
    }
    if ($objects.Legacy) { Remove-LegacyDesktop $Paths.Legacy -Preview:$Preview }
    if ($Preview) { return }
    if ($objects.OwnTask) { Unregister-ScheduledTask -TaskName $Paths.Task -TaskPath '\' -Confirm:$false }
    if ($objects.OwnLink) { Remove-Item -LiteralPath $Paths.Link -Force }
    # 桌面那个读不了或删不掉时卸载照常往下走；记录只留它，保留文件时重跑卸载可以删掉。
    # 它的摘要只会来自本代的记录（见 Get-DotBridgeObjects）。
    $kept = if ($objects.ShortcutError) { $objects.Record.shortcut_sha256 }
    if ($objects.OwnShortcut) {
        try { Remove-Item -LiteralPath $Paths.Shortcut -Force -ErrorAction Stop } catch {
            Write-Warning (Get-DotBridgeText "没能删除桌面快捷方式 $($Paths.Shortcut)，先保留它：$($_.Exception.Message)" "Could not delete the desktop shortcut $($Paths.Shortcut). Keeping it for now. $($_.Exception.Message)" "デスクトップのショートカット $($Paths.Shortcut) を削除できなかったため、いったん残します。$($_.Exception.Message)")
            $kept = $objects.Record.shortcut_sha256
        }
    }
    if ($kept) { Write-DotBridgeRecord $Paths '-' $false $kept }
    elseif ($objects.Record -and $objects.RecordPaths -eq $Paths) { Remove-Item -LiteralPath $Paths.Record -Force }
}

if ($MyInvocation.InvocationName -ne '.') {
    $ErrorActionPreference = 'Stop'
    # 应用里开关自启（enable、disable）先随应用的界面语言（本安装存的 language）。其次看 DOTBRIDGE_LANG：安装脚本给
    # install_snapshot 等辅助进程设的（经它调来的 prepare 随安装的语言），命令行安装拉起的应用也继承它；都没有就按 Windows 显示语言。
    $installLanguage = if ($Operation -in 'enable','disable') { Get-DotBridgeSavedLanguage $Root }
    if (!$installLanguage) { $installLanguage = $env:DOTBRIDGE_LANG }
    if ($Operation -eq 'close-review') {
        Stop-DotBridgeReview $Root
        exit 0
    }
    if ($Operation -eq 'owns-review') {
        $paths = @{Root=$Root; Main=(Join-Path $Root 'main.py')}
        foreach ($p in (@(Get-DotBridgePythonProcesses $paths ui) + @(Get-DotBridgePythonProcesses $paths tray))) {
            if ($p.ProcessId -ne $ReviewPid) { continue }
            if ($p.Name -ieq 'pythonw.exe') { exit 0 }
            # Console invocation of main.py tray or ui must also be the current resident.
            $record = Join-Path $Root 'data\tray.json'
            if ($p.Name -ieq 'python.exe' -and (Test-DotBridgePlainFile $record)) {
                $app = [IO.File]::ReadAllText($record) | ConvertFrom-Json
                if ($app.pid -eq $ReviewPid -and !$app.left) { exit 0 }
            }
        }
        exit 1
    }
    $paths = Get-DotBridgePaths $Root 'GroupchatSafetyWall'
    if ($Operation -eq 'prepare') {
        # install_snapshot holds the outer installer's mutex. Config and the
        # reviewed archive have passed validation; venv replacement is next.
        $objects = Get-DotBridgeObjects $paths
        Assert-DotBridgeObjects $objects -CheckLink
        Stop-DotBridgeTray $paths $objects
        exit 0
    }
    $lock = Enter-DotBridgeChange
    try {
        $objects = Get-DotBridgeObjects $paths
        Assert-DotBridgeObjects $objects
        if ($Operation -eq 'enable' -and -not $objects.Record) {
            # Explicit CLI enable on a file-only or retained installation owns
            # just the Startup shortcut. A later normal install can register the Dot Bridge link.
            $marker = Join-Path $paths.Root '.safety-wall-install'
            if (-not (Test-DotBridgePlainFile $marker) -or
                    ([IO.File]::ReadAllText($marker).TrimEnd() -replace '\r\n', "`n") -ine
                    ("GroupchatSafetyWall install`n" + $paths.Root)) { throw (Get-DotBridgeText '无法确认安装目录。' "Cannot verify the installation folder." "インストール先を確認できません。") }
            [IO.Directory]::CreateDirectory((Split-Path -Parent $paths.Record)) | Out-Null
            Write-DotBridgeRecord $paths '-' $false
        }
        Set-DotBridgeStartup $paths ($Operation -eq 'enable') (Join-Path $Root 'venv\Scripts\python.exe')
    } finally { $lock.ReleaseMutex(); $lock.Dispose() }
}
