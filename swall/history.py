"""Read letter history at the last completed scan, with no ref resolution or checkout."""
from datetime import datetime
import hashlib
import json
import re
import unicodedata
from threading import Lock

from . import analyze, gitio, i18n, parser, richtext, state
from .bridgeroot import bridge_root, paths
from .groups import group_key, group_label
from .send import letter_timestamp_and_title

_FOLDERS = ("inbox", "archive")
_BODY_BYTES = 200 * 1024
# 7: the readers of a letter leave a muted member out of the count, the user's own unread is their own receipt, each
# row has its reply defaults, the roster each member's state (L4): a row worked out by version 6 is never used.
_CACHE_VERSION = 7
_cache = {}
_body_cache = {}
_cache_lock = Lock()
_group_locks = {}
_objects = {}
_summaries = {}
_search_indexes = {}


def _group_lock(group):
    with _cache_lock:
        return _group_locks.setdefault(group, Lock())


def checked_commit(record):
    sha = gitio.checked_sha(record)
    # A damaged record must never turn into a ref lookup (for example "HEAD").
    return sha if isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", sha) else None


def _trees(git, sha, root):
    return {
        folder: {name: (size, oid) for name, (mode, size, oid) in git.objects(sha, f"{root}/{folder}").items()
                 if mode in (b"100644", b"100755") and parser.valid_filename(name)}
        for folder in _FOLDERS
    }


def _parse_blob(data, filename, roster, folder):
    try:
        raw = data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("utf-8", "replace"), parser.FormatError("信件不是有效的 UTF-8（无效字节显示为替换字符）")
    # archive 里的旧信允许没有已读确认段（legacy）。
    return raw, parser.parse_letter(filename, raw, roster, legacy=folder == "archive")


def _resolve_reference(letter, trees):
    if isinstance(letter, parser.Letter) and letter.reply_to and not any(
            letter.reply_to in tree for tree in trees.values()):
        letter = parser.FormatError("reply_to 在当前提交的 inbox 和 archive 中都不存在")
    return letter


def _letter(data, filename, roster, trees, folder):
    raw, letter = _parse_blob(data, filename, roster, folder)
    return raw, _resolve_reference(letter, trees)


def _summary(body):
    if "一句话摘要" not in body:  # i18n: letter
        return ""
    inside = False
    for block in richtext.parse(body):
        if block["type"] == "heading":
            inside = (block["level"] == 2 and
                      "".join(span["text"] for span in block["inlines"]).strip() == "一句话摘要")  # i18n: letter
        elif inside and block["type"] == "paragraph":
            return "".join(span["text"] for span in block["inlines"]).strip()[:200]
        elif inside and block["type"] == "list":
            items = [text for text in ("".join(span["text"] for span in item).strip() for item in block["items"])
                     if text]
            # Joined into one line: an item's own full stop gives way to the separator, the last one stays.
            return "；".join([item.rstrip("。；;") for item in items[:-1]] + items[-1:])[:200]  # i18n: letter
    return ""


def _excerpt(body):
    for line in body.splitlines():
        line = re.sub(r"^(?:[-+*>]|\d+[.)])\s+", "", line.strip())
        if line and not re.match(r"^#{1,6}(?:\s|$)", line):
            return line[:200]
    return ""


def _cache_path(cache_dir, group):
    digest = hashlib.sha256(group.encode("utf-8")).hexdigest()
    return state.safe_child(cache_dir, "history", digest + ".json")


def _cache_slot(key):
    return "\n".join(key)


