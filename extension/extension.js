// vsterm-automation — event-driven, name-based terminal automation.
//
// Everything is keyed on a terminal tab APPEARING, via one reusable idiom,
// watchTerminalAppearance(predicate, action) — run `action` once per matching
// terminal, re-armed when that terminal closes and a new match appears:
//
//   - vsterm.conventions map (tabName -> [commands], case-INsensitive): global, zero-config
//     tab conventions shipped as package.json defaults (automation -> process-compose,
//     robot -> claude). Whenever a matching tab appears, send its commands into it.
//   - vsterm.automation map (tabName -> [commands], case-SENSITIVE): the same idea but set
//     per-spec in the workspace settings.
//   - vsterm.automationFocus: focus a terminal by name once it appears.
//   - vsterm.focusTerminal / vsterm.runAutomation / vsterm.runConventions: manual hooks.
//
// Name-based (not index): works across reorders. Because the latch is keyed on the
// Terminal object identity, a close+reopen is a fresh object and re-fires for free.
const vscode = require("vscode");
const cp = require("child_process");
const path = require("path");
const fs = require("fs");
const os = require("os");
const { promisify } = require("util");
const execFile = promisify(cp.execFile);

// vsterm repo root. The extension is symlinked into the shared extensions dir as
// extensions/vsterm-automation -> $VSTERM/extension (see bin/launch), so the realpath
// of __dirname is $VSTERM/extension and its parent is the repo root. realpathSync
// resolves the symlink in case Node ever loads us with --preserve-symlinks.
const VSTERM_ROOT = (() => {
  try {
    return path.resolve(fs.realpathSync(__dirname), "..");
  } catch {
    return path.resolve(__dirname, "..");
  }
})();

// Global, zero-config tab conventions: a tab whose name (case-insensitive) matches a key runs
// that key's commands when it appears. Defaults ship in package.json (automation -> process-
// compose, robot -> claude). Distinct from the per-spec, case-sensitive vsterm.automation map.
function conventionsMap() {
  return vscode.workspace.getConfiguration("vsterm").get("conventions") || {};
}

function automationMap() {
  return vscode.workspace.getConfiguration("vsterm").get("automation") || {};
}

function focusName() {
  return vscode.workspace.getConfiguration("vsterm").get("automationFocus");
}

function findTerminal(name) {
  return vscode.window.terminals.find((t) => t.name === name);
}

// --- the reusable idiom -----------------------------------------------------
// Run `action(terminal)` once per terminal whose name matches `predicate`. The
// latch is a WeakSet keyed on the Terminal OBJECT, so:
//   - each distinct terminal fires exactly once, and
//   - a closed+reopened tab is a NEW object => it re-fires ("re-arm on close" for free).
// There is no terminal-rename event in the stable API. But vsterm terminals are EDITOR
// terminals (=tabs), so a rename changes the tab's label and fires tabGroups.onDidChangeTabs
// — we listen on that so renaming a tab INTO a match is caught instantly (no polling timer).
// We also re-scan on every terminal lifecycle event as a backstop. Returns a disposable with
// reset() to clear the latch + re-fire.
//
// opts.skipInitial: the FIRST scan latches existing matches WITHOUT firing `action`. Used when the
// window was just reloaded with revived terminals (persist specs keep their shells) — those tabs
// already ran their commands in the prior life, so firing again would double them up. Later opens
// (and reset()) still fire normally.
function watchTerminalAppearance(predicate, action, opts = {}) {
  let seen = new WeakSet();
  const scan = (silent = false) => {
    for (const t of vscode.window.terminals) {
      if (seen.has(t) || !predicate(t)) continue;
      seen.add(t); // latch BEFORE action: guards re-entrancy (e.g. action calls term.show())
      if (silent) continue; // latch only — a revived tab whose commands already ran
      try {
        action(t);
      } catch (e) {
        console.error("vsterm watchTerminalAppearance:", e);
      }
    }
  };
  scan(opts.skipInitial === true); // initial scan catches a tab that already exists at activation
  const subs = [
    vscode.window.onDidOpenTerminal,
    vscode.window.onDidCloseTerminal,
    vscode.window.onDidChangeActiveTerminal,
    vscode.window.onDidChangeTerminalState,
  ].map((on) => on(() => scan()));
  // editor-terminal tab label changes (incl. rename) fire here -> instant rename detection
  if (vscode.window.tabGroups && vscode.window.tabGroups.onDidChangeTabs) {
    subs.push(vscode.window.tabGroups.onDidChangeTabs(() => scan()));
  }
  return {
    dispose: () => subs.forEach((s) => s.dispose()),
    rescan: scan, // re-scan WITHOUT clearing the latch (driven by the shared rename tick)
    reset: () => {
      seen = new WeakSet();
      scan();
    },
  };
}

// Shared low-rate rescan: VS Code surfaces NO event when a terminal is renamed (and even the
// editor-tab label-change event doesn't fire for it), so a rename is otherwise only noticed on
// the *next* unrelated event. One cheap timer re-scans all watchers so a rename is picked up
// within RENAME_RESCAN_MS regardless. (Events still drive instant open/close/focus handling.)
const RENAME_RESCAN_MS = 1000;
// how long the one-shot "tab names may have drifted" notice stays before auto-dismissing.
const DRIFT_NOTICE_MS = 8000;

// Action for a vsterm.conventions entry: focus the matched terminal and send each of the
// convention's commands into it. The default conventions are the project's process-compose stack
// (`vsterm pc up` — brings up / attaches the cwd's process-compose.yaml via vsterm's managed,
// per-project UDS server: no port collision, survives reloads, clean teardown) and `claude` for "robot".
function runConvention(name, cmds, term) {
  vscode.window.showInformationMessage(`vsterm: '${name}' tab found — running convention`);
  term.show();
  cmds.forEach((c) => term.sendText(String(c), true));
}

// --- generic event -> action map (vsterm.events) -----------------------------
// Config example:
//   "vsterm.events": {
//     "onWindowFocus":  ["command:vsterm.runConventions"],
//     "onTerminalClose":["echo a terminal closed"],
//     "onStartup":      ["command:vsterm.focusTerminal LHS"]
//   }
// Each action is a string: "command:<id> [arg]" runs a VS Code command (one optional string
// arg); anything else (optionally "send:"-prefixed) is sent into the ACTIVE terminal.
// Events: onStartup, onWindowFocus, onWindowBlur, onTerminalOpen, onTerminalClose, onTerminalFocus.
function eventsMap() {
  return vscode.workspace.getConfiguration("vsterm").get("events") || {};
}

function runEventActions(actions) {
  for (const a of Array.isArray(actions) ? actions : [actions]) {
    const s = String(a);
    if (s.startsWith("command:")) {
      const rest = s.slice("command:".length).trim();
      const sp = rest.indexOf(" ");
      if (sp === -1) vscode.commands.executeCommand(rest);
      else vscode.commands.executeCommand(rest.slice(0, sp), rest.slice(sp + 1));
    } else {
      const t = vscode.window.activeTerminal;
      if (t) t.sendText(s.startsWith("send:") ? s.slice("send:".length) : s, true);
    }
  }
}

function fireEvent(name) {
  const actions = eventsMap()[name];
  if (!actions) return;
  try {
    runEventActions(actions);
  } catch (e) {
    console.error("vsterm event", name, e);
  }
}

