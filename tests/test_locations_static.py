"""Where Dot Bridge keeps its own things is worked out in swall/locations.py only.

The installation's folder, data/ and its settings.json, config.json, the interpreter (runtime/cpython of a portable
install, venv/ of a script install, the macOS app bundle's), runtime/, data/handoff, and in the data folder update/
(an update's download), gh/ and gitconfig (a portable install's GitHub CLI and Git configuration); a group's folder as
config.json has it; in swall/handoff.py a group's clone: anywhere else, building one of these paths is a finding. The
check reads the abstract syntax tree, so it looks at paths being built, not at words: a sentence such as
"该仓库路径未在 config.json 中配置" is no finding, ``root / "config.json"`` is. Found are:

- a path joined from one of the names (``/``, ``joinpath``, ``Path(...)``, ``os.path.join`` (its first part too when
  that is written out), ``safe_child``, ``"/".join([...])``, parts passed with ``*``), or a relative path literal
  starting with one ("venv/bin/python", "data/tray.json", "runtime/cpython"); cpython and Dot Bridge.app anywhere in
  a part ("Applications/Dot Bridge.app"); update, gh and gitconfig after a data folder (``store.data / "update"``,
  ``data_dir(root) / "gh"``). A name is also a module's own constant of one (``FILE = "settings.json"``, then
  ``data / FILE``) or a name a loop or comprehension takes from a written-out list (``[data / n for n in
  ("settings.json",)]``);
- one of the names put after a folder in a string: ``f"{root}/data"``, ``str(root) + "/config.json"``,
  ``"data" + os.sep + name``, ``"{}/venv".format(root)``, ``"%s/handoff" % data``;
- the interpreter's name, or one of the names, next to another (``with_name("pythonw.exe")``, ``with_name("data")``);
- the installation's folder from ``__file__`` (``Path(__file__).resolve().parent`` in main.py, two levels up in
  swall/, three in swall/tray/), or from a data folder or a config.json, as their names say (``store.data.parent``,
  ``config_path.parents[0]``, ``Path(config_file).parent``, ``os.path.dirname(config_path)``), or whatever is named:
  ``path.parent.resolve()`` is how a config.json's installation was worked out (locations.root_of_config);
- a folder as config.json has it worked out again: ``expandvars`` and ``expanduser`` on one value
  (locations.resolve_config_value);
- in swall/handoff.py, a group's clone path (``repo["path"]``, ``repo.get("path")``): the workspace of a handoff once
  came from it; the clone is locations.group_clone.

Names of swall.locations (``locations.SETTINGS``) are no finding: they are its own. SOURCES are the files scanned;
ALLOWED lists the exceptions, each with its reason, ALLOWED_SCOPES whole classes or functions.
"""
import ast
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ("main.py", "install_snapshot.py", "install_venv.py", "swall/**/*.py")
NAMES = {"data": "data", "config.json": "config", "settings.json": "settings", "venv": "venv",
         "handoff": "handoff", "runtime": "runtime"}
ANYWHERE = {"cpython": "runtime", "Dot Bridge.app": "app"}      # a part anywhere in a path
IN_DATA = {"update", "gh", "gitconfig"}                         # a part right after a data folder
LITERAL = re.compile(r"(?:data|venv|handoff|runtime)[/\\]\S+|(?:Scripts|bin)[/\\]pythonw?(?:\.exe)?"
                     r"|[^\s/\\]*(?:[/\\][^/\\]+)*[/\\](?:cpython|Dot Bridge\.app)(?:[/\\].*)?"
                     r"|(?:cpython|Dot Bridge\.app)[/\\].*")
EXPANDS = {"expandvars", "expanduser"}
INTERPRETERS = {"python", "python.exe", "pythonw", "pythonw.exe", "python3"}
JOINERS = {"Path", "PurePath", "PurePosixPath", "PureWindowsPath", "joinpath"}   # every argument is a part
FIRST_IS_ROOT = {"join", "safe_child", "_safe_child"}                             # os.path.join(root, part, ...)
# A data folder or a config.json by its name (data, store.data, config_path, config_file, _group_config_path(), cfg):
# its .parent is the installation.
OWNERS = re.compile(r"(?:^|_)(?:config|cfg)(?:_|$)|(?:^|_)data$")
DATA = re.compile(r"(?:^|_)data$")                                # a data folder by its name (data_dir(): data)
SPELLED = re.compile(r"([/\\]?)(data|config\.json|settings\.json|venv|handoff|runtime)([/\\]|$)")
AFTER_FOLDER = re.compile(r"[/\\](data|config\.json|settings\.json|venv|handoff|runtime)(?=$|[/\\])")
PLACEHOLDER = re.compile(r"(?:\{[^{}]*\}|%[sr])[/\\](data|config\.json|settings\.json|venv|handoff|runtime)(?=$|[/\\])")
SEPARATORS = {"/", "\\"}

