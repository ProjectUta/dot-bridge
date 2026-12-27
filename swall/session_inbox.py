"""Letters handed to a running Claude Code session, and the five hook commands of a working folder that take them in
(the hooks swall.hooks writes; install_snapshot.hook_groups). Standard library only, and nothing slow: Claude Code runs
handoff-inbox on every prompt, before Claude sees it.

- session-start (SessionStart): records the session in data/sessions/<session key>.json: its folder (the hook's
  --repo, never the working directory the input reports, which may be a subfolder and is read in the console's code
  page), when it started and how (startup, resume, ...; compacting keeps what it said, and its last activity), its
  process (CLAUDE_PID, which Claude Code gives its hooks since 2.1.214) and whether it can be woken (can_wake: the
  folder's settings have the wake hook of this installation at that moment; Claude Code watches only what they name
  when a session opens).
- handoff-inbox (UserPromptSubmit): marks the session active (the file's time; not on a turn the wake hook started:
  _spoken), then claims the deliveries waiting in
  data/handoff/inbox for this folder, for any session or for this one, by renaming each out of the inbox: one rename
  wins, so one session gets each delivery. For each it prints the line Dot Bridge wrote for it, which Claude Code adds
  to that prompt's context (naming the handoff file where it is now, should a portable install folder have moved
  since: _line). It prints nothing else outside of a remote group's folder. The handoff files the session was given,
  this way or in a prompt that names one (a session opened with it, or the user pasted it), are written in its record:
  should the letter go to another session, this one is told (handoff.tell_moved: a delivery too, that wakes nobody).
- session-end (SessionEnd): forgets the session.
- handoff-wake (FileChanged, in the background: asyncRewake): the app rings the folder's bell (ring) once it has left a
  delivery for one session; every session open there runs this, and the one a delivery names is woken: a receipt for
  each (data/handoff/rung/<its name>: the bell was heard, which tells a busy session from one that hears nothing), what
  to say on stderr, and exit code RUNG, which the hook command alone turns into the 2 that wakes a session. It takes
  nothing in: the turn it starts runs handoff-inbox, as any prompt does. A delivery for any session wakes none: all
  would wake, and one would get it.
- handoff-permit (PermissionRequest: only when Claude Code is about to ask the user): a message to a remote group is to
  be done with nobody at this computer, so what Dot Bridge itself asks for in it is allowed (permits): reading its
  handoff file, writing the answer's, and sending that with the very command the file gives. Anything else Claude Code
  asks as ever; in the folder of a remote group the user may answer it from another of their computers too, so the hook
  waits for that (session_ask).

In the folder of a remote group, session-start and handoff-inbox also print what there is to know of the group
(session_brief).

The app takes a delivery back the same way, before a session takes it (withdraw: the letter went elsewhere, or is no
longer waiting; withdraw_folder: the folder no longer takes handoffs in), or once none took it in a day.

Claude Code does not say whether a prompt is one the user typed: the hook also runs on turns it starts itself (a
scheduled task, a message from another session, a background agent reporting back), so a delivery may be taken in on
one of those (the card says so).

None of them fails: no data folder, input that is not what Claude Code sends, a layout this version does not know,
anything at all, and it does nothing and exits 0. An exit code 2 of a UserPromptSubmit hook would block what the user
is sending, and one of the FileChanged hook would wake the session for nothing; the hook commands see to it too,
whatever this does (install_snapshot.hook_command)."""
import hashlib
import json
import os
import re
import sys
import time
import unicodedata

