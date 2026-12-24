"""What goes on now in the sessions of the remote groups' folders, on every computer of the user's: each computer says it
in one signed file of its own (live_wire), replaced as a whole whenever something changes.

    {"from", "at", "n", "groups": {<group>: [session, …]}, "asks": [ask, …], "replies": [reply, …], "sig"}

- session: one open in the folder this computer chose for the group: {"id": its key, "title", "state", "at", "said":
  [[who, at, text], …]}. said is what the user and the AI said in it, the last of it, and nothing else: no commands, no
  files, nothing they gave back; tokens and keys are masked, and so is where the folder is on this computer. A group's
  setting on a computer (share) leaves said out.
- ask: what Claude Code asks there and waits for (session_ask): {"id", "group", "session", "tool", "at", "until" ("": as
  long as it takes), "text", "cut", "questions"}.
- reply: the user's answer to the ask of another computer: {"ask", "of": the ask's digest, "to", "do", "text",
  "answers"}. It counts for that one ask, as it was shown (of), and only from a computer on the signed list.

It shows, and it answers questions: nothing said in it is ever given to an AI session. What starts work is in the
signed messages of the group (remote_groups)."""
import contextlib
import json
import os
import re
import time
from datetime import datetime, timezone

from . import (device_protocol as p, handoff, i18n, live_wire, project_archive, remote_groups as groups, session_ask,
               session_inbox)

FIELDS = {"from", "at", "n", "groups", "asks", "replies", "sig"}
SESSIONS, SAID, SAID_BYTES, TEXT, ASK_TEXT = 8, 30, 24 * 1024, 4000, 6000
STATES = ("busy", "idle")
# Seconds: between two looks at the sessions here; between two pushes that are not urgent (GitHub asks for no more than
# six a minute in one repository, so every computer that is saying something takes its turn); between two looks at what
# the others say, by whether anything there may matter this moment; until what was said is said again, to show that
# this computer is there; until one that has said nothing counts as away.
LOOK, PUSH, SOON, SLOW, IDLE, AGAIN, AWAY = 2, 10, 2, 8, 20, 240, 600
QUICK = 3            # seconds an ask is left to whoever may be sitting at the computer it is on
KEEP_REPLY = 1800
HEAD = 4 * 1024 * 1024
MASK = "[…]"


def live_dir(data):
    return os.path.join(session_ask.remote_dir(data), "live")


def _own(data):
    return os.path.join(session_ask.remote_dir(data), "own.json")


def _replies_dir(data):
    return os.path.join(session_ask.remote_dir(data), "replies")


def masked(text):
    return project_archive.SECRET.sub(MASK.encode("utf-8"), text.encode("utf-8", "replace")).decode("utf-8", "replace")


def _clean(text, limit):
    """(text to show, how many characters of it are left out)."""
    text = "".join(c for c in masked(text.replace("\r\n", "\n")) if c in "\n\t" or c.isprintable())
    return text[:limit], max(0, len(text) - limit)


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
        if kind not in ("user", "assistant") or row.get("isSidechain") or row.get("isMeta"):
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

    def last(self):
        """What goes out of it: the last ones that fit."""
        rows, size = [], 0
        for who, at, text in reversed(self.rows):
            shown, cut = _clean(text, TEXT)
            size += len(shown.encode("utf-8"))
            if size > SAID_BYTES and rows:
                break
            rows.append([who, at, shown + ("…" if cut else "")])
        return rows[::-1]


# ---- What Claude Code asks

def shown_ask(row, gid):
    """An ask as the user sees it on another computer, everything they decide about in it."""
    given, tool = row["input"], row["tool"]
    questions = []
    if tool == session_ask.CHOICE:
        for question in given.get("questions") or []:
            questions.append(dict(
                question=str(question["question"])[:TEXT], header=str(question.get("header") or "")[:80],
                multi=question.get("multiSelect") is True,
                options=[dict(label=str(option["label"])[:400], description=str(option.get("description") or "")[:TEXT])
                         for option in question.get("options") or []][:12]))
        text = ""
    elif tool == session_ask.PLAN:
        text = str(given.get("plan") or "")
    elif isinstance(given.get("command"), str):
        text = given["command"]
    else:
        path = given.get("file_path") or given.get("notebook_path")
        rest = {key: value for key, value in given.items() if key not in ("file_path", "notebook_path")}
        text = "\n".join([*([str(path)] if path else []),
                          *(f"{key}: {value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)}"
                            for key, value in rest.items())])
    text, cut = _clean(text, ASK_TEXT)
    return dict(id=row["id"], group=gid, session=row["session"], tool=tool[:120], at=_iso(row["at"]),
                until=_iso(row["until"]) if row.get("until") else "", text=text, cut=cut, questions=questions[:8])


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
    p.require(isinstance(ask, dict)
              and set(ask) == {"id", "group", "session", "tool", "at", "until", "text", "cut", "questions"})
    for key, pattern in (("id", p.ID), ("group", p.ID), ("session", session_inbox.SESSION)):
        p.require(isinstance(ask[key], str) and pattern.fullmatch(ask[key]))
    p.require(ask["group"] in gids and type(ask["cut"]) is int)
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
              and reply["do"] in ("allow", "deny") and isinstance(reply["answers"], dict))
    for key, pattern in (("ask", p.ID), ("of", p.HASH), ("to", p.ID)):
        p.require(isinstance(reply[key], str) and pattern.fullmatch(reply[key]))
    _text(reply["text"], TEXT)
    for question, said in reply["answers"].items():
        _text(question, TEXT)
        _text(said, TEXT, 1)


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

