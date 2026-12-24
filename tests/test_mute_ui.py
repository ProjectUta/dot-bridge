"""The windows' side of muting a group (design §4, §5.6–5.7): the sidebar's "⋯" menu mutes or unmutes through a card
that previews the push (its lines are the backend's, in the page's language), a muted group's row carries the "Muted"
tag and no count, its reminder modes cannot be chosen; and the chat card, which takes each member's state from the
backend: a muted member is listed but not chosen by default, not part of "everyone", their read chip is grey and not
waited for, a reply to their letter goes to them (the backend's reply_default), and writing to them with an @ says they
are not @mentioned. Three languages (T40).

Node runs the real pages in tests/fake_dom.js behind a fake backend.
"""
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from tests.i18n_node import assert_switch_matches_direct

WEB = Path(__file__).resolve().parents[1] / "swall" / "web" / "v2"

HEAD = r"""
const assert = require("node:assert/strict");
const {openPage, run} = require("../../../tests/fake_dom.js");
const byId = id => document.getElementById(id);
const text = id => byId(id).textContent;
const click = async (page, el) => { page.fire(typeof el === "string" ? byId(el) : el, "click"); await page.settle(); };
const switchTo = async (page, lang) => {
  const select = byId("setting-language");
  select.value = lang;
  page.fire(select, "change");
  await page.settle();
};
const calls = [];
let previews = 0;
const LINES = {true: ["别人：…", "本机：…", "每位成员要审一次这条名单改动。"], false: ["静音期间到的信…"]};
const sidebar = (groups, more) => openPage("drawer.html", {search: "", api: Object.assign({
  client_handshake: () => ({ok: true, language: "zh"}),
  get_settings: () => ({ok: true, language: "zh", theme: "light", options: [], backend: null}),
  drawer_data: () => ({ok: true, groups, pending: []}),
  set_language: () => ({ok: true, message: "ok"}),
  client_mute_preview: (key, on, platform) => {
    calls.push(["preview", key, on, platform]);
    previews += 1;
    const cell = on ? "已静音（2026-12-20）" : (platform || "Windows");
    return {ok: true, key, on, platform: on ? null : cell, files: {".bridge/contracts.md": "…"},
            lines: LINES[on].map(line => line + " #" + previews),
            row_before: "| ann | " + (on ? "Windows" : "已静音（2026-12-20）") + " |", row_after: "| ann | " + cell + " |",
            preview_hash: "h" + previews};
  },
  client_mute_confirm: (...args) => { calls.push(["push"].concat(args)); return {ok: true, key: args[0], muted: args[1]}; }
}, more || {})});
const menu = async (page, row) => {
  page.fire(document.querySelectorAll("#group-nav-list .group-more-btn")[row || 0], "click");
  await page.settle();
  return document.querySelectorAll("#group-context-menu .group-menu-item");
};
const item = (items, label) => items.find(el => el.querySelector(".group-menu-text").textContent === label);
const lines = () => document.querySelectorAll("#mute-group-lines p").map(el => el.textContent);
"""


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class MuteSidebarTests(unittest.TestCase):
    def node(self, script):
        result = subprocess.run(["node", "-e", HEAD + script], cwd=WEB, capture_output=True, encoding="utf-8",
                                errors="replace", timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_the_menu_mutes_through_a_card(self):
        self.node(r"""
run(async () => {
  const page = sidebar([{group: "o/g", label: "观测站", me: "ann", unread: 2, new: 1, can_mute: true, mute_reason: null}]);
  await page.ready;
  // Not muted: no tag, the count shows (control).
  assert.equal(document.querySelectorAll("#group-nav-list .group-name-tag.is-silenced").length, 0);
  assert.equal(document.querySelectorAll("#group-nav-list .pill-unread").length, 1);
  let items = await menu(page);
  const labels = items.map(el => el.querySelector(".group-menu-text").textContent);
  // After "Invite members", with "Hand to AI automatically" next to it, before "Leave group"; the reminder modes can be
  // chosen.
  const at = labels.indexOf("邀请成员");
  assert.deepEqual(labels.slice(at, at + 4), ["邀请成员", "静音此群…", "自动交给 AI…", "退出群"]);
  assert.equal(document.querySelector("#group-context-menu .group-menu-section").textContent, "提醒模式");
  assert.ok(items.filter(el => el.getAttribute("role") === "menuitemradio").every(el => !el.disabled));
  await click(page, items[labels.indexOf("静音此群…")]);
  assert.ok(byId("mute-group-card").classList.contains("is-open"));
  assert.equal(text("mute-group-title"), "静音此群");
  assert.deepEqual(lines(), ["别人：… #1", "本机：… #1", "每位成员要审一次这条名单改动。 #1"]);
  assert.ok(byId("mute-group-platform-row").classList.contains("is-hidden-el"));   // only when unmuting
  // The change to push, folded as a new bridge's files.
  const row = document.querySelector("#mute-group-files .preview-file-row");
  assert.ok(row.textContent.includes("将推送的改动"));
  assert.equal(row.querySelector(".preview-file-tag").textContent, "3 B");   // the file pushed, not the two lines
  assert.deepEqual(calls, [["preview", "o/g", true, null]]);
  // A language switch asks for the lines again, in place.
  await switchTo(page, "en");
  assert.deepEqual(lines(), ["别人：… #2", "本机：… #2", "每位成员要审一次这条名单改动。 #2"]);
  assert.equal(text("mute-group-title"), "Mute this group");
  await click(page, "confirm-mute-group-btn");
  assert.deepEqual(calls[calls.length - 1], ["push", "o/g", true, "h2", null, true]);
  assert.ok(!byId("mute-group-card").classList.contains("is-open"));
  assert.equal(text("toast"), "Muted 观测站");
});
""")

    def test_a_muted_group_shows_it_and_unmutes_with_the_platform_typed(self):
        self.node(r"""
run(async () => {
  const page = sidebar([{group: "o/g", label: "观测站", me: "ann", unread: 2, new: 0, muted: true, can_mute: true,
                         band: "muted"}]);
  await page.ready;
  const tag = document.querySelector("#group-nav-list .group-name-tag.is-silenced");
  assert.equal(tag.textContent, "已静音");
  assert.equal(tag.getAttribute("title"), "你已静音本群：信照收，不提醒、不算待办");
  // No count; its place kept unseen, so that muting or unmuting moves no row below (the CSS: test below).
  const pills = document.querySelectorAll("#group-nav-list .pill-unread");
  assert.deepEqual(pills.map(el => [el.className, el.getAttribute("aria-hidden")]),
                   [["pill-unread is-placeholder", "true"]]);
  let items = await menu(page);
  // The reminder modes stay (the menu keeps its height) but none can be chosen.
  assert.equal(document.querySelector("#group-context-menu .group-menu-section").textContent, "提醒模式（已静音）");
  const radios = items.filter(el => el.getAttribute("role") === "menuitemradio");
  assert.equal(radios.length, 4);
  assert.ok(radios.every(el => el.disabled));
  await click(page, item(items, "解除静音…"));
  assert.equal(text("mute-group-title"), "解除静音");
  assert.deepEqual(lines(), ["静音期间到的信… #1"]);
  assert.ok(!byId("mute-group-platform-row").classList.contains("is-hidden-el"));
  assert.equal(byId("mute-group-platform").value, "Windows");
  // Typed another platform: previewed again with it, and that is what is pushed.
  byId("mute-group-platform").value = "Linux 笔记本";
  await click(page, "confirm-mute-group-btn");
  assert.deepEqual(calls.slice(-2), [["preview", "o/g", false, "Linux 笔记本"],
                                     ["push", "o/g", false, "h2", "Linux 笔记本", true]]);
  assert.equal(text("toast"), "已解除 观测站 的静音");
});
""")

    def test_why_a_group_cannot_be_muted_in_each_language(self):
        self.node(r"""
run(async () => {
  const page = sidebar([{group: "o/ro", label: "RO", me: "ann", readonly: true, can_mute: false, mute_reason: "readonly"},
                        {group: "o/left", label: "Left", me: "ann", can_mute: false, mute_reason: "departed"}]);
  await page.ready;
  const say = {
    zh: ["只读群不能静音（要推送名单）。想本机安静可以选免打扰，但仍会闪托盘、进待审", "你已退出该群", "静音此群…"],
    en: ["A read-only group cannot be muted (that pushes the member list). For quiet on this device choose the Quiet alert mode; the tray still blinks and letters still wait for review",
         "You have left this group", "Mute this group…"],
    ja: ["読み取り専用のグループはミュートできません（メンバーリストをプッシュするため）。この端末で静かにするには応答不可を選べますが、トレイは点滅し、手紙はレビュー待ちに入ります",
         "このグループは退出済みです", "このグループをミュート…"]};
  for (const lang of ["zh", "en", "ja"]) {
    if (lang !== "zh") await switchTo(page, lang);
    for (const [row, reason] of [[0, 0], [1, 1]]) {
      const mute = item(await menu(page, row), say[lang][2]);
      assert.ok(mute.disabled);
      assert.equal(mute.title, say[lang][reason]);
      await click(page, mute);
      assert.ok(!byId("mute-group-card").classList.contains("is-open"));
    }
  }
  assert.deepEqual(calls, []);
});
""")

    def test_the_card_switches_in_place(self):
        assert_switch_matches_direct(self, [("drawer.html", "open=mute")])

    def test_a_muted_groups_count_keeps_its_place_unseen(self):
        css = (WEB / "dotbridge.css").read_text(encoding="utf-8")
        rule = re.search(r"\.pill-unread\.is-placeholder\s*\{([^}]*)\}", css)
        self.assertEqual([line.strip() for line in rule[1].strip().splitlines()], ["visibility: hidden;"])


CHAT = r"""
const MEMBERS = [{id: "me", display_name: "me", state: "active"}, {id: "ann", display_name: "ann", state: "active"},
                 {id: "cid", display_name: "cid", state: "active"}, {id: "bob", display_name: "bob", state: "muted"}];
const INFO = MEMBERS.concat([{id: "dee", display_name: "dee", departed: true, state: "departed"},
                             {id: "eve", display_name: "eve", state: "not_joined"}]);
const LETTER = (name, from, to, extra) => Object.assign({key: "o/g/inbox/" + name, group: "o/g", filename: name,
  folder: "inbox", time: "2026-12-20T" + name.slice(9, 11) + ":" + name.slice(11, 13) + ":00", from, sender: from, to,
  type: "提问", title: name.slice(14, -3),
  summary: "", read_by: [], readers: to.filter(id => id !== "dee"), readers_total: to.length, read_by_me: false,
  unread: to.indexOf("me") !== -1, reply_default: [from], reply_all_default: [from]}, extra || {});
const MESSAGES = [
  LETTER("20261220-0900-全体.md", "ann", ["me", "cid"], {reply_all_default: ["ann", "cid"]}),
  LETTER("20261220-0910-问你.md", "bob", ["me"]),
  LETTER("20261220-0920-读了.md", "ann", ["me", "bob"], {read_by: ["me", "bob"], readers_total: 1,
                                                     muted_readers: ["bob"], read_by_me: true, unread: false}),
  LETTER("20261220-0930-走了.md", "dee", ["me", "ann"], {departed: true, readers: ["me", "ann"],
                                                     reply_default: [], reply_all_default: ["ann"]}),
  LETTER("20261220-0940-还没读.md", "ann", ["me", "bob"], {read_by: ["bob"], readers_total: 1,
                                                       muted_readers: ["bob"]}),
  LETTER("20261220-0950-静音时.md", "ann", ["me"], {seen: true, quiet: true, blob: "b5"}),
  LETTER("20261220-0955-看过.md", "ann", ["me"], {seen: true, blob: "b6"})];
const chat = () => openPage("chat.html", {api: {
  client_handshake: () => ({ok: true, language: "zh"}),
  client_chat_target: () => ({ok: true, group: "o/g", chat_open: true}),
  chat_data: group => ({ok: true, group, label: "观测站", me: "me", members: MEMBERS, member_info: INFO,
                        messages: MESSAGES, muted: false}),
  client_chat_focus: () => ({ok: true}),
  client_body: () => ({ok: true, body: [], commit: "c"}),
  client_mark_seen: () => ({ok: true}),
  client_compose_preview: (group, to, type, subject, body, mention) => ({ok: true, filename: "x.md", text: "x",
    sha256: "s", to, type, mention, warnings: [], exposure: "private"}),
  get_state: () => ({ok: true, language: "zh"}), client_theme: () => "light"}});
"""


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class MuteChatTests(unittest.TestCase):
    def node(self, script):
        result = subprocess.run(["node", "-e", HEAD + CHAT + script], cwd=WEB, capture_output=True, encoding="utf-8",
                                errors="replace", timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_a_muted_member_is_listed_not_chosen_and_not_waited_for(self):
        self.node(r"""
run(async () => {
  const page = chat();
  await page.ready;
  await page.settle();
  // "To": everyone, which leaves the muted member out; bob is listed, not chosen, with the tag.
  assert.equal(text("chip-to-label"), "发给：全体");
  await click(page, "chip-to");
  const options = document.querySelectorAll("#to-option-list .to-option");
  const by = id => options.find(el => el.getAttribute("data-recipient-id") === id);
  assert.deepEqual(options.map(el => el.getAttribute("data-recipient-id")), ["ann", "cid", "bob"]);
  assert.equal(by("bob").getAttribute("aria-selected"), "false");
  assert.equal(by("bob").querySelector(".to-option-tag").textContent, "已静音");
  assert.equal(by("ann").getAttribute("aria-selected"), "true");
  assert.equal(by("ann").querySelector(".to-option-tag"), null);
  // Chosen by hand: everyone and bob is said as names, not "everyone".
  await click(page, by("bob"));
  assert.notEqual(text("chip-to-label"), "发给：全体");
  // "→ 全体" for a letter to all but the sender and the muted one.
  const cards = document.querySelectorAll(".msg-card");
  assert.ok(cards[0].textContent.includes("→ 全体"));
  // All read by those waited for: bob's tick does not count, and he is not waited for.
  assert.ok(cards[2].querySelector(".pill-read.is-all"));
  assert.equal(cards[4].querySelector(".pill-read.is-all"), null);   // read by bob only: I am still waited for
  // Open, its read chips: bob's is grey and says "muted".
  await click(page, cards[2]);
  const chips = document.querySelectorAll(".msg-card")[2].querySelectorAll(".read-chip");
  const bob = chips.find(el => el.classList.contains("is-silenced"));
  assert.equal(bob.textContent, "bob（已静音）");
  assert.equal(chips.filter(el => el.classList.contains("is-silenced")).length, 1);
  // The member list: in the group, muted, not joined, left.
  await click(page, "chat-members");
  const rows = document.querySelectorAll("#chat-members-panel .members-panel-row");
  assert.deepEqual(rows.map(el => [el.textContent, el.className.replace("members-panel-row", "").trim()]),
                   [["我（me）", "is-me"], ["ann", ""], ["cid", ""], ["bob（已静音）", "is-silenced"],
                    ["eve（未入群）", "is-departed"], ["dee（已退出）", "is-departed"]]);
});
""")

    def test_a_letter_of_muted_days_is_never_new(self):
        self.node(r"""
run(async () => {
  const page = chat();
  await page.ready;
  await page.settle();
  const cards = () => document.querySelectorAll(".msg-card");
  const again = card => card.textContent.includes("标为未看");
  // Came while the group was muted here (quiet): unread, no New badge. Control: ann's letter, not seen, has one.
  assert.equal(cards()[5].querySelector(".pill-new"), null);
  assert.ok(cards()[0].querySelector(".pill-new"));
  // Opened: no "Mark as new" for it (it would not stay new); control: one seen before, not quiet, has it.
  await click(page, cards()[6]);
  assert.ok(again(cards()[6]));
  await click(page, cards()[6]);
  await click(page, cards()[5]);
  assert.ok(!again(cards()[5]));
});
""")

    def test_a_reply_to_a_muted_members_letter_goes_to_them_and_an_at_says_who_is_not_mentioned(self):
        self.node(r"""
run(async () => {
  const page = chat();
  await page.ready;
  await page.settle();
  // Opening bob's letter: the reply goes to him (the backend's reply_default), never to others instead.
  await click(page, document.querySelectorAll(".msg-card")[1]);
  assert.ok(text("chip-to-label").includes("bob"));
  // One who has left: no plain reply, the reply to all as the backend says it (ann), nobody else instead.
  await click(page, document.querySelectorAll(".msg-card")[1]);
  await click(page, document.querySelectorAll(".msg-card")[3]);
  assert.equal(text("chip-to-label"), "发给：ann");
  await click(page, document.querySelectorAll(".msg-card")[3]);
  await click(page, document.querySelectorAll(".msg-card")[1]);
  // A new letter to bob too, with an @: the confirmation says he is not @mentioned (he muted the group).
  await click(page, document.querySelectorAll(".msg-card")[1]);
  assert.equal(text("chip-to-label"), "发给：全体");
  await click(page, "chip-to");
  await click(page, document.querySelectorAll("#to-option-list .to-option").find(
    el => el.getAttribute("data-recipient-id") === "bob"));
  await click(page, "chip-mention");
  byId("composer-input").value = "你好";
  await click(page, "composer-send");
  const meta = text("send-confirm-meta");
  assert.ok(meta.includes("已静音，不会被 @：bob"), meta);
});
""")


if __name__ == "__main__":
    unittest.main()
