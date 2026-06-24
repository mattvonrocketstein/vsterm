"""`vsterm version` — version + diagnostics for a managed sandbox.

The Python home of the old `bin/version-info`. Structured: `collect()` returns a dict, `render()`
prints the human-readable sections, and `--json` dumps the dict. Every probe is best-effort (a
missing tool or a not-yet-created sandbox yields `None`/`[]`, never an error), so the command is
safe to run anywhere. `vsterm --version` returns the same data as JSON.
"""
import json
import os
import platform as _platform
import shutil
import subprocess
import sys

from vsterm import paths


def _root():
    return str(paths.repo_root())


def _run(cmd, timeout=20):
    """Stripped stdout of a command, or None on any failure (missing binary, non-zero, timeout)."""
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return (out.stdout or "").strip() or None
    except Exception:
        return None


def _vsterm_version():
    """The running version — vsterm.__version__ (the source of truth), falling back to the installed
    dist metadata. Prefer __version__ so a fresh bump shows up without a reinstall (editable dev)."""
    try:
        from vsterm import __version__

        return __version__
    except Exception:
        try:
            from importlib.metadata import version

            return version("vsterm")
        except Exception:
            return None


def _code_binary(here):
    """The managed vsterm VS Code (`bin/managed-code path`) when set up, else $CODE / system code."""
    if os.environ.get("CODE"):
        return os.environ["CODE"]
    p = _run([os.path.join(here, "bin", "managed-code"), "path"])
    return p or shutil.which("code") or "code"


def _running(sandbox):
    """Is the sandbox's instance alive? (single-instance lock holds the main pid)."""
    try:
        pid = int(open(os.path.join(sandbox, "code.lock")).read().strip())
        os.kill(pid, 0)
        return True
    except Exception:
        return False


def _product(code_bin):
    """(path, {selected keys}) of the product.json near the code binary, or standard installs."""
    cands = []
    try:
        real = os.path.realpath(shutil.which(code_bin) or code_bin)
        cands.append(os.path.join(os.path.dirname(real), "..", "resources", "app", "product.json"))
    except Exception:
        pass
    cands += ["/usr/share/code/resources/app/product.json", "/usr/lib/code/product.json",
              "/opt/visual-studio-code/resources/app/product.json"]
    keep = ("nameLong", "version", "quality", "commit", "date", "electronVersion",
            "vscodeVersion", "serverApplicationName")
    for c in (os.path.normpath(x) for x in cands):
        if os.path.isfile(c):
            try:
                d = json.load(open(c))
                return c, {k: d[k] for k in keep if k in d}
            except Exception:
                return c, {}
    return None, {}


def _du(path):
    if not os.path.isdir(path):
        return None
    out = _run(["du", "-sh", path])
    return out.split()[0] if out else None


def collect(spec="base", here=None):
    """Gather version/diagnostic data for `spec`'s sandbox as a plain (JSON-serializable) dict."""
    here = here or _root()
    sandbox = os.path.join(os.path.expanduser("~"), f".vsterm.{spec}")
    extdir = str(paths.extensions_dir())  # shared install now lives under ~/.vsterm (not the repo)
    code_bin = _code_binary(here)

    pj_path, product = _product(code_bin)
    # Don't pass --user-data-dir for --version/--list-extensions: VS Code CREATES the udd, and a
    # diagnostic query must not materialize the sandbox. (--list-extensions reads --extensions-dir.)
    code_version = _run([code_bin, "--version"])
    exts = _run([code_bin, "--extensions-dir", extdir, "--list-extensions", "--show-versions"])
    running = _running(sandbox)

    runtime = None
    if running:  # --status needs the LIVE instance (sandbox already exists); would else spawn a GUI
        st = _run([code_bin, "--user-data-dir", sandbox, "--extensions-dir", extdir, "--status"], 25)
        if st:
            keys = ("Version:", "OS Version", "CPUs", "Memory", "GPU", "Screen", "Process Args", "Workspace")
            runtime = [ln.strip() for ln in st.splitlines() if any(k in ln for k in keys)][:30]

    declared = []
    txt = os.path.join(here, "extensions.txt")
    if os.path.isfile(txt):
        declared = [s for s in (ln.split("#", 1)[0].strip() for ln in open(txt)) if s]

    glibc = _run(["ldd", "--version"])
    glibc = glibc.splitlines()[0].split()[-1] if glibc else None
    distro = None
    if os.path.isfile("/etc/os-release"):
        for ln in open("/etc/os-release"):
            if ln.startswith("PRETTY_NAME="):
                distro = ln.split("=", 1)[1].strip().strip('"')

    cpu, cpus = None, None
    ls = _run(["lscpu"])
    for ln in (ls.splitlines() if ls else []):
        if ln.startswith("Model name:"):
            cpu = ln.split(":", 1)[1].strip()
        elif ln.startswith("CPU(s):") and cpus is None:
            cpus = ln.split(":", 1)[1].strip()
    fr = _run(["free", "-h"])
    mem = None
    if fr and len(fr.splitlines()) >= 2:
        parts = fr.splitlines()[1].split()  # "Mem:  31Gi  ..."
        mem = parts[1] if len(parts) > 1 else None

    return {
        "vsterm_version": _vsterm_version(),
        "spec": spec,
        "sandbox": sandbox,
        "sandbox_exists": os.path.isdir(sandbox),
        "running": running,
        "extensions_dir": extdir,
        "code_binary": code_bin if (shutil.which(code_bin) or os.path.exists(code_bin)) else None,
        "vscode_version": code_version.splitlines() if code_version else None,
        "product_json": pj_path,
        "product": product,
        "runtime_status": runtime,
        "platform": {
            "system": _platform.platform(),
            "arch": _platform.machine(),
            "distro": distro,
            "glibc": glibc,
            "session_type": os.environ.get("XDG_SESSION_TYPE"),
            "display": os.environ.get("DISPLAY"),
            "wayland": os.environ.get("WAYLAND_DISPLAY"),
        },
        "hardware": {"cpu": cpu, "cpus": cpus, "memory": mem},
        "extensions_installed": exts.splitlines() if exts else [],
        "extensions_declared": declared,
        "sizes": {"sandbox": _du(sandbox), "extensions": _du(extdir)},
    }


