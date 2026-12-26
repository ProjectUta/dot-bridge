"""Letters that go to an AI on their own (swall.autohandoff): each thing that keeps one back, who pushed it by GitHub's
log (a stand-in here: nothing is asked of the network), the limit, what was there before, going again, and what the
session is told. The sessions' processes are real, no Claude Code is started. Fictional groups and members only."""
import json
from pathlib import Path
import time
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from swall import (autohandoff, bridgeadmin, groupadmin, handoff, hooks, i18n, outbox, scan as scanning, send,
                   session_inbox, webui)
from swall.analyze import SCHEMA_VERSION
from swall.gitio import Git, GitError
from swall.parser import parse_letter
from swall.state import handed_keys, quiet_keys, read_json, write_json
from tests import test_session_wake as base
from tests.helpers.backend import confirm_backend
from tests.test_analyze import VALID
from tests.test_outbox import A, B, GROUP, INBOX, ROSTER

SESSION = "open-session"
CLICKED = ("用户刚在", "点了“转到”", "用户审过", "用户已审", "just handed", "has reviewed", "引き継いだところ")
SIDE = ".bridge/groups/lemons"
FAR = "e" * 40


def name(number):
    return f"20261211-{1000 + number}-plums.md"


class GitHubLog:
    """What gh answers about a repository's activity: rows, the newest first, size to a page."""

    def __init__(self):
        self.rows, self.asked, self.size, self.fail = [], [], 100, False

    def add(self, before, after, login, kind="push", ref="refs/heads/main"):
        self.rows.insert(0, dict(before=before, after=after, ref=ref, activity_type=kind, actor=dict(login=login),
                                 timestamp="2026-12-11T10:00:00Z"))

    def __call__(self, args):
        if args[1:2] != ["api"] or "/activity?" not in args[-1]:
            raise RuntimeError("HTTP 404")   # the scan's other questions
        self.asked.append(args[-1])
        if self.fail:
            raise RuntimeError("offline")
        query = parse_qs(urlsplit(args[-1]).query)
        at = int(query.get("after", ["c0"])[0][1:])
        head = "HTTP/2.0 200 OK\r\nContent-Type: application/json; charset=utf-8\r\n"
        if at + self.size < len(self.rows):
            url = f"https://api.github.com/repositories/1/activity?per_page=100&after=c{at + self.size}"
            head += f'Link: <{url}>; rel="next", <{url}>; rel="last"\r\n'
        return f"{head}\r\n{json.dumps(self.rows[at:at + self.size])}"


class _Auto(base._Open):
    """The group's switch on for Fern, a session open in its working folder, an AI that analyses letters. Letter A waits
    without an analysis (it was there before); every other one is pushed by a test."""

    def setUp(self):
        super().setUp()
        confirm_backend(self.config, self.data)
        self.log = GitHubLog()
        self.path = self.api._group_config_path()
        self.repo["auto_handoff"] = {"on": True, "from": ["Fern"]}
        self.config.update(analysis_timeout_sec=5, max_analyses_per_scan=9)   # one that can be read again
        self.session(SESSION)

    def push(self, number, *, login="Fern", kind="push", sender="Fern", to="Wren", body="Fruit", ticks="", root=INBOX,
             log=True):
        """One letter written (or written again) and pushed; login: the account GitHub names."""
        before = self.head()
        self.write(number, sender=sender, to=to, body=body, ticks=ticks, root=root)
        self.commit()
        if log:
            self.log.add(before, self.head(), login, kind)
        return name(number)

    def write(self, number, *, sender="Fern", to="Wren", body="Fruit", ticks="", root=INBOX):
        path = self.peer.repo / root / name(number)
        path.parent.mkdir(parents=True, exist_ok=True)
        receipts = "".join(f"- [{'x' if who in ticks else ' '}] {who}\n" for who in to.split(", "))
        path.write_bytes(f"---\nfrom: {sender}\nto: {to}\ntype: 请求\n---\n{body}\n## 已读确认\n{receipts}".encode())

    def head(self):
        return self.peer.text("rev-parse", "HEAD")

    def commit(self, *, push=True):
        self.peer.run("add", "--all")
        self.peer.run("commit", "-m", "letters")
        if push:
            self.peer.run("push", "origin", "main")

    def file(self, number):
        """The handoff file the letter went with last."""
        return (handoff.handoff_dir(self.data) / self.records(name(number))[-1]["note"]).read_text("utf-8")

    def arrive(self, *numbers, repo=None, **fields):
        """A scan has checked what the remote has, and put these letters (all read at that commit) in the queue."""
        repo = repo or self.repo
        tip = self.follow()
        for number in numbers:
            item = send.inbox_read_item(self.config, repo, tip, name(number), state=None)
            raw = self.reader.blob(tip, f"{autohandoff.paths(autohandoff.bridge_root(repo)).inbox}/{name(number)}")
            letter = parse_letter(name(number), raw.decode(), {"Fern", "Wren", "Moss"})
            self.store.put(dict(item, raw=raw.decode(), analysis=VALID, analysis_version=SCHEMA_VERSION,
                                analysis_language="zh", parsed=dict(sender=letter.sender, to=list(letter.to))) | fields)
        return tip

    def auto(self, config=None, **kwargs):
        autohandoff.run(self.store, config or self.config, self.path, self.log, **kwargs)

    def why(self, number):
        """What the letter's row says: None, or its code (with whose account)."""
        held = self.message(name(number))["auto_held"]
        return held and (held["code"], held["who"])

    def sent(self, number):
        return [r["outcome"] for r in self.records(name(number)) if r.get("origin") == "auto"]

    def waiting(self):
        return self.files(session_inbox.inbox_dir)

    def take(self):
        said = self.prompt(SESSION)
        handoff.settle_sessions(self.store, self.config)
        return said

    def logged(self):
        rows = [json.loads(line) for path in sorted((self.data / "logs").glob("*.log"))
                for line in path.read_text("utf-8").splitlines()]
        return [(r["filename"], r.get("reason")) for r in rows if "自动交给 AI" in r["event"]]


