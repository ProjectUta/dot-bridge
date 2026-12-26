"""What goes on now in the sessions of the remote groups' folders, on every computer of the user's: each computer says it
in one signed file of its own (live_wire), replaced as a whole whenever something changes.

    {"from", "at", "n", "groups": {<group>: [session, …]}, "asks": [ask, …], "replies": [reply, …], "sig"}

- session: one open in the folder this computer chose for the group: {"id": its key, "title", "state", "at", "said":
  [[who, at, text], …]}. said is what the user and the AI said in it since this computer joined, the last of it, and
  nothing else: no commands, no files, nothing they gave back; tokens and keys are masked, and so is where the folder is
  on this computer. A group's setting on a computer (share) leaves said out. Nothing of a group paused here goes out.
  One whose id is the start of a message's is no session: the one opened for that message has not been heard of
  (remote_groups.silent). A version that does not know this shows its title, which says so.
- ask: what Claude Code asks there and waits for (session_ask), in every group of that folder: {"id", "group",
  "session", "tool", "at", "until" ("": as long as it takes), "text": the command, the plan, the file and what is to be
  written, "cut": how much of it is left out, "more": [[name, value], …] the rest of the call, "left": how much of that
  is not shown, "masked": in how many places something of it is, "questions"}. Whatever the command and the file have in
  them is shown, but for tokens and keys, and of those nothing but the value (_Named). With nothing masked, cut or left
  the text is what was asked, but that characters nobody would see are there by their number (_visible).
- reply: the user's answer to the ask of another computer: {"ask", "of": the ask's digest, "to", "do", "text",
  "answers": for each question {"picked": which options, by their place, "own": the user's own words}}. It counts for
  that one ask, as it was shown (of), and only from a computer in that group, by a list of the user's computers that was
  checked lately (_fresh).

It shows, and it answers questions: nothing said in it is ever given to an AI session. What starts work is in the
signed messages of the group (remote_groups)."""
import contextlib
import json
import os
import re
import time
from datetime import datetime, timezone

from . import device_protocol as p, handoff, i18n, live_wire, remote_groups as groups, session_ask, session_inbox

FIELDS = {"from", "at", "n", "groups", "asks", "replies", "sig"}
SESSIONS, SAID, SAID_BYTES, TEXT, ASK_TEXT, MORE, MORE_TEXT = 8, 30, 24 * 1024, 4000, 6000, 20, 600
STATES = ("busy", "idle")
# Seconds: between two looks at the sessions here; between two pushes that are not urgent (GitHub asks for no more than
# six a minute in one repository, so every computer that is saying something takes its turn); between two looks at what
# the others say, by whether anything there may matter this moment; until what was said is said again, to show that
# this computer is there; until one that has said nothing counts as away.
LOOK, PUSH, SOON, SLOW, IDLE, AGAIN, AWAY = 2, 10, 2, 8, 20, 240, 600
QUICK = 3            # seconds an ask is left to whoever may be sitting at the computer it is on
KEEP_REPLY = 1800
FRESH = 600          # how old the last look at the list of the user's computers may be for an answer to count
NOTHING = dict(groups={}, asks=[], replies=[])
GONE = b"{}"         # in place of what a computer no longer on the list had said
CLEARED = live_wire.packed(GONE, 0)[0]
HEAD = 4 * 1024 * 1024
MASK = "[…]"
FOUND = "\0"         # in its place until all are found (_mask); no text has one by then
# What is never shown of a text: what is in a private key, tokens by their form, the password in an address or after its
# name. Whatever else is secret cannot be told from the text around it.
KEY = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----.*?(?:-----END [A-Z0-9 ]*PRIVATE KEY|\Z)", re.S)
# Its lines, however they are put together: one below the other, or in one with \n, `n, %0A, quotes or commas between.
_PART = r"(?=[a-z+/]*[A-Z0-9])(?=[A-Z0-9+/]*[a-z])[A-Za-z0-9+/]{40,}={0,2}"
_BREAK = r"(?:\\+[nr]|`[nr]|%0[AaDd]|\\*[\"']|[\s,]|⟨U\+\w+⟩)"
KEY_LINES = re.compile(rf"(?:(?<![\w+/=\\`%])|(?<=[\\`][nr])|(?<=%0[AaDd])){_PART}(?:{_BREAK}+{_PART})*"
                       rf"(?:{_BREAK}+[A-Za-z0-9+/]{{1,39}}(?:={{1,2}}(?![\w+/=])|(?={_BREAK}*-----END)))?")
FORMS = [(re.compile(pattern, flags), into) for pattern, flags, into in (
    (r"(?<![A-Za-z0-9])(?:(?:gh[pousr]_|github_pat_|sk-|gl[a-z]{2,5}-|xox[a-z]-|xapp-|hf_|npm_|pypi-|dckr_pat_|whsec_"
     r"|GOCSPX-|ya29\.|do[opr]_v1_)[\w.-]{16,}|[rsp]k_(?:live|test)_\w{10,}|(?:AKIA|ASIA|AROA|AIDA)[A-Z0-9]{16}"
     r"|AIza[\w-]{30,}|SG\.[\w-]{16,}\.[\w-]{16,}|AGE-SECRET-KEY-\w+|\d{8,10}:AA[\w-]{30,}"
     r"|eyJ[\w-]{8,}\.eyJ[\w-]{8,}(?:\.[\w-]*)?)", 0, FOUND),
    (r"(hooks\.slack\.com/(?:services|workflows)/|discord(?:app)?\.com/api/webhooks/)[\w/-]+", re.I, r"\1" + FOUND),
    (r"\b(bearer|basic|digest)([ \t]+)[\w.~+/=-]{12,}", re.I, r"\1\2" + FOUND),
)]
# A parameter of a call that is one, by its name.
SECRET = re.compile(r"(?:passw(?:or)?d|passphrase|secret|token|credential|(?:api|access|private|secret)[_-]?key)s?$",
                    re.I)


