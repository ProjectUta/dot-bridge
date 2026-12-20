"""Where Dot Bridge's own files are on this device. Standard library only."""
import os
from pathlib import Path


def group_folders(config, root):
    """Every group's folders on this device, resolved: its clone (path) and its linked working folder (workdir).
    Their contents come from the group's members, so no program Dot Bridge starts (Git, gh, the AI command lines)
    may come from inside them, even when PATH points there."""
    return tuple((Path(root) / Path(os.path.expandvars(row[field])).expanduser()).resolve()
                 for row in config.get("repos", ()) if isinstance(row, dict)
                 for field in ("path", "workdir") if isinstance(row.get(field), str) and row[field])


def reviewed_copy(repo):
    """The reviewed, read-only copy of a group's .bridge folder, as an absolute path: the group's own clone
    (checked out at the reviewed commit for a bridge group). Handoff files and session reports point here, never at
    the .bridge folder of a working folder, whose version may differ."""
    return Path(repo["path"]).absolute() / ".bridge"