# (file, kind, the source text of the line, stripped): why it may stay.
ALLOWED = {
    ("main.py", "root", "ROOT = Path(__file__).resolve().parent"):
        "main.py imports nothing of swall at its top: the session hooks' smallest installation is main.py and "
        "swall/session_inbox.py, and a broken module must not keep scan from recording its start; "
        "tests.test_locations checks it is locations.ROOT",
    ("main.py", "data", 'data = store.data if store is not None else ROOT / "data"'):
        "entry()'s data folder, before anything of swall is imported (as above): the session hooks; "
        "tests.test_locations checks it is locations.data_dir",
    ("main.py", "data", 'raise SystemExit(_session_hook(sys.argv[1:], ROOT / "data"))'):
        "the session hooks, run before anything of swall is imported (as above); "
        "tests.test_locations checks it is locations.data_dir",
    ("main.py", "runtime", 'if sys.platform == "win32" and (ROOT / "runtime/portable.json").is_file():'):
        "whether to prepare the portable layout, before anything of swall is imported (as above: on a script install "
        "a broken swall module must not stop the session report's first line); "
        "tests.test_locations checks it is locations.bundled",
    ("install_snapshot.py", "root",
     "subprocess.run([*powershell, str(Path(__file__).resolve().parent / tray_script),"):
        "not an installation: the release this script came with (its own tray script)",
    ("install_snapshot.py", "root",
     "return data.parent if found and data == _locations().data_dir(data.parent) else None"):
        "not ours to work out: whose installation a bell's path in a folder's settings names, checked by data_dir",
    ("install_snapshot.py", "root", 'ico = (Path(__file__).parent / "swall/web/app.ico").read_bytes()'):
        "not an installation: the release this script came with (its icon for Dot Bridge.app)",
    ("install_snapshot.py", "root",
     "install(Path(__file__).resolve().parent, args.destination, args.revision, args.dry_run, args.backend,"):
        "not an installation: the release this script came with, installed from",
    ("install_snapshot.py", "root",
     "if (transaction.parent.resolve() != root.resolve() or not transaction.name.startswith(STAGING_PREFIX)"):
        "not worked out but checked: an update's staging folder must be right inside the installation it updates",
    ("install_venv.py", "root", "release = Path(__file__).resolve().parent"):
        "not an installation: the release this script came with, where the lock files are",
    ("swall/backends.py", "settings", 'settings = directory / "settings.json"'):
        "not ours: Antigravity's settings in the temporary folder an analysis runs it in",
    ("swall/health.py", "root",
     "own = (_fh_escape(r) for r in (str(ROOT), os.path.abspath(Path(__file__).parent.parent)))"):
        "the installation as the command line spelled it (through a junction or subst), next to the resolved "
        "locations.ROOT: to recognise frames faulthandler names either way",
    ("swall/health.py", "root", "root = data.parent.resolve() / data.name"):
        "not the installation: the data folder itself, its parent resolved, to check that logs stay inside it "
        "(_local_logs)",
    ("swall/hooks.py", "settings", 'claude = {targets()["Claude Code"].with_name("settings.json")}'):
        "not ours: Claude Code's own settings.json beside its CLAUDE.md",
    ("swall/hooks.py", "settings",
     'claude.update(Path(g["path"]).with_name("settings.json") for g in document["globals"]'):
        "not ours: Claude Code's own settings.json beside a CLAUDE.md the user agreed to",
    ("swall/remote_groups.py", "settings", 'theirs = hooks.targets()["Claude Code"].with_name("settings.json")'):
        "not ours: Claude Code's own settings.json, read only",
    ("swall/project_archive.py", "handoff",
     'base = ("projects/" if mode == "shared" else "dotbridge/") + slug if orphan else "handoff/" + stamp[:10]'):
        "not a path: the name of a Git branch in a project's repository",
    ("swall/replace_portable.py", "runtime", 'VERSIONS = "runtime/portable.json"'):
        "the update worker runs copied out of the installation, without the swall package (maintenance.worker); "
        "tests.test_locations checks it is locations.VERSIONS",
    ("swall/replace_portable.py", "runtime",
     'return "runtime/" + (COMPONENTS[key] if key == "python" else f"{COMPONENTS[key]}-{version}")'):
        "the update worker (as above); a component's folder as the update package names it; "
        "tests.test_locations checks the Python's is locations.PYTHON",
    ("swall/replace_portable.py", "runtime",
     'subprocess.run([root / "runtime/cpython/python.exe", "-IB", "main.py", "--help"],'):
        "the update worker (as above); tests.test_locations checks it is locations.bundled_python",
    ("swall/replace_portable.py", "data",
     'if (stage.resolve() != stage or stage.parent.parent != root / "data/update/stage"'):
        "the update worker (as above); tests.test_locations checks it is locations.update_stage",
    ("swall/replace_portable.py", "data", 'lock = root / "data/tray.lock"'):
        "the update worker (as above); tests.test_locations checks it is in locations.data_dir",
    ("swall/remove_portable.py", "data", 'home = root / "data/update" if "stage" in job else root.parent'):
        "the uninstall worker runs copied out of the installation, without the swall package (maintenance.worker); "
        "tests.test_install_portable runs it for real where maintenance.worker_home puts it",
    ("swall/remove_portable.py", "runtime",
     'whole = all((root / name).exists() for name in ("Uninstall.exe", "runtime", "main.py", "config.json", RECEIPT))'):
        "the uninstall worker (as above): whether all that Uninstall.exe runs is still there; "
        "tests.test_install_portable runs it for real",
    ("swall/scan.py", "root", "folder = settings_file.parent.parent.resolve()"):
        "not ours: the working folder a group's .claude/settings.json is in (hooks.settings_path)",
    ("swall/session_ask.py", "settings",
     'paths, places = [os.path.join(home, "settings.json"), os.path.join(home, "remote-settings.json")], []'):
        "not ours: Claude Code's own settings.json, the user's, read only",
    ("swall/session_ask.py", "settings",
     'paths += [os.path.join(place, ".claude", name) for place in places for name in ("settings.json", "settings.local.json")]'):
        "as above, the folder's",
    ("swall/session_inbox.py", "handoff", 'return os.path.join(os.fspath(data), "handoff", "inbox")'):
        "the session hooks' smallest installation is main.py and this module, which keeps to the standard library "
        "and os.path (the UserPromptSubmit hook); tests.test_locations checks it is in locations.handoff_dir",
    ("swall/session_inbox.py", "handoff", 'return os.path.join(os.fspath(data), "handoff", "claimed")'):
        "as above",
    ("swall/session_inbox.py", "handoff", 'return os.path.join(os.fspath(data), "handoff", "expired")'):
        "as above",
    ("swall/session_inbox.py", "handoff", 'return os.path.join(os.fspath(data), "handoff", "rung")'):
        "as above",
    ("swall/session_inbox.py", "handoff", 'return os.path.join(os.fspath(data), "handoff", "bells")'):
        "as above",
    ("swall/replace_portable.py", "runtime", "if (stage / VERSIONS).is_file():"):
        "the update worker (as above), with its own VERSIONS; tests.test_locations checks it is locations.VERSIONS",
    ("swall/replace_portable.py", "runtime", "before = json.loads((root / VERSIONS).read_bytes())"):
        "as above",
    ("swall/replace_portable.py", "runtime", "after = json.loads((stage / VERSIONS).read_bytes())"):
        "as above",
    ("swall/handoff.py", "clone", 'value = repo.get("path")'):
        "workspace_view: an old whole-repository group's own checkout is its working folder; "
        "everything else is the linked working folder",
    ("swall/handoff.py", "clone", 'folder = _usable_folder(row.get("path"), store.data)'):
        "not a group: the folder of a project registered on this device (projects.listing) a device message is "
        "tagged with",
    ("install_snapshot.py", "configured", "command = os.path.expandvars(os.path.expanduser(command))"):
        "not a folder: a command line's program (find_program, find_cli: an AI CLI's path as config.json has it), "
        "~ first as swall.executable expands one, not resolved: the installer reports and stores what is found",
    ("swall/executable.py", "configured",
     "name = os.fspath(command) if literal else os.path.expandvars(os.path.expanduser(os.fspath(command)))"):
        "not a folder: a program's name or path as the configuration gives it, found on PATH or relative to the "
        "tools' folder, never resolved (a link stays a link)",
    ("swall/workdirs.py", "configured", "base = Path(os.path.expandvars(self.default)).expanduser()"):
        "the default working folder the user chose, as written: an absolute folder itself, a link too, not resolved "
        "and never relative to the installation (an empty or relative one is no candidate)",
    ("swall/workdirs.py", "configured", "folders.append(Path(os.path.expandvars(value)).expanduser())"):
        "as above, for the macOS guarded folders the user has given already (the default and the current working "
        "folder, as written)",
}
# (file, top-level class or function): why everything found in it may stay.
ALLOWED_SCOPES = {
    ("install_snapshot.py", "_Bare"):
        "uninstalling an installation whose swall cannot be imported (gone or broken): the few paths unmerge_all "
        "needs, spelled as before swall.locations, so that the settings are still taken back; "
        "tests.test_locations checks they agree with it",
}


