"""Other groups' folders under .bridge/groups/: recognized, not reviewed or written as the default group's, and
names that a case-insensitive checkout would merge always warn. Real Git, fictional members and repositories."""
from pathlib import Path
import unittest
from unittest.mock import Mock, patch
import uuid

from swall import bridgeroot, changes, farewell, groupadmin as admin, history, send, statuscheck
from swall.bridgetemplate import PUBLISHED, render_template, upgrade_template
from swall.gitio import Git, GitError
from swall.locations import reviewed_copy
from swall.scan import Snapshot, ack, session_report, warnings_since
from swall.state import Store, read_json
from tests.git_fixture import RepositoryFixture
from tests.test_groupadmin import KEY, GroupAdminFixture

ROSTER = "## 成员名单\n| 名字 | 平台 |\n| --- | --- |\n"
LETTER = "---\nfrom: alice\nto: bob\ntype: 提问\n---\n开会吗？\n## 已读确认\n- [ ] bob\n"
HELLO = "20261201-1200-hello.md"
CHAT = bridgeroot.GROUPS + "/chat"
SIDE = bridgeroot.GROUPS + "/side-proj"


def roster(*members):
    return (ROSTER + "".join(f"| {m} | PC |\n" for m in members)).encode()


def group_files(root, members, info=None):
    files = {f"{root}/PROTOCOL.md": b"protocol", f"{root}/contracts.md": roster(*members),
             f"{root}/inbox/{HELLO}": LETTER.encode(), f"{root}/archive/20261130-1200-old.md": LETTER.encode(),
             f"{root}/status/alice.md": "## 当前状态\n开会".encode()}
    if info:
        files[f"{root}/GROUP.md"] = info.encode()
    return files


def commit_files(git, files, folder, message="update"):
    """Commit on top of main in a bare repository, writing {path: bytes, (mode, bytes), or None to delete} through
    a separate index, so that names which differ only in case can sit side by side as on another system."""
    git.run("config", "core.ignorecase", "false")
    parent = git.text("rev-parse", "refs/heads/main")
    index = folder / f"index-{uuid.uuid4().hex}"
    git.run("read-tree", parent, index_file=index)
    lines = []
    for path, value in files.items():
        if value is None:
            lines.append(f"0 {'0' * 40}\t{path}\n")
            continue
        mode, data = value if isinstance(value, tuple) else ("100644", value)
        oid = git.run("hash-object", "-w", "--no-filters", "--stdin", input=data).stdout.decode().strip()
        lines.append(f"{mode} {oid}\t{path}\n")
    git.run("update-index", "--index-info", input="".join(lines).encode(), index_file=index)
    tree = git.run("write-tree", index_file=index).stdout.decode().strip()
    sha = git.text("commit-tree", tree, "-p", parent, "-m", message)
    git.run("update-ref", "refs/heads/main", sha, parent)
    index.unlink()
    return sha


