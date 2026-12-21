"""Whether a group's repository is public (swall.repoinfo): what each answer of GitHub gives, what is kept and for
which repositories, the one notice when a repository turns public, and the follow-up that looks a repository up at
the next scan when it is not known yet. gh is a fake: its answer to repos/<owner>/<name> in the six forms of the
design (private true, false or missing; visibility internal; true then false; visibility without private)."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import main
from swall import backends, bridgeadmin, groupadmin, i18n, invites, notices, repoinfo
from swall.gitio import Git
from swall.state import Store, read_json, write_json
from swall.webui import Api
from tests.test_groupadmin import GroupAdminFixture, KEY


class ExposureTests(unittest.TestCase):
    def test_visibility_decides_else_private_else_unknown(self):
        for info, expected in (
                ({"private": True}, "private"),
                ({"private": False}, "public"),
                ({}, "unknown"),                                          # the fake answers of the older tests
                ({"private": True, "visibility": "internal"}, "internal"),
                ({"visibility": "public"}, "public"),                     # visibility without private
                ({"visibility": "private"}, "private"),
                ({"visibility": "public", "private": True}, "public"),    # visibility only, when it is there
                ({"visibility": "secret", "private": False}, "unknown"),  # a value not known here
                ({"visibility": 1, "private": False}, "unknown"),
                ({"private": "false"}, "unknown"),
                (None, "unknown")):
            with self.subTest(info=info):
                self.assertEqual(repoinfo.repo_exposure(info), expected)
                if isinstance(info, dict):
                    state = {}
                    repoinfo.remember_repo(state, KEY, info, now=5)
                    # What is kept reads back the same, whatever came.
                    self.assertEqual(repoinfo.exposure(state, KEY.upper()), expected)
                    self.assertEqual(set(state["repo_info"][KEY.casefold()]), {"private", "visibility", "checked_at"})

    def test_turning_public_is_said_only_after_known_private_or_internal(self):
        for before, after, flipped in (
                (None, {"private": False}, False),                       # the first answer is only the baseline
                ({"private": True}, {"private": False}, True),
                ({"visibility": "internal"}, {"visibility": "public"}, True),
                ({}, {"private": False}, False),                         # unknown before: no known change
                ({"private": False}, {"private": False}, False),
                ({"private": False}, {"private": True}, False),          # back to private: the tag goes, nothing said
                ({"private": True}, {"private": True}, False)):
            with self.subTest(before=before, after=after):
                state = {}
                if before is not None:
                    repoinfo.remember_repo(state, KEY, before)
                self.assertIs(repoinfo.remember_repo(state, KEY, after), flipped)

    def test_nothing_known_without_a_repository(self):
        self.assertEqual(repoinfo.exposure({}, KEY), "unknown")
        self.assertEqual(repoinfo.exposure({"repo_info": {KEY.casefold(): {"private": False}}}, ""), "unknown")
        self.assertFalse(repoinfo.known({"repo_info": {}}, KEY))
        self.assertFalse(repoinfo.known({}, None))


class LookupTests(unittest.TestCase):
    """groupadmin._lookup with a store keeps the answer for the groups that are added, and says a turn to public once."""

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name) / "data")
        self.repo = dict(key=KEY, github=KEY, label="chat", me="bob", scope="bridge", path="x", branch="main")
        self.config = dict(repos=[self.repo])
        self.answer = {}

    def lookup(self, answer, config=None):
        self.answer = answer
        body = dict(full_name=KEY, permissions=dict(push=True), **answer)
        return groupadmin._lookup(self.config if config is None else config, KEY, lambda argv: json.dumps(body),
                                  store=self.store)

    def public_notices(self):
        return [row for row in self.store.read()["notices"] if row["kind"] == "repo_public"]

    def first_answer(self, answer, expected):
        self.assertEqual(self.lookup(answer)[1], dict(full_name=KEY, permissions=dict(push=True), **answer))
        self.assertEqual(repoinfo.exposure(self.store.read(), KEY), expected)
        self.assertEqual(self.public_notices(), [])   # the first answer is only the baseline

    # The six answers of a fake gh (design 8.1), one test each; the fifth, true then false, is the next but four.
    def test_gh_private_true(self):
        self.first_answer({"private": True}, "private")

    def test_gh_private_false(self):
        self.first_answer({"private": False}, "public")

    def test_gh_private_missing(self):
        self.first_answer({}, "unknown")                  # not tagged, nothing held back (BridgeTests)

    def test_gh_visibility_internal(self):
        self.first_answer({"private": True, "visibility": "internal"}, "internal")

    def test_gh_visibility_without_private(self):
        self.first_answer({"visibility": "public"}, "public")

    def test_gh_true_then_false_says_it_once_and_shows_in_every_language(self):
        self.lookup({"private": True})
        self.assertEqual(self.public_notices(), [])   # the first answer is the baseline
        self.lookup({"private": False})
        self.lookup({"private": False})
        row, = self.public_notices()
        self.assertEqual((row["key"], row["label"], row["title"]), (KEY, "chat", "仓库已变为公开"))
        self.assertEqual(row["params"], {"repo": KEY, "n": 1})
        self.assertIn("1 个群的信件", row["text"])
        shown = notices.render(row, "en")
        self.assertEqual(shown["title"], "Repository is now public")
        self.assertIn(f"{KEY} is now a public repository", shown["text"])
        self.assertIn("of its 1 group,", shown["text"])
        self.assertIn("公開リポジトリになりました", notices.render(row, "ja")["text"])
        self.assertEqual(notices.pop_notice(self.store), row["text"])
        self.lookup({"private": True})
        self.lookup({"private": False})   # private again, then public again: a new turn, said again
        self.assertEqual(len(self.public_notices()), 2)

    def test_do_not_disturb_does_not_hold_it_back(self):
        backends.update_setting(self.store.data, "reminder_mode", "dnd")
        backends.update_group_setting(self.store.data, "group_reminder_modes", KEY, lambda _: "dnd")
        self.lookup({"private": True})
        with self.store.edit() as state:   # positive control: another kind is held back
            notices.add(self.store, state, self.repo, "member_joined", "ann 已加入群 chat")
        self.lookup({"private": False})
        row, = self.public_notices()
        self.assertEqual(self.store.read()["notice_tray"], [row["id"]])
        self.assertEqual(notices.pop_notice(self.store), row["text"])
        self.assertIsNone(notices.pop_notice(self.store))
        self.assertEqual(sum(not r["read"] for r in self.store.read()["notices"]), 2)   # both on the bell

    def test_a_lookup_that_cannot_keep_the_answer_still_answers(self):
        # Keeping it is only a record: with the state lock held elsewhere (TimeoutError) or a failed write, the
        # leave, invite, send or admin check that looked the repository up goes on; the next lookup keeps it.
        self.lookup({"private": True})
        with patch.object(self.store, "edit", side_effect=TimeoutError("lock")):
            self.assertEqual(self.lookup({"private": False})[0], KEY)
        self.assertEqual(repoinfo.exposure(self.store.read(), KEY), "private")   # not kept that time
        self.assertEqual(self.public_notices(), [])
        self.lookup({"private": False})                                           # positive control
        self.assertEqual(repoinfo.exposure(self.store.read(), KEY), "public")
        self.assertEqual(len(self.public_notices()), 1)                           # the turn is still said, once

    def test_a_repository_without_a_group_is_left_alone(self):
        self.lookup({"private": False}, config=dict(repos=[]))
        self.assertFalse(self.store.data.exists())   # a check before joining writes nothing
        self.lookup({"private": True}, config=dict(repos=[dict(self.repo, github="acme/other", key="acme/other")]))
        self.assertFalse(self.store.data.exists())
        self.lookup({"private": True})                # positive control
        self.assertTrue(repoinfo.known(self.store.read(), KEY))

    def test_the_same_answer_is_not_written_again_within_the_hour(self):
        self.lookup({"private": True})
        written = self.store.path.stat().st_mtime_ns
        kept = self.store.read()["repo_info"][KEY.casefold()]
        self.lookup({"private": True})
        self.assertEqual(self.store.read()["repo_info"][KEY.casefold()], kept)   # nothing new: no write
        self.assertEqual(self.store.path.stat().st_mtime_ns, written)
        with self.store.edit() as state:   # an hour later the same answer refreshes checked_at
            state["repo_info"][KEY.casefold()]["checked_at"] -= repoinfo.RECHECK
        self.lookup({"private": True})
        self.assertGreater(self.store.read()["repo_info"][KEY.casefold()]["checked_at"], kept["checked_at"])
        self.lookup({"private": False})                # a change is written at once, and said
        self.assertEqual(len(self.public_notices()), 1)

    def test_two_groups_in_one_repository_are_counted(self):
        second = dict(self.repo, key=KEY.lower(), label="chat2")
        config = dict(repos=[self.repo, second])
        self.lookup({"private": True}, config)
        self.lookup({"private": False}, config)
        row, = self.public_notices()
        self.assertEqual(row["params"]["n"], 2)
        self.assertIn("of its 2 groups,", notices.render(row, "en")["text"])


class FollowUpTests(unittest.TestCase):
    """A repository whose visibility is not known yet is looked up at the next scan, not at the next half day."""

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.store = Store(root / "data")
        self.path = root / "config.json"
        self.repo = dict(key=KEY, github=KEY, label="chat", me="bob", scope="bridge", path=str(root / "clone"),
                         branch="main")
        write_json(self.path, dict(repos=[self.repo]))
        self.now = time.time()
        with self.store.edit() as state:   # queried in this very slot, and tried more than INTERVAL ago
            state["query_dates"] = {KEY: invites.query_slot(self.now)}
            state["invite_checks"] = {KEY: self.now - invites.INTERVAL - 1}

    def follow(self):
        calls = []

        def lookup(config, key, runner, **kw):
            calls.append(key)
            raise RuntimeError("stop here")
        with patch.object(groupadmin, "_lookup", side_effect=lookup):
            try:
                invites.follow_up(self.path, read_json(self.path), self.repo, self.store, lambda argv: b"",
                                  now=self.now)
            except RuntimeError:
                pass
        return calls

    def test_unknown_is_due_now_known_waits_for_its_slot(self):
        self.assertEqual(self.follow(), [KEY])
        self.assertEqual(self.follow(), [])   # the attempt was just made: INTERVAL still holds when offline
        with self.store.edit() as state:
            state["invite_checks"][KEY] = self.now - invites.INTERVAL - 1
            repoinfo.remember_repo(state, KEY, {"private": True})
        self.assertEqual(self.follow(), [])   # positive control: known, and this slot was queried

    def test_due_rule(self):
        today = invites.query_slot(self.now)
        state = dict(query_dates={KEY: today}, invite_checks={KEY: self.now - invites.INTERVAL})
        self.assertTrue(invites._due(state, KEY, self.now, today, KEY))
        self.assertFalse(invites._due(state, KEY, self.now, today))          # without the repository: as before
        self.assertFalse(invites._due(dict(state, invite_checks={KEY: self.now - 1}), KEY, self.now, today, KEY))
        repoinfo.remember_repo(state, KEY, {})
        self.assertFalse(invites._due(state, KEY, self.now, today, KEY))     # unknown kept is known: no re-ask


class AnsweringFixture(GroupAdminFixture):
    """Git for real; gh's answer to repos/<owner>/<name> gets the fields of self.answer."""

    def setUp(self):
        super().setUp()
        self.answer = {}
        github = self.gh.side_effect

        def gh(argv, *, timeout, tools=None):
            output = github(argv, timeout=timeout, tools=tools)
            if argv[1:] == ["api", argv[2]] and argv[2].casefold() == "repos/" + KEY.casefold():
                return json.dumps(dict(json.loads(output), **self.answer)).encode()
            return output
        self.gh.side_effect = gh


