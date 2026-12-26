"""Data and window operations exposed by the full client."""
from collections import Counter
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from datetime import date, datetime
from functools import wraps
import json
from pathlib import Path
import os
import secrets
import subprocess
import sys
import time

from . import apibackends, credstore, device_mail, devices, updates
from . import device_files, device_project, discovery, groupinfo, hooks, locations, projects, remote_groups, remote_live
from .setupapi import SETUP_STEPS, SetupApi
from .bridgeroot import bridge_root, paths
from .groups import analysis_allowed, group_github, group_key, group_label, require_writable, shown_names
from . import parser
from .parser import valid_filename
from . import repoinfo
from . import settings as prefs
from .settings import CLOSE_ACTIONS, THEMES   # webui takes CLOSE_ACTIONS from here
from . import analyze, announcements, outbox, autohandoff, backends, changes, desktop, gitio, handoff, health, history, i18n, richtext, send, session_inbox, verdict

SETUP_METHODS = ("client_handshake", "client_preferences", "client_set_preferences", "client_set_backend",
                  "set_handoff_default",
                  "client_devices_status", "client_devices_discover", "client_devices_start_preview",
                  "client_devices_start_confirm", "client_setup_status", "client_setup_install", "client_setup_install_poll",
                  "client_setup_gh_login", "client_setup_gh_poll", "client_setup_gh_cancel", "client_setup_open_cli",
                  "client_setup_open_desktop",
                  "client_group_project_folders", "client_open_project_folder", "client_link_workdir",
                  "client_api_list", "client_api_save", "client_api_delete", "client_api_test", "client_api_fetch_models")
CLIENT_METHODS = SETUP_METHODS + ("open_setup_wizard", "client_setup_health", "client_devices_preview", "client_devices_confirm",
                  "client_settings_gh_status", "client_settings_gh_logout",
                  "client_device_pick_files", "client_devices_choose_folder", "client_device_choose_save_path",
                  "client_device_save_screenshot",
                  "client_device_stage_begin", "client_device_stage_chunk",
                  "client_device_stage_finish", "client_device_stage_cancel",
                  "client_device_file_action", "client_device_files_list", "client_device_files_delete",
                  "client_projects_list", "client_project_add", "client_project_remove", "client_project_open",
                  "client_device_project_get", "client_device_project_set", "client_device_card_preview",
                  "client_device_card_confirm",
                  "client_device_card_continue_options",
                  "client_device_card_continue",
                  "client_devices_messages", "client_devices_send", "client_devices_mark_read",
                  "client_devices_dismiss_notice", "open_device_chat",
                  "client_remote_status", "client_remote_messages", "client_remote_sessions", "client_remote_change",
                  "client_add_group_check", "client_add_group", "client_write_request", "client_leave_group_preview", "client_leave_group_confirm",
                  "client_notices", "client_notice_history", "client_mark_notices_read", "client_mark_notices_unread",
                  "client_pending_invites",
                  "client_groups", "client_discovered", "client_discovery_ignore",
                  "client_letters", "client_body", "client_search_messages", "client_status", "client_theme",
                  "set_theme", "set_tray_enabled", "client_uninstall", "set_close_action", "set_hotkey", "set_remarks",
                  "set_reminder_mode", "client_set_auto_popup", "set_group_label", "client_auto_handoff",
                  "client_set_auto_handoff", "client_unlink_workdir",
                  "client_choose_workdir", "client_workdir_candidates", "client_scan_now",
                  "client_open_group", "client_chat_target", "client_chat_focus",
                  "client_open_review", "drawer_data", "chat_data", "open_chat", "close_chat", "toggle_drawer", "star_topic",
                  "client_mark_seen", "client_mark_unseen", "client_mark_shown", "client_mark_read", "client_mark_unread",
                  "client_unignore", "client_compose_preview", "client_compose_send",
                  "client_create_bridge_preview", "client_create_bridge_confirm",
                  "client_create_subgroup_preview", "client_create_subgroup_confirm",
                  "client_update_status", "client_update_preview", "client_update_install", "client_update_check_now",
                  "client_upgrade_bridge_status", "client_upgrade_bridge_preview", "client_upgrade_bridge_confirm",
                  "client_invite_preview", "client_invite_confirm", "client_group_info_preview",
                  "client_group_info_confirm", "client_mute_preview", "client_mute_confirm",
                  "client_retry_outbox", "client_cancel_outbox",
                  "client_outbox_draft", "admin_groups", "announce_preview", "announce_send")
# readonly_reason is a wire value, never translated here: the reason saved in config.json (groupadmin and
# invites save and compare it) or one of these two. The pages show each value in their own language.
_READONLY = "该群为只读"  # i18n: wire
_READONLY_PROTOCOL = "该群协议版本不受支持，请更新 Dot Bridge"  # i18n: wire


_view = ContextVar("client_view", default=None)


def _api_write(method):
    # webui imports this mixin. Resolve its shared write lock after import.
    @wraps(method)
    def operation(self, *args, **kwargs):
        from .webui import _write
        return _write(method)(self, *args, **kwargs)
    return operation


def _key_parts(key):
    """[group, filename, fingerprint] of a state key (Store.key), [] for one that is not."""
    try:
        parts = json.loads(key)
    except (TypeError, ValueError):
        return []
    return parts if isinstance(parts, list) and len(parts) == 3 else []


def _roster(listed):
    """名单上的全部成员 ID（含已退出的），用来把告警提交人的 GitHub 账号对上群成员。"""
    info = listed.get("member_info") or ()
    return [m["id"] for m in info if isinstance(m, dict) and isinstance(m.get("id"), str)] or list(listed.get("members") or ())


QUIET_AFTER = 14 * 86400   # a group with no new letter for this long, and nothing to do, goes under "quiet"
BANDS = ("active", "muted", "quiet")


def activity_time(arrived, last_activity, now):
    """When a group last had a new letter, in seconds: when a scan here first saw one (activity_at), else the time
    in the name of its latest letter. That one is the sender's own clock and says no time zone: up to a day ahead is
    taken as now, further ahead as unknown, so that a name in the future cannot keep a group on top."""
    if isinstance(arrived, (int, float)) and not isinstance(arrived, bool):
        return float(arrived)
    try:
        stamp = datetime.fromisoformat(last_activity).timestamp()
    except (TypeError, ValueError, OverflowError, OSError):
        return None
    return min(stamp, now) if stamp <= now + 86400 else None


def group_order(groups, now):
    """The one order of the groups (sidebar, its partial refresh, client_groups, the stars and the announcement's
    groups), in place: each summary gets its band and shown_name.

    - active: an alarm or an error; or, not muted, a new letter in QUIET_AFTER, an unread or pending letter, or no
      scan yet. Newest activity first, then by name.
    - muted: muted here (the summary's muted) and no alarm or error. By name, not moved up by a new letter.
    - quiet: the others. Newest activity first."""
    names = shown_names({g["group"]: g["label"] for g in groups})
    for g in groups:
        g["shown_name"] = names[g["group"]]
        when = g.get("activity")
        if g.get("error") or g.get("alarm"):
            g["band"] = "active"
        elif g.get("muted"):
            g["band"] = "muted"
        elif (g.get("unread") or g.get("pending") or g.get("not_scanned")
              or when is not None and now - when < QUIET_AFTER):
            g["band"] = "active"
        else:
            g["band"] = "quiet"
    groups.sort(key=lambda g: (g["shown_name"].casefold(), g["shown_name"], g["group"]))
    groups.sort(key=lambda g: -(g.get("activity") or 0) if g["band"] != "muted" else 0)
    groups.sort(key=lambda g: BANDS.index(g["band"]))
    return groups