class RootTests(unittest.TestCase):
    def test_bridge_root_comes_from_the_groups_own_entry(self):
        for repo in ({}, dict(scope="repo"), dict(scope="bridge", key="acme/chat", github="acme/chat"),
                     dict(subgroup=None)):
            with self.subTest(repo=repo):
                self.assertEqual(bridgeroot.bridge_root(repo), ".bridge")
        self.assertEqual(bridgeroot.bridge_root(dict(subgroup="chat", key="acme/chat/chat")), CHAT)
        for name in ("", "Chat", "chat/inbox", "..", "-chat", "a" * 41, "chat\n", 7):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "invalid subgroup"):
                bridgeroot.bridge_root(dict(subgroup=name))

    def test_paths_of_the_default_and_of_another_group(self):
        own = bridgeroot.paths(".bridge")
        self.assertEqual((own.root, own.inbox, own.archive, own.status),
                         (".bridge", ".bridge/inbox", ".bridge/archive", ".bridge/status"))
        self.assertEqual((own.contracts, own.version, own.protocol, own.group_info),
                         (".bridge/contracts.md", ".bridge/VERSION", ".bridge/PROTOCOL.md", ".bridge/GROUP.md"))
        self.assertEqual(own.minor, {".bridge/PROTOCOL.md", ".bridge/TEMPLATE.md"})
        self.assertEqual(own.upgrade, {".bridge/PROTOCOL.md", ".bridge/TEMPLATE.md", ".bridge/VERSION"})
        self.assertEqual(own.empty_files, (".bridge/archive/.gitkeep", ".bridge/inbox/.gitkeep",
                                           ".bridge/status/.gitkeep"))
        self.assertEqual(own.bridge_files, own.upgrade.union(own.empty_files, {".bridge/contracts.md",
                                                                               ".bridge/README.md", own.group_info}))
        # GROUP.md holds what the user gives (groupinfo.render, bridgeadmin.create_bridge): not from the template.
        self.assertEqual(set(render_template("alice", "PC")), own.bridge_files - {own.group_info})
        # Another group has the same files under its own root, and nothing of the default group's.
        chat = bridgeroot.paths(CHAT)
        for field in ("inbox", "contracts", "group_info"):
            self.assertEqual(getattr(chat, field), getattr(own, field).replace(".bridge", CHAT, 1))
        self.assertEqual(chat.bridge_files, {path.replace(".bridge", CHAT, 1) for path in own.bridge_files})
        self.assertEqual(set(render_template("alice", "PC", CHAT)), chat.bridge_files - {chat.group_info})
        self.assertTrue(all(bridgeroot.owns(CHAT, path) for path in chat.bridge_files))
        for root in ("", ".", ".BRIDGE", ".bridge/", ".bridge/groups", ".bridge/groups/", ".bridge/groups/Chat",
                     f"{CHAT}/inbox", ".bridge/inbox", "docs"):
            with self.subTest(root=root), self.assertRaisesRegex(ValueError, "not a group's root"):
                bridgeroot.paths(root)

    def test_which_paths_are_another_groups_or_in_the_bridge_at_all(self):
        for root, path, expected in ((".bridge", f"{CHAT}/run.sh", True), (".bridge", f"{CHAT}/inbox\\x.md", True),
                                     (".bridge", f"{bridgeroot.GROUPS}/notes.md", True),
                                     (".bridge", bridgeroot.GROUPS, False), (".bridge", ".bridge/inbox/x.md", False),
                                     (".bridge", "src/x.py", False), (CHAT, f"{CHAT}/run.sh", False),
                                     (CHAT, f"{CHAT}ter/run.sh", True), (CHAT, f"{SIDE}/run.sh", True),
                                     (CHAT, ".bridge/inbox/x.md", False)):
            with self.subTest(root=root, path=path):
                self.assertIs(bridgeroot.in_other_group(root, path), expected)
        for path, expected in ((".bridge", True), (".bridge/inbox/x.md", True), (".BRIDGE/x.md", True),
                               (".bridges/x.md", False), ("docs/.bridge/x.md", False)):
            with self.subTest(path=path):
                self.assertIs(bridgeroot.in_bridge(path), expected)

    def test_owns_compares_bytes_and_leaves_other_groups_out_of_the_default(self):
        for root, path, expected in (
                (".bridge", f".bridge/inbox/{HELLO}", True),
                (".bridge", ".bridge/contracts.md", True),
                (".bridge", ".bridge/devices/a.json", True),
                (".bridge", ".bridge/groups", True),
                (".bridge", f"{CHAT}/inbox/{HELLO}", False),
                (".bridge", f".BRIDGE/inbox/{HELLO}", False),
                (".bridge", f".bridge/inbox\\{HELLO}", False),
                (".bridge", ".bridge/../x.md", False),
                (".bridge", ".bridge//x.md", False),
                (".bridge", ".bridge/./x.md", False),
                (".bridge", "README.md", False),
                (CHAT, f"{CHAT}/inbox/{HELLO}", True),
                (CHAT, f"{CHAT}ter/inbox/{HELLO}", False),
                (CHAT, f".bridge/inbox/{HELLO}", False)):
            with self.subTest(root=root, path=path):
                self.assertIs(bridgeroot.owns(root, path), expected)

    def test_root_of_only_real_roots(self):
        roots = {CHAT, SIDE}
        self.assertEqual(bridgeroot.root_of(f"{SIDE}/inbox/{HELLO}", roots), SIDE)
        self.assertEqual(bridgeroot.root_of(f"{CHAT}/status/alice.md", roots), CHAT)
        for path in (f"{bridgeroot.GROUPS}/CHAT/inbox/{HELLO}", f"{bridgeroot.GROUPS}/ghost/inbox/{HELLO}",
                     f".bridge/inbox/{HELLO}", f"{CHAT}/inbox\\x.md"):
            with self.subTest(path=path):
                self.assertIsNone(bridgeroot.root_of(path, roots))

    def test_same_name_as_a_case_insensitive_system_sees_it(self):
        for first, second in ((".BRIDGE", ".bridge"), (".Bridge", ".bridge"), ("Groups", "groups"),
                              (".brıdge", ".bridge"), ("Café.md", "café.md"),
                              (".bri\u200cdge", ".bridge")):
            with self.subTest(first=first):
                self.assertTrue(bridgeroot.same_name(first, second))
        self.assertFalse(bridgeroot.same_name(".bridges", ".bridge"))
        self.assertFalse(bridgeroot.same_name("20261201-1200-a.md", "20261201-1200-b.md"))

    def test_the_default_group_never_writes_into_another_groups_folder(self):
        """T6: the path check runs before any Git command."""
        letter = (b"000000", b"100644", b"letter")
        for path in (f"{CHAT}/inbox/{HELLO}", f".BRIDGE/inbox/{HELLO}", "README.md"):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "必须全部位于"):
                send._verify(Mock(), "a" * 40, "b" * 40, {path: letter})
        # Positive control: its own root passes the path check and goes on to compare the candidate.
        with self.assertRaisesRegex(RuntimeError, "候选提交"):
            send._verify(Mock(), "a" * 40, "b" * 40, {f".bridge/inbox/{HELLO}": letter})

    def test_scoped_record_keeps_a_warning_about_a_name_spelled_like_bridge(self):
        record = dict(pending_warnings=[".BRIDGE", ".Bridge", f".bridge/inbox/{HELLO}", "docs/x.md"],
                      warning_changes={".BRIDGE": {"status": "A"}, "docs/x.md": {"status": "A"}})
        scoped = changes.scoped_record(record, dict(scope="bridge"))
        self.assertEqual(scoped["pending_warnings"], [".BRIDGE", ".Bridge", f".bridge/inbox/{HELLO}"])
        self.assertEqual(scoped["warning_changes"], {".BRIDGE": {"status": "A"}})


