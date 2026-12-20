/* Dot Bridge v2: the one handoff dialog, for one letter on the chat card, several from the sidebar's menu, and
 * (its target picker, folder row, outcome and record line) a device message and a device card. A card's picker
 * also lists each API that is set up ("api"): it is only sent the handoff file for advice, as its hint says before
 * anything is sent. Each time the user chooses where the letter goes; nothing
 * is preselected for a saved target this device no longer has. Handing off is not marking as read: the letter
 * stays where it is and can go again, elsewhere.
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
  // opened, the prompt copied), and when. target null: an older version did not say where.
  function recordText(record) {
    if (!record) return "";
    var target = record.target;
    var key;
    if (record.outcome === "legacy") {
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
    var when = timeText(record.at);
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

  // The target of the last record that reached it: preselected when the letter goes again (a failed try is not).
  function lastTarget(records) {
    var done = (Array.isArray(records) ? records : []).filter(function (r) {
      return r && r.target && r.outcome !== "failed";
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
    return T("handoff.failed");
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
  // (a group's folder gets the sidebar card's sentence on .claude/settings.local.json).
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
    var lettersEl = el("div", "device-dialog-hint");
    var blockedEl = el("div", "device-dialog-hint");
    var foldersEl = el("div", "device-dialog-field");
    var errEl = el("div", "device-dialog-error is-hidden-el");
    errEl.setAttribute("role", "alert");

    function showError(text) {
      errEl.textContent = text || "";
      errEl.classList.toggle("is-hidden-el", !text);
    }

    function canConfirm() {
      var chosen = picker && picker.option();
      if (!chosen || !preview.letters.length) return false;
      if (!needsFolder(chosen)) return true;
      return preview.groups.every(function (g) { return g.workspace_state === "linked"; });
    }

    var modal = null;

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
        // Said where the folder can be linked, and kept once linked: what linking wrote, and nothing moves.
        if (g.workspace_state !== "linked") noted[g.group] = true;
        foldersEl.appendChild(folderRow(g, {
          label: several ? g.label : null,
          linkNote: noted[g.group] ? T("groupadmin.workdir_card_desc") : null,
          onLink: function (btn) {
            btn.disabled = true;
            chooseAndLink(g.workspace, function (path) {
              return window.DotBridgeData.linkWorkdir(g.group, path);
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
      if (modal && modal.confirmBtn) modal.confirmBtn.disabled = !canConfirm();
    }

    // After a folder was linked, or the letters changed: the same letters, previewed again (a new token). With the
    // versions the card showed: a version that came meanwhile is reported, never handed off instead.
    function reload() {
      if (!modal || !modal.isOpen()) return;
      modal.setBusy(true, T("handoff.confirm_btn"));
      Promise.resolve(window.DotBridgeData.handoffPreview(opts.refs || [])).then(function (next) {
        if (!modal.isOpen()) return;
        modal.setBusy(false, T("handoff.confirm_btn"));
        if (!next || next.ok === false) {
          showError((next && next.error) || T("handoff.failed"));
          if (modal.confirmBtn) modal.confirmBtn.disabled = !canConfirm();
          return;
        }
        showError("");
        preview = next;
        picker.set(next.targets, picker.value());
        paint();
      }).catch(function () {
        if (!modal.isOpen()) return;
        modal.setBusy(false, T("handoff.confirm_btn"));
        showError(T("handoff.failed"));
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
          if (api.confirmBtn) api.confirmBtn.disabled = !canConfirm();
        });
        body.appendChild(lettersEl);
        body.appendChild(blockedEl);
        body.appendChild(picker.row);
        body.appendChild(picker.hint);
        body.appendChild(picker.missing);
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
        showError("");
        picker.select.disabled = true;
        api.setBusy(true, T("handoff.confirm_btn"));
        Promise.resolve(window.DotBridgeData.handoffConfirm(preview.token, target)).then(function (res) {
          attempted = true;
          if (!api.isOpen()) {   // closed meanwhile (the window went): the card still shows the new record
            if (typeof opts.onSettled === "function") opts.onSettled();
            return;
          }
          picker.select.disabled = false;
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
          if (api.confirmBtn) api.confirmBtn.disabled = !canConfirm();
        }).catch(function () {
          attempted = true;
          if (!api.isOpen()) {
            if (typeof opts.onSettled === "function") opts.onSettled();
            return;
          }
          picker.select.disabled = false;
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
