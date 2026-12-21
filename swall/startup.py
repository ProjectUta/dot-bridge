"""Current-user integrations. Never replace another installation's shortcut."""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import subprocess

from . import locations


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
            and not previous.exists())))
        if not ours:
            raise ValueError(str(path))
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
        receipt.unlink(missing_ok=True)
    return existed


def clean_links(root):
    errors = []
    try:
        change(root, False)
    except Exception as error:
        errors.append(str(error))
    record = locations.data_dir(root) / "dotbridge-desktop.json"
    saved = json.loads(record.read_bytes()) if record.exists() else {}
    for kind, key in ((2, "sha256"), (16, "shortcut_sha256")):
        try:
            path = special(kind) / "Dot Bridge.lnk"
            if not os.path.lexists(path):
                continue
            target, args = link(path)
            if target == root / "Dot Bridge.exe" and not args:
                path.unlink()
            elif (saved.get("root") == str(root) and
                  saved.get(key, "").lower() == hashlib.sha256(path.read_bytes()).hexdigest()):
                path.unlink()
            else:
                errors.append(str(path))
        except Exception as error:
            errors.append(str(error))
    if errors:
        raise OSError("\n".join(errors))
