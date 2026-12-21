$ErrorActionPreference = 'Stop'
function Get-ScheduledTask {
    if ($env:TASK_OWNER -eq 'none') { return }
    $base = $env:FIXTURE
    if ($env:TASK_OWNER -eq 'other') { $base = Join-Path $base 'other' }
    [pscustomobject]@{ Principal=@{UserId=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value}
      Actions = @(@{Execute = (Join-Path $base 'venv\Scripts\pythonw.exe'); WorkingDirectory=$base; Arguments=('-I "{0}\main.py" scan' -f $base)}) }
}
function Get-Item([string]$LiteralPath, [switch]$Force) {
    $item = Microsoft.PowerShell.Management\Get-Item @PSBoundParameters
    if ($env:LINK_MARKER -eq '1' -and $item.Name -eq '.safety-wall-install') {
        return [pscustomobject]@{ Attributes = [IO.FileAttributes]::ReparsePoint }
    }
    $item
}
function Get-CimInstance { Write-Host 'PROCESS-STUB' }
function Unregister-ScheduledTask { Write-Host 'UNREGISTER-STUB' }
function Stop-Process { throw 'unexpected process stop' }
function Wait-Process { throw 'unexpected process wait' }
function Remove-Item { Write-Host 'REMOVE-STUB'; throw 'unexpected file removal' }
function Invoke-FakePython {
    Write-Host "PY $args"
    $global:LASTEXITCODE = if ($args -contains 'pass') { [int]$env:PROBE }
                           elseif ($args -contains '--unmerge-settings') { [int]$env:CLEANUP }
                           elseif ($args -contains 'farewell') { [int]$env:FAREWELL }
                           else { throw "unexpected Python arguments: $args" }
}
$python = Join-Path $env:FIXTURE 'venv\Scripts\python.exe'
Set-Alias -Name $python -Value Invoke-FakePython
foreach ($name in 'Get-ScheduledTask','Get-Item','Get-CimInstance','Unregister-ScheduledTask','Stop-Process','Wait-Process','Remove-Item','Invoke-FakePython') {
    if ((Get-Command $name).CommandType -ne 'Function') { throw "missing function stub: $name" }
}
if ((Get-Alias $python).Definition -ne 'Invoke-FakePython') { throw 'missing Python alias' }
$options = @{ $env:MODE = $true; RemoveFiles = ($env:REMOVE -eq '1'); DryRun = ($env:PREVIEW -eq '1') }
function Read-Host { return $env:FIXTURE }
function Get-ItemProperty {}
$source = [IO.File]::ReadAllText($env:SCRIPT).Replace('    # 要不要删除本机全部文件。','    $interactive = [bool]$RemoveFiles').Replace('$PSScriptRoot', '(Split-Path -Parent $env:SCRIPT)')
& ([scriptblock]::Create($source)) -InstallDir $env:FIXTURE @options
exit $LASTEXITCODE
