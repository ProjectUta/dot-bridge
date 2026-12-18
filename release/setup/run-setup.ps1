# Executed in Inno's private temporary directory. Keep package output out of
# the result file so it cannot be confused with detection or error metadata.
param(
    [switch]$Detect,
    [string]$InstallDir,
    [string]$Backend,
    [switch]$Tray,
    [switch]$NoTray,
    [switch]$DesktopShortcut,
    [switch]$NoDesktopShortcut,
    [switch]$PendingChoice,
    [switch]$AllowDowngrade,
    # Setup's language (zhCN, en or ja). install_windows.ps1 speaks it and saves it for a new installation.
    [string]$Language,
    [Parameter(Mandatory=$true)][string]$LogFile
)

$ErrorActionPreference = 'Stop'
$reply = Join-Path $PSScriptRoot 'result.txt'
$payload = Join-Path $PSScriptRoot 'payload'
$utf8 = [Text.Encoding]::UTF8
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
try {
    # Fail before changing the installation if the diagnostics file is inaccessible.
    [IO.File]::AppendAllText($LogFile, "", $utf8)
    if ($Detect -and !(Test-Path -LiteralPath $payload)) {
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $stage = Join-Path $PSScriptRoot ([guid]::NewGuid().ToString('N'))
        [IO.Compression.ZipFile]::ExtractToDirectory((Join-Path $PSScriptRoot 'release.zip'), $stage)
        [IO.Directory]::Move($stage, $payload)
    }
    $start = [Diagnostics.ProcessStartInfo]::new()
    # The EXE never silently inherits a developer override.
    $start.EnvironmentVariables.Remove('SAFETY_WALL_PYTHON')
    $start.FileName = Join-Path $PSHOME 'powershell.exe'
    $start.WorkingDirectory = $payload
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardOutput = $start.RedirectStandardError = $true
    $start.StandardOutputEncoding = $start.StandardErrorEncoding = $utf8
    $start.Arguments = '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File ".\install_windows.ps1"'
    if ($Language) {
        if ($Language -notmatch '^[A-Za-z]+$') { throw 'Invalid installer arguments' }
        $start.Arguments += ' -Language ' + $Language
    }
    if ($Detect) {
        $start.Arguments += ' -Detect'
    } else {
        if ($InstallDir.Contains('"') -or ($Backend -and $Backend -notmatch '^[a-z-]+$') -or $Tray -eq $NoTray -or
                $DesktopShortcut -eq $NoDesktopShortcut) {
            throw 'Invalid installer arguments'
        }
        $start.Arguments += ' -InstallDir "' + $InstallDir.TrimEnd('\') + '" -InstallPython'
        if ($Backend) {
            $start.Arguments += ' -Backend ' + $Backend
            if ($PendingChoice) { $start.Arguments += ' -PendingChoice' }
        }
        if ($AllowDowngrade) { $start.Arguments += ' -AllowDowngrade' }
        if ($Tray) { $start.Arguments += ' -Tray' } else { $start.Arguments += ' -NoTray' }
        if ($DesktopShortcut) { $start.Arguments += ' -DesktopShortcut' } else { $start.Arguments += ' -NoDesktopShortcut' }
    }
    $env:PYTHONIOENCODING = 'utf-8'
    $child = [Diagnostics.Process]::Start($start)
    $err = $child.StandardError.ReadToEndAsync()
    $out = [Text.StringBuilder]::new()
    while ($null -ne ($line = $child.StandardOutput.ReadLine())) {
        [void]$out.AppendLine($line)
        if ($line.StartsWith('PHASE ')) { [Console]::WriteLine($line) }
    }
    $child.WaitForExit()
    $output = $out.ToString()
    $errors = $err.Result
    try {
        [IO.File]::AppendAllText($LogFile, "$output`r`n$errors`r`n", $utf8)
    } catch {
        # The child owns the transaction. A late log failure cannot undo a successful install.
        [Console]::Error.WriteLine($_.Exception.Message)
    }
    if ($child.ExitCode -ne 0) {
        $reason = $errors.Trim()
        if (!$reason) { $reason = $output.Trim() }
        # install_windows.ps1 exits with 3 when its self-test fails, in any language: show what the self-test printed.
        if ($child.ExitCode -eq 3) {
            $reason = (($output -split '\r?\n' | Select-Object -Last 12) -join "`r`n") + "`r`n" + $reason
        }
        throw "[$($child.ExitCode)] $reason"
    }
    if ($Detect) {
        $info = $output | ConvertFrom-Json
        if ($info.installed -isnot [bool] -or $info.tray -isnot [bool] -or $info.desktop_shortcut -isnot [bool]) {
            throw 'Invalid -Detect result'
        }
        $backendId = if ($info.installed) { [string]$info.backend } else { 'none' }
        $runtime = ''
        $pin = Join-Path $payload 'swall\runtime_manifest.json'
        if (Test-Path -LiteralPath $pin) {
            $python = (Get-Content -Raw -Encoding UTF8 -LiteralPath $pin | ConvertFrom-Json).python
            $runtime = "Python $($python.version) x64, $($python.artifacts.'windows-x86_64'.size_mb) MB, github.com/astral-sh/python-build-standalone"
        }
        $versionFile = Join-Path $payload 'swall\VERSION'
        $downgrade = ''
        if ($info.version -and (Test-Path -LiteralPath $versionFile)) {
            $next = [IO.File]::ReadAllText($versionFile).Trim()
            if ([version]($info.version -split '[-+]')[0] -gt [version]($next -split '[-+]')[0]) { $downgrade = "$($info.version) -> $next" }
        }
        [IO.File]::WriteAllLines($reply, [string[]]@([int]$info.installed, $info.dir, $backendId,
                              [int]$info.tray, $errors.Trim().Replace("`r", '').Replace("`n", ' '),
                              $runtime, [int]$info.pending, $downgrade, [int]$info.desktop_shortcut), $utf8)
    }
} catch {
    $reason = $_.Exception.Message
    [IO.File]::WriteAllText($reply, $reason, $utf8)
    [IO.File]::AppendAllText($LogFile, "$_`r`n", $utf8)
    exit 1
}
