"""A public repository is said where a letter is sent and where a session starts: the window's send preview, the
assistant's send preview (send --body-stdin) and the session report. What is said comes from the last lookup
(repoinfo); the assistant's preview looks the repository up itself, so a repository that turns public between its
preview and its confirmation asks for a new preview."""
from contextlib import redirect_stdout
from io import StringIO
import json
from unittest.mock import Mock, patch

from main import entry
from swall import i18n, repoinfo, scan
from tests.test_outbox import GROUP, OutboxFixture


class PublicSendTests(OutboxFixture):
    def setUp(self):
        super().setUp()
        self.repo.update(label="Orchard", scope="bridge", workdir=str(self.folder))
        self.answer = {}
        self.gh = Mock(side_effect=lambda argv: json.dumps(
            dict(full_name=GROUP, permissions=dict(push=True), **self.answer)))
        self.lang = i18n.current(self.store.data)

    def cli(self, *args, code=0, human=False):
        argv = ["send", "--group", GROUP, "--body-stdin", *args]
        if not human:
            argv.append("--json")
        output = StringIO()
        with redirect_stdout(output), patch("sys.stdin", StringIO("Fruit")):
            actual = entry(argv, store=self.store, config=self.config, gh_runner=self.gh)
        self.assertEqual(actual, code, output.getvalue())
        return output.getvalue() if human else json.loads(output.getvalue())

    def confirm(self, digest, code=0):
        output = StringIO()
        with redirect_stdout(output):
            actual = entry(["send", "--confirm", digest, "--json"], store=self.store, config=self.config,
                           gh_runner=self.gh)
        self.assertEqual(actual, code, output.getvalue())
        return json.loads(output.getvalue())

    def keep(self, answer):
        with self.store.edit() as state:
            repoinfo.remember_repo(state, GROUP, answer)

    def test_the_window_preview_says_what_was_last_looked_up(self):
        for answer, expected in (({"private": False}, "public"), ({"private": True}, "private"),
                                 ({"visibility": "internal"}, "internal")):
            with self.subTest(answer=answer):
                self.keep(answer)
                preview = self.api.client_compose_preview(GROUP, ["Fern"], "提问", "", "Fruit", False)
                self.assertEqual((preview["ok"], preview["exposure"]), (True, expected))
        self.gh.assert_not_called()   # no network call for the window's preview

    def test_a_group_never_looked_up_is_unknown(self):
        preview = self.api.client_compose_preview(GROUP, ["Fern"], "提问", "", "Fruit", False)
        self.assertEqual(preview["exposure"], "unknown")

    def test_the_assistant_preview_says_public_in_its_summary(self):
        line = i18n.t("send_public", self.lang)
        self.answer = {"private": False}
        preview = self.cli()
        self.assertEqual((preview["exposure"], preview["exposure_note"]), ("public", line))   # --json: in words
        self.assertIn(line, self.cli(human=True).splitlines())
        for answer in ({"private": True}, {}, {"visibility": "internal"}):   # positive control: said only when public
            with self.subTest(answer=answer):
                self.answer = answer
                self.assertNotIn(line, self.cli(human=True))
                self.assertNotIn("exposure_note", self.cli())

    def test_turning_public_after_the_assistant_preview_asks_for_a_new_one(self):
        self.answer = {"private": True}
        preview = self.cli()
        self.assertEqual(preview["exposure"], "private")
        self.answer = {"private": False}
        refused = self.confirm(preview["preview_hash"], code=1)
        self.assertFalse(refused["ok"])
        self.assertFalse(self.store.read()["outbox"])
        kinds = [row["kind"] for row in self.store.read()["notices"]]
        self.assertEqual(kinds, ["repo_public"])
        again = self.cli()
        self.assertEqual(again["exposure"], "public")
        self.assertTrue(self.confirm(again["preview_hash"])["ok"])   # positive control: a fresh preview goes

    def test_the_session_report_says_public_once_known(self):
        line = "[bridge] " + i18n.t("session_public", self.lang)
        repo = dict(self.repo, scope="repo")
        self.assertNotIn(line, scan.session_report(self.config, repo, self.store, gh_runner=self.gh))
        self.keep({"private": True})
        self.assertNotIn(line, scan.session_report(self.config, repo, self.store, gh_runner=self.gh))
        self.keep({"private": False})
        lines = scan.session_report(self.config, repo, self.store, gh_runner=self.gh).splitlines()
        self.assertEqual(lines.count(line), 1)
        # Right under the group's first line (the user and the letters waiting), before what to do next.
        self.assertEqual(lines.index(line), 1)
        self.assertTrue(lines[0].startswith("[bridge] " + i18n.t("session_inbox", self.lang, me="Wren", unread=0,
                                                                  errors=0, label="")[:6]))
