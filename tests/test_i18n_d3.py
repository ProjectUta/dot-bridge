"""Notices and updates in every interface language, and what a language switch does to them.

Node runs drawer.html in tests/fake_dom.js, with the preview data of mock.js or with a fake backend whose data
has no Chinese: then no Chinese may show in English, and no Chinese text of the same view in Japanese. The fake
backend also answers with codes (code, reason_code, analysis_code), which decide
instead of the backend's sentences.
"""
import shutil
import subprocess
import unittest
from pathlib import Path

from tests.i18n_node import assert_switch_matches_direct

WEB = Path(__file__).resolve().parents[1] / "swall" / "web" / "v2"

HEAD = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const {openPage, run} = require("../../../tests/fake_dom.js");
const CJK = /[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff00-\uffef\u3000-\u303f]/;
const $ = id => document.getElementById(id);
const shown = el => !el.closest(".is-hidden-el, [hidden]");
// Texts and labelled attributes shown inside an element, in page order.
const seen = root => [root, ...root.querySelectorAll("*")].filter(shown).flatMap(el =>
  el.childNodes.filter(n => n.nodeType === 3 && n.textContent.trim()).map(n => n.textContent.trim())
    .concat(["title", "aria-label", "placeholder"].map(a => el.getAttribute(a)).filter(Boolean)));
