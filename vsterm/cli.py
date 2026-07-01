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
import shlex
import shutil
import subprocess
import sys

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
    return paths.sandbox(name)


def _running(name):
    """Is the spec's sandbox a live instance? (drives smart-thaw's capture + relaunch)."""
    return paths._sandbox_running(paths.sandbox(name))


def _is_persist(name):
    """True if spec <name> is already thawed (persist) — so smart-thaw re-baselines instead of erroring."""
    try:
        from vsterm.config import load_specs

        spec = next((v for v in load_specs(str(ROOT))["specs"] if v["name"] == name), None)
        return bool(spec and spec.get("persist"))
    except Exception:
        return False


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


def c_edit(rest):
    """`vsterm edit <name>` — open spec <name>'s definition file in $EDITOR (alias: ed), then
    rebuild so the edit takes effect. Honors $EDITOR (then $VISUAL, else vi), flags and all."""
    if not rest:
        return _say("bad", "usage: vsterm edit <name>") or 2
    from vsterm.config import find_spec_file

    path = find_spec_file(str(ROOT), rest[0])
    if not path:
        return _say("bad", f"vsterm edit: no spec '{rest[0]}' (see: vsterm list)") or 2
    editor = os.environ.get("EDITOR") or os.environ.get("VISUAL") or "vi"
    # via the shell so $EDITOR can carry flags (e.g. "code -w", "emacsclient -t"); inherits the tty
    rc = subprocess.call(f"{editor} {shlex.quote(str(path))}", shell=True)
    return _then_build(rc)  # regenerate the workspace from the (possibly) edited spec


def _set_help(current=None):
    """List the settable spec fields (reflected from the Spec schema), with types + current values."""
    from vsterm import spec as schema

    console.print("[bold]vsterm set[/] <name> --<field> <value> …  — edit a spec's definition in place")
    for name, fi in schema.settable_fields():
        desc = fi.description or ""
        if current is not None and name in current:
            desc += f"   (now: {current[name]!r})"   # plain — _row renders without rich markup
        _row(name, f"--{name} <{schema.type_label(name)}>", desc)
    from vsterm.themes import theme_names

    console.print(f"[muted]themes:[/] [name]{'  '.join(theme_names())}[/]")
    return 0


def c_set(rest):
    """`vsterm set <name> --<field> <value> …` — edit a spec's definition in place (schema-checked),
    then rebuild. Fields + types come from the typed Spec schema (vsterm/spec.py); a bare `--flag`
    means true. `vsterm set --help` lists the fields; `vsterm set <name>` shows their current values."""
    from vsterm import spec as schema
    from vsterm.config import load_specs, write_spec
    from pydantic import ValidationError

    if not rest or rest[0] in ("-h", "--help"):
        return _set_help()
    name, args = rest[0], rest[1:]
    spec = next((v for v in load_specs(str(ROOT))["specs"] if v.get("name") == name), None)
    if spec is None:
        return _say("bad", f"vsterm set: no spec '{name}' (see: vsterm list)") or 2
    if not args:
        return _set_help(current=spec)  # `vsterm set <name>` — show fields + current values

    updates = {}
    i = 0
    while i < len(args):
        a = args[i]
        if not a.startswith("--"):
            return _say("bad", f"vsterm set: expected --<field>, got '{a}'") or 2
        key, _, inline = a[2:].partition("=")
        val = inline if _ else None
        if val is None and i + 1 < len(args) and not args[i + 1].startswith("--"):
            val = args[i + 1]
            i += 1
        if not schema.is_settable(key):
            fields = ", ".join(n for n, _ in schema.settable_fields())
            return _say("bad", f"vsterm set: unknown field '{key}' — settable: {fields}") or 2
        try:
            updates[key] = schema.coerce(key, val)
        except (ValueError, ValidationError) as e:
            msg = e.errors()[0]["msg"] if isinstance(e, ValidationError) else str(e)
            return _say("bad", f"vsterm set: --{key}: {msg}") or 2
        i += 1

    new = dict(spec)
    new.update(updates)
    path = write_spec(str(ROOT), name, new)
    for k, v in updates.items():
        _say("good", f"set {name}.{k} = {v!r}")
    rc = _build_q()
    if rc == 0:
        _say("info", f"set: wrote {path}" + (f" — relaunch to apply (vsterm restart {name})"
                                             if _running(name) else ""))
    return rc


