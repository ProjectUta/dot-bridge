"""A public repository on screen: the tag at the end of a group's name (sidebar row and chat title), the line under a
check before joining, on the bridge's form and preview (with the tick a push to a public repository needs), the fixed
line of a send confirmation, and the notice's kind. Node runs the real pages in tests/fake_dom.js with a fake
backend; there is no layout in the fake DOM, so the rules that keep the row's height are checked as text."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from swall import repoinfo
from tests.test_outbox import GROUP, OutboxFixture
from tests.ui_css import sheet

WEB = Path(__file__).resolve().parents[1] / "swall" / "web" / "v2"

HEAD = r"""
const assert = require("node:assert/strict");
const {openPage, run} = require("../../../tests/fake_dom.js");
const $ = id => document.getElementById(id);
const all = selector => [...document.querySelectorAll(selector)];
const text = el => (el ? el.textContent : "").replace(/\s+/g, " ").trim();
const copy = value => JSON.parse(JSON.stringify(value));
const shown = el => Boolean(el) && !el.closest(".is-hidden-el");
const switchTo = async (page, lang) => {
  const select = $("setting-language");
  select.value = lang;
  page.fire(select, "change");
  await page.settle();
};
const sidebar = api => openPage("drawer.html", {api: Object.assign({
  client_handshake: () => ({ok: true, language: "en"}),
  get_settings: () => ({ok: true, language: "en", theme: "light", options: [], backend: null}),
  drawer_data: () => ({ok: true, groups: [{group: "o/g", label: "G", me: "ann"}], pending: []}),
  set_language: () => ({ok: true, message: "ok"}), open_chat: () => ({ok: true})
}, api)});
const check = async (page, link) => {
  page.fire($("open-add-group-btn"), "click");
  await page.settle();
  $("add-group-link").value = link;
  page.fire($("add-group-check-btn"), "click");
  await page.settle();
};
"""


class WindowFieldsTests(OutboxFixture):
    """drawer_data and chat_data give each group the exposure last looked up (no network call)."""

    def test_each_group_and_its_chat_card_have_it(self):
        for answer, expected in ((None, "unknown"), ({"private": False}, "public"), ({"private": True}, "private"),
                                 ({"visibility": "internal"}, "internal")):
            with self.subTest(answer=answer):
                if answer is not None:
                    with self.store.edit() as state:
                        repoinfo.remember_repo(state, GROUP, answer)
                group, = self.api.drawer_data()["groups"]
                self.assertEqual((group["group"], group["exposure"]), (GROUP, expected))
                self.assertEqual(self.api.chat_data(GROUP)["exposure"], expected)


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class PublicOnScreenTests(unittest.TestCase):
    def node(self, script):
        result = subprocess.run(["node", "-e", HEAD + "run(async () => {\n" + script + "\n});"], cwd=WEB,
                                capture_output=True, encoding="utf-8", errors="replace", timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr[-4000:])
        return result.stdout

    def test_a_public_group_is_tagged_at_the_end_of_its_name_and_nothing_else_moves(self):
        self.node(r"""
const data = {ok: true, pending: [], groups: [
  {group: "o/a", label: "Alpha", me: "ann", exposure: "public"}, {group: "o/b", label: "Beta", me: "ann", exposure: "private"},
  {group: "o/c", label: "Gamma", me: "ann", exposure: "internal"}, {group: "o/d", label: "Delta", me: "ann", exposure: "unknown"},
  {group: "o/e", label: "Eps", me: "ann", readonly: true}]};
const page = sidebar({drawer_data: () => copy(data)});
await page.ready;
await page.settle();
const row = label => [...$("group-nav-list").children].find(r => text(r.querySelector(".nav-item-label")) === label);
const tags = label => [...row(label).querySelectorAll(".group-name-tag")];
assert.deepEqual(tags("Alpha").map(el => [el.className, text(el), el.title]),
  [["group-name-tag is-public", "Public", "Public repository: anyone can see the letters, member list and status"]]);
for (const label of ["Beta", "Gamma", "Delta", "Eps"]) assert.equal(tags(label).length, 0, label);   // only public
// The tag is in the name's own line: the label column has that one line (and the read-only line, as before).
for (const label of ["Alpha", "Beta"]) {
  const col = row(label).querySelector(".group-label-col");
  assert.deepEqual([...col.children].map(el => el.className), ["group-name-line"]);
  assert.equal(col.querySelector(".group-name-line > .nav-item-label").textContent, label);
}
assert.deepEqual([...row("Eps").querySelector(".group-label-col").children].map(el => el.className),
                 ["group-name-line", "group-sub-row"]);
