"""群组加入、关联与移除。命令行和窗口共用这些事务。"""
from contextlib import ExitStack, contextmanager, redirect_stdout
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile

import install_snapshot as installer

from . import backends, bridgeroot, bridgetemplate, changes, device_rules, history, i18n
from .executable import ROOT
from .gitio import Git, GitError
from .groups import delivery_guard, group_key, group_label, normalize
from .parser import MEMBER_NAME, parse_absent
from .send import check_origin, gh_command
from .portable import config_at
from .state import FileLock, _plain_directory, _mutex, read_json, safe_child as _safe_child, write_json


def shown(text, lang):
    """A Chinese sentence as the window shows it in lang. The command line passes no lang and keeps it."""
    return text if lang is None else i18n.diagnostic(text, lang)


def readable_versions(major):
    return frozenset(range(max(1, major - 1), major + 1))


SUPPORTED_VERSIONS = readable_versions(bridgetemplate.PUBLISHED[-1]["major"])


def parse_link(link):
    if isinstance(link, str) and link.startswith("github.com/"):
        link = "https://" + link
    if not isinstance(link, str) or not re.fullmatch(
            r"(?:https://github\.com/|git@github\.com:)?[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+", link):
        raise ValueError("请输入 GitHub HTTPS 链接、SSH 链接或 owner/repo")
    repo = {"github": link}
    normalize(repo)
    return repo["key"]


def _configured(path):
    return (ROOT / Path(os.path.expandvars(path)).expanduser()).resolve()


def project_folder(entry):
    # The transport clone (path) is separate from the user's Git worktree.
    value = entry.get("workdir")
    folder = Path(value) if isinstance(value, str) and value else None
    linked = bool(folder and folder.is_absolute())
    exists = False
    if linked:
        try:
            # _workdir records canonical paths. Refuse redirected links/junctions.
            exists = folder.resolve(strict=True) == folder and folder.is_dir()
        except (OSError, ValueError, RuntimeError):
            pass
    return dict(group=group_key(entry), label=group_label(entry), path=str(folder) if linked else None,
                exists=exists, linked=linked)


def clone_path(store, key):
    return _safe_child(store.data, "groups", changes._digest(key), "repo")


def _overlap(first, second):
    return first.is_relative_to(second) or second.is_relative_to(first)


def _clone_error():
    return i18n.coded(ValueError("请选择新目录、空目录或此仓库的克隆根目录"), "clone_invalid")


def clone_destination(store, key, value=None, *, staging=None):
    default = clone_path(store, key)
    if value is None:
        dest = default
    else:
        if not isinstance(value, (str, Path)) or not str(value).isprintable() or not Path(value).is_absolute():
            raise _clone_error()
        dest = Path(value)
        if _configured(dest) != dest or (dest != default and _overlap(dest, store.data.resolve())):
            raise _clone_error()
    if dest == default:
        if dest.parent.exists():
            raise i18n.coded(ValueError("克隆目标已存在"), "clone_exists")
        return dest, False
    if not os.path.lexists(dest):
        parent = next((p for p in dest.parents if os.path.lexists(p)), None)
        if parent is None or not _plain_directory(parent):
            raise _clone_error()
        return dest, False
    if not _plain_directory(dest):
        raise _clone_error()
    if not any(item != staging for item in dest.iterdir()):
        return dest, False
    try:
        _clone_root(dest, key)
        check_origin(Git(dest, create_hooks=False), key)
    except (OSError, RuntimeError, ValueError) as error:
        raise _clone_error() from error
    return dest, True


@contextmanager
def clone_stage(store, key, dest, preview):
    # Preview never creates the chosen folder. Publish on its own volume.
    if preview:
        parent = store.data.parent
    elif dest == clone_path(store, key):
        parent = dest.parent.parent
    else:
        parent = dest
    with ExitStack() as cleanup:
        for directory in reversed((parent, *parent.parents)):
            if not directory.exists():
                directory.mkdir()
                cleanup.callback(_remove_empty, directory)
        yield Path(cleanup.enter_context(tempfile.TemporaryDirectory(dir=parent)))


def _check_locations(store, repos, dest, folder=None, current=None):
    for other in repos:
        if other is current:
            continue
        for field in ("path", "workdir"):
            if other.get(field):
                path = _configured(other[field])
                if _overlap(path, dest):
                    raise ValueError("路径与其他群组的目录重叠")
                if folder and _overlap(path, folder):
                    raise i18n.coded(ValueError("路径与其他群组的目录重叠"), "workdir_overlap")
    if folder and _overlap(folder, store.data.resolve()):
        raise i18n.coded(ValueError("工作目录不能与 Dot Bridge 数据目录重叠"), "workdir_overlap")
    if folder and _overlap(folder, dest):
        raise i18n.coded(ValueError("工作目录与 Dot Bridge 克隆重叠"), "workdir_overlap")


