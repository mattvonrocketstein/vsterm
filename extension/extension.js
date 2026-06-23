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

function activate(context) {
  const D = context.subscriptions;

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

function deactivate() {}

module.exports = { activate, deactivate };
