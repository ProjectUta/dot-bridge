"""Optional Windows journey through the real 远程会话 drawer and chat.

Run python -m unittest tests.devices_check with Playwright and installed Edge.
Screenshots go to build/devices-check. All Git writes use a temporary origin.
"""

import json
import os
import re
import shutil
import time
import unittest
from contextlib import ExitStack
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Event, Thread
from time import monotonic
from types import SimpleNamespace
from unittest.mock import Mock, patch

try:
    from playwright.sync_api import Error as PlaywrightError, expect, sync_playwright
except ImportError:
    sync_playwright = None

from swall import backends, desktop, device_mail, device_protocol as protocol, device_repo
from swall import (devices, handoff, health, i18n, outbox, remote_groups, remote_live, scan, session_ask, session_inbox,
                   webui)
from swall.gitio import Git
from swall.state import write_json
from tests import test_devices, test_remote_live


ROOT = Path(__file__).resolve().parents[1]
SHOTS = ROOT / "build/devices-check"
DESK, LAPTOP = "书房台式", "笔记本"
TEXT = "片头的第二版已经准备好了。"
TASK = "请列出下次剪辑的三个步骤。"
OWN = "本机"   # how the list names the computer it is on


@unittest.skipUnless(os.name == "nt", "Windows desktop journey")
@unittest.skipUnless(sync_playwright, "Install Playwright to run the desktop journey")
class DevicesJourney(unittest.TestCase):
    def setUp(self):
        self.stack = stack = ExitStack()
        self.addCleanup(stack.close)
        pw = stack.enter_context(sync_playwright())
        # tests/__init__.py points USERPROFILE at an empty folder. Without AppData/Local in it Edge finds no default
        # data folder and takes the one Playwright gives it for that: it refuses to be driven.
        (Path(os.environ["USERPROFILE"]) / "AppData/Local").mkdir(parents=True, exist_ok=True)
        try:
            self.browser = pw.chromium.launch(channel="msedge", headless=True, args=["--mute-audio"])
        except PlaywrightError as error:
            if "not found" in str(error).lower() or "doesn't exist" in str(error).lower():
                self.skipTest("Microsoft Edge is not installed")
            raise
        stack.callback(self.browser.close)

    def test_chat_switches(self):
        # Hold real preview responses until another chat owns the shared window.
        page = self.browser.new_page()
        self.addCleanup(page.close)
        page.route("https://**", lambda route: route.abort())
        page.route("http://**", lambda route: route.abort())
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto((ROOT / "swall/web/v2/chat.html").as_uri() + "?preview=1&devices=active&lang=zh&focus=m1")
        page.evaluate("() => DotBridgeV2.ready")
        group, peer = page.evaluate("""async () => {
            const api = DotBridgeData;
            window.shown = [];
            api.markShown = async (...args) => shown.push(args);
            window.release = {};
            window.hold = name => {
                const original = api[name];
                api[name] = (...args) => {
                    api[name] = original;
                    const response = original.apply(api, args);
                    return new Promise(resolve => { release[name] = () => resolve(response); });
                };
            };
            hold("clientBody");
            hold("composePreview");
            return [(await api.chatTarget()).group, (await api.devicesStatus()).devices.find(d => !d.local).id];
        }""")

        def switch(target):
            self.assertTrue(page.evaluate("target => DotBridgeV2.prepare(target)", target))

        field = page.locator("#composer-input")
        send = page.locator("#composer-send")
        page.locator(".msg-card.is-focused .body-toggle").click()   # the original is read once it is opened
        field.fill("群聊草稿")
        send.click()
        switch({"device": peer})
        field.fill(TEXT)
        page.evaluate("() => hold('devicesSend')")
        send.click()
        expect(send).to_be_disabled()
        expect(page.locator("#send-confirm")).to_be_hidden()
        page.evaluate("() => { release.clientBody(); release.composePreview(); }")
        self.assertEqual(page.evaluate("shown"), [])
        expect(page.locator("#send-confirm")).to_be_hidden()
        switch({"group": group})
        page.evaluate("() => release.devicesSend()")
        expect(field).to_have_value("群聊草稿")
        switch({"device": peer})
        expect(field).to_have_value("")
        expect(page.locator(".device-msg-card.is-mine").filter(has_text=TEXT)).to_have_count(1)
        page.evaluate("() => { DotBridgeData.devicesSend = async () => ({ok:false, error:'Busy'}); }")
        field.fill(TEXT)
        field.press("Control+Enter")
        expect(field).to_be_enabled()
        expect(field).to_have_value(TEXT)

        # An open review must close on exit, and an outstanding one must not reopen it.
        page.get_by_text("转到 AI…", exact=True).click()
        modal = page.locator(".device-modal")
        expect(modal).to_be_visible()
        switch({"group": group})
        expect(modal).to_have_count(0)
        expect(field).to_have_value("群聊草稿")
        switch({"device": peer})
        expect(field).to_have_value(TEXT)
        page.evaluate("() => hold('devicesPreview')")
        page.get_by_text("转到 AI…", exact=True).click()
        switch({"group": group})
        page.evaluate("() => release.devicesPreview()")
        expect(modal).to_have_count(0)
        self.assertEqual(errors, [])

    def test_partial_refresh_repaints_wall_even_before_full_refresh(self):
        page = self.browser.new_page()
        self.addCleanup(page.close)
        page.route("https://**", lambda route: route.abort())
        page.route("http://**", lambda route: route.abort())
        page.goto((ROOT / "swall/web/v2/drawer.html").as_uri() + "?preview=1&devices=active&lang=zh")
        page.evaluate("() => DotBridgeV2.ready")
        page.evaluate("""async () => {
            const data = await DotBridgeData.drawer();
            window.statusChanges = [];
            DotBridgeData.drawer = async (groups, version) => {
                statusChanges.push(groups);
                const red = version === 1;
                return {...data, status: {level: red ? 'red' : 'ok',
                    line: red ? '安全墙异常' : '安全墙正常', extra: red ? ['旧提示'] : []}};
            };
            await DotBridgeV2.refresh({version:1, groups:null, kinds:['scan']});
        }""")
        expect(page.locator("#drawer-status-dot.is-red")).to_have_count(1)
        expect(page.locator("#drawer-status-text")).to_have_text("安全墙异常")
        page.evaluate("() => DotBridgeV2.refresh({version:2, groups:[], kinds:['devices']})")
        self.assertEqual(page.evaluate("statusChanges.at(-1)"), [])
        expect(page.locator("#drawer-status-text")).to_have_text("安全墙正常")
        expect(page.locator("#drawer-status-dot.is-red")).to_have_count(0)
        self.assertNotIn("旧提示", page.locator("#drawer-scan-btn").get_attribute("title"))
        page.evaluate("() => DotBridgeV2.refresh()")
        expect(page.locator("#drawer-status-text")).to_have_text("安全墙正常")

    def test_setup_stops_showing_the_code_after_approval(self):
        page = self.browser.new_page()
        self.addCleanup(page.close)
        page.route("https://**", lambda route: route.abort())
        page.route("http://**", lambda route: route.abort())
        page.goto((ROOT / "swall/web/v2/setup.html").as_uri()
                  + "?preview=1&lang=zh&state=logged-in&step=github&devices=disabled")
        page.locator("#gh-devices-join-btn").click()
        expect(page.locator("#setup-dialog-confirm")).to_have_text("发送连接请求")
        page.evaluate("() => { DotBridgeData.hasBackend = () => true; }")
        page.locator("#setup-dialog-confirm").click()
        expect(page.locator("#gh-devices-code-box")).to_be_visible()
        expect(page.locator("#gh-devices-code-heading")).to_have_text("连接请求已发送")
        expect(page.locator("#gh-devices-code-hint")).to_contain_text("请到已连好的电脑上，在「远程会话」里输入这个配对码")
        expect(page.locator("#gh-devices-copy-btn")).to_have_count(0)
        page.evaluate("""async () => {
            const waiting = await DotBridgeData.devicesStatus();
            DotBridgeData.devicesStatus = async () => ({...waiting,status:'active',code:null});
        }""")
        expect(page.locator("#gh-devices-code-box")).to_be_hidden()
        expect(page.locator("#gh-devices-code")).to_have_text("")

    def test_setup_reconnects_a_removed_computer(self):
        page = self.browser.new_page()
        self.addCleanup(page.close)
        page.route("https://**", lambda route: route.abort())
        page.route("http://**", lambda route: route.abort())
        page.goto((ROOT / "swall/web/v2/setup.html").as_uri()
                  + "?preview=1&lang=zh&state=logged-in&step=github&devices=removed")
        expect(page.locator("#gh-devices-desc")).to_contain_text("已断开连接")
        expect(page.locator("#gh-devices-name-input")).to_have_value("Notebook")
        button = page.locator("#gh-devices-join-btn")
        expect(button).to_have_text("重新连接")
        button.click()
        expect(page.locator("#setup-dialog-confirm")).to_have_text("发送连接请求")
        page.locator("#setup-dialog-confirm").click()
        expect(page.locator("#gh-devices-code-heading")).to_have_text("连接请求已发送")
        expect(page.locator("#gh-devices-code")).to_have_text("7K3M Q9TX")

    def start_installs(self, *, paired=False):
        stack = self.stack
        # Compose the existing two-install fixture without inheriting its unit tests.
        fixture = test_devices.DevicesTests
        stack.callback(fixture.doClassCleanups)
        fixture.setUpClass()
        self.host = fixture()
        stack.callback(self.host.doCleanups)
        self.host.setUp()
        if paired:
            self.host.pair()
        self.origin = Git(self.host.origin)
        stack.enter_context(patch("swall.updates.check"))
        stack.enter_context(patch.object(desktop, "launch", return_value=True))
        # No ten seconds to take a read receipt back: it goes out with the next sync.
        stack.enter_context(patch.object(outbox, "UNDO_SECONDS", 0))
        stack.enter_context(patch.object(webui.Api, "_available_targets", return_value=["codex"]))
        stack.enter_context(patch.object(handoff, "available_targets", return_value=["codex"]))
        self.launch = stack.enter_context(patch.object(handoff, "open_handoff", return_value={"outcome": "folder"}))
        self.errors = []
        self.a = self.session(self.host.a._store)
        self.b = self.session(self.host.b._store)
        SHOTS.mkdir(parents=True, exist_ok=True)

    def session(self, store):
        root = store.data.parent
        assets = shutil.copytree(ROOT / "swall/web/v2", root / "swall/web/v2")
        config = dict(self.host.config, repos=[], ai_backend="none", analysis_timeout_sec=10,
                      max_analyses_per_scan=0, max_change_analyses_per_scan=0)
        path = root / "config.json"
        write_json(path, config)
        i18n.save(store.data, "zh")
        backends.save_selection(config, store.data, "none")
        api = webui.Api(config, store, client=True, config_path=path)
        context = self.browser.new_context(locale="zh-CN", viewport={"width": 370, "height": 850})
        context.route("https://**", lambda route: route.abort())
        context.route("http://**", lambda route: route.abort())
        context.set_default_timeout(30000)
        context.on("page", lambda page: page.on("pageerror", lambda e: self.errors.append(str(e))))

        # Same pywebview adapter as first_chat_check. Only scheduling is manual.
        methods = {}
        allowed = {
            "client_handshake", "client_preferences", "get_settings", "get_state",
            "client_groups", "client_pending_invites", "client_notices", "client_notice_history",
            "client_update_status", "client_scan_now", "client_chat_target", "client_chat_focus",
            "drawer_data", "chat_data", "open_device_chat",
        }

        def expose(*functions):
            for fn in functions:
                if fn.__name__ in allowed or fn.__name__.startswith(("client_devices_", "client_remote_")):
                    methods[fn.__name__] = fn

        def dispatch(name, *args):
            if name == "client_scan_now":
                return {"ok": True}
            try:
                result = methods[name](*args)
                if isinstance(result, dict) and result.get("ok") is False:
                    self.errors.append((name, result.get("error")))
                return result
            except Exception as error:
                self.errors.append((name, str(error)))
                raise

        webui._expose(SimpleNamespace(expose=expose), api)
        context.expose_function("requestOffline", dispatch)
        context.add_init_script(
            "window.pywebview={api:Object.fromEntries(" + json.dumps(list(methods))
            + ".map(name=>[name, (...args)=>requestOffline(name,...args)]))};"
        )
        side = SimpleNamespace(api=api, store=store, assets=assets, context=context, chat=None)
        side.drawer = self.page(side, "drawer")
        # Empty group lists initially open the unrelated group onboarding sheet.
        if side.drawer.locator("#add-group-sheet.is-open").count():
            side.drawer.locator("#add-group-close-btn").click()
            expect(side.drawer.locator("#add-group-sheet")).to_be_hidden()
        return side

    def page(self, side, name):
        page = side.context.new_page()
        if name == "chat":
            page.set_viewport_size({"width": 1100, "height": 800})
        page.goto((side.assets / (name + ".html")).as_uri() + "?lang=zh&theme=light")
        page.evaluate("() => window.DotBridgeV2.ready")
        self.assertEqual(self.errors, [])
        return page

    def shot(self, page, name):
        self.assertEqual(self.errors, [])
        page.screenshot(path=str(SHOTS / (name + ".png")), animations="disabled")

    def status(self, side, expected="active"):
        state = side.api.client_devices_status()
        self.assertEqual(state["status"], expected, state)
        return state

    def sync(self, side, expected="active"):
        blocked = Mock(side_effect=AssertionError("Manual review only"))
        run = health.begin(side.store.data, arm=Mock(), disarm=Mock(), signals=False)
        failures = None
        try:
            failures = scan.scan(side.api._config, side.store, config_path=side.api._config_path,
                                 launch=Mock(), analyzer=blocked, change_analyzer=blocked,
                                 status_analyzer=blocked)
        finally:
            health.finish(run, code=0 if failures == [] else 1, fallback=True)
        blocked.assert_not_called()
        self.assertEqual(failures, ["设备同步失败，请检查设备状态"] if expected == "alarm" else [])
        state = self.status(side, expected)
        side.api._refresh(kinds=["devices"], groups=[])
        for page in (side.drawer, side.chat):
            if page:
                page.evaluate("() => window.DotBridgeV2.refresh()")
        return state

    def fast_sync(self, side, *, outgoing=False):
        if outgoing:
            self.assertTrue(side.api._device_wake.is_set())
            side.api._device_wake.clear()
            self.assertTrue(devices.drain(side.api._config, side.store))
        else:
            self.assertTrue(devices.poll(side.api._config, side.store, side.store.read()["devices"]))
        side.api._refresh(kinds=["devices"], groups=[])
        event = dict(kinds=["devices"], groups=[], version=side.api._refresh_version)
        for page in (side.drawer, side.chat):
            if page:
                page.evaluate("e => window.DotBridgeV2.refresh(e)", event)
        return self.status(side)

    def confirm(self, page, label):
        button = page.locator(".device-modal-confirm")
        expect(button).to_have_text(label, timeout=30000)
        button.click()

    def enable(self):
        page = self.a.drawer
        self.status(self.a, "disabled")
        expect(page.locator(".devices-head-title")).to_have_text("远程会话")
        expect(page.locator(".devices-disabled-row")).to_contain_text("在自己的电脑之间互传消息")
        self.shot(page, "01-disabled")
        page.locator(".devices-enable-btn").click()
        page.locator(".device-modal input").first.fill(DESK)
        self.confirm(page, "下一步")
        preview = page.locator(".device-modal-body")
        for text in (test_devices.KEY, DESK, "私有仓库", device_repo.MARK, device_repo.LOG):
            expect(preview).to_contain_text(text)
        self.assertFalse(self.host.exists)
        self.shot(page, "02-enable-preview")
        self.confirm(page, "确认开启")
        expect(page.locator(".device-list .device-row-name")).to_have_text([OWN], timeout=30000)
        expect(page.locator(".device-row-name")).to_have_attribute("title", f"{OWN} ({DESK})")
        self.assertEqual(self.a.api.client_groups(), [])
        self.shot(page, "03-desk-only")
        return self.status(self.a)["me"]

    def join(self, shot, *, first=False):
        page = self.b.drawer
        if first:
            with patch.object(devices, "discover", side_effect=OSError("offline")):
                page.locator(".devices-enable-btn").click()
                again = page.locator(".device-modal-confirm")
                expect(again).to_have_text("重试", timeout=30000)
                expect(page.locator(".device-modal-body [role=alert]")).not_to_be_empty()
                expect(page.locator(".device-modal input")).to_have_count(0)   # not "make a repository"
                self.assertEqual(self.errors, [("client_devices_discover", "offline")])
                self.errors.clear()
                self.shot(page, "04-discovery-failed")
            again.click()
            expect(page.locator(".device-modal-body")).to_contain_text(
                "你已有 1 台设备（书房台式）", timeout=30000)
        else:
            page.get_by_text("重新连接", exact=True).click()
            expect(page.locator(".device-modal input")).to_have_value(LAPTOP)
        page.locator(".device-modal input").fill(LAPTOP)
        if first:
            expect(page.locator(".device-modal .device-link-btn")).to_have_count(1)   # start over; no second repository
            self.shot(page, "04-discovery")
        self.confirm(page, "连接这台电脑" if first else "下一步")
        expect(page.locator(".device-kv-grid")).to_contain_text(test_devices.KEY, timeout=30000)
        expect(page.locator(".device-kv-grid")).to_contain_text(LAPTOP)
        self.confirm(page, "发送连接请求")
        code = page.locator(".device-code-large").inner_text()
        self.assertRegex(code, r"^[0-9A-HJKMNP-TV-Z]{4} [0-9A-HJKMNP-TV-Z]{4}$")
        expect(page.locator(".device-modal-title")).to_have_text("连接请求已发送")
        expect(page.locator(".device-modal-body")).to_contain_text("请到已连好的电脑上，在「远程会话」里输入这个配对码")
        expect(page.get_by_text("复制配对码", exact=True)).to_have_count(0)
        expect(page.locator(".device-banner-code")).to_have_text(code)
        self.assertEqual(self.status(self.b, "waiting")["code"], code)
        self.shot(page, shot)
        return code

    def refused_code(self):
        self.assertEqual(self.errors, [("client_devices_preview", protocol.WRONG_CODE)])
        self.errors.clear()

    def approve(self, code, shot):
        page = self.a.drawer
        page.locator(".devices-menu-btn").click()
        page.get_by_role("menuitem", name="添加设备").click()
        expect(page.locator(".device-modal")).to_be_visible()
        self.fast_sync(self.a)
        expect(page.locator(".device-modal")).to_have_count(0)
        card = page.locator(".device-request-card")
        expect(card).to_contain_text(LAPTOP)
        expect(card).to_contain_text("输入那台电脑上显示的配对码，再点「允许」")
        field, allow = card.locator("input"), card.locator(".device-btn-approve")
        self.assertNotIn(code, page.locator("body").inner_text())   # it is to be read off the other computer
        expect(field).to_have_value("")
        expect(allow).to_be_disabled()
        wrong = code[:-1] + ("0" if code[-1] != "0" else "2")
        field.press_sequentially(wrong.replace(" ", "").lower())
        expect(field).to_have_value(wrong)
        expect(card.locator(".is-error")).to_have_text("配对码不对，请照那台电脑上显示的再输一次", timeout=30000)
        expect(allow).to_be_disabled()
        self.refused_code()
        self.shot(page, shot + "-wrong")
        field.press("Backspace")
        expect(card.locator(".is-error")).to_have_count(0)
        field.press_sequentially(code[-1].lower())
        expect(field).to_have_value(code)
        expect(allow).to_be_enabled(timeout=30000)
        self.shot(page, shot)
        allow.click()
        expect(card).to_have_count(0, timeout=30000)
        expect(page.locator(".device-modal")).to_have_count(0)
        expect(page.locator(".device-list .device-row-name")).to_have_text([OWN, LAPTOP])
        state = self.fast_sync(self.b)
        expect(self.b.drawer.locator(".device-modal")).to_have_count(0)
        expect(self.b.drawer.locator(".device-nav-item.is-local .device-row-name")).to_have_attribute(
            "title", f"{OWN} ({LAPTOP})")
        expect(self.b.drawer.locator(".device-banner-code")).to_have_count(0)
        return state["me"]

    def open_chat(self, side, peer, name):
        side.drawer.locator(f'button[data-device-id="{peer}"]').click()
        side.drawer.wait_for_function(
            "async id => (await window.pywebview.api.client_chat_target()).device === id", arg=peer)
        if side.chat:
            side.chat.close()
        side.chat = self.page(side, "chat")
        expect(side.chat.locator("#device-to-chip")).to_contain_text(name)
        expect(side.chat.locator("#composer-input")).to_be_enabled()

    def send(self, sender, recipient, text, shot):
        page = sender.chat
        field = page.locator("#composer-input")
        field.fill(text)
        page.locator("#composer-send").click()
        expect(field).to_have_value("")
        expect(page.locator("#send-confirm")).to_be_hidden()
        expect(page.get_by_text("仅设备仓库成员可见")).to_have_count(0)
        sent = page.locator(".device-msg-card.is-mine").filter(has_text=text)
        expect(sent.locator(".device-delivery-pill")).to_have_text("发送中")
        self.assertEqual(len(sender.store.read()["outbox"]), 1)
        self.shot(page, shot)
        self.fast_sync(sender, outgoing=True)
        self.assertFalse(sender.store.read()["outbox"])
        expect(sent.locator(".device-delivery-pill")).to_have_text("已发送 · 未读")
        self.fast_sync(recipient)
        card = recipient.chat.locator(".device-msg-card:not(.is-mine)").filter(has_text=text)
        expect(card.locator(".device-msg-body")).to_have_text(text)
        expect(card.locator(".device-manual-badge")).to_have_text("待人工审核")
        expect(card.locator(".device-manual-notice")).to_contain_text("未经 AI 分析")
        return card

    def exchange(self):
        message = self.send(self.a, self.b, TEXT, "08-text-queued")
        self.shot(self.b.chat, "09-manual-review")
        message.get_by_text("标为已读", exact=True).click()
        expect(message.locator(".device-delivery-pill")).to_have_text("已读 · 同步中", timeout=30000)
        self.sync(self.b)
        self.assertTrue(self.origin.objects("main", device_repo.RECEIPTS))
        self.sync(self.a)
        expect(self.a.chat.locator(".device-delivery-pill")).to_have_text("已读")
        self.shot(self.a.chat, "10-read-receipt")

        task = self.send(self.b, self.a, TASK, "11-task-queued")
        self.launch.assert_not_called()
        self.shot(self.a.chat, "12-task-card")
        task.get_by_text("转到 AI…", exact=True).click()
        modal = self.a.chat.locator(".device-modal")
        expect(modal.locator(".device-handoff-select")).to_have_value("codex", timeout=30000)
        expect(modal.locator(".device-handoff-caution")).to_contain_text("未经 AI 分析")
        raw = modal.locator(".device-raw-pre")
        expect(raw).to_contain_text(LAPTOP)
        expect(raw).to_contain_text(DESK)
        expect(raw).to_contain_text(TASK)
        expect(raw).not_to_contain_text(TEXT)
        self.assertNotRegex(raw.text_content(), r"[0-9a-fA-F]{32}|mention:|## 已读确认")
        # An AI needs a working folder first; with none chosen for device messages only the file can go.
        expect(modal.locator(".handoff-folder-row")).to_contain_text("还没有为设备消息选文件夹")
        expect(modal.get_by_text("已核对，确认转交", exact=True)).to_be_disabled()
        modal.locator(".device-handoff-select").select_option("file")
        expect(modal.get_by_text("已核对，确认转交", exact=True)).to_be_enabled()
        self.shot(self.a.chat, "13-handoff-review")
        modal.get_by_text("取消", exact=True).click()
        expect(modal).to_have_count(0)
        self.launch.assert_not_called()

    def assert_paused(self, side, peer):
        expect(side.chat.locator("#device-composer-locked")).to_be_visible()
        expect(side.chat.locator("#composer-input")).to_be_disabled()
        expect(side.chat.locator("#composer-send")).to_be_disabled()
        self.assertFalse(side.api.client_devices_preview("send", {"to": peer, "body": TEXT})["ok"])
        self.assertFalse(side.store.read()["outbox"])

    def attack_remote(self, desk, laptop):
        # The editor clone writes directly to the bare origin, bypassing both clients.
        # Claim A's ID and next sequence but sign with a key outside the roster.
        self.assertFalse(self.status(self.b)["notices"])
        seed, public = protocol.ed25519.ed25519_keygen()
        forged = protocol.sign(seed, "letter", {
            "from": desk, "to": laptop, "seq": 2, "at": protocol.now(),
            "body": "伪造的消息", "task": False, "directory": "",
        })
        protocol.verify(public.hex(), "letter", forged)
        self.host.edit(device_repo.LETTERS + "/" + device_mail.filename(forged), protocol.canonical(forged))
        self.sync(self.b)
        expect(self.b.drawer.locator(".device-notice-item")).to_have_text(device_mail.BAD)
        expect(self.b.chat.locator(".device-msg-body")).to_have_count(2)
        expect(self.b.chat.locator(".device-msg-body").filter(has_text=forged["body"])).to_have_count(0)
        messages = self.b.api.client_devices_messages(desk)["messages"]
        self.assertCountEqual([m["body"] for m in messages], [TEXT, TASK])
        self.shot(self.b.drawer, "14-dropped-forgery")

        log = self.origin.blob("main", device_repo.LOG)
        lines = log.splitlines()
        lines[-1] = protocol.canonical(dict(protocol.parse(lines[-1]), name="被更改的名称"))
        self.host.edit(device_repo.LOG, b"\n".join(lines) + b"\n")
        tail = protocol.fold(log).tail
        for side, peer, shot in ((self.a, laptop, "15-desk-alarm"), (self.b, desk, "16-laptop-alarm")):
            state = self.sync(side, "alarm")
            self.assertEqual(state["tail"], tail)
            expect(side.drawer.locator(".device-list .device-row-name")).to_have_text([OWN, LAPTOP] if side is self.a else [DESK, OWN])
            expect(side.drawer.locator(".device-banner--danger")).to_contain_text(protocol.ALARM)
            self.assert_paused(side, peer)
            self.shot(side.drawer, shot)
        self.host.edit(device_repo.LOG, log)
        for side in (self.a, self.b):
            self.assertEqual(self.sync(side)["tail"], tail)
            expect(side.chat.locator("#composer-input")).to_be_enabled()

    def remove_laptop(self, side):
        page = side.drawer
        page.locator(".devices-menu-btn").click()
        page.get_by_role("menuitem", name="管理设备").click()
        row = page.locator(".device-manage-row").filter(has_text=LAPTOP)
        row.get_by_text("移除", exact=True).click()
        expect(page.locator(".device-modal-title")).to_have_text(f"移除「{LAPTOP}」？", timeout=30000)
        expect(page.locator(".device-kv-grid")).to_contain_text(LAPTOP)
        self.confirm(page, "确认移除")
        expect(page.locator(".device-list .device-row-name")).to_have_text([OWN if side is self.a else DESK], timeout=30000)

    def substitute_request(self):
        # B needs a real pending request, so exercise substitution during re-enrolment.
        code = self.join("19-original-code")
        pending = self.status(self.b, "waiting")
        path = device_repo.REQUESTS + "/" + pending["me"] + ".json"
        original = protocol.parse(self.origin.blob("main", path))
        del original["sig"]
        # Signed by itself, as one that wants to be let in instead would do it.
        seed, key = protocol.ed25519.ed25519_keygen()
        self.host.edit(path, protocol.canonical(protocol.sign(seed, "request", dict(original, public=key.hex()))))
        self.sync(self.a)
        page = self.a.drawer
        card = page.locator(".device-request-card")
        expect(card).to_contain_text(LAPTOP)
        expect(self.b.drawer.locator(".device-banner-code")).to_have_text(code)
        card.locator("input").fill(code)   # the right one, for a request that is not from where it is shown
        expect(card.locator(".is-error")).to_have_text("配对码不对，请照那台电脑上显示的再输一次", timeout=30000)
        expect(card.locator(".device-btn-approve")).to_be_disabled()
        self.refused_code()
        self.shot(page, "20-substituted-request")
        card.get_by_text("拒绝", exact=True).click()
        self.confirm(page, "确认拒绝")
        expect(card).to_have_count(0, timeout=30000)
        self.assertEqual(self.status(self.a)["tail"], pending["tail"])
        self.sync(self.b, "rejected")
        expect(self.b.drawer.locator(".device-modal")).to_have_count(0)
        expect(self.b.drawer.locator(".device-banner--warn")).to_contain_text("拒绝")

    def reset_roster(self, laptop):
        # The drawer offers reset on the join screen. B first removes itself.
        self.remove_laptop(self.b)
        page = self.b.drawer
        page.locator(".device-link-btn").click()
        page.locator(".device-modal input").fill(LAPTOP)
        self.confirm(page, "下一步")
        expect(page.locator(".device-modal [role=alert]")).to_contain_text("所有旧设备都会失效", timeout=30000)
        expect(page.locator(".device-modal [role=alert]")).to_contain_text("以前的消息和远程群组不再显示")
        expect(page.locator(".device-steps-list")).to_contain_text(DESK)
        self.shot(page, "25-reset-preview")
        self.confirm(page, "确认重置")
        expect(page.locator(".device-list .device-row-name")).to_have_text([OWN], timeout=30000)
        new_id = self.status(self.b)["me"]
        self.assertNotEqual(new_id, laptop)
        self.sync(self.a, "reset")
        warning = self.a.drawer.locator(".device-banner--danger")
        expect(warning).to_contain_text("设备名单已被『笔记本』重置")
        expect(warning).to_contain_text("检查 GitHub 账号安全")
        expect(warning.get_by_role("button", name="重新连接")).to_be_enabled()
        expect(self.a.drawer.locator("button.device-nav-item")).to_be_disabled()
        self.assert_paused(self.a, new_id)
        self.shot(self.a.drawer, "26-reset-warning")
        self.shot(self.a.chat, "27-reset-locked")

    def test_background_pairing_and_chat_without_a_full_scan(self):
        self.start_installs()
        desk = self.enable()
        scripts = SimpleQueue()
        stop = Event()

        def window(page):
            # Marshal the actual native refresh events onto Playwright's thread.
            ready = Event()
            ready.set()
            return SimpleNamespace(events=SimpleNamespace(loaded=ready),
                                   run_js=lambda script: scripts.put((page, script)))

        def pump(until):
            deadline = monotonic() + 120
            while not until():
                try:
                    page, script = scripts.get(timeout=max(0, deadline - monotonic()))
                except Empty:
                    self.fail("No refresh from the device worker before the deadline")
                page.evaluate(script)

        threads = []
        try:
            for side in (self.a, self.b):
                side.api._window = window(side.drawer)
                thread = Thread(target=webui._watch_devices, args=(side.api, stop), daemon=True)
                thread.start()
                threads.append(thread)
            self.a.drawer.locator(".devices-collapse-btn").click()
            expect(self.a.drawer.locator(".devices-collapse-btn")).to_have_attribute("aria-expanded", "false")
            code = self.join("28-auto-waiting", first=True)
            request = self.a.drawer.locator(".device-request-card")
            pump(request.is_visible)
            request.locator("input").press_sequentially(code)
            expect(request.locator(".device-btn-approve")).to_be_enabled(timeout=30000)
            request.locator(".device-btn-approve").click()
            expect(request).to_have_count(0, timeout=30000)
            pump(lambda: self.b.drawer.locator(".device-modal").count() == 0)
            laptop = self.status(self.b)["me"]
            for side, peer, name in ((self.a, laptop, LAPTOP), (self.b, desk, DESK)):
                self.open_chat(side, peer, name)
                side.api._chat_window = window(side.chat)
            for side, text in ((self.a, TEXT), (self.b, TASK)):
                field = side.chat.locator("#composer-input")
                field.fill(text)
                field.press("Control+Enter")
                expect(field).to_have_value("")
                expect(side.chat.locator("#send-confirm")).to_be_hidden()
            for side in (self.a, self.b):
                cards = side.chat.locator(".device-msg-card")
                sent = side.chat.locator(".is-mine .device-delivery-pill")
                pump(lambda: cards.count() == 2 and sent.all_text_contents() == ["已发送 · 未读"])
                self.assertCountEqual(cards.locator(".device-msg-body").all_text_contents(), [TEXT, TASK])
                self.assertFalse(side.store.read()["outbox"])
                self.assertFalse((side.store.data / health.HEALTH).exists())
            self.assertEqual(self.errors, [])
        finally:
            stop.set()
            for side in (self.a, self.b):
                side.api._device_wake.set()
            for thread in threads:
                thread.join(timeout=20)
                self.assertFalse(thread.is_alive())

    def test_remote_group(self):
        self.start_installs(paired=True)
        folders = [self.host.folder / name for name in ("desk-project", "laptop-project")]
        for folder in folders:
            folder.mkdir()
        launched = self.stack.enter_context(patch.object(handoff, "_launch_cli"))
        self.stack.enter_context(patch.object(handoff, "available_targets", return_value=["claude-cli"]))
        self.stack.enter_context(patch.object(handoff.backends, "command_prefix", return_value=["claude"]))
        self.launch.return_value = {"outcome": "started"}
        group = "片头剪辑"

        # The first computer makes the group: what joining means is said before it is confirmed.
        page = self.a.drawer
        page.locator(".remote-new-btn").click()
        expect(page.locator(".device-modal-body")).to_contain_text("直接交给这台电脑的 AI 去做，不再询问")
        page.locator("#remote-name").fill(group)
        self.confirm(page, "新建")
        expect(page.locator(".device-dialog-error")).to_have_text("请选择项目文件夹")
        page.locator("#remote-folder").fill(str(folders[0]))
        expect(page.locator(".device-dialog-error")).to_be_hidden()
        expect(page.locator(".device-modal-body")).to_contain_text("命令、文件路径和要写的内容会显示在你的每台电脑上")
        expect(page.locator("#remote-limits")).to_have_count(0)
        self.shot(page, "r01-new")
        self.confirm(page, "新建")
        expect(page.locator(".device-modal-title")).to_have_text("先在这台电脑上打开一次")
        self.shot(page, "r02-open-once")
        page.get_by_text("以后再说", exact=True).click()
        launched.assert_not_called()
        row = page.locator(".remote-nav-item")
        expect(row.locator(".device-row-name")).to_have_text(group)
        self.fast_sync(self.a, outgoing=True)

        # The other one sees it and joins with a folder of its own.
        self.fast_sync(self.b)
        other = self.b.drawer
        joined = other.locator(".remote-nav-item")
        expect(joined).to_contain_text("这台电脑还没加入")
        self.shot(other, "r03-not-joined")
        joined.click()
        expect(other.locator(".device-modal-title")).to_have_text(f"加入「{group}」")
        other.locator("#remote-folder").fill(str(folders[1]))
        other.locator("#remote-permissions").select_option("bypassPermissions")
        self.shot(other, "r04-join")
        self.confirm(other, "加入")
        self.confirm(other, "现在打开")
        expect(other.locator(".device-modal")).to_have_count(0)
        (argv, folder, _), = [call.args for call in launched.call_args_list]
        self.assertEqual((argv, Path(folder)), (["claude", "--permission-mode", "bypassPermissions"], folders[1]))
        self.fast_sync(self.b, outgoing=True)
        self.fast_sync(self.a)

        # A message, and what became of it.
        row.click()
        page.wait_for_function("async () => ((await pywebview.api.client_chat_target()).device || '').startsWith('remote:')")
        self.a.chat = chat = self.page(self.a, "chat")
        expect(chat.locator("#chat-title")).to_have_text(group)
        expect(chat.locator("#device-chat-sub")).to_have_text("远程群组 · Desk、Notebook")
        expect(chat.locator(".remote-aim")).to_have_text("@Notebook✕")
        for hidden in ("#device-sidebar", "#device-attach-btn", "#device-to-chip", "#device-project-picker", "#switch-group"):
            expect(chat.locator(hidden)).to_be_hidden()
        self.shot(chat, "r05-empty")
        field = chat.locator("#composer-input")
        field.fill(TASK)
        chat.locator("#composer-send").click()
        expect(field).to_have_value("")
        card = chat.locator(".device-msg-card")
        expect(card.locator(".device-delivery-pill")).to_have_text("发送中")
        self.fast_sync(self.a, outgoing=True)
        expect(card.locator(".device-delivery-pill")).to_have_text("已发出，等那台电脑收到")
        self.fast_sync(self.b)
        self.assertTrue(remote_groups.run_due(self.b.api._config, self.b.store))
        self.assertEqual(Path(self.launch.call_args.kwargs["workspace"]), folders[1])
        self.assertTrue(devices.drain(self.b.api._config, self.b.store))
        self.fast_sync(self.a)
        expect(card.locator(".device-delivery-pill")).to_have_text("AI 已开始做")

        # The answer: shown under the question, and nothing starts here because of it.
        sent, = [m for m in self.b.api.client_remote_messages(self.b.api.client_remote_status()["groups"][0]["id"])["messages"]]
        chat.close()
        self.a.chat = None
        self.launch.reset_mock()
        remote_groups.answer(self.b.api._config, self.b.store, sent["id"], "三个步骤：\n1. 选素材\n2. 粗剪\n3. 配乐")
        self.assertTrue(devices.drain(self.b.api._config, self.b.store))
        self.fast_sync(self.a)
        expect(row.locator(".device-unread-pill")).to_have_text("1")
        self.assertFalse(remote_groups.run_due(self.a.api._config, self.a.store))
        self.launch.assert_not_called()
        self.shot(page, "r06-answer-unread")
        self.a.chat = chat = self.page(self.a, "chat")
        answer = chat.locator(".device-msg-card").last
        expect(answer).to_contain_text("2. 粗剪")
        expect(answer.locator(".remote-asked")).to_have_text("回复：" + TASK)
        expect(answer.locator(".device-delivery-pill")).to_have_text("结果")
        self.shot(chat, "r07-answer")
        page.evaluate("() => window.DotBridgeV2.refresh()")
        expect(row.locator(".device-unread-pill")).to_have_count(0)

        # The card changes between a computer and the group, and keeps what was being written in each.
        gid = self.a.api.client_remote_status()["groups"][0]["id"]
        peer = next(d["id"] for d in self.status(self.a)["devices"] if not d["local"])
        field = chat.locator("#composer-input")
        field.fill("写给群组")
        self.assertTrue(chat.evaluate("t => DotBridgeV2.prepare(t)", {"device": peer}))
        expect(field).to_have_value("")
        expect(chat.locator("#remote-to")).to_be_hidden()
        expect(chat.locator("#device-sidebar")).to_be_visible()
        field.fill("写给电脑")
        self.assertTrue(chat.evaluate("t => DotBridgeV2.prepare(t)", {"device": "remote:" + gid}))
        expect(field).to_have_value("写给群组")
        self.assertTrue(chat.evaluate("t => DotBridgeV2.prepare(t)", {"device": peer}))
        expect(field).to_have_value("写给电脑")
        self.assertTrue(chat.evaluate("t => DotBridgeV2.prepare(t)", {"device": "remote:" + gid}))

        # Paused there: said here, and everything can be stopped there at once.
        other.locator(".devices-menu-btn").click()
        other.get_by_role("menuitem", name="暂停所有远程执行").click()
        expect(other.locator(".remote-paused")).to_contain_text("远程执行已全部暂停")
        self.shot(other, "r08-all-paused")
        other.locator(".remote-paused button").click()
        expect(other.locator(".remote-paused")).to_have_count(0)
        joined.click()
        other.wait_for_function("async () => ((await pywebview.api.client_chat_target()).device || '').startsWith('remote:')")
        self.b.chat = there = self.page(self.b, "chat")
        there.locator("#remote-settings-btn").click()
        expect(there.locator("#remote-folder")).to_have_value(str(folders[1]))
        expect(there.locator("#remote-permissions")).to_have_value("bypassPermissions")
        expect(there.locator("#remote-session option")).to_have_text(["最近在用的会话，没有就开新的"])
        self.shot(there, "r09-settings")
        # Two sessions open there: the one chosen gets the next message, and no new one starts.
        store = self.b.store
        self.launch.reset_mock()
        self.stack.enter_context(patch.object(session_inbox, "bell_made", return_value=None))
        for name, pid in (("整理素材", os.getppid()), ("剪片头", os.getpid())):
            session_inbox.register(store.data, folders[1], name, title=name, pid=pid, can_wake=True)
        there.get_by_text("取消", exact=True).click()
        there.locator("#remote-settings-btn").click()
        expect(there.locator("#remote-session option")).to_have_count(3)
        there.locator("#remote-session").select_option("整理素材")
        self.shot(there, "r09-sessions")
        self.confirm(there, "保存")
        expect(there.locator(".device-modal-title")).to_have_text("先在这台电脑上打开一次")
        there.get_by_text("以后再说", exact=True).click()
        self.fast_sync(self.b, outgoing=True)
        field.fill("把片头再缩短一秒")
        chat.locator("#composer-send").click()
        self.fast_sync(self.a, outgoing=True)
        self.fast_sync(self.b)
        remote_groups.run_due(self.b.api._config, store)
        self.assertEqual(session_inbox.claim(store.data, folders[1], "剪片头"), [])
        given, = session_inbox.wake(store.data, folders[1], "整理素材")
        self.assertIn("远程群组", given)
        remote_groups.run_due(self.b.api._config, store, now=time.time() + remote_groups.BUSY + 5)
        self.assertTrue(devices.drain(self.b.api._config, store))
        self.fast_sync(self.a)
        pill = chat.locator(".device-msg-card").last.locator(".device-delivery-pill")
        expect(chat.locator(".remote-wait-text")).to_have_text("会话在忙，会一直等它")
        expect(pill).to_have_count(0)
        expect(chat.locator(".remote-wait button")).to_have_text(["另开一个会话", "改给别处…", "撤回"])
        self.shot(chat, "r09-busy")
        # The keys choose nobody in that menu before the user has gone to one: it would be given away at once.
        menu, move = chat.locator("#remote-menu"), chat.get_by_text("改给别处…", exact=True)
        for key in ("Tab", "Enter"):
            move.click()
            expect(menu.locator(".remote-place")).to_have_text(["Desk这台"])
            expect(menu.locator(".is-focused")).to_have_count(0)
            chat.keyboard.press(key)
            chat.keyboard.press("Escape")
            expect(menu).to_be_hidden()
        self.assertFalse(self.a.store.read()["outbox"])
        self.assertEqual(len(session_inbox.claim(store.data, folders[1], "整理素材")), 1)
        remote_groups.run_due(self.b.api._config, store)
        self.assertTrue(devices.drain(self.b.api._config, store))
        self.fast_sync(self.a)
        expect(pill).to_have_text("已交给正在用的会话")
        self.launch.assert_not_called()
        there.locator("#remote-settings-btn").click()
        there.get_by_text("暂停接收", exact=True).click()
        expect(there.locator(".device-modal")).to_have_count(0)
        self.fast_sync(self.b, outgoing=True)
        self.fast_sync(self.a)
        field.fill("晚点再做")
        chat.locator("#composer-send").click()
        self.fast_sync(self.a, outgoing=True)
        expect(chat.locator(".device-msg-card").last.locator(".device-delivery-pill")).to_have_text(
            "那台电脑已暂停接收，恢复后再做")
        self.shot(chat, "r10-paused-there")
        # Given to another computer: this one begins only once that one has let go of it.
        chat.evaluate("() => { const now = Date.now; Date.now = () => now() + 61000; DotBridgeV2.refresh(); }")
        expect(chat.locator(".remote-wait button")).to_have_text(["改给别处…", "撤回"])
        move.click()
        menu.get_by_text("Desk", exact=True).click()
        moved = chat.locator(".device-msg-card").last.locator(".device-delivery-pill")
        moving = chat.locator(".device-msg-card").last.locator(".remote-wait")
        expect(moving.locator(".remote-wait-text")).to_have_text("等那台电脑确认还没开始，就改给「Desk」")
        expect(moving.locator("button")).to_have_text(["撤回"])   # that computer may never come on again
        self.shot(chat, "r10-moving")
        self.assertFalse(remote_groups.run_due(self.a.api._config, self.a.store))
        self.fast_sync(self.a, outgoing=True)
        self.fast_sync(self.b)
        self.assertTrue(remote_groups.run_due(self.b.api._config, store))
        self.assertTrue(devices.drain(self.b.api._config, store))
        self.launch.assert_not_called()
        self.fast_sync(self.a)
        expect(moved).to_have_text(["已改给「Desk」"])
        expect(chat.locator(".device-msg-card").last.locator(".remote-wait-text")).to_have_text("Desk、已收到，还没开始")
        self.assertTrue(remote_groups.run_due(self.a.api._config, self.a.store))
        self.assertEqual(Path(self.launch.call_args.kwargs["workspace"]), folders[0])
        self.launch.assert_called_once()
        self.shot(chat, "r10-moved")
        self.assertTrue(devices.drain(self.a.api._config, self.a.store))
        field.fill("那就周一再做")
        chat.locator("#composer-send").click()
        self.fast_sync(self.a, outgoing=True)
        self.fast_sync(self.b)
        chat.evaluate("() => { document.hasFocus = () => false; }")   # the user is in another window

        # And leaving.
        there.locator("#remote-settings-btn").click()
        there.get_by_text("退出群组", exact=True).click()
        self.confirm(there, "退出群组")
        expect(there.locator("#device-composer-locked")).to_have_text("这台电脑还没加入这个群组。")
        self.assertTrue(remote_groups.run_due(self.b.api._config, store))   # it says so of what it had not begun
        self.fast_sync(self.b, outgoing=True)
        self.fast_sync(self.a)
        expect(chat.locator("#device-composer-locked")).to_contain_text("还没有别的电脑加入")
        last = chat.locator(".device-msg-card").last
        expect(last).to_contain_text("@Notebook")
        expect(last.locator(".remote-wait-text")).to_have_text("没开始：那台电脑退出了群组")
        expect(last.locator(".remote-wait button")).to_have_text(["改给别处…", "撤回"])
        self.shot(chat, "r11-alone")
        page.evaluate("() => window.DotBridgeV2.refresh()")
        expect(row.locator(".device-unread-pill")).to_have_text("1")   # it shows, and nobody has seen it
        chat.evaluate("() => { document.hasFocus = () => true; window.dispatchEvent(new Event('focus')); }")
        for _ in range(50):
            if not self.a.api.client_remote_status()["groups"][0]["unread"]:
                break
            chat.wait_for_timeout(100)
        page.evaluate("() => window.DotBridgeV2.refresh()")
        expect(row.locator(".device-unread-pill")).to_have_count(0)

        # What the AI on a computer cannot do in a group is said before it joins.
        for able, said in ((["codex-cli"], "这台电脑上用的是 Codex"), ([], "没有能直接启动的 AI 命令行工具")):
            handoff.available_targets.return_value = able
            other.evaluate("() => window.DotBridgeV2.refresh()")
            joined.click()
            expect(other.locator("#remote-limits")).to_contain_text(said)
            expect(other.locator("#remote-permissions")).to_be_hidden()
            expect(other.locator("#remote-share")).to_be_hidden()
            self.shot(other, "r12-limits-" + str(len(able)))
            other.locator(".device-modal-controls").get_by_text("取消", exact=True).click()
        # With Claude's desktop app its open sessions take part: that is said, and can be turned off.
        for able, said in ((["claude", "codex-cli"], "用 Codex"), (["claude"], "没有开着的会话时开不了新的")):
            handoff.available_targets.return_value = able
            other.evaluate("() => window.DotBridgeV2.refresh()")
            joined.click()
            expect(other.locator("#remote-limits")).to_contain_text("在桌面版里开着的会话能收到消息")
            expect(other.locator("#remote-limits")).to_contain_text(said)
            expect(other.locator("#remote-permissions")).to_be_visible()
            expect(other.locator("#remote-share")).to_be_visible()
            self.shot(other, "r12-desktop-" + str(len(able)))
            other.locator(".device-modal-controls").get_by_text("取消", exact=True).click()

        # The last one to leave is told that the group goes; its open window still says which one it was.
        chat.locator("#remote-settings-btn").click()
        chat.get_by_text("退出群组", exact=True).click()
        expect(chat.locator(".device-dialog-hint")).to_contain_text("别的电脑都已退出，所以这个群组不再显示")
        self.shot(chat, "r13-last")
        self.confirm(chat, "退出群组")
        expect(chat.locator("#device-composer-locked")).to_have_text("这台电脑还没加入这个群组。")
        expect(chat.locator("#chat-title")).to_have_text(group)
        page.evaluate("() => window.DotBridgeV2.refresh()")
        expect(page.locator(".remote-nav-item")).to_have_count(0)
        self.fast_sync(self.a, outgoing=True)
        self.fast_sync(self.b)
        other.evaluate("() => window.DotBridgeV2.refresh()")
        expect(other.locator(".remote-nav-item")).to_have_count(0)

    def test_remote_sessions(self):
        """Two computers' sessions in one group: what they say, what one asks, and whom a message is for."""
        self.start_installs(paired=True)
        self.stack.enter_context(patch.object(handoff, "_launch_cli"))
        self.stack.enter_context(patch.object(handoff, "available_targets", return_value=["claude-cli"]))
        self.stack.enter_context(patch.object(session_inbox, "bell_made", return_value=None))
        folders = [self.host.folder / name for name in ("desk-project", "laptop-project")]
        for folder in folders:
            folder.mkdir()
        made = self.a.api.client_remote_change("create", dict(
            name="花园小站", folder=str(folders[0]), permissions="bypassPermissions", share=True))
        gid = made["group"]
        self.fast_sync(self.a, outgoing=True)
        self.fast_sync(self.b)
        self.assertTrue(self.b.api.client_remote_change("join", dict(
            group=gid, folder=str(folders[1]), permissions="bypassPermissions", session="", share=True))["ok"])
        self.fast_sync(self.b, outgoing=True)
        self.fast_sync(self.a)

        said, used = test_remote_live.said, test_remote_live.used
        logs = {}
        for side, folder, titles in ((self.a, folders[0], ["改首页", "写文档"]), (self.b, folders[1], ["跑测试"])):
            for title, pid in zip(titles, (os.getpid(), os.getppid())):   # one process is one session
                log = logs[title] = folder / (title + ".jsonl")
                log.write_text("", "utf-8")
                session_inbox.register(side.store.data, folder, title, title=title, pid=pid, can_wake=True,
                                       transcript=str(log))

        def wrote(title, *rows):
            with open(logs[title], "a", encoding="utf-8") as handle:
                handle.writelines(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n" for row in rows)

        post, now = test_remote_live.Post(), [time.time()]
        key = self.a.store.read()["devices"]["repo"]["key"]
        lives = [remote_live.Live(side.api._config, side.store, post.wire(key)) for side in (self.a, self.b)]

        def pass_time():
            now[0] += 60
            for live in reversed(lives):
                live.turn(now=now[0])
            for side in (self.a, self.b):
                for page in (side.drawer, side.chat):
                    if page:
                        page.evaluate("() => window.DotBridgeV2.refresh({kinds:['devices'],groups:[]})")

        wrote("改首页", said("user", "把首页改成两栏"), said("assistant", "先看现在的布局，导航栏和正文是写在一起的，我把它们拆开。"),
              said("assistant", "拆好了，正在改手机上的样子。", stop=None))
        wrote("写文档", said("assistant", "安装说明写完了。"))
        wrote("跑测试", said("user", "跑一遍全部测试"))
        pass_time()

        self.a.drawer.locator(".remote-nav-item").click()
        self.a.drawer.wait_for_function(
            "async () => ((await pywebview.api.client_chat_target()).device || '').startsWith('remote:')")
        self.a.chat = chat = self.page(self.a, "chat")
        rows = chat.locator(".remote-session")
        expect(rows).to_have_count(3)
        expect(rows.filter(has_text="跑测试").locator(".remote-session-state")).to_have_text("在忙")
        expect(rows.filter(has_text="写文档").locator(".remote-session-state")).to_have_text("空闲")
        expect(chat.locator("#chat-feed")).to_contain_text("拆好了，正在改手机上的样子。")
        self.shot(chat, "s01-sessions")
        rows.filter(has_text="跑测试").locator(".remote-session-main").click()
        expect(chat.locator(".remote-said")).to_have_count(1)
        expect(chat.locator("#chat-feed")).not_to_contain_text("拆好了")
        rows.filter(has_text="跑测试").locator(".remote-session-main").click()

        # Claude Code asks on the other computer; the answer is given here, and its hook gets it.
        def asks(title, tool, given, count=1):
            event = dict(session_id=title, hook_event_name="PermissionRequest", tool_name=tool, tool_input=given,
                         transcript_path=str(logs[title]), permission_mode="default")
            got = []
            thread = Thread(target=lambda: got.append(session_ask.wait(self.b.store.data, folders[1], event)))
            thread.start()
            self.stack.callback(thread.join, 30)
            limit = monotonic() + 20
            while len(session_ask.waiting(self.b.store.data)) < count and monotonic() < limit:
                time.sleep(0.05)
            wrote(title, used("t1", tool, **given))
            pass_time()
            return thread, got

        def answered(thread, got):
            pass_time()
            pass_time()
            thread.join(20)
            self.assertFalse(thread.is_alive())
            chat.mouse.move(1, 1)   # while the pointer is on it, it stays
            pass_time()
            expect(chat.locator(".remote-ask")).to_have_count(0)
            return got[0]

        waits = asks("跑测试", "Bash", dict(
            command="npm install", description="Install what the tests need", dangerouslyDisableSandbox=True, constructor="x"))
        ask = chat.locator(".remote-ask")
        expect(ask).to_contain_text("「Notebook · 跑测试」想用 Bash，等你点头")
        expect(ask.locator(".remote-ask-text")).to_have_text("npm install")
        expect(ask.locator(".remote-ask-more")).to_have_text(
            "AI 的说明Install what the tests need不用沙箱是constructorx")
        expect(ask).not_to_contain_text("没人回答")   # the user started this turn there: it waits for them
        expect(rows.filter(has_text="跑测试").locator(".remote-session-state")).to_have_text("等你回答")
        expect(self.a.drawer.locator(".remote-nav-item")).to_contain_text("有 1 个问题等你回答")
        self.shot(chat, "s02-asks")
        self.shot(self.a.drawer, "s02-asks-drawer")
        chat.wait_for_timeout(900)   # what has just come up takes no click yet
        ask.get_by_text("允许", exact=True).click()
        expect(ask.locator(".remote-ask-sent")).to_contain_text("已回答")
        self.shot(chat, "s03-answered")
        self.assertEqual(answered(*waits)["behavior"], "allow")

        # In a turn a message to the group started, nobody may be there: it does not wait for ever, and says so.
        session_inbox.write(session_ask._turn(self.b.store.data, "跑测试"), dict(prompts=["p"], away=True, passes=False))
        waits = asks("跑测试", "Bash", dict(command="rm -r build; TOKEN=abcd1234 make"))
        expect(ask.locator(".remote-ask-text")).to_have_text("rm -r build; TOKEN=[…] make")
        expect(ask).to_contain_text("有 1 处像密钥或密码，遮住了，拿不准就到那台电脑上看")
        expect(ask).to_contain_text(re.compile(r"\d\d:\d\d 前没人回答，就先跳过这一步"))
        self.shot(chat, "s03-until")
        ask.locator(".remote-ask-words").fill("先别删，看看里面有什么")
        chat.wait_for_timeout(900)
        ask.get_by_text("拒绝", exact=True).click()
        decision = answered(*waits)
        self.assertEqual(decision["behavior"], "deny")
        self.assertIn("先别删，看看里面有什么", decision["message"])

        question = "搜索框在窄屏上怎么办？"
        waits = asks("跑测试", "AskUserQuestion", dict(questions=[dict(question=question, header="搜索框", multiSelect=False, options=[
            dict(label="折成图标", description="点开才展开"), dict(label="换到第二行", description="标题下面多占一行")])]))
        expect(ask.get_by_text("回答", exact=True)).to_be_disabled()
        ask.get_by_text("换到第二行", exact=True).click()
        self.shot(chat, "s04-choice")
        chat.wait_for_timeout(900)
        ask.get_by_text("回答", exact=True).click()
        self.assertEqual(answered(*waits)["updatedInput"]["answers"], {question: "换到第二行"})

        # Several at once: a new one goes below those there are and moves none; where it is out of sight, that is said.
        # When one goes, a click that was meant for it does not answer the one in its place.
        first = asks("跑测试", "Bash", dict(command="make one"))
        expect(ask).to_have_count(1)
        allow = ask.get_by_text("允许", exact=True)
        place = allow.bounding_box()
        second = asks("跑测试", "Bash", dict(command="make two"), count=2)
        expect(ask.locator(".remote-ask-text")).to_have_text(["make one", "make two"])
        self.assertEqual(allow.first.bounding_box(), place)
        size = chat.viewport_size
        chat.set_viewport_size({"width": size["width"], "height": 520})
        chat.evaluate("() => { const feed = document.getElementById('chat-feed'); feed.scrollTop = feed.scrollHeight; }")
        place = allow.last.bounding_box()
        third = asks("跑测试", "Bash", dict(command="make three"), count=3)
        expect(ask.locator(".remote-ask-text")).to_have_text(["make one", "make two", "make three"])
        self.assertEqual(allow.nth(1).bounding_box(), place)
        below = chat.locator(".remote-below")
        expect(below).to_have_text("下面还有 1 个问题等你回答")
        self.shot(chat, "s04-several")
        below.click()
        expect(allow.last).to_be_in_viewport()
        expect(below).to_be_hidden()
        chat.wait_for_timeout(900)
        allow.last.click()
        for _ in range(3):
            pass_time()
            third[0].join(5)
        self.assertEqual(third[1][0]["behavior"], "allow")
        expect(ask.last).to_contain_text("这个问题不用再回答了")   # the pointer is still on it
        chat.mouse.move(1, 1)
        expect(ask).to_have_count(2)
        chat.set_viewport_size(size)
        chat.wait_for_timeout(900)
        allow.first.click()
        expect(ask.locator(".remote-ask-sent")).to_have_count(1)
        chat.mouse.move(1, 1)
        chat.evaluate("""() => { const feed = document.getElementById("chat-feed"); window.clicked = 0;
            new MutationObserver((_, watch) => { const rows = feed.querySelectorAll(".remote-ask");
              if (rows.length !== 1) return;
              watch.disconnect();
              rows[0].querySelector(".remote-allow").dispatchEvent(new MouseEvent("click", {bubbles: true, detail: 1}));
              window.clicked = 1; }).observe(feed, {childList: true}); }""")
        for _ in range(3):
            pass_time()
            first[0].join(5)
        self.assertEqual(first[1][0]["behavior"], "allow")
        chat.wait_for_function("() => window.clicked === 1")
        chat.wait_for_timeout(900)
        expect(ask.locator(".remote-ask-sent")).to_have_count(0)
        self.assertTrue(second[0].is_alive())
        allow.click()
        self.assertEqual(answered(*second)["behavior"], "allow")

        # The same whatever the height of the window, how many there are, where in the feed the user is and where among
        # them the new one is given: the one under the pointer stays there, its button too.
        chat.evaluate("""() => { const real = DotBridgeData.remoteMessages; window.fake = [];
            window.real = () => { DotBridgeData.remoteMessages = real; };
            DotBridgeData.remoteMessages = gid => real.call(DotBridgeData, gid).then(got => Object.assign(got, {asks:
              window.fake.map(n => ({id: "ask" + n, group: gid, session: "x", tool: "Bash", at: "2099-12-24T14:00:00Z", until: "",
                text: Array(1 + n * 5 % 7).fill("make " + n).join("\\n"), cut: 0, more: [], left: 0, masked: 0, questions: [],
                device: "d", name: "Notebook", title: "T", of: "x", answered: null}))})); }""")

        def fake(*ids):
            chat.evaluate("""ids => { window.fake = ids; return DotBridgeV2.refresh({kinds:['devices'],groups:[]}); }""", list(ids))
            chat.wait_for_function("""ids => ids.every(n => document.querySelector(`[data-key="ask${n}"]`))
                && [...document.querySelectorAll(".remote-ask:not(.is-answered)")].length === ids.length""", arg=list(ids))

        def under(x, y):
            return chat.evaluate("""([x, y]) => { const at = document.elementFromPoint(x, y), ask = at && at.closest(".remote-ask");
                return ask && [ask.dataset.key, at.className, at.disabled, ask.classList.contains("is-answered")]; }""", [x, y])
        tried = told = 0
        for height in (400, 520, 640, 760, 900):
            chat.set_viewport_size({"width": size["width"], "height": height})
            for count in (1, 2, 3, 4):
                for up in (0, 60, 200):
                    there = list(range(1, count + 1))
                    fake()
                    fake(*there)
                    chat.evaluate("""up => { const feed = document.getElementById('chat-feed');
                        feed.scrollTop = feed.scrollHeight - feed.clientHeight - up; }""", up)
                    feed = chat.locator("#chat-feed").bounding_box()
                    for button in chat.locator(".remote-allow").all():
                        box = button.bounding_box()
                        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
                        if not feed["y"] < y < feed["y"] + feed["height"]:
                            continue
                        chat.mouse.move(x, y)
                        before = under(x, y)
                        if before is None or "remote-allow" not in before[1]:
                            continue   # what is told of the ones below lies over it
                        with self.subTest(height=height, count=count, up=up, ask=before[0]):
                            tried += 1
                            for new in ([9, *there], [*there, 9]):
                                fake(*new)
                                self.assertIn(under(x, y), (before, None))
                                self.assertEqual(button.bounding_box(), box)
                                last = chat.locator(".remote-ask").last.bounding_box()
                                hidden = last["y"] + last["height"] / 2 > feed["y"] + feed["height"]
                                told += hidden
                                self.assertEqual(below.is_visible(), hidden)
                                fake(*there)
                            # Answered elsewhere: none takes its place while the pointer is there.
                            gone = int(before[0][3:])
                            fake(*[n for n in there if n != gone])
                            self.assertEqual(under(x, y)[0::2], [before[0], True])
                            chat.mouse.move(1, 1)
                            expect(chat.locator(f'[data-key="ask{gone}"]')).to_have_count(0)
                            fake(*there)
                        break
        self.assertGreater(tried, 40)
        self.assertGreater(told, 20)
        chat.set_viewport_size(size)
        fake()
        chat.evaluate("() => window.real()")

        # Whom a message is for: chosen by @ in the text, on the session itself, or by the button; nobody is a note.
        field = chat.locator("#composer-input")
        aims = chat.locator(".remote-aim")
        expect(aims).to_have_text(["@Notebook✕"])
        # A session and its computer are one place: both would do the same thing twice there.
        rows.filter(has_text="跑测试").locator(".remote-at").click()
        expect(aims).to_have_text(["@Notebook · 跑测试✕"])
        chat.locator(".remote-add").click()
        chat.locator("#remote-menu").get_by_text("Notebook", exact=True).click()
        expect(aims).to_have_text(["@Notebook✕"])
        chat.locator(".remote-add").click()
        aims.click()
        expect(aims).to_have_count(0)
        expect(chat.locator("#remote-to")).to_contain_text("没选谁：当留言")
        field.fill("周五之前不要动登录页。")
        chat.locator("#composer-send").click()
        expect(field).to_have_value("")
        note = chat.locator(".msg-card.is-mine").last
        expect(note).to_contain_text("留言")
        field.press_sequentially("@首页")
        menu = chat.locator("#remote-menu")
        expect(menu.locator(".remote-place")).to_have_count(1)
        self.shot(chat, "s05-at")
        field.press("Enter")
        expect(field).to_have_value("")
        expect(aims).to_have_text(["@Desk · 改首页✕"])
        rows.filter(has_text="跑测试").locator(".remote-at").click()
        expect(aims).to_have_count(2)
        chat.locator(".remote-add").click()
        expect(menu.locator(".remote-place")).to_have_count(5)
        self.shot(chat, "s06-menu")
        chat.keyboard.press("Escape")
        expect(menu).to_be_hidden()
        field.fill("首页改成两栏，另一边跑一遍测试。")
        field.press("Control+Enter")
        expect(field).to_have_value("")
        last = chat.locator(".msg-card.is-mine").last
        expect(last.locator(".remote-target-name")).to_have_text(["@Desk · 改首页", "@Notebook · 跑测试"])
        self.fast_sync(self.a, outgoing=True)
        self.fast_sync(self.b)
        for side in (self.a, self.b):
            remote_groups.run_due(side.api._config, side.store)
        self.assertEqual(len(session_inbox.claim(self.b.store.data, folders[1], "跑测试")), 1)
        self.assertEqual(session_inbox.claim(self.a.store.data, folders[0], "写文档"), [])
        remote_groups.run_due(self.b.api._config, self.b.store)
        self.assertTrue(devices.drain(self.b.api._config, self.b.store))
        self.fast_sync(self.a)
        expect(last.locator(".remote-target").last).to_contain_text("已交给正在用的会话")
        self.shot(chat, "s07-sent")

        # A session opened there that has not been heard of: said on the message, and it is no session in the list.
        peer = next(d["id"] for d in self.status(self.a)["devices"] if not d["local"])
        self.assertTrue(self.a.api.client_remote_change("send", dict(group=gid, to=[peer], body="整理素材"))["ok"])
        self.fast_sync(self.a, outgoing=True)
        self.fast_sync(self.b)
        remote_groups.run_due(self.b.api._config, self.b.store, now=now[0],
                              opener=lambda *_: dict(state="started", heard=False))
        self.assertTrue(devices.drain(self.b.api._config, self.b.store))
        self.fast_sync(self.a)
        pass_time()
        last = chat.locator(".msg-card.is-mine").last
        expect(last.locator(".remote-target")).to_contain_text("AI 已开始做")
        now[0] += remote_groups.SILENT
        pass_time()
        expect(last.locator(".remote-target")).to_contain_text("还没有动静")
        expect(last.locator(".remote-silent")).to_have_text("AI 打开了，还没有动静，可能在等你到那台电脑上点确认")
        expect(rows).to_have_count(3)
        self.shot(chat, "s07-silent")

        # Written by a clock three hours ahead that was then set right: shown in the order they were written in, and
        # what waits can be decided about at once.
        for body, ahead in (("先写的", 3 * 3600), ("后写的", 0)):
            with patch.object(protocol, "now", return_value=remote_groups._iso(time.time() + ahead)):
                self.assertTrue(self.a.api.client_remote_change("send", dict(group=gid, to=[peer], body=body))["ok"])
        self.fast_sync(self.a, outgoing=True)
        chat.evaluate("() => window.DotBridgeV2.refresh({kinds:['devices'],groups:[]})")
        mine = chat.locator(".msg-card.is-mine")
        expect(mine.last).to_contain_text("后写的")
        expect(mine.nth(-2)).to_contain_text("先写的")
        expect(mine.nth(-2).locator(".remote-wait button")).to_have_text(["改给别处…", "撤回"])
        chat.set_viewport_size({"width": 560, "height": 760})
        self.shot(chat, "s08-narrow")
        for target in (peer, "remote:" + gid):   # narrow from the start, whatever was there before
            self.assertTrue(chat.evaluate("t => DotBridgeV2.prepare(t)", {"device": target}))
        expect(chat.locator("#remote-to")).to_be_visible()
        expect(chat.locator("#remote-sidebar")).to_be_hidden()
        self.assertEqual(self.errors, [])

    def test_my_devices(self):
        self.start_installs()
        desk = self.enable()
        laptop = self.approve(self.join("05-waiting", first=True), "06-code-typed")
        self.shot(self.b.drawer, "07-active")
        self.open_chat(self.a, laptop, LAPTOP)
        self.open_chat(self.b, desk, DESK)
        self.exchange()
        self.attack_remote(desk, laptop)

        self.remove_laptop(self.a)
        notice = self.a.drawer.locator(".device-notice-item").filter(has_text=device_mail.BAD)
        notice.get_by_role("button", name="关闭").click()
        expect(notice).to_have_count(0)
        self.sync(self.a)
        expect(notice).to_have_count(0)
        expect(self.a.drawer.locator(".device-list .device-row-name")).to_have_text([OWN])
        self.sync(self.b, "removed")
        expect(self.b.drawer.locator(".device-banner--warn")).to_contain_text("本机已断开连接")
        self.assert_paused(self.b, desk)
        self.shot(self.b.drawer, "17-removed")
        self.shot(self.b.chat, "18-removed-locked")
        self.substitute_request()
        rejoined = self.approve(self.join("21-reconnect"), "22-approve-again")
        self.assertNotEqual(rejoined, laptop)
        self.open_chat(self.a, rejoined, LAPTOP)
        self.send(self.b, self.a, "重新加入后发来的消息", "23-rejoined-queued")
        self.shot(self.a.chat, "24-rejoined-delivery")
        self.reset_roster(rejoined)
        self.launch.assert_not_called()
        self.assertEqual(self.errors, [])