def _workdir(value, key=None):
    """A folder chosen as a group's working folder: the root of a clone of the group's repository, not the home
    folder, a drive root or install files. The installation's work subtree is reserved for workspaces."""
    if not isinstance(value, (str, Path)) or not str(value).strip():
        raise i18n.coded(ValueError("请选择 Git 工作树根目录"), "workdir_invalid")
    try:
        path = Path(value).expanduser().resolve(strict=True)
        if not path.is_dir():
            raise FileNotFoundError(path)
    except (OSError, RuntimeError, ValueError):
        raise i18n.coded(ValueError("找不到该文件夹"), "workdir_invalid") from None
    if path.parent == path or path == Path.home().resolve():
        raise i18n.coded(ValueError("工作目录不能是用户主目录或磁盘根目录"), "workdir_invalid")
    if _overlap(path, ROOT) and not path.is_relative_to(ROOT / "work"):
        raise i18n.coded(ValueError("工作目录不能与 Dot Bridge 安装目录重叠"), "workdir_overlap")
    return _clone_root(path, key)


def _clone_root(path, key):
    git = Git(path, create_hooks=False)
    try:
        top = git.text("rev-parse", "--show-toplevel")
    except GitError:
        top = ""
    if not top or Path(top).resolve() != path:
        raise i18n.coded(ValueError("请选择 Git 工作树根目录"), "workdir_invalid")
    origin = git.run("config", "--get", "remote.origin.url", check=False).stdout.decode("utf-8", "replace").strip()
    if not origin.startswith(("https://github.com/", "git@github.com:")):
        raise i18n.coded(ValueError("工作目录的 origin 与群组不符"), "workdir_mismatch")
    actual = parse_link(origin)
    if key and actual.casefold() != key.casefold():
        raise i18n.coded(ValueError("工作目录的 origin 与群组不符"), "workdir_mismatch")
    return path


def _find(config, key):
    if not isinstance(key, str) or not key:
        raise ValueError("群组键无效")
    return next((r for r in config["repos"] if group_key(r).casefold() == key.casefold()), None)


def _read_config(path):
    return config_at(path)


def _lookup(config, link, runner, *, for_invite=False):
    slug = parse_link(link)
    program, run = gh_command(config, runner, timeout=20)
    try:
        info = json.loads(run([program, "api", "repos/" + slug]))
    except (RuntimeError, OSError, ValueError) as error:
        raise ValueError("无法读取 GitHub 仓库，请检查仓库是否存在及读取权限") from error
    if not isinstance(info, dict) or not isinstance(info.get("permissions"), dict):
        raise ValueError("GitHub 未返回仓库权限")
    key = info.get("full_name")
    if parse_link(key) != key:
        raise ValueError("GitHub 返回的仓库名称无效")
    if for_invite:
        if info["permissions"].get("admin") is not True:
            raise ValueError("你没有这个仓库的管理员权限，请让仓库管理员邀请")
        if (info.get("owner") or {}).get("type") not in ("User", "Organization"):
            raise ValueError("GitHub 未返回支持的仓库所有者类型")
    return key, info, program, run


def _clone(stage, key, branch):
    git = Git(stage, create_hooks=False)
    if not isinstance(branch, str) or not branch or branch == "@" or branch.startswith("-") or "@{" in branch:
        raise ValueError("分支名无效")
    git.run("check-ref-format", "--branch", branch)
    url = "https://github.com/" + key + ".git"
    if git.text("ls-remote", "--get-url", url) != url:
        raise ValueError("Git 配置重写了克隆源地址")
    git.run("clone", "--no-checkout", "--no-recurse-submodules", "--single-branch",
            "--template=", "--branch", branch, "--", url, "repo", https_only=True)
    repo = Git(stage / "repo", create_hooks=False)
    repo.run("config", "protocol.allow", "never")
    repo.run("config", "protocol.https.allow", "always")
    repo.run("config", "http.followRedirects", "false")
    repo.run("config", "core.sparseCheckout", "true")
    repo.run("config", "core.sparseCheckoutCone", "false")
    repo.run("config", "core.symlinks", "false")
    patterns = repo.repo / ".git/info/sparse-checkout"
    patterns.parent.mkdir(exist_ok=True)
    patterns.write_bytes(bridgeroot.SPARSE)
    return repo