class _Quotes:
    """What of a text is in quotes, from its start on, as a shell reads it (escape: what it has for the next character to
    be nothing but that). No shell: each line by itself, and so is what a shell is given as it is (<<X, and @' in
    PowerShell)."""

    def __init__(self, text, escape=""):
        skip, end = re.escape(escape or "\\") + ".", r"(?:⟨U\+\w+⟩|[ \t])*"
        here, self.until = {"": ("", ""), "`": (rf"|@(?P<until>[\"'])(?={end}\n)|(?<![^\n])[\"']@", "\n{}@"), "\\": (
            r"|(?<!<)<<(?!<)-?[ \t]*[\"']?(?P<until>\w[\w.-]*)[\"']?", rf"\n[ \t]*{{}}{end}(?![^\n])")}[escape or ""]
        self.text, self.at, self.inside, self.since, self.found = text, 0, "", 0, None
        self.row, self.lines = 0, 0 if escape else len(text)   # up to there; what begins in that row comes after it
        self.next = {quote: re.compile(marks, re.S) for quote, marks in (
            ("'", r"['\n]"), ('"', rf"{skip}|[\"\n]"), ("", rf"{skip}{here}|[\"'\n]|(?<![^\s;|&()])#[^\n]*"))}

    def look(self, at):
        """The quote that what is there is in; "": none. Each time further on."""
        while True:
            self.found = self.found or self.next[self.inside].search(self.text, self.at)
            if not self.found:
                self.at = len(self.text)
            if not self.found or self.found.start() >= at:
                return self.inside
            mark, self.found, self.at = self.found, None, self.found.end()
            until = mark.groupdict().get("until")
            if mark[0] == "\n":
                self.inside = "" if mark.start() < self.lines else self.inside
            elif mark[0] in ("'", '"'):
                self.inside, self.since = "" if self.inside else mark[0], mark.end()
            elif until and not self.row <= mark.start() < self.lines:
                if mark.start() >= self.lines:
                    self.row = self.text.find("\n", mark.end()) % (len(self.text) + 1)
                end = re.compile(self.until.format(re.escape(until))).search(self.text, max(mark.end(), self.lines - 1))
                self.lines = end.start() + 1 if end else len(self.text)

    def opens(self, at, quote):
        """Whether the quote there begins something, and does not end it: echo "token="; make; echo "done"."""
        inside = self.look(at)
        if not inside:
            return len(quote) == 1
        return quote != inside and self.text.count(quote, self.since, at) % 2 == 0   # quotes within quotes


class _Named:
    """What stands behind its name. In quotes it goes as far as they do, whatever it has in it, short of what a shell
    puts in there itself: $(…) and `…`. Elsewhere, where the text may run (shell), nothing a shell makes more of than
    text is taken for a value, nor what is on another line, nor a word that may be a command: "TOKEN= make", and in
    PowerShell "$token = make". quoted, bare: what may be between the two, besides characters nobody sees (_visible);
    least: how short a value can be."""

    def __init__(self, name, quoted, bare, least, but, shell):
        value = r"(?:(?!\$\()[^\s\"',;\\`|&<>()])" if shell is not None else r"[^\s\"',;\\]"
        quoted, bare = (rf"(?:⟨U\+\w+⟩)*{gap}(?:⟨U\+\w+⟩)*" for gap in (quoted, bare))
        self.quoted = re.compile(
            rf"({name}{quoted})(?:(\\?\"){but}(?:(?!\$\(|\\\")[^\"`\n]){{{least},}}(?=\\?\"|`|\$\()"
            rf"|('){but}[^'\n]{{{least},}}(?='))", re.I)
        self.bare = re.compile(rf"({name}(?:{quoted}\\?[\"']|{bare})){but}{value}{{{least},}}", re.I)
        self.shell = shell

    def sub(self, _, text):
        quotes = _Quotes(text, self.shell)

        def quoted(found):
            quote = found[2] or found[3]
            if self.shell is not None and not quotes.opens(found.end(1), quote):
                return found[0]
            return found[1] + quote + FOUND

        def bare(found):
            if self.shell is not None and re.search(r"=[ \t]*$", found[1]) and re.search(
                    r"\$\{?[\w:.]*$", found.string[max(0, found.start() - 80):found.start()]):
                return found[0]
            return found[1] + FOUND
        return self.bare.sub(bare, self.quoted.sub(quoted, text))


class _Address:
    """The password in an address: https://name:password@…"""
    ONE = re.compile(r"(://[^\s/:@\"'`]{0,200}:)((?:(?!\$\()[^\s/@\"'`]){1,400})(?=@)")

    def __init__(self, shell):
        self.shell = shell

    def sub(self, _, text):
        quotes = _Quotes(text, self.shell)

        def one(found):
            if self.shell is not None and re.search(r"[;|&<>()]", found[2]) and not quotes.look(found.start()):
                return found[0]
            return found[1] + FOUND
        return self.ONE.sub(one, text)


