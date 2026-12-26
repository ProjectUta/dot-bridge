"""本地审核窗口。JS 传来的标识只用于匹配当前队列或告警。"""
from contextlib import ExitStack, suppress
from datetime import date, datetime, timedelta
from functools import lru_cache, partial, wraps
from inspect import signature
from pathlib import Path
import base64
import hashlib
import json
import os
import re
from string import Formatter
import struct
import sys
from threading import Event, Lock, Thread, Timer
import time
import uuid
import webbrowser

from . import backends, changes, desktop, gitio, health, history, i18n, notices, outbox, placement, richtext, setupapi
from . import device_attachments, device_files, device_staging, hooks, private_dir
from .dock import PAGE_HOLDS, DockState
from .groups import analysis_allowed, group_github, group_key, group_label
from .remove_portable import rmtree, unlink
from .migration import migrate
from .gitio import checked_sha
from .desktop import dark_mode
from .presentation import Card
from .analyze import MAX_TRANSLATION, cached_analysis, prior_risk
from .clientapi import CLIENT_METHODS, CLOSE_ACTIONS, SETUP_METHODS, ClientApi
from . import handoff, session_inbox
from . import settings as prefs
from .handoff import available_targets, open_handoff, require_analysis, write_merged_handoff
from . import locations
from .locations import reviewed_copy
from .i18n import t
from .leaving import Leaving
from .parser import FormatError, parse_letter
from .scan import ack as acknowledge
from .send import MAX_REPLY_CHARS, deliver, inbox_url, letter_timestamp_and_title, make_preview
from .state import FileLock, LockBusy, _mutex, _plain_directory, queued_reads, quiet_keys, read_json, safe_child, write_json


_METHODS = ("get_state", "select", "send", "mark_read", "mark_read_many", "handoff_preview", "handoff_confirm",
            "handoff_sessions", "client_open_handoff_note", "client_set_device_handoff_folder", "ignore", "open_letter",
            "ack", "close", "get_change", "get_settings", "set_backend", "set_language",
            "client_window_drag", "client_window_moved", "client_drawer_pinned", "set_drawer_pinned",
            "client_drawer_minimize", "client_drawer_close", "client_chat_minimize", "client_drawer_hold") + CLIENT_METHODS
_ICON = Path(__file__).with_name("web") / "app.ico"
_ICON_DARK = _ICON.with_name("app-dark.ico")  # 深色任务栏用：描边换成浅色，不然看着小一圈
# Windows 11 任务栏在 100% 缩放下画 24 像素（其余缩放按比例）；.ico 里有手绘的 24 像素一档。
_TASKBAR_ICON_SIZE = 24
# 自己的 AppUserModelID：任务栏按它分组、显示窗口自己的图标，而不是归到 Python 名下。
_APP_ID = "ProjectUta.GroupchatSafetyWall"
_UI_OPEN_WAIT = 30  # seconds a new window process waits for the one whose windows have just been closed to end
_SCREENSHOT_LIMIT = 32 * 1024**2  # Bound the in-memory clipboard decode.


class _NoBridgeAttributes:
    # pywebview 6.2.1 falls back to dotted getattr on js_api for unregistered names.
    # All application dispatch goes through the explicit window.expose table.
    __slots__ = ()

    def __dir__(self):
        return []

    def __getattribute__(self, name):
        raise AttributeError(name)


def _string(value, maximum, lang):
    if not isinstance(value, str) or not 0 < len(value) <= maximum:
        raise ValueError(t("arg_invalid", lang))


def _write_error(error, lang):
    message = i18n.diagnostic(str(error), lang, fallback="technical_error" if isinstance(error, OSError) else None)
    return message or t("failed", lang)


def _failure(error, message):
    """A failed call's result. An error raised as i18n.coded(error, code) also gives the client its code."""
    result = {"ok": False, "error": message}
    code = getattr(error, "ui_code", None)
    if isinstance(code, str):
        result["code"] = code
    return result


def _valid_keys(keys):
    return (isinstance(keys, list) and 1 <= len(keys) <= 50
            and all(isinstance(key, str) and key for key in keys) and len(set(keys)) == len(keys))


def _batch_result(keys, errors, summary, lang):
    failed = [{"key": key, "error": errors[key]} for key in keys if key in errors]
    done = len(keys) - len(failed)
    message = t(summary, lang, done=done, failed=len(failed))
    result = {"ok": done > 0, "done": done, "failed": failed, "message": message}
    if not done:
        result["error"] = message
    return result


def _with_result_code(operation):
    """Keep existing domain codes, including errors raised through i18n.coded."""
    fallback = {
        "client_scan_now": "scan_failed", "set_tray_enabled": "tray_failed", "client_uninstall": "uninstall_failed",
        "client_search_messages": "search_failed",
        "client_add_group_check": "join_failed", "client_add_group": "join_failed",
        "client_create_bridge_preview": "join_failed", "client_create_bridge_confirm": "join_failed",
        "client_create_subgroup_preview": "join_failed", "client_create_subgroup_confirm": "join_failed",
        "client_preferences": "preferences_failed", "client_set_preferences": "preferences_failed",
    }.get(operation.__name__)
    if operation.__name__.startswith(("client_device_", "client_project", "client_devices_choose", "client_remote_",
                                      "client_devices_send", "client_devices_messages")):
        fallback = "project_failed" if operation.__name__.startswith("client_project") else "device_failed"
    if not fallback:
        return operation

    @wraps(operation)
    def coded(*args, **kwargs):
        result = operation(*args, **kwargs)
        if result.get("needs_choice"):
            code = "needs_choice"
        elif result.get("blocked"):
            code = "scan_blocked"
        elif result.get("ok") is False:
            code = fallback
        elif "path" in result and result["path"] is None:
            code = "cancelled"
        else:
            code = "ok"
        result.setdefault("code", code)
        return result
    return coded


def _write(method, *, persist=False, windows=False):
    """One write at a time, and the process does not end while one runs (Leaving). windows: the method only shows
    or puts away windows. It writes no data, so nothing that is running keeps it waiting; which windows are open
    has a lock of its own (_window_lock)."""
    parameters = signature(method)

    @wraps(method)
    def operation(self, *args, **kwargs):
        if not windows and not self._write_lock.acquire(blocking=False):
            return {"ok": False, "error": t("busy", self._lang())}
        running, ok = None, False
        try:
            try:
                parameters.bind(self, *args, **kwargs)
            except TypeError:
                return {"ok": False, "error": t("bad_args", self._lang())}
            if not windows:
                running = self._leaving.begin(method.__name__)
                if running is None:   # the windows are closed for good, only their process is still there
                    return {"ok": False, "error": t("busy", self._lang())}
            if persist and self._migration_pending:
                migrate(self._store, self._config["repos"], self._config_path)
                self._migration_pending = False
            with self._store.broadcasting():
                result = method(self, *args, **kwargs) or {"ok": True}
            ok = not isinstance(result, dict) or result.get("ok") is not False
        except Exception as error:
            return _failure(error, _write_error(error, self._lang()))
        finally:
            if running is not None:
                self._leaving.finish(running, ok=ok)
            if not windows:
                self._write_lock.release()
        if method.__name__ in ("admin_groups", "announce_preview"):
            return result
        if method.__name__ == "announce_send":
            posted = [row["group"] for row in result.get("results", []) if row["ok"]]
            if posted:
                self._refresh(groups=posted, kinds=["notices"])
        elif result.get("ok"):
            device_write = method.__name__ in ("client_devices_send", "client_devices_mark_read",
                                               "client_devices_confirm",
                                               "client_device_card_confirm", "client_device_card_continue",
                                               "client_device_file_action", "client_device_files_delete",
                                               "client_devices_start_confirm", "client_remote_change")
            if device_write or method.__name__ in ("open_device_chat", "toggle_drawer", "_toggle_requested"):
                self._device_wake.set()
                self._live_wake.set()
            if method.__name__ == "client_devices_dismiss_notice":
                self._refresh(drawer_only=True, groups=[], kinds=["devices"])
            elif device_write:
                self._refresh(groups=[], kinds=["devices"])
            elif "groups" in result:
                self._refresh(groups=result["groups"], kinds=["pending", "history"])
            elif method.__name__ in ("client_chat_focus", "open_chat", "open_device_chat", "close_chat") or (
                    method.__name__ == "_scan_open" and "group" in result):
                self._refresh(drawer_only=True, groups=[], kinds=["focus"])
            elif method.__name__ == "ack":
                self._refresh(groups=[args[0] if args else kwargs["group"]], kinds=["pending", "history"])
            elif method.__name__ == "star_topic":
                self._refresh(groups=[args[0] if args else kwargs["group"]], kinds=["history", "starred"])
            elif method.__name__ not in ("toggle_drawer", "_scan_open", "_toggle_requested"):
                self._refresh()
            if result.get("queued") and not device_write:
                self._outbox_wake.set()
        return result
    return _with_result_code(operation)


def _one_at_a_time(method):
    """While letters are handed off here, none goes on its own (handoff.sending)."""
    @wraps(method)
    def operation(self, *args, **kwargs):
        with handoff.sending(self._store):
            return method(self, *args, **kwargs)
    return operation


def _windows_only(method):
    return _write(method, windows=True)


def _persist(method):
    """首次写入持久数据时迁移；仅改变窗口焦点或选择的操作共用 UI 锁。"""
    return _write(method, persist=True)


def _read(method):
    parameters = signature(method)

    @wraps(method)
    def operation(self, *args, **kwargs):
        try:
            parameters.bind(self, *args, **kwargs)
        except TypeError:
            result = {"ok": False, "error": t("bad_args", self._lang())}
            if method.__name__ == "client_search_messages":
                result["code"] = "bad_args"
            return result
        try:
            return method(self, *args, **kwargs)
        except Exception as error:
            return _failure(error, i18n.diagnostic(str(error), self._lang()) or t("failed", self._lang()))
    return _with_result_code(operation)


def _caption(item, key, today, lang="zh"):
    name = item["filename"]
    timestamp, title = letter_timestamp_and_title(name)
    stamp = ""
    if timestamp:
        try:
            moment = datetime.strptime(timestamp, "%Y%m%d-%H%M")
            if moment.date() == today:
                stamp = moment.strftime("%H:%M")
            elif moment.date() == today - timedelta(days=1):
                stamp = t("yesterday", lang)
            else:
                stamp = moment.strftime("%m-%d")
        except ValueError:
            pass
    parsed = item.get("parsed") or {}
    return {"key": key, "sender": parsed.get("sender", t("unknown", lang)), "title": title,
            "departed": bool(parsed.get("departed")),
            "type": parsed.get("type", ""), "time": stamp,
            "format_error": i18n.diagnostic(item.get("format_error"), lang, fallback="format_error")}


def _body_text(item):
    parsed = item["parsed"]
    if "body" in parsed:
        return parsed["body"]
    # Queues written before v2 store only the header fields and the complete source.
    letter = parse_letter(item["filename"], item["raw"], {parsed["sender"], *parsed["to"]})
    if isinstance(letter, FormatError):
        return None
    return letter.body


def _translation_status(item, source, analysis, error):
    if source is None:
        return "none"
    if len(source) > MAX_TRANSLATION:
        return "too_long"
    if analysis:
        return "done" if analysis["translated_body"] else "same"
    if error and not item.get("analysis_pending"):
        return "error"
    return "pending"


def _letter_content(item, source, analysis, error, status):
    return {
        "body": [{"type": "code", "text": item["raw"]}] if source is None else richtext.parse(source),
        "translation_status": status,
        "translation_error": error if status == "error" else None,
        "translated_body": richtext.parse(analysis["translated_body"]) if status == "done" else None,
        "analysis": {k: v for k, v in analysis.items() if k not in ("translated_title", "translated_body")} if analysis else None,
    }


def _reply_all(item, repo):
    parsed = item.get("parsed")
    return bool(parsed and repo and set(parsed.get("active_to", parsed["to"])) - {repo["me"], parsed["sender"]})