def _bound(state):
    """{group: this computer's choice} of the groups it is in and does not pause."""
    if state.get("devices", {}).get("status") != "active":
        return {}
    known = (state["devices"].get("remote") or {}).get("groups", {})
    return {gid: binding for gid in state.get("remote", {}).get("bindings", {})
            if gid in known and (binding := groups._binding(state, gid))}


def asks_here(store, state=None):
    """[(the question, the ask as shown)] of the sessions of this computer's groups."""
    folders = {}
    for gid, binding in sorted(_bound(state or store.read()).items(), reverse=True):
        folders[session_inbox.folder_key(binding["folder"])] = gid
    rows = []
    for row in session_ask.waiting(store.data):
        if row["folder_key"] in folders:
            with contextlib.suppress(KeyError, TypeError, AttributeError):
                rows.append((row, shown_ask(row, folders[row["folder_key"]])))
    return rows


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
    now = time.time() if now is None else now
    state = store.read()
    data = groups._active(state)
    names = {m["id"]: m["name"] for m in data["members"]}
    me = data["repo"]["me"]
    own = (session_inbox.read(_own(store.data)) or {}).get("said") or {}
    rows, asks = [], []
    for device, said in [(me, dict(own, got=now)), *sorted(heard(store, state).items())]:
        away = now - said["got"] > AWAY
        waits = [ask for _, ask in asks_here(store, state)] if device == me else said["asks"]
        waits = [] if away else [ask for ask in waits if ask["group"] == gid]
        for one in said.get("groups", {}).get(gid, ()):
            rows.append(dict(one, target=device + "/" + one["id"], device=device, name=names[device], local=device == me,
                             state="away" if away else "asking" if any(a["session"] == one["id"] for a in waits)
                             else one["state"]))
        for ask in waits:
            sent = session_inbox.read(os.path.join(_replies_dir(store.data), ask["id"] + ".json"))
            asks.append(dict(ask, device=device, name=names[device], local=device == me, of=of(ask),
                             title=next((r["title"] for r in rows if r["id"] == ask["session"]), ""),
                             answered=sent["do"] if sent and sent.get("of") == of(ask) else None))
    return dict(ok=True, sessions=rows, asks=sorted(asks, key=lambda ask: ask["at"]))


def conversation(store, gid):
    """What the group's window shows: its messages, the sessions, and what waits for an answer."""
    result = groups.messages(store, gid)
    return result | view(store, gid) if result["ok"] else result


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


def _obey(store, state, row):
    """Give an answer to the hook that waits for it. Whether it still waited, for that very question."""
    waits = next((shown for asked, shown in asks_here(store, state) if asked["id"] == row["ask"]), None)
    if waits is None or of(waits) != row["of"]:
        return False
    questions = {question["question"] for question in waits["questions"]}
    if row["do"] == "allow" and questions and not (row["answers"].keys() == questions):
        return False
    lang = i18n.current(store.data)
    message = i18n.t("remote_ask_denied_words" if row["text"] else "remote_ask_denied", lang, text=row["text"])
    return session_ask.answer(store.data, row["ask"], row["do"], message=message if row["do"] == "deny" else "",
                              answers=row["answers"])


# ---- The exchange

