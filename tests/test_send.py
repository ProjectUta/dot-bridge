import contextlib
from datetime import datetime
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch
from urllib.parse import quote

from tests.git_fixture import RepositoryFixture
from swall.gitio import Git
from swall.parser import Letter, parse_letter
from swall.scan import scan
from swall.send import (PreviewExpired, _gh, _reply_subject, deliver, letter_topic,
                        make_preview, mention_body, mention_file, push_candidate)
from swall.state import Store
from swall.toolrun import _Tree


INBOX, ARCHIVE = ".bridge/inbox", ".bridge/archive"
NAME = "20261204-1830-讨论 @other#进展.md"
NAMES = {"Alice", "Me", "Bob"}
ROSTER = "## 成员名单\n| 名字 | 平台 |\n| --- | --- |\n| Alice | Mac |\n| Me | Windows |\n| Bob | Mac |\n"
RAW = ("\ufeff---\nfrom: Alice\nto: Me, Bob\ntype: 请求\n---\n"
       "中文正文；mention: 否\n- [ ] Me\n\n## 已读确认\n- [ ] Me  \n- [ ] Bob").replace("\n", "\r\n").encode()
STAMP = datetime(2026, 12, 5, 1, 30)
BODY = "## 一句话摘要\n已经核对完毕。"


class GhTests(unittest.TestCase):
    def test_gh_runs_without_console_window(self):
        with patch("swall.toolrun.resolve_executable", return_value=sys.executable), \
                patch("swall.toolrun._Tree") as tree:
            child = tree.return_value.__enter__.return_value
            child.communicate.return_value = (b"ok", b"")
            child.returncode = 0
            self.assertEqual(_gh(["gh", "api"], timeout=5), b"ok")
        tree.assert_called_once()
        if sys.platform == "win32":
            with patch("swall.toolrun.resolve_executable", return_value=sys.executable), \
                    patch.object(_Tree.__base__, "__init__", side_effect=OSError) as spawn:
                with self.assertRaises(OSError):
                    _gh(["gh", "api"], timeout=5)
            self.assertTrue(spawn.call_args.kwargs["creationflags"] & subprocess.CREATE_NO_WINDOW)


class LeaseTests(unittest.TestCase):
    def test_remote_ref_race_is_rechecked_but_a_denied_push_is_final(self):
        for error in (b" ! [remote rejected] abc -> main (incorrect old value provided)",
                      b"remote: error: cannot lock ref 'refs/heads/main': is at abc but expected def\n"
                      b" ! [remote rejected] abc -> main (failed to update ref)"):
            with self.subTest(error=error), patch.object(Git, "run") as run:
                run.return_value = subprocess.CompletedProcess(["git"], 1, b"", error)
                self.assertFalse(push_candidate(Git(Path(".")), "main", "def", "abc"))
        for error in (b" ! [remote rejected] abc -> main (pre-receive hook declined)",
                      b"remote: permission denied"):
            with self.subTest(error=error), patch.object(Git, "run") as run:
                run.return_value = subprocess.CompletedProcess(["git"], 1, b"", error)
                with self.assertRaises(ValueError):
                    push_candidate(Git(Path(".")), "main", "def", "abc")


class ReplySubjectTests(unittest.TestCase):
    def test_letter_topic(self):
        for subject, expected in [("讨论 @other#进展", "讨论 @other#进展"),
                                  ("回复-回复-进展", "进展"), ("回复-回复-", "回复-回复-")]:
            with self.subTest(subject=subject):
                self.assertEqual(letter_topic(f"20261204-1830-{subject}.md"), expected)

    def test_allowed_characters_truncation_and_empty_subject(self):
        punctuation = "@＠[]()<>`*_#|! 　"
        for subject, expected in [
            (punctuation + "Aa7-讨论", "Aa7-讨论"),
            (punctuation + "信" * 41, "信" * 40),
            (punctuation, "回复"),
            ("回复-回复-回复-cloud-kite-parade路线图", "cloud-kite-parade路线图"),
            ("回复-", "回复"),
        ]:
            with self.subTest(subject=subject):
                self.assertEqual(_reply_subject(f"20261204-1830-{subject}.md"), expected)


class MentionBodyTests(unittest.TestCase):
    def test_comment_contains_only_recipients_notice_and_commit(self):
        sha = "c" * 40
        self.assertEqual(mention_body(sha, ["Me", "Bob"]), f"@Me @Bob 有新信，请在 Dot Bridge 查看。提交 {sha}")


