"""Names that can overwrite reviewed content on a case-insensitive checkout."""
import unicodedata

from .gitio import GitError

CHECK_VERSION = 1


def same_name(first, second):
    """Whether a case-insensitive file system (Windows, macOS) may take two names for one."""
    return _fold(first) == _fold(second)


def _fold(name):
    # Case as Windows and macOS compare it, composed forms, and the code points HFS+ ignores in names.
    if name.isascii():
        return name.lower()
    name = unicodedata.normalize("NFC", "".join(c for c in name if c not in _IGNORED))
    return unicodedata.normalize("NFC", name.upper().casefold())


_IGNORED = frozenset("\u200c\u200d\u200e\u200f\u202a\u202b\u202c\u202d\u202e"
                     "\u206a\u206b\u206c\u206d\u206e\u206f\ufeff")


def tree_alarms(git, sha, entries=None):
    """Compare siblings in the pinned tree, including directories. Only descend into .bridge/."""
    alarms = {}
    for record in git.run("ls-tree", "-z", sha, "--").stdout.split(b"\0"):
        if not record:
            continue
        metadata, raw = record.split(b"\t", 1)
        name = raw.decode("utf-8", "surrogateescape")
        if name != ".bridge" and same_name(name, ".bridge"):
            mode, _, oid = metadata.split()
            alarms[name] = (mode, oid)

    if entries is None:
        entries = git.objects(sha, ".bridge", recursive=True)
    seen = {}
    for path, (mode, _, oid) in entries.items():
        directory, _, name = path.rpartition("/")
        first = seen.setdefault((directory, _fold(name)), path)
        if first != path:
            alarms[".bridge/" + first] = entries[first][0], entries[first][2]
            alarms[".bridge/" + path] = mode, oid
    return dict(sorted(alarms.items()))


def checked(record):
    return record.get("scan_inputs", {}).get("name_check_version") == CHECK_VERSION


def new_alarms(git, previous, pin, alarms=None):
    """Only a previously checked, identical entry that already collided can pass."""
    old = previous.get("last_sha")
    complete = checked(previous)
    if complete and old == pin:
        return []
    if alarms is None:
        alarms = tree_alarms(git, pin)
    # The old scan marker covered only top-level aliases and immediate children of these three folders.
    partial = isinstance(previous.get("scan_inputs", {}).get("subgroups_hidden"), bool)
    if not old or not alarms or not (complete or partial):
        return list(alarms)
    try:
        before = alarms if old == pin else tree_alarms(git, old)
    except GitError:
        return list(alarms)  # the old commit may be gone after a history rewrite
    if not complete:
        covered = {"", ".bridge/inbox", ".bridge/archive", ".bridge/status"}
        before = {path: entry for path, entry in before.items() if path.rpartition("/")[0] in covered}
    return [path for path, entry in alarms.items() if before.get(path) != entry]
