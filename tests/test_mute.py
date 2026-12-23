"""Muting a group (design §4): a member mutes their own row of the member list ("已静音（YYYY-MM-DD）"). Still a member,
they get letters and send them; the others' Dot Bridge, once it has reviewed the change, does not write to them by
default, @mention them or wait for them, and a reply to their letter still goes to them; their own device gets the
letters with no reminders and no to-dos, not even once unmuted. Security warnings remind as before.

T16 the roster, T17 in effect once reviewed, T18 the others' side, T19 a reply to a muted member, T20 the muted member's
own side, T21 old letters after unmuting, T22 the bell, T23 a warning in a muted group, T24 one rule for reminding on
both ways, T25 the warning's kind, T26 the history cache. Real Git in temporary folders, fictional names; each test has
its positive control: what the rule changes, seen without it.
"""
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from io import StringIO
import json
from pathlib import Path
import re
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from swall import bridgeadmin, bridgetemplate, changes, farewell, handoff, history, notices, outbox, parser, \
    scan as scanning, send, sendcli, session_inbox, webui
from swall.gitio import Git
from swall.scan import ack
from swall.state import Store, read_json, write_json
from swall.webui import Api
import main
from swall import groupadmin
from tests.test_bridgeadmin import BridgeAdminTests, KEY
from tests.test_group_info_walk import TwoMembersTests

CONTRACTS = ".bridge/contracts.md"
ROSTER = ("# 约定\r\n\r\n## 成员名单\r\n| 名字 | 平台 | 备注 |\r\n| --- | --- | --- |\r\n| alice | Windows | 前端 |\r\n"
          "| bob | Mac |  |\r\n| carol | 已退出（2026-11-01） |  |\r\n| dave | 待填 |  |\r\n\r\n## 别的表\r\n"
          "| bob | Mac |  |\r\n")


class RosterTests(unittest.TestCase):
    def test_t16_a_mute_rewrites_the_own_cell_and_nothing_else(self):
        raw = ("\N{ZERO WIDTH NO-BREAK SPACE}" + ROSTER).encode()
        muted = parser.set_member_cell(raw, "bob", "已静音（2026-12-20）")
        self.assertEqual(muted, raw.replace("| bob | Mac |  |\r\n| carol".encode(),
                                            "| bob | 已静音（2026-12-20） |  |\r\n| carol".encode(), 1))
        # The table further down, of another section, is not the roster: its row stays.
        self.assertTrue(muted.endswith("## 别的表\r\n| bob | Mac |  |\r\n".encode()))
        # Joining again (invite_row with allow_existing) leaves a muted row as it is; it only fills 待填 or 已退出.
        self.assertEqual(parser.invite_row(muted, "bob", allow_existing=True, platform="Linux"), muted)
        self.assertNotEqual(parser.invite_row(muted, "dave", allow_existing=True, platform="Linux"), muted)
        # Control: the old reading counts the muted member in the group (parse_absent), and so does Membership until
        # the mute is in effect; only then is bob skipped.
        text = muted.decode()
        self.assertNotIn("bob", parser.parse_absent(text))
        self.assertNotIn("bob", parser.Membership(text).skip)
        members = parser.Membership(text, muted=["bob", "alice"])
        self.assertEqual((members.state("bob"), members.state("alice"), members.state("carol"), members.state("dave"),
                          members.state("eve")), ("muted", "active", "departed", "not_joined", None))
        self.assertEqual(members.muted, {"bob"})   # alice is not listed as muted: passing her name does nothing
        self.assertEqual(members.active, {"alice", "bob"})
        self.assertEqual(members.skip, {"bob", "carol", "dave"})
        self.assertEqual(members.everyone("alice"), [])
        self.assertEqual(parser.Membership(text).everyone("alice"), ["bob"])
        # Leaving while muted: the cell goes from 已静音 straight to 已退出.
        left = farewell.mark_departed(muted, "bob", "2026-12-21")
        self.assertIn("| bob | 已退出（2026-12-21） |  |".encode(), left)
        self.assertEqual(parser.parse_departed(left.decode()), {"bob", "carol"})
        # Only a cell that is one: no "|", no line break, not empty; only a name on the roster.
        for cell in ("a|b", "a\nb", "  ", ""):
            with self.subTest(cell=cell), self.assertRaises(ValueError):
                parser.set_member_cell(raw, "bob", cell)
        with self.assertRaises(ValueError):
            parser.set_member_cell(raw, "eve", "Linux")
        # A new bridge's own platform cannot start as muted, as it cannot as 待填 or 已退出.
        with self.assertRaises(ValueError):
            bridgetemplate.render_template("alice", "已静音（2026-12-20）")
        self.assertIn(b"| alice | Linux |", bridgetemplate.render_template("alice", "Linux")[CONTRACTS])

    def test_t17_a_new_mute_waits_for_review_an_unmute_does_not(self):
        text = parser.set_member_cell(ROSTER.encode(), "bob", "已静音（2026-12-20）").decode()
        state = {}
        # The roster waits for review: bob listed as muted is not in effect yet.
        self.assertEqual(parser.refresh_muted(state, KEY, text, True), [])
        self.assertEqual(state, {})   # nobody muted: no table made for nothing
        # Reviewed: in effect.
        self.assertEqual(parser.refresh_muted(state, KEY, text, False), ["bob"])
        self.assertTrue(parser.muted_here(state, KEY, "bob"))
        self.assertFalse(parser.muted_here(state, KEY, "alice"))
        # Still listed, another change waiting for review: stays in effect.
        self.assertEqual(parser.refresh_muted(state, KEY, text, True), ["bob"])
        # An unmute takes effect at once, reviewed or not.
        self.assertEqual(parser.refresh_muted(state, KEY, ROSTER, True), [])
        self.assertEqual(state["muted"], {})
        # The roster unreadable: nobody is muted.
        state["muted"][KEY] = ["bob"]
        self.assertEqual(parser.refresh_muted(state, KEY, "no roster", False), [])
        # muted_here takes the group's me from its last scan when it is not given.
        state = {"muted": {KEY: ["bob"]}, "repos": {KEY: {"scan_inputs": {"me": "bob"}}}}
        self.assertTrue(parser.muted_here(state, KEY))

    def test_t19_who_a_reply_goes_to(self):
        text = ROSTER
        members = parser.Membership(parser.set_member_cell(text.encode(), "bob", "已静音（2026-12-20）").decode(),
                                    muted=["bob"])

        def letter(sender, to):
            return parser.Letter(sender, tuple(to), "是", "提问", "", "x", {n: False for n in to}, {}, "f")

        # A muted member's letter: the reply goes to them, to all too (U1).
        self.assertEqual(parser.reply_defaults(letter("bob", ["alice"]), "alice", members), (["bob"], ["bob"]))
        # To all: the others but me and those not in the group or muted.
        self.assertEqual(parser.reply_defaults(letter("alice", ["bob"]), "bob", members), (["alice"], ["alice"]))
        both = letter("alice", ["bob", "carol", "dave"])
        self.assertEqual(parser.reply_defaults(both, "bob", members), (["alice"], ["alice"]))
        # Control: bob not muted, a reply to all from dave's side would include him.
        self.assertEqual(parser.reply_defaults(letter("alice", ["bob", "dave"]), "dave", parser.Membership(text)),
                         (["alice"], ["alice", "bob"]))
        # The sender has left: no plain reply, and nobody else instead of them (the fallback that went to others).
        self.assertEqual(parser.reply_defaults(letter("carol", ["alice", "bob"]), "alice", members), ([], []))
        self.assertEqual(parser.reply_defaults(letter("carol", ["alice", "bob"]), "alice", parser.Membership(text)),
                         ([], ["bob"]))
        # A letter of my own: its recipients but who has muted since (not written to by default, design §4.3); the
        # muted one when nobody else is left (carol has left).
        self.assertEqual(parser.reply_defaults(letter("alice", ["bob", "carol"]), "alice", members), (["bob"], ["bob"]))
        erin = parser.Membership(parser.invite_row(parser.set_member_cell(
            text.encode(), "bob", "已静音（2026-12-20）"), "erin", platform="Linux").decode(), muted=["bob"])
        self.assertEqual(parser.reply_defaults(letter("alice", ["bob", "erin"]), "alice", erin), (["erin"], ["erin"]))
        # Control: bob not muted, the reply to my own letter goes to him too.
        self.assertEqual(parser.reply_defaults(letter("alice", ["bob", "erin"]), "alice", parser.Membership(
            parser.invite_row(text.encode(), "erin", platform="Linux").decode())), (["bob", "erin"], ["bob", "erin"]))

    def test_t25_one_members_mute_is_a_change_of_member_status(self):
        before = ROSTER.encode()
        muted = parser.set_member_cell(before, "bob", "已静音（2026-12-20）")
        self.assertEqual(changes.member_status(before, muted), "bob")
        self.assertEqual(changes.member_status(muted, before), "bob")   # unmuting
        # Control: anything else in the same change, and it is a roster change as any other.
        self.assertIsNone(changes.member_status(before, muted.replace(b"| alice | Windows | ", b"| alice | Linux | ")))
        self.assertIsNone(changes.member_status(before, muted + b"\r\n"))
        self.assertIsNone(changes.member_status(before, parser.set_member_cell(before, "bob", "Linux")))
        record = {"scan_inputs": {"scope": "bridge"}, "pending_warnings": [CONTRACTS],
                  "warning_changes": {CONTRACTS: {"member_status": "bob", "member_muted": True}}}

        def note(*authors, lang="zh"):
            record["warning_authors"] = {CONTRACTS: list(authors)}
            return changes.member_status_note(record, CONTRACTS, ["alice", "bob"], lang)

        self.assertEqual(note("bob（Git：Bob <b@example.invalid>）"), "成员状态：bob 改为已静音。")
        self.assertEqual(note("alice（Git：Bob <b@example.invalid>）"),
                         "成员状态：bob 改为已静音。 提交人按邮箱对应的账号是 alice，不是被改的那个人。")
        self.assertEqual(note("Bob <b@example.invalid>（未核实）"), "成员状态：bob 改为已静音。 未能确认是否本人提交。")
        self.assertEqual(note("bob（Git：Bob <b@example.invalid>）", lang="en"), "Member status: bob is now muted.")
        self.assertEqual(note("Bob <b@example.invalid>（未核实）", lang="ja"),
                         "メンバーの状態：bob がミュート中になりました。 本人がコミットしたかどうか確認できませんでした。")
        # The session report's kind; control: a roster change of another kind.
        line = scanning.warning_line(KEY, "a" * 40, "b" * 40, [CONTRACTS], details=record["warning_changes"])
        self.assertIn("成员状态 1 个", line)
        self.assertIn("成员约定 1 个", scanning.warning_line(KEY, "a" * 40, "b" * 40, [CONTRACTS]))
        record["warning_changes"] = {CONTRACTS: {}}
        self.assertIsNone(changes.member_status_note(record, CONTRACTS, ["alice", "bob"], "zh"))


