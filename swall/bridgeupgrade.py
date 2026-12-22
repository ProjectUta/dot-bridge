"""从已审快照识别模板。自动和确认发布共用一次性、带租约的推送。"""
import subprocess

from . import bridgeadmin, bridgemerge, bridgeroot, bridgetemplate as template, changes, groupadmin as admin
from . import history, i18n, notices, send
from .bridgetemplate import MINOR_FILES, UPGRADE_FILES
from .gitio import Git, checked_sha
from .groups import group_key, group_label, require_writable
from .state import write_json


def version(row):
    return f"{row['major']}.{row['minor']}"


def _files(git, entries):
    ids = {name: oid for name, (mode, size, oid) in entries.items()
           if name in UPGRADE_FILES and mode in (b"100644", b"100755") and size <= changes.MAX_BYTES}
    blobs = git.blobs(ids.values(), max_letter_bytes=changes.MAX_BYTES)
    return {name: blobs[oid] for name, oid in ids.items()}


def classify(git, approved):
    entries = git.objects(approved, ".bridge")
    return _classify(admin.protocol_major(git, entries), _files(git, entries))


def _classify(major, files):
    known = template.identify(major, files)
    latest = template.PUBLISHED[-1]
    if major is None:
        kind = "invalid"
    elif major > latest["major"]:
        kind = "newer-major"
    elif major < latest["major"]:
        kind = "older-major"
    elif not known:
        kind = "customized"
    elif known["minor"] == latest["minor"]:
        kind = "up-to-date"
    else:
        kind = "clean-known"
    return dict(classification=kind, major=major, minor=known and known["minor"],
                customized=known is None, target_version=version(latest),
                supported=major in admin.SUPPORTED_VERSIONS)


def repo_baseline(record):
    if record.get("pending_warnings") == [] and not record.get("scan_incomplete"):
        return history.checked_commit(record)
    return history.checked_commit({"checked_sha": record.get("protocol_base")})


def _baseline(repo, store):
    if repo.get("scope") == "bridge":
        return bridgeadmin._reviewed_base(repo, store)
    approved = repo_baseline(store.read()["repos"].get(group_key(repo), {}))
    if not approved:
        raise ValueError("请先确认群组的已审基准")
    return approved


def _has_push(config, repo, runner, store=None):
    if not repo.get("github"):
        return False
    key = group_key(repo)
    canonical, info, _, _ = admin._lookup(config, key, runner, store=store)
    if canonical.casefold() != key.casefold():
        raise ValueError("目标群组不符")
    return info["permissions"].get("push") is True


def status(path, store, key, *, gh_runner=None, lang=None):
    config = admin._read_config(path)
    repo = admin._find(config, key)
    if not repo:
        raise ValueError("群组未添加")
    key = group_key(repo)
    approved = _baseline(repo, store)
    git = Git(admin._configured(repo["path"]))
    entries = git.objects(approved, ".bridge")
    source = _files(git, entries)
    row = _classify(admin.protocol_major(git, entries), source)
    record = store.read()["repos"][key]
    readonly = bool(repo.get("readonly") or record.get("protocol_readonly")
                    or record.get("scan_inputs", {}).get("readonly") or not row["supported"])
    available = row["supported"] and row["classification"] in ("older-major", "customized")
    if available and row["classification"] == "customized":
        # 只保留本群改动时不提示。未选的冲突默认保留本群原文，但仍需用户选择。
        report, parts = _merge(git, approved, source, entries, template.upgrade_template())
        available = (bool(report["counts"]["conflict"])
                     or bridgemerge.render(report, parts, {}, require_all=False) != source)
    push = _has_push(config, repo, gh_runner, store)
    can = available and push and not readonly
    reason, code = "", ""
    if not row["supported"] or record.get("protocol_readonly"):
        reason, code = "该群协议版本不受支持，请更新 Dot Bridge", "unsupported"
    elif available and not can:
        reason, code = "需要有写权限的成员升级", "no_push"
    return dict(ok=True, key=key, **row, available=available, has_push=push,
                readonly=readonly, can_upgrade=can, reason=admin.shown(reason, lang), reason_code=code)


def received(git, old, pin):
    """检查整个区间，含桥外和中途又撤销的改动。每个写入都必须落在已发布模板上。"""
    if not git.is_ancestor(old, pin) or git.merge_parents(old, pin):
        return None
    commits = set()
    for sha, path, modes, *_ in git.changes_since(old, pin):
        if (not sha or path not in template.MINOR_PATHS
                or modes not in ((b"100644", b"100644"), (b"000000", b"100644"))):
            return None
        commits.add(sha)
    if not commits:
        return None
    for sha in [*commits.difference({pin}), pin]:
        entries = git.objects(sha, ".bridge")
        major = admin.protocol_major(git, entries)
        if (major not in admin.SUPPORTED_VERSIONS
                or any(entries.get(n, (None,))[0] != b"100644" for n in MINOR_FILES)):
            return None
        row = template.identify(major, _files(git, entries))
        if not row:
            return None
    return version(row)


