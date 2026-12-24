"""What Claude Code asks the user in a folder of a remote group, answered from any of their computers. Standard library
only: the PermissionRequest hook runs it (session_inbox.run, handoff-permit).

Claude Code shows its question and runs the hook at the same time. The hook leaves the question in the data folder
(<asks_dir>/<id>.json) and waits for an answer beside it; the app shows it in the group on every computer (remote_live)
and writes the answer down. Whoever is first counts: Claude Code does not end the hook when the user answers at the
computer itself, so it looks for that in the session's own transcript (Transcript), and goes.

A message of the user's to a remote group may be allowed everything ("bypassPermissions", the group's setting): in a
session that was open already, that holds for the turn the message woke it for (begin_turn), and no other. What Claude
Code asks even in that mode is asked here too: a choice, a plan, deleting."""
import json
import os
import re
import time

from . import session_inbox

LIMIT = 86000        # seconds a question waits; the hook's own timeout (install_snapshot.ASK_SECONDS) is a little more
FRESH = 180          # seconds since the app last said that it is there (note_folders)
ID = re.compile(r"[0-9a-f]{32}")
CHOICE, PLAN = "AskUserQuestion", "ExitPlanMode"
DELETES = re.compile(r"(?<![\w-])(?:rm|rmdir|rd|del|erase|unlink|shred|remove-item|ri|clear-recyclebin|mkfs\S*|dd)"
                     r"(?![\w-])|(?<![\w-])-delete(?![\w-])", re.I)
CHUNK = 4 * 1024 * 1024


def remote_dir(data):
    return os.path.join(os.fspath(data), "remote")


def asks_dir(data):
    return os.path.join(remote_dir(data), "asks")


def ask_path(data, id, end=".json"):
    if not ID.fullmatch(id):
        raise ValueError(id)
    return os.path.join(asks_dir(data), id + end)


def note_folders(data, folders):
    """The app is there, and shows what is asked in these folders (their keys) to the user's other computers."""
    path, folders = os.path.join(remote_dir(data), "ready.json"), sorted(folders)
    before = session_inbox.read(path)
    if (folders if before is None else before.get("folders") != folders or folders and time.time() - before["at"] > 60):
        session_inbox.write(path, dict(at=time.time(), folders=folders))


def _ready(data, folder):
    row = session_inbox.read(os.path.join(remote_dir(data), "ready.json")) or {}
    at, folders = row.get("at"), row.get("folders")
    return (type(at) in (int, float) and abs(time.time() - at) < FRESH and isinstance(folders, list)
            and session_inbox.folder_key(folder) in folders)


# ---- A turn that is allowed everything

def _turn(data, session_id):
    return os.path.join(remote_dir(data), "turns", session_inbox.session_key(session_id) + ".json")


def begin_turn(data, event, given):
    """A prompt of this session took deliveries in (given): a turn that one which passes (remote_groups) started by
    itself is allowed everything. One the user typed is not, whatever came with it: they are here to be asked."""
    prompt = event.get("prompt_id")
    if isinstance(prompt, str) and prompt and not session_inbox._spoken(event) and any(
            row.get("passes") is True for row in given):
        session_inbox.write(_turn(data, event["session_id"]), dict(prompt_id=prompt))


def passes(data, event):
    row = session_inbox.read(_turn(data, event["session_id"]))
    given, tool = event.get("tool_input"), event.get("tool_name")
    if row is None or not isinstance(given, dict) or tool in (CHOICE, PLAN, None):
        return False
    command = given.get("command")
    return row.get("prompt_id") == event.get("prompt_id") and not (isinstance(command, str) and DELETES.search(command))


# ---- Waiting

class Transcript:
    """Whether the question of a hook (event) has been answered at the computer itself, as the session's transcript
    has it: the tool it is about has begun, or has a result."""

    def __init__(self, event, at):
        self.name, self.given, self.at = event.get("tool_name"), event.get("tool_input"), at
        path, agent = event.get("transcript_path"), event.get("agent_id")
        self.path = path if isinstance(path, str) and path.endswith(".jsonl") else None
        if self.path and isinstance(agent, str) and re.fullmatch(r"[\w-]{1,100}", agent):
            own = os.path.join(self.path[:-6], "subagents", f"agent-{agent}.jsonl")
            self.path = own if os.path.exists(own) else self.path
        self.offset = None
        self.asked, self.ended = set(), set()

    def lines(self):
        """The whole lines written since the last look (the first: the last ones there)."""
        size = os.stat(self.path).st_size
        if self.offset is None:
            self.offset = max(0, size - CHUNK)
        if size < self.offset:
            self.offset = 0
        with open(self.path, "rb") as handle:
            handle.seek(self.offset)
            raw = handle.read(CHUNK * 4)
        whole = raw.rfind(b"\n") + 1
        self.offset += whole
        return raw[:whole].splitlines()

    def answered(self):
        if self.path is None:
            return False
        try:
            lines = self.lines()
        except OSError:
            return False
        for line in lines:
            if b'"tool_use' not in line and b'"tool_result"' not in line and b'"toolUseId"' not in line:
                continue
            try:
                row = json.loads(line)
                if row.get("type") == "call-started":
                    self.ended.add(row.get("toolUseId"))
                    continue
                parts = (row.get("message") or {}).get("content") if row.get("type") in ("assistant", "user") else None
                for part in parts if isinstance(parts, list) else ():
                    if part.get("type") == "tool_result":
                        self.ended.add(part.get("tool_use_id"))
                    elif part.get("type") == "tool_use" and part.get("name") == self.name and (
                            _same(part.get("input"), self.given)):
                        self.asked.add(part.get("id"))
            except (ValueError, AttributeError, TypeError):
                continue
        return bool(self.asked) and self.asked <= self.ended


