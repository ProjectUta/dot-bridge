"""卸载前通知群里：退出群聊，或只卸载安全墙、留在群里。

确定性程序，不调用 AI。与回复、标已读共用临时索引造提交、核对、绑定父提交推送和 @ 提醒。
--leave：名单里本人平台改为“已退出（日期）”，勾掉本人名下所有未读（全员已读的一并归档），
         并给其余在群里的成员（不含已退出、还没入群的）发一封固定格式的通知信。
--stay： 只发通知信。
"""
from datetime import datetime, timedelta
from contextlib import nullcontext
import json
import os
import re
import subprocess

from . import i18n
from .groups import delivery_guard, group_key, require_writable
from .gitio import Git, GitError
from .parser import (DEPARTED, FormatError, last_to_read, parse_absent, parse_departed, parse_letter, parse_roster,
                     roster_table, valid_filename)
from .send import ARCHIVE, INBOX, _build, _digest, _marked, _post, _verify
from .state import FileLock

CONTRACTS = ".bridge/contracts.md"
MAX_NOTE_CHARS = 2000
ATTEMPTS = 4
RETRY_WINDOW = timedelta(days=1)  # 卸载中途失败后重跑的期限
WORDS = {"leave": "退出群聊", "stay": "卸载了安全墙"}  # i18n: letter
SENT_NAME = re.compile(r"(\d{8}-\d{4})-(.+?)(退出群聊|卸载了安全墙)(?:-\d+)?\.md")  # i18n: letter


def check_identity(repo, environ=None):
    """config 里的 me 必须和本会话、本群工作目录设置里的 BRIDGE_ME 一致，免得用别人的身份退出或通知。
    设置文件就是 Dot Bridge 写 BRIDGE_ME 的那一份（hooks.settings_path）。"""
    from .hooks import settings_path
    environ = os.environ if environ is None else environ
    me = repo["me"]
    seen = []
    if environ.get("BRIDGE_ME"):
        seen.append(("环境变量 BRIDGE_ME", environ["BRIDGE_ME"]))
    path = settings_path(repo)
    try:
        settings = None if path is None else json.loads(path.read_bytes().decode("utf-8-sig"))
    except (OSError, ValueError):
        settings = None  # 没有或读不出：只核环境变量，设置文件的问题留给卸载脚本的设置清理去报
    env = settings.get("env") if isinstance(settings, dict) else None
    if isinstance(env, dict) and isinstance(env.get("BRIDGE_ME"), str) and env["BRIDGE_ME"]:
        seen.append((f"{path.name} 的 BRIDGE_ME", env["BRIDGE_ME"]))
    for where, value in seen:
        if value.strip().casefold() != me.casefold():
            raise ValueError(f"身份不一致：config.json 的 me 是 {me}，{where} 是 {value.strip()}。"
                             "请先核对是谁在卸载，改正后再重试；什么都没有改动")


def find_sent(config, git, base, me, kind, now):
    """在 base 里找本人近期发过的同类通知信（推送成功、本地记录没写上时重跑用）。

    返回 (文件名, 送出它的提交, 收件人) 或 None。只认 RETRY_WINDOW 内、文件名与信头都对得上的信。"""
    word = WORDS[kind]
    roster = parse_roster(git.contracts(base).decode("utf-8"))
    for folder in (INBOX, ARCHIVE):
        for name, (mode, size, _) in sorted(git.objects(base, folder).items(), reverse=True):
            match = SENT_NAME.fullmatch(name)
            if (not match or match.group(2) != me or match.group(3) != word
                    or mode not in (b"100644", b"100755") or size > config["max_letter_bytes"]):
                continue
            try:
                when = datetime.strptime(match.group(1), "%Y%m%d-%H%M")
            except ValueError:
                continue
            if not timedelta(minutes=-5) <= now - when < RETRY_WINDOW:
                continue
            try:
                letter = parse_letter(name, git.blob(base, f"{folder}/{name}").decode("utf-8"), roster)
            except UnicodeDecodeError:
                continue
            if isinstance(letter, FormatError) or letter.sender != me:
                continue
            sha = git.text("log", "-1", "--format=%H", "--diff-filter=A", base, "--", f"{INBOX}/{name}")
            if sha:
                return name, sha, list(letter.to)
    return None


