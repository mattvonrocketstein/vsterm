// vsterm icon-grid scaffolds — renderer drop-in.
//
// Builds the floating widget cards AND the Toolbox from the SHARED MODEL (window.VSTERM_TOOLBOX, from
// User/vsterm-toolbox.js, injected before this script). The extension host builds the Geometry>Window
// tree menu from the SAME model — so the window tool and that menu are one representation, never drift.
//
//   window_standalone_Grid — the "Window" widget: a 3x3 place grid (from the model). Floating card.
//   standalone_template    — a free-floating 4x4 PLACEHOLDER card (no real actions; local demo).
//   actions_Grid           — a 4x4 PLACEHOLDER grid at the bottom of the Automation pane.
//   Toolbox                — TOP of the Automation pane: each stowed widget renders as a folder/item
//                            submenu (window -> its place actions); click an item to run it, or pop the
//                            widget out to its floating card.
//
// ── WIRING (renderer -> command) ───────────────────────────────────────────────────────────────
// The renderer can't call VS Code commands directly (command:/vscode:// don't route back in-process).
// The keybinding service DOES react to synthetic keydown, so vsterm.ops.place is bound to
// ctrl+alt+shift+<key> in User/keybindings.json and clicking a place cell/item dispatches that chord —
// the key letter comes from the model (region.key). See runPlace().
//
// DOM is built with createElementNS (NOT innerHTML) because the workbench enforces Trusted Types.
// Styled from User/vsterm.css. Edit then relaunch (or `vsterm signal <spec> reload-css`).
(function () {
  if (window.__vstermGrids) return; // idempotent across re-patch / window reload
  window.__vstermGrids = true;

  var SVG_NS = "http://www.w3.org/2000/svg";
  var MODEL = (window.VSTERM_TOOLBOX && window.VSTERM_TOOLBOX.actionMaps) ? window.VSTERM_TOOLBOX : { actionMaps: [] };
  function mapById(id) {
    for (var i = 0; i < MODEL.actionMaps.length; i++) if (MODEL.actionMaps[i].id === id) return MODEL.actionMaps[i];
    return null;
  }
  function actionById(map, id) {
    if (!map) return null;
    for (var i = 0; i < map.actions.length; i++) if (map.actions[i].id === id) return map.actions[i];
    return null;
  }

  // 16 Tabler glyphs for the 4x4 PLACEHOLDER grids (name + array of path `d` strings).
  var ICONS = [
    { name: "star",     d: ["M12 17.75l-6.172 3.245l1.179 -6.873l-5 -4.867l6.9 -1l3.086 -6.253l3.086 6.253l6.9 1l-5 4.867l1.179 6.873l-6.158 -3.245"] },
    { name: "heart",    d: ["M19.5 12.572l-7.5 7.428l-7.5 -7.428a5 5 0 1 1 7.5 -6.566a5 5 0 1 1 7.5 6.572"] },
    { name: "bolt",     d: ["M13 3l0 7l6 0l-8 11l0 -7l-6 0l8 -11"] },
    { name: "bell",     d: ["M10 5a2 2 0 1 1 4 0a7 7 0 0 1 4 6v3a4 4 0 0 0 2 3h-16a4 4 0 0 0 2 -3v-3a7 7 0 0 1 4 -6", "M9 17v1a3 3 0 0 0 6 0v-1"] },
    { name: "bookmark", d: ["M18 7v14l-6 -4l-6 4v-14a4 4 0 0 1 4 -4h4a4 4 0 0 1 4 4"] },
    { name: "flag",     d: ["M5 5a5 5 0 0 1 7 0a5 5 0 0 0 7 0v9a5 5 0 0 1 -7 0a5 5 0 0 0 -7 0v-9", "M5 21v-7"] },
    { name: "home",     d: ["M5 12l-2 0l9 -9l9 9l-2 0", "M5 12v7a2 2 0 0 0 2 2h10a2 2 0 0 0 2 -2v-7", "M9 21v-6a2 2 0 0 1 2 -2h2a2 2 0 0 1 2 2v6"] },
    { name: "settings", d: ["M10.325 4.317c.426 -1.756 2.924 -1.756 3.35 0a1.724 1.724 0 0 0 2.573 1.066c1.543 -.94 3.31 .826 2.37 2.37a1.724 1.724 0 0 0 1.065 2.572c1.756 .426 1.756 2.924 0 3.35a1.724 1.724 0 0 0 -1.066 2.573c.94 1.543 -.826 3.31 -2.37 2.37a1.724 1.724 0 0 0 -2.572 1.065c-.426 1.756 -2.924 1.756 -3.35 0a1.724 1.724 0 0 0 -2.573 -1.066c-1.543 .94 -3.31 -.826 -2.37 -2.37a1.724 1.724 0 0 0 -1.065 -2.572c-1.756 -.426 -1.756 -2.924 0 -3.35a1.724 1.724 0 0 0 1.066 -2.573c-.94 -1.543 .826 -3.31 2.37 -2.37c1 .608 2.296 .07 2.572 -1.065", "M9 12a3 3 0 1 0 6 0a3 3 0 0 0 -6 0"] },
    { name: "search",   d: ["M3 10a7 7 0 1 0 14 0a7 7 0 1 0 -14 0", "M21 21l-6 -6"] },
    { name: "camera",   d: ["M5 7h1a2 2 0 0 0 2 -2a1 1 0 0 1 1 -1h6a1 1 0 0 1 1 1a2 2 0 0 0 2 2h1a2 2 0 0 1 2 2v9a2 2 0 0 1 -2 2h-14a2 2 0 0 1 -2 -2v-9a2 2 0 0 1 2 -2", "M9 13a3 3 0 1 0 6 0a3 3 0 0 0 -6 0"] },
    { name: "cloud",    d: ["M6.657 18c-2.572 0 -4.657 -2.007 -4.657 -4.483c0 -2.475 2.085 -4.482 4.657 -4.482c.393 -1.762 1.794 -3.2 3.675 -3.773c1.88 -.572 3.956 -.193 5.444 1c1.488 1.19 2.162 3.007 1.77 4.769h.99c1.913 0 3.464 1.56 3.464 3.486c0 1.927 -1.551 3.487 -3.465 3.487h-11.878"] },
    { name: "folder",   d: ["M5 4h4l3 3h7a2 2 0 0 1 2 2v8a2 2 0 0 1 -2 2h-14a2 2 0 0 1 -2 -2v-11a2 2 0 0 1 2 -2"] },
    { name: "rocket",   d: ["M4 13a8 8 0 0 1 7 7a6 6 0 0 0 3 -5a9 9 0 0 0 6 -8a3 3 0 0 0 -3 -3a9 9 0 0 0 -8 6a6 6 0 0 0 -5 3", "M7 14a6 6 0 0 0 -3 6a6 6 0 0 0 6 -3", "M14 9a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"] },
    { name: "world",    d: ["M3 12a9 9 0 1 0 18 0a9 9 0 0 0 -18 0", "M3.6 9h16.8", "M3.6 15h16.8", "M11.5 3a17 17 0 0 0 0 18", "M12.5 3a17 17 0 0 1 0 18"] },
    { name: "map",      d: ["M12 18.5l-3 -1.5l-6 3v-13l6 -3l6 3l6 -3v7.5", "M9 4v13", "M15 7v5.5", "M21.121 20.121a3 3 0 1 0 -4.242 0c.418 .419 1.125 1.045 2.121 1.879c1.051 -.89 1.759 -1.516 2.121 -1.879", "M19 18v.01"] },
    { name: "wand",     d: ["M6 21l15 -15l-3 -3l-15 15l3 3", "M15 6l3 3", "M9 3a2 2 0 0 0 2 2a2 2 0 0 0 -2 2a2 2 0 0 0 -2 -2a2 2 0 0 0 2 -2", "M19 13a2 2 0 0 0 2 2a2 2 0 0 0 -2 2a2 2 0 0 0 -2 -2a2 2 0 0 0 2 -2"] },
  ];
  function placeholderCells() {
    return ICONS.map(function (ic, i) { return { name: ic.name, d: ic.d, badge: i + 1 }; });
  }

  // --- ActionMaps, from the shared model --------------------------------------------------------
  var WIN = mapById("window");
  var OPS = mapById("operations");

  // Wiring bridge: dispatch the synthetic ctrl+alt+shift+<action.key> chord to RUN an action (its
  // keybinding in User/keybindings.json invokes the real command). Same mechanism for every ActionMap.
  function runAction(action) {
    if (!action || !action.key) return;
    var L = String(action.key).toUpperCase(), kc = L.charCodeAt(0);
    var target = document.querySelector(".monaco-workbench") || document.body;
    target.dispatchEvent(new KeyboardEvent("keydown", {
      bubbles: true, cancelable: true, view: window,
      key: L, code: "Key" + L, keyCode: kc, which: kc,
      ctrlKey: true, altKey: true, shiftKey: true,
    }));
    // A place op relocates+resizes THIS window (via the CLI, ~0.4s later). Flash the whole border
    // once it lands so the eye finds the moved window.
    if (action.command === "vsterm.ops.place") armWindowPulse();
  }

  // --- window-move attention pulse ----------------------------------------------------------------
  // After a place op, flash a full-viewport border/glow. We ARM on the click and FIRE on the window
  // `resize` the OS move produces — so the pulse lands right when the window actually settles, not
  // guessed by a timer. A same-size re-place resizes to nothing, so a timeout fallback still pulses.
  function pulseWindowBorder() {
    var prev = document.querySelector(".vsterm-window-pulse");
    if (prev) prev.remove();
    var o = document.createElement("div");
    o.className = "vsterm-window-pulse";
    o.addEventListener("animationend", function () { if (o.parentNode) o.remove(); });
    document.body.appendChild(o);
    setTimeout(function () { if (o.parentNode) o.remove(); }, 2500);   // safety net
  }
  function armWindowPulse() {
    var fired = false;
    function go() {
      if (fired) return;
      fired = true;
      window.removeEventListener("resize", go);
      pulseWindowBorder();
    }
    window.addEventListener("resize", go);
    setTimeout(go, 900);   // fallback: the window was already this size (no resize) — pulse anyway
  }

  // Grid CELLS for an ActionMap. If it has a SPATIAL grid.cells (region ids / [a,b] toggle, e.g. Window),
  // lay those out; otherwise FLOW its actions into grid.cols columns (e.g. Operations). Each wired cell
  // carries its model `action` (and optional `toggle` = [action,action]).
  function mapCells(map) {
    if (!map) return [];
    if (map.grid && map.grid.cells) {
      return map.grid.cells.map(function (cell) {
        if (Object.prototype.toString.call(cell) === "[object Array]") {
          var first = actionById(map, cell[0]);
          return { name: first.tabler, d: first.paths, action: first, toggle: cell.map(function (id) { return actionById(map, id); }) };
        }
        var a = actionById(map, cell);
        return { name: a.tabler, d: a.paths, action: a };
      });
    }
    return map.actions.map(function (a) { return { name: a.tabler, d: a.paths, action: a }; });
  }

  var GRIDS = {
    // window_Grid is a PANE SECTION (fixed, non-floating) rendering the SAME "window" ActionMap that
    // feeds the floating window_standalone_Grid card and the Toolbox "Window" folder — one model, three
    // surfaces. window_standalone_Grid is the pop-out/stow card version of that same map.
    window_Grid:            { cols: (WIN && WIN.grid ? WIN.grid.cols : 3), cells: mapCells(WIN), title: (WIN ? WIN.title : "Window"), map: "window" },
    window_standalone_Grid: { cols: (WIN && WIN.grid ? WIN.grid.cols : 3), cells: mapCells(WIN), draggable: true, title: (WIN ? WIN.title : "Window"), map: "window" },
    actions_Grid:           { cols: (OPS && OPS.grid ? OPS.grid.cols : 4), map: "operations", mutable: true },
    standalone_template:    { cols: 4, cells: placeholderCells(), draggable: true },
  };

  // --- ACTIONS_GRID is a MUTABLE action "group": drag a cell OUT to remove it, drag a Toolbox
  // folder-item IN to add it. `gridActions` is the live list of action ids (starts as the Operations
  // map). HTML5 drag-and-drop wires it — the renderer owns all these DOM nodes so DnD stays in-process.
  function allActionById(id) {
    for (var i = 0; i < MODEL.actionMaps.length; i++) { var a = actionById(MODEL.actionMaps[i], id); if (a) return a; }
    return null;
  }
  var gridActions = OPS ? OPS.actions.map(function (a) { return a.id; }) : [];
  function actionsGridCells() {
    var cells = [];
    gridActions.forEach(function (id) { var a = allActionById(id); if (a) cells.push({ name: a.tabler, d: a.paths, action: a }); });
    return cells;
  }
  function addToGrid(id) { if (allActionById(id) && gridActions.indexOf(id) < 0) { gridActions.push(id); rebuildActionsGrid(); } }
  function removeFromGrid(id) { var i = gridActions.indexOf(id); if (i >= 0) { gridActions.splice(i, 1); rebuildActionsGrid(); } }
  function rebuildActionsGrid() {
    var old = document.querySelector('.vsterm-grid[data-grid="actions_Grid"]');
    if (old && old.parentElement) old.parentElement.replaceChild(buildGrid("actions_Grid"), old);
  }

  var dragState = null;       // { from: "grid" | "toolbox", id }
  var droppedInGrid = false;  // set by the grid's drop handler; read by a dragged grid cell's dragend
  function startCellDrag(e, id) {
    dragState = { from: "grid", id: id }; droppedInGrid = false;
    e.dataTransfer.effectAllowed = "move";
    try { e.dataTransfer.setData("text/plain", id); } catch (_) {}
  }
  function endCellDrag() {   // a grid cell dropped OUTSIDE the grid -> remove it from the group
    if (dragState && dragState.from === "grid" && !droppedInGrid) removeFromGrid(dragState.id);
    dragState = null;
  }
  function startItemDrag(e, id) {   // Toolbox folder-item drag source (drop INTO the grid to add)
    dragState = { from: "toolbox", id: id };
    e.dataTransfer.effectAllowed = "copy";
    try { e.dataTransfer.setData("text/plain", id); } catch (_) {}
  }
  function attachGridDropZone(container) {
    container.addEventListener("dragover", function (e) {
      if (!dragState) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = dragState.from === "toolbox" ? "copy" : "move";
      container.classList.add("vsterm-grid-dropping");
    });
    container.addEventListener("dragleave", function (e) { if (e.target === container) container.classList.remove("vsterm-grid-dropping"); });
    container.addEventListener("drop", function (e) {
      e.preventDefault();
      container.classList.remove("vsterm-grid-dropping");
      droppedInGrid = true;
      if (dragState && dragState.from === "toolbox") addToGrid(dragState.id);
    });
  }

  function makeSvg(dPaths, cls) {
    var svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "2");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    svg.setAttribute("class", cls || "vsterm-grid-glyph");
    for (var p = 0; p < dPaths.length; p++) {
      var path = document.createElementNS(SVG_NS, "path");
      path.setAttribute("d", dPaths[p]);
      svg.appendChild(path);
    }
    return svg;
  }

  // Build one floating/pane grid element for a registered label. Returns a detached <div>.
  function buildGrid(label) {
    var spec = GRIDS[label];
    var grid = document.createElement("div");
    grid.className = "vsterm-grid";
    grid.setAttribute("data-grid", label);

    var title = document.createElement("div");
    title.className = "vsterm-grid-title";
    title.textContent = spec.title || label;
    if (spec.draggable) {
      title.classList.add("vsterm-grid-title-clickable");
      title.setAttribute("title", "Click to dismiss (stow in the Toolbox)");
      title.addEventListener("click", function () { stowInToolbox(label); });
    }
    grid.appendChild(title);

    var cells = document.createElement("div");
    cells.className = "vsterm-grid-cells";
    cells.style.gridTemplateColumns = "repeat(" + spec.cols + ", 1fr)";
    grid.appendChild(cells);

    var cellList = spec.mutable ? actionsGridCells() : spec.cells;
    cellList.forEach(function (cell) {
      if (!cell) {
        var blank = document.createElement("div");
        blank.className = "vsterm-grid-cell vsterm-grid-cell-empty";
        cells.appendChild(blank);
        return;
      }
      var wired = !!(cell.action || cell.toggle);
      var el = document.createElement(wired ? "button" : "div");
      el.className = "vsterm-grid-cell";
      el.setAttribute("data-icon", cell.name);
      if (wired) {
        el.type = "button";
        if (cell.action) {
          el.setAttribute("data-action", cell.action.id);
          if (cell.action.red) el.classList.add("vsterm-grid-cell-red");   // red icon (currentColor)
          if (spec.mutable) {   // draggable: drag out of the grid to remove
            el.draggable = true;
            el.addEventListener("dragstart", function (e) { startCellDrag(e, cell.action.id); });
            el.addEventListener("dragend", endCellDrag);
          }
        }
        if (cell.toggle) {
          el.setAttribute("title", cell.toggle.map(function (a) { return a.label; }).join(" ⇄ ") + " (toggle)");
          var ti = 0;
          el.addEventListener("click", function () { runAction(cell.toggle[ti++ % cell.toggle.length]); });
        } else {
          el.setAttribute("title", cell.action.label);
          el.addEventListener("click", function () { runAction(cell.action); });
        }
      } else {
        el.setAttribute("data-index", String(cell.badge));
        el.setAttribute("title", cell.badge + " · " + cell.name);
      }
      el.appendChild(makeSvg(cell.d));
      if (!wired) {
        var badge = document.createElement("span");
        badge.className = "vsterm-grid-index";
        badge.textContent = String(cell.badge);
        el.appendChild(badge);
      }
      cells.appendChild(el);
    });

    if (spec.mutable) attachGridDropZone(cells);   // accept Toolbox folder-items dropped in
    if (spec.draggable) makeDraggable(grid);
    return grid;
  }

  // Add a drag handle to each corner; grabbing ANY moves the whole card (a MOVE, not a resize).
  function makeDraggable(grid) {
    ["nw", "ne", "sw", "se"].forEach(function (corner) {
      var h = document.createElement("div");
      h.className = "vsterm-grid-handle vsterm-grid-handle-" + corner;
      h.setAttribute("data-corner", corner);
      h.setAttribute("title", "Drag to move");
      h.addEventListener("pointerdown", function (e) { startDrag(e, grid, h); });
      grid.appendChild(h);
    });
  }

  function startDrag(e, grid, handle) {
    e.preventDefault();
    e.stopPropagation();
    var rect = grid.getBoundingClientRect();
    grid.style.left = rect.left + "px";
    grid.style.top = rect.top + "px";
    grid.style.right = "auto";
    grid.style.bottom = "auto";
    grid.style.transform = "none";
    grid.classList.add("vsterm-grid-dragging");
    var offX = e.clientX - rect.left;
    var offY = e.clientY - rect.top;
    try { handle.setPointerCapture(e.pointerId); } catch (_) {}

    function onMove(ev) {
      var x = Math.max(0, Math.min(window.innerWidth - grid.offsetWidth, ev.clientX - offX));
      var y = Math.max(0, Math.min(window.innerHeight - grid.offsetHeight, ev.clientY - offY));
      grid.style.left = x + "px";
      grid.style.top = y + "px";
    }
    function onUp(ev) {
      grid.classList.remove("vsterm-grid-dragging");
      try { handle.releasePointerCapture(ev.pointerId); } catch (_) {}
      handle.removeEventListener("pointermove", onMove);
      handle.removeEventListener("pointerup", onUp);
      handle.removeEventListener("pointercancel", onUp);
    }
    handle.addEventListener("pointermove", onMove);
    handle.addEventListener("pointerup", onUp);
    handle.addEventListener("pointercancel", onUp);
  }

  function getOrBuild(label) {
    var el = document.querySelector('.vsterm-grid[data-grid="' + label + '"]');
    if (el && el.isConnected) return el;
    if (el) el.remove();
    return buildGrid(label);
  }

  // Mount a floating grid on the workbench. A STOWED widget is not mounted (it lives in the Toolbox).
  function ensureFloating(label, parentSelector) {
    if (toolbox.indexOf(label) >= 0) return;
    var parent = document.querySelector(parentSelector);
    if (!parent) return;
    var existing = document.querySelector('.vsterm-grid[data-grid="' + label + '"]');
    if (existing && existing.isConnected && parent.contains(existing)) return;
    if (existing) existing.remove();
    parent.appendChild(buildGrid(label));
  }

  // --- Toolbox — folder/item submenus ------------------------------------------------------------
  // TOP of the Automation pane, styled to match the native tree. Each STOWED widget renders as a
  // sub-folder whose items are its actions (from the model) — click an item to run it — plus a "pop
  // out" button to float the widget's card. Placeholder widgets (no model actions) are a plain item
  // that pops out. Popping a widget out removes it from the Toolbox; the card's title stows it back.
  var FLOATING = ["window_standalone_Grid", "standalone_template"];
  var TOOLBOX_ICON = ["M21.498 12.911l.206 -.208a.984 .984 0 0 0 0 -1.407l-8.845 -8.948a1.233 1.233 0 0 0 -1.718 0l-8.845 8.949a.984 .984 0 0 0 0 1.407l8.845 8.949a1.234 1.234 0 0 0 1.718 -.001l.08 -.081", "M2 12c.004 .086 .103 .178 .296 .246l8.845 2.632c.459 .163 1.259 .163 1.718 0l2.634 -.784m5.41 -1.61l.801 -.238c.195 -.07 .294 -.156 .296 -.243", "M12 2.12v19.76", "M16 19h6", "M19 16v6"]; // Tabler "octahedron-plus"
  var OCTAHEDRON = ["M12.859 21.652l8.845 -8.949a.984 .984 0 0 0 0 -1.407l-8.845 -8.948a1.233 1.233 0 0 0 -1.718 0l-8.845 8.949a.984 .984 0 0 0 0 1.407l8.845 8.949a1.234 1.234 0 0 0 1.718 -.001", "M2 12c.004 .086 .103 .178 .296 .246l8.845 2.632c.459 .163 1.259 .163 1.718 0l8.845 -2.632c.195 -.07 .294 -.156 .296 -.243", "M12 2.12v19.76"]; // Tabler "octahedron"
  var toolbox = FLOATING.slice();   // stowed widget keys (everything stowed by default)
  var toolboxSig = null;

  function displayTitle(label) { var s = GRIDS[label]; return (s && s.title) || label; }

  function stowInToolbox(label) {
    if (toolbox.indexOf(label) < 0) toolbox.push(label);
    var el = document.querySelector('.vsterm-grid[data-grid="' + label + '"]');
    if (el) el.remove();
    ensureToolbox();
  }

  function popOut(label) {
    var i = toolbox.indexOf(label);
    if (i >= 0) toolbox.splice(i, 1);
    ensureToolbox();
    tick();
  }

  // A widget with model actions -> a collapsible sub-folder: header (twistie + icon + title + pop-out)
  // over its action items (click runs the place action).
  function buildWidgetFolder(key, w) {
    var folder = document.createElement("div");
    folder.className = "vsterm-toolbox-widget collapsed";   // start collapsed
    folder.setAttribute("data-grid", key);

    var head = document.createElement("div");
    head.className = "vsterm-toolbox-widget-header";
    var tw = document.createElement("span");
    tw.className = "vsterm-toolbox-widget-twistie";
    tw.textContent = "▸";
    head.appendChild(tw);
    if (w.iconPaths) head.appendChild(makeSvg(w.iconPaths, "vsterm-toolbox-widget-icon"));
    var lbl = document.createElement("span");
    lbl.className = "vsterm-toolbox-widget-label";
    lbl.textContent = w.title;
    head.appendChild(lbl);
    var pop = document.createElement("button");
    pop.className = "vsterm-toolbox-popout";
    pop.type = "button";
    pop.appendChild(makeSvg(OCTAHEDRON, "vsterm-toolbox-popout-icon"));
    pop.setAttribute("title", "Pop out as a floating card");
    pop.addEventListener("click", function (e) { e.stopPropagation(); popOut(key); });
    head.appendChild(pop);
    head.addEventListener("click", function () {
      folder.classList.toggle("collapsed");
      tw.textContent = folder.classList.contains("collapsed") ? "▸" : "▾";
    });
    folder.appendChild(head);

    var acts = document.createElement("div");
    acts.className = "vsterm-toolbox-widget-items";
    w.actions.forEach(function (a) {
      var ai = document.createElement("div");
      ai.className = "vsterm-toolbox-action" + (a.red ? " vsterm-toolbox-action-red" : "");
      ai.setAttribute("data-action", a.id);
      ai.setAttribute("title", a.tip || a.label);
      ai.appendChild(makeSvg(a.paths, "vsterm-toolbox-action-icon"));
      var t = document.createElement("span");
      t.textContent = a.label;
      ai.appendChild(t);
      ai.addEventListener("click", function () { runAction(a); });
      // draggable INTO the ACTIONS_GRID to add this action to the grid group
      ai.draggable = true;
      ai.addEventListener("dragstart", function (e) { startItemDrag(e, a.id); });
      ai.addEventListener("dragend", function () { dragState = null; });
      acts.appendChild(ai);
    });
    folder.appendChild(acts);
    return folder;
  }

  // A placeholder widget (no model actions) -> a plain item that pops out its card.
  function buildPlainItem(key) {
    var item = document.createElement("div");
    item.className = "vsterm-toolbox-item";
    item.setAttribute("data-grid", key);
    item.textContent = displayTitle(key);
    item.setAttribute("title", "Pop out " + displayTitle(key));
    item.addEventListener("click", function () { popOut(key); });
    return item;
  }

  function buildToolbox() {
    var box = document.createElement("div");
    box.className = "vsterm-toolbox collapsed";   // top-level starts collapsed (widget folders too)

    var header = document.createElement("div");
    header.className = "vsterm-toolbox-header";
    var tw = document.createElement("span");
    tw.className = "vsterm-toolbox-twistie";
    var svg = makeSvg(TOOLBOX_ICON, "vsterm-toolbox-icon");
    var lbl = document.createElement("span");
    lbl.className = "vsterm-toolbox-label";
    function paint() { tw.textContent = box.classList.contains("collapsed") ? "▸" : "▾"; lbl.textContent = "Toolbox (" + toolbox.length + ")"; }
    header.appendChild(tw);
    header.appendChild(svg);
    header.appendChild(lbl);
    paint();
    header.addEventListener("click", function () { box.classList.toggle("collapsed"); paint(); });
    box.appendChild(header);

    var items = document.createElement("div");
    items.className = "vsterm-toolbox-items";
    toolbox.forEach(function (key) {
      var spec = GRIDS[key];
      var w = spec && spec.map ? mapById(spec.map) : null;
      items.appendChild(w && w.actions ? buildWidgetFolder(key, w) : buildPlainItem(key));
    });
    box.appendChild(items);
    return box;
  }

  function ensureToolbox() {
    var body = document.querySelector(AUTOMATION_BODY);
    if (!body) return;
    var existing = body.querySelector(".vsterm-toolbox");
    if (toolbox.length === 0) { if (existing) existing.remove(); toolboxSig = null; return; }
    var sig = toolbox.join("|");
    if (existing && existing.isConnected && body.firstElementChild === existing && toolboxSig === sig) return;
    if (existing) existing.remove();
    var box = buildToolbox();
    body.insertBefore(box, body.firstChild);   // TOP of the pane
    toolboxSig = sig;
  }

  // The pane sections sit at the BOTTOM of the Automation pane body (flex-column; tree fills above),
  // in a fixed order: window_Grid then actions_Grid. Both are rebuilt from the shared model.
  var AUTOMATION_BODY = '[id="workbench.view.extension.vstermAutomation"] .pane-body';
  function mountPaneGrids() {
    var body = document.querySelector(AUTOMATION_BODY);
    if (!body) return;
    var win = getOrBuild("window_Grid");
    var act = getOrBuild("actions_Grid");
    // desired tail order: ..., window_Grid, actions_Grid — only reflow when it's wrong (avoids thrash)
    if (body.lastElementChild === act && act.previousElementSibling === win) return;
    body.appendChild(win);
    body.appendChild(act);
  }

  function tick() {
    mountPaneGrids();
    ensureToolbox();
    FLOATING.forEach(function (k) { ensureFloating(k, ".monaco-workbench"); });
  }

  tick();
  setInterval(tick, 1000);
})();