def _rules(quoted, bare, shell):
    """What is never shown of a text that has names of secrets in it (_Named). shell: what its quotes go by (_Quotes);
    None: it is only read."""
    name = (r"(?:(?:api|access|account|private|secret|signing|encryption)[_-]?key|secret|token|passw(?:or)?d|passphrase"
            r"|pwd|credentials?)(?:[_-][\w.-]{0,40}|s)?\\?[\"']?")
    flag, gap = r"--?[\w-]{0,40}(?:token|passw(?:or)?d|secret|api-?key)[\w-]{0,20}", r"[ =][ \t]*"
    return FORMS + [(rule, "") for rule in (_Address(shell), _Named(name, quoted, bare, 6, r"(?!\d{1,9}\b)", shell),
                                            _Named(flag, gap, gap, 4, "(?!-)", shell))]


# What was said is only read; so is a choice (TOKENS), and names tell nothing there: "credentials: include" is what the
# user chooses. A command runs, and what is written may.
TOKENS = FORMS + [(_Address(None), "")]
READ = _rules(*(r"\s*(?:=>|[:=]=?)\s*",) * 2, None)
WRITTEN = _rules(*(r"[ \t]*(?:=>|[:=]=?)[ \t]*",) * 2, "")
COMMAND, POWERSHELL = (_rules(r"[ \t]*(?:=>|[:=]=?)[ \t]*", r"(?:[ \t]*(?:=>|:|==)[ \t]*|=|[ \t]+=[ \t]*)", escape)
                       for escape in "\\`")
# What nobody sees of a text, though it counts as printable. What makes an emoji of the sign before it is no such thing.
BLANK = re.compile(r"[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u2800\u3164\ufe00-\ufe0e\uffa0\U000e0100-\U000e01ef]"
                   r"|(?<![\u203c-\u3299\U0001f000-\U0001faff])\ufe0f")


def live_dir(data):
    return os.path.join(session_ask.remote_dir(data), "live")


def _own(data):
    return os.path.join(session_ask.remote_dir(data), "own.json")


def _replies_dir(data):
    return os.path.join(session_ask.remote_dir(data), "replies")


def _visible(text):
    """Every character of it to be seen: one that would not be, or would be taken for another, by its number."""
    text = BLANK.sub(lambda found: f"⟨U+{ord(found[0]):04X}⟩", text.replace("⟨U+", "⟨U+27E8⟩U+"))
    return "".join(c if c in "\n\t" or c.isprintable() else f"⟨U+{ord(c):04X}⟩" for c in text)


def _mask(text, rules):
    """(the text without what is never shown, in how many places that was)."""
    text = KEY.sub(lambda key: KEY_LINES.sub(FOUND, key[0]), text)
    for pattern, into in rules:
        text = pattern.sub(into, text)
    return text.replace(FOUND, MASK), text.count(FOUND)


def masked(text):
    """What was said, to be read: without what is never shown, and without characters nobody sees."""
    return _mask("".join(c if c in "\n\t" or c.isprintable() else " " * c.isspace()
                         for c in text.replace("\r\n", "\n")), READ)[0]


def _clean(text, limit, rules=None):
    """(text to show, how many characters of it are left out, in how many places something is masked). rules: of what
    the user decides about, where every character counts; None: it was said."""
    text, places = (masked(text), 0) if rules is None else _mask(_visible(text), rules)
    return text[:limit], max(0, len(text) - limit), places


def _title(text):
    return " ".join(_clean(text, 400)[0].split())[:80]


# ---- What is said in a session

def _place(path):
    """A folder as a text may spell it."""
    parts = [re.escape(part) for part in re.split(r"[\\/]+", os.fspath(path)) if part]
    return re.compile((r"[\\/]*" if parts[0][-1:] != ":" else "") + r"[\\/]+".join(parts), re.I)