def _check_note(note):
    if note is None:
        return ""
    if not isinstance(note, str) or len(note) > MAX_NOTE_CHARS:
        raise ValueError(f"附言最多 {MAX_NOTE_CHARS} 字符")  # i18n: cli
    note = note.replace("\r\n", "\n").strip()
    if note.startswith("---") or any(line.rstrip() == "## 已读确认" for line in note.split("\n")):  # i18n: letter
        raise ValueError("附言不能以 --- 开头，也不能包含单独一行的已读确认标题")  # i18n: cli
    return note


def mark_departed(raw, me, date):
    """只改名单表格里本人那一行的平台一格，其余字节不动；改后重新解析核对。"""
    text = raw.decode("utf-8")
    before = parse_roster(text)
    rows = text.split("\n")
    # 只在“成员名单”一节里找（章节界定同 parser.roster_table），别处同名的表格行不算。
    heads = [i for i, row in enumerate(rows)
             if re.fullmatch(r"##\s+成员名单(?:\s*[（(].*?[)）])?\s*", row.rstrip("\r").removeprefix("\ufeff"))]  # i18n: letter
    if len(heads) != 1:
        raise ValueError("contracts.md 需要唯一的“成员名单”章节")
    end = next((i for i in range(heads[0] + 1, len(rows)) if re.match(r"^#{1,2}\s", rows[i])), len(rows))
    pattern = re.compile(r"^(\s*\|\s*" + re.escape(me) + r"\s*\|)([^|]*)(\|.*)$")
    hits = [i for i in range(heads[0] + 1, end) if pattern.match(rows[i].rstrip("\r"))]
    if len(hits) != 1:
        raise ValueError("在 contracts.md 里找不到唯一的本人名单行")
    index = hits[0]
    ending = "\r" if rows[index].endswith("\r") else ""
    head, _, tail = pattern.match(rows[index].rstrip("\r")).groups()
    rows[index] = f"{head} {DEPARTED}（{date}） {tail}{ending}"  # i18n: letter
    result = "\n".join(rows)
    if parse_roster(result) != before or parse_departed(result) != parse_departed(text) | {me}:
        raise ValueError("修改名单后核对失败，已取消")
    return result.encode("utf-8")


def _short_notice(me, date, ticked, lang):
    notice = f"{me} 于 {date} 退出群聊。"  # i18n: letter
    if ticked:
        notice += "\n" + i18n.t("grp_bye_unread", lang, me=me)
    return notice


