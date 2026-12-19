"""Local handoff instructions. Never put a device roster in a shared AI file."""
import json
import os
from pathlib import Path
import re
import tempfile
from subprocess import SubprocessError

from . import backends, i18n
from .gitio import Git
from .state import _mutex, read_json, safe_child, write_json, write_text_atomic

FILE = "CLAUDE.local.md"
BEGIN = "<!-- BEGIN Dot Bridge -->"
END = "<!-- END Dot Bridge -->"
BLOCK = re.compile(r"^" + re.escape(BEGIN) + r"\r?\n.*?^" + re.escape(END) + r"(?:\r?\n|\Z)", re.M | re.S)
PATTERN = "/" + FILE
EXCLUSION = "# BEGIN Dot Bridge\n" + PATTERN + "\n# END Dot Bridge\n"
INDEX = "device_rules.json"
GLOBAL_INDEX = "global_rules.json"


def enabled(store):
    try:
        return backends.read_settings(store.data).get("project_instructions", True) is True
    except FileNotFoundError:
        return True
    except (OSError, ValueError):
        return False


def _targets():
    home = Path.home()
    codex = Path(os.environ.get("CODEX_HOME") or home / ".codex").expanduser().absolute()
    claude = Path(os.environ.get("CLAUDE_CONFIG_DIR") or home / ".claude").expanduser().absolute()
    return {"Claude Code": claude / "CLAUDE.md", "Codex CLI": codex / "AGENTS.md", "Antigravity": home / ".gemini" / "GEMINI.md"}


def status(store, lang):
    message = i18n.t("project_rules", lang)
    missing = [tool for tool, path in _targets().items() if not path.parent.is_dir()]
    if missing:
        message += " " + i18n.t("rules_not_installed", lang, tools=", ".join(missing))
    if any(row.get("failed") for name in (INDEX, GLOBAL_INDEX)
           for row in read_json(store.data / name, {}).values()):
        message += " " + i18n.t("rules_failed", lang)
    return message


def files(store, config, root):
    """List actual marked files and this install's exact Claude hook, never user-only files."""
    import install_snapshot as installer
    projects = read_json(store.data / INDEX, {})
    targets = [Path(folder) / FILE for folder, row in projects.items() if not row.get("unlinked")]
    targets.extend(Path(path) for path in read_json(store.data / GLOBAL_INDEX, {}))
    result = set()
    for target in targets:
        try:
            if BLOCK.search(_read(safe_child(target.parent, target.name)).removeprefix("\ufeff")):
                result.add(str(target))
        except (OSError, ValueError, RuntimeError):
            continue
    for row in projects.values():
        if "join" not in row or not row.get("exclude"):
            continue
        exclude = Path(row["exclude"])
        try:
            if EXCLUSION in _read(safe_child(exclude.parent, exclude.name)):
                result.add(str(exclude))
        except (OSError, ValueError, RuntimeError):
            continue
    for entry in config.get("repos", []):
        try:
            folder = installer.hook_folder(root, entry, uninstall=True)
            if not folder:
                continue
            path = safe_child(folder, ".claude", "settings.local.json")
            settings = json.loads(path.read_bytes().decode("utf-8-sig"))
            commands = {installer.hook_command(root, folder)}
            if isinstance(settings, dict) and installer.strip_settings(settings, commands, False, exact_entry=True)[1]:
                result.add(str(path))
        except (OSError, ValueError, RuntimeError):
            continue
    return sorted(result)


def _read(path):
    try:
        if path.exists() and not path.is_file():
            raise ValueError(path.name)
        return path.read_bytes().decode("utf-8")
    except FileNotFoundError:
        return ""


def _separator(text):
    return "\n" if text and not text.endswith("\n") else ""


def _replace(text, body, row):
    bom = "\ufeff" if text.startswith("\ufeff") else ""
    text = text.removeprefix(bom)
    newline = "\r\n" if text.partition("\n")[0].endswith("\r") else "\n"
    body = body.replace("\n", newline)
    match = BLOCK.search(text)
    if text.count(BEGIN) != int(bool(match)) or text.count(END) != int(bool(match)):
        raise ValueError(FILE)  # Ambiguous or truncated user edit.
    if match:
        prefix = text[:match.start()]
        if not body and row.get("separator"):
            separator = row["separator"]
            prefix = prefix.removesuffix("\n" if separator is True else separator)
        return bom + prefix + body + text[match.end():]
    if not body:
        return bom + text
    row["separator"] = newline if _separator(text) else ""
    return bom + text + row["separator"] + body


