"""First window startup after an in-place Windows upgrade."""
import ctypes
import json
import os
from pathlib import Path
import re
import sys

from . import credstore, ghauth, i18n, registration, startup
from .remove_portable import RECEIPT, package_names
from .state import _mutex, read_json, write_json

# Match the old installer's ownership checks without loading installer scripts.
_WINDOWS = r"""
function Get-OwnedTask($Name) {
    try { $task = Get-ScheduledTask -TaskPath '\' -TaskName $Name -ErrorAction Stop }
    catch {
        if ($_.FullyQualifiedErrorId -like 'CmdletizationQuery_NotFound*') { return }
        throw
    }
    if (!$task -or !$task.Principal.UserId) { return }
    $owner = $task.Principal.UserId
    if ($owner -notmatch '^S-1-') {
        $owner = [Security.Principal.NTAccount]::new($owner).Translate([Security.Principal.SecurityIdentifier]).Value
    }
    if ($owner -eq [Security.Principal.WindowsIdentity]::GetCurrent().User.Value) { return $task }
}
$key = 'HKCU:\Software\ProjectUta\DotBridge'
$location = if (Test-Path -LiteralPath $key) { (Get-ItemProperty -LiteralPath $key).InstallDir }
if ($location -and $location -ieq $env:DB_ROOT) {
    Remove-Item -LiteralPath $key -Force -Confirm:$false
}
foreach ($name in 'GroupchatSafetyWall','GroupchatSafetyWall-Tray') {
    $t = Get-OwnedTask $name
    if (!$t -or @($t.Actions).Count -ne 1) { continue }
    $a = $t.Actions[0]
    $dir = $a.WorkingDirectory
    $verb = if ($name.EndsWith('-Tray')) { 'tray' } else { 'scan' }
    if ($dir -ieq $env:DB_ROOT -and $a.Execute -ieq (Join-Path $dir 'venv\Scripts\pythonw.exe') -and
        $a.Arguments -ieq ('-I "{0}\main.py" {1}' -f $dir,$verb)) {
        Unregister-ScheduledTask -TaskName $name -TaskPath '\' -Confirm:$false
    }
}
"""


# The release receipt contains every file except itself. Limit deletion to
# application namespaces. A user's unrelated top-level files are never ours.
_APP_DIRS = {"swall", "bridge-template", "docs", "tests", "__pycache__", "venv"}
_OLD_FILES = {".safety-wall-install", "dot bridge.cmd", "install_snapshot.py", "install_venv.py",
              "install_windows.ps1", "uninstall_windows.ps1", "install_mac.sh", "uninstall_mac.sh",
              "requirements-ui.txt", "requirements-ui-build.txt"}
_REPORT = "data/windows-migration.json"


def prune(root):
    receipt = read_json(root / RECEIPT)
    required = {"main.py", "Dot Bridge.exe", "swall/VERSION", "runtime/portable.json",
                "runtime/cpython/python.exe", "runtime/cpython/pythonw.exe"}
    code = {name for name in required if not name.startswith("runtime/")}
    if (not isinstance(receipt, dict) or not code <= receipt.keys()
            or not all((root / name).is_file() for name in required)
            or root.resolve() != root or (root / ".git").exists()):
        raise ValueError(RECEIPT)
    package_names(receipt)  # Reject unsafe or protected paths before the first deletion.
    shipped = {root / name for name in (*receipt, RECEIPT)}
    for p in (sys.executable, sys.prefix, sys.base_prefix):
        if Path(p).resolve().is_relative_to(root / "venv"):
            raise PermissionError("venv")
    loaded = {Path(m.__file__).resolve() for m in list(sys.modules.values()) if getattr(m, "__file__", None)}
    if any(p.is_relative_to(root / "venv") for p in loaded):
        raise PermissionError("venv")
    projects = {Path(os.path.expandvars(str(repo[k]))).expanduser() for repo in
                json.loads((root / "config.json").read_text("utf-8-sig"))["repos"]
                for k in ("path", "workdir") if repo.get(k)}
    projects = {(root / p).resolve() for p in projects}
    removed = 0

    def visit(path):
        nonlocal removed
        if path.name.casefold() in {".bridge", ".git"} or path in projects:
            return
        if path.is_symlink() or getattr(path, "is_junction", lambda: False)() or path.resolve() != path:
            raise ValueError(path.name)
        if path in shipped:
            return
        if path in loaded:
            raise PermissionError(path.name)
        if path.is_dir():
            if (path / ".git").exists():
                return
            for child in path.iterdir():
                visit(child)
            if not any(path.iterdir()):
                path.rmdir()
        else:
            path.unlink()
            removed += 1

    for path in root.iterdir():
        if path.name.casefold() in _APP_DIRS | _OLD_FILES or path.suffix.lower() in {".pyc", ".pyo"}:
            visit(path)
    for name in ("runtime/webview2", "data/setup-webview"):
        path = root / name
        if os.path.lexists(path):
            visit(path)
    return removed


