"""Where a group keeps its things in its repository, and which group a path there belongs to.

The default group lives in .bridge/. Another group of the same repository lives in .bridge/groups/<name>/ and has
the default group's layout. The folder a group lives in is its root (bridge_root, from the group's own entry in
config.json, never from a letter or a page); everything in it comes from paths(root). These paths are spelled here and
nowhere else (tests.test_bridge_paths_static).

Each group is joined on its own, into a clone of its own that checks out its root alone (sparse): the default group's
leaves the other groups' folders out. Every group's traffic is reviewed in its own root only and written there only
(send._verify), and names that a case-insensitive checkout would take for another one warn (tree_alarms).
"""
from dataclasses import dataclass
from functools import cache
import os
import re
import unicodedata

DEFAULT_ROOT = ".bridge"
GROUPS = DEFAULT_ROOT + "/groups"
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
TREE, FILE = b"040000", b"100644"
# Which names tree_alarms finds. A record of a scan that looked at fewer has another one, or none: all are new to it.
CHECK_VERSION = 1
# A group's files, by what writes them: a minor protocol upgrade, any protocol upgrade, creating the group.
MINOR_FILES = ("PROTOCOL.md", "TEMPLATE.md")
UPGRADE_FILES = (*MINOR_FILES, "VERSION")
DOCUMENTS = ("PROTOCOL.md", "TEMPLATE.md", "contracts.md", "README.md", "VERSION")
# Sparse checkout of a default group's clone: its own root without the other groups' folders. The first pattern is
# the one from before they were left out (groupadmin.hide_subgroups).
SPARSE_BEFORE = b"/" + DEFAULT_ROOT.encode("ascii") + b"/\n"
EXCLUDE_GROUPS = b"!/" + GROUPS.encode("ascii") + b"/"
SPARSE = SPARSE_BEFORE + EXCLUDE_GROUPS + b"\n"


def sparse(root):
    """The sparse checkout of the clone of the group whose root is root: its own folder and nothing else."""
    paths(root)   # a group's root, or ValueError
    return SPARSE if root == DEFAULT_ROOT else b"/" + root.encode("ascii") + b"/\n"


def subgroup_name(root):
    """The folder name of the group whose root is root, None for the default group: what its comments on GitHub
    begin with ([name]), and what this device may show of it before its GROUP.md is reviewed."""
    paths(root)
    return None if root == DEFAULT_ROOT else root[len(GROUPS) + 1:]


@dataclass(frozen=True)
class Paths:
    """One group's paths in its repository (paths)."""
    root: str
    inbox: str
    archive: str
    status: str
    contracts: str            # the roster
    version: str
    protocol: str
    group_info: str           # GROUP.md, which a group may have (groupinfo): a new one has it, an older one may not
    minor: frozenset          # what a minor protocol upgrade writes (MINOR_FILES)
    upgrade: frozenset        # what any protocol upgrade writes (UPGRADE_FILES)
    empty_files: tuple        # the placeholders of the folders a new group starts with
    bridge_files: frozenset   # everything a new group starts with: the documents, GROUP.md and the placeholders


def bridge_root(repo):
    """The root of a group, from its entry in config.json (or its scan_inputs): .bridge for the default group,
    .bridge/groups/<name> for an entry with a subgroup."""
    name = repo.get("subgroup")
    if name is None:
        return DEFAULT_ROOT
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise ValueError(f"invalid subgroup: {name!r}")
    return f"{GROUPS}/{name}"


