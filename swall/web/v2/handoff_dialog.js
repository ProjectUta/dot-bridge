/* Dot Bridge v2: handing off to an AI, for one letter on the chat card, several from the sidebar's menu, and (in
 * parts) a device message and a device card. Two things are shared by all of them:
 * - The saved target ("Hand off by default to", TargetView) with the split button that says what a press does, the
 *   menu that changes it, and the rule for going straight there (open). With one saved, one letter goes there at one
 *   press; "Ask each time" is nothing saved.
 * - The one dialog: where the user is to choose, where something is missing (the saved target has gone, no working
 *   folder, a letter that cannot go, several letters at once), and where going straight there failed. Nothing is
 *   preselected for a saved target this device no longer has. A card's picker also lists each API that is set up
 *   ("api"): it is only sent the handoff file for advice, as its hint says before anything is sent.
 * Once an AI has got a letter (opened with it, or taken in by a running session), the backend marks it as read, as
 * "Mark as read" does. The handoff folder or a copied prompt does not: nobody knows whether an AI got it, so the
 * letter stays. Either way it can go again, elsewhere. A group letter can also go to a Claude Code
 * session already running in its working folder (the next one to speak there, or one chosen): only where the user
 * ticked the hooks that take it in. Linking a folder from here offers the working folder card's reminder tick.
 * Copied for letters of several repositories, each repository's prompt has its own button: they never go into one
 * session together. In the dialog of letters and of a device message, "Always hand off here" saves the target it went
 * to as the default (alwaysTick). Every text from the backend (titles, labels, folders, errors) is put on the page
 * with textContent only. */