def _same(written, asked):
    """The hook may be given more than the model wrote (a default filled in, a path made whole), never less."""
    if not isinstance(written, dict) or not isinstance(asked, dict):
        return written == asked
    shared = written.keys() & asked.keys()
    return written == asked or bool(shared) and all(
        written[key] == asked[key] or key.endswith("path") for key in shared)


def decision(event, given):
    """An answer as Claude Code takes it from the hook; None when it is none."""
    tool, asked = event.get("tool_name"), event.get("tool_input")
    if given.get("do") == "deny":
        return {"behavior": "deny", "message": str(given.get("message") or "")}
    if given.get("do") != "allow":
        return None
    if tool == CHOICE:
        answers = given.get("answers")
        if not (isinstance(answers, dict) and answers and all(isinstance(a, str) for a in answers.values())):
            return None
        return {"behavior": "allow", "updatedInput": dict(asked, answers=answers)}
    if tool == PLAN:
        return {"behavior": "allow", "updatedInput": asked}
    return {"behavior": "allow"}


def wait(data, folder, event, *, pid=None, clock=time.time, sleep=time.sleep):
    """Leave the question for the user's other computers and wait. Returns the decision to print, or None: answered
    here, nobody answered, or the session is gone."""
    if not _ready(data, folder) or not isinstance(event.get("tool_input"), dict):
        return None
    id, at = os.urandom(16).hex(), clock()
    question, reply = ask_path(data, id), ask_path(data, id, ".answer.json")
    session_inbox.write(question, dict(
        id=id, session=session_inbox.session_key(event["session_id"]), folder_key=session_inbox.folder_key(folder),
        tool=str(event.get("tool_name") or ""), input=event["tool_input"], mode=event.get("permission_mode"), at=at))
    here, turns = Transcript(event, at), 0
    record = session_inbox._row(data, event["session_id"])
    try:
        while clock() - at < LIMIT:
            given = session_inbox.read(reply)
            if given is not None:
                return decision(event, given)
            if turns % 4 == 0 and here.answered() or not os.path.exists(question):
                return None
            if turns % 20 == 0 and not _there(record, pid):
                return None
            turns += 1
            sleep(0.5 if turns < 1200 else 2)
        return None
    finally:
        for path in (question, reply):
            try:
                os.unlink(path)
            except OSError:
                pass


def _there(record, pid):
    if not os.path.exists(record):
        return False
    if pid is None:
        return True
    from . import health
    return health.still_running(pid, time.time()) is not False


def waiting(data):
    """The questions that wait now, oldest first. One whose hook was cut off (the computer went down) is dropped."""
    rows = []
    try:
        names = os.listdir(asks_dir(data))
    except OSError:
        return rows
    for name in names:
        if not ID.fullmatch(name.removesuffix(".json")):
            continue
        row = session_inbox.read(os.path.join(asks_dir(data), name))
        if (row and row.get("id") == name[:-5] and isinstance(row.get("input"), dict)
                and all(isinstance(row.get(key), str) for key in ("session", "folder_key", "tool"))
                and type(row.get("at")) in (int, float)):
            if time.time() - row["at"] > LIMIT + 600 or not os.path.exists(
                    os.path.join(session_inbox.sessions_dir(data), row["session"] + ".json")):
                try:
                    os.unlink(os.path.join(asks_dir(data), name))
                except OSError:
                    pass
            elif not os.path.exists(os.path.join(asks_dir(data), name[:-5] + ".answer.json")):
                rows.append(row)
    return sorted(rows, key=lambda row: (row["at"], row["id"]))


def answer(data, id, do, *, message="", answers=None):
    """Write the answer to one of them down for its hook. Returns whether it still waited."""
    if not os.path.exists(ask_path(data, id)) or os.path.exists(ask_path(data, id, ".answer.json")):
        return False
    session_inbox.write(ask_path(data, id, ".answer.json"), dict(do=do, message=message, answers=answers or {}))
    return True
