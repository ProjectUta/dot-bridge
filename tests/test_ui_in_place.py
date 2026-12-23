"""A click or a refresh changes what it is about and nothing else on the sidebar and the chat card.

Node runs the real pages in tests/fake_dom.js with a fake backend or the preview data of mock.js. What stays the
same keeps its element (so its hover, focus and transitions), an entrance animation plays once, and what a control
shows itself is not said a second time by a toast; failures are. There is no layout in the fake DOM: the rules in
the style sheet that keep places and widths are checked as text.
"""
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from tests.ui_css import sheet

WEB = Path(__file__).resolve().parents[1] / "swall" / "web" / "v2"

HEAD = r"""
const assert = require("node:assert/strict");
const {openPage, run} = require("../../../tests/fake_dom.js");
const $ = id => document.getElementById(id);
const one = selector => document.querySelector(selector);
const all = selector => document.querySelectorAll(selector);
const text = el => (el ? el.textContent : "").replace(/\s+/g, " ").trim();
const toast = () => text($("toast"));
// Elements are compared with ===, never by assert.equal: a failure would print the whole tree.
const same = (a, b) => a.length === b.length && a.every((el, i) => el === b[i]);
const defer = () => { let resolve; const promise = new Promise(r => { resolve = r; }); return {promise, resolve}; };
const copy = value => JSON.parse(JSON.stringify(value));
"""

# A sidebar with two groups, a letter and a change to review, a star and a group that can be upgraded.
SIDEBAR = r"""
const snapshot = {ok: true, language: "en", reminder_mode: "normal", hotkey: "Alt+Z", hotkey_ready: true,
  groups: [{group: "o/a", label: "Alpha", me: "me", unread: 1, new: 1}, {group: "o/b", label: "Beta", me: "me", unread: 2}],
  pending: [{kind: "letter", group: "o/a", filename: "1.md", title: "First", sender: "ann", queue_key: "o/a/1", blob: "x", is_new: true},
            {kind: "letter", group: "o/b", filename: "2.md", title: "Second", sender: "bob", queue_key: "o/b/2", blob: "y"},
            {kind: "warning", group: "o/b", sha: "abc", title: "A change"}],
  starred: [{group: "o/a", filename: "1.md", title: "First"}], status: {level: "ok", line: "Safety wall OK"}};
const target = {ok: true, group: null, filename: null, chat_open: false};
const upgrade = {ok: true, available: true, can_upgrade: true, target_version: "2.0"};
const settings = {ok: true, language: "en", theme: "light", backend: "claude", tray_enabled: true,
  options: [{id: "claude", label: "Claude"}, {id: "codex", label: "Codex"}], languages: [{id: "zh", label: "中文"}, {id: "en", label: "English"}],
  handoff_targets: {options: [{id: "claude", label: "Claude", kind: "app", folder: "unverified", logged_in: null},
             {id: "codex", label: "Codex", kind: "app", folder: "yes", logged_in: null},
             {id: "file", label: "Just open the handoff folder", kind: "file", folder: "no", logged_in: null},
             {id: "clipboard", label: "Copy the handoff prompt and paste it into a session you are using", kind: "clipboard",
              folder: "no", logged_in: null}],
    default: "claude", default_missing: null, default_missing_label: null, suggested: "claude"}, remarks: {}};
const ok = message => () => ({ok: true, message});
const sidebar = (api, search) => openPage("drawer.html", {search: search || "", api: Object.assign({
  client_handshake: () => ({ok: true, language: "en"}), client_chat_target: () => copy(target),
  drawer_data: () => copy(snapshot), get_settings: () => copy(settings),
  client_upgrade_bridge_status: group => group === "o/a" ? copy(upgrade) : {ok: true, available: false},
  client_update_status: () => ({ok: true, current: "1.0.0", available: "1.1.0"}),
  open_chat: () => ({ok: true}), client_mark_seen: () => ({ok: true})}, api || {})});
const rows = () => [...$("group-nav-list").children, ...$("pending-nav-list").children, ...$("starred-nav-list").children];
"""


