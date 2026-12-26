"""扫描远端快照、安排只读分析，生成会话报告与自检。"""
import contextlib
import copy
import hashlib
import json
import re
import subprocess
import sys
import time
from collections import Counter, defaultdict
from functools import cache, partial
from inspect import Parameter, signature
from pathlib import Path

from . import backends, bridgeroot, changes, desktop, groupinfo, i18n, locations, settings as prefs, statuscheck
from .groups import analysis_allowed, default_label, group_key, group_label
from .migration import migrate
from .analyze import (SCHEMA_VERSION, analysis_cache_matches, analyze_letter, gather_context, own_letters, prior_risk,
                      reviewed_letters)
from .gitio import FetchLocked, Git, GitError, checked_sha
from .parser import (FormatError, Membership, effective_muted, membership, muted_here, parse_letter, refresh_muted,
                     same_except_ticks, valid_filename)
from .send import forget_own, gh_command, letter_timestamp_and_title, owed_mentions, retry_mentions
from .locations import reviewed_copy
from .state import FileLock, LockBusy, handed_keys, pending_keys, queued_reads, quiet_keys, read_json, review_count

try:
    from . import health
except Exception:   # health 坏了也照常扫描，只是不记录（同 main.entry）；钩子都经过 _hook
    health = None

UI_REMINDER_SECONDS = 30 * 60
STATE_VERSION = 2
STATUS_RETRY_FIRST = 5 * 60
STATUS_RETRY_MAX = 4 * 3600


def _scan_reason(error):
    from .ghauth import TOKEN
    text = re.sub(r"(?i)(https?://)[^/\s]+@", r"\1[redacted]@", str(error))
    text = re.sub(r"(?i)(?:authorization:\s*(?:basic|bearer)|password\s*[:=])\s*\S+", "[redacted]", text)
    return " ".join(TOKEN.sub("[redacted]", text).splitlines()) or type(error).__name__


UNVERIFIED = "（未核实）"  # i18n: wire


def _resolve_authors(config, repo, store, record, gh_runner, refresh):
    """信件入队后核实作者。每次联网前检查预算，未轮到的提交留给下次。"""
    pending = record.get("author_pending", {})
    if not repo.get("github") or not pending or not _may("authors", 5):
        return
    endpoint = f"repos/{repo['github']}"
    refresh()
    try:
        exe, runner = gh_command(config, gh_runner, timeout=5)
    except Exception:
        return
    try:
        rows = runner([exe, "api", f"{endpoint}/compare/{record['author_base']}...{record['last_sha']}?per_page=100",
                       "--paginate", "--jq", '.commits[] | [.sha, (.author.login // "")] | @tsv'])
        if not isinstance(rows, (str, bytes)):
            raise ValueError("作者响应无效")
        if isinstance(rows, bytes):
            rows = rows.decode()
        logins = dict(line.split("\t", 1) for line in rows.splitlines())
        attempted = list(pending)
    except Exception:
        logins, attempted = {}, []
        for sha in pending:
            if not _may("authors", 5):
                break
            refresh()
            attempted.append(sha)
            try:
                login = runner([exe, "api", f"{endpoint}/commits/{sha}", "--jq", ".author.login"])
                if isinstance(login, (str, bytes)):
                    logins[sha] = (login.decode() if isinstance(login, bytes) else login).strip()
            except Exception:
                pass
    if not attempted:
        return
    refresh()
    start_ack_seq = record.get("ack_seq", 0)
    with store.edit() as state:
        live = state["repos"].get(group_key(repo), {})
        if live.get("ack_seq", 0) != start_ack_seq or not live.get("pending_warnings"):
            return
        for path, pairs in live["warning_commits"].items():
            before = {author for _, author in pairs}
            for pair in pairs:
                sha = pair[0]
                login = logins.get(sha)
                if sha in pending and login and login != "null":
                    pair[1] = f"{login}（Git：{pending[sha]}）"
            legacy = [a for a in live["warning_authors"].get(path, []) if a not in before]
            live["warning_authors"][path] = list(dict.fromkeys(legacy + [a for _, a in pairs if a]))
        for sha in attempted:
            live["author_pending"].pop(sha, None)


def _own_commits(state, group):
    """state.own_commits[group] (send.push_own): {commit: [paths]}, {} when there is none or it cannot be read."""
    own = state.get("own_commits", {}).get(group)
    return {sha: paths for sha, paths in own.items() if isinstance(paths, list)} if isinstance(own, dict) else {}


def _contains(git, tip, sha):
    """Whether sha is in the history of tip; not for a commit this clone does not have (a push that never went)."""
    try:
        return git.is_ancestor(sha, tip)
    except GitError:
        return False


def warnings_since(git, previous, pinned, config, repo, gh_runner, *, include_pending=True, refresh=None,
                   pending_authors=None, accepted=None, subgroups_hidden=False, own_commits=None):
    """subgroups_hidden: the default group's checkout leaves .bridge/groups/ out (bridgeroot.subgroups_hidden), so
    the other groups' folders are not reviewed here. Otherwise their paths pass only by the rules of a real group.
    own_commits: {commit: [paths]} this device pushed to the group (state.own_commits, send.push_own): those paths of
    those commits are its own and do not warn it; another member's same change does."""
    own_commits = own_commits if isinstance(own_commits, dict) else {}
    @cache
    def status_files(sha, root):
        try:
            roster = git.roster(sha, root)
            return {f"{m}.md" for m in roster if m.upper() not in ("CLAUDE", "AGENTS")}
        except (GitError, ValueError):
            return set()

    @cache
    def inbox_at(sha, inbox):
        return git.objects(sha, inbox)

    @cache
    def roots_at(sha):
        return bridgeroot.group_roots(git, sha)

    def allowed(root, sha, path, modes, new_oid):
        """Every group's own files pass by the same rules: a letter in inbox/, one moved from inbox/ to archive/
        in the range with nothing changed but its ticks, a member's status file; plain files only."""
        directory, _, name = path.rpartition("/")
        there = bridgeroot.paths(root)
        archived = False
        if directory == there.archive and modes == (b"000000", b"100644"):
            for source_sha, source_oid in removals.get((sha is None, f"{there.inbox}/{name}"), ()):
                if (source_sha != sha and name in inbox_at(sha or pinned, there.inbox)
                        and name in inbox_at(pinned, there.inbox)):
                    continue
                if source_oid == new_oid:
                    archived = True
                else:
                    with git.mapped_blob(source_oid) as old_raw, git.mapped_blob(new_oid) as new_raw:
                        archived = same_except_ticks(old_raw, new_raw)
                if archived:
                    break
        passed = ((directory == there.inbox or archived) and valid_filename(name)
                  or directory == there.status and name in status_files(sha or pinned, root))
        return passed and set(modes) <= {b"000000", b"100644"}

    def subgroup_path_allowed(sha, path, modes, new_oid):
        """A path under .bridge/groups/ passes only inside a group that exists at that commit, by its rules."""
        root = bridgeroot.root_of(path, roots_at(sha or pinned))
        return root is not None and allowed(root, sha, path, modes, new_oid)

    @cache
    def commit_author(sha):
        if refresh is not None:
            refresh()
        try:
            name, email = git.commit_author(sha)
            identity = f"{name} <{email}>"
            if pending_authors is not None:
                pending_authors[sha] = identity
            return identity + UNVERIFIED
        except (GitError, OSError, ValueError):
            return None

    bridge = repo.get("scope") == "bridge"
    own = bridgeroot.paths(bridgeroot.bridge_root(repo))
    previous = changes.scoped_record(previous, repo)
    warnings = dict.fromkeys(previous.get("pending_warnings", []) if include_pending else ())
    authors = {path: list(names) for path, names in previous.get("warning_authors", {}).items()
               if path in warnings}
    commits = {path: [list(pair) for pair in pairs] for path, pairs in previous.get("warning_commits", {}).items()
               if path in warnings}
    if "pending_warnings" not in previous:
        warnings[changes.FIRST_BRIDGE if bridge else changes.FIRST_RUN] = None
    old = previous.get("last_sha")
    # Names that a checkout puts into another folder, or in place of another file: the byte-wise path filter does not
    # show them all, and they never pass as letters.
    alarms = bridgeroot.new_alarms(git, previous, pinned, own.root, bridge, subgroups_hidden)
    if old and old != pinned:
        touches = {}
        try:
            flagged = []
            touches_in_range = list(git.changes_since(old, pinned, root=own.root if bridge else None))
            # Other people's writes.
            others = [t for t in touches_in_range if t[1] not in (own_commits.get(t[0]) or ())]
            here = any(t[1] in own.minor for t in others)
            in_range = {t[0] for t in touches_in_range}
            # 桥范围的路径过滤不能证明整个区间纯净。免审必须从已审提交重新检查全仓历史。
            # The repository's other groups may be upgraded in the same range; only this group's upgrade is said to be its.
            # An upgrade of this device's own in the range is not someone else's to take in (and say so); its other
            # pushes (the roster, GROUP.md) leave that to the paths.
            if (others and not alarms and previous.get("pending_warnings") == [] and not previous.get("scan_incomplete")
                    and (previous.get("approved_sha") if bridge else checked_sha(previous)) == old
                    and all(t[1].rpartition("/")[2] in bridgeroot.MINOR_FILES for t in others)
                    and not (here and any(sha in in_range and isinstance(written, list) and set(written) <= own.upgrade
                                          for sha, written in own_commits.items()))):
                from .bridgeupgrade import received
                try:
                    upgraded = received(git, old, pinned, own.root)
                except (GitError, OSError, ValueError):
                    upgraded = {}
                if upgraded:
                    if here and accepted is not None:
                        accepted.append(upgraded[own.root])
                    return [], {}, {}
            # 分叉时两端快照的差异（sha 为 None）与逐提交历史分别配对。
            removals = defaultdict(list)
            for sha, path, modes, _, old_oid, _ in touches_in_range:
                if modes == (b"100644", b"000000") and path.startswith((own.inbox + "/", bridgeroot.GROUPS + "/")):
                    removals[sha is None, path].append((sha, old_oid))
            for sha, path, modes, carried, _, new_oid in touches_in_range:
                if sha and path in (own_commits.get(sha) or ()):
                    continue
                if path in alarms:
                    flagged.append((sha, path, carried))
                    continue
                if bridgeroot.in_other_group(own.root, path):
                    # Another group's folder: out of a checkout that leaves it out, else only a group's own files.
                    if not (bridge and subgroups_hidden or subgroup_path_allowed(sha, path, modes, new_oid)):
                        flagged.append((sha, path, carried))
                    continue
                # Not bridgeroot.owns: a malformed path under the group's root is judged (and flagged), not skipped.
                if bridge and not path.startswith(own.root + "/"):
                    continue
                if not allowed(own.root, sha, path, modes, new_oid):
                    flagged.append((sha, path, carried))
            # A merge that only carries what another commit in the range wrote is credited to that commit. Whether a
            # status file is allowed depends on each commit's roster, so when only the merge's context flags the
            # path (e.g. its roster dropped the file's owner), warn here and credit the merge.
            written = {path for _, path, carried in flagged if not carried}
            for sha, path, carried in flagged:
                if carried and (path in written or path in warnings):
                    continue
                warnings[path] = None
                if sha:
                    touches.setdefault(path, {})[sha] = None
        except GitError:
            warnings[changes.COMPARE_ERROR] = None
        for path in warnings:
            # git log lists the newest commit first; keep each path's commits oldest first, also across scans.
            for sha in reversed(touches.get(path, {})):
                pairs = commits.setdefault(path, [])
                if any(known == sha for known, _ in pairs):
                    continue
                author = commit_author(sha)
                if author and author not in authors.setdefault(path, []):
                    authors[path].append(author)
                pairs.append([sha, author])
    warnings.update(dict.fromkeys(alarms))
    return list(warnings), authors, commits