WAKE = "handoff-wake"
PERMIT = "handoff-permit"
HOOKS = ("session-start", "handoff-inbox", "session-end", WAKE, PERMIT)
RUNG = 75   # what WAKE exits with to wake the session. Not 2: Python and argparse exit 2 on their own errors.
BELL = "dot-bridge.bell"
TOOL = "claude-code"
INPUT_MAX = 64 * 1024 * 1024
# One delivery: <folder key>-<session key, or any>-<milliseconds>-<random>.json; the name says whom it is for, so a
# session finds its own without opening another's.
NAME = re.compile(r"([0-9a-f]{16})-(any|[0-9a-f]{24})-([0-9]{13})-([0-9a-f]{8})\.json")
# One that left the inbox with no session taking it: expired/<its name>.<why>.json, why late (a day with none taking
# it), ended (the chosen session ended), withdrawn (the letter went elsewhere, or is no longer waiting) or off (its
# folder no longer takes handoffs in: unlinked, changed, its hooks turned off, the group left, Dot Bridge uninstalled).
WHY = ("late", "ended", "withdrawn", "off", "held")   # held: for a moment, handoff.hold
EXPIRED = re.compile(NAME.pattern.removesuffix(r"\.json") + r"\.(" + "|".join(WHY) + r")\.json")
FOLDER = re.compile(r"[0-9a-f]{16}")
SESSION = re.compile(r"[0-9a-f]{24}")
SESSION_FILE = re.compile(r"[0-9a-f]{24}\.json")
SOURCES = ("startup", "resume", "clear", "compact", "fork")
NOTE = re.compile(r"(?<![\w-])handoff[\\/]((?:g-[0-9a-f]{16}[\\/])?(?:batch-)?[0-9a-f]{24}\.md)(?![A-Za-z0-9_-]|\.\w)")
NOTES_KEPT = 20   # handoff files in a session's record
OPENED = "DOT_BRIDGE_TURN"   # in the environment of a session opened for a message to a remote group: its file's name, or
# another word when it was opened there without one and may do everything (remote_groups.open_once).
# One command of plain words, in quotes or not: nothing a shell would do anything else with. PowerShell takes curly
# quotes for quotes, and in Bash a backslash takes the quote after it along.
WORD = r"""'[^'\u2018-\u201b\r\n]*'|"(?:[^"\u201c-\u201e$`\\\r\n]|\\(?!["\\]))*"|[\w./:\\-]+"""
COMMAND = re.compile(rf"(?:& )?((?:{WORD})(?: +(?:{WORD}))*)(?: 2>&1)?")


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


def rung_dir(data):
    return os.path.join(os.fspath(data), "handoff", "rung")


def bells_dir(data):
    return os.path.join(os.fspath(data), "handoff", "bells")


def bell_path(data, folder):
    """The bell of a working folder, which its sessions' FileChanged hook watches: a folder of its own for each."""
    return os.path.join(bells_dir(data), folder_key(folder), BELL)


def sessions_dir(data):
    return os.path.join(os.fspath(data), "sessions")


def ended_dir(data):
    return os.path.join(sessions_dir(data), "ended")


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


def deliver(data, folder, line, *, session=None, **fields):
    """Leave a delivery for the next prompt in folder (session: a session key, only that session takes it). line: what
    the hook prints. Returns its name."""
    if session is not None and not SESSION.fullmatch(session):
        raise ValueError(session)
    name = f"{folder_key(folder)}-{session or 'any'}-{int(time.time() * 1000):013d}-{os.urandom(4).hex()}.json"
    write(os.path.join(inbox_dir(data), name), dict(fields, folder=os.fspath(folder), session=session, line=line,
                                                    at=time.time(), name=name))
    return name


def ring(data, folder):
    """Ring folder's bell: a new file renamed into its place, which every session open there is told of. The delivery
    comes first. Returns whether it rang (a file another program holds open this moment is tried again): one that did
    not waits for the next prompt there, as before there was a bell."""
    for pause in (0, 0.05, 0.2):
        time.sleep(pause)
        try:
            write(bell_path(data, folder), {"at": time.time()})
            return True
        except OSError:
            pass
    return False


def wake(data, folder, session_id):
    """The deliveries waiting for this very session (not those for any: all would wake, and one would get them), each
    given its receipt (rung_at; the first stays). Returns what to say, oldest first, each sentence once."""
    folder, session = folder_key(folder), session_key(session_id)
    said = []
    for name in sorted(os.listdir(inbox_dir(data))):
        match = NAME.fullmatch(name)
        if not match or (match[1], match[2]) != (folder, session):
            continue
        text = (read(os.path.join(inbox_dir(data), name)) or {}).get("wake")
        if not (isinstance(text, str) and text.strip()):
            continue   # taken this moment
        try:
            os.makedirs(rung_dir(data), exist_ok=True)
            with open(os.path.join(rung_dir(data), name), "x"):
                pass
        except OSError:
            pass   # rung before; or the receipt cannot be written: the session wakes all the same
        if text not in said:
            said.append(text)
    return said


