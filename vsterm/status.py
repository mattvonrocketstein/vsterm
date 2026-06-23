"""Per-spec status: config state + sandbox/runtime facts. Pure-ish (does FS reads)."""
import os
import subprocess

from vsterm import ops
from vsterm.config import expand_cwd
from vsterm.layout import label as layout_label


def sandbox_path(name):
    return os.path.expanduser(f"~/.vsterm.{name}")


def running_pid(sandbox):
    try:
        pid = int(open(os.path.join(sandbox, "code.lock")).read().strip())
        os.kill(pid, 0)
        return pid
    except Exception:
        return None


def human_size(path):
    if not os.path.isdir(path):
        return None
    try:
        r = subprocess.run(["du", "-sh", path], capture_output=True, text=True, timeout=15)
        if r.returncode == 0:
            return r.stdout.split()[0]
    except Exception:
        pass
    return "?"


def collect(spec, root):
    """A flat status dict for one spec entry."""
    name = spec["name"]
    sb = sandbox_path(name)
    ws = os.path.join(root, spec.get("out", f"workspaces/{name}.code-workspace"))
    cwd = spec.get("cwd", "")
    return {
        "name": name,
        "state": "thawed" if ops.is_thawed(spec) else "frozen",
        "layout": layout_label(spec),
        "cwd": cwd,  # displayed as authored (portable form); resolved for the existence check
        "cwd_exists": bool(cwd) and os.path.isdir(expand_cwd(cwd)),
        "workspace": spec.get("out"),
        "workspace_built": os.path.isfile(ws),
        "sandbox": sb,
        "sandbox_present": os.path.isdir(sb),
        "running": running_pid(sb),
        "seeded": os.path.exists(os.path.join(sb, ".vsterm-seeded")),
        "size": human_size(sb),
        "automation": sorted((spec.get("automation") or {}).keys()),
    }
