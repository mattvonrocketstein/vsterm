"""`vsterm pc` — process-compose as a vsterm-managed, lifecycle-owned service.

A *project* is any directory with a `process-compose.yaml`/`.yml`. vsterm runs ONE detached,
headless, unix-socket process-compose SERVER per project under `~/.vsterm/pc/`, keyed by the project
dir. Benefits over the old per-terminal `process-compose --no-server up`:
  * it SURVIVES editor reloads/relaunches (you re-attach the TUI — the stack never churns),
  * UDS means NO TCP-port (:8080) collision between projects, and
  * it's remotely controllable: a clean `process-compose down` tears down the whole supervised tree
    (process-compose owns its children) → no orphans.

Driven purely by cwd + the yaml file — no spec config required. The server's address is DERIVED from
the project dir, so any terminal anywhere inside the project hits the same server. `vsterm pc up`
(run manually, by the `automation` tab convention, or a spec's automation map) finds the yaml by
walking up from cwd, ensures the server, and attaches the TUI.
"""
import hashlib
import json
import os
import shutil
import socket as _socket
import subprocess
import sys
import time

from vsterm import paths
from vsterm.console import console

_YAML = ("process-compose.yaml", "process-compose.yml")


def _say(style, msg):
    console.print(msg, style=style, markup=False, highlight=False)


def pc_bin():
    """Resolve the process-compose binary (PATH, else the bootstrap install dir ~/.local/bin)."""
    return shutil.which("process-compose") or os.path.expanduser("~/.local/bin/process-compose")


def project_dir(start=None):
    """Walk UP from `start` (or cwd) to the nearest dir holding a process-compose.{yaml,yml}, else None
    — so `vsterm pc` works from any subdirectory of the project."""
    if not start:
        start = os.getcwd()
    d = os.path.realpath(os.path.expanduser(start))
    while True:
        if any(os.path.isfile(os.path.join(d, y)) for y in _YAML):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _key(project):
    return hashlib.sha1(os.path.realpath(project).encode()).hexdigest()[:12]


def socket_path(project):
    return str(paths.pc_dir() / f"{_key(project)}.sock")


def _sidecar(project):
    return paths.pc_dir() / f"{_key(project)}.json"


def running(project):
    """Is the project's server alive? Connect to its UDS — a listener means up; a stale socket file
    (server gone) refuses the connect. No process-compose subcommand needed."""
    sock = socket_path(project)
    if not os.path.exists(sock):
        return False
    try:
        s = _socket.socket(_socket.AF_UNIX, _socket.SOCK_STREAM)
        s.settimeout(1)
        s.connect(sock)
        s.close()
        return True
    except OSError:
        return False


def up(project=None, attach=True):
    """Ensure the project's detached server is running (idempotent), then attach the TUI here."""
    project = project_dir(project)  # an explicit arg is a START dir — resolve up to the real project
    if not project:
        _say("warn", "vsterm pc: no process-compose.yaml found here or above — nothing to start")
        return 0
    sock = socket_path(project)
    if not running(project):
        paths.ensure(paths.pc_dir())
        log = open(paths.pc_dir() / f"{_key(project)}.log", "ab")
        # detached, headless, UDS server in its own session — survives THIS terminal/window.
        subprocess.Popen([pc_bin(), "up", "-D", "-U", "-u", sock], cwd=project,
                         stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
        _sidecar(project).write_text(json.dumps({"dir": project, "socket": sock}))
        for _ in range(50):  # wait (≤5s) for the socket to come up so attach doesn't race the server
            if running(project):
                break
            time.sleep(0.1)
    if not attach:
        _say("good", f"vsterm pc: server up for {project}")
        return 0
    os.execvp(pc_bin(), [pc_bin(), "attach", "-U", "-u", sock])  # the terminal becomes the TUI


def attach(project=None):
    project = project_dir(project)
    if not project or not running(project):
        _say("warn", "vsterm pc: no running server here — start one with `vsterm pc up`")
        return 1
    os.execvp(pc_bin(), [pc_bin(), "attach", "-U", "-u", socket_path(project)])


def down(project=None):
    """Graceful teardown of the project's whole stack, then clean up its socket/sidecar."""
    project = project_dir(project)
    if not project:
        return 0
    sock = socket_path(project)
    if running(project):
        subprocess.run([pc_bin(), "down", "-U", "-u", sock], capture_output=True, text=True, timeout=30)
    log = str(paths.pc_dir() / f"{_key(project)}.log")
    for p in (sock, str(_sidecar(project)), log):  # also drop the log so it can't outlive its sidecar
        try:
            os.remove(p)
        except OSError:
            pass
    _say("good", f"vsterm pc: stopped {project}")
    return 0


def list_servers():
    pcd = paths.pc_dir()
    sidecars = sorted(pcd.glob("*.json")) if pcd.is_dir() else []
    if not sidecars:
        _say("muted", "vsterm pc: no managed servers")
        return 0
    for sc in sidecars:
        try:
            d = json.loads(sc.read_text()).get("dir", "?")
        except Exception:
            continue
        alive = os.path.isdir(d) and running(d)
        console.print(f"  {'running' if alive else 'stopped'}  {d}",
                      style="good" if alive else "muted", markup=False, highlight=False)
    return 0


def status(project=None):
    project = project_dir(project)
    if not project or not running(project):
        _say("warn", "vsterm pc: no running server here")
        return 1
    return subprocess.call([pc_bin(), "process", "list", "-U", "-u", socket_path(project)])


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    op = argv[0] if argv else "up"
    if op in ("-h", "--help"):
        print("usage: vsterm pc {up|attach|down|list|status} [dir]")
        return 0
    where = next((a for a in argv[1:] if not a.startswith("-")), None)
    if op == "up":
        return up(where)
    if op == "attach":
        return attach(where)
    if op == "down":
        return down(where)
    if op in ("list", "ls"):
        return list_servers()
    if op in ("status", "ps"):
        return status(where)
    _say("bad", f"vsterm pc: unknown op '{op}' (up | attach | down | list | status)")
    return 2


if __name__ == "__main__":
    sys.exit(main())
