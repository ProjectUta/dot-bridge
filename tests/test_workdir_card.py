"""The sidebar's working folder card: a group's "⋯" menu, "Working folder…", for every group (read-only too).

Node runs the real sidebar page in tests/fake_dom.js, with the preview data of mock.js or a fake backend. The card
shows the folder linked now (or that there is none), links a folder typed or picked with the system's picker,
changes it and unlinks it. Done, it shows the new state in place and says nothing more; a failure is said under the
field and what was typed stays. Its words follow the interface language, also when switched while it is open.
"""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from tests.ui_css import sheet
from tests.i18n_node import assert_switch_matches_direct

WEB = Path(__file__).resolve().parents[1] / "swall" / "web" / "v2"
CJK = re.compile("[\u3040-\u30ff\u3400-\u9fff\uff00-\uffef]")

HEAD = r"""
const assert = require("node:assert/strict");
const {openPage, run, visibleTexts} = require("../../../tests/fake_dom.js");
const defer = () => { let resolve; const promise = new Promise(r => { resolve = r; }); return {promise, resolve}; };
const byId = id => document.getElementById(id);
const text = id => byId(id).textContent;
const shown = id => !byId(id).closest(".is-hidden-el");
const type = (page, value) => { byId("workdir-input").value = value; page.fire(byId("workdir-input"), "input"); };
const menuItems = () => byId("group-context-menu").querySelectorAll(".group-menu-item");
// The "⋯" button of the group row that shows this name, then the menu item with this text.
async function openFromMenu(page, name, item) {
  const row = document.querySelectorAll(".group-row").find(r => r.textContent.includes(name));
  page.fire(row.querySelector(".group-more-btn"), "click");
  await page.settle();
  const items = menuItems().map(b => b.textContent);
  const button = menuItems().find(b => b.textContent === item);
  assert.ok(button, items.join(" | "));
  page.fire(button, "click");
  await page.settle();
  return items;
}
// What the card shows: whether it is open, the group, the folder now, Unlink offered, the buttons, the error.
const card = () => ({
  open: byId("workdir-card").classList.contains("is-open"),
  target: byId("workdir-target").textContent,
  now: text("workdir-now"),
  none: byId("workdir-now").classList.contains("is-none"),
  unlink: !byId("workdir-unlink-btn").classList.contains("is-unoffered") && !byId("workdir-unlink-btn").disabled,
  link: !byId("workdir-link-btn").disabled,
  input: byId("workdir-input").value,
  error: shown("workdir-error") ? text("workdir-error") : null
});
"""

PREVIEW = HEAD + r"""
run(async () => {
  const result = {};
  for (const lang of ["zh", "en", "ja"]) {
    const page = openPage("drawer.html", {search: "?preview=1&lang=" + lang, hash: ""});
    await page.ready;
    const item = {zh: "工作目录…", en: "Working folder…", ja: "作業フォルダー…"}[lang];
    // A writable group with a folder, one without, a read-only one: the same item, second in the menu.
    result[lang + " menu"] = (await openFromMenu(page, "月沼观测站", item)).slice(0, 2);
    result[lang + " linked"] = card();
    page.fire(byId("close-workdir-btn"), "click");
    await openFromMenu(page, "芦苇声库", item);
    result[lang + " read-only"] = card();
    // Words of the card itself (not the group's name and key, the user's): none of the Chinese ones in en or ja.
    result[lang + " words"] = [byId("workdir-card")].concat(byId("workdir-card").querySelectorAll("*"))
      .filter(el => !el.closest("#workdir-target"))
      .flatMap(el => el.childNodes.filter(n => n.nodeType === 3 && n.textContent.trim()).map(n => n.textContent.trim())
        .concat(["title", "aria-label", "placeholder"].map(a => el.getAttribute(a)).filter(Boolean)));
    // The read-only group links a folder in the preview, then it is shown; a wrong one is said under the field.
    type(page, "D:\\Projects\\other-clone");
    page.fire(byId("workdir-link-btn"), "click");
    await page.settle();
    result[lang + " mismatch"] = card();
    type(page, "D:\\Projects\\reed-songs");
    page.fire(byId("workdir-link-btn"), "click");
    await page.settle();
    result[lang + " read-only linked"] = card();
    page.fire(byId("workdir-choose-btn"), "click");
    await page.settle();
    result[lang + " picked"] = card();
    page.fire(byId("workdir-unlink-btn"), "click");
    await page.settle();
    result[lang + " unlinked"] = card();
    await page.settle();
  }
  console.log(JSON.stringify(result));
});
"""

