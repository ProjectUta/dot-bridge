"""One field to give a working folder in (swall/web/v2/workdir_field.js), in the four places that ask for one: the setup
wizard, joining a group, creating a bridge and the working folder card.

Node runs the real pages in tests/fake_dom.js. "Choose folder…" puts a folder into the field and does nothing else; the
place waits while the picker is open; a picker that answers after its place has moved on goes nowhere; a folder that was
refused (by its code, groupadmin.WORKDIR_REFUSED) marks the field until it changes, any other failure does not.
"""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from swall import groupadmin, i18n

WEB = Path(__file__).resolve().parents[1] / "swall" / "web" / "v2"
LANGS = ("zh", "en", "ja")

HEAD = r"""
const assert = require("node:assert/strict");
const {openPage, run} = require("../../../tests/fake_dom.js");
const defer = () => { let resolve; const promise = new Promise(r => { resolve = r; }); return {promise, resolve}; };
const byId = id => document.getElementById(id);
const shown = id => !byId(id).closest(".is-hidden-el");
const marked = id => byId(id).getAttribute("aria-invalid");
const type = (page, id, value) => { byId(id).value = value; page.fire(byId(id), "input"); };
const click = async (page, id) => { page.fire(byId(id), "click"); await page.settle(); };
"""

SHEET = HEAD + r"""
const calls = [];
let pick = null, join = null, bridge = null, push = null;
const page = openPage("drawer.html", {search: "", api: {
  client_handshake: () => ({ok: true, language: "zh"}),
  get_settings: () => ({ok: true, language: "zh", theme: "light", options: [], backend: null}),
  drawer_data: () => ({ok: true, groups: [{group: "o/g", label: "G", me: "ann", members: ["ann"]}], pending: []}),
  set_language: () => ({ok: true}),
  client_add_group_check: link => link === "o/b"
    ? {ok: false, status: "no_bridge", code: "no_bridge", key: "o/b", branch: "main", path: "/clone/b", can_create: true,
       error: "该仓库还没有桥", workdir_candidates: [{path: "/found/b", source: "default"}]}
    : {ok: true, status: "将加入", code: "ready", key: "o/n", branch: "main", path: "/clone/n", me: "ann",
       workdir_candidates: [{path: "/found/n", source: "default"}]},
  client_choose_workdir: start => { calls.push(["choose", start]); return pick; },
  client_add_group: (...args) => { calls.push(["join"].concat(args)); return join; },
  client_create_bridge_preview: (...args) => { calls.push(["bridge"].concat(args)); return bridge; },
  client_create_bridge_confirm: (...args) => { calls.push(["push"].concat(args)); return push; }
}});
const check = async link => { byId("add-group-link").value = link; await click(page, "add-group-check-btn"); };
const choose = async (place, answer) => {
  const pending = defer();
  pick = pending.promise;
  byId(place + "-workdir-choose-btn").focus();
  await click(page, place + "-workdir-choose-btn");
  const waiting = [place + "-workdir-choose-btn", place + "-workdir", "add-group-primary-btn"].map(id => byId(id).disabled)
    .concat(byId(place + "-workdir-found").querySelector("button").disabled, byId("add-group-primary-btn").textContent);
  pending.resolve(answer);
  await page.settle();
  return waiting;
};
run(async () => {
  await page.ready;
  await click(page, "open-add-group-btn");
  await check("o/n");
  assert.ok(shown("add-group-workdir-choose-btn"));
  assert.equal(byId("add-group-workdir-choose-btn").textContent, "选择文件夹…");
  // Picked: into the field, nothing joined; while the picker was open the field and the sheet's button waited.
  assert.deepEqual(await choose("add-group", {path: "D:\\work\\n"}), [true, true, true, true, "加入"]);
  assert.deepEqual(calls, [["choose", null]]);
  assert.equal(byId("add-group-workdir").value, "D:\\work\\n");
  assert.equal(document.activeElement, byId("add-group-workdir"));
  assert.ok(!["add-group-workdir-choose-btn", "add-group-workdir", "add-group-primary-btn"].some(id => byId(id).disabled));
  // The picker opens at the folder in the field; cancelled, the field stays as it was.
  await choose("add-group", {path: null});
  assert.deepEqual(calls[1], ["choose", "D:\\work\\n"]);
  assert.equal(byId("add-group-workdir").value, "D:\\work\\n");
  // A picker that does not open is said where the sheet says its failures; the field is not marked.
  await choose("add-group", {ok: false});
  assert.ok(shown("add-join-error"));
  assert.equal(byId("add-join-error").textContent, "无法打开文件夹选择窗口，请直接输入路径。");
  assert.equal(marked("add-group-workdir"), null);
  // A folder that is refused: said there, and the field is marked until it changes.
  join = {ok: false, code: "workdir_mismatch", error: "该文件夹里是别的 Git 仓库，不是这个群的（origin 对不上）"};
  await click(page, "add-group-primary-btn");
  assert.deepEqual(calls[calls.length - 1], ["join", "o/n", "D:\\work\\n", true, "main", "将加入", "/clone/n"]);
  assert.equal(byId("add-join-error").textContent, "该文件夹里是别的 Git 仓库，不是这个群的（origin 对不上）");
  assert.equal(marked("add-group-workdir"), "true");
  type(page, "add-group-workdir", "D:\\work\\m");
  assert.deepEqual([marked("add-group-workdir"), shown("add-join-error")], [null, false]);   // the reason goes with it
  // Refused, and then the picker does not open: that takes the place of the reason, so the mark goes too.
  await click(page, "add-group-primary-btn");
  assert.equal(marked("add-group-workdir"), "true");
  await choose("add-group", {ok: false});
  assert.deepEqual([byId("add-join-error").textContent, marked("add-group-workdir")],
                   ["无法打开文件夹选择窗口，请直接输入路径。", null]);
  // Refused again, then another failure of the same folder: it is not the folder any more. Then "Use this" unmarks.
  await click(page, "add-group-primary-btn");
  join = {ok: false, code: "join_failed", error: "网络不通"};
  await click(page, "add-group-primary-btn");
  assert.deepEqual([byId("add-join-error").textContent, marked("add-group-workdir")], ["网络不通", null]);
  join = {ok: false, code: "workdir_overlap", error: "路径与其他群组的目录重叠"};
  await click(page, "add-group-primary-btn");
  assert.equal(marked("add-group-workdir"), "true");
  page.fire(byId("add-group-workdir-found").querySelector("button"), "click");
  assert.deepEqual([byId("add-group-workdir").value, marked("add-group-workdir"), shown("add-join-error")],
                   ["/found/n", null, false]);

  // The form for creating a bridge has its own, the same; its button keeps its words while the picker is open.
  await check("o/b");
  page.fire(document.querySelectorAll("#add-group-check-result .sheet-result-action")[0], "click");
  await page.settle();
  assert.ok(shown("bridge-workdir-choose-btn"));
  const words = byId("add-group-primary-btn").textContent;
  assert.deepEqual(await choose("bridge", {path: "/work/b"}), [true, true, true, true, words]);
  assert.equal(byId("bridge-workdir").value, "/work/b");
  bridge = {ok: false, code: "workdir_overlap", error: "路径与其他群组的目录重叠"};
  await click(page, "add-group-primary-btn");
  assert.equal(calls[calls.length - 1][5], "/work/b");
  assert.equal(byId("bridge-form-error").textContent, "路径与其他群组的目录重叠");
  assert.equal(marked("bridge-workdir"), "true");
  // Back at the check and in the form again: still marked, and the reason is still said beside it.
  const openForm = async () => {
    page.fire(document.querySelectorAll("#add-group-check-result .sheet-result-action")[0], "click");
    await page.settle();
  };
  await click(page, "add-group-back-btn");
  assert.equal(shown("bridge-form-error"), false);
  await openForm();
  assert.deepEqual([marked("bridge-workdir"), byId("bridge-form-error").textContent, shown("bridge-form-error")],
                   ["true", "路径与其他群组的目录重叠", true]);
  type(page, "bridge-workdir", "/work/c");
  assert.deepEqual([marked("bridge-workdir"), shown("bridge-form-error")], [null, false]);
  // Refused, put right on the disk and taken: the mark is gone when the form is there again.
  await click(page, "add-group-primary-btn");
  assert.equal(marked("bridge-workdir"), "true");
  bridge = {ok: true, key: "o/b", branch: "main", platform: "Windows", preview_hash: "h1", files: {}};
  await click(page, "add-group-primary-btn");
  await click(page, "add-group-back-btn");
  assert.deepEqual([shown("bridge-workdir"), marked("bridge-workdir"), shown("bridge-form-error")], [true, null, false]);
  // Refused only when the bridge is pushed: said over the preview's buttons, and back in the form, by the arrow or
  // the button, beside the marked field.
  await click(page, "add-group-primary-btn");
  push = {ok: false, code: "workdir_mismatch", error: "该文件夹里是别的 Git 仓库，不是这个群的（origin 对不上）"};
  await click(page, "add-group-primary-btn");
  assert.deepEqual(calls[calls.length - 1], ["push", "o/b", "h1", true, "/work/c", false]);
  assert.equal(byId("bridge-preview-error").textContent, "该文件夹里是别的 Git 仓库，不是这个群的（origin 对不上）");
  assert.deepEqual([marked("bridge-workdir"), shown("bridge-form-error")], ["true", false]);
  for (const back of ["add-group-secondary-btn", "add-group-back-btn"]) {
    await click(page, back);
    assert.deepEqual([marked("bridge-workdir"), byId("bridge-form-error").textContent, shown("bridge-form-error"),
                      shown("bridge-preview-error")], ["true", "该文件夹里是别的 Git 仓库，不是这个群的（origin 对不上）", true, false], back);
    await click(page, "add-group-primary-btn");   // the preview again, and pushed again
    await click(page, "add-group-primary-btn");
    assert.deepEqual([shown("bridge-form-error"), shown("bridge-preview-error")], [false, true], back);
  }
  await click(page, "add-group-back-btn");
  await click(page, "add-group-back-btn");
  // A new check empties both fields, marks and all.
  await check("o/n");
  assert.deepEqual([byId("add-group-workdir").value, byId("bridge-workdir").value, marked("bridge-workdir")],
                   ["", "", null]);
  // The words follow the language, in place.
  DotBridgeI18n.setLang("en");
  assert.equal(byId("add-group-workdir-choose-btn").textContent, "Choose folder…");
  assert.equal(byId("bridge-workdir-choose-btn").textContent, "Choose folder…");
  DotBridgeI18n.setLang("ja");
  assert.equal(byId("add-group-workdir-choose-btn").textContent, "フォルダーを選択…");

  // A picker that answers after the link was changed, checked anew, or the sheet was closed goes nowhere, and what
  // is there now does not wait for it.
  for (const leave of [
    async () => { type(page, "add-group-link", "o/x"); await check("o/n"); },
    async () => { await check("o/n"); },
    async () => { await click(page, "add-group-close-btn"); await click(page, "open-add-group-btn"); await check("o/n"); }
  ]) {
    const late = defer();
    pick = late.promise;
    await click(page, "add-group-workdir-choose-btn");
    assert.equal(byId("add-group-workdir-choose-btn").disabled, true);
    await leave();
    assert.ok(!byId("add-group-workdir-choose-btn").disabled && !byId("add-group-primary-btn").disabled);
    late.resolve({path: "D:\\work\\late"});
    await page.settle();
    assert.deepEqual([byId("add-group-workdir").value, byId("add-group-workdir-choose-btn").disabled], ["", false]);
  }
  // Two pickers, the older one answers first: it goes nowhere, and the newer one is still waited for and taken.
  const older = defer(), newer = defer();
  pick = older.promise;
  await click(page, "add-group-workdir-choose-btn");
  await check("o/n");
  pick = newer.promise;
  await click(page, "add-group-workdir-choose-btn");
  older.resolve({path: "D:\\work\\older"});
  await page.settle();
  assert.deepEqual([byId("add-group-workdir").value, byId("add-group-workdir-choose-btn").disabled], ["", true]);
  newer.resolve({path: "D:\\work\\newer"});
  await page.settle();
  assert.deepEqual([byId("add-group-workdir").value, byId("add-group-workdir-choose-btn").disabled],
                   ["D:\\work\\newer", false]);
  // A path that does not fit in the field is its tip; one that does has none.
  const field = byId("add-group-workdir");
  for (const [width, tip] of [[300, "D:\\work\\newer"], [100, null]]) {
    Object.assign(field, {scrollWidth: width, clientWidth: 150});
    page.fire(field, "pointerenter");
    assert.equal(field.getAttribute("title"), tip);
  }
});
"""

