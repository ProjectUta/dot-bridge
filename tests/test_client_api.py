import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import main
from swall import health, verdict, webui
from swall.state import Store
from swall.tray import core


class ClientApiTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        # As an installation has it: what is written beside the data folder stays in this test's folder.
        self.store = Store(Path(temp.name) / "data")
        self.store.data.mkdir()
        self.config = {"repos": [{"name": "chat", "me": "Me", "path": temp.name}]}
        self.api = webui.Api(self.config, self.store)

    def test_search_validates_filters_before_loading_and_skips_unscanned_groups(self):
        search = self.api.client_search_messages
        with patch("swall.history.search_bodies", side_effect=AssertionError):
            self.assertFalse(search("chat", None, "test")["ok"])
            self.assertEqual(search("chat", None, "test", {}, True)["matches"], [])
            for query, filters in [(" ", {}), ("x" * 121, {}), ("x", {"sender": 1}),
                                   ("x", {"letter_type": "unknown"}), ("x", {"folder": "inbox"}),
                                   ("x", {"date_from": "2032-04-02", "date_to": "2032-04-01"}),
                                   ("x", {"date_to": "2032-02-30"})]:
                with self.subTest(query=query, filters=filters):
                    self.assertEqual(search("chat", None, query, filters, True)["code"], "bad_args")

    def test_last_chat_group_reopens_without_a_draft_or_stale_focus(self):
        config = dict(repos=self.config["repos"] + [dict(self.config["repos"][0], name="studio")])
        api = webui.Api(config, self.store)
        self.assertTrue(api.open_chat("studio")["ok"])
        api.close_chat()
        self.assertEqual(webui.Api(config, self.store).client_chat_target()["group"], "studio")
        self.assertEqual(webui.Api(self.config, self.store).client_chat_target()["group"], "chat")
        path = self.store.data / "config.json"
        webui.write_json(path, dict(repos=[dict(r, key=r["name"]) for r in config["repos"]]))
        self.assertTrue(webui.Api(config, self.store, config_path=path).open_chat("chat")["ok"])
        self.assertEqual(webui.Api(config, self.store).client_chat_target()["group"], "chat")

    def test_setup_health_reports_only_confirmed_problems(self):
        setup = webui.setupapi
        with patch.object(setup.runtime, "detect") as detect, patch.object(setup.ghauth, "status") as gh, \
                patch.object(setup, "cli_status") as cli, patch.object(setup.apibackends, "status") as api, \
                patch.object(setup.backends, "selection") as selected:
            detect.return_value = dict(available=True)
            gh.return_value = dict(logged_in=True)
            selected.return_value = ("none", "")
            self.assertEqual(self.api.client_setup_health(), [])
            self.assertEqual(self.api.client_setup_health(), [])
            self.assertEqual(detect.call_count, 2)
            gh.assert_called_once()
            cli.assert_not_called()
            api.assert_not_called()

            def check(backend, step, part):
                selected.return_value = (backend, "")
                instance = webui.Api(self.config, self.store)
                with patch.object(instance, "_lang", return_value="en"):
                    row, = instance.client_setup_health()
                    self.assertEqual(row["step"], step)
                    self.assertIn(part, row["message"])
                with patch.object(instance, "_lang", return_value="ja"):
                    self.assertNotEqual(instance.client_setup_health()[0]["message"], row["message"])

            for tool, text in (("git", "Git"), ("gh", "(gh)")):
                detect.side_effect = lambda root, config, name: dict(available=name != tool)
                check("none", "tools", text)
            detect.side_effect = None
            gh.return_value = dict(logged_in=False)
            check("none", "github", "Sign in")
            gh.return_value = dict(logged_in=False, offline=True)
            cli.return_value = dict(id="codex", installed=False)
            check("codex", "ai", "Codex CLI is unavailable")
            cli.return_value = dict(id="claude", installed=True, logged_in=False)
            check("claude", "ai", "Sign in to Claude")
            cli.return_value = dict(id="claude", installed=True, logged_in=None)
            self.assertEqual(self.api.client_setup_health(), [])
            api.return_value = dict(configured=False)
            check("api-openai", "ai", "OpenAI")
            api.return_value = dict(configured=True)
            self.assertEqual(self.api.client_setup_health(), [])

    def test_project_folders_and_open_revalidate_link(self):
        folder = self.store.data.resolve() / "project"
        folder.mkdir()
        missing = folder.with_name("missing")
        config = dict(repos=[dict(name="linked", label="Demo", workdir=str(folder)),
                             dict(name="lost", workdir=str(missing)), dict(name="chat", path=str(folder))])
        path = self.store.data / "config.json"
        path.write_text(json.dumps(config), "utf-8")
        api = webui.Api(config, self.store, config_path=path)
        # session_hooks: the reminder tick the wizard's link dialog starts with (nothing there; no analysis backend).
        rows = [dict(group="linked", label="Demo", linked=True, exists=True, path=str(folder), session_hooks=False),
                dict(group="lost", label="lost", linked=True, exists=False, path=str(missing), session_hooks=False),
                dict(group="chat", label="chat", linked=False, exists=False, path=None, session_hooks=False)]
        self.assertEqual(api.client_group_project_folders(), rows)
        summary = dict(api=[], cli=[], git=dict(available=True), gh=dict(available=True), github=dict(logged_in=True))
        with patch.object(webui.setupapi, "summary", return_value=summary), \
                patch.object(webui.setupapi.runtime, "detect") as detect:
            self.assertEqual(api.client_setup_status()["project_folders"], rows)
            self.assertEqual(api.client_setup_health(), [])
            detect.assert_not_called()
        with patch("os.startfile", create=True) as explorer, patch("subprocess.Popen") as spawn:
            for key in ("lost", "chat", "unknown", str(folder), None, []):
                self.assertFalse(api.client_open_project_folder(key)["ok"])
            explorer.assert_not_called()
            spawn.assert_not_called()
            with patch.object(sys, "platform", "win32"):
                self.assertTrue(api.client_open_project_folder("linked")["ok"])
                explorer.assert_called_once_with(str(folder), "explore")
            with patch.object(sys, "platform", "darwin"):
                self.assertTrue(api.client_open_project_folder("linked")["ok"])
                spawn.assert_called_once_with(["/usr/bin/open", str(folder)])
            folder.rmdir()
            self.assertFalse(api.client_open_project_folder("linked")["ok"])
            folder.mkdir()
            path.write_text('{"repos":[]}', "utf-8")
            self.assertFalse(api.client_open_project_folder("linked")["ok"])
            self.assertEqual((explorer.call_count, spawn.call_count), (1, 1))

    def test_wizard_choice_and_preferences(self):
        api = self.api
        self.enterContext(patch("swall.tools.probe", return_value=(None, None)))
        with patch.object(api, "_available_targets", return_value=[]) as targets, \
                patch("swall.i18n._os_language", return_value=None), \
                patch("swall.i18n.locale.getlocale", return_value=("Japanese_Japan", "932")):
            fresh = api.client_preferences()
            self.assertEqual(fresh["default_workdir"], str(self.store.data.parent.resolve() / "work"))
            self.assertTrue(fresh["choice_required"])
            self.assertEqual(fresh["language"], "ja")
            self.assertIsNone(fresh["backend"])
            self.assertIsNone(fresh["handoff_targets"]["default"])
            self.assertFalse(api.client_set_backend("none")["ok"])
            self.assertFalse(api.client_set_backend("none", 1)["ok"])
            self.assertFalse(api.client_set_preferences({"ai_backend": "none"})["ok"])
            self.assertTrue(api.client_preferences()["choice_required"])
            self.assertTrue(api.client_set_backend("none", True)["ok"])
            self.assertFalse(api.client_preferences()["choice_required"])
            self.assertEqual(api.client_preferences()["backend"], "none")
            # The status says it in the language the preferences show (nothing saved: the display one).
            self.assertIn("AI 分析なし", api.client_status()["extra"])
            self.assertIn("none", [o["id"] for o in api.get_settings()["options"]])
            for value in ("claude", "file", "none", "api-openai", [], 1, None):
                # The target is saved by set_handoff_default only.
                self.assertFalse(api.client_set_preferences({"handoff_target": value})["ok"])
            targets.return_value = ["codex-cli"]
            self.assertTrue(api.set_handoff_default(None)["ok"])
            self.assertIsNone(api.client_preferences()["handoff_targets"]["default"])
            self.assertEqual(api.get_settings()["handoff_targets"]["suggested"], "codex-cli")
            self.assertEqual(api.set_handoff_default("codex-cli")["targets"]["default"], "codex-cli")
            with TemporaryDirectory() as folder:
                saved = dict(language="en", default_workdir=folder)
                self.assertTrue(api.client_set_preferences(saved)["ok"])
                prefs = api.client_preferences()
                for field, value in saved.items():
                    self.assertEqual(prefs[field], value)
                self.assertEqual(api.get_state()["language"], "en")
                self.assertEqual(list(Path(folder).iterdir()), [])
                for bad in ("relative", "", 123, {}, folder + "\x00", str(self.store.data / "settings.json"),
                            str(Path(folder) / "missing/child")):
                    self.assertFalse(api.client_set_preferences(dict(language="ja", default_workdir=bad))["ok"])
                for bad in (None, [], "xx"):
                    self.assertFalse(api.client_set_preferences({"language": bad})["ok"])
                self.assertEqual(api.client_preferences(), prefs)
                found = [{"path": folder, "source": "default"}]
                with patch("swall.groupadmin.add_group", side_effect=lambda *a, **k: dict(ok=True, key="a/b/side", github="a/b", status="将加入", path="/clone", workdir=k.get("workdir"))), \
                        patch("swall.workdirs.candidates", return_value=found) as search, \
                        patch.object(api, "_reload_groups"):
                    # The default folder is a clone of the repository: only suggested, the field stays empty.
                    check = api.client_add_group_check("a/b")
                    self.assertEqual((check["workdir"], check["workdir_candidates"]), (None, found))
                    self.assertEqual((search.call_args.args[0], search.call_args.kwargs["default"],
                                      search.call_args.kwargs["clone"]), ("a/b", folder, "/clone"))
                    self.assertEqual(api.client_add_group("a/b", "override", True)["workdir"], "override")
                    self.assertIsNone(api.client_add_group("a/b", None, True)["workdir"])
                self.assertTrue(api.client_set_preferences({"default_workdir": None})["ok"])
                self.assertIsNone(api.client_preferences()["default_workdir"])
            self.assertEqual(api.client_preferences()["backend"], "none")

    def fake_credentials(self):
        blobs = {}

        def access(name, action, blob=None):
            if action in ("load", "peek"):
                return blobs.get(name)
            if action == "save":
                blobs[name] = blob
            if action == "delete":
                blobs.pop(name, None)

        self.enterContext(patch("swall.credstore._access", side_effect=access))
        return blobs

    @staticmethod
    def draft(protocol, base_url, model="m"):
        return dict(provider="custom", label="Example", format=protocol, model=model, models=[model], base_url=base_url)

    def test_api_lifecycle_and_default(self):
        from swall import apibackends, credstore, handoff
        from swall.state import write_json
        import io
        key = "canary-secret-4321"
        url = "https://example.invalid/v1"
        path = self.store.data / "config.json"
        path.write_text(json.dumps(dict(self.config, other=9)), encoding="utf-8")
        api = webui.Api(self.config, self.store, config_path=path)
        blobs = self.fake_credentials()
        self.enterContext(patch("swall.tools.probe", return_value=(None, None)))
        with patch.object(apibackends, "urlopen") as http, self.assertNoLogs():
            self.assertFalse(api.set_backend("api-00000001")["ok"])
            first = api.client_api_list()
            self.assertEqual(first["api"], [])
            self.assertTrue(first["catalog"])
            self.assertEqual({(row["kind"], row["id"]) for row in first["tools"]},
                             {(kind, name) for kind in ("app", "cli") for name in ("claude", "codex", "agy")})
            draft = self.draft("openai", url)
            http.return_value = io.BytesIO(b'{"choices":[{"message":{"content":"OK"}}]}')
            self.assertEqual(api.client_api_test(draft, key), {"ok": True})
            self.assertEqual(blobs, {})
            with api._write_lock:
                self.assertFalse(api.client_api_save(draft, key)["ok"])
            self.assertFalse(api.client_api_save(draft)["ok"])
            provider = api.client_api_save(dict(draft, base_url=url + "/"), key)["id"]
            self.assertRegex(provider, r"^api-[0-9a-f]{8}$")
            config = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(config["api_backends"], {provider: draft})
            self.assertEqual(config["other"], 9)
            entry = dict(draft, id=provider)
            self.assertTrue(api.set_backend(provider)["ok"])
            status = api.client_api_list()
            wizard = webui._Wizard({"repos": []}, self.store, config_path=path)
            with patch("swall.setupapi._required_status", return_value=dict(
                    git=dict(available=True), gh=dict(available=True), github=dict(logged_in=True))):
                self.assertEqual(wizard.client_setup_status()["api"], status["api"])
            row, = [item for item in status["api"] if item["configured"]]
            self.assertEqual(row["masked_tail"], "••••")
            self.assertNotIn(key[-4:], repr(status))
            self.assertEqual(api.get_settings()["backend"], provider)
            self.assertIn(provider, [o["id"] for o in api.get_settings()["options"] if o["available"]])
            self.assertFalse(any("api-" in t for t in handoff.available_targets(config)))
            self.assertNotIn(key, repr(status))
            http.return_value = io.BytesIO(b'{"data":[{"id":"m2"}]}')
            self.assertEqual(api.client_api_fetch_models(entry), dict(ok=True, models=["m2"]))
            http.side_effect = OSError(key)
            for method in (api.client_api_test, api.client_api_fetch_models):
                result = method(entry)
                self.assertFalse(result["ok"])
                self.assertNotIn(key, str(result))
                http.reset_mock()
                self.assertFalse(method(dict(entry, base_url="https://other.invalid"))["ok"])
                http.assert_not_called()
            for missing in (None, "", " "):
                invalid = dict(entry, base_url=missing)
                self.assertFalse(api.client_api_test(invalid, key)["ok"])
                self.assertFalse(api.client_api_test(invalid)["ok"])
                self.assertFalse(api.client_api_save(invalid, "replacement-9999")["ok"])
            http.assert_not_called()

            def fail_config(target, value):
                if target == path:
                    raise OSError("full")
                write_json(target, value)

            with patch("swall.state.write_json", side_effect=fail_config):
                self.assertFalse(api.client_api_save(entry, "replacement-7890")["ok"])
                self.assertFalse(api.client_api_delete(provider)["ok"])
            with patch("swall.settings._write_locked", side_effect=OSError("full")):
                self.assertFalse(api.client_api_delete(provider)["ok"])
            self.assertIn(provider, json.loads(path.read_text("utf-8"))["api_backends"])
            self.assertEqual(credstore.load(provider, url), "尾号 4321")
            self.assertEqual(api.get_settings()["backend"], provider)
            self.assertEqual(api.client_api_delete(provider), {"ok": True})
            self.assertFalse(api.set_backend(provider)["ok"])
            self.assertIsNone(api.get_settings()["backend"])
            self.assertTrue(api.client_preferences()["choice_required"])
            self.assertEqual(api.client_api_list()["api"], [])
            self.assertEqual(blobs, {})
            self.assertFalse(api.client_api_delete(provider)["ok"])
            self.assertFalse(api.client_api_save(entry, key)["ok"])
            for file in self.store.data.rglob("*"):
                if file.is_file():
                    self.assertNotIn(key.encode(), file.read_bytes())

    def test_api_credentials_stay_bound_to_protocol_and_address_after_restart(self):
        from swall import apibackends
        self.fake_credentials()
        path = self.store.data / "config.json"
        path.write_text('{"repos":[]}', encoding="utf-8")
        url = "https://gateway.invalid/v1"
        api = webui.Api(self.config, self.store, config_path=path)
        keys = {}
        for n, protocol in enumerate(("openai", "gemini", "anthropic", "openai")):
            key = f"canary-secret-{n:04}"
            draft = self.draft(protocol, url + "/", "custom")
            name = api.client_api_save(draft, key)["id"]
            keys[name] = (protocol, key)
        self.assertEqual(len(keys), 4)
        saved = path.read_text("utf-8")
        self.assertNotIn("canary-secret", saved)
        config = json.loads(saved)
        api = webui.Api(config, self.store, config_path=path)
        for name, (protocol, key) in keys.items():
            with self.subTest(provider=name), patch.object(apibackends, "_call") as call:
                row = apibackends.status(config, name)
                self.assertTrue(row["configured"])
                self.assertNotIn("canary-secret", str(row))
                entry = dict(row, label="Secondary", model="alternate", models=["custom", "alternate"])
                self.assertTrue(api.client_api_save(entry)["ok"])
                self.assertTrue(api.client_api_test(entry)["ok"])
                fields = dict(self.draft(protocol, url), model="alternate", models=entry["models"], label="Secondary")
                self.assertEqual(call.call_args.args[:3], (protocol, fields, key))
                call.reset_mock()
                other = dict(entry, base_url="https://gateway.invalid/other")
                self.assertFalse(api.client_api_save(other)["ok"])
                self.assertFalse(api.client_api_test(other, "")["ok"])
                self.assertTrue(api.client_api_save(other, "different-secret")["ok"])
                self.assertFalse(api.client_api_test(entry)["ok"])
                config["api_backends"][name]["base_url"] = url
                self.assertFalse(api.client_api_test(entry)["ok"])
                self.assertFalse(apibackends.status(config, name)["configured"])
                call.assert_not_called()

    def test_api_rejects_insecure_settings(self):
        from swall import apibackends, i18n
        key = "canary-secret-1234"
        path = self.store.data / "config.json"
        path.write_text('{"repos":[]}', encoding="utf-8")
        api = webui.Api(self.config, self.store, config_path=path)
        with patch("swall.credstore._access") as store, patch("swall.apibackends.urlopen") as http:
            for name in ("openai", "gemini", "anthropic"):
                for url in ("http://example.invalid", "https://user@example.invalid", "https://example.invalid?key=" + key,
                            "https://example.invalid#" + key, "https://example.invalid/" + key, "https://[broken",
                            "https://example.invalid:0", "https://example.invalid:65536", "https://example.invalid/a/../b", 1):
                    for method in (api.client_api_test, api.client_api_save):
                        result = method(self.draft(name, url), key)
                        self.assertFalse(result["ok"])
                        self.assertNotIn(key, str(result))
            base = "https://gateway.invalid/v1"
            for name, endpoint in (("openai", "/Chat/Completions/"), ("anthropic", "/messages"),
                                   ("gemini", "/models/custom:generateContent"), ("gemini", "/models/")):
                for method in (api.client_api_test, api.client_api_save):
                    result = method(self.draft(name, base + endpoint, "custom"), key)
                    self.assertFalse(result["ok"])
                    self.assertIn("Base URL", result["error"])
                    for lang in ("en", "ja"):
                        self.assertNotEqual(i18n.diagnostic(result["error"], lang), result["error"])
            for args in (("openai", key), ("gemini", "foo/bar"), (key, "m")):
                self.assertFalse(api.client_api_save(self.draft(args[0], base, args[1]), key)["ok"])
            store.assert_not_called()
            http.assert_not_called()
            self.assertNotIn(key, path.read_text("utf-8"))

    def test_notice_retention_and_read_state_are_separate_from_mail(self):
        from swall import notices, scan
        from swall.state import pending_keys
        repo, = self.config["repos"]
        with self.store.edit() as state:
            state["pending_invites"] = {"chat": {"nova": dict(login="Nova", stage="invited", invited_at=12)}}
            for i in range(501):
                notices.add(self.store, state, repo, "invite_accepted", f"成员 {i} 已接受邀请")
        events = self.api.client_notices()["notices"]
        self.assertEqual(len(events), 500)
        self.assertNotIn("成员 0 已接受邀请", [event["text"] for event in events])
        self.assertEqual(len({event["id"] for event in events}), 500)
        self.assertEqual(set(events[0]), {"id", "key", "label", "kind", "text", "at", "read", "title"})
        self.assertEqual(self.api.client_pending_invites(),
                         [dict(key="chat", label="chat", login="Nova", invited_at=12, stage="invited")])
        launch = Mock()
        scan.maybe_launch_ui(self.store, [repo], launch)
        launch.assert_not_called()
        self.assertFalse(pending_keys(self.store.read()))
        self.assertFalse(self.store.pending())
        drawer = self.api.drawer_data()
        self.assertEqual(drawer["pending"], [])
        group, = drawer["groups"]
        self.assertEqual([group[k] for k in ("new", "unread", "pending")], [0, 0, 0])
        self.assertEqual(self.api.chat_data("chat")["messages"], [])
        self.assertEqual(self.api.client_mark_notices_read([events[0]["id"]]), {"ok": True})
        self.assertEqual(self.api.client_notices()["unread"], 499)
        self.assertTrue(self.api.client_notices()["notices"][0]["read"])
        self.api.client_mark_notices_read()
        self.assertEqual(self.api.client_notices()["unread"], 0)
        with self.store.edit() as state:
            state["notices"][0]["at"] -= notices.LIFETIME + 1
            state["notices"][0]["read"] = False
        self.assertEqual(len(self.api.client_notices()["notices"]), 499)
        self.assertEqual(self.api.client_notices()["unread"], 0)
        history = self.api.client_notice_history(499, 1)
        self.assertEqual(history["total"], 500)
        self.assertEqual(history["notices"][0]["id"], events[-1]["id"])

    def test_member_balloon_once_respects_effective_dnd(self):
        from swall import notices
        repo, = self.config["repos"]
        tray = core.Tray.__new__(core.Tray)
        tray.data = self.store.data
        webui.backends.update_setting(tray.data, "language", "zh")

        def record(message):
            with self.store.edit() as state:
                notices.add(self.store, state, repo, "invite_accepted", message)

        record("Nova 已接受邀请")
        self.assertEqual(tray.group_notice(), ("Dot Bridge 通知", "Nova 已接受邀请"))
        self.assertIsNone(tray.group_notice())
        record("Sky 已接受邀请")
        webui.backends.update_setting(tray.data, "reminder_mode", "dnd")
        self.assertIsNone(tray.group_notice())
        record("Ash 已接受邀请")
        webui.backends.update_setting(tray.data, "reminder_mode", "normal")
        self.assertIsNone(tray.group_notice())
        webui.backends.update_setting(tray.data, "group_reminder_modes", {"chat": "dnd"})
        record("Echo 已接受邀请")
        self.assertIsNone(tray.group_notice())
        self.assertEqual(len(self.api.client_notices()["notices"]), 4)

    def test_tray_balloon_renders_the_whole_row_in_the_saved_language(self):
        from swall import notices
        repo, = self.config["repos"]
        tray = core.Tray.__new__(core.Tray)
        tray.data = self.store.data
        webui.backends.update_setting(tray.data, "language", "ja")

        def record(message):
            with self.store.edit() as state:
                notices.add(self.store, state, repo, "invite_accepted", message)

        record("Rin 已接受邀请")
        with patch("swall.notices.render", side_effect=lambda row, lang: dict(row, text=lang + ":" + row["text"])) as render:
            self.assertEqual(tray.group_notice(), ("Dot Bridge の通知", "ja:Rin 已接受邀请"))
            row, lang = render.call_args.args
            self.assertEqual((row["kind"], row["title"], row["text"], lang), ("invite_accepted", "邀请已接受", "Rin 已接受邀请", "ja"))
            record("Kai 已接受邀请")
            self.assertEqual(tray.group_notice("en"), ("Dot Bridge notification", "en:Kai 已接受邀请"))
            self.assertIsNone(tray.group_notice())
        self.assertEqual([row["text"] for row in self.store.read()["notices"]], ["Rin 已接受邀请", "Kai 已接受邀请"])

    def test_status_maps_one_verdict_and_uses_its_line(self):
        webui.backends.update_settings(self.store.data, {"ai_backend": "claude", "ai_config_backend": None})
        hint = verdict.Finding("MENTION_FAILED", "hint", facts={"count": 2})
        for result, level in ((verdict.Verdict(), "ok"), (verdict.Verdict(hints=[hint]), "amber"),
                              (verdict.Verdict(state="clock"), "checking"),
                              (verdict.Verdict(confirming={"why": "file"}), "checking"),
                              (verdict.Verdict(red=[verdict.Finding("STOPPED", "red")], hints=[hint]), "red")):
            with self.subTest(level=level), patch("swall.health.now", return_value={}), \
                    patch.object(verdict, "one_shot", return_value=result) as evaluate, \
                    patch.object(verdict, "first_line", return_value="[bridge] original") as line:
                status = self.api.client_status()
                expected = [verdict.hint_text(hint, {})] if result.hints else []
                if level == "red" and sys.platform == "win32":
                    expected.insert(0, verdict.FIXES["STOPPED"])
                code = {"red": "STOPPED", "amber": "MENTION_FAILED"}.get(level, level)
                self.assertEqual(status, {"level": level, "code": code, "line": "original", "extra": expected,
                                          "scanning": False})
                evaluate.assert_called_once_with(self.store.data, {})
                line.assert_called_once_with(result, {}, lang="zh")

    def test_status_passes_the_saved_language_to_every_verdict_text(self):
        webui.backends.update_settings(self.store.data, {"ai_backend": "claude", "ai_config_backend": None,
                                                         "language": "ja"})
        hint = verdict.Finding("MENTION_FAILED", "hint", facts={"count": 2})
        result = verdict.Verdict(red=[verdict.Finding("NO_FILE", "red"),
                                      verdict.Finding("NO_FILE", "red", facts={"state": "unreadable"})], hints=[hint])
        with patch("swall.health.now", return_value={}), patch.object(verdict, "one_shot", return_value=result), \
                patch.object(verdict, "first_line", wraps=verdict.first_line) as line, \
                patch.object(verdict, "reason", wraps=verdict.reason) as reason, \
                patch.object(verdict, "hint_text", wraps=verdict.hint_text) as hint_text:
            status = self.api.client_status()
        for mock in (line, reason, hint_text):   # first_line also passes it to the reason in its own sentence
            langs = [c.kwargs.get("lang") for c in mock.call_args_list if "lang" in c.kwargs]
            self.assertTrue(langs)
            self.assertEqual(set(langs), {"ja"})
        self.assertEqual(status["line"], verdict.first_line(result, {}, lang="ja").removeprefix("[bridge] "))
        self.assertEqual(status["extra"], [verdict.reason(result.red[1], {}, lang="ja"),
                                           verdict.hint_text(hint, {}, lang="ja")])
        self.assertNotEqual(status["line"], verdict.first_line(result, {}).removeprefix("[bridge] "))

    def test_drawer_data_reports_the_saved_language(self):
        self.assertEqual(self.api.drawer_data()["language"], "zh")
        for lang in ("en", "ja", "zh"):
            self.api.set_language(lang)
            self.assertEqual(self.api.drawer_data()["language"], lang)
        (self.store.data / "settings.json").write_text('{"language": "fr"}', encoding="utf-8")
        self.assertEqual(self.api.drawer_data()["language"], "zh")

    def test_language_changes_ring_the_tray(self):
        with patch("swall.health.ring") as ring:
            self.assertTrue(self.api.set_language("en")["ok"])
            ring.assert_called_once_with(self.store.data)
            ring.reset_mock()
            self.assertFalse(self.api.set_language("fr")["ok"])
            self.assertTrue(self.api.set_language("en")["ok"])   # the same language again
            ring.assert_not_called()
            with patch.object(self.api, "_available_targets", return_value=[]):
                self.assertTrue(self.api.client_set_preferences({"language": "ja"})["ok"])
                ring.assert_called_once_with(self.store.data)
                ring.reset_mock()
                self.assertTrue(self.api.client_set_preferences({"language": "ja"})["ok"])
                with TemporaryDirectory() as folder:
                    self.assertTrue(self.api.client_set_preferences({"default_workdir": folder})["ok"])
            ring.assert_not_called()
        self.assertEqual(self.api.drawer_data()["language"], "ja")

    def test_notice_lists_render_each_row_in_the_current_language(self):
        from swall import notices
        repo, = self.config["repos"]
        with self.store.edit() as state:
            for i in range(3):
                notices.add(self.store, state, repo, "invite_accepted", f"成员 {i} 已接受邀请")
        stored = [dict(row) for row in reversed(self.store.read()["notices"])]
        self.assertEqual(self.api.client_notices()["notices"], stored)
        self.assertEqual(self.api.client_notice_history(1, 1)["notices"], stored[1:2])
        self.api.set_language("ja")
        with patch("swall.notices.render", side_effect=lambda row, lang: dict(row, text=lang + ":" + row["text"])):
            self.assertEqual([row["text"] for row in self.api.client_notices()["notices"]],
                             ["ja:" + row["text"] for row in stored])
            self.assertEqual([row["text"] for row in self.api.client_notice_history(0, 2)["notices"]],
                             ["ja:" + row["text"] for row in stored[:2]])
        self.assertEqual(self.store.read()["notices"][::-1], stored)

    def test_a_coded_error_gives_the_client_its_code_next_to_the_message(self):
        from swall import i18n
        original = "成员名单表格不存在或为空"
        error = i18n.coded(ValueError(original), "roster_missing")
        self.assertEqual((str(error), error.ui_code), (original, "roster_missing"))
        for lang, message in (("zh", original), ("en", "The member list table is missing or empty.")):
            webui.backends.update_setting(self.store.data, "language", lang)
            with patch("swall.backends.update_settings", side_effect=error):   # a write call
                self.assertEqual(self.api.set_language("ja"), {"ok": False, "error": message, "code": "roster_missing"})
            with patch("swall.backends.update_setting", side_effect=error):   # a read call
                self.assertEqual(self.api.set_drawer_pinned(True),
                                 {"ok": False, "error": message, "code": "roster_missing"})
        other = ValueError(original)
        other.ui_code = 7   # only a string is a client code
        for plain in (ValueError(original), other):
            with patch("swall.backends.update_settings", side_effect=plain):
                self.assertEqual(self.api.set_language("ja"), {"ok": False, "error": message})
            with patch("swall.backends.update_setting", side_effect=plain):
                self.assertEqual(self.api.set_drawer_pinned(True), {"ok": False, "error": message})

    def test_theme_persistence_validation_and_shared_lock(self):
        self.assertEqual(self.api.client_theme(), "system")
        self.api.set_language("en")
        for theme in ("light", "dark", "system"):
            self.assertEqual(self.api.set_theme(theme), {"ok": True})
            self.assertEqual(self.api.client_theme(), theme)
            self.assertEqual(json.loads((self.store.data / "settings.json").read_text("utf-8")),
                             {"theme": theme, "language": "en"})
        with self.api._write_lock:
            self.assertEqual(self.api.set_theme("dark"), self.api.set_language("ja"))
            self.assertFalse(self.api.set_theme("dark")["ok"])
            self.assertEqual(self.api.client_theme(), "system")
        for invalid in ("auto", "Dark", [], None):
            self.assertFalse(self.api.set_theme(invalid)["ok"])
        self.assertEqual(self.api.client_theme(), "system")

    def test_review_selects_only_a_live_checked_key(self):
        api = webui.Api(self.config, self.store, client=True)
        item = dict(repo="chat", filename="20261209-1000-test.md", fingerprint="fingerprint", pinned="a"*40)
        with self.store.edit() as state:
            state["repos"]["chat"] = {"checked_sha": item["pinned"]}
        key = self.store.item_key(item)
        self.store.put(item)
        self.assertEqual(api.client_open_review(key), {"ok": True})
        self.assertEqual(api._current, key)
        self.store.finish(item, "ignored")
        self.assertFalse(api.client_open_review(key)["ok"])

    def test_tray_switch_uses_shared_write_lock_and_only_publishes_success(self):
        data = self.store.data
        self.api.set_language("en")
        self.assertIs(self.api.get_settings()["tray_enabled"], False)

        def configure(directory, operation):
            self.assertTrue(self.api._write_lock.locked())
            webui.backends.update_setting(directory, "tray_enabled", operation == "enable")

        with patch.object(core, "configure_startup", side_effect=configure) as startup:
            for enabled, operation in ((True, "enable"), (False, "disable")):
                self.assertEqual(self.api.set_tray_enabled(enabled), {"ok": True, "code": "ok"})
                startup.assert_called_with(data, operation)
                self.assertIs(self.api.get_settings()["tray_enabled"], enabled)
            startup.reset_mock()
            with self.api._write_lock:
                self.assertFalse(self.api.set_tray_enabled(True)["ok"])
            for invalid in ("false", 1, None):
                self.assertFalse(self.api.set_tray_enabled(invalid)["ok"])
            startup.assert_not_called()

        for original in (True, False):
            webui.backends.update_setting(data, "tray_enabled", original)
            with patch.object(core, "configure_startup", side_effect=RuntimeError("login item is busy")) as startup:
                self.assertEqual(self.api.set_tray_enabled(not original), {"ok": False, "error": "login item is busy", "code": "tray_failed"})
                startup.assert_called_once_with(data, "disable" if original else "enable")
            self.assertEqual(webui.backends.read_settings(data), {"language": "en", "tray_enabled": original})

    def test_what_closing_does_is_unset_until_it_is_chosen(self):
        data = self.store.data
        self.assertIsNone(self.api.get_settings()["close_action"])
        for action in ("quit", "tray"):
            self.assertEqual(self.api.set_close_action(action), {"ok": True})
            self.assertEqual(self.api.get_settings()["close_action"], action)
            self.assertEqual(webui.backends.read_settings(data)["close_action"], action)
        for invalid in ("", "ask", None, 1, ["tray"]):
            self.assertFalse(self.api.set_close_action(invalid)["ok"])
            webui.backends.update_setting(data, "close_action", invalid)   # written by hand: ask
            self.assertIsNone(self.api.get_settings()["close_action"])

    def test_set_hotkey_and_set_remarks_validate_persist_and_return_in_settings(self):
        defaults = self.api.get_settings()
        self.assertEqual(defaults["hotkey"], "Alt+Z")
        self.assertEqual(defaults["remarks"], {})

        with patch("swall.clientapi.health.ring") as ring:
            res = self.api.set_hotkey("ctrl + shift + k")
            self.assertEqual(res, {"ok": True, "hotkey": "Ctrl+Shift+K"})
            ring.assert_called_once_with(self.store.data)
            self.assertEqual(self.api.get_settings()["hotkey"], "Ctrl+Shift+K")

            res = self.api.set_hotkey("")
            self.assertEqual(res, {"ok": True, "hotkey": ""})
            self.assertEqual(self.api.get_settings()["hotkey"], "")

        for bad in ("Z", "Alt+", "Alt+F99", 123, None):
            self.assertFalse(self.api.set_hotkey(bad)["ok"])

        res = self.api.set_remarks({"alice": " 云帆 ", "empty": "   ", "bob": "风铃"})
        self.assertEqual(res, {"ok": True, "remarks": {"alice": "云帆", "bob": "风铃"}})
        self.assertEqual(self.api.get_settings()["remarks"], {"alice": "云帆", "bob": "风铃"})

        for bad in ([], "not-dict", {"": "x"}, {"k": 123}):
            self.assertFalse(self.api.set_remarks(bad)["ok"])

        with self.api._write_lock:
            self.assertFalse(self.api.set_hotkey("Alt+Z")["ok"])
            self.assertFalse(self.api.set_remarks({"a": "b"})["ok"])

    @patch("swall.scan.resident_notifications", lambda: False)
    def test_reminder_mode_persists_rings_tray_triggers_scan_and_suppresses_dnd_popup(self):
        from swall import scan
        self.assertEqual(self.api.get_settings()["reminder_mode"], "normal")
        with patch("swall.clientapi.health.ring") as ring:
            for mode in ("focus", "dnd", "normal"):
                self.assertEqual(self.api.set_reminder_mode(mode), {"ok": True, "reminder_mode": mode})
                self.assertEqual(self.api.get_settings()["reminder_mode"], mode)
            self.assertEqual(ring.call_count, 3)

        for bad in ("fast", "", None, 123):
            self.assertFalse(self.api.set_reminder_mode(bad)["ok"])

        with self.api._write_lock:
            self.assertFalse(self.api.set_reminder_mode("focus")["ok"])

        with patch("sys.platform", "darwin"), patch("swall.clientapi.desktop.launch") as launch_cmd, \
                patch("swall.clientapi.health.ring") as ring:
            self.assertEqual(self.api.client_scan_now(), {"ok": True, "code": "setup"})   # nothing scans before Setup
            webui.write_json(self.store.data / "setup.json", {"completed_at": "2026-01-01T00:00:00"})
            self.assertEqual(self.api.client_scan_now(), {"ok": True, "code": "started"})
            launch_cmd.assert_called_once_with("tray")                   # it has crashed: it starts with a scan
            launch_cmd.reset_mock()
            self.assertFalse(self.api.client_status()["scanning"])
            webui.write_json(self.store.data / "tray.json", {"session": "this run"})
            with health.hold(self.store.data / health.TRAY_LOCK):
                self.assertFalse(self.api.client_status()["scanning"])
                self.assertEqual(self.api.client_scan_now(), {"ok": True, "code": "started"})
                self.assertTrue(self.api.client_status()["scanning"])   # the footer says so from now on
            launch_cmd.assert_not_called()                               # the tray starts it, or after the one under way
            ring.assert_called_once_with(self.store.data)
            self.assertFalse(self.api.client_status()["scanning"])      # not while Dot Bridge is not running
        with patch("sys.platform", "win32"), patch("swall.clientapi.desktop.launch") as launch_cmd:
            self.assertEqual(self.api.client_scan_now(), {"ok": True, "code": "closed"})   # its windows are going
            launch_cmd.assert_not_called()

        # DND suppresses automatic review popup while still keeping pending items queued (on a device that
        # analyses: without a choice made, analysis is paused and unanalysed mail never pops up, backends.mode).
        webui.backends.update_settings(self.store.data, {"ai_backend": "claude", "ai_config_backend": None})
        self.store.put(dict(repo="chat", filename="20260102-1024-问候.md", pinned="a" * 40,
                            fingerprint="f" * 64, blob_id="1" * 40, format_error=None,
                            raw="---\nfrom: Pal\nto: Me\ntype: 请求\n---\n正文\n",
                            parsed={"sender": "Pal", "to": ["Me"], "type": "请求"}))
        self.assertTrue(self.api.set_reminder_mode("dnd")["ok"])
        popup = Mock()
        scan.maybe_launch_ui(self.store, self.config["repos"], popup)
        popup.assert_not_called()
        self.assertEqual(len(self.store.pending()), 1)

        self.assertTrue(self.api.set_reminder_mode("focus")["ok"])
        scan.maybe_launch_ui(self.store, self.config["repos"], popup)
        popup.assert_called_once()

    def test_group_reminder_settings_and_legacy_readonly_reason(self):
        first, second = "acme/chat", "demo/proj"
        repos = [dict(github=first, me="Me", path=".", readonly=True),
                 dict(github=second, me="Me", path=".")]
        api = webui.Api(dict(repos=repos), self.store)
        self.assertNotIn("group_reminder_mode", api.get_settings())
        self.assertEqual(api.get_settings(first)["group_reminder_mode"], "follow")
        self.assertFalse(api.set_reminder_mode("follow")["ok"])
        self.assertFalse(api.set_reminder_mode("other", first)["ok"])
        self.assertFalse(api.set_reminder_mode("focus", "absent")["ok"])
        self.assertEqual(api.set_reminder_mode("focus", first),
                         dict(ok=True, group=first, reminder_mode="focus", follow=False))
        self.assertTrue(api.set_reminder_mode("dnd")["ok"])
        settings = api.get_settings(first)
        self.assertEqual((settings["reminder_mode"], settings["group_reminder_mode"]), ("dnd", "focus"))
        for rows in (api.client_groups(), api.drawer_data()["groups"]):
            a, b = rows
            self.assertTrue(a["readonly_reason"])
            self.assertNotIn("readonly_reason", b)
            self.assertEqual((a["reminder_mode"], a["reminder_follow"]), ("focus", False))
            self.assertEqual((b["reminder_mode"], b["reminder_follow"]), ("dnd", True))
        self.assertEqual(webui.backends.read_settings(self.store.data)["group_reminder_modes"], {first: "focus"})
        self.assertEqual(api.set_reminder_mode("follow", first),
                         dict(ok=True, group=first, reminder_mode="dnd", follow=True))
        self.assertEqual(api.get_settings(first)["group_reminder_mode"], "follow")
        self.assertEqual(webui.backends.read_settings(self.store.data)["group_reminder_modes"], {})

    @patch("swall.scan.resident_notifications", lambda: False)
    def test_popup_filters_letters_and_warnings_by_group_mode(self):
        from swall.scan import maybe_launch_ui
        first, second = "acme/chat", "demo/proj"
        repos = [dict(github=g, me="Me", path=".") for g in (first, second)]
        api = webui.Api(dict(repos=repos), self.store)
        webui.backends.update_settings(self.store.data, {"ai_backend": "claude", "ai_config_backend": None})
        sha, name = "a" * 40, "20261202-0930-提问.md"
        with self.store.edit() as state:
            state["repos"] = {first: dict(checked_sha=sha),
                              second: dict(last_sha=sha, checked_sha=sha, pending_warnings=["notice.txt"])}
        self.store.put(dict(repo=first, filename=name, fingerprint="abc", pinned=sha))
        popup = Mock()
        # A warning is of the security kind (notices.reminds): it reminds in do not disturb too, as on Windows. Before
        # L4 this way left out every group in do not disturb, warnings too (design §4.4, S-N2).
        self.assertTrue(api.set_reminder_mode("dnd")["ok"])
        maybe_launch_ui(self.store, repos, popup)
        popup.assert_called_once_with([second, "warning:" + sha])
        popup.reset_mock()
        self.assertTrue(api.set_reminder_mode("normal", second)["ok"])
        maybe_launch_ui(self.store, repos, popup)
        popup.assert_not_called()   # the same warning, shown already
        # 换成新告警，以免上一次弹窗的去重掩盖跟随全局免打扰的效果。
        with self.store.edit() as state:
            state["repos"][second]["pending_warnings"] = ["next.txt"]
        self.assertTrue(api.set_reminder_mode("follow", second)["ok"])
        maybe_launch_ui(self.store, repos, popup)
        popup.assert_called_once_with([second, "warning:" + sha])
        popup.reset_mock()
        with self.store.edit() as state:
            state["repos"][second]["pending_warnings"] = []
        state = self.store.read()
        self.assertNotIn(self.store.key(first, name, "abc"), state["last_ui_launch"]["attention"])   # dnd: no letter
        self.assertTrue(api.set_reminder_mode("focus")["ok"])
        self.assertTrue(api.set_reminder_mode("dnd", second)["ok"])
        maybe_launch_ui(self.store, repos, popup)
        popup.assert_called_once_with([first, name])
        self.assertEqual(self.store.read()["last_ui_launch"]["attention"],
                         [self.store.key(first, name, "abc")])

    def test_v2_snapshots_use_checked_rows_valid_analysis_and_local_stars(self):
        webui.backends.update_settings(self.store.data, {"ai_backend": "claude", "ai_config_backend": None})
        from swall.analyze import SCHEMA_VERSION
        from tests.test_analyze import VALID
        parent, reply = "20261201-0910-topic.md", "20261202-0930-reply.md"
        sha = "b" * 40
        with self.store.edit() as state:
            state["repos"]["chat"] = {"checked_sha": sha, "last_sha": "a" * 40}
        report = dict(VALID, did="- one\n- two", differs="- They ship first; we check first", risk_level="medium")
        item = dict(repo="chat", filename=parent, fingerprint="id", pinned="a" * 40, blob_id="same", analysis=report,
                    analysis_version=SCHEMA_VERSION, analysis_language="zh")
        self.store.put(item)
        self.store.put(dict(item, filename=reply, blob_id="changed", pinned=sha))
        def listing(repo, record, **kwargs):
            self.assertEqual(record["checked_sha"], sha)
            return dict(group="chat", label="chat", sha=sha, truncated=0, members=["Pal"],
                        inbox_oids={parent: "same", reply: "same"}, letters=[
                {"filename": name, "folder": "inbox", "from": "Pal", "title": title,
                 "time": "2026-12-01T09:10:00" if name == parent else "2026-12-02T09:30:00",
                 "unread": True, "summary": "hello", "reply_to": target}
                for name, title, target in ((parent, "topic", ""), (reply, "reply", parent))])

        with patch("swall.clientapi.history.list_letters", side_effect=listing):
            self.api.set_remarks({"Pal": "friend"})
            self.api.set_hotkey("Ctrl+K")
            self.api.set_reminder_mode("dnd")
            self.api.set_theme("dark")
            for _ in range(2):
                self.assertEqual(self.api.star_topic("chat", parent, True), {"ok": True, "starred": True})
            data = self.api.drawer_data()
            from datetime import datetime
            self.assertEqual(data["groups"], [dict(group="chat", label="chat", me="Me", unread=2, new=2, pending=1,
                                                    scanned_at=None, not_scanned=False, scope="repo",
                                                    awaiting_write=False, auto_handoff=False,
                                                    last_activity="2026-12-02T09:30:00", reminder_mode="dnd",
                                                    reminder_follow=True, auto_popup=False, alarm=False, band="active", shown_name="chat",
                                                    exposure="unknown", group_name="chat",
                                                    # The listing here has no member_info: not on the roster.
                                                    muted=False, can_mute=False, mute_reason="not_member",
                                                    activity=datetime.fromisoformat("2026-12-02T09:30:00").timestamp())])
            self.assertIs(data["group_list_quiet_open"], False)
            self.assertIs(type(data["auto_handoff_offered"]), bool)
            self.assertEqual(data["starred"], [dict(group="chat", label="chat", filename=parent, title="topic")])
            self.assertEqual(data["pending"], [dict(kind="letter", group="chat", label="chat", filename=parent, title="topic", sender="Pal",
                              display_name="friend", departed=False, queue_key=self.store.item_key(item), blob="same", is_new=True)])
            self.assertEqual((data["theme"], data["hotkey"], data["reminder_mode"]), ("dark", "Ctrl+K", "dnd"))
            self.assertEqual(data["status"], self.api.client_status())
            self.assertEqual(self.api.open_chat("chat", parent), dict(ok=True, group="chat", label="chat", filename=parent))
            self.assertTrue(self.api.client_open_review(self.store.item_key(item))["ok"])
            chat = self.api.chat_data("chat")
            self.assertEqual(chat["focus"], parent)
            self.assertEqual(chat["members"], [dict(id="Pal", display_name="friend", departed=False, state="active")])
            a, b = chat["messages"]
            self.assertEqual([a[k] for k in ("display_name", "time", "title", "summary", "risk_level",
                                              "pending", "reply_count", "starred")],
                             ["friend", "2026-12-01T09:10:00", "topic", "hello", "medium", True, 1, True])
            self.assertEqual(a["key_points"], [dict(kind=k, text=v) for k, v in
                             (("situation", report["situation"]), ("differs", "They ship first; we check first"),
                              ("said", report["said"]), ("did", "one"), ("did", "two"))])
            self.assertEqual([b[k] for k in ("risk_level", "pending", "key_points", "reply_count")], [None,False,[],0])
            self.assertEqual(webui.backends.read_settings(self.store.data)["starred"], {"chat": [parent]})
            self.assertTrue(self.api.star_topic("chat", parent, False)["ok"])
            self.assertEqual(self.api.drawer_data()["starred"], [])
            for name in ("", "../other.md", 12, ["x"], "20261202-0800-absent.md"):
                self.assertFalse(self.api.star_topic("chat", name, True)["ok"])
                self.assertFalse(self.api.open_chat("chat", name)["ok"])
            self.assertFalse(self.api.star_topic("chat", parent, 1)["ok"])
            self.assertTrue(self.api.client_set_backend("none", True)["ok"])
            for row in (self.api.chat_data("chat")["messages"][0], self.api.client_letters("chat")["letters"][0],
                        self.api.drawer_data()["pending"][0]):
                self.assertEqual(row["analysis_state"], "none")
                self.assertIn("未经 AI 分析", row["analysis_notice"])
                self.assertFalse(row.get("key_points"))
                self.assertIsNone(row.get("risk_level"))
            for group in ("absent", 0, []):
                self.assertFalse(self.api.star_topic(group, parent, True)["ok"])
                self.assertFalse(self.api.open_chat(group)["ok"])
                self.assertFalse(self.api.chat_data(group)["ok"])

    def test_unreadable_group_keeps_other_groups_in_drawer(self):
        self.config["repos"].insert(0, dict(self.config["repos"][0], name="broken"))
        api = webui.Api(self.config, self.store)
        with self.store.edit() as state:
            state["repos"]["broken"] = {"checked_sha": "a" * 40}
        for groups in (api.client_groups(), api.drawer_data()["groups"]):
            broken, good = groups
            self.assertEqual(good["group"], "chat")
            self.assertNotIn("error", good)
            self.assertEqual((broken["group"], broken["pending"], broken["unread"]), ("broken", 0, 0))
            self.assertTrue(broken["error"])
        self.assertFalse(api.client_letters("broken")["ok"])
        script = Path(webui.__file__).with_name("web") / "v2/drawer.js"
        # 侧边栏要把群的错误显示出来（图标悬停显示原文）。
        self.assertIn("errIcon.title = String(g.error)", script.read_text("utf-8"))

    def test_the_quiet_fold_is_kept_as_a_setting(self):
        # Whether "quiet for a while" is open goes through the settings entry (settings.SCHEMA) and comes back with
        # the sidebar's snapshot; shut until it is opened.
        self.assertIs(self.api.drawer_data()["group_list_quiet_open"], False)
        self.assertEqual(self.api.client_set_preferences({"group_list_quiet_open": True}), {"ok": True, "code": "ok"})
        self.assertIs(webui.backends.read_settings(self.store.data)["group_list_quiet_open"], True)
        self.assertIs(self.api.drawer_data()["group_list_quiet_open"], True)
        for bad in (1, "yes", None):
            with self.subTest(bad=bad):
                self.assertFalse(self.api.client_set_preferences({"group_list_quiet_open": bad})["ok"])
        self.assertIs(webui.backends.read_settings(self.store.data)["group_list_quiet_open"], True)

    def test_a_group_with_a_change_to_review_is_in_the_active_band(self):
        # An alarm keeps a group on top (group_order's active band): "other" has nothing to read, no time and has
        # been checked; only its first-run check waits to be confirmed. Control: without it the group is quiet.
        self.warning_api()
        other = {g["group"]: g for g in self.api.drawer_data()["groups"]}["other"]
        self.assertEqual([other[k] for k in ("alarm", "unread", "pending", "not_scanned", "activity", "band")],
                         [True, 0, 0, False, None, "active"])
        with self.store.edit() as state:
            state["repos"]["other"]["pending_warnings"] = []
        other = {g["group"]: g for g in self.api.drawer_data()["groups"]}["other"]
        self.assertEqual([other["alarm"], other["band"]], [False, "quiet"])

    def warning_api(self):
        from swall import changes
        from swall.state import write_json
        sha = "a" * 40
        for group in ("other", "incomplete"):
            self.config["repos"].append(dict(self.config["repos"][0], name=group))
        self.api = webui.Api(self.config, self.store)
        with self.store.edit() as state:
            state["repos"] = {
                "chat": dict(last_sha=sha, checked_sha=sha, pending_warnings=["config.ini", "old.txt"],
                             warning_changes={
                                 "config.ini": dict(status="M", explain_status="done", analysis_language="zh",
                                                    analysis_id="ai-sample.json", diff_id="diff-on-demand.json"),
                                 "old.txt": dict(explain_status="none")}),
                "other": dict(last_sha=sha, pending_warnings=[changes.FIRST_RUN]),
                "incomplete": dict(last_sha=sha, checked_sha="b" * 40, pending_warnings=["stale.txt"])}
        write_json(changes._directory(self.store, "chat") / "ai-sample.json", {"detail": "核对超时设置。"})
        self.store.put(dict(repo="chat", filename="bad.md", fingerprint="letter", pinned=sha, format_error="bad"))
        def history(repo, record, **kwargs):
            return dict(group=repo["name"], label=repo["name"], sha=record.get("checked_sha", sha), letters=[], members=[])
        listing = patch("swall.clientapi.history.list_letters", side_effect=history)
        listing.start()
        self.addCleanup(listing.stop)
        return sha

    def test_drawer_data_offers_the_hotkey_only_while_the_tray_registers_it(self):
        from swall import health
        # Which AI programs are here is not asked: that reads the registry, which a Mac has not.
        with patch.object(sys, "platform", "win32"), patch.object(self.api, "_available_targets", return_value=[]):
            self.assertIs(self.api.drawer_data()["hotkey_ready"], False)       # no tray running
            tray = health.hold(self.store.data / health.TRAY_LOCK)            # the tray holds this while it runs
            self.assertIsNotNone(tray)
            try:
                self.assertIs(self.api.drawer_data()["hotkey_ready"], True)
                with patch.object(sys, "platform", "darwin"):                   # macOS registers no global hotkey
                    self.assertIs(self.api.drawer_data()["hotkey_ready"], False)
                with patch.object(health, "lock_held", return_value=None):      # cannot tell: no promise
                    self.assertIs(self.api.drawer_data()["hotkey_ready"], False)
                from swall.state import write_json
                for saved, failed, ready in (("Alt+Z", "Alt+Z", False),       # another program holds it
                                             (None, "Alt+Z", False),          # the default, not saved yet
                                             ("alt+z", "Alt+Z", False),
                                             ("Ctrl+Shift+9", "Alt+Z", True),  # changed since: the tray tries it next
                                             ("", "Alt+Z", True),             # switched off: the footer says so
                                             ("Alt+Z", None, True), ("Alt+Z", 7, True)):
                    with self.subTest(saved=saved, failed=failed):
                        webui.backends.update_setting(self.store.data, "hotkey", saved)
                        write_json(self.store.data / "tray.json", {"hotkey_failed": failed})
                        self.assertIs(self.api.drawer_data()["hotkey_ready"], ready)
            finally:
                tray.close()
            self.assertIs(self.api.drawer_data()["hotkey_ready"], False)       # the tray quit

    def test_drawer_lists_checked_warnings_before_letters_across_groups(self):
        sha = self.warning_api()
        rows = self.api.drawer_data()["pending"]
        self.assertEqual([(r["kind"], r["group"]) for r in rows],
                         [("warning", "chat"), ("warning", "other"), ("letter", "chat")])
        self.assertEqual(rows[0], dict(kind="warning", group="chat", label="chat", sha=sha, title="仓库改动：2 个文件",
                                      files=[dict(path="config.ini", status="M"),
                                             dict(path="old.txt", status="unknown")],
                                      explain_status="done", is_new=True, queue_key=self.store.key("warning", "chat", sha)))
        self.assertEqual((rows[1]["title"], rows[1]["files"], rows[1]["explain_status"]),
                         ("首次运行，请确认整个仓库", [], "none"))
        self.assertEqual(len({r["queue_key"] for r in rows}), len(rows))

    def test_chat_warnings_use_only_current_groups_cached_explanations(self):
        self.warning_api()
        drawer = self.api.drawer_data()["pending"]
        self.assertEqual(self.api.chat_data("chat")["warnings"], [dict(drawer[0], detail="config.ini\n核对超时设置。")])
        self.assertEqual(self.api.chat_data("other")["warnings"], [dict(drawer[1], detail="")])
        self.assertEqual(self.api.chat_data("incomplete")["warnings"], [])
        self.assertTrue(self.api.set_language("en")["ok"])
        translated = self.api.chat_data("chat")["warnings"][0]
        self.assertEqual((translated["explain_status"], translated["detail"]), ("pending", ""))

    def test_warning_focus_requires_exact_live_sha_before_showing_chat(self):
        sha = self.warning_api()
        card = self.api._chat_window = Mock()
        for group, focus in (("chat", {"warning": sha}), ("chat", "warning:"), ("chat", "warning:" + sha[:7]),
                             ("chat", "warning:" + "c" * 40), ("chat", "warning:" + "z" * 40),
                             ("chat", "warning:" + sha.upper()), ("incomplete", "warning:" + sha)):
            with self.subTest(group=group, focus=focus):
                self.assertFalse(self.api.open_chat(group, focus)["ok"])
        card.show.assert_not_called()
        focus = "warning:" + sha
        self.assertEqual(self.api.open_chat("chat", focus), dict(ok=True, group="chat", label="chat", filename=None, warning=sha))
        card.show.assert_called_once_with()
        self.assertEqual(self.api.client_chat_target(), dict(group="chat", label="chat", filename=None, warning=sha, chat_open=True))
        self.assertEqual(self.api.chat_data("chat")["focus"], focus)
        self.assertIsNone(self.api.chat_data("other")["focus"])
        with self.store.edit() as state:
            state["repos"]["chat"]["pending_warnings"] = []
        self.assertIsNone(self.api.chat_data("chat")["focus"])
        self.assertFalse(self.api.open_chat("chat", focus)["ok"])
        card.show.assert_called_once_with()

    def test_ack_removes_only_its_warning_and_pushes_both_updated_views(self):
        sha = self.warning_api()
        self.assertTrue(self.api.open_chat("chat", "warning:" + sha)["ok"])
        drawer, card = self.api._window, self.api._chat_window = Mock(), Mock()
        pending, warnings = [], []
        drawer.run_js.side_effect = lambda script: pending.extend(self.api.drawer_data()["pending"])
        card.run_js.side_effect = lambda script: warnings.append(self.api.chat_data("chat")["warnings"])
        self.assertFalse(self.api.ack("chat", "b" * 40)["ok"])
        for window in (drawer, card):
            window.run_js.assert_not_called()
        self.assertFalse(self.api.ack("chat", sha, ["config.ini"])["ok"])
        self.assertEqual(self.api.ack("chat", sha, ["config.ini", "old.txt"]), {"ok": True})
        for window in (drawer, card):
            window.run_js.assert_called_once()
            self.assertIn("window.DotBridgeV2.refresh(", window.run_js.call_args.args[0])
        self.assertEqual([(r["kind"], r["group"]) for r in pending], [("warning", "other"), ("letter", "chat")])
        self.assertEqual(warnings, [[]])
        self.assertEqual(self.api.client_chat_target(), dict(group="chat", label="chat", filename=None, chat_open=True))

    def test_window_controls_serialize_without_refetching_both_pages(self):
        drawer, card = Mock(), Mock()
        self.api._window, self.api._chat_window = drawer, card
        self.api._slide_drawer = Mock()
        self.assertFalse(self.api.toggle_drawer("false")["ok"])
        self.assertFalse(self.api.close_chat(123)["ok"])
        self.assertFalse(self.api.drawer_data(123)["ok"])
        self.assertFalse(self.api.chat_data()["ok"])
        with self.api._write_lock:
            self.assertFalse(self.api.star_topic("chat", "x", True)["ok"])
            self.assertTrue(self.api.drawer_data()["ok"])
            self.assertTrue(self.api.chat_data("chat")["ok"])
            drawer.run_js.assert_not_called()
            # A running write keeps no window open, nor one away (swall/leaving.py).
            self.assertTrue(self.api.open_chat("chat")["ok"])
            card.show.assert_called_once_with()
            self.assertEqual(self.api.close_chat(), dict(ok=True, chat_open=False))
            self.assertEqual(self.api.toggle_drawer(), dict(ok=True, drawer_open=False))
            self.assertEqual(self.api.toggle_drawer(), dict(ok=True, drawer_open=True))
        card.hide.assert_called_once_with()
        for mock in (drawer, card, self.api._slide_drawer):
            mock.reset_mock()
        card.show.assert_not_called()
        self.assertTrue(self.api.client_open_group("chat")["ok"])
        card.show.assert_called_once_with()
        self.assertEqual(self.api.client_chat_target(), dict(group="chat", label="chat", filename=None, chat_open=True))
        drawer.run_js.assert_called_once()
        self.assertEqual(self.api.close_chat(), dict(ok=True, chat_open=False))
        card.hide.assert_called_once_with()
        self.assertTrue(self.api.client_open_group("chat")["ok"])
        # 收起侧边栏时聊天卡片一起收回；再展开时把收起前开着的卡片带回来。
        self.assertEqual(self.api.toggle_drawer(), dict(ok=True, drawer_open=False))
        self.api._slide_drawer.assert_called_once_with(False)
        self.assertEqual(card.hide.call_count, 2)
        self.assertFalse(self.api.drawer_data()["chat_open"])
        self.assertTrue(self.api.toggle_drawer(True)["drawer_open"])
        self.assertEqual(card.show.call_count, 3)
        self.assertTrue(self.api.client_chat_target()["chat_open"])
        # 卡片已手动关掉时，收起再展开只回来侧边栏。
        self.api.close_chat()
        self.api.toggle_drawer()
        self.api.toggle_drawer()
        self.assertEqual(card.show.call_count, 3)
        card.destroy.assert_not_called()
        self.assertTrue(self.api.drawer_data()["drawer_open"])
        self.assertFalse(self.api.client_chat_target()["chat_open"])
        self.assertEqual(drawer.run_js.call_count, 4)  # 两次打开、两次手动关闭卡片各刷新侧边栏一次；收起和展开侧边栏不刷新
        card.run_js.assert_not_called()

    def test_restore_tracks_collapsed_target_until_explicit_open_or_close(self):
        self.api._repos["other"] = dict(self.api._repos["chat"], name="other")
        self.api.open_chat("chat")
        self.api.toggle_drawer(False)
        self.api.toggle_drawer(False)
        self.api.client_chat_focus("other")
        self.api.toggle_drawer(True)
        restored = self.api.client_chat_target()
        self.assertEqual((restored["chat_open"], restored["group"]), (True, "chat"))

        self.api.toggle_drawer(False)
        self.api.open_chat("other")
        self.api.close_chat()
        self.api.toggle_drawer(True)
        self.assertFalse(self.api.client_chat_target()["chat_open"])

    def test_focus_updates_review_and_only_notifies_drawer(self):
        sha = self.warning_api()
        drawer, card = self.api._window, self.api._chat_window = Mock(), Mock()
        self.assertFalse(self.api.client_chat_target()["chat_open"])
        self.api.open_chat("chat")
        drawer.reset_mock()
        card.reset_mock()
        for focus, fields in (("bad.md", dict(filename="bad.md")),
                              ("warning:" + sha, dict(filename=None, warning=sha)), (None, dict(filename=None))):
            expected = dict(group="chat", label="chat", **fields)
            self.assertEqual(self.api.client_chat_focus("chat", focus), dict(ok=True, **expected))
            self.assertEqual(self.api.client_chat_target(), dict(chat_open=True, **expected))
            if focus == "bad.md":
                self.assertEqual(self.api._current, self.store.item_key(self.api._checked_queue()[1][0]))
            drawer.run_js.assert_called_once()
            drawer.reset_mock()
        # Something is being written (a letter handed off, say): what is open is noted all the same.
        with self.api._write_lock:
            self.assertTrue(self.api.client_chat_focus("chat", "bad.md")["ok"])
            self.assertEqual(self.api.client_chat_target()["filename"], "bad.md")
            self.assertTrue(self.api.client_chat_focus("chat")["ok"])
            self.assertFalse(self.api.star_topic("chat", "bad.md", True)["ok"])
        drawer.reset_mock()
        for group, focus in (("other", "bad.md"), ("chat", "warning:" + "b" * 40), ("absent", None)):
            self.assertFalse(self.api.client_chat_focus(group, focus)["ok"])
        self.assertEqual(self.api.client_chat_target(), dict(group="chat", label="chat", filename=None, chat_open=True))
        drawer.run_js.assert_not_called()
        self.assertEqual(card.mock_calls, [])