def c_launch(rest):
    if not rest:
        return _say("bad", "usage: vsterm launch <name> [args…]") or 2
    if _build_q() != 0:
        return 1
    paths.write_cli_shims(PY)  # stable `vsterm` on ~/.vsterm/bin for the terminals (no venv needed)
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


def c_snap(rest):
    """`vsterm snap <src> [dest] [--no-launch] [--force]` — capture <src>'s CURRENT live layout into a
    frozen recipe: refresh it in place, or fork to a new <dest>. A running <src> is soft-stopped first
    to flush its on-screen layout (the capture's pre-ritual); afterward the result (the new <dest>, or
    <src> for an in-place refresh) is launched so you land back in a window — unless --no-launch.
    --force captures the on-disk layout without stopping <src>."""
    no_launch = "--no-launch" in rest
    pos = [a for a in rest if not a.startswith("-")]
    if not pos:
        return _say("bad", "usage: vsterm snap <src> [dest] [--no-launch] [--force]") or 2
    src, dest = pos[0], (pos[1] if len(pos) > 1 else None)
    result, live = (dest or src), _running(src)  # `live` = we're capturing an open window

    rc = _then_build(_py("spec-op", "snap", *[a for a in rest if a != "--no-launch"]))
    if rc != 0:
        return rc
    if live and not no_launch:
        return _sh("launch", result)  # land back in a window: relaunch <src>, or open the new <dest>
    return 0


def c_thaw(rest):
    """`vsterm thaw <src> [dest] [--no-capture] [--no-launch]` — frozen -> thawed (persist).

    For a LIVE, in-place thaw this does the whole dance so the on-screen arrangement just sticks:
    snap (capture the current window layout — soft-stops it) -> flip persist -> relaunch. So you
    end up back in the same window, now persisting, with no manual restart. Opt-outs:
      --no-capture  keep the stored recipe and don't disturb the running window (pure persist flip)
      --no-launch   capture + flip persist, but leave the relaunch to you
    A stopped spec or a new <dest> just flips persist (nothing live to capture; mirrors `make thaw/`)."""
    no_capture = "--no-capture" in rest
    no_launch = "--no-launch" in rest
    pos = [a for a in rest if not a.startswith("-")]
    if not pos:
        return _say("bad", "usage: vsterm thaw <src> [dest] [--no-capture] [--no-launch]") or 2
    src, dest = pos[0], (pos[1] if len(pos) > 1 else None)
    in_place = dest in (None, src)
    live = in_place and not no_capture and _running(src)

    # Capture the current arrangement first, so persist keeps what's on screen. NOTE: snap rewrites
    # the spec as a FROZEN captured recipe (ops.frozen_entry drops persist), so we must (re)assert
    # persist AFTER it — checking the on-disk state below rather than the pre-snap state.
    if live and _py("spec-op", "snap", src) != 0:
        _say("warn", f"thaw: couldn't capture '{src}'s live layout — keeping its existing recipe")

    if in_place and _is_persist(src):
        # already thawed and nothing changed it (snap didn't run, or failed) -> just rebuild
        if not live:
            return _say("warn", f"thaw: '{src}' is already thawed") or 0
        if _build_q() != 0:
            return 1
    else:
        rc = _then_build(_py("spec-op", "thaw", *pos))  # frozen -> persist (in place or to <dest>) + rebuild
        if rc != 0:
            return rc

    if live and not no_launch:
        return _sh("launch", src)  # snap stopped it; relaunch -> back up, now persisting current layout
    return 0


def c_stop(rest):
    rc = _sh("stop", *rest)
    _pc_down_after_stop(rest)  # hybrid: down each stopped spec's process-compose project (if unshared)
    return rc


def _pc_down_after_stop(rest):
    """After a window is stopped, `pc down` its project — unless another RUNNING spec still uses it.
    A managed process-compose server survives Reload (decoupled); `vsterm stop` is what tears it down."""
    try:
        from vsterm import pc
        from vsterm.config import load_specs, expand_cwd

        specs = {v["name"]: v for v in load_specs(str(ROOT))["specs"]}
        pos = [a for a in rest if not a.startswith("-")]
        stopped = pos or list(specs)  # `vsterm stop` with no name stops everything
        running_specs = {n for n, _ in paths.sandboxes() if n in specs and _running(n)}

        def proj(name):
            return pc.project_dir(expand_cwd(specs[name].get("cwd", ""))) if name in specs else None

        for name in stopped:
            p = proj(name)
            if not p or not pc.running(p):
                continue
            if any(n != name and proj(n) == p for n in running_specs):  # still in use -> leave it up
                continue
            pc.down(p)
    except Exception:
        pass  # best-effort: never let pc cleanup break `stop`


