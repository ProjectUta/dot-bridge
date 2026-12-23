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
  var RECEIPTS = { queued: ["sent", "remote.state_queued"], started: ["read", "remote.state_started"], taken: ["read", "remote.state_taken"],
    unsure: ["failed", "remote.state_unsure"] };
  var FAILURES = { no_ai: "remote.state_failed_no_ai", no_folder: "remote.state_failed_no_folder",
    open_failed: "remote.state_failed_open_failed", left: "remote.state_failed_left" };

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

    // group: the row to join or to set; none, a new one.
    function openGroup(group) {
      var joined = Boolean(group && group.joined);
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
          row.appendChild(el("div", "device-dialog-hint", T("remote.folder_hint")));

          if (joined) {
            fields.session = el("select", "remark-input setting-select");
            fields.session.id = "remote-session";
            fields.session.appendChild(new Option(T("remote.session_default"), ""));
            var sessions = field(T("remote.session_label"), fields.session);
            var none = el("div", "device-dialog-hint is-hidden-el", T("remote.session_none"));
            sessions.appendChild(none);
            Promise.resolve(data().remoteSessions(group.id)).then(function (res) {
              if (!res || !res.ok) return;
              fields.session.classList.toggle("is-hidden-el", !res.taking);
              none.classList.toggle("is-hidden-el", res.taking);
              res.sessions.forEach(function (one) {
                fields.session.appendChild(new Option(one.title || one.short, one.id));
              });
              fields.session.value = res.chosen;
            }, function () {});
          }

          fields.permissions = el("select", "remark-input setting-select");
          fields.permissions.id = "remote-permissions";
          PERMISSIONS.forEach(function (row) {
            var option = el("option", "", T(row[1]));
            option.value = row[0];
            fields.permissions.appendChild(option);
          });
          fields.permissions.value = (group && group.permissions) || "";
          field(T("remote.permissions_label"), fields.permissions, T("remote.permissions_hint"));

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
          var values = { folder: folder, permissions: fields.permissions.value };
          if (group) {
            values.group = group.id;
            values.session = joined ? fields.session.value : "";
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
        build: function (body) { body.appendChild(el("div", "device-dialog-hint", T("remote.leave_note"))); },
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
      var sub = !group.joined ? T("remote.not_joined") : group.paused ? T("remote.paused_tag")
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
      unread: function () { return st.groups.reduce(function (sum, g) { return sum + (g.unread || 0); }, 0); },
      menu: function () {
        return st.groups.some(function (g) { return g.joined; })
          ? { label: T(st.paused ? "remote.resume_all" : "remote.pause_all"), run: function () { pauseAll(!st.paused); } } : null;
      }
    };
  }

  /* ====== The conversation of one group in the chat card ====== */

  // host: createChatController's, and remoteToEl, remoteSettingsEl.
  function createGroupChat(host) {
    var modalHost = window.DotBridgeDevices.createModalHost(function () { return DotBridgeI18n.lang(); });
    var dialogs = createDialogs({ modalHost: modalHost, toast: host.onToast, changed: function () { refresh(st.id); } });
    // drafts and targets: what was being written, and the computer chosen, by group.
    var st = { id: null, group: null, messages: [], error: "", serial: 0, sending: false, drafts: {}, targets: {},
      sig: "", toLatest: false };

    function others() {
      return st.group ? st.group.devices.filter(function (one) { return !one.local; }) : [];
    }

    function target() {
      var list = others();
      return list.find(function (one) { return one.id === st.targets[st.id]; }) || list[0] || null;
    }

    function enter(gid) {
      if (st.id === gid) return;
      leave();
      st.id = gid;
      st.group = null;
      st.messages = [];
      st.sig = "";
      st.toLatest = true;
      clear(host.chatFeedEl);
      host.chatWindowEl.classList.add("is-device-mode", "is-remote-mode");
      host.composerInputEl.value = st.drafts[gid] || "";
    }

    function leave() {
      if (!st.id) return;
      st.drafts[st.id] = host.composerInputEl.value;
      st.serial += 1;
      modalHost.dismiss();
      clear(host.chatFeedEl);
    }

    function exit() {
      if (!st.id) return;
      leave();
      st.id = null;
      host.chatWindowEl.classList.remove("is-device-mode", "is-remote-mode");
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
        var groups = (all[0] && all[0].groups) || [];
        st.group = groups.find(function (g) { return g.id === gid; }) || null;
        var failed = !all[1] || all[1].ok === false;
        st.error = failed ? (all[1] && all[1].error) || d("messages_load_failed") : "";
        if (!failed) st.messages = all[1].messages;
        render();
        // Shown: what is new in it is no longer unread. That refreshes the sidebar, and this once more.
        if (st.group && st.group.unread) change("read", { group: gid });
        return true;
      }, function () {
        if (ticket !== st.serial) return false;
        st.error = d("messages_load_failed");
        render();
        return false;
      });
    }

    function stateOf(msg) {
      if (msg.delivery === "pending") return ["pending", T("remote.state_sending")];
      if (msg.delivery === "failed") return ["failed", T("remote.state_send_failed")];
      if (msg.answers) return null;
      if (msg.receipt) {
        var said = RECEIPTS[msg.receipt.state];
        return said ? [said[0], T(said[1])] : ["failed", T(FAILURES[msg.receipt.code] || "remote.state_failed")];
      }
      if (!msg.mine) return ["pending", T(msg.run ? "remote.state_starting" : "remote.state_waiting_here")];
      var there = st.group && st.group.devices.find(function (one) { return one.id === msg.to; });
      if (st.group && !there) return ["failed", T("remote.state_failed_left")];
      return ["sent", T(there && there.state === "paused" ? "remote.state_paused_there" : "remote.state_waiting")];
    }

    function buildMessage(msg) {
      var card = el("article", "msg-card device-msg-card" + (msg.mine ? " is-mine" : ""));
      card.setAttribute("data-message-id", msg.id);
      var meta = el("div", "msg-meta");
      var who = el("span", "msg-who");
      who.appendChild(el("span", "who-dot " + (msg.mine ? "who-dot--teal" : "who-dot--blue")));
      who.appendChild(el("bdi", "", T("remote.from_to", { from: msg.from_name, to: msg.to_name })));
      if (msg.answers) who.appendChild(el("span", "device-delivery-pill device-delivery-pill--read", T("remote.result_tag")));
      var state = stateOf(msg);
      if (state) who.appendChild(el("span", "device-delivery-pill device-delivery-pill--" + state[0], state[1]));
      meta.appendChild(who);
      var right = el("span", "msg-meta-right");
      right.appendChild(el("span", "msg-time", window.DotBridgeDevices.formatMessageTime(msg.at)));
      meta.appendChild(right);
      card.appendChild(meta);
      var asked = msg.answers && st.messages.find(function (m) { return m.id === msg.answers; });
      if (asked) {
        card.appendChild(el("div", "remote-asked", T("remote.in_reply", { text: asked.body.split("\n")[0] })));
      }
      card.appendChild(el("div", "device-msg-body", msg.body));
      return card;
    }

    function renderTargets(list, to) {
      clear(host.remoteToEl);
      if (!list.length) return;
      host.remoteToEl.appendChild(el("span", "remote-to-label", T("remote.to_label")));
      list.forEach(function (device) {
        var chip = el("button", "mini-chip" + (device === to ? " is-on" : ""), device.name);
        chip.setAttribute("role", "radio");
        chip.setAttribute("aria-checked", String(device === to));
        chip.addEventListener("click", function () {
          st.targets[st.id] = device.id;
          renderComposer();
        });
        host.remoteToEl.appendChild(chip);
      });
    }

    function renderComposer() {
      var list = others();
      var to = target();
      var locked = !st.group || !st.group.joined ? T("remote.locked_not_joined") : !to ? T("remote.locked_alone") : "";
      renderTargets(list, to);
      host.deviceLockedNoticeEl.classList.toggle("is-hidden-el", !locked);
      host.deviceLockedNoticeEl.textContent = locked;
      host.composerInputEl.disabled = Boolean(locked) || st.sending;
      host.composerInputEl.placeholder = locked ? "" : T("remote.composer_placeholder", { name: to.name });
      host.composerSendEl.disabled = Boolean(locked) || st.sending;
      host.composerSendEl.textContent = d(st.sending ? "delivery_pending" : "send_btn");
      if (typeof host.onUpdateJumpLatest === "function") host.onUpdateJumpLatest();
    }

    function render() {
      if (!st.id) return;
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
      renderComposer();

      var sig = JSON.stringify([DotBridgeI18n.lang(), st.id, st.error, st.group && st.group.devices, st.messages]);
      if (sig === st.sig) return;
      st.sig = sig;
      var feed = host.chatFeedEl;
      var top = feed.scrollTop;
      var atEnd = feed.scrollHeight - top - feed.clientHeight < 40;
      clear(feed);
      if (st.error) {
        var banner = el("div", "device-feed-banner device-feed-banner--danger", st.error);
        banner.setAttribute("role", "alert");
        feed.appendChild(banner);
      } else if (!st.messages.length) {
        var empty = el("div", "feed-empty device-feed-empty");
        empty.appendChild(el("strong", "device-empty-title", T("remote.empty_title", { name: name })));
        empty.appendChild(el("p", "device-empty-tip", T("remote.empty_tip")));
        feed.appendChild(empty);
      }
      st.messages.forEach(function (msg) { feed.appendChild(buildMessage(msg)); });
      feed.scrollTop = st.toLatest || atEnd ? feed.scrollHeight : top;
      if (st.messages.length) st.toLatest = false;
      if (typeof host.onUpdateJumpLatest === "function") host.onUpdateJumpLatest();
    }

    function sendMessage() {
      var to = target();
      var body = host.composerInputEl.value;
      if (!st.id || st.sending || !to || !st.group.joined) return;
      if (!body.trim()) {
        host.composerInputEl.focus();
        return;
      }
      var gid = st.id;
      st.sending = true;
      renderComposer();
      change("send", { group: gid, to: to.id, body: body }).then(function (res) {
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

    host.remoteSettingsEl.addEventListener("click", function () {
      if (st.group && !modalHost.isOpen()) dialogs.open(st.group);
    });
    DotBridgeI18n.onChange(function () { render(); });

    return { refresh: refresh, exit: exit, sendMessage: sendMessage, modalHost: modalHost,
      id: function () { return st.id; } };
  }

  // The conversations of the user's own computers as one controller for chat.js: with one computer (devices.js), or of
  // a remote group. At most one of the two has the card.
  function createChat(host) {
    var one = window.DotBridgeDevices.createChatController(host);
    var group = createGroupChat(host);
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
      closeModal: function () { return group.modalHost.closeIfAllowed() || one.closeModal(); }
    });
  }

  window.DotBridgeRemote = { PREFIX: PREFIX, createDrawer: createDrawer, createChat: createChat };
})();
