"""Sanity-check the vsterm-automation extension manifest stays wired."""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXT = os.path.join(ROOT, "extension")


def test_extension_manifest_is_wired():
    pkg = json.load(open(os.path.join(EXT, "package.json")))
    assert pkg["main"] == "./extension.js"
    assert "onStartupFinished" in pkg["activationEvents"]
    cmds = {c["command"] for c in pkg["contributes"]["commands"]}
    assert {
        "vsterm.focusTerminal",
        "vsterm.runAutomation",
        "vsterm.runConventions",
    } <= cmds
    props = pkg["contributes"]["configuration"]["properties"]
    assert "vsterm.automation" in props and "vsterm.events" in props
    assert "vsterm.conventions" in props


def test_event_map_is_wired():
    src = open(os.path.join(EXT, "extension.js")).read()
    # generic event -> action map keyed on VS Code lifecycle events
    assert "vsterm.events" in src or 'get("events")' in src
    assert "onDidChangeWindowState" in src  # window focus/blur hook
    assert "fireEvent" in src and "runEventActions" in src


def test_extension_entrypoint_exists():
    assert os.path.exists(os.path.join(EXT, "extension.js"))


def test_css_auto_save_is_live_no_window_reload():
    """The save-on-edit watcher must restyle LIVE (repatchCss, no reloadWindow) so it never restarts
    the user's shells; only the MANUAL reload-css command keeps the full-reload escape hatch."""
    src = open(os.path.join(EXT, "extension.js")).read()
    assert "async function repatchCss" in src                 # patch-only (no reload) helper exists
    # the manual reload-css command still does a full reload (covers JS edits / escape hatch)
    assert 'registerCommand("vsterm.reloadCss", reloadCss)' in src
    # slice the watcher body and prove IT uses repatchCss, not the reloading paths
    i = src.index("function registerCssWatcher")
    body = src[i: src.find("\nfunction ", i + 1)]
    assert "repatchCss(" in body
    assert "reloadCss(" not in body and "reloadWindow" not in body


def test_live_css_applier_is_a_guarded_same_origin_fetcher():
    """The shipped renderer applier hot-swaps CSS by fetching the same-origin file (no reload)."""
    js = open(os.path.join(ROOT, "User", "vsterm-live-css.js")).read()
    assert "__vstermLiveCss" in js                            # idempotent guard
    assert 'fetch("./vsterm.css' in js                        # same-origin (connect-src 'self')
    assert "vsterm-live-css" in js                            # owns its own <style> element


def test_spec_change_notifier_is_wired():
    """The extension watches this window's spec file (vsterm.specFile) and advises relaunch on edit."""
    src = open(os.path.join(EXT, "extension.js")).read()
    assert "function registerSpecWatcher" in src
    assert "registerSpecWatcher(context)" in src              # actually invoked in activate
    assert 'get("specFile")' in src and 'get("specChangeNotify")' in src
    assert "relaunch" in src.lower()                          # the advice
    pkg = json.load(open(os.path.join(EXT, "package.json")))
    props = pkg["contributes"]["configuration"]["properties"]
    assert "vsterm.specChangeNotify" in props and "vsterm.specFile" in props


def test_heat_applier_is_guarded_and_writes_the_css_var():
    """The shipped tab-heat renderer observes activity and paints via the --vsterm-heat CSS var."""
    js = open(os.path.join(ROOT, "User", "vsterm-heat.js")).read()
    assert "__vstermHeat" in js                               # idempotent guard
    assert "--vsterm-heat" in js                              # paints the var the CSS reads
    assert "MutationObserver" in js                           # output / typing-echo
    assert "wheel" in js and "keydown" in js                  # scrolling + typing
    # gated per-spec on the same HEAT_MARK the layout embeds in window.title
    from vsterm.layout import HEAT_MARK
    assert HEAT_MARK in js


def test_conventions_are_config_driven():
    # global tab conventions live in package.json defaults (not hardcoded in extension.js)
    pkg = json.load(open(os.path.join(EXT, "package.json")))
    conv = pkg["contributes"]["configuration"]["properties"]["vsterm.conventions"]["default"]
    # an "automation" tab brings up the project's process-compose stack; a "robot" tab launches claude
    assert conv["automation"] == ["vsterm pc up"]
    assert conv["robot"] == ["claude"]
    # the extension reads the conventions map and fires it on tab appearance
    src = open(os.path.join(EXT, "extension.js")).read()
    assert 'get("conventions")' in src
    assert "conventionWatchers" in src and "watchTerminalAppearance" in src


def test_compose_defers_to_managed_pc_server():
    # process-compose is now owned by `vsterm pc` (a per-project, detached UDS server) — the
    # convention just delegates, so there's no raw `process-compose`/--no-server/--port in it.
    pkg = json.load(open(os.path.join(EXT, "package.json")))
    conv = pkg["contributes"]["configuration"]["properties"]["vsterm.conventions"]["default"]
    assert conv["automation"] == ["vsterm pc up"]
    assert not any("process-compose" in c or "--no-server" in c or "--port" in c
                   for c in conv["automation"])
    # the extension stays transport-agnostic; the socket lives in vsterm.pc, not the JS
    src = open(os.path.join(EXT, "extension.js")).read()
    assert "PC_SOCKET_PATH" not in src and "composeSocketPath" not in src


def test_automation_is_event_driven():
    src = open(os.path.join(EXT, "extension.js")).read()
    # the reusable appearance idiom, its identity latch, and close-event anchoring
    assert "watchTerminalAppearance" in src
    assert "WeakSet" in src
    assert "onDidCloseTerminal" in src
    # editor-terminal tab label changes (rename) are caught instantly via the Tab API
    assert "onDidChangeTabs" in src
    # the old one-shot startup poll latch is gone (compose left the poll path)
    assert "composeDone" not in src
    # a cheap shared rescan tick backstops rename detection (no rename event exists)
    assert "rescan" in src
