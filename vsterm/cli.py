"""`vsterm` — the operator CLI, mirroring the `make` entrypoints.

A thin, predictable dispatcher over the same machinery `make` drives: the operator
vocabulary (create/copy/move/thaw/remove, launch/snap/freeze, stop/clean/destroy/reseed,
list/stat/info/logs/screenshot, signal) maps 1:1 onto the bin/* scripts. Where a thing
isn't (yet) pure Python we just shell out — to the bin/* script directly, or, as an escape
hatch, to a raw Makefile target via `vsterm make <target…>`.

The grouping in `vsterm help` deliberately mirrors `make help` / `make list` so the two
front-ends read the same. Spec mutations chain a quiet `build-specs` afterwards, exactly
like the Makefile's `… && build-specs -q`.
"""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from vsterm import paths
from vsterm.console import console


# Installed (non-editable) build: materialize the bundled seed into ~/.vsterm/runtime so the bash
# tools have a writable working tree. No-op for a dev/editable checkout. Cheap when up to date
# (a version-stamp check), so it's safe at import.
paths.ensure_runtime()
ROOT = paths.repo_root()  # the working tree (bin/, Makefile, specs/) — see vsterm.paths
BIN = ROOT / "bin"
PY = sys.executable or "python3"  # the interpreter running us — has the `vsterm` package importable


# --- process helpers --------------------------------------------------------------------
def _run(cmd):
    """Run a child in the working tree. Thread the resolved root and OUR interpreter to the bash
    tools so an installed copy uses the right `python` (the one with `vsterm`), not a bare python3."""
    env = {**os.environ, "PYTHONPATH": str(ROOT), "VSTERM_ROOT": str(ROOT), "VSTERM_PYTHON": PY}
    return subprocess.call([str(c) for c in cmd], cwd=str(ROOT), env=env)


def _py(script, *args):
    """Run a Python bin/* script under OUR interpreter (so rich/json5 are importable, matching
    the Makefile's PYBIN=venv-python invocation)."""
    return _run([PY, BIN / script, *args])


def _sh(script, *args):
    """Run a bin/* script via its own shebang (the bash tools)."""
    return _run([BIN / script, *args])


def _build_q():
    return _py("build-specs", "-q")


def _then_build(rc):
    """Mirror the Makefile's `<op> && build-specs -q`: only rebuild on success."""
    return _build_q() if rc == 0 else rc


def _say(style, msg):
    console.print(msg, style=style, markup=False, highlight=False)


def _sandbox(name):
    return Path.home() / f".vsterm.{name}"


def _spec_names():
    try:
        from vsterm.config import load_specs

        return [v["name"] for v in load_specs(str(ROOT))["specs"]]
    except Exception:
        return []


# --- command handlers (each takes the raw post-command argv, returns an exit code) -------
def _spec_op(op):
    """A spec-op subcommand: forward args verbatim to bin/spec-op, then rebuild."""
    return lambda rest: _then_build(_py("spec-op", op, *rest))


def c_create(rest):
    return _then_build(_py("create-spec", *rest))


def c_launch(rest):
    if not rest:
        return _say("bad", "usage: vsterm launch <name> [args…]") or 2
    if _build_q() != 0:
        return 1
    return _sh("launch", *rest)


def c_restart(rest):
    if not rest:
        return _say("bad", "usage: vsterm restart <name> [args…]") or 2
    _sh("stop", rest[0])  # soft stop (flushes state, waits for a clean exit)
    return c_launch(rest)  # then rebuild + launch (forwards any extra args)


def c_recreate(rest):
    """Reset a spec to a fresh copy of `base` and launch it: rm <name> (if it exists),
    copy base -> <name>, then launch. Useful to blow away a drifted spec/sandbox."""
    if not rest:
        return _say("bad", "usage: vsterm recreate <name> [args…]") or 2
    name = rest[0]
    if name == "base":
        return _say("bad", "recreate: can't recreate 'base' from itself") or 2
    if name in set(_spec_names()):
        rc = _py("spec-op", "remove", name)  # drops entry + workspace + sandbox
        if rc != 0:
            return rc
    rc = _py("spec-op", "copy", "base", name)  # fresh definition from base
    if rc != 0:
        return rc
    return c_launch(rest)  # rebuilds + launches (forwards any extra args)


def c_stop(rest):
    return _sh("stop", *rest)


def c_clean(rest):
    pos = [a for a in rest if not a.startswith("-")]
    if pos:  # one sandbox
        return _sh("clean", _sandbox(pos[0]))
    names = set(_spec_names())  # all sandboxes, warning about orphans (mirrors `make clean`)
    rc = 0
    for d in sorted(Path.home().glob(".vsterm.*")):
        if not d.is_dir():
            continue
        name = d.name[len(".vsterm.") :]
        if name not in names:
            _say("warn", f"clean: orphan sandbox '{d}' — no spec '{name}' (remove: vsterm destroy {name})")
        rc = _sh("clean", d) or rc
    return rc


