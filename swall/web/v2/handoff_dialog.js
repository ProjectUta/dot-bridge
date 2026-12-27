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
 * letter stays. Either way it can go again, elsewhere. A group letter can also go to a Claude Code session already
 * running in its working folder: only where the user ticked the hooks that take it in. One press goes to the group's
 * default session, if there is one (the backend decides); the button's menu and the dialog list them all. The record's
 * line then says how it stands, for as long as it takes, and after a while offers another session or a new one
 * (recordLine). A letter Dot Bridge sent by itself (the record's origin "auto") has that line too, without those two
 * ways, and stays unread; one that did not go by itself says why there. Linking a folder from here offers the working
 * folder card's reminder tick.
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

  // A running session's name: its title, else its short ID; "" where it is not known (the next one to speak there).
  function sessionName(session) {
    return session ? String(session.title || session.short || "").replace(/\s+/g, " ").trim() : "";
  }

  // Seconds after which a session that was reached (rung_at) and has not taken the letter is said to be busy, and
  // after which a letter still waiting has the two ways on beside it.
  var BUSY_AFTER = 3;
  var OFFER_AFTER = 10;

  // A letter waiting for a running session: that it waits, and why it may take long. Never that it did not arrive:
  // the session may be at work, or be asking the user something.
  function waitKey(record, now) {
    if (!sessionName(record.session)) return "handoff.record_queued";
    var waiting = isAuto(record) ? "handoff.record_auto_waiting" : "handoff.record_waiting";
    if (record.rung_at) return now - record.rung_at >= BUSY_AFTER ? "handoff.record_busy" : waiting;
    return record.can_wake === false ? "handoff.record_speak" : waiting;
  }

  // Sent by Dot Bridge itself (the group's "Hand to AI automatically"), not by a press of the user's: its line says so.
  function isAuto(record) {
    return record.origin === "auto";
  }

  // What a letter's handoff record says: where it went (or what was done instead of going to an AI: the folder
  // opened, the prompt copied, handed to a running session). target null: an older version did not say where.
  function recordKey(record, now) {
    var target = record.target;
    if (record.outcome === "queued_for_session") return waitKey(record, now);
    if (record.outcome === "claimed") {
      return !sessionName(record.session) ? "handoff.record_claimed"
        : isAuto(record) ? "handoff.record_auto_claimed" : "handoff.record_claimed_by";
    }
    if (record.outcome === "unclaimed") {
      // Taken back before a session took it: this letter went elsewhere or was dealt with, or another one of the
      // same handoff file was (this one can go again), or the working folder no longer takes handoffs in.
      return record.code === "session_ended"
        ? (sessionName(record.session) ? "handoff.record_closed" : "handoff.record_session_ended")
        : record.code === "withdrawn" ? "handoff.record_withdrawn"
        : record.code === "withdrawn_off" ? "handoff.record_withdrawn_off"
        : record.code === "withdrawn_other" ? "handoff.record_withdrawn_other"
        : record.code === "withdrawn_folder" ? "handoff.record_withdrawn_folder" : "handoff.record_unclaimed";
    }
    if (record.outcome === "legacy") {
      return !target ? "handoff.record_legacy_unknown"
        : target === "file" ? "handoff.record_legacy_folder" : "handoff.record_legacy";
    }
    if (record.outcome === "failed") {
      return target === "file" ? "handoff.record_failed_folder"
        : target === "clipboard" ? "handoff.record_failed_clipboard" : "handoff.record_failed";
    }
    if (record.outcome === "advised") return "handoff.record_advised";
    return target === "file" ? "handoff.outcome_folder"
      : target === "clipboard" ? "handoff.record_clipboard" : "handoff.record";
  }

  // When, after what a record says (for one a session took, when it took it).
  function recordWhen(record) {
    var when = timeText((record.outcome === "claimed" && record.claimed_at) || record.at);
    return when ? " · " + when : "";
  }

  // What comes after the time: a letter that went by itself is not read by that, so while it still waits (unread) the
  // line says that marking it is left to the user.
  function recordRest(record, unread) {
    return unread && recordKey(record, 0) === "handoff.record_auto_claimed" ? T("handoff.record_auto_unread") : "";
  }

  function recordText(record, unread) {
    if (!record) return "";
    return T(recordKey(record, Date.now() / 1000), { label: record.label || "", title: sessionName(record.session) })
      + recordWhen(record) + recordRest(record, unread);
  }

  // Why a letter from someone the user trusts in this group did not go by itself (auto_held.code). The codes not here
  // are not said: the letter was there before that was turned on, or Dot Bridge is still at it.
  var HELD = {
    pusher_other: "handoff.held_pusher_other",
    pusher_unknown: "handoff.held_pusher_unknown",
    risk: "handoff.held_risk",
    no_analysis: "handoff.held_no_analysis",
    group_alert: "handoff.held_group_alert",
    no_workspace: "handoff.held_no_workspace",
    hooks_off: "handoff.held_hooks_off",
    no_session: "handoff.held_no_session",
    paused: "handoff.held_paused",
    many: "handoff.held_many"
  };

  // held: {code, who, sender}. One line (two in a narrow window), the names cut short first, all of it in the title
  // attribute.
  function paintHeld(line, held) {
    var key = Object.prototype.hasOwnProperty.call(HELD, held.code) ? HELD[held.code] : null;
    if (!key) return;
    var names = { sender: held.sender || "", who: held.who || "" };
    line.classList.add("is-held");
    line.classList.toggle("is-warn", held.code === "pusher_other");
    line.firstChild.title = T(key, names);
    line.firstChild.appendChild(wordsOf(key, names));
  }

  // A sentence of the line with the names in it, each in an element of its own (cut short before the words are).
  function wordsOf(key, names) {
    var words = el("span", "msg-handoff-words");
    var map = {};
    Object.keys(names).forEach(function (name) { map[name] = names[name] ? el("bdi", "msg-handoff-name", names[name]) : ""; });
    var named = Object.keys(names).some(function (name) { return names[name]; });
    DotBridgeI18n.parts(key, map).forEach(function (piece) {
      words.appendChild(typeof piece === "string" ? el("span", named ? "msg-handoff-rest" : "msg-handoff-name", piece) : piece);
    });
    return words;
  }

  // The record line under a letter's or a device message's buttons: the last record and a link that opens its
  // handoff file (an API's answer, for advice it gave). record null: the line is kept, empty (reserved, so the
  // first record moves nothing), or says why the letter did not go by itself (held). So it does for one that did, but
  // was not taken by a session and may go again: it waits as if it had not gone.
  // opts, for a letter: key (its split button's), group, unread (it still waits for the user), held (paintHeld), more
  // (a link of the page's own, after the handoff file's) and onGo(way) (open's way). Then the line of a handoff to a
  // running session follows it (paintLine).
  function recordLine(record, onError, opts) {
    if (record && isAuto(record) && record.outcome === "unclaimed" && opts && opts.held) record = null;
    var line = el("div", "msg-handoff");
    var follows = Boolean(opts) && withSession(record);
    line.appendChild(el("span", "msg-handoff-text", record && !follows ? recordText(record) : ""));
    if (!record && opts && opts.held) paintHeld(line, opts.held);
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
    if (opts && opts.more) line.appendChild(opts.more);
    if (follows) {
      line.classList.add("is-session");
      line.firstChild.dotBridgePart = "text";
      if (!isAuto(record)) line.appendChild(waysOn(line));
      line.dotBridgeLine = Object.assign({ record: record }, opts);
      paintLine(line);
    }
    return line;
  }

  // The handoffs whose line follows a running session: waiting for it, taken by it, or it closed before that.
  function withSession(record) {
    return Boolean(record) && (record.outcome === "queued_for_session" || record.outcome === "claimed"
      || (record.outcome === "unclaimed" && record.code === "session_ended"));
  }

  // The two ways on of a letter the user sent. One that went by itself has none: it is not theirs to look after.
  function waysOn(line) {
    var ways = el("span", "msg-handoff-ways");
    ways.dotBridgePart = "ways";
    var other = wayButton(line, "other", T("handoff.way_other"), chooseOther);
    other.setAttribute("aria-haspopup", "menu");
    ways.appendChild(other);
    ways.appendChild(wayButton(line, "new", T("handoff.way_new"), function (o) {
      o.onGo({ target: o.record.target, mode: "new" });
    }));
    return ways;
  }

  function wayButton(line, name, words, press) {
    var btn = el("button", "link-btn msg-record-link msg-handoff-way", words);
    btn.type = "button";
    btn.dotBridgePart = name;
    btn.addEventListener("click", function (ev) {
      ev.stopPropagation();
      if (!btn.disabled && !(ev.detail > 1)) press(line.dotBridgeLine, btn);
    });
    btn.addEventListener("keydown", pressOnce);
    return btn;
  }

  function wayOf(line, name) {
    return Array.prototype.filter.call(line.querySelectorAll(".msg-handoff-way"), function (btn) {
      return btn.dotBridgePart === name;
    })[0];
  }

  // The words of such a line, all of them in the title attribute as well. Where they do not fit, a long title is cut
  // short first, though never to nothing, then the time, then what is said after the title (the style sheet). The line
  // is as wide as the longest it may come to say, so that the links after it stay in place.
  function paintWords(slot, record, unread) {
    var says = recordText(record, unread);
    if (slot.title === says) return;
    slot.title = says;
    var name = sessionName(record.session);
    var when = recordWhen(record);
    var rest = recordRest(record, unread);
    var auto = isAuto(record);
    var keys = !name ? ["handoff.record_queued", "handoff.record_claimed"]
      : [auto ? "handoff.record_auto_waiting" : "handoff.record_waiting", "handoff.record_busy", "handoff.record_speak",
        auto ? "handoff.record_auto_claimed" : "handoff.record_claimed_by", "handoff.record_closed"];
    slot.setAttribute("data-widest", keys.map(function (key) {
      return T(key, { title: name }) + when + (key === "handoff.record_auto_claimed" ? T("handoff.record_auto_unread") : "");
    }).join("\n"));
    while (slot.firstChild) slot.removeChild(slot.firstChild);
    var words = wordsOf(recordKey(record, Date.now() / 1000), { title: name });
    if (when) words.appendChild(el("span", "msg-handoff-rest is-when", when));
    if (rest) words.appendChild(el("span", "msg-handoff-rest", rest));
    slot.appendChild(words);
  }

  // A line that follows a session, as it stands now: drawn again by itself when that changes with time only (paintAt),
  // and nothing else on the card with it. The two ways on have their place from the start, unseen until they are
  // offered: when the letter has waited a while, or at once when its session has closed.
  function paintLine(line) {
    var o = line.dotBridgeLine;
    var record = o.record;
    var now = Date.now() / 1000;
    var waits = record.outcome === "queued_for_session";
    paintWords(line.firstChild, record, o.unread);
    if (waits) {
      [record.rung_at ? record.rung_at + BUSY_AFTER : 0, isAuto(record) ? 0 : record.at + OFFER_AFTER].forEach(function (at) {
        if (at > now) paintAt(at);
      });
    }
    if (isAuto(record)) return;   // no ways on
    var known = record.outcome === "unclaimed" || (waits && now - record.at >= OFFER_AFTER) ? othersOf(o) : null;
    var other = wayOf(line, "other");
    var anew = wayOf(line, "new");
    var menuKey = otherKey(o);
    if (known && known.last && other.nextSibling) other.parentNode.appendChild(other);   // still unseen: nothing moves
    anew.classList.toggle("is-unseen", !(known && known.told));
    other.classList.toggle("is-unseen", !(known && known.any));
    other.disabled = anew.disabled = Boolean(going);
    follow(menuKey, other);
    if (menu && menu.key === menuKey && !(known && known.any)) closeMenu();   // taken meanwhile: nothing to change
    showExpanded(other, Boolean(menu && menu.key === menuKey));
  }

  function paintLines() {
    var refocus = keepFocus();
    document.querySelectorAll(".msg-handoff.is-session").forEach(paintLine);
    refocus();
  }

  // One timer for the page, for the next moment any line changes. A line gone meanwhile is not on the page any more.
  var lineTimer = null;
  var lineDue = 0;
  function paintAt(at) {
    if (lineTimer !== null && lineDue <= at) return;
    clearTimeout(lineTimer);
    lineDue = at;
    lineTimer = setTimeout(function () {
      lineTimer = null;
      paintLines();
    }, Math.max(0, Math.ceil(at * 1000 - Date.now())));
  }

  // Whether another session is open for a waiting letter, by record: asked when its line offers the ways on, and again
  // when the user comes back to the window. rows: the sessions as last heard, kept while they cannot be told. told: the
  // ways on show, both together where the answer comes within a second. last: there was no other session then (or no
  // answer), so the way to one, should it come, takes the place after the other: that one is not moved.
  var others = {};
  function othersOf(o) {
    var known = others[o.record.id];
    if (!known) {
      known = others[o.record.id] = { rows: [], told: false, any: false, last: false };
      askOthers(o);
    }
    return known;
  }

  function askOthers(o) {
    var known = others[o.record.id];
    var asked = sessionsOf(o.group);
    [asked, inTime(asked)].forEach(function (answer) {   // the answer counts however late it comes
      answer.then(function (rows) { tellOthers(o, known, rows); });
    });
  }

  function tellOthers(o, known, rows) {
    if (rows) known.rows = rows;
    known.any = Boolean(sessionTarget()) && known.rows.some(function (s) { return !waitsFor(o.record, s); });
    if (!known.told) known.last = !known.any;
    known.told = true;
    paintLines();
  }

  function waitsFor(record, session) {
    return Boolean(record.session && record.session.short === session.short);
  }

  function otherKey(o) {
    return "other " + o.key;
  }

  // "Another session": the menu's list of them alone, at the button.
  function chooseOther(o, btn) {
    var known = others[o.record.id];
    toggleMenu({
      key: otherKey(o),
      anchor: btn,
      group: o.group,
      only: true,
      known: known.rows,
      waiting: function (s) { return waitsFor(o.record, s); },
      onSessions: function (rows) { tellOthers(o, known, rows); },
      onWay: o.onGo
    });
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
    // Several groups' letters may go different ways: each to its own running session, the rest to new ones.
    var queued = rows.filter(function (row) { return row.outcome === "queued_for_session"; });
    var rest = rows.filter(function (row) { return row.outcome !== "queued_for_session"; });
    if (queued.length) {
      return rest.length ? T("handoff.outcome_rest", { sent: sentText(queued), rest: outcomeLine(rest[0], res) })
        : sentText(queued);
    }
    return outcomeLine(rows[0], res);
  }

  // Which running session it went to (a long title is cut short), or how many; to one that cannot be woken, that it waits
  // until something is said there.
  function sentText(rows) {
    var seen = {};
    rows.forEach(function (row) { seen[JSON.stringify(row.session || null)] = row.session; });
    var ids = Object.keys(seen);
    if (ids.length > 1) return T("handoff.outcome_sessions", { n: ids.length });
    var name = Array.from(sessionName(seen[ids[0]]));
    if (!name.length) return T("handoff.outcome_queued");
    var speak = rows.every(function (row) { return row.can_wake === false; });
    return T(speak ? "handoff.record_speak" : "handoff.outcome_session", { title: name.length > 40 ? name.slice(0, 39).join("") + "…" : name.join("") });
  }

  function outcomeLine(row, res) {
    var outcome = row.outcome;
    var label = (res.target && res.target.label) || "";
    if (outcome === "prefilled") return T("handoff.outcome_prefilled", { label: label });
    if (outcome === "started") return T("handoff.outcome_started", { label: label });
    if (outcome === "folder") return T("handoff.outcome_folder");
    if (outcome === "clipboard") return T("handoff.outcome_clipboard");
    if (outcome === "advised") return T("handoff.outcome_advised", { label: label });
    return T("handoff.failed");
  }

  // How a running session started (SessionStart's source), and the two ways a target can go.
  var SOURCES = { startup: "handoff.source_startup", resume: "handoff.source_resume", clear: "handoff.source_clear",
    compact: "handoff.source_compact", fork: "handoff.source_fork" };
  var MODES = [["new", "handoff.mode_new"], ["running", "handoff.mode_running"]];

  function goes(option, way) {
    return Boolean(option && Array.isArray(option.modes) && option.modes.indexOf(way) !== -1);
  }

  function canRun(option) {
    return goes(option, "running");
  }

  // A running session as the session picker lists it: its short ID, when and how it started, its last prompt.
  function sessionText(s) {
    var name = sessionLabel(s);
    var parts = [s.default ? T("handoff.session_is_default", { session: name }) : name];
    if (s.can_wake === false) parts.push(T("handoff.session_speak"));
    var active = timeText(s.last_active);
    if (active) parts.push(T("handoff.session_active", { time: active }));
    var started = timeText(s.started_at);
    if (started) {
      parts.push(SOURCES[s.source] ? T("handoff.session_started_how", { time: started, how: T(SOURCES[s.source]) })
        : T("handoff.session_started", { time: started }));
    }
    if (s.title && s.short) parts.push(s.short);
    return parts.join(" · ");
  }

  function sessionLabel(s) {
    return s.title ? sessionName(s) : T("handoff.session_option", { short: s.short || "" });
  }

  // The sessions open in a group's working folder, its default first (handoff_sessions); null when they cannot be told,
  // which is not the same as none.
  function sessionsOf(group) {
    return Promise.resolve().then(function () { return window.DotBridgeData.handoffSessions(group); }).then(function (res) {
      return res && res.ok && Array.isArray(res.sessions) ? res.sessions : null;
    }).catch(function () { return null; });
  }

  // That answer where it comes within a second, else null: for what does not wait longer.
  function inTime(asked) {
    return new Promise(function (resolve) {
      var late = setTimeout(function () { resolve(null); }, 1000);
      asked.then(function (rows) {
        clearTimeout(late);
        resolve(rows);
      });
    });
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
  // asks). Never ticked beforehand. off(true) greys it, unticked, while a running session other than the default one is
  // chosen: the default is a place, and one press goes to its default session, not to that one; the user's tick comes
  // back with another choice. keep(target, res), after a confirm: with the tick, a target that was reached is saved as
  // the default. The handoff stands when that fails, and its text says so.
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
  var asking = null;   // the menu about to open, once the open sessions are known: {key, anchor}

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

  function optionOf(from, id) {
    return ((from && from.options) || []).filter(function (o) { return o.id === id; })[0] || null;
  }

  // The option saved as the default, while this device has it; null: each handoff asks.
  function defaultTarget(of) {
    var from = of || view;
    return from ? optionOf(from, from.default) : null;
  }

  // What reaches a running session: the default when it can, else the first target that can.
  function sessionTarget() {
    var now = defaultTarget();
    return canRun(now) ? now : ((view && view.options) || []).filter(canRun)[0] || null;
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
    paintLines();
    return true;
  }

  function end(key) {
    if (!going || going.key !== key) return;
    var refocus = going.refocus;
    going = null;
    paintSplits();
    paintLines();
    refocus();   // greyed, the button lost the focus: the keyboard goes on from it
  }

  // The split button that has the focus may lose it: greyed, or drawn anew once its letter has changed (it was read).
  // The function returned gives it back, to the same part of the button that then stands for the same letter, unless
  // the focus has gone elsewhere. So too for a way on in the letter's record line, which goes once it is taken: the
  // focus goes to the letter's button. The focus in the open menu counts as on the button the menu is at.
  function keepFocus() {
    var at = document.activeElement;
    if (menu && menu.box.contains(at)) at = menu.anchor;
    var root = at && at.closest ? at.closest(".handoff-split") : null;
    var line = at && at.closest && at.closest(".msg-handoff-way") ? at.closest(".msg-handoff") : null;
    if (!root && !line) return function () {};
    var key = root ? root.dotBridgeSplit.key : line.dotBridgeLine.key;
    var part = root && at === root.lastChild ? "lastChild" : "firstChild";
    return function () {
      var now = document.activeElement;
      if (now && now !== document.body && now.isConnected && !now.classList.contains("is-unseen")) return;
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
    return said && target && target.id === said.id ? ready(target, folders) : null;
  }

  function ready(target, folders) {
    return !needsFolder(target) || folders.every(function (f) { return f.workspace_state === "linked"; }) ? target : null;
  }

  // The button of a letter or a device message, in two parts: the main one goes where it says, the small one opens
  // the menu. opts: key (which one: the button drawn again for the same letter has the same), again (handed off
  // before and no longer waiting), waiting (its analysis is not there yet), disabled, onGo(choose: the dialog even
  // with a default, way: open's), onError(text), group (a letter's: its menu lists the sessions open there). It draws
  // itself again when the default changes or a handoff is on its way.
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
        toggleMenu({
          key: now.key,
          anchor: more,
          group: now.group,
          onError: now.onError,
          onChoose: function () { root.dotBridgeSplit.onGo(true); },
          onWay: function (way) { root.dotBridgeSplit.onGo(false, way); }
        });
      }
    });
    paintSplit(root);
    return root;
  }

  // The button drawn anew for the same letter hands over to the one on the page, which stays (while the letter is the
  // same: once it has changed its card is drawn anew, and keepFocus finds the new one). So does a record line that
  // follows a session, after what is in it.
  function takeOver(was, fresh) {
    if (fresh.dotBridgeLine) {
      was.dotBridgeLine = fresh.dotBridgeLine;
      paintLine(was);
      return;
    }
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
    follow(o.key, more);
    showExpanded(more, Boolean(menu && menu.key === o.key));
  }

  // A button drawn anew: the menu that is open at it, or about to, goes with it.
  function follow(key, anchor) {
    [menu, asking].forEach(function (one) { if (one && one.key === key) one.anchor = anchor; });
  }

  function paintSplits() {
    document.querySelectorAll(".handoff-split").forEach(paintSplit);
  }

  function showExpanded(anchor, on) {
    anchor.setAttribute("aria-expanded", String(on));
    anchor.classList.toggle("is-expanded", on);
  }

  function closeMenu() {
    asking = null;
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
  // this time…" above it while there is a default (without one each press asks anyway), and first of all, for a group's
  // letter, the sessions open in the group's working folder. They are asked for before it opens: once open, the menu
  // keeps its size. opts: key, anchor, onChoose (none: only the list), onError; for sessions group, onWay(way: open's),
  // only (nothing but the sessions), known (the ones to list when they cannot be told in time), waiting(session: the
  // letter waits for it now) and onSessions(rows: as they are, null when they cannot be told).
  function toggleMenu(opts) {
    var again = [menu, asking].some(function (one) { return Boolean(one && one.key === opts.key); });
    closeMenu();
    if (again || !view) return;
    if (!opts.group || !sessionTarget()) {
      showMenu(opts, opts.anchor, []);
      return;
    }
    var mine = asking = { key: opts.key, anchor: opts.anchor };
    var focused = document.activeElement;
    var asked = sessionsOf(opts.group);
    if (opts.onSessions) asked.then(opts.onSessions);
    inTime(asked).then(function (rows) {
      if (asking !== mine) return;
      asking = null;
      // Nor where the user has gone on to something else meanwhile: the menu takes the focus.
      var now = document.activeElement;
      if (!mine.anchor.isConnected || mine.anchor.disabled) return;
      if (now && now !== document.body && now !== focused && now !== mine.anchor) return;
      showMenu(opts, mine.anchor, rows || opts.known || []);
    });
  }

  // As many sessions as a menu lists; the dialog ("Somewhere else this time…") has them all.
  var MENU_SESSIONS = 6;

  function menuList(title) {
    var list = el("div", "handoff-menu-list");
    list.setAttribute("role", "group");
    list.setAttribute("aria-label", title);
    var head = el("div", "group-menu-section", title);
    head.setAttribute("aria-hidden", "true");
    list.appendChild(head);
    return list;
  }

  // A press on a session sends the letter there now: neither the default target nor the default session changes.
  function sessionList(opts, sessions) {
    var list = menuList(T("handoff.menu_sessions"));
    sessions.slice(0, MENU_SESSIONS).forEach(function (s) {
      var name = sessionLabel(s);
      var here = Boolean(opts.waiting && opts.waiting(s));
      var item = menuItem("", "menuitem", function () {
        opts.onWay({ target: sessionTarget().id, mode: "running", session: s.id });
      });
      item.disabled = here;
      item.title = name;
      var active = timeText(s.last_active);
      var about = [active ? T("handoff.session_active", { time: active }) : "",
        s.can_wake === false ? T("handoff.session_speak") : ""].filter(Boolean).join(" · ");
      item.firstChild.appendChild(el("bdi", "handoff-session-name", name));
      if (about) item.firstChild.appendChild(el("span", "handoff-session-about", about));
      if (here || s.default) {
        item.appendChild(el("span", "handoff-session-tag", T(here ? "handoff.session_waiting" : "handoff.session_default")));
      }
      list.appendChild(item);
    });
    return list;
  }

  function menuDivider() {
    var line = el("div", "group-menu-divider");
    line.setAttribute("role", "separator");
    return line;
  }

  function showMenu(opts, anchor, sessions) {
    if (opts.only && sessions.every(function (s) { return opts.waiting(s); })) return;
    var box = el("div", "context-menu handoff-menu");
    box.setAttribute("role", "menu");
    box.setAttribute("aria-label", T(opts.only ? "handoff.menu_sessions" : "shell.settings_handoff_label"));
    if (sessions.length) box.appendChild(sessionList(opts, sessions));
    if (!opts.only) {
      if (sessions.length) box.appendChild(menuDivider());
      if (opts.onChoose && defaultTarget()) {
        box.appendChild(menuItem(T("handoff.go_elsewhere"), "menuitem", opts.onChoose));
        box.appendChild(menuDivider());
      }
      box.appendChild(defaultList(opts));
    }
    box.addEventListener("keydown", menuKey);
    document.body.appendChild(box);
    menu = { key: opts.key, box: box, anchor: anchor };
    showExpanded(anchor, true);
    placeMenu();
    box.classList.add("is-open");
    menuItems()[0].focus({ preventScroll: true });
  }

  function defaultList(opts) {
    var list = menuList(T("shell.settings_handoff_label"));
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
    return list;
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

  // Under its button, their right edges together, or above it where there is more room and it does not fit below; never
  // outside the window nor over the button, where the press meant to close it would choose something: what does not fit
  // scrolls.
  function placeMenu() {
    var px = window.DotBridgeData.themePx;
    var pad = px("--menu-pad");
    var gap = px("--menu-anchor-gap");
    var at = menu.anchor.getBoundingClientRect();
    var height = menu.box.offsetHeight || px("--menu-fallback-height");
    var right = (window.innerWidth || px("--menu-viewport-width")) - pad;
    var bottom = (window.innerHeight || px("--menu-viewport-height")) - pad;
    var under = Math.ceil(at.bottom + gap);
    var over = Math.floor(Math.min(at.top - gap, bottom));   // where the menu ends when it is above
    var down = under + height <= bottom || bottom - under >= over - pad;
    var room = Math.max(0, Math.floor(down ? bottom - under : over - pad));
    var y = down ? under : over - Math.min(height, room);
    menu.box.style.setProperty("--menu-room", room + "px");
    var width = menu.box.offsetWidth || px("--menu-fallback-width");   // with the scroll bar, where it has got one
    var x = Math.max(pad, Math.min(at.right - width, right - width));
    menu.box.style.setProperty("--menu-x", Math.round(x) + "px");
    menu.box.style.setProperty("--menu-y", Math.round(y) + "px");
  }

  function closeMenuFor(ev) {
    var at = ev.target;
    if (menu && !(at && at.nodeType === 1 && (menu.box.contains(at) || menu.anchor.contains(at)))) closeMenu();
  }
  document.addEventListener("pointerdown", function (ev) {
    if (asking && !asking.anchor.contains(ev.target)) asking = null;
    closeMenuFor(ev);
  }, true);
  // Escape before the menu is there: it does not open, and nothing behind it closes.
  document.addEventListener("keydown", function (ev) {
    if (!asking || ev.key !== "Escape") return;
    asking = null;
    ev.preventDefault();
    ev.stopPropagation();
  }, true);
  document.addEventListener("scroll", closeMenuFor, true);
  window.addEventListener("resize", closeMenu);
  window.addEventListener("blur", closeMenu);
  // Back from another window, where a session may have been opened or closed.
  window.addEventListener("focus", function () {
    document.querySelectorAll(".msg-handoff.is-session").forEach(function (line) {
      var o = line.dotBridgeLine;
      if (others[o.record.id] && o.record.outcome !== "claimed") askOthers(o);
    });
  });
  DotBridgeI18n.onChange(function () {
    closeMenu();
    paintSplits();
  });

  // Hands group letters off. refs: [{group, filename, blob}]. One letter goes straight to the default the button
  // named, when nothing is in the way; otherwise, when that fails (with the reason), and with choose, in the dialog.
  // key: the split button it was pressed on. way: {target, mode, session}, a way the user has just chosen for this
  // letter (a running session, or a new one), gone at once as the default is. lastTarget: preselected in the dialog
  // when it is still offered and there is no default to preselect (handing the same letter off again). onDone(result)
  // after a handoff that reached its target; onSettled() when an attempt failed or its result is not to be shown here
  // any more (leave), so that the page refreshes either way: a failed attempt is a record too.
  function open(opts) {
    var refs = opts.refs || [];
    var way = opts.way || null;
    var said = opts.choose ? null : way ? optionOf(view, way.target) : defaultTarget();
    var key = opts.key || "";
    if (!refs.length || modalHost().isOpen() || !begin(key, said && refs.length === 1)) return Promise.resolve(null);
    var visit = visits;
    return Promise.resolve(window.DotBridgeData.handoffPreview(refs)).then(function (preview) {
      if (!preview || preview.ok === false) {
        return { error: (preview && preview.error) || T("handoff.failed") };
      }
      var alone = refs.length === 1 && preview.letters.length === 1 && !(preview.blocked || []).length;
      var there = way ? optionOf(preview.targets, way.target) : null;
      var target = !alone ? null : way ? there && ready(there, preview.groups)
        : straightTo(said, preview.targets, preview.groups);
      if (!target) return { preview: preview };
      // Without a way, the backend decides for each group: its default session, or a new one.
      return Promise.resolve(way ? window.DotBridgeData.handoffConfirm(preview.token, target.id, way.mode, way.session)
        : window.DotBridgeData.handoffConfirm(preview.token, target.id)).catch(function () {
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
      var saved = opts.choose ? null : way ? { id: way.target } : defaultTarget(went.preview.targets);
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
    // How it goes and to which session, once the user has chosen (here, or by opts.way): not changed for them after.
    var wantMode = opts.way ? opts.way.mode : null;
    var wantSession = opts.way && opts.way.session ? opts.way.session : null;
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

    // A group's default session, where its working folder takes handoffs in.
    function defaultSession(g) {
      return g.workspace_state === "linked" && g.running_hooks && (preview.sessions || []).filter(function (s) {
        return s.group === g.group && s.default;
      })[0] || null;
    }

    // Whether what is chosen is what one press would do later, with the target as the default: each group's default
    // session, or a new one where there is none.
    function asByDefault() {
      if (chosenMode() !== "running") return !(canRun(picker.option()) && preview.groups.some(defaultSession));
      if (!sessionSelect) return true;
      var usual = defaultSession(preview.groups[0]);
      return Boolean(usual && usual.id === sessionSelect.value);
    }

    // The clipboard holds one repository's prompt at a time: with several, each is copied with its own button.
    function copiesByRepo() {
      var chosen = picker && picker.option();
      return Boolean(chosen && chosen.kind === "clipboard" && (preview.clipboard || []).length > 1);
    }

    function canConfirm() {
      var chosen = picker && picker.option();
      if (!chosen || !preview.letters.length || copiesByRepo()) return false;
      // Several groups: each goes to its default session, one without goes to a new one, which needs only the folder.
      if (chosenMode() === "running" && preview.groups.length === 1) {
        return preview.groups[0].workspace_state === "linked" && Boolean(preview.groups[0].running_hooks);
      }
      if (!needsFolder(chosen)) return true;
      return preview.groups.every(function (g) { return g.workspace_state === "linked"; });
    }

    // How it goes: a new session, or a session already running in the working folder. The row is there whenever a
    // target can go either way, and so is the space of what a running session needs below it (unseen until it is
    // chosen): choosing a target or a way moves nothing. The row is off for the targets that have one way.
    // Preselected while the user has not chosen: the running session where a group has a default one, and that one.
    function paintMode() {
      if (!modeSelect) return;
      var running = canRun(picker.option());
      modeSelect.disabled = !running;
      modeSelect.value = running ? wantMode || (preview.groups.some(defaultSession) ? "running" : "new") : "new";
      // An AI that cannot take a handoff into its running session from here (yet): the prompt can be copied.
      modeSelect.title = !running && isAi(picker.option()) ? T("handoff.mode_copy_instead") : "";
      while (runningEl.firstChild) runningEl.removeChild(runningEl.firstChild);
      runningEl.classList.remove("is-hidden-el");
      runningEl.classList.toggle("is-unseen", chosenMode() !== "running");
      if (preview.groups.length === 1) {
        var g = preview.groups[0];
        var row = el("div", "device-handoff-row handoff-session-row");
        row.appendChild(el("span", "device-dialog-label", T("handoff.session_label")));
        sessionSelect = el("select", "remark-input setting-select device-handoff-select");
        sessionSelect.setAttribute("aria-label", T("handoff.session_label"));
        (preview.sessions || []).filter(function (s) { return s.group === g.group; }).forEach(function (s) {
          var item = el("option", "", sessionText(s));
          item.value = s.id;
          sessionSelect.appendChild(item);
        });
        var next = el("option", "", T("handoff.session_next"));
        next.value = "";
        sessionSelect.appendChild(next);
        var usual = defaultSession(g);
        // The one chosen has ended: the default again.
        sessionSelect.value = [].some.call(sessionSelect.options, function (o) { return o.value === wantSession; })
          ? wantSession : usual ? usual.id : "";
        sessionSelect.addEventListener("change", function () {
          wantSession = sessionSelect.value;
          always.off(!asByDefault());
        });
        row.appendChild(sessionSelect);
        runningEl.appendChild(row);
      } else {
        sessionSelect = null;
        runningEl.appendChild(el("div", "device-dialog-hint", T("handoff.running_groups")));
      }
      always.off(!asByDefault());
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
            wantMode = modeSelect.value;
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
        // The way chosen goes with it, never left to the backend; only with several groups does it say for each which
        // is meant by "running" (its default session, or a new one).
        var mode = chosenMode() === "running" ? (preview.groups.length === 1 ? "running" : null)
          : goes(picker.option(), "new") ? "new" : null;
        var session = mode === "running" && sessionSelect.value ? sessionSelect.value : null;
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
    isBusy: function () { return Boolean(going || (host && host.isBusy())); },
    closeIfAllowed: function () { return Boolean(host && host.closeIfAllowed()); }
  };
})();
