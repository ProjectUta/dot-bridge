"""Hand off confirmed updates and uninstalls to a temporary independent runtime."""
import ctypes
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import uuid

from . import desktop, health, i18n, locations, startup
from .remove_portable import RECEIPT, package_names
from .state import FileLock


def launch_uninstall(root):
    return subprocess.Popen([root / "Uninstall.exe"], cwd=root)


def worker(root, lang, **job):
    from . import private_dir
    work = root.parent / (".dotbridge-" + uuid.uuid4().hex)
    private_dir.create(work)
    try:
        shutil.copytree(locations.bundled_python_dir(root), work / "python",
                        ignore=shutil.ignore_patterns("site-packages", "__pycache__", "test", "tcl"))
        script = work / "worker.py"
        shutil.copyfile(Path(__file__).with_name("remove_portable.py"), script)
        if "stage" in job:
            job["failure"] = i18n.t("update_failed", lang)
            # Setup and the sidebar can be hosted separately. A released lock
            # may precede process exit, while Python DLLs are still mapped.
            job["windows"] = []
            for name in ("setup.lock", "ui.lock"):
                owner = health.read(locations.data_dir(root) / name)
                if isinstance(owner, dict) and type(owner.get("pid")) is int and owner["pid"] > 0:
                    job["windows"].append(owner["pid"])
            for name in ("registration.py", "replace_portable.py"):
                shutil.copyfile(Path(__file__).with_name(name), work / name)
        job.update(pid=os.getpid(), root=str(root), manual=i18n.t("remove_manual", lang))
        (work / "job.json").write_bytes(json.dumps(job).encode())
        child = subprocess.Popen([work / "python/pythonw.exe", "-ISB", script], cwd=work,
                                 env=dict(os.environ, TMP=str(work), TEMP=str(work), TMPDIR=str(work)))
        for _ in range(150):
            if child.poll() is not None:
                raise OSError(script)
            if (work / "ready").is_file():
                return
            time.sleep(.1)
        child.terminate()
        child.wait()
        raise TimeoutError(script)
    except BaseException:
        shutil.rmtree(work)
        raise


def request_stop(data, reason=None):
    from .state import write_json
    owner = health.read(data / "setup.lock")
    if isinstance(owner, dict) and owner.get("token"):
        write_json(data / "setup-focus.json", dict(token=owner["token"], quit=True))
    desktop.quit_tray(data, reason)
    owner = health.read(data / "ui.lock")
    if isinstance(owner, dict) and not health.lock_held(data / health.TRAY_LOCK):
        desktop.queue_ui_request(data, owner, "quit")


def stop(data):
    request_stop(data)
    for _ in range(150):
        if (health.lock_held(data / health.TRAY_LOCK) is False
                and not FileLock(data / "ui.lock", None).observed_active()
                and not FileLock(data / "setup.lock", None).observed_active()):
            return
        time.sleep(.2)
    raise TimeoutError(data)


def plan(root):
    if root.parent == root or (root / ".git").exists() or root.resolve() != root:
        raise ValueError(root)
    program = package_names(json.loads((root / RECEIPT).read_bytes()))
    if locations.bundled(root):
        program.add("runtime")
    if not {"main.py", "swall", "Uninstall.exe", "runtime"} <= program:
        raise ValueError(root)
    program.update({"tmp", "cache", "data", "tools", "config.json", "__pycache__", "empty-hooks"})
    from .state import read_json
    config = locations.read_config(locations.config_path(root))
    keep = {"文件", "项目"}  # i18n: wire
    for repo in config["repos"]:
        for key in ("path", "workdir"):
            if repo.get(key):
                path = (root / repo[key]).resolve()
                if path.is_relative_to(root) and path != root:
                    keep.add(str(path.relative_to(root)))
    settings = read_json(locations.settings_file(locations.data_dir(root)), {})
    projects = read_json(locations.data_dir(root) / "projects.json", {})
    for value in (settings.get("device_save_dir"), settings.get("default_workdir"),
                  *projects.get("created", {}).values(), *settings.get("card_workspaces", {}).values()):
        if isinstance(value, str) and value:
            path = (root / value).resolve()
            if path.is_relative_to(root) and path != root:
                keep.add(str(path.relative_to(root)))
    for item in root.iterdir():
        if (item / ".git").exists():
            keep.add(item.name)
    protected = {Path(name) for name in keep if (root / name).exists()}
    protected = {p for p in protected if protected.isdisjoint(p.parents)}
    if any(p.anchor or ".." in p.parts or (root / p).resolve() != root / p for p in protected):
        raise ValueError(root)
    def deletable(path):
        if path in protected:
            return
        if any(path in p.parents for p in protected):
            for child in (root / path).iterdir():
                yield from deletable(path / child.name)
        else:
            yield str(path)
    names = [n for item in root.iterdir() if item.name in program for n in deletable(Path(item.name))]
    return sorted(names), sorted(map(str, protected)), [r.get("github", "") for r in config["repos"]]


