"""Variant status collection + the stat CLI."""
import os
import subprocess
import sys

from codeman import status

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STAT = os.path.join(ROOT, "bin", "variant-stat")


def test_collect_state_and_layout_from_config():
    frozen = status.collect({"name": "zz_stat_x", "termsPerQuad": 1, "cwd": "/tmp"}, ROOT)
    assert frozen["state"] == "frozen" and frozen["layout"] == "2x2 1/quad"
    thawed = status.collect({"name": "zz_stat_x", "persist": True, "layout": "spiral",
                             "panes": 5, "cwd": "/tmp"}, ROOT)
    assert thawed["state"] == "thawed" and thawed["layout"] == "persist [spiral(5)]"


def test_collect_handles_absent_sandbox():
    s = status.collect({"name": "zz_no_sandbox_here", "cwd": "/tmp"}, ROOT)
    assert s["sandbox_present"] is False
    assert s["running"] is None and s["seeded"] is False and s["size"] is None
    assert s["cwd_exists"] is True  # /tmp exists


def test_stat_cli_all_lists_variants():
    out = subprocess.run([sys.executable, STAT, "--all"], cwd=ROOT,
                         capture_output=True, text=True, check=True).stdout
    assert "base" in out and "status" in out.lower()


def test_stat_cli_unknown_variant_errors():
    r = subprocess.run([sys.executable, STAT, "definitely_not_a_variant"], cwd=ROOT,
                       capture_output=True, text=True)
    assert r.returncode == 1
