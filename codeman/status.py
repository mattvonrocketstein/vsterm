"""Per-variant status: config state + sandbox/runtime facts. Pure-ish (does FS reads)."""
import os
import subprocess

from codeman import ops
from codeman.layout import label as layout_label


def sandbox_path(name):
    return os.path.expanduser(f"~/.vscode-terminal-{name}")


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


def collect(variant, root):
    """A flat status dict for one variant entry."""
    name = variant["name"]
    sb = sandbox_path(name)
    ws = os.path.join(root, variant.get("out", f"workspaces/{name}.code-workspace"))
    cwd = variant.get("cwd", "")
    return {
        "name": name,
        "state": "thawed" if ops.is_thawed(variant) else "frozen",
        "layout": layout_label(variant),
        "cwd": cwd,
        "cwd_exists": bool(cwd) and os.path.isdir(os.path.expanduser(cwd)),
        "workspace": variant.get("out"),
        "workspace_built": os.path.isfile(ws),
        "sandbox": sb,
        "sandbox_present": os.path.isdir(sb),
        "running": running_pid(sb),
        "seeded": os.path.exists(os.path.join(sb, ".codeman-seeded")),
        "size": human_size(sb),
        "automation": sorted((variant.get("automation") or {}).keys()),
    }
