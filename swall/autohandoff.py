"""Letters that go to an AI on their own ("自动交给 AI"): off until the user turns it on for a group and ticks who is
trusted there. A low-risk letter from one of them then goes, without a click, to the Claude Code session open in the
group's working folder (swall.handoff), which tells the user what it says and waits for them. It is not marked as read,
nothing says that the user did it or has reviewed it, and no session is ever opened for it.

judge() alone decides what becomes of a letter; the scan (run), the group's card (view) and the letters' rows (held) all
ask it, or the Group it looks at. Whoever writes a letter writes its "from", and whoever commits it its author: only the
account that pushed it is checked by GitHub, so that is who has to be the sender (Pushers).

The setting is this device's alone (config.json): a group's auto_handoff {"on", "from"}, and auto_handoff_paused for all
of them. state.json keeps an entry in auto_handoffs for a waiting letter, by its key: held ("earlier": it was there
before the user turned this on, "many": more were unread than go at once; neither goes later), commit, pin, asked and
pusher (Pushers.find), why and who (what judge said last: writing it refreshes the windows), logged (the reasons that
are in the log)."""
from contextlib import ExitStack
from functools import cached_property
import json
from pathlib import Path
import re
import time
from urllib.parse import quote

from . import backends, changes, handoff, hooks, i18n, locations, session_inbox
from .analyze import cached_analysis
from .bridgeroot import bridge_root, paths
from .gitio import DEFAULT_MAX_LETTER_BYTES, Git, GitError
from .groups import group_github, group_key
from .history import checked_commit
from .parser import MEMBER_NAME, Membership, muted_here, same_except_ticks
from .send import gh_command
from .state import Store, _mutex, by_user, handed, known_keys, queued_reads, read_key

SEND = "send"        # judge: it can go now. Every other code says why not.
LIMIT = 5            # letters of a group that went on their own and still wait for the user: no more go
DAILY = 20           # and no more than these in 24 hours, whatever became of them: one its sender writes again, takes
                     # away or ticks for the user waits no longer, and would make room for the next
TRIES = 3            # a letter no session took is sent again, so many times in all (not counting what _stop took back)
ASK_SECONDS = 1800   # GitHub's log may be late, or not to be had: from the first question on, this long
ASK_TIMEOUT = 10
PAGES = 3            # of 100 pushes each
VERSIONS = 64        # commits looked at for the one that made a letter what it is: the others only ticked receipts
FILES = {b"100644", b"100755"}
# What is in a group's own way, in the order the group's card says it (Group.why); each is a property of Group.
WHY = ("no_workspace", "hooks_off", "no_analysis", "not_github", "muted", "group_alert", "no_session")
NOWHERE = ("no_workspace", "hooks_off", "no_session")   # of these, those that leave no session to send to
UNLOGGED = (SEND, "wait", "paused", *NOWHERE)   # they pass


def setting(repo):
    """A group's auto_handoff as (on, names); anything else than what is written here is off."""
    value = repo.get("auto_handoff")
    names = value.get("from") if isinstance(value, dict) else None
    if not isinstance(names, list):
        return False, []
    return value.get("on") is True, [name for name in names if isinstance(name, str)]


def enabled(repo):
    """On, and for somebody."""
    on, names = setting(repo)
    return on and bool(names)


def paused(config):
    return bool(config.get("auto_handoff_paused"))


def _current(config, config_path):
    """config (as this process read it) with the settings of this module as config.json has them now; a group no longer
    in it has none."""
    path = Path(config_path)
    if not path.is_file():
        return config
    saved = locations.read_config(path)
    rows = {group_key(repo): repo.get("auto_handoff") for repo in saved["repos"]}
    return dict(config, auto_handoff_paused=saved.get("auto_handoff_paused"),
                repos=[dict(repo, auto_handoff=rows.get(group_key(repo))) for repo in config["repos"]])


