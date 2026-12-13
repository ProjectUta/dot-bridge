param([string]$Script, [string]$Base, [string]$Result, [int]$CodePage = 0)
# Calls Get-SafetyWallPython from install_windows.ps1 (parsed, not run) with -Python $Base. The real
# interpreter runs the installer's probe and reports $Base as its base executable. Like the installer, read
# native output as UTF-8 when ours is redirected (as when an assistant runs it); -CodePage instead stands for
# a console whose OEM code page is that one.
$ErrorActionPreference = 'Stop'
if ($CodePage) { [Console]::OutputEncoding = [System.Text.Encoding]::GetEncoding($CodePage) }
elseif ([Console]::IsOutputRedirected) { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false }
$tokens = $null
$errors = $null
$tree = [System.Management.Automation.Language.Parser]::ParseFile($Script, [ref]$tokens, [ref]$errors)
$function = $tree.Find({ param($node) $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
                        $node.Name -eq 'Get-SafetyWallPython' }, $true)
. ([ScriptBlock]::Create($function.Extent.Text))
function Invoke-ProbePython {
    $arguments = @($args)
    $index = [Array]::IndexOf($arguments, '-c')
    if ($env:DOTBRIDGE_TEST_PROBE_OUTPUT) {
        # Stand in for a misbehaving launcher: answer with exactly this text and exit 0.
        & $env:DOTBRIDGE_TEST_PYTHON -I -S -c "import os; print(os.environ['DOTBRIDGE_TEST_PROBE_OUTPUT'])"
        return
    }
    $arguments[$index + 1] = "import os, sys`nsys._base_executable = os.environ['DOTBRIDGE_TEST_BASE']`n" + $arguments[$index + 1]
    & $env:DOTBRIDGE_TEST_PYTHON @arguments
}
Set-Alias -Name $Base -Value Invoke-ProbePython
$env:DOTBRIDGE_TEST_BASE = $Base
$Python = $Base
[IO.File]::WriteAllText($Result, (Get-SafetyWallPython), (New-Object System.Text.UTF8Encoding $false))