class ReviewTests(RepositoryFixture):
    """warnings_since on a repository with a default group and two other groups (F-main)."""
    clone_names = ("writer", "reader")
    author, email = "alice", "alice@example.invalid"

    @staticmethod
    def seed_files(root):
        files = group_files(".bridge", ("alice", "bob", "carol"))
        files.update(group_files(CHAT, ("alice", "bob"), "---\nname: 闲聊\npurpose: 闲聊\n---\n"))
        files.update(group_files(SIDE, ("alice",),
                                 "---\nname: 小工具\npurpose: 开发\nproject: example-org/tiny-tool\n---\n"))
        files.update({"README.md": b"readme", "src/x.py": b"print('x')\n"})
        for path, data in files.items():
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_bytes(data)

    def setUp(self):
        super().setUp()
        self.writer, self.reader = self.clones
        self.bare = Git(self.origin)
        self.base = self.reader.pin("main")

    def commit(self, files):
        return commit_files(self.bare, files, self.folder)

    def previous(self, hidden=False):
        """The record of a scan of the base commit that checked its names and left nothing to confirm."""
        return dict(last_sha=self.base, checked_sha=self.base, approved_sha=self.base, pending_warnings=[],
                    scan_inputs=dict(subgroups_hidden=hidden))

    def warnings(self, scope="bridge", hidden=False, previous=None, accepted=None, subgroup=None, own_commits=None):
        self.reader.fetch("main")
        pin = self.reader.pin("main")
        if previous is None:
            previous = self.previous(hidden)
        repo = dict(scope=scope, **(dict(subgroup=subgroup) if subgroup else {}))
        found, _, _ = warnings_since(self.reader, previous, pin, {}, repo, None,
                                     subgroups_hidden=hidden, accepted=accepted, own_commits=own_commits)
        return found

    def subgroup_traffic(self):
        """A letter, a receipt, a status file and the roster of chat, all in one range."""
        self.commit({f"{CHAT}/inbox/20261202-0900-next.md": LETTER.encode(),
                     f"{CHAT}/inbox/{HELLO}": LETTER.replace("[ ]", "[x]").encode(),
                     f"{CHAT}/status/bob.md": "## 当前状态\n在".encode(),
                     f"{CHAT}/contracts.md": roster("alice", "bob", "dave")})

    def test_clean_tree_has_no_alarms_and_real_roots(self):
        self.assertEqual(bridgeroot.tree_alarms(self.reader, self.base), {})
        self.assertEqual(bridgeroot.group_roots(self.reader, self.base), {".bridge", CHAT, SIDE})

    def test_group_roots_of_a_repository_without_a_default_group_or_without_any(self):
        self.commit({".bridge/PROTOCOL.md": ("100755", b"protocol")})   # such a group can be joined: it counts
        self.reader.fetch("main")
        self.assertEqual(bridgeroot.group_roots(self.reader, self.reader.pin("main")), {".bridge", CHAT, SIDE})
        self.commit({".bridge/PROTOCOL.md": None})
        self.reader.fetch("main")
        self.assertEqual(bridgeroot.group_roots(self.reader, self.reader.pin("main")), {CHAT, SIDE})
        self.commit({f"{CHAT}/PROTOCOL.md": None, f"{SIDE}/PROTOCOL.md": None,
                     ".bridge/PROTOCOL.md": ("120000", b"README.md")})   # a link is no protocol
        self.reader.fetch("main")
        self.assertEqual(bridgeroot.group_roots(self.reader, self.reader.pin("main")), frozenset())

    def test_every_reader_reads_the_group_it_is_asked_about(self):
        """The default group's letters, roster and status files, or another group's with its root: never both."""
        only_chat, only_default = "20261203-0900-chat.md", "20261203-0900-default.md"
        self.commit({f"{CHAT}/inbox/{only_chat}": LETTER.encode(), f".bridge/inbox/{only_default}": LETTER.encode(),
                     f"{CHAT}/status/bob.md": "## 当前状态\n在".encode(), ".bridge/contracts.md": roster("alice", "bob"),
                     f"{CHAT}/contracts.md": roster("alice", "bob", "dave")})
        self.reader.fetch("main")
        pin = self.reader.pin("main")
        record = dict(last_sha=pin, checked_sha=pin, approved_sha=pin, pending_warnings=[])
        for subgroup, root, letter, members in ((None, ".bridge", only_default, {"alice", "bob"}),
                                                ("chat", CHAT, only_chat, {"alice", "bob", "dave"})):
            with self.subTest(root=root):
                repo = dict(key="acme/chat" + (f"/{subgroup}" if subgroup else ""), github="acme/chat", me="bob",
                            branch="main", scope="bridge", path=str(self.reader.repo))
                if subgroup:
                    repo["subgroup"] = subgroup
                self.assertEqual(self.reader.roster(pin, root), members)
                snapshot = Snapshot(self.reader, pin, root=root)
                self.assertEqual((set(snapshot.inbox), snapshot.roster), ({HELLO, letter}, members))
                self.assertEqual(set(statuscheck.status_issues(self.reader, pin, "alice", members, {}, root)),
                                 {f"{root}/status/{name}.md" for name in (("alice", "bob") if subgroup else ("alice",))})
                rows, active, *_ = history._load(repo, pin, 65536)
                self.assertEqual({row["filename"] for row in rows}, {HELLO, letter, "20261130-1200-old.md"})
                self.assertEqual(set(active), members)
                self.assertEqual(history.get_body(repo, record, "inbox", letter)["path"], f"{root}/inbox/{letter}")
                self.assertFalse(history.get_body(repo, record, "inbox",
                                                  only_chat if letter == only_default else only_default)["ok"])
                item = send.inbox_read_item(dict(max_letter_bytes=65536), repo, pin, letter, state=None)
                changed, _ = send._approved(dict(max_letter_bytes=65536), repo, self.reader, pin, item, None,
                                            state=None)
                self.assertEqual(set(changed), {f"{root}/inbox/{letter}", f"{root}/archive/{letter}"})
                self.assertIn(f"/acme/chat/blob/main/{root}/inbox/", send.inbox_url(repo, letter))
                planned, name, recipients, _ = farewell.plan(dict(max_letter_bytes=65536), repo, self.reader, pin, "leave",
                                                             state=None)
                self.assertEqual({path.rpartition("/")[0] for path in planned},
                                 {root, f"{root}/inbox", f"{root}/archive"})
                self.assertEqual(set(recipients), members - {"bob"})
                self.assertEqual(reviewed_copy(repo), Path(repo["path"]).absolute() / root)

    def test_hidden_default_group_skips_other_groups(self):
        """T1."""
        self.subgroup_traffic()
        self.assertEqual(self.warnings(hidden=True), [])
        # Positive control: its own folder in the same range still warns.
        self.commit({".bridge/notes.txt": b"note"})
        self.assertEqual(self.warnings(hidden=True), [".bridge/notes.txt"])

    def test_default_group_that_still_checks_them_out_reviews_them_as_letters(self):
        """T2: only a group's letters, receipts and members' status pass; its roster and scripts warn."""
        self.subgroup_traffic()
        self.commit({f"{CHAT}/run.sh": ("100755", b"echo hi\n")})
        expected = [f"{CHAT}/contracts.md", f"{CHAT}/run.sh"]
        self.assertCountEqual(self.warnings(hidden=False), expected)
        self.assertCountEqual(self.warnings(scope="repo"), expected)
        # Positive control: with the folder left out of the checkout, nothing there is this group's to review.
        self.assertEqual(self.warnings(hidden=True), [])

    def test_whole_repository_scope_passes_only_real_groups_letters(self):
        """T3."""
        moved = f"{CHAT}/archive/{HELLO}"
        self.commit({f"{CHAT}/inbox/20261202-0900-next.md": LETTER.encode(),
                     f"{CHAT}/inbox/{HELLO}": None, moved: LETTER.replace("[ ]", "[x]").encode(),
                     f"{CHAT}/status/alice.md": b"update", f"{SIDE}/status/alice.md": b"update"})
        self.assertEqual(self.warnings(scope="repo"), [])
        bad = {f"{CHAT}/run.sh": b"echo hi\n", f"{CHAT}/GROUP.md": b"---\nname: x\n---\n",
               f"{CHAT}/status/carol.md": b"not a member of chat",
               f"{SIDE}/status/bob.md": b"not a member of side-proj",
               f"{bridgeroot.GROUPS}/ghost/inbox/{HELLO}": LETTER.encode(),
               f"{bridgeroot.GROUPS}/notes.md": b"not in a group",
               f"{CHAT}/inbox/sub/{HELLO}": LETTER.encode(),
               f"{CHAT}/inbox/invalid.md": LETTER.encode()}
        self.commit(bad)
        self.assertCountEqual(self.warnings(scope="repo"), bad)

    def test_a_group_without_a_plain_protocol_is_not_a_group(self):
        self.commit({f"{bridgeroot.GROUPS}/nogroup/inbox/{HELLO}": LETTER.encode(),
                     f"{bridgeroot.GROUPS}/exec/PROTOCOL.md": ("100755", b"protocol"),
                     f"{bridgeroot.GROUPS}/exec/inbox/{HELLO}": LETTER.encode()})
        self.assertCountEqual(self.warnings(scope="repo"), [
            f"{bridgeroot.GROUPS}/nogroup/inbox/{HELLO}", f"{bridgeroot.GROUPS}/exec/PROTOCOL.md",
            f"{bridgeroot.GROUPS}/exec/inbox/{HELLO}"])
        self.assertEqual(bridgeroot.group_roots(self.reader, self.reader.pin("main")), {".bridge", CHAT, SIDE})
        self.commit({".bridge/DEVICES": b"devices"})
        self.reader.fetch("main")
        self.assertEqual(bridgeroot.group_roots(self.reader, self.reader.pin("main")), frozenset())

    def test_names_spelled_like_bridge_or_groups_always_warn(self):
        """T4 (F-case): each variant warns in both scopes, also when the folder is left out; a letter does not."""
        letter = LETTER.encode()
        for variant, alarm in ((f".BRIDGE/inbox/{HELLO}", ".BRIDGE"),
                               (f".bridge/Groups/chat/inbox/{HELLO}", ".bridge/Groups"),
                               (f"{bridgeroot.GROUPS}/CHAT/inbox/{HELLO}", f"{bridgeroot.GROUPS}/CHAT"),
                               (f".Bridge/groups/chat/inbox/{HELLO}", ".Bridge")):
            with self.subTest(variant=variant):
                self.base = self.reader.pin("main")
                self.commit({variant: letter, ".bridge/inbox/20261203-0900-plain.md": letter})
                for scope, hidden in (("bridge", True), ("bridge", False), ("repo", False)):
                    found = self.warnings(scope=scope, hidden=hidden)
                    self.assertIn(alarm, found)
                    self.assertNotIn(".bridge/inbox/20261203-0900-plain.md", found)
                self.commit({variant: None})
                self.reader.fetch("main")
        # Positive control: the canonical spelling alone does not warn.
        self.base = self.reader.pin("main")
        self.commit({f".bridge/inbox/20261204-0900-plain.md": letter})
        self.assertEqual(self.warnings(), [])

    def test_two_letters_that_differ_only_in_case_warn(self):
        """T5 (F-case run3), in the default group and, unless left out, in another group."""
        upper, lower = "20261205-0900-Plan.md", "20261205-0900-plan.md"
        self.commit({f".bridge/inbox/{lower}": LETTER.encode()})
        # Positive control: one letter passes.
        self.assertEqual(self.warnings(), [])
        self.commit({f".bridge/inbox/{upper}": LETTER.replace("开会", "改期").encode()})
        for hidden in (False, True):   # the group's own: also where other groups' folders are left out
            self.assertCountEqual(self.warnings(hidden=hidden), [f".bridge/inbox/{lower}", f".bridge/inbox/{upper}"])
        self.base = self.reader.pin("main")
        self.commit({f".bridge/inbox/{upper}": None, f"{CHAT}/status/Alice.md": b"same file on Windows"})
        pair = [f"{CHAT}/status/Alice.md", f"{CHAT}/status/alice.md"]
        self.assertCountEqual(self.warnings(scope="repo"), pair)
        self.assertCountEqual(self.warnings(hidden=False), pair)
        self.assertCountEqual(bridgeroot.tree_alarms(self.reader, self.reader.pin("main")), pair)
        # Inside another group that the default group's checkout leaves out, the pair is that group's own (its
        # files would reach this group's review and change explanations otherwise).
        self.assertEqual(self.warnings(hidden=True), [])

    def test_first_run_lists_the_alarms_beside_the_first_review(self):
        self.commit({f".BRIDGE/inbox/{HELLO}": LETTER.encode()})
        self.assertEqual(self.warnings(previous={}), [changes.FIRST_BRIDGE, ".BRIDGE"])
        self.assertEqual(self.warnings(scope="repo", previous={}), [changes.FIRST_RUN, ".BRIDGE"])

    def test_an_alarm_holds_back_a_template_upgrade(self):
        root = Path(__file__).resolve().parents[1]
        published = {".bridge/PROTOCOL.md": (root / "tests/fixtures/protocol-1.0.md").read_bytes(),
                     ".bridge/TEMPLATE.md": (root / "bridge-template/TEMPLATE.md").read_bytes()}
        self.commit(dict(published, **{f".BRIDGE/inbox/{HELLO}": LETTER.encode()}))
        self.reader.fetch("main")
        self.base = self.reader.pin("main")
        self.commit({".bridge/PROTOCOL.md": (root / "bridge-template/PROTOCOL.md").read_bytes()})
        accepted = []
        unchecked = dict(self.previous(), scan_inputs={})   # scanned by a version that did not check names
        self.assertEqual(self.warnings(hidden=True, previous=unchecked, accepted=accepted),
                         [".bridge/PROTOCOL.md", ".BRIDGE"])
        self.assertEqual(accepted, [])
        # Positive control: once the name is confirmed, a published upgrade alone passes without review.
        self.assertEqual(self.warnings(hidden=True, accepted=accepted), [])
        self.assertTrue(accepted)

    # Who reviews the repository: a default group whose checkout leaves the other groups out, one whose checkout has
    # them, an older entry of the whole repository, another group.
    REVIEWERS = {"default": dict(hidden=True), "default, all checked out": dict(), "repository": dict(scope="repo"),
                 "chat": dict(subgroup="chat")}
    LATEST = f"{PUBLISHED[-1]['major']}.{PUBLISHED[-1]['minor']}"

    def first_templates(self, *roots):
        """These groups have the first published templates, reviewed."""
        first = (Path(__file__).with_name("fixtures") / "protocol-1.0.md").read_bytes()
        for root in roots:
            self.commit({f"{root}/PROTOCOL.md": first, f"{root}/TEMPLATE.md": upgrade_template()["TEMPLATE.md"]})
        self.reader.fetch("main")
        self.base = self.reader.pin("main")

    def upgrade(self, root):
        """What Dot Bridge pushes when it upgrades one group: a commit of its own."""
        return self.commit({f"{root}/PROTOCOL.md": upgrade_template()["PROTOCOL.md"]})

    def review_all(self):
        """{reviewer: (what warns, the version the reviewer's own group is said to be upgraded to)}"""
        found = {}
        for who, options in self.REVIEWERS.items():
            accepted = []
            found[who] = (sorted(self.warnings(accepted=accepted, **options)), accepted)
        return found

    def test_groups_upgraded_together_warn_no_member(self):
        """T45: a published upgrade of several groups of the repository is taken in by each of them."""
        self.first_templates(".bridge", CHAT, SIDE)
        for root in (".bridge", CHAT, SIDE):
            self.upgrade(root)
        self.assertEqual(self.review_all(), dict.fromkeys(self.REVIEWERS, ([], [self.LATEST])))
        # Control: one of them gets a protocol that was never published. Each reviews what is its own to review.
        self.commit({f"{SIDE}/PROTOCOL.md": b"our own rules"})
        protocols = [f"{root}/PROTOCOL.md" for root in (".bridge", CHAT, SIDE)]
        self.assertEqual(self.review_all(), {
            "default": (protocols[:1], []), "default, all checked out": (protocols, []),
            "repository": (protocols, []), "chat": (protocols[1:2], [])})

    def test_an_upgrade_of_another_group_is_not_said_to_be_this_groups(self):
        self.first_templates(".bridge", CHAT, SIDE)
        self.upgrade(SIDE)
        self.assertEqual(self.review_all(), dict.fromkeys(self.REVIEWERS, ([], [])))
        self.upgrade(CHAT)   # control: chat's own
        self.assertEqual(self.review_all(), dict(dict.fromkeys(self.REVIEWERS, ([], [])), chat=([], [self.LATEST])))

    def test_only_a_published_upgrade_of_real_groups_passes(self):
        """Beside an upgrade of the default group and chat, in the same range: each of these is reviewed as before."""
        new = upgrade_template()["PROTOCOL.md"]
        ghost = bridgeroot.GROUPS + "/ghost/PROTOCOL.md"
        cases = {"outside the groups": [{"README.md": b"changed"}],
                 "outside, taken back": [{"README.md": b"changed"}, {"README.md": b"readme"}],
                 "in no group": [{bridgeroot.GROUPS + "/PROTOCOL.md": new}],
                 "a folder that was no group": [{ghost: new, ghost.replace("PROTOCOL", "TEMPLATE"):
                                                 upgrade_template()["TEMPLATE.md"]}],
                 "another file of a group": [{f"{SIDE}/contracts.md": roster("alice", "dave")}],
                 "not a plain file": [{f"{SIDE}/PROTOCOL.md": ("100755", new)}],
                 "not published": [{f"{SIDE}/PROTOCOL.md": new + b"\n"}],
                 "not published, then published": [{f"{SIDE}/PROTOCOL.md": b"our own rules"},
                                                   {f"{SIDE}/PROTOCOL.md": new}],
                 "taken out, then put back": [{f"{SIDE}/PROTOCOL.md": None}, {f"{SIDE}/PROTOCOL.md": new}]}
        self.first_templates(".bridge", CHAT, SIDE)
        start = self.base
        for what, commits in cases.items():
            with self.subTest(what=what):
                self.bare.run("update-ref", "refs/heads/main", start)
                self.upgrade(".bridge")
                self.upgrade(CHAT)
                self.reader.fetch("main")
                self.assertEqual(self.review_all(), dict.fromkeys(self.REVIEWERS, ([], [self.LATEST])))   # control
                for files in commits:
                    self.commit(files)
                changed = {path for files in commits for path in files}
                found = self.review_all()
                # A name right in .bridge/groups/ that is no group warns in every group.
                stray = changed & {bridgeroot.GROUPS + "/PROTOCOL.md"}
                self.assertEqual(found["default"], (sorted({".bridge/PROTOCOL.md"} | stray), []))
                self.assertEqual(found["chat"], (sorted({f"{CHAT}/PROTOCOL.md"} | stray), []))
                both = {".bridge/PROTOCOL.md", f"{CHAT}/PROTOCOL.md"}
                self.assertEqual(found["repository"], (sorted(both | changed), []))
                self.assertEqual(found["default, all checked out"],
                                 (sorted(both | {path for path in changed if path.startswith(".bridge/")}), []))

    def test_a_group_reviewed_without_its_protocol_takes_the_published_one_in(self):
        """The reviewer's own group counts as one of the range even when it had no PROTOCOL.md at the last review."""
        self.first_templates(".bridge", CHAT, SIDE)
        self.commit({f"{CHAT}/PROTOCOL.md": None, f"{CHAT}/TEMPLATE.md": None})
        self.reader.fetch("main")
        self.base = self.reader.pin("main")
        self.assertNotIn(CHAT, bridgeroot.group_roots(self.reader, self.base))
        self.commit({f"{CHAT}/{name}": upgrade_template()[name] for name in bridgeroot.MINOR_FILES})
        files = [f"{CHAT}/PROTOCOL.md", f"{CHAT}/TEMPLATE.md"]
        # Control: to the reviewers of the other groups it was no group, and its new files warn.
        self.assertEqual(self.review_all(), {
            "default": ([], []), "default, all checked out": (files, []), "repository": (files, []),
            "chat": ([], [self.LATEST])})

    def test_this_devices_own_upgrade_beside_that_of_another_group(self):
        """The device that upgraded the groups: nothing to review, and nothing said to come from someone else."""
        self.first_templates(".bridge", CHAT)
        own = {self.upgrade(".bridge"): [".bridge/PROTOCOL.md"]}
        self.upgrade(CHAT)
        for options in (dict(hidden=True), dict(), dict(scope="repo")):
            with self.subTest(options=options):
                accepted = []
                self.assertEqual((self.warnings(accepted=accepted, own_commits=own, **options), accepted), ([], []))
        # Control: not noted as its own, the default group's upgrade is another member's.
        self.assertEqual((self.warnings(accepted=accepted), accepted), ([], [self.LATEST]))
        # Control: chat's is not a published one.
        self.commit({f"{CHAT}/PROTOCOL.md": b"our own rules"})
        self.assertEqual(self.warnings(own_commits=own), [f"{CHAT}/PROTOCOL.md"])

    def test_a_confirmed_name_warns_again_only_when_it_changes(self):
        alias = f".BRIDGE/inbox/{HELLO}"
        self.commit({alias: LETTER.encode()})
        self.assertEqual(self.warnings(hidden=True), [".BRIDGE"])
        self.reader.fetch("main")
        self.base = self.reader.pin("main")   # confirmed there
        for files in ({".bridge/inbox/20261202-0900-next.md": LETTER.encode()}, {"src/x.py": b"print('y')\n"}):
            self.commit(files)
            self.assertEqual(self.warnings(hidden=True), [])
            self.assertEqual(self.warnings(), [])
        self.assertEqual(self.warnings(scope="repo"), ["src/x.py"])
        # A record that does not say the names at that commit were checked, or checked with the other groups'
        # folders reviewed differently: they all warn, also with no new commit.
        for checked in ({}, dict(scan_inputs={}), dict(scan_inputs=dict(subgroups_hidden=False))):
            with self.subTest(checked=checked):
                previous = {k: v for k, v in self.previous().items() if k != "scan_inputs"} | checked
                self.assertEqual(self.warnings(hidden=True, previous=previous), [".BRIDGE"])
        tip = self.reader.pin("main")
        at_tip = dict(self.previous(True), last_sha=tip, checked_sha=tip, approved_sha=tip)
        self.assertEqual(self.warnings(hidden=True, previous=dict(at_tip, scan_inputs={})), [".BRIDGE"])
        self.assertEqual(self.warnings(hidden=True, previous=at_tip), [])
        # The commit scanned last is gone: there is nothing to compare the names with.
        self.assertEqual(self.warnings(hidden=True, previous=dict(self.previous(True), last_sha="f" * 40)),
                         [changes.COMPARE_ERROR, ".BRIDGE"])
        # Positive control: its content changes.
        self.commit({alias: LETTER.replace("开会", "改期").encode()})
        self.assertEqual(self.warnings(hidden=True), [".BRIDGE"])

    def test_a_pair_warns_again_for_the_name_that_changed(self):
        upper, lower = ".bridge/inbox/20261205-0900-Plan.md", ".bridge/inbox/20261205-0900-plan.md"
        self.commit({lower: LETTER.encode()})
        self.reader.fetch("main")
        self.base = self.reader.pin("main")
        self.commit({upper: LETTER.encode()})
        self.assertCountEqual(self.warnings(), [upper, lower])   # the letter that was there is part of the pair now
        self.reader.fetch("main")
        self.base = self.reader.pin("main")
        self.commit({lower: LETTER.replace("[ ]", "[x]").encode()})
        self.assertEqual(self.warnings(), [lower])

    def prepared(self, previous, found, lang="zh"):
        store = Store(self.folder / "data")
        details = changes.prepare(self.reader, store, "acme/chat", previous, self.reader.pin("main"), found,
                                  lambda: None, lang, bridge_only=True)
        record = dict(previous, pending_warnings=found, **details)
        return details, {path: changes.file_detail(store, "acme/chat", record, path, lang)
                         for path in changes.warning_paths(record)}

    def test_a_name_that_warns_without_a_change_shows_all_it_holds(self):
        alias, other = f".BRIDGE/inbox/{HELLO}", ".bridge/notes.txt"
        self.commit({alias: LETTER.encode(), other: b"note"})
        self.reader.fetch("main")
        self.base = self.reader.pin("main")
        unchecked = dict(self.previous(), scan_inputs={})
        self.assertEqual(self.warnings(previous=unchecked), [".BRIDGE"])
        for lang, note in (("zh", changes.BY_NAME),
                           ("en", "Reported for its name: this is all it holds, not a change.")):
            details, shown = self.prepared(unchecked, [".BRIDGE", other], lang)
            entry = details["warning_changes"][".BRIDGE"]
            self.assertEqual((entry["status"], entry["explain_status"]), ("A", "pending"))
            self.assertEqual(shown[".BRIDGE"]["diff_note"], note)
            self.assertIn({"kind": "add", "text": "开会吗？"}, shown[".BRIDGE"]["diff"])
            # Positive control: another path that is the same at both ends was reverted.
            self.assertEqual(details["warning_changes"][other]["status"], "reverted")
            self.assertIsNone(shown[other]["diff"])
        # On a first review there is nothing to compare with, and nothing is explained before it is confirmed.
        details, shown = self.prepared({}, [changes.FIRST_BRIDGE, ".BRIDGE", other])
        self.assertTrue(details["first_run"])
        self.assertEqual(list(details["warning_changes"]), [".BRIDGE"])
        self.assertEqual(shown[".BRIDGE"]["explain_status"], "none")
        self.assertIn({"kind": "add", "text": "开会吗？"}, shown[".BRIDGE"]["diff"])
        # A change to it is shown as one, without the note.
        self.commit({alias: LETTER.replace("开会", "改期").encode()})
        self.assertEqual(self.warnings(), [".BRIDGE"])
        details, shown = self.prepared(self.previous(), [".BRIDGE"])
        self.assertEqual(details["warning_changes"][".BRIDGE"]["status"], "M")
        self.assertIsNone(shown[".BRIDGE"]["diff_note"])
        self.assertIn({"kind": "del", "text": "开会吗？"}, shown[".BRIDGE"]["diff"])