class PageTest(unittest.TestCase):
    def node(self, script):
        result = subprocess.run(["node", "-e", HEAD + script], cwd=WEB, capture_output=True, encoding="utf-8",
                                errors="replace", timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr[-4000:])


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class SidebarInPlaceTests(PageTest):
    def test_a_refresh_that_brings_nothing_new_leaves_the_sidebar_alone(self):
        self.node(SIDEBAR + r"""
const page = sidebar();
run(async () => {
  await page.ready;
  await page.settle();
  const banners = () => all(".upgrade-banner");
  const shown = banners(), before = rows();
  assert.equal(shown.length, 2);                                    // the app update and the protocol upgrade
  assert.ok(shown.every(el => !el.classList.contains("is-no-anim")));  // they have just come: the entrance plays
  assert.equal(before.length, 2 + 5 + 1);
  // What the app sends after a scan, after another write, and when the chat card changes its letter.
  await window.DotBridgeV2.refresh({version: 1, groups: ["o/a", "o/b"], kinds: ["scan"]});
  await page.settle();
  await window.DotBridgeV2.refresh({version: 2, groups: null, kinds: null});
  await page.settle();
  await window.DotBridgeV2.refresh({version: 2, groups: [], kinds: ["focus"]});
  await page.settle();
  assert.ok(same(banners(), shown), "a banner was drawn again");
  assert.ok(same(rows(), before), "a row was drawn again");
  // One group's number changes: that row is drawn again and no other.
  snapshot.groups[1].unread = 3;
  await window.DotBridgeV2.refresh();
  await page.settle();
  const after = rows();
  assert.deepEqual(after.map((el, i) => el === before[i]), before.map((_, i) => i !== 1));
  assert.ok(same(banners(), shown));
  // Another version: the banner says so, in its place and without a second entrance.
  upgrade.target_version = "2.1";
  await window.DotBridgeV2.refresh({version: 3, groups: ["o/a", "o/b"], kinds: ["scan"]});
  await page.settle();
  const banner = one("#upgrade-banner-slot .upgrade-banner");
  assert.ok(text(banner).includes("2.1") && banner !== shown[1]);
  assert.ok(banner.classList.contains("is-no-anim"));
});
""")

    def test_opening_a_letter_changes_its_row_in_place(self):
        self.node(SIDEBAR + r"""
const page = sidebar();
run(async () => {
  await page.ready;
  await page.settle();
  const before = rows(), letter = one('[data-queue-key="o/a/1"]');
  assert.ok(letter.querySelector(".pill-new"));
  Object.assign(target, {group: "o/a", filename: "1.md", chat_open: true});
  page.fire(letter, "click");
  await page.settle();
  assert.ok(letter.isConnected && letter.classList.contains("is-active"));
  assert.equal(letter.querySelector(".pill-new"), null);
  const changed = rows().map((el, i) => el === before[i]);
  assert.deepEqual(changed, before.map((_, i) => i !== 0));          // only the group's count of new letters
  assert.ok($("starred-nav-list").children[0].classList.contains("is-active"));
  const gone = one('[data-queue-key="o/b/2"]');
  page.fire(gone, "click");
  await page.settle();
  assert.ok(!letter.classList.contains("is-active") && gone.classList.contains("is-active"));
});
""")

    def test_the_review_list_is_not_sorted_again_under_the_pointer(self):
        # The group open in the chat card comes first. Clicked in the sidebar, it goes there when the pointer leaves;
        # opened from anywhere else, at once. The row clicked keeps the focus: only one reached with the keyboard
        # (:focus-visible) holds the order, until the focus leaves the list.
        self.node(SIDEBAR + r"""
const page = sidebar();
const order = () => $("pending-nav-list").children.map(text);
const open = group => { Object.assign(target, {group, filename: null, chat_open: true}); };
run(async () => {
  await page.ready;
  await page.settle();
  const first = order();
  assert.ok(first[0].startsWith("Alpha"));
  document.documentElement.dispatchEvent(page.event("mouseenter", {}));
  open("o/b");
  page.fire(all(".group-nav-btn")[1], "click");
  await page.settle();
  assert.deepEqual(order(), first);                                  // the pointer is on the list
  const picked = window.DotBridgeV2;
  await picked.refresh();
  await page.settle();
  assert.deepEqual(order(), first);
  document.hasFocus = () => true;
  const row = () => one('[data-queue-key="o/b/2"]');
  row().focus();
  document.documentElement.dispatchEvent(page.event("mouseleave", {}));
  assert.ok(order()[0].startsWith("Beta"), order().join(" | "));       // at once, not at the next refresh
  open("o/a");                                                       // opened by a notification
  await picked.refresh();
  await page.settle();
  assert.deepEqual(order(), first);
  document.focusVisible = true;                                      // the arrow keys or Tab brought the focus here
  open("o/b");
  page.fire(row(), "click");
  await picked.refresh();
  await page.settle();
  assert.deepEqual(order(), first);
  page.fire(row(), "focusout");
  $("open-settings-btn").focus();
  page.runTimers();
  assert.ok(order()[0].startsWith("Beta"), order().join(" | "));
  await page.settle();
});
""")

    def test_the_group_list_is_not_sorted_again_under_the_pointer_a_menu_a_rename_or_the_keyboard(self):
        # T38: the backend's order (group_order) is drawn, but not while the pointer is on the list, its menu is open,
        # a group is being renamed or the keyboard is in the list; then the rows stay and the order follows after.
        self.node(SIDEBAR + r"""
const page = sidebar({client_set_preferences: () => ({ok: true, code: "ok"})});
// A closed menu is hidden by the style sheet, which the fake DOM has not.
let proto = Object.getPrototypeOf($("pending-context-menu"));
while (proto && !Object.prototype.hasOwnProperty.call(proto, "checkVisibility")) proto = Object.getPrototypeOf(proto);
delete proto.checkVisibility;
const layer = el => el.closest(".context-menu");
window.getComputedStyle = global.getComputedStyle = el => ({getPropertyValue: () => "", display: "block",
  visibility: layer(el) && !layer(el).classList.contains("is-open") ? "hidden" : "visible"});
const list = $("group-nav-list");
const order = () => list.children.map(el => el.dotBridgeKey);
const AB = ["group:o/a", "group:o/b"], BA = ["group:o/b", "group:o/a"];
const swap = async () => {
  snapshot.groups.reverse();
  await window.DotBridgeV2.refresh();
  await page.settle();
};
run(async () => {
  await page.ready;
  await page.settle();
  assert.deepEqual(order(), AB);
  const rowsBefore = list.children.slice();
  list.dispatchEvent(page.event("mouseenter", {}));
  await swap();
  assert.deepEqual(order(), AB);                                   // under the pointer: as drawn
  assert.ok(same(list.children, rowsBefore));
  list.dispatchEvent(page.event("mouseleave", {}));
  assert.deepEqual(order(), BA);                                   // left: at once, the same rows
  assert.ok(same(list.children, rowsBefore.slice().reverse()));
  page.fire(all(".group-more-btn")[0], "click");                   // the menu of o/b
  await swap();
  assert.deepEqual(order(), BA);
  page.fire(document.body, "click");                               // the menu goes
  page.runTimers();
  assert.deepEqual(order(), AB);
  page.fire(all(".group-more-btn")[0], "click");
  page.fire(one("#group-context-menu .group-menu-item"), "click");   // rename o/a
  await page.settle();
  assert.equal(order()[0], "rename:o/a");
  await swap();
  assert.deepEqual(order(), ["rename:o/a", "group:o/b"]);
  page.fire(one(".group-rename-input"), "keydown", {key: "Escape"});
  page.runTimers();
  assert.deepEqual(order(), BA);
  document.hasFocus = () => true;
  document.focusVisible = true;                                    // reached with Tab
  all(".group-nav-btn")[1].focus();
  await swap();
  assert.deepEqual(order(), BA);
  document.focusVisible = false;                                   // a clicked row keeps the focus, not the order
  page.fire(list, "focusout");
  page.runTimers();
  assert.deepEqual(order(), AB);
  document.focusVisible = true;
  all(".group-nav-btn")[0].focus();
  await swap();
  assert.deepEqual(order(), AB);
  $("open-settings-btn").focus();
  page.fire(list, "focusout");
  page.runTimers();
  assert.deepEqual(order(), BA);
  await page.settle();
});
""")

    def test_quiet_groups_wait_in_a_fold_that_is_remembered(self):
        # T39: the quiet band goes into "Quiet for a while (n)" at the end of the list, shut until opened; opening
        # it is saved (group_list_quiet_open), the rows above stay. The chat card's group in a shut fold marks the
        # fold, which does not open by itself; the keyboard reaching it opens it without saving. Without bands
        # there is no fold.
        self.node(SIDEBAR + r"""
const saved = [];
let answer = {ok: true, code: "ok"};
const page = sidebar({client_set_preferences: values => { saved.push(values); return answer; }});
const list = $("group-nav-list");
const order = () => list.children.map(el => el.dotBridgeKey);
const fold = () => one(".group-quiet-btn");
run(async () => {
  await page.ready;
  await page.settle();
  assert.deepEqual(order(), ["group:o/a", "group:o/b"]);
  assert.equal(fold(), null);                                       // no bands sent: no fold, no empty row
  snapshot.groups.push({group: "o/c", label: "Gamma", me: "me", band: "quiet"},
                       {group: "o/d", label: "Delta", me: "me", band: "quiet"});
  snapshot.group_list_quiet_open = false;
  await window.DotBridgeV2.refresh();
  await page.settle();
  const above = list.children.slice(0, 2);
  assert.deepEqual(order(), ["group:o/a", "group:o/b", "quiet"]);
  assert.ok(same(list.children.slice(0, 2), above));
  assert.equal(text(fold().firstChild), "Quiet for a while (2)");
  assert.equal(fold().getAttribute("aria-expanded"), "false");
  const shut = fold();
  page.fire(shut, "click");
  await page.settle();
  assert.deepEqual(saved, [{group_list_quiet_open: true}]);
  assert.deepEqual(order(), ["group:o/a", "group:o/b", "quiet", "group:o/c", "group:o/d"]);
  assert.ok(fold() === shut && fold().getAttribute("aria-expanded") === "true");
  assert.ok(same(list.children.slice(0, 2), above));
  answer = {ok: false, error: "Disk full"};
  page.fire(fold(), "click");                                      // shut again; not saved: said
  await page.settle();
  assert.deepEqual(order(), ["group:o/a", "group:o/b", "quiet"]);
  assert.equal(toast(), "Disk full");
  Object.assign(target, {group: "o/c", filename: null, chat_open: true});
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.deepEqual(order(), ["group:o/a", "group:o/b", "quiet"]);   // not opened by itself
  assert.ok(fold().classList.contains("is-active"));
  document.hasFocus = () => true;
  document.focusVisible = true;
  fold().focus();
  page.fire(fold(), "focus", {bubbles: false});
  await page.settle();
  assert.deepEqual(order(), ["group:o/a", "group:o/b", "quiet", "group:o/c", "group:o/d"]);
  assert.equal(saved.length, 2);                                    // opened for the keyboard, not saved
  assert.ok(!fold().classList.contains("is-active"));
  assert.ok(list.children[3].dotBridgeNavBtn.classList.contains("is-active"));
});
""")

    def test_a_group_row_shows_its_shown_name_and_a_new_band_is_drawn(self):
        # T13: a row says the group's shown_name ("name · key" when another group is named alike), its tooltip
        # "label (key)". A refresh that changes only the name shown or the band is drawn (computeDrawerSignature).
        # The fold saved open (group_list_quiet_open in the snapshot) is open when the sidebar opens.
        self.node(SIDEBAR + r"""
snapshot.groups[0].shown_name = "Alpha · o/a";
snapshot.groups.push({group: "o/c", label: "Gamma", me: "me", band: "quiet"});
snapshot.group_list_quiet_open = true;
const page = sidebar();
// A closed menu is hidden by the style sheet, which the fake DOM has not: as in the test of the held order.
let proto = Object.getPrototypeOf($("pending-context-menu"));
while (proto && !Object.prototype.hasOwnProperty.call(proto, "checkVisibility")) proto = Object.getPrototypeOf(proto);
delete proto.checkVisibility;
const layer = el => el.closest(".context-menu");
window.getComputedStyle = global.getComputedStyle = el => ({getPropertyValue: () => "", display: "block",
  visibility: layer(el) && !layer(el).classList.contains("is-open") ? "hidden" : "visible"});
const list = $("group-nav-list");
const order = () => list.children.map(el => el.dotBridgeKey);
const label = key => list.children.find(el => el.dotBridgeKey === "group:" + key).querySelector(".nav-item-label");
run(async () => {
  await page.ready;
  await page.settle();
  assert.deepEqual([text(label("o/a")), label("o/a").title], ["Alpha · o/a", "Alpha (o/a)"]);
  assert.equal(text(label("o/b")), "Beta");                        // none sent: the label
  assert.deepEqual(order(), ["group:o/a", "group:o/b", "quiet", "group:o/c"]);
  assert.equal(one(".group-quiet-btn").getAttribute("aria-expanded"), "true");
  snapshot.groups[0].shown_name = "Alpha";                          // only the name shown changes
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.equal(text(label("o/a")), "Alpha");
  snapshot.groups[1].band = "quiet";                                // only the band changes
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.deepEqual(order(), ["group:o/a", "quiet", "group:o/b", "group:o/c"]);
});
""")

    def test_the_group_list_keeps_its_place_and_its_menu_goes_as_it_scrolls(self):
        # T39: a redraw leaves the list where it was scrolled to. The fake DOM has no layout: here each change to the
        # list's rows sends it to the top, the most a browser could do while they are taken out and put back.
        # Design 5.5: the list scrolling closes the group menu, and the order held while that was open follows.
        self.node(SIDEBAR + r"""
const page = sidebar();
// A closed menu is hidden by the style sheet, which the fake DOM has not: as in the test of the held order.
let proto = Object.getPrototypeOf($("pending-context-menu"));
while (proto && !Object.prototype.hasOwnProperty.call(proto, "checkVisibility")) proto = Object.getPrototypeOf(proto);
delete proto.checkVisibility;
const layer = el => el.closest(".context-menu");
window.getComputedStyle = global.getComputedStyle = el => ({getPropertyValue: () => "", display: "block",
  visibility: layer(el) && !layer(el).classList.contains("is-open") ? "hidden" : "visible"});
const list = $("group-nav-list");
for (const name of ["insertBefore", "removeChild", "appendChild"]) {
  const real = list[name].bind(list);
  list[name] = (...args) => { list.scrollTop = 0; return real(...args); };
}
const order = () => list.children.map(el => el.dotBridgeKey);
const menuOpen = () => !$("group-context-menu").classList.contains("is-hidden-el");
run(async () => {
  await page.ready;
  await page.settle();
  list.scrollTop = 120;
  snapshot.groups.reverse();                                        // the rows go in a new order
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.deepEqual(order(), ["group:o/b", "group:o/a"]);
  assert.equal(list.scrollTop, 120);
  snapshot.groups[0].unread = 5;                                    // a row is drawn again
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.equal(list.scrollTop, 120);
  page.fire(all(".group-more-btn")[0], "click");
  assert.ok(menuOpen());
  snapshot.groups.reverse();
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.deepEqual(order(), ["group:o/b", "group:o/a"]);           // held while the menu is open
  page.fire(list, "scroll", {bubbles: false});
  assert.ok(!menuOpen());                                           // gone as the list scrolls
  page.runTimers();
  assert.deepEqual(order(), ["group:o/a", "group:o/b"]);           // and the order follows
});
""")

    def test_the_group_order_follows_when_another_menu_has_gone(self):
        # Any menu open holds the group list's order (here the review list's); once the last has gone it follows,
        # as when the group menu closes. The page looks at what holds it on its events (a transition's end here).
        self.node(SIDEBAR + r"""
const page = sidebar();
let proto = Object.getPrototypeOf($("pending-context-menu"));
while (proto && !Object.prototype.hasOwnProperty.call(proto, "checkVisibility")) proto = Object.getPrototypeOf(proto);
delete proto.checkVisibility;
const layer = el => el.closest(".context-menu");
window.getComputedStyle = global.getComputedStyle = el => ({getPropertyValue: () => "", display: "block",
  visibility: layer(el) && !layer(el).classList.contains("is-open") ? "hidden" : "visible"});
const list = $("group-nav-list");
const order = () => list.children.map(el => el.dotBridgeKey);
const menu = $("pending-context-menu");
const look = () => { document.dispatchEvent(page.event("transitionend", {})); page.runTimers(); };
run(async () => {
  await page.ready;
  await page.settle();
  menu.classList.add("is-open");
  look();
  snapshot.groups.reverse();
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.deepEqual(order(), ["group:o/a", "group:o/b"]);           // held while it is open
  menu.classList.remove("is-open");
  look();
  assert.deepEqual(order(), ["group:o/b", "group:o/a"]);
});
""")

    def test_opening_the_fold_at_the_end_of_a_long_list_shows_what_came(self):
        # Opened with a click while the list is scrolled to its end, the list (not the sidebar) moves up so that the
        # groups that came are seen, the fold still in view half a row below the top. Reached with the keyboard,
        # nothing moves: the focus goes on into them. The fake DOM has no layout: rows are 34 high here and the
        # list shows 100.
        self.node(SIDEBAR + r"""
snapshot.groups.push({group: "o/c", label: "Gamma", me: "me", band: "quiet"},
                     {group: "o/d", label: "Delta", me: "me", band: "quiet"});
const page = sidebar({client_set_preferences: () => ({ok: true, code: "ok"})});
const list = $("group-nav-list"), outer = $("drawer-scroll");
const ROW = 34, SHOWN = 100;
Object.defineProperty(list, "clientHeight", {get: () => SHOWN});
Object.defineProperty(list, "scrollHeight", {get: () => list.children.length * ROW});
const proto = Object.getPrototypeOf(list), plain = proto.getBoundingClientRect;
proto.getBoundingClientRect = function () {
  if (this === list) return {top: 0, bottom: SHOWN, left: 0, right: 0, width: 0, height: SHOWN, x: 0, y: 0};
  const i = this.parentNode === list ? list.children.indexOf(this) : -1;
  if (i === -1) return plain.call(this);
  const top = i * ROW - list.scrollTop;
  return {top, bottom: top + ROW, left: 0, right: 0, width: 0, height: ROW, x: 0, y: top};
};
const order = () => list.children.map(el => el.dotBridgeKey);
const fold = () => one(".group-quiet-btn");
const rowOf = key => list.children.find(el => el.dotBridgeKey === key).getBoundingClientRect();
run(async () => {
  await page.ready;
  await page.settle();
  assert.deepEqual(order(), ["group:o/a", "group:o/b", "quiet"]);
  list.scrollTop = 3 * ROW - SHOWN;                                 // at its end
  outer.scrollTop = 7;
  page.fire(fold(), "click");
  await page.settle();
  assert.deepEqual(order(), ["group:o/a", "group:o/b", "quiet", "group:o/c", "group:o/d"]);
  assert.ok(list.scrollTop > 3 * ROW - SHOWN, String(list.scrollTop));
  assert.equal(rowOf("quiet").top, ROW / 2);                        // the fold in view, clear of the faded top
  assert.ok(rowOf("group:o/c").bottom <= SHOWN);                    // what came, seen
  assert.equal(outer.scrollTop, 7);                                 // the sidebar did not move
  page.fire(fold(), "click");                                       // shut: nothing more
  await page.settle();
  list.scrollTop = 3 * ROW - SHOWN;
  document.hasFocus = () => true;
  document.focusVisible = true;
  fold().focus();
  page.fire(fold(), "focus", {bubbles: false});
  await page.settle();
  assert.deepEqual(order(), ["group:o/a", "group:o/b", "quiet", "group:o/c", "group:o/d"]);
  assert.equal(list.scrollTop, 3 * ROW - SHOWN);                    // the keyboard: not moved
});
""")

    def test_global_instructions_switch_saves_directly(self):
        self.node(SIDEBAR + r"""
const prefs = {ok: true, project_instructions: true, global_instructions: true};
const changes = [];
const page = sidebar({
  client_preferences: () => copy(prefs),
  client_set_preferences: values => { changes.push(values); Object.assign(prefs, values); return {ok: true}; }
}, "?open=settings");
run(async () => {
  await page.ready;
  await page.settle();
  const button = $("setting-global-rules-btn");
  assert.equal(button.getAttribute("aria-checked"), "true");
  for (const value of [false, true]) {
    page.fire(button, "click");
    await page.settle();
    assert.deepEqual(changes.pop(), {global_instructions: value});
    assert.equal(button.getAttribute("aria-checked"), String(value));
  }
});
""")

    def test_preview_api_editor_and_inline_delete(self):
        self.node(r"""
const page = openPage("drawer.html", {search: "?preview=1&lang=zh&state=mixed", hash: ""});
const click = el => page.fire(typeof el === "string" ? $(el) : el, "click");
const change = (id, value, event="change") => { $(id).value = value; page.fire($(id), event); };
const shown = id => !$(id).classList.contains("is-hidden-el");
const findEntry = label => $("setting-ai-list").children.find(el => text(el).includes(label));
const press = async action => {
  click("setting-api-" + action);
  assert.ok(text(one(".setting-api-dest-host")).includes("openai.com"));
  click(one(".device-modal-confirm"));
  await page.settle();
};
run(async () => {
  await page.ready;
  click("open-settings-btn");
  await page.settle();
  click("settings-open-signin");
  assert.equal($("setting-ai-list").children.length, 8);  // two APIs, six local tools
  const prior = $("setting-backend").value;
  click("setting-api-add");
  assert.ok(shown("settings-api") && !shown("settings-signin"));
  assert.equal($("setting-api-advanced").open, false);
  change("setting-api-provider", "openai");
  change("setting-api-key", "invalid-for-preview", "input");
  click("setting-api-fetch");
  await page.settle();
  assert.ok(shown("setting-api-feedback") && shown("settings-api"));
  assert.equal($("setting-api-key").value, "invalid-for-preview");
  change("setting-api-key", "canary-demo-3421", "input");
  click("setting-api-fetch");
  await page.settle();
  const fetched = $("setting-api-available").querySelectorAll("input");
  assert.equal(fetched.length, 2);
  fetched[0].checked = true;
  page.fire(fetched[0], "change");
  $("setting-api-model").value = "manual-model";
  click("setting-api-add-model");
  const radios = $("setting-api-models").querySelectorAll("input");
  assert.equal(radios.length, 2);
  assert.ok(radios[0].checked);
  radios[1].checked = true;
  page.fire(radios[1], "change");
  $("setting-api-advanced").open = true;
  $("setting-api-name").value = "Provider Demo";
  await press("test");
  assert.ok($("setting-api-feedback").classList.contains("is-ok"));
  await press("save");
  assert.ok(shown("settings-signin") && shown("setting-ai-body"));
  assert.equal($("setting-backend").value, prior);
  const option = $("setting-backend").children.find(el => text(el) === "Provider Demo");
  assert.match(option.value, /^api-[a-f0-9]{8}$/);
  assert.ok(text(findEntry("Provider Demo")).includes("manual-model"));
  assert.equal($("setting-api-key").value, "");
  click(findEntry("Provider Demo").querySelector("button"));
  assert.equal($("setting-api-key").value, "");
  click("setting-api-fetch");
  await page.settle();
  assert.ok(shown("setting-api-available"));
  change("setting-api-url", "https://example.invalid/v1", "input");
  click("setting-api-save");
  assert.ok(shown("setting-api-feedback") && !one(".device-modal-confirm"));
  click("setting-api-reset");
  click($("setting-api-models").children[1].querySelector("button"));
  $("setting-api-name").value = "Edited Demo";
  await press("save");
  assert.ok(text(findEntry("Edited Demo")).includes("sample-a"));
  assert.equal($("setting-backend").children.find(el => text(el) === "Edited Demo").value, option.value);
  click(findEntry("Edited Demo").querySelector(".btn-danger"));
  assert.ok(!one(".device-modal-confirm"));
  click(findEntry("Edited Demo").querySelector(".btn-soft"));  // cancel inline
  click(findEntry("Edited Demo").querySelector(".btn-danger"));
  click(findEntry("Edited Demo").querySelector(".btn-danger"));
  await page.settle();
  assert.ok(!findEntry("Edited Demo"));
  assert.ok(!$("setting-backend").children.some(el => el.value === option.value));
  click("setting-api-add");
  click("setting-api-custom-tab");
  assert.ok(shown("setting-api-custom-field") && !shown("setting-api-provider-field"));
  change("setting-api-protocol", "gemini");
  change("setting-api-url", "https://example.invalid/v1", "input");
  change("setting-api-key", "example-key", "input");
  $("setting-api-model").value = "models/invalid";
  click("setting-api-add-model");
  assert.ok(shown("setting-api-feedback") && !$("setting-api-models").children.length);
  page.fire(document, "keydown", {key: "Escape"});
  assert.ok(shown("settings-signin"));
  assert.equal($("setting-api-key").value, "");
});
""")

    def test_the_backend_list_preserves_a_broken_selection_when_adding_ai(self):
        self.node(SIDEBAR + r"""
const calls = [], wizard = [];
const opts = [{id: "claude", label: "Claude", available: false, detail: "Not signed in"},
              {id: "api-anthropic", label: "Anthropic API", available: true, detail: "m"},
              {id: "none", label: "No AI analysis", available: true}];
Object.assign(settings, {backend: "claude", options: opts});
const catalog = ["anthropic", "openai", "gemini"].map(id => ({id, format: id, label: id, base_url: "https://example.invalid/v1"}));
const api = {ok: true, catalog, tools: [{id:"claude", kind:"cli", label:"Claude", installed:true, logged_in:false}],
  api:[{id:"api-anthropic", label:"Anthropic API", provider:"anthropic", format:"anthropic", configured:true,
        model:"m", models:["m"], base_url:"https://example.invalid/v1"}]};
const page = sidebar({open_setup_wizard: step => { wizard.push(step); return {ok: true}; },
  client_api_list: () => copy(api),
  client_set_backend: (...args) => { calls.push(args); return {ok: true}; }});
const select = () => $("setting-backend");
run(async () => {
  await page.ready;
  page.fire($("open-settings-btn"), "click");
  await page.settle();
  page.fire($("settings-open-signin"), "click");
  page.fire($("setting-ai-toggle"), "click");
  assert.deepEqual(select().children.map(o => [o.value, text(o), o.disabled]), [
    ["claude", "Claude (Not signed in)", true],
    ["api-anthropic", "Anthropic API", false],
    ["none", "No AI analysis", false], ["add-ai", "Add AI…", false]]);
  assert.equal(select().value, "claude");
  assert.deepEqual([text($("setting-backend-why")), $("setting-backend-why").classList.contains("is-hidden-el")],
                   ["Not signed in", false]);
  assert.ok($("settings-api").classList.contains("is-hidden-el"));
  select().value = "add-ai";
  page.fire(select(), "change");
  await page.settle();
  assert.deepEqual(wizard, []);
  assert.ok(!$("settings-api").classList.contains("is-hidden-el"));
  page.fire($("setting-api-cancel"), "click");
  assert.equal(select().value, "claude");
  assert.deepEqual(calls, []);
  opts[0].available = true;
  opts[0].detail = "2.1";
  page.fire($("open-settings-btn"), "click");
  await page.settle();
  assert.equal(select().value, "claude");
  assert.ok($("setting-backend-why").classList.contains("is-hidden-el"));   // usable: nothing is said
  assert.ok($("settings-api").classList.contains("is-hidden-el"));
  settings.backend = "api-anthropic";
  select().value = "api-anthropic";
  page.fire(select(), "change");
  await page.settle();
  assert.equal(select().value, "api-anthropic");
  page.fire($("settings-open-signin"), "click");
  page.fire($("setting-api-add"), "click");
  page.fire($("setting-api-custom-tab"), "click");
  $("setting-api-protocol").value = "gemini";
  page.fire($("setting-api-protocol"), "change");
  await page.settle();
  assert.equal(select().value, "api-anthropic");   // a draft protocol does not select another backend
  assert.equal($("setting-api-protocol").children.length, 3);
  assert.deepEqual(calls, [["api-anthropic", false]]);
  page.fire($("settings-back"), "click");
  page.fire($("setting-ai-list").children[1].querySelector("button"), "click");
  await page.settle();
  assert.deepEqual(wizard, ["ai"]);
});
""")

    def test_settings_navigation_health_and_summaries(self):
        self.node(SIDEBAR + r"""
const wizard = [];
const page = sidebar({
  client_setup_health: () => [{step:"github", message:"Sign in"}, {step:"ai", message:"Check CLI"},
                              {step:"tools", code:"git_missing", message:"Git missing"}],
  open_setup_wizard: step => { wizard.push(step); return {ok:true}; },
  client_settings_gh_status: () => ({ok:true, state:"signed_in", login:"sample", can_logout:false})
}, "?open=settings");
const shown = id => !$(id).classList.contains("is-hidden-el");
run(async () => {
  await page.ready;
  await page.settle();
  assert.equal(text($("settings-summary-signin")), "GitHub: sample · AI: Claude");
  assert.equal(text($("settings-summary-general")), "English");
  assert.equal(text($("settings-summary-about")), "v1.0.0 · Update available");
  for (const id of ["general", "about", "signin"]) {
    page.fire($("settings-open-" + id), "click");
    assert.ok(shown("settings-" + id) && !shown("settings-home"));
    assert.equal(document.activeElement.id, "settings-heading");
    page.fire(document, "keydown", {key: id === "general" ? "Backspace" : "Escape"});
    assert.ok(shown("settings-home"));
    assert.equal(document.activeElement.id, "settings-open-" + id);
  }
  const issues = $("setting-health-list").children;
  page.fire(issues[0], "click");
  assert.ok(shown("settings-signin") && !shown("setting-gh-logout"));
  page.fire($("settings-back"), "click");
  page.fire(issues[1], "click");
  assert.ok(shown("settings-signin") && shown("setting-ai-body"));
  assert.deepEqual(wizard, []);
  page.fire($("close-settings-btn"), "click");
  page.fire($("open-settings-btn"), "click");
  await page.settle();
  assert.ok(shown("settings-home"));
  page.fire($("setting-health-list").children[2], "click");
  await page.settle();
  assert.deepEqual(wizard, ["tools"]);
});
""")

    def test_settings_github_async_check_inline_confirmation_and_device_login(self):
        self.node(SIDEBAR + r"""
const first = defer(), calls = [];
let current = first.promise, polls = 0;
const page = sidebar({
  client_settings_gh_status: () => current,
  client_settings_gh_logout: confirmed => {
    calls.push(["logout", confirmed]);
    current = {ok:true, state:"signed_out", can_logout:true};
    return {ok:true};
  },
  client_setup_gh_login: (...args) => { calls.push(["login", ...args]); return {ok:true, job:"sample"}; },
  client_setup_gh_poll: job => {
    assert.equal(job, "sample");
    if (!polls++) return {ok:true, phase:"device", code:"ABCD-1234"};
    current = {ok:true, state:"signed_in", login:"sample", can_logout:true};
    return {ok:true, done:true};
  }
}, "?open=settings");
run(async () => {
  await page.ready;
  await page.settle();
  page.fire($("settings-open-signin"), "click");
  const status = () => text($("setting-gh-status"));
  assert.equal(status(), "Checking…");
  first.resolve({ok:true, state:"invalid", login:"sample", can_logout:true});
  await page.settle();
  assert.equal(status(), "sample · Invalid or expired token");
  page.fire($("setting-gh-logout"), "click");
  assert.equal(document.activeElement.id, "setting-gh-keep");
  page.fire($("setting-gh-keep"), "click");
  assert.deepEqual(calls, []);
  page.fire($("setting-gh-logout"), "click");
  page.fire($("setting-gh-signout"), "click");
  await page.settle();
  assert.equal(status(), "Signed out");
  assert.ok($("setting-gh-logout").classList.contains("is-hidden-el"));
  page.fire($("setting-gh-login"), "click");
  await page.settle();
  assert.equal(text($("setting-gh-code")), "ABCD-1234");
  page.runTimers();
  await page.settle();
  assert.equal(text($("setting-gh-code")), "");
  assert.equal(status(), "sample · Signed in");
  assert.deepEqual(calls, [["logout", true], ["login", true, true]]);
});
""")

    def test_a_setting_that_shows_itself_says_nothing_and_a_failure_does(self):
        self.node(SIDEBAR + r"""
const WRITES = ["set_language", "client_set_backend", "set_backend", "set_handoff_default", "client_set_preferences",
                "set_tray_enabled", "set_close_action", "set_reminder_mode", "set_group_label", "set_remarks", "set_hotkey"];
const pick = (page, id, value) => { $(id).value = value; page.fire($(id), "change"); };
const steps = {
  tray: page => page.fire($("setting-tray-btn"), "click"),
  backend: page => pick(page, "setting-backend", "codex"),
  handoff: page => pick(page, "setting-handoff", "codex"),
  closing: page => pick(page, "setting-close", "quit"),
  language: page => pick(page, "setting-language", "zh"),
  alert: page => page.fire(one('[data-remind="dnd"]'), "click"),
  shortcut: async page => {
    page.fire($("open-hotkey-btn"), "click");
    $("hotkey-input").value = "Ctrl+K";
    page.fire($("save-hotkey-btn"), "click");
  },
  nicknames: async page => {
    page.fire($("open-remarks-btn"), "click");
    await page.settle();
    const input = one("#remark-rows input");
    input.value = "Ann";
    page.fire(input, "input");
    page.fire($("save-remark-btn"), "click");
  },
  rename: async page => {
    page.fire(one(".group-more-btn"), "click");
    page.fire(one("#group-context-menu .group-menu-item"), "click");
    const input = one(".group-rename-input");
    input.value = "Gamma";
    page.fire(input, "keydown", {key: "Enter"});
  }
};
run(async () => {
  for (const [name, step] of Object.entries(steps)) {
    for (const works of [true, false]) {
      const answer = works ? ok("Changed to something") : () => ({ok: false, error: "Settings are locked"});
      const api = Object.fromEntries(WRITES.map(method => [method, answer]));
      api.client_letters = () => ({ok: true, members: ["me", "ann"], letters: []});
      const page = sidebar(api, "?open=settings");
      await page.ready;
      await page.settle();
      await step(page);
      await page.settle();
      // The shortcut's card says it itself, under its field.
      const said = name === "shortcut" && !works ? text($("hotkey-feedback")) : toast();
      assert.equal(said, works ? "" : "Settings are locked", name + " " + works);
      if (name === "shortcut" && !works) assert.equal(toast(), "");
      await page.settle();
    }
  }
});
""")

    def test_the_shortcut_card_says_only_what_is_wrong(self):
        # The field shows the keys. The line takes the place of the explanation above it.
        self.node(SIDEBAR + r"""
const page = sidebar();
run(async () => {
  await page.ready;
  page.fire($("open-hotkey-btn"), "click");
  const line = $("hotkey-feedback"), field = $("hotkey-input");
  const said = () => line.classList.contains("is-hidden-el") ? "" : text(line);
  const steps = [[{key: "Control", ctrlKey: true}, "Alt+Z", false], [{key: "a", code: "KeyA"}, "Alt+Z", true],
                 [{key: "k", code: "KeyK", altKey: true}, "Alt+K", false], [{key: "a", code: "KeyA", metaKey: true}, "Alt+K", true],
                 [{key: "Backspace"}, "", false]];
  assert.deepEqual([field.value, said()], ["Alt+Z", ""]);
  for (const [key, value, error] of steps) {
    page.fire(field, "keydown", key);
    assert.deepEqual([field.value, Boolean(said())], [value, error], JSON.stringify(key));
  }
  assert.ok(line.parentNode.classList.contains("field-note") && line.getAttribute("role") === "alert");
  await page.settle();
});
""")

    def test_a_group_that_cannot_be_left_still_says_what_leaving_does(self):
        self.node(SIDEBAR + r"""
const page = sidebar({client_leave_group_preview: () => ({ok: true, description: "What leaving does", preview_hash: "h"}),
                      client_leave_group_confirm: () => ({ok: false, error: "Scan again"})});
run(async () => {
  await page.ready;
  await page.settle();
  page.fire(one(".group-more-btn"), "click");
  page.fire(one("#group-context-menu .is-danger"), "click");
  await page.settle();
  const note = $("leave-group-desc"), error = $("leave-group-error"), leave = $("confirm-leave-group-btn");
  assert.deepEqual([text(note), leave.disabled], ["What leaving does", false]);
  page.fire(leave, "click");
  await page.settle();
  assert.deepEqual([text(error), error.classList.contains("is-hidden-el"), text(note)], ["Scan again", false, "What leaving does"]);
  assert.ok(note.checkVisibility() && !note.closest(".field-note") && error.getAttribute("role") === "alert");
  assert.ok(error.parentNode.classList.contains("card-error"));        // a line of its own, kept free for it
  await page.settle();
});
""")

    def test_the_names_of_another_group_wait_greyed_out(self):
        self.node(SIDEBAR + r"""
let held = null;
const names = {"o/a": ["me", "ann"], "o/b": ["me", "bob"]};
const page = sidebar({client_letters: group => (held ? held.promise : Promise.resolve())
  .then(() => ({ok: true, members: names[group], letters: []}))});
run(async () => {
  await page.ready;
  await page.settle();
  page.fire($("open-remarks-btn"), "click");
  await page.settle();
  const inputs = () => all("#remark-rows input");
  const shown = () => inputs().map(el => el.getAttribute("data-remark-id"));
  assert.deepEqual([shown(), inputs()[0].disabled], [["ann"], false]);
  held = defer();
  $("remark-group-select").value = "o/b";
  page.fire($("remark-group-select"), "change");
  await page.settle();
  assert.deepEqual([shown(), inputs()[0].disabled, $("save-remark-btn").disabled], [["ann"], true, true]);
  assert.ok($("remark-rows").classList.contains("is-waiting"));
  held.resolve();
  await page.settle();
  assert.deepEqual([shown(), inputs()[0].disabled, $("remark-rows").classList.contains("is-waiting")], [["bob"], false, false]);
});
""")

    def test_the_three_alert_mode_lines_share_one_place(self):
        self.node(SIDEBAR + r"""
const page = sidebar();
run(async () => {
  await page.ready;
  await page.settle();
  const lines = () => all(".remind-descs .remind-desc");
  const shown = () => lines().filter(el => el.classList.contains("is-shown")).map(el => el.getAttribute("data-remind-desc"));
  const hidden = () => lines().filter(el => el.getAttribute("aria-hidden") === "true").map(el => el.getAttribute("data-remind-desc"));
  assert.deepEqual([shown(), hidden()], [["normal"], ["focus", "dnd"]]);
  page.fire(one('[data-remind="dnd"]'), "click");
  assert.deepEqual([shown(), hidden()], [["dnd"], ["focus", "normal"]]);
  assert.ok(lines().every(el => text(el)));
  await page.settle();
});
""")

    def test_busy_buttons_keep_room_for_both_labels(self):
        # data-widest holds the labels a button switches between, in the language of the page.
        self.node(SIDEBAR + r"""
const held = defer();
const page = sidebar({client_add_group_check: () => held.promise});
run(async () => {
  await page.ready;
  page.fire($("open-add-group-btn"), "click");
  await page.settle();
  const check = $("add-group-check-btn");
  const labels = () => check.getAttribute("data-widest").split("\n");
  assert.ok(labels().includes(text(check)));
  $("add-group-link").value = "o/n";
  page.fire(check, "click");
  await page.settle();
  assert.equal(text(check), "Checking…");
  assert.deepEqual(labels(), ["Check", "Checking…"]);
  DotBridgeI18n.setLang("ja");
  assert.ok(labels().includes(text(check)) && !labels().includes("Check"), labels().join("|"));
  await page.settle();
});
""")

    def test_the_update_dialogs_say_each_thing_once(self):
        self.node(r"""
run(async () => {
  let page = openPage("drawer.html", {search: "?preview=1&lang=en&open=update&update=available", hash: ""});
  await page.ready;
  await page.settle();
  const modal = text($("app-update-modal"));
  assert.equal(modal.split("0.11.0").length - 1, 1, modal);            // the versions stand under the title only
  window.DotBridgeData.updateInstall = () => new Promise(() => {});
  page.fire($("app-update-confirm-open-btn"), "click");
  page.fire($("app-update-confirm-yes-btn"), "click");
  await page.settle();
  assert.deepEqual([text($("app-update-footer-hint")), text($("app-update-confirm-open-btn"))], ["", "Update"]);
  assert.ok($("app-update-footer-hint").classList.contains("is-hidden-el"));
  assert.ok(one(".app-update-step.is-active"));                       // the steps at the top say it
  await page.settle();
  page = openPage("drawer.html", {search: "?preview=1&lang=en&open=settings&update=available", hash: ""});
  await page.ready;
  await page.settle();
  window.DotBridgeData.updateCheckNow = () => new Promise(() => {});
  page.fire($("setting-check-update-btn"), "click");
  await page.settle();
  const check = $("setting-check-update-btn"), view = $("setting-view-update-btn");
  assert.deepEqual([text($("setting-update-status")), text(check), check.disabled], ["Checking for updates…", "Check for updates", true]);
  assert.deepEqual([view.classList.contains("is-hidden-el"), view.disabled], [false, true]);
  await page.settle();
});
""")

    def test_places_and_widths_are_kept_by_the_style_sheet(self):
        css = sheet("dotbridge.css")

        def rule(selector):
            found = re.search(r"(?:^|\n)" + re.escape(selector) + r" \{([^}]*)\}", css)
            self.assertIsNotNone(found, selector)
            return found[1]
        self.assertIn("display: grid;", rule(".remind-descs"))
        self.assertIn("grid-area: 1 / 1;", rule(".remind-desc"))
        self.assertIn("visibility: hidden;", rule(".remind-desc"))
        self.assertIn("content: attr(data-widest);", rule("[data-widest]::after"))
        self.assertIn("height: 0;", rule("[data-widest]::after"))
        self.assertIn("white-space: pre;", rule("[data-widest]::after"))
        self.assertIn("grid-area: 1 / 1;", rule(".field-note > *"))
        self.assertRegex(css, r"\.field-note > \.sheet-error:not\(\.is-hidden-el\) ~ \*,\n"
                              r"\.field-note > \.device-dialog-error:not\(\.is-hidden-el\) ~ \* \{\n  visibility: hidden;")
        for still in (".upgrade-banner.is-no-anim", ".devices-menu-popover.is-no-anim", ".ai-digest.is-no-anim",
                      ".warning-card.is-no-anim"):
            self.assertIn("animation: none;", rule(still))
        # The scroll bar of the feed takes its room from the margin: the cards reach as far as without one.
        self.assertIn("container-type: inline-size;", rule(".chat-feed-wrap"))
        self.assertIn("overflow: hidden auto;\n  padding: 20px 24px 24px;", rule(".chat-feed"))
        self.assertIn("margin-right: calc(100% + 48px - 100cqw);", rule(".chat-feed > *"))
        self.assertIn("min-height: var(--meta-height, 24px);", rule(".msg-meta"))
        # The bar's bleed and inset are the digest's padding and the feed's padding below.
        self.assertIn("padding: 13px 15px;", rule(".ai-digest"))
        self.assertIn("padding: 20px 24px 24px;", rule(".chat-feed"))
        # A letter's buttons come after its text: while a long text runs on below the feed, they stay at its edge.
        actions = rule(".ai-digest > .msg-actions")
        for declaration in ("position: sticky;", "bottom: calc(-1 * 24px);", "margin: 0 calc(-1 * 15px);",
                            "padding: 4px 15px;", "background: var(--surface-subtle);", "z-index: 1;"):
            self.assertIn(declaration, actions)
        self.assertIn("flex: 0 1 auto;", rule(".to-picker"))
        self.assertIn("min-height: 1.45em;", rule(".card-error"))
        # The rule works on what follows the error, so the error comes first in the markup of each note.
        page = (WEB / "drawer.html").read_text("utf-8")
        notes = re.findall(r'<div class="field-note[^"]*">\s*<(\w+) class="([^"]*)"', page)
        self.assertEqual(notes, [("div", "sheet-error is-hidden-el")] * 4)

    def test_the_group_list_scrolls_in_itself_and_the_add_button_stays_out_of_it(self):
        # T39: past its height the group list scrolls by itself (a low window keeps what is below it), and reaching
        # either end does not take the sidebar along; "+ Add" comes after it, outside the scrolling.
        css = sheet("dotbridge.css")
        found = re.search(r"\n#group-nav-list \{([^}]*)\}", css)
        self.assertIsNotNone(found)
        for declaration in ("max-height: min(440px, 40vh);", "overflow-y: auto;", "overscroll-behavior: contain;",
                            "overflow-x: hidden;"):
            self.assertIn(declaration, found[1])
        # Its box reaches as far out as what its rows draw outside themselves, so that nothing is cut: to the left
        # the dot and the lines of a selected row, to the right a row's more button and its focus ring.
        self.assertIn("margin: -3px -8px -3px -20px;", found[1])   # the sheet as resolved (tests.ui_css)
        self.assertIn("padding: 3px 8px 3px 20px;", found[1])
        page = (WEB / "drawer.html").read_text("utf-8")
        listed = re.search(r'<div class="nav-list" id="group-nav-list"></div>(.*?)</section>', page, re.S)
        self.assertIn('id="open-add-group-btn"', listed[1])

    def test_a_screen_reader_hears_every_failure(self):
        page = (WEB / "drawer.html").read_text("utf-8")
        errors = re.findall(r'<div class="sheet-error[^>]*>', page)
        self.assertEqual(len(errors), 13)
        for tag in errors:
            self.assertIn(' role="alert"', tag)
        for name in ("drawer.html", "chat.html"):
            self.assertIn('id="toast" role="status" aria-live="polite"', (WEB / name).read_text("utf-8"))


