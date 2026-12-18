"use strict";
// A small DOM for node tests of the v2 pages: a real tree with text, attributes, classes, events and simple
// selectors (tag, *, #id, .class, [attr], [attr=value], :not(...), :disabled, :focus-visible after
// document.focusVisible = true, descendant, comma). It is not a
// browser; it is enough to run drawer.js, chat.js, devices.js and mock.js against it and read what they show.
//
//   const page = require("../../../tests/fake_dom.js").openPage("chat.html", {api: {chat_data: () => ...}});
//   await page.ready; page.text(document.querySelector(".msg-to"));
// or, for a script without its page: install({search: "?preview=1&lang=en"}) and require the scripts.
//
// With install() alone, getElementById creates an element (in <body>) for an id the scripts ask for and the
// test did not build, so they find every element of their HTML. openPage() has the real markup and answers
// null for an unknown id, as a browser does (strictIds), so a mistyped id in a test fails instead of firing at
// a new empty element. Timers are kept, not run: call dom.runTimers() to run them.

class FakeNode {
  constructor(doc) { this.ownerDocument = doc; this.parentNode = null; this.childNodes = []; }
  get parentElement() { return this.parentNode && this.parentNode.nodeType === 1 ? this.parentNode : null; }
  get firstChild() { return this.childNodes[0] || null; }
  get lastChild() { return this.childNodes[this.childNodes.length - 1] || null; }
  get nextSibling() { return this._sibling(1); }
  get previousSibling() { return this._sibling(-1); }
  _sibling(step) {
    if (!this.parentNode) return null;
    const list = this.parentNode.childNodes;
    return list[list.indexOf(this) + step] || null;
  }
  get isConnected() {
    let n = this;
    while (n.parentNode) n = n.parentNode;
    return n === this.ownerDocument;
  }
  remove() { if (this.parentNode) this.parentNode.removeChild(this); }
  replaceWith(...nodes) {
    const parent = this.parentNode;
    if (!parent) return;
    nodes.forEach(node => parent.insertBefore(this._node(node), this));
    parent.removeChild(this);
  }
  _node(node) { return typeof node === "string" ? this.ownerDocument.createTextNode(node) : node; }
  isEqualNode(node) {
    if (!node || node.nodeName !== this.nodeName) return false;
    if (this.nodeType === 3) return node.nodeValue === this.nodeValue;
    const names = Object.keys(this.attrs);
    return names.length === Object.keys(node.attrs).length && names.every(name => this.attrs[name] === node.attrs[name]) &&
      this.disabled === node.disabled && this.childNodes.length === node.childNodes.length &&
      this.childNodes.every((child, i) => child.isEqualNode(node.childNodes[i]));
  }
}

class FakeText extends FakeNode {
  constructor(doc, text) { super(doc); this.nodeType = 3; this.nodeName = "#text"; this.nodeValue = String(text); }
  get textContent() { return this.nodeValue; }
  set textContent(value) { this.nodeValue = String(value); }
  get data() { return this.nodeValue; }
  cloneNode() { return new FakeText(this.ownerDocument, this.nodeValue); }
}

const REFLECTED = ["id", "title", "placeholder", "alt", "type", "href", "src", "role", "name", "htmlFor"];