def warning_line(group, base, pin, warnings, root=bridgeroot.DEFAULT_ROOT, details=None):
    """会话报告只列固定类别和总数，路径和修改人留在审核窗口。root：群根，信件、名单、状态文件按它认。
    details: the scan's warning_changes; a roster whose only change is one member's own cell into or out of 已静音
    (changes.member_status) is 成员状态, any other roster change 成员约定."""
    if not warnings:
        return ""
    own = bridgeroot.paths(root)
    counts = Counter()
    notices = []
    for path in warnings:
        if path == changes.FIRST_BRIDGE and bridgeroot.subgroup_name(own.root):
            notices.append(f"首次加入，请确认这个群的整个文件夹 {own.root}/")  # i18n: cli
        elif path in (*changes.FIRST_NOTICES, changes.COMPARE_ERROR):
            notices.append(path)
        elif path.startswith(".claude/"):
            counts[".claude/"] += 1
        elif path.startswith(own.archive + "/"):
            counts["归档"] += 1  # i18n: cli
        elif path.startswith(own.inbox + "/"):
            counts["收件箱"] += 1  # i18n: cli
        elif path.startswith("scripts/") or path.lower().endswith((".py", ".sh", ".ps1", ".bat", ".cmd", ".js")):
            counts["脚本"] += 1  # i18n: cli
        elif path == own.contracts and ((details or {}).get(path) or {}).get("member_status"):
            counts["成员状态"] += 1  # i18n: cli
        elif path == own.contracts:
            counts["成员约定"] += 1  # i18n: cli
        elif path == own.group_info:
            counts["群信息"] += 1  # i18n: cli
        elif path.startswith(own.status + "/"):
            counts["状态文件"] += 1  # i18n: cli
        else:
            counts["其他"] += 1  # i18n: cli
    notices.extend(f"{label} {count} 个" for label, count in sorted(counts.items()))  # i18n: cli
    span = f"{base} 之后到 {pin} 的累计改动" if base else f"截至 {pin}"  # i18n: cli
    return f"[{group}] 拉取前请先看这些改动（{span}）：{'、'.join(notices)}。具体内容请在审核窗口查看。"  # i18n: cli


def ack(store, group, sha, paths=None):
    with store.edit() as state:
        record = state["repos"].get(group, {})
        if not record.get("pending_warnings"):
            raise ValueError("该仓库当前没有待确认告警")
        if sha != record["last_sha"]:
            raise ValueError("SHA 与最近扫描显示的完整提交不符，请重新查看告警")
        inputs = record.get("scan_inputs", {})
        if inputs.get("scope") == "bridge" and (checked_sha(record) != sha or record.get("scan_incomplete")):
            raise ValueError("请等待本次扫描完成后再确认")
        visible = changes.warning_paths(record)
        if ((paths is None and record.get("status_warnings"))
                or (paths is not None and paths != visible)):
            raise ValueError("告警列表已变化，请重新查看并确认窗口显示的路径")
        own = bridgeroot.paths(bridgeroot.bridge_root(inputs))
        if inputs.get("path"):
            # The list may be from a version that did not check the names, or fewer of them.
            hidden = bridgeroot.subgroups_hidden(store, group, inputs)
            if bridgeroot.new_alarms(Git(inputs["path"]), record, sha, own.root, inputs.get("scope") == "bridge",
                                     hidden).keys() - set(visible):
                raise ValueError("告警列表已变化，请重新查看并确认窗口显示的路径")
            inputs.update(bridgeroot.name_check(hidden))
        base = record.get("approved_sha") or record.get("warning_base")
        if base and own.contracts in visible and inputs.get("path"):
            from .notices import reviewed
            git = Git(inputs["path"])
            target = dict(inputs, key=group)
            # The scan keeps the group's name as group_label gives it without GROUP.md (the user's own, or the
            # default name): only the user's own goes before the name in GROUP.md, as the notice's.
            if isinstance(record.get("label"), str) and record["label"] and record["label"] != default_label(target):
                target["label"] = record["label"]
            try:
                reviewed(store, state, target,
                         git.contracts(base, own.root).decode(), git.contracts(sha, own.root).decode())
            except (GitError, ValueError):
                # 删除或损坏的名单仍可审核。缺少有效的前后名单时无法识别成员变动。
                pass
        if inputs.get("scope") == "bridge":
            from .groupadmin import update_copy
            update_copy(store, group, inputs, sha)
            record["approved_sha"] = sha
        record.update(pending_warnings=[], status_warnings={}, warning_authors={}, warning_commits={}, warning_base=None,
                      first_run=False, warning_changes={}, ack_seq=record.get("ack_seq", 0) + 1)
        record.pop("author_pending", None)
        record.pop("author_base", None)
        record.pop("merge_id", None)
        record.pop("merge_pending", None)
        if inputs.get("path"):
            # Reviewed now, nothing left to review: who has muted the group takes effect (refresh_muted).
            try:
                text = Git(inputs["path"]).contracts(sha, own.root).decode("utf-8")
            except (GitError, OSError, ValueError):
                text = None
            if text is not None:
                refresh_muted(state, group, text, False)
        # Restart reminder timing, but keep the identities already presented.
        # Old mail must not steal focus from a warning on the next scan.
        previous = state.pop("last_ui_launch", None)
        if isinstance(previous, dict) and isinstance(previous.get("attention"), list):
            state["attention_before_ack"] = previous["attention"]
    # Publish the acknowledgement before retiring cached diffs; if a scan is running it cleans up on next run.
    try:
        with FileLock(store.data / "scan.lock"):
            if not store.read()["repos"].get(group, {}).get("pending_warnings"):
                changes.clear_cache(store, group)
    except LockBusy:
        pass
    except OSError:
        store.log("告警已确认，改动缓存将在下次扫描时清理", group)  # i18n: log
    store.log(f"已确认仓库告警 {sha[:12]}", group)  # i18n: log
    if inputs.get("path"):
        try:   # what was reviewed just now shows at once (a GROUP.md changed by another member, say)
            groupinfo.refresh(store, group, inputs)
        except (OSError, ValueError, RuntimeError):
            pass   # the next scan reads it


class Snapshot:
    def __init__(self, git, pinned, reviewed=frozenset(), status_blob=None, root=bridgeroot.DEFAULT_ROOT, sent=()):
        """One group's letters and roster at a commit; root: the group's (bridgeroot.bridge_root); sent: the commits this
        device pushed for the letters written on it (analyze.own_letters)."""
        self.sent = tuple(sent)
        self._own = None
        self.git = git
        self.pinned = pinned
        self.root = root
        self.reviewed = reviewed  # (文件名, 指纹)：本机审过的信，只有它们可作背景
        self.status_blob = status_blob
        own = bridgeroot.paths(root)
        contracts = git.contracts(pinned, root).decode()
        self.contracts = contracts
        members = Membership(contracts)
        self.roster, self.active, self.departed = members.roster, members.active, members.departed
        self.inbox = git.objects(pinned, own.inbox)
        self.targets = {name for name, (mode, _, _) in self.inbox.items()
                        if mode in (b"100644", b"100755")}
        self.archive = git.objects(pinned, own.archive)
        self.targets.update(name for name, (mode, _, _) in self.archive.items()
                            if mode in (b"100644", b"100755"))

    def analyze(self, name, raw, sender, me, config, analyzer, backend=None, data=None, lang="zh", body=None):
        # Keep the original two-argument callback usable for local integrations.
        params = signature(analyzer).parameters
        keywords = any(p.kind == Parameter.VAR_KEYWORD for p in params.values())
        kwargs = {}
        try:
            if keywords or "context" in params:
                kwargs["context"] = gather_context(
                    self.git, self.pinned, me, sender, name, inbox=self.inbox, archive=self.archive,
                    roster=self.roster, max_letter_bytes=config["max_letter_bytes"], reviewed=self.reviewed,
                    status_blob=self.status_blob, root=self.root)
            if keywords or "own" in params:
                if self._own is None:   # Once for all letters of a scan.
                    self._own = own_letters(self.git, self.sent, me, roster=self.roster, root=self.root,
                                            max_letter_bytes=config["max_letter_bytes"])
                kwargs["own"] = self._own
            if keywords or "me" in params:
                kwargs["me"] = me
            if keywords or "backend" in params:
                kwargs["backend"] = backend
            if keywords or "data" in params:
                kwargs["data"] = data
            if keywords or "lang" in params:
                kwargs["lang"] = lang
            if keywords or "body" in params:
                kwargs["body"] = body
            if keywords or "title" in params:
                kwargs["title"] = letter_timestamp_and_title(name)[1]
            if _quitting():
                return None, None
            return analyzer(raw, config, **kwargs)
        except (GitError, OSError, ValueError) as error:
            return None, f"信件分析失败：{error}"

    def letters(self, limit):
        """超限项仅提供文件名与格式错误，原文和指纹均为 None。"""
        for name, (mode, size, oid) in sorted(self.inbox.items()):
            if not name.endswith(".md") or mode not in (b"100644", b"100755", b"120000"):
                continue
            error = ""
            try:
                name.encode("utf-8")
            except UnicodeEncodeError:
                name = name.encode("utf-8", "surrogateescape").decode("ascii", "backslashreplace")
                error = "文件名不是有效的 UTF-8"
            if size > limit:
                yield name, None, FormatError(f"信件超过 {limit} 字节上限"), None, oid
                continue
            # Read by blob ID: works for unrepresentable names, and a link blob is only its text.
            data = self.git.run("cat-file", "blob", oid).stdout
            try:
                raw = data.decode("utf-8")
            except UnicodeDecodeError:
                raw = data.decode("utf-8", "replace")
                error = "信件不是有效的 UTF-8（无效字节显示为替换字符）"
            if mode == b"120000":
                error = "信件是符号链接（原文显示链接本身）"
            result = FormatError(error) if error else parse_letter(name, raw, self.roster)
            if not isinstance(result, FormatError) and result.reply_to and result.reply_to not in self.targets:
                result = FormatError("reply_to 在当前提交的 inbox 和 archive 中都不存在")
            fingerprint = (hashlib.sha256(b"invalid\0" + name.encode() + data).hexdigest()
                           if isinstance(result, FormatError) else result.fingerprint)
            yield name, raw, result, fingerprint, oid


