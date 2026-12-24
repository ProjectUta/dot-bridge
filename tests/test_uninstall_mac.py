import hashlib
import os
from pathlib import Path
import plistlib
import shlex
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import re
import unittest
import uuid


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which("bash"), "requires Bash")
class MacScriptLanguageTests(unittest.TestCase):
    """Which language the Mac scripts speak, checked where they stop before changing anything (Git Bash too)."""

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.wall = self.tmp / "home/wall"
        (self.wall / "data").mkdir(parents=True)
        self.settings = self.wall / "data/settings.json"
        for name in ("install_mac.sh", "uninstall_mac.sh"):
            shutil.copy(ROOT / name, self.wall)

    def run_script(self, *args, lang, saved=None):
        if saved is None:
            self.settings.unlink(missing_ok=True)
        else:
            self.settings.write_bytes(saved.encode("utf-8"))
        # HOME and the scripts by their physical POSIX paths (Git Bash's differ from Windows'); @WALL@ is the copy's folder.
        command = 'export HOME="$(pwd -P)/home"; script=$1; shift; exec bash "$HOME/wall/$script" "${@//@WALL@/$HOME/wall}"'
        result = subprocess.run(["bash", "-c", command, "bash", *args], cwd=self.tmp, stdin=subprocess.DEVNULL,
                                env=dict(os.environ, DOTBRIDGE_LANG=lang), capture_output=True, encoding="utf-8",
                                timeout=120)   # 30 were not enough with every processor taken
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        return result.stderr

    def test_uninstall_speaks_the_saved_language_then_the_given_one(self):
        # The language the app shows (data/settings.json), then --language (given on the command line), then
        # DOTBRIDGE_LANG and the system's; anything else is English. Stops: neither --leave nor --no-notify.
        stop = {"zh": "非交互卸载请指定", "en": "Without a prompt, specify", "ja": "対話なしでアンインストール"}
        for saved, language, lang, chosen in (('{"language": "ja"}', "en", "zh", "ja"),
                                              ('\ufeff{"language": "en"}', "ja", "zh", "en"),
                                              ('{"language": "zh"}', None, "ja", "zh"),
                                              ('{"language": "fr"}', "ja", "en", "ja"),
                                              ('{"language": ["ja"]}', "zh_CN", "en", "zh"),
                                              ("{", "JA", "zh", "ja"),
                                              (None, None, "ja", "ja"),
                                              (None, "fr", "zh", "en"),
                                              (None, None, "fr_FR.UTF-8", "en")):
            with self.subTest(saved=saved, language=language, lang=lang):
                options = ["--language", language] if language else []
                output = self.run_script("uninstall_mac.sh", "--install-dir", "@WALL@", *options, lang=lang, saved=saved)
                self.assertIn(stop[chosen], output)

    def test_uninstall_options_and_help_in_each_language(self):
        cjk = "[\u3000-\u30ff\u3400-\u9fff\uff00-\uffef]"
        for lang, unknown in (("zh", "未知参数 --bogus"), ("en", "Unknown argument --bogus"), ("ja", "不明な引数 --bogus")):
            with self.subTest(lang=lang):
                self.assertIn(unknown, self.run_script("uninstall_mac.sh", "--bogus", lang=lang))
                self.assertIn(unknown, self.run_script("uninstall_mac.sh", "--language", lang, "--bogus", lang="fr"))
                command = 'export HOME="$(pwd -P)/home"; exec bash "$HOME/wall/uninstall_mac.sh" --help'
                result = subprocess.run(["bash", "-c", command], cwd=self.tmp, stdin=subprocess.DEVNULL,
                                        env=dict(os.environ, DOTBRIDGE_LANG=lang), capture_output=True,
                                        encoding="utf-8", timeout=30)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("--language zh|en|ja", result.stdout)
                self.assertEqual(len(result.stdout.splitlines()), 10)
                if lang == "en":
                    self.assertNotRegex(result.stdout, cjk)
                else:
                    self.assertEqual("使い方" in result.stdout, lang == "ja")
        self.assertIn("--language の値を指定してください", self.run_script("uninstall_mac.sh", "--language", lang="ja"))

    def test_install_speaks_the_given_language_then_the_saved_one(self):
        # Installing: --language or DOTBRIDGE_LANG (what Setup and in-app updates pass) first, then the language the
        # installation being upgraded saved, then the system's; the helpers get the one chosen. Only the LaunchAgent
        # lookup and the detection report are stubbed, and the report prints what the helpers would get.
        command = ('export HOME="$(pwd -P)/home"; source "$HOME/wall/install_mac.sh"; '
                   'find_mac_install() { existing_dir=${UPGRADE:+$HOME/wall}; }; '
                   'print_mac_detection() { printf "helpers=%s\\n" "$DOTBRIDGE_LANG"; }; install_main --detect "$@"')
        clean = {key: value for key, value in os.environ.items()
                 if key not in ("DOTBRIDGE_LANG", "LC_ALL", "LC_MESSAGES", "LANG", "UPGRADE")}
        for upgrade, saved, options, env, chosen in (
                (True, '{"language": "ja"}', [], {"LANG": "en_US.UTF-8"}, "ja"),
                (True, '{"language": "ja"}', [], {"DOTBRIDGE_LANG": "en"}, "en"),
                (True, '{"language": "ja"}', ["--language", "zh_CN"], {"DOTBRIDGE_LANG": "en"}, "zh"),
                (True, '{"language": "fr"}', [], {"LANG": "zh_CN.UTF-8"}, "zh"),
                (True, None, [], {"LC_ALL": "ja_JP.UTF-8"}, "ja"),
                (False, '{"language": "ja"}', [], {"LANG": "en_US.UTF-8"}, "en"),
                (False, None, ["--language", "fr"], {"LANG": "ja_JP.UTF-8"}, "en"),
                (False, None, [], {}, "en")):
            with self.subTest(upgrade=upgrade, saved=saved, options=options, env=env):
                if saved is None:
                    self.settings.unlink(missing_ok=True)
                else:
                    self.settings.write_text(saved, "utf-8")
                result = subprocess.run(["bash", "-c", command, "bash", *options], cwd=self.tmp,
                                        stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", timeout=30,
                                        env=dict(clean, **env, **({"UPGRADE": "1"} if upgrade else {})))
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(result.stdout, f"helpers={chosen}\n")

    def test_tray_switch_speaks_the_saved_language(self):
        # From the app's tray settings: the language the app shows first. Stops at the lock (no LaunchAgents folder).
        (self.wall / ".safety-wall-install").write_text("safety-wall-mac-v1\ntest.label\n", "utf-8")
        locked = {"zh": "无法锁定安装记录", "en": "Receipt locked.", "ja": "記録がロック中です"}
        for saved, lang, chosen in (('{"language": "ja"}', "en", "ja"), ('{"language": "zh"}', "ja", "zh"),
                                    ('{"language": "en"}', "zh", "en"), (None, "ja", "ja"), ("{}", "zh", "zh")):
            with self.subTest(saved=saved, lang=lang):
                self.assertIn(locked[chosen], self.run_script("install_mac.sh", "--tray-control", "enable",
                                                              lang=lang, saved=saved))

    def test_install_saves_the_language_for_a_new_installation_only(self):
        # The final check (--finish) saves --language as the app's language, so it gets one on a new installation
        # only. An upgrade, as every in-app update is, only speaks it. The --finish command passes what this gives.
        # A new installation also says so (--first-install): without --language the installation's own Python saves the
        # system's display language then (design U11), as Windows' first window does.
        command = ('export HOME="$(pwd -P)/home"; source "$HOME/wall/install_mac.sh"; '
                   'language=$1 existing_dir=$2 owned=$3; printf "[%s][%s]" "$(language_to_save)" "$(first_install_flag)"')
        for language, existing, owned, saved in (("ja", "", "0", "ja"), ("en", "", "0", "en"), ("ja", "/wall", "1", ""),
                                                 ("ja", "", "1", ""), ("ja", "/wall", "0", ""), ("", "", "0", "")):
            with self.subTest(language=language, existing=existing, owned=owned):
                result = subprocess.run(["bash", "-c", command, "bash", language, existing, owned], cwd=self.tmp,
                                        stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", timeout=30)
                self.assertEqual(result.returncode, 0, result.stderr)
                first = "--first-install" if not existing and owned == "0" else ""
                self.assertEqual(result.stdout, f"[{saved}][{first}]")
        script = (ROOT / "install_mac.sh").read_text("utf-8")
        finish = [line.strip() for line in script.splitlines() if "--finish" in line and "--check-only" in line]
        self.assertEqual(finish, ['--finish "$install_dir" --check-only $consent '
                                  '${save_language:+--language "$save_language"} ${first_install:+"$first_install"}'])
        self.assertEqual(script.count("save_language=$(language_to_save)"), 1)
        self.assertEqual(script.count("first_install=$(first_install_flag)"), 1)

    def test_a_linked_data_folder_is_not_read_for_the_language(self):
        # saved_language (the uninstaller, the tray switch, upgrades) reads a plain data folder only: the same
        # settings were read from a plain folder above, but not through a link (a junction on Windows).
        target = self.tmp / "linked data"
        target.mkdir()
        shutil.rmtree(self.wall / "data")
        if os.name == "nt":
            subprocess.run(["cmd", "/c", "mklink", "/J", str(self.wall / "data"), str(target)], check=True,
                           capture_output=True)
            self.addCleanup(os.rmdir, self.wall / "data")
        else:
            (self.wall / "data").symlink_to(target, target_is_directory=True)
        output = self.run_script("uninstall_mac.sh", "--install-dir", "@WALL@", lang="zh", saved='{"language": "ja"}')
        self.assertIn("非交互卸载请指定", output)
        self.assertEqual((target / "settings.json").read_text("utf-8"), '{"language": "ja"}')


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
  *' farewell '*) echo "farewell $*" >> "$LOG"
                  (( $(/usr/bin/grep -c '^farewell' "$LOG") > ${FAREWELL_FAILS:-0} )) || exit 3
                  exit "${FAREWELL:-0}" ;;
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

    def uninstall(self, *options, confirm=False, expected=0, answers=(), **codes):
        """answers: what is typed at the prompts, in a terminal (after the installation's path, with confirm)."""
        import pty
        master, slave = pty.openpty()
        try:
            typed = [os.fsencode(self.root)] if confirm else []
            for line in [*typed, *(answer.encode() for answer in answers)]:
                os.write(master, line + b"\n")
            result = subprocess.run(
                self.command + list(options), stdin=slave if confirm or answers else subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=20, text=True,
                env={**os.environ, "HOME": str(self.home), "LOG": str(self.log), "LABEL": self.label,
                     "PLIST": str(self.plist), "PROBE": "0", "FAREWELL": "0", "CLEANUP": "0",
                     "DOTBRIDGE_LANG": "zh", **codes})
        finally:
            os.close(master)
            os.close(slave)
        self.assertEqual(result.returncode, expected, result.stdout)
        return result.stdout

    def test_preview_leave_preserves_files_and_task(self):
        before = [path.read_bytes() for path in (self.plist, self.record)]
        self.uninstall("--leave", "--dry-run")
        farewell, cleanup = self.log.read_text().splitlines()
        self.assertIn("farewell --leave --dry-run", farewell)
        self.assertIn("--unmerge-settings", cleanup)
        self.assertIn("--dry-run", cleanup)
        self.assertNotIn("--drop-identity", cleanup)
        self.assertEqual(before, [path.read_bytes() for path in (self.plist, self.record)])
        self.assertTrue(self.loaded.exists())

    def test_one_question_with_two_answers_and_leaving_that_fails_asks_again(self):
        # In a terminal: leaving the group chats, or only reinstalling or moving (staying in the groups and telling
        # them is no answer any more). Leaving that cannot be pushed: try again, or uninstall without notifying;
        # anything else stops with nothing removed. Without a terminal it stops (test_failed_farewell_...).
        output = self.uninstall("--dry-run", answers=["2"])
        self.assertIn("只是重装或换电脑", output)
        self.assertNotIn("留在群里", output)
        self.assertNotIn("farewell", self.log.read_text())
        self.assertIn("无效选择", self.uninstall("--dry-run", answers=["3"], expected=1))
        self.assertIn("未知参数 --stay", self.uninstall("--stay", "--dry-run", expected=1))
        for answers, fails, expected, calls in ((["1"], 1, 0, 2), (["1", "2"], 2, 0, 2), (["2"], 5, 0, 1),
                                                (["x"], 1, 1, 1)):
            with self.subTest(answers=answers, fails=fails):
                self.log.write_text("", "utf-8")
                output = self.uninstall("--leave", "--dry-run", answers=answers, expected=expected,
                                        FAREWELL_FAILS=str(fails))
                log = [line.split()[0] for line in self.log.read_text().splitlines()]
                self.assertEqual(log, ["farewell"] * calls + ([] if expected else ["cleanup"]))
                self.assertEqual(output.count("退出群聊没有推送出去"), len(answers))
                if expected:
                    self.assertIn("已取消，什么都没有删除", output)
                for path in (self.loaded, self.plist, self.record, self.root):
                    self.assertTrue(path.exists())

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
                output = self.uninstall("--leave", *options, expected=1, PROBE="103")
                self.assertIn("Python 无法运行", output)
                self.assertIn("重建 venv", output)
                self.assertIn(".claude/settings.local.json", output)
                self.assertIn("hooks.SessionStart", output)
                self.assertIn(f"{self.root}/main.py session-report", output)
                self.assertNotIn("--no-notify", output)
                self.assertEqual(self.log.read_text(), "")
                self.assertTrue(self.plist.exists())
                self.assertTrue(self.loaded.exists())
        # BRIDGE_ME is not taken back either: its record is shown before --remove-files deletes it with the data.
        record = self.root / "data/claude-identity.json"
        record.parent.mkdir()
        record.write_text('{"folders": [{"folder": "/work/chat", "before": "absent", "me": "bob"}]}\n', "utf-8")
        for preview in (True, False):
            with self.subTest(remove=True, preview=preview):
                options = ["--dry-run"] if preview else []
                output = self.uninstall("--no-notify", "--remove-files", *options,
                                        confirm=not preview, PROBE="103")
                self.assertIn("请手动删掉", output)
                self.assertIn("BRIDGE_ME 也没有收回", output)
                self.assertIn('"before": "absent"', output)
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

    def test_no_notify_without_removal_cleans_up_settings(self):
        self.uninstall("--no-notify")
        bootout, cleanup = self.log.read_text().splitlines()
        self.assertEqual(bootout, "bootout")
        self.assertIn("--unmerge-settings", cleanup)
        self.assertNotIn("--drop-identity", cleanup)
        self.assertFalse(self.plist.exists())
        self.assertTrue(self.root.is_dir())
        self.assertFalse(self.record.exists())
        self.assertTrue(self.retained.exists())

    def test_note_cannot_consume_dry_run(self):
        for mode in ("--no-notify", "--leave"):
            for options in ([], ["--remove-files"]):
                with self.subTest(mode=mode, options=options):
                    output = self.uninstall(mode, *options, "--note", "--dry-run",
                                            confirm=True, expected=1)
                    self.assertIn("--note", output)
                    self.assertEqual(self.log.read_text(), "")
                    for path in (self.loaded, self.plist, self.record, self.root):
                        self.assertTrue(path.exists())

    def test_valid_note_and_dry_run_preview_in_either_order(self):
        for mode in ("--no-notify", "--leave"):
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
        # Dot Bridge.app opens the window with ui --wait (desktop.launch): one of this installation's too.
        for folder, script, options in ((self.root, str(self.root / "main.py"), []), (self.root, "./main.py", ["--stay"]),
                                        (self.root, str(self.root / "main.py"), ["--wait"]),
                                        (other, "./main.py", ["--stay"])):
            process = subprocess.Popen([sys.executable, "-I", script, "ui", *options], cwd=folder)
            self.addCleanup(process.wait)
            self.addCleanup(process.kill)
            processes.append(process)

        options = ["--remove-files"] if remove else []
        for preview in (True, False):
            flags = ["--dry-run"] if preview else []
            output = self.uninstall("--no-notify", *options, *flags, confirm=remove and not preview)
            for process in processes[:3]:
                self.assertIn(f"审核窗口 PID {process.pid}\n", output)
                if preview:
                    self.assertIsNone(process.poll())
                else:
                    self.assertIsNotNone(process.poll())
            self.assertNotIn(f"审核窗口 PID {processes[3].pid}\n", output)
            self.assertIsNone(processes[3].poll())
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
                output = self.uninstall("--leave", "--remove-files", *options, confirm=not preview,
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
        self.assertIn("--unmerge-settings", self.log.read_text())
        self.assertNotIn("--drop-identity", self.log.read_text())
        self.log.write_text("", "utf-8")
        self.uninstall(*args[len(self.command):], confirm=True)
        cleanup, credentials = self.log.read_text().splitlines()
        self.assertIn("--remove-api-credentials", credentials)
        self.assertIn("--unmerge-settings", cleanup)
        self.assertNotIn("--drop-identity", cleanup)
        self.assertFalse(self.root.exists())
        self.assertFalse(self.record.exists())
        self.assertFalse(self.retained.exists())

class ShellVariableTests(unittest.TestCase):
    def test_no_variable_runs_into_a_non_ascii_character(self):
        # bash 3.2 on macOS can read the bytes of a character such as a full-width bracket as part of a variable
        # name; with set -u that name is unbound and the script stops. Write ${name} before such a character.
        text = (ROOT / "uninstall_mac.sh").read_text("utf-8")
        bad = [n for n, line in enumerate(text.splitlines(), 1) if re.search(r"\$[A-Za-z_][A-Za-z0-9_]*[^\x00-\x7f]", line)]
        self.assertEqual(bad, [])
        self.assertTrue(re.search(r"\$[A-Za-z_][A-Za-z0-9_]*[^\x00-\x7f]", "PID $pid\uff09"))  # the check finds one

