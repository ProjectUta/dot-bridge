"""Folders on this computer that look like a clone of a group's repository: suggested as its working folder.

Only suggestions. Nothing is linked, written or kept; the page lists them and the user picks one, which then goes
through the usual checks (groupadmin._workdir). Three places are looked at, none of them deeper:
- the default working folder, the folders directly in it and its owner/name folder (where a group's folder goes in
  Dot Bridge's own work folder, the default when none is set);
- the folders Claude Code has opened: the names of the "projects" in .claude.json in the home folder (nothing else
  of that file), and only folders on this computer;
- the folders next to another group's working folder (directly in its parent).
A folder counts when its Git configuration, read as a file (no Git process is started), has an origin that names the
group's repository, read as a link is read when joining (groupadmin.parse_link). Left out: the group's own folder,
the other groups' folders and every folder that linking refuses anyway (the home folder, the root of a drive, a
folder in or around this installation other than its work folder, its data, a group's clone, the one chosen for the
group being joined among them). The look is bounded: so many entries, about a second, so many results. Nothing is
fetched: a file or folder whose content is not on this computer (a cloud drive's placeholder) is passed over before
anything in it is read.
"""
import json
import os
from pathlib import Path
import stat
import sys
import threading
import time

from .executable import ROOT
from .groupadmin import _configured, parse_link

SOURCES = ("default", "claude", "sibling")
RESULTS = 5                     # suggestions at most
ENTRIES = 4000                  # directory entries, project names and folders looked at, all places together
SECONDS = 1.0                   # and about the time the look may take
CLAUDE_JSON = 64 * 1024 * 1024  # a larger .claude.json is not read
GIT_FILE = 4096                 # a larger .git or commondir file is not one Git wrote
GIT_CONFIG = 1024 * 1024        # nor is a larger Git configuration read
WINDOWS = os.name == "nt"
MAC = sys.platform == "darwin"
HOME = None                     # the home folder whose .claude.json is read; None: Path.home() (tests set a fake one)
# macOS asks the user before a program reads in these folders (and on other volumes): a folder there (one Claude
# Code opened, or one next to another group's folder in the home folder) is looked at only when the default working
# folder or a group's working folder is there too, so it has been asked already.
MAC_GUARDED = ("Desktop", "Documents", "Downloads", "Library", "Movies", "Music", "Pictures")
# Windows: a reparse point that names another place (a junction, a symbolic link) has this bit in its tag. Other
# reparse points, the folders of a cloud drive among them, are folders like any other.
NAME_SURROGATE = 0x20000000
# Content that is not on this computer, so reading it would fetch it first: on Windows the attributes OFFLINE,
# RECALL_ON_OPEN and RECALL_ON_DATA_ACCESS (a cloud drive's placeholder), on macOS the flag SF_DATALESS.
NOT_HERE = 0x1000 | 0x40000 | 0x400000
MAC_DATALESS = 0x40000000
# One look reads .claude.json at a time: one that is large is not parsed again while it is being parsed.
_CLAUDE_LOCK = threading.Lock()


def candidates(key, repos, *, default=None, current=None, clone=None, data, home=None, root=ROOT, seconds=SECONDS,
               entries=ENTRIES, clock=time.monotonic):
    """Up to RESULTS folders for a group in the GitHub repository key (owner/name, groups.group_github), in the order
    found: [{"path": resolved path, "source": one of SOURCES}]. repos is the configuration's list of groups, current
    the group's own entry in it (None while it is joining), clone the folder of the group's own clone while it is
    joining (the one chosen for it, or Dot Bridge's in its data), default the default working folder, data Dot
    Bridge's data folder. The look runs in a thread of its own: one that hangs (a drive that does not answer) costs
    the caller about `seconds`, never much more, and what was found until then is the answer."""
    try:
        home = Path(home or HOME or Path.home())
    except (KeyError, OSError, RuntimeError):
        return []
    search = _Search(key, repos, default, current, Path(data), home, Path(root), clock() + seconds, entries, clock,
                     clone=clone)
    worker = threading.Thread(target=search.run, name="workdir-suggestions", daemon=True)
    worker.start()
    worker.join(seconds + 0.25)
    return search.result()


def _projects_only(pairs):
    """json object hook for .claude.json: an object keeps only its "projects" member, so whatever else is in the file
    (prompts, history, settings) is dropped as soon as it is read; the projects object keeps its names."""
    return {name: value if name == "projects" else None for name, value in pairs}


def _link(info):
    """A symbolic link or a junction: not followed (no loops, nothing elsewhere)."""
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_reparse_tag", 0) & NAME_SURROGATE)


def _here(info):
    """Its content is on this computer: reading it fetches nothing."""
    if getattr(info, "st_file_attributes", 0) & NOT_HERE:
        return False
    return not (MAC and getattr(info, "st_flags", 0) & MAC_DATALESS)