def clean_rules(root):
    """Takes back what this installation wrote outside its folder (install_snapshot.unmerge_all, for every kind of
    uninstall: the session hooks and the BRIDGE_ME it added, CLAUDE.local.md, the sections in the global AI files,
    the exclude lines). Raises with what is left to do by hand (the hook in settings it cannot read, parse or write;
    a section it cannot find cleanly), so that nothing is deleted before. Returns what it did and kept, said at the
    end: a backup of the user kept because it differs from the settings, BRIDGE_ME it cannot tell is its own, exclude
    lines left for files still there. None of these stops the uninstall."""
    from contextlib import redirect_stdout
    from io import StringIO
    import install_snapshot as integrations
    out = StringIO()
    with redirect_stdout(out):
        residue = integrations.unmerge_all(root, False, portable=True)
    if residue:
        raise RuntimeError("\n".join(str(r["path"]) + " " + r["reason"] for r in residue))
    return [line for line in out.getvalue().splitlines() if line.strip()]


def clean_entries(root):
    from . import registration
    startup.clean_links(root)
    registration.unregister(root)


def execute(root, lang, delete, *, confirmed=False, shown=None):
    if confirmed is not True:
        return []
    names, keep, repos = plan(root)
    if shown is not None and shown != keep:
        raise ValueError(root)
    lines = [i18n.t("remove_keep", lang), *repos]
    failed = False
    for key, action in (("remove_stop", lambda r: stop(locations.data_dir(r))),
                        ("remove_hooks", clean_rules), ("remove_links", clean_entries)):
        label = i18n.t(key, lang)
        try:
            said = action(root)
            lines.append("✓ " + label)
            lines.extend(said if key == "remove_hooks" and said else ())
        except Exception as error:
            failed = True
            lines.append(label + " — " + i18n.t("remove_manual", lang) + " " + str(error))
            if key in ("remove_stop", "remove_hooks"):
                break
    if failed:
        return lines
    # Re-read after shutdown in case a new workspace appeared while the dialog was open.
    names, current, _ = plan(root)
    if current != keep:
        raise ValueError(root)
    worker(root, lang, lines=lines, names=names + (keep if delete is True else []))
    return []


def uninstall(root):
    lang = i18n.current(locations.data_dir(root))
    def text(key):
        return i18n.t(key, lang)
    try:
        import clr
        clr.AddReference("System.Windows.Forms")
        from System.Windows.Forms import (Form, FlowLayoutPanel, FlowDirection, Label, Button,
                                          CheckBox, DialogResult, DockStyle, AutoSizeMode)
        names, keep, repos = plan(root)
        def control(cls, **properties):
            obj = cls()
            for name, value in properties.items():
                setattr(obj, name, value)
            return obj
        form = control(Form, Text=text("tray_uninstall"), AutoSize=True, AutoSizeMode=AutoSizeMode.GrowAndShrink)
        panel = control(FlowLayoutPanel, FlowDirection=FlowDirection.TopDown, WrapContents=False,
                                AutoSize=True, Dock=DockStyle.Fill)
        form.Controls.Add(panel)
        for line in [str(root), *(text("remove_" + key) for key in ("stop", "hooks", "links", "app", "keep")),
                     *repos]:
            panel.Controls.Add(control(Label, Text=line, AutoSize=True, UseMnemonic=False))
        delete = control(CheckBox, Text=text("remove_all") + "  " + ", ".join(keep), AutoSize=True, Enabled=bool(keep))
        panel.Controls.Add(delete)
        panel.Controls.Add(control(Button, Text=text("tray_uninstall"), AutoSize=True, DialogResult=DialogResult.OK))
        try:
            if form.ShowDialog() != DialogResult.OK:
                return 0
            delete_files = delete.Checked
        finally:
            form.Dispose()
        with FileLock(locations.data_dir(root) / "update.lock", stale_after=None):
            lines = execute(root, lang, delete_files, confirmed=True, shown=keep)
        if not lines:
            return 0
    except Exception as error:
        lines = [text("remove_manual"), str(error)]
    ctypes.windll.user32.MessageBoxW(None, "\n".join(lines), "Dot Bridge", 16)
    return 1