def fetch_with_retry(git, branch, sleep):
    for attempt in range(4):
        try:
            git.fetch(branch)
            return
        except GitError as error:
            if isinstance(error, FetchLocked) or str(error).startswith("Git 操作超时（"):  # i18n: wire
                raise
            if attempt == 3 or not _may("fetch", network=True):
                raise
            sleep(20)


STAYS_CLOSED = object()   # launch_ui: no window, Dot Bridge is closed until the user opens it


def launch_ui(focus=None):
    child = desktop.launch_review(focus)
    if child is None:
        return STAYS_CLOSED
    try:
        return child.wait(timeout=1)
    except subprocess.TimeoutExpired:
        return None


def resident_notifications():
    return sys.platform == "win32"


def _popup(store, settings, state, items, fresh, mes):
    if not fresh:
        return
    from .notices import popup_allowed
    try:
        for item in reversed(items):   # Store.snapshot sorts by filename, then group
            group = item["repo"]
            if (group in mes and store.item_key(item) in fresh
                    and popup_allowed(settings, state, item, mes[group])):
                desktop.request_chat(store.data, group, automatic=store.item_key(item))
                break
    except Exception as error:
        with contextlib.suppress(Exception):
            store.log_event("auto_popup", error=type(error).__name__)


def maybe_launch_ui(store, repos, launch, config=None):
    """config: config.json as the scan read it; None: this installation's (toolrun.configuration), as main.py health
    reads it. Judged against none, every installed copy would count as paused (backends.mode)."""
    from .notices import LETTER, mail_group, reminds
    # The tray needs fresh letter identities even while the review window is open.
    seen = set()
    state, items = store.snapshot(tray_repos=[group_key(repo) for repo in repos], previous_letters=seen)
    settings = prefs.load(store.data)
    mes = {group_key(repo): repo.get("me") for repo in repos}

    if resident_notifications():
        # The resident consumes identities, never untrusted message bodies. Manual checks when
        # closed leave them for the next launch. Security alerts bypass per-group quiet mode.
        if not desktop.is_running(store.data):
            return
        pending = pending_keys(state)
        # What the user knows of (quiet_keys) is not said, but is noted as presented with the rest: it is no new
        # letter either once something else is done with it.
        quiet = quiet_keys(state)
        errors = {store.item_key(item) for item in items if item.get("format_error")}
        security = pending.difference(state.get("tray_letters", ())) | errors
        mail = {store.item_key(item) for item in items
                if reminds(settings, state, item["repo"], LETTER, mes.get(item["repo"]))} - security
        # Confirming a warning starts the reminder timing again (ack), but does not make the letters new.
        previous = set((state.get("last_ui_launch") or {}).get("attention", ())).union(
            state.get("attention_before_ack", ()))
        group_error = None
        with store.edit() as live:
            live["last_ui_launch"] = {"time": time.time(), "attention": sorted(security | mail)}
            live.pop("attention_before_ack", None)
            live["scan_alerts"] = sorted((set(live.get("scan_alerts", ())) | (security - previous)) & (security - quiet))
            live["scan_mail"] = sorted((set(live.get("scan_mail", ())) | (mail - previous)) & (mail - quiet))
            # Only short, single-line sender IDs go into the fixed balloon template.
            queued = set(live["scan_mail"])
            waiting = [item for item in items if store.item_key(item) in queued]
            senders = {(item.get("parsed") or {}).get("sender") for item in waiting}
            live.pop("scan_group", None)
            if waiting:
                try:
                    live["scan_group"] = mail_group(state, repos, waiting)
                except Exception as error:
                    group_error = type(error).__name__
            live["scan_senders"] = sorted(name for name in senders if isinstance(name, str)
                                          and re.fullmatch(r"[\w.@-]{1,40}", name))[:3]
        if group_error:  # log_event takes the same lock as edit
            with contextlib.suppress(Exception):
                store.log_event("scan_group", error=group_error)
        _hook("note_ui", "ok")
        _popup(store, settings, state, items, queued - previous - seen, mes)
        return

    if sys.platform == "darwin":
        # Only new security requests take precedence. An old alert in another group need not block mail.
        errors = [item for item in items if item.get("format_error")]
        security = pending_keys(dict(state, tray_letters=[store.item_key(i) for i in errors]))
        previous = (state.get("last_ui_launch") or {}).get("attention", ())
        if not security.difference(previous):
            fresh = set(state["tray_letters"]) - seen - quiet_keys(state)
            _popup(store, settings, state, items, fresh, mes)
        items = errors

    # 托盘保留完整队列，只有允许提醒的群的信参与弹窗去重和焦点选择。Warnings and malformed letters are of the security
    # kind (notices.reminds): they remind in every group, in do not disturb too, as on Windows.
    groups = {group for group in state["tray_repos"] if reminds(settings, state, group, LETTER, mes.get(group))}
    # Normal unread mail stays in the drawer/tray. Local format errors and
    # repository warnings still need attention even without analysis.
    if config is None:
        from .toolrun import configuration
        try:
            config = configuration(locations.root_of_data(store.data))
        except (OSError, ValueError, RecursionError):
            config = None   # unreadable: paused, as the scan is then
    no_ai = backends.mode(config, settings).backend == "none"
    items = [item for item in items if (item["repo"] in groups or item.get("format_error"))
             and (not no_ai or item.get("format_error"))]
    letters = [store.item_key(item) for item in items]
    attention = pending_keys(dict(state, tray_letters=letters))
    if not attention:
        return

    previous = state.get("last_ui_launch")
    now = time.time()
    # A running tray keeps blinking for unhandled items, so reopen only for new ones.
    tray = health is not None and health.lock_held(store.data / health.TRAY_LOCK) is True
    if (previous and attention.issubset(previous["attention"])
            and (tray or now - previous["time"] < UI_REMINDER_SECONDS)):
        return
    fresh = attention.difference(previous["attention"] if previous else ())
    candidates = fresh.difference(state.get("attention_before_ack", ())) or fresh or attention
    eligible = [item for item in reversed(items)
                if item.get("pinned") == checked_sha(state["repos"].get(item["repo"], {}))]
    target = next((i for i in eligible if store.item_key(i) in candidates), None)
    focus = [target["repo"], target["filename"]] if target else None
    if target is None:
        for group in state.get("tray_repos", []):
            record = state["repos"].get(group, {})
            sha = changes.warning_sha(record)
            if sha and any(store.key("warning", group, path, sha) in candidates
                           for path in record["pending_warnings"]):
                focus = [group, changes.WARNING_FOCUS_PREFIX + sha]
                break
    try:
        lock = FileLock(store.data / "ui.lock", None)
        active = lock.active()
        if active and not fresh:
            # Routine reminders never interrupt an already open UI.
            _hook("note_ui", "ok")
            return
        if active and desktop.stays_closed(store.data):
            return   # Those of a Dot Bridge that the user has quit, finishing something out of sight: not called back.
        # Windows that are closing take no more requests. New ones wait until they have gone (webui.run_ui).
        asked = active and desktop.queue_ui_request(store.data, read_json(lock.path), "scan", focus)
        code = None if asked else launch(focus)
    except (OSError, subprocess.SubprocessError) as error:
        _hook("note_ui", "error", str(error))
        raise
    if code is STAYS_CLOSED:
        return   # Not noted as shown: the first scan after the next start shows it.
    if type(code) is int and code != 0:
        # Stored in Chinese in health.json, like health's own exit code sentence; the status line translates it
        # when shown (the status line's catalog has the template).
        _hook("note_ui", "crashed", f"退出码 {code}")  # i18n: wire
        return
    _hook("note_ui", "ok")
    with store.edit() as state:
        state["last_ui_launch"] = {"time": now, "attention": sorted(attention)}
        state.pop("attention_before_ack", None)


def _roster_pending(warnings, root):
    """Whether the group's roster at the commit checked waits for review (refresh_muted): a warning on it, the whole
    first review, or a range that could not be compared."""
    return bool({bridgeroot.paths(root).contracts, changes.FIRST_BRIDGE, changes.FIRST_RUN,
                 changes.COMPARE_ERROR}.intersection(warnings or ()))


def _retire_published(state, group, observed):
    overlays = state["published"].get(group, {})
    for name, row in observed.items():
        if overlays.get(name, {}).get("id") == row["id"]:
            del overlays[name]


def _arrived(git, previous, pin, inbox, root):
    """Whether pin's inbox has a letter that neither the inbox nor the archive had at the commit checked before: the
    group has had something new (activity_at, the order of the group list). A group's first check counts too (joining
    or creating one dates it already: groupadmin.register_clone). The time in a letter's name is never used: the
    sender writes it."""
    if not previous:
        return True
    if previous == pin:
        return False
    own = bridgeroot.paths(root)
    try:
        before = set(git.objects(previous, own.inbox)) | set(git.objects(previous, own.archive))
    except GitError:
        return False   # the commit is gone here: the next letter says it
    return any(name.endswith(".md") and name not in before for name in inbox)


