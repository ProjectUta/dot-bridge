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
from .remove_portable import RECEIPT, package_names, rmtree
from .state import FileLock, Store


def launch_uninstall(root):
    return subprocess.Popen([root / "Uninstall.exe"], cwd=root)


def worker_home(root, update):
    """Where the temporary worker (a copy of the bundled Python running remove_portable) goes: an update's inside the
    installation, in data/update (an update never replaces data/); an uninstall's beside the folder it deletes, as it
    cannot run from inside it (the dialog says where: remove_worker). remove_portable checks the same."""
    return locations.update_dir(root) if update else root.parent


def worker(root, lang, **job):
    from . import private_dir
    home = worker_home(root, "stage" in job)
    home.mkdir(parents=True, exist_ok=True)
    work = home / (".dotbridge-" + uuid.uuid4().hex)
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
        else:
            job["label"] = i18n.t("remove_app", lang)
            job["stopped"] = i18n.t("remove_stopped", lang)
        manual = "remove_manual" if "stage" in job else "remove_cleanup"
        job.update(pid=os.getpid(), root=str(root), manual=i18n.t(manual, lang))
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
        rmtree(work)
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
    mutable = {"tmp", "cache", "tools", "__pycache__", "empty-hooks"}
    program.update(mutable, {locations.DATA, locations.CONFIG})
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

    # Stop on a busy clone before touching anything needed to run Uninstall.exe
    # again. When data is split around a kept folder, keep its records until last.
    data = locations.data_dir(root)
    records = {locations.settings_file(data), data / "projects.json"}

    def order(name):
        path = root / name
        if Path(name).parts[0] in mutable:
            return 0, name
        if path.is_relative_to(data):
            return (2 if path in records else 1), name
        return 3, name

    return sorted(names, key=order), sorted(map(str, protected)), [r.get("github", "") for r in config["repos"]]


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


def clean_vault(root):
    """API keys this installation kept in the Windows Credential Manager before it became portable (both brands; the
    portable app keeps them in data/*.enc, deleted with data/): what the first start's migration could not move. None
    there is fine; raises when one cannot be deleted."""
    from . import credstore
    for provider in credstore.install_ids(root):
        for brand in (credstore._BRAND, credstore._LEGACY):
            credstore._windows("delete", credstore._target(provider, brand, root=root), None)


def clean_entries(root):
    """The shortcuts, the apps entry and the old credentials, each tried whatever the others did; but the apps entry
    stays while a shortcut is left to do, as its Uninstall is how one uninstalls again. Returns the shortcuts kept as
    not this installation's (to say: startup.clean_links); raises with what is left to do, and those (kept)."""
    from . import registration
    errors, kept = [], []
    try:
        kept.extend(startup.clean_links(root))
    except Exception as error:
        kept.extend(getattr(error, "kept", ()))
        errors.append(str(error))
    actions = [lambda: clean_vault(root)]
    if not errors:
        actions.insert(0, lambda: registration.unregister(root))
    for action in actions:
        try:
            action()
        except Exception as error:
            errors.append(str(error))
    if errors:
        error = OSError("\n".join(errors))
        error.kept = kept
        raise error
    return kept


def pending_letters(root):
    """How many letters the user wrote still wait to be pushed (state.json's outbox, its compose tasks; read receipts
    and device messages wait there too, not counted as letters): deleting data/ loses them."""
    from .state import read_json
    try:
        outbox = read_json(locations.data_dir(root) / "state.json", {}).get("outbox", {})
    except (OSError, ValueError, AttributeError):
        return 0
    return sum(isinstance(task, dict) and task.get("kind") == "compose"
               for task in (outbox.values() if isinstance(outbox, dict) else ()))


def dialog_lines(root, lang, repos):
    """What the uninstall dialog says it does, in its order (execute): each step, what it keeps and where its
    temporary copy goes, when groups are told, and the letters not pushed yet, which go with data/."""
    lines = [str(root), *(i18n.t("remove_" + key, lang) for key in ("stop", "hooks", "links", "app", "keep")), *repos,
             i18n.t("remove_no_notice", lang), i18n.t("remove_worker", lang, folder=worker_home(root, False))]
    count = pending_letters(root)
    if count:
        lines.append(i18n.tn("remove_outbox", count, lang))
    return lines