def protocol_major(git, entries):
    if "VERSION" not in entries:
        return 1
    mode, size, oid = entries["VERSION"]
    if mode not in (b"100644", b"100755") or size > 32:
        return None
    value = git.blobs([oid], max_letter_bytes=32)[oid].strip()
    return int(value) if value.isdigit() else None


def supported_version(git, entries):
    return protocol_major(git, entries) in SUPPORTED_VERSIONS


def managed_clone(store, key, inputs):
    """(path, force) of the clone this installation checks out for the key, or None: old configurations may point
    at a working repository, which is never checked out."""
    if inputs.get("scope") != "bridge":
        return None
    path = Path(inputs["path"]).resolve()
    if path == clone_path(store, key):
        return path, True
    identity = read_json(store.path, {}).get("managed_clones", {}).get(key)
    if identity and identity == _clone_identity(path):
        return path, False
    return None


def update_copy(store, key, inputs, sha):
    """旧配置可指向工作仓库；只有本安装为该键分配的克隆才允许检出。"""
    managed = managed_clone(store, key, inputs)
    if managed:
        _checkout(managed[0], sha, force=managed[1])


def hide_subgroups(store, key, inputs):
    """Leave the other groups' folders (.bridge/groups/) out of a clone made before the sparse pattern excluded
    them: once, for a clone this installation checks out whose pattern is still the original one, then check out
    the approved commit again. Runs under scan.lock. If the folder stays, the original pattern is put back and
    the next scan tries again; until then the review takes that folder as part of the default group's checkout."""
    managed = managed_clone(store, key, inputs)
    if not managed:
        return
    path, force = managed
    patterns = path / ".git" / "info" / "sparse-checkout"
    original = b"/" + bridgeroot.DEFAULT_ROOT.encode("ascii") + b"/\n"
    try:
        if patterns.read_bytes() != original:
            return   # already done, or not a pattern this installation wrote
    except OSError:
        return
    folder = path / bridgeroot.DEFAULT_ROOT / "groups"
    failed = None
    # Under the state lock, as an acknowledgement checks out: neither puts the other's approved commit back.
    with store.edit() as state:
        record = state["repos"].get(key, {})
        try:
            installer.atomic_write(patterns, bridgeroot.SPARSE, temp_dir=patterns.parent)
            if record.get("approved_sha"):
                _checkout(path, record["approved_sha"], force=force)
            if os.path.lexists(folder):
                Git(path).run("sparse-checkout", "reapply")
            if os.path.lexists(folder):
                raise OSError(str(folder))
        except (GitError, OSError, ValueError) as error:
            failed = f"未能从已审副本移出其他群的文件夹，下次扫描重试：{error}"  # i18n: log
            try:
                installer.atomic_write(patterns, original, temp_dir=patterns.parent)
            except OSError:
                pass
        logged = record.pop("subgroups_error", None)
        if failed:
            record["subgroups_error"] = failed
    if failed and failed != logged:   # not once a minute while the same thing is in the way
        store.log(failed, key)


def _clone_identity(path):
    metadata = path / ".git"
    if not _plain_directory(metadata):
        return None
    info = metadata.stat()
    return [str(path), info.st_dev, info.st_ino]


def _checkout(path, sha, *, force):
    if not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", sha):
        raise ValueError("已审提交无效")
    options = ["--force"] if force else []
    Git(path).run("checkout", "--detach", *options, sha, "--")


def _restore(path, original):
    if original is not None and path.exists() and path.read_bytes() == original:
        return
    if original is None:
        path.unlink(missing_ok=True)
    else:
        installer.write_settings_file(path, original)


def _settings(root, folder, me, *, remove, preview, rollback):
    path = _safe_child(folder, ".claude", "settings.local.json")
    backup = _safe_child(folder, ".claude", "settings.local.json.bak")
    original = path.read_bytes() if path.exists() else None
    if not preview:
        if not path.parent.exists():
            rollback.callback(lambda: path.parent.rmdir() if path.parent.exists() else None)
        for item in (path, backup):
            rollback.callback(_restore, item, item.read_bytes() if item.exists() else None)
    if remove:
        if original is None:
            return
        settings = json.loads(original.decode("utf-8-sig"), parse_constant=installer.invalid_constant)
        if not isinstance(settings, dict):
            raise ValueError("Claude 设置必须是 JSON 对象")
        cleaned, changed = installer.strip_settings(settings, {installer.hook_command(root, folder)},
                                                    installer._identity(settings) == me, exact_entry=True)
        if changed and not preview:
            # Never replace the user's pre-install backup with our own hook.
            if backup.is_file():
                try:
                    saved = json.loads(backup.read_bytes().decode("utf-8-sig"))
                except ValueError:
                    saved = None
                if isinstance(saved, dict) and installer.strip_settings(saved, set(), True)[0] == cleaned:
                    installer.write_settings_file(path, backup.read_bytes())
                    if path.read_bytes() == backup.read_bytes():
                        backup.unlink()
                    return
            write_json(path, cleaned)
    elif installer.merge_settings(root, folder, me, preview) == "Claude 设置需要手动合并":  # i18n: wire
        raise i18n.coded(ValueError("Claude 设置无法自动合并，请检查 settings.local.json"), "workdir_settings")


