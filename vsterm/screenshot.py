"""`vsterm screenshot <name> [outfile]` (alias: cap) — capture a running spec's window to a PNG.

The window is identified by the spec's `--user-data-dir` read from each candidate's /proc cmdline, so
it can NEVER grab the wrong app — not your editor, not another spec, not a utility window. An instance
owns several X windows; only the editor window carries a "… (Workspace)" title, so we prefer that one.
Needs `xdotool` + ImageMagick's `import` (X11 only). The Python home of bin/screenshot.
"""
import os
import shutil
import subprocess
import sys
import time

from vsterm import paths
from vsterm.console import console


def _say(style, msg):
    console.print(msg, style=style, markup=False, highlight=False)


def _run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def _select_window(udd, candidates):
    """From [(wid, cmdline, title)] pick the spec's window: it must carry `--user-data-dir=<udd>` as a
    whole space-delimited token (the trailing space keeps `.vsterm.r2` from matching `.vsterm.r2x`);
    among matches, prefer the titled "(Workspace)" editor window, else the first match."""
    marker = f" --user-data-dir={udd} "
    fallback = None
    for wid, cmdline, title in candidates:
        # Electron rewrites argv into one space-joined string (no NULs), so a space-token match works
        # whether /proc/<pid>/cmdline is NUL- or space-separated.
        if marker not in f" {cmdline} ":
            continue
        if title.endswith("(Workspace)"):
            return wid
        fallback = fallback or wid
    return fallback


def capture(name, out=None):
    out = out or str(paths.scratch_dir() / f"{name}.png")  # ~/.vsterm/scratch — out of the repo tree
    os.environ.setdefault("DISPLAY", ":0")
    for tool, what in (("xdotool", "xdotool"), ("import", "ImageMagick's `import`")):
        if shutil.which(tool) is None:
            return _say("bad", f"screenshot: {what} not installed (X11 only)") or 1
    udd = str(paths.sandbox(name))
    if not os.path.isdir(udd):
        return _say("bad", f"screenshot: no sandbox for '{name}' (is it a vsterm spec? is it running?)") or 1

    cands = []
    for w in (_run(["xdotool", "search", "--class", "code"]).stdout or "").split():
        pid = _run(["xdotool", "getwindowpid", w]).stdout.strip()
        if not pid:
            continue
        try:
            cmdline = open(f"/proc/{pid}/cmdline").read().replace("\0", " ")
        except OSError:
            continue
        title = _run(["xdotool", "getwindowname", w]).stdout.strip()
        cands.append((w, cmdline, title))
    wid = _select_window(udd, cands)
    if not wid:
        return _say("bad", f"screenshot: no running vsterm window for '{name}'") or 1

    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    _run(["xdotool", "windowactivate", "--sync", wid])
    time.sleep(0.4)  # let the compositor finish raising/repainting before the grab
    r = _run(["import", "-window", wid, out])
    if r.returncode != 0:
        return _say("bad", f"screenshot: capture failed — {(r.stderr or '').strip()}") or r.returncode
    _say("good", f"screenshot: wrote {out}")
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] in (["-h"], ["--help"]):
        print("usage: vsterm screenshot <name> [outfile]   (alias: cap)")
        return 0
    if not argv:
        print("usage: vsterm screenshot <name> [outfile]", file=sys.stderr)
        return 2
    return capture(argv[0], argv[1] if len(argv) > 1 else None)


if __name__ == "__main__":
    sys.exit(main())
