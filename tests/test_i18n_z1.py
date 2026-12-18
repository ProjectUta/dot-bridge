"""The front end after all its parts were joined: wire values, platform words, lines that keep their key,
reasons shown by code, and the device chat handing the composer back in the language of the moment."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from tests import test_i18n_static as static

WEB = Path(__file__).resolve().parents[1] / "swall" / "web" / "v2"

HEAD = r"""
const assert = require("node:assert/strict");
const {openPage, run} = require("../../../tests/fake_dom.js");
const byId = id => document.getElementById(id);
const text = el => (el ? el.textContent : "").replace(/\s+/g, " ").trim();
"""

# argv: {script: [table names]}. Every text of the catalogs and named tables as [source, key, zh, en, ja]; a list or a
# plural gives one row for each entry. Names a table's own code uses (a value put into a text) read as "{name}".
ALL_TEXTS = r"""
const fs = require("node:fs");
const rows = [];
const flat = (value, key, out) => {
  if (value && typeof value === "object") Object.keys(value).forEach(k => flat(value[k], key ? key + "." + k : k, out));
  else out[key] = String(value);
  return out;
};
const collect = (source, table) => {
  const [zh, en, ja] = ["zh", "en", "ja"].map(lang => flat(table[lang], "", {}));
  const pick = (texts, key) => [key, key.replace(/\.one$/, ".other"), key.replace(/\.(one|other)$/, "")]
    .map(k => texts[k]).find(v => v !== undefined) || "";
  new Set([zh, en, ja].flatMap(Object.keys)).forEach(key => rows.push([source, key, pick(zh, key), pick(en, key), pick(ja, key)]));
};
fs.readdirSync("i18n").forEach(file => {
  Function("DotBridgeI18n", fs.readFileSync("i18n/" + file, "utf8"))({add: (_ns, table) => collect(file, table)});
});
const names = new Proxy({}, {has: () => true, get: (_t, name) => typeof name === "symbol" ? undefined : "{" + name + "}"});
Object.entries(JSON.parse(process.argv[1])).forEach(([file, tables]) => tables.forEach(name => {
  const src = fs.readFileSync(file, "utf8");
  const start = src.indexOf("{", src.indexOf("var " + name + " = {"));
  let depth = 0, end = start;
  for (; end < src.length; end++) {
    if (src[end] === "{") depth += 1;
    else if (src[end] === "}" && --depth === 0) break;
  }
  collect(file + ":" + name, Function("names", "with (names) { return (" + src.slice(start, end + 1) + "); }")(names));
}));
console.log(JSON.stringify(rows));
"""

# Words given up for another one (a protocol is updated, not upgraded, in Japanese so that it does not read like an
# app upgrade), and the two words that follow the Chinese: 本机 is this device, 电脑 is a computer.
UNWANTED = {
    "en": r"\brosters?\b|\b(?:write|push) permission|\bre-?preview|\bhotkeys?\b|\bdo not disturb\b|\bclone root\b"
          r"|\bAI opinion\b|\bsafety analysis\b|\bhandoff note\b|\bworking director",
    "ja": r"アップグレード|名簿|デバイス(?!認証)|作業ディレクトリ|パソコン|アナウンス|引き渡し|引き継ぎメモ|既読レシート|AI に渡",
}


def unwanted_words(key, zh, en, ja):
    """[key, the words found] for one text; placeholders do not count."""
    en, ja = (re.sub(r"\{\w+\}", "", text) for text in (en, ja))
    found = [m.group() for lang, text in (("en", en), ("ja", ja)) for m in re.finditer(UNWANTED[lang], text, re.I)]
    if "本机" in zh:
        found += re.findall(r"\b(?:this )?(?:computer|PC)\b", en) + re.findall(r"PC|コンピュータ", ja)
    elif "电脑" in zh:
        found += re.findall(r"(?i)\bthis device\b", en) + re.findall("この端末", ja)
    return [[key, found]] if found else []


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class JoinedFrontTests(unittest.TestCase):
    def node(self, script):
        result = subprocess.run(["node", "-e", HEAD + script], cwd=WEB, capture_output=True, encoding="utf-8",
                                errors="replace", timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_each_page_script_declares_its_shorthands_once(self):
        # The units' parts of a script were joined into one function: T and TN are declared once, at its top.
        for name in ("drawer.js", "chat.js", "mock.js", "setup.js", "devices.js"):
            source = (WEB / name).read_text("utf-8")
            for short in ("T", "TN"):
                with self.subTest(file=name, name=short):
                    found = re.findall(r"^\s*(?:var|let|const) " + short + r"\s*=", source, re.M)
                    self.assertLessEqual(len(found), 1, found)
        planted = "  var T = DotBridgeI18n.T;\n  const T = DotBridgeI18n.T;\n"
        self.assertEqual(len(re.findall(r"^\s*(?:var|let|const) T\s*=", planted, re.M)), 2)

    def test_wire_values_are_only_the_tables_own_entries(self):
        self.node(r"""