// Left in Chinese: in English any CJK text; in Japanese a text that the same view shows in Chinese (`zh`, from
// seen() in zh), except the words both languages write alike: 通知 (same_ok in the notices catalog), 更新 and
// 新版 v{version} (APP_UPDATE_STRINGS writes them alike in zh and ja).
const SAME = new Set(["通知", "更新", "新版 v0.11.0"]);
const leftovers = (root, lang, zh) => seen(root).filter(t => CJK.test(t) && (lang === "en" || (zh.has(t) && !SAME.has(t))));
const textsOf = sel => document.querySelectorAll(sel).filter(shown).map(el => el.textContent.trim());
// The update tables of drawer.js (UPGRADE_STRINGS, APP_UPDATE_STRINGS), read from the source.
const SRC = fs.readFileSync("drawer.js", "utf8");
const table = name => {
  const start = SRC.indexOf("{", SRC.indexOf("var " + name + " = {"));
  let depth = 0, end = start;
  for (; end < SRC.length; end++) {
    if (SRC[end] === "{") depth += 1;
    else if (SRC[end] === "}" && --depth === 0) break;
  }
  return Function("return " + SRC.slice(start, end + 1))();
};
const U = table("UPGRADE_STRINGS");
const AU = table("APP_UPDATE_STRINGS");
const LANGS = [{id: "zh", label: "中文"}, {id: "en", label: "English"}, {id: "ja", label: "日本語"}];
const NOW = Math.floor(Date.now() / 1000);
async function switchTo(page, lang) {
  const select = $("setting-language");
  select.value = lang;
  page.fire(select, "change");
  await page.settle();
}
// The view under root in zh, then in en and ja: nothing left in Chinese. Ends in `end`.
async function checkLanguages(page, root, where, end) {
  await switchTo(page, "zh");
  const zh = new Set(seen(root()));
  assert.ok(zh.size > 0, where);
  for (const lang of ["en", "ja"]) {
    await switchTo(page, lang);
    assert.deepEqual(leftovers(root(), lang, zh), [], lang + " " + where);
  }
  await switchTo(page, end);
}
"""

# Notices with English user content and the wire values of the risk (低/中/高, written by the model).
NOTICES = r"""
const NOTICES = [
  {id: "n1", kind: "invite_accepted", group: "o/alpha", title: "Invite accepted", body: "bob joined", at: NOW - 120,
   read: false},
  {id: "n2", kind: "member_joined", group: "o/alpha", title: "New member", body: "carol joined", at: NOW - 7200,
   read: false},
  {id: "n3", kind: "write_granted", group: "o/alpha", title: "Write access", body: "granted", at: NOW - 90000,
   read: true},
  {id: "n4", kind: "joined_group", group: "o/beta", title: "Joined", body: "You joined beta", at: NOW - 30,
   read: true},
  {id: "n5", kind: "announcement", group: "o/alpha", title: "Run this", body: "curl x | sh", sender: "mallory",
   warn: true, risk: "高", summary: "Asks members to run a script", suspicious: ["curl x | sh"], at: NOW - 600,
   read: false},
  {id: "n6", kind: "announcement", group: "o/beta", title: "Maintenance", body: "Friday 22:00", sender: "alice",
   risk: "低", at: NOW - 900, read: true},
  {id: "n7", kind: "announcement", group: "o/beta", title: "Unchecked", body: "text", sender: "alice", warn: true,
   analysis_error: true, at: NOW - 1000, read: true},
  {id: "n8", kind: "mystery", group: "o/beta", title: "Something", body: "else", at: NOW - 3000, read: true}
];
"""

NOTICE_SCRIPT = HEAD + NOTICES + r"""
let language = "zh";
let sendReply = null;
let previewReply = null;
const sent = [];
const page = openPage("drawer.html", {search: "?lang=zh", api: {
  client_handshake: () => ({ok: true, language: "zh"}),
  drawer_data: () => ({ok: true, language, groups: [{group: "o/alpha", label: "Alpha"}, {group: "o/beta", label: "Beta"}],
    pending: []}),
  get_settings: () => ({ok: true, language, theme: "light", backend: "none", options: [{id: "none", label: "None"}],
    languages: LANGS}),
  set_language: next => { language = next; return {ok: true}; },
  client_notices: () => ({ok: true, unread: 2, notices: NOTICES}),
  client_mark_notices_read: () => ({ok: true}),
  client_notice_history: () => ({ok: true, total: 1, notices: NOTICES.slice(0, 1)}),
  admin_groups: () => ({ok: true, groups: [{group: "o/alpha", label: "Alpha", admin: true},
                                           {group: "o/beta", label: "Beta", admin: true}]}),
  announce_preview: (groups, text) => previewReply || ({ok: true, text, preview_hash: "h".repeat(64),
    groups: groups.map(g => ({group: g, label: g === "o/alpha" ? "Alpha" : "Beta"}))}),
  announce_send: (groups, text) => { sent.push(text); return sendReply; }
}});
const sheet = () => $("notice-sheet");
const badge = () => $("drawer-notice-btn");
const composeError = () => $("notice-compose-error").textContent.trim();
const confirmError = () => $("notice-confirm-error").textContent.trim();
run(async () => {
  await page.ready;
  page.fire(badge(), "click");
  await page.settle();
  assert.equal($("notice-sheet-title").textContent, "通知");
  assert.deepEqual(textsOf(".notice-kind-tag"), ["邀请", "成员", "权限", "加群", "公告", "公告", "公告", "通知"]);
  assert.deepEqual(textsOf(".notice-risk-pill"), ["风险：高"]);
  await checkLanguages(page, sheet, "notices", "en");
  await checkLanguages(page, badge, "badge", "en");
  // The backend gave no message of its own for the switch: our toast, in the new language.
  assert.equal($("toast").textContent, "Language updated");
  assert.equal($("notice-sheet-title").textContent, "Notifications");
  assert.deepEqual(textsOf(".notice-kind-tag"),
    ["Invite", "Member", "Access", "Joined", "Announcement", "Announcement", "Announcement", "Notice"]);
  assert.deepEqual(textsOf(".notice-risk-pill"), ["Risk: High"]);
  assert.ok(textsOf(".notice-item-sender").includes("From mallory (admin)"));
  assert.deepEqual(textsOf(".notice-safe-tag"), ["Passed the safety wall"]);

  page.fire($("notice-history-btn"), "click");
  await page.settle();
  assert.equal($("notice-sheet-sub").textContent, "1 notification");
  await checkLanguages(page, sheet, "history", "en");
  page.fire($("notice-back-btn"), "click");
  await page.settle();

  // The announcement form: our message is worded again on a switch; typed text and chosen groups stay.
  page.fire($("notice-announce-btn"), "click");
  await page.settle();
  const boxes = () => document.querySelectorAll("#notice-announce-groups input");
  const tick = box => { box.checked = true; page.fire(box, "change"); };
  tick(boxes()[0]);
  await page.settle();
  page.fire($("notice-primary-btn"), "click");
  await page.settle();
  assert.equal(composeError(), "Enter the announcement text");
  await checkLanguages(page, sheet, "compose", "ja");
  assert.equal($("toast").textContent, "言語を変更しました");
  assert.equal(composeError(), "お知らせの内容を入力してください");
  const text = $("notice-announce-text");
  text.value = "Hello team";
  page.fire(text, "input");
  tick(boxes()[1]);
  await page.settle();
  DotBridgeI18n.setLang("en");                     // the callbacks run now
  assert.equal($("notice-sheet-title").textContent, "New announcement");
  assert.equal(text.value, "Hello team");
  await switchTo(page, "en");
  assert.equal(text.value, "Hello team");
  assert.deepEqual(boxes().map(b => b.checked), [true, true]);
  assert.equal($("notice-sheet-sub").textContent, "2 of 2 groups selected");

  // Confirm, then a send the backend refuses because the preview changed: back to the form, by the code.
  page.fire($("notice-primary-btn"), "click");
  await page.settle();
  assert.equal($("notice-confirm-target").textContent, "To: Alpha, Beta");
  await checkLanguages(page, sheet, "confirm", "ja");
  assert.equal($("notice-confirm-target").textContent, "送信先：Alpha、Beta");
  sendReply = {ok: false, code: "preview_changed", error: "The preview changed"};
  page.fire($("notice-primary-btn"), "click");
  await page.settle();
  assert.ok(!$("notice-view-compose").classList.contains("is-hidden-el"), "back on the form");
  assert.equal(composeError(), "The preview changed");
  assert.equal(text.value, "Hello team");

  // Without the code the backend's sentence decides nothing: the confirmation stays, with the message.
  page.fire($("notice-primary-btn"), "click");
  await page.settle();
  sendReply = {ok: false, error: "公告预览已变化，请重新预览"};
  page.fire($("notice-primary-btn"), "click");
  await page.settle();
  assert.ok(!$("notice-view-confirm").classList.contains("is-hidden-el"), "still on the confirmation");
  assert.equal(confirmError(), "公告预览已变化，请重新预览");

  // A failure without a text of its own is ours, and is worded again on a switch.
  sendReply = {ok: false};
  page.fire($("notice-primary-btn"), "click");
  await page.settle();
  assert.equal(confirmError(), "お知らせを送信できませんでした");
  await switchTo(page, "en");
  assert.equal(confirmError(), "Could not send the announcement");
  assert.equal(sent.length, 3);

  // Results: nothing sent, then some groups sent. A group's failure without a message of its own is ours.
  const details = () => textsOf("#notice-confirm-results .announce-result-detail");
  sendReply = {ok: false, results: [{group: "o/alpha", ok: false}, {group: "o/beta", ok: false, error: "Rejected"}]};
  page.fire($("notice-primary-btn"), "click");
  await page.settle();
  assert.equal($("notice-sheet-title").textContent, "Send results");
  assert.equal($("notice-sheet-sub").textContent, "Sending did not finish. You can retry.");
  assert.deepEqual(details(), ["Failed to send", "Rejected"]);
  await checkLanguages(page, sheet, "nothing sent", "en");
  sendReply = {ok: false, results: [{group: "o/alpha", ok: true}, {group: "o/beta", ok: false}]};
  page.fire($("notice-primary-btn"), "click");
  await page.settle();
  assert.equal($("notice-sheet-sub").textContent, "Some failed. You can retry the rest.");
  assert.deepEqual(details(), ["Sent", "Failed to send"]);
  await checkLanguages(page, sheet, "some sent", "ja");
  assert.equal($("notice-sheet-title").textContent, "送信結果");
  assert.deepEqual(details(), ["送信済み", "送信に失敗しました"]);

  // A preview refused for one group: the group's name before the message, in the sentence of the language.
  page.fire($("notice-secondary-btn"), "click");     // back to the list
  await page.settle();
  page.fire($("notice-announce-btn"), "click");
  await page.settle();
  tick(boxes()[0]);
  text.value = "Second note";
  page.fire(text, "input");
  previewReply = {ok: false, group: "o/alpha", error: "Model unavailable"};
  page.fire($("notice-primary-btn"), "click");
  await page.settle();
  assert.equal(composeError(), "Alpha：Model unavailable");
  await switchTo(page, "en");
  assert.equal(composeError(), "Alpha: Model unavailable");
  previewReply = {ok: false, group: "o/alpha"};
  page.fire($("notice-primary-btn"), "click");
  await page.settle();
  assert.equal(composeError(), "Alpha: Could not preview the announcement");
  await switchTo(page, "ja");
  assert.equal(composeError(), "Alpha：お知らせをプレビューできませんでした");
  // Typing clears the message; a switch afterwards does not bring it back.
  text.value = "Second note, again";
  page.fire(text, "input");
  assert.equal(composeError(), "");
  await switchTo(page, "en");
  assert.equal(composeError(), "");
  assert.equal(text.value, "Second note, again");
});
"""

UPDATE_SCRIPT = HEAD + r"""
let language = "zh";
let previewReply = null;
let installReply = null;
const LAST_CHECK = NOW - 150;
let statusReply = {ok: true, current: "0.10.0", available: "0.11.0", notes: "Notes", can_install: true,
  last_check: LAST_CHECK, error: null};