class Api(ClientApi):
    def _dialog(self, kind, **options):
        window = self._chat_window if self._chat_open and self._chat_window else self._window
        self._dock.own("picker", True)   # a picker lies outside a docked sidebar: it stays out meanwhile
        try:
            return window.create_file_dialog(kind, **options)
        finally:
            self._dock.own("picker", False)

    @_read
    def client_devices_choose_folder(self, initial_path=None):
        return _choose_folder(self, initial_path, chat=True)

    @_read
    def client_device_pick_files(self):
        import webview

        selected = self._dialog(webview.FileDialog.OPEN, allow_multiple=True) or ()
        if not isinstance(selected, (tuple, list)) or not all(
                isinstance(path, str) and Path(path).is_absolute() for path in selected):
            raise ValueError(t("arg_invalid", self._lang()))
        return {"ok": True, "files": list(selected)}

    @_read
    def client_device_choose_save_path(self, default_name=""):
        import webview

        if default_name != "" and device_attachments.basename(default_name) != default_name:
            raise ValueError(device_attachments.INVALID)
        folder = device_files.save_folder(self._store, prefs.value(self._settings(), "device_save_dir"))
        folder.mkdir(exist_ok=True)
        path = self._dialog(webview.FileDialog.SAVE, directory=str(folder), save_filename=default_name)
        if not path:
            return {"path": None}
        if isinstance(path, (tuple, list)) and len(path) == 1:
            path = path[0]
        if not isinstance(path, str) or not path.isprintable() or not Path(path).is_absolute():
            raise ValueError(device_attachments.INVALID)
        return {"path": path}

    @_read
    def client_device_save_screenshot(self, name, data_url):
        # Never use the page's localized display name as a filesystem path.
        prefix = "data:image/png;base64,"
        if (not isinstance(name, str) or not isinstance(data_url, str) or not data_url.startswith(prefix)
                or len(data_url) - len(prefix) > 4 * ((_SCREENSHOT_LIMIT + 2) // 3)):
            raise ValueError(t("arg_invalid", self._lang()))
        try:
            image = base64.b64decode(data_url[len(prefix):], validate=True)
        except ValueError:
            raise ValueError(t("arg_invalid", self._lang())) from None
        if len(image) > _SCREENSHOT_LIMIT or not image.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError(t("arg_invalid", self._lang()))
        # Pending sends can outlive the window. Isolate even same-second pastes.
        directory = safe_child(self._store.data, "tmp-screenshot-" + uuid.uuid4().hex)
        private_dir.create(directory)
        path = directory / datetime.now().strftime("截图_%Y%m%d_%H%M%S.png")  # i18n: wire
        try:
            with path.open("xb") as stream:
                stream.write(image)
        except OSError:
            rmtree(directory, ignore_errors=True)
            raise
        return {"ok": True, "path": str(path)}

    # The staging manager serializes chunks independently of unrelated UI writes.
    @_read
    def client_device_stage_begin(self, name, size):
        return self._staging.begin(name, size)

    @_read
    def client_device_stage_chunk(self, stage_id, offset, data_b64):
        return self._staging.chunk(stage_id, offset, data_b64)

    @_read
    def client_device_stage_finish(self, stage_id, sha256=None):
        return self._staging.finish(stage_id, sha256)

    @_read
    def client_device_stage_cancel(self, stage_id):
        return self._staging.cancel(stage_id)

    client_device_files_list = _read(ClientApi.client_device_files_list)
    client_device_card_continue_options = _read(ClientApi.client_device_card_continue_options)
    client_devices_status = _read(ClientApi.client_devices_status)
    client_devices_discover = _read(ClientApi.client_devices_discover)
    client_devices_messages = _read(ClientApi.client_devices_messages)
    client_remote_status = _read(ClientApi.client_remote_status)
    client_remote_messages = _read(ClientApi.client_remote_messages)
    client_projects_list = _read(ClientApi.client_projects_list)
    client_device_project_get = _read(ClientApi.client_device_project_get)
    admin_groups = _persist(ClientApi.admin_groups)
    announce_preview = _persist(ClientApi.announce_preview)
    announce_send = _persist(ClientApi.announce_send)
    client_create_bridge_preview = _read(ClientApi.client_create_bridge_preview)
    client_create_bridge_confirm = _write(ClientApi.client_create_bridge_confirm)
    client_create_subgroup_preview = _read(ClientApi.client_create_subgroup_preview)
    client_create_subgroup_confirm = _write(ClientApi.client_create_subgroup_confirm)
    client_update_status = _read(ClientApi.client_update_status)
    client_update_preview = _read(ClientApi.client_update_preview)
    client_update_check_now = _write(ClientApi.client_update_check_now)
    client_update_install = _write(ClientApi.client_update_install)
    client_upgrade_bridge_status = _read(ClientApi.client_upgrade_bridge_status)
    client_upgrade_bridge_preview = _read(ClientApi.client_upgrade_bridge_preview)
    client_upgrade_bridge_confirm = _write(ClientApi.client_upgrade_bridge_confirm)
    client_invite_preview = _read(ClientApi.client_invite_preview)
    client_invite_confirm = _write(ClientApi.client_invite_confirm)
    client_group_info_preview = _read(ClientApi.client_group_info_preview)
    client_group_info_confirm = _write(ClientApi.client_group_info_confirm)
    client_mute_preview = _read(ClientApi.client_mute_preview)
    client_mute_confirm = _write(ClientApi.client_mute_confirm)
    client_preferences = _read(ClientApi.client_preferences)
    client_set_preferences = _persist(ClientApi.client_set_preferences)
    client_add_group_check = _read(ClientApi.client_add_group_check)
    client_discovered = _read(ClientApi.client_discovered)
    # Not kept waiting by a join that runs: the settings have a lock of their own.
    client_discovery_ignore = _read(ClientApi.client_discovery_ignore)
    client_write_request = _write(ClientApi.client_write_request)
    client_add_group = _write(ClientApi.client_add_group)
    client_notices = _read(ClientApi.client_notices)
    client_notice_history = _read(ClientApi.client_notice_history)
    client_mark_notices_read = _write(ClientApi.client_mark_notices_read)
    client_mark_notices_unread = _write(ClientApi.client_mark_notices_unread)
    client_pending_invites = _read(ClientApi.client_pending_invites)
    client_leave_group_preview = _read(ClientApi.client_leave_group_preview)
    client_leave_group_confirm = _write(ClientApi.client_leave_group_confirm)
    set_group_label = _write(ClientApi.set_group_label)
    client_auto_handoff = _read(ClientApi.client_auto_handoff)
    client_set_auto_handoff = _write(ClientApi.client_set_auto_handoff)
    client_link_workdir = _write(ClientApi.client_link_workdir)
    client_unlink_workdir = _write(ClientApi.client_unlink_workdir)
    client_workdir_candidates = _read(ClientApi.client_workdir_candidates)
    set_theme = _persist(ClientApi.set_theme)
    client_uninstall = _write(ClientApi.client_uninstall)
    set_tray_enabled = _persist(ClientApi.set_tray_enabled)
    set_close_action = _persist(ClientApi.set_close_action)
    set_hotkey = _persist(ClientApi.set_hotkey)
    set_remarks = _persist(ClientApi.set_remarks)
    client_set_auto_popup = _persist(ClientApi.client_set_auto_popup)
    set_reminder_mode = _persist(ClientApi.set_reminder_mode)
    client_search_messages = _read(ClientApi.client_search_messages)
    drawer_data = _read(ClientApi.drawer_data)
    chat_data = _read(ClientApi.chat_data)
    open_chat = _windows_only(ClientApi.open_chat)
    open_device_chat = _windows_only(ClientApi.open_device_chat)
    # No write holds it up: refused while a letter was being handed off, the one opened next was closed again by the
    # refresh that followed.
    client_chat_focus = _windows_only(ClientApi.client_chat_focus)
    star_topic = _persist(ClientApi.star_topic)
    client_compose_send = _persist(ClientApi.client_compose_send)
    client_mark_read = _persist(ClientApi.client_mark_read)
    client_mark_unread = _persist(ClientApi.client_mark_unread)
    client_unignore = _persist(ClientApi.client_unignore)
    client_mark_seen = _read(ClientApi.client_mark_seen)
    client_mark_unseen = _write(ClientApi.client_mark_unseen)
    client_mark_shown = _read(ClientApi.client_mark_shown)
    client_retry_outbox = _persist(ClientApi.client_retry_outbox)
    client_cancel_outbox = _persist(ClientApi.client_cancel_outbox)
    client_outbox_draft = _read(ClientApi.client_outbox_draft)

    def __init__(self, config, store, *, stay=False, client=False, config_path=None):
        self._config_path = config_path
        self._migration_pending = True
        self._history_to_save = {}
        self._seen_heads = {}
        self._outbox_wake = Event()
        self._device_wake = Event()
        self._live_wake = Event()
        self._refresh_version = 0
        self._round_data = None
        self._round_lock = Lock()
        self._drawer_cache_lock = Lock()
        self._drawer_cache = None
        self._chat_cache = {}
        self._drawer_open = True
        self._drawer_rect = None  # where the sidebar rests, logical [x, y, width, height]
        self._drawer_dock = None  # bounds of the display it is docked to; None while it floats
        self._drawer_side = "right"   # the edge of that display it is docked to (the last one while it floats)
        self._drawer_inner = None  # docked, but floating on this display while its side is not an outer edge
        self._drawer_pinned = prefs.default("drawer_pinned")   # the pin in its top bar: it stays out, and above other windows
        self._dock = DockState(lambda: self._drawer_dock is not None and not self._drawer_pinned)   # out, or tucked away
        self._dock_native = None  # where the pointer is, the tab at the edge (win_dock, mac_dock), once windows exist
        self._dock_wake = Event()
        self._drawer_quiet = False  # the sidebar's next show leaves the keyboard where it is (the pointer brought it)
        self._chat_rect = None    # the chat card's last known place, logical [x, y, width, height]
        self._chat_resize = None  # macOS: timer that keeps the frame once a live resize pauses
        self._chat_open = False
        self._slide_drawer = None
        self._drawer_raised = None  # Windows: when the tray or hotkey last brought a covered sidebar forward
        self._present_chat = None
        self._drawer_card = self._chat_card = None
        self._resident = None
        self._window = None
        self._config = config
        self._store = store
        self._staging = device_staging.Staging(store)
        self._repos = {group_key(r): r for r in config["repos"]}
        self._write_lock = Lock()
        self._leaving = Leaving()
        self._window_lock = self._leaving.lock   # which windows are open, and on what
        self._selection = Lock()
        self._current = None
        self._order = []
        self._set_title = None
        self._chat_window = None
        self._chat_target = None
        self._chat_restore = None
        self._close_shell = None  # what closing the sidebar window does, set once the windows exist
        self._quit_shell = None   # ends their process, set with it
        self._closed_at = None
        self._handoff_lock = Lock()
        self._handoff_previews = {}   # handoff_preview's token: the letters it showed

    def _refresh_device_title(self):
        # A rename can arrive while the card stays open, without a new presentation.
        target = self._chat_target
        if not target or "device" not in target:
            return
        try:
            current = self._device_chat_target(target["device"])
        except (OSError, ValueError):
            return
        if current and current != target and self._chat_target is target:
            target["label"] = current["label"]
            if self._chat_open and self._chat_window is not None:
                with suppress(Exception):
                    self._chat_window.set_title("Dot Bridge · " + current["label"])

    def _refresh(self, *, drawer_only=False, groups=None, kinds=None):
        if kinds and "devices" in kinds:
            self._refresh_device_title()
        with self._round_lock:
            if kinds != ["focus"]:
                self._refresh_version += 1
                self._round_data = None
            event = dict(groups=groups, kinds=kinds, version=self._refresh_version)
        script = "window.DotBridgeV2 && window.DotBridgeV2.refresh(" + json.dumps(event, ensure_ascii=True) + ")"
        windows = [(self._window, self._drawer_open, self._drawer_card)]
        if not drawer_only:
            windows.append((self._chat_window, self._chat_open, self._chat_card))
        for window, opened, card in windows:
            if window is not None and opened and (card is None or card.refreshable.is_set()):
                try:
                    if window.events.loaded.is_set():
                        window.run_js(script)
                except Exception:
                    pass  # A closing renderer must not reverse an already completed write.

    def _checked_queue(self):
        state, items = self._snapshot()
        syncing = queued_reads(state)
        checked = []
        repinned = {}
        for item in items:
            if self._store.item_key(item) in syncing:
                continue
            group = item["repo"]
            sha = checked_sha(state["repos"].get(group, {}))
            if group not in self._repos or not sha:
                continue
            if item.get("pinned") == sha:
                checked.append(item)
            elif item.get("blob_id"):
                if group not in repinned:
                    try:
                        rows = self._history(group, state)
                        matches = history.matching_queue(items, self._repos[group], rows)
                        repinned[group] = {self._store.item_key(i) for i in matches}
                    except (gitio.GitError, OSError, ValueError):
                        repinned[group] = set()
                if self._store.item_key(item) in repinned[group]:
                    checked.append(dict(item, pinned=sha))
        return state, checked

    def _lang(self):
        return i18n.effective(self._settings())

    def _available_targets(self, *, fresh=False):
        """The AI tools of this device as handoff targets; without fresh, as found within the last minute (the review
        state asks on every refresh: swall.tools.detect keeps what it found)."""
        return available_targets(self._config, fresh=fresh)

    def _item(self, key):
        _string(key, 65536, self._lang())
        for item in self._checked_queue()[1]:
            if self._store.item_key(item) == key:
                return item
        raise ValueError(t("stale", self._lang()))

    def _repo_item(self, key, *, require_valid=False):
        item = self._item(key)
        repo = self._repos.get(item["repo"])
        if not repo:
            raise ValueError(t("missing_repo", self._lang()))
        if require_valid and (item.get("format_error") or not item.get("parsed")):
            raise ValueError(t("bad_letter", self._lang()))
        return repo, item

    def _warning(self, group, sha):
        _string(group, 32768, self._lang())
        _string(sha, 40, self._lang())
        repo = self._repos.get(group)
        if not repo or not re.fullmatch(r"[0-9a-f]{40}", sha):
            raise ValueError(t("bad_sha", self._lang()))
        group = group_key(repo)
        record = changes.scoped_record(self._store.read()["repos"].get(group, {}), repo)
        if sha != changes.warning_sha(record):
            raise ValueError(t("stale_warning", self._lang()))
        return group, record

    def get_change(self, group, sha, path):
        try:
            _string(path, 65536, self._lang())
            name, record = self._warning(group, sha)
            if path in changes.warning_paths(record):
                return changes.file_detail(self._store, name, record, path)
            raise ValueError(t("unknown_path", self._lang()))
        except (OSError, ValueError) as error:
            message = i18n.diagnostic(str(error), self._lang())
            return {"ok": False, "error": message, "diff_note": message}

    def get_settings(self, group=None):
        lang = self._lang()
        saved_settings = self._settings()
        targets = self._target_view(fresh=True, settings=saved_settings)
        apps = {row["id"] for row in targets["options"] if row["kind"] == "app"}
        options = backends.analysis_options(self._config, self._store.data, apps=apps)["options"]
        for option in options:
            option["detail"] = i18n.diagnostic(option["detail"], lang)
        from . import running
        tray_enabled = running.autostart(self._store.data, prefs.value(saved_settings, "tray_enabled"))
        close_action = self._close_action(saved_settings)
        hotkey = prefs.value(saved_settings, "hotkey")
        group_settings = {}
        if group is None:
            group = self.client_chat_target().get("group")
        elif group not in self._repos:
            raise ValueError(t("missing_repo", lang))
        else:
            mode, follow = backends.reminder_setting(saved_settings, group)
            group_settings["group_reminder_mode"] = "follow" if follow else mode
        remarks = self._remarks(saved_settings, group)
        if remarks and group in self._repos:
            listed = self._history(group, self._store.read(), limit=0)
            if listed["sha"]:
                remarks = {n: v for n, v in remarks.items() if n in listed["members"]}
        reminder_mode, _ = backends.reminder_setting(saved_settings)
        return {"backend": backends.mode(self._config, saved_settings).chosen,
                "skip_notice": t("no_ai_confirm", lang), "options": options, "language": lang, "tray_enabled": tray_enabled,
                "portable": locations.bundled(locations.root_of_data(self._store.data)),
                "close_action": close_action, "hotkey": hotkey, "remarks": remarks, "reminder_mode": reminder_mode, **group_settings,
                "handoff_targets": targets,
                "languages": [{"id": k, "label": v} for k, v in i18n.LANGS.items()]}

    @_persist
    def set_language(self, id):
        """The sidebar's language menu: client_set_preferences(language=id), the one writer of the language (it rings
        the tray, rewrites the sections in the new language and retitles the window), and the sentence the menu shows."""
        ClientApi.client_set_preferences(self, {"language": id})
        mode, _ = backends.selection(self._config, self._store.data)
        message = "language_saved" if mode == "none" else "language_set"
        return {"ok": True, "message": t(message, id, label=i18n.LANGS[id])}

    @_persist
    def set_backend(self, id, confirmed=False):
        _string(id, 32, self._lang())
        if id == "none" and confirmed is not True:
            raise ValueError(t("no_ai_confirm", self._lang()))
        if not backends.selectable(self._config, id)[0]:
            raise ValueError(t("backend_not_ready", self._lang()))
        backends.save_selection(self._config, self._store.data, id)
        lang = self._lang()
        label = backends.label(id, lang, self._config)
        return {"ok": True, "message": label if id == "none" else t("backend_set", lang, label=label)}

    def get_state(self, version=None):
        with self._view_round(version):
            return self._review_state()

    def _review_state(self):
        with self._selection:
            state, items = self._checked_queue()
            by_key = {self._store.item_key(i): i for i in items}
            if self._current not in by_key:
                following = ()
                if self._current in self._order:
                    following = self._order[self._order.index(self._current) + 1:]
                self._current = next((k for k in following if k in by_key), next(iter(by_key), None))
            self._order = list(by_key)
            current = self._current
        lang = self._lang()
        settings = self._settings()
        backend, _ = backends.selection(self._config, settings=settings)
        no_ai = backend == "none"
        today = date.today()
        labels = self._labels(state)
        letters = []
        default_me = next((r["me"] for r in self._repos.values()), "")
        me = default_me
        letter = None
        for key, item in by_key.items():
            repo = self._repos.get(item["repo"])
            reader = repo["me"] if repo else default_me
            analysis, error = (None, None) if no_ai else cached_analysis(item, reader, lang)
            needs_source = key == current or analysis and analysis.get("translated_body")
            source = _body_text(item) if needs_source and not item.get("format_error") else None
            status = "none" if no_ai else _translation_status(item, source, analysis, error)
            caption = _caption(item, key, today, lang)
            caption["translated_title"] = (analysis["translated_title"] or None) if status == "done" else None
            caption.update(group=item["repo"], label=labels.get(item["repo"]) or group_label(repo))
            if no_ai:
                caption.update(self._unanalyzed(item, repo, state, lang))
            letters.append(caption)
            if key != current:
                continue
            me = reader
            error = i18n.diagnostic(error, lang, fallback="technical_error")
            letter = dict(caption, repo=item["repo"], filename=item["filename"], commit=item["pinned"],
                          can_reply_all=_reply_all(item, repo), **_letter_content(item, source, analysis, error, status),
                          analysis_backend_label=backends.label(item.get("analysis_backend"), lang, self._config),
                          analysis_error=None if analysis else error or t("pending", lang))
            if no_ai:
                letter.update(analysis_backend_label=backends.label(backend, lang, self._config), analysis_error=None)
            elif not analysis:
                letter["analysis"] = prior_risk(item, reader)
            del letter["time"]
        warnings = []
        for group in self._repos:
            record = changes.scoped_record(state["repos"].get(group, {}), self._repos[group])
            if not record.get("pending_warnings") or record.get("last_sha") != checked_sha(record):
                continue
            initial = changes.first_run(record)
            files = []
            for path in changes.warning_paths(record):
                entry = changes.file_state(record, path, lang)
                authors = record.get("warning_authors", {}).get(path, [])
                commits = [{"sha": sha, "author": i18n.diagnostic(author, lang) if author else None}
                           for sha, author in record.get("warning_commits", {}).get(path, [])]
                files.append({"path": path, "authors": [i18n.diagnostic(a, lang) for a in authors],
                              "commits": commits,
                              "summary": entry["summary"], "explain_status": entry["explain_status"]})
            # The files add up every commit after base (the last commit scanned before these warnings, i.e. with none pending) up to sha.
            warnings.append({"group": group, "label": labels[group],
                             "title": changes.first_title(record, lang) if initial else None, "sha": record["last_sha"],
                             "base": None if initial else record.get("warning_base"),
                             "first_run": initial, "files": files})
            if initial and record.get("first_members"):
                warnings[-1]["members"] = record["first_members"]
        return {"mode": "drawer", "language": lang, "backend": {"id": backend, "label": backends.label(backend, lang, self._config)},
                "handoff_targets": self._target_view(settings=settings),
                "me": me, "letters": letters, "current": current, "letter": letter,
                "warnings": warnings, "busy": self._write_lock.locked()}

    @_write
    def select(self, key):
        with self._selection:
            self._current = self._store.item_key(self._item(key))

    @_persist
    def send(self, key, body, reply_all, mention):
        _string(body, MAX_REPLY_CHARS, self._lang())
        if not body.strip():
            raise ValueError(t("empty_reply", self._lang()))
        if type(reply_all) is not bool or type(mention) is not bool:
            raise ValueError(t("bool_required", self._lang()))
        repo, item = self._repo_item(key, require_valid=True)
        if reply_all and not _reply_all(item, repo):
            raise ValueError(t("no_others", self._lang()))
        preview = make_preview(repo, item, body, reply_all, mention, store=self._store)
        restored = preview.restored_inputs
        if restored is not None and restored != (body, reply_all, mention):
            return {"ok": False, "error": t("restore", self._lang()),
                    "restored": dict(zip(("body", "reply_all", "mention"), restored))}
        return {"ok": True, "message": deliver(self._config, repo, self._store, item, preview, lang=self._lang())}

    def _mark_read(self, key):
        """As client_mark_read: queued to go out at once; one unread here only is read here again (local)."""
        _string(key, 65536, self._lang())
        if self._store.mark_read_here(key):
            return dict(ok=True, local=True, groups=[json.loads(key)[0]])
        repo, item = self._repo_item(key, require_valid=True)
        return self._enqueue([outbox.read_task(self._config, repo, self._store, item, key)])

    @_persist
    def mark_read(self, key):
        return self._mark_read(key)

    @_persist
    def mark_read_many(self, keys):
        lang = self._lang()
        if not _valid_keys(keys):
            return {"ok": False, "error": t("bad_args", lang)}
        errors = {}
        tasks = []
        local = []   # unread here only: read here again, nothing to push (and nothing to take back)
        state, checked = self._checked_queue()
        by_key = {self._store.item_key(i): i for i in checked}
        for key in keys:
            try:
                if key in state.get("local_unread", {}):
                    if self._store.mark_read_here(key):
                        local.append(json.loads(key)[0])
                    continue
                item = by_key.get(key)
                if not item or not item.get("parsed") or item.get("format_error"):
                    raise ValueError(t("stale", lang))
                tasks.append(outbox.read_task(self._config, self._repos[item["repo"]], self._store, item, key,
                                              record=state["repos"].get(item["repo"], {})))
            except Exception as error:
                errors[key] = _write_error(error, lang)
        result = _batch_result(keys, errors, "batch_read_summary", lang)
        if tasks:
            result.update(self._enqueue(tasks))
        if local:
            result["groups"] = sorted(set(result.get("groups", [])) | set(local))
        return result

    def _target_view(self, *, fresh=False, settings=None):
        """The one TargetView (handoff.targets) every reader gets: settings, preferences, the review state, the
        handoff dialog and device handoffs."""
        if settings is None:
            settings = self._settings()
        return handoff.targets(self._config, self._store.data, available=self._available_targets(fresh=fresh),
                               settings=settings, lang=i18n.effective(settings))

    @_persist
    def set_handoff_default(self, id):
        """The only writer of the default target, where a handoff goes at once. None: none saved, it asks each time."""
        if id is not None:
            _string(id, 32, self._lang())
        handoff.save_default(self._config, self._store.data, id, available=self._available_targets(fresh=True))
        lang = self._lang()
        view = self._target_view()
        result = {"ok": True, "targets": view}
        if id is not None:
            result["message"] = t("handoff_set", lang, label=handoff.target_label(id, lang))
        return result

    def _handoff_refs(self, refs):
        lang = self._lang()
        if not isinstance(refs, list) or not 1 <= len(refs) <= 50:
            raise ValueError(t("bad_args", lang))
        checked = []
        for ref in refs:
            if (not isinstance(ref, dict) or ref.keys() - {"group", "filename", "blob"}
                    or not isinstance(ref.get("group"), str) or not isinstance(ref.get("filename"), str)
                    or not 0 < len(ref["filename"]) <= 1024 or not 0 < len(ref["group"]) <= 32768
                    or ref.get("blob") is not None and not isinstance(ref["blob"], str)):
                raise ValueError(t("bad_args", lang))
            checked.append({"group": ref["group"], "filename": ref["filename"], "blob": ref.get("blob")})
        if len({(r["group"], r["filename"]) for r in checked}) != len(checked):
            raise ValueError(t("bad_args", lang))
        return checked

    def _handoff_plan(self, refs):
        """What handing these letters off would do now. A letter waiting to be reviewed goes as it is (after its
        analysis, like before); one that is not waiting any more (read, by the user or once an AI had it) goes again
        with its handoff file, made again from the reviewed copy when it has gone (handoff.kept_note)."""
        lang = self._lang()
        settings = self._settings()
        state, checked = self._checked_queue()
        waiting = {(i["repo"], i["filename"]): i for i in checked}
        queued = {(i["repo"], i["filename"]): self._store.item_key(i) for i in self._snapshot()[1]}
        letters, blocked = [], []
        for ref in refs:
            group, name = ref["group"], ref["filename"]
            try:
                repo = self._repos.get(group)
                if repo is None:
                    raise ValueError(t("missing_repo", lang))
                key = handoff.latest_key(state, group, name)
                item = waiting.get((group, name))
                own = item is not None and self._store.item_key(item)
                # Waiting with no blob in the inbox: unread here only, and moved to the archive since. Handed off
                # before, it goes again as one that is not waiting does (and is read here again once an AI has it).
                again = item is not None and not item.get("blob_id") and own == key
                if item is not None and not again:
                    if not item.get("blob_id") and own in state.get("local_unread", {}):
                        raise ValueError(t("handoff_archived", lang))
                    if ref["blob"] is not None and ref["blob"] != item.get("blob_id"):
                        raise ValueError(t("stale", lang))
                    report = require_analysis(item, repo["me"], lang, data=self._store.data)
                    if not item.get("blob_id"):
                        raise ValueError(t("missing_oid", lang))
                    if report is None and not analysis_allowed(repo, state["repos"].get(group, {})):
                        raise ValueError(t("handoff_blocked", lang))
                    letters.append(dict(ref=ref, key=own, source="pending", item=item))
                    continue
                if key is None or queued.get((group, name), key) != key:
                    # Never handed off; or another version is waiting and not yet checked: never an older one instead.
                    raise ValueError(t("stale", lang))
                kept = handoff.kept_note(self._store, state, key)
                letters.append(dict(ref=ref, key=key, source="note" if kept else "rebuild", again=again))
            except ValueError as error:
                blocked.append(dict(ref=ref, code="blocked", error=_write_error(error, lang)))
        groups = []
        labels = self._labels(state)
        root = locations.root_of_config(self._group_config_path())
        for group in dict.fromkeys(letter["ref"]["group"] for letter in letters):
            repo = self._repos[group]
            folder, status = handoff.workspace_view(repo, self._store.data, settings)
            # running_hooks: whether a session running there can take a handoff in, the folder's UserPromptSubmit hook
            # is there with the session report (hooks.takes_handoffs; the dialog's tick writes them with the other
            # hooks for running sessions; one taken out by hand, the tick is offered again). session_hooks: the letter
            # reminder's tick as the working folder card has it (hooks.view: the linked folder's reminder; with none
            # usable, whether linking one adds it), for the tick the folder row offers when linking, and which the
            # running tick turns on as well where it is off. legacy_hooks: the folder is an old whole-repository
            # group's own clone, which is not linked: the ticks go with that said (client_link_workdir).
            on = folder is not None and hooks.takes_handoffs(root, folder)
            groups.append(dict(group=group, label=labels[group], workspace=None if folder is None else str(folder),
                               workspace_state=status, reviewed_copy=str(reviewed_copy(repo)), running_hooks=on,
                               session_hooks=hooks.view(root, repo, self._config, self._store.data,
                                                        link=folder is None),
                               legacy_hooks=folder is not None and hooks.legacy_hook_target(repo)))
        return letters, blocked, groups, self._target_view(fresh=True, settings=settings)

    @staticmethod
    def _handoff_token(letters, blocked, groups, view):
        bound = dict(letters=[[letter["key"], letter["source"]] for letter in letters],
                     blocked=[[row["ref"]["group"], row["ref"]["filename"]] for row in blocked], groups=groups,
                     targets=[option["id"] for option in view["options"]])
        return hashlib.sha256(json.dumps(bound, sort_keys=True, ensure_ascii=True).encode("ascii")).hexdigest()[:32]

    def _clipboard_parts(self, groups):
        """The groups of a handoff by repository, each with a text of its own on the clipboard: groups of one repository
        are read by the same members, those of two never go into one session together. A group without one is on its
        own."""
        parts = {}
        for row in groups:
            repo = group_github(self._repos[row["group"]]) or row["group"]
            parts.setdefault(repo.casefold(), dict(repo=repo, groups=[]))["groups"].append(row["group"])
        return list(parts.values())

    @_read
    def handoff_preview(self, refs):
        """Step one of every group-letter handoff: what would go, where each group's AI would work, where it can go
        (TargetView) and what the clipboard gets at a time (one repository's groups). Nothing is written. The token
        binds these to handoff_confirm."""
        refs = self._handoff_refs(refs)
        letters, blocked, groups, view = self._handoff_plan(refs)
        token = self._handoff_token(letters, blocked, groups, view)
        with self._handoff_lock:
            self._handoff_previews[token] = refs
            while len(self._handoff_previews) > 16:
                self._handoff_previews.pop(next(iter(self._handoff_previews)))
        rows = [dict(group=letter["ref"]["group"], filename=letter["ref"]["filename"], source=letter["source"],
                     title=letter_timestamp_and_title(letter["ref"]["filename"])[1] or letter["ref"]["filename"])
                for letter in letters]
        # The Claude Code sessions in each group's working folder (not bound to the token: they come and go). With the
        # hooks off they are listed for the dialog's tick; none is the default, as a confirm without a mode has it.
        sessions = [row for g in groups if g["workspace_state"] == "linked"
                    for row in handoff.open_sessions(self._store, g["workspace"], group=g["group"],
                                                     taking=g["running_hooks"])]
        return {"ok": True, "token": token, "letters": rows, "groups": groups, "targets": view,
                "sessions": sessions, "clipboard": self._clipboard_parts(groups),
                "blocked": [dict(row["ref"], code=row["code"], error=row["error"]) for row in blocked]}

    @_read
    def handoff_sessions(self, group):
        """The Claude Code sessions in a group's working folder that a letter can go to (handoff.open_sessions: the
        default first), for a menu that waits for the answer: files only, no Git, no network. running_hooks: whether
        sessions there take handoffs in (the preview's); without, or with no folder linked, none are listed."""
        _string(group, 256, self._lang())
        repo = self._repos.get(group)
        if repo is None:
            raise ValueError(t("arg_invalid", self._lang()))
        folder, state = handoff.workspace_view(repo, self._store.data, self._settings())
        on = state == "linked" and hooks.takes_handoffs(locations.root_of_config(self._group_config_path()), folder)
        return {"ok": True, "running_hooks": on,
                "sessions": handoff.open_sessions(self._store, folder, group=group) if on else []}

    def _handoff_failure(self, code):
        return {"ok": False, "code": code, "error": t("handoff_failed_" + code, self._lang())}

    @_persist
    @_one_at_a_time
    def handoff_confirm(self, token, target, mode=None, session=None, repo=None):
        """Hand off what handoff_preview showed to the target the user chose. Each letter gets a record in
        handoffs[key], a failed attempt too. A waiting letter an AI was opened with (handoff.OPENED) is then marked as
        read, each on its own, as the user would (_mark_read; read in its row, the receipts in tasks): one that cannot
        be marked stays to review, and its handoff is as good. With the folder opened or the prompt copied, letters
        stay to review too. mode "running" (a target with that mode): each group's handoff file waits for a Claude Code
        session running in its working folder, the next one to take a prompt there, or only the session given (one of
        preview's sessions, one group only), which is woken for it; the letters are marked once it took them
        (handoff.settle_sessions). No mode, with a target that has "running": each group's goes to the default session
        in its folder (handoff.open_sessions), or to a new one ("new") where the folder's hooks do not take handoffs in
        or nobody is there; the rows of results say which. repo (target "clipboard" only; needed with letters of
        several repositories): only this one of preview's clipboard rows goes, and the preview stays good for the
        others. Returns a HandoffResult."""
        lang = self._lang()
        _string(token, 64, lang)
        _string(target, 32, lang)
        if session is not None and not (isinstance(session, str) and session_inbox.SESSION.fullmatch(session)):
            raise ValueError(t("arg_invalid", lang))
        if repo is not None:
            _string(repo, 256, lang)
        with self._handoff_lock:
            refs = self._handoff_previews.get(token)
        if refs is None:
            return self._handoff_failure("preview_changed")
        letters, blocked, groups, view = self._handoff_plan(refs)
        if self._handoff_token(letters, blocked, groups, view) != token:
            return self._handoff_failure("preview_changed")
        option = next((o for o in view["options"] if o["id"] == target), None)
        if option is None:
            return self._handoff_failure("target_missing")
        if mode is not None and mode not in option["modes"]:
            raise ValueError(t("arg_invalid", lang))
        if mode is None and "running" not in option["modes"]:
            mode = option["modes"][0]
        if session is not None and (mode != "running" or len(groups) != 1):
            raise ValueError(t("arg_invalid", lang))
        parts = self._clipboard_parts(groups) if target == "clipboard" or repo is not None else []
        chosen = parts if repo is None else [part for part in parts if part["repo"] == repo]
        if repo is not None and target != "clipboard" or parts and len(chosen) != 1:
            raise ValueError(t("arg_invalid", lang))
        if chosen:
            letters = [letter for letter in letters if letter["ref"]["group"] in chosen[0]["groups"]]
            groups = [row for row in groups if row["group"] in chosen[0]["groups"]]
        if not letters:
            return {"ok": False, "code": "blocked", "error": blocked[0]["error"] if blocked else t("stale", lang),
                    "results": [], "groups": []}
        now = time.time()
        folders = {row["group"]: row for row in groups}
        available = self._available_targets()
        results, records, seen, notes, done, opened = [], [], [], {}, [], []
        for group in dict.fromkeys(letter["ref"]["group"] for letter in letters):
            repo = self._repos[group]
            entries = [letter for letter in letters if letter["ref"]["group"] == group]
            keys = {entry["key"] for entry in entries}
            tokens, note, outcome, running, held = {}, None, None, None, []
            try:
                files = {}
                for entry in entries:
                    path, tokens[entry["key"]] = self._handoff_file(repo, entry)
                    files[entry["key"]] = path
                    if entry["source"] == "pending" and entry["item"].get("blob_id"):
                        seen.append((group, entry["item"]["filename"], entry["item"]["blob_id"]))
                if len(entries) == 1:
                    note = files[entries[0]["key"]]
                else:
                    note = write_merged_handoff(self._store, group, {key: path.read_text(encoding="utf-8")
                                                                     for key, path in files.items()}, lang)
                if mode in (None, "running"):
                    outcome, running = self._to_session(folders[group], note, session, mode is None, lang, keys, held)
                if outcome is None and target != "clipboard":
                    # Each group's AI works in that group's own folder, and no session there takes these in any more.
                    held.extend(handoff.hold(self._store, keys, moves=target != "file"))
                    outcome = open_handoff(repo, note, target, config=self._config, data=self._store.data,
                                           workspace=folders[group]["workspace"], available=available,
                                           origin="clicked", count=len(entries))
            except Exception as error:
                outcome = {"outcome": "failed", "code": "blocked", "error": _write_error(error, lang)}
            if outcome is not None and outcome["outcome"] == "failed":
                handoff.release(self._store, held)
            if running is None and mode == "running":
                running = dict(session=session)
            notes[group] = note
            done.append((group, entries, note, tokens, outcome, running))
        # The clipboard holds one text: one prompt names the handoff file of every group (of one repository), or the
        # last would replace the rest.
        copied = [(note, len(entries)) for _, entries, note, _, outcome, _ in done if outcome is None]
        shared = handoff.copy_prompt([note for note, _ in copied], data=self._store.data,
                                     count=copied[0][1]) if copied else None
        for group, entries, note, tokens, outcome, running in done:
            outcome = shared if outcome is None else outcome
            workspace = folders[group]["workspace"]
            name = None if note is None else handoff.note_name(self._store, note)
            went = (mode or "new") if running is None else "running"
            for entry in entries:
                record = handoff.new_record(target, outcome, at=now, workspace=workspace, note=name,
                                            token=tokens.get(entry["key"]),
                                            **({} if running is None else dict(running, mode=went)))
                records.append((entry["key"], record))
                row = dict(entry["ref"], outcome=outcome["outcome"], read=False, mode=went, session=record.get("to"),
                           can_wake=record.get("can_wake"))
                row.update((k, outcome[k]) for k in ("code", "error") if outcome.get(k))
                results.append(row)
                if (entry["source"] == "pending" or entry.get("again")) and outcome["outcome"] in handoff.OPENED:
                    opened.append((entry["key"], row))
        handoff.add_records(self._store, records, seen=seen)
        for group, entries, _, _, outcome, running in done:
            # Another session has them now, or is to be opened with them: one that has them from before is told. Not
            # where nobody knows which that will be: the prompt copied, or the next session to speak.
            to = None if running is None else running.get("session")
            if outcome is not None and (outcome["outcome"] in handoff.OPENED if running is None else
                                        to and outcome["outcome"] == "queued_for_session"):
                with suppress(Exception):   # they are where they were to go all the same
                    handoff.tell_moved(self._store, {entry["key"] for entry in entries}, target, since=now, session=to)
        if any(row["outcome"] == "queued_for_session" for row in results):
            # A session may have been woken and have taken it in before its record was there (the other groups' AIs
            # were being opened): _watch_ui, which looks once those folders change, found no record then.
            with suppress(Exception):   # they are handed off all the same, and the next scan settles them too
                handoff.settle_sessions(self._store, self._config, config_path=self._config_path)
        modes = {row["mode"] for row in results}
        result = {"ok": any(row["outcome"] != "failed" for row in results),
                  "target": {"id": target, "label": option["label"]},
                  "mode": modes.pop() if len(modes) == 1 else None, "results": results,   # None: not the same for all
                  "tasks": self._mark_opened(opened),
                  "blocked": [dict(row["ref"], code=row["code"], error=row["error"]) for row in blocked],
                  "groups": list(folders)}
        if len(folders) == 1:
            group = next(iter(folders))
            result.update(workspace=folders[group]["workspace"],
                          note_path=None if notes.get(group) is None else str(notes[group]))
        if result["ok"]:
            if len(parts) < 2:
                with self._handoff_lock:
                    self._handoff_previews.pop(token, None)   # done: the same preview does not go twice
        else:
            # Nothing reached its target: the preview stays, another target can be confirmed with it.
            failed = next(row for row in results if row["outcome"] == "failed")
            result.update(code=failed.get("code"), error=failed.get("error"))
        if result["tasks"]:
            result["queued"] = True
        return result

    def _mark_opened(self, opened):
        """Mark the letters an AI was just opened with as read (opened: (key, result row)); returns their receipts'
        rows (_enqueue). Whatever goes wrong with one, the AI has it: it stays to review, and the rest go on."""
        tasks = []
        for key, row in opened:
            try:
                tasks.extend(self._mark_read(key).get("tasks", ()))   # none: it was unread on this device only
                row["read"] = True
            except Exception as error:
                handoff.log_unread(self._store, row["group"], error)
        return tasks

    def _to_session(self, folder, note, session, default, lang, keys, held):
        """One group's handoff file, left for a session running in its working folder (folder: the preview's row): the
        session given, the default one (default), or the next to speak there. Only where the hooks that take it in are
        on, and that session is still there. What still waited for a session with these letters (keys) leaves the inbox
        first (handoff.hold, added to held): in between, a prompt could take both, or one each in two sessions.
        Returns (the outcome, what its record says more), or (None, None): no default session, open a new one."""
        def no(code):
            return (None, None) if default else (handoff._failed(code, lang), None)

        where = folder["workspace"]
        if folder["workspace_state"] != "linked":
            return no("no_workspace")
        if not folder["running_hooks"]:
            return no("session_hooks_off")
        if default or session is not None:
            there = handoff.open_sessions(self._store, where)
            session = next((r["id"] for r in there if (r["default"] if default else r["id"] == session)), None)
            if session is None:
                return no("session_gone")
        held.extend(handoff.hold(self._store, keys, moves=session is not None))
        if session is None:
            sent = dict(delivery=handoff.queue_for_session(self._store, where, note, lang=lang, count=len(keys)),
                        session=None)
        else:
            sent = handoff.push_to_session(self._store, where, note, session=session, lang=lang, count=len(keys),
                                           keys=keys)
            if sent is None:   # closed this moment
                return no("session_gone")
        return dict(outcome="queued_for_session"), dict(session=session, delivery=sent["delivery"], to=sent["session"])

    def _handoff_file(self, repo, entry):
        """The handoff file of one planned letter and its verification ID."""
        if entry["source"] == "pending":
            return handoff.handoff_note(self._store, entry["item"], repo)
        kept = handoff.kept_note(self._store, self._store.read(), entry["key"]) if entry["source"] == "note" else None
        if kept is None:
            return handoff.rebuild_note(self._store, self._config, repo, entry["key"])
        handoff.refresh_note(self._store, entry["key"], *kept)
        return kept

    @_read
    def client_open_handoff_note(self, record_id):
        """Open the handoff file of one record (the letter's history on its card) in the system's own viewer."""
        lang = self._lang()
        _string(record_id, 64, lang)
        for records in self._store.read().get("handoffs", {}).values():
            for record in records if isinstance(records, list) else ():
                if isinstance(record, dict) and record.get("id") == record_id:
                    path = handoff.note_path(self._store, record.get("note"))
                    if path is None or not path.is_file():
                        return {"ok": False, "code": "note_missing", "error": t("handoff_note_missing", lang)}
                    handoff._open_target(str(path))
                    return {"ok": True}
        return {"ok": False, "code": "note_missing", "error": t("handoff_note_missing", lang)}

    @_persist
    def client_set_device_handoff_folder(self, folder):
        """The folder AI sessions for device messages work in, as chosen in the handoff dialog (device messages
        have no working folder of a group)."""
        path = handoff.check_device_folder(folder, self._store.data)
        backends.update_setting(self._store.data, "device_handoff_folder", str(path))
        return {"ok": True, "folder": str(path)}

    @_persist
    def ignore(self, key):
        self._store.finish(self._item(key), "ignored", require_pending=True)

    @_write
    def open_letter(self, key):
        repo, item = self._repo_item(key)
        if not item.get("format_error"):
            raise ValueError(t("only_malformed", self._lang()))
        if not webbrowser.open(inbox_url(repo, item["filename"])):
            raise ValueError(t("browser_failed", self._lang()))

    @_persist
    def ack(self, group, sha, paths=None):
        name, record = self._warning(group, sha)
        acknowledge(self._store, name, record["last_sha"], paths=paths)
        with self._window_lock:
            if self._chat_target and self._chat_target.get("warning") == sha and self._chat_target["group"] == group:
                self._chat_target = {"group": group, "filename": None}

    def close(self, auto=False):
        if type(auto) is not bool:
            return {"ok": False, "error": t("bad_args", self._lang())}
        return {"ok": True} if auto else self.toggle_drawer(False)

    @_windows_only
    def toggle_drawer(self, force=None):
        """ClientApi.toggle_drawer. A sidebar tucked away at its edge is open all the same: showing it, or a
        toggle, brings it out; false closes it. A toggle tucks a docked one that is out away (a pinned one it
        closes), as the tray and the shortcut do (the page's shortcut toggles)."""
        if force is not None and type(force) is not bool:
            raise ValueError(t("arg_invalid", self._lang()))
        self._drawer_quiet = False
        if force is not False and _untuck(self):
            return {"ok": True, "drawer_open": True}
        if force is None and self._drawer_open and self._dock_native is not None and self._dock.tuck():
            _tuck(self)
            return {"ok": True, "drawer_open": True}
        result = ClientApi.toggle_drawer(self, force)
        _dock_follow(self, result["drawer_open"])
        return result

    @_read
    def client_drawer_hold(self, reasons, generation, sequence):
        """The sidebar's page: what is open in it now that a pointer moving away must not tuck it away under (input,
        ime, select, menu, dialog, toast), all of it at once. generation tells a page from the one it replaced (the
        time it loaded), sequence a report from the page's earlier ones (each call runs on a thread of its own, so
        two of them may arrive the other way round); a page that has been replaced, or an earlier report that came
        late, is not heard."""
        if (not isinstance(reasons, list) or not set(reasons) <= PAGE_HOLDS
                or any(type(number) is not int or not 0 <= number < 2 ** 53 for number in (generation, sequence))):
            raise ValueError(t("arg_invalid", self._lang()))
        current = self._dock.page(reasons, generation, sequence)
        self._dock_wake.set()
        return {"ok": True, "current": current, "generation": self._dock.generation, "sequence": self._dock.sequence}

    def _named_window(self, name):
        window, card = {"drawer": (self._window, self._drawer_card),
                        "chat": (self._chat_window, self._chat_card)}.get(name, (None, None))
        if window is None or card is None:
            raise ValueError(t("arg_invalid", self._lang()))
        return window, card

    @_read
    def client_window_drag(self, name):
        """Windows: the left button went down on the window's drag area. The system moves the window
        and WinForms reports the release (ResizeEnd), where its place is kept."""
        window, card = self._named_window(name)
        moving = sys.platform == "win32" and card.visible and not card.closing and not _animating(card)
        if moving:
            _win_drag(window.native)
        return {"ok": True, "moving": moving}

    @_read
    def client_window_moved(self, name):
        """macOS: the page has moved the window with pywebview's drag area and the button is up."""
        _, card = self._named_window(name)
        if sys.platform == "darwin" and card.motion is not None:
            card.queue.put((_mac_window_moved, (self, name, card)))
        return {"ok": True}

    @_read
    def client_drawer_pinned(self):
        """Whether the sidebar is pinned (the pin in its top bar): it stays out, and above other windows."""
        return {"ok": True, "pinned": self._drawer_pinned}

    @_read
    def set_drawer_pinned(self, pinned):
        """Pin or unpin the sidebar: kept for the next start and applied to the open window in place."""
        if type(pinned) is not bool:
            raise ValueError(t("arg_invalid", self._lang()))
        backends.update_setting(self._store.data, "drawer_pinned", pinned)
        _apply_pin(self, pinned)
        return {"ok": True, "pinned": pinned}

    @_read
    def client_choose_workdir(self, start=None):
        """The system's folder picker for a group's working folder. It opens at start when that is a folder,
        otherwise as the setup wizard's does. A picker that cannot open gives {"ok": False} without words: what
        it raised (a .NET or Cocoa message) is not for the page, which says so in its own language."""
        return _choose_folder(self, start, unopened={"ok": False})

    @_read
    def client_drawer_minimize(self):
        """The minimize button in the sidebar's top bar: only the sidebar goes to the taskbar or the Dock,
        the chat card stays as it is. A sidebar that is opening or closing is left alone."""
        window, card = self._named_window("drawer")
        minimizing = sys.platform in ("win32", "darwin") and card.visible and not card.closing and not _animating(card)
        if minimizing:
            # Out of sight on purpose: the tray, the hotkey and the Start menu entry bring it back, even in the
            # moment after a raise in which a sidebar still covered is put away instead.
            self._drawer_raised = None
            card.queue.put((_minimize_card, (window, card)))
        return {"ok": True, "minimizing": minimizing}

    @_read
    def client_drawer_close(self, action=None):
        """The close button in the sidebar's top bar, and the answer to the card that asks what closing does: "tray"
        or "quit", kept from then on. Closing the sidebar window does the same. "tray" puts both windows away, as a
        click on the tray icon does. "quit" ends Dot Bridge: both windows and the icon go, and the process of the
        windows ends once what it is doing is done (Leaving). Until there is an answer nothing closes: "ask"."""
        if self._close_shell is None or (action is not None and action not in CLOSE_ACTIONS):
            raise ValueError(t("arg_invalid", self._lang()))
        if action is not None:
            with suppress(OSError, ValueError, TimeoutError):   # It is done all the same, and asked again next time.
                backends.update_setting(self._store.data, "close_action", action)
        return {"ok": True, "action": self._close_shell(action)}

    @_windows_only
    def close_chat(self):
        """Closing the card while the sidebar is not open (a scan brought it up alone) leaves no window. If the tray
        has gone as well, nothing is left to bring one back, and this window process ends."""
        with self._window_lock:
            result = ClientApi.close_chat(self)
            if self._quit_shell is not None and not self._drawer_open and not desktop.is_running(self._store.data):
                self._quit_shell()
        return result

    @_read
    def client_chat_minimize(self):
        """The minimize button in the chat card's head: only the chat card goes to the taskbar or the Dock,
        the sidebar stays as it is. A card that is opening or closing is left alone. It stays open: what
        opens it (a group or a letter in the sidebar, a scan) brings it back where it was."""
        window, card = self._named_window("chat")
        minimizing = sys.platform in ("win32", "darwin") and card.visible and not card.closing and not _animating(card)
        if minimizing:
            card.queue.put((_minimize_card, (window, card)))
        return {"ok": True, "minimizing": minimizing}


def _log_window(store, action, mode, **fields):
    try:
        store.log_event("审核窗口", action=action, mode=mode, **fields)  # i18n: log
    except OSError:
        pass  # Logging must not keep the window from opening or closing.


_LOOK_WAIT = 0.1  # seconds the last look waits for the guard; a window that is being closed stands still for as long


def _last_look(lock, token, asked):
    """The last step before a window process ends (Leaving.bind): unless the windows have been asked for, its lock
    file says closing from here on. Both are one step under the lock file's guard. Requests are written under it
    as well, so each one is either seen here, and the windows come back, or refused, and a new window opens.
    While somebody else holds the guard there is no telling: not yet, the windows are put away meanwhile."""
    def mark():
        owner = read_json(lock)
        if owner and owner.get("token") == token:
            write_json(lock, dict(owner, closing=True))

    def look(force):
        with suppress(OSError, ValueError):  # The windows must still be able to close if the data folder goes away.
            try:
                with _mutex(lock.parent / ".locks.guard", wait=_LOOK_WAIT):
                    if not force and asked():
                        return False
                    mark()
            except TimeoutError:
                if not force:
                    return False
                mark()   # held for longer than a request may take: end without it, but say so
        return True
    return look


def _session_ending():
    """macOS: the application is asked to quit because the user logs out, restarts or shuts down. The quit event says
    so in its attribute "why?" (kEventParamReason); it has none when the user quits the application."""
    if sys.platform != "darwin":
        return False
    try:
        from Foundation import NSAppleEventManager
        event = NSAppleEventManager.sharedAppleEventManager().currentAppleEvent()
        why = event and event.attributeDescriptorForKeyword_(int.from_bytes(b"why?", "big"))
        return bool(why) and why.typeCodeValue().to_bytes(4, "big") in (b"shut", b"rest", b"rlgo")
    except Exception:  # noqa: BLE001 - then it is closed like any other time
        return False


def _app_quits():
    """macOS: Cmd+Q, the application menu or the Dock quits the whole application. pywebview then asks every window
    whether it can close, in the same way as when one window is closed."""
    frame = sys._getframe(1)
    while frame is not None and frame.f_code.co_name != "applicationShouldTerminate_":
        frame = frame.f_back
    return frame is not None


def _on_closing(window, close):
    """close(quitting) is what closing the window does; only when it returns False the window stays. quitting: the
    whole application is asked to quit (macOS).

    Windows and macOS ask through the same event whether the session can end. The answer is yes, whatever is
    running, and nothing is done: the session may go on after all, and then the window is there as before."""
    ending = False

    def asked(sender, event):   # WinForms raises Closing right before FormClosing, pywebview's closing
        nonlocal ending
        from System.Windows.Forms import CloseReason
        ending = event.CloseReason == CloseReason.WindowsShutDown

    def attach():
        window.native.Closing += asked

    if sys.platform == "win32":
        window.events.before_show += attach
    window.events.closing += lambda: None if ending or _session_ending() or close(_app_quits()) else False


def _dismiss(window):
    """Closing a window answers no to a dialog that still waits for an answer. The page leaves alone a dialog whose
    action runs. In a thread of its own: nothing waits for the page."""
    def run():
        with suppress(Exception):
            if window.events.loaded.is_set():
                window.run_js("window.DotBridgeV2 && window.DotBridgeV2.dismiss && window.DotBridgeV2.dismiss()")
    Thread(target=run, name="dotbridge-dismiss", daemon=True).start()


_ASK_WAIT = 1.5  # seconds to wait for a page to answer


def _page_asks(window):
    """Closed from outside its page (Alt+F4, the taskbar): whether the page now asks what closing does. A page that
    has not loaded, has no backend or does not answer cannot."""
    return _page_agrees(window, "askClose")


def _page_agrees(window, method):
    """Ask outside the window lock. A missing or unresponsive page cannot agree."""
    answer, answered = [], Event()

    def run():
        with suppress(Exception):
            if window.events.loaded.is_set():
                answer.append(window.evaluate_js(
                    f"Boolean(window.DotBridgeV2 && window.DotBridgeV2.{method} && window.DotBridgeV2.{method}())"))
        answered.set()
    Thread(target=run, name="dotbridge-ask", daemon=True).start()
    return answered.wait(_ASK_WAIT) and answer == [True]


def _own_windows(lock, ask):
    """Take the lock of a window process, or have the process that holds it show its windows. False: it will.

    ask() returns whether it will. One whose windows have just been closed does not: it is about to end, and its
    place is taken as soon as it has gone."""
    deadline = time.monotonic() + _UI_OPEN_WAIT
    while True:
        try:
            lock.__enter__()
            return True
        except LockBusy:
            if ask() or time.monotonic() >= deadline:
                return False
        time.sleep(0.1)


def _win_work_area():
    import ctypes
    from ctypes import wintypes
    user = ctypes.windll.user32
    # Both calls use the caller's DPI awareness. Before pywebview.start these can
    # be virtualized (96 DPI), afterwards physical (144 DPI at 150%).
    rect = wintypes.RECT()
    if not user.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):
        raise OSError("SPI_GETWORKAREA")
    scale = user.GetDpiForSystem() / 96
    return tuple(round(v / scale) for v in (rect.left, rect.top, rect.right, rect.bottom))


def _work_area(webview):
    if sys.platform == "win32":
        try:
            return _win_work_area()
        except (AttributeError, OSError, ZeroDivisionError):
            pass
    if sys.platform == "darwin":
        try:
            from AppKit import NSScreen
            primary = NSScreen.screens()[0]
            frame, visible = primary.frame(), primary.visibleFrame()
            top = round(frame.size.height - visible.origin.y - visible.size.height)
            left = round(visible.origin.x)
            return left, top, left + round(visible.size.width), top + round(visible.size.height)
        except (ImportError, IndexError, AttributeError):
            pass
    screens = webview.screens
    primary = next((s for s in screens if s.x == 0 and s.y == 0), screens[0] if screens else None)
    if primary is None:
        return 0, 0, 1024, 768
    rect = primary.frame
    if hasattr(rect, "Right"):
        return rect.Left, rect.Top, rect.Right, rect.Bottom
    return primary.x, primary.y, primary.x + primary.width, primary.y + primary.height


_CHAT_MIN_SIZE = (480, 520)


@lru_cache(maxsize=None)
def _monitor_types():
    """MONITORINFO and the EnumDisplayMonitors callback type, made once: ctypes keeps every pointer type
    it creates (Python 3.13 for good), and an open docked sidebar lists the displays every two seconds."""
    import ctypes
    from ctypes import wintypes
    from .win_card_motion import _MonitorInfo
    return _MonitorInfo, ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC,
                                            ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)


