"""Sandbox state lifecycle (surgical reset + seed): vsterm.state functions + the bin/* wrappers."""
import os
import sqlite3
import subprocess

from vsterm import state

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _mkdb(path, items):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE IF NOT EXISTS ItemTable (key TEXT UNIQUE ON CONFLICT REPLACE, value BLOB)")
    for k, v in items.items():
        c.execute("INSERT OR REPLACE INTO ItemTable(key, value) VALUES(?, ?)", (k, v))
    c.commit(); c.close()


def _keys(path):
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    ks = {k for (k,) in c.execute("SELECT key FROM ItemTable")}
    c.close()
    return ks


def test_reset_state_is_surgical(tmp_path):
    sandbox = tmp_path / "sb"
    db = sandbox / "User" / "workspaceStorage" / "ws1" / "state.vscdb"
    _mkdb(str(db), {
        "memento/workbench.parts.editor": b"grid",
        "terminal.integrated.layoutInfo": b"panel",
        "workbench.panel.position": b"bottom",
    })
    subprocess.run([os.path.join(ROOT, "bin", "reset-state"), str(sandbox)], check=True)
    ks = _keys(str(db))
    assert "memento/workbench.parts.editor" not in ks
    assert "terminal.integrated.layoutInfo" not in ks
    assert "workbench.panel.position" in ks  # preserved


def test_seed_state_adds_showAccounts(tmp_path):
    sandbox = tmp_path / "sb"
    subprocess.run([os.path.join(ROOT, "bin", "seed-state"), str(sandbox)], check=True)
    ks = _keys(str(sandbox / "User" / "globalStorage" / "state.vscdb"))
    assert "workbench.activity.showAccounts" in ks
    # integrityService is only seeded when `code --version` is available — not required here


# --- vsterm.state functions directly (no subprocess; exercises commit handling) ---

def _fake_code(tmp_path, commit="abc123commit"):
    """A stand-in `code` whose --version prints version/commit/arch (commit on line 2)."""
    p = tmp_path / "code"
    p.write_text(f'#!/usr/bin/env bash\nprintf "1.99.0\\n{commit}\\nx64\\n"\n')
    p.chmod(0o755)
    return str(p)


def test_reset_function_surgical_and_counts(tmp_path):
    db = tmp_path / "sb" / "User" / "workspaceStorage" / "ws1" / "state.vscdb"
    _mkdb(str(db), {
        "memento/workbench.parts.editor": b"grid",
        "terminal.integrated.layoutInfo": b"panel",
        "workbench.panel.position": b"bottom",  # preserved
    })
    assert state.reset(str(tmp_path / "sb")) == 2  # exactly the two layout keys
    assert _keys(str(db)) == {"workbench.panel.position"}


def test_reset_missing_workspacestorage_is_noop(tmp_path):
    assert state.reset(str(tmp_path / "nope")) == 0  # nothing to do, no error


def test_seed_with_commit_adds_integrity_and_is_idempotent(tmp_path):
    sb = str(tmp_path / "sb")
    keys = state.seed(sb, _fake_code(tmp_path))
    assert keys == ["workbench.activity.showAccounts", "integrityService"]
    assert "integrityService" in _keys(os.path.join(sb, "User", "globalStorage", "state.vscdb"))
    assert state.seed(sb, _fake_code(tmp_path)) == keys  # idempotent (UNIQUE ON CONFLICT REPLACE)


def test_seed_without_code_skips_integrity(tmp_path):
    keys = state.seed(str(tmp_path / "sb"), "definitely-no-such-binary")
    assert keys == ["workbench.activity.showAccounts"]  # no commit -> no integrityService
