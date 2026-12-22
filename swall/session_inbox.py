"""Letters handed to a running Claude Code session, and the three hook commands of a working folder that take them in
(the hooks swall.hooks writes; install_snapshot.hook_entries). Standard library only, and nothing slow: Claude Code runs
handoff-inbox on every prompt, before Claude sees it.

- session-start (SessionStart): records the session in data/sessions/<session key>.json: its folder (the hook's
  --repo, never the working directory the input reports, which may be a subfolder and is read in the console's code
  page), when it started and how (startup, resume, ...; compacting keeps what it said).
- handoff-inbox (UserPromptSubmit): marks the session active (the file's time), and only on a request for new letters
  claims deliveries in data/handoff/inbox for this folder, for any session or for this one, by renaming each out of the inbox: one rename
  wins, so one session gets each delivery. For each it prints the line Dot Bridge wrote for it, which Claude Code adds
  to that prompt's context (naming the handoff file where it is now, should a portable install folder have moved
  since: _line). It prints nothing else, ever.
- session-end (SessionEnd): forgets the session.

The app takes a delivery back the same way, before a session takes it (withdraw: the letter went elsewhere, or is no
longer waiting; withdraw_folder: the folder no longer takes handoffs in), or once none took it in a day.

Claude Code does not say whether a prompt is one the user typed: the hook also runs on turns it starts itself (a
scheduled task, a message from another session, a background agent reporting back), so a delivery may be taken in on
one of those only if it too explicitly requests new letters.

None of them fails: no data folder, input that is not what Claude Code sends, a layout this version does not know,
anything at all, and it does nothing and exits 0. An exit code 2 of a UserPromptSubmit hook would block what the user
is sending; the hook command exits 0 too whatever this does (install_snapshot.hook_command)."""
import hashlib
import json
import os
import re
import sys
import time
import unicodedata

HOOKS = ("session-start", "handoff-inbox", "session-end")
TOOL = "claude-code"
INPUT_MAX = 64 * 1024 * 1024
# One delivery: <folder key>-<session key, or any>-<milliseconds>-<random>.json; the name says whom it is for, so a
# session finds its own without opening another's.
NAME = re.compile(r"([0-9a-f]{16})-(any|[0-9a-f]{24})-([0-9]{13})-([0-9a-f]{8})\.json")
# One that left the inbox with no session taking it: expired/<its name>.<why>.json, why late (a day with none taking
# it), ended (the chosen session ended), withdrawn (the letter went elsewhere, or is no longer waiting) or off (its
# folder no longer takes handoffs in: unlinked, changed, its hooks turned off, the group left, Dot Bridge uninstalled).
WHY = ("late", "ended", "withdrawn", "off")
EXPIRED = re.compile(NAME.pattern.removesuffix(r"\.json") + r"\.(" + "|".join(WHY) + r")\.json")
SESSION = re.compile(r"[0-9a-f]{24}")
SESSION_FILE = re.compile(r"[0-9a-f]{24}\.json")
SOURCES = ("startup", "resume", "clear", "compact", "fork")


def folder_key(folder):
    """The same folder, however the hook command and config.json spell it: absolute, normalized, letter case folded
    where the file system ignores it (Windows, macOS)."""
    text = unicodedata.normalize("NFC", os.path.normpath(os.path.abspath(os.fspath(folder))))
    if os.name == "nt" or sys.platform == "darwin":
        text = text.casefold()
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()[:16]


def session_key(session_id):
    return hashlib.sha256(session_id.encode("utf-8", "surrogatepass")).hexdigest()[:24]


def inbox_dir(data):
    return os.path.join(os.fspath(data), "handoff", "inbox")


def claimed_dir(data):
    return os.path.join(os.fspath(data), "handoff", "claimed")


def expired_dir(data):
    return os.path.join(os.fspath(data), "handoff", "expired")


def sessions_dir(data):
    return os.path.join(os.fspath(data), "sessions")