def _read(path, limit):
    """The bytes of a regular file of at most limit bytes whose content is here, else None. Its size and whether it
    is here are known before it is opened."""
    info = os.stat(path)
    if not stat.S_ISREG(info.st_mode) or info.st_size > limit or not _here(info):
        return None
    with open(path, "rb") as file:
        if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
            return None
        raw = file.read(limit + 1)
    return raw if len(raw) <= limit else None


def git_config_path(folder):
    """The configuration file of the Git repository whose work tree has its root at folder, found as Git finds it:
    .git is the repository, or a file "gitdir: <path>" (relative to folder) names it; a linked work tree's
    repository names the shared one in its commondir file (relative to it). None when folder has no .git."""
    dot = folder / ".git"
    try:
        info = os.lstat(dot)
        if not _here(info):
            return None
        if stat.S_ISDIR(info.st_mode):
            gitdir = dot
        elif stat.S_ISREG(info.st_mode):
            raw = _read(dot, GIT_FILE)
            text = raw.decode("utf-8", "replace").rstrip("\r\n") if raw else ""
            target = text[len("gitdir: "):] if text.startswith("gitdir: ") else ""
            if not target or "\n" in target:
                return None
            gitdir = folder / target
        else:
            return None
    except OSError:
        return None
    try:
        common = _read(gitdir / "commondir", GIT_FILE)
    except OSError:
        common = None
    line = common.decode("utf-8", "replace").strip() if common else ""
    return (gitdir / line if line else gitdir) / "config"


def origin_url(text):
    """remote.origin.url in the text of a Git configuration file, as `git config --get remote.origin.url` reads it
    there: the last value; sections and keys in any case, comments, quotes, escapes and continued lines. include and
    includeIf are not followed. None when there is none or Git would not read the file."""
    values = [value for value in config_values(text, "remote.origin.url") if isinstance(value, str)]
    return values[-1] if values else None


def _key_char(c):
    return c.isascii() and (c.isalnum() or c == "-")


def config_values(text, wanted):
    """The values of one variable (its full name: section and key in lower case, a subsection as written) in a Git
    configuration file's text, or [] when Git would stop at a bad line. A variable without "=" is True."""
    text = text.replace("\r\n", "\n")
    n = len(text)
    pos = 0
    section = None
    found = []
    while pos < n:
        c = text[pos]
        pos += 1
        if c.isspace():
            continue
        if c in "#;":
            end = text.find("\n", pos)
            pos = n if end < 0 else end + 1
            continue
        if c == "[":
            section, pos = _section(text, pos)
            if section is None:
                return []
            continue
        if not c.isascii() or not c.isalpha() or section is None:
            return []
        name = [c.lower()]
        while pos < n and _key_char(text[pos]):
            name.append(text[pos].lower())
            pos += 1
        while pos < n and text[pos] in " \t":
            pos += 1
        if pos >= n or text[pos] == "\n":
            value = True
        elif text[pos] != "=":
            return []
        else:
            value, pos = _value(text, pos + 1)
            if value is None:
                return []
        if section + "." + "".join(name) == wanted:
            found.append(value)
    return found


def _section(text, pos):
    """A section header after its "[": [base] or [base.sub] (all in lower case) or [base "sub"] (sub as written).
    (name, position after "]"), name None when Git would not read it."""
    n = len(text)
    base = []
    while True:
        if pos >= n:
            return None, pos
        c = text[pos]
        pos += 1
        if c == "]":
            return ("".join(base) or None), pos
        if c.isspace():
            if c == "\n":
                return None, pos
            while pos < n and text[pos].isspace():
                if text[pos] == "\n":
                    return None, pos
                pos += 1
            if pos >= n or text[pos] != '"':
                return None, pos
            pos += 1
            sub = []
            while True:
                if pos >= n or text[pos] == "\n":
                    return None, pos
                c = text[pos]
                pos += 1
                if c == '"':
                    break
                if c == "\\":
                    if pos >= n or text[pos] == "\n":
                        return None, pos
                    c = text[pos]
                    pos += 1
                sub.append(c)
            if pos >= n or text[pos] != "]":
                return None, pos
            return "".join(base) + "." + "".join(sub), pos + 1
        if not _key_char(c) and c != ".":
            return None, pos
        base.append(c.lower())