def _leave_groups(root, config, store):
    """Use the local remote-tracking roster only. An unreadable clone should get a chance to fetch
    (and report a failure) if the user chooses to leave."""
    from .gitio import Git, checked_sha
    from .groups import normalize
    from .parser import parse_departed
    state = store.read()
    for repo in config["repos"]:
        if repo.get("readonly"):
            continue
        normalize(repo)
        record = state["repos"].get(repo["key"], {})
        if record.get("protocol_readonly") or record.get("scan_inputs", {}).get("readonly"):
            continue
        repo["path"] = str(locations.resolve_config_value(repo["path"], root))
        # Fall back to the push receipt only when the local roster is unavailable. A later
        # roster can show that the member rejoined.
        left = state.get("farewells", {}).get(repo["key"], {}).get("kind") == "leave"
        try:
            git = Git(repo["path"], create_hooks=False)
            sha = git.pin(repo["branch"], optional=True) or checked_sha(record)
            if sha:
                left = repo["me"] in parse_departed(git.contracts(sha).decode())
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
            pass
        if not left:
            yield repo


def can_leave(root):
    try:
        config = locations.read_config(locations.config_path(root))
        return any(_leave_groups(root, config, Store(locations.data_dir(root))))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False   # An unreadable state must not prevent the ordinary uninstall.


def _leave_before_cleanup(root, lang, ask, lines):
    from .farewell import farewell
    config = locations.read_config(locations.config_path(root))
    store = Store(locations.data_dir(root))
    pending = list(_leave_groups(root, config, store))
    while pending:
        failed, errors = [], []
        for repo in pending:
            try:
                # The short letter never claims we uninstalled: the user can still cancel.
                farewell(config, repo, store, kind="leave", short=True, lang=lang)
            except Exception as error:
                failed.append(repo)
                reason = i18n.diagnostic(str(error), lang) or type(error).__name__
                errors.append(repo["key"] + " — " + reason)
            else:
                lines.append(i18n.t("remove_left", lang, group=repo["key"]))
        if not failed:
            return True
        choice = ask(errors) if ask else "cancel"
        if choice == "skip":
            lines.extend(i18n.t("remove_still_member", lang, group=repo["key"]) for repo in failed)
            return True
        if choice != "retry":
            lines.extend([i18n.t("remove_cancelled", lang), *errors])
            return False
        pending = failed
    return True


def _restart(root):
    # The launcher's existing handshake waits for this installation's tray and WebView.
    launcher = locations.portable_launcher(root)
    if launcher.resolve(strict=True) != launcher:
        raise ValueError(launcher)
    subprocess.run([launcher, "--updated", uuid.uuid4().hex], cwd=root, check=True)


def execute(root, lang, delete, *, confirmed=False, shown=None, leave=False, ask=None):
    """Uninstalls in steps; a step that fails stops it before anything is deleted, with what was done and what is
    left (lines). Every step can run again: uninstalling once more after fixing it goes on from there."""
    if confirmed is not True:
        return []
    names, keep, repos = plan(root)
    if shown is not None and shown != keep:
        raise ValueError(root)
    lines = [i18n.t("remove_keep", lang), *repos]
    stopped = False
    try:
        for key, action in (("remove_stop", lambda r: stop(locations.data_dir(r))),
                            ("remove_hooks", clean_rules), ("remove_links", clean_entries)):
            label = i18n.t(key, lang)
            said = action(root)
            lines.append("✓ " + label)
            if key == "remove_stop":
                stopped = True
                label = i18n.t("remove_leave", lang)
                if leave and not _leave_before_cleanup(root, lang, ask, lines):
                    try:
                        _restart(root)
                    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
                        lines.append(i18n.t("remove_closed", lang))
                    return lines
            elif key == "remove_hooks" and said:
                lines.extend(said)
            elif key == "remove_links":
                lines.extend(i18n.t("remove_kept_link", lang, path=path) for path in said)
        # Re-read after shutdown in case a new workspace appeared while the dialog was open.
        label = i18n.t("remove_app", lang)
        names, current, _ = plan(root)
        if current != keep:
            raise ValueError(root)
        worker(root, lang, lines=lines, names=(keep if delete is True else []) + names)
        return []
    except Exception as error:
        manual = "remove_cleanup" if stopped else "remove_manual"
        lines.append(label + " — " + i18n.t(manual, lang) + " " + str(error))
        lines.extend(i18n.t("remove_kept_link", lang, path=path) for path in getattr(error, "kept", ()))
        if stopped:
            lines.append(i18n.t("remove_closed", lang))
        lines.append(i18n.t("remove_again", lang))
        return lines