def write(path, value):
    """JSON in UTF-8, put in place in one rename (a reader sees the whole file or none)."""
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    temp = os.path.join(folder, "." + os.path.basename(path) + "." + os.urandom(4).hex() + ".tmp")
    try:
        with open(temp, "wb") as handle:
            handle.write(json.dumps(value, ensure_ascii=False, indent=1).encode("utf-8", "backslashreplace"))
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def read(path):
    """A JSON object from path, or None (missing, unreadable, not an object)."""
    try:
        with open(path, "rb") as handle:
            value = json.loads(handle.read().decode("utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def deliver(data, folder, line, *, session=None, tag=None, **fields):
    """Leave a delivery for the next mail request in folder (session: a session key, only that session takes it). line: what
    the hook prints; tag: 8 hex digits that end the name (the ID the line may give). Returns its name."""
    if session is not None and not SESSION.fullmatch(session):
        raise ValueError(session)
    tag = tag or os.urandom(4).hex()
    if not re.fullmatch(r"[0-9a-f]{8}", tag):
        raise ValueError(tag)
    name = f"{folder_key(folder)}-{session or 'any'}-{int(time.time() * 1000):013d}-{tag}.json"
    write(os.path.join(inbox_dir(data), name), dict(fields, folder=os.fspath(folder), session=session, line=line,
                                                    at=time.time(), name=name))
    return name


def claim(data, folder, session_id):
    """Take the deliveries for folder that this session may take, oldest first. Each is renamed out of the inbox
    (claimed/<stem>.taking: whoever renames it first has it), then written to claimed/<name> with when and by whom.
    Returns their contents."""
    inbox, claimed = inbox_dir(data), claimed_dir(data)
    mine = (folder_key(folder), ("any", session_key(session_id)))
    try:
        names = sorted(os.listdir(inbox))
    except OSError:
        return []
    taken = []
    for name in names:
        match = NAME.fullmatch(name)
        if not match or match[1] != mine[0] or match[2] not in mine[1]:
            continue
        taking = os.path.join(claimed, name[:-5] + ".taking")
        try:
            os.makedirs(claimed, exist_ok=True)
            os.replace(os.path.join(inbox, name), taking)
        except OSError:
            continue   # another session took it, or has it open this moment: it is not this one's
        payload = read(taking) or {}
        payload.update(claimed_at=time.time(), claimed_by=mine[1][1])
        try:
            write(os.path.join(claimed, name), payload)
            os.unlink(taking)
        except OSError:
            pass   # the .taking file says it was taken (handoff.settle_sessions)
        taken.append(payload)
    return taken


def withdraw(data, name, why="withdrawn"):
    """Take a delivery out of the inbox before a session takes it (to expired/<name>.<why>.json: EXPIRED), in one
    rename against claim's: whichever comes first has it. Returns whether this did (False: a session took it, or it
    is gone already)."""
    if not NAME.fullmatch(name) or why not in WHY:
        raise ValueError(name)
    try:
        os.makedirs(expired_dir(data), exist_ok=True)
        os.replace(os.path.join(inbox_dir(data), name), os.path.join(expired_dir(data), f"{name[:-5]}.{why}.json"))
    except OSError:
        return False
    return True


def withdraw_folder(data, folder=None):
    """Take back at once whatever waits in the inbox for a session in folder (any folder when None: uninstalling), as
    withdraw does ("off"): the folder no longer takes handoffs in. Returns the names this took back."""
    key = None if folder is None else folder_key(folder)
    try:
        names = sorted(os.listdir(inbox_dir(data)))
    except OSError:
        return set()
    return {name for name in names if NAME.fullmatch(name) and (key is None or NAME.fullmatch(name)[1] == key)
            and withdraw(data, name, "off")}


def _row(data, session_id):
    return os.path.join(sessions_dir(data), session_key(session_id) + ".json")


def register(data, folder, session_id, *, source=None, title=None, started=None):
    write(_row(data, session_id), dict(tool=TOOL, session_id=session_id, folder=os.fspath(folder),
                                       folder_key=folder_key(folder), started_at=started,
                                       source=source if source in SOURCES else None,
                                       title=title if isinstance(title, str) and title.strip() else None))


def touch(data, folder, session_id, *, title=None):
    """A prompt in the session: its record's time is its last activity. A session that started before the hook was
    there is recorded now, without a start."""
    path = _row(data, session_id)
    row = read(path)
    title = title if isinstance(title, str) and title.strip() else None
    if row is None or row.get("folder_key") != folder_key(folder) or (title and row.get("title") != title):
        row = row or {}
        register(data, folder, session_id, source=row.get("source"), title=title or row.get("title"),
                 started=row.get("started_at") if row.get("folder_key") == folder_key(folder) else None)
    else:
        os.utime(path)


def forget(data, session_id):
    try:
        os.unlink(_row(data, session_id))
    except FileNotFoundError:
        pass


def sessions(data, folder):
    """The sessions recorded in folder, the most recently active first: [{id: session key, short, started_at, source,
    title, last_active}]. The session ID itself stays on this device's disk."""
    key, rows = folder_key(folder), []
    try:
        names = os.listdir(sessions_dir(data))
    except OSError:
        return rows
    for name in names:
        if not (name.endswith(".json") and SESSION.fullmatch(name[:-5])):
            continue
        path = os.path.join(sessions_dir(data), name)
        row = read(path)
        try:
            active = os.stat(path).st_mtime
        except OSError:
            continue
        if not row or row.get("tool") != TOOL or row.get("folder_key") != key or not isinstance(row.get("session_id"), str):
            continue
        rows.append(dict(id=name[:-5], short=row["session_id"][:8], started_at=row.get("started_at"),
                         source=row.get("source"), title=row.get("title"), last_active=active))
    rows.sort(key=lambda r: -r["last_active"])
    return rows


def _repo(args):
    value = None
    for index, arg in enumerate(args):
        if arg == "--repo" and index + 1 < len(args):
            value = args[index + 1]
        elif arg.startswith("--repo="):
            value = arg[len("--repo="):]
    return value if isinstance(value, str) and value.strip() else None


def _event(raw):
    """The hook's input as Claude Code sends it (UTF-8 JSON, read as bytes: never in the console's code page), or {}.
    A prompt too large to read whole still gives its session ID."""
    try:
        event = json.loads(raw.decode("utf-8")) if len(raw) <= INPUT_MAX else None
        if isinstance(event, dict):
            return event
    except ValueError:
        pass
    found = re.search(rb'"session_id"\s*:\s*"([0-9A-Za-z_.:-]{1,200})"', raw[:1024 * 1024])
    return {"session_id": found[1].decode("ascii")} if found else {}


# Keep every look-around and gap bounded, even in a clause full of repeated verbs.
_LETTER = r"新(?:来的|的)?信(?![息号用任封箱]| ?(?:的|这个)? ?(?:功能|按钮|钩子|提示|时候))"  # i18n: wire
_REQUEST = re.compile(
    r"(?:[看读查收有来]|处理).{0,12}?" + _LETTER  # i18n: wire
    + r"|" + _LETTER + r".{0,12}?(?:[看读查吗没]|处理)"  # i18n: wire
    r"|\b(?:check|read|process|any)\b.{0,24}?\bnew letters?\b"
    r"|(?:新しい|新着の?)手紙.{0,12}?(?:見て|読んで|確認して|ある)(?!はいけない|ほしくない)")
_NEGATION = re.compile(r"别|不要|不用|先不|勿|没必要|\b(?:don['’]t|do not|no need to)\b")  # i18n: wire


def _asks_for_mail(prompt):
    """Only a request within one clause, with no preceding negation in that clause."""
    if not isinstance(prompt, str):
        return False
    for part in re.split(r"[，。！？、；,.!?;\r\n]", prompt[:4000].lower()):  # i18n: wire
        clause = " ".join(part.split())
        request = _REQUEST.search(clause)
        # A reverse request can end at the first character of a longer negation.
        negation = _NEGATION.search(clause)
        if request and (not negation or negation.start() >= request.end()):
            return True
    return False


def _session_id(event):
    value = event.get("session_id")
    return value if isinstance(value, str) and 0 < len(value) <= 200 and value.isprintable() else None


def _line(data, payload):
    """What the hook prints for a delivery: the line Dot Bridge wrote, which names the handoff file (note). A portable
    install folder moved since takes the file with its data folder: where note is gone and the file is in this data
    folder at the place recorded (note_in_data), the line names it there."""
    text, note, inside = payload.get("line"), payload.get("note"), payload.get("note_in_data")
    if not (isinstance(text, str) and isinstance(note, str) and note and note in text and isinstance(inside, str)):
        return text
    parts = inside.split("/")
    if not inside or os.path.isabs(inside) or ".." in parts or os.path.exists(note):
        return text
    there = os.path.join(os.fspath(data), *parts)
    return text.replace(note, there) if os.path.isfile(there) else text


def run(args, data, stdin=None, stdout=None):
    """One of HOOKS as Claude Code runs it. Always 0; prints only the lines of the deliveries this session took."""
    try:
        command, folder = args[0], _repo(args[1:])
        stream = sys.stdin if stdin is None else stdin
        if command not in HOOKS or folder is None or stream is None or stream.isatty():
            return 0   # never wait for someone typing: Claude Code pipes the input and closes it
        raw = stream.buffer.read(INPUT_MAX + 1) if hasattr(stream, "buffer") else stream.read().encode("utf-8")
        event = _event(raw)
        session_id = _session_id(event)
        if session_id is None:
            return 0
        if command == "session-start":
            row = read(_row(data, session_id)) if event.get("source") == "compact" else None
            if row and row.get("folder_key") == folder_key(folder):
                # The same session, compacted: keep when and how it started.
                register(data, folder, session_id, source=row.get("source"),
                         title=event.get("session_title") or row.get("title"), started=row.get("started_at"))
            else:
                register(data, folder, session_id, source=event.get("source"), title=event.get("session_title"),
                         started=time.time())
        elif command == "session-end":
            forget(data, session_id)
        else:
            out = sys.stdout if stdout is None else stdout
            try:
                touch(data, folder, session_id, title=event.get("session_title"))
            except OSError:
                pass
            if not _asks_for_mail(event.get("prompt")):
                return 0
            for payload in claim(data, folder, session_id):
                line = _line(data, payload)
                if isinstance(line, str) and line.strip():
                    try:
                        out.write(line.replace("\r", " ").replace("\n", " ") + "\n")
                        out.flush()
                    except (OSError, ValueError):
                        pass
    except BaseException:   # a hook never fails: whatever went wrong, the prompt goes through as typed
        pass
    return 0
