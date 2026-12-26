"""Where Dot Bridge's own things are on this device, and a group's folders: worked out here, nowhere else.

An installation is one folder (ROOT, for the one running): the program and config.json in it, its data in data/ (with
settings.json, the handoff files in data/handoff and an update being downloaded in data/update), and the Python it
runs on, in one of three layouts (interpreter):

- a portable install (Windows; runtime/portable.json lists what is in runtime/): its own Python in runtime/cpython;
- a script install: the venv in venv/ (venv/Scripts/python.exe on Windows, venv/bin/python on macOS);
- on macOS, the windows start from the Python inside Dot Bridge.app, a link to the venv's, so that the menu bar says
  Dot Bridge (mac_app_python; only while the app is this installation's).

config.json and the files in data/ keep a portable install's own folders relative to it ("./work"), so that the folder
can be moved: read_config reads config.json with them made absolute again (swall.portable.paths, as state.read_json
does for data/). A group's folders are its clone (repo["path"]) and the working folder linked to it (repo["workdir"]),
as config.json has them: relative to the installation, with variables and ~ (resolve_config_value).

Standard library only, and no other module of Dot Bridge when imported: swall.health and install_snapshot.py use it
before anything else can be trusted (read_config imports swall.portable when it is called). main.py keeps its own
ROOT, swall/session_inbox.py its own path to data/handoff (the session hooks' smallest installation is main.py and
that module), and swall/replace_portable.py its own paths (the portable update worker, run copied out of the
installation); tests.test_locations checks they agree with this one. tests.test_locations_static finds any other place
that builds one of these paths itself.
"""
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
DATA = "data"
CONFIG = "config.json"
SETTINGS = "settings.json"
HANDOFF = "handoff"
UPDATE = "update"
VENV = "venv"
RUNTIME = "runtime"
VERSIONS = "runtime/portable.json"   # relative, as a portable release lists its files
PYTHON = "runtime/cpython"
MAC_APP = "Applications/Dot Bridge.app"   # in the home folder (install_mac.sh puts it there)


def _root(root):
    return ROOT if root is None else Path(root)


def data_dir(root=None):
    """An installation's data folder (this installation's when root is None)."""
    return _root(root) / DATA


def config_path(root=None):
    """An installation's config.json."""
    return _root(root) / CONFIG


def settings_file(data):
    """The settings file in a data folder, spelled as data is."""
    return Path(data) / SETTINGS


def handoff_dir(data):
    """The folder of the handoff files in a data folder, spelled as data is. A reader that must not follow a link
    there names it through state.safe_child(data, HANDOFF, ...), which checks each part."""
    return Path(data) / HANDOFF


def root_of_data(data):
    """The installation a data folder belongs to, spelled as the data folder is."""
    return Path(data).parent


def root_of_config(path, *, resolve=True):
    """The installation a config.json belongs to, resolved (as the hook commands written for it spell it); spelled as
    path is with resolve=False."""
    return Path(path).parent.resolve() if resolve else Path(path).parent


def gh_dir(root=None):
    """The GitHub CLI's own configuration of a portable install (GH_CONFIG_DIR)."""
    return data_dir(root) / "gh"


def gitconfig(root=None):
    """Dot Bridge's own Git configuration (GIT_CONFIG_GLOBAL): the identity its commits are made with."""
    return data_dir(root) / "gitconfig"


def runtime_dir(root=None):
    """The folder of the programs a portable install brings along (and of those Dot Bridge installs itself)."""
    return _root(root) / RUNTIME


def runtime_versions(root=None):
    """runtime/portable.json: there only in a portable install, with the versions of what runtime/ holds."""
    return _root(root) / VERSIONS


def bundled(root=None):
    """Whether an installation is a portable one."""
    return runtime_versions(root).is_file()


def bundled_python_dir(root=None):
    """The folder of a portable install's own Python."""
    return _root(root) / PYTHON


def bundled_python(root=None, *, windowed=False):
    """A portable install's own Python (pythonw.exe: the one without a console window)."""
    return _root(root) / bundled_python_name(windowed=windowed)


def bundled_python_name(*, windowed=False):
    """bundled_python relative to the installation, with /, as a portable release lists its files."""
    return f"{PYTHON}/{'pythonw.exe' if windowed else 'python.exe'}"