assert.ok(row("Alpha").querySelector(".group-name-line > .group-name-tags > .group-name-tag"));
// Beta turns public: only that changes in what the sidebar gets, and its row shows it.
data.groups[1].exposure = "public";
await window.DotBridgeV2.refresh({version: 2, groups: null, kinds: null});
await page.settle();
assert.deepEqual(tags("Beta").map(text), ["Public"]);
assert.deepEqual([...row("Beta").querySelector(".group-label-col").children].map(el => el.className), ["group-name-line"]);
await switchTo(page, "ja");
assert.deepEqual(tags("Alpha").map(text), ["公開"]);
data.groups[0].exposure = "private";                            // back to private: the tag goes
await window.DotBridgeV2.refresh({version: 3, groups: null, kinds: null});
await page.settle();
assert.equal(tags("Alpha").length, 0);
""")

    def test_the_check_says_who_can_read_the_repository_under_its_head(self):
        self.node(r"""
let answer = null;
const page = sidebar({client_add_group_check: () => copy(answer)});
await page.ready;
const lines = () => all("#add-group-check-result .sheet-exposure").map(el => [el.className, text(el)]);
const PUBLIC = "Public repository: anyone can see the letters, member list and status, and deleting them leaves them in the history.";
const INTERNAL = "Every member of the enterprise can read this repository.";
for (const [res, expected] of [
    [{ok: true, status: "将加入", code: "ready", key: "o/n", exposure: "public"}, [["sheet-exposure is-public", PUBLIC]]],
    [{ok: true, status: "只读加入", code: "readonly", key: "o/n", reason: "没有推送权限", exposure: "public"}, [["sheet-exposure is-public", PUBLIC]]],
    [{ok: false, status: "no_bridge", code: "no_bridge", key: "o/n", can_create: true, exposure: "public"}, [["sheet-exposure is-public", PUBLIC]]],
    [{ok: true, status: "将加入", code: "ready", key: "o/n", exposure: "internal"}, [["sheet-exposure", INTERNAL]]],
    [{ok: true, status: "将加入", code: "ready", key: "o/n", exposure: "unknown"}, []],   // not said before joining
    [{ok: true, status: "将加入", code: "ready", key: "o/n", exposure: "private"}, []],
    [{ok: true, status: "将加入", code: "ready", key: "o/n"}, []]]) {
  answer = res;
  if (!$("add-group-sheet").classList.contains("is-open")) await check(page, "o/n");
  else { page.fire($("add-group-check-btn"), "click"); await page.settle(); }
  assert.deepEqual(lines(), expected, JSON.stringify(res));
  if (expected.length) {   // right under the head, before what the check says
    const line = document.querySelector("#add-group-check-result .sheet-exposure");
    const kids = line.parentNode.children;
    assert.ok(kids[kids.indexOf(line) - 1].classList.contains("sheet-result-head"));
  }
}
answer = {ok: true, status: "将加入", code: "ready", key: "o/n", exposure: "public"};
page.fire($("add-group-check-btn"), "click");
await page.settle();
await switchTo(page, "ja");
assert.deepEqual(lines(), [["sheet-exposure is-public", "公開リポジトリ：手紙、メンバーリスト、ステータスは誰でも見られ、削除しても履歴に残ります。"]]);
""")

    def test_a_bridge_to_a_public_repository_is_confirmed_only_with_its_tick(self):
        self.node(r"""
const confirmed = [];
let preview = {ok: true, key: "o/n", branch: "main", platform: "Windows", preview_hash: "h", exposure: "public",
               public_ack: true, files: {".bridge/VERSION": "2\n"}};
const page = sidebar({
  client_add_group_check: () => ({ok: false, status: "no_bridge", code: "no_bridge", can_create: true, key: "o/n", exposure: "public"}),
  client_create_bridge_preview: () => copy(preview),
  client_create_bridge_confirm: (...args) => { confirmed.push(args); return {ok: true, key: "o/n", code: "created"}; }});