def _original(git, approved, source, entries):
    known = template.identify(admin.protocol_major(git, entries), source)
    if known:
        return source, approved, known
    # 仅沿已审主线找模板，忽略跟踪分支、工作区及未合入主线的侧分支。
    revisions = git.text("rev-list", "--first-parent", approved, "--", *sorted(template.UPGRADE_PATHS))
    for sha in revisions.splitlines():
        if sha == approved:
            continue
        past = git.objects(sha, ".bridge")
        files = _files(git, past)
        known = template.identify(admin.protocol_major(git, past), files)
        if known:
            return files, sha, known
    return None, None, None


def _merge(git, approved, source, entries, target):
    original, sha, known = _original(git, approved, source, entries)
    mode = "standard" if sha == approved else "three-way" if known else "overwrite"
    return bridgemerge.plan(original, source, target, mode, sha, version(known) if known else None)


def receiver_merge(git, approved, pin, lang="zh"):
    entries = git.objects(approved, ".bridge")
    source = _files(git, entries)
    if template.identify(admin.protocol_major(git, entries), source):
        return None
    after = git.objects(pin, ".bridge")
    incoming = _files(git, after)
    target = template.upgrade_template()
    if (incoming.get("VERSION") != target["VERSION"] or not all(n in incoming for n in MINOR_FILES)
            or any(n in entries and n not in source for n in UPGRADE_FILES)):
        return None
    report, parts = _merge(git, approved, source, entries, target)
    if report["mode"] == "three-way" and bridgemerge.match_received(report, parts, incoming):
        bridgemerge.prepare_analysis(report, lang)
        return report
    return None


def _plan(git, approved, tip, auto, options, choices, confirming):
    before = git.objects(approved, ".bridge")
    remote = git.objects(tip, ".bridge")
    if (not git.is_ancestor(approved, tip)
            or any(before.get(n) != remote.get(n) for n in UPGRADE_FILES)):
        raise ValueError("远端协议文件或历史已变化，请审核后重新预览")
    source = _files(git, before)
    if any(n in before and n not in source for n in UPGRADE_FILES):
        raise ValueError("协议文件不是普通文件或超过预览上限")
    target = template.upgrade_template()
    report = digest = None
    if not auto:
        report, parts = _merge(git, approved, source, before, target)
        # 绑定预览时已选择的答案、完整备选原文和目标。
        selected = options["choices"]
        if not isinstance(choices, dict) or any(k in selected and selected[k] != v for k, v in choices.items()):
            raise ValueError("冲突选择已变化，请重新预览")
        preview = bridgemerge.render(report, parts, selected, require_all=False)
        digest = bridgeadmin._hash([options, report, {k: v.decode() for k, v in preview.items()}])
        target = bridgemerge.render(report, parts, {**selected, **choices}, require_all=confirming)
    edits, diffs = {}, {}
    for name in MINOR_FILES if auto else UPGRADE_FILES:
        path = ".bridge/" + name
        data = target[name]
        if source.get(name) != data:
            mode = before[name][0] if name in before else b"000000"
            edits[path] = (mode, mode if name in before else b"100644", data)
        if not auto:
            diffs[path] = bridgemerge.diff(source.get(name, b"").decode(), data.decode(),
                                           "a/" + path if name in before else "/dev/null", "b/" + path)
    return edits, diffs, report, digest, target


def _published(store, repo, base, sha, target, auto):
    key = group_key(repo)
    with store.edit() as state:
        record = state["repos"][key]
        # 只有直接接在已审基准之后才能同步前移；否则下次扫描仍须审核中间的提交。
        record["own_upgrade"] = sha
        if (record.get("last_sha") == checked_sha(record) == base and not record.get("scan_incomplete")
                and (repo.get("scope") != "bridge" or record.get("approved_sha") == base)
                and record.get("pending_warnings") == []):
            try:
                admin.update_copy(store, key, repo, sha)
            except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
                # 远端已成功。保留提交标记，下一次扫描重试检出，不能提前推进已审位置。
                pass
            else:
                record.pop("own_upgrade")
                record.update(last_sha=sha, checked_sha=sha)
                if repo.get("scope") == "bridge":
                    record["approved_sha"] = sha
        if auto:
            params = dict(group=group_label(repo), version=target)
            notices.add(store, state, repo, "update", i18n.t("grp_notice_protocol_updated", "zh", **params),
                        text_key="grp_notice_protocol_updated", params=params)


