"""群管理的离线端到端测试。仅在测试替身中将 HTTPS 克隆映射到本地裸仓库。"""
from contextlib import redirect_stdout
from functools import partial
from io import StringIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import Mock, patch

import main
from swall import changes, groupadmin as admin, history, hooks, send, workdirs
from swall.gitio import Git
from swall.scan import ack, scan
from swall.state import LockBusy, Store, pending_keys, read_json, write_json
from swall.webui import Api
from tests.git_fixture import RepositoryFixture

KEY = "Acme/chat"
LETTER = "20261201-1200-会议.md"


class CloneLocationTests(unittest.TestCase):
    """Exercise the real publication transaction without creating Git metadata."""

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.store = Store(self.root / "install/data")
        self.config = self.store.data.parent / "config.json"
        # TEMP may be inside the source tree. Use the fixture installation for both folder checks.
        self.enterContext(patch.object(admin, "ROOT", self.config.parent))
        self.enterContext(patch.object(workdirs, "candidates", partial(workdirs.candidates, root=self.config.parent)))
        write_json(self.config, dict(repos=[]))
        lookup = patch.object(admin, "_lookup", return_value=(
            KEY, {"permissions": {"push": True}}, "gh", Mock(return_value="alice")))
        lookup.start()
        self.addCleanup(lookup.stop)

        def clone(stage, key, branch):
            git = Mock(repo=stage / "repo")
            git.repo.mkdir()
            (git.repo / "fixture").touch()
            git.pin.return_value = "a" * 40
            git.objects.return_value = {"PROTOCOL.md": (b"100644", 2, "blob")}
            git.roster.return_value = ["alice"]
            git.contracts.return_value = "## 成员名单\n| 名字 | 平台 |\n| --- | --- |\n| alice | PC |\n".encode()
            return git

        transport = patch.object(admin, "_clone", side_effect=clone)
        self.clone = transport.start()
        self.addCleanup(transport.stop)
        # The working folders suggested by the check read .claude.json in the home folder: this test's own made-up
        # one, not the home folder the whole run shares (what another test put there would count).
        self.enterContext(patch("swall.workdirs.HOME", self.root / "home"))

    def add(self, **kwargs):
        return admin.add_group(self.config, self.store, KEY, **kwargs)

    def test_default_and_custom_preview(self):
        expected = admin.clone_path(self.store, KEY)
        self.assertEqual(self.add(dry_run=True)["path"], str(expected))
        dest = self.root / "chosen" / "new"
        self.assertEqual(self.add(dry_run=True, clone_dir=dest)["path"], str(dest))
        self.assertFalse(dest.parent.exists())
        self.assertFalse(self.store.data.exists())
        self.add(clone_dir=dest)
        self.assertTrue((dest / "fixture").is_file())
        self.assertEqual(self.add(clone_dir=expected)["status"], "已添加")
        self.assertEqual(read_json(self.config)["repos"][0]["path"], str(dest))
        admin.remove_group(self.config, self.store, KEY)
        self.assertTrue((dest / "fixture").exists())

    def test_picker_path_through_client(self):
        api = Api(read_json(self.config), self.store, config_path=self.config)
        dest = str(self.root / "clone")
        preview = api.client_add_group_check(KEY, None, dest)
        self.assertEqual((preview["path"], preview["workdir"], preview["workdir_candidates"]), (dest, None, []))
        with patch.object(api, "_reload_groups"):
            joined = api.client_add_group(KEY, None, True, preview["branch"], preview["status"], dest)
        self.assertEqual(joined["path"], dest)

    def test_the_check_lists_the_clones_found_but_not_the_clone_folder_chosen(self):
        # Nothing is filled in. Found in the default work folder: the group's own owner/name folder and a folder
        # directly in it. Chosen as the group's clone, a folder is no longer offered: linking would refuse it.
        api = Api(read_json(self.config), self.store, config_path=self.config)
        work = self.config.parent / "work"
        nested, mine = work.joinpath(*KEY.split("/")), work / "my-chat"
        for folder in (nested, mine):
            (folder / ".git").mkdir(parents=True)
            (folder / ".git/config").write_text('[remote "origin"]\n\turl = git@github.com:%s.git\n' % KEY, "utf-8")
        found = [{"path": str(nested.resolve()), "source": "default"}, {"path": str(mine.resolve()), "source": "default"}]
        preview = api.client_add_group_check(KEY)
        self.assertEqual((preview["path"], preview["workdir"], preview["workdir_candidates"]),
                         (str(admin.clone_path(self.store, KEY)), None, found))
        with patch.object(admin, "clone_destination", return_value=(mine.resolve(), True)):
            preview = api.client_add_group_check(KEY, None, str(mine.resolve()))
        self.assertEqual((preview["path"], preview["reuse"]), (str(mine.resolve()), True))
        self.assertEqual(preview["workdir_candidates"], found[:1])

    def test_reject_invalid_destinations_before_clone(self):
        for dest in ("relative", self.config, self.config / "child", self.store.data / "settings"):
            with self.subTest(dest=dest), self.assertRaisesRegex(ValueError, "空目录"):
                self.add(dry_run=True, clone_dir=dest)
        self.clone.assert_not_called()

    def test_clone_and_workdir_must_be_separate(self):
        dest = self.root / "chosen"
        dest.mkdir()
        with patch.object(admin, "_clone_root"), self.assertRaises(ValueError) as raised:
            self.add(clone_dir=dest, workdir=dest, dry_run=True)
        self.assertEqual(raised.exception.ui_code, "workdir_overlap")
        self.clone.assert_not_called()

    def test_custom_checkout_requires_matching_identity(self):
        dest = self.root / "chosen"
        with patch.object(admin, "_clone_identity", return_value=["original"]):
            self.add(clone_dir=dest)
        entry, = read_json(self.config)["repos"]
        with (patch.object(admin, "_clone_identity", side_effect=[["original"], ["changed"]]),
              patch.object(admin, "_checkout") as checkout):
            admin.update_copy(self.store, KEY, entry, "a" * 40)
            admin.update_copy(self.store, KEY, entry, "b" * 40)
            checkout.assert_called_once_with(dest, "a" * 40, force=False)

    def test_empty_destination_rollback(self):
        dest = self.root / "empty"
        dest.mkdir()
        with patch.object(admin, "_publish", side_effect=OSError), self.assertRaises(OSError):
            self.add(clone_dir=dest)
        self.assertEqual(list(dest.iterdir()), [])
        self.add(clone_dir=dest)
        self.assertTrue((dest / "fixture").exists())

    def test_wrong_or_matching_clone(self):
        dest = self.root / "existing"
        dest.mkdir()
        note = dest / "keep"
        note.write_bytes(b"local")
        with patch.object(admin, "Git") as git:
            git.return_value.text.return_value = str(dest)
            git.return_value.run.return_value.stdout = b"https://github.com/other/chat"
            with self.assertRaisesRegex(ValueError, "空目录"):
                self.add(clone_dir=dest)
            self.clone.assert_not_called()
            git.return_value.run.return_value.stdout = b"https://github.com/Acme/chat.git"
            with patch.object(admin, "check_origin"):
                for dry_run in (True, False):
                    with self.assertRaises(ValueError) as refused:
                        self.add(clone_dir=dest, group="docs", dry_run=dry_run)
                    self.assertEqual(refused.exception.ui_code, "subgroup_own_clone")
                git.return_value.fetch.assert_not_called()
                self.clone.assert_not_called()
            with patch.object(admin, "check_origin") as check:
                self.add(clone_dir=dest)
            self.assertEqual(check.call_count, 2)
            git.return_value.fetch.assert_called_once_with("main")
            admin.update_copy(self.store, KEY, read_json(self.config)["repos"][0], "b" * 40)
            self.assertNotIn("checkout", [c.args[0] for c in git.return_value.run.call_args_list])
        self.assertEqual(list(dest.iterdir()), [note])
        self.assertEqual(note.read_bytes(), b"local")

    def test_create_uses_preview_destination(self):
        from swall import bridgeadmin
        dest = self.root / "create"
        with (patch.object(bridgeadmin, "_check_origin"), patch.object(send, "require_new_bridge"),
              patch.object(bridgeadmin, "render_template", return_value={}),
              patch.object(bridgeadmin, "_publish", return_value="b" * 40), patch.object(admin, "_checkout")):
            preview = bridgeadmin.create_bridge(self.config, self.store, KEY, clone_dir=dest)
            self.assertEqual(preview["clone_dir"], str(dest))
            self.assertFalse(dest.exists())
            bridgeadmin.create_bridge(self.config, self.store, KEY, preview_hash=preview["preview_hash"])
        self.assertEqual(read_json(self.config)["repos"][0]["path"], str(dest))


