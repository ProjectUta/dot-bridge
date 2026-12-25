"""The sidebar's working folder card: a group's "⋯" menu, "Working folder…", for every group (read-only too).

Node runs the real sidebar page in tests/fake_dom.js, with the preview data of mock.js or a fake backend. The card
has the folder linked now in its field (or says there is none), links a folder typed or picked with the system's picker
or one of the folders found on this computer, changes it and unlinks it. Done, it shows the new state in place and says
nothing more; a failure is said under the field and what was typed stays. Its words follow the interface language,
also when switched while it is open.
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
# The tips of the folders found (by where they were found) and their button, in each language.
FOUND_WORDS = {
    "zh": ({"default": "在默认工作文件夹里找到", "claude": "Claude Code 打开过这个文件夹"}, "用这个"),
    "en": ({"default": "Found in the default working folder", "claude": "Claude Code has opened this folder"},
           "Use this"),
    "ja": ({"default": "デフォルト作業フォルダーで見つかりました", "claude": "Claude Code で開いたことのあるフォルダーです"},
           "これを使う"),
}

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
// What the card shows: whether it is open, the group, the folder linked now (the tip of the line that says whether one
// is), Unlink offered, the buttons, the folder in the field, the error.
const card = () => ({
  open: byId("workdir-card").classList.contains("is-open"),
  target: byId("workdir-target").textContent,
  now: byId("workdir-now").title || text("workdir-now"),
  none: byId("workdir-now").classList.contains("is-none"),
  unlink: !byId("workdir-unlink-btn").classList.contains("is-unoffered") && !byId("workdir-unlink-btn").disabled,
  link: !byId("workdir-link-btn").disabled,
  input: byId("workdir-input").value,
  error: shown("workdir-error") ? text("workdir-error") : null
});
// The folders found on this computer, under the field: each row's path, tip, button text and whether it waits.
const found = () => shown("workdir-found") ? document.querySelectorAll("#workdir-found .workdir-found-row").map(r =>
  [r.querySelector(".workdir-found-path").textContent, r.getAttribute("title"), r.querySelector("button").textContent,
   r.querySelector("button").disabled]) : [];
"""

