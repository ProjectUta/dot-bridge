"""What Claude Code asks the user in a folder of a remote group, answered from any of their computers. Standard library
only: the PermissionRequest hook runs it (session_inbox.run, handoff-permit).

Claude Code shows its question and runs the hook at the same time. The hook leaves the question in the data folder
(<asks_dir>/<id>.json) and waits for an answer beside it; the app shows it in the group on every computer (remote_live)
and writes the answer down. Whoever is first counts: Claude Code does not end the hook when the user answers at the
computer itself, so it looks for that in the session's own transcript (Transcript), and goes.

A message the user wrote to a remote group may be allowed everything ("bypassPermissions", the group's setting): in a
session that was open already, that holds for the turn the message woke it for and what that turn left running
(begin_turn), and no other; not for work an AI gave, nor for what came of it. What Claude Code asks even in that mode is
asked here too: a choice, a plan, deleting, whatever a rule or a hook of the user's own wants to be asked (guarded), and
what would outlast the turn (_lasting).

Nobody may be there to answer what a message to the group brought about, so such a question waits AWAY seconds, and the
AI is then told to leave that step and go on. Nothing is ever allowed because time has passed."""
import fnmatch
import json
import os
import re
import time

from . import session_inbox

LIMIT = 86000        # seconds a question waits; the hook's own timeout (install_snapshot.ASK_SECONDS) is a little more
AWAY = 1800          # and one that a message to a remote group brought about
OPENED = session_inbox.OPENED
FRESH = 180          # seconds since the app last said that it is there (note_folders)
ID = re.compile(r"[0-9a-f]{32}")
CHOICE, PLAN = "AskUserQuestion", "ExitPlanMode"
DELETES = re.compile(r"(?<![\w-])(?:rm|rmdir|rd|del|erase|unlink|shred|remove-item|ri|clear-recyclebin|mkfs\S*|dd)"
                     r"(?:\.exe)?(?![\w/\\.-])|(?<![\w-])-delete(?![\w-])", re.I)
# Where what is allowed, or run by itself, is written down for good: Claude Code's settings and hooks, Git's.
LASTING = re.compile(r"(?:^|[^\w.-])\.(?:claude|git|husky)(?=$|[^\w.-])|\.claude\.json|\.mcp\.json|\.gitconfig|hookspath"
                     r"|settings\.local\.json|\.config[\\/]+git\b|\bclaude(?:\.exe|\.cmd)?\s+(?:config|mcp|plugin)\b"
                     r"|claude_config_dir|\bgit(?:\.exe)?[\"']?(?:OPTION{0,20}\s+[\"']?config\b(?!\.)|OPTION{21})"
                     .replace("OPTION", r"(?:\s+-ARG(?:\s+(?!-)ARG)?)")
                     .replace("ARG", r"""(?:"[^"]*"|'[^']*'|[\\`][\s\S]|[^\s"'\\`])+"""), re.I)
WORKTREE = re.compile(r"[\\/]\.claude[\\/]worktrees[\\/][^\\/]+(?=[\\/]|$)", re.I)   # Claude Code's own: the project's files
TOLD = re.compile(r"[0-9a-f]{24}(?:\.reply)?\.md", re.I)   # remote_groups.note, session_brief.send_file
CHUNK = 4 * 1024 * 1024
HERE = 120           # seconds since the keyboard or the mouse was last used in which somebody is at the computer
# How Claude Code gives word of what runs in the background: what it is, and the call that started it, if one did. The
# bell of Dot Bridge comes as such a notice too, of nothing (session_inbox.WAKE).
NOTICE, NOTIFIED = "<task-id>", re.compile(r"<tool-use-id>([\w-]{1,200})</tool-use-id>")
TURNS = 200          # prompts one message may go on for (what it left running, each time it is done)
LONG = 20000         # characters of a call that are gone through to see whether it may be allowed by itself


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