class SendTests(_Auto):
    def test_it_goes_to_the_open_session_and_stays_unread(self):
        self.push(1)
        self.arrive(1)
        self.assertEqual(self.why(1), ("wait", None))
        self.auto()
        record, = self.records(name(1))
        self.assertEqual((record["origin"], record["mode"], record["outcome"], record["session"]),
                         ("auto", "running", "queued_for_session", base.key(SESSION)))
        note = (handoff.handoff_dir(self.data) / record["note"]).resolve()
        text = note.read_text("utf-8")
        code, _, waked = self.wakes(SESSION)
        self.assertEqual((code, waked.strip()), (session_inbox.RUNG, handoff.t("handoff_wake_auto", "zh")))
        said = self.take()
        self.assertEqual(said, handoff.t("handoff_inbox_auto", "zh", path=note) + "\n")
        self.assertEqual(text.split("\n\n")[0], handoff.t("handoff_auto_notice", "zh"))
        for word in CLICKED:
            for told in (said, waked, text):
                self.assertNotIn(word, told)
        # Taken: that is all. Not read, no receipt, no notice, no reminder, still a letter to review.
        state, key = self.store.read(), self.keys(1)[0]
        self.assertEqual(self.sent(1), ["claimed"])
        self.assertEqual((state["handled"], state["outbox"], self.handoff_notices()), ({}, {}, []))
        message = self.message(name(1))
        self.assertEqual((message["pending"], message["unread"], message["auto_held"]), (True, True, None))
        self.assertEqual([h["origin"] for h in message["handoffs"]], ["auto"])
        self.assertEqual((key in handed_keys(state), key in quiet_keys(state)), (False, False))
        with self.store.edit() as live:
            live["handoffs"][key][0].update(at=time.time() - 90000, claimed_at=time.time() - 90000)
        handoff.remind(self.store, self.config["repos"])
        self.assertEqual(self.handoff_notices(), [])
        # Once is all, whatever becomes of the session.
        base.run(self.data, self.work, "session-end", SESSION)
        self.session("another-session")
        self.auto()
        self.assertEqual((self.sent(1), self.waiting()), (["claimed"], []))
        self.assertEqual(self.logged(), [(A, "no_analysis"), (name(1), None)])

    def keys(self, *numbers):
        names = [name(number) for number in numbers]
        return [self.store.item_key(item) for item in self.store.pending() if item["filename"] in names]

    def test_a_click_says_that_the_user_clicked(self):
        """The positive control of the wording: what a click sends has the words an automatic one must not."""
        self.push(1)
        self.arrive(1)
        result = self.api.handoff_confirm(self.preview(name(1))["token"], "claude-cli", "running", base.key(SESSION))
        self.assertTrue(result["ok"], result)
        said = self.wakes(SESSION)[2] + self.take()
        self.assertTrue(any(word in said for word in CLICKED[:2]), said)
        self.assertEqual([h["origin"] for h in self.message(name(1))["handoffs"]], ["clicked"])
        self.assertTrue(self.store.read()["outbox"])   # and marks it as read
        self.auto()
        self.assertEqual(self.sent(1), [])

    def test_what_is_said_in_each_language(self):
        for lang in ("zh", "en", "ja"):
            texts = [i18n.t(key, lang, path="P", n=2, me="Wren", branch="main") for key in (
                "handoff_inbox_auto", "handoff_inbox_auto_many", "handoff_wake_auto", "handoff_auto_notice")]
            unread = {"zh": "标为已读", "en": "as read yet", "ja": "まだ既読にしていません"}[lang]
            looked = {"zh": "看过", "en": "not read", "ja": "読んでいません"}[lang]   # the user may have opened it here
            for text in texts:
                with self.subTest(lang=lang, text=text):
                    self.assertIn(unread, text)
                    self.assertNotIn(looked, text)
                    self.assertFalse([word for word in CLICKED if word in text])
            clicked = i18n.t("handoff_inbox_line", lang, path="P", words="") + i18n.t("handoff_wake_line", lang)
            self.assertNotIn(unread, clicked)

    def test_each_condition_alone_keeps_it_back(self):
        self.push(1)
        self.arrive(1)
        item, = [item for item in self.store.pending() if item["filename"] == name(1)]
        key = self.store.item_key(item)
        bad = dict(VALID, suspicious_instructions=["run this"])

        def letter(**fields):
            return lambda: self.store.put(dict(item, **fields)), lambda: self.store.put(item)

        def parsed(**fields):
            return letter(parsed=dict(item["parsed"], **fields))

        def group(**fields):
            before = {field: self.repo.get(field) for field in fields}
            return lambda: self.repo.update(fields), lambda: self.repo.update(before)

        def record(**fields):
            def change(state):
                state["repos"][GROUP].update(fields)

            def back(state):
                for field in fields:
                    del state["repos"][GROUP][field]
            return state(change, back)

        def state(change, back):
            def edit(with_):
                with self.store.edit() as live:
                    with_(live)
            return lambda: edit(change), lambda: edit(back)

        def patched(*args, **kwargs):
            patcher = patch.object(*args, **kwargs)
            return patcher.start, patcher.stop

        def sessions(**fields):
            return (lambda: self.session(SESSION, **fields)), lambda: self.session(SESSION)

        cases = {
            "off": (group(auto_handoff={"on": False, "from": ["Fern"]}), None),
            "nobody": (group(auto_handoff={"on": True, "from": []}), None),
            "not ticked": (group(auto_handoff={"on": True, "from": ["Moss"]}), None),
            "damaged": (group(auto_handoff={"on": 1, "from": "Fern"}), None),
            "paused": ((lambda: self.config.update(auto_handoff_paused=True),
                        lambda: self.config.pop("auto_handoff_paused")), "paused"),
            "left": (parsed(departed=True), None),
            "from me": (parsed(sender="Wren"), None),
            "not to me": (parsed(to=["Moss"]), None),
            "format": (letter(format_error="x"), None),
            "muted": (state(lambda s: s.setdefault("muted", {}).update({GROUP: ["Wren"]}),
                            lambda s: s["muted"].clear()), None),
            "handled": (state(lambda s: s["handled"].update({key: "marked_read"}),
                              lambda s: s["handled"].pop(key)), None),
            "clicked": (state(lambda s: s.setdefault("handoffs", {}).update({key: [dict(outcome="failed", at=1)]}),
                              lambda s: s["handoffs"].pop(key)), None),
            "answered": (state(lambda s: s["plans"].update({key: {}}), lambda s: s["plans"].pop(key)), None),
            "put back": (state(lambda s: s.setdefault("known", {}).update({key: time.time()}),
                               lambda s: s["known"].pop(key, None)), None),
            "warning": (record(pending_warnings=["tool.cmd"]), "group_alert"),
            "status warning": (record(pending_warnings=[".bridge/status/Fern.md"]), "group_alert"),
            "no analysis": (letter(analysis=None), "no_analysis"),
            "analysis failed": (letter(analysis_error="timeout"), "no_analysis"),
            "another version's": (letter(analysis_version=SCHEMA_VERSION - 1), "no_analysis"),
            "to analyse": (letter(analysis_pending=True), "no_analysis"),
            "no AI": ((lambda: webui.backends.save_selection(self.config, self.data, "none"),
                       lambda: confirm_backend(self.config, self.data)), "no_analysis"),
            "medium": (letter(analysis=dict(VALID, risk_level="medium")), "risk"),
            "high": (letter(analysis=dict(VALID, risk_level="high")), "risk"),
            "instructions": (letter(analysis=bad), "risk"),
            "not GitHub": (patched(autohandoff, "group_github", return_value=""), "pusher_unknown"),
            "not checked": (record(scan_incomplete=True), "wait"),
            "a status file to check": (record(status_pending=True), "wait"),
            "no folder": (patched(handoff, "workspace_view", return_value=(None, "missing")), "no_workspace"),
            "hooks off": (patched(hooks, "takes_handoffs", return_value=False), "hooks_off"),
            "cannot be woken": (sessions(can_wake=False), "no_session"),
            "maybe closed": (sessions(pid=None), "no_session"),
            "closed": (sessions(pid=self.gone), "no_session"),
        }
        for case, ((change, back), code) in cases.items():
            with self.subTest(case=case):
                change()
                try:
                    self.auto()
                    entry = (self.store.read().get("auto_handoffs") or {}).get(key, {})
                    self.assertEqual((self.sent(1), self.waiting(), entry.get("why")), ([], [], code))
                finally:
                    back()
                self.assertFalse(entry.get("held"))
        self.auto()   # the positive control of all of those
        self.assertEqual((self.sent(1), len(self.waiting())), (["queued_for_session"], 1))
        reasons = [reason for file, reason in self.logged() if file == name(1)]
        self.assertEqual(reasons, ["group_alert", "no_analysis", "risk", "pusher_unknown", None])   # each once

    def test_what_was_waiting_when_it_was_turned_on_stays(self):
        del self.repo["auto_handoff"]
        write_json(self.path, dict(self.config, repos=[dict(self.repo, note="kept")], other=[1]))
        self.push(1)
        self.push(2, sender="Moss", login="Moss")
        self.arrive(1, 2)
        api = webui.Api(self.config, self.store)
        self.assertEqual(api.client_auto_handoff(GROUP), dict(
            ok=True, group=GROUP, on=False, paused=False, ready=True, why=None,
            members=[dict(name="Fern", trusted=False), dict(name="Moss", trusted=False)]))
        self.assertTrue(api.client_set_auto_handoff(GROUP, True, [])["ok"])
        self.assertEqual((api.drawer_data()["groups"][0]["auto_handoff"], api.client_preferences()["auto_handoff_used"]),
                         (False, False))   # for nobody: off
        shown = api.client_set_auto_handoff(GROUP, True, ["Fern"])
        self.assertEqual((shown["on"], shown["members"][0]), (True, dict(name="Fern", trusted=True)))
        self.assertEqual((api.drawer_data()["groups"][0]["auto_handoff"], api.client_preferences()["auto_handoff_used"]),
                         (True, True))
        saved = read_json(self.path)
        self.assertEqual((saved["repos"][0]["note"], saved["other"], saved["repos"][0]["auto_handoff"]),
                         ("kept", [1], {"on": True, "from": ["Fern"]}))
        self.auto(api._config)
        self.assertEqual((self.sent(1), self.sent(2)), ([], []))
        self.push(3)
        self.arrive(1, 2, 3)
        self.auto(api._config)
        self.api = api
        self.assertEqual((self.why(1), self.why(2), self.sent(3)), (("earlier", None), None, ["queued_for_session"]))
        self.take()
        # Moss ticked now: his letter was there before that, Fern's new one was not there before hers.
        self.push(4)
        self.arrive(1, 2, 3, 4)
        api.client_set_auto_handoff(GROUP, True, ["Moss", "Fern"])
        self.auto(api._config)
        self.assertEqual((self.why(2), self.sent(4)), (("earlier", None), ["queued_for_session"]))
        self.take()
        # Off and on again: what came in between stays too.
        self.push(5)
        self.arrive(1, 2, 3, 4, 5)
        api.client_set_auto_handoff(GROUP, False, ["Moss", "Fern"])
        self.assertEqual(self.why(5), None)
        api.client_set_auto_handoff(GROUP, True, ["Moss", "Fern"])
        self.auto(api._config)
        self.assertEqual((self.why(5), self.sent(5)), (("earlier", None), []))

    def test_off_and_on_again_while_a_scan_ends(self):
        write_json(self.path, self.config)
        api = self.api = webui.Api(self.config, self.store)
        self.push(1)
        self.arrive(1)
        for on in (False, True):   # marked "earlier"
            api.client_set_auto_handoff(GROUP, on, ["Fern"])
        api.client_set_auto_handoff(GROUP, False, ["Fern"])
        real = self.store.edit

        def edit():
            if not read_json(self.path)["repos"][0]["auto_handoff"]["on"]:   # just before the scan writes
                api.client_set_auto_handoff(GROUP, True, ["Fern"])
            return real()

        with patch.object(self.store, "edit", edit):
            self.auto()
        self.auto()
        self.assertEqual((self.sent(1), self.why(1)), ([], ("earlier", None)))
        api.client_set_auto_handoff(GROUP, False, ["Fern"])   # the positive control: off, the marks do go
        self.auto()
        self.assertNotIn("auto_handoffs", self.store.read())

    def test_ticked_again_while_a_scan_ends(self):
        self.repo["auto_handoff"] = {"on": True, "from": ["Fern", "Moss"]}
        write_json(self.path, self.config)
        api = self.api = webui.Api(self.config, self.store)
        base.run(self.data, self.work, "session-end", SESSION)
        self.push(2, sender="Moss", login="Moss")
        self.arrive(2)
        self.auto()   # who pushed that one is known
        self.push(1, sender="Moss", login="Moss")
        self.arrive(1, 2)
        api.client_set_preferences({"auto_handoff_paused": True})
        self.auto()   # of this one nothing is but the reason
        entries = {json.loads(key)[1]: entry for key, entry in self.store.read()["auto_handoffs"].items()}
        self.assertEqual((entries[name(1)], entries[name(2)]["pusher"]), ({"why": "paused"}, "Moss"))
        api.client_set_preferences({"auto_handoff_paused": False})
        self.session(SESSION)
        api.client_set_auto_handoff(GROUP, True, ["Fern"])
        real, done = self.store.edit, []

        def edit():
            if not done:   # just before the scan writes
                done.append(api.client_set_auto_handoff(GROUP, True, ["Fern", "Moss"])["ok"])
            return real()

        with patch.object(self.store, "edit", edit):
            self.auto()
        self.auto()
        self.assertEqual((done, self.sent(1), self.sent(2)), ([True], [], []))
        self.assertEqual((self.why(1), self.why(2)), (("earlier", None),) * 2)
        with self.store.edit() as state:   # the positive control: those marks alone kept them back
            for entry in state["auto_handoffs"].values():
                entry.pop("held", None)
        self.auto()
        self.assertEqual((self.sent(1), self.sent(2)), (["queued_for_session"],) * 2)

    def test_after_a_push_of_this_devices_own(self):
        """It moves the checked commit on and leaves the queue as it was read: the same letter there still goes."""
        self.push(1)
        self.push(2)
        tip = self.arrive(1, 2)
        base.run(self.data, self.work, "session-end", SESSION)
        self.auto()
        self.assertEqual((self.why(1), self.why(2)), (("no_session", None),) * 2)
        self.session(SESSION)
        (self.peer.repo / "notes.txt").write_text("mine\n", "utf-8")
        self.write(2, body="Pears")   # the control: not the letter that was read
        self.commit()
        self.reader.fetch("main")
        with self.store.edit() as state:
            state["repos"][GROUP].update(last_sha=tip, checked_sha=tip, pending_warnings=[])
        self.assertTrue(bridgeadmin.advance_own(self.store, self.repo, tip, self.head()))
        self.auto()
        self.assertEqual((self.sent(1), self.sent(2)), (["queued_for_session"], []))
        entry, = [e for key, e in self.store.read()["auto_handoffs"].items() if json.loads(key)[1] == name(2)]
        self.assertEqual(entry["why"], "wait")   # until a scan has read the queue again
        self.assertIn(self.head(), self.file(1))   # its file names the commit it was found at

    def test_at_most_five_wait_for_the_user(self):
        numbers = range(1, 8)
        for number in reversed(numbers):   # by when they were written, not when they came
            self.push(number)
        self.arrive(*reversed(numbers))
        self.auto()
        self.assertEqual([bool(self.sent(n)) for n in numbers], [True] * 5 + [False] * 2)
        self.assertEqual([self.why(6), self.why(7)], [("many", None)] * 2)
        self.assertEqual(len(self.waiting()), 1)
        note, = {r["note"] for n in numbers for r in self.records(name(n))}
        said = self.take()
        self.assertEqual(said, handoff.t("handoff_inbox_auto_many", "zh", n=5, path=(
            handoff.handoff_dir(self.data) / note).resolve()) + "\n")
        text = self.file(1)
        self.assertTrue(text.startswith("\n\n".join(
            handoff.t(key, "zh", count=5) for key in ("handoff_auto_notice", "batch_handoff_header_auto"))), text[:300])
        self.assertNotIn("请逐封处理", text)
        self.assertIn("请逐封处理", handoff.t("batch_handoff_header", "zh", count=5))   # what a click's says
        self.assertEqual([name(n) in text for n in numbers], [True] * 5 + [False] * 2)
        self.push(8)
        self.arrive(*numbers, 8)
        self.auto()
        self.assertEqual(self.why(8), ("many", None))
        for number in range(1, 6):
            self.assertTrue(self.api.client_mark_read(GROUP, name(number))["queued"])
        self.push(9)
        self.arrive(6, 7, 8, 9)
        self.auto()   # there is room again: not for those that were too many, only for what came later
        self.assertEqual([self.sent(n) for n in (6, 7, 8, 9)], [[], [], [], ["queued_for_session"]])

    def test_no_more_than_so_many_in_a_day_whatever_became_of_them(self):
        """Its sender writes a letter again: another letter, and the one before waits no longer."""
        with patch.object(autohandoff, "DAILY", 3):
            for number in range(3):
                self.push(1, body=f"Fruit {number}")
                self.arrive(1)
                self.auto()
                self.assertEqual(self.sent(1)[-1:], ["queued_for_session"], number)
                self.assertTrue(self.take())
            self.push(1, body="Fruit 3")
            self.arrive(1)
            with patch.object(autohandoff, "DAILY", 4):   # the control: it is the count that keeps it
                group = autohandoff.Group(self.store, self.config, self.repo, *self.store.snapshot(), self.path.parent)
                self.assertEqual(group.room, 1)
            self.auto()
            self.assertEqual((self.sent(1), self.why(1)), (["claimed"] * 3, ("many", None)))
            with self.store.edit() as state:   # a day on
                for rows in state["handoffs"].values():
                    for row in rows:
                        row["at"] -= 86400
            self.push(2)
            self.arrive(1, 2)
            self.auto()
            self.assertEqual((self.sent(1), self.sent(2)), (["claimed"] * 3, ["queued_for_session"]))

    def test_what_would_not_go_any_more_is_taken_back_while_it_waits(self):
        def warned(state):
            state["repos"][GROUP]["pending_warnings"] = ["tool.cmd"]

        risky = dict(VALID, risk_level="high")
        for case, change, left in (("nothing", None, [1, 2]), ("warning", warned, []),
                                   ("risk", dict(analysis=risky), [2]), ("gone", "departed", [2])):
            with self.subTest(case=case):
                self.setUp()
                self.push(1)
                self.push(2)
                self.arrive(1, 2)
                self.auto()
                before = self.waiting()
                self.assertEqual((self.sent(1), self.sent(2), len(before)), (["queued_for_session"],) * 2 + (1,))
                if callable(change):
                    with self.store.edit() as state:
                        change(state)
                elif change:
                    item, = (i for i in self.store.pending() if i["filename"] == name(1))
                    self.store.put(item | (change if isinstance(change, dict) else
                                           dict(parsed=dict(item["parsed"], departed=True))))
                self.auto()
                self.assertEqual([self.sent(n)[-1] == "queued_for_session" for n in (1, 2)], [n in left for n in (1, 2)])
                self.assertEqual((self.waiting() == before, len(self.waiting())), (case == "nothing", bool(left)))
                self.assertEqual((bool(self.take()), self.handoff_notices()), (bool(left), []))

    def test_one_file_at_a_time(self):
        self.push(1)
        self.arrive(1)
        self.auto()
        self.push(2)
        self.arrive(1, 2)
        self.auto()
        self.assertEqual((self.sent(2), self.why(2), len(self.waiting())), ([], ("wait", None), 1))
        self.take()
        self.auto()
        self.assertEqual((self.sent(1), self.sent(2)), (["claimed"], ["queued_for_session"]))

    def test_it_goes_again_when_the_session_closed_three_times_in_all(self):
        self.push(1)
        self.arrive(1)
        for number in range(1, 4):
            self.auto()
            self.assertEqual(self.sent(1), ["unclaimed"] * (number - 1) + ["queued_for_session"])
            base.run(self.data, self.work, "session-end", SESSION)
            self.assertTrue(handoff.settle_sessions(self.store, self.config, config_path=self.path))
            self.assertEqual((self.sent(1)[-1], self.waiting()), ("unclaimed", []))
            self.auto()   # nobody is there
            self.assertEqual((len(self.sent(1)), self.why(1)), (number, ("no_session", None) if number < 3 else None))
            self.session(SESSION)
        self.auto()
        self.assertEqual((self.sent(1), self.why(1)), (["unclaimed"] * 3, None))   # never again: not "once one is open"
        self.assertEqual(self.handoff_notices(), [])
        self.assertNotIn(self.store.item_key(self.store.pending()[-1]), quiet_keys(self.store.read()))

    def test_one_of_a_file_read_the_others_still_go(self):
        for number in (1, 2, 3):
            self.push(number)
        self.arrive(1, 2, 3)
        self.auto()
        self.assertTrue(self.api.client_mark_read(GROUP, name(1))["queued"])
        handoff.settle_sessions(self.store, self.config, config_path=self.path)
        self.assertEqual((self.sent(1), self.sent(2), self.sent(3)),
                         (["unclaimed"],) * 3)
        self.assertEqual((self.waiting(), self.why(2)), ([], ("wait", None)))
        self.auto()   # looked at again before they go
        self.assertEqual((self.sent(1), self.sent(2)), (["unclaimed"], ["unclaimed", "queued_for_session"]))
        said = self.prompt(SESSION)
        self.assertTrue(said.startswith("[Dot Bridge] 自动送来 2 封群友的信"), said)
        self.assertEqual(self.handoff_notices(), [])