class FakeElement extends FakeNode {
  constructor(doc, tag) {
    super(doc);
    this.nodeType = 1;
    this.tagName = String(tag).toUpperCase();
    this.nodeName = this.tagName;
    this.localName = String(tag).toLowerCase();
    this.attrs = {};
    this.style = {setProperty(name, value) { this[name] = value; }, removeProperty(name) { delete this[name]; }};
    this.listeners = {};
    this.value = "";
    this.disabled = false;
    this.hidden = false;
    this.checked = false;
    this.tabIndex = -1;
    this.scrollTop = 0;
    this.scrollLeft = 0;
    this.scrollHeight = 0;
    this.clientHeight = 0;
    this.clientWidth = 0;
    this.offsetWidth = 0;
    this.offsetHeight = 0;
    const el = this;
    this.classList = {
      add(...names) { el.className = unique(el._classes().concat(names)).join(" "); },
      remove(...names) { el.className = el._classes().filter(c => !names.includes(c)).join(" "); },
      contains(name) { return el._classes().includes(name); },
      toggle(name, force) {
        const on = force === undefined ? !this.contains(name) : Boolean(force);
        if (on) this.add(name); else this.remove(name);
        return on;
      },
      get length() { return el._classes().length; }
    };
    this.dataset = new Proxy({}, {
      get: (_t, key) => typeof key === "string" ? el.attrs["data-" + dashed(key)] : undefined,
      set: (_t, key, value) => { el.attrs["data-" + dashed(key)] = String(value); return true; },
      deleteProperty: (_t, key) => { delete el.attrs["data-" + dashed(key)]; return true; },
      has: (_t, key) => ("data-" + dashed(key)) in el.attrs,
      ownKeys: () => Object.keys(el.attrs).filter(k => k.startsWith("data-")).map(k => camel(k.slice(5))),
      getOwnPropertyDescriptor: (_t, key) => ({enumerable: true, configurable: true, value: el.attrs["data-" + dashed(key)]})
    });
  }
  _classes() { return (this.attrs.class || "").split(/\s+/).filter(Boolean); }
  get className() { return this.attrs.class || ""; }
  set className(value) { this.attrs.class = String(value); }
  get children() { return this.childNodes.filter(n => n.nodeType === 1); }
  get firstElementChild() { return this.children[0] || null; }
  get lastElementChild() { const c = this.children; return c[c.length - 1] || null; }
  get nextElementSibling() {
    if (!this.parentNode) return null;
    const list = this.parentNode.children;
    return list[list.indexOf(this) + 1] || null;
  }
  get childElementCount() { return this.children.length; }
  get options() { return this.querySelectorAll("option"); }
  get textContent() { return this.childNodes.map(n => n.textContent).join(""); }
  set textContent(value) {
    this.childNodes.slice().forEach(n => this.removeChild(n));
    if (value !== "" && value !== null && value !== undefined) this.appendChild(this.ownerDocument.createTextNode(value));
  }
  get innerText() { return this.textContent; }
  set innerText(value) { this.textContent = value; }
  get innerHTML() { return this.textContent; }
  set innerHTML(value) {
    if (String(value) !== "") throw new Error("fake_dom: innerHTML is not supported; pages use textContent");
    this.textContent = "";
  }
  getAttribute(name) { return Object.prototype.hasOwnProperty.call(this.attrs, name) ? this.attrs[name] : null; }
  setAttribute(name, value) { this.attrs[name] = String(value); }
  hasAttribute(name) { return Object.prototype.hasOwnProperty.call(this.attrs, name); }
  removeAttribute(name) { delete this.attrs[name]; }
  toggleAttribute(name, force) {
    const on = force === undefined ? !this.hasAttribute(name) : Boolean(force);
    if (on) this.setAttribute(name, ""); else this.removeAttribute(name);
    return on;
  }
  appendChild(node) { return this.insertBefore(node, null); }
  append(...nodes) { nodes.forEach(node => this.appendChild(this._node(node))); }
  prepend(...nodes) { const first = this.firstChild; nodes.forEach(node => this.insertBefore(this._node(node), first)); }
  insertBefore(node, ref) {
    if (node.nodeType === 11) {
      node.childNodes.slice().forEach(child => this.insertBefore(child, ref));
      return node;
    }
    if (node.parentNode) node.parentNode.removeChild(node);
    const at = ref ? this.childNodes.indexOf(ref) : -1;
    if (at === -1) this.childNodes.push(node); else this.childNodes.splice(at, 0, node);
    node.parentNode = this;
    return node;
  }
  removeChild(node) {
    const at = this.childNodes.indexOf(node);
    if (at !== -1) this.childNodes.splice(at, 1);
    node.parentNode = null;
    return node;
  }
  replaceChildren(...nodes) { this.textContent = ""; this.append(...nodes); }
  cloneNode(deep) {
    const copy = this.ownerDocument.createElement(this.localName);
    Object.assign(copy.attrs, this.attrs);
    if (deep) this.childNodes.forEach(n => copy.appendChild(n.cloneNode(true)));
    return copy;
  }
  contains(node) { for (let n = node; n; n = n.parentNode) if (n === this) return true; return false; }
  _descendants() {
    const out = [];
    const walk = n => n.childNodes.forEach(c => { if (c.nodeType === 1) { out.push(c); walk(c); } });
    walk(this);
    return out;
  }
  querySelectorAll(selector) { return this._descendants().filter(el => matches(el, selector, this)); }
  querySelector(selector) { return this.querySelectorAll(selector)[0] || null; }
  matches(selector) { return matches(this, selector, null); }
  closest(selector) { for (let n = this; n && n.nodeType === 1; n = n.parentNode) if (matches(n, selector, null)) return n; return null; }
  addEventListener(type, fn) { (this.listeners[type] = this.listeners[type] || []).push(fn); }
  removeEventListener(type, fn) { this.listeners[type] = (this.listeners[type] || []).filter(f => f !== fn); }
  dispatchEvent(event) {
    if (!event.target) event.target = this;
    event.currentTarget = this;
    (this.listeners[event.type] || []).slice().forEach(fn => fn.call(this, event));
    if (event.bubbles && !event.stopped && this.parentNode && this.parentNode.dispatchEvent) this.parentNode.dispatchEvent(event);
    return !event.defaultPrevented;
  }
  click() { this.dispatchEvent(makeEvent("click", {bubbles: true})); }
  focus() { this.ownerDocument.activeElement = this; }
  blur() { if (this.ownerDocument.activeElement === this) this.ownerDocument.activeElement = this.ownerDocument.body; }
  select() {}
  setSelectionRange() {}
  scrollIntoView() {}
  scrollTo() {}
  animate() { return {finished: Promise.resolve(), cancel() {}, play() {}, pause() {}, effect: {getTiming: () => ({duration: 0})}}; }
  getBoundingClientRect() { return {top: 0, bottom: 0, left: 0, right: 0, width: 0, height: 0, x: 0, y: 0}; }
  checkVisibility() { return !this.closest(".is-hidden-el, .is-hidden, [hidden]"); }
}
REFLECTED.forEach(prop => {
  const attr = prop === "htmlFor" ? "for" : prop;
  Object.defineProperty(FakeElement.prototype, prop, {
    get() { return this.getAttribute(attr) || ""; },
    set(value) { this.setAttribute(attr, value); }
  });
});

