"""Smoke-test the bin/build-variants CLI + generated workspace files.

Variant names are derived from the live config (it's user-edited) rather than hardcoded.
"""
import json
import os
import subprocess
import sys

import pytest

from codeman import config

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BV = os.path.join(ROOT, "bin", "build-variants")


def _bv(*args):
    r = subprocess.run([sys.executable, BV, *args], cwd=ROOT,
                       capture_output=True, text=True, check=True)
    return r.stdout


def _variants():
    return config.load(os.path.join(ROOT, "variants", "variants.json"))["variants"]


def _load_ws(name):
    text = open(os.path.join(ROOT, "workspaces", f"{name}.code-workspace")).read()
    return json.loads(text[text.index("{"):])  # strip the // header comment


def test_names_and_list_agree():
    names = _bv("--names").split()
    assert names == [v["name"] for v in _variants()]
    out = _bv("--list")
    for n in names:
        assert n in out


def test_out_and_cwd_queries():
    v = _variants()[0]
    assert _bv("--out", v["name"]).strip() == v["out"]
    assert _bv("--cwd", v["name"]).strip() == v["cwd"]


def test_noboot_strips_tasks_but_keeps_persistence():
    persist = [v for v in _variants() if v.get("persist")]
    if not persist:
        pytest.skip("no persist variant configured")
    j = json.loads(_bv("--noboot", persist[0]["name"]))
    assert "tasks" not in j
    assert j["settings"]["terminal.integrated.enablePersistentSessions"] is True


def test_generate_produces_valid_workspaces():
    _bv()  # regenerate (deterministic; identical to committed)
    grid = [v for v in _variants() if v.get("layout", "grid") == "grid"]
    if grid:
        v = grid[0]
        cmds = _load_ws(v["name"])["tasks"]["inputs"][0]["args"]["commands"]
        assert cmds.count("workbench.action.createTerminalEditor") == 4 * int(v.get("termsPerQuad", 1))
    spiral = [v for v in _variants() if v.get("layout") == "spiral"]
    if spiral:
        cmds = _load_ws(spiral[0]["name"])["tasks"]["inputs"][0]["args"]["commands"]
        assert any(isinstance(c, dict) and c.get("command") == "vscode.setEditorLayout"
                   for c in cmds)