(function () {
  "use strict";

  var T = DotBridgeI18n.T;
  var TN = DotBridgeI18n.TN;

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function pad(n) {
    return String(n).padStart(2, "0");
  }

  // A record's time (seconds since the epoch): hh:mm today, MM-DD hh:mm before.
  function timeText(at) {
    if (typeof at !== "number" || !isFinite(at) || at <= 0) return "";
    var d = new Date(at * 1000);
    var now = new Date();
    var hm = pad(d.getHours()) + ":" + pad(d.getMinutes());
    if (d.getFullYear() === now.getFullYear() && d.getMonth() === now.getMonth() && d.getDate() === now.getDate()) {
      return hm;
    }
    return pad(d.getMonth() + 1) + "-" + pad(d.getDate()) + " " + hm;
  }

  // One line for a letter's handoff record: where it went (or what was done instead of going to an AI: the folder
  // opened, the prompt copied, handed to a running session), and when (for one a session took, when it took it).
  // target null: an older version did not say where.
  function recordText(record) {
    if (!record) return "";
    var target = record.target;
    var key;
    var at = record.at;
    if (record.outcome === "queued_for_session") {
      key = "handoff.record_queued";
    } else if (record.outcome === "claimed") {
      key = "handoff.record_claimed";
      at = record.claimed_at || record.at;
    } else if (record.outcome === "unclaimed") {
      // Taken back before a session took it: this letter went elsewhere or was dealt with, or another one of the
      // same handoff file was (this one can go again), or the working folder no longer takes handoffs in.
      key = record.code === "session_ended" ? "handoff.record_session_ended"
        : record.code === "withdrawn" ? "handoff.record_withdrawn"
        : record.code === "withdrawn_other" ? "handoff.record_withdrawn_other"
        : record.code === "withdrawn_folder" ? "handoff.record_withdrawn_folder" : "handoff.record_unclaimed";
    } else if (record.outcome === "legacy") {
      key = !target ? "handoff.record_legacy_unknown"
        : target === "file" ? "handoff.record_legacy_folder" : "handoff.record_legacy";
    } else if (record.outcome === "failed") {
      key = target === "file" ? "handoff.record_failed_folder"
        : target === "clipboard" ? "handoff.record_failed_clipboard" : "handoff.record_failed";
    } else if (record.outcome === "advised") {
      key = "handoff.record_advised";
    } else {
      key = target === "file" ? "handoff.outcome_folder"
        : target === "clipboard" ? "handoff.record_clipboard" : "handoff.record";
    }
    var text = T(key, { label: record.label || "" });
    var when = timeText(at);
    return when ? text + " · " + when : text;
  }

  // The record line under a letter's or a device message's buttons: the last record and a link that opens its
  // handoff file (an API's answer, for advice it gave). record null: the line is kept, empty (reserved, so the
  // first record moves nothing).
  function recordLine(record, onError) {
    var line = el("div", "msg-handoff");
    line.appendChild(el("span", "msg-handoff-text", record ? recordText(record) : ""));
    if (record && record.note) {
      var btn = el("button", "link-btn msg-handoff-note",
        T(record.outcome === "advised" ? "handoff.reply_btn" : "handoff.note_btn"));
      btn.type = "button";
      btn.addEventListener("click", function (ev) {
        ev.stopPropagation();
        Promise.resolve(window.DotBridgeData.openHandoffNote(record.id)).then(function (res) {
          if (!res || res.ok === false) onError((res && res.error) || T("handoff.note_failed"));
        }).catch(function () {
          onError(T("handoff.note_failed"));
        });
      });
      line.appendChild(btn);
    }
    return line;
  }

  // The target of the last record that reached it: preselected when the letter goes again (a failed try is not, nor
  // one no running session took).
  function lastTarget(records) {
    var done = (Array.isArray(records) ? records : []).filter(function (r) {
      return r && r.target && r.outcome !== "failed" && r.outcome !== "unclaimed";
    });
    return done.length ? done[done.length - 1].target : null;
  }

  // What a confirmed handoff did, as the toast says it (HandoffResult or a device handoff's result), and that its
  // target could not be saved as the default (default_error, from alwaysTick's keep).
  function outcomeText(res) {
    var text = doneText(res);
    return res && res.default_error ? T("handoff.default_unsaved", { text: text, error: res.default_error }) : text;
  }

  function doneText(res) {
    if (!res) return T("handoff.failed");
    var rows = Array.isArray(res.results) ? res.results : (res.outcome ? [res] : []);
    var failed = rows.filter(function (row) { return row.outcome === "failed"; });
    var done = rows.length - failed.length;
    if (!done) return res.error || (failed[0] && failed[0].error) || T("handoff.failed");
    if (failed.length) {
      return T("handoff.partial", { done: done, failed: failed.length, error: failed[0].error || "" });
    }
    var outcome = rows[0].outcome;
    var label = (res.target && res.target.label) || "";
    if (outcome === "prefilled") return T("handoff.outcome_prefilled", { label: label });
    if (outcome === "started") return T("handoff.outcome_started", { label: label });
    if (outcome === "folder") return T("handoff.outcome_folder");
    if (outcome === "clipboard") return T("handoff.outcome_clipboard");
    if (outcome === "advised") return T("handoff.outcome_advised", { label: label });
    if (outcome === "queued_for_session") return T("handoff.outcome_queued");
    return T("handoff.failed");
  }

  // How a running session started (SessionStart's source), and the two ways a target can go.
  var SOURCES = { startup: "handoff.source_startup", resume: "handoff.source_resume", clear: "handoff.source_clear",
    compact: "handoff.source_compact", fork: "handoff.source_fork" };
  var MODES = [["new", "handoff.mode_new"], ["running", "handoff.mode_running"]];

  function canRun(option) {
    return Boolean(option && Array.isArray(option.modes) && option.modes.indexOf("running") !== -1);
  }

  // A running session as the session picker lists it: its short ID, when and how it started, its last prompt.
  function sessionText(s) {
    var parts = [T("handoff.session_option", { short: s.short || "" })];
    var started = timeText(s.started_at);
    if (started) {
      parts.push(SOURCES[s.source] ? T("handoff.session_started_how", { time: started, how: T(SOURCES[s.source]) })
        : T("handoff.session_started", { time: started }));
    }
    var active = timeText(s.last_active);
    if (active) parts.push(T("handoff.session_active", { time: active }));
    if (s.title) parts.push(s.title);
    return parts.join(" · ");
  }

  function isAi(option) {
    return Boolean(option && (option.kind === "app" || option.kind === "cli"));
  }

  // An AI target opens in the working folder, so it needs one; not one whose link takes no folder (folder "no").
  function needsFolder(option) {
    return isAi(option) && option.folder !== "no";
  }

  // The target picker: every option the backend lists (TargetView), in its order and with its labels. Preselected:
  // the given one when it is still there, else the saved default, else the suggestion; nothing when the saved one
  // has gone (default_missing), which is then said in its place.
  function targetPicker(view, preferred) {
    var row = el("div", "device-handoff-row");
    var label = el("span", "device-dialog-label", T("handoff.target_label"));
    var select = el("select", "remark-input setting-select device-handoff-select");
    select.setAttribute("aria-label", T("handoff.target_label"));
    row.appendChild(label);
    row.appendChild(select);
    var hint = el("div", "device-dialog-hint handoff-target-hint");
    var missing = el("div", "handoff-default-missing is-hidden-el");
    var current = view;

    function option(id) {
      return ((current && current.options) || []).filter(function (o) { return o.id === id; })[0] || null;
    }

    // Where the chosen target opens, when that is not simply the working folder below.
    function paintHint() {
      var chosen = option(select.value);
      hint.textContent = !chosen ? ""
        : chosen.kind === "file" ? T("handoff.hint_file")
          : chosen.kind === "api" ? T("handoff.hint_api", { host: chosen.host || "" })
          : isAi(chosen) && chosen.project ? T("handoff.hint_project", { project: chosen.project })
            : isAi(chosen) && chosen.folder === "no" ? T("handoff.hint_no_folder")
              : isAi(chosen) && chosen.folder === "unverified" ? T("handoff.hint_unverified") : "";
    }

    function set(nextView, keep) {
      current = nextView || { options: [] };
      var before = keep || select.value;
      while (select.firstChild) select.removeChild(select.firstChild);
      var blank = el("option", "", T("handoff.choose"));
      blank.value = "";
      blank.disabled = true;
      select.appendChild(blank);
      var suggest = !current.default && !current.default_missing ? current.suggested : null;
      (current.options || []).forEach(function (o) {
        var item = el("option", "", o.id === suggest ? T("handoff.suggested", { label: o.label }) : o.label);
        item.value = o.id;
        select.appendChild(item);
      });
      var pick = option(before) ? before
        : current.default_missing ? ""
          : (current.default || suggest || "");
      select.value = option(pick) ? pick : "";
      missing.textContent = current.default_missing && !option(before)
        ? T("handoff.default_missing", { label: current.default_missing_label || current.default_missing }) : "";
      missing.classList.toggle("is-hidden-el", !missing.textContent);
      paintHint();
    }

    select.addEventListener("change", paintHint);
    set(view, preferred);
    return {
      row: row,
      select: select,
      hint: hint,
      missing: missing,
      set: set,
      value: function () { return select.value || ""; },
      option: function () { return option(select.value); }
    };
  }

  // "Always hand off here", under the picker of a letter's and a device message's dialog (a card's has none: it always
  // asks). Never ticked beforehand. off(true) greys it, unticked, while a running session is chosen: the default is a
  // place, not a way there; the user's tick comes back with another way. keep(target, res), after a confirm: with the
  // tick, a target that was reached is saved as the default. The handoff stands when that fails, and its text says so.
  function alwaysTick() {
    var row = el("label", "sheet-check-row handoff-always");
    var box = el("input", "sheet-checkbox");
    var wanted = false;
    box.type = "checkbox";
    box.addEventListener("change", function () { wanted = box.checked; });
    var copy = el("span", "sheet-check-copy");
    copy.appendChild(el("span", "setting-label", T("handoff.always")));
    row.appendChild(box);
    row.appendChild(copy);
    return {
      row: row,
      off: function (on) {
        box.disabled = on;
        box.checked = wanted && !on;
        row.classList.toggle("is-off", on);
        row.title = on ? T("handoff.always_running") : "";
      },
      keep: function (target, res) {
        if (!box.checked || !res || !res.ok) return res;
        var error = "";
        return saveDefault(target, function (text) { error = text; }).then(function () {
          return error ? Object.assign({}, res, { default_error: error }) : res;
        });
      }
    };
  }

  // One group's (or the device messages') working folder: where an AI session for it starts, or a button that
  // links one. label names the group when there are several. linkNote: what linking writes, said under the button
  // (a group's folder gets the sidebar card's sentence on .claude/settings.local.json). linkTick: a group's folder
  // also gets the card's reminder tick above that sentence ({checked, disabled, onChange}), as the setup wizard's link
  // dialog has it: what goes into the folder's Claude settings is the user's to say.
  function folderRow(info, opts) {
    var row = el("div", "device-handoff-row handoff-folder-row");
    var text = info.workspace_state === "linked" ? T("handoff.folder", { folder: info.workspace })
      : info.workspace_state === "invalid" ? T("handoff.folder_invalid") : (opts.missingText || T("handoff.folder_missing"));
    if (opts.label) text = T("handoff.folder_group", { group: opts.label, text: text });
    row.appendChild(el("span", "device-dialog-hint", text));
    if (info.workspace_state !== "linked" && typeof opts.onLink === "function") {
      var btn = el("button", "btn-soft", opts.buttonLabel || T("handoff.link_btn"));
      btn.type = "button";
      btn.addEventListener("click", function () {
        if (!btn.disabled) opts.onLink(btn);
      });
      row.appendChild(btn);
    }
    if (opts.linkTick) {
      var tick = el("label", "sheet-check-row handoff-link-tick");
      var box = el("input", "sheet-checkbox");
      box.type = "checkbox";
      box.checked = Boolean(opts.linkTick.checked);
      box.disabled = Boolean(opts.linkTick.disabled);
      box.addEventListener("change", function () {
        if (typeof opts.linkTick.onChange === "function") opts.linkTick.onChange(box.checked);
      });
      var copy = el("span", "sheet-check-copy");
      copy.appendChild(el("span", "setting-label", T("groupadmin.workdir_hooks_label")));
      tick.appendChild(box);
      tick.appendChild(copy);
      row.appendChild(tick);
    }
    if (opts.linkNote) row.appendChild(el("div", "device-dialog-hint handoff-link-note", opts.linkNote));
    return row;
  }

  // Choose a folder with the system's picker and link it: the group's working folder, or the device messages'
  // folder. done(error) when it has been linked or could not be; nothing when the picker was cancelled.
  function chooseAndLink(start, link, done) {
    Promise.resolve(window.DotBridgeData.chooseWorkdir(start || null)).then(function (picked) {
      if (!picked || picked.ok === false) {
        done(T("handoff.choose_failed"));
        return;
      }
      if (!picked.path) {
        done(null, true);
        return;
      }
      return Promise.resolve(link(picked.path)).then(function (res) {
        done(res && res.ok === false ? (res.error || T("groupadmin.workdir_link_failed")) : null);
      });
    }).catch(function () {
      done(T("groupadmin.workdir_link_failed"));
    });
  }

  var host = null;

  function modalHost() {
    if (!host) host = window.DotBridgeDevices.createModalHost(function () { return DotBridgeI18n.lang(); });
    return host;
  }

  /* ====== The saved target: what the button says and does, and the menu that changes it ====== */

  // One TargetView for the page, the last one heard of. Whatever shows it (the split buttons, their menu, the
  // sidebar's line and its settings) changes with it, wherever it was changed.
  var view = null;
  var watchers = [];
  var going = null;    // the handoff on its way, one at a time: {key, straight, refocus}
  var visits = 0;
  var menu = null;     // the open menu: {key, box, anchor}

  function sameView(a, b) {
    function told(v) {
      return JSON.stringify(v && [(v.options || []).map(function (o) { return [o.id, o.label, o.kind]; }),
        v.default, v.default_missing, v.default_missing_label]);
    }
    return told(a) === told(b);
  }

  function useTargets(next) {
    if (!next || !Array.isArray(next.options) || sameView(next, view)) return;
    view = next;
    closeMenu();
    paintSplits();
    watchers.forEach(function (fn) { fn(); });
  }

  // The option saved as the default, while this device has it; null: each handoff asks.
  function defaultTarget(of) {
    var from = of || view;
    return ((from && from.options) || []).filter(function (o) { return o.id === from.default; })[0] || null;
  }

  // The choices for the default, as every list of them shows it: what this device has, and last "Ask each time"
  // (id "": nothing saved). A saved target this device no longer has comes first, greyed, and is never swapped for
  // another one.
  function defaultRows() {
    if (!view) return [];
    var now = view.default_missing || view.default || "";
    var gone = view.default_missing ? [{ id: view.default_missing, gone: true,
      label: T("shell.handoff_missing", { label: view.default_missing_label || view.default_missing }) }] : [];
    return gone.concat(view.options, [{ id: "", label: T("shell.handoff_ask") }]).map(function (o) {
      return { id: o.id, label: o.label, gone: Boolean(o.gone), current: o.id === now };
    });
  }

  // What a press does, in words: target is the default, or null when the dialog asks.
  function actionText(target, again) {
    if (!target) return T(again ? "handoff.go_ask_again" : "handoff.go_ask");
    if (target.kind === "file") return T("handoff.go_file");
    if (target.kind === "clipboard") return T("handoff.go_clipboard");
    return T(again ? "handoff.go_again" : "handoff.go", { label: target.label });
  }

  // The only place that saves the default. Saved, everything that shows it says so; only a failure is told.
  function saveDefault(id, onError) {
    function failed(res) {
      onError((res && res.error) || T("notices.handoff_failed"));
      watchers.forEach(function (fn) { fn(); });   // a select goes back to what is saved
    }
    return Promise.resolve(window.DotBridgeData.setHandoffDefault(id || null)).then(function (res) {
      if (!res || res.ok === false) failed(res);
      else useTargets(res.targets);
    }).catch(function () { failed(null); });
  }

  // What is on the page has changed (another group or conversation, or the window was closed): the handoff on its
  // way goes on, but its dialog or toast is not shown in another place (open).
  function leave() {
    visits += 1;
    closeMenu();
  }

  // straight: it is to go to the default, and its button says it is on its way. Otherwise the user is only going to be
  // asked: the button is greyed and keeps its words.
  function begin(key, straight) {
    if (going) return false;
    going = { key: key, straight: Boolean(straight), refocus: keepFocus() };
    paintSplits();
    return true;
  }

  function end(key) {
    if (!going || going.key !== key) return;
    var refocus = going.refocus;
    going = null;
    paintSplits();
    refocus();   // greyed, the button lost the focus: the keyboard goes on from it
  }

  // The split button that has the focus may lose it: greyed, or drawn anew once its letter has changed (it was read).
  // The function returned gives it back, to the same part of the button that then stands for the same letter, unless
  // the focus has gone elsewhere.
  function keepFocus() {
    var at = document.activeElement;
    var root = at && at.closest ? at.closest(".handoff-split") : null;
    if (!root) return function () {};
    var key = root.dotBridgeSplit.key;
    var part = at === root.lastChild ? "lastChild" : "firstChild";
    return function () {
      var now = document.activeElement;
      if (now && now !== document.body && now.isConnected) return;
      var split = Array.prototype.filter.call(document.querySelectorAll(".handoff-split"), function (one) {
        return one.dotBridgeSplit.key === key;
      })[0];
      if (split) split[part].focus({ preventScroll: true });
    };
  }

  // Enter held down on a button presses it again and again: only the first one counts.
  function pressOnce(ev) {
    if (ev.key === "Enter" && ev.repeat) ev.preventDefault();
  }

  // Where one press goes without asking: the default the button named (said), while it is still the default and
  // every folder it needs is linked. null: the dialog.
  function straightTo(said, now, folders) {
    var target = defaultTarget(now);
    if (!said || !target || target.id !== said.id) return null;
    return !needsFolder(target) || folders.every(function (f) { return f.workspace_state === "linked"; }) ? target : null;
  }

  // The button of a letter or a device message, in two parts: the main one goes where it says, the small one opens
  // the menu. opts: key (which one: the button drawn again for the same letter has the same), again (handed off
  // before and no longer waiting), waiting (its analysis is not there yet), disabled, onGo(choose: the dialog even
  // with a default), onError(text). It draws itself again when the default changes or a handoff is on its way.
  function splitButton(opts) {
    var root = el("span", "handoff-split");
    var main = el("button", "btn-soft handoff-split-main");
    var more = el("button", "handoff-split-more");
    main.type = more.type = "button";
    var caret = el("span", "handoff-split-caret", "▾");
    caret.setAttribute("aria-hidden", "true");
    more.appendChild(caret);
    more.setAttribute("aria-haspopup", "menu");
    root.appendChild(main);
    root.appendChild(more);
    root.dotBridgeSplit = opts;
    main.addEventListener("click", function (ev) {
      ev.stopPropagation();
      // The second click of a double click may come when the first one's handoff is over already.
      if (!main.disabled && !(ev.detail > 1)) root.dotBridgeSplit.onGo(false);
    });
    root.addEventListener("keydown", pressOnce);   // nor does a key held down hand it off again
    more.addEventListener("click", function (ev) {
      ev.stopPropagation();
      var now = root.dotBridgeSplit;
      if (!more.disabled) {
        toggleMenu({ key: now.key, anchor: more, onError: now.onError, onChoose: function () { root.dotBridgeSplit.onGo(true); } });
      }
    });
    paintSplit(root);
    return root;
  }

  // The button drawn anew for the same letter hands over to the one on the page, which stays (while the letter is the
  // same: once it has changed its card is drawn anew, and keepFocus finds the new one).
  function takeOver(was, fresh) {
    was.dotBridgeSplit = fresh.dotBridgeSplit;
    paintSplit(was);
  }

  function paintSplit(root) {
    var o = root.dotBridgeSplit;
    var main = root.firstChild;
    var more = root.lastChild;
    var busy = Boolean(going && going.key === o.key);
    var says = busy && going.straight ? T("handoff.busy") : o.waiting ? T("handoff.go_wait") : actionText(defaultTarget(), o.again);
    if (main.textContent !== says) main.textContent = says;
    // As wide as the longest it can say on this device: a default changed, a handoff on its way or done, and the
    // letter read move nothing next to it.
    var labels = [T("handoff.busy"), T("handoff.go_wait")];
    [null].concat((view && view.options) || []).forEach(function (target) {
      labels.push(actionText(target, false), actionText(target, true));
    });
    main.setAttribute("data-widest", labels.filter(function (text, i) { return labels.indexOf(text) === i; }).join("\n"));
    main.disabled = more.disabled = Boolean(o.disabled || o.waiting || going);
    main.setAttribute("aria-busy", String(busy));
    more.setAttribute("aria-label", T("shell.settings_handoff_label"));
    if (menu && menu.key === o.key) menu.anchor = more;
    showExpanded(more, Boolean(menu && menu.key === o.key));
  }

  function paintSplits() {
    document.querySelectorAll(".handoff-split").forEach(paintSplit);
  }

  function showExpanded(anchor, on) {
    anchor.setAttribute("aria-expanded", String(on));
    anchor.classList.toggle("is-expanded", on);
  }

  function closeMenu() {
    if (!menu) return;
    var was = menu;
    menu = null;
    var focused = was.box.contains(document.activeElement);
    was.box.remove();
    showExpanded(was.anchor, false);
    if (focused) was.anchor.focus({ preventScroll: true });
  }

  function menuItem(label, role, onPick) {
    var item = el("button", "context-menu-item");
    item.type = "button";
    item.setAttribute("role", role);
    item.appendChild(el("span", "context-menu-label", label));
    item.addEventListener("click", function (ev) {
      ev.stopPropagation();
      if (item.disabled) return;
      closeMenu();
      onPick();
    });
    return item;
  }

  // The list of the default, under its button (pressed again, it closes): on a split button with "Somewhere else
  // this time…" above it while there is a default (without one each press asks anyway). opts: key, anchor,
  // onChoose (none: only the list), onError.
  function toggleMenu(opts) {
    var again = Boolean(menu && menu.key === opts.key);
    closeMenu();
    if (again || !view) return;
    var box = el("div", "context-menu handoff-menu");
    box.setAttribute("role", "menu");
    box.setAttribute("aria-label", T("shell.settings_handoff_label"));
    if (opts.onChoose && defaultTarget()) {
      box.appendChild(menuItem(T("handoff.go_elsewhere"), "menuitem", opts.onChoose));
      var line = el("div", "group-menu-divider");
      line.setAttribute("role", "separator");
      box.appendChild(line);
    }
    var list = el("div", "handoff-menu-list");
    list.setAttribute("role", "group");
    list.setAttribute("aria-label", T("shell.settings_handoff_label"));
    var head = el("div", "group-menu-section", T("shell.settings_handoff_label"));
    head.setAttribute("aria-hidden", "true");
    list.appendChild(head);
    defaultRows().forEach(function (row) {
      var item = menuItem(row.label, "menuitemradio", function () {
        if (!row.current) saveDefault(row.id, opts.onError);
      });
      item.disabled = row.gone;
      item.setAttribute("aria-checked", String(row.current));
      var check = el("span", "group-menu-check", row.current ? "✓" : "");
      check.setAttribute("aria-hidden", "true");
      item.appendChild(check);
      list.appendChild(item);
    });
    box.appendChild(list);
    box.addEventListener("keydown", menuKey);
    document.body.appendChild(box);
    menu = { key: opts.key, box: box, anchor: opts.anchor };
    showExpanded(opts.anchor, true);
    placeMenu();
    box.classList.add("is-open");
    menuItems()[0].focus({ preventScroll: true });
  }

  function menuItems() {
    return Array.prototype.filter.call(menu.box.querySelectorAll(".context-menu-item"), function (item) { return !item.disabled; });
  }

  function menuKey(ev) {
    pressOnce(ev);
    if (!menu) return;
    var items = menuItems();
    var at = items.indexOf(document.activeElement);
    var next = ev.key === "ArrowDown" ? (at + 1) % items.length
      : ev.key === "ArrowUp" ? (at <= 0 ? items.length : at) - 1
        : ev.key === "Home" ? 0 : ev.key === "End" ? items.length - 1 : null;
    if (next !== null) items[next].focus();
    else if (ev.key === "Tab") closeMenu();   // the focus is back on the button, and goes on from there
    else if (ev.key === "Escape") closeMenu();
    else return;
    if (ev.key !== "Tab") ev.preventDefault();
    ev.stopPropagation();   // Esc closes the menu and nothing behind it
  }

  // Under its button, their right edges together; above it when there is no room below; never outside the window.
  function placeMenu() {
    var px = window.DotBridgeData.themePx;
    var pad = px("--menu-pad");
    var gap = px("--menu-anchor-gap");
    var at = menu.anchor.getBoundingClientRect();
    var width = menu.box.offsetWidth || px("--menu-fallback-width");
    var height = menu.box.offsetHeight || px("--menu-fallback-height");
    var right = (window.innerWidth || px("--menu-viewport-width")) - pad;
    var bottom = (window.innerHeight || px("--menu-viewport-height")) - pad;
    var below = at.bottom + gap;
    var x = Math.max(pad, Math.min(at.right - width, right - width));
    var y = Math.max(pad, below + height <= bottom ? below : Math.min(at.top - gap, bottom) - height);
    menu.box.style.setProperty("--menu-x", Math.round(x) + "px");
    menu.box.style.setProperty("--menu-y", Math.round(y) + "px");
  }

  function closeMenuFor(ev) {
    var at = ev.target;
    if (menu && !(at && at.nodeType === 1 && (menu.box.contains(at) || menu.anchor.contains(at)))) closeMenu();
  }
  document.addEventListener("pointerdown", closeMenuFor, true);
  document.addEventListener("scroll", closeMenuFor, true);
  window.addEventListener("resize", closeMenu);
  window.addEventListener("blur", closeMenu);
  DotBridgeI18n.onChange(function () {
    closeMenu();
    paintSplits();
  });

  // Hands group letters off. refs: [{group, filename, blob}]. One letter goes straight to the default the button
  // named, when nothing is in the way; otherwise, when that fails (with the reason), and with choose, in the dialog.
  // key: the split button it was pressed on. lastTarget: preselected in the dialog when it is still offered and there
  // is no default to preselect (handing the same letter off again). onDone(result) after a handoff that reached its
  // target; onSettled() when an attempt failed or its result is not to be shown here any more (leave), so that the
  // page refreshes either way: a failed attempt is a record too.
  function open(opts) {
    var refs = opts.refs || [];
    var said = opts.choose ? null : defaultTarget();
    var key = opts.key || "";
    if (!refs.length || modalHost().isOpen() || !begin(key, said && refs.length === 1)) return Promise.resolve(null);
    var visit = visits;
    return Promise.resolve(window.DotBridgeData.handoffPreview(refs)).then(function (preview) {
      if (!preview || preview.ok === false) {
        return { error: (preview && preview.error) || T("handoff.failed") };
      }
      var alone = refs.length === 1 && preview.letters.length === 1 && !(preview.blocked || []).length;
      var target = alone ? straightTo(said, preview.targets, preview.groups) : null;
      if (!target) return { preview: preview };
      return Promise.resolve(window.DotBridgeData.handoffConfirm(preview.token, target.id)).catch(function () {
        return null;
      }).then(function (res) {
        return { preview: preview, tried: true, res: res };
      });
    }).catch(function () {
      return { error: T("handoff.failed") };
    }).then(function (went) {
      end(key);
      if (went.preview) useTargets(went.preview.targets);
      if (visit !== visits) {
        if (went.tried && typeof opts.onSettled === "function") opts.onSettled();
        return null;
      }
      if (went.error) return { ok: false, error: went.error };
      if (went.tried && went.res && went.res.ok) {
        if (typeof opts.onDone === "function") opts.onDone(went.res);
        return { ok: true };
      }
      var saved = opts.choose ? null : defaultTarget(went.preview.targets);
      show(went.preview, Object.assign({}, opts, saved ? { lastTarget: saved.id } : null), went.tried ? { res: went.res } : null);
      return { ok: true };
    });
  }

  // tried: {res} of going straight there, which failed: its reason is in the dialog from the start.
  function show(first, opts, tried) {
    var preview = first;
    var attempted = false;
    var picker = null;
    var noted = {};
    var linkTicks = {};
    var ticked = {};
    var modeSelect = null;
    var sessionSelect = null;
    var modeRow = null;
    var always = alwaysTick();
    var copied = {};
    var copyRows = {};
    var copiesEl = el("div", "device-dialog-field handoff-copies is-hidden-el");
    var copyErrEl = el("div", "device-dialog-error is-hidden-el");
    copyErrEl.setAttribute("role", "alert");
    var runningEl = el("div", "device-dialog-field handoff-running is-hidden-el");
    var lettersEl = el("div", "device-dialog-hint");
    var blockedEl = el("div", "device-dialog-hint");
    var foldersEl = el("div", "device-dialog-field");
    var errEl = el("div", "device-dialog-error is-hidden-el");
    errEl.setAttribute("role", "alert");

    // copying: said right under the copy rows, as the dialog's own line may be below what is in sight.
    function showError(text, copying) {
      [[errEl, copying ? "" : text], [copyErrEl, copying ? text : ""]].forEach(function (line) {
        line[0].textContent = line[1] || "";
        line[0].classList.toggle("is-hidden-el", !line[1]);
      });
    }

    // "running" when the chosen target can go to a running session and that is chosen; else the target's own mode.
    function chosenMode() {
      return modeSelect && canRun(picker && picker.option()) && modeSelect.value === "running" ? "running" : null;
    }

    // The clipboard holds one repository's prompt at a time: with several, each is copied with its own button.
    function copiesByRepo() {
      var chosen = picker && picker.option();
      return Boolean(chosen && chosen.kind === "clipboard" && (preview.clipboard || []).length > 1);
    }

    function canConfirm() {
      var chosen = picker && picker.option();
      if (!chosen || !preview.letters.length || copiesByRepo()) return false;
      if (chosenMode() === "running") {
        return preview.groups.every(function (g) { return g.workspace_state === "linked" && g.running_hooks; });
      }
      if (!needsFolder(chosen)) return true;
      return preview.groups.every(function (g) { return g.workspace_state === "linked"; });
    }

    // How it goes: a new session, or a session already running in the working folder. The row is there whenever a
    // target can go either way, and so is the space of what a running session needs below it (unseen until it is
    // chosen): choosing a target or a way moves nothing. The row is off for the targets that have one way.
    function paintMode() {
      if (!modeSelect) return;
      var running = canRun(picker.option());
      modeSelect.disabled = !running;
      if (!running) modeSelect.value = "new";
      always.off(chosenMode() === "running");
      // An AI that cannot take a handoff into its running session from here (yet): the prompt can be copied.
      modeSelect.title = !running && isAi(picker.option()) ? T("handoff.mode_copy_instead") : "";
      while (runningEl.firstChild) runningEl.removeChild(runningEl.firstChild);
      runningEl.classList.remove("is-hidden-el");
      runningEl.classList.toggle("is-unseen", chosenMode() !== "running");
      if (preview.groups.length === 1) {
        var g = preview.groups[0];
        var row = el("div", "device-handoff-row handoff-session-row");
        row.appendChild(el("span", "device-dialog-label", T("handoff.session_label")));
        var before = sessionSelect ? sessionSelect.value : "";
        sessionSelect = el("select", "remark-input setting-select device-handoff-select");
        sessionSelect.setAttribute("aria-label", T("handoff.session_label"));
        var next = el("option", "", T("handoff.session_next"));
        next.value = "";
        sessionSelect.appendChild(next);
        (preview.sessions || []).filter(function (s) { return s.group === g.group; }).forEach(function (s) {
          var item = el("option", "", sessionText(s));
          item.value = s.id;
          sessionSelect.appendChild(item);
        });
        sessionSelect.value = [].some.call(sessionSelect.options, function (o) { return o.value === before; }) ? before : "";
        row.appendChild(sessionSelect);
        runningEl.appendChild(row);
      } else {
        sessionSelect = null;
        runningEl.appendChild(el("div", "device-dialog-hint", T("handoff.running_groups")));
      }
      runningEl.appendChild(el("div", "device-dialog-hint", T("handoff.running_hint")));
      // The tick that writes the hooks for running sessions (the working folder card has the same one), for each
      // folder where they are off; kept once shown (so nothing moves). Only the user's tick writes them. Where the
      // letter reminder was off too, the tick turns it on with them, and ticking it off again turns both off.
      var asked = false;
      preview.groups.forEach(function (g) {
        if (g.workspace_state !== "linked") return;
        if (!g.running_hooks && !(g.group in ticked)) ticked[g.group] = Boolean(g.session_hooks);
        if (!(g.group in ticked)) return;
        asked = true;
        var label = el("label", "sheet-check-row handoff-hooks-row");
        var box = el("input", "sheet-checkbox");
        box.type = "checkbox";
        box.checked = Boolean(g.running_hooks);
        label.appendChild(box);
        var says = T("groupadmin.workdir_running_label");
        var copy = el("span", "sheet-check-copy");
        copy.appendChild(el("span", "setting-label",
          preview.groups.length > 1 ? T("handoff.folder_group", { group: g.label, text: says }) : says));
        label.appendChild(copy);
        box.addEventListener("change", function () {
          box.disabled = true;
          showError("");
          var reminder = box.checked || ticked[g.group] ? null : false;
          Promise.resolve(window.DotBridgeData.linkWorkdir(g.group, g.workspace, true, reminder, box.checked,
            g.legacy_hooks)).then(function (res) {
            box.disabled = false;
            if (!res || res.ok === false) {
              box.checked = !box.checked;
              showError((res && res.error) || T("groupadmin.workdir_running_failed"));
              return;
            }
            reload();
          }).catch(function () {
            box.disabled = false;
            box.checked = !box.checked;
            showError(T("groupadmin.workdir_running_failed"));
          });
        });
        runningEl.appendChild(label);
      });
      // What the tick writes into the folder: said once under the ticks, also where linking said its own part.
      if (asked) runningEl.appendChild(el("div", "device-dialog-hint handoff-running-note", T("handoff.running_hooks_desc")));
    }

    var modal = null;

    // The rows are there from the start where there are several repositories (unseen until the clipboard is chosen),
    // each with room for "copied": choosing and copying move nothing.
    function paintCopies() {
      var parts = (preview.clipboard || []).length > 1 ? preview.clipboard : [];
      copiesEl.classList.toggle("is-hidden-el", !parts.length);
      copiesEl.classList.toggle("is-unseen", !copiesByRepo());
      if (Object.keys(copyRows).join() !== parts.map(function (part) { return part.repo; }).join()) {
        while (copiesEl.firstChild) copiesEl.removeChild(copiesEl.firstChild);
        copyRows = {};
        copiesEl.appendChild(el("div", "device-dialog-hint", T("handoff.copy_hint")));
        parts.forEach(function (part) {
          var row = el("div", "device-handoff-row handoff-copy-row");
          row.title = part.repo;
          var mark = el("span", "device-dialog-hint handoff-copied", T("handoff.copy_done"));
          var btn = el("button", "btn-soft", T("handoff.copy_btn"));
          btn.type = "button";
          btn.addEventListener("click", function () { copyOne(part.repo); });
          row.appendChild(el("span", "device-dialog-label", preview.groups.filter(function (g) {
            return part.groups.indexOf(g.group) !== -1;
          }).map(function (g) { return g.label; }).join(" · ")));
          row.appendChild(mark);
          row.appendChild(btn);
          copiesEl.appendChild(row);
          copyRows[part.repo] = { mark: mark, btn: btn };
        });
        copiesEl.appendChild(copyErrEl);
      }
      Object.keys(copyRows).forEach(function (repo) {
        copyRows[repo].mark.classList.toggle("is-unseen", !copied[repo]);
      });
    }

    // One repository's prompt on the clipboard. The dialog stays for the others and closes after the last one (whose
    // toast tells of that one alone: what did not go of the one before it is said here).
    function copyOne(repo) {
      if (!modal || modal.isBusy() || !copiesByRepo()) return;
      showError("");
      copied[repo] = false;
      paintCopies();
      picker.select.disabled = true;
      modal.setBusy(true);
      Promise.resolve(window.DotBridgeData.handoffConfirm(preview.token, picker.value(), null, null, repo)).catch(function () {
        return null;
      }).then(function (res) {
        return always.keep(picker.value(), res);
      }).then(function (res) {
        attempted = true;
        if (!modal.isOpen()) {
          if (typeof opts.onSettled === "function") opts.onSettled();
          return;
        }
        picker.select.disabled = false;
        modal.setBusy(false);
        if (modal.confirmBtn) modal.confirmBtn.disabled = !canConfirm();
        copied[repo] = Boolean(res && res.ok);
        paintCopies();
        if (copied[repo] && preview.clipboard.every(function (part) { return copied[part.repo]; })) {
          modal.close();
          if (typeof opts.onDone === "function") opts.onDone(res);
          return;
        }
        var whole = copied[repo] && !res.default_error
          && !(res.results || []).some(function (row) { return row.outcome === "failed"; });
        if (!whole) showError(outcomeText(res), true);
        // The letters previewed again: a handoff file made anew for this copy changed what the token stands for.
        if (copied[repo] || res && res.code === "preview_changed") reload(!whole);
      });
    }

    function paint() {
      var letters = preview.letters || [];
      lettersEl.textContent = letters.length === 1 ? letters[0].title
        : TN("handoff.letters", letters.length) + "\n" + letters.slice(0, 5).map(function (l) {
          return l.title;
        }).join("\n") + (letters.length > 5 ? "\n…" : "");
      var blocked = preview.blocked || [];
      blockedEl.textContent = blocked.length
        ? TN("handoff.blocked", blocked.length, { error: blocked[0].error || "" }) : "";
      blockedEl.classList.toggle("is-hidden-el", !blocked.length);
      while (foldersEl.firstChild) foldersEl.removeChild(foldersEl.firstChild);
      var several = preview.groups.length > 1;
      preview.groups.forEach(function (g) {
        // Said where the folder can be linked, and kept once linked: what linking wrote, and nothing moves. The
        // reminder's tick with it: as the working folder card would open with it (session_hooks), what linking
        // writes is what it says; once linked it shows what the folder has, greyed (the card changes it).
        var linked = g.workspace_state === "linked";
        if (!linked) noted[g.group] = true;
        if (!linked && !(g.group in linkTicks)) linkTicks[g.group] = Boolean(g.session_hooks);
        foldersEl.appendChild(folderRow(g, {
          label: several ? g.label : null,
          linkNote: noted[g.group] ? T("groupadmin.workdir_card_desc") : null,
          linkTick: noted[g.group] ? {
            checked: linked ? Boolean(g.session_hooks) : linkTicks[g.group],
            disabled: linked,
            onChange: function (checked) { linkTicks[g.group] = checked; }
          } : null,
          onLink: function (btn) {
            btn.disabled = true;
            chooseAndLink(g.workspace, function (path) {
              return window.DotBridgeData.linkWorkdir(g.group, path, true, Boolean(linkTicks[g.group]));
            }, function (error, cancelled) {
              btn.disabled = false;
              if (cancelled) return;
              if (error) {
                showError(error);
                return;
              }
              reload();
            });
          }
        }));
      });
      paintMode();
      paintCopies();
      if (modal && modal.confirmBtn) modal.confirmBtn.disabled = !canConfirm();
    }

    // After a folder was linked, or the letters changed: the same letters, previewed again (a new token). With the
    // versions the card showed: a version that came meanwhile is reported, never handed off instead. keepError: what
    // the failed confirm said stays (the chosen session ended: the list comes again without it).
    function reload(keepError) {
      if (!modal || !modal.isOpen()) return;
      modal.setBusy(true, T("handoff.confirm_btn"));
      Promise.resolve(window.DotBridgeData.handoffPreview(opts.refs || [])).then(function (next) {
        if (!modal.isOpen()) return;
        modal.setBusy(false, T("handoff.confirm_btn"));
        if (!next || next.ok === false) {
          showError((next && next.error) || T("handoff.failed"), copiesByRepo());
          if (modal.confirmBtn) modal.confirmBtn.disabled = !canConfirm();
          return;
        }
        if (!keepError) showError("");
        preview = next;
        picker.set(next.targets, picker.value());
        paint();
      }).catch(function () {
        if (!modal.isOpen()) return;
        modal.setBusy(false, T("handoff.confirm_btn"));
        showError(T("handoff.failed"), copiesByRepo());
        if (modal.confirmBtn) modal.confirmBtn.disabled = !canConfirm();
      });
    }

    // Nothing was opened anywhere else: the user chooses another target (or links a folder) and tries again.
    // keep: the reason also stays when the letters changed and are previewed again.
    function refused(res, keep) {
      attempted = true;
      if (res && res.code === "preview_changed") {
        showError(res.error || T("handoff.failed"));
        reload(keep);
        return;
      }
      showError(outcomeText(res));
      if (res && res.code === "session_gone") {
        reload(true);   // the sessions listed again, without the one that ended
        return;
      }
      if (modal.confirmBtn) modal.confirmBtn.disabled = !canConfirm();
    }

    modal = modalHost().open({
      title: T("handoff.title"),
      confirmLabel: T("handoff.confirm_btn"),
      extraClass: "handoff-modal",
      blockEnter: true,
      build: function (body, api) {
        picker = targetPicker(preview.targets, opts.lastTarget);
        picker.select.addEventListener("change", function () {
          showError("");
          paintMode();
          paintCopies();
          if (api.confirmBtn) api.confirmBtn.disabled = !canConfirm();
        });
        if ((preview.targets.options || []).some(canRun)) {
          modeRow = el("div", "device-handoff-row handoff-mode-row");
          modeRow.appendChild(el("span", "device-dialog-label", T("handoff.mode_label")));
          modeSelect = el("select", "remark-input setting-select device-handoff-select");
          modeSelect.setAttribute("aria-label", T("handoff.mode_label"));
          MODES.forEach(function (mode) {
            var item = el("option", "", T(mode[1]));
            item.value = mode[0];
            modeSelect.appendChild(item);
          });
          modeSelect.addEventListener("change", function () {
            showError("");
            paintMode();
            if (api.confirmBtn) api.confirmBtn.disabled = !canConfirm();
          });
          modeRow.appendChild(modeSelect);
        }
        body.appendChild(lettersEl);
        body.appendChild(blockedEl);
        body.appendChild(picker.row);
        body.appendChild(picker.hint);
        body.appendChild(picker.missing);
        body.appendChild(always.row);
        if (modeRow) body.appendChild(modeRow);
        // With several repositories, the copy rows and what a running session needs, never seen together, share a place.
        var ways = (preview.clipboard || []).length > 1 ? el("div", "handoff-ways") : body;
        if (ways !== body) body.appendChild(ways);
        ways.appendChild(copiesEl);
        ways.appendChild(runningEl);
        body.appendChild(foldersEl);
        body.appendChild(errEl);
        api.dialog.addEventListener("keydown", function (ev) {
          if (ev.key === "Escape" && !api.isBusy()) {
            ev.preventDefault();
            api.close();
          }
        });
      },
      onClose: function () {
        if (attempted && typeof opts.onSettled === "function") opts.onSettled();
      },
      onConfirm: function (api) {
        var target = picker.value();
        if (!canConfirm()) return;
        var mode = chosenMode();
        var session = mode && sessionSelect && sessionSelect.value ? sessionSelect.value : null;
        showError("");
        picker.select.disabled = true;
        if (modeSelect) modeSelect.disabled = true;
        if (sessionSelect) sessionSelect.disabled = true;
        api.setBusy(true, T("handoff.confirm_btn"));
        var call = mode ? window.DotBridgeData.handoffConfirm(preview.token, target, mode, session)
          : window.DotBridgeData.handoffConfirm(preview.token, target);
        Promise.resolve(call).then(function (res) {
          return always.keep(target, res);
        }).then(function (res) {
          attempted = true;
          if (!api.isOpen()) {   // closed meanwhile (the window went): the card still shows the new record
            if (typeof opts.onSettled === "function") opts.onSettled();
            return;
          }
          picker.select.disabled = false;
          paintMode();
          api.setBusy(false, T("handoff.confirm_btn"));
          if (res && res.ok) {
            api.close();
            if (typeof opts.onDone === "function") opts.onDone(res);
            return;
          }
          refused(res);
        }).catch(function () {
          attempted = true;
          if (!api.isOpen()) {
            if (typeof opts.onSettled === "function") opts.onSettled();
            return;
          }
          picker.select.disabled = false;
          paintMode();
          api.setBusy(false, T("handoff.confirm_btn"));
          showError(T("handoff.failed"));
        });
      }
    });
    if (!modal) return;
    paint();
    if (tried) refused(tried.res, true);
  }

  window.DotBridgeHandoff = {
    open: open,
    leave: leave,
    begin: begin,
    end: end,
    keepFocus: keepFocus,
    pressOnce: pressOnce,
    visit: function () { return visits; },
    useTargets: useTargets,
    onTargets: function (fn) { watchers.push(fn); },
    defaultTarget: function () { return defaultTarget(); },
    defaultRows: defaultRows,
    saveDefault: saveDefault,
    actionText: actionText,
    straightTo: straightTo,
    splitButton: splitButton,
    takeOver: takeOver,
    toggleMenu: toggleMenu,
    targetPicker: targetPicker,
    alwaysTick: alwaysTick,
    folderRow: folderRow,
    chooseAndLink: chooseAndLink,
    needsFolder: needsFolder,
    outcomeText: outcomeText,
    recordText: recordText,
    recordLine: recordLine,
    lastTarget: lastTarget,
    timeText: timeText,
    isOpen: function () { return Boolean(host && host.isOpen()); },
    closeIfAllowed: function () { return Boolean(host && host.closeIfAllowed()); }
  };
})();
