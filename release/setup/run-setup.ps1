# Developer checkout only. The Windows Setup extracts the bundled payload directly.
param([Parameter(Mandatory)][string]$Python, [Parameter(Mandatory)][string]$InstallDir)
& (Join-Path $PSScriptRoot '..\..\install_windows.ps1') -Python $Python -InstallDir $InstallDir
exit $LASTEXITCODE
