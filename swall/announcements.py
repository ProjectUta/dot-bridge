"""管理员提交评论与本机公告通知。"""
from datetime import datetime
import json
import uuid

from . import analyze, backends, bridgeadmin, groupadmin, i18n, invites, notices, send
from .groups import group_github, group_key
from .parser import MEMBER_NAME
from .state import read_json, write_json

# Older clients compare the first line literally. Keep emitting v1.
HEADER = "sage-notice v1"
HEADERS = (HEADER, "dotbridge-notice v1", "dot-bridge-notice v1")
SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["risk", "summary", "suspicious"],
    "properties": {
        "risk": {"type": "string", "enum": ["低", "中", "高"]},  # i18n: wire
        "summary": {"type": "string", "maxLength": 80},
        "suspicious": {"type": "array", "maxItems": 20, "items": {"type": "string", "maxLength": 500}},
    },
}


def _assess(config, store, key, row, body, author):
    lang = i18n.current(store.data)   # 模型用这种语言写摘要；固定摘要存中文原文 + 键，显示时按读者的语言
    if backends.selection(config, store.data)[0] == "none":
        return dict(summary=i18n.t("no_ai_notice", "zh"), summary_key="no_ai_notice", warn=True)
    try:
        report, error = analyze.run_analysis(
            config, i18n.t("announcement_task", lang, language=i18n.LANGS[lang]),
            i18n.t("announcement_system", lang), SCHEMA,
            analyze.data_block("ANNOUNCEMENT", body) + analyze.data_block("SENDER", author), data=store.data)
        if report is not None:
            return dict(report, warn=report["risk"] in ("中", "高"))  # i18n: wire
    except Exception as exc:
        error = str(exc) or type(exc).__name__
    store.log(f"公告 {row['id']} 分析失败：{error}", key)  # i18n: log
    return dict(analysis_error=error or "分析失败", summary=i18n.t("announcement_unanalyzed", "zh"),
                summary_key="announcement_unanalyzed", warn=True)


def _created(row):
    return datetime.fromisoformat(row["created_at"].replace("Z", "+00:00")).timestamp()


def _record(store, repo, row, body, accepted, own, **assessment):
    key = group_key(repo)
    with store.edit() as state:
        seen = state.setdefault("announcement_ids", {}).setdefault(key, {})
        token = str(row["id"])
        if token in seen:
            return
        seen[token] = _created(row)
        if accepted:
            notices.add(store, state, repo, "announcement", body, sender=row["user"]["login"],
                        at=seen[token], read=own, **assessment)


def receive(config, store, repo, exe, gh, comments, now):
    key = group_key(repo)
    seen = set(store.read().get("announcement_ids", {}).get(key, {}))
    analyses = 0
    account = None
    cutoff = now - notices.LIFETIME
    for row in comments:
        lines = (row.get("body") or "").replace("\r\n", "\n").split("\n", 3)
        if (len(lines) != 4 or lines[0] not in HEADERS or lines[1:3] != [key, ""]
                or not 0 < len(lines[3]) <= 2000 or "\x00" in lines[3]):
            continue
        author = (row.get("user") or {}).get("login", "")
        if not MEMBER_NAME.fullmatch(author) or str(row["id"]) in seen or _created(row) < cutoff:
            continue
        try:
            info = json.loads(gh([exe, "api", f"repos/{group_github(repo)}/collaborators/{author}/permission"]))
            accepted = info["permission"] == "admin"
        except send.GitHubHttpError as error:
            if error.status != 404:
                raise
            accepted = False
        if accepted and account is None:
            account = gh([exe, "api", "user", "--jq", ".login"]).strip()
            if isinstance(account, bytes):
                account = account.decode()
        if not accepted:
            store.log(f"忽略非管理员 {author} 的公告评论 {row['id']}", key)  # i18n: log
        own = accepted and author.casefold() == account.casefold()
        assessment = {}
        if accepted and not own:
            if analyses >= 3:
                continue
            analyses += 1
            assessment = _assess(config, store, key, row, lines[3], author)
        _record(store, repo, row, lines[3], accepted, own, **assessment)
        seen.add(str(row["id"]))


def validate_body(body):
    if not isinstance(body, str) or not 0 < len(body) <= 2000 or "\x00" in body:
        raise ValueError("公告须为 1 至 2000 字符的纯文本")


def is_admin(config, github, gh_runner=None, store=None):
    """Whether the user signed in to GitHub is an admin of the repository github (groups.group_github)."""
    canonical, info, _, _ = groupadmin._lookup(config, github, gh_runner, store=store)
    return canonical.casefold() == github.casefold() and info["permissions"].get("admin") is True


def saved_hash(store, key, body):
    saved = read_json(bridgeadmin._receipt(store, "announce", key), {})
    if not saved.get("nonce") or saved.get("preview_hash") != bridgeadmin._hash([key, body, saved["nonce"]]):
        raise i18n.coded(ValueError("公告预览已变化，请重新预览"), "preview_changed")
    return saved["preview_hash"]


def combined_hash(hashes):
    return bridgeadmin._hash(sorted(hashes.items()))


def announce(path, store, key, body, *, preview_hash=None, gh_runner=None):
    validate_body(body)
    with bridgeadmin._write_target(path, store, key, writable=False) as (config, repo, _):
        key = group_key(repo)
        if repo.get("readonly"):
            raise ValueError("只读群组无法发公告")
        if not is_admin(config, group_github(repo), gh_runner, store):
            raise ValueError("只有仓库管理员能发通知")
        receipt = bridgeadmin._receipt(store, "announce", key)
        if preview_hash is None:
            saved = read_json(receipt, {})
            # 相同正文重新预览时保留未完成的发送凭据，响应丢失后仍能查回原评论。
            item = store.read().get("announcement_outbox", {}).get(key, {})
            retry = item.get("comment_sha") and "id" not in item and item["preview_hash"] == saved.get("preview_hash")
            nonce = saved["nonce"] if retry else uuid.uuid4().hex
            digest = bridgeadmin._hash([key, body, nonce])
            write_json(receipt, dict(nonce=nonce, preview_hash=digest))
            from . import repoinfo   # a comment on a public repository can be read by anyone: the preview says so
            return dict(ok=True, key=key, description=body, preview_hash=digest,
                        exposure=repoinfo.exposure(store.read(), repo.get("github")))   # as is_admin looked it up
        if saved_hash(store, key, body) != preview_hash:
            raise i18n.coded(ValueError("公告预览已变化，请重新预览"), "preview_changed")
        with store.edit() as state:
            outbox = state.setdefault("announcement_outbox", {})
            if outbox.get(key, {}).get("preview_hash") != preview_hash:
                outbox[key] = dict(preview_hash=preview_hash)
            item = outbox[key]
        if "id" not in item:
            row = invites._comment(config, repo, store, item, f"{HEADER}\n{key}\n\n{body}", gh_runner,
                                   lambda s: s["announcement_outbox"][key],
                                   alternatives=tuple(f"{h}\n{key}\n\n{body}" for h in HEADERS[1:]))
            _record(store, repo, row, body, True, True)
            with store.edit() as state:
                state["announcement_outbox"][key]["id"] = row["id"]
        return dict(ok=True, key=key)