await page.ready;
await check(page, "o/n");
page.fire(document.querySelector("#add-group-check-result .sheet-result-action"), "click");
await page.settle();
// The form says it too, before the preview.
assert.ok(shown($("bridge-form-exposure")));
assert.equal($("bridge-form-exposure").className, "sheet-exposure is-public");
assert.match(text($("bridge-form-exposure")), /^Public repository: anyone can see/);
page.fire($("add-group-primary-btn"), "click");
await page.settle();
const box = () => $("bridge-public-ack");
assert.ok(shown($("bridge-exposure-callout")));
assert.equal(text(document.querySelector("#bridge-exposure-callout .pill-warn")), "Public repository");
assert.equal(text(box().closest("label")), "I know this repository is public: anyone can see what is pushed");
assert.deepEqual([box().checked, $("add-group-primary-btn").disabled], [false, true]);
// Next to the grey button, why it is grey: the tick is at the top of the preview.
assert.deepEqual([...$("bridge-push-notice").children].map(text),
                 ["Tick “I know this repository is public” above to push."]);
page.fire($("add-group-primary-btn"), "click");                 // disabled: nothing goes
await page.settle();
assert.equal(confirmed.length, 0);
box().checked = true;
page.fire(box(), "change");
assert.equal($("add-group-primary-btn").disabled, false);
await switchTo(page, "ja");                                       // drawn again in the language: the tick stays
assert.deepEqual([box().checked, $("add-group-primary-btn").disabled], [true, false]);
assert.equal(text(box().closest("label")), "公開リポジトリであることを承知しています：プッシュした内容は誰でも見られます");
box().checked = false;
page.fire(box(), "change");
assert.equal($("add-group-primary-btn").disabled, true);
box().checked = true;
page.fire(box(), "change");
// Back to the form and a new preview: the tick is asked again, and the button is grey again.
page.fire($("add-group-secondary-btn"), "click");
await page.settle();
page.fire($("add-group-primary-btn"), "click");
await page.settle();
assert.deepEqual([box().checked, $("add-group-primary-btn").disabled], [false, true]);
assert.equal(confirmed.length, 0);
box().checked = true;
page.fire(box(), "change");
page.fire($("add-group-primary-btn"), "click");
await page.settle();
assert.deepEqual(confirmed, [["o/n", "h", true, null, true]]);
""")

    def test_a_bridge_preview_says_internal_and_unknown_without_a_tick(self):
        self.node(r"""
let preview = null;
const page = sidebar({
  client_add_group_check: () => ({ok: false, status: "no_bridge", code: "no_bridge", can_create: true, key: "o/n", exposure: preview.exposure}),
  client_create_bridge_preview: () => copy(preview)});
await page.ready;
for (const [exposure, line] of [["unknown", "Could not confirm whether this repository is public."],
                                ["internal", "Every member of the enterprise can read this repository."], ["private", ""]]) {
  preview = {ok: true, key: "o/n", branch: "main", platform: "Windows", preview_hash: "h", exposure, public_ack: false,
             files: {".bridge/VERSION": "2\n"}};
  if ($("add-group-sheet").classList.contains("is-open")) page.fire($("add-group-close-btn"), "click");
  await page.settle();
  await check(page, "o/n");
  page.fire(document.querySelector("#add-group-check-result .sheet-result-action"), "click");
  await page.settle();
  assert.equal(shown($("bridge-form-exposure")), exposure === "internal", exposure);   // the form: never "not known"
  page.fire($("add-group-primary-btn"), "click");
  await page.settle();
  assert.equal(text($("bridge-exposure-callout")), line, exposure);
  assert.equal(shown($("bridge-exposure-callout")), Boolean(line), exposure);
  assert.equal($("bridge-public-ack"), null);
  assert.equal($("bridge-push-notice").children.length, 0, exposure);   // nothing to tick: nothing said of it
  assert.equal($("add-group-primary-btn").disabled, false, exposure);
}
""")

    def test_the_chat_title_and_the_send_confirmation_say_it(self):
        self.node(r"""
let exposure = "public", previewed = "public";
const page = openPage("chat.html", {api: {
  client_handshake: () => ({ok: true, language: "en"}), client_chat_target: () => ({ok: true, group: "o/a", chat_open: true}),
  chat_data: () => ({ok: true, group: "o/a", label: "Alpha", me: "me", members: ["me", "ann"], messages: [], exposure}),
  get_state: () => ({ok: true, language: "en"}), client_theme: () => "light",
  client_compose_preview: () => ({ok: true, filename: "f", sha256: "s", text: "letter", warnings: [], exposure: previewed})}});
