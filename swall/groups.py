"""群组配置。群键保留 GitHub 返回的大小写，显示名不参与寻址。"""
from collections import Counter
from functools import wraps
import re


def analysis_allowed(repo, record):
    return (not repo.get("readonly") and not record.get("protocol_readonly")
            and (repo.get("scope") != "bridge" or bool(record.get("approved_sha"))))


def delivery_guard(repo, store):
    """让同一群的写入、邀请跟进和退出清理互斥，兼容旧版群配置。"""
    from .changes import _digest
    from .state import FileLock
    return FileLock(store.data / ("group-" + _digest(group_key(repo)) + ".lock"), stale_after=None)


def guarded_delivery(method):
    @wraps(method)
    def guarded(config, repo, store, *args, **kwargs):
        with delivery_guard(repo, store):
            require_writable(repo, store)
            return method(config, repo, store, *args, **kwargs)
    return guarded


def write_refusal(repo, store, *, record=None):
    """Why nothing can be written to the group, or None: (the sentence require_writable raises, whether it lasts).
    It lasts for a read-only group, one whose protocol this version only reads and a bridge whose whole .bridge/ is
    not confirmed yet: no retry changes it, and leaving every group skips them (main.py farewell, the uninstall
    dialog); a group whose settings changed since the last scan can be written to after the next one."""
    if record is None and store is not None:
        record = store.read()["repos"].get(group_key(repo), {})
    if record and record.get("protocol_readonly"):
        return "该群协议版本不受支持，只读，请更新 Dot Bridge", True
    if repo.get("readonly") or record and record.get("scan_inputs", {}).get("readonly"):
        return "该群为只读，无法发信", True
    if repo.get("scope") == "bridge":
        record = record or {}
        inputs = record.get("scan_inputs", {})
        if any(inputs.get(field, repo[field]) != repo[field] for field in ("me", "path", "branch")):
            return "群组配置已变化，请重新打开群组", False
        if not analysis_allowed(repo, record):
            if repo.get("subgroup"):   # another group of the repository: its own folder is reviewed
                from .bridgeroot import bridge_root
                return f"首次加入，请先确认这个群的整个文件夹 {bridge_root(repo)}/", True
            return "首次加入，请先确认整份 .bridge/", True
    return None


def require_writable(repo, store, *, record=None):
    refusal = write_refusal(repo, store, record=record)
    if refusal:
        raise ValueError(refusal[0])


def group_key(repo):
    if "key" in repo:
        return repo["key"]
    # 直接调用扫描、历史或发送模块也可能传入旧配置。
    normalized = dict(repo)
    normalize(normalized)
    return normalized["key"]


def group_github(repo):
    """The GitHub repository (owner/name) a group is in; "" for an old entry that has none. What is asked of the
    repository (its links, the GitHub API, the origin of a clone) takes this, never the group's key: more than one
    group can be in a repository, and only its default group's key is the repository's name. "" is refused there."""
    if "key" in repo:
        return repo.get("github") or ""
    normalized = dict(repo)
    normalize(normalized)
    return normalized["github"]


def groups_of_repo(config, github):
    """The groups of config in the GitHub repository github (owner/name, in any case)."""
    if not github:
        return []
    return [repo for repo in config.get("repos", ()) if group_github(repo).casefold() == github.casefold()]


def default_label(repo):
    """A group's name when nobody has named it: an old entry's own name (from before groups were keyed by their
    repository, as earlier versions showed it), else its repository's name; another group of a repository has its
    folder's name after it."""
    github = repo.get("github") or ""
    name = repo.get("name") or (github.split("/")[1] if "/" in github else group_key(repo))
    return f"{name} · {repo['subgroup']}" if repo.get("subgroup") else name


def group_label(repo, info=None):
    """The one name of a group: the user's own on this device (label), else the name in the group's reviewed GROUP.md
    (info: groupinfo.of), else default_label. info only for what the user reads (the sidebar, a chat card, a notice,
    the review window); never for what an AI reads at the start of a session, a commit or a comment, where anyone
    with write access to the repository could put words."""
    name = info.get("name") if isinstance(info, dict) else None
    return repo.get("label") or (name if isinstance(name, str) and name else None) or default_label(repo)


def shown_names(labels):
    """The name each group is shown by ({key: label} → {key: name}): its label, or "label · key" when another group's
    label is the same but for case, so that two groups never look alike in the sidebar, the chat card or a send."""
    count = Counter(label.casefold() for label in labels.values())
    return {key: f"{label} · {key}" if count[label.casefold()] > 1 else label for key, label in labels.items()}


def full_name(label, shown, subgroup, named):
    if not subgroup:
        return shown
    return f"{label} · {shown if named else subgroup}"


def normalize(repo):
    github = repo.get("github", "")
    if not isinstance(github, str):
        raise ValueError("github 应为 GitHub 所有者/仓库名")
    if github:
        github = github.strip()
        for prefix in ("https://github.com/", "git@github.com:"):
            if github.startswith(prefix):
                github = github[len(prefix):]
                break
        github = github.removesuffix("/").removesuffix(".git")
        if github.endswith(".git"):
            raise ValueError("github 仓库名后有重复的 .git")
        if (not re.fullmatch(r"[a-zA-Z0-9_-]+/[a-zA-Z0-9_.-]+", github)
                or github.split("/")[1] in (".", "..")):
            raise ValueError("github 应为 GitHub 所有者/仓库名")
    name = repo.get("name")
    if name is not None and (not isinstance(name, str) or not name or not name.isprintable()):
        raise ValueError("旧仓库名无效")
    key = github or name
    if not github and (not name or re.search(r'[<>:"/\\|?*]', name) or name.startswith("~")):
        raise ValueError("缺少有效的旧仓库名")
    # A label is the user's own name for the group on this device (groupadmin.set_group_label); none is filled in.
    if "label" in repo and (not isinstance(repo["label"], str) or not repo["label"] or not repo["label"].isprintable()):
        raise ValueError("群组显示名无效")
    subgroup = repo.get("subgroup")
    scope = repo.get("scope", "repo" if subgroup is None else "bridge")
    if scope not in ("repo", "bridge"):
        raise ValueError("群组 scope 无效")
    if subgroup is not None:
        # Another group of the repository (.bridge/groups/<subgroup>): its key has a third part, which no link to
        # GitHub has (parse_link), so a key taken for the repository's name is refused there.
        from .bridgeroot import NAME
        if not isinstance(subgroup, str) or not NAME.fullmatch(subgroup):
            raise ValueError("子群名须为 1 至 40 个小写字母、数字或连字符，以字母或数字开头")
        if not github:
            raise ValueError("子群必须写明 github 仓库")
        if scope != "bridge":
            raise ValueError("子群只能按桥目录审核（scope 须为 bridge）")
        key = f"{github}/{subgroup}"
    repo.update(key=key, github=github, scope=scope)