def _read_disk_cache(cache_dir, key, revision):
    if cache_dir is None:
        return None
    sha, max_letter_bytes, muted = revision
    try:
        data = json.loads(_cache_path(cache_dir, key[0]).read_text("utf-8"))
        if not isinstance(data, dict) or data.get("version") != _CACHE_VERSION:
            return None
        entry = (data.get("entries") or {}).get(_cache_slot(key))
        if not isinstance(entry, dict):
            return None
        if (entry.get("sha") != sha or entry.get("max_letter_bytes") != max_letter_bytes
                or entry.get("muted") != list(muted)):
            return None
        rows = entry["rows"]
        members = entry["members"]
        roster = entry["roster"]
        if not isinstance(roster, dict):
            return None
        raw_trees = entry["trees"]
        if not (isinstance(rows, list) and isinstance(members, list) and isinstance(raw_trees, dict)):
            return None
        trees = {
            folder: {name: (int(pair[0]), str(pair[1])) for name, pair in (raw_trees.get(folder) or {}).items()}
            for folder in _FOLDERS
        }
        return rows, members, trees, roster
    except (OSError, ValueError, TypeError, KeyError):
        return None


def _write_disk_cache(cache_dir, key, revision, rows, members, trees, roster):
    if cache_dir is None:
        return
    sha, max_letter_bytes, muted = revision
    path = _cache_path(cache_dir, key[0])
    try:
        try:
            existing = json.loads(path.read_text("utf-8"))
            if not isinstance(existing, dict) or existing.get("version") != _CACHE_VERSION:
                existing = {}
        except (OSError, ValueError):
            existing = {}
        entries = existing.get("entries")
        if not isinstance(entries, dict):
            entries = {}
        entries[_cache_slot(key)] = {
            "sha": sha,
            "max_letter_bytes": max_letter_bytes,
            "muted": list(muted),
            "rows": rows,
            "members": members,
            "roster": roster,
            "trees": {
                folder: {name: [size, oid] for name, (size, oid) in trees[folder].items()}
                for folder in _FOLDERS
            },
        }
        state.write_json(path, {"version": _CACHE_VERSION, "entries": entries})
    except OSError:
        pass  # A read-only disk must not break history viewing.


def _row_id(group, folder, name, stamp):
    try:
        time = datetime.strptime(stamp or "", "%Y%m%d-%H%M").isoformat()
    except ValueError:
        time = ""
    return dict(key=f"{group}/{folder}/{name}", group=group, filename=name, folder=folder, time=time)


def include_queue_errors(listed, queued, lang):
    # History intentionally excludes links and invalid filenames. A completed
    # scan can still queue these for review. Use its diagnostic, never the path.
    known = {r["filename"] for r in listed["letters"] if r["folder"] == "inbox"}
    extra = []
    for item in queued:
        name = item["filename"]
        if item.get("format_error") and name not in known:
            stamp, _ = letter_timestamp_and_title(name)
            extra.append(dict(_row_id(listed["group"], "inbox", name, stamp), label=listed["label"], format_error=True,
                              error=i18n.diagnostic(item["format_error"], lang, fallback="format_error")))
    if extra:
        listed["letters"].extend(extra)
        listed["letters"].sort(key=lambda r: (r["time"], r["filename"]))