class Said:
    """The last of what was said in one session, read from its transcript as it grows. folder: where it is open; data:
    this installation's, which only what Dot Bridge itself says at the start of a session names."""

    def __init__(self, path, folder, data):
        self.folder, self.data = _place(folder), _place(data)
        self.path, self.offset, self.rows, self.state = path, None, [], "idle"
        self.title = ""     # the name Claude Code gave the session by itself

    def look(self):
        """Read on. Returns whether anything changed."""
        try:
            size = os.stat(self.path).st_size
            if self.offset is None or size < self.offset:
                self.offset, self.rows, first = max(0, size - HEAD), [], size > HEAD
            else:
                first = False
            if size == self.offset:
                return False
            with open(self.path, "rb") as handle:
                handle.seek(self.offset)
                raw = handle.read(HEAD * 2)
        except OSError:
            return False
        whole = raw.rfind(b"\n") + 1
        self.offset += whole
        before = self.title, self.state, len(self.rows), self.rows[-1:]
        for line in raw[:whole].splitlines()[1 if first else 0:]:
            if line.startswith(b'{"type":"ai-title"'):
                with contextlib.suppress(ValueError, KeyError):
                    self.title = str(json.loads(line)["aiTitle"])
            elif b'"type":"user"' in line or b'"type":"assistant"' in line:
                with contextlib.suppress(ValueError, AttributeError, TypeError, KeyError):
                    self.take(json.loads(line))
        self.rows = self.rows[-SAID:]
        return before != (self.title, self.state, len(self.rows), self.rows[-1:])

    def take(self, row):
        kind, message = row.get("type"), row.get("message") or {}
        # What Claude Code writes itself is not the user's word: the summary a compacted session goes on from, too.
        if kind not in ("user", "assistant") or any(row.get(name) for name in (
                "isSidechain", "isMeta", "isCompactSummary", "isVisibleInTranscriptOnly")):
            return
        content = message.get("content")
        parts = [dict(type="text", text=content)] if isinstance(content, str) else content or []
        texts = [part["text"] for part in parts if part.get("type") == "text" and part["text"].strip()]
        if kind == "user":
            if any(part.get("type") == "tool_result" for part in parts):
                self.state = "busy"
                return
            if any(text.startswith("[Request interrupted") for text in texts):
                self.state = "idle"
                return
            self.state = "busy"
            origin = row.get("origin")
            if isinstance(origin, dict) and origin.get("kind") != "human":
                return
            texts = [text for text in texts if not re.match(r"\s*<[a-z][\w-]*>", text) and not self.data.search(text)]
        else:
            self.state = "idle" if message.get("stop_reason") in ("end_turn", "stop_sequence", "refusal") else "busy"
        for text in texts:
            text = self.folder.sub("…", self.data.sub("…", text))
            self.rows.append(["user" if kind == "user" else "ai", str(row.get("timestamp"))[:19] + "Z", text])

    def last(self, since=""):
        """What goes out of it: the last ones that fit, none from before since."""
        rows, size = [], 0
        for who, at, text in reversed([row for row in self.rows if row[1] >= since]):
            shown, cut, _ = _clean(text, TEXT)
            size += len(shown.encode("utf-8"))
            if size > SAID_BYTES and rows:
                break
            rows.append([who, at, shown + ("…" if cut else "")])
        return rows[::-1]


# ---- What Claude Code asks

def shown_ask(row, gid):
    """An ask as the user sees it on another computer, everything they decide about in it."""
    given, tool, hidden = dict(row["input"]), row["tool"], 0

    def clean(text, limit, rules=WRITTEN):
        nonlocal hidden
        shown, cut, places = _clean(text, limit, rules)
        hidden += places
        return shown, cut
    questions, asked, left = [], given.pop("questions", None) if tool == session_ask.CHOICE else None, 0
    for question in asked or []:
        options = question.get("options") or []
        left += max(0, len(options) - 12)
        questions.append(dict(   # the choice itself: "credentials: include" is one
            question=clean(str(question["question"]), TEXT, TOKENS)[0],
            header=clean(str(question.get("header") or ""), 80, TOKENS)[0], multi=question.get("multiSelect") is True,
            options=[dict(label=clean(str(option["label"]), 400, TOKENS)[0], description=clean("\n".join(
                str(option[key]) for key in ("description", "preview") if option.get(key)), TEXT, TOKENS)[0])
                for option in options[:12]]))
    left += max(0, len(questions) - 8)
    rules = WRITTEN
    if tool == session_ask.PLAN:
        text = str(given.pop("plan", None) or "")
    elif isinstance(given.get("command"), str):
        text, rules = given.pop("command"), POWERSHELL if tool == "PowerShell" else COMMAND
    else:
        path = [str(given.pop(key)) for key in ("file_path", "notebook_path") if given.get(key)]
        text = "\n".join(path + [f"{key}: {_said(given.pop(key))}" for key in (
            "content", "old_string", "new_string", "new_source", "edits") if path and key in given])
    more = []
    for key, value in given.items():
        if len(more) == MORE:
            left += 1
            continue
        value, secrets = _without_secrets(value, SECRET.search(str(key)))
        hidden += secrets
        shown, cut = clean(_said(value), MORE_TEXT)
        more.append([_clean(str(key), 100, TOKENS)[0], shown + ("…" if cut else "")])
        left += bool(cut)
    text, cut = clean(text, ASK_TEXT, rules)
    return dict(id=row["id"], group=gid, session=row["session"], tool=tool[:120], at=_iso(row["at"]),
                until=_iso(row["until"]) if row.get("until") else "", text=text, cut=cut, more=more, left=left,
                masked=hidden, questions=questions[:8])


def _without_secrets(value, secret):
    """(a parameter without the values that are secret by their names, how many those are). secret: its own is one."""
    if isinstance(value, str):
        return (MASK, 1) if secret and value else (value, 0)
    if isinstance(value, dict):
        rows = {key: _without_secrets(one, secret or SECRET.search(str(key))) for key, one in value.items()}
        return {key: one for key, (one, _) in rows.items()}, sum(count for _, count in rows.values())
    if isinstance(value, list):
        rows = [_without_secrets(one, secret) for one in value]
        return [one for one, _ in rows], sum(count for _, count in rows)
    return value, 0


def _said(value):
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def _answers(shown, answers):
    """Whether answers has one for each question that was shown, of the options it has."""
    return len(answers) == len(shown) and all(
        all(place < len(question["options"]) for place in one["picked"])
        and (one["picked"] or one["own"]) and (question["multi"] or len(one["picked"]) + bool(one["own"]) == 1)
        for question, one in zip(shown, answers))


def _in_its_words(row, answers):
    """The answers to a choice as the session asked it, whatever of that was masked where the user picked."""
    if row["tool"] != session_ask.CHOICE:
        return {}
    return {question["question"]: ", ".join(
        [str(question["options"][place]["label"]) for place in one["picked"]] + ([one["own"]] if one["own"] else []))
        for question, one in zip(row["input"].get("questions") or [], answers)}


