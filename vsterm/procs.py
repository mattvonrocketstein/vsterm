"""Process/cgroup toolkit — anchor a launched sandbox so its whole process subtree can be reaped.

When possible, `bin/launch` runs `code` inside its own **transient systemd `--user` scope** (a
cgroup). Why a cgroup and not a process group / session: a child can `setsid`/`disown` to escape a
pgroup or session (the same trick a detached process-compose server uses on purpose), but it CANNOT
leave the cgroup. So "everything this sandbox spawned" — terminals, their shells, and any
backgrounded/disowned jobs — is exactly the scope's cgroup, even after the main `code` process dies
ungracefully (SIGKILL/crash). Tearing the scope down is one atomic, scoped operation that can't
reach anything outside the sandbox's slice.

Where a cgroup isn't available (macOS, non-systemd Linux, no cgroup-v2) we fall back to the reliable
post-mortem signal — `code`'s own child processes carry `--user-data-dir=<sandbox>` in their cmdline
— plus a pgroup/tree reap that mirrors `bin/reap-tree`.

A small JSON sidecar per launch (`~/.vsterm/launches/<name>.json`) records which anchor was used so
`vsterm.stop` (reap on stop) and `vsterm.doctor` (detect/reap leaks) can act after the window is gone.
"""
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

from vsterm import paths


# --- cgroup (transient systemd --user scope) anchor --------------------------------------
def scope_unit(name):
    """The transient scope unit a launch of spec `name` runs in."""
    return f"vsterm-{name}.scope"


def _systemctl(*args, **kw):
    kw.setdefault("capture_output", True)
    kw.setdefault("text", True)
    return subprocess.run(["systemctl", "--user", *args], **kw)


def can_scope():
    """Can we anchor a launch in its own cgroup? Needs `systemd-run`, a unified cgroup-v2 hierarchy,
    and a reachable per-user systemd manager."""
    if not shutil.which("systemd-run"):
        return False
    if not os.path.exists("/sys/fs/cgroup/cgroup.controllers"):  # cgroup-v2 unified
        return False
    try:
        return _systemctl("show-environment", timeout=5).returncode == 0
    except Exception:
        return False


def scope_active(name):
    """True while the spec's scope still has processes (it stays active until the cgroup empties — so
    this is True even if only a disowned background job survives the main `code`)."""
    try:
        return _systemctl("is-active", scope_unit(name), timeout=5).stdout.strip() == "active"
    except Exception:
        return False


def scope_procs(name):
    """PIDs currently in the spec's scope cgroup (best-effort; [] if none/unavailable)."""
    try:
        cg = _systemctl("show", "-p", "ControlGroup", "--value", scope_unit(name), timeout=5).stdout.strip()
        if not cg:
            return []
        procs = Path("/sys/fs/cgroup") / cg.lstrip("/") / "cgroup.procs"
        return [int(x) for x in procs.read_text().split()]
    except Exception:
        return []


def kill_scope(name):
    """Atomically tear down the spec's scope (systemd SIGTERM→SIGKILL of the whole cgroup), then clear
    a leftover/failed unit so a relaunch can reuse the name. No-op if the scope isn't there."""
    try:
        _systemctl("stop", scope_unit(name), timeout=30)
    except Exception:
        pass
    try:
        _systemctl("reset-failed", scope_unit(name), timeout=5)
    except Exception:
        pass


# --- fallback signals + reaper (no cgroup) -----------------------------------------------
def code_procs_for(sandbox):
    """PIDs of `code` processes tagged with this sandbox's --user-data-dir. The trailing space stops a
    prefix (…/qa) from matching …/qa2. The reliable post-mortem signal when there's no cgroup anchor."""
    pat = f"--user-data-dir={sandbox} "
    try:
        out = subprocess.run(["pgrep", "-f", "--", pat], capture_output=True, text=True).stdout
    except FileNotFoundError:
        return []
    return [int(x) for x in out.split()]


def descendants(pid):
    """All descendant PIDs of `pid`, recursively (depth-first), via `pgrep -P`."""
    try:
        kids = subprocess.run(["pgrep", "-P", str(pid)], capture_output=True, text=True).stdout.split()
    except FileNotFoundError:
        return []
    out = []
    for k in kids:
        out.append(int(k))
        out += descendants(int(k))
    return out


def _alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except Exception:
        return False


def _signal_set(pids, sig):
    for p in pids:
        try:
            os.kill(p, sig)
        except OSError:
            pass
        try:
            os.killpg(p, sig)  # also the pid's process GROUP — catches a manager's child stack
        except OSError:
            pass