def _write_target(target, text, info):
    # A temp file beside the instructions would not be covered by their exclusion.
    stream = tempfile.NamedTemporaryFile(dir=info, delete=False)
    temp = Path(stream.name)
    try:
        with stream:
            stream.write(text.encode("utf-8"))
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)


def _sync(folder, body, row, projects):
    if not folder.is_absolute() or folder.resolve(strict=True) != folder:
        raise ValueError(FILE)
    git = Git(folder, create_hooks=False)
    if Path(git.text("rev-parse", "--show-toplevel")).resolve() != folder:
        raise ValueError(FILE)
    target = safe_child(folder, FILE)
    # toolrun sets GIT_LITERAL_PATHSPECS. Only these constant pathspecs need
    # case-insensitive matching and check-ignore does not accept literal magic.
    tracked = git.run("--no-literal-pathspecs", "ls-files", "-z", "--", ":(icase,literal)" + FILE)
    if tracked.stdout:
        raise ValueError(FILE)
    common = Path(git.text("rev-parse", "--path-format=absolute", "--git-common-dir"))
    if common.resolve(strict=True) != common:
        raise ValueError(FILE)
    exclude = safe_child(common, "info", "exclude")
    old = _read(target)
    new = _replace(old, body, row)
    rules = _read(exclude)
    if body:
        row.setdefault("created", not target.exists())
        row["exclude"] = str(exclude)
        added = not {FILE, PATTERN}.intersection(rules.splitlines())
        if added:
            row["join"] = _separator(rules)
            write_text_atomic(exclude, rules + row["join"] + EXCLUSION)
        try:
            # A project .gitignore negation can override info/exclude.
            git.run("--no-literal-pathspecs", "check-ignore", "-q", "--", FILE)
            if old != new:
                _write_target(target, new, exclude.parent)
        except (OSError, ValueError, RuntimeError, SubprocessError):
            if added:
                write_text_atomic(exclude, rules)
                row.pop("join", None)
            raise
    else:
        if old != new:
            if not new and row.get("created"):
                target.unlink()
            else:
                _write_target(target, new, exclude.parent)
        # Linked Git worktrees share one exclude file. Transfer ownership
        # until the last project stops using it.
        if "join" in row and row.get("exclude") == str(exclude):
            for other in projects.values():
                if other is not row and other.get("exclude") == str(exclude):
                    other["join"] = row["join"]
                    return
            owned = row["join"] + EXCLUSION
            if rules.count(owned) == 1:
                write_text_atomic(exclude, rules.replace(owned, "", 1))
            elif EXCLUSION.splitlines()[0] in rules:
                raise ValueError("排除项已被修改")


def render(devices, lang, groups=None):
    from .handoff import card_instructions, _invocation
    labels = json.dumps(groups or {}, ensure_ascii=False, sort_keys=True)
    for char in "<>@\u0060":
        labels = labels.replace(char, "\\u%04x" % ord(char))
    return "\n".join([BEGIN, card_instructions(lang, devices), i18n.t("group_rules", lang),
                      "    " + labels, _invocation("send", "--group", "KEY", "--body-stdin", runtime=True),
                      _invocation("send", "--confirm", "PREVIEW_HASH", runtime=True), END, ""])


def _sync_globals(store, body):
    # Remember exact destinations so changing CODEX_HOME doesn't strand an old block.
    index = store.data / GLOBAL_INDEX
    previous = read_json(index, {})
    known = {}
    wanted = {str(path) for path in _targets().values() if path.parent.is_dir()} if body else set()
    for name in sorted(wanted | previous.keys()):
        path = Path(name)
        row = previous.get(name, {}).copy()
        content = body if name in wanted else ""
        try:
            if not path.is_absolute() or path.name not in ("AGENTS.md", "GEMINI.md", "CLAUDE.md"):
                raise ValueError(path.name)
            target = safe_child(path.parent, path.name)
            old = _read(target)
            new = _replace(old, content, row)
            if old != new:
                if not new and row.get("created"):
                    target.unlink()
                else:
                    row.setdefault("created", not target.exists())
                    _write_target(target, new, target.parent)
        except (OSError, ValueError, RuntimeError):
            row["failed"] = True
        else:
            if not content:
                continue
            row.pop("failed", None)
        known[name] = row
    if known != previous:
        write_json(index, known)
    return not any(row.get("failed") for row in known.values())