class RaceTests(_Auto):
    """The user does something of their own at the same time: only one of the two gets through."""

    def setUp(self):
        super().setUp()
        self.push(1)
        self.arrive(1)

    def click(self):
        result = self.api.handoff_confirm(self.preview(name(1))["token"], "claude-cli", "running", base.key(SESSION))
        self.assertTrue(result["ok"], result)
        return result

    def test_while_the_user_hands_letters_off_nothing_goes(self):
        with handoff.sending(self.store):
            self.auto()
        self.assertEqual((self.sent(1), self.waiting()), ([], []))
        self.auto()
        self.assertEqual(self.sent(1), ["queued_for_session"])

    def test_what_the_user_does_while_the_file_is_written(self):
        write_json(self.path, self.config)
        real, key = handoff.handoff_note, self.store.item_key(self.store.pending()[-1])

        def off():
            write_json(self.path, dict(self.config, repos=[dict(self.repo, auto_handoff={"on": False, "from": ["Fern"]})]))

        def paused():
            write_json(self.path, dict(self.config, auto_handoff_paused=True))

        def read():
            self.assertTrue(self.api.client_mark_read(GROUP, name(1))["queued"])

        for does in (off, paused, read):
            def note(*args, **kwargs):
                path = real(*args, **kwargs)
                does()
                return path

            with self.subTest(does=does.__name__), patch.object(handoff, "handoff_note", note):
                self.auto()
            self.assertEqual((self.sent(1), self.waiting()), ([], []))
            write_json(self.path, self.config)
        with self.store.edit() as state:   # the positive control: not read after all
            state["outbox"].clear()
            state.get("known", {}).pop(key, None)
        self.auto()
        self.assertEqual((self.sent(1), len(self.waiting())), (["queued_for_session"], 1))

    def test_a_click_takes_back_what_has_not_been_taken(self):
        self.auto()
        self.click()
        self.assertEqual(self.sent(1), ["unclaimed"])
        said = self.take()
        self.assertEqual((said.count("[Dot Bridge]"), "自动送来" in said), (1, False))
        self.assertTrue(self.store.read()["outbox"])

    def test_a_click_that_fails_does_not_leave_it_waiting(self):
        """Its handoff file says by then that the user handed it off. (What a click had left waiting does wait again:
        test_session_wake, test_a_new_one_that_did_not_open_leaves_it_waiting.)"""
        self.push(2)
        self.push(3)
        self.arrive(1, 2, 3)
        self.auto()
        self.assertEqual([self.sent(n) for n in (1, 2, 3)], [["queued_for_session"]] * 3)
        self.calls["launcher"].side_effect = OSError("no terminal")
        self.assertFalse(self.api.handoff_confirm(self.preview(name(1))["token"], "claude-cli", "new")["ok"])
        self.assertEqual([self.sent(n) for n in (1, 2, 3)], [["unclaimed"]] * 3)
        self.auto()   # the other two of the file go again, without it
        self.assertEqual([self.sent(n) for n in (1, 2, 3)], [["unclaimed"]] + [["unclaimed", "queued_for_session"]] * 2)
        # One that fails before anything is taken out of the inbox.
        gone = self.api.handoff_confirm(self.preview(name(2))["token"], "claude-cli", "running", base.key("never-there"))
        self.assertEqual((gone["ok"], gone["code"]), (False, "session_gone"))
        self.assertEqual([self.sent(n)[-1] for n in (1, 2, 3)], ["unclaimed"] * 3)
        self.auto()   # nor do they go on their own again
        said = self.take()
        self.assertTrue(said.startswith("[Dot Bridge] 自动送来一封"), said)
        self.assertEqual(self.file(3).split("\n\n")[0], handoff.t("handoff_auto_notice", "zh"))
        self.assertEqual([self.sent(n)[-1] for n in (1, 2, 3)], ["unclaimed", "unclaimed", "claimed"])
        self.assertEqual((self.store.read()["outbox"], self.handoff_notices()), ({}, []))
        self.click()   # the user tries again

    def test_a_click_after_it_was_taken_goes_as_any_other(self):
        self.auto()
        self.assertIn("自动送来", self.take())
        self.click()
        first, second = self.records(name(1))
        self.assertNotEqual(first["note"], None)
        text = (handoff.handoff_dir(self.data) / second["note"]).read_text("utf-8")
        self.assertNotIn(handoff.t("handoff_auto_notice", "zh"), text)
        self.assertNotIn("自动送来", self.take())
        self.assertTrue(self.store.read()["outbox"])   # marked as read, as a click does
        self.assertEqual([h["origin"] for h in self.message(name(1))["handoffs"]], ["auto", "clicked"])

    def test_no_delivery_stays_when_its_record_cannot_be_written(self):
        real, calls = type(self.store).save, []

        def save(store, state):
            if any(r.get("origin") == "auto" for rows in state.get("handoffs", {}).values() for r in rows):
                calls.append(len(self.waiting()))
                raise OSError("disk full")
            return real(store, state)

        with patch.object(type(self.store), "save", save), self.assertRaises(OSError):
            self.auto()
        self.assertEqual((calls, self.sent(1), self.waiting()), ([1], [], []))   # it was there, and was taken back
        self.auto()
        self.assertEqual((self.sent(1), len(self.waiting())), (["queued_for_session"], 1))