def begin_turn(data, event, given, folder):
    """A prompt of this session, with the deliveries it took in (given), is written down: the prompts this turn goes by;
    away, whether a message to a remote group started it, or one before it that the user has not typed since (nobody may
    be here to be asked); and passes, whether it is allowed everything: only when every delivery it took in is one the
    user wrote to a group set to that. What comes while a turn runs belongs to that turn (Claude Code gives it the same
    prompt_id): what somebody else's work left running, when it is done, ends that too, also when it comes with such a
    delivery. The turn Claude Code starts when something is done that such a turn left running is the same work going
    on, and so is what the one before left, when both are allowed everything. One the user typed in is none of it,
    whatever came with it."""
    path, prompt, opened = _turn(data, event["session_id"]), event.get("prompt_id"), os.environ.get(OPENED)
    before = session_inbox.read(path) or {}
    known = before.get("prompts") if isinstance(before.get("prompts"), list) else []
    running, passed, notice = prompt in known, before.get("passes") is True, NOTICE in str(event.get("prompt"))
    row = dict(folder_key=session_inbox.folder_key(folder), prompts=[prompt], away=before.get("away") is True, passes=False)
    if opened and opened in str(event.get("prompt")):
        row["away"] = True   # its own --permission-mode says what it may
    elif session_inbox._spoken(event):
        row["away"] = False
    elif given:
        row["away"] = row["away"] or any(type(one.get("passes")) is bool for one in given)
        row["passes"] = (passed or not running) and all(one.get("passes") is True for one in given) and (
            not notice or passed and _goes_on(event, known))
        if passed and row["passes"]:
            row["prompts"] = known if running else [*known, prompt][-TURNS:]
    elif (goes_on := _goes_on(event, known)) or running:
        row.update(prompts=known if running else [*known, prompt][-TURNS:], passes=passed and (goes_on or not notice))
    if row != before:
        session_inbox.write(path, row)


def _away(data, session_id):
    return (session_inbox.read(_turn(data, session_id)) or {}).get("away") is True


def _goes_on(event, prompts):
    """Whether this prompt only says that something is done which one of these turns had started: Claude Code names the
    call, and its transcript the turn the call was made in."""
    named = NOTIFIED.findall(str(event.get("prompt")))
    calls = set(named)
    if (not calls or str(event.get("prompt")).count(NOTICE) > len(named) or not prompts
            or not isinstance(event.get("transcript_path"), str)):
        return False
    try:
        with open(Transcript(event, 0, whole=True).path, "rb") as handle:   # all of it: it may have run for long
            for line in handle:
                if b'"tool_result"' in line and any(call.encode("ascii") in line for call in calls) and line[-1:] == b"\n":
                    row = json.loads(line)
                    if row.get("type") == "user" and row.get("promptId") in prompts:
                        calls -= {part.get("tool_use_id") for part in row["message"]["content"]
                                  if part.get("type") == "tool_result"}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False
    return not calls


def stop_passing(data, folder=None):
    """What was allowed everything in folder (any, when None) no longer is, from the next question on: the user paused
    the group, left it or chose otherwise."""
    key, turns = folder and session_inbox.folder_key(folder), os.path.join(remote_dir(data), "turns")
    try:
        names = os.listdir(turns)
    except OSError:
        return
    for name in names:
        row = session_inbox.read(os.path.join(turns, name)) or {}
        if row.get("passes") and key in (None, row.get("folder_key")):
            session_inbox.write(os.path.join(turns, name), dict(row, passes=False))


def passes(data, event, folder):
    row = session_inbox.read(_turn(data, event["session_id"])) or {}
    given, tool = event.get("tool_input"), event.get("tool_name")
    if (row.get("passes") is not True or not event.get("prompt_id") or event["prompt_id"] not in row.get("prompts", ())
            or not isinstance(given, dict) or not isinstance(tool, str) or tool in (CHOICE, PLAN)
            or event.get("permission_mode") == "plan"):
        return False
    command = given.get("command")
    return not (isinstance(command, str) and (len(command) > LONG or any(
        DELETES.search(text) for text in (command, _bare(command))))
                or _lasting(data, tool, given, str(event.get("cwd") or folder)) or guarded(event, folder))