const page = openPage("drawer.html", {search: "?preview=1&lang=en", hash: ""});
run(async () => {
  await page.ready;
  const wire = DotBridgeI18n.wire;
  // names an object has by inheritance are not wire values, of a known kind or as a kind
  assert.equal(wire("letter_type", "constructor"), "constructor");
  assert.equal(wire("letter_type", "toString"), "toString");
  assert.equal(wire("constructor", "提问"), "提问");
  assert.equal(wire("constructor", "name"), "name");
  assert.equal(wire("risk", "HIGH"), "High");
  // the read-only reasons the backend stores and compares, shown in the language
  assert.equal(wire("readonly_reason", " 没有推送权限 "), "No push access");
  assert.equal(wire("readonly_reason", "该群协议版本较新，请更新 Dot Bridge"),
               "This group uses a newer protocol. Update Dot Bridge.");
  assert.equal(wire("readonly_reason", "该群为只读"), "This group is read-only.");
  assert.equal(wire("readonly_reason", "该群协议版本不受支持，请更新 Dot Bridge"),
               "This group's protocol version is not supported. Update Dot Bridge.");
  assert.equal(wire("readonly_reason", "Already in the language"), "Already in the language");
  DotBridgeI18n.setLang("ja");
  assert.equal(wire("readonly_reason", "没有推送权限"), "プッシュ権限がありません");
  // the sample group without push access: its tag's tip is the wire value in the language
  await page.settle();
  const tips = document.querySelectorAll("#group-nav-list .pill-awaiting, #group-nav-list .pill-readonly").map(el => el.title);
  assert.ok(tips.includes("プッシュ権限がありません"), tips.join(" | "));
  assert.ok(!tips.includes("没有推送权限"), tips.join(" | "));
  // the same reason as the tip of the read-only group's menu item that it disables
  const roRow = document.querySelectorAll(".group-row").find(row => row.querySelector(".pill-readonly"));
  page.fire(roRow.querySelector(".group-more-btn"), "click");
  await page.settle();
  const menuTips = document.querySelectorAll("#group-context-menu .group-menu-item").map(el => el.title).filter(Boolean);
  assert.ok(menuTips.includes("プッシュ権限がありません"), menuTips.join(" | "));
  assert.ok(!menuTips.includes("没有推送权限"), menuTips.join(" | "));
  await page.settle();
});
""")

    def test_the_tray_setting_says_sign_in_on_windows_and_login_on_macos(self):
        # The platform comes from navigator, as in the window; each run sets it before the page starts.
        self.node(r"""
const setPlatform = platform => Object.defineProperty(globalThis, "navigator",
  {value: {platform, userAgent: platform}, configurable: true, writable: true});
const words = () => [text(byId("setting-tray-label")), byId("setting-tray-btn").getAttribute("aria-label"),
                     text(byId("setting-tray-hint"))];
