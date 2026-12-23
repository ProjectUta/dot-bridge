"""Current-user integrations. Never replace another installation's shortcut."""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import subprocess

from . import locations
from .remove_portable import unlink


def special(kind):
    buf = ctypes.create_unicode_buffer(32768)
    if ctypes.windll.shell32.SHGetFolderPathW(None, kind, None, 0, buf) or not buf.value:
        raise OSError("SHGetFolderPathW")
    return Path(buf.value)


def powershell(script, **values):
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    result = subprocess.run([shell, "-NoProfile", "-NonInteractive", "-Command",
                             "$ErrorActionPreference='Stop';[Console]::OutputEncoding=[Text.Encoding]::UTF8;" + script],
                            capture_output=True, check=True, timeout=30,
                            env={**os.environ, **{k: str(v) for k, v in values.items()}},
                            creationflags=subprocess.CREATE_NO_WINDOW)
    return result.stdout.decode("utf-8-sig").strip()


_LINK = "$l=(New-Object -ComObject WScript.Shell).CreateShortcut($env:DB_LINK);"


def link(path):
    if path.resolve() != path or not path.is_file():
        raise ValueError(str(path))
    target, args = json.loads(powershell(_LINK + "ConvertTo-Json -Compress @($l.TargetPath,$l.Arguments)",
                                        DB_LINK=path))
    return Path(target), args


class Foreign(ValueError):
    """A shortcut by our name that is not this installation's (another installation's, or one the user changed)."""


def left_behind(target, args, wanted):
    """Whether a shortcut is one an installation no longer there left (its folder moved, or deleted by hand, and
    this one installed elsewhere): our launcher with our arguments (wanted), in a folder that holds no installation
    any more. The rule the apps entry is taken over by (registration.installation): the shortcut follows it."""
    from . import registration
    return (args == wanted and target.is_absolute() and target.name.casefold() == "dot bridge.exe"
            and not registration.installation(target.parent))


def change(root, enabled):
    """Apply a login preference. On Windows return whether an owned link existed."""
    path = special(7) / "Dot Bridge.lnk"
    target = root / "Dot Bridge.exe"
    receipt = locations.data_dir(root) / "startup.sha256"
    existed = os.path.lexists(path)
    if existed:
        previous, args = link(path)
        ours = (args == "--autostart" and (previous == target or (
            receipt.is_file() and receipt.read_bytes() == hashlib.sha256(path.read_bytes()).hexdigest().encode()
            and not previous.exists()))) or left_behind(previous, args, "--autostart")
        if not ours:
            raise Foreign(str(path))
        if not enabled:
            path.unlink()
    if enabled and (not existed or previous != target):
        # WScript can retarget an owned link in place. Keep it until Save succeeds.
        if not target.is_file():
            raise FileNotFoundError(target)
        powershell(_LINK + "$l.TargetPath=$env:DB_TARGET;$l.WorkingDirectory=$env:DB_ROOT;"
                   "$l.Arguments='--autostart';$l.Save()", DB_LINK=path, DB_ROOT=root, DB_TARGET=target)
    if enabled and link(path) != (target, "--autostart") or not enabled and os.path.lexists(path):
        raise OSError(str(path))
    if enabled:
        receipt.write_bytes(hashlib.sha256(path.read_bytes()).hexdigest().encode())
    else:
        unlink(receipt, missing_ok=True)
    return existed


def clean_links(root):
    """Removes this installation's shortcuts: at sign-in, on the desktop, in the Start menu, and those an installation
    no longer there left (left_behind). One by the same name that is not this installation's (another
    installation's, one the user changed) is kept and returned, never a failure:
    uninstalling does not wait on the user deleting someone else's shortcut. Raises with what could not be removed
    or checked, after trying every one, and those it kept (kept)."""
    errors, kept = [], []
    try:
        change(root, False)
    except Foreign as error:
        kept.append(str(error))
    except Exception as error:
        errors.append(str(error))
    record = locations.data_dir(root) / "dotbridge-desktop.json"
    try:
        saved = json.loads(record.read_bytes()) if record.exists() else {}
    except (OSError, ValueError):
        saved = {}   # only kept: without it a changed shortcut of ours counts as the user's
    for kind, key in ((2, "sha256"), (16, "shortcut_sha256")):
        try:
            path = special(kind) / "Dot Bridge.lnk"
            if not os.path.lexists(path):
                continue
            target, args = link(path)
            if target == root / "Dot Bridge.exe" and not args or left_behind(target, args, ""):
                path.unlink()
            elif (saved.get("root") == str(root) and
                  saved.get(key, "").lower() == hashlib.sha256(path.read_bytes()).hexdigest()):
                path.unlink()
            else:
                kept.append(str(path))
        except Exception as error:
            errors.append(str(error))
    if errors:
        error = OSError("\n".join(errors))
        error.kept = kept
        raise error
    return kept
