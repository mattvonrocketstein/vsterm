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


def test_conventions_are_config_driven():
    # global tab conventions live in package.json defaults (not hardcoded in extension.js)
    pkg = json.load(open(os.path.join(EXT, "package.json")))
    conv = pkg["contributes"]["configuration"]["properties"]["vsterm.conventions"]["default"]
    # an "automation" tab starts the process-compose stack; a "robot" tab launches claude
    assert conv["automation"] == ["process-compose --no-server up"]
    assert conv["robot"] == ["claude"]
    # the extension reads the conventions map and fires it on tab appearance
    src = open(os.path.join(EXT, "extension.js")).read()
    assert 'get("conventions")' in src
    assert "conventionWatchers" in src and "watchTerminalAppearance" in src


def test_compose_uses_no_server():
    # --no-server => no TCP 8080 to collide on across concurrent specs
    pkg = json.load(open(os.path.join(EXT, "package.json")))
    conv = pkg["contributes"]["configuration"]["properties"]["vsterm.conventions"]["default"]
    assert any("--no-server" in c for c in conv["automation"])
    # the unix-socket experiment was rolled back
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