def add_command(entry):
    """The user adds a command of their own after a hook of this installation's (an argument, to one without a shell):
    it is theirs from then on. Returns the entry."""
    if "args" in entry:
        entry["args"] = [*entry["args"], "--mine"]
    else:
        entry["command"] += " && echo mine"
    return entry


class GroupAdminFixture(RepositoryFixture):
    clone_names = ("writer", "workspace")
    author, email = "alice", "alice@example.invalid"

    @staticmethod
    def seed_files(root):
        bridge = root / ".bridge"
        (bridge / "inbox").mkdir(parents=True)
        (bridge / "status").mkdir()
        (bridge / "PROTOCOL.md").write_bytes(b"v1")
        (bridge / "contracts.md").write_text(
            "## 成员名单\n| 名字 | 平台 |\n| --- | --- |\n| alice | PC |\n| bob | PC |\n", encoding="utf-8")
        (bridge / "status/alice.md").write_text("## 当前状态\n开会", encoding="utf-8")
        (bridge / "inbox" / LETTER).write_text(
            "---\nfrom: alice\nto: bob\ntype: 提问\n---\n开会吗？\n## 已读确认\n- [ ] bob\n", encoding="utf-8")
        (root / "project.txt").write_bytes(b"project")

    def setUp(self):
        super().setUp()
        home = self.folder / "home"
        home.mkdir(exist_ok=True)
        self.enterContext(patch.dict(os.environ, HOME=str(home), USERPROFILE=str(home),
                                     CODEX_HOME=str(home / ".codex"), CLAUDE_CONFIG_DIR=str(home / ".claude")))
        self.writer, self.work = self.clones
        self.work.run("remote", "set-url", "origin", "git@github.com:acme/chat.git")
        self.settings = self.work.repo / ".claude/settings.local.json"
        self.store = Store(self.folder / "install/data")
        self.config = self.store.data.parent / "config.json"
        # TEMP may be inside the source tree. Use the fixture installation for both folder checks.
        self.enterContext(patch.object(admin, "ROOT", self.config.parent))
        self.enterContext(patch.object(workdirs, "candidates", partial(workdirs.candidates, root=self.config.parent)))
        write_json(self.config, dict(repos=[], gh_path=sys.executable, claude_path=sys.executable,
                                     max_letter_bytes=65536, max_analyses_per_scan=5,
                                     analysis_timeout_sec=3, custom={"keep": True}))
        self.before = self.config.read_bytes()
        self.login = "Bob"
        self.push = True
        self.tip = self.writer.text("rev-parse", "HEAD")

        def github(argv, *, timeout, tools=None):
            if argv[-1].startswith("body=sage-join-request v1"):
                return b'{"id":11}'
            self.assertEqual(timeout, 20)
            self.assertEqual(Path(argv[0]).resolve(), Path(sys.executable).resolve())
            if argv[1:] == ["api", "user", "--jq", ".login"]:
                return self.login.encode()
            if argv[2:] == [f"repos/{KEY}/comments", "--paginate", "--slurp"]:
                return b"[[]]"
            self.assertEqual(argv[1], "api")
            self.assertEqual(argv[2].casefold(), "repos/acme/chat")
            return json.dumps({"full_name": KEY, "permissions": {"push": self.push}}).encode()

        gh = patch("swall.send._gh", side_effect=github)
        self.gh = gh.start()
        self.addCleanup(gh.stop)
        original = Git.run

        def local(git, *args, **kwargs):
            if args[0] == "clone":
                self.assertEqual(args[-2], "https://github.com/" + KEY + ".git")
                self.assertIs(kwargs.pop("https_only"), True)
                self.assertIn("--no-recurse-submodules", args)
                self.assertIn("--no-checkout", args)
                args = (*args[:-2], str(self.origin), args[-1])
            elif args[:3] == ("config", "protocol.allow", "never"):
                # 仅测试数据允许后续扫描 fetch 本机的裸仓库。
                original(git, "config", "protocol.file.allow", "always")
                original(git, "config", "user.name", "Fixture")
                original(git, "config", "user.email", "fixture@example.invalid")
            return original(git, *args, **kwargs)

        transport = patch.object(Git, "run", local)
        transport.start()
        self.addCleanup(transport.stop)

        # 仅在核对仓库身份时模拟 GitHub。传输层必须看到裸仓库的真实本地路径。
        origin_target = send._origin_target

        def fixture_target(git, *flags):
            kind, url = origin_target(git, *flags)
            if kind == "literal" and Path(url) == self.origin:
                return "github", KEY.casefold()
            return kind, url

        target = patch.object(send, "_origin_target", fixture_target)
        target.start()
        self.addCleanup(target.stop)
        # The working folders suggested when joining read .claude.json in the home folder: this test's own made-up
        # one, not the home folder the whole run shares (what another test put there would count).
        self.enterContext(patch("swall.workdirs.HOME", home))

    def add(self, **kw):
        return admin.add_group(self.config, self.store, "acme/chat", **kw)

    def publish(self, path, value):
        target = self.writer.repo / path
        if value is None:
            target.unlink()
        else:
            target.write_bytes(value)
        self.writer.run("add", "--all")
        self.writer.run("commit", "-m", "更新")
        self.writer.run("push", "origin", "HEAD")
        return self.writer.text("rev-parse", "HEAD")

    def scan(self, analyzer):
        self.assertEqual(scan(read_json(self.config), self.store, analyzer=analyzer, change_analyzer=analyzer,
                              status_analyzer=analyzer, launch=Mock(), gh_runner=lambda _: b""), [])