def _value(text, pos):
    """A value after "=" to the end of its line, as Git reads it: (value, position after the line), value None
    when Git would not read it (a quote left open, an unknown escape)."""
    n = len(text)
    out = []
    quote = comment = False
    space = 0
    while True:
        if pos >= n:
            return (None if quote else "".join(out)), pos
        c = text[pos]
        pos += 1
        if c == "\n":
            return (None if quote else "".join(out)), pos
        if comment:
            continue
        if c.isspace() and not quote:
            if out:
                space += 1
            continue
        if not quote and c in "#;":
            comment = True
            continue
        out.extend(" " * space)
        space = 0
        if c == "\\":
            if pos >= n:
                return None, pos
            c = text[pos]
            pos += 1
            if c == "\n":
                continue
            c = {"t": "\t", "b": "\b", "n": "\n", "\\": "\\", '"': '"'}.get(c)
            if c is None:
                return None, pos
            out.append(c)
        elif c == '"':
            quote = not quote
        else:
            out.append(c)


def _drive_type(drive):
    import ctypes
    return ctypes.windll.kernel32.GetDriveTypeW(drive + "\\")


class _Search:
    def __init__(self, key, repos, default, current, data, home, root, deadline, entries, clock, *, clone=None):
        self.key = key.casefold() if isinstance(key, str) else None
        # owner and name: the group's folder in the default working folder, as Dot Bridge lays out its work folder
        parts = key.split("/") if isinstance(key, str) else []
        self.parts = parts if len(parts) == 2 and all(part not in ("", ".", "..") for part in parts) else None
        self.clone = clone if isinstance(clone, (str, Path)) and str(clone) else None
        self.root_path = None   # the installation, resolved when the look starts
        self.repos = [entry for entry in repos if isinstance(entry, dict)] if isinstance(repos, list) else []
        self.default = default if isinstance(default, str) and default.strip() else None
        self.current = current
        self.data = data
        self.home = home
        self.root = root
        self.deadline = deadline
        self.left = entries
        self.clock = clock
        self.lock = threading.Lock()
        self.found = []
        self.seen = set()
        self.done = False
        self.drives = {}

    def result(self):
        with self.lock:
            self.done = True   # a look still running adds nothing from now on
            return [dict(row) for row in self.found]

    def spent(self):
        """Counts one more entry looked at. True once the look has to end."""
        self.left -= 1
        with self.lock:
            full = self.done or len(self.found) >= RESULTS
        return full or self.left < 0 or self.clock() > self.deadline

    def run(self):
        if not self.key:
            return
        own, others, workdirs = None, [], []
        for entry in self.repos:
            for field in ("path", "workdir"):
                value = entry.get(field)
                if not isinstance(value, str) or not value:
                    continue
                try:
                    path = _configured(value)
                except (OSError, RuntimeError, ValueError):
                    continue
                if entry is self.current and field == "workdir":
                    own = path
                    continue
                others.append(path)   # the group's own clone too: linking refuses it like the other groups' folders
                if field == "workdir":
                    workdirs.append(path)
        try:
            if self.clone:
                others.append(_configured(str(self.clone)))
            self.refused = [self.data.resolve()] + others
            self.root_path = self.root.resolve()
            self.home_path = self.home.resolve()
        except (OSError, RuntimeError, ValueError):
            return
        self.own = os.path.normcase(str(own)) if own else None
        self.allowed = self.guarded_allowed(workdirs)
        for folder, source in self.places(workdirs):
            if self.spent():
                return
            try:
                self.consider(folder, source)
            except (OSError, RuntimeError, ValueError):
                continue

    def places(self, workdirs):
        if self.default:
            base = Path(os.path.expandvars(self.default)).expanduser()
            if base.is_absolute():
                yield base, "default"   # the folder itself, a link too: the user chose it
                nested = self.nested(base)
                if nested is not None:
                    yield nested, "default"
                for child in self.children(base):
                    yield child, "default"
        # The last names first: Claude Code adds a folder at the end when it first opens it, so the limit leaves out
        # the ones opened long ago. Each name counts once: a folder when it is looked at, any other name here.
        for name in reversed(self.claude_projects()):
            folder = Path(name)
            if name.isprintable() and folder.is_absolute() and not self.remote(folder):
                yield folder, "claude"
            elif self.spent():
                return
        parents = {}
        for workdir in workdirs:
            parents.setdefault(os.path.normcase(str(workdir.parent)), workdir.parent)
        for parent in parents.values():
            for child in self.children(parent):
                yield child, "sibling"

    def children(self, folder):
        """The folders directly in folder by name, without links or junctions (no loops, nothing elsewhere) and
        without those whose content is not here (as the listing says, before they are opened)."""
        names = []
        try:
            with os.scandir(folder) as listing:
                for entry in listing:
                    if self.spent():
                        break
                    try:
                        if not entry.is_dir(follow_symlinks=False):
                            continue
                        info = entry.stat(follow_symlinks=False)
                        if not _link(info) and _here(info):
                            names.append(entry.name)
                    except OSError:
                        continue
        except OSError:
            return []
        return [folder / name for name in sorted(names, key=str.casefold)]

    def nested(self, base):
        """base/owner/name, where Dot Bridge's work folder (the default working folder unless one is set) keeps a
        group's folder. None when it is not there, or a link, a junction or a folder whose content is not here is on
        the way below base (not followed, as in the folders directly in it)."""
        if self.parts is None:
            return None
        path = base
        for name in self.parts:
            path = path / name
            try:
                info = os.lstat(path)
            except OSError:
                return None
            if _link(info) or not stat.S_ISDIR(info.st_mode) or not _here(info):
                return None
        return path

    def claude_projects(self):
        """The names in the "projects" object of .claude.json in the home folder. Only the names are taken; nothing
        of the file is kept, logged or passed on. None when it is missing, too large or not such an object, or while
        another look is reading it."""
        if not _CLAUDE_LOCK.acquire(blocking=False):
            return []
        try:
            raw = _read(self.home / ".claude.json", CLAUDE_JSON)
            settings = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_projects_only) if raw else None
        except (OSError, ValueError, RecursionError):
            return []
        finally:
            _CLAUDE_LOCK.release()
        projects = settings.get("projects") if isinstance(settings, dict) else None
        return [name for name in projects if isinstance(name, str)] if isinstance(projects, dict) else []

    def remote(self, folder):
        """On Windows: a folder on another computer (a share, a network drive) or on a drive that is not there."""
        if not WINDOWS:
            return False
        text = str(folder)
        if text.startswith("\\\\") and not (text.startswith("\\\\?\\") and not text[4:].upper().startswith("UNC\\")):
            return True
        drive = folder.drive.removeprefix("\\\\?\\").upper()
        if len(drive) != 2 or drive[1] != ":":
            return True
        if drive not in self.drives:
            try:
                self.drives[drive] = _drive_type(drive)
            except (AttributeError, OSError):
                self.drives[drive] = 0
        return self.drives[drive] not in (2, 3, 6)   # removable, fixed, RAM disk

    def guarded_top(self, folder):
        for name in MAC_GUARDED:
            top = self.home / name
            if folder.is_relative_to(top):
                return top
        parts = folder.parts
        if len(parts) >= 3 and parts[1] == "Volumes":
            return Path(*parts[:3])
        return None

    def guarded_allowed(self, workdirs):
        """macOS: the guarded folders the user has given Dot Bridge already (a working folder is there)."""
        if not MAC:
            return set()
        folders = list(workdirs)
        own = self.current.get("workdir") if isinstance(self.current, dict) else None
        for value in (self.default, own):
            if isinstance(value, str) and value:
                folders.append(Path(os.path.expandvars(value)).expanduser())
        return {top for top in map(self.guarded_top, folders) if top is not None}

    def mac_allowed(self, folder):
        """macOS: not in a guarded folder, or in one the user has given already. Asked before anything in it is
        read: a folder next to another group's (in the home folder, say) may be one of them."""
        if not MAC:
            return True
        top = self.guarded_top(folder)
        return top is None or top in self.allowed

    def mac_linked(self, folder):
        """macOS: a link on the way to a folder Claude Code opened. Where it leads may be a guarded folder and
        following it would look there, so the folder is passed over. Looked at from the top down: nothing past a
        link is touched."""
        if not MAC:
            return False
        path = Path(folder.anchor)
        for name in folder.parts[1:]:
            path = path / name
            if _link(os.lstat(path)):
                return True
        return False

    def consider(self, folder, source):
        if not self.mac_allowed(folder) or (source == "claude" and self.mac_linked(folder)):
            return
        if not _here(os.stat(folder)):
            return
        config = git_config_path(folder)
        raw = _read(config, GIT_CONFIG) if config else None
        url = origin_url(raw.decode("utf-8-sig", "replace")) if raw else None
        if not url or not url.startswith(("https://github.com/", "git@github.com:")):
            return
        if parse_link(url).casefold() != self.key:
            return
        path = folder.resolve(strict=True)
        mark = os.path.normcase(str(path))
        if mark == self.own or mark in self.seen or self.refuses(path):
            return
        with self.lock:
            if self.done or len(self.found) >= RESULTS:
                return
            self.seen.add(mark)
            self.found.append({"path": str(path), "source": source})

    def refuses(self, path):
        """What linking refuses for this group anyway: the home folder, a drive's root, a folder in or around this
        installation other than one in its work folder, its data (the groups' clones), a group's clone (this group's
        too, the one chosen while joining among them) or another group's folder (groupadmin._workdir and
        _check_locations)."""
        if path.parent == path or path == self.home_path:
            return True
        root = self.root_path
        if root is not None and (path.is_relative_to(root) or root.is_relative_to(path)) \
                and not path.is_relative_to(root / "work"):
            return True
        return any(path.is_relative_to(other) or other.is_relative_to(path) for other in self.refused)