@lru_cache(maxsize=None)
def _user32():
    """A private user32 function table with full prototypes (pywebview shares ctypes.windll.user32),
    built once for the same reason as _monitor_types."""
    import ctypes
    from ctypes import wintypes
    info, visitor = _monitor_types()
    user = ctypes.WinDLL("user32", use_last_error=True)
    for name, args, result in (
            ("GetDpiForWindow", (wintypes.HWND,), wintypes.UINT),
            ("GetDpiForSystem", (), wintypes.UINT),
            ("SetProcessDPIAware", (), wintypes.BOOL),
            ("EnumDisplayMonitors", (wintypes.HDC, ctypes.POINTER(wintypes.RECT), visitor, wintypes.LPARAM),
             wintypes.BOOL),
            ("GetMonitorInfoW", (wintypes.HMONITOR, ctypes.POINTER(info)), wintypes.BOOL),
            ("ReleaseCapture", (), wintypes.BOOL),
            ("SendMessageW", (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM), wintypes.LPARAM),
            ("GetCursorPos", (ctypes.POINTER(wintypes.POINT),), wintypes.BOOL),
            ("GetAsyncKeyState", (ctypes.c_int,), ctypes.c_short),
            ("GetSystemMetrics", (ctypes.c_int,), ctypes.c_int),
            ("GetWindow", (wintypes.HWND, wintypes.UINT), wintypes.HWND),
            ("GetWindowLongW", (wintypes.HWND, ctypes.c_int), wintypes.LONG),
            ("GetWindowRect", (wintypes.HWND, ctypes.POINTER(wintypes.RECT)), wintypes.BOOL),
            ("GetWindowThreadProcessId", (wintypes.HWND, ctypes.POINTER(wintypes.DWORD)), wintypes.DWORD),
            ("IsIconic", (wintypes.HWND,), wintypes.BOOL),
            ("IsWindowVisible", (wintypes.HWND,), wintypes.BOOL)):
        function = getattr(user, name)
        function.argtypes, function.restype = args, result
    return user


