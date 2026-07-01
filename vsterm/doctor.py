"""`vsterm doctor` — health checks for a vsterm install.

Reports problems (parse errors, name collisions, orphan/legacy sandboxes, missing tooling, …).
`--fix` opts into the proposed repairs for the checks that have a SAFE, LOCAL auto-fix (rebuild
workspaces, migrate legacy sandboxes, reap a stopped sandbox's leaked process tree); destructive or
network repairs (deleting a sandbox, fetching the managed VS Code) are only ever *suggested*, never
applied automatically. `--processes` adds opt-in, whole-process-table sweeps for orphaned `code`
processes and zombies (the "draconian" leak detection); see vsterm.procs.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

from vsterm import paths
from vsterm.console import console

OK, WARN, ERROR = "ok", "warn", "error"
_ICON = {OK: ("✓", "good"), WARN: ("!", "warn"), ERROR: ("✗", "bad")}


class Finding:
    """One health-check result. `fix` (if set) is a no-arg callable returning (ok, note) and is run
    only under --fix; `advice` is a plain suggestion shown when there's no auto-fix."""

    def __init__(self, level, msg, detail="", advice="", fix=None, fix_label=""):
        self.level, self.msg, self.detail = level, msg, detail
        self.advice, self.fix, self.fix_label = advice, fix, fix_label


def _rel(p):
    try:
        return os.path.relpath(p, paths.repo_root())
    except Exception:
        return str(p)


def _in_user_specs(path):
    """True if a spec file lives in the personal root (~/.vsterm/specs) rather than the repo's specs/."""
    u = str(paths.user_specs_dir())
    try:
        return os.path.commonpath([os.path.abspath(path), u]) == u
    except ValueError:
        return False


def _load_specs():
    """(specs, bad): parsed (obj, path) pairs, and (path, error) for files that won't parse."""
    from vsterm import config

    here = str(paths.repo_root())
    specs, bad = [], []
    for f in config.spec_files(here):
        try:
            obj = config.load(f)
        except Exception as e:
            bad.append((f, e))
            continue
        if isinstance(obj, dict) and obj.get("name"):
            specs.append((obj, f))
        else:
            bad.append((f, "no \"name\" field"))
    return specs, bad


# --- individual checks (each returns a list[Finding]) ------------------------------------
def _check_managed_code():
    root = paths.repo_root()
    mc = root / "bin" / "managed-code"
    path = None
    if mc.exists():
        try:
            r = subprocess.run([str(mc), "path"], capture_output=True, text=True, timeout=10)
            path = (r.stdout or "").strip() or None
        except Exception:
            path = None
    if path and os.path.exists(path):
        return [Finding(OK, f"managed VS Code set up ({path})")]
    if shutil.which("code"):
        return [Finding(WARN, "managed VS Code not set up — launches use system `code` (no custom CSS)",
                        advice="run `vsterm bootstrap` for the managed setup")]
    return [Finding(ERROR, "no VS Code: nothing on PATH and no managed copy",
                    advice="install `code`, then run `vsterm bootstrap`")]