def update_dir(root=None):
    """The folder an update is downloaded into before it is installed."""
    return data_dir(root) / UPDATE


def update_stage(root=None):
    """Where an update is downloaded and checked: data/update/stage in a portable install (swall.replace_portable puts
    it in place from there), data/update in another."""
    return update_dir(root) / "stage" if bundled(root) else update_dir(root)


def venv_dir(root=None):
    """A script install's virtual environment."""
    return _root(root) / VENV


def venv_python(root=None, *, windowed=False, platform=None):
    """The interpreter of a script install's venv. windowed: the one without a console window (pythonw.exe on Windows;
    on macOS there is one interpreter). Windows is sys.platform "win32" here, for every caller; platform names the
    system for what only one system has (an old Windows venv, the macOS app bundle), whichever system checks it."""
    if (sys.platform if platform is None else platform) == "win32":
        return venv_dir(root) / "Scripts" / ("pythonw.exe" if windowed else "python.exe")
    return venv_dir(root) / "bin" / "python"


def mac_app(home=None):
    """Dot Bridge.app (macOS)."""
    return (Path.home() if home is None else Path(home)) / MAC_APP


def mac_app_files(app=None):
    """Dot Bridge.app's own Python and what makes it run as the venv's: (Contents/MacOS/python3, a link to the venv's
    python; Contents/lib, a link to the venv's lib; Contents/pyvenv.cfg, a copy of the venv's)."""
    contents = (mac_app() if app is None else Path(app)) / "Contents"
    return contents / "MacOS/python3", contents / "lib", contents / "pyvenv.cfg"


def mac_app_links(root=None):
    """What Dot Bridge.app's own Python is made from, in an installation's venv: (its python, its lib folder, its
    pyvenv.cfg), as mac_app_files names them. install_snapshot.build_dotbridge_app makes them, mac_app_python checks
    them."""
    venv = venv_dir(root)
    return venv_python(root, platform="darwin"), venv / "lib", venv / "pyvenv.cfg"


def mac_app_python(root=None):
    """The python in Dot Bridge.app that links to an installation's venv. The review window and the setup wizard
    started from it are named Dot Bridge in the menu bar and the Dock, not python. None when the links are not there,
    lead to another installation or another venv, or the bundle's pyvenv.cfg is not a plain file the same as the
    venv's (the venv was built again and Dot Bridge.app was not): then the venv's python, as before."""
    python, lib, cfg = mac_app_files()
    own_python, own_lib, own_cfg = mac_app_links(root)
    try:
        if (python.is_symlink() and lib.is_symlink() and cfg.is_file() and not cfg.is_symlink()
                and python.resolve() == own_python.resolve()
                and lib.resolve() == own_lib.resolve()
                and cfg.read_bytes() == own_cfg.read_bytes()):
            return python
    except OSError:
        pass
    return None


def interpreter(root=None, windowed=False, *, platform=None):
    """The Python an installation runs on, in whichever layout it has: a portable install's own (runtime/cpython),
    else the venv's; windowed, on macOS, Dot Bridge.app's when it is this installation's (mac_app_python)."""
    if bundled(root):
        return bundled_python(root, windowed=windowed)
    if windowed and (sys.platform if platform is None else platform) == "darwin":
        app = mac_app_python(root)
        if app is not None:
            return app
    return venv_python(root, windowed=windowed, platform=platform)


def runs_here(root=None, *, executable=None, prefix=None, base_prefix=None):
    """Whether this process runs on the installation's own Python (the selftest's check): a portable install's
    (runtime/cpython), else its venv's."""
    executable = sys.executable if executable is None else executable
    prefix = sys.prefix if prefix is None else prefix
    base_prefix = sys.base_prefix if base_prefix is None else base_prefix
    if bundled(root):
        return Path(executable).resolve().parent == bundled_python_dir(root)
    return prefix != base_prefix and Path(prefix).resolve() == venv_dir(root).resolve()


def twin(python, *, windowed):
    """The other interpreter beside a Windows Python: pythonw.exe (windowed, no console) or python.exe."""
    return Path(python).with_name("pythonw.exe" if windowed else "python.exe")


