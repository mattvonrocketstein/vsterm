"""Sanity-check the codeman-automation extension manifest stays wired."""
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
        "codeman.focusTerminal",
        "codeman.runAutomation",
        "codeman.runProcessCompose",
    } <= cmds
    assert "codeman.automation" in pkg["contributes"]["configuration"]["properties"]


def test_extension_entrypoint_exists():
    assert os.path.exists(os.path.join(EXT, "extension.js"))


def test_compose_automation_convention_is_wired():
    src = open(os.path.join(EXT, "extension.js")).read()
    # an "automation" tab triggers the process-compose convention
    assert 'COMPOSE_TAB = "automation"' in src
    assert "process-compose --no-server up" in src
    assert "process-compose.yaml" in src and "process-compose.yml" in src


def test_compose_uses_no_server():
    src = open(os.path.join(EXT, "extension.js")).read()
    # --no-server => no TCP 8080 to collide on across concurrent variants
    assert "--no-server" in src
    # the unix-socket experiment was rolled back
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
