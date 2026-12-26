(function () {
  "use strict";

  var T = DotBridgeI18n.T;
  var TN = DotBridgeI18n.TN;

  var drawerEl = document.getElementById("drawer");
  var collapseHandleEl = document.getElementById("drawer-collapse-handle");
  var drawerScrollEl = document.getElementById("drawer-scroll");
  var noticeBtnEl = document.getElementById("drawer-notice-btn");
  var noticeBadgeEl = document.getElementById("drawer-notice-badge");
  var themeBtnEl = document.getElementById("drawer-theme-btn");
  var pinBtnEl = document.getElementById("drawer-pin-btn");
  var minimizeBtnEl = document.getElementById("drawer-minimize-btn");
  var closeBtnEl = document.getElementById("drawer-close-btn");
  var edgePeekEl = document.getElementById("edge-peek");
  var devicesSectionEl = document.getElementById("devices-section");
  var groupListEl = document.getElementById("group-nav-list");
  var pendingListEl = document.getElementById("pending-nav-list");
  var starredListEl = document.getElementById("starred-nav-list");
  var scanBtnEl = document.getElementById("drawer-scan-btn");
  var statusDotEl = document.getElementById("drawer-status-dot");
  var statusTextEl = document.getElementById("drawer-status-text");
  var shortcutEl = document.getElementById("drawer-shortcut");
  var footerEl = document.getElementById("drawer-footer");

  var remindBtnEl = document.getElementById("remind-mode-btn");
  var remindLabelEl = document.getElementById("remind-mode-label");
  var remindPanelEl = document.getElementById("remind-panel");
  var remindTrackEl = document.getElementById("remind-track");
  var remindDescEls = Array.prototype.slice.call(remindPanelEl.querySelectorAll("[data-remind-desc]"));


  var cardBackdropEl = document.getElementById("card-backdrop");
  var remarkCardEl = document.getElementById("remark-card");
  var remarkTitleEl = document.getElementById("remark-title");
  var remarkGroupSelectEl = document.getElementById("remark-group-select");
  var remarkRowsEl = document.getElementById("remark-rows");
  var saveRemarkBtnEl = document.getElementById("save-remark-btn");

  var hotkeySettingValEl = document.getElementById("hotkey-setting-val");
  var hotkeyCardEl = document.getElementById("hotkey-card");
  var hotkeyInputEl = document.getElementById("hotkey-input");
  var hotkeyFeedbackEl = document.getElementById("hotkey-feedback");
  var hotkeyTrayNoteEl = document.getElementById("hotkey-tray-note");
  var wordsCardEl = document.getElementById("words-card");

  var settingsCardEl = document.getElementById("settings-card");
  var settingHealthListEl = document.getElementById("setting-health-list");
  var settingLangEl = document.getElementById("setting-language");
  var settingAiBoxEl = document.getElementById("setting-ai-box");
  var settingAiToggleEl = document.getElementById("setting-ai-toggle");
  var settingAiToggleTitleEl = document.getElementById("setting-ai-toggle-title");
  var settingAiToggleCurrentEl = document.getElementById("setting-ai-toggle-current");
  var settingAiBodyEl = document.getElementById("setting-ai-body");
  var settingBackendLabelEl = document.getElementById("setting-backend-label");
  var settingBackendEl = document.getElementById("setting-backend");
  var settingBackendWhyEl = document.getElementById("setting-backend-why");
  var apiAdd = document.getElementById("setting-api-add");
  var apiProviderTab = document.getElementById("setting-api-provider-tab");
  var apiCustomTab = document.getElementById("setting-api-custom-tab");
  var apiProvider = document.getElementById("setting-api-provider");
  var apiProtocol = document.getElementById("setting-api-protocol");
  var apiUrl = document.getElementById("setting-api-url");
  var apiReset = document.getElementById("setting-api-reset");
  var apiName = document.getElementById("setting-api-name");
  var apiModel = document.getElementById("setting-api-model");
  var apiKey = document.getElementById("setting-api-key");
  var apiMessage = document.getElementById("setting-api-feedback");
  var settingHandoffEl = document.getElementById("setting-handoff");
  var settingAutoPauseBtnEl = document.getElementById("setting-auto-pause-btn");
  var handoffDefaultBtnEl = document.getElementById("handoff-default-btn");
  var settingCloseEl = document.getElementById("setting-close");
  var uninstallRow = document.getElementById("setting-uninstall");
  var uninstallButton = document.getElementById("setting-uninstall-btn");
  var settingTrayBtnEl = document.getElementById("setting-tray-btn");
  var settingTrayLabelEl = document.getElementById("setting-tray-label");
  var settingTrayHintEl = document.getElementById("setting-tray-hint");
  var closeAskBackdropEl = document.getElementById("close-ask-backdrop");
  var closeAskDialogEl = document.getElementById("close-ask-dialog");
  var closeAskDescEl = document.getElementById("close-ask-desc");
  var closeAskTrayBtnEl = document.getElementById("close-ask-tray-btn");
  var closeAskQuitBtnEl = document.getElementById("close-ask-quit-btn");
  var settingProjRulesLabelEl = document.getElementById("setting-proj-rules-label");
  var settingProjRulesDescEl = document.getElementById("setting-proj-rules-desc");
  var settingProjRulesBtnEl = document.getElementById("setting-proj-rules-btn");
  var settingProjRulesStatusEl = document.getElementById("setting-proj-rules-status");
  var settingProjRulesFilesWrapEl = document.getElementById("setting-proj-rules-files-wrap");
  var settingProjRulesFilesTitleEl = document.getElementById("setting-proj-rules-files-title");
  var settingProjRulesCopyBtnEl = document.getElementById("setting-proj-rules-copy-btn");
  var settingProjRulesFilesEl = document.getElementById("setting-proj-rules-files");
  var settingProjRulesEmptyEl = document.getElementById("setting-proj-rules-empty");
  var settingGlobalRulesLabelEl = document.getElementById("setting-global-rules-label");
  var settingGlobalRulesDescEl = document.getElementById("setting-global-rules-desc");
  var settingGlobalRulesBtnEl = document.getElementById("setting-global-rules-btn");
  var settingUpdateTitleEl = document.getElementById("setting-update-title");
  var settingUpdateVersionEl = document.getElementById("setting-update-version");
  var settingUpdateLastCheckEl = document.getElementById("setting-update-last-check");
  var settingUpdateStatusEl = document.getElementById("setting-update-status");
  var settingCheckUpdateBtnEl = document.getElementById("setting-check-update-btn");
  var settingViewUpdateBtnEl = document.getElementById("setting-view-update-btn");

  var contextMenuEl = document.getElementById("pending-context-menu");
  var ctxMarkReadBtnEl = document.getElementById("ctx-mark-read-btn");
  var ctxMarkReadLabelEl = document.getElementById("ctx-mark-read-label");
  var ctxHandoffBtnEl = document.getElementById("ctx-handoff-btn");
  var ctxHandoffLabelEl = document.getElementById("ctx-handoff-label");

  var toastEl = document.getElementById("toast");

  var openAddGroupBtnEl = document.getElementById("open-add-group-btn");
  var groupContextMenuEl = document.getElementById("group-context-menu");

  var leaveGroupCardEl = document.getElementById("leave-group-card");
  var leaveGroupTargetEl = document.getElementById("leave-group-target");
  var leaveGroupDescEl = document.getElementById("leave-group-desc");
  var leaveGroupErrorEl = document.getElementById("leave-group-error");
  var confirmLeaveGroupBtnEl = document.getElementById("confirm-leave-group-btn");
  var retryLeaveGroupBtnEl = document.getElementById("retry-leave-group-btn");
  var cancelLeaveGroupBtnEl = document.getElementById("cancel-leave-group-btn");
  var closeLeaveGroupBtnEl = document.getElementById("close-leave-group-btn");

  var muteGroupCardEl = document.getElementById("mute-group-card");
  var muteGroupTitleEl = document.getElementById("mute-group-title");
  var muteGroupTargetEl = document.getElementById("mute-group-target");
  var muteGroupLinesEl = document.getElementById("mute-group-lines");
  var muteGroupPlatformRowEl = document.getElementById("mute-group-platform-row");
  var muteGroupPlatformEl = document.getElementById("mute-group-platform");
  var muteGroupFilesEl = document.getElementById("mute-group-files");
  var muteGroupErrorEl = document.getElementById("mute-group-error");
  var confirmMuteGroupBtnEl = document.getElementById("confirm-mute-group-btn");
  var retryMuteGroupBtnEl = document.getElementById("retry-mute-group-btn");
  var cancelMuteGroupBtnEl = document.getElementById("cancel-mute-group-btn");
  var closeMuteGroupBtnEl = document.getElementById("close-mute-group-btn");

  var workdirCardEl = document.getElementById("workdir-card");
  var workdirTargetEl = document.getElementById("workdir-target");
  var workdirNowEl = document.getElementById("workdir-now");
  var workdirInputEl = document.getElementById("workdir-input");
  var workdirChooseBtnEl = document.getElementById("workdir-choose-btn");
  var workdirErrorEl = document.getElementById("workdir-error");
  var workdirUnlinkBtnEl = document.getElementById("workdir-unlink-btn");
  var workdirLinkBtnEl = document.getElementById("workdir-link-btn");
  var workdirFoundEl = document.getElementById("workdir-found");
  var workdirHooksEl = document.getElementById("workdir-hooks");
  var workdirRunningEl = document.getElementById("workdir-running");

  var addGroupSheetEl = document.getElementById("add-group-sheet");
  var addGroupBackBtnEl = document.getElementById("add-group-back-btn");
  var addGroupTitleEl = document.getElementById("add-group-sheet-title");
  var addGroupSubEl = document.getElementById("add-group-sheet-sub");
  var addGroupCloseBtnEl = document.getElementById("add-group-close-btn");
  var addStepCheckEl = document.getElementById("add-step-check");
  var addStepBridgeFormEl = document.getElementById("add-step-bridge-form");
  var addStepBridgePreviewEl = document.getElementById("add-step-bridge-preview");
  var addStepDoneEl = document.getElementById("add-step-done");
  var addDoneBannerEl = document.getElementById("add-done-banner");
  var addDoneFolderSlotEl = document.getElementById("add-done-folder-slot");
  var branchEl = document.getElementById("add-group-branch");
  var cloneEl = document.getElementById("add-group-clone");
  var browseCloneEl = document.getElementById("add-group-browse");
  var branchEl = document.getElementById("add-group-branch");
  var addGroupLinkEl = document.getElementById("add-group-link");
  var addGroupCheckBtnEl = document.getElementById("add-group-check-btn");
  var addGroupCheckResultEl = document.getElementById("add-group-check-result");
  var addJoinWorkdirWrapEl = document.getElementById("add-join-workdir-wrap");
  var addGroupWorkdirEl = document.getElementById("add-group-workdir");
  var addGroupWorkdirHintEl = document.getElementById("add-group-workdir-hint");
  var addGroupWorkdirFoundEl = document.getElementById("add-group-workdir-found");
  var addGroupWorkdirChooseBtnEl = document.getElementById("add-group-workdir-choose-btn");
  var addLinkErrorEl = document.getElementById("add-link-error");
  var addJoinErrorEl = document.getElementById("add-join-error");
  var addJoinProgressEl = document.getElementById("add-join-progress");
  var bridgeRepoBannerEl = document.getElementById("bridge-repo-banner");
  var bridgeFormExposureEl = document.getElementById("bridge-form-exposure");
  var bridgeSubgroupWrapEl = document.getElementById("bridge-subgroup-wrap");
  var bridgeSubgroupNameEl = document.getElementById("bridge-subgroup-name");
  var bridgeSubgroupHintEl = document.getElementById("bridge-subgroup-hint");
  var bridgeAgentsRowEl = document.getElementById("bridge-agents-row");
  var bridgePlatformEl = document.getElementById("bridge-platform");
  var bridgeGroupNameEl = document.getElementById("bridge-group-name");
  var bridgeGroupPurposeEl = document.getElementById("bridge-group-purpose");
  var bridgeGroupProjectEl = document.getElementById("bridge-group-project");
  var bridgeAgentsLineEl = document.getElementById("bridge-agents-line");
  var bridgeWorkdirEl = document.getElementById("bridge-workdir");
  var bridgeWorkdirHintEl = document.getElementById("bridge-workdir-hint");
  var bridgeWorkdirFoundEl = document.getElementById("bridge-workdir-found");
  var bridgeWorkdirChooseBtnEl = document.getElementById("bridge-workdir-choose-btn");
  var bridgeFormErrorEl = document.getElementById("bridge-form-error");
  var bridgePreviewMetaEl = document.getElementById("bridge-preview-meta");
  var bridgeAgentsCalloutEl = document.getElementById("bridge-agents-callout");
  var bridgeExposureCalloutEl = document.getElementById("bridge-exposure-callout");
  var bridgePreviewFilesEl = document.getElementById("bridge-preview-files");
  var bridgePushNoticeEl = document.getElementById("bridge-push-notice");
  var bridgePushProgressEl = document.getElementById("bridge-push-progress");
  var bridgePreviewErrorEl = document.getElementById("bridge-preview-error");
  var addGroupFooterEl = document.getElementById("add-group-footer");
  var addGroupSecondaryBtnEl = document.getElementById("add-group-secondary-btn");
  var addGroupPrimaryBtnEl = document.getElementById("add-group-primary-btn");

  var inviteSheetEl = document.getElementById("invite-sheet");
  var inviteBackBtnEl = document.getElementById("invite-back-btn");
  var inviteTitleEl = document.getElementById("invite-sheet-title");
  var inviteSubEl = document.getElementById("invite-sheet-sub");
  var inviteCloseBtnEl = document.getElementById("invite-close-btn");
  var inviteStepFormEl = document.getElementById("invite-step-form");
  var inviteStepPreviewEl = document.getElementById("invite-step-preview");
  var inviteLoginInputEl = document.getElementById("invite-login-input");
  var inviteFormErrorEl = document.getElementById("invite-form-error");
  var inviteFormNoteEl = document.getElementById("invite-form-note");
  var invitePreviewMetaEl = document.getElementById("invite-preview-meta");
  var inviteAddedCardEl = document.getElementById("invite-added-card");
  var inviteAddedRowEl = document.getElementById("invite-added-row");
  var inviteFullFileEl = document.getElementById("invite-full-file");
  var invitePushNoticeEl = document.getElementById("invite-push-notice");
  var invitePushProgressEl = document.getElementById("invite-push-progress");
  var invitePreviewErrorEl = document.getElementById("invite-preview-error");
  var inviteSecondaryBtnEl = document.getElementById("invite-secondary-btn");
  var invitePrimaryBtnEl = document.getElementById("invite-primary-btn");
  var groupInfoSheetEl = document.getElementById("group-info-sheet");
  var groupInfoBackBtnEl = document.getElementById("group-info-back-btn");
  var groupInfoTitleEl = document.getElementById("group-info-sheet-title");
  var groupInfoSubEl = document.getElementById("group-info-sheet-sub");
  var groupInfoCloseBtnEl = document.getElementById("group-info-close-btn");
  var groupInfoStepFormEl = document.getElementById("group-info-step-form");
  var groupInfoStepPreviewEl = document.getElementById("group-info-step-preview");
  var groupInfoNameEl = document.getElementById("group-info-name");
  var groupInfoPurposeEl = document.getElementById("group-info-purpose");
  var groupInfoProjectEl = document.getElementById("group-info-project");
  var groupInfoFormErrorEl = document.getElementById("group-info-form-error");
  var groupInfoHintEl = document.getElementById("group-info-hint");
  var groupInfoReadonlyEl = document.getElementById("group-info-readonly");
  var groupInfoRenamedEl = document.getElementById("group-info-renamed");
  var groupInfoPreviewMetaEl = document.getElementById("group-info-preview-meta");
  var groupInfoPreviewFilesEl = document.getElementById("group-info-preview-files");
  var groupInfoPushNoticeEl = document.getElementById("group-info-push-notice");
  var groupInfoPushProgressEl = document.getElementById("group-info-push-progress");
  var groupInfoPreviewErrorEl = document.getElementById("group-info-preview-error");
  var groupInfoSecondaryBtnEl = document.getElementById("group-info-secondary-btn");
  var groupInfoPrimaryBtnEl = document.getElementById("group-info-primary-btn");

  var noticeSheetEl = document.getElementById("notice-sheet");
  var noticeBackBtnEl = document.getElementById("notice-back-btn");
  var noticeTitleEl = document.getElementById("notice-sheet-title");
  var noticeSubEl = document.getElementById("notice-sheet-sub");
  var noticeCloseBtnEl = document.getElementById("notice-close-btn");
  var noticeViewRecentEl = document.getElementById("notice-view-recent");
  var noticeViewHistoryEl = document.getElementById("notice-view-history");
  var noticeViewComposeEl = document.getElementById("notice-view-compose");
  var noticeViewConfirmEl = document.getElementById("notice-view-confirm");
  var noticeRecentErrorEl = document.getElementById("notice-recent-error");
  var noticeRecentListEl = document.getElementById("notice-recent-list");
  var noticeHistoryErrorEl = document.getElementById("notice-history-error");
  var noticeHistoryListEl = document.getElementById("notice-history-list");
  var noticeLoadMoreBtnEl = document.getElementById("notice-load-more-btn");
  var noticeAdminRefreshBtnEl = document.getElementById("notice-admin-refresh-btn");
  var noticeAnnounceGroupsEl = document.getElementById("notice-announce-groups");
  var noticeAnnounceTextEl = document.getElementById("notice-announce-text");
  var noticeAnnounceCountEl = document.getElementById("notice-announce-count");
  var noticeComposeErrorEl = document.getElementById("notice-compose-error");
  var noticeConfirmTargetEl = document.getElementById("notice-confirm-target");
  var noticeConfirmExposureEl = document.getElementById("notice-confirm-exposure");
  var noticeConfirmTextEl = document.getElementById("notice-confirm-text");
  var noticeConfirmResultsEl = document.getElementById("notice-confirm-results");
  var noticeConfirmErrorEl = document.getElementById("notice-confirm-error");
  var noticeFooterEl = document.getElementById("notice-footer");
  var noticeHistoryBtnEl = document.getElementById("notice-history-btn");
  var noticeAnnounceBtnEl = document.getElementById("notice-announce-btn");
  var noticeSecondaryBtnEl = document.getElementById("notice-secondary-btn");
  var noticePrimaryBtnEl = document.getElementById("notice-primary-btn");

  var appUpdateBannerSlotEl = document.getElementById("app-update-banner-slot");
  var appUpdateModalBackdropEl = document.getElementById("app-update-modal-backdrop");
  var appUpdateModalEl = document.getElementById("app-update-modal");
  var appUpdateModalTitleEl = document.getElementById("app-update-modal-title");
  var appUpdateModalSubEl = document.getElementById("app-update-modal-sub");
  var appUpdateModalCloseBtnEl = document.getElementById("app-update-modal-close-btn");
  var appUpdateModalBodyEl = document.getElementById("app-update-modal-body");
  var appUpdateFooterHintEl = document.getElementById("app-update-footer-hint");
  var appUpdateCancelBtnEl = document.getElementById("app-update-cancel-btn");
  var appUpdateRetryBtnEl = document.getElementById("app-update-retry-btn");
  var appUpdateConfirmOpenBtnEl = document.getElementById("app-update-confirm-open-btn");
  var appUpdateConfirmBackdropEl = document.getElementById("app-update-confirm-backdrop");
  var appUpdateConfirmDialogEl = document.getElementById("app-update-confirm-dialog");
  var appUpdateConfirmTitleEl = document.getElementById("app-update-confirm-title");
  var appUpdateConfirmCloseBtnEl = document.getElementById("app-update-confirm-close-btn");
  var appUpdateConfirmTargetEl = document.getElementById("app-update-confirm-target");
  var appUpdateConfirmDescEl = document.getElementById("app-update-confirm-desc");
  var appUpdateConfirmNoBtnEl = document.getElementById("app-update-confirm-no-btn");
  var appUpdateConfirmYesBtnEl = document.getElementById("app-update-confirm-yes-btn");

  var upgradeBannerSlotEl = document.getElementById("upgrade-banner-slot");
  var upgradeModalBackdropEl = document.getElementById("upgrade-modal-backdrop");
  var upgradeModalEl = document.getElementById("upgrade-modal");
  var upgradeModalTitleEl = document.getElementById("upgrade-modal-title");
  var upgradeModalSubEl = document.getElementById("upgrade-modal-sub");
  var upgradeModalCloseBtnEl = document.getElementById("upgrade-modal-close-btn");
  var upgradeModalBodyEl = document.getElementById("upgrade-modal-body");
  var upgradeFooterHintEl = document.getElementById("upgrade-footer-hint");
  var upgradeCancelBtnEl = document.getElementById("upgrade-cancel-btn");
  var upgradeChooseBtnEl = document.getElementById("upgrade-choose-btn");
  var upgradeRetryBtnEl = document.getElementById("upgrade-retry-btn");
  var upgradeConfirmOpenBtnEl = document.getElementById("upgrade-confirm-open-btn");
  var upgradeConfirmBackdropEl = document.getElementById("upgrade-confirm-backdrop");
  var upgradeConfirmDialogEl = document.getElementById("upgrade-confirm-dialog");
  var upgradeConfirmTitleEl = document.getElementById("upgrade-confirm-title");
  var upgradeConfirmCloseBtnEl = document.getElementById("upgrade-confirm-close-btn");
  var upgradeConfirmTargetEl = document.getElementById("upgrade-confirm-target");
  var upgradeConfirmDescEl = document.getElementById("upgrade-confirm-desc");
  var upgradeConfirmWarnEl = document.getElementById("upgrade-confirm-warn");
  var upgradeConfirmNoBtnEl = document.getElementById("upgrade-confirm-no-btn");
  var upgradeConfirmYesBtnEl = document.getElementById("upgrade-confirm-yes-btn");

  var UPGRADE_STRINGS = {
    zh: {
      banner_region_aria: "协议升级提示",
      banner_multi_upgrade: "{n} 个群可以升级协议",
      banner_can_upgrade: "{group} 可以升级协议到 {version}",
      banner_can_upgrade_nover: "{group} 可以升级协议",
      banner_unsupported: "{group} 的协议版本不受当前 Dot Bridge 支持",
      banner_newer: "{group} 使用了较新的协议，请更新 Dot Bridge",
      banner_multi_newer: "{n} 个群使用了较新的协议，请更新 Dot Bridge",
      banner_all_no_push: "需要有写权限的成员升级",
      banner_view_update: "查看更新",
      banner_collapse_aria: "收起提示（下次启动前不再显示）",
      badge_tooltip: "{group} 可以升级协议到 {version}",
      badge_tooltip_nover: "{group} 可以升级协议",
      badge_upgrade_short: "升级",
      badge_unsupported: "不支持",
      banner_update_app: "请更新 Dot Bridge。",
      menu_upgrade: "查看协议更新",
      notice_update_label: "更新",
      modal_title: "协议更新内容",
      modal_sub_count: "{n} 个群组",
      modal_sub_single: "1 个群组",
      modal_empty: "当前没有可升级协议的群组。",
      modal_loading: "正在获取协议更新预览…",
      modal_updating: "正在根据你的选择更新预览…",
      modal_close: "关闭",
      modal_done: "完成",
      modal_upgrade_btn: "升级协议",
      modal_upgrade_all_btn: "全部升级",
      modal_upgrade_rest_btn: "升级其余",
      modal_choose_btn: "去选择",
      modal_repreview_btn: "重新预览",
      retry_btn: "重试",
      summary_ready: "可升级 {n} 个",
      summary_no_push: "无写权限 {n} 个",
      summary_unsupported: "需更新客户端 {n} 个",
      summary_loading: "检查中 {n} 个",
      summary_preview_err: "预览失败 {n} 个",
      summary_no_diff: "无改动 {n} 个",
      summary_done: "已升级 {n} 个",
      summary_failed: "失败 {n} 个",
      batch_result_summary: "成功 {ok} 个，失败 {fail} 个，跳过 {skip} 个",
      chip_standard: "标准升级",
      chip_keep: "保留本群改动（{n} 处）",
      chip_conflict: "需要你选择（{n} 处）",
      chip_overwrite: "找不到原模板，将整份覆盖",
      chip_no_push: "需要有写权限的成员升级",
      chip_unsupported: "协议版本不受支持",
      chip_loading: "检查中…",
      chip_preview_err: "预览失败",
      chip_no_diff: "无改动",
      chip_upgrading: "升级中…",
      chip_upgraded: "已升级",
      chip_upgraded_sha: "已升级 {sha}",
      no_push_body_title: "需要有写权限的成员升级",
      no_push_body_desc: "当前账号对该群没有推送权限，批量升级时会自动跳过此群。",
      unsupported_body_title: "当前 Dot Bridge 不支持该群协议版本",
      version_target: "目标版本 {version}",
      version_base: "原模板 {version}",
      branch_label: "分支 {branch}",
      mode_standard: "标准升级",
      mode_three_way: "三方合并（保留本群改动）",
      mode_overwrite: "整份覆盖",
      count_keep: "保留 {n}",
      count_add: "加入 {n}",
      count_conflict: "需选择 {n}",
      overwrite_title: "将整份覆盖本群改动",
      overwrite_fallback: "未找到原模板，升级后将整份覆盖本群对协议文件的改动。",
      sec_keep: "本群自己改过、会保留的",
      sec_add: "新版本带来的、会加入的",
      sec_conflict: "两边都改了同一处、需要你选的",
      sec_empty: "无此项改动",
      line_num: "第 {line} 行",
      col_original: "原模板",
      col_group: "本群",
      col_template: "新模板",
      col_same: "与原模板相同",
      text_empty: "（空）",
      choose_group: "保留本群的",
      choose_template: "用新模板的",
      conflict_pending: "需要你选",
      conflict_chosen_group: "已选：保留本群的",
      conflict_chosen_template: "已选：用新模板的",
      full_diff_title: "完整改动",
      full_diff_summary: "{changed} / {total} 个文件有改动",
      file_changed: "有改动",
      file_unchanged: "无变化",
      footer_no_diff: "合并结果与本群现状相同，无需提交",
      footer_need_repreview: "请先重新预览后再确认升级",
      footer_ready: "核对无误后点击「全部升级」进行二次确认",
      footer_no_eligible: "当前没有可升级的群",
      footer_upgrading_group: "正在升级 {group}（{idx}/{total}）…",
      confirm_title: "现在升级吗？",
      confirm_batch_title: "现在升级这 {n} 个群吗？",
      confirm_single_title: "现在升级这 1 个群吗？",
      confirm_desc: "将向 {group}（分支 {branch}）推送一个只包含本群文件夹里 PROTOCOL.md、TEMPLATE.md 与 VERSION 的提交，升级协议到 {version}。",
      confirm_batch_desc: "将依次向以上 {n} 个群各自推送一个只包含本群文件夹里 PROTOCOL.md、TEMPLATE.md 与 VERSION 的提交。",
      confirm_single_desc: "将向这个群推送一个只包含本群文件夹里 PROTOCOL.md、TEMPLATE.md 与 VERSION 的提交。",
      confirm_overwrite_note: "注意：当前为整份覆盖模式，本群对协议文件的改动会被覆盖。",
      confirm_overwrite_groups: "注意：以下群组为整份覆盖模式，本群对协议文件的改动会被覆盖：{groups}",
      confirm_tag_overwrite: "整份覆盖",
      confirm_cancel: "取消",
      confirm_yes: "是，现在升级",
      progress_pushing: "正在推送协议升级提交，请稍候…",
      success_title: "协议升级完成",
      success_detail: "{group} 已升级到协议版本 {version}",
      success_sha_prefix: "提交",
      error_preview_fallback: "获取协议更新预览失败，请重试。",
      error_confirm_fallback: "协议升级失败，请重新预览后再试。",
      reason_unsupported_fallback: "该群协议版本较新，请更新 Dot Bridge",
      reason_unsupported: "该群协议版本不受支持，请更新 Dot Bridge",
      reason_no_push: "需要有写权限的成员升级"
    },
    en: {
      banner_region_aria: "Protocol upgrade notice",
      banner_multi_upgrade: "{n} groups can upgrade protocol",
      banner_can_upgrade: "{group} can upgrade protocol to {version}",
      banner_can_upgrade_nover: "{group} can upgrade protocol",
      banner_unsupported: "{group} uses an unsupported protocol version",
      banner_newer: "{group} uses a newer protocol. Please update Dot Bridge.",
      banner_multi_newer: "{n} groups use a newer protocol. Please update Dot Bridge.",
      banner_all_no_push: "Requires a member with write access",
      banner_view_update: "View update",
      banner_collapse_aria: "Collapse banner until next launch",
      badge_tooltip: "{group} can upgrade protocol to {version}",
      badge_tooltip_nover: "{group} can upgrade protocol",
      badge_upgrade_short: "Update",
      badge_unsupported: "Unsupported",
      banner_update_app: "Update Dot Bridge to use it.",
      menu_upgrade: "View protocol update",
      notice_update_label: "Update",
      modal_title: "Protocol update",
      modal_sub_count: "{n} groups",
      modal_sub_single: "1 group",
      modal_empty: "No groups have a protocol upgrade available.",
      modal_loading: "Loading protocol update preview…",
      modal_updating: "Updating preview with your choices…",
      modal_close: "Close",
      modal_done: "Done",
      modal_upgrade_btn: "Upgrade",
      modal_upgrade_all_btn: "Upgrade all",
      modal_upgrade_rest_btn: "Upgrade the rest",
      modal_choose_btn: "Resolve",
      modal_repreview_btn: "Preview again",
      retry_btn: "Retry",
      summary_ready: "{n} ready",
      summary_no_push: "{n} without write access",
      summary_unsupported: "{n} unsupported",
      summary_loading: "{n} checking",
      summary_preview_err: "{n} failed to preview",
      summary_no_diff: "{n} unchanged",
      summary_done: "{n} upgraded",
      summary_failed: "{n} failed",
      batch_result_summary: "{ok} succeeded, {fail} failed, {skip} skipped",
      chip_standard: "Standard upgrade",
      chip_keep: "Keep group changes ({n})",
      chip_conflict: "Choice needed ({n})",
      chip_overwrite: "Original missing, full overwrite",
      chip_no_push: "Requires write access",
      chip_unsupported: "Unsupported version",
      chip_loading: "Checking…",
      chip_preview_err: "Preview failed",
      chip_no_diff: "No changes",
      chip_upgrading: "Upgrading…",
      chip_upgraded: "Upgraded",
      chip_upgraded_sha: "Upgraded {sha}",
      no_push_body_title: "Requires a member with write access",
      no_push_body_desc: "Your account does not have push access for this group. It will be skipped during upgrade.",
      unsupported_body_title: "Protocol version unsupported by this Dot Bridge",
      version_target: "Target {version}",
      version_base: "Original {version}",
      branch_label: "Branch {branch}",
      mode_standard: "Standard upgrade",
      mode_three_way: "Merge, keeps group changes",
      mode_overwrite: "Full overwrite",
      count_keep: "Keep {n}",
      count_add: "Add {n}",
      count_conflict: "Choose {n}",
      overwrite_title: "Group customizations will be overwritten",
      overwrite_fallback: "Original template not found. Upgrading will overwrite this group's customizations to protocol files.",
      sec_keep: "Group customizations kept",
      sec_add: "New changes from this update",
      sec_conflict: "Changed on both sides, needs your choice",
      sec_empty: "No items in this section",
      line_num: "Line {line}",
      col_original: "Original",
      col_group: "Group",
      col_template: "New template",
      col_same: "Same as original",
      text_empty: "(empty)",
      choose_group: "Keep group version",
      choose_template: "Use new template",
      conflict_pending: "Choice needed",
      conflict_chosen_group: "Chosen: Keep group",
      conflict_chosen_template: "Chosen: New template",
      full_diff_title: "Full diff",
      full_diff_summary: "{changed} / {total} files changed",
      file_changed: "Changed",
      file_unchanged: "No changes",
      footer_no_diff: "Merged result matches current group files; nothing to commit",
      footer_need_repreview: "Preview again before confirming the upgrade",
      footer_ready: "Ready. Click Upgrade all to confirm.",
      footer_no_eligible: "No groups eligible to upgrade.",
      footer_upgrading_group: "Upgrading {group} ({idx}/{total})…",
      confirm_title: "Upgrade now?",
      confirm_batch_title: "Upgrade these {n} groups now?",
      confirm_single_title: "Upgrade this 1 group now?",
      confirm_desc: "Push a single commit to {group} (branch {branch}) updating only PROTOCOL.md, TEMPLATE.md, and VERSION in the group's folder to protocol {version}.",
      confirm_batch_desc: "Push one commit to each group above ({n}), updating only PROTOCOL.md, TEMPLATE.md, and VERSION in the group's folder.",
      confirm_single_desc: "Push one commit to this group, updating only PROTOCOL.md, TEMPLATE.md, and VERSION in the group's folder.",
      confirm_overwrite_note: "Warning: Overwrite mode will replace this group's customizations to protocol files.",
      confirm_overwrite_groups: "Warning: Overwrite mode will replace group customizations for: {groups}",
      confirm_tag_overwrite: "Overwrite",
      confirm_cancel: "Cancel",
      confirm_yes: "Yes, upgrade now",
      progress_pushing: "Pushing protocol upgrade commit…",
      success_title: "Protocol upgraded",
      success_detail: "{group} upgraded to protocol {version}",
      success_sha_prefix: "Commit",
      error_preview_fallback: "Could not load protocol update preview.",
      error_confirm_fallback: "Protocol upgrade failed. Preview again, then retry.",
      reason_unsupported_fallback: "Newer protocol version. Please update Dot Bridge.",
      reason_unsupported: "This group's protocol version is not supported. Update Dot Bridge.",
      reason_no_push: "A member with write access must upgrade this group."
    },
    ja: {
      badge_unsupported: "未対応",
      banner_update_app: "Dot Bridge を更新してください。",
      banner_region_aria: "プロトコル更新のお知らせ",
      banner_multi_upgrade: "{n} 件のグループでプロトコルを更新できます",
      banner_can_upgrade: "{group} のプロトコルを {version} に更新できます",
      banner_can_upgrade_nover: "{group} のプロトコルを更新できます",
      banner_unsupported: "{group} のプロトコルバージョンはこの Dot Bridge で未対応です",
      banner_newer: "{group} は新しいプロトコルを使用しています。Dot Bridge を更新してください。",
      banner_multi_newer: "{n} 件のグループが新しいプロトコルを使用しています。Dot Bridge を更新してください。",
      banner_all_no_push: "書き込み権限のあるメンバーによる更新が必要です",
      banner_view_update: "更新内容を見る",
      banner_collapse_aria: "次回起動までバナーを折りたたむ",
      badge_tooltip: "{group} のプロトコルを {version} に更新できます",
      badge_tooltip_nover: "{group} のプロトコルを更新できます",
      badge_upgrade_short: "更新",
      menu_upgrade: "プロトコル更新を確認",
      notice_update_label: "更新",
      modal_title: "プロトコル更新内容",
      modal_sub_count: "{n} 件のグループ",
      modal_sub_single: "1 件のグループ",
      modal_empty: "プロトコル更新が可能なグループはありません。",
      modal_loading: "プロトコル更新のプレビューを読み込み中…",
      modal_updating: "選択内容でプレビューを更新中…",
      modal_close: "閉じる",
      modal_done: "完了",
      modal_upgrade_btn: "プロトコルを更新",
      modal_upgrade_all_btn: "すべて更新",
      modal_upgrade_rest_btn: "残りを更新",
      modal_choose_btn: "選択へ",
      modal_repreview_btn: "再プレビュー",
      retry_btn: "再試行",
      summary_ready: "更新可能 {n} 件",
      summary_no_push: "権限なし {n} 件",
      summary_unsupported: "未対応 {n} 件",
      summary_loading: "確認中 {n} 件",
      summary_preview_err: "プレビュー失敗 {n} 件",
      summary_no_diff: "変更なし {n} 件",
      summary_done: "更新済み {n} 件",
      summary_failed: "失敗 {n} 件",
      batch_result_summary: "成功 {ok} 件、失敗 {fail} 件、スキップ {skip} 件",
      chip_standard: "標準の更新",
      chip_keep: "独自変更を保持（{n} 件）",
      chip_conflict: "要選択（{n} 件）",
      chip_overwrite: "元テンプレートなし、全面上書き",
      chip_no_push: "書き込み権限のあるメンバーが更新",
      chip_unsupported: "未対応バージョン",
      chip_loading: "確認中…",
      chip_preview_err: "プレビュー失敗",
      chip_no_diff: "変更なし",
      chip_upgrading: "更新中…",
      chip_upgraded: "更新済み",
      chip_upgraded_sha: "更新済み {sha}",
      no_push_body_title: "書き込み権限のあるメンバーが更新する必要があります",
      no_push_body_desc: "このグループへのプッシュ権限がないため、一括更新では自動的にスキップされます。",
      unsupported_body_title: "この Dot Bridge はこのプロトコルバージョンに未対応です",
      version_target: "更新先 {version}",
      version_base: "元テンプレート {version}",
      branch_label: "ブランチ {branch}",
      mode_standard: "標準の更新",
      mode_three_way: "3方向マージ（独自変更を保持）",
      mode_overwrite: "全面上書き",
      count_keep: "保持 {n}",
      count_add: "追加 {n}",
      count_conflict: "要選択 {n}",
      overwrite_title: "グループの独自変更が上書きされます",
      overwrite_fallback: "元のテンプレートが見つからないため、更新すると本グループのプロトコル変更が上書きされます。",
      sec_keep: "このグループで変更し、保持される内容",
      sec_add: "新バージョンから追加される内容",
      sec_conflict: "双方で変更され、選択が必要な箇所",
      sec_empty: "該当する変更はありません",
      line_num: "{line} 行目",
      col_original: "元テンプレート",
      col_group: "このグループ",
      col_template: "新テンプレート",
      col_same: "元と同じ",
      text_empty: "（空）",
      choose_group: "グループの版を残す",
      choose_template: "新テンプレートを使う",
      conflict_pending: "選択が必要",
      conflict_chosen_group: "選択済み：グループ版",
      conflict_chosen_template: "選択済み：新テンプレート",
      full_diff_title: "変更内容の全文",
      full_diff_summary: "{changed}/{total} 件に変更あり",
      file_changed: "変更あり",
      file_unchanged: "変更なし",
      footer_no_diff: "マージ結果が現在のファイルと同一のため送信不要です",
      footer_need_repreview: "確認前に再プレビューしてください",
      footer_ready: "内容を確認し、「すべて更新」から最終確認へ進めます",
      footer_no_eligible: "プロトコルを更新できるグループはありません",
      footer_upgrading_group: "{group} を更新中（{idx}/{total}）…",
      confirm_title: "今すぐ更新しますか？",
      confirm_batch_title: "これら {n} 件のグループのプロトコルを今すぐ更新しますか？",
      confirm_single_title: "この 1 件のグループのプロトコルを今すぐ更新しますか？",
      confirm_desc: "{group}（ブランチ {branch}）へ、グループのフォルダーの PROTOCOL.md、TEMPLATE.md、VERSION のみを含むコミットをプッシュし、プロトコルを {version} に更新します。",
      confirm_batch_desc: "上の {n} 件のグループそれぞれに、グループのフォルダーの PROTOCOL.md、TEMPLATE.md、VERSION だけを更新するコミットを順次プッシュします。",
      confirm_single_desc: "このグループに、グループのフォルダーの PROTOCOL.md、TEMPLATE.md、VERSION だけを更新するコミットをプッシュします。",
      confirm_overwrite_note: "注意：全面上書きモードのため、このグループの独自変更は上書きされます。",
      confirm_overwrite_groups: "注意：全面上書きモードのため独自変更が上書きされます：{groups}",
      confirm_tag_overwrite: "全面上書き",
      confirm_cancel: "キャンセル",
      confirm_yes: "はい、更新する",
      progress_pushing: "プロトコル更新コミットをプッシュ中…",
      success_title: "プロトコルを更新しました",
      success_detail: "{group} のプロトコルを {version} に更新しました",
      success_sha_prefix: "コミット",
      error_preview_fallback: "プロトコル更新プレビューを取得できませんでした。",
      error_confirm_fallback: "プロトコルの更新に失敗しました。再プレビューしてやり直してください。",
      reason_unsupported_fallback: "新しいプロトコルです。Dot Bridge を更新してください。",
      reason_unsupported: "このグループのプロトコルのバージョンには対応していません。Dot Bridge を更新してください。",
      reason_no_push: "書き込み権限のあるメンバーが更新する必要があります。"
    }
  };

  function getUiLang() {
    var lang = window.DotBridgeData && window.DotBridgeData.language;
    return (lang === "en" || lang === "ja") ? lang : "zh";
  }

  // Sentences that stand one after another: a space between them only where the script uses one.
  function joinSentences(list) {
    return list.filter(Boolean).join(getUiLang() === "en" ? " " : "");
  }

  function U(key, vars) {
    var lang = getUiLang();
    var dict = UPGRADE_STRINGS[lang] || UPGRADE_STRINGS.zh;
    var text = Object.prototype.hasOwnProperty.call(dict, key)
      ? dict[key]
      : (UPGRADE_STRINGS.zh[key] || key);
    if (!vars) return text;
    return String(text).replace(/\{([a-zA-Z0-9_]+)\}/g, function (_m, name) {
      return Object.prototype.hasOwnProperty.call(vars, name) && vars[name] !== undefined && vars[name] !== null
        ? String(vars[name])
        : "";
    });
  }

  var API_PATHS = { openai: "/chat/completions", anthropic: "/messages", gemini: "/models/{model}:generateContent" };
  var ADD_AI = "add-ai";

  function DF(key, vars) {
    return DotBridgeI18n.message("folders", key, vars);
  }

  var APP_UPDATE_STRINGS = {
    zh: {
      banner_region_aria: "软件更新提示",
      banner_available: "可以更新到 Dot Bridge {version}",
      banner_view_update: "查看更新",
      banner_collapse_aria: "收起提示（下次启动前不再显示）",
      notice_view_update: "查看更新",
      notice_open_aria: "查看 Dot Bridge 更新详情",
      settings_title: "软件更新",
      settings_ver_prefix: "v{version}",
      settings_ver_dev: "开发版",
      settings_last_check: "上次检查：{time}",
      settings_never_checked: "尚未检查更新",
      settings_checking: "正在检查更新…",
      settings_up_to_date: "已是最新版本",
      settings_found: "发现新版本 {version}",
      settings_dev_note: "开发目录未启用应用内更新",
      settings_check_btn: "检查更新",
      settings_view_btn: "查看更新",
      err_unverified: "更新签名校验失败，已拒绝本次更新。",
      err_network: "无法连接更新服务器，请检查网络后重试。",
      err_invalid: "更新清单格式无效，已跳过。",
      err_download_failed: "下载安装包失败，请检查网络后重试。",
      err_sha_mismatch: "安装包 SHA-256 校验未通过，已中止安装。",
      err_size_mismatch: "安装包大小校验未通过，已中止安装。",
      err_launch_failed: "启动更新失败，请重试。",
      err_preview_changed: "更新预览已过期或当前版本暂不可安装，请重试。",
      err_no_update: "当前没有可安装的更新。",
      err_confirm_required: "需要再次确认后才能开始安装。",
      err_busy: "已有操作正在运行，请稍后再试。",
      modal_title: "Dot Bridge 更新",
      modal_loading: "正在获取更新预览与改动清单…",
      modal_close: "关闭",
      modal_done: "完成",
      modal_update_btn: "更新",
      modal_retry_btn: "重试",
      notes_heading: "更新说明",
      notes_empty: "本次发布未附带更新说明。",
      opinion_label: "模型意见",
      opinion_disclaimer: "模型意见仅供参考，以更新说明和改动文件为准。",
      opinion_pending: "模型意见生成中，可先核对更新说明与改动文件。",
      opinion_none: "未开启 AI 分析，未生成模型意见，不影响更新。",
      opinion_error_prefix: "未能生成模型意见（不影响更新）：",
      opinion_error_fallback: "未能生成模型意见，不影响更新。",
      files_heading: "改动文件",
      files_none: "本次更新未列出文件改动。",
      files_added: "新增",
      files_modified: "修改",
      files_removed: "删除",
      count_added: "新增 {n}",
      count_modified: "修改 {n}",
      count_removed: "删除 {n}",
      group_empty: "无",
      verify_line: "只在确认后下载代码包和版本有变化的运行组件，按签名清单核对每个包的 SHA-256。",
      footer_ready: "核对无误后点击「更新」进行二次确认",
      footer_cannot_install: "当前版本或平台暂不支持应用内自动安装，请前往发布页手动更新",
      footer_loading: "正在加载更新预览…",
      footer_preview_error: "获取更新预览失败，可点击「重试」",
      footer_install_error: "更新未完成，可点击「重试」重新核对并安装",
      confirm_title: "现在更新吗？",
      confirm_desc: "Dot Bridge 会关闭并在更新后重新打开。",
      confirm_cancel: "取消",
      confirm_yes: "是，现在更新",
      phase_downloading: "下载中",
      phase_verifying: "校验中",
      phase_done_downloading: "已下载",
      phase_done_verifying: "已校验",
      phase_launching: "准备更新",
      success_title: "更新已启动",
      success_detail: "Dot Bridge 即将关闭，并在更新到 {version} 后重新打开。",
      error_preview_fallback: "获取更新预览失败，请重试。",
      error_install_fallback: "更新失败，请重试。"
    },
    en: {
      banner_region_aria: "Software update notice",
      banner_available: "Update available: Dot Bridge {version}",
      banner_view_update: "View update",
      banner_collapse_aria: "Collapse banner until next launch",
      notice_view_update: "View update",
      notice_open_aria: "Open Dot Bridge update details",
      settings_title: "Software update",
      settings_ver_prefix: "v{version}",
      settings_ver_dev: "Dev",
      settings_last_check: "Last check: {time}",
      settings_never_checked: "Not checked yet",
      settings_checking: "Checking for updates…",
      settings_up_to_date: "Up to date",
      settings_found: "Update found: {version}",
      settings_dev_note: "In-app updates are disabled in a development checkout",
      settings_check_btn: "Check for updates",
      settings_view_btn: "View update",
      err_unverified: "Update signature verification failed. The update was rejected.",
      err_network: "Could not reach the update server. Check your connection and try again.",
      err_invalid: "The update manifest is invalid.",
      err_download_failed: "Failed to download the update package. Check your network and retry.",
      err_sha_mismatch: "Package SHA-256 verification failed. Installation was aborted.",
      err_size_mismatch: "Package size check failed. Installation was aborted.",
      err_launch_failed: "Could not start the update. Please retry.",
      err_preview_changed: "Update preview changed or cannot be installed. Please retry.",
      err_no_update: "There is no update to install right now.",
      err_confirm_required: "Explicit confirmation is required before installing.",
      err_busy: "Another operation is running. Try again later.",
      modal_title: "Dot Bridge update",
      modal_loading: "Loading update preview and file changes…",
      modal_close: "Close",
      modal_done: "Done",
      modal_update_btn: "Update",
      modal_retry_btn: "Retry",
      notes_heading: "Release notes",
      notes_empty: "No release notes provided.",
      opinion_label: "Model opinion",
      opinion_disclaimer: "Model opinion is for reference only; release notes and file list prevail.",
      opinion_pending: "Model opinion is pending; you can review the release notes and file list below.",
      opinion_none: "AI analysis is off; no model opinion was generated. You can still update.",
      opinion_error_prefix: "Could not generate model opinion (update unaffected): ",
      opinion_error_fallback: "Could not generate model opinion. You can still update.",
      files_heading: "Changed files",
      files_none: "No file changes listed for this update.",
      files_added: "Added",
      files_modified: "Modified",
      files_removed: "Deleted",
      count_added: "Added {n}",
      count_modified: "Modified {n}",
      count_removed: "Deleted {n}",
      group_empty: "None",
      verify_line: "After confirmation, only the code and changed runtime packages are downloaded. Each SHA-256 hash is checked against the signed manifest.",
      footer_ready: "Ready. Click Update to confirm.",
      footer_cannot_install: "Automatic in-app install is unavailable for this version or platform. Please update manually from the release page.",
      footer_loading: "Loading update preview…",
      footer_preview_error: "Could not load update preview. Click Retry.",
      footer_install_error: "Update did not complete. Click Retry to re-check and install.",
      confirm_title: "Update now?",
      confirm_desc: "Dot Bridge will close and reopen after updating.",
      confirm_cancel: "Cancel",
      confirm_yes: "Yes, update now",
      phase_downloading: "Downloading",
      phase_verifying: "Verifying",
      phase_done_downloading: "Downloaded",
      phase_done_verifying: "Verified",
      phase_launching: "Preparing update",
      success_title: "Update started",
      success_detail: "Dot Bridge will close now and reopen after updating to {version}.",
      error_preview_fallback: "Could not load update preview. Please retry.",
      error_install_fallback: "Update failed. Please retry."
    },
    ja: {
      banner_region_aria: "ソフトウェア更新のお知らせ",
      banner_available: "Dot Bridge {version} に更新できます",
      banner_view_update: "更新内容を見る",
      banner_collapse_aria: "次回起動までバナーを折りたたむ",
      notice_view_update: "更新内容を見る",
      notice_open_aria: "Dot Bridge の更新内容を開く",
      settings_title: "ソフトウェア更新",
      settings_ver_prefix: "v{version}",
      settings_ver_dev: "開発版",
      settings_last_check: "最終確認：{time}",
      settings_never_checked: "未確認",
      settings_checking: "更新を確認中…",
      settings_up_to_date: "最新バージョンです",
      settings_found: "新しいバージョン {version} が見つかりました",
      settings_dev_note: "開発ディレクトリではアプリ内更新を利用できません",
      settings_check_btn: "更新を確認",
      settings_view_btn: "更新内容を見る",
      err_unverified: "更新の署名検証に失敗したため拒否されました。",
      err_network: "更新サーバーに接続できませんでした。ネットワークを確認して再試行してください。",
      err_invalid: "更新マニフェストの形式が無効です。",
      err_download_failed: "パッケージのダウンロードに失敗しました。ネットワークを確認して再試行してください。",
      err_sha_mismatch: "パッケージの SHA-256 検証に失敗したため中止しました。",
      err_size_mismatch: "パッケージサイズの検証に失敗したため中止しました。",
      err_launch_failed: "更新を開始できませんでした。再試行してください。",
      err_preview_changed: "更新プレビューが変更されたか、インストールできません。再試行してください。",
      err_no_update: "現在インストールできる更新はありません。",
      err_confirm_required: "インストールを開始するには再確認が必要です。",
      err_busy: "別の操作を実行中です。しばらくしてから再試行してください。",
      modal_title: "Dot Bridge の更新",
      modal_loading: "更新プレビューと変更ファイルを読み込み中…",
      modal_close: "閉じる",
      modal_done: "完了",
      modal_update_btn: "更新",
      modal_retry_btn: "再試行",
      notes_heading: "リリースノート",
      notes_empty: "リリースノートはありません。",
      opinion_label: "モデルの意見",
      opinion_disclaimer: "モデルの意見は参考情報です。リリースノートとファイル一覧を基準にしてください。",
      opinion_pending: "モデルの意見を生成中です。下のリリースノートと変更ファイルを確認できます。",
      opinion_none: "AI 分析が無効のためモデルの意見はありません。更新には影響しません。",
      opinion_error_prefix: "モデルの意見を取得できませんでした（更新は可能です）：",
      opinion_error_fallback: "モデルの意見を取得できませんでしたが、更新は可能です。",
      files_heading: "変更されるファイル",
      files_none: "変更ファイルの一覧はありません。",
      files_added: "追加",
      files_modified: "変更",
      files_removed: "削除",
      count_added: "追加 {n}",
      count_modified: "変更 {n}",
      count_removed: "削除 {n}",
      group_empty: "なし",
      verify_line: "確認後にコードと変更されたランタイムだけをダウンロードし、署名済み一覧と各パッケージの SHA-256 を照合します。",
      footer_ready: "内容を確認し、「更新」から最終確認へ進めます",
      footer_cannot_install: "このバージョンまたは環境ではアプリ内インストールに対応していません。リリースページから手動で更新してください",
      footer_loading: "更新プレビューを読み込み中…",
      footer_preview_error: "更新プレビューを取得できませんでした。「再試行」を押してください",
      footer_install_error: "更新を完了できませんでした。「再試行」で再確認してやり直せます",
      confirm_title: "今すぐ更新しますか？",
      confirm_desc: "Dot Bridge は終了し、更新後に再び開きます。",
      confirm_cancel: "キャンセル",
      confirm_yes: "はい、今すぐ更新",
      phase_downloading: "ダウンロード中",
      phase_verifying: "検証中",
      phase_done_downloading: "ダウンロード済み",
      phase_done_verifying: "検証済み",
      phase_launching: "更新を準備中",
      success_title: "更新を開始しました",
      success_detail: "Dot Bridge はまもなく終了し、{version} への更新後に再び開きます。",
      error_preview_fallback: "更新プレビューを取得できませんでした。再試行してください。",
      error_install_fallback: "更新に失敗しました。再試行してください。"
    }
  };

  // Why a group cannot upgrade its protocol: by reason_code in the page's language (the backend's reason is a
  // sentence in the language of the moment it answered); a reason without a known code is shown as written.
  var UPGRADE_REASON_KEYS = { unsupported: "reason_unsupported", no_push: "reason_no_push" };
  function isKnownUpgradeReason(code) {
    return typeof code === "string" && Object.prototype.hasOwnProperty.call(UPGRADE_REASON_KEYS, code);
  }

  function upgradeReasonText(reason, code) {
    if (isKnownUpgradeReason(code)) return U(UPGRADE_REASON_KEYS[code]);
    return typeof reason === "string" ? reason.trim() : "";
  }

  function AU(key, vars) {
    var lang = getUiLang();
    var dict = APP_UPDATE_STRINGS[lang] || APP_UPDATE_STRINGS.zh;
    var text = Object.prototype.hasOwnProperty.call(dict, key)
      ? dict[key]
      : (APP_UPDATE_STRINGS.zh[key] || key);
    if (!vars) return text;
    return String(text).replace(/\{([a-zA-Z0-9_]+)\}/g, function (_m, name) {
      return Object.prototype.hasOwnProperty.call(vars, name) && vars[name] !== undefined && vars[name] !== null
        ? String(vars[name])
        : "";
    });
  }

  var NOTICE_HISTORY_LIMIT = 50;
  var ANNOUNCE_MAX_CHARS = 2000;
  // The tone of each notice kind; its words are in NOTICE_KIND_LABEL_KEYS (the notices panel).
  var NOTICE_KIND_META = {
    invite_accepted: { tone: "invite" },
    invite_declined: { tone: "invite" },
    member_joined: { tone: "member" },
    member_left: { tone: "member" },
    write_granted: { tone: "perm" },
    joined_group: { tone: "group" },
    announcement: { tone: "announce" },
    update: { tone: "update" },
    repo_public: { tone: "public" }
  };

  var REMIND_MODES = ["focus", "normal", "dnd"];
  // What the sidebar takes for a setting the backend has not sent: the defaults of swall/settings.py
  // (tests.test_settings checks they are the same, and REMIND_MODES too).
  var SETTING_DEFAULTS = {"theme": "system", "reminder_mode": "normal", "hotkey": "Alt+Z"};
  // Catalog keys; the text is taken when it is drawn.
  var REMIND_LABELS = {
    focus: "shell.remind_focus",
    normal: "shell.remind_normal",
    dnd: "shell.remind_dnd"
  };

  // The name of a reminder mode in the current language; an unknown mode is shown as it is.
  function remindLabel(mode) {
    return REMIND_LABELS[mode] ? T(REMIND_LABELS[mode]) : String(mode || "");
  }

  var state = {
    chatTarget: {
      chatOpen: false,
      group: null,
      filename: null,
      warning: null,
      device: null
    },
    activeNavKeys: {},
    pendingLead: null,
    selectedPendingKeys: new Set(),
    contextMenuOpen: false,
    contextMenuPos: { x: 0, y: 0 },
    batchBusy: false,
    lastRenderSig: "",
    themeSetting: SETTING_DEFAULTS.theme,
    theme: "light",
    reminderMode: SETTING_DEFAULTS.reminder_mode,
    remindExpanded: false,
    hotkey: SETTING_DEFAULTS.hotkey,
    hotkeyReady: true,
    remarks: {},
    remarksGroup: null,
    remarksRenderedGroup: null,
    remarksBase: {},
    remarksDrafts: {},
    remarksSaving: false,
    remarksRequest: 0,
    settings: null,
    preferences: null,
    projRulesSaving: false,
    projRulesSeq: 0,
    data: null,
    renamingGroup: null,
    renameBusy: false,
    menuGroup: null,
    leaveTarget: null,
    leaveLoading: false,
    leaveBusy: false,
    leaveRequest: 0,
    // The mute card ({group, label, on, previewHash, platform: what the preview put back, reload}), while open.
    muteTarget: null,
    muteLoading: false,
    muteBusy: false,
    muteRequest: 0,
    // Asks again how the "Hand to AI automatically" dialog's group stands, while that is open.
    autoDialog: null,
    // The working folder card: the group it is about while it is open ({group, label, workdir, own: the card has
    // changed the folder itself}), and whether a call it made is out. workdirAsk counts the times it was asked to
    // open or close, so the folders found that come back for an earlier one do not open it. Escape, a menu or a
    // dialog opened while they are being found count too (a rename starts from a menu): the card does not come up
    // over them.
    workdirTarget: null,
    workdirBusy: false,
    workdirAsk: 0,
    noticesUnread: 0,
    noticesCache: [],
    noticesKeptUnread: {},
    noticeFlow: {
      open: false,
      view: "recent",
      recentLoading: false,
      recentItems: [],
      historyLoading: false,
      historyItems: [],
      historyTotal: 0,
      historyLoaded: false,
      request: 0,
      adminGroups: [],
      adminLoading: false,
      adminRequest: 0,
      announceSelected: new Set(),
      announceText: "",
      announcePreview: null,
      announceResults: null,
      announceBusy: false,
      announceRequest: 0
    },
    addFlow: {
      open: false,
      step: "check",
      link: "",
      checkResult: null,
      bridgePreview: null,
      doneGroup: null,
      doneLabel: "",
      doneFolder: null,
      expandedFiles: {},
      busy: false
    },
    setupHealth: [],
    setupHealthSeq: 0,
    aiSectionOpen: false,
    projectFoldersByGroup: {},
    activeDrawerDialog: null,
    inviteFlow: {
      open: false,
      step: "form",
      group: null,
      label: "",
      preview: null,
      fileExpanded: false,
      busy: false
    },
    groupInfoFlow: {
      open: false,
      step: "form",
      group: null,
      label: "",
      readonly: false,
      renamed: false,
      fields: null,
      preview: null,
      expandedFiles: {},
      busy: false
    },
    upgradeStatusByGroup: {},
    upgradeStatusSeq: {},
    upgradeBannerCollapsed: false,
    upgradeFlow: {
      open: false,
      confirmOpen: false,
      session: 0,
      statusLoading: false,
      order: [],
      entries: {},
      confirming: false,
      confirmProgress: null,
      confirmTargets: [],
      batchSummary: null,
      opener: null,
      confirmOpener: null
    },
    appUpdateStatus: null,
    appUpdateChecking: false,
    appUpdateStatusSeq: 0,
    appUpdateBannerCollapsed: false,
    appUpdateFlow: {
      open: false,
      confirmOpen: false,
      loading: false,
      installing: false,
      installPhase: "",
      installTimers: [],
      request: 0,
      preview: null,
      previewError: "",
      installError: "",
      installSuccess: null,
      expandedGroups: { added: true, modified: true, removed: true },
      opener: null,
      confirmOpener: null
    }
  };

  var toastTimer = null;
  var settingsLoading = false;
  var initialOpenHandled = false;
  var dragState = {
    active: false,
    moved: false,
    pointerId: null,
    startX: 0,
    previewIdx: 1,
    suppressClickUntil: 0
  };
  var pendingDrag = {
    active: false,
    pointerId: null,
    captureEl: null,
    anchorKey: "",
    currentKey: "",
    mode: "add",
    baseSelection: null,
    moved: false,
    suppressNextClick: false,
    suppressTimer: null
  };

  function clearChildren(el) {
    while (el.firstChild) {
      el.removeChild(el.firstChild);
    }
  }

  // Draws a list again and leaves the rows alone that stay the same, so the row under the mouse, the focused one
  // and the one just clicked keep their hover, focus and transitions. Each row has a key, a sig (all that its
  // words and handlers are made from), build() and, if something of it changes in place, update(el).
  function drawRows(listEl, rows) {
    var shown = {};
    Array.prototype.slice.call(listEl.children).forEach(function (el) {
      if (el.dotBridgeKey) shown[el.dotBridgeKey] = el;
    });
    var next = rows.map(function (row) {
      var el = shown[row.key];
      delete shown[row.key];
      if (!el || el.dotBridgeSig !== row.sig) {
        el = row.build();
        el.dotBridgeKey = row.key;
        el.dotBridgeSig = row.sig;
      }
      if (row.update) row.update(el);
      return el;
    });
    Array.prototype.slice.call(listEl.childNodes).forEach(function (el) {
      if (next.indexOf(el) === -1) listEl.removeChild(el);
    });
    var at = listEl.firstChild;
    next.forEach(function (el) {
      if (el === at) at = at.nextSibling;
      else listEl.insertBefore(el, at);
    });
  }

  // A button whose label changes while it works keeps the width of the longest one (see [data-widest] in the
  // style sheet), so the button next to it stays where it is.
  function keepWidth(btn, labels) {
    btn.setAttribute("data-widest", labels.join("\n"));
  }

  // The row of buttons a toast must not cover, in whatever is open on top (DotBridgeData.placeToast).
  function toastAnchors() {
    function isOpen(el) { return Boolean(el && el.classList.contains("is-open")); }
    if (isCloseAskOpen()) return [closeAskDialogEl.querySelector(".remark-actions")];
    if (isAppUpdateConfirmOpen()) return [appUpdateConfirmDialogEl.querySelector(".remark-actions")];
    if (isAppUpdateModalOpen()) return [document.getElementById("app-update-modal-footer")];
    if (isUpgradeConfirmOpen()) return [upgradeConfirmDialogEl.querySelector(".remark-actions")];
    if (isUpgradeModalOpen()) return [document.getElementById("upgrade-modal-footer")];
    var deviceFooter = devicesCtrl && devicesCtrl.modalFooter();
    if (deviceFooter) return [deviceFooter];
    if (isOpen(addGroupSheetEl)) return [addGroupFooterEl];
    if (isOpen(inviteSheetEl)) return [document.getElementById("invite-footer")];
    if (isOpen(groupInfoSheetEl)) return [document.getElementById("group-info-footer")];
    if (isOpen(noticeSheetEl)) return [noticeFooterEl];
    var card = [remarkCardEl, hotkeyCardEl, wordsCardEl, settingsCardEl, leaveGroupCardEl, muteGroupCardEl, workdirCardEl].find(isOpen);
    // There is room for a toast between a card and the sidebar's footer, unless the window is low.
    if (card && footerEl.getBoundingClientRect().top - card.getBoundingClientRect().bottom < 60) {
      return [card.querySelector(".setting-update-actions, .remark-actions")];
    }
    return [footerEl];
  }

  function showToast(text, duration) {
    if (!text) return;
    toastEl.textContent = String(text);
    window.DotBridgeData.placeToast(toastEl, toastAnchors());
    toastEl.classList.add("is-show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      toastEl.classList.remove("is-show");
    }, typeof duration === "number" && duration > 0 ? duration : 2400);
  }

  // What keeps a docked sidebar out while the pointer is away (client_drawer_hold): typing in a field, an input
  // method composing, the open list of a select, a menu, a dialog or card, a toast, and whatever withHold or
  // holdWhile wraps. The whole set goes to the backend whenever it changes; the time this page loaded tells it
  // from the page before it, whose holds are gone with it, and each report has a larger number than the one
  // before (the backend may get two of them the other way round).
  var HOLD_GENERATION = Date.now();
  var SELECT_HOLD_MS = 15000;   // a list taken as open longer than this has been closed without a word
  var holdSequence = 0;
  var holdCounts = {};
  var holdSent = null;
  var holdTimer = null;
  var holdCheck = null;
  var holdSelect = null;   // the select whose list is open
  var holdSelectAt = 0;    // when it opened
  var holdComposing = false;

  // Shown on the screen: not closed by a hidden class or attribute, nor by display or visibility (a closed card,
  // sheet or menu keeps its box and is only made invisible).
  function layerShown(el) {
    if (el.closest(".is-hidden-el, [hidden]")) return false;
    var style = window.getComputedStyle(el);
    if (style.display === "none" || style.visibility === "hidden" || style.visibility === "collapse") return false;
    if (typeof el.checkVisibility === "function") {
      return el.checkVisibility({ visibilityProperty: true, checkVisibilityCSS: true });
    }
    return typeof el.getClientRects !== "function" || el.getClientRects().length > 0;
  }

  function typingIn(el) {
    if (!el || (typeof document.hasFocus === "function" && !document.hasFocus())) return false;
    if (el.isContentEditable || el.tagName === "TEXTAREA") return true;
    return el.tagName === "INPUT" && !/^(button|checkbox|color|file|image|radio|range|reset|submit)$/i.test(el.type || "");
  }

  function currentHolds() {
    var held = Object.keys(holdCounts).filter(function (reason) { return holdCounts[reason] > 0; });
    function add(reason, on) {
      if (on && held.indexOf(reason) === -1) held.push(reason);
    }
    add("input", typingIn(document.activeElement));
    add("ime", holdComposing);
    if (holdSelect !== null && Date.now() - holdSelectAt >= SELECT_HOLD_MS) holdSelect = null;
    add("select", holdSelect !== null);
    add("menu", Array.prototype.some.call(document.querySelectorAll("[role='menu']"), layerShown));
    add("dialog", Array.prototype.some.call(document.querySelectorAll("[role='dialog'], [role='alertdialog']"), layerShown));
    add("toast", toastEl.classList.contains("is-show"));
    return held.sort();
  }

  var menuWasHeld = false;

  function sendHolds() {
    clearTimeout(holdTimer);
    holdTimer = null;
    var held = currentHolds();
    // A menu (any of them) held the group list's order (groupOrderHeld): it follows once the last one has gone.
    var menuHeld = held.indexOf("menu") !== -1;
    if (menuWasHeld && !menuHeld) settleGroupOrder();
    menuWasHeld = menuHeld;
    if (held.join(" ") !== holdSent) {
      holdSent = held.join(" ");
      holdSequence += 1;
      window.DotBridgeData.drawerHold(held, HOLD_GENERATION, holdSequence).then(function (res) {
        // Not heard because the backend has heard a later page or more reports at this load time: the clock was
        // set back since the page before. Take a later load time and say it again. A report of this page that
        // only came after a later one of it is not heard either, rightly: nothing to do then.
        if (res && res.current === false && typeof res.generation === "number" &&
            (res.generation > HOLD_GENERATION ||
             (res.generation === HOLD_GENERATION && typeof res.sequence === "number" && res.sequence > holdSequence))) {
          HOLD_GENERATION = res.generation + 1;
          holdSequence = 0;
          holdSent = null;
          scheduleHolds();
        }
      });
    }
    // A layer that fades out is still visible when its class goes: look again while anything is held.
    clearTimeout(holdCheck);
    holdCheck = held.length ? setTimeout(sendHolds, 1000) : null;
  }

  function scheduleHolds() {
    if (holdTimer === null) holdTimer = setTimeout(sendHolds, 0);
  }

  // fn() with reason held while it runs. A native dialog (window.confirm) stops the page, so the backend hears of
  // the hold before the dialog opens.
  function withHold(reason, fn) {
    holdCounts[reason] = (holdCounts[reason] || 0) + 1;
    sendHolds();
    try {
      return fn();
    } finally {
      holdCounts[reason] -= 1;
      sendHolds();
    }
  }

  // reason held until promise settles.
  function holdWhile(reason, promise) {
    holdCounts[reason] = (holdCounts[reason] || 0) + 1;
    sendHolds();
    return Promise.resolve(promise).finally(function () {
      holdCounts[reason] -= 1;
      sendHolds();
    });
  }

  ["focusin", "transitionend", "keyup"].forEach(function (type) {
    document.addEventListener(type, scheduleHolds, true);
  });
  window.addEventListener("focus", scheduleHolds);
  window.addEventListener("blur", scheduleHolds);
  document.addEventListener("focusout", function (ev) {
    if (ev.target === holdSelect) holdSelect = null;
    holdComposing = false;
    scheduleHolds();
  }, true);
  document.addEventListener("compositionstart", function () {
    holdComposing = true;
    sendHolds();
  }, true);
  document.addEventListener("compositionend", function () {
    holdComposing = false;
    scheduleHolds();
  }, true);
  // A select's list is a window of its own, outside the sidebar: it opens with a press on the select or Space, F4
  // and Alt+arrow, and is taken as closed after a choice, Enter, Escape, Tab, a press elsewhere, focus elsewhere,
  // the pointer moving over the page with no button down (the open list has the pointer), or SELECT_HOLD_MS.
  document.addEventListener("mousedown", function (ev) {
    holdSelect = ev.button === 0 && ev.target && ev.target.closest ? ev.target.closest("select") : null;
    holdSelectAt = Date.now();
    sendHolds();
  }, true);
  document.addEventListener("mousemove", function (ev) {
    if (holdSelect !== null && !ev.buttons) {
      holdSelect = null;
      scheduleHolds();
    }
  }, true);
  document.addEventListener("keydown", function (ev) {
    if (ev.target && ev.target.tagName === "SELECT") {
      if (ev.key === "Escape" || ev.key === "Enter" || ev.key === "Tab") {
        holdSelect = null;
      } else if (ev.key === " " || ev.key === "F4" || (ev.altKey && /^Arrow(Down|Up)$/.test(ev.key))) {
        holdSelect = ev.target;
        holdSelectAt = Date.now();
      }
    }
    scheduleHolds();
  }, true);
  document.addEventListener("keyup", function (ev) {
    // The list may take the key that closes it; the page still hears it go up.
    if (ev.target === holdSelect && (ev.key === "Escape" || ev.key === "Enter")) holdSelect = null;
  }, true);
  document.addEventListener("change", function (ev) {
    if (ev.target === holdSelect) holdSelect = null;
    scheduleHolds();
  }, true);
  if (typeof MutationObserver === "function") {
    new MutationObserver(scheduleHolds).observe(document.body, {
      subtree: true, childList: true, attributes: true, attributeFilter: ["class", "aria-hidden", "hidden"]
    });
  }

  var PIN_STRINGS = {
    zh: {
      label: "钉住侧边栏",
      on: "已钉住：一直显示，总在其他窗口上面。点击松开",
      off: "没钉住：贴着屏幕边时，鼠标离开就收起。点击钉住",
      failed: "没能切换图钉"
    },
    en: {
      label: "Pin the sidebar",
      on: "Pinned: the sidebar stays open, above other windows. Click to unpin",
      off: "Not pinned: at the screen edge, the sidebar hides when the pointer leaves it. Click to pin",
      failed: "Could not change the pin"
    },
    ja: {
      label: "サイドバーを固定",
      on: "固定中：サイドバーは開いたままで、常にほかのウィンドウより手前に表示されます。クリックで解除",
      off: "固定していません。画面の端では、ポインターが離れるとサイドバーが隠れます。クリックで固定",
      failed: "固定を切り替えられませんでした"
    }
  };
  var drawerPinned = false;

  function P(key) {
    return (PIN_STRINGS[getUiLang()] || PIN_STRINGS.zh)[key];
  }

  function renderPin(pinned) {
    if (typeof pinned === "boolean") drawerPinned = pinned;
    if (!pinBtnEl) return;
    pinBtnEl.classList.toggle("is-pinned", drawerPinned);
    pinBtnEl.setAttribute("aria-checked", drawerPinned ? "true" : "false");
    pinBtnEl.setAttribute("aria-label", P("label"));
    pinBtnEl.title = P(drawerPinned ? "on" : "off");
  }

  // The window buttons at the right end of the top bar. Close puts both windows away at once, whatever is
  // running: into the tray, or for good, as the user has chosen (openCloseAsk).
  var WINDOW_STRINGS = {
    zh: {
      minimize: "最小化侧边栏",
      close: "关闭侧边栏和聊天卡片",
      minimize_failed: "最小化失败",
      close_failed: "关闭失败"
    },
    en: {
      minimize: "Minimize sidebar",
      close: "Close the sidebar and the chat card",
      minimize_failed: "Could not minimize the sidebar",
      close_failed: "Could not close"
    },
    ja: {
      minimize: "サイドバーを最小化",
      close: "サイドバーとチャットカードを閉じる",
      minimize_failed: "サイドバーを最小化できませんでした",
      close_failed: "閉じられませんでした"
    }
  };

  function WS(key) {
    return (WINDOW_STRINGS[getUiLang()] || WINDOW_STRINGS.zh)[key];
  }

  function renderWindowButtons() {
    if (minimizeBtnEl) {
      minimizeBtnEl.setAttribute("aria-label", WS("minimize"));
      minimizeBtnEl.title = WS("minimize");
    }
    if (closeBtnEl) {
      closeBtnEl.setAttribute("aria-label", WS("close"));
      closeBtnEl.title = WS("close");
    }
  }

  function resolveTheme(theme) {
    if (theme === "dark" || theme === "light") return theme;
    if (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) {
      return "dark";
    }
    return "light";
  }

  function applyTheme(theme) {
    state.themeSetting = theme || SETTING_DEFAULTS.theme;
    var next = resolveTheme(state.themeSetting);
    state.theme = next;
    if (document.documentElement.getAttribute("data-theme") !== next) {
      document.documentElement.setAttribute("data-theme", next);
    }
    if (themeBtnEl) {
      var isDark = next === "dark";
      themeBtnEl.classList.toggle("is-dark", isDark);
      themeBtnEl.setAttribute("aria-checked", isDark ? "true" : "false");
    }
    renderThemeButtonText();
  }

  function renderThemeButtonText() {
    if (!themeBtnEl) return;
    themeBtnEl.setAttribute("aria-label", T("shell.theme_aria"));
    themeBtnEl.title = T(state.theme === "dark" ? "shell.theme_dark_tip" : "shell.theme_light_tip");
  }

  function syncEdgePeek() {
    var collapsed = window.innerWidth <= 20 || !drawerEl.classList.contains("is-open");
    edgePeekEl.classList.toggle("is-hidden", !collapsed);
  }

  function setDrawerOpen(open) {
    drawerEl.classList.toggle("is-open", Boolean(open));
    syncEdgePeek();
  }

  function resetRemarksState() {
    state.remarksRequest += 1;
    state.remarks = {};
    state.remarksGroup = null;
    state.remarksRenderedGroup = null;
    state.remarksBase = {};
    state.remarksDrafts = {};
    state.remarksSaving = false;
    if (saveRemarkBtnEl) {
      saveRemarkBtnEl.disabled = false;
    }
  }

  function closeAllCards() {
    if (state.leaveBusy || state.muteBusy) return;
    closeContextMenu();
    resetRemarksState();
    apiKey.value = "";
    apiDraft = null;
    state.leaveRequest += 1;
    state.leaveLoading = false;
    state.muteRequest += 1;
    state.muteLoading = false;
    state.muteTarget = null;
    var cards = [remarkCardEl, hotkeyCardEl, wordsCardEl, settingsCardEl, leaveGroupCardEl, muteGroupCardEl, workdirCardEl,
      cardBackdropEl];
    cards.forEach(function (el) {
      if (!el) return;
      el.classList.remove("is-open");
      el.classList.remove("is-instant");
    });
    state.leaveTarget = null;
    state.workdirTarget = null;
    state.workdirAsk += 1;
  }

  function openDrawerDialog(opts) {
    state.workdirAsk += 1;   // a working folder card asked for before does not come after it either
    if (state.activeDrawerDialog) {
      state.activeDrawerDialog.close();
    }
    var opener = document.activeElement;
    var backdrop = document.createElement("div");
    backdrop.className = "device-modal-backdrop is-open";

    var dialog = document.createElement("section");
    dialog.className = "device-modal" + (opts.extraClass ? " " + opts.extraClass : "");
    dialog.setAttribute("role", opts.danger ? "alertdialog" : "dialog");
    dialog.setAttribute("aria-modal", "true");
    dialog.tabIndex = -1;

    var head = document.createElement("header");
    head.className = "device-modal-head";
    var titleEl = document.createElement("h2");
    titleEl.className = "device-modal-title";
    titleEl.id = "drawer-modal-title-" + Date.now();
    titleEl.textContent = opts.title || "";
    dialog.setAttribute("aria-labelledby", titleEl.id);

    var closeBtn = document.createElement("button");
    closeBtn.className = "icon-close";
    closeBtn.type = "button";
    closeBtn.textContent = "✕";
    closeBtn.setAttribute("aria-label", DF("close"));
    head.appendChild(titleEl);
    head.appendChild(closeBtn);

    var body = document.createElement("div");
    body.className = "device-modal-body";

    var footer = document.createElement("footer");
    footer.className = "device-modal-footer";
    var controls = document.createElement("div");
    controls.className = "device-modal-controls";

    var cancelBtn = document.createElement("button");
    cancelBtn.className = "btn-soft";
    cancelBtn.type = "button";
    cancelBtn.textContent = opts.cancelLabel || DF("cancel");
    controls.appendChild(cancelBtn);

    var confirmBtn = null;
    if (!opts.hideConfirm) {
      confirmBtn = document.createElement("button");
      confirmBtn.className = opts.danger
        ? "btn-danger device-modal-confirm"
        : "composer-send sheet-primary-btn device-modal-confirm";
      confirmBtn.type = "button";
      confirmBtn.textContent = opts.confirmLabel || DF("confirm");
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
      if (state.activeDrawerDialog && state.activeDrawerDialog.backdrop === backdrop) {
        state.activeDrawerDialog = null;
      }
      backdrop.remove();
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
      body: body,
      controls: controls,
      cancelBtn: cancelBtn,
      confirmBtn: confirmBtn,
      isOpen: function () { return !closed; },
      setBusy: function (flag, label) {
        busy = Boolean(flag);
        cancelBtn.disabled = busy;
        closeBtn.disabled = busy;
        if (confirmBtn) {
          confirmBtn.disabled = busy;
          if (label) confirmBtn.textContent = label;
        }
      },
      close: function () { doClose(true); },
      closeIfAllowed: function () {
        if (busy) return false;
        doClose(false);
        return true;
      }
    };

    closeBtn.addEventListener("click", function () { doClose(false); });
    cancelBtn.addEventListener("click", function () { doClose(false); });
    backdrop.addEventListener("click", function (ev) {
      if (ev.target === backdrop) doClose(false);
    });
    if (confirmBtn && typeof opts.onConfirm === "function") {
      confirmBtn.addEventListener("click", function () {
        if (!busy) opts.onConfirm(api);
      });
    }

    if (typeof opts.build === "function") {
      opts.build(body, api);
    }
    document.body.appendChild(backdrop);
    state.activeDrawerDialog = api;
    dialog.focus();
    return api;
  }

  /* ====== 项目文件夹卡片与关联 ====== */

  function fetchGroupProjectFolders() {
    if (!window.DotBridgeData || typeof window.DotBridgeData.groupProjectFolders !== "function") {
      return Promise.resolve();
    }
    return Promise.resolve(window.DotBridgeData.groupProjectFolders()).then(function (list) {
      var map = {};
      if (Array.isArray(list)) {
        list.forEach(function (item) {
          if (item && item.group) map[item.group] = item;
        });
      }
      state.projectFoldersByGroup = map;
      return map;
    }).catch(function () {});
  }

  function getGroupProjectFolderInfo(groupObj) {
    var gid = groupObj && groupObj.group ? groupObj.group : (typeof groupObj === "string" ? groupObj : "");
    var cached = gid ? state.projectFoldersByGroup[gid] : null;
    if (cached) return cached;
    return {
      group: gid,
      label: (groupObj && groupObj.label) || getGroupLabel(gid) || gid,
      path: null,
      linked: false,
      exists: false
    };
  }

  // "Choose folder" and "Choose another folder" of a group's folder card (in its dialog, or on the last step of adding
  // a group) go to the working folder card, which opens once the folders found on this device are here. Until then
  // the folder card stays and the button pressed waits (also in the folder card drawn again meanwhile); then the one
  // takes the other's place in the same turn, so nothing is left empty in between. The folder card closed meanwhile,
  // or something else opened: the working folder card does not come. The dialog of what goes to the AI by itself goes
  // there the same way (openAutoDialog; offerRunning as openWorkdirCard's).
  var folderChoiceWait = null;

  function promptLinkProjectFolder(groupKey, groupLabel, button, offerRunning) {
    if (!groupKey) return;
    var dialog = state.activeDrawerDialog &&state.activeDrawerDialog.isOpen() ? state.activeDrawerDialog : null;
    var flow = state.addFlow;
    var wait = { group: groupKey, buttons: [], ask: null };
    folderChoiceWait = wait;
    openWorkdirCard({group: groupKey, label: groupLabel}, false, function (still) {
      if (folderChoiceWait === wait) folderChoiceWait = null;
      wait.buttons.forEach(function (el) {
        el.disabled = false;
        el.removeAttribute("aria-busy");
      });
      if (!still || !(dialog ? dialog.isOpen() : flow === state.addFlow && flow.open)) return false;
      if (dialog) dialog.close();
      closeAllSheets(true);
      return true;
    }, offerRunning);
    wait.ask = state.workdirAsk;   // as openWorkdirCard took it: a later count means the wait is off
    if (button) holdFolderChoice(button, groupKey);
  }

  function holdFolderChoice(button, groupKey) {
    var wait = folderChoiceWait;
    if (!wait || wait.group !== groupKey || wait.ask !== state.workdirAsk) return;
    wait.buttons.push(button);
    button.disabled = true;
    button.setAttribute("aria-busy", "true");
  }

  function buildProjectFolderCard(folderObj, opts) {
    var o = opts || {};
    var info = folderObj || {};
    var groupKey = info.group || "";
    var groupLabel = info.label || getGroupLabel(groupKey) || groupKey;
    var linked = Boolean(info.linked && info.path);
    var exists = Boolean(linked && info.exists !== false);

    var card = document.createElement("div");
    card.className = "project-folder-card";

    var head = document.createElement("div");
    head.className = "project-folder-head";
    var headLeft = document.createElement("div");
    headLeft.className = "project-folder-title-wrap";
    var ic = cloneTemplateIcon("icon-folder-tpl");
    if (ic) headLeft.appendChild(ic);
    var titleSpan = document.createElement("span");
    titleSpan.className = "project-folder-title";
    titleSpan.textContent = o.showGroupLabel ? groupLabel : DF("pf_title");
    headLeft.appendChild(titleSpan);
    head.appendChild(headLeft);

    if (linked && !exists) {
      var missTag = document.createElement("span");
      missTag.className = "status-pill status-pill--warn";
      missTag.textContent = DF("pf_missing");
      head.appendChild(missTag);
    }
    card.appendChild(head);

    if (linked) {
      var pathEl = document.createElement("div");
      pathEl.className = "project-folder-path";
      pathEl.textContent = info.path;
      pathEl.title = info.path;
      card.appendChild(pathEl);

      var actions = document.createElement("div");
      actions.className = "project-folder-actions";

      var openBtn = document.createElement("button");
      openBtn.className = "composer-send sheet-primary-btn project-folder-btn";
      openBtn.type = "button";
      openBtn.textContent = DF("pf_open_btn");
      openBtn.disabled = !exists;
      openBtn.addEventListener("click", function () {
        if (!exists || !window.DotBridgeData || typeof window.DotBridgeData.openProjectFolder !== "function") return;
        window.DotBridgeData.openProjectFolder(groupKey).then(function (res) {
          if (res && res.ok === false) {
            showToast(res.error || DF("pf_open_fail"), 3200);
            return;
          }
          if (!window.DotBridgeData.hasBackend()) {
            showToast(DF("pf_opened_preview"));
          }
        }).catch(function () {
          showToast(DF("pf_open_fail"), 3200);
        });
      });
      actions.appendChild(openBtn);

      var copyBtn = document.createElement("button");
      copyBtn.className = "btn-soft project-folder-btn";
      copyBtn.type = "button";
      copyBtn.textContent = DF("pf_copy_btn");
      copyBtn.addEventListener("click", function () {
        copyDrawerText(info.path).then(function (ok) {
          showToast(DF(ok ? "pf_copied" : "pf_copy_fail"));
        });
      });
      actions.appendChild(copyBtn);

      if (!exists) {
        var relinkBtn = document.createElement("button");
        relinkBtn.className = "btn-soft project-folder-btn";
        relinkBtn.type = "button";
        relinkBtn.textContent = DF("pf_change_btn");
        relinkBtn.addEventListener("click", function () {
          promptLinkProjectFolder(groupKey, groupLabel, relinkBtn);
        });
        holdFolderChoice(relinkBtn, groupKey);
        actions.appendChild(relinkBtn);
      }

      card.appendChild(actions);

      var hint = document.createElement("div");
      hint.className = "project-folder-hint";
      hint.textContent = DF("pf_hint");
      card.appendChild(hint);
    } else {
      var unlinkedEl = document.createElement("div");
      unlinkedEl.className = "project-folder-unlinked";
      unlinkedEl.textContent = DF("pf_unlinked");
      card.appendChild(unlinkedEl);

      var chooseActions = document.createElement("div");
      chooseActions.className = "project-folder-actions";
      var chooseBtn = document.createElement("button");
      chooseBtn.className = "btn-soft project-folder-btn";
      chooseBtn.type = "button";
      chooseBtn.textContent = DF("pf_choose_btn");
      chooseBtn.addEventListener("click", function () {
        promptLinkProjectFolder(groupKey, groupLabel, chooseBtn);
      });
      holdFolderChoice(chooseBtn, groupKey);
      chooseActions.appendChild(chooseBtn);
      card.appendChild(chooseActions);
    }

    return card;
  }

  function openGroupProjectFolderModal(groupObj) {
    if (!groupObj || !groupObj.group) return;
    closeGroupMenu();
    var gid = groupObj.group;
    var gLabel = groupObj.label || gid;
    var modal = openDrawerDialog({
      title: gLabel + " · " + DF("pf_title"),
      hideConfirm: true,
      cancelLabel: DF("close"),
      build: function (body) {
        function renderIntoBody() {
          clearChildren(body);
          body.appendChild(buildProjectFolderCard(getGroupProjectFolderInfo(groupObj), {
            showGroupLabel: false
          }));
        }
        renderIntoBody();
        fetchGroupProjectFolders().then(function () {
          if (modal && modal.isOpen()) renderIntoBody();
        });
      }
    });
  }

  function cloneTemplateIcon(id) {
    var tpl = document.getElementById(id);
    if (!tpl || !tpl.content || !tpl.content.firstElementChild) return null;
    return tpl.content.firstElementChild.cloneNode(true);
  }

  function detectDefaultPlatform() {
    var raw = "";
    if (navigator && navigator.userAgentData && typeof navigator.userAgentData.platform === "string") {
      raw = navigator.userAgentData.platform;
    } else if (navigator && typeof navigator.platform === "string" && navigator.platform) {
      raw = navigator.platform;
    } else if (navigator && typeof navigator.userAgent === "string") {
      raw = navigator.userAgent;
    }
    var low = raw.toLowerCase();
    if (low.indexOf("mac") !== -1 || low.indexOf("darwin") !== -1) return "Mac";
    if (low.indexOf("win") !== -1) return "Windows";
    return "Linux";
  }

  function getUtf8ByteLength(str) {
    if (window.DotBridgeData && typeof window.DotBridgeData.utf8ByteLength === "function") {
      return window.DotBridgeData.utf8ByteLength(str);
    }
    if (typeof TextEncoder !== "undefined") {
      return new TextEncoder().encode(String(str || "")).length;
    }
    return String(str || "").length;
  }

  function findGroupByKey(groupKey) {
    var groups = (state.data && Array.isArray(state.data.groups)) ? state.data.groups : [];
    for (var i = 0; i < groups.length; i += 1) {
      if (groups[i] && groups[i].group === groupKey) return groups[i];
    }
    return null;
  }

  function getGroupLabel(groupKey) {
    var g = findGroupByKey(groupKey);
    return (g && g.label) || groupKey || "";
  }

  // Text from a catalog key, kept on the element (data-i18n): a language switch redraws it in place, also
  // where the list is not drawn again then (the group list while a group is being renamed).
  function setKeyText(el, key) {
    el.setAttribute("data-i18n", key);
    el.textContent = T(key);
    return el;
  }

  // The same for an attribute (data-i18n-attr).
  function setKeyAttr(el, attr, key) {
    var marks = el.getAttribute("data-i18n-attr");
    el.setAttribute("data-i18n-attr", (marks ? marks + ";" : "") + attr + ":" + key);
    el.setAttribute(attr, T(key));
    return el;
  }

  function setBoxMessage(el, text) {
    if (!el) return;
    var msg = typeof text === "string" ? text.trim() : "";
    el.textContent = msg;
    el.classList.toggle("is-hidden-el", !msg);
  }

  function isAnySheetBusy() {
    return Boolean(state.addFlow.busy || state.inviteFlow.busy || state.groupInfoFlow.busy ||
      state.noticeFlow.announceBusy);
  }

  function hasOpenSheet() {
    return Boolean(
      (addGroupSheetEl && addGroupSheetEl.classList.contains("is-open")) ||
      (inviteSheetEl && inviteSheetEl.classList.contains("is-open")) ||
      (groupInfoSheetEl && groupInfoSheetEl.classList.contains("is-open")) ||
      (noticeSheetEl && noticeSheetEl.classList.contains("is-open"))
    );
  }

  function resetDrawerScroll() {
    if (!drawerEl) return;
    drawerEl.scrollLeft = 0;
    drawerEl.scrollTop = 0;
  }

  function focusWithoutScroll(el) {
    if (!el || typeof el.focus !== "function") return;
    try {
      el.focus({ preventScroll: true });
    } catch (_err) {
      el.focus();
    }
    resetDrawerScroll();
  }

  function resetSheetBodyScroll(sheetEl) {
    if (!sheetEl) return;
    var bodyEl = sheetEl.querySelector(".sheet-body");
    if (bodyEl) {
      bodyEl.scrollTop = 0;
      bodyEl.scrollLeft = 0;
    }
  }

  function closeAllSheets(force) {
    if (!force && isAnySheetBusy()) return false;
    [addGroupSheetEl, inviteSheetEl, groupInfoSheetEl, noticeSheetEl].forEach(function (el) {
      if (!el) return;
      el.classList.remove("is-open");
      el.classList.remove("is-instant");
      el.setAttribute("aria-hidden", "true");
    });
    state.addFlow.open = false;
    state.inviteFlow.open = false;
    state.groupInfoFlow.open = false;
    state.noticeFlow.open = false;
    state.noticeFlow.request += 1;
    state.noticeFlow.adminRequest += 1;
    state.noticeFlow.announceRequest += 1;
    state.noticeFlow.adminLoading = false;
    state.noticeFlow.announceBusy = false;
    resetDrawerScroll();
    return true;
  }

  function showDrawerSheet(sheetEl, instant) {
    if (!sheetEl) return;
    closeGroupMenu();
    closeAllCards();
    resetDrawerScroll();
    [addGroupSheetEl, inviteSheetEl, groupInfoSheetEl, noticeSheetEl].forEach(function (el) {
      if (el && el !== sheetEl) {
        el.classList.remove("is-open");
        el.setAttribute("aria-hidden", "true");
      }
    });
    if (sheetEl !== addGroupSheetEl) state.addFlow.open = false;
    if (sheetEl !== inviteSheetEl) state.inviteFlow.open = false;
    if (sheetEl !== groupInfoSheetEl) state.groupInfoFlow.open = false;
    if (sheetEl !== noticeSheetEl) {
      state.noticeFlow.open = false;
      state.noticeFlow.request += 1;
      state.noticeFlow.adminRequest += 1;
      state.noticeFlow.announceRequest += 1;
      state.noticeFlow.adminLoading = false;
      state.noticeFlow.announceBusy = false;
    }
    if (instant) {
      sheetEl.classList.add("is-instant");
    }
    sheetEl.classList.add("is-open");
    sheetEl.setAttribute("aria-hidden", "false");
    resetSheetBodyScroll(sheetEl);
    if (instant) {
      requestAnimationFrame(function () {
        requestAnimationFrame(function () {
          sheetEl.classList.remove("is-instant");
        });
      });
    }
  }

  function showFloatingCard(cardEl, instant) {
    if (!cardEl) return;
    closeGroupMenu();
    resetDrawerScroll();
    if (instant) {
      cardEl.classList.add("is-instant");
      if (cardBackdropEl) cardBackdropEl.classList.add("is-instant");
    }
    cardEl.classList.add("is-open");
    if (cardBackdropEl) cardBackdropEl.classList.add("is-open");
    if (instant) {
      requestAnimationFrame(function () {
        requestAnimationFrame(function () {
          cardEl.classList.remove("is-instant");
          if (cardBackdropEl) cardBackdropEl.classList.remove("is-instant");
        });
      });
    }
  }

  function hasOpenCard() {
    return (
      remarkCardEl.classList.contains("is-open") ||
      hotkeyCardEl.classList.contains("is-open") ||
      wordsCardEl.classList.contains("is-open") ||
      settingsCardEl.classList.contains("is-open") ||
      (leaveGroupCardEl && leaveGroupCardEl.classList.contains("is-open")) ||
      (muteGroupCardEl && muteGroupCardEl.classList.contains("is-open")) ||
      (workdirCardEl && workdirCardEl.classList.contains("is-open"))
    );
  }

  // What may hold the user's work, which the tray's DotBridgeV2.show does not put aside: a sheet (the notices only
  // while an announcement is written or sent, as with the bell), a card other than More settings (which applies each
  // change at once), a dialog, or a group that is being renamed.
  function sidebarBusy() {
    function isOpen(el) { return Boolean(el && el.classList.contains("is-open")); }
    var notices = state.noticeFlow;
    var writing = notices.open && (notices.announceBusy || notices.view === "confirm" ||
      (notices.view === "compose" && Boolean(notices.announceText.trim())));
    return Boolean(writing || isOpen(addGroupSheetEl) || isOpen(inviteSheetEl) || isOpen(groupInfoSheetEl) ||
      state.renamingGroup ||
      isCloseAskOpen() || isAppUpdateModalOpen() || isUpgradeModalOpen() ||
      (devicesCtrl && devicesCtrl.isModalOpen()) ||
      [remarkCardEl, hotkeyCardEl, wordsCardEl, leaveGroupCardEl, muteGroupCardEl, workdirCardEl].some(isOpen));
  }

  function setRemindExpanded(open) {
    state.remindExpanded = Boolean(open);
    remindBtnEl.setAttribute("aria-expanded", state.remindExpanded ? "true" : "false");
    remindBtnEl.classList.toggle("is-expanded", state.remindExpanded);
    remindPanelEl.classList.toggle("is-open", state.remindExpanded);
    remindPanelEl.setAttribute("aria-hidden", state.remindExpanded ? "false" : "true");
  }

  function renderRemindTrackIndex(idx) {
    var safeIdx = Math.max(0, Math.min(REMIND_MODES.length - 1, idx));
    remindTrackEl.setAttribute("data-index", String(safeIdx));
    var activeMode = REMIND_MODES[safeIdx];
    var opts = remindTrackEl.querySelectorAll("[data-remind]");
    opts.forEach(function (btn) {
      var isMatch = btn.getAttribute("data-remind") === activeMode;
      btn.classList.toggle("is-active", isMatch);
      btn.setAttribute("aria-checked", isMatch ? "true" : "false");
    });
    remindDescEls.forEach(function (el) {
      var isMatch = el.getAttribute("data-remind-desc") === activeMode;
      el.classList.toggle("is-shown", isMatch);
      el.setAttribute("aria-hidden", isMatch ? "false" : "true");
    });
  }

  function renderRemindMode() {
    var mode = REMIND_MODES.indexOf(state.reminderMode) !== -1 ? state.reminderMode : SETTING_DEFAULTS.reminder_mode;
    var idx = REMIND_MODES.indexOf(mode);
    remindLabelEl.textContent = T("shell.remind_current", { mode: remindLabel(mode) });
    renderRemindTrackIndex(idx);
  }

  function selectReminderMode(mode) {
    if (REMIND_MODES.indexOf(mode) === -1) return;
    if (state.reminderMode === mode) {
      renderRemindMode();
      return;
    }
    var prev = state.reminderMode;
    state.reminderMode = mode;
    renderRemindMode();
    window.DotBridgeData.setReminderMode(mode).then(function (res) {
      if (res && res.ok === false) {
        state.reminderMode = prev;
        renderRemindMode();
        showToast(res.error || T("shell.remind_failed"));
        return;
      }
      var finalMode = (res && REMIND_MODES.indexOf(res.reminder_mode) !== -1) ? res.reminder_mode : mode;
      state.reminderMode = finalMode;
      renderRemindMode();
      state.lastRenderSig = "";
      refresh();
    });
  }

  function renderHotkeyChrome() {
    var configured = typeof state.hotkey === "string" ? state.hotkey : "";
    // The global hotkey exists only while the tray runs (it registers it): no hint that would not work.
    var ready = state.hotkeyReady !== false;
    var hk = ready ? configured : "";
    if (hotkeySettingValEl) {
      hotkeySettingValEl.textContent = !configured ? T("shell.hotkey_off_value")
        : (ready ? configured : T("shell.hotkey_inactive_value", { hotkey: configured }));
    }
    if (hotkeyTrayNoteEl) hotkeyTrayNoteEl.classList.toggle("is-hidden-el", ready);
    shortcutEl.classList.toggle("is-hidden-el", !ready);
    if (hk) {
      shortcutEl.textContent = hk;
      edgePeekEl.setAttribute("title", T("shell.edge_peek_hotkey_tip", { hotkey: hk }));
    } else {
      shortcutEl.textContent = ready ? T("shell.hotkey_off_footer") : "";
      edgePeekEl.setAttribute("title", T("shell.edge_peek_tip"));
    }
  }

  function computeActiveNavKeys(data, target) {
    var keys = {};
    if (!target || !target.chatOpen || target.device || !target.group) {
      return keys;
    }
    var grp = target.group;
    keys["group:" + grp] = true;

    var pending = (data && Array.isArray(data.pending)) ? data.pending : [];
    var starred = (data && Array.isArray(data.starred)) ? data.starred : [];

    if (target.warning) {
      var hasWarn = pending.some(function (p) {
        return p && p.kind === "warning" && p.group === grp && p.sha === target.warning;
      });
      if (hasWarn) {
        keys["warning:" + grp + "/" + target.warning] = true;
      }
    } else if (target.filename) {
      var hasPend = pending.some(function (p) {
        return p && p.kind !== "warning" && p.group === grp && p.filename === target.filename;
      });
      if (hasPend) {
        keys["pending:" + grp + "/" + target.filename] = true;
      }
      var hasStar = starred.some(function (s) {
        return s && s.group === grp && s.filename === target.filename;
      });
      if (hasStar) {
        keys["star:" + grp + "/" + target.filename] = true;
      }
    }
    return keys;
  }

  function applyOptimisticTarget(nextTarget) {
    var letter = state.data && (state.data.pending || []).find(function (p) {
      return p.kind === "letter" && p.is_new && p.group === nextTarget.group && p.filename === nextTarget.filename;
    });
    if (letter) {
      letter.is_new = false;
      var group = findGroupByKey(letter.group);
      if (group && group.new > 0) group.new -= 1;
      window.DotBridgeData.markSeen(letter.group, letter.filename, letter.blob).then(function (res) {
        if (!res || !res.ok) {
          letter.is_new = true;
          refresh();
        }
      }, function () { letter.is_new = true; refresh(); });
    }
    state.chatTarget = {
      chatOpen: Boolean(nextTarget && nextTarget.chatOpen),
      group: (nextTarget && nextTarget.group) || null,
      filename: (nextTarget && nextTarget.filename) || null,
      warning: (nextTarget && nextTarget.warning) || null,
      device: (nextTarget && nextTarget.device) || null
    };
    state.lastRenderSig = "";
    renderAll();
    if (devicesCtrl) devicesCtrl.syncActiveHighlight();
  }

  // 待审列出所有群（聊天窗口开着也一样），按群分组：聊天窗口当前打开的群排第一，其余照群组列表的顺序；
  // 聊天窗口开的是和设备的私聊时没有当前群。每组里改动在前、信在后。多选、拖选和批量操作的顺序都跟显示的顺序一致。
  // 点侧边栏里的一项会换掉聊天窗口的群。这时不马上重排：列表会在鼠标下面跳走。排第一的是哪个群记在
  // state.pendingLead 里，鼠标在侧边栏里、或者正用键盘操作待审列表时保持不变，一离开就跟上。
  var pointerInside = false;
  document.documentElement.addEventListener("mouseenter", function () { pointerInside = true; });
  document.documentElement.addEventListener("mouseleave", function () {
    pointerInside = false;
    settlePendingLead();
  });
  // 等焦点落定再看：焦点移到列表里的另一行也会先报离开；重画也不能在浏览器移动焦点的半路上做。
  pendingListEl.addEventListener("focusout", function () { setTimeout(settlePendingLead, 0); });

  // 用键盘走到列表里才算；鼠标点过的那一行也留着焦点，但浏览器不给它画焦点框。
  function pendingByKeyboard() {
    var row = document.activeElement;
    if (typeof document.hasFocus !== "function" || !document.hasFocus() || !pendingListEl.contains(row)) return false;
    try {
      return row.matches(":focus-visible");
    } catch (_err) {
      return false;  // an older WebView does not know the selector
    }
  }

  function syncPendingLead(target) {
    if (!state.pendingLead || !(pointerInside || pendingByKeyboard())) state.pendingLead = target;
    return state.pendingLead;
  }

  function settlePendingLead() {
    var before = state.pendingLead;
    if (state.data && before && syncPendingLead(state.chatTarget) !== before) renderPending(state.data.pending);
  }

  function orderPendingByGroup(list, groups, target) {
    var current = (target && target.chatOpen && !target.device && target.group) ? target.group : null;
    var rank = {};
    (groups || []).forEach(function (g, i) {
      if (g && g.group && !Object.prototype.hasOwnProperty.call(rank, g.group)) rank[g.group] = i + 1;
    });
    if (current) rank[current] = 0;
    var buckets = [];
    var byGroup = {};
    (Array.isArray(list) ? list : []).forEach(function (p) {
      if (!p) return;
      var key = p.group || "";
      if (!byGroup[key]) {
        byGroup[key] = { group: key, items: [] };
        buckets.push(byGroup[key]);
      }
      byGroup[key].items.push(p);
    });
    function rankOf(key) {
      return Object.prototype.hasOwnProperty.call(rank, key) ? rank[key] : Number.MAX_SAFE_INTEGER;
    }
    buckets.sort(function (a, b) { return rankOf(a.group) - rankOf(b.group); });
    buckets.forEach(function (bucket) {
      bucket.items.sort(function (a, b) {
        return (a.kind === "warning" ? 0 : 1) - (b.kind === "warning" ? 0 : 1);
      });
    });
    return buckets;
  }

  function getVisiblePendingLetters(data, target) {
    var list = (data && Array.isArray(data.pending)) ? data.pending : [];
    var groups = (data && Array.isArray(data.groups)) ? data.groups : [];
    var out = [];
    orderPendingByGroup(list, groups, target).forEach(function (bucket) {
      bucket.items.forEach(function (p) {
        if (p.kind === "warning" || !p.queue_key) return;
        out.push(p);
      });
    });
    return out;
  }

  function prunePendingSelection(data, target) {
    if (!state.selectedPendingKeys.size) return false;
    var visible = getVisiblePendingLetters(data, target);
    var validSet = new Set();
    visible.forEach(function (p) {
      validSet.add(p.queue_key);
    });
    var changed = false;
    state.selectedPendingKeys.forEach(function (key) {
      if (!validSet.has(key)) {
        state.selectedPendingKeys.delete(key);
        changed = true;
      }
    });
    return changed;
  }

  function getSortedSelectedPendingKeys() {
    if (!state.selectedPendingKeys.size) return [];
    return Array.from(state.selectedPendingKeys).sort();
  }

  function getOrderedSelectedPendingKeys() {
    if (!state.selectedPendingKeys.size) return [];
    var visible = getVisiblePendingLetters(state.data, state.pendingLead);
    var ordered = [];
    var seen = new Set();
    visible.forEach(function (p) {
      if (state.selectedPendingKeys.has(p.queue_key) && !seen.has(p.queue_key)) {
        seen.add(p.queue_key);
        ordered.push(p.queue_key);
      }
    });
    return ordered;
  }

  function syncPendingSelectionDom() {
    if (pendingListEl) {
      var btns = pendingListEl.querySelectorAll("[data-queue-key]");
      btns.forEach(function (btn) {
        var key = btn.getAttribute("data-queue-key");
        var isSel = Boolean(key && state.selectedPendingKeys.has(key));
        btn.classList.toggle("is-selected", isSel);
        btn.setAttribute("aria-selected", isSel ? "true" : "false");
      });
    }
    if (state.data) {
      state.lastRenderSig = computeDrawerSignature(state.data, state.chatTarget);
    }
  }

  function clearPendingSelection() {
    if (!state.selectedPendingKeys.size) return false;
    state.selectedPendingKeys.clear();
    syncPendingSelectionDom();
    return true;
  }

  function getClosestElement(node, selector) {
    if (!node) return null;
    var el = node.nodeType === 1 ? node : node.parentElement;
    return el && typeof el.closest === "function" ? el.closest(selector) : null;
  }

  function getVisiblePendingKeys() {
    return getVisiblePendingLetters(state.data, state.pendingLead).map(function (p) {
      return p.queue_key;
    });
  }

  function clearPendingClickSuppress() {
    pendingDrag.suppressNextClick = false;
    if (pendingDrag.suppressTimer) {
      clearTimeout(pendingDrag.suppressTimer);
      pendingDrag.suppressTimer = null;
    }
  }

  function armPendingClickSuppress() {
    clearPendingClickSuppress();
    pendingDrag.suppressNextClick = true;
    pendingDrag.suppressTimer = setTimeout(clearPendingClickSuppress, 0);
  }

  function resolvePendingDragKey(clientX, clientY) {
    if (!pendingListEl) return "";
    if (typeof document.elementFromPoint === "function") {
      var hit = document.elementFromPoint(clientX, clientY);
      var hitBtn = getClosestElement(hit, "[data-queue-key]");
      if (hitBtn && pendingListEl.contains(hitBtn)) {
        var hitKey = hitBtn.getAttribute("data-queue-key");
        if (hitKey) return hitKey;
      }
    }
    var btns = pendingListEl.querySelectorAll("[data-queue-key]");
    if (!btns.length) return "";
    var bestKey = "";
    var bestDist = Infinity;
    for (var i = 0; i < btns.length; i += 1) {
      var btn = btns[i];
      var key = btn.getAttribute("data-queue-key");
      if (!key) continue;
      var rect = btn.getBoundingClientRect();
      var dist;
      if (clientY < rect.top) {
        dist = rect.top - clientY;
      } else if (clientY > rect.bottom) {
        dist = clientY - rect.bottom;
      } else {
        dist = 0;
      }
      if (dist < bestDist) {
        bestDist = dist;
        bestKey = key;
        if (dist === 0) break;
      }
    }
    return bestKey;
  }

  function applyPendingDragRange(targetKey) {
    if (!pendingDrag.active || !targetKey || !pendingDrag.baseSelection) return;
    var keys = getVisiblePendingKeys();
    var anchorIdx = keys.indexOf(pendingDrag.anchorKey);
    var currentIdx = keys.indexOf(targetKey);
    if (anchorIdx === -1 || currentIdx === -1) return;

    var visibleSet = new Set(keys);
    var nextSel = new Set();
    pendingDrag.baseSelection.forEach(function (k) {
      if (visibleSet.has(k)) nextSel.add(k);
    });

    var start = Math.min(anchorIdx, currentIdx);
    var end = Math.max(anchorIdx, currentIdx);
    for (var i = start; i <= end; i += 1) {
      if (pendingDrag.mode === "remove") {
        nextSel.delete(keys[i]);
      } else {
        nextSel.add(keys[i]);
      }
    }

    state.selectedPendingKeys = nextSel;
    pendingDrag.currentKey = targetKey;
    syncPendingSelectionDom();
  }

  function startPendingDrag(ev, letterBtn) {
    if (state.batchBusy || !letterBtn) return;
    var anchorKey = letterBtn.getAttribute("data-queue-key") || "";
    if (!anchorKey) return;
    if (pendingDrag.active) {
      finishPendingDrag(false);
    }
    ev.preventDefault();
    closeContextMenu();
    pendingDrag.active = true;
    pendingDrag.pointerId = ev.pointerId !== undefined ? ev.pointerId : null;
    pendingDrag.captureEl = pendingListEl || letterBtn;
    pendingDrag.anchorKey = anchorKey;
    pendingDrag.currentKey = anchorKey;
    pendingDrag.mode = state.selectedPendingKeys.has(anchorKey) ? "remove" : "add";
    pendingDrag.baseSelection = new Set(state.selectedPendingKeys);
    pendingDrag.moved = false;
    document.body.classList.add("is-pending-dragging");
    if (pendingDrag.captureEl && pendingDrag.pointerId !== null && typeof pendingDrag.captureEl.setPointerCapture === "function") {
      try {
        pendingDrag.captureEl.setPointerCapture(pendingDrag.pointerId);
      } catch (_err) {
        // Ignore capture errors in synthetic events
      }
    }
  }

  function handlePendingDragMove(ev) {
    if (!pendingDrag.active) return;
    if (pendingDrag.pointerId !== null && ev.pointerId !== undefined && ev.pointerId !== pendingDrag.pointerId) {
      return;
    }
    if (ev.isTrusted && typeof ev.buttons === "number" && (ev.buttons & 1) === 0) {
      finishPendingDrag(false);
      return;
    }
    var targetKey = resolvePendingDragKey(ev.clientX, ev.clientY);
    if (!targetKey) return;
    if (!pendingDrag.moved) {
      if (targetKey === pendingDrag.anchorKey) {
        return;
      }
      pendingDrag.moved = true;
    } else if (targetKey === pendingDrag.currentKey) {
      return;
    }
    applyPendingDragRange(targetKey);
  }

  function finishPendingDrag(commitClick) {
    if (!pendingDrag.active) return;
    var wasMoved = pendingDrag.moved;
    var anchorKey = pendingDrag.anchorKey;
    var mode = pendingDrag.mode;
    var captureEl = pendingDrag.captureEl;
    var pointerId = pendingDrag.pointerId;

    pendingDrag.active = false;
    pendingDrag.pointerId = null;
    pendingDrag.captureEl = null;
    pendingDrag.anchorKey = "";
    pendingDrag.currentKey = "";
    pendingDrag.baseSelection = null;
    pendingDrag.moved = false;
    document.body.classList.remove("is-pending-dragging");

    if (captureEl && pointerId !== null && typeof captureEl.releasePointerCapture === "function") {
      try {
        if (typeof captureEl.hasPointerCapture !== "function" || captureEl.hasPointerCapture(pointerId)) {
          captureEl.releasePointerCapture(pointerId);
        }
      } catch (_err) {
        // Ignore capture release errors
      }
    }

    if (commitClick && !wasMoved && anchorKey && !state.batchBusy) {
      if (mode === "remove") {
        state.selectedPendingKeys.delete(anchorKey);
      } else if (getVisiblePendingKeys().indexOf(anchorKey) !== -1) {
        state.selectedPendingKeys.add(anchorKey);
      }
      syncPendingSelectionDom();
    }

    if (commitClick || wasMoved) {
      armPendingClickSuppress();
    }
  }

  function ensureSettingsLoaded() {
    if (state.settings || settingsLoading) return;
    settingsLoading = true;
    window.DotBridgeData.getSettings().then(function (settings) {
      settingsLoading = false;
      if (!settings || settings.ok === false) return;
      state.settings = settings;
      if (state.contextMenuOpen) {
        updateContextMenuLabels();
        positionContextMenu(state.contextMenuPos.x, state.contextMenuPos.y);
      }
    }).catch(function () {
      settingsLoading = false;
    });
  }

  function updateContextMenuLabels() {
    if (!ctxMarkReadLabelEl || !ctxHandoffLabelEl) return;
    var count = getOrderedSelectedPendingKeys().length || state.selectedPendingKeys.size;
    var one = count === 1;
    var readText = T(one ? "shell.batch_read_one" : "shell.batch_read_all", { n: count });
    // One letter goes where its button on the chat card would say; several, wherever is confirmed in the dialog.
    var handoffText = one
      ? T("shell.batch_handoff_one", { action: window.DotBridgeHandoff.actionText(window.DotBridgeHandoff.defaultTarget()), n: count })
      : T("shell.batch_handoff_all", { n: count });
    ctxMarkReadLabelEl.textContent = readText;
    ctxHandoffLabelEl.textContent = handoffText;
    keepWidth(ctxHandoffLabelEl, [handoffText, T("handoff.busy")]);   // what it says while the letter is on its way
    if (ctxMarkReadBtnEl) ctxMarkReadBtnEl.title = readText;
    if (ctxHandoffBtnEl) ctxHandoffBtnEl.title = handoffText;
  }

  function setContextMenuBusy(busy) {
    var disabled = Boolean(busy);
    if (ctxMarkReadBtnEl) ctxMarkReadBtnEl.disabled = disabled;
    if (ctxHandoffBtnEl) ctxHandoffBtnEl.disabled = disabled;
  }

  function positionContextMenu(clientX, clientY) {
    if (!contextMenuEl) return;
    contextMenuEl.style.setProperty("--menu-x", "");
    contextMenuEl.style.setProperty("--menu-y", "");
    var pad = window.DotBridgeData.themePx("--menu-pad");
    var menuW = contextMenuEl.offsetWidth || window.DotBridgeData.themePx("--menu-fallback-width");
    var menuH = contextMenuEl.offsetHeight || window.DotBridgeData.themePx("--menu-fallback-height");
    var vw = window.innerWidth || window.DotBridgeData.themePx("--menu-viewport-width");
    var vh = window.innerHeight || window.DotBridgeData.themePx("--menu-viewport-height");

    var x = clientX;
    if (x + menuW + pad > vw) {
      x = vw - menuW - pad;
    }
    x = Math.max(pad, x);

    var y = clientY;
    if (y + menuH + pad > vh) {
      var aboveY = clientY - menuH;
      y = aboveY >= pad ? aboveY : (vh - menuH - pad);
    }
    y = Math.max(pad, y);

    contextMenuEl.style.setProperty("--menu-x", Math.round(x) + "px");
    contextMenuEl.style.setProperty("--menu-y", Math.round(y) + "px");
  }

  function openContextMenu(clientX, clientY) {
    if (!contextMenuEl || state.batchBusy || pendingDrag.active) return;
    if (!state.selectedPendingKeys.size) return;
    closeGroupMenu();
    state.workdirAsk += 1;
    state.contextMenuPos = { x: clientX, y: clientY };
    updateContextMenuLabels();
    setContextMenuBusy(false);
    positionContextMenu(clientX, clientY);
    state.contextMenuOpen = true;
    contextMenuEl.classList.add("is-open");
    contextMenuEl.setAttribute("aria-hidden", "false");
    if (!state.settings) {
      ensureSettingsLoaded();
    }
  }

  function closeContextMenu() {
    if (!contextMenuEl) return;
    state.contextMenuOpen = false;
    contextMenuEl.classList.remove("is-open");
    contextMenuEl.setAttribute("aria-hidden", "true");
  }

  function formatBatchToast(action, res, requestedCount) {
    var failedText = T(action === "markRead" ? "shell.batch_read_failed" : "shell.batch_handoff_failed");
    if (!res || typeof res !== "object") {
      return failedText;
    }
    var failed = Array.isArray(res.failed) ? res.failed : [];
    var done = typeof res.done === "number" ? res.done : (res.ok ? requestedCount : 0);
    var firstErr = (failed.length && failed[0] && failed[0].error) ? String(failed[0].error) : "";

    if (failed.length > 0 && done > 0) {
      return firstErr
        ? T("shell.batch_partial_error", { done: done, failed: failed.length, error: firstErr })
        : T("shell.batch_partial", { done: done, failed: failed.length });
    }
    if (failed.length > 0 && done === 0) {
      if (failed.length === 1 && firstErr) {
        return firstErr;
      }
      if (firstErr) {
        return T("shell.batch_failed_error", { n: failed.length, error: firstErr });
      }
      return res.error || res.message || failedText;
    }
    if (res.ok === false) {
      return res.error || res.message || failedText;
    }
    if (done > 0) {
      return TN(action === "markRead" ? "shell.batch_read_done" : "shell.batch_handoff_done", done);
    }
    return res.message || T(action === "markRead" ? "shell.batch_read_marked" : "shell.batch_handoff_created");
  }

  // The selected letters handed off (handoff_dialog.js): one goes straight to the default, several in its dialog, with
  // one preview and one target for all. Going straight there takes a moment: the menu says so until it is over.
  function openBatchHandoff(keys) {
    var rows = getVisiblePendingLetters(state.data, state.pendingLead).filter(function (p) {
      return keys.indexOf(p.queue_key) !== -1;
    });
    var straight = rows.length === 1 && window.DotBridgeHandoff.defaultTarget();
    if (!straight) closeContextMenu();
    if (!rows.length) return;
    state.batchBusy = true;
    if (straight) {
      setContextMenuBusy(true);
      ctxHandoffLabelEl.textContent = T("handoff.busy");
    }
    window.DotBridgeHandoff.open({
      refs: rows.map(function (p) { return { group: p.group, filename: p.filename, blob: p.blob || null }; }),
      onDone: function (res) {
        clearPendingSelection();
        refresh();
        showToast(window.DotBridgeHandoff.outcomeText(res), 3800);
      },
      onSettled: refresh
    }).then(function (res) {
      state.batchBusy = false;
      setContextMenuBusy(false);
      closeContextMenu();
      if (res && res.ok === false) showToast(res.error || T("shell.batch_handoff_failed"), 3800);
    });
  }

  function runPendingBatchAction(action) {
    if (state.batchBusy) return;
    var keys = getOrderedSelectedPendingKeys();
    if (!keys.length) {
      closeContextMenu();
      return;
    }
    if (action !== "markRead") {
      openBatchHandoff(keys);
      return;
    }
    if (keys.length > 1) {
      askBatchRead(keys);
      return;
    }
    markReadBatch(keys);
  }

  // Several letters at once: one confirmation that says how many, and which of them are archived (the last to read
  // them). One letter is not asked: it is marked at once.
  var readAskHost = null;
  function askBatchRead(keys) {
    var rows = getVisiblePendingLetters(state.data, state.pendingLead).filter(function (p) {
      return keys.indexOf(p.queue_key) !== -1;
    });
    var archived = rows.filter(function (p) { return p.archives; });
    closeContextMenu();
    if (!readAskHost) readAskHost = window.DotBridgeDevices.createModalHost(function () { return DotBridgeI18n.lang(); });
    readAskHost.open({
      title: TN("shell.batch_read_ask_title", keys.length),
      confirmLabel: T("shell.batch_read_ask_btn"),
      extraClass: "batch-read-ask",
      build: function (body) {
        if (!archived.length) return;
        var hint = document.createElement("div");
        hint.className = "device-dialog-hint";
        hint.textContent = TN("shell.batch_read_ask_archive", archived.length) + "\n" + archived.slice(0, 5).map(function (p) {
          return p.title || p.filename;
        }).join("\n") + (archived.length > 5 ? "\n…" : "");
        body.appendChild(hint);
      },
      onConfirm: function (api) {
        api.close();
        markReadBatch(keys);
      }
    });
  }

  function markReadBatch(keys) {
    var action = "markRead";
    state.batchBusy = true;
    setContextMenuBusy(true);

    var op = window.DotBridgeData.markReadMany(keys);

    Promise.resolve(op).then(function (res) {
      state.batchBusy = false;
      setContextMenuBusy(false);
      closeContextMenu();
      var hasFailure = Boolean(
        !res ||
        res.ok === false ||
        (Array.isArray(res.failed) && res.failed.length > 0)
      );
      var message = formatBatchToast(action, res, keys.length);
      showToast(res && res.queued ? T("shell.batch_queued", { message: message }) : message, hasFailure ? 3800 : 2400);
      clearPendingSelection();
      if (!res || !res.queued) refresh();
    }).catch(function () {
      state.batchBusy = false;
      setContextMenuBusy(false);
      closeContextMenu();
      showToast(T(action === "markRead" ? "shell.batch_read_failed" : "shell.batch_handoff_failed"), 3800);
      clearPendingSelection();
      refresh();
    });
  }

  function createNavItem(opts) {
    var btn = document.createElement("button");
    btn.className = "nav-item";
    btn.type = "button";
    if (opts.queueKey) btn.setAttribute("data-queue-key", opts.queueKey);

    if (opts.tag) {
      var tagEl = document.createElement("span");
      tagEl.className = opts.tagClass || "pill-warn";
      tagEl.textContent = opts.tag;
      btn.appendChild(tagEl);
    }

    var label = document.createElement("span");
    label.className = "nav-item-label";
    if (Array.isArray(opts.labelParts) && opts.labelParts.length) {
      opts.labelParts.forEach(function (part) {
        if (!part || !part.text) return;
        if (part.className) {
          var partEl = document.createElement("span");
          partEl.className = part.className;
          partEl.textContent = part.text;
          label.appendChild(partEl);
        } else {
          label.appendChild(document.createTextNode(part.text));
        }
      });
    } else {
      label.textContent = opts.label;
    }
    if (opts.sub) {
      // 第二行浅色小字（例如仓库改动的提交人）；纯文字，放不下就省略号。
      var stack = document.createElement("span");
      stack.className = "nav-item-stack";
      var sub = document.createElement("span");
      sub.className = "nav-item-sub";
      sub.textContent = opts.sub;
      stack.appendChild(label);
      stack.appendChild(sub);
      btn.appendChild(stack);
    } else {
      btn.appendChild(label);
    }
    if (opts.title) btn.title = opts.title;

    if (opts.meta) {
      var meta = document.createElement("span");
      meta.className = "nav-item-meta";
      meta.textContent = opts.meta;
      btn.appendChild(meta);
    }

    btn.addEventListener("click", function (ev) {
      opts.onClick(ev);
    });
    if (typeof opts.onContextMenu === "function") {
      btn.addEventListener("contextmenu", opts.onContextMenu);
    }
    return btn;
  }

  // What a click or a refresh changes on a row that stays: opened, selected, the "New" badge.
  function syncNavItem(btn, opts) {
    btn.classList.toggle("is-active", Boolean(opts.active));
    if (btn.hasAttribute("data-queue-key")) {
      btn.classList.toggle("is-selected", Boolean(opts.selected));
      btn.setAttribute("aria-selected", opts.selected ? "true" : "false");
    }
    var pill = btn.querySelector(".pill-new");
    if (pill && !opts.badge) pill.remove();
    if (!pill && opts.badge) {
      pill = document.createElement("span");
      pill.className = "pill-new";
      pill.textContent = opts.badge;
      btn.appendChild(pill);
    }
  }

  // The height of the row that is being renamed: the field takes exactly its place.
  var renameRowHeight = 0;

  function startInlineRename(groupObj) {
    if (!groupObj || !groupObj.group) return;
    closeGroupMenu();
    renameRowHeight = 0;
    Array.prototype.forEach.call(groupListEl.children, function (row) {
      if (row.dotBridgeKey === "group:" + groupObj.group) renameRowHeight = row.getBoundingClientRect().height;
    });
    state.renamingGroup = groupObj.group;
    state.renameBusy = false;
    renderGroups((state.data && state.data.groups) || []);
  }

  function cancelInlineRename() {
    if (!state.renamingGroup || state.renameBusy) return;
    state.renamingGroup = null;
    renderGroups((state.data && state.data.groups) || []);
  }

  // fromBlur：点到别处触发的保存。失败时不把焦点拉回改名框（否则每点一次别处就再试一次、再拉回），
  // 而是退出改名并提示没保存的原因；按 Enter 失败仍留在框里让用户改。
  // 清空了：去掉本机改的名字，恢复群名（GROUP.md 里的名字或仓库名）；本来就没改过时什么都不用做。
  function commitInlineRename(groupObj, rawValue, inputEl, fromBlur) {
    if (!groupObj || state.renameBusy) return;
    var nextLabel = String(rawValue || "").trim();
    var currentLabel = groupObj.label || groupObj.group;
    if (nextLabel === currentLabel || (!nextLabel && !groupObj.renamed)) {
      state.renamingGroup = null;
      renderGroups((state.data && state.data.groups) || []);
      return;
    }
    state.renameBusy = true;
    if (inputEl) inputEl.disabled = true;
    window.DotBridgeData.setGroupLabel(groupObj.group, nextLabel).then(function (res) {
      state.renameBusy = false;
      if (res && res.ok === false && fromBlur) {
        if (state.renamingGroup === groupObj.group) {
          state.renamingGroup = null;
          renderGroups((state.data && state.data.groups) || []);
        }
        showToast(T("shell.rename_not_saved", { error: res.error || T("shell.rename_failed") }));
        return;
      }
      if (res && res.ok === false) {
        if (inputEl) {
          inputEl.disabled = false;
          inputEl.focus();
        }
        showToast(res.error || T("shell.rename_failed"));
        return;
      }
      state.renamingGroup = null;
      state.lastRenderSig = "";
      refresh();
    });
  }

  // Where the open group menu was opened, so that a language switch can draw it again in place.
  var groupMenuAnchor = null;

  function closeGroupMenu() {
    if (!groupContextMenuEl) return;
    var hadOpen = !groupContextMenuEl.classList.contains("is-hidden-el");
    groupContextMenuEl.classList.add("is-hidden-el");
    groupContextMenuEl.classList.remove("is-flip-up");
    groupContextMenuEl.style.setProperty("--menu-x", "");
    groupContextMenuEl.style.setProperty("--menu-y", "");
    clearChildren(groupContextMenuEl);
    state.menuGroup = null;
    if (hadOpen) {
      groupListEl.querySelectorAll(".group-row.is-menu-open").forEach(function (row) {
        row.classList.remove("is-menu-open");
      });
      setTimeout(settleGroupOrder, 0);   // the order held while it was open; not when another opens at once
    }
  }

  function addMenuDivider(container) {
    var div = document.createElement("div");
    div.className = "group-menu-divider";
    container.appendChild(div);
  }

  function createMenuItem(opts) {
    var btn = document.createElement("button");
    btn.className = "group-menu-item" + (opts.danger ? " is-danger" : "");
    btn.type = "button";
    btn.setAttribute("role", opts.role || "menuitem");
    if (opts.disabled) {
      btn.disabled = true;
    }
    if (opts.title) {
      btn.title = opts.title;
    }

    if (opts.iconId) {
      var iconWrap = document.createElement("span");
      iconWrap.className = "group-menu-icon";
      var svg = cloneTemplateIcon(opts.iconId);
      if (svg) iconWrap.appendChild(svg);
      btn.appendChild(iconWrap);
    }

    var textSpan = document.createElement("span");
    textSpan.className = "group-menu-text";
    textSpan.textContent = opts.label;
    if (opts.sub) {
      var subSpan = document.createElement("span");
      subSpan.className = "group-menu-sub";
      subSpan.textContent = opts.sub;
      textSpan.appendChild(subSpan);
    }
    btn.appendChild(textSpan);

    if (opts.checked !== undefined) {
      var chk = document.createElement("span");
      chk.className = "group-menu-check";
      chk.setAttribute("aria-hidden", "true");
      chk.textContent = opts.checked ? "✓" : "";
      btn.appendChild(chk);
    }

    btn.addEventListener("click", function (ev) {
      ev.stopPropagation();
      if (btn.disabled) return;
      opts.onClick();
    });
    return btn;
  }

  function createMenuSwitchItem(opts) {
    var btn = document.createElement("button");
    btn.className = "group-menu-item group-menu-toggle";
    btn.type = "button";
    btn.setAttribute("role", "menuitemcheckbox");
    btn.setAttribute("aria-checked", opts.checked ? "true" : "false");
    btn.setAttribute("aria-busy", opts.busy ? "true" : "false");
    if (opts.title) {
      btn.title = opts.title;
    }
    if (opts.dataAttr) {
      btn.setAttribute(opts.dataAttr, "1");
    }

    var textSpan = document.createElement("span");
    textSpan.className = "group-menu-text";
    textSpan.textContent = opts.label;
    btn.appendChild(textSpan);

    var sw = document.createElement("span");
    sw.className = "switch-btn group-menu-switch" + (opts.checked ? " is-on" : "");
    sw.setAttribute("aria-hidden", "true");
    var knob = document.createElement("span");
    knob.className = "switch-knob";
    sw.appendChild(knob);
    btn.appendChild(sw);

    btn.addEventListener("click", function (ev) {
      ev.stopPropagation();
      opts.onClick();
    });
    return btn;
  }

  var autoPopupSaving = {};

  function syncGroupAutoPopupControl(gid, on, busy) {
    if (!groupContextMenuEl || state.menuGroup !== gid) return;
    var btn = groupContextMenuEl.querySelector("[data-group-auto-popup]");
    if (!btn) return;
    btn.setAttribute("aria-checked", on ? "true" : "false");
    btn.setAttribute("aria-busy", busy ? "true" : "false");
    var sw = btn.querySelector(".switch-btn");
    if (sw) sw.classList.toggle("is-on", Boolean(on));
  }

  function applyGroupAutoPopupValue(groupObj, gid, value) {
    if (groupObj) groupObj.auto_popup = value;
    var live = findGroupByKey(gid);
    if (live) live.auto_popup = value;
  }

  function toggleGroupAutoPopup(groupObj) {
    if (!groupObj || !groupObj.group) return;
    var gid = groupObj.group;
    if (autoPopupSaving[gid]) return;
    var current = findGroupByKey(gid) || groupObj;
    var prev = current.auto_popup === true;
    var next = !prev;
    autoPopupSaving[gid] = { pending: next };
    applyGroupAutoPopupValue(groupObj, gid, next);
    syncGroupAutoPopupControl(gid, next, true);
    Promise.resolve().then(function () {
      return window.DotBridgeData.setAutoPopup(gid, next);
    }).catch(function (err) {
      return { ok: false, error: (err && err.message) ? String(err.message) : "" };
    }).then(function (res) {
      delete autoPopupSaving[gid];
      if (!res || res.ok === false) {
        applyGroupAutoPopupValue(groupObj, gid, prev);
        syncGroupAutoPopupControl(gid, prev, false);
        showToast((res && typeof res.error === "string" && res.error.trim()) || T("shell.auto_popup_failed"));
        return;
      }
      var finalOn = typeof res.auto_popup === "boolean" ? res.auto_popup : next;
      applyGroupAutoPopupValue(groupObj, gid, finalOn);
      syncGroupAutoPopupControl(gid, finalOn, false);
      state.lastRenderSig = "";
      refresh();
    });
  }

  function selectGroupReminderMode(groupObj, mode) {
    var gid = groupObj.group;
    var label = groupObj.label || gid;
    closeGroupMenu();
    window.DotBridgeData.setReminderMode(mode, gid).then(function (res) {
      if (res && res.ok === false) {
        showToast(res.error || T("shell.group_remind_failed"));
        return;
      }
      if (mode === "follow" || (res && res.follow)) {
        showToast(T("shell.group_remind_follow_toast", { group: label }));
      } else {
        var finalMode = (res && res.reminder_mode) || mode;
        showToast(T("shell.group_remind_toast", { group: label, mode: remindLabel(finalMode) }));
      }
      state.lastRenderSig = "";
      refresh();
    });
  }

  // Why the menu cannot mute the group (bridgeadmin.can_mute's reason), said in the item's tooltip.
  var MUTE_REASON_KEYS = {
    readonly: "shell.mute_reason_readonly",
    not_member: "shell.mute_reason_not_member",
    not_joined: "shell.mute_reason_not_joined",
    departed: "shell.mute_reason_departed"
  };

  function openGroupMenu(groupObj, x, y, rowEl, opts) {
    if (!groupContextMenuEl || !groupObj || !drawerEl) return;
    closeGroupMenu();
    closeContextMenu();
    state.workdirAsk += 1;
    state.menuGroup = groupObj.group;
    groupMenuAnchor = { x: x, y: y, opts: opts };
    if (rowEl) {
      rowEl.classList.add("is-menu-open");
    }

    clearChildren(groupContextMenuEl);

    groupContextMenuEl.appendChild(createMenuItem({
      label: T("shell.menu_rename"),
      onClick: function () {
        startInlineRename(groupObj);
      }
    }));

    groupContextMenuEl.appendChild(createMenuItem({
      label: T("shell.menu_group_info"),
      onClick: function () {
        closeGroupMenu();
        openGroupInfoSheet(groupObj, false);
      }
    }));

    groupContextMenuEl.appendChild(createMenuItem({
      label: T("shell.menu_workdir"),
      iconId: "icon-folder-tpl",
      onClick: function () {
        openWorkdirCard(groupObj, false);
      }
    }));

    // Another group in this group's repository (.bridge/groups/): the add sheet, at the new group's form.
    var subgroupRepo = groupRepository(groupObj);
    var subgroupBlocked = Boolean(groupObj.readonly) || !subgroupRepo;
    groupContextMenuEl.appendChild(createMenuItem({
      label: T("shell.menu_new_subgroup"),
      disabled: subgroupBlocked,
      title: groupObj.readonly
        ? (DotBridgeI18n.wire("readonly_reason", groupObj.readonly_reason) || T("shell.menu_readonly_hint"))
        : (subgroupRepo ? "" : T("shell.menu_new_subgroup_no_repo")),
      onClick: function () {
        closeGroupMenu();
        openSubgroupSheet(subgroupRepo);
      }
    }));

    addMenuDivider(groupContextMenuEl);

    var autoPopupPending = autoPopupSaving[groupObj.group];
    var autoPopupOn = autoPopupPending ? autoPopupPending.pending : (groupObj.auto_popup === true);
    groupContextMenuEl.appendChild(createMenuSwitchItem({
      label: T("shell.menu_auto_popup"),
      title: T("shell.menu_auto_popup_tip"),
      checked: autoPopupOn,
      busy: Boolean(autoPopupPending),
      dataAttr: "data-group-auto-popup",
      onClick: function () {
        toggleGroupAutoPopup(groupObj);
      }
    }));

    addMenuDivider(groupContextMenuEl);

    // Muted, the reminder modes stay (the menu keeps its height) but none can be chosen: nothing reminds of the
    // group's letters while it is muted.
    var isMuted = groupObj.muted === true;
    var remindTitle = document.createElement("div");
    remindTitle.className = "group-menu-section";
    remindTitle.textContent = T(isMuted ? "shell.remind_mode_muted" : "shell.remind_mode");
    groupContextMenuEl.appendChild(remindTitle);

    var isFollow = groupObj.reminder_follow !== false;
    var activeGroupMode = groupObj.reminder_mode || state.reminderMode;
    var globalModeLabel = remindLabel(REMIND_LABELS[state.reminderMode] ? state.reminderMode : SETTING_DEFAULTS.reminder_mode);

    groupContextMenuEl.appendChild(createMenuItem({
      label: T("shell.menu_follow_global"),
      sub: T("shell.menu_follow_global_sub", { mode: globalModeLabel }),
      iconId: "icon-remind-follow-tpl",
      role: "menuitemradio",
      checked: isFollow,
      disabled: isMuted,
      onClick: function () {
        selectGroupReminderMode(groupObj, "follow");
      }
    }));

    var modeEntries = [
      { id: "focus", label: remindLabel("focus"), iconId: "icon-remind-focus-tpl" },
      { id: "normal", label: remindLabel("normal"), iconId: "icon-remind-normal-tpl" },
      { id: "dnd", label: remindLabel("dnd"), iconId: "icon-remind-dnd-tpl" }
    ];
    modeEntries.forEach(function (entry) {
      groupContextMenuEl.appendChild(createMenuItem({
        label: entry.label,
        iconId: entry.iconId,
        role: "menuitemradio",
        checked: !isFollow && activeGroupMode === entry.id,
        disabled: isMuted,
        onClick: function () {
          selectGroupReminderMode(groupObj, entry.id);
        }
      }));
    });

    addMenuDivider(groupContextMenuEl);

    var isReadonly = Boolean(groupObj.readonly);
    var roHint = DotBridgeI18n.wire("readonly_reason", groupObj.readonly_reason) || T("shell.menu_readonly_hint");
    var upgStatus = state.upgradeStatusByGroup[groupObj.group];

    if (upgStatus && upgStatus.ok !== false && upgStatus.available) {
      var upgCan = Boolean(upgStatus.can_upgrade);
      var upgReason = upgradeReasonText(upgStatus.reason, upgStatus.reason_code)
        || (upgStatus.supported === false ? U("reason_unsupported_fallback") : roHint);
      groupContextMenuEl.appendChild(createMenuItem({
        label: U("menu_upgrade"),
        sub: upgStatus.target_version ? ("v" + upgStatus.target_version) : "",
        iconId: "icon-upgrade-tpl",
        disabled: false,
        title: upgCan
          ? U("badge_tooltip", { group: groupObj.label || groupObj.group, version: upgStatus.target_version || "" })
          : upgReason,
        onClick: function () {
          closeGroupMenu();
          openUpgradeModal(groupObj.group, false);
        }
      }));
    }

    groupContextMenuEl.appendChild(createMenuItem({
      label: T("shell.menu_invite"),
      disabled: isReadonly,
      title: isReadonly ? roHint : T("shell.menu_invite_tip"),
      onClick: function () {
        closeGroupMenu();
        openInviteSheet(groupObj, false);
      }
    }));

    // Mute or unmute (a push of the user's own row): the backend says whether it can, and why not (can_mute).
    var canMute = groupObj.can_mute === true;
    var muteWhyNot = MUTE_REASON_KEYS[groupObj.mute_reason];
    groupContextMenuEl.appendChild(createMenuItem({
      label: T(isMuted ? "shell.menu_unmute" : "shell.menu_mute"),
      disabled: !canMute,
      title: canMute ? "" : (muteWhyNot ? T(muteWhyNot) : ""),
      onClick: function () {
        closeGroupMenu();
        openMuteCard(groupObj, false);
      }
    }));

    // Only where there is a Claude Code to take letters in; on already, it stays to be turned off.
    if (groupObj.auto_handoff === true || !(state.data && state.data.auto_handoff_offered === false)) {
      groupContextMenuEl.appendChild(createMenuItem({
        label: T("shell.menu_auto"),
        sub: groupObj.auto_handoff === true ? T("shell.menu_auto_on") : "",
        onClick: function () {
          openAutoDialog(groupObj);
        }
      }));
    }

    addMenuDivider(groupContextMenuEl);

    groupContextMenuEl.appendChild(createMenuItem({
      label: T("shell.menu_leave"),
      danger: true,
      onClick: function () {
        closeGroupMenu();
        openLeaveGroupCard(groupObj, false);
      }
    }));

    groupContextMenuEl.classList.remove("is-flip-up");
    groupContextMenuEl.style.setProperty("--menu-x", "");
    groupContextMenuEl.style.setProperty("--menu-y", "");
    groupContextMenuEl.classList.remove("is-hidden-el");

    var drawerRect = drawerEl.getBoundingClientRect();
    var cardW = drawerEl.clientWidth || drawerRect.width;
    var cardH = drawerEl.clientHeight || drawerRect.height;
    var menuRect = groupContextMenuEl.getBoundingClientRect();
    var menuW = groupContextMenuEl.offsetWidth || menuRect.width;
    var menuH = groupContextMenuEl.offsetHeight || menuRect.height;
    var pad = window.DotBridgeData.themePx("--menu-pad");

    var left;
    var top;
    var flipUp = false;

    if (opts && opts.anchorRect) {
      var anchorLeft = opts.anchorRect.left - drawerRect.left;
      var anchorRight = opts.anchorRect.right - drawerRect.left;
      var anchorTop = opts.anchorRect.top - drawerRect.top;
      var anchorBottom = opts.anchorRect.bottom - drawerRect.top;

      left = anchorRight - menuW;
      if (left < pad) {
        left = anchorLeft;
      }

      var gap = window.DotBridgeData.themePx("--menu-anchor-gap");
      var downTop = anchorBottom + gap;
      if (downTop + menuH > cardH - pad) {
        top = anchorTop - menuH - gap;
        flipUp = true;
      } else {
        top = downTop;
      }
    } else {
      var localX = x - drawerRect.left;
      var localY = y - drawerRect.top;

      if (localX + menuW > cardW - pad) {
        left = localX - menuW;
      } else {
        left = localX;
      }

      if (localY + menuH > cardH - pad) {
        top = localY - menuH;
        flipUp = true;
      } else {
        top = localY;
      }
    }

    var maxLeft = Math.max(pad, cardW - menuW - pad);
    var maxTop = Math.max(pad, cardH - menuH - pad);
    left = Math.max(pad, Math.min(left, maxLeft));
    top = Math.max(pad, Math.min(top, maxTop));

    groupContextMenuEl.classList.toggle("is-flip-up", flipUp);
    groupContextMenuEl.style.setProperty("--menu-x", Math.round(left) + "px");
    groupContextMenuEl.style.setProperty("--menu-y", Math.round(top) + "px");
  }

  // A language switch while the group menu is open, after the lists were drawn again: the menu is drawn in the
  // new language. Opened from a row's "⋯" button, it goes under that button where it is now (a banner above may
  // have grown or shrunk); opened with the right button, it stays where it was.
  function reopenGroupMenu() {
    var groupObj = state.menuGroup ? findGroupByKey(state.menuGroup) : null;
    if (!groupObj || !groupMenuAnchor) return;
    var rowEl = groupListEl.querySelector(".group-row.is-menu-open");
    var moreEl = rowEl ? rowEl.querySelector(".group-more-btn") : null;
    if (groupMenuAnchor.opts && groupMenuAnchor.opts.anchorRect && moreEl) {
      var rect = moreEl.getBoundingClientRect();
      openGroupMenu(groupObj, rect.right, rect.bottom + 4, rowEl, { anchorRect: rect });
    } else {
      openGroupMenu(groupObj, groupMenuAnchor.x, groupMenuAnchor.y, rowEl, groupMenuAnchor.opts);
    }
  }

  // Draws the words of a group row that come with the group's own values (name, error, counts, upgrade), and keeps
  // on the row how to draw them again: the list is not drawn again while a group is being renamed, so a language
  // switch then redraws these in place (words with a catalog key alone follow through apply()), with the group's
  // values from the latest snapshot.
  function drawGroupRowWords(row, g, draw) {
    draw(g);
    (row.dotBridgeRedraws = row.dotBridgeRedraws || []).push(function () { draw(findGroupByKey(g.group) || g); });
  }

  function redrawGroupRowWords() {
    Array.prototype.forEach.call(groupListEl.children, function (row) {
      (row.dotBridgeRedraws || []).forEach(function (draw) { draw(); });
    });
  }

  // Nothing could be read yet, which is not the same as having nothing.
  function createListFailedEl(withRetry) {
    var box = document.createElement("div");
    box.className = "nav-failed";
    var text = document.createElement("span");
    setKeyText(text, "shell.list_failed");
    box.appendChild(text);
    if (withRetry) {
      var retry = document.createElement("button");
      retry.className = "btn-soft";
      retry.type = "button";
      setKeyText(retry, "common.retry");
      retry.addEventListener("click", function () { refresh(); });
      box.appendChild(retry);
    }
    return box;
  }

  // The group list comes in the backend's one order (clientapi.group_order), each group in a band: active, muted, then
  // quiet, which goes into a fold at the end ("quiet for a while (n)"), shut unless opened (saved as
  // group_list_quiet_open). The order does not change under the user: while the pointer is on the list, a menu is
  // open, a group is being renamed or the keyboard is in the list, the rows stay where they were drawn and only their
  // words change; the new order comes when that ends (settleGroupOrder). So it is while the pointer or the keyboard
  // is in the list of groups found below (foundGroups), whose rows would move with this one's height. Joining or
  // leaving a group shows at once, but for one joined from there: it comes once that is left.
  var GROUP_BANDS = ["active", "muted", "quiet"];
  var groupOrderShown = null;   // [{key, band}] as last drawn
  var pointerInGroups = false;
  var quietChoice = null;       // the fold opened or shut on this page (saved); null: as the snapshot says
  var quietPeek = false;        // opened because the keyboard reached it, not saved

  function keyboardIn(boxEl) {
    var el = document.activeElement;
    if (typeof document.hasFocus !== "function" || !document.hasFocus() || !boxEl.contains(el)) return false;
    try {
      return el.matches(":focus-visible");
    } catch (_err) {
      return false;  // an older WebView does not know the selector
    }
  }

  function groupOrderHeld() {
    return pointerInGroups || Boolean(state.renamingGroup) || currentHolds().indexOf("menu") !== -1 ||
      keyboardIn(groupListEl) || foundGroups.held();
  }

  function settleGroupOrder() {
    if (state.data && !state.renamingGroup && !groupOrderHeld()) renderGroups(state.data.groups);
  }

  // Which ends of the group list have rows cut off (the style sheet fades those).
  function markGroupListEnds() {
    var top = groupListEl.scrollTop > 0;
    var bottom = groupListEl.scrollTop + groupListEl.clientHeight < groupListEl.scrollHeight - 1;
    groupListEl.classList.toggle("is-cut-top", top);
    groupListEl.classList.toggle("is-cut-bottom", bottom);
  }

  function quietShownOpen() {
    var saved = quietChoice !== null ? quietChoice : Boolean(state.data && state.data.group_list_quiet_open === true);
    return saved || quietPeek;
  }

  // The rows in order with their bands: the new order, or while it is held, the one drawn before with any group not
  // drawn then put after the group before it in the new order.
  function orderGroupRows(groups) {
    var fresh = groups.filter(Boolean).map(function (g) {
      return { g: g, band: GROUP_BANDS.indexOf(g.band) !== -1 ? g.band : "active" };
    });
    if (!groupOrderShown || !groupOrderHeld()) return fresh;
    var byKey = {};
    fresh.forEach(function (r) { byKey[r.g.group] = r; });
    var out = [];
    groupOrderShown.forEach(function (s) {
      var r = byKey[s.key];
      if (!r) return;
      out.push({ g: r.g, band: s.band });
      delete byKey[s.key];
    });
    fresh.forEach(function (r, i) {
      if (!byKey[r.g.group]) return;
      var at = 0;
      for (var j = i - 1; j >= 0 && !at; j -= 1) {
        for (var k = 0; k < out.length; k += 1) {
          if (out[k].g.group === fresh[j].g.group) { at = k + 1; break; }
        }
      }
      out.splice(at, 0, r);
      delete byKey[r.g.group];
    });
    return out;
  }

  function setQuietOpen(open) {
    quietChoice = open;
    quietPeek = false;
    renderGroups((state.data && state.data.groups) || []);
    window.DotBridgeData.setPreferences({ group_list_quiet_open: open }).then(function (res) {
      if (res && res.ok === false) showToast(res.error || T("shell.group_quiet_save_failed"));
    }, function () {
      showToast(T("shell.group_quiet_save_failed"));
    });
  }

  // The fold opened with a click, with its groups past the end of the list in view (it is reached at the end of a
  // long list): the list, not the sidebar, moves up as far as they need, but no further than to have the fold half
  // a row below the top, clear of the faded end. With the keyboard the focus goes on into them by itself.
  function revealQuietRows(fold) {
    var box = groupListEl.getBoundingClientRect();
    var row = fold.getBoundingClientRect();
    var toEnd = groupListEl.scrollHeight - groupListEl.clientHeight - groupListEl.scrollTop;
    var by = Math.min(toEnd, row.top - box.top - row.height / 2);
    if (by > 0) groupListEl.scrollTop += by;
  }

  function buildQuietRow() {
    // Built as a group row's button is, so that it is as high as one.
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "nav-item group-nav-btn group-quiet-btn";
    var col = document.createElement("span");
    col.className = "group-label-col";
    var label = document.createElement("span");
    label.className = "nav-item-label";
    col.appendChild(label);
    btn.appendChild(col);
    var chev = document.createElement("span");
    chev.className = "group-quiet-chevron";
    chev.setAttribute("aria-hidden", "true");
    chev.textContent = "›";
    btn.appendChild(chev);
    btn.addEventListener("click", function () {
      closeGroupMenu();
      var opening = !quietShownOpen();
      setQuietOpen(opening);
      if (opening) revealQuietRows(btn);
    });
    // Reached with the keyboard while shut: it opens, so that Tab goes on into the groups it holds.
    btn.addEventListener("focus", function () {
      if (quietShownOpen()) return;
      try {
        if (!btn.matches(":focus-visible")) return;
      } catch (_err) {
        return;
      }
      quietPeek = true;
      renderGroups((state.data && state.data.groups) || []);
    });
    return btn;
  }

  function renderGroups(groups) {
    if (state.data && state.data.load_failed) {
      groupOrderShown = null;
      clearChildren(groupListEl);
      groupListEl.appendChild(createListFailedEl(true));
      markGroupListEnds();
      return;
    }
    if (groupOrderShown && foundGroups.held()) {
      groups = (groups || []).filter(function (g) {
        return g && groupOrderShown.some(function (s) { return s.key === g.group; });
      });
    }
    if (!groups || !groups.length) {
      groupOrderShown = [];
      clearChildren(groupListEl);
      var empty = document.createElement("div");
      empty.className = "nav-empty";
      empty.textContent = T("shell.no_groups");
      groupListEl.appendChild(empty);
      markGroupListEnds();
      return;
    }

    var ordered = orderGroupRows(groups);
    groupOrderShown = ordered.map(function (r) { return { key: r.g.group, band: r.band }; });
    var quiet = ordered.filter(function (r) { return r.band === "quiet"; });
    var open = quietShownOpen();
    var rows = ordered.filter(function (r) { return r.band !== "quiet"; }).map(groupRow);
    if (quiet.length) {
      rows.push({
        key: "quiet",
        sig: "",   // kept as it is (with its focus): update() draws all of it
        build: buildQuietRow,
        update: function (btn) {
          btn.firstChild.firstChild.textContent = T("shell.group_quiet", { n: quiet.length });
          btn.setAttribute("aria-expanded", open ? "true" : "false");
          btn.classList.toggle("is-open", open);
          // The chat card's group is in it and it is shut: the fold is what is marked, it does not open by itself.
          btn.classList.toggle("is-active", !open && quiet.some(function (r) {
            return Boolean(state.activeNavKeys["group:" + r.g.group]);
          }));
        }
      });
      if (open) rows = rows.concat(quiet.map(groupRow));
    }
    var scrolled = groupListEl.scrollTop;
    drawRows(groupListEl, rows);
    groupListEl.scrollTop = scrolled;
    markGroupListEnds();

    function groupRow(r) {
      var g = r.g;
      if (state.renamingGroup === g.group) {
        return { key: "rename:" + g.group, sig: "", build: function () { return buildRow(g); } };
      }
      return {
        key: "group:" + g.group,
        sig: JSON.stringify([g, state.upgradeStatusByGroup[g.group] || null, DotBridgeI18n.lang()]),
        build: function () { return buildRow(g); },
        update: function (row) {
          row.classList.toggle("is-menu-open", state.menuGroup === g.group);
          row.dotBridgeNavBtn.classList.toggle("is-active", Boolean(state.activeNavKeys["group:" + g.group]));
        }
      };
    }

    function buildRow(g) {
      var gid = g.group;
      var labelText = g.label || gid;
      var shownText = g.shown_name || labelText;

      if (state.renamingGroup === gid) {
        var renameRow = document.createElement("div");
        renameRow.className = "group-rename-row";
        if (renameRowHeight) renameRow.style.setProperty("--rename-height", renameRowHeight + "px");
        var renameInput = document.createElement("input");
        renameInput.className = "group-rename-input";
        renameInput.type = "text";
        renameInput.maxLength = 40; // 与后端 groupadmin.set_group_label 的上限一致
        renameInput.value = labelText;
        renameInput.setAttribute("aria-label", T("shell.rename_aria"));
        renameInput.setAttribute("data-i18n-attr", "aria-label:shell.rename_aria");
        renameInput.addEventListener("keydown", function (ev) {
          ev.stopPropagation();
          if (ev.key === "Enter") {
            ev.preventDefault();
            commitInlineRename(g, renameInput.value, renameInput);
          } else if (ev.key === "Escape") {
            ev.preventDefault();
            cancelInlineRename();
          }
        });
        renameInput.addEventListener("blur", function () {
          if (state.renameBusy || state.renamingGroup !== gid) return;
          // 点到别处：改了就和按 Enter 一样保存（保存失败则退出并提示），清空了就恢复群名；没改才放弃（Esc 仍是放弃）。
          var typed = renameInput.value.trim();
          if (typed !== labelText && (typed || g.renamed)) {
            commitInlineRename(g, renameInput.value, renameInput, true);
          } else {
            cancelInlineRename();
          }
        });
        renameRow.appendChild(renameInput);
        requestAnimationFrame(function () {
          renameInput.focus();
          renameInput.select();
        });
        return renameRow;
      }

      var unreadCount = typeof g.unread === "number" ? g.unread : 0;
      var newCount = typeof g.new === "number" ? g.new : 0;

      var row = document.createElement("div");
      row.className = "group-row";

      var btn = document.createElement("button");
      btn.className = "nav-item group-nav-btn";
      btn.type = "button";
      row.dotBridgeNavBtn = btn;

      var labelCol = document.createElement("span");
      labelCol.className = "group-label-col";

      var labelEl = document.createElement("span");
      labelEl.className = "nav-item-label";
      labelEl.textContent = shownText;
      labelEl.title = (labelText !== gid ? labelText + " (" + gid + ")" : labelText) +
        (g.info && g.info.project ? " · " + g.info.project : "");   // the project of GROUP.md: shown only here
      // The name's line: the name, cut short with an ellipsis, then its tags. A tag that comes or goes leaves the
      // row's height, and so the rows below, where they are.
      var nameLine = document.createElement("span");
      nameLine.className = "group-name-line";
      nameLine.appendChild(labelEl);
      // The tags come from group_tags.js, which drawer.html loads first (the chat card's title has the same);
      // without it there are none.
      var nameTags = window.DotBridgeGroupTags ? window.DotBridgeGroupTags.build(g) : null;
      if (nameTags) nameLine.appendChild(nameTags);
      labelCol.appendChild(nameLine);

      if (g.awaiting_write) {
        var awaitingRow = document.createElement("span");
        awaitingRow.className = "group-sub-row";
        var awaitingTag = document.createElement("span");
        awaitingTag.className = "group-sub-tag pill-awaiting";
        setKeyText(awaitingTag, "shell.group_awaiting");
        if (g.readonly_reason) {
          drawGroupRowWords(row, g, function (cur) {
            awaitingTag.title = DotBridgeI18n.wire("readonly_reason", cur.readonly_reason || g.readonly_reason);
          });
        } else {
          setKeyAttr(awaitingTag, "title", "shell.group_awaiting_tip");
        }
        awaitingRow.appendChild(awaitingTag);
        labelCol.appendChild(awaitingRow);
      } else if (g.readonly) {
        var roRow = document.createElement("span");
        roRow.className = "group-sub-row";
        var roTag = document.createElement("span");
        roTag.className = "group-sub-tag pill-readonly";
        setKeyText(roTag, "shell.group_readonly");
        if (g.readonly_reason) {
          drawGroupRowWords(row, g, function (cur) {
            roTag.title = DotBridgeI18n.wire("readonly_reason", cur.readonly_reason || g.readonly_reason);
          });
        } else {
          setKeyAttr(roTag, "title", "shell.group_readonly_tip");
        }
        roRow.appendChild(roTag);
        labelCol.appendChild(roRow);
      }

      btn.appendChild(labelCol);

      var indicators = document.createElement("span");
      indicators.className = "group-indicators";

      if (g.error) {
        var errIcon = document.createElement("span");
        errIcon.className = "group-err-icon";
        errIcon.title = String(g.error);
        drawGroupRowWords(row, g, function (cur) {
          var error = String(cur.error || g.error);
          errIcon.title = error;
          errIcon.setAttribute("aria-label", T("shell.group_error_aria", { error: error }));
        });
        var warnSvg = cloneTemplateIcon("icon-warn-tpl");
        if (warnSvg) errIcon.appendChild(warnSvg);
        indicators.appendChild(errIcon);
      }

      if (unreadCount > 0 && g.muted === true) {
        // Muted: the tag says it, no count (its letters wait for nothing). The count keeps its place unseen, as the
        // row is as high with it: muting or unmuting moves no row below (design §5.6).
        var placeEl = document.createElement("span");
        placeEl.className = "pill-unread is-placeholder";
        placeEl.setAttribute("aria-hidden", "true");
        placeEl.textContent = String(unreadCount);
        indicators.appendChild(placeEl);
      } else if (unreadCount > 0) {
        var unreadEl = document.createElement("span");
        unreadEl.className = "pill-unread" + (newCount > 0 ? " is-new" : "");
        unreadEl.textContent = String(unreadCount);
        drawGroupRowWords(row, g, function () {
          unreadEl.title = newCount > 0
            ? TN("shell.group_unread_new_tip", unreadCount, { new: newCount })
            : TN("shell.group_unread_tip", unreadCount);
        });
        indicators.appendChild(unreadEl);
      } else if (g.not_scanned) {
        var notScannedEl = document.createElement("span");
        notScannedEl.className = "nav-item-meta";
        setKeyText(notScannedEl, "shell.group_not_scanned");
        indicators.appendChild(notScannedEl);
      }

      if (indicators.childNodes.length) {
        btn.appendChild(indicators);
      }

      btn.addEventListener("click", function () {
        closeGroupMenu();
        closeContextMenu();
        clearPendingSelection();
        applyOptimisticTarget({
          chatOpen: true,
          group: gid,
          filename: null,
          warning: null
        });
        closeAllCards();
        window.DotBridgeData.openChat(gid, null).then(function (res) {
          if (res && res.ok === false) {
            showToast(res.error || T("shell.open_chat_failed"));
            refresh();
            return;
          }
          if (!window.DotBridgeData.hasBackend()) {
            showToast(T("shell.open_chat_done", { name: labelText }));
          }
        });
      });

      var upgBadgeBtn = null;
      var upgSt = state.upgradeStatusByGroup[gid];
      if (upgSt && upgSt.ok !== false && upgSt.available) {
        upgBadgeBtn = document.createElement("button");
        upgBadgeBtn.type = "button";
        var upgCanAct = Boolean(upgSt.can_upgrade);
        upgBadgeBtn.className = "pill-upgrade" + (upgCanAct ? "" : " is-readonly");
        var upgSvg = cloneTemplateIcon("icon-upgrade-tpl");
        if (upgSvg) upgBadgeBtn.appendChild(upgSvg);
        var verStr = typeof upgSt.target_version === "string" ? upgSt.target_version.trim() : "";
        var upgTxt = document.createElement("span");
        upgBadgeBtn.appendChild(upgTxt);
        drawGroupRowWords(row, g, function () {
          upgTxt.textContent = upgSt.supported === false ? U("badge_unsupported") : (verStr || U("badge_upgrade_short"));
          var upgTip = upgCanAct
            ? (verStr ? U("badge_tooltip", { group: labelText, version: verStr }) : U("badge_tooltip_nover", { group: labelText }))
            : (upgradeReasonText(upgSt.reason, upgSt.reason_code)
              || (upgSt.supported === false
                ? U("reason_unsupported_fallback")
                : U("chip_no_push")));
          upgBadgeBtn.title = upgTip;
          upgBadgeBtn.setAttribute("aria-label", upgTip);
        });
        upgBadgeBtn.addEventListener("click", function (ev) {
          ev.stopPropagation();
          closeGroupMenu();
          openUpgradeModal(gid, false);
        });
      }

      var folderBtn = document.createElement("button");
      folderBtn.className = "group-folder-btn";
      folderBtn.type = "button";
      var folderSvg = cloneTemplateIcon("icon-folder-tpl");
      if (folderSvg) folderBtn.appendChild(folderSvg);
      folderBtn.title = DF("pf_title");
      folderBtn.setAttribute("aria-label", DF("pf_btn_aria", { label: labelText }));
      folderBtn.addEventListener("click", function (ev) {
        ev.stopPropagation();
        closeGroupMenu();
        openGroupProjectFolderModal(g);
      });

      var moreBtn = document.createElement("button");
      moreBtn.className = "group-more-btn";
      moreBtn.type = "button";
      moreBtn.textContent = "⋯";
      setKeyAttr(moreBtn, "title", "shell.group_more_tip");
      drawGroupRowWords(row, g, function () {
        moreBtn.setAttribute("aria-label", T("shell.group_more_aria", { name: labelText }));
      });
      moreBtn.addEventListener("click", function (ev) {
        ev.stopPropagation();
        if (state.menuGroup === gid && !groupContextMenuEl.classList.contains("is-hidden-el")) {
          closeGroupMenu();
          return;
        }
        var rect = moreBtn.getBoundingClientRect();
        openGroupMenu(g, rect.right, rect.bottom + 4, row, { anchorRect: rect });
      });

      row.addEventListener("contextmenu", function (ev) {
        ev.preventDefault();
        ev.stopPropagation();
        openGroupMenu(g, ev.clientX, ev.clientY, row);
      });

      row.appendChild(btn);
      if (upgBadgeBtn) {
        row.appendChild(upgBadgeBtn);
      }
      row.appendChild(folderBtn);
      row.appendChild(moreBtn);
      return row;
    }
  }

  function createPendingGroupHead(head) {
    var el = document.createElement("div");
    el.className = "nav-subhead";
    var label = document.createElement("span");
    label.className = "nav-subhead-label";
    label.textContent = head.label;
    label.title = head.label;
    var count = document.createElement("span");
    count.className = "nav-subhead-count";
    count.textContent = String(head.count);
    el.appendChild(label);
    el.appendChild(count);
    return el;
  }

  function renderPending(pending) {
    var groups = (state.data && Array.isArray(state.data.groups)) ? state.data.groups : [];
    var buckets = orderPendingByGroup(pending, groups, syncPendingLead(state.chatTarget));

    if (state.data && state.data.load_failed) {
      clearChildren(pendingListEl);
      pendingListEl.appendChild(createListFailedEl(false));
      return;
    }
    if (!buckets.length) {
      clearChildren(pendingListEl);
      var empty = document.createElement("div");
      empty.className = "nav-empty";
      empty.textContent = T("shell.no_pending");
      pendingListEl.appendChild(empty);
      return;
    }

    // 有不止一个群时每组前面写群名小标题；条目里就不再重复群名。
    var showHeads = groups.length > 1 || buckets.length > 1;
    var sorted = [];
    buckets.forEach(function (bucket) {
      if (showHeads) {
        var first = bucket.items[0];
        sorted.push({ kind: "group-head", group: bucket.group, count: bucket.items.length,
                      label: getGroupLabel(bucket.group) || first.label || bucket.group });
      }
      sorted = sorted.concat(bucket.items);
    });

    drawRows(pendingListEl, sorted.map(function (p) {
      if (p.kind === "group-head") {
        return { key: "head:" + p.group, sig: JSON.stringify(p),
                 build: function () { return createPendingGroupHead(p); } };
      }
      var isWarning = p.kind === "warning";
      var navKey = isWarning ? "warning:" + p.group + "/" + (p.sha || "") : "pending:" + p.group + "/" + p.filename;
      var group = findGroupByKey(p.group);
      return {
        key: navKey,
        // Opening a letter only takes its "New" badge away; the row stays.
        sig: JSON.stringify([Object.assign({}, p, { is_new: false }), group ? group.me : "", DotBridgeI18n.lang()]),
        build: function () { return buildItem(p); },
        update: function (el) {
          syncNavItem(el, {
            active: state.activeNavKeys[navKey],
            selected: p.queue_key && state.selectedPendingKeys.has(p.queue_key),
            badge: p.is_new ? T("shell.new_badge") : ""
          });
        }
      };
    }));

    function buildItem(p) {
      if (p.kind === "warning") {
        var sha = p.sha || "";
        var warnTitle = p.title || T("shell.warning_default_title");
        var warnGroup = findGroupByKey(p.group);
        var warnBy = window.DotBridgeData.formatCommitters(p.committers, warnGroup ? warnGroup.me : "");
        var warnItem = createNavItem({
          tag: T("shell.warning_tag"),
          tagClass: "pill-warn",
          label: warnTitle,
          sub: warnBy ? warnBy.brief : "",
          title: warnBy ? warnBy.title : "",
          onClick: function (ev) {
            if (ev && (ev.ctrlKey || ev.metaKey)) {
              ev.preventDefault();
              return;
            }
            // 打开会让这个群排到最上面、列表随即重排：双击的第二下会落到挪过来的另一项上，只认第一下。
            if (ev && ev.detail > 1) return;
            closeContextMenu();
            clearPendingSelection();
            applyOptimisticTarget({
              chatOpen: true,
              group: p.group,
              filename: null,
              warning: sha
            });
            closeAllCards();
            window.DotBridgeData.openChat(p.group, "warning:" + sha).then(function (res) {
              if (res && res.ok === false) {
                showToast(res.error || T("shell.open_warning_failed"));
                refresh();
                return;
              }
              if (!window.DotBridgeData.hasBackend()) {
                showToast(T("shell.open_warning_done", { title: warnTitle }));
              }
            });
          },
          onContextMenu: function (ev) {
            ev.preventDefault();
            ev.stopPropagation();
            closeContextMenu();
          }
        });
        return warnItem;
      }

      var queueKey = p.queue_key || "";
      var who = p.display_name || p.sender || "";
      var isDeparted = Boolean(p.departed);
      var title = p.title || p.filename || "";
      var labelParts = [];
      if (who) {
        if (isDeparted) {
          labelParts.push({ text: T("shell.sender_departed", { name: who }), className: "is-departed" });
        } else {
          labelParts.push({ text: who });
        }
        if (title) {
          labelParts.push({ text: " · " + title });
        }
      } else {
        labelParts.push({ text: title });
      }
      var item = createNavItem({
        labelParts: labelParts,
        queueKey: queueKey,
        tag: p.local_unread ? T("shell.local_unread_tag") : null,
        tagClass: "pill-read",
        onClick: function (ev) {
          if (ev && (ev.ctrlKey || ev.metaKey)) {
            ev.preventDefault();
            return;
          }
          // 打开会让这个群排到最上面、列表随即重排：双击的第二下会落到挪过来的另一项上，只认第一下。
          if (ev && ev.detail > 1) return;
          closeContextMenu();
          clearPendingSelection();
          applyOptimisticTarget({
            chatOpen: true,
            group: p.group,
            filename: p.filename,
            warning: null
          });
          closeAllCards();
          window.DotBridgeData.openChat(p.group, p.filename).then(function (res) {
            if (res && res.ok === false) {
              showToast(res.error || T("shell.open_letter_failed"));
              refresh();
              return;
            }
            if (!window.DotBridgeData.hasBackend()) {
              showToast(T("shell.open_letter_done", { title: title }));
            }
          });
        },
        onContextMenu: function (ev) {
          ev.preventDefault();
          ev.stopPropagation();
          if (state.batchBusy || pendingDrag.active || !queueKey) return;
          if (!state.selectedPendingKeys.has(queueKey)) {
            state.selectedPendingKeys.clear();
            state.selectedPendingKeys.add(queueKey);
            syncPendingSelectionDom();
          }
          openContextMenu(ev.clientX, ev.clientY);
        }
      });
      return item;
    }
  }

  function renderStarred(starred) {
    if (state.data && state.data.load_failed) {
      clearChildren(starredListEl);
      starredListEl.appendChild(createListFailedEl(false));
      return;
    }
    if (!starred || !starred.length) {
      clearChildren(starredListEl);
      var empty = document.createElement("div");
      empty.className = "nav-empty";
      empty.textContent = T("shell.no_starred");
      starredListEl.appendChild(empty);
      return;
    }

    // 有不止一个群时，标题后面用浅灰写“· 群名”。
    var manyGroups = Boolean(state.data && Array.isArray(state.data.groups) && state.data.groups.length > 1);
    drawRows(starredListEl, starred.map(function (s) {
      var navKey = "star:" + s.group + "/" + s.filename;
      return {
        key: navKey,
        sig: JSON.stringify([s, manyGroups, getGroupLabel(s.group), DotBridgeI18n.lang()]),
        build: function () { return buildTopic(s); },
        update: function (el) { syncNavItem(el, { active: state.activeNavKeys[navKey] }); }
      };
    }));

    function buildTopic(s) {
      var title = s.title || s.filename || T("shell.untitled_topic");
      var starGroupLabel = manyGroups ? (getGroupLabel(s.group) || s.label || s.group || "") : "";
      var item = createNavItem({
        label: title,
        labelParts: starGroupLabel
          ? [{ text: title }, { text: " · " + starGroupLabel, className: "nav-item-group" }]
          : null,
        title: starGroupLabel ? title + " · " + starGroupLabel : "",
        onClick: function () {
          closeContextMenu();
          clearPendingSelection();
          applyOptimisticTarget({
            chatOpen: true,
            group: s.group,
            filename: s.filename,
            warning: null
          });
          closeAllCards();
          window.DotBridgeData.openChat(s.group, s.filename).then(function (res) {
            if (res && res.ok === false) {
              showToast(res.error || T("shell.open_topic_failed"));
              refresh();
              return;
            }
            if (!window.DotBridgeData.hasBackend()) {
              showToast(T("shell.open_topic_done", { title: title }));
            }
          });
        }
      });
      return item;
    }
  }

  // A scan that was asked for (the button, the tray, opening Dot Bridge) is under way: the footer says so instead of the
  // last result, which comes back when it has ended. The line keeps the height it had, so that nothing below the
  // pointer moves when the words get shorter.
  function showScanning(scanning) {
    if (scanning && !statusTextEl.classList.contains("is-held")) {
      statusTextEl.style.setProperty("--status-held", statusTextEl.getBoundingClientRect().height + "px");
      statusTextEl.classList.add("is-held");
    } else if (!scanning) {
      statusTextEl.classList.remove("is-held");
      statusTextEl.style.setProperty("--status-held", "");
    }
    if (scanning) {
      statusTextEl.textContent = T("shell.scanning");
      ["is-warn", "is-red"].forEach(function (name) { statusDotEl.classList.remove(name); });
      statusDotEl.classList.add("is-checking");
    }
  }

  // The footer shows what a click has just started, ahead of the snapshots: scanClicks counts the clicks that started
  // a scan, footerAhead is the one it shows (0: none) until a snapshot asked for after it says how things are.
  var scanClicks = 0;
  var footerAhead = 0;

  function renderFooter(data) {
    var status = data.status || {};
    var level = status.level || "ok";
    var rawLine = status.line || T(data.load_failed ? "notices.sidebar_load_failed" : "shell.status_ok");
    var line = String(rawLine).trim().replace(/[\u3002.]+$/, "");
    statusTextEl.textContent = line;
    statusTextEl.title = line;
    statusDotEl.classList.toggle("is-warn", level === "amber");
    statusDotEl.classList.toggle("is-checking", level === "checking");
    statusDotEl.classList.toggle("is-red", level === "red");
    showScanning(status.scanning === true || footerAhead > 0);

    var extra = Array.isArray(status.extra) ? status.extra.filter(Boolean) : [];
    if (scanBtnEl) {
      var titleParts = [line];
      if (extra.length) {
        titleParts.push(extra.join("\n"));
      }
      titleParts.push(T("shell.scan_tip"));
      scanBtnEl.title = titleParts.join("\n");
    }
    renderHotkeyChrome();
  }

  function computeDrawerSignature(data, chatTarget) {
    if (!data) return "";
    var groups = (data.groups || []).map(function (g) {
      return {
        group: g.group || "",
        label: g.label || "",
        error: g.error || "",
        unread: typeof g.unread === "number" ? g.unread : 0,
        new: typeof g.new === "number" ? g.new : 0,
        pending: typeof g.pending === "number" ? g.pending : 0,
        not_scanned: Boolean(g.not_scanned),
        last_activity: g.last_activity || "",
        scope: g.scope || "",
        reminder_mode: g.reminder_mode || "",
        reminder_follow: g.reminder_follow !== false,
        auto_popup: g.auto_popup === true,
        readonly: Boolean(g.readonly),
        readonly_reason: g.readonly_reason || "",
        awaiting_write: Boolean(g.awaiting_write),
        exposure: g.exposure || "",
        muted: g.muted === true,
        can_mute: g.can_mute === true,
        mute_reason: g.mute_reason || "",
        auto_handoff: g.auto_handoff === true,
        band: g.band || "",
        shown_name: g.shown_name || "",
        renamed: Boolean(g.renamed),
        group_name: g.group_name || "",
        info: g.info ? [g.info.name || "", g.info.purpose || "", g.info.project || ""] : null
      };
    });
    var pending = (data.pending || []).map(function (p) {
      return {
        kind: p.kind || "",
        group: p.group || "",
        label: p.label || "",
        sha: p.sha || "",
        filename: p.filename || "",
        title: p.title || "",
        sender: p.sender || "",
        display_name: p.display_name || "",
        departed: Boolean(p.departed),
        queue_key: p.queue_key || "",
        blob: p.blob || "",
        is_new: Boolean(p.is_new),
        committers: p.committers || null
      };
    });
    var starred = (data.starred || []).map(function (s) {
      return {
        group: s.group || "",
        label: s.label || "",
        filename: s.filename || "",
        title: s.title || ""
      };
    });
    var upgradeSig = (data.groups || []).map(function (g) {
      var u = g && state.upgradeStatusByGroup[g.group];
      return {
        g: (g && g.group) || "",
        a: Boolean(u && u.ok !== false && u.available),
        c: Boolean(u && u.ok !== false && u.can_upgrade),
        v: (u && u.target_version) || "",
        r: (u && u.reason) || "",
        s: Boolean(u && u.supported === false)
      };
    });
    var st = data.status || {};
    var au = state.appUpdateStatus;
    return JSON.stringify({
      groups: groups,
      pending: pending,
      starred: starred,
      upgrade: upgradeSig,
      upgradeBannerCollapsed: Boolean(state.upgradeBannerCollapsed),
      appUpdate: {
        c: (au && au.current) || "",
        a: (au && au.available) || "",
        e: (au && au.error) || "",
        col: Boolean(state.appUpdateBannerCollapsed)
      },
      lang: getUiLang(),
      selectedPending: getSortedSelectedPendingKeys(),
      reminder_mode: state.reminderMode,
      hotkey: state.hotkey,
      hotkeyReady: state.hotkeyReady,
      status: {
        level: st.level || "ok",
        line: st.line || "",
        extra: Array.isArray(st.extra) ? st.extra : [],
        scanning: st.scanning === true
      },
      chatTarget: chatTarget || null,
      pendingLead: syncPendingLead(chatTarget)
    });
  }

  function renderAll() {
    if (!state.data) return;
    var savedScroll = drawerScrollEl ? drawerScrollEl.scrollTop : 0;
    prunePendingSelection(state.data, state.chatTarget);
    state.activeNavKeys = computeActiveNavKeys(state.data, state.chatTarget);
    renderAppUpdateBanner();
    renderUpgradeBanner();
    var renamingStillExists = Boolean(state.renamingGroup && findGroupByKey(state.renamingGroup));
    if (!renamingStillExists) {
      state.renamingGroup = null;
      renderGroups(state.data.groups);
    } else {
      // The list stays for the rename; the words of its rows follow this snapshot.
      redrawGroupRowWords();
    }
    renderPending(state.data.pending);
    renderStarred(state.data.starred);
    renderRemindMode();
    renderFooter(state.data);
    if (drawerScrollEl) {
      drawerScrollEl.scrollTop = savedScroll;
    }
  }

  // Windows (and elsewhere) has a tray and signs in, macOS has a menu bar and logs in: [other, macOS] keys.
  var TRAY_WORDS = {
    label: ["shell.settings_tray_label", "shell.settings_tray_label_mac"],
    hint: ["shell.settings_tray_hint", "shell.settings_tray_hint_mac"],
    failed: ["notices.tray_failed", "notices.tray_failed_mac"],
    close: ["shell.close_tray", "shell.close_tray_mac"],
    close_desc: ["shell.close_ask_desc", "shell.close_ask_desc_mac"],
    hotkey: ["shell.hotkey_needs_tray", "shell.hotkey_needs_tray_mac"]
  };

  function trayWord(name) {
    var mac = typeof navigator !== "undefined" && detectDefaultPlatform() === "Mac";
    return T(TRAY_WORDS[name][mac ? 1 : 0]);
  }

  function renderTrayWords() {
    if (settingTrayLabelEl) settingTrayLabelEl.textContent = trayWord("label");
    if (settingTrayHintEl) settingTrayHintEl.textContent = trayWord("hint");
    if (settingTrayBtnEl) settingTrayBtnEl.setAttribute("aria-label", trayWord("label"));
    if (hotkeyTrayNoteEl) hotkeyTrayNoteEl.textContent = trayWord("hotkey");
    if (closeAskDescEl) closeAskDescEl.textContent = trayWord("close_desc");
    if (closeAskTrayBtnEl) closeAskTrayBtnEl.textContent = trayWord("close");
    if (settingCloseEl && settingCloseEl.firstChild) renderCloseSelect(settingCloseEl.value);
  }

  // What closing the window does. Until the user has been asked it shows what the first button of the card does.
  function renderCloseSelect(action) {
    populateSelect(settingCloseEl, [
      { id: "tray", label: trayWord("close") },
      { id: "quit", label: T("shell.close_quit") }
    ], action === "quit" ? "quit" : "tray");
  }

  // What this script writes into the sidebar's frame without waiting for data: the top bar's buttons, the edge
  // hint, the reminder mode, the remarks card's title, and the footer until the first snapshot gives its line.
  // Drawn in the page's language now and on every switch.
  function renderShellChrome() {
    renderPin();
    renderWindowButtons();
    renderThemeButtonText();
    if (noticeBtnEl) noticeBtnEl.setAttribute("aria-label", T("shell.notices_aria"));
    renderNoticeBadge();
    renderHotkeyChrome();
    renderRemindMode();
    renderHandoffDefault();
    if (remarkTitleEl) remarkTitleEl.textContent = T("shell.remarks_title");
    renderTrayWords();
    if (!state.data) {
      statusTextEl.textContent = T(notConnected ? "shell.not_connected" : "shell.loading");
      statusDotEl.classList.toggle("is-red", notConnected);
      if (scanBtnEl) scanBtnEl.title = T("shell.scan_tip");
    }
  }
  var notConnected = false;
  renderShellChrome();
  window.DotBridgeData.onConnectFailed(function () {
    notConnected = true;
    renderShellChrome();
  });

  // A language switch, whoever made it: redraw in place what is on screen. Inputs keep what was typed (the
  // remarks, the shortcut field and a rename are not rebuilt; their labels follow through apply()).
  DotBridgeI18n.onChange(function () {
    renderShellChrome();
    if (hotkeyErrorKey) sayHotkeyError(hotkeyErrorKey);
    redrawGroupRowWords();
    renderAll();
    reopenGroupMenu();
    if (state.contextMenuOpen) {
      updateContextMenuLabels();
      positionContextMenu(state.contextMenuPos.x, state.contextMenuPos.y);
    }
  });

  function normalizeRemarksMap(source) {
    var out = {};
    Object.keys(source || {}).forEach(function (k) {
      if (!k) return;
      var val = String(source[k] || "").trim();
      if (val) {
        out[k] = val;
      }
    });
    return out;
  }

  function mergeGroupRemarks(baseRemarks, draftRemarks) {
    var merged = normalizeRemarksMap(baseRemarks);
    Object.keys(draftRemarks || {}).forEach(function (id) {
      if (!id) return;
      var val = String(draftRemarks[id] || "").trim();
      if (val) {
        merged[id] = val;
      } else {
        delete merged[id];
      }
    });
    return merged;
  }

  function remarksMapsEqual(a, b) {
    var keysA = Object.keys(a || {});
    var keysB = Object.keys(b || {});
    if (keysA.length !== keysB.length) return false;
    for (var i = 0; i < keysA.length; i += 1) {
      var k = keysA[i];
      if (!Object.prototype.hasOwnProperty.call(b, k) || a[k] !== b[k]) {
        return false;
      }
    }
    return true;
  }

  function syncRemarkGroupSelectDisabled() {
    if (!remarkGroupSelectEl) return;
    var opts = remarkGroupSelectEl.options;
    var count = opts ? opts.length : 0;
    var singleOrEmpty = count <= 1 || (count === 1 && !opts[0].value);
    remarkGroupSelectEl.disabled = state.remarksSaving || singleOrEmpty;
  }

  function syncRemarkGroupSelectTitle() {
    if (!remarkGroupSelectEl) return;
    var opt = remarkGroupSelectEl.options[remarkGroupSelectEl.selectedIndex];
    remarkGroupSelectEl.title = opt ? opt.textContent : "";
  }

  function buildRemarksGroupSelect(groups, selectedGroup) {
    if (!remarkGroupSelectEl) return;
    clearChildren(remarkGroupSelectEl);
    var list = Array.isArray(groups) ? groups.filter(function (g) { return g && g.group; }) : [];
    if (!list.length && selectedGroup) {
      list = [{ group: selectedGroup, label: selectedGroup }];
    }
    if (!list.length) {
      var emptyOpt = document.createElement("option");
      emptyOpt.value = "";
      setKeyText(emptyOpt, "shell.no_groups");
      emptyOpt.disabled = true;
      emptyOpt.selected = true;
      remarkGroupSelectEl.appendChild(emptyOpt);
      syncRemarkGroupSelectDisabled();
      remarkGroupSelectEl.title = "";
      return;
    }
    list.forEach(function (g) {
      var opt = document.createElement("option");
      opt.value = g.group;
      opt.textContent = g.label || g.group;
      remarkGroupSelectEl.appendChild(opt);
    });
    if (selectedGroup) {
      remarkGroupSelectEl.value = selectedGroup;
    }
    syncRemarkGroupSelectDisabled();
    syncRemarkGroupSelectTitle();
  }

  function captureCurrentRemarksDraft() {
    var group = state.remarksRenderedGroup;
    if (!group || !remarkRowsEl) return;
    var inputs = remarkRowsEl.querySelectorAll("[data-remark-id]");
    if (!inputs.length) return;
    var base = state.remarksBase[group] || {};
    var existing = state.remarksDrafts[group];
    var draft = existing ? Object.assign({}, existing) : {};
    var hasEntry = Object.keys(draft).length > 0;
    inputs.forEach(function (inp) {
      var id = inp.getAttribute("data-remark-id");
      if (!id) return;
      var val = inp.value;
      var baseVal = base[id] || "";
      if (val !== baseVal || Object.prototype.hasOwnProperty.call(draft, id)) {
        draft[id] = val;
        hasEntry = true;
      }
    });
    if (hasEntry) {
      state.remarksDrafts[group] = draft;
    }
  }

  // The nicknames could not be read: the reason and a way to try again, and nothing to save over them.
  function showRemarksFailure(group, message) {
    clearChildren(remarkRowsEl);
    var box = document.createElement("div");
    box.className = "sheet-error remark-failure";
    box.setAttribute("role", "alert");
    if (message) box.textContent = message; else setKeyText(box, "shell.remarks_load_failed");
    var retry = document.createElement("button");
    retry.className = "btn-soft remark-retry-btn";
    retry.type = "button";
    setKeyText(retry, "common.retry");
    retry.addEventListener("click", function () { loadRemarksGroup(group); });
    remarkRowsEl.appendChild(box);
    remarkRowsEl.appendChild(retry);
  }

  function loadRemarksGroup(group) {
    if (!group) return Promise.resolve();
    var request = ++state.remarksRequest;
    state.remarksGroup = group;
    state.remarksRenderedGroup = null;
    if (remarkGroupSelectEl) {
      remarkGroupSelectEl.value = group;
      syncRemarkGroupSelectTitle();
    }
    var rowsShown = remarkRowsEl.querySelectorAll("[data-remark-id]");
    if (rowsShown.length) {
      // Another group's names take the place of these in one step: no short card in between.
      remarkRowsEl.classList.add("is-waiting");
      rowsShown.forEach(function (input) { input.disabled = true; });
    } else {
      clearChildren(remarkRowsEl);
      var loading = document.createElement("div");
      loading.className = "nav-empty";
      setKeyText(loading, "shell.loading");
      remarkRowsEl.appendChild(loading);
    }
    saveRemarkBtnEl.disabled = true;

    return Promise.all([
      window.DotBridgeData.getSettings(group),
      Promise.resolve(window.DotBridgeData.clientLetters(group)).catch(function () { return null; })
    ]).then(function (results) {
      if (request !== state.remarksRequest) return;
      var settings = results[0];
      var res = results[1];
      remarkRowsEl.classList.remove("is-waiting");
      if (settings && settings.ok === false) {
        showRemarksFailure(group, settings.error);
        return;
      }

      var rawRemarks = (settings && settings.remarks && typeof settings.remarks === "object")
        ? settings.remarks
        : {};
      var normalizedBase = normalizeRemarksMap(rawRemarks);
      state.remarks = normalizedBase;
      state.remarksBase[group] = normalizedBase;

      var groupObj = findGroupByKey(group);
      var currentMe = (groupObj && groupObj.me) || "";
      var draft = state.remarksDrafts[group] || null;

      clearChildren(remarkRowsEl);

      var keys = [];
      var seen = {};
      function addMember(memberId) {
        if (!memberId || memberId === currentMe || seen[memberId]) return;
        seen[memberId] = true;
        keys.push(memberId);
      }

      if (res && res.ok !== false && Array.isArray(res.members)) {
        res.members.forEach(function (m) {
          if (typeof m === "string") {
            addMember(m);
          } else if (m && m.id && !m.departed) {
            addMember(m.id);
          }
        });
      }
      if (!keys.length && group && state.data && Array.isArray(state.data.pending)) {
        state.data.pending.forEach(function (p) {
          if (p && p.group === group && p.sender && !p.departed) {
            addMember(p.sender);
          }
        });
      }

      if (!keys.length) {
        var empty = document.createElement("div");
        empty.className = "nav-empty";
        setKeyText(empty, "shell.remarks_no_members");
        remarkRowsEl.appendChild(empty);
      } else {
        keys.forEach(function (memberId) {
          var row = document.createElement("div");
          row.className = "remark-row";

          var nameSpan = document.createElement("span");
          nameSpan.className = "remark-name";
          nameSpan.textContent = memberId;
          nameSpan.title = memberId;

          var input = document.createElement("input");
          input.className = "remark-input";
          input.type = "text";
          input.maxLength = 32;
          input.setAttribute("data-remark-id", memberId);
          var hasDraft = Boolean(draft && Object.prototype.hasOwnProperty.call(draft, memberId));
          input.value = hasDraft ? draft[memberId] : (normalizedBase[memberId] || "");
          input.placeholder = T("shell.remarks_placeholder");
          input.setAttribute("data-i18n-attr", "placeholder:shell.remarks_placeholder");
          input.addEventListener("input", function () {
            if (!state.remarksDrafts[group]) {
              state.remarksDrafts[group] = {};
            }
            state.remarksDrafts[group][memberId] = input.value;
          });

          row.appendChild(nameSpan);
          row.appendChild(input);
          remarkRowsEl.appendChild(row);
        });
      }
      state.remarksRenderedGroup = group;
      saveRemarkBtnEl.disabled = state.remarksSaving;
    }, function (err) {
      if (request !== state.remarksRequest) return;
      remarkRowsEl.classList.remove("is-waiting");
      showRemarksFailure(group, (err && err.message) || "");
    });
  }

  function openRemarksModal(instant) {
    closeAllCards();
    var request = ++state.remarksRequest;
    if (remarkTitleEl) {
      remarkTitleEl.textContent = T("shell.remarks_title");
    }
    remarkRowsEl.classList.remove("is-waiting");
    clearChildren(remarkRowsEl);
    var loading = document.createElement("div");
    loading.className = "nav-empty";
    setKeyText(loading, "shell.loading");
    remarkRowsEl.appendChild(loading);

    var initialGroups = (state.data && Array.isArray(state.data.groups)) ? state.data.groups : [];
    var initialGroup = (state.chatTarget && state.chatTarget.group) || (initialGroups[0] && initialGroups[0].group) || "";
    buildRemarksGroupSelect(initialGroups, initialGroup);
    showFloatingCard(remarkCardEl, Boolean(instant));

    window.DotBridgeData.chatTarget().then(function (target) {
      if (request !== state.remarksRequest) return;
      var groups = (state.data && Array.isArray(state.data.groups)) ? state.data.groups : [];
      var targetGroup = (target && target.group) || "";
      var hasTargetInGroups = Boolean(targetGroup && groups.some(function (g) {
        return g && g.group === targetGroup;
      }));
      var defaultGroup = hasTargetInGroups
        ? targetGroup
        : ((groups[0] && groups[0].group) || targetGroup || "");
      buildRemarksGroupSelect(groups, defaultGroup);
      if (!defaultGroup) {
        clearChildren(remarkRowsEl);
        var empty = document.createElement("div");
        empty.className = "nav-empty";
        setKeyText(empty, "shell.remarks_no_members");
        remarkRowsEl.appendChild(empty);
        return;
      }
      return loadRemarksGroup(defaultGroup);
    });
  }

  function setRemarksSavingUi(saving) {
    state.remarksSaving = Boolean(saving);
    if (saveRemarkBtnEl) {
      saveRemarkBtnEl.disabled = state.remarksSaving;
    }
    syncRemarkGroupSelectDisabled();
  }

  function saveRemarks() {
    if (state.remarksSaving) return;
    if (!state.remarksGroup && !Object.keys(state.remarksDrafts || {}).length) return;
    captureCurrentRemarksDraft();

    var editedEntries = [];
    Object.keys(state.remarksDrafts || {}).forEach(function (group) {
      if (!group) return;
      var base = state.remarksBase[group] || {};
      var merged = mergeGroupRemarks(base, state.remarksDrafts[group]);
      if (!remarksMapsEqual(normalizeRemarksMap(base), merged)) {
        editedEntries.push({ group: group, merged: merged });
      }
    });

    if (!editedEntries.length) {
      closeAllCards();
      refresh();
      return;
    }

    var request = state.remarksRequest;
    setRemarksSavingUi(true);

    var chain = Promise.resolve({ ok: true });
    editedEntries.forEach(function (entry) {
      chain = chain.then(function (prev) {
        if (!prev || prev.ok === false || request !== state.remarksRequest) {
          return prev;
        }
        return window.DotBridgeData.saveRemarks(entry.merged, entry.group).then(function (res) {
          if (request !== state.remarksRequest) {
            return { ok: false, aborted: true };
          }
          if (res && res.ok === false) {
            return { ok: false, error: res.error || T("shell.remarks_save_failed") };
          }
          var saved = (res && res.remarks && typeof res.remarks === "object")
            ? res.remarks
            : entry.merged;
          state.remarksBase[entry.group] = normalizeRemarksMap(saved);
          delete state.remarksDrafts[entry.group];
          if (state.remarksGroup === entry.group) {
            state.remarks = state.remarksBase[entry.group];
          }
          return { ok: true };
        }, function (err) {
          var msg = (err && err.message) || T("shell.remarks_save_failed");
          return { ok: false, error: msg };
        });
      });
    });

    chain.then(function (result) {
      if (request !== state.remarksRequest) return;
      setRemarksSavingUi(false);
      if (!result || result.ok === false) {
        if (!result || !result.aborted) {
          showToast((result && result.error) || T("shell.remarks_save_failed"));
        }
        return;
      }
      closeAllCards();
      refresh();
    });
  }

  // The field shows the keys pressed, so only what is wrong with them is said. The catalog key of that error is
  // kept for a language switch; null while it shows text from elsewhere (an error the backend wrote) or nothing.
  var hotkeyErrorKey = null;

  function setHotkeyError(message) {
    hotkeyErrorKey = null;
    setBoxMessage(hotkeyFeedbackEl, message);
  }

  function sayHotkeyError(key) {
    setHotkeyError(T(key));
    hotkeyErrorKey = key;
  }

  function extractMainKey(ev) {
    if (ev.code) {
      if (/^Key[A-Z]$/.test(ev.code)) return ev.code.slice(3);
      if (/^Digit[0-9]$/.test(ev.code)) return ev.code.slice(5);
    }
    if (typeof ev.key === "string" && /^[A-Za-z0-9]$/.test(ev.key)) {
      return ev.key.toUpperCase();
    }
    return "";
  }

  function openHotkeyModal(instant) {
    closeAllCards();
    hotkeyInputEl.value = typeof state.hotkey === "string" ? state.hotkey : SETTING_DEFAULTS.hotkey;
    setHotkeyError("");
    showFloatingCard(hotkeyCardEl, Boolean(instant));
    focusWithoutScroll(hotkeyInputEl);
  }

  function saveHotkey() {
    var raw = hotkeyInputEl.value.trim();
    var parsed = window.DotBridgeData.parseHotkey(raw);
    if (!parsed.ok) {
      if (typeof parsed.error_key === "string" && DotBridgeI18n.has(parsed.error_key)) {
        sayHotkeyError(parsed.error_key);
      } else {
        setHotkeyError(parsed.error);
      }
      return;
    }
    window.DotBridgeData.setHotkey(parsed.canonical).then(function (res) {
      if (res && res.ok === false) {
        if (res.error) setHotkeyError(res.error); else sayHotkeyError("shell.hotkey_save_failed");
        return;
      }
      var finalKey = res && typeof res.hotkey === "string" ? res.hotkey : parsed.canonical;
      state.hotkey = finalKey;
      renderHotkeyChrome();
      closeAllCards();
    });
  }

  function populateSelect(selectEl, options, currentVal) {
    clearChildren(selectEl);
    (options || []).forEach(function (opt) {
      var optionEl = document.createElement("option");
      optionEl.value = opt.id;
      optionEl.textContent = opt.available === false ? T("shell.option_unavailable", { label: opt.label }) : opt.label;
      if (opt.available === false) {
        optionEl.disabled = true;
      }
      selectEl.appendChild(optionEl);
    });
    if (currentVal !== undefined && currentVal !== null) {
      selectEl.value = currentVal;
    }
  }



  function PR(key, vars) {
    return DotBridgeI18n.message("rules", key, vars);
  }

  function copyDrawerText(str) {
    var text = String(str || "");
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      return navigator.clipboard.writeText(text).then(function () { return true; }, function () {
        return fallbackCopyDrawerText(text);
      });
    }
    return Promise.resolve(fallbackCopyDrawerText(text));
  }

  function fallbackCopyDrawerText(text) {
    try {
      var ta = document.createElement("textarea");
      ta.value = text;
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

  function renderProjectInstructionsSection() {
    if (!settingProjRulesBtnEl) return;
    var prefs = state.preferences || {};
    var enabled = prefs.project_instructions === true;
    var globalOn = prefs.global_instructions === true;
    var statusText = typeof prefs.project_instructions_status === "string"
      ? prefs.project_instructions_status.trim()
      : "";
    var files = Array.isArray(prefs.project_instructions_files)
      ? prefs.project_instructions_files.filter(function (p) { return typeof p === "string" && p.trim(); })
      : [];

    if (settingProjRulesLabelEl) {
      settingProjRulesLabelEl.textContent = PR("label");
    }
    if (settingProjRulesDescEl) {
      settingProjRulesDescEl.textContent = PR("desc");
    }
    settingProjRulesBtnEl.classList.toggle("is-on", enabled);
    settingProjRulesBtnEl.setAttribute("aria-checked", enabled ? "true" : "false");
    settingProjRulesBtnEl.setAttribute("aria-label", PR("label"));
    settingProjRulesBtnEl.disabled = Boolean(state.projRulesSaving);
    if (settingGlobalRulesBtnEl) {
      if (settingGlobalRulesLabelEl) settingGlobalRulesLabelEl.textContent = PR("global_label");
      if (settingGlobalRulesDescEl) settingGlobalRulesDescEl.textContent = PR("desc_global");
      settingGlobalRulesBtnEl.classList.toggle("is-on", globalOn);
      settingGlobalRulesBtnEl.setAttribute("aria-checked", globalOn ? "true" : "false");
      settingGlobalRulesBtnEl.setAttribute("aria-label", PR("global_label"));
      settingGlobalRulesBtnEl.disabled = Boolean(state.projRulesSaving);
    }

    if (settingProjRulesStatusEl) {
      settingProjRulesStatusEl.textContent = statusText;
      settingProjRulesStatusEl.classList.toggle("is-hidden-el", !statusText || !(enabled || globalOn));
    }

    if (settingProjRulesFilesWrapEl && settingProjRulesFilesEl) {
      clearChildren(settingProjRulesFilesEl);
      if (files.length > 0) {
        if (settingProjRulesFilesTitleEl) {
          settingProjRulesFilesTitleEl.textContent = PR("files_title", { count: files.length });
        }
        if (settingProjRulesCopyBtnEl) {
          settingProjRulesCopyBtnEl.textContent = PR("copy_all");
          settingProjRulesCopyBtnEl.disabled = false;
        }
        files.forEach(function (filePath) {
          var li = document.createElement("li");
          li.className = "setting-proj-rules-file-item";
          li.textContent = filePath;
          li.title = filePath;
          settingProjRulesFilesEl.appendChild(li);
        });
        var open = Boolean(state.projRulesOpen);
        settingProjRulesFilesEl.classList.toggle("is-hidden-el", !open);
        if (settingProjRulesCopyBtnEl) settingProjRulesCopyBtnEl.classList.toggle("is-hidden-el", !open);
        if (settingProjRulesFilesTitleEl) settingProjRulesFilesTitleEl.setAttribute("aria-expanded", open ? "true" : "false");
        settingProjRulesFilesWrapEl.classList.remove("is-hidden-el");
        if (settingProjRulesEmptyEl) settingProjRulesEmptyEl.classList.add("is-hidden-el");
      } else {
        settingProjRulesFilesWrapEl.classList.add("is-hidden-el");
        if (settingProjRulesEmptyEl) {
          settingProjRulesEmptyEl.textContent = PR("files_empty");
          settingProjRulesEmptyEl.classList.add("is-hidden-el");
        }
      }
    }
  }

  function fetchProjectInstructionsPreferences() {
    if (!window.DotBridgeData || typeof window.DotBridgeData.preferences !== "function") {
      return Promise.resolve(null);
    }
    var seq = ++state.projRulesSeq;
    var turn = autoPauseTurn;
    return Promise.resolve(window.DotBridgeData.preferences()).then(function (prefs) {
      if (seq !== state.projRulesSeq) return prefs;
      if (prefs && prefs.ok !== false) {
        // Asked for before the pause was pressed, or before that was saved: its switch stays as it is on the page.
        if (autoPauseSaving || turn !== autoPauseTurn) prefs.auto_handoff_paused = state.preferences.auto_handoff_paused;
        var wordsBefore = wordsPrefs();
        state.preferences = prefs;
        renderProjectInstructionsSection();
        renderAutoPause();
        syncWords(wordsBefore);
      }
      return prefs;
    }).catch(function () {
      return null;
    });
  }

  function getActiveBackendLabel() {
    var settings = state.settings || {};
    var option = (settings.options || []).find(function (item) { return item.id === settings.backend; });
    return option ? option.label : DF("ai_unset");
  }

  var settingsPage = "home";
  var settingsTitles = {
    home: "shell.settings_title", signin: "shell.settings_signin",
    api: "folders.ai_add_api", general: "shell.settings_general", about: "shell.settings_about"
  };
  var settingsHeading = document.getElementById("settings-heading");
  var settingsBack = document.getElementById("settings-back");

  function showSettingsPage(page) {
    var previous = settingsPage;
    if (previous === "api") {
      apiKey.value = "";
      apiDraft = null;
      previous = "signin";
    }
    settingsPage = page;
    Object.keys(settingsTitles).forEach(function (id) {
      document.getElementById("settings-" + id).classList.toggle("is-hidden-el", id !== page);
    });
    settingsBack.classList.toggle("is-hidden-el", page === "home");
    setKeyText(settingsHeading, settingsTitles[page]);
    settingsCardEl.scrollTop = 0;
    ghConfirm.classList.add("is-hidden-el");
    renderSettingsGh();
    if (page !== "home") settingsHeading.focus();
    else if (previous !== "home" && settingsCardEl.classList.contains("is-open")) {
      document.getElementById("settings-open-" + previous).focus();
    }
  }

  function renderSettingsSummaries() {
    if (!ghRequest) return;  // No settings card has been opened yet.
    var settings = state.settings;
    var language = settings && (settings.languages || []).find(function (o) { return o.id === settings.language; });
    var account = ghStatus && ghStatus.login || ghStatusLabel();
    var signin = document.getElementById("settings-summary-signin");
    signin.textContent = T("shell.settings_accounts", { account: account, ai: getActiveBackendLabel() });
    signin.title = signin.textContent;
    document.getElementById("settings-summary-general").textContent = language ? language.label : "";
    var st = state.appUpdateStatus;
    var version = settingUpdateVersionEl.textContent;
    document.getElementById("settings-summary-about").textContent =
      st && st.ok !== false && typeof st.available === "string" && st.available.trim()
        ? T("shell.settings_update_available", { version: version }) : version;
  }

  function openSettingsSetup(step) {
    window.DotBridgeData.openSetupWizard(step).then(function (res) {
      if (res && res.ok === false) {
        showToast(res.error || DF("ai_op_fail"), 3000);
        return;
      }
      closeAllCards();
      if (res && res.message) showToast(res.message);
    }).catch(function () {
      showToast(DF("ai_op_fail"), 3000);
    });
  }

  function settingsGoBack() {
    showSettingsPage(settingsPage === "api" ? "signin" : "home");
  }

  function openAddAi() {
    if (apiData) openApiEditor(null);
    else showToast(DF("ai_op_fail"));
  }

  var ghStatus = null;
  var ghRequest = 0;
  var ghAction = "";
  var ghLogin = document.getElementById("setting-gh-login");
  var ghLogout = document.getElementById("setting-gh-logout");
  var ghCancel = document.getElementById("setting-gh-cancel");
  var ghConfirm = document.getElementById("setting-gh-confirm");
  var ghKeep = document.getElementById("setting-gh-keep");

  function ghStatusLabel() {
    if (!ghStatus) return T("shell.gh_checking");
    var labels = {
      signed_in: "shell.gh_signed_in", signed_out: "shell.gh_signed_out", invalid: "shell.gh_invalid",
      missing: "shell.gh_missing", insecure: "shell.gh_insecure", offline: "shell.gh_offline"
    };
    return T(labels[ghStatus.state] || "shell.gh_failed");
  }

  function renderSettingsGh() {
    var status = ghStatus || {};
    var login = status.login ? status.login + " · " : "";
    var signingIn = ghAction === "login";
    document.getElementById("setting-gh-status").textContent = signingIn ? T("shell.gh_wait") : login + ghStatusLabel();
    var note = document.getElementById("setting-gh-note");
    note.textContent = status.detail || (status.can_logout === false ? T("shell.gh_shared") : "");
    note.classList.toggle("is-hidden-el", !note.textContent || signingIn);
    setKeyText(ghLogin, status.state === "missing" || status.state === "insecure" ? "shell.settings_open_setup" : "shell.gh_relogin");
    ghLogin.disabled = !ghStatus || Boolean(ghAction);
    ghLogin.classList.toggle("is-hidden-el", signingIn);
    ghLogout.classList.toggle("is-hidden-el", !status.can_logout || status.state === "signed_out" || signingIn);
    ghLogout.disabled = Boolean(ghAction);
    ghCancel.classList.toggle("is-hidden-el", !signingIn);
    renderSettingsSummaries();
  }

  function fetchSettingsGh() {
    if (ghAction) return;
    var seq = ++ghRequest;
    ghStatus = null;
    renderSettingsGh();
    window.DotBridgeData.settingsGhStatus().catch(function () { return null; }).then(function (res) {
      if (seq !== ghRequest) return;
      ghStatus = res && res.ok !== false ? res : { state: "failed" };
      renderSettingsGh();
    });
  }

  function showGhDevice(res) {
    var code = res && res.phase === "device" && res.code;
    document.getElementById("setting-gh-code").textContent = code || "";
    document.getElementById("setting-gh-url").textContent = code && res.url || "";
    document.getElementById("setting-gh-device").classList.toggle("is-hidden-el", !code);
  }

  function finishGhAction(res) {
    ghAction = "";
    showGhDevice(null);
    if (!res || (res.ok === false && res.phase !== "cancelled")) {
      showToast(res && res.error || T("shell.gh_failed"));
    }
    fetchSettingsGh();
    fetchSetupHealth();
  }

  // Use the wizard's device job. Only its device phase may display the one-time code.
  function pollSettingsLogin(job) {
    window.DotBridgeData.setupGhPoll(job).then(function (res) {
      if (!res || res.done || res.ok === false) {
        finishGhAction(res);
        return;
      }
      showGhDevice(ghCancel.disabled ? null : res);
      setTimeout(function () { pollSettingsLogin(job); }, 750);
    }).catch(function () { finishGhAction(null); });
  }

  ghLogin.addEventListener("click", function () {
    if (ghAction || !ghStatus) return;
    if (ghStatus.state === "missing" || ghStatus.state === "insecure") {
      openSettingsSetup(ghStatus.state === "missing" ? "tools" : "github");
      return;
    }
    ghConfirm.classList.add("is-hidden-el");
    ghAction = "login";
    ghCancel.disabled = true;
    renderSettingsGh();
    window.DotBridgeData.setupGhLogin(true, true).then(function (res) {
      if (!res || !res.job || res.ok === false) {
        finishGhAction(res);
        return;
      }
      ghCancel.disabled = false;
      pollSettingsLogin(res.job);
    }).catch(function () { finishGhAction(null); });
  });
  ghCancel.addEventListener("click", function () {
    ghCancel.disabled = true;
    showGhDevice(null);
    window.DotBridgeData.setupGhCancel().catch(function () { return null; }).then(function (res) {
      if (!res || res.ok === false) {
        ghCancel.disabled = false;
        showToast(T("shell.gh_failed"));
      }
    });
  });
  ghLogout.addEventListener("click", function () {
    ghConfirm.classList.remove("is-hidden-el");
    ghKeep.focus();
  });
  ghKeep.addEventListener("click", function () {
    ghConfirm.classList.add("is-hidden-el");
    ghLogout.focus();
  });
  document.getElementById("setting-gh-signout").addEventListener("click", function () {
    if (ghAction || !ghStatus || !ghStatus.can_logout || ghConfirm.classList.contains("is-hidden-el")) return;
    ghConfirm.classList.add("is-hidden-el");
    ghAction = "logout";
    renderSettingsGh();
    window.DotBridgeData.settingsGhLogout(true).then(finishGhAction, function () { finishGhAction(null); });
  });

  function renderSettingsHealth() {
    if (!settingHealthListEl) return;
    var items = Array.isArray(state.setupHealth) ? state.setupHealth.filter(function (x) { return x && x.message; }) : [];
    clearChildren(settingHealthListEl);
    if (!items.length) {
      settingHealthListEl.classList.add("is-hidden-el");
      return;
    }
    settingHealthListEl.classList.remove("is-hidden-el");
    settingHealthListEl.setAttribute("aria-label", DF("health_region_aria"));
    items.forEach(function (item) {
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "setting-health-row";
      var signin = item.step === "github" || item.step === "ai" || item.code === "gh_missing";
      btn.title = signin ? T("shell.settings_signin") : DF("health_fix_aria");
      btn.setAttribute("aria-label", item.message + " " + btn.title);

      var iconWrap = document.createElement("span");
      iconWrap.className = "setting-health-icon";
      var warnSvg = cloneTemplateIcon("icon-warn-tpl");
      if (warnSvg) iconWrap.appendChild(warnSvg);
      btn.appendChild(iconWrap);

      var msgEl = document.createElement("span");
      msgEl.className = "setting-health-msg";
      msgEl.textContent = item.message;
      btn.appendChild(msgEl);

      var chev = document.createElement("span");
      chev.className = "setting-chevron";
      chev.setAttribute("aria-hidden", "true");
      chev.textContent = "›";
      btn.appendChild(chev);

      btn.addEventListener("click", function () {
        if (!signin) {
          openSettingsSetup(item.step || null);
          return;
        }
        state.aiSectionOpen = item.step === "ai";
        renderSettingsAiSection();
        showSettingsPage("signin");
      });

      settingHealthListEl.appendChild(btn);
    });
  }

  function fetchSetupHealth() {
    if (!window.DotBridgeData || typeof window.DotBridgeData.setupHealth !== "function") {
      return Promise.resolve([]);
    }
    var seq = ++state.setupHealthSeq;
    return Promise.resolve(window.DotBridgeData.setupHealth()).then(function (list) {
      if (seq !== state.setupHealthSeq) return list;
      state.setupHealth = Array.isArray(list) ? list : [];
      renderSettingsHealth();
      return state.setupHealth;
    }).catch(function () {
      return [];
    });
  }

  var apiData = null;
  var apiLoading = false;
  var apiListRequest = 0;
  var apiDraft = null;
  var apiDeleting = false;

  function fetchApiList() {
    var seq = ++apiListRequest;
    apiLoading = true;
    if (!apiData) renderAiList();
    return window.DotBridgeData.apiList().catch(function () { return null; }).then(function (res) {
      if (seq !== apiListRequest) return;
      apiLoading = false;
      apiData = res && res.ok ? res : null;
      renderSettingsAiSection();
    });
  }

  function refreshAiSettings() {
    fetchApiList();
    fetchSetupHealth();
    window.DotBridgeData.getSettings().then(renderSettingsModal).catch(function () {
      showToast(T("shell.settings_load_failed"));
    });
  }

  function aiButton(parent, label, click, danger) {
    var button = document.createElement("button");
    button.className = danger ? "btn-danger" : "btn-soft";
    button.type = "button";
    button.textContent = label;
    button.addEventListener("click", click);
    parent.appendChild(button);
    return button;
  }

  function aiListRow(list, name, detail) {
    var row = document.createElement("div");
    row.className = "setting-api-row";
    var copy = document.createElement("div");
    copy.className = "setting-field";
    var title = document.createElement("span");
    title.className = "setting-label";
    title.textContent = name;
    var sub = document.createElement("span");
    sub.className = "setting-sub";
    sub.textContent = detail;
    copy.append(title, sub);
    row.appendChild(copy);
    list.appendChild(row);
    return row;
  }

  function confirmApiDelete(row, entry) {
    clearChildren(row);
    var note = document.createElement("div");
    note.className = "setting-label";
    note.textContent = entry.label + " · " + DF("ai_delete_title");
    row.appendChild(note);
    aiButton(row, DF("cancel"), renderAiList).focus();
    aiButton(row, DF("ai_delete_confirm"), function () {
      if (apiDeleting) return;
      apiDeleting = true;
      renderSettingsAiSection();
      window.DotBridgeData.apiDelete(entry.id).catch(function () { return null; }).then(function (res) {
        apiDeleting = false;
        if (!res || !res.ok) {
          renderSettingsAiSection();
          showToast((res && res.error) || DF("ai_op_fail"));
          return;
        }
        refreshAiSettings();
      });
    }, true);
  }

  function renderAiList() {
    var list = document.getElementById("setting-ai-list");
    clearChildren(list);
    apiAdd.disabled = !apiData || apiDeleting;
    if (!apiData) {
      var status = aiListRow(list, T(apiLoading ? "shell.loading" : "shell.settings_load_failed"), "");
      if (!apiLoading) aiButton(status, T("common.retry"), fetchApiList);
      return;
    }
    var selected = chosenBackend(state.settings);
    apiData.api.forEach(function (entry) {
      var name = entry.id === selected ? entry.label + " · " + DF("ai_current") : entry.label;
      var row = aiListRow(list, name, entry.model + " · " + DF(entry.configured ? "ai_key_saved" : "ai_unavailable"));
      aiButton(row, DF("ai_edit"), function () { openApiEditor(entry); }).disabled = apiDeleting;
      aiButton(row, DF("ai_delete_btn"), function () { confirmApiDelete(row, entry); }, true).disabled = apiDeleting;
    });
    apiData.tools.forEach(function (tool) {
      if (!tool.installed) return;
      var name = DF(tool.kind === "app" ? "ai_tool_app" : "ai_tool_cli", { name: tool.label });
      if (tool.kind === "cli" && tool.id === selected) name += " · " + DF("ai_current");
      var detail = DF("ai_installed");
      if (typeof tool.logged_in === "boolean") {
        detail += " · " + DF(tool.logged_in ? "ai_signed_in" : "ai_signed_out");
      }
      var row = aiListRow(list, name, detail);
      if (tool.logged_in === false) {
        aiButton(row, DF("ai_sign_in"), function () { openSettingsSetup("ai"); });
      }
    });
  }

  function renderSettingsAiSection() {
    if (!settingAiBoxEl) return;
    var open = Boolean(state.aiSectionOpen);
    if (settingAiToggleTitleEl) settingAiToggleTitleEl.textContent = DF("ai_section_title");
    if (settingAiToggleCurrentEl) settingAiToggleCurrentEl.textContent = getActiveBackendLabel();
    if (settingAiToggleEl) settingAiToggleEl.setAttribute("aria-expanded", open ? "true" : "false");
    if (settingAiBodyEl) settingAiBodyEl.classList.toggle("is-hidden-el", !open);
    if (settingBackendLabelEl) settingBackendLabelEl.textContent = DF("ai_backend_label");

    // Keep analysis_options in order, with a single entry for each backend.
    var mergedOpts = [];
    var seenIds = {};
    var baseOpts = (state.settings && Array.isArray(state.settings.options)) ? state.settings.options : [];
    baseOpts.forEach(function (opt) {
      if (opt && opt.id && !seenIds[opt.id]) {
        seenIds[opt.id] = true;
        mergedOpts.push(opt);
      }
    });
    var selected = chosenBackend(state.settings);
    if (settingBackendEl) {
      // Editing a different API protocol does not select it until the key has been saved.
      populateSelect(settingBackendEl, mergedOpts.concat({ id: ADD_AI, label: DF("ai_add") }), selected);
      if (!selected) {
        var unsetOpt = document.createElement("option");
        unsetOpt.value = "";
        unsetOpt.disabled = true;
        setKeyText(unsetOpt, "shell.backend_unset");
        settingBackendEl.insertBefore(unsetOpt, settingBackendEl.firstChild);
        settingBackendEl.value = "";
      }
      settingBackendEl.disabled = apiDeleting;
    }
    // The backend in use cannot be used now: why, in the words the setup pages show for it (its detail).
    var inUse = baseOpts.find(function (opt) { return opt && opt.id === selected; });
    var why = inUse && inUse.available === false && typeof inUse.detail === "string" ? inUse.detail : "";
    if (settingBackendWhyEl) {
      settingBackendWhyEl.textContent = why;
      settingBackendWhyEl.classList.toggle("is-hidden-el", !why);
    }

    document.getElementById("setting-ai-fix").classList.toggle("is-hidden-el", !why || selected.startsWith("api-"));
    renderAiList();
  }

  function apiFeedback(text, kind) {
    apiMessage.textContent = text;
    apiMessage.className = "setting-api-feedback" + (text ? "" : " is-hidden-el") + (kind ? " is-" + kind : "");
    if (text && kind === "error") apiMessage.scrollIntoView({ block: "nearest" });
  }

  function currentProvider() {
    return apiDraft.catalog.find(function (provider) { return provider.id === apiProvider.value; });
  }

  function openApiEditor(entry) {
    if (!apiData || apiDeleting) return;
    apiDraft = {
      entry: entry, catalog: apiData.catalog, models: entry ? entry.models.slice() : [],
      model: entry ? entry.model : "", available: []
    };
    var provider = apiDraft.catalog.find(function (item) { return entry && item.id === entry.provider; });
    populateSelect(apiProvider, apiDraft.catalog, (provider || apiDraft.catalog[0]).id);
    var formats = Object.keys(API_PATHS).map(function (format) {
      return { id: format, label: apiDraft.catalog.find(function (item) { return item.id === format; }).label };
    });
    populateSelect(apiProtocol, formats, entry ? entry.format : formats[0].id);
    document.getElementById("setting-api-advanced").open = false;
    apiName.value = entry ? entry.label : "";
    apiModel.value = "";
    settingsTitles.api = entry ? "folders.ai_edit_api" : "folders.ai_add_api";
    showSettingsPage("api");
    setApiTab(Boolean(entry && !provider), entry);
    renderApiModels();
    setApiBusy(false);
  }

  function setApiTab(custom, entry) {
    apiDraft.custom = custom;
    apiCustomTab.setAttribute("aria-pressed", String(custom));
    apiProviderTab.setAttribute("aria-pressed", String(!custom));
    document.getElementById("setting-api-provider-field").classList.toggle("is-hidden-el", custom);
    var customField = document.getElementById("setting-api-custom-field");
    customField.classList.toggle("is-hidden-el", !custom);
    // Move the same address field between custom and advanced so only one can ever supply the destination.
    var holder = custom ? customField : document.getElementById("setting-api-override");
    holder.appendChild(document.getElementById("setting-api-url-field"));
    apiReset.classList.toggle("is-hidden-el", custom);
    if (!custom) apiProtocol.value = currentProvider().format;
    apiUrl.value = entry ? entry.base_url : (custom ? "" : currentProvider().base_url);
    apiName.placeholder = custom ? "" : currentProvider().label;
    apiModel.placeholder = custom ? "" : (currentProvider().models || [])[0] || "";
    changeApiDestination();
  }

  function apiBase() {
    return window.DotBridgeData.apiBaseUrl(apiProtocol.value, apiUrl.value.trim());
  }

  function changeApiDestination() {
    apiKey.value = "";
    apiDraft.available = [];
    renderAvailableModels();
    apiFeedback("");
    updateApiHints();
  }

  function updateApiHints() {
    var url = apiBase();
    var entry = apiDraft.entry;
    apiKey.placeholder = DF(entry && entry.configured && entry.base_url === url ? "ai_key_placeholder_saved" : "ai_key_placeholder_new");
    document.getElementById("setting-api-key-hint").textContent = DF(state.settings && state.settings.portable ? "ai_key_hint_local" : "ai_key_hint");
    document.getElementById("setting-api-destination").textContent = url ? DF("ai_destination", { url: url }) : "";
    document.getElementById("setting-api-url-hint").textContent = DF("ai_url_hint", { path: API_PATHS[apiProtocol.value] });
  }

  function modelChoice(list, name, radio, checked, change) {
    var label = document.createElement("label");
    label.className = "setting-api-choice setting-api-mono";
    var input = document.createElement("input");
    input.type = radio ? "radio" : "checkbox";
    if (radio) input.name = "analysis-model";
    input.checked = checked;
    input.addEventListener("change", function () { change(input.checked); });
    label.append(input, name);
    list.appendChild(label);
  }

  function selectModel(name, add) {
    if (add) {
      apiDraft.models.push(name);
      if (!apiDraft.model) apiDraft.model = name;
    } else {
      apiDraft.models = apiDraft.models.filter(function (item) { return item !== name; });
      if (apiDraft.model === name) apiDraft.model = apiDraft.models[0] || "";
    }
    apiFeedback("");
    renderApiModels();
  }

  function renderAvailableModels() {
    var list = document.getElementById("setting-api-available");
    clearChildren(list);
    list.classList.toggle("is-hidden-el", !apiDraft.available.length);
    apiDraft.available.forEach(function (name) {
      modelChoice(list, name, false, apiDraft.models.includes(name), function (add) { selectModel(name, add); });
    });
  }

  function renderApiModels() {
    var list = document.getElementById("setting-api-models");
    clearChildren(list);
    apiDraft.models.forEach(function (name) {
      var row = document.createElement("div");
      row.className = "setting-api-row";
      modelChoice(row, name, true, apiDraft.model === name, function () { apiDraft.model = name; });
      aiButton(row, DF("ai_remove"), function () {
        selectModel(name, false);
        renderAvailableModels();
      });
      list.appendChild(row);
    });
  }

  function validApiModel(name) {
    return /^[a-zA-Z0-9][a-zA-Z0-9._:/+-]{0,199}$/.test(name) &&
      (apiProtocol.value !== "gemini" || !/[:/]/.test(name));
  }

  function addApiModel() {
    var name = apiModel.value.trim();
    if (!validApiModel(name)) return apiFeedback(DF("ai_err_model"), "error");
    if (apiDraft.models.includes(name)) return apiFeedback(DF("ai_err_duplicate"), "error");
    if (apiKey.value.trim() && name.includes(apiKey.value.trim())) return apiFeedback(DF("ai_err_no_secret"), "error");
    selectModel(name, true);
    renderAvailableModels();
    apiModel.value = "";
    apiModel.focus();
  }

  function setApiBusy(busy) {
    apiDraft.busy = busy;
    document.getElementById("settings-api").querySelectorAll("button,input,select").forEach(function (field) {
      field.disabled = busy;
    });
  }

  function runApiAction(action, fields, key) {
    var draft = apiDraft;
    setApiBusy(true);
    apiFeedback(DF(action === "save" ? "ai_saving" : (action === "fetch" ? "ai_fetching" : "ai_testing")));
    var data = window.DotBridgeData;
    var request = action === "save" ? data.apiSave : (action === "fetch" ? data.apiFetchModels : data.apiTest);
    request(fields, key || null).catch(function () { return null; }).then(function (res) {
      if (res && res.ok && action === "save") {
        if (draft === apiDraft) {
          state.aiSectionOpen = true;
          showSettingsPage("signin");
        }
        refreshAiSettings();
        return;
      }
      // The user can leave the form while a network call is in flight.
      if (draft !== apiDraft) return;
      setApiBusy(false);
      if (!res || !res.ok) return apiFeedback((res && res.error) || DF("ai_op_fail"), "error");
      if (action === "fetch") {
        draft.available = res.models;
        renderAvailableModels();
        apiFeedback(draft.available.length ? "" : DF("ai_no_models"), "error");
      } else {
        apiFeedback(DF("ai_test_ok"), "ok");
      }
    });
  }

  function confirmDrawerApiAction(action) {
    var draft = apiDraft;
    if (!draft || draft.busy) return;
    var key = apiKey.value.trim();
    var url = apiBase();
    var fields = {
      label: apiName.value.trim(), provider: draft.custom ? "custom" : apiProvider.value,
      format: apiProtocol.value, base_url: url, models: draft.models.slice(), model: draft.model
    };
    if (draft.entry) fields.id = draft.entry.id;
    if (!url) return apiFeedback(DF("ai_err_https"), "error");
    if (!key && (!draft.entry || !draft.entry.configured || url !== draft.entry.base_url)) {
      return apiFeedback(DF("ai_err_need_key"), "error");
    }
    if (key && [url, fields.label].concat(fields.models).some(function (field) { return field.includes(key); })) {
      return apiFeedback(DF("ai_err_no_secret"), "error");
    }
    if (action === "fetch") return runApiAction(action, fields, key);
    if (!fields.models.includes(fields.model)) return apiFeedback(DF("ai_err_analysis"), "error");
    if (!fields.models.every(validApiModel)) return apiFeedback(DF("ai_err_model"), "error");
    var save = action === "save";
    openDrawerDialog({
      title: DF("ai_dest_title"),
      confirmLabel: DF(save ? "ai_save_btn" : "ai_test_btn"),
      build: function (body) {
        var hostEl = document.createElement("div");
        hostEl.className = "setting-api-dest-host";
        hostEl.textContent = new URL(url).host;
        body.appendChild(hostEl);
        var detailEl = document.createElement("div");
        detailEl.className = "setting-api-dest-detail";
        detailEl.textContent = draft.catalog.find(function (item) { return item.id === fields.format; }).label + " · " + fields.model + "\n" + url;
        body.appendChild(detailEl);
        if (save && key && draft.entry && draft.entry.configured) {
          var warnEl = document.createElement("div");
          warnEl.className = "device-dialog-hint";
          warnEl.textContent = DF("ai_replace_note");
          body.appendChild(warnEl);
        }
      },
      onConfirm: function (modal) {
        modal.close();
        if (draft === apiDraft && !draft.busy) runApiAction(action, fields, key);
      }
    });
  }

  function renderTraySwitch(enabled) {
    var on = Boolean(enabled);
    settingTrayBtnEl.classList.toggle("is-on", on);
    settingTrayBtnEl.setAttribute("aria-checked", on ? "true" : "false");
  }

  // The chosen AI backend, or "" (the line that says nothing is chosen) when the list does not have it.
  function chosenBackend(settings) {
    var id = settings && settings.backend;
    return ((settings && settings.options) || []).some(function (o) { return o.id === id; }) ? id : "";
  }

  function renderSettingsModal(settings) {
    if (!settings || settings.ok === false) return;
    state.settings = settings;
    if (typeof settings.hotkey === "string") {
      state.hotkey = settings.hotkey;
      renderHotkeyChrome();
    }
    populateSelect(settingLangEl, settings.languages || [], settings.language);
    renderSettingsAiSection();
    renderSettingsSummaries();
    window.DotBridgeHandoff.useTargets(settings.handoff_targets);
    renderHandoffDefault();
    renderCloseSelect(settings.close_action);
    renderTraySwitch(Boolean(settings.tray_enabled));
    if (uninstallRow && uninstallButton) {
      uninstallRow.classList.toggle("is-hidden-el", !settings.portable);
      setKeyText(uninstallButton, "shell.uninstall");
      setKeyText(document.getElementById("setting-uninstall-info"), "shell.uninstall_info");
    }
  }

  // Where a handoff goes by default, in both places of the sidebar that show it: the line under Personalization and
  // the settings. One setting and one list with the chat card's (handoff_dialog.js defaultRows): a change made
  // anywhere comes here (onTargets). Nothing read yet: both are greyed.
  function renderHandoffDefault() {
    var rows = window.DotBridgeHandoff.defaultRows();
    var now = rows.filter(function (row) { return row.current; })[0];
    document.getElementById("handoff-default-label").textContent = T("shell.handoff_current",
      { target: now ? now.label : T("shell.handoff_ask") });
    handoffDefaultBtnEl.disabled = settingHandoffEl.disabled = !rows.length;
    populateSelect(settingHandoffEl, rows, now ? now.id : "");
    rows.forEach(function (row, i) { settingHandoffEl.children[i].disabled = row.gone; });
  }
  window.DotBridgeHandoff.onTargets(function () {
    renderHandoffDefault();
    if (state.contextMenuOpen && !state.batchBusy) updateContextMenuLabels();
  });

  // What goes along to the AI with a letter handed off (preferences: handoff_words), a text for each kind of session.
  // What was typed and not saved is there when the card opens again (wordsDraft: only the fields changed; the other has
  // what is saved, which may be in another language by then), until it is saved or cancelled.
  var WORDS_KINDS = ["new", "running"];
  var wordsEls = {};
  WORDS_KINDS.forEach(function (kind) {
    wordsEls[kind] = { input: document.getElementById("words-" + kind), reset: document.getElementById("words-" + kind + "-reset") };
  });
  var wordsErrorEl = document.getElementById("words-error");
  var wordsSaveEl = document.getElementById("save-words-btn");
  var wordsShown = "new";      // the kind whose prompt the preview has: the field spoken in last
  var wordsDraft = null;
  var wordsSaving = false;

  function wordsPrefs() { return (state.preferences && state.preferences.handoff_words) || null; }

  function renderWordsRow() {
    var words = wordsPrefs();
    document.getElementById("open-words-btn").disabled = !words;
    function every(as) { return WORDS_KINDS.every(function (kind) { return words.text[kind] === as(kind); }); }
    document.getElementById("words-setting-val").textContent = !words ? ""
      : T(every(function (kind) { return words["default"][kind]; }) ? "shell.words_value_default"
        : every(function () { return ""; }) ? "shell.words_none" : "shell.words_value_own");
  }

  function renderWordsCard() {
    var words = wordsPrefs();
    if (!words) return;
    var changed = false;
    WORDS_KINDS.forEach(function (kind) {
      var text = wordsEls[kind].input.value.trim();
      changed = changed || text !== words.text[kind];
      wordsEls[kind].reset.disabled = wordsSaving || text === words["default"][kind];
      wordsEls[kind].input.readOnly = wordsSaving;
    });
    wordsSaveEl.disabled = wordsSaving || !changed;
    document.getElementById("words-preview-label").textContent =
      T(wordsShown === "new" ? "shell.words_preview_new" : "shell.words_preview_running");
    var preview = document.getElementById("words-preview");
    var own = wordsEls[wordsShown].input.value.trim();
    if (wordsShown === "running") own = own.replace(/\n/g, " ");   // it is given to an open session on one line
    clearChildren(preview);
    var mark = null;
    words.line[wordsShown].split("{words}").forEach(function (part, index) {
      if (index && own) {
        var around = words.wrap.split("{words}");
        mark = document.createElement("mark");
        mark.textContent = own;
        preview.appendChild(document.createTextNode(around[0]));
        preview.appendChild(mark);
        preview.appendChild(document.createTextNode(around[1]));
      }
      preview.appendChild(document.createTextNode(part.replace("{path}", T("shell.words_path"))));
    });
    // What was written is in sight, with the end of the line before it.
    preview.scrollTop = mark ? Math.max(0, mark.offsetTop + mark.offsetHeight - preview.clientHeight + 24) : 0;
  }

  // The preferences came anew (before: what they were): a field nobody changed has what is saved now, which is another
  // text once the display language is another one.
  function syncWords(before) {
    renderWordsRow();
    var words = wordsPrefs();
    if (!words || !wordsCardEl.classList.contains("is-open")) return;
    WORDS_KINDS.forEach(function (kind) {
      var input = wordsEls[kind].input;
      if (before && input.value.trim() === before.text[kind] && before.text[kind] !== words.text[kind]) input.value = words.text[kind];
    });
    renderWordsCard();
  }

  function openWordsCard(instant) {
    var words = wordsPrefs();
    if (!words) return;
    closeAllCards();
    WORDS_KINDS.forEach(function (kind) {
      wordsEls[kind].input.maxLength = words.max;
      wordsEls[kind].input.value = wordsDraft && kind in wordsDraft ? wordsDraft[kind] : words.text[kind];
      wordsEls[kind].input.scrollTop = 0;
    });
    wordsShown = "new";
    setBoxMessage(wordsErrorEl, "");
    renderWordsCard();
    showFloatingCard(wordsCardEl, Boolean(instant));
    focusWithoutScroll(wordsEls.new.input);
  }

  function saveWords() {
    var words = wordsPrefs();
    if (!words || wordsSaving || wordsSaveEl.disabled) return;
    var values = {};
    WORDS_KINDS.forEach(function (kind) {
      var text = wordsEls[kind].input.value.trim();
      if (text !== words.text[kind]) values[kind] = text;
    });
    wordsSaving = true;
    setBoxMessage(wordsErrorEl, "");
    renderWordsCard();
    Promise.resolve(window.DotBridgeData.setPreferences({ handoff_words: values })).catch(function () {
      return null;
    }).then(function (res) {
      wordsSaving = false;
      if (!res || res.ok === false) {
        renderWordsCard();
        setBoxMessage(wordsErrorEl, joinError(res, "shell.words_save_failed"));
        return;
      }
      Object.keys(values).forEach(function (kind) { words.text[kind] = values[kind]; });
      wordsDraft = null;
      renderWordsRow();
      if (wordsCardEl.classList.contains("is-open")) closeAllCards();
      fetchProjectInstructionsPreferences();   // as the back end keeps them
    });
  }

  DotBridgeI18n.onChange(function () {
    renderWordsRow();
    if (wordsCardEl.classList.contains("is-open")) renderWordsCard();
    if (wordsPrefs()) fetchProjectInstructionsPreferences();   // read before: its texts in that language
  });

  WORDS_KINDS.forEach(function (kind) {
    var els = wordsEls[kind];
    function edited() {
      wordsDraft = {};
      WORDS_KINDS.forEach(function (each) {
        var value = wordsEls[each].input.value;
        if (value.trim() !== wordsPrefs().text[each]) wordsDraft[each] = value;
      });
      renderWordsCard();
    }
    els.input.addEventListener("input", edited);
    els.input.addEventListener("focus", function () {
      wordsShown = kind;
      renderWordsCard();
    });
    els.reset.addEventListener("click", function () {
      els.input.value = wordsPrefs()["default"][kind];
      focusWithoutScroll(els.input);
      edited();
    });
  });
  document.getElementById("open-words-btn").addEventListener("click", function () { openWordsCard(false); });
  document.getElementById("close-words-btn").addEventListener("click", closeAllCards);
  document.getElementById("cancel-words-btn").addEventListener("click", function () {
    wordsDraft = null;
    closeAllCards();
  });
  wordsSaveEl.addEventListener("click", saveWords);

  // The switch that stops every group's "Hand to AI automatically" (preferences: auto_handoff_paused). It is there while
  // a group has that on or it is paused, as things are when the settings open: it does not go under the user's hand.
  function renderAutoPause(opening) {
    var prefs = state.preferences || {};
    var paused = prefs.auto_handoff_paused === true;
    if (opening) {
      document.getElementById("setting-auto-pause").classList.toggle("is-hidden-el", !paused && prefs.auto_handoff_used !== true);
    }
    settingAutoPauseBtnEl.classList.toggle("is-on", paused);
    settingAutoPauseBtnEl.setAttribute("aria-checked", paused ? "true" : "false");
  }

  var autoPauseSaving = false;
  var autoPauseTurn = 0;   // counts the presses and the answers to them
  function toggleAutoPause() {
    if (autoPauseSaving || !state.preferences) return;
    function show(paused) {
      state.preferences.auto_handoff_paused = paused;
      renderAutoPause();
    }
    var prev = state.preferences.auto_handoff_paused === true;
    autoPauseSaving = true;
    autoPauseTurn += 1;
    show(!prev);
    Promise.resolve(window.DotBridgeData.setPreferences({ auto_handoff_paused: !prev })).catch(function () {
      return null;
    }).then(function (res) {
      autoPauseSaving = false;
      autoPauseTurn += 1;
      if (res && res.ok !== false) return;
      show(prev);
      showToast(joinError(res, "shell.auto_save_failed"));
    });
  }

  function openSettingsModal(instant) {
    closeAllCards();
    var alone = nothingElseOpened();
    showSettingsPage("home");
    fetchSettingsGh();
    state.aiSectionOpen = false;
    apiData = null;
    renderSettingsHealth();
    renderSettingsAiSection();
    renderSettingsUpdateSection();
    renderProjectInstructionsSection();
    fetchSetupHealth();
    fetchApiList();
    fetchAppUpdateStatus(true);
    var prefsRead = fetchProjectInstructionsPreferences();   // which rows there are goes by them: the card waits for both
    foundGroups.openIgnored();
    if (instant) {
      showFloatingCard(settingsCardEl, true);
      settingsHeading.focus();
    }
    Promise.all([window.DotBridgeData.getSettings(), prefsRead]).then(function (read) {
      if (!instant && !alone()) return;
      var settings = read[0];
      if (settings && settings.ok === false) {
        showToast(settings.error || T("shell.settings_load_failed"));
        if (instant) closeAllCards();
        return;
      }
      renderSettingsModal(settings);
      renderSettingsHealth();
      renderSettingsAiSection();
      renderSettingsUpdateSection();
      renderProjectInstructionsSection();
      renderAutoPause(true);
      if (!instant) {
        showFloatingCard(settingsCardEl, false);
        settingsHeading.focus();
      }
    });
  }

  function matchesConfiguredHotkey(ev) {
    if (!state.hotkey) return false;
    var parsed = window.DotBridgeData.parseHotkey(state.hotkey);
    if (!parsed.ok || !parsed.key) return false;
    var wantCtrl = parsed.mods.indexOf("Ctrl") !== -1;
    var wantAlt = parsed.mods.indexOf("Alt") !== -1;
    var wantShift = parsed.mods.indexOf("Shift") !== -1;
    if (ev.metaKey) return false;
    if (ev.ctrlKey !== wantCtrl || ev.altKey !== wantAlt || ev.shiftKey !== wantShift) {
      return false;
    }
    return extractMainKey(ev) === parsed.key;
  }

  /* ====== 预览通用组件（全部使用 textContent，不拼接 HTML） ====== */

  // The group panels (add a group, create a bridge, invite, leave) keep what they write from the catalogs as the
  // way to write it (a key, or a function for text built around a wire value or a backend message), never as the
  // text. A language switch writes each one again in place: nothing is rebuilt, so typed input
  // and a request in flight stay. An element that has shown other text since (a backend message
  // written over it, a box cleared elsewhere) is left alone.
  var panelTexts = [];

  function writePanelText(el, text, box) {
    if (box) setBoxMessage(el, text);
    else el.textContent = text;
  }

  function sayPanelText(el, key, vars, box) {
    if (!el) return;
    var make = typeof key === "function" ? key : function () { return T(key, vars); };
    panelTexts = panelTexts.filter(function (entry) { return entry.el !== el; });
    writePanelText(el, make(), box);
    panelTexts.push({ el: el, make: make, box: Boolean(box), text: el.textContent });
  }

  function sayText(el, key, vars) {
    sayPanelText(el, key, vars, false);
  }

  function sayBox(el, key, vars) {
    sayPanelText(el, key, vars, true);
  }

  // Called after a part of a panel is cleared, so entries of elements that are gone do not pile up.
  function forgetDetachedPanelTexts() {
    panelTexts = panelTexts.filter(function (entry) { return entry.el.isConnected; });
  }

  function resayPanelTexts() {
    panelTexts = panelTexts.filter(function (entry) {
      if (!entry.el.isConnected || entry.el.textContent !== entry.text) return false;
      writePanelText(entry.el, entry.make(), entry.box);
      entry.text = entry.el.textContent;
      return true;
    });
  }

  // Asks for a preview whose sentences the backend writes in the interface language. If the language is switched
  // while the request is out, it is asked again once the answer is here, not before: the backend refuses a second
  // operation on a group while one runs. wanted() says whether the answer is still needed. If the new request
  // fails, the answer already here stands.
  function askInPageLanguage(ask, wanted) {
    var asked = DotBridgeI18n.changeCount();
    return Promise.resolve(ask()).then(function (res) {
      if (asked === DotBridgeI18n.changeCount() || !wanted()) return res;
      return askInPageLanguage(ask, wanted).catch(function () { return null; }).then(function (again) {
        var usable = Boolean(res && res.ok !== false);
        return again && (again.ok !== false || !usable) ? again : res;
      });
    });
  }

  function renderPreviewMetaCard(container, rows) {
    clearChildren(container);
    (rows || []).forEach(function (item) {
      if (!item || !item.value) return;
      var row = document.createElement("div");
      row.className = "preview-meta-row" + (item.isHash ? " preview-meta-row--stack" : "");

      var kEl = document.createElement("span");
      kEl.className = "preview-meta-key";
      kEl.textContent = item.label;
      row.appendChild(kEl);

      var vEl = document.createElement(item.isHash ? "div" : "span");
      vEl.className = item.isHash ? "preview-hash" : "preview-meta-val";
      vEl.textContent = String(item.value);
      if (item.isHash) {
        vEl.title = String(item.value);
      }
      row.appendChild(vEl);

      container.appendChild(row);
    });
  }

  // A failed call's message: the backend's own text as it is (in en/ja the backend has
  // already put its general sentence there; code join_failed only says it did and changes nothing here), or,
  // when there is no text at all, the panel's own sentence for the step.
  function joinError(result, fallbackKey) {
    var message = result && typeof result.error === "string" ? result.error.trim() : "";
    return message || T(fallbackKey || (result && result.fallbackKey) || "groupadmin.join_failed_fallback");
  }

  function createFileAccordionItem(opts) {
    var path = opts.path;
    var content = typeof opts.content === "string" ? opts.content : "";
    var isOpen = Boolean(opts.expanded);
    var isEmpty = content.length === 0;

    var item = document.createElement("div");
    item.className = "preview-file-item" + (opts.highlight ? " is-highlight" : "");

    var rowBtn = document.createElement("button");
    rowBtn.className = "preview-file-row";
    rowBtn.type = "button";
    rowBtn.setAttribute("aria-expanded", isOpen ? "true" : "false");

    var chev = document.createElement("span");
    chev.className = "preview-file-chev";
    chev.setAttribute("aria-hidden", "true");
    chev.textContent = isOpen ? "▾" : "▸";
    rowBtn.appendChild(chev);

    var pathSpan = document.createElement("span");
    pathSpan.className = "preview-file-path";
    pathSpan.textContent = path;
    pathSpan.title = path;
    rowBtn.appendChild(pathSpan);

    var tagSpan = document.createElement("span");
    tagSpan.className = "preview-file-tag";
    if (typeof opts.tag === "string") {   // what the item shows is not the file (the mute card's two lines)
      tagSpan.textContent = opts.tag;
    } else if (isEmpty) {
      tagSpan.textContent = T("groupadmin.file_empty_tag");
    } else {
      tagSpan.textContent = getUtf8ByteLength(content) + " B";
    }
    rowBtn.appendChild(tagSpan);

    var pre = document.createElement("pre");
    pre.className = "code-preview" + (isOpen ? "" : " is-hidden-el");
    pre.textContent = isEmpty ? T("groupadmin.file_empty_body") : content;

    rowBtn.addEventListener("click", function () {
      var nextOpen = pre.classList.contains("is-hidden-el");
      pre.classList.toggle("is-hidden-el", !nextOpen);
      chev.textContent = nextOpen ? "▾" : "▸";
      rowBtn.setAttribute("aria-expanded", nextOpen ? "true" : "false");
      if (typeof opts.onToggle === "function") {
        opts.onToggle(nextOpen);
      }
    });

    item.appendChild(rowBtn);
    item.appendChild(pre);
    return item;
  }

  // The check answers no_bridge (also as its status), joining answers create_bridge.
  // The backend's sentence is not looked at.
  function isNoBridgeError(res) {
    if (!res || res.ok !== false) return false;
    return res.code === "no_bridge" || res.code === "create_bridge";
  }

  // A wire value: the platform cell of a member who has not joined yet (parser.NOT_JOINED), shown as it is.
  /* i18n-exempt-begin: wire roster cell of a member not joined yet */
  var ROSTER_NOT_JOINED = "待填";
  /* i18n-exempt-end */

  // A readonly_reason to show: a wire value (the backend stores and compares it) in the current language;
  // anything else (a reason the backend has already written in the language) as it is.
  function readonlyReasonText(reason) {
    return DotBridgeI18n.wire("readonly_reason", reason);
  }

  function selectAndOpenNewGroup(groupKey, fallbackLabel) {
    if (!groupKey) return;
    applyOptimisticTarget({
      chatOpen: true,
      group: groupKey,
      filename: null,
      warning: null
    });
    window.DotBridgeData.openChat(groupKey, null).then(function (openRes) {
      if (openRes && openRes.ok === false) {
        showToast(joinError(openRes));
      }
      state.lastRenderSig = "";
      refresh();
    });
    if (!window.DotBridgeData.hasBackend() && fallbackLabel) {
      showToast(T("groupadmin.switched_toast", { name: fallbackLabel }));
    }
  }

  /* ====== 添加群组与建桥面板 ====== */

  function renderAddGroupSheet() {
    var flow = state.addFlow;
    var step = flow.step;
    var busy = flow.busy;
    var waiting;   // busy, or the working folder's picker is open
    keepWidth(addGroupCheckBtnEl, [T("groupadmin.check_btn"), T("groupadmin.checking_btn")]);
    addGroupPrimaryBtnEl.removeAttribute("data-widest");

    addStepCheckEl.classList.toggle("is-hidden-el", step !== "check");
    addStepBridgeFormEl.classList.toggle("is-hidden-el", step !== "bridge-form");
    addStepBridgePreviewEl.classList.toggle("is-hidden-el", step !== "bridge-preview");
    if (addStepDoneEl) addStepDoneEl.classList.toggle("is-hidden-el", step !== "done");

    // 返回箭头每一步都显示：第一步点它关闭面板，回到侧边栏。
    addGroupBackBtnEl.classList.remove("is-hidden-el");
    addGroupBackBtnEl.disabled = busy;
    addGroupCloseBtnEl.disabled = busy;

    if (step === "done") {
      addGroupTitleEl.textContent = DF("pf_add_done_title");
      addGroupSubEl.textContent = flow.doneLabel || flow.doneGroup || "";
      addGroupSubEl.title = flow.doneGroup || "";
      addGroupSubEl.classList.remove("is-hidden-el");

      if (addDoneBannerEl) {
        addDoneBannerEl.textContent = DF("pf_add_done_banner", { label: flow.doneLabel || flow.doneGroup || "" });
      }
      if (addDoneFolderSlotEl) {
        clearChildren(addDoneFolderSlotEl);
        var pfInfo = flow.doneFolder || getGroupProjectFolderInfo({ group: flow.doneGroup, label: flow.doneLabel });
        addDoneFolderSlotEl.appendChild(buildProjectFolderCard(pfInfo, {
          showGroupLabel: false
        }));
      }

      addGroupFooterEl.classList.remove("is-hidden-el");
      addGroupSecondaryBtnEl.classList.remove("is-hidden-el");
      addGroupSecondaryBtnEl.textContent = DF("pf_done_btn");
      addGroupSecondaryBtnEl.disabled = false;
      addGroupPrimaryBtnEl.textContent = T("groupadmin.open_group_btn");
      addGroupPrimaryBtnEl.disabled = false;
      return;
    }

    if (step === "check") {
      addGroupTitleEl.textContent = T("groupadmin.add_group_title");
      addGroupSubEl.textContent = "";
      addGroupSubEl.title = "";
      addGroupSubEl.classList.add("is-hidden-el");
      branchEl.disabled = cloneEl.disabled = browseCloneEl.disabled = busy;
      addGroupLinkEl.disabled = busy;
      addGroupCheckBtnEl.disabled = busy;
      waiting = addGroupWorkdirField.sync(busy);
      addGroupWorkdirEl.disabled = waiting;

      var res = flow.checkResult;
      var joinable = Boolean(res && res.ok !== false && (res.code === "ready" || res.code === "readonly"));
      addJoinWorkdirWrapEl.classList.toggle("is-hidden-el", !joinable);
      if (joinable) sayWorkdirRule(worksAnywhere(res.key), addGroupWorkdirEl, addGroupWorkdirHintEl);
      addGroupFooterEl.classList.toggle("is-hidden-el", !joinable);
      addGroupSecondaryBtnEl.classList.add("is-hidden-el");
      addGroupPrimaryBtnEl.disabled = waiting;
      if (joinable) {
        // While it joins, the line above the button says so.
        addGroupPrimaryBtnEl.textContent =
          T(res.code === "readonly" ? "groupadmin.join_read_only_btn" : "groupadmin.join_btn");
      }
    } else if (step === "bridge-form") {
      addGroupTitleEl.textContent = T(flow.subgroup ? "groupadmin.create_subgroup_title" : "groupadmin.create_bridge_here");
      addGroupSubEl.textContent = flow.link;
      addGroupSubEl.title = flow.link;
      addGroupSubEl.classList.remove("is-hidden-el");
      bridgePlatformEl.disabled = busy;
      bridgeGroupNameEl.disabled = bridgeGroupPurposeEl.disabled = bridgeGroupProjectEl.disabled = busy;
      bridgeAgentsLineEl.disabled = busy;
      bridgeSubgroupWrapEl.classList.toggle("is-hidden-el", !flow.subgroup);
      bridgeAgentsRowEl.classList.toggle("is-hidden-el", Boolean(flow.subgroup));
      bridgeSubgroupNameEl.disabled = busy;
      sayWorkdirRule(Boolean(flow.subgroup), bridgeWorkdirEl, bridgeWorkdirHintEl);
      waiting = bridgeWorkdirField.sync(busy);
      bridgeWorkdirEl.disabled = waiting;

      addGroupFooterEl.classList.remove("is-hidden-el");
      addGroupSecondaryBtnEl.classList.remove("is-hidden-el");
      addGroupSecondaryBtnEl.textContent = T("groupadmin.back_btn");
      addGroupSecondaryBtnEl.disabled = busy;
      addGroupPrimaryBtnEl.textContent = T(busy ? "groupadmin.preparing_preview_btn" : "groupadmin.preview_btn");
      keepWidth(addGroupPrimaryBtnEl, [T("groupadmin.preparing_preview_btn"), T("groupadmin.preview_btn")]);
      addGroupPrimaryBtnEl.disabled = waiting || Boolean(flow.subgroup) &&
        !validSubgroupName(bridgeSubgroupNameEl.value.trim());
    } else if (step === "bridge-preview") {
      var prev = flow.bridgePreview;
      var subText = (prev && prev.key) || flow.link;
      addGroupTitleEl.textContent = T(flow.subgroup ? "groupadmin.subgroup_preview_title" : "groupadmin.bridge_preview_title");
      addGroupSubEl.textContent = subText;
      addGroupSubEl.title = subText;
      addGroupSubEl.classList.remove("is-hidden-el");

      addGroupFooterEl.classList.remove("is-hidden-el");
      addGroupSecondaryBtnEl.classList.remove("is-hidden-el");
      addGroupSecondaryBtnEl.textContent = T("groupadmin.back_edit_btn");
      addGroupSecondaryBtnEl.disabled = busy;
      addGroupPrimaryBtnEl.textContent = T("groupadmin.confirm_push_btn");
      addGroupPrimaryBtnEl.disabled = busy || Boolean(prev && prev.public_ack && !flow.publicAck);
      var ackBox = document.getElementById("bridge-public-ack");
      if (ackBox) ackBox.disabled = busy;
    }
  }

  // Who can read the repository, said where a group is checked and a bridge prepared (backend repoinfo): public and
  // internal everywhere; that it could not be told only where withUnknown (the bridge's preview). "" for nothing.
  function exposureLineKey(exposure, withUnknown) {
    if (exposure === "public") return "common.exposure_public_line";
    if (exposure === "internal") return "common.exposure_internal_line";
    if (exposure === "unknown" && withUnknown) return "common.exposure_unknown_line";
    return "";
  }

  // A fixed line under the head of a check (not a warning to close), said again in a new language.
  function appendCheckExposure(res) {
    var key = exposureLineKey(res.exposure, false);
    if (!key) return;
    var line = document.createElement("div");
    line.className = "sheet-exposure" + (res.exposure === "public" ? " is-public" : "");
    sayText(line, key);
    addGroupCheckResultEl.appendChild(line);
  }

  function renderAddGroupCheckResult(res) {
    clearChildren(addGroupCheckResultEl);
    forgetDetachedPanelTexts();
    setBoxMessage(addJoinErrorEl, "");
    setBoxMessage(addJoinProgressEl, "");

    if (!res) {
      addGroupCheckResultEl.classList.add("is-hidden-el");
      renderAddGroupSheet();
      return;
    }

    addGroupCheckResultEl.classList.remove("is-hidden-el");

    var head = document.createElement("div");
    head.className = "sheet-result-head";

    var pill = document.createElement("span");
    pill.className = "status-pill";

    var desc = document.createElement("div");
    desc.className = "sheet-result-desc";

    if (res.ok === false) {
      if (isNoBridgeError(res)) {
        pill.classList.add("status-pill--warn");
        sayText(pill, "groupadmin.no_bridge_pill");
        head.appendChild(pill);
        addGroupCheckResultEl.appendChild(head);
        appendCheckExposure(res);

        sayText(desc, res.can_create ? "groupadmin.can_create_desc" : "groupadmin.create_needs_push_desc");
        addGroupCheckResultEl.appendChild(desc);

        var bridgeBtn = document.createElement("button");
        bridgeBtn.className = "composer-send sheet-primary-btn sheet-result-action";
        bridgeBtn.type = "button";
        sayText(bridgeBtn, "groupadmin.create_bridge_here");
        bridgeBtn.addEventListener("click", function () {
          openBridgeFormStep();
        });
        if (res.can_create === true) addGroupCheckResultEl.appendChild(bridgeBtn);
      } else {
        pill.classList.add("status-pill--danger");
        sayText(pill, "groupadmin.check_failed_pill");
        head.appendChild(pill);
        addGroupCheckResultEl.appendChild(head);

        sayText(desc, function () { return joinError(res); });
        addGroupCheckResultEl.appendChild(desc);
      }
    } else if (res.code === "groups") {
      pill.classList.add("status-pill--muted");
      sayText(pill, function () { return DotBridgeI18n.wire("join_status", res.status); });
      head.appendChild(pill);
      var repoKey = document.createElement("span");
      repoKey.className = "sheet-result-key";
      repoKey.textContent = res.key;
      head.appendChild(repoKey);
      addGroupCheckResultEl.appendChild(head);
      appendCheckExposure(res);
      sayText(desc, "groupadmin.groups_desc");
      addGroupCheckResultEl.appendChild(desc);
      appendGroupRows(res);
    } else if (res.code === "already_added") {
      pill.classList.add(res.justJoined ? "status-pill--ok" : "status-pill--muted");
      if (res.justJoined) sayText(pill, "groupadmin.readonly_joined_pill");
      else sayText(pill, function () { return DotBridgeI18n.wire("join_status", res.status); });
      head.appendChild(pill);
      if (res.key) {
        var existingKey = document.createElement("span");
        existingKey.className = "sheet-result-key";
        existingKey.textContent = res.key;
        head.appendChild(existingKey);
      }
      addGroupCheckResultEl.appendChild(head);

      sayText(desc, res.justJoined ? "groupadmin.readonly_joined_desc" : "groupadmin.already_added_desc");
      addGroupCheckResultEl.appendChild(desc);

      if (res.key) {
        var openBtn = document.createElement("button");
        openBtn.className = "btn-soft sheet-result-action";
        openBtn.type = "button";
        sayText(openBtn, "groupadmin.open_group_btn");
        openBtn.addEventListener("click", function () {
          closeAllSheets(true);
          selectAndOpenNewGroup(res.key, getGroupLabel(res.key));
        });
        addGroupCheckResultEl.appendChild(openBtn);
      }
    } else if (res.code === "readonly") {
      pill.classList.add("status-pill--warn");
      sayText(pill, function () { return DotBridgeI18n.wire("join_status", res.status); });
      head.appendChild(pill);
      if (res.key) {
        var roKey = document.createElement("span");
        roKey.className = "sheet-result-key";
        roKey.textContent = res.key;
        head.appendChild(roKey);
      }
      addGroupCheckResultEl.appendChild(head);
      appendCheckExposure(res);

      sayText(desc, function () {
        var reason = readonlyReasonText(res.reason);
        return reason ? T("groupadmin.readonly_join_desc_reason", { reason: reason }) : T("groupadmin.readonly_join_desc");
      });
      addGroupCheckResultEl.appendChild(desc);
    } else {
      pill.classList.add("status-pill--ok");
      sayText(pill, function () { return DotBridgeI18n.wire("join_status", "将加入"); });  // i18n: wire
      head.appendChild(pill);
      if (res.key) {
        var okKey = document.createElement("span");
        okKey.className = "sheet-result-key";
        okKey.textContent = res.key;
        head.appendChild(okKey);
      }
      addGroupCheckResultEl.appendChild(head);
      appendCheckExposure(res);

      var readyKey = res.branch
        ? (res.me ? "groupadmin.join_ready_desc" : "groupadmin.join_ready_desc_branch")
        : (res.me ? "groupadmin.join_ready_desc_me" : "groupadmin.join_ready_desc_plain");
      sayText(desc, readyKey, { branch: res.branch, me: res.me });
      addGroupCheckResultEl.appendChild(desc);
    }

    if (res.path && res.code !== "already_added") {
      var destination = document.createElement("div");
      destination.className = "sheet-hint";
      sayText(destination, function () {
        return T("groupadmin.clone_label") + " · " + res.path + (res.reuse ? " · " + T("groupadmin.clone_reuse") : "");
      });
      addGroupCheckResultEl.appendChild(destination);
    }

    if (res.can_request && (res.code === "already_added" || res.code === "groups")) {
      var button = document.createElement("button");
      button.className = "btn-soft sheet-result-action";
      sayText(button, "groupadmin.write_request_btn");
      // What happened is said in a line of its own; only the comment to be posted is shown as code.
      var said = document.createElement("div");
      said.className = "is-hidden-el";
      var text = document.createElement("pre");
      text.className = "code-preview is-hidden-el";
      var showSaid = function (className, key, vars) {
        said.className = className;
        sayText(said, key, vars);
      };
      // The backend's own reason, if it gave one; not the general sentence it uses when it has none.
      var failure = function (result, key) {
        var reason = result && typeof result.error === "string" ? result.error.trim() : "";
        if (result && result.code === "join_failed" && DotBridgeI18n.lang() !== "zh") reason = "";
        return joinSentences([T(key), reason]);
      };
      var preview = null;
      button.onclick = function () {
        button.disabled = true;
        var posting = Boolean(preview);
        sayText(button, posting ? "groupadmin.sending_btn" : "groupadmin.checking_btn");
        window.DotBridgeData.writeRequest(res.key, preview, posting).then(function (result) {
          text.classList.add("is-hidden-el");
          if (result && result.sent) {
            showSaid("sheet-progress", "groupadmin.request_sent");
            button.remove();
            refresh();
            return;
          }
          button.disabled = false;
          preview = result && result.ok && result.preview;
          if (!preview) {
            showSaid("sheet-error", function () {
              return failure(result, posting ? "groupadmin.request_unconfirmed_error" : "groupadmin.request_check_failed_error");
            });
            sayText(button, "groupadmin.write_request_btn");
            return;
          }
          showSaid("sheet-result-desc", "groupadmin.request_comment_head", { login: preview.login });
          text.textContent = preview.body;
          text.classList.remove("is-hidden-el");
          sayText(button, "groupadmin.post_comment_btn");
        });
      };
      addGroupCheckResultEl.appendChild(said);
      addGroupCheckResultEl.appendChild(text);
      addGroupCheckResultEl.appendChild(button);
    }
    renderAddGroupSheet();
  }

  // The groups of a repository that has more than its default one (backend groupadmin._listed, code "groups"), one
  // row each, joined on its own with the button in its row; that button becomes the group's open button where it
  // is. Name and purpose are the remote's GROUP.md, which nobody has reviewed here: text only, marked as such.
  function appendGroupRows(res) {
    var list = document.createElement("div");
    list.className = "sheet-group-list";
    var buttons = [];
    (Array.isArray(res.groups) ? res.groups : []).forEach(function (row) {
      list.appendChild(buildGroupRow(res, row, buttons));
    });
    addGroupCheckResultEl.appendChild(list);
    if (res.can_create) {
      var createBtn = document.createElement("button");
      createBtn.className = "btn-soft sheet-result-action";
      createBtn.type = "button";
      sayText(createBtn, "groupadmin.create_subgroup_btn");
      createBtn.addEventListener("click", function () {
        if (!state.addFlow.busy) openSubgroupFormStep();
      });
      buttons.push(createBtn);
      addGroupCheckResultEl.appendChild(createBtn);
    }
  }

  function groupRowPill(pill, status) {
    pill.className = "status-pill " + (status === "只读加入" ? "status-pill--warn"  // i18n: wire
      : status === "将加入" || status === "已加入" ? "status-pill--ok" : "status-pill--muted");  // i18n: wire
    sayText(pill, function () { return DotBridgeI18n.wire("join_status", status); });
  }

  function buildGroupRow(res, row, buttons) {
    var item = document.createElement("div");
    item.className = "sheet-group-row";
    var main = document.createElement("div");
    main.className = "sheet-group-main";
    var name = document.createElement("div");
    name.className = "sheet-group-name";
    var title = document.createElement("span");
    title.className = "sheet-group-title";
    title.textContent = (row.info && row.info.name) || row.label || row.key;
    name.appendChild(title);
    if (row.info) {
      var unreviewed = document.createElement("span");
      unreviewed.className = "sheet-group-pending";
      sayText(unreviewed, "groupadmin.groups_unreviewed");
      name.appendChild(unreviewed);
    }
    main.appendChild(name);
    var meta = document.createElement("div");
    meta.className = "sheet-group-meta";
    sayText(meta, function () {
      var purpose = row.info && row.info.purpose ? DotBridgeI18n.wire("group_purpose", row.info.purpose) : "";
      return row.key + (purpose ? " · " + purpose : "");
    });
    main.appendChild(meta);
    item.appendChild(main);
    var pill = document.createElement("span");
    groupRowPill(pill, row.status);
    item.appendChild(pill);
    var button = document.createElement("button");
    button.className = "btn-soft sheet-group-btn";
    button.type = "button";
    keepWidth(button, [T("groupadmin.groups_join_btn"), T("groupadmin.groups_joining_btn"),
      T("groupadmin.groups_open_btn")]);
    var added = row.status === "已添加";  // i18n: wire
    sayText(button, added ? "groupadmin.groups_open_btn" : "groupadmin.groups_join_btn");
    button.addEventListener("click", function () {
      var flow = state.addFlow;
      if (flow.busy) return;
      if (added) {
        closeAllSheets(true);
        selectAndOpenNewGroup(row.key, getGroupLabel(row.key));
        return;
      }
      flow.busy = true;
      buttons.forEach(function (b) { b.disabled = true; });
      sayText(button, "groupadmin.groups_joining_btn");
      setBoxMessage(addJoinErrorEl, "");
      renderAddGroupSheet();
      // Subgroups always use Dot Bridge's own sparse clone, never a user worktree.
      window.DotBridgeData.addGroup(flow.link, null, true, res.branch, row.status,
        row.group ? null : (cloneEl.value.trim() || null), row.group).then(function (done) {
        flow.busy = false;
        buttons.forEach(function (b) { b.disabled = false; });
        if (!done || done.ok === false || done.code === "already_added") {
          sayText(button, "groupadmin.groups_join_btn");
          if (!done || done.ok === false) sayBox(addJoinErrorEl, function () { return joinError(done); });
          renderAddGroupSheet();
          return;
        }
        // Joined: the row stays where it is and says so; its button now opens the group.
        added = true;
        row.status = done.status;
        groupRowPill(pill, row.status);
        sayText(button, "groupadmin.groups_open_btn");
        var label = (done.project_folder && done.project_folder.label) || row.label || row.key;
        showToast((done.code === "readonly" ? T("groupadmin.readonly_joined_pill") : DF("joined")) + " · " + label);
        renderAddGroupSheet();
        refresh();
      });
    });
    buttons.push(button);
    item.appendChild(button);
    return item;
  }

  // A folder name a group in .bridge/groups/ may have (backend bridgeroot.NAME).
  function validSubgroupName(name) {
    return /^[a-z0-9][a-z0-9-]{0,39}$/.test(name);
  }

  // The repository (owner/name) of a group, for its link: the first two parts of its key, which is the repository's
  // name for its default group and owner/name/<folder> for another group of it (backend groups.normalize). A group
  // of an old configuration, known by a name of its own, has none.
  function groupRepository(groupObj) {
    var parts = String((groupObj && groupObj.group) || "").split("/");
    return parts.length >= 2 && parts[0] && parts[1] ? parts[0] + "/" + parts[1] : "";
  }

  // What a group's working folder may be (groupadmin.check_workdir): its repository's clone for the default group,
  // any folder for another group of the repository (key: owner/repo/group). Said as the field's placeholder and, in
  // the add sheet, by the line under it.
  function worksAnywhere(key) {
    return String(key || "").split("/").length > 2;
  }

  function sayWorkdirRule(any, inputEl, hintEl) {
    var placeholder = hintEl ? (any ? "groupadmin.workdir_any_placeholder" : "groupadmin.workdir_placeholder")
      : (any ? "groupadmin.workdir_any_input_placeholder" : "groupadmin.workdir_input_placeholder");
    inputEl.setAttribute("data-i18n-attr", inputEl.getAttribute("data-i18n-attr").replace(/placeholder:[\w.]+/,
      "placeholder:" + placeholder));
    inputEl.placeholder = T(placeholder);
    if (!hintEl) return;
    var hint = any ? "groupadmin.workdir_any_hint" : "groupadmin.workdir_hint";
    hintEl.setAttribute("data-i18n", hint);
    hintEl.textContent = T(hint);
  }

  // The add sheet opened from a group's menu, its link filled in, at the form of a new group in that repository.
  function openSubgroupSheet(repo) {
    openAddGroupSheet(false);
    addGroupLinkEl.value = repo;
    state.addFlow.link = repo;
    openSubgroupFormStep();
  }

  function openSubgroupFormStep() {
    state.addFlow.subgroup = true;
    openBridgeFormStep();
    requestAnimationFrame(function () {
      focusWithoutScroll(bridgeSubgroupNameEl);
    });
  }

  // The folder name's rule under its field turns red, as it is typed, while the name breaks it: the same sentence
  // in the same place, so nothing below it moves.
  function sayBridgeSubgroupHint() {
    var name = bridgeSubgroupNameEl.value.trim();
    var wrong = Boolean(name) && !validSubgroupName(name);
    bridgeSubgroupHintEl.className = "sheet-hint" + (wrong ? " is-wrong" : "");
    bridgeSubgroupNameEl.setAttribute("aria-invalid", wrong ? "true" : "false");
    sayText(bridgeSubgroupHintEl, "groupadmin.subgroup_name_hint");
    // The group's name left empty is the folder's (the backend's default): shown greyed in its field.
    bridgeGroupNameEl.placeholder = state.addFlow.subgroup && validSubgroupName(name) ? name : "";
  }

  // folded: the list of groups found is folded, to have the result of a check in view (showFoundCheck).
  function openAddGroupSheet(instant, folded) {
    state.addFlow = {
      open: true,
      step: "check",
      subgroup: false,
      link: "",
      checkResult: null,
      bridgePreview: null,
      publicAck: false,
      expandedFiles: {},
      busy: false
    };
    cloneEl.value = "";
    branchEl.value = "";
    addGroupLinkEl.value = "";
    addGroupWorkdirField.set("");
    bridgeWorkdirField.set("");
    showAddGroupWorkdirFound(null);
    bridgePlatformEl.value = detectDefaultPlatform();
    bridgeAgentsLineEl.checked = false;
    bridgeSubgroupNameEl.value = "";
    sayText(addGroupCheckBtnEl, "groupadmin.check_btn");
    setBoxMessage(addLinkErrorEl, "");
    setBoxMessage(addJoinErrorEl, "");
    setBoxMessage(addJoinProgressEl, "");
    setBoxMessage(bridgeFormErrorEl, "");
    setBoxMessage(bridgePreviewErrorEl, "");
    setBoxMessage(bridgePushProgressEl, "");
    renderAddGroupCheckResult(null);
    foundGroups.openPanel(Boolean(folded));
    showDrawerSheet(addGroupSheetEl, Boolean(instant));
    requestAnimationFrame(function () {
      focusWithoutScroll(addGroupLinkEl);
    });
  }

  function runAddGroupCheck() {
    if (state.addFlow.busy) return;
    var link = addGroupLinkEl.value.trim();
    if (!link) {
      sayBox(addLinkErrorEl, "groupadmin.enter_link_toast");
      focusWithoutScroll(addGroupLinkEl);
      return;
    }
    setBoxMessage(addLinkErrorEl, "");
    state.addFlow.link = link;
    state.addFlow.checkResult = null;
    state.addFlow.busy = true;
    sayText(addGroupCheckBtnEl, "groupadmin.checking_btn");
    setBoxMessage(addJoinErrorEl, "");
    setBoxMessage(addJoinProgressEl, "");
    renderAddGroupSheet();

    window.DotBridgeData.addGroupCheck(link, branchEl.value.trim() || null, cloneEl.value.trim() || null).then(function (res) {
      state.addFlow.busy = false;
      sayText(addGroupCheckBtnEl, "groupadmin.check_btn");
      showAddGroupCheck(res);
    });
  }

  function showAddGroupCheck(res) {
    state.addFlow.checkResult = res || { ok: false, error: "", fallbackKey: "groupadmin.check_no_response" };
    // Nothing is filled in for the user: a new check empties the fields, and what was found on this device is
    // listed under them, shown with the result, so it appears together with the field and nothing moves later.
    addGroupWorkdirField.set("");
    bridgeWorkdirField.set("");
    showAddGroupWorkdirFound(res);
    if (res && res.branch) branchEl.value = res.branch;
    renderAddGroupCheckResult(state.addFlow.checkResult);
  }

  // The groups found on this device (discovered.js), under the group list and at the top of the add panel. One that
  // is not joined with one click is shown as a check of its repository in the panel is, unless the user is doing
  // something else by now.
  function foundPanelOpen() {
    return addGroupSheetEl.classList.contains("is-open") && state.addFlow.step === "check" && !state.addFlow.busy;
  }

  function showFoundCheck(item, res, inPanel) {
    if (inPanel ? !foundPanelOpen() : sidebarBusy()) {
      showToast(T("shell.found_needs_look", { name: window.DotBridgeDiscovered.nameOf(item) }));
      return false;
    }
    if (!inPanel) openAddGroupSheet(false, true);
    setBoxMessage(addLinkErrorEl, "");
    addGroupLinkEl.value = state.addFlow.link = item.github;
    branchEl.value = cloneEl.value = "";
    showAddGroupCheck(res);
    return true;
  }

  var foundGroups = window.DotBridgeDiscovered.create({
    sidebar: document.getElementById("found-groups"),
    panel: document.getElementById("add-found-groups"),
    ignored: document.getElementById("setting-found-ignored"),
    sheet: addGroupSheetEl,
    drawRows: drawRows,
    keepWidth: keepWidth,
    byKeyboard: keyboardIn,
    changed: function () { refresh(); },
    left: function () {
      if (state.data && !state.renamingGroup) renderGroups(state.data.groups);
    },
    fail: function (key, res, inPanel) {
      var words = function () { return res ? joinError(res, key) : T(key); };
      if (inPanel && foundPanelOpen()) sayBox(addJoinErrorEl, words);
      else showToast(words());
    },
    look: showFoundCheck
  });

  // The same folders under the field of joining and the one of creating a bridge (a check that finds no bridge).
  function showAddGroupWorkdirFound(res) {
    var found = res ? res.workdir_candidates : null;
    addGroupWorkdirField.showFound(found);
    bridgeWorkdirField.showFound(found);
  }

  // The working folder's field of joining and of creating a bridge (workdir_field.js, as the card's). A folder
  // chosen goes into the field, nothing is joined or created by it; until the picker is closed the sheet's button
  // waits. A picker opened for a check that is gone (another link, the sheet closed) goes nowhere.
  function addFlowWorkdirField(inputEl, chooseEl, foundEl, errorEl) {
    function unsay() { setBoxMessage(errorEl, ""); }
    return window.DotBridgeWorkdirField.attach({
      input: inputEl,
      choose: chooseEl,
      found: foundEl,
      owner: function () { return state.addFlow.open ? state.addFlow.checkResult : null; },
      draw: renderAddGroupSheet,
      pick: function (start) { return window.DotBridgeData.chooseWorkdir(start); },
      typed: unsay,
      picked: function () {
        unsay();
        focusWithoutScroll(inputEl);
      },
      say: function (res, fallbackKey, where) {
        sayBox(where || errorEl, function () { return joinError(res, fallbackKey); });
      }
    });
  }
  var addGroupWorkdirField = addFlowWorkdirField(addGroupWorkdirEl, addGroupWorkdirChooseBtnEl, addGroupWorkdirFoundEl,
                                                 addJoinErrorEl);
  var bridgeWorkdirField = addFlowWorkdirField(bridgeWorkdirEl, bridgeWorkdirChooseBtnEl, bridgeWorkdirFoundEl,
                                               bridgeFormErrorEl);

  function submitAddGroupJoin() {
    var flow = state.addFlow;
    if (flow.busy || !flow.checkResult || flow.checkResult.ok === false) return;
    var link = flow.link || addGroupLinkEl.value.trim();
    var workdir = addGroupWorkdirEl.value.trim() || null;

    flow.busy = true;
    setBoxMessage(addJoinErrorEl, "");
    sayBox(addJoinProgressEl, "groupadmin.cloning_progress");
    renderAddGroupSheet();

    var isSubgroupJoin = Boolean(flow.checkResult && flow.checkResult.group);
    window.DotBridgeData.addGroup(link, workdir, true, flow.checkResult.branch, flow.checkResult.status,
      isSubgroupJoin ? null : (flow.checkResult.path || cloneEl.value.trim() || null), flow.checkResult.group || null).then(function (res) {
      flow.busy = false;
      setBoxMessage(addJoinProgressEl, "");
      if (!res || res.ok === false) {
        addGroupWorkdirField.fail(res);
        renderAddGroupSheet();
        return;
      }
      var newKey = res.key || (flow.checkResult && flow.checkResult.key) || link;
      var newLabel = (res.project_folder && res.project_folder.label) || getGroupLabel(newKey) || newKey;
      if (res.project_folder && newKey) {
        state.projectFoldersByGroup[newKey] = res.project_folder;
      }
      if (res.can_request) {
        // The sheet stays open, says so and offers the request for write access.
        flow.checkResult = Object.assign({}, res, {code: "already_added", status: "已添加", justJoined: true});  // i18n: wire
        renderAddGroupCheckResult(flow.checkResult);
        refresh();
        return;
      }
      // Said once, and only then: why the working folder got no reminder (Git tracks its Claude settings).
      var tracked = res.session_hooks_skipped === "workdir_tracked";
      if (!res.project_folder) {
        closeAllSheets(true);
        selectAndOpenNewGroup(newKey, newLabel);
        if (tracked) showToast(T("groupadmin.join_hooks_tracked"), 8000);
        return;
      }
      flow.doneGroup = newKey;
      flow.doneLabel = newLabel;
      flow.doneFolder = res.project_folder;
      flow.step = "done";
      if (tracked) {
        showToast(T("groupadmin.join_hooks_tracked"), 8000);
      } else {
        showToast((res.code === "readonly" ? T("groupadmin.readonly_joined_pill") : DF("joined")) + " · " + newLabel);
      }
      renderAddGroupSheet();
      resetSheetBodyScroll(addGroupSheetEl);
      refresh();
    });
  }

  function openBridgeFormStep() {
    var flow = state.addFlow;
    flow.step = "bridge-form";
    flow.bridgePreview = null;
    sayText(bridgeRepoBannerEl, flow.subgroup ? "groupadmin.subgroup_target_repo" : "groupadmin.bridge_target_repo",
      { repo: flow.link });
    sayBridgeSubgroupHint();
    var exposure = flow.checkResult && flow.checkResult.exposure;
    var formLine = exposureLineKey(exposure, false);
    bridgeFormExposureEl.className = "sheet-exposure" + (exposure === "public" ? " is-public" : "") +
      (formLine ? "" : " is-hidden-el");
    if (formLine) sayText(bridgeFormExposureEl, formLine);
    else bridgeFormExposureEl.textContent = "";
    // The new group's GROUP.md: the repository's name (another group in it: its folder's, the backend's default)
    // and 开发 unless the user says otherwise.
    var repoKey = (flow.checkResult && flow.checkResult.key) || flow.link || "";
    bridgeGroupNameEl.value = flow.subgroup ? "" : repoKey.split("/").pop().slice(0, 40);
    fillPurposeSelect(bridgeGroupPurposeEl, GROUP_PURPOSES[0]);
    bridgeGroupProjectEl.value = "";
    bridgePlatformEl.value = detectDefaultPlatform();
    bridgeAgentsLineEl.checked = false;
    if (!bridgeWorkdirEl.value.trim() && addGroupWorkdirEl.value.trim()) {
      bridgeWorkdirField.set(addGroupWorkdirEl.value.trim());
    }
    setBoxMessage(bridgeFormErrorEl, "");
    bridgeWorkdirField.again();
    renderAddGroupSheet();
    resetSheetBodyScroll(addGroupSheetEl);
  }

  // From the preview back to the form. A folder that was refused only when the bridge was pushed is marked there, so
  // the reason goes along.
  function backToBridgeForm() {
    state.addFlow.step = "bridge-form";
    setBoxMessage(bridgePreviewErrorEl, "");
    bridgeWorkdirField.again();
    renderAddGroupSheet();
  }

  function renderBridgePreviewContent() {
    var prev = state.addFlow.bridgePreview;
    if (!prev) return;
    var workdir = bridgeWorkdirEl.value.trim();
    // The repository: a new group's key is the repository's name and its folder (owner/name/<folder>).
    var repoName = prev.group && prev.key ? prev.key.slice(0, -(prev.group.length + 1)) : prev.key;
    var metaRows = [
      { label: T("groupadmin.meta_repo"), value: repoName || state.addFlow.link },
      { label: T("groupadmin.meta_branch"), value: prev.branch || "main" },
      { label: T("groupadmin.platform_label"), value: prev.platform || bridgePlatformEl.value }
    ];
    if (prev.group) metaRows.splice(1, 0, { label: T("groupadmin.meta_subgroup"), value: prev.group });
    var about = prev.group_info || null;   // GROUP.md, whose text is among the files below
    if (about) {
      metaRows.push({ label: T("groupadmin.info_name_label"), value: about.name || "" });
      metaRows.push({ label: T("groupadmin.info_purpose_label"), value: DotBridgeI18n.wire("group_purpose", about.purpose) });
    }
    if (prev.clone_dir) metaRows.push({ label: T("groupadmin.clone_label"), value: prev.clone_dir });
    if (workdir) {
      metaRows.push({ label: T("groupadmin.meta_workdir"), value: workdir });
    }
    metaRows.push({ label: T("groupadmin.meta_preview_hash"), value: prev.preview_hash || "", isHash: true });
    renderPreviewMetaCard(bridgePreviewMetaEl, metaRows);
    renderBridgeExposure(prev);

    var filesObj = (prev.files && typeof prev.files === "object") ? prev.files : {};
    var allPaths = Object.keys(filesObj).sort();
    var hasAgents = Object.prototype.hasOwnProperty.call(filesObj, "AGENTS.md");

    clearChildren(bridgeAgentsCalloutEl);
    if (hasAgents) {
      bridgeAgentsCalloutEl.classList.remove("is-hidden-el");
      var agentsHead = document.createElement("div");
      agentsHead.className = "preview-agents-head";
      var agentsBadge = document.createElement("span");
      agentsBadge.className = "pill-warn";
      agentsBadge.textContent = T("groupadmin.agents_badge");
      var agentsTitle = document.createElement("span");
      agentsTitle.textContent = T("groupadmin.agents_title");
      agentsHead.appendChild(agentsBadge);
      agentsHead.appendChild(agentsTitle);
      bridgeAgentsCalloutEl.appendChild(agentsHead);

      var agentsNote = document.createElement("div");
      agentsNote.className = "preview-agents-note";
      agentsNote.textContent = T("groupadmin.agents_note");
      bridgeAgentsCalloutEl.appendChild(agentsNote);

      bridgeAgentsCalloutEl.appendChild(createFileAccordionItem({
        path: "AGENTS.md",
        content: filesObj["AGENTS.md"],
        expanded: state.addFlow.expandedFiles["AGENTS.md"] !== false,
        highlight: true,
        onToggle: function (isOpen) {
          state.addFlow.expandedFiles["AGENTS.md"] = isOpen;
        }
      }));
    } else {
      bridgeAgentsCalloutEl.classList.add("is-hidden-el");
    }

    clearChildren(bridgePreviewFilesEl);
    allPaths.forEach(function (filePath) {
      if (filePath === "AGENTS.md") return;
      bridgePreviewFilesEl.appendChild(createFileAccordionItem({
        path: filePath,
        content: filesObj[filePath],
        expanded: Boolean(state.addFlow.expandedFiles[filePath]),
        onToggle: function (isOpen) {
          state.addFlow.expandedFiles[filePath] = isOpen;
        }
      }));
    });

    var repoDisplay = repoName || state.addFlow.link;
    bridgePushNoticeEl.textContent = T("groupadmin.bridge_push_notice", { repo: repoDisplay });
    if (prev.group) {   // a new group in the repository: who reads it, and what older versions make of it
      ["groupadmin.subgroup_shared", "groupadmin.subgroup_old_versions"].forEach(function (key) {
        var line = document.createElement("div");
        line.textContent = T(key);
        bridgePushNoticeEl.appendChild(line);
      });
    }
    if (prev.public_ack) {   // next to the button: why it stays grey until the tick at the top of the preview
      var ackHint = document.createElement("div");
      ackHint.textContent = T("common.exposure_public_ack_hint");
      bridgePushNoticeEl.appendChild(ackHint);
    }
  }

  // Who can read the repository the bridge goes to, at the top of its preview. A public one in the style of the
  // AGENTS.md line, with a tick of its own: the push is confirmed only once it is ticked (prev.public_ack: the
  // backend binds the tick to the preview and wants it again with the confirmation).
  function renderBridgeExposure(prev) {
    var el = bridgeExposureCalloutEl;
    clearChildren(el);
    var key = exposureLineKey(prev.exposure, true);
    if (!key) {
      el.className = "is-hidden-el";
      return;
    }
    if (!prev.public_ack) {
      el.className = "sheet-exposure";
      el.textContent = T(key);
      return;
    }
    el.className = "preview-agents-callout preview-exposure-callout";
    var head = document.createElement("div");
    head.className = "preview-agents-head";
    var badge = document.createElement("span");
    badge.className = "pill-warn";
    badge.textContent = T("common.exposure_public_badge");
    var title = document.createElement("span");
    title.textContent = T("common.exposure_public_body");   // the badge says "public repository"
    head.appendChild(badge);
    head.appendChild(title);
    el.appendChild(head);
    var row = document.createElement("label");
    row.className = "sheet-check-row";
    var box = document.createElement("input");
    box.className = "sheet-checkbox";
    box.type = "checkbox";
    box.id = "bridge-public-ack";
    box.checked = Boolean(state.addFlow.publicAck);
    box.disabled = Boolean(state.addFlow.busy);
    box.addEventListener("change", function () {
      state.addFlow.publicAck = box.checked;
      renderAddGroupSheet();
    });
    var copy = document.createElement("span");
    copy.className = "setting-label";
    copy.textContent = T("common.exposure_public_ack");
    row.appendChild(box);
    row.appendChild(copy);
    el.appendChild(row);
  }

  function requestBridgePreview() {
    var flow = state.addFlow;
    if (flow.busy) return;
    var link = flow.link || addGroupLinkEl.value.trim();
    var platform = bridgePlatformEl.value || detectDefaultPlatform();
    var agentsLine = Boolean(bridgeAgentsLineEl.checked);
    var groupInfo = { name: bridgeGroupNameEl.value.trim() || null, purpose: bridgeGroupPurposeEl.value || null,
                      project: bridgeGroupProjectEl.value.trim() };
    var subgroup = flow.subgroup ? bridgeSubgroupNameEl.value.trim() : null;
    if (flow.subgroup && !validSubgroupName(subgroup)) return;

    flow.busy = true;
    setBoxMessage(bridgeFormErrorEl, "");
    renderAddGroupSheet();

    var asked = subgroup
      ? window.DotBridgeData.createSubgroupPreview(link, subgroup, platform, branchEl.value.trim() || null,
          bridgeWorkdirEl.value.trim() || null, null, groupInfo)
      : window.DotBridgeData.createBridgePreview(link, platform, agentsLine, branchEl.value.trim() || null,
          bridgeWorkdirEl.value.trim() || null, (flow.checkResult && flow.checkResult.path) || cloneEl.value.trim() || null,
          groupInfo);
    asked.then(function (res) {
      flow.busy = false;
      if (!res || res.ok === false) {
        bridgeWorkdirField.fail(res);
        renderAddGroupSheet();
        return;
      }
      flow.bridgePreview = res;
      flow.publicAck = false;   // a new preview is ticked anew
      flow.expandedFiles = {};
      flow.step = "bridge-preview";
      bridgeWorkdirField.clear();   // the folder was taken now
      setBoxMessage(bridgePreviewErrorEl, "");
      setBoxMessage(bridgePushProgressEl, "");
      renderBridgePreviewContent();
      renderAddGroupSheet();
      resetSheetBodyScroll(addGroupSheetEl);
    });
  }

  function confirmBridgePush() {
    var flow = state.addFlow;
    if (flow.busy || !flow.bridgePreview) return;
    var publicOk = Boolean(flow.publicAck);
    if (flow.bridgePreview.public_ack && !publicOk) return;
    var link = flow.link || flow.bridgePreview.key;
    var previewHash = flow.bridgePreview.preview_hash;
    var workdir = bridgeWorkdirEl.value.trim() || null;

    flow.busy = true;
    setBoxMessage(bridgePreviewErrorEl, "");
    var subgroup = flow.subgroup ? flow.bridgePreview.group : null;
    sayBox(bridgePushProgressEl, subgroup ? "groupadmin.subgroup_pushing_progress" : "groupadmin.pushing_bridge_progress");
    renderAddGroupSheet();

    var asked = subgroup
      ? window.DotBridgeData.createSubgroupConfirm(link, subgroup, previewHash, true, workdir, publicOk)
      : window.DotBridgeData.createBridgeConfirm(link, previewHash, true, workdir, publicOk);
    asked.then(function (res) {
      flow.busy = false;
      setBoxMessage(bridgePushProgressEl, "");
      if (!res || res.ok === false) {
        bridgeWorkdirField.fail(res, null, bridgePreviewErrorEl);
        renderAddGroupSheet();
        return;
      }
      var newKey = res.key || flow.bridgePreview.key || link;
      // The name the group goes by from now on (the backend's label: its GROUP.md, reviewed as the creator's own).
      var newLabel = res.label || newKey.split("/").pop() || newKey;
      if (res.project_folder && newKey) {
        state.projectFoldersByGroup[newKey] = res.project_folder;
      }
      if (!res.project_folder) {
        closeAllSheets(true);
        selectAndOpenNewGroup(newKey, newLabel);
        return;
      }
      flow.doneGroup = newKey;
      flow.doneLabel = newLabel;
      flow.doneFolder = res.project_folder;
      flow.step = "done";
      showToast((subgroup ? T("groupadmin.subgroup_created_toast") : DF("created")) + " · " + newLabel);
      renderAddGroupSheet();
      resetSheetBodyScroll(addGroupSheetEl);
      refresh();
    });
  }

  /* ====== 邀请成员面板 ====== */

  function extractAddedMemberRow(contractsText, login) {
    var lines = String(contractsText || "").split(/\r?\n/);
    var lowLogin = String(login || "").toLowerCase();
    for (var i = lines.length - 1; i >= 0; i -= 1) {
      var trimmed = lines[i].trim();
      if (trimmed.indexOf("|") !== 0) continue;
      var cols = trimmed.split("|").map(function (c) { return c.trim(); }).filter(Boolean);
      if (cols.length && cols[0].toLowerCase() === lowLogin) {
        return trimmed;
      }
    }
    for (var j = lines.length - 1; j >= 0; j -= 1) {
      var fallback = lines[j].trim();
      if (fallback.indexOf("|") === 0 && fallback.indexOf("---") === -1) {
        return fallback;
      }
    }
    return "| " + login + " | " + ROSTER_NOT_JOINED + " |";
  }

  function renderInviteSheet() {
    var flow = state.inviteFlow;
    var busy = flow.busy;
    var isPreview = flow.step === "preview";

    inviteStepFormEl.classList.toggle("is-hidden-el", isPreview);
    inviteStepPreviewEl.classList.toggle("is-hidden-el", !isPreview);
    inviteBackBtnEl.classList.remove("is-hidden-el");
    inviteBackBtnEl.disabled = busy;
    inviteCloseBtnEl.disabled = busy;
    inviteLoginInputEl.disabled = busy;

    var inviteSubText = flow.label || flow.group || "";
    inviteTitleEl.textContent = T(isPreview ? "groupadmin.invite_preview_title" : "groupadmin.invite_title");
    inviteSubEl.textContent = inviteSubText;
    inviteSubEl.title = inviteSubText;

    inviteSecondaryBtnEl.textContent = T(isPreview ? "groupadmin.back_edit_btn" : "common.cancel");
    inviteSecondaryBtnEl.disabled = busy;
    invitePrimaryBtnEl.textContent = isPreview
      ? T("groupadmin.send_invite_btn")  // while it sends, the line above the button says so
      : T(busy ? "groupadmin.preparing_preview_btn" : "groupadmin.preview_btn");
    if (isPreview) invitePrimaryBtnEl.removeAttribute("data-widest");
    else keepWidth(invitePrimaryBtnEl, [T("groupadmin.preparing_preview_btn"), T("groupadmin.preview_btn")]);
    invitePrimaryBtnEl.disabled = busy;
  }

  function openInviteSheet(groupObj, instant) {
    if (!groupObj || !groupObj.group) return;
    if (groupObj.readonly) {
      showToast(readonlyReasonText(groupObj.readonly_reason) || T("groupadmin.invite_readonly_toast"));
      return;
    }
    state.inviteFlow = {
      open: true,
      step: "form",
      group: groupObj.group,
      label: groupObj.label || groupObj.group,
      preview: null,
      fileExpanded: false,
      expandedFiles: {},
      busy: false
    };
    inviteLoginInputEl.value = "";
    setBoxMessage(inviteFormErrorEl, "");
    setBoxMessage(inviteFormNoteEl, "");
    setBoxMessage(invitePreviewErrorEl, "");
    setBoxMessage(invitePushProgressEl, "");
    renderInviteSheet();
    showDrawerSheet(inviteSheetEl, Boolean(instant));
    requestAnimationFrame(function () {
      focusWithoutScroll(inviteLoginInputEl);
    });
  }

  function requestInvitePreview() {
    var flow = state.inviteFlow;
    if (flow.busy || !flow.group) return;
    var login = inviteLoginInputEl.value.trim();
    if (!login) {
      sayBox(inviteFormErrorEl, "groupadmin.enter_login_error");
      focusWithoutScroll(inviteLoginInputEl);
      return;
    }
    flow.busy = true;
    setBoxMessage(inviteFormErrorEl, "");
    setBoxMessage(inviteFormNoteEl, "");
    renderInviteSheet();

    // After a reload for a language switch that is still out (the user went back to the form meanwhile).
    Promise.resolve(flow.reload).then(function () {
      return askInPageLanguage(function () { return window.DotBridgeData.invitePreview(flow.group, login); },
        function () { return flow.open; });
    }).then(function (res) {
      flow.busy = false;
      if (!res || res.ok === false) {
        sayBox(inviteFormErrorEl, function () { return joinError(res, "groupadmin.invite_preview_failed"); });
        renderInviteSheet();
        return;
      }
      if (res.code === "collaborator") {
        // They can read the repository already: they join the group themselves (in the backend's language).
        setBoxMessage(inviteFormNoteEl, res.message || "");
        renderInviteSheet();
        return;
      }
      flow.preview = res;
      flow.step = "preview";
      flow.fileExpanded = false;
      flow.expandedFiles = {};
      setBoxMessage(invitePreviewErrorEl, "");
      setBoxMessage(invitePushProgressEl, "");
      renderInvitePreviewContent();
      renderInviteSheet();
      resetSheetBodyScroll(inviteSheetEl);
    });
  }

  // The invite preview from state.inviteFlow.preview: drawn when it arrives and again on a language switch.
  function renderInvitePreviewContent() {
    var flow = state.inviteFlow;
    var res = flow.preview;
    if (!res) return;
    var login = inviteLoginInputEl.value.trim();

    var filesObj = (res.files && typeof res.files === "object") ? res.files : {};
    var fileKeys = Object.keys(filesObj).sort();
    var hasFiles = fileKeys.length > 0;

    var ownerTypeText = "";
    if (res.owner_type === "Organization") {
      ownerTypeText = T("groupadmin.owner_org");
    } else if (res.owner_type === "User") {
      ownerTypeText = T("groupadmin.owner_user");
    } else if (typeof res.owner_type === "string" && res.owner_type.trim()) {
      ownerTypeText = res.owner_type.trim();
    }

    var metaRows = [
      { label: T("groupadmin.meta_group"), value: res.key || flow.group },
      { label: T("groupadmin.meta_invite_login"), value: res.login || login }
    ];
    if (ownerTypeText) {
      metaRows.push({ label: T("groupadmin.meta_repo_type"), value: ownerTypeText });
    }
    if (hasFiles && res.branch) {
      metaRows.push({ label: T("groupadmin.meta_branch"), value: res.branch });
    }
    metaRows.push({ label: T("groupadmin.meta_preview_hash"), value: res.preview_hash || "", isHash: true });
    renderPreviewMetaCard(invitePreviewMetaEl, metaRows);

    clearChildren(inviteFullFileEl);
    if (hasFiles) {
      var contractsPath = fileKeys.filter(function (p) { return /(^|\/)contracts\.md$/.test(p); })[0] || fileKeys[0];
      var contractsContent = typeof filesObj[contractsPath] === "string" ? filesObj[contractsPath] : "";
      if (inviteAddedCardEl) {
        if (contractsContent) {
          inviteAddedRowEl.textContent = "+ " + extractAddedMemberRow(contractsContent, res.login || login);
          inviteAddedCardEl.classList.remove("is-hidden-el");
        } else {
          inviteAddedRowEl.textContent = "";
          inviteAddedCardEl.classList.add("is-hidden-el");
        }
      }
      fileKeys.forEach(function (filePath) {
        inviteFullFileEl.appendChild(createFileAccordionItem({
          path: filePath,
          content: typeof filesObj[filePath] === "string" ? filesObj[filePath] : "",
          expanded: Boolean(flow.expandedFiles && flow.expandedFiles[filePath]),
          onToggle: function (isOpen) {
            if (flow.expandedFiles) flow.expandedFiles[filePath] = isOpen;
          }
        }));
      });
      inviteFullFileEl.classList.remove("is-hidden-el");
    } else {
      if (inviteAddedCardEl) {
        inviteAddedCardEl.classList.add("is-hidden-el");
      }
      inviteAddedRowEl.textContent = "";
      inviteFullFileEl.classList.add("is-hidden-el");
    }

    var noteText = "";
    if (typeof res.github_invite_note === "string" && res.github_invite_note.trim()) {
      noteText = res.github_invite_note.trim();
    } else if (typeof res.description === "string" && res.description.trim()) {
      noteText = res.description.trim();
    } else if (typeof res.note === "string" && res.note.trim()) {
      noteText = res.note.trim();
    } else if (hasFiles) {
      noteText = T("groupadmin.invite_push_notice", { repo: res.key || flow.group, file: fileKeys[0] });
    } else {
      noteText = T("groupadmin.invite_github_notice", { login: res.login || login });
    }
    if (res.github_invite_comment) {
      noteText += "\n\n" + T("groupadmin.invite_comment_head") + "\n" + res.github_invite_comment;
    }
    invitePushNoticeEl.textContent = noteText;
  }

  function confirmInvitePush() {
    var flow = state.inviteFlow;
    if (flow.busy || !flow.preview) return;
    var key = flow.group;
    var login = flow.preview.login || inviteLoginInputEl.value.trim();

    flow.busy = true;
    setBoxMessage(invitePreviewErrorEl, "");
    sayBox(invitePushProgressEl, "groupadmin.sending_invite_progress");
    renderInviteSheet();

    // A reload for a language switch finishes first: its answer carries the hash to confirm.
    Promise.resolve(flow.reload).then(function () {
      return window.DotBridgeData.inviteConfirm(key, login, flow.preview.preview_hash, true);
    }).then(function (res) {
      flow.busy = false;
      setBoxMessage(invitePushProgressEl, "");
      if (!res || res.ok === false) {
        sayBox(invitePreviewErrorEl, function () { return joinError(res, "groupadmin.invite_failed"); });
        renderInviteSheet();
        return;
      }
      closeAllSheets(true);
      // The backend's own message if it gives one; its status field (a fixed word) is not shown as a sentence.
      var toastMsg = (res && typeof res.message === "string" && res.message.trim())
        ? res.message.trim()
        : T("groupadmin.invited_toast", { login: login });
      showToast(toastMsg);
      state.lastRenderSig = "";
      refresh();
    });
  }

  /* ====== 群信息（GROUP.md） ====== */

  // What a group is for, as GROUP.md writes it: the wire values (swall/groupinfo.py PURPOSES), each shown in the
  // page's language. Filled again on a language switch, keeping the choice.
  var GROUP_PURPOSES = ["开发", "闲聊", "其他"]; // i18n: wire
  function fillPurposeSelect(selectEl, value) {
    var chosen = value === undefined ? selectEl.value : value;
    clearChildren(selectEl);
    GROUP_PURPOSES.forEach(function (purpose) {
      var option = document.createElement("option");
      option.value = purpose;
      option.textContent = DotBridgeI18n.wire("group_purpose", purpose);
      selectEl.appendChild(option);
    });
    selectEl.value = GROUP_PURPOSES.indexOf(chosen) >= 0 ? chosen : GROUP_PURPOSES[0];
  }

  // The group's own information from its reviewed GROUP.md (drawer_data's info): its name (never the name given on
  // this device, which stays here), what it is for and its project. A member with write access changes it in a
  // preview and a push of that one file, as an invitation is previewed and sent; a read-only group shows it only.
  function renderGroupInfoSheet() {
    var flow = state.groupInfoFlow;
    var busy = flow.busy;
    var isPreview = flow.step === "preview";
    groupInfoStepFormEl.classList.toggle("is-hidden-el", isPreview);
    groupInfoStepPreviewEl.classList.toggle("is-hidden-el", !isPreview);
    groupInfoBackBtnEl.disabled = busy;
    groupInfoCloseBtnEl.disabled = busy;
    groupInfoNameEl.disabled = groupInfoPurposeEl.disabled = groupInfoProjectEl.disabled = busy || flow.readonly;
    groupInfoHintEl.classList.toggle("is-hidden-el", flow.readonly);
    groupInfoReadonlyEl.classList.toggle("is-hidden-el", !flow.readonly);
    groupInfoRenamedEl.classList.toggle("is-hidden-el", !flow.renamed);
    groupInfoTitleEl.textContent = T(isPreview ? "groupadmin.info_preview_title" : "groupadmin.info_title");
    groupInfoSubEl.textContent = flow.label || flow.group || "";
    groupInfoSubEl.title = flow.group || "";
    groupInfoSecondaryBtnEl.textContent = T(isPreview ? "groupadmin.back_edit_btn" : "common.cancel");
    groupInfoSecondaryBtnEl.disabled = busy;
    groupInfoPrimaryBtnEl.textContent = isPreview
      ? T("groupadmin.info_push_btn")  // while it pushes, the line above the button says so
      : T(busy ? "groupadmin.preparing_preview_btn" : "groupadmin.preview_btn");
    if (isPreview) groupInfoPrimaryBtnEl.removeAttribute("data-widest");
    else keepWidth(groupInfoPrimaryBtnEl, [T("groupadmin.preparing_preview_btn"), T("groupadmin.preview_btn")]);
    groupInfoPrimaryBtnEl.disabled = busy || flow.readonly;
  }

  function openGroupInfoSheet(groupObj, instant) {
    if (!groupObj || !groupObj.group) return;
    var info = groupObj.info || {};
    state.groupInfoFlow = {
      open: true,
      step: "form",
      group: groupObj.group,
      label: groupObj.label || groupObj.group,
      readonly: Boolean(groupObj.readonly),
      renamed: Boolean(groupObj.renamed),
      fields: null,
      preview: null,
      expandedFiles: {},
      busy: false
    };
    groupInfoNameEl.value = info.name || groupObj.group_name || "";
    fillPurposeSelect(groupInfoPurposeEl, info.purpose || GROUP_PURPOSES[0]);
    groupInfoProjectEl.value = info.project || "";
    setBoxMessage(groupInfoFormErrorEl, "");
    setBoxMessage(groupInfoPreviewErrorEl, "");
    setBoxMessage(groupInfoPushProgressEl, "");
    renderGroupInfoSheet();
    showDrawerSheet(groupInfoSheetEl, Boolean(instant));
    if (!state.groupInfoFlow.readonly) {
      requestAnimationFrame(function () {
        focusWithoutScroll(groupInfoNameEl);
      });
    }
  }

  function requestGroupInfoPreview() {
    var flow = state.groupInfoFlow;
    if (flow.busy || flow.readonly || !flow.group) return;
    var fields = { name: groupInfoNameEl.value.trim(), purpose: groupInfoPurposeEl.value,
                   project: groupInfoProjectEl.value.trim() };
    flow.busy = true;
    setBoxMessage(groupInfoFormErrorEl, "");
    renderGroupInfoSheet();
    window.DotBridgeData.groupInfoPreview(flow.group, fields.name, fields.purpose, fields.project).then(function (res) {
      flow.busy = false;
      if (state.groupInfoFlow !== flow) return;
      if (!res || res.ok === false) {
        sayBox(groupInfoFormErrorEl, function () { return joinError(res, "groupadmin.info_preview_failed"); });
        renderGroupInfoSheet();
        return;
      }
      flow.fields = fields;
      flow.preview = res;
      flow.step = "preview";
      flow.expandedFiles = {};
      setBoxMessage(groupInfoPreviewErrorEl, "");
      setBoxMessage(groupInfoPushProgressEl, "");
      renderGroupInfoPreviewContent();
      renderGroupInfoSheet();
      resetSheetBodyScroll(groupInfoSheetEl);
    });
  }

  // The preview from state.groupInfoFlow.preview: drawn when it arrives and again on a language switch. GROUP.md is
  // the whole change, so it is open.
  function renderGroupInfoPreviewContent() {
    var flow = state.groupInfoFlow;
    var res = flow.preview;
    if (!res) return;
    var rows = [
      { label: T("groupadmin.meta_group"), value: res.key || flow.group },
      { label: T("groupadmin.info_name_label"), value: res.name || "" },
      { label: T("groupadmin.info_purpose_label"), value: DotBridgeI18n.wire("group_purpose", res.purpose) }
    ];
    if (res.project) rows.push({ label: T("groupadmin.meta_project"), value: res.project });
    if (res.branch) rows.push({ label: T("groupadmin.meta_branch"), value: res.branch });
    rows.push({ label: T("groupadmin.meta_preview_hash"), value: res.preview_hash || "", isHash: true });
    renderPreviewMetaCard(groupInfoPreviewMetaEl, rows);
    var filesObj = (res.files && typeof res.files === "object") ? res.files : {};
    var fileKeys = Object.keys(filesObj).sort();
    clearChildren(groupInfoPreviewFilesEl);
    fileKeys.forEach(function (filePath) {
      groupInfoPreviewFilesEl.appendChild(createFileAccordionItem({
        path: filePath,
        content: typeof filesObj[filePath] === "string" ? filesObj[filePath] : "",
        expanded: flow.expandedFiles[filePath] !== false,
        onToggle: function (isOpen) {
          flow.expandedFiles[filePath] = isOpen;
        }
      }));
    });
    groupInfoPushNoticeEl.textContent = fileKeys.length
      ? T("groupadmin.invite_push_notice", { repo: res.key || flow.group, file: fileKeys[0] }) : "";
  }

  function confirmGroupInfoPush() {
    var flow = state.groupInfoFlow;
    if (flow.busy || !flow.preview || !flow.fields) return;
    var fields = flow.fields;
    flow.busy = true;
    setBoxMessage(groupInfoPreviewErrorEl, "");
    sayBox(groupInfoPushProgressEl, "groupadmin.info_pushing_progress");
    renderGroupInfoSheet();
    window.DotBridgeData.groupInfoConfirm(flow.group, fields.name, fields.purpose, fields.project,
      flow.preview.preview_hash, true).then(function (res) {
      flow.busy = false;
      setBoxMessage(groupInfoPushProgressEl, "");
      if (state.groupInfoFlow !== flow) return;
      if (!res || res.ok === false) {
        sayBox(groupInfoPreviewErrorEl, function () { return joinError(res, "groupadmin.info_failed"); });
        renderGroupInfoSheet();
        return;
      }
      closeAllSheets(true);
      showToast(T("groupadmin.info_pushed_toast"));
      state.lastRenderSig = "";
      refresh();
    });
  }

  function groupInfoBack() {
    var flow = state.groupInfoFlow;
    if (flow.busy) return;
    if (flow.step === "preview") {
      flow.step = "form";
      setBoxMessage(groupInfoPreviewErrorEl, "");
      renderGroupInfoSheet();
    } else {
      closeAllSheets(false);
    }
  }

  /* ====== 退出群二次确认卡 ====== */

  // Without the details there is nothing to confirm: the card offers to load them again in place of leaving.
  function showLeaveRetry(failed) {
    retryLeaveGroupBtnEl.classList.toggle("is-hidden-el", !failed);
    confirmLeaveGroupBtnEl.classList.toggle("is-hidden-el", failed);
  }

  function openLeaveGroupCard(groupObj, instant) {
    if (!groupObj || !groupObj.group) return;
    closeGroupMenu();
    closeAllCards();
    var reqId = ++state.leaveRequest;
    state.leaveTarget = {
      group: groupObj.group,
      label: groupObj.label || groupObj.group,
      previewHash: "",
      localOnly: false
    };
    state.leaveBusy = false;
    state.leaveLoading = true;

    clearChildren(leaveGroupTargetEl);
    var labelEl = document.createElement("div");
    labelEl.className = "leave-group-label";
    labelEl.textContent = state.leaveTarget.label;
    leaveGroupTargetEl.appendChild(labelEl);

    if (state.leaveTarget.label !== state.leaveTarget.group) {
      var keyEl = document.createElement("div");
      keyEl.className = "leave-group-key";
      keyEl.textContent = state.leaveTarget.group;
      leaveGroupTargetEl.appendChild(keyEl);
    }

    sayText(leaveGroupDescEl, "groupadmin.leave_loading");
    leaveGroupDescEl.classList.remove("is-hidden-el");
    setBoxMessage(leaveGroupErrorEl, "");
    confirmLeaveGroupBtnEl.disabled = true;
    sayText(confirmLeaveGroupBtnEl, "groupadmin.leave_title");
    showLeaveRetry(false);
    cancelLeaveGroupBtnEl.disabled = false;
    closeLeaveGroupBtnEl.disabled = false;
    showFloatingCard(leaveGroupCardEl, Boolean(instant));

    askInPageLanguage(function () { return window.DotBridgeData.leaveGroupPreview(groupObj.group); }, function () {
      return reqId === state.leaveRequest && Boolean(state.leaveTarget);
    }).then(function (res) {
      if (reqId !== state.leaveRequest || !state.leaveTarget) return;
      state.leaveLoading = false;
      if (!res || res.ok === false) {
        leaveGroupDescEl.textContent = "";
        leaveGroupDescEl.classList.add("is-hidden-el");
        sayBox(leaveGroupErrorEl, function () { return joinError(res, "groupadmin.leave_preview_failed"); });
        confirmLeaveGroupBtnEl.disabled = true;
        showLeaveRetry(true);
        return;
      }
      var previewHash = typeof res.preview_hash === "string" ? res.preview_hash : "";
      var localOnly = Boolean(res.local_only);
      state.leaveTarget.previewHash = previewHash;
      state.leaveTarget.localOnly = localOnly;
      var description = (typeof res.description === "string" && res.description.trim()) ? res.description.trim() : "";
      sayText(leaveGroupDescEl, function () {
        return description || T(localOnly ? "groupadmin.leave_local_only_desc" : "groupadmin.leave_desc");
      });
      leaveGroupDescEl.classList.remove("is-hidden-el");
      confirmLeaveGroupBtnEl.disabled = !previewHash;
      if (!previewHash) {
        sayBox(leaveGroupErrorEl, "groupadmin.leave_missing_hash");
      }
    });
  }

  /* ====== 静音 / 解除静音卡 ====== */

  // Without the preview there is nothing to confirm: the card offers to load it again in place of pushing.
  function showMuteRetry(failed) {
    retryMuteGroupBtnEl.classList.toggle("is-hidden-el", !failed);
    confirmMuteGroupBtnEl.classList.toggle("is-hidden-el", failed);
  }

  // The card's lines (the backend's, in the page's language) and the change to push, folded as a new bridge's files.
  function applyMutePreview(target, res) {
    target.previewHash = typeof res.preview_hash === "string" ? res.preview_hash : "";
    clearChildren(muteGroupLinesEl);
    (Array.isArray(res.lines) ? res.lines : []).forEach(function (line) {
      var p = document.createElement("p");
      p.className = "remark-desc";
      p.textContent = String(line);
      muteGroupLinesEl.appendChild(p);
    });
    if (!target.on && target.platform === null && typeof res.platform === "string") {
      target.platform = res.platform;
      muteGroupPlatformEl.value = res.platform;
    }
    muteGroupPlatformRowEl.classList.toggle("is-hidden-el", target.on);
    clearChildren(muteGroupFilesEl);
    var files = res.files && typeof res.files === "object" ? Object.keys(res.files) : [];
    if (files.length && (res.row_before || res.row_after)) {
      muteGroupFilesEl.appendChild(createFileAccordionItem({
        path: T("groupadmin.mute_changes") + " · " + files[0],
        content: "- " + (res.row_before || "") + "\n+ " + (res.row_after || ""),
        tag: getUtf8ByteLength(String(res.files[files[0]] || "")) + " B",   // the file pushed, not these lines
        expanded: Boolean(target.filesOpen),
        onToggle: function (isOpen) { target.filesOpen = isOpen; }
      }));
    }
    confirmMuteGroupBtnEl.disabled = !target.previewHash;
    showMuteRetry(false);
  }

  function askMutePreview(target, platform) {
    return askInPageLanguage(function () {
      return window.DotBridgeData.mutePreview(target.group, target.on, target.on ? null : platform);
    }, function () { return state.muteTarget === target; });
  }

  function openMuteCard(groupObj, instant) {
    if (!groupObj || !groupObj.group) return;
    closeGroupMenu();
    closeAllCards();
    var reqId = ++state.muteRequest;
    var target = {
      group: groupObj.group,
      label: groupObj.label || groupObj.group,
      on: groupObj.muted !== true,
      previewHash: "",
      platform: null,
      filesOpen: false
    };
    state.muteTarget = target;
    state.muteBusy = false;
    state.muteLoading = true;
    sayText(muteGroupTitleEl, target.on ? "groupadmin.mute_title" : "groupadmin.unmute_title");
    clearChildren(muteGroupTargetEl);
    var labelEl = document.createElement("div");
    labelEl.className = "leave-group-label";
    labelEl.textContent = target.label;
    muteGroupTargetEl.appendChild(labelEl);
    if (target.label !== target.group) {
      var keyEl = document.createElement("div");
      keyEl.className = "leave-group-key";
      keyEl.textContent = target.group;
      muteGroupTargetEl.appendChild(keyEl);
    }
    clearChildren(muteGroupLinesEl);
    var loading = document.createElement("p");
    loading.className = "remark-desc";
    muteGroupLinesEl.appendChild(loading);
    sayText(loading, "groupadmin.mute_loading");
    muteGroupPlatformEl.value = "";
    muteGroupPlatformRowEl.classList.add("is-hidden-el");
    clearChildren(muteGroupFilesEl);
    setBoxMessage(muteGroupErrorEl, "");
    confirmMuteGroupBtnEl.disabled = true;
    sayText(confirmMuteGroupBtnEl, target.on ? "groupadmin.mute_title" : "groupadmin.unmute_title");
    showMuteRetry(false);
    cancelMuteGroupBtnEl.disabled = false;
    closeMuteGroupBtnEl.disabled = false;
    showFloatingCard(muteGroupCardEl, Boolean(instant));

    askMutePreview(target, null).then(function (res) {
      if (reqId !== state.muteRequest || state.muteTarget !== target) return;
      state.muteLoading = false;
      if (!res || res.ok === false) {
        clearChildren(muteGroupLinesEl);
        sayBox(muteGroupErrorEl, function () { return joinError(res, "groupadmin.mute_preview_failed"); });
        confirmMuteGroupBtnEl.disabled = true;
        showMuteRetry(true);
        return;
      }
      applyMutePreview(target, res);
    });
  }

  function confirmMute() {
    var target = state.muteTarget;
    if (state.muteBusy || state.muteLoading || !target || !target.previewHash) return;
    state.muteBusy = true;
    setBoxMessage(muteGroupErrorEl, "");
    confirmMuteGroupBtnEl.disabled = true;
    sayText(confirmMuteGroupBtnEl, "groupadmin.muting_btn");
    cancelMuteGroupBtnEl.disabled = true;
    closeMuteGroupBtnEl.disabled = true;
    var typed = target.on ? null : muteGroupPlatformEl.value.trim();

    // A reload for a language switch finishes first. A platform typed since the preview is previewed again, and
    // that is what is pushed.
    Promise.resolve(target.reload).then(function () {
      if (target.on || typed === target.platform) return { ok: true, preview_hash: target.previewHash };
      return askMutePreview(target, typed).then(function (res) {
        if (res && res.ok !== false) target.platform = typed;
        return res;
      });
    }).then(function (res) {
      if (!res || res.ok === false) return res;
      return window.DotBridgeData.muteConfirm(target.group, target.on, res.preview_hash, typed, true);
    }).then(function (res) {
      state.muteBusy = false;
      if (state.muteTarget !== target) return;
      if (!res || res.ok === false) {
        confirmMuteGroupBtnEl.disabled = false;
        sayText(confirmMuteGroupBtnEl, target.on ? "groupadmin.mute_title" : "groupadmin.unmute_title");
        cancelMuteGroupBtnEl.disabled = false;
        closeMuteGroupBtnEl.disabled = false;
        sayBox(muteGroupErrorEl, function () { return joinError(res, "groupadmin.mute_failed"); });
        return;
      }
      closeAllCards();
      showToast(T(target.on ? "shell.mute_pushed_toast" : "shell.unmute_pushed_toast", { group: target.label }));
      state.lastRenderSig = "";
      refresh();
    });
  }

  // A language switch asks for the card's lines again and draws them in place; what was typed stays.
  function reloadMutePreview() {
    var target = state.muteTarget;
    if (!target || state.muteBusy || state.muteLoading || target.reload || !target.previewHash) return;
    target.reload = askMutePreview(target, target.platform).catch(function () { return null; }).then(function (res) {
      target.reload = null;
      if (state.muteTarget !== target || !res || res.ok === false) return;
      applyMutePreview(target, res);
    });
  }

  /* ====== 自动交给 AI：一个群的开关与信任的人 ====== */

  // Why nothing can go by itself from this group now (client_auto_handoff's why; paused is its own field), and the
  // button where a press helps: to the working folder card, to link a folder or to turn on the hooks that take
  // handoffs in.
  var AUTO_WHY = {
    paused: { says: "shell.auto_why_paused" },
    no_workspace: { says: "shell.auto_why_no_workspace", button: "handoff.link_btn" },
    hooks_off: { says: "shell.auto_why_hooks_off", button: "shell.auto_hooks_btn" },
    no_analysis: { says: "shell.auto_why_no_analysis" },
    not_github: { says: "shell.auto_why_not_github" },
    muted: { says: "shell.auto_why_muted" },
    group_alert: { says: "shell.auto_why_group_alert" },
    no_session: { says: "shell.auto_why_no_session" }
  };

  // It opens once the backend has said how the group stands, so that nothing comes into it later.
  function openAutoDialog(groupObj) {
    closeGroupMenu();
    closeAllCards();
    var alone = nothingElseOpened();
    askAuto(groupObj.group).then(function (res) {
      if (!alone()) return;
      if (res.ok === false) showToast(joinError(res, "shell.auto_load_failed"));
      else showAutoDialog(groupObj, res);
    });
  }

  function askAuto(group) {
    return Promise.resolve().then(function () {
      return window.DotBridgeData.autoHandoff(group);
    }).catch(function () { return null; }).then(function (res) { return res || { ok: false }; });
  }

  // The group's switch and the people it trusts. Every press is saved at once, one call at a time: what is pressed
  // while one is out shows and goes with the next. One that fails goes back to what was saved, and why is said.
  // Nothing in the dialog moves: what is said beside the list and under it keeps its place unseen when it no longer
  // holds. The people stay to be ticked while the switch is off, in grey.
  function showAutoDialog(groupObj, saved) {
    var group = groupObj.group;
    var label = groupObj.label || group;
    var on = false;
    var trusted = [];
    var saving = false;
    var pressed = false;   // something was pressed since the call that is out was made
    var asks = 0;

    function part(tag, className, key) {
      var el = document.createElement(tag);
      el.className = className;
      return key ? setKeyText(el, key) : el;
    }
    function add(parent, children) {
      children.forEach(function (el) { parent.appendChild(el); });
      return parent;
    }

    var switchEl = part("button", "switch-btn");
    switchEl.type = "button";
    switchEl.setAttribute("role", "switch");
    setKeyAttr(switchEl, "aria-label", "shell.auto_title");
    switchEl.appendChild(part("span", "switch-knob"));
    var hintEl = part("span", "setting-sub auto-none-ticked", "shell.auto_none_ticked");
    var listEl = part("div", "auto-people-list");
    var peopleEl = add(part("div", "auto-people"), [
      add(part("div", "auto-people-head"), [part("span", "setting-label", "shell.auto_people"), hintEl]), listEl]);
    peopleEl.setAttribute("role", "group");
    setKeyAttr(peopleEl, "aria-label", "shell.auto_people");
    var whyTextEl = part("div", "device-dialog-hint");
    var whyBtn = part("button", "btn-soft");
    whyBtn.type = "button";
    var whyEl = add(part("div", "auto-why"), [whyTextEl, whyBtn]);

    function people() {
      return (Array.isArray(saved.members) ? saved.members : []).filter(function (m) { return m && m.name; });
    }

    function take(res) {
      saved = res;
      on = res.on === true;
      trusted = people().filter(function (m) { return m.trusted === true; }).map(function (m) { return m.name; });
    }

    function personRow(name) {
      var box = part("input", "sheet-checkbox");
      box.type = "checkbox";
      box.value = name;
      box.addEventListener("change", function () {
        trusted = trusted.filter(function (n) { return n !== name; }).concat(box.checked ? [name] : []);
        press();
      });
      var nameEl = part("span", "auto-person-name");
      nameEl.textContent = name;
      nameEl.title = name;
      return add(part("label", "auto-person"), [box, nameEl]);
    }

    var listed = null;
    function paint() {
      switchEl.classList.toggle("is-on", on);
      switchEl.setAttribute("aria-checked", on ? "true" : "false");
      peopleEl.classList.toggle("is-off", !on);
      var names = people().map(function (m) { return m.name; });
      hintEl.classList.toggle("is-unseen", !on || !names.length || trusted.length > 0);
      if (listed !== names.join("\n")) {
        listed = names.join("\n");
        clearChildren(listEl);
        add(listEl, names.length ? names.map(personRow) : [part("div", "setting-sub", "shell.auto_nobody")]);
      }
      listEl.querySelectorAll("input").forEach(function (box) { box.checked = trusted.indexOf(box.value) !== -1; });
      var why = AUTO_WHY[saved.paused === true ? "paused" : saved.ready === true ? "" : saved.why];
      whyEl.classList.toggle("is-unseen", !why);
      if (!why) return;
      setKeyText(whyTextEl, why.says);
      whyBtn.classList.toggle("is-hidden-el", !why.button);
      if (why.button) setKeyText(whyBtn, why.button);
    }

    function press() {
      asks += 1;   // an answer asked for before this press is out of date
      paint();
      if (saving) pressed = true;
      else save();
    }

    function save() {
      saving = true;
      pressed = false;
      Promise.resolve().then(function () {
        return window.DotBridgeData.setAutoHandoff(group, on, trusted.slice());
      }).catch(function () { return null; }).then(function (res) {
        var failed = !res || res.ok === false;
        if (!failed && pressed) {
          saved = res;
          save();
          return;
        }
        saving = false;
        take(failed ? saved : res);
        paint();
        if (failed) showToast(joinError(res, "shell.auto_save_failed"));
        else refresh();
      });
    }

    switchEl.addEventListener("click", function () {
      on = !on;
      press();
    });
    whyBtn.addEventListener("click", function () {
      promptLinkProjectFolder(group, label, whyBtn, true);
    });

    take(saved);
    paint();
    var modal = openDrawerDialog({
      hideConfirm: true,
      extraClass: "auto-dialog",
      onClose: function () { state.autoDialog = null; },
      build: function (body, api) {
        setKeyText(api.cancelBtn, "common.close");
        setKeyAttr(api.dialog.querySelector(".icon-close"), "aria-label", "common.close");
        var nameEl = part("bdi", "auto-dialog-group setting-sub");
        nameEl.textContent = label;
        nameEl.title = label;
        add(api.dialog.querySelector(".device-modal-title"), [part("span", "", "shell.auto_title"), nameEl]);
        add(body, [
          part("div", "device-dialog-hint", "shell.auto_desc"),
          add(part("div", "setting-toggle-row"), [part("span", "setting-label", "shell.auto_title"), switchEl]),
          peopleEl,
          add(part("div", "auto-notes"), [part("div", "setting-sub", "shell.auto_note_risk"),
            part("div", "setting-sub", "shell.auto_note_session")]),
          whyEl
        ]);
      }
    });
    state.autoDialog = function () {
      if (state.data && !state.data.load_failed && !findGroupByKey(group)) {   // left meanwhile
        modal.close();
        return;
      }
      if (saving) return;
      var ask = ++asks;
      askAuto(group).then(function (res) {
        if (ask !== asks || saving || !modal.isOpen() || res.ok === false) return;
        take(res);
        paint();
      });
    };
  }

  // Back from another window, where a session may have been opened or closed.
  window.addEventListener("focus", function () {
    if (state.autoDialog) state.autoDialog();
  });

  function confirmLeaveGroup() {
    if (state.leaveBusy || state.leaveLoading || !state.leaveTarget || !state.leaveTarget.previewHash) return;
    var target = state.leaveTarget;
    state.leaveBusy = true;
    setBoxMessage(leaveGroupErrorEl, "");
    confirmLeaveGroupBtnEl.disabled = true;
    sayText(confirmLeaveGroupBtnEl, "groupadmin.leaving_btn");
    cancelLeaveGroupBtnEl.disabled = true;
    closeLeaveGroupBtnEl.disabled = true;

    // A reload for a language switch finishes first: its answer carries the hash to confirm.
    Promise.resolve(target.reload).then(function () {
      return window.DotBridgeData.leaveGroupConfirm(target.group, target.previewHash, true);
    }).then(function (res) {
      state.leaveBusy = false;
      if (!res || res.ok === false) {
        confirmLeaveGroupBtnEl.disabled = false;
        sayText(confirmLeaveGroupBtnEl, "groupadmin.leave_title");
        cancelLeaveGroupBtnEl.disabled = false;
        closeLeaveGroupBtnEl.disabled = false;
        sayBox(leaveGroupErrorEl, function () { return joinError(res, "groupadmin.leave_failed"); });
        return;
      }
      closeAllCards();
      state.lastRenderSig = "";
      refresh();
    });
  }

  // The previews of a leave and of an invitation carry sentences the backend wrote in the language of the
  // request (the leave description, the invitation note): a switch asks for them again and draws them in
  // place. The step, what was typed and the files opened stay; a request that fails keeps what is shown. The
  // request is kept as .reload while it is out: one at a time, and a confirmation waits for it.
  function reloadLeavePreview() {
    var target = state.leaveTarget;
    if (!target || state.leaveBusy || state.leaveLoading || target.reload || !target.previewHash) return;
    target.reload = askInPageLanguage(function () { return window.DotBridgeData.leaveGroupPreview(target.group); },
      function () { return state.leaveTarget === target; }).catch(function () { return null; }).then(function (res) {
      target.reload = null;
      if (state.leaveTarget !== target) return;
      if (!res || res.ok === false || typeof res.preview_hash !== "string" || !res.preview_hash) return;
      target.previewHash = res.preview_hash;
      target.localOnly = Boolean(res.local_only);
      var description = (typeof res.description === "string" && res.description.trim()) ? res.description.trim() : "";
      sayText(leaveGroupDescEl, function () {
        return description || T(target.localOnly ? "groupadmin.leave_local_only_desc" : "groupadmin.leave_desc");
      });
    });
  }

  function reloadInvitePreview() {
    var flow = state.inviteFlow;
    if (!flow.open || flow.busy || flow.reload || flow.step !== "preview" || !flow.preview) return;
    var login = flow.preview.login || inviteLoginInputEl.value.trim();
    var wanted = function () { return flow.open && flow.step === "preview"; };
    flow.reload = askInPageLanguage(function () { return window.DotBridgeData.invitePreview(flow.group, login); },
      wanted).catch(function () { return null; }).then(function (res) {
      flow.reload = null;
      if (!wanted() || !res || res.ok === false) return;
      flow.preview = res;
      renderInvitePreviewContent();
    });
  }

  // A language switch: text kept as keys is written again; panels drawn from state are drawn again. Input, the
  // files opened in a preview and requests in flight stay as they are.
  DotBridgeI18n.onChange(function () {
    resayPanelTexts();
    reloadLeavePreview();
    reloadMutePreview();
    if (state.addFlow.open) {
      renderAddGroupSheet();
      if (state.addFlow.step === "bridge-preview" && state.addFlow.bridgePreview) renderBridgePreviewContent();
    }
    if (state.inviteFlow.open) {
      renderInviteSheet();
      if (state.inviteFlow.step === "preview" && state.inviteFlow.preview) renderInvitePreviewContent();
      reloadInvitePreview();
    }
    fillPurposeSelect(bridgeGroupPurposeEl);   // the choices in the new language, the one chosen kept
    if (state.groupInfoFlow.open) {
      fillPurposeSelect(groupInfoPurposeEl);
      renderGroupInfoSheet();
      if (state.groupInfoFlow.step === "preview" && state.groupInfoFlow.preview) renderGroupInfoPreviewContent();
    }
  });

  /* ====== 工作目录卡片 ====== */

  // A group's working folder, also after joining: the field has the folder linked now, so there is nothing to fill in;
  // another one goes into it with the system's folder picker or typed, then Link; Unlink while one is linked. With
  // none linked and a single one found on this device, that one is in the field: Link is still the user's to press.
  // Only this device's files change, so a read-only group has it too. Done, the card shows the new state in place and
  // says nothing more; a failure is said under the field and what was typed stays. Nothing in the card moves: the
  // buttons keep their words while a call is out, and Unlink keeps its place when there is nothing to unlink.
  function syncWorkdirButtons() {
    var target = state.workdirTarget;
    var busy = workdirField.sync(state.workdirBusy, target && target.workdir);
    var linked = Boolean(target && target.workdir);
    var folder = workdirInputEl.value.trim();
    workdirInputEl.readOnly = busy;
    workdirLinkBtnEl.disabled = busy || !folder || (linked && folder === target.workdir);
    sayWorkdirNow(target, folder);
    var canUnlink = linked && !target.legacy;
    workdirUnlinkBtnEl.disabled = busy || !canUnlink;
    workdirUnlinkBtnEl.classList.toggle("is-unoffered", !canUnlink);
    workdirHooksEl.disabled = busy;
    // The hooks for running sessions are for the folder linked: no tick before there is one. As the handoff dialog's,
    // it turns the reminder on too.
    workdirRunningEl.disabled = busy || !linked;
    workdirCardEl.setAttribute("aria-busy", busy ? "true" : "false");
  }

  // The line over the field says whether the folder in it is linked; with another one in it, which one still is.
  // Written only when it changes: it is read out.
  function sayWorkdirNow(target, folder) {
    var linked = target ? target.workdir : null;
    var other = linked && folder !== linked ? linked : null;
    workdirNowEl.classList.toggle("is-none", !linked);
    workdirNowEl.classList.toggle("is-path", Boolean(other));
    workdirNowEl.title = linked || "";
    var words = function () { return other || T(linked ? "groupadmin.workdir_linked" : "groupadmin.workdir_none"); };
    if (workdirNowEl.textContent !== words()) sayText(workdirNowEl, words);
  }

  // The card puts a folder into the field itself: the linked one, or the one found. While it is still there the user
  // has not chosen another (syncWorkdirCard).
  function fillWorkdir(folder) {
    state.workdirTarget.filled = folder || "";
    workdirField.set(folder || "");
  }

  // The card's field (workdir_field.js, as the sheets' and the setup wizard's). A folder chosen goes into the field;
  // Link still has to be pressed. The picker opens at the folder in the field, else at the linked one; one that
  // answers after its card was closed goes nowhere.
  function unsayWorkdir() {
    setBoxMessage(workdirErrorEl, "");
    syncWorkdirButtons();
  }
  var workdirField = window.DotBridgeWorkdirField.attach({
    input: workdirInputEl,
    choose: workdirChooseBtnEl,
    found: workdirFoundEl,
    owner: function () { return state.workdirTarget; },
    draw: syncWorkdirButtons,
    pick: function (start) { return window.DotBridgeData.chooseWorkdir(start); },
    start: function () { return state.workdirTarget && state.workdirTarget.workdir; },
    typed: unsayWorkdir,
    picked: function () {
      unsayWorkdir();
      focusWorkdirNext();
    },
    say: showWorkdirFailure
  });

  function renderWorkdirCard() {
    var target = state.workdirTarget;
    if (!target) return;
    workdirHooksEl.checked = Boolean(target.hooks);
    workdirRunningEl.checked = Boolean(target.running);
    document.getElementById("workdir-running-desc").classList.toggle("is-hidden-el", !target.runningTold);
    syncWorkdirButtons();
  }

  // The folders found on this device are asked for first and the card opens with them, so no row comes in under
  // the field while it is open (the card is centred: everything in it would move). They are no more than a few
  // folders read, about a second at most; if they cannot be had, the card opens without them. Closed, or something
  // else opened meanwhile (a dialog too, whoever opened it), the card does not come. handover is for the group's
  // folder card, which asked and stays until then: told whether the card still comes, it says whether it does
  // (not if the folder card was closed meanwhile) and goes, in the same turn as the card comes. offerRunning: the card
  // is opened to turn on the hooks for running sessions, so their tick has the focus.
  function openWorkdirCard(groupObj, instant, handover, offerRunning) {
    if (!groupObj || !groupObj.group) return;
    closeGroupMenu();
    closeAllCards();
    var alone = nothingElseOpened();
    Promise.resolve().then(function () {
      return window.DotBridgeData.workdirCandidates(groupObj.group);
    }).catch(function () {
      return null;
    }).then(function (res) {
      var still = alone();
      if (handover) still = handover(still);
      var ok = res && res.ok !== false;
      if (still) {
        showWorkdirCard(groupObj, ok ? res.candidates : null, instant, ok ? res.session_hooks : null,
                        ok && res.running_hooks === true, offerRunning === true);
      }
    });
  }

  // For what opens once its answer is here: a question to ask then, whether nothing else was opened or closed meanwhile.
  function nothingElseOpened() {
    var asked = state.workdirAsk;
    var dialogs = dialogsOnScreen();
    return function () {
      return asked === state.workdirAsk && dialogsOnScreen().every(function (el) { return dialogs.indexOf(el) !== -1; });
    };
  }

  // What is modal on the page: the sidebar's dialogs (those of a device and of the handoff are the same kind), the
  // update dialogs and their questions, the question on closing.
  function dialogsOnScreen() {
    return Array.prototype.slice.call(document.querySelectorAll(
      ".device-modal-backdrop, .upgrade-modal-backdrop.is-open, .upgrade-confirm-backdrop.is-open"));
  }

  // hooks: the reminder's tick as the backend has it (the hook in the linked folder now; with none linked, whether
  // linking adds it: when Claude is the analysis backend). Not known (the call failed): not ticked, so that nothing
  // is written into the folder unless the user ticks it. running: the linked folder has the hooks for running
  // sessions. Where it has none, the card says under their tick what that writes, and goes on saying it once it is
  // ticked (runningTold), so nothing moves. offerRunning: the card is there to turn them on. A group linked the old
  // way (legacy: the folder is its own clone, legacy_hook_folder) has the ticks of that folder and nothing to unlink.
  function showWorkdirCard(groupObj, found, instant, hooks, running, offerRunning) {
    var fresh = findGroupByKey(groupObj.group) || groupObj;
    state.workdirTarget = {
      group: fresh.group,
      label: fresh.label || fresh.group,
      workdir: fresh.workdir || fresh.legacy_hook_folder || null,
      legacy: Boolean(!fresh.workdir && fresh.legacy_hook_folder),
      hooks: hooks === true,
      running: Boolean(running),
      runningTold: !running,
      own: false
    };
    state.workdirBusy = false;

    clearChildren(workdirTargetEl);
    var labelEl = document.createElement("div");
    labelEl.className = "leave-group-label";
    labelEl.textContent = state.workdirTarget.label;
    workdirTargetEl.appendChild(labelEl);
    if (state.workdirTarget.label !== state.workdirTarget.group) {
      var keyEl = document.createElement("div");
      keyEl.className = "leave-group-key";
      keyEl.textContent = state.workdirTarget.group;
      workdirTargetEl.appendChild(keyEl);
    }

    sayWorkdirRule(worksAnywhere(state.workdirTarget.group), workdirInputEl);
    var paths = workdirField.showFound(found);
    fillWorkdir(state.workdirTarget.workdir || (paths.length === 1 ? paths[0] : ""));
    setBoxMessage(workdirErrorEl, "");
    renderWorkdirCard();
    showFloatingCard(workdirCardEl, Boolean(instant));
    // Opened to turn that tick on, with the folder there already: the tick is what is next.
    focusWithoutScroll(offerRunning && !workdirRunningEl.disabled ? workdirRunningEl : workdirInputEl);
  }

  // After a folder went into the field, Link takes the focus; in a card too short to show it (a short window, many
  // folders found) the field does, where Enter links too. Neither in sight: the focus stays. Nothing scrolls.
  function focusWorkdirNext() {
    var box = workdirCardEl.getBoundingClientRect();
    var next = [workdirLinkBtnEl, workdirInputEl].filter(function (el) {
      var r = el.getBoundingClientRect();
      return r.top >= box.top && r.bottom <= box.bottom;
    })[0];
    if (next) focusWithoutScroll(next);
  }

  // A refresh: until the card has changed the folder itself, it follows a change made elsewhere (the command line,
  // another window). A snapshot asked for before the card's own call came back would show the old folder again.
  // The card closes when the group is gone.
  function syncWorkdirCard() {
    var target = state.workdirTarget;
    if (!target || state.workdirBusy || workdirField.picking() || target.own) return;
    if (!state.data || state.data.load_failed) return;
    var fresh = findGroupByKey(target.group);
    if (!fresh) {
      closeAllCards();
      return;
    }
    var workdir = fresh.workdir || fresh.legacy_hook_folder || null;
    var legacy = Boolean(!fresh.workdir && fresh.legacy_hook_folder);
    if (workdir === target.workdir && legacy === target.legacy) return;
    target.workdir = workdir;
    target.legacy = legacy;
    if (workdirInputEl.value === target.filled) fillWorkdir(workdir);
    renderWorkdirCard();
  }

  function showWorkdirFailure(res, fallbackKey) {
    sayBox(workdirErrorEl, function () { return joinError(res, fallbackKey); });
  }

  // sent: the folder in the field is what the call is about, so the field is marked when that folder is refused.
  function callWorkdir(ask, done, fallbackKey, sent) {
    var target = state.workdirTarget;
    if (!target || state.workdirBusy) return;
    state.workdirBusy = true;
    syncWorkdirButtons();
    Promise.resolve().then(ask).catch(function (err) {
      return { ok: false, error: (err && err.message) || "" };
    }).then(function (res) {
      if (state.workdirTarget !== target) return;
      state.workdirBusy = false;
      if (!res || res.ok === false) {
        (sent ? workdirField.fail : showWorkdirFailure)(res, fallbackKey);
        workdirHooksEl.checked = Boolean(target.hooks);   // a change of the tick that failed did not happen
        workdirRunningEl.checked = Boolean(target.running);
      } else {
        done(res, target);
      }
      syncWorkdirButtons();
    });
  }

  function linkWorkdir() {
    var target = state.workdirTarget;
    var folder = workdirInputEl.value.trim();
    if (!target || !folder) return;
    var hooks = workdirHooksEl.checked;
    callWorkdir(function () { return window.DotBridgeData.linkWorkdir(target.group, folder, true, hooks); }, function (res) {
      target.workdir = typeof res.workdir === "string" && res.workdir ? res.workdir : folder;
      target.legacy = false;
      target.hooks = typeof res.session_hooks === "boolean" ? res.session_hooks : hooks;
      target.running = res.running_hooks === true;
      target.own = true;
      fillWorkdir(target.workdir);
      setBoxMessage(workdirErrorEl, "");
      renderWorkdirCard();
      focusWithoutScroll(workdirInputEl);
      state.lastRenderSig = "";
      refresh();
    }, "groupadmin.workdir_link_failed", true);
  }

  function unlinkWorkdir() {
    var target = state.workdirTarget;
    if (!target || !target.workdir || target.legacy) return;
    var unlinked = target.workdir;
    callWorkdir(function () { return window.DotBridgeData.unlinkWorkdir(target.group); }, function () {
      target.workdir = null;
      target.running = false;
      target.own = true;
      // The folder unlinked stays in the field (an empty one gets it), so Link brings it back; so does what was typed.
      if (!workdirInputEl.value.trim()) workdirField.set(unlinked);
      setBoxMessage(workdirErrorEl, "");
      renderWorkdirCard();
      focusWithoutScroll(workdirInputEl);
      state.lastRenderSig = "";
      refresh();
    }, "groupadmin.workdir_unlink_failed");
  }

  // The reminder's tick. With a folder linked it changes the folder at once (the linked folder linked again, with or
  // without the hook) and the tick shows what the folder has then; with none linked it is what Link does.
  function toggleWorkdirHooks() {
    var target = state.workdirTarget;
    if (!target || state.workdirBusy) return;
    var want = workdirHooksEl.checked;
    setBoxMessage(workdirErrorEl, "");
    if (!target.workdir) {
      target.hooks = want;
      return;
    }
    var folder = target.workdir;
    callWorkdir(function () {
      return window.DotBridgeData.linkWorkdir(target.group, folder, true, want, null, target.legacy);
    }, function (res) {
      target.hooks = typeof res.session_hooks === "boolean" ? res.session_hooks : want;
      target.running = res.running_hooks === true;
      target.own = true;
      renderWorkdirCard();
      state.lastRenderSig = "";
      refresh();
    }, "groupadmin.workdir_hooks_failed");
  }

  // The tick of the hooks for running sessions: on puts them into the linked folder (with the reminder, if that is
  // off); off takes them out (what waits there for a session is taken back) and leaves the reminder.
  function toggleWorkdirRunning() {
    var target = state.workdirTarget;
    if (!target || state.workdirBusy || !target.workdir) return;
    var want = workdirRunningEl.checked;
    var folder = target.workdir;
    setBoxMessage(workdirErrorEl, "");
    callWorkdir(function () {
      return window.DotBridgeData.linkWorkdir(target.group, folder, true, null, want, target.legacy);
    }, function (res) {
      target.hooks = typeof res.session_hooks === "boolean" ? res.session_hooks : target.hooks;
      target.running = res.running_hooks === true;
      target.own = true;
      renderWorkdirCard();
      state.lastRenderSig = "";
      refresh();
    }, "groupadmin.workdir_running_failed");
  }

  /* ====== 通知信箱面板 ====== */

  // The tag of each notice kind; the tone stays in NOTICE_KIND_META, an update notice takes U("notice_update_label").
  var NOTICE_KIND_LABEL_KEYS = {
    invite_accepted: "notices.kind_invite",
    invite_declined: "notices.kind_invite",
    member_joined: "notices.kind_member",
    member_left: "notices.kind_member",
    write_granted: "notices.kind_permission",
    joined_group: "notices.kind_joined_group",
    announcement: "notices.kind_announcement",
    repo_public: "notices.kind_public"
  };

  // A message box of the notices sheet keeps how its text was made, so a language switch while it is on screen
  // writes it again in the new language (a backend error stays as the backend wrote it). A box that was cleared
  // or got other text since is left alone.
  var noticeMessages = new Map();
  function showNoticeMessage(el, render) {
    if (!el) return;
    setBoxMessage(el, render());
    noticeMessages.set(el, { render: render, text: el.textContent });
  }

  function redrawNoticeMessages() {
    noticeMessages.forEach(function (msg, el) {
      if (el.textContent === msg.text) {
        showNoticeMessage(el, msg.render);
      } else {
        noticeMessages.delete(el);
      }
    });
  }

  function renderNoticeBadge() {
    if (!noticeBadgeEl || !noticeBtnEl) return;
    noticeBtnEl.setAttribute("aria-label", T("notices.title"));
    var count = typeof state.noticesUnread === "number" && state.noticesUnread > 0
      ? Math.floor(state.noticesUnread)
      : 0;
    if (count > 0) {
      noticeBadgeEl.textContent = count > 99 ? "99+" : String(count);
      noticeBadgeEl.classList.remove("is-hidden-el");
      noticeBtnEl.title = T("notices.badge_unread_tip", { n: count });
    } else {
      noticeBadgeEl.textContent = "";
      noticeBadgeEl.classList.add("is-hidden-el");
      noticeBtnEl.title = T("notices.title");
    }
  }

  // The sheet itself is redrawn by the sidebar's language callback; the badge's tip and the message boxes here.
  // The backend writes the notices in the language of the moment, so an open list is fetched again; the
  // announcement views hold only our own words and the user's text.
  DotBridgeI18n.onChange(function () {
    renderNoticeBadge();
    redrawNoticeMessages();
    var flow = state.noticeFlow;
    if (!flow.open) return;
    if (flow.view === "recent") {
      refreshNoticeRecentList();
    } else if (flow.view === "history") {
      reloadNoticeHistory();
    }
  });
  // The button's tip and label are ours from the start, also when the notices cannot be loaded.
  renderNoticeBadge();

  function parseNoticeTimestamp(rawAt) {
    if (typeof rawAt === "number" && isFinite(rawAt)) {
      return rawAt < 1e12 ? rawAt * 1000 : rawAt;
    }
    if (typeof rawAt === "string" && rawAt.trim()) {
      var trimmed = rawAt.trim();
      if (/^\d+(?:\.\d+)?$/.test(trimmed)) {
        var num = Number(trimmed);
        return num < 1e12 ? num * 1000 : num;
      }
      var parsed = Date.parse(trimmed);
      if (!isNaN(parsed)) return parsed;
    }
    return 0;
  }

  function formatExactDateTime(ms) {
    if (!ms) return "";
    var d = new Date(ms);
    if (isNaN(d.getTime())) return "";
    var yyyy = String(d.getFullYear());
    var mm = String(d.getMonth() + 1).padStart(2, "0");
    var dd = String(d.getDate()).padStart(2, "0");
    var hh = String(d.getHours()).padStart(2, "0");
    var mi = String(d.getMinutes()).padStart(2, "0");
    return yyyy + "-" + mm + "-" + dd + " " + hh + ":" + mi;
  }

  function formatRelativeTime(rawAt) {
    var ms = parseNoticeTimestamp(rawAt);
    if (!ms) return "";
    return DotBridgeI18n.relTime((Date.now() - ms) / 1000);
  }

  function isAppUpdateNotice(notice) {
    if (!notice || notice.kind !== "update") return false;
    var key = typeof notice.key === "string" ? notice.key.trim() : "";
    if (key) return false;
    var label = typeof notice.label === "string" ? notice.label.trim() : "";
    var title = typeof notice.title === "string" ? notice.title.trim() : "";
    return label === "Dot Bridge" || title === "Dot Bridge" || notice.id === "notice-update";
  }

  function createNoticeItemEl(notice) {
    var isUnread = notice && notice.read === false;
    var kind = (notice && typeof notice.kind === "string") ? notice.kind : "";
    var kindTone = (NOTICE_KIND_META[kind] || { tone: "default" }).tone;
    var isAnnouncement = kind === "announcement";
    var isUpdate = kind === "update";
    var isAppUpdate = isAppUpdateNotice(notice);
    // The risk is a wire value (低/中/高 from the model): compared as it is, shown through wire("risk").
    var risk = (notice && typeof notice.risk === "string") ? notice.risk.trim() : "";
    var summary = (notice && typeof notice.summary === "string") ? notice.summary.trim() : "";
    var analysisError = Boolean(notice && (typeof notice.analysis_error === "string"
      ? notice.analysis_error.trim()
      : notice.analysis_error));
    var suspicious = (notice && Array.isArray(notice.suspicious))
      ? notice.suspicious
        .map(function (s) { return typeof s === "string" ? s.trim() : ""; })
        .filter(Boolean)
      : [];
    var isWarn = isAnnouncement && Boolean(notice && notice.warn);
    var isHighRisk = isWarn && risk === "高" && !analysisError;  // i18n: wire

    var card = document.createElement("article");
    card.className = "notice-item" +
      (isUnread ? " is-unread" : "") +
      (isAnnouncement ? " is-announcement" : "") +
      (isUpdate ? " is-update" : "") +
      (isAppUpdate ? " is-app-update" : "") +
      (isWarn ? " is-warn" : "") +
      (isHighRisk ? " is-warn-high" : "");

    if (isUnread) {
      var dot = document.createElement("span");
      dot.className = "notice-unread-dot";
      dot.setAttribute("aria-label", T("notices.unread_aria"));
      card.appendChild(dot);
    }

    var content = document.createElement("div");
    content.className = "notice-item-body";

    var metaRow = document.createElement("div");
    metaRow.className = "notice-item-meta";

    var metaLeft = document.createElement("div");
    metaLeft.className = "notice-item-meta-left";

    var kindTag = document.createElement("span");
    kindTag.className = "notice-kind-tag notice-kind-tag--" + kindTone;
    if (isUpdate) {
      var upgIconWrap = document.createElement("span");
      upgIconWrap.className = "notice-kind-icon";
      upgIconWrap.setAttribute("aria-hidden", "true");
      var upgTagSvg = cloneTemplateIcon("icon-upgrade-tpl");
      if (upgTagSvg) upgIconWrap.appendChild(upgTagSvg);
      kindTag.appendChild(upgIconWrap);
      var upgTagText = document.createElement("span");
      upgTagText.textContent = U("notice_update_label");
      kindTag.appendChild(upgTagText);
    } else {
      kindTag.textContent = T(NOTICE_KIND_LABEL_KEYS[kind] || "notices.kind_other");
    }
    metaLeft.appendChild(kindTag);

    var groupText = (notice && typeof notice.label === "string" && notice.label.trim())
      ? notice.label.trim()
      : ((notice && typeof notice.key === "string" && notice.key.trim()) ? getGroupLabel(notice.key.trim()) : "");
    if (groupText) {
      var groupEl = document.createElement("span");
      groupEl.className = "notice-group-label";
      groupEl.textContent = groupText;
      groupEl.title = groupText;
      metaLeft.appendChild(groupEl);
    }

    metaRow.appendChild(metaLeft);

    var relTime = formatRelativeTime(notice && notice.at);
    if (relTime) {
      var timeEl = document.createElement("span");
      timeEl.className = "notice-time";
      timeEl.textContent = relTime;
      var exact = formatExactDateTime(parseNoticeTimestamp(notice && notice.at));
      if (exact) timeEl.title = exact;
      metaRow.appendChild(timeEl);
    }
    if (notice && notice.read === true && typeof notice.id === "string") {
      var unreadBtn = document.createElement("button");
      unreadBtn.type = "button";
      unreadBtn.className = "link-btn notice-unread-btn";
      unreadBtn.textContent = T("notices.mark_unread_btn");
      unreadBtn.addEventListener("click", function (ev) {
        ev.stopPropagation();
        markNoticeUnread(notice, unreadBtn);
      });
      metaRow.appendChild(unreadBtn);
    }

    content.appendChild(metaRow);

    if (notice && typeof notice.title === "string" && notice.title.trim()) {
      var titleEl = document.createElement("div");
      titleEl.className = "notice-item-title";
      titleEl.textContent = notice.title.trim();
      content.appendChild(titleEl);
    }

    if (isAnnouncement && notice && typeof notice.sender === "string" && notice.sender.trim()) {
      var senderEl = document.createElement("div");
      senderEl.className = "notice-item-sender";
      senderEl.textContent = T("notices.from_admin", { name: notice.sender.trim() });
      content.appendChild(senderEl);
    }

    if (notice && typeof notice.text === "string" && notice.text) {
      var textEl = document.createElement("div");
      textEl.className = "notice-item-text";
      textEl.textContent = notice.text;
      content.appendChild(textEl);
    }

    if (isWarn || (isAnnouncement && analysisError)) {
      var safetyBox = document.createElement("div");
      safetyBox.className = "notice-safety-box" + (isHighRisk ? " is-high" : "");

      var safetyLine = document.createElement("div");
      safetyLine.className = "notice-safety-line";

      if (analysisError) {
        var errMsgEl = document.createElement("span");
        errMsgEl.className = "notice-safety-msg";
        errMsgEl.textContent = T("notices.analysis_failed");
        safetyLine.appendChild(errMsgEl);
      } else {
        if (risk) {
          var riskPill = document.createElement("span");
          riskPill.className = "notice-risk-pill" + (risk === "高" ? " is-high" : " is-mid");  // i18n: wire
          riskPill.textContent = T("notices.risk_line", { risk: DotBridgeI18n.wire("risk", risk) });
          safetyLine.appendChild(riskPill);
        }
        if (summary) {
          var summaryEl = document.createElement("span");
          summaryEl.className = "notice-safety-summary";
          summaryEl.textContent = summary;
          safetyLine.appendChild(summaryEl);
        }
        if (!risk && !summary) {
          var fallbackEl = document.createElement("span");
          fallbackEl.className = "notice-safety-msg";
          fallbackEl.textContent = T("notices.safety_fallback");
          safetyLine.appendChild(fallbackEl);
        }
      }

      safetyBox.appendChild(safetyLine);

      if (suspicious.length) {
        var suspList = document.createElement("ul");
        suspList.className = "notice-safety-suspicious";
        suspicious.forEach(function (item) {
          var li = document.createElement("li");
          li.textContent = item;
          suspList.appendChild(li);
        });
        safetyBox.appendChild(suspList);
      }

      content.appendChild(safetyBox);
    } else if (isAnnouncement && risk === "低") {  // i18n: wire
      var safeRow = document.createElement("div");
      safeRow.className = "notice-safety-ok-row";
      var safeTag = document.createElement("span");
      safeTag.className = "notice-safe-tag";
      safeTag.textContent = T("notices.safe_tag");
      safeRow.appendChild(safeTag);
      content.appendChild(safeRow);
    }

    if (isAppUpdate) {
      var actionCue = document.createElement("div");
      actionCue.className = "notice-action-cue";
      actionCue.textContent = AU("notice_view_update") + " ›";
      content.appendChild(actionCue);

      card.setAttribute("role", "button");
      card.setAttribute("tabindex", "0");
      card.setAttribute("aria-label", AU("notice_open_aria"));
      card.addEventListener("click", function () {
        openAppUpdateModal(false);
      });
      card.addEventListener("keydown", function (ev) {
        if (ev.key === "Enter" || ev.key === " ") {
          ev.preventDefault();
          openAppUpdateModal(false);
        }
      });
    }

    card.appendChild(content);
    return card;
  }

  // retry: set when the list could not be read; with nothing to show it offers to try again ("no notifications"
  // would not be true). The reason stands above the list.
  function renderNoticeList(container, items, isLoading, retry) {
    if (items && items.length) {
      // A notice that stays the same keeps its place in the list, also when older ones are added below.
      drawRows(container, items.filter(Boolean).map(function (n, i) {
        return {
          key: "notice:" + (n.id || i),
          sig: JSON.stringify([n, formatRelativeTime(n.at), n.key ? getGroupLabel(n.key) : "", isAppUpdateNotice(n),
            DotBridgeI18n.lang()]),
          build: function () { return createNoticeItemEl(n); }
        };
      }));
      return;
    }
    clearChildren(container);
    if (isLoading) {
      var loading = document.createElement("div");
      loading.className = "notice-empty";
      loading.textContent = T("notices.loading");
      container.appendChild(loading);
      return;
    }
    if (retry) {
      var again = document.createElement("button");
      again.className = "btn-soft notice-load-more";
      again.type = "button";
      again.textContent = T("common.retry");
      again.addEventListener("click", retry);
      container.appendChild(again);
      return;
    }
    var empty = document.createElement("div");
    empty.className = "notice-empty";
    empty.textContent = T("notices.empty");
    container.appendChild(empty);
  }

  function hasPartialSuccessResults(flow) {
    return Boolean(
      flow &&
      Array.isArray(flow.announceResults) &&
      flow.announceResults.some(function (r) { return r && r.ok === true; })
    );
  }

  function syncAnnounceSelectionWithAdminGroups(preserveExisting) {
    var flow = state.noticeFlow;
    var list = Array.isArray(flow.adminGroups) ? flow.adminGroups : [];
    var next = new Set();
    if (preserveExisting && flow.announceSelected) {
      var valid = {};
      list.forEach(function (g) {
        if (g && g.group) valid[g.group] = true;
      });
      flow.announceSelected.forEach(function (key) {
        if (valid[key]) next.add(key);
      });
    }
    if (list.length === 1 && list[0] && list[0].group) {
      next.add(list[0].group);
    }
    flow.announceSelected = next;
  }

  function updateAnnounceComposeControls() {
    var flow = state.noticeFlow;
    var text = noticeAnnounceTextEl ? noticeAnnounceTextEl.value : flow.announceText;
    flow.announceText = text;
    if (noticeAnnounceCountEl) {
      noticeAnnounceCountEl.textContent = text.length + " / " + ANNOUNCE_MAX_CHARS;
      noticeAnnounceCountEl.classList.toggle("is-limit", text.length >= ANNOUNCE_MAX_CHARS);
    }
    if (flow.view === "compose") {
      if (flow.adminGroups.length) {
        noticeSubEl.textContent = TN("notices.announce_selected", flow.adminGroups.length,
          { selected: flow.announceSelected.size });
      } else {
        noticeSubEl.textContent = T(flow.adminLoading ? "notices.admin_refreshing" : "notices.admin_none");
      }
      var canPreview = !flow.announceBusy &&
        !flow.adminLoading &&
        flow.announceSelected.size > 0 &&
        text.trim().length > 0 &&
        text.length <= ANNOUNCE_MAX_CHARS;
      noticePrimaryBtnEl.disabled = !canPreview;
    }
  }

  function renderAnnounceGroupList() {
    if (!noticeAnnounceGroupsEl) return;
    var flow = state.noticeFlow;
    var disabled = Boolean(flow.announceBusy || flow.adminLoading);

    if (flow.adminLoading && !flow.adminGroups.length) {
      clearChildren(noticeAnnounceGroupsEl);
      var loading = document.createElement("div");
      loading.className = "announce-groups-empty";
      loading.textContent = T("notices.admin_loading");
      noticeAnnounceGroupsEl.appendChild(loading);
      return;
    }

    if (!flow.adminGroups.length) {
      clearChildren(noticeAnnounceGroupsEl);
      var empty = document.createElement("div");
      empty.className = "announce-groups-empty";
      empty.textContent = T("notices.admin_empty");
      noticeAnnounceGroupsEl.appendChild(empty);
      return;
    }

    drawRows(noticeAnnounceGroupsEl, flow.adminGroups.map(function (g) {
      return {
        key: "admin:" + g.group,
        sig: g.label || g.group,
        build: function () { return buildRow(g); },
        update: function (row) {
          var checked = flow.announceSelected.has(g.group);
          var cb = row.querySelector(".sheet-checkbox");
          cb.checked = checked;
          cb.disabled = disabled;
          row.classList.toggle("is-checked", checked);
        }
      };
    }));

    function buildRow(g) {
      var row = document.createElement("label");
      row.className = "sheet-check-row announce-group-row";

      var cb = document.createElement("input");
      cb.className = "sheet-checkbox";
      cb.type = "checkbox";
      cb.addEventListener("change", function () {
        if (cb.checked) {
          flow.announceSelected.add(g.group);
        } else {
          flow.announceSelected.delete(g.group);
        }
        row.classList.toggle("is-checked", cb.checked);
        setBoxMessage(noticeComposeErrorEl, "");
        updateAnnounceComposeControls();
      });

      var nameEl = document.createElement("span");
      nameEl.className = "announce-group-name";
      nameEl.textContent = g.label || g.group;
      nameEl.title = g.group;

      row.appendChild(cb);
      row.appendChild(nameEl);
      return row;
    }
  }

  function renderAnnounceConfirmView() {
    var flow = state.noticeFlow;
    var prev = flow.announcePreview;
    if (!prev) return;

    var labelByKey = {};
    (flow.adminGroups || []).forEach(function (g) {
      if (g && g.group) labelByKey[g.group] = g.label || g.group;
    });
    var labels = [];
    (prev.groups || []).forEach(function (g) {
      if (!g || !g.group) return;
      var lbl = g.label || labelByKey[g.group] || getGroupLabel(g.group) || g.group;
      labelByKey[g.group] = lbl;
      labels.push(lbl);
    });

    noticeConfirmTargetEl.textContent = T("notices.announce_to", { groups: labels.join(DotBridgeI18n.listSep()) });
    // An announcement is a comment on each repository: the groups in a public one are named right under it, in a
    // fixed line (anyone can read it there, and deleting it leaves it in the history).
    var publicLabels = (prev.groups || []).filter(function (g) {
      return g && g.group && g.exposure === "public";
    }).map(function (g) { return labelByKey[g.group]; });
    noticeConfirmExposureEl.textContent = publicLabels.length
      ? TN("notices.announce_public", publicLabels.length, { groups: publicLabels.join(DotBridgeI18n.listSep()) })
      : "";
    noticeConfirmExposureEl.classList.toggle("is-hidden-el", !publicLabels.length);
    noticeConfirmTextEl.textContent = typeof prev.text === "string" ? prev.text : "";

    clearChildren(noticeConfirmResultsEl);
    if (Array.isArray(flow.announceResults) && flow.announceResults.length > 0) {
      noticeConfirmResultsEl.classList.remove("is-hidden-el");
      flow.announceResults.forEach(function (item) {
        if (!item) return;
        var ok = item.ok === true;
        var row = document.createElement("div");
        row.className = "announce-result-row" + (ok ? " is-ok" : " is-fail");

        var icon = document.createElement("span");
        icon.className = "announce-result-icon";
        icon.setAttribute("aria-hidden", "true");
        icon.textContent = ok ? "✓" : "✗";

        var copy = document.createElement("div");
        copy.className = "announce-result-copy";

        var nameEl = document.createElement("div");
        nameEl.className = "announce-result-name";
        nameEl.textContent = labelByKey[item.group] || getGroupLabel(item.group) || item.group || "";

        var detailEl = document.createElement("div");
        detailEl.className = "announce-result-detail";
        detailEl.textContent = ok
          ? T("notices.result_sent")
          : ((typeof item.error === "string" && item.error.trim()) ? item.error.trim() : T("notices.result_failed"));

        copy.appendChild(nameEl);
        copy.appendChild(detailEl);
        row.appendChild(icon);
        row.appendChild(copy);
        noticeConfirmResultsEl.appendChild(row);
      });
    } else {
      noticeConfirmResultsEl.classList.add("is-hidden-el");
    }
  }

  function renderNoticeSheet() {
    var flow = state.noticeFlow;
    var view = flow.view;
    var isRecent = view === "recent";
    var isHistory = view === "history";
    var isCompose = view === "compose";
    var isConfirm = view === "confirm";
    var busy = Boolean(flow.announceBusy);

    noticeViewRecentEl.classList.toggle("is-hidden-el", !isRecent);
    noticeViewHistoryEl.classList.toggle("is-hidden-el", !isHistory);
    noticeViewComposeEl.classList.toggle("is-hidden-el", !isCompose);
    noticeViewConfirmEl.classList.toggle("is-hidden-el", !isConfirm);
    noticeFooterEl.classList.toggle("is-hidden-el", isHistory);

    noticeBackBtnEl.disabled = busy;
    noticeCloseBtnEl.disabled = busy;

    noticeHistoryBtnEl.classList.toggle("is-hidden-el", !isRecent);
    noticeAnnounceBtnEl.classList.toggle("is-hidden-el", !isRecent || flow.adminGroups.length === 0);
    noticeSecondaryBtnEl.classList.toggle("is-hidden-el", !isCompose && !isConfirm);
    noticePrimaryBtnEl.classList.toggle("is-hidden-el", !isCompose && !isConfirm);

    if (isHistory) {
      noticeTitleEl.textContent = T("notices.history_title");
      noticeBackBtnEl.setAttribute("aria-label", T("notices.back_to_list_aria"));
      noticeBackBtnEl.title = T("notices.back_to_list_aria");
      if (flow.historyLoaded) {
        noticeSubEl.textContent = TN("notices.history_total", flow.historyTotal);
        noticeSubEl.classList.remove("is-hidden-el");
      } else {
        noticeSubEl.textContent = T("notices.history_all");
        noticeSubEl.classList.remove("is-hidden-el");
      }
      renderNoticeList(noticeHistoryListEl, flow.historyItems, flow.historyLoading,
        flow.historyFailed ? openNoticeHistory : null);
      var hasMore = flow.historyLoaded && flow.historyItems.length < flow.historyTotal;
      noticeLoadMoreBtnEl.classList.toggle("is-hidden-el", !hasMore);
      noticeLoadMoreBtnEl.disabled = flow.historyLoading;
      noticeLoadMoreBtnEl.textContent = T(flow.historyLoading ? "notices.loading" : "notices.load_more_btn");
    } else if (isCompose) {
      noticeTitleEl.textContent = T("notices.compose_title");
      noticeSubEl.classList.remove("is-hidden-el");
      noticeBackBtnEl.setAttribute("aria-label", T("notices.back_to_list_aria"));
      noticeBackBtnEl.title = T("notices.back_to_list_aria");
      noticeAdminRefreshBtnEl.disabled = busy || flow.adminLoading;
      noticeAdminRefreshBtnEl.textContent = T(flow.adminLoading ? "notices.refreshing_btn" : "notices.refresh_btn");
      noticeAnnounceTextEl.disabled = busy;
      if (noticeAnnounceTextEl.value !== flow.announceText) {
        noticeAnnounceTextEl.value = flow.announceText;
      }
      renderAnnounceGroupList();
      noticeSecondaryBtnEl.textContent = T("common.cancel");
      noticeSecondaryBtnEl.disabled = busy;
      noticePrimaryBtnEl.textContent = T(busy ? "notices.previewing_btn" : "notices.preview_btn");
      keepWidth(noticePrimaryBtnEl, [T("notices.previewing_btn"), T("notices.preview_btn")]);
      updateAnnounceComposeControls();
    } else if (isConfirm) {
      var hasResults = Array.isArray(flow.announceResults) && flow.announceResults.length > 0;
      var someSent = hasPartialSuccessResults(flow);
      noticeTitleEl.textContent = T(hasResults ? "notices.results_title" : "notices.confirm_title");
      noticeSubEl.textContent = T(hasResults
        ? (someSent ? "notices.results_partial" : "notices.results_failed")
        : "notices.confirm_hint");
      noticeSubEl.classList.remove("is-hidden-el");
      noticeBackBtnEl.setAttribute("aria-label", T(someSent ? "notices.back_to_list_aria" : "notices.back_to_edit"));
      noticeBackBtnEl.title = T(someSent ? "notices.back_to_list_aria" : "notices.back_to_edit");
      renderAnnounceConfirmView();
      noticeSecondaryBtnEl.textContent = T(someSent ? "notices.back_to_list_btn" : "notices.back_to_edit");
      noticeSecondaryBtnEl.disabled = busy;
      noticePrimaryBtnEl.textContent = T(hasResults
        ? (busy ? "notices.retrying_btn" : "notices.retry_unsent_btn")
        : (busy ? "notices.sending_btn" : "notices.send_btn"));
      keepWidth(noticePrimaryBtnEl, hasResults
        ? [T("notices.retrying_btn"), T("notices.retry_unsent_btn")]
        : [T("notices.sending_btn"), T("notices.send_btn")]);
      noticePrimaryBtnEl.disabled = busy;
    } else {
      noticeTitleEl.textContent = T("notices.title");
      noticeSubEl.textContent = T("notices.recent_sub");
      noticeSubEl.classList.remove("is-hidden-el");
      noticeBackBtnEl.setAttribute("aria-label", T("notices.close_aria"));
      noticeBackBtnEl.title = T("notices.back_tip");
      renderNoticeList(noticeRecentListEl, flow.recentItems, flow.recentLoading,
        flow.recentFailed ? refreshNoticeRecentList : null);
    }
  }

  // Admin checks and marking notices read share the backend's nonblocking write lock.
  var noticeWrites = Promise.resolve();
  function queueNoticeWrite(write) {
    noticeWrites = noticeWrites.then(write, write);
    return noticeWrites;
  }

  function loadAdminGroups(refresh, opts) {
    var flow = state.noticeFlow;
    var reqId = ++flow.adminRequest;
    var fromCompose = Boolean(opts && opts.fromCompose);
    flow.adminLoading = true;
    if (fromCompose) {
      setBoxMessage(noticeComposeErrorEl, "");
      renderNoticeSheet();
    }
    return queueNoticeWrite(function () {
      if (reqId === flow.adminRequest && flow.open) return window.DotBridgeData.adminGroups(Boolean(refresh));
    }).then(function (res) {
      if (reqId !== flow.adminRequest || !flow.open) return;
      flow.adminLoading = false;
      if (!res || res.ok === false) {
        if (fromCompose) {
          showNoticeMessage(noticeComposeErrorEl, function () {
            return (res && res.error) || T("notices.admin_refresh_failed");
          });
        }
        renderNoticeSheet();
        return;
      }
      var rawGroups = Array.isArray(res.groups) ? res.groups : [];
      flow.adminGroups = rawGroups.filter(function (g) {
        return g && g.admin === true && typeof g.group === "string" && g.group.trim();
      });
      if (fromCompose || flow.view === "compose") {
        syncAnnounceSelectionWithAdminGroups(true);
      }
      renderNoticeSheet();
    });
  }

  function cacheNoticeList(res) {
    state.noticesCache = Array.isArray(res.notices) ? res.notices : [];
    state.noticesUnread = res.unread;
    renderNoticeBadge();
  }

  // Unread again (client_mark_notices_unread): counted on the bell, and not read again by being shown while the
  // list stays open (state.noticesKeptUnread, cleared when it opens next).
  function markNoticeUnread(notice, btn) {
    btn.disabled = true;
    queueNoticeWrite(function () {
      return window.DotBridgeData.markNoticesUnread([notice.id]);
    }).then(function (res) {
      if (!res || !res.ok) {
        btn.disabled = false;
        showToast((res && res.error) || T("notices.mark_unread_failed"));
        return;
      }
      state.noticesKeptUnread[notice.id] = true;
      notice.read = false;
      state.noticesCache = state.noticesCache.map(function (item) {
        return item.id === notice.id ? Object.assign({}, item, { read: false }) : item;
      });
      state.noticesUnread = state.noticesCache.filter(function (item) { return !item.read; }).length;
      renderNoticeBadge();
      renderNoticeSheet();
    });
  }

  function markViewedNotices(items) {
    var unread = items.filter(function (item) { return item.read === false && !state.noticesKeptUnread[item.id]; });
    var ids = unread.map(function (item) { return item.id; });
    if (!ids.length) return;
    return queueNoticeWrite(function () {
      return window.DotBridgeData.markNoticesRead(ids);
    }).then(function (res) {
      if (!res || !res.ok) {
        showToast((res && res.error) || T("notices.mark_read_failed"));
        return;
      }
      unread.forEach(function (item) { item.read = true; });
      // A scan may have replaced the list or added rows since the sheet rendered.
      var viewed = new Set(ids);
      state.noticesCache = state.noticesCache.map(function (item) {
        return !item.read && viewed.has(item.id) ? Object.assign({}, item, { read: true }) : item;
      });
      state.noticesUnread = state.noticesCache.filter(function (item) { return !item.read; }).length;
      renderNoticeBadge();
    });
  }

  function refreshNoticeRecentList() {
    var flow = state.noticeFlow;
    var reqId = ++flow.request;
    var displayed = flow.recentItems;
    flow.recentLoading = true;
    flow.recentFailed = false;
    setBoxMessage(noticeRecentErrorEl, "");
    renderNoticeSheet();

    return window.DotBridgeData.notices().then(function (res) {
      if (reqId === flow.request && flow.open) {
        flow.recentLoading = false;
        if (!res || res.ok === false) {
          flow.recentFailed = true;
          showNoticeMessage(noticeRecentErrorEl, function () {
            return (res && res.error) || T("notices.load_failed");
          });
          renderNoticeSheet();
        } else {
          cacheNoticeList(res);
          displayed = state.noticesCache;
          flow.recentItems = displayed;
          renderNoticeSheet();
        }
      }
      return markViewedNotices(displayed);
    });
  }

  function returnToNoticeRecent(shouldRefresh) {
    var flow = state.noticeFlow;
    flow.view = "recent";
    flow.announcePreview = null;
    flow.announceResults = null;
    setBoxMessage(noticeComposeErrorEl, "");
    setBoxMessage(noticeConfirmErrorEl, "");
    renderNoticeSheet();
    resetSheetBodyScroll(noticeSheetEl);
    if (shouldRefresh) {
      refreshNoticeRecentList();
    }
  }

  function openAnnounceCompose() {
    var flow = state.noticeFlow;
    if (flow.announceBusy || !flow.adminGroups.length) return;
    flow.announceRequest += 1;
    flow.view = "compose";
    flow.announceText = "";
    flow.announcePreview = null;
    flow.announceResults = null;
    syncAnnounceSelectionWithAdminGroups(false);
    if (noticeAnnounceTextEl) {
      noticeAnnounceTextEl.value = "";
    }
    setBoxMessage(noticeComposeErrorEl, "");
    setBoxMessage(noticeConfirmErrorEl, "");
    renderNoticeSheet();
    resetSheetBodyScroll(noticeSheetEl);
    if (flow.adminGroups.length === 1 && noticeAnnounceTextEl) {
      requestAnimationFrame(function () {
        focusWithoutScroll(noticeAnnounceTextEl);
      });
    }
  }

  function requestAnnouncePreview() {
    var flow = state.noticeFlow;
    if (flow.announceBusy || flow.adminLoading) return;
    var selectedKeys = flow.adminGroups
      .filter(function (g) { return g && flow.announceSelected.has(g.group); })
      .map(function (g) { return g.group; });
    var rawText = noticeAnnounceTextEl ? noticeAnnounceTextEl.value : flow.announceText;
    flow.announceText = rawText;

    if (!selectedKeys.length) {
      showNoticeMessage(noticeComposeErrorEl, function () { return T("notices.select_group_error"); });
      return;
    }
    if (!rawText.trim()) {
      showNoticeMessage(noticeComposeErrorEl, function () { return T("notices.text_required_error"); });
      return;
    }
    if (rawText.length > ANNOUNCE_MAX_CHARS) {
      showNoticeMessage(noticeComposeErrorEl, function () {
        return T("notices.text_too_long_error", { max: ANNOUNCE_MAX_CHARS });
      });
      return;
    }

    var reqId = ++flow.announceRequest;
    flow.announceBusy = true;
    setBoxMessage(noticeComposeErrorEl, "");
    renderNoticeSheet();

    window.DotBridgeData.announcePreview(selectedKeys, rawText).then(function (res) {
      if (reqId !== flow.announceRequest || !flow.open) return;
      flow.announceBusy = false;
      if (!res || res.ok === false) {
        var backendError = (res && typeof res.error === "string" && res.error.trim()) ? res.error.trim() : "";
        var errGroup = (res && typeof res.group === "string") ? res.group.trim() : "";
        var gLbl = errGroup ? getGroupLabel(errGroup) : "";
        showNoticeMessage(noticeComposeErrorEl, function () {
          var errText = backendError || T("notices.preview_failed");
          return gLbl && errText.indexOf(gLbl) === -1 && errText.indexOf(errGroup) === -1
            ? T("notices.group_error", { group: gLbl, error: errText })
            : errText;
        });
        renderNoticeSheet();
        return;
      }
      var prevGroups = Array.isArray(res.groups) && res.groups.length
        ? res.groups
        : selectedKeys.map(function (key) { return { group: key, label: getGroupLabel(key) || key }; });
      var prevGroupKeys = prevGroups
        .map(function (g) { return g && g.group; })
        .filter(Boolean);
      flow.announcePreview = {
        groups: prevGroups,
        groupKeys: prevGroupKeys.length ? prevGroupKeys : selectedKeys.slice(),
        text: typeof res.text === "string" ? res.text : rawText,
        preview_hash: typeof res.preview_hash === "string" ? res.preview_hash : ""
      };
      flow.announceResults = null;
      flow.view = "confirm";
      setBoxMessage(noticeConfirmErrorEl, "");
      renderNoticeSheet();
      resetSheetBodyScroll(noticeSheetEl);
    });
  }

  function confirmAnnounceSend() {
    var flow = state.noticeFlow;
    if (flow.announceBusy || !flow.announcePreview) return;
    var prev = flow.announcePreview;
    var groupKeys = prev.groupKeys.slice();
    var text = prev.text;
    var previewHash = prev.preview_hash;

    var reqId = ++flow.announceRequest;
    flow.announceBusy = true;
    setBoxMessage(noticeConfirmErrorEl, "");
    renderNoticeSheet();

    window.DotBridgeData.announceSend(groupKeys, text, previewHash).then(function (res) {
      if (reqId !== flow.announceRequest || !flow.open) return;
      flow.announceBusy = false;
      if (res && res.ok === true) {
        flow.announceText = "";
        if (noticeAnnounceTextEl) {
          noticeAnnounceTextEl.value = "";
        }
        showToast(T("notices.announce_sent_toast"));
        returnToNoticeRecent(true);
        return;
      }
      if (res && Array.isArray(res.results) && res.results.length > 0) {
        flow.announceResults = res.results;
        if (typeof res.error === "string" && res.error.trim()) {
          var resultsError = res.error.trim();
          showNoticeMessage(noticeConfirmErrorEl, function () { return resultsError; });
        }
        renderNoticeSheet();
        return;
      }
      var sendError = (res && typeof res.error === "string" && res.error.trim()) ? res.error.trim() : "";
      var errMsg = function () {
        return sendError || T(res && res.code === "preview_changed" ? "notices.preview_changed" : "notices.send_failed");
      };
      // The text was previewed against an older state: back to the form, with the backend's reason.
      if (res && res.code === "preview_changed") {
        flow.announcePreview = null;
        flow.announceResults = null;
        flow.view = "compose";
        setBoxMessage(noticeConfirmErrorEl, "");
        showNoticeMessage(noticeComposeErrorEl, errMsg);
        renderNoticeSheet();
        resetSheetBodyScroll(noticeSheetEl);
        return;
      }
      showNoticeMessage(noticeConfirmErrorEl, errMsg);
      renderNoticeSheet();
    });
  }

  function openNoticeSheet(instant) {
    state.noticesKeptUnread = {};
    var flow = state.noticeFlow;
    flow.announceRequest += 1;
    flow.open = true;
    flow.view = "recent";
    flow.recentItems = Array.isArray(state.noticesCache) ? state.noticesCache.slice() : [];
    flow.adminGroups = [];
    flow.adminLoading = false;
    flow.announceSelected = new Set();
    flow.announceText = "";
    flow.announcePreview = null;
    flow.announceResults = null;
    flow.announceBusy = false;
    if (noticeAnnounceTextEl) {
      noticeAnnounceTextEl.value = "";
    }
    setBoxMessage(noticeRecentErrorEl, "");
    setBoxMessage(noticeHistoryErrorEl, "");
    setBoxMessage(noticeComposeErrorEl, "");
    setBoxMessage(noticeConfirmErrorEl, "");

    showDrawerSheet(noticeSheetEl, Boolean(instant));
    var adminRequest = flow.adminRequest;
    refreshNoticeRecentList().then(function () {
      if (flow.open && adminRequest === flow.adminRequest) loadAdminGroups(false);
    });
  }

  function openNoticeHistory() {
    var flow = state.noticeFlow;
    var reqId = ++flow.request;
    flow.view = "history";
    flow.historyItems = [];
    flow.historyTotal = 0;
    flow.historyLoaded = false;
    flow.historyLoading = true;
    flow.historyFailed = false;
    setBoxMessage(noticeHistoryErrorEl, "");
    renderNoticeSheet();
    resetSheetBodyScroll(noticeSheetEl);

    window.DotBridgeData.noticeHistory(0, NOTICE_HISTORY_LIMIT).then(function (res) {
      if (reqId !== flow.request) return;
      flow.historyLoading = false;
      flow.historyFailed = !res || res.ok === false;
      if (!res || res.ok === false) {
        showNoticeMessage(noticeHistoryErrorEl, function () {
          return (res && res.error) || T("notices.history_load_failed");
        });
        renderNoticeSheet();
        return;
      }
      var items = Array.isArray(res.notices) ? res.notices : [];
      flow.historyItems = items;
      flow.historyTotal = typeof res.total === "number" ? res.total : items.length;
      flow.historyLoaded = true;
      renderNoticeSheet();
      markViewedNotices(items);
    });
  }

  // After a language switch: the rows shown so far, fetched again from the top in one call, so the list keeps
  // its length and scroll position. A load still on its way is superseded.
  function reloadNoticeHistory() {
    var flow = state.noticeFlow;
    var reqId = ++flow.request;
    var limit = Math.max(flow.historyItems.length, NOTICE_HISTORY_LIMIT);
    flow.historyLoading = true;
    setBoxMessage(noticeHistoryErrorEl, "");
    renderNoticeSheet();

    window.DotBridgeData.noticeHistory(0, limit).then(function (res) {
      if (reqId !== flow.request) return;
      flow.historyLoading = false;
      flow.historyFailed = !res || res.ok === false;
      if (!res || res.ok === false) {
        showNoticeMessage(noticeHistoryErrorEl, function () {
          return (res && res.error) || T("notices.history_load_failed");
        });
        renderNoticeSheet();
        return;
      }
      var items = Array.isArray(res.notices) ? res.notices : [];
      flow.historyItems = items;
      flow.historyTotal = typeof res.total === "number" ? res.total : items.length;
      flow.historyLoaded = true;
      renderNoticeSheet();
      markViewedNotices(items);
    });
  }

  function loadMoreNoticeHistory() {
    var flow = state.noticeFlow;
    if (flow.historyLoading || flow.historyItems.length >= flow.historyTotal) return;
    var reqId = flow.request;
    var offset = flow.historyItems.length;
    flow.historyLoading = true;
    setBoxMessage(noticeHistoryErrorEl, "");
    renderNoticeSheet();

    window.DotBridgeData.noticeHistory(offset, NOTICE_HISTORY_LIMIT).then(function (res) {
      if (reqId !== flow.request) return;
      flow.historyLoading = false;
      if (!res || res.ok === false) {
        showNoticeMessage(noticeHistoryErrorEl, function () {
          return (res && res.error) || T("notices.load_more_failed");
        });
        renderNoticeSheet();
        return;
      }
      var items = Array.isArray(res.notices) ? res.notices : [];
      flow.historyItems = flow.historyItems.concat(items);
      if (typeof res.total === "number") {
        flow.historyTotal = res.total;
      }
      flow.historyLoaded = true;
      renderNoticeSheet();
      markViewedNotices(items);
    });
  }

  /* ====== 桥协议升级：横幅、更新内容弹窗与二次确认 ====== */

  function isUpgradeModalOpen() {
    return Boolean(state.upgradeFlow && state.upgradeFlow.open);
  }

  function isUpgradeConfirmOpen() {
    return Boolean(state.upgradeFlow && state.upgradeFlow.confirmOpen);
  }

  function getFocusableElements(container) {
    if (!container) return [];
    var nodes = container.querySelectorAll(
      'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
    );
    var out = [];
    for (var i = 0; i < nodes.length; i += 1) {
      var el = nodes[i];
      if (!el || el.classList.contains("is-hidden-el")) continue;
      if (el.closest(".is-hidden-el")) continue;
      if (el.offsetParent === null && window.getComputedStyle(el).position !== "fixed") continue;
      out.push(el);
    }
    return out;
  }

  function trapFocusKeydown(ev, container) {
    if (!container || ev.key !== "Tab") return;
    var focusables = getFocusableElements(container);
    if (!focusables.length) {
      ev.preventDefault();
      focusWithoutScroll(container);
      return;
    }
    var first = focusables[0];
    var last = focusables[focusables.length - 1];
    var active = document.activeElement;
    if (ev.shiftKey) {
      if (active === first || !container.contains(active)) {
        ev.preventDefault();
        last.focus();
      }
    } else if (active === last || !container.contains(active)) {
      ev.preventDefault();
      first.focus();
    }
  }

  function getUpgradeGroups(matches) {
    var groups = (state.data && Array.isArray(state.data.groups)) ? state.data.groups : [];
    var out = [];
    groups.forEach(function (g) {
      if (!g || !g.group) return;
      var st = state.upgradeStatusByGroup[g.group];
      if (st && st.ok !== false && matches(st)) {
        out.push({
          group: g.group,
          label: g.label || g.group,
          status: st
        });
      }
    });
    return out;
  }

  function getAvailableUpgradeGroups() {
    return getUpgradeGroups(function (st) { return st.available; });
  }

  // For a protocol this version cannot read: the known update of Dot Bridge, or a check for one in More settings.
  function checkForNewerApp() {
    var known = state.appUpdateStatus;
    if (known && known.ok !== false && known.available) {
      openAppUpdateModal(false);
      return;
    }
    openSettingsModal(false);
    runManualUpdateCheck();
  }

  // Puts a banner into its slot. It is built at every refresh and nearly always says the same: then the one on
  // screen stays. The entrance animation is for a banner that was not there before.
  function placeBanner(slotEl, banner) {
    var shown = slotEl.classList.contains("is-hidden-el") ? null : slotEl.firstElementChild;
    banner.dotBridgeSig = JSON.stringify([DotBridgeI18n.lang(), banner.className, banner.textContent]);
    if (shown && shown.dotBridgeSig === banner.dotBridgeSig) return;
    if (shown) banner.classList.add("is-no-anim");
    clearChildren(slotEl);
    slotEl.appendChild(banner);
    slotEl.classList.remove("is-hidden-el");
  }

  function renderUpgradeBanner() {
    if (!upgradeBannerSlotEl) return;
    upgradeBannerSlotEl.setAttribute("aria-label", U("banner_region_aria"));

    var available = getAvailableUpgradeGroups();
    var newer = getUpgradeGroups(function (st) { return st.classification === "newer-major"; });
    if ((!available.length && !newer.length) || state.upgradeBannerCollapsed) {
      upgradeBannerSlotEl.classList.add("is-hidden-el");
      clearChildren(upgradeBannerSlotEl);
      return;
    }

    var anyCanUpgrade = available.some(function (item) {
      return Boolean(item.status && item.status.can_upgrade);
    });

    var banner = document.createElement("div");
    banner.className = "upgrade-banner" + (anyCanUpgrade ? "" : " is-readonly");

    var topRow = document.createElement("div");
    topRow.className = "upgrade-banner-top";

    var iconWrap = document.createElement("span");
    iconWrap.className = "upgrade-banner-icon";
    iconWrap.setAttribute("aria-hidden", "true");
    var iconSvg = cloneTemplateIcon("icon-upgrade-tpl");
    if (iconSvg) iconWrap.appendChild(iconSvg);
    topRow.appendChild(iconWrap);

    var copyCol = document.createElement("div");
    copyCol.className = "upgrade-banner-copy";

    var titleEl = document.createElement("div");
    titleEl.className = "upgrade-banner-title";

    var newerText = newer.length === 1
      ? U("banner_newer", { group: newer[0].label })
      : U("banner_multi_newer", { n: newer.length });
    var reasonText = "";
    var unsupported = false;
    if (!available.length) {
      titleEl.textContent = newerText;
    } else if (available.length === 1) {
      var single = available[0];
      var st = single.status;
      var targetVer = typeof st.target_version === "string" ? st.target_version.trim() : "";
      unsupported = st.supported === false && !targetVer;
      if (unsupported) {
        titleEl.textContent = U("banner_unsupported", { group: single.label });
      } else if (targetVer) {
        titleEl.textContent = U("banner_can_upgrade", {
          group: single.label,
          version: targetVer
        });
      } else {
        titleEl.textContent = U("banner_can_upgrade_nover", { group: single.label });
      }
      if (unsupported) {
        reasonText = U("banner_update_app");  // the title has said what is wrong
      } else if (!st.can_upgrade) {
        reasonText = upgradeReasonText(st.reason, st.reason_code)
          || (st.supported === false ? U("reason_unsupported_fallback") : U("banner_all_no_push"));
      }
    } else {
      titleEl.textContent = U("banner_multi_upgrade", { n: available.length });
      if (!anyCanUpgrade) {
        reasonText = U("banner_all_no_push");
      }
    }
    copyCol.appendChild(titleEl);

    if (available.length && newer.length) {
      reasonText = (reasonText ? reasonText + " " : "") + newerText;
    }
    if (reasonText) {
      var reasonEl = document.createElement("div");
      reasonEl.className = "upgrade-banner-reason";
      reasonEl.textContent = reasonText;
      copyCol.appendChild(reasonEl);
    }

    topRow.appendChild(copyCol);

    var collapseBtn = document.createElement("button");
    collapseBtn.className = "upgrade-banner-collapse";
    collapseBtn.type = "button";
    collapseBtn.textContent = "✕";
    collapseBtn.title = U("banner_collapse_aria");
    collapseBtn.setAttribute("aria-label", U("banner_collapse_aria"));
    collapseBtn.addEventListener("click", function () {
      state.upgradeBannerCollapsed = true;
      renderUpgradeBanner();
      if (state.data) {
        state.lastRenderSig = computeDrawerSignature(state.data, state.chatTarget);
      }
    });
    topRow.appendChild(collapseBtn);

    banner.appendChild(topRow);

    if (available.length) {
      var actionRow = document.createElement("div");
      actionRow.className = "upgrade-banner-actions";
      var viewBtn = document.createElement("button");
      viewBtn.className = "upgrade-banner-btn";
      viewBtn.type = "button";
      viewBtn.textContent = unsupported ? AU("settings_check_btn") : U("banner_view_update");
      viewBtn.addEventListener("click", function () {
        if (unsupported) checkForNewerApp();
        else openUpgradeModal(null, false);
      });
      actionRow.appendChild(viewBtn);
      banner.appendChild(actionRow);
    }

    placeBanner(upgradeBannerSlotEl, banner);
  }

  function fetchUpgradeStatusForGroup(groupKey, force) {
    if (!groupKey) return Promise.resolve(null);
    if (!window.DotBridgeData || typeof window.DotBridgeData.upgradeBridgeStatus !== "function") {
      return Promise.resolve(null);
    }
    var existing = state.upgradeStatusByGroup[groupKey];
    if (!force && existing && existing.ok !== undefined) {
      return Promise.resolve(existing);
    }
    var seq = (state.upgradeStatusSeq[groupKey] || 0) + 1;
    state.upgradeStatusSeq[groupKey] = seq;

    return Promise.resolve(window.DotBridgeData.upgradeBridgeStatus(groupKey)).then(function (res) {
      if (state.upgradeStatusSeq[groupKey] !== seq) return res;
      if (state.data && !findGroupByKey(groupKey)) return null;
      var normalized = (res && typeof res === "object")
        ? res
        : { ok: false, available: false, can_upgrade: false };
      state.upgradeStatusByGroup[groupKey] = normalized;
      renderUpgradeBanner();
      if (state.data && !state.renamingGroup) {
        renderGroups(state.data.groups);
        state.lastRenderSig = computeDrawerSignature(state.data, state.chatTarget);
      }
      return normalized;
    }, function () {
      if (state.upgradeStatusSeq[groupKey] !== seq) return null;
      state.upgradeStatusByGroup[groupKey] = { ok: false, available: false, can_upgrade: false };
      renderUpgradeBanner();
      return null;
    });
  }

  function refreshUpgradeStatuses(groups, force) {
    var list = Array.isArray(groups) ? groups : [];
    var valid = {};
    list.forEach(function (g) {
      if (g && g.group) valid[g.group] = true;
    });
    Object.keys(state.upgradeStatusByGroup).forEach(function (k) {
      if (!valid[k]) {
        delete state.upgradeStatusByGroup[k];
        delete state.upgradeStatusSeq[k];
      }
    });
    list.forEach(function (g) {
      if (g && g.group) {
        fetchUpgradeStatusForGroup(g.group, Boolean(force));
      }
    });
    renderUpgradeBanner();
  }

  // The backend writes a group's reason in the language of the moment: a switch fetches again the statuses that
  // carry one, for the banner and for an open modal, whose entries keep the reason they were opened with. A
  // reason with a known code is worded by this page and needs no request.
  DotBridgeI18n.onChange(function () {
    if (!state.data) return;
    var flow = state.upgradeFlow;
    var session = flow.session;
    reloadUpgradePreviews();
    var keys = Object.keys(state.upgradeStatusByGroup).filter(function (key) {
      var st = state.upgradeStatusByGroup[key];
      return Boolean(st && typeof st.reason === "string" && st.reason.trim() && !isKnownUpgradeReason(st.reason_code));
    });
    if (!keys.length) return;
    Promise.all(keys.map(function (key) { return fetchUpgradeStatusForGroup(key, true); })).then(function () {
      if (!flow.open || session !== flow.session) return;
      keys.forEach(function (key) {
        var entry = flow.entries[key];
        var st = state.upgradeStatusByGroup[key];
        if (!entry || !st || st.ok === false) return;
        entry.reason = (typeof st.reason === "string" && st.reason.trim()) ? st.reason.trim() : "";
        entry.reasonCode = typeof st.reason_code === "string" ? st.reason_code : "";
      });
      renderUpgradeModal();
    });
  });

  function createUnifiedDiffEl(diffText, isFull) {
    var box = document.createElement("div");
    box.className = "upgrade-diff-box" + (isFull ? " upgrade-diff-box--full" : "");
    var raw = typeof diffText === "string" ? diffText : "";
    var lines = raw.split(/\r?\n/);
    if (lines.length && lines[lines.length - 1] === "") {
      lines.pop();
    }
    lines.forEach(function (line) {
      var row = document.createElement("div");
      var cls = "upgrade-diff-line";
      if (line.indexOf("--- ") === 0 || line.indexOf("+++ ") === 0) {
        cls += " upgrade-diff-line--meta";
      } else if (line.indexOf("@@") === 0) {
        cls += " diff-line--hunk";
      } else if (line.charAt(0) === "+") {
        cls += " diff-line--add";
      } else if (line.charAt(0) === "-") {
        cls += " diff-line--del";
      } else {
        cls += " diff-line--ctx";
      }
      row.className = cls;
      row.textContent = line.length ? line : " ";
      box.appendChild(row);
    });
    return box;
  }

  function createTextBlockEl(rawText) {
    var pre = document.createElement("pre");
    var hasText = typeof rawText === "string" && rawText.length > 0;
    pre.className = "upgrade-text-block" + (hasText ? "" : " is-empty");
    pre.textContent = hasText ? rawText : U("text_empty");
    return pre;
  }

  function countUnresolvedConflicts(preview) {
    var conflicts = (preview && preview.merge && preview.merge.groups && Array.isArray(preview.merge.groups.conflict))
      ? preview.merge.groups.conflict
      : [];
    var n = 0;
    conflicts.forEach(function (c) {
      if (c && !c.choice) n += 1;
    });
    return n;
  }

  function countChosenGroupConflicts(preview) {
    var conflicts = (preview && preview.merge && preview.merge.groups && Array.isArray(preview.merge.groups.conflict))
      ? preview.merge.groups.conflict
      : [];
    var n = 0;
    conflicts.forEach(function (c) {
      if (c && c.choice === "group") n += 1;
    });
    return n;
  }

  // A failure kept in an upgrade entry: the backend's text, or {fallback: key} when the backend gave none, so our
  // own sentence is written in the language of the moment (a switch redraws an open modal).
  function upgradeFailureText(failure) {
    return failure && typeof failure === "object" ? U(failure.fallback) : (failure || "");
  }

  function getEntryStateInfo(entry) {
    if (!entry) {
      return { kind: "loading", chip: U("chip_loading"), tone: "loading", canRetry: false, title: "" };
    }
    if (!entry.canUpgrade) {
      if (entry.supported === false) {
        var unsupReason = upgradeReasonText(entry.reason, entry.reasonCode) || U("reason_unsupported_fallback");
        return { kind: "unsupported", chip: U("chip_unsupported"), tone: "no-push", canRetry: false, title: unsupReason };
      }
      return {
        kind: "no-push",
        chip: U("chip_no_push"),
        tone: "no-push",
        canRetry: false,
        title: upgradeReasonText(entry.reason, entry.reasonCode) || U("chip_no_push")
      };
    }
    if (entry.confirmState === "upgrading") {
      return { kind: "upgrading", chip: U("chip_upgrading"), tone: "upgrading", canRetry: false, title: U("progress_pushing") };
    }
    if (entry.confirmState === "done") {
      var fullSha = (entry.confirmSuccess && typeof entry.confirmSuccess.sha === "string") ? entry.confirmSuccess.sha : "";
      var shortSha = fullSha ? fullSha.slice(0, 7) : "";
      return {
        kind: "done",
        chip: shortSha ? U("chip_upgraded_sha", { sha: shortSha }) : U("chip_upgraded"),
        tone: "done",
        canRetry: false,
        title: fullSha || U("chip_upgraded")
      };
    }
    if (entry.confirmState === "failed") {
      var failReason = upgradeFailureText(entry.confirmError) || U("error_confirm_fallback");
      // The chip only says it failed (a sentence would run under the retry button in the narrow sidebar); the
      // reason is its tip and stands in full in the error card of the expanded group.
      return {
        kind: "failed",
        chip: T("notices.upgrade_failed_chip"),
        tone: "failed",
        canRetry: true,
        title: failReason
      };
    }
    if (entry.loading && !entry.preview) {
      return { kind: "loading", chip: U("chip_loading"), tone: "loading", canRetry: false, title: U("modal_loading") };
    }
    if (entry.previewError && !entry.preview) {
      return {
        kind: "preview-error",
        chip: U("chip_preview_err"),
        tone: "failed",
        canRetry: true,
        title: upgradeFailureText(entry.previewError)
      };
    }
    if (entry.preview) {
      var prev = entry.preview;
      var unresolved = countUnresolvedConflicts(prev);
      var merge = (prev.merge && typeof prev.merge === "object") ? prev.merge : {};
      var mode = merge.mode || "standard";
      var keepList = (merge.groups && Array.isArray(merge.groups.keep)) ? merge.groups.keep : [];
      var keepCount = (merge.counts && typeof merge.counts.keep === "number") ? merge.counts.keep : keepList.length;

      if (unresolved > 0) {
        return { kind: "conflict", chip: U("chip_conflict", { n: unresolved }), tone: "conflict", canRetry: false, title: "" };
      }
      if (mode === "overwrite" || (typeof prev.overwrite_warning === "string" && prev.overwrite_warning.trim())) {
        return {
          kind: "overwrite",
          chip: U("chip_overwrite"),
          tone: "overwrite",
          canRetry: false,
          title: (typeof prev.overwrite_warning === "string" && prev.overwrite_warning.trim()) ? prev.overwrite_warning.trim() : U("overwrite_fallback")
        };
      }
      if (prev.can_confirm !== true) {
        return { kind: "no-diff", chip: U("chip_no_diff"), tone: "no-push", canRetry: false, title: U("footer_no_diff") };
      }
      if (mode === "three-way") {
        var keptTotal = keepCount + countChosenGroupConflicts(prev);
        if (keptTotal > 0) {
          return { kind: "keep", chip: U("chip_keep", { n: keptTotal }), tone: "keep", canRetry: false, title: "" };
        }
      }
      return { kind: "standard", chip: U("chip_standard"), tone: "standard", canRetry: false, title: "" };
    }
    return { kind: "loading", chip: U("chip_loading"), tone: "loading", canRetry: false, title: U("modal_loading") };
  }

  function isEntryEligibleForConfirm(entry) {
    if (!entry || !entry.canUpgrade) return false;
    if (entry.status && (entry.status.readonly || entry.status.has_push === false || entry.status.can_upgrade === false)) {
      return false;
    }
    if (entry.confirmState === "done" || entry.confirmState === "upgrading" || entry.confirmState === "failed") {
      return false;
    }
    if (entry.loading || entry.updatingChoice || entry.previewError) return false;
    var prev = entry.preview;
    if (!prev || prev.ok === false || prev.can_confirm !== true) return false;
    if (typeof prev.preview_hash !== "string" || !prev.preview_hash.length) return false;
    if (countUnresolvedConflicts(prev) > 0) return false;
    return true;
  }

  function getEligibleUpgradeKeys() {
    var flow = state.upgradeFlow;
    if (!flow.open) return [];
    return flow.order.filter(function (key) {
      return isEntryEligibleForConfirm(flow.entries[key]);
    });
  }

  function getConflictUpgradeKeys() {
    var flow = state.upgradeFlow;
    if (!flow.open) return [];
    return flow.order.filter(function (key) {
      var entry = flow.entries[key];
      return Boolean(
        entry &&
        entry.canUpgrade &&
        entry.confirmState !== "done" &&
        entry.preview &&
        countUnresolvedConflicts(entry.preview) > 0
      );
    });
  }

  function getLoadingUpgradeKeys() {
    var flow = state.upgradeFlow;
    if (!flow.open) return [];
    return flow.order.filter(function (key) {
      var entry = flow.entries[key];
      if (!entry || !entry.canUpgrade || entry.confirmState === "done") return false;
      return Boolean(entry.loading || entry.updatingChoice || (!entry.previewLoaded && !entry.previewError));
    });
  }

  function getPreviewErrorUpgradeKeys() {
    var flow = state.upgradeFlow;
    if (!flow.open) return [];
    return flow.order.filter(function (key) {
      var entry = flow.entries[key];
      return Boolean(entry && entry.canUpgrade && entry.confirmState !== "done" && entry.previewError && !entry.preview);
    });
  }

  function canOpenUpgradeConfirm() {
    var flow = state.upgradeFlow;
    if (!flow.open || flow.statusLoading || flow.confirming) return false;
    if (getLoadingUpgradeKeys().length > 0) return false;
    return getEligibleUpgradeKeys().length > 0;
  }

  function choicesDifferFromPreview(entry) {
    if (!entry || !entry.preview) return true;
    var prev = entry.preview;
    var wanted = entry.choices || {};
    var prevChoices = (prev.choices && typeof prev.choices === "object") ? prev.choices : {};
    var conflicts = (prev.merge && prev.merge.groups && Array.isArray(prev.merge.groups.conflict))
      ? prev.merge.groups.conflict
      : [];
    var allIds = {};
    Object.keys(wanted).forEach(function (k) { allIds[k] = true; });
    Object.keys(prevChoices).forEach(function (k) { allIds[k] = true; });
    conflicts.forEach(function (c) {
      if (c && c.id) allIds[c.id] = true;
    });
    var ids = Object.keys(allIds);
    for (var i = 0; i < ids.length; i += 1) {
      var id = ids[i];
      var cur = wanted[id] || null;
      var matchedConflict = null;
      for (var j = 0; j < conflicts.length; j += 1) {
        if (conflicts[j] && conflicts[j].id === id) {
          matchedConflict = conflicts[j];
          break;
        }
      }
      var fromPrev = (matchedConflict && matchedConflict.choice) || prevChoices[id] || null;
      if (cur !== fromPrev) return true;
    }
    return false;
  }

  function findUpgradeChoice(choiceKey) {
    if (!choiceKey || !upgradeModalBodyEl) return null;
    return Array.prototype.find.call(upgradeModalBodyEl.querySelectorAll("[data-upgrade-choice]"), function (btn) {
      return btn.getAttribute("data-upgrade-choice") === choiceKey;
    }) || null;
  }

  function handleConflictChoice(groupKey, itemId, side) {
    var flow = state.upgradeFlow;
    var entry = groupKey && flow.entries[groupKey];
    if (!flow.open || !entry || !entry.canUpgrade || flow.confirming) return;
    if (entry.loading || entry.updatingChoice || entry.confirmState === "done" || entry.confirmState === "upgrading") return;
    if (!itemId || (side !== "group" && side !== "template")) return;
    if (entry.choices[itemId] === side && !entry.confirmError && !entry.previewError) return;
    var nextChoices = Object.assign({}, entry.choices);
    nextChoices[itemId] = side;
    entry.choices = nextChoices;
    entry.choiceDirty = true;
    var savedScroll = upgradeModalBodyEl ? upgradeModalBodyEl.scrollTop : 0;
    var choiceKey = groupKey + "::" + itemId + ":" + side;
    var pressed = findUpgradeChoice(choiceKey);
    requestUpgradePreview(groupKey, nextChoices, {
      isChoiceUpdate: true,
      restoreScrollTop: savedScroll,
      focusChoiceKey: choiceKey,
      choiceTop: pressed ? pressed.getBoundingClientRect().top : null
    });
  }

  function buildUpgradeItemCard(groupKey, kind, item) {
    var flow = state.upgradeFlow;
    var entry = flow.entries[groupKey];
    var isConflict = kind === "conflict";
    var currentChoice = isConflict ? (item.choice || (entry && entry.choices[item.id]) || null) : null;
    var isResolved = Boolean(isConflict && (currentChoice === "group" || currentChoice === "template"));

    var card = document.createElement("article");
    card.className = "upgrade-item-card upgrade-item-card--" + kind + (isResolved ? " is-resolved" : "");

    var head = document.createElement("div");
    head.className = "upgrade-item-head";

    var loc = document.createElement("div");
    loc.className = "upgrade-item-loc";

    var pathEl = document.createElement("span");
    pathEl.className = "upgrade-item-path";
    pathEl.textContent = item.path || "";
    loc.appendChild(pathEl);

    if (typeof item.line === "number" && isFinite(item.line)) {
      var lineEl = document.createElement("span");
      lineEl.className = "upgrade-item-line";
      lineEl.textContent = U("line_num", { line: item.line });
      loc.appendChild(lineEl);
    }

    head.appendChild(loc);

    if (isConflict) {
      var badge = document.createElement("span");
      badge.className = "upgrade-conflict-badge" + (isResolved ? " is-resolved" : "");
      if (currentChoice === "group") {
        badge.textContent = U("conflict_chosen_group");
      } else if (currentChoice === "template") {
        badge.textContent = U("conflict_chosen_template");
      } else {
        badge.textContent = U("conflict_pending");
      }
      head.appendChild(badge);
    }

    card.appendChild(head);

    /* Original vs Group vs Template comparison (side by side when wide, stacked when narrow) */
    var grid = document.createElement("div");
    grid.className = "upgrade-compare-grid";

    var origCol = document.createElement("div");
    origCol.className = "upgrade-compare-col";
    var origHead = document.createElement("div");
    origHead.className = "upgrade-compare-col-head";
    var origLabel = document.createElement("span");
    origLabel.className = "upgrade-compare-label";
    origLabel.textContent = U("col_original");
    origHead.appendChild(origLabel);
    origCol.appendChild(origHead);
    origCol.appendChild(createTextBlockEl(item.original));
    grid.appendChild(origCol);

    var groupCol = document.createElement("div");
    groupCol.className = "upgrade-compare-col" + (isConflict && currentChoice === "group" ? " is-chosen" : "");
    var groupHead = document.createElement("div");
    groupHead.className = "upgrade-compare-col-head";
    var groupLabel = document.createElement("span");
    groupLabel.className = "upgrade-compare-label";
    groupLabel.textContent = U("col_group");
    groupHead.appendChild(groupLabel);
    var hasGroupDiff = typeof item.group_diff === "string" && item.group_diff.trim().length > 0;
    if (!hasGroupDiff) {
      var groupSame = document.createElement("span");
      groupSame.className = "upgrade-compare-same";
      groupSame.textContent = U("col_same");
      groupHead.appendChild(groupSame);
    }
    groupCol.appendChild(groupHead);
    groupCol.appendChild(createTextBlockEl(item.group));
    if (hasGroupDiff) {
      groupCol.appendChild(createUnifiedDiffEl(item.group_diff, false));
    }
    grid.appendChild(groupCol);

    var tplCol = document.createElement("div");
    tplCol.className = "upgrade-compare-col" + (isConflict && currentChoice === "template" ? " is-chosen" : "");
    var tplHead = document.createElement("div");
    tplHead.className = "upgrade-compare-col-head";
    var tplLabel = document.createElement("span");
    tplLabel.className = "upgrade-compare-label";
    tplLabel.textContent = U("col_template");
    tplHead.appendChild(tplLabel);
    var hasTplDiff = typeof item.template_diff === "string" && item.template_diff.trim().length > 0;
    if (!hasTplDiff) {
      var tplSame = document.createElement("span");
      tplSame.className = "upgrade-compare-same";
      tplSame.textContent = U("col_same");
      tplHead.appendChild(tplSame);
    }
    tplCol.appendChild(tplHead);
    tplCol.appendChild(createTextBlockEl(item.template));
    if (hasTplDiff) {
      tplCol.appendChild(createUnifiedDiffEl(item.template_diff, false));
    }
    grid.appendChild(tplCol);

    card.appendChild(grid);

    /* Conflict resolution buttons */
    if (isConflict) {
      var choiceRow = document.createElement("div");
      choiceRow.className = "upgrade-choice-row";
      var choiceDisabled = Boolean(
        flow.confirming ||
        !entry ||
        entry.loading ||
        entry.updatingChoice ||
        entry.confirmState === "done" ||
        entry.confirmState === "upgrading"
      );

      var keepBtn = document.createElement("button");
      keepBtn.type = "button";
      keepBtn.className = "upgrade-choice-btn" + (currentChoice === "group" ? " is-selected" : "");
      keepBtn.setAttribute("data-upgrade-choice", groupKey + "::" + String(item.id || "") + ":group");
      keepBtn.setAttribute("aria-pressed", currentChoice === "group" ? "true" : "false");
      keepBtn.disabled = choiceDisabled;
      keepBtn.textContent = U("choose_group");
      keepBtn.addEventListener("click", function () {
        handleConflictChoice(groupKey, item.id, "group");
      });

      var tplBtn = document.createElement("button");
      tplBtn.type = "button";
      tplBtn.className = "upgrade-choice-btn" + (currentChoice === "template" ? " is-selected" : "");
      tplBtn.setAttribute("data-upgrade-choice", groupKey + "::" + String(item.id || "") + ":template");
      tplBtn.setAttribute("aria-pressed", currentChoice === "template" ? "true" : "false");
      tplBtn.disabled = choiceDisabled;
      tplBtn.textContent = U("choose_template");
      tplBtn.addEventListener("click", function () {
        handleConflictChoice(groupKey, item.id, "template");
      });

      choiceRow.appendChild(keepBtn);
      choiceRow.appendChild(tplBtn);

      if (entry && entry.updatingChoice) {
        var updNote = document.createElement("span");
        updNote.className = "upgrade-choice-updating";
        updNote.textContent = U("modal_updating");
        choiceRow.appendChild(updNote);
      }

      card.appendChild(choiceRow);
    }

    return card;
  }

  function buildUpgradeGroupDetailBody(entry) {
    var flow = state.upgradeFlow;
    var container = document.createElement("div");
    container.className = "upgrade-group-body";
    if (!entry.expanded) {
      container.classList.add("is-hidden-el");
      return container;
    }

    if (!entry.canUpgrade) {
      var roCard = document.createElement("div");
      roCard.className = "upgrade-readonly-card";
      var roTitle = document.createElement("div");
      roTitle.className = "upgrade-readonly-title";
      roTitle.textContent = entry.supported === false ? U("unsupported_body_title") : U("no_push_body_title");
      roCard.appendChild(roTitle);
      var roDesc = document.createElement("div");
      roDesc.className = "upgrade-readonly-desc";
      // reason_code "no_push" says the backend's reason is the title above; then the description explains it.
      roDesc.textContent = entry.supported === false
        ? (upgradeReasonText(entry.reason, entry.reasonCode) || U("reason_unsupported_fallback"))
        : (entry.reason && entry.reasonCode !== "no_push" ? upgradeReasonText(entry.reason, entry.reasonCode) : U("no_push_body_desc"));
      roCard.appendChild(roDesc);
      container.appendChild(roCard);
      return container;
    }

    var prev = entry.preview;
    var groupLabel = entry.label || getGroupLabel(entry.key) || entry.key;

    if (entry.loading && !prev) {
      var loadingBox = document.createElement("div");
      loadingBox.className = "upgrade-loading-box";
      loadingBox.textContent = U("modal_loading");
      container.appendChild(loadingBox);
      return container;
    }

    if (entry.previewError && !prev) {
      var loadErr = document.createElement("div");
      loadErr.className = "upgrade-error-card";
      var loadErrTxt = document.createElement("div");
      loadErrTxt.className = "upgrade-error-text";
      loadErrTxt.textContent = upgradeFailureText(entry.previewError);
      loadErr.appendChild(loadErrTxt);
      var loadErrActions = document.createElement("div");
      loadErrActions.className = "upgrade-error-actions";
      var loadRetryBtn = document.createElement("button");
      loadRetryBtn.type = "button";
      loadRetryBtn.className = "btn-soft";
      loadRetryBtn.disabled = Boolean(flow.confirming || entry.loading);
      loadRetryBtn.textContent = U("modal_repreview_btn");
      loadRetryBtn.addEventListener("click", function () {
        requestUpgradePreview(entry.key, entry.choices, { isChoiceUpdate: false });
      });
      loadErrActions.appendChild(loadRetryBtn);
      loadErr.appendChild(loadErrActions);
      container.appendChild(loadErr);
      return container;
    }

    if (!prev) {
      var waitBox = document.createElement("div");
      waitBox.className = "upgrade-loading-box";
      waitBox.textContent = U("modal_loading");
      container.appendChild(waitBox);
      return container;
    }

    var merge = (prev.merge && typeof prev.merge === "object") ? prev.merge : {};
    var mergeGroups = (merge.groups && typeof merge.groups === "object") ? merge.groups : {};
    var keepList = Array.isArray(mergeGroups.keep) ? mergeGroups.keep : [];
    var addList = Array.isArray(mergeGroups.add) ? mergeGroups.add : [];
    var conflictList = Array.isArray(mergeGroups.conflict) ? mergeGroups.conflict : [];
    var counts = (merge.counts && typeof merge.counts === "object")
      ? {
          keep: typeof merge.counts.keep === "number" ? merge.counts.keep : keepList.length,
          add: typeof merge.counts.add === "number" ? merge.counts.add : addList.length,
          conflict: typeof merge.counts.conflict === "number" ? merge.counts.conflict : conflictList.length
        }
      : { keep: keepList.length, add: addList.length, conflict: conflictList.length };

    /* Success card if this group succeeded */
    if (entry.confirmState === "done" && entry.confirmSuccess) {
      var succCard = document.createElement("div");
      succCard.className = "upgrade-success-card";
      var succIcon = document.createElement("span");
      succIcon.className = "upgrade-success-icon";
      succIcon.setAttribute("aria-hidden", "true");
      succIcon.textContent = "✓";
      succCard.appendChild(succIcon);

      var succCopy = document.createElement("div");
      succCopy.className = "upgrade-success-copy";
      var succTitle = document.createElement("div");
      succTitle.className = "upgrade-success-title";
      succTitle.textContent = U("success_title");
      succCopy.appendChild(succTitle);

      var succDetail = document.createElement("div");
      succDetail.className = "upgrade-success-detail";
      succDetail.appendChild(document.createTextNode(U("success_detail", {
        group: groupLabel,
        version: entry.confirmSuccess.version || prev.version || ""
      })));
      if (entry.confirmSuccess.sha) {
        var shaBadge = document.createElement("span");
        shaBadge.className = "upgrade-sha-badge";
        shaBadge.textContent = U("success_sha_prefix") + " " + String(entry.confirmSuccess.sha).slice(0, 7);
        shaBadge.title = String(entry.confirmSuccess.sha);
        succDetail.appendChild(shaBadge);
      }
      succCopy.appendChild(succDetail);
      succCard.appendChild(succCopy);
      container.appendChild(succCard);
    }

    /* Confirm progress box for this group */
    if (entry.confirmState === "upgrading") {
      var progBox = document.createElement("div");
      progBox.className = "sheet-progress";
      progBox.textContent = U("progress_pushing");
      container.appendChild(progBox);
    }

    /* Confirm error or re-preview error box */
    var activeErr = entry.confirmError || entry.previewError;
    if (activeErr) {
      var errCard = document.createElement("div");
      errCard.className = "upgrade-error-card";
      var errTxt = document.createElement("div");
      errTxt.className = "upgrade-error-text";
      errTxt.textContent = upgradeFailureText(activeErr);
      errCard.appendChild(errTxt);
      var errAct = document.createElement("div");
      errAct.className = "upgrade-error-actions";
      var inlineRetryBtn = document.createElement("button");
      inlineRetryBtn.type = "button";
      inlineRetryBtn.className = "btn-soft";
      inlineRetryBtn.disabled = Boolean(flow.confirming || entry.loading || entry.updatingChoice);
      inlineRetryBtn.textContent = U("modal_repreview_btn");
      inlineRetryBtn.addEventListener("click", function () {
        entry.confirmState = "idle";
        entry.confirmError = "";
        requestUpgradePreview(entry.key, entry.choices, { isChoiceUpdate: false });
      });
      errAct.appendChild(inlineRetryBtn);
      errCard.appendChild(errAct);
      container.appendChild(errCard);
    }

    /* Version + branch + release notes */
    var notesCard = document.createElement("div");
    notesCard.className = "upgrade-notes-card";
    var notesHead = document.createElement("div");
    notesHead.className = "upgrade-notes-head";

    if (prev.version) {
      var verPill = document.createElement("span");
      verPill.className = "upgrade-ver-pill";
      verPill.textContent = U("version_target", { version: prev.version });
      notesHead.appendChild(verPill);
    }
    if (merge.original_version) {
      var basePill = document.createElement("span");
      basePill.className = "upgrade-mode-pill";
      basePill.textContent = U("version_base", { version: merge.original_version });
      notesHead.appendChild(basePill);
    }
    if (prev.branch) {
      var branchPill = document.createElement("span");
      branchPill.className = "upgrade-mode-pill";
      branchPill.textContent = U("branch_label", { branch: prev.branch });
      notesHead.appendChild(branchPill);
    }
    var modePill = document.createElement("span");
    modePill.className = "upgrade-mode-pill" + (merge.mode === "overwrite" ? " is-overwrite" : "");
    if (merge.mode === "three-way") {
      modePill.textContent = U("mode_three_way");
    } else if (merge.mode === "overwrite") {
      modePill.textContent = U("mode_overwrite");
    } else {
      modePill.textContent = U("mode_standard");
    }
    notesHead.appendChild(modePill);
    notesCard.appendChild(notesHead);

    if (typeof prev.notes === "string" && prev.notes.trim()) {
      var notesTxt = document.createElement("div");
      notesTxt.className = "upgrade-notes-text";
      notesTxt.textContent = prev.notes.trim();
      notesCard.appendChild(notesTxt);
    }
    container.appendChild(notesCard);

    /* Per-group merge summary */
    var sumCard = document.createElement("div");
    sumCard.className = "upgrade-summary-card";
    var sumTxt = document.createElement("div");
    sumTxt.className = "upgrade-summary-text";
    var toChoose = countUnresolvedConflicts(prev);
    sumTxt.textContent = joinSentences([
      counts.keep > 0 ? TN("shell.upgrade_parts_kept", counts.keep) : "",
      counts.add > 0 ? TN("shell.upgrade_parts_added", counts.add) : "",
      toChoose > 0 ? TN("shell.upgrade_parts_to_choose", toChoose) : ""
    ]) || U("file_unchanged");
    sumCard.appendChild(sumTxt);

    var chipRow = document.createElement("div");
    chipRow.className = "upgrade-count-chips";
    [
      { cls: counts.keep > 0 ? "upgrade-count-chip--keep" : "upgrade-count-chip--zero", text: U("count_keep", { n: counts.keep }) },
      { cls: counts.add > 0 ? "upgrade-count-chip--add" : "upgrade-count-chip--zero", text: U("count_add", { n: counts.add }) },
      { cls: counts.conflict > 0 ? "upgrade-count-chip--conflict" : "upgrade-count-chip--zero", text: U("count_conflict", { n: counts.conflict }) }
    ].forEach(function (c) {
      var chip = document.createElement("span");
      chip.className = "upgrade-count-chip " + c.cls;
      chip.textContent = c.text;
      chipRow.appendChild(chip);
    });
    sumCard.appendChild(chipRow);
    container.appendChild(sumCard);

    /* Prominent overwrite warning when merge.mode === "overwrite" or overwrite_warning set */
    var owWarnText = typeof prev.overwrite_warning === "string" ? prev.overwrite_warning.trim() : "";
    if (merge.mode === "overwrite" || owWarnText) {
      var owBox = document.createElement("div");
      owBox.className = "upgrade-overwrite-warn";
      owBox.setAttribute("role", "alert");

      var owIcon = document.createElement("span");
      owIcon.className = "upgrade-overwrite-icon";
      owIcon.setAttribute("aria-hidden", "true");
      var warnSvg = cloneTemplateIcon("icon-warn-tpl");
      if (warnSvg) owIcon.appendChild(warnSvg);
      owBox.appendChild(owIcon);

      var owCopy = document.createElement("div");
      owCopy.className = "upgrade-overwrite-copy";
      var owTitle = document.createElement("div");
      owTitle.className = "upgrade-overwrite-title";
      owTitle.textContent = U("overwrite_title");
      owCopy.appendChild(owTitle);

      var owTextEl = document.createElement("div");
      owTextEl.className = "upgrade-overwrite-text";
      owTextEl.textContent = owWarnText || U("overwrite_fallback");
      owCopy.appendChild(owTextEl);

      owBox.appendChild(owCopy);
      container.appendChild(owBox);
    }

    /* Three sections in strict order: keep, add, conflict */
    var sectionDefs = [
      { kind: "keep", title: U("sec_keep"), count: counts.keep, items: keepList },
      { kind: "add", title: U("sec_add"), count: counts.add, items: addList },
      { kind: "conflict", title: U("sec_conflict"), count: counts.conflict, items: conflictList }
    ];

    sectionDefs.forEach(function (sec) {
      var sectionEl = document.createElement("section");
      sectionEl.className = "upgrade-section upgrade-section--" + sec.kind;

      var secHead = document.createElement("div");
      secHead.className = "upgrade-section-head";

      var secTitleWrap = document.createElement("div");
      secTitleWrap.className = "upgrade-section-title-wrap";
      var secDot = document.createElement("span");
      secDot.className = "upgrade-section-dot";
      secDot.setAttribute("aria-hidden", "true");
      secTitleWrap.appendChild(secDot);

      var secTitle = document.createElement("h3");
      secTitle.className = "upgrade-section-title";
      secTitle.textContent = sec.title;
      secTitleWrap.appendChild(secTitle);
      secHead.appendChild(secTitleWrap);

      var secCount = document.createElement("span");
      secCount.className = "upgrade-section-count";
      secCount.textContent = String(sec.count);
      secHead.appendChild(secCount);

      sectionEl.appendChild(secHead);

      if (!sec.items.length) {
        var emptyEl = document.createElement("div");
        emptyEl.className = "upgrade-section-empty";
        emptyEl.textContent = U("sec_empty");
        sectionEl.appendChild(emptyEl);
      } else {
        sec.items.forEach(function (item) {
          if (!item) return;
          sectionEl.appendChild(buildUpgradeItemCard(entry.key, sec.kind, item));
        });
      }

      container.appendChild(sectionEl);
    });

    /* Collapsed full diff section with the three file diffs */
    var diffsObj = (prev.diffs && typeof prev.diffs === "object") ? prev.diffs : {};
    // The group's own folder: the default group's or another's in .bridge/groups/ (the merged files say which).
    var mergedPaths = Object.keys((prev.merged_files && typeof prev.merged_files === "object") ? prev.merged_files : {});
    var anyPath = Object.keys(diffsObj)[0] || mergedPaths[0] || "";
    var groupFolder = anyPath.lastIndexOf("/") > 0 ? anyPath.slice(0, anyPath.lastIndexOf("/")) : ".bridge";
    var canonicalPaths = ["PROTOCOL.md", "TEMPLATE.md", "VERSION"].map(function (n) { return groupFolder + "/" + n; });
    var diffPaths = [];
    canonicalPaths.forEach(function (p) {
      if (Object.prototype.hasOwnProperty.call(diffsObj, p)) {
        diffPaths.push(p);
      }
    });
    Object.keys(diffsObj).sort().forEach(function (p) {
      if (diffPaths.indexOf(p) === -1) {
        diffPaths.push(p);
      }
    });
    if (!diffPaths.length) {
      diffPaths = canonicalPaths.slice();
    }
    var changedFileCount = diffPaths.filter(function (p) {
      return typeof diffsObj[p] === "string" && diffsObj[p].trim().length > 0;
    }).length;

    var fullDiffWrap = document.createElement("section");
    fullDiffWrap.className = "upgrade-full-diff-section";

    var fullDiffBtn = document.createElement("button");
    fullDiffBtn.type = "button";
    fullDiffBtn.className = "upgrade-collapse-btn";
    fullDiffBtn.setAttribute("aria-expanded", entry.fullDiffExpanded ? "true" : "false");

    var fullChev = document.createElement("span");
    fullChev.className = "upgrade-collapse-chev";
    fullChev.setAttribute("aria-hidden", "true");
    fullChev.textContent = entry.fullDiffExpanded ? "▾" : "▸";
    fullDiffBtn.appendChild(fullChev);

    var fullTitle = document.createElement("span");
    fullTitle.className = "upgrade-collapse-title";
    fullTitle.textContent = U("full_diff_title");
    fullDiffBtn.appendChild(fullTitle);

    var fullMeta = document.createElement("span");
    fullMeta.className = "upgrade-collapse-meta";
    fullMeta.textContent = U("full_diff_summary", {
      changed: changedFileCount,
      total: diffPaths.length
    });
    fullDiffBtn.appendChild(fullMeta);

    var fullDiffBody = document.createElement("div");
    fullDiffBody.className = "upgrade-full-diff-body" + (entry.fullDiffExpanded ? "" : " is-hidden-el");

    diffPaths.forEach(function (filePath) {
      var diffStr = typeof diffsObj[filePath] === "string" ? diffsObj[filePath] : "";
      var hasChange = diffStr.trim().length > 0;

      var fCard = document.createElement("div");
      fCard.className = "upgrade-file-diff-card";

      var fHead = document.createElement("div");
      fHead.className = "upgrade-file-diff-head";

      var fPath = document.createElement("span");
      fPath.className = "upgrade-file-diff-path";
      fPath.textContent = filePath;
      fHead.appendChild(fPath);

      var fTag = document.createElement("span");
      fTag.className = "upgrade-file-diff-tag" + (hasChange ? " is-changed" : "");
      fTag.textContent = hasChange ? U("file_changed") : U("file_unchanged");
      fHead.appendChild(fTag);

      fCard.appendChild(fHead);

      if (hasChange) {
        fCard.appendChild(createUnifiedDiffEl(diffStr, true));
      } else {
        var noChg = document.createElement("div");
        noChg.className = "upgrade-file-diff-empty";
        noChg.textContent = U("file_unchanged");
        fCard.appendChild(noChg);
      }

      fullDiffBody.appendChild(fCard);
    });

    fullDiffBtn.addEventListener("click", function () {
      entry.fullDiffExpanded = !entry.fullDiffExpanded;
      fullDiffBody.classList.toggle("is-hidden-el", !entry.fullDiffExpanded);
      fullChev.textContent = entry.fullDiffExpanded ? "▾" : "▸";
      fullDiffBtn.setAttribute("aria-expanded", entry.fullDiffExpanded ? "true" : "false");
    });

    fullDiffWrap.appendChild(fullDiffBtn);
    fullDiffWrap.appendChild(fullDiffBody);
    container.appendChild(fullDiffWrap);

    return container;
  }

  function renderUpgradeModal() {
    if (!upgradeModalEl || !upgradeModalBodyEl) return;
    var flow = state.upgradeFlow;
    var totalCount = flow.order.length;

    upgradeModalTitleEl.textContent = U("modal_title");
    upgradeModalCloseBtnEl.setAttribute("aria-label", U("modal_close"));
    upgradeModalCloseBtnEl.disabled = Boolean(flow.confirming);

    var subText = totalCount === 1
      ? U("modal_sub_single")
      : (totalCount > 1 ? U("modal_sub_count", { n: totalCount }) : "");
    upgradeModalSubEl.textContent = subText;
    upgradeModalSubEl.title = subText;

    clearChildren(upgradeModalBodyEl);

    if (flow.statusLoading && !totalCount) {
      var initLoading = document.createElement("div");
      initLoading.className = "upgrade-loading-box";
      initLoading.textContent = U("modal_loading");
      upgradeModalBodyEl.appendChild(initLoading);
    } else if (!totalCount) {
      var emptyBox = document.createElement("div");
      emptyBox.className = "upgrade-loading-box";
      emptyBox.textContent = U("modal_empty");
      upgradeModalBodyEl.appendChild(emptyBox);
    } else {
      /* Tally states across all listed groups */
      var stats = {
        ready: 0,
        conflict: 0,
        noPush: 0,
        unsupported: 0,
        loading: 0,
        previewErr: 0,
        noDiff: 0,
        done: 0,
        failed: 0
      };
      var infoByKey = {};
      flow.order.forEach(function (key) {
        var entry = flow.entries[key];
        var info = getEntryStateInfo(entry);
        infoByKey[key] = info;
        if (info.kind === "standard" || info.kind === "keep" || info.kind === "overwrite") {
          stats.ready += 1;
        } else if (info.kind === "conflict") {
          stats.conflict += 1;
        } else if (info.kind === "no-push") {
          stats.noPush += 1;
        } else if (info.kind === "unsupported") {
          stats.unsupported += 1;
        } else if (info.kind === "loading") {
          stats.loading += 1;
        } else if (info.kind === "preview-error") {
          stats.previewErr += 1;
        } else if (info.kind === "no-diff") {
          stats.noDiff += 1;
        } else if (info.kind === "done") {
          stats.done += 1;
        } else if (info.kind === "failed") {
          stats.failed += 1;
        }
      });

      /* Top summary line */
      var summarySegments = [];
      if (stats.ready > 0) summarySegments.push({ text: U("summary_ready", { n: stats.ready }), tone: "ready" });
      if (stats.conflict > 0) summarySegments.push({ text: TN("shell.upgrade_need_choices", stats.conflict), tone: "conflict" });
      if (stats.done > 0) summarySegments.push({ text: U("summary_done", { n: stats.done }), tone: "done" });
      if (stats.failed > 0) summarySegments.push({ text: U("summary_failed", { n: stats.failed }), tone: "failed" });
      if (stats.noPush > 0) summarySegments.push({ text: U("summary_no_push", { n: stats.noPush }), tone: "muted" });
      if (stats.unsupported > 0) summarySegments.push({ text: U("summary_unsupported", { n: stats.unsupported }), tone: "muted" });
      if (stats.loading > 0) summarySegments.push({ text: U("summary_loading", { n: stats.loading }), tone: "muted" });
      if (stats.previewErr > 0) summarySegments.push({ text: U("summary_preview_err", { n: stats.previewErr }), tone: "failed" });
      if (stats.noDiff > 0) summarySegments.push({ text: U("summary_no_diff", { n: stats.noDiff }), tone: "muted" });

      // After an upgrade the result card below says it.
      if (summarySegments.length && !flow.batchSummary) {
        var overviewBar = document.createElement("div");
        overviewBar.className = "upgrade-overview-bar";
        var overviewLine = document.createElement("div");
        overviewLine.className = "upgrade-overview-line";
        summarySegments.forEach(function (seg, idx) {
          if (idx > 0) {
            var sep = document.createElement("span");
            sep.className = "upgrade-overview-sep";
            sep.setAttribute("aria-hidden", "true");
            sep.textContent = " · ";
            overviewLine.appendChild(sep);
          }
          var segEl = document.createElement("span");
          segEl.className = "upgrade-overview-seg upgrade-overview-seg--" + seg.tone;
          segEl.textContent = seg.text;
          overviewLine.appendChild(segEl);
        });
        overviewBar.appendChild(overviewLine);
        upgradeModalBodyEl.appendChild(overviewBar);
      }

      /* Batch completion summary card ("成功 X 个，失败 Y 个，跳过 Z 个") */
      if (flow.batchSummary) {
        var bs = flow.batchSummary;
        var batchTone = bs.failed === 0 && bs.succeeded > 0
          ? "is-all-ok"
          : (bs.succeeded === 0 && bs.failed > 0 ? "is-all-fail" : "is-partial");
        var batchCard = document.createElement("div");
        batchCard.className = "upgrade-batch-summary " + batchTone;
        batchCard.setAttribute("role", "status");

        var batchIcon = document.createElement("span");
        batchIcon.className = "upgrade-batch-summary-icon";
        batchIcon.setAttribute("aria-hidden", "true");
        batchIcon.textContent = bs.failed === 0 && bs.succeeded > 0 ? "✓" : (bs.succeeded === 0 && bs.failed > 0 ? "✕" : "!");
        batchCard.appendChild(batchIcon);

        var batchText = document.createElement("div");
        batchText.className = "upgrade-batch-summary-text";
        batchText.textContent = U("batch_result_summary", {
          ok: bs.succeeded,
          fail: bs.failed,
          skip: bs.skipped
        });
        batchCard.appendChild(batchText);
        upgradeModalBodyEl.appendChild(batchCard);
      }

      /* Collapsible per-group sections */
      var listWrap = document.createElement("div");
      listWrap.className = "upgrade-group-list";

      flow.order.forEach(function (key) {
        var entry = flow.entries[key];
        if (!entry) return;
        var info = infoByKey[key] || getEntryStateInfo(entry);

        var card = document.createElement("section");
        card.className = "upgrade-group-card" +
          (entry.expanded ? " is-expanded" : "") +
          (info.kind === "done" ? " is-done" : "") +
          (info.kind === "failed" || info.kind === "preview-error" ? " is-failed" : "") +
          (info.kind === "upgrading" ? " is-upgrading" : "") +
          (!entry.canUpgrade ? " is-readonly" : "");
        card.setAttribute("data-upgrade-group", key);

        var headRow = document.createElement("div");
        headRow.className = "upgrade-group-head";

        var toggleBtn = document.createElement("button");
        toggleBtn.type = "button";
        toggleBtn.className = "upgrade-group-toggle";
        toggleBtn.setAttribute("data-upgrade-toggle", key);
        toggleBtn.setAttribute("aria-expanded", entry.expanded ? "true" : "false");

        var chev = document.createElement("span");
        chev.className = "upgrade-collapse-chev";
        chev.setAttribute("aria-hidden", "true");
        chev.textContent = entry.expanded ? "▾" : "▸";
        toggleBtn.appendChild(chev);

        var nameEl = document.createElement("span");
        nameEl.className = "upgrade-group-name";
        nameEl.textContent = entry.label || key;
        nameEl.title = entry.label !== key ? (entry.label + " (" + key + ")") : key;
        toggleBtn.appendChild(nameEl);

        var verStr = (entry.preview && entry.preview.version) || entry.targetVersion || "";
        if (verStr) {
          var verEl = document.createElement("span");
          verEl.className = "upgrade-group-ver";
          verEl.textContent = "v" + verStr;
          toggleBtn.appendChild(verEl);
        }

        var chipEl = document.createElement("span");
        chipEl.className = "upgrade-state-chip upgrade-state-chip--" + info.tone;
        chipEl.textContent = info.chip;
        if (info.title) {
          chipEl.title = info.title;
        }
        toggleBtn.appendChild(chipEl);

        toggleBtn.addEventListener("click", function () {
          toggleUpgradeGroup(key);
        });
        headRow.appendChild(toggleBtn);

        if (info.canRetry) {
          var headerRetryBtn = document.createElement("button");
          headerRetryBtn.type = "button";
          headerRetryBtn.className = "btn-soft upgrade-header-retry-btn";
          headerRetryBtn.disabled = Boolean(flow.confirming || entry.loading || entry.updatingChoice);
          headerRetryBtn.textContent = U("retry_btn");
          headerRetryBtn.addEventListener("click", function (ev) {
            ev.stopPropagation();
            retrySingleGroupUpgrade(key);
          });
          headRow.appendChild(headerRetryBtn);
        }

        card.appendChild(headRow);
        card.appendChild(buildUpgradeGroupDetailBody(entry));
        listWrap.appendChild(card);
      });

      upgradeModalBodyEl.appendChild(listWrap);
    }

    /* Footer controls & hints */
    var eligibleKeys = getEligibleUpgradeKeys();
    var conflictKeys = getConflictUpgradeKeys();
    var loadingKeys = getLoadingUpgradeKeys();
    var previewErrKeys = getPreviewErrorUpgradeKeys();
    var readyToConfirm = canOpenUpgradeConfirm();
    var doneCount = flow.order.filter(function (k) {
      return flow.entries[k] && flow.entries[k].confirmState === "done";
    }).length;
    var remainingUpgradable = flow.order.filter(function (k) {
      var e = flow.entries[k];
      return e && e.canUpgrade && e.confirmState !== "done";
    }).length;
    var allDone = Boolean(totalCount > 0 && doneCount > 0 && remainingUpgradable === 0);

    upgradeCancelBtnEl.textContent = allDone ? U("modal_done") : U("modal_close");
    upgradeCancelBtnEl.disabled = Boolean(flow.confirming);
    upgradeCancelBtnEl.classList.toggle("is-only", allDone);

    if (upgradeChooseBtnEl) {
      upgradeChooseBtnEl.textContent = U("modal_choose_btn");
      upgradeChooseBtnEl.classList.toggle("is-hidden-el", flow.confirming || conflictKeys.length === 0);
      upgradeChooseBtnEl.disabled = Boolean(flow.confirming || flow.statusLoading);
    }

    upgradeRetryBtnEl.textContent = U("modal_repreview_btn");
    upgradeRetryBtnEl.classList.toggle("is-hidden-el", flow.confirming || previewErrKeys.length === 0);
    upgradeRetryBtnEl.disabled = Boolean(flow.confirming || flow.statusLoading || loadingKeys.length > 0);

    upgradeConfirmOpenBtnEl.classList.toggle("is-hidden-el", allDone);
    // While it upgrades the button keeps its label: the hint says which group is at work.
    if (!flow.confirming) {
      flow.confirmLabel = eligibleKeys.length > 0 && conflictKeys.length > 0
        ? "modal_upgrade_rest_btn"  // the hint says how many are skipped
        : "modal_upgrade_all_btn";
    }
    upgradeConfirmOpenBtnEl.textContent = U(flow.confirmLabel);
    upgradeConfirmOpenBtnEl.disabled = !readyToConfirm;

    upgradeFooterHintEl.classList.toggle("is-hidden-el", allDone);  // the groups and the result card say it
    if (flow.confirming && flow.confirmProgress) {
      var progEntry = flow.entries[flow.confirmProgress.currentKey];
      upgradeFooterHintEl.textContent = U("footer_upgrading_group", {
        group: (progEntry && progEntry.label) || flow.confirmProgress.currentKey,
        idx: flow.confirmProgress.index,
        total: flow.confirmProgress.total
      });
    } else if (flow.statusLoading || loadingKeys.length > 0) {
      upgradeFooterHintEl.textContent = U("modal_loading");
    } else if (allDone) {
      upgradeFooterHintEl.textContent = "";
    } else if (eligibleKeys.length > 0 && conflictKeys.length > 0) {
      upgradeFooterHintEl.textContent = TN("shell.upgrade_footer_conflicts_skipped", conflictKeys.length);
    } else if (eligibleKeys.length === 0 && conflictKeys.length > 0) {
      upgradeFooterHintEl.textContent = TN("shell.upgrade_footer_conflicts_first", conflictKeys.length);
    } else if (readyToConfirm) {
      var ineligibleCount = flow.order.filter(function (k) {
        var e = flow.entries[k];
        return e && e.confirmState !== "done" && eligibleKeys.indexOf(k) === -1;
      }).length;
      upgradeFooterHintEl.textContent = ineligibleCount > 0
        ? TN("shell.upgrade_footer_ready_skip", eligibleKeys.length, { skipped: ineligibleCount })
        : TN("shell.upgrade_footer_ready", eligibleKeys.length);
    } else if (previewErrKeys.length > 0) {
      upgradeFooterHintEl.textContent = U("footer_need_repreview");
    } else {
      upgradeFooterHintEl.textContent = U("footer_no_eligible");
    }
  }

  function requestUpgradePreview(groupKey, choices, opts) {
    var flow = state.upgradeFlow;
    var entry = groupKey && flow.entries[groupKey];
    if (!groupKey || !flow.open || !entry || !entry.canUpgrade) return Promise.resolve(null);
    var sessionId = flow.session;
    var isChoiceUpdate = Boolean(opts && opts.isChoiceUpdate);
    var restoreScrollTop = (opts && typeof opts.restoreScrollTop === "number") ? opts.restoreScrollTop : null;
    var focusChoiceKey = (opts && typeof opts.focusChoiceKey === "string") ? opts.focusChoiceKey : "";
    var reqId = ++entry.request;

    if (isChoiceUpdate) {
      entry.updatingChoice = true;
    } else {
      entry.loading = true;
      entry.previewError = "";
    }
    renderUpgradeModal();

    var choiceObj = (choices && typeof choices === "object") ? choices : {};
    var hasChoices = Object.keys(choiceObj).length > 0;
    return Promise.resolve(entry.reload).then(function () {
      return askInPageLanguage(function () {
        return window.DotBridgeData.upgradeBridgePreview(groupKey, hasChoices ? choiceObj : null);
      }, function () { return sessionId === flow.session && reqId === entry.request && flow.open; });
    }).then(function (res) {
      if (sessionId !== flow.session || reqId !== entry.request || !flow.open) return null;
      entry.loading = false;
      entry.updatingChoice = false;
      entry.previewLoaded = true;
      if (!res || res.ok === false) {
        entry.previewError = (res && typeof res.error === "string" && res.error.trim())
          ? res.error.trim()
          : { fallback: "error_preview_fallback" };
        if (!isChoiceUpdate) {
          entry.preview = null;
        }
        renderUpgradeModal();
        return null;
      }
      entry.preview = res;
      entry.previewWords = DotBridgeI18n.changeCount();
      entry.previewError = "";
      entry.confirmError = "";
      if (entry.confirmState === "failed") {
        entry.confirmState = "idle";
      }
      entry.choiceDirty = false;
      if (typeof res.version === "string" && res.version.trim()) {
        entry.targetVersion = res.version.trim();
      }

      var syncedChoices = {};
      if (res.choices && typeof res.choices === "object") {
        Object.keys(res.choices).forEach(function (id) {
          if (res.choices[id] === "group" || res.choices[id] === "template") {
            syncedChoices[id] = res.choices[id];
          }
        });
      }
      var resConflicts = (res.merge && res.merge.groups && Array.isArray(res.merge.groups.conflict))
        ? res.merge.groups.conflict
        : [];
      resConflicts.forEach(function (c) {
        if (c && c.id && (c.choice === "group" || c.choice === "template")) {
          syncedChoices[c.id] = c.choice;
        }
      });
      entry.choices = syncedChoices;

      var preservedScroll = restoreScrollTop !== null
        ? restoreScrollTop
        : (upgradeModalBodyEl ? upgradeModalBodyEl.scrollTop : 0);
      renderUpgradeModal();
      if (upgradeModalBodyEl) {
        upgradeModalBodyEl.scrollTop = preservedScroll;
      }
      var chosen = findUpgradeChoice(focusChoiceKey);
      if (chosen) {
        // The summary above may have lost a line: the button pressed stays under the pointer all the same.
        if (opts && typeof opts.choiceTop === "number") {
          upgradeModalBodyEl.scrollTop += chosen.getBoundingClientRect().top - opts.choiceTop;
        }
        focusWithoutScroll(chosen);
      }
      return res;
    }, function (err) {
      if (sessionId !== flow.session || reqId !== entry.request || !flow.open) return null;
      entry.loading = false;
      entry.updatingChoice = false;
      entry.previewLoaded = true;
      entry.previewError = (err && err.message) ? String(err.message) : { fallback: "error_preview_fallback" };
      if (!isChoiceUpdate) {
        entry.preview = null;
      }
      renderUpgradeModal();
      return null;
    });
  }

  // A preview's merge summary, overwrite warning and notes are the backend's sentences of the moment too. After a
  // switch the previews on screen are asked for again with the same choices, two groups at a time like the first
  // ones. Only the words are at stake: meanwhile a group stays as it is and can be upgraded, and it also stays
  // as it is when the request fails. entry.previewWords is the changeCount() of the words it shows; entry.reload
  // is the request while it is out, and any other request for the group waits for it.
  var upgradeReloads = 0;

  function reloadUpgradePreviews() {
    var flow = state.upgradeFlow;
    if (!flow.open || upgradeReloads >= 2) return;
    var key = flow.order.find(function (k) {
      var e = flow.entries[k];
      return Boolean(e && e.preview && e.previewWords !== DotBridgeI18n.changeCount() && !e.reload &&
        !e.loading && !e.updatingChoice && !e.choiceDirty && e.confirmState !== "upgrading" && e.confirmState !== "done");
    });
    if (!key) return;
    var entry = flow.entries[key];
    var reqId = entry.request;
    var current = function () { return flow.open && flow.entries[key] === entry && entry.request === reqId; };
    upgradeReloads += 1;
    entry.reload = askInPageLanguage(function () {
      return window.DotBridgeData.upgradeBridgePreview(key, Object.keys(entry.choices).length ? entry.choices : null);
    }, current).catch(function () { return null; }).then(function (res) {
      upgradeReloads -= 1;
      entry.reload = null;
      entry.previewWords = DotBridgeI18n.changeCount();
      if (current() && res && res.ok !== false) {
        entry.preview = res;
        var scrollTop = upgradeModalBodyEl ? upgradeModalBodyEl.scrollTop : 0;
        renderUpgradeModal();
        if (upgradeModalBodyEl) upgradeModalBodyEl.scrollTop = scrollTop;
      }
      reloadUpgradePreviews();
    });
    reloadUpgradePreviews();
  }

  function startBackgroundUpgradePreviews(sessionId, priorityKey) {
    var flow = state.upgradeFlow;
    if (!flow.open || sessionId !== flow.session) return;
    var queue = flow.order.filter(function (key) {
      var e = flow.entries[key];
      return Boolean(e && e.canUpgrade && !e.previewLoaded && !e.loading);
    });
    if (priorityKey) {
      var pIdx = queue.indexOf(priorityKey);
      if (pIdx > 0) {
        queue.splice(pIdx, 1);
        queue.unshift(priorityKey);
      }
    }
    var concurrency = 2;
    function pump() {
      if (!flow.open || sessionId !== flow.session) return;
      while (queue.length) {
        var nextKey = queue.shift();
        var nextEntry = flow.entries[nextKey];
        if (!nextEntry || !nextEntry.canUpgrade || nextEntry.previewLoaded || nextEntry.loading) {
          continue;
        }
        requestUpgradePreview(nextKey, nextEntry.choices, { isChoiceUpdate: false }).then(pump);
        return;
      }
    }
    for (var w = 0; w < concurrency; w += 1) {
      pump();
    }
  }

  function scrollUpgradeGroupIntoView(groupKey) {
    if (!groupKey || !upgradeModalBodyEl) return;
    var cards = upgradeModalBodyEl.querySelectorAll("[data-upgrade-group]");
    for (var i = 0; i < cards.length; i += 1) {
      if (cards[i].getAttribute("data-upgrade-group") === groupKey) {
        if (typeof cards[i].scrollIntoView === "function") {
          cards[i].scrollIntoView({ block: "nearest", behavior: "smooth" });
        }
        break;
      }
    }
  }

  function toggleUpgradeGroup(groupKey) {
    var flow = state.upgradeFlow;
    var entry = groupKey && flow.entries[groupKey];
    if (!flow.open || !entry) return;
    var savedScroll = upgradeModalBodyEl ? upgradeModalBodyEl.scrollTop : 0;
    entry.expanded = !entry.expanded;
    renderUpgradeModal();
    if (upgradeModalBodyEl) {
      upgradeModalBodyEl.scrollTop = savedScroll;
    }
    if (upgradeModalBodyEl) {
      var toggles = upgradeModalBodyEl.querySelectorAll("[data-upgrade-toggle]");
      for (var i = 0; i < toggles.length; i += 1) {
        if (toggles[i].getAttribute("data-upgrade-toggle") === groupKey) {
          focusWithoutScroll(toggles[i]);
          break;
        }
      }
    }
    if (entry.expanded && entry.canUpgrade && !entry.previewLoaded && !entry.loading) {
      requestUpgradePreview(groupKey, entry.choices, { isChoiceUpdate: false });
    }
  }

  function jumpToFirstConflictGroup() {
    var flow = state.upgradeFlow;
    if (!flow.open || flow.confirming) return;
    var conflictKeys = getConflictUpgradeKeys();
    if (!conflictKeys.length) return;
    var targetKey = conflictKeys[0];
    var entry = flow.entries[targetKey];
    if (!entry) return;
    entry.expanded = true;
    renderUpgradeModal();
    requestAnimationFrame(function () {
      if (!upgradeModalBodyEl) return;
      var groupCard = null;
      var cards = upgradeModalBodyEl.querySelectorAll("[data-upgrade-group]");
      for (var i = 0; i < cards.length; i += 1) {
        if (cards[i].getAttribute("data-upgrade-group") === targetKey) {
          groupCard = cards[i];
          break;
        }
      }
      if (!groupCard) return;
      var pendingCard = groupCard.querySelector(".upgrade-item-card--conflict:not(.is-resolved)");
      var scrollTarget = pendingCard || groupCard;
      if (typeof scrollTarget.scrollIntoView === "function") {
        scrollTarget.scrollIntoView({ block: "nearest", behavior: "smooth" });
      }
      var firstBtn = scrollTarget.querySelector(".upgrade-choice-btn:not(:disabled)");
      if (firstBtn) {
        focusWithoutScroll(firstBtn);
      }
    });
  }

  function retrySingleGroupUpgrade(groupKey) {
    var flow = state.upgradeFlow;
    var entry = groupKey && flow.entries[groupKey];
    if (!flow.open || flow.confirming || !entry || !entry.canUpgrade) return;
    if (entry.loading || entry.updatingChoice) return;
    var sessionId = flow.session;
    var wasConfirmFailed = entry.confirmState === "failed";
    if (!wasConfirmFailed) {
      requestUpgradePreview(groupKey, entry.choices, { isChoiceUpdate: false });
      return;
    }
    entry.confirmState = "idle";
    entry.confirmError = "";
    requestUpgradePreview(groupKey, entry.choices, { isChoiceUpdate: false }).then(function (res) {
      if (sessionId !== flow.session || !flow.open) return;
      if (res && res.ok !== false && isEntryEligibleForConfirm(entry)) {
        openUpgradeConfirmDialog([groupKey]);
      } else {
        entry.expanded = true;
        renderUpgradeModal();
        requestAnimationFrame(function () {
          scrollUpgradeGroupIntoView(groupKey);
        });
      }
    });
  }

  function populateUpgradeModalEntries(sessionId, expandGroupKey) {
    var flow = state.upgradeFlow;
    if (!flow.open || sessionId !== flow.session) return;
    var available = getAvailableUpgradeGroups();
    flow.order = [];
    flow.entries = {};

    available.forEach(function (item) {
      var st = item.status || {};
      var canAct = Boolean(st.can_upgrade && st.has_push !== false && !st.readonly);
      var targetVer = typeof st.target_version === "string" ? st.target_version.trim() : "";
      // Only the backend's own reason; the fallbacks are written where it is shown.
      var reason = (typeof st.reason === "string" && st.reason.trim()) ? st.reason.trim() : "";
      flow.order.push(item.group);
      flow.entries[item.group] = {
        key: item.group,
        label: item.label,
        status: st,
        canUpgrade: canAct,
        targetVersion: targetVer,
        reason: reason,
        reasonCode: typeof st.reason_code === "string" ? st.reason_code : "",
        supported: st.supported !== false,
        expanded: Boolean(expandGroupKey && item.group === expandGroupKey),
        previewLoaded: !canAct,
        previewWords: 0,
        reload: null,
        loading: false,
        updatingChoice: false,
        request: 0,
        preview: null,
        previewError: "",
        choices: {},
        choiceDirty: false,
        fullDiffExpanded: false,
        confirmState: "idle",
        confirmError: "",
        confirmSuccess: null
      };
    });

    flow.statusLoading = false;
    renderUpgradeModal();

    if (expandGroupKey && flow.entries[expandGroupKey]) {
      requestAnimationFrame(function () {
        scrollUpgradeGroupIntoView(expandGroupKey);
      });
    }

    startBackgroundUpgradePreviews(sessionId, expandGroupKey || null);
  }

  function openUpgradeModal(expandGroupKey, instant) {
    if (!upgradeModalBackdropEl || !upgradeModalEl) return;
    closeGroupMenu();
    closeContextMenu();
    closeAllCards();
    if (isAppUpdateModalOpen()) {
      closeAppUpdateModal(false);
    }

    var flow = state.upgradeFlow;
    var sessionId = ++flow.session;
    flow.open = true;
    flow.confirmOpen = false;
    flow.statusLoading = false;
    flow.order = [];
    flow.entries = {};
    flow.confirming = false;
    flow.confirmProgress = null;
    flow.confirmTargets = [];
    flow.batchSummary = null;
    flow.opener = document.activeElement;
    flow.confirmOpener = null;

    if (instant) {
      upgradeModalBackdropEl.classList.add("is-instant");
    }
    upgradeModalBackdropEl.classList.add("is-open");
    upgradeModalBackdropEl.setAttribute("aria-hidden", "false");

    if (instant) {
      requestAnimationFrame(function () {
        requestAnimationFrame(function () {
          upgradeModalBackdropEl.classList.remove("is-instant");
        });
      });
    }
    requestAnimationFrame(function () {
      focusWithoutScroll(upgradeModalCloseBtnEl || upgradeModalEl);
    });

    var groups = (state.data && Array.isArray(state.data.groups)) ? state.data.groups : [];
    var missingStatus = groups.filter(function (g) {
      return g && g.group && !state.upgradeStatusByGroup[g.group];
    });
    if (missingStatus.length) {
      flow.statusLoading = true;
      renderUpgradeModal();
      Promise.all(missingStatus.map(function (g) {
        return fetchUpgradeStatusForGroup(g.group, false);
      })).then(function () {
        populateUpgradeModalEntries(sessionId, expandGroupKey || null);
      });
    } else {
      populateUpgradeModalEntries(sessionId, expandGroupKey || null);
    }
  }

  function closeUpgradeModal(force) {
    var flow = state.upgradeFlow;
    if (!flow.open) return false;
    if (flow.confirming && !force) return false;
    if (flow.confirmOpen) {
      closeUpgradeConfirmDialog(true);
    }
    flow.open = false;
    flow.session += 1;
    flow.statusLoading = false;
    flow.confirming = false;
    flow.confirmProgress = null;

    if (upgradeModalBackdropEl) {
      upgradeModalBackdropEl.classList.remove("is-open");
      upgradeModalBackdropEl.classList.remove("is-instant");
      upgradeModalBackdropEl.setAttribute("aria-hidden", "true");
    }
    var opener = flow.opener;
    flow.opener = null;
    if (opener && typeof opener.focus === "function" && document.contains(opener)) {
      try {
        opener.focus();
      } catch (_err) {
        // Ignore focus errors on detached elements
      }
    }
    return true;
  }

  function renderUpgradeConfirmDialog() {
    var flow = state.upgradeFlow;
    var targets = Array.isArray(flow.confirmTargets) ? flow.confirmTargets : [];
    if (!upgradeConfirmDialogEl || !targets.length) return;

    upgradeConfirmTitleEl.textContent = targets.length === 1
      ? U("confirm_single_title")
      : U("confirm_batch_title", { n: targets.length });
    upgradeConfirmCloseBtnEl.setAttribute("aria-label", U("modal_close"));
    upgradeConfirmNoBtnEl.textContent = U("confirm_cancel");
    upgradeConfirmYesBtnEl.textContent = U("confirm_yes");

    clearChildren(upgradeConfirmTargetEl);
    var listEl = document.createElement("div");
    listEl.className = "upgrade-confirm-list";

    var overwriteNames = [];
    targets.forEach(function (key) {
      var entry = flow.entries[key];
      if (!entry) return;
      var prev = entry.preview;
      var groupLabel = entry.label || getGroupLabel(key) || key;
      var isOverwrite = Boolean(
        prev &&
        ((prev.merge && prev.merge.mode === "overwrite") ||
          (typeof prev.overwrite_warning === "string" && prev.overwrite_warning.trim()))
      );
      if (isOverwrite) {
        overwriteNames.push(groupLabel);
      }

      var row = document.createElement("div");
      row.className = "upgrade-confirm-row";

      var nameCol = document.createElement("div");
      nameCol.className = "upgrade-confirm-row-copy";

      var lblEl = document.createElement("div");
      lblEl.className = "leave-group-label";
      lblEl.textContent = groupLabel;
      nameCol.appendChild(lblEl);

      if (key !== groupLabel) {
        var keyEl = document.createElement("div");
        keyEl.className = "leave-group-key";
        keyEl.textContent = key;
        nameCol.appendChild(keyEl);
      }
      row.appendChild(nameCol);

      var tags = document.createElement("div");
      tags.className = "upgrade-confirm-row-tags";
      var ver = (prev && prev.version) || entry.targetVersion || "";
      if (ver) {
        var verTag = document.createElement("span");
        verTag.className = "upgrade-group-ver";
        verTag.textContent = "v" + ver;
        tags.appendChild(verTag);
      }
      if (isOverwrite) {
        var owTag = document.createElement("span");
        owTag.className = "upgrade-confirm-ow-tag";
        owTag.textContent = U("confirm_tag_overwrite");
        tags.appendChild(owTag);
      }
      if (tags.childNodes.length) {
        row.appendChild(tags);
      }

      listEl.appendChild(row);
    });
    upgradeConfirmTargetEl.appendChild(listEl);

    var skippedCount = flow.order.filter(function (k) {
      var e = flow.entries[k];
      return e && e.confirmState !== "done" && targets.indexOf(k) === -1;
    }).length;
    upgradeConfirmDescEl.textContent = joinSentences([
      targets.length === 1 ? U("confirm_single_desc") : U("confirm_batch_desc", { n: targets.length }),
      skippedCount > 0 ? TN("shell.upgrade_confirm_skipped", skippedCount) : ""]);

    if (overwriteNames.length) {
      upgradeConfirmWarnEl.textContent = U("confirm_overwrite_groups", {
        groups: overwriteNames.join(DotBridgeI18n.listSep())
      });
      upgradeConfirmWarnEl.classList.remove("is-hidden-el");
    } else {
      upgradeConfirmWarnEl.textContent = "";
      upgradeConfirmWarnEl.classList.add("is-hidden-el");
    }
  }

  function openUpgradeConfirmDialog(targetKeys) {
    var flow = state.upgradeFlow;
    if (!flow.open || flow.confirming || !upgradeConfirmBackdropEl || !upgradeConfirmDialogEl) return;
    var keys = Array.isArray(targetKeys) ? targetKeys.filter(function (k) {
      return isEntryEligibleForConfirm(flow.entries[k]);
    }) : getEligibleUpgradeKeys();
    if (!keys.length) return;

    flow.confirmTargets = keys;
    flow.confirmOpen = true;
    flow.confirmOpener = document.activeElement;
    renderUpgradeConfirmDialog();
    upgradeConfirmBackdropEl.classList.add("is-open");
    upgradeConfirmBackdropEl.setAttribute("aria-hidden", "false");
    requestAnimationFrame(function () {
      focusWithoutScroll(upgradeConfirmNoBtnEl || upgradeConfirmDialogEl);
    });
  }

  function closeUpgradeConfirmDialog(skipRestoreFocus) {
    var flow = state.upgradeFlow;
    if (!flow.confirmOpen) return;
    flow.confirmOpen = false;
    flow.confirmTargets = [];
    if (upgradeConfirmBackdropEl) {
      upgradeConfirmBackdropEl.classList.remove("is-open");
      upgradeConfirmBackdropEl.setAttribute("aria-hidden", "true");
    }
    var opener = flow.confirmOpener;
    flow.confirmOpener = null;
    if (!skipRestoreFocus && opener && typeof opener.focus === "function" && document.contains(opener)) {
      try {
        opener.focus();
      } catch (_err) {
        // Ignore focus errors
      }
    }
  }

  function executeUpgradeConfirm() {
    var flow = state.upgradeFlow;
    if (!flow.open || flow.confirming) return;
    var targets = (Array.isArray(flow.confirmTargets) ? flow.confirmTargets : []).filter(function (k) {
      return isEntryEligibleForConfirm(flow.entries[k]);
    });
    if (!targets.length) {
      closeUpgradeConfirmDialog(false);
      return;
    }

    var sessionId = flow.session;
    closeUpgradeConfirmDialog(true);
    flow.confirming = true;
    flow.batchSummary = null;
    renderUpgradeModal();

    var anySucceeded = false;
    var chain = Promise.resolve();

    targets.forEach(function (groupKey, idx) {
      chain = chain.then(function () {
        // A reload for a language switch finishes first; its answer carries the hash to confirm.
        var waiting = flow.entries[groupKey];
        return waiting && waiting.reload;
      }).then(function () {
        if (sessionId !== flow.session || !flow.open) return;
        var entry = flow.entries[groupKey];
        if (!entry || !isEntryEligibleForConfirm(entry)) return;
        if (entry.status && (entry.status.readonly || entry.status.has_push === false || entry.status.can_upgrade === false)) {
          return;
        }

        entry.confirmState = "upgrading";
        entry.confirmError = "";
        entry.confirmSuccess = null;
        flow.confirmProgress = {
          currentKey: groupKey,
          index: idx + 1,
          total: targets.length
        };
        renderUpgradeModal();

        var choiceObj = (entry.choices && typeof entry.choices === "object") ? Object.assign({}, entry.choices) : {};
        var hasChoices = Object.keys(choiceObj).length > 0;
        var needRepreview = Boolean(
          entry.choiceDirty ||
          choicesDifferFromPreview(entry) ||
          !entry.preview ||
          typeof entry.preview.preview_hash !== "string" ||
          !entry.preview.preview_hash.length
        );

        var readyStep = needRepreview
          ? Promise.resolve(
              window.DotBridgeData.upgradeBridgePreview(groupKey, hasChoices ? choiceObj : null)
            ).then(function (preRes) {
              if (sessionId !== flow.session) return null;
              if (!preRes || preRes.ok === false || preRes.can_confirm !== true || !preRes.preview_hash) {
                var preErr = (preRes && typeof preRes.error === "string" && preRes.error.trim())
                  ? preRes.error.trim()
                  : { fallback: "error_preview_fallback" };
                entry.confirmState = "failed";
                entry.confirmError = preErr;
                renderUpgradeModal();
                return null;
              }
              entry.preview = preRes;
              entry.choiceDirty = false;
              return preRes;
            }, function (err) {
              if (sessionId !== flow.session) return null;
              entry.confirmState = "failed";
              entry.confirmError = (err && err.message) ? String(err.message) : { fallback: "error_preview_fallback" };
              renderUpgradeModal();
              return null;
            })
          : Promise.resolve(entry.preview);

        return readyStep.then(function (activePreview) {
          if (!activePreview || sessionId !== flow.session) return;
          var previewHash = activePreview.preview_hash;
          var targetVersion = activePreview.version || entry.targetVersion || "";
          var choicesArg = Object.keys(choiceObj).length ? choiceObj : null;

          return Promise.resolve(
            window.DotBridgeData.upgradeBridgeConfirm(groupKey, previewHash, true, choicesArg)
          ).then(function (res) {
            if (sessionId !== flow.session) return;
            if (!res || res.ok === false) {
              entry.confirmState = "failed";
              entry.confirmError = (res && typeof res.error === "string" && res.error.trim())
                ? res.error.trim()
                : { fallback: "error_confirm_fallback" };
              renderUpgradeModal();
              return;
            }
            var finalVer = (res && res.version) || targetVersion;
            var finalSha = (res && typeof res.sha === "string") ? res.sha : "";
            entry.confirmState = "done";
            entry.confirmError = "";
            entry.confirmSuccess = { version: finalVer, sha: finalSha };
            anySucceeded = true;
            fetchUpgradeStatusForGroup(groupKey, true);
            renderUpgradeModal();
          }, function (err) {
            if (sessionId !== flow.session) return;
            entry.confirmState = "failed";
            entry.confirmError = (err && err.message) ? String(err.message) : { fallback: "error_confirm_fallback" };
            renderUpgradeModal();
          });
        });
      });
    });

    chain.then(function () {
      if (sessionId !== flow.session) return;
      flow.confirming = false;
      flow.confirmProgress = null;

      var succeeded = 0;
      var failed = 0;
      var skipped = 0;
      flow.order.forEach(function (key) {
        var entry = flow.entries[key];
        if (!entry) return;
        if (entry.confirmState === "done") {
          succeeded += 1;
        } else if (entry.confirmState === "failed") {
          failed += 1;
        } else {
          skipped += 1;
        }
      });
      flow.batchSummary = { succeeded: succeeded, failed: failed, skipped: skipped };

      if (flow.open) {
        renderUpgradeModal();
        if (upgradeModalBodyEl) {
          upgradeModalBodyEl.scrollTop = 0;
        }
        focusWithoutScroll(upgradeCancelBtnEl || upgradeModalCloseBtnEl);
      }

      // An open modal says it twice already, at the top and at each group.
      if (!flow.open) showToast(U("batch_result_summary", { ok: succeeded, fail: failed, skip: skipped }), 3600);
      if (anySucceeded) {
        state.lastRenderSig = "";
        refresh();
      }
    });
  }

  /* ====== M7 应用内软件更新：顶部横幅、设置检查、更新弹窗与二次确认 ====== */

  function isAppUpdateModalOpen() {
    return Boolean(state.appUpdateFlow && state.appUpdateFlow.open);
  }

  function isAppUpdateConfirmOpen() {
    return Boolean(state.appUpdateFlow && state.appUpdateFlow.confirmOpen);
  }

  // An update failure is kept as {code, text, fallback} and worded when it is shown: a code we know picks our
  // sentence, otherwise the backend's text, otherwise our fallback sentence. The update status record stores
  // these same names as its error ("unverified", "invalid", "network"), so a bare name counts as the code.
  var APP_UPDATE_ERROR_KEYS = {
    unverified: "err_unverified",
    network: "err_network",
    invalid: "err_invalid",
    download_failed: "err_download_failed",
    sha_mismatch: "err_sha_mismatch",
    size_mismatch: "err_size_mismatch",
    launch_failed: "err_launch_failed",
    preview_changed: "err_preview_changed",
    no_update: "err_no_update",
    confirm_required: "err_confirm_required",
    busy: "err_busy"
  };

  function appUpdateFailure(res, fallback) {
    return {
      code: (res && typeof res.code === "string") ? res.code : "",
      text: (res && typeof res.error === "string") ? res.error.trim() : "",
      fallback: fallback
    };
  }

  function localizeAppUpdateError(failure) {
    var f = failure || {};
    var known = function (name) { return Object.prototype.hasOwnProperty.call(APP_UPDATE_ERROR_KEYS, name); };
    var code = known(f.code) ? f.code : (known(f.text) ? f.text : "");
    if (code) return AU(APP_UPDATE_ERROR_KEYS[code]);
    return f.text || AU(f.fallback || "error_install_fallback");
  }

  function formatAppUpdateLastCheck(rawAt) {
    var ms = parseNoticeTimestamp(rawAt);
    if (!ms) return "";
    var diffSec = Math.floor((Date.now() - ms) / 1000);
    if (diffSec < 0) return formatExactDateTime(ms);
    if (diffSec < 7 * 86400) return DotBridgeI18n.relTime(diffSec);
    return formatExactDateTime(ms);
  }

  function formatAppUpdateVersionSpan(currentVer, newVer) {
    var cur = typeof currentVer === "string" ? currentVer.trim() : "";
    var next = typeof newVer === "string" ? newVer.trim() : "";
    if (cur && next) return cur + " → " + next;
    if (next) return "v" + next;
    if (cur) return "v" + cur;
    return "";
  }

  function resolveAppUpdateOpinion(prev) {
    if (!prev || typeof prev !== "object") {
      return { state: "none", text: AU("opinion_none"), tone: "is-muted" };
    }
    var opinion = typeof prev.model_opinion === "string" ? prev.model_opinion.trim() : "";
    if (opinion) {
      return { state: "done", text: opinion, tone: "" };
    }
    var expStatus = typeof prev.explain_status === "string" ? prev.explain_status.trim().toLowerCase() : "";
    var err = typeof prev.analysis_error === "string" ? prev.analysis_error.trim() : "";
    if (expStatus === "pending" || err.toLowerCase() === "pending") {
      return { state: "pending", text: AU("opinion_pending"), tone: "is-pending" };
    }
    // analysis_code "no_ai": the backend did not analyze because no AI backend is chosen, which is not a failure.
    if (expStatus === "none" || prev.analysis_code === "no_ai" ||
        (!err && (!state.settings || state.settings.backend === "none"))) {
      return { state: "none", text: AU("opinion_none"), tone: "is-muted" };
    }
    if (err) {
      return { state: "error", text: AU("opinion_error_prefix") + err, tone: "is-error" };
    }
    return { state: "none", text: AU("opinion_none"), tone: "is-muted" };
  }

  function renderAppUpdateBanner() {
    if (!appUpdateBannerSlotEl) return;
    appUpdateBannerSlotEl.setAttribute("aria-label", AU("banner_region_aria"));

    var st = state.appUpdateStatus;
    var availVer = (st && st.ok !== false && typeof st.available === "string") ? st.available.trim() : "";
    if (!availVer || state.appUpdateBannerCollapsed) {
      appUpdateBannerSlotEl.classList.add("is-hidden-el");
      clearChildren(appUpdateBannerSlotEl);
      return;
    }

    var banner = document.createElement("div");
    banner.className = "upgrade-banner app-update-banner";

    var topRow = document.createElement("div");
    topRow.className = "upgrade-banner-top";

    var iconWrap = document.createElement("span");
    iconWrap.className = "upgrade-banner-icon";
    iconWrap.setAttribute("aria-hidden", "true");
    var iconSvg = cloneTemplateIcon("icon-upgrade-tpl");
    if (iconSvg) iconWrap.appendChild(iconSvg);
    topRow.appendChild(iconWrap);

    var copyCol = document.createElement("div");
    copyCol.className = "upgrade-banner-copy";

    var titleEl = document.createElement("div");
    titleEl.className = "upgrade-banner-title";
    titleEl.textContent = AU("banner_available", { version: availVer });
    copyCol.appendChild(titleEl);

    topRow.appendChild(copyCol);

    var collapseBtn = document.createElement("button");
    collapseBtn.className = "upgrade-banner-collapse";
    collapseBtn.type = "button";
    collapseBtn.textContent = "✕";
    collapseBtn.title = AU("banner_collapse_aria");
    collapseBtn.setAttribute("aria-label", AU("banner_collapse_aria"));
    collapseBtn.addEventListener("click", function () {
      state.appUpdateBannerCollapsed = true;
      renderAppUpdateBanner();
      if (state.data) {
        state.lastRenderSig = computeDrawerSignature(state.data, state.chatTarget);
      }
    });
    topRow.appendChild(collapseBtn);

    banner.appendChild(topRow);

    var actionRow = document.createElement("div");
    actionRow.className = "upgrade-banner-actions";
    var viewBtn = document.createElement("button");
    viewBtn.className = "upgrade-banner-btn";
    viewBtn.type = "button";
    viewBtn.textContent = AU("banner_view_update");
    viewBtn.addEventListener("click", function () {
      openAppUpdateModal(false);
    });
    actionRow.appendChild(viewBtn);
    banner.appendChild(actionRow);

    placeBanner(appUpdateBannerSlotEl, banner);
  }

  function renderSettingsUpdateSection() {
    if (!settingUpdateTitleEl || !settingCheckUpdateBtnEl) return;
    var st = state.appUpdateStatus;
    var checking = Boolean(state.appUpdateChecking);

    settingUpdateTitleEl.textContent = AU("settings_title");

    if (settingUpdateVersionEl) {
      var curVer = (st && typeof st.current === "string") ? st.current.trim() : "";
      if (curVer) {
        settingUpdateVersionEl.textContent = AU("settings_ver_prefix", { version: curVer });
        settingUpdateVersionEl.classList.remove("is-hidden-el");
      } else if (st) {
        settingUpdateVersionEl.textContent = AU("settings_ver_dev");
        settingUpdateVersionEl.classList.remove("is-hidden-el");
      } else {
        settingUpdateVersionEl.textContent = "";
        settingUpdateVersionEl.classList.add("is-hidden-el");
      }
    }

    if (settingUpdateLastCheckEl) {
      if (st && st.last_check) {
        var rel = formatAppUpdateLastCheck(st.last_check);
        settingUpdateLastCheckEl.textContent = rel
          ? AU("settings_last_check", { time: rel })
          : AU("settings_never_checked");
        var exact = formatExactDateTime(parseNoticeTimestamp(st.last_check));
        settingUpdateLastCheckEl.title = exact || "";
      } else {
        settingUpdateLastCheckEl.textContent = AU("settings_never_checked");
        settingUpdateLastCheckEl.title = "";
      }
    }

    var availVer = (st && st.ok !== false && typeof st.available === "string") ? st.available.trim() : "";
    renderSettingsSummaries();
    if (settingUpdateStatusEl) {
      settingUpdateStatusEl.className = "setting-update-status";
      if (checking) {
        settingUpdateStatusEl.textContent = AU("settings_checking");
        settingUpdateStatusEl.classList.add("is-checking");
      } else if (st && st.ok === false) {
        settingUpdateStatusEl.textContent = localizeAppUpdateError(appUpdateFailure(st, "error_install_fallback"));
        settingUpdateStatusEl.classList.add("is-error");
      } else if (availVer) {
        settingUpdateStatusEl.textContent = AU("settings_found", { version: availVer });
        settingUpdateStatusEl.classList.add("is-found");
      } else if (st && st.error) {
        settingUpdateStatusEl.textContent = localizeAppUpdateError(appUpdateFailure(st, "error_install_fallback"));
        settingUpdateStatusEl.classList.add("is-error");
      } else if (st && !st.current) {
        settingUpdateStatusEl.textContent = AU("settings_dev_note");
      } else if (st) {
        settingUpdateStatusEl.textContent = AU("settings_up_to_date");
        settingUpdateStatusEl.classList.add("is-ok");
      } else {
        settingUpdateStatusEl.textContent = "";
        settingUpdateStatusEl.classList.add("is-hidden-el");
      }
    }

    settingCheckUpdateBtnEl.disabled = checking;
    settingCheckUpdateBtnEl.textContent = AU("settings_check_btn");

    if (settingViewUpdateBtnEl) {
      settingViewUpdateBtnEl.textContent = AU("settings_view_btn");
      settingViewUpdateBtnEl.classList.toggle("is-hidden-el", !availVer);
      settingViewUpdateBtnEl.disabled = checking;
    }
  }

  function fetchAppUpdateStatus(force) {
    if (!window.DotBridgeData || typeof window.DotBridgeData.updateStatus !== "function") {
      return Promise.resolve(null);
    }
    if (!force && state.appUpdateStatus && state.appUpdateStatus.ok !== undefined) {
      return Promise.resolve(state.appUpdateStatus);
    }
    var seq = ++state.appUpdateStatusSeq;
    return Promise.resolve(window.DotBridgeData.updateStatus()).then(function (res) {
      if (seq !== state.appUpdateStatusSeq) return res;
      var normalized = (res && typeof res === "object")
        ? res
        : { ok: false, current: null, available: null, error: "network" };
      state.appUpdateStatus = normalized;
      renderAppUpdateBanner();
      renderSettingsUpdateSection();
      if (state.appUpdateFlow.open) {
        renderAppUpdateModal();
      }
      if (state.data) {
        state.lastRenderSig = computeDrawerSignature(state.data, state.chatTarget);
      }
      return normalized;
    }, function (err) {
      if (seq !== state.appUpdateStatusSeq) return null;
      state.appUpdateStatus = {
        ok: false,
        current: state.appUpdateStatus ? state.appUpdateStatus.current : null,
        available: null,
        last_check: state.appUpdateStatus ? state.appUpdateStatus.last_check : null,
        error: (err && err.message) ? String(err.message) : "network"
      };
      renderAppUpdateBanner();
      renderSettingsUpdateSection();
      return state.appUpdateStatus;
    });
  }

  function runManualUpdateCheck() {
    if (state.appUpdateChecking) return;
    if (!window.DotBridgeData || typeof window.DotBridgeData.updateCheckNow !== "function") return;
    state.appUpdateChecking = true;
    var seq = ++state.appUpdateStatusSeq;
    renderSettingsUpdateSection();

    var checkPromise = Promise.resolve(window.DotBridgeData.updateCheckNow());
    var settledPromise = window.DotBridgeData.hasBackend()
      ? checkPromise
      : new Promise(function (resolve, reject) {
          setTimeout(function () {
            checkPromise.then(resolve, reject);
          }, 260);
        });

    settledPromise.then(function (res) {
      if (seq !== state.appUpdateStatusSeq) return;
      state.appUpdateChecking = false;
      var normalized = (res && typeof res === "object")
        ? res
        : { ok: false, current: null, available: null, error: "network" };
      state.appUpdateStatus = normalized;
      if (normalized.ok !== false && normalized.available) {
        state.appUpdateBannerCollapsed = false;
      }
      renderAppUpdateBanner();
      renderSettingsUpdateSection();
      if (state.appUpdateFlow.open) {
        renderAppUpdateModal();
      }
      if (state.data) {
        state.lastRenderSig = computeDrawerSignature(state.data, state.chatTarget);
      }
      if (normalized.ok !== false && normalized.available) {
        refresh();
      }
    }, function (err) {
      if (seq !== state.appUpdateStatusSeq) return;
      state.appUpdateChecking = false;
      state.appUpdateStatus = {
        ok: false,
        current: state.appUpdateStatus ? state.appUpdateStatus.current : null,
        available: null,
        last_check: state.appUpdateStatus ? state.appUpdateStatus.last_check : null,
        error: (err && err.message) ? String(err.message) : "network"
      };
      renderAppUpdateBanner();
      renderSettingsUpdateSection();
    });
  }

  function clearAppUpdateInstallTimers() {
    var flow = state.appUpdateFlow;
    if (Array.isArray(flow.installTimers)) {
      flow.installTimers.forEach(function (id) {
        clearTimeout(id);
      });
    }
    flow.installTimers = [];
  }

  function canOpenAppUpdateConfirm() {
    var flow = state.appUpdateFlow;
    return Boolean(
      flow.open &&
      flow.preview &&
      flow.preview.ok !== false &&
      flow.preview.can_install === true &&
      typeof flow.preview.preview_hash === "string" &&
      flow.preview.preview_hash.length > 0 &&
      !flow.loading &&
      !flow.installing &&
      !flow.previewError &&
      !flow.installError &&
      !flow.installSuccess
    );
  }

  function renderAppUpdateModal() {
    if (!appUpdateModalEl || !appUpdateModalBodyEl) return;
    var flow = state.appUpdateFlow;
    var prev = flow.preview;
    var st = state.appUpdateStatus;
    var currentVer = (st && typeof st.current === "string") ? st.current.trim() : "";
    var newVer = (prev && typeof prev.version === "string" && prev.version.trim())
      ? prev.version.trim()
      : ((st && typeof st.available === "string") ? st.available.trim() : "");

    appUpdateModalTitleEl.textContent = AU("modal_title");
    appUpdateModalCloseBtnEl.setAttribute("aria-label", AU("modal_close"));
    appUpdateModalCloseBtnEl.disabled = Boolean(flow.installing);

    var subText = formatAppUpdateVersionSpan(currentVer, newVer);
    appUpdateModalSubEl.textContent = subText;
    appUpdateModalSubEl.title = subText;

    clearChildren(appUpdateModalBodyEl);
    // No verified update any more: trying again would give the same answer, so only Close is left.
    var nothingToInstall = Boolean(!prev && flow.previewError && flow.previewError.code === "no_update");

    if (flow.loading && !prev) {
      var loadingBox = document.createElement("div");
      loadingBox.className = "upgrade-loading-box";
      loadingBox.textContent = AU("modal_loading");
      appUpdateModalBodyEl.appendChild(loadingBox);
    } else if (flow.previewError && !prev) {
      var loadErr = document.createElement("div");
      loadErr.className = "upgrade-error-card";
      var loadErrTxt = document.createElement("div");
      loadErrTxt.className = "upgrade-error-text";
      loadErrTxt.textContent = localizeAppUpdateError(flow.previewError);
      loadErr.appendChild(loadErrTxt);
      var loadErrActions = document.createElement("div");
      loadErrActions.className = "upgrade-error-actions";
      var loadRetryBtn = document.createElement("button");
      loadRetryBtn.type = "button";
      loadRetryBtn.className = "btn-soft";
      loadRetryBtn.textContent = AU("modal_retry_btn");
      loadRetryBtn.addEventListener("click", function () {
        requestAppUpdatePreview({ reopenConfirmOnReady: false });
      });
      loadErrActions.appendChild(loadRetryBtn);
      if (!nothingToInstall) loadErr.appendChild(loadErrActions);
      appUpdateModalBodyEl.appendChild(loadErr);
    } else if (prev) {
      /* Install success card */
      if (flow.installSuccess) {
        var succCard = document.createElement("div");
        succCard.className = "upgrade-success-card";
        var succIcon = document.createElement("span");
        succIcon.className = "upgrade-success-icon";
        succIcon.setAttribute("aria-hidden", "true");
        succIcon.textContent = "✓";
        succCard.appendChild(succIcon);

        var succCopy = document.createElement("div");
        succCopy.className = "upgrade-success-copy";
        var succTitle = document.createElement("div");
        succTitle.className = "upgrade-success-title";
        succTitle.textContent = AU("success_title");
        succCopy.appendChild(succTitle);

        var succDetail = document.createElement("div");
        succDetail.className = "upgrade-success-detail";
        succDetail.textContent = AU("success_detail", {
          version: flow.installSuccess.version || newVer
        });
        succCopy.appendChild(succDetail);
        succCard.appendChild(succCopy);
        appUpdateModalBodyEl.appendChild(succCard);
      }

      /* Install progress states (downloading / verifying / launching) */
      if (flow.installing) {
        var phases = ["downloading", "verifying", "launching"];
        var activeIdx = phases.indexOf(flow.installPhase);
        if (activeIdx === -1) activeIdx = 0;

        var progCard = document.createElement("div");
        progCard.className = "app-update-progress-card";
        progCard.setAttribute("role", "status");

        var stepsRow = document.createElement("div");
        stepsRow.className = "app-update-steps";
        phases.forEach(function (phase, idx) {
          var stepEl = document.createElement("span");
          var isDone = idx < activeIdx;
          var isActive = idx === activeIdx;
          stepEl.className = "app-update-step" + (isDone ? " is-done" : (isActive ? " is-active" : ""));
          stepEl.textContent = isDone ? "✓ " + AU("phase_done_" + phase) : AU("phase_" + phase);
          stepsRow.appendChild(stepEl);
        });
        progCard.appendChild(stepsRow);
        appUpdateModalBodyEl.appendChild(progCard);
      }

      /* Install error or refresh error card */
      var activeErr = flow.installError || flow.previewError;
      if (activeErr) {
        var errCard = document.createElement("div");
        errCard.className = "upgrade-error-card";
        errCard.setAttribute("role", "alert");
        var errTxt = document.createElement("div");
        errTxt.className = "upgrade-error-text";
        errTxt.textContent = localizeAppUpdateError(activeErr);
        errCard.appendChild(errTxt);
        var errAct = document.createElement("div");
        errAct.className = "upgrade-error-actions";
        var inlineRetryBtn = document.createElement("button");
        inlineRetryBtn.type = "button";
        inlineRetryBtn.className = "btn-soft";
        inlineRetryBtn.disabled = Boolean(flow.loading || flow.installing);
        inlineRetryBtn.textContent = AU("modal_retry_btn");
        inlineRetryBtn.addEventListener("click", function () {
          retryAppUpdateAction();
        });
        errAct.appendChild(inlineRetryBtn);
        errCard.appendChild(errAct);
        appUpdateModalBodyEl.appendChild(errCard);
      }
    }

    // Status already has verified notes while the file comparison and model opinion load.
    var rawNotes = prev && typeof prev.notes === "string" ? prev.notes : "";
    if (!rawNotes.trim() && st && st.ok && st.available && (!prev || prev.version === st.available) &&
        typeof st.notes === "string") {
      rawNotes = st.notes;
    }
    if (prev || rawNotes.trim()) {
      /* Plain-text release notes (preserving line breaks); the versions stand under the dialog's title */
      var notesCard = document.createElement("div");
      notesCard.className = "upgrade-notes-card";

      var notesHeadLabel = document.createElement("div");
      notesHeadLabel.className = "app-update-section-label";
      notesHeadLabel.textContent = AU("notes_heading");
      notesCard.appendChild(notesHeadLabel);

      if (rawNotes.trim()) {
        var notesTxt = document.createElement("div");
        notesTxt.className = "upgrade-notes-text";
        notesTxt.textContent = rawNotes;
        notesCard.appendChild(notesTxt);
      } else {
        var notesEmpty = document.createElement("div");
        notesEmpty.className = "app-update-notes-empty";
        notesEmpty.textContent = AU("notes_empty");
        notesCard.appendChild(notesEmpty);
      }
      appUpdateModalBodyEl.appendChild(notesCard);
    }

    if (prev) {
      /* AI interpretation card marked with model opinion label */
      var opinionInfo = resolveAppUpdateOpinion(prev);
      var opinionCard = document.createElement("div");
      opinionCard.className = "app-update-opinion-card";

      var opinionHead = document.createElement("div");
      opinionHead.className = "app-update-opinion-head";

      var opinionTag = document.createElement("span");
      opinionTag.className = "upgrade-model-tag";
      opinionTag.textContent = AU("opinion_label");
      opinionHead.appendChild(opinionTag);

      var opinionNote = document.createElement("span");
      opinionNote.className = "upgrade-interp-note";
      opinionNote.textContent = AU("opinion_disclaimer");
      opinionHead.appendChild(opinionNote);

      opinionCard.appendChild(opinionHead);

      var opinionBody = document.createElement("div");
      opinionBody.className = "app-update-opinion-text" + (opinionInfo.tone ? " " + opinionInfo.tone : "");
      opinionBody.textContent = opinionInfo.text;
      opinionCard.appendChild(opinionBody);
      appUpdateModalBodyEl.appendChild(opinionCard);

      /* Changed files grouped by Added / Modified / Removed (collapsible, monospace paths) */
      var filesObj = (prev.files && typeof prev.files === "object") ? prev.files : {};
      var addedFiles = Array.isArray(filesObj.added) ? filesObj.added.filter(function (p) { return typeof p === "string"; }) : [];
      var modifiedFiles = Array.isArray(filesObj.modified) ? filesObj.modified.filter(function (p) { return typeof p === "string"; }) : [];
      var removedFiles = Array.isArray(filesObj.removed) ? filesObj.removed.filter(function (p) { return typeof p === "string"; }) : [];
      var totalFiles = addedFiles.length + modifiedFiles.length + removedFiles.length;

      var filesCard = document.createElement("section");
      filesCard.className = "app-update-files-card";

      var filesHead = document.createElement("div");
      filesHead.className = "app-update-files-head";

      var filesTitle = document.createElement("h3");
      filesTitle.className = "app-update-files-title";
      filesTitle.textContent = AU("files_heading") + " · " + TN("shell.update_files_total", totalFiles);
      filesHead.appendChild(filesTitle);

      var filesChips = document.createElement("div");
      filesChips.className = "upgrade-count-chips";
      [
        { cls: addedFiles.length > 0 ? "upgrade-count-chip--add" : "upgrade-count-chip--zero", text: AU("count_added", { n: addedFiles.length }) },
        { cls: modifiedFiles.length > 0 ? "upgrade-count-chip--conflict" : "upgrade-count-chip--zero", text: AU("count_modified", { n: modifiedFiles.length }) },
        { cls: removedFiles.length > 0 ? "upgrade-count-chip--remove" : "upgrade-count-chip--zero", text: AU("count_removed", { n: removedFiles.length }) }
      ].forEach(function (c) {
        var chip = document.createElement("span");
        chip.className = "upgrade-count-chip " + c.cls;
        chip.textContent = c.text;
        filesChips.appendChild(chip);
      });
      filesHead.appendChild(filesChips);
      filesCard.appendChild(filesHead);

      if (!totalFiles) {
        var noFilesEl = document.createElement("div");
        noFilesEl.className = "upgrade-section-empty";
        noFilesEl.textContent = AU("files_none");
        filesCard.appendChild(noFilesEl);
      } else {
        var groupWrap = document.createElement("div");
        groupWrap.className = "app-update-file-groups";

        [
          { kind: "added", symbol: "+", label: AU("files_added"), items: addedFiles },
          { kind: "modified", symbol: "~", label: AU("files_modified"), items: modifiedFiles },
          { kind: "removed", symbol: "-", label: AU("files_removed"), items: removedFiles }
        ].forEach(function (grp) {
          var count = grp.items.length;
          var isExpanded = count > 0 && Boolean(flow.expandedGroups && flow.expandedGroups[grp.kind]);

          var grpEl = document.createElement("div");
          grpEl.className = "app-update-file-group";

          var toggleBtn = document.createElement("button");
          toggleBtn.type = "button";
          toggleBtn.className = "app-update-file-group-btn";
          toggleBtn.disabled = count === 0;
          toggleBtn.setAttribute("aria-expanded", isExpanded ? "true" : "false");

          var chev = document.createElement("span");
          chev.className = "upgrade-collapse-chev";
          chev.setAttribute("aria-hidden", "true");
          chev.textContent = count === 0 ? "·" : (isExpanded ? "▾" : "▸");
          toggleBtn.appendChild(chev);

          var badge = document.createElement("span");
          badge.className = "app-update-file-badge app-update-file-badge--" + grp.kind;
          badge.setAttribute("aria-hidden", "true");
          badge.textContent = grp.symbol;
          toggleBtn.appendChild(badge);

          var nameEl = document.createElement("span");
          nameEl.className = "app-update-file-group-name";
          nameEl.textContent = grp.label;
          toggleBtn.appendChild(nameEl);

          var cntEl = document.createElement("span");
          cntEl.className = "upgrade-section-count";
          cntEl.textContent = count > 0 ? String(count) : AU("group_empty");
          toggleBtn.appendChild(cntEl);

          grpEl.appendChild(toggleBtn);

          if (count > 0) {
            var ul = document.createElement("ul");
            ul.className = "app-update-file-list" + (isExpanded ? "" : " is-hidden-el");
            grp.items.forEach(function (filePath) {
              var li = document.createElement("li");
              li.className = "app-update-file-path";
              li.textContent = filePath;
              ul.appendChild(li);
            });
            toggleBtn.addEventListener("click", function () {
              var next = !Boolean(flow.expandedGroups[grp.kind]);
              flow.expandedGroups[grp.kind] = next;
              ul.classList.toggle("is-hidden-el", !next);
              chev.textContent = next ? "▾" : "▸";
              toggleBtn.setAttribute("aria-expanded", next ? "true" : "false");
            });
            grpEl.appendChild(ul);
          }

          groupWrap.appendChild(grpEl);
        });

        filesCard.appendChild(groupWrap);
      }
      appUpdateModalBodyEl.appendChild(filesCard);

      /* Signature and file hash verification notice */
      var verifyRow = document.createElement("div");
      verifyRow.className = "app-update-verify-note";
      var verifyIcon = document.createElement("span");
      verifyIcon.className = "app-update-verify-icon";
      verifyIcon.setAttribute("aria-hidden", "true");
      var shieldSvg = cloneTemplateIcon("icon-shield-check-tpl");
      if (shieldSvg) verifyIcon.appendChild(shieldSvg);
      verifyRow.appendChild(verifyIcon);

      var verifyTxt = document.createElement("span");
      verifyTxt.textContent = AU("verify_line");
      verifyRow.appendChild(verifyTxt);
      appUpdateModalBodyEl.appendChild(verifyRow);
    }

    /* Footer controls & hints */
    var hasErr = Boolean(flow.installError || flow.previewError);
    var readyToConfirm = canOpenAppUpdateConfirm();

    appUpdateCancelBtnEl.textContent = flow.installSuccess ? AU("modal_done") : AU("modal_close");
    appUpdateCancelBtnEl.disabled = Boolean(flow.installing);
    appUpdateCancelBtnEl.classList.toggle("is-only", Boolean(flow.installSuccess) || nothingToInstall);

    appUpdateRetryBtnEl.textContent = AU("modal_retry_btn");
    appUpdateRetryBtnEl.classList.toggle("is-hidden-el", !hasErr || Boolean(flow.installSuccess) || nothingToInstall);
    appUpdateRetryBtnEl.disabled = Boolean(flow.loading || flow.installing);

    appUpdateConfirmOpenBtnEl.classList.toggle("is-hidden-el", Boolean(flow.installSuccess) || nothingToInstall);
    appUpdateConfirmOpenBtnEl.textContent = AU("modal_update_btn");
    appUpdateConfirmOpenBtnEl.disabled = !readyToConfirm;

    if (flow.installSuccess || flow.installing) {
      appUpdateFooterHintEl.textContent = "";  // the card at the top says it
    } else if (flow.loading) {
      appUpdateFooterHintEl.textContent = AU("footer_loading");
    } else if (flow.installError) {
      appUpdateFooterHintEl.textContent = AU("footer_install_error");
    } else if (nothingToInstall) {
      appUpdateFooterHintEl.textContent = "";
    } else if (flow.previewError) {
      appUpdateFooterHintEl.textContent = AU("footer_preview_error");
    } else if (prev && prev.can_install !== true) {
      appUpdateFooterHintEl.textContent = AU("footer_cannot_install");
    } else if (readyToConfirm) {
      appUpdateFooterHintEl.textContent = AU("footer_ready");
    } else {
      appUpdateFooterHintEl.textContent = "";
    }
    // With nothing left to choose its row goes; otherwise it keeps its place (the style sheet).
    appUpdateFooterHintEl.classList.toggle("is-hidden-el", Boolean(flow.installSuccess || flow.installing || nothingToInstall));
  }

  function requestAppUpdatePreview(opts) {
    var flow = state.appUpdateFlow;
    if (!flow.open) return Promise.resolve();
    if (!window.DotBridgeData || typeof window.DotBridgeData.updatePreview !== "function") {
      flow.previewError = appUpdateFailure(null, "error_preview_fallback");
      renderAppUpdateModal();
      return Promise.resolve();
    }
    var reopenConfirmOnReady = Boolean(opts && opts.reopenConfirmOnReady);
    var reqId = ++flow.request;
    flow.loading = true;
    flow.previewError = "";
    flow.installError = "";
    flow.installSuccess = null;
    renderAppUpdateModal();

    return Promise.resolve(window.DotBridgeData.updatePreview()).then(function (res) {
      if (reqId !== flow.request || !flow.open) return;
      flow.loading = false;
      if (!res || res.ok === false) {
        flow.previewError = appUpdateFailure(res, "error_preview_fallback");
        flow.preview = null;
        renderAppUpdateModal();
        return;
      }
      flow.preview = res;
      flow.previewError = "";
      flow.installError = "";

      var filesObj = (res.files && typeof res.files === "object") ? res.files : {};
      var addedLen = Array.isArray(filesObj.added) ? filesObj.added.length : 0;
      var modLen = Array.isArray(filesObj.modified) ? filesObj.modified.length : 0;
      var remLen = Array.isArray(filesObj.removed) ? filesObj.removed.length : 0;
      flow.expandedGroups = {
        added: addedLen > 0 && addedLen <= 12,
        modified: modLen > 0 && modLen <= 12,
        removed: remLen > 0 && remLen <= 12
      };

      renderAppUpdateModal();
      if (appUpdateModalBodyEl) {
        appUpdateModalBodyEl.scrollTop = 0;
      }
      if (reopenConfirmOnReady && canOpenAppUpdateConfirm()) {
        openAppUpdateConfirmDialog();
      }
    }, function (err) {
      if (reqId !== flow.request || !flow.open) return;
      flow.loading = false;
      flow.previewError = appUpdateFailure({ error: (err && err.message) ? String(err.message) : "" },
        "error_preview_fallback");
      flow.preview = null;
      renderAppUpdateModal();
    });
  }

  function retryAppUpdateAction() {
    var flow = state.appUpdateFlow;
    if (flow.loading || flow.installing) return;
    var wasInstallErr = Boolean(flow.installError);
    requestAppUpdatePreview({ reopenConfirmOnReady: wasInstallErr });
  }

  function openAppUpdateModal(instant) {
    if (!appUpdateModalBackdropEl || !appUpdateModalEl) return;
    closeGroupMenu();
    closeContextMenu();
    closeAllCards();
    if (isUpgradeModalOpen()) {
      closeUpgradeModal(false);
    }

    var flow = state.appUpdateFlow;
    clearAppUpdateInstallTimers();
    flow.open = true;
    flow.confirmOpen = false;
    flow.loading = true;
    flow.installing = false;
    flow.installPhase = "";
    flow.preview = null;
    flow.previewError = "";
    flow.installError = "";
    flow.installSuccess = null;
    flow.expandedGroups = { added: true, modified: true, removed: true };
    flow.opener = document.activeElement;
    flow.confirmOpener = null;

    if (instant) {
      appUpdateModalBackdropEl.classList.add("is-instant");
    }
    appUpdateModalBackdropEl.classList.add("is-open");
    appUpdateModalBackdropEl.setAttribute("aria-hidden", "false");
    renderAppUpdateModal();

    if (instant) {
      requestAnimationFrame(function () {
        requestAnimationFrame(function () {
          appUpdateModalBackdropEl.classList.remove("is-instant");
        });
      });
    }
    requestAnimationFrame(function () {
      focusWithoutScroll(appUpdateModalCloseBtnEl || appUpdateModalEl);
    });

    if (!state.appUpdateStatus) {
      fetchAppUpdateStatus(false);
    }
    requestAppUpdatePreview({ reopenConfirmOnReady: false });
  }

  function closeAppUpdateModal(force) {
    var flow = state.appUpdateFlow;
    if (!flow.open) return false;
    if (flow.installing && !force) return false;
    if (flow.confirmOpen) {
      closeAppUpdateConfirmDialog(true);
    }
    clearAppUpdateInstallTimers();
    flow.open = false;
    flow.request += 1;
    flow.loading = false;
    flow.installing = false;
    flow.installPhase = "";

    if (appUpdateModalBackdropEl) {
      appUpdateModalBackdropEl.classList.remove("is-open");
      appUpdateModalBackdropEl.classList.remove("is-instant");
      appUpdateModalBackdropEl.setAttribute("aria-hidden", "true");
    }
    var opener = flow.opener;
    flow.opener = null;
    if (opener && typeof opener.focus === "function" && document.contains(opener)) {
      try {
        opener.focus();
      } catch (_err) {
        // Ignore focus errors on detached elements
      }
    }
    return true;
  }

  function renderAppUpdateConfirmDialog() {
    var flow = state.appUpdateFlow;
    var prev = flow.preview;
    if (!appUpdateConfirmDialogEl || !prev) return;
    var st = state.appUpdateStatus;
    var currentVer = (st && typeof st.current === "string") ? st.current.trim() : "";
    var newVer = typeof prev.version === "string" ? prev.version.trim() : "";

    appUpdateConfirmTitleEl.textContent = AU("confirm_title");
    appUpdateConfirmCloseBtnEl.setAttribute("aria-label", AU("modal_close"));
    appUpdateConfirmNoBtnEl.textContent = AU("confirm_cancel");
    appUpdateConfirmYesBtnEl.textContent = AU("confirm_yes");

    clearChildren(appUpdateConfirmTargetEl);
    var nameEl = document.createElement("div");
    nameEl.className = "leave-group-label";
    nameEl.textContent = "Dot Bridge";
    appUpdateConfirmTargetEl.appendChild(nameEl);

    var spanText = formatAppUpdateVersionSpan(currentVer, newVer);
    if (spanText) {
      var verEl = document.createElement("div");
      verEl.className = "leave-group-key";
      verEl.textContent = spanText;
      appUpdateConfirmTargetEl.appendChild(verEl);
    }

    appUpdateConfirmDescEl.textContent = AU("confirm_desc");
  }

  function openAppUpdateConfirmDialog() {
    if (!canOpenAppUpdateConfirm() || !appUpdateConfirmBackdropEl || !appUpdateConfirmDialogEl) return;
    var flow = state.appUpdateFlow;
    flow.confirmOpen = true;
    flow.confirmOpener = document.activeElement;
    renderAppUpdateConfirmDialog();
    appUpdateConfirmBackdropEl.classList.add("is-open");
    appUpdateConfirmBackdropEl.setAttribute("aria-hidden", "false");
    requestAnimationFrame(function () {
      focusWithoutScroll(appUpdateConfirmNoBtnEl || appUpdateConfirmDialogEl);
    });
  }

  function closeAppUpdateConfirmDialog(skipRestoreFocus) {
    var flow = state.appUpdateFlow;
    if (!flow.confirmOpen) return;
    flow.confirmOpen = false;
    if (appUpdateConfirmBackdropEl) {
      appUpdateConfirmBackdropEl.classList.remove("is-open");
      appUpdateConfirmBackdropEl.setAttribute("aria-hidden", "true");
    }
    var opener = flow.confirmOpener;
    flow.confirmOpener = null;
    if (!skipRestoreFocus && opener && typeof opener.focus === "function" && document.contains(opener)) {
      try {
        opener.focus();
      } catch (_err) {
        // Ignore focus errors
      }
    }
  }

  function executeAppUpdateInstall() {
    var flow = state.appUpdateFlow;
    if (!canOpenAppUpdateConfirm()) return;
    var previewHash = flow.preview.preview_hash;
    var targetVersion = flow.preview.version || "";
    var reqId = ++flow.request;

    closeAppUpdateConfirmDialog(true);
    clearAppUpdateInstallTimers();
    flow.installing = true;
    flow.installPhase = "downloading";
    flow.installError = "";
    flow.installSuccess = null;
    renderAppUpdateModal();
    if (appUpdateModalBodyEl) {
      appUpdateModalBodyEl.scrollTop = 0;
    }

    var isLive = window.DotBridgeData.hasBackend();
    var verifyDelay = isLive ? 800 : 280;
    var launchDelay = isLive ? 1800 : 560;

    flow.installTimers.push(setTimeout(function () {
      if (reqId !== flow.request || !flow.installing) return;
      flow.installPhase = "verifying";
      if (flow.open) renderAppUpdateModal();
    }, verifyDelay));

    flow.installTimers.push(setTimeout(function () {
      if (reqId !== flow.request || !flow.installing) return;
      flow.installPhase = "launching";
      if (flow.open) renderAppUpdateModal();
    }, launchDelay));

    var installCall = Promise.resolve(window.DotBridgeData.updateInstall(previewHash, true));
    var settledInstall = isLive
      ? installCall
      : new Promise(function (resolve, reject) {
          flow.installTimers.push(setTimeout(function () {
            installCall.then(resolve, reject);
          }, 840));
        });

    settledInstall.then(function (res) {
      if (reqId !== flow.request) return;
      clearAppUpdateInstallTimers();
      flow.installing = false;
      flow.installPhase = "";

      if (!res || res.ok === false) {
        flow.installError = appUpdateFailure(res, "error_install_fallback");
        if (flow.open) {
          renderAppUpdateModal();
          if (appUpdateModalBodyEl) appUpdateModalBodyEl.scrollTop = 0;
          focusWithoutScroll(appUpdateRetryBtnEl || appUpdateModalCloseBtnEl);
        } else {
          showToast(localizeAppUpdateError(flow.installError), 3600);
        }
        return;
      }

      var finalVer = (res && typeof res.version === "string" && res.version.trim())
        ? res.version.trim()
        : targetVersion;
      flow.installSuccess = { version: finalVer };
      if (flow.open) {
        renderAppUpdateModal();
        if (appUpdateModalBodyEl) appUpdateModalBodyEl.scrollTop = 0;
        focusWithoutScroll(appUpdateCancelBtnEl || appUpdateModalCloseBtnEl);
      } else {
        showToast(AU("success_title"), 3200);
      }
    }, function (err) {
      if (reqId !== flow.request) return;
      clearAppUpdateInstallTimers();
      flow.installing = false;
      flow.installPhase = "";
      flow.installError = appUpdateFailure({ error: (err && err.message) ? String(err.message) : "" },
        "error_install_fallback");
      if (flow.open) {
        renderAppUpdateModal();
        if (appUpdateModalBodyEl) appUpdateModalBodyEl.scrollTop = 0;
        focusWithoutScroll(appUpdateRetryBtnEl || appUpdateModalCloseBtnEl);
      } else {
        showToast(localizeAppUpdateError(flow.installError), 3600);
      }
    });
  }

  function applyInitialOpenParam() {
    if (initialOpenHandled) return;
    initialOpenHandled = true;
    renderPin();
    renderWindowButtons();
    renderSettingsUpdateSection();
    var openParam = window.DotBridgeData.getQueryParam("open");
    var groups = (state.data && Array.isArray(state.data.groups)) ? state.data.groups : [];
    var firstWritable = groups.find(function (g) { return g && !g.readonly; }) || groups[0] || null;
    if (openParam === "remind") {
      setRemindExpanded(true);
    } else if (openParam === "hotkey") {
      openHotkeyModal(true);
    } else if (openParam === "words") {
      fetchProjectInstructionsPreferences().then(function () { openWordsCard(true); });
    } else if (openParam === "settings") {
      openSettingsModal(true);
      var openPage = window.DotBridgeData.getQueryParam("page");
      if (openPage === "signin" || openPage === "general" || openPage === "about") showSettingsPage(openPage);
    } else if (openParam === "remarks") {
      openRemarksModal(true);
    } else if (openParam === "add-group" || (!groups.length && window.DotBridgeData.hasBackend())) {
      openAddGroupSheet(true);
    } else if (openParam === "invite" && firstWritable) {
      openInviteSheet(firstWritable, true);
    } else if (openParam === "group-info" && firstWritable) {
      openGroupInfoSheet(firstWritable, true);
    } else if (openParam === "leave" && groups[0]) {
      openLeaveGroupCard(groups[0], true);
    } else if (openParam === "mute" && firstWritable) {
      openMuteCard(firstWritable, true);
    } else if (openParam === "auto" && firstWritable) {
      openAutoDialog(firstWritable);
    } else if (openParam === "workdir" && groups[0]) {
      var qWorkdirGroup = window.DotBridgeData.getQueryParam("group");
      openWorkdirCard(groups.find(function (g) { return g && g.group === qWorkdirGroup; }) || groups[0], true);
    } else if (openParam === "notices") {
      openNoticeSheet(true);
    } else if (openParam === "update" || openParam === "app-update") {
      openAppUpdateModal(true);
    } else if (openParam === "upgrade") {
      var qExpandGroup = window.DotBridgeData.getQueryParam("group");
      openUpgradeModal(qExpandGroup || null, true);
    } else if (openParam === "warning") {
      var pending = (state.data && Array.isArray(state.data.pending)) ? state.data.pending : [];
      var firstWarn = pending.find(function (p) { return p && p.kind === "warning"; });
      if (firstWarn) {
        applyOptimisticTarget({
          chatOpen: true,
          group: firstWarn.group,
          filename: null,
          warning: firstWarn.sha || null
        });
      }
    }
  }

  var devicesCtrl = (window.DotBridgeDevices && devicesSectionEl)
    ? window.DotBridgeDevices.createDrawerController({
        sectionEl: devicesSectionEl,
        getActiveDeviceId: function () {
          return (state.chatTarget && state.chatTarget.chatOpen && state.chatTarget.device) || null;
        },
        getLanguage: getUiLang,
        drawRows: drawRows,
        onToast: showToast,
        onOpenDevice: function (dev) {
          closeGroupMenu();
          closeContextMenu();
          clearPendingSelection();
          closeAllCards();
          applyOptimisticTarget({
            chatOpen: true,
            group: null,
            filename: null,
            warning: null,
            device: dev.id
          });
          window.DotBridgeData.openDeviceChat(dev.id).then(function (res) {
            if (res && res.ok === false) {
              showToast(res.error || window.DotBridgeDevices.t(getUiLang(), "op_failed"), 3600);
              refresh();
              return;
            }
            if (!window.DotBridgeData.hasBackend()) {
              showToast(window.DotBridgeDevices.t(getUiLang(), "opened_device_preview", { name: dev.name || dev.id }));
            }
          });
        }
      })
    : null;

  var refreshVersion = 0;
  // Set by a language switch: the next refresh fetches and paints everything, whatever it was queued for (a
  // queued full refresh can be replaced by a focus one), so text the backend writes comes in the new language.
  var fullRefreshDue = false;
  function doRefresh(event) {
    var full = fullRefreshDue || Boolean(state.data && state.data.load_failed);
    fullRefreshDue = false;
    var clicks = scanClicks;   // a snapshot asked for from here on knows of these clicks on "Scan now"
    var langChanges = DotBridgeI18n.changeCount();
    var noticeCache = state.noticesCache;
    var focusEvent = event && event.kinds && event.kinds[0] === "focus";
    var focusOnly = !full && focusEvent && state.data && event.version === refreshVersion;
    var groups = focusOnly ? [] : !full && event && !focusEvent && event.version === refreshVersion + 1 ? event.groups : null;
    var version = event && event.version;
    if (version) refreshVersion = version;
    var targetRequest = window.DotBridgeData.chatTarget();
    var drawerRequest = focusOnly ? state.data : Number.isInteger(version)
      ? window.DotBridgeData.drawer(groups, version)
      : targetRequest.then(function (target) { return window.DotBridgeData.drawer(groups, target && target.version); });
    // The default handoff target may have been changed in the chat window: a saved setting refreshes everything.
    if (!groups) {
      Promise.resolve(window.DotBridgeData.getState(version)).then(function (review) {
        if (review) window.DotBridgeHandoff.useTargets(review.handoff_targets);
      }).catch(function () {});   // shown as it was
    }
    var refreshDevices = !groups || event.kinds.includes("devices");
    var devicesRequest = devicesCtrl && refreshDevices ? devicesCtrl.refresh() : Promise.resolve();
    return Promise.all([
      drawerRequest,
      targetRequest,
      groups && event.kinds.indexOf("notices") === -1 ? null : window.DotBridgeData.notices().catch(function () { return null; }),
      devicesRequest
    ]).then(function (results) {
      var data = results[0];
      var target = results[1];
      var noticesRes = results[2];
      // Discard a snapshot superseded by the sheet while the other calls were pending.
      if (noticesRes && noticesRes.ok !== false && noticeCache === state.noticesCache) {
        cacheNoticeList(noticesRes);
      }
      if (!data) return;
      if (data.ok === false) {
        var firstTime = !state.data;
        if (firstTime || state.data.load_failed) {
          // Nothing has been read yet: the lists say that, not that there is nothing, and the light is red.
          state.data = {groups: [], pending: [], starred: [], load_failed: true,
            status: {level: "red", line: typeof data.error === "string" ? data.error : ""}};
          state.lastRenderSig = "";
          renderAll();
        }
        if (!firstTime) showToast(data.error || T("notices.sidebar_load_failed"));
        return;
      }
      state.data = data;
      // Whether a scan runs that a click has started, only a snapshot asked for after the click can say: one that set
      // out before it (or the last one again, for a focus refresh) leaves the footer at "scanning".
      var ahead = footerAhead > 0;
      if (ahead && !focusOnly && clicks >= footerAhead) footerAhead = 0;
      // Only a fresh snapshot may change the language: a focus refresh reuses the last one, and a snapshot that
      // set out before a switch on this page still carries the language from before it.
      var languageChanged = !focusOnly && langChanges === DotBridgeI18n.changeCount() &&
        DotBridgeI18n.LANGS.indexOf(data.language) !== -1 && data.language !== DotBridgeI18n.lang();
      if (languageChanged) {
        if (state.settings) {
          state.settings.language = data.language;
          settingLangEl.value = data.language;
        }
        DotBridgeI18n.setLang(data.language);
        // A full snapshot is already in the new language; after a partial one, fetch everything once more.
        if (groups) refresh(); else fullRefreshDue = false;
      }
      if (!focusOnly) foundGroups.take(data.discovered);
      if (REMIND_MODES.indexOf(data.reminder_mode) !== -1) {
        state.reminderMode = data.reminder_mode;
      }
      if (typeof data.hotkey === "string") {
        state.hotkey = data.hotkey;
      }
      if (typeof data.hotkey_ready === "boolean") state.hotkeyReady = data.hotkey_ready;

      var validTarget = target && target.ok !== false ? target : null;
      var chatOpen = (validTarget && typeof validTarget.chat_open === "boolean")
        ? validTarget.chat_open
        : Boolean(data.chat_open);
      var targetGroup = (validTarget && validTarget.group) || null;
      var targetFilename = (validTarget && validTarget.filename) || null;
      var targetWarning = (validTarget && validTarget.warning) || null;
      var targetDevice = (validTarget && validTarget.device) || null;
      if (!targetWarning && targetFilename && typeof targetFilename === "string" && targetFilename.indexOf("warning:") === 0) {
        targetWarning = targetFilename.slice(8);
        targetFilename = null;
      }
      state.chatTarget = {
        chatOpen: chatOpen,
        group: targetGroup,
        filename: targetFilename,
        warning: targetWarning,
        device: targetDevice
      };
      if (devicesCtrl) devicesCtrl.syncActiveHighlight();

      var qTheme = window.DotBridgeData.getQueryParam("theme");
      if (qTheme === "dark" || qTheme === "light") {
        applyTheme(qTheme);
      } else if (data.theme) {
        applyTheme(data.theme);
      }
      if (typeof data.drawer_open === "boolean" && !window.DotBridgeData.hasBackend() && !window.DotBridgeData.isPreview()) {
        setDrawerOpen(data.drawer_open);
      }

      prunePendingSelection(data, state.chatTarget);
      syncWorkdirCard();
      if (state.autoDialog && !focusOnly) state.autoDialog();

      var nextSig = computeDrawerSignature(data, state.chatTarget);
      if (nextSig !== state.lastRenderSig) {
        state.lastRenderSig = nextSig;
        if (groups && !languageChanged) {
          state.activeNavKeys = computeActiveNavKeys(data, state.chatTarget);
          renderAppUpdateBanner();
          renderUpgradeBanner();
          if (!state.renamingGroup) renderGroups(data.groups);
          renderPending(data.pending);
          if (focusOnly || event.kinds.indexOf("starred") !== -1) renderStarred(data.starred);
          // Partial snapshots include health too. A later full refresh can have
          // this same signature and skip painting the footer altogether.
          renderFooter(data);
        } else {
          renderAll();
        }
      }
      if (ahead && !footerAhead) renderFooter(data);
      var forceUpgradeStatus = Boolean(
        event &&
        event.kinds &&
        !focusOnly &&
        (event.kinds.indexOf("groups") !== -1 || event.kinds.indexOf("scan") !== -1 || event.kinds.indexOf("config") !== -1)
      );
      refreshUpgradeStatuses(data.groups, forceUpgradeStatus);
      if (!focusOnly) {
        fetchGroupProjectFolders();
      }
      var forceAppUpdateStatus = Boolean(
        !state.appUpdateStatus ||
        (event && event.kinds && !focusOnly && (
          event.kinds.indexOf("scan") !== -1 ||
          event.kinds.indexOf("notices") !== -1 ||
          event.kinds.indexOf("config") !== -1 ||
          event.kinds.indexOf("update") !== -1
        ))
      );
      if (forceAppUpdateStatus) {
        fetchAppUpdateStatus(Boolean(state.appUpdateStatus));
      }
      if (state.contextMenuOpen && !state.batchBusy) {
        if (!state.selectedPendingKeys.size) {
          closeContextMenu();
        } else {
          updateContextMenuLabels();
          positionContextMenu(state.contextMenuPos.x, state.contextMenuPos.y);
        }
      }
      if (!state.settings) {
        ensureSettingsLoaded();
      }
      if (event && event.kinds && event.kinds.includes("setup") && !data.groups.length) openAddGroupSheet(true);
      applyInitialOpenParam();
    });
  }

  var refresh = window.DotBridgeData.createRefresher(doRefresh);

  if (cardBackdropEl) {
    cardBackdropEl.addEventListener("click", closeAllCards);
  }

  edgePeekEl.addEventListener("click", function () {
    window.DotBridgeData.toggleDrawer(true).then(function (res) {
      if (res && res.ok === false) {
        showToast(res.error || T("notices.sidebar_open_failed"));
        return;
      }
      var isOpen = res && typeof res.drawer_open === "boolean" ? res.drawer_open : true;
      setDrawerOpen(isOpen);
    });
  });

  if (collapseHandleEl) {
    collapseHandleEl.addEventListener("click", function () {
      collapseHandleEl.blur();
      closeContextMenu();
      window.DotBridgeData.toggleDrawer(false).then(function (res) {
        if (res && res.ok === false) {
          showToast(res.error || T("notices.sidebar_collapse_failed"));
          return;
        }
        if (!window.DotBridgeData.hasBackend()) {
          setDrawerOpen(false);
        }
      });
    });
  }

  if (scanBtnEl) {
    scanBtnEl.addEventListener("click", function () {
      window.DotBridgeData.scanNow().then(function (res) {
        if (res && res.ok === false) {
          showToast(res.error || T("notices.scan_failed"));
          return;
        }
        var code = res && res.code;
        if (code === "started" || code === "queued") {
          // A click during a scan is kept: another one follows it. Either way the footer says "scanning" now, and the
          // first snapshot asked for after the click draws it again even if nothing else has changed.
          scanClicks += 1;
          footerAhead = scanClicks;
          showScanning(true);
          refresh();
          return;
        }
        showToast(T(code === "setup" ? "notices.scan_needs_setup" : code === "closed" ? "notices.scan_not_running"
          : "notices.scan_failed"));
      });
    });
  }

  document.getElementById("open-remarks-btn").addEventListener("click", function () {
    openRemarksModal(false);
  });
  document.getElementById("close-remark-btn").addEventListener("click", closeAllCards);
  if (remarkGroupSelectEl) {
    remarkGroupSelectEl.addEventListener("change", function () {
      if (state.remarksSaving) return;
      var nextGroup = remarkGroupSelectEl.value;
      if (!nextGroup || nextGroup === state.remarksGroup) return;
      captureCurrentRemarksDraft();
      loadRemarksGroup(nextGroup);
    });
  }
  document.getElementById("save-remark-btn").addEventListener("click", saveRemarks);

  document.getElementById("open-hotkey-btn").addEventListener("click", function () {
    openHotkeyModal(false);
  });
  document.getElementById("close-hotkey-btn").addEventListener("click", closeAllCards);
  document.getElementById("clear-hotkey-btn").addEventListener("click", function () {
    hotkeyInputEl.value = "";
    setHotkeyError("");
    focusWithoutScroll(hotkeyInputEl);
  });
  document.getElementById("reset-hotkey-btn").addEventListener("click", function () {
    hotkeyInputEl.value = SETTING_DEFAULTS.hotkey;
    setHotkeyError("");
  });
  document.getElementById("save-hotkey-btn").addEventListener("click", saveHotkey);

  hotkeyInputEl.addEventListener("keydown", function (ev) {
    if (ev.key === "Escape" || ev.key === "Tab") {
      return;
    }
    if (ev.key === "Enter" && !ev.ctrlKey && !ev.altKey && !ev.shiftKey && !ev.metaKey) {
      ev.preventDefault();
      saveHotkey();
      return;
    }
    if ((ev.key === "Backspace" || ev.key === "Delete") && !ev.ctrlKey && !ev.altKey && !ev.shiftKey && !ev.metaKey) {
      ev.preventDefault();
      hotkeyInputEl.value = "";
      setHotkeyError("");
      return;
    }
    ev.preventDefault();
    var isPureModifier =
      ev.key === "Control" || ev.key === "Alt" || ev.key === "Shift" || ev.key === "Meta";
    var mods = [];
    if (ev.ctrlKey) mods.push("Ctrl");
    if (ev.altKey) mods.push("Alt");
    if (ev.shiftKey) mods.push("Shift");

    if (isPureModifier) {
      if (!mods.length) sayHotkeyError("notices.hotkey_modifier_error");
      return;
    }
    if (ev.metaKey) {
      sayHotkeyError("notices.hotkey_meta_error");
      return;
    }
    var mainKey = extractMainKey(ev);
    if (!mods.length || !mainKey) {
      sayHotkeyError("notices.hotkey_invalid_error");
      return;
    }
    var combo = mods.concat([mainKey]).join("+");
    hotkeyInputEl.value = combo;
    setHotkeyError("");
  });

  document.getElementById("open-settings-btn").addEventListener("click", function () {
    openSettingsModal(false);
  });
  ["signin", "general", "about"].forEach(function (page) {
    document.getElementById("settings-open-" + page).addEventListener("click", function () {
      showSettingsPage(page);
    });
  });
  settingsBack.addEventListener("click", settingsGoBack);
  document.getElementById("close-settings-btn").addEventListener("click", closeAllCards);

  document.getElementById("setting-ai-fix").addEventListener("click", function () {
    openSettingsSetup("ai");
  });
  if (settingAiToggleEl) {
    settingAiToggleEl.addEventListener("click", function () {
      state.aiSectionOpen = !state.aiSectionOpen;
      renderSettingsAiSection();
    });
  }

  apiAdd.addEventListener("click", openAddAi);
  document.getElementById("setting-api-cancel").addEventListener("click", settingsGoBack);
  apiProviderTab.addEventListener("click", function () { if (apiDraft.custom) setApiTab(false); });
  apiCustomTab.addEventListener("click", function () { if (!apiDraft.custom) setApiTab(true); });
  apiProvider.addEventListener("change", function () { setApiTab(false); });
  apiProtocol.addEventListener("change", changeApiDestination);
  apiUrl.addEventListener("input", changeApiDestination);
  apiReset.addEventListener("click", function () {
    apiUrl.value = currentProvider().base_url;
    changeApiDestination();
  });
  apiKey.addEventListener("input", function () {
    apiFeedback("");
    apiDraft.available = [];
    renderAvailableModels();
  });
  apiModel.addEventListener("keydown", function (ev) {
    if (ev.key === "Enter" && !ev.isComposing) {
      ev.preventDefault();
      addApiModel();
    }
  });
  document.getElementById("setting-api-add-model").addEventListener("click", addApiModel);
  ["fetch", "save", "test"].forEach(function (action) {
    document.getElementById("setting-api-" + action).addEventListener("click", function () {
      confirmDrawerApiAction(action);
    });
  });

  // The sidebar's part of a language change, whoever made it (the select below, drawer_data.language, the
  // handshake): redraw what is on screen; the next refresh fetches and paints everything.
  // Panels with words of their own add a DotBridgeI18n.onChange next to their render function.
  DotBridgeI18n.onChange(function () {
    fullRefreshDue = true;
    renderAppUpdateBanner();
    renderUpgradeBanner();
    renderSettingsUpdateSection();
    if (ghStatus && ghStatus.detail && settingsCardEl.classList.contains("is-open")) fetchSettingsGh();
    else if (ghRequest) renderSettingsGh();
    if (apiDraft) {
      updateApiHints();
      renderApiModels();
      apiFeedback("");
    }
    if (!state.data) return;  // the first refresh paints the rest in the current language
    fetchAppUpdateStatus(true);
    if (!state.renamingGroup) renderGroups(state.data.groups);
    state.lastRenderSig = "";
    if (state.upgradeFlow.open) renderUpgradeModal();
    if (state.upgradeFlow.confirmOpen) renderUpgradeConfirmDialog();
    if (state.appUpdateFlow.open) {
      renderAppUpdateModal();
      if (!state.appUpdateFlow.installing && !state.appUpdateFlow.installSuccess) {
        requestAppUpdatePreview({ reopenConfirmOnReady: false });
      }
    }
    if (state.appUpdateFlow.confirmOpen) renderAppUpdateConfirmDialog();
    if (state.noticeFlow.open) renderNoticeSheet();
    if (settingsCardEl.classList.contains("is-open")) {
      renderProjectInstructionsSection();
      fetchProjectInstructionsPreferences();
      fetchSetupHealth();
      fetchApiList();
      // The backend writes the option labels (AI backends, handoff targets) in the language: fetch them again.
      // A closed card fetches them when it opens.
      window.DotBridgeData.getSettings().then(function (settings) {
        if (settings && settings.ok !== false) renderSettingsModal(settings);
      });
    }
  });

  settingLangEl.addEventListener("change", function () {
    var next = settingLangEl.value;
    var prev = state.settings ? state.settings.language : next;
    window.DotBridgeData.setLanguage(next).then(function (res) {
      if (res && res.ok === false) {
        settingLangEl.value = prev;
        showToast(res.error || T("notices.language_failed"));
        return;
      }
      if (state.settings) state.settings.language = next;
      DotBridgeI18n.setLang(next);
      refresh();
    });
  });

  settingBackendEl.addEventListener("change", function () {
    var next = settingBackendEl.value;
    var prev = state.settings ? state.settings.backend : next;
    if (next === ADD_AI) {
      settingBackendEl.value = chosenBackend(state.settings);
      openAddAi();
      return;
    }
    function applyBackendChoice(confirmed) {
      window.DotBridgeData.setSetupBackend(next, confirmed).then(function (res) {
        if (res && res.ok === false) {
          settingBackendEl.value = prev || "";
          renderSettingsAiSection();
          showToast(res.error || DF("ai_switch_fail"));
          return;
        }
        Promise.all([
          window.DotBridgeData.getSettings().catch(function () { return null; }),
          fetchApiList(),
          fetchSetupHealth()
        ]).then(function (arr) {
          if (arr[0] && arr[0].ok !== false) renderSettingsModal(arr[0]);
          renderSettingsAiSection();
        });
      });
    }
    if (next === "none") {
      openDrawerDialog({
        title: DF("ai_skip_title"),
        confirmLabel: DF("ai_skip_confirm"),
        onClose: function () {
          if (state.settings && state.settings.backend !== "none") {
            settingBackendEl.value = prev || "";
            renderSettingsAiSection();
          }
        },
        build: function (body) {
          var notice = document.createElement("div");
          notice.className = "device-banner device-banner--warn";
          notice.textContent = (state.settings && state.settings.skip_notice) || DF("ai_skip_title");
          body.appendChild(notice);
        },
        onConfirm: function (modal) {
          modal.close();
          applyBackendChoice(true);
        }
      });
      return;
    }
    applyBackendChoice(false);
  });

  settingHandoffEl.addEventListener("change", function () {
    window.DotBridgeHandoff.saveDefault(settingHandoffEl.value, showToast);
  });

  settingAutoPauseBtnEl.addEventListener("click", toggleAutoPause);

  handoffDefaultBtnEl.addEventListener("click", function () {
    window.DotBridgeHandoff.toggleMenu({ key: "sidebar", anchor: handoffDefaultBtnEl, onError: showToast });
  });
  handoffDefaultBtnEl.addEventListener("keydown", window.DotBridgeHandoff.pressOnce);

  settingCloseEl.addEventListener("change", function () {
    var next = settingCloseEl.value;
    var prev = state.settings ? state.settings.close_action : next;
    window.DotBridgeData.setCloseAction(next).then(function (res) {
      if (res && res.ok === false) {
        renderCloseSelect(prev);
        showToast(res.error || T("shell.close_save_failed"));
        return;
      }
      if (state.settings) state.settings.close_action = next;
    });
  });

  if (uninstallButton) uninstallButton.addEventListener("click", function () {
    window.DotBridgeData.uninstall().then(function (res) {
      if (!res || !res.ok) showToast(T("shell.uninstall_failed"));
      else if (res.code === "preview") showToast(T("shell.uninstall_info"));
    });
  });

  settingTrayBtnEl.addEventListener("click", function () {
    var prev = Boolean(state.settings && state.settings.tray_enabled);
    var next = !prev;
    renderTraySwitch(next);
    window.DotBridgeData.setTray(next).then(function (res) {
      if (res && res.ok === false) {
        renderTraySwitch(prev);
        showToast(res.error || trayWord("failed"));
        return;
      }
      if (state.settings) state.settings.tray_enabled = next;
    });
  });

  if (settingProjRulesBtnEl) {
    settingProjRulesBtnEl.addEventListener("click", function () {
      if (state.projRulesSaving) return;
      var prev = Boolean(state.preferences && state.preferences.project_instructions === true);
      var next = !prev;
      state.projRulesSaving = true;
      if (!state.preferences) state.preferences = {};
      state.preferences.project_instructions = next;
      renderProjectInstructionsSection();
      window.DotBridgeData.setPreferences({ project_instructions: next }).then(function (res) {
        state.projRulesSaving = false;
        if (!res || res.ok === false) {
          state.preferences.project_instructions = prev;
          renderProjectInstructionsSection();
          showToast((res && res.error) || PR("toggle_fail"));
          return;
        }
        showToast(PR(next ? "toggle_on" : "toggle_off"));
        fetchProjectInstructionsPreferences();
      }).catch(function () {
        state.projRulesSaving = false;
        state.preferences.project_instructions = prev;
        renderProjectInstructionsSection();
        showToast(PR("toggle_fail"));
      });
    });
  }

  // The global AI files: turning them on first shows which files get what (the preferences' preview); only
  // agreeing to it turns them on, with that preview's value (the backend refuses anything else). Off at once.
  function saveGlobalRules(next, confirm, dialog) {
    var prev = Boolean(state.preferences && state.preferences.global_instructions === true);
    var values = next ? { global_instructions: true, global_confirm: confirm } : { global_instructions: false };
    state.projRulesSaving = true;
    if (!state.preferences) state.preferences = {};
    state.preferences.global_instructions = next;
    renderProjectInstructionsSection();
    if (dialog) dialog.setBusy(true);
    function failed(res) {
      state.projRulesSaving = false;
      state.preferences.global_instructions = prev;
      renderProjectInstructionsSection();
      if (dialog) dialog.close();
      showToast((res && res.error) || PR("toggle_fail"));
      fetchProjectInstructionsPreferences();
    }
    window.DotBridgeData.setPreferences(values).then(function (res) {
      if (!res || res.ok === false) {
        failed(res);
        return;
      }
      state.projRulesSaving = false;
      if (dialog) dialog.close();
      showToast(PR(next ? "global_on" : "global_off"));
      fetchProjectInstructionsPreferences();
    }).catch(function () { failed(null); });
  }

  // What would be written now is asked for first (a group or a device may have changed since the settings opened).
  function askGlobalRules() {
    state.projRulesSaving = true;
    renderProjectInstructionsSection();
    fetchProjectInstructionsPreferences().then(function () {
      state.projRulesSaving = false;
      renderProjectInstructionsSection();
      showGlobalRules(state.preferences && state.preferences.global_instructions_preview);
    });
  }

  function showGlobalRules(shown) {
    if (!window.DotBridgeRulesDialog.lines(shown)) {
      showToast(PR("toggle_fail"));
      return;
    }
    openDrawerDialog({
      title: PR("global_title"),
      confirmLabel: PR("global_confirm"),
      build: function (body) { window.DotBridgeRulesDialog.fill(body, shown); },
      onConfirm: function (dialog) { saveGlobalRules(true, shown.confirm, dialog); }
    });
  }

  if (settingGlobalRulesBtnEl) {
    settingGlobalRulesBtnEl.addEventListener("click", function () {
      if (state.projRulesSaving) return;
      if (state.preferences && state.preferences.global_instructions === true) {
        saveGlobalRules(false);
      } else {
        askGlobalRules();
      }
    });
  }

  if (settingProjRulesCopyBtnEl) {
    if (settingProjRulesFilesTitleEl) settingProjRulesFilesTitleEl.addEventListener("click", function () {
      state.projRulesOpen = !state.projRulesOpen;
      renderProjectInstructionsSection();
    });
    settingProjRulesCopyBtnEl.addEventListener("click", function () {
      var files = (state.preferences && Array.isArray(state.preferences.project_instructions_files))
        ? state.preferences.project_instructions_files.filter(function (p) { return typeof p === "string" && p.trim(); })
        : [];
      if (!files.length) return;
      copyDrawerText(files.join("\n")).then(function (ok) {
        showToast(PR(ok ? "copied_all" : "copy_failed"));
      });
    });
  }

  document.getElementById("drawer-theme-btn").addEventListener("click", function () {
    var prevSetting = state.themeSetting;
    var next = state.theme === "dark" ? "light" : "dark";
    applyTheme(next);
    window.DotBridgeData.setTheme(next).then(function (res) {
      if (res && res.ok === false) {
        applyTheme(prevSetting);
        showToast(res.error || T("notices.theme_failed"));
      }
    });
  });

  if (pinBtnEl) {
    pinBtnEl.addEventListener("click", function () {
      var previous = drawerPinned;
      renderPin(!previous);
      window.DotBridgeData.setDrawerPinned(!previous).then(function (res) {
        if (!res || res.ok === false) {
          renderPin(previous);
          showToast((res && res.error) || P("failed"));
        } else if (typeof res.pinned === "boolean") {
          renderPin(res.pinned);
        }
      });
    });
  }

  if (minimizeBtnEl) {
    minimizeBtnEl.addEventListener("click", function () {
      window.DotBridgeData.minimizeDrawer().then(function (res) {
        if (!res || res.ok === false) showToast((res && res.error) || WS("minimize_failed"));
      });
    });
  }

  // Closing the window asks once what that is to do. The card lies over whatever is open, which stays as it is if
  // the user cancels (Esc, its own close button). The answer is kept and can be changed in More settings.
  var closeAskOpener = null;

  function isCloseAskOpen() {
    return closeAskBackdropEl.classList.contains("is-open");
  }

  function setCloseAskBusy(busy) {
    closeAskTrayBtnEl.disabled = closeAskQuitBtnEl.disabled = busy;
  }

  function openCloseAsk() {
    if (isCloseAskOpen()) return;
    closeAskOpener = document.activeElement;
    setCloseAskBusy(false);
    closeAskBackdropEl.classList.add("is-open");
    closeAskBackdropEl.setAttribute("aria-hidden", "false");
    requestAnimationFrame(function () {
      if (isCloseAskOpen()) focusWithoutScroll(closeAskTrayBtnEl);
    });
  }

  function closeCloseAsk() {
    if (!isCloseAskOpen()) return;
    closeAskBackdropEl.classList.remove("is-open");
    closeAskBackdropEl.setAttribute("aria-hidden", "true");
    if (closeAskOpener && typeof closeAskOpener.focus === "function" && document.contains(closeAskOpener)) {
      focusWithoutScroll(closeAskOpener);
    }
    closeAskOpener = null;
  }

  function closeSidebar(action) {
    window.DotBridgeData.closeDrawer(action).then(function (res) {
      if (!res || res.ok === false) {
        setCloseAskBusy(false);
        showToast((res && res.error) || WS("close_failed"));
      } else if (res.action === "ask") {
        openCloseAsk();
      } else {
        closeCloseAsk();
        if (!window.DotBridgeData.hasBackend()) setDrawerOpen(false);
      }
    });
  }

  if (closeBtnEl) {
    closeBtnEl.addEventListener("click", function () {
      closeSidebar();
    });
  }

  closeAskTrayBtnEl.addEventListener("click", function () {
    setCloseAskBusy(true);
    closeSidebar("tray");
  });

  closeAskQuitBtnEl.addEventListener("click", function () {
    setCloseAskBusy(true);
    closeSidebar("quit");
  });

  document.getElementById("close-ask-cancel-btn").addEventListener("click", closeCloseAsk);

  remindBtnEl.addEventListener("click", function () {
    setRemindExpanded(!state.remindExpanded);
  });

  remindTrackEl.querySelectorAll("[data-remind]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      if (Date.now() < dragState.suppressClickUntil) return;
      var mode = btn.getAttribute("data-remind");
      selectReminderMode(mode);
    });
  });

  function indexFromClientX(clientX) {
    var rect = remindTrackEl.getBoundingClientRect();
    if (!rect.width) return 1;
    var ratio = (clientX - rect.left) / rect.width;
    var idx = Math.floor(ratio * REMIND_MODES.length);
    return Math.max(0, Math.min(REMIND_MODES.length - 1, idx));
  }

  remindTrackEl.addEventListener("pointerdown", function (ev) {
    if (ev.button !== 0) return;
    dragState.active = true;
    dragState.moved = false;
    dragState.pointerId = ev.pointerId;
    dragState.startX = ev.clientX;
    dragState.previewIdx = indexFromClientX(ev.clientX);
  });

  remindTrackEl.addEventListener("pointermove", function (ev) {
    if (!dragState.active || ev.pointerId !== dragState.pointerId) return;
    if (!dragState.moved && Math.abs(ev.clientX - dragState.startX) > 4) {
      dragState.moved = true;
      remindTrackEl.classList.add("is-dragging");
      if (typeof remindTrackEl.setPointerCapture === "function") {
        try {
          remindTrackEl.setPointerCapture(ev.pointerId);
        } catch (_err) {
          // Ignore capture errors in synthetic events
        }
      }
    }
    if (dragState.moved) {
      var idx = indexFromClientX(ev.clientX);
      if (idx !== dragState.previewIdx) {
        dragState.previewIdx = idx;
        renderRemindTrackIndex(idx);
      }
    }
  });

  function finishTrackDrag(ev, commit) {
    if (!dragState.active || ev.pointerId !== dragState.pointerId) return;
    var wasMoved = dragState.moved;
    var finalIdx = dragState.previewIdx;
    dragState.active = false;
    dragState.moved = false;
    dragState.pointerId = null;
    remindTrackEl.classList.remove("is-dragging");
    if (wasMoved) {
      dragState.suppressClickUntil = Date.now() + 120;
      if (commit) {
        selectReminderMode(REMIND_MODES[finalIdx]);
      } else {
        renderRemindMode();
      }
    }
  }

  remindTrackEl.addEventListener("pointerup", function (ev) {
    finishTrackDrag(ev, true);
  });
  remindTrackEl.addEventListener("pointercancel", function (ev) {
    finishTrackDrag(ev, false);
  });

  /* ====== 多群组面板与菜单事件绑定 ====== */

  if (openAddGroupBtnEl) {
    openAddGroupBtnEl.addEventListener("click", function () {
      openAddGroupSheet(false);
    });
  }

  addGroupCloseBtnEl.addEventListener("click", function () {
    closeAllSheets(false);
  });

  addGroupBackBtnEl.addEventListener("click", function () {
    if (state.addFlow.busy) return;
    if (state.addFlow.step === "bridge-preview") {
      backToBridgeForm();
    } else if (state.addFlow.step === "bridge-form") {
      state.addFlow.step = "check";
      state.addFlow.subgroup = false;
      setBoxMessage(bridgeFormErrorEl, "");
      renderAddGroupSheet();
    } else {
      closeAllSheets(false);
    }
  });

  addGroupCheckBtnEl.addEventListener("click", runAddGroupCheck);

  cloneEl.addEventListener("input", invalidateCheck);
  browseCloneEl.addEventListener("click", async function () {
    var flow = state.addFlow;
    var result = await window.DotBridgeData.chooseWorkdir(cloneEl.value.trim());
    if (flow !== state.addFlow || flow.busy) return;
    if (!result || result.ok === false) {
      showToast(T("groupadmin.workdir_choose_failed"));
    } else if (result.path) {
      cloneEl.value = result.path;
      invalidateCheck();
    }
  });
  branchEl.addEventListener("input", invalidateCheck);
  addGroupLinkEl.addEventListener("input", function () {
    setBoxMessage(addLinkErrorEl, "");
    if (state.addFlow.checkResult && branchEl.value === state.addFlow.checkResult.branch) branchEl.value = "";
    invalidateCheck();
  });
  function invalidateCheck() {
    if (state.addFlow.checkResult) {
      state.addFlow.checkResult = null;
      renderAddGroupCheckResult(null);
    }
  }

  addGroupLinkEl.addEventListener("keydown", function (ev) {
    if (ev.key === "Enter") {
      ev.preventDefault();
      runAddGroupCheck();
    }
  });

  addGroupWorkdirEl.addEventListener("keydown", function (ev) {
    // 回车不触发加入提交，需显式点击按钮
    if (ev.key === "Enter") {
      ev.preventDefault();
    }
  });

  bridgeWorkdirEl.addEventListener("keydown", function (ev) {
    if (ev.key === "Enter") {
      ev.preventDefault();
    }
  });

  bridgeSubgroupNameEl.addEventListener("input", function () {
    sayBridgeSubgroupHint();
    renderAddGroupSheet();
  });
  bridgeSubgroupNameEl.addEventListener("keydown", function (ev) {
    if (ev.key === "Enter") {
      ev.preventDefault();
    }
  });

  // 预览确认步骤屏蔽回车键，防止误触发推送
  function blockEnterKey(ev) {
    if (ev.key === "Enter") {
      ev.preventDefault();
    }
  }
  addStepBridgePreviewEl.addEventListener("keydown", blockEnterKey);
  addGroupPrimaryBtnEl.addEventListener("keydown", function (ev) {
    if (ev.key === "Enter" && (state.addFlow.step === "bridge-preview" || state.addFlow.step === "check")) {
      ev.preventDefault();
    }
  });

  addGroupSecondaryBtnEl.addEventListener("click", function () {
    if (state.addFlow.busy) return;
    if (state.addFlow.step === "done") {
      closeAllSheets(true);
    } else if (state.addFlow.step === "bridge-preview") {
      backToBridgeForm();
    } else if (state.addFlow.step === "bridge-form") {
      state.addFlow.step = "check";
      state.addFlow.subgroup = false;
      setBoxMessage(bridgeFormErrorEl, "");
      renderAddGroupSheet();
    }
  });

  addGroupPrimaryBtnEl.addEventListener("click", function () {
    if (state.addFlow.busy) return;
    if (state.addFlow.step === "done") {
      var targetKey = state.addFlow.doneGroup;
      var targetLabel = state.addFlow.doneLabel;
      closeAllSheets(true);
      if (targetKey) selectAndOpenNewGroup(targetKey, targetLabel);
    } else if (state.addFlow.step === "check") {
      submitAddGroupJoin();
    } else if (state.addFlow.step === "bridge-form") {
      requestBridgePreview();
    } else if (state.addFlow.step === "bridge-preview") {
      confirmBridgePush();
    }
  });

  inviteCloseBtnEl.addEventListener("click", function () {
    closeAllSheets(false);
  });

  inviteBackBtnEl.addEventListener("click", function () {
    if (state.inviteFlow.busy) return;
    if (state.inviteFlow.step === "preview") {
      state.inviteFlow.step = "form";
      setBoxMessage(invitePreviewErrorEl, "");
      renderInviteSheet();
    } else {
      closeAllSheets(false);
    }
  });

  inviteLoginInputEl.addEventListener("keydown", function (ev) {
    if (ev.key === "Enter") {
      ev.preventDefault();
      requestInvitePreview();
    }
  });

  inviteStepPreviewEl.addEventListener("keydown", blockEnterKey);
  invitePrimaryBtnEl.addEventListener("keydown", function (ev) {
    if (ev.key === "Enter" && state.inviteFlow.step === "preview") {
      ev.preventDefault();
    }
  });

  inviteSecondaryBtnEl.addEventListener("click", function () {
    if (state.inviteFlow.busy) return;
    if (state.inviteFlow.step === "preview") {
      state.inviteFlow.step = "form";
      setBoxMessage(invitePreviewErrorEl, "");
      renderInviteSheet();
    } else {
      closeAllSheets(false);
    }
  });

  invitePrimaryBtnEl.addEventListener("click", function () {
    if (state.inviteFlow.busy) return;
    if (state.inviteFlow.step === "form") {
      requestInvitePreview();
    } else {
      confirmInvitePush();
    }
  });

  groupInfoCloseBtnEl.addEventListener("click", function () {
    closeAllSheets(false);
  });
  groupInfoBackBtnEl.addEventListener("click", groupInfoBack);
  groupInfoSecondaryBtnEl.addEventListener("click", groupInfoBack);
  [groupInfoNameEl, groupInfoProjectEl].forEach(function (el) {
    el.addEventListener("keydown", function (ev) {
      if (ev.key === "Enter") {
        ev.preventDefault();
        requestGroupInfoPreview();
      }
    });
  });
  groupInfoStepPreviewEl.addEventListener("keydown", blockEnterKey);
  groupInfoPrimaryBtnEl.addEventListener("keydown", function (ev) {
    if (ev.key === "Enter" && state.groupInfoFlow.step === "preview") {
      ev.preventDefault();
    }
  });
  groupInfoPrimaryBtnEl.addEventListener("click", function () {
    if (state.groupInfoFlow.busy) return;
    if (state.groupInfoFlow.step === "form") {
      requestGroupInfoPreview();
    } else {
      confirmGroupInfoPush();
    }
  });

  closeLeaveGroupBtnEl.addEventListener("click", closeAllCards);
  cancelLeaveGroupBtnEl.addEventListener("click", closeAllCards);
  retryLeaveGroupBtnEl.addEventListener("click", function () {
    if (state.leaveTarget) openLeaveGroupCard({ group: state.leaveTarget.group, label: state.leaveTarget.label }, true);
  });
  leaveGroupCardEl.addEventListener("keydown", blockEnterKey);
  confirmLeaveGroupBtnEl.addEventListener("keydown", blockEnterKey);
  confirmLeaveGroupBtnEl.addEventListener("click", confirmLeaveGroup);

  closeMuteGroupBtnEl.addEventListener("click", closeAllCards);
  cancelMuteGroupBtnEl.addEventListener("click", closeAllCards);
  retryMuteGroupBtnEl.addEventListener("click", function () {
    var target = state.muteTarget;
    if (target) openMuteCard({ group: target.group, label: target.label, muted: !target.on }, true);
  });
  muteGroupCardEl.addEventListener("keydown", blockEnterKey);
  confirmMuteGroupBtnEl.addEventListener("keydown", blockEnterKey);
  confirmMuteGroupBtnEl.addEventListener("click", confirmMute);

  document.getElementById("close-workdir-btn").addEventListener("click", closeAllCards);
  workdirInputEl.addEventListener("keydown", function (ev) {
    if (ev.key === "Enter") {
      ev.preventDefault();
      if (!workdirLinkBtnEl.disabled) linkWorkdir();
    }
  });
  workdirLinkBtnEl.addEventListener("click", linkWorkdir);
  workdirUnlinkBtnEl.addEventListener("click", unlinkWorkdir);
  workdirHooksEl.addEventListener("change", toggleWorkdirHooks);
  workdirRunningEl.addEventListener("change", toggleWorkdirRunning);

  if (noticeBtnEl) {
    noticeBtnEl.addEventListener("click", function () {
      // The top bar stays in reach while something else is open. Notices take its place, unless it is busy. Pressed
      // again, the bell closes the notices, but not an announcement that is being written or sent.
      if (isAnySheetBusy() || state.leaveBusy) return;
      var notices = state.noticeFlow;
      if (notices.open) {
        if (notices.view !== "confirm" && !(notices.view === "compose" && notices.announceText.trim())) closeAllSheets(false);
        return;
      }
      closeAppUpdateModal(false);
      closeUpgradeModal(false);
      if (devicesCtrl && devicesCtrl.isModalOpen()) devicesCtrl.closeModal();
      if (isAppUpdateModalOpen() || isUpgradeModalOpen() || (devicesCtrl && devicesCtrl.isModalOpen())) return;
      openNoticeSheet(false);
    });
  }
  if (noticeCloseBtnEl) {
    noticeCloseBtnEl.addEventListener("click", function () {
      closeAllSheets(false);
    });
  }
  if (noticeBackBtnEl) {
    noticeBackBtnEl.addEventListener("click", function () {
      var flow = state.noticeFlow;
      if (flow.announceBusy) return;
      if (flow.view === "history") {
        flow.view = "recent";
        renderNoticeSheet();
        resetSheetBodyScroll(noticeSheetEl);
      } else if (flow.view === "compose") {
        flow.announceRequest += 1;
        returnToNoticeRecent(false);
      } else if (flow.view === "confirm") {
        flow.announceRequest += 1;
        if (hasPartialSuccessResults(flow)) {
          returnToNoticeRecent(true);
        } else {
          flow.view = "compose";
          flow.announceResults = null;
          setBoxMessage(noticeConfirmErrorEl, "");
          renderNoticeSheet();
          resetSheetBodyScroll(noticeSheetEl);
        }
      } else {
        closeAllSheets(false);
      }
    });
  }
  if (noticeHistoryBtnEl) {
    noticeHistoryBtnEl.addEventListener("click", openNoticeHistory);
  }
  if (noticeLoadMoreBtnEl) {
    noticeLoadMoreBtnEl.addEventListener("click", loadMoreNoticeHistory);
  }
  if (noticeAnnounceBtnEl) {
    noticeAnnounceBtnEl.addEventListener("click", openAnnounceCompose);
  }
  if (noticeAdminRefreshBtnEl) {
    noticeAdminRefreshBtnEl.addEventListener("click", function () {
      if (state.noticeFlow.announceBusy || state.noticeFlow.adminLoading) return;
      loadAdminGroups(true, { fromCompose: true });
    });
  }
  if (noticeAnnounceTextEl) {
    noticeAnnounceTextEl.addEventListener("input", function () {
      setBoxMessage(noticeComposeErrorEl, "");
      updateAnnounceComposeControls();
    });
  }
  if (noticeViewConfirmEl) {
    noticeViewConfirmEl.addEventListener("keydown", blockEnterKey);
  }
  if (noticePrimaryBtnEl) {
    noticePrimaryBtnEl.addEventListener("keydown", function (ev) {
      if (ev.key === "Enter" && state.noticeFlow.view === "confirm") {
        ev.preventDefault();
      }
    });
    noticePrimaryBtnEl.addEventListener("click", function () {
      if (state.noticeFlow.announceBusy) return;
      if (state.noticeFlow.view === "compose") {
        requestAnnouncePreview();
      } else if (state.noticeFlow.view === "confirm") {
        confirmAnnounceSend();
      }
    });
  }
  if (noticeSecondaryBtnEl) {
    noticeSecondaryBtnEl.addEventListener("click", function () {
      var flow = state.noticeFlow;
      if (flow.announceBusy) return;
      if (flow.view === "compose") {
        flow.announceRequest += 1;
        returnToNoticeRecent(false);
      } else if (flow.view === "confirm") {
        flow.announceRequest += 1;
        if (hasPartialSuccessResults(flow)) {
          returnToNoticeRecent(true);
        } else {
          flow.view = "compose";
          flow.announceResults = null;
          setBoxMessage(noticeConfirmErrorEl, "");
          renderNoticeSheet();
          resetSheetBodyScroll(noticeSheetEl);
        }
      }
    });
  }

  if (groupContextMenuEl) {
    groupContextMenuEl.addEventListener("keydown", function (ev) {
      if (groupContextMenuEl.classList.contains("is-hidden-el")) return;
      var key = ev.key;
      if (key !== "ArrowDown" && key !== "ArrowUp" && key !== "Home" && key !== "End") return;
      var items = Array.prototype.slice.call(
        groupContextMenuEl.querySelectorAll(".group-menu-item:not(:disabled)")
      );
      if (!items.length) return;
      ev.preventDefault();
      var idx = items.indexOf(document.activeElement);
      var nextIdx = 0;
      if (key === "ArrowDown") {
        nextIdx = idx >= 0 ? (idx + 1) % items.length : 0;
      } else if (key === "ArrowUp") {
        nextIdx = idx >= 0 ? (idx - 1 + items.length) % items.length : items.length - 1;
      } else if (key === "End") {
        nextIdx = items.length - 1;
      }
      focusWithoutScroll(items[nextIdx]);
    });
  }

  document.addEventListener("click", function (ev) {
    if (
      groupContextMenuEl &&
      !groupContextMenuEl.classList.contains("is-hidden-el") &&
      !groupContextMenuEl.contains(ev.target)
    ) {
      closeGroupMenu();
    }
  });

  if (drawerScrollEl) {
    drawerScrollEl.addEventListener("scroll", closeGroupMenu, { passive: true });
  }
  // The group list scrolls in itself: its menu goes as it does. The order held while the pointer or the keyboard is
  // in the list (groupOrderHeld) follows when they leave; the focus is let settle first, as for the review list.
  groupListEl.addEventListener("scroll", function () {
    closeGroupMenu();
    markGroupListEnds();
  }, { passive: true });
  window.addEventListener("resize", markGroupListEnds);
  groupListEl.addEventListener("mouseenter", function () { pointerInGroups = true; });
  groupListEl.addEventListener("mouseleave", function (ev) {
    pointerInGroups = false;
    // Straight into the list of groups found, right below: that one holds the order from now on.
    if (!document.getElementById("found-groups").contains(ev.relatedTarget)) settleGroupOrder();
  });
  groupListEl.addEventListener("focusout", function () { setTimeout(settleGroupOrder, 0); });

  if (ctxMarkReadBtnEl) {
    ctxMarkReadBtnEl.addEventListener("click", function () {
      runPendingBatchAction("markRead");
    });
  }

  if (ctxHandoffBtnEl) {
    ctxHandoffBtnEl.addEventListener("click", function () {
      runPendingBatchAction("handoff");
    });
  }

  document.addEventListener("click", function (ev) {
    if (!pendingDrag.suppressNextClick) return;
    clearPendingClickSuppress();
    ev.preventDefault();
    ev.stopPropagation();
  }, true);

  document.addEventListener("contextmenu", function (ev) {
    var tgt = ev.target;
    var editable = tgt && (tgt.isContentEditable || /^(INPUT|TEXTAREA)$/.test(tgt.tagName));
    if (!editable) ev.preventDefault();
    if (state.contextMenuOpen && (!contextMenuEl || !contextMenuEl.contains(ev.target))) {
      closeContextMenu();
    }
  });

  document.addEventListener("pointerdown", function (ev) {
    var inContextMenu = Boolean(contextMenuEl && contextMenuEl.contains(ev.target));
    if (state.contextMenuOpen && !inContextMenu) {
      closeContextMenu();
    }
    if (ev.button !== 0) return;

    var letterBtn = pendingListEl ? getClosestElement(ev.target, "[data-queue-key]") : null;
    var isPendingLetter = Boolean(letterBtn && pendingListEl.contains(letterBtn));

    if (ev.ctrlKey || ev.metaKey) {
      if (isPendingLetter && !state.batchBusy) {
        startPendingDrag(ev, letterBtn);
      }
      return;
    }

    if (!inContextMenu && !isPendingLetter && !state.batchBusy) {
      clearPendingSelection();
    }
  });

  window.addEventListener("pointermove", handlePendingDragMove);
  window.addEventListener("pointerup", function (ev) {
    if (!pendingDrag.active) return;
    if (pendingDrag.pointerId !== null && ev.pointerId !== undefined && ev.pointerId !== pendingDrag.pointerId) {
      return;
    }
    finishPendingDrag(true);
  });
  window.addEventListener("pointercancel", function (ev) {
    if (!pendingDrag.active) return;
    if (pendingDrag.pointerId !== null && ev.pointerId !== undefined && ev.pointerId !== pendingDrag.pointerId) {
      return;
    }
    finishPendingDrag(false);
  });

  if (drawerScrollEl) {
    drawerScrollEl.addEventListener("scroll", closeContextMenu, { passive: true });
  }
  window.addEventListener("scroll", closeContextMenu, { passive: true });
  window.addEventListener("blur", function () {
    closeContextMenu();
    if (pendingDrag.active) {
      finishPendingDrag(false);
    }
  });

  if (upgradeModalCloseBtnEl) {
    upgradeModalCloseBtnEl.addEventListener("click", function () {
      closeUpgradeModal(false);
    });
  }
  if (upgradeCancelBtnEl) {
    upgradeCancelBtnEl.addEventListener("click", function () {
      closeUpgradeModal(false);
    });
  }
  if (upgradeChooseBtnEl) {
    upgradeChooseBtnEl.addEventListener("click", function () {
      jumpToFirstConflictGroup();
    });
  }
  if (upgradeRetryBtnEl) {
    upgradeRetryBtnEl.addEventListener("click", function () {
      var flow = state.upgradeFlow;
      if (flow.confirming || flow.statusLoading) return;
      var failedPreviewKeys = getPreviewErrorUpgradeKeys();
      failedPreviewKeys.forEach(function (k) {
        var entry = flow.entries[k];
        if (entry && !entry.loading && !entry.updatingChoice) {
          requestUpgradePreview(k, entry.choices, { isChoiceUpdate: false });
        }
      });
    });
  }
  if (upgradeConfirmOpenBtnEl) {
    upgradeConfirmOpenBtnEl.addEventListener("click", function () {
      openUpgradeConfirmDialog(getEligibleUpgradeKeys());
    });
  }
  if (upgradeModalBackdropEl) {
    upgradeModalBackdropEl.addEventListener("click", function (ev) {
      if (ev.target === upgradeModalBackdropEl && !isUpgradeConfirmOpen()) {
        closeUpgradeModal(false);
      }
    });
  }
  if (upgradeConfirmCloseBtnEl) {
    upgradeConfirmCloseBtnEl.addEventListener("click", function () {
      closeUpgradeConfirmDialog(false);
    });
  }
  if (upgradeConfirmNoBtnEl) {
    upgradeConfirmNoBtnEl.addEventListener("click", function () {
      closeUpgradeConfirmDialog(false);
    });
  }
  if (upgradeConfirmBackdropEl) {
    upgradeConfirmBackdropEl.addEventListener("click", function (ev) {
      if (ev.target === upgradeConfirmBackdropEl) {
        closeUpgradeConfirmDialog(false);
      }
    });
  }
  if (upgradeConfirmYesBtnEl) {
    upgradeConfirmYesBtnEl.addEventListener("click", function () {
      executeUpgradeConfirm();
    });
  }

  if (settingCheckUpdateBtnEl) {
    settingCheckUpdateBtnEl.addEventListener("click", runManualUpdateCheck);
  }
  if (settingViewUpdateBtnEl) {
    settingViewUpdateBtnEl.addEventListener("click", function () {
      closeAllCards();
      openAppUpdateModal(false);
    });
  }

  if (appUpdateModalCloseBtnEl) {
    appUpdateModalCloseBtnEl.addEventListener("click", function () {
      closeAppUpdateModal(false);
    });
  }
  if (appUpdateCancelBtnEl) {
    appUpdateCancelBtnEl.addEventListener("click", function () {
      closeAppUpdateModal(false);
    });
  }
  if (appUpdateRetryBtnEl) {
    appUpdateRetryBtnEl.addEventListener("click", function () {
      retryAppUpdateAction();
    });
  }
  if (appUpdateConfirmOpenBtnEl) {
    appUpdateConfirmOpenBtnEl.addEventListener("click", function () {
      openAppUpdateConfirmDialog();
    });
  }
  if (appUpdateModalBackdropEl) {
    appUpdateModalBackdropEl.addEventListener("click", function (ev) {
      if (ev.target === appUpdateModalBackdropEl && !isAppUpdateConfirmOpen()) {
        closeAppUpdateModal(false);
      }
    });
  }
  if (appUpdateConfirmCloseBtnEl) {
    appUpdateConfirmCloseBtnEl.addEventListener("click", function () {
      closeAppUpdateConfirmDialog(false);
    });
  }
  if (appUpdateConfirmNoBtnEl) {
    appUpdateConfirmNoBtnEl.addEventListener("click", function () {
      closeAppUpdateConfirmDialog(false);
    });
  }
  if (appUpdateConfirmBackdropEl) {
    appUpdateConfirmBackdropEl.addEventListener("click", function (ev) {
      if (ev.target === appUpdateConfirmBackdropEl) {
        closeAppUpdateConfirmDialog(false);
      }
    });
  }
  if (appUpdateConfirmYesBtnEl) {
    appUpdateConfirmYesBtnEl.addEventListener("click", function () {
      executeAppUpdateInstall();
    });
  }

  document.addEventListener("keydown", function (ev) {
    if (ev.key === "Tab") {
      if (isCloseAskOpen()) {
        trapFocusKeydown(ev, closeAskDialogEl);
        return;
      }
      if (isAppUpdateConfirmOpen()) {
        trapFocusKeydown(ev, appUpdateConfirmDialogEl);
        return;
      }
      if (isAppUpdateModalOpen()) {
        trapFocusKeydown(ev, appUpdateModalEl);
        return;
      }
      if (isUpgradeConfirmOpen()) {
        trapFocusKeydown(ev, upgradeConfirmDialogEl);
        return;
      }
      if (isUpgradeModalOpen()) {
        trapFocusKeydown(ev, upgradeModalEl);
        return;
      }
    }
    if (ev.key === "Escape") {
      state.workdirAsk += 1;
      if (pendingDrag.active) {
        finishPendingDrag(false);
      }
      if (isCloseAskOpen()) {
        ev.preventDefault();
        closeCloseAsk();
      } else if (state.activeDrawerDialog && state.activeDrawerDialog.isOpen()) {
        ev.preventDefault();
        state.activeDrawerDialog.closeIfAllowed();
      } else if (isAppUpdateConfirmOpen()) {
        ev.preventDefault();
        closeAppUpdateConfirmDialog(false);
      } else if (isAppUpdateModalOpen()) {
        ev.preventDefault();
        closeAppUpdateModal(false);
      } else if (devicesCtrl && devicesCtrl.isModalOpen()) {
        ev.preventDefault();
        devicesCtrl.closeModal();
      } else if (devicesCtrl && devicesCtrl.isMenuOpen()) {
        ev.preventDefault();
        devicesCtrl.closeMenu();
      } else if (isUpgradeConfirmOpen()) {
        ev.preventDefault();
        closeUpgradeConfirmDialog(false);
      } else if (isUpgradeModalOpen()) {
        ev.preventDefault();
        closeUpgradeModal(false);
      } else if (groupContextMenuEl && !groupContextMenuEl.classList.contains("is-hidden-el")) {
        closeGroupMenu();
      } else if (state.contextMenuOpen) {
        closeContextMenu();
        clearPendingSelection();
      } else if (settingsCardEl.classList.contains("is-open") && settingsPage !== "home") {
        ev.preventDefault();
        settingsGoBack();
      } else if (state.selectedPendingKeys.size > 0) {
        clearPendingSelection();
      } else if (hasOpenCard()) {
        closeAllCards();
      } else if (hasOpenSheet()) {
        closeAllSheets(false);
      } else if (state.remindExpanded) {
        setRemindExpanded(false);
      }
      return;
    }
    if (state.activeDrawerDialog || isCloseAskOpen() || hotkeyCardEl.classList.contains("is-open") || hasOpenSheet() || isUpgradeModalOpen() || isUpgradeConfirmOpen() || isAppUpdateModalOpen() || isAppUpdateConfirmOpen() || (devicesCtrl && devicesCtrl.isModalOpen())) {
      return;
    }
    var activeTag = document.activeElement && document.activeElement.tagName
      ? document.activeElement.tagName.toUpperCase()
      : "";
    if (ev.key === "Backspace" && settingsCardEl.classList.contains("is-open") && settingsPage !== "home" &&
        activeTag !== "INPUT" && activeTag !== "TEXTAREA" && !ev.isComposing) {
      ev.preventDefault();
      settingsGoBack();
      return;
    }
    if (activeTag === "INPUT" || activeTag === "TEXTAREA" || activeTag === "SELECT") {
      return;
    }
    if (matchesConfiguredHotkey(ev)) {
      ev.preventDefault();
      closeContextMenu();
      var nextOpen = !drawerEl.classList.contains("is-open");
      // The backend toggles: a docked sidebar is tucked away at its edge then (unless it is pinned), as with the global
      // shortcut (macOS has none; this one is the shortcut there).
      window.DotBridgeData.toggleDrawer(window.DotBridgeData.hasBackend() ? null : nextOpen).then(function (res) {
        if (res && res.ok === false) {
          showToast(res.error || T("notices.sidebar_toggle_failed"));
          return;
        }
        if (!window.DotBridgeData.hasBackend()) {
          setDrawerOpen(nextOpen);
        }
      });
    }
  });

  window.addEventListener("resize", function () {
    syncEdgePeek();
    closeGroupMenu();
    closeContextMenu();
  });
  window.addEventListener("storage", function (ev) {
    if (!window.DotBridgeData.hasBackend() && ev && ev.key === "dotbridge_v2_theme" && ev.newValue) {
      try {
        applyTheme(JSON.parse(ev.newValue));
      } catch (_err) {
        // Ignore malformed storage values
      }
    }
    if (!window.DotBridgeData.hasBackend() && ev && ev.key === window.DotBridgeData.DEVICE_TARGET_KEY) {
      refresh();
    }
  });

  window.DotBridgeData.bindWindowDrag(drawerEl.querySelector(".drawer-top"), "drawer");
  window.DotBridgeData.onReady(function () {
    renderWindowButtons();
    window.DotBridgeData.drawerPinned().then(function (res) {
      if (res && res.ok !== false) renderPin(res.pinned);
    });
  });

  window.DotBridgeV2 = {
    refresh: refresh,
    // The tray: its balloon has been clicked ("notices", or "update" for a new version of Dot Bridge), or it has
    // checked for updates ("update"). The update panel when there is one, otherwise what the check found. Not in
    // the place of what may hold the user's work (sidebarBusy): then the result of the check is in the banner and
    // in More settings, and notices that are open on their list only fetch it again.
    show: function (panel) {
      if (panel === "notices") {
        if (state.noticeFlow.open && state.noticeFlow.view === "recent") {
          refreshNoticeRecentList();
        } else if (!sidebarBusy()) {
          openNoticeSheet(false);
        }
      } else if (panel === "update") {
        return fetchAppUpdateStatus(true).then(function (st) {
          if (sidebarBusy()) return;
          if (st && st.ok !== false && typeof st.available === "string" && st.available.trim()) {
            openAppUpdateModal(false);
          } else {
            openSettingsModal(false);
          }
        });
      }
    },
    // The window was closed from outside the page (Alt+F4, the taskbar), and nothing has been chosen yet. Answers
    // whether the card is there; without a backend to tell the choice to, it is not.
    askClose: function () {
      if (!window.DotBridgeData.canClose()) return false;
      openCloseAsk();
      return isCloseAskOpen();
    },
    // The window was closed: an open confirmation is a no. What has been confirmed goes on.
    dismiss: function () {
      window.DotBridgeHandoff.leave();
      closeCloseAsk();
      closeAppUpdateConfirmDialog(false);
      closeUpgradeConfirmDialog(false);
      if (state.leaveTarget) closeAllCards();   // leaving a group; does nothing once that has been confirmed
      if (devicesCtrl && devicesCtrl.isModalOpen()) devicesCtrl.closeModal();
    },
    ready: window.DotBridgeData.startCard(refresh)
  };

  window.DotBridgeData.applyInitialChrome();
  applyTheme(document.documentElement.getAttribute("data-theme") || "light");
  syncEdgePeek();
  window.DotBridgeData.onReady(sendHolds);   // a new page: what the one before it held is gone
})();
