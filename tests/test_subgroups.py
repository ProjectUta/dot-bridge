"""Groups beside a repository's default one, in .bridge/groups/<name>/ (one repository, more than one group).

Each such group has a key of three parts (owner/name/<name>), a clone of its own that checks out its folder alone, and
is reviewed, read and written in that folder only. Joining lists the groups of a repository (only when it has more
than its default one); a member creates one with a preview; invitations, comments and GitHub lookups are the
repository's. The default group and an older entry of the whole repository go on as before. Real Git in temporary
folders, fictional names; GitHub is a stand-in.
"""
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import Mock, patch

import main
from swall import (announcements, bridgeadmin, bridgeroot, bridgeupgrade, changes, farewell, groupadmin as admin,
                   handoff, history, i18n, invites, outbox, scan as scanning, send)
from swall.bridgeroot import paths
from swall.changes import FIRST_BRIDGE
from swall.gitio import Git
from swall.groups import default_label, normalize
from swall.locations import reviewed_copy
from swall.parser import invite_row, parse_departed, roster_table
from swall.scan import ack
from swall.state import Store, read_json, write_json
from swall.webui import Api
from tests.helpers.backend import confirm_backend
from tests.test_analyze import VALID
from tests.test_bridgeadmin import BridgeAdminTests, KEY

CHAT, SIDE = KEY + "/chat", KEY + "/side-proj"
CHAT_ROOT, SIDE_ROOT = ".bridge/groups/chat", ".bridge/groups/side-proj"
LANGS = ("zh", "en", "ja")


class SubgroupKeyTests(unittest.TestCase):
    """T29 and the part of T6 that is a group's own: keys, entries, the write gate, comments."""

    def entry(self, **fields):
        return dict(dict(github="https://github.com/Acme/chat.git", subgroup="chat", me="alice", branch="main",
                         path="clone"), **fields)

    def test_a_group_in_the_repository_has_a_key_of_its_own(self):
        chat, side, default = self.entry(), self.entry(subgroup="side-proj"), self.entry(subgroup=None)
        for repo in (chat, side, default):
            normalize(repo)
        self.assertEqual((chat["key"], chat["github"], chat["scope"]), (CHAT, KEY, "bridge"))
        self.assertEqual(side["key"], SIDE)
        self.assertEqual((default["key"], default["scope"]), (KEY, "repo"))   # control: as it always was
        self.assertEqual(default_label(chat), "chat · chat")
        for bad in (self.entry(scope="repo"), self.entry(github="", name="chat"), self.entry(subgroup="Chat"),
                    self.entry(subgroup="-chat"), self.entry(subgroup="a/b"), self.entry(subgroup=""),
                    self.entry(subgroup="x" * 41), self.entry(subgroup=7)):
            with self.subTest(entry=bad), self.assertRaises(ValueError):
                normalize(bad)

    def test_a_key_taken_for_the_repository_is_refused(self):
        # Whatever forgets group_github and gives GitHub a key of three parts fails loudly.
        self.assertRaises(ValueError, admin.parse_link, CHAT)
        self.assertRaises(ValueError, admin.parse_link, "https://github.com/" + CHAT)
        self.assertEqual(admin.parse_link(KEY), KEY)   # control

    def test_the_same_group_twice_does_not_start(self):
        def config(*repos):
            return dict(repos=[dict(r) for r in repos], analysis_timeout_sec=60, max_letter_bytes=65536,
                        max_analyses_per_scan=1)

        chat, side = self.entry(path="a"), self.entry(subgroup="side-proj", path="b")
        main.validate_config(config(chat, side, self.entry(subgroup=None, path="c", scope="bridge")))
        with self.assertRaisesRegex(ValueError, "群组键重复"):
            main.validate_config(config(chat, self.entry(path="d", github="acme/CHAT")))

    def test_a_group_writes_its_own_folder_and_nothing_else(self):
        letter = (b"000000", b"100644", b"x")
        for root, outside in ((CHAT_ROOT, (".bridge/inbox/x.md", SIDE_ROOT + "/inbox/x.md", "README.md",
                                           CHAT_ROOT + "/../inbox/x.md")),
                              (".bridge", (CHAT_ROOT + "/inbox/x.md",))):
            for path in outside:
                with self.subTest(root=root, path=path), self.assertRaisesRegex(ValueError, "必须全部位于"):
                    send._verify(Mock(), "a" * 40, "b" * 40, {path: letter}, root=root)
            # Control: its own folder passes the gate (the mock commit then fails the content check).
            with self.subTest(root=root), self.assertRaisesRegex(RuntimeError, "候选提交"):
                send._verify(Mock(), "a" * 40, "b" * 40, {root + "/inbox/x.md": letter}, root=root)

    def test_a_comment_names_the_folder_of_its_group(self):
        self.assertEqual(send.mention_body("c" * 40, ["bob"], "chat"),
                         f"[chat] @bob 有新信，请在 Dot Bridge 查看。提交 {'c' * 40}")
        self.assertEqual(send.mention_body("c" * 40, ["bob"]), f"@bob 有新信，请在 Dot Bridge 查看。提交 {'c' * 40}")
        welcome = invites.invite_comment(KEY, "bob", personal=False, group="chat")
        self.assertTrue(welcome.startswith("[chat] @bob "))
        self.assertIn("在列出的群里选 chat 加入", welcome)   # the repository's groups are listed when it is checked
        default = invites.invite_comment(KEY, "bob", personal=False)
        self.assertTrue(default.startswith("@bob "))   # control: the default group's, as it always was
        self.assertNotIn("在列出的群里", default)

    def test_a_clone_checks_out_its_groups_folder_alone(self):
        self.assertEqual(bridgeroot.sparse(CHAT_ROOT), b"/.bridge/groups/chat/\n")
        self.assertEqual(bridgeroot.sparse(".bridge"), bridgeroot.SPARSE)
        self.assertRaises(ValueError, bridgeroot.sparse, ".bridge/groups/Chat")
        self.assertEqual((bridgeroot.subgroup_name(CHAT_ROOT), bridgeroot.subgroup_name(".bridge")), ("chat", None))

    def test_what_is_another_groups(self):
        for root, path, other in ((CHAT_ROOT, ".bridge/inbox/x.md", True), (CHAT_ROOT, SIDE_ROOT + "/inbox/x.md", True),
                                  (CHAT_ROOT, CHAT_ROOT + "/inbox/x.md", False), (CHAT_ROOT, "src/x.py", False),
                                  (".bridge", CHAT_ROOT + "/inbox/x.md", True), (".bridge", ".bridge/inbox/x.md", False),
                                  (".bridge", "src/x.py", False)):
            with self.subTest(root=root, path=path):
                self.assertIs(bridgeroot.in_another_group(root, path), other)