def _check_specs(specs, bad):
    out = []
    for f, e in bad:
        out.append(Finding(ERROR, f"spec won't parse: {_rel(f)}", detail=str(e),
                           advice="fix the JSON5 (comments + trailing commas OK) or remove the file"))
    if not bad:
        out.append(Finding(OK, f"{len(specs)} spec file(s) parse cleanly"))
    # A name in BOTH roots is an intentional override (personal ~/.vsterm/specs shadows a repo demo)
    # — info, not error. The SAME name twice in ONE root is genuinely ambiguous -> error.
    by_name = {}
    for obj, f in specs:
        by_name.setdefault(obj["name"], []).append(f)
    overrides = []
    for n, fs in by_name.items():
        roots = ["personal" if _in_user_specs(x) else "repo" for x in fs]
        if len(fs) > len(set(roots)):  # some root holds the name more than once
            out.append(Finding(ERROR, f"duplicate spec name '{n}' within one root ({len(fs)} files)",
                               detail=", ".join(_rel(x) for x in fs),
                               advice="one name per root — rename or remove the duplicates"))
        elif len(fs) > 1:  # spans roots -> personal overrides the repo demo
            overrides.append(n)
    if overrides:
        out.append(Finding(OK, f"{len(overrides)} personal spec(s) override a repo demo: "
                           f"{', '.join(sorted(overrides))}"))
    from vsterm.cli import RESERVED_NAMES

    seen_reserved = set()
    for obj, f in specs:
        if obj["name"] in RESERVED_NAMES and obj["name"] not in seen_reserved:
            seen_reserved.add(obj["name"])  # report a shadowed name once, not per-root copy
            out.append(Finding(ERROR, f"spec '{obj['name']}' shadows a vsterm command", detail=_rel(f),
                               advice=f"rename it (else `vsterm {obj['name']}` runs the command)"))
    return out


def _check_workspaces(specs):
    from vsterm import config

    root = paths.repo_root()
    here = str(root)
    # resolve each spec's workspace from its SOURCE root (personal specs -> ~/.vsterm/workspaces)
    missing = [obj["name"] for obj, src in specs
               if not os.path.exists(config.workspace_abspath(here, obj, src))]
    if not missing:
        return [Finding(OK, "every spec has a generated workspace")]

    def fix():
        rc = subprocess.call([sys.executable, str(root / "bin" / "build-specs"), "-q"],
                             cwd=str(root), env={**os.environ, "PYTHONPATH": str(root)})
        return rc == 0, "regenerated workspaces"

    return [Finding(WARN, f"{len(missing)} spec(s) have no generated workspace: {', '.join(missing)}",
                    fix=fix, fix_label="vsterm build")]


def _check_orphan_sandboxes(names):
    orphans = [n for n, _ in paths.sandboxes() if n not in names]
    if not orphans:
        return [Finding(OK, "no orphan sandboxes")]
    return [Finding(WARN, f"{len(orphans)} orphan sandbox(es) with no matching spec: {', '.join(orphans)}",
                    advice="remove with `vsterm destroy <name>` (not auto-deleted — may hold layout/state)")]


def _check_legacy_sandboxes():
    legacy = [d for d in Path.home().glob(".vsterm.*") if d.is_dir()]
    if not legacy:
        return [Finding(OK, "no legacy ~/.vsterm.* sandboxes")]

    def fix():
        moved, skipped = paths.migrate_sandboxes()
        note = f"migrated {len(moved)}" + (f"; {len(skipped)} left running: {', '.join(skipped)}" if skipped else "")
        return not skipped, note

    return [Finding(WARN, f"{len(legacy)} legacy sandbox(es) not under ~/.vsterm/sandboxes/ "
                    f"({', '.join(d.name for d in legacy)})",
                    fix=fix, fix_label="migrate the stopped ones (== vsterm bootstrap sandboxes)")]


def _check_optional_tools(specs):
    out = []
    if shutil.which("xdotool"):
        out.append(Finding(OK, "xdotool present (window raise / focus-follows-mouse / screenshots / organize)"))
    else:
        needs = any(obj.get("focus_on_hover") for obj, _ in specs)
        out.append(Finding(WARN, "xdotool missing — window raise, focus-follows-mouse, screenshots, and "
                           "organize are off" + (" (a spec uses focus_on_hover)" if needs else " — optional"),
                           advice="install xdotool" if needs else ""))
    # wmctrl is only needed to clear maximized/snapped state so `vsterm organize` can move tiled
    # windows (GNOME/Mutter half-tiles especially); organize still runs without it (degraded).
    if shutil.which("wmctrl"):
        out.append(Finding(OK, "wmctrl present (un-maximize for `vsterm organize` on tiling WMs)"))
    else:
        out.append(Finding(WARN, "wmctrl missing — `vsterm organize` can't reposition maximized/snapped "
                           "windows (e.g. GNOME half-tiles) — optional", advice="install wmctrl"))
    return out


