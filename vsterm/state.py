"""Sandbox state-DB (state.vscdb) helpers — the Python home of bin/reset-state + bin/seed-state.

reset(): make the boot task the SOLE authority on layout by surgically deleting the two layout
         keys from every workspaceStorage DB (+ clearing Backups/), preserving the rest of the
         sandbox's memory.
seed():  seed global UI-state that has no settings.json equivalent into globalStorage.

Both were bash + a sqlite heredoc; here they're plain functions (sqlite3 / glob / shutil) so the
logic is unit-testable without a real VS Code. The bin/* scripts are thin wrappers over this.
"""
import glob
import json
import os
import shutil
import sqlite3
import subprocess
import sys

# the only two keys that encode editor/terminal LAYOUT — deleting them lets the boot recipe rebuild
# without a restored layout fighting it, while preserving everything else in the sandbox's memory.
LAYOUT_KEYS = ("memento/workbench.parts.editor", "terminal.integrated.layoutInfo")


def reset(sandbox):
    """Clear the layout keys from every workspaceStorage state.vscdb (+ .backup) and drop Backups/,
    leaving the rest of the sandbox memory intact. Returns the number of rows deleted. A DB that
    can't be opened is skipped (logged), not fatal."""
    shutil.rmtree(os.path.join(sandbox, "Backups"), ignore_errors=True)
    ws = os.path.join(sandbox, "User", "workspaceStorage")
    if not os.path.isdir(ws):
        return 0
    ph = ",".join("?" * len(LAYOUT_KEYS))
    deleted = 0
    for db in (glob.glob(os.path.join(ws, "*", "state.vscdb"))
               + glob.glob(os.path.join(ws, "*", "state.vscdb.backup"))):
        try:
            c = sqlite3.connect(db, timeout=2)
            c.execute("PRAGMA busy_timeout=2000")
            cur = c.execute(f"DELETE FROM ItemTable WHERE key IN ({ph})", LAYOUT_KEYS)
            deleted += max(cur.rowcount, 0)
            c.commit()
            c.close()
        except Exception as e:  # pragma: no cover - corrupt/locked DB is skipped, not fatal
            print(f"reset-state: skip {db} ({e})", file=sys.stderr)
    return deleted


def _commit(code_bin):
    """The installed VS Code commit (line 2 of `code --version`), or None if unavailable."""
    try:
        out = subprocess.run([code_bin, "--version"], capture_output=True, text=True, timeout=15)
        lines = (out.stdout or "").splitlines()
        return lines[1].strip() if len(lines) > 1 else None
    except Exception:
        return None


def seed(sandbox, code_bin="code"):
    """Seed global UI-state with no settings.json equivalent into the sandbox's globalStorage
    state.vscdb (created if absent). Idempotent. Returns the seeded keys.

      workbench.activity.showAccounts=false  — hide the Accounts entry (context-menu only; no setting).
      integrityService={dontShowPrompt, commit} — suppress the per-sandbox "installation appears
        corrupt" prompt, keyed to the installed commit so a real VS Code update re-checks. Only
        seeded when the commit is known (`code --version` available).
    """
    gdir = os.path.join(sandbox, "User", "globalStorage")
    os.makedirs(gdir, exist_ok=True)
    db = os.path.join(gdir, "state.vscdb")
    seeds = {"workbench.activity.showAccounts": "false"}
    commit = _commit(code_bin)
    if commit:
        seeds["integrityService"] = json.dumps({"dontShowPrompt": True, "commit": commit})
    c = sqlite3.connect(db)
    try:
        c.execute("CREATE TABLE IF NOT EXISTS ItemTable (key TEXT UNIQUE ON CONFLICT REPLACE, value BLOB)")
        for k, v in seeds.items():
            c.execute("INSERT OR REPLACE INTO ItemTable(key, value) VALUES(?, ?)", (k, v))
        c.commit()
    finally:
        c.close()
    return list(seeds)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] in (["-h"], ["--help"]):
        print("usage: python -m vsterm.state {reset|seed} <sandbox-user-data-dir>")
        return 0
    if len(argv) < 2:
        print("usage: python -m vsterm.state {reset|seed} <sandbox-user-data-dir>", file=sys.stderr)
        return 2
    op, sandbox = argv[0], argv[1]
    if op == "reset":
        deleted = reset(sandbox)  # also clears Backups/
        if os.path.isdir(os.path.join(sandbox, "User", "workspaceStorage")):
            print(f"reset-state: cleared layout keys ({deleted} row(s)); preserved other workspace state")
        else:
            print(f"reset-state: no workspaceStorage in {sandbox} (nothing to do)")
        return 0
    if op == "seed":
        print("seed-state: applied", seed(sandbox, os.environ.get("CODE") or "code"))
        return 0
    print(f"state: unknown op '{op}' (want reset|seed)", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