await page.ready;
await page.settle();
const tagTexts = () => [...$("chat-title-tags").querySelectorAll(".group-name-tag.is-public")].map(text);
assert.deepEqual(tagTexts(), ["Public"]);
assert.ok(shown($("chat-title-tags")));
assert.equal(text($("chat-title")), "Alpha");                     // the name keeps its own element and ellipsis
const confirm = async () => {
  $("composer-input").value = "hello";
  page.fire($("composer-send"), "click");
  await page.settle();
  const el = $("send-confirm-exposure");
  return [shown(el), el.className, text(el)];
};
assert.deepEqual(await confirm(), [true, "send-confirm-exposure is-public",
  "This repository is public: anyone can see this letter, and deleting it leaves it in the history."]);
DotBridgeI18n.setLang("ja");
await page.settle();
assert.equal(text($("send-confirm-exposure")), "このリポジトリは公開されています。この手紙は誰でも見られ、削除しても履歴に残ります。");
assert.deepEqual(tagTexts(), ["公開"]);
DotBridgeI18n.setLang("en");
await page.settle();
page.fire($("send-cancel-btn"), "click");
await page.settle();
previewed = "unknown";
assert.deepEqual(await confirm(), [true, "send-confirm-exposure", "Could not confirm whether this repository is public."]);
page.fire($("send-cancel-btn"), "click");
await page.settle();
for (const value of ["private", "internal", undefined]) {
  previewed = value;
  assert.deepEqual((await confirm()).slice(0, 2), [false, "send-confirm-exposure is-hidden-el"], String(value));
  page.fire($("send-cancel-btn"), "click");
  await page.settle();
}
exposure = "private";
await window.DotBridgeV2.refresh({version: 2, groups: null, kinds: null});
await page.settle();
assert.deepEqual([tagTexts(), shown($("chat-title-tags"))], [[], false]);
""")

    def test_the_sidebar_and_the_chat_title_have_one_builder_for_their_tags(self):
        # group_tags.js builds the tags of both: the chat card's title shows what the group's row on the sidebar
        # shows, and a tag added there later (muted) comes to both.
        markup = ('const markup = els => [...els].map(el => [el.className, text(el), el.title, '
                  'el.getAttribute("data-i18n"), el.getAttribute("data-i18n-attr")]);\n')
        drawer = self.node(markup + r"""
const page = sidebar({drawer_data: () => ({ok: true, pending: [],
  groups: [{group: "o/a", label: "Alpha", me: "ann", exposure: "public"}]})});
await page.ready;
await page.settle();
console.log("TAGS " + JSON.stringify(markup(document.querySelectorAll("#group-nav-list .group-name-tag"))));
""")
        chat = self.node(markup + r"""
const page = openPage("chat.html", {api: {
  client_handshake: () => ({ok: true, language: "en"}), client_chat_target: () => ({ok: true, group: "o/a", chat_open: true}),
  chat_data: () => ({ok: true, group: "o/a", label: "Alpha", me: "me", members: ["me", "ann"], messages: [], exposure: "public"}),
  get_state: () => ({ok: true, language: "en"}), client_theme: () => "light"}});
await page.ready;
await page.settle();
console.log("TAGS " + JSON.stringify(markup($("chat-title-tags").children)));
""")
        tags = [json.loads(line[5:]) for out in (drawer, chat) for line in out.splitlines() if line.startswith("TAGS ")]
        self.assertEqual(len(tags), 2)
        self.assertEqual(tags[0], [["group-name-tag is-public", "Public",
                                    "Public repository: anyone can see the letters, member list and status",
                                    "common.exposure_public_tag", "title:common.exposure_public_tip"]])
        self.assertEqual(tags[1], tags[0])
        # No page script builds them on its own.
        builders = [p.name for p in sorted(WEB.glob("*.js")) if '"group-name-tag ' in p.read_text("utf-8")]
        self.assertEqual(builders, ["group_tags.js"])

    def test_the_notice_of_a_repository_turned_public_has_its_kind(self):
        self.node(r"""