def _unread(state, items):
    """The letters that wait for the user, the oldest first: without those marked as read whose receipt has yet to go."""
    done = state.get("handled", {}).keys() | queued_reads(state)
    return sorted((item for item in items if _key(item) not in done), key=lambda item: item["filename"])


def _key(item):
    return Store.key(item["repo"], item["filename"], item["fingerprint"])


class Group:
    """One group as it is now: its setting, its letters that wait, and what of its own is in the way (WHY). Nothing is
    looked up before it is asked for, and then once. state: state.json as read; items: the queue; root: the
    installation."""

    def __init__(self, store, config, repo, state, items, root):
        self.store, self.config, self.repo, self.root = store, config, repo, root
        self.key = group_key(repo)
        self.on, self.names = setting(repo)
        self.paused = paused(config)
        self.lang = i18n.current(store.data)
        self.record = changes.scoped_record(state.get("repos", {}).get(self.key, {}), repo)
        self._waiting = [item for item in _unread(state, items) if item["repo"] == self.key]
        self.entries = dict(state.get("auto_handoffs") or {})
        self.muted = muted_here(state, self.key, repo["me"])
        self.not_github = not group_github(repo)
        self.group_alert = bool(self.record.get("pending_warnings")) or checked_commit(self.record) is None
        self._handoffs = state.get("handoffs", {})
        # Put back, unread here again, a receipt or a reply that did not get through: the user knows of them.
        self._dealt = (known_keys(state) | state.get("plans", {}).keys()
                       | {read_key(task) for task in state.get("outbox", {}).values() if isinstance(task, dict)})

    @cached_property
    def items(self):
        """Its letters that wait, the oldest first. One read at another commit that is the same letter at the one
        checked last counts as read there: a push of this device's own moves only that one on (bridgeadmin.advance_own),
        and the queue is not read again before the remote has something new."""
        sha = checked_commit(self.record)
        if sha is None or all(item.get("pinned") == sha for item in self._waiting):
            return self._waiting
        try:
            there = Git(self.repo["path"]).objects(sha, paths(bridge_root(self.repo)).inbox)
        except (GitError, OSError, ValueError):
            return self._waiting
        blobs = {name: oid for name, (mode, _, oid) in there.items() if mode in FILES}
        return [dict(item, pinned=sha) if item.get("blob_id") and blobs.get(item["filename"]) == item["blob_id"]
                else item for item in self._waiting]

    @cached_property
    def folder(self):
        return handoff.workspace_view(self.repo, self.store.data)[0]

    @property
    def no_workspace(self):
        return self.folder is None

    @cached_property
    def hooks_off(self):
        return self.folder is None or not hooks.takes_handoffs(self.root, self.folder)

    @cached_property
    def no_analysis(self):
        """No AI looks at its letters: none is chosen, or the group is read-only (groups.analysis_allowed, which also
        says no before the first review: that is group_alert here)."""
        return (bool(self.repo.get("readonly") or self.record.get("protocol_readonly"))
                or backends.selection(self.config, self.store.data)[0] == "none")

    @cached_property
    def session(self):
        """The session a letter goes to by default (handoff.open_sessions), if it is open and can be woken."""
        rows = [] if self.hooks_off else handoff.open_sessions(self.store, self.folder, group=self.key)
        return next((row for row in rows if row["default"] and row["open"] and row["can_wake"]), None)

    @property
    def no_session(self):
        return self.session is None

    def why(self):
        """The first thing in the way of any letter of the group now, or None."""
        return next((code for code in WHY if getattr(self, code)), None)

    def sends(self, key):
        """The letter's handoffs that were made on their own."""
        return [record for record in self._rows(key) if isinstance(record, dict) and not by_user(record)]

    def dealt(self, item):
        """The user has done something with it: handed it off (or tried to), put it back, answered it."""
        key = _key(item)
        return key in self._dealt or bool(item.get("handed_off")) or any(map(by_user, self._rows(key)))

    def _rows(self, key):
        rows = self._handoffs.get(key)
        return rows if isinstance(rows, list) else []

    @cached_property
    def sent(self):
        """The outcomes of the letters that went on their own (to a session, or about to) and still wait for the user,
        one for each."""
        there = ([record["outcome"] for record in self.sends(_key(item)) if handed(record)]
                 for item in self.items if not self.dealt(item))
        return [outcomes[-1] for outcomes in there if outcomes]

    @cached_property
    def room(self):
        """How many more letters may go on their own now (LIMIT, DAILY)."""
        since = time.time() - 86400
        today = sum(json.loads(key)[0] == self.key and any(
            handed(record) and not by_user(record) and (record.get("at") or 0) > since for record in self._rows(key))
            for key in self._handoffs)
        return min(LIMIT - len(self.sent), DAILY - today)


