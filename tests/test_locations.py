"""swall.locations: where an installation keeps its things, in each of its layouts (a portable install, a script
install's venv on Windows and on macOS, and Dot Bridge.app's Python on macOS), and the few places that keep their own
spelling of it (they run where swall cannot be imported) agree with it."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import install_snapshot as installer
import main
from swall import desktop, devices, executable, handoff, health, hooks, locations, portable, replace_portable
from swall import session_inbox, updates
from swall.state import Store, write_json

ROOT = Path(__file__).resolve().parents[1]


class Fixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "Dot Bridge"
        self.root.mkdir()

    def make_portable(self):
        (self.root / "runtime").mkdir()
        (self.root / "runtime/portable.json").write_text("{}", "utf-8")


class LayoutTests(Fixture):
    def test_the_folders_of_an_installation(self):
        root = self.root
        self.assertEqual(locations.data_dir(root), root / "data")
        self.assertEqual(locations.config_path(root), root / "config.json")
        self.assertEqual(locations.settings_file(root / "data"), root / "data/settings.json")
        self.assertEqual(locations.handoff_dir(root / "data"), root / "data/handoff")
        self.assertEqual(locations.gh_dir(root), root / "data/gh")
        self.assertEqual(locations.gitconfig(root), root / "data/gitconfig")
        self.assertEqual(locations.update_dir(root), root / "data/update")
        self.assertEqual(locations.runtime_dir(root), root / "runtime")
        self.assertEqual(locations.runtime_versions(root), root / "runtime/portable.json")
        self.assertEqual(locations.venv_dir(root), root / "venv")
        self.assertEqual(locations.root_of_data(root / "data"), root)
        # None: this installation's.
        self.assertEqual(locations.data_dir(), locations.ROOT / "data")
        self.assertEqual(locations.config_path(), locations.ROOT / "config.json")
        self.assertEqual(locations.ROOT, ROOT)

    def test_the_installation_of_a_config_json_is_resolved_unless_asked_not_to(self):
        spelled = self.root / "sub" / ".." / "config.json"
        self.assertEqual(locations.root_of_config(spelled), self.root)
        self.assertEqual(locations.root_of_config(spelled, resolve=False), self.root / "sub" / "..")

    def test_a_portable_install_runs_its_own_python(self):
        self.make_portable()
        python = self.root / "runtime/cpython/python.exe"
        self.assertTrue(locations.bundled(self.root))
        for platform in ("win32", "darwin"):   # a portable install is Windows': its own Python on any system it is
            with self.subTest(platform=platform):
                self.assertEqual(locations.interpreter(self.root, platform=platform), python)
                self.assertEqual(locations.interpreter(self.root, True, platform=platform),
                                 python.with_name("pythonw.exe"))
        self.assertEqual(locations.update_stage(self.root), self.root / "data/update/stage")
        for windowed in (False, True):
            self.assertEqual(self.root / locations.bundled_python_name(windowed=windowed),
                             locations.bundled_python(self.root, windowed=windowed))
        self.assertEqual(locations.bundled_python_name(windowed=True), "runtime/cpython/pythonw.exe")
        self.assertEqual(installer.venv_python(self.root), locations.interpreter(self.root))
        self.assertTrue(locations.runs_here(self.root, executable=python))
        self.assertFalse(locations.runs_here(self.root, executable=self.root / "venv/Scripts/python.exe",
                                             prefix=str(self.root / "venv"), base_prefix="elsewhere"))

    def test_a_script_install_runs_its_venv(self):
        self.assertFalse(locations.bundled(self.root))
        venv = self.root / "venv"
        for platform, console, windowed in (("win32", "Scripts/python.exe", "Scripts/pythonw.exe"),
                                            ("darwin", "bin/python", "bin/python")):
            with self.subTest(platform=platform), patch.object(locations, "mac_app_python", return_value=None):
                self.assertEqual(locations.interpreter(self.root, platform=platform), venv / console)
                self.assertEqual(locations.interpreter(self.root, True, platform=platform), venv / windowed)
                self.assertEqual(locations.venv_python(self.root, windowed=True, platform=platform), venv / windowed)
        self.assertEqual(locations.update_stage(self.root), self.root / "data/update")
        with patch.object(sys, "platform", "win32"):
            self.assertEqual(installer.venv_python(self.root), venv / "Scripts/python.exe")
        self.assertTrue(locations.runs_here(self.root, prefix=str(venv), base_prefix="elsewhere"))
        self.assertFalse(locations.runs_here(self.root, prefix=str(venv), base_prefix=str(venv)))
        self.assertFalse(locations.runs_here(self.root, prefix=str(self.root / "other"), base_prefix="elsewhere"))

    def test_macos_windows_start_from_dot_bridge_app_when_it_is_this_installations(self):
        app = Path("/Users/x/Applications/Dot Bridge.app/Contents/MacOS/python3")
        with patch.object(locations, "mac_app_python", return_value=app) as asked:
            self.assertEqual(locations.interpreter(self.root, True, platform="darwin"), app)
            asked.assert_called_once_with(self.root)
            # Not for a console, nor on Windows, nor for a portable install.
            self.assertEqual(locations.interpreter(self.root, platform="darwin"), self.root / "venv/bin/python")
            self.assertEqual(locations.interpreter(self.root, True, platform="win32"),
                             self.root / "venv/Scripts/pythonw.exe")
            self.make_portable()
            self.assertEqual(locations.interpreter(self.root, True, platform="darwin"),
                             self.root / "runtime/cpython/pythonw.exe")
        self.assertEqual(asked.call_count, 1)

    def test_dot_bridge_app_links_to_the_venv(self):
        app = self.root / "Dot Bridge.app"
        self.assertEqual(locations.mac_app_files(app), (app / "Contents/MacOS/python3", app / "Contents/lib",
                                                        app / "Contents/pyvenv.cfg"))
        self.assertEqual(locations.mac_app_links(self.root), (self.root / "venv/bin/python", self.root / "venv/lib",
                                                              self.root / "venv/pyvenv.cfg"))
        with patch.object(Path, "home", return_value=self.root):
            self.assertEqual(locations.mac_app(), self.root / "Applications/Dot Bridge.app")
            self.assertIsNone(locations.mac_app_python(self.root))   # no Dot Bridge.app

    def test_dot_bridge_app_is_this_installations_only_with_the_venvs_pyvenv_cfg(self):
        # Links cannot be made everywhere: Path says where they would lead.
        home = self.root / "home"
        python, lib, cfg = locations.mac_app_files(home / locations.MAC_APP)
        own_python, own_lib, own_cfg = locations.mac_app_links(self.root)
        for path in (python, own_python):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"")
        lib.mkdir()
        own_lib.mkdir()
        own_cfg.write_text("home = /usr/bin\n", "utf-8")
        cfg.write_text("home = /usr/bin\n", "utf-8")
        links = {python: own_python, lib: own_lib}
        resolve, is_symlink = Path.resolve, Path.is_symlink
        with patch.object(Path, "home", return_value=home), \
                patch.object(Path, "is_symlink", lambda path: path in links or is_symlink(path)), \
                patch.object(Path, "resolve", lambda path, strict=False: links.get(path) or resolve(path, strict)):
            self.assertEqual(locations.mac_app_python(self.root), python)
            cfg.write_text("home = /opt/another\n", "utf-8")   # the venv was built again, Dot Bridge.app was not
            self.assertIsNone(locations.mac_app_python(self.root))

    @unittest.skipUnless(sys.platform == "darwin", "macOS only; the fixture creates symlinks")
    def test_dot_bridge_app_as_install_mac_builds_it_is_found(self):
        venv = self.root / "venv"
        (venv / "bin").mkdir(parents=True)
        (venv / "lib").mkdir()
        (venv / "bin/python").symlink_to(sys.executable)
        (venv / "pyvenv.cfg").write_text("home = /usr/bin\n", "utf-8")
        with patch.object(Path, "home", return_value=self.root):
            installer.build_dotbridge_app(self.root, locations.mac_app())
            self.assertEqual(locations.mac_app_python(self.root), locations.mac_app_files()[0])
            self.assertEqual(locations.interpreter(self.root, True), locations.mac_app_files()[0])

    def test_the_other_interpreter_beside_a_windows_python(self):
        python = self.root / "runtime/cpython/python.exe"
        self.assertEqual(locations.twin(python, windowed=True), python.with_name("pythonw.exe"))
        self.assertEqual(locations.twin(python.with_name("pythonw.exe"), windowed=False), python)


class ConfigTests(Fixture):
    def test_a_portable_installs_own_folders_are_read_absolute(self):
        write_json(self.root / "config.json", {"repos": [{"path": "./data/groups/x", "workdir": "./work"}]})
        row = dict(path="./data/groups/x", workdir="./work")
        with patch.object(portable, "ROOT", self.root):
            self.assertEqual(locations.read_config(self.root / "config.json")["repos"], [row])   # not portable
            self.make_portable()
            self.assertEqual(locations.read_config(self.root / "config.json")["repos"],
                             [dict(path=str(self.root / "data/groups/x"), workdir=str(self.root / "work"))])

    def test_a_folder_as_config_json_has_it(self):
        with patch.dict(os.environ, DOTBRIDGE_TEST_FOLDER=str(self.root / "elsewhere")):
            self.assertEqual(locations.resolve_config_value("${DOTBRIDGE_TEST_FOLDER}/a", self.root),
                             self.root / "elsewhere/a")
        self.assertEqual(locations.resolve_config_value("work/../w", self.root), self.root / "w")
        self.assertEqual(locations.resolve_config_value(str(self.root / "abs"), "ignored"), self.root / "abs")
        with self.assertRaises(OSError):
            locations.resolve_config_value("missing", self.root, strict=True)
        # The old spellings ask it.
        self.assertEqual(installer.configured_path(self.root, "w"), self.root / "w")
        self.assertEqual(hooks.configured(self.root, "w"), self.root / "w")

    def test_which_group_a_folder_is(self):
        for name in ("a", "a-work", "b", "shared"):
            (self.root / name).mkdir()
        config = {"repos": [dict(key="o/a", path="a", workdir=str(self.root / "a-work")), "not a group",
                            dict(key="o/b", path="b"), dict(key="o/c", path="c", workdir="shared"),
                            dict(key="o/d", path="d", workdir="shared")]}
        for folder, key in (("a", "o/a"), ("a-work", "o/a"), ("b", "o/b"), ("a-work/..", None)):
            with self.subTest(folder=folder):
                repos, why = locations.groups_for_folder(config, self.root / folder, self.root)
                self.assertEqual([repo["key"] for repo in repos or ()], [key] if key else [])
                self.assertEqual(why, None if key else "missing")
        self.assertEqual(locations.groups_for_folder(config, self.root / "shared", self.root), (None, "ambiguous"))
        self.assertEqual(set(locations.group_folders(config, self.root)),
                         {self.root / n for n in ("a", "a-work", "b", "c", "d", "shared")})
        # The session report finds it the same way, and says what it cannot.
        with patch.object(main, "ROOT", self.root):
            self.assertEqual([r["key"] for r in main._report_project(str(self.root / "a-work"), config)[0]], ["o/a"])
            self.assertEqual(main._report_project(str(self.root / "shared"), config),
                             (None, "该仓库路径对应多个登记项目"))
            self.assertEqual(main._report_project(str(self.root), config), (None, "该仓库路径未在 config.json 中配置"))
            self.assertEqual(main._report_project(None, config), (None, "该仓库路径未在 config.json 中配置"))


    def test_which_group_holds_a_letter(self):
        # main.mention_repo: inside a clone, as both are spelled; a linked working folder is not asked.
        a, b, work = self.root / "a", self.root / "b", self.root / "work"
        repos = [dict(key="o/a", path=str(a), workdir=str(work)), dict(key="o/b", path=str(b))]
        self.assertEqual(locations.groups_holding(repos, a / "x" / "y.md"), [repos[0]])
        self.assertEqual(locations.groups_holding(repos, b), [repos[1]])
        self.assertEqual(locations.groups_holding(repos, work / "y.md"), [])
        self.assertEqual(main.mention_repo(repos, None, str(a / "x" / "y.md")), repos[0])
        with self.assertRaises(ValueError):
            main.mention_repo(repos, None, str(work / "y.md"))   # nor the current folder: the tests'


class AgreementTests(Fixture):
    """The places that keep their own spelling (each in tests.test_locations_static.ALLOWED, with why) say the same."""

    def test_one_installation_folder(self):
        self.assertEqual(main.ROOT, locations.ROOT)
        self.assertIs(executable.ROOT, locations.ROOT)
        self.assertIs(health.ROOT, locations.ROOT)

    def test_main_before_swall_is_imported(self):
        # entry() hands the session hooks over with ROOT / "data", the start checks ROOT / "runtime/portable.json".
        seen = []
        with patch.object(main, "_session_hook", side_effect=lambda args, data: seen.append(data) or 0):
            self.assertEqual(main.entry(["handoff-inbox"]), 0)
        self.assertEqual(seen, [locations.data_dir(main.ROOT)])
        source = Path(main.__file__).read_text("utf-8")
        self.assertIn('raise SystemExit(_session_hook(sys.argv[1:], ROOT / "data"))', source)
        self.assertEqual(main.ROOT / "data", locations.data_dir(main.ROOT))
        self.assertIn('(ROOT / "runtime/portable.json").is_file()', source)
        self.assertEqual(main.ROOT / "runtime/portable.json", locations.runtime_versions(main.ROOT))

    def test_the_session_hooks_handoff_folders(self):
        data = self.root / "data"
        for spelled, name in ((session_inbox.inbox_dir, "inbox"), (session_inbox.claimed_dir, "claimed"),
                              (session_inbox.expired_dir, "expired"), (session_inbox.rung_dir, "rung"),
                              (session_inbox.bells_dir, "bells")):
            self.assertEqual(Path(spelled(data)), locations.handoff_dir(data) / name)

    def test_the_update_worker(self):
        # It runs copied out of the installation, without swall (maintenance.worker).
        self.assertEqual(replace_portable.VERSIONS, locations.VERSIONS)
        self.assertEqual(replace_portable.component_dir("python", "3.13.1"), locations.PYTHON)
        source = Path(replace_portable.__file__).read_text("utf-8")
        self.make_portable()
        for spelled, path in (('root / "runtime/cpython/python.exe"', locations.bundled_python(self.root)),
                              ('root / "data/update/stage"', locations.update_stage(self.root)),
                              ('root / "data/tray.lock"', locations.data_dir(self.root) / "tray.lock")):
            with self.subTest(spelled=spelled):
                self.assertIn(spelled, source)
                self.assertEqual(eval(spelled, {"root": self.root}), path)

    def test_the_data_files_the_installer_and_the_hooks_keep(self):
        self.assertEqual(installer.identity_records(self.root), self.root / "data/claude-identity.json")
        # uninstall_mac.sh tells a version that keeps them by this name in install_snapshot.py.
        self.assertIn("'claude-identity.json'", (ROOT / "uninstall_mac.sh").read_text("utf-8"))
        self.assertIn(installer.IDENTITY_RECORDS, (ROOT / "install_snapshot.py").read_text("utf-8"))
        self.assertEqual(hooks.registry(self.root), self.root / "data/hook_folders.json")

    def test_uninstalling_without_swall_spells_what_locations_says(self):
        # install_snapshot._Bare: for an installation whose swall cannot be imported.
        bare = installer._Bare(ImportError("no swall"))
        with patch.dict(os.environ, DOTBRIDGE_TEST_FOLDER=str(self.root / "elsewhere")):
            for value in ("${DOTBRIDGE_TEST_FOLDER}/a", "work/../w", "~", str(self.root / "abs")):
                self.assertEqual(bare.resolve_config_value(value, self.root),
                                 locations.resolve_config_value(value, self.root))
        for portable_install in (False, True):
            if portable_install:
                self.make_portable()
            self.assertEqual(bare.data_dir(self.root), locations.data_dir(self.root))
            self.assertEqual(bare.config_path(self.root), locations.config_path(self.root))
            for platform in ("win32", "darwin"):
                with self.subTest(portable=portable_install, platform=platform), \
                        patch.object(sys, "platform", platform):
                    self.assertEqual(bare.interpreter(self.root), locations.interpreter(self.root))
                    for windowed in (False, True):
                        self.assertEqual(bare.venv_python(self.root, windowed=windowed),
                                         locations.venv_python(self.root, windowed=windowed))
                    self.assertEqual(bare.venv_python(self.root, windowed=True, platform="win32"),
                                     locations.venv_python(self.root, windowed=True, platform="win32"))
        with self.assertRaises(ImportError):
            bare.settings_file(self.root / "data")

    def test_uninstalling_takes_the_hooks_back_without_swall(self):
        # install_snapshot.py alone, its swall gone: unmerge_all still takes this installation's hooks and
        # BRIDGE_ME out of a linked working folder, and says what it cannot take back without swall.hooks.
        alone, work = self.root.parent / "alone", self.root.parent / "work"
        for folder in (alone, work, self.root / "data"):
            folder.mkdir()
        shutil.copyfile(ROOT / "install_snapshot.py", alone / "install_snapshot.py")
        write_json(self.root / "config.json", {"repos": [dict(key="o/a", path=str(self.root.parent / "clone"),
                                                              workdir=str(work), me="m")]})
        write_json(self.root / "data/hook_folders.json", {"folders": [], "globals": []})
        with patch("builtins.print"):
            installer.merge_settings(self.root, work, "m", False)
        self.assertIsNotNone(installer._hook_left(self.root, work, ()))   # positive control: they are there
        driver = ("import json, sys\nfrom pathlib import Path\nsys.path.insert(0, sys.argv[1])\n"
                  "import install_snapshot\n"
                  "residue = install_snapshot.unmerge_all(Path(sys.argv[2]), False, portable=True)\n"
                  "print(json.dumps(dict(residue=residue, swall=[m for m in sys.modules if m.startswith('swall')])))\n")
        result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", driver, str(alone), str(self.root)],
                                cwd=alone, capture_output=True, timeout=120, stdin=subprocess.DEVNULL)
        out = result.stdout.decode("utf-8", "replace")
        self.assertEqual(result.returncode, 0, out + result.stderr.decode("utf-8", "replace"))
        self.assertEqual(json.loads(out.splitlines()[-1]), dict(residue=[], swall=[]))
        self.assertIn("无法载入 swall.hooks", out)   # imported as a library, the installer speaks Chinese
        self.assertIsNone(installer._hook_left(self.root, work, ()))
        settings = work / ".claude/settings.local.json"
        self.assertFalse(settings.exists() and "BRIDGE_ME" in settings.read_text("utf-8"))


class CallerTests(Fixture):
    """What asks locations gets what the installation's layout says."""

    def test_handoff_commands_run_the_installations_python(self):
        with patch.object(handoff, "ROOT", self.root), patch.object(sys, "platform", "win32"):
            self.assertIn("venv/Scripts/python.exe", handoff._command("ff-reviewed", "b" * 24).replace("\\", "/"))
            self.make_portable()
            line = handoff._command("ff-reviewed", "b" * 24).replace("\\", "/")
            self.assertIn("runtime/cpython/python.exe", line)
            self.assertNotIn("venv", line)

    def test_a_handoff_card_runs_the_console_python_it_is_shown_from(self):
        pythonw = self.root / "runtime/cpython/pythonw.exe"
        with patch.object(handoff, "ROOT", self.root), patch.object(sys, "platform", "win32"), \
                patch.object(sys, "executable", str(pythonw)):
            line = handoff._invocation("send-status", "TASK_ID", runtime=True)
        self.assertIn(str(pythonw.with_name("python.exe")), line)
        self.assertNotIn("pythonw", line)

    def test_the_api_keys_are_kept_in_the_data_folder(self):
        from swall import credstore
        with patch.object(sys, "platform", "win32"):
            self.assertEqual(credstore._file(self.root, "api-openai"), self.root / "data/api-openai.enc")

    @unittest.skipUnless(os.name == "nt", "the scheduled scan's Windows job")
    def test_the_scheduled_scan_runs_the_windowed_python(self):
        from swall.tray import scan_job
        asked = []

        def twin(python, *, windowed):
            asked.append((python, windowed))
            raise LookupError("no scan started")

        with patch.object(scan_job.locations, "twin", side_effect=twin), self.assertRaises(LookupError):
            scan_job.ScanJob(self.root, "session", "01234567")
        self.assertEqual(asked, [(sys.executable, True)])

    def test_cleaning_up_after_a_portable_upgrade_needs_both_its_pythons(self):
        from swall import migration_portable
        names = ["main.py", "Dot Bridge.exe", "swall/VERSION", locations.VERSIONS,
                 locations.bundled_python_name(), locations.bundled_python_name(windowed=True)]
        for name in names:
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).touch()
        write_json(self.root / migration_portable.RECEIPT, dict.fromkeys(names[:3], "hash"))
        write_json(self.root / "config.json", {"repos": []})
        (self.root / locations.bundled_python_name(windowed=True)).unlink()
        with self.assertRaises(ValueError):
            migration_portable.prune(self.root)
        self.assertTrue(all((self.root / name).is_file() for name in names[:5]))

    def test_macos_review_windows_start_from_dot_bridge_app(self):
        app = self.root / "Dot Bridge.app/Contents/MacOS/python3"
        posix = type("Posix", (), {"name": "posix", "__getattr__": lambda self, name: getattr(os, name)})()
        calls = []
        with patch.object(desktop, "ROOT", self.root), patch.object(sys, "platform", "darwin"), \
                patch.object(desktop, "os", posix), patch.object(desktop, "_mac_bundle_python", return_value=app), \
                patch.object(desktop.subprocess, "Popen", side_effect=lambda argv, **kw: calls.append(argv)):
            for command in ("review", "drawer", "tray"):
                desktop.launch(command)
        self.assertEqual([argv[0] for argv in calls], [str(app), str(app), str(Path(sys.executable))])

    def test_the_setup_wizard_starts_with_the_installations_windowed_python(self):
        calls = []
        with patch.object(desktop, "ROOT", self.root), patch.object(desktop.subprocess, "Popen",
                                                                    side_effect=lambda argv, **kw: calls.append(argv)):
            desktop.launch("setup")
            self.make_portable()
            desktop.launch("setup")
        windowed = locations.venv_python(self.root, windowed=True) if os.name == "nt" else None
        if windowed is not None:
            self.assertEqual(calls[0][0], str(windowed))
        self.assertEqual(calls[1][0], str(self.root / "runtime/cpython/pythonw.exe"))

    def test_an_update_downloads_where_the_layout_says(self):
        payload = b"setup"
        import hashlib
        name = "setup.exe"
        manifest = {"assets": {name: {"size": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}}}

        class Response:
            def __init__(self):
                self.left = payload

            def read(self, size):
                block, self.left = self.left[:size], self.left[size:]
                return block

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        for portable_install, stage in ((False, "data/update"), (True, "data/update/stage")):
            with self.subTest(portable=portable_install), patch.object(sys, "platform", "win32"):   # Setup.exe
                if portable_install:
                    self.make_portable()
                _, folder = updates._download(self.root, manifest, "https://example.invalid/x", name,
                                              lambda url: Response())
                self.assertEqual(folder.parent, self.root / stage)

    def test_the_update_supervisor_starts_the_venvs_windowed_python_again(self):
        started = []
        with patch.object(updates.subprocess, "Popen") as popen:
            popen.return_value.stdout.readline.return_value = b"started\n"
            updates._launch(self.root, ["setup"], self.root / "data/update/x")
            argv = popen.call_args.args[0]
        folder, tray, python, *command = argv[argv.index(updates._SUPERVISOR) + 1:]
        self.assertEqual((Path(tray), Path(python), command),
                         (self.root / "data/tray.json", locations.venv_python(self.root, windowed=True), ["setup"]))
        # The supervisor itself, run with what it is given: Dot Bridge runs again with that Python.
        write_json(self.root / "data/tray.json", {"session": "s", "left": "update"})
        (self.root / "data/update/x").mkdir(parents=True)

        def run(command, **options):
            started.append(command)
            return type("Child", (), {"wait": staticmethod(lambda: 0)})()

        with patch.object(sys, "argv", ["-c", folder, tray, python, *command]), patch("subprocess.Popen", run), \
                patch("builtins.print"):
            exec(compile(updates._SUPERVISOR, "supervisor", "exec"), {})
        self.assertEqual(started, [["setup"], [python, "-I", "main.py", "open"]])

    def test_the_selftest_knows_the_installations_python_in_each_layout(self):
        from swall import i18n, scan
        config = dict(json.loads((ROOT / "config.example.json").read_text("utf-8-sig")), repos=[])
        store = Store(self.root / "data")
        runs = (("portable", self.root / "runtime/cpython/python.exe", self.root / "elsewhere", "venv_ok"),
                ("portable", self.root / "venv/Scripts/python.exe", self.root / "venv", "venv_other"),
                ("script", Path(sys.executable), self.root / "venv", "venv_ok"),
                ("script", Path(sys.executable), self.root / "elsewhere", "venv_other"))
        for layout, executable, prefix, expected in runs:
            with self.subTest(layout=layout, executable=executable, prefix=prefix):
                if layout == "portable" and not locations.bundled(self.root):
                    self.make_portable()
                if layout == "script":
                    (self.root / "runtime/portable.json").unlink(missing_ok=True)
                with patch.object(sys, "executable", str(executable)), patch.object(sys, "prefix", str(prefix)), \
                        patch.object(sys, "base_prefix", str(self.root / "base")), \
                        patch.object(scan, "gh_command", side_effect=FileNotFoundError("gh")):
                    lines, _ = scan.install_selftest(config, store, "en")
                self.assertEqual(lines[1], i18n.t("install_check_" + expected, "en"))

    def test_the_devices_status_reads_one_installation(self):
        # The login (for the device alarm) and the instruction files are both of the given installation, or of the
        # data folder's when none is given (devices.status).
        store = Store(self.root / "data")
        with store.edit() as state:
            state["devices"] = dict(status="alarm", warning=devices.LOGIN_NEEDED, repo=dict(key="o/devices", me="m"))
        for given, expected in ((None, self.root), (self.root / "other", self.root / "other")):
            with self.subTest(root=given):
                seen = []
                with patch.object(devices, "_signed_in", side_effect=lambda root: seen.append(("login", root))), \
                        patch.object(devices.hooks, "status", side_effect=lambda root, *a: seen.append(("status", root))), \
                        patch.object(devices.hooks, "files", side_effect=lambda root, *a: seen.append(("files", root))):
                    devices.status(store, None, given)
                self.assertEqual(seen, [("login", expected), ("status", expected), ("files", expected)])


if __name__ == "__main__":
    unittest.main()