def _iso(at):
    return datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def of(ask):
    """The ask an answer is to: exactly what was shown."""
    return p.digest(p.canonical(ask))


def _text(value, limit, least=0):
    p.require(isinstance(value, str) and least <= len(value) <= limit and "\x00" not in value)


def _rows(value, limit):
    p.require(isinstance(value, list) and len(value) <= limit)
    return value


def _check_ask(ask, gids):
    p.require(isinstance(ask, dict) and set(ask) == {
        "id", "group", "session", "tool", "at", "until", "text", "cut", "more", "left", "masked", "questions"})
    for key, pattern in (("id", p.ID), ("group", p.ID), ("session", session_inbox.SESSION)):
        p.require(isinstance(ask[key], str) and pattern.fullmatch(ask[key]))
    p.require(ask["group"] in gids and all(type(ask[key]) is int for key in ("cut", "left", "masked")))
    for name, value in _rows(ask["more"], MORE):
        _text(name, 100)
        _text(value, MORE_TEXT + 1)
    _text(ask["tool"], 120)
    _text(ask["text"], ASK_TEXT)
    p.timestamp(ask["at"])
    if ask["until"] != "":
        p.timestamp(ask["until"])
    for question in _rows(ask["questions"], 8):
        p.require(set(question) == {"question", "header", "multi", "options"} and type(question["multi"]) is bool)
        _text(question["question"], TEXT)
        _text(question["header"], 80)
        for option in _rows(question["options"], 12):
            p.require(set(option) == {"label", "description"})
            _text(option["label"], 400)
            _text(option["description"], TEXT)


def _check_reply(reply):
    p.require(isinstance(reply, dict) and set(reply) == {"ask", "of", "to", "do", "text", "answers"}
              and reply["do"] in ("allow", "deny"))
    for key, pattern in (("ask", p.ID), ("of", p.HASH), ("to", p.ID)):
        p.require(isinstance(reply[key], str) and pattern.fullmatch(reply[key]))
    _text(reply["text"], TEXT)
    for one in _rows(reply["answers"], 8):
        p.require(isinstance(one, dict) and set(one) == {"picked", "own"} and all(
            type(place) is int and 0 <= place < 12 for place in _rows(one["picked"], 12))
            and len(set(one["picked"])) == len(one["picked"]))
        _text(one["own"], TEXT)


def verified(raw, device, member, gids, after):
    """What another computer says, checked: signed by it, newer than what it said before (after)."""
    row = p.parse(raw)
    p.require(set(row) == FIELDS and row["from"] == device and type(row["n"]) is int and row["n"] > after)
    p.timestamp(row["at"])
    p.verify(member["public"], "remote-live", row)
    p.require(isinstance(row["groups"], dict) and all(p.ID.fullmatch(gid) for gid in row["groups"]))
    for sessions in row["groups"].values():
        for one in _rows(sessions, SESSIONS):
            p.require(isinstance(one, dict) and set(one) == {"id", "title", "state", "at", "said"}
                      and one["state"] in STATES and session_inbox.SESSION.fullmatch(one["id"]))
            _text(one["title"], 80)
            p.timestamp(one["at"])
            for who, at, text in _rows(one["said"], SAID):
                p.require(who in ("user", "ai"))
                p.timestamp(at)
                _text(text, TEXT + 1)
    for ask in _rows(row["asks"], 40):
        _check_ask(ask, gids | row["groups"].keys())
    for reply in _rows(row["replies"], 40):
        _check_reply(reply)
    return row


# ---- The windows' side: reads and writes files, whoever runs the exchange

def _bound(state, every=False):
    """{group: this computer's choice} of the groups it is in and does not pause; every: the paused ones too."""
    local = state.get("remote", {})
    if state.get("devices", {}).get("status") != "active" or local.get("paused") and not every:
        return {}
    known = (state["devices"].get("remote") or {}).get("groups", {})
    return {gid: binding for gid in local.get("bindings", {}) if gid in known
            and (binding := groups._binding(state, gid)) and (every or not binding.get("paused"))}


def asks_here(store, state=None):
    """[(the question, the ask as shown)] of the sessions of this computer's groups: once for each group of a folder."""
    folders = {}
    for gid, binding in sorted(_bound(state or store.read()).items()):
        folders.setdefault(session_inbox.folder_key(binding["folder"]), []).append(gid)
    rows = []
    for row in session_ask.waiting(store.data):
        for gid in folders.get(row["folder_key"], ()):
            with contextlib.suppress(KeyError, TypeError, AttributeError):
                rows.append((row, shown_ask(row, gid)))
    return rows


def _checked(data):
    return os.path.join(session_ask.remote_dir(data), "checked.json")


def note_checked(store, pin):
    """The device repository is where it was when the list of the user's computers was last read (devices.poll)."""
    if os.path.isdir(session_ask.remote_dir(store.data)):
        before = session_inbox.read(_checked(store.data)) or {}
        if before.get("pin") != pin or time.time() - before.get("at", 0) > 60:
            session_inbox.write(_checked(store.data), dict(pin=pin, at=time.time()))


def _fresh(store, state):
    """Whether that list was read, or found to be as it was, lately: a computer taken off it since must not answer."""
    data = state.get("devices", {})
    row = session_inbox.read(_checked(store.data)) or {}
    at = max(p.timestamp(data["synced_at"]), row["at"] if row.get("pin") == data["pin"] else 0) if (
        data.get("status") == "active" and data.get("synced_at")) else 0
    return -60 < time.time() - at < FRESH