class DeliveryTests(RepositoryFixture):
    clone_names = ("alice", "bob")
    author, email = "Fixture", "fixture@example.invalid"

    @staticmethod
    def seed_files(root):
        source = root / INBOX / NAME
        source.parent.mkdir(parents=True)
        source.write_bytes(RAW)
        (root / ".bridge" / "contracts.md").write_text(ROSTER, encoding="utf-8")

    def setUp(self):
        super().setUp()
        self.repo = {"name": "chat", "path": str(self.folder / "alice"),
                     "me": "Me", "branch": "main", "github": "demo/group"}
        self.config = {"repos": [self.repo], "max_letter_bytes": 65536, "gh_path": "GH_STAND_IN"}
        self.store = Store(self.folder / "data")
        self.git, self.other = self.clones
        self.source = self.git.repo / INBOX / NAME
        self.pinned = self.git.pin("main")
        self.assertEqual(self.git.blob(self.pinned, f"{INBOX}/{NAME}"), RAW)
        self.original = parse_letter(NAME, RAW.decode(), NAMES)
        self.item = {"repo": "demo/group", "filename": NAME, "pinned": self.pinned,
                     "fingerprint": self.original.fingerprint}
        self.calls = []

    def remote_edit(self, data):
        (self.other.repo / INBOX / NAME).write_bytes(data)
        self.other.run("add", "--", f"{INBOX}/{NAME}")
        self.other.run("commit", "-m", "updated by Bob")
        self.other.run("push", "origin", "main")

    def send(self, preview=None):
        return deliver(self.config, self.repo, self.store, self.item, preview, gh_runner=self.calls.append)

    def preview(self, **kwargs):
        return make_preview(self.repo, self.item, BODY, now=STAMP, **kwargs)

    def local_snapshot(self):
        root = self.git.repo
        worktree = {}
        for directory, dirs, files in os.walk(root):
            if Path(directory) == root:
                dirs.remove(".git")
            for name in dirs + files:
                path = Path(directory) / name
                worktree[path.relative_to(root)] = path.read_bytes() if name in files else None
        return (worktree, (root / ".git/index").read_bytes(), (root / ".git/HEAD").read_bytes(),
                self.git.text("rev-parse", "HEAD"), self.git.text("rev-parse", "refs/heads/main"))

    @contextlib.contextmanager
    def before_first_push(self, change):
        run = Git.run
        attempts = []

        def race(git, *args, **kwargs):
            if git.repo == self.git.repo and args[0] == "push":
                attempts.append(args)
                if len(attempts) == 1:
                    change()
            return run(git, *args, **kwargs)

        with patch.object(Git, "run", race):
            yield attempts

    def remote_link(self, path):
        # Git symlink blobs exercise actual tree modes even on Windows without symlink privileges.
        oid = self.other.run("hash-object", "-w", "--stdin", input=b"target.txt").stdout.decode().strip()
        self.other.run("update-index", "--add", "--cacheinfo", "120000", oid, path)
        self.other.run("commit", "-m", "replace with a symlink")
        self.other.run("push", "origin", "main")

    def depart(self, *names, repin=True):
        roster = ROSTER
        for name in names:
            roster = roster.replace(f"| {name} | Mac |", f"| {name} | 已退出（2026-12-07） |")
        (self.other.repo / ".bridge" / "contracts.md").write_text(roster, encoding="utf-8")
        self.other.run("commit", "-am", "depart")
        self.other.run("push", "origin", "main")
        if repin:
            self.git.fetch("main")
            self.item["pinned"] = self.git.pin("main")

    def test_missing_identity_fails_before_contacting_remote(self):
        from swall import identity
        with patch.object(identity, "ensure", return_value=identity.MISSING), \
                patch.object(Git, "fetch", side_effect=AssertionError), self.assertRaisesRegex(ValueError, "安装引导"):
            self.send()

    def test_each_commit_path_checks_identity_before_publication(self):
        from swall import bridgeadmin, farewell, identity, outbox, send
        attempts = {
            "bridge": lambda: bridgeadmin._publish(self.git, self.repo, None, None, self.store.data, ""),
            "read": lambda: outbox._publish_reads(self.config, self.repo, self.store, []),
            "uninstall": lambda: farewell._farewell(self.config, self.repo, self.store, "stay", "", False, None, STAMP),
            "compose": lambda: send._deliver_compose(self.config, self.repo, self.store, ["sample"], "闲聊",
                                                     "", BODY, False, NAME, "0" * 64, task={"to": []}),
        }
        with patch.object(identity, "ensure", return_value=identity.MISSING), \
                patch.object(Git, "check_delivery_refs", side_effect=AssertionError):
            for entry, attempt in attempts.items():
                with self.subTest(entry=entry), self.assertRaisesRegex(ValueError, "安装引导"):
                    attempt()

    def test_departed_recipients_mentions_all_and_archive(self):
        from swall.send import compose_preview
        self.depart("Bob")
        def compose(to, body="进度"):
            return compose_preview(self.config, self.repo, self.store, to, "闲聊", "", body, now=STAMP)
        with self.assertRaisesRegex(ValueError, "Bob 已退出群聊"):
            compose(["Bob"])
        with self.assertRaisesRegex(ValueError, "Bob 已退出群聊"):
            compose(["Alice"], "@bob")
        with self.assertRaisesRegex(ValueError, "Bob 已退出群聊"):
            mention_file(self.config, self.repo, self.store, NAME, gh_runner=self.calls.append)
        self.assertEqual(compose(["所有人"])["to"], ["Alice"])
        self.store.put(self.item)
        self.send()
        tip = self.git.pin("main")
        archived = parse_letter(NAME, self.git.blob(tip, f"{ARCHIVE}/{NAME}").decode(), NAMES)
        self.assertEqual(archived.receipts, {"Me": True, "Bob": False})

    def test_replies_skip_departed_members(self):
        self.depart("Bob")
        preview = self.preview(reply_all=True)
        self.assertEqual(list(parse_letter(preview.filename, preview.text, NAMES).to), ["Alice"])
        self.store.put(self.item)
        self.send(preview)
        sha = self.git.pin("main")
        reply = parse_letter(preview.filename, self.git.blob(sha, f"{INBOX}/{preview.filename}").decode(), NAMES)
        self.assertEqual(list(reply.to), ["Alice"])

    def test_delivery_refuses_recipient_who_left_after_preview(self):
        preview = self.preview(reply_all=True)
        self.assertIn("Bob", parse_letter(preview.filename, preview.text, NAMES).to)
        self.depart("Bob", repin=False)
        head = self.other.text("rev-parse", "HEAD")
        with self.assertRaisesRegex(PreviewExpired, "成员名单"):
            self.send(preview)
        self.other.fetch("main")
        self.assertEqual(self.other.pin("main"), head)
        self.assertEqual(self.calls, [])

    def test_replies_skip_members_who_have_not_joined(self):
        (self.other.repo / ".bridge" / "contracts.md").write_text(ROSTER.replace("| Bob | Mac |", "| Bob | 待填 |"),
                                                                  encoding="utf-8")
        self.other.run("commit", "-am", "Bob has not joined")
        self.other.run("push", "origin", "main")
        self.git.fetch("main")
        self.item["pinned"] = self.git.pin("main")
        preview = self.preview(reply_all=True)
        self.assertEqual(list(parse_letter(preview.filename, preview.text, NAMES).to), ["Alice"])

    def test_reply_only_to_a_departed_sender_is_refused(self):
        self.depart("Alice")
        with self.assertRaisesRegex(ValueError, "已退出"):
            self.preview()
        preview = self.preview(reply_all=True)
        self.assertEqual(list(parse_letter(preview.filename, preview.text, NAMES).to), ["Bob"])

    def test_reply_bytes_recipients_comment_and_idempotence(self):
        self.store.put(self.item)
        preview = self.preview(reply_all=True)
        expected_name = "20261205-0130-回复-讨论other进展.md"
        self.assertEqual(preview.filename, expected_name)
        parsed = parse_letter(preview.filename, preview.text, NAMES)
        self.assertIsInstance(parsed, Letter)
        self.assertEqual(list(parsed.to), ["Alice", "Bob"])
        self.assertEqual(parsed.reply_to, NAME)
        self.assertEqual(parsed.receipts, {"Alice": False, "Bob": False})
        self.send(preview)
        sha = self.git.pin("main")
        self.assertEqual(self.store.pending(), [])
        self.assertEqual(self.git.blob(sha, f"{INBOX}/{NAME}"),
                         RAW.replace(b"- [ ] Me  ", b"- [x] Me  "))
        self.assertEqual(self.git.blob(sha, f"{INBOX}/{expected_name}"), preview.text.encode())
        self.assertEqual(self.git.text("show", "-s", "--format=%s", sha), "回复信件")
        self.assertEqual(self.calls, [["GH_STAND_IN", "api", f"repos/demo/group/commits/{sha}/comments",
                                      "-f", f"body=@Alice @Bob 有新信，请在 Dot Bridge 查看。提交 {sha}"]])
        self.send(preview)
        self.assertIn("已发过", mention_file(self.config, self.repo, self.store, preview.filename,
                                            gh_runner=self.calls.append))
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.git.pin("main"), sha)
        state = self.store.read()
        self.assertEqual(next(iter(state["plans"].values()))["filename"], expected_name)
        self.assertTrue(state["handled"])

    def test_retry_replaces_unpublished_subject_in_legacy_candidate(self):
        from swall.send import _approved, _build

        self.store.put(self.item)
        changes, _ = _approved(self.config, self.repo, self.git, self.pinned, self.item, None, state=None)
        candidate = _build(self.git, self.pinned, changes, f"Mark {NAME} as read", self.store.data)
        with self.store.edit() as state:
            state["plans"][self.store.item_key(self.item)] = dict(base=self.pinned, candidate=candidate, filename=None)
        self.send()
        pushed = self.git.pin("main")
        self.assertNotEqual(pushed, candidate)
        self.assertEqual(self.git.text("show", "-s", "--format=%B", pushed), "标记已读")

    def test_other_read_then_mark_archives_and_preserves_bytes(self):
        changed = RAW.replace(b"- [ ] Bob", b"- [x] Bob")
        self.remote_edit(changed)
        self.send()
        head = self.git.pin("main")
        self.assertNotIn(NAME, self.git.tree(head, INBOX))
        self.assertEqual(self.git.blob(head, f"{ARCHIVE}/{NAME}"),
                         changed.replace(b"- [ ] Me  ", b"- [x] Me  "))
        self.assertEqual(self.git.text("show", "-s", "--format=%s", head), "标记已读")
        self.assertEqual(self.calls, [])
        self.send()
        self.assertEqual(self.git.pin("main"), head)

    def test_stale_preview_and_invalid_body(self):
        for body in ("---\nhello", "foo\n## 已读确认 \nend", " \t\n", "a" * 20001):
            with self.assertRaises(ValueError):
                make_preview(self.repo, self.item, body)
        preview = self.preview()
        self.remote_edit(RAW.replace(b"mention:", b"----:"))
        with self.assertRaisesRegex(PreviewExpired, "重新扫描并核对"):
            self.send(preview)
        self.assertEqual(self.calls, [])

    def check_dirty_review_branch(self, *, reply):
        self.git.run("switch", "-c", "review")
        self.git.run("commit", "--allow-empty", "-m", "private review")
        original = f"{INBOX}/{NAME}"
        self.source.write_bytes(b"staged review note")
        self.git.run("add", "--", original)
        self.source.write_bytes(b"unstaged review note")
        before = self.local_snapshot()
        preview = self.preview(mention=False) if reply else None
        self.send(preview)
        self.assertEqual(self.local_snapshot(), before)

        remote = Git(self.origin)
        tip = remote.text("rev-parse", "refs/heads/main")
        self.assertEqual(remote.text("rev-parse", tip + "^"), self.pinned)
        expected = {original: RAW.replace(b"- [ ] Me  ", b"- [x] Me  ")}
        if preview:
            expected[f"{INBOX}/{preview.filename}"] = preview.text.encode()
        changed = remote.diff_modes(self.pinned, tip)
        self.assertEqual({path: remote.blob(tip, path) for path in changed}, expected)

    def test_send_from_dirty_review_branch(self):
        self.check_dirty_review_branch(reply=True)

    def test_mark_read_from_dirty_review_branch(self):
        self.check_dirty_review_branch(reply=False)

    def test_local_ahead_commits_are_never_pushed(self):
        preview = self.preview(mention=False)
        (self.git.repo / "local-only.txt").write_bytes(b"private")
        self.git.run("add", "local-only.txt")
        self.git.run("commit", "-m", "existing branch history")
        local = self.local_snapshot()
        self.send(preview)
        self.assertEqual(self.git.text("rev-parse", "origin/main^"), self.pinned)
        self.assertNotIn("local-only.txt", self.git.text("ls-tree", "--name-only", "origin/main"))
        self.assertEqual(self.local_snapshot(), local)
        self.assertEqual(self.calls, [])

    def test_missing_local_tracking_ref_is_fetched_before_delivery(self):
        self.git.run("update-ref", "-d", "refs/remotes/origin/main")
        before = self.local_snapshot()
        self.send(self.preview(mention=False))
        self.assertEqual(self.git.text("rev-parse", "origin/main^"), self.pinned)
        self.assertEqual(self.local_snapshot(), before)

    def test_tracking_refspec_cannot_update_the_local_branch(self):
        self.git.run("config", "--replace-all", "remote.origin.fetch", "+refs/heads/*:refs/heads/*")
        local = self.local_snapshot()
        with self.assertRaises(RuntimeError):
            self.send(self.preview())
        self.assertEqual(self.local_snapshot(), local)
        self.assertEqual(Git(self.origin).text("rev-parse", "refs/heads/main"), self.pinned)
        self.assertEqual(self.calls, [])

    def test_collision_requires_new_preview(self):
        preview = self.preview(mention=False)
        (self.other.repo / INBOX / preview.filename).write_bytes(b"another letter")
        self.other.run("add", "--", f"{INBOX}/{preview.filename}")
        self.other.run("commit", "-m", "name taken")
        self.other.run("push", "origin", "main")
        with self.assertRaisesRegex(PreviewExpired, "文件名"):
            self.send(preview)
        replacement = self.preview(mention=False)
        self.assertEqual(replacement.filename, preview.filename[:-3] + "-2.md")
        self.send(replacement)
        self.assertEqual(self.calls, [])

    def test_rebuild_after_racing_push_uses_final_sha_and_explicit_leases(self):
        preview = self.preview()
        # 另一个克隆在发送者完成初次 fetch、即将 push 时发布新的提交。
        (self.other.repo / "notes.txt").write_bytes(b"remote update")
        self.other.run("add", "notes.txt")
        self.other.run("commit", "-m", "race")
        competing_sha = self.other.text("rev-parse", "HEAD")
        with self.before_first_push(lambda: self.other.run("push", "origin", "main")) as attempts:
            self.send(preview)
        final = self.git.pin("main")
        self.assertEqual(len(attempts), 2)
        for args, base in zip(attempts, [self.pinned, competing_sha]):
            candidate = args[-1].split(":")[0]
            self.assertEqual(args, ("push", f"--force-with-lease=refs/heads/main:{base}",
                                    "origin", f"{candidate}:refs/heads/main"))
            self.assertEqual(self.git.text("rev-parse", candidate + "^"), base)
        self.assertEqual(attempts[-1][-1], f"{final}:refs/heads/main")
        self.assertEqual(self.git.text("rev-parse", final + "^"), competing_sha)
        self.assertEqual(self.calls[0][2], f"repos/demo/group/commits/{final}/comments")

    def test_resume_committed_reply_after_push_failure(self):
        preview = self.preview()
        local = self.local_snapshot()
        run = Git.run

        def offline(git, *args, **kwargs):
            if args[0] == "push":
                return subprocess.CompletedProcess(args, 1, b"", b"offline")
            return run(git, *args, **kwargs)

        with patch.object(Git, "run", offline), self.assertRaises(RuntimeError):
            self.send(preview)
        self.assertEqual(self.local_snapshot(), local)
        candidate = next(iter(self.store.read()["plans"].values()))["candidate"]
        self.assertEqual(self.git.text("rev-parse", candidate + "^"), self.pinned)
        self.assertEqual(self.calls, [])
        with self.assertRaisesRegex(PreviewExpired, "恢复"):
            self.send(self.preview(reply_all=True))
        restored = make_preview(self.repo, self.item, "已丢失的临时编辑", True, False, store=self.store)
        self.assertEqual((restored.filename, restored.text), (preview.filename, preview.text))
        self.assertEqual(restored.restored_inputs, (BODY, False, True))
        same = make_preview(self.repo, self.item, BODY, False, True, store=self.store)
        self.assertEqual(same.restored_inputs, (BODY, False, True))
        with self.store.edit() as state:
            for plan in state["plans"].values():
                plan.pop("body_length")
        legacy = make_preview(self.repo, self.item, BODY, False, True, store=self.store)
        self.assertEqual(legacy.restored_inputs, same.restored_inputs)
        self.send(restored)
        self.assertEqual(self.git.pin("main"), candidate)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.local_snapshot(), local)

    def test_racing_body_change_is_not_pushed(self):
        preview = self.preview()
        edited = RAW.replace("中文正文".encode(), "远端修改".encode())
        with self.before_first_push(lambda: self.remote_edit(edited)) as attempts:
            with self.assertRaises(PreviewExpired):
                self.send(preview)
        self.assertEqual(len(attempts), 1)
        sha = self.git.pin("main")
        self.assertEqual(self.git.blob(sha, f"{INBOX}/{NAME}"), edited)
        self.assertNotIn(preview.filename, self.git.tree(sha, INBOX))
        self.assertEqual(self.calls, [])

    def test_own_receipt_already_checked_during_race_stops_reply(self):
        preview = self.preview()
        edited = RAW.replace(b"- [ ] Me  ", b"- [x] Me  ")
        with self.before_first_push(lambda: self.remote_edit(edited)) as attempts:
            with self.assertRaises(ValueError):
                self.send(preview)
        self.assertEqual(len(attempts), 1)
        sha = self.git.pin("main")
        self.assertEqual(self.git.blob(sha, f"{INBOX}/{NAME}"), edited)
        self.assertNotIn(preview.filename, self.git.tree(sha, INBOX))
        self.assertEqual(self.calls, [])

    def test_racing_reply_filename_collision_stops_and_preserves_queue(self):
        preview = self.preview()
        self.store.put(self.item)

        def collision():
            (self.other.repo / INBOX / preview.filename).write_bytes(b"other content")
            self.other.run("add", "--", f"{INBOX}/{preview.filename}")
            self.other.run("commit", "-m", "other content")
            self.other.run("push", "origin", "main")

        local = self.local_snapshot()
        with self.before_first_push(collision) as attempts:
            with self.assertRaises(PreviewExpired):
                self.send(preview)
        self.assertEqual(len(attempts), 1)
        self.assertEqual(self.git.blob(self.git.pin("main"), f"{INBOX}/{preview.filename}"), b"other content")
        self.assertEqual(self.local_snapshot(), local)
        self.assertEqual(self.store.pending(), [self.item])
        self.assertEqual(self.calls, [])
        fresh = make_preview(self.repo, self.item, BODY, now=STAMP, store=self.store)
        self.assertEqual(fresh.filename, preview.filename[:-3] + "-2.md")
        self.send(fresh)
        self.assertEqual(self.git.blob(self.git.pin("main"), f"{INBOX}/{fresh.filename}"), fresh.text.encode())

    def check_unrelated_remote_changes(self, reply):
        (self.git.repo / ".git/info/exclude").write_bytes(b"/.claude/\n/ignored.txt\n")
        (self.git.repo / ".claude").mkdir()
        (self.git.repo / ".claude/settings.local.json").write_bytes(b'{"local":true}')
        if reply:
            (self.git.repo / ".claude/settings.json").write_bytes(b'{"trusted":true}')
        (self.git.repo / "ignored.txt").write_bytes(b"local ignored file")
        (self.other.repo / ".claude").mkdir()
        (self.other.repo / ".claude/settings.json").write_bytes(b'{"remote":true}')
        (self.other.repo / "ignored.txt").write_bytes(b"remote tracked file")
        self.other.run("add", "-f", ".claude/settings.json", "ignored.txt")
        self.other.run("commit", "-m", "remote files")
        self.other.run("push", "origin", "main")
        local = self.local_snapshot()
        self.send(self.preview(mention=False) if reply else None)
        sha = self.git.pin("main")
        self.assertEqual(self.git.text("rev-parse", sha + "^"), self.other.text("rev-parse", "HEAD"))
        self.assertEqual(self.git.blob(sha, "ignored.txt"), b"remote tracked file")
        self.assertEqual(self.git.blob(sha, ".claude/settings.json"), b'{"remote":true}')
        self.assertEqual(self.local_snapshot(), local)

    def test_send_never_checks_out_remote_settings_or_overwrites_ignored_files(self):
        self.check_unrelated_remote_changes(reply=True)

    def test_mark_never_checks_out_remote_settings_or_overwrites_ignored_files(self):
        self.check_unrelated_remote_changes(reply=False)

    def test_verify_candidate_rejects_unapproved_path_mode_or_bytes(self):
        preview = self.preview()
        local = self.local_snapshot()
        run = Git.run
        # Corrupt the *candidate* index just before write-tree, after approved bytes were staged.
        for error in ("path", "mode", "bytes"):
            with self.subTest(error=error):
                injected = []

                def corrupt(git, *args, **kwargs):
                    if args[0] == "write-tree" and git.repo == self.git.repo:
                        path = "unexpected.txt" if error == "path" else f"{INBOX}/{preview.filename}"
                        mode = "100755" if error == "mode" else "100644"
                        contents = b"different" if error == "bytes" else preview.text.encode()
                        blob = run(git, "hash-object", "-w", "--stdin", input=contents).stdout.decode().strip()
                        run(git, "update-index", "--add", "--cacheinfo", mode, blob, path, **kwargs)
                        injected.append(error)
                    self.assertNotEqual(args[0], "push", "unverified commit reached push")
                    return run(git, *args, **kwargs)

                with patch.object(Git, "run", corrupt), self.assertRaises((ValueError, RuntimeError)):
                    self.send(preview)
                self.assertEqual(injected, [error])
                self.assertEqual(self.local_snapshot(), local)
                self.assertEqual(self.git.pin("main"), self.pinned)
        self.assertEqual(self.calls, [])

    def test_concurrent_last_reader_makes_retry_archive_exact_receipts(self):
        changed = RAW.replace(b"[ ] Bob", b"[x] Bob")
        local = self.local_snapshot()
        with self.before_first_push(lambda: self.remote_edit(changed)) as attempts:
            self.send()
        self.assertEqual(len(attempts), 2)
        sha = self.git.pin("main")
        self.assertEqual(self.git.text("rev-parse", sha + "^"), self.other.text("rev-parse", "HEAD"))
        self.assertNotIn(NAME, self.git.tree(sha, INBOX))
        self.assertEqual(self.git.blob(sha, f"{ARCHIVE}/{NAME}"), changed.replace(b"[ ] Me  ", b"[x] Me  "))
        self.assertEqual(self.local_snapshot(), local)

    def test_last_reader_preserves_occupied_archive_target(self):
        preview = self.preview()

        def collision():
            (self.other.repo / ARCHIVE).mkdir()
            (self.other.repo / ARCHIVE / NAME).write_bytes(b"older archived file")
            self.other.run("add", "--", f"{ARCHIVE}/{NAME}")
            self.remote_edit(RAW.replace(b"[ ] Bob", b"[x] Bob"))

        with self.before_first_push(collision) as attempts:
            with self.assertRaises(ValueError):
                self.send(preview)
        self.assertEqual(len(attempts), 1)
        sha = self.git.pin("main")
        self.assertEqual(self.git.blob(sha, f"{ARCHIVE}/{NAME}"), b"older archived file")
        self.assertNotIn(preview.filename, self.git.tree(sha, INBOX))
        self.assertEqual(self.calls, [])

    def test_racing_symlink_in_place_of_source_stops(self):
        src = f"{INBOX}/{NAME}"
        with self.before_first_push(lambda: self.remote_link(src)) as attempts:
            with self.assertRaises(ValueError):
                self.send()
        self.assertEqual(len(attempts), 1)
        self.assertEqual(self.git.objects(self.git.pin("main"), INBOX)[NAME][0], b"120000")
        self.assertEqual(self.source.read_bytes(), RAW)

    def test_racing_symlink_in_place_of_archive_directory_stops(self):
        def replace_archive():
            self.remote_edit(RAW.replace(b"[ ] Bob", b"[x] Bob"))
            self.remote_link(ARCHIVE)

        with self.before_first_push(replace_archive) as attempts:
            with self.assertRaises((ValueError, RuntimeError)):
                self.send()
        self.assertEqual(len(attempts), 1)
        sha = self.git.pin("main")
        self.assertEqual(self.git.objects(sha, ".bridge")["archive"][0], b"120000")
        self.assertEqual(self.git.blob(sha, f"{INBOX}/{NAME}"), RAW.replace(b"[ ] Bob", b"[x] Bob"))

    def test_remote_rewind_during_push_is_not_overwritten(self):
        self.other.run("commit", "--allow-empty", "-m", "advance")
        self.other.run("push", "origin", "main")
        bare = Git(self.origin)
        with self.before_first_push(lambda: bare.run("update-ref", "refs/heads/main", self.pinned)) as attempts:
            with self.assertRaises((ValueError, RuntimeError)):
                self.send(self.preview())
        self.assertEqual(len(attempts), 1)
        self.assertEqual(bare.text("rev-parse", "refs/heads/main"), self.pinned)
        self.assertEqual(self.calls, [])

    def test_deleted_remote_branch_is_not_recreated(self):
        bare = Git(self.origin)
        with self.before_first_push(lambda: bare.run("update-ref", "-d", "refs/heads/main")) as attempts:
            with self.assertRaises((ValueError, RuntimeError)):
                self.send(self.preview())
        self.assertEqual(len(attempts), 1)
        self.assertEqual(bare.run("show-ref", "--verify", "--quiet", "refs/heads/main", check=False).returncode, 1)
        self.assertEqual(self.calls, [])

    def check_lost_push_response(self, interrupted):
        preview = self.preview()
        run = Git.run
        pushed = []
        local = self.local_snapshot()

        def lost(git, *args, **kwargs):
            if git.repo != self.git.repo or args[0] != "push":
                return run(git, *args, **kwargs)
            self.assertFalse(pushed, "must reconcile the stored commit before any further push")
            candidate = next(iter(self.store.read()["plans"].values()))["candidate"]
            self.assertEqual(args[-1], f"{candidate}:refs/heads/main")
            self.assertEqual(run(git, *args, **kwargs).returncode, 0)
            pushed.append(candidate)
            # The accepted candidate is now an ancestor, rather than the current tip.
            self.other.fetch("main")
            self.other.run("merge", "--ff-only", "origin/main")
            self.other.run("commit", "--allow-empty", "-m", "later activity")
            self.other.run("push", "origin", "main")
            if interrupted:
                raise KeyboardInterrupt
            return subprocess.CompletedProcess(args, 1, b"", b"lost response")

        with patch.object(Git, "run", lost):
            if interrupted:
                with self.assertRaises(KeyboardInterrupt):
                    self.send(preview)
                self.assertEqual(self.calls, [])
            self.send(preview)
            self.send(preview)
        self.assertEqual(self.local_snapshot(), local)
        self.assertEqual(len(pushed), 1)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0][2], f"repos/demo/group/commits/{pushed[0]}/comments")
        sha = self.git.pin("main")
        self.assertEqual(self.git.text("rev-parse", sha + "^"), pushed[0])
        self.assertEqual(self.git.text("rev-list", "--count", sha), "3")
        self.assertEqual(self.git.blob(sha, f"{INBOX}/{preview.filename}"), preview.text.encode())

    def test_lost_push_response_reconciles_candidate_without_duplicate_reply_or_comment(self):
        self.check_lost_push_response(interrupted=False)

    def test_interrupted_push_recovers_persisted_candidate_on_restart(self):
        self.check_lost_push_response(interrupted=True)

    def test_scan_recovers_interrupted_mention_even_after_requeue(self):
        def rescan(runner):
            self.assertEqual(scan(self.config, self.store, launch=lambda focus: None, gh_runner=runner), [])

        self.config["max_analyses_per_scan"] = 0
        # 本用例只看 @ 补发；把成员/公告查询记为本时段已完成（仓库是否公开也已知），免得它的联网混进调用记录。
        from swall.groups import group_key
        from swall.invites import query_slot
        from swall.repoinfo import remember_repo
        with self.store.edit() as state:
            state.setdefault("query_dates", {})[group_key(self.config["repos"][0])] = query_slot()
            remember_repo(state, group_key(self.config["repos"][0]), {"private": True})
        self.store.put(self.item)
        preview = self.preview()
        def interrupt():
            raise KeyboardInterrupt

        with self.before_first_push(interrupt), self.assertRaises(KeyboardInterrupt):
            self.send(preview)
        rescan(self.calls.append)
        self.assertEqual(self.calls, [])
        with patch("swall.send._post", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.send(preview)
        sha = self.git.pin("main")
        key = self.store.key("demo/group", preview.filename, sha)
        self.assertNotIn(key, self.store.read()["mentions"])

        def offline(argv):
            self.assertEqual(argv[2], f"repos/demo/group/commits/{sha}/comments")
            raise OSError("offline")

        rescan(offline)
        self.assertEqual(self.store.pending(), [])
        self.assertEqual(self.store.read()["handled"][self.store.item_key(self.item)], "read_elsewhere")
        self.assertEqual(self.store.read()["mentions"][key], "pending")
        self.other.fetch("main")
        self.other.run("merge", "--ff-only", "origin/main")
        self.remote_edit(RAW)

        def recovered(argv):
            self.calls.append(argv)
            return b"[]" if "--paginate" in argv else b"{}"

        rescan(recovered)
        rescan(recovered)
        self.assertEqual([c[3] for c in self.calls], ["--paginate", "-f"])
        self.assertEqual(self.store.read()["mentions"][key], "sent")
        self.assertEqual([i["filename"] for i in self.store.pending()], [NAME])
        self.assertNotIn(self.store.item_key(self.item), self.store.read()["plans"])
        log = next((self.store.data / "logs").glob("*.log")).read_text("utf-8")
        self.assertIn("重试 @ 提醒：失败", log)
        self.assertIn("重试 @ 提醒：已向收件人发送 @", log)

    def test_gh_lost_response_reconciles_without_second_comment(self):
        preview = self.preview()
        saved = []

        def lost_response(argv):
            saved.append(argv[-1].removeprefix("body="))
            raise OSError("lost response")

        message = deliver(self.config, self.repo, self.store, self.item, preview, gh_runner=lost_response)
        self.assertIn("@ 提醒失败", message)
        self.assertIn(preview.filename, self.git.tree(self.git.pin("main"), INBOX))

        def existing_comments(argv):
            self.assertEqual(argv[-2:], ["--paginate", "--slurp"])
            return json.dumps([[{"body": saved[0]}]])

        self.assertIn("已发过", mention_file(self.config, self.repo, self.store, preview.filename,
                                            gh_runner=existing_comments))
        self.assertEqual(len(saved), 1)

    def test_mention_cli_uses_remote_blob_and_adding_commit(self):
        from main import main
        self.remote_edit(RAW.replace("中文正文".encode(), "修改后的正文".encode()))
        self.git.fetch("main")
        self.assertNotEqual(self.git.pin("main"), self.pinned)
        self.source.write_bytes(b"invalid uncommitted local contents")
        args = ["mention", str(self.source), "--repo", "demo/group"]
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            self.assertEqual(main(args, config=self.config, store=self.store, gh_runner=self.calls.append), 0)
            with patch.object(self.store, "edit", side_effect=AssertionError("已发提醒不应改写状态")):
                self.assertEqual(main(args, config=self.config, store=self.store, gh_runner=self.calls.append), 0)
        self.assertIn("已发过", stream.getvalue())
        self.assertEqual(self.calls, [["GH_STAND_IN", "api", f"repos/demo/group/commits/{self.pinned}/comments",
                                      "-f", f"body=@Me @Bob 有新信，请在 Dot Bridge 查看。提交 {self.pinned}"]])
        self.remote_edit(RAW.replace(b"type:", "mention: 否\r\ntype:".encode()))
        self.git.fetch("main")
        with contextlib.redirect_stdout(stream):
            self.assertEqual(main(args, config=self.config, store=self.store, gh_runner=self.calls.append), 0)
        self.assertIn("mention: 否，不发 @", stream.getvalue())
        self.remote_edit(RAW.replace(b"type:", b"unrecognized:"))
        self.git.fetch("main")
        with contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
            self.assertNotEqual(main(args, config=self.config, store=self.store, gh_runner=self.calls.append), 0)
        self.assertEqual(len(self.calls), 1)

    def test_mention_falls_back_when_original_blob_exceeds_limit(self):
        smaller = RAW.replace("中文正文；mention: 否".encode(), b"ok")
        self.remote_edit(smaller)
        self.git.fetch("main")
        self.config["max_letter_bytes"] = len(smaller)
        mention_file(self.config, self.repo, self.store, NAME, gh_runner=self.calls.append)
        self.assertEqual(self.calls, [["GH_STAND_IN", "api", f"repos/demo/group/commits/{self.pinned}/comments",
                                      "-f", f"body=@Me @Bob 有新信，请在 Dot Bridge 查看。提交 {self.pinned}"]])

    def test_pending_mention_accepts_old_comment(self):
        key = self.store.key("demo/group", NAME, self.pinned)
        with self.store.edit() as state:
            state["mentions"][key] = "pending"

        def existing_comments(argv):
            self.assertEqual(argv[-2:], ["--paginate", "--slurp"])
            link = f"https://github.com/demo/group/blob/main/{INBOX}/{quote(NAME)}"
            return json.dumps([[{"body": f"@Me @Bob 你有一封新信\n{link}"}]])

        self.assertIn("已发过", mention_file(self.config, self.repo, self.store, NAME,
                                            gh_runner=existing_comments))
        self.assertEqual(self.store.read()["mentions"][key], "sent")

    def test_pending_mention_avoids_reposting_after_upgrade(self):
        key = self.store.key("demo/group", NAME, self.pinned)
        with self.store.edit() as state:
            state["mentions"][key] = "pending"

        def comments(argv):
            self.assertEqual(argv[-2:], ["--paginate", "--slurp"])
            return json.dumps([[{"body": f"@Me @Bob 有新信，请在 Sage 查看。提交 {self.pinned}"}]])

        self.assertIn("已发过", mention_file(self.config, self.repo, self.store, NAME, gh_runner=comments))

    def test_pending_mention_rejects_malformed_comments_before_post(self):
        key = self.store.key("demo/group", NAME, self.pinned)
        with self.store.edit() as state:
            state["mentions"][key] = "pending"
        for pages in ({}, [None], [[{}]], [[{"body": 3}]], [[None]]):
            with self.subTest(pages=pages):
                def malformed(argv):
                    self.assertEqual(argv[-2:], ["--paginate", "--slurp"])
                    return json.dumps(pages)
                with self.assertRaises(ValueError):
                    mention_file(self.config, self.repo, self.store, NAME, gh_runner=malformed)
        self.assertEqual(self.store.read()["mentions"][key], "pending")
