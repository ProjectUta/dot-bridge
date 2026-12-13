param([ValidateSet('prepare','close-review','owns-review','enable','disable')][string]$Operation, [string]$Root,
      [switch]$MenuQuit, [int]$ReviewPid)

# Shared by install, uninstall and main.py tray. Always derive OS targets from
# the current installation and user. The record is evidence, never a command.
function Enter-DotBridgeChange {
    $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    $mutex = [Threading.Mutex]::new($false, "Local\GroupchatSafetyWall-DotBridge-$sid")
    try {
        if (-not $mutex.WaitOne(0)) { throw '另一个 Dot Bridge 安装或设置操作正在进行。' }
    } catch [Threading.AbandonedMutexException] { } # previous owner exited
    return $mutex
}

function Get-DotBridgePaths([string]$Directory, [string]$ScanTask) {
    $directory = [IO.Path]::GetFullPath($Directory).TrimEnd('\')
    $programs = [Environment]::GetFolderPath('Programs')
    if (-not $programs) { throw '找不到当前用户的开始菜单。' }
    [pscustomobject]@{
        Root = $directory
        Exe = Join-Path $directory 'venv\Scripts\pythonw.exe'
        Main = Join-Path $directory 'main.py'
        Task = "$ScanTask-Tray"
        Link = Join-Path $programs 'Dot Bridge.lnk'
        Record = Join-Path $directory 'data\dotbridge-desktop.json'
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
        throw 'Dot Bridge 安装记录需要本安装的普通 data 目录。'
    }
    if (-not (Get-Item -Force -LiteralPath $Paths.Record -ErrorAction SilentlyContinue)) { return }
    if (-not (Test-DotBridgePlainFile $Paths.Record)) { throw 'Dot Bridge 安装记录不是普通文件。' }
    $record = [IO.File]::ReadAllText($Paths.Record) | ConvertFrom-Json
    if ($record.root -ine $Paths.Root -or $record.task -ine $Paths.Task -or $record.link -ine $Paths.Link -or
            $record.registered -isnot [bool] -or $record.sha256 -notmatch '^(?:-|[a-f0-9]{64})$') {
        throw 'Dot Bridge 安装记录与本目录或当前用户不匹配。'
    }
    return $record
}

function Write-DotBridgeRecord($Paths, [string]$Digest, [bool]$Registered) {
    $temp = $Paths.Record + '.' + [guid]::NewGuid()
    $record = @{root=$Paths.Root; task=$Paths.Task; registered=$Registered; link=$Paths.Link; sha256=$Digest}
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
        Write-Output "清理旧版开始菜单入口 $($Paths.Link)"
        if (-not $Preview) { Remove-Item -LiteralPath $Paths.Link -Force }
    } elseif (Get-Item -LiteralPath $Paths.Link -Force -ErrorAction SilentlyContinue) {
        Write-Warning "保留无法确认归属或内容已改的入口 $($Paths.Link)。"
    }
    if (-not $Preview) { Remove-Item -LiteralPath $Paths.Record -Force }
}

