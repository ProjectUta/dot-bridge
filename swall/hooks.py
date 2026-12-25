"""What this installation writes into the user's folders and the user's global AI files, in one place.

- A group's working folder, and a remote group's (remote: with all the hooks, while this computer is in the group):
  its .claude/settings.local.json gets the Claude Code hooks (install_snapshot.HOOK_EVENTS)
  and env.BRIDGE_ME, with two switches: the letter reminder is the session report at SessionStart (with BRIDGE_ME);
  the hooks for running sessions (install_snapshot.RUNNING: recording the session at SessionStart, taking in
  handoffs at UserPromptSubmit, forgetting the session at SessionEnd, waking it at FileChanged when the folder's bell
  rings, allowing at PermissionRequest what a remote message itself needs, swall.session_inbox) go in only with the reminder, once the user ticks them in the handoff dialog (the
  working folder card has the same tick, to turn them off), and turning the reminder off takes all of them out
  (install_snapshot.merge_settings merges them,
  unmerge_settings and reclaim_identity take them back, with the rules written there). On Windows Claude Code starts
  each without a shell; for one too old for that each is written for the shell it runs hooks in
  (install_snapshot.hook_shell: Git Bash where it finds one, else PowerShell;
  where that cannot be told, a hook already there keeps its shell: keeps_shells),
  found again whenever they are written and, for those written for a shell, each time Dot Bridge starts (startup: one
  written for another shell is not in the current form). Its CLAUDE.local.md gets a section of handoff instructions.
  A folder a device card was continued in gets the same section.
- The global instruction files of the AI tools (Claude Code's CLAUDE.md, Codex CLI's AGENTS.md, Antigravity's
  GEMINI.md, under the home folder) get the same section.

This module is the only way in for everyone else (the installer, adding a group, creating a bridge, linking,
changing and unlinking a working folder, leaving a group, continuing a device card, the settings, starting, every
kind of uninstall, switching the analysis backend, moving a portable install folder):

- Kept out of Git. What goes into a working folder carries this device's paths and the account; the folder is a
  clone of the group's repository, where a commit would push them to everyone. Before anything is written, the
  repository's own exclude file (``git rev-parse --git-path info/exclude``: the common one of a linked worktree, the
  submodule's own, under the superproject's .git/modules, of a submodule) gets a line for each file, only the lines
  it does not have yet; taking back removes only those lines, and only once no recorded folder reading the same file
  (the worktrees of one repository share it, with the same lines) still has a file they keep out. A file the folder
  had before this installation first wrote into it is the user's: once nothing of this installation's is left in it,
  its line goes too, and git status shows it as it did before (existed). A file Git already
  tracks is never written into (``git ls-files``, letter case as Git compares it; an exclude does not hide a tracked
  file): installing refuses with the code ``workdir_tracked`` and says why. Taking back still cleans it.
- Recorded. data/hook_folders.json lists each folder written into (the install folder as the hook spells it, another
  spelling of it, through a link or from before a portable folder was moved, stays recognised; the exclude file, the
  lines the folder needs there and those this installation added; the CLAUDE.local.md section) and each global file
  written into. Unlinking, changing the folder, leaving the group, turning a setting off and uninstalling take
  back the same things by it, also from a folder no longer linked to any group. Paths inside a portable install
  folder are kept relative to it (portable.paths), so the records follow the folder when it is moved.
- No new hook without the user. The hook goes into a folder that does not have it only when it is linked (the
  reminder tick of the working folder card, of the setup wizard's link dialog or of the handoff dialog's folder row;
  adding a group or creating a bridge: when the analysis backend is Claude), the tick is turned on, or the first
  start of an installed version puts back a recorded reminder that is still switched on (startup: once a version,
  each folder logged; the hook may have gone with a lost or restored settings file); the hooks for
  running sessions only by the handoff dialog's tick, never by upgrading, installing, starting or switching the
  backend (those keep them where the one taking handoffs in is there). Upgrading, starting and switching the
  analysis backend keep the hooks that are there: installing and upgrading write a hook that is there again in the
  current form (keys the user added to it stay), starting and switching the backend leave one already in the current
  form as it is (with what the user set on it, and their BRIDGE_ME) and write only an older one (or one from before
  the install folder moved) again; but for that first start, a folder without them stays without them, also when the
  user took them out by hand; and one whose hook the user added commands of their own to always does (then it is
  theirs).
- The sections by default (project_instructions, global_instructions in the settings: both on unless the user turned
  them off; nothing is written while the settings cannot be read, as they may say off). Every linked working folder
  and every folder a card was continued in gets one, and while there is a group or another device to hand off to, so
  does the global file of each AI tool installed here (its folder is there), one installed later included. Starting,
  upgrading, a language or roster change write them again with what they say now (reconcile). The user is told: the
  setup wizard has both switches; after an upgrade the first global files written by themselves are named in one
  notice (tell); turned on by hand from off, the window shows first what goes where (preview_globals). Before a
  global file is changed a copy of it is kept in the data folder (BACKUPS).
- The user's hand on a section counts. Each is recorded with its digest. One they took out stays out, until its
  switch is turned off and on or the folder is linked or continued in again. One they changed is neither written
  over nor taken out (LeftAlone); the settings name its file, and so does uninstalling at the end, which it does not
  stop. A section recorded without a digest (by an older version) is known by its build, never by its words, which
  each version may say differently (_script).
- One section a file. Another installation's section (the program its commands run is there) is left to that one. One
  whose program is gone is nobody's: this installation takes it over.
- Only on this device. The sections name the groups' repositories and this device's folders, so none goes where Git
  would take it along: CLAUDE.local.md as above, a global file that is in a repository (dotfiles kept in Git) only
  while Git ignores it, none in a repository Dot Bridge's Git does not read (_section_repository). Where that has
  changed since, the section is taken out again. The send preview stops this device's paths in a letter (send).
- What only the user wrote is never changed: their own settings, hooks and backups, their own text around a section.
  A .claude folder made for the settings goes with them when nothing else is left in it.
"""
from contextlib import ExitStack, contextmanager, redirect_stdout, suppress
from io import StringIO
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import stat
import sys
import tempfile
import threading

import install_snapshot as installer

from . import locations
from .executable import ROOT
from .remove_portable import unlink

REGISTRY = "hook_folders.json"   # in the data folder
EVENTS = tuple(event for event, _ in installer.HOOK_EVENTS)
FILES = (".claude/settings.local.json", ".claude/settings.local.json.bak")
RULES = "CLAUDE.local.md"
GLOBAL_NAMES = ("CLAUDE.md", "AGENTS.md", "GEMINI.md")
BEGIN = "<!-- BEGIN Dot Bridge -->"
END = "<!-- END Dot Bridge -->"
BLOCK = re.compile(r"^" + re.escape(BEGIN) + r"\r?\n.*?^" + re.escape(END) + r"(?:\r?\n|\Z)", re.M | re.S)
# The commands of a section, by its line (render): what follows this installation's main.py in each.
COMMANDS = {4: "handoff --to DEVICE --stdin", 5: "handoff --confirm PREVIEW_HASH", 6: "send-status TASK_ID",
            9: "send --group KEY --body-stdin", 10: "send --confirm PREVIEW_HASH"}
BACKUPS = "instructions-backup"   # in the data folder: the global files as they were (_back_up)
COMMENT = "# Dot Bridge: this device's AI settings, never to be committed"
# What versions before this one recorded their sections in, and the exclude block they wrote: read once, then folded
# into the registry.
OLD_INDEX = ("device_rules.json", "global_rules.json")
OLD_EXCLUDE = ("# BEGIN Dot Bridge", "/" + RULES, "# END Dot Bridge")
TRACKED = ("Git 已跟踪该文件夹的 .claude/settings.local.json 或其备份，Dot Bridge 不往里写，免得本机路径和账号被提交进群仓库。"  # i18n: wire
           "请先让 Git 不再跟踪它（git rm --cached），或关掉信件提醒")
GIT_MISSING = "找不到可用的 Git，无法确认该文件夹的设置不会进 Git"  # i18n: wire
NOT_IGNORED = "该文件夹的 .gitignore 让 Git 不忽略 Dot Bridge 要写的文件，Dot Bridge 不往里写，免得本机路径和账号被提交进群仓库"  # i18n: wire

_held = threading.local()


@contextmanager
def _guard(root, data=None):
    """The registry's lock across processes (the window, a scan, the command line), taken once per thread; in the data
    folder (the installation's, unless another is given)."""
    if getattr(_held, "depth", 0):
        _held.depth += 1
        try:
            yield
        finally:
            _held.depth -= 1
        return
    from .state import _mutex
    with _mutex((Path(data) if data is not None else locations.data_dir(root)) / ".hooks.guard"):
        _held.depth = 1
        try:
            yield
        finally:
            _held.depth = 0


def configured(root, value):
    """A path from config.json as Dot Bridge reads it: variables and ~ expanded, relative to the install folder
    (swall.locations.resolve_config_value)."""
    return locations.resolve_config_value(value, root)


def workdir(entry, root=ROOT):
    """The folder where this installation writes for a group: its working folder; for an old whole-repository
    group without the workdir key, its own clone (older versions wrote there). None when there is none."""
    value = entry.get("workdir")
    if "workdir" not in entry and entry.get("scope") != "bridge":
        value = entry.get("path")
    if not isinstance(value, str) or not value.strip():
        return None
    return configured(root, value)


def settings_path(entry, root=ROOT):
    """The Claude settings this installation writes for a group, the same file every reader of BRIDGE_ME reads."""
    folder = workdir(entry, root)
    return None if folder is None else folder / ".claude" / "settings.local.json"


def legacy_hook_target(entry):
    """The card can change an older group's own clone only when it can verify its GitHub origin."""
    return ("workdir" not in entry and entry.get("scope") != "bridge"
            and bool(entry.get("github") and entry.get("path")))


def commands(root, folder):
    """The commands of the hooks this installation writes into folder, by event."""
    return {event: [installer.hook_command(Path(root), Path(folder), sub) for sub in subs]
            for event, subs in installer.HOOK_EVENTS}


def parse(command, roots):
    """(install folder, extended) of a hook command that runs some installation's session report."""
    return installer._report_hook(command, tuple(roots))


def wanted(config, data):
    """Whether a folder linked without the user saying so (adding a group, creating a bridge, the card before its
    tick is changed) gets the hook: when the analysis backend is Claude."""
    from . import backends
    try:
        return backends.selection(config, data)[0] == "claude"
    except (OSError, ValueError):
        return False


def wanted_in(root, config, data, folder):
    """wanted, for one folder: one that other groups are linked to already keeps what it has, on or off (its tick)."""
    if any(row.get("workdir") for row in kept_by(root, config, folder)):
        return active(root, folder)
    return wanted(config, data)


def remote(data):
    """The folders of the remote groups this computer is in (remote_groups), as entries like a chat group's: their open
    sessions take in the messages of the user's other computers by the same hooks."""
    from .state import read_json
    try:
        state = read_json(Path(data) / "state.json", {}) or {}
        repo = state["devices"]["repo"]
        return [dict(workdir=row["folder"], me=repo["key"].split("/")[0])
                for row in state["remote"]["bindings"].values() if row["me"] == repo["me"]]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return []