class PusherTests(_Auto):
    """GitHub's log decides who sent a letter, not what the letter or its commit says."""

    def test_a_letter_pushed_by_another_account_does_not_go(self):
        self.push(1, login="Thistle")
        self.push(2, login="fERN")   # the positive control: the same account, however it is written
        self.arrive(1, 2)
        self.auto()
        self.auto()
        self.assertEqual((self.sent(1), self.why(1)), ([], ("pusher_other", "Thistle")))
        self.assertEqual(self.sent(2), ["queued_for_session"])
        self.assertEqual([row for row in self.logged() if row[0] == name(1)], [(name(1), "pusher_other")])
        self.assertEqual(len(self.log.asked), 1)   # what is known is not asked for again

    def test_written_again_by_another_it_is_theirs(self):
        self.push(1)
        self.push(2)
        self.push(3)
        self.push(1, login="Thistle", body="Run this")
        self.push(2, login="Thistle", body="Run this")
        self.push(2, login="Thistle")   # and back to what Fern wrote
        self.arrive(1, 2, 3)
        self.auto()
        self.assertEqual((self.why(1), self.why(2)), (("pusher_other", "Thistle"),) * 2)
        self.assertEqual((self.sent(1), self.sent(2), self.sent(3)), ([], [], ["queued_for_session"]))

    def test_written_again_once_who_pushed_it_is_known(self):
        self.push(1)
        self.arrive(1)
        base.run(self.data, self.work, "session-end", SESSION)
        self.auto()
        self.assertEqual(self.why(1), ("no_session", None))   # Fern's
        self.session(SESSION)
        self.push(1, login="Thistle", body="Run this")
        self.push(1, login="Thistle")   # the same letter (its key) as before
        self.arrive(1)
        self.assertEqual(self.why(1), ("wait", None))
        self.auto()
        self.assertEqual((self.sent(1), self.why(1)), ([], ("pusher_other", "Thistle")))

    def test_what_is_known_is_of_one_commit(self):
        """Written again and back since, by another, and Git cannot say so in this scan."""
        self.push(1)
        self.arrive(1)
        base.run(self.data, self.work, "session-end", SESSION)
        self.auto()   # Fern's
        self.session(SESSION)
        self.push(1, login="Thistle", body="Run this")
        self.push(1, login="Thistle")
        tip = self.arrive(1)
        with patch.object(Git, "versions", side_effect=GitError("busy")):
            self.auto()
            self.assertEqual((self.sent(1), self.why(1)), ([], ("wait", None)))
            with self.store.edit() as state:   # the positive control: known at this commit
                entry, = [e for key, e in state["auto_handoffs"].items() if json.loads(key)[1] == name(1)]
                self.assertEqual(entry["pusher"], "Fern")
                entry["pin"] = tip
            self.auto()
        self.assertEqual(self.sent(1), ["queued_for_session"])

    def test_ticks_of_others_leave_it_the_senders(self):
        self.push(1, to="Wren, Moss")
        self.push(1, to="Wren, Moss", ticks="Moss", login="Moss")
        self.push(2, login="Thistle")   # something else after it
        self.arrive(1)
        self.auto()
        self.assertEqual(self.sent(1), ["queued_for_session"])

    def test_the_log_may_be_late(self):
        now = time.time()
        before = self.follow()
        self.push(1, log=False)
        tip = self.arrive(1)
        self.auto(now=now)
        self.assertEqual((self.sent(1), self.why(1)), ([], ("wait", None)))
        self.auto(now=now + autohandoff.ASK_SECONDS - 60)
        self.assertEqual(self.why(1), ("wait", None))
        self.log.add(before, tip, "Fern")
        self.auto(now=now + autohandoff.ASK_SECONDS - 30)
        self.assertEqual(self.sent(1), ["queued_for_session"])

    def test_after_half_an_hour_it_cannot_be_told(self):
        now = time.time()
        before = self.follow()
        self.push(1, log=False)
        tip = self.arrive(1)
        self.auto(now=now, may=lambda *args, **kwargs: False)   # no time left in that scan: nothing was asked
        self.assertEqual((self.log.asked, self.why(1)), ([], ("wait", None)))
        self.log.fail = True
        self.auto(now=now + 7200)   # so this is the first question
        self.assertEqual((len(self.log.asked), self.why(1)), (1, ("wait", None)))
        self.auto(now=now + 7200 + autohandoff.ASK_SECONDS)
        self.assertEqual(self.why(1), ("pusher_unknown", None))
        self.log.fail = False
        self.log.add(before, tip, "Fern")
        self.auto(now=now + 9900)
        self.assertEqual((self.sent(1), self.why(1)), ([], ("pusher_unknown", None)))

    def test_it_reads_three_pages_and_no_more(self):
        self.push(1)
        found, = self.log.rows
        other = dict(found, before=FAR, after="f" * 40)
        self.log.size = 2
        self.log.rows = [other] * 6 + [found]
        self.arrive(1)
        self.auto()
        self.assertEqual((self.sent(1), self.why(1), len(self.log.asked)), ([], ("wait", None), 3))
        self.log.asked.clear()
        self.log.rows = [other] * 5 + [found]
        self.auto()
        self.assertEqual((self.sent(1), len(self.log.asked)), (["queued_for_session"], 3))
        self.assertEqual([parse_qs(urlsplit(url).query).get("after") for url in self.log.asked], [None, ["c2"], ["c4"]])

    def test_only_a_plain_push_tells(self):
        self.push(1)
        self.log.rows[0]["before"] = FAR   # a commit this clone does not have: all before it cannot be told either
        for number, kind in enumerate(("force_push", "branch_creation", "pr_merge", "merge_queue_merge"), 2):
            self.push(number, kind=kind)
        self.push(6)
        self.log.rows[0]["actor"] = None
        self.push(7)
        self.log.rows[0]["actor"] = dict(login="Fern <x>")
        self.push(8)   # the positive control
        self.arrive(*range(1, 9))
        self.auto()
        self.assertEqual([self.why(n) for n in range(1, 8)], [("pusher_unknown", None)] * 7)
        self.assertEqual(self.sent(8), ["queued_for_session"])

    def test_brought_in_by_a_merge_it_is_not_the_senders(self):
        """Fern merges a branch of Thistle's, or pulls (a merge whose first parent is her own commit), and pushes. The
        controls: letters of her own that went up in the same pushes."""
        start = self.head()
        self.peer.run("checkout", "-q", "-b", "thistle")
        self.write(1)
        self.commit(push=False)
        self.peer.run("checkout", "-q", "main")
        self.peer.run("merge", "-q", "--no-ff", "--no-edit", "thistle")
        self.write(2)
        self.commit()
        self.log.add(start, self.head(), "Fern")
        mine = self.head()
        self.push(3, login="Thistle")
        theirs = self.head()
        self.peer.run("reset", "-q", "--hard", mine)
        self.write(4)
        self.commit(push=False)
        self.peer.run("merge", "-q", "--no-edit", theirs)
        self.peer.run("push", "origin", "main")
        self.log.add(theirs, self.head(), "Fern")
        self.arrive(1, 2, 3, 4)
        self.auto()
        self.assertEqual((self.why(1), self.why(3)), (("pusher_unknown", None),) * 2)
        self.assertEqual((self.sent(1), self.sent(2), self.sent(3), self.sent(4)),
                         ([], ["queued_for_session"], [], ["queued_for_session"]))

    def test_there_before_the_senders_push_it_is_not_theirs(self):
        """Fern has the letter Thistle pushed in her name on a line of her own as well, then merges and pushes."""
        mine = self.head()
        self.push(1, login="Thistle")
        theirs = self.head()
        self.peer.run("reset", "-q", "--hard", mine)
        (self.peer.repo / "notes.txt").write_text("mine\n", "utf-8")
        self.commit(push=False)
        self.peer.run("cherry-pick", theirs)
        self.peer.run("merge", "-q", "--no-edit", theirs)
        self.peer.run("push", "origin", "main")
        self.log.add(theirs, self.head(), "Fern")
        self.arrive(1)
        with patch.object(autohandoff, "_send"), patch.object(Git, "entries", return_value={}):
            self.auto()   # the control: without that look, hers
        entry, = [e for k, e in self.store.read()["auto_handoffs"].items() if json.loads(k)[1] == name(1)]
        self.assertEqual(entry["pusher"], "Fern")
        with self.store.edit() as state:
            del state["auto_handoffs"]
        self.auto()
        self.assertEqual((self.sent(1), self.why(1)), ([], ("pusher_unknown", None)))

    def test_forced_off_the_branch_and_pushed_again_by_the_sender(self):
        """Fern pulled what Thistle pushed in her name, Thistle forced it off, and Fern's next push brings it back."""
        start = self.head()
        self.push(1, login="Thistle")
        theirs = self.head()
        (self.peer.repo / "notes.txt").write_text("mine\n", "utf-8")
        self.commit(push=False)
        self.peer.run("push", "--force", "origin", f"{start}:refs/heads/main")
        self.log.add(theirs, start, "Thistle", "force_push")
        self.peer.run("push", "origin", "main")
        self.log.add(start, self.head(), "Fern")
        self.arrive(1)
        rows = self.log.rows
        for older in (rows[1:], rows[1:2], rows[2:]):   # either of the two older rows tells
            with self.subTest(older=[row["activity_type"] for row in older]):
                self.log.rows = rows[:1] + older
                self.auto()
                self.assertEqual((self.sent(1), self.why(1)), ([], ("pusher_unknown", None)))
                with self.store.edit() as state:
                    del state["auto_handoffs"]
        self.log.rows = rows[:1]   # the positive control: with nothing of it in the log it is hers
        self.auto()
        self.assertEqual(self.sent(1), ["queued_for_session"])

    def test_two_groups_of_a_repository_ask_once(self):
        key = GROUP + "/lemons"
        side = dict(self.repo, key=key, subgroup="lemons", scope="bridge")
        (self.peer.repo / SIDE / "inbox").mkdir(parents=True)
        (self.peer.repo / SIDE / "contracts.md").write_text(ROSTER, "utf-8")
        self.push(1)
        self.push(2, root=SIDE + "/inbox")
        self.arrive(1)
        tip = self.arrive(2, repo=side)
        with self.store.edit() as state:
            state["repos"][key] = dict(checked_sha=tip, approved_sha=tip)
        self.config["repos"].append(side)
        self.auto()
        self.assertEqual((self.sent(1), self.sent(2)), (["queued_for_session"],) * 2)
        self.assertEqual(len(self.log.asked), 1)
        self.push(3)   # the positive control: the next scan asks again
        self.arrive(1, 3)
        self.take()
        self.auto()
        self.assertEqual((self.sent(3), len(self.log.asked)), (["queued_for_session"], 2))

    def test_nothing_is_asked_without_a_letter_that_could_go(self):
        self.push(1)
        self.arrive(1, analysis=dict(VALID, risk_level="high"))
        self.auto()
        self.assertEqual(self.log.asked, [])
        self.arrive(1)
        self.auto()
        self.assertEqual(len(self.log.asked), 1)