CARD = HEAD + r"""
let link = null, picked = {path: "/work/other"};
const calls = [];
const page = openPage("drawer.html", {search: "", api: {
  client_handshake: () => ({ok: true, language: "en"}),
  get_settings: () => ({ok: true, language: "en", theme: "light", options: [], backend: null}),
  drawer_data: () => ({ok: true, groups: [{group: "o/g", label: "G", me: "ann", members: ["ann"], workdir: "/work/g"},
                                          {group: "o/h", label: "Hotel", me: "ann", members: ["ann"], workdir: null}],
                       pending: []}),
  set_language: () => ({ok: true}),
  client_workdir_candidates: group => ({ok: true, group, candidates: [], session_hooks: true}),
  client_choose_workdir: start => { calls.push(start); return picked; },
  client_link_workdir: () => link
}});
const openCard = async label => {
  const row = document.querySelectorAll(".group-row").find(r => r.textContent.includes(label));
  page.fire(row.querySelector(".group-more-btn"), "click");
  await page.settle();
  const items = byId("group-context-menu").querySelectorAll(".group-menu-item");
  page.fire(items.find(b => b.textContent === "Working folder…"), "click");
  await page.settle();
};
run(async () => {
  await page.ready;
  await openCard("G");
  await click(page, "workdir-choose-btn");
  assert.deepEqual(calls, ["/work/g"]);
  assert.equal(byId("workdir-input").value, "/work/other");
  link = {ok: false, code: "workdir_mismatch", error: "This folder holds another Git repository, not the group's (its origin does not match)."};
  await click(page, "workdir-link-btn");
  assert.equal(byId("workdir-error").textContent, "This folder holds another Git repository, not the group's (its origin does not match).");
  assert.equal(marked("workdir-input"), "true");
  await click(page, "workdir-choose-btn");
  assert.deepEqual(calls, ["/work/g", "/work/other"]);
  assert.equal(marked("workdir-input"), null);   // a new folder in the field
  // What cannot be written into a folder is not about the folder in the field; nor is a tick that failed, which is
  // about the folder linked now.
  link = {ok: false, code: "workdir_tracked", error: "tracked"};
  await click(page, "workdir-link-btn");
  assert.deepEqual([byId("workdir-error").textContent, marked("workdir-input")], ["tracked", null]);
  link = {ok: false, code: "workdir_invalid", error: "Folder not found."};
  byId("workdir-hooks").checked = false;
  page.fire(byId("workdir-hooks"), "change");
  await page.settle();
  assert.deepEqual([byId("workdir-error").textContent, marked("workdir-input")], ["Folder not found.", null]);
  // Cancelled with the keyboard on the button: it went grey meanwhile, and has the focus again.
  byId("workdir-choose-btn").focus();
  const cancel = defer();
  picked = cancel.promise;
  await click(page, "workdir-choose-btn");
  assert.deepEqual([byId("workdir-choose-btn").disabled, byId("workdir-card").getAttribute("aria-busy"),
                    byId("workdir-link-btn").disabled, byId("workdir-hooks").disabled], [true, "true", true, true]);
  document.activeElement = document.body;   // as a browser does for a button that is greyed
  cancel.resolve({path: null});
  await page.settle();
  assert.equal(document.activeElement, byId("workdir-choose-btn"));
  // Unless the user went elsewhere meanwhile: the focus stays there.
  const moved = defer();
  picked = moved.promise;
  await click(page, "workdir-choose-btn");
  byId("workdir-input").focus();
  moved.resolve({path: null});
  await page.settle();
  assert.equal(document.activeElement, byId("workdir-input"));
  // Typing takes the reason away with the mark, here too.
  link = {ok: false, code: "workdir_mismatch", error: "This folder holds another Git repository, not the group's (its origin does not match)."};
  await click(page, "workdir-link-btn");
  assert.deepEqual([marked("workdir-input"), shown("workdir-error")], ["true", true]);
  type(page, "workdir-input", "/work/again");
  assert.deepEqual([marked("workdir-input"), shown("workdir-error"), byId("workdir-link-btn").disabled], [null, false, false]);
  // A picker that answers after its card was closed and another group's opened goes nowhere: the other card's field
  // stays empty and does not wait for it.
  const late = defer();
  picked = late.promise;
  await click(page, "workdir-choose-btn");
  await click(page, "close-workdir-btn");
  await openCard("Hotel");
  assert.equal(byId("workdir-choose-btn").disabled, false);
  late.resolve({path: "/work/picked-for-g"});
  await page.settle();
  assert.ok(byId("workdir-target").textContent.includes("Hotel"));
  assert.deepEqual([byId("workdir-input").value, byId("workdir-link-btn").disabled, byId("workdir-choose-btn").disabled],
                   ["", true, false]);
});
"""