def kept_by(root, config, folder, leaving=None):
    """The groups other than leaving that what this installation wrote into folder is for: those that work there
    (locations.linked_groups), but for an old whole-repository group whose user linked another folder, or none
    (workdir); and the remote groups there."""
    target = Path(folder).resolve()
    return [row for row in [*locations.linked_groups(config, folder, root), *remote(locations.data_dir(root))]
            if row is not leaving and workdir(row, root) == target]


def _key(folder):
    return os.path.normcase(os.path.normpath(str(folder)))


def registry(root):
    return locations.data_dir(root) / REGISTRY


def _valid_folder(r):
    return (isinstance(r, dict) and isinstance(r.get("folder"), str) and isinstance(r.get("roots"), list)
            and isinstance(r.get("lines"), list) and isinstance(r.get("needs", []), list)
            and isinstance(r.get("existed", []), list)
            and all(isinstance(v, str) for v in r["roots"] + r["lines"] + r.get("needs", []) + r.get("existed", []))
            and (r.get("exclude") is None or isinstance(r["exclude"], str))
            and (r.get("rules") is None or isinstance(r["rules"], dict)))


def _document(root):
    """{"folders": [...], "globals": [...]}: empty when there is nothing; None when the registry cannot be read (then
    it is not written either, and nothing is taken as recorded). What older versions recorded in their own index
    files is folded in (the next save removes those files)."""
    path = registry(root)
    try:
        data = installer.portable_paths(path, json.loads(path.read_bytes().decode("utf-8-sig"),
                                                         parse_constant=installer.invalid_constant), True)
    except FileNotFoundError:
        data = {"folders": [], "globals": []}
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(data, dict):
        return None
    rows, globals_ = data.get("folders", []), data.get("globals", [])
    if (not isinstance(rows, list) or not all(_valid_folder(r) for r in rows) or not isinstance(globals_, list)
            or not all(isinstance(g, dict) and isinstance(g.get("path"), str) for g in globals_)):
        return None
    _fold_old(root, rows, globals_)
    return {"folders": rows, "globals": globals_}


def _fold_old(root, rows, globals_):
    """The sections and exclude block an older version recorded in data/device_rules.json and global_rules.json, as
    records of this registry: its CLAUDE.local.md sections and the exclude block it added (taken back with the
    folder), the global files it wrote into."""
    from .state import read_json
    data = locations.data_dir(root)
    try:
        old = read_json(data / OLD_INDEX[0], {})
        old_globals = read_json(data / OLD_INDEX[1], {})
    except (OSError, ValueError):
        return
    for folder, row in (old.items() if isinstance(old, dict) else ()):
        if not isinstance(row, dict) or not isinstance(folder, str):
            continue
        rec = record(rows, folder)
        if rec is None:
            rec = dict(folder=folder, group=None, roots=[], exclude=None, lines=[], needs=[], on=False, merged=False)
            rows.append(rec)
        if rec.get("rules") is None:
            if row.get("unlinked"):   # the user unlinked a folder a card was continued in: none there
                rec["rules"] = dict(unlinked=True)
                continue
            rec["rules"] = dict(separator=row.get("separator", ""), created=bool(row.get("created")),
                                written=not row.get("failed") or "created" in row)
        if "join" in row and isinstance(row.get("exclude"), str) and not rec.get("exclude"):
            rec.update(exclude=row["exclude"], lines=list(OLD_EXCLUDE), needs=[OLD_EXCLUDE[1]])
            if row["join"]:
                rec["joined"] = True
            if not row.get("created"):
                rec["existed"] = [OLD_EXCLUDE[1]]   # the user's own CLAUDE.local.md: its block goes with the section
        elif isinstance(row.get("exclude"), str) and not rec.get("exclude"):
            rec.update(exclude=row["exclude"], needs=[OLD_EXCLUDE[1]])
    known = {_key(g["path"]) for g in globals_}
    for path, row in (old_globals.items() if isinstance(old_globals, dict) else ()):
        if isinstance(path, str) and isinstance(row, dict) and _key(path) not in known:
            globals_.append(dict(path=path, separator=row.get("separator", ""), created=bool(row.get("created")),
                                 written=not row.get("failed") or "created" in row))


def load(root):
    """The folder records: an empty list when there are none; None when the registry cannot be read."""
    document = _document(root)
    return None if document is None else document["folders"]


def record(rows, folder):
    key = _key(folder)
    return next((r for r in rows or () if _key(r["folder"]) == key), None)


def _comment(line):
    return line.startswith("#")


def _needs(rec):
    """The exclude lines a record's folder needs (whoever added them): one for each file written there."""
    return rec.get("needs") or [line for line in rec["lines"] if not _comment(line)]


def _restore(path, original):
    if original is None:
        path.unlink(missing_ok=True)
    elif not path.exists() or path.read_bytes() != original:
        installer.write_settings_file(path, original)


def _keep(rollback, path):
    if rollback is not None:
        rollback.callback(_restore, path, path.read_bytes() if path.is_file() else None)