def _strings(node, bound=lambda name: ()):
    """The string values an expression used as a path part can have; bound(name node) gives a name's."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        yield node.value
    elif isinstance(node, ast.IfExp):
        yield from _strings(node.body, bound)
        yield from _strings(node.orelse, bound)
    elif isinstance(node, ast.JoinedStr) and node.values and isinstance(node.values[0], ast.Constant):
        yield str(node.values[0].value)
    elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        yield from _strings(node.left, bound)
    elif isinstance(node, ast.Name):
        yield from bound(node)


def _part(node, bound=lambda name: ()):
    """The kind of a path part, when it names one of ours; else None."""
    for value in _strings(node, bound):
        parts = re.split(r"[/\\]", value)
        kind = NAMES.get(parts[0]) or next((ANYWHERE[p] for p in parts if p in ANYWHERE), None)
        if kind:
            return kind
    return None


def _in_data(node, bound=lambda name: ()):
    """Whether a path part is one a data folder keeps that only locations names (update, gh, gitconfig)."""
    return any(re.split(r"[/\\]", value, maxsplit=1)[0] in IN_DATA for value in _strings(node, bound))


def _literal_kind(value):
    first = re.split(r"[/\\]", value, maxsplit=1)[0]
    if first in NAMES:
        return NAMES[first]
    return next((ANYWHERE[p] for p in re.split(r"[/\\]", value) if p in ANYWHERE), "venv")


def _name(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _owner(node):
    """The name a path goes by: a name or an attribute, also through Path(...), str(...), .resolve() and the like, or
    the function that gives it (config_path(root), self._group_config_path(), data_dir()); else None."""
    if isinstance(node, ast.Call):
        name = _name(node.func)
        if name in ("resolve", "absolute", "expanduser") and isinstance(node.func, ast.Attribute):
            return _owner(node.func.value)
        if name in JOINERS - {"joinpath"} or name in ("abspath", "realpath", "normpath", "fspath", "str"):
            return _owner(node.args[0]) if len(node.args) == 1 else None
        if name == "data_dir":
            return "data"
        return name if name and name.endswith("config_path") else None
    return _name(node)


def _is_data(node):
    return bool(DATA.search(_owner(node) or ""))


def _is_separator(node):
    return (isinstance(node, ast.Constant) and node.value in SEPARATORS) or (
        isinstance(node, ast.Attribute) and node.attr in ("sep", "altsep"))


def _added(node):
    """The operands of a chain of +."""
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _added(node.left) + _added(node.right)
    return [node]


def _parts(node, func):
    """The arguments of a call that are path parts: all for Path(...) and joinpath, all but the first (the folder)
    for os.path.join and safe_child unless the first is written out (a relative path); parts given with * too."""
    args = list(node.args)
    if func in FIRST_IS_ROOT and not (args and isinstance(args[0], ast.Constant)):
        args = args[1:]
    elif func not in JOINERS and func not in FIRST_IS_ROOT:
        args = []
    if (func == "join" and isinstance(node.func, ast.Attribute) and _is_separator(node.func.value) and node.args
            and isinstance(node.args[0], (ast.Tuple, ast.List))):
        args = list(node.args[0].elts)   # "/".join([root, "data"])
    for arg in args:
        if isinstance(arg, ast.Starred) and isinstance(arg.value, (ast.Tuple, ast.List)):
            yield from arg.value.elts
        else:
            yield arg


def _folder(node, func):
    """The folder a joining call starts from: joinpath's own path, else its first argument (None: not a join)."""
    if func == "joinpath" and isinstance(node.func, ast.Attribute):
        return node.func.value
    if (func in JOINERS or func in FIRST_IS_ROOT) and node.args and not isinstance(node.args[0], ast.Starred):
        return node.args[0]
    return None