# The wizard in the preview, whose mock.js refuses a default working folder as client_set_preferences does.
WIZARD = HEAD + r"""
const page = openPage("setup.html", {search: "?preview=1&lang=en", hash: ""});
run(async () => {
  await page.settle();
  const input = byId("pref-workdir-input");
  const save = async value => {
    input.focus();
    type(page, "pref-workdir-input", value);
    input.blur();
    page.fire(input, "change");
    await page.settle();
  };
  await save("D:\\missing\\folder");
  assert.ok(shown("pref-workdir-error"));
  assert.equal(marked("pref-workdir-input"), "true");
  type(page, "pref-workdir-input", "D:\\work");
  assert.deepEqual([marked("pref-workdir-input"), shown("pref-workdir-error")], [null, false]);
  await save("D:\\work");
  assert.deepEqual([marked("pref-workdir-input"), shown("pref-workdir-error"), input.value], [null, false, "D:\\work"]);
  // Picked: in the field, and saved as one that was typed.
  const api = window.DotBridgeData, saved = [], setPreferences = api.setPreferences;
  api.setPreferences = values => { saved.push(values); return setPreferences(values); };
  const pending = defer();
  api.setupChooseFolder = () => pending.promise;
  await click(page, "pref-workdir-choose-btn");
  assert.deepEqual([byId("pref-workdir-choose-btn").disabled, byId("pref-workdir-clear-btn").disabled,
                    byId("pref-workdir-choose-btn").getAttribute("aria-busy")], [true, true, "true"]);
  pending.resolve({path: "E:\\folders"});
  await page.settle();
  assert.deepEqual([input.value, byId("pref-workdir-choose-btn").disabled], ["E:\\folders", false]);
  assert.deepEqual(saved, [{default_workdir: "E:\\folders"}]);
  // A picker that does not open is said under the field, in the page's words.
  api.setupChooseFolder = () => Promise.resolve({ok: false});
  await click(page, "pref-workdir-choose-btn");
  assert.ok(shown("pref-workdir-picker-note"));
  assert.equal(input.value, "E:\\folders");
  assert.equal(marked("pref-workdir-input"), null);
  // Beside why a folder was refused, which stays: that note has a place of its own. No picker here: it says so.
  const failed = byId("pref-workdir-picker-note").textContent;
  await save("D:\\missing\\folder");
  api.setupChooseFolder = () => Promise.resolve({ok: false, unavailable: true});
  await click(page, "pref-workdir-choose-btn");
  assert.deepEqual([shown("pref-workdir-picker-note"), shown("pref-workdir-error"), marked("pref-workdir-input")],
                   [true, true, "true"]);
  assert.notEqual(byId("pref-workdir-picker-note").textContent, failed);
});
"""