CHAT = r"""
const letter = (filename, over) => Object.assign({filename, folder: "inbox", key: "inbox/" + filename, blob: "b" + filename,
  sender: "ann", to: ["me"], type: "提问", title: "Title " + filename, summary: "Text of " + filename,
  time: "2026-01-01T00:00:00Z", unread: false, starred: false}, over);
const chat = {ok: true, group: "o/g", label: "G", me: "me", sha: "s1", members: ["me", "ann", "bob"],
  messages: [letter("1.md"), letter("2.md", {pending: true, unread: true, seen: true, queue_key: "q2", risk_level: "low", handoff_ready: true}),
             letter("3.md")],
  warnings: [{group: "o/g", sha: "abc", title: "A change", files: [{path: "a.py", status: "M"}, {path: "b.py", status: "A"}]}]};
const card = (api, search) => openPage("chat.html", {search: search || "", api: Object.assign({
  client_handshake: () => ({ok: true, language: "en"}), client_chat_target: () => ({ok: true, group: "o/g", chat_open: true}),
  chat_data: () => copy(chat), get_state: () => ({ok: true, language: "en"}), client_theme: () => "light",
  client_chat_focus: () => ({ok: true}), client_body: () => ({ok: true, body: [{type: "paragraph", text: "Full text"}]})}, api || {})});
const cards = () => $("chat-feed").children;
const open = async (page, title) => {
  page.fire(all(".msg-title").find(el => text(el) === title), "click");
  await page.settle();
};
"""


