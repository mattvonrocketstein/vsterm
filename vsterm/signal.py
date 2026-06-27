"""Send a SIGNAL to a running spec (or all running specs) via the vsterm-automation extension's URI
handler — a generic "poke a live window from outside" channel. Wrapped by bin/signal.

Usage:
  signal <spec> <name> [k=v ...]   -> one spec's window
  signal --all <name> [k=v ...]    -> every running managed sandbox

Examples:
  signal myspec reload-css                       # re-patch User/vsterm.css + reload window
  signal --all  reload-css                       # ...for every running spec
  signal myspec command id=workbench.action.reloadWindow
  signal myspec command id=vsterm.focusTerminal arg=robot

The signal NAME is the URI path; k=v pairs become the query string. Routing is by --user-data-dir,
so the deep link reaches exactly that spec's instance. Signals are defined in extension/extension.js
(the `signals` registry). A window must be running (the extension activates on startup / onUri) for
the poke to land. Sandbox-path resolution + liveness are shared with vsterm.paths (no bash re-derive).
"""
import subprocess
import sys
from urllib.parse import quote

from vsterm import managed_code, paths
from vsterm.console import console

AUTHORITY = "vsterm.vsterm-automation"  # publisher.name — routes the URI to our extension


def _say(style, msg):
    console.print(msg, style=style, markup=False, highlight=False)


def build_uri(name, kvs):
    """vscode://<authority>/<name>?k=v&k=v from a signal name + k=v args (values urlencoded)."""
    uri = f"vscode://{AUTHORITY}/{name}"
    sep = "?"
    for kv in kvs:
        if "=" not in kv:
            raise ValueError(f"signal: bad arg '{kv}' (want k=v)")
        k, v = kv.split("=", 1)
        uri += f"{sep}{k}={quote(v, safe='')}"
        sep = "&"
    return uri


def poke(name, uri, code):
    """Fire the deep link at one sandbox. No-op (warn) if nothing is running there — --open-url on a
    dead data-dir would spawn a NEW instance, so we gate on a live code.lock first. Returns True if poked."""
    sb = paths.sandbox(name)
    if not paths._sandbox_running(sb):
        _say("warn", f"signal: '{name}' not running — skipping")
        return False
    subprocess.run([code, f"--user-data-dir={sb}", "--open-url", uri],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    _say("good", f"signal: '{name}' <- {uri}")
    return True


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip().split("\n\n")[1])  # the Usage block
        return 0
    code = managed_code.code_path()
    if not code:
        _say("bad", "signal: managed VS Code not set up — run `vsterm bootstrap code`")
        return 1

    if argv[0] == "--all":
        if len(argv) < 2:
            _say("bad", "usage: signal --all <name> [k=v ...]")
            return 2
        name, kvs = argv[1], argv[2:]
        try:
            uri = build_uri(name, kvs)
        except ValueError as e:
            _say("bad", str(e))
            return 2
        results = [poke(n, uri, code) for n, _ in paths.sandboxes()]  # poke EVERY running spec
        if not any(results):
            _say("warn", "signal: no running specs")
            return 1
        return 0

    if len(argv) < 2:
        _say("bad", "usage: signal <spec> <name> [k=v ...]")
        return 2
    spec, name, kvs = argv[0], argv[1], argv[2:]
    try:
        uri = build_uri(name, kvs)
    except ValueError as e:
        _say("bad", str(e))
        return 2
    return 0 if poke(spec, uri, code) else 1


if __name__ == "__main__":
    sys.exit(main())