def _unchanged(git, branch, record, inputs, analysis_due, tips=None):
    """Whether nothing is new for the group: its remote branch is where the last complete scan left it. tips: the
    remote's branches as one scan has asked for them, {(repository, branch): commit}, so that the groups of one
    repository ask once (each group has a clone of its own); the scan empties it after a push of its own."""
    last = record.get("last_sha")
    if (not last or record.get("scan_error") or "warning_base" not in record or record.get("scan_incomplete")
            or record.get("scan_inputs") != inputs or analysis_due):
        return False
    try:
        where = (inputs.get("github", "").casefold(), branch)
        if tips is None or not where[0] or where not in tips:
            tip = git.remote_sha(branch)
            if tips is not None and where[0]:
                tips[where] = tip
        else:
            tip = tips[where]
        return tip == last and git.pin(branch, optional=True) == last
    except (GitError, OSError) as error:
        if isinstance(error.__cause__, subprocess.TimeoutExpired):
            raise
        return False


@contextlib.contextmanager
def _end_record(lock, failures):
    try:
        yield
    except LockBusy:
        _hook("note_busy")
        _hook("publish_end", lock.while_owned, failures)
        raise
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        _hook("note_failure", "run", error)
        _hook("publish_end", lock.while_owned, failures, code=1)
        raise
    except BaseException as error:
        _hook("publish_end", lock.while_owned, failures, exc=error)
        raise
    else:
        _hook("publish_end", lock.while_owned, failures)