def c_destroy(rest):
    if not rest:
        return _say("bad", "usage: vsterm destroy <name>") or 2
    name = rest[0]
    _sh("stop", "--hard", name)
    sb = _sandbox(name)
    shutil.rmtree(sb, ignore_errors=True)
    _say("good", f"destroyed {sb}")
    return 0


def c_reseed(rest):
    if not rest:
        return _say("bad", "usage: vsterm reseed <name>") or 2
    name = rest[0]
    try:
        (_sandbox(name) / ".vsterm-seeded").unlink()
    except FileNotFoundError:
        pass
    _say("info", f"reseed: {name} rebuilds its layout from the recipe on next launch")
    return 0


def c_stat(rest):
    return _py("spec-stat", *(rest or ["--all"]))


def c_list(rest):
    return _py("build-specs", "--list")


def c_version(rest):
    """`vsterm version [name] [--json]` — version + diagnostics for a sandbox (default: base)."""
    from vsterm import version as version_mod

    return version_mod.main(rest)


def c_logs(rest):
    if not rest:
        return _say("bad", "usage: vsterm logs <name>") or 2
    return _run([PY, "-m", "vsterm.logs", *rest])


def c_screenshot(rest):
    if not rest:
        return _say("bad", "usage: vsterm screenshot <name>") or 2
    return _sh("screenshot", *rest)


def c_signal(rest):
    return _sh("signal", *rest)  # forwards <spec|--all> <name> [k=v…] verbatim


# Human blurbs for the known signals. The NAMES come from the extension registry (below) so
# `signals` can never advertise a signal the extension won't honor; descriptions are a curated
# supplement (they live in JS comments, not worth parsing). Unknown names list with no blurb.
_SIGNAL_DESC = {
    "reload-css": "re-patch User/vsterm.css + reload the window",
    "command": "run any VS Code command — params: id=<commandId> [arg=<str>]",
}


def _signal_names():
    """Parse the top-level keys of the `signals` registry in extension/extension.js, so the
    list stays single-sourced with the code that actually dispatches them. Brace-matches the
    object literal, then reads keys at its first indent level (`"reload-css":`, `command:`)."""
    try:
        src = (ROOT / "extension" / "extension.js").read_text()
    except OSError:
        return []
    m = re.search(r"const signals\s*=\s*\{", src)
    if not m:
        return []
    depth, block = 0, ""
    for ch in src[m.end() - 1 :]:  # start at the opening brace
        block += ch
        depth += ch == "{"
        depth -= ch == "}"
        if depth == 0 and block:
            break
    # keys at exactly one indent level (two spaces); quoted ("reload-css") or bare (command)
    return re.findall(r'(?m)^  (?:"([\w-]+)"|([A-Za-z_]\w*))\s*:', block)


def c_signals(rest):
    """`vsterm signals [--list]` — show the signals the extension's URI handler accepts."""
    names = [q or b for q, b in _signal_names()]
    if not names:
        return _say("warn", "signals: could not read the registry from extension/extension.js") or 1
    console.print("[bold]available signals[/] [muted](extension/extension.js registry)[/]")
    for nm in names:
        _row(nm, "", _SIGNAL_DESC.get(nm, ""))
    console.print("\n[muted]send: vsterm signal <spec|--all> <name> \\[k=v…][/]")
    return 0


def c_bootstrap(rest):
    """`vsterm bootstrap [step…] [--prompt]` — set up shared tooling under ~/.vsterm (was `make init`)."""
    from vsterm import bootstrap as bootstrap_mod

    return bootstrap_mod.main(rest)


def c_extensions(rest):
    """`vsterm extensions [install|freeze|list]` — manage the shared ~/.vsterm/extensions set."""
    from vsterm import extensions as ext_mod

    return ext_mod.main(rest or ["install"])


def c_build(rest):
    return _py("build-specs", *rest)


def c_make(rest):
    if not rest:
        return _say("bad", "usage: vsterm make <target…>") or 2
    return _run(["make", *rest])