# A layout for the feed: cards 100 high, 400 when open (openHeight) and 250 for a change, one under the other with no
# gaps, in a window 500 high. scrollTo and scrollTop move them, within what there is to scroll.
LAYOUT = r"""
const feed = $("chat-feed"), VIEW = 500, scrolled = [];
let openHeight = 400;
const heightOf = el => el.classList.contains("warning-card") ? 250 : el.querySelector(".ai-digest") ? openHeight : 100;
const end = () => Math.max(0, feed.children.reduce((sum, el) => sum + heightOf(el), 0) - VIEW);
let at = 0;
Object.defineProperty(feed, "scrollTop", {get: () => Math.min(at, end()), set: value => { at = Math.max(0, Math.min(value, end())); }});
Object.defineProperty(feed, "scrollHeight", {get: () => end() + VIEW});
feed.clientHeight = VIEW;
feed.scrollTo = ({top}) => { scrolled.push(top); feed.scrollTop = top; };
const box = (top, height) => ({top, bottom: top + height, height, left: 0, right: 0, width: 0});
feed.getBoundingClientRect = () => box(0, VIEW);
Object.getPrototypeOf(feed).getBoundingClientRect = function () {
  const list = feed.children, i = list.indexOf(this);
  return i === -1 ? box(0, 0) : box(list.slice(0, i).reduce((sum, el) => sum + heightOf(el), 0) - feed.scrollTop, heightOf(this));
};
const topOf = el => el.getBoundingClientRect().top;
"""


