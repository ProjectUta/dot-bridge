/* Dot Bridge v2: the one field for a folder on this device, in the four places that ask for a working folder: the
 * setup wizard's default one, joining a group, creating a bridge, and a group's "Working folder…" card. Each has the
 * text field and "Choose folder…" (the system's picker, opened at the folder in the field, else where the place
 * says). The three of a group list the clones found on this device under it: "Use this" only puts the path into the
 * field, nothing is linked for the user. What a folder must be is checked by the backend, in one place for all four
 * (groupadmin.check_workdir, for the wizard check_default_workdir): why one is refused is said where the place says
 * its failures, and by its code the field is marked until it changes; the mark and the reason come and go together.
 * Paths and the backend's sentences go on the page with textContent only. */
(function () {
  "use strict";

  var T = DotBridgeI18n.T;

  // The codes that say it is the folder that was refused (groupadmin.WORKDIR_REFUSED; a test holds the two
  // together). Any other failure is not about the field, so it is said and the field is not marked.
  var REFUSED = ["workdir_invalid", "workdir_overlap", "workdir_mismatch", "workdir_too_broad",
    "workdir_repo_conflict", "workdir_me_conflict"];

  // Where a folder found on this device was found: the tip of its row.
  var FOUND_FROM = {
    "default": "groupadmin.workdir_found_from_default",
    "claude": "groupadmin.workdir_found_from_claude",
    "sibling": "groupadmin.workdir_found_from_sibling"
  };

  // A folder's path on one line: its name stays whole and what is in front of it is cut short; the whole path is its
  // tip.
  function pathLine(path) {
    var pathEl = document.createElement("span");
    pathEl.className = "workdir-found-path";
    pathEl.title = path;
    var cut = Math.max(path.lastIndexOf("\\"), path.lastIndexOf("/")) + 1;
    [["workdir-found-head", path.slice(0, cut)], ["workdir-found-name", path.slice(cut)]].forEach(function (part) {
      var el = document.createElement("span");
      el.className = part[0];
      el.textContent = part[1];
      pathEl.appendChild(el);
    });
    return pathEl;
  }

  // The rows of the folders found (client_add_group_check's workdir_candidates, client_workdir_candidates) in boxEl,
  // whose list is #<its id>-list: a path and "Use this"; nothing found, nothing shown. They are drawn once, when their
  // field appears, and stay as they are, so pressing "Use this" moves nothing. Returns the paths shown.
  function renderFound(boxEl, found, use) {
    var listEl = document.getElementById(boxEl.id + "-list");
    while (listEl.firstChild) listEl.removeChild(listEl.firstChild);
    var rows = (Array.isArray(found) ? found : []).filter(function (row) {
      return row && typeof row.path === "string" && row.path;
    });
    rows.forEach(function (row, i) {
      var rowEl = document.createElement("div");
      rowEl.className = "workdir-found-row";
      if (Object.prototype.hasOwnProperty.call(FOUND_FROM, row.source)) {
        rowEl.setAttribute("data-i18n-attr", "title:" + FOUND_FROM[row.source]);
        rowEl.setAttribute("title", T(FOUND_FROM[row.source]));
      }
      var pathEl = pathLine(row.path);
      pathEl.id = boxEl.id + "-path-" + i;
      var useEl = document.createElement("button");
      useEl.type = "button";
      useEl.className = "btn-soft workdir-found-use";
      useEl.setAttribute("aria-describedby", pathEl.id);
      useEl.setAttribute("data-path", row.path);
      useEl.setAttribute("data-i18n", "groupadmin.workdir_use_btn");
      useEl.textContent = T("groupadmin.workdir_use_btn");
      useEl.addEventListener("click", function () { use(row.path); });
      rowEl.appendChild(pathEl);
      rowEl.appendChild(useEl);
      listEl.appendChild(rowEl);
    });
    boxEl.classList.toggle("is-hidden-el", !rows.length);
    return rows.map(function (row) { return row.path; });
  }

  // A place's field. opts:
  //   input, choose ("Choose folder…"); found: the box of the folders found (the three places of a group);
  //   owner(): what the place is about now (the card's group, the sheet's check). A picker that answers after it has
  //     changed (another card, a new check, a closed sheet) goes nowhere, and the field does not wait for it;
  //   draw(): draws the place's state; it calls sync();
  //   pick(start): opens the picker, a promise of {path} ({path: null}: cancelled; {ok: false}: it did not open);
  //   start(): where it opens when the field is empty (none: as the backend says);
  //   typed(): the user changed the field, which takes away what was said of the folder that was in it;
  //   picked(path): a folder was put into the field, with the picker or "Use this"; cancelled(): none was picked;
  //   failed(res): the picker did not open (left out: said like any failure);
  //   say(res, fallbackKey, where): says a failure where the place says them, or at where.
  function attach(opts) {
    var input = opts.input;
    var choose = opts.choose;
    var asked = null;   // the picker that is open, with the owner it was opened for
    var held = false;   // "Choose folder…" had the keyboard focus when it went grey, and gets it back
    var refused = null; // the answer that refused the folder in the field: the field is marked for it

    function picking() {
      return Boolean(asked) && asked.owner === opts.owner();
    }

    function mark(res) {
      refused = res;
      if (refused) input.setAttribute("aria-invalid", "true");
      else input.removeAttribute("aria-invalid");
    }

    function set(path) {
      input.value = path;
      mark(null);
    }

    // Greys what cannot be pressed now: while the place is busy or the picker is open; "Use this" also for the
    // folder linked now (current), which is there already. Returns whether the field waits.
    function sync(busy, current) {
      var waiting = Boolean(busy) || picking();
      if (waiting && !choose.disabled && document.activeElement === choose) held = true;
      choose.disabled = waiting;
      if (!waiting && held) {
        held = false;
        if (!document.activeElement || document.activeElement === document.body) choose.focus({ preventScroll: true });
      }
      if (opts.found) {
        opts.found.querySelectorAll(".workdir-found-use").forEach(function (button) {
          button.disabled = waiting || (Boolean(current) && button.getAttribute("data-path") === current);
        });
      }
      return waiting;
    }

    function put(path) {
      set(path);
      opts.picked(path);
    }

    function pick() {
      if (choose.disabled) return;
      var start = input.value.trim() || (opts.start && opts.start()) || null;
      var mine = asked = { owner: opts.owner() };
      var answer = new Promise(function (resolve) { resolve(opts.pick(start)); });
      opts.draw();
      answer.catch(function (err) {
        return { ok: false, error: (err && err.message) || "" };
      }).then(function (res) {
        if (asked !== mine) return;
        var here = picking();
        asked = null;
        if (!here) return;
        opts.draw();
        if (!res || typeof res !== "object" || res.ok === false) {
          if (opts.failed) {
            opts.failed(res);
          } else {
            mark(null);   // said in the place of why the folder was refused
            opts.say(res, "groupadmin.workdir_choose_failed");
          }
        } else if (typeof res.path === "string" && res.path) {
          put(res.path);
        } else if (opts.cancelled) {
          opts.cancelled();
        }
      });
    }

    input.addEventListener("input", function () {
      mark(null);
      opts.typed();
    });
    // Beside its button the field is narrow: a path that does not fit has the whole of it as its tip.
    input.addEventListener("pointerenter", function () {
      if (input.scrollWidth > input.clientWidth) input.title = input.value;
      else input.removeAttribute("title");
    });
    choose.addEventListener("click", pick);

    return {
      set: set,
      sync: sync,
      picking: picking,
      clear: function () { mark(null); },
      showFound: function (found) { return renderFound(opts.found, found, put); },
      // What was asked with the folder in the field failed: said, and the field marked if it is the folder.
      fail: function (res, fallbackKey, where) {
        mark(res && REFUSED.indexOf(res.code) !== -1 ? res : null);
        opts.say(res, fallbackKey, where);
      },
      // The field is shown again and may still be marked, by what was said elsewhere (fail's where): say it here.
      again: function () {
        if (refused) opts.say(refused);
      }
    };
  }

  window.DotBridgeWorkdirField = { attach: attach, pathLine: pathLine };
})();