// --- URI signal handler ------------------------------------------------------
// A generic "poke a running spec from outside" channel. An external process opens a
// deep link routed to THIS extension by its publisher.name authority:
//
//   "$(bin/managed-code path)" --user-data-dir="$HOME/.vsterm.<spec>" \
//     --open-url "vscode://vsterm.vsterm-automation/<signal>?<query>"
//
// (bin/signal wraps that.) The URI PATH selects a handler from the `signals` registry;
// the query string becomes the `params` object. Add a signal by adding one key here —
// each is `(params, uri) => void | Promise<void>`. Keep handlers idempotent: a deep link
// may be delivered more than once, and several specs may receive the same broadcast.
let streamOutput = null; // the "vsterm: stream" OutputChannel (created on first `stream` signal)

const signals = {
  // reload-css: make a live edit to User/vsterm.css visible. The CSS is inlined into the
  // managed workbench.html at launch (not read at runtime), so we must (1) re-run the patch
  // to re-inline the current file, then (2) reload the window to re-fetch that HTML. Reload
  // ALONE would just re-read the stale inlined copy. Delegates to the shared command below.
  "reload-css": () => vscode.commands.executeCommand("vsterm.reloadCss"),

  // command: generic passthrough — run any VS Code command from outside.
  //   vscode://vsterm.vsterm-automation/command?id=<commandId>&arg=<optional-string-arg>
  command: (params) => {
    if (!params.id) {
      vscode.window.showWarningMessage("vsterm signal command: missing ?id=<commandId>");
      return;
    }
    return params.arg !== undefined
      ? vscode.commands.executeCommand(params.id, params.arg)
      : vscode.commands.executeCommand(params.id);
  },

  // stream: append a line of text to the "vsterm: stream" Output channel (and reveal it). Backs
  //   `<cmd> | vsterm <spec> --stream` — one signal per stdin line.
  //   vscode://vsterm.vsterm-automation/stream?text=<line>
  stream: (params) => {
    if (params.text === undefined) return;
    streamOutput = streamOutput || vscode.window.createOutputChannel("vsterm: stream");
    streamOutput.appendLine(params.text);
    streamOutput.show(true); // reveal the Output view, keep editor focus
  },

  // stream-toast: show a countdown notification, then hide the Output panel after `after` seconds
  //   (default 7). Backs the `--toast` flag. Cancel the notification to keep the panel open.
  //   vscode://vsterm.vsterm-automation/stream-toast?after=7
  "stream-toast": (params) => streamHideCountdown(parseInt(params.after, 10) || 7),
};

// Show a Notification with a live countdown, then close the panel (hides the Output view). Cancellable.
function streamHideCountdown(seconds) {
  vscode.window.withProgress(
    { location: vscode.ProgressLocation.Notification, title: "vsterm: hiding stream output", cancellable: true },
    async (progress, token) => {
      for (let s = seconds; s > 0; s--) {
        if (token.isCancellationRequested) return;
        progress.report({ message: `${s}s…`, increment: 100 / seconds });
        await new Promise((r) => setTimeout(r, 1000));
      }
      if (!token.isCancellationRequested) vscode.commands.executeCommand("workbench.action.closePanel");
    }
  );
}

function registerUriHandler(context) {
  context.subscriptions.push(
    vscode.window.registerUriHandler({
      handleUri(uri) {
        const name = uri.path.replace(/^\/+/, ""); // "/reload-css" -> "reload-css"
        const params = {};
        for (const [k, v] of new URLSearchParams(uri.query)) params[k] = v;
        const fn = signals[name];
        if (!fn) {
          vscode.window.showWarningMessage(`vsterm: unknown signal "${name}"`);
          return;
        }
        Promise.resolve(fn(params, uri)).catch((e) =>
          vscode.window.showErrorMessage(`vsterm signal "${name}" failed: ${e.message}`)
        );
      },
    })
  );
}

// Re-run `managed-code patch`: refresh the same-origin User/vsterm.css served next to workbench.html
// (and re-inline the baseline). The injected renderer applier (User/vsterm-live-css.js) fetches that
// file and hot-swaps the live <style> on its next poll, so CSS edits apply WITHOUT a window reload —
// terminals (and their running programs) are untouched. Cheap, idempotent, atomic. Returns true on ok.
async function repatchCss() {
  const bin = path.join(VSTERM_ROOT, "bin", "managed-code");
  try {
    await execFile(bin, ["patch"]);
    return true;
  } catch (e) {
    vscode.window.showErrorMessage(`vsterm: managed-code patch failed — ${e.message}`);
    return false;
  }
}

// globalState flag, set just before reload-css reloads the window. On a PERSIST spec the named tabs
// are revived across the reload with their shells (and command history) intact — so on the next
// activation we must NOT re-send their automation/convention commands, or each live shell gets the
// command a second time. It's a one-shot: the next activate() reads it, suppresses only the initial
// fire for already-present tabs, and clears it. (globalState survives the reload; in-memory state
// does not.)
const CSS_RELOAD_KEY = "vsterm.cssReloadRevival";

// Re-patch, then RELOAD the window so the renderer re-fetches workbench.html. The blunt escape hatch:
// it restarts non-persist shells (enablePersistentSessions:false), so it's reserved for the manual
// `reload-css` signal/command/keybinding/vsterm.events — and is the only way to apply edits to the
// injected JS (hover / live-css), which can't hot-swap. Auto-on-save uses repatchCss (no reload).
async function reloadCss() {
  if (!(await repatchCss())) return;
  // Persist specs revive their tabs across this reload — flag it so the next activation doesn't
  // re-fire automation into shells that already ran it (await: the memento write must land first).
  if (_ctx) await _ctx.globalState.update(CSS_RELOAD_KEY, true);
  await vscode.commands.executeCommand("workbench.action.reloadWindow");
}

// Watch User/vsterm.css and auto-apply on save (gated by vsterm.cssAutoReload). The file lives
// OUTSIDE the workspace, so we watch it via a base-Uri RelativePattern (supported since VS Code 1.64).
// Each running spec runs its own extension host watching the same file, so one save restyles every
// open spec for free. We call repatchCss (NOT reloadCss): the renderer applier picks up the refreshed
// file live, so shells are never restarted. Debounced because a save can fire onDidChange twice.
function registerCssWatcher(context) {
  if (!vscode.workspace.getConfiguration("vsterm").get("cssAutoReload")) return;
  const dir = vscode.Uri.file(path.join(VSTERM_ROOT, "User"));
  const watcher = vscode.workspace.createFileSystemWatcher(
    new vscode.RelativePattern(dir, "vsterm.css")
  );
  let timer = null;
  const trigger = () => {
    if (timer) clearTimeout(timer);
    timer = setTimeout(() => {
      timer = null;
      repatchCss(); // live restyle, no window reload -> no shell restart
    }, 250);
  };
  watcher.onDidChange(trigger);
  watcher.onDidCreate(trigger);
  context.subscriptions.push(watcher, {
    dispose: () => timer && clearTimeout(timer),
  });
}