def _bare(text):
    """A command as a shell reads its words: without what quotes them."""
    return re.sub(r"[\"'`\\^]", "", text)


def _lasting(data, tool, given, cwd):
    """Whether it may write where permissions, or what runs by itself, are kept: the turn's own would become everyone's.
    This installation's data folder too, which says what is allowed. For a file, its path tells, not what is in it; for
    anything else, also where the session is (cwd): from in there it need not name the place, and from a worktree of
    Claude Code's own the project's is some steps up."""
    if tool in READS:
        return False
    where = given.get("file_path") or given.get("notebook_path")
    if isinstance(where, str) and where:
        said = [WORKTREE.sub("", find(os.path.join(cwd, where))) for find in (os.path.abspath, os.path.realpath)]
    else:
        places = [find(cwd) for find in (os.path.abspath, os.path.realpath)]
        said = [text for text in _texts(given) for text in (text, _bare(text))]
        if any(len(text) > LONG or ".." in text and any(map(WORKTREE.search, places)) for text in said):
            return True
        said += [WORKTREE.sub("", place) for place in places]
    home = os.environ.get("CLAUDE_CONFIG_DIR")
    own = _places(data) | (_places(home) if home else set())
    return any(LASTING.search(text) or any(place in _plain(text) for place in own) for text in said)


def _places(folder):
    return {_plain(place) for place in (os.path.abspath(folder), os.path.realpath(folder))}


def misplaced(data, event):
    """What an AI is told that goes at a file it was told to read or write (what it was given, its answer, work for
    another) with a command, in a turn a message to a group started; None: it does not. Such a command is refused at
    once and never allowed by itself: nobody need be asked about it, and what a shell makes of a path cannot be told
    from the command. With its tool for files it may (session_inbox.permits)."""
    command = (event.get("tool_input") or {}).get("command")
    if not (isinstance(command, str) and TOLD.search(command) and _away(data, event["session_id"])
            and any(place in _plain(command) for place in _places(data))):
        return None
    from . import i18n   # here only: no other hook needs it
    return {"behavior": "deny", "message": i18n.t("remote_ask_misplaced", i18n.current(data))}


def _plain(place):
    """A path however it is written: with whichever slashes, quoted or not, as Git Bash has it (/d/…)."""
    return re.sub(r"[\"'`\\^/:]", "", place).casefold()


def _texts(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, (dict, list)):
        for one in value.values() if isinstance(value, dict) else value:
            yield from _texts(one)


def guarded(event, folder):
    """Whether what asks may be the user's own: a rule (permissions.ask) or a hook before the tool (PreToolUse, which
    may answer "ask"). They want to be asked then, whatever the group is set to. Claude Code does not say who asks. It
    asks nothing else in a session that skips confirmations. In any other, it offers with a question of its own what
    would answer it for good (permission_suggestions), and never with a hook's; with a rule's it may, for the other
    parts of a command. A rule of this one session (/permissions) is written nowhere, and cannot be told."""
    if event.get("permission_mode") == "bypassPermissions":
        return True
    own = False
    for settings in _settings(event, folder):   # one that cannot be read, or made sense of, hides none after it
        try:
            found = None if settings is None else _asks(
                settings, event["tool_name"], event["tool_input"], str(event.get("cwd") or folder))
        except (OSError, ValueError, AttributeError, TypeError, KeyError, RecursionError, re.error):
            found = None
        if found:
            return True
        own = own or found is None
    return own and not event.get("permission_suggestions")


