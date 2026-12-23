/* Dot Bridge v2: the one handoff dialog, for one letter on the chat card, several from the sidebar's menu, and
 * (its target picker, folder row, outcome and record line) a device message and a device card. A card's picker
 * also lists each API that is set up ("api"): it is only sent the handoff file for advice, as its hint says before
 * anything is sent. Each time the user chooses where the letter goes; nothing
 * is preselected for a saved target this device no longer has. Handing off is not marking as read: the letter
 * stays where it is and can go again, elsewhere. A group letter can also go to a Claude Code session already
 * running in its working folder (the next one to speak there, or one chosen): only where the user ticked the hooks
 * that take it in. Linking a folder from here offers the working folder card's reminder tick. Copied for letters
 * of several repositories, each repository's prompt has its own button: they never go into one session together.
 * Every text from the backend (titles, labels, folders, errors) is put on the page with textContent only. */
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

  // What a confirmed handoff did, as the toast says it (HandoffResult or a device handoff's result).
  function outcomeText(res) {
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

  // The dialog for group letters. refs: [{group, filename, blob}]. lastTarget: preselect it when it is still
  // offered (handing the same letter off again). onDone(result) after a handoff that reached its target, and
  // onSettled() whenever the dialog closes (the card refreshes either way: a failed attempt is a record too).
  function open(opts) {
    var refs = opts.refs || [];
    if (!refs.length || modalHost().isOpen()) return Promise.resolve(null);
    return Promise.resolve(window.DotBridgeData.handoffPreview(refs)).then(function (preview) {
      if (!preview || preview.ok === false) {
        return { ok: false, error: (preview && preview.error) || T("handoff.failed") };
      }
      show(preview, opts);
      return { ok: true };
    }).catch(function () {
      return { ok: false, error: T("handoff.failed") };
    });
  }

  function show(first, opts) {
    var preview = first;
    var attempted = false;
    var picker = null;
    var noted = {};
    var linkTicks = {};
    var ticked = {};
    var modeSelect = null;
    var sessionSelect = null;
    var modeRow = null;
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
          Promise.resolve(window.DotBridgeData.linkWorkdir(g.group, g.workspace, true, reminder, box.checked)).then(function (res) {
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
        var whole = copied[repo] && !(res.results || []).some(function (row) { return row.outcome === "failed"; });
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
          if (res && res.code === "preview_changed") {
            showError(res.error || T("handoff.failed"));
            reload();
            return;
          }
          // Nothing was opened anywhere else: the user chooses another target (or links a folder) and tries again.
          showError(outcomeText(res));
          if (res && res.code === "session_gone") {
            reload(true);   // the sessions listed again, without the one that ended
            return;
          }
          if (api.confirmBtn) api.confirmBtn.disabled = !canConfirm();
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
    if (modal) paint();
  }

  window.DotBridgeHandoff = {
    open: open,
    targetPicker: targetPicker,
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
