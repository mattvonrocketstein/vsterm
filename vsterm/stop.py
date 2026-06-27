"""Stop a spec's sandbox instance — clean, since each spec is a SEPARATE VS Code instance (killing
its main process leaves no "window terminated" dialog). Wrapped by bin/stop.

Kill mode (default SOFT — never loses state):
  soft  SIGTERM the MAIN process only (from code.lock), then wait for a clean exit (≤15s) before any
        SIGKILL — lets VS Code FLUSH its window/editor state to disk. Signalling the renderer/helpers
        directly aborts that save, which is why a soft stop must NOT blanket-kill. The safe default.
  hard  SIGTERM all matching pids, 1s, then SIGKILL — fast; for callers about to DELETE the sandbox
        (destroy/remove), where flushing state would just be wasted I/O.

Sandbox-path resolution (incl. the legacy `~/.vsterm.<name>` fallback and $VSTERM_HOME) is shared with
the rest of vsterm via vsterm.paths — no bash re-derivation. Never matches the legacy bare `~/.vsterm`
or other editors: the pgrep pattern is the exact `--user-data-dir=<sandbox> ` (note the trailing space).
"""
import os
import signal as _signal
import subprocess
import sys
import time
from pathlib import Path

from vsterm import paths

WAIT_TICKS = 30  # soft: 30 × 0.5s = 15s for a clean flush+exit before SIGKILL


def _pids_for(sandbox):
    """PIDs of code processes tagged with this sandbox's --user-data-dir. The trailing space in the
    pattern stops a prefix (e.g. `…/sandboxes/qa`) from matching `…/sandboxes/qa2`."""
    pat = f"--user-data-dir={sandbox} "
    try:
        out = subprocess.run(["pgrep", "-f", "--", pat], capture_output=True, text=True).stdout
    except FileNotFoundError:
        return []
    return [int(x) for x in out.split()]


def _main_pid(sandbox):
    try:
        return int((Path(sandbox) / "code.lock").read_text().strip())
    except Exception:
        return None


def _kill(pid, sig):
    try:
        os.kill(pid, sig)
    except OSError:
        pass


def _reap_leftovers(name):
    """After `code` is down, reap whatever it left behind — the launch's cgroup scope (atomic, catches
    backgrounded/disowned jobs), or the fallback tagged-`code` tree + a leaked focus-on-hover helper —
    then drop the launch record. A no-op when there's no record (so a never-launched/already-clean
    sandbox costs nothing). Best-effort: never let cleanup break `stop`."""
    try:
        from vsterm import procs

        rec = procs.read_launch(name)
        if not rec:
            return
        procs.reap_launch(rec)
        procs.clear_launch(name)
    except Exception:
        pass


def stop_one(name, mode="soft"):
    """Stop the sandbox for `name`. Returns True if it killed a live `code`, False if none was running
    (either way it reaps any leftover process tree and clears the launch record)."""
    sb = paths.sandbox(name)  # new location, with legacy fallback — shared resolver
    pids = _pids_for(sb)
    if not pids:
        _reap_leftovers(name)  # `code` already gone, but a scope/orphan may still be alive
        return False
    print(f"stop: {name} ({mode} kill) — {' '.join(str(p) for p in pids)}")
    clean = False
    if mode == "soft":
        main = _main_pid(sb)
        for p in ([main] if main else pids):  # main orchestrates a clean shutdown + state flush
            _kill(p, _signal.SIGTERM)
        for _ in range(WAIT_TICKS):
            if not _pids_for(sb):
                clean = True
                break
            time.sleep(0.5)
    else:
        for p in pids:
            _kill(p, _signal.SIGTERM)
        time.sleep(1)
    if not clean:
        for p in _pids_for(sb):  # whatever survived the (soft wait | hard 1s) gets SIGKILL
            _kill(p, _signal.SIGKILL)
    _reap_leftovers(name)  # then sweep the rest of the tree (scope orphans, focus helper) + clear record
    return True


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    mode = "soft"
    rest = []
    for a in argv:
        if a == "--soft":
            mode = "soft"
        elif a == "--hard":
            mode = "hard"
        else:
            rest.append(a)
    name = rest[0] if rest else None
    killed = False
    if name:
        killed = stop_one(name, mode)
        if not killed:
            print(f"stop: nothing running for '{name}'")
    else:
        for n, _ in paths.sandboxes():  # all managed sandboxes (new + not-yet-migrated legacy)
            if stop_one(n, mode):
                killed = True
        if not killed:
            print("stop: nothing running for 'all managed'")
    if killed:
        print("stop: done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
