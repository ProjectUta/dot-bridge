"""The single per-user Windows application registration."""
import os
from pathlib import Path
import re

KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\ProjectUta.DotBridge_is1"


def _value(key, name):
    import winreg
    try:
        return winreg.QueryValueEx(key, name)[0]
    except FileNotFoundError:
        return ""


def legacy_files(command):
    base = Path(os.environ["LOCALAPPDATA"]) / "ProjectUta" / "DotBridge"
    folder = base / "Uninstall"
    exe = Path(command.strip('"'))
    if exe.parent != folder or not re.fullmatch(r"unins\d+\.exe", exe.name, re.I):
        return
    if not base.is_absolute() or folder.resolve() != folder:
        raise ValueError("Uninstall")
    if folder.exists():
        items = list(folder.iterdir())
        if any(p.resolve() != p or not p.is_file() or
               not re.fullmatch(r"unins\d+\.(exe|msg|dat)", p.name, re.I) for p in items):
            return
        for path in items:
            path.unlink()
        folder.rmdir()
    if base.exists() and not any(base.iterdir()):
        base.rmdir()


def register(root):
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, KEY, 0, winreg.KEY_READ | winreg.KEY_WRITE) as key:
        location = _value(key, "InstallLocation")
        owner = location or _value(key, "DotBridgeRoot")
        if owner and Path(owner) != root:
            raise ValueError(KEY)
        marker = root / ".legacy-uninstaller"
        if marker.is_file():
            name = marker.read_text("ascii")
            if re.fullmatch(r"unins\d+\.exe", name, re.I):
                legacy_files(str(Path(os.environ["LOCALAPPDATA"]) / "ProjectUta" / "DotBridge/Uninstall" / name))
            marker.unlink()
        if owner and Path(_value(key, "DotBridgeRoot") or owner) == root:
            legacy_files(_value(key, "UninstallString"))
        for name in ("DotBridgeRoot", "QuietUninstallString"):
            try:
                winreg.DeleteValue(key, name)
            except FileNotFoundError:
                pass
        values = dict(DisplayName="Dot Bridge", Publisher="ProjectUta", InstallLocation=str(root),
                      DisplayVersion=(root / "swall/VERSION").read_text("ascii").strip(),
                      DisplayIcon=str(root / "Dot Bridge.exe"), UninstallString=f'"{root / "Uninstall.exe"}"')
        for name, value in values.items():
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)


def unregister(root):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as key:
            if Path(_value(key, "InstallLocation")) != root:
                return
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, KEY)
    except FileNotFoundError:
        pass


def update_version(root):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as key:
        if Path(_value(key, "InstallLocation")) != root:
            raise ValueError(KEY)
        previous = _value(key, "DisplayVersion")
        version = (root / "swall/VERSION").read_text("ascii").strip()
        winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, version)

    def restore():
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as key:
            if Path(_value(key, "InstallLocation")) == root and _value(key, "DisplayVersion") == version:
                winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, previous)
    return restore
