// vsterm Toolbox model — the SINGLE SOURCE OF TRUTH for the ActionMaps.
//
// An **ActionMap** is a named set of actions that can be rendered EITHER as submenus (tree folders /
// items) OR as a grid of icon cells — so one definition drives multiple views. Consumed by both sides
// of the vsterm UI (different JS contexts that otherwise can't share code):
//   • the injected renderer (User/vsterm-grids.js): Window's floating grid + Toolbox submenu, and the
//     Operations `ACTIONS_GRID`;
//   • the extension host (extension/extension.js): the Geometry>Window menu AND the Operations tree
//     submenu (VS Term / VS Code / Fleet), generated from these same maps.
// UMD: `module.exports` for the extension's `require`, `window.VSTERM_TOOLBOX` for the renderer
// (managed_code injects this <script> BEFORE vsterm-grids.js).
//
// ── SHAPE ────────────────────────────────────────────────────────────────────────────────────
//   actionMap = { id, title, tabler, iconPaths, actions[], groups?[], grid{cols, cells?} }
//   action    = { id, label, tabler, paths, key, command, arg?, tip? }
// `actions` is the flat, ordered list. `groups` (optional) buckets action ids for grouped submenus.
// `grid.cells` (optional) is a SPATIAL arrangement (each entry a region id, or a [a,b] toggle); without
// it the grid FLOWS `actions` into `grid.cols` columns. Every action's `key` is the letter of its
// ctrl+alt+shift+<key> binding (User/keybindings.json) — the renderer dispatches that chord to run it.
(function (root, factory) {
  var model = factory();
  if (typeof module === "object" && module.exports) module.exports = model;
  if (root) root.VSTERM_TOOLBOX = model;
})(typeof self !== "undefined" ? self : this, function () {
  // Inline Tabler path data (mirrored as media/icons/<name>-{light,dark}.svg for the tree menu).
  var P = {
    "box-align-top-left": ["M11 5v5a1 1 0 0 1 -1 1h-5a1 1 0 0 1 -1 -1v-5a1 1 0 0 1 1 -1h5a1 1 0 0 1 1 1", "M15 4h-.01", "M20 4h-.01", "M20 9h-.01", "M20 15h-.01", "M4 15h-.01", "M20 20h-.01", "M15 20h-.01", "M9 20h-.01", "M4 20h-.01"],
    "box-align-top": ["M4 10.005h16v-5a1 1 0 0 0 -1 -1h-14a1 1 0 0 0 -1 1v5", "M4 15.005v-.01", "M4 20.005v-.01", "M9 20.005v-.01", "M15 20.005v-.01", "M20 20.005v-.01", "M20 15.005v-.01"],
    "box-align-top-right": ["M19 11.01h-5a1 1 0 0 1 -1 -1v-5a1 1 0 0 1 1 -1h5a1 1 0 0 1 1 1v5a1 1 0 0 1 -1 1", "M20 15.01v-.01", "M20 20.01v-.01", "M15 20.01v-.01", "M9 20.01v-.01", "M9 4.01v-.01", "M4 20.01v-.01", "M4 15.01v-.01", "M4 9.01v-.01", "M4 4.01v-.01"],
    "box-align-left": ["M10.002 20.003v-16h-5a1 1 0 0 0 -1 1v14a1 1 0 0 0 1 1h5", "M15.002 20.003h-.01", "M20.003 20.003h-.011", "M20.003 15.002h-.011", "M20.003 9.002h-.011", "M20.003 4.002h-.011", "M15.002 4.002h-.01"],
    "maximize": ["M4 8v-2a2 2 0 0 1 2 -2h2", "M4 16v2a2 2 0 0 0 2 2h2", "M16 4h2a2 2 0 0 1 2 2v2", "M16 20h2a2 2 0 0 0 2 -2v-2"],
    "box-align-right": ["M13.998 20.003v-16h5a1 1 0 0 1 1 1v14a1 1 0 0 1 -1 1h-5", "M8.998 20.003h.01", "M3.997 20.003h.011", "M3.997 15.002h.011", "M3.997 9.002h.011", "M3.997 4.002h.011", "M8.998 4.002h.01"],
    "box-align-bottom-left": ["M5 13h5a1 1 0 0 1 1 1v5a1 1 0 0 1 -1 1h-5a1 1 0 0 1 -1 -1v-5a1 1 0 0 1 1 -1", "M4 9v.01", "M4 4v.01", "M9 4v.01", "M15 4v.01", "M15 20v.01", "M20 4v.01", "M20 9v.01", "M20 15v.01", "M20 20v.01"],
    "box-align-bottom": ["M4 14h16v5a1 1 0 0 1 -1 1h-14a1 1 0 0 1 -1 -1v-5", "M4 9v.01", "M4 4v.01", "M9 4v.01", "M15 4v.01", "M20 4v.01", "M20 9v.01"],
    "box-align-bottom-right": ["M19 13h-5a1 1 0 0 0 -1 1v5a1 1 0 0 0 1 1h5a1 1 0 0 0 1 -1v-5a1 1 0 0 0 -1 -1", "M20 9v.01", "M20 4v.01", "M15 4v.01", "M9 4v.01", "M9 20v.01", "M4 4v.01", "M4 9v.01", "M4 15v.01", "M4 20v.01"],
    "play": ["M7 4v16l13 -8l-13 -8"],
    "conventions": ["M3.5 5.5l1.5 1.5l2.5 -2.5", "M3.5 11.5l1.5 1.5l2.5 -2.5", "M3.5 17.5l1.5 1.5l2.5 -2.5", "M11 6l9 0", "M11 12l9 0", "M11 18l9 0"],
    "palette": ["M12 21a9 9 0 0 1 0 -18c4.97 0 9 3.582 9 8c0 1.06 -.474 2.078 -1.318 2.828c-.844 .75 -1.989 1.172 -3.182 1.172h-2.5a2 2 0 0 0 -1 3.75a1.3 1.3 0 0 1 -1 2.25", "M7.5 10.5a1 1 0 1 0 2 0a1 1 0 1 0 -2 0", "M11.5 7.5a1 1 0 1 0 2 0a1 1 0 1 0 -2 0", "M15.5 10.5a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"],
    "rebuild": ["M7 10h3v-3l-3.5 -3.5a6 6 0 0 1 8 8l6 6a2 2 0 0 1 -3 3l-6 -6a6 6 0 0 1 -8 -8l3.5 3.5"],
    "relaunch": ["M4.05 11a8 8 0 1 1 .5 4m-.5 5v-5h5"],
    "exthost": ["M9.785 6l8.215 8.215l-2.054 2.054a5.81 5.81 0 1 1 -8.215 -8.215l2.054 -2.054", "M4 20l3.5 -3.5", "M15 4l-3.5 3.5", "M20 9l-3.5 3.5"],
    "refresh": ["M20 11a8.1 8.1 0 0 0 -15.5 -2m-.5 -4v4h4", "M4 13a8.1 8.1 0 0 0 15.5 2m.5 4v-4h-4"],
    "pulse": ["M3 12h4.5l1.5 -6l4 12l2 -9l1.5 3h4.5"],
    "organize": ["M4 5a1 1 0 0 1 1 -1h4a1 1 0 0 1 1 1v4a1 1 0 0 1 -1 1h-4a1 1 0 0 1 -1 -1l0 -4", "M14 5a1 1 0 0 1 1 -1h4a1 1 0 0 1 1 1v4a1 1 0 0 1 -1 1h-4a1 1 0 0 1 -1 -1l0 -4", "M4 15a1 1 0 0 1 1 -1h4a1 1 0 0 1 1 1v4a1 1 0 0 1 -1 1h-4a1 1 0 0 1 -1 -1l0 -4", "M14 15a1 1 0 0 1 1 -1h4a1 1 0 0 1 1 1v4a1 1 0 0 1 -1 1h-4a1 1 0 0 1 -1 -1l0 -4"],
    "broom": ["M5 8h8.5a2.5 2.5 0 1 0 -2.34 -3.24", "M3 12h15.5a2.5 2.5 0 1 1 -2.34 3.24", "M4 16h5.5a2.5 2.5 0 1 1 -2.34 3.24"],
    "stop": ["M5 7a2 2 0 0 1 2 -2h10a2 2 0 0 1 2 2v10a2 2 0 0 1 -2 2h-10a2 2 0 0 1 -2 -2l0 -10"],
    "settings": ["M10.325 4.317c.426 -1.756 2.924 -1.756 3.35 0a1.724 1.724 0 0 0 2.573 1.066c1.543 -.94 3.31 .826 2.37 2.37a1.724 1.724 0 0 0 1.065 2.572c1.756 .426 1.756 2.924 0 3.35a1.724 1.724 0 0 0 -1.066 2.573c.94 1.543 -.826 3.31 -2.37 2.37a1.724 1.724 0 0 0 -2.572 1.065c-.426 1.756 -2.924 1.756 -3.35 0a1.724 1.724 0 0 0 -2.573 -1.066c-1.543 .94 -3.31 -.826 -2.37 -2.37a1.724 1.724 0 0 0 -1.065 -2.572c-1.756 -.426 -1.756 -2.924 0 -3.35a1.724 1.724 0 0 0 1.066 -2.573c-.94 -1.543 .826 -3.31 2.37 -2.37c1 .608 2.296 .07 2.572 -1.065", "M9 12a3 3 0 1 0 6 0a3 3 0 0 0 -6 0"],
    "layout-dashboard": ["M5 4h4a1 1 0 0 1 1 1v6a1 1 0 0 1 -1 1h-4a1 1 0 0 1 -1 -1v-6a1 1 0 0 1 1 -1", "M5 16h4a1 1 0 0 1 1 1v2a1 1 0 0 1 -1 1h-4a1 1 0 0 1 -1 -1v-2a1 1 0 0 1 1 -1", "M15 12h4a1 1 0 0 1 1 1v6a1 1 0 0 1 -1 1h-4a1 1 0 0 1 -1 -1v-6a1 1 0 0 1 1 -1", "M15 4h4a1 1 0 0 1 1 1v2a1 1 0 0 1 -1 1h-4a1 1 0 0 1 -1 -1v-2a1 1 0 0 1 1 -1"],
    "file-settings": ["M10 14a2 2 0 1 0 4 0a2 2 0 1 0 -4 0", "M12 10.5v1.5", "M12 16v1.5", "M15.031 12.25l-1.299 .75", "M10.268 15l-1.3 .75", "M15 15.803l-1.285 -.773", "M10.285 12.97l-1.285 -.773", "M14 3v4a1 1 0 0 0 1 1h4", "M17 21h-10a2 2 0 0 1 -2 -2v-14a2 2 0 0 1 2 -2h7l5 5v11a2 2 0 0 1 -2 2"],
  };

  // action(id, label, tabler, key, command, arg, tip, extra) — `extra` merges optional fields (e.g. red:true).
  function action(id, label, tabler, key, command, arg, tip, extra) {
    var a = { id: id, label: label, tabler: tabler, paths: P[tabler], key: key, command: command, arg: arg, tip: tip };
    if (extra) for (var k in extra) a[k] = extra[k];
    return a;
  }

  // WINDOW — snap this window to a region of its monitor. Grid has a SPATIAL 3x3 (centre toggles).
  var WINDOW = {
    id: "window", title: "Window", tabler: "box-align-top-left", iconPaths: P["box-align-top-left"],
    grid: { cols: 3, cells: ["top-left", "top", "top-right", "left", ["center", "full"], "right", "bottom-left", "bottom", "bottom-right"] },
    actions: [
      action("top-left", "Top left", "box-align-top-left", "Q", "vsterm.ops.place", "top-left"),
      action("top", "Top half", "box-align-top", "W", "vsterm.ops.place", "top"),
      action("top-right", "Top right", "box-align-top-right", "E", "vsterm.ops.place", "top-right"),
      action("left", "Left half", "box-align-left", "A", "vsterm.ops.place", "left"),
      action("center", "Centre — quarter", "maximize", "R", "vsterm.ops.place", "center"),
      action("full", "Full screen", "maximize", "S", "vsterm.ops.place", "full"),
      action("right", "Right half", "box-align-right", "D", "vsterm.ops.place", "right"),
      action("bottom-left", "Bottom left", "box-align-bottom-left", "Z", "vsterm.ops.place", "bottom-left"),
      action("bottom", "Bottom half", "box-align-bottom", "X", "vsterm.ops.place", "bottom"),
      action("bottom-right", "Bottom right", "box-align-bottom-right", "C", "vsterm.ops.place", "bottom-right"),
    ],
  };

  // OPERATIONS — vsterm/VS Code/fleet restart & reload ops. Grouped for the submenu; FLOWS into a
  // 4-column grid for ACTIONS_GRID. Each op's `key` binds ctrl+alt+shift+<key> to its command.
  var OPERATIONS = {
    id: "operations", title: "Operations", tabler: "settings", iconPaths: P["settings"],
    grid: { cols: 4 },
    groups: [
      { id: "vsterm", label: "VS Term", tabler: "settings", codicon: "settings-gear", actions: ["openSpec", "reAutomation", "reConventions", "reloadCss", "rebuild", "relaunch"] },
      { id: "vscode", label: "VS Code", tabler: "vscode", codicon: "window", actions: ["restartExtHost", "reloadWindow"] },
      { id: "fleet", label: "Fleet", tabler: "fleet", codicon: "multiple-windows", actions: ["fleetStatus", "organize", "sweep", "stopAll", "windowsDashboard"] },
    ],
    actions: [
      action("openSpec", "Open spec file", "file-settings", "T", "vsterm.ops.editSpec", undefined, "Open THIS running instance's spec definition (.json) in the editor."),
      action("reAutomation", "Re-run automation", "play", "F", "vsterm.runAutomation", undefined, "Re-send this spec's automation into its named tabs. Nothing restarts."),
      action("reConventions", "Re-run conventions", "conventions", "G", "vsterm.runConventions", undefined, "Re-apply the global tab conventions to the current tabs."),
      action("reloadCss", "Reload CSS", "palette", "H", "vsterm.reloadCss", undefined, "Re-patch User/vsterm.css and reload the window."),
      action("rebuild", "Rebuild workspace", "rebuild", "I", "vsterm.ops.rebuild", undefined, "Regenerate this spec's .code-workspace (vsterm build). Pair with Reload/Relaunch."),
      action("relaunch", "Relaunch spec", "relaunch", "J", "vsterm.ops.relaunch", undefined, "Stop and relaunch this whole vsterm instance. Kills the terminals."),
      action("restartExtHost", "Restart extension host", "exthost", "K", "workbench.action.restartExtensionHost", undefined, "Reload all extensions WITHOUT a full window reload; terminals keep running."),
      action("reloadWindow", "Reload window", "refresh", "L", "workbench.action.reloadWindow", undefined, "Reload this VS Code window. Terminals restart unless persistent sessions are on."),
      action("fleetStatus", "Fleet status", "pulse", "M", "vsterm.ops.fleetStatus", undefined, "Status summary for EVERY known spec (vsterm stat --all). Read-only."),
      action("organize", "Organize windows", "organize", "N", "vsterm.ops.organize", undefined, "Cascade ALL open vsterm windows into a tidy stack (vsterm --organize)."),
      action("sweep", "Sweep stray processes", "broom", "O", "vsterm.ops.fleetSweep", undefined, "Reap leaked code/terminal processes across the fleet (vsterm doctor --processes)."),
      action("stopAll", "Stop all windows", "stop", "P", "vsterm.ops.fleetStop", undefined, "Stop EVERY running vsterm instance (vsterm stop). Confirms first."),
      action("windowsDashboard", "Windows: Dashboard View", "layout-dashboard", "B", "vsterm.ops.dashboard", undefined, "Resize every window to quarter size and explode them toward the screen corners (vsterm dashboard).", { red: true }),
    ],
  };

  return { actionMaps: [WINDOW, OPERATIONS], widgets: [WINDOW, OPERATIONS] /* alias */ };
});