run(async () => {
  for (const [platform, en, ja] of [
      ["Win32", ["Start tray at sign-in", "Start tray at sign-in"], ["サインイン時にトレイを起動", "サインイン時にトレイを起動"]],
      ["MacIntel", ["Start tray at login", "Start tray at login"], ["ログイン時にトレイを起動", "ログイン時にトレイを起動"]]]) {
    setPlatform(platform);
    const page = openPage("drawer.html", {search: "?preview=1&lang=zh&open=settings", hash: ""});
    await page.ready;
    await page.settle();
    assert.deepEqual(words().slice(0, 2), ["开机常驻托盘", "开机常驻托盘"]);
    DotBridgeI18n.setLang("en");
    assert.deepEqual(words().slice(0, 2), en, platform);
    assert.ok(words()[2].includes(platform === "MacIntel" ? "log in" : "sign in"), words()[2]);
    DotBridgeI18n.setLang("ja");
    assert.deepEqual(words().slice(0, 2), ja, platform);
    // the toast after the switch is turned says the same
    const toasts = [];
    const toastEl = byId("toast");
    page.fire(byId("setting-tray-btn"), "click");
    await page.settle();
    toasts.push(text(toastEl));
    assert.ok(toasts[0].startsWith(platform === "MacIntel" ? "ログイン時" : "サインイン時"), toasts[0]);
    window.DotBridgeData.setTray = () => Promise.resolve({ok: false});
    page.fire(byId("setting-tray-btn"), "click");
    await page.settle();
    assert.equal(text(toastEl), (platform === "MacIntel" ? "ログイン時" : "サインイン時") + "のトレイを変更できませんでした");
    await page.settle();
  }
});
""")

    def test_the_shortcut_line_follows_a_switch_whatever_wrote_it(self):
        # Keys pressed in the field, the buttons under it and an error of parseHotkey: the line keeps its key.
        self.node(r"""
const page = openPage("drawer.html", {search: "?preview=1&lang=zh&open=hotkey", hash: ""});
run(async () => {
  await page.ready;
  const field = byId("hotkey-input");
  const line = () => text(byId("hotkey-feedback"));
  page.fire(field, "keydown", {key: "Control", ctrlKey: true});
  const zhRecording = line();
  DotBridgeI18n.setLang("en");
  assert.notEqual(line(), zhRecording);
  assert.ok(line().includes("Ctrl"), line());
  assert.ok(!/[一-龥]/.test(line()), line());
  page.fire(byId("clear-hotkey-btn"), "click");
  const enCleared = line();
  DotBridgeI18n.setLang("ja");
  assert.notEqual(line(), enCleared);
  assert.ok(/[ぁ-ヿ]/.test(line()), line());
  page.fire(field, "keydown", {key: "k", code: "KeyK", metaKey: true});
  const jaMeta = line();
  assert.ok(byId("hotkey-feedback").classList.contains("is-error"));
  DotBridgeI18n.setLang("en");
  assert.notEqual(line(), jaMeta);
  assert.ok(byId("hotkey-feedback").classList.contains("is-error"));
  // an error from parseHotkey: its error_key is kept, so the line changes with the language
  field.value = "K";
  page.fire(byId("save-hotkey-btn"), "click");
  await page.settle();
  const enError = line();
  assert.equal(enError, DotBridgeI18n.T(window.DotBridgeData.parseHotkey("K").error_key));
  DotBridgeI18n.setLang("ja");
  assert.equal(line(), DotBridgeI18n.T(window.DotBridgeData.parseHotkey("K").error_key));
  assert.notEqual(line(), enError);
  assert.equal(field.value, "K");
  // the default put back, a shortcut recorded, keys that make none
  const lines = {
    reset: () => page.fire(byId("reset-hotkey-btn"), "click"),
    recorded: () => page.fire(field, "keydown", {key: "k", code: "KeyK", ctrlKey: true}),
    invalid: () => page.fire(field, "keydown", {key: "k", code: "KeyK"})
  };
  for (const [name, press] of Object.entries(lines)) {
    press();
    assert.ok(/[ぁ-ヿ]/.test(line()), name + ": " + line());
    DotBridgeI18n.setLang("en");
    assert.ok(line() && !/[ぁ-ヿ一-龥]/.test(line()), name + ": " + line());
    DotBridgeI18n.setLang("ja");
  }
  await page.settle();
});
""")

    def test_upgrade_reasons_are_worded_by_their_code(self):
        # The backend answered in the language of the moment (a zh sentence); reason_code picks our sentence, and a
        # reason without a code we know shows as the backend wrote it.
        self.node(r"""
