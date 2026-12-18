function Get-ScheduledTask { [pscustomobject]@{ Principal=@{UserId=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value}
      Actions = @(@{Execute = (Join-Path $env:FIXTURE 'venv\Scripts\pythonw.exe'); WorkingDirectory=$env:FIXTURE; Arguments=('-I "{0}\main.py" scan' -f $env:FIXTURE)}) } }
function Get-CimInstance { Write-Host 'PROCESS-STUB' }
function Unregister-ScheduledTask { throw 'unexpected task removal' }
function Stop-Process { throw 'unexpected process stop' }
function Remove-Item { throw 'unexpected file removal' }
function Invoke-FakePython {
    Write-Host "PY $args"
    Write-Host "PYLANG $env:DOTBRIDGE_LANG"
    $global:LASTEXITCODE = if ($args -contains 'pass') { [int]$env:PROBE }
                           elseif ($args -contains '--unmerge-settings') { [int]$env:CLEANUP }
                           else { 0 }
}
Set-Alias -Name (Join-Path $env:FIXTURE 'venv\Scripts\python.exe') -Value Invoke-FakePython
if ($env:UICULTURE) {
    # Substitute only the native Windows UI language query.
    $id = [Globalization.CultureInfo]::GetCultureInfo($env:UICULTURE).LCID
    Add-Type -Namespace DotBridge -Name WinLanguage -MemberDefinition "public static ushort GetUserDefaultUILanguage() { return $id; }"
}
$options = @{ $env:MODE = $true; RemoveFiles = ($env:REMOVE -eq '1') }
if ($env:LANGUAGE_ARG) { $options.Language = $env:LANGUAGE_ARG }
& $env:SCRIPT -InstallDir $env:FIXTURE -DryRun @options
exit $LASTEXITCODE
