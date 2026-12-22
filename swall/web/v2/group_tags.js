/* Dot Bridge v2: the small tags at the end of a group's name line. One builder for the group's row on the sidebar
 * (drawer.js) and the chat card's title (chat.js), so both show the same tags: "Public" for a group whose
 * repository is public (exposure), "Muted" for one the user has muted (muted: in effect here). A tag added later is
 * added here once. Only what is so is tagged. */
(function () {
  "use strict";

  var T = DotBridgeI18n.T;

  // The tags of g (a group as the sidebar or the chat card has it; null for none), in their order.
  function tagsOf(g) {
    var tags = [];
    if (g && g.exposure === "public") {
      tags.push({ cls: "is-public", text: "common.exposure_public_tag", tip: "common.exposure_public_tip" });
    }
    // is-silenced, not is-muted: "muted" already names a look (--ink-muted, .status-pill--muted, .is-muted).
    if (g && g.muted === true) {
      tags.push({ cls: "is-silenced", text: "common.muted_tag", tip: "common.muted_tag_tip" });
    }
    return tags;
  }

  // Puts the tags of g into slot, in place of what it held; returns how many. Each keeps its catalog keys on it
  // (data-i18n, data-i18n-attr): a language switch redraws it in place, also where the list is not drawn again.
  function fill(slot, g) {
    while (slot.firstChild) slot.removeChild(slot.firstChild);
    tagsOf(g).forEach(function (tag) {
      var el = document.createElement("span");
      el.className = "group-name-tag " + tag.cls;
      el.setAttribute("data-i18n", tag.text);
      el.textContent = T(tag.text);
      el.setAttribute("data-i18n-attr", "title:" + tag.tip);
      el.setAttribute("title", T(tag.tip));
      slot.appendChild(el);
    });
    return slot.childNodes.length;
  }

  // A new slot (span.group-name-tags) with the tags of g, or null when g has none: no empty element on a row.
  function build(g) {
    var slot = document.createElement("span");
    slot.className = "group-name-tags";
    return fill(slot, g) ? slot : null;
  }

  window.DotBridgeGroupTags = { build: build, fill: fill };
})();