def _win_monitors():
    import ctypes
    MonitorInfo, visitor = _monitor_types()
    user = _user32()
    # pywebview makes the process system DPI aware when the GUI starts. Do it first, so saved places
    # are checked in the coordinates the windows use (an unaware caller gets virtualized ones).
    user.SetProcessDPIAware()
    scale = user.GetDpiForSystem() / 96
    found = []

    def visit(monitor, dc, clip, data):
        info = MonitorInfo()
        info.cbSize = ctypes.sizeof(MonitorInfo)
        if user.GetMonitorInfoW(monitor, ctypes.byref(info)):
            found.append((not info.dwFlags & 1,  # MONITORINFOF_PRIMARY sorts first
                          *(tuple(round(v / scale) for v in (r.left, r.top, r.right, r.bottom))
                            for r in (info.rcMonitor, info.rcWork))))
        return True

    if not user.EnumDisplayMonitors(None, None, visitor(visit), 0) or not found:
        raise OSError("EnumDisplayMonitors")
    found.sort(key=lambda row: row[0])
    return [(bounds, work) for _, bounds, work in found]


def _mac_monitors():
    from AppKit import NSScreen
    screens = NSScreen.screens()
    height = screens[0].frame().size.height

    def box(rect):  # AppKit: origin at the primary display's bottom-left, y upwards
        left, top = round(rect.origin.x), round(height - rect.origin.y - rect.size.height)
        return left, top, left + round(rect.size.width), top + round(rect.size.height)
    return [(box(screen.frame()), box(screen.visibleFrame())) for screen in screens]


def _monitors(webview=None):
    """Every display as (bounds, work area) in pywebview's logical coordinates, the primary first."""
    if sys.platform == "win32":
        try:
            return _win_monitors()
        except (AttributeError, OSError, ZeroDivisionError):
            pass
    elif sys.platform == "darwin":
        try:
            return _mac_monitors()
        except (ImportError, IndexError, AttributeError, TypeError):
            pass
    area = _work_area(webview) if webview is not None else (0, 0, 1024, 768)
    return [(area, area)]


def _geometry(area, drawer=True, chat_size=None):
    left, top, right, bottom = area
    if drawer:
        x, y, width, height = placement.docked(area)
        return width, height, x, y
    width, height = 640, 720
    if isinstance(chat_size, list) and len(chat_size) == 2 and all(type(n) is int and n > 0 for n in chat_size):
        width, height = chat_size
    width, height = min(width, right - left), min(height, bottom - top)
    if sys.platform == "win32":
        least = placement.least(_CHAT_MIN_SIZE, area)
        width, height = max(least[0], width), max(least[1], height)
    return width, height, left + max(0, right - left - width) // 2, top + max(0, bottom - top - height) // 2


def _drawer_reveal(window, webview, api):
    """The sidebar's show step. A minimized sidebar (taskbar, Dock) is brought back first, so that it
    is placed where it then shows: a minimized window keeps its place for later and ignores a move."""
    def show():
        card = api._drawer_card
        if sys.platform == "win32" and str(window.native.WindowState) == "Minimized":
            window.restore()
        elif sys.platform == "darwin" and card is not None and card.motion is not None:
            card.motion.deminiaturize()
        _fit_drawer(api, window, _monitors(webview))
        if api._drawer_quiet and sys.platform == "win32":
            from System import Action
            from .win_dock import show_quietly
            form = window.native
            form.Invoke(Action(lambda: show_quietly(form.Handle.ToInt64())))
        elif api._drawer_quiet and sys.platform == "darwin" and card is not None and card.motion is not None:
            card.motion.order_front()
        else:
            window.show()
    return show


def _chat_reveal(window, api):
    """The chat card's show step. Showing and activating leave a minimized card where it is (on the
    taskbar, in the Dock): bring it back to where it was left. On Windows it is shown before it is
    restored: a card put away while minimized is hidden, and WinForms only records a WindowState set on
    a hidden form, so the form would show again on the taskbar."""
    def show():
        card = api._chat_card
        if card is not None and card.quiet is True:
            if sys.platform == "win32":
                from System import Action
                from .win_dock import show_quietly
                form = window.native
                form.Invoke(Action(lambda: show_quietly(form.Handle.ToInt64())))
            elif sys.platform == "darwin":
                card.motion.order_front()
            return
        if sys.platform == "win32" and str(window.native.WindowState) == "Minimized":
            window.show()
            window.restore()
            return
        if sys.platform == "darwin" and card is not None and card.motion is not None:
            card.motion.deminiaturize()
        window.show()
    return show


def _fit_drawer(api, window, monitors):
    """Before the sidebar shows: docked, it follows its display's current work area; floating, it
    stays unless its top bar has left every work area, then it docks on the primary display, at the
    side it was docked to last (placement.docked_on: floating there if that side is not an outer one).

    Only Card's show step calls this: a sidebar being revealed is cloaked or fully transparent, and a
    visible one is being brought to the front, so on Windows pywebview's resize and move, which show
    and raise the window (SWP_SHOWWINDOW), change nothing the user sees. On macOS the animator places
    it in the current primary display's coordinates: pywebview's move flips y with the primary display
    it saw when the window was made."""
    rect = None
    if api._drawer_dock is None and api._drawer_inner is None:
        rect = placement.restore(api._drawer_rect, monitors)
    if rect is None:
        rect = _docked_place(api, monitors)
    if rect != api._drawer_rect:
        card = api._drawer_card
        if sys.platform == "darwin" and card is not None and card.motion is not None:
            card.motion.place(rect)
        elif api._drawer_quiet and sys.platform == "win32":
            # pywebview's move activates the window (SWP_SHOWWINDOW without SWP_NOACTIVATE); WinForms' does not.
            from System import Action
            form = window.native
            form.Invoke(Action(lambda: _set_form_rect(form, rect)))
        else:
            x, y, width, height = rect
            window.resize(width, height)
            window.move(x, y)
        api._drawer_rect = rect


def _docked_place(api, monitors):
    """Where the sidebar docked at api._drawer_dock goes on these displays (placement.docked_on). If its side is
    not an outer edge any more (a display beside it), it floats there and docks again once the side is outer
    (api._drawer_inner). A display that comes back gets its docked sidebar back (find). An unpinned one changes its
    level with that (_drawer_on_top)."""
    kept, was = api._drawer_dock or api._drawer_inner, _drawer_on_top(api)
    rect, dock, api._drawer_side = placement.docked_on(kept, api._drawer_side, monitors)
    if dock is None:
        api._drawer_dock, api._drawer_inner = None, kept
    else:
        api._drawer_dock, api._drawer_inner = kept or dock, None
    if _drawer_on_top(api) != was:
        _apply_on_top(api)
    return rect


def _animating(card):
    return card.motion is not None and card.motion.origin is not None


def _docked_side(api):
    """The side the sidebar is docked to, for its animator: it slides past that edge, whether or not it tucks itself
    away there (_drawer_pinned). False while it floats."""
    return api._drawer_side if api._drawer_dock is not None else False


def _save_window(data, **values):
    try:
        backends.update_settings(data, values)
    except (OSError, ValueError):
        pass  # The windows remain usable if their local settings cannot be written.


def _drawer_dropped(api, rect, place, monitors):
    """The user released the sidebar at rect: at the outer left or right edge of its display's work area
    it docks there, anywhere else it floats where it was left (and is never tucked away). Kept for the
    next start, with the side it is or was docked to last (drawer_side: where a floating one docks when its
    place is lost). The pin is the user's alone (set_drawer_pinned): no drag changes it."""
    snapped = placement.snap(rect, monitors)
    side, was = api._drawer_side, _drawer_on_top(api)
    if snapped is None:
        target, dock = placement.floating(rect, monitors), None
    else:
        monitor, side = snapped
        target, dock = placement.docked(monitor[1], side), list(monitor[0])
    if target != rect:
        place(target)
    api._drawer_rect, api._drawer_dock, api._drawer_side, api._drawer_inner = target, dock, side, None
    _save_window(api._store.data, drawer_bounds=target,
                 drawer_docked={"monitor": dock, "side": side} if dock else False, drawer_side=side)
    if _drawer_on_top(api) != was:
        _apply_on_top(api)
    api._dock_wake.set()


def _display_list():
    """Every display as _monitors lists them; raises when the system cannot tell (no fallback). On macOS they are read
    on the main thread, as the dock's looks are (mac_dock.on_main): AppKit does not say that NSScreen may be read on
    another, and _redock asks from the watcher's every two seconds. A main thread that does not answer in time
    counts as not telling."""
    if sys.platform != "darwin":
        return _win_monitors()
    from .mac_dock import on_main
    monitors = on_main(_mac_monitors)
    if monitors is None:
        raise OSError("the main thread did not list the displays")
    return monitors