def rung_at(data, name):
    """When the wake hook ran for this delivery (its receipt's time), or None."""
    try:
        return os.stat(os.path.join(rung_dir(data), name)).st_mtime if NAME.fullmatch(name) else None
    except OSError:
        return None


def drop_receipt(data, name):
    try:
        os.unlink(os.path.join(rung_dir(data), name))
    except OSError:
        pass


def bell_made(data, folder):
    """When folder got its bell (its folder is made as the hooks are written), or None: none, or the system does not
    say. A session open since before watches none, whatever its record says: after /clear it is recorded anew."""
    try:
        info = os.stat(os.path.dirname(bell_path(data, folder)))
    except OSError:
        return None
    return getattr(info, "st_birthtime", info.st_ctime if os.name == "nt" else None)


def drop_bells(data, gone):
    """The bells and the receipts of the folders that no longer take handoffs in (gone: whether, given a folder's key)
    go. Never raises: what stays is swept later (handoff.sweep)."""
    def listed(path):
        try:
            return os.listdir(path)
        except OSError:
            return []

    for name in listed(rung_dir(data)):
        if NAME.fullmatch(name) and gone(NAME.fullmatch(name)[1]):
            drop_receipt(data, name)
    for name in listed(bells_dir(data)):
        if FOLDER.fullmatch(name) and gone(name):
            place = os.path.join(bells_dir(data), name)
            try:
                for inside in listed(place):
                    os.unlink(os.path.join(place, inside))
                os.rmdir(place)
            except OSError:
                pass


def claim(data, folder, session_id, *, own=False):
    """Take the deliveries for folder that this session may take, oldest first. Each is renamed out of the inbox
    (claimed/<stem>.taking: whoever renames it first has it), then written to claimed/<name> with when and by whom.
    own: only what is for this very session. Returns their contents."""
    inbox, claimed = inbox_dir(data), claimed_dir(data)
    mine = (folder_key(folder), (session_key(session_id),) if own else ("any", session_key(session_id)))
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
        payload.update(claimed_at=time.time(), claimed_by=mine[1][-1])
        try:
            write(os.path.join(claimed, name), payload)
            os.unlink(taking)
        except OSError:
            pass   # the .taking file says it was taken (handoff.settle_sessions)
        taken.append(payload)
    return taken


def withdraw(data, name, why="withdrawn"):
    """Take a delivery out of the inbox before a session takes it (to expired/<name>.<why>.json: EXPIRED), in one
    rename against claim's: whichever comes first has it. One held is out of the inbox already. Returns whether this
    did (False: a session took it, or it is gone already)."""
    if not NAME.fullmatch(name) or why not in WHY:
        raise ValueError(name)
    waiting, target = os.path.join(inbox_dir(data), name), left(data, name, why)
    try:
        os.makedirs(expired_dir(data), exist_ok=True)
        if why == "held":
            os.utime(waiting)   # held since (handoff.settle_sessions)
    except OSError:
        return False
    for path in (waiting, left(data, name, "held")):
        try:
            os.replace(path, target)
            return True
        except OSError:
            continue
    return False


def left(data, name, why="withdrawn"):
    """Where withdraw puts a delivery."""
    return os.path.join(expired_dir(data), f"{name[:-5]}.{why}.json")


def restore(data, name):
    """A delivery held (withdraw) waits again: the letter did not get to where it was to go instead. Its bell rings
    again, as its session may have looked meanwhile. Returns whether it waits."""
    path = left(data, name, "held")
    folder = (read(path) or {}).get("folder")
    try:
        os.replace(path, os.path.join(inbox_dir(data), name))
    except OSError:
        return False
    if isinstance(folder, str) and NAME.fullmatch(name)[2] != "any":
        ring(data, folder)
    return True


def withdraw_folder(data, folder=None, *, notes=None):
    """Take back at once whatever waits in the inbox for a session in folder (any folder when None: uninstalling), as
    withdraw does ("off"): the folder no longer takes handoffs in, and its bell goes too (drop_bells). notes: only with
    a handoff file in this folder of the data folder (a group's: the folder goes on taking in those of the others, its
    bell stays). Returns the names this took back."""
    key = None if folder is None else folder_key(folder)
    try:
        names = sorted(os.listdir(inbox_dir(data)))
    except OSError:
        names = ()
    gone = {name for name in names if NAME.fullmatch(name) and (key is None or NAME.fullmatch(name)[1] == key)
            and (notes is None or _with_note(data, name, notes)) and withdraw(data, name, "off")}
    if notes is None:
        drop_bells(data, lambda own: key in (None, own))
    return gone