// Watch THIS window's spec source file and notify when it's edited on disk (e.g. by `vsterm set`,
// `vsterm edit`, or hand-editing) — with advice to relaunch, since most spec changes (layout, theme,
// terminal env, title) only take effect on a fresh launch. The absolute path + spec name are baked
// into the workspace settings by build-specs (vsterm.specFile / vsterm.specName). Gated by
// vsterm.specChangeNotify (default on). The file lives outside the workspace, so we watch it via a
// base-Uri RelativePattern (like the CSS watcher).
function registerSpecWatcher(context) {
  const cfg = vscode.workspace.getConfiguration("vsterm");
  if (!cfg.get("specChangeNotify")) return;
  const file = cfg.get("specFile");
  if (!file) return; // workspace built before specFile injection — nothing to watch
  const name = cfg.get("specName") || path.basename(file).replace(/\.json$/, "");
  const dir = vscode.Uri.file(path.dirname(file));
  const watcher = vscode.workspace.createFileSystemWatcher(
    new vscode.RelativePattern(dir, path.basename(file))
  );
  let timer = null;
  const notify = () => {
    if (timer) clearTimeout(timer); // debounce: a save can fire onDidChange more than once
    timer = setTimeout(() => {
      timer = null;
      vscode.window
        .showInformationMessage(
          `vsterm: spec '${name}' was edited — relaunch to apply it (vsterm restart ${name}). ` +
            `Reload Window applies most settings; a full relaunch is the reliable way.`,
          "Reload Window"
        )
        .then((pick) => {
          if (pick === "Reload Window")
            vscode.commands.executeCommand("workbench.action.reloadWindow");
        });
    }, 250);
  };
  watcher.onDidChange(notify);
  watcher.onDidCreate(notify);
  context.subscriptions.push(watcher, { dispose: () => timer && clearTimeout(timer) });
}

// --- tab-name persistence (by POSITION, survives a full-instance restart) -----
// VS Code persists editor-terminal tab names in its OWN editor-grid memento, written on a
// DEBOUNCE — a custom rename made shortly before exit can out-race that write and be lost on
// the next launch. We own the persistence instead: snapshot the tab names ourselves and
// re-apply them on launch.
//
// Why key by POSITION (editor-group index, then tab index) and NOT by pty pid: a vsterm spec is
// a SINGLE-window instance, so stop/X/restart exits the whole instance and kills the pty host —
// the shells do NOT survive, and on the next launch they are brand-new processes with new pids.
// pids therefore never match across a restart. The LAYOUT, however, is restored in the same
// group/tab order, so (group, tab) position is the identity that does survive.
//
// Why deactivate() does the write: it's the native shutdown hook VS Code calls on every GRACEFUL
// teardown — the X button, Reload Window, app quit, and `make stop`/`restart`'s SIGTERM — so one
// synchronous write there covers "any clean exit" with no debounce to lose to. (SIGKILL/crash
// don't call it; by design we don't trap those — no lingering process to dodge a kill.)
const ORDINAL_CMDS = ["First", "Second", "Third", "Fourth", "Fifth", "Sixth", "Seventh", "Eighth"];
let _ctx = null;
let _posNames = []; // [[g0t0, g0t1, ...], [g1t0, ...], ...] — tab labels by position (persisted)
let _restored = false; // true once startup restore has run — gates writes (see saveNames)
let _nameTick = null;

function _namesFile() {
  return path.join(_ctx.globalStorageUri.fsPath, "tab-names.json");
}

// Terminal tab labels by position: editor groups in viewColumn order, each its terminal tabs in
// tab order. Reads tab.label directly — synchronous and reflects renames — so no Terminal objects
// or async processId needed (and it works for a tab whose pid we never resolved).
function snapshotPositions() {
  const groups = [];
  const ordered = vscode.window.tabGroups.all
    .slice()
    .sort((a, b) => (a.viewColumn || 0) - (b.viewColumn || 0));
  for (const g of ordered) {
    const names = [];
    for (const tab of g.tabs) {
      if (tab.input instanceof vscode.TabInputTerminal) names.push(tab.label);
    }
    if (names.length) groups.push(names);
  }
  return groups;
}

// Keep the positional snapshot current on a tick (while the tabs exist) — we can't build it at
// shutdown, when the tabs are already gone. Keep the last NON-EMPTY snapshot so a transient empty
// read (mid-teardown) doesn't blow away the names. In-memory only — never the disk write here.
function refreshNames() {
  const snap = snapshotPositions();
  if (snap.length) _posNames = snap;
}

// Write the positional snapshot to the sidecar. Gated on _restored: until the startup restore
// pass has run, a fast close must NOT overwrite the previous session's good names with this
// session's not-yet-restored ones — so we leave the on-disk copy intact.
function saveNames() {
  if (!_ctx || !_restored) return;
  try {
    fs.mkdirSync(_ctx.globalStorageUri.fsPath, { recursive: true });
    fs.writeFileSync(_namesFile(), JSON.stringify(_posNames));
  } catch (e) {
    console.error("vsterm saveNames:", e);
  }
}

function loadNames() {
  try {
    const v = JSON.parse(fs.readFileSync(_namesFile(), "utf8"));
    return Array.isArray(v) ? v : [];
  } catch {
    return []; // none yet (first launch / never renamed)
  }
}

const _delay = (ms) => new Promise((r) => setTimeout(r, ms));

// Re-apply saved tab names positionally. For each group whose live labels drifted from the saved
// ones, focus it, then walk its editor tabs (first -> next) renaming the ACTIVE terminal — which
// is how renameWithArg targets a specific tab without a Terminal handle. Idempotent: groups that
// already match are skipped (no focus thrash on a clean restore).
async function restoreNames() {
  const saved = loadNames();
  if (!saved.length) {
    _restored = true; // nothing to restore — open the gate so this session starts persisting
    return;
  }
  const current = snapshotPositions();
  const prevActive = vscode.window.activeTerminal;
  for (let g = 0; g < saved.length && g < ORDINAL_CMDS.length; g++) {
    const names = saved[g] || [];
    const cur = current[g] || [];
    if (names.every((n, i) => n === cur[i])) continue; // group already correct
    await vscode.commands.executeCommand(`workbench.action.focus${ORDINAL_CMDS[g]}EditorGroup`);
    await vscode.commands.executeCommand("workbench.action.firstEditorInGroup");
    for (let i = 0; i < names.length; i++) {
      if (i > 0) await vscode.commands.executeCommand("workbench.action.nextEditorInGroup");
      await _delay(60); // let the active editor settle before reading/renaming
      if (names[i] !== cur[i] && vscode.window.activeTerminal) {
        try {
          await vscode.commands.executeCommand(
            "workbench.action.terminal.renameWithArg", { name: names[i] }
          );
        } catch (e) {
          console.error("vsterm restoreNames:", e);
        }
      }
    }
  }
  if (prevActive) {
    try {
      prevActive.show(); // the walk stole focus — hand it back
    } catch {
      /* gone */
    }
  }
  _restored = true; // gate opens only after the (awaited) restore completes
}