def _letter_text(me, recipients, kind, ticked, archived, skipped, note, date, already=False, short=False, lang="zh"):
    if short:
        lines = [_short_notice(me, date, ticked, lang)]
    elif kind == "leave" and already:
        # 已退出后重跑：只补勾退出后才到的信（多半是旧版安全墙按旧名单发的）。
        lines = [
            "## 一句话摘要",  # i18n: letter
            f"{me} 已经退出群聊。退出后又有 {len(ticked)} 封信发给了 {me}，退出脚本补勾了已读（**并未阅读和处理**）。",  # i18n: letter
            "",
            "## 我做了什么",  # i18n: letter
            f"- {me} 在名单里已是“{DEPARTED}”，这次没有改名单。",  # i18n: letter
            f"- 补勾了下面这些信里 {me} 的回执（**并未阅读和处理**）："  # i18n: letter
            + ("其中全员已读的已一并归档。" if archived else ""),  # i18n: letter
        ]
        lines += [f"  - `{name}`" for name in ticked]
        if skipped:
            lines.append("- 下面这些信格式不合格或超过大小上限，脚本无法勾选，需要发件人处理：")  # i18n: letter
            lines += [f"  - `{name}`" for name in skipped]
        lines += [
            "",
            "## 影响到你的地方",  # i18n: letter
            f"- 上面这些信 {me} 不会处理；需要的话请改发给别人。",  # i18n: letter
            f"- 请不要再把 {me} 列为收件人（新版安全墙会自动去掉）。",  # i18n: letter
            "",
            "## 需要你做的",  # i18n: letter
            "无。",  # i18n: letter
        ]
    elif kind == "leave":
        lines = [
            "## 一句话摘要",  # i18n: letter
            f"{me} 退出了群聊，并卸载了本机安全墙。以后请不要再把 {me} 列为收件人。",  # i18n: letter
            "",
            "## 我做了什么",  # i18n: letter
            f"- 在 `contracts.md` 成员名单里把 {me} 的平台改为“{DEPARTED}（{date}）”。名字仍留在名单里，发给过 {me} 的旧信照常有效。",  # i18n: letter
        ]
        if ticked:
            lines.append(f"- 退出前 {me} 名下还有 {len(ticked)} 封未读，已由退出脚本统一勾选已读（**并未阅读和处理**）："  # i18n: letter
                         + ("其中全员已读的已一并归档。" if archived else ""))  # i18n: letter
            lines += [f"  - `{name}`" for name in ticked]
        else:
            lines.append(f"- {me} 名下没有未读的信。")  # i18n: letter
        if skipped:
            lines.append("- 下面这些信格式不合格或超过大小上限，脚本无法勾选，需要发件人处理：")  # i18n: letter
            lines += [f"  - `{name}`" for name in skipped]
        lines += [
            "- 卸载了本机安全墙。",  # i18n: letter
            "",
            "## 影响到你的地方",  # i18n: letter
            f"- 新信的默认收件人不再包括 {me}；回复和回复全部也请去掉 {me}（新版安全墙会自动去掉）。",  # i18n: letter
            f"- {me} 以前发出的信照常处理，回复时不用再发给 {me}。",  # i18n: letter
            "",
            "## 需要你做的",  # i18n: letter
            "无。",  # i18n: letter
        ]
    else:
        lines = [
            "## 一句话摘要",  # i18n: letter
            f"{me} 卸载了本机安全墙，但仍在群里。",  # i18n: letter
            "",
            "## 我做了什么",  # i18n: letter
            "- 卸载了本机安全墙。",  # i18n: letter
            "",
            "## 影响到你的地方",  # i18n: letter
            f"- 发给 {me} 的信照常发。",  # i18n: letter
            "",
            "## 需要你做的",  # i18n: letter
            "无。",  # i18n: letter
        ]
    if not short:
        lines += ["", "## 问题", "无"]  # i18n: letter
        if note:
            lines += ["", f"## {me} 的附言", note]  # i18n: letter
    header = (f"---\nfrom: {me}\nto: {', '.join(recipients)}\nmention: 是\ntype: 交接\nreply_to: \n---\n")  # i18n: letter
    return (header + "\n".join(lines) + "\n\n## 已读确认\n"  # i18n: letter
            + "".join(f"- [ ] {name}\n" for name in recipients))


def _filename(me, kind, now, taken):
    base = f"{now:%Y%m%d-%H%M}-{me}{'退出群聊' if kind == 'leave' else '卸载了安全墙'}"  # i18n: letter
    name, suffix = f"{base}.md", 2
    while name in taken:
        name, suffix = f"{base}-{suffix}.md", suffix + 1
    return name


