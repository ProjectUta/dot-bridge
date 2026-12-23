/* Dot Bridge v2: the groups found on this device that are not added yet (drawer_data.discovered, swall.discovery): one
 * list in two places, under the sidebar's group list (folded) and at the top of the add panel, and those the user
 * ignored, in the settings. Nothing is joined by itself: "Join" checks the group first and joins it when the check
 * says one click is enough (one_click, told by the backend alone); otherwise the add panel shows the check's result.
 *
 * What is clicked stays where it is: its row says what happens and then what has happened, and "Undo" stands where
 * "Join" was. While the sidebar's list is held (the pointer or the keyboard is in it) its rows are the ones drawn
 * before, in their order; joined and ignored ones go, and new ones come, when that ends. In the add panel the rows
 * stay until the pointer or the keyboard leaves it. What the look on opening finds a moment later goes after them and
 * the list keeps its height, so nothing in the panel moves: neither the row aimed at nor the link field below. With
 * none known on opening there is no line at all; what is found then waits, folded, until the panel is left or opened
 * again (the sidebar has it at once).
 *
 * A row shows the repository, the group's folder name and where it was found: nothing the group itself wrote, as
 * nothing of it has been read. Paths go on the page with textContent only. */
(function () {
  "use strict";

  var T = DotBridgeI18n.T;

  // What was done with a row here, by the group's key: "joining", "joined", "ignored", or "look" (the result of its
  // check is on the panel, below the list).
  var DONE = { joined: true, ignored: true };
  var SAYS = {
    joining: "groupadmin.groups_joining_btn",
    joined: "common.join_status_joined",
    ignored: "shell.found_ignored",
    look: "shell.found_look"
  };
  // A clone found here may be on a branch of its own work: the repository's branch is asked first, and the clone's
  // when there is no such group on that one.
  var NOT_THERE = ["no_bridge", "no_group", "create_bridge"];

  function nameOf(item) {
    return item.github + (item.subgroup ? " · " + item.subgroup : "");
  }

  function make(tag, className) {
    var el = document.createElement(tag);
    el.className = className;
    if (tag === "button") el.type = "button";
    return el;
  }

  // opts:
  //   sidebar, panel: the two boxes, each with #<its id>-toggle, -label and -list; ignored: the settings' one;
  //   sheet: the add panel (is-open while it is shown). Its list is held while the pointer is anywhere in it;
  //   drawRows, keepWidth: as drawer.js has them; byKeyboard(el): the keyboard focus is shown in el;
  //   changed(): something was joined or ignored: asks for a new snapshot;
  //   left(): the sidebar's list is no longer held;
  //   fail(key, res, inPanel): says a failure (key: its sentence when res has none);
  //   look(item, res, inPanel): shows the check's result in the add panel; false: it cannot now, and has said so.
  function create(opts) {
    var found = { items: [], more: false, ignored: [] };
    var acted = {};
    var back = {};                    // ignored ones taken back in the settings while they are open
    var joins = Promise.resolve();    // one after another: the backend does one such thing at a time
    var saves = Promise.resolve();
    var sidebar = place(opts.sidebar, opts.sidebar, false);
    var panel = place(opts.panel, opts.sheet, true);

    function place(box, area, inPanel) {
      var view = {
        box: box, inPanel: inPanel, open: inPanel, shown: null, more: false,
        pointer: false,
        toggle: document.getElementById(box.id + "-toggle"),
        label: document.getElementById(box.id + "-label"),
        list: document.getElementById(box.id + "-list")
      };
      view.toggle.addEventListener("click", function () {
        view.open = !view.open;
        keepHeight(view, false);
        draw(view);
      });
      area.addEventListener("mouseenter", function () { view.pointer = true; });
      area.addEventListener("mouseleave", function () {
        view.pointer = false;
        settle(view);
      });
      ["pointerdown", "wheel"].forEach(function (type) {   // a panel that slid under the pointer: no mouseenter yet
        area.addEventListener(type, function () { view.pointer = true; }, { passive: true });
      });
      box.addEventListener("focusout", function () { setTimeout(function () { settle(view); }, 0); });
      return view;
    }

    function held(view) {
      return Boolean(view.shown) && (view.pointer || opts.byKeyboard(view.box));
    }

    // The rows drawn stay: those of a list that is held, and those of the open panel until it is left (settle).
    function kept(view) {
      return view.inPanel ? Boolean(view.shown) && opts.sheet.classList.contains("is-open") : held(view);
    }

    function settle(view) {
      if (held(view)) return;
      view.shown = null;
      tidy();
      draw(view);
      if (view === sidebar) opts.left();
    }

    // What was done is forgotten once the backend's list says it too and no place shows it any more.
    function tidy() {
      Object.keys(acted).forEach(function (key) {
        var here = function (item) { return item.key === key; };
        var shown = [sidebar, panel].some(function (view) { return kept(view) && view.shown.some(here); });
        if (!shown && (acted[key] === "look" || DONE[acted[key]] && !found.items.some(here))) delete acted[key];
      });
    }

    // Rows put after the last one are reached by scrolling: the list stays as high as it is.
    function keepHeight(view, on) {
      var height = on ? view.list.getBoundingClientRect().height : 0;   // 0: not laid out now, so nothing to keep
      view.list.style.setProperty("--found-height", height ? height + "px" : "");
    }

    function draw(view) {
      var items = found.items.filter(function (item) { return !DONE[acted[item.key]]; });
      if (!kept(view)) {
        view.shown = items;
        view.more = found.more;
        if (view.inPanel) {
          view.open = view.open && items.length > 0;
          keepHeight(view, false);
        }
      } else if (view.inPanel && view.shown.length) {
        var late = items.filter(function (item) {
          return !view.shown.some(function (row) { return row.key === item.key; });
        });
        if (late.length || found.more && !view.more) {
          if (view.open) keepHeight(view, true);
          view.shown = view.shown.concat(late);
          view.more = view.more || found.more;
        }
      }
      var rows = view.shown.map(function (item) {
        return {
          key: "found:" + item.key,
          sig: JSON.stringify([item.folder, item.branch]),
          build: function () { return buildRow(view, item); },
          update: updateRow
        };
      });
      if (view.more) {
        rows.push({
          key: "more",
          sig: "",
          build: function () { return make("div", "found-groups-more"); },
          update: function (el) { say(el, T("shell.found_more")); }
        });
      }
      if (rows.length || view.list.firstChild) opts.drawRows(view.list, rows);
      say(view.label, T("shell.found_title", { n: view.shown.length }));
      view.toggle.setAttribute("aria-expanded", view.open ? "true" : "false");
      view.toggle.classList.toggle("is-open", view.open);
      view.list.classList.toggle("is-hidden-el", !view.open);
      view.box.classList.toggle("is-hidden-el", !view.shown.length);
    }

    function drawAll() {
      draw(sidebar);
      draw(panel);
    }

    // Written only when it changes, so that a screen reader hears each thing once.
    function say(el, text) {
      if (el.textContent !== text) el.textContent = text;
    }

    function buildRow(view, item) {
      var row = make("div", "found-groups-row");
      var main = make("div", "found-groups-main");
      var name = make("div", "found-groups-name");
      name.id = view.box.id + "-name-" + item.key;
      name.textContent = nameOf(item);
      var where = make("div", "found-groups-where");
      if (item.folder) {
        where.appendChild(window.DotBridgeWorkdirField.pathLine(item.folder));
      } else {
        where.appendChild(make("span", "found-groups-source"));
      }
      var status = make("div", "found-groups-status");
      status.setAttribute("role", "status");
      [name, where, status].forEach(function (el) { main.appendChild(el); });
      var act = make("button", "btn-soft found-groups-act");
      var ignore = make("button", "icon-close found-groups-ignore");
      ignore.textContent = "✕";
      act.setAttribute("aria-describedby", name.id);
      ignore.setAttribute("aria-describedby", name.id);
      act.addEventListener("click", function (ev) {
        // The second click of a double one is not for the button that has taken this one's place.
        if (ev.detail > 1 || acted[item.key] === "joining") return;
        if (acted[item.key] === "ignored") save(item, false);
        else join(item, view);
      });
      ignore.addEventListener("click", function () {
        var focused = document.activeElement === ignore;
        save(item, true);
        if (focused) act.focus({ preventScroll: true });
      });
      [main, act, ignore].forEach(function (el) { row.appendChild(el); });
      row.dotBridgeFound = { item: item, view: view, where: where, status: status, act: act, ignore: ignore };
      return row;
    }

    function updateRow(row) {
      var parts = row.dotBridgeFound;
      var done = acted[parts.item.key] || "";
      if (!parts.item.folder) say(parts.where.firstChild, T("shell.found_in_repository"));
      say(parts.status, done ? T(SAYS[done]) : "");
      parts.where.classList.toggle("is-hidden-el", Boolean(done));
      parts.status.classList.toggle("is-hidden-el", !done);
      opts.keepWidth(parts.act, [T("groupadmin.groups_join_btn"), T("shell.batch_undo_btn")]);
      say(parts.act, T(done === "ignored" ? "shell.batch_undo_btn" : "groupadmin.groups_join_btn"));
      parts.act.setAttribute("aria-disabled", done === "joining" ? "true" : "false");
      if (done === "joined" && document.activeElement === parts.act) parts.view.toggle.focus({ preventScroll: true });
      parts.act.disabled = done === "joined";
      parts.ignore.disabled = Boolean(done) && done !== "look";
      parts.ignore.title = T("shell.found_ignore");
      parts.ignore.setAttribute("aria-label", T("shell.found_ignore"));
    }

    function set(key, what) {
      if (what) acted[key] = what;
      else delete acted[key];
      drawAll();
    }

    function check(item) {
      var ask = function (branch) {
        return window.DotBridgeData.addGroupCheck(item.github, branch, null, item.subgroup);
      };
      if (!item.folder) return ask(item.branch);
      return ask(null).then(function (res) {
        if (!item.branch || !res || res.branch === item.branch || NOT_THERE.indexOf(res.code) === -1) return res;
        return ask(item.branch).then(function (there) { return there && there.ok !== false ? there : res; });
      });
    }

    function join(item, view) {
      set(item.key, "joining");
      joins = joins.then(function () { return check(item); }).then(function (res) {
        if (!res || res.one_click !== true) {
          set(item.key, opts.look(item, res, view.inPanel) && view.inPanel ? "look" : null);
          return null;
        }
        return window.DotBridgeData.addGroup(item.github, null, true, res.branch, "将加入", null,  // i18n: wire
          item.subgroup).then(function (done) {
          var joined = Boolean(done) && done.ok !== false;
          set(item.key, joined ? "joined" : null);
          if (joined) opts.changed();
          else opts.fail("groupadmin.join_failed_fallback", done, view.inPanel);
        });
      }).catch(function () {
        set(item.key, null);
        opts.fail("groupadmin.join_failed_fallback", null, view.inPanel);
      });
    }

    // Ignored at once, or taken back at once; said again as it was if it could not be saved.
    function save(item, on) {
      set(item.key, on ? "ignored" : null);
      send(item, on, function () {
        if ((acted[item.key] === "ignored") === on) set(item.key, on ? null : "ignored");
      });
    }

    function send(item, on, undo) {
      saves = saves.then(function () {
        return window.DotBridgeData.discoveryIgnore(item.key, on);
      }).catch(function () { return null; }).then(function (res) {
        if (res && res.ok !== false) {
          opts.changed();
          return;
        }
        undo();
        opts.fail("shell.found_save_failed", null, false);
      });
    }

    // The settings' list: those ignored when they were opened. One taken back says so where it is until they are
    // opened again.
    function drawIgnored() {
      var box = opts.ignored;
      var rows = (box.dotBridgeRows || []).map(function (item) {
        return { key: "ignored:" + item.key, sig: "", build: function () { return buildIgnored(item); },
          update: function (row) {
            var parts = row.dotBridgeFound;
            var undone = Boolean(back[item.key]);
            say(parts.act, T(undone ? "shell.batch_undone" : "shell.batch_undo_btn"));
            opts.keepWidth(parts.act, [T("shell.batch_undone"), T("shell.batch_undo_btn")]);
            parts.act.disabled = undone;
          } };
      });
      opts.drawRows(document.getElementById(box.id + "-list"), rows);
      box.classList.toggle("is-hidden-el", !rows.length);
    }

    function buildIgnored(item) {
      var row = make("div", "found-groups-row");
      var name = make("div", "found-groups-main found-groups-name");
      name.id = opts.ignored.id + "-name-" + item.key;
      name.textContent = nameOf(item);
      var act = make("button", "btn-soft found-groups-act");
      act.setAttribute("aria-describedby", name.id);
      act.addEventListener("click", function () {
        back[item.key] = true;
        if (acted[item.key] === "ignored") delete acted[item.key];
        drawIgnored();
        send(item, false, function () {
          delete back[item.key];
          drawIgnored();
        });
      });
      row.appendChild(name);
      row.appendChild(act);
      row.dotBridgeFound = { act: act };
      return row;
    }

    // The backend's list as a snapshot or client_discovered brings it.
    function take(list) {
      var rows = function (name) {
        return (list && Array.isArray(list[name]) ? list[name] : []).filter(function (item) {
          return item && typeof item.key === "string" && typeof item.github === "string";
        });
      };
      found = { items: rows("items"), more: Boolean(list && list.more === true), ignored: rows("ignored") };
      tidy();
      drawAll();
    }

    DotBridgeI18n.onChange(function () {
      drawAll();
      drawIgnored();
    });

    return {
      take: take,
      held: function () { return held(sidebar); },
      // The add panel opens (folded: to show the result of a check): with what is known, then, after it, what a new
      // look at the folders of this device finds.
      openPanel: function (folded) {
        panel.shown = null;
        panel.open = !folded;
        tidy();
        draw(panel);
        if (folded) return;
        window.DotBridgeData.discovered(true).then(function (res) {
          if (res && res.ok !== false) take(res);
        });
      },
      openIgnored: function () {
        back = {};
        opts.ignored.dotBridgeRows = found.ignored.slice();
        drawIgnored();
      }
    };
  }

  window.DotBridgeDiscovered = { create: create, nameOf: nameOf };
})();