def _merged_into(root, folder):
    """Whether a working folder's settings.local.json may still hold the hook this installation merged: its text
    names one of the commands the uninstaller takes out, as written or escaped as JSON (on Windows in either case).
    Read through a link if it is one, never written. A file that cannot be read may hold it."""
    path = folder / ".claude" / "settings.local.json"
    try:
        if not path.is_file():
            return False
        text = path.read_bytes().decode("utf-8-sig", "replace").replace("\\/", "/")
    except OSError:
        return True
    forms = set()
    for command in installer._hook_commands(root, folder):
        forms.update((command, json.dumps(command)[1:-1], json.dumps(command, ensure_ascii=False)[1:-1]))
    if os.name == "nt":
        text, forms = text.casefold(), {form.casefold() for form in forms}
    return any(form in text for form in forms)


def _unmerge(root, folder, rollback):
    """Takes out of a working folder's Claude settings what this installation merged, as uninstalling does when the
    groups are kept (installer.unmerge_settings without drop_identity): BRIDGE_ME stays, a backup that holds nothing
    else goes. Settings without our hook are not touched, whatever they are (a link, a file that does not parse):
    nothing was merged into them, or it is gone. Ones that still hold it but are a link or cannot be parsed are left
    as they are and raise; rollback restores both files."""
    if not folder.is_dir() or not _merged_into(root, folder):
        return   # the folder is gone, or nothing of ours is in it
    try:
        path = _safe_child(folder, ".claude", "settings.local.json")
        backup = path.with_name("settings.local.json.bak")
        for item in (path.parent, path, backup):
            if os.path.lexists(item):
                info = item.lstat()
                reparse = getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                if stat.S_ISLNK(info.st_mode) or reparse:
                    raise ValueError(item)
        if not path.is_file():
            raise ValueError(path)
        settings = json.loads(path.read_bytes().decode("utf-8-sig"), parse_constant=installer.invalid_constant)
        if not isinstance(settings, dict):
            raise ValueError(path)
        saved = {item: item.read_bytes() if item.is_file() else None for item in (path, backup)}
    except (OSError, ValueError):
        raise i18n.coded(ValueError("Claude 设置无法自动清理，请检查 settings.local.json"), "workdir_settings") from None
    for item, original in saved.items():
        rollback.callback(_restore, item, original)
    with redirect_stdout(sys.stderr):   # its notes are for the uninstaller's console; the CLI prints JSON
        installer.unmerge_settings(root, folder, False, False, exact_entry=True)


