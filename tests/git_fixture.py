import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from swall.gitio import Git


class RepositoryFixture(unittest.TestCase):
    """Seed two independent clones once, then give each test its own origin and clones."""

    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        root = Path(temp.name)
        hooks = patch("swall.gitio.HOOKS", root / "hooks")
        hooks.start()
        cls.addClassCleanup(hooks.stop)
        # Keep every test commit independent of the developer's Git identity.
        install = root / "install"
        (install / "data").mkdir(parents=True)
        (install / "data/gitconfig").write_text(
            f"[user]\nname = {cls.author}\nemail = {cls.email}\n", "utf-8")
        tools_root = patch("swall.toolrun.ROOT", install)
        tools_root.start()
        cls.addClassCleanup(tools_root.stop)
        cls.seed = root / "seed"
        cls.seed.mkdir()
        setup = Git(cls.seed)
        setup.run("init", "--bare", "--initial-branch=main", "origin.git")
        for index, name in enumerate(cls.clone_names):
            # Set autocrlf at clone time: a later clone checks out the seed commit, and a system-wide
            # core.autocrlf=true (common on Windows) would leave CRLF files that git then sees as local edits.
            setup.run("clone", "-c", "core.autocrlf=false", str(cls.seed / "origin.git"), name)
            clone = Git(cls.seed / name)
            clone.run("config", "user.name", cls.author)
            clone.run("config", "user.email", cls.email)
            clone.run("config", "core.autocrlf", "false")
            if index == 0:
                cls.seed_files(clone.repo)
                clone.run("add", "--all")
                clone.run("commit", "-m", "seed")
                clone.run("push", "origin", "main")

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        shutil.copytree(self.seed, self.folder, dirs_exist_ok=True)
        self.origin = self.folder / "origin.git"
        self.clones = [Git(self.folder / name) for name in self.clone_names]
        for clone in self.clones:
            clone.run("remote", "set-url", "origin", str(self.origin))