def c_clean(rest):
    pos = [a for a in rest if not a.startswith("-")]
    if pos:  # one sandbox
        return _sh("clean", _sandbox(pos[0]))
    names = set(_spec_names())  # all sandboxes, warning about orphans (mirrors `make clean`)
    rc = 0
    for name, d in paths.sandboxes():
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


def c_doctor(rest):
    """`vsterm doctor [--fix] [--processes]` — check for problems; --fix applies the safe local
    repairs; --processes adds the opt-in process-leak sweeps (orphaned code procs + zombies)."""
    from vsterm import doctor

    return doctor.main(rest)


def c_logs(rest):
    if not rest:
        return _say("bad", "usage: vsterm logs <name>") or 2
    return _run([PY, "-m", "vsterm.logs", *rest])


def c_screenshot(rest):
    """`vsterm screenshot <name> [outfile]` (alias: cap) — capture a running spec's window to a PNG."""
    from vsterm import screenshot

    return screenshot.main(rest)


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


def c_organize(rest):
    """`vsterm organize [--step N] [--size PCT] [--dry-run]` — cascade all open vsterm windows."""
    from vsterm import organize

    return organize.main(rest)


def c_place(rest):
    """`vsterm place <spec> <region>` — snap one running window to a region of its monitor."""
    from vsterm import organize

    return organize.place_main(rest)


def c_dashboard(rest):
    """`vsterm dashboard` — resize every window to quarter size and explode them toward the corners."""
    from vsterm import organize

    return organize.dashboard_main(rest)


def _poke_signal(code, sb, name, kvs):
    """Fire one `vscode://` signal at a spec's sandbox instance (quietly)."""
    from vsterm import signal as sig

    uri = sig.build_uri(name, kvs)
    subprocess.run([code, f"--user-data-dir={sb}", "--open-url", uri],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _live_sandbox(spec, verb):
    """Resolve a running spec's sandbox + the managed code binary, or a (None, None, rc) error tuple."""
    from vsterm import managed_code

    code = managed_code.code_path()
    if not code:
        return None, None, _say("bad", f"{verb}: managed VS Code not set up — run `vsterm bootstrap code`") or 1
    sb = paths.sandbox(spec)
    if not paths._sandbox_running(sb):
        return None, None, _say("warn", f"{verb}: '{spec}' not running") or 1
    return code, sb, 0


def c_stream(spec, toast=False):
    """`… | vsterm <spec> --stream [--toast]` — pipe stdin, line by line, into the running instance's
    Output view (the extension's `stream` signal). Each line is one deep-link poke. With `--toast`, a
    7s countdown notification then hides the Output panel afterwards."""
    code, sb, rc = _live_sandbox(spec, "stream")
    if code is None:
        return rc
    n = 0
    for raw in sys.stdin:
        _poke_signal(code, sb, "stream", [f"text={raw.rstrip(chr(10))}"])
        n += 1
    if toast:
        _poke_signal(code, sb, "stream-toast", ["after=7"])
    return _say("good", f"stream: piped {n} line(s) to '{spec}' Output view"
                        + (" (auto-hide in 7s)" if toast else "")) or 0


def c_toast(spec):
    """`vsterm <spec> --toast` — show a 7s countdown notification, then hide the Output panel."""
    code, sb, rc = _live_sandbox(spec, "toast")
    if code is None:
        return rc
    _poke_signal(code, sb, "stream-toast", ["after=7"])
    return _say("good", f"toast: '{spec}' Output panel will hide in 7s") or 0


def c_pc(rest):
    """`vsterm pc {up|attach|down|list|status} [dir]` — manage a project's process-compose stack."""
    from vsterm import pc

    return pc.main(rest)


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
        ("edit", "<name>", "open the spec's definition in $EDITOR (alias: ed)", c_edit),
        ("set", "<name> --<field> <val>…", "edit a spec field in place (schema-checked; --help lists fields)", c_set),
        ("copy", "<src> [dest]", "duplicate a spec definition (no capture)", _spec_op("copy")),
        ("move", "<src> <dest>", "rename a spec (alias: rename)", _spec_op("move")),
        ("thaw", "<src> [dest] [--no-capture|--no-launch]", "frozen -> thawed; live: snap+persist+relaunch", c_thaw),
        ("remove", "<name>", "delete a spec definition (alias: rm)", _spec_op("remove")),
    ]),
    ("sandbox ops (manage the instance)", [
        ("stop", "[name] [--soft|--hard]", "stop a spec's instance (all if no name)", c_stop),
        ("clean", "[name]", "prune regenerable caches (all if no name)", c_clean),
        ("destroy", "<name>", "drop only the SANDBOX (definition kept)", c_destroy),
        ("reseed", "<name>", "rebuild layout from recipe on next launch", c_reseed),
        ("organize", "[--step N] [--size PCT] [--dry-run]", "cascade all open vsterm windows (alias: cascade)", c_organize),
        ("dashboard", "[--dry-run]", "explode all windows to quarter-size screen corners", c_dashboard),
        ("place", "<spec> <region> [--dry-run]", "snap a window to a region of its monitor (alias: snap-window)", c_place),
    ]),
    ("bridge ops (cross spec <-> sandbox)", [
        ("launch", "<name> [args…]", "spec -> sandbox: bootstrap + run (alias: run, start)", c_launch),
        ("restart", "<name> [args…]", "stop the spec's instance, then launch it again (alias: relaunch)", c_restart),
        ("recreate", "<name> [args…]", "rm the spec, re-copy from base, then launch", c_recreate),
        ("snap", "<src> [dest] [--no-launch] [--force]", "capture live layout -> frozen; launches the result", c_snap),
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
        ("doctor", "[--fix] [--processes]", "check for problems; --fix repairs; --processes sweeps leaks", c_doctor),
        ("logs", "<name>", "inspect a sandbox's VS Code logs", c_logs),
        ("screenshot", "<name> [outfile]", "capture window -> PNG (alias: cap)", c_screenshot),
    ]),
    ("setup (shared tooling under ~/.vsterm)", [
        ("bootstrap", "[step…] [--prompt]", "set up shared tooling under ~/.vsterm (was `make init`)", c_bootstrap),
        ("extensions", "[install|freeze|list]", "manage the shared extension set (~/.vsterm/extensions)", c_extensions),
    ]),
    ("maintenance", [
        ("build", "", "(re)generate workspaces from specs/*.json", c_build),
        ("pc", "{up|attach|down|list|status} [dir]", "process-compose stack for a project (~/.vsterm-managed)", c_pc),
        ("make", "<target…>", "run any Makefile target directly", c_make),
    ]),
]