def _barred(group, item):
    """What keeps the letter from the AI whoever pushed it, or None: a warning in its group, no analysis that holds now,
    a risk. One that waits for a session already is taken back for it (_outdated)."""
    if group.group_alert:
        return "group_alert"
    report, error = cached_analysis(item, group.repo["me"], group.lang)
    if group.no_analysis or not report or error or item.get("analysis_pending"):
        return "no_analysis"
    return "risk" if report["risk_level"] != "low" or report["suspicious_instructions"] else None


def judge(group, item, find=None):
    """What becomes of a letter that waits: None, nothing on its own (the group's switch is off, its sender not ticked,
    the user has dealt with it, a session has it already or is about to, or none took it in TRIES times), or
    (code, who): SEND, or why not (now).
    who: the account that pushed it, for "pusher_other". What costs nothing is looked at first, then who pushed it
    (find: Pushers.find, which asks GitHub; without it, what is known), then the session."""
    key, parsed, me = _key(item), item.get("parsed"), group.repo["me"]
    if (not group.on or group.muted or item.get("format_error") or not isinstance(parsed, dict)
            or parsed.get("sender") not in group.names or parsed["sender"] == me or parsed.get("departed")
            or me not in (parsed.get("to") or ()) or group.dealt(item) or any(map(handed, group.sends(key)))
            or sum(record.get("code") != "withdrawn_off" for record in group.sends(key)) >= TRIES):
        return None
    entry = group.entries.get(key, {})
    if entry.get("held"):   # for good: going on after a pause does not send it either
        return entry["held"], None
    if group.paused:
        return "paused", None
    barred = _barred(group, item)
    if barred:
        return barred, None
    if group.not_github:
        return "pusher_unknown", None
    if (item.get("pinned") != checked_commit(group.record) or group.record.get("scan_incomplete")
            or group.record.get("status_pending")):
        return "wait", None   # what else came with it has yet to be checked
    if find is not None:
        find(group, item, entry)
    if "pusher" not in entry:
        return "wait", None
    pusher = entry["pusher"]
    if pusher is None:
        return "pusher_unknown", None
    if pusher.casefold() != parsed["sender"].casefold():
        return "pusher_other", pusher
    if entry.get("pin") != item["pinned"]:
        return "wait", None
    nowhere = next((code for code in NOWHERE if getattr(group, code)), None)
    if nowhere:
        return nowhere, None
    if group.room <= 0:
        return "many", None
    if "queued_for_session" in group.sent:
        return "wait", None   # one file at a time
    return SEND, None


class _Later(Exception):
    """GitHub has not said yet. asked: it was asked in this scan (else there was no time left for it)."""

    def __init__(self, asked):
        super().__init__(asked)
        self.asked = asked


