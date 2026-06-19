"""Inspect a sandbox's VS Code logs — a known-good tool for the log-hunting we kept
redoing by hand.

  codeman-logs [variant] [--grep REGEX] [-n N]
  (or: python3 -m codeman.logs ... / make logs/<variant>)

Default: show the newest log session, tail the key logs (main, renderer, exthost,
tasks), and list all log files. With --grep: search REGEX across every *.log.
"""
import argparse
import glob
import os
import re
import sys

KEY_LOGS = [
    "main.log",
    "window1/renderer.log",
    "window1/exthost/exthost.log",
]


def newest_log_dir(variant):
    sandbox = os.path.expanduser(f"~/.vscode-terminal-{variant}")
    sessions = sorted(glob.glob(os.path.join(sandbox, "logs", "*")), reverse=True)
    return sandbox, (sessions[0] if sessions else None)


def _read_lines(path):
    try:
        with open(path, errors="replace") as f:
            return f.read().splitlines()
    except OSError:
        return []


def main(argv=None):
    ap = argparse.ArgumentParser(prog="codeman-logs", description=__doc__)
    ap.add_argument("variant", nargs="?", default="base", help="variant name (default: base)")
    ap.add_argument("--grep", metavar="REGEX", help="search this regex across all *.log files")
    ap.add_argument("-n", "--lines", type=int, default=20, help="tail N lines of key logs (default 20)")
    args = ap.parse_args(argv)

    sandbox, logdir = newest_log_dir(args.variant)
    if not os.path.isdir(sandbox):
        print(f"codeman-logs: no sandbox at {sandbox}", file=sys.stderr)
        return 1
    if not logdir:
        print(f"codeman-logs: no logs yet under {sandbox}/logs", file=sys.stderr)
        return 1

    print(f"# variant: {args.variant}")
    print(f"# sandbox: {sandbox}")
    print(f"# session: {logdir}\n")

    files = sorted(glob.glob(os.path.join(logdir, "**", "*.log"), recursive=True))

    if args.grep:
        pat = re.compile(args.grep)
        any_hit = False
        for f in files:
            hits = [ln for ln in _read_lines(f) if pat.search(ln)]
            if hits:
                any_hit = True
                print(f"== {os.path.relpath(f, logdir)} ==")
                print("\n".join(hits))
                print()
        if not any_hit:
            print(f"(no matches for /{args.grep}/)")
        return 0

    for key in KEY_LOGS:
        f = os.path.join(logdir, key)
        if os.path.exists(f):
            print(f"== {key} (last {args.lines}) ==")
            print("\n".join(_read_lines(f)[-args.lines:]))
            print()

    print("# all log files this session:")
    for f in files:
        print("  ", os.path.relpath(f, logdir))
    return 0


if __name__ == "__main__":
    sys.exit(main())