function unique(list) { return list.filter((item, i) => list.indexOf(item) === i); }
function dashed(key) { return String(key).replace(/[A-Z]/g, c => "-" + c.toLowerCase()); }
function camel(key) { return key.replace(/-([a-z])/g, (_m, c) => c.toUpperCase()); }

function makeEvent(type, init) {
  return Object.assign({type, bubbles: false, defaultPrevented: false, stopped: false,
    preventDefault() { this.defaultPrevented = true; }, stopPropagation() { this.stopped = true; },
    stopImmediatePropagation() { this.stopped = true; }}, init || {});
}

// ---- selectors

function splitTop(text, sep) {
  const out = [];
  let depth = 0, quote = null, cur = "";
  for (const c of text) {
    if (quote) { cur += c; if (c === quote) quote = null; continue; }
    if (c === "\"" || c === "'") { quote = c; cur += c; continue; }
    if (c === "(" || c === "[") depth++;
    if (c === ")" || c === "]") depth--;
    if (depth === 0 && sep.test(c)) { if (cur.trim()) out.push(cur.trim()); cur = ""; continue; }
    cur += c;
  }
  if (cur.trim()) out.push(cur.trim());
  return out;
}

function matchCompound(el, compound) {
  let rest = compound;
  const tag = /^([a-zA-Z][\w-]*|\*)/.exec(rest);
  if (tag) {
    if (tag[1] !== "*" && el.localName !== tag[1].toLowerCase()) return false;
    rest = rest.slice(tag[0].length);
  }
  while (rest) {
    let m;
    if ((m = /^#([\w-]+)/.exec(rest))) {
      if (el.getAttribute("id") !== m[1]) return false;
    } else if ((m = /^\.([\w-]+)/.exec(rest))) {
      if (!el.classList.contains(m[1])) return false;
    } else if ((m = /^\[([\w-]+)(?:([~^$*|]?=)["']?([^"'\]]*)["']?)?\]/.exec(rest))) {
      const value = el.getAttribute(m[1]);
      if (value === null) return false;
      if (m[2] === "=" && value !== m[3]) return false;
      if (m[2] === "~=" && !value.split(/\s+/).includes(m[3])) return false;
      if (m[2] === "^=" && !value.startsWith(m[3])) return false;
    } else if ((m = /^:not\(([^()]*)\)/.exec(rest))) {
      if (matchCompound(el, m[1])) return false;
    } else if ((m = /^:disabled/.exec(rest))) {
      if (!el.disabled) return false;
    } else if ((m = /^:focus-visible/.exec(rest))) {
      if (el.ownerDocument.activeElement !== el || !el.ownerDocument.focusVisible) return false;
    } else {
      throw new Error("fake_dom: unsupported selector part " + rest);
    }
    rest = rest.slice(m[0].length);
  }
  return true;
}

function matches(el, selector, scope) {
  return splitTop(selector, /,/).some(group => {
    const parts = splitTop(group.replace(/\s*>\s*/g, " > "), /\s/);
    let i = parts.length - 1;
    if (!matchCompound(el, parts[i])) return false;
    let node = el;
    for (i -= 1; i >= 0; i--) {
      const child = parts[i] === ">";
      if (child) i -= 1;
      let found = null;
      for (let n = node.parentNode; n && n.nodeType === 1 && n !== scope; n = child ? null : n.parentNode) {
        if (matchCompound(n, parts[i])) { found = n; break; }
        if (child) break;
      }
      if (!found) return false;
      node = found;
    }
    return true;
  });
}

// ---- HTML: the page's own markup, so tests see its elements, attributes and default text

const VOID = new Set(["area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"]);
const ENTITIES = {amp: "&", lt: "<", gt: ">", quot: "\"", apos: "'", nbsp: " "};

function decode(text) {
  return text.replace(/&(#x[0-9a-fA-F]+|#\d+|\w+);/g, (all, name) => {
    if (name[0] === "#") return String.fromCodePoint(name[1] === "x" ? parseInt(name.slice(2), 16) : Number(name.slice(1)));
    return Object.prototype.hasOwnProperty.call(ENTITIES, name) ? ENTITIES[name] : all;
  });
}

function parseHtml(doc, html) {
  const token = /<!--[\s\S]*?-->|<!doctype[^>]*>|<\/([a-zA-Z][\w-]*)\s*>|<([a-zA-Z][\w-]*)((?:\s+[^\s=>/]+(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+))?)*)\s*(\/?)>|[^<]+|</gi;
  const attr = /([^\s=>/]+)(?:\s*=\s*("([^"]*)"|'([^']*)'|([^\s>]+)))?/g;
  const stack = [doc.documentElement];
  const top = () => stack[stack.length - 1];
  let m;
  while ((m = token.exec(html))) {
    if (m[0].startsWith("<!")) continue;
    if (m[1]) {                                      // end tag: close up to the matching element
      const name = m[1].toLowerCase();
      for (let i = stack.length - 1; i > 0; i--) {
        if (stack[i].localName === name || (name === "template" && stack[i].template)) { stack.length = i; break; }
      }
      continue;
    }
    if (!m[2]) { if (stack.length > 1 || m[0].trim()) top().appendChild(doc.createTextNode(decode(m[0]))); continue; }
    const name = m[2].toLowerCase();
    const el = name === "html" ? doc.documentElement : name === "head" ? doc.head : name === "body" ? doc.body
      : doc.createElement(name);
    let a;
    attr.lastIndex = 0;
    while ((a = attr.exec(m[3]))) {
      const value = a[3] !== undefined ? a[3] : a[4] !== undefined ? a[4] : a[5] !== undefined ? a[5] : "";
      el.setAttribute(a[1].toLowerCase(), decode(value));
    }
    if (el.hasAttribute("disabled")) el.disabled = true;
    if (el.hasAttribute("hidden")) el.hidden = true;
    if (el.hasAttribute("checked")) el.checked = true;
    if (el.hasAttribute("value")) el.value = el.getAttribute("value");
    if (el === doc.documentElement || el === doc.head || el === doc.body) {
      stack.length = el === doc.documentElement ? 1 : 2;
      if (el !== doc.documentElement) stack[1] = el;
      continue;
    }
    top().appendChild(el);
    if (name === "script" || name === "style") {     // raw text: kept, never run
      const end = html.toLowerCase().indexOf("</" + name, token.lastIndex);
      const stop = end === -1 ? html.length : end;
      if (stop > token.lastIndex) el.appendChild(doc.createTextNode(html.slice(token.lastIndex, stop)));
      token.lastIndex = stop;
      continue;
    }
    if (name === "template") {
      el.content = doc.createDocumentFragment();
      el.content.template = true;
      stack.push(el.content);
      continue;
    }
    if (!VOID.has(name) && !m[4]) stack.push(el);
  }
  doc.querySelectorAll("select").forEach(select => {
    const chosen = select.options.find(o => o.hasAttribute("selected")) || select.options[0];
    if (chosen) select.value = chosen.hasAttribute("value") ? chosen.getAttribute("value") : chosen.textContent;
  });
  doc.querySelectorAll("textarea").forEach(area => { area.value = area.textContent; });
}