# --- registry + grouped help (mirrors `make help` / `make list`) -------------------------
GROUPS = [
    ("spec ops (edit the definition)", [
        ("create", "<name> [--cwd DIR] [--terms N]", "scaffold a new spec, then build", c_create),
        ("copy", "<src> [dest]", "duplicate a spec definition (no capture)", _spec_op("copy")),
        ("move", "<src> <dest>", "rename a spec (alias: rename)", _spec_op("move")),
        ("thaw", "<src> [dest]", "frozen -> thawed (persist)", _spec_op("thaw")),
        ("remove", "<name>", "delete a spec definition (alias: rm)", _spec_op("remove")),
    ]),
    ("sandbox ops (manage the instance)", [
        ("stop", "[name] [--soft|--hard]", "stop a spec's instance (all if no name)", c_stop),
        ("clean", "[name]", "prune regenerable caches (all if no name)", c_clean),
        ("destroy", "<name>", "drop only the SANDBOX (definition kept)", c_destroy),
        ("reseed", "<name>", "rebuild layout from recipe on next launch", c_reseed),
    ]),
    ("bridge ops (cross spec <-> sandbox)", [
        ("launch", "<name> [args…]", "spec -> sandbox: bootstrap + run (alias: run)", c_launch),
        ("restart", "<name> [args…]", "stop the spec's instance, then launch it again", c_restart),
        ("recreate", "<name> [args…]", "rm the spec, re-copy from base, then launch", c_recreate),
        ("snap", "<src> [dest] [--force]", "sandbox -> spec: capture live layout -> frozen", _spec_op("snap")),
        ("freeze", "<src> [dest] [--force]", "sandbox -> spec: thawed -> frozen transition", _spec_op("freeze")),
    ]),
    ("signals", [
        ("signal", "<spec|--all> <name> [k=v…]", "poke a running spec (e.g. reload-css)", c_signal),
        ("signals", "--list", "list available signals (from the extension registry)", c_signals),
    ]),
    ("queries", [
        ("list", "", "list known specs (table) (alias: ls)", c_list),
        ("stat", "[name]", "status summary (all if no name)", c_stat),
        ("version", "[name] [--json]", "version + diagnostics (default: base; --json for JSON; alias: info)", c_version),
        ("logs", "<name>", "inspect a sandbox's VS Code logs", c_logs),
        ("screenshot", "<name>", "capture window -> scratch/<name>.png", c_screenshot),
    ]),
    ("setup (shared tooling under ~/.vsterm)", [
        ("bootstrap", "[step…] [--prompt]", "set up shared tooling under ~/.vsterm (was `make init`)", c_bootstrap),
        ("extensions", "[install|freeze|list]", "manage the shared extension set (~/.vsterm/extensions)", c_extensions),
    ]),
    ("maintenance", [
        ("build", "", "(re)generate workspaces from specs/*.json", c_build),
        ("make", "<target…>", "run any Makefile target directly", c_make),
    ]),
]

ALIASES = {"rename": "move", "rm": "remove", "run": "launch", "ls": "list", "info": "version"}

# flat name -> (syntax, desc, handler)
REGISTRY = {name: (syn, desc, fn) for _, rows in GROUPS for (name, syn, desc, fn) in rows}


def _row(name, syn, desc):
    """One help row. Uses Text.assemble so literal brackets in `syn`/`desc` (e.g. `[dest]`,
    `[--force]`) are NOT parsed as Rich markup. Degrades to a plain print without rich."""
    try:
        from rich.text import Text

        console.print(
            Text.assemble(
                ("  ", ""), (f"{name:<10} ", "bold cyan"), (f"{syn:<28} ", "yellow"), (desc, "dim")
            )
        )
    except Exception:  # pragma: no cover - bare-python fallback
        console.print(f"  {name:<10} {syn:<28} {desc}")


def _print_help():
    console.print("[bold]vsterm[/] — VS Code sandbox manager (operator CLI)")
    console.print("[muted]usage: vsterm <command> [args…]   ·   mirrors `make help` / `make list`[/]\n")
    for title, rows in GROUPS:
        console.print(f"[bold]{title}:[/]")
        for name, syn, desc, _ in rows:
            _row(name, syn, desc)
        console.print("")  # blank line between groups
    names = _spec_names()
    if names:
        console.print(f"[muted]specs:[/] [name]{'  '.join(names)}[/]")
    if not paths.bootstrapped():  # first-run hint — self-silences once `bootstrap` has run
        console.print("\n[warn]setup:[/] run [name]vsterm bootstrap[/] once to fetch the managed VS Code + tooling (→ ~/.vsterm)")
    console.print("\n[muted]per-command help: vsterm <command> --help[/]")


def _cmd_help(name):
    syn, desc, _ = REGISTRY[name]
    _row(name, syn, desc)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("help", "-h", "--help"):
        _print_help()
        return 0
    if argv[0] in ("--version", "-V"):  # `vsterm --version` -> JSON version/diagnostic data
        return c_version(["--json"])
    cmd = ALIASES.get(argv[0], argv[0])
    entry = REGISTRY.get(cmd)
    if entry is None:
        _say("bad", f"vsterm: unknown command '{argv[0]}' — try: vsterm help")
        return 2
    rest = argv[1:]
    # `vsterm <cmd> --help` for the simple commands (passthrough cmds forward it instead)
    if rest in (["-h"], ["--help"]) and cmd not in (
        "launch", "restart", "recreate", "signal", "make", "build", "bootstrap", "extensions"
    ):
        _cmd_help(cmd)
        return 0
    return entry[2](rest) or 0


if __name__ == "__main__":
    sys.exit(main())