class Live:
    """One computer's part. turn does what is due and says how long to wait; nothing it does starts a process."""

    def __init__(self, config, store, wire=None):
        self.config, self.store, self.wire = config, store, wire
        self.said = {}
        self.pushed = self.known = None    # what this computer said last, and as which commit
        self.next_push = self.next_look = self.pushed_at = 0
        self.failures = 0
        self.heads = {}

    def turn(self, *, watched=False, now=None):
        """watched: the user has a group open. Returns (seconds to wait, whether there is something new to show)."""
        now = time.time() if now is None else now
        state = self.store.read()
        bound = _bound(state)
        together = self._others(state, bound)
        session_ask.note_folders(self.store.data, {session_inbox.folder_key(row["folder"]) for row in bound.values()}
                                 if together else ())
        if not bound and not self.pushed:
            self._brief(state, now)
            return IDLE, False
        together = together or not bound   # what was said is taken back on leaving the last group
        body, talking = self._body(state, bound, now)
        changed = self._show(body)
        urgent = self.pushed is not None and any(body[key] != self.pushed[key] for key in ("asks", "replies"))
        try:
            if now >= self.next_look and (bound or self.heads):
                changed = self._listen(state, bound, now) or changed
                asks = body["asks"] or any(row["asks"] for row in heard(self.store, state).values())
                self.next_look = now + (SOON if watched or asks or body["replies"] else SLOW if talking else IDLE)
            due = body != self.pushed or now - self.pushed_at > AGAIN and any(body["groups"].values())
            if due and together and (urgent or now >= self.next_push):
                self._say(state, body, now)
                busy = sum(now - row["got"] < 60 for row in heard(self.store, state).values())
                self.next_push = now + PUSH * (1 + busy)
            self.failures = 0
        except (OSError, ValueError, RuntimeError, KeyError, TypeError, live_wire.Moved):
            self.failures = min(5, self.failures + 1)
            self.next_look = self.next_push = now + 5 * 2 ** self.failures
            self.known = None
        self._brief(state, now)
        return LOOK if talking or watched or body["asks"] or body["replies"] else 5, changed

    def _brief(self, state, now):
        from . import remote_brief   # here only: it reads what this module writes
        remote_brief.write(self.store, state, now)

    @staticmethod
    def _others(state, bound):
        """Whether another computer is in one of these groups."""
        return any(id != state["devices"]["repo"]["me"] and member["state"] != "left"
                   for gid in bound for id, member in state["devices"]["remote"]["groups"][gid]["members"].items())

    # -- What is said here

    def _body(self, state, bound, now):
        """(what this computer has to say now, whether a session here is at work)."""
        rows, talking, seen = {}, False, set()
        recorded = session_inbox.recorded(self.store.data)
        by_folder = {}
        for gid, binding in bound.items():
            folder, share = binding["folder"], binding.get("share", True)
            if folder not in by_folder:
                by_folder[folder] = [row for row in handoff.open_sessions(self.store, folder) if row["open"]]
            there = sorted(by_folder[folder], key=lambda row: -row["last_active"])[:SESSIONS]
            rows[gid] = []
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
                    id=row["id"], title=_title(row["title"] or share and self._named(said) or row["short"]),
                    state=said.state if said else "idle",
                    at=said.rows[-1][1] if said and said.rows else _iso(row["last_active"]),
                    said=said.last() if said and share else []))
        self.said = {key: said for key, said in self.said.items() if key in seen}
        asks = [ask for row, ask in asks_here(self.store, state) if now - row["at"] >= QUICK]
        return dict(groups=rows, asks=asks[:40], replies=self._replies(state, now)), talking

    @staticmethod
    def _named(said):
        return said and (said.title or next((text for who, _, text in said.rows if who == "user"), ""))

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
        data = state["devices"]
        me, wire = data["repo"]["me"], self._connect(state)
        if self.known is None:   # started anew, or the last push's answer was lost
            self.known = wire.heads().get(me, live_wire.NONE)
        if self.known == live_wire.NONE and not any(body.values()):
            self.pushed, self.pushed_at = body, now
            return
        path = os.path.join(session_ask.remote_dir(self.store.data), "number.json")
        number = max((session_inbox.read(path) or {}).get("n", 0) + 1, int(now * 1000))
        session_inbox.write(path, dict(n=number))
        row = p.sign(groups._seed(self.store, data), "remote-live", dict(body, **{"from": me, "at": _iso(now), "n": number}))
        self.known = wire.push(me, p.canonical(row), self.known, now)
        self.pushed, self.pushed_at = body, now

    def _listen(self, state, bound, now):
        """What the other computers say now. Whether it is something new."""
        members = {m["id"]: m for m in state["devices"]["members"] if m["id"] != state["devices"]["repo"]["me"]}
        wire, changed = self._connect(state), False
        heads = wire.heads()
        for device, commit in heads.items():
            if device not in members or self.heads.get(device) == commit:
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
            for one in row["replies"]:
                if one["to"] == state["devices"]["repo"]["me"]:
                    _obey(self.store, state, one)
        if changed:
            self._news(state, bound)
        return changed

    def _news(self, state, bound):
        """The tray tells the user of what waits for their answer on another computer (remote_groups.news)."""
        asks = {ask["id"]: ask["group"] for row in heard(self.store, state).values() for ask in row["asks"]
                if ask["group"] in bound}
        if asks != state.get("remote", {}).get("asks", {}):
            with self.store.edit() as live:
                groups._local(live)["asks"] = asks

    def close(self):
        """Dot Bridge quits: the sessions here are not shown as if they were watched."""
        if self.pushed and any(self.pushed.values()):
            with contextlib.suppress(Exception):
                self._say(self.store.read(), dict(groups={}, asks=[], replies=[]), time.time())