class _Log:
    """What GitHub says was done to one branch (its repository's activity), the newest first, a page at a time and no
    further than a letter needs; read once in a scan, for every group of the repository on that branch."""

    def __init__(self, config, gh_runner, may, refresh, github, branch):
        self._config, self._runner, self._may, self._refresh = config, gh_runner, may, refresh
        self.ref = "refs/heads/" + branch
        self._url = f"repos/{github}/activity?ref={quote(self.ref, safe='/')}&per_page=100"
        self._next, self.rows, self._pages = self._url, [], 0   # rows: what has been read so far
        self._asked = self._failed = False

    def __iter__(self):
        at = 0
        while True:
            while at < len(self.rows):
                yield self.rows[at]
                at += 1
            if self._next is None or self._pages == PAGES:
                return
            self._more()

    def _more(self):
        if self._failed or not self._may("pushers", ASK_TIMEOUT, network=True):
            raise _Later(self._asked)
        self._refresh()
        self._asked = True
        try:
            program, run = gh_command(self._config, self._runner, timeout=ASK_TIMEOUT)
            rows, after = _page(run([program, "api", "--include", self._next]))
        except Exception as error:   # no network, no gh, not signed in, not an answer
            self._failed = True
            raise _Later(True) from error
        self._pages += 1
        self.rows += [row for row in rows if isinstance(row, dict) and row.get("ref") == self.ref]
        self._next = after and f"{self._url}&after={after}"


def _page(answer):
    """The rows of one page (gh api --include: the response's headers, an empty line, its body) and the cursor of the
    next page, or None."""
    text = answer.decode("utf-8") if isinstance(answer, bytes) else answer
    head, body = re.split(r"\r?\n\r?\n", text, maxsplit=1)
    rows = json.loads(body)
    if not isinstance(rows, list):
        raise ValueError("activity")
    link = " ".join(line.partition(":")[2] for line in head.splitlines() if line.lower().startswith("link:"))
    after = re.search(r'<[^<>]*[?&]after=([\w%.~:=+-]+)[^<>]*>; *rel="next"', link)
    return rows, after and after[1]