def _load(repo, sha, max_letter_bytes, previous=None, muted=()):
    """muted: who has muted the group, in effect here (state.muted): not counted as readers to wait for, and left out of
    the others of a reply to all (parser.Membership.skip)."""
    git = gitio.Git(repo["path"])
    group, root = group_key(repo), bridge_root(repo)
    contracts = git.contracts(sha, root).decode("utf-8")
    group_members = parser.Membership(contracts, muted=muted)
    roster = {name: group_members.state(name) for name in group_members.names}
    members = [name for name in group_members.names if name not in group_members.absent]
    trees = _trees(git, sha, root)
    semantics = (_CACHE_VERSION, max_letter_bytes, frozenset(roster))
    old_blobs, old_letters = {}, {}
    if previous and previous[0][:2] == semantics[:2]:
        old_blobs = previous[1]
        if previous[0] == semantics:
            old_letters = previous[2]
    wanted = {oid for tree in trees.values() for size, oid in tree.values() if size <= max_letter_bytes}
    blobs = {oid: old_blobs[oid] for oid in wanted & old_blobs.keys()}
    missing = wanted - blobs.keys()
    if missing:
        blobs.update(git.blobs(missing, max_letter_bytes=max_letter_bytes))
    parsed = {}
    rows = []
    bodies = {}
    for folder, tree in trees.items():
        for name, (size, oid) in tree.items():
            if size > max_letter_bytes:
                letter = parser.FormatError(f"信件超过 {max_letter_bytes} 字节上限")
            else:
                # 解析结果随目录不同（archive 用 legacy 规则），缓存键要带上目录。
                identity = (folder, name, oid)
                letter = old_letters.get(identity)
                if letter is None:
                    _, letter = _parse_blob(blobs[oid], name, roster, folder)
                parsed[identity] = letter
                letter = _resolve_reference(letter, trees)
                malformed = isinstance(letter, parser.FormatError)
                source = blobs[oid].decode("utf-8", "replace") if malformed else letter.body
                bodies[(folder, name)] = (source, malformed)
            stamp, title = letter_timestamp_and_title(name)
            row = _row_id(group, folder, name, stamp)
            if isinstance(letter, parser.FormatError):
                row.update(format_error=True, error=letter.reason)
            else:
                # Each receipt of one in the group has its chip (readers); a muted one's is not waited for, nor
                # counted in readers_total. The user's own read or unread is their own receipt alone (C-S6, U2).
                current = {n: checked for n, checked in letter.receipts.items() if n not in group_members.absent}
                read = letter.receipts.get(repo["me"])
                reply_default, reply_all_default = parser.reply_defaults(letter, repo["me"], group_members)
                row.update({"from": letter.sender}, departed=letter.sender in group_members.departed, to=letter.to, type=letter.type, mention=letter.mention == "是",  # i18n: wire
                           reply_to=letter.reply_to, title=title, summary=_summary(letter.body),
                           excerpt=_excerpt(letter.body),
                           read_by=[member for member, checked in current.items() if checked],
                           readers=list(current),
                           readers_total=sum(1 for n in current if n not in group_members.muted),
                           read_by_me=read, unread=folder == "inbox" and read is False,
                           reply_default=reply_default, reply_all_default=reply_all_default)
                muted_readers = [n for n in current if n in group_members.muted]
                if muted_readers:
                    row["muted_readers"] = muted_readers
            rows.append(row)
    rows.sort(key=lambda row: (row["time"], row["filename"]))
    return rows, members, trees, roster, bodies, (semantics, blobs, parsed)


def flush_disk_cache(cache_dir, pending):
    """窗口退出时保存本窗口查询过且仍在内存中的版本。"""
    with _cache_lock:
        requests = pending.copy()
        pending.clear()
    for key, revision in requests.items():
        with _group_lock(key[0]):
            cached = _cache.get(key)
            if cached and cached[0] == revision:
                _write_disk_cache(cache_dir, key, *cached)