def scan(config, store, *, analyzer=analyze_letter, change_analyzer=changes.explain_change,
         status_analyzer=statuscheck.check_status, launch=launch_ui, sleep=time.sleep, gh_runner=None, config_path=None):
    from . import bridgeupgrade, discovery, groupadmin, notices
    group_config = config_path or locations.config_path(locations.root_of_data(store.data))
    chosen_ai = backends.selection(config, store.data)[0]
    no_ai = chosen_ai == "none"
    budget = config["max_analyses_per_scan"]
    change_budget = config.get("max_change_analyses_per_scan", changes.DEFAULT_BUDGET)
    if no_ai:
        change_budget = 0
    lang = i18n.current(store.data)
    if change_analyzer is changes.explain_change:
        change_analyzer = partial(change_analyzer, data=store.data, lang=lang)
    if status_analyzer is statuscheck.check_status:
        status_analyzer = partial(status_analyzer, data=store.data, lang=lang)
    failures = []
    retry_status = answered = False
    record = None

    def ai_answered():
        """The AI works: no failed check of a status file waits any longer, in this scan nor for the next one."""
        nonlocal retry_status, answered
        if answered:
            return
        retry_status = answered = True
        if record:
            statuscheck.end_waits([record])
        if statuscheck.end_waits(store.read()["repos"].values()):
            with store.edit() as live:
                statuscheck.end_waits(live["repos"].values())

    explain = change_analyzer

    def change_analyzer(*args, **kwargs):
        result, error = explain(*args, **kwargs)
        if result and not error:
            ai_answered()
        return result, error

    def analyze_item(item, snapshot):
        """The analysis of one queue item (it has budget and may be made). Returns whether it is still to be made."""
        nonlocal budget
        lock.refresh()
        budget -= 1
        backend, _ = backends.selection(config, store.data)
        item["analysis_backend"] = backend
        item["analysis"], item["analysis_error"] = snapshot.analyze(
            item["filename"], item["raw"], item["parsed"]["sender"], item["analysis_me"], config, analyzer, backend,
            store.data, lang=lang, body=item["parsed"]["body"])
        if item["analysis"] and backend != "none":
            ai_answered()
        lock.refresh()
        return backend == "none" or (item["analysis"] is None and _quitting())

    try:
        with FileLock(store.data / "scan.lock") as lock, _end_record(lock, failures):
            _hook("note_locked")
            migrate(store, config["repos"], config_path)
            sleep = _refreshing(sleep, lock.refresh)
            from .handoff import _waiting, sweep, withdraw_auto
            failures.extend(sweep(store))
            state = store.read()
            migrating = state.get("version", 0) < STATE_VERSION
            retry_status = state.get("retry_status")
            if retry_status or not no_ai and statuscheck.end_waits(state["repos"].values(), chosen_ai):
                with store.edit() as state:
                    state.pop("retry_status", None)
                    if not no_ai:
                        statuscheck.end_waits(state["repos"].values(), chosen_ai)
            if migrating:
                with store.edit() as state:
                    for record in state["repos"].values():
                        if not record.get("last_sha"):
                            continue
                        warnings = record.setdefault("pending_warnings", [changes.FIRST_RUN])
                        for path in record.pop("warnings", []):
                            if path not in warnings:
                                warnings.append(path)
                        record["scan_incomplete"] = True

            repos = [dict(repo, key=group_key(repo)) for repo in config["repos"]]
            tips = {}   # the remote's branches, asked once per repository (_unchanged)
            _hook("note_repos", repos)
            for repo in _hook("order_repos", repos, default=repos):
                group = repo["key"]
                if not _hook("repo_begin", group, default=True):
                    continue
                git = record = None
                previous_error = None
                try:
                    state, pending = store.snapshot()
                    if not _quitting() and any(row["group"] == group and row["status"] == "pending" for row in state["outbox"].values()):
                        from .outbox import drain_group
                        if drain_group(config, repo, store, config_path=config_path, quitting=_quitting):
                            state, pending = store.snapshot()
                            tips.clear()   # pushed: the remote has moved
                    git, root = Git(repo["path"]), bridgeroot.bridge_root(repo)
                    record = state["repos"].get(group, {})
                    # The provisional record written after fetch replaces these fields.
                    previous_error = (record.get("scan_category"), record.get("scan_error"))
                    groupadmin.hide_subgroups(store, group, repo)
                    published = state["published"].get(group, {})
                    start_ack_seq = record.get("ack_seq", 0)
                    if not record.get("pending_warnings"):
                        # Finish cleanup if a previous process exited just after saving an acknowledgement.
                        changes.clear_cache(store, group)
                    record = changes.scoped_record(record, repo)
                    inputs = {key: repo[key] for key in ("me", "path", "branch")}
                    inputs["github"] = repo.get("github", "")
                    inputs["scope"] = repo.get("scope", "repo")
                    if "subgroup" in repo:   # so that bridge_root(inputs) is the group's root (ack, changes)
                        inputs["subgroup"] = repo["subgroup"]
                    # 2: who has muted the group counts (parser.Membership): a scan of each group once after the
                    # upgrade works it out, even with nothing new on the remote (_unchanged).
                    inputs["membership_version"] = 2
                    inputs["protocol_major"] = max(groupadmin.SUPPORTED_VERSIONS)
                    inputs["readonly"] = bool(repo.get("readonly"))
                    inputs["analysis_language"] = lang
                    if no_ai:
                        inputs["no_ai"] = True
                    inputs["status_check_version"] = statuscheck.CHECK_VERSION
                    inputs.update(bridgeroot.name_check(bridgeroot.subgroups_hidden(store, group, repo)))
                    inputs["max_letter_bytes"] = config["max_letter_bytes"]
                    previous = {item["filename"]: item for item in pending if item["repo"] == group}
                    queued = {store.item_key(i) for i in previous.values()
                              if _waiting(state.get("handoffs", {}), (store.item_key(i),), auto=True)}

                    def take_back(keys):
                        if keys:
                            with store.edit() as live:
                                withdraw_auto(store, live, keys)
                            queued.difference_update(keys)

                    # A session can claim the old note even while the next analysis is running.
                    take_back({store.item_key(i) for i in previous.values() if store.item_key(i) in queued
                               and (i.get("analysis_pending") or not analysis_cache_matches(i, repo["me"], lang))})
                    outdated = [item for item in previous.values()
                                if not item.get("format_error") and item.get("analysis_version") != SCHEMA_VERSION]
                    if outdated:
                        # Before any fetch, so it happens even offline: an older analysis may quote letters
                        # nobody reviewed here. Their queued handoffs go, and the analyses are redone.
                        store.drop_handoff(*outdated)
                    for item in outdated:
                        name = item["filename"]
                        previous[name] = dict(item, analysis_version=SCHEMA_VERSION, analysis=None,
                                              prior_risk=prior_risk(item, repo["me"]),
                                              analysis_error=None, analysis_pending=True)
                        store.put(previous[name])
                    # A v1 queue might already have a complete v2 scan record and no pending flag.
                    legacy_analysis = any(not i.get("format_error") and not analysis_cache_matches(i, repo["me"], lang)
                                          for i in previous.values())
                    waiting = any(i.get("analysis_pending") for i in previous.values())
                    status_waiting = record.get("status_pending") and (
                        retry_status or not 0 < record.get("status_retry_at", 0) - time.time() <= STATUS_RETRY_MAX)
                    analysis_due = not no_ai and analysis_allowed(repo, record) and (
                        legacy_analysis or (budget > 0 and (waiting or status_waiting)))
                    checked_at = time.time()
                    handoffs = store.due_handoffs(group, checked_at)
                    # 已在同一提交核对过的到期交接（如已归档）无需每轮重复 fetch。
                    handoff_check = any(deadline > record.get("handoffs_checked_at", 0)
                                        for deadline in handoffs.values())
                    if not handoff_check and _unchanged(git, repo["branch"], record, inputs, analysis_due, tips):
                        if published:
                            with store.edit() as live:
                                _retire_published(live, group, published)
                        if not no_ai and waiting and budget == 0 and config["max_analyses_per_scan"] > 0:
                            _hook("note_cut", "analysis_count")
                        _resolve_authors(config, repo, store, record, gh_runner, lock.refresh)
                        # Nothing new on the remote: what was reviewed meanwhile (a warning acknowledged), or a group
                        # info this version has not read yet.
                        groupinfo.refresh(store, group, repo, git, state=state)
                        if group not in state.get("repo_groups", {}):   # checked by a version that did not note them
                            discovery.note(store, group, git, checked_sha(record), state)
                        if not analysis_allowed(repo, record):
                            continue
                        change_budget = _analyze_changes(store, group, record, config, change_budget,
                                                         change_analyzer, lock.refresh)
                        owed = list(owed_mentions(state, store, repo))
                        if owed and not _quitting():
                            retry_mentions(config, repo, store, git, record["last_sha"], gh_runner,
                                           _budgeted("mention", owed), refresh=lock.refresh)
                        if not _quitting() and bridgeupgrade.auto_upgrade(group_config, store, repo, gh_runner):
                            tips.clear()
                        continue
                    fetch_with_retry(git, repo["branch"], sleep)
                    pin = git.pin(repo["branch"])
                    # Read after the pin: a push of this device's own that is in it was noted before it went out
                    # (send.push_own), also while this scan runs.
                    own_commits = _own_commits(store.read(), group)
                    supported = groupadmin.supported_version(git, git.objects(pin, root))
                    accepted = []
                    pending_authors = dict(record.get("author_pending", {}))
                    base = record.get("author_base") if pending_authors else record.get("last_sha")
                    warnings, authors, commits = warnings_since(
                        git, record, pin, config, repo, gh_runner, refresh=lock.refresh, pending_authors=pending_authors,
                        accepted=accepted, subgroups_hidden=inputs["subgroups_hidden"], own_commits=own_commits)
                    if warnings:
                        take_back(queued)
                    details = changes.prepare(git, store, group, record, pin, warnings, lock.refresh, lang,
                                              bridge_only=repo.get("scope") == "bridge", root=root)
                    # 整仓模式没有 approved_sha。保留最后一次完整且无待审告警的协议基准。
                    if inputs["scope"] == "repo":
                        details["protocol_base"] = bridgeupgrade.repo_baseline(record)
                    if accepted:
                        details["pending_upgrade_notice"] = accepted[0]
                    elif record.get("last_sha") == pin and record.get("pending_upgrade_notice"):
                        details["pending_upgrade_notice"] = record["pending_upgrade_notice"]
                    # Seen now: taken out of own_commits once this scan is through (none pushed later is in the pin).
                    observed_own = [sha for sha in own_commits if _contains(git, pin, sha)]
                    prior_status = record.get("checked_status", {})
                    if record.get("scan_inputs", {}).get("max_letter_bytes") != inputs["max_letter_bytes"]:
                        prior_status = {}
                    # Until completion, checked_sha still belongs to the previous reader and size limit.
                    checked_inputs = record.get("checked_inputs", record.get("scan_inputs", {}))
                    record = dict(label=group_label(repo), last_sha=pin, checked_sha=checked_sha(record), approved_sha=record.get("approved_sha"),
                                  author_pending=pending_authors, author_base=base, protocol_readonly=not supported,
                                  pending_warnings=warnings, warning_authors=authors,
                                  warning_commits=commits, ack_seq=start_ack_seq,
                                  checked_status=prior_status, status_warnings=record.get("status_warnings", {}),
                                  scan_inputs=inputs, checked_inputs=checked_inputs, scan_incomplete=True, **details)
                    lock.refresh()
                    with store.edit() as live:
                        live_record = live["repos"].get(group, {})
                        if live_record.get("last_sha") != state["repos"].get(group, {}).get("last_sha"):
                            # 本机在扫描期间发布了升级，不能用更早的快照覆盖。
                            continue
                        live_ack_seq = live_record.get("ack_seq", 0)
                        if live_ack_seq != start_ack_seq:
                            record["ack_seq"] = live_ack_seq
                            record["approved_sha"] = live_record.get("approved_sha")
                            if pin == live_record.get("last_sha"):
                                # User acknowledged warnings at this exact commit while scan ran: keep cleared.
                                # The names count as checked as far as the acknowledgement did (ack).
                                confirmed = live_record.get("scan_inputs", {})
                                inputs.update((name, confirmed.get(name)) for name in bridgeroot.name_check(False))
                                record.update(pending_warnings=[], warning_authors={}, warning_commits={},
                                              warning_base=None, first_run=False, warning_changes={},
                                              author_pending={}, author_base=None, status_warnings={})
                            else:
                                # Commit also advanced during ack: defer warning diff to next scan from live_record.
                                live_record["scan_incomplete"] = True
                                continue
                        live["repos"][group] = record
                    # Letters are analysed before this scan checks status files: use the previous result.
                    snapshot = Snapshot(git, pin, reviewed_letters(state["handled"], group, state["shown"]),
                                        statuscheck.safe_blob(prior_status, f"{repo['me']}.md"), root,
                                        state.get("send_receipts", {}).get(group, {}).values())
                    if repo.get("scope") != "bridge" and repo["me"] not in snapshot.roster:
                        raise ValueError("配置中的本机用户不在成员名单")
                    # Who has muted the group, in effect as of this commit (refresh_muted writes it when the scan is
                    # through): another member's mute waits for review, an unmute does not.
                    muted_now = effective_muted(snapshot.contracts, state.get("muted", {}).get(group),
                                                _roster_pending(record.get("pending_warnings", ()), root))
                    members = Membership(snapshot.contracts, muted=muted_now)
                    # Muted here: the letters in the inbox now (quiet_names) are never queued, so never reminded of,
                    # not even once unmuted, ticked by another member meanwhile (design §4.4). Gone from the inbox,
                    # a name goes from the list too.
                    letter_names = {name for name in snapshot.inbox if name.endswith(".md")}
                    quiet = letter_names.intersection(state.get("quiet_names", {}).get(group) or ())
                    if repo["me"] in members.muted:
                        quiet = letter_names
                    allowed = analysis_allowed(repo, record)
                    # Unread on this device only (Store.mark_unread_here): its receipt is ticked on the remote, and it
                    # waits all the same, also once moved to archive/ (critic M2).
                    local = set(state.get("local_unread", {}))
                    # An ignored letter keeps its queue item, to be unignored: settled below like the others, so one
                    # read elsewhere meanwhile leaves the queue (still ignored), one still unread stays.
                    for kept in store.kept_items(group):
                        previous.setdefault(kept["filename"], kept)
                    for name, raw, parsed, digest, oid in snapshot.letters(config["max_letter_bytes"]):
                        if raw is None:
                            store.log(f"格式错误：{parsed.reason}", group, name)  # i18n: log
                        invalid = isinstance(parsed, FormatError)
                        addressed = repo["me"] in (raw or "") if invalid else parsed.receipts.get(repo["me"]) is False
                        addressed = addressed and repo["me"] in snapshot.active
                        if invalid and not addressed:
                            if name in previous:
                                store.remove_stale(previous.pop(name))
                            continue
                        key = store.key(group, name, digest)
                        addressed = addressed or key in local
                        # Not popped when not addressed: what stays in previous is read elsewhere (below).
                        if not addressed:
                            continue
                        if name in quiet and not invalid and key not in local:
                            # Not one to remind of (quiet): taken out of the queue (one there from before muting goes,
                            # as the mute card says), and not as read either (not handled, not background for the AI).
                            # One ignored keeps its item, to be unignored. Marked as unread here, it waits as asked.
                            old = previous.pop(name, None)
                            if old and state["handled"].get(store.item_key(old)) != "ignored":
                                store.remove_stale(old)
                            continue
                        # Popped before the handled check (critic M5): a handled letter whose queue item is kept
                        # (ignored) still waits for me, and is not taken as read elsewhere below.
                        old = previous.pop(name, {})
                        if state["handled"].get(key) not in (None, "read_elsewhere") and key not in handoffs:
                            if (state["handled"][key] == "ignored" and old and store.item_key(old) == key
                                    and old.get("blob_id") != oid):
                                store.refresh_kept(old, pin, oid, raw)
                            elif old and store.item_key(old) != key and store.item_key(old) not in state["handled"]:
                                previous[name] = old   # another version, waiting: settled below as before
                            continue
                        if old and store.item_key(old) != key and store.item_key(old) in local:
                            # Unread here was another version's: this one waits as any letter does, its receipt
                            # unticked on the remote (marking it as read pushes it); that one is read here again.
                            store.mark_read_here(store.item_key(old))
                            store.drop_handoff(old)   # as put does for a version that is replaced
                            local.discard(store.item_key(old))
                        same = old.get("fingerprint") == digest and bool(old.get("format_error")) == invalid
                        cached = same and analysis_cache_matches(old, repo["me"], lang)
                        item = dict(repo=group, filename=name, pinned=pin, raw=raw, fingerprint=digest, blob_id=oid,
                                    parsed=None if invalid else dict(
                                        sender=parsed.sender, to=parsed.to, type=parsed.type, body=parsed.body,
                                        departed=parsed.sender in snapshot.departed,
                                        active_to=[n for n in parsed.to if n not in members.skip]),
                                    format_error=parsed.reason if invalid else None,
                                    analysis_version=SCHEMA_VERSION, analysis_language=lang, analysis_me=repo["me"],
                                    analysis_backend=old.get("analysis_backend", "claude") if cached else None,
                                    analysis=old.get("analysis") if cached else None,
                                    analysis_error=old.get("analysis_error") if cached else None)
                        due = not invalid and (not cached or old.get("analysis_pending", False))
                        if not invalid and no_ai and item["analysis"] is None:
                            # The queue stays eligible after opt-in, including old failed attempts.
                            item.update(analysis_backend="none", analysis_error=None)
                            due = True
                        if not no_ai and allowed and due and _may_analyze(budget, config):
                            due = analyze_item(item, snapshot)
                        if same and item["analysis"] is None:
                            risk = prior_risk(old, repo["me"])
                            if risk:
                                item["prior_risk"] = risk
                                due = True
                        item["analysis_pending"] = due
                        if store.put(item):
                            store.log("交接超过 24 小时仍未勾选回执，重新提醒", group, name)  # i18n: log
                        elif not same:
                            store.log("格式错误待审" if invalid else "新信待审", group, name)  # i18n: log
                    # 剩下的是本提交中已读、不再寄给我，或已移出 inbox 的信件。
                    for old in previous.values():
                        if store.item_key(old) in local:
                            # Unread here only, and moved to archive/ (the last reader ticked it): it waits on, at this
                            # commit. Gone from both, or replaced by a version read on the remote: nothing is left to
                            # read, it is read here again.
                            if old["filename"] in snapshot.archive:
                                item = dict(old, pinned=pin, blob_id=None)
                                # It keeps its analysis. One made by an older version or in another language is
                                # redone, as an inbox letter's is.
                                due = not old.get("format_error") and (
                                    old.get("analysis_pending") or not analysis_cache_matches(old, repo["me"], lang))
                                if due:
                                    item.update(analysis_version=SCHEMA_VERSION, analysis_language=lang,
                                                analysis_me=repo["me"], analysis=None, analysis_error=None)
                                    if not no_ai and allowed and _may_analyze(budget, config):
                                        due = analyze_item(item, snapshot) or (
                                            item["analysis"] is None and bool(item.get("prior_risk")))
                                    if item["analysis"]:
                                        item.pop("prior_risk", None)
                                store.put(dict(item, analysis_pending=bool(due)))
                            else:
                                store.mark_read_here(store.item_key(old))
                            continue
                        store.finish(old, "read_elsewhere")
                    # Inspect members' status files (status/<member>.md) via the same
                    # tool-free analysis channel; suspicious files enter pending_warnings.
                    checked_status = {}
                    suspicious_status = []
                    status_pending = False
                    for sname, ssize, soid in statuscheck.other_status_files(git, pin, repo["me"], snapshot.roster,
                                                                             root):
                        prev_entry = statuscheck.current_entry(prior_status, sname, soid)
                        if prev_entry and not prev_entry.get("error"):
                            checked_status[sname] = prev_entry
                            continue
                        if not retry_status and 0 < prev_entry.get("retry_at", 0) - time.time() <= STATUS_RETRY_MAX:
                            checked_status[sname] = prev_entry
                            continue
                        identity = {"version": statuscheck.CHECK_VERSION, "blob_id": soid, "sha": pin}
                        if ssize > config["max_letter_bytes"]:
                            checked_status[sname] = identity | statuscheck.oversize_result(config["max_letter_bytes"])
                            take_back(queued)
                            suspicious_status.append(sname)
                            continue
                        if not no_ai and (not allowed or not _may_analyze(budget, config)):
                            if prev_entry:
                                checked_status[sname] = prev_entry
                            status_pending = True
                            continue
                        lock.refresh()
                        if not no_ai:
                            budget -= 1
                        sdata = git.run("cat-file", "blob", soid).stdout
                        try:
                            sraw = sdata.decode("utf-8")
                        except UnicodeDecodeError:
                            checked_status[sname] = {
                                **identity, "safe": False,
                                "risk_level": "high", "summary": statuscheck.NOT_UTF8,
                            }
                            take_back(queued)
                            suspicious_status.append(sname)
                            continue
                        if no_ai or _quitting():
                            # UTF-8 and size checks still apply. Never certify an unchecked file.
                            status_pending = True
                            continue
                        try:
                            sresult, serror = status_analyzer(sraw, config)
                        except Exception as error:
                            sresult, serror = None, str(error) or type(error).__name__
                        lock.refresh()
                        if serror or not isinstance(sresult, dict):
                            delay = min(STATUS_RETRY_MAX, max(STATUS_RETRY_FIRST, 2 * prev_entry.get("retry_delay", 0)))
                            checked_status[sname] = {**identity, "error": True, "safe": False,
                                                     "backend": backends.selection(config, store.data)[0],
                                                     "retry_delay": delay, "retry_at": time.time() + delay}
                            store.log(f"状态文件检查失败：{serror}", group, sname)  # i18n: log
                            continue
                        ai_answered()
                        safe = statuscheck.is_safe(sresult)
                        checked_status[sname] = {
                            **identity, "safe": safe,
                            "risk_level": sresult.get("risk_level", "high"),
                            "summary": sresult.get("summary", ""), "reason": sresult.get("reason", ""),
                        }
                        if not safe:
                            take_back(queued)
                            suspicious_status.append(sname)
                            store.log("状态文件存在可疑内容", group, sname)  # i18n: log
                    failed_checks = [entry for entry in checked_status.values() if entry.get("error")]
                    # One whose wait ended after its turn here (ai_answered) is made by the next scan.
                    status_pending = status_pending or any("retry_at" not in entry for entry in failed_checks)
                    arrived = _arrived(git, record.get("checked_sha"), pin, snapshot.inbox, root)
                    with store.edit() as live:
                        if arrived:
                            live.setdefault("activity_at", {})[group] = time.time()
                        _retire_published(live, group, published)
                        forget_own(live, group, observed_own)
                        # Who has muted the group changed while this scan ran: this device's own mute or unmute was
                        # pushed (bridgeadmin.mute) or a review acknowledged (ack), on a roster newer than this
                        # scan's or as reviewed now. That stays (not refresh_muted below); muted here now, what this
                        # scan queued meanwhile leaves the queue, as the push took out what waited then.
                        meanwhile = (live.get("muted") or {}).get(group) != (state.get("muted") or {}).get(group)
                        if meanwhile and muted_here(live, group, repo["me"]):
                            quiet = quiet | letter_names
                            store.drop_quiet(live, group, quiet)
                        if quiet:
                            live.setdefault("quiet_names", {})[group] = sorted(quiet)
                        else:
                            live.get("quiet_names", {}).pop(group, None)
                        live_repo = live["repos"][group]
                        live_repo["inbox_oids"] = {name: oid for name, (mode, _, oid) in snapshot.inbox.items()
                                                  if mode in (b"100644", b"100755")}
                        live_repo["checked_sha"] = pin
                        live_repo.pop("checked_inputs", None)
                        live_repo["checked_status"] = checked_status
                        live_repo["status_pending"] = status_pending or bool(failed_checks)
                        if failed_checks and not status_pending:
                            live_repo["status_retry_at"] = min(entry["retry_at"] for entry in failed_checks)
                        live_repo.pop("scan_incomplete", None)
                        if handoffs:
                            live_repo["handoffs_checked_at"] = checked_at
                        if suspicious_status:
                            pw = live_repo.setdefault("pending_warnings", [])
                            for sname in suspicious_status:
                                spath = f"{bridgeroot.paths(root).status}/{sname}"
                                result = checked_status[sname]
                                live_repo.setdefault("status_warnings", {})[spath] = {
                                    key: result.get(key, "") for key in ("summary", "reason")}
                                if spath not in pw:
                                    pw.append(spath)
                        if inputs["scope"] == "bridge":
                            if changes.first_run(live_repo):
                                live_repo["first_members"] = sorted(snapshot.roster)
                            elif not live_repo["pending_warnings"] and live_repo.get("approved_sha") != pin:
                                from .groupadmin import update_copy
                                update_copy(store, group, inputs, pin)
                                live_repo["approved_sha"] = pin
                        # A review acknowledged meanwhile counts (scan.ack cleared its warning); one that changed who is
                        # muted wrote that already (meanwhile).
                        if not meanwhile:
                            refresh_muted(live, group, snapshot.contracts,
                                          _roster_pending(live_repo.get("pending_warnings", ()), root))
                        target = live_repo.pop("pending_upgrade_notice", None)
                        if target and not live_repo["pending_warnings"]:
                            params = dict(label=group_label(repo, groupinfo.of(live, group)), version=target)
                            notices.add(store, live, repo, "update", i18n.t("api_notice_protocol_updated", "zh", **params),
                                        text_key="api_notice_protocol_updated", params=params)
                    record["checked_sha"] = pin
                    record["checked_status"] = checked_status
                    groupinfo.refresh(store, group, repo, git)   # GROUP.md at the commit reviewed now
                    discovery.note(store, group, git, pin, state)   # the repository's other groups, to be joined
                    _resolve_authors(config, repo, store, record, gh_runner, lock.refresh)
                    if not allowed:
                        continue
                    change_budget = _analyze_changes(store, group, record, config, change_budget,
                                                     change_analyzer, lock.refresh)
                    owed = _budgeted("mention", owed_mentions(store.read(), store, repo))
                    if not _quitting():
                        retry_mentions(config, repo, store, git, pin, gh_runner, owed, refresh=lock.refresh)
                    store.log("扫描完成", group)  # i18n: log
                    if not _quitting() and bridgeupgrade.auto_upgrade(group_config, store, repo, gh_runner):
                        tips.clear()
                except LockBusy:
                    raise
                except Exception as error:
                    lock.refresh()
                    reason = _scan_reason(error)
                    category = _hook("classify", error, default="other")
                    with store.edit() as live:
                        failed = live["repos"].setdefault(group, {})
                        if previous_error is None:
                            previous_error = (failed.get("scan_category"), failed.get("scan_error"))
                        failed.update(scan_error=reason[:300], scan_category=category)
                    _hook("repo_error", group, error, reason=reason, behind=partial(_behind, git, repo, record))
                    # Stored in Chinese in health.json, one line per failure, and shown on the status line when
                    # the run failed. A catalog template (GitHub owner/name keys) lets each line be translated
                    # where it is shown, the group's error with it.
                    failures.append(f"{group}：{reason}")
                    if previous_error != (category, reason[:300]):
                        store.log_event("扫描失败", repo=group, category=category, reason=reason[:200])  # i18n: log
            if store.read().get("devices") and not _quitting():
                from . import devices
                try:
                    devices.sync(config, store, gh_runner, analyzer=analyzer, budget=budget, refresh=lock.refresh)
                    _hook("devices_synced")
                except LockBusy:
                    pass
                except Exception as error:
                    failures.append("设备同步失败，请检查设备状态")
                    store.log_event("设备同步失败", error=str(error)[:300] or type(error).__name__)  # i18n: log
            _hook("repos_done")
            if migrating and not failures:
                lock.refresh()
                with store.edit() as state:
                    state["version"] = STATE_VERSION
            try:
                from .handoff import remind, settle_sessions
                settle_sessions(store, config, config_path=config_path)   # what running sessions took in, or did not
                remind(store, config["repos"])   # a letter handed off a day ago and still not marked as read
            except (OSError, ValueError):
                pass   # a reminder never stops the scan; the next one tries again
            if not _quitting():
                from . import autohandoff
                try:
                    autohandoff.run(store, config, group_config, gh_runner, may=_may, refresh=lock.refresh)
                except LockBusy:
                    raise
                except Exception as error:   # the letters wait for a click, or for the next scan
                    store.log_event("自动交给 AI 失败", error=str(error)[:300] or type(error).__name__)  # i18n: log
            _hook("note_summary", partial(_summary, store, config["repos"], no_ai=no_ai))
            if not _quitting():   # what is new is shown at the next start: nothing is noted as shown here
                maybe_launch_ui(store, config["repos"], launch, config)
    except LockBusy:
        _hook("note_busy")
        return []
    except TimeoutError as error:
        # 共享锁超时也可能发生在迁移、记录仓库错误或启动提醒时。不要再尝试写同一把锁保护的日志。
        _hook("note_failure", "run", error)
        return failures + [str(error)]
    # 信件扫描和提醒已完成并释放 scan.lock。慢速 GitHub 查询只占用所属群的发送锁。
    from . import hooks, updates
    from .invites import follow_up
    try:
        hooks.tell(locations.root_of_data(store.data), store)   # the first global AI files written since the last one
    except (OSError, ValueError, RuntimeError):
        pass   # the next scan tries again
    try:
        if not _quitting():
            updates.check(store, config)
    except (OSError, ValueError, LockBusy):
        pass  # Optional update checks never block group queries.
    asked = {}   # the groups of one repository ask GitHub once (invites.follow_up)
    for repo in repos:
        if repo.get("github") and not _quitting():
            try:
                follow_up(config_path or locations.config_path(locations.root_of_data(store.data)), config, repo,
                          store, gh_runner, shared=asked)
            except Exception as error:
                try:
                    store.log(f"群组查询失败：{error}", repo["key"])  # i18n: log
                except TimeoutError as log_error:
                    failures.append(f"{repo['key']}：群组查询失败：{error}；日志写入失败：{log_error}")
    if not _quitting():
        try:
            discovery.daily(config, store, locations.root_of_config(group_config))
        except (OSError, ValueError):
            pass   # only a list of what could be joined; the next scan looks again
    return failures


