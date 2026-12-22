"""A group's own information: GROUP.md in its root (bridgeroot.paths: group_info), the name the group goes by, what it
is for and the project it goes with. Any member with write access may change it, so it is the group's to share and
nobody's to trust: only the copy at the commit this device has reviewed is read (refresh, into state.group_info[key]),
it is shown to the user (groups.group_label with info) and never written into what an AI reads at the start of a
session, a commit message or a comment (groups.group_label without it).

The file is a header as a letter's is, and nothing else:

    ---
    name: 闲聊
    purpose: 闲聊
    project: example-org/tiny-tool
    ---

A field this version does not know is left alone; a known one that is not valid makes the whole file count as none.
"""
import re

from .bridgeroot import bridge_root
from .gitio import Git, GitError

PURPOSES = ("开发", "闲聊", "其他")  # i18n: wire
FIELDS = ("name", "purpose", "project")
NAME_MAX = 40       # a group's name, here and as the user renames it on this device (groupadmin.set_group_label)
MAX_BYTES = 4096    # a larger GROUP.md is not read
_REPOSITORY = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}")


def check_name(text):
    """A group's name without the blanks around it: one line, 1 to NAME_MAX printable characters. The same rule for
    GROUP.md and for the name the user gives a group on this device."""
    if not isinstance(text, str) or text and text.splitlines() != [text]:
        raise ValueError("群组显示名须为单行文本")
    name = text.strip()
    if not 1 <= len(name) <= NAME_MAX or not name.isprintable():
        raise ValueError("群组显示名须为 1 至 40 个可打印字符")
    return name


def check_project(text):
    """The project a group goes with, only ever shown: a GitHub owner/name, or a plain name of 1 to 40 printable
    characters without / \\ : @ (so no local path or e-mail address fits); "" for none."""
    if text is None:
        return ""
    if not isinstance(text, str):
        raise ValueError("对应的项目须为 GitHub 的 owner/name 或 1 至 40 个字符的名字")
    project = text.strip()
    if not project:
        return ""
    if _REPOSITORY.fullmatch(project) and project.split("/")[1] not in (".", ".."):
        return project
    if len(project) <= 40 and project.isprintable() and not any(c in project for c in "/\\:@"):
        return project
    raise ValueError("对应的项目须为 GitHub 的 owner/name 或 1 至 40 个字符的名字")


def validate(name, purpose, project=""):
    """{name, purpose, project} as GROUP.md has them, or ValueError."""
    name = check_name(name)
    if purpose not in PURPOSES:
        raise ValueError("群组用途须为开发、闲聊或其他")
    return dict(name=name, purpose=purpose, project=check_project(project))


def render(info):
    """GROUP.md for info (validate)."""
    info = validate(info.get("name"), info.get("purpose"), info.get("project"))
    lines = ["---", "name: " + info["name"], "purpose: " + info["purpose"]]
    if info["project"]:
        lines.append("project: " + info["project"])
    return ("\n".join(lines + ["---"]) + "\n").encode("utf-8")


def parse(raw):
    """{name, purpose, project} of GROUP.md (bytes), or ValueError."""
    if len(raw) > MAX_BYTES:
        raise ValueError("GROUP.md 过大")
    lines = raw.decode("utf-8").removeprefix("﻿").splitlines()
    end = next((i for i, line in enumerate(lines) if i and line.strip() == "---"), None)
    if not lines or lines[0].strip() != "---" or end is None:
        raise ValueError("GROUP.md 应以 --- 开始和结束")
    fields = {}
    for line in lines[1:end]:
        if not line.strip():
            continue
        name, colon, value = line.partition(":")
        if not colon:
            raise ValueError("GROUP.md 的每一行应为“字段: 值”")
        name = name.strip()
        if name in FIELDS:
            if name in fields:
                raise ValueError("GROUP.md 有重复的字段")
            fields[name] = value.strip()
    return validate(fields.get("name"), fields.get("purpose"), fields.get("project", ""))


def read(git, sha, root):
    """(info, reason) for GROUP.md of the group whose root is root at sha: (None, None) when there is none, (None,
    the reason) when it is not valid."""
    entry = git.objects(sha, root).get("GROUP.md")
    if entry is None:
        return None, None
    mode, size, oid = entry
    if mode != b"100644" or size > MAX_BYTES:
        return None, "GROUP.md 不是普通文件或过大"
    try:
        return parse(git.blobs([oid], max_letter_bytes=MAX_BYTES)[oid]), None
    except ValueError as error:   # UnicodeDecodeError too
        return None, str(error)


def of(state, key):
    """What state.group_info has for the group key (refresh), or None."""
    info = state.get("group_info", {}).get(key)
    return info if isinstance(info, dict) else None


def reviewed_commit(record, scope):
    """The commit of a group this device has reviewed: the approved one (scope=bridge), or the last one checked with
    nothing left to review (scope=repo, bridgeupgrade.repo_baseline)."""
    if scope == "bridge":
        sha = record.get("approved_sha")
        return sha if isinstance(sha, str) and sha else None
    from .bridgeupgrade import repo_baseline
    return repo_baseline(record)


def refresh(store, key, repo, git=None, *, state=None):
    """state.group_info[key] from GROUP.md at the commit of the group this device has reviewed (reviewed_commit), read
    again only when that commit has changed: {sha, name, purpose, project}, or {sha} alone when there is no valid
    GROUP.md there. Nothing before the first review. A failure to read leaves it for the next time. state: a copy
    just read, to tell without reading again that nothing has changed."""
    scope = repo.get("scope", "repo")
    if state is None:
        state = store.read()
    sha = reviewed_commit(state["repos"].get(key, {}), scope)
    known = of(state, key)
    if not sha or known is not None and known.get("sha") == sha:
        return known
    try:
        info, reason = read(Git(repo["path"]) if git is None else git, sha, bridge_root(repo))
    except (GitError, OSError, ValueError, RuntimeError):   # GitError is one; so is a missing Git program
        return known
    entry = dict(sha=sha, **(info or {}))
    with store.edit() as live:
        if reviewed_commit(live["repos"].get(key, {}), scope) != sha:
            return of(live, key)   # reviewed again meanwhile: read then
        live.setdefault("group_info", {})[key] = entry
    if reason:
        store.log(f"群信息无效：{reason}", key)  # i18n: log
    return entry
