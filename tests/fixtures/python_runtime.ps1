# Dot-sourced in place of the tray integration in a temporary extracted release.
# Windows rewrites the WOW64 variables at process creation. Set them in the child.
$env:PROCESSOR_ARCHITECTURE = $env:TEST_ARCH
$env:PROCESSOR_ARCHITEW6432 = $env:TEST_NATIVE
function Enter-DotBridgeChange { }
function Get-DotBridgeTask {}
function New-Item {}
function Set-ItemProperty {}
function Get-ItemProperty($LiteralPath, $Name) {
    switch ($LiteralPath) {
        'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion' {
            return @{CurrentBuildNumber=$env:TEST_BUILD}
        }
        'HKLM:\SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full' {
            if ($env:TEST_LOSE_NET -and $global:provisioned) { return }
            if ($Name -eq 'Release') { return @{Release=$env:TEST_NET} }
        }
        "$env:TEST_EDGE_ROOT\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}" {
            if ($Name -eq 'pv') { return @{pv=$env:TEST_EDGE} }
        }
    }
}

function Invoke-Cancel {
    Write-Host 'CANCEL'
    return $false
}
Set-Alias -Name Confirm-DotBridgePython -Value Invoke-Cancel

function Invoke-FakeCurl {
    $archive = $args[[Array]::IndexOf($args, '--output') + 1]
    Assert-FixturePrivate (Split-Path -Parent $archive)
    Write-Host "FETCH $($args[-1])"
    if ($args[[Array]::IndexOf($args, '--speed-limit') + 1] -ne 1024 -or
        $args[[Array]::IndexOf($args, '--speed-time') + 1] -ne 60 -or
        $args[[Array]::IndexOf($args, '--max-filesize') + 1] -ne $Asset.size_bytes) { throw 'missing limits' }
    if ($args -notcontains '--proto' -or $args -notcontains '--proto-redir' -or
        @($args -eq '=https').Count -ne 2) { throw 'HTTPS required' }
    [IO.File]::Copy($env:TEST_ARCHIVE, $archive)
    $staged = Join-Path (Split-Path -Parent $archive) 'python\python.exe'
    $global:stagedExe = $staged
    Set-Alias -Scope Global -Name $staged -Value Invoke-StagedInterpreter
    $global:LASTEXITCODE = [int]$env:TEST_CURL_EXIT
}
Set-Alias -Name (Join-Path $env:SystemRoot 'System32\curl.exe') -Value Invoke-FakeCurl

function Invoke-FixtureInterpreter($exePath) {
    $global:LASTEXITCODE = 0
    if ($exePath -eq $env:TEST_SYSTEM) {
        Write-Host 'SYSTEM'
        if ($args -contains '-c') { return (ConvertTo-Json $env:TEST_SYSTEM) }
    } elseif ($args -contains '-c') {
        Write-Host "PROBE $exePath"
        if ($args -notcontains '-I') { throw 'not isolated' }
        # Run the real import/version probe on the test interpreter with simulated PBS identity.
        $probe = $args[[Array]::IndexOf($args, '-c') + 1]
        if ($probe -notmatch 'import venv, ensurepip, ssl') { throw 'missing imports' }
        $setup = @'
import sys, sysconfig, os
sys.version = os.environ['TEST_VERSION']
sys.prefix = sys.base_prefix  # Simulate a standalone PBS even when tests run inside a venv.
sys._base_executable = sys.argv[2]
sysconfig.get_platform = lambda: os.environ['TEST_PLATFORM']
'@
        & $env:TEST_PYTHON -I -B -c ($setup + "`n" + $probe) $args[-2] $args[-1]
        $global:LASTEXITCODE = $LASTEXITCODE
    } else {
        if ($args -contains '--transaction') {
            Assert-FixturePrivate $args[[Array]::IndexOf($args, '--transaction') + 1]
        }
        Write-Host "RUN $exePath $args"
        $global:provisioned = $true
        $global:LASTEXITCODE = [int]$env:TEST_SNAPSHOT_EXIT
    }
}
function Invoke-StagedInterpreter { Invoke-FixtureInterpreter $global:stagedExe @args }
function Invoke-SystemInterpreter { Invoke-FixtureInterpreter $env:TEST_SYSTEM @args }
function Invoke-PrivateInterpreter { Invoke-FixtureInterpreter $env:TEST_PRIVATE @args }
Set-Alias -Name $env:TEST_SYSTEM -Value Invoke-SystemInterpreter
Set-Alias -Name $env:TEST_PRIVATE -Value Invoke-PrivateInterpreter

function Assert-FixturePrivate($Directory) {
    $acl = Get-Acl -LiteralPath $Directory
    $rules = $acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier])
    $expected = @([Security.Principal.WindowsIdentity]::GetCurrent().User.Value, 'S-1-5-18', 'S-1-5-32-544')
    if (!$acl.AreAccessRulesProtected -or $rules.Count -ne 3) { throw 'unprotected directory' }
    foreach ($rule in $rules) {
        if ($rule.IdentityReference.Value -notin $expected -or $rule.AccessControlType -ne 'Allow' -or
            $rule.FileSystemRights -ne 'FullControl' -or $rule.InheritanceFlags -ne 'ContainerInherit,ObjectInherit') {
            throw 'unexpected directory permissions'
        }
    }
    Write-Host "PRIVATE $Directory"
}

if ($env:TEST_SWAP) {
    function Invoke-SwapAtTar {
        $file = $args[1]
        try {
            [IO.File]::Move($file, "$file.old")
            throw 'archive was replaceable'
        } catch [IO.IOException] { Write-Host 'SWAP BLOCKED' }
        try {
            [IO.File]::WriteAllText($file, 'changed')
            throw 'archive was writable'
        } catch [IO.IOException] { Write-Host 'WRITE BLOCKED' }
        $global:LASTEXITCODE = 1
    }
    Set-Alias -Name (Join-Path $env:SystemRoot 'System32\tar.exe') -Value Invoke-SwapAtTar
}