const page = sidebar({
  client_notices: () => ({ok: true, unread: 1, notices: [{id: "n1", key: "o/g", label: "G", kind: "repo_public",
    title: "Repository is now public", text: "o/g is now a public repository", at: 3600, read: false}]}),
  client_mark_notices_read: () => ({ok: true}), client_notice_history: () => ({ok: true, total: 0, notices: []})});
await page.ready;
page.fire($("drawer-notice-btn"), "click");
await page.settle();
const tag = document.querySelector(".notice-item .notice-kind-tag");
assert.deepEqual([tag.className, text(tag)], ["notice-kind-tag notice-kind-tag--public", "Public repository"]);
""")

    def test_an_announcement_to_a_public_repository_says_so_before_it_is_sent(self):
        # An announcement is a comment on each repository: the confirmation names the groups in a public one.
        self.node(r"""
let exposures = {"o/a": "public", "o/b": "private"};
const page = sidebar({
  client_notices: () => ({ok: true, unread: 0, notices: []}), client_mark_notices_read: () => ({ok: true}),
  client_notice_history: () => ({ok: true, total: 0, notices: []}),
  admin_groups: () => ({ok: true, groups: [{group: "o/a", label: "Alpha", admin: true},
                                           {group: "o/b", label: "Beta", admin: true}]}),
  announce_preview: (groups, text) => ({ok: true, text, preview_hash: "h".repeat(64),
    groups: groups.map(g => ({group: g, label: g === "o/a" ? "Alpha" : "Beta", preview_hash: "g", exposure: exposures[g]}))})});
await page.ready;
page.fire($("drawer-notice-btn"), "click");
await page.settle();
page.fire($("notice-announce-btn"), "click");
await page.settle();
for (const box of [...document.querySelectorAll("#notice-announce-groups input")]) {
  box.checked = true;
  page.fire(box, "change");
}
$("notice-announce-text").value = "Friday";
page.fire($("notice-announce-text"), "input");
await page.settle();
const line = () => $("notice-confirm-exposure");
const preview = async () => { page.fire($("notice-primary-btn"), "click"); await page.settle(); };
await preview();
assert.equal(text($("notice-confirm-target")), "To: Alpha, Beta");
assert.deepEqual([shown(line()), line().className, text(line())], [true, "sheet-exposure is-public",
  "In a public repository: Alpha. Anyone can see this announcement there, and deleting it leaves it in the history."]);
const kids = line().parentNode.children;                     // right under who it goes to
assert.equal(kids[kids.indexOf(line()) - 1], $("notice-confirm-target"));
await switchTo(page, "ja");
assert.equal(text(line()), "公開リポジトリにあるグループ：Alpha。このお知らせはそこでは誰でも見られ、削除しても履歴に残ります。");
await switchTo(page, "en");
page.fire($("notice-back-btn"), "click");                     // back to the text; now none is public
await page.settle();
exposures = {"o/a": "private", "o/b": "unknown"};
await preview();
assert.equal(text($("notice-confirm-target")), "To: Alpha, Beta");
assert.deepEqual([shown(line()), text(line())], [false, ""]);   // positive control: nothing said
""")

    def test_the_rules_that_keep_the_row_in_place(self):
        css = sheet("dotbridge.css")

        def rule(selector):
            found = re.search(r"(?:^|\n)" + re.escape(selector) + r" \{([^}]*)\}", css)
            self.assertIsNotNone(found, selector)
            return found[1]
        line = rule(".group-name-line")
        for declaration in ("display: flex;", "align-items: center;", "min-width: 0;"):
            self.assertIn(declaration, line)
        self.assertIn("min-width: 0;", rule(".group-name-line .nav-item-label"))   # the name takes the ellipsis
        self.assertIn("flex-shrink: 0;", rule(".group-name-tags"))
        tag = rule(".group-name-tag")
        # No taller than the name: no padding above or below, a smaller font and a tight line.
        self.assertRegex(tag, r"padding: 0 ")
        self.assertIn("line-height: 1.3;", tag)
        self.assertIn("white-space: nowrap;", tag)
        size = re.search(r"font-size: ([\d.]+)px;", tag)
        name = re.search(r"font-size: ([\d.]+)px;", rule(".nav-item"))
        self.assertLess(float(size[1]) * 1.3 + 2, float(name[1]) * 1.2)
        self.assertIn("min-width: 0;", rule(".chat-title-line .chat-title"))
