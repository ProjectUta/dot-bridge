import ast
import contextlib
import errno
import hashlib
import io
import json
import os
from pathlib import Path
import plistlib
import re
import shlex
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from install_snapshot import (BACKENDS, MARKER, MARKER_HEAD, NOT_SURE, STAGING_PREFIX, WINDOWS_FILES, git_bash,
                              build_dotbridge_app, check_destination, configured_backend, identity_records, main,
                              hook_command, hook_entry, install, marker_text, merge_settings, prepare_config, publish,
                              quote_path,
                              report_setup, shortcut_choice, stage_mac_release, tray_choice, unmerge_all, unmerge_settings,
                              available_backends, warn_if_missing, _unguarded_command)
from swall import health, running, tools
from swall.state import write_json


def check_legacy_upgrade(test, root, detect, upgrade):
    from swall.backends import selection

    config = root / "config.json"
    settings = root / "data/settings.json"
    original = json.loads(config.read_text("utf-8"))
    for choice, expected in (({}, "claude"), ({"ai_backend": "none"}, "none")):
        with test.subTest(choice=choice):
            config.write_text(json.dumps(dict(original, ai_backend="claude")), "utf-8")
            local = dict(choice, tray_enabled=False)
            settings.write_text(json.dumps(local), "utf-8")
            info = detect()
            test.assertTrue(info["installed"])
            test.assertEqual(info["backend"], expected)
            test.assertIs(info["pending"], False)
            test.assertIs(info["tray"], False)
            test.assertEqual(json.loads(settings.read_text("utf-8")), local)
            upgrade()
            updated = json.loads(config.read_text("utf-8"))
            test.assertEqual(updated["ai_backend"], expected)
            test.assertEqual(json.loads(settings.read_text("utf-8")),
                             dict(local, ai_backend=expected, ai_choice_pending=False, ai_config_backend=expected))
            test.assertEqual(selection(updated, root / "data"), (expected, ""))

    config.write_text(json.dumps(dict(original, ai_backend="claude")), "utf-8")
    settings.write_text('{"ai_choice_pending":true}', "utf-8")
    info = detect()
    test.assertEqual(info["backend"], "")
    test.assertIs(info["pending"], True)


@unittest.skipUnless(sys.platform == "darwin", "macOS installer, PlistBuddy and launchd output format")
class MacDotBridgeTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir()
        self.jobs = self.root / "jobs"
        self.jobs.mkdir()
        self.source = self.root / "reviewed release"
        self.source.mkdir()
        source = Path(__file__).resolve().parents[1]
        for name in ("main.py", "install_mac.sh", "uninstall_mac.sh", "install_snapshot.py", "README.md", "LICENSE", "NOTICE",
                     "config.example.json", "requirements-ui.txt", "requirements-ui-build.txt"):
            shutil.copy(source / name, self.source)
        shutil.copytree(source / "swall", self.source / "swall", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(source / "bridge-template", self.source / "bridge-template")
        # Substitute only the external GUI scheduler, package installation and selftest.
        # Both normal shell scripts still build, register, verify and remove the actual files.
        self.label = "test.dotbridge.custom"
        self.wall = self.home / "wall's copy"
        self.app = self.home / "Applications/Dot Bridge.app"
        self.agent = self.home / "Library/LaunchAgents" / (self.label + ".tray.plist")
        self.settings = self.wall / "data/settings.json"
        for name in ("install_mac.sh", "uninstall_mac.sh"):
            path = self.source / name
            # A tray started without its login job would be a real one: only say so.
            path.write_text(path.read_text("utf-8").replace("/bin/launchctl ", '"$TEST_LAUNCHCTL" ')
                            .replace("start_dotbridge_tray() {\n", "start_dotbridge_tray() {\n    echo START; return\n"), "utf-8")
        self.scheduler = self.root / "launchctl"
        self.scheduler.write_text("""#!/bin/bash
set -eu
case "$1" in
bootstrap)
    label=$(/usr/libexec/PlistBuddy -c 'Print :Label' "$3")
    job="$TEST_JOBS/$label"
    [[ ! -f $job ]]
    prog=$(/usr/libexec/PlistBuddy -c 'Print :ProgramArguments:0' "$3")
    printf '\\tpath = %s\\n\\tprogram = %s\\n\\targuments = {\\n' "$3" "$prog" > "$job"
    for i in 0 1 2 3; do printf '\\t\\t%s\\n' "$(/usr/libexec/PlistBuddy -c "Print :ProgramArguments:$i" "$3")"; done >> "$job"
    printf '\\t}\\n' >> "$job" ;;
print) job="$TEST_JOBS/${2##*/}"; [[ -f $job ]] || exit 113; cat "$job" ;;
bootout) rm "$TEST_JOBS/${2##*/}" ;;
*) exit 2 ;;
esac
""", "utf-8")
        self.scheduler.chmod(0o700)
        path = self.source / "install_snapshot.py"
        guard = 'if __name__ == "__main__":'
        prefix = """
    if "--available-backends" in sys.argv and "TEST_BACKENDS" in os.environ:
        print(os.environ["TEST_BACKENDS"])
        sys.exit(0)
    if "--finish" in sys.argv:
        apply_install_backend(Path(sys.argv[2]), json.loads((Path(sys.argv[2]) / "config.json").read_text())["ai_backend"])
        sys.exit(0)
    if "--activate" in sys.argv:
        print("FINISH", *sys.argv[3:])
        sys.exit(0)
"""
        content = path.read_text("utf-8")
        self.assertIn(guard, content)
        # Only the guard at the top level: functions have one of their own.
        path.write_text(content.replace("\n" + guard, "\n" + guard + prefix), "utf-8")
        (self.source / "install_venv.py").write_text(
            "import sys\nfrom pathlib import Path\np = Path(sys.argv[1]) / 'venv/bin/python'\n"
            "p.parent.mkdir(parents=True, exist_ok=True)\nif not p.exists(): p.symlink_to(sys.executable)\n", "utf-8")

    def invoke(self, action, *args, backend="codex", expected=0, interactive=False, default_dir=False):
        if action == "install":
            # 用脚本文件跑，和用户运行 install_mac.sh 一样。macOS 自带的 bash 3.2 在 bash -c 里
            # 从函数内 exit 时，EXIT trap 读不到 install_main 的局部变量（cleanup_install 报 unbound）。
            runner = self.root / "run-install.sh"
            runner.write_text('source "$1"; shift; find_python() { python_path=$TEST_PYTHON; }; install_main "$@"\n',
                              "utf-8")
            command = ["/bin/bash", str(runner), str(self.source / "install_mac.sh"), "--install-dir",
                       str(self.wall), "--label", self.label, *args]
            if default_dir:
                command = command[:3] + list(args)
            if backend is not None:
                command.extend(["--backend", backend])
        elif action == "uninstall":
            command = ["/bin/bash", str(self.wall / "uninstall_mac.sh"), "--no-notify", "--install-dir",
                       str(self.wall), "--label", self.label, *args]
            if default_dir:
                command = command[:3] + list(args)
        else:
            command = [sys.executable, "-IB", str(self.wall / "main.py"), "tray", "--" + action]
        stdin = subprocess.DEVNULL
        if interactive:
            master, stdin = os.openpty()
            self.addCleanup(os.close, master)
            self.addCleanup(os.close, stdin)
        result = subprocess.run(command, env=dict(os.environ, DOTBRIDGE_LANG="zh", HOME=str(self.home), TEST_PYTHON=sys.executable,
                                TEST_JOBS=str(self.jobs), TEST_LAUNCHCTL=str(self.scheduler)),
                                stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
        output = result.stdout.decode("utf-8", errors="replace")
        self.assertEqual(result.returncode, expected, output)
        return output

    def choose(self, detected, typed):
        """The question an interactive install asks. Returns (output, ai_backend in the configuration preview)."""
        master, stdin = os.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, stdin)
        os.write(master, typed)
        runner = self.root / "run-install.sh"
        runner.write_text('source "$1"; shift; find_python() { python_path=$TEST_PYTHON; }; install_main "$@"\n', "utf-8")
        result = subprocess.run(["/bin/bash", str(runner), str(self.source / "install_mac.sh"), "--install-dir", str(self.wall),
                                 "--label", self.label, "--dry-run", "--no-tray"], stdin=stdin, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, timeout=60,
                                env=dict(os.environ, DOTBRIDGE_LANG="zh", HOME=str(self.home), TEST_PYTHON=sys.executable,
                                         TEST_JOBS=str(self.jobs), TEST_LAUNCHCTL=str(self.scheduler), TEST_BACKENDS=detected))
        output = result.stdout.decode("utf-8", errors="replace")
        self.assertEqual(result.returncode, 0, output)
        return output, re.search(r'"ai_backend": "([^"]*)"', output)[1]

    def test_the_interactive_question_lists_only_detected_backends(self):
        output, backend = self.choose("claude Claude\nagy Antigravity", b"4\n0\nx\n2\n")
        self.assertIn("1) Claude  2) Antigravity  3) 先跳过", output)
        self.assertNotIn("Codex", output)
        self.assertEqual(output.count("无效选择，请输入 1 到 3 之间的数字"), 3)
        self.assertEqual(backend, "agy")
        self.assertEqual(self.choose("codex Codex", b"1\n")[1], "codex")
        self.assertEqual(self.choose("codex Codex", b"2\n")[1], "none")
        output, backend = self.choose("", b"")   # nothing to choose from: no question, and no assistant named
        self.assertIn("没有检测到 AI 助手，先跳过 AI 分析（none），可在安装引导中设置。", output)
        self.assertNotIn("选择你使用的 AI 助手", output)
        self.assertEqual(backend, "none")

    def job(self):
        return (self.jobs / (self.label + ".tray")).exists()

    def left(self, why=None):
        """What the tray has left: it has gone without a word, or why it went."""
        write_json(self.wall / "data/tray.json", dict({"left": why} if why else {}, port=1, last_check=health.now(),
                                                     sign_in=running.sign_in()))

    def test_dot_bridge_runs_after_an_upgrade_if_it_ran_before(self):
        self.assertNotIn("START", self.invoke("install", "--no-tray"))                     # a first install
        for option in ("--tray", "--no-tray"):
            for before, again in (("running", True), (None, True), ("update", True), ("quit", False),
                                  ("session", False), ("older version", True)):
                with self.subTest(option=option, before=before):
                    lock, module = None, self.wall / "swall/running.py"
                    self.left(None if before in ("running", "older version") else before)
                    if before == "running":
                        lock = health.hold(self.wall / "data" / health.TRAY_LOCK)
                    if before == "older version":      # it scanned whether or not the tray was there
                        (self.wall / "data/tray.json").unlink()
                        module.unlink()
                    try:
                        output = self.invoke("install", option)
                    finally:
                        if lock:
                            lock.close()
                    self.assertEqual(self.agent.exists(), option == "--tray")
                    self.assertEqual((self.job(), output.splitlines().count("START")),
                                     (again, 0) if option == "--tray" else (False, int(again)))

    def test_the_login_switch_leaves_the_tray_that_runs_alone(self):
        self.invoke("install", "--no-tray")
        self.left()
        self.assertNotIn("START", self.invoke("enable"))                                   # for the next login
        self.assertEqual((self.agent.exists(), self.job()), (True, False))
        self.assertNotIn("START", self.invoke("disable"))
        self.assertFalse(self.agent.exists())
        for before, job_runs, again in ((None, True, 1), ("quit", True, 0), (None, False, 0)):
            with self.subTest(before=before, job_runs=job_runs):
                self.left()
                self.invoke("install", "--tray")
                self.assertTrue(self.job())
                if job_runs:   # launchd runs the login job's tray (launchctl print shows its pid)
                    with (self.jobs / (self.label + ".tray")).open("a", encoding="utf-8") as job:
                        job.write("\tpid = 4242\n")
                self.left(before)
                # The login job goes with its plist, and the tray if it came from there: it is started another way.
                # A tray that the user has opened while the job runs nothing is not stopped and started again.
                self.assertEqual(self.invoke("disable").splitlines().count("START"), again)
                self.assertFalse(self.agent.exists() or self.job())

    def test_interactive_mac_install_passes_wizard_mode_only_at_finish(self):
        self.assertNotIn("FINISH", self.invoke("install", "--dry-run", "--tray", interactive=True))
        self.assertIn("FINISH --wizard upgrade", self.invoke("install", "--tray", interactive=True))
        self.assertIn("FINISH --wizard upgrade", self.invoke("install", "--tray", interactive=True))
        self.assertIn("--wizard", self.invoke("install", "--no-tray", interactive=True))
        self.assertNotIn("--wizard", self.invoke("install", "--tray"))

    def test_backend_preview_reuses_target_unless_overridden(self):
        (self.wall / "data").mkdir(parents=True)
        self.settings.write_text('{"ai_backend":"agy"}')
        (self.wall / "config.json").write_text('{"ai_backend":"agy"}', "utf-8")
        preview = self.invoke("install", "--dry-run", "--no-tray", backend=None)
        self.assertEqual(preview.splitlines().count("沿用已配置的 AI 后端：agy"), 1)
        self.assertIn('"ai_backend": "agy"', preview)
        preview = self.invoke("install", "--dry-run", "--no-tray", backend="codex")
        self.assertNotIn("沿用已配置的 AI 后端", preview)
        self.assertIn('"ai_backend": "codex"', preview)

    def test_mac_detection_and_implicit_upgrade(self):
        def default(*args, expected=0):
            return self.invoke("install", *args, backend=None, expected=expected, default_dir=True)

        empty = dict(installed=False, dir="", version="", commit="", backend="", tray=False, pending=True)
        self.assertEqual(json.loads(default("--detect")), empty)
        self.assertEqual(list(self.home.iterdir()), [])
        self.assertIn("先跳过 AI 分析", self.invoke("install", "--tray", backend=None))
        record = self.agent.with_name(f".safety-wall-{self.label}.record")
        self.assertTrue(record.exists())
        detected = dict(installed=True, dir=str(self.wall), version="", commit="", backend="none", tray=True, pending=True)
        self.assertEqual(json.loads(default("--detect")), detected)
        self.assertIn("每个用户只能有一份", default("--install-dir", str(self.home / "new"), expected=1))
        self.assertIn("沿用已配置的 AI 后端：none", default("--no-tray"))
        self.assertEqual(json.loads(default("--detect")), dict(detected, tray=False))
        self.invoke("uninstall", default_dir=True)
        self.assertFalse(record.exists())
        self.assertEqual(json.loads(default("--detect")), empty)

    def test_mac_legacy_backend_upgrade(self):
        self.invoke("install", "--no-tray")
        check_legacy_upgrade(self, self.wall,
                             lambda: json.loads(self.invoke("install", "--detect", backend=None, default_dir=True)),
                             lambda: self.invoke("install", "--no-tray", backend=None, default_dir=True))

    def test_install_update_runtime_switches_and_uninstall(self):
        self.assertIn("--no-tray", self.invoke("install", expected=1))
        preview = self.invoke("install", "--dry-run", "--tray")
        self.assertIn(str(self.app), preview)
        self.assertIn("替换已有程序文件前，停止本安装的审核窗口", preview)
        self.assertEqual(list(self.home.iterdir()), [])
        self.invoke("install", "--no-tray")
        for name in ("LICENSE", "NOTICE"):
            self.assertEqual((self.wall / name).read_bytes(), (self.source / name).read_bytes())
        self.assertEqual(json.loads((self.wall / "config.json").read_text("utf-8"))["repos"], [])
        for template in (self.source / "bridge-template").iterdir():
            self.assertEqual((self.wall / "bridge-template" / template.name).read_bytes(), template.read_bytes())
        self.assertTrue(self.app.exists())
        self.assertFalse(self.agent.exists())
        self.assertIs(json.loads(self.settings.read_text())["tray_enabled"], False)
        self.invoke("enable")
        self.left()
        output = self.invoke("install", backend=None)
        self.assertEqual(output.splitlines().count("沿用已配置的 AI 后端：codex"), 1)
        plist = plistlib.loads(self.agent.read_bytes())
        self.assertEqual(plist["ProgramArguments"], [str(self.wall / "venv/bin/python"), "-I", str(self.wall / "main.py"), "tray"])
        self.assertEqual(plist["Label"], self.label + ".tray")
        self.assertEqual(plist["ProcessType"], "Interactive")
        self.assertIs(plist["RunAtLoad"], True)
        self.assertEqual(plist["KeepAlive"], {"SuccessfulExit": False})
        self.assertTrue((self.jobs / plist["Label"]).exists())
        self.assertIs(json.loads(self.settings.read_text())["tray_enabled"], True)
        self.invoke("disable")
        self.assertFalse(self.agent.exists())
        self.assertFalse((self.jobs / plist["Label"]).exists())
        self.assertTrue(self.app.exists())
        self.assertIs(json.loads(self.settings.read_text())["tray_enabled"], False)
        self.invoke("install", "--tray")
        self.assertIn(str(self.app), self.invoke("uninstall", "--dry-run"))
        self.assertTrue(self.app.exists())
        self.assertTrue(self.agent.exists())
        self.invoke("uninstall")
        self.assertFalse(self.app.exists())
        self.assertFalse(self.agent.exists())
        self.assertEqual(list(self.jobs.iterdir()), [])
        self.assertTrue(self.settings.exists())
        self.invoke("enable")
        self.assertTrue(self.agent.exists())
        self.assertFalse(self.app.exists())
        self.assertEqual(list(self.jobs.iterdir()), [])
        self.invoke("disable")
        self.assertFalse(self.agent.exists())

    def test_changed_plist_and_modified_entry_are_protected(self):
        self.invoke("install", "--tray")
        original = self.agent.read_bytes()
        self.agent.write_bytes(original + b"\n")
        self.assertIn("plist", self.invoke("uninstall", expected=1))
        self.assertTrue(self.agent.exists())
        self.agent.write_bytes(original)
        extra = self.app / "user-file"
        extra.touch()
        self.invoke("uninstall")
        self.assertTrue(extra.exists())
        self.assertFalse(self.agent.exists())

    def previous_install(self, *, both=False, with_venv=False):
        self.invoke("install", "--tray")
        name = "Sage"
        legacy = self.app.with_name(name + ".app")
        record = self.agent.with_name(f".safety-wall-{self.label}.dotbridge.record")
        old_record = record.with_name(f".safety-wall-{self.label}.sage.record")
        shutil.copytree(self.app, legacy, symlinks=True)
        contents = legacy / "Contents"
        plist = contents / "Info.plist"
        info = plistlib.loads(plist.read_bytes())
        (contents / "MacOS" / info["CFBundleExecutable"]).rename(contents / "MacOS" / name)
        (contents / "Resources" / info["CFBundleIconFile"]).rename(contents / "Resources" / (name + ".icns"))
        info.update(CFBundleName=name, CFBundleExecutable=name, CFBundleIconFile=name + ".icns",
                    CFBundleIdentifier=info["CFBundleIdentifier"].rsplit(".", 1)[0] + "." + name.lower())
        plist.write_bytes(plistlib.dumps(info))
        # Reproduce the previous shasum input independently of the new verifier.
        files = ["Contents/Info.plist", "Contents/MacOS/" + name, "Contents/Resources/" + name + ".icns"]
        venv = self.wall / "venv"
        if with_venv:
            (venv / "pyvenv.cfg").write_text("home = /usr/bin\n", "utf-8")
            (contents / "MacOS/python3").symlink_to(venv / "bin/python")
            (contents / "lib").symlink_to(venv / "lib")
            shutil.copyfile(venv / "pyvenv.cfg", contents / "pyvenv.cfg")
            files.append("Contents/pyvenv.cfg")
        digest = hashlib.sha256()
        for rel in files:
            digest.update(f"{hashlib.sha256((legacy / rel).read_bytes()).hexdigest()}  {rel}\n".encode())
        if with_venv:
            digest.update(f"python3 -> {venv}/bin/python\nlib -> {venv}/lib\n".encode())
        lines = record.read_text("utf-8").splitlines()
        old_record.write_text("\n".join([*lines[:5], digest.hexdigest(), ""]), "utf-8")
        if not both:
            shutil.rmtree(self.app)
            record.unlink()
        return legacy, old_record

    def test_upgrade_previous_bundle_and_tray(self):
        legacy, record = self.previous_install(with_venv=True)
        self.assertIn(str(legacy), self.invoke("install", "--dry-run"))
        self.assertTrue(legacy.exists() and record.exists())
        self.left()
        self.invoke("install")
        self.assertFalse(legacy.exists() or record.exists())
        self.assertTrue(self.app.is_dir() and self.agent.exists())
        self.assertEqual(sorted(job.name for job in self.jobs.iterdir()), [self.label, self.label + ".tray"])
        self.invoke("uninstall")
        self.assertFalse(self.app.exists() or self.agent.exists())

    def test_upgrade_keeps_unverified_previous_bundle(self):
        legacy, _ = self.previous_install()
        user_file = legacy / "keep"
        user_file.touch()
        self.invoke("install", "--no-tray")
        self.assertTrue(user_file.exists() and self.app.exists())
        self.assertFalse(self.agent.exists())

    def test_uninstall_previous_bundle_and_tray_without_upgrade(self):
        legacy, record = self.previous_install()
        self.invoke("uninstall")
        self.assertFalse(legacy.exists() or record.exists() or self.agent.exists())
        self.assertEqual(list(self.jobs.iterdir()), [])

    def test_uninstall_removes_both_recorded_bundles(self):
        legacy, record = self.previous_install(both=True)
        self.invoke("uninstall")
        self.assertFalse(legacy.exists() or record.exists() or self.app.exists() or self.agent.exists())

    def test_failed_selftest_restores_settings_before_restarting_jobs(self):
        self.invoke("install", "--tray")
        self.left()
        snapshot = self.source / "install_snapshot.py"
        before = self.settings.read_bytes()
        snapshot.write_text(snapshot.read_text("utf-8").replace(
            '        sys.exit(0)\n    if "--activate"', '        sys.exit(1)\n    if "--activate"'), "utf-8")
        output = self.invoke("install", "--no-tray", backend="none", expected=1)
        self.assertIn("Rolled back", output)
        self.assertEqual(self.settings.read_bytes(), before)
        self.assertTrue((self.jobs / self.label).exists())
        self.assertTrue((self.jobs / (self.label + ".tray")).exists())

    def test_upgrade_rollback_restores_previous_bundle(self):
        legacy, record = self.previous_install()
        self.left()
        original = record.read_bytes()
        snapshot = self.source / "install_snapshot.py"
        snapshot.write_text(snapshot.read_text("utf-8").replace(
            '    if "--finish" in sys.argv:', '    if "--tray-setting" in sys.argv: sys.exit(1)\n'
            '    if "--finish" in sys.argv:'), "utf-8")
        self.invoke("install", "--no-tray", expected=1)
        self.assertFalse(self.app.exists())
        self.assertEqual(record.read_bytes(), original)
        self.assertTrue(legacy.exists() and self.agent.exists())
        self.assertTrue((self.jobs / (self.label + ".tray")).exists())

    def test_entry_upgrades_to_bundle_python_for_the_menu_bar_name(self):
        # 旧版 Dot Bridge.app（7 项）照样认得并升级；新版多出 bundle 里的 python 链接、pyvenv.cfg 和 lib 链接，
        # 审核窗口从它启动时菜单栏显示 Dot Bridge。链接被改过就不认，卸载时一并删掉。
        contents = self.app / "Contents"
        self.invoke("install", "--no-tray")
        self.assertFalse(os.path.lexists(contents / "MacOS/python3"))
        (self.wall / "venv/pyvenv.cfg").write_text("home = /usr/bin\n", "utf-8")
        self.invoke("install", "--no-tray")
        self.assertEqual(os.readlink(contents / "MacOS/python3"), str(self.wall / "venv/bin/python"))
        self.assertEqual(os.readlink(contents / "lib"), str(self.wall / "venv/lib"))
        self.assertEqual((contents / "pyvenv.cfg").read_text("utf-8"), "home = /usr/bin\n")
        self.invoke("install", "--no-tray")
        (contents / "lib").unlink()
        (contents / "lib").symlink_to(self.root)
        self.assertIn("Dot Bridge.app", self.invoke("install", "--no-tray", expected=1))
        (contents / "lib").unlink()
        (contents / "lib").symlink_to(self.wall / "venv/lib")
        self.invoke("uninstall")
        self.assertFalse(self.app.exists())

    def test_mac_checkout_installs_head_contents(self):
        git = ["git", "-C", str(self.source), "-c", "user.name=Tester", "-c", "user.email=test@example.invalid"]
        subprocess.run([*git, "init", "-q"], check=True)
        subprocess.run([*git, "add", "."], check=True)
        subprocess.run([*git, "commit", "-qm", "reviewed release"], check=True)
        entry = self.source / "swall/tray/core.py"
        reviewed = entry.read_bytes()
        entry.write_bytes(b"# uncommitted")
        (entry.parent / "local-only.txt").touch()
        self.invoke("install", "--no-tray")
        self.assertEqual((self.wall / "swall/tray/core.py").read_bytes(), reviewed)
        self.assertFalse((self.wall / "swall/tray/local-only.txt").exists())
        # 同 Windows：记下安装的提交，health 的 code 靠它在更新后清零。
        head = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
        self.assertEqual((self.wall / "installed_commit.txt").read_text("ascii"), head + "\n")

    def test_close_review_matches_installed_entry_and_relative_working_directory(self):
        self.invoke("install", "--no-tray")
        other = self.home / "other installation"
        other.mkdir()
        for root in (self.wall, other):
            (root / "main.py").write_text("import time\ntime.sleep(120)\n", "ascii")

        def spawn(root, *args):
            process = subprocess.Popen([sys.executable, "-IB", *args], cwd=root)

            def cleanup():
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=10)

            self.addCleanup(cleanup)
            return process

        relative = spawn(self.wall, "main.py", "ui", "--stay")
        absolute = spawn(other, str(self.wall / "main.py"), "ui", "--client")
        scan = spawn(self.wall, "main.py", "scan")
        foreign = spawn(other, "main.py", "ui", "--client")
        for process, expected in ((relative, 0), (absolute, 0), (scan, 1), (foreign, 1)):
            check = subprocess.run(["/bin/bash", str(self.source / "install_mac.sh"), "--owns-review",
                                    str(self.wall), str(process.pid)], timeout=10)
            self.assertEqual(check.returncode, expected)
            self.assertIsNone(process.poll())
        subprocess.run(["/bin/bash", str(self.source / "install_mac.sh"), "--close-review", str(self.wall)],
                       check=True, timeout=30)
        self.assertNotEqual(relative.wait(timeout=5), 0)
        self.assertNotEqual(absolute.wait(timeout=5), 0)
        self.assertIsNone(scan.poll())
        self.assertIsNone(foreign.poll())

        # Reinstall with the fixture's existing interpreter. Preview leaves the window open.
        review = spawn(self.wall, "main.py", "ui", "--client")
        self.assertIn("替换已有程序文件前", self.invoke("install", "--dry-run"))
        self.assertIsNone(review.poll())
        self.invoke("install")
        self.assertNotEqual(review.wait(timeout=5), 0)
        self.assertEqual((self.wall / "main.py").read_bytes(), (self.source / "main.py").read_bytes())
        self.assertIsNone(scan.poll())
        self.assertIsNone(foreign.poll())


