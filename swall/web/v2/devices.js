/* Dot Bridge v2: Remote Sessions (drawer section, device chat mode, and preview/confirm modals).
 * All device names, bodies, notes, warnings, notices, and analysis fields are
 * untrusted text and must be rendered with textContent only. */
(function () {
  "use strict";



  var STRINGS = {
    zh: {
      section_title: "远程会话",
      enable_btn: "开启",
      local_tag: "本机",
      menu_aria: "远程会话操作菜单",
      menu_add: "添加设备",
      menu_manage: "管理设备",
      collapse_aria: "展开或收起远程会话",
      approve_btn: "允许",
      reject_btn: "拒绝",
      waiting_title: "连接请求已发送",
      reconnect_btn: "重新连接",
      status_expired: "连接请求已超过 24 小时，请重新连接。",
      activity_just_now: "刚刚",
      activity_min: "{n} 分钟前",
      activity_hour: "{n} 小时前",
      activity_day: "{n} 天前",
      activity_none: "尚无活动记录",
      composer_locked_placeholder: "当前状态已暂停发送消息",
      send_btn: "发送",
      empty_feed_title: "与「{name}」开始互传",
      handoff_wait_analysis: "等待分析完成",
      handoff_already_read: "已读",
      delivery_pending: "发送中",
      delivery_failed: "发送失败",
      delivery_read: "已读",
      delivery_sent_unread: "已发送 · 未读",
      receipt_pending: "已读 · 同步中",
      receipt_failed: "回执同步失败",
      unread_badge: "未读",
      analysis_error_title: "AI 分析暂不可用",
      analysis_manual_badge: "待人工审核",
      risk_low: "AI 判断 · 低风险",
      risk_high: "高风险",
      risk_unknown: "风险未知",
      send_empty_err: "请输入消息正文",
      cancel: "取消",
      close: "关闭",
      confirm_btn: "确认",
      op_failed: "操作失败，请重试",
      enable_title: "开启「远程会话」",
      discover_repo_label: "设备仓库",
      discover_join_btn: "连接这台电脑",
      discover_or_new: "新建独立设备仓库",
      enable_repo_label: "私有仓库名称（可选）",
      enable_repo_hint: "留空使用默认名称：{repo}。已有同名仓库不会被覆盖。",
      enable_preview_note: "确认后将在你的 GitHub 账号下新建私有仓库并写入以下初始化文件。",
      kv_account: "GitHub 账号",
      kv_repo: "仓库",
      kv_private: "仓库类型",
      kv_private_yes: "私有仓库",
      kv_private_no: "公开仓库",
      kv_visibility: "可见范围",
      kv_files: "写入文件",
      kv_device_name: "设备名称",
      kv_system: "系统",
      kv_code: "6 位配对码",
      kv_old_name: "原名称",
      kv_new_name: "新名称",
      kv_sender: "发送设备",
      join_title: "重新连接这台电脑",
      join_preview_title: "连接这台电脑",
      join_preview_note: "发送连接请求后，两台电脑将显示同一个 6 位配对码。",
      join_existing_devices: "已有设备",
      join_sending: "正在发送连接请求…",
      connected: "已连接，可以互发消息了",
      reset_old_devices: "以下旧设备将全部失效",
      add_title: "添加另一台电脑",
      add_intro: "按照以下步骤把你的另一台电脑加入「远程会话」：",
      manage_title: "管理设备",
      stop_title: "不再使用？如何停用并删除设备仓库",
      stop_why: "Dot Bridge 不会替你删除仓库，这样就不必向 GitHub 申请删除仓库的权限。",
      rename_btn: "改名",
      remove_btn: "移除",
      rename_title: "修改设备名称",
      name_invalid: "请填写 1 至 40 个可显示字符",
      peer_offline_feed: "设备当前未处于可用状态，无法加载或发送消息。"
    },
    en: {
      section_title: "Remote Sessions",
      enable_btn: "Enable",
      local_tag: "This device",
      menu_aria: "Remote Sessions menu",
      menu_add: "Add device",
      menu_manage: "Manage devices",
      collapse_aria: "Toggle Remote Sessions section",
      approve_btn: "Allow",
      reject_btn: "Reject",
      waiting_title: "Connection request sent",
      reconnect_btn: "Reconnect",
      status_expired: "The connection request expired after 24 hours. Please reconnect.",
      activity_just_now: "just now",
      activity_min: "{n}m ago",
      activity_hour: "{n}h ago",
      activity_day: "{n}d ago",
      activity_none: "No activity yet",
      composer_locked_placeholder: "Sending is disabled in the current state",
      send_btn: "Send",
      empty_feed_title: "Start messaging {name}",
      handoff_wait_analysis: "Waiting for analysis",
      handoff_already_read: "Read",
      delivery_pending: "Sending",
      delivery_failed: "Failed",
      delivery_read: "Read",
      delivery_sent_unread: "Sent · Unread",
      receipt_pending: "Read · Syncing",
      receipt_failed: "Receipt failed",
      unread_badge: "Unread",
      analysis_error_title: "AI analysis unavailable",
      analysis_manual_badge: "Manual review",
      risk_low: "AI check · Low risk",
      risk_high: "High risk",
      risk_unknown: "Unknown risk",
      send_empty_err: "Enter a message first",
      cancel: "Cancel",
      close: "Close",
      confirm_btn: "Confirm",
      op_failed: "Operation failed. Please try again.",
      enable_title: "Enable Remote Sessions",
      discover_repo_label: "Device repository",
      discover_join_btn: "Connect this computer",
      discover_or_new: "Create a new device repository",
      enable_repo_label: "Private repository name (optional)",
      enable_repo_hint: "Leave blank for default: {repo}. Existing repositories will not be overwritten.",
      enable_preview_note: "Dot Bridge will create a private repository under your GitHub account and write these initial files.",
      kv_account: "GitHub account",
      kv_repo: "Repository",
      kv_private: "Privacy",
      kv_private_yes: "Private",
      kv_private_no: "Public",
      kv_visibility: "Visibility",
      kv_files: "Files to write",
      kv_device_name: "Device name",
      kv_system: "System",
      kv_code: "Pairing code",
      kv_old_name: "Current name",
      kv_new_name: "New name",
      kv_sender: "Sender device",
      join_title: "Reconnect this computer",
      join_preview_title: "Connect this computer",
      join_preview_note: "After you send the request, both computers will show a six-digit pairing code.",
      join_existing_devices: "Existing devices",
      join_sending: "Sending connection request…",
      connected: "Connected. You can send messages now.",
      reset_old_devices: "All old devices below will stop working",
      add_title: "Add another computer",
      add_intro: "Follow these steps to add another computer to Remote Sessions:",
      manage_title: "Manage devices",
      stop_title: "Not using it anymore? How to turn off and delete the device repository",
      stop_why: "Dot Bridge never deletes repositories for you, so it never needs GitHub's permission to delete repositories.",
      rename_btn: "Rename",
      remove_btn: "Remove",
      rename_title: "Rename device",
      name_invalid: "Enter 1 to 40 printable characters",
      peer_offline_feed: "Messaging is unavailable in the current device state."
    },
    ja: {
      section_title: "リモートセッション",
      enable_btn: "有効にする",
      local_tag: "この端末",
      menu_aria: "リモートセッションメニュー",
      menu_add: "端末を追加",
      menu_manage: "端末を管理",
      collapse_aria: "リモートセッションセクションを開閉",
      approve_btn: "許可",
      reject_btn: "拒否",
      waiting_title: "接続リクエストを送信しました",
      reconnect_btn: "再接続",
      status_expired: "接続リクエストは 24 時間で期限切れになりました。再接続してください。",
      activity_just_now: "たった今",
      activity_min: "{n}分前",
      activity_hour: "{n}時間前",
      activity_day: "{n}日前",
      activity_none: "アクティビティ記録なし",
      composer_locked_placeholder: "現在の状態では送信できません",
      send_btn: "送信",
      empty_feed_title: "「{name}」とメッセージを開始",
      handoff_wait_analysis: "分析完了待ち",
      handoff_already_read: "既読",
      delivery_pending: "送信中",
      delivery_failed: "送信失敗",
      delivery_read: "既読",
      delivery_sent_unread: "送信済み · 未読",
      receipt_pending: "既読 · 同期中",
      receipt_failed: "既読同期失敗",
      unread_badge: "未読",
      analysis_error_title: "AI 分析を利用できません",
      analysis_manual_badge: "手動確認",
      risk_low: "AI 判定 · 低リスク",
      risk_high: "高リスク",
      risk_unknown: "リスク不明",
      send_empty_err: "メッセージ本文を入力してください",
      cancel: "キャンセル",
      close: "閉じる",
      confirm_btn: "確認",
      op_failed: "操作に失敗しました。再試行してください。",
      enable_title: "「リモートセッション」を有効にする",
      discover_repo_label: "端末リポジトリ",
      discover_join_btn: "この PC を接続",
      discover_or_new: "新しい端末リポジトリを作成",
      enable_repo_label: "非公開リポジトリ名（任意）",
      enable_repo_hint: "空欄時は既定名（{repo}）を使用。既存リポジトリは上書きされません。",
      enable_preview_note: "確認後、GitHub アカウントに非公開リポジトリを作成し、以下の初期ファイルを書き込みます。",
      kv_account: "GitHub アカウント",
      kv_repo: "リポジトリ",
      kv_private: "公開設定",
      kv_private_yes: "非公開",
      kv_private_no: "公開",
      kv_visibility: "閲覧範囲",
      kv_files: "作成ファイル",
      kv_device_name: "端末名",
      kv_system: "システム",
      kv_code: "6 桁コード",
      kv_old_name: "現在の名前",
      kv_new_name: "新しい名前",
      kv_sender: "送信端末",
      join_title: "この PC を再接続",
      join_preview_title: "この PC を接続",
      join_preview_note: "リクエストを送信すると、両方の PC に 6 桁のペアリングコードが表示されます。",
      join_existing_devices: "既存の端末",
      join_sending: "接続リクエストを送信中…",
      connected: "接続しました。メッセージを送信できます。",
      reset_old_devices: "以下の古い端末はすべて無効になります",
      add_title: "別の PC を追加",
      add_intro: "以下の手順で別の PC を「リモートセッション」に追加できます：",
      manage_title: "端末を管理",
      stop_title: "使わなくなったら：停止して端末リポジトリを削除する方法",
      stop_why: "Dot Bridge はリポジトリを削除しません。そのため GitHub のリポジトリ削除権限は不要です。",
      rename_btn: "名前変更",
      remove_btn: "削除",
      rename_title: "端末名を変更",
      name_invalid: "1 から 40 文字の表示可能な文字を入力してください",
      peer_offline_feed: "現在の端末状態ではメッセージを読み込みまたは送信できません。"
    }
  };

  function resolveLang(override) {
    var l = override || (window.DotBridgeData && window.DotBridgeData.language);
    return (l === "en" || l === "ja" || l === "zh") ? l : "zh";
  }

  function translate(langCode, key, vars) {
    var bundle = STRINGS[resolveLang(langCode)] || STRINGS.zh;
    var val = Object.prototype.hasOwnProperty.call(bundle, key) ? bundle[key] : DotBridgeI18n.message("devices", key, null, resolveLang(langCode));
    if (typeof val !== "string" || !vars) return val;
    Object.keys(vars).forEach(function (k) {
      val = val.split("{" + k + "}").join(String(vars[k] == null ? "" : vars[k]));
    });
    return val;
  }

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = String(text);
    if (tag === "button") node.type = "button";
    return node;
  }

  function clearChildren(node) {
    if (!node) return;
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function getSvgNs() {
    var existing = document.querySelector("svg");
    return existing ? existing.namespaceURI : null;
  }

  function svgIcon(size, viewBox, shapes) {
    var ns = getSvgNs();
    if (!ns) return el("span", "", "");
    var svg = document.createElementNS(ns, "svg");
    svg.setAttribute("width", String(size));
    svg.setAttribute("height", String(size));
    svg.setAttribute("viewBox", viewBox || "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "2");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    svg.setAttribute("aria-hidden", "true");
    shapes.forEach(function (spec) {
      var child = document.createElementNS(ns, spec[0]);
      var attrs = spec[1];
      Object.keys(attrs).forEach(function (k) {
        child.setAttribute(k, String(attrs[k]));
      });
      svg.appendChild(child);
    });
    return svg;
  }

  function systemLabel(name) {
    return /^darwin$/i.test(String(name || "").trim()) ? "macOS" : name;
  }

  function sectionDevicesIcon() {
    return svgIcon(16, "0 0 24 24", [
      ["rect", { x: 2, y: 4, width: 15, height: 11, rx: 2 }],
      ["line", { x1: 6, y1: 19, x2: 13, y2: 19 }],
      ["line", { x1: 9.5, y1: 15, x2: 9.5, y2: 19 }],
      ["rect", { x: 15, y: 10, width: 7, height: 10, rx: 1.5, fill: "var(--surface-solid)" }]
    ]);
  }

  function systemIcon(systemName, size) {
    var s = String(systemName || "").toLowerCase();
    var px = size || 15;
    if (s.indexOf("win") !== -1) {
      return svgIcon(px, "0 0 24 24", [
        ["rect", { x: 3, y: 3, width: 8, height: 8, rx: 1.5 }],
        ["rect", { x: 13, y: 3, width: 8, height: 8, rx: 1.5 }],
        ["rect", { x: 3, y: 13, width: 8, height: 8, rx: 1.5 }],
        ["rect", { x: 13, y: 13, width: 8, height: 8, rx: 1.5 }]
      ]);
    }
    if (s.indexOf("darwin") !== -1 || s.indexOf("mac") !== -1) {
      return svgIcon(px, "0 0 24 24", [
        ["path", { d: "M18 3a3 3 0 0 0-3 3v12a3 3 0 0 0 3 3 3 3 0 0 0 3-3 3 3 0 0 0-3-3H6a3 3 0 0 0-3 3 3 3 0 0 0 3 3 3 3 0 0 0 3-3V6a3 3 0 0 0-3-3 3 3 0 0 0-3 3 3 3 0 0 0 3 3h12a3 3 0 0 0 3-3 3 3 0 0 0-3-3z" }]
      ]);
    }
    if (s.indexOf("linux") !== -1) {
      return svgIcon(px, "0 0 24 24", [
        ["rect", { x: 3, y: 4, width: 18, height: 16, rx: 3 }],
        ["polyline", { points: "7 10 10 13 7 16" }],
        ["line", { x1: 12.5, y1: 16, x2: 17, y2: 16 }]
      ]);
    }
    return svgIcon(px, "0 0 24 24", [
      ["rect", { x: 3, y: 4, width: 18, height: 12, rx: 2 }],
      ["line", { x1: 8, y1: 20, x2: 16, y2: 20 }],
      ["line", { x1: 12, y1: 16, x2: 12, y2: 20 }]
    ]);
  }

  function chevronIcon() {
    return svgIcon(12, "0 0 24 24", [["polyline", { points: "6 9 12 15 18 9" }]]);
  }

  function dotsIcon() {
    return svgIcon(14, "0 0 24 24", [
      ["circle", { cx: 6, cy: 12, r: 1.5, fill: "currentColor" }],
      ["circle", { cx: 12, cy: 12, r: 1.5, fill: "currentColor" }],
      ["circle", { cx: 18, cy: 12, r: 1.5, fill: "currentColor" }]
    ]);
  }

  function paperclipIcon(size) {
    return svgIcon(size || 16, "0 0 24 24", [
      ["path", { d: "M21.44 11.05l-9.19 9.19a6 6 0 0 1-8.49-8.49l9.19-9.19a4 4 0 0 1 5.66 5.66l-9.2 9.19a2 2 0 0 1-2.83-2.83l8.49-8.48" }]
    ]);
  }

  function repoIcon(size) {
    return svgIcon(size || 14, "0 0 24 24", [
      ["line", { x1: 6, y1: 3, x2: 6, y2: 15 }],
      ["circle", { cx: 18, cy: 6, r: 3 }],
      ["circle", { cx: 6, cy: 18, r: 3 }],
      ["path", { d: "M18 9a9 9 0 0 1-9 9" }]
    ]);
  }

  function copyIcon(size) {
    return svgIcon(size || 12, "0 0 24 24", [
      ["rect", { x: 9, y: 9, width: 13, height: 13, rx: 2 }],
      ["path", { d: "M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" }]
    ]);
  }

  function cardPasteIcon(size) {
    return svgIcon(size || 16, "0 0 24 24", [
      ["path", { d: "M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2" }],
      ["rect", { x: 8, y: 2, width: 8, height: 4, rx: 1 }],
      ["line", { x1: 8, y1: 12, x2: 16, y2: 12 }],
      ["line", { x1: 8, y1: 16, x2: 13, y2: 16 }]
    ]);
  }

  function handoffCardIcon(size) {
    return svgIcon(size || 14, "0 0 24 24", [
      ["rect", { x: 3, y: 4, width: 18, height: 16, rx: 2.5 }],
      ["line", { x1: 7, y1: 9, x2: 17, y2: 9 }],
      ["line", { x1: 7, y1: 13, x2: 14, y2: 13 }],
      ["polyline", { points: "14 16 17 16 17 13" }]
    ]);
  }

  function uploadCloudIcon(size) {
    return svgIcon(size || 28, "0 0 24 24", [
      ["polyline", { points: "16 16 12 12 8 16" }],
      ["line", { x1: 12, y1: 12, x2: 12, y2: 21 }],
      ["path", { d: "M20.39 18.39A5 5 0 0 0 18 9h-1.26A8 8 0 1 0 3 16.3" }]
    ]);
  }

  function folderIcon(size) {
    return svgIcon(size || 14, "0 0 24 24", [
      ["path", { d: "M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z" }]
    ]);
  }

  function alertIcon(size) {
    return svgIcon(size || 14, "0 0 24 24", [
      ["path", { d: "M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z" }],
      ["line", { x1: 12, y1: 9, x2: 12, y2: 13 }],
      ["line", { x1: 12, y1: 17, x2: 12.01, y2: 17 }]
    ]);
  }

  function plusIcon(size) {
    return svgIcon(size || 16, "0 0 24 24", [
      ["line", { x1: 12, y1: 5, x2: 12, y2: 19 }],
      ["line", { x1: 5, y1: 12, x2: 19, y2: 12 }]
    ]);
  }

  var FILE_MAX_BYTES = 2 * 1024 * 1024 * 1024;
  var FILE_MAX_COUNT = 10;

  var EXT_KINDS = {
    image: "jpg jpeg png gif bmp webp heic tif tiff avif ico",
    audio: "m4a mp3 aac flac wav ogg opus",
    video: "mp4 webm mov avi mkv m4v",
    document: "pdf docx odt txt md rtf epub",
    spreadsheet: "csv tsv xlsx ods",
    presentation: "pptx odp",
    archive: "zip rar 7z gz tar tgz bz2 xz",
    code: "py rb go rs cpp h java ts css json xml yaml yml toml sql c swift kt lua jsx tsx",
    executable: "exe msi msp mst bat cmd ps1 vbs js jar scr lnk app pkg dmg command sh bash zsh com reg dll"
  };

  function normalizeFileKind(kind) {
    if (kind === "sheet") return "spreadsheet";
    if (kind === "slides") return "presentation";
    var valid = ["audio", "image", "video", "document", "spreadsheet", "presentation", "archive", "code", "executable", "other"];
    return valid.indexOf(kind) !== -1 ? kind : "other";
  }

  function inferFileKind(name) {
    var clean = String(name || "").replace(/[ .]+$/, "").toLowerCase();
    var dot = clean.lastIndexOf(".");
    var ext = dot > 0 ? clean.slice(dot + 1) : "";
    if (!ext) return "other";
    var keys = Object.keys(EXT_KINDS);
    for (var i = 0; i < keys.length; i += 1) {
      if (EXT_KINDS[keys[i]].split(" ").indexOf(ext) !== -1) return keys[i];
    }
    return "other";
  }

  function fileKindSvg(kind, size) {
    var k = normalizeFileKind(kind);
    var px = size || 20;
    if (k === "audio") {
      return svgIcon(px, "0 0 24 24", [
        ["path", { d: "M9 18V5l12-2v13" }],
        ["circle", { cx: 6, cy: 18, r: 3 }],
        ["circle", { cx: 18, cy: 16, r: 3 }]
      ]);
    }
    if (k === "image") {
      return svgIcon(px, "0 0 24 24", [
        ["rect", { x: 3, y: 3, width: 18, height: 18, rx: 2 }],
        ["circle", { cx: 8.5, cy: 8.5, r: 1.5 }],
        ["polyline", { points: "21 15 16 10 5 21" }]
      ]);
    }
    if (k === "video") {
      return svgIcon(px, "0 0 24 24", [
        ["rect", { x: 2, y: 4, width: 20, height: 16, rx: 2.5 }],
        ["polygon", { points: "10 8.5 16 12 10 15.5 10 8.5", fill: "currentColor" }]
      ]);
    }
    if (k === "document") {
      return svgIcon(px, "0 0 24 24", [
        ["path", { d: "M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" }],
        ["polyline", { points: "14 2 14 8 20 8" }],
        ["line", { x1: 8, y1: 13, x2: 16, y2: 13 }],
        ["line", { x1: 8, y1: 17, x2: 13, y2: 17 }]
      ]);
    }
    if (k === "spreadsheet") {
      return svgIcon(px, "0 0 24 24", [
        ["rect", { x: 3, y: 3, width: 18, height: 18, rx: 2 }],
        ["line", { x1: 3, y1: 9, x2: 21, y2: 9 }],
        ["line", { x1: 3, y1: 15, x2: 21, y2: 15 }],
        ["line", { x1: 9, y1: 3, x2: 9, y2: 21 }]
      ]);
    }
    if (k === "presentation") {
      return svgIcon(px, "0 0 24 24", [
        ["rect", { x: 2, y: 3, width: 20, height: 14, rx: 2 }],
        ["line", { x1: 8, y1: 21, x2: 16, y2: 21 }],
        ["line", { x1: 12, y1: 17, x2: 12, y2: 21 }],
        ["line", { x1: 8, y1: 12, x2: 8, y2: 9 }],
        ["line", { x1: 12, y1: 12, x2: 12, y2: 7 }],
        ["line", { x1: 16, y1: 12, x2: 16, y2: 10 }]
      ]);
    }
    if (k === "archive") {
      return svgIcon(px, "0 0 24 24", [
        ["path", { d: "M21 8v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8" }],
        ["rect", { x: 1, y: 3, width: 22, height: 5, rx: 1 }],
        ["line", { x1: 10, y1: 12, x2: 14, y2: 12 }]
      ]);
    }
    if (k === "code") {
      return svgIcon(px, "0 0 24 24", [
        ["polyline", { points: "16 18 22 12 16 6" }],
        ["polyline", { points: "8 6 2 12 8 18" }]
      ]);
    }
    if (k === "executable") {
      return svgIcon(px, "0 0 24 24", [
        ["rect", { x: 3, y: 4, width: 18, height: 16, rx: 2.5 }],
        ["polyline", { points: "7 10 10 13 7 16" }],
        ["line", { x1: 12.5, y1: 16, x2: 17, y2: 16 }]
      ]);
    }
    return svgIcon(px, "0 0 24 24", [
      ["path", { d: "M13 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z" }],
      ["polyline", { points: "13 2 13 9 20 9" }]
    ]);
  }

  function buildFileKindBadge(kind, compact) {
    var k = normalizeFileKind(kind);
    var box = el("span", "device-ftype-badge device-ftype--" + k + (compact ? " is-compact" : ""));
    box.appendChild(fileKindSvg(k, compact ? 15 : 22));
    return box;
  }

  function formatBytes(bytes) {
    if (typeof bytes !== "number" || !isFinite(bytes) || bytes < 0) return "";
    if (bytes < 1024) return bytes + " B";
    var units = ["KB", "MB", "GB", "TB"];
    var val = bytes / 1024;
    var idx = 0;
    while (val >= 1024 && idx < units.length - 1) {
      val /= 1024;
      idx += 1;
    }
    return (val >= 100 ? val.toFixed(0) : val >= 10 ? val.toFixed(1) : val.toFixed(2)) + " " + units[idx];
  }

  function charUnits(ch) {
    return ch.charCodeAt(0) > 0x2e7f ? 2 : 1;
  }

  function stringUnits(str) {
    var total = 0;
    for (var i = 0; i < str.length; i += 1) total += charUnits(str[i]);
    return total;
  }

  function middleEllipsis(name, maxUnits) {
    var s = String(name || "");
    var limit = maxUnits || 42;
    if (stringUnits(s) <= limit) return s;
    var dotIdx = s.lastIndexOf(".");
    var ext = (dotIdx > 0 && dotIdx >= s.length - 12) ? s.slice(dotIdx) : "";
    var prevDot = dotIdx > 0 ? s.lastIndexOf(".", dotIdx - 1) : -1;
    if (prevDot > 0 && dotIdx - prevDot <= 6) {
      ext = s.slice(prevDot);
    }
    var tailMinUnits = Math.min(Math.floor(limit * 0.44), Math.max(stringUnits(ext) + 4, 10));
    var tail = "";
    var tailU = 0;
    for (var j = s.length - 1; j >= 0; j -= 1) {
      var u = charUnits(s[j]);
      if (tailU + u > tailMinUnits && tail.length >= ext.length) break;
      tail = s[j] + tail;
      tailU += u;
    }
    var headBudget = Math.max(4, limit - tailU - 1);
    var head = "";
    var headU = 0;
    for (var i = 0; i < s.length - tail.length; i += 1) {
      var hu = charUnits(s[i]);
      if (headU + hu > headBudget) break;
      head += s[i];
      headU += hu;
    }
    return head + "…" + tail;
  }

  function formatScreenshotName(langCode) {
    var d = new Date();
    var stamp = String(d.getFullYear()) +
      String(d.getMonth() + 1).padStart(2, "0") +
      String(d.getDate()).padStart(2, "0") + "_" +
      String(d.getHours()).padStart(2, "0") +
      String(d.getMinutes()).padStart(2, "0") +
      String(d.getSeconds()).padStart(2, "0");
    return translate(langCode, "screenshot_prefix") + stamp + ".png";
  }

  function copyTextToClipboard(text) {
    var str = String(text || "");
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      return navigator.clipboard.writeText(str).then(function () { return true; }, function () {
        return fallbackCopyText(str);
      });
    }
    return Promise.resolve(fallbackCopyText(str));
  }

  function fallbackCopyText(str) {
    try {
      var ta = document.createElement("textarea");
      ta.value = str;
      ta.setAttribute("readonly", "readonly");
      ta.className = "device-sr-copy";
      document.body.appendChild(ta);
      ta.select();
      var ok = document.execCommand("copy");
      ta.remove();
      return Boolean(ok);
    } catch (_err) {
      return false;
    }
  }

  function formatRelativeTime(langCode, iso) {
    if (!iso || typeof iso !== "string") return "";
    var ms = Date.parse(iso);
    if (isNaN(ms)) return "";
    var diff = Math.floor((Date.now() - ms) / 1000);
    if (diff < 60) return translate(langCode, "activity_just_now");
    if (diff < 3600) return translate(langCode, "activity_min", { n: Math.floor(diff / 60) });
    if (diff < 86400) return translate(langCode, "activity_hour", { n: Math.floor(diff / 3600) });
    if (diff < 30 * 86400) return translate(langCode, "activity_day", { n: Math.floor(diff / 86400) });
    var d = new Date(ms);
    return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  }

  function formatMessageTime(iso) {
    if (!iso || typeof iso !== "string") return "";
    var ms = Date.parse(iso);
    if (isNaN(ms)) return iso;
    var d = new Date(ms);
    var now = new Date();
    var hh = String(d.getHours()).padStart(2, "0");
    var mm = String(d.getMinutes()).padStart(2, "0");
    if (d.getFullYear() === now.getFullYear() && d.getMonth() === now.getMonth() && d.getDate() === now.getDate()) {
      return hh + ":" + mm;
    }
    return String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0") + " " + hh + ":" + mm;
  }

  function formatSidebarTime(langCode, iso) {
    if (!iso || typeof iso !== "string") return "";
    var ms = Date.parse(iso);
    if (isNaN(ms)) return formatRelativeTime(langCode, iso) || "";
    var d = new Date(ms);
    var now = new Date();
    var hh = String(d.getHours()).padStart(2, "0");
    var mm = String(d.getMinutes()).padStart(2, "0");
    if (d.getFullYear() === now.getFullYear() && d.getMonth() === now.getMonth() && d.getDate() === now.getDate()) {
      return hh + ":" + mm;
    }
    if (d.getFullYear() === now.getFullYear()) {
      return String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
    }
    return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  }

  function shortPathLabel(fullPath) {
    var clean = String(fullPath || "").trim().replace(/[\\/]+$/, "");
    if (!clean) return "";
    var parts = clean.split(/[\\/]+/).filter(Boolean);
    if (parts.length <= 2) return clean;
    var sep = clean.indexOf("\\") !== -1 ? "\\" : "/";
    return "…" + sep + parts.slice(-2).join(sep);
  }

  function createDeviceOnboarding(ctx) {
    var modalHost = ctx.modalHost;
    var getLang = ctx.getLang;
    var t = ctx.t;
    var toast = ctx.toast;
    var getStatus = ctx.getStatus;
    var applyStatus = ctx.applyStatus;
    var refresh = ctx.refresh;
    var setPairing = ctx.setPairing || function () {};
    var setAddGuide = ctx.setAddGuide || function () {};

    function openEnableModal() {
      var defaultName = (getStatus() && getStatus().default_name) || "";
      var defaultRepo = (getStatus() && getStatus().default_repository) || "dot-bridge-remote-control";
      var modal = modalHost.open({
        title: t("enable_title"),
        hideConfirm: true,
        build: function (body) {
          body.appendChild(el("div", "device-dialog-hint", t("enable_checking")));
        }
      });
      if (!modal) return;

      window.DotBridgeData.devicesDiscover().then(function (disc) {
        if (!modal.isOpen()) return;
        var repos = (disc && disc.ok && Array.isArray(disc.repositories)) ? disc.repositories : [];
        if (repos.length > 0) {
          renderDiscoverInModal(modal, repos, defaultName, defaultRepo);
        } else {
          renderEnableFormInModal(modal, defaultName, defaultRepo);
        }
      }).catch(function () {
        if (modal.isOpen()) renderEnableFormInModal(modal, defaultName, defaultRepo);
      });
    }

    function renderDiscoverInModal(modal, repos, defaultName, defaultRepo) {
      var selectedIdx = 0;
      clearChildren(modal.body);
      var repo = repos[selectedIdx];
      var sep = DotBridgeI18n.listSep();
      var names = (repo.devices || []).map(function (d) { return d.name || d.id; }).join(sep);

      var callout = el("div", "device-banner device-banner--info",
        DotBridgeI18n.TN("shell.devices_found", (repo.devices || []).length, { names: names }));
      modal.body.appendChild(callout);

      if (repos.length > 1) {
        var repoField = el("div", "device-dialog-field");
        repoField.appendChild(el("label", "device-dialog-label", t("discover_repo_label")));
        var sel = el("select", "remark-input setting-select");
        repos.forEach(function (r, idx) {
          var opt = document.createElement("option");
          opt.value = String(idx);
          opt.textContent = DotBridgeI18n.TN("shell.devices_repo_option", (r.devices || []).length, { key: r.key });
          sel.appendChild(opt);
        });
        sel.addEventListener("change", function () {
          selectedIdx = Number(sel.value) || 0;
          repo = repos[selectedIdx];
          var nextNames = (repo.devices || []).map(function (d) { return d.name || d.id; }).join(sep);
          callout.textContent = DotBridgeI18n.TN("shell.devices_found", (repo.devices || []).length, { names: nextNames });
        });
        repoField.appendChild(sel);
        modal.body.appendChild(repoField);
      }

      var nameField = el("div", "device-dialog-field");
      var nameInput = el("input", "remark-input");
      nameInput.type = "text";
      nameInput.maxLength = 40;
      nameInput.value = defaultName;
      nameField.appendChild(el("label", "device-dialog-label", t("enable_name_label")));
      nameField.appendChild(nameInput);
      var errBox = el("div", "device-dialog-error is-hidden-el");
      errBox.setAttribute("role", "alert");
      nameField.appendChild(fieldNote(errBox, t("enable_name_hint")));
      modal.body.appendChild(nameField);

      var resetLink = el("button", "device-link-btn", t("reset_link"));
      resetLink.addEventListener("click", function () {
        modal.close();
        openResetModal(repo.key, repo.tail, repo.devices || [], nameInput.value.trim() || defaultName);
      });
      modal.body.appendChild(resetLink);

      var newRepoLink = el("button", "device-link-btn", t("discover_or_new"));
      newRepoLink.addEventListener("click", function () {
        renderEnableFormInModal(modal, nameInput.value.trim() || defaultName, defaultRepo);
      });
      modal.body.appendChild(newRepoLink);

      clearChildren(modal.controls);
      modal.controls.appendChild(modal.cancelBtn);
      var joinBtn = el("button", "composer-send sheet-primary-btn device-modal-confirm", t("discover_join_btn"));
      joinBtn.addEventListener("click", function () {
        var cleanName = nameInput.value.trim();
        if (!cleanName || cleanName.length > 40) {
          errBox.textContent = t("name_invalid");
          errBox.classList.remove("is-hidden-el");
          nameInput.focus();
          return;
        }
        errBox.classList.add("is-hidden-el");
        joinBtn.disabled = true;
        var values = { name: cleanName, key: repo.key, tail: repo.tail };
        window.DotBridgeData.devicesPreview("join", values).then(function (preview) {
          joinBtn.disabled = false;
          if (!preview || preview.ok === false) {
            errBox.textContent = (preview && preview.error) || t("op_failed");
            errBox.classList.remove("is-hidden-el");
            return;
          }
          modal.close();
          openJoinPreviewModal(values, preview);
        }).catch(function () {
          joinBtn.disabled = false;
          errBox.textContent = t("op_failed");
          errBox.classList.remove("is-hidden-el");
        });
      });
      modal.controls.appendChild(joinBtn);
      nameInput.focus();
    }

    function renderEnableFormInModal(modal, defaultName, defaultRepo) {
      clearChildren(modal.body);
      var nameField = el("div", "device-dialog-field");
      var nameInput = el("input", "remark-input");
      nameInput.type = "text";
      nameInput.maxLength = 40;
      nameInput.value = defaultName;
      nameField.appendChild(el("label", "device-dialog-label", t("enable_name_label")));
      nameField.appendChild(nameInput);
      nameField.appendChild(el("div", "device-dialog-hint", t("enable_name_hint")));

      var repoField = el("div", "device-dialog-field");
      var repoInput = el("input", "remark-input");
      repoInput.type = "text";
      repoInput.maxLength = 80;
      repoInput.spellcheck = false;
      repoInput.placeholder = defaultRepo;
      repoField.appendChild(el("label", "device-dialog-label", t("enable_repo_label")));
      repoField.appendChild(repoInput);
      var errBox = el("div", "device-dialog-error is-hidden-el");
      errBox.setAttribute("role", "alert");
      repoField.appendChild(fieldNote(errBox, t("enable_repo_hint", { repo: defaultRepo })));

      modal.body.appendChild(nameField);
      modal.body.appendChild(repoField);

      clearChildren(modal.controls);
      modal.controls.appendChild(modal.cancelBtn);

      var previewBtn = el("button", "composer-send sheet-primary-btn device-modal-confirm", t("next_btn"));
      keepWidth(previewBtn, [t("next_btn"), t("processing")]);
      previewBtn.addEventListener("click", function () {
        var cleanName = nameInput.value.trim();
        var cleanRepo = repoInput.value.trim();
        if (!cleanName || cleanName.length > 40) {
          errBox.textContent = t("name_invalid");
          errBox.classList.remove("is-hidden-el");
          nameInput.focus();
          return;
        }
        errBox.classList.add("is-hidden-el");
        previewBtn.disabled = true;
        previewBtn.textContent = t("processing");
        var values = cleanRepo ? { name: cleanName, repository: cleanRepo } : { name: cleanName };
        window.DotBridgeData.devicesPreview("enable", values).then(function (preview) {
          previewBtn.disabled = false;
          previewBtn.textContent = t("next_btn");
          if (!preview || preview.ok === false) {
            errBox.textContent = (preview && preview.error) || t("op_failed");
            errBox.classList.remove("is-hidden-el");
            return;
          }
          modal.close();
          openEnablePreviewModal(values, preview);
        }).catch(function () {
          previewBtn.disabled = false;
          previewBtn.textContent = t("next_btn");
          errBox.textContent = t("op_failed");
          errBox.classList.remove("is-hidden-el");
        });
      });
      modal.controls.appendChild(previewBtn);
      nameInput.focus();
    }

    function openEnablePreviewModal(values, preview) {
      var account = preview.account || (preview.key && preview.key.indexOf("/") !== -1 ? preview.key.split("/")[0] : "");
      modalHost.open({
        title: t("enable_preview_title"),
        confirmLabel: t("enable_confirm_btn"),
        blockEnter: true,
        build: function (body) {
          body.appendChild(el("div", "device-dialog-hint", t("enable_preview_note")));
          var grid = el("div", "device-kv-grid");
          addKv(grid, t("kv_account"), account, { mono: true });
          addKv(grid, t("kv_repo"), preview.key || "", { mono: true });
          addKv(grid, t("kv_private"), preview.private ? t("kv_private_yes") : t("kv_private_no"));
          addKv(grid, t("kv_device_name"), preview.name || values.name);
          addKv(grid, t("kv_visibility"), preview.visibility || "", { full: true });
          if (Array.isArray(preview.files) && preview.files.length) {
            addKv(grid, t("kv_files"), preview.files.join("\n"), { mono: true, full: true });
          }
          body.appendChild(grid);
        },
        onConfirm: function (modal) {
          modal.setBusy(true, t("processing"));
          window.DotBridgeData.devicesConfirm("enable", values, preview.preview_hash, true).then(function (res) {
            modal.close();
            if (!res || res.ok === false) {
              toast((res && res.error) || t("op_failed"));
              return;
            }
            applyStatus(res);
          }).catch(function () {
            modal.close();
            toast(t("op_failed"));
          });
        }
      });
    }

    function openReconnectModal() {
      var data = getStatus() || {};
      var defaultName = data.default_name || "";
      var nameInput;
      var errBox;
      modalHost.open({
        title: t("join_title"),
        confirmLabel: t("next_btn"),
        build: function (body) {
          var field = el("div", "device-dialog-field");
          nameInput = el("input", "remark-input");
          nameInput.type = "text";
          nameInput.maxLength = 40;
          nameInput.value = defaultName;
          field.appendChild(el("label", "device-dialog-label", t("enable_name_label")));
          field.appendChild(nameInput);
          errBox = el("div", "device-dialog-error is-hidden-el");
          errBox.setAttribute("role", "alert");
          field.appendChild(fieldNote(errBox, t("enable_name_hint")));
          body.appendChild(field);
        },
        onConfirm: function (modal) {
          var cleanName = nameInput.value.trim();
          if (!cleanName || cleanName.length > 40) {
            errBox.textContent = t("name_invalid");
            errBox.classList.remove("is-hidden-el");
            nameInput.focus();
            return;
          }
          var currentKey = (getStatus() && getStatus().key) || data.key;
          var currentTail = (getStatus() && getStatus().tail) || data.tail;
          var values = { name: cleanName, key: currentKey, tail: currentTail };
          modal.setBusy(true, t("processing"));
          window.DotBridgeData.devicesPreview("join", values).then(function (preview) {
            if (!preview || preview.ok === false) {
              modal.setBusy(false, t("next_btn"));
              errBox.textContent = (preview && preview.error) || t("op_failed");
              errBox.classList.remove("is-hidden-el");
              refresh();
              return;
            }
            modal.close();
            openJoinPreviewModal(values, preview);
          }).catch(function () {
            modal.setBusy(false, t("next_btn"));
            errBox.textContent = t("op_failed");
            errBox.classList.remove("is-hidden-el");
          });
        }
      });
      if (nameInput) nameInput.focus();
    }

    function openJoinPreviewModal(values, preview) {
      modalHost.open({
        title: t("join_preview_title"),
        confirmLabel: t("join_confirm_btn"),
        busyLabel: t("join_sending"),
        blockEnter: true,
        build: function (body) {
          body.appendChild(el("div", "device-dialog-hint", t("join_preview_note")));
          var grid = el("div", "device-kv-grid");
          addKv(grid, t("kv_repo"), preview.key || values.key, { mono: true, full: true });
          addKv(grid, t("kv_device_name"), preview.name || values.name, { full: true });
          var existing = Array.isArray(preview.devices) ? preview.devices : [];
          if (existing.length) {
            addKv(grid, t("join_existing_devices"), existing.map(function (d) {
              return (d.name || d.id) + (d.system ? " (" + systemLabel(d.system) + ")" : "");
            }).join(", "), { full: true });
          }
          body.appendChild(grid);
        },
        onConfirm: function (modal) {
          modal.setBusy(true, t("join_sending"));
          window.DotBridgeData.devicesConfirm("join", values, preview.preview_hash, true).then(function (res) {
            modal.close();
            if (!res || res.ok === false) {
              toast((res && res.error) || t("op_failed"));
              refresh();
              return;
            }
            applyStatus(res);
            if (res.status === "waiting" && res.code) {
              setPairing(modalHost.open({
                title: t("waiting_title"),
                hideConfirm: true,
                cancelLabel: t("close"),
                onClose: function () { setPairing(null); },
                build: function (doneBody) {
                  doneBody.appendChild(el("div", "device-code-large", res.code));
                  doneBody.appendChild(el("div", "device-dialog-hint", t("waiting_hint")));
                }
              }));
              // Catch an approval that arrived before the confirm call returned.
              refresh();
            }
          }).catch(function () {
            modal.close();
            toast(t("op_failed"));
          });
        }
      });
    }

    function openResetModal(repoKey, tail, knownDevices, presetName) {
      var defaultName = presetName || (getStatus() && getStatus().default_name) || "";
      var nameInput;
      var errBox;
      modalHost.open({
        title: t("reset_title"),
        confirmLabel: t("next_btn"),
        build: function (body) {
          body.appendChild(el("div", "device-dialog-hint", t("reset_intro")));
          var field = el("div", "device-dialog-field");
          nameInput = el("input", "remark-input");
          nameInput.type = "text";
          nameInput.maxLength = 40;
          nameInput.value = defaultName;
          field.appendChild(el("label", "device-dialog-label", t("enable_name_label")));
          field.appendChild(nameInput);
          errBox = el("div", "device-dialog-error is-hidden-el");
          errBox.setAttribute("role", "alert");
          field.appendChild(fieldNote(errBox, t("enable_name_hint")));
          body.appendChild(field);
        },
        onConfirm: function (modal) {
          var cleanName = nameInput.value.trim();
          if (!cleanName || cleanName.length > 40) {
            errBox.textContent = t("name_invalid");
            errBox.classList.remove("is-hidden-el");
            nameInput.focus();
            return;
          }
          var values = { name: cleanName, key: repoKey, tail: tail };
          modal.setBusy(true, t("processing"));
          window.DotBridgeData.devicesPreview("reset", values).then(function (preview) {
            if (!preview || preview.ok === false) {
              modal.setBusy(false, t("next_btn"));
              errBox.textContent = (preview && preview.error) || t("op_failed");
              errBox.classList.remove("is-hidden-el");
              refresh();
              return;
            }
            modal.close();
            modalHost.open({
              title: t("reset_preview_title"),
              confirmLabel: t("reset_confirm_btn"),
              danger: true,
              blockEnter: true,
              build: function (pBody) {
                var warn = el("div", "device-banner device-banner--danger", preview.warning || "");
                warn.setAttribute("role", "alert");
                pBody.appendChild(warn);

                var grid = el("div", "device-kv-grid");
                addKv(grid, t("kv_repo"), preview.key || repoKey, { mono: true, full: true });
                addKv(grid, t("kv_device_name"), preview.name || cleanName, { full: true });
                pBody.appendChild(grid);

                var oldList = Array.isArray(preview.devices) ? preview.devices : knownDevices;
                if (oldList && oldList.length) {
                  pBody.appendChild(el("div", "device-dialog-label", t("reset_old_devices")));
                  var ul = el("ul", "device-steps-list");
                  oldList.forEach(function (d) {
                    ul.appendChild(el("li", "", (d.name || d.id) + (d.system ? " (" + systemLabel(d.system) + ")" : "")));
                  });
                  pBody.appendChild(ul);
                }
              },
              onConfirm: function (pModal) {
                pModal.setBusy(true, t("processing"));
                window.DotBridgeData.devicesConfirm("reset", values, preview.preview_hash, true).then(function (res) {
                  pModal.close();
                  if (!res || res.ok === false) {
                    toast((res && res.error) || t("op_failed"));
                    refresh();
                    return;
                  }
                  applyStatus(res);
                }).catch(function () {
                  pModal.close();
                  toast(t("op_failed"));
                });
              }
            });
          }).catch(function () {
            modal.setBusy(false, t("next_btn"));
            errBox.textContent = t("op_failed");
            errBox.classList.remove("is-hidden-el");
          });
        }
      });
      if (nameInput) nameInput.focus();
    }

    /* ====== Section Menu Modals: Add Device & Manage Devices ====== */

    function openAddDeviceModal() {
      var repo = (getStatus() && getStatus().key) || (getStatus() && getStatus().default_repository) || "dot-bridge-remote-control";
      setAddGuide(modalHost.open({
        title: t("add_title"),
        onClose: function () { setAddGuide(null); },
        hideConfirm: true,
        cancelLabel: t("close"),
        build: function (body) {
          body.appendChild(el("div", "device-dialog-hint", t("add_intro")));
          var ol = el("ol", "device-steps-list");
          var steps = t("add_steps").split("\n");
          if (Array.isArray(steps)) {
            steps.forEach(function (line) {
              ol.appendChild(el("li", "", String(line).split("{repo}").join(repo)));
            });
          }
          body.appendChild(ol);
        }
      }));
    }

    return {
      openEnableModal: openEnableModal,
      openReconnectModal: openReconnectModal,
      openResetModal: openResetModal,
      openAddDeviceModal: openAddDeviceModal
    };
  }

  function addKv(grid, label, value, opts) {
    var o = opts || {};
    var item = el("div", "device-kv-item" + (o.full ? " device-kv-item--full" : ""));
    item.appendChild(el("span", "device-kv-k", label));
    item.appendChild(el("span", "device-kv-v" + (o.mono ? " device-kv-v--mono" : ""), value == null || value === "" ? "-" : String(value)));
    grid.appendChild(item);
  }

  // A button whose label changes while it works keeps the width of the longest one ([data-widest] in the style
  // sheet), so the button next to it stays where it is.
  function keepWidth(btn, labels) {
    btn.setAttribute("data-widest", labels.join("\n"));
  }

  /* ====== Accessible Modal Manager (works inside drawer.html and chat.html) ====== */

  // A field's hint with its error in the same place (.field-note): the dialog keeps its height when one comes.
  function fieldNote(errBox, hint) {
    var note = el("div", "field-note");
    note.appendChild(errBox);
    note.appendChild(el("div", "device-dialog-hint", hint));
    return note;
  }

  function createModalHost(getLang) {
    var activeModal = null;
    var justClosed = false;

    function openModal(opts) {
      if (activeModal) return null;
      var opener = document.activeElement;
      // The next step of what the last dialog began takes its place, without fading the page out and in again.
      var backdrop = el("div", "device-modal-backdrop is-open" + (justClosed ? " is-next-step" : ""));
      var dialog = el("section", "device-modal" + (opts.extraClass ? " " + opts.extraClass : ""));
      dialog.setAttribute("role", opts.danger ? "alertdialog" : "dialog");
      dialog.setAttribute("aria-modal", "true");
      dialog.tabIndex = -1;

      var head = el("header", "device-modal-head");
      var titleEl = el("h2", "device-modal-title", opts.title || "");
      titleEl.id = "device-modal-title-" + Date.now();
      dialog.setAttribute("aria-labelledby", titleEl.id);

      var closeBtn = el("button", "icon-close", "✕");
      closeBtn.setAttribute("aria-label", translate(getLang(), "close"));
      head.appendChild(titleEl);
      head.appendChild(closeBtn);

      var body = el("div", "device-modal-body");

      var footer = el("footer", "device-modal-footer");
      var controls = el("div", "device-modal-controls");
      var cancelBtn = el("button", "btn-soft", opts.cancelLabel || translate(getLang(), "cancel"));
      controls.appendChild(cancelBtn);

      var confirmBtn = null;
      if (!opts.hideConfirm) {
        confirmBtn = el("button", opts.danger ? "btn-danger device-modal-confirm" : "composer-send sheet-primary-btn device-modal-confirm", opts.confirmLabel || translate(getLang(), "confirm_btn"));
        keepWidth(confirmBtn, [confirmBtn.textContent, opts.busyLabel || translate(getLang(), "processing")]);
        controls.appendChild(confirmBtn);
      }
      footer.appendChild(controls);

      dialog.appendChild(head);
      dialog.appendChild(body);
      dialog.appendChild(footer);
      backdrop.appendChild(dialog);

      var busy = false;
      var closed = false;

      function doClose(force) {
        if (closed) return;
        if (busy && !force) return;
        closed = true;
        if (activeModal && activeModal.backdrop === backdrop) {
          activeModal = null;
        }
        backdrop.remove();
        justClosed = true;
        setTimeout(function () { justClosed = false; }, 0);
        if (typeof opts.onClose === "function") opts.onClose();
        if (opener && typeof opener.focus === "function") {
          try {
            opener.focus({ preventScroll: true });
          } catch (_err) {
            try { opener.focus(); } catch (_e2) {}
          }
        }
      }

      var api = {
        backdrop: backdrop,
        dialog: dialog,
        titleEl: titleEl,
        body: body,
        footer: footer,
        controls: controls,
        cancelBtn: cancelBtn,
        confirmBtn: confirmBtn,
        isOpen: function () { return !closed; },
        isBusy: function () { return busy; },
        setBusy: function (flag, label) {
          busy = Boolean(flag);
          cancelBtn.disabled = busy;
          closeBtn.disabled = busy;
          if (confirmBtn) {
            confirmBtn.disabled = busy;
            if (label) confirmBtn.textContent = label;
          }
        },
        close: function () { doClose(true); }
      };

      closeBtn.addEventListener("click", function () { doClose(false); });
      cancelBtn.addEventListener("click", function () { doClose(false); });
      backdrop.addEventListener("click", function (ev) {
        if (ev.target === backdrop) doClose(false);
      });

      if (opts.blockEnter) {
        dialog.addEventListener("keydown", function (ev) {
          if (ev.key === "Enter" && ev.target && ev.target.tagName !== "TEXTAREA") {
            ev.preventDefault();
          }
        });
      }

      if (confirmBtn && typeof opts.onConfirm === "function") {
        confirmBtn.addEventListener("click", function () {
          if (busy || closed) return;
          opts.onConfirm(api);
        });
      }

      activeModal = api;
      if (typeof opts.build === "function") opts.build(body, api);
      document.body.appendChild(backdrop);

      var focusTarget = opts.focusEl || (confirmBtn && opts.focusConfirm ? confirmBtn : cancelBtn);
      if (focusTarget && typeof focusTarget.focus === "function") {
        try { focusTarget.focus({ preventScroll: true }); } catch (_e) { focusTarget.focus(); }
      }
      return api;
    }

    return {
      open: openModal,
      isOpen: function () { return Boolean(activeModal && activeModal.isOpen()); },
      footer: function () { return activeModal ? activeModal.footer : null; },
      dismiss: function () {
        if (activeModal) activeModal.close();
      },
      closeIfAllowed: function () {
        if (activeModal && activeModal.isOpen() && !activeModal.isBusy()) {
          activeModal.close();
          return true;
        }
        return false;
      }
    };
  }

  /* ====== Drawer Controller (drawer.html) ====== */

  function createDrawerController(host) {
    var sectionEl = host.sectionEl;
    var modalHost = createModalHost(getLang);

    // The remote groups, above the computers themselves (remote.js).
    var remote = window.DotBridgeRemote ? window.DotBridgeRemote.createDrawer({
      modalHost: modalHost,
      toast: toast,
      drawRows: host.drawRows,
      render: function () { if (st.status) render(); },
      openChat: function (group) {
        st.menuOpen = false;
        host.onOpenDevice({ id: window.DotBridgeRemote.PREFIX + group.id, name: group.name });
      }
    }) : null;

    var st = {
      status: null,
      collapsed: false,
      menuOpen: false,
      statusSerial: 0,
      pairing: null,
      addGuide: null,
      drawn: false,
      menuShown: false
    };

    function getLang() {
      return resolveLang(typeof host.getLanguage === "function" ? host.getLanguage() : null);
    }

    function t(key, vars) {
      return translate(getLang(), key, vars);
    }

    function toast(msg, duration) {
      if (typeof host.onToast === "function") host.onToast(msg, duration);
    }

    function getAttention() {
      if (!st.status || st.status.status === "disabled") return { count: 0, alert: false };
      var reqs = Array.isArray(st.status.requests) ? st.status.requests.length : 0;
      var unread = (st.status.devices || []).reduce(function (sum, d) {
        return sum + (d && !d.local && typeof d.unread === "number" ? d.unread : 0);
      }, 0);
      var alert = st.status.status === "reset" || st.status.status === "alarm" || reqs > 0;
      return { count: reqs + unread + (remote ? remote.unread() : 0), alert: alert };
    }

    function applyStatus(res) {
      if (!res || res.ok === false) return;
      st.statusSerial += 1;
      var previous = st.status;
      st.status = res;
      if (previous && previous.status === "waiting" &&
          (res.status !== "waiting" || previous.me !== res.me || previous.key !== res.key)) {
        if (st.pairing) st.pairing.close();
        if (res.status === "active" && previous.me === res.me && previous.key === res.key) {
          toast(t("connected"));
        }
      }
      var known = (previous && previous.requests) || [];
      var incoming = (res.requests || []).some(function (request) {
        return !known.some(function (old) {
          return old.id === request.id && old.request_hash === request.request_hash;
        });
      });
      if (incoming) {
        if (st.addGuide) st.addGuide.close();
        st.collapsed = false;
      }
      render();
    }

    function refresh() {
      if (!window.DotBridgeData || typeof window.DotBridgeData.devicesStatus !== "function") {
        return Promise.resolve();
      }
      var ticket = ++st.statusSerial;
      if (remote) remote.load();
      return window.DotBridgeData.devicesStatus().then(function (res) {
        if (ticket === st.statusSerial) applyStatus(res);
      }).catch(function () {});
    }

    function render() {
      if (!sectionEl) return;
      var data = st.status;
      var statusKind = (data && data.status) || "disabled";
      var activeDeviceId = typeof host.getActiveDeviceId === "function" ? host.getActiveDeviceId() : null;
      var currentLang = getLang();

      // Each part of the section stays as long as it says the same: the status is polled, and a row under the mouse
      // or a menu that is open must not be drawn again for a change somewhere else.
      st.drawn = true;
      sectionEl.setAttribute("aria-label", t("section_title"));
      sectionEl.classList.toggle("is-collapsed", st.collapsed);
      var att = getAttention();
      var badge = att.count > 0 ? (att.count > 99 ? "99+" : String(att.count))
        : statusKind === "reset" || statusKind === "alarm" ? "!" : "";
      host.drawRows(sectionEl, [{
        key: "head",
        sig: JSON.stringify([currentLang, badge, att.alert, statusKind === "disabled"]),
        build: function () { return buildHead(badge, att.alert, statusKind !== "disabled"); },
        update: syncHead
      }, {
        key: "body",
        sig: "",
        build: function () { return el("div", "devices-body"); },
        update: function (body) { host.drawRows(body, bodyParts(data || {}, statusKind, currentLang, activeDeviceId)); }
      }]);
    }

    /* Section Header styled like existing .nav-group-head */
    function buildHead(badgeText, alert, withMenu) {
      var head = el("div", "nav-group-head devices-group-head");
      var toggleBtn = el("button", "devices-collapse-btn");
      toggleBtn.setAttribute("aria-label", t("collapse_aria"));

      var catIcon = el("span", "cat-icon");
      catIcon.appendChild(sectionDevicesIcon());
      toggleBtn.appendChild(catIcon);
      toggleBtn.appendChild(el("span", "devices-head-title", t("section_title")));

      var chev = el("span", "devices-chevron");
      chev.appendChild(chevronIcon());
      toggleBtn.appendChild(chev);

      if (badgeText) {
        toggleBtn.appendChild(el("span", "devices-head-badge" + (alert ? " is-alert" : ""), badgeText));
      }

      toggleBtn.addEventListener("click", function () {
        st.collapsed = !st.collapsed;
        st.menuOpen = false;
        render();
      });
      head.appendChild(toggleBtn);

      if (withMenu) {
        var menuWrap = el("div", "devices-menu-wrap");
        var menuBtn = el("button", "devices-menu-btn");
        menuBtn.setAttribute("aria-label", t("menu_aria"));
        menuBtn.setAttribute("aria-haspopup", "menu");
        menuBtn.title = t("menu_aria");
        menuBtn.appendChild(dotsIcon());
        menuBtn.addEventListener("click", function (ev) {
          ev.stopPropagation();
          st.menuOpen = !st.menuOpen;
          render();
        });
        menuWrap.appendChild(menuBtn);
        head.appendChild(menuWrap);
      }
      return head;
    }

    // Collapsed or not, and the menu: done in place.
    function syncHead(head) {
      head.querySelector(".devices-collapse-btn").setAttribute("aria-expanded", st.collapsed ? "false" : "true");
      var menuWrap = head.querySelector(".devices-menu-wrap");
      if (!menuWrap) return;
      menuWrap.querySelector(".devices-menu-btn").setAttribute("aria-expanded", st.menuOpen ? "true" : "false");
      var pop = menuWrap.querySelector(".devices-menu-popover");
      if (st.menuOpen && !pop) {
        pop = buildMenu();
        if (st.menuShown) pop.classList.add("is-no-anim");  // it was open when the head was drawn again
        menuWrap.appendChild(pop);
      }
      if (!st.menuOpen && pop) pop.remove();
      st.menuShown = st.menuOpen;
    }

    function buildMenu() {
      var pop = el("div", "devices-menu-popover");
      pop.setAttribute("role", "menu");

      var addItem = el("button", "devices-menu-item", t("menu_add"));
      addItem.setAttribute("role", "menuitem");
      addItem.addEventListener("click", function (ev) {
        ev.stopPropagation();
        st.menuOpen = false;
        render();
        openAddDeviceModal();
      });

      var manageItem = el("button", "devices-menu-item", t("menu_manage"));
      manageItem.setAttribute("role", "menuitem");
      manageItem.addEventListener("click", function (ev) {
        ev.stopPropagation();
        st.menuOpen = false;
        render();
        openManageDevicesModal();
      });

      pop.appendChild(addItem);
      pop.appendChild(manageItem);
      var filesItem = el("button", "devices-menu-item", t("menu_manage_files"));
      filesItem.setAttribute("role", "menuitem");
      filesItem.addEventListener("click", function (ev) {
        ev.stopPropagation();
        st.menuOpen = false;
        render();
        openManageFilesModal();
      });
      pop.appendChild(filesItem);
      var more = remote && remote.menu();
      if (more) {
        var remoteItem = el("button", "devices-menu-item", more.label);
        remoteItem.setAttribute("role", "menuitem");
        remoteItem.addEventListener("click", function (ev) {
          ev.stopPropagation();
          st.menuOpen = false;
          render();
          more.run();
        });
        pop.appendChild(remoteItem);
      }
      return pop;
    }

    function bodyParts(data, statusKind, currentLang, activeDeviceId) {
      /* Disabled state: single concise row + Enable button */
      if (statusKind === "disabled") return [{ key: "disabled", sig: currentLang, build: buildPromo }];

      /* Pending join request cards at top of section */
      var parts = (Array.isArray(data.requests) ? data.requests : []).map(function (req) {
        return {
          key: "request:" + req.id,
          sig: JSON.stringify([currentLang, req]),
          build: function () { return buildRequestCard(req); }
        };
      });

      /* Status banner */
      if (["waiting", "rejected", "expired", "removed", "reset", "alarm"].indexOf(statusKind) !== -1) {
        parts.push({
          key: "status",
          sig: JSON.stringify([currentLang, statusKind, data.code, data.warning, data.key, data.tail, data.devices]),
          build: function () { return buildStatusBox(data, statusKind); }
        });
      }

      /* Inline notices inside section (never popups) */
      var notices = Array.isArray(data.notices) ? data.notices : [];
      if (notices.length) {
        parts.push({
          key: "notices",
          sig: JSON.stringify([currentLang, notices, data.notice_ids]),
          build: function () { return buildNotices(notices, data.notice_ids); }
        });
      }

      if (remote && statusKind === "active") parts = parts.concat(remote.parts(currentLang, activeDeviceId));

      /* Device roster list */
      var devices = Array.isArray(data.devices) ? data.devices : [];
      if (devices.length) {
        parts.push({
          key: "devices",
          sig: "",
          build: function () { return el("div", "nav-list device-list"); },
          update: function (list) {
            host.drawRows(list, devices.map(function (dev) {
              return {
                key: "device:" + dev.id,
                sig: JSON.stringify([currentLang, dev, statusKind, formatRelativeTime(currentLang, dev.last_activity)]),
                build: function () { return buildDeviceRow(dev, statusKind); },
                update: function (row) {
                  row.classList.toggle("is-active", Boolean(activeDeviceId && activeDeviceId === dev.id));
                }
              };
            }));
          }
        });
      }
      return parts;
    }

    function buildPromo() {
      var promo = el("div", "devices-disabled-row");
      promo.appendChild(el("span", "devices-disabled-copy", t("disabled_hint")));
      var enableBtn = el("button", "devices-enable-btn", t("enable_btn"));
      enableBtn.addEventListener("click", function () {
        openEnableModal();
      });
      promo.appendChild(enableBtn);
      return promo;
    }

    function buildStatusBox(data, statusKind) {
      if (statusKind === "waiting") {
        var waitBox = el("div", "device-banner device-banner--info");
        waitBox.setAttribute("role", "status");
        waitBox.appendChild(el("div", "device-banner-title", t("waiting_title")));
        if (data.code) {
          waitBox.appendChild(el("div", "device-banner-code", data.code));
        }
        waitBox.appendChild(el("div", "device-request-hint", t("waiting_hint")));
        return waitBox;
      }
      if (statusKind === "rejected" || statusKind === "expired" || statusKind === "removed") {
        var warnBox = el("div", "device-banner device-banner--warn");
        warnBox.appendChild(el("div", "device-banner-text", data.warning || t("status_" + statusKind)));
        var actRow = el("div", "device-banner-actions");
        var reconnectBtn = el("button", "devices-enable-btn", t("reconnect_btn"));
        reconnectBtn.addEventListener("click", function () {
          openReconnectModal();
        });
        actRow.appendChild(reconnectBtn);
        warnBox.appendChild(actRow);
        if (data.key && data.tail) {
          var resetLink = el("button", "device-link-btn", t("reset_link"));
          resetLink.addEventListener("click", function () {
            openResetModal(data.key, data.tail, data.devices || []);
          });
          warnBox.appendChild(resetLink);
        }
        return warnBox;
      }
      var dangerBox = el("div", "device-banner device-banner--danger");
      dangerBox.setAttribute("role", "alert");
      dangerBox.appendChild(el("div", "device-banner-title",
        statusKind === "reset" ? t("status_reset_title") : t("status_alarm_title")));
      if (data.warning) {
        dangerBox.appendChild(el("div", "device-banner-text", data.warning));
      }
      dangerBox.appendChild(el("div", "device-request-hint", t("sending_paused")));
      return dangerBox;
    }

    function buildNotices(notices, noticeIds) {
      var noticeList = el("div", "device-notices");
      noticeList.setAttribute("role", "status");
      notices.forEach(function (note, index) {
        if (!note) return;
        var item = el("div", "device-notice-item");
        item.appendChild(el("span", "", note));
        var id = noticeIds && noticeIds[index];
        if (id) {
          var close = el("button", "icon-close device-notice-close");
          close.title = t("close");
          close.setAttribute("aria-label", close.title);
          close.appendChild(svgIcon(14, null, [["path", { d: "M5 5l14 14M19 5L5 19" }]]));
          close.addEventListener("click", function () {
            close.disabled = true;
            window.DotBridgeData.devicesDismissNotice(id).then(function (res) {
              if (!res || !res.ok) {
                close.disabled = false;
                toast((res && res.error) || t("op_failed"));
                return;
              }
              refresh();
            }).catch(function () {
              close.disabled = false;
              toast(t("op_failed"));
            });
          });
          item.appendChild(close);
        }
        noticeList.appendChild(item);
      });
      return noticeList;
    }

    function buildRequestCard(req) {
      var card = el("div", "device-request-card");
      var title = el("div", "device-request-title");
      title.appendChild(systemIcon(req.system, 14));
      title.appendChild(el("bdi", "", t("req_title", { name: req.name || "" })));
      card.appendChild(title);

      card.appendChild(el("div", "device-request-code", req.code || ""));
      card.appendChild(el("div", "device-request-hint", t("req_hint")));

      var actions = el("div", "device-request-actions");
      var approveBtn = el("button", "device-btn-approve", t("approve_btn"));
      var rejectBtn = el("button", "device-btn-reject", t("reject_btn"));

      approveBtn.addEventListener("click", function () {
        promptRequestDecision("approve", req, approveBtn, rejectBtn);
      });
      rejectBtn.addEventListener("click", function () {
        promptRequestDecision("reject", req, rejectBtn, approveBtn);
      });

      actions.appendChild(approveBtn);
      actions.appendChild(rejectBtn);
      card.appendChild(actions);
      return card;
    }

    function buildDeviceRow(dev, statusKind, activeDeviceId) {
      var isLocal = Boolean(dev.local);
      var isActiveState = statusKind === "active";
      var isSelected = Boolean(activeDeviceId && activeDeviceId === dev.id);
      var row = el("button",
        "nav-item device-nav-item" +
        (isLocal ? " is-local" : "") +
        (!isActiveState ? " is-paused" : "") +
        (isSelected ? " is-active" : ""));

      row.disabled = !isActiveState;
      row.setAttribute("data-device-id", dev.id);

      var iconBox = el("span", "device-sys-icon");
      iconBox.appendChild(systemIcon(dev.system, 14));

      var copy = el("span", "device-row-copy");
      var top = el("span", "device-row-top");
      var labelText = isLocal ? t("local_memo_label") : (dev.name || dev.id);
      var nameEl = el("bdi", "nav-item-label device-row-name", labelText);
      nameEl.title = isLocal && dev.name ? (labelText + " (" + dev.name + ")") : labelText;
      top.appendChild(nameEl);

      var previewText = typeof dev.last_preview === "string" ? dev.last_preview.trim() : "";
      var rel = formatRelativeTime(getLang(), dev.last_at || dev.last_activity);
      var subParts = [];
      if (previewText) {
        subParts.push(previewText);
      } else {
        if (dev.system) subParts.push(systemLabel(dev.system));
        if (rel) subParts.push(rel);
      }
      var subEl = el("span", "device-row-sub", subParts.join(" · "));
      if (previewText) {
        subEl.title = previewText;
      } else if (dev.last_activity) {
        subEl.title = t("activity_tooltip", { time: formatMessageTime(dev.last_activity) || dev.last_activity });
      }
      copy.appendChild(top);
      copy.appendChild(subEl);

      row.appendChild(iconBox);
      row.appendChild(copy);

      if (typeof dev.unread === "number" && dev.unread > 0) {
        var cnt = el("span", "pill-new device-unread-pill", dev.unread > 99 ? "99+" : String(dev.unread));
        cnt.setAttribute("aria-label", dev.unread + " " + t("unread_badge"));
        row.appendChild(cnt);
      }

      row.addEventListener("click", function () {
        st.menuOpen = false;
        if (typeof host.onOpenDevice === "function") {
          host.onOpenDevice(dev);
        }
      });
      return row;
    }

    /* ====== Request Approve / Reject Two-Step Flow ====== */

    function promptRequestDecision(action, req, btn, otherBtn) {
      var values = { id: req.id, request_hash: req.request_hash };
      btn.disabled = true;
      if (otherBtn) otherBtn.disabled = true;
      window.DotBridgeData.devicesPreview(action, values).then(function (preview) {
        btn.disabled = false;
        if (otherBtn) otherBtn.disabled = false;
        if (!preview || preview.ok === false) {
          toast((preview && preview.error) || t("op_failed"));
          refresh();
          return;
        }
        var shownReq = preview.request || req;
        modalHost.open({
          title: t(action === "approve" ? "approve_preview_title" : "reject_preview_title", { name: shownReq.name || req.name || "" }),
          confirmLabel: action === "approve" ? t("approve_confirm_btn") : t("reject_confirm_btn"),
          danger: action === "reject",
          blockEnter: true,
          build: function (body) {
            if (action === "approve") {
              body.appendChild(el("div", "device-code-large", shownReq.code || req.code || ""));
            }
            // The backend's warning tells how to check the codes before allowing: not what rejecting means.
            var warnText = action === "approve" ? (preview.warning || t("req_hint")) : t("reject_note");
            if (warnText) {
              body.appendChild(el("div", "device-banner " + (action === "approve" ? "device-banner--warn" : "device-banner--info"), warnText));
            }
            var grid = el("div", "device-kv-grid");
            addKv(grid, t("kv_device_name"), shownReq.name || req.name);
            addKv(grid, t("kv_system"), systemLabel(shownReq.system || req.system));
            if (action === "reject" && shownReq.code) addKv(grid, t("kv_code"), shownReq.code, { mono: true });
            if (shownReq.public) addKv(grid, t("kv_pubkey"), shownReq.public.slice(0, 16) + "…", { mono: true, full: true });
            body.appendChild(grid);
          },
          onConfirm: function (modal) {
            modal.setBusy(true, t("processing"));
            window.DotBridgeData.devicesConfirm(action, values, preview.preview_hash, true).then(function (res) {
              modal.close();
              if (!res || res.ok === false) {
                toast((res && res.error) || t("op_failed"));
                refresh();
                return;
              }
              applyStatus(res);
            }).catch(function () {
              modal.close();
              toast(t("op_failed"));
              refresh();
            });
          }
        });
      }).catch(function () {
        btn.disabled = false;
        if (otherBtn) otherBtn.disabled = false;
        toast(t("op_failed"));
      });
    }

    /* ====== Enable / Discover / Join / Reset Modals ====== */

    var onboarding = createDeviceOnboarding({
      modalHost: modalHost,
      getLang: getLang,
      t: t,
      toast: toast,
      getStatus: function () { return st.status; },
      applyStatus: applyStatus,
      refresh: refresh,
      setPairing: function (m) { st.pairing = m; },
      setAddGuide: function (m) { st.addGuide = m; }
    });
    var openEnableModal = onboarding.openEnableModal;
    var openReconnectModal = onboarding.openReconnectModal;
    var openResetModal = onboarding.openResetModal;
    var openAddDeviceModal = onboarding.openAddDeviceModal;

    function openManageFilesModal() {
      var data = st.status || {};
      var isActive = data.status === "active";
      var me = data.me || "";
      var devices = Array.isArray(data.devices) ? data.devices : [];
      var deviceById = {};
      devices.forEach(function (d) { if (d && d.id) deviceById[d.id] = d; });

      var filesList = [];
      var selected = new Set();
      var deleteBtn = null;

      var modal = modalHost.open({
        title: t("files_manage_title"),
        extraClass: "device-modal--wide",
        hideConfirm: true,
        cancelLabel: t("close"),
        build: function (body) {
          body.appendChild(el("div", "device-dialog-hint", t("files_loading")));
        }
      });
      if (!modal) return;

      function syncDeleteButton() {
        if (!deleteBtn) return;
        var n = selected.size;
        deleteBtn.disabled = !isActive || n === 0;
        deleteBtn.textContent = n > 0 ? t("files_delete_btn_n", { count: n }) : t("files_delete_btn");
      }

      function renderFileList() {
        clearChildren(modal.body);
        clearChildren(modal.controls);
        modal.controls.appendChild(modal.cancelBtn);

        if (!filesList.length) {
          modal.body.appendChild(el("div", "device-files-empty", t("files_empty")));
          deleteBtn = null;
          return;
        }

        var totalBytes = filesList.reduce(function (sum, f) { return sum + (typeof f.size === "number" ? f.size : 0); }, 0);
        var selectedBytes = filesList.reduce(function (sum, f) {
          return sum + (selected.has(f.id) && typeof f.size === "number" ? f.size : 0);
        }, 0);

        var summaryBar = el("div", "device-files-summary");
        var summaryLeft = el("div", "device-files-summary-copy");
        summaryLeft.appendChild(el("div", "device-files-summary-main",
          t("files_summary", { count: filesList.length, size: formatBytes(totalBytes) })));
        if (selected.size > 0) {
          summaryLeft.appendChild(el("div", "device-files-summary-sel",
            t("files_selected_count", { count: selected.size, size: formatBytes(selectedBytes) })));
        }
        summaryBar.appendChild(summaryLeft);

        var selectAllLabel = el("label", "device-files-check-all");
        var selectAllCb = document.createElement("input");
        selectAllCb.type = "checkbox";
        selectAllCb.className = "device-files-checkbox";
        selectAllCb.checked = selected.size === filesList.length && filesList.length > 0;
        selectAllCb.indeterminate = selected.size > 0 && selected.size < filesList.length;
        selectAllCb.disabled = !isActive;
        selectAllCb.addEventListener("change", function () {
          if (selectAllCb.checked) {
            filesList.forEach(function (f) { selected.add(f.id); });
          } else {
            selected.clear();
          }
          renderFileList();
        });
        selectAllLabel.appendChild(selectAllCb);
        selectAllLabel.appendChild(el("span", "", t("files_select_all")));
        summaryBar.appendChild(selectAllLabel);
        modal.body.appendChild(summaryBar);

        /* Group files by peer device (preserving time descending order inside each group) */
        var groupsOrder = [];
        var groupsMap = {};
        filesList.forEach(function (f) {
          var peerId = (me && f.sender === me) ? (f.to || f.sender || "") : (f.sender || f.to || "");
          var gKey = peerId || "_other";
          if (!groupsMap[gKey]) {
            var dev = deviceById[peerId];
            groupsMap[gKey] = {
              key: gKey,
              name: (dev && dev.name) || t("files_unknown_device"),
              system: dev && dev.system,
              items: [],
              total: 0
            };
            groupsOrder.push(groupsMap[gKey]);
          }
          groupsMap[gKey].items.push(f);
          groupsMap[gKey].total += typeof f.size === "number" ? f.size : 0;
        });

        var container = el("div", "device-files-groups");
        groupsOrder.forEach(function (grp) {
          var gBox = el("div", "device-files-group");
          var gHead = el("div", "device-files-group-head");
          var gLeft = el("div", "device-files-group-left");
          var gIcon = el("span", "device-sys-icon");
          gIcon.appendChild(systemIcon(grp.system, 13));
          gLeft.appendChild(gIcon);
          gLeft.appendChild(el("bdi", "device-files-group-name", grp.name));
          gHead.appendChild(gLeft);
          gHead.appendChild(el("span", "device-files-group-meta",
            t("files_group_count", { count: grp.items.length, size: formatBytes(grp.total) })));
          gBox.appendChild(gHead);

          var gList = el("div", "device-files-list");
          grp.items.forEach(function (f) {
            var isChecked = selected.has(f.id);
            var row = el("label", "device-file-manage-row" + (isChecked ? " is-selected" : ""));
            var cb = document.createElement("input");
            cb.type = "checkbox";
            cb.className = "device-files-checkbox";
            cb.checked = isChecked;
            cb.disabled = !isActive;
            cb.addEventListener("change", function () {
              if (cb.checked) selected.add(f.id);
              else selected.delete(f.id);
              renderFileList();
            });
            row.appendChild(cb);
            row.appendChild(buildFileKindBadge(f.kind, true));

            var info = el("div", "device-file-manage-info");
            var nameEl = el("div", "device-file-manage-name", middleEllipsis(f.name, 34));
            nameEl.title = f.name || "";
            info.appendChild(nameEl);

            var metaParts = [];
            if (me && f.sender) {
              metaParts.push(f.sender === me ? t("files_dir_out") : t("files_dir_in"));
            }
            if (f.at) metaParts.push(formatMessageTime(f.at));
            metaParts.push(formatBytes(f.size));
            info.appendChild(el("div", "device-file-manage-meta", metaParts.join(" · ")));
            row.appendChild(info);
            gList.appendChild(row);
          });
          gBox.appendChild(gList);
          container.appendChild(gBox);
        });
        modal.body.appendChild(container);

        deleteBtn = el("button", "btn-danger device-modal-confirm", t("files_delete_btn"));
        deleteBtn.addEventListener("click", function () {
          var ids = filesList.filter(function (f) { return selected.has(f.id); }).map(function (f) { return f.id; });
          if (!ids.length) return;
          deleteBtn.disabled = true;
          deleteBtn.textContent = t("processing");
          window.DotBridgeData.deviceFilesDelete(ids).then(function (preview) {
            if (!modal.isOpen()) return;
            if (!preview || preview.ok === false || !preview.preview_hash) {
              syncDeleteButton();
              toast((preview && preview.error) || t("op_failed"));
              return;
            }
            modal.close();
            openCloudDeleteConfirmModal(ids, preview, function () {
              openManageFilesModal();
            });
          }).catch(function () {
            if (!modal.isOpen()) return;
            syncDeleteButton();
            toast(t("op_failed"));
          });
        });
        syncDeleteButton();
        modal.controls.appendChild(deleteBtn);
      }

      window.DotBridgeData.deviceFilesList().then(function (res) {
        if (!modal.isOpen()) return;
        if (!res || res.ok === false) {
          clearChildren(modal.body);
          modal.body.appendChild(el("div", "device-dialog-error", (res && res.error) || t("op_failed")));
          return;
        }
        filesList = Array.isArray(res.files) ? res.files : [];
        renderFileList();
      }).catch(function () {
        if (!modal.isOpen()) return;
        clearChildren(modal.body);
        modal.body.appendChild(el("div", "device-dialog-error", t("op_failed")));
      });
    }

    function openCloudDeleteConfirmModal(ids, preview, onDone) {
      var list = Array.isArray(preview.files) ? preview.files : [];
      var totalSize = list.reduce(function (n, f) { return n + (typeof f.size === "number" ? f.size : 0); }, 0);
      modalHost.open({
        title: t("files_delete_confirm_title"),
        confirmLabel: t("files_delete_confirm_btn"),
        danger: true,
        blockEnter: true,
        build: function (body) {
          var warn = el("div", "device-banner device-banner--danger",
            preview.warning || t("files_delete_warning"));
          warn.setAttribute("role", "alert");
          body.appendChild(warn);

          if (list.length) {
            body.appendChild(el("div", "device-dialog-hint",
              t("files_summary", { count: list.length, size: formatBytes(totalSize) })));
            var ul = el("ul", "device-delete-file-list");
            list.forEach(function (f) {
              var li = el("li", "device-delete-file-item");
              var nEl = el("span", "device-delete-file-name", f.name || f.id);
              nEl.title = f.name || f.id;
              li.appendChild(nEl);
              li.appendChild(el("span", "device-delete-file-size", formatBytes(f.size)));
              ul.appendChild(li);
            });
            body.appendChild(ul);
          }
        },
        onConfirm: function (cModal) {
          cModal.setBusy(true, t("processing"));
          window.DotBridgeData.deviceFilesDelete(ids, preview.preview_hash, true).then(function (res) {
            cModal.close();
            if (!res || res.ok === false) {
              toast((res && res.error) || t("op_failed"));
              return;
            }
            toast(t("files_delete_done", { count: ids.length }));
            refresh();
            if (typeof onDone === "function") onDone();
          }).catch(function () {
            cModal.close();
            toast(t("op_failed"));
          });
        }
      });
    }

    function openManageDevicesModal() {
      var data = st.status || {};
      var isActive = data.status === "active";
      var modal = modalHost.open({
        title: t("manage_title"),
        hideConfirm: true,
        cancelLabel: t("close"),
        build: function (body) {
          if (data.key) {
            body.appendChild(el("div", "device-dialog-hint", t("manage_repo", { repo: data.key })));
          }
          if (!isActive && data.warning) {
            body.appendChild(el("div", "device-banner device-banner--danger", data.warning));
          }
          var list = el("div", "device-manage-list");
          var devs = Array.isArray(data.devices) ? data.devices : [];
          devs.forEach(function (dev) {
            var row = el("div", "device-manage-row");
            var info = el("div", "device-manage-info");
            var icon = el("span", "device-sys-icon");
            icon.appendChild(systemIcon(dev.system, 14));

            var copy = el("div", "device-row-copy");
            var top = el("div", "device-row-top");
            top.appendChild(el("bdi", "device-row-name", dev.name || dev.id));
            if (dev.local) top.appendChild(el("span", "device-local-tag", t("local_tag")));

            var rel = formatRelativeTime(getLang(), dev.last_activity);
            var meta = [systemLabel(dev.system), rel || t("activity_none")].filter(Boolean).join(" · ");
            copy.appendChild(top);
            copy.appendChild(el("span", "device-row-sub", meta));
            info.appendChild(icon);
            info.appendChild(copy);
            row.appendChild(info);

            var acts = el("div", "device-manage-actions");
            var renameBtn = el("button", "btn-soft device-btn-sm", t("rename_btn"));
            renameBtn.disabled = !isActive;
            renameBtn.addEventListener("click", function () {
              modal.close();
              openRenameModal(dev);
            });
            var removeBtn = el("button", "device-btn-danger device-btn-sm", t("remove_btn"));
            removeBtn.disabled = !isActive;
            removeBtn.addEventListener("click", function () {
              promptRemoveDevice(dev, modal, removeBtn);
            });
            acts.appendChild(renameBtn);
            acts.appendChild(removeBtn);
            row.appendChild(acts);
            list.appendChild(row);
          });
          body.appendChild(list);
          if (data.key) {
            var stop = el("details", "device-stop-help");
            stop.appendChild(el("summary", "device-dialog-label", t("stop_title")));
            [t("stop_why"), t("stop_steps", { repo: data.key }), t("stop_effect")].forEach(function (line) {
              stop.appendChild(el("p", "device-dialog-hint", line));
            });
            body.appendChild(stop);
          }
        }
      });
    }

    function openRenameModal(dev) {
      var input;
      var errBox;
      modalHost.open({
        title: t("rename_title"),
        confirmLabel: t("next_btn"),
        build: function (body) {
          var field = el("div", "device-dialog-field");
          input = el("input", "remark-input");
          input.type = "text";
          input.maxLength = 40;
          input.value = dev.name || "";
          field.appendChild(el("label", "device-dialog-label", t("kv_new_name")));
          field.appendChild(input);
          errBox = el("div", "device-dialog-error is-hidden-el");
          errBox.setAttribute("role", "alert");
          field.appendChild(fieldNote(errBox, t("enable_name_hint")));
          body.appendChild(field);
        },
        onConfirm: function (modal) {
          var cleanName = input.value.trim();
          if (!cleanName || cleanName.length > 40) {
            errBox.textContent = t("name_invalid");
            errBox.classList.remove("is-hidden-el");
            input.focus();
            return;
          }
          var values = { id: dev.id, name: cleanName };
          modal.setBusy(true, t("processing"));
          window.DotBridgeData.devicesPreview("rename", values).then(function (preview) {
            if (!preview || preview.ok === false) {
              modal.setBusy(false, t("next_btn"));
              errBox.textContent = (preview && preview.error) || t("op_failed");
              errBox.classList.remove("is-hidden-el");
              return;
            }
            modal.close();
            modalHost.open({
              title: t("rename_preview_title"),
              confirmLabel: t("rename_confirm_btn"),
              blockEnter: true,
              build: function (pBody) {
                var grid = el("div", "device-kv-grid");
                addKv(grid, t("kv_old_name"), (preview.target && preview.target.name) || dev.name);
                addKv(grid, t("kv_new_name"), preview.name || cleanName);
                pBody.appendChild(grid);
              },
              onConfirm: function (pModal) {
                pModal.setBusy(true, t("processing"));
                window.DotBridgeData.devicesConfirm("rename", values, preview.preview_hash, true).then(function (res) {
                  pModal.close();
                  if (!res || res.ok === false) {
                    toast((res && res.error) || t("op_failed"));
                    return;
                  }
                  applyStatus(res);
                }).catch(function () {
                  pModal.close();
                  toast(t("op_failed"));
                });
              }
            });
          }).catch(function () {
            modal.setBusy(false, t("next_btn"));
            errBox.textContent = t("op_failed");
            errBox.classList.remove("is-hidden-el");
          });
        }
      });
      if (input) {
        input.focus();
        input.select();
      }
    }

    // The list of devices (from) stays until the question is there, and gives it its place in one step.
    function promptRemoveDevice(dev, from, btn) {
      var values = { id: dev.id };
      btn.disabled = true;
      window.DotBridgeData.devicesPreview("remove", values).then(function (preview) {
        btn.disabled = false;
        if (!from.isOpen()) return;
        if (!preview || preview.ok === false) {
          toast((preview && preview.error) || t("op_failed"));
          return;
        }
        var target = preview.target || dev;
        var isSelf = Boolean(dev.local || (st.status && target.id === st.status.me));
        from.close();
        modalHost.open({
          title: t("remove_preview_title", { name: target.name || dev.name || "" }),
          confirmLabel: t("remove_confirm_btn"),
          danger: true,
          blockEnter: true,
          build: function (body) {
            var warn = el("div", "device-banner device-banner--danger",
              isSelf ? t("remove_self_warning") : t("remove_warning", { name: target.name || dev.name || "" }));
            warn.setAttribute("role", "alert");
            body.appendChild(warn);

            var grid = el("div", "device-kv-grid");
            addKv(grid, t("kv_device_name"), target.name || dev.name);
            addKv(grid, t("kv_system"), systemLabel(target.system || dev.system));
            if (target.public) addKv(grid, t("kv_pubkey"), target.public.slice(0, 16) + "…", { mono: true, full: true });
            body.appendChild(grid);
          },
          onConfirm: function (modal) {
            modal.setBusy(true, t("processing"));
            window.DotBridgeData.devicesConfirm("remove", values, preview.preview_hash, true).then(function (res) {
              modal.close();
              if (!res || res.ok === false) {
                toast((res && res.error) || t("op_failed"));
                refresh();
                return;
              }
              applyStatus(res);
            }).catch(function () {
              modal.close();
              toast(t("op_failed"));
            });
          }
        });
      }).catch(function () {
        btn.disabled = false;
        toast(t("op_failed"));
      });
    }

    // Redraw the section in a new language once it has been drawn.
    DotBridgeI18n.onChange(function () {
      if (st.drawn) render();
    });

    document.addEventListener("click", function (ev) {
      if (st.menuOpen && sectionEl && !sectionEl.contains(ev.target)) {
        st.menuOpen = false;
        render();
      }
    });

    return {
      refresh: refresh,
      syncActiveHighlight: function () { render(); },
      onLanguageChange: render,
      closeMenu: function () {
        if (!st.menuOpen) return false;
        st.menuOpen = false;
        render();
        return true;
      },
      isMenuOpen: function () { return st.menuOpen; },
      isModalOpen: function () { return modalHost.isOpen(); },
      modalFooter: function () { return modalHost.footer(); },
      closeModal: function () { return modalHost.closeIfAllowed(); },
      getStatus: function () { return st.status; }
    };
  }

  /* ====== Chat Controller (chat.html) ====== */

  function createChatController(host) {
    var modalHost = createModalHost(getLang);

    var st = {
      activePeerId: null,
      status: null,
      messages: [],
      messagesError: "",
      projects: [],
      selectedProjectId: null,
      projectLoadedForPeer: null,
      projectMenuOpen: false,
      activeFilter: "all",
      threadProjects: [],
      pendingFiles: [],
      pendingUid: 0,
      expandedRiskyFiles: new Set(),
      busyFiles: new Set(),
      fileMenuOpen: false,
      dragDepth: 0,
      actionSerial: 0,
      refreshSerial: 0,
      sending: new Map(),
      peerDrafts: new Map(),
      lastFeedSig: "",
      lastSidebarSig: "",
      scrollToLatest: false,
      undoTicker: null,
      // Messages marked as read (or handed off, which may do that) here while their conversation is shown: id ->
      // {handoff: whether they had a handoff button}. Their button row stays as it was until another conversation
      // is shown.
      markedHere: new Map()
    };

    var chatOnboarding = createDeviceOnboarding({
      modalHost: modalHost,
      getLang: getLang,
      t: t,
      toast: toast,
      getStatus: function () { return st.status; },
      applyStatus: function (res) {
        if (res && res.ok !== false) {
          st.status = res;
          renderConversation();
        }
      },
      refresh: function () { return refresh(); }
    });

    function getLang() {
      return resolveLang(typeof host.getLanguage === "function" ? host.getLanguage() : null);
    }

    function t(key, vars) {
      return translate(getLang(), key, vars);
    }

    function toast(msg, duration) {
      if (typeof host.onToast === "function") host.onToast(msg, duration);
    }

    function findDevice(id) {
      if (!st.status || !Array.isArray(st.status.devices) || !id) return null;
      for (var i = 0; i < st.status.devices.length; i += 1) {
        if (st.status.devices[i] && st.status.devices[i].id === id) return st.status.devices[i];
      }
      return null;
    }

    function findProject(id) {
      if (!id || !Array.isArray(st.projects)) return null;
      for (var i = 0; i < st.projects.length; i += 1) {
        if (st.projects[i] && st.projects[i].id === id) return st.projects[i];
      }
      return null;
    }

    function displayDeviceName(dev, fallbackId) {
      if (dev && dev.local) return t("local_memo_label");
      return (dev && dev.name) || fallbackId || "";
    }

    function canSend() {
      var peer = findDevice(st.activePeerId);
      return Boolean(st.status && st.status.status === "active" && peer);
    }

    function isSending() {
      return st.sending.has(st.activePeerId);
    }

    function pendingItemError(item, idx) {
      if (!item) return t("file_err_name");
      if (item.isDir) return t("file_err_folder");
      if (typeof item.size === "number" && item.size > FILE_MAX_BYTES) return t("file_err_size");
      if (idx >= FILE_MAX_COUNT) return t("file_err_count");
      if (!item.name || item.name.length > 255 || /\.\.|[<>:"|?*]/.test(item.name)) return t("file_err_name");
      if (item.customErr) return item.customErr;
      return "";
    }

    function hasInvalidPendingFiles() {
      for (var i = 0; i < st.pendingFiles.length; i += 1) {
        if (!st.pendingFiles[i].path || pendingItemError(st.pendingFiles[i], i)) return true;
      }
      return false;
    }

    function hideDropOverlay() {
      st.dragDepth = 0;
      if (host.deviceDropOverlayEl) {
        host.deviceDropOverlayEl.classList.add("is-hidden-el");
        host.deviceDropOverlayEl.setAttribute("aria-hidden", "true");
      }
    }

    function showDropOverlay() {
      if (!host.deviceDropOverlayEl || !st.activePeerId || !canSend()) return;
      var dev = findDevice(st.activePeerId);
      var peerName = displayDeviceName(dev, st.activePeerId);
      if (host.deviceDropIconEl) {
        clearChildren(host.deviceDropIconEl);
        host.deviceDropIconEl.appendChild(uploadCloudIcon(32));
      }
      if (host.deviceDropTitleEl) {
        host.deviceDropTitleEl.textContent = t("drop_overlay_title", { name: peerName });
      }
      if (host.deviceDropSubEl) {
        host.deviceDropSubEl.textContent = t("drop_overlay_sub");
      }
      host.deviceDropOverlayEl.classList.remove("is-hidden-el");
      host.deviceDropOverlayEl.setAttribute("aria-hidden", "false");
    }

    function closeProjectMenu() {
      if (!st.projectMenuOpen) return false;
      st.projectMenuOpen = false;
      if (host.deviceProjectMenuEl) host.deviceProjectMenuEl.classList.add("is-hidden-el");
      if (host.deviceProjectBtnEl) host.deviceProjectBtnEl.setAttribute("aria-expanded", "false");
      return true;
    }

    function closeFileMenu() {
      if (!st.fileMenuOpen) return false;
      st.fileMenuOpen = false;
      if (host.deviceFileMenuEl) {
        host.deviceFileMenuEl.classList.remove("is-open");
        host.deviceFileMenuEl.setAttribute("aria-hidden", "true");
        clearChildren(host.deviceFileMenuEl);
      }
      return true;
    }

    function leavePeer() {
      if (!st.activePeerId) return;
      st.markedHere.clear();
      // A late response must not revive a dialog, even after switching back to this peer.
      st.actionSerial += 1;
      st.refreshSerial += 1;
      window.DotBridgeHandoff.leave();
      closeProjectMenu();
      closeFileMenu();
      hideDropOverlay();
      modalHost.dismiss();
      clearChildren(host.chatFeedEl);
      st.peerDrafts.set(st.activePeerId, {
        text: host.composerInputEl.value,
        pendingFiles: st.pendingFiles.slice()
      });
    }

    function restoreDraft(peerId) {
      var saved = st.peerDrafts.get(peerId);
      host.composerInputEl.value = saved ? saved.text : "";
      st.pendingFiles = saved && Array.isArray(saved.pendingFiles) ? saved.pendingFiles.slice() : [];
    }

    function syncSidebarLayout() {
      if (!host.chatWindowEl) return;
      var winW = host.chatWindowEl.clientWidth || window.innerWidth || 0;
      host.chatWindowEl.classList.toggle("is-sidebar-narrow", winW > 0 && winW <= 580);
    }

    function enter(peerId) {
      if (!peerId) return;
      var changed = st.activePeerId !== peerId;
      if (changed) leavePeer();
      st.activePeerId = peerId;
      if (host.chatWindowEl) host.chatWindowEl.classList.add("is-device-mode");
      syncSidebarLayout();
      if (changed) {
        st.messages = [];
        st.messagesError = "";
        st.activeFilter = "all";
        st.threadProjects = [];
        st.selectedProjectId = null;
        st.projectLoadedForPeer = null;
        st.lastFeedSig = "";
        st.lastSidebarSig = "";
        st.scrollToLatest = true;
        st.expandedRiskyFiles.clear();
        restoreDraft(peerId);
      }
      renderComposer();
    }

    function exit() {
      if (!st.activePeerId) return;
      leavePeer();
      st.activePeerId = null;
      st.lastFeedSig = "";
      st.lastSidebarSig = "";
      if (host.chatWindowEl) {
        host.chatWindowEl.classList.remove("is-device-mode");
        host.chatWindowEl.classList.remove("is-sidebar-narrow");
      }
      if (host.chatBadgeEl) host.chatBadgeEl.classList.remove("device-head-badge");
      if (host.deviceFilterBarEl) host.deviceFilterBarEl.classList.add("is-hidden-el");
      if (host.composerInputEl) host.composerInputEl.disabled = false;
      if (host.composerSendEl) host.composerSendEl.disabled = false;
      if (typeof host.renderComposerChrome === "function") host.renderComposerChrome();
    }

    function mergeThreadProjects(messages, replaceAll) {
      var map = {};
      var ordered = [];
      if (!replaceAll) {
        st.threadProjects.forEach(function (item) {
          if (item && item.name && !map[item.name]) {
            map[item.name] = item;
            ordered.push(item);
          }
        });
      }
      (messages || []).forEach(function (m) {
        if (m && m.project && typeof m.project.name === "string" && m.project.name.trim()) {
          var pName = m.project.name.trim();
          if (!map[pName]) {
            var matched = null;
            for (var i = 0; i < st.projects.length; i += 1) {
              if (st.projects[i] && st.projects[i].name === pName) {
                matched = st.projects[i];
                break;
              }
            }
            var entry = { key: matched ? matched.id : pName, name: pName };
            map[pName] = entry;
            ordered.push(entry);
          }
        }
      });
      st.threadProjects = ordered;
    }

    function switchPeer(nextPeerId) {
      if (!nextPeerId || nextPeerId === st.activePeerId) return;
      refresh(nextPeerId);
      if (window.DotBridgeData && typeof window.DotBridgeData.openDeviceChat === "function") {
        Promise.resolve(window.DotBridgeData.openDeviceChat(nextPeerId)).catch(function () {});
      }
    }

    function refresh(peerId) {
      var target = peerId || st.activePeerId;
      if (!target) return Promise.resolve(false);
      enter(target);
      var ticket = ++st.refreshSerial;
      var needProjectGet = st.projectLoadedForPeer !== target;
      var statusReq = window.DotBridgeData.devicesStatus();
      var projListReq = (window.DotBridgeData && typeof window.DotBridgeData.projectsList === "function")
        ? Promise.resolve(window.DotBridgeData.projectsList()).catch(function () { return null; })
        : Promise.resolve(null);
      var peerProjReq = (needProjectGet && window.DotBridgeData && typeof window.DotBridgeData.deviceProjectGet === "function")
        ? Promise.resolve(window.DotBridgeData.deviceProjectGet(target)).catch(function () { return null; })
        : Promise.resolve(null);

      return Promise.all([statusReq, projListReq, peerProjReq]).then(function (arr) {
        if (ticket !== st.refreshSerial) return false;
        var statusRes = arr[0];
        var projRes = arr[1];
        var peerProjRes = arr[2];
        st.status = statusRes && statusRes.ok !== false ? statusRes : null;
        if (projRes && projRes.ok !== false && Array.isArray(projRes.projects)) {
          st.projects = projRes.projects;
        }
        if (needProjectGet) {
          st.projectLoadedForPeer = target;
          st.selectedProjectId = (peerProjRes && peerProjRes.ok !== false && peerProjRes.project_id)
            ? peerProjRes.project_id
            : null;
        }
        if (!canSend()) {
          st.actionSerial += 1;
          closeProjectMenu();
          closeFileMenu();
          hideDropOverlay();
          modalHost.dismiss();
          st.messages = [];
          st.messagesError = (st.status && st.status.warning) || t("peer_offline_feed");
          renderConversation();
          return true;
        }
        return window.DotBridgeData.devicesMessages(target, st.activeFilter || "all").then(function (msgRes) {
          if (ticket !== st.refreshSerial) return false;
          if (!msgRes || msgRes.ok === false) {
            st.messagesError = (msgRes && msgRes.error) || {key: "messages_load_failed"};
          } else {
            st.messagesError = "";
            st.messages = Array.isArray(msgRes.messages) ? msgRes.messages : [];
            mergeThreadProjects(st.messages, st.activeFilter === "all");
          }
          renderConversation();
          return true;
        });
      }).catch(function () {
        if (ticket === st.refreshSerial) {
          st.messagesError = {key: "messages_load_failed"};
          renderConversation();
        }
        return false;
      });
    }

    /* ====== Pending Files & Composer Attachments ====== */

    function addPendingItem(entry) {
      var item = {
        uid: ++st.pendingUid,
        name: String(entry.name || ""),
        size: typeof entry.size === "number" ? entry.size : null,
        path: typeof entry.path === "string" ? entry.path : "",
        kind: entry.kind || inferFileKind(entry.name),
        isDir: Boolean(entry.isDir),
        thumb: entry.thumb || null,
        customErr: entry.customErr || ""
      };
      st.pendingFiles.push(item);
      return item;
    }

    function attachImagePreview(fileObj, item) {
      if (!fileObj || !item || item.isDir || item.kind !== "image") return;
      if (typeof fileObj.size === "number" && fileObj.size > 15 * 1024 * 1024) return;
      if (typeof FileReader === "undefined") return;
      try {
        var reader = new FileReader();
        reader.onload = function () {
          if (typeof reader.result === "string" && reader.result.indexOf("data:image/") === 0) {
            item.thumb = reader.result;
            renderPendingFiles();
          }
        };
        reader.readAsDataURL(fileObj);
      } catch (_err) {
        // Ignore preview generation failure
      }
    }

    function cancelPending(item) {
      item.cancelled = true;
      if (item.stageId) {
        window.DotBridgeData.deviceStageCancel(item.stageId);
        item.stageId = null;
      }
    }

    function readChunk(blob) {
      return new Promise(function (resolve, reject) {
        var reader = new FileReader();
        reader.onload = function () { resolve(reader.result.split(",")[1]); };
        reader.onerror = reader.onabort = reject;
        reader.readAsDataURL(blob);
      });
    }

    // Bound bridge memory to one base64 chunk even for multi-file drops.
    var readQueue = Promise.resolve();

    async function prepareFile(item, file, paths, index) {
      var api = window.DotBridgeData;
      try {
        var nativePath = paths && (await paths)[index];
        if (item.cancelled) return;
        if (nativePath) {
          item.path = nativePath;
          return;
        }
        var read = function () { return stageFile(api, item, file); };
        readQueue = readQueue.then(read, read);
        await readQueue;
      } catch (_err) {
        if (!item.cancelled) {
          item.customErr = t("file_err_read");
          cancelPending(item);
        }
      } finally {
        item.progressEl = null;
        if (st.pendingFiles.includes(item)) renderComposer();
      }
    }

    async function stageFile(api, item, file) {
      if (item.cancelled) return;
      var begin = await api.deviceStageBegin(item.name, file.size);
      if (!begin.ok || !begin.stage_id) throw new Error();
      item.stageId = begin.stage_id;
      if (item.cancelled) return cancelPending(item);
      var chunkSize = 4 * 1024 * 1024;
      for (var offset = 0; offset < file.size; offset += chunkSize) {
        var end = Math.min(offset + chunkSize, file.size);
        var encoded = await readChunk(file.slice(offset, end));
        if (item.cancelled) return;
        var chunk = await api.deviceStageChunk(item.stageId, offset, encoded);
        if (item.cancelled) return;
        if (!chunk.ok) throw new Error();
        var percent = Math.floor(end * 100 / file.size);
        if (item.progress !== percent) {
          item.progress = percent;
          if (item.progressEl) item.progressEl.textContent = t("file_reading", { progress: percent });
        }
      }
      var result = await api.deviceStageFinish(item.stageId);
      if (!result.ok || !result.path) throw new Error();
      item.path = result.path;
    }

    function addBrowserFileList(fileList, entryList, paths) {
      if (!fileList || !fileList.length || isSending()) return;
      Array.from(fileList).forEach(function (file, i) {
        if (!file) return;
        var entry = entryList && entryList[i];
        var item = addPendingItem({
          name: file.name || (entry && entry.name) || formatScreenshotName(getLang()),
          size: file.size,
          path: file.pywebviewFullPath || file.path,
          isDir: entry && entry.isDirectory
        });
        if (pendingItemError(item, 0)) return;
        attachImagePreview(file, item);
        if (!item.path) {
          item.progress = 0;
          item.startReading = function () { prepareFile(item, file, paths, i); };
        }
      });
      startPendingReads();
    }

    function startPendingReads() {
      st.pendingFiles.slice(0, FILE_MAX_COUNT).forEach(function (item) {
        if (item.startReading) {
          item.startReading();
          delete item.startReading;
        }
      });
      renderComposer();
    }

    function addNativePickedFiles(rows) {
      if (!Array.isArray(rows) || !rows.length) return;
      rows.forEach(function (row) {
        if (!row) return;
        if (typeof row === "string") {
          var fname = row.replace(/\\/g, "/").split("/").pop() || row;
          addPendingItem({ name: fname, size: null, path: row, isDir: false });
        } else if (typeof row === "object") {
          var p = typeof row.path === "string" ? row.path : "";
          var n = row.name || (p ? p.replace(/\\/g, "/").split("/").pop() : "");
          addPendingItem({
            name: n,
            size: typeof row.size === "number" ? row.size : null,
            path: p,
            kind: row.kind,
            isDir: Boolean(row.is_dir || row.isDir)
          });
        }
      });
      renderComposer();
    }

    function renderPendingFiles() {
      var box = host.devicePendingFilesEl;
      if (!box) return;
      var writable = canSend();
      if (!writable || !st.pendingFiles.length) {
        box.classList.add("is-hidden-el");
        clearChildren(box);
        return;
      }
      box.classList.remove("is-hidden-el");
      box.setAttribute("aria-label", t("pending_list_aria"));
      clearChildren(box);

      var head = el("div", "device-pending-head");
      var overCount = st.pendingFiles.length > FILE_MAX_COUNT;
      head.appendChild(el("span", "device-pending-count" + (overCount ? " is-error" : ""),
        t("pending_count", { count: st.pendingFiles.length })));
      var clearBtn = el("button", "device-pending-clear", t("pending_clear_all"));
      clearBtn.disabled = isSending();
      clearBtn.addEventListener("click", function () {
        if (isSending()) return;
        st.pendingFiles.forEach(cancelPending);
        st.pendingFiles = [];
        renderComposer();
      });
      head.appendChild(clearBtn);
      box.appendChild(head);

      var list = el("div", "device-pending-list");
      st.pendingFiles.forEach(function (item, idx) {
        var err = pendingItemError(item, idx);
        var chip = el("div", "device-pending-chip" + (err ? " is-error" : ""));
        chip.title = item.name + (err ? " (" + err + ")" : "");

        if (item.thumb && item.thumb.indexOf("data:image/") === 0) {
          var img = document.createElement("img");
          img.className = "device-pending-thumb";
          img.src = item.thumb;
          img.alt = "";
          chip.appendChild(img);
        } else if (item.isDir) {
          var dirBadge = el("span", "device-ftype-badge device-ftype--other is-compact");
          dirBadge.appendChild(folderIcon(14));
          chip.appendChild(dirBadge);
        } else {
          chip.appendChild(buildFileKindBadge(item.kind, true));
        }

        var copy = el("div", "device-pending-chip-copy");
        copy.appendChild(el("div", "device-pending-chip-name", middleEllipsis(item.name, 24)));
        if (err) {
          copy.appendChild(el("div", "device-pending-chip-err", err));
        } else if (!item.path) {
          item.progressEl = el("div", "device-pending-chip-size", t("file_reading", { progress: item.progress }));
          copy.appendChild(item.progressEl);
        } else if (typeof item.size === "number") {
          copy.appendChild(el("div", "device-pending-chip-size", formatBytes(item.size)));
        }
        chip.appendChild(copy);

        var rmBtn = el("button", "device-pending-chip-rm", "✕");
        rmBtn.setAttribute("aria-label", t("pending_remove_aria", { name: item.name }));
        rmBtn.disabled = isSending();
        rmBtn.addEventListener("click", function () {
          if (isSending()) return;
          cancelPending(item);
          st.pendingFiles = st.pendingFiles.filter(function (f) { return f.uid !== item.uid; });
          startPendingReads();
        });
        chip.appendChild(rmBtn);
        list.appendChild(chip);
      });
      box.appendChild(list);
    }

    /* ====== Left Sidebar (WeChat style) ====== */

    function renderSidebar() {
      if (!host.deviceSidebarEl || !host.deviceSidebarListEl) return;
      syncSidebarLayout();
      host.deviceSidebarEl.setAttribute("aria-label", t("sidebar_aria"));
      var devices = (st.status && Array.isArray(st.status.devices)) ? st.status.devices : [];
      var isRegistered = Boolean(st.status && st.status.status !== "disabled" && st.status.me && findDevice(st.status.me));
      var addLabel = isRegistered ? t("sidebar_add_other") : t("sidebar_add_this");

      if (host.deviceSidebarAddBtnEl) {
        if (!host.deviceSidebarAddBtnEl.firstChild) {
          host.deviceSidebarAddBtnEl.appendChild(plusIcon(16));
        }
        host.deviceSidebarAddBtnEl.title = addLabel;
        host.deviceSidebarAddBtnEl.setAttribute("aria-label", addLabel);
      }

      var sig = JSON.stringify([
        getLang(), st.activePeerId, isRegistered,
        devices.map(function (d) {
          return [d.id, d.name, d.local, d.system, d.unread, d.last_preview, d.last_at, d.last_activity];
        })
      ]);
      if (st.lastSidebarSig === sig) return;
      st.lastSidebarSig = sig;

      clearChildren(host.deviceSidebarListEl);
      devices.forEach(function (dev) {
        if (!dev || !dev.id) return;
        var isActive = dev.id === st.activePeerId;
        var label = displayDeviceName(dev, dev.id);
        var preview = (typeof dev.last_preview === "string" && dev.last_preview.trim())
          ? dev.last_preview.trim()
          : t("sidebar_empty_preview");
        var timeStr = formatSidebarTime(getLang(), dev.last_at || dev.last_activity);
        var unreadCount = (typeof dev.unread === "number" && dev.unread > 0) ? dev.unread : 0;

        var row = el("button", "device-sidebar-row" + (isActive ? " is-active" : "") + (dev.local ? " is-local" : ""));
        row.setAttribute("role", "listitem");
        row.setAttribute("data-device-id", dev.id);
        row.title = preview ? (label + "\n" + preview) : label;
        if (isActive) row.setAttribute("aria-current", "true");

        var avatar = el("span", "device-sidebar-avatar");
        avatar.appendChild(systemIcon(dev.system, 16));
        if (unreadCount > 0) {
          avatar.appendChild(el("span", "device-sidebar-dot", unreadCount > 99 ? "99+" : String(unreadCount)));
        }
        row.appendChild(avatar);

        var copy = el("span", "device-sidebar-copy");
        var top = el("span", "device-sidebar-top");
        top.appendChild(el("bdi", "device-sidebar-name", label));
        if (timeStr) {
          top.appendChild(el("span", "device-sidebar-time", timeStr));
        }
        copy.appendChild(top);

        var bottom = el("span", "device-sidebar-bottom");
        bottom.appendChild(el("span", "device-sidebar-preview", preview));
        if (unreadCount > 0) {
          var badge = el("span", "pill-new device-sidebar-unread", unreadCount > 99 ? "99+" : String(unreadCount));
          badge.setAttribute("aria-label", unreadCount + " " + t("unread_badge"));
          bottom.appendChild(badge);
        }
        copy.appendChild(bottom);
        row.appendChild(copy);

        row.addEventListener("click", function () {
          switchPeer(dev.id);
        });
        host.deviceSidebarListEl.appendChild(row);
      });
    }

    /* ====== Project Filter Bar & Project Picker ====== */

    function renderFilterBar() {
      if (!host.deviceFilterBarEl) return;
      var statusKind = (st.status && st.status.status) || "disabled";
      if (!st.activePeerId || statusKind !== "active") {
        host.deviceFilterBarEl.classList.add("is-hidden-el");
        return;
      }
      host.deviceFilterBarEl.classList.remove("is-hidden-el");
      host.deviceFilterBarEl.setAttribute("aria-label", t("project_filter_aria"));
      clearChildren(host.deviceFilterBarEl);

      var pills = [
        { value: "all", label: t("project_filter_all") },
        { value: "none", label: t("project_filter_none") }
      ];
      st.threadProjects.forEach(function (tp) {
        if (tp && tp.name) {
          pills.push({ value: tp.key || tp.name, label: tp.name });
        }
      });

      pills.forEach(function (spec) {
        var active = st.activeFilter === spec.value;
        var btn = el("button", "seg-pill device-filter-pill" + (active ? " is-active" : ""), spec.label);
        btn.setAttribute("role", "tab");
        btn.setAttribute("aria-selected", active ? "true" : "false");
        btn.addEventListener("click", function () {
          if (st.activeFilter === spec.value) return;
          st.activeFilter = spec.value;
          st.scrollToLatest = true;
          renderFilterBar();
          refresh(st.activePeerId);
        });
        host.deviceFilterBarEl.appendChild(btn);
      });
    }

    function setPeerProject(projectId) {
      var nextId = projectId || null;
      st.selectedProjectId = nextId;
      closeProjectMenu();
      renderProjectPicker();
      if (st.activePeerId && window.DotBridgeData && typeof window.DotBridgeData.deviceProjectSet === "function") {
        Promise.resolve(window.DotBridgeData.deviceProjectSet(st.activePeerId, nextId)).catch(function () {});
      }
    }

    function openAddProjectPreviewModal(folderPath) {
      var cleanPath = String(folderPath || "").trim();
      if (!cleanPath || !window.DotBridgeData || typeof window.DotBridgeData.projectAdd !== "function") return;
      window.DotBridgeData.projectAdd(cleanPath, null, false).then(function (preview) {
        if (!preview || preview.ok === false || !preview.preview_hash) {
          toast((preview && preview.error) || t("op_failed"));
          return;
        }
        var proj = preview.project || {};
        modalHost.open({
          title: t("project_add_preview_title"),
          confirmLabel: t("project_add_confirm_btn"),
          blockEnter: true,
          build: function (body) {
            body.appendChild(el("div", "device-dialog-hint", t("project_add_preview_note")));
            var grid = el("div", "device-kv-grid");
            addKv(grid, t("project_add_kv_name"), proj.name || "", { full: true });
            addKv(grid, t("project_add_kv_path"), proj.path || cleanPath, { mono: true, full: true });
            if (proj.repo) {
              addKv(grid, t("project_add_kv_repo"), proj.repo, { mono: true, full: true });
            }
            body.appendChild(grid);
          },
          onConfirm: function (modal) {
            modal.setBusy(true, t("processing"));
            window.DotBridgeData.projectAdd(cleanPath, preview.preview_hash, true).then(function (res) {
              if (!modal.isOpen()) return;
              modal.close();
              if (!res || res.ok === false) {
                toast((res && res.error) || t("op_failed"));
                return;
              }
              var added = res.project || proj;
              if (added && added.id) {
                st.selectedProjectId = added.id;
                if (st.activePeerId && typeof window.DotBridgeData.deviceProjectSet === "function") {
                  Promise.resolve(window.DotBridgeData.deviceProjectSet(st.activePeerId, added.id)).catch(function () {});
                }
              }
              toast(t("project_add_done", { name: (added && added.name) || cleanPath }));
              refresh(st.activePeerId);
            }).catch(function () {
              if (modal.isOpen()) modal.close();
              toast(t("op_failed"));
            });
          }
        });
      }).catch(function () {
        toast(t("op_failed"));
      });
    }

    function openAddProjectManualModal() {
      if (modalHost.isOpen()) return;
      var pathInput = null;
      var errBox = null;
      modalHost.open({
        title: t("project_add_path_title"),
        confirmLabel: t("preview_btn"),
        build: function (body) {
          var field = el("div", "device-dialog-field");
          field.appendChild(el("label", "device-dialog-label", t("project_add_path_label")));
          pathInput = el("input", "remark-input");
          pathInput.type = "text";
          pathInput.spellcheck = false;
          pathInput.placeholder = t("project_add_path_placeholder");
          field.appendChild(pathInput);
          body.appendChild(field);
          errBox = el("div", "device-dialog-error is-hidden-el");
          errBox.setAttribute("role", "alert");
          body.appendChild(errBox);
        },
        onConfirm: function (modal) {
          var val = pathInput ? pathInput.value.trim() : "";
          if (!val) {
            errBox.textContent = t("project_add_path_placeholder");
            errBox.classList.remove("is-hidden-el");
            if (pathInput) pathInput.focus();
            return;
          }
          modal.close();
          openAddProjectPreviewModal(val);
        }
      });
      if (pathInput) pathInput.focus();
    }

    function openAddProjectFolderFlow() {
      closeProjectMenu();
      if (modalHost.isOpen()) return;
      var picker = window.DotBridgeData && (window.DotBridgeData.deviceChooseFolder || window.DotBridgeData.setupChooseFolder);
      if (typeof picker !== "function") {
        openAddProjectManualModal();
        return;
      }
      Promise.resolve(picker("")).then(function (picked) {
        if (picked && typeof picked.path === "string" && picked.path.trim()) {
          openAddProjectPreviewModal(picked.path.trim());
        } else if (picked && picked.unavailable) {
          openAddProjectManualModal();
        } else if (picked && picked.error) {
          toast(picked.error);
        }
      }).catch(function () {
        openAddProjectManualModal();
      });
    }

    function renderProjectMenu() {
      if (!host.deviceProjectMenuEl) return;
      var menu = host.deviceProjectMenuEl;
      menu.setAttribute("aria-label", t("project_menu_aria"));
      clearChildren(menu);

      var noneBtn = el("button", "to-option device-project-opt");
      noneBtn.setAttribute("role", "menuitemradio");
      noneBtn.setAttribute("aria-checked", st.selectedProjectId == null ? "true" : "false");
      noneBtn.appendChild(el("span", "to-check" + (st.selectedProjectId == null ? " is-checked" : ""), st.selectedProjectId == null ? "✓" : ""));
      noneBtn.appendChild(el("span", "device-project-opt-name", t("project_none_opt")));
      noneBtn.addEventListener("click", function (ev) {
        ev.stopPropagation();
        setPeerProject(null);
      });
      menu.appendChild(noneBtn);

      if (st.projects.length > 0) {
        menu.appendChild(el("div", "to-divider"));
        st.projects.forEach(function (proj) {
          if (!proj || !proj.id) return;
          var isSelected = st.selectedProjectId === proj.id;
          var isMissing = proj.exists === false;
          var optBtn = el("button", "to-option device-project-opt" + (isMissing ? " is-missing" : ""));
          optBtn.setAttribute("role", "menuitemradio");
          optBtn.setAttribute("aria-checked", isSelected ? "true" : "false");
          optBtn.title = proj.path || proj.name || "";

          optBtn.appendChild(el("span", "to-check" + (isSelected ? " is-checked" : ""), isSelected ? "✓" : ""));
          var copy = el("span", "device-project-opt-copy");
          var nameRow = el("span", "device-project-opt-top");
          nameRow.appendChild(el("bdi", "device-project-opt-name", proj.name || proj.id));
          if (isMissing) {
            nameRow.appendChild(el("span", "device-project-missing-tag", t("project_missing_tag")));
          }
          copy.appendChild(nameRow);
          if (proj.path) {
            copy.appendChild(el("span", "device-project-opt-path", shortPathLabel(proj.path)));
          }
          optBtn.appendChild(copy);

          optBtn.addEventListener("click", function (ev) {
            ev.stopPropagation();
            setPeerProject(proj.id);
          });
          menu.appendChild(optBtn);
        });
      }

      menu.appendChild(el("div", "to-divider"));
      var addBtn = el("button", "to-option device-project-opt device-project-opt--add");
      addBtn.setAttribute("role", "menuitem");
      var addIc = el("span", "device-project-add-icon");
      addIc.appendChild(folderIcon(13));
      addBtn.appendChild(addIc);
      addBtn.appendChild(el("span", "device-project-opt-name", t("project_add_opt")));
      addBtn.addEventListener("click", function (ev) {
        ev.stopPropagation();
        openAddProjectFolderFlow();
      });
      menu.appendChild(addBtn);
    }

    function renderProjectPicker() {
      if (!host.deviceProjectBtnEl || !host.deviceProjectLabelEl) return;
      var writable = canSend();
      var chosen = findProject(st.selectedProjectId);
      var label = t("project_chip_prefix") + (chosen ? chosen.name : t("project_none_short"));
      host.deviceProjectLabelEl.textContent = label;
      host.deviceProjectBtnEl.title = chosen && chosen.path ? (chosen.name + " · " + chosen.path) : label;
      host.deviceProjectBtnEl.classList.toggle("is-on", Boolean(chosen));
      host.deviceProjectBtnEl.disabled = !writable || isSending();
      host.deviceProjectBtnEl.setAttribute("aria-expanded", st.projectMenuOpen ? "true" : "false");
      if (host.deviceProjectMenuEl) {
        host.deviceProjectMenuEl.classList.toggle("is-hidden-el", !st.projectMenuOpen);
        if (st.projectMenuOpen) renderProjectMenu();
      }
    }

    function renderComposer() {
      if (!st.activePeerId) return;
      var dev = findDevice(st.activePeerId);
      var peerName = displayDeviceName(dev, st.activePeerId);
      var writable = canSend();
      var invalidFiles = hasInvalidPendingFiles();

      renderProjectPicker();

      if (host.deviceToChipEl) {
        host.deviceToChipEl.textContent = t("to_prefix") + peerName;
      }
      renderPendingFiles();

      if (host.deviceAttachBtnEl) {
        if (!host.deviceAttachBtnEl.firstChild) {
          host.deviceAttachBtnEl.appendChild(paperclipIcon(17));
        }
        host.deviceAttachBtnEl.title = t("attach_btn_title");
        host.deviceAttachBtnEl.setAttribute("aria-label", t("attach_btn_title"));
        host.deviceAttachBtnEl.disabled = !writable || isSending();
      }

      if (host.devicePasteCardBtnEl) {
        if (!host.devicePasteCardBtnEl.firstChild) {
          host.devicePasteCardBtnEl.appendChild(cardPasteIcon(17));
        }
        host.devicePasteCardBtnEl.title = t("paste_card_btn_title");
        host.devicePasteCardBtnEl.setAttribute("aria-label", t("paste_card_btn_title"));
        host.devicePasteCardBtnEl.disabled = !writable || isSending();
      }

      if (host.deviceLockedNoticeEl) {
        host.deviceLockedNoticeEl.classList.toggle("is-hidden-el", writable);
        if (!writable) {
          host.deviceLockedNoticeEl.textContent = (st.status && st.status.warning) || t("sending_paused");
        }
      }

      host.composerInputEl.disabled = !writable || isSending();
      host.composerInputEl.placeholder = !writable
        ? t("composer_locked_placeholder")
        : t("composer_placeholder", { name: peerName });

      if (host.composerSendEl) {
        host.composerSendEl.disabled = !writable || isSending() || invalidFiles;
        host.composerSendEl.textContent = t(isSending() ? "delivery_pending" : "send_btn");
      }
      if (typeof host.onUpdateJumpLatest === "function") host.onUpdateJumpLatest();
    }

    function renderConversation() {
      if (!st.activePeerId) return;
      var dev = findDevice(st.activePeerId);
      var peerName = displayDeviceName(dev, st.activePeerId);
      var statusKind = (st.status && st.status.status) || "disabled";

      renderSidebar();
      renderFilterBar();

      host.chatTitleEl.textContent = peerName;
      host.chatTitleEl.title = (dev && dev.local && dev.name) ? (peerName + " (" + dev.name + ")") : peerName;
      clearChildren(host.chatBadgeEl);
      host.chatBadgeEl.appendChild(systemIcon(dev && dev.system, 17));
      host.chatBadgeEl.classList.add("device-head-badge");
      document.title = "Dot Bridge · " + peerName;

      var subParts = [t("section_title")];
      if (dev && dev.local && dev.name) subParts.push(dev.name);
      if (dev && dev.system) subParts.push(systemLabel(dev.system));
      var rel = dev && formatRelativeTime(getLang(), dev.last_activity);
      if (rel) subParts.push(rel);
      host.chatMembersEl.textContent = subParts.join(" · ");

      renderComposer();

      var feedSig = JSON.stringify([
        getLang(), st.activePeerId, st.activeFilter, statusKind, st.status && st.status.warning,
        st.messagesError, st.messages, Array.from(st.expandedRiskyFiles).sort(), st.messages.map(undoOn),
        Array.from(st.markedHere.keys())
      ]);
      if (st.lastFeedSig === feedSig) return;
      st.lastFeedSig = feedSig;

      var feed = host.chatFeedEl;
      var savedScroll = feed.scrollTop;
      var wasAtBottom = feed.scrollHeight - feed.scrollTop - feed.clientHeight < 40;
      var refocusHandoff = window.DotBridgeHandoff.keepFocus();
      clearChildren(feed);

      if (statusKind !== "active") {
        var warnBanner = el("div", "device-feed-banner device-feed-banner--danger",
          (st.status && st.status.warning) || st.messagesError || t("sending_paused"));
        warnBanner.setAttribute("role", "alert");
        feed.appendChild(warnBanner);
      } else if (st.messagesError) {
        var errBanner = el("div", "device-feed-banner device-feed-banner--danger", st.messagesError.key ? t(st.messagesError.key) : st.messagesError);
        errBanner.setAttribute("role", "alert");
        feed.appendChild(errBanner);
        var retryRow = el("div", "msg-actions");
        var retryBtn = el("button", "btn-soft", DotBridgeI18n.T("common.retry"));
        retryBtn.addEventListener("click", function () { refresh(); });
        retryRow.appendChild(retryBtn);
        feed.appendChild(retryRow);
      }

      if (!st.messages.length && !st.messagesError && statusKind === "active") {
        var empty = el("div", "feed-empty device-feed-empty");
        if (st.activeFilter && st.activeFilter !== "all") {
          empty.appendChild(el("strong", "device-empty-title", t("project_empty_filter_title")));
        } else {
          empty.appendChild(el("strong", "device-empty-title", t("empty_feed_title", { name: peerName })));
          empty.appendChild(el("p", "device-empty-tip", t("empty_feed_tip")));
        }
        feed.appendChild(empty);
      } else if (st.messages.length) {
        st.messages.forEach(function (msg) {
          feed.appendChild(buildMessageCard(msg, peerName));
        });
      }
      if (st.undoTicker === null && feed.querySelector("[data-device-undo-until]")) {
        st.undoTicker = setInterval(tickUndo, 250);
      }

      if (st.scrollToLatest || (wasAtBottom && savedScroll > 0)) {
        if (st.messages.length) st.scrollToLatest = false;
        feed.scrollTop = feed.scrollHeight;
      } else {
        feed.scrollTop = savedScroll;
      }
      refocusHandoff();
      if (typeof host.onUpdateJumpLatest === "function") host.onUpdateJumpLatest();
    }

    function riskLabel(level) {
      return t(level === "high" || level === "medium" || level === "low" ? "risk_" + level : "risk_unknown");
    }

    function riskFlags(report) {
      var flags = report.suspicious_instructions;
      return Array.isArray(flags) && flags.length ? "\n" + t("suspicious_prefix") + flags.join("; ") : "";
    }

    function priorRiskNote(report) {
      return t("prior_risk_note", { risk: riskLabel(report.risk_level) }) + riskFlags(report);
    }

    /* ====== File Bubble Actions & Context Menu ====== */

    function runFileAction(file, action, path, confirmed, successKey) {
      if (!file || !file.id || st.busyFiles.has(file.id)) return Promise.resolve(false);
      st.busyFiles.add(file.id);
      return window.DotBridgeData.deviceFileAction(file.id, action, path || null, confirmed === true).then(function (res) {
        st.busyFiles.delete(file.id);
        if (!res || res.ok === false) {
          toast((res && res.error) || t("op_failed"));
          return false;
        }
        if (successKey) toast(t(successKey));
        refresh();
        return true;
      }).catch(function () {
        st.busyFiles.delete(file.id);
        toast(t("op_failed"));
        return false;
      });
    }

    function promptKeepRiskyFile(file) {
      if (!file || modalHost.isOpen()) return;
      modalHost.open({
        title: t("file_keep_confirm_title"),
        confirmLabel: t("file_keep_confirm_btn"),
        danger: true,
        blockEnter: true,
        build: function (body) {
          var warn = el("div", "device-banner device-banner--danger", t("file_keep_confirm_note"));
          warn.setAttribute("role", "alert");
          body.appendChild(warn);

          var grid = el("div", "device-kv-grid");
          addKv(grid, t("kv_file_name"), file.name || "", { mono: true, full: true });
          if (file.reason) addKv(grid, t("file_reason_label"), file.reason, { full: true });
          body.appendChild(grid);
        },
        onConfirm: function (modal) {
          modal.setBusy(true, t("processing"));
          window.DotBridgeData.deviceFileAction(file.id, "keep_anyway", null, true).then(function (res) {
            if (!modal.isOpen()) return;
            modal.close();
            if (!res || res.ok === false) {
              toast((res && res.error) || t("op_failed"));
              return;
            }
            st.expandedRiskyFiles.delete(file.id);
            toast(t("file_keep_done"));
            refresh();
          }).catch(function () {
            if (!modal.isOpen()) return;
            modal.close();
            toast(t("op_failed"));
          });
        }
      });
    }

    function promptSaveAsFile(file) {
      if (!file) return;
      var runSave = function (destPath) {
        return runFileAction(file, "save_as", destPath, false, "file_saved_as");
      };
      if (window.DotBridgeData && typeof window.DotBridgeData.deviceChooseSavePath === "function") {
        window.DotBridgeData.deviceChooseSavePath(file.name).then(function (picked) {
          if (picked && picked.path) {
            runSave(picked.path);
            return;
          }
          if (picked && picked.unavailable) {
            openSaveAsPathModal(file, runSave);
          } else if (picked && picked.error) {
            toast(picked.error);
          }
        }).catch(function () {
          openSaveAsPathModal(file, runSave);
        });
      } else {
        openSaveAsPathModal(file, runSave);
      }
    }

    function openSaveAsPathModal(file, onSave) {
      if (modalHost.isOpen()) return;
      var dot = String(file.name || "").lastIndexOf(".");
      var ext = dot > 0 ? String(file.name).slice(dot) : "";
      var pathInput;
      modalHost.open({
        title: t("file_save_as_title"),
        confirmLabel: t("file_save_as_btn"),
        build: function (body) {
          var field = el("div", "device-dialog-field");
          field.appendChild(el("label", "device-dialog-label", t("file_save_as_label")));
          pathInput = el("input", "remark-input");
          pathInput.type = "text";
          pathInput.placeholder = file.name || "";
          field.appendChild(pathInput);
          if (ext) {
            field.appendChild(el("div", "device-dialog-hint", t("file_save_as_hint", { ext: ext })));
          }
          body.appendChild(field);
        },
        onConfirm: function (modal) {
          var val = pathInput ? pathInput.value.trim() : "";
          modal.close();
          onSave(val || null);
        }
      });
      if (pathInput) pathInput.focus();
    }

    function promptCloudDeleteSingle(file) {
      if (!file || !file.id || modalHost.isOpen()) return;
      var ids = [file.id];
      window.DotBridgeData.deviceFilesDelete(ids).then(function (preview) {
        if (!preview || preview.ok === false || !preview.preview_hash) {
          toast((preview && preview.error) || t("op_failed"));
          return;
        }
        modalHost.open({
          title: t("files_delete_confirm_title"),
          confirmLabel: t("files_delete_confirm_btn"),
          danger: true,
          blockEnter: true,
          build: function (body) {
            var warn = el("div", "device-banner device-banner--danger",
              preview.warning || t("files_delete_warning"));
            warn.setAttribute("role", "alert");
            body.appendChild(warn);

            var ul = el("ul", "device-delete-file-list");
            var li = el("li", "device-delete-file-item");
            var nEl = el("span", "device-delete-file-name", file.name || file.id);
            nEl.title = file.name || file.id;
            li.appendChild(nEl);
            li.appendChild(el("span", "device-delete-file-size", formatBytes(file.size)));
            ul.appendChild(li);
            body.appendChild(ul);
          },
          onConfirm: function (modal) {
            modal.setBusy(true, t("processing"));
            window.DotBridgeData.deviceFilesDelete(ids, preview.preview_hash, true).then(function (res) {
              if (!modal.isOpen()) return;
              modal.close();
              if (!res || res.ok === false) {
                toast((res && res.error) || t("op_failed"));
                return;
              }
              toast(t("files_delete_done", { count: 1 }));
              refresh();
            }).catch(function () {
              if (!modal.isOpen()) return;
              modal.close();
              toast(t("op_failed"));
            });
          }
        });
      }).catch(function () {
        toast(t("op_failed"));
      });
    }

    function openFileMenu(msg, file, x, y) {
      var menu = host.deviceFileMenuEl;
      if (!menu) return;
      clearChildren(menu);
      menu.setAttribute("aria-label", t("file_menu_aria"));

      var isPublished = msg.delivery === "published";
      var hasLocal = Boolean(file.local) && (file.state === "saved" || file.state === "cloud_deleted");
      var inFlight = file.state === "uploading" || file.state === "sending" ||
        file.state === "downloading" || file.state === "scanning";
      var canRedownload = isPublished && file.state !== "cloud_deleted" && !inFlight;
      var canDeleteCloud = isPublished && file.state !== "cloud_deleted";

      var items = [
        {
          label: t("file_menu_open"),
          disabled: !hasLocal,
          action: function () { runFileAction(file, "open", null, false, "file_opened"); }
        },
        {
          label: t("file_menu_reveal"),
          disabled: !hasLocal,
          action: function () { runFileAction(file, "reveal", null, false, "file_revealed"); }
        },
        {
          label: t("file_menu_save_as"),
          disabled: !hasLocal,
          action: function () { promptSaveAsFile(file); }
        },
        {
          label: t("file_menu_redownload"),
          disabled: !canRedownload,
          action: function () { runFileAction(file, "redownload", null, false, "file_redownload_started"); }
        },
        {
          label: t("file_menu_copy_name"),
          disabled: !file.name,
          action: function () {
            copyTextToClipboard(file.name).then(function (ok) {
              if (ok) toast(t("file_copied_name"));
            });
          }
        },
        {
          label: t("file_menu_delete_cloud"),
          disabled: !canDeleteCloud,
          danger: true,
          action: function () { promptCloudDeleteSingle(file); }
        }
      ];

      items.forEach(function (spec) {
        var btn = el("button", "context-menu-item" + (spec.danger ? " is-danger" : ""));
        btn.setAttribute("role", "menuitem");
        btn.disabled = Boolean(spec.disabled);
        btn.appendChild(el("span", "context-menu-label", spec.label));
        btn.addEventListener("click", function (ev) {
          ev.stopPropagation();
          closeFileMenu();
          if (!spec.disabled) spec.action();
        });
        menu.appendChild(btn);
      });

      menu.classList.add("is-open");
      menu.setAttribute("aria-hidden", "false");
      st.fileMenuOpen = true;

      var rect = menu.getBoundingClientRect();
      var menuW = menu.offsetWidth || rect.width;
      var menuH = menu.offsetHeight || rect.height;
      var pad = window.DotBridgeData.themePx("--menu-pad");
      var left = Math.min(Math.max(pad, x), Math.max(pad, window.innerWidth - menuW - pad));
      var top = Math.min(Math.max(pad, y), Math.max(pad, window.innerHeight - menuH - pad));
      menu.style.setProperty("--menu-x", left + "px");
      menu.style.setProperty("--menu-y", top + "px");
    }

    function fileStatusText(file) {
      var s = file.state || "";
      var pct = typeof file.progress === "number" ? Math.max(0, Math.min(100, Math.round(file.progress))) : 0;
      if (s === "uploading") return t("file_state_uploading", { progress: pct });
      if (s === "sending") return t("file_state_sending");
      if (s === "sent") return t("file_state_sent");
      if (s === "upload_failed") return t("file_state_upload_failed");
      if (s === "cancelled") return t("file_state_cancelled");
      if (s === "waiting") return t("file_state_waiting");
      if (s === "downloading") return t("file_state_downloading", { progress: pct });
      if (s === "scanning") return t("file_state_scanning");
      if (s === "saved") return t("file_state_saved");
      if (s === "risky") return t("file_state_risky");
      if (s === "discarded") return t("file_state_discarded");
      if (s === "verify_failed") return t("file_state_verify_failed");
      if (s === "cloud_deleted") return t("file_state_cloud_deleted");
      if (s === "local_deleted") return t("file_state_local_deleted");
      return s;
    }

    function buildFileBubble(msg, file, isMine) {
      var state = file.state || "";
      var isRisky = state === "risky";
      var isFailed = state === "upload_failed" || state === "verify_failed";
      var isMuted = state === "cloud_deleted" || state === "discarded" || state === "cancelled";
      var isProgress = state === "uploading" || state === "downloading";
      var isExpandedRisk = isRisky && st.expandedRiskyFiles.has(file.id);

      var bubble = el("div", "device-file-bubble" +
        (isMine ? " is-mine" : "") +
        (isRisky ? " is-risky" : "") +
        (isFailed ? " is-failed" : "") +
        (isMuted ? " is-muted" : ""));
      bubble.setAttribute("data-file-id", file.id || "");
      bubble.setAttribute("data-file-state", state);
      bubble.tabIndex = 0;

      /* Optional local thumbnail for image files when thumb is present */
      if (normalizeFileKind(file.kind) === "image" && typeof file.thumb === "string" && file.thumb &&
          (file.thumb.indexOf("data:image/") === 0 || file.thumb.indexOf("file:") === 0 || file.thumb.indexOf("/") === 0)) {
        var thumbWrap = el("div", "device-file-thumb-wrap");
        var img = document.createElement("img");
        img.className = "device-file-thumb";
        img.src = file.thumb;
        img.alt = file.name || "";
        thumbWrap.appendChild(img);
        bubble.appendChild(thumbWrap);
      }

      /* WeChat-style body: filename (up to 2 lines, middle ellipsis) + size on left, type icon on right */
      var main = el("div", "device-file-main");
      var textCol = el("div", "device-file-copy");
      var nameEl = el("div", "device-file-name", middleEllipsis(file.name, 40));
      nameEl.title = file.name || "";
      textCol.appendChild(nameEl);

      var subRow = el("div", "device-file-sub");
      subRow.appendChild(el("span", "device-file-size", formatBytes(file.size)));
      subRow.appendChild(el("span", "device-file-dot", "·"));
      var statusEl = el("span", "device-file-status" +
        (isRisky || isFailed ? " is-danger" : (state === "saved" ? " is-ok" : "")),
        fileStatusText(file));
      if (file.reason && !isRisky) statusEl.title = file.reason;
      subRow.appendChild(statusEl);
      textCol.appendChild(subRow);

      if (file.notice && !isRisky) {
        textCol.appendChild(el("div", "device-file-notice", file.notice));
      }

      main.appendChild(textCol);

      var rightCol = el("div", "device-file-right");
      rightCol.appendChild(buildFileKindBadge(file.kind, false));
      var menuBtn = el("button", "device-file-more-btn");
      menuBtn.setAttribute("aria-label", t("file_menu_aria"));
      menuBtn.title = t("file_menu_aria");
      menuBtn.appendChild(dotsIcon());
      menuBtn.addEventListener("click", function (ev) {
        ev.stopPropagation();
        var r = menuBtn.getBoundingClientRect();
        openFileMenu(msg, file, r.right - 160, r.bottom + 4);
      });
      rightCol.appendChild(menuBtn);
      main.appendChild(rightCol);
      bubble.appendChild(main);

      /* Progress bar for uploading / downloading */
      if (isProgress) {
        var prog = document.createElement("progress");
        prog.className = "device-file-progress";
        prog.max = 100;
        prog.value = typeof file.progress === "number" ? Math.max(0, Math.min(100, Math.round(file.progress))) : 0;
        bubble.appendChild(prog);
      }

      /* Footer actions for active states */
      if (state === "uploading") {
        var upFoot = el("div", "device-file-foot");
        var cancelBtn = el("button", "device-file-act-btn", t("file_cancel_btn"));
        cancelBtn.addEventListener("click", function (ev) {
          ev.stopPropagation();
          runFileAction(file, "cancel", null, false, "file_cancel_done");
        });
        upFoot.appendChild(cancelBtn);
        bubble.appendChild(upFoot);
      } else if (state === "upload_failed") {
        var failFoot = el("div", "device-file-foot");
        if (file.reason) {
          failFoot.appendChild(el("span", "device-file-foot-note", file.reason));
        }
        var retryBtn = el("button", "device-file-act-btn is-accent", t("file_retry_btn"));
        retryBtn.addEventListener("click", function (ev) {
          ev.stopPropagation();
          runFileAction(file, "retry", null, false, "file_retry_done");
        });
        failFoot.appendChild(retryBtn);
        bubble.appendChild(failFoot);
      } else if (isRisky) {
        var riskFoot = el("div", "device-file-foot device-file-foot--risk");
        var reasonToggle = el("span", "device-file-reason-hint",
          isExpandedRisk ? t("file_reason_hide") : t("file_reason_show"));
        riskFoot.appendChild(reasonToggle);

        var riskBtns = el("div", "device-file-foot-btns");
        var keepBtn = el("button", "device-file-act-btn is-danger", t("file_keep_btn"));
        keepBtn.addEventListener("click", function (ev) {
          ev.stopPropagation();
          promptKeepRiskyFile(file);
        });
        var discardBtn = el("button", "device-file-act-btn", t("file_discard_btn"));
        discardBtn.addEventListener("click", function (ev) {
          ev.stopPropagation();
          runFileAction(file, "discard", null, false, "file_discard_done");
        });
        riskBtns.appendChild(keepBtn);
        riskBtns.appendChild(discardBtn);
        riskFoot.appendChild(riskBtns);
        bubble.appendChild(riskFoot);

        if (isExpandedRisk) {
          var reasonBox = el("div", "device-file-reason-box");
          reasonBox.appendChild(el("div", "device-file-reason-head", t("file_reason_label")));
          var details = [file.reason, file.notice].filter(Boolean).join("\n");
          reasonBox.appendChild(el("div", "device-file-reason-text", details || t("file_state_risky")));
          bubble.appendChild(reasonBox);
        }
      } else if (state === "verify_failed" && file.reason) {
        var vfFoot = el("div", "device-file-foot");
        vfFoot.appendChild(el("span", "device-file-foot-note", file.reason));
        bubble.appendChild(vfFoot);
      }

      /* Single click behavior: saved -> open; not local -> redownload; risky -> expand reason */
      function handlePrimaryActivate() {
        if (isRisky) {
          if (st.expandedRiskyFiles.has(file.id)) st.expandedRiskyFiles.delete(file.id);
          else st.expandedRiskyFiles.add(file.id);
          renderConversation();
          return;
        }
        if (state === "upload_failed") {
          runFileAction(file, "retry", null, false, "file_retry_done");
          return;
        }
        if (state === "saved" || (state === "cloud_deleted" && file.local)) {
          if (file.local) {
            runFileAction(file, "open", null, false, "file_opened");
          } else if (state !== "cloud_deleted") {
            runFileAction(file, "redownload", null, false, "file_redownload_started");
          }
          return;
        }
        if (state === "cloud_deleted") {
          toast(t("file_cloud_deleted_toast"));
          return;
        }
        if (state === "local_deleted" || state === "verify_failed" || state === "discarded" ||
            (state === "sent" && !file.local && msg.delivery === "published")) {
          runFileAction(file, "redownload", null, false, "file_redownload_started");
        }
      }

      bubble.addEventListener("click", function (ev) {
        if (ev.target && ev.target.closest("button")) return;
        closeFileMenu();
        handlePrimaryActivate();
      });

      bubble.addEventListener("keydown", function (ev) {
        if (ev.key === "Enter" || ev.key === " ") {
          if (ev.target && ev.target.tagName === "BUTTON") return;
          ev.preventDefault();
          handlePrimaryActivate();
        }
      });

      bubble.addEventListener("contextmenu", function (ev) {
        ev.preventDefault();
        ev.stopPropagation();
        openFileMenu(msg, file, ev.clientX, ev.clientY);
      });

      return bubble;
    }

    function formatTargetLabel(targetId) {
      var id = typeof targetId === "string" ? targetId.trim() : "";
      if (!id) return "";
      var map = {
        "claude-cli": "card_target_claude",
        "claude": "card_target_claude",
        "codex": "card_target_codex",
        "codex-cli": "card_target_codex",
        "agy": "card_target_agy",
        "antigravity": "card_target_agy",
        "api-openai": "card_target_api_openai",
        "api-anthropic": "card_target_api_anthropic",
        "api-gemini": "card_target_api_gemini",
        "manual": "card_target_manual"
      };
      return map[id] ? t(map[id]) : id;
    }

    // What a continued card's badge names: the AI of the last record that continued it, as the record line does
    // ("Claude Code CLI" is not "Claude Code"). The handoff folder and the clipboard are no AI: only the time shows.
    function continuedLabel(msg) {
      var done = (Array.isArray(msg.handoffs) ? msg.handoffs : []).filter(function (r) {
        return r && ["prefilled", "started", "folder", "clipboard", "legacy"].indexOf(r.outcome) >= 0;
      });
      var last = done.length ? done[done.length - 1] : { target: msg.continued_by };
      if (!last.target || last.target === "file" || last.target === "clipboard") return "";
      return (typeof last.label === "string" && last.label.trim()) || formatTargetLabel(last.target);
    }

    function scrollToCardById(cardId) {
      if (!cardId || !host.chatFeedEl) return;
      var nodes = host.chatFeedEl.querySelectorAll("[data-card-id]");
      var match = null;
      for (var i = 0; i < nodes.length; i += 1) {
        if (nodes[i].getAttribute("data-card-id") === cardId) {
          match = nodes[i];
          break;
        }
      }
      if (!match) {
        toast(t("card_chain_not_found"));
        return;
      }
      if (typeof match.scrollIntoView === "function") {
        match.scrollIntoView({ behavior: "smooth", block: "center" });
      }
      match.classList.remove("is-card-flash");
      void match.offsetWidth;
      match.classList.add("is-card-flash");
      setTimeout(function () {
        match.classList.remove("is-card-flash");
      }, 1400);
    }

    function buildHandoffCardContent(card, opts) {
      var o = opts || {};
      var wrap = el("div", "device-hc-body");
      var fromAi = (card && typeof card.from_ai === "string" && card.from_ai.trim())
        ? card.from_ai.trim()
        : t("card_ai_fallback");
      var sourceDevice = o.sourceDevice || t("local_tag");

      /* Header: author AI + source device, state badge, time */
      var head = el("div", "device-hc-head");
      var titleRow = el("div", "device-hc-title-row");
      var iconWrap = el("span", "device-hc-icon");
      iconWrap.appendChild(handoffCardIcon(14));
      titleRow.appendChild(iconWrap);
      titleRow.appendChild(el("bdi", "device-hc-title", t("card_header", {
        device: sourceDevice,
        ai: fromAi
      })));
      head.appendChild(titleRow);

      var headMeta = el("div", "device-hc-head-meta");
      if (o.project && typeof o.project.name === "string" && o.project.name.trim()) {
        var pTag = el("span", "device-project-tag", o.project.name.trim());
        if (o.project.repo) pTag.title = o.project.repo;
        headMeta.appendChild(pTag);
      }
      if (o.stateBadge) {
        headMeta.appendChild(o.stateBadge);
      }
      if (o.timeText) {
        headMeta.appendChild(el("span", "msg-time", o.timeText));
      }
      if (headMeta.childNodes.length) {
        head.appendChild(headMeta);
      }
      wrap.appendChild(head);

      /* Relay chain line when present */
      var chain = Array.isArray(o.chain) ? o.chain : [];
      if (chain.length > 0) {
        var chainRow = el("div", "device-hc-chain");
        chainRow.appendChild(el("span", "device-hc-chain-label", t("card_chain_label")));
        chain.forEach(function (hop) {
          if (!hop || typeof hop !== "object") return;
          var hopDev = typeof hop.device === "string" ? hop.device.trim() : "";
          var hopAi = (typeof hop.from_ai === "string" && hop.from_ai.trim())
            ? hop.from_ai.trim()
            : t("card_ai_fallback");
          var hopText = [hopDev, hopAi].filter(Boolean).join(" · ");
          if (hop.id && !o.previewOnly) {
            var hopBtn = el("button", "device-hc-chain-step");
            hopBtn.title = t("card_chain_jump_title");
            hopBtn.appendChild(el("bdi", "", hopText));
            hopBtn.addEventListener("click", function (ev) {
              ev.stopPropagation();
              scrollToCardById(hop.id);
            });
            chainRow.appendChild(hopBtn);
          } else {
            var hopSpan = el("span", "device-hc-chain-step is-static");
            hopSpan.appendChild(el("bdi", "", hopText));
            chainRow.appendChild(hopSpan);
          }
          var arrow = el("span", "device-hc-chain-arrow", "→");
          arrow.setAttribute("aria-hidden", "true");
          chainRow.appendChild(arrow);
        });
        var curHop = el("span", "device-hc-chain-cur");
        curHop.appendChild(el("bdi", "", [sourceDevice, fromAi].filter(Boolean).join(" · ")));
        chainRow.appendChild(curHop);
        wrap.appendChild(chainRow);
      }

      /* Sections: done, unfinished, next, notes (empty sections hidden) */
      var sectionsWrap = el("div", "device-hc-sections");
      var sectionDefs = [
        ["done", "card_sec_done"],
        ["unfinished", "card_sec_unfinished"],
        ["next", "card_sec_next"],
        ["notes", "card_sec_notes"]
      ];
      sectionDefs.forEach(function (pair) {
        var field = pair[0];
        var labelKey = pair[1];
        var rawList = card && Array.isArray(card[field]) ? card[field] : [];
        var items = rawList
          .map(function (v) { return typeof v === "string" ? v.trim() : ""; })
          .filter(Boolean);
        if (!items.length) return;
        var sec = el("div", "device-hc-sec device-hc-sec--" + field);
        sec.appendChild(el("div", "device-hc-sec-title", t(labelKey)));
        var ul = el("ul", "device-hc-list");
        items.forEach(function (line) {
          ul.appendChild(el("li", "device-hc-list-item", line));
        });
        sec.appendChild(ul);
        sectionsWrap.appendChild(sec);
      });
      if (sectionsWrap.childNodes.length) {
        wrap.appendChild(sectionsWrap);
      }

      /* Repo @ branch + 7-char short commit + copy button (no external links, no <a>) */
      var repo = (card && typeof card.repo === "string") ? card.repo.trim() : "";
      var branch = (card && typeof card.branch === "string") ? card.branch.trim() : "";
      var commit = (card && typeof card.commit === "string") ? card.commit.trim() : "";
      var shortCommit = commit ? commit.slice(0, 7) : "";
      if (repo || branch || shortCommit) {
        var repoBar = el("div", "device-hc-repo");
        var repoLeft = el("div", "device-hc-repo-main");
        var repoIc = el("span", "device-hc-repo-icon");
        repoIc.appendChild(repoIcon(13));
        repoLeft.appendChild(repoIc);

        var refText = repo && branch ? (repo + " @ " + branch) : (repo || branch);
        if (refText) {
          var refEl = el("span", "device-hc-repo-ref", refText);
          refEl.title = refText;
          repoLeft.appendChild(refEl);
        }
        if (shortCommit) {
          var shaEl = el("span", "device-hc-commit", shortCommit);
          shaEl.title = commit;
          repoLeft.appendChild(shaEl);
        }
        repoBar.appendChild(repoLeft);

        var copyTextVal = [refText, commit].filter(Boolean).join(" ");
        if (copyTextVal) {
          var copyBtn = el("button", "device-hc-copy-btn");
          copyBtn.title = t("card_copy_ref");
          copyBtn.setAttribute("aria-label", t("card_copy_ref"));
          copyBtn.appendChild(copyIcon(12));
          copyBtn.appendChild(el("span", "", t("card_copy_ref")));
          copyBtn.addEventListener("click", function (ev) {
            ev.stopPropagation();
            copyTextToClipboard(copyTextVal).then(function (ok) {
              toast(ok ? t("card_copied_ref") : t("card_copy_failed"));
            });
          });
          repoBar.appendChild(copyBtn);
        }
        wrap.appendChild(repoBar);
      }

      return wrap;
    }

    function buildAnalysisBlock(msg) {
      var aState = msg.analysis_state;
      var analysis = msg.analysis;
      if (!aState && !analysis) return null;

      var wrap = el("div", "ai-digest is-no-anim");
      var head = el("div", "ai-digest-head");
      head.appendChild(el("span", "", t("analysis_head")));

      if (aState === "none" || aState === "pending" || aState === "error") {
        if (aState === "none") {
          head.appendChild(el("span", "device-manual-badge", t("analysis_manual_badge")));
        } else if (aState === "pending") {
          head.appendChild(el("span", "safe-tiny is-warn", t("analysis_pending")));
        } else {
          head.appendChild(el("span", "safe-tiny is-high", t("analysis_error_title")));
        }
        wrap.appendChild(head);
        if (aState === "none") {
          wrap.appendChild(el("div", "device-manual-notice", msg.analysis_notice || t("analysis_manual_notice")));
        } else if (aState === "error" && msg.analysis_error) {
          wrap.appendChild(el("div", "msg-format-error", String(msg.analysis_error)));
        }
        if (msg.prior_risk) {
          wrap.appendChild(el("div", "device-manual-notice", priorRiskNote(msg.prior_risk)));
        }
        return wrap;
      }

      if (analysis && typeof analysis === "object") {
        var risk = analysis.risk_level;
        if (risk) {
          var riskSpan = el("span", "safe-tiny" + (risk === "high" ? " is-high" : risk === "medium" ? " is-warn" : ""));
          riskSpan.textContent = riskLabel(risk);
          head.appendChild(riskSpan);
        }
        wrap.appendChild(head);

        var groups = el("div", "digest-groups");
        var hasGroup = false;
        [["did", "kp_did"], ["situation", "kp_situation"], ["said", "kp_said"]].forEach(function (pair) {
          var val = analysis[pair[0]];
          if (typeof val === "string" && val.trim()) {
            hasGroup = true;
            var sec = el("div", "digest-group");
            sec.appendChild(el("div", "digest-group-title", t(pair[1])));
            sec.appendChild(el("div", "device-task-dir-val", val.trim()));
            groups.appendChild(sec);
          }
        });
        if (typeof analysis.translated_body === "string" && analysis.translated_body.trim()) {
          hasGroup = true;
          var tSec = el("div", "digest-group");
          tSec.appendChild(el("div", "digest-group-title", t("translated_label")));
          tSec.appendChild(el("div", "device-task-dir-val", analysis.translated_body.trim()));
          groups.appendChild(tSec);
        }
        if (hasGroup) wrap.appendChild(groups);

        if (Array.isArray(analysis.suspicious_instructions) && analysis.suspicious_instructions.length) {
          wrap.appendChild(el("div", "digest-warning", t("suspicious_prefix") + analysis.suspicious_instructions.join("; ")));
        }
        return wrap;
      }

      return null;
    }

    // A read receipt that has not gone out can be taken back until undo_until, as a letter's (chat.js): the same
    // words, counting down in place; once the window has ended the conversation is fetched again (syncing now).
    function undoLeft(msg) {
      return typeof msg.undo_until === "number" ? Math.ceil(msg.undo_until - Date.now() / 1000) : 0;
    }

    function undoOn(msg) {
      return msg.receipt === "pending" && Boolean(msg.outbox_id) && undoLeft(msg) > 0;
    }

    function tickUndo() {
      var ended = false;
      var shown = host.chatFeedEl.querySelectorAll("[data-device-undo-until]");
      Array.prototype.forEach.call(shown, function (btn) {
        var left = Math.ceil(Number(btn.getAttribute("data-device-undo-until")) - Date.now() / 1000);
        if (left <= 0) ended = true;
        else btn.textContent = DotBridgeI18n.T("chat.read_undo", { n: left });
      });
      if (ended || !shown.length) {
        clearInterval(st.undoTicker);
        st.undoTicker = null;
      }
      if (ended) refresh();
    }

    // Take the receipt back (client_cancel_outbox: device_mail.cancel), as a letter's (chat.js takeBack): the
    // message is unread again. failedKey: what is said when that could not be done.
    function takeBack(msg, btn, failedKey) {
      btn.disabled = true;
      Promise.resolve(window.DotBridgeData.cancelOutbox([msg.outbox_id])).then(function (res) {
        var row = res && Array.isArray(res.results) ? res.results[0] : null;
        if (!res || res.ok === false || !row) {
          btn.disabled = false;
          toast((res && res.error) || DotBridgeI18n.T(failedKey));
          return;
        }
        if (row.outcome === "gone") toast(DotBridgeI18n.T("chat.undo_gone"));
        else if (row.outcome === "maybe_delivered") toast(DotBridgeI18n.T("chat.undo_maybe"), 4000);
        refresh();   // unread again, or what it is now
      }).catch(function () {
        btn.disabled = false;
        toast(DotBridgeI18n.T(failedKey));
      });
    }

    // The countdown button, in the button row where "Mark as read" was pressed (readSlot). The title row of a
    // message says Syncing meanwhile, as it will once the window is over: one countdown on the screen.
    function undoButton(msg) {
      var btn = el("button", "btn-soft");
      btn.setAttribute("data-device-undo-until", String(msg.undo_until));
      keepWidth(btn, readSlotLabels());
      btn.textContent = DotBridgeI18n.T("chat.read_undo", { n: undoLeft(msg) });
      btn.addEventListener("click", function (ev) {
        ev.stopPropagation();
        if (!btn.disabled) takeBack(msg, btn, "chat.undo_failed");
      });
      return btn;
    }

    // Its window over, a receipt that was tried and has not gone out (offline) can be cancelled, and one that
    // failed (it is not tried again) discarded, pressed twice (the group chat's twoStep), as a letter's and in its
    // words. The button stands where "Mark as read" was, which comes back there. None for a receipt about to go out.
    function receiptAction(msg) {
      if (!msg.outbox_id || undoOn(msg)) return null;
      if (msg.receipt === "failed") {
        var discard = el("button", "btn-soft", DotBridgeI18n.T("chat.discard_btn"));
        host.twoStep(discard, "chat.discard_btn", "chat.discard_confirm", function () {
          takeBack(msg, discard, "chat.discard_failed");
        });
        return discard;
      }
      if (msg.receipt !== "pending" || !(msg.attempts > 0)) return null;
      var cancel = el("button", "btn-soft", DotBridgeI18n.T("chat.cancel_task_btn"));
      cancel.addEventListener("click", function (ev) {
        ev.stopPropagation();
        if (!cancel.disabled) takeBack(msg, cancel, "chat.undo_failed");
      });
      return cancel;
    }

    // One width for that button, its countdown and the grey button after it, as on a letter (chat.js): next to the
    // handoff's button in a narrow window the countdown would go to a line of its own, and all below move down.
    function readSlotLabels() {
      return [t("mark_read_btn"), DotBridgeI18n.T("chat.read_undo", { n: 10 })];
    }

    // What stands where "Mark as read" is on a message from the peer: that button while no receipt is queued; the
    // receipt's countdown, Cancel or Discard while one is. Else (read, or its receipt about to go out) nothing, or,
    // marked as read here (st.markedHere), that button grey in its place.
    function readSlot(msg) {
      if (!msg.read && !msg.receipt) {
        var readBtn = el("button", "btn-soft", t("mark_read_btn"));
        keepWidth(readBtn, readSlotLabels());
        readBtn.addEventListener("click", function (ev) {
          ev.stopPropagation();
          if (!readBtn.disabled) promptMarkRead(msg, readBtn);
        });
        return readBtn;
      }
      var action = msg.read ? null : undoOn(msg) ? undoButton(msg) : receiptAction(msg);
      if (action || !st.markedHere.has(msg.id)) return action;
      var done = el("button", "btn-soft", t("mark_read_btn"));
      keepWidth(done, readSlotLabels());
      done.disabled = true;
      return done;
    }

    function buildHandoffCardMessage(msg, peerName, isMine, senderDev) {
      var cardState = typeof msg.card_state === "string" ? msg.card_state : (isMine ? "sent" : "pending");
      var isPending = !isMine && cardState === "pending";
      var isContinued = cardState === "continued";
      var sourceDevice = (senderDev && senderDev.name) || (isMine ? t("local_tag") : peerName);

      var article = el("article", "msg-card device-msg-card device-handoff-card" +
        (isMine ? " is-mine" : "") +
        (isPending ? " is-card-pending" : "") +
        (isContinued ? " is-card-continued" : ""));
      if (msg.id) {
        article.setAttribute("data-card-id", msg.id);
      }

      var stateBadge = el("span", "device-hc-badge");
      if (isContinued) {
        stateBadge.classList.add("device-hc-badge--continued");
        var contTime = msg.continued_at ? formatMessageTime(msg.continued_at) : "";
        var contAi = continuedLabel(msg);
        if (contTime && contAi) {
          stateBadge.textContent = t("card_state_continued_detail", { time: contTime, ai: contAi });
        } else if (contAi) {
          stateBadge.textContent = t("card_state_continued_ai", { ai: contAi });
        } else if (contTime) {
          stateBadge.textContent = t("card_state_continued_time", { time: contTime });
        } else {
          stateBadge.textContent = t("card_state_continued");
        }
      } else if (isPending) {
        stateBadge.classList.add("device-hc-badge--pending");
        stateBadge.textContent = t("card_state_pending");
      } else if (isMine) {
        if (msg.delivery === "pending") {
          stateBadge.classList.add("device-hc-badge--pending");
          stateBadge.textContent = t("delivery_pending");
        } else if (msg.delivery === "failed") {
          stateBadge.classList.add("device-hc-badge--failed");
          stateBadge.textContent = t("delivery_failed");
        } else {
          stateBadge.classList.add("device-hc-badge--sent");
          stateBadge.textContent = t("card_state_sent");
        }
      } else {
        stateBadge.classList.add("device-hc-badge--sent");
        stateBadge.textContent = t("card_state_sent");
      }

      var content = buildHandoffCardContent(msg.card, {
        sourceDevice: sourceDevice,
        chain: msg.chain,
        project: msg.project,
        stateBadge: stateBadge,
        timeText: formatMessageTime(msg.at),
        previewOnly: false
      });
      article.appendChild(content);

      if (!isMine) {
        if (msg.analysis || msg.analysis_state === "pending" || msg.analysis_state === "error") {
          var analysisBlock = buildAnalysisBlock(msg);
          if (analysisBlock) article.appendChild(analysisBlock);
        } else if (msg.analysis_notice) {
          article.appendChild(el("div", "device-hc-notice", String(msg.analysis_notice)));
        }
      }

      if (!isMine && msg.delivery === "published") {
        // Continuing is not reading: a card continued before can be continued again, elsewhere, and marking it as
        // read is its own button.
        var acts = el("div", "msg-actions device-hc-actions");
        // Unread, it keeps its words when continued (and its width): the button beside it does not move.
        var continueBtn = el("button", "device-handoff-btn", !msg.handoff_ready ? t("handoff_wait_analysis")
          : t(isContinued && msg.read ? "card_continue_again" : "card_continue_btn"));
        continueBtn.disabled = !msg.handoff_ready;
        continueBtn.addEventListener("click", function (ev) {
          ev.stopPropagation();
          if (!continueBtn.disabled) openContinueCardModal(msg, continueBtn);
        });
        acts.appendChild(continueBtn);
        // A receipt waiting or failed: no "Mark as read" (it would be refused, the receipt is queued), but its
        // countdown, Cancel or Discard in its place (readSlot).
        var cardReadSlot = readSlot(msg);
        if (cardReadSlot) acts.appendChild(cardReadSlot);
        article.appendChild(acts);
        var cardRecords = Array.isArray(msg.handoffs) ? msg.handoffs : [];
        article.appendChild(window.DotBridgeHandoff.recordLine(
          cardRecords.length ? cardRecords[cardRecords.length - 1] : null, function (text) { toast(text); }));
      }

      return article;
    }

    function buildMessageCard(msg, peerName) {
      var me = (st.status && st.status.me) || "";
      var isMine = Boolean(me && msg.from === me);
      var senderDev = findDevice(msg.from);
      if (msg.card && typeof msg.card === "object") {
        return buildHandoffCardMessage(msg, peerName, isMine, senderDev);
      }

      var senderName = isMine ? t("local_tag") : ((senderDev && senderDev.name) || peerName);
      var files = Array.isArray(msg.files) ? msg.files : [];
      var hasBody = typeof msg.body === "string" && msg.body.length > 0;

      var card = el("article", "msg-card device-msg-card" +
        (isMine ? " is-mine" : "") +
        (!hasBody && files.length ? " is-files-only" : ""));

      var meta = el("div", "msg-meta");
      var who = el("span", "msg-who");
      who.appendChild(el("span", "who-dot " + (isMine ? "who-dot--teal" : "who-dot--blue")));
      who.appendChild(el("bdi", "", senderName));

      if (isMine) {
        var dPill = el("span", "device-delivery-pill");
        if (msg.delivery === "pending") {
          dPill.classList.add("device-delivery-pill--pending");
          dPill.textContent = t("delivery_pending");
        } else if (msg.delivery === "failed") {
          dPill.classList.add("device-delivery-pill--failed");
          dPill.textContent = t("delivery_failed");
        } else if (msg.read) {
          dPill.classList.add("device-delivery-pill--read");
          dPill.textContent = t("delivery_read");
        } else {
          dPill.classList.add("device-delivery-pill--sent");
          dPill.textContent = t("delivery_sent_unread");
        }
        who.appendChild(dPill);
      } else {
        if (msg.read) {
          who.appendChild(el("span", "device-delivery-pill device-delivery-pill--read", t("delivery_read")));
        } else if (msg.receipt === "pending") {
          // Also while it can be taken back: its countdown is in the button row, where it was marked as read.
          who.appendChild(el("span", "device-delivery-pill device-delivery-pill--pending", t("receipt_pending")));
        } else if (msg.receipt === "failed") {
          who.appendChild(el("span", "device-delivery-pill device-delivery-pill--failed", t("receipt_failed")));
        } else {
          who.appendChild(el("span", "pill-new", t("unread_badge")));
        }
      }

      var metaRight = el("span", "msg-meta-right");
      if (msg.project && typeof msg.project.name === "string" && msg.project.name.trim()) {
        var projTag = el("span", "device-project-tag", msg.project.name.trim());
        if (msg.project.repo) projTag.title = msg.project.repo;
        metaRight.appendChild(projTag);
      }
      metaRight.appendChild(el("span", "msg-time", formatMessageTime(msg.at)));
      meta.appendChild(who);
      meta.appendChild(metaRight);
      card.appendChild(meta);

      if (hasBody) {
        card.appendChild(el("div", "device-msg-body", msg.body));
      }

      if (files.length) {
        var fileList = el("div", "device-file-list");
        files.forEach(function (f) {
          if (f) fileList.appendChild(buildFileBubble(msg, f, isMine));
        });
        card.appendChild(fileList);
      }

      if (!isMine) {
        var analysisBlock = buildAnalysisBlock(msg);
        if (analysisBlock) card.appendChild(analysisBlock);
      }

      if (!isMine && msg.delivery === "published") {
        var acts = el("div", "msg-actions");
        var hasActs = false;

        // Marked as read here, its row stays as it was until another conversation is shown: a handoff it no longer
        // offers (it is marked as read) grey in its place, and the countdown where "Mark as read" is. Nothing below
        // moves, and it is taken back where it was done. Handed off before, it can go again, read or not.
        var kept = st.markedHere.get(msg.id);
        if (msg.handoff_ready || (kept && kept.handoff)) {
          acts.appendChild(window.DotBridgeHandoff.splitButton({
            key: "device/" + msg.id,
            again: Boolean(msg.handoff_ready && (msg.read || msg.receipt)),
            disabled: !msg.handoff_ready,
            onGo: function (choose) { handOffMessage(msg, choose); },
            onError: function (text) { toast(text); }
          }));
          hasActs = true;
        }

        // A receipt waiting or failed: no "Mark as read" (it would be refused, the receipt is queued), but its
        // countdown, Cancel or Discard in its place (readSlot; the title row says Syncing meanwhile).
        var readSlotBtn = readSlot(msg);
        if (readSlotBtn) {
          acts.appendChild(readSlotBtn);
          hasActs = true;
        }

        if (hasActs) card.appendChild(acts);
        // Where it was handed off last, as on a letter's card: kept, empty, while it can be handed off (or could,
        // before it was marked as read here).
        var records = Array.isArray(msg.handoffs) ? msg.handoffs : [];
        if (records.length || msg.handoff_ready || (kept && kept.handoff)) {
          card.appendChild(window.DotBridgeHandoff.recordLine(records.length ? records[records.length - 1] : null,
            function (text) { toast(text); }));
        }
      }

      return card;
    }

    /* ====== Incoming Message Actions: Mark Read & Handoff ====== */

    // Display a legacy folder note without changing the signed body.
    var DIR_HEADING = "\n\n" + translate("zh", "dir_label") + "\n";
    function shownRaw(raw, directory) {
      var text = String(raw || "");
      if (!directory) return text;
      var tail = DIR_HEADING + String(directory).replace(/\r\n/g, "\n");
      // The note ends the text. If it was written differently there (a reserved marker), look for the heading.
      var at = text.slice(-tail.length) === tail ? text.length - tail.length : text.lastIndexOf(DIR_HEADING);
      if (at < 0) return text;
      return text.slice(0, at) + "\n\n" + t("dir_label") + "\n" + text.slice(at + DIR_HEADING.length);
    }

    function promptMarkRead(msg, btn) {
      if (msg.from !== st.activePeerId || modalHost.isOpen()) return;
      var ticket = ++st.actionSerial;
      var values = { id: msg.id };
      // What its row has now, kept once it is marked as read (buildMessageCard).
      var kept = { handoff: Boolean(!msg.card && msg.handoff_ready) };
      btn.disabled = true;
      window.DotBridgeData.devicesPreview("read", values).then(function (preview) {
        btn.disabled = false;
        if (ticket !== st.actionSerial) return;
        if (!preview || preview.ok === false) {
          toast((preview && preview.error) || t("op_failed"));
          return;
        }
        modalHost.open({
          title: t("read_preview_title"),
          confirmLabel: t("read_confirm_btn"),
          blockEnter: true,
          build: function (body) {
            body.appendChild(el("div", "device-dialog-hint", t("read_preview_note")));
            body.appendChild(el("pre", "device-raw-pre", shownRaw(preview.raw, msg.directory) || msg.body || ""));
          },
          onConfirm: function (modal) {
            modal.setBusy(true, t("processing"));
            window.DotBridgeData.devicesConfirm("read", values, preview.preview_hash, true).then(function (res) {
              if (!modal.isOpen()) return;
              modal.close();
              if (!res || res.ok === false) {
                toast((res && res.error) || t("op_failed"));
                return;
              }
              // Its countdown takes the place of the button that was pressed, which says it: no toast.
              st.markedHere.set(msg.id, kept);
              refresh();  // the message then says "Read · Undo (10s)", then "Read · Syncing"
            }).catch(function () {
              if (!modal.isOpen()) return;
              modal.close();
              toast(t("op_failed"));
            });
          }
        });
      }).catch(function () {
        btn.disabled = false;
        if (ticket === st.actionSerial) toast(t("op_failed"));
      });
    }

    // The saved handoff target and what this device has (the one TargetView of every handoff), before the first
    // preview: that preview needs a target, and a saved one that has gone is never swapped for another.
    function fetchHandoffTargets() {
      return Promise.resolve(window.DotBridgeData.preferences()).then(function (res) {
        return (res && res.ok !== false && res.handoff_targets) || null;
      }).catch(function () {
        return null;
      });
    }

    function initialTarget(view) {
      var ids = ((view && view.options) || []).map(function (o) { return o.id; });
      if (view && view.default && ids.indexOf(view.default) !== -1) return view.default;
      if (view && view.default_missing) return "";
      return view && ids.indexOf(view.suggested) !== -1 ? view.suggested : "";
    }

    /* ====== Handoff Card Continue Dialog (Step 3) ====== */

    // Continue a card's work: the target picker of every handoff (the TargetView; each API that is set up is
    // listed as its own kind, which is only sent the handoff file for advice), the folder the card's commit is
    // checked out in, a preview, then the confirmation. Each time adds one record; none of it is a read.
    function openContinueCardModal(msg, triggerBtn) {
      if (!msg || !msg.id || msg.from !== st.activePeerId || modalHost.isOpen()) return;
      var Handoff = window.DotBridgeHandoff;
      var ticket = ++st.actionSerial;
      if (triggerBtn) triggerBtn.disabled = true;

      window.DotBridgeData.deviceCardContinueOptions(msg.id).then(function (opts) {
        if (triggerBtn) triggerBtn.disabled = false;
        if (ticket !== st.actionSerial) return;
        if (!opts || opts.ok === false) {
          toast((opts && opts.error) || t("op_failed"));
          return;
        }

        var view = opts.targets || { options: [] };
        // Continued before: the target it reached last, when this device still has it (as for a letter). An API it
        // asked for advice is not preselected again: that did not continue it.
        var picker = Handoff.targetPicker(view, Handoff.lastTarget((Array.isArray(msg.handoffs) ? msg.handoffs : [])
          .filter(function (r) { return r && r.outcome !== "advised"; })));
        var activePreview = null;
        var previewKey = "";
        var busy = false;
        var reqSeq = 0;
        var wsInput = null;
        var chooseBtn = null;
        var errBox = null;
        var previewWrap = null;
        var previewSummaryEl = null;
        var previewHashEl = null;
        var previewHintEl = null;
        var previewBtn = null;
        var confirmBtn = null;

        var modal = modalHost.open({
          title: t("card_continue_title"),
          extraClass: "device-modal--wide",
          hideConfirm: true,
          blockEnter: true,
          build: function (body) {
            /* Brief card reference banner */
            var cardObj = msg.card || {};
            var shortSha = typeof cardObj.commit === "string" ? cardObj.commit.slice(0, 7) : "";
            var refLine = [cardObj.repo && cardObj.branch ? (cardObj.repo + " @ " + cardObj.branch) : (cardObj.repo || ""), shortSha]
              .filter(Boolean).join(" · ");
            if (refLine) {
              var summaryEl = el("div", "device-hc-continue-ref", refLine);
              if (cardObj.commit) summaryEl.title = cardObj.commit;
              body.appendChild(summaryEl);
            }

            /* Where it goes: the picker of every handoff, and what the chosen one does */
            body.appendChild(picker.row);
            body.appendChild(picker.hint);
            body.appendChild(picker.missing);
            picker.select.addEventListener("change", function () {
              if (busy) return;
              invalidatePreview();
            });

            /* Workspace folder input + Choose folder button (not used by an API: nothing is checked out) */
            var wsField = el("div", "device-dialog-field");
            wsField.appendChild(el("label", "device-dialog-label", t("card_continue_ws_label")));
            var wsRow = el("div", "device-hc-ws-row");
            wsInput = el("input", "remark-input device-hc-ws-input");
            wsInput.type = "text";
            wsInput.autocomplete = "off";
            wsInput.spellcheck = false;
            wsInput.placeholder = t("card_continue_ws_placeholder");
            wsInput.value = typeof opts.workspace === "string" ? opts.workspace : "";
            wsInput.addEventListener("input", function () {
              invalidatePreview();
            });
            chooseBtn = el("button", "btn-soft device-btn-sm device-hc-ws-pick", t("card_continue_choose_folder"));
            chooseBtn.addEventListener("click", function () {
              if (busy || !modal.isOpen()) return;
              if (!window.DotBridgeData || typeof window.DotBridgeData.deviceChooseFolder !== "function") {
                showErr(t("card_continue_picker_unavail"));
                wsInput.focus();
                return;
              }
              window.DotBridgeData.deviceChooseFolder(wsInput.value.trim()).then(function (picked) {
                if (!modal.isOpen()) return;
                if (picked && typeof picked.path === "string" && picked.path.trim()) {
                  wsInput.value = picked.path.trim();
                  showErr("");
                  invalidatePreview();
                } else if (picked && picked.unavailable) {
                  showErr(t("card_continue_picker_unavail"));
                  wsInput.focus();
                } else if (picked && picked.error) {
                  showErr(picked.error);
                }
              }).catch(function () {
                if (modal.isOpen()) showErr(t("card_continue_picker_unavail"));
              });
            });
            wsRow.appendChild(wsInput);
            wsRow.appendChild(chooseBtn);
            wsField.appendChild(wsRow);
            body.appendChild(wsField);

            previewHintEl = el("div", "device-dialog-hint", t("card_continue_preview_hint"));
            body.appendChild(previewHintEl);

            errBox = el("div", "device-dialog-error is-hidden-el");
            errBox.setAttribute("role", "alert");
            body.appendChild(errBox);

            /* Preview summary box */
            previewWrap = el("div", "device-hc-preview-box is-hidden-el");
            var prevHead = el("div", "device-hc-preview-head");
            prevHead.appendChild(el("span", "device-dialog-label", t("card_continue_preview_label")));
            previewHashEl = el("span", "device-hc-hash-pill");
            prevHead.appendChild(previewHashEl);
            previewWrap.appendChild(prevHead);
            previewSummaryEl = el("div", "device-hc-preview-summary");
            previewWrap.appendChild(previewSummaryEl);
            body.appendChild(previewWrap);
          }
        });
        if (!modal) return;

        function targetLabel(targetId) {
          var found = (view.options || []).filter(function (o) { return o && o.id === targetId; })[0];
          return (found && typeof found.label === "string" && found.label.trim()) || formatTargetLabel(targetId)
            || String(targetId || "");
        }

        function isApi() {
          var option = picker.option();
          return Boolean(option && option.kind === "api");
        }

        function firstNonEmpty() {
          for (var idx = 0; idx < arguments.length; idx += 1) {
            var v = arguments[idx];
            if (typeof v === "string" && v.trim()) return v.trim();
          }
          return "";
        }

        function extractAnalysisText(val) {
          if (typeof val === "string") return val.trim();
          if (!val || typeof val !== "object") return "";
          if (typeof val.text === "string" && val.text.trim()) return val.text.trim();
          if (typeof val.summary === "string" && val.summary.trim()) return val.summary.trim();
          var parts = [];
          if (typeof val.risk_level === "string" && val.risk_level.trim()) {
            parts.push(riskLabel(val.risk_level.trim()));
          }
          [["did", "kp_did"], ["situation", "kp_situation"], ["said", "kp_said"]].forEach(function (pair) {
            if (typeof val[pair[0]] === "string" && val[pair[0]].trim()) {
              parts.push(t(pair[1]) + val[pair[0]].trim());
            }
          });
          if (Array.isArray(val.suspicious_instructions) && val.suspicious_instructions.length) {
            parts.push(t("suspicious_prefix") + val.suspicious_instructions.join("; "));
          }
          return parts.join("\n").trim();
        }

        function renderPreviewSummary(res, targetId, wsPath) {
          if (!previewSummaryEl) return;
          clearChildren(previewSummaryEl);

          var baseCard = (msg && msg.card && typeof msg.card === "object") ? msg.card : {};
          var resCard = (res && res.card && typeof res.card === "object") ? res.card : {};
          var effTarget = firstNonEmpty(res && res.target, targetId);
          var effWs = firstNonEmpty(res && res.workspace, wsPath);
          var repo = firstNonEmpty(resCard.repo, baseCard.repo, res && res.repo);
          var branch = firstNonEmpty(resCard.branch, baseCard.branch, res && res.branch);
          var commit = firstNonEmpty(resCard.commit, baseCard.commit, res && res.commit);
          var shortCommit = commit ? commit.slice(0, 7) : "";
          var refText = repo && branch ? (repo + " @ " + branch) : (repo || branch);

          var planBox = el("div", "device-hc-preview-plan");
          if (res && res.host) {
            // An API: it is sent the handoff file and answers; nothing is checked out or opened here.
            planBox.appendChild(el("div", "device-hc-preview-line", t("card_continue_preview_api", {
              target: targetLabel(effTarget),
              host: res.host
            })));
          } else {
            planBox.appendChild(el("div", "device-hc-preview-line", t("card_continue_preview_plan", {
              target: targetLabel(effTarget),
              workspace: effWs
            })));
          }
          if (refText && shortCommit && !(res && res.host)) {
            var checkoutEl = el("div", "device-hc-preview-line device-hc-preview-checkout", t("card_continue_preview_checkout", {
              ref: refText,
              commit: shortCommit
            }));
            if (commit) checkoutEl.title = commit;
            planBox.appendChild(checkoutEl);
          }
          previewSummaryEl.appendChild(planBox);

          var analysisText = extractAnalysisText(res && res.analysis);
          if (analysisText) {
            var riskBox = el("div", "device-hc-preview-risk");
            riskBox.appendChild(el("div", "device-hc-preview-risk-head", t("card_continue_risk_head")));
            riskBox.appendChild(el("div", "device-hc-preview-risk-body", analysisText));
            previewSummaryEl.appendChild(riskBox);
          }

          var rawNext = Array.isArray(resCard.next)
            ? resCard.next
            : (Array.isArray(baseCard.next) ? baseCard.next : []);
          var nextItems = rawNext
            .map(function (v) { return typeof v === "string" ? v.trim() : ""; })
            .filter(Boolean)
            .slice(0, 3);
          if (nextItems.length) {
            var nextSec = el("div", "device-hc-sec device-hc-sec--next");
            nextSec.appendChild(el("div", "device-hc-sec-title", t("card_sec_next")));
            var nextList = el("ul", "device-hc-list");
            nextItems.forEach(function (line) {
              nextList.appendChild(el("li", "device-hc-list-item", line));
            });
            nextSec.appendChild(nextList);
            previewSummaryEl.appendChild(nextSec);
          }

          var rawText = (res && typeof res.raw === "string" && res.raw)
            ? res.raw
            : JSON.stringify(res && res.card ? res.card : baseCard, null, 2);
          if (rawText) {
            var rawDetails = el("details", "device-hc-raw-details");
            rawDetails.appendChild(el("summary", "device-hc-raw-toggle", t("card_continue_raw_toggle")));
            rawDetails.appendChild(el("pre", "device-hc-raw-pre", rawText));
            previewSummaryEl.appendChild(rawDetails);
          }
        }

        function currentKey() {
          return JSON.stringify([picker.value(), isApi() ? "" : (wsInput ? wsInput.value.trim() : "")]);
        }

        function showErr(text) {
          if (!errBox) return;
          var clean = typeof text === "string" ? text.trim() : "";
          errBox.textContent = clean;
          errBox.classList.toggle("is-hidden-el", !clean);
        }

        function syncButtons() {
          var hasTarget = Boolean(picker.value());
          var hasWs = isApi() || Boolean(wsInput && wsInput.value.trim());
          var previewValid = Boolean(activePreview && activePreview.preview_hash && previewKey === currentKey());
          if (previewBtn) {
            previewBtn.disabled = busy || !hasTarget || !hasWs;
            previewBtn.textContent = busy && !previewValid ? t("processing") : t("preview_btn");
          }
          if (confirmBtn) {
            confirmBtn.disabled = busy || !previewValid;
            confirmBtn.textContent = busy && previewValid ? t("processing") : t("card_continue_confirm_btn");
          }
          picker.select.disabled = busy;
          // Kept in place for an API (nothing moves), unused: it is checked out in no folder.
          if (wsInput) wsInput.disabled = busy || isApi();
          if (chooseBtn) chooseBtn.disabled = busy || isApi();
          if (modal.cancelBtn) modal.cancelBtn.disabled = busy;
        }

        function invalidatePreview() {
          var hadPreview = Boolean(activePreview);
          activePreview = null;
          previewKey = "";
          if (previewWrap) previewWrap.classList.add("is-hidden-el");
          if (previewSummaryEl) clearChildren(previewSummaryEl);
          if (previewHintEl) {
            previewHintEl.textContent = hadPreview ? t("card_continue_preview_stale") : t("card_continue_preview_hint");
          }
          syncButtons();
        }

        function renderApiResponseView(responseText) {
          clearChildren(modal.body);
          modal.body.appendChild(el("div", "device-dialog-label", t("card_continue_api_title")));
          modal.body.appendChild(el("pre", "device-raw-pre device-hc-api-response", responseText));
          clearChildren(modal.controls);
          var copyRespBtn = el("button", "btn-soft", t("card_continue_copy_response"));
          copyRespBtn.addEventListener("click", function () {
            copyTextToClipboard(responseText).then(function (ok) {
              toast(ok ? t("card_continue_copied_response") : t("card_copy_failed"));
            });
          });
          var closeBtn = el("button", "composer-send sheet-primary-btn device-modal-confirm", t("close"));
          closeBtn.addEventListener("click", function () {
            modal.close();
          });
          modal.controls.appendChild(copyRespBtn);
          modal.controls.appendChild(closeBtn);
        }

        clearChildren(modal.controls);
        modal.controls.appendChild(modal.cancelBtn);

        previewBtn = el("button", "btn-soft device-hc-preview-btn", t("preview_btn"));
        previewBtn.addEventListener("click", function () {
          if (busy || !modal.isOpen()) return;
          var ws = isApi() ? null : (wsInput ? wsInput.value.trim() : "");
          var targetAtReq = picker.value();
          if (!targetAtReq) return;
          if (ws === "") {
            showErr(t("card_continue_ws_required"));
            if (wsInput) wsInput.focus();
            return;
          }
          var seq = ++reqSeq;
          busy = true;
          activePreview = null;
          previewKey = "";
          showErr("");
          if (previewWrap) previewWrap.classList.add("is-hidden-el");
          syncButtons();

          window.DotBridgeData.deviceCardContinue(msg.id, targetAtReq, ws, null, false).then(function (res) {
            if (seq !== reqSeq || !modal.isOpen()) return;
            busy = false;
            if (!res || res.ok === false || !res.preview_hash) {
              showErr((res && res.error) || t("op_failed"));
              syncButtons();
              return;
            }
            activePreview = res;
            previewKey = currentKey();
            renderPreviewSummary(res, targetAtReq, ws);
            if (previewHashEl) {
              previewHashEl.textContent = String(res.preview_hash).slice(0, 12);
              previewHashEl.title = String(res.preview_hash);
            }
            if (previewWrap) previewWrap.classList.remove("is-hidden-el");
            if (previewHintEl) previewHintEl.textContent = "";
            syncButtons();
          }).catch(function () {
            if (seq !== reqSeq || !modal.isOpen()) return;
            busy = false;
            showErr(t("op_failed"));
            syncButtons();
          });
        });

        confirmBtn = el("button", "composer-send sheet-primary-btn device-modal-confirm", t("card_continue_confirm_btn"));
        confirmBtn.addEventListener("click", function () {
          if (busy || !modal.isOpen()) return;
          if (!activePreview || !activePreview.preview_hash || previewKey !== currentKey()) return;
          var ws = isApi() ? null : (wsInput ? wsInput.value.trim() : "");
          var chosenTarget = picker.value();
          var hash = activePreview.preview_hash;
          var seq = ++reqSeq;
          busy = true;
          showErr("");
          syncButtons();

          window.DotBridgeData.deviceCardContinue(msg.id, chosenTarget, ws, hash, true).then(function (res) {
            if (seq !== reqSeq || !modal.isOpen()) return;
            busy = false;
            refresh();   // a record was added (a failed try is one too); the card shows it
            if (res && res.ok !== false && res.outcome === "advised") {
              renderApiResponseView(typeof res.response === "string" ? res.response : "");
              return;
            }
            if (res && res.ok !== false) {
              modal.close();
              toast(Handoff.outcomeText(Object.assign({ target: { label: targetLabel(chosenTarget) } }, res)), 4000);
              return;
            }
            // Nothing was opened anywhere else, and its review was used up: another preview for another try.
            activePreview = null;
            previewKey = "";
            if (previewWrap) previewWrap.classList.add("is-hidden-el");
            showErr(res && res.outcome ? Handoff.outcomeText(res) : ((res && res.error) || t("op_failed")));
            syncButtons();
          }).catch(function () {
            if (seq !== reqSeq || !modal.isOpen()) return;
            busy = false;
            showErr(t("op_failed"));
            syncButtons();
          });
        });

        modal.controls.appendChild(previewBtn);
        modal.controls.appendChild(confirmBtn);
        syncButtons();
      }).catch(function () {
        if (triggerBtn) triggerBtn.disabled = false;
        if (ticket === st.actionSerial) toast(t("op_failed"));
      });
    }

    /* ====== Paste Handoff Card Dialog (Step 4) ====== */

    function formatScanHit(hit) {
      if (typeof hit === "string") return hit;
      if (!hit || typeof hit !== "object") return String(hit || "");
      var parts = [];
      if (hit.path || hit.file) parts.push(String(hit.path || hit.file) + (hit.line ? ":" + hit.line : ""));
      if (hit.rule || hit.kind) parts.push(String(hit.rule || hit.kind));
      if (hit.reason || hit.message || hit.detail) parts.push(String(hit.reason || hit.message || hit.detail));
      return parts.length ? parts.join(" · ") : JSON.stringify(hit);
    }

    function openPasteCardModal() {
      if (!st.activePeerId || !canSend() || isSending() || modalHost.isOpen()) return;
      var dev = findDevice(st.activePeerId);
      var peerName = displayDeviceName(dev, st.activePeerId);
      var localDev = st.status && findDevice(st.status.me);
      var localName = (localDev && localDev.name) || t("local_tag");

      var textarea = null;
      var folderInput = null;
      var folderPickBtn = null;
      var errBox = null;
      var choiceWrap = null;
      var choiceHintEl = null;
      var choiceListEl = null;
      var existingRepoWrap = null;
      var existingRepoInput = null;
      var previewWrap = null;
      var previewPlanSlot = null;
      var previewCardSlot = null;
      var previewMetaGrid = null;
      var previewBtn = null;
      var confirmBtn = null;

      var activePreview = null;
      var previewSig = "";
      var needsChoiceFolder = "";
      var needsChoiceActive = false;
      var selectedMode = "new";
      var choiceRadioEls = [];
      var choiceRowEls = [];
      var busy = false;
      var reqSeq = 0;

      var modal = modalHost.open({
        title: t("paste_card_title"),
        extraClass: "device-modal--wide",
        hideConfirm: true,
        blockEnter: true,
        build: function (body) {
          body.appendChild(el("div", "device-dialog-hint", t("paste_card_hint", { name: peerName })));

          var field = el("div", "device-dialog-field");
          field.appendChild(el("label", "device-dialog-label", t("paste_card_label")));
          textarea = el("textarea", "remark-input device-card-json-input");
          textarea.rows = 5;
          textarea.spellcheck = false;
          textarea.placeholder = t("paste_card_placeholder");
          textarea.addEventListener("input", function () {
            invalidatePastePreview(true);
          });
          field.appendChild(textarea);
          body.appendChild(field);

          var folderField = el("div", "device-dialog-field");
          folderField.appendChild(el("label", "device-dialog-label", t("paste_card_folder_label")));
          var folderRow = el("div", "device-hc-ws-row");
          folderInput = el("input", "remark-input device-hc-ws-input");
          folderInput.type = "text";
          folderInput.autocomplete = "off";
          folderInput.spellcheck = false;
          folderInput.placeholder = t("paste_card_folder_placeholder");
          folderInput.addEventListener("input", function () {
            invalidatePastePreview(true);
          });
          folderPickBtn = el("button", "btn-soft device-btn-sm device-hc-ws-pick", t("card_continue_choose_folder"));
          folderPickBtn.addEventListener("click", function () {
            if (busy || !modal.isOpen()) return;
            var picker = window.DotBridgeData && (window.DotBridgeData.deviceChooseFolder || window.DotBridgeData.setupChooseFolder);
            if (typeof picker !== "function") {
              showErr(t("card_continue_picker_unavail"));
              folderInput.focus();
              return;
            }
            Promise.resolve(picker(folderInput.value.trim())).then(function (picked) {
              if (!modal.isOpen()) return;
              if (picked && typeof picked.path === "string" && picked.path.trim()) {
                folderInput.value = picked.path.trim();
                invalidatePastePreview(true);
              } else if (picked && picked.unavailable) {
                showErr(t("card_continue_picker_unavail"));
                folderInput.focus();
              } else if (picked && picked.error) {
                showErr(picked.error);
              }
            }).catch(function () {
              if (modal.isOpen()) showErr(t("card_continue_picker_unavail"));
            });
          });
          folderRow.appendChild(folderInput);
          folderRow.appendChild(folderPickBtn);
          folderField.appendChild(folderRow);
          body.appendChild(folderField);

          /* Choice step when backend returns needs_choice */
          choiceWrap = el("div", "device-card-choice is-hidden-el");
          choiceWrap.appendChild(el("div", "device-dialog-label", t("card_choice_title")));
          choiceHintEl = el("div", "device-dialog-hint");
          choiceWrap.appendChild(choiceHintEl);
          choiceListEl = el("div", "device-hc-radio-list");
          choiceListEl.setAttribute("role", "radiogroup");
          choiceListEl.setAttribute("aria-label", t("card_choice_title"));
          choiceWrap.appendChild(choiceListEl);

          existingRepoWrap = el("div", "device-dialog-field device-card-existing-wrap is-hidden-el");
          existingRepoInput = el("input", "remark-input");
          existingRepoInput.type = "text";
          existingRepoInput.autocomplete = "off";
          existingRepoInput.spellcheck = false;
          existingRepoInput.placeholder = t("card_choice_existing_placeholder");
          existingRepoInput.addEventListener("input", function () {
            invalidatePastePreview(false);
          });
          existingRepoWrap.appendChild(existingRepoInput);
          choiceWrap.appendChild(existingRepoWrap);
          body.appendChild(choiceWrap);

          errBox = el("div", "device-dialog-error is-hidden-el");
          errBox.setAttribute("role", "alert");
          body.appendChild(errBox);

          previewWrap = el("div", "device-hc-paste-preview is-hidden-el");
          previewPlanSlot = el("div", "device-card-plan-slot");
          previewWrap.appendChild(previewPlanSlot);
          previewCardSlot = el("div", "device-hc-preview-card");
          previewWrap.appendChild(previewCardSlot);
          previewMetaGrid = el("div", "device-kv-grid");
          previewWrap.appendChild(previewMetaGrid);
          body.appendChild(previewWrap);
        }
      });
      if (!modal) return;

      function currentRequestSig() {
        return JSON.stringify([
          textarea ? textarea.value.trim() : "",
          folderInput ? folderInput.value.trim() : "",
          needsChoiceActive ? selectedMode : "",
          needsChoiceActive && selectedMode === "existing" && existingRepoInput ? existingRepoInput.value.trim() : ""
        ]);
      }

      function showErr(text) {
        if (!errBox) return;
        var clean = typeof text === "string" ? text.trim() : "";
        errBox.textContent = clean;
        errBox.classList.toggle("is-hidden-el", !clean);
      }

      function invalidatePastePreview(resetChoice) {
        activePreview = null;
        previewSig = "";
        if (previewWrap) previewWrap.classList.add("is-hidden-el");
        if (previewPlanSlot) clearChildren(previewPlanSlot);
        if (previewCardSlot) clearChildren(previewCardSlot);
        if (previewMetaGrid) clearChildren(previewMetaGrid);
        if (resetChoice) {
          needsChoiceActive = false;
          needsChoiceFolder = "";
          if (choiceWrap) choiceWrap.classList.add("is-hidden-el");
        }
        showErr("");
        syncButtons();
      }

      function syncChoiceSelection() {
        choiceRowEls.forEach(function (item) {
          item.el.classList.toggle("is-selected", item.id === selectedMode);
        });
        if (existingRepoWrap) {
          existingRepoWrap.classList.toggle("is-hidden-el", selectedMode !== "existing");
        }
      }

      function renderChoiceSection(res) {
        needsChoiceActive = true;
        needsChoiceFolder = (res && res.folder) || (folderInput ? folderInput.value.trim() : "");
        selectedMode = (res && typeof res.recommended === "string" && res.recommended) ? res.recommended : "new";
        if (choiceHintEl) {
          choiceHintEl.textContent = t("card_choice_hint", { folder: needsChoiceFolder || "-" });
        }
        clearChildren(choiceListEl);
        choiceRadioEls = [];
        choiceRowEls = [];

        var optionIds = (res && Array.isArray(res.options) && res.options.length)
          ? res.options
          : ["new", "shared", "existing"];
        var labelMap = {
          "new": t("card_choice_new"),
          "shared": t("card_choice_shared", { repo: (st.status && st.status.key) || "" }),
          "existing": t("card_choice_existing")
        };
        var groupName = "device-card-repo-mode-" + Date.now();
        optionIds.forEach(function (modeId) {
          var isSelected = modeId === selectedMode;
          var row = el("label", "device-hc-radio-opt" + (isSelected ? " is-selected" : ""));
          var radio = document.createElement("input");
          radio.type = "radio";
          radio.className = "device-hc-radio-input";
          radio.name = groupName;
          radio.value = modeId;
          radio.checked = isSelected;

          var copy = el("div", "device-hc-radio-copy");
          copy.appendChild(el("span", "device-hc-radio-title", labelMap[modeId] || modeId));

          row.appendChild(radio);
          row.appendChild(copy);
          radio.addEventListener("change", function () {
            if (!radio.checked || busy) return;
            selectedMode = modeId;
            syncChoiceSelection();
            invalidatePastePreview(false);
            if (modeId === "existing" && existingRepoInput) existingRepoInput.focus();
          });
          choiceRadioEls.push(radio);
          choiceRowEls.push({ el: row, id: modeId });
          choiceListEl.appendChild(row);
        });
        syncChoiceSelection();
        if (choiceWrap) choiceWrap.classList.remove("is-hidden-el");
      }

      function renderPlanAndPreview(res, isBlocked) {
        clearChildren(previewPlanSlot);
        clearChildren(previewCardSlot);
        clearChildren(previewMetaGrid);

        var hasPlan = Boolean(
          (res && res.folder) ||
          (res && res.repo) ||
          (res && Array.isArray(res.steps) && res.steps.length) ||
          (res && typeof res.files_count === "number") ||
          (res && res.scan) ||
          isBlocked
        );

        if (hasPlan) {
          previewPlanSlot.appendChild(el("div", "device-dialog-label", t("card_plan_head")));
          var planGrid = el("div", "device-kv-grid");
          if (res.folder) addKv(planGrid, t("card_plan_folder"), res.folder, { mono: true, full: true });
          var repoBranch = [res.repo, res.branch].filter(Boolean).join(" @ ");
          if (repoBranch) addKv(planGrid, t("card_plan_repo_branch"), repoBranch, { mono: true, full: true });
          if (typeof res.files_count === "number") {
            addKv(planGrid, t("card_plan_files_size"), t("card_plan_files_val", {
              count: res.files_count,
              size: formatBytes(typeof res.total_size === "number" ? res.total_size : 0)
            }), { full: true });
          }
          if (res.commit_message) {
            addKv(planGrid, t("card_plan_commit"), res.commit_message, { full: true });
          }
          if (planGrid.childNodes.length) previewPlanSlot.appendChild(planGrid);

          if (Array.isArray(res.steps) && res.steps.length) {
            previewPlanSlot.appendChild(el("div", "device-dialog-label device-card-plan-sublabel", t("card_plan_steps")));
            var ol = el("ol", "device-steps-list device-card-steps");
            res.steps.forEach(function (stepLine) {
              ol.appendChild(el("li", "", String(stepLine)));
            });
            previewPlanSlot.appendChild(ol);
          }

          var scanHits = (res.scan && Array.isArray(res.scan.hits)) ? res.scan.hits : [];
          if (isBlocked) {
            var blockBanner = el("div", "device-banner device-banner--danger", res.error || t("card_plan_scan_blocked"));
            blockBanner.setAttribute("role", "alert");
            previewPlanSlot.appendChild(blockBanner);
            if (scanHits.length) {
              var errList = el("ul", "device-card-scan-errors");
              scanHits.forEach(function (hit) {
                errList.appendChild(el("li", "device-card-scan-error-item", formatScanHit(hit)));
              });
              previewPlanSlot.appendChild(errList);
            }
          } else if (res.scan) {
            previewPlanSlot.appendChild(el("div", "device-banner device-banner--info", t("card_plan_scan_ok")));
          }
        }

        if (!isBlocked && res.card) {
          previewCardSlot.appendChild(el("div", "device-dialog-label", t("paste_card_preview_head")));
          var sentBadge = el("span", "device-hc-badge device-hc-badge--sent", t("card_state_sent"));
          previewCardSlot.appendChild(buildHandoffCardContent(res.card, {
            sourceDevice: localName,
            chain: Array.isArray(res.chain) ? res.chain : [],
            stateBadge: sentBadge,
            timeText: "",
            previewOnly: true
          }));
        }

        if (!isBlocked && res.preview_hash) {
          var targetDevName = (res.device && res.device.name) || peerName;
          addKv(previewMetaGrid, t("paste_card_target_label"), targetDevName);
          addKv(previewMetaGrid, t("paste_card_hash_label"), String(res.preview_hash), { mono: true, full: true });
        }

        if (previewWrap) previewWrap.classList.remove("is-hidden-el");
      }

      function isPreviewBlocked(res) {
        if (!res) return false;
        var hits = res.scan && Array.isArray(res.scan.hits) ? res.scan.hits : [];
        return Boolean(res.code === "scan_blocked" || (res.scan && res.scan.ok === false) || hits.length > 0);
      }

      function syncButtons() {
        var raw = textarea ? textarea.value.trim() : "";
        var folderVal = folderInput ? folderInput.value.trim() : "";
        var blocked = isPreviewBlocked(activePreview);
        var validPreview = Boolean(
          activePreview &&
          !blocked &&
          activePreview.ok !== false &&
          activePreview.preview_hash &&
          previewSig === currentRequestSig()
        );
        if (previewBtn) {
          previewBtn.disabled = busy || (!raw && !folderVal);
          var labelKey = needsChoiceActive ? "card_choice_next_btn" : "preview_btn";
          previewBtn.textContent = busy && !validPreview ? t("processing") : t(labelKey);
        }
        if (confirmBtn) {
          confirmBtn.classList.toggle("is-hidden-el", blocked || !validPreview);
          confirmBtn.disabled = busy || !validPreview || blocked;
          var confirmKey = (activePreview && Array.isArray(activePreview.steps)) ? "card_plan_confirm_btn" : "paste_card_confirm_btn";
          confirmBtn.textContent = busy && validPreview ? t("processing") : t(confirmKey);
        }
        if (textarea) textarea.disabled = busy;
        if (folderInput) folderInput.disabled = busy;
        if (folderPickBtn) folderPickBtn.disabled = busy;
        if (existingRepoInput) existingRepoInput.disabled = busy;
        choiceRadioEls.forEach(function (r) { r.disabled = busy; });
        if (modal.cancelBtn) modal.cancelBtn.disabled = busy;
      }

      clearChildren(modal.controls);
      modal.controls.appendChild(modal.cancelBtn);

      previewBtn = el("button", "btn-soft device-hc-preview-btn", t("preview_btn"));
      previewBtn.addEventListener("click", function () {
        if (busy || !modal.isOpen()) return;
        var raw = textarea ? textarea.value.trim() : "";
        var folderVal = folderInput ? folderInput.value.trim() : "";
        if (!raw && !folderVal) {
          showErr(t("paste_card_empty_err"));
          if (textarea) textarea.focus();
          return;
        }
        var modeArg = needsChoiceActive ? selectedMode : null;
        var repoArg = null;
        if (modeArg === "existing") {
          repoArg = existingRepoInput ? existingRepoInput.value.trim() : "";
          var parts = repoArg.split("/");
          if (parts.length !== 2 || !parts[0].trim() || !parts[1].trim()) {
            showErr(t("card_choice_existing_err"));
            if (existingRepoInput) existingRepoInput.focus();
            return;
          }
        }
        var pathArg = folderVal || needsChoiceFolder || null;
        var sigAtReq = currentRequestSig();
        var seq = ++reqSeq;
        busy = true;
        activePreview = null;
        previewSig = "";
        showErr("");
        if (previewWrap) previewWrap.classList.add("is-hidden-el");
        syncButtons();

        window.DotBridgeData.deviceCardPreview(st.activePeerId, raw, pathArg, modeArg, repoArg).then(function (res) {
          if (seq !== reqSeq || !modal.isOpen()) return;
          busy = false;
          if (!res) {
            showErr(t("op_failed"));
            syncButtons();
            return;
          }
          if (res.code === "needs_choice") {
            renderChoiceSection(res);
            syncButtons();
            return;
          }
          var blocked = isPreviewBlocked(res);
          if (blocked) {
            activePreview = res;
            previewSig = sigAtReq;
            renderPlanAndPreview(res, true);
            syncButtons();
            return;
          }
          if (res.ok === false || !res.preview_hash) {
            showErr(res.error || t("op_failed"));
            syncButtons();
            return;
          }
          activePreview = res;
          previewSig = sigAtReq;
          renderPlanAndPreview(res, false);
          syncButtons();
        }).catch(function () {
          if (seq !== reqSeq || !modal.isOpen()) return;
          busy = false;
          showErr(t("op_failed"));
          syncButtons();
        });
      });

      confirmBtn = el("button", "composer-send sheet-primary-btn device-modal-confirm is-hidden-el", t("paste_card_confirm_btn"));
      confirmBtn.addEventListener("click", function () {
        if (busy || !modal.isOpen()) return;
        if (!activePreview || !activePreview.preview_hash || isPreviewBlocked(activePreview) || previewSig !== currentRequestSig()) return;
        var seq = ++reqSeq;
        busy = true;
        showErr("");
        syncButtons();

        window.DotBridgeData.deviceCardConfirm(activePreview.preview_hash).then(function (res) {
          if (seq !== reqSeq || !modal.isOpen()) return;
          busy = false;
          if (!res || res.ok === false) {
            showErr((res && res.error) || t("op_failed"));
            syncButtons();
            return;
          }
          modal.close();
          st.scrollToLatest = true;
          toast(t("paste_card_sent"));
          refresh();
        }).catch(function () {
          if (seq !== reqSeq || !modal.isOpen()) return;
          busy = false;
          showErr(t("op_failed"));
          syncButtons();
        });
      });

      modal.controls.appendChild(previewBtn);
      modal.controls.appendChild(confirmBtn);
      syncButtons();
      if (textarea) textarea.focus();
    }

    // Hands a message off by the rule of a letter's button (DotBridgeHandoff.open): straight to the default the button
    // names while its folder is there, otherwise, when that fails (with the reason) and with choose, in the dialog.
    // On its way to the default it goes on whatever is done here meanwhile (another conversation, another message's
    // button); only a dialog that just asks is not opened any more then (ticket).
    function handOffMessage(msg, choose) {
      var Handoff = window.DotBridgeHandoff;
      var said = choose ? null : Handoff.defaultTarget();
      var key = "device/" + msg.id;
      if (msg.from !== st.activePeerId || modalHost.isOpen() || !Handoff.begin(key, said)) return;
      var ticket = ++st.actionSerial;
      var visit = Handoff.visit();

      function handedOff(label, res) {
        // Got by an AI it is marked as read: the row stays as it is, with the countdown in it.
        st.markedHere.set(msg.id, { handoff: true });
        toast(Handoff.outcomeText(Object.assign({ target: { label: label } }, res)), 4000);
        refresh();
      }

      function refusal(res) {
        return res && res.outcome ? Handoff.outcomeText(res) : ((res && res.error) || t("op_failed"));
      }

      fetchHandoffTargets().then(function (view) {
        if (!said && ticket !== st.actionSerial) {
          Handoff.end(key);
          return;
        }
        // The default first; without one, handed off before: the target it reached last, when this device still has
        // it (as on a letter's card).
        var again = said && view && view.default ? null : Handoff.lastTarget(msg.handoffs);
        var chosen = again && ((view && view.options) || []).some(function (o) { return o.id === again; })
          ? again : initialTarget(view);
        // Nothing chosen yet (the saved target has gone): the preview is made for "file", which is always there,
        // and the picker shows no choice until one is made.
        var currentValues = { id: msg.id, target: chosen || "file" };
        return window.DotBridgeData.devicesPreview("handoff", currentValues).then(function (preview) {
          if (!preview || preview.ok === false) return { preview: preview, error: said ? refusal(preview) : "" };
          var target = Handoff.straightTo(said, preview.targets || view, [preview]);
          if (!target || target.id !== currentValues.target) return { preview: preview };
          return window.DotBridgeData.devicesConfirm("handoff", currentValues, preview.preview_hash, true).catch(function () {
            return null;
          }).then(function (res) {
            if (visit !== Handoff.visit()) {   // another conversation, or closed: only what is shown is refreshed
              refresh();
              return null;
            }
            if (res && res.ok) {
              handedOff(target.label, res);
              return null;
            }
            // Nothing was opened anywhere else, and its review was used up: a new one, for the dialog.
            refresh();
            return window.DotBridgeData.devicesPreview("handoff", currentValues).then(function (next) {
              return { preview: next, error: refusal(res) };
            });
          });
        }).then(function (went) {
          Handoff.end(key);
          Handoff.useTargets(view);
          if (!went || visit !== Handoff.visit() || (!went.error && ticket !== st.actionSerial)) return;
          var firstPreview = went.preview;
          if (!firstPreview || firstPreview.ok === false || modalHost.isOpen()) {
            toast(went.error || (firstPreview && firstPreview.error) || t("op_failed"));
            return;
          }
          var activePreview = firstPreview;
          var reqSeq = 0;
          var picker = Handoff.targetPicker(firstPreview.targets || view, chosen);
          var always = Handoff.alwaysTick();
          var goalEl = el("div", "device-dialog-hint");
          var cautionEl = el("div", "device-handoff-caution");
          var folderEl = el("div", "device-dialog-field");
          var rawEl = el("pre", "device-raw-pre");
          var errEl = el("div", "device-dialog-error is-hidden-el");
          errEl.setAttribute("role", "alert");
          var modal = null;

          function showError(text) {
            errEl.textContent = text || "";
            errEl.classList.toggle("is-hidden-el", !text);
          }

          function ready() {
            var option = picker.option();
            return Boolean(option && activePreview && activePreview.preview_hash
              && currentValues.target === option.id
              && (!Handoff.needsFolder(option) || activePreview.workspace_state === "linked"));
          }

          function syncConfirm() {
            if (modal && modal.confirmBtn && !modal.isBusy()) modal.confirmBtn.disabled = !ready();
          }

          function paintPreview(p) {
            goalEl.textContent = t("handoff_goal_brief");
            var analysis = (p && p.analysis !== undefined) ? p.analysis : msg.analysis;
            if (!analysis) {
              var manualText = t("analysis_manual_notice");
              if ((p && p.prior_risk) || msg.prior_risk) {
                manualText += "\n" + priorRiskNote((p && p.prior_risk) || msg.prior_risk);
              }
              cautionEl.textContent = manualText;
              cautionEl.classList.remove("is-low");
            } else {
              var risk = analysis.risk_level || "unknown";
              var flags = riskFlags(analysis);
              cautionEl.textContent = riskLabel(risk) + flags;
              cautionEl.classList.toggle("is-low", risk === "low" && !flags);
            }
            rawEl.textContent = shownRaw(p && p.raw, msg.directory) || msg.body || "";
            while (folderEl.firstChild) folderEl.removeChild(folderEl.firstChild);
            folderEl.appendChild(Handoff.folderRow(p, {
              buttonLabel: t("handoff_folder_btn"),
              missingText: t("handoff_folder_none"),
              onLink: function (linkBtn) {
                linkBtn.disabled = true;
                Handoff.chooseAndLink(p.workspace, function (folder) {
                  return window.DotBridgeData.setDeviceHandoffFolder(folder);
                }, function (error, cancelled) {
                  linkBtn.disabled = false;
                  if (cancelled) return;
                  if (error) {
                    showError(error);
                    return;
                  }
                  repreview(currentValues.target);
                });
              }
            }));
            syncConfirm();
          }

          // A preview for the chosen target (it binds the target, the folder and the TargetView to the review).
          function repreview(target) {
            var nextValues = { id: msg.id, target: target || "file" };
            var seq = ++reqSeq;
            if (modal) modal.setBusy(true, t("processing"));
            return window.DotBridgeData.devicesPreview("handoff", nextValues).then(function (nextP) {
              if (seq !== reqSeq || !modal || !modal.isOpen()) return;
              modal.setBusy(false, t("handoff_confirm_btn"));
              if (!nextP || nextP.ok === false) {
                showError((nextP && nextP.error) || t("op_failed"));
                activePreview = null;
                syncConfirm();
                return;
              }
              currentValues = nextValues;
              activePreview = nextP;
              picker.set(nextP.targets, picker.value());
              paintPreview(activePreview);
            }).catch(function () {
              if (seq !== reqSeq || !modal || !modal.isOpen()) return;
              modal.setBusy(false, t("handoff_confirm_btn"));
              showError(t("op_failed"));
              activePreview = null;
              syncConfirm();
            });
          }

          modal = modalHost.open({
            title: t("handoff_title"),
            confirmLabel: t("handoff_confirm_btn"),
            blockEnter: true,
            build: function (body, api) {
              var senderName = (activePreview.sender && activePreview.sender.name) ||
                ((findDevice(msg.from) || {}).name) || "";
              if (senderName) {
                var senderGrid = el("div", "device-kv-grid");
                addKv(senderGrid, t("kv_sender"), senderName, { full: true });
                body.appendChild(senderGrid);
              }
              body.appendChild(picker.row);
              body.appendChild(picker.hint);
              body.appendChild(picker.missing);
              body.appendChild(always.row);
              body.appendChild(folderEl);
              body.appendChild(goalEl);
              body.appendChild(cautionEl);
              body.appendChild(rawEl);
              body.appendChild(el("div", "device-dialog-hint", t("handoff_note")));
              body.appendChild(errEl);

              picker.select.addEventListener("change", function () {
                if (!api.isOpen() || picker.select.disabled) return;
                showError("");
                repreview(picker.value());
              });
            },
            onConfirm: function (api) {
              if (!ready()) return;
              var option = picker.option();
              picker.select.disabled = true;
              api.setBusy(true, t("processing"));
              window.DotBridgeData.devicesConfirm("handoff", currentValues, activePreview.preview_hash, true).then(function (res) {
                return always.keep(option.id, res);
              }).then(function (res) {
                if (!api.isOpen()) return;
                picker.select.disabled = false;
                if (res && res.ok) {
                  api.close();
                  handedOff(option.label, res);
                  return;
                }
                // Nothing was opened anywhere else. Its review was used up: a new one for another try.
                api.setBusy(false, t("handoff_confirm_btn"));
                showError(refusal(res));
                refresh();
                repreview(currentValues.target);
              }).catch(function () {
                if (!api.isOpen()) return;
                picker.select.disabled = false;
                api.setBusy(false, t("handoff_confirm_btn"));
                showError(t("op_failed"));
              });
            }
          });
          paintPreview(activePreview);
          showError(went.error);
        });
      }).catch(function () {
        Handoff.end(key);
        if (said ? visit === Handoff.visit() : ticket === st.actionSerial) toast(t("op_failed"));
      });
    }

    /* ====== Send directly to the local device queue ====== */

    function sendMessage() {
      if (!st.activePeerId || isSending()) return;
      if (!canSend()) {
        toast((st.status && st.status.warning) || t("sending_paused"));
        return;
      }
      if (hasInvalidPendingFiles()) {
        if (!st.pendingFiles.some(pendingItemError)) return;
        toast(t("send_has_invalid_files"));
        return;
      }
      var bodyVal = host.composerInputEl.value.trim();
      var hasFiles = st.pendingFiles.length > 0;
      if (!bodyVal && !hasFiles) {
        toast(t("send_empty_or_files_err"));
        host.composerInputEl.focus();
        return;
      }

      var values = {
        me: st.status.me,
        tail: st.status.tail,
        to: st.activePeerId,
        body: bodyVal,
        project_id: st.selectedProjectId || null
      };
      if (hasFiles) {
        values.files = st.pendingFiles.map(function (f) {
          return f.path;
        });
      }

      var draft = { peer: st.activePeerId, values: values };
      st.sending.set(draft.peer, draft);
      renderComposer();

      function finish(res) {
        if (st.sending.get(draft.peer) !== draft) return;
        st.sending.delete(draft.peer);
        var sent = res && res.ok && res.queued;
        if (sent) st.peerDrafts.delete(draft.peer);
        if (st.activePeerId !== draft.peer) return;
        if (!sent) {
          renderComposer();
          toast((res && res.error) || t("op_failed"));
          return;
        }
        host.composerInputEl.value = "";
        st.pendingFiles = [];
        st.scrollToLatest = true;
        renderComposer();
        host.composerInputEl.focus();
        refresh();
      }
      window.DotBridgeData.devicesSend(draft.values)
        .then(finish, function () { finish(null); });
    }

    /* ====== Event Wiring ====== */

    if (host.deviceSidebarAddBtnEl) {
      host.deviceSidebarAddBtnEl.addEventListener("click", function () {
        if (modalHost.isOpen()) return;
        var isRegistered = Boolean(st.status && st.status.status !== "disabled" && st.status.me && findDevice(st.status.me));
        if (!isRegistered) {
          chatOnboarding.openEnableModal();
        } else {
          chatOnboarding.openAddDeviceModal();
        }
      });
    }

    if (host.deviceProjectBtnEl) {
      host.deviceProjectBtnEl.addEventListener("click", function (ev) {
        ev.stopPropagation();
        if (!canSend() || isSending()) return;
        st.projectMenuOpen = !st.projectMenuOpen;
        renderProjectPicker();
      });
    }

    if (host.devicePasteCardBtnEl) {
      host.devicePasteCardBtnEl.addEventListener("click", function () {
        openPasteCardModal();
      });
    }

    /* Paperclip button -> native file picker or fallback <input type="file" multiple> */
    if (host.deviceAttachBtnEl) {
      host.deviceAttachBtnEl.addEventListener("click", function () {
        if (!canSend() || isSending()) return;
        if (window.DotBridgeData && typeof window.DotBridgeData.devicePickFiles === "function") {
          window.DotBridgeData.devicePickFiles().then(function (res) {
            if (res && res.ok && Array.isArray(res.files) && res.files.length) {
              addNativePickedFiles(res.files);
              return;
            }
            if (res && (res.fallback || res.unavailable) && host.deviceFileInputEl) {
              host.deviceFileInputEl.value = "";
              host.deviceFileInputEl.click();
            } else if (res && res.error) {
              toast(res.error);
            }
          }).catch(function () {
            if (host.deviceFileInputEl) {
              host.deviceFileInputEl.value = "";
              host.deviceFileInputEl.click();
            }
          });
        } else if (host.deviceFileInputEl) {
          host.deviceFileInputEl.value = "";
          host.deviceFileInputEl.click();
        }
      });
    }

    if (host.deviceFileInputEl) {
      host.deviceFileInputEl.addEventListener("change", function () {
        if (host.deviceFileInputEl.files && host.deviceFileInputEl.files.length) {
          addBrowserFileList(host.deviceFileInputEl.files, null);
        }
        host.deviceFileInputEl.value = "";
      });
    }

    /* Drag and drop anywhere over device chat window */
    function isFileDrag(ev) {
      var dt = ev && ev.dataTransfer;
      if (!dt || !dt.types) return false;
      for (var i = 0; i < dt.types.length; i += 1) {
        if (dt.types[i] === "Files") return true;
      }
      return false;
    }

    if (host.chatWindowEl) {
      host.chatWindowEl.addEventListener("dragenter", function (ev) {
        if (!st.activePeerId || !canSend() || isSending() || !isFileDrag(ev)) return;
        ev.preventDefault();
        st.dragDepth += 1;
        if (st.dragDepth === 1) showDropOverlay();
      });

      host.chatWindowEl.addEventListener("dragover", function (ev) {
        if (!st.activePeerId || !canSend() || !isFileDrag(ev)) return;
        ev.preventDefault();
        if (ev.dataTransfer) ev.dataTransfer.dropEffect = "copy";
      });

      host.chatWindowEl.addEventListener("dragleave", function (ev) {
        if (!st.activePeerId || st.dragDepth <= 0) return;
        st.dragDepth = Math.max(0, st.dragDepth - 1);
        if (st.dragDepth === 0) hideDropOverlay();
      });

      // Keep File references before the browser clears the drag data store.
      // The document listener in pywebview serializes our ticket with the event.
      function nativeDropPaths(ev) {
        if (!window.DotBridgeData.hasBackend()) return null;
        ev.dotBridgeDropId = String(++st.pendingUid);
        var ticket = ev.dotBridgeDropId;
        return new Promise(function (resolve) {
          function finish(paths) {
            clearTimeout(timer);
            window.removeEventListener("device-drop-paths", received);
            resolve(paths);
          }
          function received(message) {
            if (message.detail.ticket === ticket) finish(message.detail.paths);
          }
          var timer = setTimeout(function () { finish([]); }, 500);
          window.addEventListener("device-drop-paths", received);
        });
      }

      function attachTransfer(data, paths) {
        var files = Array.from(data.files || []);
        var entries = [];
        var items = Array.from(data.items || []).filter(function (it) { return it.kind === "file"; });
        items.forEach(function (it, i) {
          var entry = it.webkitGetAsEntry && it.webkitGetAsEntry();
          var file = files[i] || it.getAsFile();
          if (file || entry) {
            files[i] = file || { name: entry.name };
            entries[i] = entry;
          }
        });
        addBrowserFileList(files, entries, paths);
        return files.length > 0;
      }

      host.chatWindowEl.addEventListener("drop", function (ev) {
        if (!isFileDrag(ev)) return;
        ev.preventDefault();
        hideDropOverlay();
        if (!st.activePeerId || !canSend() || isSending()) return;
        attachTransfer(ev.dataTransfer, nativeDropPaths(ev));
      });

      host.chatWindowEl.addEventListener("paste", function (ev) {
        if (!st.activePeerId || !canSend() || isSending()) return;
        var cd = ev.clipboardData;
        if (cd && attachTransfer(cd, null) && !cd.getData("text/plain")) ev.preventDefault();
      });
    }

    document.addEventListener("pointerdown", function (ev) {
      if (st.fileMenuOpen && host.deviceFileMenuEl && !host.deviceFileMenuEl.contains(ev.target)) {
        closeFileMenu();
      }
      if (st.projectMenuOpen && host.deviceProjectPickerEl && !host.deviceProjectPickerEl.contains(ev.target)) {
        closeProjectMenu();
      }
    });

    if (host.chatFeedEl) {
      host.chatFeedEl.addEventListener("scroll", closeFileMenu, { passive: true });
    }
    window.addEventListener("resize", function () {
      closeFileMenu();
      syncSidebarLayout();
    });
    window.addEventListener("blur", function () {
      closeProjectMenu();
      closeFileMenu();
      hideDropOverlay();
    });

    function onLanguageChange() {
      st.lastFeedSig = "";
      st.lastSidebarSig = "";
      if (st.activePeerId) renderConversation();
    }
    DotBridgeI18n.onChange(onLanguageChange);

    return {
      enter: enter,
      exit: exit,
      isActive: function () { return Boolean(st.activePeerId); },
      activePeerId: function () { return st.activePeerId; },
      refresh: refresh,
      sendMessage: sendMessage,
      onLanguageChange: onLanguageChange,
      modalFooter: function () { return modalHost.footer(); },
      isModalOpen: function () { return modalHost.isOpen(); },
      closeModal: function () { return modalHost.closeIfAllowed(); },
      closeFileMenu: closeFileMenu,
      closeProjectMenu: closeProjectMenu
    };
  }

  window.DotBridgeDevices = {
    t: translate,
    systemIcon: systemIcon,
    svgIcon: svgIcon,
    formatMessageTime: formatMessageTime,
    createModalHost: createModalHost,
    createDrawerController: createDrawerController,
    createChatController: createChatController
  };
})();