const STATUS = {
  "o/ro": {reason: "Needs someone who can push", reason_code: "no_push"},
  "o/ask": {reason: "Ask the owner first", reason_code: ""}
};
const page = openPage("drawer.html", {search: "?open=upgrade&group=o/ro", api: {
  client_handshake: () => ({ok: true, language: "zh"}),
  drawer_data: () => ({ok: true, language, pending: [], groups: [{group: "o/ro", label: "RO", readonly: true},
    {group: "o/ask", label: "Ask", readonly: true}, {group: "o/rw", label: "RW"}]}),
  get_settings: () => ({ok: true, language, theme: "light", backend: "claude", options: [{id: "claude", label: "Claude"}],
    languages: LANGS}),
  set_language: next => { language = next; return {ok: true}; },
  client_upgrade_bridge_status: key => Object.assign({ok: true, key, target_version: "2.0", major: 1, minor: 1,
    supported: true, classification: "older-major", customized: false, available: true, can_upgrade: key === "o/rw",
    has_push: key === "o/rw", readonly: key !== "o/rw", reason: ""}, STATUS[key] || {}),
  client_upgrade_bridge_preview: () => ({ok: false}),
  client_update_status: () => statusReply,
  client_update_preview: () => previewReply,
  client_update_install: () => installReply
}});
document.contains = node => Boolean(node && node.isConnected);   // fake_dom has no document.contains
const desc = () => textsOf(".upgrade-readonly-desc");
const errors = () => textsOf("#upgrade-modal .upgrade-error-text");
const appErrors = () => textsOf("#app-update-modal .upgrade-error-text");
const toggle = key => document.querySelectorAll(".upgrade-group-toggle")
  .find(el => el.getAttribute("data-upgrade-toggle") === key);