@unittest.skipUnless(os.name == "nt", "Windows PowerShell installer")
class WindowsReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.program = self.root / "program source"
        self.destination = self.root / "installed copy"
        self.commands = self.root / "bin"
        self.commands.mkdir()
        for name in ("gh.exe", "claude.exe"):
            (self.commands / name).touch()

    def make_release(self, source):
        original = Path(__file__).resolve().parents[1]
        source.mkdir(parents=True)
        for name in ("main.py", "install_snapshot.py", "install_windows.ps1", "uninstall_windows.ps1",
                     "config.example.json", "requirements-ui.txt", "requirements-ui-build.txt"):
            shutil.copyfile(original / name, source / name)
        for name in ("bridge-template", "swall"):
            shutil.copytree(original / name, source / name, ignore=shutil.ignore_patterns("__pycache__"))
        # Keep the real venv, config, publication and finish paths. No pip downloads or desktop processes.
        (source / "install_venv.py").write_text(
            "import sys, venv\nfrom pathlib import Path\n"
            "env = Path(sys.argv[1]) / 'venv'\nvenv.EnvBuilder().create(env)\n"
            "(env / 'Lib/site-packages/webview.py').touch()\n", "utf-8")
        (source / "swall/tray/startup_windows.ps1").write_text(
            "function Enter-DotBridgeChange {}\n"
            "function Get-DotBridgeTask {\n"
            "  if (Test-Path task.txt) { @{Actions=@(@{Arguments=('-I \"' + (Get-Content task.txt) + '\\main.py\" scan')})} }\n"
            "}\n"
            "function New-Item {}\n"
            "function Set-ItemProperty($LiteralPath,$Name,$Value) { Set-Content location.txt $Value -Encoding UTF8 }\n"
            "function Get-ItemProperty($LiteralPath) {\n"
            "  if ($LiteralPath -like '*DotBridge' -and (Test-Path location.txt)) { return @{InstallDir=(Get-Content location.txt)} }\n"
            "  [pscustomobject]@{Release=528040; pv='120.0.0.1'; CurrentBuildNumber=22621}\n"
            "}\n", "ascii")
        (source / "private.txt").touch()
        (source / "config.json").write_text('{"repos":[{"me":"Ignored"}]}', "utf-8")

    def commit_fixture(self, folder):
        git = ["git", "-C", str(folder), "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false",
               "-c", "user.name=Tester", "-c", "user.email=test@example.invalid"]
        for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "fixture"]):
            subprocess.run([*git, *args], check=True, capture_output=True)
        return subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()

    def invoke(self, source, *args, explicit=True, backend="claude", expected=0, default_dir=False, desktop=False):
        backend_args = [] if backend is None else ["-Backend", backend]
        target_args = [] if default_dir else ["-InstallDir", str(self.destination)]
        env = dict(os.environ, DOTBRIDGE_LANG="zh", PATH=str(self.commands) + os.pathsep + os.environ["PATH"], SAFETY_WALL_PYTHON="")
        if default_dir:
            env["LOCALAPPDATA"] = str(self.root)
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-File", str(source / "install_windows.ps1"), *(["-Python", sys.executable] if explicit else []),
             *backend_args, *([] if desktop else ["-NoTask"]), *target_args, *args],
            env=env,
            cwd=self.root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            encoding="utf-8", errors="replace", timeout=60)
        self.assertEqual(result.returncode, expected, result.stdout)
        return result.stdout

    def test_backend_preview_reuses_target_unless_overridden(self):
        self.make_release(self.program)
        (self.destination / "data").mkdir(parents=True)
        (self.destination / "data/settings.json").write_text('{"ai_backend":"agy"}')
        (self.destination / "config.json").write_text('{"ai_backend":"agy"}', "utf-8")
        preview = self.invoke(self.program, "-DryRun", backend=None)
        self.assertEqual(preview.splitlines().count("沿用已配置的 AI 后端：agy"), 1)
        self.assertIn('"ai_backend": "agy"', preview)
        preview = self.invoke(self.program, "-DryRun", backend="codex")
        self.assertNotIn("沿用已配置的 AI 后端", preview)
        self.assertIn('"ai_backend": "codex"', preview)

    def stub_desktop(self):
        # Keep the actual installer and finish step. Substitute all desktop integrations.
        with (self.program / "swall/tray/startup_windows.ps1").open("a", encoding="ascii") as stubs:
            stubs.write("""
function Get-DotBridgePaths { @{} }
function Get-DotBridgeObjects { @{} }
function Assert-DotBridgeObjects {}
function Stop-DotBridgeTray {}
function Start-DotBridgeTray {}
function Install-DotBridgeLink {}
function Set-DotBridgeShortcut {}
function Set-DotBridgeStartup {}
""")
        with (self.program / "swall/desktop.py").open("a", encoding="utf-8") as stub:
            stub.write('\ndef launch_setup(data): print("LAUNCH setup")\n')

    def test_readme_command_upgrades_existing_directory_without_arguments(self):
        self.make_release(self.program)
        self.stub_desktop()
        self.invoke(self.program, "-Tray", desktop=True)
        (self.destination / "data").mkdir(exist_ok=True)
        (self.destination / "data/settings.json").write_text('{"tray_enabled":true}', "utf-8")
        (self.program / "location.txt").write_text(str(self.destination), "utf-8-sig")
        (self.program / "swall/upgrade-sentinel.txt").write_text("new", "ascii")
        # Keep this location-discovery test offline with the explicit developer override.
        env = dict(os.environ, LOCALAPPDATA=str(self.root), SAFETY_WALL_PYTHON=sys.executable,
                   PATH=str(self.commands) + os.pathsep + os.environ["PATH"])
        result = subprocess.run(["powershell", "-ExecutionPolicy", "Bypass", "-File", r".\install_windows.ps1"],
                                cwd=self.program, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout.decode("utf-8", "replace"))
        self.assertTrue((self.destination / "swall/upgrade-sentinel.txt").is_file())
        self.assertFalse((self.root / "GroupchatSafetyWall").exists())

    def test_windows_installer_wizard_mode_and_opt_out(self):
        self.make_release(self.program)
        self.stub_desktop()
        script = self.program / "install_windows.ps1"
        original = script.read_text("utf-8-sig")
        # Simulate a terminal while retaining the NoTask and DryRun guards.
        interactive = re.sub(r"(?s)(\$interactive = -not \(\$DryRun -or \$NoTask).*?-NonInteractive'\)",
                             r"\1)", original)
        script.write_text(interactive, "utf-8-sig")
        self.assertNotIn("LAUNCH", self.invoke(self.program, "-DryRun", "-NoTray", desktop=True))
        # A fresh program install can reuse data left behind after uninstall.
        marker = self.destination / "data/setup.json"
        marker.parent.mkdir(parents=True)
        marker.write_text("{}", "utf-8")
        self.assertEqual(self.invoke(self.program, "-Tray", desktop=True).count("LAUNCH setup"), 1)
        marker.write_text('{"completed_at":"2026-12-01"}')
        self.assertNotIn("LAUNCH", self.invoke(self.program, "-Tray", desktop=True))
        marker.unlink()
        self.assertEqual(self.invoke(self.program, "-Tray", desktop=True).count("LAUNCH setup"), 1)
        self.assertIn("LAUNCH setup", self.invoke(self.program, "-NoTray", desktop=True))
        self.assertNotIn("LAUNCH", self.invoke(self.program))
        script.write_text(original, "utf-8-sig")
        self.assertNotIn("LAUNCH", self.invoke(self.program, "-Tray", desktop=True))
        self.assertIn("LAUNCH setup", self.invoke(self.program, "-NoTray", "-OpenWizard", desktop=True))

    def test_detect_and_default_upgrade_from_extracted_release(self):
        self.make_release(self.program)
        record = self.root / "location.txt"
        (self.commands / "codex.exe").touch()

        def detect():
            line = self.invoke(self.program, "-Detect", backend=None, default_dir=True, explicit=False)
            self.assertEqual(len(line.splitlines()), 1)
            return json.loads(line)

        empty = dict(installed=False, dir="", version="", commit="", backend="", tray=False, desktop_shortcut=False,
                     pending=True)
        self.assertEqual(detect(), empty)
        self.assertFalse(record.exists() or self.destination.exists())
        self.assertIn("先跳过 AI 分析", self.invoke(self.program, backend=None))
        self.assertFalse(record.exists())  # -NoTask has no OS side effects.
        record.write_text(str(self.destination), "utf-8-sig")
        settings = self.destination / "data/settings.json"
        for path in (settings, self.destination / "config.json"):
            self.assertEqual(json.loads(path.read_text("utf-8"))["ai_backend"], "none")
        self.assertEqual(detect(), dict(empty, installed=True, dir=str(self.destination), backend="none"))
        settings.write_text('{"ai_backend":"codex","ai_config_backend":"none","tray_enabled":true}', "utf-8")
        (self.destination / "installed_commit.txt").write_text("abc123\n", "ascii")
        expected = dict(installed=True, dir=str(self.destination), version="", commit="abc123", backend="codex", tray=True,
                        desktop_shortcut=False, pending=False)
        self.assertEqual(detect(), expected)
        # No saved choice (an installation from before the option) and a saved false both mean no desktop shortcut.
        # A saved true counts unless this installation's shortcut is gone; with no desktop integration in this
        # stand-in that cannot be checked, so the saved choice stands. A damaged value stops Setup, as for the tray.
        for value in (False, True, "yes"):
            with self.subTest(desktop_shortcut=value):
                settings.write_text(json.dumps({"ai_backend": "codex", "ai_config_backend": "none", "tray_enabled": True,
                                                "desktop_shortcut": value}), "utf-8")
                if isinstance(value, bool):
                    self.assertEqual(detect(), dict(expected, desktop_shortcut=value))
                else:
                    self.assertIn("desktop_shortcut 必须为布尔值", self.invoke(self.program, "-Detect", backend=None,
                                                                         default_dir=True, explicit=False, expected=1))
        settings.write_text('{"ai_backend":"codex","ai_config_backend":"none","tray_enabled":true}', "utf-8")
        (self.destination / "swall/VERSION").write_text("1.10.0")
        self.assertEqual(detect()["version"], "1.10.0")
        (self.program / "swall/VERSION").write_text("1.9.0")
        self.assertIn("Downgrade", self.invoke(self.program, expected=1))
        self.assertIn("沿用已配置的 AI 后端：codex",
                      self.invoke(self.program, "-AllowDowngrade", backend=None, default_dir=True))
        (self.destination / MARKER).write_text("bad", "ascii")
        self.assertIn("安装标记", self.invoke(self.program, "-Detect", expected=1))

    def test_windows_legacy_backend_upgrade(self):
        self.make_release(self.program)
        self.invoke(self.program)
        (self.root / "location.txt").write_text(str(self.destination), "utf-8-sig")
        check_legacy_upgrade(self, self.destination,
                             lambda: json.loads(self.invoke(self.program, "-Detect", backend=None, default_dir=True)),
                             lambda: self.invoke(self.program, backend=None, default_dir=True))

    def test_rollback_after_failed_selftest(self):
        self.make_release(self.program)
        self.invoke(self.program, backend="none")
        files = [self.destination / n for n in ("main.py", "config.json", "data/settings.json")]
        before = [p.read_bytes() for p in files]
        (self.program / "main.py").write_text("raise SystemExit(17)")
        # Exit code 3: the self-test step failed (Setup then shows its output, whatever the language).
        self.assertIn("Rolled back", self.invoke(self.program, expected=3))
        self.assertEqual([p.read_bytes() for p in files], before)
        files[-1].write_text("{")
        # A broken settings file stops the installer before the self-test: an ordinary failure.
        self.assertIn("settings.json", self.invoke(self.program, expected=1))
        self.assertEqual(files[-1].read_text(), "{")

    def test_setup_language_is_saved_by_a_new_installation_only(self):
        # Setup passes -Language. A new installation saves it as the app's language; without it nothing is saved
        # and the app asks the system. An upgrade, as every in-app update is, only speaks it: the app passes its
        # own setting, whose fallback must not become the saved choice, and a language saved before stays.
        self.make_release(self.program)
        settings = self.destination / "data/settings.json"
        self.invoke(self.program, backend="none")
        self.assertNotIn("language", json.loads(settings.read_text("utf-8")))
        shutil.rmtree(self.destination)
        self.assertIn("インストール", self.invoke(self.program, "-Language", "ja", backend="none"))
        self.assertEqual(json.loads(settings.read_text("utf-8"))["language"], "ja")
        self.assertIn("Installation summary", self.invoke(self.program, "-Language", "en", backend="none"))
        self.assertEqual(json.loads(settings.read_text("utf-8"))["language"], "ja")
        values = json.loads(settings.read_text("utf-8"))
        del values["language"]
        settings.write_text(json.dumps(values), "utf-8")
        self.invoke(self.program, "-Language", "zhCN", backend="none")
        self.assertNotIn("language", json.loads(settings.read_text("utf-8")))

    def assert_fresh_install(self, sha):
        output = self.invoke(self.program)
        config = json.loads((self.destination / "config.json").read_text("utf-8"))
        self.assertEqual(config["repos"], [])
        self.assertEqual((self.destination / "installed_commit.txt").read_text("ascii").strip(), sha)
        for text in ("Python ", "venv 检查通过", "gh 路径", "Claude", "添加群组"):
            self.assertIn(text, output)
        for name in ("private.txt", ".git", ".bridge", ".claude"):
            self.assertFalse((self.destination / name).exists())
        self.assertFalse((self.program / ".claude").exists())
        self.assertFalse((self.program / "venv").exists())
        self.assertTrue((self.destination / "bridge-template/VERSION").is_file())
        self.assertEqual((self.destination / MARKER).read_text("utf-8"), marker_text(self.destination))

    def test_fresh_standalone_git_root_without_bridge(self):
        self.make_release(self.program)
        sha = self.commit_fixture(self.program)
        subprocess.run(["git", "-C", str(self.program), "remote", "add", "origin",
                        "https://github.com/example/program.git"], check=True)
        (self.program / "main.py").write_text("raise AssertionError", "utf-8")
        self.assertIn("添加群组", self.invoke(self.program, "-DryRun"))
        self.assertFalse(self.destination.exists())
        self.assert_fresh_install(sha)

    def test_extracted_release_copies_only_program_files(self):
        self.make_release(self.program)
        self.assert_fresh_install("")
        self.assertFalse((self.root / "location.txt").exists())
        default = self.root / "GroupchatSafetyWall"
        default.mkdir()
        (default / "config.json").write_text('{"ai_backend":"agy"}', "utf-8")
        preview = self.invoke(self.program, "-DryRun", backend=None, default_dir=True)
        self.assertIn("先跳过 AI 分析", preview)
        repair = self.invoke(self.destination, "-DryRun", backend=None, default_dir=True)
        self.assertIn("沿用已配置的 AI 后端：claude", repair)

    def test_upgrade_requests_private_python_instead_of_reusing_system_base(self):
        self.make_release(self.program)
        self.assert_fresh_install("")
        cfg = self.destination / "venv/pyvenv.cfg"
        before = cfg.read_bytes()
        # Upgrade from a release predating the install marker, without -Python or download consent.
        (self.destination / MARKER).unlink()
        output = self.invoke(self.program, explicit=False, expected=1)
        self.assertIn("-Python", output)
        self.assertNotIn("-InstallPython", output)
        self.assertEqual(cfg.read_bytes(), before)
        self.assertFalse((self.destination / "runtime").exists())

    def test_first_install_only_accepts_the_bootstrapped_runtime(self):
        package = self.destination / "runtime/pbs"
        package.mkdir(parents=True)
        python = package / "python.exe"
        python.touch()
        (package / ".pbs-sha256").touch()
        with self.assertRaisesRegex(ValueError, "runtime"):
            check_destination(self.destination)
        with patch.object(sys, "executable", str(python)):
            check_destination(self.destination)
            (package.parent / "unrelated").touch()
            with self.assertRaisesRegex(ValueError, "runtime"):
                check_destination(self.destination)

    def test_standalone_snapshot_protects_root_and_staging_before_extract(self):
        self.make_release(self.program)

        def inspect(archive, files, dirs, stage):
            self.assertTrue(stage.parent.name.startswith(STAGING_PREFIX))
            script = """
            $user = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
            foreach ($path in $env:TEST_DEST, $env:TEST_STAGE) {
                $acl = Get-Acl -LiteralPath $path
                if (!$acl.AreAccessRulesProtected) { throw 'unprotected' }
                $rules = $acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier])
                if ($rules.Count -ne 3) { throw 'unexpected access' }
                foreach ($sid in $user, 'S-1-5-18', 'S-1-5-32-544') {
                    if (!$rules.Where({$_.IdentityReference.Value -eq $sid -and
                        $_.FileSystemRights -eq 'FullControl' -and $_.AccessControlType -eq 'Allow' -and
                        $_.InheritanceFlags -eq 'ContainerInherit,ObjectInherit'})) { throw 'missing access' }
                }
            }
            """
            subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                           env=dict(os.environ, TEST_DEST=str(self.destination), TEST_STAGE=str(stage.parent)),
                           check=True, timeout=15)
            raise InterruptedError

        with patch("install_snapshot.extract_release", side_effect=inspect), \
                self.assertRaises(InterruptedError), contextlib.redirect_stdout(io.StringIO()):
            install(self.program, self.destination, "HEAD", False)
        self.assertEqual(list(self.destination.iterdir()), [])

    def test_subdirectory_upgrade_keeps_groups_and_checks_only_reviewed_rosters(self):
        source = self.program / "nested package"
        self.make_release(source)
        self.commit_fixture(self.program)
        group = self.root / "private clone"
        workdir = self.root / "linked checkout"
        workdir.mkdir()
        contracts = group / ".bridge/contracts.md"
        contracts.parent.mkdir(parents=True)
        contracts.write_text("## 成员名单\n| 名字 | 平台 |\n| --- | --- |\n| Alice | Desktop |\n", "utf-8")
        approved = self.commit_fixture(group)
        contracts.write_text("invalid unreviewed roster", "utf-8")
        latest = self.commit_fixture(group)
        repos = [dict(github="example/cloud", path=str(group), workdir=str(workdir), me="Alice",
                      branch="stable", scope="bridge", label="Cloud"),
                 dict(github="example/sky", path=str(self.program), scope="repo", me="Bob", branch="dev")]
        (self.destination / "data").mkdir(parents=True)
        (self.destination / "main.py").touch()
        (self.destination / "installed_commit.txt").touch()
        config = self.destination / "config.json"
        example = json.loads((source / "config.example.json").read_text("utf-8"))
        config.write_text(json.dumps(dict(example, repos=repos)), "utf-8")
        state = self.destination / "data/state.json"
        before = json.dumps({"repos": {"example/cloud": dict(approved_sha=approved, last_sha=latest),
                                       "example/sky": dict(checked_sha=latest), "example/old": dict(approved_sha=latest)}})
        state.write_text(before, "utf-8")
        (self.destination / "data/settings.json").write_text('{"ai_backend":"claude"}')
        # An older version wrote its hook into the linked folder, without the guard: the upgrade writes it again in
        # the current form (a folder without one gets none: tests/test_hooks.py).
        older = {"type": "command", "command": _unguarded_command(self.destination, workdir)}
        write_json(workdir / ".claude/settings.local.json",
                   {"env": {"BRIDGE_ME": "Alice"}, "hooks": {"SessionStart": [{"hooks": [older]}]}})
        output = self.invoke(source, backend=None)
        self.assertEqual(output.splitlines().count("沿用已配置的 AI 后端：claude"), 1)
        self.assertEqual(json.loads(config.read_text("utf-8"))["repos"], repos)
        self.assertEqual(state.read_text("utf-8"), before)
        self.assertIn(f"[example/cloud] 已审名单 {approved}：已加入", output)
        self.assertIn("[example/sky] 尚无匹配的已审基准", output)
        self.assertNotIn("example/old", output)
        self.assertNotIn(latest, output)
        self.assertFalse((group / ".claude").exists())
        self.assertFalse((self.program / ".claude").exists())
        settings = json.loads((workdir / ".claude/settings.local.json").read_text("utf-8"))
        self.assertEqual(settings["env"]["BRIDGE_ME"], "Alice")
        # For the shell the installer found (its PATH), or, where it cannot tell (NOT_SURE: a Git Bash terminal's
        # PATH), for sh as it was written (swall.hooks.keeps_shells).
        found = git_bash(dict(os.environ, PATH=str(self.commands) + os.pathsep + os.environ["PATH"]))
        shell = "bash" if found or found is NOT_SURE else "powershell"
        self.assertEqual(settings["hooks"]["SessionStart"][0]["hooks"][0]["command"],
                         hook_command(self.destination, workdir, shell=shell))
        # Written again, and nothing more: upgrading never adds the hooks for running sessions (critic S4), only
        # the user's tick in the handoff dialog does (an older B5 build wrote them into every such folder).
        self.assertEqual(settings["hooks"], {"SessionStart": [{"hooks": [hook_entry(self.destination, workdir,
                                                                                    shell=shell)]}]})