BACKEND = HEAD + r"""
let groups = [{group: "o/g", label: "G", me: "ann", members: ["ann"]},
              {group: "o/r", label: "Reader", me: "ann", members: ["ann"], readonly: true, readonly_reason: "没有推送权限"}];
const calls = [];
let answer = null;
const reply = (...call) => { calls.push(call); return answer; };
const page = openPage("drawer.html", {search: "", api: {
  client_handshake: () => ({ok: true, language: "zh"}),
  get_settings: () => ({ok: true, language: "zh", theme: "light", options: [], backend: null}),
  drawer_data: () => ({ok: true, groups: JSON.parse(JSON.stringify(groups)), pending: []}),
  set_language: () => ({ok: true}),
  client_link_workdir: (group, folder) => reply("link", group, folder),
  client_unlink_workdir: group => reply("unlink", group),
  client_choose_workdir: start => reply("choose", start)
}});
const toast = () => byId("toast").classList.contains("is-show");
run(async () => {
  await page.ready;
  await openFromMenu(page, "G", "工作目录…");
  assert.deepEqual(card(), {open: true, target: "Go/g", now: "未关联", none: true, unlink: false, link: false,
                            input: "", error: null});
  assert.equal(document.activeElement, byId("workdir-input"));

  // Link: the buttons keep their words and wait; then the folder is shown and the field is empty again.
  type(page, "  /work/g  ");
  assert.equal(card().link, true);
  let pending = defer();
  answer = pending.promise;
  page.fire(byId("workdir-link-btn"), "click");
  await page.settle();
  assert.deepEqual([byId("workdir-link-btn").disabled, byId("workdir-choose-btn").disabled,
                    byId("workdir-input").readOnly, text("workdir-link-btn"),
                    byId("workdir-card").getAttribute("aria-busy")],
                   [true, true, true, "关联", "true"]);
  page.fire(byId("workdir-link-btn"), "click");          // a second press while it waits does nothing
  pending.resolve({ok: true, group: "o/g", workdir: "/work/g"});
  await page.settle();
  assert.deepEqual(card(), {open: true, target: "Go/g", now: "/work/g", none: false, unlink: true, link: false,
                            input: "", error: null});
  assert.equal(byId("workdir-now").title, "/work/g");
  assert.equal(byId("workdir-card").getAttribute("aria-busy"), "false");
  assert.equal(toast(), false);

  // A snapshot asked for before the link came back still has no folder: the card keeps what its own call said.
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.equal(card().now, "/work/g");

  // A failure: the backend's reason under the field, what was typed stays, the folder shown does not change.
  type(page, "/work/missing");
  answer = {ok: false, code: "workdir_invalid", error: "找不到该文件夹"};
  page.fire(byId("workdir-link-btn"), "click");
  await page.settle();
  assert.deepEqual(card(), {open: true, target: "Go/g", now: "/work/g", none: false, unlink: true, link: true,
                            input: "/work/missing", error: "找不到该文件夹"});
  assert.equal(toast(), false);
  // Typing again takes the reason away; Enter in the field links.
  type(page, "/work/other");
  assert.equal(card().error, null);
  answer = {ok: true, group: "o/g", workdir: "/work/other"};
  page.fire(byId("workdir-input"), "keydown", {key: "Enter"});
  await page.settle();
  assert.equal(card().now, "/work/other");

  // No reason from the backend: the card's own sentence.
  answer = {ok: false, error: ""};
  type(page, "/x");
  page.fire(byId("workdir-link-btn"), "click");
  await page.settle();
  assert.equal(card().error, "无法关联这个文件夹。");

  // The picker opens at the folder in the field, else at the linked one; what is picked goes into the field.
  answer = {path: "/picked"};
  page.fire(byId("workdir-choose-btn"), "click");
  await page.settle();
  assert.deepEqual([card().input, card().link, card().error], ["/picked", true, null]);
  type(page, "");
  answer = {path: null};
  page.fire(byId("workdir-choose-btn"), "click");
  await page.settle();
  assert.deepEqual([card().input, card().error], ["", null]);
  answer = {ok: false, error: "不是文件夹"};
  page.fire(byId("workdir-choose-btn"), "click");
  await page.settle();
  assert.equal(card().error, "不是文件夹");
  answer = {ok: false};
  page.fire(byId("workdir-choose-btn"), "click");
  await page.settle();
  assert.equal(card().error, "无法打开文件夹选择窗口，请直接输入路径。");

  // Unlink: the folder goes, so does the button (in its place, Link does not move). The folder unlinked is in the
  // empty field, so Link brings it back.
  pending = defer();
  answer = pending.promise;
  page.fire(byId("workdir-unlink-btn"), "click");
  await page.settle();
  assert.deepEqual([byId("workdir-unlink-btn").disabled, text("workdir-unlink-btn")], [true, "解除关联"]);
  pending.resolve({ok: true, group: "o/g", workdir: null});
  await page.settle();
  assert.deepEqual(card(), {open: true, target: "Go/g", now: "未关联", none: true, unlink: false, link: true,
                            input: "/work/other", error: null});
  assert.ok(byId("workdir-unlink-btn").classList.contains("is-unoffered"));
  assert.equal(toast(), false);
  assert.deepEqual(calls, [["link", "o/g", "/work/g"], ["link", "o/g", "/work/missing"], ["link", "o/g", "/work/other"],
                           ["link", "o/g", "/x"], ["choose", "/x"], ["choose", "/work/other"],
                           ["choose", "/work/other"], ["choose", "/work/other"], ["unlink", "o/g"]]);

  // A read-only group: the same card, and Unlink failing says so.
  page.fire(byId("close-workdir-btn"), "click");
  assert.equal(card().open, false);
  groups[1].workdir = "/work/r";
  await window.DotBridgeV2.refresh();
  await page.settle();
  await openFromMenu(page, "Reader", "工作目录…");
  assert.deepEqual([card().now, card().unlink], ["/work/r", true]);
  answer = {ok: false, error: ""};
  page.fire(byId("workdir-unlink-btn"), "click");
  await page.settle();
  assert.deepEqual([card().now, card().error], ["/work/r", "无法解除关联。"]);

  // Until the card changes it, a refresh shows a change made elsewhere; a group that is gone closes the card.
  groups[1].workdir = "/elsewhere";
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.equal(card().now, "/elsewhere");
  delete groups[1].workdir;
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.deepEqual([card().now, card().none], ["未关联", true]);
  groups = groups.slice(0, 1);
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.equal(card().open, false);

  // What the user typed before Unlink stays in the field.
  groups[0].workdir = "/work/g2";
  await window.DotBridgeV2.refresh();
  await page.settle();
  await openFromMenu(page, "G", "工作目录…");
  type(page, "/typed/next");
  answer = {ok: true, group: "o/g", workdir: null};
  page.fire(byId("workdir-unlink-btn"), "click");
  await page.settle();
  assert.deepEqual([card().now, card().input, card().link], ["未关联", "/typed/next", true]);

  // Escape closes it, as the other cards.
  page.fire(document, "keydown", {key: "Escape"});
  assert.equal(card().open, false);
});
"""

