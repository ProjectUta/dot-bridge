# 给人看的提示按语言三选一，安装、卸载和托盘脚本共用：install_windows.ps1 和 swall\tray\startup_windows.ps1
# 点源本文件（卸载脚本经后者）。这里只定义函数，重复点源无妨。startup_windows.ps1 在测试里有替身，
# 安装脚本一开头（含出错提示）就要用这两个函数，所以单放一个文件，不放进 startup_windows.ps1。
# 语言看调用方的 $installLanguage（zh*、ja*，其余为英文），没定就按 Windows 显示语言定下来。
function Get-DotBridgeUILanguage {
    # Get-UICulture can reflect the PowerShell host's language instead of the user's Windows UI.
    try {
        if (-not ('DotBridge.WinLanguage' -as [type])) {
            Add-Type -Namespace DotBridge -Name WinLanguage -MemberDefinition @'
[System.Runtime.InteropServices.DllImport("kernel32.dll")]
public static extern ushort GetUserDefaultUILanguage();
'@
        }
        return [Globalization.CultureInfo]::GetCultureInfo([int][DotBridge.WinLanguage]::GetUserDefaultUILanguage()).Name
    } catch {
        return [Globalization.CultureInfo]::InstalledUICulture.Name
    }
}
# 提示用的语言 zh、en 或 ja；卸载脚本也把它经 DOTBRIDGE_LANG 交给辅助进程。
function Get-DotBridgeLanguage {
    if (!$installLanguage) { $script:installLanguage = Get-DotBridgeUILanguage }
    if ($installLanguage -like 'zh*') { return 'zh' }
    if ($installLanguage -like 'ja*') { return 'ja' }
    return 'en'
}
# 本安装 venv 里的解释器，只在这里算（与 swall/locations.py 的 venv_python 同一规则，tests/test_interpreter_windows
# 核对两边相同）：安装、卸载、托盘三个脚本都用它，测试里也不换替身。-Windowed：不带控制台窗口的那个（计划任务、
# 快捷方式、托盘用）。
function Get-DotBridgePython([string]$Directory, [switch]$Windowed) {
    $name = if ($Windowed) { 'pythonw.exe' } else { 'python.exe' }
    return (Join-Path $Directory "venv\Scripts\$name")
}
function Get-DotBridgeText([string]$Chinese, [string]$English, [string]$Japanese) {
    switch (Get-DotBridgeLanguage) { 'zh' { return $Chinese } 'ja' { return $Japanese } }
    return $English
}
# 安装目录里存的界面语言（data\settings.json 的 language）：zh、en、ja 之一，没存、读不了或不认识时为空。
# 只读普通文件，data 或 settings.json 是链接时不读；只用来选提示的语言，别的检查照旧。
function Get-DotBridgeSavedLanguage([string]$Directory) {
    try {
        $data = Join-Path $Directory 'data'
        $file = Join-Path $data 'settings.json'
        foreach ($path in $data, $file) {
            if ([IO.File]::GetAttributes($path) -band [IO.FileAttributes]::ReparsePoint) { return }
        }
        if (-not [IO.File]::Exists($file)) { return }
        $saved = ([IO.File]::ReadAllText($file) | ConvertFrom-Json).language
        if ($saved -is [string] -and $saved -cin 'zh','en','ja') { return $saved }
    } catch { }
}