class CheckTests(AnsweringFixture):
    """The check before joining and the join itself."""

    def test_the_check_says_what_github_said_and_writes_nothing(self):
        for answer, expected in (({"private": False}, "public"), ({"visibility": "internal"}, "internal"),
                                 ({}, "unknown"), ({"private": True}, "private")):
            with self.subTest(answer=answer):
                self.answer = answer
                self.assertEqual(self.add(dry_run=True)["exposure"], expected)
        self.assertFalse(self.store.data.exists())

    def test_joining_sets_the_baseline_and_a_later_turn_is_said_once(self):
        self.answer = {"private": True}
        joined = self.add()
        self.assertEqual((joined["status"], joined["exposure"]), ("已加入", "private"))
        self.assertEqual(repoinfo.exposure(self.store.read(), KEY), "private")
        self.answer = {"private": False}
        again = self.add(dry_run=True)
        self.assertEqual((again["code"], again["exposure"]), ("already_added", "public"))
        self.add(dry_run=True)
        kinds = [row["kind"] for row in self.store.read()["notices"]]
        self.assertEqual(kinds.count("repo_public"), 1)
        self.assertEqual(repoinfo.exposure(self.store.read(), KEY), "public")

    def test_the_command_line_says_it_next_to_the_json(self):
        lang = main._script_language(self.store)
        for answer, note in (({"private": False}, i18n.t("grp_exposure_public", lang)),
                             ({"visibility": "internal"}, i18n.t("grp_exposure_internal", lang)),
                             ({}, None), ({"private": True}, None)):
            with self.subTest(answer=answer):
                self.answer = answer
                out = StringIO()
                with redirect_stdout(out):
                    self.assertEqual(main.main(["add-group", KEY, "--dry-run"], config=read_json(self.config),
                                               store=self.store), 0)
                self.assertEqual(json.loads(out.getvalue()).get("exposure_note"), note)