def heard(store, state=None):
    """{device: what it said last, with got: when it came here}, of the computers on the list."""
    state = state or store.read()
    rows = {}
    for member in state.get("devices", {}).get("members", ()):
        row = session_inbox.read(os.path.join(live_dir(store.data), member["id"] + ".json"))
        if row and isinstance(row.get("said"), dict) and member["id"] != state["devices"]["repo"]["me"]:
            rows[member["id"]] = dict(row["said"], got=row["got"])
    return rows


def own_title(store, gid, key, given):
    """What this computer calls one of its sessions in the group; given: the user's own name for it, or None."""
    said = (session_inbox.read(_own(store.data)) or {}).get("said") or {}
    return next((one["title"] for one in said.get("groups", {}).get(gid, ()) if one["id"] == key), _title(given or ""))


def view(store, gid, now=None):
    """For the group's window: the sessions on every computer, and what waits for the user's answer."""
    return _view(store, gid, now)[0]


def _view(store, gid, now=None):
    """(view, {(computer, the start of a message's ID)} of those whose session has not been heard of there)."""
    now = time.time() if now is None else now
    state = store.read()
    data = groups._active(state)
    messages, silent = {id[:24] for id in groups._view(state)["messages"]}, set()
    names = {m["id"]: m["name"] for m in data["members"]}
    me = data["repo"]["me"]
    own = (session_inbox.read(_own(store.data)) or {}).get("said") or {}
    rows, asks = [], []
    for device, said in [(me, dict(own, got=now)), *sorted(heard(store, state).items())]:
        away = now - said["got"] > AWAY
        waits = [ask for _, ask in asks_here(store, state)] if device == me else said["asks"]
        waits = [] if away else [ask for ask in waits if ask["group"] == gid]
        for one in said.get("groups", {}).get(gid, ()):
            if one["id"] in messages:
                silent.add((device, one["id"]))
                continue
            rows.append(dict(one, target=device + "/" + one["id"], device=device, name=names[device], local=device == me,
                             state="away" if away else "asking" if any(a["session"] == one["id"] for a in waits)
                             else one["state"]))
        for ask in waits:
            sent = session_inbox.read(os.path.join(_replies_dir(store.data), ask["id"] + ".json"))
            asks.append(dict(ask, device=device, name=names[device], local=device == me, of=of(ask),
                             title=next((r["title"] for r in rows if r["id"] == ask["session"]), ""),
                             answered=sent["do"] if sent else None))
    return dict(ok=True, sessions=rows, asks=sorted(asks, key=lambda ask: ask["at"])), silent


def conversation(store, gid):
    """What the group's window shows: its messages, the sessions, and what waits for an answer."""
    result = groups.messages(store, gid)
    if not result["ok"]:
        return result
    shown, silent = _view(store, gid)
    for message in result["messages"]:
        for to in message["to"]:
            to["silent"] = to["state"] == "started" and (to["device"], message["id"][:24]) in silent
    return result | shown


def reply(store, device, ask, shown, do, text, answers):
    """The user's answer to what a session asks, on whichever computer it is. shown: of() what the user saw."""
    row = {"ask": ask, "of": shown, "to": device, "do": do, "text": text.strip(), "answers": answers}
    _check_reply(row)
    state = store.read()
    me = groups._active(state)["repo"]["me"]
    if device == me:
        p.require(_obey(store, state, row), "这个问题已经有回答了")
        return dict(ok=True)
    there = heard(store, state).get(device, {}).get("asks", ())
    p.require(any(one["id"] == ask and of(one) == shown for one in there), "这个问题已经有回答了")
    session_inbox.write(os.path.join(_replies_dir(store.data), ask + ".json"), dict(row, at=time.time()))
    return dict(ok=True, queued=True)


def _obey(store, state, row, device=None):
    """Give an answer to the hook that waits for it. device: the other computer it came from. Whether the question still
    waited, that very one, in a group that computer is in."""
    asked, waits = next(((asked, shown) for asked, shown in asks_here(store, state)
                         if asked["id"] == row["ask"] and of(shown) == row["of"]), (None, None))
    if waits is None:
        return False
    if device is not None:
        members = state["devices"]["remote"]["groups"][waits["group"]]["members"]
        if members.get(device, {}).get("state") not in ("on", "paused"):
            return False
    if row["do"] == "allow" and not _answers(waits["questions"], row["answers"]):
        return False
    lang = i18n.current(store.data)
    message = i18n.t("remote_ask_denied_words" if row["text"] else "remote_ask_denied", lang, text=row["text"])
    return session_ask.answer(store.data, row["ask"], row["do"], message=message if row["do"] == "deny" else "",
                              answers=_in_its_words(asked, row["answers"]))


# ---- The exchange

class _Tries:
    """When to try again what does not work: later each time until it does, and as late as GitHub wants."""

    def __init__(self):
        self.count = self.until = 0

    def failed(self, now, error):
        self.count = min(6, self.count + 1)
        self.until = now + max(5 * 2 ** self.count, getattr(error, "wait", 0))


FAILURES = (OSError, ValueError, RuntimeError, KeyError, TypeError, live_wire.Moved)


