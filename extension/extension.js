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

// Action for a vsterm.conventions entry: focus the matched terminal and send each of the
// convention's commands into it. The default conventions are the process-compose stack
// (`process-compose --no-server up` — `--no-server` disables the control server so there's no
// TCP 8080 to collide on across concurrent specs) and `claude` for a "robot" tab.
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

// Re-inline User/vsterm.css into the managed workbench.html, then reload the window so the
// renderer re-fetches it. Shared by the reload-css signal and the vsterm.reloadCss command
// (palette / keybinding / vsterm.events). `managed-code patch` is cheap, idempotent and
// atomic — safe to run against the live app; it only affects the next document load.
async function reloadCss() {
  const bin = path.join(VSTERM_ROOT, "bin", "managed-code");
  try {
    await execFile(bin, ["patch"]);
  } catch (e) {
    vscode.window.showErrorMessage(`vsterm: managed-code patch failed — ${e.message}`);
    return;
  }
  await vscode.commands.executeCommand("workbench.action.reloadWindow");
}

// Watch User/vsterm.css and auto-reload-css on save (gated by vsterm.cssAutoReload). The
// file lives OUTSIDE the workspace, so we watch it via a base-Uri RelativePattern (supported
// since VS Code 1.64). Each running spec runs its own extension host watching the same file,
// so one save reloads every open spec for free. Debounced because a save can fire onDidChange
// more than once; reloadCss re-patches then reloads, so a stray double-fire is just wasteful.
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
      reloadCss();
    }, 250);
  };
  watcher.onDidChange(trigger);
  watcher.onDidCreate(trigger);
  context.subscriptions.push(watcher, {
    dispose: () => timer && clearTimeout(timer),
  });
}

// --- tab-name persistence (race-proof, exit-path-independent) ----------------
// VS Code persists editor-area terminal tab names (custom renames) in its OWN editor-grid
// memento, written on a DEBOUNCE. A fast window-close can out-race that debounce, so a spec
// relaunched right after renaming comes back with only the last (already-flushed) name. We
// own the persistence instead: snapshot {ptyPid -> tabName} ourselves and re-apply on launch.
//
// Why pid as the key: with enablePersistentSessions the pty processes outlive the window
// (that's the point), so on the next launch each revived terminal RECONNECTS to the same pid
// — a stable identity to map a saved name back onto the right tab, independent of tab order.
//
// Why deactivate() does the write: it's the native shutdown hook VS Code calls on every
// GRACEFUL teardown — the X button, Reload Window, app quit, and `make stop`'s SIGTERM — so a
// single synchronous write there covers "any clean exit incl. X" with no debounce to lose to.
// (SIGKILL/crash don't call it; by design we don't trap those — no lingering to dodge a kill.)
let _ctx = null;
const _termPid = new WeakMap(); // Terminal -> pid (resolved once; stable across a rename)
let _pidNames = {}; // pid -> tab name, kept current by the tick (the snapshot we persist)
let _restored = false; // true once startup restore has run — gates writes (see saveNames)
let _pidTick = null;

function _namesFile() {
  return path.join(_ctx.globalStorageUri.fsPath, "tab-names.json");
}

// Maintain the {pid -> name} map LIVE, on a tick, while the terminals still exist. We can't
// build it at shutdown: VS Code disposes the terminals before the extension host's deactivate()
// runs, so `vscode.window.terminals` is already empty there. So we keep the map current here and
// deactivate() just writes whatever the last tick captured (≤1s stale). In-memory only — no disk
// write — so the tick can't clobber the on-disk sidecar mid-restore.
async function refreshNames() {
  const next = {};
  for (const t of vscode.window.terminals) {
    let pid = _termPid.get(t);
    if (pid == null) {
      try {
        pid = await t.processId;
      } catch {
        pid = null; // not connected yet — caught on a later tick
      }
      if (pid != null) _termPid.set(t, pid);
    }
    if (pid != null) next[pid] = t.name; // t.name is synchronous & reflects the latest rename
  }
  _pidNames = next; // rebuild (prunes pids of closed terminals)
}