def group_head(repo):
    """What opens a group's part of a session report: the user's own name for it or the default one, never that of its
    GROUP.md (groups.group_label), and its key."""
    return f"[{group_label(repo)} · {group_key(repo)}]"


def group_report(config, repo, store, banners, *, borrowed=False, gh_runner=None):
    """session_report as one group's part of the report of a folder that several groups, or a group other than its
    repository's default one, work in: opened by group_head, without the steps for device cards (they are the same
    for every group: the caller adds them once), and in one line for a group the user has muted. A warning of the wall,
    a muted group's too, is added to banners instead: the caller says those of all groups before the parts, so that a
    report cut for its length (main.REPORT_MAX) keeps them. borrowed: the folder is another project's
    (groupadmin.borrowed), which its session is told not to put the group's letters in, also before the first scan;
    not of a muted group."""
    report = session_report(config, repo, store, gh_runner=gh_runner, part=True, borrowed=borrowed, banners=banners)
    return group_head(repo) + " " + report.removeprefix("[bridge] ")


def session_report(config, repo, store, *, gh_runner=None, part=False, borrowed=False, banners=None):
    git = Git(repo["path"])
    fetch_note = ""
    try:
        git.fetch(repo["branch"])
    except (OSError, GitError):
        fetch_note = "本次未能核对远端。"  # i18n: cli
    try:
        report = _snapshot_report(config, repo, store, git, gh_runner, part, borrowed, banners)
    except (OSError, RuntimeError, ValueError) as error:
        if fetch_note:
            error.warning_banner = fetch_note + getattr(error, "warning_banner", "")
        raise
    joint = " " if part and "\n" not in report else "\n[bridge] "   # a part of one line stays one
    return report + (joint + fetch_note if fetch_note else "")