def _check_pc_servers():
    from vsterm import pc

    pcd = paths.pc_dir()
    if not pcd.is_dir():
        return [Finding(OK, "no managed process-compose servers")]
    import json as _json

    stale, live = [], 0
    for sc in sorted(pcd.glob("*.json")):
        try:
            d = _json.loads(sc.read_text()).get("dir")
        except Exception:
            d = None
        if d and os.path.isdir(d) and pc.running(d):
            live += 1
        else:
            stale.append(sc.stem)  # dead server, or its project dir vanished
    if not stale:
        return [Finding(OK, f"{live} process-compose server(s), all live" if live
                        else "no managed process-compose servers")]

    def fix():
        for k in stale:
            for ext in (".json", ".sock", ".log"):
                try:
                    os.remove(pcd / f"{k}{ext}")
                except OSError:
                    pass
        return True, f"cleared {len(stale)} stale server record(s)"

    return [Finding(WARN, f"{len(stale)} stale process-compose server record(s) (no live server)",
                    fix=fix, fix_label="remove the dead sockets/sidecars")]


def _check_stale_launches():
    """Launch records whose `code` is gone. If its process tree is still alive (a cgroup scope with
    survivors, leftover tagged `code` procs, or a leaked focus-on-hover helper) it's a LEAK — fixable
    by reaping it. If nothing's left it's just a stale record — fixable by dropping the file. Always-on
    and safe: the cgroup/tagged-`code` reap can only touch this sandbox's own processes."""
    from vsterm import procs

    if not paths.launches_dir().is_dir():
        return [Finding(OK, "no launch records")]
    leaked, stale, live = [], [], 0
    for rec in procs.iter_launches():
        name, sb = rec.get("name"), rec.get("sandbox")
        if sb and paths._sandbox_running(sb):
            live += 1
        elif procs.launch_has_survivors(rec):
            leaked.append(name)
        else:
            stale.append(name)

    out = []
    if leaked:
        def fix_leaked():
            for n in leaked:
                rec = procs.read_launch(n) or {}
                procs.reap_launch(rec)
                procs.clear_launch(n)
            return True, f"reaped {len(leaked)} leaked process tree(s)"

        out.append(Finding(WARN, f"{len(leaked)} stopped sandbox(es) still have live processes: "
                           f"{', '.join(leaked)}", fix=fix_leaked, fix_label="reap the leaked tree(s)"))
    if stale:
        def fix_stale():
            for n in stale:
                procs.clear_launch(n)
            return True, f"cleared {len(stale)} stale launch record(s)"

        out.append(Finding(WARN, f"{len(stale)} stale launch record(s) (sandbox gone, no live procs): "
                           f"{', '.join(stale)}", fix=fix_stale, fix_label="remove the stale record(s)"))
    if not out:
        return [Finding(OK, f"{live} live launch(es), no leaks" if live else "no launch records")]
    return out


def _check_orphan_code_processes():
    """Whole-process-table sweep (opt-in, --processes): a sandbox that ISN'T running but still has
    `code` processes tagged with its --user-data-dir — orphaned helpers from a half-killed instance
    (incl. ones launched with no cgroup anchor, so `_check_stale_launches` didn't see them)."""
    from vsterm import procs

    orphaned = []
    for n, p in paths.sandboxes():
        if paths._sandbox_running(p):
            continue
        if procs.code_procs_for(p):
            orphaned.append((n, p))
    if not orphaned:
        return [Finding(OK, "no orphaned code processes")]

    def fix():
        total = sum(procs.reap_code_procs(p) for _, p in orphaned)
        return True, f"reaped {total} process(es) across {len(orphaned)} sandbox(es)"

    return [Finding(WARN, f"{len(orphaned)} stopped sandbox(es) have orphaned code processes: "
                    f"{', '.join(n for n, _ in orphaned)}", fix=fix, fix_label="kill the orphaned code procs")]