def _with_note(data, name, notes):
    inside = (read(os.path.join(inbox_dir(data), name)) or {}).get("note_in_data")
    return isinstance(inside, str) and inside.startswith(notes + "/")


def _row(data, session_id):
    return os.path.join(sessions_dir(data), session_key(session_id) + ".json")


def register(data, folder, session_id, *, source=None, title=None, started=None, pid=None, can_wake=False,
             quiet=False, transcript=None, mode=None, opened=None, notes=()):
    """pid: the session's process, seen running now (pid_at: a process that started later is another one). quiet: it
    is recorded already, and nobody has spoken in it now: its last activity (the record's time) stays. transcript:
    where Claude Code writes down what is said in it (remote_live). mode: its permission mode, as last said. opened:
    the message to a remote group it was opened for (OPENED). notes: handoff files it is given now (their place in the
    handoff folder); those it was given before stay with it: the same ID is the same talk, going on."""
    path = _row(data, session_id)
    over = os.path.join(ended_dir(data), os.path.basename(path))   # resumed (forget)
    active = os.stat(path).st_mtime_ns if quiet else None
    had = given_notes(read(path)) or given_notes(read(over))
    had = dict(list({**{name: time.time() for name in notes}, **had}.items())[:NOTES_KEPT])
    write(path, dict(tool=TOOL, session_id=session_id, folder=os.fspath(folder), folder_key=folder_key(folder),
                     started_at=started, source=source if source in SOURCES else None,
                     title=title if isinstance(title, str) and title.strip() else None,
                     pid=pid, pid_at=None if pid is None else time.time(), can_wake=bool(can_wake),
                     transcript=transcript if isinstance(transcript, str) else None,
                     mode=mode if isinstance(mode, str) else None, opened=opened, notes=had))
    if quiet:
        os.utime(path, ns=(active, active))
    if os.path.exists(over):
        os.unlink(over)


def given_notes(row):
    """The handoff files a session was given, by its record: {place in the handoff folder: when, first}."""
    notes = (row or {}).get("notes")
    return {name: at for name, at in notes.items() if isinstance(at, (int, float))} if isinstance(notes, dict) else {}


def unasked(row):
    """Whether a session (its record) may do anything without a question, and was opened for a message to a remote group,
    so that nobody need be watching it: nothing but the user's own words goes there. A mode that is not known is none
    that asks."""
    return bool(row.get("opened")) and row.get("mode") in (None, "bypassPermissions")


def touch(data, folder, session_id, *, title=None, pid=None, spoken=True, transcript=None, mode=None, opened=None,
          notes=()):
    """A prompt in the session: its record's time is its last activity, unless nobody spoke (_spoken): then only what
    the record lacks is written, its time left as it was. A session that started before the hook was there is recorded
    now, without a start, as one that cannot be woken."""
    path = _row(data, session_id)
    row = read(path)
    title = title if isinstance(title, str) and title.strip() else None
    there = row is not None and row.get("folder_key") == folder_key(folder)
    transcript, mode = (value if isinstance(value, str) else None for value in (transcript, mode))
    if (not there or (title and row.get("title") != title) or (pid is not None and row.get("pid") != pid)
            or (transcript and row.get("transcript") != transcript) or (mode and row.get("mode") != mode)
            or set(notes) - set(given_notes(row))):
        row = row or {}
        register(data, folder, session_id, source=row.get("source"), title=title or row.get("title"),
                 started=row.get("started_at") if there else None, pid=row.get("pid") if pid is None else pid,
                 can_wake=there and row.get("can_wake"), quiet=there and not spoken,
                 transcript=transcript or row.get("transcript"), mode=mode or row.get("mode"),
                 opened=opened or row.get("opened"), notes=notes)
    elif spoken:
        os.utime(path)


