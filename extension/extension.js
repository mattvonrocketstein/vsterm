// codeman-automation — event-driven, name-based terminal automation.
//
// Everything is keyed on a terminal tab APPEARING, via one reusable idiom,
// watchTerminalAppearance(predicate, action) — run `action` once per matching
// terminal, re-armed when that terminal closes and a new match appears:
//
//   - process-compose convention (all variants): whenever a tab named "automation"
//     (case-insensitive) appears, check the project for a process-compose.y(a)ml and
//     (re)start the stack in it via `process-compose down; up`, announcing each stage.
//   - codeman.automation map (tabName -> [commands]): whenever that named tab appears,
//     send its commands into it.
//   - codeman.automationFocus: focus a terminal by name once it appears.
//   - codeman.focusTerminal / codeman.runAutomation / codeman.runProcessCompose: manual hooks.
//
// Name-based (not index): works across reorders. Because the latch is keyed on the
// Terminal object identity, a close+reopen is a fresh object and re-fires for free.
const vscode = require("vscode");
const fs = require("fs");
const path = require("path");

// A tab with this name (case-insensitive) triggers the process-compose convention
// (separate from the configurable codeman.automation map).
const COMPOSE_TAB = "automation";
const COMPOSE_FILES = ["process-compose.yaml", "process-compose.yml"];

function automationMap() {
  return vscode.workspace.getConfiguration("codeman").get("automation") || {};
}

function focusName() {
  return vscode.workspace.getConfiguration("codeman").get("automationFocus");
}

function findTerminal(name) {
  return vscode.window.terminals.find((t) => t.name === name);
}

function findTerminalCI(name) {
  const lc = String(name).toLowerCase();
  return vscode.window.terminals.find((t) => t.name.toLowerCase() === lc);
}

// --- the reusable idiom -----------------------------------------------------
// Run `action(terminal)` once per terminal whose name matches `predicate`. The
// latch is a WeakSet keyed on the Terminal OBJECT, so:
//   - each distinct terminal fires exactly once, and
//   - a closed+reopened tab is a NEW object => it re-fires ("re-arm on close" for free).
// There is no terminal-rename event in the stable API. But codeman terminals are EDITOR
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
        console.error("codeman watchTerminalAppearance:", e);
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

// The project's "home" dir: the per-variant terminal cwd, else the workspace folder.
function projectDir() {
  const cwd = vscode.workspace.getConfiguration("terminal.integrated").get("cwd");
  if (cwd && typeof cwd === "string") return cwd;
  const f = vscode.workspace.workspaceFolders;
  return f && f.length ? f[0].uri.fsPath : undefined;
}

function findComposeFile(dir) {
  if (!dir) return undefined;
  for (const name of COMPOSE_FILES) {
    const p = path.join(dir, name);
    try {
      if (fs.existsSync(p)) return p;
    } catch (_) {}
  }
  return undefined;
}

// Action for the process-compose convention: check for a process-compose.y(a)ml in the
// project, then start the stack with `--no-server` in the given (already-matched) terminal,
// notifying at each stage. `--no-server` disables the control server, so there's no TCP port
// 8080 to collide on when several variants run stacks at once (and no `down` step — closing
// the tab kills the foreground `up`).
function runProcessCompose(term) {
  const info = (m) => vscode.window.showInformationMessage(`codeman: ${m}`);
  const warn = (m) => vscode.window.showWarningMessage(`codeman: ${m}`);

  info(`'${COMPOSE_TAB}' tab found — checking for process-compose config…`);
  const dir = projectDir();
  const file = findComposeFile(dir);
  if (!file) {
    warn(`no process-compose.y(a)ml in ${dir || "the project dir"} — skipping process-compose`);
    return;
  }
  info(`found ${path.basename(file)} — starting the stack`);
  term.show();
  info("starting stack: process-compose --no-server up");
  term.sendText("process-compose --no-server up", true);
  info("process-compose automation complete");
}

function activate(context) {
  const D = context.subscriptions;

  // Use 1 — process-compose convention (all variants, zero config).
  const composeWatcher = watchTerminalAppearance(
    (t) => t.name.toLowerCase() === COMPOSE_TAB,
    runProcessCompose
  );
  D.push(composeWatcher);

  // Use 2 — codeman.automation map: each named tab runs its commands when it appears.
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

  // Use 3 — codeman.automationFocus: focus the target terminal once it appears.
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

  // Shared rename backstop: one cheap timer re-scans every watcher so a renamed tab is picked
  // up within ~1s even though VS Code fires no rename event (the events above still give
  // instant handling for open/close/focus).
  const watchers = [composeWatcher, ...mapWatchers];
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
        `codeman automation: ${problems.join("; ")} — tab names may have drifted.`,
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
    vscode.commands.registerCommand("codeman.runAutomation", () => {
      focused = false;
      mapWatchers.forEach((w) => w.reset());
      if (focusWatcher) focusWatcher.reset();
    })
  );

  // Manual: re-run the process-compose convention in the current "automation" tab.
  D.push(
    vscode.commands.registerCommand("codeman.runProcessCompose", () => {
      if (!findTerminalCI(COMPOSE_TAB)) {
        vscode.window.showWarningMessage(`codeman: no '${COMPOSE_TAB}' tab open`);
        return;
      }
      composeWatcher.reset();
    })
  );

  D.push(
    vscode.commands.registerCommand("codeman.focusTerminal", async (name) => {
      if (!name) {
        const names = vscode.window.terminals.map((t) => t.name);
        name = await vscode.window.showQuickPick(names, {
          placeHolder: "Focus terminal by name",
        });
      }
      if (!name) return;
      const term = findTerminal(name);
      if (term) term.show();
      else vscode.window.showWarningMessage(`codeman: no terminal named "${name}"`);
    })
  );
}

function deactivate() {}

module.exports = { activate, deactivate };