def _save(root, rows, rollback=None, globals_=None):
    path = registry(root)
    if globals_ is None:
        document = _document(root)
        globals_ = [] if document is None else document["globals"]
    _keep(rollback, path)
    data = locations.data_dir(root).resolve()   # unlink goes through no link; one may lead to the install folder
    for name in OLD_INDEX:
        _keep(rollback, data / name)
        unlink(data / name, missing_ok=True)   # folded into this registry
    if not rows and not globals_:
        unlink(data / path.name, missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    value = installer.portable_paths(path, {"folders": rows, "globals": globals_}, False)
    content = (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")
    if not path.is_file() or path.read_bytes() != content:   # starting changes nothing most times: no write
        installer.write_settings_file(path, content)


def aliases(root, folder):
    """The install folder as hooks written into folder spell it (recorded when they were written)."""
    rec = record(load(root), folder)
    return tuple(Path(r) for r in rec["roots"]) if rec else ()


def present(root, folder, extra=()):
    """Whether folder's settings may hold this installation's hook: the text names one of its commands (any
    spelling of the install folder recorded, the current or the older form), as written or escaped as JSON (on
    Windows in either case). Read through a link if it is one, never written. A file that cannot be read may."""
    path = Path(folder) / ".claude" / "settings.local.json"
    try:
        if not path.is_file():
            return False
        text = path.read_bytes().decode("utf-8-sig", "replace").replace("\\/", "/")
    except OSError:
        return True
    roots = (Path(root), Path(root).resolve(), *aliases(root, folder), *extra)
    try:
        hooks = json.loads(text)["hooks"]
        groups = [group for event in EVENTS for group in hooks.get(event, ())]
        found = [installer._command_text(entry) for group in groups for entry in group["hooks"]]
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        found = None
    forms, searched = installer._hook_texts(Path(root), Path(folder), roots[2:], found is not None), text
    if os.name == "nt":
        searched, forms = text.casefold(), {form.casefold() for form in forms}
    if any(form in searched for form in forms):
        return True
    if found is None:
        return False
    # Another form merging takes for this installation's (python main.py session-report written by hand, as older
    # instructions had it): a hook of this installation's main.py, under any of the events.
    return (any(installer._hook_call(command, roots)[0] in roots for command in found if command)
            or any(installer._watch_root(group) in roots for group in groups))


def active(root, folder, sub=installer.REPORT):
    """Whether the hook in folder's settings is on: this installation's hook as it writes it (any spelling of the
    install folder recorded, the current or the older form), not one the user added commands to (taking back leaves
    that one, so it is the user's). sub: which of the hooks (its main.py subcommand). The session report says the
    reminder is on: the working folder card's tick, and what upgrading keeps; handoff-inbox, whether the hooks for
    running sessions are on, so that a running session there can take a handoff in (the handoff dialog, the card's
    second tick, what upgrading keeps of them). Settings that cannot be read or parsed: the report as present (they
    may hold it), the others off (Claude Code runs no hook from such a file: no session there takes a handoff in)."""
    event = next(event for event, subs in installer.HOOK_EVENTS if sub in subs)
    path = Path(folder) / ".claude" / "settings.local.json"
    try:
        if not path.is_file():
            return False
        settings = json.loads(path.read_bytes().decode("utf-8-sig"), parse_constant=installer.invalid_constant)
    except (OSError, ValueError, RecursionError):
        return sub == installer.REPORT and present(root, folder)
    try:
        found = [installer._command_text(entry) for group in settings["hooks"][event] for entry in group["hooks"]]
    except (KeyError, TypeError):
        return False
    roots = (Path(root), Path(root).resolve(), *aliases(root, folder))
    commands = installer._hook_forms(Path(root), Path(folder), roots[2:])[sub]
    for command in filter(None, found):
        target, called, extended = installer._hook_call(command, roots)
        if installer._same_command(command, commands) or (called == sub and target in roots and not extended):
            return True
    return False


def takes_handoffs(root, folder):
    """Whether a session running in folder can take a handoff in (the handoff dialog's gate, the working folder card's
    second tick): the hooks for running sessions on (the one taking handoffs in, active) with the reminder (the
    session report, active). They go in only with it, and only where it is does starting write them again (Git Bash
    installed or removed, a portable install folder moved): without it they may run a Python or a shell no longer
    there, so they count as off, and the dialog's tick, offered again, writes all of them as they are written now."""
    return active(root, folder) and active(root, folder, installer.HANDOFF)


def keeps_shells(root):
    """Whether the hooks already in a folder keep the shell they are written for when they are written again (only
    the install folder as it is now and the current form change): where it cannot be told whether Claude Code finds
    a Git Bash (install_snapshot.git_bash: NOT_SURE), a hook that works stays one that works. New ones follow
    install_snapshot.hook_shell (PowerShell then). Every write (install) and the start's check (current) ask here."""
    return not installer.hook_shell_sure(root)


def current(root, folder):
    """Whether each of this installation's hooks in folder's settings (not one the user added commands to) is already
    the one it writes now: this install folder as it is spelled now, the current form, for the shell Claude Code
    would run it in now (install_snapshot.hook_shell: none on Windows; for an older Claude Code, Git Bash installed or
    removed since makes it another), and none of them missing (the session report; the five for running sessions where
    the one taking handoffs in is there: a stray one of them without it counts for nothing, as merging leaves it), the
    one that wakes a session under the matcher that names the folder's bell now. Then keeping what is there changes
    nothing in the file (what the user set on the hooks, the groups they are in, their BRIDGE_ME). False when there is
    none, or the settings cannot be read or parsed."""
    path = Path(folder) / FILES[0]
    try:
        hooks = json.loads(path.read_bytes().decode("utf-8-sig"), parse_constant=installer.invalid_constant)["hooks"]
        if not isinstance(hooks, dict):
            return False
    except (OSError, ValueError, RecursionError, KeyError, TypeError):
        return False
    root, folder = Path(root), Path(folder)
    roots = (root, root.resolve(), *aliases(root, folder))
    forms = installer._hook_forms(root, folder, roots[2:])
    if installer._no_shell_there(hooks, roots):   # Claude Code was asked when that was written, not at each start
        shell, keep = installer.NO_SHELL, False
    else:
        shell, keep = installer.hook_shell(root), keeps_shells(root)
    running = installer._running_there(hooks, forms, roots)
    found = set()
    if running:   # WAKE's groups have matchers: as written now when merging leaves them as they are
        groups = hooks.get("FileChanged", [])
        try:
            merged, _ = _quiet(installer._merge_wake, groups, root, folder, forms, roots, path, shell, keep)
        except (ValueError, TypeError):
            return False
        if merged != groups:
            return False
        found.add(installer.WAKE)
    for event, subs in installer.HOOK_EVENTS:
        if installer.WAKE in subs:
            continue
        groups = hooks.get(event)
        for group in groups if isinstance(groups, list) else ():
            entries = group.get("hooks") if isinstance(group, dict) else None
            for entry in entries if isinstance(entries, list) else ():
                command = installer._command_text(entry)
                target, sub, extended = installer._hook_call(command, roots)
                mine = next((s for s in subs if installer._same_command(command, forms[s])), None)
                if mine is None and sub in subs and target in roots and not extended:
                    mine = sub
                if mine is None or (mine in installer.RUNNING and not running):
                    continue
                now = installer.hook_entry(root, folder, mine, installer.entry_shell(entry) if keep else shell)
                if not installer._same_form(entry, now):
                    return False
                found.add(mine)
    if running and installer.PERMIT not in found and not installer.knows_file_changed(root):
        found.add(installer.PERMIT)   # left out, as merging does
    return {installer.REPORT, *(installer.RUNNING if running else ())} <= found


def _pattern(prefix, name):
    # A pattern of the exclude file anchored at the work tree's top: the folder's place in it, then the file.
    text = prefix + name
    for char in "\\*?[!#":
        text = text.replace(char, "\\" + char)
    return "/" + text


def _git(folder, root):
    from . import toolrun
    from .gitio import Git
    tools = toolrun.Tools(root=Path(root), repos=(Path(folder).resolve(),)) if root is not None else None
    return Git(folder, create_hooks=False, tools=tools)


def repository(folder, root=None, names=FILES):
    """(exclude file, its lines for names, which of names Git tracks) for folder, from Git: the Git of the
    installation at root (its configuration, its private Git; the installer runs this from the folder it installs
    from). The exclude file is None when folder is not in a Git work tree (then nothing can be committed from it).
    Raises OSError when there is no usable Git."""
    from .gitio import GitError
    try:
        git = _git(folder, root)
        # Two short answers: read with a bound, as every Git output Dot Bridge reads.
        found = git.run("rev-parse", "--show-prefix", "--git-path", "info/exclude", check=False, max_output=65536)
        if found.returncode != 0:
            return None, [], set()
        prefix, path = (found.stdout.decode("utf-8", "surrogateescape").splitlines() + ["", ""])[:2]
        lines = [_pattern(prefix, name) for name in names]
        # The tracked files these lines name, compared as Git compares names here: a pathspec is literal (Dot
        # Bridge's Git environment), so a file tracked as .Claude/Settings.local.json would be missed; an exclude
        # pattern follows core.ignorecase, and on Windows and macOS the folder is one where case does not count.
        fold = ("-c", "core.ignorecase=true") if os.name == "nt" or sys.platform == "darwin" else ()
        tracked = git.run(*fold, "ls-files", "-z", "--cached", "--ignored", *("--exclude=" + line for line in lines),
                          check=False, max_output=65536)
    except (GitError, ValueError, PermissionError, FileNotFoundError) as error:
        raise OSError(GIT_MISSING) from error
    if not path:
        return None, [], set()
    if tracked.returncode != 0:
        raise OSError(GIT_MISSING)
    seen = {os.fsdecode(name).replace("\\", "/").casefold() for name in tracked.stdout.split(b"\0") if name}
    exclude = Path(path) if Path(path).is_absolute() else Path(folder) / path
    return exclude.resolve(), lines, {name for name in names if name.casefold() in seen}


def _ignored(folder, root, names):
    """Whether Git now ignores each of names in folder (a .gitignore of the repository can bring back what the exclude
    file leaves out: then nothing is written there). Raises OSError when there is no usable Git."""
    from .gitio import GitError
    try:
        git = _git(folder, root)
        return all(git.run("--no-literal-pathspecs", "check-ignore", "-q", "--no-index", "--", name,
                           check=False, max_output=65536).returncode == 0 for name in names)
    except (GitError, ValueError, PermissionError, FileNotFoundError) as error:
        raise OSError(GIT_MISSING) from error


def _add_lines(path, lines, rollback):
    """Append to the exclude file those of lines it does not have, after a comment saying whose they are. Returns
    (the lines added, whether a line break went in before them: the file did not end with one)."""
    try:
        original = path.read_bytes()
    except FileNotFoundError:
        original = None
    have = {line.rstrip(b"\r") for line in (original or b"").split(b"\n")}
    missing = [line for line in lines if line.encode("utf-8") not in have]
    if not missing:
        return [], False
    added = ([] if COMMENT.encode("utf-8") in have else [COMMENT]) + missing
    text = original or b""
    joined = bool(text) and not text.endswith(b"\n")
    if joined:
        text += b"\n"
    _keep(rollback, path)
    path.parent.mkdir(parents=True, exist_ok=True)
    installer.write_settings_file(path, text + "".join(line + "\n" for line in added).encode("utf-8"))
    return added, joined


def _drop_lines(path, lines, joined=False):
    """Take out of the exclude file the lines this installation added (each once), nothing else. joined: the line
    break added before them goes too, when nothing but them followed it (the file is as it was)."""
    if not lines or not path.is_file():
        return
    rows = path.read_bytes().split(b"\n")
    left = [line.encode("utf-8") for line in lines]
    kept, last = [], None
    for index, row in enumerate(rows):
        if row.rstrip(b"\r") in left:
            left.remove(row.rstrip(b"\r"))
            last = index
            continue
        kept.append(row)
    if last is None:
        return
    content = b"\n".join(kept)
    if joined and content.endswith(b"\n") and not any(row.strip() for row in rows[last + 1:]):
        content = content[:-1]
    installer.write_settings_file(path, content)


def _release(rows, rec, lines, rollback=None, joined=False):
    """Lines of rec's exclude file that rec added and its folder no longer needs (the files they keep out of Git are
    gone from it): each goes to another record of the same exclude file whose folder still has the file it keeps
    out (the worktrees of one repository share the file, and the same line serves them all), else out of the file.
    The comments, and the line break added before them (joined), go with the last of this installation's lines
    there. rows is changed in place; the caller saves it."""
    if not rec.get("exclude") or not lines:
        return
    same = [r for r in rows if r is not rec and r.get("exclude") and _key(r["exclude"]) == _key(rec["exclude"])]
    drop = []
    comments = [line for line in lines if _comment(line)]
    for line in lines:
        if _comment(line):
            continue
        heir = next((r for r in same if line in _needs(r) and _holds(r, line)), None)
        if heir is None:
            drop.append(line)
        elif line not in heir["lines"]:
            heir["lines"].append(line)
    if comments:
        heir = next((r for r in same if any(not _comment(line) for line in r["lines"])), None)
        if heir is None:
            drop += comments
        else:
            for line in reversed(comments):
                if line not in heir["lines"]:
                    heir["lines"].insert(0, line)
            heir["joined"] = bool(heir.get("joined") or joined)
    if drop:
        path = Path(rec["exclude"])
        _keep(rollback, path)
        _drop_lines(path, drop, joined and any(_comment(line) for line in drop))


def _quiet(call, *args, **kwargs):
    """Run an installer function, its notes (printed for the installer's console) returned instead of printed:
    the command line prints JSON."""
    out = StringIO()
    with redirect_stdout(out):
        result = call(*args, **kwargs)
    return result, [line for line in out.getvalue().splitlines() if line.strip()]


def _note(rows, rec, root, exclude, lines, added, joined, rollback, there=()):
    """After writing into rec's folder: the install folder's spelling, the exclude file, the lines the folder needs
    there and those added for it, and which of the files they name the folder had before this installation first
    wrote them (there: the lines whose files were there just before this write). A folder now in another repository,
    or in none, lets go of its old lines."""
    if str(root) not in rec["roots"]:
        rec["roots"].append(str(root))
    where = None if exclude is None else str(exclude)
    if rec.get("exclude") and (where is None or _key(rec["exclude"]) != _key(where)):
        # The folder is in another repository now, or none: its lines in the old exclude file go, as on forgetting.
        _release(rows, rec, rec["lines"], rollback, bool(rec.get("joined")))
        rec["lines"] = []
        rec["needs"] = []
        rec.pop("joined", None)
    needs = rec.get("needs") or []
    # A file gone since the last merge and recreated now is no longer a pre-existing user file.
    existed = [line for line in rec.get("existed", []) if line in needs and (line not in lines or line in there)] + [
        line for line in lines if line not in needs and line in there]
    rec.update(exclude=where, needs=needs + [line for line in lines if line not in needs] if where else [],
               lines=rec["lines"] + [line for line in added if line not in rec["lines"]])
    if existed and where:
        rec["existed"] = existed
    else:
        rec.pop("existed", None)
    if joined:
        rec["joined"] = True


def _mentions(rec, path):
    """Whether a file of rec's folder still holds something of this installation's: CLAUDE.local.md its section; the
    settings or their backup a command naming the install folder (any spelling recorded), this installation's hook
    or one the user added commands to. A file that cannot be read may."""
    try:
        text = path.read_bytes().decode("utf-8-sig", "replace")
    except OSError:
        return True
    if path.name == RULES:
        return BEGIN in text or END in text
    roots = {form for root in rec["roots"] for form in (str(Path(root)), Path(root).as_posix())}
    if not roots:
        return True
    text = text.replace("\\/", "/").replace("\\\\", "\\")
    if os.name == "nt":
        text, roots = text.casefold(), {form.casefold() for form in roots}
    return any(form in text for form in roots)


def _holds(rec, line):
    """Whether an exclude line must stay for rec's folder: the file it keeps out of Git is there, and is not one the
    folder had before this installation first wrote it (existed) with nothing of this installation's left in it (then
    it is the user's as it was, and shows in git status as it did before)."""
    path = _file(rec["folder"], line)
    if not path.exists():
        return False
    return line not in rec.get("existed", ()) or _mentions(rec, path)


def install(root, folder, me, *, group=None, preview=False, rollback=None, keep_me=False, running=None):
    """Write the hook and BRIDGE_ME into folder's settings (merge_settings), kept out of Git and recorded. running:
    the hooks for running sessions too (the user's tick); None keeps them as they are (written again where they are).

    Returns the notes. Raises ValueError coded workdir_tracked when Git tracks the settings or their backup or a
    .gitignore brings either back, workdir_settings when they cannot be merged (what to merge by hand in its notes),
    OSError when there is no Git to check with. A preview checks and writes nothing. rollback (an ExitStack) puts back
    the settings, their backup, the exclude file and the records. keep_me: a BRIDGE_ME of another value already there
    stays (rewriting the hook in the current form, as keeping what is there does). The hooks written with another
    spelling of the install folder recorded for folder (aliases: through a link, before a portable folder moved) are
    this installation's, written again where they are, not doubled."""
    from . import i18n
    root, folder = Path(root), Path(folder)
    exclude, lines, tracked = repository(folder, root)
    if tracked:
        raise i18n.coded(ValueError(TRACKED), "workdir_tracked")
    spellings = aliases(root, folder)
    if preview:
        result, notes = _quiet(installer.merge_settings, root, folder, me, True, keep_me=keep_me, running=running,
                               aliases=spellings, keep_shells=keeps_shells(root))
        if result == "Claude 设置需要手动合并":  # i18n: wire
            error = i18n.coded(ValueError("Claude 设置无法自动合并，请检查 settings.local.json"), "workdir_settings")
            error.notes = notes + [result]   # for the installer's console: what to merge by hand
            raise error
        return notes + [result]
    with _guard(root):
        path = folder / ".claude" / "settings.local.json"
        made = not os.path.lexists(path.parent)   # then the .claude folder is this installation's, to go with the files
        if rollback is not None:
            if made:
                rollback.callback(lambda: path.parent.rmdir() if path.parent.is_dir() and not any(path.parent.iterdir())
                                  else None)
            for item in (path, path.with_name("settings.local.json.bak"), installer.identity_records(root)):
                _keep(rollback, item)
        rows = load(root)
        there = [line for line in lines if os.path.lexists(_file(folder, line))]
        added, joined = ([], False) if exclude is None else _add_lines(exclude, lines, rollback)
        try:
            # Both names: the backup holds the settings as they were (an older hook, BRIDGE_ME), and a .gitignore can
            # bring back one of them only (!*.bak).
            if exclude is not None and not _ignored(folder, root, FILES):
                raise i18n.coded(ValueError(NOT_IGNORED), "workdir_tracked")
        except (OSError, ValueError):
            if added:
                _drop_lines(exclude, added, joined)
            raise
        result, notes = _quiet(installer.merge_settings, root, folder, me, False, keep_me=keep_me, running=running,
                               aliases=spellings, keep_shells=keeps_shells(root))
        if result == "Claude 设置需要手动合并":  # i18n: wire
            if added:
                _drop_lines(exclude, added, joined)
            error = i18n.coded(ValueError("Claude 设置无法自动合并，请检查 settings.local.json"), "workdir_settings")
            error.notes = notes + [result]   # for the installer's console: what to merge by hand
            raise error
        if rows is None:
            return notes + [result]
        rec = record(rows, folder)
        if rec is None:
            rec = dict(folder=str(folder), group=group, roots=[], exclude=None, lines=[], needs=[])
            rows.append(rec)
        _note(rows, rec, root, exclude, lines, added, joined, rollback, there)
        rec.update(group=group or rec.get("group"), on=True, merged=True)
        if made and path.parent.is_dir():
            rec["made_dir"] = True
        _save(root, rows, rollback)
        return notes + [result]


def _file(folder, line):
    for name in (FILES[1], RULES, FILES[0]):   # the backup first: its name is the settings file's and more
        if line.endswith(name):
            return Path(folder) / name
    return Path(folder) / FILES[0]


def _settle(rows, rec, rollback=None, *, keep=None):
    """The exclude lines added for rec's folder whose files are gone from it go (_release: to another recorded
    folder of the same exclude file that still needs them, else out of the file), and so do those of a file the
    folder had before this installation first wrote into it, once nothing of this installation's is left in it
    (_holds). A line stays while a file this installation made is still there (settings the user added to, a backup
    kept because it differs from them, a CLAUDE.local.md with the user's text), and so does the record, also when the
    line was added for another folder of the same exclude file, for a later uninstall to take them out once the file
    is gone. keep (not None: the hook was taken out): whether the record stays marked as taken out, so that installing
    over the kept files writes the hook again. The record goes when nothing of it is left."""
    folder = rec["folder"]
    owned = [line for line in rec["lines"] if not _comment(line)]
    still = [line for line in owned if _holds(rec, line)]
    gone = [line for line in owned if line not in still]
    if not still:
        gone += [line for line in rec["lines"] if _comment(line)]
    _release(rows, rec, gone, rollback, bool(rec.get("joined")))
    rec["lines"] = [line for line in rec["lines"] if line not in gone]
    if not still:
        rec.pop("joined", None)
    if keep is not None:
        rec.update(on=keep, merged=False)
    if not (rec.get("on") or rec.get("merged") or rec["lines"] or rec.get("rules") or rec.get("rules_failed")
            or (rec.get("exclude") and any(_holds(rec, line) for line in _needs(rec)))):
        rows.remove(rec)


def forget(root, folder, *, rollback=None, keep=False):
    """After the settings were taken back: the exclude lines added for folder's settings go as _settle says. keep
    (uninstalling while the folder is still linked): the record stays, marked as taken out, so that installing over
    the kept files writes the hook again."""
    with _guard(root):
        rows = load(root)
        rec = record(rows, folder)
        if rec is None:
            return
        _settle(rows, rec, rollback, keep=keep)
        _tidy(rec, rollback)
        _save(root, rows, rollback)


def _tidy(rec, rollback=None):
    """The .claude folder this installation made for the settings (made_dir) goes once the settings are taken back
    and nothing is left in it; with something in it (a backup kept, files of the user's) it stays. One the folder had
    before is never touched."""
    if not rec.get("made_dir"):
        return
    path = Path(rec["folder"]) / ".claude"
    try:
        info = path.lstat()
        if (not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            rec.pop("made_dir", None)   # not the folder made then: not this installation's
            return
        if any(path.iterdir()):
            return
        path.rmdir()
    except FileNotFoundError:
        pass
    except OSError:
        return
    else:
        if rollback is not None:
            rollback.callback(lambda: path.mkdir(exist_ok=True))   # before the files in it are put back
    rec.pop("made_dir", None)


def remove(root, folder, me, *, preview=False, aliases_given=(), keep=False):
    """The uninstaller's way to take back what was written into folder's settings (unmerge_settings; a link or
    settings that cannot be read are left as they are, with what to do by hand in the notes, and so are the exclude
    lines and the record). keep: see forget; only when the hook was there to take out (one the user had taken out
    by hand is not put back by installing again). Returns the notes."""
    root, folder = Path(root), Path(folder)
    with _guard(root):
        roots = (*aliases_given, *aliases(root, folder))
        ours = present(root, folder, roots)
        note, notes = _quiet(installer.unmerge_settings, root, folder, me, preview, aliases=roots)
        if not preview and not (ours and present(root, folder, roots)):
            forget(root, folder, keep=keep and ours)
        return notes + [note]


def folders(root):
    """Every folder recorded, for uninstalling."""
    return [Path(r["folder"]) for r in load(root) or ()]


def left_in_git(root):
    """(exclude file, lines, folder) of each record whose exclude lines stay because the files they keep out of Git
    are still in its folder (the user's own settings, a backup kept because it differs, a CLAUDE.local.md with the
    user's own text): for the uninstaller to say which lines it leaves and why."""
    return [(Path(r["exclude"]), [line for line in r["lines"] if not _comment(line)], Path(r["folder"]))
            for r in load(root) or () if r.get("exclude") and any(not _comment(line) for line in r["lines"])]


def leaving(root, folder):
    """What leaving the group takes back from folder, as its preview says: "hook" when this installation's hook may be
    in its settings (BRIDGE_ME goes back by its record as well), "account" when only BRIDGE_ME may go back by its
    record (the user took the hook out), None when nothing of this installation's is left there."""
    if present(root, folder):
        return "hook"
    if installer._identity_record(installer._load_identity_records(root), folder) is not None:
        return "account"
    return None


def has_section(root, folder):
    """Whether folder's CLAUDE.local.md holds a section of this installation's, by the record (leaving the group, or
    unlinking it, takes it out), for the leave preview to say so."""
    rec = record(load(root), folder)
    return bool(rec and (rec.get("rules") or {}).get("written"))


def keep_recorded(root, folder, group, rollback=None):
    """A folder whose settings could not be taken back (a link, a file that does not parse, one that could not be
    written) while it is no longer linked: it stays recorded, so that uninstalling tries again and says what to do
    by hand."""
    with _guard(root):
        rows = load(root)
        if rows is None or record(rows, folder) is not None:
            return
        rows.append(dict(folder=str(folder), group=group, roots=[str(root)], exclude=None, lines=[], needs=[],
                         on=False, merged=True))
        _save(root, rows, rollback)


def take_back(root, folder, me, rollback, *, config=None, leaving=None):
    """Takes out of a working folder's Claude settings what this installation merged, unless it is taken back because
    a group no longer works there (leaving, its entry in config) and others still do (kept_by): then nothing is
    touched. Returns whether it was taken back. Taken out as uninstalling does
    (installer.unmerge_settings): the hook, and BRIDGE_ME only as far as this installation added it (deleted, or put
    back to what it was; one the user had or has set since stays), a backup that holds nothing else goes; then the
    exclude lines added for it and its record (forget). Settings without our hook are not touched, whatever they are
    (a link, a file that does not parse), unless the folder has a record of BRIDGE_ME: then BRIDGE_ME goes back by it
    all the same, as uninstalling would take it back (the user may have taken out only the hook). Such settings that
    are a link or cannot be parsed stay as they are, and so does the record, for the uninstaller to say what to do;
    with no settings left, or the folder gone, the record goes. Ones that still hold our hook but are a link or cannot
    be parsed are left as they are and raise (coded workdir_settings); rollback restores the files and the records.
    Unlinking, changing the folder, leaving the group and turning the hook off use it."""
    from . import i18n
    from .state import safe_child
    root, folder = Path(root), Path(folder)
    if leaving is not None and kept_by(root, config, folder, leaving):
        return False
    with _guard(root):
        records = installer.identity_records(root)
        _keep(rollback, records)
        _keep(rollback, registry(root))
        if not folder.is_dir():
            installer.forget_identity(root, folder)
            forget(root, folder, rollback=rollback)
            return True   # the folder is gone, and what was merged into it
        roots = aliases(root, folder)
        merged = present(root, folder)
        if not merged and installer._identity_record(installer._load_identity_records(root), folder) is None:
            forget(root, folder, rollback=rollback)
            return True   # nothing of ours is in it
        try:
            path = safe_child(folder, ".claude", "settings.local.json")
            backup = path.with_name("settings.local.json.bak")
            for item in (path.parent, path, backup):
                if os.path.lexists(item):
                    info = item.lstat()
                    reparse = getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                    if stat.S_ISLNK(info.st_mode) or reparse:
                        raise ValueError(item)
            if not path.is_file():
                if not merged and not os.path.lexists(path):
                    installer.forget_identity(root, folder)
                    forget(root, folder, rollback=rollback)
                    return True   # no settings left to take anything back from
                raise ValueError(path)
            settings = json.loads(path.read_bytes().decode("utf-8-sig"), parse_constant=installer.invalid_constant)
            if not isinstance(settings, dict):
                raise ValueError(path)
        except (OSError, ValueError):
            if not merged:
                # Without our hook unlinking goes on; the record stays for the uninstaller, as switched off, so that no
                # new version puts the reminder back (startup).
                rows = load(root)
                rec = record(rows, folder)
                if rec is not None and rec.get("on"):
                    rec["on"] = False
                    _save(root, rows, rollback)
                return True
            raise i18n.coded(ValueError("Claude 设置无法自动清理，请检查 settings.local.json"),
                             "workdir_settings") from None
        for item in (path, backup):
            _keep(rollback, item)
        _quiet(installer.unmerge_settings, root, folder, me, False, aliases=roots)
        forget(root, folder, rollback=rollback)
        return True


def drop_running(root, folder, rollback=None):
    """The user turned the hooks for running sessions off (the tick): this installation's five (install_snapshot.
    RUNNING, any form, any spelling of the install folder recorded, none with commands of the user's after it) go
    from folder's settings, a group or an event they leave empty with them; the session report, BRIDGE_ME and
    everything else stay. No settings: nothing to do. Ones that are a link or cannot be parsed raise (coded
    workdir_settings); rollback puts the file back."""
    from . import i18n
    from .state import safe_child
    root, folder = Path(root), Path(folder)
    try:
        path = safe_child(folder, ".claude", "settings.local.json")
        for item in (path.parent, path):
            if os.path.lexists(item):
                info = item.lstat()
                reparse = getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                if stat.S_ISLNK(info.st_mode) or reparse:
                    raise ValueError(item)
        if not path.is_file():
            return
        settings = json.loads(path.read_bytes().decode("utf-8-sig"), parse_constant=installer.invalid_constant)
        hooks = settings.get("hooks") if isinstance(settings, dict) else None
        if not isinstance(hooks, dict):
            return
    except (OSError, ValueError, RecursionError):
        raise i18n.coded(ValueError("Claude 设置无法自动清理，请检查 settings.local.json"), "workdir_settings") from None
    roots = (root, root.resolve(), *aliases(root, folder))
    forms = installer._hook_forms(root, folder, roots[2:])

    def running(entry):
        command = installer._command_text(entry)
        target, sub, extended = installer._hook_call(command, roots)
        return bool(command) and (any(installer._same_command(command, forms[s]) for s in installer.RUNNING)
                                  or (sub in installer.RUNNING and target in roots and not extended))

    changed = False
    for event in EVENTS:
        if not isinstance(hooks.get(event), list):
            continue
        groups, removed = [], False
        for group in hooks[event]:
            if installer._watch_root(group) in roots:
                removed = True
                continue
            if isinstance(group, dict) and isinstance(group.get("hooks"), list):
                keep = [entry for entry in group["hooks"] if not running(entry)]
                if len(keep) != len(group["hooks"]):
                    removed = True
                    if not keep:
                        continue
                    group = dict(group, hooks=keep)
            groups.append(group)
        if removed:
            changed = True
            if groups:
                hooks[event] = groups
            else:
                del hooks[event]
    if not changed:
        return
    if not hooks:
        del settings["hooks"]
    _keep(rollback, path)
    installer.write_settings_file(path, (json.dumps(settings, ensure_ascii=False, indent=2, allow_nan=False)
                                         + "\n").encode("utf-8"))


def view(root, entry, config, data, *, link=False):
    """For the working folder card: whether the hook in the linked folder's settings (an older group's own clone:
    legacy_hook_target) is on now (active); with none linked, whether linking puts it there (wanted). link: for a
    tick that is about a folder to link, as such a clone is none."""
    folder = workdir(entry, root) if entry.get("workdir") or not link and legacy_hook_target(entry) else None
    if folder is None:
        return wanted(config, data)
    return active(root, folder)


def view_running(root, entry):
    """For the working folder card: whether the linked folder has the hooks for running sessions (takes_handoffs)."""
    folder = workdir(entry, root) if entry.get("workdir") or legacy_hook_target(entry) else None
    return folder is not None and takes_handoffs(root, folder)


def _users_report(root, folder):
    """Whether folder's settings have this installation's session report as the user made it theirs (with commands of
    their own after it, or under another event), where it is not on (active): one more beside it would say the report
    twice."""
    roots = (Path(root), Path(root).resolve(), *aliases(root, folder))
    try:
        hooks = json.loads((Path(folder) / FILES[0]).read_bytes().decode("utf-8-sig"))["hooks"]
        return any(parse(installer._command_text(entry), roots)[0] in roots
                   for event in EVENTS for group in hooks.get(event) or () for entry in group["hooks"])
    except (OSError, ValueError, RecursionError, KeyError, TypeError, AttributeError):
        return False


def _restore_reminder(root, folder, me, group, version):
    """First start of a version, for a recorded 'on'. Refresh existing hooks as on any start.
    For a missing reminder use the switch's merge and rollback, leaving the running-session choice alone, and a
    BRIDGE_ME the user set since as it is; one the user made theirs (_users_report) stays the only one."""
    from .state import Store
    fields = dict(folder=str(folder), repo=group, version=version)
    try:
        if not folder.is_dir():
            raise FileNotFoundError(folder)
        if current(root, folder):
            return
        on = active(root, folder)
        if not on and _users_report(root, folder):
            return
        merged = (record(load(root), folder) or {}).get("merged")   # else an uninstall took it out: back whole (sync)
        with ExitStack() as undo:
            install(root, folder, me, group=group, rollback=undo, keep_me=on or bool(merged))
            undo.pop_all()
        if on:
            return   # only the usual refresh of an older form
    except Exception as error:
        # A broken folder must not prevent the remaining folders from being checked.
        fields["error"] = getattr(error, "ui_code", None) or type(error).__name__
    with suppress(OSError, ValueError):
        Store(locations.data_dir(root)).log_event(
            "hook_restore_failed" if "error" in fields else "hook_restored", **fields)


def sync(root, config, *, preview=False, as_is=False, restore_version=None):
    """Keep what is there (installing, upgrading, starting, switching the analysis backend): each linked folder whose
    hook is on (active) gets it again in the current form (the hooks for running sessions with it where the one taking
    handoffs in is there; never added), kept out of Git and recorded, with BRIDGE_ME as the
    configuration says (a hook written before the portable install folder was moved counts as on, by the spelling
    recorded; merging drops it, as a hook whose installation is gone, for one that runs from where the folder is
    now). as_is (starting, switching the backend: nothing the user asked for): a hook already in the current form is
    not touched at all (current), and one written again keeps a BRIDGE_ME the user set since. One that an
    uninstall which kept the files took it out of gets the reminder back (the hooks for running sessions come back by
    the handoff dialog's tick only). The folder of an older
    whole-repository group without the workdir key is its own clone, where older versions wrote the hook
    (hook_folder for uninstalling): a hook there is written again, none is put back. On the first start of an
    installed version (restore_version: startup) both kinds of folder also get a missing reminder back if the
    registry says it is on (_restore_reminder); nothing else gets it. A recorded folder no longer
    linked to any group is taken back. Never raises for one folder; returns the notes."""
    root = Path(root)
    notes = []
    linked, written = set(), set()   # written: once each, also where several groups work in one folder
    for entry in [*config.get("repos", ()), *remote(locations.data_dir(root))]:
        if not isinstance(entry, dict):
            continue
        folder = installer.hook_folder(root, entry)
        older = folder is None   # then only a hook already there is written again: none is put back there
        folder = folder or installer.hook_folder(root, entry, uninstall=True)
        me = entry.get("me")
        if not folder or not isinstance(me, str) or not me.strip():
            continue
        linked.add(_key(folder))
        if _key(folder) in written:
            continue
        rec = record(load(root), folder)
        if restore_version and rec is not None and rec.get("on") is True:
            written.add(_key(folder))
            _restore_reminder(root, folder, me, entry.get("key") or entry.get("github"), restore_version)
            continue
        if not folder.is_dir():
            if rec is not None:
                # The installer's console, in its language (install_snapshot._installer_text), as its other notes.
                notes.append(installer._installer_text(
                    f"工作目录不存在，跳过 Claude 设置：{folder}",  # i18n: cli
                    f"The work folder does not exist; skipping Claude settings · {folder}",
                    f"作業フォルダーがないため、Claude 設定をスキップします · {folder}"))  # i18n: cli
            continue
        on = active(root, folder)
        back = not on and not older and rec is not None and rec.get("on") and not rec.get("merged")
        if not (on or back):
            continue   # never had it, or the user took it out (or made it theirs): it stays out
        written.add(_key(folder))
        if as_is and on and current(root, folder):
            continue   # as written now: the file stays as it is, with what the user set on the hook and BRIDGE_ME
        try:
            # Starting, an older form (or one from before the portable folder moved) is written again in the current
            # form, a BRIDGE_ME the user set since staying; one that an uninstall took out over kept files comes back
            # whole.
            notes += install(root, folder, me, group=entry.get("key") or entry.get("github"), preview=preview,
                             keep_me=as_is and on)
        except ValueError as error:
            if getattr(error, "ui_code", None) == "workdir_tracked":
                notes.append(installer._installer_text(
                    f"Git 已跟踪 {folder} 的 .claude/settings.local.json：Dot Bridge 不改它，请让 Git 不再跟踪它"  # i18n: cli
                    "（git rm --cached），或自己删掉其中调用本安装的钩子",  # i18n: cli
                    f"Git tracks .claude/settings.local.json in {folder}: Dot Bridge leaves it as it is. Have Git stop "
                    "tracking it (git rm --cached), or delete the hooks in it that call this installation yourself",
                    f"{folder} の .claude/settings.local.json は Git で管理されています。Dot Bridge は変更しません。"  # i18n: cli
                    "Git の管理から外す（git rm --cached）か、このインストールを呼ぶフックをご自身で削除してください"))  # i18n: cli
            else:
                notes += getattr(error, "notes", [str(error)])
        except OSError as error:
            notes.append(installer._installer_text(
                f"无法确认 {folder} 的设置不会进 Git（{error}），这次没有改它",  # i18n: cli
                f"Cannot confirm that the settings in {folder} stay out of Git ({error}); left as they are this time",
                f"{folder} の設定が Git に入らないことを確認できないため（{error}）、今回は変更していません"))  # i18n: cli
    data = locations.data_dir(root).resolve()
    for rec in list(load(root) or ()):
        folder = Path(rec["folder"])
        if (_key(folder) in linked or not folder.is_absolute() or folder.resolve().is_relative_to(data)
                or root.resolve().is_relative_to(folder.resolve())):
            continue   # linked; or nothing this installation writes into (installing never does)
        if not folder.is_dir() or not rec.get("merged"):
            # Gone, and what was in it (an exclude file kept elsewhere loses our lines); or already taken back, with
            # only files of the user's left, whose lines stay while they are there: nothing to take back again. A
            # section recorded there is reconcile's (the record stays for it).
            if not preview:
                forget(root, folder)
                _withdraw(root, folder)
            continue
        notes += remove(root, folder, None, preview=preview)
        if not preview:
            _withdraw(root, folder)
    return notes


def _withdraw(root, folder):
    """A folder no longer linked to any group takes no handoff in: what still waits there for a running session leaves
    the inbox at once (swall.session_inbox.withdraw_folder; the app settles it as taken back, with no notice)."""
    from . import session_inbox
    try:
        session_inbox.withdraw_folder(locations.data_dir(root), folder)
    except (OSError, ValueError):
        pass


# ---- CLAUDE.local.md in the working folders and the sections in the global AI instruction files ----

def targets():
    """The global instruction file of each AI tool, by tool (CLAUDE_CONFIG_DIR and CODEX_HOME as the tools read
    them; the home folder as the system gives it)."""
    home = Path.home()
    codex = Path(os.environ.get("CODEX_HOME") or home / ".codex").expanduser().absolute()
    claude = Path(os.environ.get("CLAUDE_CONFIG_DIR") or home / ".claude").expanduser().absolute()
    return {"Claude Code": claude / "CLAUDE.md", "Codex CLI": codex / "AGENTS.md",
            "Antigravity": home / ".gemini" / "GEMINI.md"}


def setting(data, key):
    """project_instructions (CLAUDE.local.md in the working folders) or global_instructions (the global files): on
    unless the user turned it off."""
    from . import settings
    return settings.value(settings.load(data), key)


def render(devices, lang, groups=None):
    """The section: how to hand off to this device's other devices and draft group letters, with what is known of the
    groups by their keys (_about) as data only."""
    from . import i18n
    from .handoff import card_instructions, _invocation
    labels = json.dumps(groups or {}, ensure_ascii=False, sort_keys=True)
    for char in "<>@\u0060":
        labels = labels.replace(char, "\\u%04x" % ord(char))
    return "\n".join([BEGIN, card_instructions(lang, devices), i18n.t("group_rules", lang),
                      "    " + labels, _invocation("send", "--group", "KEY", "--body-stdin", runtime=True),
                      _invocation("send", "--confirm", "PREVIEW_HASH", runtime=True), END, ""])


def _read(path):
    try:
        if path.exists() and not path.is_file():
            raise ValueError(path.name)
        return path.read_bytes().decode("utf-8")
    except FileNotFoundError:
        return ""


def _separator(text):
    return "\n" if text and not text.endswith("\n") else ""


def _replace(text, body, row, name):
    """text with this installation's section replaced by body (taken out when body is empty), the user's own text
    around it as it is: its byte order mark, its line breaks, and no more than the line break added before it.
    name: the file's, for the error when the section cannot be found cleanly."""
    bom = "\ufeff" if text.startswith("\ufeff") else ""
    text = text.removeprefix(bom)
    newline = "\r\n" if text.partition("\n")[0].endswith("\r") else "\n"
    body = body.replace("\n", newline)
    match = BLOCK.search(text)
    if text.count(BEGIN) != int(bool(match)) or text.count(END) != int(bool(match)):
        raise ValueError(name)  # Ambiguous or truncated user edit.
    if match:
        prefix, rest = text[:match.start()], text[match.end():]
        # Not where a line of the user's follows right after the section: it parts the two.
        if not body and row.get("separator") and rest[:1] in ("", "\r", "\n"):
            separator = row["separator"]
            prefix = prefix.removesuffix("\n" if separator is True else separator)
        return bom + prefix + body + rest
    if not body:
        return bom + text
    row["separator"] = newline if _separator(text) else ""
    return bom + text + row["separator"] + body


def _write_target(target, text, info):
    # A temp file beside a CLAUDE.local.md would not be covered by its exclusion: it is made in the .git folder.
    stream = tempfile.NamedTemporaryFile(dir=info, delete=False)
    temp = Path(stream.name)
    try:
        with stream:
            stream.write(text.encode("utf-8"))
        if os.name != "nt":
            try:
                # A file that was there keeps who may read it (the temp file is the owner's only).
                os.chmod(temp, stat.S_IMODE(target.stat().st_mode))
            except FileNotFoundError:
                pass
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)


class LeftAlone(ValueError):
    """Why this installation does not write a section, or leaves the one there as it is (why): "edited", changed by the
    user since, or not to be found cleanly; "other", another installation's; "tracked" and "unignored", a commit
    would take the file along (Git tracks it; Git does not ignore it); "linked", the file is a link to another."""

    def __init__(self, why, path):
        super().__init__(Path(path).name)
        self.why = why


def _target(path):
    """The file at path as a section is read and written there: where its folder leads, when that is a link. Raises
    LeftAlone for a file that is a link itself."""
    from .state import safe_child
    try:
        return safe_child(path.parent, path.name)
    except ValueError as error:
        raise LeftAlone("linked", path) from error


def _in_repository(folder):
    """Whether folder, or one it is in, has a .git, whatever Git says of it."""
    return any(os.path.lexists(parent / ".git") for parent in (folder, *folder.parents))


def _section_repository(folder, root, name):
    """repository() for the file name with a section in folder. Raises OSError also where Git finds none though there
    is a .git: a repository this Git does not read (an extension it does not know, another owner's) the user's own Git
    may, and a commit would take the file along."""
    found = repository(folder, root, (name,))
    if found[0] is None and _in_repository(folder):
        raise OSError(GIT_MISSING)
    return found


def _digest(section):
    return hashlib.sha256(section.replace("\r\n", "\n").rstrip("\n").encode("utf-8")).hexdigest()


_QUOTED = "'((?:[^{0}]|'[{0}])*)'".format(installer._PS_QUOTES)   # a word as handoff._powershell writes it
_POWERSHELL = re.compile(f"& {_QUOTED} -I {_QUOTED} (.*)")


def _command(line):
    """(main.py, what follows it) of a section's command as handoff._invocation writes it, on Windows or elsewhere."""
    match = _POWERSHELL.fullmatch(line)
    if match:
        return re.sub(f"'([{installer._PS_QUOTES}])", r"\1", match[2]), match[3]
    words = shlex.split(line)
    if len(words) < 4 or words[1] != "-I":
        raise ValueError(line)
    return words[2], " ".join(words[3:])


def _script(section):
    """The main.py the commands of a section run, or None when it is not built as every version has built them (render):
    twelve lines, the peers and the groups as JSON, the five commands, all of one installation. What the three lines
    of words say is not looked at."""
    lines = section.replace("\r\n", "\n").rstrip("\n").split("\n")
    if len(lines) != 12:
        return None
    try:
        if not all(isinstance(json.loads(lines[i]), dict) for i in (2, 8)):
            return None
        run = {i: _command(lines[i]) for i in COMMANDS}
    except (ValueError, RecursionError):
        return None
    if any(args != COMMANDS[i] for i, (_, args) in run.items()) or len({script for script, _ in run.values()}) != 1:
        return None
    return run[4][0]


def _found(path, row, root):
    """(the text of the file at path, the match of the section in it that is this installation's to write again or take
    out; None: no section). Raises LeftAlone for any other."""
    old = _read(path)
    text = old.removeprefix("\ufeff")
    match = BLOCK.search(text)
    if text.count(BEGIN) != int(bool(match)) or text.count(END) != int(bool(match)):
        raise LeftAlone("edited", path)   # cut short, or more than one
    if not match or row.get("written") and row.get("digest") == _digest(match.group()):
        return old, match
    script = _script(match.group())
    if script is None:
        raise LeftAlone("edited", path)
    # The program it runs: this one (render writes ROOT's), another installation's, or one that is gone.
    there = os.path.lexists(script)
    own = any(_key(script) == _key(mine) or there and mine.exists() and os.path.samefile(script, mine)
              for mine in (Path(root) / "main.py", ROOT / "main.py"))
    if there and not own:
        raise LeftAlone("other", path)
    if row.get("written") and "digest" in row:
        raise LeftAlone("edited", path)
    return old, match


def _back_up(data, path, old, *, whole):
    """Before an instructions file is changed: the file as it is, kept in the data folder, one copy a file. The copy there
    stays while the user's own text in it is the text there is now, so that it is the one from before Dot Bridge
    wrote into the file, or from after the user last changed it. whole: the section counts as their text too (one
    without a digest: its words may be theirs)."""
    def own(text):
        return text if whole else BLOCK.sub("", text.removeprefix("\ufeff")).rstrip("\r\n")
    copy = Path(data) / BACKUPS / (hashlib.sha256(_key(path).encode("utf-8")).hexdigest()[:8] + "-" + path.name)
    if not own(old) or copy.is_file() and own(copy.read_bytes().decode("utf-8", "replace")) == own(old):
        return
    copy.parent.mkdir(exist_ok=True)
    installer.write_settings_file(copy, old.encode("utf-8"))


def _section(path, body, row, info, root, *, restore=False, backups=None):
    """Writes body as this installation's section of the file at path (row: its separator, whether this installation
    created the file, whether the section is in it and its digest as last written); empty body takes it out (the file
    goes if this installation created it and nothing else is left). A section the user took out is noted (removed) and
    stays out, unless restore. Raises LeftAlone for one that is not this installation's to change. backups: the data
    folder, for a file to copy there before it is changed (_back_up)."""
    if restore:
        row.pop("removed", None)
    if row.get("removed") or not body and not row.get("written"):
        return
    old, match = _found(path, row, root)
    if not match and row.get("written") and not restore:
        row.update(written=False, removed=True)
        row.pop("digest", None)
        return
    if match and not row.get("written"):   # one nobody has a record of any more: taken over
        text = old.removeprefix("\ufeff")
        row.update(separator="", created=not (text[:match.start()] + text[match.end():]).strip())
    new = _replace(old, body, row, path.name)
    if old != new:
        if backups is None and path.name == RULES and match and "digest" not in row:
            backups = locations.data_dir(root)
        if backups is not None and old:
            _back_up(backups, path, old, whole=bool(match) and "digest" not in row)
        if not new and row.get("created"):
            path.unlink()
        else:
            row.setdefault("created", not path.exists())
            _write_target(path, new, info)
    row["written"] = bool(body)
    if body:
        row["digest"] = _digest(body)
    else:
        row.pop("digest", None)


def _rules_folder(root, rows, folder, body, *, restore=False, linked=False, group=None, rollback=None):
    """CLAUDE.local.md of folder as body says (see _section), kept out of Git and recorded in rows. restore: also one
    the user took out by hand; linked: the folder was linked or continued in just now, also after it was unlinked.
    Raises LeftAlone when Git tracks the file or a .gitignore brings it back (a section there comes out), when the file
    is a link, or when the section there is not this installation's to change; OSError without Git, or with one that
    does not read the folder's repository."""
    folder = Path(folder)
    rec = record(rows, folder)
    row = dict((rec or {}).get("rules") or {})
    row.pop("back", None)   # an earlier version's uninstall over kept files
    if linked:
        row.pop("unlinked", None)
    if row.get("unlinked") or body and row.get("removed") and not (restore or linked):
        rec.pop("rules_failed", None)
        return
    if not body or not folder.is_dir():
        # Off, no longer linked, or the folder is gone (and its file with it): the section comes out.
        if rec is None:
            return
        if row.get("written") and folder.is_dir():
            target = _target(folder / RULES)
            _keep(rollback, target)
            info = Path(rec["exclude"]).parent if rec.get("exclude") else folder
            _section(target, "", row, info if info.is_dir() else folder, root)
        rec.pop("rules", None)
        rec.pop("rules_failed", None)
        _settle(rows, rec, rollback)
        return
    target = _target(folder / RULES)
    if not folder.is_absolute() or folder.resolve(strict=True) != folder:
        raise ValueError(RULES)
    exclude, lines, tracked = _section_repository(folder, root, RULES)
    info = exclude.parent if exclude is not None else folder
    there = lines if os.path.lexists(target) else []
    added, joined = ([], False) if exclude is None or tracked else _add_lines(exclude, lines, rollback)
    _keep(rollback, target)
    try:
        if tracked or exclude is not None and not _ignored(folder, root, (RULES,)):
            if row.get("written"):   # not kept out of Git any more: a commit would take it along
                _section(target, "", row, info, root)
                rec["rules"] = row
            raise LeftAlone("tracked" if tracked else "unignored", target)
        _section(target, body, row, info, root, restore=restore or linked)
    except (OSError, ValueError):
        if added:
            _drop_lines(exclude, added, joined)
        raise
    if rec is None:
        rec = dict(folder=str(folder), group=group, roots=[], exclude=None, lines=[], needs=[], on=False, merged=False)
        rows.append(rec)
    rec["rules"] = row
    rec.pop("rules_failed", None)
    _note(rows, rec, root, exclude, lines, added, joined, rollback, there)
    _settle(rows, rec, rollback)


def _about(entry, info):
    """What the sections say of a group besides its key: its working folder, its purpose (one of groupinfo.PURPOSES)
    and the user's own name for it on this device. Never the name and project of its GROUP.md (info: groupinfo.of):
    anyone with write access to the repository could put words for an AI there."""
    from .groupinfo import PURPOSES
    about = dict(workdir=entry.get("workdir"))
    if isinstance(info, dict) and info.get("purpose") in PURPOSES:
        about["purpose"] = info["purpose"]
    if entry.get("label"):
        about["name"] = entry["label"]
    return about


def _bodies(root, config, data, lang=None):
    """(the section for the working folders, the one for the global files, the folders that get a section, by
    group): the global files get it only while it has something to say (a group, or other devices to hand off to)."""
    from . import groupinfo, i18n
    from .groups import group_key
    from .state import read_json
    state = read_json(Path(data) / "state.json", {}) or {}
    devices = state.get("devices", {}) or {}
    groups = {}
    for entry in config.get("repos", []):
        with suppress(ValueError):   # an entry nothing can name (an old one without a repository): not said
            if isinstance(entry, dict):
                groups[group_key(entry)] = _about(entry, groupinfo.of(state, group_key(entry)))
    body = render(devices, lang or i18n.current(data), groups)
    me = devices.get("repo", {}).get("me")
    peers = devices.get("status") == "active" and any(m.get("id") != me for m in devices.get("members", []))
    folders = [configured(root, row["workdir"]) for row in groups.values()
               if isinstance(row["workdir"], str) and row["workdir"]]
    folders += [Path(f) for f in (state.get("card_workspaces", {}) or {}).values() if isinstance(f, str) and f]
    return body, body if groups or peers else "", folders


def _why(error):
    """What a record keeps of a section that is not as the settings say, for status."""
    return error.why if isinstance(error, LeftAlone) else "error"


def reconcile(root, config, data=None, *, add=(), turned_on=(), lang=None):
    """CLAUDE.local.md in the working folders and the sections in the global AI instruction files, as the settings
    say: written with what they say now (the groups, the devices, the language, where this installation is) in every
    linked folder and every installed tool's file; taken out where the setting is off or the folder is no longer
    linked. A section the user took out by hand is written again only in the folders of add (linked or continued in
    just now) and for the switches of turned_on (the settings' keys, turned on just now; the global one after the
    window showed what goes where). Turning a switch off forgets what was taken out. Returns whether every one is as
    the settings say (what is not is recorded for the settings to show)."""
    root = Path(root)
    data = Path(data) if data is not None else locations.data_dir(root)
    if not data.exists():
        return True
    from . import projects, settings
    from .state import Store
    # The project list follows the groups' working folders at the same moments (Dot Bridge's own data, not the
    # user's files; it was refreshed with the instructions before they came here).
    projects.groups(Store(data), config)
    with _guard(root, data):
        document = _document(root)
        stored = settings.load(data)
        if document is None or isinstance(stored, settings.Unreadable):   # it may say off
            return False
        rows, globals_ = document["folders"], document["globals"]
        project, global_on = (settings.value(stored, key) for key in ("project_instructions", "global_instructions"))
        body = global_body = ""
        wanted_folders = []
        if project or global_on:
            body, global_body, wanted_folders = _bodies(root, config, data, lang)
        wanted_keys = {_key(f) for f in wanted_folders}
        adding = {_key(f) for f in add}
        ok = True
        candidates = {_key(r["folder"]): Path(r["folder"]) for r in rows if r.get("rules") or r.get("rules_failed")}
        if project:
            candidates.update((_key(f), f) for f in wanted_folders)
        for key, folder in sorted(candidates.items()):
            want = project and key in wanted_keys
            try:
                _rules_folder(root, rows, folder, body if want else "", restore="project_instructions" in turned_on,
                              linked=key in adding)
            except (OSError, ValueError, RuntimeError) as error:
                ok = False
                rec = record(rows, folder)
                if rec is None:
                    rec = dict(folder=str(folder), group=None, roots=[], exclude=None, lines=[], needs=[], on=False,
                               merged=False)
                    rows.append(rec)
                rec["rules_failed"] = _why(error)
        ok = _globals(root, data, globals_, global_body, on=global_on, restore="global_instructions" in turned_on,
                      # Saved: the user has answered it (the settings, the setup wizard), and knows.
                      known=settings.saved(stored, "global_instructions")) and ok
        _save(root, rows, globals_=globals_)
        return ok


def _out_of_git(path, root):
    """Raises LeftAlone when a commit would take the global file at path along: it is in a repository (its folder, or
    one it is in, has a .git) that tracks it or does not ignore it. No line goes into that repository's exclude file:
    whether the user keeps the file there is theirs to say. OSError without Git, or with one that does not read the
    repository."""
    folder = path.parent
    if not _in_repository(folder):
        return
    _, _, tracked = _section_repository(folder, root, path.name)
    if tracked:
        raise LeftAlone("tracked", path)
    if not _ignored(folder, root, (path.name,)):
        raise LeftAlone("unignored", path)


def _globals(root, data, globals_, body, *, on, restore=False, known=True):
    """The sections in the global files (globals_ is changed in place). On: in the file of each installed tool, while
    there is something to say (body); a tool uninstalled since is left alone. Off, with nothing to say, or in a file
    that is no longer the tool's (CODEX_HOME or CLAUDE_CONFIG_DIR now points elsewhere): taken out. A record goes with
    its section; that of one the user took out by hand stays while the setting is on. known: whether the user has been
    asked; else the first files this installation ever writes are marked for the notice (tell)."""
    names = {_key(g["path"]) for g in globals_}
    current = {_key(path) for path in targets().values()}
    first = not known and not any((g.get("written") or g.get("removed")) and not g.get("tell") for g in globals_)
    if on and body:
        for path in targets().values():
            if path.parent.is_dir() and _key(path) not in names:
                globals_.append(dict(path=str(path)))
                names.add(_key(path))
    ok = True
    for row in list(globals_):
        path = Path(row["path"])
        content = body if on and _key(path) in current else ""
        row.pop("back", None)   # an earlier version's uninstall over kept files
        try:
            if not path.is_absolute() or path.name not in GLOBAL_NAMES:
                raise ValueError(path.name)
            if content and not path.parent.is_dir():
                row["written"] = False   # the tool was uninstalled: written again if it comes back
                row.pop("failed", None)
                continue
            if row.get("written") or content and (restore or not row.get("removed")):
                target = _target(path)
                try:
                    if content:
                        _out_of_git(target, root)
                except LeftAlone:   # not kept out of Git any more: a commit would take it along
                    _section(target, "", row, target.parent, root, backups=data)
                    raise
                new = not row.get("written")
                _section(target, content, row, target.parent, root, restore=restore, backups=data)
                if first and new and row.get("written"):
                    row["tell"] = True
        except (OSError, ValueError, RuntimeError) as error:
            row["failed"] = _why(error)
            ok = False
            if content or row.get("written"):
                continue
        else:
            row.pop("failed", None)
        if not on or not content and not row.get("removed"):
            globals_.remove(row)
    return ok


def tell(root, store):
    """One notice, once, for the first global files this installation wrote by itself (_globals): which they are and
    where to turn it off. Not where the user has answered the setting (the settings, the setup wizard, which has the
    switch); while the wizard is not finished it waits. Not to be called while the state's lock is held."""
    from . import desktop, i18n, notices, settings
    rows = (_document(root) or {}).get("globals", [])
    paths = [row["path"] for row in rows if row.get("tell")]
    stored = settings.load(store.data)
    if not paths or isinstance(stored, settings.Unreadable) or not desktop.setup_complete(store.data):
        return
    if not settings.saved(stored, "global_instructions"):
        params = dict(files=", ".join(paths))
        with store.edit() as state:
            if not state.get("instructions_told"):
                state["instructions_told"] = True
                notices.add(store, state, {"key": "", "label": "Dot Bridge"}, "instructions",
                            i18n.t("notice_instructions_written", "zh", **params),
                            text_key="notice_instructions_written", params=params)
    with _guard(root, store.data):
        document = _document(root)
        if document is not None:
            for row in document["globals"]:
                row.pop("tell", None)
            _save(root, document["folders"], globals_=document["globals"])


def preview_globals(root, config, data, lang=None):
    """What turning the global files on writes, for the window to show first: the files (each installed tool's), those
    left out as a commit would take them along (_out_of_git) or as they are links, and the section."""
    files, in_git, linked = [], [], []
    for path in targets().values():
        if not path.parent.is_dir():
            continue
        try:
            _out_of_git(_target(path), root)
            files.append(str(path))
        except (OSError, LeftAlone) as error:
            (linked if _why(error) == "linked" else in_git).append(str(path))
    return dict(files=files, in_git=in_git, linked=linked, body=_bodies(root, config, data, lang)[1])


def clear(root, *, preview=False):
    """Uninstalling: every section this installation wrote (CLAUDE.local.md, the global files) taken out, the user's
    text around it as it is. Prints what it does and what it keeps: a section the user changed, or one in a file that
    is no longer text or has become a link, is theirs, and stops nothing. Returns what it could not take out (a file
    it cannot read or write), for the user to do by hand. The records of what is kept, and of what the user took out
    by hand, stay; installing again over kept files writes the others as the settings say."""
    from .state import safe_child
    root = Path(root)
    data = locations.data_dir(root)
    residue = []
    if not data.is_dir():
        return residue
    with _guard(root):
        document = _document(root)
        if document is None:
            return [dict(path=str(registry(root)), reason=installer._installer_text(
                "无法读取记录", "Cannot read the records", "記録を読み取れません"))]  # i18n: cli
        rows, globals_ = document["folders"], document["globals"]
        done = [(Path(r["folder"]) / RULES, r) for r in rows if (r.get("rules") or {}).get("written")]
        done += [(Path(g["path"]), g) for g in globals_ if g.get("written")]
        for path, row in done:
            section = row.get("rules", row)
            try:
                if os.path.lexists(path):
                    target = safe_child(path.parent, path.name)
                    _, match = _found(target, section, root)
                    if match:   # not one the user took out by hand since
                        print(installer._installer_text(f"从 {path} 去掉 Dot Bridge 写的说明",  # i18n: cli
                                                        f"Removing Dot Bridge's section from {path}",
                                                        f"{path} から Dot Bridge が書いた説明を削除します"))  # i18n: cli
                    if preview:
                        continue
                    info = path.parent if section is row else Path(row.get("exclude") or path).parent
                    _section(target, "", section, info if info.is_dir() else path.parent, root,
                             backups=data if section is row else None)
                elif not preview:
                    section.update(written=False, removed=True)
            except OSError as error:
                residue.append(dict(path=str(path), reason=installer._installer_text(
                    f"说明仍在（{error}），请手动删掉 {BEGIN} 与 {END} 之间的内容",  # i18n: cli
                    f"The section remains ({error}). Delete what is between {BEGIN} and {END} by hand",
                    f"説明が残っています（{error}）。{BEGIN} と {END} の間を手動で削除してください")))  # i18n: cli
                continue
            except (ValueError, RuntimeError) as error:
                if _why(error) != "other":   # that one is not this installation's to speak of
                    print(installer._installer_text(
                        f"保留 {path} 里的 Dot Bridge 说明：标记内的内容或这个文件后来被改过。"  # i18n: cli
                        f"不需要时请自己删掉 {BEGIN} 到 {END} 这一段",
                        f"Keeping Dot Bridge's section in {path}: what is between the marks, or the file itself, was "
                        f"changed since. Delete everything from {BEGIN} to {END} yourself once you no longer need it",
                        f"{path} の Dot Bridge の説明を残します。マーク内の内容またはファイル自体が後から変更されて"  # i18n: cli
                        f"います。不要になったら {BEGIN} から {END} までをご自身で削除してください"))  # i18n: cli
                    continue
                section.update(written=False)
            if preview:
                continue
            if section is not row:
                if not section.get("removed"):
                    row.pop("rules")
                row.pop("rules_failed", None)
                _settle(rows, row)
            elif not section.get("removed"):
                globals_.remove(row)
        if not preview:
            _save(root, rows, globals_=globals_)
    return residue


def startup(root, config, data=None):
    """Starting: the hooks as they should be, none added (one written before the portable folder was moved runs from
    where it is now) but, once for each installed version (data/hook_version.json), the reminders switched on whose
    hook is gone (sync, restore_version); and the sections as the settings say (reconcile: one the user took out stays
    out), with the notice of the first ones (tell).
    Never raises; returns whether everything is as it should be."""
    from . import health
    from .state import Store, read_json, write_json
    root = Path(root)
    try:
        if not config.get("repos") and not locations.data_dir(root).exists():
            return True
        with _guard(root, data):
            # The resident on both platforms reaches here after Setup or an in-app update.
            # An unversioned checkout has no install event. Scans and backend changes never consume it.
            version = health.install_code(root)
            marker = (Path(data) if data is not None else locations.data_dir(root)) / "hook_version.json"
            restore = None
            if version:
                with suppress(OSError, ValueError):
                    if read_json(marker) != version:
                        restore = version
            sync(root, config, as_is=True, restore_version=restore)
            if restore:
                with suppress(OSError):
                    write_json(marker, restore)
            ok = reconcile(root, config, data)
        tell(root, Store(data if data is not None else locations.data_dir(root)))
        return ok
    except (OSError, ValueError, RuntimeError):
        return False


def files(root, config):
    """The files that hold something of this installation's now: settings with its hook, CLAUDE.local.md and global
    files with its section, exclude files with its lines. Never the user's own files only."""
    root = Path(root)
    result = set()
    document = _document(root) or {"folders": [], "globals": []}
    folders = {_key(r["folder"]): Path(r["folder"]) for r in document["folders"]}
    for entry in config.get("repos", []):
        folder = installer.hook_folder(root, entry, uninstall=True) if isinstance(entry, dict) else None
        if folder:
            folders.setdefault(_key(folder), folder)
    for folder in folders.values():
        try:
            if active(root, folder):
                result.add(str(folder / FILES[0]))
            rules = (record(document["folders"], folder) or {}).get("rules") or {}
            if rules.get("written") and BLOCK.search(_read(folder / RULES).removeprefix("\ufeff")):
                result.add(str(folder / RULES))
        except (OSError, ValueError, RuntimeError):
            continue
    for rec in document["folders"]:
        try:
            if rec.get("exclude") and any(line.encode("utf-8") in Path(rec["exclude"]).read_bytes().split(b"\n")
                                          for line in rec["lines"] if not _comment(line)):
                result.add(rec["exclude"])
        except OSError:
            continue
    for row in document["globals"]:
        try:
            if row.get("written") and BLOCK.search(_read(Path(row["path"])).removeprefix("\ufeff")):
                result.add(row["path"])
        except (OSError, ValueError):
            continue
    return sorted(result)


def status(root, data, lang):
    """The settings' line about the sections, with each one that is not as the settings say, by its file and why (_why).
    A tool that is not installed is not named."""
    from . import i18n
    document = _document(Path(root)) or {"folders": [], "globals": []}
    parts = [i18n.t("project_rules", lang)]
    def named(rows, field, why, name):
        return ", ".join(name(row) for row in rows if row.get(field) == why)
    folders_, globals_ = document["folders"], document["globals"]
    for why in ("tracked", "unignored"):
        found = named(folders_, "rules_failed", why, lambda row: row["folder"])
        if found:
            parts.append(i18n.t("rules_" + why, lang, folders=found))
    in_git = ", ".join(row["path"] for row in globals_ if row.get("failed") in ("tracked", "unignored"))
    if in_git:
        parts.append(i18n.t("rules_global_in_git", lang, files=in_git))
    for why in ("linked", "edited", "other"):
        found = ", ".join(filter(None, (
            named(folders_, "rules_failed", why, lambda row: str(Path(row["folder"]) / RULES)),
            named(globals_, "failed", why, lambda row: row["path"]))))
        if found:
            parts.append(i18n.t("rules_" + why, lang, files=found))
    if any(r.get("rules_failed") == "error" for r in folders_) or any(g.get("failed") in ("error", True) for g in globals_):
        parts.append(i18n.t("rules_failed", lang))
    return " ".join(parts)


def _rewrite_python(path, root, old, current):
    """In the Claude settings at path, this installation's hooks that run old (another Python of this
    installation's, as an older install wrote them) run current instead: only the interpreter, so a hook the user
    added commands to (theirs) keeps them and still works once old is deleted. Returns whether the
    file changed."""
    original = _read(path)
    obj = json.loads(original.lstrip("\ufeff"), parse_constant=installer.invalid_constant)
    hooks = obj.get("hooks") if isinstance(obj, dict) else None
    changed = False
    for event, _ in installer.HOOK_EVENTS if isinstance(hooks, dict) else ():
        groups = hooks.get(event)
        for entry in (e for g in groups if isinstance(g, dict) and isinstance(g.get("hooks"), list)
                      for e in g["hooks"]) if isinstance(groups, list) else ():
            command = installer._command_text(entry)
            if installer._hook_call(command, (root,))[0] != root:
                continue
            if installer.entry_shell(entry) == installer.NO_SHELL:
                if Path(entry["command"]) in old:
                    entry["command"], changed = current.as_posix(), True
                continue
            rewritten = command
            for exe in old:
                for before, after in ((installer.quote_path(exe), installer.quote_path(current)),
                                      (f'"{exe}"', f'"{current}"'), (f'"{exe.as_posix()}"', f'"{current.as_posix()}"')):
                    rewritten = re.sub(re.escape(before), lambda _: after, rewritten, flags=re.I)
                if str(exe).casefold() in rewritten.casefold() or exe.as_posix().casefold() in rewritten.casefold():
                    raise ValueError(path.name)
            if rewritten != command:
                entry["command"] = rewritten
                changed = True
    if changed:
        installer.write_settings_file(path, (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode())
    return changed


def migrate(root, old):
    """After an install with its own Python (old: the venv's) became this portable one: this installation's hooks
    in the working folders written again to run the bundled Python (sync), the sections written again or taken out as
    the settings say (reconcile), and the hooks of this installation's that sync leaves (one the user added commands
    to, in a working folder or the global Claude settings; a session report in the latter, the user's own from older
    instructions) run with the bundled Python, their commands otherwise as they are. Raises OldPython, after every
    folder was written, with the working folders' settings that still name the old Python (the old one is kept until
    they no longer do)."""
    root = Path(root)
    current = installer.venv_python(root)
    config = locations.read_config(locations.config_path(root))
    with _guard(root):
        sync(root, config)
        reconcile(root, config)
        document = _document(root) or {"globals": []}
        claude = {targets()["Claude Code"].with_name("settings.json")}
        claude.update(Path(g["path"]).with_name("settings.json") for g in document["globals"]
                      if Path(g["path"]).name == "CLAUDE.md")
        for settings in sorted(claude):
            if settings.is_absolute() and settings.is_file():
                from .state import safe_child
                safe_child(settings.parent, settings.name)
                if settings.resolve() != settings:
                    raise ValueError(settings.name)
                _rewrite_python(settings, root, old, current)
        linked = [installer.hook_folder(root, entry, uninstall=True) if isinstance(entry, dict) else None
                  for entry in config.get("repos", ())]
        left = []
        for folder in dict.fromkeys(f for f in (*linked, *folders(root)) if f is not None):
            settings = folder / FILES[0]
            if not settings.is_file():
                continue
            if settings.resolve() == settings:
                try:
                    _rewrite_python(settings, root, old, current)
                except (ValueError, RecursionError):
                    pass   # settings that do not parse: only what they say decides below
            # As written in JSON too: a Windows path's backslashes are doubled there, and other characters (a
            # folder named in Chinese or Japanese) are as they are, as Claude Code and Dot Bridge write them, or
            # escaped.
            text = _read(settings).casefold()
            if any(form.casefold() in text for exe in old
                   for form in (str(exe), exe.as_posix(), json.dumps(str(exe))[1:-1],
                                json.dumps(str(exe), ensure_ascii=False)[1:-1])):
                left.append(settings)   # a command there still runs the old Python
        if left:
            raise OldPython(left)


class OldPython(ValueError):
    """Settings that still run the old Python after migrate wrote this installation's hooks again: something of the
    user's own (settings: their paths, for the migration summary to name)."""

    def __init__(self, settings):
        super().__init__(", ".join(path.name for path in settings))
        self.settings = list(settings)
