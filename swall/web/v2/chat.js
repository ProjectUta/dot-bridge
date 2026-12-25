(function () {
  "use strict";

  var T = DotBridgeI18n.T;
  var TN = DotBridgeI18n.TN;
  var chatWindowEl = document.getElementById("chat-window");
  var chatBadgeEl = document.getElementById("chat-badge");
  var chatTitleEl = document.getElementById("chat-title");
  var chatTitleTagsEl = document.getElementById("chat-title-tags");
  var chatMembersEl = document.getElementById("chat-members");
  var chatMembersTextEl = document.getElementById("chat-members-text");
  var membersPanelEl = document.getElementById("chat-members-panel");
  var membersPanelOpen = false;
  // 设备私聊时标题下面写设备的信息，不是群成员：另用一行，成员行和面板只在群聊里显示。
  var deviceChatSubEl = document.getElementById("device-chat-sub");
  var filterPendingBtn = document.getElementById("filter-pending-btn");
  var chatFeedEl = document.getElementById("chat-feed");
  var jumpLatestBtnEl = document.getElementById("jump-latest-btn");
  var composerInputEl = document.getElementById("composer-input");
  var composerSendEl = document.getElementById("composer-send");
  var sendCancelBtnEl = document.getElementById("send-cancel-btn");
  var sendConfirmBtnEl = document.getElementById("send-confirm-btn");
  var deviceToChipEl = document.getElementById("device-to-chip");
  var deviceSidebarEl = document.getElementById("device-sidebar");
  var deviceSidebarListEl = document.getElementById("device-sidebar-list");
  var deviceSidebarAddBtnEl = document.getElementById("device-sidebar-add-btn");
  var deviceFilterBarEl = document.getElementById("device-filter-bar");
  var deviceProjectPickerEl = document.getElementById("device-project-picker");
  var deviceProjectBtnEl = document.getElementById("device-project-btn");
  var deviceProjectLabelEl = document.getElementById("device-project-label");
  var deviceProjectMenuEl = document.getElementById("device-project-menu");
  var deviceLockedNoticeEl = document.getElementById("device-composer-locked");
  var devicePendingFilesEl = document.getElementById("device-pending-files");
  var deviceFileInputEl = document.getElementById("device-file-input");
  var deviceAttachBtnEl = document.getElementById("device-attach-btn");
  var devicePasteCardBtnEl = document.getElementById("device-paste-card-btn");
  var deviceDropOverlayEl = document.getElementById("device-drop-overlay");
  var deviceDropIconEl = document.getElementById("device-drop-icon");
  var deviceDropTitleEl = document.getElementById("device-drop-title");
  var deviceDropSubEl = document.getElementById("device-drop-sub");
  var deviceFileMenuEl = document.getElementById("device-file-menu");
  var chipMentionEl = document.getElementById("chip-mention");
  var toPickerEl = document.getElementById("to-picker");
  var chipToEl = document.getElementById("chip-to");
  var chipToLabelEl = document.getElementById("chip-to-label");
  var toDropdownEl = document.getElementById("to-dropdown");
  var toSelectAllEl = document.getElementById("to-select-all");
  var toAllCheckEl = document.getElementById("to-all-check");
  var toOptionListEl = document.getElementById("to-option-list");
  var chipTypeGroupEl = document.getElementById("chip-type-group");
  var chipTypeLockedEl = document.getElementById("chip-type-locked");
  var typeChipEls = [];
  var replyBarEl = document.getElementById("reply-bar");
  var replyBarTextEl = document.getElementById("reply-bar-text");
  var replyBarCloseEl = document.getElementById("reply-bar-close");
  var sendConfirmEl = document.getElementById("send-confirm");
  var composerEl = document.getElementById("composer");
  var sendConfirmTitleEl = document.getElementById("send-confirm-title");
  var sendConfirmMetaEl = document.getElementById("send-confirm-meta");
  var sendConfirmGroupEl = document.getElementById("send-confirm-group");
  var sendConfirmWarningsEl = document.getElementById("send-confirm-warnings");
  var sendConfirmStatusEl = document.getElementById("send-confirm-status");
  var sendConfirmExposureEl = document.getElementById("send-confirm-exposure");
  var sendConfirmPreviewEl = document.getElementById("send-confirm-preview");
  var toastEl = document.getElementById("toast");

  // Letter types are wire values: letters carry them as they are; only their display goes through wire().
  var MSG_TYPES = ["提问", "请求", "交接", "闲聊"];  // i18n: wire
  var KEY_POINT_GROUPS = [
    { kind: "situation", label: "chat.digest_situation" },
    { kind: "differs", label: "chat.digest_differs" },
    { kind: "said", label: "chat.digest_said" },
    { kind: "did", label: "chat.digest_did" }
  ];
  // Prefixes and bullets the model may write in front of a key point; the model's output is not translated.
  var KEY_POINT_PREFIX_RE = /^(做了什么|影响我们|影响|和我们有关|和我们的计划不同|说了什么|需要你定|要点)[：:]\s*/;  // i18n: model
  var KEY_POINT_BULLET_RE = /^(?:\d+\s*[.、)\]]|[-•*])\s*/;  // i18n: model
  var DOT_PALETTE = [
    "who-dot--violet",
    "who-dot--teal",
    "who-dot--amber",
    "who-dot--pink",
    "who-dot--blue"
  ];

  var state = {
    groupId: null,
    loadedGroupId: null,
    loadedSha: null,
    me: "",
    focusId: null,
    focusWarningSha: null,
    lastAppliedFocus: null,
    shouldScrollFocus: false,
    // 打开群或第一次加载时停在最新一封（列表按时间从旧到新排）。
    scrollToLatest: true,
    chatOpenSeen: null,
    filterMode: "all",
    expandedId: null,
    fullBodyOpen: {},
    openAnalysis: null,
    bodyCache: {},
    bodyLoading: {},
    repliesOpen: {},
    recordsOpen: {},
    warningFileOpen: {},
    warningGroupOpen: {},
    warningChangeCache: {},
    warningChangeLoading: {},
    warningAckBusy: {},
    seenCalled: {},
    keptUnseen: {},
    markReadBusy: {},
    typeIdx: MSG_TYPES.length - 1,
    otherMembers: [],
    selectedRecipients: [],
    savedRecipientsBeforeReply: null,
    replyTarget: null,
    toDropdownOpen: false,
    mentionOn: false,
    pendingDraft: null,
    previewRequest: null,
    groupVisit: 0,
    reviewState: null,
    data: null,
    lastDataSig: "",
    initialized: false
  };

  var toastTimer = null;
  var initialOpenHandled = false;
  var JUMP_LATEST_THRESHOLD = 240;
  var jumpLatestRaf = 0;

  function updateJumpLatestVisibility() {
    if (!jumpLatestBtnEl || !chatFeedEl) return;
    var dist = chatFeedEl.scrollHeight - chatFeedEl.clientHeight - chatFeedEl.scrollTop;
    // In a feed only a few lines high the button would cover the letters, or stick out of it.
    var tooLow = chatFeedEl.clientHeight > 0 && chatFeedEl.clientHeight < 120;
    var show = dist > JUMP_LATEST_THRESHOLD && !tooLow;
    jumpLatestBtnEl.classList.toggle("is-visible", show);
    jumpLatestBtnEl.setAttribute("aria-hidden", show ? "false" : "true");
    jumpLatestBtnEl.tabIndex = show ? 0 : -1;
  }

  function scheduleJumpLatestUpdate() {
    if (jumpLatestRaf) return;
    jumpLatestRaf = requestAnimationFrame(function () {
      jumpLatestRaf = 0;
      updateJumpLatestVisibility();
    });
  }

  function clearChildren(el) {
    while (el.firstChild) {
      el.removeChild(el.firstChild);
    }
  }

  // Puts these nodes into the parent, in this order, and moves none that is in its place already: a node that is
  // taken out, even for a moment, loses its hover and focus and starts its animation again.
  function setChildren(parent, nodes) {
    Array.prototype.slice.call(parent.childNodes).forEach(function (node) {
      if (nodes.indexOf(node) === -1) parent.removeChild(node);
    });
    var at = parent.firstChild;
    nodes.forEach(function (node) {
      if (node === at) at = at.nextSibling;
      else parent.insertBefore(node, at);
    });
  }

  // Draws the parent's children again from freshly built ones and keeps the old ones where they are the same.
  // A part that may look different next time (open, busy, disabled) carries a name in dotBridgePart: then the old
  // one stays and takes over the new looks. The handlers of the old ones stay too, so this is only for parts
  // built from the same data.
  function patchChildren(parent, fresh) {
    var old = Array.prototype.slice.call(parent.childNodes);
    setChildren(parent, fresh.map(function (node) {
      for (var i = 0; i < old.length; i += 1) {
        var was = old[i];
        var same = node.dotBridgePart
          ? was.dotBridgePart === node.dotBridgePart
          : !was.dotBridgePart && was.isEqualNode(node);
        if (!same) continue;
        old.splice(i, 1);
        if (node.dotBridgePart) patchElement(was, node);
        return was;
      }
      return node;
    }));
  }

  function patchElement(was, node) {
    if (node.dotBridgeSplit) {   // the handoff's button draws itself
      window.DotBridgeHandoff.takeOver(was, node);
      return;
    }
    ["class", "title", "data-widest", "aria-expanded", "aria-controls", "aria-selected"].forEach(function (name) {
      var value = node.getAttribute(name);
      if (value === was.getAttribute(name)) return;
      if (value === null) was.removeAttribute(name);
      else was.setAttribute(name, value);
    });
    was.disabled = node.disabled;
    patchChildren(was, Array.prototype.slice.call(node.childNodes));
    if (node.dotBridgeLine) window.DotBridgeHandoff.takeOver(was, node);   // from here on it follows its session itself
  }

  function part(el, name) {
    el.dotBridgePart = name;
    return el;
  }

  // What has several things to say in turn keeps the width of the longest one ([data-widest] in the style sheet),
  // so what stands next to it stays where it is.
  function keepWidth(btn, labels) {
    btn.setAttribute("data-widest", labels.join("\n"));
  }

  function showToast(text, duration) {
    if (!text) return;
    toastEl.textContent = String(text);
    // Above the composer, so it never covers what is being written; above a dialog's buttons while one is open.
    window.DotBridgeData.placeToast(toastEl, [devicesChat && devicesChat.modalFooter(), composerEl]);
    toastEl.classList.add("is-show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      toastEl.classList.remove("is-show");
    }, typeof duration === "number" && duration > 0 ? duration : 2400);
  }

  function resolveTheme(theme) {
    if (theme === "dark" || theme === "light") return theme;
    if (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) {
      return "dark";
    }
    return "light";
  }

  function applyTheme(theme) {
    var next = resolveTheme(theme);
    if (document.documentElement.getAttribute("data-theme") !== next) {
      document.documentElement.setAttribute("data-theme", next);
    }
  }

  function createStarIcon(starred) {
    var tpl = document.getElementById("star-icon-tpl");
    var svg = tpl.content.firstElementChild.cloneNode(true);
    svg.setAttribute("fill", starred ? "currentColor" : "none");
    svg.setAttribute("stroke-width", starred ? "1.8" : "2");
    return svg;
  }

  function formatTimeLabel(rawTime) {
    if (!rawTime || typeof rawTime !== "string") return "";
    var match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}:\d{2})/.exec(rawTime);
    if (!match) return rawTime;
    var now = new Date();
    var yyyy = String(now.getFullYear());
    var mm = String(now.getMonth() + 1).padStart(2, "0");
    var dd = String(now.getDate()).padStart(2, "0");
    if (match[1] === yyyy && match[2] === mm && match[3] === dd) {
      return match[4];
    }
    return match[2] + "-" + match[3] + " " + match[4];
  }

  function resolveDotClass(senderId) {
    if (!senderId) return "who-dot--blue";
    var hash = 0;
    for (var i = 0; i < senderId.length; i += 1) {
      hash = ((hash << 5) - hash + senderId.charCodeAt(i)) | 0;
    }
    var idx = Math.abs(hash) % DOT_PALETTE.length;
    return DOT_PALETTE[idx];
  }

  // Each member's state comes from the backend (parser.Membership.state: active, muted, not_joined, departed); the
  // card draws from it and never works it out. muted: a member who muted the group, still in it (written to when
  // chosen, a reply to their letter goes to them), not a default recipient nor waited for.
  function memberState(m) {
    if (m.state === "active" || m.state === "muted" || m.state === "not_joined" || m.state === "departed") return m.state;
    return m.departed ? "departed" : "active";
  }

  function normalizeMembers(rawMembers) {
    return (rawMembers || []).map(function (m) {
      if (typeof m === "string") {
        return {
          id: m,
          displayName: m,
          shortName: m,
          departed: false,
          muted: false,
          state: "active"
        };
      }
      var id = m.id || "";
      var dn = m.display_name || "";
      var hasRemark = Boolean(dn && dn !== id);
      var st = memberState(m);
      return {
        id: id,
        displayName: hasRemark ? dn + " (" + id + ")" : id,
        shortName: hasRemark ? dn : id,
        departed: st === "departed",
        muted: st === "muted",
        state: st
      };
    }).filter(function (m) { return Boolean(m.id); });
  }

  function findMemberInfoEntry(userId) {
    if (!userId || !state.data) return null;
    var members = normalizeMembers(state.data.members);
    for (var i = 0; i < members.length; i += 1) {
      if (members[i].id === userId) return members[i];
    }
    var info = state.data.member_info;
    if (Array.isArray(info)) {
      var list = normalizeMembers(info);
      for (var j = 0; j < list.length; j += 1) {
        if (list[j].id === userId) return list[j];
      }
    } else if (info && typeof info === "object" && Object.prototype.hasOwnProperty.call(info, userId)) {
      var raw = info[userId];
      if (raw && typeof raw === "object") {
        var dn = raw.display_name || "";
        var hasRemark = Boolean(dn && dn !== userId);
        var rawState = memberState(raw);
        return {
          id: userId,
          displayName: hasRemark ? dn + " (" + userId + ")" : userId,
          shortName: hasRemark ? dn : userId,
          departed: rawState === "departed",
          muted: rawState === "muted",
          state: rawState
        };
      }
    }
    return null;
  }

  function isMemberDeparted(userId, msg) {
    if (msg && msg.departed === true) return true;
    if (!userId) return false;
    var entry = findMemberInfoEntry(userId);
    return Boolean(entry && entry.departed);
  }

  function isMemberMuted(userId) {
    var entry = userId ? findMemberInfoEntry(userId) : null;
    return Boolean(entry && entry.muted);
  }

  // The others a new letter goes to by default, and "everyone" (全体): in the group, not muted.
  function defaultRecipients() {
    return state.otherMembers.filter(function (m) { return !m.muted; });
  }

  function displayName(userId) {
    if (!userId) return T("chat.unknown_sender");
    var entry = findMemberInfoEntry(userId);
    if (entry) return entry.displayName;
    return userId;
  }

  function shortDisplayName(userId) {
    if (!userId) return T("chat.unknown_sender");
    var entry = findMemberInfoEntry(userId);
    if (entry) return entry.shortName;
    return userId;
  }

  function formatMessageSender(msg, isMine) {
    if (isMine) return T("chat.me");
    var senderId = msg.sender || msg.from || "";
    var dn = msg.display_name || "";
    if (dn && senderId && dn !== senderId) {
      return dn + " (" + senderId + ")";
    }
    if (dn) return dn;
    if (senderId) return displayName(senderId);
    return T("chat.unknown_sender");
  }

  // 卡片上发件人后面用浅色小字写发给谁：“→ 我”“→ 全体”“→ 我、pinesail”。发给除发件人以外的
  // 全部在群成员（至少两人，静音的不算）时写“全体”；人多时写“甲、乙 等 N 人”。只显示，不影响回复给谁。
  function formatRecipients(msg) {
    var to = Array.isArray(msg.to) ? msg.to.filter(function (id) { return typeof id === "string" && id; }) : [];
    if (!to.length) return "";
    var me = state.me || "";
    var senderId = msg.sender || msg.from || "";
    var everyone = normalizeMembers(state.data && state.data.members).filter(function (m) {
      return !m.departed && !m.muted && m.id !== senderId;
    });
    if (everyone.length > 1 && everyone.every(function (m) { return to.indexOf(m.id) !== -1; })) return T("chat.to_everyone");
    var ordered = to.filter(function (id) { return id === me; }).concat(to.filter(function (id) { return id !== me; }));
    var names = ordered.map(function (id) { return id === me ? T("chat.me") : shortDisplayName(id); });
    var sep = DotBridgeI18n.listSep();
    if (names.length > 3) return T("chat.to_more", { names: names.slice(0, 2).join(sep), n: names.length });
    return T("chat.to_list", { names: names.join(sep) });
  }

  function mentionsMe(msg) {
    var me = state.me || "";
    var senderId = msg.sender || msg.from || "";
    return Boolean(msg.mention === true && me && senderId !== me && Array.isArray(msg.to) && msg.to.indexOf(me) !== -1);
  }

  function setToDropdownOpen(open) {
    state.toDropdownOpen = Boolean(open);
    toDropdownEl.classList.toggle("is-hidden-el", !state.toDropdownOpen);
    chipToEl.setAttribute("aria-expanded", state.toDropdownOpen ? "true" : "false");
    chipToEl.classList.toggle("is-open", state.toDropdownOpen);
  }

  function isAllRecipientsSelected() {
    var all = defaultRecipients();
    if (!all.length) return false;
    return all.every(function (m) {
      return state.selectedRecipients.indexOf(m.id) !== -1;
    });
  }

  function formatRecipientsSummary(recipientIds) {
    var ids = Array.isArray(recipientIds) ? recipientIds : [];
    if (!ids.length) return T("chat.recipients_none");
    var all = defaultRecipients();
    // "Everyone" is exactly the default ones: one who muted the group, chosen too, is named.
    var allSelected = all.length > 0 && ids.length === all.length &&
      all.every(function (m) { return ids.indexOf(m.id) !== -1; });
    if (allSelected) return T("chat.recipients_all");
    if (ids.length === 1) return shortDisplayName(ids[0]);
    if (ids.length === 2) return [shortDisplayName(ids[0]), shortDisplayName(ids[1])].join(DotBridgeI18n.listSep());
    return T("chat.recipients_more", { name: shortDisplayName(ids[0]), more: ids.length - 1 });
  }

  function invalidateComposerDraft() {
    if (state.previewRequest && state.previewRequest.kind === "message") state.previewRequest = null;
    if (state.pendingDraft && state.pendingDraft.kind === "message") {
      hideSendConfirm(false);
    }
  }

  // Until the first group data the "To" chip shows the page's default, everyone.
  var recipientsDrawn = false;
  var toEmptyEl = null;

  // The "To" chip: who is chosen, with every name in the tooltip. It is as wide as the longest it can say in this
  // group (two names side by side; from three on only one is written), so the types next to it stay where they are
  // while names are ticked.
  function renderToChip() {
    function chip(who) { return T("chat.to_chip", { who: who }); }
    function width(name) { return name.replace(/[^\x00-\xff]/g, "xx").length; }
    var chosen = recipientsDrawn ? state.selectedRecipients : [];
    chipToLabelEl.textContent = chip(recipientsDrawn ? formatRecipientsSummary(chosen) : T("chat.recipients_all"));
    chipToEl.title = chosen.length ? chip(chosen.map(shortDisplayName).join(DotBridgeI18n.listSep())) : "";
    var names = state.otherMembers.map(function (m) { return shortDisplayName(m.id); })
      .sort(function (a, b) { return width(b) - width(a); }).slice(0, 4);
    var widest = [T("chat.recipients_none"), T("chat.recipients_all")];
    names.forEach(function (name, i) {
      if (state.otherMembers.length > 1) widest.push(name);
      if (state.otherMembers.length > 2) {
        names.slice(i + 1).forEach(function (other) { widest.push([name, other].join(DotBridgeI18n.listSep())); });
      }
      if (state.otherMembers.length > 3) {
        widest.push(T("chat.recipients_more", { name: name, more: state.otherMembers.length - 2 }));
      }
    });
    keepWidth(chipToLabelEl, widest.map(chip));
  }

  // The picker's words in the current language, without rebuilding its options (a focused one keeps focus).
  function relabelRecipientPicker() {
    renderToChip();
    if (toEmptyEl) toEmptyEl.textContent = T("chat.to_empty");
  }

  function renderRecipientPicker() {
    recipientsDrawn = true;
    toEmptyEl = null;
    var count = state.selectedRecipients.length;
    renderToChip();
    chipToEl.classList.toggle("is-on", count > 0);

    var allOn = isAllRecipientsSelected();
    toSelectAllEl.setAttribute("aria-selected", allOn ? "true" : "false");
    toAllCheckEl.classList.toggle("is-checked", allOn);
    toAllCheckEl.textContent = allOn ? "✓" : "";

    if (!state.otherMembers.length) {
      var empty = document.createElement("div");
      empty.className = "to-empty";
      empty.textContent = T("chat.to_empty");
      setChildren(toOptionListEl, [empty]);
      toEmptyEl = empty;
      return;
    }

    // The same person's option stays, with its focus, and only its mark changes.
    patchChildren(toOptionListEl, state.otherMembers.map(function (member) {
      var checked = state.selectedRecipients.indexOf(member.id) !== -1;
      var optBtn = document.createElement("button");
      optBtn.className = "to-option" + (checked ? " is-selected" : "");
      optBtn.type = "button";
      optBtn.setAttribute("role", "option");
      optBtn.setAttribute("aria-selected", checked ? "true" : "false");
      optBtn.setAttribute("data-recipient-id", member.id);

      var checkBox = document.createElement("span");
      checkBox.className = "to-check" + (checked ? " is-checked" : "");
      checkBox.setAttribute("aria-hidden", "true");
      checkBox.textContent = checked ? "✓" : "";

      var nameSpan = document.createElement("span");
      nameSpan.className = "to-option-name";
      nameSpan.textContent = member.displayName;

      optBtn.appendChild(checkBox);
      optBtn.appendChild(nameSpan);
      if (member.muted) {   // listed, not chosen by default, can be chosen
        var mutedTag = document.createElement("span");
        mutedTag.className = "to-option-tag";
        mutedTag.textContent = T("common.muted_tag");
        optBtn.appendChild(mutedTag);
      }

      optBtn.addEventListener("click", function (ev) {
        ev.stopPropagation();
        var idx = state.selectedRecipients.indexOf(member.id);
        if (idx === -1) {
          state.selectedRecipients.push(member.id);
        } else {
          state.selectedRecipients.splice(idx, 1);
        }
        invalidateComposerDraft();
        renderRecipientPicker();
      });

      return part(optBtn, "member:" + member.id);
    }));
  }

  // Who a reply goes to by default: the backend works it out once for each letter (parser.reply_defaults, the same
  // rule as the review window and the command line): reply_default, the sender (a muted one too) unless they are not
  // in the group; reply_all_default, that and the letter's other recipients but me and those not in the group or
  // muted. Nobody else instead. A letter of mine on its way (the outbox's, before a scan has it) has both too
  // (outbox.overlay); one without them (a malformed letter): nobody, chosen by hand.
  function replyDefaults(msg) {
    if (Array.isArray(msg.reply_default) && Array.isArray(msg.reply_all_default)) {
      return { one: msg.reply_default.slice(), all: msg.reply_all_default.slice() };
    }
    return { one: [], all: [] };
  }

  function resolveReplyRecipients(msg) {
    return replyDefaults(msg || {}).all;
  }

  // The plain reply; when the sender is not in the group there is none, only to all.
  function resolveDefaultReplySender(msg) {
    var defaults = replyDefaults(msg || {});
    return defaults.one.length ? defaults.one : defaults.all;
  }

  function selectTypeIdx(idx, shouldFocus) {
    if (state.replyTarget) return;
    if (typeof idx !== "number" || idx < 0 || idx >= MSG_TYPES.length) return;
    if (state.typeIdx !== idx) {
      state.typeIdx = idx;
      renderTypeChips();
      invalidateComposerDraft();
    }
    if (shouldFocus && typeChipEls[idx]) {
      typeChipEls[idx].focus();
    }
  }

  function ensureTypeChips() {
    if (!chipTypeGroupEl || typeChipEls.length === MSG_TYPES.length) return;
    clearChildren(chipTypeGroupEl);
    typeChipEls = [];
    MSG_TYPES.forEach(function (label, idx) {
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "mini-chip type-chip";
      btn.setAttribute("role", "radio");
      btn.setAttribute("aria-checked", "false");
      btn.setAttribute("data-type-idx", String(idx));
      btn.tabIndex = -1;
      btn.textContent = DotBridgeI18n.wire("letter_type", label);
      btn.addEventListener("click", function () {
        selectTypeIdx(idx, false);
      });
      btn.addEventListener("keydown", function (ev) {
        if (state.replyTarget) return;
        if (ev.key === "ArrowRight") {
          ev.preventDefault();
          selectTypeIdx((idx + 1) % MSG_TYPES.length, true);
        } else if (ev.key === "ArrowLeft") {
          ev.preventDefault();
          selectTypeIdx((idx - 1 + MSG_TYPES.length) % MSG_TYPES.length, true);
        }
      });
      chipTypeGroupEl.appendChild(btn);
      typeChipEls.push(btn);
    });
  }

  function renderTypeChips() {
    ensureTypeChips();
    var locked = Boolean(state.replyTarget);
    if (chipTypeGroupEl) {
      chipTypeGroupEl.classList.toggle("is-hidden-el", locked);
    }
    if (chipTypeLockedEl) {
      chipTypeLockedEl.classList.toggle("is-hidden-el", !locked);
    }
    var activeIdx = state.typeIdx;
    if (typeof activeIdx !== "number" || activeIdx < 0 || activeIdx >= MSG_TYPES.length) {
      activeIdx = 0;
      state.typeIdx = 0;
    }
    typeChipEls.forEach(function (btn, idx) {
      var selected = idx === activeIdx;
      var label = DotBridgeI18n.wire("letter_type", MSG_TYPES[idx]);
      if (btn.textContent !== label) btn.textContent = label;
      btn.classList.toggle("is-on", selected);
      btn.setAttribute("aria-checked", selected ? "true" : "false");
      btn.tabIndex = selected ? 0 : -1;
    });
  }

  function renderReplyBar() {
    if (!replyBarEl || !replyBarTextEl) return;
    if (state.replyTarget) {
      // “回复 reedfox：标题”：写出回的是谁（只是文字，收件人仍看“发给”）。
      var replyTo = state.replyTarget.sender;
      var replyTitle = state.replyTarget.title || state.replyTarget.filename || "";
      var label = !replyTo ? T("chat.reply_bar_nobody", { title: replyTitle })
        : replyTo === state.me ? T("chat.reply_bar_me", { title: replyTitle })
          : T("chat.reply_bar", { name: shortDisplayName(replyTo), title: replyTitle });
      replyBarTextEl.textContent = label;
      replyBarTextEl.title = label;
      replyBarEl.classList.remove("is-hidden-el");
    } else {
      replyBarEl.classList.add("is-hidden-el");
      replyBarTextEl.textContent = "";
      replyBarTextEl.title = "";
    }
    renderComposerChrome();
    renderTypeChips();
    scheduleJumpLatestUpdate();
  }

  // The composer's placeholder and send button in the current language. A device chat writes its own while it is
  // open; devices.js gets this as host.renderComposerChrome to put the group chat's back when it leaves.
  function renderComposerChrome() {
    if (devicesChat && devicesChat.isActive()) return;
    composerInputEl.placeholder = T(state.replyTarget ? "chat.reply_placeholder" : "chat.composer_placeholder");
    var sending = sendingGroups.has(state.groupId);
    composerSendEl.disabled = sending || notConnected;
    composerInputEl.disabled = notConnected;
    composerSendEl.textContent = T("chat.send_btn");
  }

  // The groups with a confirmed message on its way: until the backend answers, their Send waits, so the same
  // text cannot be confirmed a second time.
  var sendingGroups = new Set();
  var notConnected = false;

  function activateReplyForMessage(msg) {
    if (!msg || !msg.filename) return;
    if (!state.replyTarget) {
      state.savedRecipientsBeforeReply = state.selectedRecipients.slice();
    }
    state.replyTarget = {
      filename: msg.filename,
      title: msg.title || msg.filename,
      sender: msg.sender || msg.from || ""
    };
    state.selectedRecipients = resolveDefaultReplySender(msg);
    invalidateComposerDraft();
    renderReplyBar();
    renderRecipientPicker();
  }

  function clearReplyTarget(restoreRecipients) {
    if (!state.replyTarget) return;
    state.replyTarget = null;
    if (restoreRecipients) {
      var validIds = state.otherMembers.map(function (m) { return m.id; });
      if (Array.isArray(state.savedRecipientsBeforeReply) && state.savedRecipientsBeforeReply.length) {
        var restored = state.savedRecipientsBeforeReply.filter(function (id) {
          return validIds.indexOf(id) !== -1;
        });
        state.selectedRecipients = restored.length ? restored : defaultRecipients().map(function (m) { return m.id; });
      } else {
        state.selectedRecipients = defaultRecipients().map(function (m) { return m.id; });
      }
    }
    state.savedRecipientsBeforeReply = null;
    invalidateComposerDraft();
    renderReplyBar();
    renderRecipientPicker();
  }

  function findMessageByFilename(filename) {
    if (!filename || !state.data || !Array.isArray(state.data.messages)) return null;
    var msgs = state.data.messages;
    for (var i = 0; i < msgs.length; i += 1) {
      if (msgs[i] && msgs[i].filename === filename) {
        return msgs[i];
      }
    }
    return null;
  }

  function handoffKey(msg) {
    return (msg.group || state.groupId || "") + "/" + msg.filename;
  }

  // Hands this letter off (handoff_dialog.js): straight to the default the button names, or the way just chosen for it
  // (a running session, a new one), or in the dialog (always with choose), where without a default the last target it
  // reached is preselected again.
  function handOff(msg, choose, way) {
    var ref = { group: msg.group || state.groupId, filename: msg.filename, blob: msg.blob || null };
    window.DotBridgeHandoff.open({
      key: handoffKey(msg),
      refs: [ref],
      choose: choose,
      way: way,
      lastTarget: window.DotBridgeHandoff.lastTarget(msg.handoffs),
      onDone: function (res) {
        refreshLocal();
        showToast(window.DotBridgeHandoff.outcomeText(res), 4000);
      },
      onSettled: refreshLocal
    }).then(function (res) {
      if (res && res.ok === false) showToast(res.error || T("chat.handoff_failed"));
    });
  }

  // Unread, or unread here only (read on the remote: marking it as read again pushes nothing). A receipt that failed
  // stands in the way (retried or discarded first), unless it was an earlier version's (receipt_replaceable).
  function canMarkMessageRead(msg) {
    return Boolean(msg && (!msg.delivery_failed || msg.receipt_replaceable)
      && ((msg.folder === "inbox" && msg.unread) || (msg.local_unread && msg.pending)));
  }

  function isMessageNew(msg) {
    return Boolean(msg && msg.folder === "inbox" && msg.unread && !msg.seen);
  }

  function removeNewBadgeForMessage(filename) {
    if (!filename || !chatFeedEl) return;
    var badges = chatFeedEl.querySelectorAll(".pill-new[data-new-for]");
    badges.forEach(function (el) {
      if (el.getAttribute("data-new-for") === filename && el.parentNode) {
        el.parentNode.removeChild(el);
      }
    });
  }

  // opened: the letter was opened just now. Marked as new while it is open, it stays new through the refreshes that
  // follow (state.keptUnseen), until it is opened again.
  function markMessageSeen(msg, opened) {
    if (!isMessageNew(msg) || !msg.filename) return;
    var group = msg.group || state.groupId;
    var seenKey = JSON.stringify([group, msg.filename, msg.blob]);
    if (state.keptUnseen[seenKey] && !opened) return;
    delete state.keptUnseen[seenKey];
    msg.seen = true;
    removeNewBadgeForMessage(msg.filename);
    if (state.seenCalled[seenKey]) return;
    var ticket = {};
    state.seenCalled[seenKey] = ticket;
    function restore() {
      if (state.seenCalled[seenKey] !== ticket) return;
      delete state.seenCalled[seenKey];
      var current = state.groupId === group && findMessageByFilename(msg.filename);
      if (current && current.blob === msg.blob) {
        current.seen = false;
        state.lastDataSig = computeChatSignature(state.data, state.reviewState);
        renderFeed({ preserveAnim: true });
        showToast(T("chat.seen_not_saved"));
      }
    }
    window.DotBridgeData.markSeen(group, msg.filename, msg.blob).then(function (res) {
      if (!res || !res.ok) return restore();
      if (state.seenCalled[seenKey] === ticket) state.seenCalled[seenKey] = "confirmed";
    }, restore);
  }

  function restoreOutboxDraft(msg) {
    var visit = state.groupVisit;
    window.DotBridgeData.outboxDraft(msg.outbox_id).then(function (res) {
      if (visit !== state.groupVisit) {
        if (res.ok) {
          returnedDrafts.set(res.group, Object.assign({}, res, { replaceId: msg.outbox_id }));
          if (res.group === state.groupId) applyReturnedDraft();
        }
        return;
      }
      if (!res.ok) return showToast(res.error || T("chat.draft_read_failed"));
      if (composerInputEl.value && composerInputEl.value !== res.body) {
        showToast(T("chat.draft_input_busy"));
        return;
      }
      fillComposer(res, msg.outbox_id);
    });
  }

  // A letter's draft in the composer again: one that failed (editing replaces it: outboxId), or one taken back
  // before it went out (sent again, it is a new letter: id null; its subject is kept all the same).
  function fillComposer(res, outboxId) {
    clearReplyTarget(false);
    if (res.reply_to) activateReplyForMessage(findMessageByFilename(res.reply_to));
    state.typeIdx = Math.max(0, MSG_TYPES.indexOf(res.letter_type));
    setMention(res.mention);
    state.loadedGroupId = state.groupId;
    state.selectedRecipients = res.to.slice();
    state.editingOutbox = { id: outboxId || null, group: state.groupId, subject: res.subject };
    composerInputEl.value = res.body;
    renderReplyBar();
    renderTypeChips();
    renderRecipientPicker();
    composerInputEl.focus();
  }

  // Seconds left to take back a letter that has not gone out yet (undo_until from the backend).
  function undoLeft(m) {
    return m && typeof m.undo_until === "number" ? Math.ceil(m.undo_until - Date.now() / 1000) : 0;
  }

  // The countdown of a letter that has not gone out yet, in its title row; pressed, it is taken back.
  function undoButton(m) {
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "pill-action";
    btn.setAttribute("data-undo-until", String(m.undo_until));
    keepWidth(btn, [T("chat.send_undo", { n: 10 })]);
    btn.textContent = T("chat.send_undo", { n: undoLeft(m) });
    btn.addEventListener("click", function (ev) {
      ev.stopPropagation();
      takeBack(m, btn);
    });
    return btn;
  }

  // The countdowns on the cards count down in place; once one has ended the feed is fetched again (sending now).
  var undoTicker = null;
  function tickUndo() {
    var ended = false;
    var shown = chatFeedEl.querySelectorAll("[data-undo-until]");
    shown.forEach(function (btn) {
      var left = Math.ceil(Number(btn.getAttribute("data-undo-until")) - Date.now() / 1000);
      if (left <= 0) ended = true;
      else btn.textContent = T("chat.send_undo", { n: left });
    });
    if (ended || !shown.length) {
      clearInterval(undoTicker);
      undoTicker = null;
    }
    if (ended) refreshLocal();
  }

  function startUndoTicker() {
    if (undoTicker === null && chatFeedEl.querySelector("[data-undo-until]")) undoTicker = setInterval(tickUndo, 250);
  }

  // Take back what has not gone out (client_cancel_outbox): the letter waits again, or the letter's draft comes
  // back to the composer, which must be free for it before anything is taken back.
  function takeBack(m, btn) {
    var visit = state.groupVisit;
    var isLetter = !m.read_pending && Boolean(m.send_pending || m.delivery_failed === "compose");
    var before = composerInputEl.value;
    if (isLetter && before.trim() && before.trim() !== (m.local_body || "").trim()) {
      showToast(T("chat.draft_back_busy"));
      return;
    }
    if (btn) btn.disabled = true;
    Promise.resolve(window.DotBridgeData.cancelOutbox([m.outbox_id])).then(function (res) {
      var row = res && Array.isArray(res.results) ? res.results[0] : null;
      if (!res || res.ok === false || !row) {
        if (btn) btn.disabled = false;
        showToast((res && res.error) || T(m.delivery_failed ? "chat.discard_failed" : "chat.undo_failed"));
        return;
      }
      if (row.outcome === "already_delivered") showToast(T("chat.undo_too_late"));
      else if (row.outcome === "gone") showToast(T("chat.undo_gone"));
      var notice = row.outcome === "maybe_delivered" ? T("chat.undo_maybe") : "";
      if (row.draft) {
        if (visit === state.groupVisit && (!composerInputEl.value || composerInputEl.value === before)) {
          fillComposer(row.draft, null);
        } else {
          returnedDrafts.set(row.draft.group, row.draft);
          if (visit === state.groupVisit) notice = [notice, T("chat.draft_waiting")].filter(Boolean).join(" ");
        }
      }
      if (notice) showToast(notice, 4000);
      refreshLocal();
    }).catch(function () {
      if (btn) btn.disabled = false;
      showToast(T("chat.undo_failed"));
    });
  }

  // A pill that does it only when pressed again within a few seconds (it says so meanwhile): discarding.
  function twoStep(btn, labelKey, confirmKey, action) {
    keepWidth(btn, [T(labelKey), T(confirmKey)]);
    var armed = null;
    btn.addEventListener("click", function (ev) {
      ev.stopPropagation();
      if (!armed) {
        btn.textContent = T(confirmKey);
        armed = setTimeout(function () { armed = null; btn.textContent = T(labelKey); }, 4000);
        return;
      }
      clearTimeout(armed);
      armed = null;
      btn.textContent = T(labelKey);
      action(btn);
    });
  }

  // The status line of an open letter's record (design §4.9): what was done with it here and when, its receipt or
  // letter not out yet and why, or, before it is marked as read, that being the last to read it archives it.
  var HANDLED_KEYS = { ignored: "chat.record_ignored", marked_read: "chat.record_marked_read",
    read_elsewhere: "chat.record_read_elsewhere", replied: "chat.record_replied" };
  function recordStatusText(msg) {
    function when(text, at) {
      var time = window.DotBridgeHandoff.timeText(at);
      return time ? text + " · " + time : text;
    }
    if (msg.delivery_failed) return T("chat.record_failed", { error: msg.last_error || "" });
    if ((msg.read_pending || msg.send_pending) && msg.attempts > 0) {
      // Retried now (next_attempt 0), or due already: no time to say.
      var next = msg.next_attempt > Date.now() / 1000 ? window.DotBridgeHandoff.timeText(msg.next_attempt) : "";
      return T(next ? "chat.sync_stuck" : "chat.sync_stuck_now", { error: msg.last_error || "", n: msg.attempts,
        time: next });
    }
    if (msg.local_unread) return when(T("chat.record_local_unread"), msg.local_unread.at);
    if (msg.pending && msg.archives) return T("chat.archives_hint");
    if (!msg.pending && msg.handled && HANDLED_KEYS[msg.handled.status]) {
      return when(T(HANDLED_KEYS[msg.handled.status]), msg.handled.at);
    }
    return "";
  }

  // A small action of an open letter's record: what was done with it here can be undone from the card. onFail: it
  // did not happen (said, and the card fetched again).
  function letterAction(call, failedKey, onFail) {
    var visit = state.groupVisit;
    function failed(text) {
      if (onFail) onFail();
      showToast(text || T(failedKey));
    }
    Promise.resolve(call).then(function (res) {
      if (res && res.ok === false) failed(res.error);
      if (visit === state.groupVisit) refreshLocal();
    }).catch(function () {
      failed();
      if (visit === state.groupVisit) refreshLocal();
    });
  }

  // A link in the record's status line; pressed, it goes grey until the card is drawn again.
  function recordLink(labelKey, action) {
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "link-btn msg-record-link";
    btn.textContent = T(labelKey);
    btn.addEventListener("click", function (ev) {
      ev.stopPropagation();
      btn.disabled = true;
      action(btn);
    });
    return btn;
  }

  // The button is in the title row, or among the actions of an open letter; a redraw may have made a new one.
  function showReadBusy(filename, busy) {
    chatFeedEl.querySelectorAll("[data-read-for]").forEach(function (btn) {
      if (btn.getAttribute("data-read-for") === filename) btn.disabled = busy;
    });
  }

  // Pressed, the button only goes grey: the backend answers at once that the receipt is queued, and the snapshot
  // that follows says on the card that it is read (an open letter keeps the button, grey). A letter unread here only is
  // read here again: nothing is queued, and the card is fetched again here.
  function handleMarkMessageRead(msg) {
    if (!canMarkMessageRead(msg) || !msg.filename) return;
    var group = msg.group || state.groupId;
    if (!group) return;
    var readKey = group + "/" + msg.filename;
    if (state.markReadBusy[readKey]) return;

    state.markReadBusy[readKey] = true;
    showReadBusy(msg.filename, true);

    var req = (msg.pending && msg.queue_key)
      ? window.DotBridgeData.markRead(msg.queue_key)
      : window.DotBridgeData.clientMarkRead(group, msg.filename, msg.blob);

    function failed(error) {
      delete state.markReadBusy[readKey];
      if (state.groupId === group) showReadBusy(msg.filename, false);
      showToast(error || T("chat.mark_read_failed"));
    }

    Promise.resolve(req).then(function (res) {
      if (res && res.ok === false) {
        failed(res.error);
        return;
      }
      state.markReadBusy[readKey] = "done";  // grey until the next snapshot
      if (!(res && res.queued)) refreshLocal();
    }).catch(function () { failed(""); });
  }

  function groupKeyPoints(msg) {
    if (!Array.isArray(msg.key_points) || !msg.key_points.length) {
      return [];
    }
    var buckets = { other: [] };
    KEY_POINT_GROUPS.forEach(function (def) { buckets[def.kind] = []; });
    msg.key_points.forEach(function (pt) {
      var kind = "other";
      var rawText = "";
      if (typeof pt === "string") {
        rawText = pt.trim();
      } else if (pt && typeof pt === "object" && typeof pt.text === "string") {
        rawText = pt.text.trim();
        if (KEY_POINT_GROUPS.some(function (def) { return def.kind === pt.kind; })) {
          kind = pt.kind;
        }
      }
      if (!rawText) return;
      rawText = rawText.replace(KEY_POINT_PREFIX_RE, "").trim();
      if (!rawText) return;
      var lines = rawText.split(/\r?\n/);
      lines.forEach(function (line) {
        var clean = line.trim().replace(KEY_POINT_PREFIX_RE, "").replace(KEY_POINT_BULLET_RE, "").trim();
        if (clean) {
          buckets[kind].push(clean);
        }
      });
    });
    var groups = [];
    KEY_POINT_GROUPS.forEach(function (def) {
      if (buckets[def.kind].length) {
        groups.push({ kind: def.kind, label: def.label, items: buckets[def.kind] });
      }
    });
    if (buckets.other.length) {
      groups.push({ kind: "other", label: "", items: buckets.other });
    }
    return groups;
  }

  function parseFocusValue(raw) {
    if (!raw) return { kind: null, value: null, raw: null };
    if (typeof raw === "string") {
      if (raw.indexOf("warning:") === 0) {
        return { kind: "warning", sha: raw.slice(8), raw: raw };
      }
      return { kind: "letter", filename: raw, raw: raw };
    }
    if (typeof raw === "object" && typeof raw.warning === "string" && raw.warning) {
      return { kind: "warning", sha: raw.warning, raw: "warning:" + raw.warning };
    }
    return { kind: null, value: null, raw: null };
  }

  function getActiveWarnings() {
    if (!state.data) return [];
    if (Array.isArray(state.data.warnings)) {
      return state.data.warnings;
    }
    if (state.reviewState && Array.isArray(state.reviewState.warnings)) {
      return state.reviewState.warnings
        .filter(function (w) { return w && w.group === state.groupId; })
        .map(function (w) {
          var files = Array.isArray(w.files) ? w.files : [];
          var hasPending = files.some(function (f) { return f && f.explain_status === "pending"; });
          var defaultTitle = w.first_run
            ? T("chat.warning_first_run_title")
            : TN("chat.warning_files_title", files.length);
          return {
            kind: "warning",
            group: w.group,
            sha: w.sha || "",
            base: w.base || null,
            first_run: Boolean(w.first_run), review_url: w.review_url, baseline_notice: w.baseline_notice,
            title: w.title || defaultTitle,
            files: files,
            explain_status: w.explain_status || (hasPending ? "pending" : "none"),
            detail: w.detail || ""
          };
        });
    }
    return [];
  }

  // Git's file status is a wire value: sorted and counted by its code, shown through wire("file_status").
  var FILE_STATUS_CODES = { a: "a", added: "a", d: "d", deleted: "d", m: "m", modified: "m", r: "r", renamed: "r" };
  var FILE_STATUS_CLASSES = { a: "is-add", d: "is-del", m: "is-mod", r: "is-mod" };

  function formatFileStatus(status) {
    if (!status || typeof status !== "string") return null;
    var raw = status.trim();
    if (!raw) return null;
    var code = Object.prototype.hasOwnProperty.call(FILE_STATUS_CODES, raw.toLowerCase())
      ? FILE_STATUS_CODES[raw.toLowerCase()] : raw;
    return { code: code, label: DotBridgeI18n.wire("file_status", raw), cls: FILE_STATUS_CLASSES[code] || "is-mod" };
  }

  function loadWarningChange(group, sha, path) {
    var cacheKey = group + "/" + sha + "/" + path;
    if (state.warningChangeLoading[cacheKey]) return;
    var cached = state.warningChangeCache[cacheKey];
    if (cached && cached.ok !== false && cached.explain_status !== "pending") {
      renderFeed({ preserveAnim: true });
      return;
    }
    state.warningChangeLoading[cacheKey] = true;
    renderFeed({ preserveAnim: true });

    var asked = DotBridgeI18n.changeCount();
    window.DotBridgeData.getChange(group, sha, path).then(function (res) {
      delete state.warningChangeLoading[cacheKey];
      if (DotBridgeI18n.changeCount() !== asked) {
        // The backend wrote its notes in the language of the request: ask again if the file is still open.
        if (state.warningFileOpen[sha + "/" + path]) loadWarningChange(group, sha, path);
        return;
      }
      // No answer: the note is written when drawn, in the language of that moment.
      state.warningChangeCache[cacheKey] = res || { ok: false, read_failed: true };
      renderFeed({ preserveAnim: true });
    });
  }

  // A language change: the cached answers hold the backend's notes (diff_note, error) in the old language.
  // Forget them and ask again for the files that are open.
  function reloadOpenWarningChanges() {
    state.warningChangeCache = {};
    getActiveWarnings().forEach(function (w) {
      var wSha = w.sha || "";
      (Array.isArray(w.files) ? w.files : []).forEach(function (f) {
        if (f && f.path && state.warningFileOpen[wSha + "/" + f.path]) {
          loadWarningChange(w.group || state.groupId, wSha, f.path);
        }
      });
    });
  }

  function buildFileChangeDetail(changeData, isLoading) {
    var wrap = document.createElement("div");
    wrap.className = "warning-file-detail";

    if (isLoading) {
      var loading = document.createElement("div");
      loading.className = "warning-diff-loading";
      loading.textContent = T("chat.change_loading");
      wrap.appendChild(loading);
      return wrap;
    }

    if (!changeData) {
      var empty = document.createElement("div");
      empty.className = "warning-diff-loading";
      empty.textContent = T("chat.change_none");
      wrap.appendChild(empty);
      return wrap;
    }

    var explainStatus = changeData.explain_status || "none";
    var detailText = typeof changeData.detail === "string" ? changeData.detail.trim() : "";
    if (explainStatus === "pending" || explainStatus === "error" || detailText) {
      var aiBox = document.createElement("div");
      aiBox.className = "warning-file-ai";

      var aiTag = document.createElement("span");
      aiTag.className = "warning-file-ai-tag";
      aiTag.textContent = T("chat.ai_summary_tag");
      aiBox.appendChild(aiTag);

      var aiBody = document.createElement("span");
      aiBody.className = "warning-file-ai-text";
      if (explainStatus === "pending") {
        aiBody.classList.add("is-pending");
        aiBody.textContent = detailText || T("chat.analyzing");
      } else if (explainStatus === "error") {
        aiBody.classList.add("is-error");
        aiBody.textContent = detailText || T("chat.file_explain_failed");
      } else {
        aiBody.textContent = detailText;
      }
      aiBox.appendChild(aiBody);
      wrap.appendChild(aiBox);
    }

    var diffNote = typeof changeData.diff_note === "string" ? changeData.diff_note.trim() : "";
    if (!diffNote && changeData.ok === false && changeData.error) {
      diffNote = String(changeData.error);
    }
    if (!diffNote && changeData.read_failed) {
      diffNote = T("chat.change_read_failed");
    }
    if (diffNote) {
      var noteEl = document.createElement("div");
      noteEl.className = "warning-diff-note";
      noteEl.textContent = diffNote;
      wrap.appendChild(noteEl);
    }

    if (Array.isArray(changeData.diff) && changeData.diff.length) {
      var diffBox = document.createElement("div");
      diffBox.className = "warning-diff";
      diffBox.setAttribute("role", "region");
      diffBox.setAttribute("aria-label", T("chat.diff_region_aria"));

      changeData.diff.forEach(function (row) {
        if (!row || typeof row !== "object") return;
        var rawKind = typeof row.kind === "string" ? row.kind : "ctx";
        var normKind = "ctx";
        if (rawKind === "add" || rawKind === "del" || rawKind === "hunk" || rawKind === "ctx") {
          normKind = rawKind;
        }
        var lineEl = document.createElement("div");
        lineEl.className = "diff-line diff-line--" + normKind;

        var signEl = document.createElement("span");
        signEl.className = "diff-sign";
        signEl.setAttribute("aria-hidden", "true");
        if (normKind === "add") {
          signEl.textContent = "+";
        } else if (normKind === "del") {
          signEl.textContent = "-";
        } else {
          signEl.textContent = "";
        }

        var textEl = document.createElement("span");
        textEl.className = "diff-text";
        textEl.textContent = typeof row.text === "string" ? row.text : "";

        lineEl.appendChild(signEl);
        lineEl.appendChild(textEl);
        diffBox.appendChild(lineEl);
      });
      wrap.appendChild(diffBox);
    } else if (!diffNote && explainStatus !== "pending") {
      var noDiff = document.createElement("div");
      noDiff.className = "warning-diff-loading";
      noDiff.textContent = T("chat.diff_empty");
      wrap.appendChild(noDiff);
    }

    return wrap;
  }

  var WARNING_GROUP_THRESHOLD = 8;
  var WARNING_ROOT_GROUP_KEY = "";
  var WARNING_ROOT_GROUP_LABEL = "chat.root_folder";
  var WARNING_STATUS_ORDER = ["a", "m", "d", "r"];

  function splitWarningPathDirs(rawPath) {
    var norm = String(rawPath || "").replace(/\\/g, "/").replace(/^\.\/+/, "").replace(/^\/+/, "");
    var parts = norm.split("/").filter(Boolean);
    if (parts.length <= 1) return [];
    return parts.slice(0, -1);
  }

  function groupWarningFiles(validFiles) {
    var total = validFiles.length;
    var firstSegCounts = {};
    var parsed = validFiles.map(function (f) {
      var dirs = splitWarningPathDirs(f.label || f.path);
      var first = dirs.length ? dirs[0] : WARNING_ROOT_GROUP_KEY;
      firstSegCounts[first] = (firstSegCounts[first] || 0) + 1;
      return { file: f, dirs: dirs, first: first };
    });

    var expandFirst = {};
    Object.keys(firstSegCounts).forEach(function (seg) {
      if (seg === WARNING_ROOT_GROUP_KEY) return;
      if (firstSegCounts[seg] * 2 > total) {
        expandFirst[seg] = true;
      }
    });

    var bucketMap = {};
    var groups = [];
    parsed.forEach(function (entry) {
      var key = WARNING_ROOT_GROUP_KEY;
      var label = T(WARNING_ROOT_GROUP_LABEL);
      var isRoot = true;
      if (entry.dirs.length) {
        isRoot = false;
        if (expandFirst[entry.first] && entry.dirs.length >= 2) {
          key = entry.dirs[0] + "/" + entry.dirs[1];
        } else {
          key = entry.dirs[0];
        }
        label = key;
      }
      if (!Object.prototype.hasOwnProperty.call(bucketMap, key)) {
        var grp = {
          key: key,
          label: label,
          isRoot: isRoot,
          files: [],
          statusCounts: {},
          extraStatuses: [],
          pendingCount: 0
        };
        bucketMap[key] = grp;
        groups.push(grp);
      }
      var bucket = bucketMap[key];
      bucket.files.push(entry.file);
      if (entry.file.explain_status === "pending") {
        bucket.pendingCount += 1;
      }
      var stMeta = formatFileStatus(entry.file.status);
      if (stMeta && stMeta.code) {
        if (!Object.prototype.hasOwnProperty.call(bucket.statusCounts, stMeta.code)) {
          bucket.statusCounts[stMeta.code] = {
            label: stMeta.label,
            cls: stMeta.cls,
            count: 0
          };
          if (WARNING_STATUS_ORDER.indexOf(stMeta.code) === -1) {
            bucket.extraStatuses.push(stMeta.code);
          }
        }
        bucket.statusCounts[stMeta.code].count += 1;
      }
    });

    groups.forEach(function (grp) {
      var tallies = [];
      WARNING_STATUS_ORDER.concat(grp.extraStatuses).forEach(function (code) {
        if (grp.statusCounts[code] && grp.statusCounts[code].count > 0) {
          tallies.push(grp.statusCounts[code]);
        }
      });
      grp.tallies = tallies;
    });

    groups.sort(function (a, b) {
      if (a.isRoot && !b.isRoot) return -1;
      if (!a.isRoot && b.isRoot) return 1;
      if (a.key < b.key) return -1;
      if (a.key > b.key) return 1;
      return 0;
    });

    return groups;
  }

  function focusWarnControl(focusKey) {
    if (!focusKey || !chatFeedEl) return;
    var targets = chatFeedEl.querySelectorAll("[data-warn-focus]");
    for (var i = 0; i < targets.length; i += 1) {
      if (targets[i].getAttribute("data-warn-focus") === focusKey && !targets[i].disabled) {
        try {
          targets[i].focus({ preventScroll: true });
        } catch (_err) {
          targets[i].focus();
        }
        break;
      }
    }
  }

  function buildWarningFileItem(f, wGroup, wSha, showCommitters) {
    var openKey = wSha + "/" + f.path;
    var cacheKey = wGroup + "/" + wSha + "/" + f.path;
    var isOpen = Boolean(state.warningFileOpen[openKey]);

    var itemEl = document.createElement("div");
    itemEl.className = "warning-file-item" + (isOpen ? " is-open" : "") + (f.name_note ? " is-name" : "");
    part(itemEl, "file:" + openKey);

    var rowBtn = document.createElement("button");
    part(rowBtn, "row").className = "warning-file-row";
    rowBtn.type = "button";
    rowBtn.setAttribute("aria-expanded", isOpen ? "true" : "false");
    rowBtn.setAttribute("data-warn-focus", "file:" + openKey);

    var chev = document.createElement("span");
    chev.className = "warning-file-chevron";
    chev.setAttribute("aria-hidden", "true");
    chev.textContent = isOpen ? "▾" : "▸";
    rowBtn.appendChild(chev);

    var stMeta = formatFileStatus(f.status);
    if (stMeta) {
      var stEl = document.createElement("span");
      stEl.className = "warning-file-status " + stMeta.cls;
      stEl.textContent = stMeta.label;
      rowBtn.appendChild(stEl);
    }

    var pathEl = document.createElement("span");
    pathEl.className = "warning-file-path";
    pathEl.textContent = f.label || f.path;
    pathEl.title = f.label || f.path;
    rowBtn.appendChild(pathEl);

    if (f.explain_status === "pending") {
      var fPend = document.createElement("span");
      fPend.className = "warning-file-pending";
      fPend.textContent = T("chat.analyzing");
      rowBtn.appendChild(fPend);
    }

    rowBtn.addEventListener("click", function (ev) {
      ev.stopPropagation();
      var nextOpen = !state.warningFileOpen[openKey];
      state.warningFileOpen[openKey] = nextOpen;
      if (nextOpen) {
        if (state.expandedId !== null) {
          state.expandedId = null;
          clearReplyTarget(true);
        }
        state.focusId = null;
        if (wSha) {
          state.focusWarningSha = wSha;
          state.lastAppliedFocus = "warning:" + wSha;
          if (wGroup) {
            tellFocus(wGroup, "warning:" + wSha);
          }
        }
        loadWarningChange(wGroup, wSha, f.path);
      } else {
        if (!hasAnyOpenWarningFile(wSha) && state.focusWarningSha === wSha) {
          state.focusWarningSha = null;
          state.lastAppliedFocus = null;
          if (wGroup) {
            tellFocus(wGroup, null);
          }
        }
        renderFeed({ preserveAnim: true });
      }
    });
    itemEl.appendChild(rowBtn);

    // Why it warns when that is its name: the other name a computer may take it for (changes.name_note).
    if (f.name_note) {
      var nameEl = document.createElement("div");
      nameEl.className = "warning-file-summary";
      nameEl.textContent = f.name_note;
      itemEl.appendChild(nameEl);
    }

    var fileBy = showCommitters ? window.DotBridgeData.formatCommitters(f.committers, state.me) : null;
    if (fileBy) {
      var fileByEl = document.createElement("div");
      fileByEl.className = "warning-file-committers";
      fileByEl.textContent = fileBy.text;
      fileByEl.title = fileBy.title;
      itemEl.appendChild(fileByEl);
    }

    // A roster change that is one member's own mute or unmute: who, and whether that member committed it as far as
    // GitHub tells (changes.member_status_note, in the page's language).
    if (f.member_status_note) {
      var statusEl = document.createElement("div");
      statusEl.className = "warning-file-summary";
      statusEl.textContent = f.member_status_note;
      itemEl.appendChild(statusEl);
    }

    if (f.summary) {
      var sumEl = document.createElement("div");
      sumEl.className = "warning-file-summary";
      sumEl.textContent = f.summary;
      itemEl.appendChild(sumEl);
    }

    if (isOpen) {
      itemEl.appendChild(
        buildFileChangeDetail(
          state.warningChangeCache[cacheKey],
          Boolean(state.warningChangeLoading[cacheKey])
        )
      );
    }

    return itemEl;
  }

  function hasAnyOpenWarningFile(sha) {
    if (!sha) return false;
    var prefix = sha + "/";
    return Object.keys(state.warningFileOpen).some(function (k) {
      return k.indexOf(prefix) === 0 && Boolean(state.warningFileOpen[k]);
    });
  }

  function buildWarningCard(warning, preserveAnim) {
    var wGroup = warning.group || state.groupId;
    var wSha = warning.sha || "";
    var ackKey = wGroup + "/" + wSha;
    var files = Array.isArray(warning.files) ? warning.files : [];

    var card = document.createElement("section");
    card.className = "warning-card" + (preserveAnim ? " is-no-anim" : "");
    card.setAttribute("aria-label", T("chat.warning_card_aria"));
    if (state.focusWarningSha && wSha && state.focusWarningSha === wSha) {
      card.classList.add("is-focused");
    }

    var head = document.createElement("div");
    head.className = "warning-head";
    head.addEventListener("click", function (ev) {
      ev.stopPropagation();
      var isCurrentlyFocused = Boolean(wSha && state.focusWarningSha === wSha);
      if (isCurrentlyFocused) {
        state.focusWarningSha = null;
        state.lastAppliedFocus = null;
        renderFeed({ preserveAnim: true });
        if (wGroup) {
          tellFocus(wGroup, null);
        }
      } else {
        if (state.expandedId !== null) {
          state.expandedId = null;
          clearReplyTarget(true);
        }
        state.focusId = null;
        state.focusWarningSha = wSha || null;
        state.lastAppliedFocus = wSha ? ("warning:" + wSha) : null;
        renderFeed({ preserveAnim: true });
        if (wGroup && wSha) {
          tellFocus(wGroup, "warning:" + wSha);
        }
      }
    });

    var headLeft = document.createElement("div");
    headLeft.className = "warning-head-left";

    var badge = document.createElement("span");
    badge.className = "pill-warn";
    badge.textContent = T("chat.change_badge");
    headLeft.appendChild(badge);

    var title = document.createElement("div");
    title.className = "warning-title";
    title.textContent = warning.title ||
      T(warning.first_run ? "chat.warning_first_run_title" : "chat.warning_title_fallback");
    headLeft.appendChild(title);
    head.appendChild(headLeft);

    if (wSha) {
      var shaEl = document.createElement("span");
      shaEl.className = "warning-sha";
      shaEl.textContent = wSha.slice(0, 7);
      shaEl.title = wSha;
      head.appendChild(shaEl);
    }
    card.appendChild(head);

    // 谁提交的：Git 记录里的名字，没有验证（formatCommitters 只出纯文字）。
    var committedBy = window.DotBridgeData.formatCommitters(warning.committers, state.me);
    if (committedBy) {
      var byEl = document.createElement("div");
      byEl.className = "warning-committers";
      byEl.title = committedBy.title;
      byEl.appendChild(document.createTextNode(committedBy.text));
      var byNote = document.createElement("span");
      byNote.className = "warning-committers-note";
      byNote.textContent = T("chat.committers_note");
      byEl.appendChild(byNote);
      card.appendChild(byEl);
    }

    if (warning.first_run && warning.review_url) {
      var baseline = document.createElement("div");
      baseline.className = "warning-ai-text";
      baseline.textContent = warning.baseline_notice;
      var link = document.createElement("input");
      link.className = "remark-input";
      link.readOnly = true;
      link.value = warning.review_url;
      link.title = warning.review_url;
      link.addEventListener("click", function () { link.select(); });
      baseline.appendChild(link);
      card.appendChild(baseline);
    }

    var explainStatus = warning.explain_status || "none";
    var detailText = typeof warning.detail === "string" ? warning.detail.trim() : "";
    if (explainStatus === "pending" || explainStatus === "error" || detailText || warning.first_run) {
      var aiWrap = document.createElement("div");
      aiWrap.className = "warning-ai";

      var aiHead = document.createElement("div");
      aiHead.className = "warning-ai-head";

      var aiTitle = document.createElement("span");
      aiTitle.textContent = T("chat.ai_summary_title");
      aiHead.appendChild(aiTitle);

      if (explainStatus === "pending") {
        var pendingPill = document.createElement("span");
        pendingPill.className = "warning-status-pill is-pending";
        pendingPill.textContent = T("chat.analyzing");
        aiHead.appendChild(pendingPill);
      } else if (explainStatus === "error") {
        var errPill = document.createElement("span");
        errPill.className = "warning-status-pill is-error";
        errPill.textContent = T("chat.explain_error_pill");
        aiHead.appendChild(errPill);
      }
      aiWrap.appendChild(aiHead);

      var aiBody = document.createElement("div");
      aiBody.className = "warning-ai-text";
      if (explainStatus === "pending" && !detailText) {
        aiBody.textContent = T("chat.warning_analyzing");
      } else if (detailText) {
        aiBody.textContent = detailText;
      } else if (warning.first_run) {
        aiBody.textContent = T("chat.first_run_hint");
      } else if (explainStatus === "error") {
        aiBody.textContent = T("chat.warning_explain_failed");
      }
      if (aiBody.textContent) {
        aiWrap.appendChild(aiBody);
      }
      card.appendChild(aiWrap);
    }

    var validFiles = files.filter(function (f) { return Boolean(f && f.path); });
    // 不止一个文件、不止一人时，每个文件下面再写是谁改的；按文件夹分组时写在展开后的文件项里，
    // 收起时看上面整个改动的那一行。
    var perFileCommitters = validFiles.length > 1 && Array.isArray(warning.committers) && warning.committers.length > 1;
    if (validFiles.length) {
      var fileList = document.createElement("div");
      part(fileList, "files").className = "warning-files";

      if (validFiles.length <= WARNING_GROUP_THRESHOLD) {
        validFiles.forEach(function (f) {
          fileList.appendChild(buildWarningFileItem(f, wGroup, wSha, perFileCommitters));
        });
      } else {
        var groups = groupWarningFiles(validFiles);
        var allGroupsOpen = groups.every(function (g) {
          return Boolean(state.warningGroupOpen[wSha + "/" + g.key]);
        });
        var anyGroupOpen = groups.some(function (g) {
          return Boolean(state.warningGroupOpen[wSha + "/" + g.key]);
        });

        var bar = document.createElement("div");
        part(bar, "bar").className = "warning-files-bar";

        var summaryText = document.createElement("span");
        summaryText.className = "warning-files-summary";
        summaryText.textContent = TN("chat.files_summary", groups.length, { files: validFiles.length });
        bar.appendChild(summaryText);

        var controls = document.createElement("div");
        part(controls, "controls").className = "warning-files-controls";

        var expandAllBtn = document.createElement("button");
        part(expandAllBtn, "expand").className = "warning-files-ctrl-btn";
        expandAllBtn.type = "button";
        expandAllBtn.textContent = T("chat.expand_all");
        expandAllBtn.disabled = allGroupsOpen;
        expandAllBtn.setAttribute("data-warn-focus", "bulk:" + wSha + ":expand");
        expandAllBtn.addEventListener("click", function (ev) {
          ev.stopPropagation();
          var fromKeyboard = ev.detail === 0;
          groups.forEach(function (g) {
            state.warningGroupOpen[wSha + "/" + g.key] = true;
          });
          renderFeed({ preserveAnim: true });
          if (fromKeyboard) {
            focusWarnControl("bulk:" + wSha + ":collapse");
          }
        });
        controls.appendChild(expandAllBtn);

        var collapseAllBtn = document.createElement("button");
        part(collapseAllBtn, "collapse").className = "warning-files-ctrl-btn";
        collapseAllBtn.type = "button";
        collapseAllBtn.textContent = T("chat.collapse_all");
        collapseAllBtn.disabled = !anyGroupOpen;
        collapseAllBtn.setAttribute("data-warn-focus", "bulk:" + wSha + ":collapse");
        collapseAllBtn.addEventListener("click", function (ev) {
          ev.stopPropagation();
          var fromKeyboard = ev.detail === 0;
          groups.forEach(function (g) {
            delete state.warningGroupOpen[wSha + "/" + g.key];
          });
          renderFeed({ preserveAnim: true });
          if (fromKeyboard) {
            focusWarnControl("bulk:" + wSha + ":expand");
          }
        });
        controls.appendChild(collapseAllBtn);

        bar.appendChild(controls);
        card.appendChild(bar);

        groups.forEach(function (grp, idx) {
          var groupOpenKey = wSha + "/" + grp.key;
          var isGroupOpen = Boolean(state.warningGroupOpen[groupOpenKey]);
          var bodyId = "warn-grp-" + (wSha ? wSha.slice(0, 10) : "0") + "-" + idx;

          var grpEl = document.createElement("div");
          part(grpEl, "group:" + groupOpenKey).className = "warning-group" + (isGroupOpen ? " is-open" : "");

          var grpBtn = document.createElement("button");
          part(grpBtn, "head").className = "warning-group-head";
          grpBtn.type = "button";
          grpBtn.setAttribute("aria-expanded", isGroupOpen ? "true" : "false");
          if (isGroupOpen) {
            grpBtn.setAttribute("aria-controls", bodyId);
          }
          grpBtn.setAttribute("data-warn-focus", "group:" + groupOpenKey);

          var mainPart = document.createElement("span");
          mainPart.className = "warning-group-main";

          var chev = document.createElement("span");
          chev.className = "warning-file-chevron";
          chev.setAttribute("aria-hidden", "true");
          chev.textContent = isGroupOpen ? "▾" : "▸";
          mainPart.appendChild(chev);

          var folderPathEl = document.createElement("span");
          folderPathEl.className = "warning-group-path";
          folderPathEl.textContent = grp.label;
          folderPathEl.title = grp.label;
          mainPart.appendChild(folderPathEl);

          var countEl = document.createElement("span");
          countEl.className = "warning-group-count";
          countEl.textContent = TN("chat.group_file_count", grp.files.length);
          mainPart.appendChild(countEl);

          grpBtn.appendChild(mainPart);

          if (grp.tallies.length || grp.pendingCount > 0) {
            var metaPart = document.createElement("span");
            metaPart.className = "warning-group-meta";

            grp.tallies.forEach(function (tally) {
              var tallyEl = document.createElement("span");
              tallyEl.className = "warning-file-status warning-group-tally " + tally.cls;
              tallyEl.textContent = tally.label + " " + tally.count;
              metaPart.appendChild(tallyEl);
            });

            if (grp.pendingCount > 0) {
              var grpPend = document.createElement("span");
              grpPend.className = "warning-file-pending";
              grpPend.textContent = T("chat.analyzing");
              grpPend.title = TN("chat.group_pending_tip", grp.pendingCount);
              metaPart.appendChild(grpPend);
            }

            grpBtn.appendChild(metaPart);
          }

          grpBtn.addEventListener("click", function (ev) {
            ev.stopPropagation();
            if (state.warningGroupOpen[groupOpenKey]) {
              delete state.warningGroupOpen[groupOpenKey];
            } else {
              state.warningGroupOpen[groupOpenKey] = true;
            }
            renderFeed({ preserveAnim: true });
          });

          grpEl.appendChild(grpBtn);

          if (isGroupOpen) {
            var grpBody = document.createElement("div");
            part(grpBody, "body").className = "warning-group-body";
            grpBody.id = bodyId;
            grp.files.forEach(function (f) {
              grpBody.appendChild(buildWarningFileItem(f, wGroup, wSha, perFileCommitters));
            });
            grpEl.appendChild(grpBody);
          }

          fileList.appendChild(grpEl);
        });
      }

      card.appendChild(fileList);
    }

    var footer = document.createElement("div");
    part(footer, "actions").className = "warning-actions";

    var hint = document.createElement("span");
    hint.className = "warning-foot-hint";
    hint.textContent = T(files.length ? "chat.warning_hint_files" : "chat.warning_hint_ack");
    footer.appendChild(hint);

    var ackBtn = document.createElement("button");
    part(ackBtn, "ack").className = "warning-ack-btn";
    ackBtn.type = "button";
    var isBusy = Boolean(state.warningAckBusy[ackKey]);
    ackBtn.disabled = isBusy;
    ackBtn.textContent = T("chat.ack_btn");
    ackBtn.addEventListener("click", function (ev) {
      ev.stopPropagation();
      if (state.warningAckBusy[ackKey]) return;
      state.warningAckBusy[ackKey] = true;
      state.ackedKey = "warning:" + warning.group + "/" + warning.sha;  // the snapshot without it may come before the answer
      renderFeed({ preserveAnim: true });
      window.DotBridgeData.ack(wGroup, wSha, files.map(function (file) { return file.path; })).then(function (res) {
        delete state.warningAckBusy[ackKey];
        if (res && res.ok === false) {
          state.ackedKey = null;
          showToast(res.error || T("chat.ack_failed"));
          renderFeed({ preserveAnim: true });
          return;
        }
        if (state.focusWarningSha === wSha) {
          state.focusWarningSha = null;
          state.lastAppliedFocus = null;
        }
        Object.keys(state.warningFileOpen).forEach(function (k) {
          if (k.indexOf(wSha + "/") === 0) delete state.warningFileOpen[k];
        });
        Object.keys(state.warningGroupOpen).forEach(function (k) {
          if (k.indexOf(wSha + "/") === 0) delete state.warningGroupOpen[k];
        });
        Object.keys(state.warningChangeCache).forEach(function (k) {
          if (k.indexOf(wGroup + "/" + wSha + "/") === 0) delete state.warningChangeCache[k];
        });
        showToast(T("chat.ack_done"));
        refreshLocal();
      });
    });
    footer.appendChild(ackBtn);
    card.appendChild(footer);

    return card;
  }

  function getMatchingReviewLetter(msg) {
    if (!msg || !msg.queue_key || !state.reviewState || !state.reviewState.letter) {
      return null;
    }
    if (state.reviewState.letter.key === msg.queue_key) {
      return state.reviewState.letter;
    }
    return null;
  }

  function ensureReviewSelected(msg, focused) {
    if (!msg || !msg.pending || !msg.queue_key) return Promise.resolve(null);
    var existing = getMatchingReviewLetter(msg);
    if (existing) return Promise.resolve(existing);
    var select = focused ? Promise.resolve(focused) : window.DotBridgeData.select(msg.queue_key);
    return select.then(function (selRes) {
      if (selRes && selRes.ok === false) {
        return null;
      }
      return window.DotBridgeData.getState().then(function (st) {
        if (st && st.ok !== false) {
          state.reviewState = st;
          return getMatchingReviewLetter(msg);
        }
        return null;
      });
    });
  }

  function appendInlineNodes(parent, inlines) {
    if (!Array.isArray(inlines)) return;
    inlines.forEach(function (inl) {
      if (typeof inl === "string") {
        parent.appendChild(document.createTextNode(inl));
        return;
      }
      if (!inl) return;
      var text = typeof inl.text === "string" ? inl.text : "";
      if (inl.code) {
        var codeEl = document.createElement("code");
        codeEl.className = "body-inline-code";
        codeEl.textContent = text;
        parent.appendChild(codeEl);
      } else if (inl.bold) {
        var strongEl = document.createElement("strong");
        strongEl.textContent = text;
        parent.appendChild(strongEl);
      } else {
        parent.appendChild(document.createTextNode(text));
      }
    });
  }

  function renderSafeBlocks(container, blocks, truncated) {
    if (!Array.isArray(blocks) || !blocks.length) {
      var emptyP = document.createElement("p");
      emptyP.className = "body-p";
      emptyP.textContent = T("chat.body_empty");
      container.appendChild(emptyP);
      return;
    }

    blocks.forEach(function (block) {
      if (!block || typeof block !== "object") return;
      var bType = block.type;
      if (bType === "paragraph") {
        var p = document.createElement("p");
        p.className = "body-p";
        if (Array.isArray(block.inlines)) {
          appendInlineNodes(p, block.inlines);
        } else {
          p.textContent = block.text || "";
        }
        container.appendChild(p);
      } else if (bType === "heading") {
        var h = document.createElement("div");
        h.className = "body-h";
        if (Array.isArray(block.inlines)) {
          appendInlineNodes(h, block.inlines);
        } else {
          h.textContent = block.text || "";
        }
        container.appendChild(h);
      } else if (bType === "list") {
        var listEl = document.createElement(block.ordered ? "ol" : "ul");
        listEl.className = (block.ordered ? "body-ol" : "body-ul") + (block.level > 0 ? " body-level-" + Math.min(block.level, 3) : "");
        if (block.ordered && Number.isInteger(block.start)) listEl.setAttribute("start", String(block.start));
        (block.items || []).forEach(function (item) {
          var li = document.createElement("li");
          if (typeof item === "string") {
            li.textContent = item;
          } else if (Array.isArray(item)) {
            appendInlineNodes(li, item);
          } else if (item && Array.isArray(item.inlines)) {
            appendInlineNodes(li, item.inlines);
          } else if (item && typeof item.text === "string") {
            li.textContent = item.text;
          }
          listEl.appendChild(li);
        });
        container.appendChild(listEl);
      } else if (bType === "quote") {
        var bq = document.createElement("blockquote");
        bq.className = "body-quote";
        if (Array.isArray(block.blocks)) {
          renderSafeBlocks(bq, block.blocks, false);
        } else if (Array.isArray(block.inlines)) {
          appendInlineNodes(bq, block.inlines);
        } else if (Array.isArray(block.lines)) {
          bq.textContent = block.lines.join("\n");
        } else {
          bq.textContent = block.text || "";
        }
        container.appendChild(bq);
      } else if (bType === "code") {
        var pre = document.createElement("pre");
        pre.className = "body-code";
        var code = document.createElement("code");
        if (typeof block.text === "string") {
          code.textContent = block.text;
        } else if (typeof block.code === "string") {
          code.textContent = block.code;
        } else if (Array.isArray(block.lines)) {
          code.textContent = block.lines.join("\n");
        }
        pre.appendChild(code);
        container.appendChild(pre);
      } else if (bType === "rule") {
        var hr = document.createElement("hr");
        hr.className = "body-hr";
        container.appendChild(hr);
      } else {
        var fallback = document.createElement("p");
        fallback.className = "body-p";
        if (Array.isArray(block.inlines)) {
          appendInlineNodes(fallback, block.inlines);
        } else {
          fallback.textContent = block.text || "";
        }
        container.appendChild(fallback);
      }
    });

    if (truncated) {
      var note = document.createElement("div");
      note.className = "body-truncated";
      note.textContent = T("chat.body_truncated");
      container.appendChild(note);
    }
  }

  // Only a pending letter whose full text was on screen counts as reviewed background.
  // get_state also carries letter.body, prefetched for the analysis; only format errors draw it, and those are never
  // background.
  function noteBodyShown(msg, commit) {
    if (devicesChat && devicesChat.isActive()) return;
    var msgKey = msg.filename;
    if (!msg.pending || !msg.queue_key || msg.format_error || !commit) return;
    if (state.expandedId !== msgKey || !state.fullBodyOpen[msgKey]) return;
    var group = msg.group || state.groupId;
    if (!group || group !== state.groupId) return;  // A late reply for a group the window has since left.
    var current = findMessageByFilename(msgKey);
    if (!current || !current.pending || current.queue_key !== msg.queue_key || current.key !== msg.key) return;
    Promise.resolve(window.DotBridgeData.markShown(group, msg.filename, commit)).catch(function () {
      // Fail silently: the backend checks the analysis and the commit, and the letter just does not count.
    });
  }

  function bodyCacheKey(msg) {
    var key = msg.key || [msg.group, msg.folder, msg.filename];
    return JSON.stringify([key, msg.blob || state.loadedSha, Boolean(msg.format_error)]);
  }

  // Whether an open letter's original text is open. Decided as the letter is opened: closed under the AI's key points,
  // and open when there are none, or nothing would say what is in the letter. From then on only the reader changes it,
  // until the letter is closed (renderFeed starts anew then): not key points that come later, nor those that go.
  function bodyIsOpen(msg) {
    var msgKey = msg.filename;
    if (state.fullBodyOpen[msgKey] === undefined) state.fullBodyOpen[msgKey] = !groupKeyPoints(msg).length;
    return state.fullBodyOpen[msgKey];
  }

  // What the AI says of the open letter. A letter that is marked as read has none of it any more, and one that is
  // analyzed again has none until that is done: what was shown stays until the letter is closed, or there is something
  // new to show, or its sender changed it (another queue key).
  function openAnalysis(msg) {
    var shown = state.openAnalysis;
    if (!shown || (msg.queue_key && msg.queue_key !== shown.version)) {
      shown = state.openAnalysis = { version: msg.queue_key, points: [], risk: null, suspicious: [] };
    }
    var points = groupKeyPoints(msg);
    if (points.length) shown.points = points;
    if (msg.risk_level) shown.risk = msg.risk_level;
    var letter = getMatchingReviewLetter(msg);
    var suspicious = (letter && letter.analysis && letter.analysis.suspicious_instructions) || msg.suspicious_instructions;
    if (Array.isArray(suspicious)) shown.suspicious = suspicious;
    return shown;
  }

  // Draws a letter opened just now, wherever that was done, or whose original was just opened or closed.
  function drawOpened(msg, focusCall, draw) {
    if (bodyIsOpen(msg)) loadFullBody(msg, focusCall, draw);
    else renderFeed(draw);
  }

  // draw: how the feed is drawn while the text is on its way (renderFeed); null: it stays as it is until then.
  function loadFullBody(msg, focusCall, draw) {
    var cacheKey = bodyCacheKey(msg);
    if (typeof msg.local_body === "string") {
      state.bodyCache[cacheKey] = { body: [{ type: "code", text: msg.local_body }], truncated: false };
    }
    // Pending cards can outlive a commit change. Fetch the text and its commit together on each open.
    if (state.bodyCache[cacheKey] && !msg.pending) {
      renderFeed(draw || { preserveAnim: true });
      return;
    }
    var loading = state.bodyLoading;
    var alreadyLoading = loading[cacheKey];
    loading[cacheKey] = true;
    if (draw) renderFeed(draw);
    if (alreadyLoading) return;

    if (msg.format_error && msg.queue_key) {
      Promise.resolve(focusCall).then(function (focused) {
        return ensureReviewSelected(msg, focused);
      }).then(function (letter) {
        if (loading !== state.bodyLoading) return;
        delete loading[cacheKey];
        if (letter && Array.isArray(letter.body)) {
          state.bodyCache[cacheKey] = { body: letter.body, truncated: false };
          renderFeed({ preserveAnim: true });
          return;
        }
        showToast(T("chat.format_error_unreadable"));
        renderFeed({ preserveAnim: true });
      });
      return;
    }

    var group = msg.group || state.groupId;
    var folder = msg.folder || "inbox";
    window.DotBridgeData.clientBody(group, folder, msg.filename).then(function (res) {
      if (loading !== state.bodyLoading) return;
      delete loading[cacheKey];
      if (!res || res.ok === false) {
        showToast((res && res.error) || T("chat.body_load_failed"));
        renderFeed({ preserveAnim: true });
        return;
      }
      state.bodyCache[cacheKey] = {
        body: Array.isArray(res.body) ? res.body : [],
        truncated: Boolean(res.truncated)
      };
      renderFeed({ preserveAnim: true });
      if (!res.truncated && Array.isArray(res.body)) noteBodyShown(msg, res.commit);
    });
  }

  // The reply field asked for, ready to be typed in. Opened out of view (below a long text, from the button row kept
  // at the feed's edge), it is brought into view: that is where the reader asked to go. In view, nothing moves.
  function revealReplyField(msgKey) {
    var field = Array.prototype.find.call(chatFeedEl.querySelectorAll(".reply-inline-input[data-reply-for]"),
      function (el) { return el.getAttribute("data-reply-for") === msgKey; });
    if (!field) return;
    var box = field.getBoundingClientRect();
    var view = chatFeedEl.getBoundingClientRect();
    if ((box.bottom > view.bottom || box.top < view.top) && typeof field.scrollIntoView === "function") {
      field.scrollIntoView({ block: "nearest" });
    }
    field.focus({ preventScroll: true });
  }

  function buildDigestBox(msg, allMessages, preserveAnim) {
    var msgKey = msg.filename;
    var cacheKey = bodyCacheKey(msg);
    var dig = document.createElement("div");
    part(dig, "digest").className = "ai-digest" + (preserveAnim ? " is-no-anim" : "");
    dig.dotBridgeFilename = msgKey;

    var analysis = openAnalysis(msg);
    var digestGroups = analysis.points;
    var hasDigestGroups = digestGroups.length > 0;

    if (hasDigestGroups || analysis.risk) {
      var head = document.createElement("div");
      head.className = "ai-digest-head";

      var headLeft = document.createElement("span");
      headLeft.textContent = T(hasDigestGroups ? "chat.digest_title" : "chat.safety_check_title");
      head.appendChild(headLeft);

      var risk = analysis.risk;
      if (risk) {
        var safeSpan = document.createElement("span");
        if (risk === "high") {
          safeSpan.className = "safe-tiny is-high";
          safeSpan.textContent = T("chat.risk_high_tag");
        } else if (risk === "medium") {
          safeSpan.className = "safe-tiny is-warn";
          safeSpan.textContent = T("chat.risk_medium_tag");
        } else {
          safeSpan.className = "safe-tiny";
          safeSpan.textContent = T("chat.risk_low_tag");
        }
        head.appendChild(safeSpan);
      }

      dig.appendChild(head);
    }

    if (hasDigestGroups) {
      var groupsWrap = document.createElement("div");
      groupsWrap.className = "digest-groups";
      digestGroups.forEach(function (grp) {
        var section = document.createElement("div");
        section.className = "digest-group";
        if (grp.label) {
          var subTitle = document.createElement("div");
          subTitle.className = "digest-group-title";
          subTitle.textContent = T(grp.label);
          section.appendChild(subTitle);
        }
        var ol = document.createElement("ol");
        ol.className = "digest-list";
        grp.items.forEach(function (text) {
          var li = document.createElement("li");
          li.className = "digest-item";
          li.textContent = text;
          ol.appendChild(li);
        });
        section.appendChild(ol);
        groupsWrap.appendChild(section);
      });
      dig.appendChild(groupsWrap);
    }

    var suspicious = analysis.suspicious;
    if (suspicious.length) {
      var warnBox = document.createElement("div");
      warnBox.className = "digest-warning";
      warnBox.textContent = T("chat.suspicious", { items: suspicious.join(T("chat.suspicious_sep")) });
      dig.appendChild(warnBox);
    }

    // Then the letter itself, under a line that opens and closes it: only what is below that line moves.
    var bodyOpen = bodyIsOpen(msg);
    var bodyToggle = document.createElement("button");
    part(bodyToggle, "body-toggle").className = "body-toggle";
    bodyToggle.type = "button";
    bodyToggle.setAttribute("aria-expanded", String(bodyOpen));
    var bodyArrow = document.createElement("span");
    bodyArrow.className = "body-toggle-arrow";
    bodyArrow.setAttribute("aria-hidden", "true");
    bodyArrow.textContent = "›";
    bodyToggle.appendChild(bodyArrow);
    bodyToggle.appendChild(document.createTextNode(T(bodyOpen ? "chat.original_hide" : "chat.original_show")));
    bodyToggle.addEventListener("click", function (ev) {
      ev.stopPropagation();
      var card = bodyToggle.closest(".msg-card");
      var cardTop = card.getBoundingClientRect().top;
      var line = bodyToggle.getBoundingClientRect();
      var view = chatFeedEl.getBoundingClientRect();
      // Pressed with the keyboard once it has been scrolled out of the feed, the line comes to the feed's upper edge.
      var seen = line.bottom > view.top && line.top < view.bottom;
      state.pressedCard = { card: card, top: seen ? cardTop : cardTop - line.top + view.top + 12, keep: seen };
      state.revealCard = null;
      state.fullBodyOpen[msgKey] = !bodyIsOpen(msg);
      drawOpened(msg, null, { preserveAnim: true });
    });
    dig.appendChild(bodyToggle);
    var textBox = null;   // the text with the buttons after it (the style sheet says why together)
    if (bodyOpen) {
      textBox = document.createElement("div");
      part(textBox, "text").className = "msg-text";
      var bodyBox = document.createElement("div");
      bodyBox.className = "msg-full-body";
      bodyBox.dotBridgeFilename = msgKey;
      if (state.bodyLoading[cacheKey]) {
        bodyBox.textContent = T("chat.body_loading");
      } else if (state.bodyCache[cacheKey]) {
        renderSafeBlocks(bodyBox, state.bodyCache[cacheKey].body, state.bodyCache[cacheKey].truncated);
      } else {
        bodyBox.textContent = T("chat.body_load_failed_retry");
      }
      textBox.appendChild(bodyBox);
      dig.appendChild(textBox);
    }

    // What can be done with the letter comes after its text: the buttons, and under them what was done.
    var acts = document.createElement("div");
    // After the text: a long letter's row stays at the feed's lower edge until its place scrolls into view (CSS).
    part(acts, "actions").className = "msg-actions";
    // The actions seen since the letter was opened. One that is done with (read, handed off, the reply field is
    // open) goes grey in its place until the letter is closed: the others and the text below do not move.
    // fresh: the first drawing since the letter was opened. What is offered then stays, greyed when done; nothing
    // new joins the row while it is open (it would move what is below): unread here or unignored, the letter waits
    // again, and its other actions are there once it is opened again. So too the record's lines below.
    var fresh = !state.actionsOffered;
    var offered = state.actionsOffered = state.actionsOffered || {};
    var now = {};
    function offer(name, btn, label) {
      if (!fresh && !offered[name]) return;
      now[name] = btn;
      offered[name] = label;
    }

    if (canMarkMessageRead(msg)) {
      var readKey = (msg.group || state.groupId || "") + "/" + msg.filename;
      var isReadBusy = Boolean(state.markReadBusy[readKey]);
      var readBtn = document.createElement("button");
      readBtn.className = "btn-soft";
      readBtn.type = "button";
      readBtn.disabled = isReadBusy;
      readBtn.setAttribute("data-read-for", msgKey);
      readBtn.textContent = T("chat.mark_read_btn");
      readBtn.addEventListener("click", function (ev) {
        ev.stopPropagation();
        handleMarkMessageRead(msg);
      });
      offer("read", readBtn, "chat.mark_read_btn");
    }

    var handoffs = Array.isArray(msg.handoffs) ? msg.handoffs : [];
    var lastHandoff = handoffs.length ? handoffs[handoffs.length - 1] : null;
    // A waiting letter has the button, and so has one that is no longer waiting (an AI got it and it is read, or it
    // was read afterwards): it can go again from its record (its handoff file, made again from the reviewed copy
    // when it has gone). One button of one width whatever it says (splitButton): nothing next to it moves.
    function handoffButton(opts) {
      return part(window.DotBridgeHandoff.splitButton(Object.assign({
        key: handoffKey(msg),
        group: msg.group || state.groupId,
        onGo: function (choose, way) { handOff(msg, choose, way); },
        onError: function (text) { showToast(text); }
      }, opts)), "handoff-split");
    }
    if ((msg.pending && msg.queue_key) || (lastHandoff && !msg.format_error)) {
      var aiWaits = Boolean(msg.pending && (msg.format_error
        || (msg.handoff_ready === undefined ? !msg.risk_level : msg.handoff_ready !== true)));
      offer("handoff", handoffButton({ waiting: aiWaits, again: !msg.pending }), aiWaits ? "waiting" : "ready");
    }

    if (msg.pending && msg.queue_key) {

      var ignoreBtn = document.createElement("button");
      ignoreBtn.className = "btn-soft";
      ignoreBtn.type = "button";
      ignoreBtn.textContent = T("chat.ignore_btn");
      ignoreBtn.addEventListener("click", function (ev) {
        ev.stopPropagation();
        var visit = state.groupVisit;
        window.DotBridgeData.ignore(msg.queue_key).then(function (res) {
          if (visit !== state.groupVisit) return;
          if (res && res.ok === false) {
            showToast(res.error || T("chat.ignore_failed"));
            return;
          }
          state.expandedId = null;
          state.focusId = null;
          clearReplyTarget(true);
          // Closed here and now: the refresh ignoring brings may be over already, and one that finds nothing new draws
          // nothing.
          state.lastAppliedFocus = null;
          renderFeed({ preserveAnim: true });
          tellFocus(state.groupId, null).catch(function () { return null; }).then(refreshLocal);
        });
      });
      offer("ignore", ignoreBtn, "chat.ignore_btn");
    }

    if (msg.format_error && msg.queue_key) {
      var openExtBtn = document.createElement("button");
      openExtBtn.className = "btn-soft";
      openExtBtn.type = "button";
      openExtBtn.textContent = T("chat.open_external_btn");
      openExtBtn.addEventListener("click", function (ev) {
        ev.stopPropagation();
        window.DotBridgeData.openLetter(msg.queue_key).then(function (res) {
          if (res && res.ok === false) {
            showToast(res.error || T("chat.open_external_failed"));
            return;
          }
          showToast(T("chat.open_external_done"));
        });
      });
      offer("external", openExtBtn, "chat.open_external_btn");
    }

    var directReplies = allMessages.filter(function (other) {
      return other.reply_to && other.reply_to === msg.filename;
    });
    var replyCount = typeof msg.reply_count === "number" ? msg.reply_count : directReplies.length;

    if (replyCount === 0 && !state.repliesOpen[msgKey]) {
      var replyBtn = document.createElement("button");
      replyBtn.className = "btn-soft";
      replyBtn.type = "button";
      replyBtn.textContent = T("chat.add_reply_btn");
      replyBtn.addEventListener("click", function (ev) {
        ev.stopPropagation();
        state.repliesOpen[msgKey] = true;
        renderFeed({ preserveAnim: true });
        revealReplyField(msgKey);
      });
      offer("reply", replyBtn, "chat.add_reply_btn");
    }

    // What was done with it here can be undone here: unread on this device (its receipt is on the remote), stop
    // ignoring it, New again.
    var letterGroup = msg.group || state.groupId;
    var ignoredHere = Boolean(msg.handled && msg.handled.status === "ignored");
    if (!msg.pending && !msg.outbox_id && msg.read_by_me === true && !ignoredHere && !msg.format_error) {
      var unreadBtn = document.createElement("button");
      unreadBtn.className = "btn-soft";
      unreadBtn.type = "button";
      unreadBtn.textContent = T("chat.unread_btn");
      unreadBtn.addEventListener("click", function (ev) {
        ev.stopPropagation();
        unreadBtn.disabled = true;
        letterAction(window.DotBridgeData.markUnread(letterGroup, msg.filename), "chat.unread_failed");
      });
      offer("unread", unreadBtn, "chat.unread_btn");
    }
    if (!msg.pending && ignoredHere) {
      var unignoreBtn = document.createElement("button");
      unignoreBtn.className = "btn-soft";
      unignoreBtn.type = "button";
      unignoreBtn.textContent = T("chat.unignore_btn");
      unignoreBtn.addEventListener("click", function (ev) {
        ev.stopPropagation();
        unignoreBtn.disabled = true;
        letterAction(window.DotBridgeData.unignore(letterGroup, msg.filename), "chat.unignore_failed");
      });
      offer("unignore", unignoreBtn, "chat.unignore_btn");
    }
    ["read", "handoff", "ignore", "external", "reply", "unread", "unignore"].forEach(function (name) {
      var btn = now[name];
      if (!btn && offered[name] && name === "handoff") {
        btn = handoffButton({ waiting: offered.handoff === "waiting", disabled: true });
      } else if (!btn && offered[name]) {
        btn = document.createElement("button");
        btn.className = "btn-soft";
        btn.type = "button";
        btn.disabled = true;
        btn.textContent = T(offered[name]);
      }
      if (btn) acts.appendChild(btn);
    });
    (textBox || dig).appendChild(acts);

    // Where the letter went last, below the buttons. A letter that can be handed off keeps the line, empty until
    // then, and so does an open letter that had it (read meanwhile): nothing moves when a record comes or the
    // letter is marked as read (the feed keeps its end in view).
    // Above it, what was done with the letter here and when, or its receipt or letter not out yet: kept (empty) the
    // same way for a letter that can be marked as read.
    // Both lines are there from when the letter is opened, or not at all until it is opened again (fresh).
    var statusText = recordStatusText(msg);
    var statusWanted = Boolean(statusText || canMarkMessageRead(msg) || msg.read_pending || msg.send_pending);
    if (fresh ? statusWanted : offered.statusLine) {
      offered.statusLine = true;
      var statusLine = document.createElement("div");
      statusLine.className = "msg-handoff msg-record-status";
      if (statusText) {
        // One line: a long error is cut short here, and whole when pointed at.
        var statusSpan = document.createElement("span");
        statusSpan.className = "msg-record-text";
        statusSpan.textContent = statusText;
        statusSpan.title = statusText;
        statusLine.appendChild(statusSpan);
      }
      if ((msg.read_pending || msg.send_pending) && msg.outbox_id && msg.attempts > 0 && !msg.delivery_failed) {
        // Tried and not out yet (offline): out of it now, or taken back, from here (the title row says Syncing).
        statusLine.appendChild(recordLink("chat.retry_now_btn", function () {
          letterAction(window.DotBridgeData.retryOutbox(msg.outbox_id), "chat.retry_failed");
        }));
        statusLine.appendChild(recordLink("chat.cancel_task_btn", function (btn) { takeBack(msg, btn); }));
      }
      // Seen since it was opened: New again, from here (the line is kept for it). Done, it goes grey in its place.
      var seenKey = JSON.stringify([letterGroup, msg.filename, msg.blob]);
      var keptNew = Boolean(state.keptUnseen[seenKey]);
      // Not for one that came while the group was muted here (quiet): it is never new.
      if (msg.folder === "inbox" && msg.unread && (msg.seen || keptNew) && msg.blob && !msg.format_error
          && !msg.quiet) {
        var unseenBtn = recordLink("chat.unseen_btn", function () {
          // New until it is opened again: the refreshes while it stays open do not see it again.
          state.keptUnseen[seenKey] = true;
          delete state.seenCalled[seenKey];
          letterAction(window.DotBridgeData.markUnseen(letterGroup, msg.filename, msg.blob), "chat.unseen_failed",
            function () { delete state.keptUnseen[seenKey]; });
        });
        unseenBtn.disabled = keptNew;
        statusLine.appendChild(unseenBtn);
      }
      dig.appendChild(part(statusLine, "status"));
    }
    if (fresh ? Boolean(lastHandoff || (msg.pending && msg.queue_key)) : offered.handoffLine) {
      offered.handoffLine = true;
      var earlier = null;
      if (handoffs.length > 1) {
        // Every handoff before the last, on request (a new one changes this line only).
        earlier = document.createElement("button");
        earlier.type = "button";
        earlier.className = "link-btn msg-record-link";
        earlier.textContent = T("chat.earlier_records", { n: handoffs.length - 1 });
        earlier.setAttribute("aria-expanded", String(Boolean(state.recordsOpen[msgKey])));
        earlier.addEventListener("click", function (ev) {
          ev.stopPropagation();
          state.recordsOpen[msgKey] = !state.recordsOpen[msgKey];
          renderFeed({ preserveAnim: true });
        });
      }
      var handoffLine = window.DotBridgeHandoff.recordLine(lastHandoff, function (text) { showToast(text); }, {
        key: handoffKey(msg),
        group: msg.group || state.groupId,
        unread: Boolean(msg.pending),
        held: msg.auto_held ? { code: msg.auto_held.code, who: msg.auto_held.who, sender: formatMessageSender(msg, false) } : null,
        more: earlier,
        onGo: function (way) { handOff(msg, false, way); }
      });
      part(handoffLine, "handoff");
      dig.appendChild(handoffLine);
      if (handoffs.length > 1 && state.recordsOpen[msgKey]) {
        handoffs.slice(0, -1).reverse().forEach(function (record) {
          dig.appendChild(window.DotBridgeHandoff.recordLine(record, function (text) { showToast(text); }));
        });
      }
    }

    if (replyCount > 0 || state.repliesOpen[msgKey]) {
      var repliesWrap = document.createElement("div");
      part(repliesWrap, "replies").className = "replies-wrap";

      if (replyCount > 0) {
        var toggleBtn = document.createElement("button");
        part(toggleBtn, "toggle").className = "replies-toggle";
        toggleBtn.type = "button";
        toggleBtn.textContent = T(state.repliesOpen[msgKey] ? "chat.replies_hide" : "chat.replies_show",
          { n: replyCount });
        toggleBtn.addEventListener("click", function (ev) {
          ev.stopPropagation();
          state.repliesOpen[msgKey] = !state.repliesOpen[msgKey];
          renderFeed({ preserveAnim: true });
        });
        repliesWrap.appendChild(toggleBtn);
      }

      if (state.repliesOpen[msgKey]) {
        if (directReplies.length) {
          var rList = document.createElement("div");
          rList.className = "replies-list";
          directReplies.forEach(function (r) {
            var rItem = document.createElement("div");
            rItem.className = "reply-item";

            var rHead = document.createElement("div");
            rHead.className = "reply-item-head";
            var rSender = document.createElement("span");
            var rSenderId = r.sender || r.from || "";
            var rIsMine = Boolean(state.me && (r.sender === state.me || r.from === state.me));
            var rDeparted = !rIsMine && isMemberDeparted(rSenderId, r);
            if (rDeparted) {
              rSender.className = "is-departed";
              rSender.textContent = T("chat.departed_name", { name: formatMessageSender(r, rIsMine) });
            } else {
              rSender.textContent = formatMessageSender(r, rIsMine);
            }
            var rTime = document.createElement("span");
            rTime.className = "reply-item-time";
            rTime.textContent = formatTimeLabel(r.time || "");
            rHead.appendChild(rSender);
            rHead.appendChild(rTime);

            var rText = document.createElement("div");
            rText.textContent = letterPreview(r) || r.title || "";

            rItem.appendChild(rHead);
            rItem.appendChild(rText);
            rList.appendChild(rItem);
          });
          repliesWrap.appendChild(rList);
        }

        var rRow = document.createElement("div");
        rRow.className = "reply-inline-row";
        var rInput = document.createElement("input");
        rInput.className = "reply-inline-input";
        rInput.type = "text";
        rInput.setAttribute("data-reply-for", msgKey);
        rInput.placeholder = T("chat.reply_inline_placeholder");
        var rSend = document.createElement("button");
        rSend.className = "reply-inline-btn";
        rSend.type = "button";
        rSend.textContent = T("chat.reply_inline_btn");
        rSend.addEventListener("click", function () {
          var val = rInput.value.trim();
          if (!val) {
            showToast(T("chat.reply_empty"));
            rInput.focus();
            return;
          }
          requestSendConfirm({
            kind: "reply",
            group: state.groupId,
            recipients: resolveReplyRecipients(msg),
            type: "回复",  // i18n: wire
            subject: "",
            mention: state.mentionOn,
            text: val,
            replyTo: msg.filename,
            replyTitle: msg.title || msg.filename,
            sourceInput: rInput
          });
        });
        rRow.appendChild(rInput);
        rRow.appendChild(rSend);
        repliesWrap.appendChild(rRow);
      }

      dig.appendChild(repliesWrap);
    }

    var readersList = Array.isArray(msg.readers) ? msg.readers : [];
    if (!msg.format_error && readersList.length) {
      var readRow = document.createElement("div");
      readRow.className = "msg-read-receipt";

      var readLabel = document.createElement("span");
      readLabel.className = "msg-read-label";
      readLabel.textContent = T("chat.read_label");
      readRow.appendChild(readLabel);

      var readList = Array.isArray(msg.read_by) ? msg.read_by : [];
      var mutedReaders = Array.isArray(msg.muted_readers) ? msg.muted_readers : [];
      var chipsWrap = document.createElement("div");
      chipsWrap.className = "msg-read-chips";
      readersList.forEach(function (uid) {
        if (!uid) return;
        var hasRead = readList.indexOf(uid) !== -1;
        var departed = isMemberDeparted(uid, null);
        // A muted member's chip: grey, "muted", whether read or not; not waited for (readers_total leaves them out).
        var silenced = !departed && mutedReaders.indexOf(uid) !== -1;
        var chip = document.createElement("span");
        chip.className = "read-chip" + (hasRead ? " is-read" : " is-unread") + (departed ? " is-departed" : "") +
          (silenced ? " is-silenced" : "");
        var shownName = uid === state.me ? T("chat.me") : shortDisplayName(uid);
        var chipKey = departed ? (hasRead ? "chat.departed_name" : "chat.read_chip_left_unread")
          : silenced ? "chat.member_muted" : (hasRead ? "" : "chat.read_chip_unread");
        chip.textContent = chipKey ? T(chipKey, { name: shownName }) : shownName;
        var chipName = departed ? T("chat.departed_name", { name: displayName(uid) })
          : silenced ? T("chat.member_muted", { name: displayName(uid) }) : displayName(uid);
        chip.title = T(hasRead ? "chat.read_chip_read_tip" : "chat.read_chip_unread_tip", { name: chipName });
        chipsWrap.appendChild(chip);
      });
      readRow.appendChild(chipsWrap);
      dig.appendChild(readRow);
    }

    return dig;
  }

  function syncGroupMembers() {
    if (!state.groupId || !state.data) {
      state.otherMembers = [];
      state.selectedRecipients = [];
      return;
    }
    var gid = state.data.group || state.groupId;
    var allMembers = normalizeMembers(state.data.members);
    var me = state.me || "";
    // Everyone in the group but me is listed, the muted ones too; those are not chosen by default.
    var others = allMembers.filter(function (m) { return m.id !== me && !m.departed; });
    state.otherMembers = others;
    if (state.data.load_failed) return;

    if (state.loadedGroupId !== gid) {
      state.loadedGroupId = others.length ? gid : null;
      state.selectedRecipients = defaultRecipients().map(function (m) { return m.id; });
    } else {
      var validIds = others.map(function (m) { return m.id; });
      state.selectedRecipients = state.selectedRecipients.filter(function (id) {
        return validIds.indexOf(id) !== -1;
      });
    }
  }

  // 标题下的成员行写“N 位成员：我、甲、乙”，放不下就省略号；点它列出全部成员，分四组：在群（“我”排第一，
  // 其他人写“备注（id）”或 id）、已静音、未入群、已退出，后三组灰色。静音的人仍是成员，算在 N 里。
  function memberRoster() {
    var me = state.me || "";
    var inGroup = normalizeMembers(state.data && state.data.members).filter(function (m) { return !m.departed; });
    var listed = {};
    inGroup.forEach(function (m) { listed[m.id] = true; });
    var info = state.data && Array.isArray(state.data.member_info) ? normalizeMembers(state.data.member_info) : [];
    var rest = info.filter(function (m) { return !listed[m.id]; });
    var meFirst = inGroup.filter(function (m) { return m.id === me; }).concat(inGroup.filter(function (m) { return m.id !== me; }));
    return {
      me: me,
      all: meFirst,
      active: meFirst.filter(function (m) { return !m.muted; }),
      muted: meFirst.filter(function (m) { return m.muted; }),
      notJoined: rest.filter(function (m) { return !m.departed; }),
      departed: rest.filter(function (m) { return m.departed; })
    };
  }

  function renderMemberLine() {
    if (!chatMembersEl || !chatMembersTextEl) return;
    var roster = state.groupId && state.data ? memberRoster() : null;
    if (!roster || !roster.all.length) {
      chatMembersTextEl.textContent = "";
      chatMembersEl.classList.add("is-hidden-el");
      setMembersPanelOpen(false);
      return;
    }
    var names = roster.all.map(function (m) {
      var name = m.id === roster.me ? T("chat.me") : m.shortName;
      return m.muted ? T("chat.member_muted", { name: name }) : name;
    });
    chatMembersTextEl.textContent = TN("chat.member_line", roster.all.length,
      { names: names.join(DotBridgeI18n.listSep()) });
    chatMembersEl.classList.remove("is-hidden-el");
    if (membersPanelOpen) renderMembersPanel(roster);
  }

  function renderMembersPanel(roster) {
    clearChildren(membersPanelEl);
    var title = document.createElement("div");
    title.className = "members-panel-title";
    title.textContent = T("chat.members_panel_title", { n: roster.all.length });
    membersPanelEl.appendChild(title);
    function row(text, extraClass) {
      var el = document.createElement("div");
      el.className = "members-panel-row" + (extraClass ? " " + extraClass : "");
      el.textContent = text;
      el.title = text;
      membersPanelEl.appendChild(el);
    }
    function named(m) {
      return m.shortName && m.shortName !== m.id ? T("chat.member_named", { name: m.shortName, id: m.id }) : m.id;
    }
    roster.active.forEach(function (m) {
      row(m.id === roster.me ? T("chat.member_me", { id: m.id }) : named(m), m.id === roster.me ? "is-me" : "");
    });
    roster.muted.forEach(function (m) {
      var name = m.id === roster.me ? T("chat.member_me", { id: m.id }) : named(m);
      row(T("chat.member_muted", { name: name }), "is-silenced");
    });
    roster.notJoined.forEach(function (m) { row(T("chat.member_not_joined", { name: named(m) }), "is-departed"); });
    roster.departed.forEach(function (m) { row(T("chat.departed_name", { name: named(m) }), "is-departed"); });
  }

  function setMembersPanelOpen(open) {
    if (!membersPanelEl || !chatMembersEl) return;
    membersPanelOpen = Boolean(open) && Boolean(state.groupId && state.data);
    if (membersPanelOpen) renderMembersPanel(memberRoster());
    membersPanelEl.classList.toggle("is-hidden-el", !membersPanelOpen);
    chatMembersEl.setAttribute("aria-expanded", membersPanelOpen ? "true" : "false");
  }

  // The "To review" filter with the count of the open group's pending letters and warnings.
  function renderPendingFilter() {
    var pendingCount = 0;
    if (state.groupId && state.data) {
      pendingCount = getActiveWarnings().length +
        (state.data.messages || []).filter(function (m) { return Boolean(m.pending); }).length;
    }
    filterPendingBtn.textContent = pendingCount > 0
      ? T("chat.filter_pending_count", { n: pendingCount })
      : T("chat.filter_pending");
    // One more or less, or none: "All" next to it stays where it is.
    keepWidth(filterPendingBtn, [T("chat.filter_pending_count", { n: Math.max(9, pendingCount) })]);
  }

  // The tags after the group's name (g: the chat card's data, null for none), from the same builder as the end of
  // its row on the sidebar (group_tags.js): "Public" for a public repository.
  function renderTitleTags(g) {
    var tags = window.DotBridgeGroupTags;   // chat.html loads it first; without it there are none
    chatTitleTagsEl.classList.toggle("is-hidden-el", !(tags && tags.fill(chatTitleTagsEl, g)));
  }

  function renderHeader() {
    if (!state.groupId || !state.data) {
      chatTitleEl.textContent = T("chat.no_group_title");
      chatTitleEl.title = "";
      renderTitleTags(null);
      chatBadgeEl.textContent = "--";
      renderMemberLine();
      document.title = T("chat.page_title");
      renderPendingFilter();
      state.otherMembers = [];
      state.selectedRecipients = [];
      renderRecipientPicker();
      renderReplyBar();
      return;
    }

    var label = state.data.label || state.groupId;
    chatTitleEl.textContent = state.data.shown_name || label;
    chatTitleEl.title = label !== state.groupId ? label + " (" + state.groupId + ")" : label;
    renderTitleTags(state.data);
    chatBadgeEl.textContent = label.slice(0, 2).toUpperCase();
    document.title = "Dot Bridge · " + label;

    renderMemberLine();
    renderPendingFilter();

    syncGroupMembers();
    renderRecipientPicker();
    renderReplyBar();
  }

  function letterPreview(msg) {
    var summary = (msg.summary || "").trim();
    var heading = /^#{1,6}(?:\s|$)/;
    var marker = /^(?:[-+*>]|\d+[.)])\s+/;
    if (summary && !heading.test(summary) && !marker.test(summary)) return summary;
    var body = msg.local_body || (typeof msg.body === "string" && msg.body) || summary;
    for (var line of body.split("\n")) {
      line = line.trim().replace(marker, "");
      if (line && !heading.test(line)) return line.slice(0, 200);
    }
    return "";
  }

  // The stars clicked and not answered yet: until then a redraw shows what was clicked.
  var starPending = {};

  function showStar(btn, starred) {
    var label = T(starred ? "chat.unstar" : "chat.star");
    if (btn.title === label && btn.getAttribute("aria-pressed") === String(starred)) return;
    btn.classList.toggle("is-starred", starred);
    btn.title = label;
    btn.setAttribute("aria-label", label);
    btn.setAttribute("aria-pressed", starred ? "true" : "false");
    setChildren(btn, [createStarIcon(starred)]);
  }

  // In a narrow card "Mark as read" can push the tags into a second line. Once it is gone the title row keeps that
  // height, so the cards below stay where they are, until something moves them anyway: a letter opened or closed,
  // another filter, another width.
  var feedWidth = 0;

  function keepTitleRow(card, height) {
    card.dotBridgeTitleHeight = height;
    feedWidth = chatFeedEl.clientWidth;
    card.querySelector(".msg-meta").style.setProperty("--meta-height", height ? height + "px" : "");
  }

  function releaseTitleRows() {
    Array.prototype.forEach.call(chatFeedEl.children, function (card) {
      if (card.dotBridgeTitleHeight) keepTitleRow(card, 0);
    });
    setFeedRoom(0);
  }

  // Room below the last card. With an original closed near the end of the feed there would be too little left below
  // to scroll, and the line just pressed would come down: the feed keeps as much room as holds it in its place. What
  // has gone below the feed's lower edge is given up (trimFeedRoom), and all of it when the cards move anyway.
  var feedRoom = 0;

  function setFeedRoom(height) {
    if (height === feedRoom) return;
    feedRoom = height;
    chatFeedEl.classList.toggle("has-room", height > 0);
    chatFeedEl.style.setProperty("--feed-room", height ? height + "px" : "");
  }

  function trimFeedRoom() {
    if (!feedRoom) return;
    var below = chatFeedEl.scrollHeight - chatFeedEl.scrollTop - chatFeedEl.clientHeight;
    if (below > 1) setFeedRoom(Math.max(0, feedRoom - below));
  }

  function scrollToEnd() {
    setFeedRoom(0);
    chatFeedEl.scrollTop = chatFeedEl.scrollHeight;
  }

  window.addEventListener("resize", function () {
    if (chatFeedEl.clientWidth !== feedWidth) releaseTitleRows();
    else setFeedRoom(0);
  });

  // Scrolls just far enough to show the whole letter that was clicked. One that is higher than the feed goes up until
  // its top is at the top, and stays where it is when that has been scrolled past: the reader is in the middle of it.
  function revealCard(card) {
    var feed = chatFeedEl.getBoundingClientRect();
    var box = card.getBoundingClientRect();
    var above = box.top - feed.top - 12;
    var by = Math.min(above, Math.max(0, box.bottom - feed.bottom + 12));
    if (above < 0 && box.height + 24 > feed.height) by = 0;
    if (Math.abs(by) > 1) chatFeedEl.scrollTo({ top: chatFeedEl.scrollTop + by, behavior: "smooth" });
  }

  // Set once the feed has been drawn (a group, no group, or a group that did not load).
  var feedDrawn = false;
  // The group whose cards are in the feed. They stay there while it is open and are drawn again in place: the one
  // under the mouse keeps its hover, and no entrance animation plays twice.
  var feedGroup = null;

  function openedBodyKey() {
    var opened = findMessageByFilename(state.expandedId);
    return opened ? bodyCacheKey(opened) : "";
  }

  function renderFeed(opts) {
    if (devicesChat && devicesChat.isActive()) return;
    feedDrawn = true;
    var preserveAnim = Boolean(opts && opts.preserveAnim);
    var savedScrollTop = chatFeedEl.scrollTop;
    // {card, top}: a letter just clicked, and where it is to stay; keep: there whatever is below it (its original was
    // opened or closed).
    var pressed = state.pressedCard;
    state.pressedCard = null;
    // What the reader has before them of an open letter: its text, or with that closed what is open of its card.
    var openPart = chatFeedEl.querySelector(".msg-full-body") ? ".msg-full-body" : ".ai-digest";
    var reading = preserveAnim && chatFeedEl.querySelector(openPart);
    var readingTop = reading && reading.getBoundingClientRect().top;
    if (state.actionsOfferedFor !== state.expandedId) {
      state.actionsOffered = null;
      state.openAnalysis = null;
      state.keptUnseen = {};   // closed, or another one opened: opened again it is seen again
      state.fullBodyOpen = {};   // and its original is open or not as at first (bodyIsOpen)
    }
    state.actionsOfferedFor = state.expandedId;
    // 原本就在底部（差不到一行）、又没有开着的信时，新信进来后继续贴底。
    var wasAtBottom = !state.expandedId
      && chatFeedEl.scrollHeight - chatFeedEl.scrollTop - chatFeedEl.clientHeight < 40;
    var savedReplyInputs = {};
    var focusedReplyFor = null;
    var focusedReplySel = null;
    var activeEl = document.activeElement;
    var refocusHandoff = window.DotBridgeHandoff.keepFocus();
    var focusedWarnKey = (activeEl && chatFeedEl.contains(activeEl))
      ? activeEl.getAttribute("data-warn-focus")
      : null;
    chatFeedEl.querySelectorAll(".reply-inline-input[data-reply-for]").forEach(function (inp) {
      var key = inp.getAttribute("data-reply-for");
      if (key) {
        savedReplyInputs[key] = inp.value;
        if (activeEl === inp) {
          focusedReplyFor = key;
          focusedReplySel = { start: inp.selectionStart, end: inp.selectionEnd };
        }
      }
    });

    var retained = new Map();
    if (state.groupId && feedGroup === state.groupId) {
      Array.from(chatFeedEl.children).forEach(function (node) {
        if (node.dotBridgeKey) retained.set(node.dotBridgeKey, node);
      });
    }
    feedGroup = state.groupId;
    renderHeader();
    renderComposerChrome();  // Send may be waiting in this group and not in the one before

    if (state.data && state.data.load_failed) {
      // Not "no messages": they could not be read.
      var failedBox = document.createElement("div");
      failedBox.className = "feed-empty feed-failed";
      failedBox.setAttribute("role", "alert");
      var failedText = document.createElement("div");
      failedText.textContent = state.data.load_error || T("chat.chat_load_failed");
      var failedRetry = document.createElement("button");
      failedRetry.className = "btn-soft";
      failedRetry.type = "button";
      failedRetry.textContent = T("common.retry");
      failedRetry.addEventListener("click", function () { refresh(); });
      failedBox.appendChild(failedText);
      failedBox.appendChild(failedRetry);
      setChildren(chatFeedEl, [failedBox]);
      updateJumpLatestVisibility();
      return;
    }

    if (!state.groupId || !state.data) {
      var noGroup = document.createElement("div");
      noGroup.className = "feed-empty";
      noGroup.textContent = T("chat.no_group_feed");
      setChildren(chatFeedEl, [noGroup]);
      updateJumpLatestVisibility();
      return;
    }

    if (state.data.reason === "not_scanned") {
      var notScanned = document.createElement("div");
      notScanned.className = "feed-empty";
      notScanned.textContent = T("chat.not_scanned");
      setChildren(chatFeedEl, [notScanned]);
      updateJumpLatestVisibility();
      return;
    }

    var allMsgs = state.data.messages || [];
    var warnings = getActiveWarnings();
    var titleByFilename = {};
    allMsgs.forEach(function (m) {
      if (m.filename) {
        titleByFilename[m.filename] = m.title || m.filename;
      }
    });

    var focusedEl = null;
    var cards = [];

    warnings.forEach(function (w) {
      var key = "warning:" + w.group + "/" + w.sha;
      var signature = JSON.stringify([w, state.me, DotBridgeI18n.lang()]);
      var shown = retained.get(key);
      retained.delete(key);
      var warnCard = buildWarningCard(w, preserveAnim || Boolean(shown));
      if (shown && shown.dotBridgeSignature === signature) {
        // The same change: what is open, busy or marked is drawn in place.
        shown.classList.toggle("is-focused", warnCard.classList.contains("is-focused"));
        patchChildren(shown, Array.prototype.slice.call(warnCard.childNodes));
        warnCard = shown;
      }
      warnCard.dotBridgeKey = key;
      warnCard.dotBridgeSignature = signature;
      if (state.focusWarningSha && w.sha === state.focusWarningSha) {
        focusedEl = warnCard;
      }
      cards.push(warnCard);
    });

    if (typeof state.data.truncated === "number" && state.data.truncated > 0) {
      var truncNotice = document.createElement("div");
      truncNotice.className = "feed-notice";
      truncNotice.textContent = TN("chat.truncated_notice", state.data.truncated);
      cards.push(truncNotice);
    }

    var list = allMsgs.filter(function (m) {
      if (state.filterMode === "pending") return Boolean(m.pending);
      return true;
    });

    if (!list.length && !warnings.length) {
      var empty = document.createElement("div");
      empty.className = "feed-empty";
      empty.textContent = T(state.filterMode === "pending" ? "chat.no_pending" : "chat.no_messages");
      setChildren(chatFeedEl, cards.concat(empty));
      updateJumpLatestVisibility();
      return;
    }

    list.forEach(function (m) {
      var msgKey = m.filename;
      var key = m.key || msgKey;
      var senderId = m.sender || m.from || "";
      var isMine = Boolean(state.me && senderId && senderId === state.me);
      var starKey = state.groupId + "/" + msgKey;
      var starred = Object.prototype.hasOwnProperty.call(starPending, starKey) ? starPending[starKey] : Boolean(m.starred);
      // What the card is made from. Not in it: the star, which changes in place, "seen", which only takes the New
      // badge away, and what only the record line says: when a running session was reached (rung_at), and why the
      // letter did not go to the AI by itself (auto_held).
      var unrung = { starred: null, seen: null, auto_held: null };
      if (Array.isArray(m.handoffs)) {
        unrung.handoffs = m.handoffs.map(function (r) { return Object.assign({}, r, { rung_at: null }); });
      }
      var source = JSON.stringify([Object.assign({}, m, unrung), titleByFilename[m.reply_to], state.me,
        formatMessageSender(m, isMine), isMemberDeparted(senderId, m), formatRecipients(m), formatTimeLabel(m.time || ""),
        DotBridgeI18n.lang()]);
      var signature = source + JSON.stringify([state.focusId === msgKey, state.expandedId === msgKey,
        Boolean(state.markReadBusy[starKey]), isMessageNew(m)]);
      var existing = retained.get(key);
      retained.delete(key);
      var sameLetter = Boolean(existing && existing.dotBridgeSource === source);
      if (existing && existing.dotBridgeSignature === signature && state.expandedId !== msgKey) {
        existing.dotBridgeMessage = m;
        showStar(existing.querySelector(".star-btn"), starred);
        cards.push(existing);
        if (state.focusId && state.focusId === msgKey) focusedEl = existing;
        return;
      }

      // The card itself stays as long as its letter is in the feed; only what is in it is drawn again.
      var card = existing || document.createElement("article");
      card.className = "msg-card" + (isMine ? " is-mine" : "") + (state.focusId && state.focusId === msgKey ? " is-focused" : "");
      card.tabIndex = 0;
      card.setAttribute("aria-expanded", String(state.expandedId === msgKey));
      card.dotBridgeMessage = m;
      var hadDigest = Boolean(existing && existing.querySelector(".ai-digest"));
      var digest = state.expandedId === msgKey ? buildDigestBox(m, allMsgs, preserveAnim || hadDigest) : null;
      var inside = [];
      if (state.focusId && state.focusId === msgKey) focusedEl = card;

      var meta = document.createElement("div");
      meta.className = "msg-meta";

      var isSenderDeparted = !isMine && isMemberDeparted(senderId, m);
      var who = document.createElement("span");
      who.className = "msg-who";
      if (!isMine) {
        var dot = document.createElement("span");
        dot.className = "who-dot " + resolveDotClass(senderId) + (isSenderDeparted ? " is-departed" : "");
        who.appendChild(dot);
      }
      if (isSenderDeparted) {
        var senderSpan = document.createElement("span");
        senderSpan.className = "msg-sender-name is-departed";
        senderSpan.textContent = T("chat.departed_name", { name: formatMessageSender(m, isMine) });
        who.appendChild(senderSpan);
      } else {
        who.appendChild(document.createTextNode(formatMessageSender(m, isMine)));
      }
      if (!m.format_error) {
        var toText = formatRecipients(m);
        if (toText) {
          var toEl = document.createElement("span");
          toEl.className = "msg-to";
          toEl.textContent = toText;
          who.appendChild(toEl);
        }
        if (m.type) {
          var typeTag = document.createElement("span");
          typeTag.className = "msg-type-tag";
          typeTag.textContent = DotBridgeI18n.wire("letter_type", m.type);
          who.appendChild(typeTag);
        }
        if (mentionsMe(m)) {
          var mentionTag = document.createElement("span");
          mentionTag.className = "msg-mention-tag";
          mentionTag.textContent = T("chat.mention_me");
          mentionTag.title = T("chat.mention_me_tip");
          who.appendChild(mentionTag);
        }
      }
      if (m.delivery_failed) {
        var retry = document.createElement("button");
        retry.type = "button";
        retry.className = "mark-read-pill";
        retry.title = m.last_error || "";
        retry.textContent = T(m.delivery_failed === "compose" ? "chat.retry_compose" : "chat.retry_send");
        retry.addEventListener("click", function (ev) {
          ev.stopPropagation();
          if (m.delivery_failed === "compose") restoreOutboxDraft(m);
          else window.DotBridgeData.retryOutbox(m.outbox_id).then(function (res) {
            if (!res.ok) showToast(res.error || T("chat.retry_failed"));
          });
        });
        who.appendChild(retry);
        // Discarding asks once more (pressed again); a letter's draft goes back to the composer first.
        var discard = document.createElement("button");
        discard.type = "button";
        discard.className = "mark-read-pill";
        discard.textContent = T("chat.discard_btn");
        twoStep(discard, "chat.discard_btn", "chat.discard_confirm", function (btn) { takeBack(m, btn); });
        who.appendChild(discard);
      } else if (m.send_pending && m.outbox_id && undoLeft(m) > 0) {
        // Not gone out yet: it can be taken back until undo_until (counting down in place).
        who.appendChild(undoButton(m));
      } else if (m.read_pending || m.send_pending || m.mention_pending) {
        var sync = document.createElement("span");
        sync.className = "pill-read";
        sync.textContent = T(m.read_pending ? "chat.read_syncing" : m.send_pending ? "chat.sending" : "chat.mention_pending");
        who.appendChild(sync);
        // Tried and not out yet (offline): why, how often and when next, with Retry now and Cancel, are in the
        // open card's record; the badge alone keeps the title row as it was.
        if ((m.read_pending || m.send_pending) && m.outbox_id && m.attempts > 0) sync.title = recordStatusText(m);
      } else if (m.pending) {
        var badge = document.createElement("span");
        badge.className = "pill-new";
        badge.textContent = T(m.local_unread ? "chat.local_unread_badge" : "chat.pending_badge");
        // Short in the title row; the open card's record says it in full (and so does the badge when pointed at).
        if (m.local_unread) badge.title = T("chat.record_local_unread");
        who.appendChild(badge);
      } else if (m.handled && m.handled.status === "ignored") {
        var ignored = document.createElement("span");
        ignored.className = "pill-read";
        ignored.textContent = T("chat.ignored_badge");
        who.appendChild(ignored);
      } else if (!m.format_error) {
        var mutedBy = Array.isArray(m.muted_readers) ? m.muted_readers : [];
        // Read by all that are waited for: a muted member's tick neither counts nor is waited for.
        var readBy = (Array.isArray(m.read_by) ? m.read_by : []).filter(function (id) { return mutedBy.indexOf(id) === -1; });
        var readersTotal = typeof m.readers_total === "number" ? m.readers_total : 0;
        if (readersTotal > 0 && readBy.length >= readersTotal) {
          var allReadBadge = document.createElement("span");
          allReadBadge.className = "pill-read is-all";
          allReadBadge.textContent = T("chat.all_read");
          who.appendChild(allReadBadge);
        } else if (m.read_by_me === true) {
          var myReadBadge = document.createElement("span");
          myReadBadge.className = "pill-read";
          myReadBadge.textContent = T("chat.read_badge");
          who.appendChild(myReadBadge);
        }
      }
      if (isMessageNew(m)) {
        var newBadge = document.createElement("span");
        newBadge.className = "pill-new";
        newBadge.setAttribute("data-new-for", msgKey);
        newBadge.textContent = T("chat.new_badge");
        who.appendChild(newBadge);
      }
      meta.appendChild(who);

      var metaRight = document.createElement("span");
      part(metaRight, "right").className = "msg-meta-right";

      // An open letter has this button among its actions.
      if (canMarkMessageRead(m) && state.expandedId !== msgKey) {
        var quickReadKey = (m.group || state.groupId || "") + "/" + msgKey;
        var quickReadBusy = Boolean(state.markReadBusy[quickReadKey]);
        var quickReadBtn = document.createElement("button");
        part(quickReadBtn, "read").className = "mark-read-pill";
        quickReadBtn.type = "button";
        quickReadBtn.disabled = quickReadBusy;
        quickReadBtn.setAttribute("data-read-for", msgKey);
        quickReadBtn.textContent = T("chat.mark_read_btn");
        if (m.archives) quickReadBtn.title = T("chat.archives_hint");
        quickReadBtn.addEventListener("click", function (ev) {
          ev.stopPropagation();
          handleMarkMessageRead(m);
        });
        metaRight.appendChild(quickReadBtn);
      }

      var starBtn = document.createElement("button");
      starBtn.className = "star-btn";
      starBtn.type = "button";
      showStar(starBtn, starred);
      starBtn.addEventListener("click", function (ev) {
        ev.stopPropagation();
        var nextStar = starBtn.getAttribute("aria-pressed") !== "true";
        starPending[starKey] = nextStar;
        showStar(starBtn, nextStar);
        window.DotBridgeData.starTopic(state.groupId, msgKey, nextStar).then(function (res) {
          if (starPending[starKey] === nextStar) delete starPending[starKey];
          if (res && res.ok === false) {
            showStar(starBtn, !nextStar);
            showToast(res.error || T("chat.star_failed"));
            return;
          }
          card.dotBridgeMessage.starred = nextStar;
          refreshLocal();
        });
      });

      var tm = document.createElement("span");
      tm.className = "msg-time";
      tm.textContent = formatTimeLabel(m.time || "");

      metaRight.appendChild(starBtn);
      metaRight.appendChild(tm);
      meta.appendChild(metaRight);
      var oldPill = existing && existing.querySelector(".msg-meta [data-read-for]");
      var titleHeight = oldPill && !canMarkMessageRead(m)
        ? existing.querySelector(".msg-meta").getBoundingClientRect().height : card.dotBridgeTitleHeight;
      inside.push(part(meta, "meta"));

      var title = document.createElement("div");
      title.className = "msg-title";
      title.textContent = m.title || m.filename || T("chat.untitled");
      inside.push(title);

      if (m.reply_to) {
        var ref = document.createElement("div");
        ref.className = "msg-reply-ref";
        ref.textContent = T("chat.reply_ref", { title: titleByFilename[m.reply_to] || m.reply_to });
        inside.push(ref);
      }

      var preview = letterPreview(m);
      if (preview) {
        var prev = document.createElement("div");
        prev.className = "msg-preview";
        prev.textContent = preview;
        inside.push(prev);
      }

      var noticeText = m.analysis_notice;
      if (digest) {
        // Read (an AI got it, or its button was pressed), the letter has none any more. The open one keeps it until it
        // is closed, as it keeps its buttons: they would move up.
        var drawn = state.actionsOffered;
        if (noticeText || m.pending) drawn.notice = { text: noticeText, lang: DotBridgeI18n.lang() };
        else if (drawn.notice && drawn.notice.lang === DotBridgeI18n.lang()) noticeText = drawn.notice.text;
      }
      if (m.analysis_failed) noticeText = T("chat.analysis_failed");
      if (noticeText) {
        var notice = document.createElement("div");
        notice.className = "msg-format-error";
        notice.textContent = noticeText;
        inside.push(notice);
      }
      if (m.format_error) {
        var errBox = document.createElement("div");
        errBox.className = "msg-format-error";
        errBox.textContent = m.error || T("chat.format_error");
        inside.push(errBox);
      }

      if (digest) inside.push(digest);
      if (sameLetter) patchChildren(card, inside);
      else setChildren(card, inside);
      if (titleHeight) keepTitleRow(card, titleHeight);

      function toggleLetter() {
        var m = card.dotBridgeMessage;  // the latest snapshot's: the card outlives the one it was made from
        var isCurrentlyOpen = state.expandedId === msgKey;
        state.pressedCard = { card: card, top: card.getBoundingClientRect().top };
        state.revealCard = card;
        releaseTitleRows();
        state.focusWarningSha = null;
        if (isCurrentlyOpen) {
          state.expandedId = null;
          state.focusId = null;
          state.lastAppliedFocus = null;
          clearReplyTarget(true);
          renderFeed({ preserveAnim: true });
          if (state.groupId) {
            tellFocus(state.groupId, null);
          }
        } else {
          state.expandedId = msgKey;
          state.focusId = msgKey;
          state.lastAppliedFocus = msgKey;
          activateReplyForMessage(m);
          var focusCall = state.groupId
            ? tellFocus(state.groupId, msgKey)
            : Promise.resolve(null);
          drawOpened(m, focusCall, { preserveAnim: true });
          markMessageSeen(m, true);
          if (m.pending && m.queue_key && !m.format_error && !getMatchingReviewLetter(m)) {
            focusCall.then(function (focused) {
              return ensureReviewSelected(m, focused);
            }).then(function (letter) {
              if (letter && state.expandedId === msgKey) {
                renderFeed({ preserveAnim: true });
              }
            });
          }
        }
      }
      if (!existing) {
        card.addEventListener("click", function (ev) {
          if (ev.target.closest("button, a, input, textarea, select, .star-btn, .read-chip, .pill-read")) return;
          var selection = window.getSelection();
          if (selection && !selection.isCollapsed) return;
          toggleLetter();
        });
        card.addEventListener("keydown", function (ev) {
          if (ev.target !== card || ev.key !== "Enter" || ev.repeat) return;
          ev.preventDefault();
          toggleLetter();
        });
      }

      card.dotBridgeSource = source;
      card.dotBridgeSignature = signature;
      card.dotBridgeKey = key;
      cards.push(card);
    });
    retained.forEach(function (gone) {
      // A change that was approved leaves from above the letters: the next one moves up into its place.
      if (gone.dotBridgeKey !== state.ackedKey) return;
      state.ackedKey = null;
      var next = gone.nextElementSibling;
      while (next && cards.indexOf(next) === -1) next = next.nextElementSibling;
      var top = Math.max(gone.getBoundingClientRect().top, chatFeedEl.getBoundingClientRect().top + 20);
      if (next && !pressed) pressed = { card: next, top: top };
    });
    setChildren(chatFeedEl, cards);
    startUndoTicker();

    chatFeedEl.querySelectorAll(".reply-inline-input[data-reply-for]").forEach(function (inp) {
      var key = inp.getAttribute("data-reply-for");
      if (key && Object.prototype.hasOwnProperty.call(savedReplyInputs, key)) {
        inp.value = savedReplyInputs[key];
        if (focusedReplyFor === key) {
          inp.focus({ preventScroll: true });   // drawn again: the reader may have scrolled away from it
          if (focusedReplySel && typeof inp.setSelectionRange === "function") {
            try {
              inp.setSelectionRange(focusedReplySel.start, focusedReplySel.end);
            } catch (_err) {
              // Ignore selection restore errors
            }
          }
        }
      }
    });

    var stillReading = reading && chatFeedEl.querySelector(openPart);
    if (state.shouldScrollFocus && focusedEl && typeof focusedEl.scrollIntoView === "function") {
      // Its text may still be on its way: once it is there the letter is brought into view as high as it is then.
      state.shouldScrollFocus = Boolean(state.bodyLoading[openedBodyKey()]);
      // 告警卡、以及展开后比消息区还高的信都顶部对齐：居中会把顶上写发件人和标题的那一行滚出显示区。
      var blockPos = (focusedEl.classList.contains("warning-card") ||
        focusedEl.offsetHeight > chatFeedEl.clientHeight) ? "start" : "center";
      focusedEl.scrollIntoView({ block: blockPos, behavior: "smooth" });
      state.scrollToLatest = false;
    } else if (pressed && pressed.card.isConnected) {
      // The letter above it may just have closed.
      chatFeedEl.scrollTop += pressed.card.getBoundingClientRect().top - pressed.top;
      var fell = pressed.keep ? pressed.card.getBoundingClientRect().top - pressed.top : 0;
      if (fell > 0.5) {
        setFeedRoom(feedRoom + fell);
        chatFeedEl.scrollTop += fell;
      }
    } else if (state.scrollToLatest || (wasAtBottom && savedScrollTop > 0)) {
      if (state.data && (state.data.messages || []).length) state.scrollToLatest = false;
      scrollToEnd();
    } else if (stillReading && stillReading.dotBridgeFilename === reading.dotBridgeFilename) {
      // Keep the same line in view even when cards above the letter change height. Setting the place stops a
      // scroll that is under way (revealCard), so only when it did change.
      var shift = stillReading.getBoundingClientRect().top - readingTop;
      if (Math.abs(shift) > 0.5) chatFeedEl.scrollTop += shift;
    } else {
      chatFeedEl.scrollTop = savedScrollTop;
    }
    trimFeedRoom();
    if (state.revealCard && state.revealCard.isConnected) {
      var shown = state.revealCard;
      revealCard(shown);
      // Its text, and what the analysis adds to it, may still be on their way and are brought into view as well.
      if (!state.bodyLoading[openedBodyKey()]) {
        setTimeout(function () { if (state.revealCard === shown) state.revealCard = null; }, 700);
      }
    }
    if (focusedWarnKey) {
      focusWarnControl(focusedWarnKey);
    }
    refocusHandoff();
    updateJumpLatestVisibility();
    scheduleJumpLatestUpdate();
  }

  function hideSendConfirm(restoreFocus) {
    var src = state.pendingDraft && state.pendingDraft.sourceInput;
    state.previewRequest = null;
    state.pendingDraft = null;
    sendConfirmEl.classList.add("is-hidden-el");
    composerEl.classList.remove("is-confirming");
    clearChildren(sendConfirmWarningsEl);
    sendConfirmWarningsEl.classList.add("is-hidden-el");
    if (sendConfirmStatusEl) {
      sendConfirmStatusEl.textContent = "";
      sendConfirmStatusEl.classList.add("is-hidden-el");
    }
    if (restoreFocus && src && typeof src.focus === "function") {
      src.focus();
    }
    scheduleJumpLatestUpdate();
  }

  // The kinds of the backend's local check before sending (send.compose_warnings).
  var WARNING_KIND_KEYS = {
    local_path: "chat.warning_kind_local_path",
    email: "chat.warning_kind_email",
    mention: "chat.warning_kind_mention",
    ai_instruction: "chat.warning_kind_ai_instruction"
  };

  function renderConfirmWarnings(warnings) {
    clearChildren(sendConfirmWarningsEl);
    if (!Array.isArray(warnings) || !warnings.length) {
      sendConfirmWarningsEl.classList.add("is-hidden-el");
      return;
    }
    warnings.forEach(function (w) {
      var item = document.createElement("div");
      item.className = "send-confirm-warning-item";
      var matches = Array.isArray(w.matches) ? w.matches.join(DotBridgeI18n.listSep()) : "";
      var kind = !w.kind ? T("chat.warning_kind_default")
        : Object.prototype.hasOwnProperty.call(WARNING_KIND_KEYS, w.kind) ? T(WARNING_KIND_KEYS[w.kind]) : String(w.kind);
      item.textContent = T("chat.confirm_warning", { kind: kind, matches: matches });
      sendConfirmWarningsEl.appendChild(item);
    });
    sendConfirmWarningsEl.classList.remove("is-hidden-el");
  }

  // The confirmation's title, summary, warnings and status file line, from the pending draft and its preview;
  // drawn again when the language changes (the letter's text below stays as it is).
  function renderSendConfirm() {
    var draft = state.pendingDraft;
    if (!draft) return;
    var preview = draft.preview;
    sendConfirmTitleEl.textContent = T(draft.replyTo ? "chat.confirm_title_reply" : "chat.confirm_title");
    var shownTo = Array.isArray(preview.to) && preview.to.length ? preview.to : draft.recipients;
    var shownType = preview.type || draft.type;
    var shownMention = typeof preview.mention === "boolean" ? preview.mention : Boolean(draft.mention);
    // "Reply to ..." at the end names the type of a reply already.
    var metaParts = draft.replyTitle && shownType === "回复" ? [] : [DotBridgeI18n.wire("letter_type", shownType)];  // i18n: wire
    metaParts.push(T("chat.confirm_to", { who: formatRecipientsSummary(shownTo) }));
    // An @mention is a comment on GitHub once the letter is out: it cannot be taken back then.
    if (shownMention) metaParts.push(T("chat.confirm_mention"), T("chat.send_mention_note"));
    // Chosen by name, a muted member gets the letter but no @ (send._post): said only then.
    var mutedTo = shownMention ? shownTo.filter(isMemberMuted) : [];
    if (mutedTo.length) {
      metaParts.push(T("chat.confirm_muted_no_mention", { names: mutedTo.map(shortDisplayName).join(DotBridgeI18n.listSep()) }));
    }
    if (draft.replyTitle) metaParts.push(T("chat.confirm_reply_to", { title: draft.replyTitle }));
    sendConfirmMetaEl.textContent = metaParts.join(" · ");
    // Who can read the letter: a fixed line for a public repository, and one when that could not be told.
    var exposureKey = preview.exposure === "public" ? "common.exposure_send_public"
      : preview.exposure === "unknown" ? "common.exposure_unknown_line" : "";
    sendConfirmExposureEl.textContent = exposureKey ? T(exposureKey) : "";
    sendConfirmExposureEl.className = "send-confirm-exposure" + (preview.exposure === "public" ? " is-public" : "") +
      (exposureKey ? "" : " is-hidden-el");
    // The group it goes to, by its name and its key: two groups may have names alike.
    var groupName = state.groupId === draft.group && state.data && state.data.label ? state.data.label : draft.group;
    sendConfirmGroupEl.textContent = T("chat.confirm_group", { name: groupName, key: draft.group });
    renderConfirmWarnings(preview.warnings);

    if (sendConfirmStatusEl) {
      if (preview.status_path || preview.status_line) {
        var statusParts = [];
        if (preview.status_path) statusParts.push(preview.status_path);
        if (preview.status_new_text) {
          clearChildren(sendConfirmStatusEl);
          var profile = document.createElement("details");
          var summary = document.createElement("summary");
          summary.textContent = T("chat.status_new_profile", { path: preview.status_path });
          profile.appendChild(summary);
          var profilePreview = document.createElement("pre");
          profilePreview.textContent = preview.status_new_text;
          profile.appendChild(profilePreview);
          sendConfirmStatusEl.appendChild(profile);
        } else {
          if (preview.status_line) statusParts.push(preview.status_line);
          sendConfirmStatusEl.textContent = T("chat.status_update", { detail: statusParts.join(" · ") });
        }
        sendConfirmStatusEl.classList.remove("is-hidden-el");
      } else {
        sendConfirmStatusEl.textContent = "";
        sendConfirmStatusEl.classList.add("is-hidden-el");
      }
    }
  }

  function requestSendConfirm(draftSpec) {
    if (sendingGroups.has(draftSpec.group)) return;
    state.previewRequest = draftSpec;
    setToDropdownOpen(false);
    var subject = typeof draftSpec.subject === "string" ? draftSpec.subject : "";
    window.DotBridgeData.composePreview(
      draftSpec.group,
      draftSpec.recipients,
      draftSpec.type,
      subject,
      draftSpec.text,
      Boolean(draftSpec.mention),
      draftSpec.replyTo || null
    ).then(function (preview) {
      if (state.previewRequest !== draftSpec) return;
      state.previewRequest = null;
      if (!preview || preview.ok === false) {
        showToast((preview && preview.error) || T("chat.preview_failed"));
        return;
      }
      state.pendingDraft = {
        kind: draftSpec.kind,
        group: draftSpec.group,
        recipients: draftSpec.recipients.slice(),
        type: draftSpec.type,
        subject: subject,
        mention: Boolean(draftSpec.mention),
        text: draftSpec.text,
        replyTo: draftSpec.replyTo || null,
        replyTitle: draftSpec.replyTitle || "",
        sourceInput: draftSpec.sourceInput || null,
        replaceId: draftSpec.replaceId || null,
        preview: preview
      };
      renderSendConfirm();

      sendConfirmPreviewEl.textContent = typeof preview.text === "string" && preview.text
        ? preview.text
        : draftSpec.text;
      sendConfirmEl.classList.remove("is-hidden-el");
      sendConfirmPreviewEl.parentNode.scrollTop = 0;
      // The confirmation takes the composer's place: the input and its Send come back with "back to edit". The
      // focus goes to the panel, not to a button, so a stray Enter sends nothing.
      composerEl.classList.add("is-confirming");
      sendConfirmEl.focus({ preventScroll: true });
      scheduleJumpLatestUpdate();
    });
  }

  function openComposerConfirm(ev) {
    if (devicesChat && devicesChat.isActive()) {
      devicesChat.sendMessage();
      return;
    }
    if (!state.groupId) {
      showToast(T("chat.no_group_toast"));
      return;
    }
    var val = composerInputEl.value.trim();
    if (!val) {
      showToast(T("chat.body_required"));
      composerInputEl.focus();
      return;
    }
    if (!state.otherMembers.length && normalizeMembers(state.data && state.data.members).some(function (m) {
      return m.id === state.me && !m.departed;
    })) {
      showToast(T("chat.only_member"));
      return;
    }
    if (!state.selectedRecipients.length) {
      showToast(T("chat.recipients_required"));
      // 这一下点击别再冒泡到“点外面就关”的监听，否则刚打开的收件人列表立刻又被关上。
      if (ev && typeof ev.stopPropagation === "function") ev.stopPropagation();
      setToDropdownOpen(true);
      return;
    }
    var isReplying = Boolean(state.replyTarget && state.replyTarget.filename);
    requestSendConfirm({
      kind: "message",
      group: state.groupId,
      recipients: state.selectedRecipients.slice(),
      type: isReplying ? "回复" : MSG_TYPES[state.typeIdx],  // i18n: wire
      subject: state.editingOutbox && state.editingOutbox.group === state.groupId ? state.editingOutbox.subject : "",
      mention: state.mentionOn,
      text: val,
      replaceId: state.editingOutbox && state.editingOutbox.group === state.groupId ? state.editingOutbox.id : null,
      replyTo: isReplying ? state.replyTarget.filename : null,
      replyTitle: isReplying ? state.replyTarget.title : "",
      sourceInput: composerInputEl
    });
  }

  function confirmSend() {
    if (!state.pendingDraft) return;
    var draft = state.pendingDraft;
    var visit = state.groupVisit;
    var sent = draft.kind === "message" ? JSON.stringify(composerSnapshot()) : null;
    hideSendConfirm(false);
    sendingGroups.add(draft.group);
    renderComposerChrome();
    function settled() {
      sendingGroups.delete(draft.group);
      renderComposerChrome();
    }
    window.DotBridgeData.composeSend(
      draft.group,
      draft.recipients,
      draft.type,
      draft.subject || "",
      draft.text,
      Boolean(draft.mention),
      draft.preview.filename,
      draft.preview.sha256,
      draft.replyTo || null,
      draft.preview.status_sha256 || null,
      draft.replaceId
    ).then(function (res) {
      settled();
      if (res && res.ok === false) {
        showToast(res.error || T(draft.kind === "reply" ? "chat.reply_send_failed" : "chat.send_failed"));
        return;
      }
      if (sent) {
        var active = state.groupId === draft.group && !(devicesChat && devicesChat.isActive());
        var current = active ? composerSnapshot() : composerDrafts.get(draft.group);
        // A later edit (even just a change of recipients) belongs to the next letter.
        if (JSON.stringify(current) === sent) {
          composerDrafts.delete(draft.group);
          if (active) {
            restoreComposer(draft.group);
            syncGroupMembers();
            renderRecipientPicker();
            renderReplyBar();
            if (draft.replyTo) composerInputEl.focus();
          }
        }
      }
      if (visit !== state.groupVisit) return;
      if (res && res.queued) {
        if (draft.kind === "reply") {
          chatFeedEl.querySelectorAll(".reply-inline-input[data-reply-for]").forEach(function (field) {
            if (field.getAttribute("data-reply-for") === draft.replyTo && field.value.trim() === draft.text.trim()) field.value = "";
          });
        }
        showToast(T("chat.send_queued"));
        if (!composerInputEl.value) applyReturnedDraft();
        return;
      }
      if (draft.kind === "reply") {
        if (draft.sourceInput) {
          draft.sourceInput.value = "";
        }
        refreshLocal();
        showToast((res && res.message) || T("chat.reply_added"));
      } else {
        refreshLocal().then(function () {
          scrollToEnd();
          updateJumpLatestVisibility();
        });
        showToast((res && res.message) || T("chat.sent"));
      }
    }, function () {
      settled();
      showToast(T(draft.kind === "reply" ? "chat.reply_send_failed" : "chat.send_failed"));
    });
  }

  function applyInitialOpenParam() {
    if (initialOpenHandled) return;
    initialOpenHandled = true;
    var openParam = window.DotBridgeData.getQueryParam("open");
    if (openParam === "to") {
      setToDropdownOpen(true);
    } else if (openParam === "confirm") {
      if (!composerInputEl.value.trim()) {
        composerInputEl.value = "收到！我会再核对一遍观测记录。";  // i18n: preview
      }
      openComposerConfirm();
    } else if (openParam === "reply-confirm") {
      var msgs = (state.data && state.data.messages) || [];
      var targetMsg = msgs.find(function (m) { return m.filename === "m1"; }) || msgs[0];
      if (targetMsg) {
        state.expandedId = targetMsg.filename;
        state.repliesOpen[targetMsg.filename] = true;
        drawOpened(targetMsg, null, {});
        markMessageSeen(targetMsg, true);
        requestSendConfirm({
          kind: "reply",
          group: state.groupId,
          recipients: resolveReplyRecipients(targetMsg),
          type: "回复",  // i18n: wire
          subject: "",
          mention: state.mentionOn,
          text: "北岸旧水尺的照片也请一并附上。",  // i18n: preview
          replyTo: targetMsg.filename,
          replyTitle: targetMsg.title || targetMsg.filename,
          sourceInput: null
        });
      }
    } else if (openParam === "warning") {
      var warnings = getActiveWarnings();
      var firstWarn = warnings[0];
      if (firstWarn) {
        state.focusWarningSha = firstWarn.sha || null;
        state.focusId = null;
        state.expandedId = null;
        clearReplyTarget(true);
        state.shouldScrollFocus = true;
        var wFiles = Array.isArray(firstWarn.files) ? firstWarn.files : [];
        if (wFiles.length && wFiles[0] && wFiles[0].path) {
          var validWFiles = wFiles.filter(function (f) { return Boolean(f && f.path); });
          if (validWFiles.length > WARNING_GROUP_THRESHOLD) {
            var groups = groupWarningFiles(validWFiles);
            for (var gi = 0; gi < groups.length; gi += 1) {
              var hasFirst = groups[gi].files.some(function (f) { return f.path === wFiles[0].path; });
              if (hasFirst) {
                state.warningGroupOpen[(firstWarn.sha || "") + "/" + groups[gi].key] = true;
                break;
              }
            }
          }
          var openKey = (firstWarn.sha || "") + "/" + wFiles[0].path;
          state.warningFileOpen[openKey] = true;
          loadWarningChange(firstWarn.group || state.groupId, firstWarn.sha || "", wFiles[0].path);
        } else {
          renderFeed();
        }
      }
    }
  }

  function computeChatSignature(chatData, reviewState) {
    if (!chatData) return "";
    var msgs = (chatData.messages || []).map(function (m) {
      return {
        key: m.key || "",
        blob: m.blob || "",
        delivery: [m.outbox_id, m.read_pending, m.send_pending, m.delivery_failed, m.last_error, m.mention_pending,
          m.attempts, m.next_attempt, m.undo_until],
        // What the record says: tried again, retried now, ignored or unread here (status line, badges).
        record: [m.handled ? m.handled.status : null, m.local_unread ? m.local_unread.at : null, Boolean(m.archives)],
        filename: m.filename || "",
        folder: m.folder || "",
        time: m.time || "",
        sender: m.sender || m.from || "",
        display_name: m.display_name || "",
        departed: Boolean(m.departed),
        to: Array.isArray(m.to) ? m.to : [],
        type: m.type || "",
        mention: Boolean(m.mention),
        reply_to: m.reply_to || "",
        title: m.title || "",
        summary: m.summary || "",
        pending: Boolean(m.pending),
        unread: Boolean(m.unread),
        seen: Boolean(m.seen),
        quiet: Boolean(m.quiet),
        // Every handoff record shows on the card: a new one (handed off again) or a handoff file gone redraws it.
        handoffs: (Array.isArray(m.handoffs) ? m.handoffs : []).map(function (r) {
          return [r.id, r.outcome, r.note, r.label, r.rung_at];
        }),
        auto_held: m.auto_held ? [m.auto_held.code, m.auto_held.who] : null,   // why it did not go to the AI by itself
        starred: Boolean(m.starred),
        risk_level: m.risk_level || null,
        suspicious_instructions: m.suspicious_instructions || [],
        handoff_ready: m.handoff_ready,
        analysis_notice: m.analysis_notice,
        analysis_failed: m.analysis_failed,
        key_points: Array.isArray(m.key_points) ? m.key_points : [],
        reply_count: typeof m.reply_count === "number" ? m.reply_count : 0,
        read_by_me: typeof m.read_by_me === "boolean" ? m.read_by_me : null,
        read_by: Array.isArray(m.read_by) ? m.read_by : null,
        readers: Array.isArray(m.readers) ? m.readers : null,
        readers_total: typeof m.readers_total === "number" ? m.readers_total : null,
        muted_readers: Array.isArray(m.muted_readers) ? m.muted_readers : null,
        reply_default: Array.isArray(m.reply_default) ? m.reply_default : null,
        reply_all_default: Array.isArray(m.reply_all_default) ? m.reply_all_default : null,
        format_error: Boolean(m.format_error),
        error: m.error || ""
      };
    });
    var warns = (chatData.warnings || []).map(function (w) {
      return {
        group: w.group || "",
        sha: w.sha || "",
        title: w.title || "",
        first_run: Boolean(w.first_run), review_url: w.review_url, baseline_notice: w.baseline_notice,
        explain_status: w.explain_status || "",
        detail: w.detail || "",
        committers: w.committers || null,
        files: (w.files || []).map(function (f) {
          return {
            path: f.path || "",
            status: f.status || "",
            summary: f.summary || "",
            explain_status: f.explain_status || "",
            committers: f.committers || null,
            name_note: f.name_note || "",
            member_status_note: f.member_status_note || ""
          };
        })
      };
    });
    var members = (chatData.members || []).map(function (mem) {
      if (typeof mem === "string") return mem;
      return (mem.id || "") + ":" + (mem.display_name || "") + ":" + (mem.departed ? "1" : "0") + ":" + (mem.state || "");
    });
    var memberInfoSig = chatData.member_info ? JSON.stringify(chatData.member_info) : "";
    var revLetter = reviewState && reviewState.letter ? {
      key: reviewState.letter.key || "",
      analysis: reviewState.letter.analysis ? {
        risk_level: reviewState.letter.analysis.risk_level || null,
        suspicious_instructions: Array.isArray(reviewState.letter.analysis.suspicious_instructions)
          ? reviewState.letter.analysis.suspicious_instructions
          : []
      } : null
    } : null;
    var revWarnings = (!Array.isArray(chatData.warnings) && reviewState && Array.isArray(reviewState.warnings))
      ? reviewState.warnings.filter(function (w) { return w && w.group === chatData.group; })
      : null;
    return JSON.stringify({
      group: chatData.group || "",
      sha: chatData.sha || "",
      label: chatData.label || "",
      exposure: chatData.exposure || "",   // the title's tags
      muted: chatData.muted === true,
      me: chatData.me || "",
      reason: chatData.reason || "",
      truncated: chatData.truncated || 0,
      members: members,
      member_info: memberInfoSig,
      warnings: warns,
      messages: msgs,
      revLetter: revLetter,
      revWarnings: revWarnings,
      lang: DotBridgeI18n.lang()
    });
  }

  var composerDrafts = new Map();

  function composerSnapshot() {
    return {
      text: composerInputEl.value,
      reply: state.replyTarget,
      beforeReply: state.savedRecipientsBeforeReply,
      recipients: state.loadedGroupId ? state.selectedRecipients.slice() : null,
      mention: state.mentionOn,
      typeIdx: state.typeIdx,
      editing: state.editingOutbox || null
    };
  }

  function restoreComposer(group) {
    var draft = composerDrafts.get(group);
    composerInputEl.value = draft ? draft.text : "";
    state.replyTarget = draft ? draft.reply : null;
    state.savedRecipientsBeforeReply = draft ? draft.beforeReply : null;
    state.editingOutbox = draft ? draft.editing : null;
    state.typeIdx = draft ? draft.typeIdx : MSG_TYPES.length - 1;
    setMention(draft && draft.mention);
    state.loadedGroupId = draft && draft.recipients ? group : null;
    state.selectedRecipients = state.loadedGroupId ? draft.recipients.slice() : [];
  }

  function hasComposerDraft() {
    return composerInputEl.value || state.replyTarget || state.editingOutbox || state.mentionOn ||
      state.typeIdx !== MSG_TYPES.length - 1 ||
      JSON.stringify(state.selectedRecipients) !== JSON.stringify(defaultRecipients().map(function (m) { return m.id; }));
  }

  // A returned draft waits until its own group is shown and the composer is free.
  var returnedDrafts = new Map();
  function applyReturnedDraft() {
    var draft = returnedDrafts.get(state.groupId);
    if (!draft || (devicesChat && devicesChat.isActive())) return;
    var typed = composerInputEl.value.trim();
    if (typed && typed !== (draft.body || "").trim()) return;
    returnedDrafts.delete(state.groupId);
    fillComposer(draft, draft.replaceId);
  }

  function leaveGroup() {
    // Device chats share the composer. Leave the group's confirmation behind.
    state.groupVisit++;
    window.DotBridgeHandoff.leave();
    state.bodyLoading = {};
    if (state.groupId) {
      if (hasComposerDraft()) composerDrafts.set(state.groupId, composerSnapshot());
      else composerDrafts.delete(state.groupId);
    }
    setToDropdownOpen(false);
    setMembersPanelOpen(false);
    hideSendConfirm(false);
    setFeedRoom(0);
  }

  function switchComposerGroup(group) {
    if (state.groupId === group) return;
    if (findDialog.open) findDialog.close();
    leaveGroup();
    restoreComposer(group);
  }

  var devicesChat = window.DotBridgeDevices
    ? (window.DotBridgeRemote ? window.DotBridgeRemote.createChat : window.DotBridgeDevices.createChatController)({
        chatWindowEl: chatWindowEl,
        chatBadgeEl: chatBadgeEl,
        chatTitleEl: chatTitleEl,
        chatMembersEl: deviceChatSubEl,
        chatFeedEl: chatFeedEl,
        composerInputEl: composerInputEl,
        composerSendEl: composerSendEl,
        deviceToChipEl: deviceToChipEl,
        deviceSidebarEl: deviceSidebarEl,
        deviceSidebarListEl: deviceSidebarListEl,
        deviceSidebarAddBtnEl: deviceSidebarAddBtnEl,
        deviceFilterBarEl: deviceFilterBarEl,
        deviceProjectPickerEl: deviceProjectPickerEl,
        deviceProjectBtnEl: deviceProjectBtnEl,
        deviceProjectLabelEl: deviceProjectLabelEl,
        deviceProjectMenuEl: deviceProjectMenuEl,
        deviceLockedNoticeEl: deviceLockedNoticeEl,
        devicePendingFilesEl: devicePendingFilesEl,
        deviceFileInputEl: deviceFileInputEl,
        deviceAttachBtnEl: deviceAttachBtnEl,
        devicePasteCardBtnEl: devicePasteCardBtnEl,
        deviceDropOverlayEl: deviceDropOverlayEl,
        deviceDropIconEl: deviceDropIconEl,
        deviceDropTitleEl: deviceDropTitleEl,
        deviceDropSubEl: deviceDropSubEl,
        deviceFileMenuEl: deviceFileMenuEl,
        remoteToEl: document.getElementById("remote-to"),
        remoteSettingsEl: document.getElementById("remote-settings-btn"),
        remoteSideEl: document.getElementById("remote-side"),
        remoteMenuEl: document.getElementById("remote-menu"),
        onToast: showToast,
        setChildren: setChildren,
        twoStep: twoStep,
        onUpdateJumpLatest: scheduleJumpLatestUpdate,
        renderComposerChrome: renderComposerChrome,
        getLanguage: function () {
          return (window.DotBridgeData && window.DotBridgeData.language) || "zh";
        }
      })
    : null;

  // What is open here is this window's target in the backend too, and a refresh opens what it finds there (a notice, a
  // letter chosen in the sidebar). What a refresh asked for before the backend had noted what was just opened or closed
  // here is out of date: it would close the letter again and bring the one before back. told: how often something was
  // opened or closed here; telling: how many of these the backend has yet to note.
  var told = 0;
  var telling = 0;
  function tellFocus(group, focus) {
    told += 1;
    telling += 1;
    function noted() { telling -= 1; }
    var answer = Promise.resolve(window.DotBridgeData.chatFocus(group, focus));
    answer.then(noted, noted);
    return answer;
  }

  var recentGroups = new Map();
  var refreshVersion = 0;
  function doRefresh(opts) {
    var askedAt = telling ? -1 : told;
    var event = opts && opts.event;
    var groups = event && event.version === refreshVersion + 1 ? event.groups : null;
    var version = event && event.version;
    if (version) refreshVersion = version;
    var overrideDevice = opts && opts.device ? opts.device : null;
    var inDeviceMode = Boolean(devicesChat && devicesChat.isActive());
    if (groups && state.initialized) {
      var relevant = inDeviceMode ? event.kinds.includes("devices") : groups.includes(state.groupId);
      if (!relevant) return Promise.resolve();
    }
    var overrideGroup = opts && opts.group ? opts.group : null;
    var overrideFocus = opts && opts.focus ? opts.focus : null;
    var hasExplicitFocus = Boolean(overrideFocus);

    var targetPromise = overrideDevice
      ? Promise.resolve({ device: overrideDevice, chat_open: true })
      : (overrideGroup
        ? Promise.resolve({ group: overrideGroup, filename: overrideFocus, device: null })
        : window.DotBridgeData.chatTarget());

    return targetPromise.then(function (target) {
      if (!Number.isInteger(version) && target) version = target.version;
      if (target && target.ok === false) {
        showToast(target.error || T("chat.chat_target_failed"));
        return;
      }
      var devicePeer = overrideDevice || (target && target.device) || null;
      if (devicePeer && devicesChat) {
        if (findDialog.open) findDialog.close();
        if (target && typeof target.chat_open === "boolean") state.chatOpenSeen = target.chat_open;
        if (groups && inDeviceMode && devicesChat.activePeerId() === devicePeer && event.kinds.includes("devices")) {
          // A mail-only update never needs to enumerate installed AI tools.
          return devicesChat.refresh(devicePeer);
        }
        var themePromise = window.DotBridgeData.clientTheme
          ? Promise.resolve(window.DotBridgeData.clientTheme()).catch(function () { return null; })
          : Promise.resolve(null);
        var prefPromise = window.DotBridgeData.preferences
          ? Promise.resolve(window.DotBridgeData.preferences()).catch(function () { return null; })
          : Promise.resolve(null);
        return Promise.all([themePromise, prefPromise]).then(function (metaArr) {
          var pref = metaArr[1];
          if (pref && typeof pref.language === "string" && pref.language) {
            DotBridgeI18n.setLang(pref.language);
          }
          if (pref) window.DotBridgeHandoff.useTargets(pref.handoff_targets);
          var qTheme = window.DotBridgeData.getQueryParam("theme");
          if (qTheme === "dark" || qTheme === "light") {
            applyTheme(qTheme);
          } else if (typeof metaArr[0] === "string" && metaArr[0]) {
            applyTheme(metaArr[0]);
          } else if (pref && typeof pref.theme === "string" && pref.theme) {
            applyTheme(pref.theme);
          }
          if (!inDeviceMode && state.groupId) {
            leaveGroup();
            clearChildren(chatFeedEl);
          }
          return devicesChat.refresh(devicePeer).then(function () {
            state.initialized = true;
          });
        });
      }

      var backFromDevice = false;   // the group's composer is shown again: a draft taken back meanwhile goes in
      if (devicesChat && devicesChat.isActive()) {
        devicesChat.exit();
        renderComposerChrome();
        restoreComposer(state.groupId);
        state.lastDataSig = "";
        backFromDevice = true;
      }

      var groupId = target && target.group ? target.group : null;
      // 卡片关上再打开（群没变、数据也没变，不会重画）时，同样回到最新一封；指定了要看的信则不动。
      var reopened = Boolean(target && target.chat_open) && state.chatOpenSeen === false;
      if (target && typeof target.chat_open === "boolean") state.chatOpenSeen = target.chat_open;
      if (reopened && !hasExplicitFocus && !(target.focus || target.filename || target.warning)) {
        state.scrollToLatest = true;
        scrollToEnd();
      }
      var targetFocus = target
        ? (target.focus || target.filename || (target.warning ? "warning:" + target.warning : null))
        : null;

      if (!groupId) {
        switchComposerGroup(null);
        state.groupId = null;
        state.data = null;
        state.lastDataSig = "";
        clearReplyTarget(false);
        renderFeed();
        return;
      }

      var cached = opts && opts.useCache && recentGroups.get(groupId);
      return (cached ? Promise.resolve(cached) : Promise.all([
        window.DotBridgeData.chat(groupId, groups, version),
        window.DotBridgeData.hasBackend() ? null : window.DotBridgeData.clientTheme(),
        window.DotBridgeData.getState(version)
      ])).then(function (results) {
        var chatData = results[0];
        var themeVal = (chatData && chatData.theme) || results[1];
        var reviewState = results[2];

        if (!chatData) return;
        if (chatData.ok === false) {
          var nothingRead = state.groupId !== groupId || Boolean(state.data && state.data.load_failed);
          if (nothingRead) {
            switchComposerGroup(groupId);
            state.groupId = groupId;
            state.data = {
              group: groupId,
              label: (target && target.label) || groupId,
              members: [],
              messages: [],
              load_failed: true,
              load_error: typeof chatData.error === "string" ? chatData.error.trim() : ""
            };
            state.scrollToLatest = true;
            state.reviewState = null;
            state.lastDataSig = "";
            renderFeed();
          } else {
            showToast(chatData.error || T("chat.chat_load_failed"));
          }
          return;
        }

        var qTheme = window.DotBridgeData.getQueryParam("theme");
        if (qTheme === "dark" || qTheme === "light") {
          applyTheme(qTheme);
        } else if (typeof themeVal === "string" && themeVal) {
          applyTheme(themeVal);
        }
        if (!cached && window.DotBridgeData.hasBackend() && reviewState && typeof reviewState.language === "string" &&
            reviewState.language !== DotBridgeI18n.lang()) {
          // The sidebar may have switched the language since this page connected. A cached state is older than
          // the language in use, so it never moves it back.
          DotBridgeI18n.setLang(reviewState.language);
        }
        // The default handoff target, changed in either window: the open letter's button says it (not from a cached
        // state, which may be older than what is saved).
        if (!cached && reviewState) window.DotBridgeHandoff.useTargets(reviewState.handoff_targets);

        var prevGroup = state.groupId;
        var nextGroup = chatData.group || groupId;
        var groupChanged = prevGroup !== nextGroup;
        var nextReviewState = reviewState && reviewState.ok !== false ? reviewState : null;
        var nextSig = computeChatSignature(chatData, nextReviewState);

        var outOfDate = askedAt !== told && !groupChanged;   // tellFocus
        var incomingFocus = overrideFocus || (outOfDate ? null : chatData.focus || targetFocus) || null;
        var parsedFocus = parseFocusValue(incomingFocus);
        var focusDidChange = false;
        if (parsedFocus.kind === "warning") {
          focusDidChange = hasExplicitFocus || parsedFocus.raw !== state.lastAppliedFocus || groupChanged;
        } else if (parsedFocus.kind === "letter") {
          focusDidChange = hasExplicitFocus || parsedFocus.raw !== state.lastAppliedFocus || groupChanged;
        } else if (!state.initialized && !window.DotBridgeData.hasBackend()) {
          focusDidChange = true;
        }

        recentGroups.delete(groupId);
        recentGroups.set(groupId, results);
        if (recentGroups.size > 3) recentGroups.delete(recentGroups.keys().next().value);

        if (!groupChanged && !focusDidChange && state.initialized && nextSig === state.lastDataSig) {
          if (!(opts && opts.useCache) && state.expandedId) {
            markMessageSeen(findMessageByFilename(state.expandedId));
          }
          return;
        }

        switchComposerGroup(nextGroup);
        state.groupId = nextGroup;

        if (groupChanged) {
          state.scrollToLatest = true;
          state.focusId = null;
          state.focusWarningSha = null;
          state.expandedId = null;
          state.lastAppliedFocus = null;
          state.fullBodyOpen = {};
          state.actionsOfferedFor = null;   // a letter of the same name is another one: renderFeed starts anew with it
          state.repliesOpen = {};
          state.recordsOpen = {};
          state.warningFileOpen = {};
          state.warningGroupOpen = {};
          state.warningChangeCache = {};
          state.warningChangeLoading = {};
          state.warningAckBusy = {};
          state.seenCalled = {};
          state.markReadBusy = {};
          state.ackedKey = null;
        }

        state.me = chatData.me || "";

        state.reviewState = nextReviewState;
        state.data = chatData;
        state.lastDataSig = nextSig;
        Object.keys(state.markReadBusy).forEach(function (key) {
          if (state.markReadBusy[key] === "done") delete state.markReadBusy[key];
        });

        syncGroupMembers();
        if (groupChanged || backFromDevice) applyReturnedDraft();
        var keepDraft = (groupChanged || backFromDevice || !state.replyTarget) ? hasComposerDraft()
          : Boolean(composerInputEl.value || state.editingOutbox);
        if (state.replyTarget && !findMessageByFilename(state.replyTarget.filename)) {
          // A missing original turns the reply into a new letter with the same audience.
          clearReplyTarget(false);
        }

        var prevExpanded = state.expandedId;
        if (parsedFocus.kind === "warning") {
          if (focusDidChange) {
            state.focusWarningSha = parsedFocus.sha;
            state.focusId = null;
            if (state.expandedId !== null) {
              state.expandedId = null;
              if (!keepDraft) clearReplyTarget(true);
            }
            state.lastAppliedFocus = parsedFocus.raw;
            state.shouldScrollFocus = true;
          }
        } else if (parsedFocus.kind === "letter") {
          if (focusDidChange) {
            state.focusWarningSha = null;
            state.focusId = parsedFocus.filename;
            state.expandedId = parsedFocus.filename;
            state.lastAppliedFocus = parsedFocus.raw;
            state.shouldScrollFocus = true;
            if (prevExpanded !== parsedFocus.filename && !keepDraft) {
              var focusMsg = findMessageByFilename(parsedFocus.filename);
              if (focusMsg) {
                activateReplyForMessage(focusMsg);
              }
            }
          }
        } else if (!state.initialized && !window.DotBridgeData.hasBackend()) {
          var msgs = chatData.messages || [];
          var defaultMsg = msgs.find(function (m) { return m.filename === "m1"; });
          if (defaultMsg) {
            state.expandedId = defaultMsg.filename;
            state.lastAppliedFocus = defaultMsg.filename;
            activateReplyForMessage(defaultMsg);
          }
        }

        var expanded = findMessageByFilename(state.expandedId);
        if (state.expandedId && !expanded) {
          state.expandedId = null;
          state.focusId = null;
          state.shouldScrollFocus = false;
        }
        var sha = chatData.sha || null;
        var revisionChanged = groupChanged || sha !== state.loadedSha;
        state.loadedSha = sha;
        var openKey = expanded && bodyIsOpen(expanded) && bodyCacheKey(expanded);
        if (revisionChanged) {
          // Only retain the open text if its blob still matches the new scan.
          var cachedBody = openKey && state.bodyCache[openKey];
          state.bodyCache = cachedBody ? { [openKey]: cachedBody } : {};
          state.bodyLoading = {};
          state.seenCalled = {};
        }

        var wasInitialized = state.initialized;
        state.initialized = true;
        var draw = { preserveAnim: wasInitialized && !groupChanged && !focusDidChange };
        if (expanded && prevExpanded !== expanded.filename) {
          drawOpened(expanded, null, draw);
        } else if (openKey && !state.bodyCache[openKey]) {
          // Leave the old card in place until the replacement text is ready.
          loadFullBody(expanded, null, null);
        } else {
          renderFeed(draw);
        }
        if (!(opts && opts.useCache) && state.expandedId) {
          markMessageSeen(findMessageByFilename(state.expandedId));
        }
        applyInitialOpenParam();
      });
    });
  }

  var refreshQueued = window.DotBridgeData.createRefresher(doRefresh);

  function refresh(keepContent) {
    return refreshQueued({ fromExternal: true, keepContent: keepContent === true, event: keepContent });
  }

  function refreshLocal() {
    return refreshQueued({ fromExternal: false });
  }

  function focusMessage(groupId, filename) {
    return refreshQueued({
      fromExternal: true,
      group: groupId || null,
      focus: filename || null
    });
  }

  // The window buttons at the right end of the head, as in the sidebar's top bar. Minimize sends only this
  // card to the taskbar or the Dock; what opens it from the sidebar brings it back.
  var minimizeBtnEl = document.getElementById("chat-minimize-btn");
  var closeBtnEl = document.getElementById("close-chat-btn");
  var WINDOW_STRINGS = {
    zh: {
      minimize: "最小化聊天卡片",
      close: "关闭聊天卡片",
      minimize_failed: "最小化失败",
      close_failed: "关闭群聊失败",
      close_requested: "已请求关闭群聊窗口"
    },
    en: {
      minimize: "Minimize chat card",
      close: "Close chat card",
      minimize_failed: "Could not minimize the chat card",
      close_failed: "Could not close the chat card",
      close_requested: "Asked to close the chat card"
    },
    ja: {
      minimize: "チャットカードを最小化",
      close: "チャットカードを閉じる",
      minimize_failed: "チャットカードを最小化できませんでした",
      close_failed: "チャットカードを閉じられませんでした",
      close_requested: "チャットカードを閉じるよう要求しました"
    }
  };

  function WS(key) {
    return (WINDOW_STRINGS[window.DotBridgeData.language] || WINDOW_STRINGS.zh)[key];
  }

  function renderWindowButtons() {
    [[minimizeBtnEl, "minimize"], [closeBtnEl, "close"]].forEach(function (pair) {
      if (!pair[0]) return;
      pair[0].setAttribute("aria-label", WS(pair[1]));
      pair[0].title = WS(pair[1]);
    });
  }

  renderWindowButtons();
  window.DotBridgeData.onConnectFailed(function () {
    notConnected = true;
    renderComposerChrome();
  });
  // The card's part of a language change; the feed follows through the language in its signature.
  DotBridgeI18n.onChange(renderWindowButtons);

  // The group chat's controls outside the feed, relabelled in place. Under a device chat they stay hidden
  // underneath it, and devices.js writes the composer itself.
  function renderCardChrome() {
    renderTypeChips();
    renderPendingFilter();
    relabelRecipientPicker();
    renderComposerChrome();
  }

  // The head before the first chat target has been drawn.
  function renderIdleHead() {
    chatTitleEl.textContent = T("chat.title_default");
    document.title = T("chat.page_title");
  }

  // A language change redraws the card in place: the head, the composer, the letters and an open send
  // confirmation, and asks the backend again for the open warning files. What was typed, the selection and the
  // caret stay (renderFeed keeps the inline replies).
  DotBridgeI18n.onChange(function () {
    renderCardChrome();
    reloadOpenWarningChanges();
    if (devicesChat && devicesChat.isActive()) return;
    if (!feedDrawn) {
      renderIdleHead();
      return;
    }
    renderFeed({ preserveAnim: true });
    if (state.pendingDraft) renderSendConfirm();
  });

  if (minimizeBtnEl) {
    minimizeBtnEl.addEventListener("click", function () {
      window.DotBridgeData.minimizeChat().then(function (res) {
        if (!res || res.ok === false) showToast((res && res.error) || WS("minimize_failed"));
      });
    });
  }

  document.getElementById("close-chat-btn").addEventListener("click", function () {
    window.DotBridgeV2.dismiss();
    window.DotBridgeData.closeChat().then(function (res) {
      if (res && res.ok === false) {
        showToast(res.error || WS("close_failed"));
        return;
      }
      if (!window.DotBridgeData.hasBackend()) {
        showToast(WS("close_requested"));  // a preview page: no window to close
      }
    });
  });

  document.querySelectorAll("[data-filter]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      if (state.filterMode === btn.getAttribute("data-filter")) return;
      document.querySelectorAll("[data-filter]").forEach(function (b) {
        b.classList.remove("is-active");
      });
      btn.classList.add("is-active");
      state.filterMode = btn.getAttribute("data-filter");
      releaseTitleRows();
      renderFeed({ preserveAnim: true });
    });
  });

  function setMention(on) {
    state.mentionOn = Boolean(on);
    chipMentionEl.classList.toggle("is-on", state.mentionOn);
    chipMentionEl.setAttribute("aria-pressed", String(state.mentionOn));
  }

  chipMentionEl.addEventListener("click", function () {
    setMention(!state.mentionOn);
    invalidateComposerDraft();
  });

  chipToEl.addEventListener("click", function (ev) {
    ev.stopPropagation();
    setToDropdownOpen(!state.toDropdownOpen);
  });

  if (chatMembersEl && membersPanelEl) {
    // 成员行和面板在标题栏的拖动区里。拖动区已把按钮和弹出面板算作不拖（mock.js 的 bindWindowDrag）；
    // 按下时也不往外传，免得外层别的按下处理把它当成按在标题栏上。
    [chatMembersEl, membersPanelEl].forEach(function (el) {
      el.addEventListener("mousedown", function (ev) { ev.stopPropagation(); });
    });
    chatMembersEl.addEventListener("click", function (ev) {
      ev.stopPropagation();
      if (state.toDropdownOpen) setToDropdownOpen(false);
      setMembersPanelOpen(!membersPanelOpen);
    });
    membersPanelEl.addEventListener("click", function (ev) { ev.stopPropagation(); });
    // 捕获阶段听：点在会截住冒泡的控件上（例如“发给”小框）也关面板，不和别的弹层同时开着。
    document.addEventListener("click", function (ev) {
      if (membersPanelOpen && !chatMembersEl.contains(ev.target) && !membersPanelEl.contains(ev.target)) {
        setMembersPanelOpen(false);
      }
    }, true);
    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape" && membersPanelOpen) setMembersPanelOpen(false);
    });
  }

  toSelectAllEl.addEventListener("click", function (ev) {
    ev.stopPropagation();
    if (isAllRecipientsSelected()) {
      state.selectedRecipients = [];
    } else {
      state.selectedRecipients = defaultRecipients().map(function (m) { return m.id; });
    }
    invalidateComposerDraft();
    renderRecipientPicker();
  });

  document.addEventListener("click", function (ev) {
    if (state.toDropdownOpen && !toPickerEl.contains(ev.target)) {
      setToDropdownOpen(false);
    }
  });

  renderCardChrome();
  renderIdleHead();

  if (replyBarCloseEl) {
    replyBarCloseEl.addEventListener("click", function () {
      clearReplyTarget(true);
    });
  }

  composerInputEl.addEventListener("input", function () {
    if (!(devicesChat && devicesChat.isActive())) {
      invalidateComposerDraft();
      if (!composerInputEl.value) applyReturnedDraft();
    }
  });

  composerInputEl.addEventListener("keydown", function (ev) {
    if ((ev.ctrlKey || ev.metaKey) && ev.key === "Enter" && devicesChat && devicesChat.isActive()) {
      ev.preventDefault();
      if (!ev.repeat && !ev.isComposing) devicesChat.sendMessage();
    }
  });

  document.getElementById("composer-send").addEventListener("click", openComposerConfirm);
  sendCancelBtnEl.addEventListener("click", function () {
    if (!(devicesChat && devicesChat.isActive())) hideSendConfirm(true);
  });
  sendConfirmBtnEl.addEventListener("click", function () {
    if (!(devicesChat && devicesChat.isActive())) confirmSend();
  });

  var findDialog = document.getElementById("chat-find");
  var query = document.getElementById("find-query");
  var filters = document.getElementById("find-filters");
  var typeFilter = document.getElementById("find-type");
  var results = document.getElementById("find-results");
  var findStatus = document.getElementById("find-status");
  var findVersion = 0;
  var findTimer;
  var groupList = null;

  async function visit(row) {
    var changed = row.group !== state.groupId;
    findDialog.close();
    if (changed) {
      // Passing a filename to chatFocus would select a review item.
      var target = await tellFocus(row.group, null);
      if (!target.ok) return showToast(target.error || T("chat.ux_stale"));
      await refreshLocal();
      if (row.group !== state.groupId) return showToast(T("chat.ux_stale"));
    }
    if (!row.filename) return;
    if (!state.data || !Array.isArray(state.data.messages) || row.commit !== state.loadedSha) return showToast(T("chat.ux_stale"));
    if (state.filterMode !== "all") document.querySelector('[data-filter="all"]').click();
    var message = state.data.messages.find(function (m) {
      return m.filename === row.filename && m.folder === row.folder && !m.local_body;
    });
    if (!message) return showToast(T("chat.ux_unavailable"));
    state.focusWarningSha = null;
    state.focusId = message.filename;
    state.shouldScrollFocus = true;
    state.scrollToLatest = false;
    renderFeed({ preserveAnim: true });
  }

  function showResults(rows) {
    results.replaceChildren();
    findStatus.textContent = rows.length ? T("chat.ux_results") + " · " + rows.length : T("chat.ux_empty");
    var offset = 0;
    function page() {
      rows.slice(offset, offset + 60).forEach(function (row) {
        var button = document.createElement("button");
        button.type = "button";
        button.className = "find-result";
        var heading = document.createElement("strong");
        heading.textContent = row.label && row.label !== row.group ? row.label + " · " + row.group : row.group;
        button.appendChild(heading);
        if (row.filename) {
          var meta = document.createElement("span");
          meta.textContent = [row.sender, DotBridgeI18n.wire("letter_type", row.type), row.time.slice(0, 16).replace("T", " ")].join(" · ");
          var line = document.createElement("div");
          line.textContent = row.summary || row.title;
          button.append(meta, line);
        }
        button.addEventListener("click", function () { visit(row); });
        results.appendChild(button);
      });
      offset += 60;
      if (offset < rows.length) {
        var more = document.createElement("button");
        more.type = "button";
        more.className = "btn-soft";
        more.textContent = T("chat.ux_more");
        more.onclick = function () { more.remove(); page(); };
        results.appendChild(more);
      }
    }
    page();
  }

  function updateFind() {
    var version = ++findVersion;
    clearTimeout(findTimer);
    results.replaceChildren();
    var text = query.value.trim();
    findStatus.textContent = "";
    if (groupList) {
      var term = text.normalize("NFKC").toLowerCase();
      showResults(groupList.filter(function (row) {
        return [row.label, row.group].join(" ").normalize("NFKC").toLowerCase().includes(term);
      }));
      return;
    }
    if (!text) return;
    var options = {
      sender: document.getElementById("find-sender").value.trim(),
      letter_type: typeFilter.value,
      date_from: document.getElementById("find-from").value,
      date_to: document.getElementById("find-until").value
    };
    if (options.date_to && options.date_to < options.date_from) {
      findStatus.textContent = T("chat.ux_range");
      return;
    }
    var all = Boolean(document.getElementById("find-all").checked);
    findStatus.textContent = T("chat.ux_busy");
    findTimer = setTimeout(async function () {
      var res = await window.DotBridgeData.searchMessages(state.groupId, state.loadedSha, text, options, all);
      if (version !== findVersion || !findDialog.open) return;
      if (res.code === "ok") showResults(res.matches);
      else findStatus.textContent = res.code === "stale" ? T("chat.ux_stale") : res.error || T("chat.ux_stale");
    }, 160);
  }

  async function openFind(groups) {
    setMembersPanelOpen(false);
    setToDropdownOpen(false);
    clearTimeout(findTimer);
    findVersion++;
    groupList = groups ? [] : null;
    filters.hidden = groups;
    document.getElementById("find-heading").textContent = T(groups ? "chat.ux_groups" : "chat.ux_body");
    query.placeholder = T(groups ? "chat.ux_filter" : "chat.ux_body");
    query.value = "";
    results.replaceChildren();
    findStatus.textContent = "";
    typeFilter.replaceChildren();
    ["", ...MSG_TYPES, "回复"].forEach(function (kind) {  // i18n: wire
      var option = document.createElement("option");
      option.value = kind;
      option.textContent = kind ? DotBridgeI18n.wire("letter_type", kind) : T("chat.filter_all");
      typeFilter.appendChild(option);
    });
    filters.querySelectorAll("input").forEach(function (input) {
      if (input.type === "checkbox") input.checked = false;
      else input.value = "";
    });
    if (!findDialog.open) findDialog.showModal();
    query.focus();
    if (groups) {
      var pending = groupList;
      var rows = await window.DotBridgeData.clientGroups();
      if (groupList !== pending || !findDialog.open) return;
      if (!Array.isArray(rows)) {
        findStatus.textContent = T("chat.ux_stale");
        return;
      }
      groupList = rows;
      updateFind();
    }
  }

  findDialog.addEventListener("input", updateFind);
  findDialog.addEventListener("close", function () { clearTimeout(findTimer); findVersion++; });
  document.getElementById("find-close").onclick = function () { findDialog.close(); };
  document.getElementById("search-chat").onclick = function () { openFind(false); };
  document.getElementById("switch-group").onclick = function () { openFind(true); };

  function handleGroupShortcut(ev) {
    if (composing || ev.isComposing || ev.keyCode === 229) {
      // Avoid an implicit button click while accepting an IME candidate.
      if (ev.key === "Enter" && ev.target && ev.target.tagName === "BUTTON") ev.preventDefault();
      return;
    }
    if (ev.defaultPrevented) return;
    var key = (ev.key || "").toLowerCase();
    if ((ev.ctrlKey || ev.metaKey) && !ev.altKey && !ev.shiftKey) {
      if (key === "k" || key === "f") {
        ev.preventDefault();
        if (!ev.repeat) openFind(key === "k");
        return;
      }
      if (key === "enter" && !findDialog.open) {
        ev.preventDefault();
        if (!ev.repeat && !state.previewRequest && !composerSendEl.disabled &&
            sendConfirmEl.classList.contains("is-hidden-el")) openComposerConfirm(ev);
        return;
      }
    }
    if (findDialog.open && key === "enter" && ev.target === query && results.firstChild && !ev.repeat) {
      ev.preventDefault();
      results.firstChild.click();
    }
  }

  var composing = false;
  document.addEventListener("compositionstart", function () { composing = true; });
  document.addEventListener("compositionend", function () { composing = false; });
  DotBridgeI18n.onChange(function () {
    if (findDialog.open) findDialog.close();
  });

  document.addEventListener("keydown", function (ev) {
    if (!(devicesChat && devicesChat.isActive())) handleGroupShortcut(ev);
    if (findDialog.open || ev.defaultPrevented || composing || ev.isComposing) return;
    if (ev.key === "Escape") {
      if (devicesChat && typeof devicesChat.closeProjectMenu === "function" && devicesChat.closeProjectMenu()) {
        ev.preventDefault();
      } else if (devicesChat && typeof devicesChat.closeFileMenu === "function" && devicesChat.closeFileMenu()) {
        ev.preventDefault();
      } else if (devicesChat && devicesChat.isModalOpen()) {
        ev.preventDefault();
        devicesChat.closeModal();
      } else if (state.toDropdownOpen) {
        setToDropdownOpen(false);
      } else if (!sendConfirmEl.classList.contains("is-hidden-el")) {
        hideSendConfirm(true);
      }
    }
  });

  if (jumpLatestBtnEl) {
    var jumpLatestShieldTimer = 0;
    // 点箭头会收起回复栏，消息区变高、箭头下移；屏蔽期内连点的下一下会落进消息区。
    // 在捕获阶段拦下，免得误选下面的卡片。
    chatFeedEl.addEventListener("click", function (ev) {
      if (!jumpLatestBtnEl.classList.contains("is-shielding")) return;
      ev.stopPropagation();
      ev.preventDefault();
    }, true);
    jumpLatestBtnEl.addEventListener("click", function (ev) {
      ev.stopPropagation();
      // 箭头的点击不再冒泡到 document，要自己关掉收件人列表。
      if (state.toDropdownOpen) setToDropdownOpen(false);
      // 按钮淡出时仍挡住点击，免得连点的第二下落到下面的卡片上，把选中的待审信换掉。
      jumpLatestBtnEl.classList.add("is-shielding");
      state.revealCard = null;
      clearTimeout(jumpLatestShieldTimer);
      jumpLatestShieldTimer = setTimeout(function () {
        jumpLatestBtnEl.classList.remove("is-shielding");
      }, 500);
      // 回到最新消息 = 不再看选中的那封：取消选中（卡片蓝框、回复栏、侧边栏高亮）。
      if (!(devicesChat && devicesChat.isActive()) && (state.focusId || state.expandedId || state.focusWarningSha)) {
        state.expandedId = null;
        state.focusId = null;
        state.focusWarningSha = null;
        state.lastAppliedFocus = null;
        state.shouldScrollFocus = false;
        clearReplyTarget(true);
        renderFeed({ preserveAnim: true });
        if (state.groupId) {
          tellFocus(state.groupId, null);
        }
      }
      scrollToEnd();
      updateJumpLatestVisibility();
    });
  }

  chatFeedEl.addEventListener("scroll", function () {
    trimFeedRoom();
    scheduleJumpLatestUpdate();
  }, { passive: true });
  // The reader scrolls: a letter whose text is still on its way is not brought into view again.
  ["wheel", "touchmove", "mousedown", "keydown"].forEach(function (type) {
    chatFeedEl.addEventListener(type, function () {
      state.revealCard = null;
      state.shouldScrollFocus = false;
    }, { passive: true, capture: true });
  });
  window.addEventListener("resize", scheduleJumpLatestUpdate);

  window.addEventListener("storage", function (ev) {
    if (!window.DotBridgeData.hasBackend() && ev && ev.key === "dotbridge_v2_theme" && ev.newValue) {
      try {
        applyTheme(JSON.parse(ev.newValue));
      } catch (_err) {
        // Ignore malformed storage values
      }
    }
    if (!window.DotBridgeData.hasBackend() && ev && ev.key === "dotbridge_v2_language" && ev.newValue) {
      try {
        DotBridgeI18n.setLang(JSON.parse(ev.newValue));
        if (!(devicesChat && devicesChat.isActive())) refresh();  // sample texts follow the language: fetch again
      } catch (_err) {
        // Ignore malformed storage values
      }
    }
    if (window.DotBridgeData.isPreview() && ev && ev.key === window.DotBridgeData.DEVICE_TARGET_KEY) {
      refresh();
    }
  });

  window.DotBridgeData.bindWindowDrag(document.getElementById("chat-head"), "chat");

  window.DotBridgeV2 = {
    refresh: refresh,
    focus: focusMessage,
    canSwitchForMail: function () {
      // Inline replies live in the open letter, outside the per-group composer.
      var inlineDraft = Array.prototype.some.call(chatFeedEl.querySelectorAll(".reply-inline-input"),
        function (field) { return Boolean(field.value); });
      return !inlineDraft && !state.previewRequest && !sendingGroups.has(state.groupId) &&
        !window.DotBridgeHandoff.isBusy() &&
        !(devicesChat && devicesChat.isActive() && devicesChat.isBusy());
    },
    // The window was closed: an open confirmation is a no. What has been confirmed goes on.
    dismiss: function () {
      window.DotBridgeHandoff.leave();
      if (findDialog.open) findDialog.close();
      if (devicesChat && devicesChat.isModalOpen()) devicesChat.closeModal();
    },
    ready: window.DotBridgeData.startCard(function () {
      notConnected = false;
      renderComposerChrome();
      renderWindowButtons();  // in the language the backend gave when the page connected
      return refresh();
    }),
    prepare: function (target) {
      if (target.device && devicesChat) {
        return refreshQueued({ device: target.device, fromExternal: true })
          .then(function () { return devicesChat.activePeerId() === target.device; });
      }
      var focus = target.filename || (target.warning ? "warning:" + target.warning : null);
      if (!(devicesChat && devicesChat.isActive()) && state.groupId === target.group && !focus) return Promise.resolve(true);
      return refreshQueued({group: target.group, focus: focus, useCache: true, fromExternal: true})
        .then(function () { return state.groupId === target.group; });
    }
  };

  window.DotBridgeData.applyInitialChrome();
})();
