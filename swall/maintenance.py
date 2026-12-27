"""Hand off confirmed updates and uninstalls to a temporary independent runtime."""
import ctypes
import json
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
from threading import Thread
import time
import uuid

from . import desktop, health, i18n, locations, startup
from .remove_portable import RECEIPT, package_names, rmtree
from .state import FileLock

# How long leaving the groups may take before the uninstall dialog says that it waits: a moment needs no word.
WAIT_SHOWN = .5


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
        else:   # what an uninstall that fails there says: its step; before anything is deleted, and after
            job.update(label=i18n.t("remove_app", lang), closed=closed_lines(root, lang),
                       partly=i18n.t("remove_partly", lang),
                       again=i18n.t("remove_again_here", lang, path=root / "Uninstall.exe"))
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
    # again. The records that name the folders above go last of all: after a stop
    # at any other file, the next uninstall must still keep those folders. So data
    # deleted whole is named by what is in it too, then itself (what came since).
    data = locations.data_dir(root)
    records = {locations.settings_file(data), data / "projects.json"}
    if locations.DATA in names:
        names += [str(item.relative_to(root)) for item in data.iterdir() if item.resolve() == item]

    def order(name):
        path = root / name
        if Path(name).parts[0] in mutable:
            return 0, name
        if path == data:
            return 4, name
        if path.is_relative_to(data):
            return (3 if path in records else 1), name
        return 2, name

    return sorted(names, key=order), sorted(map(str, protected)), [r.get("github", "") for r in config["repos"]]


def clean_rules(root, lang="zh"):
    """Takes back what this installation wrote outside its folder (install_snapshot.unmerge_all, for every kind of
    uninstall: the session hooks and the BRIDGE_ME it added, CLAUDE.local.md, the sections in the global AI files,
    the exclude lines). Raises with what is left to do by hand (the hook in settings it cannot read, parse or write;
    a file with a section it cannot read or write), so that nothing is deleted before. Returns what it did and kept,
    said at the end: a backup of the user kept because it differs from the settings, BRIDGE_ME it cannot tell is its
    own, a section the user changed, exclude lines left for files still there. None of these stops the uninstall.
    Both in lang (install_snapshot.speaking)."""
    from contextlib import redirect_stdout
    from io import StringIO
    import install_snapshot as integrations
    out = StringIO()
    with redirect_stdout(out), integrations.speaking(lang):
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


def skipped_groups(root, lang):
    """The groups leaving skips, as main.py farewell does for every group: those nothing can be pushed to however
    often it is tried (groups.write_refusal: read-only, a protocol this version only reads, a bridge not confirmed
    yet), and those whose member list, as last fetched, does not have the user. One line each, with why, in lang; none
    when config.json or state.json cannot be read (farewell says why)."""
    from .groups import group_key, write_refusal
    from .state import Store
    try:
        store, lines = Store(locations.data_dir(root)), []
        config = locations.read_config(locations.config_path(root))
        for repo in config["repos"]:
            # Its folder as main.validate_config has it, which a bridge's last scan compares.
            refusal = write_refusal(dict(repo, path=str(locations.resolve_config_value(repo["path"], root))), store)
            why = refusal[0] if refusal and refusal[1] else None
            if refusal is None and _membership(root, config, repo) == "":
                why = f"{repo['me']} 不在成员名单里"  # i18n: wire
            if why:
                lines.append(i18n.t("remove_leave_skipped", lang, group=group_key(repo),
                                    detail=i18n.diagnostic(why, lang)))
        return lines
    except (OSError, ValueError, LookupError, TypeError, AttributeError):
        return []