@cache
def paths(root):
    """The paths of the group whose root is root (bridge_root, group_roots): no other folder is one."""
    if root != DEFAULT_ROOT and not (root.startswith(GROUPS + "/") and NAME.fullmatch(root[len(GROUPS) + 1:])):
        raise ValueError(f"not a group's root: {root!r}")

    def files(names):
        return tuple(f"{root}/{name}" for name in names)

    empty = files(("archive/.gitkeep", "inbox/.gitkeep", "status/.gitkeep"))
    group_info = f"{root}/GROUP.md"
    return Paths(root=root, inbox=f"{root}/inbox", archive=f"{root}/archive", status=f"{root}/status",
                 contracts=f"{root}/contracts.md", version=f"{root}/VERSION", protocol=f"{root}/PROTOCOL.md",
                 group_info=group_info, minor=frozenset(files(MINOR_FILES)),
                 upgrade=frozenset(files(UPGRADE_FILES)), empty_files=empty,
                 bridge_files=frozenset(files(DOCUMENTS)).union(empty, {group_info}))


def owns(root, path):
    """Whether path is a well-formed file path of the group whose root is root, comparing bytes.

    The default group does not own the other groups' folders under .bridge/groups/.
    """
    if not isinstance(path, str) or "\\" in path or any(part in ("", ".", "..") for part in path.split("/")):
        return False
    if not path.startswith(root + "/"):
        return False
    return root != DEFAULT_ROOT or not path.startswith(GROUPS + "/")


def root_of(path, roots):
    """The root in roots that owns path, or None."""
    return next((root for root in sorted(roots, key=len, reverse=True) if owns(root, path)), None)


def in_other_group(root, path):
    """Whether path is under .bridge/groups/ and not in the group whose root is root: a group there, or a name there
    that is none. By its prefix alone (not owns): a malformed path there counts too."""
    return path.startswith(GROUPS + "/") and (root == DEFAULT_ROOT or not path.startswith(root + "/"))


def in_another_group(root, path):
    """Whether path is in the folder of a group other than the one whose root is root: another group's under
    .bridge/groups/ (in_other_group), or, for a group there, the default group's (owns)."""
    return in_other_group(root, path) or root != DEFAULT_ROOT and owns(DEFAULT_ROOT, path)


def in_bridge(path):
    """Whether path is .bridge or in it, also under a name that a checkout may take for .bridge (tree_alarms)."""
    return same_name(path.split("/", 1)[0], DEFAULT_ROOT)


def same_name(first, second):
    """Whether a case-insensitive file system (Windows, macOS) may take two names for one."""
    return _fold(first) == _fold(second)


def _fold(name):
    # Case as Windows and macOS compare it, composed forms, and the code points HFS+ ignores in names. Of a path too.
    if name.isascii():
        return name.lower()
    name = unicodedata.normalize("NFC", "".join(c for c in name if c not in _IGNORED))
    return unicodedata.normalize("NFC", name.upper().casefold())


_IGNORED = frozenset("\u200c\u200d\u200e\u200f\u202a\u202b\u202c\u202d\u202e"
                     "\u206a\u206b\u206c\u206d\u206e\u206f\ufeff")


def _taken_for(names):
    """{name: another of names} for those of names (or paths) that a checkout may take for one another."""
    alike = {}
    for name in names:
        alike.setdefault(_fold(name), []).append(name)
    return {name: next(other for other in same if other != name)
            for same in alike.values() if len(same) > 1 for name in same}


def _records(out):
    """(path, (mode, object ID)) for each entry of an ls-tree -z."""
    for record in out.split(b"\0"):
        if record:
            metadata, raw = record.split(b"\t", 1)
            mode, _, oid = metadata.split()
            yield raw.decode("utf-8", "surrogateescape"), (mode, oid)


def _listing(git, sha, *directories):
    """{directory: {name: (mode, object ID)}} for the entries right inside each directory at one commit, in one ls-tree.
    The empty string is the top of the tree."""
    found = {directory: {} for directory in directories}
    paths = [directory + "/" for directory in directories if directory]
    if len(paths) != len(directories) and paths:
        raise ValueError("list the top of the tree on its own")
    for path, entry in _records(git.run("ls-tree", "-z", sha, "--", *paths).stdout):
        directory, _, name = path.rpartition("/")
        if directory in found:
            found[directory][name] = entry
    return found