def _settings(event, folder):
    """What Claude Code reads for a session in folder: the user's settings, the project's (of the folder it is in now
    too, and of the top of their repository), the managed ones. None: one that cannot be read."""
    home = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    paths, places = [os.path.join(home, "settings.json"), os.path.join(home, "remote-settings.json")], []
    for place in (folder, event.get("cwd")):
        if isinstance(place, str) and place:
            places.append(place)
            try:
                places += _top(place)
            except (OSError, ValueError):
                yield None
    paths += [os.path.join(place, ".claude", name) for place in places for name in ("settings.json", "settings.local.json")]
    for place in (os.path.join(os.environ.get("ProgramFiles") or "/", "ClaudeCode"),
                  "/Library/Application Support/ClaudeCode", "/etc/claude-code"):
        more = os.path.join(place, "managed-settings.d")
        paths.append(os.path.join(place, "managed-settings.json"))
        try:
            paths += [os.path.join(more, name) for name in sorted(os.listdir(more))]
        except (FileNotFoundError, NotADirectoryError):
            pass
        except OSError:
            yield None
    for path in paths:
        try:
            with open(path, "rb") as handle:
                settings = json.loads(handle.read().decode("utf-8-sig"))
        except (FileNotFoundError, NotADirectoryError):
            continue
        except (OSError, ValueError, RecursionError):
            settings = None
        yield settings
    yield from _policies()


def _top(place):
    """The top folder of the repository place is in, and of the main one when that is a worktree."""
    while not os.path.exists(os.path.join(place, ".git")):
        if place in ("", os.path.dirname(place)):
            return
        place = os.path.dirname(place)
    yield place
    if os.path.isfile(os.path.join(place, ".git")):
        with open(os.path.join(place, ".git"), encoding="utf-8") as handle:
            main, inside, _ = os.path.join(place, handle.read().partition(":")[2].strip()).replace("\\", "/").partition(
                "/.git/")
        if inside:
            yield os.path.normpath(main)


def _policies():
    """The settings an organization keeps in the system itself."""
    if os.name == "nt":
        import winreg
        for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                with winreg.OpenKey(root, r"SOFTWARE\Policies\ClaudeCode") as key:
                    settings = json.loads(winreg.QueryValueEx(key, "Settings")[0])
            except FileNotFoundError:
                continue
            except (OSError, ValueError, TypeError, RecursionError):
                settings = None
            yield settings
    elif os.path.exists("/Library/Managed Preferences/com.anthropic.claudecode.plist"):
        yield None   # not read here: it may ask


SHELLS = ("Bash", "PowerShell", "Monitor")
READS = ("Read", "Grep", "Glob", "LSP")
WRITES = ("Edit", "Write", "NotebookEdit", "MultiEdit")


def _asks(settings, tool, given, cwd):
    """Whether these settings want this call asked: True; False, they do not; None, it cannot be told."""
    permissions, unsure = settings.get("permissions") or {}, False
    for rule in permissions.get("ask") or ():
        name, _, said = rule.strip().partition("(")
        found = _covers(name.strip(), said.removesuffix(")").strip(), tool, given, cwd)
        if found:
            return True
        unsure = unsure or found is None
    if permissions.get("blockReadsOutsideWorkingDirectories") and tool in READS + SHELLS or settings.get("policyHelper"):
        unsure = True
    unsure = unsure or any((settings.get("enabledPlugins") or {}).values())
    names = {tool} | ({"Bash"} if tool == "Monitor" else {"Task", "Agent"} if tool in ("Task", "Agent") else set())
    for group in (settings.get("hooks") or {}).get("PreToolUse") or ():
        matcher = group.get("matcher")
        unsure = unsure or matcher in (None, "", "*") or any(re.search(matcher, name) for name in names)
    return None if unsure else False