def upgrade(path, store, key, *, preview_hash=None, choices=None, gh_runner=None, _auto=False, lang=None):
    previewing = not _auto and preview_hash is None
    if previewing:
        # 预览时在群锁外查询权限，确认发布时仍在锁内复核。
        initial = admin._read_config(path)
        checked = admin._find(initial, key)
        if not checked:
            raise ValueError("群组未添加")
        if not _has_push(initial, checked, gh_runner, store):
            raise ValueError("需要有写权限的成员升级")
    with bridgeadmin._write_target(path, store, key) as (config, repo, git):
        if previewing and checked != repo:
            raise ValueError("群组配置已变化，请重新预览")
        key = group_key(repo)
        approved = _baseline(repo, store)
        row = classify(git, approved)
        eligible = ("clean-known",) if _auto else ("older-major", "customized")
        latest = template.PUBLISHED[-1]
        if (not row["supported"] or row["classification"] not in eligible
                or _auto and row["minor"] >= latest["minor"]):
            raise ValueError("该群没有可用的协议升级")
        if not previewing and not _has_push(config, repo, gh_runner, store):
            raise ValueError("需要有写权限的成员升级")
        receipt = bridgeadmin._receipt(store, "upgrade", key)
        saved = bridgeadmin._load(receipt, preview_hash) if preview_hash is not None else None
        branch = repo["branch"]
        tip = bridgeadmin._preview_tip(git, branch)
        if saved and tip != saved["base"]:
            raise ValueError("预览后远端已变化，请重新预览")
        send.check_delivery_target(git, repo, tip)
        target = version(latest)
        choices = {} if choices is None else choices
        options = dict(key=key, branch=branch, base=tip, approved=approved, me=repo["me"],
                       version=target, notes=latest["notes"], customized=row["customized"],
                       choices=saved["choices"] if saved else choices)
        edits, diffs, report, digest, files = _plan(git, approved, tip, _auto, options, choices, saved is not None)
        allowed = template.MINOR_PATHS if _auto else template.UPGRADE_PATHS
        if not edits.keys() <= allowed:
            raise ValueError("升级提交只能修改指定协议文件")
        if not _auto:
            if saved is None:
                write_json(receipt, dict(options=options, preview_hash=digest))
                warning = (i18n.t("grp_overwrite_warning", lang or "zh")
                           if report["mode"] == "overwrite" else "")
                ready = all(i["choice"] for i in report["groups"]["conflict"])
                # The hash binds the Chinese report and notes; only the returned copy is in the window's language.
                display = dict(notes=admin.shown(options["notes"], lang),
                               merge=report if lang is None else bridgemerge.localized(report, lang))
                return dict(ok=True, **dict(options, **display), diffs=diffs, overwrite_warning=warning,
                            merged_files={".bridge/" + n: raw.decode() for n, raw in files.items()},
                            can_confirm=ready and bool(edits), preview_hash=digest)
            if digest != preview_hash:
                raise ValueError("预览哈希不符，请重新预览")
        if not edits:
            raise ValueError("合并结果与本群协议相同，无需提交")
        candidate = send._build(git, tip, edits.copy(), f"更新群聊协议到 {target}", store.data)  # i18n: letter
        send._verify(git, tip, candidate, edits)
        # A new template file can also collide with a name already present at the reviewed base.
        record = store.read()["repos"][key]
        alarms = bridgeroot.tree_alarms(git, candidate)
        if alarms and (record.get("pending_warnings") or bridgeroot.new_alarms(git, record, candidate, alarms)):
            raise ValueError("远端协议文件或历史已变化，请审核后重新预览")
        require_writable(repo, store)
        if _baseline(repo, store) != approved:
            raise ValueError("已审基准变化，请重新预览")
        if not send.push_candidate(git, branch, tip, candidate):
            raise RuntimeError("推送失败，远端可能已变化，请重新预览")
        _published(store, repo, tip, candidate, target, _auto)
        return dict(ok=True, key=key, version=target, sha=candidate)


def auto_upgrade(path, store, repo, runner):
    if not template.PUBLISHED[-1]["minor"] or repo.get("readonly") or not repo.get("github"):
        return
    try:
        upgrade(path, store, group_key(repo), gh_runner=runner, _auto=True)
    except Exception:
        # 包括租约冲突、断网、权限变化和锁忙；下一次扫描从已审基准重新判断。
        return
