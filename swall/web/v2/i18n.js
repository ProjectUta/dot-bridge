/* Dot Bridge v2: interface language for the sidebar, the chat card and setup.
 * Catalogs live in i18n/<ns>.js, one DotBridgeI18n.add("<ns>", {...}) each, loaded before mock.js.
 * Catalog values are plain text: put them on the page with textContent or setAttribute only.
 * The language itself is DotBridgeData.language; setLang() changes it and redraws. */
(function (root) {
  "use strict";

  var LANGS = ["zh", "en", "ja"];
  var HTML_LANG = { zh: "zh-CN", en: "en", ja: "ja" };
  var PLURAL_ONE = { en: true };
  var PLACEHOLDER = /\{([a-zA-Z0-9_]+)\}/g;
  var catalogs = {};
  var listeners = [];
  var ownLang = "zh";
  var changes = 0;

  // Wire values stay as the backend and the letter format write them; only their display goes through a key.
  /* i18n-exempt-begin: wire values (letter types, join status, announcement risk, API status, read-only reasons, group purposes) */
  var WIRE = {
    letter_type: { "提问": "common.letter_type_question", "请求": "common.letter_type_request",
      "交接": "common.letter_type_handoff", "回复": "common.letter_type_reply", "闲聊": "common.letter_type_chat" },
    join_status: { "将加入": "common.join_status_will_join", "只读加入": "common.join_status_read_only",
      "已添加": "common.join_status_added", "已加入": "common.join_status_joined",
      "多个群": "common.join_status_groups" },
    risk: { "低": "common.risk_low", "中": "common.risk_medium", "高": "common.risk_high",
      low: "common.risk_low", medium: "common.risk_medium", high: "common.risk_high" },
    file_status: { a: "common.file_status_added", added: "common.file_status_added",
      d: "common.file_status_deleted", deleted: "common.file_status_deleted",
      m: "common.file_status_modified", modified: "common.file_status_modified",
      r: "common.file_status_renamed", renamed: "common.file_status_renamed" },
    // No page shows these today; the preview answers with them as the backend does.
    api_status: { "已建桥": "common.api_status_bridge_created", "已邀请": "common.api_status_invited",
      "已退出": "common.api_status_left" },
    readonly_reason: { "没有推送权限": "common.readonly_reason_no_push",
      "该群协议版本较新，请更新 Dot Bridge": "common.readonly_reason_newer_protocol",
      "该群为只读": "common.readonly_reason_read_only",
      "该群协议版本不受支持，请更新 Dot Bridge": "common.readonly_reason_unsupported_protocol" },
    // What a group is for, as GROUP.md writes it (swall/groupinfo.py PURPOSES).
    group_purpose: { "开发": "common.group_purpose_dev", "闲聊": "common.group_purpose_chat",
      "其他": "common.group_purpose_other" }
  };
  /* i18n-exempt-end */

  function hasOwn(obj, key) {
    return Boolean(obj) && Object.prototype.hasOwnProperty.call(obj, key);
  }

  function currentWindow() {
    return typeof window !== "undefined" ? window : null;
  }

  function currentDocument() {
    return typeof document !== "undefined" && document ? document : null;
  }

  function normalize(code) {
    return LANGS.indexOf(code) !== -1 ? code : "zh";
  }

  function lang() {
    var win = currentWindow();
    return win && win.DotBridgeData ? normalize(win.DotBridgeData.language) : ownLang;
  }

  function add(ns, table) {
    catalogs[ns] = table || {};
  }

  function lookup(key, code) {
    var dot = String(key).indexOf(".");
    var table = dot > 0 ? catalogs[key.slice(0, dot)] : null;
    var name = dot > 0 ? key.slice(dot + 1) : "";
    if (!table) return undefined;
    if (hasOwn(table[code], name)) return table[code][name];
    if (hasOwn(table.zh, name)) return table.zh[name];
    return undefined;
  }

  function has(key) {
    return lookup(key, lang()) !== undefined;
  }

  function format(text, vars) {
    if (!vars) return text;
    return String(text).replace(PLACEHOLDER, function (match, name) {
      return hasOwn(vars, name) && vars[name] !== undefined && vars[name] !== null ? String(vars[name]) : match;
    });
  }

  function pick(value, code, n) {
    if (!value || typeof value !== "object") return value;
    if (PLURAL_ONE[code] && n === 1 && hasOwn(value, "one")) return value.one;
    return hasOwn(value, "other") ? value.other : value.one;
  }

  // T("ns.key", {name: value}): the text in the current language, then zh, then the key itself.
  function T(key, vars) {
    var code = lang();
    var value = lookup(key, code);
    if (value === undefined) return String(key);
    return format(pick(value, code, null), vars);
  }

  // TN("ns.key", n, vars): a value may be {"one": "...", "other": "..."}; en picks "one" for n === 1.
  // {n} in the text is the count unless vars gives its own n.
  function TN(key, n, vars) {
    var code = lang();
    var value = lookup(key, code);
    if (value === undefined) return String(key);
    var all = { n: n };
    if (vars) Object.keys(vars).forEach(function (name) { all[name] = vars[name]; });
    return format(pick(value, code, n), all);
  }

  // parts("ns.key", {name: node or text}): pieces in order, for a name in bold or a link inside a sentence.
  function parts(key, map) {
    var text = T(key);
    var out = [];
    var last = 0;
    text.replace(PLACEHOLDER, function (match, name, offset) {
      if (!hasOwn(map, name)) return match;
      if (offset > last) out.push(text.slice(last, offset));
      var value = map[name];
      out.push(value === null || value === undefined ? "" : (typeof value === "object" ? value : String(value)));
      last = offset + match.length;
      return match;
    });
    if (last < text.length) out.push(text.slice(last));
    return out;
  }

  // fill(el, "ns.key", map): replaces el's children with parts(); text pieces become text nodes.
  function fill(el, key, map) {
    var doc = currentDocument();
    while (el.firstChild) el.removeChild(el.firstChild);
    parts(key, map).forEach(function (piece) {
      el.appendChild(typeof piece === "string" ? doc.createTextNode(piece) : piece);
    });
    return el;
  }

  // wire("risk", "高"): the display text of a wire value (surrounding spaces ignored); an unknown value is
  // shown as it is, trimmed.
  function wire(kind, value) {
    var table = hasOwn(WIRE, kind) ? WIRE[kind] : null;
    var raw = value === null || value === undefined ? "" : String(value).trim();
    var lower = raw.toLowerCase();
    var key = table && (hasOwn(table, raw) ? table[raw] : (hasOwn(table, lower) ? table[lower] : null));
    return key ? T(key) : raw;
  }

  function listSep() {
    return T("common.list_sep");
  }

  // relTime(seconds ago): "刚刚", "5 分钟前" ... "2 年前" in the current language.
  function relTime(sec) {
    if (typeof sec !== "number" || !isFinite(sec)) return "";
    var s = Math.floor(sec);
    if (s < 60) return T("common.time_just_now");
    if (s < 3600) return T("common.time_min_ago", { n: Math.floor(s / 60) });
    if (s < 86400) return T("common.time_hour_ago", { n: Math.floor(s / 3600) });
    var days = Math.floor(s / 86400);
    if (days < 30) return T("common.time_day_ago", { n: days });
    if (days < 365) return T("common.time_month_ago", { n: Math.floor(days / 30) });
    return T("common.time_year_ago", { n: Math.floor(days / 365) });
  }

  // apply(root): static markup. data-i18n="ns.key" sets the text, data-i18n-attr="title:ns.a;aria-label:ns.b"
  // sets attributes. Elements marked data-i18n-js belong to page scripts and are left alone.
  function apply(rootEl) {
    var scope = rootEl || currentDocument();
    if (!scope || typeof scope.querySelectorAll !== "function") return;
    var nodes = Array.prototype.slice.call(scope.querySelectorAll("[data-i18n], [data-i18n-attr]"));
    if (typeof scope.matches === "function" && scope.matches("[data-i18n], [data-i18n-attr]")) nodes.unshift(scope);
    nodes.forEach(function (el) {
      if (el.hasAttribute("data-i18n-js")) return;
      var key = el.getAttribute("data-i18n");
      if (key) {
        var text = T(key);
        if (el.textContent !== text) el.textContent = text;
      }
      var spec = el.getAttribute("data-i18n-attr");
      if (!spec) return;
      spec.split(";").forEach(function (pair) {
        var colon = pair.indexOf(":");
        var name = colon > 0 ? pair.slice(0, colon).trim() : "";
        var attrKey = colon > 0 ? pair.slice(colon + 1).trim() : "";
        if (name && attrKey) el.setAttribute(name, T(attrKey));
      });
    });
  }

  function onChange(fn) {
    if (typeof fn !== "function") return function () {};
    listeners.push(fn);
    return function () {
      var at = listeners.indexOf(fn);
      if (at !== -1) listeners.splice(at, 1);
    };
  }

  // setLang(code): stores the language in DotBridgeData.language, sets <html lang>, applies static markup,
  // then, when the language really changed, calls every onChange(fn) as fn(next, previous) in order.
  function setLang(code) {
    var next = normalize(code);
    var previous = lang();
    var win = currentWindow();
    if (win && win.DotBridgeData) win.DotBridgeData.language = next;
    ownLang = next;
    var doc = currentDocument();
    if (doc && doc.documentElement && typeof doc.documentElement.setAttribute === "function") {
      doc.documentElement.setAttribute("lang", HTML_LANG[next]);
    }
    apply(doc);
    if (next !== previous) {
      changes += 1;
      listeners.slice().forEach(function (fn) {
        try {
          fn(next, previous);
        } catch (err) {
          // One broken redraw must not stop the others; report it without blocking the caller.
          setTimeout(function () { throw err; }, 0);
        }
      });
    }
    return next;
  }

  // changeCount(): how many times setLang has changed the language on this page. A reply that set out before
  // a change can tell, and must not move the language back to what it was when it set out.
  function changeCount() {
    return changes;
  }

  var api = {
    LANGS: LANGS.slice(),
    add: add,
    message: function (ns, key, vars, code) {
      return format(lookup(ns + "." + key, code || lang()) || key, vars);
    },
    has: has,
    T: T,
    TN: TN,
    parts: parts,
    fill: fill,
    wire: wire,
    apply: apply,
    lang: lang,
    setLang: setLang,
    changeCount: changeCount,
    onChange: onChange,
    listSep: listSep,
    relTime: relTime
  };
  root.DotBridgeI18n = api;
  var win = currentWindow();
  if (win && win !== root) win.DotBridgeI18n = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