def _levels(node):
    """How many folders up from __file__ an expression is (Path(__file__).resolve().parent is 1); None when it is not
    __file__'s folder."""
    if isinstance(node, ast.Name):
        return 0 if node.id == "__file__" else None
    if isinstance(node, ast.Attribute) and node.attr == "parent":
        below = _levels(node.value)
        return None if below is None else below + 1
    if (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute) and node.value.attr == "parents"
            and isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, int)):
        below = _levels(node.value.value)
        return None if below is None else below + node.slice.value + 1
    if isinstance(node, ast.Call):
        name = _name(node.func)
        if name in ("resolve", "absolute") and isinstance(node.func, ast.Attribute):
            return _levels(node.func.value)
        if name in ("Path", "abspath", "realpath", "normpath", "fspath", "str") and node.args:
            return _levels(node.args[0])
        if name == "dirname" and node.args:
            below = _levels(node.args[0])
            return None if below is None else below + 1
    return None


def _mentions_sys_path(node):
    return any(isinstance(n, ast.Attribute) and n.attr == "path" and isinstance(n.value, ast.Name)
               and n.value.id == "sys" for n in ast.walk(node))


def _listed(node):
    """The strings written out in a tuple, list or set (beside other elements); None for anything else."""
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        return [e.value for e in node.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
    return None


def _constants(tree):
    """A module's own constants that are strings: {name: value} of its top-level NAME = "..." ."""
    found = {}
    for statement in tree.body:
        if isinstance(statement, ast.Assign):
            targets, value = statement.targets, statement.value
        elif isinstance(statement, ast.AnnAssign) and statement.value is not None:
            targets, value = [statement.target], statement.value
        else:
            continue
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            found.update((t.id, value.value) for t in targets if isinstance(t, ast.Name))
    return found


def _calls(node, names):
    return any(isinstance(n, ast.Call) and _name(n.func) in names for n in ast.walk(node))


def violations(source, name):
    """[(line, kind, source line, scope)] of source, the text of the file name (relative, with /); scope is the
    top-level class or function a finding is in, else None."""
    tree = ast.parse(source)
    lines = source.splitlines()
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    constants = _constants(tree)
    depth = name.count("/")
    found = []

    def scope(node):
        while node in parents and parents[node] is not tree:
            node = parents[node]
        return node.name if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) else None

    def add(node, kind):
        found.append((node.lineno, kind, lines[node.lineno - 1].strip(), scope(node)))

    def bound(node):
        # A loop's or a comprehension's name taken from a written-out list, else a module constant.
        above = node
        while above in parents:
            above = parents[above]
            loops = (above.generators if isinstance(above, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp))
                     else [above] if isinstance(above, (ast.For, ast.AsyncFor)) else [])
            for loop in loops:
                if isinstance(loop.target, ast.Name) and loop.target.id == node.id:
                    return _listed(loop.iter) or ()
        return (constants[node.id],) if node.id in constants else ()

    def bootstrap(node):
        # A __file__ path inside the statement that puts this folder on sys.path, before swall can be imported.
        while node in parents and not isinstance(parents[node], ast.stmt):
            node = parents[node]
        return _mentions_sys_path(node)

    for node in ast.walk(tree):
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            kind = _part(node.right, bound) or ("data" if _in_data(node.right, bound) and _is_data(node.left) else None)
            if kind:
                add(node, kind)
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add) and not (
                isinstance(parents.get(node), ast.BinOp) and isinstance(parents[node].op, ast.Add)):
            # A name spelled into a path by +: after a folder ("/config.json"), before more ("data/" + name), or next
            # to a separator ("data" + os.sep).
            operands = _added(node)
            for i, operand in enumerate(operands):
                spelled = (SPELLED.match(operand.value)
                           if isinstance(operand, ast.Constant) and isinstance(operand.value, str) else None)
                if spelled and ((spelled[1] and i) or (spelled[3] and i + 1 < len(operands))
                                or (i and _is_separator(operands[i - 1]))
                                or (i + 1 < len(operands) and _is_separator(operands[i + 1]))):
                    add(node, NAMES[spelled[2]])
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod) and isinstance(node.left, ast.Constant) \
                and isinstance(node.left.value, str) and PLACEHOLDER.search(node.left.value):
            add(node, NAMES[PLACEHOLDER.search(node.left.value)[1]])
        elif isinstance(node, ast.JoinedStr):
            for before, piece in zip(node.values, node.values[1:]):
                if isinstance(before, ast.FormattedValue) and isinstance(piece, ast.Constant) \
                        and AFTER_FOLDER.match(str(piece.value)):
                    add(node, NAMES[AFTER_FOLDER.match(str(piece.value))[1]])
        elif isinstance(node, ast.Call):
            func = _name(node.func)
            parts = list(_parts(node, func))
            kind = next(filter(None, (_part(p, bound) for p in parts)), None)
            folder = _folder(node, func)
            if not kind and folder is not None and _is_data(folder) and any(_in_data(p, bound) for p in parts
                                                                            if p is not folder):
                kind = "data"
            if kind:
                add(node, kind)
            if func == "with_name" and node.args and isinstance(node.args[0], ast.Constant):
                if node.args[0].value in INTERPRETERS:
                    add(node, "venv")
                elif node.args[0].value in NAMES:
                    add(node, NAMES[node.args[0].value])
            if (func == "format" and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Constant)
                    and isinstance(node.func.value.value, str) and PLACEHOLDER.search(node.func.value.value)):
                add(node, NAMES[PLACEHOLDER.search(node.func.value.value)[1]])
            if func == "dirname" and len(node.args) == 1 and OWNERS.search(_owner(node.args[0]) or ""):
                add(node, "root")
            other = EXPANDS - {func}
            if func in EXPANDS and (_calls(node.func, other) or any(_calls(arg, other) for arg in node.args)):
                add(node, "configured")   # a folder as config.json has it: locations.resolve_config_value
            if name == "swall/handoff.py" and func == "get" and isinstance(node.func, ast.Attribute) and node.args \
                    and isinstance(node.args[0], ast.Constant) and node.args[0].value == "path":
                add(node, "clone")
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and LITERAL.fullmatch(node.value):
            add(node, _literal_kind(node.value))
        elif name == "swall/handoff.py" and isinstance(node, ast.Subscript) \
                and isinstance(node.slice, ast.Constant) and node.slice.value == "path":
            add(node, "clone")
        if isinstance(node, ast.Attribute) and node.attr == "parent":
            above = parents.get(node)
            if OWNERS.search(_owner(node.value) or ""):
                add(node, "root")
            elif (isinstance(above, ast.Attribute) and above.attr == "resolve"
                  and isinstance(parents.get(above), ast.Call) and _levels(node) is None):
                add(node, "root")   # x.parent.resolve(): the installation of a config.json (__file__: below)
        if (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute) and node.value.attr == "parents"
                and OWNERS.search(_owner(node.value.value) or "")):
            add(node, "root")   # store.data.parents[0], as .parent
        if isinstance(node, (ast.Attribute, ast.Subscript, ast.Call)) and _levels(node) == depth + 1 \
                and not bootstrap(node):
            add(node, "root")
    return sorted(set(found))