def list_letters(repo_cfg, record, *, limit=2000, lang="zh", max_letter_bytes=None, cache_dir=None, excerpt=False,
                 with_inbox_oids=False, defer_cache=None, topics=None, info=None, muted=None):
    """info: the group's reviewed GROUP.md (groupinfo.of), for its name as the user reads it (label). muted: who has
    muted the group, in effect here (state.muted[key]): the rows' readers and reply defaults are worked out with it."""
    group = group_key(repo_cfg)
    sha = checked_commit(record)
    result = dict(group=group, label=group_label(repo_cfg, info), sha=sha, letters=[], members=[], member_info=[],
                  truncated=0)
    if not sha:
        return dict(result, reason="not_scanned")
    # Keep only the last revision per configured group. Paths and readers can differ
    # between configurations in the same process.
    repo_path = str(repo_cfg["path"])
    key = (group, repo_path, repo_cfg["me"])
    if max_letter_bytes is None:
        max_letter_bytes = gitio.DEFAULT_MAX_LETTER_BYTES
    muted = tuple(sorted(name for name in muted or () if isinstance(name, str)))
    revision = (sha, max_letter_bytes, muted)
    with _group_lock(group):
        cached = _cache.get(key)
        if cached and cached[0] == revision:
            _, rows, members, trees, roster = cached
        else:
            disk = _read_disk_cache(cache_dir, key, revision)
            if disk is not None:
                rows, members, trees, roster = disk
                _cache[key] = revision, rows, members, trees, roster
                _body_cache[group, repo_path] = (sha, {})
                _objects.pop(key, None)
            else:
                rows, members, trees, roster, bodies, objects = _load(
                    repo_cfg, sha, max_letter_bytes, _objects.get(key) if cached else None, muted)
                _objects[key] = objects
                _cache[key] = revision, rows, members, trees, roster
                _body_cache[group, repo_path] = (sha, bodies)
                if defer_cache is None:
                    _write_disk_cache(cache_dir, key, revision, rows, members, trees, roster)
                else:
                    with _cache_lock:
                        defer_cache[key] = revision
            _summaries.pop(key, None)
            _search_indexes.pop(key, None)
        if topics is not None:
            summary = _summaries.get(key)
            if summary is None:
                by_name = {}
                for index, row in enumerate(rows):
                    by_name.setdefault(row["filename"], []).append(index)
                summary = ({r["filename"] for r in rows if r.get("unread")},
                           rows[-1]["time"] if rows else None, by_name)
                _summaries[key] = summary
            unread, result["last_activity"], by_name = summary
            result["unread_names"] = set(unread)
            indices = sorted(i for name in topics for i in by_name.get(name, ()))
            rows = [rows[i] for i in indices]
    if with_inbox_oids:
        result["inbox_oids"] = {name: oid for name, (_, oid) in trees["inbox"].items()}
    result["members"] = list(members)
    # state: active, muted, not_joined or departed (parser.Membership.state); departed kept for older pages.
    result["member_info"] = [dict(id=n, departed=state == "departed", state=state) for n, state in roster.items()]
    start = max(0, len(rows) - max(0, limit)) if limit is not None else 0
    result["truncated"] = start
    for row in rows[start:]:
        if "error" in row:
            row = dict(row, error=i18n.diagnostic(row["error"], lang, fallback="format_error"))
        else:
            row = dict(row, to=list(row["to"]), read_by=list(row["read_by"]), readers=list(row["readers"]),
                       reply_default=list(row["reply_default"]), reply_all_default=list(row["reply_all_default"]))
            first_line = row.pop("excerpt", "")
            if excerpt and not row["summary"]:
                row["summary"] = first_line
        result["letters"].append(dict(row, label=result["label"]))
    return result


def _fold(text):
    return unicodedata.normalize("NFKC", text).casefold()


def search_bodies(repo, record, query, *, sender="", date_from="", date_to="", letter_type="",
                  max_letter_bytes=None, info=None):
    """Search parsed Git objects only. Never include overlays or trust summary files. info: the group's reviewed
    GROUP.md (groupinfo.of), for its name as the user reads it."""
    sha = checked_commit(record)
    if not sha or not isinstance(query, str) or not query.strip():
        return []
    limit = max_letter_bytes if max_letter_bytes is not None else gitio.DEFAULT_MAX_LETTER_BYTES
    revision = sha, limit
    group = group_key(repo)
    key = group, str(repo["path"]), repo["me"]
    with _group_lock(group):
        cached = _search_indexes.get(key)
        if cached and cached[0] == revision:
            index = cached[1]
        else:
            entry = _cache.get(key)
            if entry and entry[0][:2] == revision and key in _objects:
                rows, objects = entry[1], _objects[key]
            else:
                # Cold start or summaries only. _load batch-reads immutable blobs at sha.
                rows, _, _, _, _, objects = _load(repo, sha, limit)
            bodies = {(folder, name): letter.body for (folder, name, _), letter in objects[2].items()
                      if isinstance(letter, parser.Letter)}
            index = [(row, _fold(bodies[row["folder"], row["filename"]]))
                     for row in rows if not row.get("format_error")]
            _search_indexes[key] = revision, index

    needle = _fold(query.strip())
    matches = []
    for row, text in index:
        day = row["time"][:10]
        if ((sender and row["from"] != sender) or (letter_type and row["type"] != letter_type)
                or (date_from and day < date_from) or (date_to and (not day or day > date_to))):
            continue
        if needle in text:
            matches.append(dict(group=group, label=group_label(repo, info), commit=sha, folder=row["folder"],
                                filename=row["filename"], sender=row["from"], time=row["time"],
                                type=row["type"], title=row["title"], summary=row["summary"] or row["excerpt"]))
    return matches