// Write the maintained {pid: name} map to the sidecar. Gated on _restored: until the startup
// restore pass has run, a fast close must NOT overwrite the previous session's good names with
// this session's not-yet-restored (possibly dropped) ones — so we leave the on-disk copy intact.
function saveNames() {
  if (!_ctx || !_restored) return;
  try {
    fs.mkdirSync(_ctx.globalStorageUri.fsPath, { recursive: true });
    fs.writeFileSync(_namesFile(), JSON.stringify(_pidNames));
  } catch (e) {
    console.error("vsterm saveNames:", e);
  }
}

function loadNames() {
  try {
    return JSON.parse(fs.readFileSync(_namesFile(), "utf8")) || {};
  } catch {
    return {}; // none yet (first launch / never renamed)
  }
}

// renameWithArg renames the ACTIVE terminal, so focus the target first and SERIALIZE the
// renames (one focus+rename at a time) so they don't race over which terminal is active.
const _delay = (ms) => new Promise((r) => setTimeout(r, ms));
let _renameChain = Promise.resolve();
function reapplyName(term, name) {
  _renameChain = _renameChain
    .then(async () => {
      term.show();
      await _delay(120); // let the focus land so renameWithArg targets THIS terminal
      await vscode.commands.executeCommand("workbench.action.terminal.renameWithArg", { name });
      await _delay(80);
    })
    .catch((e) => console.error("vsterm reapplyName:", e));
}

// Re-apply any custom name VS Code's restore dropped. Idempotent: only renames a terminal
// whose LIVE name differs from what we saved for its pid, so tabs VS Code restored correctly
// are left untouched. Safe to call repeatedly (e.g. a second pass for slow revivals).
async function restoreNames() {
  const saved = loadNames();
  if (!Object.keys(saved).length) {
    _restored = true; // nothing to restore — open the gate so this session starts persisting
    return;
  }
  const prevActive = vscode.window.activeTerminal;
  let queued = false;
  for (const t of vscode.window.terminals) {
    let pid;
    try {
      pid = await t.processId;
    } catch {
      continue;
    }
    if (pid == null) continue;
    _termPid.set(t, pid);
    const want = saved[pid];
    if (want && want !== t.name) {
      reapplyName(t, want);
      queued = true;
    }
  }
  // the renames stole focus tab-by-tab; hand it back to whoever had it
  if (queued && prevActive)
    _renameChain = _renameChain.then(() => {
      try {
        prevActive.show();
      } catch {
        /* gone */
      }
    });
  // open the gate only AFTER any queued renames finish, so a close mid-restore can't persist a
  // half-restored snapshot over the good on-disk one.
  _renameChain = _renameChain.then(() => {
    _restored = true;
  });
}

function activate(context) {
  const D = context.subscriptions;
  _ctx = context;

  // tab-name persistence: keep the {pid: name} snapshot current (for the deactivate() write)
  // and, once the persist-session terminals have revived, re-apply any names VS Code dropped.
  _pidTick = setInterval(refreshNames, RENAME_RESCAN_MS);
  const r1 = setTimeout(restoreNames, 2500);
  const r2 = setTimeout(restoreNames, 5000); // second pass catches slow revivals (idempotent)
  D.push({ dispose: () => { clearInterval(_pidTick); clearTimeout(r1); clearTimeout(r2); } });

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
      vscode.window.createTerminal({ location: { viewColumn: col } }).show();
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
    vscode.window
      .showWarningMessage(
        `vsterm automation: ${problems.join("; ")} — tab names may have drifted.`,
        "Re-run"
      )
      .then((sel) => {
        if (sel !== "Re-run") return;
        focused = false;
        mapWatchers.forEach((w) => w.reset());
        if (focusWatcher) focusWatcher.reset();
      });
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

function deactivate() {
  // Native shutdown hook — invoked on every GRACEFUL window teardown (the X button, Reload
  // Window, quitting the app, and `make stop`'s SIGTERM). Snapshot tab names HERE, synchronously,
  // so a fast close can't out-race VS Code's debounced editor-grid write. (Not called on
  // SIGKILL/crash — by design; we don't trap those, so there's no lingering process to dodge a kill.)
  saveNames();
}

module.exports = { activate, deactivate };
