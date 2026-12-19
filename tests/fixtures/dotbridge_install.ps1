param([string]$Fixture, [ValidateSet('install','detect','uninstall','enable','disable','link','old-links','processes','review','owns-review')][string]$Action,
      [switch]$FileOnly, [switch]$WithTray, [switch]$WithoutTray, [switch]$DesktopShortcut, [switch]$NoDesktopShortcut,
      [switch]$Preview, [switch]$FailSetting, [int]$ReviewPid, [string]$Link, [ValidateSet('None','Read')][string]$HoldDesktop,
      [switch]$FromSource, [switch]$RemoveFiles, [string]$Language, [string]$UICulture, [switch]$Fresh)
$ErrorActionPreference = 'Stop'
$wall = Join-Path $Fixture 'wall'
$global:DotBridgeTestFixture = $Fixture
$global:DotBridgeTestWall = $wall
# The installer's default -InstallDir lives under LOCALAPPDATA: keep it inside the fixture too.
$env:LOCALAPPDATA = Join-Path $Fixture 'LocalAppData'
$env:DOTBRIDGE_TEST_BASE = Join-Path $Fixture 'base\python.exe'
$env:DOTBRIDGE_TEST_FAIL = [int][bool]$FailSetting
$env:DOTBRIDGE_TEST_PROGRAMS = Join-Path $Fixture 'Programs'
$env:DOTBRIDGE_TEST_STARTUP = Join-Path $Fixture 'Startup'
$env:DOTBRIDGE_TEST_DESKTOP = Join-Path $Fixture 'Desktop'
# The tests read UTF-8, which the installer switches to itself; the tray script run on its own writes the console's.
if ([Console]::IsOutputRedirected) { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false }
# Keep the desktop shortcut open until this process exits, sharing nothing (unreadable) or only reading (undeletable).
if ($HoldDesktop) { $held = [IO.File]::Open((Join-Path $env:DOTBRIDGE_TEST_DESKTOP 'Dot Bridge.lnk'), 'Open', 'Read', $HoldDesktop) }
# The scripts run from the installation itself (an in-place re-registration) or, with -FromSource, from the program's
# source in src\, which installs into wall\ through the snapshot stand-in below: how every fresh install and update goes.
$program = if ($FromSource) { Join-Path $Fixture 'src' } else { $wall }
$helper = Join-Path $program 'swall\tray\startup_windows.ps1'
if (-not ([IO.File]::ReadAllText($helper).Contains('$env:DOTBRIDGE_TEST_PROGRAMS')) -or
        -not ([IO.File]::ReadAllText($helper).Contains('$env:DOTBRIDGE_TEST_DESKTOP'))) {
    throw 'Test must redirect the Programs and Desktop folders before running the installer'
}
foreach ($script in $helper, (Join-Path $program 'install_windows.ps1'), (Join-Path $program 'uninstall_windows.ps1')) {
    if ([IO.File]::ReadAllText($script).Contains('GetFolderPath')) { throw "Test must redirect every user folder in $script" }
}
# Every python.exe under the fixture stands in for the real interpreter, and only while the file exists. Each call of
# install_snapshot.py is recorded as RAN with the interpreter that ran it. The tray and shortcut choices and settings, and
# whether Dot Bridge runs, run in $env:DOTBRIDGE_TEST_PYTHON, and only for a folder inside the fixture. The snapshot refuses a target outside the
# fixture, previews nothing, and lays out a minimal installation. Any other call does nothing: provisioning, --finish,
# --config-only, the uninstaller's settings cleanup.
function global:Invoke-FixturePython {
    $invoked = $args[0]
    $rest = @($args | Select-Object -Skip 1)
    if (-not [IO.File]::Exists($invoked)) {
        Write-Host "MISSING $invoked"
        $global:LASTEXITCODE = 9009
        return
    }
    $global:LASTEXITCODE = 0
    # The probe: a venv's python reports its base interpreter, any other python itself.
    if ($rest -contains '-c') {
        return (ConvertTo-Json $(if ($invoked -like '*\venv\Scripts\python.exe') { $env:DOTBRIDGE_TEST_BASE } else { $invoked }))
    }
    if ($rest -contains (Join-Path $global:DotBridgeTestWall 'install_venv.py')) { Write-Host "PROVISION close_review=$env:SAFETY_WALL_CLOSE_REVIEW" }
    if ($rest -contains '--remove-api-credentials') { Write-Host "CREDENTIALS $rest"; return }
    $at = -1
    for ($i = 0; $i -lt $rest.Count; $i++) { if ("$($rest[$i])" -like '*\install_snapshot.py') { $at = $i; break } }
    if ($at -lt 0) { return }  # Skip provisioning, git configuration, and the post-install network selftest.
    Write-Host ('RAN ' + (ConvertTo-Json -Compress -InputObject (@($invoked) + $rest)))
    $after = @($rest | Select-Object -Skip ($at + 1))
    if ("$($after[0])" -match '^--(?:(?:tray|shortcut)-(?:choice|setting)|app-state)$') {
        Write-Host "PREFERENCE $rest"
        if (-not "$($after[1])".StartsWith($global:DotBridgeTestFixture + '\', [StringComparison]::OrdinalIgnoreCase)) {
            throw "fixture: $($after[0]) would read or write outside the fixture: $($after[1])"
        }
        if ($env:DOTBRIDGE_TEST_FAIL -eq '1' -and $after[0] -eq '--tray-setting') { $global:LASTEXITCODE = 1; return }
        & $env:DOTBRIDGE_TEST_PYTHON @rest
        $global:LASTEXITCODE = $LASTEXITCODE
        return
    }
    if ("$($after[0])" -ne '--backend') { return }  # Only the snapshot call starts with --backend.
    $target = [string]$after[-2]
    if (-not $target.StartsWith($global:DotBridgeTestFixture + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw "fixture: the snapshot would install outside the fixture: $target"
    }
    if ($after -contains '--dry-run') { return }
    # What the installer and the shortcuts use afterwards: the program's files, the marker and a venv.
    $source = Split-Path -Parent ([string]$rest[$at])
    $root = [IO.Directory]::CreateDirectory($target).FullName
    foreach ($name in 'install_windows.ps1', 'uninstall_windows.ps1', 'install_snapshot.py', 'main.py') {
        [IO.File]::Copy((Join-Path $source $name), (Join-Path $root $name), $true)
    }
    if (-not [IO.Directory]::Exists((Join-Path $root 'swall'))) { Copy-Item -LiteralPath (Join-Path $source 'swall') -Destination $root -Recurse }
    [IO.File]::WriteAllText((Join-Path $root 'installed_commit.txt'), ('0' * 40) + "`n")
    [IO.File]::WriteAllText((Join-Path $root '.safety-wall-install'), "GroupchatSafetyWall install`n$root`n")
    $venv = [IO.Directory]::CreateDirectory((Join-Path $root 'venv\Scripts')).FullName
    foreach ($name in 'python.exe', 'pythonw.exe') { [IO.File]::WriteAllText((Join-Path $venv $name), '') }
    Write-Host "SNAPSHOT $root"
}
$ExecutionContext.InvokeCommand.PreCommandLookupAction = {
    param($name, $eventArgs)
    if ($name.StartsWith($global:DotBridgeTestFixture + '\', [StringComparison]::OrdinalIgnoreCase) -and $name -like '*\python.exe') {
        $eventArgs.CommandScriptBlock = { Invoke-FixturePython $name @args }.GetNewClosure()
        $eventArgs.StopSearch = $true
    }
}
function Get-ScheduledTask($TaskName, $TaskPath) {
    if ([IO.File]::Exists((Join-Path $Fixture 'denied'))) { throw 'access denied' }
    $file = Join-Path $Fixture "$TaskName.xml"
    if ([IO.File]::Exists($file)) {
        [xml]$xml = [IO.File]::ReadAllText($file)
        $exec = $xml.Task.Actions.Exec
        $state = if ([IO.File]::Exists("$file.running")) { 'Running' } else { 'Ready' }
        return [pscustomobject]@{Principal=$xml.Task.Principals.Principal; State=$state; Actions=@(@{Execute=$exec.Command; Arguments=$exec.Arguments; WorkingDirectory=$exec.WorkingDirectory})}
    }
}
function Register-ScheduledTask($TaskName, $TaskPath, $Xml, [switch]$Force) {
    [IO.File]::WriteAllText((Join-Path $Fixture "$TaskName.xml"), $Xml)
}
function Start-ScheduledTask($TaskName, $TaskPath) {
    [IO.File]::WriteAllText((Join-Path $Fixture "$TaskName.xml.running"), '')
}
function Export-ScheduledTask($TaskName, $TaskPath) {
    [IO.File]::ReadAllText((Join-Path $Fixture "$TaskName.xml"))
}
function Stop-ScheduledTask($TaskName, $TaskPath) {
    Write-Host "STOP $TaskName"
    [IO.File]::Delete((Join-Path $Fixture "$TaskName.xml.running"))
}
function Unregister-ScheduledTask($TaskName, $TaskPath, [switch]$Confirm) {
    [IO.File]::Delete((Join-Path $Fixture "$TaskName.xml"))
}
function Get-CimInstance { }
function Start-Process($FilePath, $ArgumentList, $WorkingDirectory) { Write-Host "START $FilePath $ArgumentList in $WorkingDirectory" }
$location = Join-Path $Fixture 'InstallDir'
function New-Item {}
function Set-ItemProperty($LiteralPath, $Name, $Value) {
    if ($LiteralPath -ne 'HKCU:\Software\ProjectUta\DotBridge' -or $Name -ne 'InstallDir') { throw 'unexpected write' }
    [IO.File]::WriteAllText($location, $Value)
}
function Remove-ItemProperty($LiteralPath, $Name) {
    if ($LiteralPath -ne 'HKCU:\Software\ProjectUta\DotBridge' -or $Name -ne 'InstallDir') { throw 'unexpected removal' }
    [IO.File]::Delete($location)
}
function Get-ItemProperty($LiteralPath) {
    if ($LiteralPath -eq (Join-Path $Fixture 'apps-entry')) {
        return @{DisplayName='Dot Bridge'; DotBridgeRoot=[IO.File]::ReadAllText($LiteralPath)}
    }
    if ($LiteralPath -eq 'HKCU:\Software\ProjectUta\DotBridge' -and [IO.File]::Exists($location)) {
        return @{InstallDir=[IO.File]::ReadAllText($location)}
    }
    [pscustomobject]@{Release=528040; pv='120.0.0.1'; CurrentBuildNumber=22621}
}
if ($UICulture) {
    # Substitute only the native Windows UI language query, for the installer and the scripts run on their own alike.
    $id = [Globalization.CultureInfo]::GetCultureInfo($UICulture).LCID
    Add-Type -Namespace DotBridge -Name WinLanguage -MemberDefinition "public static ushort GetUserDefaultUILanguage() { return $id; }"
}
if ($Action -eq 'install') {
    $options = @{InstallDir = $wall}
    if ($Fresh) { $options.InstallDir = Join-Path $Fixture 'fresh' }
    if ($Language) { $options.Language = $Language }
    & (Join-Path $program 'install_windows.ps1') -Backend codex -Python $env:DOTBRIDGE_TEST_BASE -DryRun:$Preview -NoTask:$FileOnly -Tray:$WithTray -NoTray:$WithoutTray `
        -DesktopShortcut:$DesktopShortcut -NoDesktopShortcut:$NoDesktopShortcut @options
} elseif ($Action -eq 'uninstall') {
    function Get-CimInstance($Class, $Filter) {
        if ($Filter) {
            if ($Filter -match 'msedgewebview2') {
                @{ProcessId=56; CreationDate=[datetime]'2026-01-01'; CommandLine=('edge --user-data-dir="{0}\data\webview"' -f $wall)}
            }
            return
        }
        $i = 50
        foreach ($exe in "$wall\runtime\git\git.exe", "$wall\runtime\gh\gh.exe", "$wall\bin\child.exe",
                         "$wall-other\git.exe", "$Fixture\base\python.exe") {
            $i++
            @{ProcessId=$i; Name=[IO.Path]::GetFileName($exe); ExecutablePath=$exe
              CommandLine=('program "{0}\main.py"' -f $wall); CreationDate=[datetime]'2026-01-01'}
        }
        @{ProcessId=$PID; ExecutablePath="$wall\powershell.exe"}
    }
    function Get-Process($Id) {
        $live = [pscustomobject]@{Id=$Id; StartTime=[datetime]'2026-01-01'; HasExited=$false}
        $live | Add-Member ScriptMethod Kill { Write-Host "KILL $($this.Id)"; $this.HasExited = $true }
        $live | Add-Member ScriptMethod WaitForExit { return $this.HasExited }
        return $live
    }
    function Stop-Process { throw 'must verify start time' }
    function Read-Host($Prompt) { Write-Host $Prompt; return $wall }
    & (Join-Path $wall 'uninstall_windows.ps1') -InstallDir $wall -NoNotify -Language $(if ($Language) { $Language } else { 'zhCN' }) -DryRun:$Preview -RemoveFiles:$RemoveFiles
} elseif ($Action -eq 'detect') {
    # What Setup reads before it shows its pages, from the location record and the scan task above.
    & (Join-Path $program 'install_windows.ps1') -Detect
} elseif ($Action -eq 'link') {
    if (-not $Link) { $Link = Join-Path $env:DOTBRIDGE_TEST_PROGRAMS 'Dot Bridge.lnk' }
    $shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($Link)
    # Read the AppUserModelID through the Shell's property system, not the installer's writer.
    $item = (New-Object -ComObject Shell.Application).NameSpace((Split-Path -Parent $Link)).ParseName((Split-Path -Leaf $Link))
    @{exe=$shortcut.TargetPath; arguments=$shortcut.Arguments; cwd=$shortcut.WorkingDirectory; icon=$shortcut.IconLocation
      id=$item.ExtendedProperty('System.AppUserModel.ID')} | ConvertTo-Json
} elseif ($Action -eq 'old-links') {
    # Stand in for an installer from before AppUserModelID: refresh both owned links and their record without it.
    . $helper
    function Set-DotBridgeAppId { }
    $paths = Get-DotBridgePaths $wall 'GroupchatSafetyWall'
    Install-DotBridgeLink $paths
    Install-DotBridgeLink $paths -Shortcut
} elseif ($Action -eq 'processes') {
    . $helper
    $paths = Get-DotBridgePaths $wall 'GroupchatSafetyWall'
    function Get-CimInstance {
        $baseExe = $env:DOTBRIDGE_TEST_BASE
        $owned = @{ProcessId=21; ExecutablePath=$paths.Exe; CommandLine='pythonw.exe -I main.py tray'}
        $owned
        @{ProcessId=22; ParentProcessId=21; ExecutablePath=$baseExe; CommandLine='pythonw.exe -I main.py tray'}
        @{ProcessId=23; ExecutablePath=$baseExe; CommandLine=('python.exe -I "{0}" tray' -f $paths.Main)}
        @{ProcessId=24; ExecutablePath=$baseExe; CommandLine='pythonw.exe -I main.py tray'}
        @{ProcessId=25; ExecutablePath=$paths.Exe; CommandLine=('python.exe -I "{0}" ui' -f $paths.Main)}
        @{ProcessId=26; ExecutablePath=$paths.Exe; CommandLine=('python.exe other.py "{0}" tray' -f $paths.Main)}
        @{ProcessId=27; ExecutablePath=$paths.Exe; CommandLine='python.exe -I main.py tray --disable'}
    }
    (Get-DotBridgePythonProcesses $paths tray) | ForEach-Object { $_.ProcessId }
} elseif ($Action -in 'review','owns-review') {
    $reviewRoot = Join-Path $Fixture 'review wall'
    $fixtureMain = Join-Path $reviewRoot 'main.py'
    $fixtureProfile = Join-Path $reviewRoot 'data\webview'
    $exe = Join-Path $reviewRoot 'venv\Scripts\pythonw.exe'
    $fixtureStarts = @{}
    function Get-CimInstance($Class, $Filter) {
        $items = if ($Filter -match 'msedgewebview2') {
            @{ProcessId=44; ParentProcessId=42; CreationDate=3; CommandLine='edge --type=renderer'}
            @{ProcessId=42; ParentProcessId=40; CreationDate=2; CommandLine='edge --type=gpu-process'}
            @{ProcessId=40; ParentProcessId=30; CreationDate=1; CommandLine=('edge --user-data-dir="{0}\EBWebView"' -f $fixtureProfile)}
            @{ProcessId=41; ParentProcessId=30; CreationDate=1; CommandLine=('edge "--user-data-dir={0}"' -f $fixtureProfile)}
            @{ProcessId=45; ParentProcessId=40; CreationDate=2; CommandLine=('edge --user-data-dir="{0}-foreign"' -f $fixtureProfile)}
            @{ProcessId=46; ParentProcessId=1; CreationDate=2; CommandLine=('edge --other="{0}\EBWebView"' -f $fixtureProfile)}
            @{ProcessId=47; ParentProcessId=40; CreationDate=0; CommandLine='edge --type=renderer'}
        } else {
            @{ProcessId=30; Name='pythonw.exe'; ExecutablePath=$exe; CommandLine=('pythonw.exe -I "{0}" ui --stay' -f $fixtureMain)}
            @{ProcessId=31; Name='pythonw.exe'; ExecutablePath=$exe; CommandLine='pythonw.exe main.py ui --client'}
            @{ProcessId=32; Name='python.exe'; ParentProcessId=31; ExecutablePath=$env:DOTBRIDGE_TEST_BASE; CommandLine='python.exe main.py ui --client'}
            @{ProcessId=33; Name='pythonw.exe'; ExecutablePath=$env:DOTBRIDGE_TEST_BASE; CommandLine='pythonw.exe main.py ui --client'}
            @{ProcessId=34; ExecutablePath=$exe; CommandLine=('python.exe -I "{0}" scan' -f $fixtureMain)}
            @{ProcessId=35; ExecutablePath=$exe; CommandLine=('python.exe -I other.py "{0}" ui' -f $fixtureMain)}
            @{ProcessId=36; ExecutablePath=$exe; CommandLine='pythonw.exe main.py ui'}
        }
        foreach ($item in $items) {
            $item.CreationDate = ([datetime]'2026-01-01').AddSeconds([int]$item.CreationDate)
            $fixtureStarts[$item.ProcessId] = $item.CreationDate
            $item
        }
    }
    function Get-Process($Id) {
        $start = $fixtureStarts[$Id]
        if ($Id -eq 36) { $start = $start.AddSeconds(1) }  # PID was reused.
        $live = [pscustomobject]@{Id=$Id; StartTime=$start; HasExited=$false}
        $live | Add-Member ScriptMethod Kill { $this.HasExited = $true }
        $live | Add-Member ScriptMethod WaitForExit { Write-Host $this.Id; return $this.HasExited }
        return $live
    }
    if ($Action -eq 'owns-review') { & $helper -Root $reviewRoot -Operation owns-review -ReviewPid $ReviewPid }
    else { & $helper -Root $reviewRoot -Operation close-review }
} else {
    & $helper -Root $wall -Operation $Action
}
exit $LASTEXITCODE