class RepositoryAskedOnceTests(unittest.TestCase):
    """T33: what is the repository's is asked of GitHub once per repository and round, whatever its groups."""

    def test_the_groups_of_one_repository_ask_github_once_a_round(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve()
            store = Store(folder / "data")
            store.data.mkdir(parents=True)
            path = folder / "config.json"

            def entry(key, github, **more):
                return dict(key=key, github=github, me="alice", branch="main", path=str(folder / key.replace("/", "-")),
                            scope="bridge", **more)

            repos = [entry(KEY, KEY), entry(CHAT, KEY, subgroup="chat"), entry("demo/library", "demo/library")]
            write_json(path, dict(repos=repos))
            asked = []

            def gh(argv):
                asked.append(argv[2])
                if argv[2].endswith("/comments"):
                    return b"[[]]"
                return json.dumps(dict(full_name=argv[2].removeprefix("repos/"), permissions=dict(push=True)))

            shared = {}
            for repo in repos:
                invites.follow_up(path, dict(repos=repos), repo, store, gh, now=100, shared=shared)
            self.assertEqual(sorted(asked), sorted([f"repos/{KEY}", f"repos/{KEY}/comments", "repos/demo/library",
                                                    "repos/demo/library/comments"]))
            # Control: each group on its own asks for itself.
            with store.edit() as state:
                state.pop("query_dates", None)
                state.pop("invite_checks", None)
            asked.clear()
            for repo in repos:
                invites.follow_up(path, dict(repos=repos), repo, store, gh, now=100)
            self.assertEqual(asked.count(f"repos/{KEY}"), 2)

    def test_the_remote_branch_is_asked_once_for_the_groups_of_a_repository(self):
        git = Mock()
        git.remote_sha.return_value = git.pin.return_value = "a" * 40

        def unchanged(github, tips):
            inputs = dict(github=github, scope="bridge")
            record = dict(last_sha="a" * 40, warning_base=None, scan_inputs=inputs)
            return scanning._unchanged(git, "main", record, dict(inputs), False, tips)

        tips = {}
        self.assertEqual([unchanged(KEY, tips), unchanged(KEY.upper(), tips), unchanged("demo/library", tips)],
                         [True, True, True])
        self.assertEqual(git.remote_sha.call_count, 2)   # Acme/chat once, demo/library once
        tips.clear()   # what a scan does after a push of its own
        unchanged(KEY, tips)
        self.assertEqual(git.remote_sha.call_count, 3)
        for _ in range(2):   # control: without the scan's table, each group asks
            unchanged(KEY, None)
        self.assertEqual(git.remote_sha.call_count, 5)

    def test_admin_rights_are_asked_once_per_repository(self):
        with tempfile.TemporaryDirectory() as tmp:
            repos = [dict(key=KEY, github=KEY, me="me"), dict(key=CHAT, github=KEY, subgroup="chat", me="me"),
                     dict(key="demo/library", github="demo/library", me="me")]
            api = Api(dict(repos=repos), Store(Path(tmp) / "data"))
            with patch.object(announcements, "is_admin", return_value=True) as asked:
                rows = api.admin_groups()["groups"]
            self.assertEqual(sorted(r["group"] for r in rows if r["admin"]), sorted([KEY, CHAT, "demo/library"]))
            self.assertEqual(sorted(call.args[1] for call in asked.call_args_list), [KEY, "demo/library"])


class SubgroupFixture(BridgeAdminTests):
    """alice (store, config) and bob (b_store, b_config), two members of acme/chat, each on a device of their own."""

    def setUp(self):
        super().setUp()
        # Who is at this device is config.json's me alone here, not whatever the machine running the tests says.
        self.enterContext(patch.dict(os.environ))
        os.environ.pop("BRIDGE_ME", None)
        self.who = "alice"
        self.public = False
        inner = self.gh.side_effect

        def gh(argv, *, timeout, tools=None):
            if argv[1:] == ["api", "user", "--jq", ".login"]:
                return self.who.encode()
            answer = inner(argv, timeout=timeout, tools=tools)
            if self.public and argv[1] == "api" and argv[2].casefold() == "repos/" + KEY.casefold():
                return json.dumps(dict(json.loads(answer), private=False, visibility="public"))
            return answer

        self.gh.side_effect = gh
        self.b_store = Store(self.folder / "b/install/data")
        self.b_config = self.b_store.data.parent / "config.json"
        self.b_config.parent.mkdir(parents=True)
        self.b_config.write_bytes(self.before)
        self.posted = []
        # alice creates the repository's default group: she is in it, reviewed (the bridge is her own).
        preview = bridgeadmin.create_bridge(self.config, self.store, KEY)
        bridgeadmin.create_bridge(self.config, self.store, KEY, preview_hash=preview["preview_hash"])

    def runner(self, argv):
        """GitHub for comments: none there yet, a new one posted."""
        self.posted.append(argv)
        return "[[]]" if "--paginate" in argv else b'{"id": 1}'

    def device(self, who):
        self.who = who
        return (self.config, self.store) if who == "alice" else (self.b_config, self.b_store)

    def entry(self, who, key):
        config, _ = self.device(who)
        return next(repo for repo in read_json(config)["repos"] if repo["key"] == key)

    def scan_as(self, who, analyzer=None, gh_runner=None):
        config_path, store = self.device(who)
        config = read_json(config_path)
        if analyzer is None:
            config["max_analyses_per_scan"] = 0
        else:
            confirm_backend(config, store.data)
        config["max_change_analyses_per_scan"] = 0
        status = Mock(return_value=(dict(safe=True, risk_level="low", summary="-", reason="-"), None))
        self.assertEqual(scanning.scan(config, store, launch=Mock(), analyzer=analyzer or Mock(),
                                       change_analyzer=Mock(side_effect=AssertionError("no change analysis")),
                                       status_analyzer=status, gh_runner=gh_runner or (lambda _: b"")), [])
        return store.read()

    def reviewed(self, who, *keys):
        """A scan, then whatever it asks the member to review is reviewed."""
        state = self.scan_as(who)
        _, store = self.device(who)
        for key in keys:
            record = state["repos"][key]
            if record.get("pending_warnings"):
                ack(store, key, record["last_sha"])
        return store.read()

    def commit(self, files, message="更新"):
        """The writer's commit of files ({path: bytes, or None to delete}), pushed."""
        self.writer.run("pull", "--ff-only")
        for path, value in files.items():
            target = self.writer.repo / path
            if value is None and target.is_dir():
                shutil.rmtree(target)
            elif value is None:
                target.unlink()
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(value)
        self.writer.run("add", "--all")
        self.writer.run("commit", "-m", message)
        self.writer.run("push", "origin", "HEAD")
        return self.writer.text("rev-parse", "HEAD")

    def add_member(self, root, name):
        """name in the roster of the group whose root is root: another member's commit."""
        self.writer.run("pull", "--ff-only")
        roster = (self.writer.repo / root / "contracts.md").read_bytes()
        return self.commit({root + "/contracts.md": invite_row(roster, name, platform="Linux")})

    def changed(self, sha):
        self.writer.run("pull", "--ff-only")
        return set(self.writer.text("diff-tree", "--no-commit-id", "--name-only", "-r", sha).splitlines())

    def make_group(self, group, who="alice", **kw):
        config, store = self.device(who)
        preview = bridgeadmin.create_subgroup(config, store, "acme/chat", group, **kw)
        done = bridgeadmin.create_subgroup(config, store, "acme/chat", group, preview_hash=preview["preview_hash"],
                                           public_ok=kw.get("public_ok"))
        return preview, done

    def compose(self, who, key, to, subject, body, *, reply_to=None, kind="提问"):
        config_path, store = self.device(who)
        config, repo = read_json(config_path), self.entry(who, key)
        preview = send.compose_preview(config, repo, store, to, kind, subject, body, True, reply_to=reply_to)
        send.deliver_compose(config, repo, store, to, kind, subject, body, True, preview["filename"],
                             preview["sha256"], reply_to=reply_to, expected_status_sha256=preview["status_sha256"],
                             gh_runner=self.runner)
        return preview["filename"]

    def enroll(self, who, key):
        """The member's own row in the group's roster once it is reviewed (bridgeadmin.auto_enroll, as a scan's
        GitHub round does it)."""
        config_path, store = self.device(who)
        repo = self.entry(who, key)
        bridgeadmin.auto_enroll(read_json(config_path), repo, store, None)

    def files_in(self, clone):
        return sorted(p.relative_to(clone).as_posix() for p in clone.rglob("*") if p.is_file() and ".git" not in p.parts)


class SubgroupJourneyTests(SubgroupFixture):
    def test_create_join_write_read_and_leave_leaves_the_default_group_alone(self):
        # 0. Control: a repository with only its default group is checked as it always was (layout and code).
        self.who = "bob"
        before = admin.add_group(self.b_config, self.b_store, "acme/chat", dry_run=True)
        self.assertEqual(before["code"], "ready")
        self.assertNotIn("groups", before)
        # 1. alice is in the default group, reviewed; she makes two more groups in the repository.
        self.who = "alice"
        preview, done = self.make_group("chat", name="闲聊室", purpose="闲聊")
        self.assertEqual(set(preview["files"]), paths(CHAT_ROOT).bridge_files)
        self.assertEqual(preview["branch"], "main")   # the default group's, as joined here
        self.assertIn("name: 闲聊室\npurpose: 闲聊\n", preview["files"][CHAT_ROOT + "/GROUP.md"])
        self.assertEqual((done["key"], done["label"]), (CHAT, "闲聊室"))
        self.assertEqual(self.changed(done["sha"]), paths(CHAT_ROOT).bridge_files)
        self.make_group("side-proj")
        # Its clone is its own and checks out its folder alone; the default group's has no other group's folder.
        chat_clone, default_clone = admin.clone_path(self.store, CHAT), admin.clone_path(self.store, KEY)
        self.assertNotEqual(chat_clone, default_clone)
        self.assertEqual((chat_clone / ".git/info/sparse-checkout").read_bytes(), bridgeroot.sparse(CHAT_ROOT))
        files = self.files_in(chat_clone)
        self.assertEqual(set(files), paths(CHAT_ROOT).bridge_files)
        state = self.reviewed("alice", KEY, CHAT)
        self.assertEqual(state["repos"][KEY]["pending_warnings"], [])   # alice made them: nothing to review
        self.assertFalse((default_clone / bridgeroot.GROUPS).exists())
        self.assertTrue((default_clone / ".bridge/PROTOCOL.md").is_file())
        # 2. bob checks the repository: its groups are listed (GROUP.md as the remote has it); none joined yet.
        self.who = "bob"
        listed = admin.add_group(self.b_config, self.b_store, "acme/chat", dry_run=True)
        self.assertEqual((listed["code"], listed["status"], listed["key"], listed["can_create"]),
                         ("groups", admin.GROUPS_STATUS, KEY, True))
        self.assertEqual([(r["group"], r["key"], r["status"]) for r in listed["groups"]],
                         [(None, KEY, "将加入"), ("chat", CHAT, "将加入"), ("side-proj", SIDE, "将加入")])
        self.assertEqual(listed["groups"][1]["info"], dict(name="闲聊室", purpose="闲聊", project=""))
        self.assertEqual(listed["groups"][1]["label"], "chat · chat")   # nothing reviewed: not its GROUP.md name
        one = admin.add_group(self.b_config, self.b_store, "acme/chat", dry_run=True, group="chat")
        self.assertEqual((one["code"], one["key"], one["group"], one["branch"]), ("ready", CHAT, "chat", "main"))
        # 3. bob joins the default group and chat; the check lists them as added.
        admin.add_group(self.b_config, self.b_store, "acme/chat")
        again = admin.add_group(self.b_config, self.b_store, "acme/chat", dry_run=True)
        self.assertEqual([r["status"] for r in again["groups"]], ["已添加", "将加入", "将加入"])
        joined = admin.add_group(self.b_config, self.b_store, "acme/chat", group="chat")
        self.assertEqual((joined["code"], joined["key"], joined["project_folder"]["label"]), ("joined", CHAT, "chat · chat"))
        repo = self.entry("bob", CHAT)
        self.assertEqual((repo["subgroup"], repo["github"], repo["branch"], repo["scope"]), ("chat", KEY, "main", "bridge"))
        self.assertEqual(admin.add_group(self.b_config, self.b_store, "acme/chat", group="chat")["code"], "already_added")
        # First review of each, in its own root.
        state = self.scan_as("bob")
        self.assertEqual(state["repos"][CHAT]["pending_warnings"], [FIRST_BRIDGE])
        # Until then nothing is sent in either: chat's refusal names chat's folder (control: the default group's).
        for key, said in ((CHAT, f"首次加入，请先确认这个群的整个文件夹 {CHAT_ROOT}/"), (KEY, "首次加入，请先确认整份 .bridge/")):
            with self.subTest(key=key), self.assertRaises(ValueError) as refused:
                send.compose_preview(read_json(self.b_config), self.entry("bob", key), self.b_store, ["alice"], "提问",
                                     "x", "y", True)
            self.assertEqual(str(refused.exception), said)
        self.assertEqual([i18n.diagnostic(f"首次加入，请先确认这个群的整个文件夹 {CHAT_ROOT}/", lang) for lang in LANGS[1:]],
                         ["Review the group's entire folder, .bridge/groups/chat/, first.",
                          "先にこのグループのフォルダー .bridge/groups/chat/ 全体を確認してください。"])
        for key in (KEY, CHAT):
            ack(self.b_store, key, state["repos"][key]["last_sha"])
        copy = reviewed_copy(self.entry("bob", CHAT))
        self.assertEqual(copy, admin.clone_path(self.b_store, CHAT) / CHAT_ROOT)
        self.assertTrue((copy / "GROUP.md").is_file())
        self.assertFalse((admin.clone_path(self.b_store, KEY) / bridgeroot.GROUPS).exists())
        # bob's rows in the two rosters, his own pushes; alice reviews them.
        self.enroll("bob", KEY)
        self.enroll("bob", CHAT)
        self.writer.run("pull", "--ff-only")
        self.assertIn("bob", roster_table((self.writer.repo / CHAT_ROOT / "contracts.md").read_text("utf-8")))
        state = self.scan_as("alice")
        self.assertEqual(state["repos"][CHAT]["pending_warnings"], [CHAT_ROOT + "/contracts.md"])
        # Before she reviews it, her session report counts chat's roster as a roster (not "other").
        report = scanning.session_report(read_json(self.config), self.entry("alice", CHAT), self.store)
        self.assertIn("成员约定 1 个", report)
        state = self.reviewed("alice", KEY, CHAT)
        self.assertEqual(state["repos"][KEY]["pending_warnings"], [])
        # Her review of chat's roster tells her bob joined chat.
        self.assertIn(CHAT, [r["key"] for r in state.get("notices", []) if r["kind"] == "member_joined"])
        # 4. alice writes to bob in chat: the comment names its folder, never a name of the group.
        self.who = "alice"
        admin.set_group_label(self.config, self.store, CHAT, "我的小群")
        letter = self.compose("alice", CHAT, ["bob"], "子群里的问题", "子群正文 CHAT-A")
        endpoint, body = self.posted[-1][2], self.posted[-1][-1]
        self.assertTrue(endpoint.startswith(f"repos/{KEY}/commits/"), endpoint)
        self.assertTrue(body.startswith("body=[chat] @bob 有新信"), body)
        for name in ("我的小群", "闲聊室"):
            self.assertNotIn(name, body)
        self.writer.run("pull", "--ff-only")
        self.assertTrue((self.writer.repo / CHAT_ROOT / "inbox" / letter).is_file())
        # A letter of the same name in the default group, which bob reads there.
        self.commit({f".bridge/inbox/{letter}": (
            "---\nfrom: alice\nto: bob\ntype: 提问\n---\nDEFAULT-A\n## 已读确认\n- [ ] bob\n").encode()})
        # 5. bob: chat's letter in chat, the default group's in the default group; nothing to review in either.
        state = self.scan_as("bob")
        self.assertEqual((state["repos"][KEY]["pending_warnings"], state["repos"][CHAT]["pending_warnings"]), ([], []))
        _, items = self.b_store.snapshot()
        self.assertIn((CHAT, letter), {(i["repo"], i["filename"]) for i in items})
        self.assertIn((KEY, letter), {(i["repo"], i["filename"]) for i in items})
        # T47: bob has read both; a new letter in chat is analysed with chat's letters only.
        with self.b_store.edit() as live:
            for item in items:
                if item["filename"] == letter:
                    token = Store.key(item["repo"], letter, item["fingerprint"])
                    live["handled"][token] = "marked_read"
                    live["shown"][token] = 1
        second = self.compose("alice", CHAT, ["bob"], "第二封", "子群正文 CHAT-B")
        seen = []

        def analyzer(raw, config, *, context=("", ()), me=None):
            seen.append((raw, context))
            return VALID, None

        self.scan_as("bob", analyzer=analyzer)
        context, = [c for raw, c in seen if "CHAT-B" in raw]
        history = "\n".join(context[1])
        self.assertIn("CHAT-A", history)        # control: what bob read in chat is there
        self.assertNotIn("DEFAULT-A", history)  # the default group's letter of the same name is not
        # 6. bob replies in chat and reads alice's letter there; every path of each commit is chat's.
        self.who = "bob"
        reply = self.compose("bob", CHAT, ["alice"], "", "收到 CHAT-REPLY", reply_to=second, kind="回复")
        repo = self.entry("bob", CHAT)
        sha = self.b_store.read()["repos"][CHAT]["last_sha"]
        send.deliver_inbox_read(read_json(self.b_config), repo, self.b_store,
                                send.inbox_read_item(read_json(self.b_config), repo, sha, second,
                                                     state=self.b_store.read()), lang="zh")
        self.writer.run("pull", "--ff-only")
        for back in (1, 0):
            commit = self.writer.text("rev-parse", f"HEAD~{back}")
            self.assertTrue(all(path.startswith(CHAT_ROOT + "/") for path in self.changed(commit)), commit)
        self.assertTrue((self.writer.repo / CHAT_ROOT / "archive" / second).is_file())
        self.assertTrue((self.writer.repo / CHAT_ROOT / "inbox" / reply).is_file())
        self.assertTrue((self.writer.repo / ".bridge/inbox" / letter).is_file())   # the default group's: as it was
        # alice sees bob's reply in chat; nothing for either group to review.
        state = self.scan_as("alice")
        self.assertEqual((state["repos"][KEY]["pending_warnings"], state["repos"][CHAT]["pending_warnings"]), ([], []))
        _, items = self.store.snapshot()
        self.assertIn((CHAT, reply), {(i["repo"], i["filename"]) for i in items})
        # 7. bob leaves chat: one group of the repository goes, with its clone; the default group stays.
        self.who = "bob"
        left = admin.leave_group(self.b_config, self.b_store, CHAT, lang="zh")
        self.assertIn("同一个仓的其他群不受影响", left["description"])
        admin.leave_group(self.b_config, self.b_store, CHAT, preview_hash=left["preview_hash"])
        self.assertEqual([r["key"] for r in read_json(self.b_config)["repos"]], [KEY])
        self.assertFalse(admin.clone_path(self.b_store, CHAT).exists())
        self.assertTrue((admin.clone_path(self.b_store, KEY) / ".bridge/PROTOCOL.md").is_file())
        self.writer.run("pull", "--ff-only")
        self.assertIn("bob", parse_departed((self.writer.repo / CHAT_ROOT / "contracts.md").read_text("utf-8")))
        self.assertNotIn("bob", parse_departed((self.writer.repo / ".bridge/contracts.md").read_text("utf-8")))
        state = self.scan_as("bob")
        self.assertEqual(state["repos"][KEY]["pending_warnings"], [])
        self.assertNotIn(CHAT, state["repos"])

    def test_a_group_is_joined_on_the_branch_its_default_group_is_on_here(self):
        """F-branch: the groups are on another branch than the repository's default one."""
        self.who = "alice"
        self.make_group("chat")
        self.writer.run("pull", "--ff-only")
        self.writer.run("push", "origin", "HEAD:talk")
        self.who = "bob"
        admin.add_group(self.b_config, self.b_store, "acme/chat", branch="talk")
        self.assertEqual(self.entry("bob", KEY)["branch"], "talk")
        one = admin.add_group(self.b_config, self.b_store, "acme/chat", dry_run=True, group="chat")
        self.assertEqual((one["code"], one["branch"]), ("ready", "talk"))
        listed = admin.add_group(self.b_config, self.b_store, "acme/chat", dry_run=True)
        self.assertEqual((listed["code"], listed["branch"]), ("groups", "talk"))
        # Control: a branch said is the one taken; GitHub's default branch here is main.
        said = admin.add_group(self.b_config, self.b_store, "acme/chat", dry_run=True, group="chat", branch="main")
        self.assertEqual(said["branch"], "main")
        joined = admin.add_group(self.b_config, self.b_store, "acme/chat", group="chat")
        self.assertEqual(self.entry("bob", CHAT)["branch"], "talk")
        self.assertEqual(joined["code"], "joined")

    def test_leaving_says_the_other_groups_stay_in_each_language(self):
        self.who = "alice"
        self.make_group("chat")
        for lang in LANGS:
            text = admin.leave_group(self.config, self.store, CHAT, lang=lang)["description"]
            self.assertIn(i18n.t("grp_leave_subgroup", lang), text)
            # Control: leaving the default group does not say it.
            self.assertNotIn(i18n.t("grp_leave_subgroup", lang),
                             admin.leave_group(self.config, self.store, KEY, lang=lang)["description"])

    def test_a_group_the_repository_has_not_and_a_repository_without_its_default_group(self):
        self.who = "alice"
        self.make_group("chat")
        self.who = "bob"
        before = self.b_config.read_bytes()
        for dry_run in (True, False):
            with self.subTest(dry_run=dry_run), self.assertRaises(ValueError) as refused:
                admin.add_group(self.b_config, self.b_store, "acme/chat", group="nope", dry_run=dry_run)
            self.assertEqual(refused.exception.ui_code, "no_group")
        self.assertEqual(self.b_config.read_bytes(), before)
        self.assertFalse(admin.clone_path(self.b_store, KEY + "/nope").parent.exists())
        # Without its default group the other groups are listed still; no new one is offered beside them (there is
        # nothing to make it beside: create_subgroup refuses).
        self.commit({".bridge/PROTOCOL.md": None})
        listed = admin.add_group(self.b_config, self.b_store, "acme/chat", dry_run=True)
        self.assertEqual(([r["group"] for r in listed["groups"]], listed["can_create"]), (["chat"], False))
        self.commit({".bridge/PROTOCOL.md": b"v1"})   # control: with it again, it is offered
        self.assertIs(admin.add_group(self.b_config, self.b_store, "acme/chat", dry_run=True)["can_create"], True)

    def test_someone_without_write_access_joins_read_only_and_is_given_it_in_that_group(self):
        self.who = "alice"
        self.make_group("chat")
        self.add_member(".bridge", "bob")   # bob is in the default group's roster, not in chat's
        self.who, self.push = "bob", False
        listed = admin.add_group(self.b_config, self.b_store, "acme/chat", dry_run=True)
        self.assertEqual([(r["group"], r["status"], r["reason"]) for r in listed["groups"]],
                         [(None, "只读加入", "没有推送权限"), ("chat", "只读加入", "没有推送权限")])
        self.assertIs(listed["can_create"], False)
        joined = admin.add_group(self.b_config, self.b_store, "acme/chat", expected_status=listed["groups"][1]["status"],
                                 branch=listed["branch"], group="chat")
        self.assertEqual(joined["code"], "readonly")
        self.assertEqual(self.entry("bob", CHAT)["readonly_reason"], "没有推送权限")
        # bob asks for write access in chat; once he has it, chat's own roster is the one he is missing from.
        repo = self.entry("bob", CHAT)
        proposal = invites.request_access(read_json(self.b_config), repo, self.b_store)["preview"]
        self.assertEqual(proposal["body"].split("\n")[1], CHAT)
        invites.request_access(read_json(self.b_config), repo, self.b_store, proposal, True)
        self.push = True
        invites.follow_up(self.b_config, read_json(self.b_config), repo, self.b_store, None)
        self.assertNotIn("readonly", self.entry("bob", CHAT))
        self.assertIs(self.b_store.read()["roster_retry"].get(CHAT), True)

    def test_subgroups_refuse_existing_worktrees_at_check_and_write(self):
        self.who = "alice"
        api = Api(read_json(self.config), self.store, config_path=self.config)
        folder = str(self.folder.resolve() / "clones" / "chat")
        preview = api.client_create_subgroup_preview(KEY, "chat", "Linux", clone_dir=folder)
        self.assertTrue(preview["ok"], preview)
        with patch.object(admin, "clone_destination", return_value=(Path(folder), True)), \
                patch.object(admin, "_clone_group", side_effect=AssertionError):
            for lang in LANGS:
                with patch.object(api, "_lang", return_value=lang):
                    for result in (api.client_add_group_check(KEY, clone_dir=folder, group="chat"),
                                   api.client_add_group(KEY, confirm=True, clone_dir=folder, group="chat"),
                                   api.client_create_subgroup_preview(KEY, "chat", "Linux", clone_dir=folder),
                                   api.client_create_subgroup_confirm(KEY, "chat", preview["preview_hash"])):
                        self.assertFalse(result["ok"], result)
                        self.assertEqual(result["code"], "subgroup_own_clone")
                        self.assertEqual(result["error"], i18n.diagnostic(str(admin.subgroup_clone_error()), lang))

    def test_a_clone_folder_given_holds_one_group(self):
        self.who = "alice"
        self.make_group("chat")
        self.who = "bob"
        folder = self.folder.resolve() / "b" / "clones" / "chat"
        listed = admin.add_group(self.b_config, self.b_store, "acme/chat", dry_run=True, clone_dir=str(folder))
        self.assertEqual(listed["code"], "groups")
        self.assertFalse(folder.exists())   # a check makes nothing
        admin.add_group(self.b_config, self.b_store, "acme/chat", expected_status=listed["groups"][1]["status"],
                        branch=listed["branch"], group="chat", clone_dir=str(folder))
        self.assertEqual(Path(self.entry("bob", CHAT)["path"]), folder)
        self.assertEqual((folder / ".git/info/sparse-checkout").read_bytes(), bridgeroot.sparse(CHAT_ROOT))
        # It is chat's now: the default group cannot take it too.
        with self.assertRaises(ValueError):
            admin.add_group(self.b_config, self.b_store, "acme/chat", clone_dir=str(folder))
        self.assertEqual([r["key"] for r in read_json(self.b_config)["repos"]], [CHAT])


class TwoClonesPushTests(SubgroupFixture):
    def test_two_groups_of_one_branch_both_deliver(self):
        """T34: the default group and chat write at once, each from its own clone, to the same branch."""
        self.who = "alice"
        self.make_group("chat")
        # bob in both rosters (another member's commits), reviewed by alice.
        self.add_member(".bridge", "bob")
        self.add_member(CHAT_ROOT, "bob")
        self.reviewed("alice", KEY, CHAT)
        chat_clone = admin.clone_path(self.store, CHAT).resolve()
        inner = Git.run
        refusals = []

        def race(git, *args, **kw):
            if args[0] == "push" and git.repo == chat_clone and not refusals:
                refusals.append(None)
                first.append(self.compose("alice", KEY, ["bob"], "默认群", "默认群的信", kind="闲聊"))
                result = inner(git, *args, **kw)
                # Git's own words for the lost lease (Git for Windows 2.x, a local remote):
                #   ! [rejected]        <commit> -> main (stale info)
                refusals[0] = (result.returncode, result.stderr.decode("utf-8", "replace"))
                return result
            return inner(git, *args, **kw)

        first = []
        with patch.object(Git, "run", race):
            second = self.compose("alice", CHAT, ["bob"], "子群", "子群的信", kind="闲聊")
        code, said = refusals[0]
        self.assertNotEqual(code, 0)
        self.assertIn("stale info", said)   # lost, not refused: the push was tried again on top
        self.writer.run("pull", "--ff-only")
        self.assertTrue((self.writer.repo / ".bridge/inbox" / first[0]).is_file())
        self.assertTrue((self.writer.repo / CHAT_ROOT / "inbox" / second).is_file())


class CreateSubgroupTests(SubgroupFixture):
    """T31: what a new group is, and what is refused."""

    def test_what_is_refused(self):
        self.who = "alice"
        with self.assertRaisesRegex(ValueError, "子群名"):
            bridgeadmin.create_subgroup(self.config, self.store, "acme/chat", "Chat")
        # Another name that a checkout takes for the new one's.
        self.commit({".bridge/groups/Notes/PROTOCOL.md": b"v1"})
        with self.assertRaisesRegex(ValueError, "已有同名"):
            bridgeadmin.create_subgroup(self.config, self.store, "acme/chat", "notes")
        self.commit({".bridge/groups": None})
        self.commit({".bridge/groups": b"a file"})
        with self.assertRaisesRegex(ValueError, "不是普通目录"):
            bridgeadmin.create_subgroup(self.config, self.store, "acme/chat", "notes")
        self.commit({".bridge/groups": None, ".bridge/PROTOCOL.md": None})
        with self.assertRaisesRegex(ValueError, "还没有默认群"):
            bridgeadmin.create_subgroup(self.config, self.store, "acme/chat", "notes")
        self.commit({".bridge/PROTOCOL.md": b"v1", ".bridge/DEVICES": b""})
        with self.assertRaisesRegex(ValueError, "还没有默认群"):
            bridgeadmin.create_subgroup(self.config, self.store, "acme/chat", "notes")
        self.commit({".bridge/DEVICES": None})
        # Control: now it can be made; the push writes nothing but its files.
        preview, done = self.make_group("notes")
        self.assertEqual(self.changed(done["sha"]), paths(".bridge/groups/notes").bridge_files)
        # Until its first scan, its root is read from the scan inputs written when it was made (l0's N3).
        inputs = self.store.read()["repos"][KEY + "/notes"]["scan_inputs"]
        self.assertEqual(bridgeroot.bridge_root(inputs), ".bridge/groups/notes")
        # Made and joined here: not made again.
        with self.assertRaisesRegex(ValueError, "^群组已添加$"):
            bridgeadmin.create_subgroup(self.config, self.store, "acme/chat", "notes")

    def test_a_new_group_is_on_the_branch_its_default_group_is_on_here(self):
        """F-branch: bob's default group is on talk; GitHub's default branch is main."""
        self.writer.run("pull", "--ff-only")
        self.writer.run("push", "origin", "HEAD:talk")
        self.who = "bob"
        admin.add_group(self.b_config, self.b_store, "acme/chat", branch="talk")
        preview = bridgeadmin.create_subgroup(self.b_config, self.b_store, "acme/chat", "chat")
        self.assertEqual(preview["branch"], "talk")
        done = bridgeadmin.create_subgroup(self.b_config, self.b_store, "acme/chat", "chat",
                                           preview_hash=preview["preview_hash"])
        self.assertEqual(self.entry("bob", CHAT)["branch"], "talk")
        self.writer.run("fetch", "origin")
        self.assertEqual(self.writer.text("rev-parse", "origin/talk"), done["sha"])
        self.assertEqual(self.writer.text("ls-tree", "--name-only", "origin/main", "--", CHAT_ROOT), "")
        # Control: a branch said is the one taken.
        said = bridgeadmin.create_subgroup(self.b_config, self.b_store, "acme/chat", "side-proj", branch="main")
        self.assertEqual(said["branch"], "main")

    def test_the_window_previews_and_confirms_a_new_group(self):
        """What the window passes on: the GROUP.md fields of its form, the clone folder, and the tick of a public
        repository."""
        self.who, self.public = "alice", True
        folder = self.folder.resolve() / "clones" / "chat"
        api = Api(read_json(self.config), self.store, config_path=self.config)
        preview = api.client_create_subgroup_preview("acme/chat", "chat", "Linux", None, None, str(folder),
                                                     {"name": "闲聊室", "purpose": "闲聊", "project": ""})
        self.assertIn("name: 闲聊室\npurpose: 闲聊\n", preview["files"][CHAT_ROOT + "/GROUP.md"])
        self.assertEqual((preview["platform"], preview["clone_dir"], preview["public_ack"]), ("Linux", str(folder), True))
        refused = api.client_create_subgroup_confirm("acme/chat", "chat", preview["preview_hash"], True, None, False)
        self.assertEqual((refused["ok"], refused["code"]), (False, "public_ack_required"))
        done = api.client_create_subgroup_confirm("acme/chat", "chat", preview["preview_hash"], True, None, True)
        self.assertEqual((done["code"], done["key"], done["label"]), ("created", CHAT, "闲聊室"))
        self.assertEqual(Path(self.entry("alice", CHAT)["path"]), folder)

    def test_the_group_info_of_a_group_is_in_its_folder(self):
        self.who = "alice"
        self.make_group("chat", name="闲聊室", purpose="闲聊")
        self.reviewed("alice", KEY, CHAT)
        preview = bridgeadmin.edit_group_info(self.config, self.store, CHAT, "茶水间", "闲聊")
        self.assertEqual(set(preview["files"]), {CHAT_ROOT + "/GROUP.md"})
        done = bridgeadmin.edit_group_info(self.config, self.store, CHAT, "茶水间", "闲聊",
                                           preview_hash=preview["preview_hash"])
        self.assertEqual(self.changed(done["sha"]), {CHAT_ROOT + "/GROUP.md"})
        self.assertEqual(done["label"], "茶水间")
        # Control: the default group's GROUP.md is as the bridge made it.
        self.assertIn("name: chat\n", (self.writer.repo / ".bridge/GROUP.md").read_text("utf-8"))

    def test_a_change_to_the_folder_after_the_preview_wants_a_new_one(self):
        self.who = "alice"
        preview = bridgeadmin.create_subgroup(self.config, self.store, "acme/chat", "chat")
        self.commit({CHAT_ROOT + "/PROTOCOL.md": b"someone else's"})
        with self.assertRaisesRegex(ValueError, "重新预览"):
            bridgeadmin.create_subgroup(self.config, self.store, "acme/chat", "chat",
                                        preview_hash=preview["preview_hash"])
        self.assertFalse(admin.clone_path(self.store, CHAT).parent.exists())
        self.assertEqual([r["key"] for r in read_json(self.config)["repos"]], [KEY])

    def test_a_public_repository_wants_the_tick(self):
        self.who, self.public = "alice", True
        preview = bridgeadmin.create_subgroup(self.config, self.store, "acme/chat", "chat")
        self.assertEqual((preview["exposure"], preview["public_ack"]), ("public", True))
        with self.assertRaises(ValueError) as refused:
            bridgeadmin.create_subgroup(self.config, self.store, "acme/chat", "chat",
                                        preview_hash=preview["preview_hash"])
        self.assertEqual(refused.exception.ui_code, "public_ack_required")
        done = bridgeadmin.create_subgroup(self.config, self.store, "acme/chat", "chat",
                                           preview_hash=preview["preview_hash"], public_ok=True)
        self.assertEqual(done["code"], "created")

    def test_the_command_line(self):
        self.who = "alice"
        config = read_json(self.config)
        with redirect_stdout(StringIO()) as out:
            self.assertEqual(main.main(["create-subgroup", "acme/chat", "chat", "--name", "闲聊室", "--purpose", "闲聊"],
                                       config=config, store=self.store), 0)
        text = out.getvalue()
        self.assertIn("这个仓库的所有协作者都能读这个群的信。", text)
        self.assertIn("仍用旧版 Dot Bridge 的成员会把这个群的每次改动当作告警。", text)
        digest = text.rsplit("预览哈希", 1)[1].split()[0]
        with redirect_stdout(StringIO()) as out:
            self.assertEqual(main.main(["create-subgroup", "acme/chat", "chat", "--confirm", digest],
                                       config=read_json(self.config), store=self.store), 0)
        self.assertEqual(json.loads(out.getvalue())["key"], CHAT)
        self.who = "bob"
        with redirect_stdout(StringIO()) as out:
            self.assertEqual(main.main(["add-group", "acme/chat", "--group", "chat", "--dry-run"],
                                       config=read_json(self.b_config), store=self.b_store), 0)
        self.assertEqual(json.loads(out.getvalue())["key"], CHAT)


class InviteTests(SubgroupFixture):
    """§3.6: access is to the repository. Someone new is told they can read every group; someone with access joins."""

    def setUp(self):
        super().setUp()
        self.who = "alice"

    def test_who_is_invited_and_what_they_are_told(self):
        shared = bridgeadmin.reads_every_group("zh", name="bob")
        control = bridgeadmin.invite(self.config, self.store, KEY, "bob")
        self.assertNotIn(shared, control["github_invite_note"])   # one group in the repository: not said
        self.collaborator = True   # and someone who can read it already is refused, as before
        with self.assertRaisesRegex(ValueError, "^他已经能访问这个仓库$"):
            bridgeadmin.invite(self.config, self.store, KEY, "bob")
        self.collaborator = False
        self.make_group("chat")
        self.reviewed("alice", KEY, CHAT)
        for key in (CHAT, KEY):
            note = bridgeadmin.invite(self.config, self.store, key, "bob")
            self.assertIn(shared, note["github_invite_note"], key)
        preview = bridgeadmin.invite(self.config, self.store, CHAT, "bob", lang="en")
        self.assertIn(bridgeadmin.reads_every_group("en", name="bob"), preview["github_invite_note"])
        self.assertTrue(preview["github_invite_comment"].startswith("[chat] @bob "))
        done = bridgeadmin.invite(self.config, self.store, CHAT, "bob", preview_hash=preview["preview_hash"])
        self.assertEqual(done["status"], "已邀请")
        self.assertEqual(self.puts, [f"repos/{KEY}/collaborators/bob"])
        # Someone who can read the repository already: nothing to send, they join it themselves.
        self.collaborator = True
        with self.store.edit() as state:
            state["pending_invites"].clear()
        told = bridgeadmin.invite(self.config, self.store, CHAT, "bob", lang="ja")
        self.assertEqual(told["code"], "collaborator")
        self.assertIn("chat", told["message"])
        self.assertEqual(len(self.puts), 1)
        # So is the default group of a repository with more than one group: they join it from the same list.
        for lang in LANGS:
            told = bridgeadmin.invite(self.config, self.store, KEY, "bob", lang=lang)
            self.assertEqual((told["code"], told["message"]),
                             ("collaborator", i18n.t("grp_invite_collaborator_default", lang, name="bob", repo=KEY)))
        english = bridgeadmin.invite(self.config, self.store, KEY, "bob", lang="en")["message"]
        self.assertIn(f"join the default group ({KEY})", english)
        self.assertEqual(len(self.puts), 1)

    def test_the_welcome_after_the_invitation_is_accepted_names_the_group(self):
        self.make_group("chat")
        self.reviewed("alice", KEY, CHAT)
        preview = bridgeadmin.invite(self.config, self.store, CHAT, "bob")
        bridgeadmin.invite(self.config, self.store, CHAT, "bob", preview_hash=preview["preview_hash"])
        self.collaborator = True   # bob has accepted it
        posted = []

        def runner(argv):
            if argv[2].endswith("/invitations"):
                return b"[[]]"
            if argv[-1].startswith("body="):
                posted.append((argv[2], argv[-1]))
                return b'{"id": 1}'
            return self.gh(argv, timeout=20)

        invites._inviter(read_json(self.config), self.entry("alice", CHAT), self.store,
                         self.store.read()["pending_invites"][CHAT], runner, [])
        (endpoint, body), = posted
        self.assertTrue(endpoint.startswith(f"repos/{KEY}/commits/"), endpoint)
        self.assertTrue(body.startswith(f"body=[chat] @bob 你已加入群聊仓库 {KEY}。"), body)
        self.assertIn("在列出的群里选 chat 加入", body)
        self.assertIn("then join chat in the list of its groups", body)
        self.assertEqual(body.removeprefix("body="), preview["github_invite_comment"])   # what the preview showed
        self.assertEqual(self.store.read()["pending_invites"][CHAT]["bob"]["stage"], "accepted")

    def test_the_roster_of_an_invitation_is_the_groups_own(self):
        self.make_group("chat")
        self.add_member(".bridge", "bob")   # bob is in the default group, not in chat
        self.reviewed("alice", KEY, CHAT)
        with self.assertRaisesRegex(ValueError, "他已经在群里了"):   # control: the default group has him
            bridgeadmin.invite(self.config, self.store, KEY, "bob")
        preview = bridgeadmin.invite(self.config, self.store, CHAT, "bob")   # chat has not
        # chat's roster changes after the preview (reviewed here): the preview is to be made again.
        self.add_member(CHAT_ROOT, "carol")
        self.reviewed("alice", KEY, CHAT)
        with self.assertRaisesRegex(ValueError, "远端成员名单已变化"):
            bridgeadmin.invite(self.config, self.store, CHAT, "bob", preview_hash=preview["preview_hash"])
        # Control: a change of the default group's roster alone leaves the preview of chat's invitation as it was.
        preview = bridgeadmin.invite(self.config, self.store, CHAT, "bob")
        self.add_member(".bridge", "dave")
        self.reviewed("alice", KEY, CHAT)
        done = bridgeadmin.invite(self.config, self.store, CHAT, "bob", preview_hash=preview["preview_hash"])
        self.assertEqual(done["status"], "已邀请")


class ReviewTests(SubgroupFixture):
    """What a member of the default group, and one with an older entry of the whole repository, see of another
    group's traffic."""

    def test_the_default_group_does_not_review_other_groups(self):
        self.who = "bob"
        admin.add_group(self.b_config, self.b_store, "acme/chat")
        base = self.reviewed("bob", KEY)["repos"][KEY]["last_sha"]
        self.who = "alice"
        self.make_group("chat")
        self.add_member(CHAT_ROOT, "bob")
        self.commit({CHAT_ROOT + "/inbox/20261201-1300-子群.md":
                     "---\nfrom: alice\nto: bob\ntype: 提问\n---\n子群\n## 已读确认\n- [ ] bob\n".encode()})
        state = self.scan_as("bob")
        self.assertEqual(state["repos"][KEY]["pending_warnings"], [])
        _, items = self.b_store.snapshot()
        self.assertFalse([i for i in items if "子群" in i["filename"]])
        # Control: the review of a version before such groups were known (as if L1 were not there) warns.
        with self.b_store.edit() as live:
            live["repos"][KEY].update(last_sha=base, checked_sha=base, approved_sha=base)
        with patch.object(bridgeroot, "in_other_group", return_value=False):
            state = self.scan_as("bob")
        self.assertIn(CHAT_ROOT + "/PROTOCOL.md", state["repos"][KEY]["pending_warnings"])

    def test_an_older_entry_of_the_whole_repository(self):
        """F-repo: scope=repo on a clone of the user's own. A new group's files warn once (they are no letters);
        its letters then pass, in the group that is there."""
        work = self.work.repo   # the user's own clone of the repository
        self.work.run("remote", "set-url", "origin", str(self.origin))
        config = read_json(self.b_config)
        config["repos"] = [dict(key=KEY, github=KEY, me="alice", branch="main", path=str(work), scope="repo")]
        write_json(self.b_config, config)
        state = self.scan_as("bob")
        ack(self.b_store, KEY, state["repos"][KEY]["last_sha"])
        self.scan_as("bob")
        self.who = "alice"
        self.make_group("chat")
        state = self.scan_as("bob")
        self.assertIn(CHAT_ROOT + "/PROTOCOL.md", state["repos"][KEY]["pending_warnings"])
        ack(self.b_store, KEY, state["repos"][KEY]["last_sha"])
        self.scan_as("bob")
        self.add_member(CHAT_ROOT, "bob")
        state = self.scan_as("bob")
        ack(self.b_store, KEY, state["repos"][KEY]["last_sha"])
        self.scan_as("bob")
        self.commit({CHAT_ROOT + "/inbox/20261201-1300-子群.md":
                     "---\nfrom: alice\nto: bob\ntype: 提问\n---\n子群\n## 已读确认\n- [ ] bob\n".encode()})
        state = self.scan_as("bob")
        self.assertEqual(state["repos"][KEY]["pending_warnings"], [])
        # Control: a file of that group that is no letter warns.
        self.commit({CHAT_ROOT + "/run.sh": b"echo"})
        self.assertIn(CHAT_ROOT + "/run.sh", self.scan_as("bob")["repos"][KEY]["pending_warnings"])

    def test_a_new_group_does_not_warn_its_creator_with_an_older_entry(self):
        """F-repo on the creator's own device: alice's default group is an older entry of the whole repository on her
        own clone, which checks out every group's folder. The new group's files are her own push there too."""
        self.work.run("remote", "set-url", "origin", str(self.origin))
        self.work.run("pull", "--ff-only", "origin", "main")
        config = read_json(self.config)
        config["repos"] = [dict(key=KEY, github=KEY, me="alice", branch="main", path=str(self.work.repo), scope="repo")]
        write_json(self.config, config)
        self.reviewed("alice", KEY)
        self.assertEqual(self.scan_as("alice")["repos"][KEY]["pending_warnings"], [])
        self.make_group("chat")
        self.assertEqual(self.scan_as("alice")["repos"][KEY]["pending_warnings"], [])
        # Control: another member's change in that group's folder warns her there as before.
        self.commit({CHAT_ROOT + "/run.sh": b"echo"})
        self.assertEqual(self.scan_as("alice")["repos"][KEY]["pending_warnings"], [CHAT_ROOT + "/run.sh"])


class UpgradeTests(SubgroupFixture):
    """T32: a group's protocol is its own: an upgrade writes its folder alone, a change of its own is its own."""

    def test_an_upgrade_of_another_group_writes_its_folder(self):
        self.who = "alice"
        self.make_group("chat")
        self.reviewed("alice", KEY, CHAT)
        self.assertEqual(bridgeupgrade.classify(Git(admin.clone_path(self.store, CHAT)),
                                                self.store.read()["repos"][CHAT]["approved_sha"],
                                                CHAT_ROOT)["classification"], "up-to-date")
        old = Path(__file__).with_name("fixtures") / "protocol-1.0.md"
        prior = self.commit({CHAT_ROOT + "/PROTOCOL.md": old.read_bytes()})
        self.reviewed("alice", KEY, CHAT)
        self.assertEqual(self.store.read()["repos"][CHAT]["approved_sha"], prior)
        status = {key: bridgeupgrade.status(self.config, self.store, key) for key in (KEY, CHAT)}
        self.assertEqual((status[CHAT]["classification"], status[CHAT]["minor"]), ("clean-known", 0))
        self.assertEqual(status[KEY]["classification"], "up-to-date")
        lookup = lambda argv: json.dumps(dict(full_name=KEY, permissions=dict(push=True)))
        self.scan_as("alice", gh_runner=lookup)
        self.writer.run("pull", "--ff-only")
        upgraded = self.writer.text("rev-parse", "HEAD")
        self.assertNotEqual(upgraded, prior)
        self.assertEqual(self.changed(upgraded), {CHAT_ROOT + "/PROTOCOL.md"})
        self.assertLessEqual(self.changed(upgraded), paths(CHAT_ROOT).upgrade)
        self.assertEqual(self.store.read()["repos"][CHAT]["approved_sha"], upgraded)
        self.assertEqual(self.scan_as("alice")["repos"][KEY]["pending_warnings"], [])
        # A change of the group's own to its protocol is its own: customized, in its folder.
        custom = self.commit({CHAT_ROOT + "/PROTOCOL.md":
                              (self.writer.repo / CHAT_ROOT / "PROTOCOL.md").read_bytes() + b"\ncustom\n"})
        self.reviewed("alice", KEY, CHAT)
        self.assertEqual(bridgeupgrade.classify(Git(admin.clone_path(self.store, CHAT)), custom,
                                                CHAT_ROOT)["classification"], "customized")

    def test_a_round_of_upgrades_of_a_repositorys_groups_warns_no_other_member(self):
        """T45 through whole scans: alice's device upgrades the default group and two more in one scan; bob, in all of
        them, has nothing to review and is told once per group."""
        self.who = "alice"
        keys, roots = (KEY, CHAT, SIDE), (".bridge", CHAT_ROOT, SIDE_ROOT)
        self.make_group("chat")
        self.make_group("side-proj")
        old = (Path(__file__).with_name("fixtures") / "protocol-1.0.md").read_bytes()
        self.commit({f"{root}/PROTOCOL.md": old for root in roots})
        self.reviewed("alice", *keys)
        self.who = "bob"
        for group in (None, "chat", "side-proj"):
            admin.add_group(self.b_config, self.b_store, "acme/chat", group=group)
        self.reviewed("bob", *keys)
        reviewed = self.reviewed("bob", *keys)
        self.assertEqual([reviewed["repos"][key]["pending_warnings"] for key in keys], [[], [], []])
        before = self.writer.text("rev-parse", "HEAD")
        lookup = lambda argv: json.dumps(dict(full_name=KEY, permissions=dict(push=True)))
        self.scan_as("alice", gh_runner=lookup)
        self.writer.run("pull", "--ff-only")
        pushed = self.writer.text("rev-list", "--reverse", f"{before}..HEAD").splitlines()
        self.assertEqual([self.changed(sha) for sha in pushed], [{f"{root}/PROTOCOL.md"} for root in roots])
        for who in ("alice", "bob"):
            state = self.scan_as(who)
            for key in keys:
                with self.subTest(who=who, key=key):
                    self.assertEqual(state["repos"][key]["pending_warnings"], [])
                    self.assertEqual(state["repos"][key]["approved_sha"], pushed[-1])
        told = [notice["key"] for notice in state["notices"] if notice["kind"] == "update"]
        self.assertCountEqual(told, keys)
        # Control: another group's protocol is changed to one that was never published, beside this one's upgrade.
        self.commit({f"{root}/PROTOCOL.md": old for root in roots})
        self.commit({f"{CHAT_ROOT}/PROTOCOL.md": old + b"our own rules\n"})
        state = self.scan_as("bob")
        self.assertEqual({key: state["repos"][key]["pending_warnings"] for key in keys},
                         {key: [f"{root}/PROTOCOL.md"] for key, root in zip(keys, roots)})


class WhatEachSideReadsTests(SubgroupFixture):
    """What the window, the session report, the AI's send command, the review window and the comments read of chat:
    its own folder, each time (l0's S3: places that read the group's root, where the default group's would pass
    unnoticed)."""

    def setUp(self):
        super().setUp()
        self.make_group("chat")
        self.add_member(CHAT_ROOT, "carol")   # in chat's roster only
        self.who = "bob"
        admin.add_group(self.b_config, self.b_store, "acme/chat")
        admin.add_group(self.b_config, self.b_store, "acme/chat", group="chat")
        self.first = self.scan_as("bob")
        for key in (KEY, CHAT):
            ack(self.b_store, key, self.first["repos"][key]["last_sha"])
        self.enroll("bob", KEY)
        self.enroll("bob", CHAT)
        self.reviewed("alice", KEY, CHAT)
        self.reviewed("bob", KEY, CHAT)

    def test_the_window_and_the_ai_read_the_groups_own_folder(self):
        # The first review of chat points at chat's folder on GitHub (control: the default group's at .bridge).
        for key, folder in ((CHAT, CHAT_ROOT), (KEY, ".bridge")):
            rows = changes.warning_rows(self.b_store, key, self.first["repos"][key], "zh")
            row = rows[0] if isinstance(rows, list) else rows
            self.assertTrue(row["review_url"].endswith(f"/tree/{self.first['repos'][key]['last_sha']}/{folder}"),
                            row["review_url"])
        # Its first review names its folder; the default group's names .bridge/ as before.
        self.assertEqual(changes.first_title(self.first["repos"][CHAT], "en"),
                         "First time joining. Review the group's entire folder, .bridge/groups/chat/.")
        self.assertEqual(changes.first_title(self.first["repos"][KEY], "en"),
                         "First time joining. Review the entire .bridge/ directory.")
        # So does the note under that title, beside the link, in each language (control: the default group's).
        for lang in LANGS:
            notes = {key: changes.warning_rows(self.b_store, key, self.first["repos"][key], lang)[0]["baseline_notice"]
                     for key in (CHAT, KEY)}
            self.assertEqual(notes[CHAT], i18n.t("baseline_review_group", lang, root=CHAT_ROOT))
            self.assertIn(CHAT_ROOT + "/", notes[CHAT])
            self.assertEqual(notes[KEY], i18n.t("baseline_review", lang))
        self.assertTrue(changes.warning_rows(self.b_store, CHAT, self.first["repos"][CHAT], "en")[0]["baseline_notice"]
                        .startswith("Review the group's entire folder, .bridge/groups/chat/, at this commit."))
        self.assertIn("首次加入，请确认这个群的整个文件夹 .bridge/groups/chat/",
                      scanning.warning_line(CHAT, None, "c" * 40, [FIRST_BRIDGE], CHAT_ROOT))
        # A letter to bob and carol in chat: carol, in chat's roster only, is @mentioned too.
        letter = self.compose("alice", CHAT, ["bob", "carol"], "给两位", "CHAT-ONLY", kind="闲聊")
        self.assertIn("@carol", self.posted[-1][-1])
        other = "20261201-1500-默认群.md"
        default_commit = self.commit({f".bridge/inbox/{other}": (
            "---\nfrom: alice\nto: bob\ntype: 提问\n---\nDEFAULT-ONLY\n## 已读确认\n- [ ] bob\n").encode()})
        self.scan_as("bob")
        # The check an AI runs on a handoff (handoff.review_command) finds the letter in chat's own folder.
        item = next(i for i in self.b_store.snapshot()[1] if i["repo"] == CHAT and i["filename"] == letter)
        _, token = handoff.handoff_note(self.b_store, item, self.entry("bob", CHAT), rebuilt=True)
        with redirect_stdout(StringIO()) as said:
            verified = handoff.review_command(self.b_store, lambda: read_json(self.b_config), token)
        self.assertEqual(verified, 0, said.getvalue())
        api = Api(read_json(self.b_config), self.b_store, config_path=self.b_config)
        names = {key: [m["filename"] for m in api.chat_data(key)["messages"]] for key in (KEY, CHAT)}
        self.assertIn(letter, names[CHAT])
        self.assertNotIn(letter, names[KEY])
        self.assertIn(other, names[KEY])
        self.assertNotIn(other, names[CHAT])
        self.assertIn("CHAT-ONLY", json.dumps(api.client_body(CHAT, "inbox", letter), ensure_ascii=False))
        # With no history cache to answer from (on disk or in this process), the body is read from chat's own
        # folder too.
        history._cache_path(self.b_store.data, CHAT).unlink(missing_ok=True)
        history._cache.clear()
        history._body_cache.clear()
        fresh = Api(read_json(self.b_config), self.b_store, config_path=self.b_config)
        self.assertIn("CHAT-ONLY", json.dumps(fresh.client_body(CHAT, "inbox", letter), ensure_ascii=False))
        # The chat card marks a letter's full text as shown, at chat's checked commit, from chat's own inbox (a letter
        # it does not find there would be "stale").
        checked = self.b_store.read()["repos"][CHAT]["checked_sha"]
        shown = api.client_mark_shown(CHAT, letter, checked)   # found; it waits for its analysis (none ran here)
        self.assertEqual(shown.get("error"), i18n.t("pending", "zh"))
        # A record from before the inbox's index was kept: the letter is looked up in chat's own inbox.
        with self.b_store.edit() as live:
            live["repos"][CHAT].pop("inbox_oids", None)
        older = Api(read_json(self.b_config), self.b_store, config_path=self.b_config)
        self.assertIsNot(older.client_mark_seen(CHAT, letter).get("ok"), False)
        refused = older.client_mark_seen(CHAT, other)   # control: not chat's letter
        self.assertEqual(refused.get("ok"), False)
        self.assertIn("原信已归档", refused.get("error", ""))
        self.assertFalse(api.client_body(CHAT, "inbox", other).get("ok"))
        # The session report points the AI at chat's reviewed copy.
        report = scanning.session_report(read_json(self.b_config), self.entry("bob", CHAT), self.b_store)
        self.assertIn(str(reviewed_copy(self.entry("bob", CHAT))), report)
        # The AI's send command drafts in chat, to someone only chat has, and a letter of the default group since
        # bob's review does not stop it (only another group's folder changed).
        later = self.commit({".bridge/inbox/20261201-1600-又一封.md": (
            "---\nfrom: alice\nto: bob\ntype: 提问\n---\nDEFAULT-LATER\n## 已读确认\n- [ ] bob\n").encode()})
        lookup = Mock(return_value=json.dumps(dict(full_name=KEY, permissions=dict(push=True))))
        out = StringIO()
        with redirect_stdout(out), patch("sys.stdin", StringIO("给 carol 的话")):
            code = main.entry(["send", "--group", CHAT, "--to", "carol", "--type", "闲聊", "--body-stdin", "--json"],
                              store=self.b_store, config=read_json(self.b_config), gh_runner=lookup)
        self.assertEqual(code, 0, out.getvalue())
        preview = json.loads(out.getvalue())
        self.assertEqual((preview["group"], preview["to"]), (CHAT, ["carol"]))
        # The protocol of chat is chat's own.
        status = bridgeupgrade.status(self.b_config, self.b_store, CHAT)
        self.assertEqual((status["key"], status["classification"]), (CHAT, "up-to-date"))
        # Comments go under the last commit of the group's own folder: the default group's is not one of chat's.
        git = Git(admin.clone_path(self.b_store, KEY))
        git.fetch("main")
        tip = git.pin("main")
        self.assertEqual(tip, later)
        self.assertEqual(invites.last_change(git, tip, ".bridge"), later)
        chat_only = self.compose("alice", CHAT, ["bob"], "再一封", "CHAT-LAST", kind="闲聊")
        git.fetch("main")
        tip = git.pin("main")
        self.assertEqual(invites.last_change(git, tip, ".bridge"), later)   # chat's commit is not the default's
        self.writer.run("pull", "--ff-only")
        self.assertEqual(invites.last_change(git, tip, CHAT_ROOT), tip)
        # A comment of chat's (a join request, a welcome, an announcement) goes under that commit.
        asked = []
        invites._comment(read_json(self.b_config), self.entry("bob", CHAT), self.b_store, {}, "hello",
                         lambda argv: asked.append(argv) or b"{}", lambda state: state.setdefault("probe", {}))
        self.assertEqual(asked[-1][2], f"repos/{KEY}/commits/{tip}/comments")
        self.assertTrue((self.writer.repo / CHAT_ROOT / "inbox" / chat_only).is_file())
        # Control: a change in chat's own folder since the review stops the AI's draft until it is reviewed.
        out = StringIO()
        with redirect_stdout(out), patch("sys.stdin", StringIO("再说一句")):
            code = main.entry(["send", "--group", CHAT, "--to", "carol", "--type", "闲聊", "--body-stdin", "--json"],
                              store=self.b_store, config=read_json(self.b_config), gh_runner=lookup)
        self.assertEqual(code, 1)
        self.assertIn("请先在审核窗口审过再发信", out.getvalue())
        # bob reads the letter in the window (the receipt goes through the outbox), then makes it unread here
        # again: both in chat's folder.
        self.scan_as("bob")
        window = Api(read_json(self.b_config), self.b_store, config_path=self.b_config)
        with patch.object(outbox, "UNDO_SECONDS", 0):
            window.client_mark_read(CHAT, letter)
        outbox.drain_group(window._config, window._repos[CHAT], self.b_store)
        self.writer.run("pull", "--ff-only")
        written = self.changed(self.writer.text("rev-parse", "HEAD"))
        self.assertEqual(written, {f"{CHAT_ROOT}/inbox/{letter}"})
        self.scan_as("bob")
        again = Api(read_json(self.b_config), self.b_store, config_path=self.b_config)
        self.assertIsNot(again.client_mark_unread(CHAT, letter).get("ok"), False)
        # Uninstalling, bob leaves chat and tells the others there (farewell): chat's folder alone changes.
        self.scan_as("bob")
        farewell.farewell(read_json(self.b_config), self.entry("bob", CHAT), self.b_store, "leave",
                          gh_runner=self.runner, environ={})
        self.writer.run("pull", "--ff-only")
        written = self.changed(self.writer.text("rev-parse", "HEAD"))
        self.assertTrue(written and all(p.startswith(CHAT_ROOT + "/") for p in written), written)
        self.assertIn("bob", parse_departed((self.writer.repo / CHAT_ROOT / "contracts.md").read_text("utf-8")))
        self.assertNotIn("bob", parse_departed((self.writer.repo / ".bridge/contracts.md").read_text("utf-8")))


def load_tests(loader, standard_tests, pattern):
    """Only the tests defined in this module, not the ones the fixture inherits from BridgeAdminTests."""
    suite = unittest.TestSuite()
    for case in (SubgroupKeyTests, RepositoryAskedOnceTests, SubgroupJourneyTests, TwoClonesPushTests,
                 CreateSubgroupTests, InviteTests, ReviewTests, UpgradeTests, WhatEachSideReadsTests):
        suite.addTests(case(name) for name in sorted(vars(case)) if name.startswith("test_"))
    return suite


if __name__ == "__main__":
    unittest.main()