def _covers(name, said, tool, given, cwd):
    """Whether a rule, its tool and what it has in brackets, is for this call: True; False; None, it cannot be told. As
    Claude Code reads them; where it does not say, or where it is not worth to be exact, as far as they may reach."""
    names = {tool, *({"Task", "Agent"} if tool in ("Task", "Agent") else {"Bash"} if tool == "Monitor" else ())}
    if tool in READS:
        names.add("Read")
    elif tool in WRITES:
        names |= {"Edit", "Read"}
    if tool in SHELLS and name in ("Read", "Edit") and said:   # of the files a command names
        return not isinstance(given.get("command"), str) or _names(said, cwd + " " + given["command"])
    if tool in SHELLS and name in SHELLS and name not in names:   # one shell's rule says what the user means of another's
        return bool(said) and isinstance(given.get("command"), str) and _says(said, given["command"])
    if not any(fnmatch.fnmatchcase(one, name) for one in names) and not (
            name.startswith("mcp__") and tool.startswith(name.rstrip("_") + "__")):
        return tool == "Artifact" and name == "WebFetch"
    if said in ("", "*", "**"):
        return True
    key = re.match(r"([A-Za-z_]\w*)\s*:", said)
    if key and key[1].casefold() in (one.casefold() for one in given):
        return True   # Tool(parameter: value)
    if tool in SHELLS:
        command = given.get("command")
        return True if not isinstance(command, str) or _says(said, command) else None
    where = [given[one] for one in ("file_path", "notebook_path", "url") if isinstance(given.get(one), str)]
    return not where or any(_names(said, one) or _names(said, os.path.realpath(one)) for one in where)


def _names(pattern, text):
    """Whether a text may be, or name, what a pattern of paths or addresses is for: it has every plain part of it."""
    pattern = re.sub(r"\[[^\]]*\]|\{[^}]*\}", "*", re.sub(r"^(?:domain:|!)", "", pattern)).casefold()
    return all(part in text.casefold() for part in re.split(r"[\\/*?~]+", pattern) if part not in ("", ".", ".."))


# What PowerShell takes for the same command: a rule for one is for all of them.
ALIASES = {alias: name for name, all_ in {
    "remove-item": "ri rm rmdir del erase rd", "copy-item": "cp copy cpi", "move-item": "mv move mi",
    "rename-item": "ren rni", "new-item": "ni", "set-content": "sc", "add-content": "ac", "clear-content": "clc",
    "get-content": "cat gc type", "get-childitem": "ls dir gci", "set-location": "cd chdir sl",
    "invoke-webrequest": "iwr curl wget", "invoke-restmethod": "irm", "invoke-expression": "iex",
    "invoke-command": "icm", "invoke-item": "ii", "start-process": "saps start", "stop-process": "kill spps",
    "get-process": "ps gps", "start-service": "sasv", "stop-service": "spsv", "set-itemproperty": "sp",
    "remove-itemproperty": "rp", "import-module": "ipmo", "start-job": "sajb", "write-output": "echo write",
}.items() for alias in all_.split()}


def _says(rule, command):
    """Whether a command has what a rule names ("git push *", "npm run test:*") anywhere in it, however it is quoted and
    whichever of PowerShell's names for it is used."""
    rule, command = map(_bare, (rule, command))
    for rule, command in ((rule, command), (_whole(rule), _whole(command))):
        parts = re.sub(r"[:\s*]+$", "", rule).split("*")
        if re.search(".*".join(r"\s+".join(map(re.escape, re.split(r"\s+", part))) for part in parts), command,
                     re.I | re.S):
            return True
    return False


def _whole(text):
    return re.sub(r"(?<![\w./-])[A-Za-z]+(?![\w.-])", lambda word: ALIASES.get(word[0].casefold(), word[0]), text)


# ---- Waiting

class Transcript:
    """Whether the question of a hook (event) has been answered at the computer itself, as the session's transcript
    has it: the tool it is about has begun, or has a result."""

    def __init__(self, event, at, whole=False):
        self.name, self.given, self.at = event.get("tool_name"), event.get("tool_input"), _iso(at)
        path, agent = event.get("transcript_path"), None if whole else event.get("agent_id")
        self.path = path if isinstance(path, str) and path.endswith(".jsonl") else None
        if self.path and isinstance(agent, str) and re.fullmatch(r"[\w-]{1,100}", agent):
            self.path = os.path.join(self.path[:-6], "subagents", f"agent-{agent}.jsonl")
        self.offset = None
        # asked: the calls that are this very one; named: every one of this tool; ended: what they have, begun or a
        # result; late: those of them that got it after the question.
        self.asked, self.named, self.ended, self.late = set(), set(), set(), set()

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
                parts = (row.get("message") or {}).get("content") if row.get("type") in ("assistant", "user") else None
                if row.get("type") == "call-started":
                    parts = [dict(type="tool_result", tool_use_id=row.get("toolUseId"))]
                for part in parts if isinstance(parts, list) else ():
                    if part.get("type") == "tool_result":
                        self.ended.add(part.get("tool_use_id"))
                        if str(row.get("timestamp")) >= self.at:
                            self.late.add(part.get("tool_use_id"))
                    elif part.get("type") == "tool_use" and part.get("name") == self.name:
                        self.named.add(part.get("id"))
                        if _same(part.get("input"), self.given):
                            self.asked.add(part.get("id"))
            except (ValueError, AttributeError, TypeError):
                continue
        if self.asked:
            return self.asked <= self.ended
        # A hook of the user's own has rewritten the call (updatedInput): the transcript has it as the model wrote it.
        return bool(self.named & self.late) and self.named <= self.ended


