"""Review names from Git trees, including pairs that cannot coexist in a local checkout."""
from pathlib import Path
from unittest.mock import Mock, patch
import uuid

from swall import backends, changes, scan
from swall.gitio import Git
from swall.state import read_json, write_json
from tests.test_groupadmin import KEY, GroupAdminFixture

LOWER = ".bridge/inbox/20261201-1200-pears.md"
UPPER = LOWER.replace("pears", "Pears")
LETTER = "---\nfrom: alice\nto: bob\ntype: 提问\n---\n开会吗？\n## 已读确认\n- [ ] bob\n"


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


class NameTests(GroupAdminFixture):
    @staticmethod
    def seed_files(root):
        GroupAdminFixture.seed_files(root)
        (root / LOWER).write_bytes(LETTER.encode())

    def setUp(self):
        super().setUp()
        self.add()
        self.cfg = read_json(self.config)
        self.repo, = self.cfg["repos"]
        self.path = Path(self.repo["path"])
        self.remote = Git(self.origin)
        backends.save_selection(self.cfg, self.store.data, "none")

    def record(self):
        return self.store.read()["repos"][KEY]

    def reviewed(self):
        self.scan(Mock())
        scan.ack(self.store, KEY, self.tip)

    def commit(self, files):
        return commit_files(self.remote, files, self.folder)

    def check_copy(self, extra, alarm):
        self.reviewed()
        initial = self.record()
        before = {p: (self.path / p).read_bytes() for p in (LOWER, ".bridge/PROTOCOL.md")}
        other = LETTER.replace("bob", "alice").replace("开会", "改期").encode()
        tip = self.commit({extra: other if extra == UPPER else b"other content"})
        for scope in ("repo", "bridge"):
            with self.subTest(scope=scope):
                self.repo["scope"] = scope
                write_json(self.config, self.cfg)
                with self.store.edit() as state:
                    state["repos"][KEY] = dict(initial)
                self.scan(Mock())
                record = self.record()
                self.assertEqual(record["checked_sha"], tip)
                self.assertIn(alarm, record["pending_warnings"])
                self.assertEqual(record["approved_sha"], self.tip)
                self.assertEqual(Git(self.path).text("rev-parse", "HEAD"), self.tip)
                for p, raw in before.items():
                    self.assertEqual((self.path / p).read_bytes(), raw)
                if extra == UPPER:
                    self.assertIn(UPPER, record["pending_warnings"])
                for lang, word in (("zh", "覆盖"), ("en", "overwrite"), ("ja", "上書き")):
                    shown = changes.file_detail(self.store, KEY, record, alarm, lang)
                    self.assertIn(word, shown["diff_note"])
                    self.assertTrue(shown["diff"])
                    row, = changes.warning_rows(self.store, KEY, record, lang)
                    file = next(f for f in row["files"] if f["path"] == alarm)
                    self.assertIn(word, file["label"])

    def test_protocol_alias(self):
        self.check_copy(".Bridge/PROTOCOL.md", ".Bridge")

    def test_inbox_alias(self):
        self.check_copy(LOWER.replace(".bridge", ".Bridge"), ".Bridge")

    def test_inbox_twins(self):
        self.check_copy(UPPER, LOWER)

    def test_pending_from_older_scan_and_confirmation(self):
        self.reviewed()
        tip = self.commit({".Bridge/PROTOCOL.md": b"other"})
        with self.store.edit() as state:
            record = state["repos"][KEY]
            record.update(last_sha=tip, checked_sha=tip, pending_warnings=[".Bridge"])
            record["scan_inputs"].pop("name_check_version", None)
            record["scan_inputs"]["subgroups_hidden"] = False
        self.scan(Mock())
        self.assertEqual(self.record()["pending_warnings"], [".Bridge"])
        self.assertEqual((self.path / ".bridge/PROTOCOL.md").read_bytes(), b"v1")
        scan.ack(self.store, KEY, tip, paths=[".Bridge"])
        self.commit({LOWER: LETTER.replace("[ ]", "[x]").encode()})
        self.scan(Mock())
        self.assertEqual(self.record()["pending_warnings"], [])
        self.commit({".Bridge/PROTOCOL.md": b"changed"})
        self.scan(Mock())
        self.assertEqual(self.record()["pending_warnings"], [".Bridge"])

    def test_upgrade_checks_previously_unexamined_names_even_at_the_same_commit(self):
        tip = self.commit({".Bridge/PROTOCOL.md": b"other", ".bridge/protocol.md": b"another"})
        for inputs in ({}, {"subgroups_hidden": False}):
            previous = dict(last_sha=tip, checked_sha=tip, approved_sha=tip, pending_warnings=[], scan_inputs=inputs)
            expected = [".bridge/PROTOCOL.md", ".bridge/protocol.md"]
            if not inputs:
                expected.append(".Bridge")  # the earlier partial check already reported top-level aliases
            for scope in ("bridge", "repo"):
                with self.subTest(scope=scope, inputs=inputs):
                    found, _, _ = scan.warnings_since(self.remote, previous, tip, {}, dict(scope=scope), None)
                    self.assertCountEqual(found, expected)

    def test_legacy_ack_cannot_approve_an_unlisted_name(self):
        self.reviewed()
        tip = self.commit({".Bridge/PROTOCOL.md": b"other", ".bridge/note": b"note"})
        Git(self.path).fetch("main")
        with self.store.edit() as state:
            record = state["repos"][KEY]
            record.update(last_sha=tip, checked_sha=tip, pending_warnings=[".bridge/note"])
            record["scan_inputs"].pop("name_check_version", None)
        with self.assertRaises(ValueError):
            scan.ack(self.store, KEY, tip, paths=[".bridge/note"])
        self.scan(Mock())
        self.assertIn(".Bridge", self.record()["pending_warnings"])
        self.assertEqual(self.record()["approved_sha"], self.tip)

    def test_first_review_and_nested_collisions(self):
        pairs = [("PROTOCOL.md", "protocol.md"), ("contracts.md", "CONTRACTS.md"),
                 ("inbox", "Inbox"), ("status/alice.md", "status/Alice.md"),
                 ("archive/Café.md", "archive/café.md"), ("more/sub/file", "more/sub/FILE")]
        files = {".brıdge/a": b"a", ".bri\u200cdge/b": b"b", ".bridge/Inbox/item": b"item"}
        for path in ("protocol.md", "CONTRACTS.md", "status/Alice.md", *pairs[-2], *pairs[-1]):
            files[".bridge/" + path] = b"other"
        tip = self.commit(files)
        self.scan(Mock())
        record = self.record()
        expected = [".brıdge", ".bri\u200cdge", *(".bridge/" + p for pair in pairs for p in pair)]
        self.assertCountEqual(changes.warning_paths(record), expected)
        self.assertTrue(changes.first_run(record))
        self.assertEqual(record["checked_sha"], tip)
        self.assertFalse(record.get("approved_sha"))
        self.assertEqual(changes.file_state(record, ".brıdge")["explain_status"], "none")

    def test_template_upgrade_requires_name_review_on_migration(self):
        root = Path(__file__).resolve().parents[1]
        old = self.commit({".bridge/PROTOCOL.md": (root / "tests/fixtures/protocol-1.0.md").read_bytes(),
                           ".bridge/TEMPLATE.md": (root / "bridge-template/TEMPLATE.md").read_bytes(),
                           ".BRIDGE/note": b"other"})
        tip = self.commit({".bridge/PROTOCOL.md": (root / "bridge-template/PROTOCOL.md").read_bytes()})
        previous = dict(last_sha=old, checked_sha=old, approved_sha=old, pending_warnings=[])
        accepted = []
        warnings, _, _ = scan.warnings_since(self.remote, previous, tip, {}, self.repo, None, accepted=accepted)
        self.assertIn(".BRIDGE", warnings)
        self.assertFalse(accepted)

    def test_normal_mail_and_unknown_folder(self):
        # A full scan should read the root and bridge once each. Reuse that listing for the
        # protocol, roster, inbox and status checks. An absent archive may need one empty listing.
        run = Git.run
        listings = []

        def count(git, *args, **kwargs):
            if args[0] == "ls-tree" and self.tip in args:
                listings.append(args)
            return run(git, *args, **kwargs)

        with patch.object(Git, "run", count):
            self.reviewed()
        self.assertLessEqual(len(listings), 3, listings)
        ticked = LETTER.replace("[ ]", "[x]").encode()
        for files in ({LOWER: ticked}, {LOWER: None, UPPER: ticked},
                      {UPPER: None, UPPER.replace("inbox", "archive"): ticked}):
            tip = self.commit(files)
            self.scan(Mock())
            self.assertEqual(self.record()["pending_warnings"], [])
            self.assertEqual(self.record()["approved_sha"], tip)
        with patch.object(Git, "objects", side_effect=AssertionError("unchanged tree")):
            self.scan(Mock())
        unknown = ".bridge/groups/chat/inbox/20261201-1200-pears.md"
        self.commit({unknown: LETTER.encode()})
        self.scan(Mock())
        self.assertEqual(self.record()["pending_warnings"], [unknown])