def _pid():
    """The Claude Code process this hook runs for (CLAUDE_PID, since 2.1.214), or None."""
    value = os.environ.get("CLAUDE_PID", "")
    return int(value) if re.fullmatch(r"[1-9][0-9]{0,9}", value) else None


def _spoken(event):
    """Whether a prompt is the user speaking, as far as it tells: the turn a hook in the background started (the wake
    hook, WAKE) comes with a prompt of Claude Code's own that starts with <task-notification>. Were it activity, the
    session a letter was last sent to would be the one spoken in last, and the next letter's default."""
    prompt = event.get("prompt")
    return not (isinstance(prompt, str) and prompt.startswith("<task-notification>"))


def _bell_watched(data, folder):
    """Whether folder's settings now have this installation's wake hook, watching its bell: a session that opens now
    can be woken. Settings that cannot be read have none. Claude Code hears nothing of a bell whose own folder was made
    after it started to watch: gone (the data folder was cleared, these settings were not), it is made for the next
    session, and this one cannot be woken."""
    def place(path):
        return folder_key(os.path.realpath(path))

    try:
        with open(os.path.join(os.fspath(folder), ".claude", "settings.local.json"), "rb") as handle:
            groups = json.loads(handle.read().decode("utf-8-sig"))["hooks"]["FileChanged"]
        watched = {part for group in groups for part in str(group.get("matcher") or "").split("|")
                   if os.path.isabs(part)}
        commands = [" ".join(map(str, [entry.get("command"), *(entry.get("args") or ())]))
                    for group in groups for entry in group["hooks"]]
    except (OSError, ValueError, LookupError, TypeError, AttributeError, RecursionError):
        return False
    bell = bell_path(data, folder)
    if (not any(f" {WAKE} " in command for command in commands)
            or place(bell) not in {place(path) for path in watched}):
        return False
    if os.path.isdir(os.path.dirname(bell)):
        return True
    try:
        os.makedirs(os.path.dirname(bell), exist_ok=True)
    except OSError:
        pass
    return False


def any_recorded(data):
    """Whether a Claude Code session was ever recorded here (and not forgotten since)."""
    try:
        return any(map(SESSION_FILE.fullmatch, os.listdir(sessions_dir(data))))
    except OSError:
        return False


def forget(data, session_id):
    """The session is over. What it was given is kept for a while (ended): resumed, it goes on under the same ID, and
    knows of it."""
    path = _row(data, session_id)
    try:
        if given_notes(read(path)):
            os.makedirs(ended_dir(data), exist_ok=True)
            os.replace(path, os.path.join(ended_dir(data), os.path.basename(path)))
            return
    except OSError:
        pass
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass


def ended(data):
    """The sessions that are over and were given a handoff file: {session key: its record}."""
    try:
        names = [name for name in os.listdir(ended_dir(data)) if SESSION_FILE.fullmatch(name)]
    except OSError:
        return {}
    rows = {name[:-5]: read(os.path.join(ended_dir(data), name)) for name in names}
    return {key: row for key, row in rows.items() if row and isinstance(row.get("folder"), str)}


def recorded(data):
    """Every session recorded, whatever its folder: {session key: its record, with last_active (the record's time) and
    left: its process has gone on in another session}. A Claude Code process runs one session at a time (/clear and
    /resume go on in another), so of those recorded with one process it is the one seen in it last, recorded or spoken
    in. The hook that forgets the one before (session-end) has 1.5 seconds there, and may be cut off."""
    rows, last = {}, {}
    try:
        names = os.listdir(sessions_dir(data))
    except OSError:
        return rows
    for name in names:
        if not SESSION_FILE.fullmatch(name):
            continue
        path = os.path.join(sessions_dir(data), name)
        row = read(path)
        try:
            active = os.stat(path).st_mtime
        except OSError:
            continue
        if row and row.get("tool") == TOOL and isinstance(row.get("session_id"), str):
            rows[name[:-5]] = dict(row, last_active=active)
    for key, row in rows.items():
        if row.get("pid") is not None:
            last[row["pid"]] = max(last.get(row["pid"], (0, "")), (max(row["last_active"], row.get("pid_at") or 0), key))
    for key, row in rows.items():
        row["left"] = row.get("pid") is not None and last[row["pid"]][1] != key
    return rows