// --- automation bar: an activity-bar TreeView mirroring the vsterm.automation map ------------
// One row per automation tab name. A row whose tab already EXISTS is greyed + non-clickable; an
// ABSENT one is clickable and creates that tab — the per-name automation watcher (Use 2) then
// runs its commands. The view's visibility is gated in package.json by `when:
// config.vsterm.automationBar` (the per-spec setting, evaluated directly), so the activity-bar
// container appears only for opted-in specs — no context key / activation-timing needed.
// Icon resolver: prefer a shipped Tabler SVG (extension/media/icons/<name>-{light,dark}.svg — MIT,
// see that dir's ATTRIBUTION) and fall back to a built-in codicon if it's not present. A file-URI SVG
// is NOT auto-themed by VS Code (unlike a codicon), so we ship light/dark variants (dark/light stroke)
// and hand both to iconPath, letting VS Code pick by theme. Works for tree items AND terminal icons.
const ICON_DIR = path.join(VSTERM_ROOT, "extension", "media", "icons");
function icon(name, fallbackCodicon) {
  try {
    const light = path.join(ICON_DIR, `${name}-light.svg`);
    const dark = path.join(ICON_DIR, `${name}-dark.svg`);
    if (fs.existsSync(light) && fs.existsSync(dark)) {
      return { light: vscode.Uri.file(light), dark: vscode.Uri.file(dark) };
    }
  } catch (_) {}
  return new vscode.ThemeIcon(fallbackCodicon);
}

// The Operations + Geometry>Window submenus come from the SHARED Toolbox model (User/vsterm-toolbox.js)
// — the SAME ActionMaps the injected grids read — so the tree menu and the grids are ONE definition
// and never drift. Each model action becomes an op below.
const TOOLBOX_MODEL = (() => {
  try { return require(path.join(VSTERM_ROOT, "User", "vsterm-toolbox.js")); }
  catch (e) { console.error("vsterm: could not load toolbox model —", e.message); return { actionMaps: [] }; }
})();
const actionMap = (id) => (TOOLBOX_MODEL.actionMaps || []).find((m) => m.id === id) || { actions: [], groups: [] };
// Geometry>Window items — each action is a place op (`category: "window"`).
const windowOps = () =>
  actionMap("window").actions.map((a) => ({
    category: "window", label: a.label, tabler: a.tabler, icon: "layout",
    source: `CLI: vsterm place <spec> ${a.arg}`,
    command: a.command, args: a.arg !== undefined ? [a.arg] : undefined,
    tip: a.tip || `Snap this window: ${a.label} — vsterm place … ${a.arg}.`,
  }));
// Operations items — `category` (vsterm/vscode/fleet) is the group the action belongs to.
const OPERATIONS_MAP = actionMap("operations");
const opGroupOf = (actionId) => {
  const g = (OPERATIONS_MAP.groups || []).find((gr) => gr.actions.indexOf(actionId) >= 0);
  return g ? g.id : "vsterm";
};
const operationsOps = () =>
  OPERATIONS_MAP.actions.map((a) => ({
    category: opGroupOf(a.id), label: a.label, tabler: a.tabler, icon: "gear",
    source: `command: ${a.command}`,
    command: a.command, args: a.arg !== undefined ? [a.arg] : undefined,
    tip: a.tip || a.label,
  }));

// --- restart / reload + geometry OPERATIONS shown in the Automation tree -----------------------
// The VSTERM / VSCODE / FLEET ops and the WINDOW place ops are all GENERATED from the shared model
// (operationsOps() / windowOps() above). Only PANEL (editor-group moves — not a toolbox ActionMap)
// stays hardcoded here.
const OPS = [
  ...operationsOps(),   // VSTERM / VSCODE / FLEET, from the Operations ActionMap
  ...windowOps(),        // WINDOW place ops, from the Window ActionMap

  // PANEL: the WINDOW submenu's twin, but acting INSIDE the window — it moves the ACTIVE editor group
  // (the one holding the active tab) toward a region of the editor grid via VS Code's own move
  // commands. Same box-align-* glyphs; each carries its region as `args` for vsterm.ops.panel.
  { category: "panel", label: "Top left", tabler: "box-align-top-left", icon: "layout", source: "VS Code: moveActiveEditorGroup Up+Left",
    command: "vsterm.ops.panel", args: ["top-left"],
    tip: "Move the active editor group (the active tab's) toward the TOP-LEFT of the editor grid." },
  { category: "panel", label: "Top", tabler: "box-align-top", icon: "layout", source: "VS Code: moveActiveEditorGroupUp",
    command: "vsterm.ops.panel", args: ["top"],
    tip: "Move the active editor group (the active tab's) UP in the editor grid." },
  { category: "panel", label: "Top right", tabler: "box-align-top-right", icon: "layout", source: "VS Code: moveActiveEditorGroup Up+Right",
    command: "vsterm.ops.panel", args: ["top-right"],
    tip: "Move the active editor group (the active tab's) toward the TOP-RIGHT of the editor grid." },
  { category: "panel", label: "Bottom left", tabler: "box-align-bottom-left", icon: "layout", source: "VS Code: moveActiveEditorGroup Down+Left",
    command: "vsterm.ops.panel", args: ["bottom-left"],
    tip: "Move the active editor group (the active tab's) toward the BOTTOM-LEFT of the editor grid." },
  { category: "panel", label: "Bottom", tabler: "box-align-bottom", icon: "layout", source: "VS Code: moveActiveEditorGroupDown",
    command: "vsterm.ops.panel", args: ["bottom"],
    tip: "Move the active editor group (the active tab's) DOWN in the editor grid." },
  { category: "panel", label: "Bottom right", tabler: "box-align-bottom-right", icon: "layout", source: "VS Code: moveActiveEditorGroup Down+Right",
    command: "vsterm.ops.panel", args: ["bottom-right"],
    tip: "Move the active editor group (the active tab's) toward the BOTTOM-RIGHT of the editor grid." },
];

// The submenus, in display order. `group` assigns each to a top-level tree: "operations" (restart /
// reload / fleet actions) or "geometry" (window + editor-group placement). A submenu is shown only
// if it has at least one op.
const OPS_CATEGORIES = [
  { key: "vsterm", group: "operations", label: "VS Term", tabler: "settings", codicon: "settings-gear",
    tip: "vsterm CLI + extension actions for THIS spec/instance" },
  { key: "vscode", group: "operations", label: "VS Code", tabler: "vscode", codicon: "window",
    tip: "VS Code's own native restart / reload actions" },
  { key: "fleet", group: "operations", label: "Fleet", tabler: "fleet", codicon: "multiple-windows",
    tip: "Actions across ALL vsterm windows (the fleet)" },
  { key: "window", group: "geometry", label: "Window", tabler: "box-align-top-left", codicon: "layout",
    tip: "Snap THIS window to a region of its monitor", collapsed: true },
  { key: "panel", group: "geometry", label: "Panel", tabler: "box-align-bottom-right", codicon: "layout",
    tip: "Move the active editor group within the editor grid", collapsed: true },
];

function opItem(op) {
  const it = new vscode.TreeItem(op.label, vscode.TreeItemCollapsibleState.None);
  it.iconPath = icon(op.tabler, op.icon);
  it.tooltip = new vscode.MarkdownString(`${op.tip}\n\n_${op.source}_`);
  it.command = { command: op.command, title: op.label, arguments: op.args };
  it.contextValue = "vsterm-op";
  return it;
}