let language = "zh";
const STATUS = {
  "o/np": {reason: "需要有写权限的成员升级", reason_code: "no_push"},
  "o/old": {reason: "该群协议版本不受支持，请更新 Dot Bridge", reason_code: "unsupported", supported: false},
  "o/other": {reason: "Ask the owner first", reason_code: ""}
};
const page = openPage("drawer.html", {search: "", api: {
  client_handshake: () => ({ok: true, language: "zh"}),
  drawer_data: () => ({ok: true, language, pending: [], groups: Object.keys(STATUS).map(group => ({group, label: group, readonly: true}))}),
  get_settings: () => ({ok: true, language, theme: "light", backend: "claude", options: [{id: "claude", label: "Claude"}],
    languages: [{id: "zh", label: "简体中文"}, {id: "en", label: "English"}, {id: "ja", label: "日本語"}]}),
  set_language: next => { language = next; return {ok: true}; },
  client_upgrade_bridge_status: key => Object.assign({ok: true, key, target_version: "2.0", major: 1, minor: 1,
    supported: true, classification: "older-major", customized: false, available: true, can_upgrade: false,
    has_push: false, readonly: true}, STATUS[key]),
  client_upgrade_bridge_preview: () => ({ok: false})
}});
const titles = () => document.querySelectorAll(".pill-upgrade").map(el => el.title).sort();
run(async () => {
  await page.ready;
  await page.settle();
  assert.deepEqual(titles(), ["Ask the owner first", "该群协议版本不受支持，请更新 Dot Bridge", "需要有写权限的成员升级"]);
  DotBridgeI18n.setLang("en");
  await page.settle();
  assert.deepEqual(titles(), ["A member with write access must upgrade this group.", "Ask the owner first",
                              "This group's protocol version is not supported. Update Dot Bridge."]);
  DotBridgeI18n.setLang("ja");
  await page.settle();
  assert.deepEqual(titles(), ["Ask the owner first", "このグループのプロトコルのバージョンには対応していません。Dot Bridge を更新してください。",
                              "書き込み権限のあるメンバーが更新する必要があります。"]);
});
""")

    def test_leaving_the_device_chat_gives_the_composer_back_in_the_language_shown(self):
        # Switched while a device chat is open, then back to the group chat: the composer reads like the page that
        # was opened in the new language and went back to the same group.
        self.node(r"""
async function leave(lang, switchTo) {
  const page = openPage("chat.html", {search: "?preview=1&lang=" + lang + "&devices=active&device=1", hash: ""});
  await page.ready;
  assert.ok(document.querySelector(".chat-window").classList.contains("is-device-mode"));
  if (switchTo) {
    window.dispatchEvent({type: "storage", key: "dotbridge_v2_language", newValue: JSON.stringify(switchTo)});
    await page.settle();
  }
  assert.ok(await window.DotBridgeV2.prepare({group: "moonfen/field-notes"}), "back in the group chat");
  await page.settle();
  assert.ok(!document.querySelector(".chat-window").classList.contains("is-device-mode"));
  const words = [byId("composer-input").getAttribute("placeholder"), text(byId("composer-send"))];
  await page.settle();
  return words;
}
run(async () => {
  const zh = await leave("zh");
  const en = await leave("en");
  assert.notDeepEqual(en, zh);
  assert.ok(en.every(w => w && !/[一-龥]/.test(w)), en.join(" | "));
  assert.deepEqual(await leave("zh", "en"), en);
  assert.deepEqual(await leave("en", "ja"), await leave("ja"));
});
""")

    def test_a_busy_lock_is_said_in_the_language(self):
        # Another operation holds the lock: the backend sends code "busy" (its error is a sentence of the moment).
        self.node(r"""