# In the preview each kind of folder that is refused can be tried, in each place, with the backend's words.
PREVIEW = HEAD + r"""
const lang = LANG;
const page = openPage("drawer.html", {search: "?preview=1&lang=" + lang, hash: ""});
const refused = {"D:\\x\\missing": WORDS.missing, "C:\\": WORDS.wide, "C:\\Users\\alice": WORDS.wide,
                 "/Users/alice/": WORDS.wide, "/demo/moonfen/trail-map/sub": WORDS.group, "D:\\x\\other": WORDS.origin};
run(async () => {
  await page.settle();
  const api = window.DotBridgeData;
  const create = folder => api.createBridgePreview("demo/new-bridge", "Windows", false, "main", folder, null);
  for (const [folder, [code, error]] of Object.entries(refused)) {
    const want = {ok: false, code, error};
    assert.deepEqual(await api.linkWorkdir("moonfen/field-notes", folder), want, folder);
    assert.deepEqual(await api.addGroup("demo/plain-notes", folder, true, "main", null, null), want, folder);
    assert.deepEqual(await create(folder), want, folder);
  }
  // Control: a folder that nothing is wrong with is taken; the group's own folder again, too.
  assert.equal((await api.linkWorkdir("moonfen/trail-map", "/demo/moonfen/trail-map")).ok, true);
  assert.equal((await api.linkWorkdir("moonfen/field-notes", "D:\\x\\fine")).ok, true);
  assert.equal((await create("D:\\x\\bridge")).ok, true);
});
"""


