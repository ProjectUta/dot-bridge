"""New-mail presentation with a temporary store and no desktop processes."""
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from swall import desktop, scan, settings, webui, win_dock
from swall.state import FileLock, Store, read_json
from swall.tray.core import Tray
from tests.test_ui_in_place import CHAT, SIDEBAR, PageTest

MAIN, SUB = "Example/Team", "Example/Team/docs"
SHA = "a" * 40


class PopupTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(TemporaryDirectory())
        self.data = Path(tmp)
        self.store = Store(self.data)
        self.repos = [dict(key=key, github=MAIN, me="Me", branch="main", path=tmp, label=label, subgroup=sub)
                      for key, label, sub in [(MAIN, "Team", None), (SUB, "Guides", "docs")]]
        with self.store.edit() as state:
            state["repos"] = {k: dict(checked_sha=SHA, last_sha=SHA) for k in (MAIN, SUB)}
        self.api = webui.Api(dict(repos=self.repos), self.store)
        self.api._present_chat = Mock()
        self.enterContext(patch.object(sys, "platform", "win32"))
        self.enterContext(patch.object(desktop, "is_running", return_value=True))
        self.launch = self.enterContext(patch.object(desktop, "launch"))
        self.full = self.enterContext(patch.object(win_dock, "full_screen", return_value=False))

    def letter(self, group=SUB, minute=1, **fields):
        item = dict(repo=group, filename=f"20261220-090{minute}-PrivateTitle.md", fingerprint=str(minute),
                    pinned=SHA, parsed=dict(sender="Member", body="PrivateBody"), **fields)
        self.store.put(item)
        return self.store.item_key(item)

    def check(self):
        scan.maybe_launch_ui(Store(self.data), self.repos, self.launch, {})

    def enable(self, group=SUB):
        self.assertEqual(self.api.client_set_auto_popup(group, True), dict(ok=True, group=group, auto_popup=True))

    def balloon(self):
        tray = Tray.__new__(Tray)
        tray.data, tray.scheduler, tray.refresh = self.data, Mock(), Mock()
        title, message = tray.group_notice("zh")
        self.assertNotIn("PrivateTitle", title + message)
        self.assertNotIn("PrivateBody", title + message)
        return tray, message

    def test_default_off_and_local_choice(self):
        self.assertIn("client_set_auto_popup", webui._METHODS)
        self.assertFalse(any(g["auto_popup"] for g in self.api.client_groups()))
        self.letter()
        self.check()
        self.launch.assert_not_called()
        self.assertIn("Team · Guides", self.balloon()[1])
        self.enable()
        other = webui.Api(dict(repos=self.repos), self.store)
        self.assertEqual({g["group"]: g["auto_popup"] for g in other.drawer_data()["groups"]},
                         {MAIN: False, SUB: True})
        for args in [(SUB, 1), (None, True), ("unknown", True)]:
            self.assertFalse(other.client_set_auto_popup(*args)["ok"])
        self.check()
        self.launch.assert_not_called()
        self.assertEqual(other.client_set_auto_popup(SUB, False), dict(ok=True, group=SUB, auto_popup=False))

    def test_cold_start_latest_once_and_click(self):
        self.enable(MAIN)
        self.enable()
        key = self.letter(SUB, 3)
        self.letter(MAIN, 2)
        self.letter(MAIN, 1)
        self.check()
        self.check()  # another Store, even before the balloon was consumed
        focus = dict(group=SUB, automatic=key)
        self.launch.assert_called_once_with("review", focus=focus)
        webui._scan_open(self.api, focus)
        self.assertEqual(self.api._chat_target["group"], SUB)
        self.assertEqual(self.api._present_chat.call_args.kwargs, dict(quiet=True))
        tray, message = self.balloon()
        self.assertIn("Team · Guides 等 2 个群", message)
        self.check()
        self.launch.assert_called_once()
        self.api.open_chat(MAIN)
        tray.act("notice")
        click = self.launch.call_args.kwargs["focus"]
        self.assertEqual(click, dict(group=SUB, automatic=None))
        webui._scan_open(self.api, click)
        self.assertEqual(self.api._chat_target["group"], SUB)
        self.assertNotIn("quiet", self.api._present_chat.call_args.kwargs)

    def test_latest_enabled_chat_and_latest_balloon_can_differ(self):
        self.enable()
        self.letter(SUB, 1)
        self.letter(MAIN, 2)
        self.check()
        self.assertEqual(self.launch.call_args.kwargs["focus"]["group"], SUB)
        tray, message = self.balloon()
        self.assertIn("Team 等 2 个群", message)
        self.assertEqual(tray.notice["key"], MAIN)

    def test_resident_keeps_current_chat_and_refreshes(self):
        self.enable()
        self.letter()
        wake = SimpleNamespace(signal=Mock())
        with FileLock(self.data / "ui.lock", None), patch.dict(sys.modules, {"swall.tray.win_wake": wake}):
            self.check()
            self.check()
        path, = (self.data / "ui-requests").glob("*.json")
        request = read_json(path)
        self.assertEqual(request["action"], "scan")
        self.launch.assert_not_called()
        window = self.api._chat_window = Mock()
        form = window.native
        form.WindowState, form.Visible = "Normal", True
        form.Handle.ToInt64.return_value = 42
        form.Invoke.side_effect = lambda action: action()
        user = Mock()
        user.GetWindowLongW.return_value = 0
        user.GetForegroundWindow.return_value = 81
        self.enterContext(patch.dict(sys.modules, System=SimpleNamespace(Action=lambda f: f)))
        self.enterContext(patch.object(win_dock, "_user32", return_value=user))
        for current in (MAIN, SUB):
            self.api.open_chat(current)
            target = self.api._chat_target
            self.api._present_chat.reset_mock()
            with patch.object(self.api, "_refresh") as refresh:
                webui._scan_open(self.api, request["focus"])
                refresh.assert_called_once_with(groups=[SUB])
            self.assertIs(self.api._chat_target, target)
            self.api._present_chat.assert_not_called()
            self.assertEqual([c.args for c in user.SetWindowPos.call_args_list],
                             [(42, -1, 0, 0, 0, 0, 0x13), (42, -2, 0, 0, 0, 0, 0x13)])
            user.reset_mock()
        user.GetForegroundWindow.return_value = 42
        webui._scan_open(self.api, request["focus"])
        user.GetForegroundWindow.return_value = 81
        self.full.return_value = True
        webui._scan_open(self.api, request["focus"])
        self.full.return_value = False
        settings.write(self.data, dict(reminder_mode="dnd"))
        webui._scan_open(self.api, request["focus"])
        settings.write(self.data, dict(reminder_mode="normal", group_reminder_modes={SUB: "dnd"}))
        webui._scan_open(self.api, request["focus"])
        settings.write(self.data, dict(group_reminder_modes={}))
        with self.store.edit() as state:
            state["muted"] = {SUB: ["Me"]}
        webui._scan_open(self.api, request["focus"])
        with self.store.edit() as state:
            state.pop("muted")
        self.api.client_set_auto_popup(SUB, False)
        webui._scan_open(self.api, request["focus"])
        user.SetWindowPos.assert_not_called()
        user.ShowWindow.assert_not_called()
        window.evaluate_js.assert_not_called()
        window.show.assert_not_called()

    def test_unseen_chat_restores_quietly_unless_suppressed(self):
        self.enable()
        focus = dict(group=SUB, automatic=self.letter())
        window = self.api._chat_window = Mock()
        window.evaluate_js.return_value = True
        for state, visible in (("Minimized", True), ("Normal", False)):
            for current in (MAIN, SUB):
                self.api.open_chat(current)
                window.native.WindowState, window.native.Visible = state, visible
                self.api._present_chat.reset_mock()
                self.full.return_value = True
                webui._scan_open(self.api, focus)
                self.api._present_chat.assert_not_called()
                self.full.return_value = False
                webui._scan_open(self.api, focus)
                self.api._present_chat.assert_called_once()
                self.assertEqual(self.api._chat_target["group"], SUB)
                self.assertEqual(self.api._present_chat.call_args.kwargs, dict(quiet=True))

    def test_unfinished_submission_keeps_target_on_quiet_restore(self):
        self.enable()
        focus = dict(group=SUB, automatic=self.letter())
        window = self.api._chat_window = Mock()
        window.native.WindowState = "Minimized"
        window.evaluate_js.return_value = False
        self.api.open_chat(MAIN)
        target = self.api._chat_target
        self.api._present_chat.reset_mock()
        webui._scan_open(self.api, focus)
        self.assertIs(self.api._chat_target, target)
        self.api._present_chat.assert_called_once()
        self.assertEqual(self.api._present_chat.call_args.args[:2], (True, None))
        self.assertEqual(self.api._present_chat.call_args.kwargs, dict(quiet=True))
        self.assertIn("canSwitchForMail()", window.evaluate_js.call_args.args[0])

    def test_manual_restore_while_checking_the_page_wins(self):
        self.enable()
        focus = dict(group=SUB, automatic=self.letter())
        window = self.api._chat_window = Mock()
        window.native.WindowState = "Minimized"
        window.native.Visible = True
        self.api.open_chat(MAIN)
        self.api._present_chat.reset_mock()

        def restore(script):
            window.native.WindowState = "Normal"
            return True

        window.evaluate_js.side_effect = restore
        with patch.object(self.api, "_refresh") as refresh:
            webui._scan_open(self.api, focus)
            refresh.assert_called_once_with(groups=[SUB])
        window.evaluate_js.assert_called_once()
        self.api._present_chat.assert_not_called()
        self.assertEqual(self.api._chat_target["group"], MAIN)

    def test_suppressed_mail_never_replayed(self):
        self.enable()
        self.full.return_value = True
        self.letter()
        self.check()
        self.full.return_value = False
        settings.write(self.data, dict(reminder_mode="dnd", group_reminder_modes={SUB: "normal"}))
        self.letter(minute=2)
        self.check()
        settings.write(self.data, dict(reminder_mode="normal", group_reminder_modes={SUB: "dnd"}))
        self.letter(minute=3)
        self.check()
        settings.write(self.data, dict(group_reminder_modes={}))
        with self.store.edit() as state:
            state["muted"] = {SUB: ["Me"]}
        self.letter(minute=4)
        self.check()
        with self.store.edit() as state:
            state.pop("muted")
        self.check()
        self.launch.assert_not_called()
        self.letter(minute=5)
        self.check()
        self.launch.assert_called_once()

    def test_group_name_is_bounded_and_metadata_failure_keeps_mail(self):
        self.repos[1]["label"] = "First\nSecond\x00" + "a" * 60
        self.letter()
        self.check()
        name = self.store.read()["scan_group"]["name"]
        self.assertTrue(name.startswith("Team · First Second "))
        self.assertEqual(len(name), 40)
        self.assertIn(name, self.balloon()[1])
        self.letter(minute=2)
        with patch("swall.notices.mail_group", side_effect=ValueError()):
            self.check()
        self.assertIn("Member", self.balloon()[1])

    def test_recheck_after_delivery(self):
        self.enable()
        key = self.letter()
        focus = dict(group=SUB, automatic=key)
        self.full.return_value = True
        webui._scan_open(self.api, focus)
        self.full.return_value = False
        self.api.client_set_auto_popup(SUB, False)
        webui._scan_open(self.api, focus)
        self.enable()
        self.letter(minute=2)
        webui._scan_open(self.api, dict(group=SUB, automatic="stale"))
        self.api._present_chat.assert_not_called()

    def test_security_and_popup_failure(self):
        self.enable()
        with self.store.edit() as state:
            state["repos"][SUB]["pending_warnings"] = ["file"]
        self.letter()
        self.letter(minute=2, format_error="bad")
        self.check()
        self.launch.assert_not_called()
        self.assertEqual(len(self.store.read()["scan_alerts"]), 2)
        with self.store.edit() as state:
            state["repos"][SUB]["pending_warnings"] = []
        self.launch.side_effect = OSError()
        self.letter(minute=3)
        self.check()
        self.check()
        self.launch.assert_called_once()
        self.assertIn("安全告警", self.balloon()[1])
        self.assertIn("Guides", self.balloon()[1])

    def test_windows_quiet_show_uses_native_handle_for_both_stages(self):
        window = Mock()
        window.native.WindowState = "Minimized"
        window.native.Invoke.side_effect = lambda action: action()
        window.native.Handle.ToInt64.return_value = 42
        self.api._chat_card = SimpleNamespace(quiet=True)
        show = webui._chat_reveal(window, self.api)
        user = Mock()
        user.GetWindowLongW.return_value = 0
        with patch.dict(sys.modules, System=SimpleNamespace(Action=lambda f: f)), patch.object(
                win_dock, "_user32", return_value=user):
            show()
            show()
        self.assertEqual(user.ShowWindow.call_count, 2)
        for call in user.ShowWindow.call_args_list:
            self.assertEqual(call.args, (42, win_dock.SW_SHOWNOACTIVATE))
        for call in user.SetWindowPos.call_args_list:
            self.assertTrue(call.args[-1] & win_dock.SWP_NOACTIVATE)
        window.show.assert_not_called()
        window.restore.assert_not_called()

    def test_mac_quiet_or_refresh_only(self):
        self.enable()
        key = self.letter()
        with patch.object(sys, "platform", "darwin"):
            self.check()
            self.launch.assert_not_called()
            with FileLock(self.data / "ui.lock", None):
                key = self.letter(minute=2)
                self.check()
                path, = (self.data / "ui-requests").glob("*.json")
                self.assertEqual(read_json(path)["focus"], dict(group=SUB, automatic=key))
            motion = Mock()
            motion.miniaturized.return_value = False
            self.api._chat_card = SimpleNamespace(quiet=True, motion=motion)
            focus = dict(group=SUB, automatic=key)
            for active in (False, None, True):
                motion.on_active_space.return_value = active
                webui._scan_open(self.api, focus)
                self.assertEqual(self.api._chat_open, active is True)
            window = Mock()
            webui._chat_reveal(window, self.api)()
            motion.order_front.assert_called_once()
            window.show.assert_not_called()
            motion.order_front.reset_mock()
            motion.visible.return_value = True
            self.api.open_chat(MAIN)
            target = self.api._chat_target
            with patch.object(self.api, "_refresh") as refresh:
                for active in (True, False, None):
                    motion.on_active_space.return_value = active
                    webui._scan_open(self.api, focus)
                motion.on_active_space.return_value = True
                motion.visible.return_value = None
                webui._scan_open(self.api, focus)
                self.assertEqual(refresh.call_count, 4)
            motion.order_front.assert_called_once()
            self.assertIs(self.api._chat_target, target)
            motion.visible.return_value = False
            motion.miniaturized.return_value = True
            self.api._present_chat.reset_mock()
            with patch.object(self.api, "_refresh") as refresh:
                webui._scan_open(self.api, focus)
                refresh.assert_called_once_with(groups=[SUB])
            self.api._present_chat.assert_not_called()
            motion.miniaturized.return_value = False
            webui._scan_open(self.api, focus)
            self.api._present_chat.assert_called_once()
            self.assertEqual(self.api._present_chat.call_args.kwargs, dict(quiet=True))


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class PopupPageTests(PageTest):
    def test_preview_switch_and_focus_follow_the_selected_group(self):
        self.node(r"""
const page = openPage("drawer.html", {search: "?preview=1&group=moonfen/field-notes&focus=m1", hash: ""});
run(async () => {
  await page.ready;
  const D = window.DotBridgeData;
  const [first, second] = await D.clientGroups();
  assert.equal(first.auto_popup, true);
  assert.equal(second.auto_popup, false);
  await D.setAutoPopup(second.group, true);
  assert.ok((await D.clientGroups())[1].auto_popup);
  await D.chatFocus(second.group, null);
  const target = await D.chatTarget();
  assert.equal(target.group, second.group);
  assert.equal(target.filename, null);
});
""")

    def test_sidebar_switch_saves_per_group_and_rolls_back_a_failure(self):
        self.node(SIDEBAR + r"""
const calls = [];
const page = sidebar({client_set_auto_popup: (group, on) => {
  calls.push([group, on]);
  if (!on) return {ok: false, error: "Cannot save"};
  snapshot.groups[0].auto_popup = on;
  return {ok: true, group, auto_popup: on};
}});
run(async () => {
  await page.ready;
  const toggle = () => one("[data-group-auto-popup]");
  const click = async el => { page.fire(el, "click"); await page.settle(); };
  const menu = async i => click(all("#group-nav-list .group-more-btn")[i]);
  await menu(0);
  const items = $("group-context-menu").children;
  assert.ok(items.indexOf(toggle()) < items.indexOf(one(".group-menu-section")));
  assert.equal(toggle().getAttribute("aria-checked"), "false");
  await click(toggle());
  if (!toggle() || $("group-context-menu").classList.contains("is-hidden-el")) await menu(0);
  assert.equal(toggle().getAttribute("aria-checked"), "true");
  await click(toggle());
  assert.equal(toggle().getAttribute("aria-checked"), "true");
  assert.equal(toast(), "Cannot save");
  assert.deepEqual(calls, [["o/a", true], ["o/a", false]]);
  await menu(1);
  assert.equal(toggle().getAttribute("aria-checked"), "false");
});
""")

    def test_an_inline_reply_keeps_its_chat(self):
        self.node(CHAT + r"""
run(async () => {
  const page = card({});
  await page.ready;
  await open(page, "Title 2.md");
  page.fire(all(".msg-actions button").find(b => text(b) === "Add reply"), "click");
  await page.settle();
  one(".reply-inline-input").value = "a draft";
  assert.equal(window.DotBridgeV2.canSwitchForMail(), false);
  one(".reply-inline-input").value = "";
  assert.ok(window.DotBridgeV2.canSwitchForMail());
});
""")

    def test_direct_and_dialog_handoffs_block_switch_until_settled(self):
        from tests.test_ui_handoff_default import BACK, SPLIT
        self.node(CHAT + BACK + SPLIT + r"""
run(async () => {
  for (const choice of ["claude-cli", null]) {
    saved = choice;
    const answer = defer();
    const page = card(backend({handoff_confirm: () => answer.promise}));
    await page.ready;
    await page.settle();
    await open(page, "Title 2.md");
    page.fire(main(), "click");
    await page.settle();
    if (!choice) {
      goTo(page, "claude-cli");
      await confirm(page);
    }
    assert.equal(window.DotBridgeV2.canSwitchForMail(), false);
    answer.resolve(handed("claude-cli"));
    await page.settle();
    assert.equal(window.DotBridgeV2.canSwitchForMail(), true);
  }
});
""")

    def test_prepare_keeps_group_drafts_and_checks_submissions(self):
        self.node(CHAT + r"""
const sent = defer();
const page = card({chat_data: group => Object.assign(copy(chat), {group})});
run(async () => {
  await page.ready;
  await page.settle();
  const V = window.DotBridgeV2, D = window.DotBridgeData;
  const click = async id => { page.fire($(id), "click"); await page.settle(); };
  const input = $("composer-input");
  input.value = "first draft";
  assert.ok(V.canSwitchForMail());
  assert.ok(await V.prepare({group: "o/g/docs"}));
  assert.equal(input.value, "");
  input.value = "second draft";
  assert.ok(await V.prepare({group: "o/g"}));
  assert.equal(input.value, "first draft");
  D.composePreview = async () => ({ok: true, filename: "letter.md", sha256: "hash"});
  D.composeSend = () => sent.promise;
  await click("composer-send");
  await click("send-confirm-btn");
  assert.equal(V.canSwitchForMail(), false);
  sent.resolve({ok: false, error: "failed"});
  await page.settle();
  assert.ok(V.canSwitchForMail());
  assert.ok(await V.prepare({group: "o/g/docs"}));
  assert.equal(input.value, "second draft");
});
""")
