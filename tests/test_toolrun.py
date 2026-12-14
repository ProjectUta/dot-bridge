import ast
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from swall import gitio, identity, send, toolrun
import install_snapshot


class LauncherTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.exe = Path(sys.executable).resolve()
        self.config = dict(git_path=str(self.exe), gh_path=str(self.exe), repos=[])
        self.tools = toolrun.Tools(self.config, root=self.root)
        hooks = patch.object(gitio, "HOOKS", self.root / "hooks")
        hooks.start()
        self.addCleanup(hooks.stop)
        # The keychain step has its own tests and must not touch this account.
        keychains = patch.object(toolrun, "_mac_keychains")
        keychains.start()
        self.addCleanup(keychains.stop)

    def test_process_environment_for_git_gh_login_and_snapshot(self):
        hostile = dict(GIT_CONFIG_COUNT="4", GIT_DIR="bad", GH_HOST="bad", GH_TOKEN="bad",
                       GITHUB_TOKEN="bad", GITHUB_ENTERPRISE_TOKEN="bad", SSH_ASKPASS="bad",
                       GIT_CONFIG_SYSTEM="bad", GH_CONFIG_DIR="bad", GH_DEBUG="api", NETRC="bad")
        done = subprocess.CompletedProcess([], 0, b"", b"")
        with patch.dict(os.environ, hostile, PATH="untrusted", XDG_CONFIG_HOME=str(self.root / "xdg")), \
                patch.object(subprocess, "run", return_value=done) as run, \
                patch.object(subprocess, "Popen") as popen:
            gitio.Git(self.repo, tools=self.tools).run("rev-parse", "HEAD")
            program, gh = send.gh_command(self.config, None, timeout=20)
            gh([program, "api", "user"])
            self.tools.login(self.root)
            with patch.object(toolrun, "configuration", return_value=self.config):
                install_snapshot.revision_sha(self.repo, self.root, "HEAD")
            self.assertEqual(os.environ["GIT_DIR"], "bad")
        self.assertEqual(run.call_count, 3)
        popen.assert_called_once()
        self.assertEqual(popen.call_args.args[0][1:], ["auth", "login", "--hostname", "github.com",
                                                       "--git-protocol", "https", "--web"])
        for call in [*run.call_args_list, popen.call_args]:
            self.assertEqual(call.args[0][0], str(self.exe))
            self.assertEqual(call.kwargs["stdin"], subprocess.DEVNULL)
            env = call.kwargs["env"]
            self.assertEqual(hostile.keys() & env.keys(), {"GH_CONFIG_DIR"})
            self.assertEqual(Path(env["GH_CONFIG_DIR"]), self.root / "xdg/gh")
            root = toolrun.ROOT if "api" in call.args[0] else self.root
            for key in ("HOME", "USERPROFILE", "XDG_CONFIG_HOME"):
                self.assertEqual(Path(env[key]), root / "data/git-home")
            if os.name == "nt":
                self.assertEqual(env["HOMEDRIVE"] + env["HOMEPATH"], env["HOME"])
            self.assertEqual(env["GIT_CONFIG_GLOBAL"], str(root / "data/gitconfig"))
            self.assertEqual(env["GIT_CONFIG_NOSYSTEM"], "1")
            self.assertEqual(env["GIT_TERMINAL_PROMPT"], "0")
            self.assertEqual(env["PATH"].split(os.pathsep), [str(self.exe.parent), *toolrun.system_dirs()])

    @unittest.skipUnless(os.name == "nt", "Windows child error mode")
    def test_child_error_mode_is_set_before_each_spawn(self):
        import ctypes
        from unittest.mock import MagicMock
        kernel = ctypes.windll.kernel32
        with patch.object(kernel, "GetErrorMode", return_value=0x4), \
                patch.object(kernel, "SetErrorMode") as set_mode:
            def spawn(*args, **kwargs):
                set_mode.assert_called_once_with(0x8007)
                set_mode.reset_mock()
                child = MagicMock()
                child.__enter__.return_value.stdout.read.return_value = b""
                return child

            with patch.object(subprocess, "run", side_effect=spawn), \
                    patch.object(subprocess, "Popen", side_effect=spawn):
                self.tools.run("git", ["--version"], timeout=5)
                self.tools.run("gh", ["--version"], timeout=5)
                self.tools.login(self.root)
                toolrun.read_prefix([str(self.exe)], {}, 1, 5)

    @unittest.skipUnless(os.name == "nt", "Git for Windows layout")
    def test_mingw_path_with_fake_programs_only(self):
        exe = self.root / "mingw64/bin/git.exe"
        shell = self.root / "usr/bin/sh.exe"
        for path in (exe, shell):
            path.parent.mkdir(parents=True)
            path.touch()
        with patch.object(subprocess, "Popen", side_effect=AssertionError("fixture must never run")):
            tools = toolrun.Tools(dict(git_path=str(exe)), root=self.root)
            self.assertEqual(tools.environment()["PATH"].split(os.pathsep),
                             [str(exe.parent), str(shell.parent), *toolrun.system_dirs()])

    def test_dugite_link_preserves_bin_directory_for_gh(self):
        package = self.root / "runtime/git-test"
        entry = package / "bin/git"
        with patch.object(toolrun.sys, "platform", "darwin"), \
                patch.object(toolrun, "resolve_executable", return_value=str(package / "libexec/git-core/git")):
            tools = toolrun.Tools(dict(git_path=str(entry)), root=self.root)
            self.assertEqual(tools.path("git"), str(entry))
            self.assertEqual(tools.environment()["GIT_EXEC_PATH"], str(package / "libexec/git-core"))
        with patch.object(toolrun.sys, "platform", "darwin"), \
                patch.object(toolrun, "resolve_executable", return_value=str(self.root / "outside")), \
                self.assertRaises(PermissionError):
            toolrun.Tools(dict(git_path=str(entry)), root=self.root).path("git")

    def test_no_fallback_when_configured_path_fails(self):
        for path in ("git", str(self.root / "missing")):
            with self.assertRaises(FileNotFoundError):
                toolrun.Tools({"git_path": path}).path("git")
        with patch.object(toolrun.sys, "platform", "darwin"), \
                patch.object(toolrun, "resolve_executable", return_value="/usr/bin/git"), \
                self.assertRaises(FileNotFoundError):
            toolrun.Tools({}).path("git")

    def test_only_github_https_network_commands_receive_helper(self):
        url = "https://github.com/example-org/sample.git"
        git = gitio.Git(self.repo, tools=self.tools)
        for remote in (url, "git@github.com:example-org/sample", "https://github.com.example.invalid/a/b",
                       "https://example.invalid/a/b", "https://x@github.com/a/b"):
            for args in (("fetch", "origin"), ("push", "origin"), ("ls-remote", "origin", "HEAD"),
                         ("clone", "--", remote, "repo"), ("ls-remote", "--get-url", url), ("log",)):
                done = subprocess.CompletedProcess([], 0, remote.encode(), b"")
                with self.subTest(remote=remote, args=args), patch.object(subprocess, "run", return_value=done) as run:
                    git.run(*args)
                    command = run.call_args.args[0]
                    expected = remote == url and "--get-url" not in args and args[0] != "log"
                    helper = f'credential.https://github.com.helper=!"{self.exe.as_posix()}" auth git-credential'
                    self.assertEqual(helper in command, expected)
                    self.assertEqual("credential.helper=" in command, expected)
                    if expected:
                        index = command.index(helper)
                        self.assertEqual(command[index-3:index], ["-c", "credential.helper=", "-c"])
                        self.assertLess(index, command.index(args[0]))
                        self.assertIn("http.followRedirects=false", command)
                        self.assertEqual(run.call_args.kwargs["env"]["GIT_ALLOW_PROTOCOL"], "https")
                    if "origin" in args:
                        preflight = run.call_args_list[0].args[0]
                        self.assertIn("get-url", preflight)
                        self.assertEqual("--push" in preflight, args[0] == "push")
                        self.assertNotIn(helper, preflight)

    @unittest.skipUnless(shutil.which("git"), "Git unavailable")
    def test_real_git_only_reads_private_global(self):
        try:
            tools = toolrun.Tools({}, root=self.root)
            tools.path("git")
        except FileNotFoundError:
            self.skipTest("No usable Git")
        private = self.root / "data/gitconfig"
        private.parent.mkdir()
        private.write_text("[dotbridge]\n\tprivate = true\n", "ascii")
        other = self.root / ".gitconfig"
        other.write_text("[dotbridge]\n\tforeign = true\n", "ascii")
        with patch.dict(os.environ, HOME=str(self.root), GIT_CONFIG_SYSTEM=str(other),
                        GIT_CONFIG_GLOBAL=str(other), XDG_CONFIG_HOME=str(self.root)):
            result = tools.run("git", ["config", "--list", "--show-origin", "--name-only"],
                               timeout=10, cwd=self.repo, check=True)
        lines = result.stdout.decode().splitlines()
        self.assertEqual(len(lines), 1, lines)
        origin, key = lines[0].split("\t")
        self.assertEqual(key, "dotbridge.private")
        self.assertEqual(Path(origin.removeprefix("file:").strip('"')), private)


class IdentityTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.private = self.root / "data/gitconfig"
        self.private.parent.mkdir()
        self.private.touch()
        self.global_config = self.root / ".gitconfig"
        home = patch.dict(os.environ, HOME=str(self.root), XDG_CONFIG_HOME=str(self.root / "xdg"),
                          GIT_CONFIG_GLOBAL=str(self.root / "ignored"), EMAIL="ignored@example.invalid")
        home.start()
        self.addCleanup(home.stop)
        hooks = patch.object(gitio, "HOOKS", self.root / "hooks")
        hooks.start()
        self.addCleanup(hooks.stop)
        self.tools = toolrun.Tools({}, root=self.root)
        try:
            self.git = gitio.Git(self.repo, tools=self.tools)
        except FileNotFoundError:
            self.skipTest("Git unavailable")

    def test_commit_tree_imports_only_two_global_values_once(self):
        self.global_config.write_text(
            '[user]\nname = "Sample #1"\nemail = sample@example.invalid\n'
            '[credential]\nhelper = unrelated\n[alias]\nother = status\n', "utf-8")
        self.git.run("init", "--bare")
        tree = self.git.run("mktree", input=b"").stdout.strip().decode()
        before = self.tools.run("git", ["-c", "user.useConfigOnly=true", "commit-tree", tree, "-m", "test"],
                                cwd=self.repo, timeout=10)
        self.assertNotEqual(before.returncode, 0)
        with patch.object(subprocess, "run", wraps=subprocess.run) as run:
            oid = self.git.text("commit-tree", tree, "-m", "test")
            self.assertEqual(self.git.commit_author(oid), ["Sample #1", "sample@example.invalid"])
            self.global_config.unlink()
            self.assertEqual(identity.ensure(self.tools), dict(name="Sample #1", email="sample@example.invalid",
                                                               source="imported"))
        exceptions = []
        for call in run.call_args_list:
            env = call.kwargs["env"]
            if "GIT_CONFIG_GLOBAL" not in env:
                self.assertNotIn("GIT_CONFIG_NOSYSTEM", env)
                exceptions.append(call.args[0])
        self.assertEqual(exceptions, [[self.git.program, "config", "--global", "--get", field]
                                      for field in ("user.name", "user.email")])
        self.assertNotRegex(self.private.read_text("utf-8"), "credential|unrelated|alias")
        after = self.tools.run("git", ["-c", "user.useConfigOnly=true", "commit-tree", tree, "-m", "test"],
                               cwd=self.repo, timeout=10)
        self.assertEqual(after.returncode, 0)

    def test_previous_identity_source_is_still_recognized(self):
        self.private.write_text("[user]\nname = Existing\nemail = user@example.invalid\n"
                                "[sage]\nidentitySource = github\n", "utf-8")
        self.assertEqual(identity.existing(self.tools)["source"], "github")
        self.assertEqual(identity.ensure(self.tools)["source"], "github")
        for key in ("core.attributesFile", "core.excludesFile"):
            result = self.tools.run("git", ["config", "--global", "--get", key], timeout=5, check=True)
            path = Path(result.stdout.decode().strip())
            self.assertEqual(path, self.root / "data/git-empty")
            self.assertEqual(path.read_bytes(), b"")
        self.assertEqual(identity.existing(self.tools)["source"], "github")

    def test_git_skips_profile_attributes_ignore_and_netrc(self):
        xdg = self.root / "xdg/git"
        xdg.mkdir(parents=True)
        (xdg / "attributes").write_text("*.txt -text\n", "ascii")
        (xdg / "ignore").write_text("*.txt\n", "ascii")
        (self.root / ".netrc").touch()
        (self.root / "_netrc").touch()
        self.git.run("init")
        self.assertIn(b"unspecified", self.git.run("check-attr", "text", "--", "a.txt").stdout)
        (self.repo / "a.txt").touch()
        self.assertIn(b"a.txt", self.git.run("ls-files", "--others", "--exclude-standard").stdout)
        home = Path(self.tools.environment()["HOME"])
        self.assertEqual(list(home.iterdir()), [])
        (home / "_netrc").touch()
        with self.assertRaises(PermissionError):
            self.tools.environment()

    def test_partial_config_keeps_existing_name(self):
        self.private.write_text("[user]\nname = Existing\n", "utf-8")
        self.global_config.write_text("[user]\nname = Other\nemail = new@example.invalid\n", "utf-8")
        self.assertEqual(identity.ensure(self.tools), dict(name="Existing", email="new@example.invalid",
                                                          source="imported"))

    def test_github_fallback_persists_only_an_account_matching_the_login(self):
        original = self.tools.run
        account = {"login": "sample-account", "id": 42, "email": "private@example.invalid"}
        def fake(name, args, **kwargs):
            if name == "git":
                return original(name, args, **kwargs)
            self.assertEqual((name, args), ("gh", ["api", "user"]))
            import json
            return subprocess.CompletedProcess([], 0, json.dumps(account).encode())
        with patch.object(self.tools, "run", side_effect=fake):
            self.assertEqual(identity.ensure(self.tools, "another-account"), identity.MISSING)
            row = identity.ensure(self.tools, "sample-account")
        self.assertEqual(row, dict(name="sample-account", email="42+sample-account@users.noreply.github.com",
                                   source="github"))
        self.assertEqual(identity.ensure(self.tools), row)
        self.assertNotIn("private@example.invalid", self.private.read_text("utf-8"))

    def test_missing_identity_stops_before_any_index_work(self):
        with patch.object(self.git, "run", side_effect=AssertionError), self.assertRaisesRegex(ValueError, "安装引导"):
            send._build(self.git, "unused", {}, "test", self.private.parent)

    def test_invalid_values_never_reach_private_config(self):
        for name, email in [(b"x\n[alias]", b"x@example.invalid"), (b"x\x7f", b"x@example.invalid"),
                            (b"x" * 129, b"x@example.invalid"), (b"x", b"bad"), (b"x", b"x@y\r"),
                            (b"x", b"x@a\n"), (b"x", b"a" * 254 + b"@b")]:
            with self.subTest(name=name, email=email), patch.object(self.tools, "run", side_effect=[
                    subprocess.CompletedProcess([], 1, b""),
                    subprocess.CompletedProcess([], 0, name + b"\n"),
                    subprocess.CompletedProcess([], 0, email + b"\n")]):
                self.assertEqual(identity.ensure(self.tools), identity.MISSING)
                self.assertEqual(self.private.read_bytes(), b"")