def sessions(data, folder):
    """The sessions recorded in folder, the most recently active first: [{id: session key, short, started_at, source,
    title, last_active, can_wake, pid, pid_at, left, unasked, opened}] (no process: a record of an older version, or of
    an older Claude Code; left: recorded). The session ID itself stays on this device's disk."""
    folder = folder_key(folder)
    rows = [dict(id=key, short=row["session_id"][:8], started_at=row.get("started_at"), source=row.get("source"),
                 title=row.get("title"), last_active=row["last_active"], can_wake=row.get("can_wake") is True,
                 pid=row.get("pid"), pid_at=row.get("pid_at"), left=row["left"], unasked=unasked(row),
                 opened=row.get("opened"))
            for key, row in recorded(data).items() if row.get("folder_key") == folder]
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
        event = json.loads(raw[:INPUT_MAX].decode("utf-8"))
        if isinstance(event, dict):
            return event
    except ValueError:
        pass
    found = re.search(rb'"session_id"\s*:\s*"([0-9A-Za-z_.:-]{1,200})"', raw[:1024 * 1024])
    return {"session_id": found[1].decode("ascii")} if found else {}


def _session_id(event):
    value = event.get("session_id")
    return value if isinstance(value, str) and 0 < len(value) <= 200 and value.isprintable() else None


def _notes(event, given):
    """The handoff files a prompt gives its session: those it names, and those of the deliveries that came with it."""
    named = NOTE.findall(event["prompt"]) if isinstance(event.get("prompt"), str) else []
    inside = [one["note_in_data"] for one in given if isinstance(one.get("note_in_data"), str)]
    return {name.replace("\\", "/") for name in named} | {match[1] for match in map(NOTE.fullmatch, inside) if match}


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


def _words(command, tool="PowerShell"):
    """The words of a COMMAND, whichever quotes and slashes they are written with; none of any other. tool: what runs it:
    outside quotes Bash reads a backslash as no slash."""
    found = COMMAND.fullmatch(command.strip(" "))
    words = re.findall(WORD, found[1]) if found else []
    if tool == "Bash" and any(word[0] not in "'\"" and "\\" in word for word in words):
        return []
    return [(word[1:-1] if word[0] in "'\"" else word).replace("\\", "/") for word in words]


def permits(data, event, folder=None):
    """Whether what Claude Code is about to ask the user is Dot Bridge's own part of a message to a remote group that
    this computer has begun (remote_groups.note): its handoff file read, its answer written beside it, or sent with
    the very command that file ends in, and nothing more; or the AI of this session giving work the way it was told
    (session_brief)."""
    from . import session_brief
    from .state import Store   # here only: no other hook needs it
    tool, given = event.get("tool_name"), event.get("tool_input")
    if folder is not None and isinstance(given, dict) and session_brief.is_ours(data, folder, event["session_id"], tool, given):
        return True
    store = Store(data)
    state = store.read()
    runs = state.get("remote", {}).get("runs", {})
    if not isinstance(given, dict) or not runs or not state.get("devices"):
        return False
    folder = store.handoff_dir(state["devices"]["repo"]["key"])
    runs = {run["message"] for run in runs.values()}
    if tool in ("Bash", "PowerShell"):
        asked = given.get("command")
        id = next((id for id in runs if isinstance(asked, str) and id in asked), None)
        if id is None:
            return False
        line = (folder / (id[:24] + ".md")).read_text("utf-8").rstrip().rpartition("\n")[2].strip()
        return asked == line or bool(_words(asked, tool)) and _words(asked, tool) == _words(line)
    path = given.get("file_path")
    name = os.path.basename(path) if isinstance(path, str) else ""
    # Its real place is looked up only for a name that is ours: no other path is touched.
    if not any(name in (id[:24] + ".md", id[:24] + ".reply.md") for id in runs) or (
            os.path.normcase(os.path.realpath(path)) != os.path.normcase(os.path.realpath(folder / name))):
        return False
    return tool == "Read" or tool in ("Write", "Edit") and name.endswith(".reply.md")


