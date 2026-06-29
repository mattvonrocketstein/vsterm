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
function watchTerminalAppearance(predicate, action) {
  let seen = new WeakSet();
  const scan = () => {
    for (const t of vscode.window.terminals) {
      if (seen.has(t) || !predicate(t)) continue;
      seen.add(t); // latch BEFORE action: guards re-entrancy (e.g. action calls term.show())
      try {
        action(t);
      } catch (e) {
        console.error("vsterm watchTerminalAppearance:", e);
      }
    }
  };
  scan(); // initial scan catches a tab that already exists at activation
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
};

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

// Re-patch, then RELOAD the window so the renderer re-fetches workbench.html. The blunt escape hatch:
// it restarts non-persist shells (enablePersistentSessions:false), so it's reserved for the manual
// `reload-css` signal/command/keybinding/vsterm.events — and is the only way to apply edits to the
// injected JS (hover / live-css), which can't hot-swap. Auto-on-save uses repatchCss (no reload).
async function reloadCss() {
  if (!(await repatchCss())) return;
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
  getChildren() {
    return Object.keys(automationMap()).map((name) => {
      const item = new vscode.TreeItem(name, vscode.TreeItemCollapsibleState.None);
      if (findTerminal(name)) {
        // tab exists -> clicking FOCUSES it (createAutomationTab focuses an existing tab). The
        // filled-check icon distinguishes "running" from the idle ▶, but the row stays interactive.
        item.iconPath = new vscode.ThemeIcon("pass-filled", new vscode.ThemeColor("charts.green"));
        item.description = "running";
        item.tooltip = `Focus "${name}"`;
        item.contextValue = "running";
        item.command = { command: "vsterm.automationBar.createTab", title: "Focus", arguments: [name] };
      } else {
        item.iconPath = new vscode.ThemeIcon("play");
        item.tooltip = `Create "${name}" tab and run its automation`;
        item.contextValue = "idle";
        item.command = { command: "vsterm.automationBar.createTab", title: "Create", arguments: [name] };
      }
      return item;
    });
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

  // Use 1 — vsterm.conventions: global, case-insensitive tab name -> commands (package.json
  // defaults: automation -> process-compose, robot -> claude). Fires when the tab appears.
  const conventions = conventionsMap();
  const conventionWatchers = Object.keys(conventions).map((name) => {
    const cmds = Array.isArray(conventions[name]) ? conventions[name] : [conventions[name]];
    const lc = name.toLowerCase();
    const w = watchTerminalAppearance(
      (t) => t.name.toLowerCase() === lc,
      (t) => runConvention(name, cmds, t)
    );
    D.push(w);
    return w;
  });

  // Use 2 — vsterm.automation map: each named tab runs its commands when it appears.
  const fired = new Set(); // names that fired ≥once (for drift detection)
  const map = automationMap();
  const mapWatchers = Object.keys(map).map((name) => {
    const cmds = Array.isArray(map[name]) ? map[name] : [map[name]];
    const w = watchTerminalAppearance(
      (t) => t.name === name,
      (t) => {
        cmds.forEach((c) => t.sendText(String(c), true));
        fired.add(name);
      }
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