def plan(config, repo, git, base, kind, note="", now=None, *, short=False, keep=(), lang="zh"):
    """按 base 计算本次提交的改动。返回 (changes, letter_name, recipients, summary) 或 None（无事可做）。
    keep: letters the preview listed that are not to be ticked (summary kept); they stay unread. A name that is not
    one of those raises ValueError (ui_code keep_unmatched)."""
    me, now = repo["me"], now or datetime.now()
    date = f"{now:%Y-%m-%d}"
    contracts = git.contracts(base)
    text = contracts.decode("utf-8")
    roster, departed = parse_roster(text), parse_departed(text)
    if me not in roster:
        raise ValueError(f"{me} 不在成员名单里")  # i18n: cli
    changes, ticked, archived, skipped, kept = {}, [], [], [], []
    already = me in departed
    if short and already:
        return None
    absent = parse_absent(text)
    if kind == "stay" and already:
        raise ValueError(f"{me} 已是“{DEPARTED}”，不能再以成员身份通知")  # i18n: cli
    if kind == "leave":
        if not already:
            mode = git.objects(base, ".bridge")["contracts.md"][0]
            changes[CONTRACTS] = (mode, mode, mark_departed(contracts, me, date))
        inbox = git.objects(base, INBOX)
        archive_names = git.objects(base, ARCHIVE).keys()
        for name, (mode, size, _) in sorted(inbox.items()):
            if not name.endswith(".md"):
                continue
            if mode not in (b"100644", b"100755") or not valid_filename(name):
                continue
            if size > config["max_letter_bytes"]:
                skipped.append(name)
                continue
            raw = git.blob(base, f"{INBOX}/{name}")
            try:
                letter = parse_letter(name, raw.decode("utf-8"), roster)
            except UnicodeDecodeError:
                letter = FormatError("无效的 UTF-8")  # i18n: cli
            if isinstance(letter, FormatError):
                if re.search(rb"(?<![A-Za-z0-9_-])" + re.escape(me.encode()) + rb"(?![A-Za-z0-9_-])", raw):
                    skipped.append(name)
                continue
            if letter.receipts.get(me) is not False:
                continue
            if name in keep:
                kept.append(name)
                continue
            marked = _marked(raw, letter, me)
            src = f"{INBOX}/{name}"
            ticked.append(name)
            if last_to_read(letter.receipts, me, absent) and name not in archive_names:
                changes[src] = (mode, b"000000", None)
                changes[f"{ARCHIVE}/{name}"] = (b"000000", mode, marked)
                archived.append(name)
            else:
                changes[src] = (mode, mode, marked)
    unmatched = sorted(set(keep).difference(kept))
    if unmatched:
        # A name mistyped would leave nothing out, and the letter it meant would be ticked: refused, dry run too.
        raise i18n.coded(ValueError("--keep 没对上要勾选的信：" + ", ".join(unmatched)), "keep_unmatched")  # i18n: cli
    recipients = [n for n in roster_table(text) if n != me and n not in absent]
    if kind == "leave" and already and not ticked:
        return None
    letter_name = None
    if recipients:
        taken = git.objects(base, INBOX).keys() | git.objects(base, ARCHIVE).keys()
        letter_name = _filename(me, kind, now, taken)
        body = _letter_text(me, recipients, kind, ticked, archived, skipped, note, date, already, short, lang)
        check = parse_letter(letter_name, body, roster)
        if isinstance(check, FormatError):
            raise ValueError(f"通知信格式自检失败：{check.reason}")  # i18n: cli
        data = body.encode("utf-8")
        if len(data) > config["max_letter_bytes"]:
            raise ValueError("通知信超过信件大小上限")  # i18n: cli
        changes[f"{INBOX}/{letter_name}"] = (b"000000", b"100644", data)
    if not changes:
        return None
    summary = dict(ticked=ticked, archived=archived, skipped=skipped, kept=kept, departed=kind == "leave" and not already)
    return changes, letter_name, recipients, summary


def describe(letter_name, recipients, summary, lang="zh"):
    """The preview: what the commit does, each letter it ticks named (and which of them it archives), so that any
    of them can be left out (--keep) before anything is pushed."""
    out = []
    if summary["departed"]:
        out.append(i18n.t("grp_bye_plan_departed", lang))
    out.append(i18n.tn("grp_bye_plan_ticked", len(summary["ticked"]), lang, archived=len(summary["archived"])))
    for name in summary["ticked"]:
        key = "grp_bye_plan_letter_archived" if name in summary["archived"] else "grp_bye_plan_letter_ticked"
        out.append(i18n.t(key, lang, name=name))
    for name in summary.get("kept", ()):
        out.append(i18n.t("grp_bye_plan_letter_kept", lang, name=name))
    if summary["ticked"]:
        out.append(i18n.t("grp_bye_plan_keep_hint", lang))
    out.append(i18n.tn("grp_bye_plan_skipped", len(summary["skipped"]), lang))
    out.append(i18n.tn("grp_bye_plan_notify", len(recipients), lang) if letter_name
               else i18n.t("grp_bye_plan_no_letter", lang))
    out.append(i18n.t("grp_bye_plan_details", lang))
    return "\n".join(out)