ALIASES = {"rename": "move", "rm": "remove", "run": "launch", "start": "launch", "ls": "list",
           "info": "version", "ed": "edit", "cap": "screenshot", "relaunch": "restart",
           "cascade": "organize", "snap-window": "place"}

# flat name -> (syntax, desc, handler)
REGISTRY = {name: (syn, desc, fn) for _, rows in GROUPS for (name, syn, desc, fn) in rows}

# Names a spec may NOT take: every subcommand + alias (and `help`). Since `vsterm <name>` launches a
# spec, a spec named like a command would be shadowed by the command and never launch via the
# shortcut — so spec creation rejects these (see bin/create-spec, bin/spec-op).
RESERVED_NAMES = frozenset(REGISTRY) | frozenset(ALIASES) | {"help"}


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
    console.print("[muted]usage: vsterm <command> [args…]   ·   run with no args for this grouped list[/]\n")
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
    if argv[0] == "--organize":  # `vsterm --organize` -> cascade open windows (flag form of `organize`)
        return c_organize(argv[1:]) or 0
    cmd = ALIASES.get(argv[0], argv[0])
    entry = REGISTRY.get(cmd)
    if entry is None:
        # `vsterm <spec>` shortcut -> launch it (mirrors `make <name>`), so a spec name isn't an error.
        # `… | vsterm <spec> --stream` instead pipes stdin into the running instance's Output view.
        if argv[0] in set(_spec_names()):
            if "--stream" in argv[1:]:
                return c_stream(argv[0], toast="--toast" in argv[1:]) or 0
            if "--toast" in argv[1:]:
                return c_toast(argv[0]) or 0
            return c_launch(argv) or 0  # forwards the name + any extra code args
        _say("bad", f"vsterm: unknown command '{argv[0]}' — try: vsterm help")
        return 2
    rest = argv[1:]
    # `vsterm <cmd> --help` for the simple commands (passthrough cmds forward it instead)
    if rest in (["-h"], ["--help"]) and cmd not in (
        "launch", "restart", "recreate", "signal", "make", "build", "bootstrap", "extensions", "set"
    ):
        _cmd_help(cmd)
        return 0
    return entry[2](rest) or 0


if __name__ == "__main__":
    sys.exit(main())