def _redock(api):
    """Windows and macOS, every two seconds: an open, docked sidebar follows taskbar, Dock, scale and display
    changes on its display; tucked away, only its tab moves. A side that is no longer an outer edge (a display
    added beside it, or its display gone and the primary one's side not outer) floats, and comes out if it was
    tucked away, without the keyboard; it docks again once that side is outer again (_docked_place), and stays
    out until the pointer has been on it. A minimized one is placed when it shows again."""
    card, window = api._drawer_card, api._window
    if ((api._drawer_dock is None and api._drawer_inner is None) or not api._drawer_open or card is None
            or window is None):
        return
    try:
        monitors = _display_list()
    except (AttributeError, ImportError, IndexError, OSError, TypeError, ZeroDivisionError):
        return
    docked = api._drawer_dock is not None
    rect = _docked_place(api, monitors)
    if api._drawer_dock is None:
        if api._dock.undocked():
            _reveal_tucked(api, quiet=True)   # nobody asked for it: the application in use keeps the keyboard
        return
    if not docked:
        api._dock.opened()
    if api._dock.phase == "collapsed" and api._dock_native is not None:
        api._dock_native.tab(_tab_rect(api, monitors))
    if (api._dock.tucked or not card.visible or card.closing or _animating(card) or rect == api._drawer_rect
            or (sys.platform != "darwin" and str(window.native.WindowState) == "Minimized")):
        return
    if sys.platform == "darwin":
        card.queue.put((_place_docked, (api, card, rect)))
        return
    api._drawer_rect = rect
    from System import Action
    form = window.native
    form.Invoke(Action(lambda: _set_form_rect(form, rect)))


class _KeptInside:
    """Windows: when displays, scale or taskbar change, a window that the system does not keep in reach, having no
    frame of its own, is moved into its display's work area, and cut to it: else the buttons along its bottom stay
    below the screen (a remote desktop made smaller). When there is room again it goes back to what it was, unless
    the user has moved or sized it since. Between such changes it stays wherever the user puts it."""

    def __init__(self, window):
        self.window, self.monitors, self.wanted, self.placed = window, None, None, None

    def look(self):
        form = self.window.native
        if form is None:
            return   # not made yet
        try:
            monitors = _display_list()
        except (AttributeError, OSError, ZeroDivisionError):
            return
        if self.monitors is None:
            self.monitors = monitors   # it was placed for these just now
        if monitors == self.monitors:
            return
        from System import Action
        with suppress(Exception):   # a window that is going away
            form.BeginInvoke(Action(lambda: self.place(form, monitors)))   # its thread may be waiting to close it (_post_setup)

    def place(self, form, monitors):
        from System.Drawing import Size
        rect = _form_rect(form)
        if rect is None:
            return   # minimized: the next look finds the same change
        self.monitors = monitors
        if rect != self.placed:
            self.wanted = rect
        target = placement.within(self.wanted, monitors)
        scale = _form_scale(form)
        form.MinimumSize = Size(*(round(n * scale) for n in placement.least(
            _CHAT_MIN_SIZE, placement.monitor_of(target, monitors)[1])))
        if target != rect:
            _set_form_rect(form, target)
        self.placed = _form_rect(form)


def _place_docked(api, card, rect):
    """macOS, on the sidebar's worker between presentation steps: the docked place found by _redock, unless an
    animation or the Dock has the window now (then the next look tries again)."""
    if not card.visible or card.closing or _animating(card) or card.motion.miniaturized() is not False:
        return
    card.motion.place(rect)
    api._drawer_rect = rect


def _tab_rect(api, monitors):
    return placement.tab_rect(placement.find(api._drawer_dock, monitors)[1], api._drawer_side)


_DOCK_STEP = 0.1   # seconds between looks at the pointer while a docked sidebar is out, tucked away or sliding
_DOCK_IDLE = 1.0   # otherwise: what a missed wake (_dock_wake) costs at most


def _dock_step(api, now):
    """One look for the docked sidebar (dock.py): keep its state with what the windows are, look at the pointer and
    do what the state answers. Returns the seconds until the next look."""
    dock, native, card = api._dock, api._dock_native, api._drawer_card
    if native is None or card is None:
        return _DOCK_IDLE
    if not api._drawer_open:   # closed by whatever way (tray, quit, hidden while work finishes)
        api._drawer_quiet = False
        if dock.closed():
            native.tab(None)
        return _DOCK_IDLE
    if dock.phase == "closed":
        dock.opened()
    if dock.phase == "collapsing":
        if not card.visible:      # slid out and hidden: the tab takes its place
            dock.settled(False)
            if native.tab(_tab_rect(api, _monitors())) is False:
                api._dock_native = None   # no tab can be shown: never tucked away again, out now
                _untuck(api)
        return _DOCK_STEP
    if dock.phase == "expanding":
        if card.visible and not card.closing and not _animating(card):
            dock.settled(True)
            api._drawer_quiet = False   # only for the show that brought it out
        return _DOCK_STEP
    if dock.phase == "shown" and not dock.docked():
        return _DOCK_IDLE         # floating or pinned: never tucked away
    seen = native.sample()   # (inside, pressed, on_tab), or None: nothing seen this time
    if seen is None:
        dock.unseen()
    elif dock.phase == "shown":
        dock.pointer(seen[0], seen[1], now)
    else:
        dock.tab(seen[2], now)
    action = dock.tick(now)
    if action == "collapse":
        _tuck(api)
    elif action == "expand":
        _reveal_tucked(api, quiet=True)
    return _DOCK_STEP


def _watch_dock(api, stop):
    while not stop.is_set():
        try:
            delay = _dock_step(api, time.monotonic())
        except Exception:
            delay = _DOCK_IDLE   # a window that is going away; the next look sees what is left
        api._dock_wake.wait(delay)
        api._dock_wake.clear()
    with suppress(Exception):
        api._dock_native.close()


def _tuck(api, started_ms=None):
    """Slide a docked sidebar out to its edge: still open (its page gets refreshes), the chat card stays. The state
    is already collapsing (dock.tick or dock.tuck)."""
    with api._window_lock:
        if api._drawer_open and api._dock.phase == "collapsing":
            api._drawer_raised = None
            api._drawer_quiet = False   # a quiet slide back that this cuts short is over
            api._drawer_card.request(False, started_ms=started_ms, fresh=True)
    api._dock_wake.set()


def _reveal_tucked(api, *, quiet, started_ms=None):
    """Bring a tucked-away sidebar out (the state is already expanding). quiet: the pointer did it, the keyboard
    stays where it is; a command activates it as a show does."""
    if api._dock_native is not None:
        api._dock_native.tab(None)
    with api._window_lock:
        if api._drawer_open and api._dock.phase == "expanding":
            api._drawer_quiet = quiet
            api._drawer_card.request(True, started_ms=started_ms)
    api._dock_wake.set()


def _untuck(api, started_ms=None):
    """A command (tray, shortcut, notification, scan, show) for a sidebar tucked away at its edge: it comes out and
    stays until the pointer has been on it. False when it is not tucked away."""
    if not api._drawer_open or not api._dock.tucked or not api._dock.opened():
        return False
    _reveal_tucked(api, quiet=False, started_ms=started_ms)
    return True


def _apply_pin(api, pinned):
    """The pin has been switched. On: a sidebar tucked away at its edge comes out, without the keyboard, and stays.
    Off: a docked one tucks itself away again once the pointer has been on it and left."""
    if pinned != api._drawer_pinned:
        api._drawer_pinned = pinned
        _apply_on_top(api)
        if pinned:
            if api._dock.undocked():
                _reveal_tucked(api, quiet=True)
        elif api._drawer_open:
            api._dock.opened()   # where the pointer was meanwhile has not been looked at
    api._dock_wake.set()


def _dock_follow(api, opened):
    """The sidebar has been opened or closed by a command."""
    if opened:
        api._dock.opened()
    elif api._dock.closed() and api._dock_native is not None:
        api._dock_native.tab(None)
    api._dock_wake.set()


def _form_scale(form):
    return (_user32().GetDpiForWindow(form.Handle.ToInt64()) or 96) / 96


def _form_rect(form):
    """The form's bounds in logical pixels; None while it is minimized or maximized."""
    if str(form.WindowState) != "Normal":
        return None
    scale, bounds = _form_scale(form), form.Bounds
    return [round(v / scale) for v in (bounds.X, bounds.Y, bounds.Width, bounds.Height)]


def _set_form_rect(form, rect):
    scale = _form_scale(form)
    form.SetBounds(*(round(v * scale) for v in rect))


def _win_drag(form):
    """Hand a press on the page's drag area to the system move loop, as a press on a caption would:
    the window follows the pointer natively and WinForms raises ResizeEnd on release."""
    import ctypes
    from ctypes import wintypes
    from System import Action
    user = _user32()

    def begin():
        button = 0x02 if user.GetSystemMetrics(23) else 0x01  # SM_SWAPBUTTON: primary is VK_RBUTTON
        point = wintypes.POINT()
        if not user.GetAsyncKeyState(button) & 0x8000 or not user.GetCursorPos(ctypes.byref(point)):
            return  # Released before this ran: a click, not a drag.
        user.ReleaseCapture()
        user.SendMessageW(form.Handle.ToInt64(), 0xA1, 2,  # WM_NCLBUTTONDOWN, HTCAPTION
                          (point.x & 0xffff) | ((point.y & 0xffff) << 16))
    form.BeginInvoke(Action(begin))


def _watch_drawer_drop(form, api, card):
    start = None

    def begin(sender, event):
        nonlocal start
        start = _form_rect(form)

    def end(sender, event):
        rect = _form_rect(form)
        if rect is not None and rect != start and not _animating(card):
            _drawer_dropped(api, rect, partial(_set_form_rect, form), _monitors())

    form.ResizeBegin += begin
    form.ResizeEnd += end


def _chat_left(api, rect):
    """The user moved or resized the chat card: keep its place for the next start."""
    if rect is None or rect == api._chat_rect:
        return
    api._chat_rect = rect
    _save_window(api._store.data, chat_bounds=rect)


def _watch_chat_bounds(form, api, card):
    """Windows: the system move and size loops (page drag area, frame edges) end in ResizeEnd."""
    start = None

    def begin(sender, event):
        nonlocal start
        start = _form_rect(form)

    def end(sender, event):
        rect = _form_rect(form)
        if rect != start and not _animating(card):
            _chat_left(api, rect)

    form.ResizeBegin += begin
    form.ResizeEnd += end


def _mac_window_moved(api, name, card):
    """On the card's worker, after a page drag or a resize on macOS: keep where the window was left. A
    window in the Dock keeps the place it had."""
    if _animating(card) or card.motion.miniaturized() is True:
        return
    rect = card.motion.bounds()
    if rect is not None and name == "drawer":
        _drawer_dropped(api, rect, card.motion.place, _monitors())
    elif name == "chat":
        _chat_left(api, rect)


def _mac_chat_resized(api, card, width, height):
    """macOS reports every step of a live resize; look at the frame once the steps pause."""
    timer = api._chat_resize
    if timer is not None:
        timer.cancel()
    timer = api._chat_resize = Timer(0.5, card.queue.put, ((_mac_window_moved, (api, "chat", card)),))
    timer.daemon = True
    timer.start()


def _minimize_card(window, card):
    """On the worker of the sidebar or the chat card, between presentation steps: a window that has begun
    to open or close since the click stays as it is. Windows sets WindowState on the form's UI thread, the
    taskbar button stays; macOS miniaturizes the NSWindow on the main thread, into the Dock."""
    if not card.visible or card.closing or _animating(card):
        return
    if sys.platform == "win32":
        from System import Action
        from System.Windows.Forms import FormWindowState
        form = window.native
        form.Invoke(Action(lambda: setattr(form, "WindowState", FormWindowState.Minimized)))
    elif sys.platform == "darwin" and card.motion is not None:
        card.motion.miniaturize()


def _saved_pin(settings):
    """The pin as it was left. Never saved: before it kept the sidebar out it kept it above other windows. One that
    floats stays pinned if it was; a docked one is not, and tucks itself away."""
    if prefs.saved(settings, "drawer_pinned"):
        return prefs.value(settings, "drawer_pinned")
    return prefs.value(settings, "drawer_docked") is False and prefs.value(settings, "drawer_on_top")


def _drawer_on_top(api):
    """Whether the sidebar stays above other windows: pinned, or docked. What slides out where the pointer rests on
    the tab must be seen, and an unpinned one goes away by itself."""
    return api._drawer_pinned or api._drawer_dock is not None


def _apply_on_top(api):
    """Change the open sidebar's level without recreating it. WinForms sets TopMost (SetWindowPos with
    HWND_TOPMOST or HWND_NOTOPMOST) on its UI thread. On macOS the card worker asks the animator, which
    knows whether an open has lowered the window for a moment and must put back the new level later."""
    window, card, on_top = api._window, api._drawer_card, _drawer_on_top(api)
    if window is None or window.native is None:
        return  # Not created yet: the window starts at its level.
    if sys.platform == "win32":
        from System import Action
        form = window.native
        form.Invoke(Action(lambda: setattr(form, "TopMost", on_top)))
    elif sys.platform == "darwin" and card is not None and card.motion is not None:
        card.queue.put((card.motion.pin, (on_top,)))


def _window_icons():
    """开窗时选图标，返回（标题栏用，任务栏用），各跟各的深浅设置；主题在窗口开着时切换，下次开窗才跟上。
    读不到设置时：任务栏当深色（没有这一项的老版 Windows 10 任务栏只有深色），标题栏当浅色（同 pywebview）。"""
    def pick(dark):
        return _ICON_DARK if dark and _ICON_DARK.is_file() else _ICON
    return (pick(dark_mode("AppsUseLightTheme", missing=False)),
            pick(dark_mode("SystemUsesLightTheme", missing=True)))


_SHARP_TASKBAR_SIZES = (24, 48)  # .ico 里现成、像素方正的两档：任务栏在 100% 与 200% 缩放时画的尺寸


def _set_taskbar_icon(window, icon):
    """把窗口的大图标（任务栏用的那个）换成按任务栏深浅选的文件。任务栏只在建按钮时取一次图标，
    所以由 before_show 在界面线程上调用：窗体已建好（WinForms 已设好自己的图标），还没显示。
    尺寸按主任务栏所在显示器的 DPI 算：100% 时 24、200% 时 48，这两档 .ico 里现成，直接给，免得 WinForms
    给的 32 像素被任务栏缩糊；其余缩放（125%、150% 等）沿用 WinForms 本来会给的尺寸（SM_CXICON），只换文件，
    不比原来差。副屏任务栏缩放不同时，它从这同一个图标缩放。只影响图标，失败就保持 WinForms 原来设的。"""
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.WinDLL("user32")  # 自己的函数表：不改 pywebview 共用的 windll.user32 的参数类型
        user32.FindWindowW.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR)
        user32.FindWindowW.restype = wintypes.HWND
        user32.GetSystemMetrics.argtypes = (ctypes.c_int,)
        user32.GetSystemMetrics.restype = ctypes.c_int
        user32.LoadImageW.argtypes = (wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
                                      ctypes.c_int, ctypes.c_int, wintypes.UINT)
        user32.LoadImageW.restype = wintypes.HANDLE
        user32.SendMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
        user32.SendMessageW.restype = wintypes.LPARAM
        hwnd = window.native.Handle.ToInt64()
        size = 0
        if hasattr(user32, "GetDpiForWindow"):  # Windows 10 1607 起
            user32.GetDpiForWindow.argtypes = (wintypes.HWND,)
            user32.GetDpiForWindow.restype = wintypes.UINT
            # 资源管理器按显示器感知 DPI，取到的是任务栏所在显示器的；本进程只按系统 DPI 感知，问自己的窗口不准。
            taskbar = user32.FindWindowW("Shell_TrayWnd", None)
            if taskbar:
                size = round(_TASKBAR_ICON_SIZE * user32.GetDpiForWindow(taskbar) / 96)
        if size not in _SHARP_TASKBAR_SIZES:
            size = user32.GetSystemMetrics(11)  # SM_CXICON：WinForms 设大图标时用的尺寸
        handle = user32.LoadImageW(None, str(icon), 1, size, size, 0x10)  # IMAGE_ICON, LR_LOADFROMFILE
        if handle:
            # 图标句柄随窗口用到进程结束，不销毁。
            user32.SendMessageW(hwnd, 0x0080, 1, handle)  # WM_SETICON, ICON_BIG
    except Exception:  # noqa: BLE001 - 任何失败都只是图标不理想
        pass


def _answer_mac_page_close():
    """macOS: window.close() in a page does what closing its window does (Windows: WindowCloseRequested in
    _windows_surface). pywebview's UI delegate does not answer it. WebKit looks up what a delegate answers when the
    delegate is set, so this comes before the first window. If it fails, only a page that has not connected to the
    backend is affected: its close button does nothing, Cmd+Q still quits."""
    try:
        import objc
        from webview.platforms.cocoa import BrowserView

        def webViewDidClose_(self, webview):
            view = BrowserView.get_instance("webview", webview)
            if view and BrowserView.should_close(view.pywebview_window):
                view.window.close()

        objc.classAddMethods(BrowserView.BrowserDelegate, [
            objc.selector(webViewDidClose_, selector=b"webViewDidClose:", signature=b"v@:@")])
    except Exception:  # noqa: BLE001 - see above
        pass