class AutomationBarProvider {
  constructor() {
    this._changed = new vscode.EventEmitter();
    this.onDidChangeTreeData = this._changed.event;
  }
  refresh() {
    this._changed.fire(); // only ever fired from external events — never from getChildren()
  }
  getTreeItem(item) {
    return item;
  }
  getChildren(element) {
    if (element && element.__vstermGroup) {
      const g = element.__vstermGroup;
      if (g === "tabs") return tabItems();
      if (g === "pyenvs") return pyenvItems();
      if (g === "ops" || g === "geometry") return opsSubgroups(g); // top-level -> its submenus
      if (g.startsWith("ops:")) {             // a submenu -> its ops
        const cat = g.slice("ops:".length);
        return OPS.filter((o) => o.category === cat).map(opItem);
      }
      return [];
    }
    // three collapsible action-groups, each with a header icon; blank spacer rows (no icon => no chip
    // styling, see vsterm.css) put a visible GAP between them.
    return [
      groupNode("tabs", "Tab automation", icon("terminal", "terminal"), "Expanded",
        "Named terminal tabs from this spec's `automation` map — click to create or focus one"),
      spacerRow(),
      groupNode("pyenvs", "Pyenvs", icon("python", "library"), "Collapsed",
        "Known pyenv environments — click one to open a NEW terminal tab activated in it"),
      spacerRow(),
      groupNode("ops", "Operations", icon("settings", "settings-gear"), "Expanded",
        "Restart / reload operations — from the vsterm CLI, this extension, and VS Code"),
      spacerRow(),
      groupNode("geometry", "Geometry", icon("box-align-top-left", "layout"), "Expanded",
        "Placement — snap THIS window to its monitor, or move the active editor group in the grid"),
    ];
  }
}

// the submenus under a top-level group ("ops" -> operations, "geometry"): vsterm / VS Code / Fleet,
// or Window / Panel. Each is a collapsible header over its ops; rendered only if it actually has ops,
// so an empty category just disappears.
function opsSubgroups(topKey) {
  const group = topKey === "ops" ? "operations" : topKey; // node key "ops" maps to group "operations"
  return OPS_CATEGORIES
    .filter((c) => c.group === group && OPS.some((o) => o.category === c.key))
    .map((c) => groupNode(`ops:${c.key}`, c.label, icon(c.tabler, c.codicon), c.collapsed ? "Collapsed" : "Expanded", c.tip));
}

function groupNode(key, label, iconPath, state, tip) {
  const g = new vscode.TreeItem(label, vscode.TreeItemCollapsibleState[state]);
  g.__vstermGroup = key;
  g.iconPath = iconPath;
  g.contextValue = "vsterm-group";
  g.tooltip = tip;
  return g;
}

function spacerRow() {
  // an empty, icon-less row — renders as a gap; the chip styling is scoped to rows WITH a codicon.
  const s = new vscode.TreeItem(" ", vscode.TreeItemCollapsibleState.None);
  s.contextValue = "vsterm-spacer";
  return s;
}

// the "TAB AUTOMATION" group: one row per automation-map tab name (create when idle, focus when live)
function tabItems() {
  return Object.keys(automationMap()).map((name) => {
    const item = new vscode.TreeItem(name, vscode.TreeItemCollapsibleState.None);
    if (findTerminal(name)) {
      item.iconPath = new vscode.ThemeIcon("pass-filled", new vscode.ThemeColor("charts.green"));
      item.description = "running";
      item.tooltip = `Focus "${name}"`;
      item.contextValue = "running";
      item.command = { command: "vsterm.automationBar.createTab", title: "Focus", arguments: [name] };
    } else {
      item.iconPath = icon("play", "play");
      item.tooltip = `Create "${name}" tab and run its automation`;
      item.contextValue = "idle";
      item.command = { command: "vsterm.automationBar.createTab", title: "Create", arguments: [name] };
    }
    return item;
  });
}

// the "PYENVS" group: known pyenv environments; clicking opens a NEW terminal tab activated in one.
let pyenvList = [];
let pyenvLoaded = false;
function loadPyenvs(done) {
  // a login shell so the user's pyenv init/shims are on PATH; `versions --bare` lists versions AND
  // virtualenvs (both activatable via `pyenv shell`). Best-effort + cached; no-op if pyenv is absent.
  cp.execFile(
    "bash",
    ["-lc", "command -v pyenv >/dev/null 2>&1 && pyenv versions --bare 2>/dev/null || true"],
    { timeout: 5000 },
    (_err, stdout) => {
      pyenvList = String(stdout || "").split("\n").map((s) => s.trim()).filter(Boolean)
        // drop "system" sub-envs (`<semver>/envs/...`); keep only the bare root versions.
        .filter((name) => !name.includes("/"));
      pyenvLoaded = true;
      if (done) done();
    }
  );
}
function pyenvItems() {
  if (!pyenvList.length) {
    const hint = new vscode.TreeItem(pyenvLoaded ? "no pyenvs found" : "loading…",
      vscode.TreeItemCollapsibleState.None);
    hint.iconPath = new vscode.ThemeIcon(pyenvLoaded ? "circle-slash" : "loading~spin");
    hint.tooltip = pyenvLoaded
      ? "`pyenv versions` returned nothing — is pyenv installed and initialised in your shell?"
      : "Listing pyenv environments…";
    return [hint];
  }
  return pyenvList.map((name) => {
    const it = new vscode.TreeItem(name, vscode.TreeItemCollapsibleState.None);
    it.iconPath = icon("python", "symbol-namespace");
    it.tooltip = `Open a new terminal tab activated in pyenv "${name}"  (pyenv shell ${name})`;
    it.command = { command: "vsterm.ops.pyenv", title: "Activate", arguments: [name] };
    return it;
  });
}
function openPyenvTerminal(name) {
  if (!name) return;
  const term = vscode.window.createTerminal({
    name: name,
    cwd: specCwd(),
    iconPath: icon("python", "symbol-namespace"), // Tabler python glyph on the terminal tab
    location: { viewColumn: vscode.ViewColumn.Active }, // a new editor-terminal tab in the active group
  });
  term.show();
  term.sendText(`pyenv shell ${name}`, true); // activate the selected env in the fresh shell
}

// Resolve + run the vsterm CLI. The stable shim ~/.vsterm/bin/vsterm execs the right interpreter, so
// it works regardless of the extension host's PATH/venv (see vsterm.paths.write_cli_shims).
function vstermBin() {
  const home = process.env.VSTERM_HOME || path.join(os.homedir(), ".vsterm");
  return path.join(home, "bin", "vsterm");
}

async function rebuildSpecs() {
  try {
    await execFile(vstermBin(), ["build"]);
    vscode.window.showInformationMessage("vsterm: workspaces rebuilt — reload or relaunch to apply.");
  } catch (e) {
    vscode.window.showErrorMessage(`vsterm build failed: ${e.message}`);
  }
}

