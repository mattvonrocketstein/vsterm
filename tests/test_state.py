"""Smoke-test the sandbox state lifecycle scripts (surgical reset + seed)."""
import os
import sqlite3
import subprocess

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
