from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from swall.gitio import Git, GitError


class GitTimeoutTests(unittest.TestCase):
    def test_timeout_becomes_git_error_even_with_check_disabled(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        hooks = patch("swall.gitio.HOOKS", root / "hooks")
        hooks.start()
        self.addCleanup(hooks.stop)
        git = Git(root)
        for command, seconds in (("ls-tree", 120), ("fetch", 180), ("push", 180)):
            with self.subTest(command=command), patch("swall.gitio.subprocess.run") as run:
                run.side_effect = subprocess.TimeoutExpired(command, seconds)
                with self.assertRaisesRegex(GitError, f"超时.*{command}.*{seconds}"):
                    git.run(command, check=False)
                self.assertEqual(run.call_args.kwargs["timeout"], seconds)
                if command == "ls-tree":
                    self.assertEqual(run.call_args.kwargs["env"]["GIT_NO_LAZY_FETCH"], "1")


class BatchBlobTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        hooks = patch("swall.gitio.HOOKS", root / "hooks")
        hooks.start()
        self.addCleanup(hooks.stop)
        repo = root / "repo"
        repo.mkdir()
        self.git = Git(repo)
        self.git.run("init", "--bare")

    def blob_oid(self, data):
        return self.git.run("hash-object", "-w", "--stdin", input=data).stdout.decode("ascii").strip()

    def test_reads_exact_binary_and_empty_payloads_once_per_oid(self):
        data = b"\xff\x00\n0123 blob 5\n\n"
        first, empty = self.blob_oid(data), self.blob_oid(b"")
        with patch.object(self.git, "run", wraps=self.git.run) as run:
            self.assertEqual(self.git.blobs([first, empty, first], max_letter_bytes=len(data)),
                             {first: data, empty: b""})
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.args, ("cat-file", "--batch"))
        self.assertEqual(run.call_args.kwargs["input"], f"{first}\n{empty}\n".encode("ascii"))

    def test_validates_all_oids_before_starting_git(self):
        valid = "f" * 40
        with patch.object(self.git, "run") as run:
            self.assertEqual(self.git.blobs([]), {})
            for bad in (valid.upper(), "0" * 39, "0" * 41, "0" * 63, "0" * 65, "g" * 64,
                        valid + "\n", "HEAD", valid.encode(), None):
                with self.subTest(bad=bad), self.assertRaises(GitError):
                    self.git.blobs([valid, bad])
            run.assert_not_called()

    def test_missing_and_non_blob_objects_raise(self):
        tree = self.git.run("mktree", input=b"").stdout.decode("ascii").strip()
        for oid in ("f" * len(tree), tree):
            with self.subTest(oid=oid), self.assertRaises(GitError):
                self.git.blobs([oid])

    def test_per_blob_and_total_output_limits(self):
        empty = self.blob_oid(b"")
        self.assertEqual(self.git.blobs([empty], max_letter_bytes=2**63), {empty: b""})
        over = self.blob_oid(b"x" * 9)
        # This fits the aggregate budget but exceeds the single-blob limit.
        with self.assertRaisesRegex(GitError, "8 字节上限"):
            self.git.blobs([empty, over], max_letter_bytes=8)
        large = self.blob_oid(b"x" * 8192)
        with patch.object(self.git, "run", wraps=self.git.run) as run, self.assertRaisesRegex(GitError, "批量输出超限"):
            self.git.blobs([large], max_letter_bytes=8)
        self.assertLess(run.call_args.kwargs["max_output"], 128)

    def test_sha256_and_invalid_batch_framing(self):
        oid = "f" * 64
        prefix = oid.encode("ascii") + b" blob "
        with patch.object(self.git, "run") as run:
            run.return_value.stdout = prefix + b"1\nx\n"
            self.assertEqual(self.git.blobs([oid]), {oid: b"x"})
            for bad in (prefix + b"2\nx\n", prefix + b"1\nx!", prefix + b"-1\n\n", prefix + b"1\nx\nextra",
                        b"e" * 64 + b" blob 0\n\n", b""):
                run.return_value.stdout = bad
                with self.subTest(response=bad), self.assertRaises(GitError):
                    self.git.blobs([oid])