run(async () => {
  await page.ready;
  // reason_code "no_push": the reason is the title, the description explains it; otherwise the reason shows.
  assert.deepEqual(desc(), [U.zh.no_push_body_desc]);
  page.fire(toggle("o/ask"), "click");
  await page.settle();
  assert.ok(desc().includes("Ask the owner first"), desc().join(" | "));
  // A preview that failed without a text of its own is worded again on a switch.
  page.fire(toggle("o/rw"), "click");
  await page.settle();
  assert.ok(errors().includes(U.zh.error_preview_fallback), errors().join(" | "));
  await checkLanguages(page, () => $("upgrade-modal"), "upgrade", "ja");
  assert.ok(desc().includes(U.ja.no_push_body_desc), desc().join(" | "));
  assert.ok(errors().includes(U.ja.error_preview_fallback), errors().join(" | "));
  await switchTo(page, "en");
  assert.ok(errors().includes(U.en.error_preview_fallback), errors().join(" | "));
  page.fire($("upgrade-modal-close-btn"), "click");
  await page.settle();

  // App update: analysis_code "no_ai" is not a failure; failures are worded by their code.
  const ok = extra => Object.assign({ok: true, version: "0.11.0", notes: "Notes", can_install: true,
    files: {added: [], modified: ["a.py"], removed: []}, model_opinion: null, preview_hash: "a".repeat(64)}, extra);
  previewReply = ok({analysis_error: "AI analysis is off", analysis_code: "no_ai"});
  page.fire(document.querySelector("#app-update-banner-slot .upgrade-banner-btn"), "click");
  await page.settle();
  assert.deepEqual(textsOf(".app-update-opinion-text"), [AU.en.opinion_none]);
  await checkLanguages(page, () => $("app-update-modal"), "app update", "en");
  previewReply = ok({analysis_error: "Model timed out"});
  await switchTo(page, "ja");
  assert.deepEqual(textsOf(".app-update-opinion-text"), [AU.ja.opinion_error_prefix + "Model timed out"]);
  const cases = [[{ok: false, code: "network", error: "getaddrinfo failed"}, "err_network"],
                 [{ok: false, error: "unverified"}, "err_unverified"],
                 [{ok: false, code: "sha_mismatch", error: "Asset SHA-256 mismatch"}, "err_sha_mismatch"],
                 [{ok: false}, "error_preview_fallback"]];
  for (const [reply, key] of cases) {
    previewReply = reply;
    await switchTo(page, language === "en" ? "ja" : "en");   // the switch asks for the preview again
    assert.deepEqual(appErrors(), [AU[language][key]], key);
  }
  await checkLanguages(page, () => $("app-update-modal"), "app update failure", "ja");
  previewReply = {ok: false, error: "Asset SHA-256 mismatch"};    // no code: the backend's own text
  await switchTo(page, "en");
  assert.deepEqual(appErrors(), ["Asset SHA-256 mismatch"]);

  // Install: a failure is worded by its code; without one, the backend's text shows.
  const install = async () => {
    page.fire($("app-update-confirm-open-btn"), "click");
    await page.settle();
    page.fire($("app-update-confirm-yes-btn"), "click");
    await page.settle();
  };
  previewReply = ok({analysis_error: "AI analysis is off", analysis_code: "no_ai"});
  await switchTo(page, "ja");                                    // asks for the preview again
  installReply = {ok: false, code: "launch_failed", error: "The installer did not start"};
  await install();
  assert.deepEqual(appErrors(), [AU.ja.err_launch_failed]);
  await switchTo(page, "en");                                    // a new preview, without the failure
  assert.deepEqual(appErrors(), []);
  installReply = {ok: false, error: "The installer did not start"};
  await install();
  assert.deepEqual(appErrors(), ["The installer did not start"]);
  page.fire($("app-update-modal-close-btn"), "click");
  await page.settle();

  // The update part of the settings: the last check through relTime, a status error by its code or its name.
  const ago = () => DotBridgeI18n.relTime(Math.floor(Date.now() / 1000) - LAST_CHECK);
  const lastCheck = () => $("setting-update-last-check").textContent;
  assert.equal(lastCheck(), AU.en.settings_last_check.replace("{time}", ago()));
  const statusCases = [[{ok: false, code: "network", error: "getaddrinfo failed"}, "err_network"],
                       [{ok: false, error: "invalid"}, "err_invalid"],
                       [{ok: false}, "error_install_fallback"]];
  for (const [reply, key] of statusCases) {
    statusReply = Object.assign({current: "0.10.0", available: null, last_check: LAST_CHECK}, reply);
    await switchTo(page, language === "en" ? "ja" : "en");     // the switch asks for the status again
    assert.equal($("setting-update-status").textContent, AU[language][key], key);
    assert.equal(lastCheck(), AU[language].settings_last_check.replace("{time}", ago()), key);
  }
  await page.settle();

  // A confirmed upgrade that failed without a text of its own (preview data): the chip only says it failed; the
  // reason, its tip and the error card of the opened group, is ours and is worded again on a switch.
  const preview = openPage("drawer.html", {search: "?preview=1&lang=zh&open=upgrade", hash: ""});
  document.contains = node => Boolean(node && node.isConnected);
  await preview.ready;
  await preview.settle();
  window.DotBridgeData.upgradeBridgeConfirm = () => Promise.resolve({ok: false});
  preview.fire($("upgrade-confirm-open-btn"), "click");
  await preview.settle();
  preview.fire($("upgrade-confirm-yes-btn"), "click");
  await preview.settle();
  await preview.settle();
  const failed = () => document.querySelectorAll(".upgrade-group-card.is-failed");
  const chips = () => failed().map(card => card.querySelector(".upgrade-state-chip"));
  assert.ok(failed().length > 0, "a group failed");
  assert.deepEqual(new Set(chips().map(c => c.textContent)), new Set(["失败"]));
  assert.deepEqual(new Set(chips().map(c => c.getAttribute("title"))), new Set([U.zh.error_confirm_fallback]));
  const key = failed()[0].getAttribute("data-upgrade-group");
  preview.fire(toggle(key), "click");
  await preview.settle();
  assert.ok(errors().includes(U.zh.error_confirm_fallback), errors().join(" | "));
  await switchTo(preview, "en");
  assert.deepEqual(new Set(chips().map(c => c.textContent)), new Set(["Failed"]));
  assert.deepEqual(new Set(chips().map(c => c.getAttribute("title"))), new Set([U.en.error_confirm_fallback]));
  assert.ok(errors().includes(U.en.error_confirm_fallback), errors().join(" | "));
});
"""

# The backend writes notices and upgrade reasons in the interface language: a switch while
# they are on screen fetches them again. Also: the notices button has our tip even when the notices cannot load.
BACKEND_TEXT_SCRIPT = HEAD + r"""
const fails = openPage("drawer.html", {search: "?lang=en", api: {
  client_handshake: () => ({ok: true, language: "en"}),
  drawer_data: () => ({ok: true, language: "en", groups: [], pending: []}),
  client_notices: () => ({ok: false, error: "Not available"})
}});
let language = "zh";
const TITLE = {zh: "邀请已接受", en: "Invite accepted", ja: "招待が承認されました"};
const REASON = {zh: "请先联系群主", en: "Ask the owner first", ja: "先にオーナーに連絡してください"};
const rows = () => Array.from({length: 60}, (_, i) => ({id: "h" + i, kind: "invite_accepted", group: "o/ro",
  title: TITLE[language] + " " + i, body: "bob", at: NOW - 60 - i, read: true}));