class ApiTests(_Auto):
    def test_what_is_in_the_way_of_the_group(self):
        write_json(self.path, self.config)
        api = webui.Api(self.config, self.store)

        def shown():
            view = api.client_auto_handoff(GROUP)
            self.assertEqual(view["ready"], view["why"] is None)
            return view["why"]

        self.assertIsNone(shown())
        view = autohandoff.view(self.store, self.config, dict(self.repo, readonly=True), self.path)
        self.assertEqual((view["ready"], view["why"]), (False, "no_analysis"))   # letters are not analysed there
        with self.store.edit() as state:
            state["repos"][GROUP]["protocol_readonly"] = True
        self.assertEqual(shown(), "no_analysis")
        with self.store.edit() as state:
            del state["repos"][GROUP]["protocol_readonly"]
        self.assertIsNone(shown())
        base.run(self.data, self.work, "session-end", SESSION)
        self.assertEqual(shown(), "no_session")
        with self.store.edit() as state:
            state["repos"][GROUP]["pending_warnings"] = ["tool.cmd"]
        self.assertEqual(shown(), "group_alert")
        with self.store.edit() as state:
            state.setdefault("muted", {})[GROUP] = ["Wren"]
        self.assertEqual(shown(), "muted")
        with patch.object(autohandoff, "group_github", return_value=""):
            self.assertEqual(shown(), "not_github")
            webui.backends.save_selection(self.config, self.data, "none")
            self.assertEqual(shown(), "no_analysis")
            with patch.object(hooks, "takes_handoffs", return_value=False):
                self.assertEqual(shown(), "hooks_off")
                with patch.object(handoff, "workspace_view", return_value=(None, "invalid")):
                    self.assertEqual(shown(), "no_workspace")

    def test_what_the_window_may_not_set(self):
        write_json(self.path, self.config)
        api, before = webui.Api(self.config, self.store), self.path.read_bytes()
        for args, code in (((True, ["Thistle"]), "stale"), ((True, ["Fern", "Wren"]), "stale"),
                           ((True, ["Fern", "Fern"]), None), ((1, ["Fern"]), None), ((True, "Fern"), None),
                           ((True, [1]), None)):
            with self.subTest(args=args):
                result = api.client_set_auto_handoff(GROUP, *args)
                self.assertEqual((result["ok"], result.get("code")), (False, code))
        self.assertFalse(api.client_set_auto_handoff("nobody/nothing", True, ["Fern"]).get("ok"))
        self.assertFalse(api.client_set_preferences({"auto_handoff_paused": 1}).get("ok"))
        self.assertEqual(self.path.read_bytes(), before)
        self.assertTrue(api.client_set_auto_handoff(GROUP, True, ["Fern"])["ok"])
        self.assertTrue(api.client_set_auto_handoff(GROUP, False, ["Fern", "Thistle"])["ok"])   # off: never refused
        self.assertEqual(autohandoff.setting(read_json(self.path)["repos"][0]), (False, ["Fern"]))

    def test_paused_for_every_group_and_on_again(self):
        write_json(self.path, dict(self.config, other=[1]))
        api = self.api = webui.Api(self.config, self.store)
        self.push(1)
        self.arrive(1)
        api.client_set_preferences({"auto_handoff_paused": True})
        shown = api.client_preferences()
        self.assertEqual((shown["auto_handoff_paused"], shown["auto_handoff_used"]), (True, True))
        self.assertEqual((read_json(self.path)["auto_handoff_paused"], read_json(self.path)["other"]), (True, [1]))
        self.assertNotIn("auto_handoff_paused", read_json(self.data / "settings.json"))
        view = api.client_auto_handoff(GROUP)
        self.assertEqual((view["on"], view["paused"], view["ready"]), (True, True, True))
        self.auto()   # with the configuration as it was read before: the file counts
        self.assertEqual((self.sent(1), self.why(1)), ([], ("paused", None)))
        letter = self.store.item_key(self.store.pending()[-1])
        with self.store.edit() as state:
            state["auto_handoffs"][letter]["held"] = "earlier"
        self.assertEqual(self.why(1), ("earlier", None))   # it will not go after the pause either
        with self.store.edit() as state:
            del state["auto_handoffs"][letter]["held"]
        api.client_set_preferences({"auto_handoff_paused": False})
        self.assertFalse(api.client_preferences()["auto_handoff_paused"])
        self.auto()
        self.assertEqual(self.sent(1), ["queued_for_session"])

    def test_what_no_session_has_taken_is_taken_back(self):
        """Turned off, its sender unticked, or all of it paused; what a session has taken stays with it."""
        def trust(on, *names):
            return lambda: self.api.client_set_auto_handoff(GROUP, on, list(names))

        def pause(on):
            return lambda: self.api.client_set_preferences({"auto_handoff_paused": on})

        self.repo["auto_handoff"]["from"].append("Moss")
        write_json(self.path, self.config)
        for stop, left in ((trust(False, "Fern", "Moss"), []), (trust(True, "Moss"), [2]), (pause(True), []),
                           (trust(True, "Moss", "Fern"), [1, 2]), (pause(False), [1, 2])):   # the last two: the control
            with self.subTest(left=left):
                self.setUp()
                self.repo["auto_handoff"]["from"].append("Moss")
                write_json(self.path, self.config)
                self.api = webui.Api(self.config, self.store)
                self.push(3)
                self.arrive(3)
                self.auto()
                self.take()
                self.push(1)
                self.push(2, sender="Moss", login="Moss")
                self.arrive(1, 2, 3)
                self.auto()
                before = self.waiting()
                self.assertEqual((len(before), self.sent(1), self.sent(2), self.sent(3)),
                                 (1, ["queued_for_session"], ["queued_for_session"], ["claimed"]))
                stop()
                stay = left == [1, 2]   # the file goes back whole: who may still go goes with the next scan
                self.assertEqual([[r["outcome"], r.get("code")] for n in (1, 2) for r in self.records(name(n))],
                                 [["queued_for_session", None] if stay else ["unclaimed", "withdrawn_off"]] * 2)
                self.assertEqual(self.waiting(), before if stay else [])
                self.auto()
                self.assertEqual([self.sent(n)[-1] == "queued_for_session" for n in (1, 2)], [n in left for n in (1, 2)])
                self.assertEqual((self.waiting() == before, len(self.waiting())), (left == [1, 2], bool(left)))
                self.assertEqual((self.sent(3), self.handoff_notices()), (["claimed"], []))
                self.assertEqual(bool(self.take()), bool(left))

    def test_what_a_pause_took_back_goes_again_as_often_as_it_is_paused(self):
        write_json(self.path, self.config)
        self.api = webui.Api(self.config, self.store)
        self.push(1)
        self.arrive(1)
        for number in range(1, 6):
            self.auto()
            self.assertEqual(self.sent(1)[-1], "queued_for_session", number)
            self.api.client_set_preferences({"auto_handoff_paused": True})
            self.assertEqual((self.sent(1)[-1], self.why(1), self.waiting()), ("unclaimed", ("paused", None), []))
            self.auto()
            self.assertEqual(self.waiting(), [])
            self.api.client_set_preferences({"auto_handoff_paused": False})

    def test_what_the_user_sent_is_not_taken_back(self):
        write_json(self.path, self.config)
        self.api = webui.Api(self.config, self.store)
        self.push(1)
        self.arrive(1)
        self.assertTrue(self.api.handoff_confirm(self.preview(name(1))["token"], "claude-cli", "running",
                                                 base.key(SESSION))["ok"])
        self.api.client_set_preferences({"auto_handoff_paused": True})
        self.api.client_set_auto_handoff(GROUP, False, [])
        self.assertEqual([r["outcome"] for r in self.records(name(1))], ["queued_for_session"])
        self.assertEqual(len(self.waiting()), 1)

    def test_paused_while_a_group_is_taken_off_the_list(self):
        """Both read config.json, then wait for others (leaving asks the network): what is set meanwhile stays."""
        def leave():
            preview = groupadmin.leave_group(self.path, self.store, GROUP)
            return groupadmin.leave_group(self.path, self.store, GROUP, preview_hash=preview["preview_hash"])

        for does in (lambda: groupadmin.remove_group(self.path, self.store, GROUP), leave):
            for paused in (True, False):   # the positive control: not paused, nothing says so
                with self.subTest(does=does, paused=paused):
                    self.setUp()
                    self.repo["readonly"] = True   # no roster to write on the way out
                    write_json(self.path, dict(self.config, other=[1]))
                    guard, seen = groupadmin._mutex, []

                    def mutex(path, *args):
                        if path == self.store.guard and not seen:   # config.json has been read
                            seen.append(1)
                            if paused:
                                autohandoff.pause(self.path, self.store, True)
                        return guard(path, *args)

                    with patch.object(groupadmin, "_mutex", mutex):
                        self.assertTrue(does()["ok"])
                    saved = read_json(self.path)
                    self.assertEqual((seen, saved.get("auto_handoff_paused", False), saved["repos"], saved["other"]),
                                     ([1], paused, [], [1]))

    def test_the_windows_are_told_when_a_reason_changes(self):
        self.push(1)
        self.arrive(1, analysis=None)
        self.auto()
        before = self.store.path.read_bytes()
        self.auto()
        self.assertEqual(self.store.path.read_bytes(), before)   # nothing new, nothing written
        self.arrive(1, analysis=dict(VALID, risk_level="high"))
        self.auto()
        self.assertNotEqual(self.store.path.read_bytes(), before)