class Pushers:
    """Who pushed a letter, as GitHub's own log has it (_Log), each repository asked for once in a scan."""

    def __init__(self, config, gh_runner, may, refresh, now):
        self._made = lambda github, branch: _Log(config, gh_runner, may, refresh, github, branch)
        self._limit = config.get("max_letter_bytes", DEFAULT_MAX_LETTER_BYTES)
        self._logs, self._now = {}, now

    def find(self, group, item, entry):
        """Fill in entry: commit, the one that made the letter what it is now (at pin, the commit it was read at), and
        pusher, the account that pushed that one, or None when it cannot be told; no pusher yet: ask again (asked: since
        when; after ASK_SECONDS it cannot be told). Both stay as long as the letter waits, and are looked for again
        only when a later commit has made it what it is."""
        if "pusher" in entry and entry.get("pin") == item["pinned"]:
            return
        repo, asked = group.repo, True
        path = f"{paths(bridge_root(repo)).inbox}/{item['filename']}"
        try:
            git = Git(repo["path"])
            commit = self._commit(git, item, path)
            if commit != entry.get("commit"):
                for field in ("pusher", "asked"):
                    entry.pop(field, None)
            entry.update(commit=commit, pin=item["pinned"])
            if "pusher" not in entry:
                entry["pusher"] = None if commit is None else self._pusher(git, repo, item, path, commit)
                entry.pop("asked", None)
            return
        except _Later as later:
            asked = later.asked
        except (GitError, OSError, ValueError):
            pass
        if asked and self._now - entry.setdefault("asked", self._now) >= ASK_SECONDS:
            entry.update(pin=item["pinned"], pusher=None)

    def _commit(self, git, item, path):
        """The last commit of the branch (first parents) that changed the letter by more than ticks, or None."""
        rows = git.versions(item["pinned"], path, count=VERSIONS)
        now = item["blob_id"]
        if not rows or rows[0][3] is None or rows[0][3][1] != now:
            return None
        texts = git.blobs([now, *(old for _, _, modes, _, old in rows if modes[0] in FILES)],
                          max_letter_bytes=self._limit)
        for commit, _, modes, _, old in rows:
            if modes[0] not in FILES or not same_except_ticks(texts[old], texts[now]):
                return commit
        return None

    def _pusher(self, git, repo, item, path, commit):
        """The account whose push brought commit to the branch, by the newest row of the log that did; None when that does
        not say who wrote the letter there: it was no plain push (forced, a new branch, a pull request merged); commit is
        a merge, which brought in what others had committed; the letter was there already before the push (the same one,
        committed again on a line of someone's own that was then merged with the branch); or so was commit, by an older
        row read so far, and had been forced off the branch. What is left: someone who moves the branch on to commits
        of another's and pushes them (a fast-forward) counts as having sent them."""
        if len(git.text("rev-list", "--parents", "--max-count=1", commit, "--").split()) > 2:
            return None
        github, branch = group_github(repo), repo["branch"]
        log = self._logs.setdefault((github.casefold(), branch), self._made(github, branch))
        holding = git.holding(commit, item["pinned"])
        late = True
        for at, row in enumerate(log):
            before, after = row.get("before"), row.get("after")
            if after not in holding:
                continue
            late = False
            if before in holding:
                continue
            login = row["actor"].get("login") if isinstance(row.get("actor"), dict) else None
            if (row.get("activity_type") != "push" or not isinstance(login, str) or not MEMBER_NAME.fullmatch(login)
                    or not isinstance(before, str) or not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", before)):
                return None
            try:
                if not git.is_ancestor(before, after):
                    return None
            except GitError:   # a commit this clone does not have
                return None
            mode, old = git.entries(before, path).get(path, (None, None))
            if old is not None and mode.encode() in FILES:
                texts = git.blobs([old, item["blob_id"]], max_letter_bytes=self._limit)
                if same_except_ticks(texts[old], texts[item["blob_id"]]):
                    return None
            if any(older.get("before") in holding or older.get("after") in holding for older in log.rows[at + 1:]):
                return None
            return login
        if late:
            raise _Later(True)   # the push is not in the log yet
        return None              # it is older than the log goes back


def _outdated(groups):
    """The letters that went on their own, wait for a session yet (it may be at work for hours) and would not go now:
    their group has a warning, their sender has left it, or the AI has looked at them again and sees a risk."""
    return [_key(item) for group in groups for item in group.items
            if any(record.get("outcome") == "queued_for_session" for record in group.sends(_key(item)))
            and ((item.get("parsed") or {}).get("departed") or _barred(group, item))]


def run(store, config, config_path, gh_runner=None, *, may=lambda *args, **kwargs: True, refresh=lambda: None, now=None):
    """The end of a scan: take back what should not wait for a session any more (_outdated), judge every letter that
    waits, send what can go (one file for each group), and keep and log what was decided. config_path: the
    configuration's file, read again here and before each file goes. may, refresh: the scan's budget (scan._may) and
    lock."""
    now = time.time() if now is None else now
    current, root = _current(config, config_path), locations.root_of_config(config_path)
    state, items = store.snapshot()
    kept = state.get("auto_handoffs") or {}
    repos = [repo for repo in current["repos"] if enabled(repo)]
    if not repos and not kept:
        return
    groups = [Group(store, current, repo, state, items, root) for repo in repos]
    back = _outdated(groups)
    if back:
        with store.edit() as live:
            handoff.withdraw_auto(store, live, back)
        state, items = store.snapshot()
        groups = [Group(store, current, repo, state, items, root) for repo in repos]
    pushers = Pushers(config, gh_runner, may, refresh, now)
    found, ready = {}, []
    for group in groups:
        for item in group.items:
            key = _key(item)
            entry = group.entries[key] = dict(kept.get(key) or {})
            code = _keep(entry, judge(group, item, pushers.find))
            if entry:
                found[key] = entry
            if code == SEND and group.key not in ready:
                ready.append(group.key)
    if found != kept:
        with store.edit() as live:
            table = live.setdefault("auto_handoffs", {})
            # Turned on since this began: what save has just marked in it stays.
            new = ({group_key(repo) for repo in _current(config, config_path)["repos"] if enabled(repo)}
                   - {group_key(repo) for repo in repos})
            for key in kept.keys() - found.keys():
                if json.loads(key)[0] not in new and table.get(key) == kept[key]:   # not one marked meanwhile either
                    table.pop(key, None)
            for key, entry in found.items():
                held = (table.get(key) or {}).get("held")   # "earlier", by a switch turned on meanwhile (save)
                table[key] = dict(entry, **({"held": held} if held else {}))
            if not table:
                del live["auto_handoffs"]
    _log(store, kept, found)
    for key in ready:
        refresh()
        _send(store, config, config_path, root, key)


def _keep(entry, outcome):
    """What judge said of a letter, into its entry. Returns the code."""
    code, who = outcome or (None, None)
    for field in ("why", "who"):
        entry.pop(field, None)
    if code == "many":
        entry["held"] = "many"
    if code not in (None, SEND):
        entry["why"] = code
        if who is not None:
            entry["who"] = who
        if code not in UNLOGGED and code not in entry.get("logged", ()):
            entry["logged"] = [*entry.get("logged", ()), code]
    return code


def _log(store, before, after):
    """Each reason a letter did not go for, once."""
    for key, entry in after.items():
        for code in entry.get("logged", ())[len((before.get(key) or {}).get("logged", ())):]:
            group, filename, _ = json.loads(key)
            store.log_event("没有自动交给 AI", repo=group, filename=filename, reason=code)  # i18n: log


def _send(store, config, config_path, root, key):
    """The letters of a group that can go, the oldest first and up to its room, as one file to its default session. All is
    read again first: the user may have marked one as read, handed it off, or turned this off while the scan ran. The
    records are written in the same state write that finds them still to go, and the bell rings after it: whatever the
    user does next takes back what no session has taken (handoff.withdraw)."""
    def ready(state, items):
        current = _current(config, config_path)
        repo = next(repo for repo in current["repos"] if group_key(repo) == key)
        group = Group(store, current, repo, state, items, root)
        letters = [item for item in group.items if judge(group, item) == (SEND, None)]
        return group, letters[:group.room], letters[group.room:]

    with ExitStack() as held:
        try:
            held.enter_context(handoff.sending(store, wait=0))
        except TimeoutError:
            return   # the user is handing letters off this moment: the next scan looks again
        group, letters, _ = ready(*store.snapshot())
        if not letters:
            return
        lang, files = i18n.current(store.data), {}
        for item in letters:
            files[_key(item)] = handoff.handoff_note(store, item, group.repo, origin="auto")
        if len(files) == 1:
            (note, _), = files.values()
        else:
            note = handoff.write_merged_handoff(store, key, {name: path.read_text(encoding="utf-8")
                                                             for name, (path, _) in files.items()}, lang)
        delivery = None
        try:
            with store.edit() as live:
                group, letters, rest = ready(live, store.items())
                before = {name: dict(entry) for name, entry in (live.get("auto_handoffs") or {}).items()}
                if [_key(item) for item in letters] != list(files):
                    return
                session, folder = group.session, group.folder
                delivery = handoff.queue_for_session(store, folder, note, session=session["id"], lang=lang,
                                                     origin="auto", count=len(files))
                handoff.append_records(live, [(name, handoff.new_record(
                    handoff.RUNNING[0], dict(outcome="queued_for_session"), at=time.time(), workspace=folder,
                    note=handoff.note_name(store, note), token=token, mode="running", session=session["id"],
                    delivery=delivery, to=session, origin="auto")) for name, (_, token) in files.items()])
                table = live.setdefault("auto_handoffs", {})
                for item in rest:
                    _keep(table.setdefault(_key(item), {}), ("many", None))
                after = {_key(item): table[_key(item)] for item in rest}
        except BaseException:
            if delivery is not None:   # no record says so
                session_inbox.withdraw(store.data, delivery)
            raise
        session_inbox.ring(store.data, folder)
    for name in files:
        store.log("自动交给 AI", *json.loads(name)[:2])  # i18n: log
    _log(store, before, after)


def held(store, config, repo, state, items, root):
    """{key: {"code", "who"}} for the letters' rows: why each letter of the group that could go on its own has not
    ("wait": it goes with the next scan). Nothing is asked for."""
    if not enabled(repo):
        return {}
    group = Group(store, config, repo, state, items, root)
    found = {_key(item): judge(group, item) for item in group.items}
    return {key: dict(code="wait" if outcome[0] == SEND else outcome[0], who=outcome[1])
            for key, outcome in found.items() if outcome is not None}


def _members(repo, record):
    """Who can be ticked: the members now (the roster as last checked), without the user."""
    sha = checked_commit(record)
    if sha is None:
        return []
    members = Membership(Git(repo["path"]).contracts(sha, bridge_root(repo)).decode("utf-8"))
    return [name for name in members.names if name in members.active and name.casefold() != repo["me"].casefold()]


def view(store, config, repo, config_path):
    """The group's card: the switch, who is ticked, and whether a letter could go now (why: the first of WHY)."""
    state, items = store.snapshot()
    group = Group(store, config, repo, state, items, locations.root_of_config(config_path))
    why = group.why()
    return dict(ok=True, group=group.key, on=group.on, paused=group.paused, ready=why is None, why=why,
                members=[dict(name=name, trusted=name in group.names) for name in _members(repo, group.record)])


def save(config_path, store, repo, on, names):
    """Turn a group's switch on or off, for names (all who are ticked). What waits this moment from somebody who counts
    from now on stays for the user ("earlier"): only what comes later goes. What went from somebody who no longer counts
    is taken back (_stop). Under the state's lock alone, which every writer of config.json holds from reading it to
    writing it: a scan under way does not refuse it, and _send reads the setting under it."""
    from .groupadmin import _find, _publish, _read_config
    if (type(on) is not bool or not isinstance(names, list) or not all(isinstance(name, str) for name in names)
            or len(set(names)) != len(names)):
        raise ValueError(i18n.t("arg_invalid", i18n.current(store.data)))
    members = _members(repo, store.read()["repos"].get(group_key(repo), {}))
    if on and set(names) - set(members):   # turning it off is never refused
        raise i18n.coded(ValueError(i18n.t("auto_handoff_members", i18n.current(store.data))), "stale")
    with _mutex(store.guard):
        config = _read_config(config_path)
        row = _find(config, group_key(repo))
        if row is None:
            raise ValueError("群组未添加")
        before = set(setting(row)[1]) if enabled(row) else set()
        saved = row.get("auto_handoff")
        row["auto_handoff"] = dict(saved if isinstance(saved, dict) else {}, on=on,
                                   **{"from": [name for name in members if name in names]})
        state = store._load()
        table = state.setdefault("auto_handoffs", {})
        new = set(names) - before if on else set()
        for item in _unread(state, store.items()):
            if item["repo"] == group_key(repo) and (item.get("parsed") or {}).get("sender") in new:
                table.setdefault(_key(item), {})["held"] = "earlier"
        if not table:
            del state["auto_handoffs"]
        _stop(store, state, config)
        _publish(store, {store.path: state, config_path: config}, ())


def _stop(store, state, config):
    """Take back, in state, what still waits for a session although nothing would go now by config: the switch is off,
    its sender not ticked, or all of it paused. What a session has taken stays taken. Returns whether anything
    changed."""
    trusted = {} if paused(config) else {group_key(repo): setting(repo)[1] for repo in config["repos"] if enabled(repo)}
    return handoff.withdraw_auto(store, state, [
        _key(item) for item in store.items()
        if (item.get("parsed") or {}).get("sender") not in trusted.get(item["repo"], ())])


def pause(config_path, store, on):
    """Stop all of it for a while (what no session has taken yet is taken back: _stop), or go on: what came meanwhile
    then goes. The state's lock alone, as in save."""
    from .groupadmin import _publish, _read_config
    with _mutex(store.guard):
        config = _read_config(config_path)
        if on:
            config["auto_handoff_paused"] = True
        else:
            config.pop("auto_handoff_paused", None)
        state = store._load()
        changed = {store.path: state} if _stop(store, state, config) else {}
        _publish(store, {**changed, config_path: config}, ())
