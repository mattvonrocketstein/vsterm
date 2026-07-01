// Webview Grid Widget — the view-side renderer.
//
// Runs INSIDE the extension's webview (its own document — no workbench internals, no Trusted Types
// constraints). Builds a themeable NxM icon grid in a draggable card and bridges cell clicks back to
// the extension host via postMessage. Config arrives two ways: `window.GRID_CONFIG` on first paint,
// and a `{type:"config"}` message whenever settings change (see extension.js).
(function () {
  var vscode = typeof acquireVsCodeApi === "function" ? acquireVsCodeApi() : null;
  var SVG_NS = "http://www.w3.org/2000/svg";

  // 16 Tabler `outline` glyphs (name + array of path `d` strings), MIT © Paweł Kuna. Cycled when the
  // grid holds more than 16 cells. Swap these for your own icon set — each entry is just `d` data.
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

  function clamp(n, lo, hi) { return Math.max(lo, Math.min(hi, n | 0)); }

  // Build the whole card for a given config. Returns a detached <div class="grid-card">.
  function buildCard(config) {
    var cols = clamp(config.columns, 1, 12);
    var rows = clamp(config.rows, 1, 12);
    var count = cols * rows;

    var card = document.createElement("div");
    card.className = "grid-card";

    var title = document.createElement("div");
    title.className = "grid-title";
    title.textContent = config.title || "grid_widget";
    card.appendChild(title);

    var cells = document.createElement("div");
    cells.className = "grid-cells";
    cells.style.gridTemplateColumns = "repeat(" + cols + ", var(--cell))";
    card.appendChild(cells);

    for (var i = 0; i < count; i++) {
      cells.appendChild(buildCell(i + 1, ICONS[i % ICONS.length]));
    }

    if (config.draggable) addHandles(card);
    return card;
  }

  // One cell: an icon + a 1-based index badge. Clicking it notifies the host.
  function buildCell(idx, ic) {
    var cell = document.createElement("button");
    cell.className = "grid-cell";
    cell.type = "button";
    cell.setAttribute("data-index", String(idx));
    cell.setAttribute("data-icon", ic.name);
    cell.title = idx + " · " + ic.name;

    var svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "2");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    svg.setAttribute("class", "grid-glyph");
    for (var p = 0; p < ic.d.length; p++) {
      var path = document.createElementNS(SVG_NS, "path");
      path.setAttribute("d", ic.d[p]);
      svg.appendChild(path);
    }
    cell.appendChild(svg);

    var badge = document.createElement("span");
    badge.className = "grid-index";
    badge.textContent = String(idx);
    cell.appendChild(badge);

    cell.addEventListener("click", function () {
      if (vscode) vscode.postMessage({ type: "cellActivated", index: idx, icon: ic.name });
    });
    return cell;
  }

  // A drag handle in every corner; grabbing ANY of them moves the whole card (a MOVE, not a resize).
  // Pointer events => mouse + touch. Pointer capture keeps the drag tracking past the small handle.
  function addHandles(card) {
    ["nw", "ne", "sw", "se"].forEach(function (corner) {
      var h = document.createElement("div");
      h.className = "grid-handle grid-handle-" + corner;
      h.setAttribute("title", "Drag to move");
      h.addEventListener("pointerdown", function (e) { startDrag(e, card, h); });
      card.appendChild(h);
    });
  }

  function startDrag(e, card, handle) {
    e.preventDefault();
    e.stopPropagation();
    var rect = card.getBoundingClientRect();
    card.style.left = rect.left + "px";
    card.style.top = rect.top + "px";
    card.classList.add("dragging");
    var offX = e.clientX - rect.left;
    var offY = e.clientY - rect.top;
    try { handle.setPointerCapture(e.pointerId); } catch (_) {}

    function onMove(ev) {
      var x = Math.max(0, Math.min(window.innerWidth - card.offsetWidth, ev.clientX - offX));
      var y = Math.max(0, Math.min(window.innerHeight - card.offsetHeight, ev.clientY - offY));
      card.style.left = x + "px";
      card.style.top = y + "px";
    }
    function onUp(ev) {
      card.classList.remove("dragging");
      try { handle.releasePointerCapture(ev.pointerId); } catch (_) {}
      handle.removeEventListener("pointermove", onMove);
      handle.removeEventListener("pointerup", onUp);
      handle.removeEventListener("pointercancel", onUp);
      // Remember the position across view hide/show + reloads (webview state is persisted by the host).
      if (vscode) vscode.setState({ pos: { x: parseInt(card.style.left, 10), y: parseInt(card.style.top, 10) } });
    }
    handle.addEventListener("pointermove", onMove);
    handle.addEventListener("pointerup", onUp);
    handle.addEventListener("pointercancel", onUp);
  }

  // Render (or re-render) the widget for a config. Clears the body first (no innerHTML — element APIs).
  function render(config) {
    while (document.body.firstChild) document.body.removeChild(document.body.firstChild);
    var card = buildCard(config);
    document.body.appendChild(card);
    // Restore a previously dragged position, if any.
    var state = vscode ? vscode.getState() : null;
    if (state && state.pos && config.draggable) {
      card.style.left = state.pos.x + "px";
      card.style.top = state.pos.y + "px";
    }
  }

  window.addEventListener("message", function (e) {
    if (e.data && e.data.type === "config") render(e.data.config);
  });

  render(window.GRID_CONFIG || { title: "grid_widget", columns: 4, rows: 4, draggable: true });
})();