class BridgeTests(AnsweringFixture):
    """A new bridge in a public repository is pushed only once the user has ticked that he knows."""

    @staticmethod
    def seed_files(root):
        (root / "project.txt").write_bytes(b"project")

    def create(self, **kw):
        return bridgeadmin.create_bridge(self.config, self.store, KEY, **kw)

    def assert_nothing_pushed(self):
        self.assertEqual(Git(self.origin).text("rev-parse", "main"), self.tip)
        self.assertEqual(self.config.read_bytes(), self.before)

    def test_a_public_repository_is_pushed_only_with_the_tick(self):
        self.answer = {"private": False}
        preview = self.create()
        self.assertEqual((preview["exposure"], preview["public_ack"]), ("public", True))
        for ok in (None, False):
            with self.subTest(public_ok=ok), self.assertRaises(ValueError) as raised:
                self.create(preview_hash=preview["preview_hash"], public_ok=ok)
            self.assertEqual(raised.exception.ui_code, "public_ack_required")
        self.assert_nothing_pushed()
        api = Api(read_json(self.config), self.store, config_path=self.config)
        refused = api.client_create_bridge_confirm(KEY, preview["preview_hash"])
        self.assertEqual((refused["ok"], refused["code"]), (False, "public_ack_required"))
        self.assertFalse(api.client_create_bridge_confirm(KEY, preview["preview_hash"], True, None, 1)["ok"])
        self.assert_nothing_pushed()
        created = api.client_create_bridge_confirm(KEY, preview["preview_hash"], True, None, True)
        self.assertEqual(created["code"], "created", created)
        self.assertEqual(repoinfo.exposure(self.store.read(), KEY), "public")   # the baseline
        self.assertNotIn("repo_public", [row["kind"] for row in self.store.read()["notices"]])

    def test_the_tick_and_the_visibility_are_bound_by_the_preview_hash(self):
        self.answer = {"private": False}
        preview = self.create()
        options = read_json(bridgeadmin._receipt(self.store, "create", KEY))["options"]
        self.assertEqual((options["exposure"], options["public_ack"]), ("public", True))   # what the hash binds
        changes = {path: (b"000000", b"100644", text.encode()) for path, text in preview["files"].items()}
        self.assertEqual(bridgeadmin._preview(options, changes)["preview_hash"], preview["preview_hash"])   # control
        for field, value in (("public_ack", False), ("exposure", "private")):
            with self.subTest(field=field):
                self.assertNotEqual(bridgeadmin._preview(dict(options, **{field: value}), changes)["preview_hash"],
                                    preview["preview_hash"])

    def test_a_repository_that_changed_since_the_preview_is_previewed_again(self):
        for before, after in (({"private": True}, {"private": False}), ({"private": False}, {"private": True}),
                              ({}, {"private": False})):
            with self.subTest(before=before, after=after):
                self.answer = before
                preview = self.create()
                self.answer = after
                with self.assertRaisesRegex(ValueError, "预览哈希不符"):
                    self.create(preview_hash=preview["preview_hash"], public_ok=True)
                self.assert_nothing_pushed()

    def test_private_internal_and_unknown_need_no_tick(self):
        for answer, expected in (({"visibility": "internal"}, "internal"), ({"private": True}, "private")):
            self.answer = answer
            preview = self.create()
            self.assertEqual((preview["exposure"], preview["public_ack"]), (expected, False))
        self.answer = {}
        preview = self.create()
        self.assertEqual((preview["exposure"], preview["public_ack"]), ("unknown", False))
        self.assertEqual(self.create(preview_hash=preview["preview_hash"])["code"], "created")

    def test_the_command_line_says_it_and_takes_the_tick(self):
        self.answer = {"private": False}
        lang = main._script_language(self.store)
        out = StringIO()
        with patch.object(main, "ROOT", self.config.parent), redirect_stdout(out):
            self.assertEqual(main.main(["create-bridge", KEY, "--platform", "Linux"]), 0)
        printed = out.getvalue()
        self.assertIn(i18n.t("grp_exposure_public", lang), printed)
        self.assertIn(i18n.t("grp_public_ok_hint", lang), printed)
        digest = printed.split()[-1]
        with patch.object(main, "ROOT", self.config.parent), redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            self.assertEqual(main.main(["create-bridge", KEY, "--confirm", digest]), 1)
        self.assert_nothing_pushed()
        out = StringIO()
        with patch.object(main, "ROOT", self.config.parent), redirect_stdout(out):
            self.assertEqual(main.main(["create-bridge", KEY, "--confirm", digest, "--public-ok"]), 0)
        self.assertEqual(json.loads(out.getvalue())["code"], "created")


if __name__ == "__main__":
    unittest.main()