// Relaunch THIS instance via `vsterm restart <name>`. Critical: this window runs in its own systemd
// cgroup scope, and the restart tears that scope down — which would kill a child spawned normally (or
// even setsid'd, since a cgroup is inescapable). So we launch the restart in its OWN scope via
// `systemd-run --user --scope` when available (it survives our teardown), falling back to `setsid`
// where there's no cgroup anchor (then stop only reaps argv-tagged code procs, so a detached restart
// survives). Fire-and-forget + unref so we don't hold the dying ext host.
async function relaunchSpec() {
  const name = vscode.workspace.getConfiguration("vsterm").get("specName");
  if (!name) {
    vscode.window.showWarningMessage("vsterm: this window has no spec name — can't relaunch from here.");
    return;
  }
  const pick = await vscode.window.showWarningMessage(
    `Relaunch '${name}'? This restarts the whole instance — the terminals and anything running in them are killed.`,
    { modal: true }, "Relaunch"
  );
  if (pick !== "Relaunch") return;
  const vsterm = vstermBin();
  let cmd, args;
  try {
    cp.execFileSync("systemd-run", ["--user", "--version"], { stdio: "ignore" }); // available?
    cmd = "systemd-run";
    args = ["--user", "--scope", "--quiet", "--collect", "--", vsterm, "restart", name];
  } catch (_) {
    cmd = "setsid"; // no user systemd manager — detach into a new session instead
    args = [vsterm, "restart", name];
  }
  try {
    const child = cp.spawn(cmd, args, { detached: true, stdio: "ignore" });
    child.unref();
  } catch (e) {
    vscode.window.showErrorMessage(`vsterm relaunch failed to spawn: ${e.message}`);
  }
}

// FLEET op: cascade every open vsterm window via `vsterm --organize` (xdotool under the hood). Quick
// and non-destructive — nothing restarts — so we just run it and surface the CLI's summary line.
async function organizeFleet() {
  try {
    const { stdout } = await execFile(vstermBin(), ["--organize"]);
    const summary = String(stdout || "").trim().split("\n").pop() || "windows organized";
    vscode.window.showInformationMessage(`vsterm: ${summary}`);
  } catch (e) {
    vscode.window.showErrorMessage(`vsterm --organize failed: ${e.message}`);
  }
}

// Open THIS running instance's spec definition file in the editor. build-specs bakes the absolute
// path into the workspace settings as vsterm.specFile.
async function editSpec() {
  const file = vscode.workspace.getConfiguration("vsterm").get("specFile");
  if (!file) {
    vscode.window.showWarningMessage("vsterm: no spec file recorded for this window (rebuild the workspace).");
    return;
  }
  try {
    await vscode.commands.executeCommand("vscode.open", vscode.Uri.file(file));
  } catch (e) {
    vscode.window.showErrorMessage(`vsterm: couldn't open spec file — ${e.message}`);
  }
}

// Dashboard view: resize every vsterm window to quarter size and explode them toward the screen
// corners with minimal overlap (vsterm dashboard). See vsterm/organize.py dashboard().
async function dashboardFleet() {
  try {
    const { stdout } = await execFile(vstermBin(), ["dashboard"]);
    const summary = String(stdout || "").trim().split("\n").pop() || "windows exploded to corners";
    vscode.window.showInformationMessage(`vsterm: ${summary}`);
  } catch (e) {
    vscode.window.showErrorMessage(`vsterm dashboard failed: ${e.message}`);
  }
}

// FLEET op: read-only status across the whole fleet. The table is multi-line, so drop it into an
// output channel rather than a one-line toast.
let fleetOutput = null;
async function fleetStatus() {
  try {
    const { stdout, stderr } = await execFile(vstermBin(), ["stat", "--all"]);
    fleetOutput = fleetOutput || vscode.window.createOutputChannel("vsterm: fleet");
    fleetOutput.clear();
    fleetOutput.append(String(stdout || stderr || "").trimEnd() + "\n");
    fleetOutput.show(true); // preserve editor focus
  } catch (e) {
    vscode.window.showErrorMessage(`vsterm stat failed: ${e.message}`);
  }
}

// FLEET op: sweep leaked code/terminal processes left behind across the fleet. Only reaps orphans,
// so it's safe to run without confirmation; surface the CLI's last summary line.
async function fleetSweep() {
  try {
    const { stdout } = await execFile(vstermBin(), ["doctor", "--processes"]);
    const summary = String(stdout || "").trim().split("\n").pop() || "processes swept";
    vscode.window.showInformationMessage(`vsterm: ${summary}`);
  } catch (e) {
    vscode.window.showErrorMessage(`vsterm doctor --processes failed: ${e.message}`);
  }
}

// FLEET op: stop EVERY running instance (`vsterm stop` with no name). Destructive — kills terminals
// fleet-wide — so confirm modally first, mirroring relaunchSpec.
async function fleetStop() {
  const pick = await vscode.window.showWarningMessage(
    "Stop ALL vsterm windows? This kills the terminals and anything running in them across the whole fleet.",
    { modal: true }, "Stop all"
  );
  if (pick !== "Stop all") return;
  try {
    const { stdout } = await execFile(vstermBin(), ["stop"]);
    const summary = String(stdout || "").trim().split("\n").pop() || "fleet stopped";
    vscode.window.showInformationMessage(`vsterm: ${summary}`);
  } catch (e) {
    vscode.window.showErrorMessage(`vsterm stop failed: ${e.message}`);
  }
}

// WINDOW op: snap THIS window to a region of its monitor via `vsterm place <thisSpec> <region>`.
// Reuses the organize discovery/move machinery in the CLI; surfaces its summary line.
async function placeWindow(region) {
  const name = vscode.workspace.getConfiguration("vsterm").get("specName");
  if (!name) {
    vscode.window.showWarningMessage("vsterm: this window has no spec name — can't place it from here.");
    return;
  }
  try {
    const { stdout } = await execFile(vstermBin(), ["place", name, region]);
    const summary = String(stdout || "").trim().split("\n").pop() || `window → ${region}`;
    vscode.window.showInformationMessage(`vsterm: ${summary}`);
  } catch (e) {
    vscode.window.showErrorMessage(`vsterm place ${region} failed: ${e.message}`);
  }
}

// PANEL op: move the ACTIVE editor group (VS Code's "active editor group" IS the one holding the
// active tab) toward a region of the editor grid. Corners are two moves (vertical then horizontal);
// a move that hits the edge of the grid is a harmless no-op, so the diagonal still lands. All native
// VS Code commands — no CLI, no window manager. Mirrors the WINDOW submenu's box-align regions.
const PANEL_MOVES = {
  "top-left": ["workbench.action.moveActiveEditorGroupUp", "workbench.action.moveActiveEditorGroupLeft"],
  "top": ["workbench.action.moveActiveEditorGroupUp"],
  "top-right": ["workbench.action.moveActiveEditorGroupUp", "workbench.action.moveActiveEditorGroupRight"],
  "bottom-left": ["workbench.action.moveActiveEditorGroupDown", "workbench.action.moveActiveEditorGroupLeft"],
  "bottom": ["workbench.action.moveActiveEditorGroupDown"],
  "bottom-right": ["workbench.action.moveActiveEditorGroupDown", "workbench.action.moveActiveEditorGroupRight"],
};
async function moveActiveGroup(region) {
  const cmds = PANEL_MOVES[region];
  if (!cmds) return;
  // Focus the active editor group first so the move targets it even if focus is in a terminal or the
  // side bar (the "active editor group" is the active tab's group regardless, but this keeps it crisp).
  try {
    await vscode.commands.executeCommand("workbench.action.focusActiveEditorGroup");
    for (const c of cmds) await vscode.commands.executeCommand(c);
  } catch (e) {
    vscode.window.showErrorMessage(`vsterm: move editor group ${region} failed: ${e.message}`);
  }
}

