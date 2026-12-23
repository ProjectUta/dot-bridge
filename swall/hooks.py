"""What this installation writes into the user's folders and the user's global AI files, in one place.

- A group's working folder: its .claude/settings.local.json gets the Claude Code hooks (install_snapshot.HOOK_EVENTS)
  and env.BRIDGE_ME, with two switches: the letter reminder is the session report at SessionStart (with BRIDGE_ME);
  the hooks for running sessions (install_snapshot.RUNNING: recording the session at SessionStart, taking in
  handoffs at UserPromptSubmit, forgetting the session at SessionEnd, swall.session_inbox) go in only with the
  reminder, once the user ticks them on the working folder card. Turning the reminder off takes all of them out
  (install_snapshot.merge_settings merges them,
  unmerge_settings and reclaim_identity take them back, with the rules written there). On Windows each is written
  for the shell Claude Code runs it in (install_snapshot.hook_shell: Git Bash where it finds one, else PowerShell;
  where that cannot be told, a hook already there keeps its shell: keeps_shells),
  found again whenever they are written and each time Dot Bridge starts (startup: one written for another shell is
  not in the current form). Its CLAUDE.local.md gets a section of handoff instructions. A folder a device card was
  continued in gets the same section.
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
- The hook goes into a folder that does not have it only when it is linked (the
  reminder tick on the working folder card or in the setup wizard's link dialog;
  adding a group or creating a bridge: when the analysis backend is Claude), the tick is turned on, or the first
  start of an installed version restores a recorded reminder that is still switched on. The hooks for
  running sessions only by the card's second tick, never by upgrading, installing, starting or switching the
  backend (those keep them where the one taking handoffs in is there).
- The sections are on by default (project_instructions, global_instructions). Installed tools get the global
  section while there is a group or another active device. Refresh updates recorded sections in place and finds
  new destinations. A section removed by hand stays out until the switch is turned off and on or the folder
  is linked again. An edited section is left for the user to check.
- Upgrading, starting and switching the analysis backend keep existing hooks. Installing and upgrading write
  existing hooks again in the current form (keys the user added to them stay). Starting and switching the
  backend leave one already in the current form as
  it is (with what the user set on it, and their BRIDGE_ME) and write only an older one (or one from before the
  install folder moved) again. A hook the user added commands to is theirs.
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
    return "workdir" not in entry and entry.get("scope") != "bridge" and bool(entry.get("github"))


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
            if row.get("unlinked"):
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
    data = locations.data_dir(root)
    for name in OLD_INDEX:
        # A redirected install path forbids deletion even with missing_ok. Nothing to remove in a fresh install.
        try:
            (data / name).lstat()
        except FileNotFoundError:
            continue
        _keep(rollback, data / name)
        unlink(data / name, missing_ok=True)   # folded into this registry
    if not rows and not globals_:
        unlink(path, missing_ok=True)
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
    forms = set()
    for command in installer._hook_commands(Path(root), Path(folder), roots[2:]):
        forms.update((command, json.dumps(command)[1:-1], json.dumps(command, ensure_ascii=False)[1:-1]))
    searched = text
    if os.name == "nt":
        searched, forms = text.casefold(), {form.casefold() for form in forms}
    if any(form in searched for form in forms):
        return True
    # Another form merging takes for this installation's (python main.py session-report written by hand, as older
    # instructions had it): a hook of this installation's main.py, under any of the events.
    try:
        hooks = json.loads(text)["hooks"]
        found = [installer._command_text(entry) for event in EVENTS for group in hooks.get(event, ())
                 for entry in group["hooks"]]
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return False
    return any(installer._hook_call(command, roots)[0] in roots for command in found if command)


def active(root, folder, sub=installer.REPORT):
    """Whether the hook in folder's settings is on: this installation's hook as it writes it (any spelling of the
    install folder recorded, the current or the older form), not one the user added commands to (taking back leaves
    that one, so it is the user's). sub: which of the hooks (its main.py subcommand). The session report says the
    reminder is on: the working folder card's tick, and what upgrading keeps; handoff-inbox, whether the hooks for
    running sessions are on, so that a running session there can take a handoff in (the card's second
    tick, what upgrading keeps of them). Settings that cannot be read or parsed: the report as present (they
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
    """Whether a session running in folder can take a handoff in (the working folder card's second tick): the
    hooks for running sessions on (the one taking handoffs in, active) with the reminder (the
    session report, active). They go in only with it, and only where it is does starting write them again (Git Bash
    installed or removed, a portable install folder moved): without it they may run a Python or a shell no longer
    there, so they count as off, and turning the hooks back on writes all four as they are written now."""
    return active(root, folder) and active(root, folder, installer.HANDOFF)


def keeps_shells():
    """Whether the hooks already in a folder keep the shell they are written for when they are written again (only
    the install folder as it is now and the current form change): where it cannot be told whether Claude Code finds
    a Git Bash (install_snapshot.git_bash: NOT_SURE), a hook that works stays one that works. New ones follow
    install_snapshot.hook_shell (PowerShell then). Every write (install) and the start's check (current) ask here."""
    return not installer.hook_shell_sure()


def current(root, folder):
    """Whether each of this installation's hooks in folder's settings (not one the user added commands to) is already
    the one it writes now: this install folder as it is spelled now, the current form, for the shell Claude Code
    would run it in now (install_snapshot.hook_shell: Git Bash installed or removed since makes it another), and none
    of them missing (the session report; the three for running sessions where the one taking handoffs in is there:
    a stray one of them without it counts for nothing, as merging leaves it). Then keeping what is there changes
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
    shell, keep = installer.hook_shell(), keeps_shells()
    running = installer._running_there(hooks, forms, roots)
    found = set()
    for event, subs in installer.HOOK_EVENTS:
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
                if not installer._same_command(command, {now["command"]}) or entry.get("shell") != now.get("shell"):
                    return False
                found.add(mine)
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
                               aliases=spellings, keep_shells=keeps_shells())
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
                               aliases=spellings, keep_shells=keeps_shells())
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


def take_back(root, folder, me, rollback):
    """Takes out of a working folder's Claude settings what this installation merged, as uninstalling does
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
    with _guard(root):
        records = installer.identity_records(root)
        _keep(rollback, records)
        _keep(rollback, registry(root))
        if not folder.is_dir():
            installer.forget_identity(root, folder)
            forget(root, folder, rollback=rollback)
            return   # the folder is gone, and what was merged into it
        roots = aliases(root, folder)
        merged = present(root, folder)
        if not merged and installer._identity_record(installer._load_identity_records(root), folder) is None:
            forget(root, folder, rollback=rollback)
            return   # nothing of ours is in it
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
                    return   # no settings left to take anything back from
                raise ValueError(path)
            settings = json.loads(path.read_bytes().decode("utf-8-sig"), parse_constant=installer.invalid_constant)
            if not isinstance(settings, dict):
                raise ValueError(path)
        except (OSError, ValueError):
            if not merged:
                return   # without our hook unlinking goes on; the record stays for the uninstaller
            raise i18n.coded(ValueError("Claude 设置无法自动清理，请检查 settings.local.json"),
                             "workdir_settings") from None
        for item in (path, backup):
            _keep(rollback, item)
        _quiet(installer.unmerge_settings, root, folder, me, False, aliases=roots)
        forget(root, folder, rollback=rollback)


def drop_running(root, folder, rollback=None):
    """The user turned the hooks for running sessions off (the tick): this installation's three (install_snapshot.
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


def view(root, entry, config, data):
    """For the working folder card: whether the hook in the linked folder's settings is on now (active); with none
    linked, whether linking puts it there (wanted)."""
    folder = workdir(entry, root) if entry.get("workdir") or legacy_hook_target(entry) else None
    if folder is None:
        return wanted(config, data)
    return active(root, folder)


def view_running(root, entry):
    """For the working folder card: whether the linked folder has the hooks for running sessions (takes_handoffs)."""
    folder = workdir(entry, root) if entry.get("workdir") or legacy_hook_target(entry) else None
    return folder is not None and takes_handoffs(root, folder)


def _restore_reminder(root, folder, me, group, version):
    """First start of a version, for a recorded 'on'. Refresh existing hooks as on any start.
    For a missing reminder use the switch's merge and rollback, leaving the running-session choice alone."""
    from .state import Store
    fields = dict(folder=str(folder), repo=group, version=version)
    try:
        if not folder.is_dir():
            raise FileNotFoundError(folder)
        if current(root, folder):
            return
        on = active(root, folder)
        with ExitStack() as undo:
            install(root, folder, me, group=group, rollback=undo, keep_me=on)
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
    the working folder card's second tick only). The folder of an older
    whole-repository group without the workdir key is its own clone, where older versions wrote the hook
    (hook_folder for uninstalling). On the first start of an installed version (restore_version), both kinds of
    folder also get a missing reminder back if the registry says it is on. A recorded folder no longer
    linked to any group is taken back. Never raises for one folder; returns the notes."""
    root = Path(root)
    notes = []
    linked = set()
    for entry in config.get("repos", ()):
        if not isinstance(entry, dict):
            continue
        folder = installer.hook_folder(root, entry)
        older = folder is None
        folder = folder or installer.hook_folder(root, entry, uninstall=True)
        me = entry.get("me")
        if not folder or not isinstance(me, str) or not me.strip():
            continue
        if restore_version and _key(folder) in linked:
            continue
        linked.add(_key(folder))
        rec = record(load(root), folder)
        if restore_version and not preview and rec and rec.get("on") is True:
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
    """Whether the instruction switch is on (the default for both)."""
    from . import settings
    return settings.value(settings.load(data), key)


def render(devices, lang, groups=None):
    """The section: how to hand off to this device's other devices and draft group letters, with the groups' keys
    and folders as data only."""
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
    around it as it is: its byte order mark, its line breaks, and no more than the line break added before it."""
    bom = "\ufeff" if text.startswith("\ufeff") else ""
    text = text.removeprefix(bom)
    newline = "\r\n" if text.partition("\n")[0].endswith("\r") else "\n"
    body = body.replace("\n", newline)
    match = BLOCK.search(text)
    if text.count(BEGIN) != int(bool(match)) or text.count(END) != int(bool(match)):
        raise ValueError(name)  # Ambiguous or truncated user edit.
    if match:
        prefix = text[:match.start()]
        if not body and row.get("separator"):
            separator = row["separator"]
            prefix = prefix.removesuffix("\n" if separator is True else separator)
        return bom + prefix + body + text[match.end():]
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


def _digest(section):
    return hashlib.sha256(section.replace("\r\n", "\n").rstrip("\n").encode("utf-8")).hexdigest()


def _legacy_section(section):
    """Older records lack a digest. Check the template allowing for different rosters, languages and paths."""
    from . import i18n
    lines = section.replace("\r\n", "\n").rstrip("\n").split("\n")
    if len(lines) == 3:   # recorded single-line section
        return True
    if len(lines) != 12:
        return False
    if not any((lines[1], lines[3], lines[7]) == (i18n.t("device_peers", lang), i18n.t("device_send_hint", lang),
                                                 i18n.t("group_rules", lang)) for lang in i18n.LANGS):
        return False
    try:
        if not all(isinstance(json.loads(lines[i]), dict) for i in (2, 8)):
            return False
    except (ValueError, RecursionError):
        return False
    commands = ("handoff --to DEVICE --stdin", "handoff --confirm PREVIEW_HASH", "send-status TASK_ID",
                "send --group KEY --body-stdin", "send --confirm PREVIEW_HASH")
    return all(lines[i].endswith(" " + command) for i, command in zip((4, 5, 6, 9, 10), commands))


def _section(path, body, row, info, *, restore=False):
    """Replace only a recorded section. Remember manual removal separately from an empty roster or uninstall."""
    old = _read(path)
    match = BLOCK.search(old.removeprefix("\ufeff"))
    if row.get("removed"):
        return
    if match:
        section = match.group()
        if not row.get("written"):
            raise ValueError(path.name)   # another installation's section
        unchanged = _digest(section) == row["digest"] if "digest" in row else _legacy_section(section)
        if not unchanged:
            raise ValueError(path.name)
    elif not restore and BEGIN not in old and END not in old and row.get("written"):
        row.update(written=False, removed=True)
        return
    new = _replace(old, body, row, path.name)
    if old != new:
        if not new and row.get("created"):
            path.unlink()
        else:
            row.setdefault("created", not path.exists())
            _write_target(path, new, info)
    if body:
        row["digest"] = _digest(body)
    row["written"] = bool(body)


def _rules_folder(root, rows, folder, body, *, reset=False, group=None, rollback=None):
    """CLAUDE.local.md of folder as body says (see _section), kept out of Git and recorded in rows. Raises
    ValueError coded workdir_tracked when Git tracks it (or a .gitignore brings it back), OSError without Git."""
    from . import i18n
    from .state import safe_child
    folder = Path(folder)
    rec = record(rows, folder)
    row = dict((rec or {}).get("rules") or {})
    if reset:
        row.pop("removed", None)
        if body:
            row.pop("unlinked", None)
    if row.get("removed") or row.get("unlinked"):
        _settle(rows, rec, rollback)
        return
    if not body or not folder.is_dir():
        # Off, no longer linked, or the folder is gone (and its file with it): the section comes out.
        if rec is None:
            return
        if row.get("written") and folder.is_dir():
            target = safe_child(folder, RULES)
            _keep(rollback, target)
            info = Path(rec["exclude"]).parent if rec.get("exclude") else folder
            _section(target, "", row, info if info.is_dir() else folder)
        if row.get("removed") and not reset:
            rec["rules"] = row
        else:
            rec.pop("rules", None)
        rec.pop("rules_failed", None)
        _settle(rows, rec, rollback)
        return
    target = safe_child(folder, RULES)
    if not folder.is_absolute() or folder.resolve(strict=True) != folder:
        raise ValueError(RULES)
    exclude, lines, tracked = repository(folder, root, (RULES,))
    if tracked:
        raise i18n.coded(ValueError("Git 已跟踪该文件夹的 CLAUDE.local.md，Dot Bridge 不往里写交接说明，"  # i18n: wire
                                    "免得本机路径被提交进群仓库。请先让 Git 不再跟踪它（git rm --cached），"  # i18n: wire
                                    "或关掉“工作目录里的 AI 交接说明”"),
                         "workdir_tracked")
    there = lines if os.path.lexists(target) else []
    added, joined = ([], False) if exclude is None else _add_lines(exclude, lines, rollback)
    _keep(rollback, target)
    try:
        if exclude is not None and not _ignored(folder, root, (RULES,)):
            raise i18n.coded(ValueError(NOT_IGNORED), "workdir_tracked")
        _section(target, body, row, exclude.parent if exclude is not None else folder, restore=reset)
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


def _bodies(root, config, data, lang=None):
    """(the section for the working folders, the one for the global files, the folders that get a section, by
    group): the global files get it only while it has something to say (a group, or other devices to hand off to)."""
    from . import i18n
    from .groups import group_key
    from .state import read_json
    state = read_json(Path(data) / "state.json", {}) or {}
    devices = state.get("devices", {}) or {}
    groups = {group_key(r): r.get("workdir") for r in config.get("repos", []) if isinstance(r, dict)}
    body = render(devices, lang or i18n.current(data), groups)
    me = devices.get("repo", {}).get("me")
    peers = devices.get("status") == "active" and any(m.get("id") != me for m in devices.get("members", []))
    folders = [Path(f) for f in groups.values() if isinstance(f, str) and f]
    folders += [Path(f) for f in (state.get("card_workspaces", {}) or {}).values() if isinstance(f, str) and f]
    return body, body if groups or peers else "", folders


def reconcile(root, config, data=None, *, add=(), lang=None):
    """CLAUDE.local.md in the working folders and the sections in the global AI instruction files, as the settings
    say: refresh linked and continued folders and installed tools, and take back obsolete sections. A new link
    or continuation (add) restores instructions in that folder. Switching off clears the manual removal record.
    Returns whether every one is as the settings say (failures are recorded for the settings to show)."""
    root = Path(root)
    data = Path(data) if data is not None else locations.data_dir(root)
    if not data.exists() and not config.get("repos"):
        return True
    from . import projects, settings
    from .state import Store
    # The project list follows the groups' working folders at the same moments (Dot Bridge's own data, not the
    # user's files; it was refreshed with the instructions before they came here).
    projects.groups(Store(data), config)
    with _guard(root, data):
        document = _document(root)
        if document is None:
            return False
        rows, globals_ = document["folders"], document["globals"]
        saved = settings.load(data)
        if isinstance(saved, settings.Unreadable):
            return False   # an explicit opt-out may be unreadable
        project = settings.value(saved, "project_instructions")
        global_on = settings.value(saved, "global_instructions")
        body = global_body = ""
        wanted_folders = []
        if project or global_on:
            body, global_body, wanted_folders = _bodies(root, config, data, lang)
        wanted_keys = {_key(f) for f in wanted_folders}
        ok = True
        candidates = {_key(r["folder"]): Path(r["folder"]) for r in rows if r.get("rules") or r.get("rules_failed")}
        linked = {_key(f) for f in add}
        if project:
            candidates.update((_key(f), f) for f in wanted_folders)
        for key, folder in sorted(candidates.items()):
            want = project and key in wanted_keys
            try:
                _rules_folder(root, rows, folder, body if want else "", reset=not project or key in linked)
            except (OSError, ValueError, RuntimeError) as error:
                ok = False
                rec = record(rows, folder)
                if rec is None:
                    rec = dict(folder=str(folder), group=None, roots=[], exclude=None, lines=[], needs=[], on=False,
                               merged=False)
                    rows.append(rec)
                tracked = getattr(error, "ui_code", None) == "workdir_tracked" and str(error) != NOT_IGNORED
                rec["rules_failed"] = "tracked" if tracked else "error"
        ok = _globals(globals_, global_body, on=global_on) and ok
        _save(root, rows, globals_=globals_)
        return ok


def _globals(globals_, body, *, on):
    """Discover installed tools while there is something to write. Retain manual removals across refreshes."""
    from .state import safe_child
    names = {_key(g["path"]) for g in globals_}
    current = {_key(path): path for path in targets().values()}
    if on and body:
        for path in current.values():
            if path.parent.is_dir() and _key(path) not in names:
                globals_.append(dict(path=str(path)))
                names.add(_key(path))
    ok = True
    for row in list(globals_):
        path = Path(row["path"])
        # A file that is no longer the tool's (CODEX_HOME or CLAUDE_CONFIG_DIR now points elsewhere): taken out.
        content = body if on and _key(path) in current else ""
        try:
            if not path.is_absolute() or path.name not in GLOBAL_NAMES:
                raise ValueError(path.name)
            if content and not path.parent.is_dir():
                row["written"] = False   # the tool was uninstalled: written again if it comes back
                row.pop("failed", None)
                continue
            target = safe_child(path.parent, path.name)
            if content or row.get("written"):
                _section(target, content, row, target.parent)
        except (OSError, ValueError, RuntimeError):
            row["failed"] = True
            ok = False
            continue
        row.pop("failed", None)
        if not on or (not row.get("removed") and not content):
            globals_.remove(row)
    return ok


def preview_globals(root, config, data, lang=None):
    """What turning the global files on writes, for the settings: the files (each existing tool's), the
    tools not installed, and the section."""
    found = {tool: path for tool, path in targets().items() if path.parent.is_dir()}
    _, body, _ = _bodies(root, config, data, lang)
    return dict(files=[str(path) for path in found.values()],
                missing=[tool for tool in targets() if tool not in found], body=body)


def clear(root, *, preview=False):
    """Uninstalling: every section this installation wrote (CLAUDE.local.md, the global files) taken out, the user's
    text around it as it is. Prints what it does. Returns what it could not take out (a section changed so that it
    cannot be found cleanly, a file it cannot read or write), for the user to do by hand. Reinstalling discovers
    eligible files again."""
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
            print(installer._installer_text(f"从 {path} 去掉 Dot Bridge 写的说明",  # i18n: cli
                                            f"Removing Dot Bridge's section from {path}",
                                            f"{path} から Dot Bridge が書いた説明を削除します"))  # i18n: cli
            if preview:
                continue
            try:
                if not os.path.lexists(path):
                    section.update(written=False, removed=True)
                else:
                    info = path.parent if section is row else (Path(row["exclude"]).parent if row.get("exclude")
                                                               else path.parent)
                    _section(path, "", section, info if info.is_dir() else path.parent)
                    if BEGIN in _read(path) or END in _read(path):
                        raise ValueError(path.name)
            except (OSError, ValueError, RuntimeError) as error:
                residue.append(dict(path=str(path), reason=installer._installer_text(
                    f"说明仍在（{error}），请手动删掉 {BEGIN} 与 {END} 之间的内容",  # i18n: cli
                    f"The section remains ({error}). Delete what is between {BEGIN} and {END} by hand",
                    f"説明が残っています（{error}）。{BEGIN} と {END} の間を手動で削除してください")))  # i18n: cli
                continue
            if section is row:
                if not section.get("removed"):
                    globals_.remove(row)
            else:
                if not section.get("removed"):
                    row.pop("rules")
                row.pop("rules_failed", None)
                _settle(rows, row)
        if not preview:
            _save(root, rows, globals_=globals_)
    return residue


def startup(root, config, data=None):
    """Starting: refresh sections and existing hooks (a hook written before the portable
    folder was moved runs from where it is now; sections say what is true now; what the settings turned off goes).
    Never raises; returns whether everything is as it should be."""
    from . import health
    from .state import read_json, write_json
    root = Path(root)
    data = Path(data) if data is not None else locations.data_dir(root)
    try:
        if not config.get("repos") and not data.exists():
            return True
        with _guard(root, data):
            # The resident on both platforms reaches here after Setup or an in-app update.
            # An unversioned checkout has no install event. Scans and backend changes never consume it.
            version = health.install_code(root)
            marker = data / "hook_version.json"
            restore = None
            if version:
                with suppress(OSError, ValueError):
                    if read_json(marker) != version:
                        restore = version
            sync(root, config, as_is=True, restore_version=restore)
            if restore:
                with suppress(OSError):
                    write_json(marker, restore)
            return reconcile(root, config, data)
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
    """The settings' line about the sections: tools not installed (while the global files are on), folders whose
    CLAUDE.local.md Git tracks, sections that could not be written."""
    from . import i18n
    document = _document(Path(root)) or {"folders": [], "globals": []}
    parts = [i18n.t("project_rules", lang)]
    if setting(data, "global_instructions"):
        missing = [tool for tool, path in targets().items() if not path.parent.is_dir()]
        if missing:
            parts.append(i18n.t("rules_not_installed", lang, tools=", ".join(missing)))
    tracked = [r["folder"] for r in document["folders"] if r.get("rules_failed") == "tracked"]
    if tracked:
        parts.append(i18n.t("rules_tracked", lang, folders=", ".join(tracked)))
    if any(r.get("rules_failed") == "error" for r in document["folders"]) or any(
            g.get("failed") for g in document["globals"]):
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