def farewell(config, repo, store, kind, *, note=None, dry_run=False, gh_runner=None, now=None, environ=None,
             short=False, expected_base=None, guarded=False, lang="zh", keep=()):
    """The lines returned are for the console, in lang (the uninstall scripts' language); errors raised stay
    Chinese, for i18n.diagnostic. The short notice localizes its receipt explanation. Commit messages and logs stay Chinese.
    keep: inbox letters the dry run listed that are left unread (not ticked, not archived)."""
    require_writable(repo, store)
    if kind not in ("leave", "stay"):
        raise ValueError("kind 必须是 leave 或 stay")  # i18n: cli
    note = _check_note(note)
    check_identity(repo, environ)
    if dry_run:
        return _farewell(config, repo, store, kind, note, True, gh_runner, now or datetime.now(), short, expected_base,
                         lang, keep)
    store.data.mkdir(parents=True, exist_ok=True)  # 刚装好还没扫描过时 data/ 可能不存在
    # 同一仓库同时只跑一个，免得两次重跑都通过“已通知过”的检查、各发一封信。
    with (nullcontext() if guarded else delivery_guard(repo, store),
          FileLock(store.data / ("farewell-" + _digest(group_key(repo).encode("utf-8")) + ".lock"), stale_after=None)):
        require_writable(repo, store)
        return _farewell(config, repo, store, kind, note, False, gh_runner, now or datetime.now(), short, expected_base,
                         lang, keep)


def _cause(error, lang):
    """The error in lang, to set in brackets."""
    return i18n.clause(i18n.diagnostic(str(error), lang), lang)


def _owed(config, repo, store, done, gh_runner, lang="zh"):
    """已推送过的通知不重复发，只补发可能欠下的 @（_post 自己会跳过已发过的）。"""
    if done.get("letter"):
        try:
            _post(config, repo, store, done["sha"], done["letter"], done["to"], gh_runner)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
            return i18n.t("grp_bye_owed_mention", lang, group=group_key(repo), sha=done["sha"][:12],
                          detail=i18n.diagnostic(str(error), lang))
    return i18n.t("grp_bye_owed", lang, group=group_key(repo), sha=done["sha"][:12])


def _remember(store, repo, done):
    with store.edit() as state:
        state.setdefault("farewells", {})[group_key(repo)] = done