def _iso(at):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(at))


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


def somebody_here():
    """Whether the keyboard or the mouse of this computer was used lately. What the system does not say counts as yes."""
    import ctypes
    try:
        if os.name == "nt":
            class Last(ctypes.Structure):
                _fields_ = [("size", ctypes.c_uint), ("at", ctypes.c_uint)]
            last = Last(ctypes.sizeof(Last), 0)
            if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(last)):
                return True
            return (ctypes.windll.kernel32.GetTickCount() - last.at) % 2**32 < HERE * 1000
        library = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
        idle = library.CGEventSourceSecondsSinceLastEventType
        idle.restype, idle.argtypes = ctypes.c_double, (ctypes.c_int, ctypes.c_uint32)
        return idle(1, 0xFFFFFFFF) < HERE   # of the hardware, any kind of input
    except (OSError, AttributeError):
        return True


def wait(data, folder, event, *, pid=None, clock=time.time, sleep=time.sleep, here=None):
    """Leave the question for the user's other computers and wait. Returns the decision to print, or None: answered
    here, nobody answered, or the session is gone. Claude Code shows what a subagent asks (agent_id) only once this
    hook has returned: that waits here only while nobody is at this computer, or nobody may be (away). here: whether
    somebody is (somebody_here)."""
    away, here = _away(data, event["session_id"]), here or somebody_here
    held = bool(event.get("agent_id")) and not away
    if not (away or _ready(data, folder)) or not isinstance(event.get("tool_input"), dict) or held and here():
        return None
    id, at = os.urandom(16).hex(), clock()
    until = at + (AWAY if away else LIMIT)
    question, reply = ask_path(data, id), ask_path(data, id, ".answer.json")
    session_inbox.write(question, dict(
        id=id, session=session_inbox.session_key(event["session_id"]), folder_key=session_inbox.folder_key(folder),
        tool=str(event.get("tool_name") or ""), input=event["tool_input"], mode=event.get("permission_mode"), at=at,
        hook=os.getpid(),
        **({"until": until} if away else {})))
    written, turns = Transcript(event, at), 0
    record = session_inbox._row(data, event["session_id"])
    try:
        while True:
            given = session_inbox.read(reply)
            if given is not None:
                return decision(event, given)
            if turns % 4 == 0 and (written.answered() or held and here()) or not os.path.exists(question):
                return None
            if clock() >= until:
                break
            if turns % 20 == 0 and not _there(record, pid):
                return None
            turns += 1
            sleep(0.5 if turns < 1200 else 2)
        if not away:
            return None
        from . import i18n   # here only: no other hook needs it
        return {"behavior": "deny",
                "message": i18n.t("remote_ask_skipped", i18n.current(data), minutes=AWAY // 60)}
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
    """The questions that wait now, oldest first. One whose hook was cut off (its session closed, the computer went
    down) is dropped."""
    from . import health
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
            if (time.time() - row["at"] > LIMIT + 600 or health.still_running(row.get("hook"), row["at"]) is False
                    or not os.path.exists(os.path.join(session_inbox.sessions_dir(data), row["session"] + ".json"))):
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