class InstallConfigTests(unittest.TestCase):
    def setUp(self):
        # 这里核对中文提示；安装器的提示按 DOTBRIDGE_LANG → 存的界面语言 → 系统语言选。
        # main() 记下的存的语言是模块变量：每个测试从没有记过开始。
        for language in (patch.dict(os.environ, DOTBRIDGE_LANG="zh"), patch("install_snapshot._saved_language", None)):
            language.start()
            self.addCleanup(language.stop)
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        # macOS 的临时目录在 /var 下，/var 是指向 /private/var 的链接；安装器会 resolve()。
        self.root = Path(tmp.name).resolve()
        self.template = self.root / "config.example.json"
        self.config = self.root / "config.json"
        self.repo = self.root / "group chat"
        self.repo.mkdir()
        self.release = self.repo
        self.prefix = ""
        self.example = json.loads((Path(__file__).resolve().parents[1] / "config.example.json")
                                  .read_text("utf-8-sig"))
        self.template.write_text(json.dumps(self.example), encoding="utf-8")
        self.settings = self.repo / ".claude/settings.local.json"
        self.output = io.StringIO()
        redirect = contextlib.redirect_stdout(self.output)
        redirect.__enter__()
        self.addCleanup(redirect.__exit__, None, None, None)

    def prepare(self, backend="claude", *, preview=False):
        prepare_config(self.root, self.template, backend, None if preview else self.config, str(self.root))

    def test_mac_release_files_match_windows(self):
        script = (Path(__file__).resolve().parents[1] / "install_mac.sh").read_text("utf-8")
        match = re.search(r"\brelease_files=\(([^)]*)\)", script)
        self.assertIsNotNone(match)
        windows_only = {"install_windows.ps1", "uninstall_windows.ps1"}
        self.assertEqual(set(shlex.split(match.group(1))), set(WINDOWS_FILES) - windows_only)

    def test_configured_backend(self):
        (self.root / "data").mkdir(exist_ok=True)
        for backend in (*BACKENDS, "api-openai", "api-000abcde"):
            with self.subTest(backend=backend):
                self.config.write_text(json.dumps({"ai_backend": backend}), "utf-8-sig")
                settings = self.root / "data/settings.json"
                settings.unlink(missing_ok=True)
                self.assertIsNone(configured_backend(self.root))
                settings.write_text(json.dumps({"ai_backend": backend}))
                self.assertEqual(configured_backend(self.root), backend)

    def test_legacy_choice_requires_existing_install_and_no_explicit_choice(self):
        settings = self.root / "data/settings.json"
        settings.parent.mkdir()
        settings.write_text('{"tray_enabled":false}')
        self.config.write_text('{"ai_backend":"claude"}')
        self.assertIsNone(configured_backend(self.root))
        (self.root / "main.py").touch()
        (self.root / "installed_commit.txt").touch()
        for backend in (*BACKENDS, "api-openai", "api-000abcde"):
            with self.subTest(backend=backend):
                self.config.write_text(json.dumps({"ai_backend": backend}))
                self.assertEqual(configured_backend(self.root), None if backend == "none" else backend)
        self.config.write_text('{"ai_backend":"claude"}')
        for record in ({"ai_choice_pending": True}, {"ai_backend": None},
                       {"ai_backend": "codex"}, {"ai_backend": "claude", "ai_choice_pending": True}):
            settings.write_text(json.dumps(record))
            self.assertIsNone(configured_backend(self.root))
        settings.write_text('{"ai_backend":"none"}')
        self.assertEqual(configured_backend(self.root), "none")

    def test_configured_backend_ignores_missing_or_bad_config(self):
        self.assertIsNone(configured_backend(self.root / "missing"))
        self.assertIsNone(configured_backend(self.root))
        for content in (b'{', b'\xff', b'[]', b'{}', b'{"ai_backend":"other"}', b'{"ai_backend":["codex"]}'):
            with self.subTest(content=content):
                self.config.write_bytes(content)
                self.assertIsNone(configured_backend(self.root))
        with patch.object(Path, "read_text", side_effect=PermissionError):
            self.assertIsNone(configured_backend(self.root))

    def test_configured_backend_ignores_symlink(self):
        try:
            self.config.symlink_to(self.template)
        except OSError as error:
            self.skipTest(str(error))
        self.assertIsNone(configured_backend(self.root))

    def test_invalid_tray_choice_retries(self):
        with patch("builtins.input", side_effect=["invalid", "n"]):
            self.assertEqual(tray_choice(self.root, "ask", True), "off")

    def test_tray_choice_first_install_legacy_and_update(self):
        data = self.root / "data"
        for legacy in (False, True):
            if legacy:
                data.mkdir()
                (data / "settings.json").write_text('{"language":"ja"}', "utf-8")
            with self.subTest(legacy=legacy), patch("builtins.input", return_value="") as prompt:
                self.assertEqual(tray_choice(self.root, "ask", True), "on")
                prompt.assert_called_once()
                with self.assertRaisesRegex(ValueError, "--no-tray"):
                    tray_choice(self.root, "ask", False)
                self.assertEqual(tray_choice(self.root, "off", False), "off")
                self.assertEqual(data.exists(), legacy)
        for enabled in (False, True):
            settings = data / "settings.json"
            settings.write_text(json.dumps({"tray_enabled": enabled}), "utf-8")
            with patch("builtins.input", side_effect=AssertionError):
                for interactive in (False, True):
                    self.assertEqual(tray_choice(self.root, "ask", interactive), "on" if enabled else "off")
                self.assertEqual(tray_choice(self.root, "off" if enabled else "on", False),
                                 "off" if enabled else "on")

    def test_finish_launches_wizard_once_only_on_fresh_or_incomplete_upgrade(self):
        from swall import desktop, setupapi
        self.prepare()
        marker = self.root / "data/setup.json"
        marker.parent.mkdir(exist_ok=True)
        for mode, completed, ready, launch in (
                (None, False, False, False), ("fresh", False, True, True),
                ("upgrade", True, False, False), ("upgrade", False, True, True),
                ("upgrade", False, False, True)):
            if completed:
                marker.write_text('{"completed_at":"2026-12-01"}', "utf-8")
            else:
                marker.unlink(missing_ok=True)
            argv = ["install_snapshot.py", "--finish", str(self.root)]
            if mode:
                argv += ["--wizard", mode]
            with self.subTest(mode=mode, completed=completed, ready=ready), \
                    patch.object(sys, "argv", argv), patch.object(sys, "path", list(sys.path)), \
                    patch("install_snapshot.subprocess.run") as check, patch.object(desktop, "launch_setup") as spawn, \
                    patch.object(setupapi, "required_ready", return_value=ready) as probe:
                check.return_value.returncode = 1
                with self.assertRaises(ValueError):
                    main()
                spawn.assert_not_called()
                check.return_value.returncode = 0
                offset = self.output.tell()
                main()
                self.assertEqual(self.output.getvalue()[offset:].count("从 Dot Bridge 设置重新打开安装引导"), 1)
                if launch:
                    spawn.assert_called_once_with(marker.parent)
                else:
                    spawn.assert_not_called()
                probe.assert_not_called()

    def test_pending_none_disables_analysis_but_requires_wizard_choice(self):
        from install_snapshot import apply_install_backend
        from swall import backends, webui
        from swall.state import Store
        self.prepare("none")
        config = json.loads(self.config.read_text("utf-8"))
        store = Store(self.root / "data")
        api = webui.Api(config, store)
        with patch.object(api, "_available_targets", return_value=[]), patch.object(sys, "path", list(sys.path)):
            apply_install_backend(self.root, "none")
            self.assertEqual(backends.selection(config, store.data), ("none", ""))
            self.assertTrue(api.client_preferences()["choice_required"])
            self.assertTrue(api.client_set_backend("none", True)["ok"])
            apply_install_backend(self.root, "none")
            self.assertFalse(api.client_preferences()["choice_required"])

    def test_a_command_line_chosen_signed_out_is_installed_and_left_to_setup(self):
        # Not refused (signing in often comes after installing), not taken as confirmed either: the analysis
        # waits for Setup, where it can be signed in and chosen (backends.selectable refuses it signed out).
        from install_snapshot import apply_install_backend
        from swall import backends
        self.prepare("claude")
        data = self.root / "data"
        data.mkdir()
        for login, pending in ((False, True), (None, False), (True, False)):
            with self.subTest(login=login), patch.object(backends, "command_prefix", return_value=["claude"]), \
                    patch.object(tools, "probe", return_value=("2.1.0", login)), patch.object(sys, "path", list(sys.path)):
                before = self.output.tell()
                apply_install_backend(self.root, "claude", False)
                self.assertIs(backends.read_settings(data)["ai_choice_pending"], pending)
                self.assertEqual("Claude 还没登录" in self.output.getvalue()[before:], pending)
        with patch.object(tools, "probe") as probe, patch.object(sys, "path", list(sys.path)):
            apply_install_backend(self.root, "claude")          # an upgrade keeps what it has
            apply_install_backend(self.root, "none", False)
            apply_install_backend(self.root, "api-openai", False)
        probe.assert_not_called()

    def test_desktop_shortcut_choice_defaults_on_and_respects_a_deleted_shortcut(self):
        data = self.root / "data"
        settings = data / "settings.json"
        for legacy in (False, True):
            if legacy:
                data.mkdir()
                settings.write_text('{"tray_enabled":false}', "utf-8")
            with self.subTest(legacy=legacy):
                for missing in (False, True):
                    self.assertEqual(shortcut_choice(self.root, "auto", missing), "on")
        for saved, missing, expected in ((True, False, "on"), (True, True, "off"), (False, False, "off"),
                                         (False, True, "off")):
            settings.write_text(json.dumps({"desktop_shortcut": saved}), "utf-8")
            with self.subTest(saved=saved, missing=missing):
                self.assertEqual(shortcut_choice(self.root, "auto", missing), expected)
                for explicit in ("on", "off"):
                    self.assertEqual(shortcut_choice(self.root, explicit, missing), explicit)
        settings.write_text('{"desktop_shortcut":"yes"}', "utf-8")
        with self.assertRaisesRegex(ValueError, "desktop_shortcut"):
            shortcut_choice(self.root, "auto", False)
        self.assertEqual(shortcut_choice(self.root, "off", False), "off")

    def test_shortcut_helpers_read_missing_flag_and_change_only_their_key(self):
        settings = self.root / "data/settings.json"
        settings.parent.mkdir()
        settings.write_text('{"language":"ja","tray_enabled":false,"desktop_shortcut":true}', "utf-8")
        for flags, expected in (((), "on"), (("--missing",), "off")):
            self.output.seek(0)
            self.output.truncate()
            with patch.object(sys, "argv", ["install_snapshot.py", "--shortcut-choice", str(self.root), "auto", *flags]):
                main()
            self.assertEqual(self.output.getvalue(), expected + "\n")
        for value in ("off", "on"):
            with patch.object(sys, "argv", ["install_snapshot.py", "--shortcut-setting", str(self.root), value]), \
                    patch.object(sys, "path", list(sys.path)):
                main()
            self.assertEqual(json.loads(settings.read_text("utf-8")),
                             {"language": "ja", "tray_enabled": False, "desktop_shortcut": value == "on"})

    def test_setting_helper_changes_only_tray_preference(self):
        from install_snapshot import main
        settings = self.root / "data/settings.json"
        settings.parent.mkdir()
        settings.write_text('{"language":"ja","tray_enabled":false}', "utf-8")
        for value in ("on", "off"):
            with patch.object(sys, "argv", ["install_snapshot.py", "--tray-setting", str(self.root), value]), \
                    patch.object(sys, "path", list(sys.path)):
                main()
            self.assertEqual(json.loads(settings.read_text("utf-8")), {"language": "ja", "tray_enabled": value == "on"})

    def test_setup_language_is_saved_only_for_an_installation_without_one(self):
        from install_snapshot import apply_install_backend
        settings = self.root / "data/settings.json"
        settings.parent.mkdir()
        # An upgrade keeps the language already saved, including one chosen in the app; an invalid one is replaced.
        for saved, language, expected in ((None, "ja", "ja"), ('{"language":"en"}', "ja", "en"),
                                          ('{"language":"fr"}', "zh", "zh"), ('{"language":"ja"}', None, "ja"),
                                          (None, None, None)):
            with self.subTest(saved=saved, language=language), patch.object(sys, "path", list(sys.path)):
                if saved is None:
                    settings.unlink(missing_ok=True)
                else:
                    settings.write_text(saved, "utf-8")
                apply_install_backend(self.root, "none", None, language)
                self.assertEqual(json.loads(settings.read_text("utf-8")).get("language"), expected)
        # --finish --language, as install_windows.ps1 and install_mac.sh pass it: anything unrecognised is English.
        self.prepare()
        for given, expected in (("zhCN", "zh"), ("JA-jp", "ja"), ("en", "en"), ("fr", "en")):
            settings.unlink(missing_ok=True)
            argv = ["install_snapshot.py", "--finish", str(self.root), "--check-only", "--language", given]
            with self.subTest(given=given), patch.object(sys, "argv", argv), patch.object(sys, "path", list(sys.path)), \
                    patch("install_snapshot.subprocess.run") as check:
                check.return_value.returncode = 0
                main()
                self.assertEqual(json.loads(settings.read_text("utf-8"))["language"], expected)
        # design U11: a first install on macOS (--first-install) without --language saves the system's display
        # language as the installation's own Python reads it; a language given, or one saved already, comes first.
        import install_snapshot
        for flags, saved, expected in ((["--first-install"], None, "ja"), (["--first-install", "--language", "en"], None,
                                       "en"), (["--first-install"], '{"language":"zh"}', "zh"), ([], None, None)):
            if saved is None:
                settings.unlink(missing_ok=True)
            else:
                settings.write_text(saved, "utf-8")
            argv = ["install_snapshot.py", "--finish", str(self.root), "--check-only", *flags]
            with self.subTest(flags=flags, saved=saved), patch.object(sys, "argv", argv), \
                    patch.object(sys, "path", list(sys.path)), patch("install_snapshot.subprocess.run") as run:
                run.return_value.returncode = 0
                run.return_value.stdout = b"ja\n"
                main()
                self.assertEqual(json.loads(settings.read_text("utf-8")).get("language"), expected)
                asked = [c for c in run.call_args_list if "system_language" in " ".join(map(str, c.args[0]))]
                self.assertEqual(len(asked), int(flags == ["--first-install"]))
                if asked:
                    self.assertEqual(asked[0].args[0][0], str(install_snapshot.venv_python(self.root)))
        # The installation's Python cannot say: the installer's own reading.
        with patch("install_snapshot.subprocess.run", side_effect=OSError("no venv")), \
                patch.object(install_snapshot, "_system_language", return_value="ja_JP"):
            self.assertEqual(install_snapshot._first_language(self.root), "ja")

    def test_installer_messages_follow_dotbridge_lang_then_the_saved_language_then_the_system(self):
        import install_snapshot
        settings = self.root / "data/settings.json"
        settings.parent.mkdir()
        argv = ["install_snapshot.py", "--shortcut-choice", str(self.root), "auto"]
        texts = {"zh": "必须为布尔值", "en": "must be true or false", "ja": "true か false にしてください"}
        for lang, saved, system, chosen in (("en", "ja", "zh_CN", "en"), ("ja_JP", "zh", "en_US", "ja"),
                                            (None, "ja", "zh_CN", "ja"), (None, "zh", "ja", "zh"),
                                            (None, "fr", "ja_JP", "ja"), (None, None, "Chinese (Simplified)_China", "zh"),
                                            (None, None, "fr_FR", "en"), ("", None, "en", "en")):
            values = dict(desktop_shortcut="yes", **({"language": saved} if saved else {}))
            settings.write_text(json.dumps(values), "utf-8")
            with self.subTest(lang=lang, saved=saved, system=system), patch.dict(os.environ), \
                    patch.object(sys, "argv", argv), patch.object(install_snapshot, "_system_language", return_value=system), \
                    patch.object(install_snapshot, "_command_line", True):
                if lang is None:
                    os.environ.pop("DOTBRIDGE_LANG", None)
                else:
                    os.environ["DOTBRIDGE_LANG"] = lang
                with self.assertRaises(ValueError) as caught:
                    main()
                self.assertIn(texts[chosen], str(caught.exception))
        # Only a plain data folder is read: through a link (a junction on Windows) the saved language is skipped,
        # while the same settings in a plain folder were read above.
        target = self.root / "linked data"
        settings.parent.rename(target)
        (target / "settings.json").write_text(json.dumps({"desktop_shortcut": "yes", "language": "ja"}), "utf-8")
        if os.name == "nt":
            subprocess.run(["cmd", "/c", "mklink", "/J", str(settings.parent), str(target)], check=True,
                           capture_output=True)
        else:
            settings.parent.symlink_to(target, target_is_directory=True)
        self.addCleanup(os.rmdir if os.name == "nt" else os.unlink, settings.parent)
        with patch.dict(os.environ), patch.object(sys, "argv", argv), \
                patch.object(install_snapshot, "_system_language", return_value="zh_CN"), \
                patch.object(install_snapshot, "_command_line", True):
            os.environ.pop("DOTBRIDGE_LANG", None)
            with self.assertRaises(ValueError) as caught:
                main()
            self.assertIn(texts["zh"], str(caught.exception))

    def test_mac_entry_uses_installed_python_and_shipped_vase_icon(self):
        root = self.root / "Dot Bridge's wall & tools"
        app = self.root / "Dot Bridge.app"
        build_dotbridge_app(root, app)
        contents = app / "Contents"
        info = plistlib.loads((contents / "Info.plist").read_bytes())
        self.assertIs(info["LSUIElement"], True)
        self.assertEqual(info["CFBundleName"], "Dot Bridge")
        self.assertEqual(info["CFBundleIdentifier"], "com.rabbitdobi.groupchatsafetywall.dotbridge")
        script = contents / "MacOS" / info["CFBundleExecutable"]
        self.assertEqual(shlex.split(script.read_text("utf-8").splitlines()[1]),
                         ["exec", str(root / "venv/bin/python"), "-I", str(root / "main.py"), "open"])
        if os.name != "nt":
            self.assertTrue(os.access(script, os.X_OK))
        icon = (contents / "Resources" / info["CFBundleIconFile"]).read_bytes()
        self.assertEqual(struct.unpack_from(">4sI4sI", icon), (b"icns", len(icon), b"ic08", len(icon) - 8))
        self.assertEqual(icon[16:24], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(struct.unpack_from(">II", icon, 32), (256, 256))
        self.assertIn(icon[16:], (Path(__file__).resolve().parents[1] / "swall/web/app.ico").read_bytes())

    def test_first_install_each_backend_from_template(self):
        self.assertEqual(self.example["repos"], [])
        with (patch("install_snapshot.shutil.which", return_value=None),
              patch("install_snapshot.subprocess.check_output", side_effect=AssertionError),
              contextlib.redirect_stderr(io.StringIO())):
            for backend in (*BACKENDS, "api-openai", "api-000abcde"):
                with self.subTest(backend=backend):
                    self.prepare(backend)
                    data = json.loads(self.config.read_text("utf-8"))
                    self.assertEqual(data["repos"], [])
                    self.assertEqual(data["ai_backend"], backend)
                    self.config.unlink()

    def test_update_stages_only_backend_preserving_local_fields(self):
        local = {"repos": [{"me": "Alice", "github": "local/chat", "path": str(self.repo)}],
                 "codex_path": "custom-missing", "extra": [1, None]}
        self.config.write_text(json.dumps(local, ensure_ascii=False), encoding="utf-8-sig")
        staged = self.root / "staged.json"
        error = io.StringIO()
        with patch("install_snapshot.shutil.which", return_value=None), contextlib.redirect_stderr(error):
            prepare_config(self.root, self.template, "codex", staged)
        self.assertNotIn("登录", error.getvalue())  # Preserve the explicit path for self-test.
        self.assertEqual(json.loads(staged.read_text("utf-8")), dict(local, ai_backend="codex"))
        self.assertEqual(json.loads(self.config.read_text("utf-8-sig")), local)

    def test_preview_does_not_create_config_or_settings_or_prompt(self):
        with (patch("install_snapshot.find_program", return_value=None),
              patch("install_snapshot.sys.stdin.isatty", return_value=True),
              patch("builtins.input", side_effect=AssertionError),
              patch("install_snapshot.subprocess.run", side_effect=AssertionError)):
            self.prepare(preview=True)
        self.assertFalse(self.config.exists())
        self.assertFalse(self.settings.parent.exists())
        self.assertIn("添加群组", self.output.getvalue())
        self.assertNotIn("session-report", self.output.getvalue())

    def test_detection_uses_existing_configured_executable(self):
        command = self.root / ("custom.exe" if os.name == "nt" else "custom")
        command.touch(mode=0o700)
        error = io.StringIO()
        with contextlib.redirect_stderr(error):
            warn_if_missing({"claude_path": str(command)}, "claude", self.root, str(self.root))
        self.assertEqual(error.getvalue(), "")

    def test_available_backends_are_those_the_installation_would_find(self):
        suffix = ".exe" if os.name == "nt" else ""
        with patch.object(Path, "home", return_value=self.root), patch.dict(os.environ, LOCALAPPDATA=str(self.root)), \
                patch.dict(tools.CLI_FALLBACKS["agy"], darwin=("~/.local/bin/agy", str(self.root / "none"))):
            self.assertEqual(available_backends(self.root, str(self.root)), [])
            (self.root / ("codex" + suffix)).touch(mode=0o700)
            self.assertEqual(available_backends(self.root, str(self.root)), ["codex"])
            custom = self.root / ("custom" + suffix)
            custom.touch(mode=0o700)
            self.config.write_text(json.dumps(dict(claude_path=str(custom))), "utf-8")
            self.assertEqual(available_backends(self.root, str(self.root)), ["claude", "codex"])
            for broken in ("{", "[]"):
                self.config.write_text(broken, "utf-8")
                self.assertEqual(available_backends(self.root, str(self.root)), ["codex"])

    def test_available_backends_command_prints_id_and_label_per_line(self):
        # upstream review S-1: what the install scripts number, one "id label" line each in ASCII, the labels those
        # Dot Bridge shows (backends.LABELS: the installer keeps no table of its own, S-3).
        from swall import backends
        suffix = ".exe" if os.name == "nt" else ""
        folder = self.root / "bin"
        folder.mkdir()
        for name in ("agy", "claude"):
            (folder / (name + suffix)).touch(mode=0o700)
        home = self.root / "home"
        home.mkdir()
        result = subprocess.run([sys.executable, "-IB", str(Path(__file__).resolve().parents[1] / "install_snapshot.py"),
                                 "--available-backends", str(self.root), "--search-path", str(folder)],
                                capture_output=True, timeout=60,
                                env=dict(os.environ, HOME=str(home), USERPROFILE=str(home), LOCALAPPDATA=str(home)))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.decode("ascii").splitlines(), ["claude Claude", "agy Antigravity"])
        self.assertEqual(result.stdout.decode("ascii").splitlines(), [f"{b} {backends.LABELS[b]}" for b in ("claude", "agy")])
        import install_snapshot
        self.assertFalse(hasattr(install_snapshot, "CLI_LABELS"))

    @unittest.skipUnless(os.name == "nt", "Windows wrappers")
    def test_a_wrapper_dot_bridge_refuses_is_not_detected(self):
        # upstream review S-2: on Windows a .cmd or .bat wrapper is not offered (Dot Bridge refuses to start it), nor
        # does one earlier on PATH hide the program after it; detected is what backends.command_prefix starts.
        from swall import backends
        wrappers, programs = self.root / "wrappers", self.root / "programs"
        for folder in (wrappers, programs):
            folder.mkdir()
        (wrappers / "claude.cmd").write_text("@exit /b 0\r\n", "ascii")
        (wrappers / "agy.bat").write_text("@exit /b 0\r\n", "ascii")
        search = os.pathsep.join(map(str, (wrappers, programs)))
        with patch.object(Path, "home", return_value=self.root), patch.dict(os.environ, LOCALAPPDATA=str(self.root)):
            self.assertEqual(available_backends(self.root, search), [])
            with self.assertRaises(ValueError):
                backends.command_prefix({"claude_path": str(wrappers / "claude.cmd")}, "claude")
            (programs / "claude.exe").touch()
            self.assertEqual(available_backends(self.root, search), ["claude"])
            config = {}
            warn_if_missing(config, "claude", self.root, search)
            # shutil.which spells the extension as PATHEXT does (.EXE): the same file.
            self.assertEqual(os.path.normcase(config["claude_path"]), os.path.normcase(str(programs / "claude.exe")))

    def test_agy_in_default_user_directory_outside_path(self):
        binary = self.root / ("agy/bin/agy.exe" if os.name == "nt" else ".local/bin/agy")
        binary.parent.mkdir(parents=True)
        binary.touch(mode=0o700)
        error = io.StringIO()
        with (patch.dict(os.environ, LOCALAPPDATA=str(self.root)),
              patch.object(Path, "home", return_value=self.root),
              contextlib.redirect_stderr(error)):
            warn_if_missing({}, "agy", self.root, str(self.root))
        self.assertEqual(error.getvalue(), "")

    @unittest.skipIf(os.name == "nt", "macOS fallback")
    def test_agy_in_mac_gemini_app_helper_outside_path(self):
        binary = self.root / "Gemini.app/Contents/Helpers/agy"
        binary.parent.mkdir(parents=True)
        binary.touch(mode=0o700)
        error = io.StringIO()
        with (patch("install_snapshot.sys.platform", "darwin"),
              patch.dict(tools.CLI_FALLBACKS["agy"], darwin=("~/.local/bin/agy", str(binary))),
              patch.object(Path, "home", return_value=self.root),
              contextlib.redirect_stderr(error)):
            warn_if_missing({}, "agy", self.root, str(self.root))
        self.assertEqual(error.getvalue(), "")

    def test_malformed_config_or_bad_backend_leaves_file_intact(self):
        for backend, original in [("other", b"{}"), ("codex", b"[]"), ("agy", b"{")]:
            with self.subTest(backend=backend, original=original):
                self.config.write_bytes(original)
                with self.assertRaises(ValueError):
                    prepare_config(self.root, self.template, backend, self.config)
                self.assertEqual(self.config.read_bytes(), original)

    def test_legacy_template_cannot_seed_or_replace_a_group(self):
        sample = dict(me="Alice", github="example/cloud", path=str(self.root / "missing"), branch="stable")
        self.template.write_text(json.dumps(dict(self.example, repos=[sample])), "utf-8")
        with patch("install_snapshot.warn_if_missing"):
            self.prepare()
            self.assertEqual(json.loads(self.config.read_text("utf-8"))["repos"], [])
            local = [sample, dict(me="Bob", github="example/sky", path=str(self.repo), scope="bridge")]
            self.config.write_text(json.dumps(dict(self.example, repos=local)), "utf-8")
            self.prepare()
            self.assertEqual(json.loads(self.config.read_text("utf-8"))["repos"], local)

    def test_install_selftest_checks_program_without_git_or_group_state(self):
        from swall.scan import install_selftest
        from swall.state import Store

        store = Store(self.root / "data")
        config = dict(self.example, claude_path=sys.executable, gh_path=sys.executable)
        with (patch("swall.scan.Git", side_effect=AssertionError),
              patch.object(store, "read", side_effect=AssertionError),
              patch.dict(sys.modules, webview=object()),
              patch.object(sys, "prefix", str(self.root / "venv"))):
            lines, ok = install_selftest(config, store)
            self.assertTrue(ok, lines)
            lines, ok = install_selftest(dict(config, gh_path=str(self.root / "missing")), store)
            self.assertFalse(ok)
            self.assertIn("gh 检查失败", "\n".join(lines))
            config.pop("gh_path")
            config["ai_backend"] = "none"
            with patch("swall.scan.gh_command", side_effect=FileNotFoundError):
                lines, ok = install_selftest(config, store)
                self.assertTrue(ok, lines)
                self.assertIn("安装引导", "\n".join(lines))
            with patch("swall.scan.gh_command", side_effect=PermissionError):
                self.assertFalse(install_selftest(config, store)[1])

    def test_install_selftest_speaks_the_installers_language(self):
        from swall import scan
        from swall.state import Store

        sha = "a" * 40
        store = Store(self.root / "data")
        repos = [dict(name=name, path=name, branch="main", me="Pal") for name in ("in", "out", "bad", "new")]
        records = {name: dict(approved_sha=sha) for name in ("in", "out", "bad")}
        git = lambda path, **_: Mock(contracts=Mock(side_effect=OSError) if path == "bad" else Mock(return_value=path.encode()))
        config = dict(self.example, claude_path=sys.executable, gh_path=sys.executable, repos=repos)
        missing = dict(config, repos=[])
        missing.pop("gh_path")
        missing.pop("codex_path", None)

        def outputs(lang):
            out = []
            with (patch("swall.scan.Git", side_effect=git), patch.object(store, "read", return_value=dict(repos=records)),
                  patch("swall.scan.group_key", side_effect=lambda repo: repo["name"]),
                  patch("swall.scan.Membership", side_effect=lambda text: Mock(active={"Pal"} if text == "in" else set())),
                  patch.dict(sys.modules, webview=object())):
                out += scan.install_selftest(dict(config, ai_backend="claude"), store, lang)[0]
                with patch.object(sys, "prefix", str(self.root / "venv")):
                    out += scan.install_selftest(dict(config, repos=[], ai_backend="none"), store, lang)[0]
                    out += scan.install_selftest(dict(config, repos=[], ai_backend="api-openai"), store, lang)[0]
                with patch("swall.scan.gh_command", side_effect=FileNotFoundError), \
                        patch("swall.backends.command_prefix", side_effect=ValueError("x") ) as prefix:
                    prefix.side_effect.__cause__ = FileNotFoundError()
                    out += scan.install_selftest(dict(missing, ai_backend="codex"), store, lang)[0]
                with patch("swall.scan.gh_command", side_effect=PermissionError("denied")):
                    out += scan.install_selftest(config, store, lang)[0]
            with patch.dict(sys.modules, webview=None):
                out += scan.install_selftest(dict(config, repos=[], ai_backend="none"), store, lang)[0]
            return out
        zh, en, ja = (outputs(lang) for lang in ("zh", "en", "ja"))
        self.assertEqual(len(zh), len(en))
        self.assertEqual(len(zh), len(ja))
        for text in ("venv 检查通过", "未使用本安装的 venv", "已加入", "本人不在活跃成员名单中", "无法读取已审名单", "尚无匹配的已审基准",
                     "尚未安装 gh", "gh 检查失败：denied", "codex 尚未安装", "不使用 AI 分析", "pywebview 导入通过", "pywebview 导入失败"):
            self.assertTrue(any(text in line for line in zh), text)
        self.assertEqual([line for line in en if re.search("[\u3400-\u9fff，。：]", line)], [])
        same = [line for line, other in zip(zh, ja) if line == other]
        self.assertEqual([line for line in same if not line.startswith("Python ")], [])

    def test_clean_wizard_provisions_all_backends_but_bad_paths_fail(self):
        from main import validate_config
        from swall.scan import install_selftest
        from swall.state import Store
        store = Store(self.root / "data")
        with (patch.dict(sys.modules, webview=object()), patch.object(sys, "prefix", str(self.root / "venv")),
              patch("swall.scan.gh_command", side_effect=FileNotFoundError),
              patch("install_snapshot.shutil.which", return_value=None),
              patch("pathlib.Path.home", return_value=self.root),
              patch.dict(os.environ, LOCALAPPDATA=str(self.root)),
              patch("swall.backends.resolve_executable", side_effect=FileNotFoundError),
              patch("swall.backends.locate_codex_shim", side_effect=FileNotFoundError)):
            for backend in (*BACKENDS, "api-openai", "api-000abcde"):
                self.config.unlink(missing_ok=True)
                self.prepare(backend)
                config = json.loads(self.config.read_text("utf-8"))
                validate_config(config)
                lines, ok = install_selftest(config, store)
                self.assertTrue(ok, lines)
                self.assertIn("安装引导", str(lines))
                if backend in ("claude", "codex", "agy"):
                    config[backend + "_path"] = "missing"
                    self.assertFalse(install_selftest(config, store)[1])
                    config[backend + "_path"] = ""
                    with self.assertRaises(ValueError):
                        validate_config(config)

    def test_install_selftest_matches_legacy_and_current_keys_without_migrating(self):
        from swall.scan import install_selftest
        from swall.state import Store

        store = Store(self.root / "data")
        store.data.mkdir()
        repos = [dict(name="Cloud", github="example/cloud", path=str(self.repo), me="Alice", branch="stable"),
                 dict(github="example/rain", path=str(self.root / "rain"), me="Bob", branch="dev"),
                 dict(github="example/wind", path=str(self.root / "wind"), me="Bob", branch="next")]
        records = {"Cloud": dict(approved_sha="a" * 40), "example/rain": dict(approved_sha="b" * 40),
                   "example/wind": dict(approved_sha="c" * 40, scan_inputs={"branch": "old"})}
        store.path.write_text(json.dumps({"repos": records}), "utf-8")
        config = dict(self.example, repos=repos, claude_path=sys.executable, gh_path=sys.executable)
        with (patch("swall.scan.Git") as git, patch.dict(sys.modules, webview=object()),
              patch.object(sys, "prefix", str(self.root / "venv"))):
            git.return_value.contracts.return_value = (
                "## 成员名单\n| 名字 | 平台 |\n| --- | --- |\n| Alice | Desktop |\n| Bob | 已退出 |\n"
            ).encode()
            lines, ok = install_selftest(config, store)
        self.assertTrue(ok, lines)
        self.assertEqual([call.args[0] for call in git.call_args_list], [r["path"] for r in repos[:2]])
        self.assertEqual([call.args[0] for call in git.return_value.contracts.call_args_list], ["a" * 40, "b" * 40])
        git.return_value.fetch.assert_not_called()
        git.return_value.pin.assert_not_called()
        self.assertIn("本人不在活跃成员名单中", "\n".join(lines))
        self.assertEqual(json.loads(store.path.read_text("utf-8")), {"repos": records})

    def test_gh_is_recorded_with_its_full_path(self):
        # 计划任务、LaunchAgent 和卸载脚本的 PATH 比终端短，config 里只写 gh 会找不到。
        gh = self.root / ("gh.exe" if os.name == "nt" else "gh")
        gh.touch(mode=0o700)
        data = {"repos": [{"path": str(self.repo), "me": "Alice", "github": "org/chat"}]}
        self.config.write_text(json.dumps(data), "utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            self.prepare()
        self.assertEqual(Path(json.loads(self.config.read_text("utf-8"))["gh_path"]), gh)
        self.assertIn("gh_path", self.output.getvalue())
        # 自己填过的路径不动。
        data["gh_path"] = "my-own-gh"
        self.config.write_text(json.dumps(data), "utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            self.prepare()
        self.assertEqual(json.loads(self.config.read_text("utf-8"))["gh_path"], "my-own-gh")

    @unittest.skipIf(os.name == "nt", "creating symlinks needs extra rights on Windows")
    def test_gh_symlink_is_kept_so_upgrades_do_not_break_it(self):
        real = self.root / "Cellar" / "gh" / "2.0" / "bin" / "gh"
        real.parent.mkdir(parents=True)
        real.touch(mode=0o700)
        link = self.root / "gh"
        link.symlink_to(real)
        self.config.write_text(json.dumps({"repos": [{"path": str(self.repo), "me": "Alice",
                                                      "github": "org/chat"}]}), "utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            self.prepare()
        self.assertEqual(json.loads(self.config.read_text("utf-8"))["gh_path"], str(link))

    def old_install(self):
        destination, stage, backup = (self.root / name for name in ("install", "stage", "backup"))
        release = self.release
        for folder in (release / "docs" / "nested", destination / "swall", stage / "swall", backup):
            folder.mkdir(parents=True)
        for name in ("main.py", "swall/__init__.py", "swall/web/index.html", "config.example.json",
                     "requirements-ui.txt", "requirements-ui-build.txt", "install_venv.py", "install_windows.ps1"):
            path = release / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        for script in ("install_snapshot.py", "uninstall_windows.ps1"):
            (release / script).touch()
        shutil.copytree(Path(__file__).resolve().parents[1] / "bridge-template", release / "bridge-template")
        (release / "config.example.json").write_text(json.dumps(self.example), "utf-8")
        (release / "SPEC.md").write_bytes(b"spec")
        (release / "docs" / "nested" / "old.md").write_bytes(b"old\n")
        (release / "docs" / "edited.md").write_bytes(b"before\n")
        shutil.copytree(release, destination, dirs_exist_ok=True)
        (self.repo / ".gitattributes").write_bytes(b"*.md text eol=crlf\n")
        (destination / "docs" / "nested" / "old.md").write_bytes(b"old\r\n")
        (destination / "docs" / "edited.md").write_bytes(b"before\r\n")
        git = ["git", "-C", str(self.repo), "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false",
               "-c", "user.name=Tester", "-c", "user.email=test@example.invalid"]
        subprocess.run([*git, "init", "-q"], check=True)
        subprocess.run([*git, "add", "."], check=True)
        subprocess.run([*git, "commit", "-qm", "previous release"], check=True)
        (destination / "installed_commit.txt").write_bytes(subprocess.check_output([*git, "rev-parse", "HEAD"]))
        (release / "docs" / "nested" / "old.md").write_bytes(b"new release")
        subprocess.run([*git, "commit", "-qam", "next release"], check=True)
        (destination / "swall" / "old.py").write_text("old", "utf-8")
        (stage / "swall" / "new.py").write_text("new", "utf-8")
        return destination, stage, backup

    def test_install_accepts_retired_names_in_unmarked_legacy_directory(self):
        destination, _, _ = self.old_install()
        with patch("install_snapshot.prepare_config") as prepare:
            install(self.release, destination, "HEAD", True)
        prepare.assert_called_once()

    def test_install_requires_both_v2_pages_after_old_frontend_is_retired(self):
        destination, _, _ = self.old_install()
        web = self.release / "swall/web"
        (web / "index.html").unlink()
        pages = web / "v2"
        pages.mkdir()
        git = ["git", "-C", str(self.repo), "-c", "user.name=Tester", "-c", "user.email=test@example.invalid"]
        for name in ("drawer.html", "chat.html"):
            (pages / name).touch()
            subprocess.run([*git, "add", "-A", str(web)], check=True)
            subprocess.run([*git, "commit", "-qm", "fixture page"], check=True)
            if name == "drawer.html":
                with self.assertRaisesRegex(ValueError, "chat.html"):
                    install(self.release, destination, "HEAD", True)
            else:
                with patch("install_snapshot.prepare_config") as prepare:
                    install(self.release, destination, "HEAD", True)
                prepare.assert_called_once()

    def test_snapshot_uses_pinned_blobs_and_excludes_committed_and_untracked_caches(self):
        self.old_install()
        release = self.release
        tray = release / "swall/tray"
        cached = tray / "__pycache__"
        cached.mkdir(parents=True)
        (tray / "core.py").write_bytes(b"# reviewed")
        (cached / "core.cpython-314.pyc").write_bytes(b"tracked cache")
        (tray / "orphan.pyc").write_bytes(b"tracked legacy bytecode")
        git = ["git", "-C", str(self.repo), "-c", "user.name=Tester", "-c", "user.email=test@example.invalid"]
        subprocess.run([*git, "add", "-f", str(tray)], check=True)
        subprocess.run([*git, "commit", "-qm", "reviewed with accidental cache"], check=True)
        sha = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
        (tray / "core.py").write_bytes(b"# newer head")
        subprocess.run([*git, "commit", "-qam", "newer release"], check=True)
        (tray / "core.py").write_bytes(b"# dirty worktree")
        (tray / "local-only.txt").touch()
        (cached / "local.pyc").touch()
        staged = self.root / "mac-stage"
        staged.mkdir()
        stage_mac_release(self.repo, sha, release, staged, ["swall"])
        self.assertEqual([p.name for p in (staged / "swall/tray").iterdir()], ["core.py"])
        self.assertEqual((staged / "swall/tray/core.py").read_bytes(), b"# reviewed")
        dest = self.root / "new-install"
        with patch("install_snapshot.prepare_config"):
            # The fixture's reviewed install_venv.py is empty. Exercise the real
            # publish path on Windows, where the exclusive install lock is supported.
            install(self.release, dest, sha, dry_run=os.name != "nt")
        if os.name == "nt":
            self.assertEqual((dest / "installed_commit.txt").read_text("ascii").strip(), sha)
            self.assertEqual([p.name for p in (dest / "swall/tray").iterdir()], ["core.py"])
            self.assertEqual((dest / "swall/tray/core.py").read_bytes(), b"# reviewed")
        plan = self.output.getvalue()
        self.assertIn("复制 " + str(Path("swall/tray/core.py")), plan)
        for name in ("__pycache__", ".pyc", "local-only.txt"):
            self.assertNotIn(name, plan)

    @unittest.skipUnless(os.name == "nt", "Windows snapshot update and venv lock")
    def test_reviewed_snapshot_stops_owned_windows_before_publishing_even_with_reused_venv(self):
        destination, _, _ = self.old_install()
        with self.assertRaisesRegex(ValueError, "Dot Bridge"):
            install(self.release, destination, "HEAD", True, desktop=True)
        helper = self.release / "swall/tray/startup_windows.ps1"
        helper.parent.mkdir()
        helper.write_text("# reviewed helper", "utf-8")
        git = ["git", "-C", str(self.repo), "-c", "user.name=Tester", "-c", "user.email=test@example.invalid"]
        subprocess.run([*git, "add", str(helper)], check=True)
        subprocess.run([*git, "commit", "-qm", "tray release"], check=True)
        calls, languages = [], []
        native_run = subprocess.run
        stop_fails = False

        def run(argv, **kwargs):
            if "prepare" in argv:
                self.assertEqual(argv[-4:], ["-Operation", "prepare", "-Root", str(destination)])
                staged = Path(argv[argv.index("-File") + 1])
                self.assertTrue(staged.is_relative_to(destination))
                self.assertEqual(staged.read_text("utf-8"), "# reviewed helper")
                calls.append("stop tray")
            elif "close-review" in argv:
                self.assertEqual(argv[-4:], ["-Operation", "close-review", "-Root", str(destination)])
                self.assertEqual(Path(argv[argv.index("-File") + 1]),
                                 Path(__file__).resolve().parents[1] / "swall/tray/startup_windows.ps1")
                self.assertTrue(kwargs["check"])
                calls.append("stop review")
                if stop_fails:
                    raise subprocess.CalledProcessError(1, argv)
            elif "--restore" in argv:
                calls.append("restore")
            elif "--backup" in argv:
                self.assertEqual(kwargs["env"]["SAFETY_WALL_CLOSE_REVIEW"], "1")
                languages.append(kwargs["env"]["DOTBRIDGE_LANG"])
                calls.append("provision")
            else:
                return native_run(argv, **kwargs)
            return subprocess.CompletedProcess(argv, 0)

        with (
            patch("install_snapshot.prepare_config"),
            patch("install_snapshot.publish", side_effect=lambda *args: calls.append("publish")),
            patch("install_snapshot.subprocess.run", side_effect=run),
        ):
            for desktop in (True, False):
                with self.subTest(desktop=desktop):
                    calls.clear()
                    install(self.release, destination, "HEAD", True, desktop=desktop)
                    self.assertIn("替换程序文件前，停止本安装的审核窗口和 WebView2", self.output.getvalue())
                    self.assertEqual(calls, [])
                    install(self.release, destination, "HEAD", False, desktop=desktop)
                    expected = ["stop tray"] if desktop else []
                    self.assertEqual(calls, expected + ["provision", "stop review", "publish"])
            # Run by hand, without the install script that sets DOTBRIDGE_LANG: install_venv.py speaks the language
            # this installer chose.
            with patch.dict(os.environ), patch("install_snapshot._command_line", True), \
                    patch("install_snapshot._saved_language", "ja"):
                os.environ.pop("DOTBRIDGE_LANG", None)
                install(self.release, destination, "HEAD", False)
            self.assertEqual(languages[-1], "ja")
            stop_fails = True
            calls.clear()
            with self.assertRaises(subprocess.CalledProcessError):
                install(self.release, destination, "HEAD", False, desktop=True)
            self.assertEqual(calls, ["stop tray", "provision", "stop review", "restore"])

    def check_junction(self, relative, filename, expected):
        import _winapi
        destination, stage, backup = self.old_install()
        junction = destination / relative
        outside = self.root / "outside"
        junction.rename(outside)
        _winapi.CreateJunction(str(outside), str(junction))
        publish(stage, destination, backup, self.repo, self.prefix)
        self.assertEqual((outside / filename).read_bytes(), expected)
        self.assertTrue(junction.samefile(outside))
        self.assertFalse((destination / "SPEC.md").exists())

    @unittest.skipUnless(os.name == "nt", "Windows directory junction")
    def test_retirement_skips_docs_junction(self):
        self.check_junction("docs", "edited.md", b"before\r\n")

    @unittest.skipUnless(os.name == "nt", "Windows directory junction")
    def test_retirement_skips_nested_junction(self):
        self.check_junction("docs/nested", "old.md", b"old\r\n")

    def test_update_retires_docs_left_by_old_installs(self):
        destination, stage, backup = self.old_install()
        docs = destination / "docs"
        (destination / "data").mkdir()
        (docs / "mine.md").write_bytes(b"personal notes")
        (docs / "edited.md").write_bytes(b"before\n")  # Local line-ending edit.
        publish(stage, destination, backup, self.repo, self.prefix)
        self.assertFalse((destination / "SPEC.md").exists())
        self.assertTrue((destination / "data").is_dir())
        self.assertFalse((docs / "nested").exists())
        self.assertEqual((docs / "mine.md").read_bytes(), b"personal notes")
        self.assertEqual((docs / "edited.md").read_bytes(), b"before\n")
        self.assertEqual([p.name for p in (destination / "swall").iterdir()], ["new.py"])

    def test_retirement_preserves_same_length_edit(self):
        destination, stage, backup = self.old_install()
        edited = destination / "docs/edited.md"
        self.assertEqual(edited.read_bytes(), b"before\r\n")
        edited.write_bytes(b"BEFORE\r\n")
        publish(stage, destination, backup, self.repo, self.prefix)
        self.assertEqual(edited.read_bytes(), b"BEFORE\r\n")
        self.assertFalse((destination / "SPEC.md").exists())

    def test_update_keeps_docs_when_previous_commit_is_missing(self):
        destination, stage, backup = self.old_install()
        (destination / "installed_commit.txt").write_text("0" * 40, "ascii")
        publish(stage, destination, backup, self.repo, self.prefix)
        self.assertEqual((destination / "SPEC.md").read_bytes(), b"spec")
        self.assertEqual((destination / "docs" / "nested" / "old.md").read_bytes(), b"old\r\n")

    def test_failed_update_puts_retired_docs_back(self):
        destination, stage, backup = self.old_install()
        rename = Path.rename

        def locked(source, target):
            if Path(source).parent == stage:
                raise PermissionError("locked")
            return rename(source, target)
        with patch.object(Path, "rename", locked), self.assertRaises(OSError):
            publish(stage, destination, backup, self.repo, self.prefix)
        self.assertEqual((destination / "SPEC.md").read_bytes(), b"spec")
        self.assertEqual((destination / "docs" / "nested" / "old.md").read_bytes(), b"old\r\n")
        self.assertEqual((destination / "swall" / "old.py").read_text("utf-8"), "old")

    def test_windows_install_marker_names_its_own_directory(self):
        self.assertEqual(marker_text(self.root).splitlines(), [MARKER_HEAD, str(self.root)])
        self.assertEqual(MARKER, ".safety-wall-install")

    def test_find_only_selected_cli_and_keep_custom_executable(self):
        custom = self.root / ("mycli.exe" if os.name == "nt" else "mycli")
        default = self.root / ("codex.exe" if os.name == "nt" else "codex")
        for path in (custom, default):
            path.touch(mode=0o700)
        data = {"repos": [{"path": str(self.root / "missing"), "me": "Bob", "github": "org/chat"}],
                "codex_path": "invalid-path", "agy_path": "other-custom"}
        self.config.write_text(json.dumps(data), "utf-8")
        self.prepare("codex")
        data = json.loads(self.config.read_text("utf-8"))
        self.assertEqual(data["codex_path"], "invalid-path")
        self.assertEqual(data["agy_path"], "other-custom")
        self.assertEqual(data["repos"][0]["path"], str(self.root / "missing"))
        data["codex_path"] = str(custom)
        self.config.write_text(json.dumps(data), "utf-8")
        self.prepare("codex")
        self.assertEqual(json.loads(self.config.read_text("utf-8")), data)

    def want(self, *folders):
        """These folders get the hook from the installer (swall.hooks.sync), as folders linked while Claude was the
        backend, and taken out by an uninstall that kept the files, get it back: recorded so, whatever was recorded."""
        path = self.root / "data/hook_folders.json"
        rows = json.loads(path.read_text("utf-8"))["folders"] if path.exists() else []
        rows = [row for row in rows if row["folder"] not in {str(folder) for folder in folders}]
        rows += [dict(folder=str(folder), group=None, roots=[], exclude=None, lines=[], on=True, merged=False)
                 for folder in folders]
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({"folders": rows}), "utf-8")

    def finish(self, backend="claude", me="Alice", *, preview=False, selftest_code=0):
        data = {"repos": [{"me": me, "workdir": str(self.repo), "path": str(self.root / "clone")}],
                "ai_backend": backend}
        if backend == "claude":
            self.want(self.repo)
        with patch("install_snapshot.subprocess.run") as run:
            run.return_value.returncode = selftest_code
            report_setup(self.root, data, preview=preview)
            if preview:
                run.assert_not_called()
            else:
                python = self.root / ("venv/Scripts/python.exe" if os.name == "nt" else "venv/bin/python")
                run.assert_called_once_with([str(python), "-I", str(self.root / "main.py"), "selftest", "--install"],
                                            cwd=self.root)

    def test_install_and_uninstall_target_all_linked_workdirs_and_skip_private_clones(self):
        private = self.root / "data/groups/cache/repo"
        private.mkdir(parents=True)
        second = self.root / "second checkout"
        second.mkdir()
        legacy = self.root / "legacy"
        legacy.mkdir()
        data = dict(ai_backend="claude", repos=[
            dict(path=str(legacy), me="Alice"),
            dict(path=str(private), workdir=str(self.repo), scope="bridge", me="Alice"),
            dict(path=str(self.root / "clone"), workdir=str(second), scope="bridge", me="Bob"),
            dict(path=str(private), workdir=None, scope="bridge", me="Bob"),
        ])
        self.config.write_text(json.dumps(data), "utf-8")
        self.want(self.repo, second, private, legacy)   # a private clone and an old path are never written into
        with patch("install_snapshot.subprocess.run", return_value=subprocess.CompletedProcess([], 0)):
            report_setup(self.root, data, preview=False)
        for folder in (private, legacy):
            self.assertFalse((folder / ".claude").exists())
        for folder, member in ((self.repo, "Alice"), (second, "Bob")):
            settings = json.loads((folder / ".claude/settings.local.json").read_text("utf-8"))
            self.assertEqual(settings["env"]["BRIDGE_ME"], member)
        merge_settings(self.root, legacy, "Alice", False)
        merge_settings(self.root, private, "Bob", False)
        unmerge_all(self.root, False)
        for folder in (legacy, self.repo, second):
            self.assertFalse((folder / ".claude/settings.local.json").exists())
        self.assertTrue((private / ".claude/settings.local.json").exists())

    def test_create_merge_replace_backup_and_repeat(self):
        if git_bash() is NOT_SURE:   # about writing again what is there (tests.test_hooks.KeepWhatIsThereTests)
            self.enterContext(patch("install_snapshot.git_bash", return_value=None))
        self.finish()
        data = json.loads(self.settings.read_text("utf-8"))
        self.assertEqual(data["env"]["BRIDGE_ME"], "Alice")
        hook = data["hooks"]["SessionStart"][0]["hooks"][0]
        self.assertIn(" session-report --repo ", hook["command"])
        self.assertIn(" -I ", hook["command"])
        backup = self.settings.with_suffix(".json.bak")
        self.assertFalse(backup.exists())
        keep = {"type": "command", "command": "another-hook"}
        script = (self.root / "main.py").as_posix()
        old = {"type": "command", "command": f'python "{script}" session-report --repo "$CLAUDE_PROJECT_DIR"'}
        initial = {"env": {"BRIDGE_ME": "Other", "LOCAL": "keep"}, "extra": [1],
                   "hooks": {"Stop": [], "SessionStart": [
                       {"matcher": "resume", "hooks": [keep, old]}, {"hooks": [old, keep, old]}]}}
        original = json.dumps(initial, indent=4).encode("utf-8-sig")
        self.settings.write_bytes(original)
        backup.write_bytes(b"older backup")
        self.finish(preview=True)
        self.assertEqual(self.settings.read_bytes(), original)
        self.assertEqual(backup.read_bytes(), b"older backup")
        self.finish()
        initial["env"]["BRIDGE_ME"] = "Alice"
        # The reminder only: the hooks for running sessions go in with the user's tick (tests/test_session_inbox.py).
        initial["hooks"]["SessionStart"] = [{"matcher": "resume", "hooks": [keep]}, {"hooks": [hook, keep]}]
        self.assertEqual(json.loads(self.settings.read_text("utf-8")), initial)
        self.finish()
        # The file had this installation's hook already (in an older form): the backup from before it went in stays.
        self.assertEqual(backup.read_bytes(), b"older backup")

    def test_merge_keeps_live_other_install_and_warns_about_extended_hooks(self):
        folder = self.repo.resolve()
        ours = hook_command(self.root, folder)
        other = self.root / "second install"
        other.mkdir()
        (other / "main.py").touch()
        commands = [hook_command(other, folder), "old session-report",
                    ours + " && echo mine", ours + ";echo mine"]
        entries = [{"type": "command", "command": cmd} for cmd in commands]
        self.settings.parent.mkdir()
        self.settings.write_text(json.dumps({"hooks": {"SessionStart": [{"hooks": entries}]}}), "utf-8")
        self.finish()
        self.finish()
        groups = json.loads(self.settings.read_text("utf-8"))["hooks"]["SessionStart"]
        self.assertEqual(groups, [{"hooks": entries}, {"hooks": [hook_entry(self.root, folder)]}])
        self.assertIn(f"保留其他安装的 SessionStart 钩子：{other}", self.output.getvalue())
        self.assertIn(f"在 {self.settings} 的 hooks.SessionStart 中删除调用 {other / 'main.py'} 的命令条目",
                      self.output.getvalue())
        self.assertIn("报告会运行两次", self.output.getvalue())

    def test_merge_removes_dead_report_and_backs_up_original(self):
        other = self.root / "second install"
        other.mkdir()  # The directory survives, but its entry point is gone.
        command = hook_command(other, self.repo)
        dead = {"type": "command", "command": command}
        extended = dict(dead, command=command + " && echo mine")
        initial = {"hooks": {"SessionStart": [{"matcher": "resume", "hooks": [dead, extended]}]}}
        original = json.dumps(initial, indent=4).encode("utf-8-sig")
        self.settings.parent.mkdir()
        self.settings.write_bytes(original)
        self.finish()
        groups = json.loads(self.settings.read_text("utf-8"))["hooks"]["SessionStart"]
        self.assertEqual(groups, [{"matcher": "resume", "hooks": [extended]},
                                  {"hooks": [hook_entry(self.root, self.repo)]}])
        self.assertIn(f"移除失效的 SessionStart 钩子：{other / 'main.py'}", self.output.getvalue())
        self.assertIn(f"保留追加了命令的失效钩子：{other / 'main.py'}", self.output.getvalue())
        self.assertNotIn("保留其他安装", self.output.getvalue())
        self.assertEqual(self.settings.with_suffix(".json.bak").read_bytes(), original)

    def assert_preserved_command(self, command):
        entry = {"type": "command", "command": command}
        self.settings.parent.mkdir(exist_ok=True)
        self.settings.write_text(json.dumps({"hooks": {"SessionStart": [{"hooks": [entry]}]}}), "utf-8")
        merge_settings(self.root, self.repo, "Alice", False)
        groups = json.loads(self.settings.read_text("utf-8"))["hooks"]["SessionStart"]
        self.assertIn(entry, groups[0]["hooks"])
        self.assertEqual(groups[-1]["hooks"][0]["command"], hook_command(self.root, self.repo))

    def test_merge_keeps_shell_paths_and_relative_paths(self):
        with patch("install_snapshot._missing_report", side_effect=AssertionError("ambiguous shell path")):
            for component in ("$INSTALL", "install*", "install?", "[abc]", "`prefix`"):
                with self.subTest(component=component):
                    path = quote_path(self.root) + "/" + component + "/main.py"
                    self.assert_preserved_command(f"python {path} session-report")
            self.assert_preserved_command("python relative/main.py session-report")

    def test_merge_keeps_reports_when_stat_fails(self):
        target = self.root / "other" / "main.py"
        real_stat = Path.stat
        for error in (PermissionError("access denied"), OSError("device not ready")):
            def stat(path, *args, **kwargs):
                if path == target:
                    raise error
                return real_stat(path, *args, **kwargs)
            with self.subTest(error=error), patch.object(Path, "stat", stat):
                self.assert_preserved_command(hook_command(target.parent, self.repo))

    @unittest.skipUnless(os.name == "nt", "Windows directory junction")
    def test_junction_preview_matches_finish(self):
        import _winapi
        destination, _, _ = self.old_install()
        alias = self.root / "install alias"
        _winapi.CreateJunction(str(destination), str(alias))
        data = {"repos": [{"path": str(self.root / "clone"), "workdir": str(self.repo),
                           "me": "Alice", "github": "org/chat"}], "ai_backend": "claude"}
        (destination / "config.json").write_text(json.dumps(data), "utf-8")
        command = hook_command(alias, self.repo)
        self.settings.parent.mkdir()
        self.settings.write_text(json.dumps({"hooks": {"SessionStart": [
            {"hooks": [{"type": "command", "command": command}]}]}}), "utf-8")
        with patch("install_snapshot.warn_if_missing"):
            install(self.release, alias, "HEAD", True, "claude")
        output = self.output.getvalue()
        preview, _ = json.JSONDecoder().raw_decode(output.split(f"Claude 设置合并预览 {self.settings}：\n")[1])
        with (patch("sys.argv", ["install_snapshot.py", "--finish", str(alias)]),
              patch("install_snapshot.subprocess.run") as run):
            run.return_value.returncode = 0
            main()
        self.assertNotIn("保留其他安装", self.output.getvalue())
        self.assertEqual(preview, json.loads(self.settings.read_text("utf-8")))
        self.assertEqual(preview["hooks"]["SessionStart"], [{"hooks": [hook_entry(alias, self.repo)]}])

    def test_merge_replaces_resolved_hook_outside_matcher(self):
        root = self.repo / ".."
        command = hook_command(root.resolve(), self.repo)
        old = {"type": "command", "command": command.upper() if os.name == "nt" else command}
        self.settings.parent.mkdir()
        self.settings.write_text(json.dumps({"hooks": {"SessionStart": [
            {"matcher": "resume", "hooks": [old]}]}}), "utf-8")
        merge_settings(root, self.repo, "Alice", False)
        groups = json.loads(self.settings.read_text("utf-8"))["hooks"]["SessionStart"]
        self.assertEqual(groups, [{"hooks": [hook_entry(root, self.repo)]}])

    def unmerge(self, preview=False, me="Alice"):
        return unmerge_settings(self.root, self.repo, me, preview)

    def test_settings_and_backup_stage_in_system_temp(self):
        self.settings.parent.mkdir()
        self.settings.write_text('{"keep": true}', "utf-8")
        replaced = []
        replace = Path.replace

        def observe_replace(source, target):
            replaced.append((source, target))
            return replace(source, target)

        with patch.object(Path, "replace", observe_replace):
            merge_settings(self.root, self.repo, "Alice", False)
            self.unmerge()
        self.assertEqual([target for _, target in replaced if target != identity_records(self.root)],
                         [self.settings.with_suffix(".json.bak"), self.settings, self.settings])
        for source, _ in replaced:
            self.assertEqual(source.parent.resolve(), Path(tempfile.gettempdir()).resolve())
            self.assertFalse(source.exists())

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell uninstaller")
    def test_broken_venv_explains_how_to_repair_session_hook(self):
        scripts = Path(__file__).resolve().parents[1]
        for name in ("installed_commit.txt", "main.py", "config.json"):
            (self.root / name).touch()
        python = self.root / "venv/Scripts/python.exe"
        python.parent.mkdir(parents=True)
        python.touch()
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "RemoteSigned",
             "-File", str(scripts / "tests/fixtures/uninstall_dry_run.ps1")],
            env=dict(os.environ, FIXTURE=str(self.root), SCRIPT=str(scripts / "uninstall_windows.ps1"),
                     MODE="Leave", REMOVE="0", PROBE="103", CLEANUP="0"),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode, 1, result.stdout)
        for detail in ("重建 venv", ".claude/settings.local.json", "hooks.SessionStart",
                       str(self.root / "main.py"), "session-report"):
            self.assertIn(detail, result.stdout)
        self.assertNotIn("-NoNotify", result.stdout)

    def test_cross_volume_settings_replace_cleans_up_on_success_and_failure(self):
        from install_snapshot import write_settings_file

        self.settings.parent.mkdir()
        replace = Path.replace
        for fail in (False, True):
            with self.subTest(fail=fail):
                self.settings.write_bytes(b"old")
                sources = []

                def cross_volume(source, target):
                    sources.append(source)
                    if source.parent != target.parent:
                        raise OSError(errno.EXDEV, "cross-device rename")
                    if fail:
                        raise PermissionError("locked")
                    return replace(source, target)

                with patch.object(Path, "replace", cross_volume):
                    if fail:
                        with self.assertRaises(PermissionError):
                            write_settings_file(self.settings, b"new")
                    else:
                        write_settings_file(self.settings, b"new")
                self.assertEqual(len(sources), 2)
                self.assertTrue(all(not path.exists() for path in sources))
                self.assertEqual(self.settings.read_bytes(), b"old" if fail else b"new")

    def test_first_install_refuses_a_directory_with_other_files(self):
        target = self.root / "tools"
        check_destination(target)  # does not exist yet
        target.mkdir()
        check_destination(target)  # empty
        for name in ("data", "empty-hooks", "venv", STAGING_PREFIX + "x1"):
            (target / name).mkdir()
        for name in ("config.json", ".install.lock"):
            (target / name).touch()
        check_destination(target)  # only what the installer itself leaves or reuses
        # Keep an enclosing worktree out of this fixture when TEMP is inside the checkout.
        (self.release / ".git").mkdir()
        (target / "other-tool.exe").touch()
        (target / "notes").mkdir()
        with self.assertRaisesRegex(ValueError, "other-tool.exe.*不装进这里"):
            check_destination(target)
        with patch("install_snapshot.git_command", side_effect=AssertionError("must refuse before Git")), \
                self.assertRaisesRegex(ValueError, "notes"):
            install(self.release, target, "HEAD", True)
        (self.root / "a-file").touch()
        with self.assertRaisesRegex(ValueError, "不是目录"):
            check_destination(self.root / "a-file")

    def test_legacy_install_checks_release_names_until_marker_matches(self):
        target = self.root / "install"
        target.mkdir()
        for name in ("config.json", "installed_commit.txt", "main.py", "README.md"):
            (target / name).touch()
        (target / "swall").mkdir()
        release = {"main.py", "swall", "README.md"}
        check_destination(target, release)
        (target / "other-tool.exe").touch()
        (target / "notes").mkdir()
        with self.assertRaisesRegex(ValueError, "旧安装.*标记.*notes.*other-tool.exe.*核对"):
            check_destination(target, release)
        marker = target / MARKER
        marker.write_text(marker_text(self.root), "utf-8")
        with self.assertRaisesRegex(ValueError, "other-tool.exe"):
            check_destination(target, release)
        marker.write_text(marker_text(target), "utf-8")
        check_destination(target, release)

    def test_staging_name_requires_a_directory_on_first_and_legacy_install(self):
        target = self.root / "install"
        target.mkdir()
        staging = target / (STAGING_PREFIX + "x")
        staging.touch()
        for legacy in (False, True):
            with self.subTest(legacy=legacy):
                if legacy:
                    (target / "installed_commit.txt").touch()
                    (target / "main.py").touch()
                with self.assertRaisesRegex(ValueError, staging.name):
                    check_destination(target)
        staging.unlink()
        staging.mkdir()
        check_destination(target)

    def test_unmerge_only_removes_the_exact_generated_hook(self):
        self.finish()
        ours = hook_command(self.root, self.repo)
        data = json.loads(self.settings.read_text("utf-8"))
        extended = {"type": "command", "command": ours + " && echo mine"}
        data["hooks"]["SessionStart"].append({"hooks": [extended]})
        self.settings.write_text(json.dumps(data), "utf-8")
        self.unmerge()
        self.assertIn("保留仍调用本安装的自定义钩子", self.output.getvalue())
        self.assertEqual(json.loads(self.settings.read_text("utf-8")),
                         {"hooks": {"SessionStart": [{"hooks": [extended]}]}})
        if os.name == "nt":  # Windows paths are not case-sensitive
            data = {"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": ours.upper()}]}]}}
            self.settings.write_text(json.dumps(data), "utf-8")
            self.unmerge()
            self.assertFalse(self.settings.exists())

    def test_unmerge_recognises_the_install_path_as_it_was_given(self):
        alias = self.root / "via-link"
        command = hook_command(alias, self.repo)
        self.settings.parent.mkdir()
        self.settings.write_text(json.dumps({"hooks": {"SessionStart": [{"hooks": [
            {"type": "command", "command": command}]}]}}), "utf-8")
        self.assertIn("没有本安装合并的项", self.unmerge())
        unmerge_settings(self.root, self.repo, "Alice", False, aliases=(alias,))
        self.assertFalse(self.settings.exists())

    def test_unmerge_fresh_settings_takes_back_the_identity_it_added(self):
        self.finish()
        merged = self.settings.read_bytes()
        self.assertIn("删除", self.unmerge(preview=True))
        self.assertEqual(self.settings.read_bytes(), merged)
        self.assertEqual(self.records(), [{"folder": str(self.repo), "before": "absent", "me": "Alice"}])
        self.unmerge()
        self.assertFalse(self.settings.exists())
        self.assertFalse(identity_records(self.root).exists())
        self.assertIn("不存在", self.unmerge())

    def test_unmerge_restores_user_settings_and_drops_redundant_backup(self):
        keep = {"type": "command", "command": "another-hook"}
        initial = {"env": {"LOCAL": "keep"}, "extra": [1],
                   "hooks": {"Stop": [], "SessionStart": [{"matcher": "resume", "hooks": [keep]}]}}
        self.settings.parent.mkdir()
        self.settings.write_text(json.dumps(initial), "utf-8")
        self.finish()
        backup = self.settings.with_suffix(".json.bak")
        self.assertTrue(backup.exists())
        before = self.settings.read_bytes(), backup.read_bytes()
        self.assertIn(f"删除安装器留下的备份 {backup}", self.unmerge(preview=True))
        self.assertEqual((self.settings.read_bytes(), backup.read_bytes()), before)
        self.assertIn(quote_path(self.root / "main.py"), self.settings.read_text("utf-8"))
        self.unmerge()
        self.assertEqual(json.loads(self.settings.read_text("utf-8")), initial)
        self.assertFalse(backup.exists())

    def test_unmerge_leaves_hooks_of_other_installs(self):
        self.finish()
        data = json.loads(self.settings.read_text("utf-8"))
        other = {"type": "command", "command": hook_command(self.root / "other", self.repo)}
        data["hooks"]["SessionStart"][0]["hooks"].append(other)
        self.settings.write_text(json.dumps(data), "utf-8")
        self.unmerge()
        self.assertEqual(json.loads(self.settings.read_text("utf-8")),
                         {"hooks": {"SessionStart": [{"hooks": [other]}]}})

    def test_unmerge_keeps_a_backup_that_differs(self):
        self.settings.parent.mkdir()
        self.settings.write_text(json.dumps({"env": {"BRIDGE_ME": "Alice", "LOCAL": "1"}}), "utf-8")
        self.finish()
        backup = self.settings.with_suffix(".json.bak")
        data = json.loads(self.settings.read_text("utf-8"))
        data["env"]["LOCAL"] = "changed later"
        self.settings.write_text(json.dumps(data), "utf-8")
        self.assertIn("保留", self.unmerge())
        self.assertTrue(backup.exists())
        self.assertEqual(json.loads(self.settings.read_text("utf-8")),
                         {"env": {"BRIDGE_ME": "Alice", "LOCAL": "changed later"}})

    def test_writing_the_hook_again_from_a_moved_folder_leaves_no_backup(self):
        # Found walking a portable install through its folder moved and then uninstalled: the hook written again
        # with the folder's new path backed up the file that held only this installation's old hook, and taking
        # back kept that backup ("may hold your own changes"): it stayed in the user's folder for good.
        old, new = self.root / "before the move", self.root / "after the move"
        (old / "runtime").mkdir(parents=True)
        (old / "runtime/portable.json").write_text("{}", "utf-8")   # portable: the hook runs runtime/cpython
        merge_settings(old, self.repo, "Alice", False)
        self.assertIn("runtime/cpython", self.settings.read_text("utf-8"))
        self.assertFalse(self.settings.with_suffix(".json.bak").exists())
        old.rename(new)   # the old spelling has no runtime/ left to tell its layout by
        merge_settings(new, self.repo, "Alice", False, aliases=(old,))
        self.assertFalse(self.settings.with_suffix(".json.bak").exists())
        self.assertNotIn(str(old.as_posix()), self.settings.read_text("utf-8"))
        unmerge_settings(new, self.repo, "Alice", False)
        self.assertEqual(sorted(p.name for p in self.settings.parent.iterdir()) if self.settings.parent.exists() else [],
                         [])
        # Something of the user's in it besides: backed up as ever.
        self.settings.parent.mkdir(exist_ok=True)
        self.settings.write_text(json.dumps({"permissions": {"allow": ["Bash(ls)"]}}), "utf-8")
        merge_settings(old, self.repo, "Alice", False)
        self.assertTrue(self.settings.with_suffix(".json.bak").exists())

    def test_a_portable_folder_moved_and_uninstalled_takes_its_old_hook_back(self):
        # Moved and uninstalled before it started again: the hook written from the old spelling (recorded) runs
        # runtime/cpython there, which the old spelling no longer has to tell its layout by. Still this installation's.
        old, new = self.root / "before the move", self.root / "after the move"
        (old / "runtime").mkdir(parents=True)
        (old / "runtime/portable.json").write_text("{}", "utf-8")
        self.settings.parent.mkdir()
        self.settings.write_text(json.dumps({"permissions": {"allow": ["Bash(ls)"]}}), "utf-8")
        merge_settings(old, self.repo, "Alice", False)
        old.rename(new)
        unmerge_settings(new, self.repo, "Alice", False, aliases=(old,))
        self.assertEqual(json.loads(self.settings.read_text("utf-8")), {"permissions": {"allow": ["Bash(ls)"]}})

    def test_unmerge_keeps_a_backup_with_another_identity(self):
        # 安装前设置里是别的身份 Bob：收回时改回 Bob。写回之前备份是 Bob 唯一的另一份记录，不能先删：
        # 写设置失败时备份和记录都还在；写好之后备份才多余。没有记录（旧版写的）时 Bob 回不来，备份一直留着。
        self.settings.parent.mkdir()
        self.settings.write_text(json.dumps({"env": {"BRIDGE_ME": "Bob"}}), "utf-8")
        self.finish(me="Alice")
        backup = self.settings.with_suffix(".json.bak")
        self.assertEqual(json.loads(backup.read_text("utf-8")), {"env": {"BRIDGE_ME": "Bob"}})
        self.assertEqual(self.records()[0]["before"], "other")
        merged = self.settings.read_bytes()
        from install_snapshot import write_settings_file as write

        def fail_on_settings(path, content):
            if path == self.settings:
                raise PermissionError("locked")
            return write(path, content)

        with patch("install_snapshot.write_settings_file", fail_on_settings), self.assertRaises(PermissionError):
            self.unmerge()
        self.assertEqual(self.settings.read_bytes(), merged)
        self.assertEqual(json.loads(backup.read_text("utf-8")), {"env": {"BRIDGE_ME": "Bob"}})
        self.assertEqual(self.records()[0]["value"], "Bob")
        self.assertIn("BRIDGE_ME 改回原来的 \"Bob\"", self.unmerge())
        self.assertEqual(json.loads(self.settings.read_text("utf-8")), {"env": {"BRIDGE_ME": "Bob"}})
        self.assertFalse(backup.exists())

        self.finish(me="Alice")
        identity_records(self.root).unlink()
        self.assertIn(f"保留 {backup}", self.unmerge())
        self.assertFalse(self.settings.exists())
        self.assertEqual(json.loads(backup.read_text("utf-8")), {"env": {"BRIDGE_ME": "Bob"}})

    def test_unmerge_leaves_unparsable_settings_and_covers_each_configured_repo(self):
        self.settings.parent.mkdir()
        for raw in (b"not json", b"[]"):
            with self.subTest(raw=raw):
                self.settings.write_bytes(raw)
                self.assertIn("无法解析", self.unmerge())
                self.assertEqual(self.settings.read_bytes(), raw)
        self.settings.unlink()
        self.finish()
        (self.root / "config.json").write_text(json.dumps(
            {"repos": [{"path": str(self.repo)}, {"path": str(self.repo)}, {"path": str(self.root / "missing")}]}),
            "utf-8")
        unmerge_all(self.root, False)
        self.assertFalse(self.settings.exists())
        self.assertEqual(self.output.getvalue().count(str(self.settings)), 1)

    def records(self):
        path = identity_records(self.root)
        return json.loads(path.read_text("utf-8"))["folders"] if path.exists() else []

    def identity_after(self, initial, *, me="Alice", change=None):
        """Settings as they were (None: no file) → link (merge) → optional change by the user → unmerge."""
        if initial is not None:
            self.settings.parent.mkdir(exist_ok=True)
            self.settings.write_text(json.dumps(initial), "utf-8")
        self.finish(me=me)
        record = self.records()
        if change:
            data = json.loads(self.settings.read_text("utf-8"))
            data["env"]["BRIDGE_ME"] = change
            self.settings.write_text(json.dumps(data), "utf-8")
        note = self.unmerge(me=me)
        after = json.loads(self.settings.read_text("utf-8")) if self.settings.exists() else None
        self.assertEqual(self.records(), [])
        return record, after, note

    def test_identity_is_taken_back_as_it_was_before_the_first_merge(self):
        # The last: Bob before, the user's Carol since; the backup is all that is left of Bob, so it stays.
        keep = {"permissions": {"allow": ["Read"]}}
        for initial, change, before, after in (
                (None, None, {"before": "absent"}, None),
                (keep, None, {"before": "absent"}, keep),
                ({"env": {"BRIDGE_ME": "Alice"}}, None, {"before": "same"}, {"env": {"BRIDGE_ME": "Alice"}}),
                (dict(keep, env={"BRIDGE_ME": "Bob"}), None, {"before": "other", "value": "Bob"},
                 dict(keep, env={"BRIDGE_ME": "Bob"})),
                (None, "Carol", {"before": "absent"}, {"env": {"BRIDGE_ME": "Carol"}}),
                (dict(keep, env={"BRIDGE_ME": "Bob"}), "Carol", {"before": "other", "value": "Bob"},
                 dict(keep, env={"BRIDGE_ME": "Carol"}))):
            with self.subTest(initial=initial, change=change):
                shutil.rmtree(self.settings.parent, ignore_errors=True)
                record, result, _ = self.identity_after(initial, change=change)
                self.assertEqual(record, [{"folder": str(self.repo), **before, "me": "Alice"}])
                self.assertEqual(result, after)
                self.assertEqual(self.settings.with_suffix(".json.bak").exists(), change == "Carol" and bool(initial))

    def test_later_merges_keep_the_record_and_follow_the_identity_written(self):
        # The first merge saw no BRIDGE_ME. Later the hook is gone and the identity looks as if it had been there
        # (as an upgrade would see it); the next merges, also under another name, still keep "absent".
        self.finish()
        self.settings.write_text(json.dumps({"env": {"BRIDGE_ME": "Alice"}}), "utf-8")
        self.finish()
        self.assertEqual(self.records(), [{"folder": str(self.repo), "before": "absent", "me": "Alice"}])
        self.finish(me="Alicia")
        self.assertEqual(self.records(), [{"folder": str(self.repo), "before": "absent", "me": "Alicia"}])
        self.unmerge(me="Alicia")
        self.assertFalse(self.settings.exists())

    def test_an_identity_from_an_older_version_is_never_taken_as_the_users(self):
        # What an older version (no record) left: our hook with BRIDGE_ME already ours. The first merge after the
        # upgrade records "absent" where the files show it (the backup, the file as it was before that version merged,
        # has no BRIDGE_ME; with no backup, only the identity is left without the hook), else "unknown"; uninstalling
        # then keeps it, says so and keeps the record, so that installing again does not take it for the user's.
        ours = {"hooks": {"SessionStart": [{"hooks": [{"type": "command",
                                                       "command": hook_command(self.root, self.repo)}]}]}}
        keep = {"permissions": {"allow": ["Read"]}}
        mine = dict(keep, env={"BRIDGE_ME": "Alice"})
        alone = {"env": {"BRIDGE_ME": "Alice"}}
        backup = self.settings.with_suffix(".json.bak")
        for left, saved, before, after in ((dict(ours, **alone), None, "absent", None),
                                           (dict(ours, **mine), keep, "absent", keep),
                                           (dict(ours, **mine), mine, "unknown", mine),
                                           (dict(ours, **mine), None, "unknown", mine),
                                           (dict(ours, **alone), alone, "unknown", alone)):
            with self.subTest(saved=saved, before=before):
                shutil.rmtree(self.settings.parent, ignore_errors=True)
                identity_records(self.root).unlink(missing_ok=True)
                self.settings.parent.mkdir()
                self.settings.write_text(json.dumps(left), "utf-8")
                if saved is not None:
                    backup.write_text(json.dumps(saved), "utf-8")
                self.finish()
                self.assertEqual([r["before"] for r in self.records()], [before])
                note = self.unmerge()
                self.assertEqual(json.loads(self.settings.read_text("utf-8")) if self.settings.exists() else None,
                                 after)
                self.assertEqual("无法确认是 Dot Bridge 加的" in note, before == "unknown")
                self.assertEqual([r["before"] for r in self.records()], ["unknown"] if before == "unknown" else [])

    def test_a_users_own_identity_that_was_the_whole_file_survives_an_older_merge(self):
        # Before Dot Bridge the settings held nothing but the user's own BRIDGE_ME, the same name; an older version
        # merged its hook in and kept the file as it was in the backup. Uninstalling with this version, right away or
        # after an upgrade (which merges again and records "unknown"), keeps that BRIDGE_ME and says so. The backup
        # then holds nothing the settings do not, so it goes; nothing of the user's is lost.
        hook = {"type": "command", "command": hook_command(self.root, self.repo)}
        own = {"env": {"BRIDGE_ME": "Alice"}}
        backup = self.settings.with_suffix(".json.bak")
        for upgrade in (False, True):
            with self.subTest(upgrade=upgrade):
                shutil.rmtree(self.settings.parent, ignore_errors=True)
                identity_records(self.root).unlink(missing_ok=True)
                self.settings.parent.mkdir()
                self.settings.write_text(json.dumps(dict(own, hooks={"SessionStart": [{"hooks": [hook]}]})), "utf-8")
                backup.write_text(json.dumps(own), "utf-8")
                if upgrade:
                    self.finish()
                    self.assertEqual([r["before"] for r in self.records()], ["unknown"])
                note = self.unmerge()
                self.assertEqual(json.loads(self.settings.read_text("utf-8")), own)
                self.assertIn("无法确认是 Dot Bridge 加的", note)
                self.assertFalse(backup.exists())
                self.assertEqual([r["before"] for r in self.records()], ["unknown"] if upgrade else [])

    def test_without_a_record_only_an_identity_surely_ours_goes(self):
        # Installed by an older version and never merged since: what the uninstaller can tell from the files. Only a
        # file our hook is in says anything; with no hook and no record nothing is touched and nothing said.
        ours = {"type": "command", "command": hook_command(self.root, self.repo)}
        hooks = {"hooks": {"SessionStart": [{"hooks": [ours]}]}}
        keep = {"permissions": {"allow": ["Read"]}}
        alice, bob = {"env": {"BRIDGE_ME": "Alice"}}, {"env": {"BRIDGE_ME": "Bob"}}
        backup = self.settings.with_suffix(".json.bak")
        for current, saved, after, uncertain, saved_after in (
                (dict(hooks, **alice), None, None, False, None),
                (dict(hooks, **alice, **keep), keep, keep, False, None),
                (dict(hooks, **alice, **keep), None, dict(keep, **alice), True, None),
                (dict(hooks, **alice, **keep), dict(keep, **alice), dict(keep, **alice), True, None),
                (dict(hooks, **alice), alice, alice, True, None),     # the user's own was all the file held
                (dict(hooks, **alice), bob, None, False, bob),        # Bob was there: the backup is all that is left of him
                (alice, None, alice, False, None),
                (dict(alice, **keep), alice, dict(alice, **keep), False, alice),
                (dict(hooks, **bob), None, bob, False, None)):
            with self.subTest(current=current, saved=saved):
                shutil.rmtree(self.settings.parent, ignore_errors=True)
                self.settings.parent.mkdir()
                self.settings.write_text(json.dumps(current), "utf-8")
                if saved is not None:
                    backup.write_text(json.dumps(saved), "utf-8")
                note = self.unmerge()
                self.assertEqual(json.loads(self.settings.read_text("utf-8")) if self.settings.exists() else None,
                                 after)
                self.assertEqual("无法确认是 Dot Bridge 加的" in note, uncertain)
                self.assertEqual(json.loads(backup.read_text("utf-8")) if backup.exists() else None, saved_after)
                if "hooks" not in current:
                    self.assertIn("没有本安装合并的项", note)
                    self.assertNotIn("BRIDGE_ME", note)

    def test_an_older_installations_later_cleanup_leaves_what_a_new_one_wrote(self):
        # Moving as the README says: -NoNotify the old installation, install a new one into another folder and link
        # the same folder, later -NoNotify -RemoveFiles the old one. Its second cleanup has no record and none of its
        # hook there: the new installation's BRIDGE_ME stays.
        keep = {"permissions": {"allow": ["Read"]}}
        self.settings.parent.mkdir()
        self.settings.write_text(json.dumps(keep), "utf-8")
        self.finish()
        self.unmerge()
        self.assertEqual((json.loads(self.settings.read_text("utf-8")), self.records()), (keep, []))
        new = self.root / "new install"
        (new / "data").mkdir(parents=True)
        merge_settings(new, self.repo, "Alice", False)
        linked = self.settings.read_bytes()
        note = self.unmerge()
        self.assertEqual(self.settings.read_bytes(), linked)
        self.assertNotIn("BRIDGE_ME", note)
        self.assertEqual(json.loads(identity_records(new).read_text("utf-8"))["folders"][0]["before"], "absent")

    def test_a_name_changed_later_puts_back_the_one_that_was_there(self):
        # Recorded "same" (or "unknown"): the name there then is the one to keep. Once the group's name changes, the
        # merge writes the new one over it; taking back puts the old one back rather than keep the one Dot Bridge
        # wrote. The record says so from then on.
        hook = {"type": "command", "command": hook_command(self.root, self.repo)}
        own = {"env": {"BRIDGE_ME": "Alice"}}
        backup = self.settings.with_suffix(".json.bak")
        for before in ("same", "unknown"):
            with self.subTest(before=before):
                shutil.rmtree(self.settings.parent, ignore_errors=True)
                identity_records(self.root).unlink(missing_ok=True)
                self.settings.parent.mkdir()
                if before == "same":
                    self.settings.write_text(json.dumps(own), "utf-8")
                else:   # as an older version left it
                    self.settings.write_text(json.dumps(dict(own, hooks={"SessionStart": [{"hooks": [hook]}]})),
                                             "utf-8")
                    backup.write_text(json.dumps(own), "utf-8")
                self.finish()
                self.assertEqual([r["before"] for r in self.records()], [before])
                self.finish(me="Alicia")
                self.assertEqual(json.loads(self.settings.read_text("utf-8"))["env"], {"BRIDGE_ME": "Alicia"})
                self.assertEqual(self.records(),
                                 [{"folder": str(self.repo), "before": "other", "value": "Alice", "me": "Alicia"}])
                self.assertIn('BRIDGE_ME 改回原来的 "Alice"', self.unmerge(me="Alicia"))
                self.assertEqual(json.loads(self.settings.read_text("utf-8")), own)
                self.assertFalse(backup.exists())
                self.assertEqual(self.records(), [])

    def test_an_unknown_identity_stays_unknown_across_a_reinstall(self):
        # Recorded "unknown" at the upgrade: -NoNotify keeps it, says so and keeps the record, so installing again
        # over the kept data does not take it for the user's own ("same"), and the next uninstall says so again.
        hook = {"type": "command", "command": hook_command(self.root, self.repo)}
        mine = {"permissions": {"allow": ["Read"]}, "env": {"BRIDGE_ME": "Alice"}}
        self.settings.parent.mkdir()
        self.settings.write_text(json.dumps(dict(mine, hooks={"SessionStart": [{"hooks": [hook]}]})), "utf-8")
        self.settings.with_suffix(".json.bak").write_text(json.dumps(mine), "utf-8")
        self.config.write_text(json.dumps({"repos": [{"me": "Alice", "workdir": str(self.repo)}]}), "utf-8")
        for _ in range(2):
            self.finish()
            self.assertEqual(self.records(), [{"folder": str(self.repo), "before": "unknown", "me": "Alice"}])
            self.output.seek(0)
            self.output.truncate()
            unmerge_all(self.root, False)
            self.assertIn("无法确认是 Dot Bridge 加的", self.output.getvalue())
            self.assertEqual(json.loads(self.settings.read_text("utf-8")), mine)
            self.assertEqual([r["before"] for r in self.records()], ["unknown"])

    def test_with_our_hook_gone_the_identity_still_goes_back_as_recorded(self):
        # The user took out only the hook: BRIDGE_ME still goes back by the record, and the note says just that.
        keep = {"permissions": {"allow": ["Read"]}}
        for initial, said in ((keep, "从 {} 去掉本安装加的 BRIDGE_ME"),
                              (dict(keep, env={"BRIDGE_ME": "Bob"}), '把 {} 中的 BRIDGE_ME 改回原来的 "Bob"')):
            with self.subTest(initial=initial):
                shutil.rmtree(self.settings.parent, ignore_errors=True)
                self.settings.parent.mkdir()
                self.settings.write_text(json.dumps(initial), "utf-8")
                self.finish()
                data = json.loads(self.settings.read_text("utf-8"))
                del data["hooks"]
                self.settings.write_text(json.dumps(data), "utf-8")
                note = self.unmerge()
                self.assertIn(said.format(self.settings), note)
                self.assertNotIn("本安装合并的项", note)
                self.assertEqual(json.loads(self.settings.read_text("utf-8")), initial)
                self.assertEqual(self.records(), [])

    def test_an_installation_without_a_configuration_has_no_linked_folder_to_clean(self):
        # -NoNotify on an installation whose config.json is gone: nothing is linked, and the cleanup does not fail.
        self.assertFalse(self.config.exists())
        unmerge_all(self.root, False)
        self.assertEqual(self.output.getvalue(), "")

    def test_uninstall_and_reinstall_keep_the_record_right(self):
        # -NoNotify then installing again over the kept data: the uninstall takes back and forgets, the reinstall
        # writes both back and records again what was there before Dot Bridge.
        keep = {"permissions": {"allow": ["Read"]}}
        self.settings.parent.mkdir()
        for initial, before in ((keep, {"before": "absent"}), (dict(keep, env={"BRIDGE_ME": "Bob"}),
                                                                {"before": "other", "value": "Bob"})):
            with self.subTest(initial=initial):
                self.settings.write_text(json.dumps(initial), "utf-8")
                self.config.write_text(json.dumps({"repos": [{"me": "Alice", "workdir": str(self.repo)}]}), "utf-8")
                for _ in range(2):
                    self.finish()
                    merged = json.loads(self.settings.read_text("utf-8"))
                    self.assertEqual(merged["env"]["BRIDGE_ME"], "Alice")
                    self.assertEqual(merged["hooks"]["SessionStart"][-1]["hooks"][0]["command"],
                                     hook_command(self.root, self.repo))
                    self.assertEqual(self.records(), [{"folder": str(self.repo), **before, "me": "Alice"}])
                    unmerge_all(self.root, False)
                    self.assertEqual(json.loads(self.settings.read_text("utf-8")), initial)
                    self.assertFalse(identity_records(self.root).exists())

    def test_settings_left_as_they_are_keep_the_record_and_say_what_to_do(self):
        real_lstat = Path.lstat

        def as_a_link(path, *args, **kwargs):   # making a real link on Windows needs a privilege
            if path == self.settings:
                return os.stat_result((stat.S_IFLNK | 0o777,) + (0,) * 9)
            return real_lstat(path, *args, **kwargs)

        for initial, hint in ((None, "是本安装加的，也请删掉"), ({"env": {"BRIDGE_ME": "Bob"}}, '原来是 "Bob"，请改回')):
            for how in ("link", "cut short"):
                with self.subTest(initial=initial, how=how):
                    shutil.rmtree(self.settings.parent, ignore_errors=True)
                    identity_records(self.root).unlink(missing_ok=True)
                    if initial is not None:
                        self.settings.parent.mkdir()
                        self.settings.write_text(json.dumps(initial), "utf-8")
                    self.finish()
                    record = self.records()
                    if how == "link":
                        with patch.object(Path, "lstat", as_a_link):
                            note = self.unmerge()
                        self.assertIn("是链接", note)
                    else:
                        self.settings.write_bytes(self.settings.read_bytes()[:-4])
                        note = self.unmerge()
                        self.assertIn("无法解析", note)
                    self.assertIn(hint, note)
                    self.assertEqual(self.records(), record)
        # No record, nothing more to say.
        identity_records(self.root).unlink()
        self.assertNotIn("BRIDGE_ME", self.unmerge())

    def test_a_record_file_that_cannot_be_read_is_left_alone(self):
        records = identity_records(self.root)
        records.parent.mkdir(exist_ok=True)
        for raw in (b"not json", b'{"folders": [{"folder": 1}]}', b"[]"):
            with self.subTest(raw=raw):
                shutil.rmtree(self.settings.parent, ignore_errors=True)
                records.write_bytes(raw)
                self.finish()
                self.assertEqual(records.read_bytes(), raw)
                # As without a record: our hook and nothing else but the identity, so it goes.
                self.unmerge()
                self.assertFalse(self.settings.exists())
                self.assertEqual(records.read_bytes(), raw)

    def test_uninstall_also_takes_back_folders_recorded_but_no_longer_linked(self):
        # Leaving a group keeps its working folder's settings; uninstalling still takes back what this installation
        # wrote there, from the record. Not a folder inside the data folder, nor one that is gone.
        keep = {"permissions": {"allow": ["Read"]}}
        self.settings.parent.mkdir()
        self.settings.write_text(json.dumps(keep), "utf-8")
        self.finish()
        private = self.root / "data/groups/cache/repo"
        private.mkdir(parents=True)
        merge_settings(self.root, private, "Alice", False)
        gone = self.root / "gone"
        gone.mkdir()
        merge_settings(self.root, gone, "Alice", False)
        gone.rename(self.root / "moved")
        self.config.write_text(json.dumps({"repos": []}), "utf-8")
        unmerge_all(self.root, True)
        self.assertNotEqual(json.loads(self.settings.read_text("utf-8")), keep)   # a preview changes nothing
        unmerge_all(self.root, False)
        self.assertEqual(json.loads(self.settings.read_text("utf-8")), keep)
        self.assertTrue((private / ".claude/settings.local.json").exists())
        self.assertTrue((self.root / "moved/.claude/settings.local.json").exists())
        self.assertEqual([Path(r["folder"]).name for r in self.records()], ["repo", "gone"])

    def test_the_old_leave_option_is_still_accepted_and_changes_nothing(self):
        self.settings.parent.mkdir()
        self.settings.write_text(json.dumps({"env": {"BRIDGE_ME": "Alice"}}), "utf-8")
        self.finish()
        self.config.write_text(json.dumps({"repos": [{"me": "Alice", "workdir": str(self.repo)}]}), "utf-8")
        with patch.dict(os.environ, APPDATA=str(self.root)), \
                patch("sys.argv", ["install_snapshot.py", "--unmerge-settings", str(self.root), "--drop-identity"]):
            main()
        self.assertEqual(json.loads(self.settings.read_text("utf-8")), {"env": {"BRIDGE_ME": "Alice"}})

    def test_bad_settings_untouched(self):
        self.settings.parent.mkdir()
        for raw in (b"not json", b"[]", b'{"env":[]}', b'{"NaN":NaN}'):
            with self.subTest(raw=raw):
                self.settings.write_bytes(raw)
                self.finish()
                self.assertEqual(self.settings.read_bytes(), raw)
                self.assertFalse(self.settings.with_suffix(".json.bak").exists())
                self.assertIn("手动合并", self.output.getvalue())
                self.assertIn("session-report", self.output.getvalue())

    def test_non_claude_summary_and_failed_selftest(self):
        self.finish("codex")
        self.assertNotIn("登记自己", self.output.getvalue())
        self.assertIn("看看群聊", self.output.getvalue())
        with self.assertRaisesRegex(ValueError, "自检未通过"):
            self.finish("agy", selftest_code=1)
        self.assertFalse(self.settings.parent.exists())