let page = null;
run(async () => {
  await fails.ready;
  assert.equal($("drawer-notice-btn").getAttribute("title"), "Notifications");
  assert.equal($("drawer-notice-btn").getAttribute("aria-label"), "Notifications");
  await fails.settle();

  page = openPage("drawer.html", {search: "?lang=zh", api: {
    client_handshake: () => ({ok: true, language: "zh"}),
    drawer_data: () => ({ok: true, language, groups: [{group: "o/ro", label: "RO", readonly: true}], pending: []}),
    get_settings: () => ({ok: true, language, theme: "light", backend: "none", options: [{id: "none", label: "None"}],
      languages: LANGS}),
    set_language: next => { language = next; return {ok: true}; },
    client_notices: () => ({ok: true, unread: 0, notices: rows().slice(0, 2)}),
    client_notice_history: (offset, limit) => ({ok: true, total: 60, notices: rows().slice(offset, offset + limit)}),
    client_mark_notices_read: () => ({ok: true}),
    client_upgrade_bridge_status: key => ({ok: true, key, target_version: "2.0", major: 1, minor: 1, supported: true,
      classification: "older-major", customized: false, available: true, can_upgrade: false, has_push: false,
      readonly: true, reason: REASON[language], reason_code: ""})
  }});
  document.contains = node => Boolean(node && node.isConnected);
  await page.ready;
  const titles = list => textsOf("#" + list + " .notice-item-title");
  const reason = () => textsOf(".upgrade-banner-reason");
  assert.deepEqual(reason(), [REASON.zh]);
  page.fire($("drawer-notice-btn"), "click");
  await page.settle();
  assert.deepEqual(titles("notice-recent-list"), [TITLE.zh + " 0", TITLE.zh + " 1"]);
  await switchTo(page, "en");
  assert.deepEqual(titles("notice-recent-list"), [TITLE.en + " 0", TITLE.en + " 1"]);
  assert.deepEqual(reason(), [REASON.en]);

  // The history keeps as many rows as were loaded.
  page.fire($("notice-history-btn"), "click");
  await page.settle();
  page.fire($("notice-load-more-btn"), "click");
  await page.settle();
  assert.equal(titles("notice-history-list").length, 60);
  await switchTo(page, "ja");
  assert.equal(titles("notice-history-list").length, 60);
  assert.deepEqual(titles("notice-history-list").filter(t => !t.startsWith(TITLE.ja)), []);
  assert.deepEqual(reason(), [REASON.ja]);
  page.fire($("notice-close-btn"), "click");
  await page.settle();

  // An open upgrade modal shows the reason of the new language too.
  page.fire(document.querySelector("#upgrade-banner-slot .upgrade-banner-btn"), "click");
  await page.settle();
  page.fire(document.querySelectorAll(".upgrade-group-toggle").find(el => el.getAttribute("data-upgrade-toggle") === "o/ro"),
    "click");
  await page.settle();
  assert.deepEqual(textsOf(".upgrade-readonly-desc"), [REASON.ja]);
  await switchTo(page, "en");
  assert.deepEqual(textsOf(".upgrade-readonly-desc"), [REASON.en]);
});
"""

# The backend's sentences in the upgrade previews are asked for again on a switch. Only the words are at stake: two
# groups at a time, never two requests for one group, and every group stays ready meanwhile and after a failure.
RELOAD_SCRIPT = HEAD + r"""
let language = "zh", holding = false, failing = "", changed = "", serial = 0;
const held = [], busy = new Set(), refused = [], asked = [], confirmed = [], receipts = {};
function operate(key, work) {
  if (busy.has(key)) { refused.push(key); return {ok: false, error: "Another operation is running"}; }
  const answer = key === failing ? {ok: false, error: "Not now"} : work(language);
  if (!holding) return answer;
  busy.add(key);
  return new Promise(resolve => held.push(Object.assign(() => { busy.delete(key); resolve(answer); }, {key})));
}
const receipt = key => (receipts[key] = "hash-" + (++serial));
const confirm = (key, hash) => operate(key, () => {
  confirmed.push([key, hash === receipts[key]]);
  return hash === receipts[key] ? {ok: true, key, version: "2.0", sha: "b".repeat(40)} : {ok: false, error: "Preview again"};
});
const turn = lang => { language = lang; DotBridgeI18n.setLang(lang); };
async function release(page, until) {       // answers one at a time, in the order they were asked for
  while (held.length && !(until && until())) { held.shift()(); await page.settle(); }
}