def _snapshot_report(config, repo, store, git, gh_runner, part=False, borrowed=False, banners=None):
    from .handoff import card_instructions, read_with_git, send_steps, verification_steps
    from . import groupadmin, repoinfo
    lang = i18n.current(store.data)
    backend, warning = backends.selection(config, store.data)
    mode = backends.label(backend, lang, config)
    elsewhere = "\n[bridge] " + i18n.t("session_borrowed", lang) if borrowed else ""
    pin = git.pin(repo["branch"], optional=True)
    if not pin:
        return f"[bridge] {mode} " + i18n.t("session_scan", lang) + elsewhere
    local = store.read()
    previous = changes.scoped_record(local["repos"].get(group_key(repo), {}), repo)
    root = bridgeroot.bridge_root(repo)
    banner = warning_line(group_key(repo), previous.get("warning_base"), previous.get("last_sha"),
                          previous.get("pending_warnings", []), root, previous.get("warning_changes"))
    warnings, _, _ = warnings_since(git, previous, pin, config, repo, gh_runner, include_pending=False,
                                    subgroups_hidden=bridgeroot.subgroups_hidden(store, group_key(repo), repo),
                                    own_commits=_own_commits(local, group_key(repo)))
    observed = warning_line(group_key(repo), previous.get("last_sha"), pin, warnings, root)
    if observed:
        banner = (banner + "\n" + observed + i18n.t("session_recheck", lang)).lstrip()  # i18n: cli
    bridge = repo.get("scope") == "bridge"
    if bridge:
        folder = str(reviewed_copy(repo))
        pin = previous.get("approved_sha") or checked_sha(previous)
        if not pin:
            own = not groupadmin.managed_clone(store, group_key(repo), repo)
            steps = (i18n.t("session_scan", lang),
                     i18n.t("session_own_clone_wait" if own else "session_bridge_wait", lang, folder=folder),
                     i18n.t("session_send", lang), *(() if part else (card_instructions(lang),)))
            return f"[bridge] {mode} " + " ".join(steps) + elsewhere
    me = repo["me"]
    try:
        snapshot = Snapshot(git, pin, root=root)
        if not bridge and me not in snapshot.roster:
            raise ValueError("配置中的本机用户不在成员名单")
    except (GitError, ValueError) as e:
        if banner:
            error = ValueError(banner)
            error.warning_banner = banner
            raise error from e
        raise
    unread = errors = 0
    for _, raw, parsed, _, _ in snapshot.letters(config["max_letter_bytes"]):
        if isinstance(parsed, FormatError):
            errors += raw is None or me in raw
        else:
            unread += me in snapshot.active and parsed.receipts.get(me) is False
    report = "[bridge] " + i18n.t("session_inbox", lang, me=me, unread=unread, errors=errors,
                                   label=mode)
    members = membership(local, group_key(repo), snapshot.contracts)
    if part and me in members.muted:
        report = "[bridge] " + i18n.t("session_muted_part", lang, me=me, unread=unread)
        if errors:
            report += " " + i18n.t("session_muted_errors", lang, errors=errors)
        if banner:
            banners.append(banner)
        return report
    report += elsewhere
    if me in members.muted:
        report += "\n[bridge] " + i18n.t("session_muted_self", lang)
    others = [name for name in members.names if name in members.muted and name != me]
    if others:
        report += "\n[bridge] " + i18n.t("session_muted_others", lang, names=", ".join(others))
    if repoinfo.exposure(local, repo.get("github")) == repoinfo.PUBLIC:
        report += "\n[bridge] " + i18n.t("session_public", lang)
    checked = checked_sha(previous)
    if bridge:
        approved = previous.get("approved_sha")
        own = not groupadmin.managed_clone(store, group_key(repo), repo)   # its files may not have been reviewed
        if approved and own:
            rules = read_with_git(repo, f"{approved}:{bridgeroot.paths(root).protocol}")
            say = i18n.t("session_own_clone", lang, pin=approved, folder=folder, command=rules)
        elif approved:
            say = i18n.t("session_bridge", lang, pin=approved, folder=folder)
        else:
            say = i18n.t("session_own_clone_wait" if own else "session_bridge_wait", lang, folder=folder)
        report += "\n[bridge] " + say
        report += " " + i18n.t("session_send", lang)
    elif isinstance(checked, str) and re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", checked):
        report += "\n[bridge] " + i18n.t("session_checked", lang, pin=checked)
    else:
        report += "\n[bridge] " + i18n.t("session_scan", lang)
    report += "\n[bridge] " + verification_steps(repo, lang)
    if warning:
        report += "\n[bridge] " + warning
    status_issues = statuscheck.status_issues(git, pin, me, snapshot.roster, previous.get("checked_status"), root)
    issues = Counter(status_issues.values())
    for reason, message in (("error", "状态文件检查失败，先不要读"), ("unsafe", "状态文件内容可疑，先不要读"),  # i18n: cli
                            ("pending", "状态文件尚未通过安全墙检查，先不要读")):  # i18n: cli
        if issues[reason]:
            report += f"\n[bridge] {message}（{issues[reason]} 个，提交 {pin}）。"  # i18n: cli
    if banner and part:
        banners.append(banner)
    elif banner:
        report += "\n[bridge] " + banner
    return report + "\n[bridge] " + send_steps(repo, lang, card=not part)


def _local_identity_warning(settings_file, me):
    """The warning when the BRIDGE_ME of a group's settings (hooks.settings_path: the working folder's, where Dot
    Bridge writes it) is not the group's me; names compared as farewell.check_identity compares them."""
    if settings_file is None:
        return None
    folder = settings_file.parent.parent.resolve()
    try:
        path = settings_file.resolve(strict=True)
    except FileNotFoundError:
        return None
    if not path.is_relative_to(folder) or not path.is_file():
        raise ValueError("设置文件必须是仓库内的普通文件")  # i18n: cli
    settings = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(settings, dict) or not isinstance(settings.get("env", {}), dict):
        raise ValueError("设置及其 env 字段必须是 JSON 对象")  # i18n: cli
    env = settings.get("env", {})
    if "BRIDGE_ME" in env and (not isinstance(env["BRIDGE_ME"], str)
                               or env["BRIDGE_ME"].strip().casefold() != me.casefold()):
        return f"警告：.claude/settings.local.json 中的 env.BRIDGE_ME 与配置中的 me（{me}）不一致"  # i18n: cli
    return None


