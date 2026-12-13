param(
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA 'GroupchatSafetyWall'),
    [string]$Commit = 'HEAD',
    [switch]$DryRun,
    [switch]$Detect,
    [switch]$OpenWizard,
    [switch]$NoTask,
    [switch]$Tray,
    [switch]$NoTray,
    [ValidateSet('claude', 'codex', 'agy', 'none', 'api-openai', 'api-anthropic', 'api-gemini')]
    [string]$Backend,
    [string]$Me,
    [switch]$InstallPython,
    # 开发用解释器（完整路径或命令名）。新安装默认只用 Dot Bridge 私有 Python。
    [string]$Python = $env:SAFETY_WALL_PYTHON
)

$ErrorActionPreference = 'Stop'
# 同卸载脚本：输出被管道接走时（例如 AI 代跑），非中文代码页会把中文变成乱码；临时改用 UTF-8，结束时（含 exit、报错）还原。
$consoleEncoding = [Console]::OutputEncoding
if ([Console]::IsOutputRedirected) { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false }
function Exit-Install([int]$Code) {
    [Console]::OutputEncoding = $consoleEncoding
    exit $Code
}
trap {
    # 未捕获的错误要等脚本结束、编码还原之后才打印，会变乱码；在这里先用 UTF-8 打印。
    [Console]::Error.WriteLine("安装没有完成：$($_.Exception.Message)（install_windows.ps1 第 $($_.InvocationInfo.ScriptLineNumber) 行）")
    Exit-Install 1
}
function Read-SafetyWallBackend {
    $choice = Read-Host '选择你使用的 AI 助手：1) Claude  2) Codex  3) Antigravity (agy)  4) 先跳过（不做 AI 分析，本地检查照常运行）'
    switch ($choice) {
        '1' { 'claude' }
        '2' { 'codex' }
        '3' { 'agy' }
        '4' { 'none' }
        default { throw '无效选择，请输入 1、2、3 或 4。' }
    }
}
$taskName = 'GroupchatSafetyWall'
if (-not $NoTask -and $Tray -and $NoTray) { throw '-Tray 和 -NoTray 只能选一个。' }
. (Join-Path $PSScriptRoot 'swall\tray\startup_windows.ps1')

function Get-SafetyWallPython {
    # 开发用显式指定，或旧 venv 记下的解释器。探测只输出 ASCII JSON，避免代码页损坏路径。
    $command = Get-Command -Name $Python -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $command) { throw "找不到指定的解释器：$Python" }
    $probe = @'
import json
import sys
from pathlib import Path
if not (3, 11) <= sys.version_info[:2] <= (3, 14):
    sys.exit(1)
print(json.dumps(str(Path(sys._base_executable).resolve())))
'@
    $lines = @(& $command.Source -I -S -B -c $probe)
    if ($LASTEXITCODE -eq 0 -and $lines.Count -eq 1 -and $lines[0] -match '^"') {
        $path = ConvertFrom-Json $lines[0]
        if ($path -is [string] -and $path -and (Test-Path -LiteralPath $path -PathType Leaf)) {
            $windowPath = Join-Path (Split-Path -Parent $path) 'pythonw.exe'
            if (Test-Path -LiteralPath $windowPath -PathType Leaf) { return $path }
        }
    }
    throw "需要带 pythonw.exe 的 Python 3.11 至 3.14：$Python"
}

function Get-DotBridgeArchitectureNote([string]$Architecture, [int]$Build) {
    if ($Architecture -in 'AMD64','x86_64') { return '' }
    if ($Architecture -eq 'ARM64') {
        if ($Build -lt 22000) { throw 'Windows 10 ARM64 不支持 Dot Bridge 所需的 x64 仿真，请升级到 Windows 11。' }
        return 'Windows 11 ARM64 将通过仿真运行 x64 Python。'
    }
    throw "Dot Bridge 需要 x64 Windows 或 Windows 11 ARM64，检测到 $Architecture。"
}