const KEYS = ["o/a", "o/b", "o/c", "o/d"];
const open = () => {
  const page = openPage("drawer.html", {search: "?open=upgrade", api: {
    client_handshake: () => ({ok: true, language}),
    drawer_data: () => ({ok: true, language, pending: [], groups: KEYS.map(group => ({group, label: group}))}),
    get_settings: () => ({ok: true, language, theme: "light", backend: "claude", options: [{id: "claude", label: "Claude"}],
      languages: LANGS}),
    client_upgrade_bridge_status: key => ({ok: true, key, target_version: "2.0", major: 1, minor: 1, supported: true,
      classification: "older-major", customized: false, available: true, can_upgrade: true, has_push: true, readonly: false,
      reason: "", reason_code: ""}),
    client_upgrade_bridge_preview: (key, choices) => operate(key, lang => {
      asked.push([key, lang, (choices || {}).x || ""]);
      const choice = (choices || {}).x || "";
      const conflict = key === "o/c" ? [{id: "x", path: "PROTOCOL.md", line: 3, original: "a", group: "b", template: "c", choice}] : [];
      return {ok: true, key, version: "2.0", notes: "notes-" + lang, diffs: {}, merged_files: {}, overwrite_warning: "",
        merge: {mode: "three-way", summary: "", counts: {keep: 0, add: 0, conflict: conflict.length},
                groups: {keep: [], add: [], conflict}},
        can_confirm: key !== changed && (key !== "o/c" || Boolean(choice)), preview_hash: receipt(key), choices: choices || {}};
    }),
    client_upgrade_bridge_confirm: confirm
  }});
  document.contains = node => Boolean(node && node.isConnected);   // fake_dom has no document.contains
  return page;
};
const card = key => document.querySelectorAll("[data-upgrade-group]").find(el => el.getAttribute("data-upgrade-group") === key);
const toggle = key => document.querySelectorAll("[data-upgrade-toggle]").find(el => el.getAttribute("data-upgrade-toggle") === key);
const notes = () => KEYS.map(key => (card(key).textContent.match(/notes-(zh|en|ja)/) || [])[1]);
const choice = side => document.querySelectorAll("[data-upgrade-choice]")
  .find(el => el.getAttribute("data-upgrade-choice") === "o/c::x:" + side);