def sources(root=ROOT):
    """The files scanned, relative with /."""
    names = set()
    for pattern in SOURCES:
        names.update(path.relative_to(root).as_posix() for path in root.glob(pattern) if path.is_file())
    return sorted(names)


def findings(root=ROOT, allowed=ALLOWED, scopes=ALLOWED_SCOPES):
    """(findings not allowed, allowed entries and scopes that no longer match anything) over SOURCES under root."""
    seen, left = set(), []
    for name in sources(root):
        if name == "swall/locations.py":
            continue
        for line, kind, text, scope in violations((root / name).read_text(encoding="utf-8-sig"), name):
            if (name, kind, text) in allowed:
                seen.add((name, kind, text))
            elif (name, scope) in scopes:
                seen.add((name, scope))
            else:
                left.append(f"{name}:{line} {kind}: {text}")
    return left, sorted(set(allowed) - seen) + sorted(set(scopes) - seen)


# Each kind of finding, one line each (the number at the end is the line), and lines that are no finding.
SYNTHETIC = '''
import os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))   # bootstrap: no finding
ROOT = Path(__file__).resolve().parent.parent                       # 5 root
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # 6 root
ASSETS = Path(__file__).with_name("web")                            # no finding
data = ROOT / "data"                                                # 8 data
config = root / "config.json"                                       # 9 config
python = ROOT / ("venv/Scripts/python.exe" if os.name == "nt" else "venv/bin/python")   # 10 venv
relative = "data/tray.json"                                         # 11 data
windowed = python.with_name("pythonw.exe")                          # 12 venv
handoff = store.data / "handoff"                                    # 13 handoff
note = safe_child(store.data, "handoff", "x.md")                    # 14 handoff
joined = os.path.join(root, "venv", "lib")                          # 15 venv
also = Path(root, "config.json")                                    # 16 config
owner = store.data.parent                                           # 17 root
owned = self._group_config_path().parent.resolve()                  # 18 root
portable = (root / "runtime/portable.json").is_file()               # 19 runtime
bundled = root / "runtime" / "cpython" / "pythonw.exe"              # 20 runtime
settings = data / "settings.json"                                   # 21 settings
said = "该仓库路径未在 config.json 中配置"                              # a sentence: no finding
names = {"config.json", "data", "venv", "runtime"}                  # names, nothing built: no finding
sentence = "保留 data/，按已审阅的依赖创建或复用 venv/"                  # no finding
written = os.path.join("data", "tray.json")                         # 25 data
spelled = Path(f"{root}/data")                                      # 26 data
resolved = path.parent.resolve()                                    # 27 root
added = str(root) + "/config.json"                                  # 28 config
named = Path(config_file).parent                                    # 29 root
separated = "data" + os.sep + "tray.json"                           # 30 data
starred = os.path.join(root, *("data", "x"))                        # 31 data
formatted = "{}/venv".format(root)                                  # 32 venv
percent = "%s/handoff" % data_root                                  # 33 handoff
slashed = "/".join([root, "config.json"])                           # 34 config
dirname = os.path.dirname(config_path)                              # 35 root
renamed = config.with_name("data")                                  # 36 data
sys.path.insert(0, str(Path(__file__).parent.resolve()))            # bootstrap: no finding
told = f"{count} 个文件在 data/ 里" + " config.json 的 " + name           # words: no finding
folder = resolve_config_value(value).parent.name                    # a group's folder, not ours: no finding
stage = data_dir(root).parent                                       # 40 root
inner = env / ("Scripts/python.exe" if windows else "bin/python")   # 41 venv
twin = Path(sys.executable).with_name("python.exe")                 # 42 venv
read = health.read(store.data.parent / "settings.json")             # 43 root, 43 settings
download = data_dir(root) / "update" / "stage"                      # 44 data
update = store.data / "update"                                      # 45 data
gh = data_dir(root) / "gh"                                          # 46 data
identity = store.data.joinpath("gitconfig")                         # 47 data
cpython = runtime_dir(root) / "cpython" / "python.exe"              # 48 runtime
app = Path.home() / "Applications/Dot Bridge.app/Contents"          # 49 app
FILE = "settings.json"                                              # a name: no finding
kept = data / FILE                                                  # 51 settings
watched = [data / n for n in ("settings.json", desktop.SCAN_ASKED)]  # 52 settings
above = store.data.parents[0]                                       # 53 root
top = config_path.parents[0]                                        # 54 root
work = (root / Path(os.path.expandvars(value)).expanduser()).resolve()   # 55 configured
command = os.path.expandvars(os.path.expanduser(command))           # 56 configured
cache = cache_dir / "gh"                                            # not a data folder: no finding
staged = Path(tmp) / "gitconfig"                                    # no finding
own = _safe_child(store.data, locations.SETTINGS)                   # locations' own name: no finding
for name in ("health.json", "config.json"): paths.append(root / name)   # 60 config
other = data / name                                                 # a name of no list: no finding
told_app = "Dot Bridge.app を開いてください"                          # words: no finding
MAC = "Applications/Dot Bridge.app"                                 # 63 app
expanded = os.path.expandvars(value)                                # one of the two: no finding
'''
# In swall/handoff.py only: a group's clone.
CLONE = '''
git = Git(repo["path"], tools=tools)                                # 2 clone
value = repo.get("path")                                            # 3 clone
clone = group_clone(repo)                                           # no finding
'''


