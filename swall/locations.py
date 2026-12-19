"""Where Dot Bridge's own files are on this device. Standard library only."""
from pathlib import Path


def reviewed_copy(repo):
    """The reviewed, read-only copy of a group's .bridge folder, as an absolute path: the group's own clone
    (checked out at the reviewed commit for a bridge group). Handoff files and session reports point here, never at
    the .bridge folder of a working folder, whose version may differ."""
    return Path(repo["path"]).absolute() / ".bridge"
