"""First window startup after an in-place Windows upgrade."""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import sys

from . import credstore, ghauth, i18n, locations, registration, startup
from .remove_portable import RECEIPT, package_names, unlink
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
_REPORT = "windows-migration.json"   # in the data folder (_report)
# Where the older installer put its private Python, which the venv ran on (install_windows.ps1: runtime\<name>,
# with .pbs-sha256: the archive's SHA-256, then python.exe's and pythonw.exe's).
_OLD_PYTHON = re.compile(r"cpython-\d+\.\d+\.\d+\+\d{8}-x86_64-pc-windows-msvc", re.I)


_OLD_PYTHON_EXES = ("python.exe", "pythonw.exe")


def _report(root):
    return locations.data_dir(root) / _REPORT


def _old_pythons(root):
    """The older installer's private Pythons in runtime/, each as it left it: its receipt names the two executables
    there by their SHA-256 (about 100 MB left behind once the venv is gone). One prune stopped deleting half way
    (a file in use) is still found by the executable left of the two: prune deletes them and the receipt last."""
    found = []
    runtime = locations.runtime_dir(root)
    for folder in runtime.iterdir() if runtime.is_dir() else ():
        receipt = folder / ".pbs-sha256"
        if not _OLD_PYTHON.fullmatch(folder.name) or folder.resolve() != folder or not receipt.is_file():
            continue
        lines = receipt.read_bytes().decode("ascii", "replace").split()
        present = [(folder / name, line.casefold()) for name, line in zip(_OLD_PYTHON_EXES, lines[1:])
                   if os.path.lexists(folder / name)]
        matches = []
        for exe, expected in present:
            if exe.resolve() != exe or not exe.is_file():
                break
            with exe.open("rb") as f:
                matches.append(hashlib.file_digest(f, "sha256").hexdigest() == expected)
        if len(lines) == 3 and present and len(matches) == len(present) and all(matches):
            found.append(folder)
    return found


def prune(root):
    receipt = read_json(root / RECEIPT)
    python = {locations.bundled_python_name(windowed=windowed) for windowed in (False, True)}
    required = {"main.py", "Dot Bridge.exe", "swall/VERSION", locations.VERSIONS, *python}
    code = {name for name in required if not name.startswith(locations.RUNTIME + "/")}
    if (not isinstance(receipt, dict) or not code <= receipt.keys()
            or not all((root / name).is_file() for name in required)
            or root.resolve() != root or (root / ".git").exists()):
        raise ValueError(RECEIPT)
    package_names(receipt)  # Reject unsafe or protected paths before the first deletion.
    shipped = {root / name for name in (*receipt, RECEIPT)}
    old = [locations.venv_dir(root), *_old_pythons(root)]
    for p in (sys.executable, sys.prefix, sys.base_prefix):
        if any(Path(p).resolve().is_relative_to(folder) for folder in old):
            raise PermissionError("venv")
    loaded = {Path(m.__file__).resolve() for m in list(sys.modules.values()) if getattr(m, "__file__", None)}
    if any(p.is_relative_to(folder) for p in loaded for folder in old):
        raise PermissionError("venv")
    projects = {locations.resolve_config_value(str(repo[k]), root) for repo in
                json.loads(locations.config_path(root).read_text("utf-8-sig"))["repos"]
                for k in ("path", "workdir") if repo.get(k)}
    removed = 0

    def visit(path, last=()):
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
            order = {name: i for i, name in enumerate(last, 1)}
            for child in sorted(path.iterdir(), key=lambda child: order.get(child.name.casefold(), 0)):
                visit(child)
            if not any(path.iterdir()):
                path.rmdir()
        else:
            unlink(path)
            removed += 1

    for path in root.iterdir():
        if path.name.casefold() in _APP_DIRS | _OLD_FILES or path.suffix.lower() in {".pyc", ".pyo"}:
            visit(path)
    for path in (locations.runtime_dir(root) / "webview2", locations.data_dir(root) / "setup-webview"):
        if os.path.lexists(path):
            visit(path)
    for path in old[1:]:
        # What tells it as the older installer's (_old_pythons) goes last: stopped half way (a file in use), it is
        # found again at the next start and finished.
        visit(path, last=(*_OLD_PYTHON_EXES, ".pbs-sha256"))
    return removed