let language = "en";
let reply = {ok: false, code: "busy", error: "正在处理上一个操作"};
const page = openPage("drawer.html", {search: "?open=update", api: {
  client_handshake: () => ({ok: true, language}),
  drawer_data: () => ({ok: true, language, pending: [], groups: [{group: "o/rw", label: "RW"}]}),
  get_settings: () => ({ok: true, language, theme: "light", backend: "claude", options: [{id: "claude", label: "Claude"}],
    languages: [{id: "zh", label: "简体中文"}, {id: "en", label: "English"}, {id: "ja", label: "日本語"}]}),
  set_language: next => { language = next; return {ok: true}; },
  client_upgrade_bridge_status: key => ({ok: true, key, available: false}),
  client_update_status: () => ({ok: true, current: "0.10.0", available: "0.11.0", notes: "Notes", can_install: true,
    last_check: null, error: null}),
  client_update_preview: () => ({ok: true, version: "0.11.0", notes: "Notes", can_install: true,
    files: {added: [], modified: ["a.py"], removed: []}, model_opinion: null, preview_hash: "a".repeat(64)}),
  client_update_install: () => reply
}});
document.contains = node => Boolean(node && node.isConnected);   // fake_dom has no document.contains
const errors = () => document.querySelectorAll("#app-update-modal .upgrade-error-text").map(el => text(el));
run(async () => {
  await page.ready;
  await page.settle();
  const install = async () => {
    page.fire(byId("app-update-confirm-open-btn"), "click");
    await page.settle();
    page.fire(byId("app-update-confirm-yes-btn"), "click");
    await page.settle();
  };
  await install();
  assert.deepEqual(errors(), ["Another operation is running. Try again later."]);
  DotBridgeI18n.setLang("ja");                           // the switch asks for the preview again
  await page.settle();
  assert.deepEqual(errors(), []);
  await install();
  assert.deepEqual(errors(), ["別の操作を実行中です。しばらくしてから再試行してください。"]);
});
""")

    def test_a_note_in_the_file_list_shows_its_label_and_keeps_its_path(self):
        # A file entry that is a note (the comparison could not be made) carries a label in the language; the row
        # shows the label and still asks for the change by its path.
        self.node(r"""
const NOTE = "无法与上次记录的提交比较，请手动检查改动";
const LABEL = {zh: NOTE, en: "Could not compare with the last recorded commit. Check the changes by hand.",
               ja: "前回記録したコミットと比較できませんでした。変更を手動で確認してください。"};
const page = openPage("chat.html", {search: "?preview=1&lang=en&open=warning", hash: ""});
run(async () => {
  await page.ready;
  const chat = window.DotBridgeData.chat;
  window.DotBridgeData.chat = function () {
    return Promise.resolve(chat.apply(this, arguments)).then(data => {
      (data.warnings || []).forEach(w => {
        if (Array.isArray(w.files) && !w.files.some(f => f.path === NOTE)) {
          w.files = [{path: NOTE, label: LABEL[DotBridgeI18n.lang()], status: "M"}].concat(w.files);
        }
      });
      return data;
    });
  };
  await window.DotBridgeV2.refresh(true);
  await page.settle();
  const rows = () => document.querySelectorAll(".warning-file-item").map(item => item.querySelector(".warning-file-path"));
  const note = rows().find(el => el.textContent === LABEL.en);
  assert.ok(note, rows().map(el => el.textContent).join(" | "));
  assert.equal(note.title, LABEL.en);
  assert.ok(!rows().some(el => el.textContent === NOTE || el.title === NOTE));
  const asked = [];
  window.DotBridgeData.getChange = (group, sha, path) => {
    asked.push(path);
    return Promise.resolve({ok: true, explain_status: "none", diff: null, diff_note: ""});
  };
  page.fire(note.closest(".warning-file-item").querySelector(".warning-file-row"), "click");
  await page.settle();
  assert.deepEqual(asked, [NOTE]);
});
""")

    def test_every_place_with_an_upgrade_reason_words_it_by_its_code(self):
        # One group that cannot upgrade: the banner, its group menu, and its chip and text in the modal. The backend
        # answered in zh before the switch, and a reason with a known code is not asked for again.
        self.node(r"""
const WORDS = {no_push: "A member with write access must upgrade this group.",
               unsupported: "This group's protocol version is not supported. Update Dot Bridge."};
run(async () => {
  for (const code of ["no_push", "unsupported"]) {
    let language = "zh", asked = 0;
    const page = openPage("drawer.html", {search: "?open=upgrade&group=o/g", api: {
      client_handshake: () => ({ok: true, language: "zh"}),
      drawer_data: () => ({ok: true, language, pending: [], groups: [{group: "o/g", label: "G", readonly: true}]}),
      client_upgrade_bridge_status: key => { asked += 1; return {ok: true, key, target_version: "2.0", major: 1, minor: 1,
        supported: code !== "unsupported", classification: "older-major", customized: false, available: true,
        can_upgrade: false, has_push: false, readonly: true, reason: "后端写的原因", reason_code: code}; }
    }});
    await page.ready;
    await page.settle();
    const before = asked;
    language = "en";
    DotBridgeI18n.setLang("en");
    await page.settle();
    assert.equal(asked, before, "not asked again");
    const chip = document.querySelector("#upgrade-modal .upgrade-state-chip").title;
    const desc = text(document.querySelector(".upgrade-readonly-desc"));
    const banner = text(document.querySelector(".upgrade-banner-reason"));
    page.fire(document.querySelector(".group-more-btn"), "click");
    const menu = document.querySelectorAll("#group-context-menu .group-menu-item").map(el => el.title);
    assert.deepEqual([chip, banner, menu.includes(WORDS[code])], [WORDS[code], WORDS[code], true], code);
    assert.ok(code === "unsupported" ? desc === WORDS[code] : desc && !/[一-龥]/.test(desc), desc);
    assert.ok(!menu.some(t => /[一-龥]/.test(t)), menu.join(" | "));
    await page.settle();
  }
});
""")

    def test_a_switch_leaves_an_open_device_chat_alone(self):
        # The preview fetches the group chat's sample data again after a switch. Under an open device chat that would
        # read the preferences too, which still hold the language before the switch, and turn the page back.
        self.node(r"""
