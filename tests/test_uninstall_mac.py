import hashlib
import os
from pathlib import Path
import plistlib
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
import uuid


@unittest.skipUnless(sys.platform == "darwin", "macOS LaunchAgent uninstaller")
class MacUninstallTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.root = self.home / "wall's install"
        self.label = "test.safety-wall." + uuid.uuid4().hex
        agents = self.home / "Library/LaunchAgents"
        agents.mkdir(parents=True)
        self.plist = agents / (self.label + ".plist")
        self.record = agents / (".safety-wall-" + self.label + ".record")
        self.loaded = self.home / "loaded"
        self.loaded.touch()
        self.log = self.home / "operations"
        self.log.touch()
        python = self.root / "venv/bin/python"
        python.parent.mkdir(parents=True)
        python.write_text("""#!/bin/bash
case " $* " in
  *' -c pass '*) exit "${PROBE:-0}" ;;
  *' farewell '*) echo "farewell $*" >> "$LOG"; exit "${FAREWELL:-0}" ;;
  *' --remove-api-credentials '*) echo "credentials $*" >> "$LOG"; exit 0 ;;
  *' --unmerge-settings '*) echo "cleanup $*" >> "$LOG"; exit "${CLEANUP:-0}" ;;
  *) exit 99 ;;
esac
""", "utf-8")
        python.chmod(0o755)
        (self.root / "main.py").write_text('add_parser("farewell")', "utf-8")
        (self.root / "install_snapshot.py").write_text("# --unmerge-settings", "utf-8")
        args = [str(python), "-I", str(self.root / "main.py"), "scan"]
        self.plist.write_bytes(plistlib.dumps({"Label": self.label, "ProgramArguments": args}))
        stat = self.root.stat()
        self.retained = agents / f".safety-wall-retained-{stat.st_dev}-{stat.st_ino}"
        identity = f"safety-wall-mac-v1\n{self.label}\n{self.root}\n{stat.st_dev}:{stat.st_ino}\n"
        (self.root / ".safety-wall-install").write_text(identity, "utf-8")
        self.record.write_text(identity + hashlib.sha256(self.plist.read_bytes()).hexdigest() + "\n", "utf-8")

        # Install scripts use an absolute launchctl path. Replace only that executable
        # in private copies; keep plist parsing, ownership, locking and deletion real.
        scripts = self.home / "scripts"
        scripts.mkdir()
        launchctl = scripts / "launchctl"
        launchctl.write_text("""#!/bin/bash
# 卸载也会查同名托盘任务（$LABEL.tray）；这里没装托盘，像真的 launchctl 一样回 113（ENOSERVICE）。
[[ $1 == print && $2 == "gui/$(id -u)/$LABEL.tray" ]] && exit 113
[[ $2 == "gui/$(id -u)/$LABEL" ]] || exit 98
case "$1" in
  print)
    [[ -f "$HOME/loaded" ]] || exit 113
    cat "$HOME/service"
    ;;
  bootout)
    [[ -f "$PLIST" && -f "$HOME/loaded" ]] || exit 97
    echo bootout >> "$LOG"
    rm "$HOME/loaded"
    ;;
  *) exit 99 ;;
esac
""", "utf-8")
        launchctl.chmod(0o755)
        (self.home / "service").write_text(
            f"\tpath = {self.plist}\n\tprogram = {python}\n\targuments = {{\n"
            + "".join(f"\t\t{arg}\n" for arg in args) + "\t}\n", "utf-8")
        for name in ("install_mac.sh", "uninstall_mac.sh"):
            source = Path(__file__).resolve().parents[1] / name
            (scripts / name).write_text(source.read_text("utf-8").replace(
                "/bin/launchctl", shlex.quote(str(launchctl))), "utf-8")
        self.command = ["bash", str(scripts / "uninstall_mac.sh"), "--install-dir", str(self.root),
                        "--label", self.label]

    def uninstall(self, *options, confirm=False, expected=0, **codes):
        import pty
        master, slave = pty.openpty()
        try:
            if confirm:
                os.write(master, os.fsencode(self.root) + b"\n")
            result = subprocess.run(
                self.command + list(options), stdin=slave if confirm else subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=20, text=True,
                env={**os.environ, "HOME": str(self.home), "LOG": str(self.log), "LABEL": self.label,
                     "PLIST": str(self.plist), "PROBE": "0", "FAREWELL": "0", "CLEANUP": "0", **codes})
        finally:
            os.close(master)
            os.close(slave)
        self.assertEqual(result.returncode, expected, result.stdout)
        return result.stdout

    def test_preview_leave_and_stay_preserve_files_and_task(self):
        for mode in ("--leave", "--stay"):
            with self.subTest(mode=mode):
                self.log.write_text("", "utf-8")
                before = [path.read_bytes() for path in (self.plist, self.record)]
                self.uninstall(mode, "--dry-run")
                farewell, cleanup = self.log.read_text().splitlines()
                self.assertIn(f"farewell {mode} --dry-run", farewell)
                self.assertIn("--unmerge-settings", cleanup)
                self.assertIn("--dry-run", cleanup)
                self.assertEqual("--drop-identity" in cleanup, mode == "--leave")
                self.assertEqual(before, [path.read_bytes() for path in (self.plist, self.record)])
                self.assertTrue(self.loaded.exists())

    def test_failed_farewell_preserves_task_and_installation(self):
        self.uninstall("--leave", expected=1, FAREWELL="3")
        farewell, = self.log.read_text().splitlines()
        self.assertIn("farewell --leave", farewell)
        for path in (self.plist, self.record, self.root, self.loaded):
            self.assertTrue(path.exists())

    def test_unavailable_python_blocks_notification_and_warns_on_removal(self):
        for preview in (True, False):
            with self.subTest(preview=preview):
                options = ["--dry-run"] if preview else []
                output = self.uninstall("--stay", *options, expected=1, PROBE="103")
                self.assertIn("Python 无法运行", output)
                self.assertIn("重建 venv", output)
                self.assertIn(".claude/settings.local.json", output)
                self.assertIn("hooks.SessionStart", output)
                self.assertIn(f"{self.root}/main.py session-report", output)
                self.assertNotIn("--no-notify", output)
                self.assertEqual(self.log.read_text(), "")
                self.assertTrue(self.plist.exists())
                self.assertTrue(self.loaded.exists())
        for preview in (True, False):
            with self.subTest(remove=True, preview=preview):
                options = ["--dry-run"] if preview else []
                output = self.uninstall("--no-notify", "--remove-files", *options,
                                        confirm=not preview, PROBE="103")
                self.assertIn("请手动删掉", output)
                self.assertEqual(self.root.exists(), preview)
                self.assertEqual(self.record.exists(), preview)

    def test_private_runtime_removed_but_shared_login_kept(self):
        for item in ("runtime/git-test/bin/git", "runtime/gh-test/bin/gh", "data/gitconfig"):
            path = self.root / item
            path.parent.mkdir(exist_ok=True, parents=True)
            path.touch()
        output = self.uninstall("--no-notify", "--remove-files", confirm=True)
        self.assertIn("保留共享的 gh 登录", output)
        self.assertIn(f"--remove-api-credentials {self.root}", self.log.read_text("utf-8"))
        self.assertFalse(self.root.exists())

    def test_no_notify_without_removal_skips_settings(self):
        self.uninstall("--no-notify")
        self.assertEqual(self.log.read_text().splitlines(), ["bootout"])
        self.assertFalse(self.plist.exists())
        self.assertTrue(self.root.is_dir())
        self.assertFalse(self.record.exists())
        self.assertTrue(self.retained.exists())

    def test_note_cannot_consume_dry_run(self):
        for mode in ("--no-notify", "--stay", "--leave"):
            for options in ([], ["--remove-files"]):
                with self.subTest(mode=mode, options=options):
                    output = self.uninstall(mode, *options, "--note", "--dry-run",
                                            confirm=True, expected=1)
                    self.assertIn("--note", output)
                    self.assertEqual(self.log.read_text(), "")
                    for path in (self.loaded, self.plist, self.record, self.root):
                        self.assertTrue(path.exists())

    def test_valid_note_and_dry_run_preview_in_either_order(self):
        for mode in ("--no-notify", "--stay", "--leave"):
            for options in (["--note", "附言", "--dry-run"], ["--dry-run", "--note", "附言"]):
                with self.subTest(mode=mode, options=options):
                    self.log.write_text("", "utf-8")
                    self.uninstall(mode, "--remove-files", *options, confirm=True)
                    calls = self.log.read_text("utf-8").splitlines()
                    expected = ["cleanup"] if mode == "--no-notify" else ["farewell", "cleanup"]
                    self.assertEqual([call.split()[0] for call in calls], expected)
                    self.assertTrue(all("--dry-run" in call.split() for call in calls))
                    if mode != "--no-notify":
                        self.assertIn("--note 附言", calls[0])
                    for path in (self.loaded, self.plist, self.record, self.root):
                        self.assertTrue(path.exists())

    def check_review_windows(self, remove):
        other = self.home / "other install"
        other.mkdir()
        for folder in (self.root, other):
            (folder / "main.py").write_text("import time\ntime.sleep(120)\n", "utf-8")
        processes = []
        for folder, script in ((self.root, str(self.root / "main.py")), (self.root, "./main.py"),
                               (other, "./main.py")):
            options = ["--stay"] if script == "./main.py" else []
            process = subprocess.Popen([sys.executable, "-I", script, "ui", *options], cwd=folder)
            self.addCleanup(process.wait)
            self.addCleanup(process.kill)
            processes.append(process)

        options = ["--remove-files"] if remove else []
        for preview in (True, False):
            flags = ["--dry-run"] if preview else []
            output = self.uninstall("--no-notify", *options, *flags, confirm=remove and not preview)
            for process in processes[:2]:
                self.assertIn(f"审核窗口 PID {process.pid}\n", output)
                if preview:
                    self.assertIsNone(process.poll())
                else:
                    self.assertIsNotNone(process.poll())
            self.assertNotIn(f"审核窗口 PID {processes[2].pid}\n", output)
            self.assertIsNone(processes[2].poll())
            self.assertEqual(self.root.exists(), preview or not remove)

    def test_review_windows_preview_and_stop_with_files_retained(self):
        self.check_review_windows(False)

    def test_review_windows_preview_and_stop_before_removal(self):
        self.check_review_windows(True)

    def test_partial_removal_reports_residual_path_and_keeps_record(self):
        script = Path(self.command[1])
        original = script.read_text("utf-8")
        for code in (1, 0):
            with self.subTest(code=code):
                victim = self.root / "removable"
                victim.touch()
                partial_rm = f'( /bin/rm {shlex.quote(str(victim))} && exit {code} )'
                script.write_text(original.replace('/bin/rm -rf -- "./${install_dir##*/}"', partial_rm),
                                  "utf-8")
                output = self.uninstall("--no-notify", "--remove-files", confirm=True, expected=1)
                self.assertFalse(victim.exists())
                self.assertIn(f"残留路径「{self.root}」", output)
                self.assertTrue(self.record.exists())
                self.assertTrue(self.root.exists())

    def test_remove_cleanup_failure_keeps_directory_after_removing_plist(self):
        for preview in (True, False):
            with self.subTest(preview=preview):
                self.log.write_text("", "utf-8")
                options = ["--dry-run"] if preview else []
                output = self.uninstall("--stay", "--remove-files", *options, confirm=not preview,
                                        expected=1, CLEANUP="4")
                self.assertIn("Claude 设置清理失败", output)
                log = self.log.read_text().splitlines()
                self.assertEqual([line.split()[0] for line in log],
                                 ["farewell", "cleanup"] if preview else ["farewell", "bootout", "cleanup"])
                self.assertEqual(self.loaded.exists(), preview)
                self.assertEqual(self.plist.exists(), preview)
                self.assertTrue(self.record.exists())
                self.assertTrue(self.root.is_dir())

    def test_retained_record_and_followup_command(self):
        output = self.uninstall("--leave", CLEANUP="4")
        self.assertIn("请手动核对", output)
        self.assertFalse(self.plist.exists())
        self.assertFalse(self.loaded.exists())
        self.assertFalse(self.record.exists())
        self.assertTrue(self.retained.exists())
        self.assertTrue(self.root.is_dir())
        self.assertIn(str(self.retained), output)
        command, = [line for line in output.splitlines() if line.startswith("bash ")]
        args = shlex.split(command)
        self.assertEqual(args, self.command + ["--no-notify", "--remove-files"])
        self.assertIn("--drop-identity", self.log.read_text())
        self.log.write_text("", "utf-8")
        self.uninstall(*args[len(self.command):], confirm=True)
        cleanup, credentials = self.log.read_text().splitlines()
        self.assertIn("--remove-api-credentials", credentials)
        self.assertIn("--unmerge-settings", cleanup)
        self.assertNotIn("--drop-identity", cleanup)
        self.assertFalse(self.root.exists())
        self.assertFalse(self.record.exists())
        self.assertFalse(self.retained.exists())
