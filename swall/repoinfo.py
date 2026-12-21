"""Whether a group's repository is public. GitHub says it in its answer to repos/<owner>/<name> (groupadmin._lookup):
this module is the one place that reads it, and the one that keeps what was last seen in state["repo_info"], per
repository (a public repository shows every group in it to anyone), only for the repositories of groups that are
added: a check before joining writes nothing."""
import time

from . import i18n

PUBLIC, INTERNAL, PRIVATE, UNKNOWN = "public", "internal", "private", "unknown"
# An answer the same as the one kept, less than this many seconds after it, is not written again: a write of
# state.json wakes the windows, and some lookups come every scan (the protocol upgrade's write access).
RECHECK = 3600
_VISIBILITY = {"public": PUBLIC, "internal": INTERNAL, "private": PRIVATE}


def repo_exposure(info):
    """public, internal (every member of the enterprise can read it), private or unknown. visibility decides when the
    answer has it; else private (False: public, True: private). Anything else, neither field or a value not known
    here, is unknown: nothing is tagged and nothing held back."""
    if not isinstance(info, dict):
        return UNKNOWN
    visibility = info.get("visibility")
    if visibility is not None:
        return _VISIBILITY.get(visibility, UNKNOWN) if isinstance(visibility, str) else UNKNOWN
    private = info.get("private")
    if private is True:
        return PRIVATE
    if private is False:
        return PUBLIC
    return UNKNOWN


def _slot(github):
    return github.casefold()


def remember_repo(state, github, info, *, now=None):
    """Keeps what GitHub said of the repository github (owner/name) in state["repo_info"]: private, visibility (read
    back the same by repo_exposure) and when. Returns whether it has just turned public from known private or internal:
    the first answer only sets the baseline, and turning back to private says nothing (the tag goes)."""
    table = state.setdefault("repo_info", {})
    slot = _slot(github)
    before = repo_exposure(table[slot]) if slot in table else None
    table[slot] = dict(_fields(info), checked_at=time.time() if now is None else now)
    return before in (PRIVATE, INTERNAL) and repo_exposure(table[slot]) == PUBLIC


def _fields(info):
    private, visibility = info.get("private"), info.get("visibility")
    if visibility is not None:
        visibility = visibility[:32] if isinstance(visibility, str) else "?"
    return dict(private=private if isinstance(private, bool) else None, visibility=visibility)


def _kept(state, github, info, now):
    """Whether what is kept already says the same, and was checked less than RECHECK seconds ago."""
    record = (state.get("repo_info") or {}).get(_slot(github))
    return (isinstance(record, dict) and all(record.get(k) == v for k, v in _fields(info).items())
            and 0 <= now - record.get("checked_at", 0) < RECHECK)


def known(state, github):
    """Whether the repository was looked up already (invites.follow_up looks up the others at the next scan)."""
    return isinstance(github, str) and bool(github) and _slot(github) in (state.get("repo_info") or {})


def exposure(state, github):
    """What the sidebar, the send previews and the session report say: what was last seen, never a network call. A
    group with no GitHub repository, or one not looked up yet, is unknown."""
    if not isinstance(github, str) or not github:
        return UNKNOWN
    return repo_exposure((state.get("repo_info") or {}).get(_slot(github)))


# What a preview says of who can read the repository, by exposure (catalog keys). A check before joining does not
# say that it is not known (unknown=False); the command line adds how a public one is confirmed (cli=True).
_LINES = {PUBLIC: "grp_exposure_public", INTERNAL: "grp_exposure_internal", UNKNOWN: "grp_exposure_unknown"}


def preview_lines(exposure, lang, *, unknown=True, cli=False):
    if exposure not in _LINES or exposure == UNKNOWN and not unknown:
        return []
    lines = [i18n.t(_LINES[exposure], lang)]
    if cli and exposure == PUBLIC:
        lines.append(i18n.t("grp_public_ok_hint", lang))
    return lines


def push_ack(exposure, preview, public_ok):
    """The tick a push into a public repository needs (a new bridge; a new group in it, later), for the options its
    preview hash binds. preview: the options the preview saved, None while previewing; a preview of a public
    repository is one of a push confirmed with the tick. Confirming, the repository must be as it was in the preview
    (else the hash would not match: preview again) and a public one must come with public_ok, the user's tick."""
    if preview is not None:
        if preview.get("exposure") != exposure:
            raise ValueError("预览哈希不符，请重新预览")
        if exposure == PUBLIC and public_ok is not True:
            raise i18n.coded(ValueError("这是公开仓库，确认推送前请先勾选“我知道这是公开仓库”（命令行加 --public-ok）"),
                             "public_ack_required")
    return exposure == PUBLIC


def groups_of(config, github):
    return [repo for repo in config.get("repos", ())
            if isinstance(repo.get("github"), str) and repo["github"] and _slot(repo["github"]) == _slot(github)]


def note(store, config, github, info):
    """After each lookup of an added group's repository: remember_repo in a state transaction of its own, and when the
    repository has just turned public, one repo_public notice, whichever lookup sees it first. A repository with no
    group in config is left alone."""
    from . import notices
    groups = groups_of(config, github)
    if not groups or _kept(store.read(), github, info, time.time()):
        return
    with store.edit() as state:
        if remember_repo(state, github, info):
            params = dict(repo=github, n=len(groups))
            notices.add(store, state, groups[0], "repo_public", i18n.tn("notice_repo_public", len(groups), "zh",
                                                                       repo=github),
                        text_key="notice_repo_public", params=params)