function Get-DotBridgeMissingComponents {
    $net = Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full' -Name Release -ErrorAction SilentlyContinue
    if ([int]$net.Release -lt 528040) {
        '.NET Framework 4.8 或更高版本 https://dotnet.microsoft.com/download/dotnet-framework/net48'
    }
    # EdgeUpdate 的计算机级记录在 32 位视图，用户级记录在 HKCU。
    $machine = if ([Environment]::Is64BitProcess) { 'HKLM:\SOFTWARE\WOW6432Node' } else { 'HKLM:\SOFTWARE' }
    foreach ($root in $machine, 'HKCU:\SOFTWARE') {
        $key = "$root\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
        $edge = Get-ItemProperty -LiteralPath $key -Name pv -ErrorAction SilentlyContinue
        $version = $edge.pv -as [version]
        if ($version -and $version.Major -gt 0) { return }
    }
    'Microsoft Edge WebView2 Runtime https://developer.microsoft.com/microsoft-edge/webview2/#download-section'
}

function Assert-DotBridgeDesktopRuntime([bool]$Interactive) {
    while ($true) {
        $missing = @(Get-DotBridgeMissingComponents)
        if (-not $missing) { return }
        $message = "请从微软官网下载并安装以下组件：`n$($missing -join "`n")`n完成后请重试以重新检测。"
        if ($Interactive) {
            Add-Type -AssemblyName System.Windows.Forms
            if ([Windows.Forms.MessageBox]::Show($message, 'Dot Bridge', 'RetryCancel', 'Warning') -eq 'Retry') { continue }
        }
        throw $message
    }
}

function Assert-DotBridgePlainPath([string]$Path, [bool]$Directory) {
    $item = Get-Item -LiteralPath $Path -Force
    if ($item.PSIsContainer -ne $Directory -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "安装目录内不接受链接或类型不符的路径：$Path"
    }
}

function Test-DotBridgeInstallMarker([string]$Root) {
    $path = Join-Path $Root '.safety-wall-install'
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { return $false }
    Assert-DotBridgePlainPath $path $false
    return [IO.File]::ReadAllText($path).Replace("`r`n","`n") -eq "GroupchatSafetyWall install`n$Root`n"
}

