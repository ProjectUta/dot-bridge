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


def installation(path):
    """Whether path holds a Dot Bridge installation, as Setup tells one (installed_commit.txt and main.py)."""
    try:
        return path.is_absolute() and all((path / name).is_file() for name in ("installed_commit.txt", "main.py"))
    except (OSError, ValueError):
        return True   # cannot tell: as another installation's, never taken over


def _stale(owner, root):
    """Whether an entry for owner can be taken over by root: no folder named, or one with no installation left in it
    (this one moved there from it, or it was deleted by hand)."""
    return not owner or Path(owner) == root or not installation(Path(owner))


def register(root, *, follow=False):
    """The entry for root. follow: also when it is left at a folder that holds no installation any more (the
    folder was moved, as README lets one do, or deleted by hand); never over another installation still there."""
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, KEY, 0, winreg.KEY_READ | winreg.KEY_WRITE) as key:
        location = _value(key, "InstallLocation")
        owner = location or _value(key, "DotBridgeRoot")
        if owner and Path(owner) != root and not (follow and _stale(owner, root)):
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
    """Removes the entry for root, and one left at a folder with no installation in it (root was moved there from
    it and not started since); another installation's stays, named as register and ensure read it (an older Setup
    wrote only DotBridgeRoot)."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as key:
            if not _stale(_value(key, "InstallLocation") or _value(key, "DotBridgeRoot"), root):
                return
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, KEY)
    except FileNotFoundError:
        pass


def ensure(root):
    """At start: the entry follows this folder (register(follow=True)) when it is missing or left at a folder that
    holds no installation any more, and DisplayVersion this version (an update that rolled back after writing it).
    An entry for another installation still there is left alone: one installation per user, the later Setup took it.
    Returns whether anything was written."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as key:
            owner = _value(key, "InstallLocation") or _value(key, "DotBridgeRoot")
            shown = _value(key, "DisplayVersion")
    except FileNotFoundError:
        owner = shown = ""
    version = (root / "swall/VERSION").read_text("ascii").strip()
    if owner and Path(owner) == root:
        if shown == version:
            return False
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, version)
        return True
    if not _stale(owner, root):
        return False
    register(root, follow=True)
    return True


def update_version(root):
    """After an in-app update: the entry shows the new version, following the folder where it moved (ensure). Never
    a reason for the update to fail: the apps list is only what Windows shows (Setup and ensure() at the next start
    write it again). Returns how to put the shown version back should the update roll back."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as key:
            if Path(_value(key, "InstallLocation")) == root:
                previous = _value(key, "DisplayVersion")
                version = (root / "swall/VERSION").read_text("ascii").strip()
                winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, version)

                def restore():
                    try:
                        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY, 0,
                                            winreg.KEY_READ | winreg.KEY_SET_VALUE) as key:
                            if Path(_value(key, "InstallLocation")) == root and _value(key, "DisplayVersion") == version:
                                winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, previous)
                    except OSError:
                        pass
                return restore
    except OSError:   # FileNotFoundError: no entry
        pass
    try:
        ensure(root)
    except (OSError, ValueError):
        pass
    # Rolled back after this: the entry shows the new version until ensure() at the next start.
    return lambda: None