def add_group(config_path, store, link, *, workdir=None, me=None, branch=None, dry_run=False, gh_runner=None,
              expected_status=None, lang=None, clone_dir=None):
    config = _read_config(config_path)
    key, info, program, gh = _lookup(config, link, gh_runner)
    if branch is None:
        branch = info.get("default_branch", "main")
    existing = _find(config, key)
    if existing:
        return dict(ok=True, code="already_added", status="已添加", key=key, project_folder=project_folder(existing),  # i18n: wire
                    can_request=existing.get("readonly_reason") == "没有推送权限"  # i18n: wire
                    and not info["permissions"].get("push"))
    dest, reuse = clone_destination(store, key, clone_dir)
    folder = _workdir(workdir, key) if workdir is not None else None
    _check_locations(store, config["repos"], dest, folder)
    root = config_path.parent.resolve()
    # 未审文件不检出。预检只使用自动清理的临时克隆，发布时在目标卷上暂存。
    with clone_stage(store, key, dest, dry_run or reuse) as stage:
        git = _clone(stage, key, branch)
        sha = git.pin(branch)
        entries = git.objects(sha, ".bridge")
        if "DEVICES" in entries:
            raise ValueError("请从“我的设备”加入")
        if "PROTOCOL.md" not in entries:
            return dict(ok=False, status="no_bridge", key=key, branch=branch, path=str(dest), reuse=reuse,
                        can_create=info["permissions"].get("push") is True, error=shown("该仓库还没有桥", lang),
                        code="no_bridge")
        if entries["PROTOCOL.md"][0] not in (b"100644", b"100755"):
            raise i18n.coded(ValueError("该仓库还没有桥，请使用 create-bridge 建桥"), "create_bridge")
        login = me
        if login is None:
            login = gh([program, "api", "user", "--jq", ".login"]).strip()
            if isinstance(login, bytes):
                login = login.decode("utf-8")
        if not isinstance(login, str) or not MEMBER_NAME.fullmatch(login):
            raise ValueError("无效的 GitHub 用户名")
        members = [m for m in git.roster(sha) if m.casefold() == login.casefold()]
        if len(members) > 1:
            raise ValueError("成员名单存在大小写重复的身份")
        member = members[0] if members else login
        absent = parse_absent(git.contracts(sha).decode())
        reason = ""
        if not supported_version(git, entries):
            reason = "该群协议版本较新，请更新 Dot Bridge"  # i18n: wire
        elif info["permissions"].get("push") is not True:
            reason = "没有推送权限"  # i18n: wire
        entry = dict(key=key, label=key.split("/")[1], github=key, path=str(dest),
                     workdir=str(folder) if folder else None, me=member, branch=branch, scope="bridge")
        needs_roster = not reason and (not members or member in absent)
        if reason:
            entry["readonly"] = True
            entry["readonly_reason"] = reason
        result = dict(ok=True, key=key, code="readonly" if reason else "ready", reuse=reuse,
                      status="只读加入" if reason else "将加入", reason=reason,  # i18n: wire
                      awaiting_write=False, can_request=reason == "没有推送权限", path=str(dest), workdir=entry["workdir"],  # i18n: wire
                      me=member, branch=branch, scope="bridge")
        if dry_run:
            if folder and device_rules.enabled(store) and backends.selection(config, store.data)[0] == "claude":
                _settings(root, folder, member, remove=False, preview=True, rollback=None)
            return result
        if expected_status is not None and expected_status != result["status"]:
            raise ValueError("权限已变化，请重新检查")
        if not register_clone(config_path, store, entry, git, folder, reuse=reuse, enroll=needs_roster):
            return dict(ok=True, code="already_added", status="已添加", key=key,  # i18n: wire
                        project_folder=project_folder(_find(_read_config(config_path), key)))
        if needs_roster:
            from .bridgeadmin import auto_enroll
            try:
                with delivery_guard(entry, store):
                    auto_enroll(config, entry, store, gh_runner)
            except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
                store.log(f"自动加入名单待重试：{error}", key)  # i18n: log
        return dict(result, project_folder=project_folder(entry), code="readonly" if reason else "joined", status="只读加入" if reason else "已加入")  # i18n: wire


def register_clone(config_path, store, entry, git, folder, *, created_sha=None, enroll=False, reuse=False):
    """原子发布克隆、配置及建桥者逐字节确认过的基准。"""
    key = entry["key"]
    with (FileLock(store.data / "scan.lock"), _mutex(store.guard),
          _mutex(store.data / ".settings.guard"), ExitStack() as undo):
        config = _read_config(config_path)
        if _find(config, key):
            return False
        dest, existing = clone_destination(store, key, entry["path"], staging=git.repo.parent)
        if existing != reuse:
            raise _clone_error()
        _check_locations(store, config["repos"], dest, folder)
        writes, files = _remove_plan(store, config, entry, include_clone=False)
        if created_sha and not reuse:
            # Complete the initial checkout in staging so rollback covers it too.
            _checkout(git.repo, created_sha, force=True)
        if reuse:
            # Never replace, check out or delete a user-owned worktree.
            existing_git = Git(dest, create_hooks=False)
            existing_git.check_delivery_refs(entry["branch"])
            existing_git.fetch(entry["branch"])
        elif dest == clone_path(store, key):
            dest.parent.mkdir()
            undo.callback(dest.parent.rmdir)
            git.repo.rename(dest)
            undo.callback(dest.rename, git.repo)
        else:
            # Keep a selected empty directory and its permissions intact.
            if git.repo.parent.parent != dest:
                raise _clone_error()
            for item in list(git.repo.iterdir()):
                target = dest / item.name
                if os.path.lexists(target):
                    raise _clone_error()
                item.rename(target)
                undo.callback(target.rename, item)
            state = writes.setdefault(store.path, read_json(store.path, {}))
            state.setdefault("managed_clones", {})[key] = _clone_identity(dest)
        if enroll:
            state = writes.setdefault(store.path, read_json(store.path, {}))
            state.setdefault("roster_retry", {})[key] = True
        if created_sha:
            state = writes.setdefault(store.path, read_json(store.path, {}))
            state.setdefault("repos", {})[key] = dict(
                last_sha=created_sha, checked_sha=created_sha, approved_sha=created_sha,
                pending_warnings=[], scan_inputs={k: entry[k] for k in ("scope", "me", "path", "branch")})
        if folder and device_rules.enabled(store) and backends.selection(config, store.data)[0] == "claude":
            _settings(config_path.parent.resolve(), folder, entry["me"], remove=False, preview=False, rollback=undo)
        config["repos"].append(entry)
        writes[config_path] = config
        _publish(store, writes, files)
        undo.pop_all()
        device_rules.refresh(store, config)
    return True


