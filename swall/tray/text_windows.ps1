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
function Get-DotBridgeText([string]$Chinese, [string]$English, [string]$Japanese) {
    if (!$installLanguage) { $script:installLanguage = Get-DotBridgeUILanguage }
    if ($installLanguage -like 'zh*') { return $Chinese }
    if ($installLanguage -like 'ja*') { return $Japanese }
    return $English
}