SWITCH = HEAD + r"""
const page = openPage("drawer.html", {search: "", api: {
  client_handshake: () => ({ok: true, language: "zh"}),
  get_settings: () => ({ok: true, language: "zh", theme: "light", options: [], backend: null}),
  drawer_data: () => ({ok: true, groups: [{group: "o/g", label: "G", me: "ann", members: ["ann"]}], pending: []}),
  set_language: () => ({ok: true}),
  client_link_workdir: () => ({ok: false, error: ""}),
  client_choose_workdir: () => ({ok: false})
}});
const switchTo = async lang => {
  const select = byId("setting-language");
  select.value = lang;
  page.fire(select, "change");
  await page.settle();
};
run(async () => {
  await page.ready;
  await openFromMenu(page, "G", "工作目录…");
  type(page, "/typed");
  page.fire(byId("workdir-link-btn"), "click");
  await page.settle();
  const seen = [];
  for (const lang of ["en", "ja", "zh"]) {
    await switchTo(lang);
    seen.push([text("workdir-now"), card().error, byId("workdir-input").value, text("workdir-link-btn"),
               byId("workdir-input").getAttribute("placeholder")]);
  }
  assert.equal(card().open, true);
  // The picker could not open (the backend gives no words): the card's own sentence, in the language shown.
  page.fire(byId("workdir-choose-btn"), "click");
  await page.settle();
  for (const lang of ["en", "ja", "zh"]) {
    await switchTo(lang);
    seen.push([card().error, byId("workdir-input").value]);
  }
  console.log(JSON.stringify(seen));
});
"""


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class WorkdirCardTests(unittest.TestCase):
    def node(self, script):
        result = subprocess.run(["node", "-e", script], cwd=WEB, capture_output=True, encoding="utf-8",
                                errors="replace", timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip().splitlines()[-1] if result.stdout.strip() else ""

    def test_every_group_has_the_card_in_each_language(self):
        out = json.loads(self.node(PREVIEW))
        nothing = {"zh": "未关联", "en": "Not linked", "ja": "関連付けなし"}
        for lang in ("zh", "en", "ja"):
            with self.subTest(lang=lang):
                self.assertEqual(out[lang + " menu"][1], {"zh": "工作目录…", "en": "Working folder…",
                                                          "ja": "作業フォルダー…"}[lang])
                linked = out[lang + " linked"]
                self.assertEqual((linked["open"], linked["now"], linked["none"], linked["unlink"], linked["link"]),
                                 (True, "D:\\Projects\\field-notes", False, True, False))
                self.assertEqual(linked["target"], "月沼观测站moonfen/field-notes")
                read_only = out[lang + " read-only"]
                self.assertEqual((read_only["now"], read_only["none"], read_only["unlink"], read_only["target"]),
                                 (nothing[lang], True, False, "芦苇声库demo/reed-songs"))
                self.assertEqual(out[lang + " mismatch"]["now"], nothing[lang])
                self.assertEqual(out[lang + " mismatch"]["input"], "D:\\Projects\\other-clone")
                self.assertTrue(out[lang + " mismatch"]["error"])
                self.assertEqual(out[lang + " read-only linked"]["now"], "D:\\Projects\\reed-songs")
                self.assertEqual(out[lang + " picked"]["input"], "D:\\Projects\\trail-map")
                self.assertEqual((out[lang + " unlinked"]["now"], out[lang + " unlinked"]["unlink"]),
                                 (nothing[lang], False))
                # None of the card's Chinese words are left in en or ja; en has no Chinese or Japanese at all.
                words = out[lang + " words"]
                if lang != "zh":
                    self.assertEqual(set(words) & set(out["zh words"]), {"✕"}, words)
                    self.assertNotEqual(out[lang + " mismatch"]["error"], out["zh mismatch"]["error"])
                if lang == "en":
                    self.assertEqual([w for w in words if CJK.search(w)], [], words)
                    self.assertIsNone(CJK.search(out[lang + " mismatch"]["error"]))
        self.assertIn("Choose folder…", out["en words"])
        self.assertIn("関連付けを解除", out["ja words"])
        self.assertEqual(out["en mismatch"]["error"], "The working folder's origin does not match the group.")

    def test_link_change_unlink_and_pick_with_the_backend(self):
        self.node(BACKEND)

    def test_a_switch_keeps_what_was_typed_and_redraws_the_card(self):
        seen = json.loads(self.node(SWITCH))
        self.assertEqual(seen, [
            ["Not linked", "Could not link this folder.", "/typed", "Link", "Root folder of a clone on this device"],
            ["関連付けなし", "このフォルダーを関連付けられませんでした。", "/typed", "関連付ける",
             "この端末にあるクローンのルートフォルダー"],
            ["未关联", "无法关联这个文件夹。", "/typed", "关联", "仓库在本机的克隆根目录"],
            ["Could not open the folder picker. Enter the path instead.", "/typed"],
            ["フォルダー選択ダイアログを開けませんでした。パスを直接入力してください。", "/typed"],
            ["无法打开文件夹选择窗口，请直接输入路径。", "/typed"]])

    def test_a_screen_reader_hears_the_folder_change(self):
        # Done, the card says nothing more; the folder shown changes in place and is read out without moving focus.
        page = (WEB / "drawer.html").read_text("utf-8")
        self.assertRegex(page, r'<span class="workdir-now-value is-none" id="workdir-now" aria-live="polite"')

    def test_nothing_in_the_card_moves_when_its_state_changes(self):
        # Unlink keeps its place when there is nothing to unlink, the folder takes one line whatever it is, and the
        # failure takes the place of the note under the field (its rule needs the error first in the markup).
        css = sheet("dotbridge.css")

        def rule(selector):
            found = re.search(r"(?:^|\n)" + re.escape(selector) + r" \{([^}]*)\}", css)
            self.assertIsNotNone(found, selector)
            return found[1]
        self.assertIn("visibility: hidden;", rule(".workdir-unlink-btn.is-unoffered"))
        value = rule(".workdir-now-value")
        for line in ("height: 18px;", "line-height: 18px;", "white-space: nowrap;", "text-overflow: ellipsis;"):
            self.assertIn(line, value)
        self.assertNotRegex(rule(".workdir-now-value.is-none"), r"height|margin|padding")
        page = (WEB / "drawer.html").read_text("utf-8")
        card = page[page.index('id="workdir-card"'):]
        card = card[:card.index('id="group-context-menu"')]
        self.assertRegex(card, r'<div class="field-note">\s*<div class="sheet-error is-hidden-el" id="workdir-error" '
                               r'role="alert"')

    def test_the_card_switched_reads_like_the_card_opened_in_the_language(self):
        assert_switch_matches_direct(self, [("drawer.html", "open=workdir"),
                                            ("drawer.html", "open=workdir&group=moonfen/trail-map")])


if __name__ == "__main__":
    unittest.main()