def _check_zombies():
    """Whole-process-table sweep (opt-in, --processes): defunct (state Z) processes. Zombies can't be
    killed — only the parent reaping them (or dying) clears them — so this reports, it never signals."""
    from vsterm import procs

    z = procs.zombies()
    if not z:
        return [Finding(OK, "no zombie processes")]
    sample = ", ".join(f"{comm}({pid})←ppid {ppid}" for pid, ppid, comm in z[:6])
    return [Finding(WARN, f"{len(z)} zombie (defunct) process(es)", detail=sample,
                    advice="harmless but leaked — their parent must reap them; restart/kill the parent")]


_CHECKS = (_check_managed_code, _check_specs, _check_workspaces, _check_orphan_sandboxes,
           _check_legacy_sandboxes, _check_pc_servers, _check_stale_launches, _check_optional_tools)
# opt-in (--processes): whole-process-table sweeps, kept out of the default fast/quiet run
_DEEP_CHECKS = (_check_orphan_code_processes, _check_zombies)


def collect(processes=False):
    """Run every check; return a flat list[Finding] (no repairs applied). `processes` adds the opt-in
    whole-process-table sweeps."""
    raw, bad = _load_specs()  # (obj, src) across BOTH roots, user-root files first
    eff = {}  # deduped effective set: first (personal) wins a name, matching config.iter_specs
    for obj, f in raw:
        eff.setdefault(obj["name"], (obj, f))
    eff_pairs = sorted(eff.values(), key=lambda t: t[0]["name"])
    names = set(eff)
    # _check_specs sees the RAW set (to spot same-root dups + overrides); the rest use the effective set
    args = {_check_specs: (raw, bad), _check_workspaces: (eff_pairs,),
            _check_orphan_sandboxes: (names,), _check_optional_tools: (eff_pairs,)}
    out = []
    for check in _CHECKS + (_DEEP_CHECKS if processes else ()):
        try:
            out += check(*args.get(check, ()))
        except Exception as e:  # a broken check must not take down the whole report
            out.append(Finding(ERROR, f"check {check.__name__} errored", detail=str(e)))
    return out


def _p(msg, style):
    console.print(msg, style=style, markup=False, highlight=False)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    do_fix = "--fix" in argv
    do_procs = "--processes" in argv or "--procs" in argv
    console.print("[bold]vsterm doctor[/]")
    findings = collect(processes=do_procs)
    errors = warns = fixed = 0
    fixable = 0
    for f in findings:
        icon, style = _ICON[f.level]
        _p(f"  {icon} {f.msg}", style)
        if f.detail:
            _p(f"      {f.detail}", "muted")
        if f.level == ERROR:
            errors += 1
        elif f.level == WARN:
            warns += 1
        if f.fix:
            fixable += 1
            if do_fix:
                try:
                    ok, note = f.fix()
                except Exception as e:
                    ok, note = False, f"fix errored: {e}"
                _p(f"      → {'fixed' if ok else 'fix incomplete'}: {note}", "good" if ok else "warn")
                if ok:
                    fixed += 1
                    if f.level == ERROR:
                        errors -= 1
                    elif f.level == WARN:
                        warns -= 1
            else:
                _p(f"      → fixable: {f.fix_label}", "info")
        elif f.advice:
            _p(f"      → {f.advice}", "info")

    if errors == 0 and warns == 0:
        _p("\ndoctor: all healthy", "good")
    elif do_fix:
        _p(f"\ndoctor: fixed {fixed}; {errors} error(s), {warns} warning(s) remaining",
           "bad" if errors else "warn")
    else:
        tail = f"; {fixable} fixable — re-run with --fix" if fixable else ""
        _p(f"\ndoctor: {errors} error(s), {warns} warning(s){tail}", "bad" if errors else "warn")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
