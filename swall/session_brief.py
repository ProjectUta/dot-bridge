"""What a Claude Code session in the folder of a remote group is told of the group, and the file its AI writes in to give
work to another. Standard library only: the SessionStart and UserPromptSubmit hooks run it (session_inbox.run); the app
writes what there is to tell (remote_brief).

Nothing here interrupts a session: a note the user left for everybody comes in full, once, with the next prompt, and what
goes on elsewhere in one line, with a prompt the user types, when it has changed, and not more than every ten minutes.
Both say that they are only for its information."""
import os
import time

from . import session_ask, session_inbox

EVERY = 600
NOTES = 40


def path(data, folder):
    return os.path.join(session_ask.remote_dir(data), "brief", session_inbox.folder_key(folder) + ".json")


def send_file(data, key):
    """Where the AI of the session with this key writes what it gives to another."""
    return os.path.join(session_ask.remote_dir(data), "send", key + ".md")


def _told(data, key):
    return os.path.join(session_ask.remote_dir(data), "told", key + ".json")


def _lines(data, folder, session_id, *, start, spoken):
    brief = session_inbox.read(path(data, folder))
    if not brief:
        return []
    key = session_inbox.session_key(session_id)
    told = session_inbox.read(_told(data, key)) or {}
    before = dict(told)
    said = []
    if start and isinstance(brief.get("start"), str):
        said.append(brief["start"].replace("{send_file}", send_file(data, key)))
    known = [id for id in told.get("notes", []) if isinstance(id, str)]
    for note in brief.get("notes") or []:
        if note["id"] not in known:
            said.append(note["text"])
            known.append(note["id"])
    told["notes"] = known[-NOTES * 2:]
    now, line = time.time(), brief.get("now")
    if spoken and isinstance(line, str) and line and line != told.get("now") and now - told.get("at", 0) > EVERY:
        said.append(line)
        told.update(now=line, at=now)
    if told != before:
        session_inbox.write(_told(data, key), told)
    return said


def tell(data, folder, session_id, out, *, start=False, spoken=False):
    """Print it, for Claude Code to add to what the AI reads. Never raises for what the app wrote."""
    try:
        said = _lines(data, folder, session_id, start=start, spoken=spoken)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return
    if said:
        out.write("\n".join(said) + "\n")
        out.flush()


def is_ours(data, folder, session_id, tool, given):
    """Whether what Claude Code is about to ask is only the AI of this session giving work the way it was told: its own
    file written, or that file sent, or the list of who is there read, with the very command it was given."""
    brief = session_inbox.read(path(data, folder)) or {}
    own = send_file(data, session_inbox.session_key(session_id))
    if tool in ("Read", "Write", "Edit"):
        asked = given.get("file_path")
        return isinstance(asked, str) and os.path.basename(asked) == os.path.basename(own) and (
            os.path.normcase(os.path.realpath(asked)) == os.path.normcase(os.path.realpath(own))) and bool(brief)
    if tool not in ("Bash", "PowerShell") or not isinstance(brief.get("command"), str):
        return False
    ours, words = session_inbox._words(brief["command"]), session_inbox._words(str(given.get("command")), tool)
    if not ours or words[:len(ours)] != ours:
        return False
    rest = words[len(ours):]
    if "--list" in rest:
        rest.remove("--list")
    if len(rest) % 2:
        return False
    return all(option in ("--to", "--group") and not value.startswith("-")
               or option == "--file" and os.path.normcase(os.path.normpath(value)) == os.path.normcase(os.path.normpath(own))
               for option, value in zip(rest[::2], rest[1::2]))