class InstallerTextTests(unittest.TestCase):
    KANA = re.compile("[\u3040-\u30ff]")
    HAN = re.compile("[\u3400-\u9fff]")
    WIDE = re.compile("[\u3000-\u30ff\u3400-\u9fff\uff00-\uffef]")
    PUNCTUATION = re.compile(r"[\u3000-\u303f\uff00-\uffef\s,.;:\u00b7]")

    def test_every_installer_message_has_chinese_english_and_japanese(self):
        # Each _installer_text(zh, en, ja): Chinese without kana, English without CJK, Japanese with kana (or
        # the English text itself); separators are punctuation only. No CJK text outside it, docstrings aside.
        tree = ast.parse((Path(__file__).resolve().parents[1] / "install_snapshot.py").read_text("utf-8"))
        outside, calls = [], 0

        def text(node):
            return "".join(n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str))

        def visit(node):
            nonlocal calls
            if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "_installer_text":
                calls += 1
                self.assertEqual((len(node.args), node.keywords), (3, []), node.lineno)
                zh, en, ja = map(text, node.args)
                with self.subTest(line=node.lineno):
                    self.assertNotRegex(en, self.WIDE)
                    if self.PUNCTUATION.sub("", zh) or not isinstance(node.args[0], (ast.Constant, ast.JoinedStr)):
                        if not isinstance(node.args[0], ast.Name):  # The module docstring, checked below.
                            self.assertRegex(zh, self.HAN)
                            self.assertNotRegex(zh, self.KANA)
                        if ja != en:
                            self.assertRegex(ja, self.KANA)
                return
            body = getattr(node, "body", None)
            docstring = (body[0] if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef)) and body
                         and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) else None)
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and self.WIDE.search(node.value):
                outside.append((node.lineno, node.value))
            for child in ast.iter_child_nodes(node):
                if child is not docstring:
                    visit(child)

        visit(tree)
        self.assertEqual(outside, [])
        self.assertGreater(calls, 80)
        self.assertRegex(ast.get_docstring(tree), self.HAN)