def _answer_mac_dock_click(api, token):
    """macOS: a click on the Dock icon, or opening Dot Bridge.app again, while the windows are there shows the sidebar.
    AppKit only activates the app, which can leave a full-screen space with nothing to see when the sidebar is closed
    or tucked away. Asked for as "show" (desktop.queue_ui_request): one that is in sight already stays as it is, which
    is what the Dock does elsewhere; the menu bar icon toggles. NSApplication looks up what its delegate answers when
    the delegate is set, so this comes before the first window. If it fails, the menu bar icon still works."""
    try:
        import objc
        from webview.platforms.cocoa import BrowserView
        data = api._store.data

        def show(started_ms):
            try:
                owner = read_json(data / "ui.lock")
                if isinstance(owner, dict) and owner.get("token") == token:
                    desktop.queue_ui_request(data, owner, "show", started_ms=started_ms, opens=True)
            except (OSError, ValueError):
                _log_window(api._store, "dock_click_failed", "drawer")

        def applicationShouldHandleReopen_hasVisibleWindows_(self, app, visible):
            # Not on the main thread: the request waits for a lock that another process may hold.
            Thread(target=show, args=(time.time_ns() // 1_000_000,), name="dotbridge-dock-click", daemon=True).start()
            return True   # AppKit goes on as it did: a minimized window comes back

        yes = objc._C_NSBOOL
        objc.classAddMethods(BrowserView.AppDelegate, [
            objc.selector(applicationShouldHandleReopen_hasVisibleWindows_,
                          selector=b"applicationShouldHandleReopen:hasVisibleWindows:",
                          signature=yes + b"@:@" + yes)])
    except Exception:  # noqa: BLE001 - see above
        pass


def _ico_png(path, side=0):
    """取 .ico 里内嵌的 PNG（side=0 即 256 像素那档）；没有就返回 None。"""
    try:
        ico = path.read_bytes()
        for i in range(struct.unpack_from("<H", ico, 4)[0]):
            width, height, _, _, _, _, size, offset = struct.unpack_from("<BBBBHHII", ico, 6 + 16 * i)
            png = ico[offset:offset + size]
            if width == height == side and len(png) == size and png.startswith(b"\x89PNG\r\n\x1a\n"):
                return png
    except (OSError, struct.error):
        pass
    return None


def _set_mac_dock_icon():
    """macOS：窗口进程是 venv 里的 python，没有自己的 .app，Dock 上是空白的 python 图标；换成 Dot Bridge 的。
    先让 pywebview 的 Cocoa 模块按它自己的顺序建 NSApplication（它要在建之前写深色外观等设置），再换图标。
    菜单栏的应用名由启动时可执行文件所在的 bundle 决定，运行中改不了。只影响外观，失败就保持原样。"""
    try:
        import AppKit
        import Foundation
        import webview.platforms.cocoa  # noqa: F401 - 建 NSApplication 并先写好它的 Info 设置
        png = _ico_png(_ICON)
        if png:
            image = AppKit.NSImage.alloc().initWithData_(Foundation.NSData.dataWithBytes_length_(png, len(png)))
            if image is not None:
                AppKit.NSApplication.sharedApplication().setApplicationIconImage_(image)
    except Exception:  # noqa: BLE001 - 任何失败都只是图标不理想
        pass


def _webview_storage(data, folder="webview"):
    """A fresh WebView2 profile for this window. Called while holding its window lock, so every
    other entry belongs to a window that has closed or is still closing: sharing its profile attaches the
    new window to a browser process that is exiting, or to a folder pywebview is deleting."""
    root = data / folder
    if locations.bundled(locations.root_of_data(data)):
        root = data / "webview" / ("setup" if folder == "setup-webview" else "review")
        if root.resolve() != root:
            raise ValueError(root)
    root.mkdir(parents=True, exist_ok=True)
    for entry in root.iterdir():
        try:
            if entry.is_symlink() or getattr(os.path, "isjunction", lambda _: False)(entry):
                # Remove only the link; rmtree would follow it out of data/.
                try:
                    entry.unlink()
                except OSError:
                    os.rmdir(entry)  # Windows directory symlinks and junctions
            elif entry.is_dir():
                rmtree(entry, ignore_errors=True)
            else:
                unlink(entry)
        except OSError:
            pass  # Still held by a closing window; removed next time.
    return root / f"s-{uuid.uuid4().hex[:12]}"


def _dark(theme):
    if theme != "system":
        return theme == "dark"
    if sys.platform == "win32":
        return dark_mode("AppsUseLightTheme", missing=False)
    if sys.platform == "darwin":
        try:
            from AppKit import NSUserDefaults
            return NSUserDefaults.standardUserDefaults().stringForKey_("AppleInterfaceStyle") == "Dark"
        except (ImportError, AttributeError):
            pass
    return False


def _mac_vibrancy():
    try:
        from AppKit import NSVisualEffectView, NSWorkspace
        return bool(NSVisualEffectView) and not NSWorkspace.sharedWorkspace().accessibilityDisplayShouldReduceTransparency()
    except (ImportError, AttributeError):
        return False


def _dwm_card(hwnd, dark):
    import ctypes as c
    from ctypes import wintypes
    dwm = c.windll.dwmapi
    hwnd = wintypes.HWND(hwnd)

    def attr(key, value):
        n = c.c_int(value)
        return dwm.DwmSetWindowAttribute(hwnd, key, c.byref(n), c.sizeof(n)) == 0

    attr(20, int(dark))
    attr(2, 2)  # DWMNCRP_ENABLED: DWM owns the shadow on the frameless form.
    attr(3, 1)  # DWMWA_TRANSITIONS_FORCEDISABLED: Dot Bridge times the reveal and hide.
    attr(33, 2)
    attr(34, -2)  # DWMWA_COLOR_NONE: suppress the compositor's one-pixel outline.
    attr(38, 1)  # DWMSBT_NONE: acrylic and Mica paint the entire HWND.
    margins = (c.c_int * 4)(1, 1, 1, 1)  # Minimal frame for the native drop shadow.
    dwm.DwmExtendFrameIntoClientArea(hwnd, c.byref(margins))


def _card_color(dark):
    return "#16181D" if dark else "#FCFCFD"  # dotbridge.css --surface-solid


# The tab of a tucked-away sidebar, by theme (light, dark): dotbridge.css --blue #2563EB and #60A5FA as a Windows
# COLORREF (0x00BBGGRR) and as macOS sRGB components.
_TAB_COLORS = {False: (0x00EB6325, (0x25 / 255, 0x63 / 255, 0xEB / 255)),
               True: (0x00FAA560, (0x60 / 255, 0xA5 / 255, 0xFA / 255))}


def _cloak(window, hidden):
    import ctypes
    value = ctypes.c_int(hidden)
    hwnd = ctypes.c_void_p(window.native.Handle.ToInt64())
    return ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 13, ctypes.byref(value), ctypes.sizeof(value)) == 0


def _prime_windows(window, card):
    # WinForms in pywebview 6.2.1 implements hidden=True by changing Opacity
    # around Show/Hide. That can recreate the HWND during controller creation
    # (HRESULT 0x80070578). Keep the handle stable through its first Shown.
    import ctypes
    if not _cloak(window, True):
        return
    form = window.native
    hwnd = ctypes.c_void_p(form.Handle.ToInt64())
    user = ctypes.WinDLL("user32")
    style = user.GetWindowLongW(hwnd, -20)
    user.SetWindowLongW(hwnd, -20, (style | 0x08000080) & ~0x00040000)  # NOACTIVATE | TOOLWINDOW

    def park():
        from System import Action
        def hide():
            form.Hide()
            user.SetWindowLongW(hwnd, -20, style)
            window.hidden = True
        form.Invoke(Action(hide))

    card.park = park
    # Keep WebView2's viewport active during the first navigation. The HWND
    # remains cloaked and absent from the taskbar until the renderer is ready.
    window.hidden = False


def _paint_frame(window, done):
    # A one-pixel compositor readback also works when occlusion throttles rAF.
    # Discard the result; the completed capture is our frame fence.
    from System import Action, Array
    from System.Threading.Tasks import Task
    form = window.native

    def capture():
        try:
            task = form.webview.CoreWebView2.CallDevToolsProtocolMethodAsync(
                "Page.captureScreenshot", '{"clip":{"x":0,"y":0,"width":1,"height":1,"scale":1}}')
            completed = Task.WhenAny(Array[Task]([task, Task.Delay(1000)]))
            completed.ContinueWith(Action[Task[Task]](
                lambda result: done(result.Result == task and not task.IsFaulted and not task.IsCanceled)))
        except Exception:
            done(False)
    form.BeginInvoke(Action(capture))


def _surface(form, dark):
    from System.Drawing import ColorTranslator
    solid = ColorTranslator.FromHtml(_card_color(dark))
    form.BackColor = solid
    form.webview.DefaultBackgroundColor = solid
    try:
        _dwm_card(form.Handle.ToInt64(), dark)
    except (OSError, AttributeError):
        pass  # Older DWM versions can still present the opaque card.


def _enable_chat_resize(form, *, overlay=False):
    """Only the wizard reserves a WinForms border. Chat uses WebView2 edge targets."""
    import ctypes
    from System.Drawing import Size
    from System.Windows.Forms import Cursors, MouseButtons, Padding

    hwnd = ctypes.c_void_p(form.Handle.ToInt64())
    user = ctypes.windll.user32
    # WM_NCLBUTTONDOWN hit codes and their system resize cursors.
    edges = {(-1, -1): (13, Cursors.SizeNWSE), (0, -1): (12, Cursors.SizeNS), (1, -1): (14, Cursors.SizeNESW),
             (-1, 0): (10, Cursors.SizeWE), (1, 0): (11, Cursors.SizeWE),
             (-1, 1): (16, Cursors.SizeNESW), (0, 1): (15, Cursors.SizeNS), (1, 1): (17, Cursors.SizeNWSE)}

    def scale_frame(dpi):
        form.Padding = Padding(0 if overlay else max(1, round(6 * dpi / 96)))
        area = form.Bounds
        work = placement.monitor_of([round(n * 96 / dpi) for n in (area.X, area.Y, area.Width, area.Height)],
                                    _monitors())[1]
        form.MinimumSize = Size(*(round(n * dpi / 96) for n in placement.least(_CHAT_MIN_SIZE, work)))

    def edge_at(event):
        edge = form.Padding.Left
        size = form.ClientSize
        if not (0 <= event.X < size.Width and 0 <= event.Y < size.Height):
            return None
        x = -1 if event.X < edge else int(event.X >= size.Width - edge)
        y = -1 if event.Y < edge else int(event.Y >= size.Height - edge)
        return edges.get((x, y))

    def hover(sender, event):
        hit = edge_at(event)
        form.Cursor = hit[1] if hit else Cursors.Default

    def leave(sender, event):
        form.Cursor = Cursors.Default

    def press(sender, event):
        hit = edge_at(event)
        if event.Button == MouseButtons.Left and hit:
            point = form.PointToScreen(event.Location)
            position = (point.X & 0xffff) | ((point.Y & 0xffff) << 16)
            user.ReleaseCapture()
            user.SendMessageW(hwnd, 0xA1, hit[0], position)

    scale_frame(user.GetDpiForWindow(hwnd) or 96)
    form.DpiChanged += lambda sender, event: scale_frame(event.DeviceDpiNew)
    if overlay:
        return
    form.MouseMove += hover
    form.MouseLeave += leave
    form.MouseDown += press


def _window_language(api):
    """The language of a native window's title and messages: the one its pages show."""
    return api._ui_language()


def _windows_surface(window, api, card=None):
    from System.Windows.Forms import DockStyle, Label
    from System.Drawing import Color
    form = window.native
    # WinForms applies its original caption/border after setting Size, then
    # removes those non-client pixels for frameless windows. Restore outer bounds.
    import ctypes
    scale = ctypes.windll.user32.GetDpiForWindow(form.Handle.ToInt32()) / 96
    form.SetBounds(*(round(v * scale) for v in
                     (window.initial_x, window.initial_y, window.initial_width, window.initial_height)))
    _surface(form, _dark(api.client_theme()))
    if card:
        from .win_card_motion import WindowMotion
        card.motion = WindowMotion(form.Handle.ToInt64(), card.name)
        if card.name == "chat":
            _enable_chat_resize(form, overlay=True)
            _watch_chat_bounds(form, api, card)
        else:
            card.motion.docked = partial(_docked_side, api)
            _watch_drawer_drop(form, api, card)
        _prime_windows(window, card)
    else:
        _enable_chat_resize(form)  # The wizard keeps no place of its own.
    failure = Label()
    failure.Text = t("api_window_opening", _window_language(api))
    failure.Dock = DockStyle.Fill
    failure.ForeColor = Color.White if _dark(api.client_theme()) else Color.Black
    form.Controls.Add(failure)
    failure.BringToFront()
    if card:
        def paint_error(visible):
            from System import Action
            text = t("api_window_paint_failed", _window_language(api)) if visible else None   # the language now
            def update():
                failure.Visible = visible
                if visible:
                    failure.Text = text
                    failure.BringToFront()
            form.Invoke(Action(update))
        card.paint_error = paint_error

    def navigation(sender, event):
        dark = _dark(api.client_theme())
        _surface(form, dark)
        failure.Visible = not event.IsSuccess
        if not event.IsSuccess:
            failure.Text = t("api_window_load_failed", _window_language(api))   # the language now
            failure.ForeColor = Color.White if dark else Color.Black
            failure.BringToFront()
            if card:
                card.navigation_failed()

    def initialized(sender, event):
        if not event.IsSuccess:
            navigation(sender, event)
            return
        # window.close() in the page: what closing the window does. It needs no answer from the backend, so the
        # close button works while the page has not connected, too.
        from System import Action
        form.webview.CoreWebView2.WindowCloseRequested += lambda sender, event: form.BeginInvoke(Action(form.Close))

    form.webview.NavigationCompleted += navigation
    form.webview.CoreWebView2InitializationCompleted += initialized


_HAN = re.compile("[一-龥]")  # i18n: wire


@lru_cache(maxsize=None)
def _filled_messages(lang):
    """Patterns for the catalog messages of lang that take values around fixed Chinese words, as filled in."""
    patterns = []
    for value in i18n.CATALOGS[lang].values():
        for text in value.values() if isinstance(value, dict) else (value,):
            try:
                pieces = list(Formatter().parse(text))
            except ValueError:
                continue
            if (any(field is not None for _, field, _, _ in pieces)
                    and _HAN.search("".join(literal for literal, _, _, _ in pieces))):
                patterns.append(re.compile("".join(re.escape(literal) + ("" if field is None else ".+?")
                                                   for literal, field, _, _ in pieces), re.DOTALL))
    return tuple(patterns)


def _client_result(api, name, operation, *args, **kwargs):
    result = operation(api, *args, **kwargs)
    joining = name.startswith(("client_add_group", "client_create_bridge", "client_create_subgroup",
                               "client_write_request"))
    if not isinstance(result, dict) or not (joining or name in SETUP_METHODS or name == "get_settings"):
        return result
    lang = api._lang()

    def unknown(message):
        # Raw Chinese that no catalog knows, judged the same way in every language (English is the probe).
        # A message of the reader's catalog, filled in with values (t(key, lang, name=…)), is known too.
        return (isinstance(message, str) and _HAN.search(message)
                and not re.search("[ぁ-ヿ]", message) and i18n.diagnostic(message, "en") == message  # i18n: wire
                and message not in i18n.CATALOGS[lang].values()
                and not any(pattern.fullmatch(message) for pattern in _filled_messages(lang)))

    if lang == "zh":
        # The sentence stays; the code only tells the page that this is the fallback case.
        if joining and unknown(result.get("error")) and "code" not in result:
            return dict(result, code="join_failed")
        return result

    def translate(row):
        row = dict(row)
        if row.get("error"):
            message = i18n.diagnostic(row["error"], lang)
            if unknown(row["error"]):
                message = t("join_failed" if joining else "操作失败，请检查网络、磁盘或权限", lang)
                if joining:
                    row.setdefault("code", "join_failed")
            row["error"] = message
        if "masked_tail" in row:
            row["masked_tail"] = "••••" if row.get("configured") else None
        if isinstance(row.get("id"), str) and isinstance(row.get("label"), str):
            row["label"] = backends.entry_label(row["id"], row["label"], lang)
        if row.get("available") is False and row.get("detail"):
            row["detail"] = i18n.diagnostic(row["detail"], lang)
        return row

    # Only presentation fields are translated. Never modify a preview, path or payload.
    localized = translate(result)
    for key in ("api", "providers", "options"):
        if isinstance(result.get(key), list):
            localized[key] = [translate(row) for row in result[key]]
    for key in ("git", "gh", "github", "python"):
        if isinstance(result.get(key), dict):
            localized[key] = translate(result[key])
    return localized


def _expose(window, api, methods=_METHODS):
    functions = []
    for name in methods:
        method = getattr(api, name)
        function = partial(_client_result, api, name, _read(getattr(type(api), name)))
        function.__name__ = name
        function.__signature__ = signature(method)
        functions.append(function)
    window.expose(*functions)


def _can_popup(api):
    if api._present_chat is None:
        return False
    if sys.platform == "win32":
        from .win_dock import full_screen
        return not full_screen()
    if sys.platform == "darwin":
        motion = api._chat_card and api._chat_card.motion
        with suppress(OSError):
            return bool(motion and motion.on_active_space() is True and motion.miniaturized() is False)
    return False


def _chat_in_view(api):
    if not api._chat_open:
        return False
    try:
        if sys.platform == "win32" and api._chat_window is not None:
            form = api._chat_window.native
            return str(form.WindowState) != "Minimized" and form.Visible
        if sys.platform == "darwin" and api._chat_card and api._chat_card.motion:
            return api._chat_card.motion.visible()
    except (AttributeError, OSError):
        pass
    return None  # Unknown visibility: refresh without changing groups.


def _mail_still_eligible(api, group, key):
    state, items = api._checked_queue()
    item = next((i for i in items if i["repo"] == group and api._store.item_key(i) == key), None)
    return (item is not None and key not in quiet_keys(state)
            and notices.popup_allowed(api._settings(), state, item, api._repos[group].get("me")))


def _mail_open(api, focus, started_ms):
    group, key = focus["group"], focus["automatic"]
    if group not in api._repos:
        return
    if key is None:   # explicit click, even after the message has been read
        return api._show_chat(api._group_chat_target(group, None), started_ms)
    current, opened = api._chat_target, api._chat_open
    if _can_popup(api) and _mail_still_eligible(api, group, key):
        in_view = _chat_in_view(api)
        if in_view is not False:
            # Keep the current page, including any submission in progress. No reveal animation.
            api._refresh(groups=[group])
            if not in_view or api._leaving.over or not api._chat_open:
                return
            if sys.platform == "win32":
                from System import Action
                from .win_dock import raise_quietly
                form = api._chat_window.native
                form.Invoke(Action(lambda: raise_quietly(form.Handle.ToInt64())))
            elif sys.platform == "darwin":
                api._chat_card.motion.order_front()
            return
        # Card.prepare switches composers and saves the previous group's draft.
        same = current and current.get("group") == group
        keep = opened and same
        if current and not same:
            keep = not _page_agrees(api._chat_window, "canSwitchForMail")
        target = current if keep else api._group_chat_target(group, None)
        # The user may have restored or changed chats while the page answered.
        if _chat_in_view(api) is False:
            with api._window_lock:
                if api._chat_target is current and api._chat_open == opened and not api._leaving.over:
                    if keep and opened:
                        # No prepare: reveal the existing page and let Card refresh it in place.
                        api._present_chat(True, None, started_ms, quiet=True)
                        return
                    return api._show_chat(target, started_ms, quiet=True)
    api._refresh(groups=[group])


@_windows_only
def _scan_open(api, focus):
    # Revalidate the focus if a letter or warning changed while the shell started.
    started_ms = time.time_ns() // 1_000_000
    if isinstance(focus, dict):
        try:
            return _mail_open(api, focus, started_ms)
        except Exception as error:
            with suppress(Exception):
                api._store.log_event("mail_open", error=type(error).__name__)
            return
    if not isinstance(focus, list) or len(focus) != 2:
        return
    if isinstance(focus[1], str) and focus[1].startswith(changes.WARNING_FOCUS_PREFIX):
        try:
            result = api._show_chat(api._group_chat_target(*focus), started_ms)
        except ValueError:
            return  # A late warning must not change either window's visibility.
        _untuck(api)   # a sidebar tucked away at its edge comes out with the card; a closed one stays closed
        return result
    for item in api._checked_queue()[1]:
        if [item["repo"], item["filename"]] == focus:
            result = api._show_chat(api._group_chat_target(*focus), started_ms)
            _untuck(api)
            return result


def _deliver_outbox(api, stop):
    def quitting():   # whatever else is still finished: the rest goes out at the next start
        resident = getattr(api, "_resident", None)
        return (stop.is_set() or api._leaving.hidden or api._leaving.over
                or bool(resident and resident.tray.scheduler and resident.tray.scheduler.stop.is_set() is True))

    last_mentions = 0
    while not stop.is_set():
        try:
            state = api._store.read()
            groups = {r["group"] for r in state["outbox"].values()
                      if r["kind"] != "device" and r["status"] == "pending"}
            check_mentions = time.monotonic() >= last_mentions
            if check_mentions:
                groups.update(json.loads(k)[0] for k in state["mention_retries"])
                last_mentions = time.monotonic() + 30
            for group in sorted(groups):
                repo = api._repos.get(group)
                if not repo or quitting():
                    continue
                with api._leaving.work("outbox") as running:   # closed windows wait for a letter that is being sent
                    if not running:
                        return
                    with api._store.broadcasting():
                        changed = outbox.drain_group(api._config, repo, api._store, config_path=api._config_path,
                                                     quitting=quitting)
                if changed:
                    api._refresh(groups=[group], kinds=["history", "pending", "notices"])
                if (changed or check_mentions) and not quitting():
                    with api._store.broadcasting():
                        reminded = outbox.deliver_mentions(api._config, repo, api._store, config_path=api._config_path,
                                                           quitting=quitting)
                    if reminded:
                        api._refresh(groups=[group], kinds=["history"])
        except Exception as error:
            try:
                api._store.log("后台投递暂缓：" + str(error)[:300])  # i18n: log
            except OSError:
                pass  # A temporarily unavailable data directory must not stop the worker.
        try:   # up when a letter's undo window ends, not up to 5 seconds later
            wait = outbox.wait_seconds(api._store.read(), 5)
        except (OSError, ValueError):
            wait = 5
        api._outbox_wake.wait(wait)
        api._outbox_wake.clear()


def _watch_devices(api, stop, *, setup=False):
    """Keep device mail independent of group deliveries and the full scan schedule."""
    from . import devices, remote_groups
    store = api._store
    wake = api._device_wake
    shell = FileLock(store.data / "ui.lock", stale_after=None)
    mode = None
    next_probe = fast_until = 0
    failures = 0
    told = None

    def show_what_changed(state):   # before it failed
        with suppress(Exception):
            if state is not None and _device_snapshot(store.read()) != _device_snapshot(state):
                api._refresh(groups=[], kinds=["devices"])

    while not stop.is_set():
        if not setup and api._leaving.hidden:   # quit: nothing is sent or received until it is opened again
            stop.wait(1)
            continue
        wake.clear()
        delay = 5
        state = None
        try:
            state = store.read()
            data = state.get("devices", {})
            pairing = data.get("status") == "waiting"
            if setup and (not pairing or shell.observed_active()):
                # An existing drawer also watches incoming approvals while hidden.
                wake.wait(delay)
                continue
            chat = api._chat_open and bool((api._chat_target or {}).get("device"))
            visible = api._drawer_open or chat or setup
            current = (data.get("status"), visible, chat, data.get("repo", {}).get("me"))
            now = time.monotonic()
            if current != mode:
                mode, next_probe, fast_until, failures = current, now, now + 120, 0
            due = data.get("status") in ("active", "waiting") and now >= next_probe
            changed = False
            if data and not stop.is_set():
                with store.broadcasting():
                    if not setup and devices.drain(api._config, store, state):
                        changed = True
                    elif due:
                        changed = devices.poll(api._config, store, data)
            if changed:
                api._refresh(groups=[], kinds=["devices"])
                health.ring(store.data)
                fast_until = time.monotonic() + 120
            if changed or due:
                now = time.monotonic()
                interval = 2 if pairing or chat else 4
                if now >= fast_until:
                    interval = 10
                if not visible and not pairing:
                    interval = 20
                next_probe, failures = now + interval, 0
            if next_probe > time.monotonic():
                delay = min(delay, max(0.1, next_probe - time.monotonic()))
            # One that did not go out is tried again when it is due, not up to a delay later.
            delay = outbox.wait_seconds(state, delay, device=True)
            # What the user's other computers sent to a remote group here. After the exchange has been shown, and
            # apart from it: a failure here hides and slows nothing of it. The receipt goes out with the next round,
            # at once.
            if data and not setup and not stop.is_set():
                started = False
                try:
                    with store.broadcasting():
                        started = remote_groups.run_due(api._config, store)
                except LockBusy:
                    raise
                except Exception as error:
                    if told != repr(error):
                        told = repr(error)
                        with suppress(OSError):
                            store.log("远程群组暂缓：" + told[:300])  # i18n: log
                    show_what_changed(state)
                if started:
                    api._refresh(groups=[], kinds=["devices"])
                    health.ring(store.data)
                    wake.set()
        except LockBusy:
            delay = 1
        except Exception:
            # A failed ref probe does not change verification or wall health.
            # Delivery and full sync can record an alarm or a retry before failing.
            failures = min(4, failures + 1)
            next_probe = time.monotonic() + 5 * 2 ** failures
            show_what_changed(state)
        wake.wait(delay)


def _watch_live(api, stop):
    """What goes on in the sessions of the remote groups, here and on the user's other computers, and what they ask
    (remote_live). Its own thread: the exchange of messages may take a while, an answer should not."""
    from . import remote_live
    live = remote_live.Live(api._config, api._store)
    while not stop.is_set():
        delay = 5
        api._live_wake.clear()
        if not api._leaving.hidden:
            try:
                target = (api._chat_target or {}).get("device", "") if api._chat_open else ""
                delay, changed = live.turn(watched=target.startswith("remote:"))
                if changed:
                    api._refresh(groups=[], kinds=["devices"])
                    health.ring(api._store.data)
            except Exception:
                delay = 20   # what cannot be read this moment is looked at again
        api._live_wake.wait(delay)
    live.close()


def _show_panel(api, panel):
    """The tray asks the sidebar to show this on top: its balloon has been clicked, or it has checked for updates."""
    window = api._window
    with suppress(Exception):
        if window is not None and window.events.loaded.is_set():
            window.run_js("window.DotBridgeV2 && window.DotBridgeV2.show && window.DotBridgeV2.show("
                          + json.dumps(panel) + ")")


def _device_snapshot(state):
    jobs = {key: row for key, row in state["outbox"].items() if row.get("kind") == "device"}
    return state.get("devices"), jobs, state.get("device_files")


def _watch_ui(api, token, stop, wait_request=None):
    data = api._store.data
    directory = data / "ui-requests"
    paths = [data / "state.json", locations.settings_file(data),
             *(data / name for name in ("health.json", "queue", desktop.SCAN_ASKED))]
    previous = None
    device_snapshot = None
    tray_path, tray_seen, hotkey_failed = data / "tray.json", None, None
    if api._config_path is not None:
        paths.append(api._config_path)
    previous_dark = None
    next_theme_check = 0
    next_display_check = 0
    chat_kept = None
    next_refresh = 0
    # A session woken for a handoff, taking it in, starting or ending changes these folders: the records follow at
    # once (handoff.settle_sessions writes state.json, which refreshes the windows below).
    sessions = [Path(f(data)) for f in (session_inbox.claimed_dir, session_inbox.sessions_dir, session_inbox.rung_dir)]
    sessions_seen = None
    update = os.environ.pop("DOTBRIDGE_UPDATE_TOKEN", "") if api._resident else ""
    while not (stop.is_set() if wait_request else stop.wait(0.12)):
        try:
            # The launcher waits for both the WebView event loop and the tray icon.
            if update and api._resident.tray.icon_ok and not api._resident.stopped.is_set():
                if len(update) == 32 and all(c in "0123456789abcdef" for c in update):
                    (api._store.data / ("update-ready-" + update)).touch()
                update = ""
            if api._resident and api._resident.stopped.is_set() and not api._resident.detached:
                # The tray has quit. Once: windows that are asked for again before this process ends live on.
                api._resident.detached = True
                api._quit_shell()
                if stop.is_set():
                    return
            for path in sorted(directory.glob("*.json")):
                try:
                    request = read_json(path)
                except ValueError:
                    request = None
                if not isinstance(request, dict):
                    path.unlink(missing_ok=True)
                    continue
                if request.get("token") == token:
                    if request.get("action") == "quit":   # the tray's menu, from a process of its own
                        path.unlink(missing_ok=True)
                        api._quit_shell()
                        if stop.is_set():
                            return
                    elif request.get("action") == "show":
                        # Enter on the tray icon or a clicked balloon opens Dot Bridge: it scans, as a click does, if
                        # it brings the sidebar into sight (closed, or tucked away at its edge until now).
                        opening = request.get("opens") is True and not (api._drawer_open and not api._dock.tucked)
                        elsewhere = api._drawer_open and _drawer_elsewhere(api, request.get("in_sight"))
                        api.toggle_drawer(True)
                        if elsewhere:
                            api._drawer_card.reappear(request.get("started_ms"))
                        if opening:
                            desktop.scan_on_open(data)   # the sidebar's page, refreshed once it is out, says scanning
                        api._refresh(drawer_only=True, groups=[], kinds=["setup"])
                        if request.get("panel") in ("notices", "update"):
                            _show_panel(api, request["panel"])
                    elif request.get("action") in ("toggle", "hotkey"):
                        # Opened from the tray or with the shortcut, or brought out from its edge, where it was
                        # tucked away: it scans. Sliding out under the pointer on its tab (_dock_step) is no opening.
                        shown = api._drawer_open and not api._dock.tucked
                        _toggle_requested(api, request.get("started_ms"), hotkey=request["action"] == "hotkey",
                                          in_sight=request.get("in_sight"))
                        if not shown and api._drawer_open and not api._dock.tucked:
                            desktop.scan_on_open(data)
                    elif request.get("action") == "scan":
                        _scan_open(api, request.get("focus"))
                path.unlink(missing_ok=True)   # only now: while it is there, the process does not end (_last_look)
            taken = tuple(p.stat().st_mtime_ns if p.is_dir() else None for p in sessions)
            if taken != sessions_seen:
                sessions_seen = taken
                with suppress(OSError, ValueError):
                    handoff.settle_sessions(api._store, api._config, config_path=api._config_path)
            if not (api._drawer_open or api._chat_open):
                continue
            # External processes publish atomically. Only changing files trigger
            # a bridge call. Neither renderer has to poll the backend for mail.
            stamp = tuple(p.stat().st_mtime_ns if p.exists() else None for p in paths)
            if api._config_path is not None and (previous is None or stamp[-1] != previous[-1]):
                # 命令行也可以增删群组；发布后的配置由常驻窗口重新读取。
                if not api._write_lock.acquire(blocking=False):
                    continue
                try:
                    api._reload_groups()
                finally:
                    api._write_lock.release()
            due = time.monotonic() >= next_refresh
            seen = tray_path.stat().st_mtime_ns if tray_path.exists() else None
            if seen != tray_seen:
                # The tray writes its record every minute; the page shows only a shortcut that another program holds
                # (drawer_data's hotkey_ready), and a change of that is drawn at once.
                tray_seen, record = seen, health.read(tray_path)
                failed = record.get("hotkey_failed") if isinstance(record, dict) else None
                due, hotkey_failed = due or failed != hotkey_failed, failed
            devices_changed = False
            if previous is None or stamp[0] != previous[0]:
                snapshot = _device_snapshot(api._store.read())
                devices_changed = previous is not None and snapshot != device_snapshot
                device_snapshot = snapshot
            local = (previous and stamp[1:3] == previous[1:3] and stamp[4:] == previous[4:]
                     and api._store.already_broadcast((previous[0], previous[3]), (stamp[0], stamp[3])))
            # A long-running upload broadcasts only on completion. Surface
            # intermediate outbox checkpoints while its worker is still busy.
            uploading = devices_changed and any(job.get("sources") and "sig" not in job["envelope"]
                                                 for job in device_snapshot[1].values())
            if local and not due and not uploading:
                previous = stamp
            if stamp != previous or due:
                if previous is None or stamp[1] != previous[1]:
                    next_theme_check = 0
                previous = stamp
                next_refresh = time.monotonic() + 30
                # A scan can publish group and device changes in the same round.
                if devices_changed:
                    api._refresh(kinds=["devices"])
                else:
                    api._refresh()
            if sys.platform in ("win32", "darwin") and time.monotonic() >= next_theme_check:
                next_theme_check = time.monotonic() + 5
                dark = _dark(api.client_theme())
                if dark != previous_dark:
                    if sys.platform == "win32":
                        from System import Action
                        for win in (api._window, api._chat_window):
                            if win.native is not None and win.events.loaded.is_set():
                                form = win.native
                                form.Invoke(Action(lambda: _surface(form, dark)))
                    if api._dock_native is not None:   # the tab of a tucked-away sidebar, in the theme's accent
                        api._dock_native.recolor(_TAB_COLORS[dark][1 if sys.platform == "darwin" else 0])
                    previous_dark = dark
            if sys.platform in ("win32", "darwin") and time.monotonic() >= next_display_check:
                next_display_check = time.monotonic() + 2  # taskbar, Dock, scale and display changes
                _redock(api)
                chat = api._chat_window
                if sys.platform == "win32" and chat is not None:
                    chat_kept = chat_kept or _KeptInside(chat)
                    if api._chat_card is None or not _animating(api._chat_card):
                        chat_kept.look()
        except Exception:
            if stop.is_set():
                return  # A native form may have been disposed during theme application.
        finally:
            if wait_request and not stop.is_set():
                wait_request(0.12 if api._write_lock.locked() else 1)


def _win_buried(hwnd):
    """Whether a window is minimized or partly covered by another application's window. Windows that
    could not be below it anyway are skipped: hidden, minimized, cloaked, click-through ones, those
    always on top, and this process's own. A window that is itself always on top is never buried."""
    import ctypes
    from ctypes import wintypes
    user, dwm = _user32(), ctypes.WinDLL("dwmapi")
    dwm.DwmGetWindowAttribute.argtypes = (wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD)
    dwm.DwmGetWindowAttribute.restype = ctypes.c_long

    def frame(window, extended):
        # DWMWA_EXTENDED_FRAME_BOUNDS leaves out invisible resize borders and, unlike GetWindowRect in this
        # system DPI aware process, is never DPI-virtualized: frames are compared only with their own kind.
        rect = wintypes.RECT()
        if extended:
            failed = dwm.DwmGetWindowAttribute(window, 9, ctypes.byref(rect), ctypes.sizeof(rect))
        else:
            failed = not user.GetWindowRect(window, ctypes.byref(rect))
        return None if failed else (rect.left, rect.top, rect.right, rect.bottom)

    def cloaked(window):
        value = wintypes.DWORD()
        return not dwm.DwmGetWindowAttribute(window, 14, ctypes.byref(value), ctypes.sizeof(value)) and value.value

    def process(window):
        value = wintypes.DWORD()
        user.GetWindowThreadProcessId(window, ctypes.byref(value))
        return value.value

    if user.IsIconic(hwnd):
        return True
    extended = True
    mine = frame(hwnd, extended)
    if mine is None:
        extended = False
        mine = frame(hwnd, extended)
    if mine is None or user.GetWindowLongW(hwnd, -20) & 0x8:  # WS_EX_TOPMOST: pinned
        return False
    own, other = process(hwnd), hwnd
    for _ in range(1024):
        other = user.GetWindow(other, 3)  # GW_HWNDPREV: the next window above
        if not other:
            return False
        if (not user.IsWindowVisible(other) or user.IsIconic(other) or cloaked(other) or process(other) == own
                or user.GetWindowLongW(other, -20) & 0x28):  # WS_EX_TOPMOST | WS_EX_TRANSPARENT
            continue
        box = frame(other, extended)  # None: no frame of the same kind, not compared
        if box and min(mine[2], box[2]) > max(mine[0], box[0]) and min(mine[3], box[3]) > max(mine[1], box[1]):
            return True
    return False


def _drawer_buried(api):
    """The sidebar is open and settled, but out of sight: on Windows minimized or behind another
    application, on macOS minimized into the Dock."""
    card = api._drawer_card
    if (sys.platform not in ("win32", "darwin") or card is None or card.motion is None or not card.visible
            or card.closing or _animating(card)):
        return False
    try:
        if sys.platform == "darwin":
            return card.motion.miniaturized() is True
        return _win_buried(card.motion.hwnd)
    except (AttributeError, OSError):
        return False


def _drawer_elsewhere(api, in_sight):
    """macOS: the sidebar is open and settled, but in another space than the one in front, such as on the desktop
    while the user is in a full-screen app. in_sight was read before the click activated this app: by now macOS may
    be on its way to the sidebar's space."""
    card = api._drawer_card
    if (sys.platform != "darwin" or card is None or card.motion is None or not card.visible or card.closing
            or _animating(card)):
        return False
    try:
        return in_sight is False or card.motion.on_active_space() is False
    except (AttributeError, OSError):
        return False


_RAISE_AGAIN = 1.5  # seconds: asked again this soon after a raise and still covered, the sidebar is put away
_OVERTAKEN = 5.0    # seconds: a toggle older than this when it arrives (or a time that is none) is not compared


def _overtaken(api, started_ms):
    """A toggle given while the docked sidebar was out, which the pointer has tucked away at its edge since: the
    pointer is away from it meanwhile (on the tray icon, the menu bar), and a request takes a moment to arrive
    (the Windows tray, which first waits for a double click, sends it only while the sidebar is still out). What
    the toggle asked for is done; brought out now, the sidebar would stay out, the pointer being elsewhere.
    started_ms is on the wall clock, the dock's times are monotonic."""
    if started_ms is None:
        return False
    ago = (time.time_ns() - started_ms * 1_000_000) / 1e9
    return 0 <= ago <= _OVERTAKEN and api._dock.tucked_since(time.monotonic() - ago)


@_windows_only
def _toggle_requested(api, started_ms, *, hotkey=False, in_sight=None):
    started_ms = started_ms if type(started_ms) is int else None
    api._drawer_quiet = False
    if api._drawer_open and _drawer_buried(api):
        now = time.monotonic()
        if api._drawer_raised is None or now - api._drawer_raised >= _RAISE_AGAIN:
            # Tray, hotkey and Start menu bring a sidebar that is open but out of sight to the front first;
            # only one already in front is put away. The chat card stays as it is.
            api._drawer_raised = now
            api._drawer_card.request(True, started_ms=started_ms)
            _dock_follow(api, True)   # in sight again, docked: it stays out until the pointer has been on it
            return {"ok": True}
        # Raised a moment ago and still covered: Windows may have kept it from the foreground. Put it away.
    elif api._drawer_open and _drawer_elsewhere(api, in_sight):
        # One click brings it to the user. Putting it away, or tucking it away at its edge, where nobody sees it
        # would look like a lost click. So this comes before the tucks below; docked, it then stays out until the
        # pointer has been on it.
        api._drawer_card.reappear(started_ms)
        _dock_follow(api, True)
        return {"ok": True}
    elif api._drawer_open and _overtaken(api, started_ms):
        return {"ok": True}   # out when this was asked for, and tucked away by the pointer since: done
    elif _untuck(api, started_ms):
        return {"ok": True}   # tucked away at its edge: out again, until the pointer has been on it and left
    elif api._drawer_open and in_sight is False:
        return {"ok": True}   # clicked again before it has come into sight: it is on its way
    if api._drawer_open and api._dock_native is not None and api._dock.tuck():
        _tuck(api, started_ms)   # docked, not pinned: tucked away at its edge, not in the tray; the chat card stays
        return {"ok": True}
    with api._window_lock:
        api._drawer_raised = None
        back = api._leaving.reopen()   # closed, but not ended yet: both come back as they were
        opened = api._drawer_open = not api._drawer_open
        api._drawer_card.request(opened, started_ms=started_ms)
        if hotkey and opened and not back:
            api._chat_restore = None
        if not opened:
            ClientApi._follow_drawer(api, False)
    _dock_follow(api, opened)
    if opened:
        ClientApi._follow_drawer(api, True)
    return {"ok": True}


def _register_chat_drop(window):
    from webview.dom import DOMEventHandler

    def dropped(event):
        # pywebview 6 enriches the serialized event, not the browser File.
        ticket = event.get("dotBridgeDropId")
        if not isinstance(ticket, str):
            return
        paths = []
        for item in event["dataTransfer"].get("files", []):
            path = item.get("pywebviewFullPath")
            with suppress(OSError, ValueError):
                if (path and Path(path).is_absolute() and Path(path).name == item.get("name")
                        and Path(path).is_file() and Path(path).stat().st_size == item.get("size")):
                    paths.append(path)
                    continue
            paths.append(None)
        detail = json.dumps(dict(ticket=ticket, paths=paths))
        window.run_js(f"window.dispatchEvent(new CustomEvent('device-drop-paths', {{detail:{detail}}}))")

    window.dom.document.on("drop", DOMEventHandler(dropped, prevent_default=True, stop_propagation=False))


def _start_shell(webview, api, token, gui, scan_focus):
    monitors = _monitors(webview)
    settings = api._settings()
    api._drawer_rect, api._drawer_dock, api._drawer_side = placement.sidebar(settings, monitors)
    api._drawer_pinned = _saved_pin(settings)
    if not prefs.saved(settings, "drawer_pinned"):
        _save_window(api._store.data, drawer_pinned=api._drawer_pinned)   # a later drag must not change the answer
    kept = settings.get("drawer_docked")
    if api._drawer_dock is None and kept is not False:   # docked, but a display is beside its side now
        api._drawer_inner = list(placement.find(kept.get("monitor") if isinstance(kept, dict) else None, monitors)[0])
    api._chat_rect = placement.chat(settings, monitors, api._drawer_rect, _CHAT_MIN_SIZE)
    pages = Path(__file__).with_name("web") / "v2"
    theme = api.client_theme()
    color = _card_color(_dark(theme))
    title_icon, taskbar_icon = _window_icons() if sys.platform == "win32" else (None, None)
    vibrant = sys.platform == "darwin" and _mac_vibrancy()
    api._drawer_open = scan_focus is None and (not api._resident or api._resident.open_on_start)
    for chat in (False, True):
        x, y, width, height = api._chat_rect if chat else api._drawer_rect
        name = "chat" if chat else "drawer"
        options = dict(width=width, height=height, x=x, y=y, hidden=True,
                       min_size=(placement.least(_CHAT_MIN_SIZE, placement.monitor_of(api._chat_rect, monitors)[1])
                                 if chat else (1, 1)),
                       resizable=chat, on_top=not chat and _drawer_on_top(api), frameless=True, easy_drag=False,
                       transparent=vibrant, background_color=color,
                       vibrancy=vibrant, shadow=sys.platform != "win32", js_api=_NoBridgeAttributes())
        if sys.platform == "darwin" and webview.screens:
            options["screen"] = webview.screens[0]
        url = (pages / (name + ".html")).as_uri()
        if sys.platform == "win32":
            url += "#chat-window" if chat else "#drawer"
        else:
            url += "#dotbridge-native"
        title = t("api_chat_window_title", _window_language(api)) if chat else "Dot Bridge"
        win = webview.create_window(title, url, **options)
        if chat:
            api._chat_window = win
            if sys.platform == "win32":
                from .win_resize import register_edges
                win.events.loaded += register_edges
            win.events.loaded += _register_chat_drop
        else:
            api._window = win
        _expose(win, api)
        windows = sys.platform == "win32"
        card = Card(win, name, api._store, _chat_reveal(win, api) if chat else _drawer_reveal(win, webview, api),
                    partial(_cloak, win) if windows else None, partial(_paint_frame, win) if windows else None)
        if sys.platform == "darwin":
            # 原生移动整个 NSWindow（毛玻璃和阴影一起动）。在页面载入前接上，JS 的卡片动画就不会启用。
            from .mac_card_motion import MacWindowMotion
            card.motion = MacWindowMotion(win, name)
            if chat:
                win.events.resized += partial(_mac_chat_resized, api, card)
            else:
                card.motion.docked = partial(_docked_side, api)
        if chat:
            api._chat_card = card
            api._present_chat = card.request
        else:
            api._drawer_card = card
            api._slide_drawer = card.request
        win.events.loaded += card.loaded
        if sys.platform == "win32":
            win.events.before_show += partial(_windows_surface, win, api, card)
            if taskbar_icon:
                win.events.before_show += partial(_set_taskbar_icon, win, taskbar_icon)
        elif sys.platform == "darwin":
            win.events.before_show += lambda window: window.native.setHasShadow_(True)
        win.events.loaded += lambda window: window.run_js(
            "document.addEventListener('contextmenu', e => e.preventDefault(), true)")
    drawer, chat = api._window, api._chat_window
    api._set_title = lambda lang: drawer.set_title(t("window_title", lang))
    if sys.platform == "win32":
        from .win_dock import WinDock

        def handles():
            return [card.motion.hwnd if card is not None and card.motion is not None else None
                    for card in (api._drawer_card, api._chat_card)]
        api._dock_native = WinDock(handles, color=_TAB_COLORS[_dark(theme)][0])
    elif sys.platform == "darwin":
        from .mac_dock import MacDock
        api._dock_native = MacDock(lambda: (drawer, chat), color=_TAB_COLORS[_dark(theme)][1])
    startup = api._startup_group() if scan_focus is None else None
    if api._drawer_open:
        api._dock.opened()
        api._slide_drawer(True)
        if startup:
            ClientApi.open_chat(api, startup)
    elif startup:
        # A resident background launch should remain hidden until the drawer opens.
        api._chat_restore = dict(group=startup, label=api._labels()[startup], filename=None)
    stop = Event()

    def close_card(quitting):
        if api._leaving.over:
            return True
        Thread(target=api.close_chat, daemon=True).start()
        _dismiss(chat)
        return False

    def put_away():
        desktop.ensure_tray(api._store.data)   # the way back to the windows: if it cannot start, they stay
        api.toggle_drawer(False)
        _dismiss(drawer)
        _dismiss(chat)
        if sys.platform == "win32" and api._resident:
            data = api._store.data
            with suppress(OSError):
                if not (data / "tray-hidden-seen").exists():
                    (data / "tray-hidden").touch()
                    health.ring(data)

    def quit_shell():
        """Both windows go, and their process once nothing is left to do (Leaving)."""
        if not api._leaving.over and api._leaving.close():
            stopped()
            for window in (chat, drawer):
                Thread(target=window.destroy, name="dotbridge-close", daemon=True).start()

    def quit_app():
        """Dot Bridge quits: its icon goes, too, and nothing is checked until it is opened again."""
        if api._resident and not api._resident.stopped.is_set():
            api._resident.quit()
        else:
            with suppress(OSError, TimeoutError):
                desktop.quit_tray(api._store.data)
        quit_shell()

    def close_drawer(action=None, *, page=True):
        """Returns what closing the sidebar did, or "ask" while the user has not chosen. page: its page asks and can
        show the card itself."""
        if api._leaving.over:
            return "quit"
        action = action or ClientApi._close_action(api._settings())
        if action == "quit":
            quit_app()
        elif action == "tray":
            put_away()
        elif not page:
            if _page_asks(drawer):
                if _drawer_buried(api):   # closed from the taskbar while out of sight
                    api._drawer_quiet = False
                    api._drawer_card.request(True)
                    _dock_follow(api, True)
            else:
                put_away()
        return action or "ask"

    def closed_outside():
        try:
            close_drawer(page=False)
        except OSError:
            _log_window(api._store, "close_failed", "drawer")

    def close_shell(quitting):
        if quitting:
            quit_app()
        elif not api._leaving.over:   # over: already ending, let the window go
            Thread(target=closed_outside, name="dotbridge-close", daemon=True).start()
        return api._leaving.over

    def asked():
        # A hidden drawer is a live IPC recipient: a click on its way brings it back.
        for path in (api._store.data / "ui-requests").glob("*.json"):
            with suppress(OSError, ValueError):
                request = read_json(path)
                if isinstance(request, dict) and request.get("token") == token and request.get("action") != "quit":
                    return True
        return False

    def hide():
        ClientApi.toggle_drawer(api, False)
        _dismiss(drawer)
        _dismiss(chat)

    def stopped():
        api._closed_at = time.monotonic()
        stop.set()

    def end():
        stopped()
        for window in (chat, drawer):
            with suppress(Exception):
                window.destroy()

    api._leaving.bind(last=_last_look(api._store.data / "ui.lock", token, asked), hide=hide, end=end,
                      log=partial(_log_window, api._store, mode="drawer"))
    _on_closing(chat, close_card)
    _on_closing(drawer, close_shell)
    api._close_shell, api._quit_shell = close_drawer, quit_shell

    def started():
        Thread(target=_deliver_outbox, args=(api, stop), name="dotbridge-outbox", daemon=True).start()
        Thread(target=_watch_devices, args=(api, stop), name="dotbridge-devices", daemon=True).start()
        Thread(target=_watch_live, args=(api, stop), name="dotbridge-live", daemon=True).start()
        Thread(target=_watch_dock, args=(api, stop), name="dotbridge-dock", daemon=True).start()
        if scan_focus is not None:
            try:
                _scan_open(api, json.loads(scan_focus))
            except ValueError:
                pass
        if sys.platform == "win32":
            from .tray.win_wake import listener
            with listener(token) as wake:
                _watch_ui(api, token, stop, wake)
        else:
            _watch_ui(api, token, stop)

    storage = _webview_storage(api._store.data)
    _log_window(api._store, "open", "drawer")
    try:
        webview.start(started, gui=gui, debug=False, storage_path=str(storage),
                      **({"icon": str(title_icon)} if title_icon else {}))
    finally:
        api._leaving.drain()
        stop.set()
        api._outbox_wake.set()
        api._device_wake.set()
        api._live_wake.set()
        api._drawer_card.close()
        api._chat_card.close()
        history.flush_disk_cache(api._store.data, api._history_to_save)
        _log_window(api._store, "closed", "drawer",
                    seconds=round(time.monotonic() - api._closed_at, 1) if api._closed_at else None)


def run_ui(config, store, client=False, *, stay=False, wait=False, config_path=None):
    focus = os.environ.pop(desktop.SCAN_FOCUS, None)
    lock = FileLock(store.data / "ui.lock", stale_after=None)

    def ask():
        if focus is not None:
            return desktop.queue_ui_request(store.data, read_json(lock.path), "scan", json.loads(focus))
        # --wait: the windows were closing when this one was asked for. If others are there by now, show them.
        shown = desktop.focus_review(store.data, action="show" if wait else "toggle")
        return shown is not None   # False: there are windows, but they cannot be reached

    if _own_windows(lock, ask):
        with ExitStack() as held:
            held.push(lock)
            with suppress(OSError):   # the schedule's next scan tries again
                desktop.ensure_tray(store.data)
            _run_locked(config, store, lock.token, focus, config_path=config_path)


def _webview_backend():
    try:
        import webview
    except ImportError as error:
        raise RuntimeError("无法导入 pywebview，请从安装目录的 venv 启动") from error
    gui = None
    if sys.platform == "win32":
        from webview.platforms import winforms
        if winforms.renderer != "edgechromium":
            raise RuntimeError("审核窗口需要 Microsoft Edge WebView2 运行时")
        gui = "edgechromium"
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(_APP_ID)
        except (AttributeError, OSError):
            pass
    elif sys.platform == "darwin":
        _set_mac_dock_icon()
        _answer_mac_page_close()
    return webview, gui


def _run_locked(config, store, token, focus, resident=None, *, config_path=None):
    webview, gui = _webview_backend()
    api = Api(config, store, config_path=config_path)
    api._resident = resident
    if resident is not None:
        resident.windows = api   # the tray's icon asks whether the sidebar is open
    if sys.platform == "darwin":
        _answer_mac_dock_click(api, token)
    _start_shell(webview, api, token, gui, focus)


def _choose_folder(api, start=None, *, unopened=None, chat=False):
    """The system's folder picker on the api's window, opened at start, else at the default working folder, else at
    the install folder. Only the path comes back, nothing is written: {"path": null} when it is cancelled. When the
    picker itself fails, a copy of unopened comes back if one is given; otherwise the error is raised."""
    import webview

    for directory in (start, api._default_workdir(api._settings()),
                      str(locations.root_of_config(api._group_config_path()))):
        if (isinstance(directory, str) and directory.isprintable() and Path(directory).is_absolute()
                and os.path.isdir(directory)):
            break
    api._dock.own("picker", True)   # the picker lies outside a docked sidebar: it stays out meanwhile
    try:
        dialog = api._dialog if chat else api._window.create_file_dialog
        selected = dialog(webview.FileDialog.FOLDER, directory=directory)
    except Exception:
        if unopened is None:
            raise
        return dict(unopened)
    finally:
        api._dock.own("picker", False)
    if selected is None or (isinstance(selected, (tuple, list)) and not selected):
        return {"path": None}
    path = selected[0] if isinstance(selected, (tuple, list)) and len(selected) == 1 else None
    if (not isinstance(path, str) or not path.isprintable()
            or not Path(path).is_absolute() or not _plain_directory(Path(path))):
        raise ValueError(t("workdir_invalid", api._lang()))
    return {"path": path}


class _Wizard(Api):
    def client_setup_status(self):
        # The wizard runs in its own process, without the drawer's config watcher.
        # Re-check should also pick up API edits made in Settings meanwhile.
        if self._config_path is not None and self._write_lock.acquire(blocking=False):
            try:
                config = locations.read_config(self._config_path)
                self._config["api_backends"] = config.get("api_backends", {})
            except FileNotFoundError:
                pass
            finally:
                self._write_lock.release()
        return super().client_setup_status()

    def client_handshake(self):
        result = super().client_handshake()   # saves the display language first, as the full client does
        if getattr(self, "_acknowledge", None):
            self._acknowledge()
        return result

    def setup_choose_folder(self):
        return _choose_folder(self)

    def _close(self):
        """What every way of closing the wizard does. True: its window can go, the process ends. False: it is
        hidden until a download, a device operation or whatever else is running is done (Leaving)."""
        ended = self._leaving.close()
        self._stop_sign_in(closing=True)   # nothing to finish: it waits for somebody at a browser
        return ended

    @_read
    def setup_finish(self):
        result = self._complete_setup()
        if result.get("ok") and not self._leaving.hidden:   # closed during the check: no window opens by itself
            desktop.open_review(self._store.data, "setup")
            if self._close():
                self._window.destroy()
        return result

    @_write
    def _complete_setup(self):
        root = locations.root_of_config(self._group_config_path())
        if not setupapi.required_ready(root, self._config) or not setupapi.choice_ready(self._config, self._store.data):
            return {"ok": False, "error": t("setup_needed", self._lang())}
        write_json(self._store.data / "setup.json", {
            "completed_at": datetime.now().astimezone().isoformat(),
            "version": health.install_code(root) or "dev",
        })
        # Its first page has the switches of the AI instructions: kept as they were left there, the user knows them
        # (hooks.tell).
        for key in ("project_instructions", "global_instructions"):
            with suppress(OSError, ValueError):
                prefs.setdefault(self._store.data, key, prefs.value(prefs.load(self._store.data), key))
        return {"ok": True, "code": "ok", "project_folders": self.client_group_project_folders()}

    @_read
    def setup_later(self):
        # Later and the close button at the top right of the frameless wizard. The window closes at once; nothing
        # that is running is interrupted, except a GitHub sign-in, which is cancelled.
        if self._close():
            self._window.destroy()
        return {"ok": True}

    @_read
    def setup_minimize(self):
        """The minimize button at the top right of the frameless wizard. A running download or sign-in goes
        on; the taskbar button or the Dock brings the window back, and so does running setup again."""
        minimizing = sys.platform in ("win32", "darwin")
        if minimizing:
            _minimize_setup(self._window)
        return {"ok": True, "minimizing": minimizing}


def _minimize_setup(window):
    """Windows sets WindowState on the form's UI thread, the taskbar button stays; macOS miniaturizes the
    NSWindow on the main thread, into the Dock."""
    if sys.platform == "win32":
        from System import Action
        from System.Windows.Forms import FormWindowState
        form = window.native
        form.Invoke(Action(lambda: setattr(form, "WindowState", FormWindowState.Minimized)))
    elif sys.platform == "darwin":
        from PyObjCTools import AppHelper
        native = window.native

        def apply():
            if not native.isMiniaturized():
                native.miniaturize_(None)
        AppHelper.callAfter(apply)


def _post_setup(window, action):
    """Hiding and showing the wizard take effect in the order they were asked for, and neither waits for the
    window's thread, which may itself be waiting to close it (Leaving.lock). pywebview queues both on macOS."""
    if sys.platform == "win32":
        from System import Action
        window.native.BeginInvoke(Action(action))
    else:
        action()


def _watch_setup(api, window, request, token, stop):
    # Running setup again while the wizard is open, or closed but still finishing something: show it, bring it back
    # if minimized (after showing it: WinForms only notes a new state for a hidden window) and bring it to the front.
    def show():
        window.show()
        window.restore()
        if sys.platform == "win32":
            window.native.Activate()
        elif sys.platform == "darwin":
            desktop._focus_mac(os.getpid())

    kept, looks = _KeptInside(window) if sys.platform == "win32" else None, 0
    while not stop.wait(0.25):
        try:
            if kept is not None and looks % 8 == 0:   # every two seconds, as the sidebar (_redock)
                kept.look()
            looks += 1
            focus = read_json(request)
            step = focus.get("step") if isinstance(focus, dict) else None
            if (focus.get("token") if isinstance(focus, dict) else focus) != token:
                continue
            if isinstance(focus, dict) and focus.get("quit") is True:
                request.unlink()
                if api._close():
                    window.destroy()
                return
            with api._leaving.lock:
                api._leaving.reopen()
                _post_setup(window, show)
            if step in setupapi.SETUP_STEPS:
                window.run_js(f"window.dispatchEvent(new CustomEvent('setup-step', {{detail:{json.dumps(step)}}}))")
            request.unlink()   # only now: while it is there, the process does not end (_last_look)
        except (OSError, ValueError):
            continue


def _setup_title(lang, version):
    if version and re.fullmatch(r"[0-9a-f]{40}", version):
        version = version[:7]  # an installation from source records a whole commit id
    return t("api_setup_window_title", lang) + (f" · {version}" if version else "")


def _retitle_setup(window, version, lang):
    with suppress(Exception):   # A title that cannot change must not fail a language that is already saved.
        window.set_title(_setup_title(lang, version))


def run_setup(config, store, *, config_path=None):
    ready = os.environ.pop("DOTBRIDGE_SETUP_READY", "")
    step = os.environ.pop("DOTBRIDGE_SETUP_STEP", "")
    if step not in setupapi.SETUP_STEPS:
        step = None

    def acknowledge():
        if len(ready) == 32 and all(c in "0123456789abcdef" for c in ready):
            (store.data / ("setup-ready-" + ready)).touch()

    lock = FileLock(store.data / "setup.lock", stale_after=None)
    request = store.data / "setup-focus.json"

    def ask():
        owner = read_json(lock.path)
        if not isinstance(owner, dict) or not owner.get("token"):
            return False
        pid = owner.get("pid")
        if (sys.platform == "win32" and type(pid) is int and pid > 0
                and desktop._canonical_windows_owner(locations.root_of_data(store.data), pid, setup=True)):
            desktop._focus_windows(pid)
        with _mutex(lock.guard):   # in one step, as _last_look does: see there
            closing = owner.get("closing") or read_json(lock.path) != owner
            if not closing:
                write_json(request, dict(token=owner["token"], step=step) if step else owner["token"])
        if closing:
            return False
        if ready:
            for _ in range(50):
                if not request.exists():
                    acknowledge()
                    break
                Event().wait(0.1)
        return True

    if not _own_windows(lock, ask):
        return
    with ExitStack() as held:
        held.push(lock)
        if ready and desktop.setup_complete(store.data):
            # Setup was incomplete when the entry was clicked, and the wizard that was open has just completed it:
            # it is the sidebar that was asked for. That wizard may have opened it already.
            acknowledge()
            desktop.open_review(store.data, "setup")
        else:
            webview, gui = _webview_backend()
            api = _Wizard(config, store, config_path=config_path)
            api._drawer_open = False
            area = _work_area(webview)
            width, height, x, y = _geometry(area, drawer=False, chat_size=[880, 640])
            vibrant = sys.platform == "darwin" and _mac_vibrancy()
            url = (Path(__file__).with_name("web") / "v2/setup.html").as_uri()
            url += "#setup-window" + (f"?step={step}" if step else "")
            version = health.install_code(locations.root_of_data(store.data))
            title = _setup_title(_window_language(api), version)
            window = webview.create_window(
                title, url, width=width, height=height, x=x, y=y,
                min_size=placement.least(_CHAT_MIN_SIZE, area), resizable=True, frameless=True, easy_drag=False,
                transparent=vibrant, vibrancy=vibrant, shadow=sys.platform != "win32",
                background_color=_card_color(_dark(api.client_theme())), js_api=_NoBridgeAttributes())
            api._window = window
            api._set_title = partial(_retitle_setup, window, version)
            if ready:
                api._acknowledge = acknowledge
            _expose(window, api, SETUP_METHODS + ("setup_choose_folder", "setup_finish", "setup_later",
                                                  "setup_minimize"))
            title_icon, taskbar_icon = _window_icons() if sys.platform == "win32" else (None, None)
            if sys.platform == "win32":
                window.events.before_show += partial(_windows_surface, window, api)
                if taskbar_icon:
                    window.events.before_show += partial(_set_taskbar_icon, window, taskbar_icon)

            def hide():
                _post_setup(window, window.hide)
                _dismiss(window)

            api._leaving.bind(last=_last_look(lock.path, lock.token, lambda: read_json(request) == lock.token),
                              hide=hide, end=window.destroy, log=partial(_log_window, store, mode="setup"))
            # Closed another way (the taskbar, Alt+F4, quitting on macOS, where start() below does not return): the
            # same as with the close button.
            _on_closing(window, lambda quitting: api._close())
            stop = Event()
            storage = _webview_storage(store.data, "setup-webview")
            try:
                Thread(target=_watch_devices, args=(api, stop), kwargs={"setup": True},
                       name="dotbridge-pairing", daemon=True).start()
                webview.start(partial(_watch_setup, api, window, request, lock.token, stop),
                              gui=gui, debug=False, storage_path=str(storage),
                              **({"icon": str(title_icon)} if title_icon else {}))
            finally:
                api._leaving.drain()
                stop.set()
                api._device_wake.set()
                api._stop_sign_in()   # with the window gone, its thread may take longer to clean up