def _mode(entries, name):
    return entries.get(name, (None, None))[0]


def _subgroups(git, sha, bridge):
    """(roots, warnings) for .bridge/groups/ at sha, given the entries of .bridge/."""
    if _mode(bridge, "groups") != TREE:
        return frozenset(), {}
    entries = _listing(git, sha, GROUPS)[GROUPS]
    # Two names here that differ only in case always include one that is not a valid name: that one is reported,
    # not the real group beside it, whose letters are its own.
    other = _taken_for(entries)
    alarms = {f"{GROUPS}/{name}": (*entry, f"{GROUPS}/{other[name]}" if name in other else None)
              for name, entry in entries.items() if not NAME.fullmatch(name)}
    candidates = [f"{GROUPS}/{name}" for name, (mode, _) in entries.items() if mode == TREE and NAME.fullmatch(name)]
    if not candidates or "DEVICES" in bridge:
        return frozenset(), alarms
    listing = _listing(git, sha, *candidates)
    return frozenset(root for root in candidates if _mode(listing[root], "PROTOCOL.md") == FILE), alarms


def group_roots(git, sha):
    """The roots of the groups at sha. The default group: .bridge/PROTOCOL.md is a file (executable too: such a
    group can be joined, groupadmin.add_group). Another one: .bridge/groups and .bridge/groups/<name> are trees, the
    name is lowercase ASCII as NAME says, and <root>/PROTOCOL.md is a plain file. A device repository (.bridge/DEVICES)
    has none."""
    bridge = _listing(git, sha, DEFAULT_ROOT)[DEFAULT_ROOT]
    if "DEVICES" in bridge:
        return frozenset()
    default = {DEFAULT_ROOT} if _mode(bridge, "PROTOCOL.md") in (FILE, b"100755") else ()
    return _subgroups(git, sha, bridge)[0].union(default)


def folder_roots(folder, kind, names):
    """The roots of the groups in a work tree on this disk (folder), as group_roots tells them at a commit, from the
    names there alone: nothing is opened. kind(path): "file" or "folder" for a plain one, None when there is nothing,
    anything else for what is neither (a link); names(path): the names of the plain folders right in a folder. Only
    a hint (swall.discovery): joining asks the remote again."""
    bridge = folder / DEFAULT_ROOT
    if kind(bridge) != "folder" or kind(bridge / "DEVICES") is not None:
        return []
    roots = [DEFAULT_ROOT] if kind(folder / paths(DEFAULT_ROOT).protocol) == "file" else []
    if kind(folder / GROUPS) == "folder":
        roots += [root for root in (f"{GROUPS}/{name}" for name in names(folder / GROUPS) if NAME.fullmatch(name))
                  if kind(folder / paths(root).protocol) == "file"]
    return roots