// ---- document and window

function install(opts = {}) {
  const timers = [];
  let nextTimer = 1;
  const doc = {
    nodeType: 9, readyState: "complete", listeners: {}, activeElement: null,
    createElement: tag => new FakeElement(doc, tag),
    createElementNS: (_ns, tag) => new FakeElement(doc, tag),
    createTextNode: text => new FakeText(doc, text),
    createDocumentFragment() { const f = new FakeElement(doc, "#fragment"); f.nodeType = 11; return f; },
    getElementById(id) {
      const found = doc.documentElement.querySelector("#" + id);
      if (found || opts.strictIds) return found;
      const el = doc.createElement(opts.tagFor && opts.tagFor[id] || "div");
      el.setAttribute("id", id);
      doc.body.appendChild(el);
      return el;
    },
    querySelectorAll: selector => doc.documentElement.querySelectorAll(selector).concat(
      matches(doc.documentElement, selector, null) ? [doc.documentElement] : []),
    querySelector: selector => doc.querySelectorAll(selector)[0] || null,
    addEventListener(type, fn) { (doc.listeners[type] = doc.listeners[type] || []).push(fn); },
    removeEventListener(type, fn) { doc.listeners[type] = (doc.listeners[type] || []).filter(f => f !== fn); },
    dispatchEvent(event) { (doc.listeners[event.type] || []).slice().forEach(fn => fn(event)); return true; },
    contains: node => doc.documentElement.contains(node),
    get childNodes() { return [doc.documentElement]; },
    get title() { const t = doc.head.querySelector("title"); return t ? t.textContent : ""; },
    set title(value) {
      let t = doc.head.querySelector("title");
      if (!t) { t = doc.createElement("title"); doc.head.appendChild(t); }
      t.textContent = value;
    }
  };
  doc.documentElement = doc.createElement("html");
  doc.documentElement.parentNode = doc;
  doc.head = doc.documentElement.appendChild(doc.createElement("head"));
  doc.body = doc.documentElement.appendChild(doc.createElement("body"));
  doc.activeElement = doc.body;
  if (opts.page) parseHtml(doc, require("node:fs").readFileSync(opts.page, "utf8"));
  const store = new Map();
  const win = {
    location: {protocol: "file:", search: opts.search || "", hash: opts.hash || "", hostname: "", href: "file:///v2/page.html"},
    listeners: {},
    addEventListener(type, fn) { (win.listeners[type] = win.listeners[type] || []).push(fn); },
    removeEventListener(type, fn) { win.listeners[type] = (win.listeners[type] || []).filter(f => f !== fn); },
    dispatchEvent(event) { (win.listeners[event.type] || []).slice().forEach(fn => fn(event)); return true; },
    localStorage: {getItem: key => store.has(key) ? store.get(key) : null, setItem: (key, v) => store.set(key, String(v)),
      removeItem: key => store.delete(key)},
    matchMedia: () => ({matches: false, addEventListener() {}, removeEventListener() {}, addListener() {}}),
    getComputedStyle: () => ({getPropertyValue: () => "", display: "block", visibility: "visible"}),
    getSelection: () => ({isCollapsed: true, toString: () => ""}),
    innerWidth: 1200, innerHeight: 800, devicePixelRatio: 1,
    requestAnimationFrame: () => 1, cancelAnimationFrame() {},
    confirm: () => true
  };
  global.document = doc;
  global.window = win;
  global.requestAnimationFrame = win.requestAnimationFrame;
  global.cancelAnimationFrame = win.cancelAnimationFrame;
  global.getComputedStyle = win.getComputedStyle;
  global.setTimeout = (fn, ms) => { const id = nextTimer++; timers.push({id, fn, ms}); return id; };
  global.clearTimeout = id => { const at = timers.findIndex(t => t.id === id); if (at !== -1) timers.splice(at, 1); };
  global.setInterval = () => nextTimer++;
  global.clearInterval = () => {};
  const tick = () => new Promise(resolve => setImmediate(resolve));
  return {
    document: doc,
    window: win,
    byId: id => doc.getElementById(id),
    text: el => (el ? el.textContent : "").replace(/\s+/g, " ").trim(),
    event: makeEvent,
    fire(el, type, init) { return el.dispatchEvent(makeEvent(type, Object.assign({bubbles: true}, init))); },
    async settle(rounds = 30) { for (let i = 0; i < rounds; i++) await tick(); },
    runTimers() { const due = timers.splice(0); due.forEach(t => t.fn()); return due.length; },
    timers
  };
}