def _global_body(devices, body):
    me = devices.get("repo", {}).get("me")
    if devices.get("status") == "active" and any(m["id"] != me for m in devices.get("members", [])):
        return body
    return ""


def startup(store, config=None):
    """Reconcile across upgrades, moves and tool installs, even without linked projects."""
    if config is None:
        config = read_json(store.data.parent / "config.json", {})
    if not config.get("repos") and not store.data.exists():
        return True
    return refresh(store, config)


def _apply(store, folders, *, remove=False, all_known=False, groups=None):
    # Group publication may already hold store.guard. Read only atomic snapshots,
    # and serialize the separate local ownership index across CLI/UI processes.
    index = store.data / INDEX
    with _mutex(store.data / ".device_rules.guard"):
        projects = read_json(index, {})
        paths = {str(path) for path in folders if path}
        if all_known:
            paths.update(projects)
        devices = {}
        body = ""
        if not remove and enabled(store):
            devices = read_json(store.path, {}).get("devices", {})
            body = render(devices, i18n.current(store.data), groups)
        globals_ok = not all_known or _sync_globals(store, body if groups else _global_body(devices, body))
        if not paths:
            return globals_ok
        for path in sorted(paths):
            if not body and path not in projects:
                continue
            row = projects.setdefault(path, {})
            if all_known and row.get("unlinked"):
                if remove:
                    del projects[path]
                continue
            row.pop("unlinked", None)
            content = "" if row.get("removing") and all_known else body
            try:
                _sync(Path(path), content, row, projects)
            except (OSError, ValueError, RuntimeError, SubprocessError):
                row["failed"] = True
                row["removing"] = not content
            else:
                if content:
                    row.pop("failed", None)
                    row.pop("removing", None)
                elif remove and not all_known and path in read_json(store.path, {}).get("card_workspaces", {}).values():
                    # Keep the remembered folder suggestion without reinstalling after unlink.
                    projects[path] = {"unlinked": True}
                else:
                    del projects[path]
        write_json(index, projects)
        return globals_ok and not any(row.get("failed") for row in projects.values())


def update(store, folder):
    config = read_json(store.data.parent / "config.json", {})
    from .groups import group_key
    groups = {group_key(r): r.get("workdir") for r in (config or {}).get("repos", [])}
    return _apply(store, [folder], groups=groups)


def remove(store, folder):
    return _apply(store, [folder], remove=True)


def refresh(store, config):
    from .groups import group_key
    from . import projects
    projects.groups(store, config)
    groups = {group_key(repo): repo.get("workdir") for repo in config.get("repos", [])}
    folders = list(groups.values())
    folders.extend(read_json(store.path, {}).get("card_workspaces", {}).values())
    return _apply(store, folders, all_known=True, groups=groups)


def cleanup(store):
    """Remove this installation's blocks, including previous continue locations."""
    originals = read_json(store.data / INDEX, {})
    globals_ = read_json(store.data / GLOBAL_INDEX, {})
    _apply(store, (), remove=True, all_known=True)
    residue = []
    def verify(path, markers):
        try:
            text = _read(safe_child(path.parent, path.name))
            if any(marker in text for marker in markers):
                residue.append(dict(path=str(path), reason=i18n.t("标记仍在，请检查权限或用户修改", i18n.current(store.data))))
        except (OSError, ValueError, RuntimeError) as exc:
            residue.append(dict(path=str(path), reason=str(exc)))
    for name in globals_:
        verify(Path(name), (BEGIN, END))
    for folder, row in originals.items():
        if not row.get("unlinked"):
            verify(Path(folder) / FILE, (BEGIN, END))
        if "join" in row and row.get("exclude"):
            verify(Path(row["exclude"]), (EXCLUSION.splitlines()[0],))
    return residue