def _remove_empty(directory):
    if directory.is_dir() and not any(directory.iterdir()):
        directory.rmdir()


def set_group_label(config_path, store, key, label):
    if not isinstance(label, str) or label.splitlines() != [label]:
        raise ValueError("群组显示名须为单行文本")
    label = label.strip()
    if not 1 <= len(label) <= 40 or not label.isprintable():
        raise ValueError("群组显示名须为 1 至 40 个可打印字符")
    with FileLock(store.data / "scan.lock"), _mutex(store.guard):
        config = _read_config(config_path)
        entry = _find(config, key)
        if entry is None:
            raise ValueError("群组未添加")
        entry["label"] = label
        write_json(config_path, config)
        return dict(ok=True, group=group_key(entry), label=label)


def apply_project_settings(config_path, config, store):
    with FileLock(store.data / "scan.lock"), _mutex(store.data / ".settings.guard"), ExitStack() as undo:
        if config_path.is_file():
            config = _read_config(config_path)
        device_rules.refresh(store, config)
        install = device_rules.enabled(store)
        if install and backends.selection(config, store.data)[0] != "claude":
            return
        for entry in config["repos"]:
            if entry.get("workdir"):
                folder = _workdir(entry["workdir"], group_key(entry))
                _settings(config_path.parent.resolve(), folder, entry["me"], remove=not install,
                          preview=False, rollback=undo)
        undo.pop_all()


def link_workdir(config_path, store, key, workdir):
    with FileLock(store.data / "scan.lock"), _mutex(store.guard), ExitStack() as undo:
        config = _read_config(config_path)
        entry = _find(config, key)
        if entry is None:
            raise ValueError("群组未添加")
        key = group_key(entry)
        folder = _workdir(workdir, key) if workdir is not None else None
        _check_locations(store, config["repos"], _configured(entry["path"]), folder, current=entry)
        root = config_path.parent.resolve()
        previous = _configured(entry["workdir"]) if entry.get("workdir") else None
        if previous and previous != folder:
            _unmerge(root, previous, undo)
        if folder and device_rules.enabled(store) and backends.selection(config, store.data)[0] == "claude":
            _settings(root, folder, entry["me"], remove=False, preview=False, rollback=undo)
        entry["workdir"] = str(folder) if folder else None
        write_json(config_path, config)
        undo.pop_all()
        if previous and previous != folder:
            device_rules.remove(store, previous)
        device_rules.refresh(store, config)
        status = i18n.t("project_linked" if folder else "workdir_unlinked", i18n.current(store.data))
        return dict(ok=True, status=status, key=key, workdir=entry["workdir"], project_folder=project_folder(entry))


def unlink_workdir(config_path, store, key):
    return link_workdir(config_path, store, key, None)