function Get-DotBridgeTask([string]$Name) {
    try {
        Get-ScheduledTask -TaskPath '\' -TaskName $Name -ErrorAction Stop
    } catch {
        if ($_.FullyQualifiedErrorId -like 'CmdletizationQuery_NotFound*') { return }
        throw "无法核实计划任务 $Name，请检查任务计划程序的权限并修复后重试。$($_.Exception.Message)"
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
    if (-not $record -and $legacy) {
        $record = $legacy
        $recordPaths = $Paths.Legacy
    }
    [pscustomobject]@{
        Record = $record; Task = $task; Matches = $taskMatches; OwnTask = ($record.registered -and $taskMatches)
        Link = $link; OwnLink = $ownLink; RecordPaths = $recordPaths; Legacy = $legacy
    }
}

function Assert-DotBridgeObjects($Objects, [switch]$CheckLink) {
    if ($Objects.Task -and -not $Objects.OwnTask) { throw '同名托盘任务不属于本安装。' }
    if ($CheckLink -and $Objects.Link -and -not $Objects.OwnLink) { throw '开始菜单中的 Dot Bridge.lnk 与本安装记录不匹配。' }
}

function New-DotBridgeTaskXml($Paths) {
    $command = [Security.SecurityElement]::Escape($Paths.Exe)
    $entry = [Security.SecurityElement]::Escape($Paths.Main)
    $working = [Security.SecurityElement]::Escape($Paths.Root)
    $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    @"
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <Triggers><LogonTrigger><UserId>$sid</UserId></LogonTrigger></Triggers>
  <Principals><Principal id="User"><UserId>$sid</UserId><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings><MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries><StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit><RestartOnFailure><Interval>PT1M</Interval><Count>3</Count></RestartOnFailure>
  </Settings>
  <Actions Context="User"><Exec><Command>$command</Command><Arguments>-I "$entry" tray</Arguments><WorkingDirectory>$working</WorkingDirectory></Exec></Actions>
</Task>
"@
}

function Get-DotBridgePythonProcesses($Paths, [ValidateSet('ui','tray')][string]$Command) {
    # An isolated venv launcher may have a second, base-Python process.
    $prefix = $Paths.Root + '\'
    $main = [regex]::Escape($Paths.Main)
    $invocation = '^\s*(?:"[^"]+"|\S+)\s+(?:-[IBSEsu]+\s+)*'
    $ending = if ($Command -eq 'ui') { '\s+ui(?:\s+--(?:stay|client|wait))*\s*$' } else { '\s+tray\s*$' }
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
        throw "无法核对进程 $($Process.ProcessId) 的启动时间。"
    }
    if ([Math]::Abs(($started - $Process.CreationDate).TotalMilliseconds) -ge 1) { return }
    try { $live.Kill() } catch [InvalidOperationException] { if (-not $live.HasExited) { throw } }
    if (-not $live.WaitForExit(10000)) { throw "进程 $($Process.ProcessId) 未能停止。" }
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

function Stop-DotBridgeTray($Paths, $Objects, [switch]$Preview) {
    Write-Output "停止本安装的托盘：$($Paths.Root)"
    if ($Preview) { return }
    if ($Objects.OwnTask -and $Objects.Task.State -eq 'Running') {
        Stop-ScheduledTask -TaskName $Paths.Task -TaskPath '\'
    }
    foreach ($p in (Get-DotBridgePythonProcesses $Paths tray)) { Stop-DotBridgeProcess $p }
}

function Install-DotBridgeLink($Paths) {
    $objects = Get-DotBridgeObjects $Paths
    Assert-DotBridgeObjects $objects -CheckLink
    if ($objects.OwnLink) {
        Remove-LegacyDesktop $Paths.Legacy
        return
    }
    $parent = Split-Path -Parent $Paths.Link
    [IO.Directory]::CreateDirectory($parent) | Out-Null
    [IO.Directory]::CreateDirectory((Split-Path -Parent $Paths.Record)) | Out-Null
    $temp = Join-Path $parent ("Dot Bridge-" + [guid]::NewGuid() + ".lnk")
    try {
        $shell = New-Object -ComObject WScript.Shell
        $shortcut = $shell.CreateShortcut($temp)
        $shortcut.TargetPath = $Paths.Exe
        $shortcut.Arguments = '-I "{0}" open' -f $Paths.Main
        $shortcut.WorkingDirectory = $Paths.Root
        $shortcut.IconLocation = (Join-Path $Paths.Root 'swall\web\app.ico') + ',0'
        $shortcut.Save()
        Write-DotBridgeRecord $Paths (Get-FileHash -LiteralPath $temp).Hash ([bool]$objects.Record.registered)
        [IO.File]::Move($temp, $Paths.Link)
        Remove-LegacyDesktop $Paths.Legacy
    } finally {
        [IO.File]::Delete($temp)
    }
}

function Set-DotBridgePreference($Paths, [bool]$Enabled, [string]$Interpreter) {
    $choice = if ($Enabled) { 'on' } else { 'off' }
    & $Interpreter -IB (Join-Path $Paths.Root 'install_snapshot.py') --tray-setting $Paths.Root $choice
    if ($LASTEXITCODE -ne 0) { throw '写 tray_enabled 失败。' }
}

function Set-DotBridgeStartup($Paths, [bool]$Enabled, [string]$Interpreter) {
    $objects = Get-DotBridgeObjects $Paths
    Assert-DotBridgeObjects $objects
    if ($Enabled -and -not $objects.Record) { throw '请先运行新版安装命令，登记 Dot Bridge 入口。' }
    $oldXml = if ($objects.OwnTask) { Export-ScheduledTask -TaskName $Paths.Task -TaskPath '\' }
    $registeredHere = $false
    try {
        if ($Enabled) {
            Register-ScheduledTask -TaskName $Paths.Task -TaskPath '\' -Xml (New-DotBridgeTaskXml $Paths) -Force:([bool]$objects.OwnTask) | Out-Null
            $registeredHere = $true
            Start-ScheduledTask -TaskName $Paths.Task -TaskPath '\'
        } elseif ($objects.OwnTask) {
            Unregister-ScheduledTask -TaskName $Paths.Task -TaskPath '\' -Confirm:$false
        }
        if ($objects.Record -and $Enabled -ne $objects.Record.registered) {
            Write-DotBridgeRecord $objects.RecordPaths $objects.Record.sha256 $Enabled
        }
        Set-DotBridgePreference $Paths $Enabled $Interpreter
    } catch {
        $current = Get-DotBridgeObjects $Paths
        if ($current.Task -and -not ($current.OwnTask -or ($registeredHere -and $current.Matches))) { throw }
        if ($oldXml) {
            Register-ScheduledTask -TaskName $Paths.Task -TaskPath '\' -Xml $oldXml -Force:([bool]$current.Task) | Out-Null
            Start-ScheduledTask -TaskName $Paths.Task -TaskPath '\'
        } elseif ($registeredHere -and $current.Matches) {
            Stop-ScheduledTask -TaskName $Paths.Task -TaskPath '\'
            Unregister-ScheduledTask -TaskName $Paths.Task -TaskPath '\' -Confirm:$false
        }
        if ($objects.Record -and $objects.Record.registered -ne $current.Record.registered) {
            Write-DotBridgeRecord $objects.RecordPaths $objects.Record.sha256 $objects.Record.registered
        }
        throw
    }
}

function Remove-DotBridgeDesktop($Paths, $Objects, [switch]$Preview) {
    Stop-DotBridgeTray $Paths $objects -Preview:$Preview
    Write-Output "清理本安装的托盘任务 $($Paths.Task) 和开始菜单入口 $($Paths.Link)"
    if ($objects.Task -and -not $objects.OwnTask) { Write-Warning "保留无法确认归属的托盘任务 $($Paths.Task)。" }
    if ($objects.Link -and -not $objects.OwnLink) { Write-Warning "保留无法确认归属或内容已改的入口 $($Paths.Link)。" }
    if ($objects.Legacy) { Remove-LegacyDesktop $Paths.Legacy -Preview:$Preview }
    if ($Preview) { return }
    if ($objects.OwnTask) { Unregister-ScheduledTask -TaskName $Paths.Task -TaskPath '\' -Confirm:$false }
    if ($objects.OwnLink) { Remove-Item -LiteralPath $Paths.Link -Force }
    if ($objects.Record -and $objects.RecordPaths -eq $Paths) { Remove-Item -LiteralPath $Paths.Record -Force }
}

if ($MyInvocation.InvocationName -ne '.') {
    $ErrorActionPreference = 'Stop'
    if ($Operation -eq 'close-review') {
        Stop-DotBridgeReview $Root
        exit 0
    }
    if ($Operation -eq 'owns-review') {
        $paths = @{Root=$Root; Main=(Join-Path $Root 'main.py')}
        foreach ($p in (@(Get-DotBridgePythonProcesses $paths ui) + @(Get-DotBridgePythonProcesses $paths tray))) {
            if ($p.ProcessId -eq $ReviewPid -and $p.Name -ieq 'pythonw.exe') { exit 0 }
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
            # just the task. A later normal install can register the Dot Bridge link.
            $marker = Join-Path $paths.Root '.safety-wall-install'
            if (-not (Test-DotBridgePlainFile $marker) -or
                    ([IO.File]::ReadAllText($marker).TrimEnd() -replace '\r\n', "`n") -ine
                    ("GroupchatSafetyWall install`n" + $paths.Root)) { throw '无法确认安装目录。' }
            [IO.Directory]::CreateDirectory((Split-Path -Parent $paths.Record)) | Out-Null
            Write-DotBridgeRecord $paths '-' $false
        }
        # The tray menu and resident settings page manage their own icon lifetime.
        if (-not $MenuQuit) { Stop-DotBridgeTray $paths $objects }
        Set-DotBridgeStartup $paths ($Operation -eq 'enable') (Join-Path $Root 'venv\Scripts\python.exe')
    } finally { $lock.ReleaseMutex(); $lock.Dispose() }
}