// The spec cwd vsterm bakes into terminal.integrated.cwd. The createTerminal *API* does NOT apply
// that setting (only UI/command-created terminals honor it), so pass it explicitly — otherwise an
// automation tab opens in the default dir and its relative commands (e.g. `pushd ../infracode`,
// `process-compose`) run in the wrong place.
function specCwd() {
  return vscode.workspace.getConfiguration("terminal.integrated").get("cwd") || undefined;
}

// Create (or focus) the editor terminal for an automation tab; the per-name watcher then sends
// its commands. Mirrors vsterm.newTerminalInActiveGroup but names the terminal so it matches.
function createAutomationTab(name) {
  if (!name) return;
  const existing = findTerminal(name);
  if (existing) {
    existing.show();
    return;
  }
  const col =
    (vscode.window.tabGroups &&
      vscode.window.tabGroups.activeTabGroup &&
      vscode.window.tabGroups.activeTabGroup.viewColumn) ||
    vscode.ViewColumn.Active;
  vscode.window.createTerminal({ name, cwd: specCwd(), location: { viewColumn: col } }).show();
}

function activate(context) {
  const D = context.subscriptions;
  _ctx = context;

  // tab-name persistence: keep the positional snapshot current (for the deactivate() write) and,
  // once the layout has been restored, re-apply any names VS Code dropped (debounce race).
  _nameTick = setInterval(refreshNames, RENAME_RESCAN_MS);
  const r1 = setTimeout(restoreNames, 2500);
  const r2 = setTimeout(restoreNames, 5000); // second pass catches slow revivals (idempotent)
  D.push({ dispose: () => { clearInterval(_nameTick); clearTimeout(r1); clearTimeout(r2); } });

  // generic external-signal channel (vscode://vsterm.vsterm-automation/<signal>)
  registerUriHandler(context);
  D.push(vscode.commands.registerCommand("vsterm.reloadCss", reloadCss));

  // New terminal as a TAB in the ACTIVE editor group. The built-in
  // workbench.action.createTerminalEditor opens a NEW group in a 2x2 grid; so does
  // location.viewColumn=Active (it doesn't resolve to the focused group reliably). We read the
  // CONCRETE active view column and target it explicitly, so the terminal tabs in beside the
  // existing editor in that group. (bound to ctrl+shift+t in User/keybindings.json)
  D.push(
    vscode.commands.registerCommand("vsterm.newTerminalInActiveGroup", () => {
      const col =
        (vscode.window.tabGroups &&
          vscode.window.tabGroups.activeTabGroup &&
          vscode.window.tabGroups.activeTabGroup.viewColumn) ||
        vscode.ViewColumn.Active;
      vscode.window.createTerminal({ cwd: specCwd(), location: { viewColumn: col } }).show();
    })
  );
  registerCssWatcher(context); // auto reload-css on User/vsterm.css save
  registerSpecWatcher(context); // notify (with relaunch advice) when this window's spec file changes

  // One-shot: did reload-css just revive this window's tabs? If so, suppress the INITIAL automation/
  // convention fire for tabs that already exist (their shells already ran the commands) — re-sending
  // would double them up. Consume + clear immediately so it only affects this activation; later tab
  // opens and the manual re-run commands still fire normally.
  const cssRevived = _ctx.globalState.get(CSS_RELOAD_KEY, false);
  if (cssRevived) _ctx.globalState.update(CSS_RELOAD_KEY, false);

  // Use 1 — vsterm.conventions: global, case-insensitive tab name -> commands (package.json
  // defaults: automation -> process-compose, robot -> claude). Fires when the tab appears.
  const conventions = conventionsMap();
  const conventionWatchers = Object.keys(conventions).map((name) => {
    const cmds = Array.isArray(conventions[name]) ? conventions[name] : [conventions[name]];
    const lc = name.toLowerCase();
    const w = watchTerminalAppearance(
      (t) => t.name.toLowerCase() === lc,
      (t) => runConvention(name, cmds, t),
      { skipInitial: cssRevived }
    );
    D.push(w);
    return w;
  });

  // Use 2 — vsterm.automation map: each named tab runs its commands when it appears.
  const fired = new Set(); // names that fired ≥once (for drift detection)
  const map = automationMap();
  const mapWatchers = Object.keys(map).map((name) => {
    const cmds = Array.isArray(map[name]) ? map[name] : [map[name]];
    // A revived tab present at activation isn't re-fired, but it IS present — count it so drift
    // detection below doesn't falsely warn that its terminal is missing.
    if (cssRevived && findTerminal(name)) fired.add(name);
    const w = watchTerminalAppearance(
      (t) => t.name === name,
      (t) => {
        cmds.forEach((c) => t.sendText(String(c), true));
        fired.add(name);
      },
      { skipInitial: cssRevived }
    );
    D.push(w);
    return w;
  });

  // Use 3 — vsterm.automationFocus: focus the target terminal once it appears.
  const want = focusName();
  let focused = false;
  let focusWatcher = null;
  if (want) {
    focusWatcher = watchTerminalAppearance(
      (t) => t.name === want,
      (t) => {
        if (!focused) {
          t.show();
          focused = true;
        }
      }
    );
    D.push(focusWatcher);
  }

  // Use 4 — generic event -> action map (vsterm.events): wire VS Code lifecycle events to
  // configured actions. (Per-pane mouse-hover focus has no API, but WINDOW focus does.)
  fireEvent("onStartup");
  D.push(
    vscode.window.onDidChangeWindowState((st) =>
      fireEvent(st.focused ? "onWindowFocus" : "onWindowBlur")
    )
  );
  D.push(vscode.window.onDidOpenTerminal(() => fireEvent("onTerminalOpen")));
  D.push(vscode.window.onDidCloseTerminal(() => fireEvent("onTerminalClose")));
  D.push(vscode.window.onDidChangeActiveTerminal(() => fireEvent("onTerminalFocus")));

  // Use 5 — vsterm.automationBar: an activity-bar TreeView mirroring the automation map. The view's
  // visibility is gated by `when: config.vsterm.automationBar` in package.json (reactive to the
  // per-spec setting), so there's no context key to manage here — just the provider + refresh.
  const automationBar = new AutomationBarProvider();
  D.push(vscode.window.registerTreeDataProvider("vsterm.automationBar", automationBar));
  D.push(vscode.commands.registerCommand("vsterm.automationBar.createTab", createAutomationTab));
  D.push(vscode.commands.registerCommand("vsterm.automationBar.refresh", () => automationBar.refresh()));
  D.push(vscode.commands.registerCommand("vsterm.ops.rebuild", rebuildSpecs)); // bottom-of-bar ops
  D.push(vscode.commands.registerCommand("vsterm.ops.relaunch", relaunchSpec));
  D.push(vscode.commands.registerCommand("vsterm.ops.editSpec", editSpec)); // VSTERM: open this spec's file
  D.push(vscode.commands.registerCommand("vsterm.ops.organize", organizeFleet)); // FLEET: cascade windows
  D.push(vscode.commands.registerCommand("vsterm.ops.dashboard", dashboardFleet)); // FLEET: explode to quarter corners
  D.push(vscode.commands.registerCommand("vsterm.ops.fleetStatus", fleetStatus)); // FLEET: stat --all
  D.push(vscode.commands.registerCommand("vsterm.ops.fleetSweep", fleetSweep)); // FLEET: doctor --processes
  D.push(vscode.commands.registerCommand("vsterm.ops.fleetStop", fleetStop)); // FLEET: stop all
  D.push(vscode.commands.registerCommand("vsterm.ops.place", placeWindow)); // WINDOW: snap to a region
  D.push(vscode.commands.registerCommand("vsterm.ops.panel", moveActiveGroup)); // PANEL: move active group
  D.push(vscode.commands.registerCommand("vsterm.ops.pyenv", openPyenvTerminal));
  loadPyenvs(() => automationBar.refresh()); // populate the PYENVS group (async, cached)
  // vsterm layouts hide the side bar, so a registered view never shows on its own. For an
  // opted-in spec, reveal it on launch (opens the side bar to the Automation view). `<viewId>.focus`
  // is auto-registered by VS Code for contributed views.
  if (vscode.workspace.getConfiguration("vsterm").get("automationBar")) {
    vscode.commands.executeCommand("vsterm.automationBar.focus").then(undefined, () => {});
  }
  // refresh on terminal/tab lifecycle, debounced — one tab open fires several of these events
  let barTick = null;
  const refreshBar = () => {
    if (barTick) return;
    barTick = setTimeout(() => { barTick = null; automationBar.refresh(); }, 200);
  };
  D.push(
    vscode.window.onDidOpenTerminal(refreshBar),
    vscode.window.onDidCloseTerminal(refreshBar),
    vscode.window.onDidChangeActiveTerminal(refreshBar),
    vscode.window.onDidChangeTerminalState(refreshBar)
  );
  if (vscode.window.tabGroups && vscode.window.tabGroups.onDidChangeTabs) {
    D.push(vscode.window.tabGroups.onDidChangeTabs(refreshBar));
  }
  const barRescan = setInterval(refreshBar, RENAME_RESCAN_MS); // rename emits no event -> poll backstop
  D.push({ dispose: () => { clearInterval(barRescan); if (barTick) clearTimeout(barTick); } });
  // refresh rows when the automation map is edited live (visibility is handled by the when-clause)
  D.push(
    vscode.workspace.onDidChangeConfiguration((e) => {
      if (e.affectsConfiguration("vsterm.automation")) automationBar.refresh();
    })
  );

  // Use 6 — vsterm.browser: open VS Code's built-in Simple Browser (a webview editor tab) to a
  // URL on launch. Delayed so it lands AFTER the boot's RESET/closeAllGroups + layout build,
  // rather than getting closed by it (the boot is skipped for seeded persist specs, where this
  // is the only opener). Sites that forbid framing won't render — that's the browser's limit.
  const browserUrl = vscode.workspace.getConfiguration("vsterm").get("browser");
  if (browserUrl) {
    const bt = setTimeout(() => {
      vscode.commands
        .executeCommand("simpleBrowser.show", browserUrl)
        .then(undefined, (e) => console.error("vsterm browser:", e));
    }, 1500);
    D.push({ dispose: () => clearTimeout(bt) });
  }

  // Shared rename backstop: one cheap timer re-scans every watcher so a renamed tab is picked
  // up within ~1s even though VS Code fires no rename event (the events above still give
  // instant handling for open/close/focus).
  const watchers = [...conventionWatchers, ...mapWatchers];
  if (focusWatcher) watchers.push(focusWatcher);
  const renameTick = setInterval(() => watchers.forEach((w) => w.rescan()), RENAME_RESCAN_MS);
  D.push({ dispose: () => clearInterval(renameTick) });

  // Drift detection — a single one-shot diagnostic (not a loop). After a revive window,
  // warn about configured map names / a focus target that never matched a live terminal.
  const driftTimer = setTimeout(() => {
    const missing = Object.keys(map).filter((n) => !fired.has(n));
    const problems = [];
    if (missing.length)
      problems.push(`no terminal named ${missing.map((n) => `"${n}"`).join(", ")}`);
    if (want && !focused) problems.push(`focus target "${want}" not found`);
    if (!problems.length) return;
    // Self-dismissing toast: a progress notification closes when its task resolves, so this clears
    // after DRIFT_NOTICE_MS. (showWarningMessage with a "Re-run" button lingered until manually
    // dismissed — VS Code has no timeout for it.) Re-run via the "vsterm: Run Startup Automation"
    // command (vsterm.runAutomation), which clears the latches and re-fires for current tabs.
    vscode.window.withProgress(
      {
        location: vscode.ProgressLocation.Notification,
        title: `vsterm automation: ${problems.join("; ")} — tab names may have drifted (run “vsterm: Run Startup Automation” to retry)`,
      },
      () => new Promise((resolve) => setTimeout(resolve, DRIFT_NOTICE_MS))
    );
  }, 10000);
  D.push({ dispose: () => clearTimeout(driftTimer) });

  // Manual: re-run the map automation + focus (clear latches, re-fire for current tabs).
  D.push(
    vscode.commands.registerCommand("vsterm.runAutomation", () => {
      focused = false;
      mapWatchers.forEach((w) => w.reset());
      if (focusWatcher) focusWatcher.reset();
    })
  );

  // Manual: re-run the conventions (clear latches, re-fire for the current tabs).
  D.push(
    vscode.commands.registerCommand("vsterm.runConventions", () => {
      conventionWatchers.forEach((w) => w.reset());
    })
  );

  D.push(
    vscode.commands.registerCommand("vsterm.focusTerminal", async (name) => {
      if (!name) {
        const names = vscode.window.terminals.map((t) => t.name);
        name = await vscode.window.showQuickPick(names, {
          placeHolder: "Focus terminal by name",
        });
      }
      if (!name) return;
      const term = findTerminal(name);
      if (term) term.show();
      else vscode.window.showWarningMessage(`vsterm: no terminal named "${name}"`);
    })
  );
}