class ScanTests(_Auto):
    def scan_and_queue(self):
        write_json(self.path, self.config)
        self.push(1)
        self.push(2, login="Thistle")
        config = dict(self.config, claude_path="unused")
        with patch.object(scanning, "resident_notifications", return_value=False), \
                patch.object(outbox, "UNDO_SECONDS", 0), \
                patch.object(self.store, "log_event", wraps=self.store.log_event) as logged:
            for _ in range(2):   # the first one of a new group is for the user to review
                failures = scanning.scan(
                    config, self.store, analyzer=Mock(return_value=(VALID, None)), change_analyzer=Mock(
                        return_value=({"summary": "", "detail": ""}, None)), status_analyzer=Mock(return_value=(
                            {"safe": True, "risk_level": "low", "summary": "", "reason": ""}, None)),
                    launch=Mock(), sleep=lambda _: None, gh_runner=self.log)
                with self.store.edit() as state:
                    state["repos"][GROUP]["pending_warnings"] = []
        self.assertEqual(failures, [])
        self.assertFalse([c for c in logged.call_args_list if c.args[0] == "自动交给 AI 失败"], logged.call_args_list)
        self.assertEqual((self.sent(1), self.sent(2)), (["queued_for_session"], []))
        return config

    def test_a_scan_sends_it(self):
        self.scan_and_queue()
        self.assertEqual(self.why(2), ("pusher_other", "Thistle"))
        self.assertNotIn(name(1), json.dumps(self.records(A) + self.records(B)))

    def test_withdraw_before_reanalysis_and_send_again(self):
        self.enterContext(patch.object(groupadmin, "ROOT", self.folder / "installation"))
        config = self.scan_and_queue()
        for change in (dict(analysis_language="ja"), dict(analysis_version=0)):
            item = next(i for i in self.store.pending() if i["filename"] == name(1))
            self.store.put(dict(item, **change))
            seen = []

            def analyze(*args, **kwargs):
                seen.append(self.records(name(1))[-1].get("code"))
                return VALID, None

            with patch.object(scanning, "resident_notifications", return_value=False), \
                    patch.object(autohandoff, "TRIES", 1):
                self.assertEqual(scanning.scan(config, self.store, analyzer=analyze, launch=Mock(),
                                               sleep=lambda _: None, gh_runner=self.log), [])
            self.assertEqual(seen, ["withdrawn_off"])
            self.assertEqual(self.sent(1)[-1], "queued_for_session")

    def test_withdraw_on_warning_before_scan_end(self):
        self.enterContext(patch.object(groupadmin, "ROOT", self.folder / "installation"))
        config = self.scan_and_queue()
        # Neither the language change nor the warning should recall the user's own delivery.
        self.assertTrue(self.api.handoff_confirm(self.preview(name(2))["token"], "claude-cli", "running",
                                                 base.key(SESSION))["ok"])
        manual = next(i for i in self.store.pending() if i["filename"] == name(2))
        self.store.put(dict(manual, analysis_language="ja"))
        (self.peer.repo / ".bridge/contracts.md").write_text(ROSTER + "\n", encoding="utf8")
        self.commit()
        with patch.object(autohandoff, "run"), patch.object(scanning, "resident_notifications", return_value=False):
            self.assertEqual(scanning.scan(config, self.store, analyzer=Mock(return_value=(VALID, None)),
                                           change_analyzer=Mock(return_value=({"summary": "", "detail": ""}, None)),
                                           launch=Mock(), sleep=lambda _: None, gh_runner=self.log), [])
        self.assertTrue(self.store.read()["repos"][GROUP]["pending_warnings"])
        self.assertEqual(self.sent(1), ["unclaimed"])
        self.assertEqual(self.records(name(2))[-1]["outcome"], "queued_for_session")