def selftest(config, data=None):
    lines = []
    good = True
    for repo in config["repos"]:
        label = group_key(repo)
        git = Git(repo["path"])
        try:
            git.fetch(repo["branch"], dry_run=True)
            lines.append(f"[{label}] fetch 连通性：通过（只读试运行）")  # i18n: cli
        except (OSError, GitError):
            lines.append(f"[{label}] fetch 连通性：失败。")  # i18n: cli
            good = False
        try:
            pin = git.pin(repo["branch"])
            snapshot = Snapshot(git, pin, root=bridgeroot.bridge_root(repo))
            errors = 0
            total = 0
            for _, _, parsed, _, _ in snapshot.letters(config["max_letter_bytes"]):
                total += 1
                if isinstance(parsed, FormatError):
                    errors += 1
            lines.append(f"[{label}] origin/{repo['branch']} {pin}：成员 {len(snapshot.roster)} 人，"  # i18n: cli
                         f"inbox {total} 封，合格 {total-errors} 封，格式错误 {errors} 封。具体内容请在审核窗口查看。")
            if repo.get("scope") == "bridge" and repo["me"] not in snapshot.active:
                lines.append(f"[{label}] 本人尚未加入成员名单")  # i18n: cli
            elif repo["me"] not in snapshot.roster:
                lines.append(f"[{label}] 本机用户不在成员名单")  # i18n: cli
                good = False
        except (OSError, RuntimeError, ValueError):
            lines.append(f"[{label}] 读取快照失败。具体内容请在审核窗口查看。")  # i18n: cli
            good = False
        try:
            from .hooks import settings_path
            warning = _local_identity_warning(settings_path(repo), repo["me"])
            if warning:
                lines.append(f"[{label}] {warning}")
        except (OSError, RuntimeError, ValueError):
            lines.append(f"[{label}] 读取 .claude/settings.local.json 失败。")  # i18n: cli
            good = False
    return _runtime_checks(config, data, lines, good)


def install_selftest(config, store, lang="zh"):
    """An upgrade may be offline. Never fetch or substitute an unreviewed tip for a group's approval.
    The installer shows these lines, so they are in its language."""
    import sys

    def say(key, **fields):
        return i18n.t("install_check_" + key, lang, **fields)

    lines = [say("python", version=sys.version.split()[0], path=sys.executable)]
    good = locations.runs_here(locations.root_of_data(store.data))   # a portable install's Python, else its venv's
    lines.append(say("venv_ok" if good else "venv_other"))
    try:
        gh, _ = gh_command(config, None, timeout=20)
        lines.append(say("gh", path=gh))
    except OSError as error:
        # On a clean machine the setup wizard provisions gh after bootstrap.
        # A configured path, refused executable or existing group must still fail.
        if (isinstance(error, FileNotFoundError) and not config["repos"] and "gh_path" not in config):
            lines.append(say("gh_missing"))
        else:
            lines.append(say("gh_failed", detail=i18n.diagnostic(str(error), lang)))
            good = False

    repos = config["repos"]
    records = store.read()["repos"] if repos else {}
    # Before the first scan migrates legacy keys, an unambiguous name can still identify a group.
    aliases = Counter(alias for repo in repos for alias in {group_key(repo), repo.get("name")})
    for repo in repos:
        key = group_key(repo)
        name = repo.get("name")
        record = records.get(key)
        if record is None and name and aliases[name] == 1:
            record = records.get(name)
        record = record or {}
        sha = record.get("approved_sha")
        inputs = record.get("scan_inputs", {})
        if (not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", sha)
                or any(inputs[field] != repo.get(field) for field in ("path", "branch", "github", "scope")
                       if field in inputs)):
            lines.append(say("no_baseline", group=key))
            continue
        try:
            contracts = (Git(repo["path"], create_hooks=False)
                         .contracts(sha, bridgeroot.bridge_root(repo)).decode("utf-8"))
            lines.append(say("member" if repo["me"] in Membership(contracts).active else "not_member", group=key,
                             sha=sha))
        except (OSError, RuntimeError, ValueError):
            lines.append(say("roster_unreadable", group=key))
    return _runtime_checks(config, store.data, lines, good, installing=True, lang=lang)


def _runtime_checks(config, data, lines, good, *, installing=False, lang="zh"):
    def say(key, **fields):
        return i18n.t("install_check_" + key, lang, **fields)

    backend, _ = backends.selection(config, data)
    if installing:   # the backend config.json is being installed with, not yet a choice of the user's (mode)
        backend = config.get("ai_backend", backend)
    if installing and backends.apibackends.is_entry_id(backend):
        # API credentials belong to the wizard. Never probe a vault at install time.
        lines.append(say("backend_later", backend=backend))
    elif installing and backend in backends.LABELS:
        try:
            command = backends.command_prefix(config, backend)
            lines.append(say("path", label=backends.LABELS[backend], path=" + ".join(command)))
        except ValueError as error:
            if (isinstance(error.__cause__, FileNotFoundError) and not config["repos"]
                    and backend + "_path" not in config):
                lines.append(say("backend_missing", backend=backend))
            else:
                lines.append(i18n.diagnostic(str(error), lang))
                good = False
    else:
        option = backends.option(config, backend, lang=lang if installing else i18n.current(data))
        good = good and option["available"]
        lines.append(option["label"] if backend == "none" else say("path", label=option["label"], path=option["detail"]))
    try:
        import webview
    except (ImportError, OSError) as error:
        lines.append(say("webview_failed", detail=error))
        good = False
    else:
        lines.append(say("webview_ok"))
    return lines, bool(good)


# ---- swall.health 的钩子----
# 没有当前运行（测试、别的命令）、health 导入失败或钩子出错时，钩子什么都不做：放行、原样返回、不记录。
# 钩子绝不往扫描里抛错，也不改变扫描交付的信件、告警、@ 提醒和审核窗口。

def _hook(name, *args, default=None, **kwargs):
    """调 swall.health 的钩子 name。health 不能用、没有这个钩子、钩子出错或返回的类型不对时返回 default。"""
    try:
        if name == "order_repos":
            repos = args[0]
            result = getattr(health, name)(copy.deepcopy(repos))
            if result == repos:
                return repos
            remaining = list(repos)
            if not isinstance(result, list) or len(result) != len(remaining):
                raise ValueError("仓库排列不完整")  # i18n: log
            for repo in result:
                remaining.remove(repo)
        else:
            result = getattr(health, name)(*args, **kwargs)
        if default is None or type(result) is type(default):
            return result
    except Exception:
        pass
    try:
        health.hook_failed(name)
    except Exception:
        pass
    return default


def _may(step, seconds=None, *, network=False):
    """时间预算放不放行这一步；不放行的留给下一次扫描。Dot Bridge 途中退出了也不放行。"""
    return _hook("allows", step, seconds, network=network, default=True)


def _quitting():
    """Dot Bridge 在这次扫描途中退出了：不再收发、不弹窗，剩下的留给下次打开。"""
    return _hook("quitting", default=False)


def _budgeted(step, items):
    """逐个交出 items，每个之前看一次时间预算，放不下就停；剩下的留在状态里，下一次扫描再做。

    按真用掉的时间算：立刻跳过的（例如提交不在分支上的 @ 提醒）不占预算，排在它们后面的照样轮得到。"""
    for item in items:
        if not _may(step):
            return
        yield item


def _may_analyze(budget, config):
    """这封信这次分析吗：每次扫描的分析次数和时间预算都放得下才分析。

    次数（max_analyses_per_scan）用完时记在正在扫的仓库上（设为 0 暂停分析时不记）；没分析的信照常进队列，
    留在 analysis_pending，下一次扫描接着分析。"""
    if budget <= 0:
        if config["max_analyses_per_scan"] > 0:
            _hook("note_cut", "analysis_count")
        return False
    return _may("analysis", config.get("analysis_timeout_sec"))


def _refreshing(sleep, refresh):
    """拉取重试之间的等待前后都刷新 scan.lock（四次拉取最长 780 秒，比锁的 600 秒过期还长）。

    LockBusy 照常抛出。只在记录安全墙状态的运行里生效；测试和别的调用方的扫描照旧。"""
    if _hook("current") is None:
        return sleep

    def refreshed(seconds):
        refresh()
        sleep(seconds)
        refresh()
    return refreshed


def _behind(git, repo, record):
    """本地跟踪分支有提交，安全墙尚未完成该提交的信件核对。"""
    try:
        if git is None or not record or not record.get("last_sha"):
            return False
        local = git.pin(repo["branch"], optional=True)
        return local is not None and local != checked_sha(record)
    except Exception:
        return False


def _analyze_changes(store, group, record, config, budget, analyzer, refresh):
    """changes.analyze_pending，只做时间预算放得下的几次解读；没做的留在 pending，下一次接着做。返回剩下的次数。"""
    if not budget:
        return budget
    try:
        waiting = sum(1 for entry in record.get("warning_changes", {}).values()
                      if entry.get("explain_status") == "pending")
        waiting += int(bool(record.get("merge_pending")))
        needed = min(budget, waiting)
        fit = _hook("slots", "changes", needed, config.get("analysis_timeout_sec"), default=needed)
        cap = budget if fit >= needed else max(0, fit)
    except Exception:
        cap = budget

    class Cancelled(Exception):
        pass

    def checked(*args, **kwargs):
        if _quitting():
            raise Cancelled
        return analyzer(*args, **kwargs)

    try:
        callback = checked if _hook("current") is not None else analyzer
        left = changes.analyze_pending(store, group, record, config, cap, callback, refresh)
    except Cancelled:
        return budget
    return budget - (cap - left)


def _summary(store, repos, *, no_ai=False):
    """结束前的待审数和提示，一次 snapshot 算出（不靠 maybe_launch_ui：审核窗口开着时它提前返回，m8）。出错时 None。"""
    try:
        state, pending = store.snapshot()
        errors = [] if no_ai else [item for item in pending if item.get("analysis_error")]
        letters, warnings = review_count(state, pending, [group_key(repo) for repo in repos])
        explain = sum(1 for repo in repos
                      for entry in state["repos"].get(group_key(repo), {}).get("warning_changes", {}).values()
                      if entry.get("explain_status") == "error")
        given, read = handed_keys(state), queued_reads(state)
        return {"attention": {"letters": letters, "warnings": warnings,
                              # Handed off by the user and still not marked as read.
                              "handed_off": sum(1 for item in pending if store.item_key(item) in given - read)},
                "notes": {"analysis_errors": len(errors),
                          "analysis_error_text": str(errors[0]["analysis_error"])[:200] if errors else None,
                          "analysis_waiting": 0 if no_ai else sum(1 for item in pending if item.get("analysis_pending")),
                          "explain_errors": explain,
                          "status_errors": sum(1 for repo in repos for entry in
                                               state["repos"].get(group_key(repo), {}).get("checked_status", {}).values()
                                               if entry.get("error")),
                          "mention_failures": sum(1 for repo in repos for _ in owed_mentions(state, store, repo))}}
    except Exception:
        return None