def run(args, data, stdin=None, stdout=None, stderr=None):
    """One of HOOKS as Claude Code runs it. Prints only the lines of the deliveries this session took (PERMIT: its
    decision, when it has one); WAKE prints on stderr what to wake it with, and returns RUNG then. Every other return
    is 0."""
    try:
        command, folder = args[0], _repo(args[1:])
        stream = sys.stdin if stdin is None else stdin
        if command not in HOOKS or folder is None or stream is None or stream.isatty():
            return 0   # never wait for someone typing: Claude Code pipes the input and closes it
        if os.environ.get("CLAUDE_CODE_ENTRYPOINT", "").startswith("sdk-"):
            return 0   # claude -p, or a program with the Agent SDK: nobody reads what it says, so no letter goes there
        raw = stream.buffer.read(INPUT_MAX + 1) if hasattr(stream, "buffer") else stream.read().encode("utf-8")
        event = _event(raw)
        session_id = _session_id(event)
        if session_id is None:
            return 0
        written, mode, opened = event.get("transcript_path"), event.get("permission_mode"), os.environ.get(OPENED)
        if command == "session-start":
            row = read(_row(data, session_id)) if event.get("source") == "compact" else None
            if row and row.get("folder_key") == folder_key(folder):
                # The same session, compacted: when and how it started stay what the dialog lists, and so does when the
                # user last spoke in it (it may compact by itself, in a turn it was woken for: _spoken).
                register(data, folder, session_id, source=row.get("source"),
                         title=event.get("session_title") or row.get("title"), started=row.get("started_at"),
                         pid=_pid() or row.get("pid"), can_wake=row.get("can_wake"), quiet=True,
                         transcript=written or row.get("transcript"), mode=mode or row.get("mode"),
                         opened=opened or row.get("opened"))
            else:
                register(data, folder, session_id, source=event.get("source"), title=event.get("session_title"),
                         started=time.time(), pid=_pid(), can_wake=_bell_watched(data, folder), transcript=written,
                         mode=mode, opened=opened)
            from . import session_brief
            session_brief.tell(data, folder, session_id, sys.stdout if stdout is None else stdout, start=True)
        elif command == "session-end":
            forget(data, session_id)
        elif command == PERMIT:
            from . import session_ask
            allowed = session_ask.passes(data, event, folder)
            ours = not allowed and permits(data, event, folder)
            # What the user has set to be asked, by a rule or a hook, is asked: of this program's own commands too.
            if allowed or ours and not session_ask.guarded(event, folder):
                said = {"behavior": "allow"}
            else:
                said = (None if ours else session_ask.misplaced(data, event)) or session_ask.wait(
                    data, folder, event, pid=_pid())
            if said is not None:
                json.dump({"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": said}},
                          sys.stdout if stdout is None else stdout)
        elif command == WAKE:
            said = wake(data, folder, session_id)
            if said:
                out = sys.stderr if stderr is None else stderr
                out.write("".join(text.replace("\r", " ").replace("\n", " ") + "\n" for text in said))
                out.flush()
                return RUNG
        else:
            out = sys.stdout if stdout is None else stdout
            given = claim(data, folder, session_id, own=unasked(dict(opened=opened, mode=mode)))
            here = {payload.get("note_in_data") for payload in given if not payload.get("moved")}
            for payload in given:
                if payload.get("moved") and payload.get("note_in_data") in here:
                    continue   # it went elsewhere, and comes back with this very prompt
                line = _line(data, payload)
                if isinstance(line, str) and line.strip():
                    try:
                        out.write(line.replace("\r", " ").replace("\n", " ") + "\n")
                        out.flush()
                    except (OSError, ValueError):
                        pass
            given = [payload for payload in given if not payload.get("moved")]   # those say what is not its work now
            for pause in (0, 0.05, 0.2):   # the app may have the record open this moment: what is given is said once
                time.sleep(pause)
                try:
                    touch(data, folder, session_id, title=event.get("session_title"), pid=_pid(), spoken=_spoken(event),
                          transcript=written, mode=mode, opened=opened, notes=_notes(event, given))
                    break
                except OSError:
                    pass
            if given or os.path.isdir(os.path.join(os.fspath(data), "remote")):   # this computer is in a remote group
                from . import session_ask, session_brief
                session_ask.begin_turn(data, event, given, folder)
                session_brief.tell(data, folder, session_id, out, spoken=_spoken(event))
    except BaseException:   # a hook never fails: whatever went wrong, the prompt goes through as typed
        pass
    return 0
