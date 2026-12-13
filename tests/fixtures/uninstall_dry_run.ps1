function Get-ScheduledTask { [pscustomobject]@{ Principal=@{UserId=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value}
      Actions = @(@{Execute = (Join-Path $env:FIXTURE 'venv\Scripts\pythonw.exe'); WorkingDirectory=$env:FIXTURE; Arguments=('-I "{0}\main.py" scan' -f $env:FIXTURE)}) } }
function Get-CimInstance { Write-Host 'PROCESS-STUB' }
function Unregister-ScheduledTask { throw 'unexpected task removal' }
function Stop-Process { throw 'unexpected process stop' }
function Remove-Item { throw 'unexpected file removal' }
function Invoke-FakePython {
    Write-Host "PY $args"
    $global:LASTEXITCODE = if ($args -contains 'pass') { [int]$env:PROBE }
                           elseif ($args -contains '--unmerge-settings') { [int]$env:CLEANUP }
                           else { 0 }
}
Set-Alias -Name (Join-Path $env:FIXTURE 'venv\Scripts\python.exe') -Value Invoke-FakePython
$options = @{ $env:MODE = $true; RemoveFiles = ($env:REMOVE -eq '1') }
& $env:SCRIPT -InstallDir $env:FIXTURE -DryRun @options
exit $LASTEXITCODE