def _farewell(config, repo, store, kind, note, dry_run, gh_runner, now, short=False, expected_base=None, lang="zh",
              keep=()):
    group = group_key(repo)
    done = store.read().get("farewells", {}).get(group)
    try:
        recent = now - datetime.fromisoformat(done["at"]) < RETRY_WINDOW
    except (TypeError, KeyError, ValueError):
        recent = False
    # 只认近期的记录：保留 data/ 重装后再次卸载，仍要重新通知。
    recorded = done if recent and done.get("kind") == kind else None
    if recorded and kind == "stay":
        # 卸载中途失败后重跑：--stay 没有别的事要做，不再联网。
        if dry_run:
            return i18n.t("grp_bye_dry_notified", lang, group=group, sha=done["sha"])
        return _owed(config, repo, store, recorded, gh_runner, lang)
    git = Git(repo["path"])
    branch = repo["branch"]
    ref = f"refs/heads/{branch}"
    candidate = None
    owed = None
    if not dry_run:
        git.require_identity()
    git.check_delivery_refs(branch)
    for _ in range(ATTEMPTS):
        try:
            git.fetch(branch)
        except GitError as error:
            if recorded and not candidate and not dry_run and not short:
                # --leave 重跑时联网失败：通知早已推送，卸载可以继续，只是没法补勾退出后新到的信。
                return (i18n.clause(_owed(config, repo, store, recorded, gh_runner, lang), lang)
                        + i18n.t("grp_bye_offline", lang, detail=_cause(error, lang)))
            raise
        base = git.pin(branch)
        if candidate and git.is_ancestor(candidate, base):
            break
        if expected_base and base != expected_base:
            raise ValueError("远端已变化，请重新预览退出群聊")  # i18n: cli
        if not short and not recorded and not candidate:
            # 推送成功、本地记录还没写上进程就断了：远端已有本人的同类通知，就不再发第二封。
            sent = find_sent(config, git, base, repo["me"], kind, now)
            if sent:
                name, sha, to = sent
                recorded = dict(kind=kind, sha=sha, letter=name, to=to, at=now.isoformat(timespec="seconds"))
                if dry_run and kind == "stay":
                    return i18n.t("grp_bye_dry_found", lang, group=group, sha=sha)
                if not dry_run:
                    _remember(store, repo, recorded)
                    store.log(f"远端已有本人的卸载通知，补记本地记录：{sha[:12]}", group_key(repo), name)  # i18n: log
                if kind == "stay":
                    return _owed(config, repo, store, recorded, gh_runner, lang)
        planned = plan(config, repo, git, base, kind, note, now, short=short, keep=frozenset(keep), lang=lang)
        if planned is None:
            if recorded:
                if dry_run:
                    return i18n.t("grp_bye_dry_nothing_new", lang, group=group, sha=recorded["sha"])
                return _owed(config, repo, store, recorded, gh_runner, lang)
            return i18n.t("grp_bye_departed", lang, group=group, me=repo["me"])
        changes, letter_name, recipients, summary = planned
        if dry_run:
            description = describe(letter_name, recipients, summary, lang)
            if short and recipients:
                description += ("\n" + i18n.t("grp_bye_recipients", lang, names=", ".join(recipients))
                                + "\n" + _short_notice(repo["me"], f"{now:%Y-%m-%d}", summary["ticked"], lang))
            return i18n.t("grp_bye_dry_head", lang, group=group, base=base) + "\n" + description
        if not short and recorded and owed is None:
            owed = _owed(config, repo, store, recorded, gh_runner, lang)  # 先补上一次欠下的 @，再发补勾的信
        if kind == "leave" and not summary["departed"]:
            message = f"{repo['me']} 退出后补勾 {len(summary['ticked'])} 封"  # i18n: letter
            pushed = "grp_bye_pushed_ticked"   # the console line, as message says it
        else:
            message = f"{repo['me']} {WORDS[kind]}"
            pushed = f"grp_bye_pushed_{kind}"
        candidate = _build(git, base, changes, message, store.data)
        _verify(git, base, candidate, changes)
        try:
            if git.run("push", f"--force-with-lease={ref}:{base}", "origin",
                       f"{candidate}:{ref}", check=False).returncode == 0:
                break
        except (GitError, OSError):
            pass  # 响应可能丢失；下一轮先 fetch，核对候选是否已进入远端历史。
    else:
        raise RuntimeError("推送失败（远端一直在变或网络不通），什么都没有删除，请稍后重试")  # i18n: cli
    _remember(store, repo, dict(kind=kind, sha=candidate, letter=letter_name, to=recipients,
                                at=now.isoformat(timespec="seconds")))
    store.log(f"卸载通知已推送：{message} {candidate[:12]}", group_key(repo), letter_name or "")  # i18n: log
    lines = [owed] if owed else []
    lines.append(i18n.tn(pushed, len(summary["ticked"]), lang, group=group, sha=candidate[:12], me=repo["me"]))
    if letter_name:
        try:
            lines.append(i18n.diagnostic(_post(config, repo, store, candidate, letter_name, recipients, gh_runner),
                                         lang))
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
            lines.append(i18n.t("grp_bye_mention_failed", lang, detail=_cause(error, lang),
                                path=f"{INBOX}/{letter_name}"))
    return "\n".join(lines)