async function switched(query) {
  const page = openPage("chat.html", {search: "?preview=1&lang=zh" + query, hash: ""});
  await page.ready;
  await page.settle();
  const asked = [];
  for (const name of ["chatTarget", "preferences", "chat"]) {
    const real = window.DotBridgeData[name];
    window.DotBridgeData[name] = function () { asked.push(name); return real.apply(this, arguments); };
  }
  window.dispatchEvent({type: "storage", key: "dotbridge_v2_language", newValue: JSON.stringify("en")});
  await page.settle();
  await page.settle();
  return [asked, DotBridgeI18n.lang(), document.querySelector(".chat-window").classList.contains("is-device-mode")];
}
run(async () => {
  assert.deepEqual(await switched("&devices=active&device=1"), [[], "en", true]);
  assert.deepEqual(await switched(""), [["chatTarget", "chat"], "en", false]);
});
""")

    def test_the_preview_answers_like_the_backend_after_an_invitation_and_a_leave(self):
        # status is a wire value whatever the language; the invitation also carries the sentence for the toast.
        self.node(r"""
const page = openPage("drawer.html", {search: "?preview=1&lang=en", hash: ""});
run(async () => {
  await page.ready;
  const data = window.DotBridgeData;
  const invite = await data.invitePreview("moonfen/field-notes", "newbie");
  const invited = await data.inviteConfirm("moonfen/field-notes", "newbie", invite.preview_hash, true);
  assert.deepEqual([invited.status, invited.message], ["已邀请", "Invitation sent to newbie."]);
  const leave = await data.leaveGroupPreview("moonfen/field-notes");
  const left = await data.leaveGroupConfirm("moonfen/field-notes", leave.preview_hash, true);
  assert.equal(left.status, "已退出");
  assert.deepEqual([DotBridgeI18n.wire("api_status", left.status), DotBridgeI18n.wire("api_status", invited.status)],
                   ["Left", "Invited"]);
  await page.settle();
});
""")

    def test_words_the_interface_does_not_use(self):
        # One word for one thing in every catalog and named table, lists inside the tables included.
        result = subprocess.run(["node", "-e", ALL_TEXTS, json.dumps({name: [m[4:m.index(" = ")] for m in marks]
                                                                      for name, marks in static.NAMED_TABLES.items()})],
                                cwd=WEB, capture_output=True, encoding="utf-8", errors="replace", timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = json.loads(result.stdout)
        sources = {source.split(":")[0] for source, *_ in rows}
        self.assertLessEqual(set(static.NAMED_TABLES) | {p.name for p in (WEB / "i18n").glob("*.js")}, sources)
        self.assertTrue(any(key.startswith("ai_skip_dialog_points.") for _, key, *_ in rows), "lists are read too")
        self.assertEqual([found for row in rows for found in unwanted_words(*row[1:])], [])
        for planted in (("a", "", "Reset device roster", ""), ("a", "", "", "メンバー名簿"), ("a", "", "", "デバイス名"),
                        ("a", "", "Needs write permission", ""), ("a", "本机已有的", "already on this computer", ""),
                        ("a", "新电脑", "", "この端末"), ("a", "", "Do not disturb", "")):
            self.assertEqual(len(unwanted_words(*planted)), 1, planted)
        self.assertEqual(unwanted_words("a", "", "Press {hotkey}", "ブラウザのデバイス認証"), [])


if __name__ == "__main__":
    unittest.main()