class GroupAdminTests(GroupAdminFixture):
    def test_parse_link(self):
        for link in ("github.com/acme/chat", "acme/chat", "https://github.com/acme/chat.git", "git@github.com:acme/chat.git"):
            self.assertEqual(admin.parse_link(link), "acme/chat")
        for link in ("", "file:///repo", "../chat", "acme/..", "acme/chat.git.git", "acme/chat/",
                     "git://github.com/acme/chat", "https://github.com.example/acme/chat",
                     "https://u@github.com/acme/chat", "acme/chat?x", "acme/chat\n", "acme/chat;id"):
            with self.subTest(link=link), self.assertRaises(ValueError):
                admin.parse_link(link)

    def test_no_bridge_status_in_check_add_and_cli_rolls_back(self):
        self.publish(".bridge/PROTOCOL.md", None)
        config = read_json(self.config)
        api = Api(config, self.store, config_path=self.config)
        expected = dict(ok=False, status="no_bridge", key=KEY, github=KEY, branch="main", can_create=True,
                        error="该仓库还没有桥", path=str(admin.clone_path(self.store, KEY)), reuse=False,
                        code="no_bridge", exposure="unknown")
        self.assertEqual(api.client_add_group_check(KEY), dict(expected, workdir_candidates=[], one_click=False))
        self.assertEqual(api.client_add_group(KEY, confirm=True), expected)
        self.push = False
        self.assertFalse(api.client_add_group_check(KEY)["can_create"])
        with redirect_stdout(StringIO()) as output:
            code = main.main(["add-group", KEY], config=config, store=self.store)
        self.assertEqual(code, 1)
        result = json.loads(output.getvalue())
        self.assertIs(result["ok"], False)
        self.assertEqual(result["status"], "no_bridge")
        self.assertIn("create-bridge", result["error"])
        self.assertEqual(self.before, self.config.read_bytes())
        self.assertFalse(self.store.data.exists())

    def test_nonmember_is_enrolled_during_add(self):
        self.publish(".bridge/contracts.md", "## 成员名单\n| 名字 | 平台 |\n| --- | --- |\n| alice | PC |\n".encode())
        self.assertTrue(self.add()["ok"])
        remote = Git(self.origin)
        tip = remote.text("rev-parse", "main")
        self.assertNotIn("Bob", remote.roster("main"))   # 本机还没审过名单：先不登记，待办保留
        self.assertTrue(self.store.read()["roster_retry"][KEY])
        from swall import invites
        cfg = read_json(self.config)
        repo, = cfg["repos"]
        with self.store.edit() as state:
            state["repos"].setdefault(invites.group_key(repo), {}).update(
                approved_sha=tip, last_sha=tip, pending_warnings=[])
        invites.follow_up(self.config, cfg, repo, self.store, None, now=100)
        self.assertIn("Bob", remote.roster("main"))
        self.assertEqual(set(remote.diff_modes("main^", "main")), {".bridge/contracts.md"})
        self.assertEqual(self.store.read()["notices"][0]["kind"], "joined_group")

    def test_readonly_leave_cleans_only_this_groups_local_data(self):
        write_json(self.store.data / "settings.json", dict(ai_backend="claude", ai_config_backend=None))
        self.push = False
        self.add(workdir=self.work.repo)
        item = dict(repo=KEY, filename=LETTER, fingerprint="test-letter")
        self.store.put(item)
        handoff = self.store.handoff_path(item)
        handoff.parent.mkdir(exist_ok=True, parents=True)
        handoff.write_text("handoff", encoding="utf8")
        with self.store.edit() as state:
            state["invite_checks"] = {KEY: 10, "other/group": 20}
            state["outbox"] = {"one": {"group": KEY}, "two": {"group": "other/group"}}
            state["published"] = {KEY: {}, "other/group": {}}
            state["send_previews"] = {KEY: {}, "other/group": {}}
            state["send_receipts"] = {KEY: {}, "other/group": {}}
            state["activity_at"] = {KEY: 1.0, "other/group": 2.0}
        write_json(self.store.data / "settings.json", {"starred": {KEY: [LETTER], "other/group": ["keep"]}})
        original = self.settings.read_bytes()
        preview = admin.leave_group(self.config, self.store, KEY)
        self.assertTrue(preview["local_only"])
        self.assertEqual(self.settings.read_bytes(), original)
        admin.leave_group(self.config, self.store, KEY, preview_hash=preview["preview_hash"])
        self.assertFalse(self.store.pending() or handoff.exists())
        self.assertEqual(set(self.store.read()["outbox"]), {"two"})
        self.assertEqual(set(self.store.read()["published"]), {"other/group"})
        self.assertEqual(set(self.store.read()["send_previews"]), {"other/group"})
        self.assertEqual(set(self.store.read()["send_receipts"]), {"other/group"})
        self.assertEqual(self.store.read()["activity_at"], {"other/group": 2.0})
        self.assertFalse(admin.clone_path(self.store, KEY).parent.exists())
        self.assertEqual(self.store.read()["invite_checks"], {"other/group": 20})
        self.assertFalse(self.store.read().get("join_requests"))
        self.assertEqual(read_json(self.store.data / "settings.json")["starred"], {"other/group": ["keep"]})
        # The working folder loses what this installation wrote into it, as unlinking takes it back: here all the
        # settings held, so the file goes, and nothing stays recorded.
        self.assertFalse(self.settings.exists())
        self.assertFalse((self.config.parent / "data/hook_folders.json").exists())
        self.assertEqual(self.work.text("rev-parse", "HEAD"), self.tip)
        self.assertEqual(Git(self.origin).text("rev-parse", "main"), self.tip)

    def test_idempotent_and_canonical_key(self):
        self.add(me="ALICE")
        entry, = read_json(self.config)["repos"]
        # No label: one is only the user's own (groupadmin.set_group_label).
        self.assertEqual((entry["key"], entry["me"], entry.get("label")), (KEY, "alice", None))
        before = self.config.read_bytes()
        with patch.object(admin, "_clone", side_effect=AssertionError):
            self.assertEqual(self.add()["status"], "已添加")
        self.assertEqual(before, self.config.read_bytes())

    def test_historical_departed_sender_and_active_readers(self):
        raw = self.writer.contracts(self.tip).decode().replace("alice | PC", "alice | 已退出（2026-12-01）")
        self.publish(".bridge/contracts.md", raw.encode())
        self.add()
        self.scan(Mock())
        api = Api(read_json(self.config), self.store, config_path=self.config)
        chat = api.chat_data(KEY)
        self.assertEqual([m["id"] for m in chat["members"]], ["bob"])
        self.assertIn(dict(id="alice", departed=True, state="departed"), chat["member_info"])
        row, = chat["messages"]
        self.assertTrue(row["departed"])
        self.assertEqual(row["sender"], "alice")
        self.assertEqual(row["readers"], ["bob"])

    def test_group_label_validates_persists_and_reloads_drawer(self):
        self.add()
        before = read_json(self.config)
        api = Api(before, self.store, config_path=self.config)
        original = self.config.read_bytes()
        invalid = [(KEY, v) for v in ("字" * 41, "a\nb", "a\r", "a\x00b", None)]
        for group, label in invalid + [("demo/proj", "新名")]:
            with self.subTest(group=group, label=label):
                result = api.set_group_label(group, label)
                self.assertFalse(result["ok"])
                self.assertTrue(result["error"])
                self.assertEqual(self.config.read_bytes(), original)
        for name in ("群", "字" * 40):
            self.assertEqual(api.set_group_label(KEY, "  " + name + "  "), dict(ok=True, group=KEY, label=name))
            self.assertEqual(api.drawer_data()["groups"][0]["label"], name)
            before["repos"][0]["label"] = name
            self.assertEqual(read_json(self.config), before)
        # Nothing but blanks: the name given here goes and the group's own is back (the repository's here).
        del before["repos"][0]["label"]
        for blank in ("", "   "):
            api.set_group_label(KEY, "x")
            self.assertEqual(api.set_group_label(KEY, blank), dict(ok=True, group=KEY, label="chat"))
            self.assertEqual(api.drawer_data()["groups"][0]["label"], "chat")
            self.assertEqual(read_json(self.config), before)

    def test_remove_clears_only_its_reminder_override(self):
        self.add()
        api = Api(read_json(self.config), self.store, config_path=self.config)
        path = self.store.data / "settings.json"
        settings = dict(reminder_mode="normal", group_reminder_modes={KEY: "focus", "demo/proj": "dnd"})
        write_json(path, settings)
        self.assertTrue(api.set_reminder_mode("focus", KEY)["ok"])
        letter, other = (self.store.key(group, "20261210-1000-pears.md", "f" * 64) for group in (KEY, "demo/proj"))
        with self.store.edit() as state:
            state.update(tray_repos=[KEY], tray_letters=[letter], known={letter: 1.0, other: 1.0})
            state["repos"].setdefault(KEY, {}).update(pending_warnings=["config.ini"], last_sha="a" * 40)
        admin.remove_group(self.config, self.store, KEY, dry_run=True)
        self.assertEqual(read_json(path), settings)
        with patch("swall.health.ring") as ring:
            admin.remove_group(self.config, self.store, KEY)
        ring.assert_called_with(self.store.data)   # nothing of it waits any more: the tray stops blinking at once
        state = self.store.read()
        self.assertEqual((pending_keys(state), list(state["known"])), (set(), [other]))
        del settings["group_reminder_modes"][KEY]
        self.assertEqual(read_json(path), settings)
        self.assertFalse(api.set_reminder_mode("dnd", KEY)["ok"])
        self.assertEqual(read_json(path), settings)

    def test_group_activity_uses_latest_filename_and_sorts_both_lists(self):
        first, second = "acme/chat", "demo/proj"
        config = read_json(self.config)
        config["repos"] = [dict(github=g, label=l, me="bob", path=str(self.writer.repo), branch="main")
                           for g, l in ((first, "B"), (second, "A"))]
        api = Api(config, self.store)

        def check(expected):
            for rows in (api.drawer_data()["groups"], api.client_groups()):
                self.assertEqual([(r["group"], r["last_activity"]) for r in rows], expected)

        recent = "2026-12-02T09:45:00"
        early = "2026-12-01T12:00:00"
        (self.writer.repo / ".bridge/archive").mkdir()
        sha = self.publish(".bridge/archive/20261202-0945-归档.md",
                           (self.writer.repo / ".bridge/inbox" / LETTER).read_bytes())
        check([(second, None), (first, None)])
        with self.store.edit() as state:
            state["repos"][first] = dict(checked_sha=sha)
        check([(first, recent), (second, None)])
        with self.store.edit() as state:
            state["repos"][second] = dict(checked_sha=self.tip)
        check([(first, recent), (second, early)])
        with self.store.edit() as state:
            state["repos"][second]["checked_sha"] = sha
        check([(second, recent), (first, recent)])

    def test_a_name_in_the_future_does_not_keep_a_group_on_top(self):
        # T37: the order follows when a letter was first seen here (activity_at), not the time its sender wrote in its
        # name. The old order (last_activity, from the name) keeps the group with a letter "of 2099" first for good.
        first, second = "acme/chat", "demo/proj"
        config = read_json(self.config)
        config["repos"] = [dict(github=g, label=l, me="bob", path=str(self.writer.repo), branch="main")
                           for g, l in ((first, "B"), (second, "A"))]
        api = Api(config, self.store)
        future = self.publish(".bridge/inbox/20990101-0000-未来.md",
                              (self.writer.repo / ".bridge/inbox" / LETTER).read_bytes())
        with self.store.edit() as state:
            state["repos"][first] = dict(checked_sha=future)
            state["repos"][second] = dict(checked_sha=self.tip)

        def order():
            rows = api.drawer_data()["groups"]
            self.assertEqual([g["group"] for g in api.client_groups()], [g["group"] for g in rows])
            return rows

        rows = order()
        old = sorted(sorted(rows, key=lambda g: g["label"]), key=lambda g: g["last_activity"] or "", reverse=True)
        self.assertEqual([g["group"] for g in old], [first, second])
        # Nothing seen here yet: a name more than a day ahead says no time.
        self.assertEqual([g["group"] for g in rows], [second, first])
        now = time.time()
        with self.store.edit() as state:
            state["activity_at"] = {first: now - 2 * 86400, second: now - 3600}
        self.assertEqual([g["group"] for g in order()], [second, first])
        with self.store.edit() as state:
            state["activity_at"][first] = now - 60   # a new letter seen there: it goes up
        rows = order()
        self.assertEqual([g["group"] for g in rows], [first, second])
        self.assertEqual([g["band"] for g in rows], ["active", "active"])   # both have an unread letter
        # The stars and the announcement's groups come in the same order, not the configuration's (first, second).
        self.assertTrue(api.star_topic(first, LETTER, True)["ok"])
        self.assertTrue(api.star_topic(second, LETTER, True)["ok"])
        with self.store.edit() as state:
            state["activity_at"][first] = now - 2 * 86400
        data = api.drawer_data()
        self.assertEqual([g["group"] for g in data["groups"]], [second, first])
        self.assertEqual([s["group"] for s in data["starred"]], [second, first])
        # A refresh of one group (as after its scan) keeps the one order: neither the group refreshed nor its stars
        # are put first.
        part = api.drawer_data(groups=[first])
        self.assertEqual([g["group"] for g in part["groups"]], [second, first])
        self.assertEqual([s["group"] for s in part["starred"]], [second, first])
        with patch("swall.announcements.is_admin", return_value=True):
            self.assertEqual([r["group"] for r in api.admin_groups()["groups"]], [second, first])
            self.assertEqual([r["group"] for r in Api(config, self.store).admin_groups(True)["groups"]], [second, first])

    def test_dry_run_leaves_no_files(self):
        before = {p: p.stat().st_mtime_ns for p in self.folder.rglob("*") if p.is_file()}
        self.assertEqual(self.add(workdir=self.work.repo, dry_run=True)["status"], "将加入")
        self.assertEqual(before, {p: p.stat().st_mtime_ns for p in self.folder.rglob("*") if p.is_file()})
        self.assertFalse(self.store.data.exists())
        self.assertFalse(self.settings.parent.exists())

    def test_origin_mismatch_and_invalid_settings(self):
        write_json(self.store.data / "settings.json", dict(ai_backend="claude", ai_config_backend=None))
        self.work.run("remote", "set-url", "origin", "https://github.com/demo/proj")
        with self.assertRaisesRegex(ValueError, "origin"):
            self.add(workdir=self.work.repo)
        self.work.run("remote", "set-url", "origin", "https://github.com/acme/chat")
        self.settings.parent.mkdir()
        self.settings.write_bytes(b"{bad")
        with self.assertRaisesRegex(ValueError, "Claude"):
            self.add(workdir=self.work.repo)
        self.assertEqual(self.settings.read_bytes(), b"{bad")
        self.assertFalse(self.settings.with_suffix(".json.bak").exists())
        self.assertEqual(self.before, self.config.read_bytes())
        self.assertFalse(admin.clone_path(self.store, KEY).parent.exists())

    def test_config_failure_restores_clone_hook_and_backup(self):
        write_json(self.store.data / "settings.json", dict(ai_backend="claude", ai_config_backend=None))
        write_json(self.settings, {"user": "keep"})
        backup = self.settings.with_suffix(".json.bak")
        backup.write_bytes(b"old backup")
        original = self.settings.read_bytes()
        with patch.object(admin, "write_json", side_effect=PermissionError), self.assertRaises(PermissionError):
            self.add(workdir=self.work.repo)
        self.assertEqual(self.config.read_bytes(), self.before)
        self.assertEqual(self.settings.read_bytes(), original)
        self.assertEqual(backup.read_bytes(), b"old backup")
        self.assertFalse(admin.clone_path(self.store, KEY).parent.exists())

    def assert_readonly(self, reason):
        self.assertEqual(self.add()["status"], "只读加入")
        entry, = read_json(self.config)["repos"]
        self.assertIs(entry["readonly"], True)
        self.assertEqual(entry["readonly_reason"], reason)
        ai = Mock(side_effect=AssertionError("只读群调用了模型"))
        self.scan(ai)
        ack(self.store, KEY, self.tip)
        self.scan(ai)
        self.publish(".bridge/PROTOCOL.md", b"changed")
        self.scan(ai)
        ai.assert_not_called()
        api = Api(read_json(self.config), self.store, config_path=self.config)
        for row in (api.client_groups()[0], api.drawer_data()["groups"][0]):
            self.assertEqual((row["scope"], row["readonly_reason"]), ("bridge", reason))
        with self.assertRaisesRegex(ValueError, "只读"):
            send.deliver_compose({}, entry, self.store, [], "", "", "", False, "", "")
        with self.assertRaisesRegex(ValueError, "只读"):
            send.deliver({}, entry, self.store, {})
        with self.assertRaisesRegex(ValueError, "只读"):
            send.deliver_inbox_read({}, entry, self.store, {}, lang="zh")

    def test_unknown_version_is_readonly(self):
        self.tip = self.publish(".bridge/VERSION", b"9\n")
        self.assert_readonly("该群协议版本较新，请更新 Dot Bridge")

    def test_no_push_is_readonly(self):
        self.push = False
        self.assert_readonly("没有推送权限")

    def test_first_review_detached_sparse_and_report_by_workdir(self):
        self.add(workdir=self.work.repo)
        entry, = read_json(self.config)["repos"]
        git = Git(entry["path"])
        ai = Mock(side_effect=AssertionError("初审调用了模型"))
        self.scan(ai)
        ai.assert_not_called()
        record = self.store.read()["repos"][KEY]
        self.assertEqual(record["pending_warnings"], [changes.FIRST_BRIDGE])
        self.assertEqual(record["first_members"], ["alice", "bob"])
        for lang in ("zh", "en", "ja"):
            row, = changes.warning_rows(self.store, KEY, record, lang, with_detail=True)
            self.assertEqual(row["review_url"], f"https://github.com/{KEY}/tree/{self.tip}/.bridge")
            self.assertIn(".bridge/", row["baseline_notice"])
        with self.assertRaisesRegex(ValueError, "首次加入"):
            send.deliver({}, entry, self.store, {})
        self.assertFalse((git.repo / ".bridge").exists())
        (self.work.repo / "project.txt").write_bytes(b"dirty")
        ack(self.store, KEY, self.tip)
        self.assertEqual(git.text("rev-parse", "HEAD"), self.tip)
        self.assertEqual(git.run("symbolic-ref", "-q", "HEAD", check=False).returncode, 1)
        self.assertEqual({p.name for p in git.repo.iterdir()}, {".git", ".bridge"})
        next_sha = self.publish(".bridge/PROTOCOL.md", b"v2")
        cfg = read_json(self.config)
        cfg["max_analyses_per_scan"] = cfg["max_change_analyses_per_scan"] = 0
        self.assertEqual(scan(cfg, self.store, launch=Mock(), gh_runner=lambda _: b""), [])
        self.assertEqual((git.repo / ".bridge/PROTOCOL.md").read_bytes(), b"v1")
        out = StringIO()
        with redirect_stdout(out):
            self.assertEqual(main.main(["session-report", "--repo", str(self.work.repo)],
                                       config=cfg, store=self.store), 0)
        self.assertIn(f"已审只读副本的提交：{self.tip}", out.getvalue())
        self.assertIn(str(git.repo / ".bridge"), out.getvalue())
        self.assertNotIn(str(self.work.repo), out.getvalue())
        self.assertIn("只能通过 Dot Bridge", out.getvalue())
        self.assertNotIn("ff-only", out.getvalue())
        ack(self.store, KEY, next_sha)
        self.assertEqual((git.repo / ".bridge/PROTOCOL.md").read_bytes(), b"v2")
        self.assertEqual(self.work.text("rev-parse", "HEAD"), self.tip)
        self.assertEqual((self.work.repo / "project.txt").read_bytes(), b"dirty")

    def test_hook_merge_and_removal_preserve_other_group(self):
        write_json(self.store.data / "settings.json", dict(ai_backend="claude", ai_config_backend=None))
        self.add()
        extra = {"type": "command", "command": "custom session-report"}
        write_json(self.settings, {"hooks": {"SessionStart": [{"hooks": [extra]}]}})
        original = self.settings.read_bytes()
        backup = self.settings.with_suffix(".json.bak")
        for _ in range(2):
            admin.link_workdir(self.config, self.store, KEY, self.work.repo)
        self.assertEqual(backup.read_bytes(), original)
        merged = read_json(self.settings)
        hooks = [h for group in merged["hooks"]["SessionStart"] for h in group["hooks"]]
        self.assertEqual(len(hooks), 2)   # the user's own and the session report (the reminder)
        self.assertIn(extra, hooks)
        self.assertEqual(merged["env"]["BRIDGE_ME"], "bob")
        linked = self.settings.read_bytes()
        repo = admin.clone_path(self.store, KEY)
        other = "demo/proj"
        item = dict(repo=KEY, filename=LETTER, fingerprint="f")
        self.store.put(item)
        handoff = self.store.handoff_path(item)
        handoff.parent.mkdir(parents=True)
        handoff.write_bytes(b"handoff")
        # The verification records are in the handoff folder itself; each group's files in a folder of its own.
        record = handoff.parent.parent / ("a" * 24 + ".json")
        unrelated = handoff.parent.parent / ("b" * 24 + ".json")
        write_json(record, {"repo": KEY})
        write_json(unrelated, {"repo": other})
        note = handoff.parent.parent / "notes.json"
        write_json(note, {"repo": KEY})
        history_cache = history._cache_path(self.store.data, KEY)
        write_json(history_cache, {})
        write_json(changes._directory(self.store, KEY) / "file", {})
        with self.store.edit() as state:
            state["repos"] = {KEY: {}, other: {"keep": True}}
            state["seen"] = {self.store.item_key(item): 1}
            state["shown"] = {self.store.item_key(item): 2}
        write_json(self.store.data / "settings.json", {"remarks": {KEY: {}, other: {"alice": "A"}}})
        admin.remove_group(self.config, self.store, KEY, dry_run=True)
        self.assertTrue(repo.exists())
        self.assertEqual(linked, self.settings.read_bytes())
        admin.remove_group(self.config, self.store, KEY)
        self.assertEqual(read_json(self.config)["repos"], [])
        self.assertTrue(read_json(self.config)["custom"]["keep"])
        self.assertEqual(self.store.read()["repos"], {other: {"keep": True}})
        self.assertEqual(self.store.read()["seen"], {})
        self.assertEqual(self.store.read()["shown"], {})
        self.assertEqual(self.store.pending(), [])
        self.assertEqual(read_json(self.store.data / "settings.json")["remarks"], {other: {"alice": "A"}})
        self.assertEqual(read_json(self.settings), json.loads(original))
        self.assertEqual(self.settings.read_bytes(), original)
        self.assertFalse(backup.exists())
        self.assertTrue((self.work.repo / "project.txt").exists())
        self.assertTrue(unrelated.exists())
        self.assertTrue(note.exists())
        for path in (handoff, handoff.parent, record, history_cache, changes._directory(self.store, KEY), repo.parent):
            self.assertFalse(path.exists(), path)

    def test_removal_accepts_root_alias_and_rejects_link_below_root(self):
        self.add()

        def link(directory, target):
            if sys.platform == "win32":
                from _winapi import CreateJunction
                CreateJunction(str(target), str(directory))
            else:
                directory.symlink_to(target, target_is_directory=True)

        alias = self.folder / "alias"
        link(alias, self.store.data)
        store = Store(alias)
        admin.remove_group(self.config, store, KEY, dry_run=True)
        target = self.store.data / "other-group-cache"
        target.mkdir()
        path = history._cache_path(self.store.data, KEY)
        (target / path.name).write_bytes(b"keep")
        link(path.parent, target)
        with self.assertRaisesRegex(ValueError, "链接"):
            admin.remove_group(self.config, store, KEY)
        self.assertEqual((target / path.name).read_bytes(), b"keep")
        self.assertTrue(read_json(self.config)["repos"])

    def test_remove_legacy_repo_preserves_worktree(self):
        cfg = read_json(self.config)
        cfg["repos"] = [dict(name="proj", github="demo/proj", path=str(self.work.repo), me="alice", branch="main")]
        write_json(self.config, cfg)
        admin.remove_group(self.config, self.store, "Demo/proj")
        self.assertEqual(self.work.text("rev-parse", "HEAD"), self.tip)
        self.assertTrue((self.work.repo / ".bridge/PROTOCOL.md").exists())

    def test_default_branch_and_clone_suggested(self):
        self.writer.run("switch", "-c", "develop")
        self.publish(".bridge/PROTOCOL.md", b"branch")

        def default_branch(argv, **kw):
            if argv[2] == "user":
                return self.login.encode()
            return json.dumps(dict(full_name=KEY, permissions=dict(push=True), default_branch="develop")).encode()

        self.gh.side_effect = default_branch
        api = Api(read_json(self.config), self.store, config_path=self.config)
        self.assertTrue(api.client_set_preferences(dict(default_workdir=str(self.folder)))["ok"])
        self.assertTrue(api.client_set_preferences(dict(default_workdir=str(self.work.repo)))["ok"])
        # The default folder is a clone of the group's repository: suggested, not filled in.
        result = api.client_add_group_check(KEY)
        self.assertEqual((result["branch"], result["workdir"]), ("develop", None))
        self.assertEqual(result["workdir_candidates"], [{"path": str(self.work.repo.resolve()), "source": "default"}])
        self.work.run("remote", "set-url", "origin", "https://github.com/other/project")
        result = api.client_add_group_check(KEY, "main")
        self.assertEqual((result["workdir"], result["workdir_candidates"]), (None, []))
        self.assertFalse(api.client_add_group(KEY, str(self.work.repo), True)["ok"])

    def test_custom_branch_and_unreadable_repo(self):
        self.writer.run("switch", "-c", "bridge")
        self.publish(".bridge/PROTOCOL.md", b"branch")
        self.add(branch="bridge")
        entry, = read_json(self.config)["repos"]
        self.assertEqual(entry["branch"], "bridge")
        self.assertEqual(Git(entry["path"]).pin("bridge"), self.writer.text("rev-parse", "HEAD"))
        saved = self.config.read_bytes()
        self.gh.side_effect = RuntimeError("没有读取权限")
        with self.assertRaisesRegex(ValueError, "读取权限"):
            self.add()
        self.assertEqual(saved, self.config.read_bytes())

    def test_clone_directory_cannot_overlap_another_group(self):
        cfg = read_json(self.config)
        dest = admin.clone_path(self.store, KEY)
        cfg["repos"].append(dict(github="demo/proj", path=str(dest.parent), me="alice", branch="main"))
        write_json(self.config, cfg)
        with patch.object(admin, "_clone", side_effect=AssertionError), self.assertRaisesRegex(ValueError, "重叠"):
            self.add()
        self.assertFalse(dest.parent.exists())

    def test_a_group_is_dated_when_it_is_joined(self):
        # Joining dates the group here (activity_at, the group list's order), a time kept from before it was left
        # is not taken; the group starts in the active band.
        with self.store.edit() as state:
            state["activity_at"] = {KEY: 1.0}
        before = time.time()
        self.add()
        seen = self.store.read()["activity_at"][KEY]
        self.assertTrue(before <= seen <= time.time())

    def test_rejoin_discards_previous_approval(self):
        with self.store.edit() as state:
            state["repos"][KEY] = {"approved_sha": self.tip, "last_sha": self.tip, "pending_warnings": []}
        self.add()
        self.assertNotIn(KEY, self.store.read()["repos"])
        self.scan(Mock(side_effect=AssertionError("重新加入后必须初审")))
        self.assertEqual(self.store.read()["repos"][KEY]["pending_warnings"], [changes.FIRST_BRIDGE])

    def test_remove_during_delivery_leaves_group_intact(self):
        self.add()
        entry, = read_json(self.config)["repos"]
        original = self.config.read_bytes()
        with admin.delivery_guard(entry, self.store), self.assertRaises(LockBusy):
            admin.remove_group(self.config, self.store, KEY)
        self.assertEqual(original, self.config.read_bytes())
        self.assertTrue(Path(entry["path"]).is_dir())

    def test_project_and_global_instructions_turned_on_and_off(self):
        # Nothing is written into CLAUDE.local.md or the global AI files while the user has them turned off; the
        # global files are turned on only after the window was shown what goes where (global_confirm). Turning one off
        # takes out only its section, the user's own text as it was. The session hook is the working folder's own
        # tick, not these settings'.
        global_file = Path(os.environ["CLAUDE_CONFIG_DIR"]) / "CLAUDE.md"
        global_file.parent.mkdir()
        # Keep the test profile separate from a checkout containing TEMP.
        Git(global_file.parent, create_hooks=False).run("init", "-q")
        (global_file.parent / ".gitignore").write_text("*\n", "ascii")
        global_file.write_bytes(b"# mine\r\nkeep me")
        write_json(self.store.data / "settings.json", dict(ai_backend="claude", ai_config_backend=None,
                                                           project_instructions=False, global_instructions=False))
        path = self.work.repo / "CLAUDE.local.md"
        exclude = self.work.repo / ".git/info/exclude"
        added = self.add(workdir=self.work.repo)
        self.assertEqual(added["project_folder"]["path"], str(self.work.repo))
        self.assertTrue(added["session_hooks"])
        self.assertFalse(path.exists())
        self.assertEqual(global_file.read_bytes(), b"# mine\r\nkeep me")
        api = Api(read_json(self.config), self.store, config_path=self.config)
        prefs = api.client_preferences()
        self.assertEqual((prefs["project_instructions"], prefs["global_instructions"]), (False, False))
        self.assertEqual(prefs["global_instructions_preview"]["files"], [str(global_file)])
        self.assertIn(json.dumps(str(self.work.repo)), prefs["global_instructions_preview"]["body"])
        hooked = self.settings.read_bytes()

        self.assertTrue(api.client_set_preferences(dict(project_instructions=True))["ok"])
        self.assertIn(hooks.BEGIN, path.read_text("utf8"))
        self.assertIn(b"/CLAUDE.local.md", exclude.read_bytes())
        self.assertEqual(self.settings.read_bytes(), hooked)
        self.assertEqual(self.work.run("status", "--porcelain").stdout, b"")
        self.assertEqual(global_file.read_bytes(), b"# mine\r\nkeep me")

        for values in (dict(global_instructions=True), dict(global_instructions=1),
                       dict(global_instructions=False, global_confirm="x")):
            self.assertFalse(api.client_set_preferences(values)["ok"], values)
        stale = api.client_set_preferences(dict(global_instructions=True, global_confirm="0" * 16))
        self.assertEqual((stale["ok"], stale["code"]), (False, "preview_changed"))
        self.assertEqual(global_file.read_bytes(), b"# mine\r\nkeep me")
        shown = api.client_preferences()["global_instructions_preview"]["confirm"]
        self.assertTrue(api.client_set_preferences(dict(global_instructions=True, global_confirm=shown))["ok"])
        text = global_file.read_bytes()
        self.assertTrue(text.startswith(b"# mine\r\nkeep me\r\n" + hooks.BEGIN.encode()))
        self.assertIn(json.dumps(str(self.work.repo)).encode(), text)
        files = sorted(map(str, (path, exclude, self.settings, global_file)))
        self.assertEqual(api.client_preferences()["project_instructions_files"], files)
        self.assertEqual(api.client_devices_status()["project_instructions_files"], files)

        unlinked = admin.link_workdir(self.config, self.store, KEY, None)
        self.assertFalse(unlinked["project_folder"]["linked"])
        self.assertFalse(path.exists())
        self.assertNotIn(b"/CLAUDE.local.md", exclude.read_bytes())
        self.assertIn(json.dumps({KEY: dict(workdir=None)}).encode(), global_file.read_bytes())
        for args in ((KEY, str(self.work.repo), 1), ("unknown", str(self.work.repo), True), (KEY, None, True),
                     (KEY, str(self.work.repo), True, "on")):
            self.assertFalse(api.client_link_workdir(*args)["ok"])
        api = Api(read_json(self.config), self.store, config_path=self.config)
        linked = api.client_link_workdir(KEY, str(self.work.repo), True)
        self.assertEqual(linked["project_folder"], added["project_folder"])
        self.assertTrue(path.exists())
        self.assertIn("SessionStart", read_json(self.settings)["hooks"])

        self.assertTrue(api.client_set_preferences(dict(project_instructions=False))["ok"])
        self.assertFalse(path.exists())
        self.assertIn("SessionStart", read_json(self.settings)["hooks"])   # the tick's, not this setting's
        self.assertTrue(api.client_set_preferences(dict(global_instructions=False))["ok"])
        self.assertEqual(global_file.read_bytes(), b"# mine\r\nkeep me")
        self.assertEqual(api.client_devices_status()["project_instructions_files"],
                         sorted(map(str, (exclude, self.settings))))

        self.assertTrue(api.client_set_preferences(dict(project_instructions=True))["ok"])
        shown = api.client_preferences()["global_instructions_preview"]["confirm"]
        self.assertTrue(api.client_set_preferences(dict(global_instructions=True, global_confirm=shown))["ok"])
        self.push = False
        preview = api.client_leave_group_preview(KEY)
        self.assertTrue(path.exists())
        self.assertTrue(api.client_leave_group_confirm(KEY, preview["preview_hash"], True)["ok"])
        self.assertFalse(path.exists() or self.settings.exists())
        # No group left and no other device: the global section has nothing to say and goes; the user's text stays.
        self.assertEqual(global_file.read_bytes(), b"# mine\r\nkeep me")
        self.assertEqual(self.work.run("status", "--porcelain").stdout, b"")
        self.assertEqual(api.client_projects_list()["projects"], [])

    def test_removal_takes_out_our_hook_as_unlinking_does_and_keeps_one_with_added_commands(self):
        # One rule for taking the hook out (install_snapshot.unmerge_settings, as uninstalling): the command this
        # installation wrote goes, also with a key the user added; one the user added commands to stays.
        write_json(self.store.data / "settings.json", dict(ai_backend="claude", ai_config_backend=None))
        self.add(workdir=self.work.repo)
        settings = read_json(self.settings)
        entries = settings["hooks"]["SessionStart"][0]["hooks"]
        extended = add_command(dict(entries[0]))
        entries.extend((dict(entries[0], timeout=75), extended))
        write_json(self.settings, settings)
        admin.remove_group(self.config, self.store, KEY)
        self.assertFalse((self.work.repo / "CLAUDE.local.md").exists())
        self.assertEqual(read_json(self.settings), {"hooks": {"SessionStart": [{"hooks": [extended]}]}})

    def test_removal_keeps_the_users_own_identity(self):
        # BRIDGE_ME goes back as it was before the group was added: the user's own (here the same name) stays.
        write_json(self.store.data / "settings.json", dict(ai_backend="claude", ai_config_backend=None))
        self.settings.parent.mkdir(exist_ok=True)
        write_json(self.settings, {"env": {"BRIDGE_ME": "bob"}})
        self.add(workdir=self.work.repo)
        self.assertEqual(len(read_json(self.settings)["hooks"]["SessionStart"]), 1)
        admin.remove_group(self.config, self.store, KEY)
        self.assertEqual(read_json(self.settings), {"env": {"BRIDGE_ME": "bob"}})
        self.assertFalse((self.config.parent / "data/claude-identity.json").exists())

    def test_removal_keeps_an_identity_it_cannot_tell_and_its_record(self):
        # Recorded "unknown" (an older version wrote it, and the backup holds the same name): it stays, and so does
        # its record, as uninstalling keeps them.
        write_json(self.store.data / "settings.json", dict(ai_backend="claude", ai_config_backend=None))
        self.add(workdir=self.work.repo)
        records = self.config.parent / "data/claude-identity.json"
        data = read_json(records)
        data["folders"][0]["before"] = "unknown"
        write_json(records, data)
        write_json(self.settings.with_name("settings.local.json.bak"), {"env": {"BRIDGE_ME": "bob"}})
        admin.remove_group(self.config, self.store, KEY)
        self.assertEqual(read_json(self.settings), {"env": {"BRIDGE_ME": "bob"}})
        self.assertEqual([r["before"] for r in read_json(records)["folders"]], ["unknown"])

    def test_window_confirmation_and_cli(self):
        api = Api(read_json(self.config), self.store, config_path=self.config)
        self.assertFalse(api.client_add_group(KEY)["ok"])
        self.assertFalse(api.client_add_group(KEY, None, 1)["ok"])
        self.assertEqual(api.client_add_group_check(KEY)["status"], "将加入")
        self.assertEqual(api.client_add_group(KEY, None, True)["status"], "已加入")
        self.assertIn(KEY, api._repos)
        self.push = False
        preview = api.client_leave_group_preview(KEY)
        self.assertIn("只读群无法通知", preview["description"])
        self.assertFalse(api.client_leave_group_confirm(KEY, preview["preview_hash"], False)["ok"])
        self.assertTrue(api.client_leave_group_confirm(KEY, preview["preview_hash"])["ok"])
        self.assertFalse(admin.clone_path(self.store, KEY).parent.exists())
        self.assertEqual(Git(self.origin).text("rev-parse", "main"), self.tip)
        self.assertNotIn(KEY, api._repos)
        with patch.object(main, "ROOT", self.config.parent):
            self.assertEqual(main.main(["add-group", KEY, "--branch", "main", "--me", "alice"]), 0)
            self.assertEqual(main.main(["link-workdir", KEY, str(self.work.repo)]), 0)
            self.assertEqual(main.main(["leave-group", KEY]), 0)