// The page as the app opens it: its markup, then every script it loads, in order, with a fake backend behind
// window.pywebview.api (methods it lacks answer "unavailable" through mock.js). Run from swall/web/v2.
//   const page = require("../../../tests/fake_dom.js").openPage("chat.html", {api: {...}});
//   await page.ready;  // the handshake and the first refresh are done
// Several pages can be opened one after another in one process (each runs its scripts afresh); the globals
// (document, window, DotBridgeI18n) are the latest page's, so let a page settle before opening the next.
function openPage(file, opts = {}) {
  const path = require("node:path");
  const fs = require("node:fs");
  const full = path.resolve(file);
  const dom = install(Object.assign({strictIds: true, hash: "#" + ({"drawer.html": "drawer",
    "chat.html": "chat-window", "setup.html": "setup-window"}[path.basename(full)] || "")}, opts, {page: full}));
  if (opts.api) window.pywebview = {api: opts.api};
  const scripts = [...fs.readFileSync(full, "utf8").matchAll(/<script src="([^"]+)"[^>]*><\/script>/g)].map(m => m[1]);
  scripts.forEach(src => {
    const script = require.resolve(path.resolve(path.dirname(full), src));
    delete require.cache[script];                    // a page opened after another runs its scripts again
    require(script);
  });
  window.dispatchEvent(makeEvent("pywebviewready"));
  dom.scripts = scripts;
  dom.ready = (async () => {
    if (window.DotBridgeV2 && window.DotBridgeV2.ready) await window.DotBridgeV2.ready;
    await dom.settle();
  })();
  return dom;
}