def rewrite_integrations(root):
    """What the older install wrote outside its folder, made to run with the bundled Python: through swall.hooks,
    the one place that writes there (hooks.migrate)."""
    import install_snapshot as installer
    from . import hooks
    old = (locations.venv_python(root, platform="win32"), locations.venv_dir(root) / "python.exe")
    current = installer.venv_python(root)
    if current in old or not current.is_file():
        raise FileNotFoundError(current)
    hooks.migrate(root, old)


def shortcuts(root, enabled):
    target = root / "Dot Bridge.exe"
    old = locations.venv_python(root, windowed=True, platform="win32")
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
    """API keys of this folder in the Credential Manager move to data/*.enc, the newer brand's first (the older
    version took it first too: credstore._access). A local file already there (moved from the other brand, or saved
    in this version since) is the key in use: the Credential Manager's copy, in either brand, then only goes
    (with both brands there the older one could never move). One the local file cannot be read for
    stays, and the step is tried again."""
    # Serialize copy/readback/deletion against concurrent local saves.
    for provider in credstore.install_ids(root):
        dest = credstore._file(root, provider)
        for brand in (credstore._BRAND, credstore._LEGACY):
            key = credstore._target(provider, brand, root=root)
            with _mutex(dest.parent / ".vault.guard"):
                original = credstore._windows("load", key, None)
                if original is None:
                    continue
                if dest.exists():
                    credstore._read(dest)   # raises (Unreadable) when it cannot be read: keep the old copy
                else:
                    credstore._write(dest, original)
                    if credstore._read(dest) != original or credstore._windows("load", key, None) != original:
                        raise ValueError(provider)
                credstore._windows("delete", key, None)


def upgrade(root):
    data = locations.data_dir(root)
    if (sys.platform != "win32" or root.resolve() != root or (root / ".git").exists()
            or not all((root / f).is_file() for f in
                       ("installed_commit.txt", "main.py", locations.VERSIONS, RECEIPT))):
        return
    try:
        # The folder moved (README lets one move it) or the entry is gone: the apps list follows this folder.
        registration.ensure(root)
    except (OSError, ValueError):
        pass
    with _mutex(data / ".upgrade.guard", wait=180):
        report = read_json(_report(root), {})
        marker = root / ".legacy-upgrade"
        if marker.exists() or not report:
            legacy = any(path.exists() for path in
                         (locations.venv_dir(root), root / ".safety-wall-install",
                          locations.runtime_dir(root) / "webview2", data / "setup-webview",
                          root / ".legacy-uninstaller", data / "portable-upgrade.json"))
            if not legacy and not marker.exists():
                return
            enabled = read_json(locations.settings_file(data), {}).get("tray_enabled", True)
            if type(enabled) is not bool:
                raise ValueError("tray_enabled")
            pending = ["apps", "files"]
            if report:
                pending += [key for key in report["pending"] if key not in pending]
                legacy = False
            elif legacy:
                pending += ["tasks", "links", "hooks", "keys", "github"]
            report = dict(pending=pending, enabled=enabled, legacy=legacy, shown=False, results={})
            write_json(_report(root), report)
            unlink(marker, missing_ok=True)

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
                write_json(_report(root), report)
                continue
            try:
                action()
            except Exception as error:
                # Native errors can include secrets. Persist only the category, and for the hooks the settings files
                # that still run the old Python (the user's own commands, kept until changed): their paths.
                report["results"][key] = False
                if key == "hooks":
                    from .hooks import OldPython
                    report["old_python"] = ([str(p) for p in error.settings] if isinstance(error, OldPython)
                                            else [])
            else:
                report["results"][key] = True
                report["pending"].remove(key)
                if key == "hooks":
                    report.pop("old_python", None)
            write_json(_report(root), report)
        if not report["shown"]:
            report["shown"] = True
            write_json(_report(root), report)
            if report["legacy"] or report["pending"]:
                return report


def first_start(root):
    report = upgrade(root)
    if not report:
        return
    lang = i18n.current(locations.data_dir(root))
    lines = [i18n.t("upgrade_summary", lang)]
    if report["legacy"]:
        lines.append(i18n.t("upgrade_enabled" if report["enabled"] else "upgrade_disabled", lang))
    for key, ok in report["results"].items():
        lines.append(("✓ " if ok else "× ") + i18n.t("upgrade_" + key, lang))
    if report.get("old_python"):
        lines.append(i18n.t("upgrade_old_python", lang, paths="\n".join(report["old_python"])))
    if report["pending"]:
        lines.append(i18n.t("upgrade_retry", lang))
    if ctypes.windll.user32.MessageBoxW(None, "\n".join(lines), "Dot Bridge", 5 if report["pending"] else 0) == 4:
        upgrade(root)


