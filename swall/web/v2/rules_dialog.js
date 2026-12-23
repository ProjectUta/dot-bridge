/* Dot Bridge v2: what the dialog says before the global AI instructions are turned on by hand, in the sidebar's settings
 * and in the setup wizard: which files get a section, which are left out and why, and the section itself (the
 * preferences' global_instructions_preview). Paths and the section go on the page with textContent only. */
(function () {
  "use strict";

  function texts(value) {
    return (Array.isArray(value) ? value : []).filter(function (item) { return typeof item === "string" && item; });
  }

  // Null when there is nothing to show and so nothing to agree to: the backend's answer has no preview.
  function lines(shown) {
    if (!shown || typeof shown.confirm !== "string") return null;
    var T = DotBridgeI18n.T;
    var files = texts(shown.files);
    var inGit = texts(shown.in_git);
    var linked = texts(shown.linked);
    var missing = texts(shown.missing);
    var section = typeof shown.body === "string" ? shown.body : "";
    return [
      files.length ? T("rules.global_intro") + "\n" + files.join("\n") : "",
      inGit.length ? T("rules.global_in_git") + "\n" + inGit.join("\n") : "",
      linked.length ? T("rules.global_linked") + "\n" + linked.join("\n") : "",
      missing.length ? T("rules.global_missing", { tools: missing.join(", ") }) : "",
      T("rules.global_local"),
      section || T("rules.global_none")
    ].filter(Boolean);
  }

  window.DotBridgeRulesDialog = {
    lines: lines,
    fill: function (bodyEl, shown) {
      lines(shown).forEach(function (line) {
        var p = document.createElement("p");
        p.className = "device-dialog-hint";
        p.textContent = line;
        bodyEl.appendChild(p);
      });
    }
  };
})();