// What a person can read, in page order: the text nodes outside hidden parts (.is-hidden-el, [hidden]) and
// outside `skip` (by default the toast, which comes and goes). CSS is not applied: rules that hide by class
// elsewhere (for example .group-only-el in a device chat) still count as shown.
function visibleTexts(skip = "#toast") {
  return document.querySelectorAll("*")
    .filter(el => !el.closest(".is-hidden-el, [hidden], script, style, template" + (skip ? ", " + skip : "")))
    .flatMap(el => el.childNodes.filter(n => n.nodeType === 3 && n.textContent.trim()).map(n => n.textContent.trim()));
}

// title, aria-label and placeholder of every element that has one, in page order.
function labelledAttrs() {
  return document.querySelectorAll("[title], [aria-label], [placeholder]")
    .filter(el => !el.closest("script, template"))
    .map(el => ["title", "aria-label", "placeholder"].map(name => el.getAttribute(name)));
}

// run(async () => {...}): the test body; an error, or a body that never finishes (a promise nobody settles
// lets node exit 0), makes the script fail.
let running = 0;
process.on("exit", () => {
  if (running && !process.exitCode) {
    console.error("fake_dom: the test body did not finish");
    process.exitCode = 1;
  }
});
function run(body) {
  running += 1;
  return Promise.resolve().then(body).then(() => { running -= 1; },
    error => { running -= 1; console.error(error); process.exitCode = 1; });
}

module.exports = {install, matches, openPage, run, visibleTexts, labelledAttrs};