class OnePlaceTests(unittest.TestCase):
    def test_the_page_marks_the_field_for_these_codes(self):
        source = (WEB / "workdir_field.js").read_text(encoding="utf-8")
        listed = re.search(r"var REFUSED = \[([^\]]*)\];", source)[1]
        self.assertEqual(set(re.findall(r'"([^"]*)"', listed)),
                         {code for code, _ in groupadmin.WORKDIR_REFUSED.values()})

    def test_the_four_places_use_the_one_field(self):
        # By text: each page attaches it, and none draws the folders found or waits for a picker of its own any more.
        drawer, setup = ((WEB / name).read_text(encoding="utf-8") for name in ("drawer.js", "setup.js"))
        self.assertEqual(drawer.count("DotBridgeWorkdirField.attach("), 2)   # the card, and joining's and the bridge's
        self.assertEqual(drawer.count("= addFlowWorkdirField("), 2)
        self.assertEqual(setup.count("DotBridgeWorkdirField.attach("), 1)
        for text in ("workdir-found-row", "workdir-found-use", "workdir_found_from_", "function chooseWorkdir",
                     'workdirChooseBtnEl.addEventListener("click"', 'WorkdirChooseBtnEl.addEventListener("click"'):
            self.assertNotIn(text, drawer + setup)
        for page, script in (("drawer.html", "drawer.js"), ("setup.html", "setup.js")):
            html = (WEB / page).read_text(encoding="utf-8")
            self.assertLess(html.index('src="workdir_field.js"'), html.index('src="%s"' % script))
        # The wizard says a failure in its hint's place, right under the field: nothing makes room for it.
        note = html[html.index('<div class="field-note setup-field-note">'):]
        self.assertEqual(re.findall(r'id="([^"]*)"', note)[:3],
                         ["pref-workdir-picker-note", "pref-workdir-error", "pref-workdir-hint"])
        self.assertIn(".setup-field-note > :not(.is-hidden-el) ~ .setup-hint {\n  visibility: hidden;",
                      (WEB / "setup.css").read_text(encoding="utf-8"))

    def test_a_refused_folder_is_seen_and_moves_nothing(self):
        # By text: the mark is only the colour of the field's border, and the scrollbar of the sheet has its place before
        # what is said under it makes it short of room.
        sheet, wizard = ((WEB / name).read_text(encoding="utf-8") for name in ("dotbridge.css", "setup.css"))
        marked = r'%s\[aria-invalid="true"\] \{\n  border-color: var\(--danger\);\n\}'
        self.assertRegex(sheet, r'\.remark-input\[aria-invalid="true"\],\n' + marked % r"\.drawer-sheet \.remark-input")
        self.assertRegex(wizard, marked % r"\.setup-input")
        self.assertIn("\n#add-group-body {\n  scrollbar-gutter: stable;\n}\n", sheet)
        self.assertIn('<div class="sheet-body" id="add-group-body">', (WEB / "drawer.html").read_text(encoding="utf-8"))


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class OneFieldTests(unittest.TestCase):
    def node(self, script):
        result = subprocess.run(["node", "-e", script], cwd=WEB, capture_output=True, encoding="utf-8",
                                errors="replace", timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_joining_and_creating_a_bridge_choose_a_folder(self):
        self.node(SHEET)

    def test_the_card_chooses_and_marks(self):
        self.node(CARD)

    def test_the_wizard_chooses_and_marks(self):
        self.node(WIZARD)

    def test_the_preview_refuses_a_folder_in_the_backends_words(self):
        for lang in LANGS:
            words = {reason: [code, i18n.diagnostic(text, lang)]
                     for reason, (code, text) in groupadmin.WORKDIR_REFUSED.items()}
            with self.subTest(lang=lang):
                self.node(PREVIEW.replace("LANG;", json.dumps(lang) + ";", 1).replace(
                    "const refused", "const WORDS = %s;\nconst refused" % json.dumps(words), 1))


if __name__ == "__main__":
    unittest.main()