PREVIEW = HEAD + r"""
run(async () => {
  const result = {};
  for (const lang of ["zh", "en", "ja"]) {
    const page = openPage("drawer.html", {search: "?preview=1&lang=" + lang, hash: ""});
    await page.ready;
    const item = {zh: "工作目录…", en: "Working folder…", ja: "作業フォルダー…"}[lang];
    // A writable group with a folder, one without, a read-only one: the same item, third in the menu (after Rename
    // and Group info).
    result[lang + " menu"] = (await openFromMenu(page, "月沼观测站", item)).slice(0, 3);
    result[lang + " linked"] = card();
    result[lang + " linked found"] = found();
    page.fire(byId("close-workdir-btn"), "click");
    await openFromMenu(page, "芦苇声库", item);
    result[lang + " read-only"] = card();
    result[lang + " read-only found"] = found();
    // Words of the card itself (not the group's name and key, nor folders, the user's): none of the Chinese ones in
    // en or ja.
    result[lang + " words"] = [byId("workdir-card")].concat(byId("workdir-card").querySelectorAll("*"))
      .filter(el => !el.closest("#workdir-target") && !el.closest(".workdir-found-path"))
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
    result[lang + " read-only linked found"] = found();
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

  // Link: the buttons keep their words and wait; then the folder in the field is the one linked: nothing to press.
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
                            input: "/work/g", error: null});
  assert.deepEqual([byId("workdir-now").title, text("workdir-now")], ["/work/g", "已关联"]);
  page.fire(byId("workdir-input"), "keydown", {key: "Enter"});   // Enter links nothing then either
  await page.settle();
  assert.equal(calls.length, 1);
  assert.equal(byId("workdir-card").getAttribute("aria-busy"), "false");
  assert.equal(toast(), false);

  // A snapshot asked for before the link came back still has no folder: the card keeps what its own call said.
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.equal(card().now, "/work/g");

  // A failure: the backend's reason under the field, what was typed stays, the folder shown does not change.
  type(page, "/work/missing");
  // Another folder in the field: the line over it says which one is linked still.
  assert.deepEqual([text("workdir-now"), byId("workdir-now").classList.contains("is-path")], ["/work/g", true]);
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
  assert.deepEqual([card().now, card().unlink, card().input, card().link], ["/work/r", true, "/work/r", false]);
  answer = {ok: false, error: ""};
  page.fire(byId("workdir-unlink-btn"), "click");
  await page.settle();
  assert.deepEqual([card().now, card().error], ["/work/r", "无法解除关联。"]);

  // Until the card changes it, a refresh shows a change made elsewhere; a group that is gone closes the card.
  groups[1].workdir = "/elsewhere";
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.deepEqual([card().now, card().input], ["/elsewhere", "/elsewhere"]);
  delete groups[1].workdir;
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.deepEqual([card().now, card().none, card().input], ["未关联", true, ""]);
  // What the user has put into the field meanwhile stays.
  type(page, "/mine");
  groups[1].workdir = "/elsewhere";
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.deepEqual([card().now, card().input, card().link], ["/elsewhere", "/mine", true]);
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

# The card opens with the folders found on this computer: "Use this" only fills the field, nothing moves or is said. A
# single one is in the field already; Link is still to be pressed.
FOUND = HEAD + r"""
let answer = null, folders = null;
const calls = [];
const letter = {group: "o/g", filename: "a.md", title: "Topic a", sender: "ann", queue_key: "o/g/a.md"};
const page = openPage("drawer.html", {search: "", api: {
  client_handshake: () => ({ok: true, language: "zh"}),
  get_settings: () => ({ok: true, language: "zh", theme: "light", options: [], backend: null}),
  drawer_data: () => ({ok: true, groups: [{group: "o/g", label: "G", me: "ann", members: ["ann"]}],
                       pending: [letter]}),
  set_language: () => ({ok: true}),
  client_workdir_candidates: group => {
    calls.push(["found", group]);
    return typeof folders === "function" ? folders() : folders;
  },
  client_link_workdir: (group, folder) => { calls.push(["link", group, folder]); return answer; },
  client_choose_workdir: () => ({path: "/picked/g"}),
  client_group_project_folders: () => [{group: "o/g", label: "G", path: null, linked: false, exists: false}]
}});
const toast = () => byId("toast").classList.contains("is-show");
const rows = () => document.querySelectorAll("#workdir-found .workdir-found-row");
run(async () => {
  await page.ready;
  // The card opens once they are here, with them under the field: nothing comes in after it is open.
  let pending = defer();
  folders = pending.promise;
  await openFromMenu(page, "G", "工作目录…");
  assert.equal(card().open, false);
  pending.resolve({ok: true, group: "o/g", candidates: [
    {path: "/work/g", source: "default"}, {path: "/old/g", source: "claude"}, {path: "/near/g", source: "sibling"},
    {path: "/odd/g", source: "toString"}, {source: "default"}]});
  await page.settle();
  assert.equal(card().open, true);
  assert.deepEqual(found(), [["/work/g", "在默认工作文件夹里找到", "用这个", false],
                             ["/old/g", "Claude Code 打开过这个文件夹", "用这个", false],
                             ["/near/g", "在其他群的工作目录旁边找到", "用这个", false],
                             ["/odd/g", null, "用这个", false]]);
  assert.equal(text("workdir-found-label"), "在本机找到：");
  assert.equal(document.activeElement, byId("workdir-input"));
  const button = rows()[1].querySelector("button");
  assert.equal(byId(button.getAttribute("aria-describedby")).textContent, "/old/g");
  // A path takes one line: its folder's name apart from what is in front of it (which may be cut short); the whole
  // path is its tip.
  const pathEl = rows()[1].querySelector(".workdir-found-path");
  assert.deepEqual([pathEl.title, pathEl.children.map(el => [el.className, el.textContent])],
                   ["/old/g", [["workdir-found-head", "/old/"], ["workdir-found-name", "g"]]]);

  // Use this: the path goes into the field, Link waits for the user; the rows stay as they are.
  const before = rows();
  page.fire(button, "click");
  await page.settle();
  assert.deepEqual([card().input, card().link, card().now, card().error], ["/old/g", true, "未关联", null]);
  assert.equal(document.activeElement, byId("workdir-link-btn"));
  assert.ok(rows().length === 4 && rows().every((row, i) => row === before[i]));
  assert.deepEqual(calls, [["found", "o/g"]]);
  assert.equal(toast(), false);

  // A card too short to show Link (a short window, many folders): the field takes the focus, Enter links there too;
  // neither in sight, the focus stays on the button pressed. Nothing is scrolled to.
  const box = (top, bottom) => () => ({top, bottom, left: 0, right: 0, width: 0, height: bottom - top, x: 0, y: top});
  const shaped = ["workdir-card", "workdir-link-btn", "workdir-input"];
  [[74, 614], [620, 650], [200, 230]].forEach(([top, bottom], i) => {
    byId(shaped[i]).getBoundingClientRect = box(top, bottom);
  });
  // (Elements are compared by identity: a failing deep comparison of two of them would walk the whole page.)
  page.fire(rows()[0].querySelector("button"), "click");
  assert.deepEqual([card().input, document.activeElement === byId("workdir-input")], ["/work/g", true]);
  // A folder picked with "Choose folder…" the same (the focus moves once the picker has closed).
  byId("workdir-choose-btn").focus();
  page.fire(byId("workdir-choose-btn"), "click");
  await page.settle();
  page.runTimers();
  assert.deepEqual([card().input, document.activeElement === byId("workdir-input")], ["/picked/g", true]);
  byId("workdir-input").getBoundingClientRect = box(40, 70);
  rows()[2].querySelector("button").focus();
  page.fire(rows()[2].querySelector("button"), "click");
  assert.deepEqual([card().input, document.activeElement === rows()[2].querySelector("button")], ["/near/g", true]);
  assert.equal(byId("workdir-card").scrollTop || 0, 0);
  shaped.forEach(id => { delete byId(id).getBoundingClientRect; });
  page.fire(button, "click");
  assert.deepEqual([card().input, document.activeElement === byId("workdir-link-btn")], ["/old/g", true]);

  // While Link waits, so does Use this; linked, the folder now linked has it greyed, in place.
  pending = defer();
  answer = pending.promise;
  page.fire(byId("workdir-link-btn"), "click");
  await page.settle();
  assert.deepEqual(found().map(row => row[3]), [true, true, true, true]);
  page.fire(rows()[0].querySelector("button"), "click");   // a press while it waits does nothing
  pending.resolve({ok: true, group: "o/g", workdir: "/old/g"});
  await page.settle();
  assert.deepEqual([card().now, card().input, card().link], ["/old/g", "/old/g", false]);
  assert.deepEqual(found().map(row => row[3]), [false, true, false, false]);
  assert.ok(rows().every((row, i) => row === before[i]));
  assert.deepEqual(calls, [["found", "o/g"], ["link", "o/g", "/old/g"]]);   // not asked again after the link

  // Nothing found, or they cannot be had: the card opens without the list and says nothing about it.
  for (const answerNow of [() => ({ok: true, group: "o/g", candidates: []}), () => ({ok: false, error: "x"}),
                           () => null, () => Promise.reject(new Error("x"))]) {
    page.fire(byId("close-workdir-btn"), "click");
    folders = answerNow;
    await openFromMenu(page, "G", "工作目录…");
    assert.deepEqual([card().open, shown("workdir-found"), card().error, card().input], [true, false, null, ""]);
  }

  // Something else opened before they came: the card does not open over it.
  page.fire(byId("close-workdir-btn"), "click");
  pending = defer();
  folders = pending.promise;
  await openFromMenu(page, "G", "工作目录…");
  page.fire(byId("open-add-group-btn"), "click");
  await page.settle();
  pending.resolve({ok: true, group: "o/g", candidates: [{path: "/late", source: "default"}]});
  await page.settle();
  assert.equal(card().open, false);
  assert.ok(byId("add-group-sheet").classList.contains("is-open"));
  page.fire(document, "keydown", {key: "Escape"});
  await page.settle();

  // Escape, a group's "⋯" menu (a rename starts there), a letter's menu or a dialog before they came: not over them
  // either. A dialog of the sidebar opened and closed again meanwhile counts too; one of a device or of the handoff
  // (devices.js makes it, the same kind) or an update dialog counts while it is open.
  const groupMenu = () => !byId("group-context-menu").classList.contains("is-hidden-el");
  const letterMenu = () => byId("pending-context-menu").classList.contains("is-open");
  const dialogs = () => document.querySelectorAll(".device-modal").length;
  let other = null;
  const meanwhile = {
    escape: () => page.fire(document, "keydown", {key: "Escape"}),
    "group menu": () => page.fire(document.querySelector(".group-row .group-more-btn"), "click"),
    "letter menu": () => page.fire(document.querySelector("#pending-nav-list [data-queue-key]"), "contextmenu",
                                   {clientX: 10, clientY: 10}),
    "folder card": () => page.fire(document.querySelector(".group-row .group-folder-btn"), "click"),
    "folder card closed": async () => {
      page.fire(document.querySelector(".group-row .group-folder-btn"), "click");
      await page.settle();
      page.fire(document.querySelector(".device-modal .icon-close"), "click");
    },
    "device dialog": () => {
      other = document.createElement("div");
      other.className = "device-modal-backdrop is-open";
      document.body.appendChild(other);
    },
    "update dialog": () => byId("upgrade-modal-backdrop").classList.add("is-open")
  };
  for (const [name, act] of Object.entries(meanwhile)) {
    pending = defer();
    folders = pending.promise;
    await openFromMenu(page, "G", "工作目录…");
    await act();
    await page.settle();
    pending.resolve({ok: true, group: "o/g", candidates: [{path: "/late", source: "default"}]});
    await page.settle();
    assert.deepEqual([name, card().open], [name, false]);
    page.fire(document, "keydown", {key: "Escape"});
    await page.settle();
    if (other) other.remove();
    other = null;
    byId("upgrade-modal-backdrop").classList.remove("is-open");
    assert.deepEqual([name, groupMenu(), letterMenu(), dialogs()], [name, false, false, 0]);
  }
  // Control: left alone, the card opens.
  pending = defer();
  folders = pending.promise;
  await openFromMenu(page, "G", "工作目录…");
  pending.resolve({ok: true, group: "o/g", candidates: [{path: "/late", source: "default"}]});
  await page.settle();
  assert.equal(card().open, true);
  // Only one: it is in the field, not linked; nothing was asked of the backend until Link is pressed.
  const asked = calls.filter(call => call[0] === "link").length;
  assert.deepEqual([card().input, card().now, card().link, found().length], ["/late", "未关联", true, 1]);
  assert.equal(calls.filter(call => call[0] === "link").length, asked);
  answer = {ok: true, group: "o/g", workdir: "/late"};
  page.fire(byId("workdir-link-btn"), "click");
  await page.settle();
  assert.deepEqual(calls[calls.length - 1], ["link", "o/g", "/late"]);
  assert.deepEqual([card().now, card().link], ["/late", false]);
});
"""

# The group row's folder button opens the group's folder card; its "Choose folder" (nothing linked) and "Choose
# another folder" (the folder linked is gone) go to this card, which opens with the folders found there too. So does
# the folder card on the last step of adding a group. Until they are here the folder card stays, the button pressed
# waiting; then the one takes the other's place in the same turn. Closed meanwhile, neither comes.
FOLDER_CARD = HEAD + r"""
const calls = [];
let folders = [{group: "o/g", label: "G", path: null, linked: false, exists: false}];
let answer = null;
const page = openPage("drawer.html", {search: "", api: {
  client_handshake: () => ({ok: true, language: "zh"}),
  get_settings: () => ({ok: true, language: "zh", theme: "light", options: [], backend: null}),
  drawer_data: () => ({ok: true, groups: [{group: "o/g", label: "G", me: "ann", members: ["ann"]}], pending: []}),
  set_language: () => ({ok: true}),
  client_group_project_folders: () => typeof folders === "function" ? folders() : folders,
  client_workdir_candidates: group => { calls.push(group); return answer; },
  client_add_group_check: link => ({ok: true, code: "ready", status: "将加入", key: link, branch: "main", me: "ann",
                                    path: "/data/" + link, workdir_candidates: []}),
  client_add_group: link => ({ok: true, code: "joined", key: link,
                              project_folder: {group: link, label: "N", path: null, linked: false, exists: false}})
}});
const FOUND_NOW = {ok: true, group: "o/g", candidates: [{path: "/work/g", source: "default"},
                                                         {path: "/old/g", source: "claude"}]};