class GroupOrderTests(unittest.TestCase):
    """clientapi.group_order: the one order of the group list (design 5.4) and the names shown (1.2)."""
    NOW = 2_000_000_000.0

    @staticmethod
    def row(key, label, **values):
        return dict(dict(group=key, label=label, unread=0, pending=0, not_scanned=False, alarm=False,
                         activity=None), **values)

    def test_three_bands_the_fourteen_days_and_the_order_in_each(self):
        from swall.clientapi import QUIET_AFTER, group_order
        now = self.NOW
        rows = [self.row("o/quiet", "Quiet", activity=now - QUIET_AFTER),
                self.row("o/edge", "Edge", activity=now - QUIET_AFTER + 1),
                self.row("o/unread", "Unread", activity=now - 99 * 86400, unread=1),
                self.row("o/pending", "Pending", pending=1),
                self.row("o/new", "New", not_scanned=True),
                self.row("o/alarm", "Alarm", alarm=True, muted=True),
                self.row("o/error", "Error", error="x", activity=now - 50 * 86400),
                self.row("o/muted-b", "b muted", muted=True, activity=now),
                self.row("o/muted-a", "A muted", muted=True, activity=now - 99 * 86400),
                self.row("o/old", "Old", activity=now - 30 * 86400),
                self.row("o/never", "Never")]
        group_order(rows, now)
        self.assertEqual([(g["group"], g["band"]) for g in rows], [
            # Newest first; none known after, by name. An alarm or an error is active, muted or not.
            ("o/edge", "active"), ("o/error", "active"), ("o/unread", "active"),
            ("o/alarm", "active"), ("o/new", "active"), ("o/pending", "active"),
            # By name, whatever came last (a new letter does not move a muted group up).
            ("o/muted-a", "muted"), ("o/muted-b", "muted"),
            # Fourteen days without a new letter, nothing to do: newest first.
            ("o/quiet", "quiet"), ("o/old", "quiet"), ("o/never", "quiet")])

    def test_quiet_after_fourteen_days(self):
        # The constant of design 5.4, by its value: 13 days without a new letter is active, 15 is quiet.
        from swall.clientapi import QUIET_AFTER, group_order
        self.assertEqual(QUIET_AFTER, 14 * 86400)
        rows = group_order([self.row("o/15", "Fifteen", activity=self.NOW - 15 * 86400),
                            self.row("o/13", "Thirteen", activity=self.NOW - 13 * 86400)], self.NOW)
        self.assertEqual([(g["group"], g["band"]) for g in rows], [("o/13", "active"), ("o/15", "quiet")])

    def test_without_muted_there_is_no_muted_band(self):
        from swall.clientapi import group_order
        rows = [self.row("o/a", "A", activity=self.NOW), self.row("o/b", "B")]
        self.assertEqual([g["band"] for g in group_order(rows, self.NOW)], ["active", "quiet"])
        self.assertNotIn("muted", {g["band"] for g in rows})

    def test_two_groups_named_alike_are_told_apart_by_their_keys(self):
        from swall.clientapi import group_order, shown_names
        self.assertEqual(shown_names({"a/notes": "Notes", "b/notes": "notes", "c/x": "Other"}),
                         {"a/notes": "Notes · a/notes", "b/notes": "notes · b/notes", "c/x": "Other"})
        self.assertEqual(shown_names({"a/notes": "Notes", "c/x": "Other"}), {"a/notes": "Notes", "c/x": "Other"})
        rows = group_order([self.row("b/notes", "notes"), self.row("a/notes", "Notes")], self.NOW)
        self.assertEqual([g["shown_name"] for g in rows], ["Notes · a/notes", "notes · b/notes"])

    def test_the_time_of_a_group_is_when_a_letter_was_seen_else_its_name(self):
        from datetime import datetime
        from swall.clientapi import activity_time
        now = self.NOW
        stamp = lambda seconds: datetime.fromtimestamp(seconds).isoformat()   # a name's time: local, no zone
        self.assertEqual(activity_time(now - 5, stamp(now - 86400), now), now - 5)
        self.assertEqual(activity_time(None, stamp(now - 86400), now), now - 86400)
        self.assertEqual(activity_time(None, stamp(now + 3600), now), now)          # a sender's clock a little ahead
        self.assertIsNone(activity_time(None, stamp(now + 3 * 86400), now))       # further ahead: not known
        self.assertEqual(activity_time(now - 5, stamp(now + 3 * 86400), now), now - 5)
        for broken in (None, "", "2026-13-01T00:00:00", 5):
            self.assertIsNone(activity_time(None, broken, now))
        self.assertIsNone(activity_time(True, None, now))