class Live:
    """One computer's part. turn does what is due and says how long to wait; nothing it does starts a process."""

    def __init__(self, config, store, wire=None):
        self.config, self.store, self.wire = config, store, wire
        self.said = {}
        self.pushed = self.known = None    # what this computer said last, and as which commit
        self.next_push = self.next_look = self.pushed_at = 0
        self.looks, self.pushes = _Tries(), _Tries()
        self.heads = {}

    def turn(self, *, watched=False, now=None):
        """watched: the user has a group open. Returns (seconds to wait, whether there is something new to show)."""
        now = time.time() if now is None else now
        state = self.store.read()
        every, bound = _bound(state, every=True), _bound(state)
        together = self._others(state, bound)
        session_ask.note_folders(self.store.data, {session_inbox.folder_key(row["folder"]) for row in bound.values()}
                                 if together else ())
        out = self._out()
        if not every and not out:   # it has nothing there to take back either
            self.pushed = None
            changed = self._news(state, every, now)
            self._brief(state, now)
            return IDLE, changed
        body, talking = self._body(state, every, now)
        changed = self._show(body)
        body = dict(NOTHING, replies=body["replies"], **(dict(
            groups={gid: rows for gid, rows in body["groups"].items() if gid in bound}, asks=body["asks"])
            if together else {}))
        if every and now >= max(self.next_look, self.looks.until):
            try:
                changed = self._listen(state, every, now) or changed
                asks = body["asks"] or any(row["asks"] for row in heard(self.store, state).values())
                self.next_look = now + (SOON if watched or asks or body["replies"] else SLOW if talking else IDLE)
                self.looks.count = 0
            except FAILURES as error:
                self._failed(self.looks, now, error)
        changed = self._obey(state) or changed
        changed = self._news(state, every, now) or changed
        if self.pushed is None and body == NOTHING and not out:
            self.pushed = body
        urgent = body == NOTHING or self.pushed is not None and any(
            body[key] != self.pushed[key] for key in ("asks", "replies"))
        due = body != self.pushed or now - self.pushed_at > AGAIN and any(body["groups"].values())
        if due and now >= self.pushes.until and (urgent or now >= self.next_push):
            try:
                self._say(state, body, now)
                busy = sum(now - row["got"] < 60 for row in heard(self.store, state).values())
                self.next_push = now + PUSH * (1 + busy)
                self.pushes.count = 0
            except FAILURES as error:
                self.known = None
                self._failed(self.pushes, now, error)
        self._brief(state, now)
        return LOOK if talking or watched or body["asks"] or body["replies"] else 5, changed

    def _failed(self, tries, now, error):
        tries.failed(now, error)
        if isinstance(error, live_wire.Slow):   # it means the login, whatever is asked for
            self.looks.until = self.pushes.until = max(self.looks.until, self.pushes.until)

    def _brief(self, state, now):
        from . import remote_brief   # here only: it reads what this module writes
        remote_brief.write(self.store, state, now)

    @staticmethod
    def _others(state, bound):
        """Whether another computer is in one of these groups."""
        return any(id != state["devices"]["repo"]["me"] and member["state"] != "left"
                   for gid in bound for id, member in state["devices"]["remote"]["groups"][gid]["members"].items())

    def _out(self, value=None):
        """{"repo", "me"}: where this computer has something to be seen now, None when it has nothing there. value:
        what to note; {}, nothing. It is taken back even when this computer was closed, or taken off the list, since."""
        path = os.path.join(session_ask.remote_dir(self.store.data), "out.json")
        if value is None:
            return session_inbox.read(path)
        if value:
            session_inbox.write(path, value)
        else:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(path)

    # -- What is said here

    def _body(self, state, bound, now):
        """(what this computer has to say now, whether a session here is at work)."""
        rows, talking, seen = {}, False, set()
        recorded = session_inbox.recorded(self.store.data)
        by_folder = {}
        for gid, binding in bound.items():
            folder, share, since = binding["folder"], binding.get("share", True), binding.get("since", "")
            if folder not in by_folder:
                by_folder[folder] = [row for row in handoff.open_sessions(self.store, folder) if row["open"]]
            rows[gid] = [dict(id=message[:24], title=i18n.t("remote_silent", i18n.current(self.store.data)),
                              state="idle", at=_iso(at), said=[]) for message, at in groups.silent(state, gid, now)][:3]
            there = sorted(by_folder[folder], key=lambda row: -row["last_active"])[:SESSIONS - len(rows[gid])]
            for row in there:
                record = recorded.get(row["id"], {})
                path = record.get("transcript")
                said = self.said.get(row["id"])
                if isinstance(path, str) and (said is None or said.path != path):
                    said = self.said[row["id"]] = Said(path, folder, self.store.data)
                if said is not None:
                    said.look()
                    seen.add(row["id"])
                    talking = talking or said.state == "busy"
                rows[gid].append(dict(
                    # The name the session got by itself, and what was said first, say what it is about.
                    id=row["id"], title=_title(row["title"] or share and self._named(said, since) or row["short"]),
                    state=said.state if said else "idle",
                    at=said.rows[-1][1] if said and said.rows else _iso(row["last_active"]),
                    said=said.last(since) if said and share else []))
        self.said = {key: said for key, said in self.said.items() if key in seen}
        asks = [ask for row, ask in asks_here(self.store, state) if now - row["at"] >= QUICK]
        return dict(groups=rows, asks=asks[:40], replies=self._replies(state, now)), talking

    @staticmethod
    def _named(said, since):
        return said and (said.title or next((text for who, at, text in said.rows if who == "user" and at >= since), ""))

    def _replies(self, state, now):
        """The user's answers that the other computer has not acted on yet."""
        rows, there = [], heard(self.store, state)
        with contextlib.suppress(OSError):
            for name in sorted(os.listdir(_replies_dir(self.store.data))):
                path = os.path.join(_replies_dir(self.store.data), name)
                row = session_inbox.read(path)
                waits = row and any(ask["id"] == row["ask"] for ask in there.get(row["to"], {}).get("asks", ()))
                if waits and now - row["at"] < KEEP_REPLY:
                    rows.append({key: row[key] for key in ("ask", "of", "to", "do", "text", "answers")})
                elif not name.startswith("."):
                    os.unlink(path)
        return rows[:40]

    def _show(self, body):
        """What this computer says, for its own windows. Whether that is something new."""
        path = _own(self.store.data)
        before = (session_inbox.read(path) or {}).get("said")
        now = dict(groups=body["groups"], asks=body["asks"])
        if before == now:
            return False
        session_inbox.write(path, dict(said=now))
        return True

    # -- The exchange itself

    def _connect(self, state):
        key = state["devices"]["repo"]["key"]
        if self.wire is None or self.wire.key != key:
            self.wire = live_wire.Wire(self.config, key)
            self.heads, self.known = {}, None
        return self.wire

    def _say(self, state, body, now):
        data, out = state.get("devices", {}), self._out()
        if data.get("status") != "active":   # nobody takes this computer's word any more: only take back what it said
            wire = live_wire.Wire(self.config, out["repo"]) if self.wire is None or self.wire.key != out["repo"] else self.wire
            self._clear(wire, out["me"], wire.heads().get(out["me"]))
            self._out({})
            self.pushed, self.known = None, None
            return
        me, wire = data["repo"]["me"], self._connect(state)
        if self.known is None:   # started anew, or the last push's answer was lost
            self.known = wire.heads().get(me, live_wire.NONE)
        if not any(body.values()) and self.known in (live_wire.NONE, CLEARED):
            self._out({})
            self.pushed, self.pushed_at = body, now
            return
        if any(body.values()):
            self._out(dict(repo=data["repo"]["key"], me=me))
        path = os.path.join(session_ask.remote_dir(self.store.data), "number.json")
        number = max((session_inbox.read(path) or {}).get("n", 0) + 1, int(now * 1000))
        session_inbox.write(path, dict(n=number))
        row = p.sign(groups._seed(self.store, data), "remote-live", dict(body, **{"from": me, "at": _iso(now), "n": number}))
        self.known = wire.push(me, p.canonical(row), self.known, now)
        self.pushed, self.pushed_at = body, now
        if not any(body.values()):
            self._out({})

    def _listen(self, state, bound, now):
        """What the other computers say now. Whether it is something new."""
        members = {m["id"]: m for m in state["devices"]["members"] if m["id"] != state["devices"]["repo"]["me"]}
        wire, changed = self._connect(state), False
        heads = wire.heads()
        for device, commit in heads.items():
            if device not in members:
                if device != state["devices"]["repo"]["me"] and _fresh(self.store, state):
                    self._clear(wire, device, commit)   # of a computer that was taken off the list
                continue
            if self.heads.get(device) == commit:
                continue
            path = os.path.join(live_dir(self.store.data), device + ".json")
            before = session_inbox.read(path) or {}
            if before.get("commit") == commit:
                self.heads[device] = commit
                continue
            raw = wire.read(commit)
            self.heads[device] = commit
            try:
                p.require(raw is not None)
                row = verified(raw, device, members[device], bound.keys(), before.get("said", {}).get("n", 0))
            except (ValueError, KeyError, TypeError, RecursionError):
                continue   # not what that computer writes: nothing of it counts
            session_inbox.write(path, dict(commit=commit, got=now, said=row))
            changed = True
        return changed

    @staticmethod
    def _clear(wire, device, commit):
        if commit not in (None, CLEARED):
            with contextlib.suppress(live_wire.Moved):   # said anew meanwhile, or cleared by another computer
                wire.push(device, GONE, commit, 0)

    def _obey(self, state):
        """What the user has answered on the other computers. It waits while the list of these is not known to be right."""
        me = state.get("devices", {}).get("repo", {}).get("me")
        rows = [(device, one) for device, row in heard(self.store, state).items() for one in row["replies"]
                if one["to"] == me]
        changed = False
        for device, one in rows if rows and _fresh(self.store, state) else ():
            with contextlib.suppress(*FAILURES):   # one that cannot be given does not keep the others back
                changed = _obey(self.store, state, one, device) or changed
        return changed

    def _news(self, state, every, now):
        """The tray tells the user of what waits for their answer on another computer (remote_groups.news)."""
        asks = {}
        for row in heard(self.store, state).values():
            for ask in row["asks"] if now - row["got"] <= AWAY else ():
                if ask["group"] in every:
                    asks.setdefault(ask["id"], []).append(ask["group"])
        if asks == state.get("remote", {}).get("asks", {}):
            return False
        with self.store.edit() as live:
            groups._local(live)["asks"] = asks
        return True

    def close(self):
        """Dot Bridge quits: the sessions here are not shown as if they were watched."""
        if self._out():
            with contextlib.suppress(Exception):
                self._say(self.store.read(), NOTHING, time.time())