function Get-DotBridgeLegacyBase([string]$Root) {
    # 仅从已有安装的 pyvenv.cfg 读取绝对路径。不要启动尚未检查的 venv 或旧私有包。
    $cfg = Join-Path $Root 'venv\pyvenv.cfg'
    if (-not (Test-Path -LiteralPath $cfg -PathType Leaf)) { return }
    Assert-DotBridgePlainPath (Join-Path $Root 'venv') $true
    Assert-DotBridgePlainPath $cfg $false
    $homePath = $exe = $null
    foreach ($line in Get-Content -LiteralPath $cfg -Encoding UTF8) {
        if ($line -match '^home\s*=\s*(.+)$') { $homePath = $Matches[1].Trim() }
        if ($line -match '^executable\s*=\s*(.+)$') { $exe = $Matches[1].Trim() }
    }
    if ($homePath) { $exe = [IO.Path]::Combine($homePath, 'python.exe') }
    if ($exe -notmatch '^[a-z]:[\\/].*[\\/]python(?:3(?:\.\d+)?)?\.exe$') { return }
    $exe = [IO.Path]::GetFullPath($exe)
    if ($exe.StartsWith($Root.TrimEnd('\') + '\', [StringComparison]::OrdinalIgnoreCase)) { return }
    return $exe
}

function Get-DotBridgePythonPin {
    $pin = (Get-Content -LiteralPath (Join-Path $PSScriptRoot 'swall\runtime_manifest.json') -Raw -Encoding UTF8 | ConvertFrom-Json).python
    $asset = $pin.artifacts.'windows-x86_64'
    $name = "cpython-$($pin.version)+$($pin.build)-x86_64-pc-windows-msvc"
    $url = "https://github.com/astral-sh/python-build-standalone/releases/download/$($pin.build)/$($name.Replace('+','%2B'))-install_only.tar.gz"
    if ($pin.version -notmatch '^\d+\.\d+\.\d+$' -or $pin.build -notmatch '^\d{8}$' -or
        $asset.archive -cne "$name-install_only.tar.gz" -or $asset.url -cne $url -or $asset.sha256 -notmatch '^[a-f0-9]{64}$') {
        throw 'runtime_manifest.json 中的 Windows Python 归档信息有误。'
    }
    return [pscustomobject]@{ Name=$name; Version=$pin.version; Asset=$asset }
}

function Confirm-DotBridgePython($Pin, [string]$Note) {
    Add-Type -AssemblyName System.Windows.Forms
    $message = "将从 github.com/astral-sh/python-build-standalone 下载 Python $($Pin.Version)（x64，约 $($Pin.Asset.size_mb) MB），放进 Dot Bridge 安装目录，不改 PATH、不写注册表。`n$Note`n继续安装吗？"
    return [Windows.Forms.MessageBox]::Show($message, 'Dot Bridge', 'OKCancel', 'Question') -eq 'OK'
}

function Save-DotBridgePythonArchive($Asset, [string]$Archive) {
    $curl = Join-Path $env:SystemRoot 'System32\curl.exe'
    Write-Host "下载 $($Asset.archive)（约 $($Asset.size_mb) MB）"
    & $curl -q --proto '=https' --proto-redir '=https' --tlsv1.2 --fail --location --progress-bar --connect-timeout 20 --output $Archive $Asset.url
    if ($LASTEXITCODE -ne 0) { throw '下载 Python 失败，请检查网络后重试。' }
}

function Assert-DotBridgePythonPackage([string]$Folder, $Pin, [switch]$Staged) {
    Assert-DotBridgePlainPath $Folder $true
    $receipt = Join-Path $Folder '.pbs-sha256'
    $hashes = @($Pin.Asset.sha256)
    foreach ($file in 'python.exe','pythonw.exe') {
        $path = Join-Path $Folder $file
        Assert-DotBridgePlainPath $path $false
        $hashes += (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash
    }
    if (-not $Staged) {
        Assert-DotBridgePlainPath $receipt $false
        if ([IO.File]::ReadAllText($receipt) -ne ($hashes -join "`n")) { throw "私有 Python 校验不符：$Folder" }
    }
    $probe = @'
import os, sys, sysconfig
import venv, ensurepip, ssl
if (sys.implementation.name != 'cpython' or sys.version.split()[0] != sys.argv[1]
        or sysconfig.get_platform() != 'win-amd64' or sys.prefix != sys.base_prefix
        or not os.path.samefile(sys._base_executable, sys.argv[2])):
    sys.exit(1)
'@
    $exe = Join-Path $Folder 'python.exe'
    & $exe -I -B -c $probe $Pin.Version $exe
    if ($LASTEXITCODE -ne 0) { throw "私有 Python 版本、架构或模块检查失败：$Folder" }
    if ($Staged) { [IO.File]::WriteAllText($receipt, ($hashes -join "`n")) }
}

function Install-DotBridgePython($Pin, [string]$Root, [string]$Target, $Changes) {
    $parent = if ($DryRun) { [IO.Path]::GetTempPath() } else { $Root }
    $stage = Join-Path $parent ('.install-staging-' + [Guid]::NewGuid().ToString('N'))
    if (-not $DryRun -and -not [IO.Directory]::Exists($Root)) {
        [IO.Directory]::CreateDirectory($Root) | Out-Null
        $Changes.Root = $Root
    }
    try {
        [IO.Directory]::CreateDirectory($stage) | Out-Null
        $archive = Join-Path $stage 'python.tar.gz'
        Save-DotBridgePythonArchive $Pin.Asset $archive
        Write-Host '核对 Python 归档的 SHA-256…'
        if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $Pin.Asset.sha256) {
            throw 'Python 归档 SHA-256 校验不符，已拒绝安装。'
        }
        if ($DryRun) {
            Write-Host 'Python 归档校验通过，干跑不解压、不安装。'
            return
        }
        Write-Host '解压并检查私有 Python…'
        $tar = Join-Path $env:SystemRoot 'System32\tar.exe'
        & $tar -xzf $archive -C $stage
        if ($LASTEXITCODE -ne 0) { throw '解压 Python 失败。' }
        $folder = Join-Path $stage 'python'
        Assert-DotBridgePythonPackage $folder $Pin -Staged
        $runtime = Split-Path -Parent $Target
        if (-not (Test-Path -LiteralPath $runtime)) {
            [IO.Directory]::CreateDirectory($runtime) | Out-Null
            $Changes.Runtime = $runtime
        }
        Assert-DotBridgePlainPath $runtime $true
        [IO.Directory]::Move($folder, $Target)
        $Changes.Package = $Target
        Assert-DotBridgePythonPackage $Target $Pin
        return Join-Path $Target 'python.exe'
    } finally {
        if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Force -Recurse }
    }
}

function Resolve-DotBridgePython([string]$Root, [bool]$Interactive, [string]$Note, $Changes) {
    if ($Python) { return Get-SafetyWallPython }

    $existing = (Test-Path -LiteralPath (Join-Path $Root 'installed_commit.txt') -PathType Leaf) -and
                (Test-Path -LiteralPath (Join-Path $Root 'main.py') -PathType Leaf)
    $runtime = Join-Path $Root 'runtime'
    if (Test-Path -LiteralPath $Root) {
        Assert-DotBridgePlainPath $Root $true
        # Python 尚未就绪，写入前先核对归属。快照安装器还会按实际发行文件再次核对。
        $marked = $existing -and (Test-DotBridgeInstallMarker $Root)
        if (-not $marked) {
            $allowed = @('config.json','data','empty-hooks','venv','.install.lock')
            if ($existing) {
                $allowed += @('installed_commit.txt','.safety-wall-install','main.py','swall','bridge-template',
                    'config.example.json','README.md','LICENSE','NOTICE','install_windows.ps1','uninstall_windows.ps1',
                    'install_mac.sh','uninstall_mac.sh','install_snapshot.py','install_venv.py','requirements-ui.txt',
                    'requirements-ui-build.txt','docs','SPEC.md')
            }
            foreach ($item in Get-ChildItem -LiteralPath $Root -Force) {
                if ($item.Name -notin $allowed -and -not ($item.PSIsContainer -and $item.Name -like '.install-staging-*')) {
                    throw "无法确认安装目录归属，请核对 $($item.FullName)。"
                }
            }
        }
        if ($existing) {
            $Python = Get-DotBridgeLegacyBase $Root
            if ($Python) { return Get-SafetyWallPython }
        }
        if (Test-Path -LiteralPath $runtime) { Assert-DotBridgePlainPath $runtime $true }
    }

    $pin = Get-DotBridgePythonPin
    $target = Join-Path $runtime $pin.Name
    if (Test-Path -LiteralPath $target) {
        Assert-DotBridgePythonPackage $target $pin
        return Join-Path $target 'python.exe'
    }
    if ($Interactive) {
        if (-not (Confirm-DotBridgePython $pin $Note)) { throw '已取消安装 Python。' }
    } elseif (-not $InstallPython) {
        throw '缺少 Dot Bridge 私有 Python，请加 -InstallPython 允许下载，或用 -Python 指定开发用解释器。'
    }
    return Install-DotBridgePython $pin $Root $target $Changes
}

$locationKey = 'HKCU:\Software\ProjectUta\DotBridge'

function Get-DotBridgeInstallation {
    $task = Get-ScheduledTask -TaskName $taskName -TaskPath '\' -ErrorAction SilentlyContinue
    $registered = (Get-ItemProperty -LiteralPath $locationKey -Name InstallDir -ErrorAction SilentlyContinue).InstallDir
    $taskDir = $null
    foreach ($action in $task.Actions) {
        if ($action.Arguments -match '^\s*(?:-I\s+)?"([^"]+\\main\.py)"\s+scan\s*$') {
            $taskDir = [IO.Path]::GetDirectoryName($Matches[1])
            break
        }
    }
    foreach ($candidate in $taskDir, $registered) {
        if ($candidate -isnot [string] -or $candidate -notmatch '^[A-Z]:\\' -or
            -not (Test-Path -LiteralPath $candidate -PathType Container)) { continue }
        $dir = [IO.Path]::GetFullPath($candidate).TrimEnd('\')
        Assert-DotBridgePlainPath $dir $true
        if (-not (Test-DotBridgeInstallMarker $dir)) { continue }
        if ($taskDir -and $registered -and $taskDir -ne $registered) {
            [Console]::Error.WriteLine("计划任务与安装记录不一致，使用已验证的目录 $dir。")
        }
        return $dir
    }
}

function Read-DotBridgeMetadata([string]$File) {
    if (Test-Path -LiteralPath $File -PathType Leaf) {
        Assert-DotBridgePlainPath $File $false
        try { return [IO.File]::ReadAllText($File) | ConvertFrom-Json } catch { return $null }
    }
}

function Write-DotBridgeDetection([string]$Directory) {
    $info = [ordered]@{installed=[bool]$Directory; dir=$Directory; commit=''; backend=''; tray=$false}
    if ($Directory) {
        $sha = Join-Path $Directory 'installed_commit.txt'
        if (Test-Path -LiteralPath $sha -PathType Leaf) {
            Assert-DotBridgePlainPath $sha $false
            $info.commit = [IO.File]::ReadAllText($sha).Trim()
        }
        $settings = $null
        $data = Join-Path $Directory 'data'
        if (Test-Path -LiteralPath $data) {
            Assert-DotBridgePlainPath $data $true
            $settings = Read-DotBridgeMetadata (Join-Path $data 'settings.json')
        }
        $info.tray = $settings.tray_enabled -is [bool] -and $settings.tray_enabled
        $config = Read-DotBridgeMetadata (Join-Path $Directory 'config.json')
        foreach ($value in $settings.ai_backend, $config.ai_backend) {
            if ($value -is [string] -and $value -cin 'claude','codex','agy','none','api-openai','api-anthropic','api-gemini') {
                $info.backend = $value
                break
            }
        }
    }
    $info | ConvertTo-Json -Compress
}

if ($Detect) {
    Write-DotBridgeDetection (Get-DotBridgeInstallation)
    Exit-Install 0
}

$helper = Join-Path $PSScriptRoot 'install_snapshot.py'
if ($PSBoundParameters.ContainsKey('Me')) { Write-Warning '已忽略 -Me，请在添加群组时指定身份。' }
$interactive = -not ($DryRun -or $NoTask -or $MyInvocation.ExpectingInput -or [Console]::IsInputRedirected -or
                      -not [Environment]::UserInteractive -or [Environment]::GetCommandLineArgs() -contains '-NonInteractive')
$lock = if (-not $DryRun) { Enter-DotBridgeChange }
$changes = @{}
try {
$existingDir = Get-DotBridgeInstallation
$sourceDir = (Resolve-Path -LiteralPath $PSScriptRoot).ProviderPath
$deployed = (Test-Path -LiteralPath (Join-Path $sourceDir 'installed_commit.txt') -PathType Leaf) -and
            (Test-DotBridgeInstallMarker $sourceDir)
if (-not $PSBoundParameters.ContainsKey('InstallDir')) {
    if ($existingDir -or $deployed) {
        $InstallDir = if ($existingDir) { $existingDir } else { $sourceDir }
        if ($interactive) { [void](Read-Host "将在原位置升级 $InstallDir，回车继续") }
    } elseif ($interactive) {
        $answer = Read-Host "安装到哪里？回车使用默认位置 $InstallDir"
        if ($answer.Trim()) { $InstallDir = $answer.Trim().Trim('"') }
    }
}
$workingDir = [IO.Path]::GetFullPath($ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($InstallDir))
if ($workingDir -ne [IO.Path]::GetPathRoot($workingDir)) { $workingDir = $workingDir.TrimEnd('\') }
if ($existingDir -and $workingDir -ne $existingDir) {
    throw "已安装在 $existingDir，每个用户只能有一份。升级请省略目录或指定 $existingDir；换位置请先卸载。"
}
$inPlace = $deployed -and $workingDir -eq $sourceDir
$wizardArgs = @()
if ($OpenWizard -and -not $NoTask) {
    $wizardArgs = @('--wizard', 'fresh')
} elseif ($interactive -and -not $NoTray) {
    $upgrade = (Test-Path -LiteralPath (Join-Path $workingDir 'installed_commit.txt') -PathType Leaf) -and
               (Test-Path -LiteralPath (Join-Path $workingDir 'main.py') -PathType Leaf)
    $wizardArgs = @('--wizard', $(if ($upgrade) { 'upgrade' } else { 'fresh' }))
}
$arch = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
# x64 仿真下进程环境可能只报告 AMD64。
$native = Get-ItemProperty -LiteralPath 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Environment' -Name PROCESSOR_ARCHITECTURE -ErrorAction SilentlyContinue
if ($native.PROCESSOR_ARCHITECTURE -eq 'ARM64') { $arch = 'ARM64' }
$build = (Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion' -Name CurrentBuildNumber).CurrentBuildNumber
$note = Get-DotBridgeArchitectureNote $arch $build
if ($note) { Write-Host $note }
Assert-DotBridgeDesktopRuntime $interactive
$python = Resolve-DotBridgePython $workingDir $interactive $note $changes
if ($DryRun -and -not $python) { Exit-Install 0 }
if (-not $PSBoundParameters.ContainsKey('Backend')) {
    $configured = & $python -ISB $helper --configured-backend $workingDir
    if ($LASTEXITCODE -ne 0) { throw '读取 AI 后端失败。' }
    if ($configured) {
        $Backend = $configured
        Write-Output "沿用已配置的 AI 后端：$Backend"
    } elseif ($interactive) {
        $Backend = Read-SafetyWallBackend
    } else {
        $Backend = 'none'
        Write-Output '非交互安装未指定后端，先跳过 AI 分析（none），可在安装引导中选择。'
    }
}
$Backend = $Backend.ToLowerInvariant()
if ($NoTask) {
    Write-Output '-NoTask：跳过托盘选择、开始菜单入口、扫描任务和托盘任务。'
} else {
    $paths = Get-DotBridgePaths $workingDir $taskName
    $choice = if ($Tray) { 'on' } elseif ($NoTray) { 'off' } else { 'ask' }
    $choiceArgs = @('--tray-choice', $workingDir, $choice)
    if ($MyInvocation.ExpectingInput -or [Console]::IsInputRedirected -or -not [Environment]::UserInteractive -or
            [Environment]::GetCommandLineArgs() -contains '-NonInteractive') { $choiceArgs += '--non-interactive' }
    $selected = & $python -ISB $helper @choiceArgs
    if ($LASTEXITCODE -ne 0 -or $selected -notin 'on','off') { throw '请让使用者选择是否常驻托盘，再指定 -Tray 或 -NoTray。' }
    $objects = Get-DotBridgeObjects $paths
    Assert-DotBridgeObjects $objects -CheckLink
    Write-Output "Dot Bridge：tray_enabled=$selected；登记开始菜单 $($paths.Link)。"
    if ($DryRun -and $objects.Legacy) { Remove-LegacyDesktop $paths.Legacy -Preview }
    if ($DryRun -and $inPlace) { Write-Output "如需更换 venv，先停止本安装的审核窗口和 WebView2：$workingDir" }
    if ($DryRun -or $inPlace) { Stop-DotBridgeTray $paths $objects -Preview:$DryRun }
}
if (-not $inPlace) {
    $argsCopy = @('--backend', $Backend)
    if (-not $NoTask) { $argsCopy += '--desktop' }
    if ($DryRun) { $argsCopy += '--dry-run' }
    & $python -I -S -B $helper @argsCopy -- $workingDir $Commit
    if ($LASTEXITCODE -ne 0) { throw '安装快照失败。' }
    $changes.Clear()  # 已发布的 venv 依赖这一份 Python。
} else {
    Write-Output "原地安装：$workingDir"
    if (-not $DryRun) {
        $previousCloseReview = $env:SAFETY_WALL_CLOSE_REVIEW
        try {
            $env:SAFETY_WALL_CLOSE_REVIEW = if ($NoTask) { '0' } else { '1' }
            & $python -I -B (Join-Path $workingDir 'install_venv.py') $workingDir
            if ($LASTEXITCODE -ne 0) { throw '安装界面运行环境失败。' }
            $changes.Clear()
        } finally { $env:SAFETY_WALL_CLOSE_REVIEW = $previousCloseReview }
    }
    $configFile = Join-Path $workingDir 'config.json'
    $configArgs = @($workingDir, (Join-Path $workingDir 'config.example.json'), $Backend)
    if (-not $DryRun) { $configArgs += @('--output', $configFile) }
    & $python -I -B $helper --config-only @configArgs
    if ($LASTEXITCODE -ne 0) { throw '配置失败。' }
}
$pythonw = Join-Path $workingDir 'venv\Scripts\pythonw.exe'
$commandXml = [Security.SecurityElement]::Escape($pythonw)
$workingDirXml = [Security.SecurityElement]::Escape($workingDir)
$entryXml = [Security.SecurityElement]::Escape((Join-Path $workingDir 'main.py'))
$userSid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$start = '2000-01-01T00:00:00'
$xml = @"
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <Triggers>
    <TimeTrigger><Repetition><Interval>PT1M</Interval></Repetition><StartBoundary>$start</StartBoundary></TimeTrigger>
    <LogonTrigger><UserId>$userSid</UserId></LogonTrigger>
    <SessionStateChangeTrigger><UserId>$userSid</UserId><StateChange>SessionUnlock</StateChange></SessionStateChangeTrigger>
    <EventTrigger><Subscription><![CDATA[<QueryList><Query Id="0" Path="System"><Select Path="System">*[System[Provider[@Name='Microsoft-Windows-Power-Troubleshooter'] and EventID=1]]</Select></Query></QueryList>]]></Subscription></EventTrigger>
  </Triggers>
  <Principals><Principal id="User">
    <UserId>$userSid</UserId><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel>
  </Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <ExecutionTimeLimit>PT15M</ExecutionTimeLimit>
  </Settings>
  <Actions Context="User"><Exec>
    <Command>$commandXml</Command><Arguments>-I "$entryXml" scan</Arguments><WorkingDirectory>$workingDirXml</WorkingDirectory>
  </Exec></Actions>
</Task>
"@
if ($DryRun -and -not $NoTask) {
    Write-Output $xml
    if ($selected -eq 'on') {
        Write-Output "注册并立即启动 $($paths.Task)"
        Write-Output (New-DotBridgeTaskXml $paths)
    } else { Write-Output "移除本安装的 $($paths.Task)" }
} elseif (-not $NoTask -and -not $DryRun) {
    Register-ScheduledTask -TaskName $taskName -TaskPath '\' -Xml $xml -Force | Out-Null
    Write-Output '已安装计划任务 GroupchatSafetyWall。'
}

if (-not $DryRun) {
    Assert-DotBridgeDesktopRuntime $interactive
    if (-not $NoTask) {
        Install-DotBridgeLink $paths
        Set-DotBridgeStartup $paths ($selected -eq 'on') $python
    }
    & $python -I -B $helper --finish $workingDir @wizardArgs
    if ($LASTEXITCODE -ne 0) { throw "安装自检失败，请查看上方输出（退出码 $LASTEXITCODE）。" }
    if (-not (Test-Path -LiteralPath $locationKey)) { New-Item -Path $locationKey -Force | Out-Null }
    Set-ItemProperty -LiteralPath $locationKey -Name InstallDir -Value $workingDir
}
} catch {
    if ($objects.OwnTask -and $objects.Task.State -eq 'Running' -and -not $DryRun) {
        $current = Get-DotBridgeObjects $paths
        if ($current.OwnTask -and $current.Task.State -ne 'Running') {
            Start-ScheduledTask -TaskName $paths.Task -TaskPath '\'
        }
    }
    throw
} finally {
    try {
        # 快照或 venv 尚未发布时，只撤回本次创建的包和空目录。
        if ($changes.Package) { Remove-Item -LiteralPath $changes.Package -Recurse -Force }
        foreach ($dir in $changes.Runtime, $changes.Root) {
            if ($dir -and [IO.Directory]::Exists($dir) -and -not [IO.Directory]::GetFileSystemEntries($dir).Length) {
                [IO.Directory]::Delete($dir)
            }
        }
    } finally { if ($lock) { $lock.ReleaseMutex(); $lock.Dispose() } }
}
[Console]::OutputEncoding = $consoleEncoding