class LaunchBoundaryTests(unittest.TestCase):
    def test_no_direct_git_or_gh_subprocess(self):
        base = Path(__file__).resolve().parents[1]
        for path in [*(base / "swall").rglob("*.py"), base / "install_snapshot.py", base / "main.py"]:
            if path.name == "toolrun.py":
                continue
            tree = ast.parse(path.read_text("utf-8-sig"))
            aliases = {"subprocess"}
            direct = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    aliases.update(a.asname or a.name for a in node.names if a.name == "subprocess")
                if isinstance(node, ast.ImportFrom) and node.module == "subprocess":
                    direct.update(a.asname or a.name for a in node.names)
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                fn = ast.unparse(node.func)
                if fn not in direct and fn.split(".")[0] not in aliases:
                    continue
                if path.name in ("gitio.py", "send.py"):
                    self.assertNotIn(fn.split(".")[-1], {"run", "Popen", "call", "check_output", "check_call"})
                command = ast.unparse(node)
                self.assertNotRegex(command, r"""(?i)\b(?:git|gh)(?:\.exe)?\b""", f"{path.name}:{node.lineno}")
        self.assertNotIn("/usr/bin/git ", (base / "install_mac.sh").read_text("utf-8"))


class MacKeychainTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.account = self.base / "account"
        self.home = self.base / "data/git-home"
        self.home.mkdir(parents=True)
        entry = type("Entry", (), {"pw_dir": str(self.account)})
        if os.name != "nt":
            pwd = patch("pwd.getpwuid", return_value=entry)
            pwd.start()
            self.addCleanup(pwd.stop)
        tried = patch.object(toolrun, "_keychains_tried", set())
        tried.start()
        self.addCleanup(tried.stop)
        self.login = self.account / "Library/Keychains/login.keychain-db"
        self.outside = self.base / "elsewhere.keychain-db"
        # What `security` reports for each HOME: (search list, default).
        self.state = {str(self.account): ([self.login, self.outside], [self.login]), str(self.home): ([], [])}
        self.writes = []

    def security(self, args, *, env, **kwargs):
        self.assertEqual(args[0], toolrun._SECURITY)
        self.assertEqual(set(env), {"HOME", "PATH"})
        self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)
        self.assertLessEqual(kwargs["timeout"], 5)
        listed, default = self.state[env["HOME"]]
        if "-s" in args:
            self.writes.append((env["HOME"], args[1:]))
            return subprocess.CompletedProcess(args, 0, b"", b"")
        rows = listed if args[1] == "list-keychains" else default
        if not rows:
            return subprocess.CompletedProcess(args, 1, b"", b"")
        return subprocess.CompletedProcess(args, 0, "".join(f'    "{p}"\n' for p in rows).encode(), b"")

    def prepare(self):
        with patch.object(subprocess, "run", side_effect=self.security):
            toolrun._mac_keychains(self.home)

    @unittest.skipIf(os.name == "nt", "macOS keychains")
    def test_mirrors_the_account_list_and_default_into_the_private_home(self):
        self.prepare()
        login = str(self.login).removesuffix("-db")
        # Only keychains of this account are copied, the default included.
        self.assertEqual(self.writes, [(str(self.home), ["list-keychains", "-d", "user", "-s", login]),
                                       (str(self.home), ["default-keychain", "-d", "user", "-s", login])])
        self.assertTrue((self.home / "Library/Preferences").is_dir())

    @unittest.skipIf(os.name == "nt", "macOS keychains")
    def test_matching_state_is_left_alone_and_stale_state_is_repaired(self):
        self.state[str(self.home)] = ([self.login], [self.login])
        self.prepare()
        self.assertEqual(self.writes, [])
        toolrun._keychains_tried.clear()
        self.state[str(self.home)] = ([self.login], [])
        self.prepare()
        self.assertEqual([w[1][0] for w in self.writes], ["list-keychains", "default-keychain"])

    @unittest.skipIf(os.name == "nt", "macOS keychains")
    def test_tries_once_per_process_even_after_a_failure(self):
        with patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("security", 5)) as run:
            toolrun._mac_keychains(self.home)
            toolrun._mac_keychains(self.home)
        self.assertEqual(run.call_count, 1)

    @unittest.skipIf(os.name == "nt", "macOS keychains")
    def test_linked_library_or_missing_source_changes_nothing(self):
        target = self.base / "target"
        target.mkdir()
        (self.home / "Library").symlink_to(target, target_is_directory=True)
        self.prepare()
        self.assertEqual((self.writes, list(target.iterdir())), ([], []))
        (self.home / "Library").unlink()
        for source in (([], [self.login]), ([self.login], []), ([self.outside], [self.outside])):
            toolrun._keychains_tried.clear()
            self.state[str(self.account)] = source
            self.prepare()
            self.assertEqual(self.writes, [])
            self.assertFalse(os.path.lexists(self.home / "Library"))

    def test_environment_prepares_the_list_only_on_macos(self):
        root = self.base / "install"
        (root / "data").mkdir(parents=True)
        exe = Path(sys.executable).resolve()
        tools = toolrun.Tools(dict(git_path=str(exe), gh_path=str(exe), repos=[]), root=root)
        for platform, expected in (("darwin", 1), ("linux", 0), ("win32", 0)):
            with patch.object(sys, "platform", platform), patch.object(toolrun, "_mac_keychains") as prepare:
                tools.environment()
            self.assertEqual(prepare.call_count, expected, platform)
            if expected:
                prepare.assert_called_once_with(root / "data/git-home")