CLOSING = SIDEBAR + r"""
const shown = () => $("close-ask-backdrop").classList.contains("is-open");
const labels = () => [text($("close-ask-title")), text($("close-ask-tray-btn")), text($("close-ask-quit-btn"))];
const onPlatform = platform => Object.defineProperty(globalThis, "navigator",
  {value: {platform, userAgent: platform}, configurable: true, writable: true});
// A backend that closes as the user has chosen, or asks.
const closing = (start, extra) => {
  const calls = [], state = {chosen: start};
  const api = Object.assign({
    client_drawer_close(action) {
      calls.push(action);
      if (action) state.chosen = action;
      return {ok: true, action: state.chosen || "ask"};
    },
    set_close_action(action) { state.chosen = action; calls.push("set " + action); return {ok: true}; },
    get_settings: () => Object.assign(copy(settings), {close_action: state.chosen})
  }, extra || {});
  return {api, calls, state};
};
"""


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class ClosingTests(PageTest):
    def test_the_first_close_asks_and_each_answer_is_sent_once(self):
        self.node(CLOSING + r"""
run(async () => {
  for (const [button, action] of [["close-ask-tray-btn", "tray"], ["close-ask-quit-btn", "quit"]]) {
    const back = closing(null);
    const page = sidebar(back.api);
    await page.ready;
    global.requestAnimationFrame = fn => { fn(); return 1; };
    const click = async id => { page.fire($(id), "click"); await page.settle(); page.runTimers(); };
    assert.equal(shown(), false);
    for (const cancel of [() => page.fire(document, "keydown", {key: "Escape"}), () => page.fire($("close-ask-cancel-btn"), "click")]) {
      $("drawer-close-btn").focus();
      await click("drawer-close-btn");
      assert.deepEqual([shown(), back.calls.splice(0)], [true, [undefined]]);
      assert.ok(document.activeElement === $("close-ask-tray-btn"));      // Enter: into the tray
      await click("drawer-close-btn");                                   // the top bar is still in reach
      assert.deepEqual([shown(), back.calls.splice(0)], [true, [undefined]]);
      cancel();
      assert.equal(shown(), false);
      assert.equal($("close-ask-backdrop").getAttribute("aria-hidden"), "true");
      assert.ok(document.activeElement === $("drawer-close-btn"));
      assert.deepEqual([back.calls, back.state.chosen, toast()], [[], null, ""]);
    }
    await click("drawer-close-btn");
    back.calls.splice(0);
    const press = id => { if (!$(id).disabled) page.fire($(id), "click"); };
    press(button);
    press(button);                                                       // twice in a row
    press("close-ask-quit-btn");
    await page.settle();
    assert.deepEqual([back.calls.splice(0), shown(), toast()], [[action], false, ""]);
    await click("drawer-close-btn");                                     // chosen: not asked again
    assert.deepEqual([back.calls, shown()], [[undefined], false]);
    await page.settle();
  }
});
""")

    def test_closed_from_outside_the_page_it_asks_too_unless_it_cannot_tell_the_answer(self):
        self.node(CLOSING + r"""
run(async () => {
  let page = sidebar(closing(null).api);
  await page.ready;
  assert.equal(window.DotBridgeV2.askClose(), true);
  assert.equal(shown(), true);
  assert.equal(window.DotBridgeV2.askClose(), true);                     // Alt+F4 once more
  window.DotBridgeV2.dismiss();                                          // put away in some other way
  assert.equal(shown(), false);
  page = openPage("drawer.html", {});
  window.pywebview = {api: {}};                                          // in the app, without its backend
  assert.equal(window.DotBridgeV2.askClose(), false);
  assert.equal(shown(), false);
});
""")

    def test_it_lies_over_what_is_open_and_leaves_it_there(self):
        self.node(CLOSING + r"""
run(async () => {
  const page = sidebar(closing(null).api, "?open=settings");
  await page.ready;
  await page.settle();
  const settingsOpen = () => $("settings-card").classList.contains("is-open");
  assert.equal(settingsOpen(), true);
  page.fire($("drawer-close-btn"), "click");
  await page.settle();
  page.runTimers();
  assert.deepEqual([shown(), settingsOpen()], [true, true]);
  page.fire(document, "keydown", {key: "Escape"});
  assert.deepEqual([shown(), settingsOpen()], [false, true]);            // only the card
});
""")
        css = sheet("dotbridge.css")
        self.assertIn(".close-ask-backdrop {\n  z-index: 200;", css)
        # Enter goes to the main button only if that has the focus, and what is hidden cannot take it: the card and the
        # two other questions are visible from their first frame, and only fade in.
        opened, = re.findall(r"^\.upgrade-confirm-backdrop\.is-open \{([^}]*)\}", css, re.M)
        self.assertIn("visibility: visible;", opened)
        self.assertEqual(re.findall(r"transition: ([^;]*);", opened), ["opacity 0.18s ease"])

    def test_tab_stays_on_the_card_and_a_toast_leaves_its_buttons_free(self):
        self.node(CLOSING + r"""
run(async () => {
  const page = sidebar(closing(null).api, "?open=settings");
  await page.ready;
  await page.settle();
  page.fire($("drawer-close-btn"), "click");
  await page.settle();
  page.runTimers();
  const tab = (from, shiftKey) => {
    $(from).focus();
    page.fire(document, "keydown", {key: "Tab", shiftKey});
    return document.activeElement.id;
  };
  assert.equal(tab("close-ask-tray-btn", false), "close-ask-cancel-btn");
  assert.equal(tab("close-ask-cancel-btn", true), "close-ask-tray-btn");
  assert.equal(tab("drawer-close-btn", false), "close-ask-cancel-btn");   // from behind it
  const anchors = [];
  window.DotBridgeData.placeToast = (el, given) => anchors.push(given);
  window.pywebview.api.client_drawer_close = () => ({ok: false, error: "no"});
  page.fire($("close-ask-tray-btn"), "click");
  await page.settle();
  assert.equal(toast(), "no");
  assert.ok(anchors.length && anchors.every(given => given.length === 1 &&
    given[0] === one("#close-ask-dialog .remark-actions")));
});
""")

    def test_a_close_that_fails_says_so_and_can_be_tried_again(self):
        self.node(CLOSING + r"""
run(async () => {
  const back = closing(null);
  const page = sidebar(back.api);
  await page.ready;
  page.fire($("drawer-close-btn"), "click");
  await page.settle();
  const api = window.pywebview.api, good = api.client_drawer_close;
  api.client_drawer_close = () => ({ok: false, error: "The tray could not be started"});
  page.fire($("close-ask-tray-btn"), "click");
  await page.settle();
  assert.deepEqual([shown(), toast(), $("close-ask-tray-btn").disabled], [true, "The tray could not be started", false]);
  api.client_drawer_close = good;
  page.fire($("close-ask-tray-btn"), "click");
  await page.settle();
  assert.deepEqual([shown(), back.state.chosen], [false, "tray"]);
});
""")

    def test_the_setting_shows_the_tray_until_something_is_chosen(self):
        self.node(CLOSING + r"""
run(async () => {
  for (const [start, expected] of [[null, "tray"], ["tray", "tray"], ["quit", "quit"]]) {
    const back = closing(start);
    const page = sidebar(back.api, "?open=settings");
    await page.ready;
    await page.settle();
    assert.equal($("setting-close").value, expected);
    assert.deepEqual([...$("setting-close").children].map(text), ["Minimize to tray", "Quit app"]);
    const other = expected === "tray" ? "quit" : "tray";
    $("setting-close").value = other;
    page.fire($("setting-close"), "change");
    await page.settle();
    assert.deepEqual([back.calls, toast(), $("setting-close").value], [["set " + other], "", other]);
    window.pywebview.api.set_close_action = () => ({ok: false, error: "Settings are locked"});
    $("setting-close").value = expected;
    page.fire($("setting-close"), "change");
    await page.settle();
    assert.deepEqual([toast(), $("setting-close").value], ["Settings are locked", other]);
  }
});
""")

    def test_a_mac_has_a_menu_bar_and_every_language_its_words(self):
        self.node(CLOSING + r"""
run(async () => {
  const where = {zh: ["托盘", "菜单栏"], en: ["tray", "menu bar"], ja: ["トレイ", "メニューバー"]};
  for (const [mac, platform] of ["Win32", "MacIntel"].entries()) {
    onPlatform(platform);
    const page = sidebar(closing(null).api, "?open=settings");
    await page.ready;
    await page.settle();
    for (const lang of ["zh", "ja", "en"]) {
      DotBridgeI18n.setLang(lang);
      const said = [labels()[1], text($("close-ask-desc")), text($("setting-close").children[0]), text($("setting-tray-hint"))];
      said.forEach(words => {
        assert.ok(words.toLowerCase().includes(where[lang][mac]), words);
        assert.ok(!words.toLowerCase().includes(where[lang][1 - mac]), words);
      });
      assert.equal(labels()[0], text(one('label[for="setting-close"]')));  // the card and the setting say the same
      assert.equal(labels()[2], text($("setting-close").children[1]));
    }
    await page.settle();
  }
});
""")


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class ChatInPlaceTests(PageTest):
    def test_the_title_tells_two_groups_named_alike_apart(self):
        # T13: chat_data's shown_name ("name · key" when another group has a name alike) is the card's title; the label
        # alone when there is none. The tooltip keeps "label (key)".
        self.node(CHAT + r"""
chat.shown_name = "G · o/g";
run(async () => {
  const page = card();
  await page.ready;
  await page.settle();
  assert.deepEqual([text($("chat-title")), $("chat-title").title], ["G · o/g", "G (o/g)"]);
  delete chat.shown_name;
  const plain = card();
  await plain.ready;
  await plain.settle();
  assert.equal(text($("chat-title")), "G");
});
""")

    def test_returned_handoff_is_explained_and_readable(self):
        self.node(CHAT + r"""
Object.assign(chat.messages[1], {awaiting_read: true, delivery_failed: "read", outbox_id: "t2",
  last_error: "offline", receipt_replaceable: true});
const page = card({});
run(async () => {
  await page.ready;
  await page.settle();
  await open(page, "Title 2.md");
  assert.ok(text(one(".msg-record-status")).includes("Handed off · Awaiting read confirmation"));
  assert.ok(all(".msg-actions button").some(b => text(b) === "Mark as read"));
});
""")

    def test_cancel_handoff_offers_read_on_the_open_card(self):
        self.node(CHAT + r"""
chat.messages[1] = letter("2.md", {read_pending: true, read_by_me: true, outbox_id: "t2", attempts: 1});
const page = card({client_cancel_outbox: () => {
  chat.messages[1] = letter("2.md", {pending: true, unread: true, seen: true, queue_key: "q2", awaiting_read: true});
  return {ok: true, results: [{outcome: "cancelled"}], groups: ["o/g"]};
}});
run(async () => {
  await page.ready;
  await page.settle();
  await open(page, "Title 2.md");
  page.fire(all(".msg-record-link").find(b => text(b) === "Cancel"), "click");
  await page.settle();
  assert.ok(text(one(".msg-record-status")).includes("Handed off · Awaiting read confirmation"));
  assert.ok(all(".msg-actions button").some(b => text(b) === "Mark as read" && !b.disabled));
});
""")

    def test_handoff_goes_directly_and_read_receipts_have_no_countdown(self):
        self.node(CHAT + r"""
const calls = [];
chat.messages[0].handoffs = [{outcome: "legacy", label: "Old target"}];
const page = card({handoff: key => {
  calls.push(key);
  chat.messages[1].awaiting_read = true;
  return {ok: true, message: "Done"};
}});
run(async () => {
  await page.ready;
  await page.settle();
  await open(page, "Title 1.md");
  assert.ok(!one(".msg-handoff") && !all(".msg-actions button").some(b => text(b).includes("Hand off")));
  await open(page, "Title 2.md");
  page.fire(all(".msg-actions .btn-soft").find(el => text(el) === "Hand off to AI"), "click");
  await page.settle();
  assert.deepEqual(calls, ["q2"]);
  assert.ok(text(one(".msg-record-status")).includes("Handed off · Awaiting read confirmation"));
  const repeat = all(".msg-actions .btn-soft").find(el => text(el) === "Hand off to AI");
  assert.ok(!repeat.disabled);
  page.fire(repeat, "click");
  await page.settle();
  assert.deepEqual(calls, ["q2", "q2"]);
  assert.ok(!one("[data-undo-until]") && !one(".msg-handoff"));
});
""")

    def test_a_star_is_set_on_the_spot_and_taken_back_when_it_fails(self):
        self.node(CHAT + r"""
let answer = defer();
const asked = [];
const page = card({star_topic: (_group, name, on) => { asked.push([name, on]); return answer.promise; }});
run(async () => {
  await page.ready;
  await page.settle();
  const before = cards(), star = before[1].querySelector(".star-btn");
  const look = () => [star.getAttribute("aria-pressed"), star.classList.contains("is-starred"), star.title];
  const off = ["false", false, star.title];
  page.fire(star, "click");
  assert.deepEqual(look().slice(0, 2), ["true", true]);               // before the backend answers
  chat.messages[2].title = "Renamed";
  await window.DotBridgeV2.refresh();                                  // a snapshot from before the click
  await page.settle();
  assert.equal(look()[0], "true");
  chat.messages[0].starred = true;
  answer.resolve({ok: true, starred: true});
  await page.settle();
  assert.ok(same(cards(), before) && star.isConnected, "a card was drawn again for a star");
  assert.deepEqual([look()[0], toast()], ["true", ""]);
  answer = defer();
  page.fire(star, "click");
  assert.deepEqual(look(), off);
  answer.resolve({ok: false, error: "Settings are locked"});
  await page.settle();
  assert.deepEqual([look()[0], toast()], ["true", "Settings are locked"]);
  assert.deepEqual(asked, [["1.md", true], ["1.md", false]]);
});
""")

    def test_the_cards_of_the_open_group_stay_through_clicks_and_refreshes(self):
        self.node(CHAT + r"""
let marked = defer(), acked = defer();
const page = card({mark_read: () => marked.promise, ack: () => acked.promise});
run(async () => {
  await page.ready;
  await page.settle();
  const before = cards(), [warning, first, second] = before;
  assert.equal(before.length, 4);
  const entered = warning.className;
  await open(page, "Title 1.md");
  await open(page, "Title 2.md");
  assert.ok(same(cards(), before));
  assert.equal(all(".ai-digest").length, 1);
  const digest = second.querySelector(".ai-digest"), body = second.querySelector(".msg-full-body");
  assert.equal(text(body), "Full text");
  // Another letter changes: the open one is not touched, its text keeps a selection.
  chat.messages[2].title = "Renamed";
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.ok(second.querySelector(".ai-digest") === digest && digest.querySelector(".msg-full-body") === body);
  assert.equal(text(cards()[3].querySelector(".msg-title")), "Renamed");
  // Read: nothing is said, the actions go grey where they are, and the card is the same one.
  const actions = () => second.querySelectorAll(".msg-actions .btn-soft").map(el => [text(el), el.disabled]);
  assert.deepEqual(actions(), [["Mark as read", false], ["Hand off to AI", false], ["Ignore", false], ["Add reply", false]]);
  page.fire(second.querySelector(".msg-actions .btn-soft"), "click");
  Object.assign(chat.messages[1], {pending: false, unread: false, read_by_me: true, queue_key: null, handoff_ready: undefined, reply_count: 1});
  marked.resolve({ok: true});
  await page.settle();
  assert.ok(same(cards(), before));
  assert.deepEqual(actions(), [["Mark as read", true], ["Hand off to AI", true], ["Ignore", true], ["Add reply", true]]);
  assert.equal(toast(), "");
  await open(page, "Title 2.md");                                      // closed and opened again: they are gone
  await open(page, "Title 2.md");
  assert.deepEqual(actions(), [["Mark as unread", false]]);             // read on the remote: unread here, at most
  // The change is being approved, then it is not: the same card, with no second entrance.
  page.fire(warning.querySelector(".warning-ack-btn"), "click");
  const approve = () => [text(warning.querySelector(".warning-ack-btn")), warning.querySelector(".warning-ack-btn").disabled];
  assert.ok(cards()[0] === warning);
  assert.deepEqual(approve(), ["Approve", true]);
  acked.resolve({ok: false, error: "Scan again"});
  await page.settle();
  assert.ok(cards()[0] === warning);
  assert.deepEqual(approve(), ["Approve", false]);
  assert.deepEqual([warning.className, toast()], [entered, "Scan again"]);
});
""")

    def test_marked_as_new_it_stays_new_while_the_letter_stays_open(self):
        # The refreshes that follow do not see it again (the card is open); opened again, it is seen.
        self.node(CHAT + r"""
const seen = [];
const page = card({client_mark_seen: (_group, name) => { seen.push(name); chat.messages[1].seen = true; return {ok: true}; },
                   client_mark_unseen: () => { chat.messages[1].seen = false; return {ok: true, groups: ["o/g"]}; }});
run(async () => {
  await page.ready;
  await page.settle();
  await open(page, "Title 2.md");                                      // seen already: nothing to say
  const second = cards()[2], link = () => second.querySelector(".msg-record-status .msg-record-link");
  assert.deepEqual([text(link()), link().disabled, seen], ["Mark as new", false, []]);
  page.fire(link(), "click");
  await page.settle();
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.deepEqual(seen, []);
  assert.ok(second.querySelector('.pill-new[data-new-for="2.md"]'), "New is back");
  assert.deepEqual([text(link()), link().disabled], ["Mark as new", true]);   // done: grey in its place
  await open(page, "Title 2.md");                                      // closed: still new
  assert.deepEqual(seen, []);
  await open(page, "Title 2.md");
  assert.deepEqual(seen, ["2.md"]);
});
""")

    def test_unread_here_or_unignored_while_open_nothing_joins_the_card(self):
        # It waits again: the title row says so, and its other actions are there once it is opened again.
        self.node(CHAT + r"""
chat.messages[0] = letter("1.md", {read_by_me: true, handled: {status: "marked_read", at: 1767315600}});
chat.messages[2] = letter("3.md", {unread: true, seen: true, handled: {status: "ignored", at: 1767315600}});
const page = card({
  client_mark_unread: () => { Object.assign(chat.messages[0], {pending: true, queue_key: "q1", handled: undefined,
                                                                local_unread: {at: 1767315700}}); return {ok: true, groups: ["o/g"]}; },
  client_unignore: () => { Object.assign(chat.messages[2], {pending: true, queue_key: "q3", handled: undefined});
                           return {ok: true, groups: ["o/g"]}; }});
const actions = c => c.querySelectorAll(".msg-actions .btn-soft").map(el => [text(el), el.disabled]);
const lines = c => c.querySelectorAll(".msg-handoff").length;
run(async () => {
  await page.ready;
  await page.settle();
  for (const [title, label, before, after, badge] of [
      ["Title 1.md", "Mark as unread", [["Add reply", false], ["Mark as unread", false]],
       [["Add reply", false], ["Mark as unread", true]], "Unread on this device"],
      ["Title 3.md", "Stop ignoring", [["Mark as read", false], ["Add reply", false], ["Stop ignoring", false]],
       [["Mark as read", false], ["Add reply", false], ["Stop ignoring", true]], "To review"]]) {
    await open(page, title);
    const opened = all(".msg-card").find(c => c.querySelector(".msg-actions"));
    const count = lines(opened);
    assert.deepEqual(actions(opened), before, title);
    page.fire(opened.querySelectorAll(".msg-actions .btn-soft").find(el => text(el) === label), "click");
    await page.settle();
    assert.deepEqual([actions(opened), lines(opened)], [after, count], title);   // nothing new below or beside it
    assert.deepEqual(opened.querySelectorAll(".msg-meta .pill-new").map(text), [badge], title);
    await open(page, title);
    await open(page, title);
    const now = actions(opened).map(a => a[0]);
    assert.ok(now.includes("Ignore") && now.includes("Mark as read") && !now.includes(label), title + ": " + now);
  }
});
""")

    def test_a_receipt_that_keeps_failing_is_retried_or_taken_back_from_the_open_card(self):
        # The title row only says Syncing (it keeps its height in every language); the record has the rest.
        self.node(CHAT + r"""
chat.messages[1] = letter("2.md", {read_pending: true, read_by_me: true, outbox_id: "t1", attempts: 7,
  last_error: "offline", next_attempt: Date.now() / 1000 + 600});
const asked = [];
const page = card({
  client_retry_outbox: id => { asked.push(["retry", id]); chat.messages[1].next_attempt = 0; return {ok: true, queued: true, groups: ["o/g"]}; },
  client_cancel_outbox: ids => { asked.push(["cancel", ids]);
    return {ok: true, results: [{id: ids[0], outcome: "cancelled", group: "o/g", filename: "2.md", kind: "read"}], groups: ["o/g"]}; }});
run(async () => {
  await page.ready;
  await page.settle();
  const second = cards()[2];
  const head = () => second.querySelector(".msg-meta");
  assert.deepEqual(head().querySelectorAll("button").map(text).filter(t => t), []);   // the star has no words
  const pill = head().querySelector(".pill-read");
  assert.equal(text(pill), "Read · Syncing");
  assert.ok(pill.title.startsWith("Not pushed yet: offline · tries: 7 · next at "), pill.title);
  await open(page, "Title 2.md");
  const status = () => second.querySelector(".msg-record-status");
  const links = () => status().querySelectorAll(".msg-record-link").map(text);
  assert.ok(text(status().querySelector(".msg-record-text")).startsWith("Not pushed yet: offline · tries: 7 · next at "));
  assert.deepEqual(links(), ["Retry now", "Cancel"]);
  page.fire(status().querySelectorAll(".msg-record-link")[0], "click");
  await page.settle();
  assert.equal(text(status().querySelector(".msg-record-text")), "Not pushed yet: offline · tries: 7 · retrying now");
  page.fire(status().querySelectorAll(".msg-record-link")[1], "click");
  await page.settle();
  assert.deepEqual(asked, [["retry", "t1"], ["cancel", ["t1"]]]);
  assert.equal(toast(), "");
});
""")

    def test_typing_while_undo_is_pending_keeps_both_drafts(self):
        self.node(CHAT + r"""
chat.messages.push(letter("4.md", {sender: "me", to: ["ann"], send_pending: true, outbox_id: "t4",
  undo_until: Date.now() / 1000 + 9}));
const answer = defer(), page = card({client_cancel_outbox: () => answer.promise});
run(async () => {
  await page.ready;
  await page.settle();
  page.fire(one("[data-undo-until]"), "click");
  const input = $("composer-input");
  input.value = "New text";
  page.fire(input, "input");
  chat.messages.pop();
  answer.resolve({ok: true, results: [{outcome: "cancelled", draft: {group: "o/g", to: ["ann"],
    letter_type: "闲聊", subject: "s", body: "Taken back", mention: false}}]});
  await page.settle();
  assert.equal(input.value, "New text");
  assert.match(toast(), /draft/i);
  input.value = "";
  page.fire(input, "input");
  assert.equal(input.value, "Taken back");
});
""")

    def test_a_letter_taken_back_while_another_group_is_shown_gives_its_draft_to_its_own_group(self):
        self.node(CHAT + r"""
chat.messages.push(letter("4.md", {sender: "me", to: ["ann"], send_pending: true, outbox_id: "t4",
  undo_until: Date.now() / 1000 + 9}));
const chats = {"o/g": chat, "o/h": Object.assign(copy(chat), {group: "o/h", label: "H", messages: [], warnings: []})};
let shown = "o/g";
const answer = defer();
const draft = {group: "o/g", to: ["ann"], recipients: ["ann"], letter_type: "闲聊", subject: "s", body: "Taken back",
               mention: false, reply_to: null};
const page = card({client_chat_target: () => ({ok: true, group: shown, chat_open: true}),
                   chat_data: group => copy(chats[group]), client_cancel_outbox: () => answer.promise});
const input = () => $("composer-input");
const go = async group => { shown = group; await window.DotBridgeV2.refresh(); await page.settle(); };
run(async () => {
  await page.ready;
  await page.settle();
  page.fire(one("[data-undo-until]"), "click");
  await go("o/h");
  chat.messages.pop();
  answer.resolve({ok: true, results: [{id: "t4", outcome: "cancelled", group: "o/g", filename: "4.md", kind: "compose",
                                       draft}], groups: ["o/g"]});
  await page.settle();
  assert.equal(input().value, "");                                     // not in another group's composer
  await go("o/g");
  assert.equal(input().value, "Taken back");
  await go("o/h");
  await go("o/g");
  assert.equal(input().value, "Taken back");                           // once: kept as the group's own draft
});
""")

    def test_mark_as_read_can_be_pressed_again_after_it_failed(self):
        self.node(CHAT + r"""
const page = card({mark_read: () => ({ok: false, error: "Scan again"}), client_mark_read: () => ({ok: false, error: "Scan again"})});
run(async () => {
  await page.ready;
  await page.settle();
  await open(page, "Title 2.md");
  // Closed it is in the title row, open among the actions: never twice.
  const shown = () => all("[data-read-for]").map(el => [text(el), el.disabled]);
  for (const place of [".msg-actions", ".msg-meta"]) {
    page.fire(one(place + " [data-read-for]"), "click");
    assert.deepEqual(shown(), [["Mark as read", true]]);
    await page.settle();
    assert.deepEqual([shown(), toast()], [[["Mark as read", false]], "Scan again"]);
    await open(page, "Title 2.md");
  }
});
""")

    def test_mark_as_read_as_the_app_does_it(self):
        # The backend answers that the receipt is queued; an event with the new snapshot follows, and another one
        # when the receipt has been sent. The button keeps its words, and the title row the height it had with it.
        self.node(CHAT + r"""
const queued = {ok: true, queued: true, groups: ["o/g"]};
const page = card({mark_read: () => queued, client_mark_read: () => queued});
run(async () => {
  await page.ready;
  await page.settle();
  const second = cards()[2], pill = () => second.querySelector(".mark-read-pill");
  const title = () => second.querySelector(".msg-meta");
  const marks = () => second.querySelectorAll(".pill-new, .pill-read").map(text);
  title().getBoundingClientRect = () => ({top: 0, bottom: 44, height: 44});   // the pill pushes the tags into a second line
  $("chat-feed").clientWidth = 400;
  page.fire(pill(), "click");
  await page.settle();
  assert.deepEqual([text(pill()), pill().disabled, marks(), toast()], ["Mark as read", true, ["To review"], ""]);
  await open(page, "Title 2.md");                                      // drawn again before the event: still pressed
  assert.deepEqual(all("[data-read-for]").map(el => el.disabled), [true]);
  await open(page, "Title 2.md");
  const event = async (version, over) => {
    Object.assign(chat.messages[1], over);
    await window.DotBridgeV2.refresh({version, groups: ["o/g"], kinds: ["pending", "history"]});
    await page.settle();
  };
  await event(1, {pending: false, unread: false, queue_key: null, read_by_me: true, read_pending: true});
  assert.ok(cards()[2] === second);
  assert.deepEqual([pill(), marks(), title().style["--meta-height"]], [null, ["Read · Syncing"], "44px"]);
  await event(2, {read_pending: false});
  assert.deepEqual([marks(), title().style["--meta-height"], toast()], [["Read"], "44px", ""]);
  const resize = () => window.dispatchEvent(page.event("resize", {}));
  resize();                                                            // only higher: the cards are as wide as before
  assert.equal(title().style["--meta-height"], "44px");
  $("chat-feed").clientWidth = 700;
  resize();
  assert.equal(title().style["--meta-height"], "");
});
""")

    def test_a_kept_title_row_ends_when_a_letter_is_opened(self):
        self.node(CHAT + r"""
const page = card({mark_read: () => ({ok: true, queued: true})});
run(async () => {
  await page.ready;
  await page.settle();
  const title = () => cards()[2].querySelector(".msg-meta");
  title().getBoundingClientRect = () => ({top: 0, bottom: 44, height: 44});
  page.fire(one(".mark-read-pill"), "click");
  Object.assign(chat.messages[1], {pending: false, unread: false, queue_key: null, read_pending: true});
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.equal(title().style["--meta-height"], "44px");
  await open(page, "Title 1.md");
  assert.equal(title().style["--meta-height"], "");
});
""")

    def test_a_handoff_or_an_ignore_that_fails_is_said(self):
        self.node(CHAT + r"""
const refused = () => ({ok: false, error: ""});
const page = card({handoff: refused, ignore: refused});
run(async () => {
  await page.ready;
  await page.settle();
  await open(page, "Title 2.md");
  for (const [label, said] of [["Hand off to AI", "Could not hand off"], ["Ignore", "Could not ignore"]]) {
    page.fire(all(".msg-actions .btn-soft").find(el => text(el) === label), "click");
    await page.settle();
    assert.equal(toast(), said);
    assert.ok(one(".ai-digest") && !all(".msg-actions .btn-soft").some(el => el.disabled));
  }
});
""")

    def test_an_open_letters_buttons_come_after_its_text_with_their_records_under_them(self):
        # Mark as read, Hand off to AI, Ignore and Add reply come after the text, not between the digest and it; what
        # was done stays under them. Pressing one moves nothing else of the letter.
        self.node(CHAT + r"""
chat.messages[1].key_points = ["A point"];
run(async () => {
  for (const [lang, labels] of [["en", ["Mark as read", "Hand off to AI", "Ignore", "Add reply"]],
                                ["zh", ["标为已读", "转到 AI", "忽略", "追加回复"]],
                                ["ja", ["既読にする", "AI に引き継ぐ", "無視", "返信を追加"]]]) {
    const page = card({client_handshake: () => ({ok: true, language: lang}), get_state: () => ({ok: true, language: lang})});
    await page.ready;
    await page.settle();
    await open(page, "Title 2.md");
    const dig = one(".ai-digest");
    const kids = () => [...dig.children];
    const at = selector => kids().findIndex(el => el.matches(selector));
    const order = () => [".ai-digest-head", ".msg-full-body", ".msg-actions", ".msg-record-status"].map(at);
    const before = order();
    assert.ok(before.every(i => i >= 0), lang + ": " + before);
    assert.deepEqual([...before].sort((a, b) => a - b), before, lang);   // digest, text, buttons, records
    const row = dig.querySelector(".msg-actions");
    assert.deepEqual(row.querySelectorAll("button").map(text), labels, lang);
    const parts = kids();
    page.fire(row.querySelectorAll("button").find(b => text(b) === labels[3]), "click");   // Add reply
    await page.settle();
    assert.ok(parts.every((el, i) => kids()[i] === el), lang);          // the same parts, in their places
    assert.ok(at(".replies-wrap") > at(".msg-record-status"), lang);   // what opens comes below
    assert.ok(dig.querySelector(".msg-actions") === row, lang);
    page.close && page.close();
  }
});
""")

    def test_add_reply_brings_its_field_into_view_when_it_opens_out_of_it(self):
        # From the row kept at the feed's edge below a long text, the field opens further down: it is brought into
        # view, ready to be typed in. Opened in view, nothing moves.
        self.node(CHAT + r"""
const page = card();
run(async () => {
  await page.ready;
  await page.settle();
  const feed = $("chat-feed");
  const proto = Object.getPrototypeOf(feed);
  const rect = proto.getBoundingClientRect;
  const moved = [];
  let fieldTop = 0;
  proto.getBoundingClientRect = function () {
    if (this === feed) return {top: 0, bottom: 500, height: 500, left: 0, right: 0, width: 0};
    if (this.classList.contains("reply-inline-input")) {
      return {top: fieldTop, bottom: fieldTop + 30, height: 30, left: 0, right: 0, width: 0};
    }
    return rect.call(this);
  };
  proto.scrollIntoView = function (how) { moved.push([this.className, how]); };
  const focus = proto.focus, focused = [];
  proto.focus = function (how) { focused.push([this.className, how]); return focus.call(this, how); };
  for (const [title, top, expected] of [["Title 2.md", 900, [["reply-inline-input", {block: "nearest"}]]],
                                        ["Title 3.md", 300, []]]) {
    fieldTop = top;
    await open(page, title);
    moved.length = 0;
    page.fire(all(".msg-actions button").find(b => text(b) === "Add reply"), "click");
    await page.settle();
    assert.deepEqual(moved, expected, title);
    assert.ok(document.activeElement === one(".reply-inline-input"), title);
    // Drawn again while it has the focus (a refresh): it keeps it, and the view stays where the reader has it.
    focused.length = 0;
    fieldTop = 900;
    // A new snapshot draws the letter again; a field that looks the same is kept (with its focus), so this one is
    // made to look different: it is put in anew and given the focus again.
    one(".reply-inline-input").setAttribute("placeholder", "");
    chat.messages[0].summary += ".";
    await window.DotBridgeV2.refresh();
    await page.settle();
    assert.ok(document.activeElement === one(".reply-inline-input"), title);
    assert.ok(focused.length > 0, title);
    assert.deepEqual([moved, focused.map(f => f[1])], [expected, focused.map(() => ({preventScroll: true}))], title);
  }
});
""")

    def test_a_letter_that_is_clicked_is_brought_into_view(self):
        # It stays where it was clicked; when its end is below the feed the letters go up, but never so far that its
        # top is cut off. The text comes later and counts too, unless the reader has scrolled meanwhile.
        self.node(CHAT + r"""
let text1 = null;
const page = card({client_body: () => (text1 ? text1.promise : Promise.resolve())
  .then(() => ({ok: true, body: [{type: "paragraph", text: "Full text"}]}))});
run(async () => {
  await page.ready;
  await page.settle();
""" + LAYOUT + r"""
  const [, first, second, third] = cards();
  assert.deepEqual([end(), topOf(third)], [50, 450]);
  await open(page, "Title 1.md");                                      // 250 to 650: up by 150 and 12 to spare
  assert.equal(topOf(first), 88);
  await open(page, "Title 3.md");                                      // the one above it closes
  assert.equal(heightOf(first), 100);
  assert.ok(topOf(third) >= 12 && topOf(third) + 400 <= VIEW, String(topOf(third)));
  await open(page, "Title 3.md");                                      // closed: all that is left to scroll is gone
  assert.equal(topOf(first), 200);
  scrolled.length = 0;
  await open(page, "Title 3.md");
  await open(page, "Title 3.md");
  text1 = defer();
  page.fire(all(".msg-title").find(el => text(el) === "Title 2.md"), "click");
  await page.settle();
  const before = scrolled.length;
  assert.ok(before);
  page.fire(feed, "wheel");                                            // the reader scrolls back before the text is there
  feed.scrollTop = 0;
  text1.resolve();
  await page.settle();
  assert.deepEqual([scrolled.length, feed.scrollTop], [before, 0]);
  assert.equal(text(second.querySelector(".msg-full-body")), "Full text");
});
""")

    def test_a_letter_higher_than_the_feed_keeps_the_readers_place(self):
        # The sidebar opened it without its full text. Clicked further down, it opens where it is: its top has been
        # scrolled past. Closed from down there, what is left of it comes back into view.
        self.node(CHAT + r"""
chat.messages.push(letter("4.md"), letter("5.md"), letter("6.md"), letter("7.md"), letter("8.md"), letter("9.md"));
const page = card({client_chat_target: () => ({ok: true, group: "o/g", filename: "1.md", chat_open: true})});
run(async () => {
  await page.ready;
  await page.settle();
""" + LAYOUT + r"""
  const first = cards()[1];
  openHeight = 600;
  assert.ok(first.querySelector(".ai-digest") && !first.querySelector(".msg-full-body"));
  feed.scrollTop = 550;
  page.fire(first.querySelector(".msg-title"), "click");
  await page.settle();
  assert.ok(first.querySelector(".msg-full-body"));
  assert.deepEqual([topOf(first), scrolled], [-300, []]);
  page.fire(first.querySelector(".msg-title"), "click");
  await page.settle();
  assert.deepEqual([first.querySelector(".ai-digest"), topOf(first)], [null, 12]);
});
""")

    def test_a_clicked_letter_stays_under_the_pointer(self):
        self.node(CHAT + r"""
chat.messages.push(letter("4.md"), letter("5.md"), letter("6.md"), letter("7.md"), letter("8.md"), letter("9.md"));
const page = card();
run(async () => {
  await page.ready;
  await page.settle();
""" + LAYOUT + r"""
  await open(page, "Title 1.md");
  feed.scrollTop = 600;
  const fourth = cards()[4], before = topOf(fourth);
  assert.equal(before, 250 + 400 + 200 - 600);
  scrolled.length = 0;
  feed.scrollTo = ({top}) => { scrolled.push(top); };                   // a smooth scroll has not moved anything yet
  page.fire(fourth.querySelector(".msg-title"), "click");
  assert.equal(topOf(fourth), before);                                 // the letter above it is 300 lower now
  assert.deepEqual(scrolled.slice(-1), [feed.scrollTop + before + 400 - VIEW + 12]);
  await page.settle();
});
""")

    def test_the_next_letter_takes_the_place_of_an_approved_change(self):
        self.node(CHAT + r"""
chat.messages.push(letter("4.md"), letter("5.md"), letter("6.md"), letter("7.md"), letter("8.md"));
const page = card({ack: async () => {
  chat.warnings = [];
  await window.DotBridgeV2.refresh();                                  // the event may come before the answer
  return {ok: true};
}});
run(async () => {
  await page.ready;
  await page.settle();
""" + LAYOUT + r"""
  feed.scrollTop = 150;                                                // the button at the end of the change is in view
  const [change, next] = cards();
  assert.deepEqual([topOf(change), topOf(next)], [-150, 100]);
  page.fire(change.querySelector(".warning-ack-btn"), "click");
  await page.settle();
  assert.ok(cards()[0] === next);
  assert.equal(topOf(next), 0);                                        // not scrolled away above the feed
  assert.equal(toast(), "Repository changes approved");
});
""")

    def test_opening_a_file_of_a_change_leaves_the_others_in_place(self):
        self.node(CHAT + r"""
const page = card({get_change: () => ({ok: true, diff: "@@ -1 +1 @@\n-a\n+b", explain_status: "none"})});
run(async () => {
  await page.ready;
  await page.settle();
  const items = all(".warning-file-item"), row = items[0].querySelector(".warning-file-row");
  page.fire(row, "click");
  await page.settle();
  assert.ok(same(all(".warning-file-item"), items) && items[0].querySelector(".warning-file-row") === row);
  assert.deepEqual([row.getAttribute("aria-expanded"), items[0].classList.contains("is-open")], ["true", true]);
  assert.ok(items[0].querySelector(".warning-file-detail"));
  page.fire(row, "click");
  await page.settle();
  assert.deepEqual([row.getAttribute("aria-expanded"), items[0].querySelector(".warning-file-detail")], ["false", null]);
});
""")

    def test_a_tick_keeps_the_recipient_options(self):
        self.node(CHAT + r"""
const page = card();
run(async () => {
  await page.ready;
  await page.settle();
  page.fire($("chip-to"), "click");
  const options = all("#to-option-list .to-option");
  assert.equal(options.length, 2);
  options[0].focus();
  page.fire(options[0], "click");
  const now = all("#to-option-list .to-option");
  assert.ok(same(now, options) && document.activeElement === options[0]);
  assert.deepEqual(now.map(el => [el.getAttribute("aria-selected"), text(el.querySelector(".to-check"))]),
                   [["false", ""], ["true", "✓"]]);
  assert.ok(text($("chip-to-label")).includes("bob"));
  await page.settle();
});
""")

    def test_the_recipients_chip_has_room_for_the_names_it_may_show(self):
        self.node(CHAT + r"""
chat.members = ["me", "ann", "bob", "marisol-quintanilla"];
const page = card();
run(async () => {
  await page.ready;
  await page.settle();
  const label = $("chip-to-label"), room = () => label.getAttribute("data-widest").split("\n");
  for (const line of ["To: None selected", "To: Everyone", "To: ann", "To: marisol-quintanilla, bob", "To: marisol-quintanilla, ann"]) {
    assert.ok(room().includes(line), line + " is not in " + room().join(" | "));
  }
  page.fire($("chip-to"), "click");
  page.fire(all("#to-option-list .to-option")[0], "click");
  assert.deepEqual([text(label), $("chip-to").title], ["To: bob, marisol-quintanilla", "To: bob, marisol-quintanilla"]);
  assert.equal(text($("composer-send")), "Send");
  await page.settle();
});
""")