def uninstall(root):
    lang = i18n.current(locations.data_dir(root))
    def text(key):
        return i18n.t(key, lang)
    try:
        import clr
        clr.AddReference("System.Windows.Forms")
        from System.Windows.Forms import (Form, FlowLayoutPanel, FlowDirection, Label, Button,
                                          CheckBox, DialogResult, DockStyle, AutoSizeMode, TextBox, ScrollBars)
        names, keep, repos = plan(root)
        def control(cls, **properties):
            obj = cls()
            for name, value in properties.items():
                setattr(obj, name, value)
            return obj

        def ask(errors):
            dialog = control(Form, Text=text("remove_failed"), MinimizeBox=False, MaximizeBox=False)
            try:
                buttons = control(FlowLayoutPanel, WrapContents=False, AutoSize=True, Dock=DockStyle.Bottom)
                for key, result in (("remove_retry", DialogResult.Retry), ("remove_skip", DialogResult.Ignore),
                                    ("remove_cancel", DialogResult.Cancel)):
                    buttons.Controls.Add(control(Button, Text=text(key), AutoSize=True, DialogResult=result))
                details = control(TextBox, Multiline=True, ReadOnly=True, ScrollBars=ScrollBars.Vertical,
                                  Text="\r\n".join(errors), Dock=DockStyle.Fill)
                dialog.Controls.Add(details)
                dialog.Controls.Add(buttons)
                dialog.Width = max(dialog.Width, buttons.PreferredSize.Width + dialog.Width - dialog.ClientSize.Width)
                dialog.MinimumSize = dialog.Size
                result = dialog.ShowDialog()
                if result == DialogResult.Retry:
                    return "retry"
                return "skip" if result == DialogResult.Ignore else "cancel"
            finally:
                dialog.Dispose()

        form = control(Form, Text=text("tray_uninstall"), AutoSize=True, AutoSizeMode=AutoSizeMode.GrowAndShrink)
        panel = control(FlowLayoutPanel, FlowDirection=FlowDirection.TopDown, WrapContents=False,
                                AutoSize=True, Dock=DockStyle.Fill)
        form.Controls.Add(panel)
        for line in dialog_lines(root, lang, repos):
            panel.Controls.Add(control(Label, Text=line, AutoSize=True, UseMnemonic=False))
        leave = control(CheckBox, Text=text("remove_leave"), AutoSize=True, Checked=False, Enabled=can_leave(root))
        panel.Controls.Add(leave)
        delete = control(CheckBox, Text=text("remove_all") + "  " + ", ".join(keep), AutoSize=True, Enabled=bool(keep))
        panel.Controls.Add(delete)
        panel.Controls.Add(control(Button, Text=text("tray_uninstall"), AutoSize=True, DialogResult=DialogResult.OK))
        try:
            if form.ShowDialog() != DialogResult.OK:
                return 0
            delete_files, leave_groups = delete.Checked, leave.Checked
        finally:
            form.Dispose()
        with FileLock(locations.data_dir(root) / "update.lock", stale_after=None):
            lines = execute(root, lang, delete_files, confirmed=True, shown=keep, leave=leave_groups, ask=ask)
        if not lines:
            return 0
    except Exception as error:
        lines = [text("remove_manual"), str(error)]
    ctypes.windll.user32.MessageBoxW(None, "\n".join(lines), "Dot Bridge", 16)
    return 1