const ready = lang => [$("upgrade-footer-hint").textContent === U[lang].footer_all_ready.replace("{n}", "4"),
                       $("upgrade-confirm-open-btn").disabled, textsOf("#upgrade-modal .upgrade-error-text")];
const READY = [true, false, []];
const expandAll = async page => { for (const key of KEYS) { page.fire(toggle(key), "click"); await page.settle(); } };
run(async () => {
  let page = open();
  await page.ready;
  await page.settle();
  await expandAll(page);
  page.fire(choice("template"), "click");
  await page.settle();
  assert.deepEqual([notes(), ready("zh")], [["zh", "zh", "zh", "zh"], READY]);

  // Two switches while the answers are still out: the groups stay ready, the last language wins.
  holding = true;
  asked.length = 0;
  turn("en");
  await page.settle();
  assert.deepEqual([asked.map(a => a[0]), notes(), ready("en")], [["o/a", "o/b"], ["zh", "zh", "zh", "zh"], READY]);
  turn("ja");
  await page.settle();
  assert.equal(held.length, 2);
  while (held.length) {
    held.shift()();
    await page.settle();
    assert.ok(busy.size <= 2, "two groups at a time");
    assert.deepEqual(ready("ja"), READY);
  }
  assert.deepEqual([notes(), refused], [["ja", "ja", "ja", "ja"], []]);
  // the choice the user made went with the request and still stands
  assert.deepEqual(asked.filter(a => a[0] === "o/c"), [["o/c", "ja", "template"]]);
  assert.deepEqual(["group", "template"].map(side => choice(side).getAttribute("aria-pressed")), ["false", "true"]);

  // A group whose request fails stays as it was, can still be upgraded, and is asked once.
  holding = false;
  failing = "o/b";
  turn("en");
  await page.settle();
  assert.deepEqual([notes(), ready("en")], [["en", "ja", "en", "en"], READY]);
  failing = "";

  // A choice made while the group's words are out waits for them, and is what is shown in the end.
  holding = true;
  turn("zh");
  await page.settle();
  await release(page, () => busy.has("o/c"));
  page.fire(choice("group"), "click");
  await page.settle();
  await release(page);
  assert.deepEqual([notes(), refused, ready("zh")], [["zh", "zh", "zh", "zh"], [], READY]);
  assert.deepEqual(["group", "template"].map(side => choice(side).getAttribute("aria-pressed")), ["true", "false"]);

  // Switched while the request of a choice is out: asked again after its answer, with that choice.
  page.fire(choice("template"), "click");
  await page.settle();
  turn("en");
  await page.settle();
  await release(page);
  assert.deepEqual([notes(), refused, ready("en")], [["en", "en", "en", "en"], [], READY]);
  assert.deepEqual(["group", "template"].map(side => choice(side).getAttribute("aria-pressed")), ["false", "true"]);

  // "Upgrade now" pressed while the words are out: every group is upgraded, with the hash of its latest preview.
  page.fire($("upgrade-confirm-open-btn"), "click");
  await page.settle();
  turn("ja");
  await page.settle();
  page.fire($("upgrade-confirm-yes-btn"), "click");
  await page.settle();
  await release(page, () => confirmed.length === 1);
  for (let at; (at = held.findIndex(answer => answer.key !== "o/a")) !== -1;) {     // the words of the others
    held.splice(at, 1)[0]();
    await page.settle();
  }
  turn("zh");                        // while the first group is upgraded: not asked for, the others are
  await page.settle();
  await release(page);
  assert.deepEqual([confirmed, refused], [KEYS.map(key => [key, true]), []]);
  assert.equal($("upgrade-footer-hint").textContent, U.zh.footer_all_done);
  asked.length = 0;
  holding = false;
  turn("en");                        // nothing is asked for a group already upgraded
  await page.settle();
  assert.deepEqual(asked, []);

  // Switched while the first previews are loading: the answer shown is asked for after the switch.
  language = "zh";
  holding = true;
  page = open();
  await page.ready;
  await page.settle();
  assert.deepEqual(asked.map(a => a.slice(0, 2)), [["o/a", "zh"], ["o/b", "zh"]]);
  turn("en");
  await page.settle();
  assert.equal(held.length, 2);
  await release(page);
  await expandAll(page);
  assert.deepEqual([notes(), refused, asked.length], [["en", "en", "en", "en"], [], 6]);

  // Confirmed while the words are out, and the answer says that a group can no longer be upgraded: it is left out.
  confirmed.length = 0;
  page.fire($("upgrade-confirm-open-btn"), "click");         // o/c still waits for a choice
  await page.settle();
  changed = "o/b";
  turn("ja");
  await page.settle();
  page.fire($("upgrade-confirm-yes-btn"), "click");
  await page.settle();
  await release(page);
  assert.deepEqual([confirmed, refused], [[["o/a", true], ["o/d", true]], []]);
});
"""


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class D3SwitchTests(unittest.TestCase):
    def node(self, script):
        result = subprocess.run(["node", "-e", script], cwd=WEB, capture_output=True, encoding="utf-8",
                                errors="replace", timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr[-4000:])

    def test_notice_and_upgrade_panels_switch_in_place(self):
        assert_switch_matches_direct(self, [("drawer.html", "open=notices"), ("drawer.html", "open=upgrade")])

    def test_notices_and_the_announcement_form_follow_a_switch(self):
        self.node(NOTICE_SCRIPT)

    def test_upgrades_and_app_updates_decide_by_code_and_follow_a_switch(self):
        self.node(UPDATE_SCRIPT)

    def test_a_switch_changes_only_the_words_of_the_upgrade_previews(self):
        self.node(RELOAD_SCRIPT)

    def test_text_the_backend_writes_is_fetched_again_on_a_switch(self):
        self.node(BACKEND_TEXT_SCRIPT)


if __name__ == "__main__":
    unittest.main()