def _remove_plan(store, config, entry, *, include_clone=True):
    key = group_key(entry)
    aliases = {key}
    old = entry.get("name")
    if old and not any(r is not entry and old in (r.get("name"), group_key(r)) for r in config["repos"]):
        aliases.add(old)
    state = read_json(_safe_child(store.data, "state.json"), {})
    settings_path = _safe_child(store.data, "settings.json")
    settings = read_json(settings_path, {})
    files = set()

    def handoff(item):
        path = store.handoff_path(item)
        files.update((path, path.with_suffix(".command")))

    for path in _safe_child(store.data, "handoff").glob("*.json"):
        if not re.fullmatch(r"[0-9a-f]{24}\.json", path.name):
            continue
        record = read_json(_safe_child(store.data, "handoff", path.name))
        if isinstance(record, dict) and record.get("repo") in aliases:
            files.add(path)
    for path in _safe_child(store.data, "queue").glob("*.json"):
        item = read_json(_safe_child(store.data, "queue", path.name))
        if item["repo"] in aliases:
            files.add(path)
            handoff(item)
    for field in ("repos", "managed_clones", "farewells", "join_requests", "pending_invites", "invite_checks", "member_events", "group_notices",
                  "roster_retry", "query_dates", "announcement_ids", "announcement_outbox", "admin_groups",
                  "joined_members", "departures", "send_previews", "send_receipts"):
        for alias in aliases:
            state.get(field, {}).pop(alias, None)
    for token, task in list(state.get("outbox", {}).items()):
        if task["group"] in aliases:
            del state["outbox"][token]
    for alias in aliases:
        state.get("published", {}).pop(alias, None)
    if "notices" in state:
        state["notices"] = [row for row in state["notices"] if row["key"] not in aliases]
        ids = {row["id"] for row in state["notices"]}
        state["notice_tray"] = [i for i in state.get("notice_tray", []) if i in ids]
    for field in ("handled", "handed_off_at", "handoff_backends", "plans", "mentions", "mention_retries", "seen", "shown",
                  "own_status_commits"):
        mapping = state.get(field, {})
        for token in list(mapping):
            parts = json.loads(token)
            if parts[0] in aliases:
                if field in ("handled", "handed_off_at", "handoff_backends") and len(parts) == 3:
                    handoff(dict(zip(("repo", "filename", "fingerprint"), parts)))
                del mapping[token]

    def belongs(token):
        parts = json.loads(token)
        return parts[0] in aliases or (parts[0] == "warning" and parts[1] in aliases)

    if "tray_repos" in state:
        state["tray_repos"] = [v for v in state["tray_repos"] if v not in aliases]
    for obj, field in ((state, "tray_letters"), (state, "attention_before_ack"),
                       (state.get("last_ui_launch", {}), "attention")):
        if field in obj:
            obj[field] = [v for v in obj[field] if not belongs(v)]
    remarks = settings.get("remarks", {})
    if remarks and all(isinstance(v, str) for v in remarks.values()):
        if len(config["repos"]) != 1:
            raise ValueError("旧版全局备注无法归属到唯一群组")
        settings["remarks"] = {group_key(config["repos"][0]): remarks}
    for field in ("remarks", "starred", "group_reminder_modes"):
        for alias in aliases:
            settings.get(field, {}).pop(alias, None)
    for alias in aliases:
        files.update((changes._directory(store, alias), history._cache_path(store.data, alias)))
    from .bridgeadmin import _receipt
    for operation in ("invite", "join-roster", "announce", "leave", "create", "upgrade"):
        files.add(_receipt(store, operation, key))
    path = _configured(entry["path"])
    managed = clone_path(store, key)
    if include_clone and path == managed:
        _check_locations(store, config["repos"], managed.parent, None, current=entry)
        if entry.get("workdir") and _overlap(managed.parent, _configured(entry["workdir"])):
            raise ValueError("工作目录与 Dot Bridge 克隆重叠")
        files.add(managed.parent)
    writes = {p: v for p, v in ((store.path, state), (settings_path, settings)) if v != read_json(p, {})}
    validated = {_safe_child(store.data, p.relative_to(store.data)) for p in files}
    return writes, {p for p in validated if p.exists()}


def _publish(store, writes, files):
    # 退役的文件先移到同一卷，任一配置替换失败均可按相反顺序还原。
    with ExitStack() as cleanup, ExitStack() as undo:
        if files:
            trash = Path(cleanup.enter_context(tempfile.TemporaryDirectory(dir=store.data)))
            for i, src in enumerate(sorted(files)):
                dst = trash / str(i)
                src.rename(dst)
                undo.callback(dst.rename, src)
        for path, obj in writes.items():
            original = path.read_bytes() if path.exists() else None
            write_json(path, obj)
            undo.callback(_restore, path, original)
        undo.pop_all()