def dialog_lines(root, lang, repos):
    """What the uninstall dialog says it does, in its order (execute): each step, what it keeps and where its
    temporary copy goes, and the letters not pushed yet, which go with data/. Then its question (uninstall), with what
    each answer does, and the groups leaving skips."""
    lines = [str(root), *(i18n.t("remove_" + key, lang) for key in ("stop", "hooks", "links", "app", "keep")), *repos,
             i18n.t("remove_worker", lang, folder=worker_home(root, False))]
    count = pending_letters(root)
    if count:
        lines.append(i18n.tn("remove_outbox", count, lang))
    ask, leave, stay = (i18n.t(key, lang) for key in ("remove_ask", "remove_leave_info", "remove_reinstall_info"))
    return lines + [ask, leave, *skipped_groups(root, lang), stay]


def leave_groups(root, lang, ask):
    """"Leave your group chats", before anything is removed: what the uninstall scripts run for it (main.py farewell
    --leave: every group of config.json is left, the other members told), in lang. Returns what it said, to be said
    at the end; None to stop, nothing removed (one that nothing can be pushed to is skipped: skipped_groups). When a
    group could not be left (no network, the push refused, its settings changed since the last scan), ask(lines)
    shows what it said, and the user chooses: True tries again (a group left already is not told twice: farewell
    keeps a record), False uninstalls without telling the rest, None stops."""
    while True:
        try:
            result = subprocess.run([locations.bundled_python(root), "-IB", root / "main.py", "farewell", "--leave"],
                                    cwd=root, capture_output=True, timeout=600, env=dict(os.environ, DOTBRIDGE_LANG=lang),
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            said = (result.stdout + result.stderr).decode("utf-8", "replace").splitlines()
            failed = result.returncode != 0
        except (OSError, subprocess.SubprocessError) as error:
            said, failed = [str(error)], True
        said = [line for line in said if line.strip()]
        if not failed:
            return said
        answer = ask([i18n.t("remove_leave_failed", lang), *said])
        if answer is not True:
            return None if answer is None else said


def _membership(root, config, repo):
    """What the roster this device last fetched says of the user in the group (repo): "member", "left", or "" when
    they are not in it; None when it cannot be read. Nothing is fetched."""
    from . import toolrun
    from .bridgeroot import bridge_root
    from .gitio import Git
    from .parser import parse_departed, parse_roster
    try:
        git = Git(locations.resolve_config_value(repo["path"], root), create_hooks=False,
                  tools=toolrun.Tools(config, root=root))
        text = git.contracts(git.pin(repo["branch"]), bridge_root(repo)).decode("utf-8")
        if repo["me"] in parse_departed(text):
            return "left"
        return "member" if repo["me"] in parse_roster(text) else ""
    except (OSError, ValueError, LookupError, TypeError, RuntimeError, subprocess.SubprocessError):
        return None


def _told(key, lang, group, line):
    """The match of line with what main.py farewell says with key of the group; its group 1 is {detail}, if any."""
    text = re.escape(i18n.t(key, lang, group=group, sha="\1", me="\1", detail="\2"))
    return re.fullmatch(text.replace("\1", ".*").replace("\2", "(.*)"), line)


def group_lines(root, lang, said=None):
    """What became of each group of config.json, one after the other, for the end of an uninstall: left; not left,
    with why; still a member (_membership; not claimed where that is not known). said: what leaving said
    (leave_groups), None where the user is only reinstalling: nothing failed then, so a member is only said to be one.
    Of what it said, the plain result of a group gives way to its line here; anything else (a mention not sent, why
    nothing ran at all) stays."""
    from .groups import group_key
    general, told = [], {}
    try:
        config = locations.read_config(locations.config_path(root))
        repos = {group_key(repo): repo for repo in config["repos"]}
    except (OSError, ValueError, LookupError, TypeError, AttributeError):
        return list(said or ())
    rows = general
    for line in said or ():
        group = next((key for key in repos if line.startswith(f"[{key}] ")), None)
        if group is not None:
            rows = told.setdefault(group, [])   # and the lines after it, up to the next group's
        rows.append(line)
    lines = general
    for group, repo in repos.items():
        rows = told.get(group, [])
        why = next(((i, found[1]) for i, line in enumerate(rows) for key in ("grp_bye_failed", "grp_bye_skipped",
                                                                                "grp_bye_not_listed")
                    if (found := _told(key, lang, group, line))), None)
        if rows and why is None:
            plain = ("grp_bye_pushed_leave", "grp_bye_owed", "grp_bye_departed")
            lines += [i18n.t("remove_left", lang, group=group),
                      *(line for line in rows if not any(_told(key, lang, group, line) for key in plain))]
            continue
        listed = _membership(root, config, repo)
        member = "remove_member" if said is None else "remove_still_member"
        text = i18n.t({"member": member, "left": "remove_left"}.get(listed, "remove_not_left"), lang, group=group)
        if why is not None and listed == "left":   # before this: what failed now does not undo that
            lines += [text, *rows]
        elif why is not None:
            i, detail = why
            lines += [*rows[:i], i18n.t("remove_not_left_why", lang, text=text, detail=detail), *rows[i + 1:]]
        elif listed in ("member", None):   # not in the roster, or left before: nothing to say
            lines.append(text)
    return lines


def closed_lines(root, lang):
    """After a step that failed with the program closed already and nothing of it deleted."""
    return [i18n.t("remove_closed", lang, path=root / "Dot Bridge.exe"), i18n.t("remove_again", lang)]


def execute(root, lang, delete, *, confirmed=False, shown=None, leaving=()):
    """Uninstalls in steps; a step that fails stops it before anything is deleted, with what was done and what is
    left (lines), and once the program is closed, that it is and how to open it again. Every step can run again:
    uninstalling once more after fixing it goes on from there. leaving: what became of the groups (group_lines), said
    at the end."""
    if confirmed is not True:
        return []
    names, keep, repos = plan(root)
    if shown is not None and shown != keep:
        raise ValueError(root)
    lines = [*leaving, i18n.t("remove_keep", lang), *repos]
    stopped = False
    try:
        for key, action in (("remove_stop", lambda r: stop(locations.data_dir(r))),
                            ("remove_hooks", lambda r: clean_rules(r, lang)), ("remove_links", clean_entries)):
            label = i18n.t(key, lang)
            said = action(root)
            lines.append("✓ " + label)
            if key == "remove_stop":
                stopped = True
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
        return lines + (closed_lines(root, lang) if stopped else [i18n.t("remove_again", lang)])


def uninstall(root):
    """The dialog of Uninstall.exe, which the Windows apps entry runs too. It asks once whether the user leaves their
    group chats or is only reinstalling or moving to another computer (one button each; closing it uninstalls
    nothing), as the uninstall scripts do. Leaving runs while the dialog stays, its buttons off and closing it
    refused: once it takes longer than a moment (WAIT_SHOWN) with nothing asked, a line below the buttons says that
    the members are being told, and then what leaving said; a group that could not be left asks what next on top of
    it, that line hidden meanwhile."""
    lang = i18n.current(locations.data_dir(root))
    def text(key):
        return i18n.t(key, lang)
    groups = []
    try:
        import clr
        clr.AddReference("System.Windows.Forms")
        from System.Windows.Forms import (Application, Form, FlowLayoutPanel, FlowDirection, Label, Button,
                                          CheckBox, DialogResult, DockStyle, AutoSizeMode)
        names, keep, repos = plan(root)
        def control(cls, **properties):
            obj = cls()
            for name, value in properties.items():
                setattr(obj, name, value)
            return obj
        def build(lines, *controls):
            """A dialog with lines and controls below them, to show (a button's DialogResult; Cancel: closed)."""
            form = control(Form, Text=text("tray_uninstall"), AutoSize=True, AutoSizeMode=AutoSizeMode.GrowAndShrink)
            panel = control(FlowLayoutPanel, FlowDirection=FlowDirection.TopDown, WrapContents=False,
                            AutoSize=True, Dock=DockStyle.Fill)
            form.Controls.Add(panel)
            for line in lines:
                panel.Controls.Add(control(Label, Text=line, AutoSize=True, UseMnemonic=False))
            for item in controls:
                panel.Controls.Add(item)
            return form
        def button(key, result, order):
            return control(Button, Text=text(key), AutoSize=True, DialogResult=result, TabIndex=order)
        def ask(lines):
            form = build(lines, button("remove_retry", DialogResult.Retry, 1000),
                         button("remove_skip_notice", DialogResult.Ignore, 1001))
            try:
                again = form.ShowDialog()
            finally:
                form.Dispose()
            return True if again == DialogResult.Retry else False if again == DialogResult.Ignore else None
        # Enter as the dialog opens neither leaves the groups nor deletes files: "only reinstalling" comes first in
        # the tab order, below "leave".
        delete = control(CheckBox, Text=text("remove_all") + "  " + ", ".join(keep), AutoSize=True, Enabled=bool(keep),
                         TabIndex=1002)
        leave, stay = button("remove_leave", DialogResult.Yes, 1001), button("remove_reinstall", DialogResult.No, 1000)
        # Last, so that nothing above it moves when it shows.
        waiting = control(Label, AutoSize=True, UseMnemonic=False, Visible=False)
        form = build(dialog_lines(root, lang, repos), delete, leave, stay, waiting)
        left, errors, busy = [], [], []
        def leaving(sender, event):
            """"Leave" clicked (the dialog closes with its DialogResult once this returns): leave_groups runs beside
            the dialog, which keeps answering meanwhile; what it asks is shown from here, where the dialogs are."""
            asked, answers = queue.SimpleQueue(), queue.SimpleQueue()
            def run():
                try:
                    left.append(leave_groups(root, lang, lambda lines: asked.put(lines) or answers.get()))
                except BaseException as error:
                    left.append(error)
            busy.append(True)
            try:
                for item in (delete, leave, stay):
                    item.Enabled = False
                thread = Thread(target=run, daemon=True)
                thread.start()
                since = time.monotonic()
                while thread.is_alive():
                    try:
                        lines = asked.get_nowait()
                    except queue.Empty:
                        if not waiting.Visible and time.monotonic() - since >= WAIT_SHOWN:
                            waiting.Text, waiting.Visible = text("remove_leave_waiting"), True
                    else:
                        waiting.Visible = False   # it waits for the user's answer now, not for the members
                        answer = None
                        try:
                            answer = ask(lines)
                        finally:
                            answers.put(answer)
                        since = time.monotonic()   # leaving again (retry), or about to end
                    Application.DoEvents()
                    thread.join(.05)
                if waiting.Visible and isinstance(left[0], list):
                    waiting.Text = "\n".join(left[0])
            except BaseException as error:
                errors.append(error)
            finally:
                busy.clear()
                form.DialogResult = DialogResult.Yes   # again: a close refused meanwhile has set it to None
        def closing(sender, event):
            if busy:   # what is pushed is pushed: leaving goes on to the end
                event.Cancel = True
        leave.Click += leaving
        form.FormClosing += closing
        try:
            answer, delete_files = form.ShowDialog(), delete.Checked
        finally:
            form.Dispose()
        if errors:
            raise errors[0]
        if answer != DialogResult.Yes and answer != DialogResult.No:
            return 0
        said = None
        if answer == DialogResult.Yes:
            said = left[0] if left else leave_groups(root, lang, ask)
            if isinstance(said, BaseException):
                raise said
            if said is None:
                return 0
        groups = group_lines(root, lang, said)
        with FileLock(locations.data_dir(root) / "update.lock", stale_after=None):
            lines = execute(root, lang, delete_files, confirmed=True, shown=keep, leaving=groups)
        if not lines:
            return 0
    except Exception as error:
        lines = [*groups, text("remove_manual"), str(error)]
    ctypes.windll.user32.MessageBoxW(None, "\n".join(lines), "Dot Bridge", 16)
    return 1