DEVICES = r"""
const ID = n => String(n).repeat(32);
const device = (n, name, over) => Object.assign({id: ID(n), name, system: "windows", local: false, unread: 0,
  last_activity: "2026-01-01T00:00:00Z"}, over);
const status = {ok: true, status: "active", me: ID(1), key: "me/devices", tail: "t", requests: [], notices: [], notice_ids: [],
  devices: [device(1, "Desk", {local: true}), device(2, "Laptop"), device(3, "Attic")]};
"""


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class DevicesInPlaceTests(PageTest):
    def test_the_section_is_drawn_again_only_where_something_changed(self):
        self.node(SIDEBAR + DEVICES + r"""
const page = sidebar({client_devices_status: () => copy(status), open_device_chat: () => ({ok: true})});
run(async () => {
  await page.ready;
  await page.settle();
  const list = () => all("#devices-section .device-nav-item");
  const before = list();
  assert.equal(before.length, 3);
  page.fire(one(".devices-menu-btn"), "click");
  const menu = one(".devices-menu-popover");
  assert.ok(menu && same(list(), before), "the list was drawn again for the menu");
  // The status is polled: a letter from another device comes while the menu is open.
  status.devices[2].unread = 2;
  status.notices = ["Dropped a message"];
  await window.DotBridgeV2.refresh({version: 1, groups: [], kinds: ["devices"]});
  await page.settle();
  assert.deepEqual(list().map((el, i) => el === before[i]), [true, true, false]);
  assert.ok(one(".device-notices"));
  const again = one(".devices-menu-popover");                          // the head has a badge now and is a new one
  assert.ok(again === menu || again.classList.contains("is-no-anim"));
  page.fire(one(".devices-menu-btn"), "click");
  assert.equal(one(".devices-menu-popover"), null);
  Object.assign(target, {device: ID(2), chat_open: true});
  page.fire(before[1], "click");
  await page.settle();
  assert.ok(list()[1] === before[1] && before[1].classList.contains("is-active"));
  const collapse = one(".devices-collapse-btn");
  page.fire(collapse, "click");
  assert.ok(collapse.isConnected && $("devices-section").classList.contains("is-collapsed"));
  assert.equal(collapse.getAttribute("aria-expanded"), "false");
});
""")

    def test_the_next_step_of_a_dialog_takes_the_place_of_the_last(self):
        # Renaming: no toast, the name stands in the list; an error covers the hint under the field; the second
        # dialog does not fade the page again. Removing: the list of devices stays until there is a question.
        self.node(SIDEBAR + DEVICES + r"""
const removing = defer();
const page = sidebar({client_devices_status: () => copy(status),
  client_devices_preview: action => action === "remove" ? removing.promise : {ok: true, preview_hash: "h", name: "Loft", target: {name: "Laptop"}},
  client_devices_confirm: () => { status.devices[1].name = "Loft"; return copy(status); }});
const button = label => all(".device-modal button").find(el => text(el) === label);
const manage = async () => { page.fire(one(".devices-menu-btn"), "click"); page.fire(all(".devices-menu-item")[1], "click"); await page.settle(); };
const backdrop = () => one(".device-modal-backdrop");
run(async () => {
  await page.ready;
  await page.settle();
  page.runTimers();
  await manage();
  assert.ok(!backdrop().classList.contains("is-next-step"));
  page.fire(all(".device-manage-row")[1].querySelector(".btn-soft"), "click");
  assert.ok(backdrop().classList.contains("is-next-step"));
  const input = one(".device-modal input"), note = one(".device-modal .field-note");
  assert.deepEqual(note.children.map(el => el.classList.contains("device-dialog-error")), [true, false]);
  input.value = "";
  page.fire(button("Next"), "click");
  assert.ok(text(note.children[0]) && !note.children[0].classList.contains("is-hidden-el"));
  assert.equal(note.children[0].getAttribute("role"), "alert");
  input.value = "Loft";
  const widest = button("Next").getAttribute("data-widest").split("\n");
  assert.deepEqual(widest, ["Next", "Working…"]);
  page.fire(button("Next"), "click");
  await page.settle();
  page.fire(one(".device-modal-confirm"), "click");
  await page.settle();
  assert.equal(backdrop(), null);
  assert.ok(all(".device-row-name").some(el => text(el) === "Loft"));
  assert.equal(toast(), "");
  page.runTimers();
  await manage();
  assert.ok(!backdrop().classList.contains("is-next-step"));
  const list = backdrop(), remove = all(".device-manage-row")[2].querySelector(".device-btn-danger");
  page.fire(remove, "click");
  await page.settle();
  assert.ok(backdrop() === list && remove.disabled);                   // nothing to confirm yet
  removing.resolve({ok: true, preview_hash: "h2", target: {id: ID(3), name: "Attic"}});
  await page.settle();
  assert.ok(backdrop() !== list && backdrop().classList.contains("is-next-step"));
  assert.ok(text(one(".device-modal-title")).includes("Attic"));
});
""")


if __name__ == "__main__":
    unittest.main()