class LocationsStaticTests(unittest.TestCase):
    def test_nothing_builds_our_paths_outside_locations(self):
        left, stale = findings()
        self.assertEqual(left, [], "\n".join(left))
        self.assertEqual(stale, [], "ALLOWED entries that match nothing any more")

    def test_the_scanned_files_are_there(self):
        names = sources()
        for name in ("main.py", "install_snapshot.py", "install_venv.py", "swall/scan.py", "swall/tray/core.py",
                     "swall/catalog/api.py"):
            self.assertIn(name, names)
        self.assertGreater(len(names), 90)

    def test_positive_control_every_kind_is_found(self):
        found = {(line, kind) for line, kind, *_ in violations(SYNTHETIC, "swall/x.py")}
        expected = {(5, "root"), (6, "root"), (8, "data"), (9, "config"), (10, "venv"), (11, "data"), (12, "venv"),
                    (13, "handoff"), (14, "handoff"), (15, "venv"), (16, "config"), (17, "root"), (18, "root"),
                    (19, "runtime"), (20, "runtime"), (21, "settings"),
                    (25, "data"), (26, "data"), (27, "root"), (28, "config"), (29, "root"), (30, "data"), (31, "data"),
                    (32, "venv"), (33, "handoff"), (34, "config"), (35, "root"), (36, "data"), (40, "root"),
                    (41, "venv"), (42, "venv"), (43, "root"), (43, "settings"),
                    (44, "data"), (45, "data"), (46, "data"), (47, "data"), (48, "runtime"), (49, "app"),
                    (51, "settings"), (52, "settings"), (53, "root"), (54, "root"), (55, "configured"),
                    (56, "configured"), (60, "config"), (63, "app")}
        self.assertEqual(found, expected)
        # Two folders up from swall/tray/ is swall/, not the installation: no finding there; three is.
        deeper = {(line, kind) for line, kind, *_ in violations(SYNTHETIC, "swall/tray/x.py")}
        self.assertEqual(deeper, expected - {(5, "root"), (6, "root")})
        self.assertIn((5, "root"), {(line, kind) for line, kind, *_ in violations(
            "from pathlib import Path\n\n\n\nROOT = Path(__file__).resolve().parent\n", "main.py")})
        self.assertIn((1, "root"), {(line, kind) for line, kind, *_ in violations(
            "ROOT = Path(__file__).resolve().parents[2]\n", "swall/tray/x.py")})
        # The clone rule is for swall/handoff.py only.
        self.assertEqual({(line, kind) for line, kind, *_ in violations(CLONE, "swall/handoff.py")},
                         {(2, "clone"), (3, "clone")})
        self.assertEqual(violations(CLONE, "swall/scan.py"), [])

    def test_a_scope_is_allowed_whole_and_only_there(self):
        import tempfile
        source = ("from pathlib import Path\n\n\nclass _Bare:\n    def data_dir(root):\n"
                  "        return Path(root) / \"data\"\n\n\ndef other(root):\n    return Path(root) / \"data\"\n")
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "install_snapshot.py").write_text(source, encoding="utf-8")
            here = findings(Path(tmp), {}, {("install_snapshot.py", "_Bare"): "why"})
            gone = findings(Path(tmp), {}, {("install_snapshot.py", "_Gone"): "why"})
        self.assertEqual(here, (['install_snapshot.py:10 data: return Path(root) / "data"'], []))
        self.assertEqual(len(gone[0]), 2)
        self.assertEqual(gone[1], [("install_snapshot.py", "_Gone")])

    def test_a_finding_that_is_not_allowed_fails_the_check(self):
        # The whole check over a copy of the sources with one more line that builds a path, in a file of swall/.
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp)
            for name in sources():
                (copy / name).parent.mkdir(parents=True, exist_ok=True)
                (copy / name).write_bytes((ROOT / name).read_bytes())
            target = copy / "swall/tray/scheduler.py"
            target.write_bytes(target.read_bytes() + b'\nLOCK = ROOT / "data/tray.lock"\n')
            left, stale = findings(copy)
        self.assertEqual(len(left), 1, left)
        self.assertTrue(left[0].startswith("swall/tray/scheduler.py:") and " data: " in left[0], left)
        self.assertEqual(stale, [])

    def test_allowed_entries_are_reasoned(self):
        for entry, reason in (*ALLOWED.items(), *ALLOWED_SCOPES.items()):
            with self.subTest(entry=entry):
                self.assertTrue(reason.strip())


if __name__ == "__main__":
    unittest.main()