def read_config(path=None):
    """config.json (this installation's, or the one at path) as Dot Bridge reads it: its portable paths made absolute
    (swall.portable.paths)."""
    from .portable import paths
    path = config_path() if path is None else Path(path)
    config = paths(path, json.loads(path.read_text("utf-8-sig")), loading=True)
    if isinstance(config, dict) and config.get("api_backends"):
        from .apibackends import migrate
        migrate(config)
    return config


def resolve_config_value(value, root=None, *, strict=False):
    """A folder as config.json and the settings have it (a group's path or workdir, a folder the user chose):
    variables and ~ expanded, relative to the installation, resolved (strict: it must exist). main.validate_config
    stores every group's path this way."""
    return (_root(root) / Path(os.path.expandvars(value)).expanduser()).resolve(strict=strict)


def _folders(row, root, fields=("path", "workdir")):
    return [resolve_config_value(row[field], root) for field in fields if isinstance(row.get(field), str) and row[field]]


def group_folders(config, root=None):
    """Every group's folders on this device, resolved: its clone (path) and its linked working folder (workdir).
    Their contents come from the group's members, so no program Dot Bridge starts (Git, gh, the AI command lines)
    may come from inside them, even when PATH points there."""
    return tuple(folder for row in config.get("repos", ()) if isinstance(row, dict) for folder in _folders(row, root))


def linked_groups(config, folder, root=None):
    """The groups that work in folder (resolved first), a repository's default group before its others, those by name:
    the groups it is linked to (workdir) and an old whole-repository group whose clone it is (path), as that clone is
    the user's own. More than one only when they are groups of one repository (groupadmin.check_workdir). What a
    folder may be linked to, the session report there and taking the hooks back (hooks.take_back) all go by this."""
    target = Path(folder).expanduser().resolve()
    rows = [row for row in config["repos"] if isinstance(row, dict) and target in _folders(
        row, root, ("workdir",) if row.get("scope", "repo") == "bridge" or row.get("subgroup") else ("path", "workdir"))]
    return sorted(rows, key=lambda row: str(row.get("subgroup") or ""))


def groups_for_folder(config, folder, root=None):
    """(group entries, None) for the groups a folder is: those that work in it (linked_groups), or the one whose own
    clone it is (the session report, run by the hooks with the folder they are written in, and send without --group);
    else (None, "missing"), or (None, "ambiguous") when they are not different groups of one repository (config.json
    written by hand): two repositories' groups are never in one report. A letter's group is found inside a clone:
    groups_holding."""
    target = Path(folder).expanduser().resolve()
    rows = linked_groups(config, folder, root)
    rows += [row for row in config["repos"] if isinstance(row, dict) and not any(row is other for other in rows)
             and target in _folders(row, root, ("path",))]
    rows = [row for row in rows if row.get("path")]
    if len(rows) > 1:
        from .groups import group_github
        try:
            different = {(group_github(row).casefold(), row.get("subgroup")) for row in rows}
        except (AttributeError, TypeError, ValueError):
            return None, "ambiguous"
        repositories = {github for github, _ in different}
        if len(different) != len(rows) or len(repositories) != 1 or "" in repositories:
            return None, "ambiguous"
    return (rows, None) if rows else (None, "missing")


def groups_holding(repos, folder):
    """The groups whose clone holds folder or is it, as both are spelled (nothing resolved): a letter's path as
    given, made absolute, and a clone as main.validate_config stored it (main.mention_repo)."""
    folder = Path(folder)
    return [row for row in repos if folder.is_relative_to(Path(row["path"]))]


def group_clone(repo):
    """A group's own clone, absolute: what Dot Bridge fetches and reviews."""
    return Path(repo["path"]).absolute()


def reviewed_copy(repo):
    """The reviewed, read-only copy of a group's folder in its repository (bridgeroot.bridge_root: .bridge), as an
    absolute path: in the group's own clone (checked out at the reviewed commit for a bridge group). Handoff files
    and session reports point here, never at the .bridge folder of a working folder, whose version may differ. A clone
    of the user's own is never checked out: there they give a Git command instead (handoff.read_with_git)."""
    from .bridgeroot import bridge_root
    return group_clone(repo) / bridge_root(repo)