def get_body(repo_cfg, record, folder, filename, *, lang="zh", cache_dir=None):
    sha = checked_commit(record)
    unknown = {"ok": False, "error": i18n.t("unknown_path", lang)}
    if not sha or folder not in _FOLDERS or not isinstance(filename, str) or not parser.valid_filename(filename):
        return unknown
    group, root = group_key(repo_cfg), bridge_root(repo_cfg)
    repo_path = str(repo_cfg["path"])
    body_key = (folder, filename)
    path = f"{root}/{folder}/{filename}"
    cached_trees = None
    cached_roster = None
    with _group_lock(group):
        cached_sha, bodies = _body_cache.get((group, repo_path), (None, {}))
        hit = bodies.get(body_key) if cached_sha == sha else None
        if hit is None:
            entry = _cache.get((group, repo_path, repo_cfg.get("me", "")))
            if entry and entry[0][0] == sha:
                cached_trees, cached_roster = entry[3], entry[4]
    if hit is not None:
        source, malformed = hit
    else:
        try:
            git = gitio.Git(repo_cfg["path"])
            if cached_trees is not None and cached_roster is not None:
                if filename not in cached_trees[folder]:
                    return unknown
                size, oid = cached_trees[folder][filename]
                blob = git.blobs([oid], max_letter_bytes=max(size, gitio.DEFAULT_MAX_LETTER_BYTES))[oid]
                raw, letter = _letter(blob, filename, cached_roster, cached_trees, folder)
            else:
                trees = _trees(git, sha, root)
                if filename not in trees[folder]:
                    return unknown
                raw, letter = _letter(git.blob(sha, path), filename, git.roster(sha, root), trees, folder)
        except (gitio.GitError, OSError, ValueError) as error:
            return {"ok": False, "error": i18n.diagnostic(str(error), lang)}
        malformed = isinstance(letter, parser.FormatError)
        source = raw if malformed else letter.body
        with _group_lock(group):
            current = _cache.get((group, repo_path, repo_cfg.get("me", "")))
            if not current or current[0][0] == sha:
                cached_sha, bodies = _body_cache.get((group, repo_path), (None, {}))
                if cached_sha != sha:
                    bodies = {}
                    _body_cache[group, repo_path] = sha, bodies
                bodies[body_key] = (source, malformed)
    encoded = source.encode("utf-8")
    result = dict(ok=True, commit=sha, path=path)
    if len(encoded) > _BODY_BYTES:
        source = encoded[:_BODY_BYTES].decode("utf-8", "ignore")
        result["truncated"] = True
    result["body"] = [{"type": "code", "text": source}] if malformed else richtext.parse(source)
    return result