def reap_code_procs(sandbox, grace=2.0):
    """SIGTERM every `code` process tagged with `sandbox` (+ their descendants and process groups),
    wait, then SIGKILL survivors. The no-cgroup fallback teardown. Returns how many PIDs were hit."""
    pids = set(code_procs_for(sandbox))
    pids |= {d for p in list(pids) for d in descendants(p)}
    pids = sorted(pids)
    if not pids:
        return 0
    _signal_set(pids, signal.SIGTERM)
    time.sleep(grace)
    _signal_set(pids, signal.SIGKILL)
    return len(pids)


def zombies():
    """(pid, ppid, comm) for every defunct (state Z) process. Zombies can't be killed — only the
    parent reaping them (or dying) clears them — so callers report, they don't signal."""
    try:
        out = subprocess.run(["ps", "-eo", "pid=,ppid=,stat=,comm="], capture_output=True, text=True).stdout
    except FileNotFoundError:
        return []
    z = []
    for line in out.splitlines():
        parts = line.split(None, 3)
        if len(parts) < 4:
            continue
        pid, ppid, stat, comm = parts
        if "Z" in stat:
            try:
                z.append((int(pid), int(ppid), comm))
            except ValueError:
                pass
    return z


# --- launch sidecars ---------------------------------------------------------------------
def record_launch(name, sandbox, workspace="", anchor="pgroup", focus_pid=None):
    """Write the launch record so stop/doctor can reap this sandbox's tree once the window is gone."""
    paths.ensure(paths.launches_dir())
    rec = {"name": name, "sandbox": str(sandbox), "workspace": str(workspace),
           "anchor": anchor, "started": int(time.time())}
    if anchor == "scope":
        rec["scope_unit"] = scope_unit(name)
    if focus_pid:
        rec["focus_pid"] = int(focus_pid)
    paths.launch_sidecar(name).write_text(json.dumps(rec))
    return rec


def read_launch(name):
    try:
        return json.loads(paths.launch_sidecar(name).read_text())
    except Exception:
        return None


def iter_launches():
    d = paths.launches_dir()
    if not d.is_dir():
        return []
    recs = []
    for f in sorted(d.glob("*.json")):
        try:
            recs.append(json.loads(f.read_text()))
        except Exception:
            continue
    return recs


def clear_launch(name):
    try:
        paths.launch_sidecar(name).unlink()
    except OSError:
        pass


def launch_has_survivors(rec):
    """Does a launch record (whose main `code` is assumed gone) still have live processes? — i.e. is
    it a leak? Scope: the cgroup is non-empty. Fallback: tagged `code` procs or the focus helper live."""
    name, sb = rec.get("name"), rec.get("sandbox", "")
    if rec.get("anchor") == "scope" and name and scope_active(name):
        return True
    if sb and code_procs_for(sb):
        return True
    fp = rec.get("focus_pid")
    return bool(fp and _alive(fp))


def reap_launch(rec):
    """Tear down everything a launch left behind (scope, or fallback tagged-`code` tree, plus a leaked
    focus-on-hover helper). Safe to call when the main is still up only via stop's ladder; doctor calls
    it only for dead-main records. Returns a best-effort count of things acted on."""
    name, sb = rec.get("name"), rec.get("sandbox", "")
    n = 0
    if rec.get("anchor") == "scope" and name and scope_active(name):
        kill_scope(name)
        n += 1
    if sb:
        n += reap_code_procs(sb)
    fp = rec.get("focus_pid")
    if fp and _alive(fp):
        try:
            os.kill(int(fp), signal.SIGTERM)
            n += 1
        except OSError:
            pass
    return n


# --- CLI (called by bin/launch — keeps the sidecar format in one place) ------------------
def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    op = argv[0] if argv else ""
    if op == "can-scope":
        return 0 if can_scope() else 1
    if op == "record-launch":
        import argparse

        ap = argparse.ArgumentParser(prog="vsterm.procs record-launch")
        ap.add_argument("name")
        ap.add_argument("--sandbox", required=True)
        ap.add_argument("--workspace", default="")
        ap.add_argument("--anchor", default="pgroup", choices=["scope", "pgroup"])
        ap.add_argument("--focus-pid", type=int, default=None)
        a = ap.parse_args(argv[1:])
        record_launch(a.name, a.sandbox, a.workspace, a.anchor, a.focus_pid)
        return 0
    print("usage: python -m vsterm.procs {can-scope | record-launch <name> --sandbox … "
          "[--workspace …] [--anchor scope|pgroup] [--focus-pid N]}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