def rewrite_integrations(root):
    import install_snapshot as hooks
    from . import device_rules as rules
    from .state import safe_child
    old = (root / "venv/Scripts/python.exe", root / "venv/python.exe")
    current = hooks.venv_python(root)
    if current in old or not current.is_file():
        raise FileNotFoundError(current)
    data = root / "data"
    targets = rules._targets()
    files = set(targets.values())
    files.update(path for path in map(Path, read_json(data / rules.GLOBAL_INDEX, {}))
                 if path.name in ("CLAUDE.md", "AGENTS.md", "GEMINI.md"))
    files.update(Path(folder) / rules.FILE for folder in read_json(data / rules.INDEX, {}))
    settings = {path.with_name("settings.json") for path in files if path.name == "CLAUDE.md"}
    for repo in json.loads((root / "config.json").read_text("utf-8-sig"))["repos"]:
        folder = hooks.hook_folder(root, repo, uninstall=True)
        if folder:
            settings.add(folder / ".claude/settings.local.json")
    count = 0
    with _mutex(data / ".device_rules.guard"):
        for path in files | settings:
            if not path.is_absolute() or ".bridge" in (p.lower() for p in path.parts):
                continue
            if not path.exists():
                continue
            safe_child(path.parent, path.name)
            if path.resolve() != path:
                raise ValueError(path.name)
            original = rules._read(path)
            if path in settings:
                obj = json.loads(original.lstrip("\ufeff"), parse_constant=hooks.invalid_constant)
                changed = False
                for group in obj.get("hooks", {}).get("SessionStart", []):
                    for entry in group.get("hooks", []):
                        cmd = hooks._command_text(entry)
                        owner, extra = hooks._report_hook(cmd, (root,))
                        if owner != root or extra:
                            continue
                        rewritten = cmd
                        for exe in old:
                            for before, after in ((hooks.quote_path(exe), hooks.quote_path(current)),
                                                  (f'"{exe}"', f'"{current}"'),
                                                  (f'"{exe.as_posix()}"', f'"{current.as_posix()}"')):
                                rewritten = re.sub(re.escape(before), lambda _: after, rewritten, flags=re.I)
                            if str(exe).casefold() in rewritten.casefold() or exe.as_posix().casefold() in rewritten.casefold():
                                raise ValueError(path.name)
                        if rewritten != cmd:
                            entry["command"] = rewritten
                            changed = True
                if changed:
                    hooks.write_settings_file(path, (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode())
                    count += 1
            elif path.name in ("CLAUDE.md", "AGENTS.md", "GEMINI.md", rules.FILE):
                match = rules.BLOCK.search(original.removeprefix("\ufeff"))
                before = next((str(exe).replace("'", "''") for exe in old
                               if str(exe).replace("'", "''").casefold() in original.casefold()), None)
                if not before:
                    continue
                if rules.BEGIN in original and before.casefold() in original.casefold() and not match:
                    raise ValueError(path.name)
                if match and before.casefold() in match[0].casefold():
                    body = re.sub(re.escape(before), lambda _: str(current).replace("'", "''"),
                                  match[0].replace("\r\n", "\n"), flags=re.I)
                    rules._write_target(path, rules._replace(original, body, {}), path.parent)
                    count += 1
    return count


def shortcuts(root, enabled):
    target = root / "Dot Bridge.exe"
    old = root / "venv/Scripts/pythonw.exe"
    args = {f'-I "{root / "main.py"}" {verb}'.casefold()
            for verb in ("open", "tray", "tray --autostart", "review")}
    for kind in (2, 16, 7):
        for name in ("Dot Bridge.lnk", "Sage.lnk"):
            path = startup.special(kind) / name
            if not path.is_file():
                continue
            exe, command = startup.link(path)
            if not ((exe == old and command.casefold() in args)
                    or (kind == 7 and exe == target and not command)):
                continue
            if kind == 7:
                path.unlink()
                continue
            startup.powershell(startup._LINK + "$l.TargetPath=$env:DB_TARGET;$l.Arguments='';"
                               "$l.WorkingDirectory=$env:DB_ROOT;$l.IconLocation=$env:DB_TARGET;$l.Save()",
                               DB_LINK=path, DB_TARGET=target, DB_ROOT=root)
            if startup.link(path) != (target, ""):
                raise OSError(path.name)
    startup.change(root, enabled)


def credentials(root):
    # Serialize copy/readback/deletion against concurrent local saves.
    for provider in credstore.PROVIDERS:
        dest = credstore._file(root, provider)
        for brand in (credstore._BRAND, credstore._LEGACY):
            key = credstore._target(provider, brand, root=root)
            with _mutex(dest.parent / ".vault.guard"):
                original = credstore._windows("load", key, None)
                if original is None:
                    continue
                if not dest.exists():
                    credstore._write(dest, original)
                if credstore._read(dest) != original or credstore._windows("load", key, None) != original:
                    raise ValueError(provider)
                credstore._windows("delete", key, None)


def upgrade(root):
    data = root / "data"
    if (sys.platform != "win32" or root.resolve() != root or (root / ".git").exists()
            or not all((root / f).is_file() for f in
                       ("installed_commit.txt", "main.py", "runtime/portable.json", RECEIPT))):
        return
    with _mutex(data / ".upgrade.guard", wait=180):
        report = read_json(root / _REPORT, {})
        marker = root / ".legacy-upgrade"
        if marker.exists() or not report:
            legacy = any((root / f).exists() for f in
                         ("venv", ".safety-wall-install", "runtime/webview2", "data/setup-webview",
                          ".legacy-uninstaller", "data/portable-upgrade.json"))
            if not legacy and not marker.exists():
                return
            enabled = read_json(data / "settings.json", {}).get("tray_enabled", True)
            if type(enabled) is not bool:
                raise ValueError("tray_enabled")
            pending = ["apps", "files"]
            if report:
                pending += [key for key in report["pending"] if key not in pending]
                legacy = False
            elif legacy:
                pending += ["tasks", "links", "hooks", "keys", "github"]
            report = dict(pending=pending, enabled=enabled, legacy=legacy, shown=False, results={})
            write_json(root / _REPORT, report)
            marker.unlink(missing_ok=True)

        operations = dict(tasks=lambda: startup.powershell(_WINDOWS, DB_ROOT=root),
                          apps=lambda: registration.register(root),
                          links=lambda: shortcuts(root, report["enabled"]),
                          hooks=lambda: rewrite_integrations(root), keys=lambda: credentials(root),
                          github=lambda: ghauth.import_windows_login(root), files=lambda: prune(root))
        for key, action in operations.items():
            if key not in report["pending"]:
                continue
            if key == "files" and set(report["pending"]) & {"hooks", "links", "tasks"}:
                # Leave the old commands usable until their callers have moved.
                report["results"][key] = False
                write_json(root / _REPORT, report)
                continue
            try:
                action()
            except Exception:
                # Native errors can include secrets. Persist only the category.
                report["results"][key] = False
            else:
                report["results"][key] = True
                report["pending"].remove(key)
            write_json(root / _REPORT, report)
        if not report["shown"]:
            report["shown"] = True
            write_json(root / _REPORT, report)
            if report["legacy"] or report["pending"]:
                return report


def first_start(root):
    report = upgrade(root)
    if not report:
        return
    lang = i18n.current(root / "data")
    lines = [i18n.t("upgrade_summary", lang)]
    if report["legacy"]:
        lines.append(i18n.t("upgrade_enabled" if report["enabled"] else "upgrade_disabled", lang))
    for key, ok in report["results"].items():
        lines.append(("✓ " if ok else "× ") + i18n.t("upgrade_" + key, lang))
    if report["pending"]:
        lines.append(i18n.t("upgrade_retry", lang))
    if ctypes.windll.user32.MessageBoxW(None, "\n".join(lines), "Dot Bridge", 5 if report["pending"] else 0) == 4:
        upgrade(root)