class RemindTests(unittest.TestCase):
    """T24, T22: notices.reminds is the one rule; a warning reminds in do not disturb on both ways the scan reminds."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name) / "data")
        self.store.data.mkdir(parents=True)
        self.repos = [dict(key="acme/one", github="acme/one", me="Me", path="."),
                      dict(key="acme/two", github="acme/two", me="Me", path=".")]
        write_json(self.store.data / "settings.json", {"ai_backend": "claude", "ai_config_backend": None,
                                                        "group_reminder_modes": {"acme/one": "dnd"}})
        self.sha = "a" * 40

    def test_t24_a_warning_reminds_in_do_not_disturb_both_ways(self):
        name = "20261202-0930-提问.md"
        with self.store.edit() as state:
            state["repos"] = {"acme/one": dict(last_sha=self.sha, checked_sha=self.sha),
                              "acme/two": dict(last_sha=self.sha, checked_sha=self.sha)}
        self.store.put(dict(repo="acme/one", filename=name, fingerprint="abc", pinned=self.sha))
        warning = self.store.key("warning", "acme/one", "notice.txt", self.sha)
        letter = self.store.key("acme/one", name, "abc")

        def resident():
            with patch("swall.scan.resident_notifications", lambda: True), \
                    patch("swall.desktop.is_running", lambda _: True):
                scanning.maybe_launch_ui(self.store, self.repos, Mock(), {})
            state = self.store.read()
            return state["scan_alerts"], state["scan_mail"]

        def other(popup):
            with patch("swall.scan.resident_notifications", lambda: False):
                scanning.maybe_launch_ui(self.store, self.repos, popup, {})

        # Control: the letter of a group in do not disturb reminds neither way; the same letter in another group does
        # (so reminding works here at all).
        popup = Mock()
        other(popup)
        popup.assert_not_called()
        self.assertEqual(resident(), ([], []))
        other_item = dict(repo="acme/two", filename=name, fingerprint="def", pinned=self.sha)
        self.store.put(other_item)
        other(popup)
        popup.assert_called_once_with(["acme/two", name])
        with self.store.edit() as state:
            state.pop("last_ui_launch", None)
        self.assertEqual(resident(), ([], [self.store.key("acme/two", name, "def")]))
        self.store.remove_stale(other_item)
        popup.reset_mock()
        with self.store.edit() as state:
            state.pop("last_ui_launch", None)
            state["scan_mail"] = []
        # A warning in the same group: it reminds the resident way (Windows) and the other way alike. Before, the
        # other way left out every group in do not disturb, warnings too (test_client_api showed it).
        with self.store.edit() as state:
            state["repos"]["acme/one"]["pending_warnings"] = ["notice.txt"]
            state.pop("last_ui_launch", None)
        alerts, mail = resident()
        self.assertEqual(alerts, [warning])
        self.assertNotIn(letter, mail)
        with self.store.edit() as state:
            state.pop("last_ui_launch", None)
        other(popup)
        popup.assert_called_once_with(["acme/one", "warning:" + self.sha])
        self.assertEqual(self.store.read()["last_ui_launch"]["attention"], [warning])
        # The rule itself: the security kind always; a letter or notice neither in do not disturb nor when muted.
        settings = {"group_reminder_modes": {"acme/one": "dnd"}}
        muted = {"muted": {"acme/two": ["Me"]}}
        self.assertTrue(notices.reminds(settings, muted, "acme/one", notices.SECURITY, "Me"))
        self.assertTrue(notices.reminds(settings, muted, "acme/two", notices.SECURITY, "Me"))
        self.assertFalse(notices.reminds(settings, muted, "acme/one", notices.LETTER, "Me"))
        self.assertFalse(notices.reminds(settings, muted, "acme/two", notices.NOTICE, "Me"))
        self.assertTrue(notices.reminds(settings, muted, "acme/two", notices.NOTICE, "You"))   # muted is per member

    def test_t22_a_muted_groups_notices_add_nothing_to_the_bell(self):
        repo = self.repos[1]
        with self.store.edit() as state:
            notices.add(self.store, state, repo, "announcement", "公告一")
            state["muted"] = {"acme/two": ["Me"]}
            notices.add(self.store, state, repo, "announcement", "公告二")
            notices.add(self.store, state, repo, "member_joined", "有人加入")
            notices.add(self.store, state, repo, "repo_public", "公开了")
        api = Api(dict(repos=self.repos), self.store)
        rows = {row["text"]: row for row in api.client_notices()["notices"]}
        # Control: before muting, an announcement is unread and waits for its balloon.
        self.assertFalse(rows["公告一"]["read"])
        # Muted: kept, as read, no balloon; the security kind as before.
        self.assertTrue(rows["公告二"]["read"] and rows["有人加入"]["read"])
        self.assertFalse(rows["公开了"]["read"])
        self.assertEqual(api.client_notices()["unread"], 2)
        tray = self.store.read()["notice_tray"]
        self.assertEqual({r["text"] for r in self.store.read()["notices"] if r["id"] in tray}, {"公告一", "公开了"})
        # A balloon still waiting when the group was muted is not shown either (pop_notice asks reminds again).
        with self.store.edit() as state:
            state["repos"] = {"acme/two": {"scan_inputs": {"me": "Me"}}}
        self.assertEqual(notices.pop_notice(self.store), "公开了")
        self.assertIsNone(notices.pop_notice(self.store))

    def test_a_failed_delivery_of_my_own_reminds_in_a_muted_group(self):
        # Not one of the group's goings-on: the user's own letter or receipt could not be pushed. Muting does not keep
        # it as read; do not disturb holds its balloon back, as for any notice.
        with self.store.edit() as state:
            state["muted"] = {"acme/two": ["Me"]}
            state["repos"] = {"acme/two": {"scan_inputs": {"me": "Me"}}}
            notices.add(self.store, state, self.repos[1], "announcement", "公告")   # control: the group's own
            notices.add(self.store, state, self.repos[1], "delivery_failed", "投递失败")
            notices.add(self.store, state, self.repos[0], "delivery_failed", "免打扰时投递失败")
        rows = {row["text"]: row for row in self.store.read()["notices"]}
        tray = self.store.read()["notice_tray"]
        self.assertEqual([rows[text]["read"] for text in ("公告", "投递失败", "免打扰时投递失败")], [True, False, False])
        self.assertEqual([rows[text]["id"] in tray for text in ("公告", "投递失败", "免打扰时投递失败")],
                         [False, True, False])
        self.assertEqual(Api(dict(repos=self.repos), self.store).client_notices()["unread"], 2)
        self.assertEqual(notices.pop_notice(self.store), "投递失败")   # its balloon, muted all the same
        self.assertIsNone(notices.pop_notice(self.store))


class MuteWalkTests(BridgeAdminTests):
    """alice's device (self.store) in a group with bob, carol and dave; the writer's clone pushes what they do."""

    def setUp(self):
        super().setUp()
        # Analysis is chosen on this device (none runs: no budget), so that new letters remind (backends.mode).
        self.store.data.mkdir(parents=True, exist_ok=True)
        write_json(self.store.data / "settings.json", {"ai_backend": "claude", "ai_config_backend": None})
        self.created()
        self.scan_here()
        self.ack_if_waiting()
        # alice's own cell is not this computer's system name: unmuting must put back that one (mute_prev_cell).
        self.roster(lambda raw: parser.set_member_cell(parser.invite_row(parser.invite_row(parser.invite_row(
            raw, "bob", platform="Linux"), "carol", platform="Mac"), "dave", platform="Linux"), "alice", "Linux 台式机"))
        self.scan_here()
        self.ack_if_waiting()
        self.repo = next(r for r in read_json(self.config)["repos"] if r["key"] == KEY)

    def scan_here(self, resident=False):
        config = read_json(self.config)
        config["max_analyses_per_scan"] = config["max_change_analyses_per_scan"] = 0
        launch = Mock()
        with patch("swall.scan.resident_notifications", lambda: resident):
            self.assertEqual(scanning.scan(config, self.store, launch=launch, gh_runner=lambda _: b""), [])
        return launch

    def ack_if_waiting(self):
        record = self.store.read()["repos"][KEY]
        if record.get("pending_warnings"):
            ack(self.store, KEY, record["last_sha"])

    def roster(self, change):
        self.writer.run("pull", "--ff-only")
        return self.publish(CONTRACTS, change(self.writer.contracts("HEAD")))

    def letter(self, name, sender, to, ticked=()):
        self.writer.run("pull", "--ff-only")
        text = (f"---\nfrom: {sender}\nto: {', '.join(to)}\ntype: 提问\n---\n正文\n\n## 已读确认\n"
                + "".join(f"- [{'x' if who in ticked else ' '}] {who}\n" for who in to))
        return self.publish(f".bridge/inbox/{name}", text.encode())

    def remote_cell(self, name):
        self.writer.run("pull", "--ff-only")
        return parser.roster_table(self.writer.contracts("HEAD").decode())[name][0]

    def report(self):
        return scanning.session_report(read_json(self.config), self.repo, self.store)

    def queued(self):
        return sorted(item["filename"] for item in self.store.pending() if item["repo"] == KEY)

    def everyone(self, recipients=("全体",)):
        return send.compose_preview(read_json(self.config), self.repo, self.store, list(recipients), "提问", "",
                                    "正文", True)["to"]

    def mentioned(self, recipients):
        runner = Mock(return_value=b"{}")
        sha = self.store.read()["repos"][KEY]["checked_sha"]
        send._post(read_json(self.config), self.repo, self.store, sha, f"{len(runner.mock_calls)}.md",
                   list(recipients), runner)
        bodies = [c.args[0][-1] for c in runner.call_args_list if c.args[0][-1].startswith("body=")]
        with self.store.edit() as state:
            state["mentions"].clear()
        return bodies[0].split(" 有新信")[0].removeprefix("body=") if bodies else ""

    def chat(self):
        return Api(read_json(self.config), self.store, config_path=self.config).chat_data(KEY)

    def rows(self):
        return {row["filename"]: row for row in self.chat()["messages"]}

    def notices_of(self, kind):
        return [row for row in self.store.read().get("notices", []) if row["kind"] == kind]

    def mute_here(self, on=True):
        preview = bridgeadmin.mute(self.config, self.store, KEY, on)
        return bridgeadmin.mute(self.config, self.store, KEY, on, preview_hash=preview["preview_hash"])

    def row(self):
        row, = Api(read_json(self.config), self.store, config_path=self.config).drawer_data()["groups"]
        return row

    def test_t17_t18_t19_another_members_mute_once_reviewed(self):
        self.letter("20261220-0900-问一下.md", "bob", ["alice"])
        self.letter("20261220-0910-大家看.md", "carol", ["alice", "bob"])
        self.scan_here()
        # bob mutes (his own push, another member's on this device): a warning of the member status kind.
        self.roster(lambda raw: parser.set_member_cell(raw, "bob", "已静音（2026-12-20）"))
        self.scan_here()
        record = self.store.read()["repos"][KEY]
        self.assertEqual(record["pending_warnings"], [CONTRACTS])
        self.assertEqual(record["warning_changes"][CONTRACTS]["member_status"], "bob")
        self.assertIn("成员状态 1 个", scanning.warning_line(KEY, record["warning_base"], record["last_sha"],
                                                       record["pending_warnings"], details=record["warning_changes"]))
        # Not reviewed yet: nothing changes (T17 control): everyone includes him, he is @mentioned, waited for.
        self.assertNotIn(KEY, self.store.read().get("muted", {}))
        self.assertNotIn("已静音", self.report())
        self.assertEqual(self.everyone(), ["bob", "carol", "dave"])
        self.assertEqual(self.mentioned(["bob", "carol"]), "@bob @carol")
        self.assertEqual(self.rows()["20261220-0910-大家看.md"]["readers_total"], 2)
        self.assertEqual(self.notices_of("member_muted"), [])
        # Reviewed: in effect, and said in the notices (three languages).
        self.ack_if_waiting()
        self.assertEqual(self.store.read()["muted"][KEY], ["bob"])
        said, = self.notices_of("member_muted")
        self.assertEqual([notices.render(said, lang)["text"].split(" ")[0] for lang in ("zh", "en", "ja")],
                         ["bob", "bob", "bob"])
        self.assertTrue(notices.render(said, "zh")["text"].startswith("bob 静音了群"))
        self.assertTrue(notices.render(said, "en")["text"].startswith("bob muted"))
        # What the AI reads (design §4.6): who is muted, in this group's report.
        self.assertIn("\n[bridge] 已静音：bob（不 @、不等回应，群里的决定视为同意）。\n", self.report())
        self.assertNotIn("你已静音本群", self.report())
        self.assertEqual(self.everyone(), ["carol", "dave"])
        self.assertEqual(self.mentioned(["bob", "carol"]), "@carol")
        self.assertEqual(self.mentioned(["bob"]), "")
        # What the AI reads before it sends (sendcli's summary, design §4.6): bob muted, not a default recipient.
        saved = dict(options=dict(to=None, type="提问", subject="", mention=True, reply_to=None, body_file=None,
                                  body="正文"), nonce="0" * 32, created=time.time())
        with patch("swall.bridgeupgrade._has_push", return_value=True):
            summary = sendcli._build(read_json(self.config), self.repo, self.store, saved, None)[0]
        self.assertEqual((summary["to"], summary["muted"]), (["carol", "dave"], ["bob"]))
        for lang, line in (("zh", "已静音（不在默认收件人） bob"), ("en", "Muted (not a default recipient) bob"),
                           ("ja", "ミュート中（既定の宛先外） bob")):
            out = StringIO()
            with redirect_stdout(out):
                sendcli._print(dict(summary, instructions=""), lang)
            self.assertIn(line, out.getvalue().splitlines())
        # Written to by name: allowed, and his receipt is on it; it does not wait for him.
        self.assertEqual(self.everyone(["bob"]), ["bob"])
        row = self.rows()["20261220-0910-大家看.md"]
        self.assertEqual((row["readers"], row["readers_total"], row["muted_readers"]), (["alice", "bob"], 1, ["bob"]))
        checked = self.store.read()["repos"][KEY]["checked_sha"]
        item = send.inbox_read_item(read_json(self.config), self.repo, checked, "20261220-0910-大家看.md",
                                    state=self.store.read())
        self.assertTrue(item["archives"])   # alice is the last one waited for
        self.assertFalse(send.inbox_read_item(read_json(self.config), self.repo, checked, "20261220-0910-大家看.md",
                                              state=None)["archives"])     # control: bob counted, as before
        # T19: a reply to his letter goes to him, the same in the history (the windows), the review window's preview
        # and the command line.
        row = self.rows()["20261220-0900-问一下.md"]
        self.assertEqual((row["reply_default"], row["reply_all_default"]), (["bob"], ["bob"]))
        queued = {item["filename"]: item for item in self.store.pending() if item["repo"] == KEY}
        preview = send.make_preview(self.repo, queued["20261220-0900-问一下.md"], "好", False, store=self.store)
        self.assertIn("\nto: bob\n", preview.text)
        text = self.writer.contracts("HEAD").decode()
        members = parser.membership(self.store.read(), KEY, text)
        reply = parser.parse_letter("20261220-0900-问一下.md", self.writer.blob(
            "HEAD", ".bridge/inbox/20261220-0900-问一下.md").decode(), members.roster)
        self.assertEqual(sendcli._recipients(members.everyone("alice"), reply, None, "alice", members), ["bob"])
        # A reply to all of carol's letter leaves the other muted recipient out.
        row = self.rows()["20261220-0910-大家看.md"]
        self.assertEqual(row["reply_all_default"], ["carol"])
        preview = send.make_preview(self.repo, queued["20261220-0910-大家看.md"], "好", True, store=self.store)
        self.assertIn("\nto: carol\n", preview.text)
        # Control: one who has left is refused, and a reply to their letter has no one to go to.
        self.letter("20261220-1000-再见.md", "dave", ["alice"])
        self.roster(lambda raw: parser.set_member_cell(raw, "dave", "已退出（2026-12-20）"))
        self.scan_here()
        self.ack_if_waiting()
        with self.assertRaises(ValueError):
            self.everyone(["dave"])
        self.assertEqual(self.rows()["20261220-1000-再见.md"]["reply_default"], [])
        item = next(i for i in self.store.pending() if i["filename"] == "20261220-1000-再见.md")
        with self.assertRaises(ValueError):
            send.make_preview(self.repo, item, "好", False, store=self.store)
        # bob unmutes: in effect at once, before the review (no harm in writing to him and waiting for him again).
        self.roster(lambda raw: parser.set_member_cell(raw, "bob", "Linux"))
        self.scan_here()
        self.assertEqual(self.store.read()["repos"][KEY]["pending_warnings"], [CONTRACTS])
        self.assertNotIn(KEY, self.store.read().get("muted", {}))
        self.assertEqual(self.everyone(), ["bob", "carol"])
        self.assertEqual(self.notices_of("member_unmuted"), [])   # said once reviewed
        self.ack_if_waiting()
        self.assertEqual(len(self.notices_of("member_unmuted")), 1)

    def test_t20_t21_t23_the_muted_member_gets_letters_with_no_reminders(self):
        self.letter("20261220-0900-早.md", "bob", ["alice"])
        launch = self.scan_here()
        self.assertEqual(self.queued(), ["20261220-0900-早.md"])
        launch.assert_called_once()   # control: a new letter brings the window up (no resident tray here)
        before = parser.roster_table(self.writer.contracts("HEAD").decode())["alice"][0]
        self.assertEqual(before, "Linux 台式机")
        # alice mutes: the card's three lines, the row of the roster before and after.
        preview = bridgeadmin.mute(self.config, self.store, KEY, True, lang="en")
        self.assertEqual(len(preview["lines"]), 3)
        self.assertIn("(1 letter waiting to be reviewed leaves the list)", preview["lines"][1])
        self.assertEqual(preview["row_before"], f"| alice | {before} |")
        self.assertRegex(preview["row_after"], r"^\| alice \| 已静音（\d{4}-\d{2}-\d{2}） \|$")
        done = bridgeadmin.mute(self.config, self.store, KEY, True, preview_hash=preview["preview_hash"])
        self.assertTrue(done["ok"] and done["muted"])
        state = self.store.read()
        self.assertEqual((state["muted"][KEY], state["mute_prev_cell"][KEY]), (["alice"], before))
        self.assertEqual(self.queued(), [])   # what waited leaves, as the card said
        self.assertEqual(state["quiet_names"][KEY], ["20261220-0900-早.md"])
        self.assertTrue(self.chat()["muted"])   # the chat card's title has the tag too
        report = self.report()
        self.assertIn("\n[bridge] 你已静音本群：信照收，不提醒、不算待办（上面的未读不是待办）。\n", report)
        self.assertNotIn("已静音：alice", report)
        # Her own push: no warning here, and the next scan keeps it in effect.
        self.letter("20261220-1000-中.md", "bob", ["alice", "carol"])
        launch = self.scan_here()
        state = self.store.read()
        self.assertEqual(state["repos"][KEY]["pending_warnings"], [])
        self.assertEqual(state["muted"][KEY], ["alice"])
        self.assertEqual(self.queued(), [])
        launch.assert_not_called()
        row = self.row()
        self.assertEqual((row["muted"], row["unread"], row["new"], row["pending"], row["band"]),
                         (True, 2, 0, 0, "muted"))
        self.assertTrue(self.rows()["20261220-1000-中.md"]["unread"])   # her own receipt: unread in the chat (U2)
        with patch("swall.scan.resident_notifications", lambda: True), patch("swall.desktop.is_running", lambda _: True):
            scanning.maybe_launch_ui(self.store, [self.repo], Mock())
        self.assertEqual(self.store.read()["scan_mail"], [])
        # A notice of the group: kept as read; the bell's count does not move.
        api = Api(read_json(self.config), self.store, config_path=self.config)
        unread = api.client_notices()["unread"]
        with self.store.edit() as live:
            notices.add(self.store, live, self.repo, "announcement", "例会改期")
        self.assertEqual(api.client_notices()["unread"], unread)
        # T23: the roster changed by another member: a warning, which reminds as ever (attention, the tray).
        self.roster(lambda raw: parser.invite_row(raw, "erin", platform="Linux"))
        launch = self.scan_here()
        record = self.store.read()["repos"][KEY]
        self.assertEqual(record["pending_warnings"], [CONTRACTS])
        launch.assert_called_once_with([KEY, "warning:" + record["last_sha"]])
        self.ack_if_waiting()
        # Unmuting: the cell from before comes back (the card shows it, it can be changed); in effect at once.
        preview = bridgeadmin.mute(self.config, self.store, KEY, False, lang="zh")
        self.assertEqual((preview["platform"], preview["lines"]), (before, [
            "静音期间到的信留在聊天里，算未读，不标新、不提醒；之后的新信照常提醒。"]))
        bridgeadmin.mute(self.config, self.store, KEY, False, preview_hash=preview["preview_hash"])
        self.assertNotIn(KEY, self.store.read()["muted"])
        self.assertNotIn(KEY, self.store.read().get("mute_prev_cell", {}))
        self.assertFalse(self.chat()["muted"])
        self.assertEqual(self.remote_cell("alice"), before)
        # T21: carol ticks an old letter; a new one comes. The new one waits; the old one does not come back.
        self.writer.run("pull", "--ff-only")
        old = (self.writer.repo / ".bridge/inbox/20261220-1000-中.md").read_bytes()
        self.publish(".bridge/inbox/20261220-1000-中.md", old.replace(b"- [ ] carol", b"- [x] carol"))
        self.letter("20261220-1100-晚.md", "bob", ["alice"])
        launch = self.scan_here()
        self.assertEqual(self.queued(), ["20261220-1100-晚.md"])
        launch.assert_called_once()
        row = self.row()
        self.assertEqual((row["muted"], row["unread"], row["new"]), (False, 3, 1))
        # Control: without the names kept (quiet_names), the old letters come back as waiting (a new commit, so that
        # the scan reads the letters again and does not take the quick way of a remote unchanged).
        with self.store.edit() as live:
            live["quiet_names"].pop(KEY)
        self.letter("20261220-1200-别处.md", "bob", ["carol"])
        self.scan_here()
        self.assertEqual(self.queued(), ["20261220-0900-早.md", "20261220-1000-中.md", "20261220-1100-晚.md"])

    def test_who_can_mute_and_the_preview_binds_the_cell(self):
        # Read-only: the backend says why (the menu and the command line alike), and refuses.
        api = Api(read_json(self.config), self.store, config_path=self.config)
        self.assertEqual((self.row()["can_mute"], self.row()["mute_reason"]), (True, None))
        self.assertEqual(bridgeadmin.can_mute(True, "active"), (False, "readonly"))
        self.assertEqual(bridgeadmin.can_mute(False, None), (False, "not_member"))
        self.assertEqual(bridgeadmin.can_mute(False, "departed"), (False, "departed"))
        self.assertEqual(bridgeadmin.can_mute(False, "not_joined"), (False, "not_joined"))
        self.assertEqual(bridgeadmin.can_mute(False, "muted"), (True, None))
        # Unmuting a group not muted, or muting twice: refused.
        with self.assertRaises(ValueError):
            bridgeadmin.mute(self.config, self.store, KEY, False)
        preview = api.client_mute_preview(KEY, True)
        self.assertTrue(preview["ok"])
        # The roster changed on the remote meanwhile: preview again.
        self.roster(lambda raw: parser.invite_row(raw, "erin", platform="Linux"))
        result = api.client_mute_confirm(KEY, True, preview["preview_hash"])
        self.assertFalse(result["ok"])
        self.scan_here()
        # Only on the roster reviewed here: with that change waiting for review, no preview either.
        self.assertFalse(api.client_mute_preview(KEY, True)["ok"])
        self.ack_if_waiting()
        preview = api.client_mute_preview(KEY, True)
        self.assertTrue(api.client_mute_confirm(KEY, True, preview["preview_hash"])["ok"])
        self.assertTrue(self.row()["muted"])
        with self.assertRaises(ValueError):
            bridgeadmin.mute(self.config, self.store, KEY, True)
        # Unmuting with another platform typed: the hash binds it (a typed one previewed is what goes out).
        typed = bridgeadmin.mute(self.config, self.store, KEY, False, "Linux 笔记本")
        other = bridgeadmin.mute(self.config, self.store, KEY, False)
        self.assertNotEqual(typed["preview_hash"], other["preview_hash"])
        with self.assertRaises(ValueError):
            bridgeadmin.mute(self.config, self.store, KEY, False, "Linux 笔记本", preview_hash=other["preview_hash"])
        typed = bridgeadmin.mute(self.config, self.store, KEY, False, "Linux 笔记本")
        bridgeadmin.mute(self.config, self.store, KEY, False, "Linux 笔记本", preview_hash=typed["preview_hash"])
        self.assertEqual(self.remote_cell("alice"), "Linux 笔记本")
        # The command line: the same card (its lines in the script's language), then the push.
        out = StringIO()
        with patch.object(main, "ROOT", self.config.parent), redirect_stdout(out):
            self.assertEqual(main.main(["mute", KEY]), 0)
        self.assertIn("每位成员要审一次这条名单改动。", out.getvalue())
        digest = re.search(r"预览哈希 ([0-9a-f]{64})", out.getvalue())[1]
        with patch.object(main, "ROOT", self.config.parent), redirect_stdout(StringIO()):
            self.assertEqual(main.main(["mute", KEY, "--confirm", digest]), 0)
        self.assertTrue(self.row()["muted"])
        # It refuses what the menu refuses: muting a muted group.
        with patch.object(main, "ROOT", self.config.parent), redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            self.assertNotEqual(main.main(["mute", KEY]), 0)

    def test_t26_a_history_row_of_the_older_reckoning_is_never_used(self):
        self.letter("20261220-0910-大家看.md", "carol", ["alice", "bob"])
        self.roster(lambda raw: parser.set_member_cell(raw, "bob", "已静音（2026-12-20）"))
        self.scan_here()
        self.ack_if_waiting()
        record = self.store.read()["repos"][KEY]
        cache = Path(tempfile.mkdtemp(dir=self.folder))
        muted = self.store.read()["muted"][KEY]

        def listed(**kw):
            history._cache.clear()
            history._body_cache.clear()
            history._objects.clear()
            rows = history.list_letters(self.repo, record, cache_dir=cache, **kw)["letters"]
            return next(r for r in rows if r["filename"] == "20261220-0910-大家看.md")

        self.assertEqual(history._CACHE_VERSION, 7)
        self.assertEqual(listed(muted=muted)["readers_total"], 1)
        path = history._cache_path(cache, KEY)

        def plant(version):
            saved = json.loads(path.read_text("utf-8"))
            saved["version"] = version
            for entry in saved["entries"].values():
                for row in entry["rows"]:
                    row["readers_total"] = 99
            path.write_text(json.dumps(saved), "utf-8")

        plant(7)   # control: a row of this version is taken as it is
        self.assertEqual(listed(muted=muted)["readers_total"], 99)
        plant(6)   # a row of version 6 is worked out again, by the rule of now
        self.assertEqual(listed(muted=muted)["readers_total"], 1)
        # The same commit with another set in effect is another reckoning too.
        plant(7)
        self.assertEqual(listed(muted=[])["readers_total"], 2)

    def test_marking_as_read_in_the_window_archives_without_waiting_for_a_muted_member(self):
        # T18 the way the window marks as read, one letter or several at once (webui.mark_read, mark_read_many: the
        # outbox, outbox._publish_reads): alice is the last one waited for, bob has muted; the tick archives the letter,
        # as the window said beforehand.
        names = ["20261220-0900-一封.md", "20261220-0901-两封.md", "20261220-0902-三封.md"]
        for name in names:
            self.letter(name, "carol", ["alice", "bob"])
        self.roster(lambda raw: parser.set_member_cell(raw, "bob", "已静音（2026-12-20）"))
        self.scan_here()
        self.ack_if_waiting()
        self.letter("20261220-0950-别处.md", "dave", ["carol"])   # a scan after the review makes the queue items anew
        self.scan_here()
        api = Api(read_json(self.config), self.store, config_path=self.config)
        said = {p["filename"]: p.get("archives") for p in api.drawer_data()["pending"] if p.get("kind") == "letter"}
        self.assertEqual([said.get(name) for name in names], [True, True, True])
        keys = {item["filename"]: self.store.item_key(item) for item in self.store.pending()}
        self.assertTrue(api.mark_read(keys[names[0]])["ok"])
        self.assertTrue(api.mark_read_many([keys[names[1]], keys[names[2]]])["ok"])
        with self.store.edit() as state:
            for row in state["outbox"].values():
                row["undo_until"] = row["next_attempt"] = 0   # their undo window over
        self.assertTrue(outbox.drain_group(read_json(self.config), self.repo, self.store, config_path=self.config))
        self.assertEqual(self.store.read()["outbox"], {})   # all three went out (each row leaves once pushed)
        self.writer.run("pull", "--ff-only")
        root = self.writer.repo / ".bridge"
        self.assertEqual([(root / "archive" / name).exists() for name in names], [True, True, True])
        self.assertEqual([(root / "inbox" / name).exists() for name in names], [False, False, False])

    def test_a_mute_another_member_pushed_for_me_waits_for_my_review(self):
        # T17 on the muted member's own device: carol (the writer's clone) pushes "alice 已静音". Until alice has
        # reviewed it nothing here is quiet: her letters wait, the window comes up, the resident tray has them.
        self.roster(lambda raw: parser.set_member_cell(raw, "alice", "已静音（2026-12-20）"))
        self.letter("20261220-0900-之后.md", "bob", ["alice"])
        launch = self.scan_here()
        record = self.store.read()["repos"][KEY]
        self.assertEqual(record["pending_warnings"], [CONTRACTS])
        self.assertEqual(record["warning_changes"][CONTRACTS].get("member_status"), "alice")
        state = self.store.read()
        self.assertEqual((state.get("muted", {}).get(KEY), state.get("quiet_names", {}).get(KEY)), (None, None))
        self.assertEqual(self.queued(), ["20261220-0900-之后.md"])
        launch.assert_called_once()
        self.assertFalse(self.row()["muted"])
        self.assertNotIn("你已静音本群", self.report())
        with self.store.edit() as live:
            live.pop("last_ui_launch", None)
            live["scan_mail"] = []
        with patch("swall.scan.resident_notifications", lambda: True), patch("swall.desktop.is_running", lambda _: True):
            scanning.maybe_launch_ui(self.store, [self.repo], Mock())
        self.assertEqual([json.loads(key)[1] for key in self.store.read()["scan_mail"]], ["20261220-0900-之后.md"])
        # Another letter while the change still waits: reminded all the same.
        self.letter("20261220-0910-还没审.md", "bob", ["alice"])
        self.scan_here().assert_called_once()
        self.assertEqual(self.queued(), ["20261220-0900-之后.md", "20261220-0910-还没审.md"])
        self.assertNotIn(KEY, self.store.read().get("muted", {}))
        # Reviewed: alice takes it as hers. From then on the group is muted here (what held it back was the review).
        self.ack_if_waiting()
        self.assertEqual(self.store.read()["muted"][KEY], ["alice"])
        self.letter("20261220-1000-审后.md", "bob", ["alice"])
        self.scan_here().assert_not_called()
        self.assertEqual(self.queued(), [])

    def test_a_farewell_and_a_reply_to_all_leave_a_muted_member_out(self):
        name = "20261220-0900-大家.md"
        self.letter(name, "carol", ["alice", "bob"])
        self.roster(lambda raw: parser.set_member_cell(raw, "bob", "已静音（2026-12-20）"))
        self.scan_here()
        self.ack_if_waiting()
        git, config = Git(self.repo["path"]), read_json(self.config)
        base = self.store.read()["repos"][KEY]["checked_sha"]
        # Leaving: the farewell goes to the others but bob, and alice's tick archives carol's letter (bob not waited
        # for). Control: as if nobody were muted, bob is written to and waited for.
        _, _, recipients, summary = farewell.plan(config, self.repo, git, base, "leave", state=self.store.read())
        self.assertEqual((recipients, name in summary["archived"]), (["carol", "dave"], True))
        _, _, recipients, summary = farewell.plan(config, self.repo, git, base, "leave", state=None)
        self.assertEqual((recipients, name in summary["archived"]), (["bob", "carol", "dave"], False))
        # The queue item's others for a reply to all (the review window's, webui._reply_all): not bob, once a scan has
        # made it anew.
        self.letter("20261220-1000-别处.md", "dave", ["carol"])
        self.scan_here()
        item = next(i for i in self.store.pending() if i["filename"] == name)
        self.assertEqual(item["parsed"]["active_to"], ["alice"])
        self.assertFalse(webui._reply_all(item, self.repo))

    def test_a_reply_to_my_own_letter_leaves_out_who_has_muted_since(self):
        # Design §4.3: one who has muted is not in "to" by default, a reply to my own letter too; when it went to
        # muted members only, to them (as a reply to a muted member's letter goes to them).
        both, only = "20261220-0900-我发的.md", "20261220-0901-只给他.md"
        self.letter(both, "alice", ["bob", "carol"])
        self.letter(only, "alice", ["bob"])
        self.roster(lambda raw: parser.set_member_cell(raw, "bob", "已静音（2026-12-20）"))
        self.scan_here()
        self.assertEqual(self.rows()[both]["reply_all_default"], ["bob", "carol"])   # control: not reviewed yet
        self.ack_if_waiting()
        rows = self.rows()
        self.assertEqual((rows[both]["reply_default"], rows[both]["reply_all_default"]), (["carol"], ["carol"]))
        self.assertEqual((rows[only]["reply_default"], rows[only]["reply_all_default"]), (["bob"], ["bob"]))
        # A letter of mine on its way (the outbox's, no scan has read it): the same rule, from the backend.
        api = Api(read_json(self.config), self.store, config_path=self.config)
        args = (KEY, ["bob", "carol"], "提问", "主题", "正文", False)
        preview = api.client_compose_preview(*args)
        self.assertTrue(api.client_compose_send(*args, preview["filename"], preview["sha256"], None,
                                                preview["status_sha256"]).get("queued"))
        row = self.rows()[preview["filename"]]
        self.assertEqual((row.get("send_pending"), row["reply_default"], row["reply_all_default"]),
                         (True, ["carol"], ["carol"]))

    def test_muting_and_unmuting_while_a_scan_of_the_group_runs(self):
        # The card confirmed while a scan is at the group's letters: that scan's end does not undo the mute with its
        # older roster, nor bring back what waited (no window comes up); an unmute the same way is not undone either.
        self.letter("20261220-0900-早.md", "bob", ["alice"])
        self.scan_here()
        self.assertEqual(self.queued(), ["20261220-0900-早.md"])
        original = scanning.Snapshot.letters

        def meanwhile(on, preview):
            pushed = []

            def letters(snapshot, *args, **kw):
                if not pushed:   # confirmed while this scan is at the group's letters
                    pushed.append(bridgeadmin.mute(self.config, self.store, KEY, on,
                                                   preview_hash=preview["preview_hash"]))
                yield from original(snapshot, *args, **kw)

            with patch.object(scanning.Snapshot, "letters", letters):
                launch = self.scan_here()
            self.assertTrue(pushed[0]["ok"])
            return launch

        preview = bridgeadmin.mute(self.config, self.store, KEY, True)
        self.letter("20261220-0910-又一封.md", "bob", ["alice"])   # the remote changed: the scan reads the letters
        meanwhile(True, preview).assert_not_called()
        state = self.store.read()
        self.assertEqual(state["muted"][KEY], ["alice"])
        self.assertEqual(state["quiet_names"][KEY], ["20261220-0900-早.md", "20261220-0910-又一封.md"])
        self.assertEqual(self.queued(), [])
        self.assertTrue(self.row()["muted"])
        # The next scan reads the push (its own: no warning) and leaves it so. (Until then the reviewed commit is the
        # one that scan checked, before the push: a card opened meanwhile says the member list changed.)
        self.scan_here().assert_not_called()
        self.assertEqual((self.store.read()["muted"][KEY], self.queued()), (["alice"], []))
        preview = bridgeadmin.mute(self.config, self.store, KEY, False)
        self.letter("20261220-1000-别处.md", "bob", ["carol"])
        meanwhile(False, preview)
        self.assertNotIn(KEY, self.store.read().get("muted", {}))
        self.assertFalse(self.row()["muted"])
        # Control: the next scan sees the same (nothing left for it to put right).
        self.letter("20261220-1100-晚.md", "bob", ["alice"])
        self.scan_here().assert_called_once()
        self.assertEqual(self.queued(), ["20261220-1100-晚.md"])

    def test_a_letter_marked_unread_here_stays_waiting_when_muting(self):
        # Marked as unread on this device, a letter waits as the user asked, muted or not, one in archive/ too (alice
        # was its last reader); the card does not count it as leaving. Control: one that only waits leaves.
        name, waiting = "20261220-0900-要再看.md", "20261220-0901-还在等.md"
        self.letter(name, "bob", ["alice"])
        self.letter(waiting, "bob", ["alice"])
        self.scan_here()
        item = next(i for i in self.store.pending() if i["filename"] == name)
        send.deliver(read_json(self.config), self.repo, self.store, item)
        self.letter("20261220-0950-别处.md", "bob", ["carol"])
        self.scan_here()
        self.writer.run("pull", "--ff-only")
        self.assertTrue((self.writer.repo / ".bridge" / "archive" / name).exists())
        api = Api(read_json(self.config), self.store, config_path=self.config)
        self.assertTrue(api.client_mark_unread(KEY, name)["ok"])
        self.assertEqual(self.queued(), [name, waiting])
        preview = bridgeadmin.mute(self.config, self.store, KEY, True, lang="en")
        self.assertEqual(preview["waiting"], 1)
        self.assertIn("(1 letter waiting to be reviewed leaves the list)", preview["lines"][1])
        bridgeadmin.mute(self.config, self.store, KEY, True, preview_hash=preview["preview_hash"])
        self.assertEqual(self.queued(), [name])
        self.letter("20261220-1000-再一封.md", "bob", ["carol"])
        self.scan_here()
        self.assertEqual(self.queued(), [name])

    def test_muting_takes_back_what_waits_for_a_running_session(self):
        # Two letters in one handoff file wait for a session: muted, both leave the queue, and no session gets them.
        # The mute holds the state's lock as they leave: taking it again would wait for itself until it gave up.
        for name in ("20261220-0900-早.md", "20261220-0901-午.md"):
            self.letter(name, "bob", ["alice"])
        self.scan_here()
        folder = self.store.data.parent
        delivery = session_inbox.deliver(self.store.data, folder, "handoff file")
        items = self.store.pending()
        for item in items:
            path = self.store.handoff_path(item)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("handoff file", encoding="utf-8")
        handoff.add_records(self.store, [(self.store.item_key(item), handoff.new_record(
            "claude-cli", {"outcome": "queued_for_session"}, at=time.time(), mode="running", delivery=delivery))
            for item in items])
        inbox = Path(session_inbox.inbox_dir(self.store.data))
        self.assertEqual((len(items), [p.name for p in inbox.iterdir()]), (2, [delivery]))   # control: it waits
        with patch("swall.state.MUTEX_WAIT", 0.5):
            self.assertTrue(self.mute_here()["ok"])
        self.assertEqual(self.queued(), [])
        self.assertEqual(session_inbox.claim(self.store.data, folder, "some-session"), [])
        rows = [r for records in self.store.read()["handoffs"].values() for r in records]
        self.assertEqual([(r["outcome"], r["code"]) for r in rows], [("unclaimed", "withdrawn")] * 2)
        self.assertFalse(any(self.store.handoff_path(item).exists() for item in items))

    def test_a_letter_of_muted_days_is_never_new_in_the_chat_card(self):
        self.mute_here()
        name = "20261220-0900-静音时.md"
        self.letter(name, "bob", ["alice"])
        self.scan_here()

        def view(filename):
            row = self.rows()[filename]
            return row["folder"], row["unread"], row["seen"], row.get("quiet")

        self.assertEqual(view(name), ("inbox", True, True, True))
        self.mute_here(False)
        self.assertEqual(view(name), ("inbox", True, True, True))   # once unmuted too
        self.assertEqual(self.row()["new"], 0)
        # Control: one that comes after unmuting is new.
        self.letter("20261220-1000-之后.md", "bob", ["alice"])
        self.scan_here()
        self.assertEqual(view("20261220-1000-之后.md"), ("inbox", True, False, None))
        self.assertEqual(self.row()["new"], 1)

    def test_the_card_confirmed_after_midnight_pushes_the_day_previewed(self):
        # The preview's hash binds the cell, its date too (UTC): confirmed the next day, it is still the one previewed.
        preview = bridgeadmin.mute(self.config, self.store, KEY, True)
        with patch("swall.bridgeadmin.datetime") as clock:
            clock.now.return_value = datetime.now(timezone.utc) + timedelta(days=1)
            done = bridgeadmin.mute(self.config, self.store, KEY, True, preview_hash=preview["preview_hash"])
        self.assertTrue(done["ok"])
        self.assertEqual(self.remote_cell("alice"), preview["cell"])
        self.assertRegex(preview["cell"], r"^已静音（\d{4}-\d{2}-\d{2}）$")


class TwoDevicesTests(TwoMembersTests):
    """alice and bob each on a device of their own, carol's pushes from the writer's clone: alice mutes, bob writes to
    everyone and to alice by name, alice answers, alice unmutes, bob ticks an old letter. At each step what each side
    sees."""

    def reviewed(self, config_path, store):
        self.scan_as(config_path, store)
        record = store.read()["repos"][KEY]
        if record.get("pending_warnings"):
            ack(store, KEY, record["last_sha"])

    def group(self, config_path):
        return next(r for r in read_json(config_path)["repos"] if r["key"] == KEY)

    def write(self, config_path, store, recipients, reply_to=None):
        """A letter written in the chat card: previewed, then pushed from that device (send.deliver_compose)."""
        config, repo = read_json(config_path), self.group(config_path)
        kind = "回复" if reply_to else "提问"
        preview = send.compose_preview(config, repo, store, list(recipients), kind, "", "正文", True, reply_to=reply_to)
        send.deliver_compose(config, repo, store, list(recipients), kind, "", "正文", True, preview["filename"],
                             preview["sha256"], reply_to=reply_to, expected_status_sha256=preview["status_sha256"],
                             gh_runner=Mock(return_value=b"{}"))
        return preview

    def to_everyone(self, config_path, store):
        return send.compose_preview(read_json(config_path), self.group(config_path), store, ["全体"], "提问", "",
                                    "正文", True)["to"]

    def queued(self, store):
        return sorted(item["filename"] for item in store.pending() if item["repo"] == KEY)

    def rows(self, config_path, store):
        return {row["filename"]: row for row in Api(read_json(config_path), store, config_path=config_path)
                .chat_data(KEY)["messages"]}

    def test_alice_mutes_bob_writes_alice_answers_alice_unmutes(self):
        preview = bridgeadmin.create_bridge(self.config, self.store, KEY)
        bridgeadmin.create_bridge(self.config, self.store, KEY, preview_hash=preview["preview_hash"])
        self.writer.run("pull", "--ff-only")
        self.publish(CONTRACTS, parser.invite_row(parser.invite_row(self.writer.contracts("HEAD"), "bob",
                                                                    platform="Linux"), "carol", platform="Mac"))
        self.reviewed(self.config, self.store)
        self.who = "bob"
        groupadmin.add_group(self.b_config, self.b_store, "acme/chat", workdir=self.work.repo)
        self.reviewed(self.b_config, self.b_store)
        # alice mutes.
        self.who = "alice"
        preview = bridgeadmin.mute(self.config, self.store, KEY, True)
        bridgeadmin.mute(self.config, self.store, KEY, True, preview_hash=preview["preview_hash"])
        self.assertTrue(parser.muted_here(self.store.read(), KEY, "alice"))
        # bob: reviewed, alice is not part of everyone; before, she is (another member's mute waits for review).
        self.who = "bob"
        self.scan_as(self.b_config, self.b_store)
        self.assertEqual(self.to_everyone(self.b_config, self.b_store), ["alice", "carol"])
        self.reviewed(self.b_config, self.b_store)
        self.assertEqual(self.to_everyone(self.b_config, self.b_store), ["carol"])
        everyone = self.write(self.b_config, self.b_store, ["全体"])
        self.assertEqual(everyone["to"], ["carol"])
        named = self.write(self.b_config, self.b_store, ["alice"])["filename"]
        self.writer.run("pull", "--ff-only")
        old = "20261220-0900-旧信.md"
        self.publish(f".bridge/inbox/{old}", "---\nfrom: carol\nto: alice, bob\ntype: 提问\n---\n正文\n\n## 已读确认\n"
                                            "- [ ] alice\n- [ ] bob\n".encode())
        # alice: the letters come and show, none waits; the one to her by name is unread in the chat.
        self.who = "alice"
        self.reviewed(self.config, self.store)
        self.assertEqual(self.queued(self.store), [])
        rows = self.rows(self.config, self.store)
        self.assertTrue(rows[named]["unread"])
        self.assertEqual(rows[named]["reply_default"], ["bob"])
        self.assertIn(everyone["filename"], rows)
        # alice answers bob: it goes to bob, and waits there as any letter.
        answer = self.write(self.config, self.store, rows[named]["reply_default"], reply_to=named)
        self.who = "bob"
        self.reviewed(self.b_config, self.b_store)
        self.assertIn(answer["filename"], self.queued(self.b_store))
        # alice unmutes: at once on her device and on bob's, before bob has reviewed it.
        self.who = "alice"
        preview = bridgeadmin.mute(self.config, self.store, KEY, False)
        bridgeadmin.mute(self.config, self.store, KEY, False, preview_hash=preview["preview_hash"])
        self.who = "bob"
        self.scan_as(self.b_config, self.b_store)
        self.assertEqual(self.to_everyone(self.b_config, self.b_store), ["alice", "carol"])
        # bob ticks the old letter: it does not come back on alice's device, not as new either.
        config, repo = read_json(self.b_config), self.group(self.b_config)
        sha = self.b_store.read()["repos"][KEY]["checked_sha"]
        item = send.inbox_read_item(config, repo, sha, old, state=self.b_store.read())
        self.assertFalse(item["archives"])   # alice is waited for again
        send.deliver_inbox_read(config, repo, self.b_store, item, lang="zh")
        self.who = "alice"
        self.reviewed(self.config, self.store)
        self.assertEqual(self.queued(self.store), [])
        row, = Api(read_json(self.config), self.store, config_path=self.config).drawer_data()["groups"]
        self.assertEqual((row["muted"], row["new"]), (False, 0))
        self.assertGreaterEqual(row["unread"], 2)

    def test_a_member_joining_reviews_a_mute_already_there(self):
        # T17 for one who joins later: alice's mute is in the roster bob's first review takes in. Before that review
        # bob writes to her and waits for her (nothing reviewed yet); after it, not.
        preview = bridgeadmin.create_bridge(self.config, self.store, KEY)
        bridgeadmin.create_bridge(self.config, self.store, KEY, preview_hash=preview["preview_hash"])
        self.writer.run("pull", "--ff-only")
        self.publish(CONTRACTS, parser.invite_row(parser.invite_row(self.writer.contracts("HEAD"), "bob",
                                                                    platform="Linux"), "carol", platform="Mac"))
        self.reviewed(self.config, self.store)
        self.who = "alice"
        preview = bridgeadmin.mute(self.config, self.store, KEY, True)
        bridgeadmin.mute(self.config, self.store, KEY, True, preview_hash=preview["preview_hash"])
        self.who = "bob"
        groupadmin.add_group(self.b_config, self.b_store, "acme/chat", workdir=self.work.repo)
        self.scan_as(self.b_config, self.b_store)
        record = self.b_store.read()["repos"][KEY]
        self.assertTrue(record["pending_warnings"])
        self.assertNotIn(KEY, self.b_store.read().get("muted", {}))
        text = Git(self.group(self.b_config)["path"]).contracts(record["last_sha"]).decode()
        self.assertIn("已静音", parser.roster_table(text)["alice"][0])   # listed, not in effect yet
        self.assertEqual(parser.membership(self.b_store.read(), KEY, text).everyone("bob"), ["alice", "carol"])
        self.reviewed(self.b_config, self.b_store)
        self.assertEqual(self.b_store.read()["muted"][KEY], ["alice"])
        self.assertEqual(self.to_everyone(self.b_config, self.b_store), ["carol"])


def load_tests(loader, standard_tests, pattern):
    """The tests defined in this module, not the ones MuteWalkTests inherits from its fixture class."""
    suite = unittest.TestSuite()
    for case in (RosterTests, RemindTests):
        suite.addTests(loader.loadTestsFromTestCase(case))
    for case in (MuteWalkTests, TwoDevicesTests):   # without what their fixture classes define
        suite.addTests(case(name) for name in sorted(vars(case)) if name.startswith("test_"))
    return suite


if __name__ == "__main__":
    unittest.main()