def tree_alarms(git, sha, root=None):
    """{path: (mode, object ID, other)} at sha of the names that warn and never pass as letters. root: the group in
    whose folder to look; None: in every group's, as a checkout of the whole repository has them.

    A checkout on a case-insensitive file system writes these into a folder that the path filters, which compare
    bytes, do not review, or lets one file stand for the other. Beside the groups' folders, that name alone: a
    top-level name spelled like .bridge, a .bridge/ entry spelled like groups, an entry of .bridge/groups/ that is not
    a valid group name (which also catches one spelled like a group beside it). In a group's folder, at every level,
    all the names that come to one place: PROTOCOL.md and protocol.md, inbox and Inbox, and a file that both of these
    have. other is the path it may be taken for, None for a name in .bridge/groups/ that is like no other there. A
    folder in a group's has None for its object ID: what is in it is reviewed by its own path, and a letter that comes
    into inbox does not make it another name.
    """
    top = _listing(git, sha, "")[""]
    alarms = {name: (*entry, DEFAULT_ROOT) for name, entry in top.items()
              if same_name(name, DEFAULT_ROOT) and name != DEFAULT_ROOT}
    if _mode(top, DEFAULT_ROOT) != TREE:
        return dict(sorted(alarms.items()))
    bridge = _listing(git, sha, DEFAULT_ROOT)[DEFAULT_ROOT]
    alarms.update((f"{DEFAULT_ROOT}/{name}", (*entry, GROUPS)) for name, entry in bridge.items()
                  if same_name(name, "groups") and name != "groups")
    roots, more = _subgroups(git, sha, bridge)
    alarms.update(more)
    where = f"{root or DEFAULT_ROOT}/"
    entries = {path: entry for path, entry in _records(git.run("ls-tree", "-r", "-t", "-z", sha, "--", where).stdout)
               if path.startswith(where) and not same_name(path, GROUPS)}
    for own in (root,) if root else (DEFAULT_ROOT, *roots):
        # By the prefix alone (not owns): a name with a backslash, which macOS allows, counts too.
        inside = (path for path in entries if path.startswith(own + "/") and not in_other_group(own, path))
        for path, other in _taken_for(inside).items():
            mode, oid = entries[path]
            alarms[path] = mode, None if mode == TREE else oid, other
    return dict(sorted(alarms.items()))


def names_beside(git, sha, files):
    """{file: another path in its folder at sha that a checkout may take for it} for those of files (paths, there at
    sha or not) that have one."""
    folders = {file.rpartition("/")[0] for file in files}
    listing = _listing(git, sha, *folders) if folders else {}
    found = {}
    for file in sorted(files):
        folder, _, own = file.rpartition("/")
        other = next((name for name in listing[folder] if name != own and same_name(name, own)), None)
        if other is not None:
            found[file] = f"{folder}/{other}"
    return found


def new_alarms(git, previous, pin, root, bridge, hidden):
    """What of tree_alarms at pin is not confirmed yet by the review of the group whose root is root, as previous (its
    record) has it: a name that warned at its last commit and has not changed since is. All are new when the names at
    that commit were not checked the same way (a first scan, or the first one by a version that checks more).

    bridge: the review is of the group's own folder (scope), not of the whole repository. hidden: subgroups_hidden.
    Only the folder of the default group may have the other groups' in it (checked out by an older version)."""
    old = previous.get("last_sha")
    inputs = previous.get("scan_inputs", {})
    checked = bool(old) and name_check(hidden).items() <= inputs.items()
    if checked and old == pin:
        return {}
    within = root if bridge and (hidden or root != DEFAULT_ROOT) else None
    found = tree_alarms(git, pin, within)
    if not found or not checked:
        return found
    from .gitio import GitError
    try:
        before = tree_alarms(git, old, within)
    except GitError:
        before = {}   # the remote's history was replaced and the old commit is gone
    return {path: entry for path, entry in found.items() if before.get(path) != entry}


def name_check(hidden):
    """What a record's scan_inputs has when the names at its last commit were checked (new_alarms): by this version,
    with the other groups' folders left out or not (subgroups_hidden)."""
    return dict(subgroups_hidden=hidden, name_check_version=CHECK_VERSION)


def subgroups_hidden(store, key, repo):
    """Whether the default group's checkout leaves .bridge/groups/ out, so that its review may skip that folder.

    Only for scope=bridge, in a clone this installation checks out (groupadmin.managed_clone), whose sparse pattern
    excludes the folder and which has no such folder. A user's own worktree, or a clone the migration has not
    reached yet, is reviewed with the other groups' folders in it.
    """
    if repo.get("scope") != "bridge":
        return False
    from .groupadmin import managed_clone
    managed = managed_clone(store, key, repo)
    if managed is None:
        return False
    path = managed[0]
    try:
        lines = [line.strip() for line in (path / ".git" / "info" / "sparse-checkout").read_bytes().splitlines()]
    except OSError:
        return False
    return EXCLUDE_GROUPS in lines and not os.path.lexists(path / GROUPS)