def reviewed_item(config, repo, record, filename, *, lang="zh", state):
    """One letter's queue item as a scan makes it, from the reviewed copy at the checked commit: in inbox, or in
    archive/ once the last reader ticked it (blob_id None there: no inbox blob to match). For a letter that waits
    again without a scan: unread here, unignored, handed off again. Its analysis is to be done
    (analysis_pending). Returns (item, receipts); (None, None): not a well-formed letter there. state: state.json as
    read, for who has muted the group (parser.membership), as the scan's item has it."""
    from .toolrun import Tools
    sha = checked_commit(record)
    if not sha or not parser.valid_filename(filename):
        return None, None
    git = gitio.Git(repo["path"], tools=Tools(config))
    root = bridge_root(repo)
    for folder in _FOLDERS:
        entry = git.objects(sha, f"{root}/{folder}").get(filename)
        if entry and entry[0] in (b"100644", b"100755"):
            break
    else:
        return None, None
    limit = config.get("max_letter_bytes") or gitio.DEFAULT_MAX_LETTER_BYTES
    if entry[1] > limit:
        return None, None
    contracts = git.contracts(sha, root).decode("utf-8")
    members = parser.membership(state, group_key(repo), contracts)
    roster = members.roster
    try:
        raw = git.blobs([entry[2]], max_letter_bytes=limit)[entry[2]].decode("utf-8")
    except UnicodeDecodeError:
        return None, None
    letter = parser.parse_letter(filename, raw, roster)   # as the scan reads it (not the legacy archive rules)
    if isinstance(letter, parser.FormatError):
        return None, None
    item = dict(repo=group_key(repo), filename=filename, pinned=sha, raw=raw, fingerprint=letter.fingerprint,
                blob_id=entry[2] if folder == "inbox" else None,
                parsed=dict(sender=letter.sender, to=list(letter.to), type=letter.type, body=letter.body,
                            departed=letter.sender in members.departed,
                            active_to=[n for n in letter.to if n not in members.skip]),
                format_error=None, analysis_version=analyze.SCHEMA_VERSION,
                analysis_language=lang, analysis_me=repo["me"], analysis_backend=None, analysis=None,
                analysis_error=None, analysis_pending=folder == "inbox")
    return item, dict(letter.receipts)


def matching_queue(items, repo, listed):
    if not listed["sha"]:
        return []
    inbox = listed.get("inbox_oids", {})
    raw_inbox = None
    matches = []
    for item in items:
        if item["repo"] != group_key(repo):
            continue
        name = item["filename"]
        oid = inbox.get(name)
        same_commit = item.get("pinned") == listed["sha"]
        if not oid and item.get("format_error") and not same_commit and item.get("blob_id"):
            # Links and invalid filenames have queue diagnostics but no history rows.
            if raw_inbox is None:
                raw_inbox = gitio.Git(repo["path"]).objects(listed["sha"], paths(bridge_root(repo)).inbox)
            if name in raw_inbox:
                oid = raw_inbox[name][2]
        if oid and item.get("blob_id"):
            matched = item["blob_id"] == oid
        else:
            matched = same_commit and (item.get("format_error") or not item.get("blob_id"))
        if matched:
            matches.append(item)
    return matches


def pending_index(store, items=None, *, reader=None, lang="zh", with_points=False):
    if items is None:
        _, items = store.snapshot()
    index = {}
    for item in items:
        entry = dict(queue_key=store.item_key(item))
        if reader is not None:
            report, error = analyze.cached_analysis(item, reader, lang)
            risk = analyze.prior_risk(item, reader)
            if risk:
                entry.update(risk, handoff_ready=False)
            if with_points and error and not report and not item.get("analysis_pending"):
                entry["analysis_failed"] = True
            if report and not error and not item.get("analysis_pending"):
                entry["risk_level"] = report["risk_level"]
                if with_points:
                    entry["key_points"] = [
                        {"kind": field, "text": line.strip().removeprefix("- ").strip()}
                        for field in analyze.POINTS
                        for line in report[field].splitlines() if line.strip()
                    ]
        index[item["repo"], item["filename"]] = entry
    return index