class ClientApi(SetupApi):
    @_api_write
    def client_device_file_action(self, id, action, path=None, confirmed=False):
        return device_files.action(self._config, self._store, id, action, path, confirmed)

    def client_device_files_list(self):
        return device_files.listing(self._store)

    @_api_write
    def client_device_files_delete(self, ids, preview_hash=None, confirmed=False):
        result = device_files.delete(self._config, self._store, ids, preview_hash, confirmed)
        if result.get("warning"):
            result["warning"] = i18n.diagnostic(result["warning"], self._lang())
        return result

    @_api_write
    def client_device_card_preview(self, device, card_json, path=None, repo_mode=None, repo=None):
        from . import sendcli
        try:
            card = device_project.parse_card(card_json)
        except ValueError:
            card = device_project.parse_card(card_json, draft=True)
        return sendcli.card_preview(self._config, self._store, device, card, path=path, repo_mode=repo_mode, repo=repo)

    @_api_write
    def client_device_card_confirm(self, preview_hash):
        from . import sendcli
        return sendcli.card_confirm(self._config, self._store, preview_hash)

    def client_device_card_continue_options(self, card_id):
        """Where a card can be continued: the TargetView of every handoff (with the APIs, for advice only) and the
        folder suggested for its project. A card continued before can be continued again, elsewhere."""
        from .handoff import targets
        state = self._store.read()
        data = state.get("devices", {})
        item = data.get("messages", {}).get(card_id)
        if (data.get("status") != "active" or not item or "card" not in item or item["to"] != data["repo"]["me"]):
            raise ValueError(device_mail.STALE)
        settings = self._settings()
        view = targets(self._config, self._store.data, available=self._available_targets(fresh=True),
                       settings=settings, lang=self._lang(), devices=True, cards=True)
        project = device_project.coordinates(item["card"])
        return dict(ok=True, targets=view, workspace=device_project.suggest(self._config, self._store, project))

    @_api_write
    def client_device_card_continue(self, card_id, target, workspace, preview_hash=None, confirmed=False):
        if preview_hash is not None and (confirmed is not True or not preview_hash):
            raise ValueError(devices.STALE)
        values = dict(id=card_id, target=target, workspace=workspace)
        return devices.change(self._config, self._store, "continue", values, preview_hash)

    def client_projects_list(self):
        rows = projects.listing(self._store)
        return dict(ok=True, projects=[dict(r, exists=Path(r["path"]).is_dir()) for r in rows])

    @_api_write
    def client_project_add(self, path, preview_hash=None, confirmed=False):
        return projects.add(self._store, path, preview_hash, confirmed)

    @_api_write
    def client_project_remove(self, id):
        projects.lookup(self._store, id)
        with projects.edit(self._store) as db:
            projects.forget(db, id)
        return dict(ok=True)

    @_api_write
    def client_project_open(self, id):
        from .handoff import _open_target
        folder = Path(projects.lookup(self._store, id)["path"])
        if not folder.is_dir() or folder.resolve() != folder:
            raise ValueError(i18n.t("project_missing", self._lang()))
        _open_target(folder)
        return dict(ok=True)

    def client_device_project_get(self, peer):
        from .state import read_json
        db = read_json(self._store.data / "projects.json", {})
        return dict(ok=True, project_id=db.get("choices", {}).get(peer))

    @_api_write
    def client_device_project_set(self, peer, project_id=None):
        return projects.choose(self._store, peer, project_id)

    def client_devices_messages(self, peer, project="all"):
        return device_mail.messages(self._store, peer, project, config=self._config)

    @_api_write
    def client_devices_send(self, values):
        result = device_mail.enqueue(self._config, self._store, values)
        if result.get("queued") and values.get("files"):
            self._staging.queued(values["files"])
        return result

    def client_remote_status(self):
        return remote_groups.status(self._store)

    def client_remote_messages(self, group):
        return remote_live.conversation(self._store, group)

    def client_remote_sessions(self, group):
        return remote_groups.sessions(self._config, self._store, group)

    @_api_write
    def client_remote_change(self, action, values):
        return remote_groups.change(self._config, self._store, action, values)

    @_api_write
    def client_devices_mark_read(self, id):
        return device_mail.queue_receipt(self._store, id)

    def client_devices_status(self):
        return devices.status(self._store, self._config, locations.root_of_config(self._group_config_path()))

    @_api_write
    def client_devices_dismiss_notice(self, notice_id):
        return devices.dismiss_notice(self._store, notice_id)

    def client_devices_discover(self):
        return devices.discover(self._config, self._store)

    @_api_write
    def client_devices_start_preview(self, action, values):
        if action not in devices.START:
            raise ValueError("无效的设备操作")
        return devices.change(self._config, self._store, action, values)

    @_api_write
    def client_devices_start_confirm(self, action, values, preview_hash, confirmed=False):
        if action not in devices.START or confirmed is not True or not preview_hash:
            raise ValueError(devices.STALE)
        return devices.change(self._config, self._store, action, values, preview_hash)

    @_api_write
    def client_devices_preview(self, action, values):
        return devices.change(self._config, self._store, action, values)

    @_api_write
    def client_devices_confirm(self, action, values, preview_hash, confirmed=False):
        if confirmed is not True or not preview_hash:
            raise ValueError(devices.STALE)
        return devices.change(self._config, self._store, action, values, preview_hash)

    def client_handshake(self):
        if "language" in self._settings():
            return {"ok": True, "language": self._lang()}
        # Nothing saved yet: the pages, the tray and the backend all use the display language (i18n.effective),
        # as the setup wizard does. Saved here (as the wizard saves it), so that it stays what it is once the
        # display language changes. Saved only if still absent, so a choice made meanwhile stays.
        try:
            lang = i18n.save_first_language(self._store.data)
        except (OSError, ValueError):
            # Unreadable settings are never replaced, and a file that cannot be written saves nothing: the pages
            # go on in the language everything else uses (Chinese for an unreadable file, else the display one).
            return {"ok": True, "language": self._lang()}
        health.ring(self._store.data)   # The tray redraws its tooltip in this language.
        return {"ok": True, "language": lang}

    def open_setup_wizard(self, step=None):
        if step is not None and step not in SETUP_STEPS:
            return dict(ok=False, code="arg_invalid", error=i18n.t("arg_invalid", self._lang()))
        desktop.launch("setup", step=step)
        self._health_cache = None
        return {"ok": True, "code": "ok"}

    def client_group_project_folders(self):
        """Each group's working folder; session_hooks: the reminder tick as linking from the setup wizard offers it,
        as the working folder card opens with it, but for an old whole-repository group's own clone, which is not
        linked (hooks.view)."""
        from .groupadmin import project_folder
        root = locations.root_of_config(self._group_config_path())
        state = self._store.read()
        return [dict(project_folder(repo, groupinfo.of(state, key)),
                     session_hooks=hooks.view(root, repo, self._config, self._store.data, link=True))
                for key, repo in self._repos.items()]

    def client_open_project_folder(self, group):
        from .groupadmin import _find, _read_config, project_folder
        repo = self._repos.get(group) if isinstance(group, str) else None
        if repo and self._config_path is not None:
            # A separate setup/CLI process may have removed or relinked the group.
            try:
                current = _find(_read_config(self._config_path), group)
            except (OSError, ValueError):
                current = None
            if not current or current.get("workdir") != repo.get("workdir"):
                repo = None
        if not repo or not repo.get("workdir"):
            return dict(ok=False, code="project_unlinked", error=i18n.t("project_unlinked", self._lang()))
        row = project_folder(repo)
        if not row["exists"]:
            return dict(ok=False, code="project_missing", error=i18n.t("project_missing", self._lang()))
        try:
            if sys.platform == "win32":
                os.startfile(row["path"], "explore")
            elif sys.platform == "darwin":
                subprocess.Popen(["/usr/bin/open", row["path"]])
            else:
                subprocess.Popen(["xdg-open", row["path"]])
        except OSError:
            return dict(ok=False, code="project_open_failed", error=i18n.t("project_open_failed", self._lang()))
        return {"ok": True, "code": "ok"}

    def _default_workdir(self, settings):
        return prefs.default_workdir(settings, locations.root_of_config(self._group_config_path()))

    def client_preferences(self):
        settings = self._settings()
        lang = self._ui_language()
        # A legacy config may contain Claude as a template default. A fresh
        # wizard must wait for an explicit selection, including for opt-out.
        chosen = backends.mode(self._config, settings).chosen
        root = locations.root_of_config(self._group_config_path())
        shown = self._global_preview()
        return dict(ok=True, language=lang, languages=[dict(id=k, label=v) for k, v in i18n.LANGS.items()],
                    handoff_targets=self._target_view(fresh=True, settings=settings),
                    # Both on unless the user turned them off: CLAUDE.local.md in the linked working folders, and the
                    # section in the global AI files (turned on again only with global_confirm, after the window
                    # showed global_instructions_preview: which files get what).
                    project_instructions=prefs.value(settings, "project_instructions"),
                    global_instructions=prefs.value(settings, "global_instructions"),
                    global_instructions_preview=shown,
                    project_instructions_status=hooks.status(root, self._store.data, lang),
                    project_instructions_files=hooks.files(root, self._config),
                    # What goes into a handoff's prompt besides the fixed words: the user's own, or the default.
                    handoff_words=self._handoff_words(settings, lang),
                    device_save_dir=prefs.value(settings, "device_save_dir"),
                    device_save_path=str(device_files.save_folder(self._store, prefs.value(settings, "device_save_dir"))),
                    # Letters that go to an AI on their own: stopped for now in every group, and whether any has it on.
                    auto_handoff_paused=autohandoff.paused(self._config),
                    auto_handoff_used=any(map(autohandoff.enabled, self._repos.values())),
                    default_workdir=self._default_workdir(settings), code="ok", backend=chosen,
                    choice_required=chosen is None, skip_notice=i18n.t("no_ai_confirm", lang))

    @staticmethod
    def _handoff_words(settings, lang):
        """The user's words in a handoff's prompt, for the settings card: text, by kind of session (new: opened for it;
        running: open already), and default, what each has while the user wrote nothing. line, by kind too, is the
        prompt for one letter, where {words} is empty or wrap (with its own {words}: the text), and {path} the handoff
        file."""
        kinds = handoff.WORDS
        return dict(text={kind: handoff.words(None, kind, lang, settings=settings) for kind in kinds},
                    default={kind: handoff.default_words(kind, lang) for kind in kinds}, max=handoff.WORDS_MAX,
                    line={kind: handoff.said(None, "{path}", lang, kind=kind, added="{words}") for kind in kinds},
                    wrap=i18n.t("handoff_words", lang, words="{words}"))

    @staticmethod
    def _words_valid(values):
        return (isinstance(values, dict) and bool(values) and not values.keys() - set(handoff.WORDS) and all(
            isinstance(text, str) and len(handoff.clean_words(text)) <= handoff.WORDS_MAX for text in values.values()))

    def _save_handoff_words(self, values, lang):
        """values: {kind: text}. The default's own text saves nothing, so that it follows the display language; an empty
        one is saved as it is: nothing is added."""
        for kind, text in values.items():
            key, text = handoff.WORDS[kind], handoff.clean_words(text)
            if text == handoff.default_words(kind, lang):
                prefs.remove(self._store.data, key)
            else:
                backends.update_setting(self._store.data, key, text)

    def _global_preview(self):
        """What turning the global AI files on writes (hooks.preview_globals, in the language it is written in) and
        the hash that confirms it."""
        import hashlib
        shown = hooks.preview_globals(locations.root_of_config(self._group_config_path()), self._config, self._store.data)
        raw = json.dumps([shown["files"], shown["body"]], ensure_ascii=False).encode("utf-8")
        return dict(shown, confirm=hashlib.sha256(raw).hexdigest()[:16])

    def client_set_preferences(self, values):
        lang = self._lang()
        if (not isinstance(values, dict) or not values
                or type(values.get("project_instructions", True)) is not bool
                or type(values.get("global_instructions", True)) is not bool
                or type(values.get("group_list_quiet_open", True)) is not bool
                or type(values.get("auto_handoff_paused", True)) is not bool
                or not self._words_valid(values.get("handoff_words", {"new": ""}))
                or values.keys() - {"language", "default_workdir", "device_save_dir", "project_instructions",
                                    "global_instructions", "global_confirm", "group_list_quiet_open",
                                    "auto_handoff_paused", "handoff_words"}
                or ("global_confirm" in values) != (values.get("global_instructions") is True)):
            raise ValueError(i18n.t("arg_invalid", lang))
        if values.get("global_instructions") is True and values["global_confirm"] != self._global_preview()["confirm"]:
            # What the window showed is not what would be written now (a group or a device changed): show it again.
            return dict(ok=False, code="preview_changed", error=i18n.t("rules_preview_changed", lang))
        values = {k: v for k, v in values.items() if k != "global_confirm"}
        save_dir = values.get("device_save_dir")
        if save_dir is not None and not device_files.save_folder(self._store, save_dir).is_dir():
            raise ValueError(i18n.t("arg_invalid", lang))
        language = values.get("language", lang)
        if not isinstance(language, str) or language not in i18n.LANGS:
            raise ValueError(i18n.t("language_invalid", lang))
        folder = values.get("default_workdir")
        if folder is not None:
            from .groupadmin import check_default_workdir
            check_default_workdir(folder, lang)
        if "auto_handoff_paused" in values:   # config.json's, with the groups' own switches
            autohandoff.pause(self._group_config_path(), self._store, values.pop("auto_handoff_paused"))
            self._reload_groups()
        if "handoff_words" in values:
            self._save_handoff_words(values.pop("handoff_words"), lang)
        if values:
            backends.update_settings(self._store.data, values)
        if "project_instructions" in values or "global_instructions" in values:
            from . import groupadmin
            groupadmin.apply_project_settings(self._group_config_path(), self._config, self._store, turned_on=[
                key for key in ("project_instructions", "global_instructions") if values.get(key) is True])
        elif "language" in values:
            hooks.reconcile(locations.root_of_config(self._group_config_path()), self._config, self._store.data)
        if "language" in values:
            if language != lang:
                health.ring(self._store.data)   # The tray redraws its tooltip in the new language.
            if self._set_title:
                self._set_title(language)   # The window's own title, in the new language.
        return {"ok": True, "code": "ok"}

    def client_set_backend(self, id, confirmed=False):
        if type(confirmed) is not bool or (id == "none" and not confirmed):
            return {"ok": False, "error": i18n.t("no_ai_confirm" if id == "none" else "arg_invalid", self._lang())}
        return self.set_backend(id, confirmed)

    def _unanalyzed(self, item, repo, state, lang):
        ready = (backends.confirmed_skip(self._store.data) and not item.get("format_error") and bool(item.get("parsed") and item.get("blob_id"))
                 and item.get("analysis_me", repo["me"]) == repo["me"]
                 and analysis_allowed(repo, state["repos"].get(item["repo"], {})))
        return dict(analysis_state="none", analysis_notice=i18n.t("no_ai_notice", lang), handoff_ready=ready)

    def client_api_list(self):
        from . import setupapi, tools
        config = self._config
        rows = []
        for name in tools.IDS:
            cli = setupapi.cli_status(config, name)
            rows.append(dict(id=name, kind="cli", label=cli["label"], installed=cli["installed"],
                             logged_in=cli["logged_in"]))
            rows.append(dict(id=name, kind="app", label=cli["label"], installed=tools.app(name).installed,
                             logged_in=None))
        return dict(ok=True, tools=rows, catalog=apibackends.CATALOG,
                    api=[apibackends.status(config, name) for name in apibackends.entries(config)])

    @_api_write
    def client_api_save(self, entry, key=None):
        from .groupadmin import _read_config
        from .state import FileLock, _mutex, write_json
        path = self._group_config_path()
        with FileLock(self._store.data / "scan.lock"), _mutex(self._store.guard):
            config = _read_config(path)
            entries = config.setdefault("api_backends", {})
            if not isinstance(entries, dict):
                raise ValueError("config.json 的 api_backends 必须是对象")
            fields = apibackends.proposed(config, entry, key)
            name = entry.get("id")
            if not name:
                name = "api-" + secrets.token_hex(4)
                while name in entries:
                    name = "api-" + secrets.token_hex(4)
            entries[name] = fields
            with credstore.replacing(name, key, fields["base_url"]) if key else nullcontext():
                write_json(path, config)
            self._config["api_backends"] = entries
        return dict(ok=True, id=name)

    @_api_write
    def client_api_delete(self, id):
        from .groupadmin import _read_config
        from .state import FileLock, _mutex, write_json
        path, data = self._group_config_path(), self._store.data
        with FileLock(data / "scan.lock"), _mutex(self._store.guard), _mutex(data / prefs.GUARD):
            config = _read_config(path)
            if not apibackends.is_entry_id(id) or id not in apibackends.entries(config):
                raise ValueError(i18n.t("arg_invalid", self._lang()))
            try:
                active = backends.read_settings(self._store.data).get("ai_backend")
            except FileNotFoundError:
                active = None
            entries = config["api_backends"].copy()
            del entries[id]
            with credstore.deleting(id):
                write_json(path, dict(config, api_backends=entries))
                if active == id:
                    try:
                        # Pause for a new choice. Deleting a backend never confirms skipping analysis.
                        prefs._write_locked(data, dict(ai_backend="none", ai_choice_pending=True))
                    except Exception:
                        write_json(path, config)
                        raise
            self._config["api_backends"] = entries
        return {"ok": True}

    def client_api_test(self, entry, key=None):
        try:
            apibackends.test_connection(self._config, entry, key)
        except ValueError as error:
            return {"ok": False, "error": str(error)}
        return {"ok": True}

    def client_api_fetch_models(self, entry, key=None):
        try:
            return dict(ok=True, models=apibackends.fetch_models(self._config, entry, key))
        except ValueError as error:
            return dict(ok=False, error=str(error))

    @contextmanager
    def _view_round(self, version):
        with self._round_lock:
            shared = type(version) is int and version == self._refresh_version
            data = self._round_data if shared else None
            if data is None:
                data = (self._store.snapshot(), self._read_settings(), health.read(self._store.data / health.HEALTH))
                if shared:
                    self._round_data = data
        token = _view.set(data)
        try:
            yield
        finally:
            _view.reset(token)

    def _snapshot(self):
        view = _view.get()
        return view[0] if view else self._store.snapshot()

    def _settings(self):
        view = _view.get()
        return view[1] if view else self._read_settings()

    def _read_settings(self):
        return prefs.load(self._store.data)

    def _ui_language(self):
        """The language of the window's own texts, the setup preferences and the update's installer: the one the
        handshake gives the pages (i18n.effective), read as the tray reads it."""
        return i18n.effective(health.read(locations.settings_file(self._store.data)))

    def _history(self, group, state, *, limit=None, excerpt=False, topics=None):
        if not isinstance(group, str) or group not in self._repos:
            raise ValueError(i18n.t("missing_repo", self._lang()))
        listed = history.list_letters(self._repos[group], state["repos"].get(group, {}), limit=limit,
                                    max_letter_bytes=self._config.get("max_letter_bytes"),
                                    lang=self._lang(), cache_dir=self._store.data, excerpt=excerpt, with_inbox_oids=True,
                                    defer_cache=self._history_to_save, topics=topics, info=groupinfo.of(state, group),
                                    muted=(state.get("muted") or {}).get(group))
        if "inbox_oids" in listed:
            self._seen_heads[group] = (listed.get("sha"), listed["inbox_oids"])
        result = outbox.overlay(listed, state, group)
        me = self._repos[group]["me"]
        for row in result["letters"]:
            if row.get("last_error"):   # A failed delivery keeps its error in Chinese in state.json.
                row["last_error"] = i18n.diagnostic(row["last_error"], self._lang())
            if row.get("unread") and isinstance(row.get("readers"), list) and parser.last_to_read(
                    {n: n in row.get("read_by", ()) for n in row["readers"]}, me, row.get("muted_readers") or ()):
                # Said before it is marked as read: the last to read it, the tick moves it to archive/.
                row["archives"] = True
        return result

    def _labels(self, state=None):
        """{key: name} of every group as the user reads it: groups.group_label with the group's reviewed GROUP.md."""
        if state is None:
            view = _view.get()
            state = view[0][0] if view else self._store.read()   # a round's (state, queue)
        return {key: group_label(repo, groupinfo.of(state, key)) for key, repo in self._repos.items()}

    def _seen_inbox(self, group, state, listed):
        return {name for name, oid in listed.get("inbox_oids", {}).items()
                if self._store.is_seen(group, name, oid, state=state)}

    def _drawer(self, include_items, selected=None):
        state, items = self._snapshot()
        reports = (_view.get()[2] if _view.get() else health.read(self._store.data / health.HEALTH)) or {}
        reports = reports.get("repos", {}) if isinstance(reports, dict) else {}
        groups, warnings, pending, starred = [], [], [], []
        settings = self._settings()
        no_ai = backends.selection(self._config, settings=settings)[0] == "none"
        favorites = self._stars(settings)
        now = time.time()
        arrived = state.get("activity_at", {})
        labels = self._labels(state)
        shown = shown_names(labels)
        for group, repo in self._repos.items():
            if selected is not None and group not in selected:
                continue
            label = labels[group]
            mode, follow = backends.reminder_setting(settings, group)
            summary = dict(group=group, label=label, me=repo["me"], scope=repo.get("scope", "repo"),
                           reminder_mode=mode, reminder_follow=follow, last_activity=None,
                           auto_popup=prefs.value(settings, "auto_popup").get(group) is True,
                            exposure=repoinfo.exposure(state, repo.get("github")),
                            activity=activity_time(arrived.get(group), None, now))
            info = groupinfo.of(state, group)
            if info and info.get("name"):   # what the group's reviewed GROUP.md says ("群信息…")
                summary["info"] = {k: info.get(k, "") for k in groupinfo.FIELDS}
            # The group's own name (never the one given here, which stays on this device), and whether it has one here.
            summary["group_name"] = group_label(dict(repo, label=None), info)
            if repo.get("label"):
                summary["renamed"] = True
            if repo.get("readonly"):
                summary.update(readonly=True, readonly_reason=repo.get("readonly_reason") or _READONLY)
            if isinstance(repo.get("workdir"), str) and repo["workdir"]:
                # Saved resolved by link_workdir and add_group. Older configurations may hold a relative path or
                # variables; nothing is resolved for the others on each refresh (a network drive may be slow).
                workdir = repo["workdir"]
                if not Path(workdir).is_absolute():
                    from .groupadmin import _configured
                    workdir = str(_configured(workdir))
                summary["workdir"] = workdir
            elif hooks.legacy_hook_target(repo):
                # Older whole-repository groups used their own clone for hooks. It is not a linked project folder.
                # validate_config has already resolved path. Avoid touching a network drive on every refresh.
                summary["legacy_hook_folder"] = repo["path"]
            request = state.get("join_requests", {}).get(group, {})
            summary["awaiting_write"] = bool(repo.get("readonly") and request.get("sent"))
            summary["auto_handoff"] = autohandoff.enabled(repo)
            groups.append(summary)
            remarks = self._remarks(settings, group)
            record = changes.scoped_record(state["repos"].get(group, {}), repo)
            summary["alarm"] = bool(record.get("pending_warnings"))
            if record.get("protocol_readonly") and not repo.get("readonly"):
                summary.update(readonly=True, readonly_reason=_READONLY_PROTOCOL)
            # Muted here (in effect: parser.muted_here): a tag on the row, no unread or new count, its own band.
            summary["muted"] = parser.muted_here(state, group, repo["me"])
            try:
                topics = {i["filename"] for i in items if i["repo"] == group}
                topics.update(favorites.get(group, ()))
                topics.update(state["published"].get(group, {}))
                topics.update(r["filename"] for r in state["outbox"].values() if r["group"] == group)
                listed = self._history(group, state, topics=topics)
                syncing = {r["filename"] for r in listed["letters"] if r.get("read_pending")}
                queued = {i["filename"]: i for i in history.matching_queue(items, repo, listed)
                          if i["filename"] not in syncing}
            except (gitio.GitError, OSError, ValueError) as error:
                summary.update(unread=0, new=0, pending=0, scanned_at=None, not_scanned=False,
                               error=i18n.diagnostic(str(error), self._lang()))
                continue
            report = reports.get(group) if isinstance(reports, dict) else None
            seen = (report.get("last_seen") or report.get("last_ok")) if isinstance(report, dict) else None
            unread = listed.get("unread_names")
            if unread is None:
                unread = {r["filename"] for r in listed["letters"] if r.get("unread")}
            oids = listed.get("inbox_oids", {})
            opened = {name for name in unread | queued.keys() if name in oids
                      and self._store.is_seen(group, name, oids[name], state=state)}
            # What came while the group was muted here is unread, never new (quiet_names), also once unmuted.
            quiet = set(state.get("quiet_names", {}).get(group) or ())
            mine = next((m.get("state") for m in listed.get("member_info") or () if m.get("id") == repo["me"]), None)
            from .bridgeadmin import can_mute
            allowed, reason = can_mute(summary.get("readonly"), mine)
            summary.update(can_mute=allowed, mute_reason=reason)
            summary.update(unread=len(unread), new=len(unread - opened - quiet), pending=len(queued),
                           last_activity=max((r["time"] for r in listed["letters"]), default=listed.get("last_activity") or "") or None,
                           not_scanned=not listed["sha"],
                           scanned_at=seen.get("wall") if listed["sha"] and isinstance(seen, dict) else None)
            if listed.get("last_activity"):
                summary["last_activity"] = max(summary["last_activity"] or "", listed["last_activity"])
            summary["activity"] = activity_time(arrived.get(group), summary["last_activity"], now)
            if record.get("scan_error"):
                summary["error"] = i18n.diagnostic(record["scan_error"], self._lang())
            if include_items:
                warnings.extend(dict(w, label=shown[group]) for w in
                                changes.warning_rows(self._store, group, record, self._lang(), roster=_roster(listed)))
                history.include_queue_errors(listed, queued.values(), self._lang())
                _, local = self._handled_rows(state, group, {self._store.item_key(i) for i in queued.values()})
                for row in listed["letters"]:
                    name = row["filename"]
                    topic = dict(group=group, label=shown[group], filename=name, title=row.get("title", name))
                    if name in favorites.get(group, []):
                        starred.append(topic)
                    if name in queued and (row["folder"] == "inbox" or name in local):
                        item = queued[name]
                        sender = row.get("from", "")
                        pending.append(dict(topic, kind="letter", sender=sender, departed=row.get("departed", False), display_name=remarks.get(sender, sender),
                                            queue_key=self._store.item_key(item), blob=row.get("blob"), is_new=name not in opened))
                        # Only when so: marking it as read moves it to archive/ (said in the batch confirmation);
                        # it waits here only, read on the remote.
                        pending[-1].update((k, True) for k, on in (("archives", row.get("archives")),
                                                                   ("local_unread", name in local)) if on)
                        if no_ai:
                            pending[-1].update(self._unanalyzed(item, repo, state, self._lang()))
        group_order(groups, now)
        if not include_items:
            return groups
        rank = {g["group"]: i for i, g in enumerate(groups)}
        starred.sort(key=lambda r: rank[r["group"]])   # a group's own stars keep their order
        hotkey = prefs.value(settings, "hotkey")
        return dict(ok=True, groups=groups, pending=warnings + pending, starred=starred,
                    group_list_quiet_open=prefs.value(settings, "group_list_quiet_open"),
                    auto_handoff_offered=self._auto_offered(), discovered=discovery.view(self._config, state, settings),
                    reminder_mode=backends.reminder_setting(settings)[0],
                    hotkey=hotkey, hotkey_ready=self._hotkey_ready(hotkey),
                    status=self.client_status(), theme=self.client_theme(), language=i18n.effective(settings),
                    drawer_open=self._drawer_open, chat_open=self._chat_open)

    @staticmethod
    def _remarks(settings, group):
        remarks = prefs.value(settings, "remarks").get(group)
        return {k: v for k, v in remarks.items() if isinstance(v, str)} if isinstance(remarks, dict) else {}

    @staticmethod
    def _stars(settings):
        return {k: [n for n in names if isinstance(n, str) and valid_filename(n)]
                for k, names in prefs.value(settings, "starred").items() if isinstance(names, list)}

    def _group_config_path(self):
        return self._config_path or locations.config_path(locations.root_of_data(self._store.data))

    def _reload_groups(self):
        from main import validate_config
        from .groupadmin import _read_config
        config = _read_config(self._group_config_path())
        validate_config(config)
        self._config = config
        self._repos = {group_key(r): r for r in config["repos"]}
        self._history_to_save.clear()
        self._chat_cache.clear()
        self._drawer_cache = None
        self._seen_heads.clear()
        with self._round_lock:
            self._round_data = None

    def client_write_request(self, key, preview=None, confirmed=False):
        from .invites import request_access
        return request_access(self._config, self._repos[key], self._store, preview, confirmed)

    def client_add_group_check(self, link, branch=None, clone_dir=None, group=None):
        """The check before joining. Nothing is chosen for the user: the working folder field stays as it is, and
        workdir_candidates lists the clones of the repository found on this computer (workdirs.candidates), not the
        clone folder the join would use (result["path"], clone_dir or Dot Bridge's own). group: another group of
        the repository (its folder name); without it, a repository with more than one group answers with the list
        of them (code "groups", groupadmin.add_group). one_click: a group found on this device may be joined without
        showing this result first (discovery.one_click)."""
        from .groupadmin import add_group
        result = add_group(self._group_config_path(), self._store, link, branch=branch, dry_run=True,
                           clone_dir=clone_dir, lang=self._lang(), group=group)
        if result.get("github") and result.get("code") not in ("already_added", "groups"):
            result["workdir_candidates"] = self._workdir_candidates(result["github"], clone=result.get("path"))
        return dict(result, one_click=discovery.one_click(result))

    def _workdir_candidates(self, github, current=None, clone=None):
        """The groups as the sidebar shows them (_reload_groups follows each change the window makes)."""
        from .workdirs import candidates
        return candidates(github, self._config["repos"], default=self._default_workdir(self._settings()),
                          current=current, clone=clone, data=self._store.data)

    def client_workdir_candidates(self, group):
        """Folders on this computer that look like clones of the group's repository, for its working folder card:
        not the one linked now, nor any that linking refuses. Only paths; nothing is linked or written."""
        if not isinstance(group, str) or group not in self._repos:
            raise ValueError(i18n.t("missing_repo", self._lang()))
        repo = self._repos[group]
        found = self._workdir_candidates(repo["github"], current=repo) if repo.get("github") else []
        # The card opens with its ticks as they are: the hook in the linked folder now, else whether linking adds it;
        # the hooks for running sessions in the linked folder.
        root = locations.root_of_config(self._group_config_path())
        session = hooks.view(root, repo, self._config, self._store.data)
        return dict(ok=True, group=group, candidates=found, session_hooks=session,
                    running_hooks=hooks.view_running(root, repo))

    def client_add_group(self, link, workdir=None, confirm=False, branch=None, expected_status=None, clone_dir=None,
                         group=None):
        from .groupadmin import add_group
        if confirm is not True:
            raise ValueError("加入群组需要二次确认")
        result = add_group(self._group_config_path(), self._store, link, workdir=workdir,
                           branch=branch, expected_status=expected_status, clone_dir=clone_dir, lang=self._lang(),
                           group=group)
        if result["ok"]:
            self._reload_groups()
        return result

    def client_discovered(self, refresh=False):
        """The groups found on this device that are not added, as drawer_data has them (discovery.view). refresh:
        looks in the folders of this device first (about a second at most)."""
        if type(refresh) is not bool:
            raise ValueError(i18n.t("arg_invalid", self._lang()))
        if refresh:
            try:
                discovery.look(self._config, self._store, locations.root_of_config(self._group_config_path()))
            except OSError:
                pass   # state.json is held elsewhere: what was found before is still an answer
        return dict(ok=True, **discovery.view(self._config, self._store.read(), self._read_settings()))

    def client_discovery_ignore(self, item, on=True):
        """item: the key of a found group (owner/name, or owner/name/<folder name>), no longer listed, or listed
        again with on=False. Nothing but this device's settings changes."""
        if not isinstance(item, str) or type(on) is not bool:
            raise ValueError(i18n.t("arg_invalid", self._lang()))
        key = discovery.ignore(self._store.data, item, on)
        self._refresh(drawer_only=True, groups=[], kinds=["discovered"])
        return dict(ok=True, item=key, ignored=on)

    def client_leave_group_preview(self, key):
        from .groupadmin import leave_group
        return leave_group(self._group_config_path(), self._store, key, lang=self._lang())

    def client_leave_group_confirm(self, key, preview_hash, confirm=True):
        from .groupadmin import leave_group
        if confirm is not True or not isinstance(preview_hash, str):
            raise ValueError("请先确认退出预览")
        result = leave_group(self._group_config_path(), self._store, key, preview_hash=preview_hash)
        self._reload_groups()
        return result

    def admin_groups(self, refresh=False):
        if type(refresh) is not bool:
            raise ValueError(i18n.t("arg_invalid", self._lang()))
        cache = self._store.read().get("admin_groups", {})
        rows = []
        names = shown_names(self._labels())
        asked = {}   # being an admin is the repository's: its groups ask once
        for key, repo in self._repos.items():
            entry = cache.get(key, {})
            if refresh or not 0 <= time.time() - entry.get("at", 0) < 86400 or "admin" not in entry:
                github = group_github(repo).casefold()
                if github in asked:
                    entry = dict(asked[github])
                else:
                    try:
                        entry = dict(admin=announcements.is_admin(self._config, group_github(repo),
                                                                  store=self._store))
                    except Exception as error:
                        entry = dict(admin=False, error=str(error) or type(error).__name__)
                    if github:
                        asked[github] = dict(entry)
                with self._store.edit() as state:
                    state.setdefault("admin_groups", {})[key] = dict(entry, at=time.time())
            row = dict(group=key, label=names[key], admin=entry["admin"] and not repo.get("readonly"))
            if "error" in entry:
                row["error"] = i18n.diagnostic(entry["error"], self._lang())   # cached in Chinese
            rows.append(row)
        # In the sidebar's order (group_order): the one it shows when there is one, else worked out now.
        cached = self._drawer_cache
        order = cached["groups"] if cached and set(self._repos) == {g["group"] for g in cached["groups"]} \
            else self.client_groups()
        rank = {g["group"]: i for i, g in enumerate(order)}
        rows.sort(key=lambda r: rank.get(r["group"], len(rank)))
        return dict(ok=True, groups=rows)

    def _check_announcement(self, groups, text):
        announcements.validate_body(text)
        if (not isinstance(groups, list) or not 1 <= len(groups) <= 20
                or any(not isinstance(g, str) or g not in self._repos for g in groups)
                or len(set(groups)) != len(groups)):
            raise ValueError("请选择 1 至 20 个不同的已配置群组")

    def announce_preview(self, groups, text):
        self._check_announcement(groups, text)
        rows, hashes, labels = [], {}, self._labels()
        for group in groups:
            try:
                preview = announcements.announce(self._group_config_path(), self._store, group, text)
            except Exception as error:
                lang = self._lang()
                return dict(ok=False, group=group,
                            error=i18n.t("api_group_error", lang, group=group, detail=i18n.diagnostic(str(error), lang)))
            hashes[group] = preview["preview_hash"]
            rows.append(dict(group=group, label=labels[group], preview_hash=hashes[group],
                             exposure=preview.get("exposure", "unknown")))
        return dict(ok=True, groups=rows, text=text, preview_hash=announcements.combined_hash(hashes))

    def announce_send(self, groups, text, preview_hash):
        self._check_announcement(groups, text)
        hashes = {group: announcements.saved_hash(self._store, group, text) for group in groups}
        if announcements.combined_hash(hashes) != preview_hash:
            raise i18n.coded(ValueError("公告预览已变化，请重新预览"), "preview_changed")
        results = []
        for group in groups:
            try:
                announcements.announce(self._group_config_path(), self._store, group, text, preview_hash=hashes[group])
                results.append(dict(group=group, ok=True))
            except Exception as error:
                row = dict(group=group, ok=False, error=i18n.diagnostic(str(error), self._lang()) or type(error).__name__)
                if isinstance(getattr(error, "ui_code", None), str):
                    row["code"] = error.ui_code
                results.append(row)
        return dict(ok=all(row["ok"] for row in results), results=results)

    def client_notices(self):
        from .notices import LIFETIME, render
        cutoff = time.time() - LIFETIME
        lang = self._lang()
        rows = [render(row, lang) for row in reversed(self._store.read().get("notices", [])) if row["at"] >= cutoff]
        return dict(ok=True, unread=sum(not row["read"] for row in rows), notices=rows)

    def client_notice_history(self, offset=0, limit=50):
        from .notices import render
        if type(offset) is not int or type(limit) is not int or min(offset, limit) < 0:
            raise ValueError("分页参数须为非负整数")
        rows = self._store.read().get("notices", [])[::-1]
        lang = self._lang()
        return dict(ok=True, total=len(rows), notices=[render(row, lang) for row in rows[offset:offset + limit]])

    def client_mark_notices_read(self, ids=None):
        if ids is not None and (not isinstance(ids, list) or not all(isinstance(i, str) for i in ids)):
            raise ValueError("通知编号须为字符串列表")
        selected = set(ids or [])
        with self._store.edit() as state:
            for row in state.get("notices", []):
                if ids is None or row["id"] in selected:
                    row["read"] = True
        return dict(ok=True)

    def client_mark_notices_unread(self, ids):
        """Unread again (the reverse of client_mark_notices_read): counted on the bell until the list is next
        opened. Not shown on the tray again."""
        if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
            raise ValueError("通知编号须为字符串列表")
        selected = set(ids)
        with self._store.edit() as state:
            for row in state.get("notices", []):
                if row["id"] in selected:
                    row["read"] = False
        return dict(ok=True)

    def client_pending_invites(self):
        state = self._store.read()
        labels = self._labels(state)
        return [dict(key=key, label=labels[key], login=item["login"],
                     stage=item["stage"], invited_at=item["invited_at"])
                for key, group in state.get("pending_invites", {}).items() if key in self._repos
                for item in group.values()]

    def client_groups(self):
        with self._view_round(None):
            return self._drawer(False)

    def set_group_label(self, group, label):
        from .groupadmin import set_group_label
        result = set_group_label(self._group_config_path(), self._store, group, label)
        self._reload_groups()
        return result

    def _auto_offered(self):
        """Whether the groups' menus offer to hand letters to an AI on their own: where there is a Claude Code, whose
        open sessions take them in. One that runs in an editor only is not found, but its sessions are recorded."""
        return (any(target in handoff.RUNNING for target in self._available_targets())
                or session_inbox.any_recorded(self._store.data))

    def _auto_handoff_group(self, group):
        if not isinstance(group, str) or group not in self._repos:
            raise ValueError(i18n.t("missing_repo", self._lang()))
        return self._repos[group]

    def client_auto_handoff(self, group):
        """Whether letters of this group go to an AI on their own, from whom, and whether one could now
        (autohandoff.view)."""
        return autohandoff.view(self._store, self._config, self._auto_handoff_group(group), self._group_config_path())

    def client_set_auto_handoff(self, group, on, names):
        """names: everyone who is trusted (the members of client_auto_handoff), not only who changed."""
        autohandoff.save(self._group_config_path(), self._store, self._auto_handoff_group(group), on, names)
        self._reload_groups()
        return self.client_auto_handoff(group)

    def client_link_workdir(self, group, folder, confirmed=True, session_hooks=None, running_hooks=None,
                            legacy_hooks=False):
        """Links (or changes) a group's working folder; a read-only group too: only this device's files change.
        session_hooks: the working folder card's tick, whether the folder gets the letter reminder and BRIDGE_ME
        (linking the folder linked now again with false takes them out, the hooks for running sessions with them);
        running_hooks: the handoff dialog's tick (and the card's second one), whether it gets the hooks for running
        sessions (true turns the reminder on too, false leaves it); omitted, as groupadmin.link_workdir decides.
        legacy_hooks: only the ticks of an old whole-repository group's own clone (drawer_data: legacy_hook_folder)."""
        from .groupadmin import link_workdir, not_a_folder
        lang = self._lang()
        if not isinstance(group, str) or group not in self._repos:
            raise ValueError(i18n.t("missing_repo", lang))
        if (type(legacy_hooks) is not bool or legacy_hooks and session_hooks is None and running_hooks is None
                or session_hooks is not None and type(session_hooks) is not bool
                or running_hooks is not None and type(running_hooks) is not bool
                or session_hooks is False and running_hooks):
            raise ValueError(i18n.t("arg_invalid", lang))
        if confirmed is not True:
            return dict(ok=False, code="confirm_required", error=i18n.t("project_link_confirm", lang))
        folder = folder.strip() if isinstance(folder, str) else ""
        # The command line takes a relative path too; the rest is groupadmin.check_workdir's.
        if not folder.isprintable() or not Path(folder).expanduser().is_absolute():
            raise not_a_folder(lang)
        try:
            result = link_workdir(self._group_config_path(), self._store, group, folder, session_hooks=session_hooks,
                                  running_hooks=running_hooks, legacy_hooks=legacy_hooks)
        except PermissionError:
            if session_hooks is None and running_hooks is None:
                raise
            return dict(ok=False, code="workdir_settings", error=i18n.t("workdir_hooks_failed", lang))
        self._reload_groups()
        return dict(result, group=result["key"], code="linked")

    def client_unlink_workdir(self, group):
        from .groupadmin import unlink_workdir
        if not isinstance(group, str) or group not in self._repos:
            raise ValueError(i18n.t("missing_repo", self._lang()))
        result = unlink_workdir(self._group_config_path(), self._store, group)
        self._reload_groups()
        return dict(result, group=result["key"], code="unlinked")

    def client_create_bridge_preview(self, link, platform, agents_line=False, branch=None, workdir=None, clone_dir=None,
                                     group_info=None):
        """group_info: {name, purpose, project} of the new group's GROUP.md (null: the repository's name, 开发)."""
        from .bridgeadmin import create_bridge
        if group_info is not None and not isinstance(group_info, dict):
            raise ValueError(i18n.t("arg_invalid", self._lang()))
        about = {k: group_info.get(k) for k in ("name", "purpose", "project")} if group_info else {}
        return create_bridge(self._group_config_path(), self._store, link, platform=platform,
                             agents_line=agents_line, branch=branch, workdir=workdir, clone_dir=clone_dir, **about)

    def client_create_bridge_confirm(self, link, preview_hash, confirm=True, workdir=None, public_ok=False):
        """public_ok: the tick of the preview of a public repository (bridgeadmin.create_bridge)."""
        from .bridgeadmin import create_bridge
        if confirm is not True or not isinstance(preview_hash, str) or type(public_ok) is not bool:
            raise ValueError("请先确认建桥预览")
        result = create_bridge(self._group_config_path(), self._store, link, preview_hash=preview_hash, workdir=workdir,
                               public_ok=public_ok)
        self._reload_groups()
        return result

    def client_create_subgroup_preview(self, link, group, platform, branch=None, workdir=None, clone_dir=None,
                                       group_info=None):
        """A new group in the repository link, in .bridge/groups/<group> (bridgeadmin.create_subgroup); clone_dir:
        where its clone goes (null: Dot Bridge's own folder); group_info: {name, purpose, project} of its GROUP.md
        (null: the folder's name, 开发)."""
        from .bridgeadmin import create_subgroup
        if group_info is not None and not isinstance(group_info, dict):
            raise ValueError(i18n.t("arg_invalid", self._lang()))
        about = {k: group_info.get(k) for k in ("name", "purpose", "project")} if group_info else {}
        if about.get("purpose") == "":
            about["purpose"] = None
        return create_subgroup(self._group_config_path(), self._store, link, group, platform=platform,
                               branch=branch, workdir=workdir, clone_dir=clone_dir, **about)

    def client_create_subgroup_confirm(self, link, group, preview_hash, confirm=True, workdir=None, public_ok=False):
        """public_ok: the tick of the preview of a public repository, as for a new bridge."""
        from .bridgeadmin import create_subgroup
        if confirm is not True or not isinstance(preview_hash, str) or type(public_ok) is not bool:
            raise ValueError("请先确认建桥预览")
        result = create_subgroup(self._group_config_path(), self._store, link, group, preview_hash=preview_hash,
                                 workdir=workdir, public_ok=public_ok)
        self._reload_groups()
        return result

    def client_update_status(self):
        return updates.status(self._store, self._config, self._lang())

    def client_update_preview(self):
        return updates.preview(self._store, self._config, self._lang())

    def client_update_check_now(self):
        updates.check(self._store, self._config, manual=True)
        return self.client_update_status()

    def client_update_install(self, preview_hash, confirm=False):
        # The installer's prompts (--language) are in the language the window shows, saved or not.
        return updates.install(self._store, self._config, self._ui_language(), preview_hash, confirm)

    def client_upgrade_bridge_status(self, key):
        from .bridgeupgrade import status
        return status(self._group_config_path(), self._store, key, lang=self._lang())

    def client_upgrade_bridge_preview(self, key, choices=None):
        from .bridgeupgrade import upgrade
        return upgrade(self._group_config_path(), self._store, key, choices=choices, lang=self._lang())

    def client_upgrade_bridge_confirm(self, key, preview_hash, confirm=True, choices=None):
        from .bridgeupgrade import upgrade
        if confirm is not True or not isinstance(preview_hash, str):
            raise ValueError("请先确认协议升级预览")
        return upgrade(self._group_config_path(), self._store, key, preview_hash=preview_hash, choices=choices)

    def client_invite_preview(self, key, login):
        from .bridgeadmin import invite
        return invite(self._group_config_path(), self._store, key, login, lang=self._lang())

    def client_invite_confirm(self, key, login, preview_hash, confirm=True):
        from .bridgeadmin import invite
        if confirm is not True or not isinstance(preview_hash, str):
            raise ValueError("请先确认邀请预览")
        return invite(self._group_config_path(), self._store, key, login, preview_hash=preview_hash, lang=self._lang())

    def client_group_info_preview(self, key, name, purpose, project=""):
        """The group's GROUP.md as these fields make it, to confirm (bridgeadmin.edit_group_info)."""
        from .bridgeadmin import edit_group_info
        return edit_group_info(self._group_config_path(), self._store, key, name, purpose, project)

    def client_group_info_confirm(self, key, name, purpose, project, preview_hash, confirm=True):
        from .bridgeadmin import edit_group_info
        if confirm is not True or not isinstance(preview_hash, str):
            raise ValueError("请先确认群信息预览")
        return edit_group_info(self._group_config_path(), self._store, key, name, purpose, project,
                               preview_hash=preview_hash)

    def client_mute_preview(self, key, on, platform=None):
        """The card that mutes (on) or unmutes the group (bridgeadmin.mute), its lines in the page's language: what
        others do, what this device does, the review; unmuting, the platform to go back to (platform: as typed)."""
        from .bridgeadmin import mute
        return mute(self._group_config_path(), self._store, key, on, platform, lang=self._lang())

    def client_mute_confirm(self, key, on, preview_hash, platform=None, confirm=True):
        from .bridgeadmin import mute
        if confirm is not True or not isinstance(preview_hash, str):
            raise ValueError("请先确认静音预览")
        return mute(self._group_config_path(), self._store, key, on, platform, preview_hash=preview_hash)

    def _group_filter(self, groups):
        if groups is not None and (not isinstance(groups, list) or
                                   any(not isinstance(g, str) or g not in self._repos for g in groups)):
            raise ValueError("群组范围无效")
        return groups

    def drawer_data(self, groups=None, version=None):
        with self._drawer_cache_lock, self._view_round(version):
            selected = self._group_filter(groups)
            cached = self._drawer_cache
            if not cached or set(self._repos) != {g["group"] for g in cached["groups"]}:
                selected = None
            data = self._drawer(True, selected)
            if selected is not None:
                for field in ("groups", "pending", "starred"):
                    data[field] += [r for r in cached[field] if r["group"] not in selected]
                order = {group: i for i, group in enumerate(self._repos)}
                data["pending"].sort(key=lambda r: (r["kind"] != "warning", order[r["group"]]))
                group_order(data["groups"], time.time())
                rank = {g["group"]: i for i, g in enumerate(data["groups"])}
                data["starred"].sort(key=lambda r: rank[r["group"]])
            self._drawer_cache = data
            return data

    def _letters(self, group, *, full):
        state, items = self._snapshot()
        result = self._history(group, state, limit=None if full else 2000, excerpt=full)
        queued = history.matching_queue(items, self._repos[group], result)
        lang = self._lang()
        if full:
            opened = self._seen_inbox(group, state, result)
            # What came while the group was muted here is unread, never new (quiet_names), as its row in the sidebar
            # has it (_drawer), also once unmuted: seen, and not to be made new again (quiet).
            quiet = set(state.get("quiet_names", {}).get(group) or ())
            history.include_queue_errors(result, queued, lang)
            record = changes.scoped_record(state["repos"].get(group, {}), self._repos[group])
            result["warnings"] = changes.warning_rows(self._store, group, record, lang, with_detail=True,
                                                     roster=_roster(result))
            for warning in result["warnings"]:
                warning["label"] = result["label"]
        result.pop("inbox_oids", None)
        repo = self._repos[group]
        no_ai = backends.selection(self._config, settings=self._settings())[0] == "none"
        index = history.pending_index(self._store, queued, reader=None if no_ai else repo["me"],
                                      lang=lang, with_points=full)
        if no_ai:
            for item in queued:
                index[group, item["filename"]].update(self._unanalyzed(item, repo, state, lang))
        from .handoff import records_by_letter
        handled, local = self._handled_rows(state, group, {self._store.item_key(i) for i in queued})
        for row in result["letters"]:
            entry = index.get((group, row["filename"]))
            here = local.get(row["filename"])
            if here:
                # Unread here only: read on the remote, waiting here (in archive/ too, the last reader's tick).
                row["local_unread"] = here
            if entry and (row["folder"] == "inbox" or here) and not row.get("read_pending"):
                row.update(entry, pending=True)
            elif row["filename"] in handled and not row.get("pending"):
                # What was done with it here, and when: ignored, marked as read, read elsewhere.
                row["handled"] = handled[row["filename"]]
        # A waiting letter shows only its own version's records: one its sender changed since was not handed off.
        current = {row["filename"]: row["queue_key"] for row in result["letters"]
                   if row.get("pending") and row.get("queue_key")}
        handed = records_by_letter(self._store, state, group, lang, current)
        held = autohandoff.held(self._store, self._config, repo, state, queued,
                                locations.root_of_config(self._group_config_path())) if full else {}
        for row in result["letters"]:
            if row["filename"] in handed:
                # Every handoff of this letter, oldest first: where it went, when, and how. It stays waiting until it
                # is marked as read; one that is not can be handed off again from these.
                row["handoffs"] = handed[row["filename"]]
            if full:
                if row.get("pending"):   # why it has not gone to an AI on its own, where it could
                    row["auto_held"] = held.get(row.get("queue_key"))
                row["seen"] = row["folder"] == "inbox" and (row["filename"] in opened or row["filename"] in quiet)
                if row["folder"] == "inbox" and row["filename"] in quiet:
                    row["quiet"] = True
                row.setdefault("key_points", [])
        return result

    @staticmethod
    def _handled_rows(state, group, queued):
        """By filename, for a group's letter rows: handled {status, at} (its latest version; at None for one handled
        before times were kept), and local_unread {at} (unread here only): for the version waiting in the queue
        (queued: their keys), not one its sender changed since, nor one ignored meanwhile."""
        times = state.get("handled_at", {})
        handled = {}
        for key, status in state["handled"].items():
            parts = _key_parts(key)
            if parts[:1] != [group]:
                continue
            at = times.get(key)
            previous = handled.get(parts[1])
            if previous is None or (at or 0) >= (previous["at"] or 0):
                handled[parts[1]] = dict(status=status, at=at)
        local = {}
        for key, entry in state.get("local_unread", {}).items():
            parts = _key_parts(key)
            if parts[:1] == [group] and key in queued:
                local[parts[1]] = dict(at=entry.get("at") if isinstance(entry, dict) else None)
        return handled, local

    def client_letters(self, group):
        try:
            return self._letters(group, full=False)
        except (gitio.GitError, OSError, ValueError) as error:
            return {"ok": False, "error": i18n.diagnostic(str(error), self._lang())}

    def _inbox_repo(self, group, filename):
        if not isinstance(group, str) or group not in self._repos:
            raise ValueError(i18n.t("missing_repo", self._lang()))
        if not isinstance(filename, str) or not send.valid_filename(filename):
            raise ValueError(i18n.t("信件文件名不合格", self._lang()))
        return self._repos[group]

    def client_mark_seen(self, group, filename, blob=None):
        repo = self._inbox_repo(group, filename)
        if blob is not None:
            if not isinstance(blob, str):
                raise ValueError("原信版本无效")
            with self._store.broadcasting():
                changed = self._store.mark_seen(group, filename, blob, cached_head=self._seen_heads.get(group, (None, {})))
            if changed is not NotImplemented:
                return self._seen_result(group, changed)
        record = self._store.read()["repos"].get(group, {})
        sha = history.checked_commit(record)
        if not sha:
            if blob is not None:
                return {"ok": False, "stale": True}
            raise ValueError(i18n.t("bad_sha", self._lang()))
        oids = record.get("inbox_oids")
        cached_sha, cached = self._seen_heads.get(group, (None, {}))
        if oids is None and cached_sha == sha:
            oids = cached
        if oids is None:
            # Older scans predate the persisted index.
            inbox = gitio.Git(repo["path"]).objects(sha, paths(bridge_root(repo)).inbox)
            oids = {name: info[2] for name, info in inbox.items() if info[0] in (b"100644", b"100755")}
        current = oids.get(filename)
        if blob is not None and current != blob:
            return {"ok": False, "stale": True}
        if not current:
            raise ValueError("原信已归档、已删除，或不是普通文件")
        with self._store.broadcasting():
            changed = self._store.mark_seen(group, filename, current, checked=sha)
        return self._seen_result(group, changed)

    def _seen_result(self, group, changed):
        if changed is None:
            return {"ok": False, "stale": True}
        if changed:
            self._refresh(groups=[group], kinds=["pending", "history"])
        return {"ok": True}

    def client_mark_shown(self, group, filename, commit):
        """The chat card calls this after it rendered a pending letter's full text from client_body at commit.
        Only a version whose full text was displayed while its analysis was current can be analysis background
        once marked read or handed off. Checked here, not taken from the page."""
        repo = self._inbox_repo(group, filename)
        lang = self._lang()
        state, items = self._checked_queue()
        sha = history.checked_commit(state["repos"].get(group, {}))
        if not sha:
            raise ValueError(i18n.t("bad_sha", lang))
        # The checked queue holds only pending versions at the checked commit; handled ones are gone.
        item = next((i for i in items if i["repo"] == group and i["filename"] == filename), None)
        if commit != sha or item is None:
            raise ValueError(i18n.t("stale", lang))
        # client_body read this blob at commit, so the text on screen is the queued version.
        entry = gitio.Git(repo["path"]).objects(sha, paths(bridge_root(repo)).inbox).get(filename)
        if not entry or entry[0] not in (b"100644", b"100755") or entry[2] != item.get("blob_id"):
            raise ValueError(i18n.t("stale", lang))
        # A configured letter limit can exceed the review window's display limit.
        parsed = item.get("parsed")
        body = parsed.get("body") if isinstance(parsed, dict) else None
        if item.get("format_error") or not isinstance(body, str) or len(body.encode("utf-8")) > history._BODY_BYTES:
            raise ValueError(i18n.t("bad_letter", lang))
        report, error = analyze.cached_analysis(item, repo["me"], lang)
        if (backends.selection(self._config, settings=self._settings())[0] == "none"
                or not report or error or item.get("analysis_pending")):
            raise ValueError(i18n.t("pending", lang))
        with self._store.broadcasting():
            self._store.mark_shown(item)
        return {"ok": True}

    def _local_keys(self, state, items, group, filename):
        """Keys of this letter unread here only (Store.mark_unread_here), of the version waiting in the queue (items):
        not of one its sender changed since, whose receipt is unticked on the remote again."""
        waiting = {self._store.item_key(i) for i in items if i["repo"] == group and i["filename"] == filename}
        return [key for key in state.get("local_unread", {}) if key in waiting]

    def client_mark_read(self, group, filename, blob=None):
        """The read receipt is queued and goes out at once. archives: being the last to read it moves the letter to
        archive/. A letter unread here only is read here again: its receipt is ticked on the remote already, nothing
        is pushed (local)."""
        repo = self._inbox_repo(group, filename)
        lang = self._lang()
        state, items = self._store.snapshot()
        local = self._local_keys(state, items, group, filename)
        if local:
            for key in local:
                self._store.mark_read_here(key)
            return dict(ok=True, local=True, groups=[group])
        sha = history.checked_commit(state["repos"].get(group, {}))
        if not sha:
            raise ValueError(i18n.t("bad_sha", lang))
        item = send.inbox_read_item(self._config, repo, sha, filename, state=state)
        if blob is not None and blob != item["blob_id"]:
            return {"ok": False, "stale": True, "error": i18n.diagnostic("原信版本已变化", lang)}
        listed = dict(sha=sha, inbox_oids={filename: item["blob_id"]})
        same_name = (entry for entry in items if entry["filename"] == filename)
        queued = history.matching_queue(same_name, repo, listed)
        key = self._store.item_key(queued[0]) if queued else None
        task = outbox.read_task(self._config, repo, self._store, queued[0] if queued else item, key, checked=item)
        return dict(self._enqueue([task]), archives=item.get("archives", False))

    def client_mark_unread(self, group, filename):
        """Unread again on this device only, for a letter whose read receipt is on the remote (pushed from here, or
        read elsewhere). The remote stays read (taking a tick back would change the group's protocol): the letter
        waits here again, rebuilt from the reviewed copy (inbox, or archive/ when it went there), until it is
        marked as read here again, which pushes nothing."""
        repo = self._inbox_repo(group, filename)
        lang = self._lang()
        state, items = self._store.snapshot()
        if any(r["group"] == group and r["filename"] == filename and r["kind"] == "read"
               for r in state["outbox"].values()):
            raise i18n.coded(ValueError(i18n.t("unread_here_queued", lang)), "queued")
        item, receipts = history.reviewed_item(self._config, repo, state["repos"].get(group, {}), filename, lang=lang,
                                               state=state)
        if item is None or repo["me"] not in (receipts or {}):
            raise ValueError(i18n.t("stale", lang))
        key = self._store.item_key(item)
        handled = state["handled"].get(key)
        if handled == "ignored":
            raise i18n.coded(ValueError(i18n.t("unread_here_ignored", lang)), "ignored")
        published = state["published"].get(group, {}).get(filename) or {}
        read = (receipts[repo["me"]] or handled in ("replied", "marked_read", "read_elsewhere")
                or published.get("kind") == "read" and published.get("blob") == item["blob_id"])
        if not read or key in state.get("local_unread", {}) or any(self._store.item_key(i) == key for i in items):
            raise i18n.coded(ValueError(i18n.t("unread_here_not_read", lang)), "not_read")
        self._store.mark_unread_here(item)
        return dict(ok=True, groups=[group], key=key)

    def client_unignore(self, group, filename):
        """Undo ignore: the letter waits to be reviewed again, its queue item as it was kept (or rebuilt from the
        reviewed copy when an older version did not keep it). One read elsewhere since, or no longer there, is
        only not ignored any more."""
        repo = self._inbox_repo(group, filename)
        lang = self._lang()
        state = self._store.read()
        keys = [k for k, status in state["handled"].items()
                if status == "ignored" and _key_parts(k)[:2] == [group, filename]]
        if not keys:
            raise i18n.coded(ValueError(i18n.t("unignore_none", lang)), "not_ignored")
        kept = {self._store.item_key(i): i for i in self._store.kept_items(group) if i["filename"] == filename}
        for key in keys:
            item = kept.get(key)
            if item is None:
                fresh, receipts = history.reviewed_item(self._config, repo, state["repos"].get(group, {}), filename,
                                                        lang=lang, state=state)
                if fresh is not None and self._store.item_key(fresh) == key and receipts.get(repo["me"]) is False:
                    item = fresh
            if item is not None:
                self._store.unignore(item)
            else:
                from .state import put_back
                with self._store.edit() as live:
                    if live["handled"].get(key) == "ignored":
                        del live["handled"][key]
                        live.get("handled_at", {}).pop(key, None)
                        put_back(live, key)   # should a scan find it waiting after all
        return dict(ok=True, groups=[group])

    def client_mark_unseen(self, group, filename, blob):
        """New again: the letter's New badge comes back (the reverse of client_mark_seen)."""
        self._inbox_repo(group, filename)
        if not isinstance(blob, str) or not blob:
            raise ValueError(i18n.t("arg_invalid", self._lang()))
        key = self._store.key(group, filename, blob)
        with self._store.edit() as state:
            state["seen"].pop(key, None)
        return dict(ok=True, groups=[group])

    def chat_data(self, group, groups=None, version=None):
        selected = self._group_filter(groups)
        if selected is not None and group not in selected and group in self._chat_cache:
            return self._chat_cache[group]
        with self._view_round(version):
            data = self._chat(group)
        self._chat_cache[group] = data
        return data

    def _chat(self, group):
        result = self._letters(group, full=True)
        settings = self._settings()
        remarks, stars = self._remarks(settings, group), self._stars(settings).get(group, [])
        messages = result.pop("letters")
        replies = Counter(r["reply_to"] for r in messages if r.get("reply_to"))
        for row in messages:
            sender = row.get("from", "")
            name = row["filename"]
            row.update(sender=sender, display_name=remarks.get(sender, sender), title=row.get("title", name),
                       summary=row.get("summary", ""), pending=bool(row.get("pending")), risk_level=row.get("risk_level"),
                       reply_count=replies[name], starred=name in stars)
        # Each member with their state (parser.Membership.state): the chat card draws from it, never judges it.
        states = {m["id"]: m.get("state", "active") for m in result.get("member_info") or ()}
        result["members"] = [dict(id=n, display_name=remarks.get(n, n), departed=False, state=states.get(n, "active"))
                             for n in result["members"]]
        target = self.client_chat_target()
        focus = None
        if group == target.get("group"):
            focus = target["filename"]
            if any(w["sha"] == target.get("warning") for w in result["warnings"]):
                focus = changes.WARNING_FOCUS_PREFIX + target["warning"]
        state = self._snapshot()[0]
        exposure = repoinfo.exposure(state, self._repos[group].get("github"))   # the title's tag
        shown = shown_names(self._labels(state))[group]
        # What the group is for, from its reviewed GROUP.md (null without one): a new letter in a group for chatting
        # starts as 闲聊.
        info = groupinfo.of(state, group) or {}
        purpose = info.get("purpose") if info.get("name") else None
        return dict(result, ok=True, me=self._repos[group]["me"], messages=messages, focus=focus, theme=self.client_theme(),
                    exposure=exposure, shown_name=shown, purpose=purpose,
                    muted=parser.muted_here(state, group, self._repos[group]["me"]))

    def _topic(self, group, filename):
        if not isinstance(filename, str) or not valid_filename(filename):
            raise ValueError(i18n.t("arg_invalid", self._lang()))
        rows = self._history(group, self._store.read())["letters"]
        for row in rows:
            if row["filename"] == filename:
                return row
        raise ValueError(i18n.t("unknown_path", self._lang()))

    def star_topic(self, group, filename, on):
        if type(on) is not bool:
            raise ValueError(i18n.t("arg_invalid", self._lang()))
        self._topic(group, filename)
        def update(previous):
            names = set(previous or ())
            if on:
                names.add(filename)
            else:
                names.discard(filename)
            return sorted(names)

        backends.update_group_setting(self._store.data, "starred", group, update)
        return {"ok": True, "starred": on}

    def client_search_messages(self, group, commit, query, filters=None, all_groups=False):
        if not isinstance(group, str) or group not in self._repos:
            raise i18n.coded(ValueError(i18n.t("missing_repo", self._lang())), "missing_repo")
        filters = {} if filters is None else filters
        invalid = i18n.coded(ValueError(i18n.t("bad_args", self._lang())), "bad_args")
        if (type(all_groups) is not bool or not isinstance(query, str) or not query.strip() or len(query) > 120
                or not isinstance(filters, dict) or filters.keys() - {"sender", "date_from", "date_to", "letter_type"}
                or any(not isinstance(value, str) for value in filters.values())
                or filters.get("letter_type", "") not in ("", "闲聊", "提问", "请求", "交接", "回复")):  # i18n: wire
            raise invalid
        start, end = filters.get("date_from"), filters.get("date_to")
        for day in (start, end):
            try:
                if day and date.fromisoformat(day).isoformat() != day:
                    raise invalid
            except ValueError:
                raise invalid from None
        if start and end and start > end:
            raise invalid

        repos = {key: repo.copy() for key, repo in self._repos.items() if all_groups or key == group}

        def checked():
            records = self._store.read()["repos"]
            versions = {}
            for key, repo in repos.items():
                record = records.get(key, {})
                inputs = record.get("checked_inputs", record.get("scan_inputs", {}))
                identity = dict(me=repo["me"], path=str(repo["path"]), branch=repo.get("branch"),
                                github=repo.get("github", ""), scope=repo.get("scope", "repo"))
                if any(k in inputs and inputs[k] != v for k, v in identity.items()):
                    continue
                sha = history.checked_commit(record)
                if sha:
                    limit = self._config.get("max_letter_bytes", gitio.DEFAULT_MAX_LETTER_BYTES)
                    versions[key] = sha, min(limit, inputs.get("max_letter_bytes", limit))
            return versions

        versions = checked()
        if versions.get(group, (None,))[0] != commit or (not all_groups and not commit):
            raise i18n.coded(ValueError(i18n.t("stale", self._lang())), "stale")
        matches = []
        infos = self._store.read()
        for key, (sha, limit) in versions.items():
            matches.extend(history.search_bodies(repos[key], {"checked_sha": sha}, query, **filters,
                                                 max_letter_bytes=limit, info=groupinfo.of(infos, key)))
        if checked() != versions or any(self._repos.get(key) != repo for key, repo in repos.items()):
            raise i18n.coded(ValueError(i18n.t("stale", self._lang())), "stale")
        matches.sort(key=lambda row: (row["time"], row["filename"]), reverse=True)
        return dict(ok=True, code="ok", commit=commit, matches=matches)

    def client_body(self, group, folder, filename):
        if not isinstance(group, str) or group not in self._repos:
            return {"ok": False, "error": i18n.t("missing_repo", self._lang())}
        state = self._store.read()
        record = state["repos"].get(group, {})
        result = history.get_body(self._repos[group], record, folder, filename, lang=self._lang(), cache_dir=self._store.data)
        if result.get("ok") or folder != "inbox" or not isinstance(filename, str):
            return result
        rows = [state["published"].get(group, {}).get(filename)]
        rows.extend(r for r in state["outbox"].values() if r["group"] == group and r["filename"] == filename)
        for row in rows:
            if row and row["kind"] == "compose":
                return dict(ok=True, path=f"{paths(bridge_root(self._repos[group])).inbox}/{filename}",
                            commit=row.get("candidate"), body=richtext.parse(row["draft"]["body"]))
        return result

    def client_status(self):
        now = health.now()
        view = _view.get()
        result = verdict.one_shot(self._store.data, now, report=view[2]) if view else verdict.one_shot(self._store.data, now)
        if result.red:
            level = "red"
        elif result.confirming or result.state != "ok":
            level = "checking"
        elif result.hints or not result.ok:
            level = "amber"
        else:
            level = "ok"
        extra = []
        lang = self._lang()
        if backends.selection(self._config, settings=self._settings())[0] == "none":
            extra.append(i18n.t("no_ai", lang))
        finding = next(iter(result.red or result.hints), None)
        if sys.platform == "win32" and result.red and finding.code in verdict.RESIDENT_FIXES:
            extra.append(i18n.t(verdict.RESIDENT_FIXES[finding.code], lang))
        if result.red and finding.code == "FAILING" and finding.facts.get("count") == 1:
            # The line says that the last scan failed and how (first_line); what went wrong is in the tooltip.
            extra.append(verdict.reason(finding, now, lang=lang))
        return {"level": level, "code": finding.code if finding else level,
                "line": verdict.first_line(result, now, lang=lang).removeprefix("[bridge] "),
                "extra": extra + [verdict.reason(f, now, lang=lang) for f in result.more] +
                         [verdict.hint_text(f, now, lang=lang) for f in result.hints if f is not result.app],
                "scanning": desktop.scan_asked(self._store.data, now)}

    def client_theme(self):
        return prefs.value(self._settings(), "theme")

    def set_theme(self, id):
        if id not in THEMES:
            raise ValueError(i18n.t("arg_invalid", self._lang()))
        backends.update_setting(self._store.data, "theme", id)
        return {"ok": True}

    def client_open_review(self, queue_key):
        return self.select(queue_key)

    def client_uninstall(self):
        """Only launch the native preview. Consent never comes from the webview."""
        from . import maintenance
        root = locations.root_of_data(self._store.data)
        if sys.platform != "win32" or not locations.bundled(root):
            return {"ok": False, "code": "uninstall_unavailable"}
        maintenance.launch_uninstall(root)
        return {"ok": True, "code": "ok"}

    def set_tray_enabled(self, enabled):
        """Start at sign-in. The tray that runs now stays as it is."""
        if type(enabled) is not bool:
            raise ValueError(i18n.t("arg_invalid", self._lang()))
        from .tray.core import configure_startup
        configure_startup(self._store.data, "enable" if enabled else "disable")
        return {"ok": True, "code": "ok"}

    @staticmethod
    def _close_action(settings):
        return prefs.value(settings, "close_action")

    def set_close_action(self, action):
        if action not in CLOSE_ACTIONS:
            raise ValueError(i18n.t("arg_invalid", self._lang()))
        backends.update_setting(self._store.data, "close_action", action)
        return {"ok": True}

    def _hotkey_ready(self, hotkey):
        """Only the running Windows tray registers the global hotkey (macOS has none), and not one that another
        program holds: the tray writes that one down in tray.json."""
        from .tray.core import DEFAULT_HOTKEY, parse_hotkey
        if sys.platform != "win32" or health.lock_held(self._store.data / health.TRAY_LOCK) is not True:
            return False
        tray = health.read(self._store.data / "tray.json")
        failed = tray.get("hotkey_failed") if isinstance(tray, dict) else None
        if not isinstance(failed, str):
            return True
        try:
            wanted = parse_hotkey(hotkey)
        except ValueError:
            wanted = parse_hotkey(DEFAULT_HOTKEY)   # what the tray registers then
        return wanted is None or wanted[0] != failed

    def set_hotkey(self, hotkey):
        from .tray.core import parse_hotkey
        parsed = parse_hotkey(hotkey)
        canonical = parsed[0] if parsed is not None else ""
        backends.update_setting(self._store.data, "hotkey", canonical)
        health.ring(self._store.data)
        return {"ok": True, "hotkey": canonical}

    def _settings_group(self, group):
        if group is None and len(self._repos) == 1:
            return next(iter(self._repos))
        if not isinstance(group, str) or group not in self._repos:
            raise ValueError(i18n.t("missing_repo", self._lang()))
        return group

    def set_remarks(self, remarks, group=None):
        group = self._settings_group(group)
        if not isinstance(remarks, dict) or len(remarks) > 200:
            raise ValueError(i18n.t("arg_invalid", self._lang()))
        cleaned = {}
        for k, v in remarks.items():
            if not isinstance(k, str) or not 0 < len(k) <= 64 or not isinstance(v, str):
                raise ValueError(i18n.t("arg_invalid", self._lang()))
            val = v.strip()[:32]
            if val:
                cleaned[k] = val
        if cleaned:
            listed = self._history(group, self._store.read(), limit=0)
            if listed["sha"]:
                cleaned = {name: value for name, value in cleaned.items() if name in listed["members"]}
        backends.update_group_setting(self._store.data, "remarks", group, lambda _: cleaned)
        return {"ok": True, "remarks": cleaned}

    def _save_group_choice(self, field, group, choice):
        def override(_):
            # Removal holds the same settings lock. A stale window cannot restore a removed group.
            if self._config_path is not None:
                from .groupadmin import _read_config
                if not any(group_key(r) == group for r in _read_config(self._config_path)["repos"]):
                    raise ValueError(i18n.t("missing_repo", self._lang()))
            return choice

        return backends.update_group_setting(self._store.data, field, group, override)

    def client_set_auto_popup(self, group, on):
        if not isinstance(on, bool) or group is None:
            raise ValueError(i18n.t("arg_invalid", self._lang()))
        group = self._settings_group(group)
        self._save_group_choice("auto_popup", group, on or None)
        return dict(ok=True, group=group, auto_popup=on)

    def set_reminder_mode(self, mode, group=None):
        if mode not in backends.REMINDER_MODES and not (group is not None and mode == "follow"):
            raise ValueError(i18n.t("arg_invalid", self._lang()))
        if group is None:
            backends.update_setting(self._store.data, "reminder_mode", mode)
            result = dict(ok=True, reminder_mode=mode)
        else:
            group = self._settings_group(group)
            settings = self._save_group_choice("group_reminder_modes", group, None if mode == "follow" else mode)
            effective, follow = backends.reminder_setting(settings, group)
            result = dict(ok=True, reminder_mode=effective, group=group, follow=follow)
        health.ring(self._store.data)
        return result

    def client_scan_now(self):
        """code: "started", "queued" (after the scan under way: the click is kept), "setup" or "closed" (nothing scans;
        the page says why). The footer says "scanning" from the next snapshot on (client_status)."""
        return {"ok": True, "code": desktop.scan_now(self._store.data)}

    def client_open_group(self, group, target_filename=None):
        return self.open_chat(group, target_filename)

    def _startup_group(self):
        key = prefs.value(self._settings(), "last_chat_group")
        return key if key in self._repos else None

    def _remember_chat_group(self, group):
        if group == getattr(self, "_last_group", None):
            return
        try:
            if self._migration_pending and self._config_path is not None:
                # Navigation must leave legacy settings untouched until group keys are migrated.
                from .state import read_json
                config = read_json(self._config_path)
                if not config or [r.get("key") for r in config["repos"]] != list(self._repos):
                    return
            backends.update_setting(self._store.data, "last_chat_group", group)
            self._last_group = group
        except (OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError):
            pass  # Missing or read-only preferences must not block navigation.

    def _group_chat_target(self, group, focus):
        if not isinstance(group, str) or group not in self._repos:
            raise ValueError(i18n.t("missing_repo", self._lang()))
        item = None
        target = {"group": group, "label": self._labels()[group], "filename": None}
        if isinstance(focus, str) and focus.startswith(changes.WARNING_FOCUS_PREFIX):
            sha = focus.removeprefix(changes.WARNING_FOCUS_PREFIX)
            self._warning(group, sha)
            target["warning"] = sha
        elif focus is not None:
            item = next((i for i in self._checked_queue()[1] if i["repo"] == group and i["filename"] == focus), None)
            if item is None:
                self._topic(group, focus)
            target["filename"] = focus
        if item is not None:
            with self._selection:
                self._current = self._store.item_key(item)
        return target

    def _device_chat_target(self, peer):
        """One of the user's own computers, or a remote group as "remote:<its ID>"."""
        if isinstance(peer, str) and peer.startswith("remote:"):
            return next(({"device": peer, "label": row["name"]} for row in remote_groups.status(self._store)["groups"]
                         if row["id"] == peer.removeprefix("remote:")), None)
        roster = devices.status(self._store)
        if roster["status"] != "active" or not isinstance(peer, str):
            return None
        for member in roster["devices"]:
            if member["id"] == peer:
                return {"device": peer, "label": member["name"]}
        return None

    def client_chat_focus(self, group, focus=None):
        target = self._group_chat_target(group, focus)
        self._chat_target = target
        self._chat_cache.pop(group, None)
        self._remember_chat_group(group)
        return {"ok": True, **target}

    def open_chat(self, group, focus=None):
        started_ms = time.time_ns() // 1_000_000
        return self._show_chat(self._group_chat_target(group, focus), started_ms, page=True)

    def open_device_chat(self, peer):
        started_ms = time.time_ns() // 1_000_000
        target = self._device_chat_target(peer)
        if not target:
            raise ValueError(i18n.t("arg_invalid", self._lang()))
        return self._show_chat(target, started_ms, page=True)

    def _show_chat(self, target, started_ms, *, page=False, quiet=False):
        """page: the sidebar's page asks. It goes on working after the sidebar has been put away or closed, and opens
        a group that was added meanwhile. No window comes up then: the card comes back with the sidebar."""
        with self._window_lock:
            if page and (not self._drawer_open or self._leaving.over):
                self._chat_restore = target
                return {"ok": True, **target}
            self._leaving.reopen()
            self._chat_target = target
            if "group" in target:
                self._chat_cache.pop(target["group"], None)
                self._remember_chat_group(target["group"])
            self._chat_restore = None
            self._chat_open = True
            if quiet:
                self._present_chat(True, target, started_ms, quiet=True)
            elif self._present_chat is not None:
                self._present_chat(True, target, started_ms)
            elif self._chat_window is not None:
                self._chat_window.set_title(f"Dot Bridge · {target['label']}")
                self._chat_window.show()
        return {"ok": True, **target}

    def close_chat(self):
        with self._window_lock:
            self._chat_restore = None
            return ClientApi._hide_chat(self)

    def _hide_chat(self):
        with self._window_lock:
            if self._present_chat is not None:
                self._present_chat(False)
            elif self._chat_window is not None:
                self._chat_window.hide()
            self._chat_open = False
        return {"ok": True, "chat_open": False}

    def toggle_drawer(self, force=None):
        if force is not None and type(force) is not bool:
            raise ValueError(i18n.t("arg_invalid", self._lang()))
        with self._window_lock:
            opened = not self._drawer_open if force is None else force
            if opened:
                self._leaving.reopen()
            if self._slide_drawer is not None:
                self._slide_drawer(opened)
            self._drawer_open = opened
            if not opened:
                ClientApi._follow_drawer(self, False)
        if opened:
            ClientApi._follow_drawer(self, True)
        return {"ok": True, "drawer_open": opened}

    def _follow_drawer(self, opened):
        """收起侧边栏就是收起 Dot Bridge：聊天卡片一起收回；再展开时把收起前开着的卡片原样带回来。
        展开时不要拿着 _window_lock 调用：核对设备名单要读状态文件，关窗不等它。"""
        with self._window_lock:
            if not opened:
                if self._chat_open:
                    self._chat_restore = dict(self._chat_target) if self._chat_target else None
                    ClientApi._hide_chat(self)
                return
            saved = target = self._chat_restore
            self._chat_restore = None
            if not target or self._chat_open:
                return
        if "device" in target:
            target = self._device_chat_target(target["device"])
            if not target:
                return
        elif target["group"] not in self._repos:
            return
        with self._window_lock:
            if self._drawer_open:
                self._show_chat(target, time.time_ns() // 1_000_000)
            else:
                self._chat_restore = saved   # put away again in the meantime

    def client_chat_target(self, with_version=False):
        target = self._chat_target or {}
        if "device" not in target:
            if target.get("group") not in self._repos:
                target = {"group": self._startup_group() or next(iter(self._repos), None), "filename": None}
            repo = self._repos.get(target["group"])
            target = dict(target, label=self._labels()[target["group"]] if repo else None)
        result = dict(target, chat_open=self._chat_open)
        if with_version:
            result["version"] = self._refresh_version
        return result

    def client_compose_preview(self, group, recipients, letter_type, subject, body, mention, reply_to=None):
        if not isinstance(group, str) or group not in self._repos:
            return {"ok": False, "error": i18n.t("missing_repo", self._lang())}
        try:
            preview = send.compose_preview(
                self._config, self._repos[group], self._store,
                recipients, letter_type, subject or "", body, mention,
                reply_to=reply_to or None,
            )
            return {"ok": True, **preview}
        except (OSError, ValueError) as error:
            return {"ok": False, "error": i18n.diagnostic(str(error), self._lang())}

    def client_compose_send(self, group, recipients, letter_type, subject, body, mention,
                            expected_filename, expected_sha256, reply_to=None, expected_status_sha256=None, replace_id=None):
        if not isinstance(group, str) or group not in self._repos:
            raise ValueError(i18n.t("missing_repo", self._lang()))
        draft = dict(recipients=recipients, letter_type=letter_type, subject=subject or "", body=body,
                     mention=mention, expected_filename=expected_filename, expected_sha256=expected_sha256,
                     reply_to=reply_to or None, expected_status_sha256=expected_status_sha256 or None)
        # Sent from the window: it waits its undo window first (client_cancel_outbox gives the draft back).
        task = outbox.compose_task(self._config, self._repos[group], self._store, draft, undo=True)
        return dict(self._enqueue([task], replace_id=replace_id), filename=expected_filename)

    def _check_enqueue_target(self, group):
        outbox.check_enqueue_target(self._config, self._repos[group], self._store, self._config_path)

    def _enqueue(self, tasks, *, replace_id=None):
        for group in {task["group"] for task in tasks}:
            self._check_enqueue_target(group)
        outbox.enqueue(self._store, tasks, replace_id=replace_id)
        # undo_until, for a letter sent from the window: until then client_cancel_outbox takes it back.
        rows = [{k: t[k] for k in ("id", "group", "filename", "kind", "undo_until") if k in t} for t in tasks]
        result = dict(ok=True, queued=True, groups=sorted({row["group"] for row in tasks}), tasks=rows)
        until = max((t.get("undo_until") or 0 for t in tasks), default=0)
        if until:
            result["undo_until"] = until
        return result

    def _failed_task(self, id):
        row = self._store.read()["outbox"].get(id)
        if not row or row["status"] != "failed" or row["group"] not in self._repos:
            raise ValueError("找不到失败的投递任务")
        return row

    def client_outbox_draft(self, id):
        row = self._failed_task(id)
        if row["kind"] != "compose":
            raise ValueError("该任务没有发信草稿")
        return dict(ok=True, group=row["group"], to=row["to"], **row["draft"])

    def client_cancel_outbox(self, ids):
        """Take back letters or read receipts that have not gone out (outbox.cancel), each: a letter in its undo
        window, or one waiting to be tried again, or failed. A letter's draft comes back, for the composer.
        Replaces the old discard, which took failed ones only. The read receipt of a device message is taken back
        the same way (device_mail.cancel); it names no group."""
        lang = self._lang()
        if (not isinstance(ids, list) or not 1 <= len(ids) <= 50 or len(set(ids)) != len(ids)
                or not all(isinstance(i, str) and 0 < len(i) <= 64 for i in ids)):
            raise ValueError(i18n.t("bad_args", lang))
        results, groups = [], set()
        for id in ids:
            state = self._store.read()
            row = state["outbox"].get(id)
            outcome = "gone"
            if row is None:
                # Gone meanwhile: delivered (it has its published row), or taken back already.
                delivered = next((r for rows in state["published"].values() for r in rows.values()
                                  if r.get("id") == id), None)
                if delivered:
                    row, outcome = delivered, "already_delivered"
            elif row["kind"] == "device":
                try:
                    outcome, row = device_mail.cancel(self._store, id)
                except ValueError:
                    outcome = "gone"
            elif row["group"] in self._repos:
                try:
                    outcome, row = outbox.cancel(self._store, self._repos[row["group"]], id)
                except ValueError:
                    outcome = "gone"
            entry = dict(id=id, outcome=outcome)
            if row and row["kind"] == "device":
                entry.update(kind="device", message=row["envelope"].get("message"))
            elif row:
                entry.update(group=row["group"], filename=row["filename"], kind=row["kind"])
                groups.add(row["group"])
                if row["kind"] == "compose" and outcome in ("cancelled", "maybe_delivered"):
                    entry["draft"] = dict(group=row["group"], to=row["to"], **row["draft"])
            results.append(entry)
        result = dict(ok=any(r["outcome"] != "busy" for r in results), results=results, groups=sorted(groups))
        if not result["ok"]:
            result.update(code="busy", error=i18n.t("outbox_cancel_busy", lang))
        return result

    def client_retry_outbox(self, id):
        """A failed read receipt again; or one that waits to be tried again after errors (still syncing): now."""
        row = self._store.read()["outbox"].get(id)
        if row and row["status"] == "pending" and row["group"] in self._repos and row["kind"] != "device":
            if not row.get("attempts"):
                raise ValueError(i18n.t("outbox_not_tried", self._lang()))
            with self._store.edit() as state:
                live = state["outbox"].get(id)
                if not live or live["status"] != "pending":
                    raise ValueError("任务已变化")
                live["next_attempt"] = 0
            return dict(ok=True, queued=True, groups=[row["group"]])
        row = self._failed_task(id)
        if row["kind"] != "read":
            raise ValueError("请重新编辑并确认发信预览")
        _, repo = outbox.current_target(self._config, self._repos[row["group"]], self._config_path)
        if outbox._identity(repo) != row["identity"]:
            raise ValueError("群组配置已变化")
        state = self._store.read()
        record = state["repos"].get(row["group"], {})
        require_writable(repo, self._store, record=record)
        sha = history.checked_commit(record)
        if not sha or send.inbox_read_item(self._config, repo, sha, row["filename"],
                                           state=state)["blob_id"] != row["blob"]:
            raise ValueError("原信版本已变化，请重新核对")
        with self._store.edit() as state:
            latest = state["repos"].get(row["group"], {})
            require_writable(repo, self._store, record=latest)
            if state["outbox"].get(id) != row or history.checked_commit(latest) != sha:
                raise ValueError("任务已变化")
            state["outbox"][id].update(status="pending", next_attempt=0, pinned=sha, last_error="")
        return dict(ok=True, queued=True, groups=[row["group"]])