def remove_group(config_path, store, key, *, dry_run=False):
    with ExitStack() as locks:
        if not dry_run:
            locks.enter_context(FileLock(store.data / "scan.lock"))
        config = _read_config(config_path)
        entry = _find(config, key)
        if entry is None:
            raise ValueError("群组未添加")
        key = group_key(entry)
        if not dry_run:
            locks.enter_context(delivery_guard(entry, store))
            locks.enter_context(_mutex(store.guard))
            locks.enter_context(_mutex(store.data / ".settings.guard"))
        writes, files = _remove_plan(store, config, entry)
        config["repos"].remove(entry)
        writes[config_path] = config
        with ExitStack() as undo:
            if entry.get("workdir"):
                folder = _configured(entry["workdir"])
                _check_locations(store, config["repos"], clone_path(store, key), folder)
                _settings(config_path.parent.resolve(), folder, entry["me"], remove=True,
                          preview=dry_run, rollback=undo)
            if dry_run:
                return dict(ok=True, status="将移除", key=key, workdir=entry.get("workdir"),  # i18n: cli
                            files=[str(p) for p in sorted(files | set(writes))])
            _publish(store, writes, files)
            undo.pop_all()
        if entry.get("workdir"):
            device_rules.remove(store, folder)
        device_rules.refresh(store, config)
        if clone_path(store, key) in files:
            _remove_empty(clone_path(store, key).parent)
        return dict(ok=True, status="已移除", key=key)  # i18n: cli



def leave_group(config_path, store, key, *, preview_hash=None, gh_runner=None, lang=None):
    from datetime import datetime
    from . import bridgeadmin, farewell
    from .parser import parse_departed, parse_roster

    with FileLock(store.data / "scan.lock", stale_after=None):
        config = _read_config(config_path)
        entry = _find(config, key)
        if entry is None:
            raise ValueError("群组未添加")
        key = group_key(entry)
        with delivery_guard(entry, store):
            base = None
            readonly = bool(entry.get("readonly"))
            if not readonly and entry.get("github"):
                canonical, info, _, _ = _lookup(config, key, gh_runner)
                if canonical.casefold() != key.casefold():
                    raise ValueError("目标群组不符")
                readonly = info["permissions"].get("push") is not True
            receipt = bridgeadmin._receipt(store, "leave", key)
            now = datetime.now()
            if preview_hash is not None:
                saved = read_json(receipt, {})
                if saved.get("preview_hash") != preview_hash or not saved.get("at"):
                    raise ValueError("退出预览已变化，请重新预览")
                previewed_at = datetime.fromisoformat(saved["at"])
                if previewed_at.date() != now.date():
                    raise ValueError("退出日期已变化，请重新预览")
                now = previewed_at
            if not readonly:
                git = Git(_configured(entry["path"]))
                if entry.get("github"):
                    bridgeadmin._check_origin(git, key)
                base = bridgeadmin._preview_tip(git, entry["branch"])
                readonly = not supported_version(git, git.objects(base, ".bridge"))
            target = dict(entry, path=str(_configured(entry["path"])))
            local = True
            if readonly:
                note, fields = "grp_leave_readonly", {}
            else:
                contracts = git.contracts(base).decode()
                me = entry["me"]
                local = me not in parse_roster(contracts) or me in parse_departed(contracts)
                note, fields = "grp_leave_absent", {}
                if not local:
                    from .groups import require_writable
                    require_writable(entry, store)
                    farewell.check_identity(target)
                    note, fields = "grp_leave_departed", dict(name=me, date=str(now.date()))
            # The preview hash binds the Chinese wording, so a language switch keeps the preview valid.
            digest = bridgeadmin._hash(["leave", entry, base, local, i18n.t(note, "zh", **fields), str(now.date())])
            if preview_hash is None:
                write_json(receipt, {"preview_hash": digest, "at": now.isoformat()})
                return dict(ok=True, key=key, preview_hash=digest, description=i18n.t(note, lang or "zh", **fields),
                            local_only=local)
            if preview_hash != digest:
                raise ValueError("退出预览已变化，请重新预览")
            if not local:
                raw = contracts.encode()
                revised = farewell.mark_departed(raw, me, str(now.date()))
                bridgeadmin.membership_push(git, entry["branch"], base, raw, revised, store, "退出群聊成员名单")  # i18n: letter
            with _mutex(store.guard), _mutex(store.data / ".settings.guard"), ExitStack() as undo:
                if entry.get("workdir"):
                    _settings(config_path.parent.resolve(), _configured(entry["workdir"]), entry["me"],
                              remove=True, preview=False, rollback=undo)
                writes, files = _remove_plan(store, config, entry)
                config["repos"].remove(entry)
                writes[config_path] = config
                _publish(store, writes, files)
                undo.pop_all()
            if entry.get("workdir"):
                device_rules.remove(store, _configured(entry["workdir"]))
            device_rules.refresh(store, config)
            return dict(ok=True, key=key, status="已退出", local_only=local)  # i18n: wire