// Spawn a DETACHED reaper that, after the VS Code main process exits, kills the terminal
// subprocess tree — process-compose & friends that detach from their pty and would otherwise
// orphan (the pty-close SIGHUP doesn't reach them; bin/stop only kills VS Code's own processes).
// Runs from deactivate() so it covers X/Reload/quit AND `make stop`'s SIGTERM. The reaper waits
// for main to die before killing, so the editor grid is flushed first (layout preserved), and it
// bails on Reload (main doesn't exit). See bin/reap-tree.
function spawnReaper() {
  try {
    // globalStorageUri is <sandbox>/User/globalStorage/<ext-id> -> sandbox is three levels up
    const sandbox = path.resolve(_ctx.globalStorageUri.fsPath, "..", "..", "..");
    const main = fs.readFileSync(path.join(sandbox, "code.lock"), "utf8").trim();
    if (!main) return;
    const child = cp.spawn(path.join(VSTERM_ROOT, "bin", "reap-tree"), [main], {
      detached: true,
      stdio: "ignore",
    });
    child.unref(); // survive the extension host's exit
  } catch (e) {
    console.error("vsterm spawnReaper:", e);
  }
}

function deactivate() {
  // Native shutdown hook — invoked on every GRACEFUL window teardown (the X button, Reload
  // Window, quitting the app, and `make stop`'s SIGTERM). Snapshot tab names HERE, synchronously,
  // so a fast close can't out-race VS Code's debounced editor-grid write. (Not called on
  // SIGKILL/crash — by design; we don't trap those, so there's no lingering process to dodge a kill.)
  saveNames();
  spawnReaper(); // clean up orphan-prone terminal subprocesses once the main process exits
}

module.exports = { activate, deactivate };