def render(data):
    """The human-readable sectioned dump (mirrors the old bin/version-info layout)."""
    out = []

    def sec(t):
        out.append(f"\n=== {t} ===")

    sec("Instance")
    out += [
        f"vsterm        : {data.get('vsterm_version') or '?'}",
        f"spec          : {data['spec']}",
        f"sandbox (udd) : {data['sandbox']}" + ("" if data["sandbox_exists"] else "  (not created yet)"),
        f"extensions-dir: {data['extensions_dir']}  (shared)",
        f"code binary   : {data['code_binary'] or 'NOT FOUND'}",
        f"running       : {data['running']}",
    ]
    sec("VS Code (code --version)")
    out += ["  " + ln for ln in (data.get("vscode_version") or ["(code --version failed)"])]
    sec("Product details (product.json)")
    out.append(f"  product.json : {data.get('product_json') or '(not found)'}")
    out += [f"  {k:18}: {v}" for k, v in (data.get("product") or {}).items()]
    if data.get("runtime_status"):
        sec("Runtime (code --status)")
        out += ["  " + ln for ln in data["runtime_status"]]
    sec("Platform")
    p = data["platform"]
    out.append(f"  system  : {p['system']}")
    out.append(f"  arch    : {p['arch']}")
    if p.get("distro"):
        out.append(f"  distro  : {p['distro']}")
    if p.get("glibc"):
        out.append(f"  glibc   : {p['glibc']}")
    out.append(f"  session : type={p.get('session_type')}  DISPLAY={p.get('display')}  WAYLAND={p.get('wayland')}")
    sec("Hardware")
    h = data["hardware"]
    for label, key in (("cpu", "cpu"), ("cpus", "cpus"), ("memory", "memory")):
        if h.get(key):
            out.append(f"  {label:7}: {h[key]}")
    sec("Installed extensions (--show-versions, isolated set)")
    ei = data["extensions_installed"]
    out += (["  " + e for e in ei] + [f"  ---- count: {len(ei)}"]) if ei else ["  (none installed)"]
    sec("Declared extensions (extensions.txt)")
    ed = data["extensions_declared"]
    out += ["  " + e for e in ed] if ed else ["  (none declared)"]
    sec("Sizes")
    sz = data["sizes"]
    out.append(f"  sandbox    : {sz['sandbox'] or '(not created yet)'}")
    out.append(f"  extensions : {sz['extensions'] or '?'}")
    return "\n".join(out)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    as_json = False
    spec = None
    for a in argv:
        if a in ("--json", "-j"):
            as_json = True
        elif a in ("-h", "--help"):
            print("usage: vsterm version [spec] [--json]   (default spec: base)")
            return 0
        elif not a.startswith("-"):
            spec = a
    data = collect(spec or "base")
    print(json.dumps(data, indent=2) if as_json else render(data))
    return 0


if __name__ == "__main__":
    sys.exit(main())
