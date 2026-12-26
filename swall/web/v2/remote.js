/* Dot Bridge v2: remote groups (swall/remote_groups.py). The sidebar's list under "Remote Sessions" with the dialogs to
 * make, join and set one, and the conversation of one in the chat card. A group's conversation is opened like a
 * device's, by the ID "remote:<group>": devices.js keeps the conversation with one computer, and chat.js knows only
 * the two together (createChat). Everything that comes from another computer goes on the page with textContent only. */
(function () {
  "use strict";

  var T = DotBridgeI18n.T;
  var PREFIX = "remote:";
  var PERMISSIONS = [["", "remote.permissions_as_usual"], ["acceptEdits", "remote.permissions_accept_edits"],
    ["auto", "remote.permissions_auto"], ["bypassPermissions", "remote.permissions_bypass"]];
  // What a receipt says, and why a message was not begun: [how the pill looks, its words].
  var SESSIONS = { busy: "remote.session_busy", idle: "remote.session_idle", asking: "remote.session_asking",
    away: "remote.session_away" };
  var RECEIPTS = { queued: ["sent", "remote.state_queued"], closed: ["sent", "remote.state_closed"],
    started: ["read", "remote.state_started"], taken: ["read", "remote.state_taken"],
    withdrawn: ["read", "remote.state_withdrawn"], unsure: ["failed", "remote.state_unsure"] };
  var FAILURES = { no_ai: "remote.state_failed_no_ai", no_folder: "remote.state_failed_no_folder",
    open_failed: "remote.state_failed_open_failed", left: "remote.state_failed_left", gone: "remote.state_failed_gone" };
  // What the dialog says of a computer without Claude Code's command, by what there is.
  var LIMITS = { other: "remote.ai_other", none: "remote.ai_none" };
  var LIMITS_OPEN = { other: "remote.ai_other_desktop", none: "remote.ai_none_desktop" };
  var CLOSED = { no_hook: "remote.state_closed_no_hook", unasked: "remote.state_closed_unasked" };
  // What Claude Code's own command tools call the rest of a call; any other tool's names are shown as they are.
  var PARTS = { description: "remote.part_description", run_in_background: "remote.part_background",
    dangerouslyDisableSandbox: "remote.part_no_sandbox", timeout: "remote.part_timeout" };
  // Milliseconds: how long a message may be on its way before it counts as one that waits; how long an answer's
  // buttons take no click after they have moved, with something else where the pointer was; how long a dialog waits
  // for what it is to say.
  var UNHEARD = 60000;
  var MOVED = 800;
  var PATIENCE = 3000;

  // The words the conversations with the computers themselves use.
  function d(key) {
    return window.DotBridgeDevices.t(DotBridgeI18n.lang(), key);
  }

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = String(text);
    if (tag === "button") node.type = "button";
    return node;
  }

  function clear(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function data() {
    return window.DotBridgeData;
  }

  // One change by the user: {ok, …}, a failure that never came back included.
  function change(action, values) {
    return Promise.resolve(data().remoteChange(action, values)).then(function (res) {
      return res && res.ok ? res : { ok: false, error: (res && res.error) || d("op_failed") };
    }, function () {
      return { ok: false, error: d("op_failed") };
    });
  }

  function groupIcon(size) {
    return window.DotBridgeDevices.svgIcon(size, null, [
      ["path", { d: "M4 5h16a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H9l-4 4v-4H4a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1z" }],
      ["path", { d: "M8 9l3 2-3 2M13 13h3" }]
    ]);
  }

  /* ====== Dialogs, the same in the sidebar and in the chat card ====== */

  // host: {modalHost, toast, changed(group)}.
  function createDialogs(host) {
    function failed(box, text) {
      box.textContent = text;
      box.classList.toggle("is-hidden-el", !text);
    }

    // group: the row to join or to set; none, a new one. What the dialog says depends on what is there: it is asked
    // for first, so that nothing in the dialog moves later, and it opens without when no answer comes.
    var asking = false;

    function openGroup(group) {
      if (asking) return;
      asking = true;
      var late = new Promise(function (done) { setTimeout(done, PATIENCE); });
      Promise.race([Promise.resolve(data().remoteSessions(group ? group.id : "")).catch(function () {}), late]).then(function (res) {
        asking = false;
        openWith(group, res && res.ok ? res : null);
      });
    }

    // there: remoteSessions, or null.
    function openWith(group, there) {
      var joined = Boolean(group && group.joined);
      var able = !there || there.open;
      var fields = {};
      var modal = host.modalHost.open({
        title: !group ? T("remote.new_title") : T(joined ? "remote.settings_title" : "remote.join_title", { name: group.name }),
        confirmLabel: T(!group ? "remote.create_btn" : joined ? "remote.save_btn" : "remote.join_btn"),
        build: function (body) {
          function field(label, node, hint) {
            var row = el("div", "device-dialog-field");
            var head = el("label", "device-dialog-label", label);
            head.htmlFor = node.id;
            row.appendChild(head);
            row.appendChild(node);
            if (hint) row.appendChild(el("div", "device-dialog-hint", hint));
            body.appendChild(row);
            return row;
          }

          if (!joined) body.appendChild(el("div", "device-banner device-banner--info", T("remote.obey_note")));
          if (there && there.ai !== "claude") {
            var limits = el("div", "device-banner device-banner--warn", T((able ? LIMITS_OPEN : LIMITS)[there.ai],
              { names: there.names.join(DotBridgeI18n.listSep()) }));
            limits.id = "remote-limits";
            body.appendChild(limits);
          }
          if (!group) {
            fields.name = el("input", "remark-input");
            fields.name.id = "remote-name";
            fields.name.type = "text";
            fields.name.maxLength = 40;
            fields.name.placeholder = T("remote.name_placeholder");
            field(T("remote.name_label"), fields.name);
          }
          fields.folder = el("input", "remark-input");
          fields.folder.id = "remote-folder";
          fields.folder.type = "text";
          fields.folder.spellcheck = false;
          fields.folder.value = (group && group.folder) || "";
          var row = field(T("remote.folder_label"), fields.folder);
          var choose = el("button", "btn-soft", T("remote.folder_choose"));
          choose.id = "remote-folder-choose";
          choose.addEventListener("click", function () {
            choose.disabled = true;
            Promise.resolve(data().deviceChooseFolder(fields.folder.value.trim())).then(function (picked) {
              choose.disabled = false;
              if (picked && picked.path) {
                fields.folder.value = picked.path;
                failed(fields.error, "");
              } else if (picked && picked.error) {
                failed(fields.error, picked.error);
              }
            }, function () { choose.disabled = false; });
          });
          var chooseRow = el("div", "remote-choose-row");
          chooseRow.appendChild(choose);
          row.appendChild(chooseRow);
          row.appendChild(el("div", "device-dialog-hint", T(able ? "remote.folder_hint" : "remote.folder_hint_only")));

          if (joined && there && able) {
            fields.session = el("select", "remark-input setting-select");
            fields.session.id = "remote-session";
            fields.session.appendChild(new Option(T("remote.session_default"), ""));
            there.sessions.forEach(function (one) {
              fields.session.appendChild(new Option(one.title || one.short, one.id));
            });
            fields.session.value = there.chosen;
            fields.session.classList.toggle("is-hidden-el", !there.taking);
            field(T("remote.session_label"), fields.session, there.taking ? "" : T("remote.session_none"));
          }

          fields.permissions = el("select", "remark-input setting-select");
          fields.permissions.id = "remote-permissions";
          PERMISSIONS.forEach(function (row) {
            var option = el("option", "", T(row[1]));
            option.value = row[0];
            fields.permissions.appendChild(option);
          });
          // What only Claude Code does is not asked about where there is none.
          fields.permissions.value = joined ? group.permissions : able ? "bypassPermissions" : "";
          field(T("remote.permissions_label"), fields.permissions, T("remote.permissions_hint"))
            .classList.toggle("is-hidden-el", !able);

          var share = el("label", "remote-share");
          fields.share = el("input");
          fields.share.id = "remote-share";
          fields.share.type = "checkbox";
          fields.share.checked = !joined || group.share;
          share.appendChild(fields.share);
          share.appendChild(el("span", "", T("remote.share_label")));
          var shared = el("div", "device-dialog-field" + (able ? "" : " is-hidden-el"));
          shared.appendChild(share);
          shared.appendChild(el("div", "device-dialog-hint", T("remote.share_hint")));
          body.appendChild(shared);

          fields.error = el("div", "device-dialog-error is-hidden-el");
          fields.error.setAttribute("role", "alert");
          body.appendChild(fields.error);
          body.addEventListener("input", function () { failed(fields.error, ""); });

          if (joined) {
            var more = el("div", "remote-more-row");
            var pause = el("button", "btn-soft", T(group.paused ? "remote.resume_btn" : "remote.pause_btn"));
            pause.addEventListener("click", function () {
              run({ action: "state", values: { group: group.id, state: group.paused ? "on" : "paused" } });
            });
            var leave = el("button", "btn-soft remote-leave-btn", T("remote.leave_btn"));
            leave.addEventListener("click", function () {
              modal.close();
              openLeave(group);
            });
            more.appendChild(pause);
            more.appendChild(leave);
            body.appendChild(more);
          }
        },
        onConfirm: function () {
          var folder = fields.folder.value.trim();
          if (!folder) {
            failed(fields.error, T("remote.folder_missing"));
            fields.folder.focus();
            return;
          }
          var values = { folder: folder, permissions: fields.permissions.value, share: fields.share.checked };
          if (group) {
            values.group = group.id;
            // One that is not open just now is not in the list, and stays chosen.
            values.session = !joined ? "" : fields.session && fields.session.value !== there.chosen ? fields.session.value
              : group.session;
          } else {
            values.name = fields.name.value.trim();
          }
          run({ action: group ? "join" : "create", values: values, entered: true });
        }
      });
      if (!modal) return;
      var label = modal.confirmBtn.textContent;
      (fields.name || fields.folder).focus();

      function run(step) {
        failed(fields.error, "");
        modal.setBusy(true, d("processing"));
        change(step.action, step.values).then(function (res) {
          modal.setBusy(false, label);
          if (!res.ok) {
            failed(fields.error, res.error);
            return;
          }
          modal.close();
          host.changed(res.group);
          if (step.entered && res.open_once) openOnce(res.group);
        });
      }
    }

    function openLeave(group) {
      host.modalHost.open({
        title: T("remote.leave_title", { name: group.name }),
        confirmLabel: T("remote.leave_btn"),
        danger: true,
        build: function (body) {
          var others = group.devices.some(function (one) { return !one.local; });
          body.appendChild(el("div", "device-dialog-hint", T(others ? "remote.leave_note" : "remote.leave_note_last")));
        },
        onConfirm: function (modal) {
          modal.setBusy(true, d("processing"));
          change("state", { group: group.id, state: "left" }).then(function (res) {
            modal.close();
            if (!res.ok) host.toast(res.error);
            host.changed(group.id);
          });
        }
      });
    }

    // While the user is at this computer: whatever the AI asks on entering a folder for the first time.
    function openOnce(gid) {
      host.modalHost.open({
        title: T("remote.open_title"),
        confirmLabel: T("remote.open_btn"),
        cancelLabel: T("remote.open_later"),
        focusConfirm: true,
        build: function (body) { body.appendChild(el("div", "device-dialog-hint", T("remote.open_note"))); },
        onConfirm: function (modal) {
          modal.setBusy(true, d("processing"));
          change("open", { group: gid }).then(function (res) {
            modal.close();
            host.toast(res.ok ? T("remote.opened") : res.error);
          });
        }
      });
    }

    return { open: openGroup };
  }

  /* ====== The sidebar: rows for createDrawerController's section ====== */

  // host: {modalHost, toast, render(), drawRows, openChat(group)}.
  function createDrawer(host) {
    var st = { groups: [], paused: false, serial: 0 };
    var dialogs = createDialogs({ modalHost: host.modalHost, toast: host.toast, changed: load });

    function load() {
      if (!data() || typeof data().remoteStatus !== "function") return Promise.resolve();
      var ticket = ++st.serial;
      return Promise.resolve(data().remoteStatus()).then(function (res) {
        if (ticket !== st.serial || !res || res.ok === false) return;
        st.groups = res.groups || [];
        st.paused = Boolean(res.paused);
        host.render();
      }).catch(function () {});
    }

    function pauseAll(paused) {
      return change("pause_all", { paused: paused }).then(function (res) {
        if (!res.ok) host.toast(res.error);
        return load();
      });
    }

    function buildPaused() {
      var box = el("div", "device-banner device-banner--warn remote-paused");
      box.appendChild(el("span", "", T("remote.paused_all_note")));
      var resume = el("button", "btn-soft", T("remote.resume_all"));
      resume.addEventListener("click", function () {
        resume.disabled = true;
        pauseAll(false);
      });
      box.appendChild(resume);
      return box;
    }

    function buildRow(group) {
      var row = el("button", "nav-item device-nav-item remote-nav-item" + (group.joined ? "" : " is-unjoined"));
      row.setAttribute("data-remote-id", group.id);
      var icon = el("span", "device-sys-icon");
      icon.appendChild(groupIcon(14));
      row.appendChild(icon);
      var copy = el("span", "device-row-copy");
      var top = el("span", "device-row-top");
      var name = el("bdi", "nav-item-label device-row-name", group.name);
      name.title = group.name;
      top.appendChild(name);
      copy.appendChild(top);
      if (group.asks > 0) row.classList.add("is-asking");
      var sub = !group.joined ? T("remote.not_joined") : group.asks > 0 ? T("remote.asks_waiting", { n: group.asks })
        : group.paused ? T("remote.paused_tag")
        : group.last_preview || group.devices.map(function (one) { return one.name; }).join(DotBridgeI18n.listSep());
      var line = el("span", "device-row-sub", sub);
      line.title = sub;
      copy.appendChild(line);
      row.appendChild(copy);
      if (group.unread > 0) {
        var count = el("span", "pill-new device-unread-pill", group.unread > 99 ? "99+" : String(group.unread));
        count.setAttribute("aria-label", group.unread + " " + d("unread_badge"));
        row.appendChild(count);
      }
      row.addEventListener("click", function () {
        if (group.joined) host.openChat(group);
        else dialogs.open(group);
      });
      return row;
    }

    function buildNew() {
      var add = el("button", "nav-add-btn remote-new-btn");
      var plus = el("span", "nav-add-plus", "+");
      plus.setAttribute("aria-hidden", "true");
      add.appendChild(plus);
      add.appendChild(el("span", "", T("remote.new_group")));
      add.addEventListener("click", function () { dialogs.open(null); });
      return add;
    }

    // The parts of the section above the computers themselves (devices.js bodyParts). active: the open conversation.
    function parts(lang, active) {
      var rows = st.paused ? [{ key: "remote-paused", sig: lang, build: buildPaused }] : [];
      rows.push({
        key: "remote-groups",
        sig: "",
        build: function () { return el("div", "nav-list device-list remote-list"); },
        update: function (list) {
          host.drawRows(list, st.groups.map(function (group) {
            return {
              key: "remote:" + group.id,
              sig: JSON.stringify([lang, group]),
              build: function () { return buildRow(group); },
              update: function (row) { row.classList.toggle("is-active", active === PREFIX + group.id); }
            };
          }).concat([{ key: "remote-new", sig: lang, build: buildNew }]));
        }
      });
      return rows;
    }

    return {
      load: load,
      parts: parts,
      unread: function () { return st.groups.reduce(function (sum, g) { return sum + (g.unread || 0) + (g.asks || 0); }, 0); },
      menu: function () {
        return st.groups.some(function (g) { return g.joined; })
          ? { label: T(st.paused ? "remote.resume_all" : "remote.pause_all"), run: function () { pauseAll(!st.paused); } } : null;
      }
    };
  }

  /* ====== The conversation of one group in the chat card ====== */

  // Rows of a list, each drawn again only when what it shows (sig) has changed: what is being written or read in one
  // stays as it is while the others move on.
  function draw(box, rows) {
    var there = {};
    Array.prototype.slice.call(box.children).forEach(function (node) { there[node.getAttribute("data-key")] = node; });
    var place = box.firstChild;
    rows.forEach(function (row) {
      var node = there[row.key];
      delete there[row.key];
      if (!node || node.dotBridgeSig !== row.sig) {
        var fresh = row.build();
        fresh.dotBridgeSig = row.sig;
        fresh.setAttribute("data-key", row.key);
        if (node) {
          if (place === node) place = fresh;
          box.replaceChild(fresh, node);
        }
        node = fresh;
      }
      if (node === place) place = place.nextSibling;
      else box.insertBefore(node, place);
    });
    Object.keys(there).forEach(function (key) { box.removeChild(there[key]); });
  }

  // Whether the user can see this window: not minimized or on another desktop, and the one they are in.
  function inView() {
    return document.visibilityState !== "hidden" && document.hasFocus();
  }

  // host: createChatController's, and remoteToEl, remoteSettingsEl, remoteSideEl, remoteMenuEl, syncSidebarLayout.
  function createGroupChat(host) {
    var modalHost = window.DotBridgeDevices.createModalHost(function () { return DotBridgeI18n.lang(); });
    var dialogs = createDialogs({ modalHost: modalHost, toast: host.onToast, changed: function () { refresh(st.id); } });
    // By group: drafts, what was being written; targets, whom it is for (none chosen yet: aim). names: what a target
    // was called, for one that is gone since. only: the session whose words alone are shown. words, picks: what is
    // being answered to a question, by its ID. asked: the questions as they stand in the feed. open: the long texts the
    // user has opened.
    var st = { id: null, group: null, messages: [], sessions: [], asks: [], asked: [], error: "", serial: 0, sending: false,
      drafts: {}, targets: {}, names: {}, only: null, words: {}, picks: {}, open: {}, toLatest: false, menu: null };
    var below = el("button", "btn-soft remote-below is-hidden-el");
    below.addEventListener("click", function () {
      var next = belowSight()[0];
      if (next) host.chatFeedEl.scrollTop = next.offsetTop;
      st.asked.forEach(function (ask) { moved(nodeOf(ask)); });
      showBelow();
    });
    host.chatFeedEl.parentNode.appendChild(below);
    host.chatFeedEl.addEventListener("scroll", showBelow);
    // What stayed for the pointer goes with it. A node drawn anew under a pointer at rest is not told when that leaves.
    ["mousemove", "mouseleave"].forEach(function (name) {
      document.documentElement.addEventListener(name, function () {
        if (st.asked.some(function (ask) { return ask.over && !nodeOf(ask).matches(":hover"); })) render();
      });
    });

    function others() {
      return st.group ? st.group.devices.filter(function (one) { return !one.local; }) : [];
    }

    function sessionName(one) {
      return one.name + " · " + one.title;
    }

    // Everything a message can be for: the computers, each with the sessions open there.
    function places() {
      var rows = [];
      (st.group ? st.group.devices : []).forEach(function (device) {
        rows.push({ id: device.id, name: device.name, note: T(device.local ? "remote.place_here" : "remote.place_computer") });
        st.sessions.forEach(function (one) {
          if (one.device === device.id && one.state !== "away") {
            rows.push({ id: one.target, name: sessionName(one), note: T(SESSIONS[one.state]), session: true });
          }
        });
      });
      rows.forEach(function (row) { st.names[row.id] = row.name; });
      return rows;
    }

    // Whom the next message is for. With one other computer that is the obvious one, until the user says otherwise.
    function aim() {
      if (!st.targets[st.id]) {
        var list = others();
        return list.length === 1 ? [list[0].id] : [];
      }
      return st.targets[st.id];
    }

    function toggle(id) {
      var now = aim();
      // A session and the computer it is on are one place: for both, the same thing would be done there twice.
      st.targets[st.id] = now.indexOf(id) >= 0 ? now.filter(function (one) { return one !== id; })
        : now.filter(function (one) { return one.split("/")[0] !== id && one !== id.split("/")[0]; }).concat([id]);
      renderComposer();
      renderSide();
    }

    function enter(gid) {
      if (st.id === gid) return;
      leave();
      st.id = gid;
      st.group = null;
      st.messages = [];
      st.sessions = [];
      st.asks = [];
      st.asked = [];
      st.only = null;
      st.toLatest = true;
      clear(host.chatFeedEl);
      clear(host.remoteSideEl);
      host.chatWindowEl.classList.add("is-device-mode", "is-remote-mode");
      host.syncSidebarLayout();
      host.composerInputEl.value = st.drafts[gid] || "";
    }

    function leave() {
      if (!st.id) return;
      st.drafts[st.id] = host.composerInputEl.value;
      st.serial += 1;
      clearTimeout(st.timer);
      closeMenu();
      modalHost.dismiss();
      clear(host.chatFeedEl);
      st.asked = [];
      showBelow();
    }

    function exit() {
      if (!st.id) return;
      leave();
      st.id = null;
      host.chatWindowEl.classList.remove("is-device-mode", "is-remote-mode", "is-sidebar-narrow");
      host.chatBadgeEl.classList.remove("device-head-badge");
      host.composerInputEl.disabled = false;
      host.composerSendEl.disabled = false;
      if (typeof host.renderComposerChrome === "function") host.renderComposerChrome();
    }

    function refresh(gid) {
      if (!gid) return Promise.resolve(false);
      enter(gid);
      var ticket = ++st.serial;
      return Promise.all([data().remoteStatus(), data().remoteMessages(gid)]).then(function (all) {
        if (ticket !== st.serial) return false;
        var failed = !all[1] || all[1].ok === false || !all[0] || all[0].ok === false;
        // Not listed any more once every computer has left: its window still says which one it was.
        if (!failed) st.group = all[0].groups.find(function (g) { return g.id === gid; })
          || (st.group && Object.assign({}, st.group, { joined: false, devices: [], unread: 0 }));
        st.error = failed ? (all[1] && all[1].error) || d("messages_load_failed") : "";
        if (!failed) {
          st.messages = all[1].messages;
          st.sessions = all[1].sessions || [];
          st.asks = all[1].asks || [];
        }
        render();
        markSeen();
        return true;
      }, function () {
        if (ticket !== st.serial) return false;
        st.error = d("messages_load_failed");
        render();
        return false;
      });
    }

    // Shown to the user: what is new in it is no longer unread. That refreshes the sidebar, and this once more.
    function markSeen() {
      if (st.id && st.group && !st.error && (st.group.unread || st.group.asks_new) && inView()) change("read", { group: st.id });
    }

    // One step of the user's in the conversation; what it changed shows with the refresh.
    function act(action, values, button) {
      if (button) button.disabled = true;
      return change(action, values).then(function (res) {
        if (!res.ok) {
          if (button) button.disabled = false;
          host.onToast(res.error);
        } else {
          refresh(st.id);
        }
        return res.ok;
      });
    }

    /* ---- The sessions, beside the conversation ---- */

    function lastWords(one) {
      var said = one.said[one.said.length - 1];
      return said ? (said[0] === "user" ? T("remote.you_said", { text: said[2] }) : said[2]) : "";
    }

    function buildSession(one) {
      var row = el("div", "remote-session is-" + one.state);
      var main = el("button", "device-sidebar-row remote-session-main");
      main.setAttribute("aria-pressed", String(st.only === one.target));
      main.classList.toggle("is-active", st.only === one.target);
      main.appendChild(el("span", "remote-dot"));
      var copy = el("span", "device-sidebar-copy");
      var top = el("span", "device-sidebar-top");
      var name = el("bdi", "device-sidebar-name", one.title);
      name.title = one.title;
      top.appendChild(name);
      top.appendChild(el("span", "remote-session-state", T(SESSIONS[one.state])));
      copy.appendChild(top);
      copy.appendChild(el("span", "device-sidebar-preview", lastWords(one).split("\n")[0]));
      main.appendChild(copy);
      main.addEventListener("click", function () {
        st.only = st.only === one.target ? null : one.target;
        st.toLatest = true;
        render();
      });
      row.appendChild(main);
      if (one.state !== "away") {
        var chosen = aim().indexOf(one.target) >= 0;
        var at = el("button", "remote-at" + (chosen ? " is-on" : ""), "@");
        at.title = T("remote.at_tip", { name: one.title });
        at.setAttribute("aria-label", at.title);
        at.setAttribute("aria-pressed", String(chosen));
        at.addEventListener("click", function () { toggle(one.target); });
        row.appendChild(at);
      }
      return row;
    }

    function renderSide() {
      var rows = [];
      var lang = DotBridgeI18n.lang();
      (st.group ? st.group.devices : []).forEach(function (device) {
        var mine = st.sessions.filter(function (one) { return one.device === device.id; });
        rows.push({ key: device.id, sig: JSON.stringify([lang, device]), build: function () {
          var head = el("div", "remote-machine");
          head.appendChild(el("bdi", "", device.name));
          head.appendChild(el("span", "", device.local ? T("remote.place_here") : device.state === "paused" ? T("remote.paused_tag") : ""));
          return head;
        } });
        if (!mine.length) {
          rows.push({ key: device.id + "-none", sig: lang, build: function () {
            return el("div", "remote-no-session", T("remote.no_session"));
          } });
        }
        mine.forEach(function (one) {
          rows.push({ key: one.target, build: function () { return buildSession(one); },
            sig: JSON.stringify([lang, one.title, one.state, lastWords(one), st.only === one.target, aim().indexOf(one.target) >= 0]) });
        });
      });
      draw(host.remoteSideEl, rows);
    }

    /* ---- Messages ---- */

    function stateOf(msg, to) {
      if (msg.delivery === "pending") return ["pending", T("remote.state_sending")];
      if (msg.delivery === "failed") return ["failed", T("remote.state_send_failed")];
      if (to.state === "moved") return ["read", T("remote.state_moved", { name: placeName(msg, to.code) })];
      if (to.silent) return ["pending", T("remote.state_silent")];
      var over = to.state && RECEIPTS[to.state] && !waits(to);
      if (over) {   // what came too late has changed nothing
        var said = T(RECEIPTS[to.state][1]);
        return [RECEIPTS[to.state][0], to.order === "move" || to.order === "withdraw" && to.state !== "withdrawn"
          ? T("remote.state_kept", { state: said }) : said];
      }
      if (to.lost && to.state !== "failed") return ["failed", T("remote.state_lost")];
      if (to.order === "move") return ["pending", T("remote.state_moving", { name: placeName(msg, to.order_to) })];
      if (to.order === "withdraw") return ["pending", T("remote.state_withdrawing")];
      if (to.state === "failed") return ["failed", T(FAILURES[to.code] || "remote.state_failed")];
      if (to.order) return ["pending", T("remote.state_opening")];
      if (to.state) return [RECEIPTS[to.state][0], T(CLOSED[to.code] || RECEIPTS[to.state][1])];
      var there = st.group && st.group.devices.find(function (one) { return one.id === to.device; });
      if (there && there.local) return ["pending", T(to.run ? "remote.state_starting" : "remote.state_waiting_here")];
      return ["sent", T(there && there.state === "paused" ? "remote.state_paused_there" : "remote.state_waiting")];
    }

    function isHere(to) {
      return Boolean(st.group && st.group.devices.some(function (one) { return one.local && one.id === to.device; }));
    }

    function waits(to) {
      return to.state === "queued" || to.state === "closed";
    }

    // Milliseconds until a message nobody has taken yet counts as one that waits, or 0: it does. Before that it is on
    // its way, and there is nothing to decide.
    function soon(msg) {
      var left = new Date(msg.at).getTime() + UNHEARD - Date.now();
      return left > 2 * UNHEARD ? 0 : Math.max(0, left);   // dated by a clock that is ahead: how long, nobody can tell
    }

    // What the user can still decide about a message at one place, in the order of the buttons; nothing about one that
    // has begun, that they took back, or that is on its way. While it waits to go somewhere else they can take it back.
    function choices(msg, to) {
      if (msg.answers || msg.delivery !== "published" || to.order === "withdraw"
          || to.state && to.state !== "failed" && !waits(to)) return [];
      if (to.order === "move") return ["withdraw"];
      if (to.state === "failed") return to.lost ? ["move", "withdraw"] : ["move"];
      if (!to.state && !to.lost && !to.order && (to.run || soon(msg))) return [];
      return (waits(to) && !to.lost && !to.order ? ["open"] : []).concat(["move", "withdraw"]);
    }

    // A computer that has been taken off the list has no name any more.
    function targetName(to) {
      var one = to.session && st.sessions.find(function (row) { return row.target === to.id; });
      var name = to.name || T("remote.place_gone");
      return one ? sessionName(one) : to.session ? st.names[to.id] || name + " · " + to.session.slice(0, 8) : name;
    }

    // The name of a place a message has been given to, or is to be.
    function placeName(msg, id) {
      var there = msg.to.find(function (to) { return to.id === id; });
      var device = st.group && st.group.devices.find(function (one) { return one.id === id.split("/")[0]; });
      return targetName(there || { id: id, session: id.split("/")[1] || "", name: device ? device.name : "" });
    }

    function pill(state) {
      return el("span", "device-delivery-pill device-delivery-pill--" + state[0], state[1]);
    }

    function waitText(msg, to, text) {
      return el("span", "remote-wait-text", msg.to.length > 1 ? targetName(to) + DotBridgeI18n.listSep() + text : text);
    }

    // Opened, and not heard of: only the user can see why, at that computer.
    function buildSilent(msg, to) {
      var box = el("div", "remote-wait remote-silent");
      box.appendChild(waitText(msg, to, T(isHere(to) ? "remote.silent_here" : "remote.silent_there")));
      return box;
    }

    // What the user can do with a message that waits: nothing is done with it by itself.
    function buildWait(msg, to) {
      var able = choices(msg, to);
      var box = el("div", "remote-wait");
      box.appendChild(waitText(msg, to, stateOf(msg, to)[1]));
      function button(label, run) {
        var node = el("button", "btn-soft", label);
        node.addEventListener("click", function () { run(node); });
        box.appendChild(node);
      }
      function order(what, node, where) {
        return act("order", { group: msg.group, message: msg.id, target: to.id, do: what, to: where || "" }, node);
      }
      // Everywhere it has not been yet. The computer that has it lets go of it before another begins.
      function elsewhere() {
        return places().filter(function (row) { return !msg.to.some(function (one) { return one.id === row.id; }); });
      }
      if (able.indexOf("open") >= 0) button(T("remote.wait_open"), function (node) { order("open", node); });
      if (able.indexOf("move") >= 0 && elsewhere().length) {
        button(T("remote.wait_move"), function (node) {
          openMenu(node, elsewhere(), function (id) {
            closeMenu();
            order("move", node, id);
          });
        });
      }
      if (able.indexOf("withdraw") >= 0) button(T("remote.wait_withdraw"), function (node) { order("withdraw", node); });
      return box;
    }

    function longText(key, text, cls) {
      var node = el("div", cls, text);
      if (text.length > 600 || text.split("\n").length > 12) {
        node.classList.toggle("is-cut", !st.open[key]);
        var more = el("button", "remote-more", T(st.open[key] ? "remote.less" : "remote.more"));
        more.addEventListener("click", function () {
          st.open[key] = !st.open[key];
          node.classList.toggle("is-cut", !st.open[key]);
          more.textContent = T(st.open[key] ? "remote.less" : "remote.more");
        });
        var both = el("div");
        both.appendChild(node);
        both.appendChild(more);
        return both;
      }
      return node;
    }

    function buildMessage(msg) {
      var card = el("article", "msg-card device-msg-card" + (msg.mine && !msg.by ? " is-mine" : ""));
      card.setAttribute("data-message-id", msg.id);
      var meta = el("div", "msg-meta");
      var who = el("span", "msg-who");
      who.appendChild(el("span", "who-dot " + (msg.by ? "who-dot--blue" : "who-dot--teal")));
      who.appendChild(el("bdi", "", msg.by ? msg.from_name + (msg.by.title ? " · " + msg.by.title : "")
        : T(msg.mine ? "remote.from_me" : "remote.from_me_there", { name: msg.from_name })));
      if (msg.answers) who.appendChild(el("span", "device-delivery-pill device-delivery-pill--read", T("remote.result_tag")));
      else if (msg.by) who.appendChild(el("span", "device-delivery-pill device-delivery-pill--read", T("remote.work_tag")));
      if (!msg.to.length && msg.delivery !== "published") who.appendChild(pill(stateOf(msg, {})));
      meta.appendChild(who);
      var right = el("span", "msg-meta-right");
      right.appendChild(el("span", "msg-time", window.DotBridgeDevices.formatMessageTime(msg.at)));
      meta.appendChild(right);
      card.appendChild(meta);
      var asked = msg.answers && st.messages.find(function (m) { return m.id === msg.answers; });
      if (asked) card.appendChild(el("div", "remote-asked", T("remote.in_reply", { text: asked.body.split("\n")[0] })));
      if (!msg.answers) {
        var line = el("div", "remote-targets");
        msg.to.forEach(function (to) {
          var one = el("span", "remote-target");
          one.appendChild(el("bdi", "remote-target-name", "@" + targetName(to)));
          if (!choices(msg, to).length) one.appendChild(pill(stateOf(msg, to)));   // else the box below says it
          line.appendChild(one);
        });
        if (!msg.to.length) line.appendChild(el("span", "remote-note", T("remote.note_tag")));
        card.appendChild(line);
      }
      card.appendChild(longText(msg.id, msg.body, "device-msg-body"));
      msg.to.forEach(function (to) {
        if (choices(msg, to).length) card.appendChild(buildWait(msg, to));
        else if (to.silent) card.appendChild(buildSilent(msg, to));
      });
      return card;
    }

    // What was said in the sessions, between the messages: lines of one session one after the other go together.
    function buildSaid(block) {
      var box = el("div", "remote-said");
      var head = el("div", "remote-said-head");
      head.appendChild(el("bdi", "", sessionName(block.session)));
      head.appendChild(el("span", "msg-time", window.DotBridgeDevices.formatMessageTime(block.rows[0][1])));
      box.appendChild(head);
      block.rows.forEach(function (row, n) {
        box.appendChild(longText(block.key + n, row[0] === "user" ? T("remote.you_said", { text: row[2] }) : row[2],
          "remote-said-text" + (row[0] === "user" ? " is-user" : "")));
      });
      return box;
    }

    /* ---- What a session asks ---- */

    function buildAsk(ask) {
      var box = el("section", "remote-ask");
      var id = ask.id;
      var head = el("div", "remote-ask-head");
      head.appendChild(el("strong", "", T(ask.questions.length ? "remote.ask_choice" : ask.tool === "ExitPlanMode"
        ? "remote.ask_plan" : "remote.ask_tool", { name: ask.name + (ask.title ? " · " + ask.title : ""), tool: ask.tool })));
      head.appendChild(el("span", "msg-time", window.DotBridgeDevices.formatMessageTime(ask.at)));
      box.appendChild(head);
      if (ask.text) box.appendChild(el("pre", "remote-ask-text", ask.text));
      if (ask.cut) box.appendChild(el("div", "remote-ask-cut", T("remote.ask_cut", { n: ask.cut })));
      if (ask.more.length) {   // the rest of the call: what it is really allowed to do may be in there
        var more = el("dl", "remote-ask-more");
        var known = ask.tool === "Bash" || ask.tool === "PowerShell" ? PARTS : {};
        ask.more.forEach(function (row) {
          var name = Object.prototype.hasOwnProperty.call(known, row[0]) ? T(known[row[0]]) : row[0];
          more.appendChild(el("dt", "", name));
          more.appendChild(el("dd", "", name !== row[0] && row[1] === "true" ? T("remote.part_yes") : row[1]));
        });
        box.appendChild(more);
      }
      if (ask.left) box.appendChild(el("div", "remote-ask-cut", T("remote.ask_left", { n: ask.left })));
      if (ask.masked) box.appendChild(el("div", "remote-ask-cut", T("remote.ask_masked", { n: ask.masked })));
      if (ask.until) box.appendChild(el("div", "remote-ask-until", T("remote.ask_until",
        { time: window.DotBridgeDevices.formatMessageTime(ask.until) })));
      var picks = st.picks[id] = st.picks[id] || {};
      ask.questions.forEach(function (question, n) {
        var part = el("fieldset", "remote-question");
        part.appendChild(el("legend", "", question.question));
        var chosen = picks[n] = picks[n] || { picked: [], own: "" };
        question.options.forEach(function (option, place) {
          var label = el("label", "remote-option");
          var input = el("input");
          input.type = question.multi ? "checkbox" : "radio";
          input.name = id + n;
          input.checked = chosen.picked.indexOf(place) >= 0;
          input.addEventListener("change", function () {
            chosen.picked = question.multi ? chosen.picked.filter(function (one) { return one !== place; }) : [];
            if (input.checked) chosen.picked = chosen.picked.concat([place]).sort(function (a, b) { return a - b; });
            settle();
          });
          label.appendChild(input);
          var copy = el("span");
          copy.appendChild(el("span", "", option.label));
          if (option.description) copy.appendChild(el("small", "", option.description));
          label.appendChild(copy);
          part.appendChild(label);
        });
        var own = el("input", "remark-input");
        own.type = "text";
        own.placeholder = T("remote.ask_own");
        own.setAttribute("aria-label", own.placeholder);
        own.value = chosen.own;
        own.addEventListener("input", function () {
          chosen.own = own.value;
          settle();
        });
        part.appendChild(own);
        box.appendChild(part);
      });

      var foot = el("div", "remote-ask-foot");
      var words = el("input", "remark-input remote-ask-words");
      words.type = "text";
      words.placeholder = T("remote.ask_words");
      words.setAttribute("aria-label", words.placeholder);
      words.value = st.words[id] || "";
      words.addEventListener("input", function () { st.words[id] = words.value; });
      foot.appendChild(words);
      var deny = el("button", "btn-soft", T("remote.ask_deny"));
      var allow = el("button", "btn-soft remote-allow", T(ask.questions.length ? "remote.ask_send" : "remote.ask_allow"));
      var buttons = el("span", "remote-ask-buttons");
      buttons.appendChild(deny);
      buttons.appendChild(allow);
      foot.appendChild(buttons);
      box.appendChild(foot);

      // The answer to each question, null while one has none: which options, by their place, and the user's own words,
      // which stand instead of the one option.
      function answers() {
        var all = ask.questions.map(function (question, n) {
          var own = picks[n].own.trim();
          return { picked: own && !question.multi ? [] : picks[n].picked, own: own };
        });
        return all.every(function (one) { return one.picked.length || one.own; }) ? all : null;
      }

      function settle() {
        var over = Boolean(ask.answered || ask.over);
        allow.disabled = over || !answers();
        deny.disabled = words.disabled = over;
      }

      function reply(what) {
        var said = what === "allow" ? answers() : [];
        allow.disabled = deny.disabled = true;   // one answer
        act("reply", { device: ask.device, ask: id, of: ask.of, do: what, text: what === "deny" ? words.value : "",
          answers: said }).then(function (ok) { if (!ok) settle(); });
      }

      // A click of the mouse (detail) on what was somewhere else a moment ago was meant for what was here then.
      function answering(node, what) {
        node.addEventListener("click", function (ev) {
          if (!ev.detail || Date.now() - (box.dotBridgeMoved || 0) >= MOVED) reply(what);
        });
      }

      answering(deny, "deny");
      answering(allow, "allow");
      settle();
      if (ask.answered || ask.over) {
        box.classList.add("is-answered");
        foot.insertBefore(el("span", "remote-ask-sent", T(ask.over ? "remote.ask_over" : ask.answered === "allow"
          ? "remote.ask_allowed" : "remote.ask_denied", { name: ask.name })), words);
        words.classList.add("is-hidden-el");
      }
      return box;
    }

    function nodeOf(ask) {
      return Array.prototype.find.call(host.chatFeedEl.children, function (node) { return node.getAttribute("data-key") === ask.id; });
    }

    // The questions as they stand in the feed. A new one goes below those there are, so that none of them moves; one
    // that needs no answer any more stays while the pointer is on it, or the next would come to be under it.
    function askedNow() {
      var rows = st.asked.map(function (was) {
        var node = nodeOf(was);
        return st.asks.find(function (ask) { return ask.id === was.id; })
          || (node && node.matches(":hover") ? Object.assign({}, was, { over: true }) : null);
      }).filter(Boolean);
      return rows.concat(st.asks.filter(function (ask) { return !rows.some(function (one) { return one.id === ask.id; }); }));
    }

    function unanswered(ask) {
      return !ask.answered && !ask.over;
    }

    function moved(node) {
      if (!node) return;
      node.dotBridgeMoved = Date.now();
      node.querySelector(".remote-ask-buttons").animate([{ opacity: 0.4 }, { opacity: 1 }], MOVED);
    }

    // The questions that wait below what is in sight.
    function belowSight() {
      var end = host.chatFeedEl.scrollTop + host.chatFeedEl.clientHeight;
      return st.asked.filter(unanswered).map(nodeOf).filter(function (node) {
        return node && node.offsetTop + node.offsetHeight / 2 > end;
      });
    }

    function showBelow() {
      var n = belowSight().length;
      below.classList.toggle("is-hidden-el", !n);
      if (n) below.textContent = T("remote.asks_below", { n: n });
    }

    /* ---- The composer: whom it is for ---- */

    function closeMenu() {
      if (!st.menu) return;
      st.menu = null;
      clear(host.remoteMenuEl);
      host.remoteMenuEl.classList.add("is-hidden-el");
    }

    // rows of places(); pick(id). word: what has been written after the @, only those with it are listed. The keys take
    // the first one there; in a menu a button opened, none before the user has gone to one: that would send already.
    function openMenu(from, rows, pick, word) {
      var wanted = (word || "").toLowerCase();
      rows = rows.filter(function (row) { return row.name.toLowerCase().indexOf(wanted) >= 0; });
      closeMenu();
      if (!rows.length) return;
      st.menu = { from: from, rows: rows, pick: pick, at: from === host.composerInputEl ? 0 : -1 };
      rows.forEach(function (row, n) {
        var item = el("button", "to-option remote-place" + (row.session ? " is-session" : ""));
        item.setAttribute("role", "option");
        item.appendChild(el("bdi", "to-option-name", row.name));
        item.appendChild(el("small", "", row.note));
        item.addEventListener("mousedown", function (ev) { ev.preventDefault(); });
        item.addEventListener("click", function () { pick(row.id); });
        host.remoteMenuEl.appendChild(item);
        if (n === st.menu.at) item.classList.add("is-focused");
      });
      host.remoteMenuEl.classList.remove("is-hidden-el");
    }

    function moveMenu(step) {
      var items = host.remoteMenuEl.children;
      if (st.menu.at >= 0) items[st.menu.at].classList.remove("is-focused");
      st.menu.at = st.menu.at < 0 && step < 0 ? items.length - 1 : (st.menu.at + step + items.length) % items.length;
      items[st.menu.at].classList.add("is-focused");
      items[st.menu.at].scrollIntoView({ block: "nearest" });
    }

    // The @ being written at the caret, if any: where it starts, and what follows it.
    function written() {
      var input = host.composerInputEl;
      var before = input.value.slice(0, input.selectionStart);
      var found = /(^|\s)@([^\s@]*)$/.exec(before);
      return found ? { start: before.length - found[2].length - 1, end: before.length, word: found[2] } : null;
    }

    function onInput() {
      if (!st.id) return;
      if (!st.targets[st.id] && host.composerInputEl.value.trim()) st.targets[st.id] = aim();   // whoever comes or goes
      var at = written();
      if (!at) {
        if (st.menu && st.menu.from === host.composerInputEl) closeMenu();
        return;
      }
      openMenu(host.composerInputEl, places(), function (id) {
        var now = written();
        var input = host.composerInputEl;
        if (now) {
          input.value = input.value.slice(0, now.start) + input.value.slice(now.end);
          input.selectionStart = input.selectionEnd = now.start;
        }
        closeMenu();
        if (aim().indexOf(id) < 0) toggle(id);
        input.focus();
      }, at.word);
    }

    // Before anything else sees the key: with the menu closed it is theirs.
    function onKey(ev) {
      if (!st.id || !st.menu || ev.isComposing) return;
      if (host.remoteMenuEl.contains(ev.target) && ev.key !== "Escape") return;
      if (ev.key === "ArrowDown" || ev.key === "ArrowUp") moveMenu(ev.key === "ArrowDown" ? 1 : -1);
      else if (st.menu.at < 0 && ev.key !== "Escape") {
        if (ev.key === "Tab") closeMenu();
        return;
      } else if ((ev.key === "Enter" && !ev.ctrlKey && !ev.metaKey) || ev.key === "Tab") st.menu.pick(st.menu.rows[st.menu.at].id);
      else if (ev.key === "Escape") closeMenu();
      else return;
      ev.preventDefault();
      ev.stopImmediatePropagation();
    }

    function lockedText() {
      if (!st.group && st.error) return "";   // nobody can tell: the error says so
      return !st.group || !st.group.joined ? T("remote.locked_not_joined") : !others().length ? T("remote.locked_alone") : "";
    }

    function renderTargets(locked) {
      clear(host.remoteToEl);
      if (locked) return;
      places();
      var add = el("button", "mini-chip remote-add", T("remote.at_btn"));
      add.setAttribute("aria-haspopup", "listbox");
      add.addEventListener("click", function () {
        if (st.menu && st.menu.from === "add") closeMenu();
        else openMenu("add", places(), toggle);
      });
      host.remoteToEl.appendChild(add);
      aim().forEach(function (id) {
        var chip = el("button", "mini-chip is-on remote-aim", "@" + (st.names[id] || id.slice(33, 41)));
        chip.appendChild(el("span", "remote-aim-x", "✕"));
        chip.title = T("remote.aim_remove");
        chip.addEventListener("click", function () { toggle(id); });
        host.remoteToEl.appendChild(chip);
      });
      if (!aim().length) host.remoteToEl.appendChild(el("span", "remote-to-label", T("remote.note_hint")));
    }

    function renderComposer() {
      var text = lockedText(), locked = Boolean(text) || !st.group;
      renderTargets(locked);
      host.deviceLockedNoticeEl.classList.toggle("is-hidden-el", !text);
      host.deviceLockedNoticeEl.textContent = text;
      host.composerInputEl.disabled = locked || st.sending;
      host.composerInputEl.placeholder = locked ? "" : T(aim().length ? "remote.composer_placeholder" : "remote.composer_note");
      host.composerSendEl.disabled = locked || st.sending;
      host.composerSendEl.textContent = d(st.sending ? "delivery_pending" : "send_btn");
      if (typeof host.onUpdateJumpLatest === "function") host.onUpdateJumpLatest();
    }

    function sendMessage() {
      var body = host.composerInputEl.value;
      if (!st.group || st.sending || lockedText()) return;
      closeMenu();
      if (!body.trim()) {
        host.composerInputEl.focus();
        return;
      }
      var gid = st.id;
      st.sending = true;
      renderComposer();
      change("send", { group: gid, to: aim(), body: body }).then(function (res) {
        st.sending = false;
        if (res.ok) st.drafts[gid] = "";
        if (st.id !== gid) return;
        if (res.ok) {
          host.composerInputEl.value = "";
          st.toLatest = true;
        } else {
          host.onToast(res.error);
        }
        renderComposer();
        host.composerInputEl.focus();
        if (res.ok) refresh(gid);
      });
    }

    /* ---- All of it ---- */

    function about(msg) {
      return !st.only || msg.to.some(function (to) { return to.id === st.only; })
        || Boolean(msg.by) && msg.from + "/" + msg.by.id === st.only;
    }

    function feedRows(lang) {
      var rows = [], at = "";
      st.messages.filter(about).forEach(function (msg) {   // they are in order, whatever their dates say
        if (msg.at > at) at = msg.at;
        rows.push({ at: at, key: msg.id, sig: JSON.stringify([lang, msg, st.group && st.group.devices,
          msg.to.map(targetName), msg.to.map(function (to) { return choices(msg, to); })]),
          build: function () { return buildMessage(msg); } });
      });
      st.sessions.forEach(function (one) {
        if (st.only && st.only !== one.target) return;
        one.said.forEach(function (said, n) { rows.push({ at: said[1], said: said, session: one, n: n }); });
      });
      rows = rows.map(function (row, n) { return [row, n]; }).sort(function (a, b) {
        return a[0].at < b[0].at ? -1 : a[0].at > b[0].at ? 1 : a[1] - b[1];
      }).map(function (pair) { return pair[0]; });
      var drawn = [];
      rows.forEach(function (row) {
        var last = drawn[drawn.length - 1];
        if (!row.said) {
          drawn.push(row);
        } else if (last && last.block && last.block.session.target === row.session.target) {
          last.block.rows.push(row.said);
        } else {
          var block = { session: row.session, rows: [row.said], key: row.session.target + row.said[1] + row.said[2].slice(0, 40) };
          drawn.push({ block: block, key: block.key, build: function () { return buildSaid(block); } });
        }
      });
      var keys = {};
      drawn.forEach(function (row) {
        if (row.block) row.sig = JSON.stringify([lang, sessionName(row.block.session), row.block.rows]);
        keys[row.key] = (keys[row.key] || 0) + 1;
        if (keys[row.key] > 1) row.key += "#" + keys[row.key];
      });
      return drawn;
    }

    function render() {
      if (!st.id) return;
      var lang = DotBridgeI18n.lang();
      var name = st.group ? st.group.name : "";
      host.chatTitleEl.textContent = name;
      host.chatTitleEl.title = name;
      clear(host.chatBadgeEl);
      host.chatBadgeEl.appendChild(groupIcon(17));
      host.chatBadgeEl.classList.add("device-head-badge");
      document.title = "Dot Bridge · " + name;
      host.chatMembersEl.textContent = T("remote.head_sub", {
        names: (st.group ? st.group.devices : []).map(function (one) { return one.name; }).join(DotBridgeI18n.listSep()) });
      host.remoteSettingsEl.textContent = T("remote.settings_btn");
      if (st.only && !st.sessions.some(function (one) { return one.target === st.only; })) st.only = null;
      renderSide();
      renderComposer();

      var rows = [], waited = [];
      if (st.error) {
        st.asked = [];
        rows.push({ key: "error", sig: st.error, build: function () {
          var banner = el("div", "device-feed-banner device-feed-banner--danger", st.error);
          banner.setAttribute("role", "alert");
          return banner;
        } });
      } else {
        rows = feedRows(lang);
        if (!rows.length) {
          rows.push({ key: "empty", sig: lang + name, build: function () {
            var empty = el("div", "feed-empty device-feed-empty");
            empty.appendChild(el("strong", "device-empty-title", T("remote.empty_title", { name: name })));
            empty.appendChild(el("p", "device-empty-tip", T("remote.empty_tip")));
            return empty;
          } });
        }
        if (st.group && st.group.ai_stopped) {
          rows.push({ key: "stopped", sig: lang, build: function () {
            var box = el("div", "remote-wait remote-stopped");
            box.appendChild(el("span", "remote-wait-text", T("remote.ai_stopped")));
            var on = el("button", "btn-soft", T("remote.ai_continue"));
            on.addEventListener("click", function () {
              act("order", { group: st.id, message: "", target: "", do: "continue", to: "" }, on);
            });
            box.appendChild(on);
            return box;
          } });
        }
        waited = st.asked;
        st.asked = askedNow();
        st.asked.forEach(function (ask) {
          rows.push({ key: ask.id, sig: JSON.stringify([lang, ask]), build: function () { return buildAsk(ask); } });
        });
      }
      var feed = host.chatFeedEl;
      var top = feed.scrollTop;
      var atEnd = feed.scrollHeight - top - feed.clientHeight < 40;
      var before = {}, inSight = [], under = null;
      Array.prototype.forEach.call(feed.children, function (node) {
        var key = node.getAttribute("data-key");
        before[key] = node.offsetTop - top;
        if (before[key] + node.offsetHeight > 0 && before[key] < feed.clientHeight) inSight.push(key);
        if (node.matches(":hover")) under = key;
      });
      // The question the user may be about to answer: the one under the pointer, else the first in sight.
      var asks = inSight.filter(function (key) { return waited.some(function (ask) { return ask.id === key && unanswered(ask); }); });
      var held = asks.indexOf(under) >= 0 ? under : asks[0];
      draw(feed, rows);
      var after = {};
      Array.prototype.forEach.call(feed.children, function (node) { after[node.getAttribute("data-key")] = node; });
      // What the user reads stays where it was, though something above it is gone or new; at the end of the feed what
      // comes shows, but for a question there: it stays, and what comes below it is only told of (showBelow).
      var kept = after[held] ? held : atEnd ? null : inSight.find(function (key) { return after[key]; });
      feed.scrollTop = st.toLatest ? feed.scrollHeight : kept ? after[kept].offsetTop - before[kept]
        : atEnd ? feed.scrollHeight : top;
      st.asked.forEach(function (ask) {
        var node = after[ask.id];
        if (node && Math.abs(node.offsetTop - feed.scrollTop - before[ask.id]) >= 2) moved(node);
      });
      showBelow();
      if (st.messages.length || st.sessions.length) st.toLatest = false;
      // The next one that will have waited long enough by then.
      clearTimeout(st.timer);
      var later = st.messages.filter(function (msg) { return !msg.answers && msg.to.length && soon(msg); }).map(soon);
      if (later.length) st.timer = setTimeout(render, Math.min.apply(null, later) + 50);
      if (typeof host.onUpdateJumpLatest === "function") host.onUpdateJumpLatest();
    }

    host.remoteSettingsEl.addEventListener("click", function () {
      if (st.group && !modalHost.isOpen()) dialogs.open(st.group);
    });
    host.composerInputEl.addEventListener("input", onInput);
    document.addEventListener("keydown", onKey, true);
    document.addEventListener("mousedown", function (ev) {
      if (st.menu && !host.remoteMenuEl.contains(ev.target) && !host.remoteToEl.contains(ev.target)) closeMenu();
    });
    window.addEventListener("focus", markSeen);
    document.addEventListener("visibilitychange", markSeen);
    DotBridgeI18n.onChange(function () { render(); });

    return { refresh: refresh, exit: exit, sendMessage: sendMessage, modalHost: modalHost,
      closeMenu: function () { var open = Boolean(st.menu); closeMenu(); return open; },
      id: function () { return st.id; } };
  }

  // The conversations of the user's own computers as one controller for chat.js: with one computer (devices.js), or of
  // a remote group. At most one of the two has the card.
  function createChat(host) {
    var one = window.DotBridgeDevices.createChatController(host);
    var group = createGroupChat(Object.assign({}, host, { syncSidebarLayout: one.syncSidebarLayout }));
    return Object.assign({}, one, {
      refresh: function (peer) {
        var target = peer || (group.id() ? PREFIX + group.id() : null);
        if (target && target.indexOf(PREFIX) === 0) {
          one.exit();
          return group.refresh(target.slice(PREFIX.length));
        }
        group.exit();
        return one.refresh(peer);
      },
      exit: function () { one.exit(); group.exit(); },
      isActive: function () { return one.isActive() || Boolean(group.id()); },
      activePeerId: function () { return group.id() ? PREFIX + group.id() : one.activePeerId(); },
      sendMessage: function () { return group.id() ? group.sendMessage() : one.sendMessage(); },
      modalFooter: function () { return group.modalHost.footer() || one.modalFooter(); },
      isModalOpen: function () { return group.modalHost.isOpen() || one.isModalOpen(); },
      closeModal: function () { return group.modalHost.closeIfAllowed() || group.closeMenu() || one.closeModal(); }
    });
  }

  window.DotBridgeRemote = { PREFIX: PREFIX, createDrawer: createDrawer, createChat: createChat };
})();