const dialogs = () => document.querySelectorAll(".device-modal").length;
const choices = () => document.querySelectorAll(".device-modal .project-folder-btn");
const waiting = el => [el.disabled, el.getAttribute("aria-busy")];
const sheetOpen = () => byId("add-group-sheet").classList.contains("is-open");
run(async () => {
  await page.ready;
  // The folder card drawn again while it waits (the group's folders came back meanwhile): the button still waits.
  const listed = defer();
  folders = () => listed.promise;
  page.fire(document.querySelector(".group-row .group-folder-btn"), "click");
  await page.settle();
  let pending = defer();
  answer = pending.promise;
  const first = choices()[0];
  page.fire(first, "click");
  await page.settle();
  assert.deepEqual([dialogs(), card().open, waiting(first)], [1, false, [true, "true"]]);
  listed.resolve([{group: "o/g", label: "G", path: null, linked: false, exists: false}]);
  await page.settle();
  assert.deepEqual([choices().length, choices()[0] !== first, waiting(choices()[0])], [1, true, [true, "true"]]);
  pending.resolve(FOUND_NOW);
  await page.settle();
  assert.deepEqual([card().open, dialogs()], [true, 0]);
  page.fire(byId("close-workdir-btn"), "click");
  await page.settle();

  folders = [{group: "o/g", label: "G", path: null, linked: false, exists: false}];
  for (const [linked, buttons] of [[false, 1], [true, 3]]) {
    if (linked) folders = [{group: "o/g", label: "G", path: "/gone/g", linked: true, exists: false}];
    page.fire(document.querySelector(".group-row .group-folder-btn"), "click");
    await page.settle();
    const choose = choices();
    assert.deepEqual([linked, choose.length], [linked, buttons]);
    pending = defer();
    answer = pending.promise;
    page.fire(choose[choose.length - 1], "click");
    await page.settle();
    // Waiting: the folder card is there, its button waits (the others do not); no working folder card yet.
    assert.deepEqual([linked, dialogs(), card().open, waiting(choices()[buttons - 1])],
                     [linked, 1, false, [true, "true"]]);
    if (linked) assert.deepEqual(waiting(choices()[1]), [false, null]);
    pending.resolve(FOUND_NOW);
    await page.settle();
    assert.deepEqual([linked, card().open, dialogs()], [linked, true, 0]);
    assert.deepEqual(found(), [["/work/g", "在默认工作文件夹里找到", "用这个", false],
                               ["/old/g", "Claude Code 打开过这个文件夹", "用这个", false]]);
    assert.equal(document.activeElement, byId("workdir-input"));
    page.fire(byId("close-workdir-btn"), "click");
    await page.settle();
  }

  // Something else took the turn while it waited (a group's menu here; in a window the dialog covers the list, a call
  // from elsewhere would do the same): no card comes, the folder card stays and its button waits no more.
  folders = [{group: "o/g", label: "G", path: null, linked: false, exists: false}];
  page.fire(document.querySelector(".group-row .group-folder-btn"), "click");
  await page.settle();
  pending = defer();
  answer = pending.promise;
  page.fire(choices()[0], "click");
  await page.settle();
  page.fire(document.querySelector(".group-row .group-more-btn"), "click");
  await page.settle();
  pending.resolve(FOUND_NOW);
  await page.settle();
  assert.deepEqual([card().open, dialogs(), waiting(choices()[0])], [false, 1, [false, null]]);
  page.fire(document, "keydown", {key: "Escape"});
  page.fire(document, "keydown", {key: "Escape"});
  await page.settle();
  assert.deepEqual([dialogs(), byId("group-context-menu").classList.contains("is-hidden-el")], [0, true]);

  // The folder card closed while it waits (its close button, Cancel, around it, Escape): no card comes; open again,
  // its button no longer waits.
  const closers = {
    "close button": () => page.fire(document.querySelector(".device-modal .icon-close"), "click"),
    cancel: () => page.fire(document.querySelector(".device-modal-controls .btn-soft"), "click"),
    around: () => page.fire(document.querySelector(".device-modal-backdrop"), "click"),
    escape: () => page.fire(document, "keydown", {key: "Escape"})
  };
  for (const [name, close] of Object.entries(closers)) {
    page.fire(document.querySelector(".group-row .group-folder-btn"), "click");
    await page.settle();
    pending = defer();
    answer = pending.promise;
    page.fire(choices()[0], "click");
    await page.settle();
    close();
    await page.settle();
    assert.deepEqual([name, dialogs()], [name, 0]);
    pending.resolve(FOUND_NOW);
    await page.settle();
    assert.deepEqual([name, card().open, dialogs()], [name, false, 0]);
    page.fire(document.querySelector(".group-row .group-folder-btn"), "click");
    await page.settle();
    assert.deepEqual([name, waiting(choices()[0])], [name, [false, null]]);
    page.fire(document, "keydown", {key: "Escape"});
    await page.settle();
  }
  // Closed and opened again before they came: the new folder card's button does not wait, no card comes over it.
  page.fire(document.querySelector(".group-row .group-folder-btn"), "click");
  await page.settle();
  pending = defer();
  answer = pending.promise;
  page.fire(choices()[0], "click");
  await page.settle();
  page.fire(document.querySelector(".device-modal .icon-close"), "click");
  page.fire(document.querySelector(".group-row .group-folder-btn"), "click");
  await page.settle();
  assert.deepEqual([dialogs(), waiting(choices()[0])], [1, [false, null]]);
  pending.resolve(FOUND_NOW);
  await page.settle();
  assert.deepEqual([card().open, dialogs(), waiting(choices()[0])], [false, 1, [false, null]]);
  page.fire(document, "keydown", {key: "Escape"});
  await page.settle();
  assert.deepEqual(calls, ["o/g", "o/g", "o/g", "o/g", "o/g", "o/g", "o/g", "o/g", "o/g"]);

  // The last step of adding a group: the sheet stays, the button waits; then the card takes the sheet's place.
  const joinDone = async () => {
    page.fire(byId("open-add-group-btn"), "click");
    await page.settle();
    byId("add-group-link").value = "o/n";
    page.fire(byId("add-group-check-btn"), "click");
    await page.settle();
    page.fire(byId("add-group-primary-btn"), "click");
    await page.settle();
    return byId("add-done-folder-slot").querySelector(".project-folder-btn");
  };
  let button = await joinDone();
  pending = defer();
  answer = pending.promise;
  page.fire(button, "click");
  await page.settle();
  assert.deepEqual([sheetOpen(), card().open, waiting(button)], [true, false, [true, "true"]]);
  pending.resolve({ok: true, group: "o/n", candidates: [{path: "/work/n", source: "default"}]});
  await page.settle();
  assert.deepEqual([sheetOpen(), card().open, found().map(row => row[0])], [false, true, ["/work/n"]]);
  page.fire(byId("close-workdir-btn"), "click");
  await page.settle();
  // Done pressed while it waits: the sheet goes, no card comes.
  button = await joinDone();
  pending = defer();
  answer = pending.promise;
  page.fire(button, "click");
  await page.settle();
  page.fire(byId("add-group-secondary-btn"), "click");
  await page.settle();
  pending.resolve({ok: true, group: "o/n", candidates: []});
  await page.settle();
  assert.deepEqual([sheetOpen(), card().open], [false, false]);
});
"""

SWITCH = HEAD + r"""
const page = openPage("drawer.html", {search: "", api: {
  client_handshake: () => ({ok: true, language: "zh"}),
  get_settings: () => ({ok: true, language: "zh", theme: "light", options: [], backend: null}),
  drawer_data: () => ({ok: true, groups: [{group: "o/g", label: "G", me: "ann", members: ["ann"]}], pending: []}),
  set_language: () => ({ok: true}),
  client_link_workdir: () => ({ok: false, error: ""}),
  client_choose_workdir: () => ({ok: false}),
  client_workdir_candidates: () => ({ok: true, group: "o/g", candidates: [{path: "/w", source: "claude"}]})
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
    seen.push([card().now, card().error, byId("workdir-input").value, text("workdir-link-btn"),
               byId("workdir-input").getAttribute("placeholder"), text("workdir-found-label")].concat(found()));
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

HOOKS = HEAD + r"""
// The reminder's tick: what the backend says when the card opens; with a folder linked it changes the folder at
// once, with none it goes with Link; a change that fails does not happen; the tick waits while a call is out.
let groups = [{group: "o/g", label: "G", me: "ann", members: ["ann"]}];
const calls = [];
let answer = null, hooks = false;
const reply = (...call) => { calls.push(call); return answer; };
const page = openPage("drawer.html", {search: "", api: {
  client_handshake: () => ({ok: true, language: "zh"}),
  get_settings: () => ({ok: true, language: "zh", theme: "light", options: [], backend: null}),
  drawer_data: () => ({ok: true, groups: JSON.parse(JSON.stringify(groups)), pending: []}),
  client_workdir_candidates: group => (hooks === null ? {ok: false, error: "x"}
                                       : {ok: true, group, candidates: [], session_hooks: hooks}),
  client_link_workdir: (group, folder, confirmed, session) => reply("link", group, folder, session)
}});
const tick = () => byId("workdir-hooks");
run(async () => {
  await page.ready;
  await openFromMenu(page, "G", "工作目录…");
  assert.equal(tick().closest("label").textContent.trim(), "在这个文件夹的 Claude Code 会话开头提醒信件");
  assert.equal(tick().checked, false);
  tick().checked = true;
  page.fire(tick(), "change");
  await page.settle();
  assert.deepEqual(calls, []);               // nothing linked: it goes with Link
  type(page, "/work/g");
  let pending = defer();
  answer = pending.promise;
  page.fire(byId("workdir-link-btn"), "click");
  await page.settle();
  assert.equal(tick().disabled, true);
  pending.resolve({ok: true, group: "o/g", workdir: "/work/g", session_hooks: true});
  await page.settle();
  assert.deepEqual([tick().checked, tick().disabled, card().now], [true, false, "/work/g"]);

  // Linked: unticking takes it out at once (the folder linked again, without it).
  answer = {ok: true, group: "o/g", workdir: "/work/g", session_hooks: false};
  tick().checked = false;
  page.fire(tick(), "change");
  await page.settle();
  assert.deepEqual([tick().checked, card().now, card().error], [false, "/work/g", null]);
  // Ticking it where Git tracks the settings: the reason under the field, the tick as it was.
  answer = {ok: false, code: "workdir_tracked", error: "Git 已跟踪该文件夹的 .claude/settings.local.json"};
  tick().checked = true;
  page.fire(tick(), "change");
  await page.settle();
  assert.deepEqual([tick().checked, card().error], [false, "Git 已跟踪该文件夹的 .claude/settings.local.json"]);
  // No reason from the backend: the card's own sentence.
  answer = {ok: false, error: ""};
  tick().checked = true;
  page.fire(tick(), "change");
  await page.settle();
  assert.deepEqual([tick().checked, card().error], [false, "无法更改信件提醒。"]);
  assert.deepEqual(calls, [["link", "o/g", "/work/g", true], ["link", "o/g", "/work/g", false],
                           ["link", "o/g", "/work/g", true], ["link", "o/g", "/work/g", true]]);

  // Opened again: as the backend has it; when it cannot say, not ticked (nothing is written unless asked).
  page.fire(byId("close-workdir-btn"), "click");
  hooks = true;
  await openFromMenu(page, "G", "工作目录…");
  assert.equal(tick().checked, true);
  page.fire(byId("close-workdir-btn"), "click");
  hooks = null;
  await openFromMenu(page, "G", "工作目录…");
  assert.equal(tick().checked, false);
  console.log("ok");
});
"""

LEGACY = HEAD + r"""
const calls = [];
let answer = {ok: false, error: "Could not change the session reminder."};
const page = openPage("drawer.html", {search: "", api: {
  client_handshake: () => ({ok: true, language: "en"}),
  get_settings: () => ({ok: true, language: "en", theme: "light", options: [], backend: null}),
  drawer_data: () => ({ok: true, groups: [{group: "o/g", label: "G", me: "ann", members: ["ann"],
                                            legacy_hook_folder: "/old/g"}], pending: []}),
  client_workdir_candidates: () => ({ok: true, candidates: [], session_hooks: false}),
  client_link_workdir: (...args) => { calls.push(args); return answer; }
}});
run(async () => {
  await page.ready;
  await openFromMenu(page, "G", "Working folder…");
  const tick = byId("workdir-hooks");
  assert.deepEqual([card().now, card().unlink, tick.checked], ["/old/g", false, false]);
  tick.checked = true;
  page.fire(tick, "change");
  await page.settle();
  assert.deepEqual(calls.pop(), ["o/g", "/old/g", true, true, null, true]);
  assert.deepEqual([tick.checked, card().error], [false, answer.error]);
  for (const want of [true, false]) {
    answer = {ok: true, workdir: null, session_hooks: want};
    tick.checked = want;
    page.fire(tick, "change");
    await page.settle();
    assert.deepEqual(calls.pop(), ["o/g", "/old/g", true, want, null, true]);
    assert.deepEqual([tick.checked, card().error, card().now], [want, null, "/old/g"]);
  }
  console.log("ok");
});
"""

RUNNING = HEAD + r"""
// The tick of the hooks for running sessions is on the card however it is opened, for the folder linked: the same as
// the handoff dialog's, so ticked it turns the reminder on too, and the reminder off takes it off. What it writes is
// said where the folder had none when the card opened, and stays said: nothing moves under a click.
let groups = [{group: "o/g", label: "G", me: "ann", members: ["ann"], workdir: "/work/g"}];
const calls = [];
let answer = null, running = false;
const page = openPage("drawer.html", {search: "", api: {
  client_handshake: () => ({ok: true, language: "zh"}),
  get_settings: () => ({ok: true, language: "zh", theme: "light", options: [], backend: null}),
  drawer_data: () => ({ok: true, groups: JSON.parse(JSON.stringify(groups)), pending: []}),
  client_workdir_candidates: group => ({ok: true, group, candidates: [], session_hooks: true, running_hooks: running}),
  client_link_workdir: (...call) => { calls.push(call); return answer; }
}});
const tick = () => byId("workdir-running");
const row = () => [shown("workdir-running-row"), tick().checked, tick().disabled];
const told = () => shown("workdir-running-desc");
const press = async (el, on) => { el.checked = on; page.fire(el, "change"); await page.settle(); };
run(async () => {
  await page.ready;
  // The folder has none: they can be turned on here, and off again, with what that writes said all along.
  await openFromMenu(page, "G", "工作目录…");
  assert.deepEqual([row(), told()], [[true, false, false], true]);
  answer = {ok: true, group: "o/g", workdir: "/work/g", session_hooks: true, running_hooks: true};
  await press(tick(), true);
  assert.deepEqual([row(), told(), calls.pop()], [[true, true, false], true, ["o/g", "/work/g", true, null, true]]);
  answer = {ok: true, group: "o/g", workdir: "/work/g", session_hooks: true, running_hooks: false};
  await press(tick(), false);
  assert.deepEqual([row(), told(), calls.pop()], [[true, false, false], true, ["o/g", "/work/g", true, null, false]]);
  // Without a folder linked there is nothing to turn on; one linked, there is.
  page.fire(byId("close-workdir-btn"), "click");
  groups = [{group: "o/g", label: "G", me: "ann", members: ["ann"], workdir: null}];
  await window.DotBridgeV2.refresh();
  await page.settle();
  await openFromMenu(page, "G", "工作目录…");
  assert.deepEqual([row(), told()], [[true, false, true], true]);
  await press(tick(), true);                         // (greyed, a browser sends none: nothing is asked if one comes)
  assert.deepEqual(calls, []);
  tick().checked = false;
  type(page, "/work/g");
  page.fire(byId("workdir-link-btn"), "click");
  await page.settle();
  assert.deepEqual([row(), told(), calls.pop().slice(0, 3)], [[true, false, false], true, ["o/g", "/work/g", true]]);
  groups = [{group: "o/g", label: "G", me: "ann", members: ["ann"], workdir: "/work/g"}];
  await window.DotBridgeV2.refresh();
  await page.settle();
  page.fire(byId("close-workdir-btn"), "click");
  running = true;
  await openFromMenu(page, "G", "工作目录…");
  assert.deepEqual(row(), [true, true, false]);
  assert.equal(tick().closest("label").querySelector(".setting-label").textContent, "在这个文件夹的会话里带进交接单");
  assert.ok(!told());                              // on already when the card opened: what it writes is not said
  // Off: the folder linked again with them taken out, the reminder left as it is.
  answer = {ok: true, group: "o/g", workdir: "/work/g", session_hooks: true, running_hooks: false};
  tick().checked = false;
  page.fire(tick(), "change");
  await page.settle();
  assert.deepEqual([row(), told()], [[true, false, false], false]);
  // A change that fails does not happen.
  answer = {ok: false, error: ""};
  tick().checked = true;
  page.fire(tick(), "change");
  await page.settle();
  assert.deepEqual([row(), card().error], [[true, false, false], "无法更改带进交接单的钩子。"]);
  answer = {ok: true, group: "o/g", workdir: "/work/g", session_hooks: true, running_hooks: true};
  tick().checked = true;
  page.fire(tick(), "change");
  await page.settle();
  assert.deepEqual(row(), [true, true, false]);
  // The reminder off takes them with it; their tick can still be ticked, and turns the reminder on with them.
  answer = {ok: true, group: "o/g", workdir: "/work/g", session_hooks: false, running_hooks: false};
  byId("workdir-hooks").checked = false;
  page.fire(byId("workdir-hooks"), "change");
  await page.settle();
  assert.deepEqual(row(), [true, false, false]);
  answer = {ok: true, group: "o/g", workdir: "/work/g", session_hooks: true, running_hooks: true};
  await press(tick(), true);
  assert.deepEqual([row(), byId("workdir-hooks").checked], [[true, true, false], true]);
  assert.deepEqual(calls, [["o/g", "/work/g", true, null, false], ["o/g", "/work/g", true, null, true],
                           ["o/g", "/work/g", true, null, true], ["o/g", "/work/g", true, false],
                           ["o/g", "/work/g", true, null, true]]);
  // Another folder linked while the card is open: the tick is that folder's now.
  page.fire(byId("close-workdir-btn"), "click");
  await openFromMenu(page, "G", "工作目录…");
  assert.deepEqual(row(), [true, true, false]);
  answer = {ok: true, group: "o/g", workdir: "/work/h", session_hooks: true, running_hooks: false};
  type(page, "/work/h");
  page.fire(byId("workdir-link-btn"), "click");
  await page.settle();
  assert.deepEqual(row(), [true, false, false]);
  answer = {ok: true, group: "o/g", workdir: "/work/h", session_hooks: true, running_hooks: true};
  await press(tick(), true);
  assert.deepEqual([row(), calls.pop()], [[true, true, false], ["o/g", "/work/h", true, null, true]]);
  console.log("ok");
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
                self.assertEqual(out[lang + " menu"][2], {"zh": "工作目录…", "en": "Working folder…",
                                                          "ja": "作業フォルダー…"}[lang])
                linked = out[lang + " linked"]
                self.assertEqual((linked["open"], linked["now"], linked["none"], linked["unlink"], linked["link"]),
                                 (True, "D:\\Projects\\field-notes", False, True, False))
                self.assertEqual(linked["target"], "月沼观测站moonfen/field-notes")
                # The field has the folder linked: nothing to fill in, and another one found does not take its place.
                self.assertEqual(linked["input"], "D:\\Projects\\field-notes")
                self.assertEqual(out[lang + " read-only"]["input"], "")   # two found: the user says which
                read_only = out[lang + " read-only"]
                self.assertEqual((read_only["now"], read_only["none"], read_only["unlink"], read_only["target"]),
                                 (nothing[lang], True, False, "芦苇声库demo/reed-songs"))
                self.assertEqual(out[lang + " mismatch"]["now"], nothing[lang])
                self.assertEqual(out[lang + " mismatch"]["input"], "D:\\Projects\\other-clone")
                self.assertTrue(out[lang + " mismatch"]["error"])
                self.assertEqual(out[lang + " read-only linked"]["now"], "D:\\Projects\\reed-songs")
                # The folders found for each group, the one linked now greyed (the preview's sample folders).
                tip, use = FOUND_WORDS[lang]
                self.assertEqual(out[lang + " linked found"], [["E:\\Backup\\field-notes", tip["claude"], use, False]])
                self.assertEqual(out[lang + " read-only found"],
                                 [["D:\\Projects\\reed-songs", tip["default"], use, False],
                                  ["E:\\Archive\\reed-songs", tip["claude"], use, False]])
                self.assertEqual([row[3] for row in out[lang + " read-only linked found"]], [True, False])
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
        self.assertEqual(out["en mismatch"]["error"], "This folder holds another Git repository, not the group's (its origin does not match).")

    def test_link_change_unlink_and_pick_with_the_backend(self):
        self.node(BACKEND)

    def test_legacy_reminder_changes_the_displayed_folder_immediately(self):
        self.assertEqual(self.node(LEGACY), "ok")

    def test_the_reminder_tick_says_and_changes_what_the_folder_has(self):
        self.assertEqual(self.node(HOOKS), "ok")

    def test_the_running_sessions_tick_is_always_there_and_turns_them_on_and_off(self):
        self.assertEqual(self.node(RUNNING), "ok")

    def test_it_opens_with_the_folders_found_and_use_this_only_fills_the_field(self):
        self.node(FOUND)

    def test_the_groups_folder_card_goes_to_it_with_the_folders_found(self):
        self.node(FOLDER_CARD)

    def test_a_switch_keeps_what_was_typed_and_redraws_the_card(self):
        seen = json.loads(self.node(SWITCH))
        self.assertEqual(seen, [
            ["Not linked", "Could not link this folder.", "/typed", "Link", "The folder you open this project in",
             "Found on this device:", ["/w", "Claude Code has opened this folder", "Use this", False]],
            ["関連付けなし", "このフォルダーを関連付けられませんでした。", "/typed", "関連付ける",
             "このプロジェクトでいつも開くフォルダー", "この端末で見つかったフォルダー：",
             ["/w", "Claude Code で開いたことのあるフォルダーです", "これを使う", False]],
            ["未关联", "无法关联这个文件夹。", "/typed", "关联", "你平时打开这个项目的文件夹", "在本机找到：",
             ["/w", "Claude Code 打开过这个文件夹", "用这个", False]],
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
        for state in (".is-none", ".is-path"):
            self.assertNotRegex(rule(".workdir-now-value" + state), r"height|margin|padding")
        # Nothing found: the list takes no room at all (its own display must not win over the hiding).
        self.assertIn("display: none;", rule(".workdir-found.is-hidden-el"))
        self.assertIn("display: flex;", rule(".workdir-found"))
        self.assertGreater(css.index("\n.workdir-found.is-hidden-el {"), css.index("\n.workdir-found {"))
        # A folder found takes one line whatever its path, so five long ones take little room: what is in front of
        # the folder's name gives way first, from its start (the folders next to the name stay), still read left to
        # right.
        value = rule(".workdir-found-path")
        for line in ("height: 18px;", "line-height: 18px;", "white-space: nowrap;", "overflow: hidden;",
                     "min-width: 0;"):
            self.assertIn(line, value)
        self.assertNotIn("break-all", value)
        for line in ("flex: 0 1 auto;", "min-width: 0;", "text-overflow: ellipsis;", "direction: rtl;"):
            self.assertIn(line, rule(".workdir-found-head"))
        self.assertIn('content: "\\200E";', rule(".workdir-found-head::before,\n.workdir-found-head::after"))
        for line in ("flex: 0 0 auto;", "max-width: 100%;", "text-overflow: ellipsis;"):
            self.assertIn(line, rule(".workdir-found-name"))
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
