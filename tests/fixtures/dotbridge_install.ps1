param([string]$Fixture, [ValidateSet('install','uninstall','enable','disable','link','processes','review','owns-review','quit')][string]$Action,
      [switch]$FileOnly, [switch]$WithTray, [switch]$WithoutTray, [switch]$Preview, [switch]$FailSetting, [int]$ReviewPid,
      [switch]$RemoveFiles, [string]$Language, [string]$UICulture, [switch]$Fresh)
$ErrorActionPreference = 'Stop'
$wall = Join-Path $Fixture 'wall'
$env:DOTBRIDGE_TEST_BASE = Join-Path $Fixture 'base\python.exe'
$env:DOTBRIDGE_TEST_FAIL = [int][bool]$FailSetting
$env:DOTBRIDGE_TEST_PROGRAMS = Join-Path $Fixture 'Programs'
$helper = Join-Path $wall 'swall\tray\startup_windows.ps1'
if (-not ([IO.File]::ReadAllText($helper).Contains('$env:DOTBRIDGE_TEST_PROGRAMS'))) {
    throw 'Test must redirect the Programs folder before running the installer'
}
function Invoke-FixturePython {
    $global:LASTEXITCODE = 0
    if ($args -contains '-c') { return (ConvertTo-Json $env:DOTBRIDGE_TEST_BASE) }
    if ($args -contains (Join-Path $wall 'install_venv.py')) { Write-Host "PROVISION close_review=$env:SAFETY_WALL_CLOSE_REVIEW" }
    if ($args -contains '--remove-api-credentials') { Write-Host "CREDENTIALS $args"; return }
    if ($args -contains '--tray-choice' -or $args -contains '--tray-setting') {
        Write-Host "PREFERENCE $args"
        if ($env:DOTBRIDGE_TEST_FAIL -eq '1' -and $args -contains '--tray-setting') { $global:LASTEXITCODE = 1; return }
        & $env:DOTBRIDGE_TEST_PYTHON @args
        $global:LASTEXITCODE = $LASTEXITCODE
    }
    # Skip provisioning, git configuration, and the post-install network selftest.
}
Set-Alias -Name $env:DOTBRIDGE_TEST_BASE -Value Invoke-FixturePython
Set-Alias -Name (Join-Path $wall 'venv\Scripts\python.exe') -Value Invoke-FixturePython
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
if ($Action -eq 'install') {
    if ($UICulture) {
        # Substitute only the native Windows UI language query.
        $id = [Globalization.CultureInfo]::GetCultureInfo($UICulture).LCID
        Add-Type -Namespace DotBridge -Name WinLanguage -MemberDefinition "public static ushort GetUserDefaultUILanguage() { return $id; }"
    }
    $options = @{}
    if ($Fresh) { $options.InstallDir = Join-Path $Fixture 'fresh' }
    if ($Language) { $options.Language = $Language }
    & (Join-Path $wall 'install_windows.ps1') -Backend codex -Python $env:DOTBRIDGE_TEST_BASE -DryRun:$Preview -NoTask:$FileOnly -Tray:$WithTray -NoTray:$WithoutTray @options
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
    & (Join-Path $wall 'uninstall_windows.ps1') -InstallDir $wall -NoNotify -Language zhCN -DryRun:$Preview -RemoveFiles:$RemoveFiles
} elseif ($Action -eq 'link') {
    $link = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $env:DOTBRIDGE_TEST_PROGRAMS 'Dot Bridge.lnk'))
    @{exe=$link.TargetPath; arguments=$link.Arguments; cwd=$link.WorkingDirectory; icon=$link.IconLocation} | ConvertTo-Json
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
} elseif ($Action -eq 'quit') {
    & $helper -Root $wall -Operation disable -MenuQuit
} else {
    & $helper -Root $wall -Operation $Action
}
exit $LASTEXITCODE