class CloneTests(GroupAdminFixture):
    """A default group's own clone: the sparse pattern, its migration (M1) and the review that relies on them."""

    def joined(self, **options):
        self.add(**options)
        entry, = read_json(self.config)["repos"]
        self.path = Path(entry["path"])
        self.patterns = self.path / ".git/info/sparse-checkout"
        self.folder_of_groups = self.path / ".bridge/groups"
        self.cloned_pattern = self.patterns.read_bytes()   # before any scan could migrate it
        self.scan(Mock())
        ack(self.store, KEY, self.tip)
        return entry

    def push_files(self, files):
        for path, data in files.items():
            target = self.writer.repo / path
            if data is None:
                target.unlink()
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        self.writer.run("add", "--all")
        self.writer.run("commit", "-m", "update")
        self.writer.run("push", "origin", "HEAD")
        return self.writer.text("rev-parse", "HEAD")

    def checked_out(self):
        return sorted(p.relative_to(self.folder_of_groups).as_posix()
                      for p in self.folder_of_groups.rglob("*") if p.is_file())

    def record(self):
        return self.store.read()["repos"][KEY]

    def test_new_clone_leaves_other_groups_out(self):
        """T7."""
        entry = self.joined()
        self.assertEqual(self.cloned_pattern, b"/.bridge/\n!/.bridge/groups/\n")
        self.assertEqual(self.patterns.read_bytes(), self.cloned_pattern)
        self.assertTrue(bridgeroot.subgroups_hidden(self.store, KEY, entry))
        sha = self.push_files({path: data for path, data in group_files(CHAT, ("alice", "bob")).items()
                         if "/archive/" not in path})
        self.scan(Mock())
        self.assertEqual((self.record()["pending_warnings"], self.record()["approved_sha"]), ([], sha))
        self.assertFalse(self.folder_of_groups.exists())
        self.assertTrue((self.path / ".bridge/PROTOCOL.md").is_file())
        # With such a folder there after all, whatever the pattern says, it is reviewed.
        self.folder_of_groups.mkdir()
        self.assertFalse(bridgeroot.subgroups_hidden(self.store, KEY, entry))
        self.folder_of_groups.rmdir()
        self.assertTrue(bridgeroot.subgroups_hidden(self.store, KEY, entry))
        # Positive control: without the exclusion the same checkout has the other group's four files.
        self.patterns.write_bytes(b"/.bridge/\n")
        admin._checkout(self.path, sha, force=True)
        self.assertEqual(self.checked_out(), ["chat/PROTOCOL.md", "chat/contracts.md", f"chat/inbox/{HELLO}",
                                              "chat/status/alice.md"])

    def test_migration_adds_the_line_once_and_retries_after_a_failure(self):
        """T9 (M1)."""
        entry = self.joined()
        sha = self.push_files(group_files(CHAT, ("alice", "bob")))
        self.scan(Mock())   # fetches and approves sha
        # A clone from before: the original pattern, the other group checked out.
        self.patterns.write_bytes(b"/.bridge/\n")
        admin._checkout(self.path, sha, force=True)
        self.assertTrue(self.folder_of_groups.is_dir())
        self.assertFalse(bridgeroot.subgroups_hidden(self.store, KEY, entry))
        for _ in range(2):
            admin.hide_subgroups(self.store, KEY, entry)
            self.assertEqual(self.patterns.read_bytes(), bridgeroot.SPARSE)
            self.assertFalse(self.folder_of_groups.exists())
        self.assertTrue(bridgeroot.subgroups_hidden(self.store, KEY, entry))
        self.assertEqual(admin.Git(self.path).text("rev-parse", "HEAD"), sha)
        # If the checkout leaves the folder, reapplying the pattern removes it.
        self.patterns.write_bytes(b"/.bridge/\n")
        admin._checkout(self.path, sha, force=True)
        with patch.object(admin, "_checkout"):
            admin.hide_subgroups(self.store, KEY, entry)
        self.assertFalse(self.folder_of_groups.exists())
        # Positive control: when the folder stays, the original pattern is back, the review keeps checking the
        # folder, a diagnostic is logged (once while the reason is the same), and the next scan tries again.
        self.patterns.write_bytes(b"/.bridge/\n")
        admin._checkout(self.path, sha, force=True)
        with patch.object(self.store, "log") as log:
            for reason in ("busy", "busy", "denied"):
                with patch.object(admin, "_checkout", side_effect=GitError(reason)):
                    admin.hide_subgroups(self.store, KEY, entry)
                self.assertEqual(self.patterns.read_bytes(), b"/.bridge/\n")
        self.assertTrue(self.folder_of_groups.is_dir())
        self.assertFalse(bridgeroot.subgroups_hidden(self.store, KEY, entry))
        self.assertEqual([call.args[0].rpartition("：")[::2] for call in log.call_args_list],
                         [("未能从已审副本移出其他群的文件夹，下次扫描重试", "busy"),
                          ("未能从已审副本移出其他群的文件夹，下次扫描重试", "denied")])
        self.scan(Mock())
        self.assertEqual(self.patterns.read_bytes(), bridgeroot.SPARSE)
        self.assertFalse(self.folder_of_groups.exists())
        self.assertNotIn("subgroups_error", self.record())

    def test_migration_keeps_local_changes_in_a_folder_the_user_chose(self):
        chosen = self.folder / "chosen"
        chosen.mkdir()
        entry = self.joined(clone_dir=str(chosen))
        self.assertEqual(self.path, chosen.resolve())
        self.push_files(group_files(CHAT, ("alice", "bob")))
        self.scan(Mock())
        self.patterns.write_bytes(b"/.bridge/\n")
        sha = self.record()["approved_sha"]
        admin._checkout(self.path, sha, force=False)
        self.assertTrue(self.folder_of_groups.is_dir())
        edited = self.path / ".bridge/PROTOCOL.md"
        edited.write_bytes(b"edited here")
        admin.hide_subgroups(self.store, KEY, entry)
        self.assertFalse(self.folder_of_groups.exists())
        self.assertEqual(self.patterns.read_bytes(), bridgeroot.SPARSE)
        self.assertEqual(edited.read_bytes(), b"edited here")
        # Positive control: a forced checkout, as in the installation's own folder, puts the file back.
        admin._checkout(self.path, sha, force=True)
        self.assertEqual(edited.read_bytes(), b"v1")

    def test_an_acknowledgement_just_before_the_migration_stays_checked_out(self):
        entry = self.joined()
        self.patterns.write_bytes(b"/.bridge/\n")
        sha = self.push_files({".bridge/PROTOCOL.md": b"v2"})
        with patch.object(admin, "hide_subgroups"):
            self.scan(Mock())
        migrate = admin.hide_subgroups

        def acknowledged(*args):
            ack(self.store, KEY, sha)   # after the scan took its copy of the state
            migrate(*args)

        with patch.object(admin, "hide_subgroups", acknowledged):
            self.scan(Mock())
        self.assertEqual(self.patterns.read_bytes(), bridgeroot.SPARSE)
        self.assertEqual((admin.Git(self.path).text("rev-parse", "HEAD"), self.record()["approved_sha"]), (sha, sha))
        self.assertEqual((self.path / ".bridge/PROTOCOL.md").read_bytes(), b"v2")
        self.assertTrue(bridgeroot.subgroups_hidden(self.store, KEY, entry))

    def test_a_confirmed_name_stops_nothing_until_it_changes(self):
        """The scan keeps the names it checked: a name warns once, also one from before scans checked them."""
        self.joined()
        bare, alias = Git(self.origin), ".BRIDGE/inbox/20261202-0900-alias.md"

        def scanned(files=None):
            sha = commit_files(bare, files, self.folder) if files else bare.text("rev-parse", "main")
            self.scan(Mock())
            return sha, self.record()["pending_warnings"], self.record()["approved_sha"] == sha

        def unchecked():
            with self.store.edit() as state:
                state["repos"][KEY]["scan_inputs"].pop("subgroups_hidden")

        sha, pending, _ = scanned({alias: LETTER.encode()})
        self.assertEqual(pending, [".BRIDGE"])
        ack(self.store, KEY, sha)
        self.assertEqual(scanned({"project.txt": b"changed"})[1:], ([], True))
        self.assertEqual(scanned({".bridge/inbox/20261203-0900-next.md": LETTER.encode()})[1:], ([], True))
        # Positive control: its content changes.
        sha, pending, approved = scanned({alias: LETTER.replace("开会", "改期").encode()})
        self.assertEqual((pending, approved), ([".BRIDGE"], False))
        ack(self.store, KEY, sha)
        self.assertEqual(scanned()[1:], ([], True))
        # Scanned last by a version that did not check names: they warn without a new commit, and show what they hold.
        unchecked()
        self.assertEqual(scanned()[1], [".BRIDGE"])
        shown = changes.file_detail(self.store, KEY, self.record(), ".BRIDGE", "zh")
        self.assertEqual(shown["diff_note"], changes.BY_NAME)
        self.assertIn({"kind": "add", "text": "改期吗？"}, shown["diff"])
        ack(self.store, KEY, sha)
        # Such a scan while the user confirms what the version before it listed: the name was not on that list.
        sha, pending, _ = scanned({".bridge/notes.txt": b"note"})
        self.assertEqual(pending, [".bridge/notes.txt"])
        unchecked()
        prepare = changes.prepare

        def acknowledged(*args, **kwargs):
            details = prepare(*args, **kwargs)
            ack(self.store, KEY, sha)
            return details

        with patch.object(changes, "prepare", acknowledged):
            self.assertEqual(scanned()[1], [])
        self.assertEqual(scanned()[1], [".BRIDGE"])
        ack(self.store, KEY, sha)
        self.assertEqual(scanned()[1:], ([], True))

    def test_session_report_leaves_other_groups_out(self):
        entry = self.joined()
        config = read_json(self.config)
        self.push_files(dict(group_files(CHAT, ("alice", "bob")), **{f"{CHAT}/run.sh": b"echo hi\n"}))
        self.assertNotIn("拉取前", session_report(config, entry, self.store))
        # Positive control: a clone that has the folder is told about what is not a letter in it, and this group's
        # own files always are.
        self.patterns.write_bytes(b"/.bridge/\n")
        self.assertIn("拉取前", session_report(config, entry, self.store))
        self.patterns.write_bytes(bridgeroot.SPARSE)
        self.push_files({".bridge/notes.txt": b"note"})
        self.assertIn("其他 1 个", session_report(config, entry, self.store))

    def test_review_skips_other_groups_only_where_the_checkout_leaves_them_out(self):
        """T2 end to end: a clone the migration has not reached, and a user's own worktree."""
        entry = self.joined()
        self.push_files(group_files(CHAT, ("alice", "bob")))
        self.scan(Mock())
        self.assertEqual(self.record()["pending_warnings"], [])
        self.patterns.write_bytes(b"/.bridge/\n")
        with patch.object(admin, "hide_subgroups"):
            sha = self.push_files({f"{CHAT}/run.sh": b"echo hi\n",
                                   f"{CHAT}/inbox/20261202-0900-next.md": LETTER.encode()})
            self.scan(Mock())
        self.assertEqual(self.record()["pending_warnings"], [f"{CHAT}/run.sh"])
        ack(self.store, KEY, sha)
        self.assertTrue((self.folder_of_groups / "chat/run.sh").is_file())
        # Positive control: the scan's migration leaves the folder out again, and the next script is not reviewed.
        self.push_files({f"{CHAT}/run.sh": b"echo changed\n"})
        self.scan(Mock())
        self.assertEqual(self.record()["pending_warnings"], [])
        self.assertFalse(self.folder_of_groups.exists())
        # A user's own worktree, even with the same pattern, or the whole repository, is never taken as leaving the
        # folder out: this installation does not check it out.
        own = self.work.repo / ".git/info/sparse-checkout"
        own.parent.mkdir(exist_ok=True)
        own.write_bytes(bridgeroot.SPARSE)
        self.assertFalse(bridgeroot.subgroups_hidden(self.store, KEY, dict(entry, path=str(self.work.repo))))
        self.assertFalse(bridgeroot.subgroups_hidden(self.store, KEY, dict(entry, scope="repo")))


if __name__ == "__main__":
    unittest.main()
