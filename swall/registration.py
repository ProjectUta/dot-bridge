"""The single per-user Windows application registration."""
from pathlib import Path

KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\ProjectUta.DotBridge_is1"


def _value(key, name):
    import winreg
    try:
        return winreg.QueryValueEx(key, name)[0]
    except FileNotFoundError:
        return ""


def unregister(root):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as key:
            if Path(_value(key, "InstallLocation")) != root:
                return
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, KEY)
    except FileNotFoundError:
        pass
