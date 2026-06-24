"""Filesystem layout for vsterm's shared, out-of-repo state under ~/.vsterm (override $VSTERM_HOME).

vsterm runs from a working tree (`bin/` tools, `specs/`, `User/`, `extension/`, the managed
`vendor/code`). Two ways that tree is found:

* **Dev / editable install** — there's a real checkout next to the package; we use it in place.
* **Non-editable install (uvx / pipx / pip from git)** — there's no checkout, so the wheel carries
  the tree as a SEED (`vsterm/_seed/`, see pyproject force-include). On first run we materialize it
  into a writable **`~/.vsterm/runtime`** and run from there, so every bash-script path assumption
  ($VSTERM/{bin,User,vendor,workspaces,…}) holds unchanged.

The per-spec sandboxes keep their own convention (`~/.vsterm.<name>`) and are unrelated to this
shared `~/.vsterm` root.
"""
import os
import shutil
from pathlib import Path

# parts of the checkout the wheel ships as a seed and we materialize into ~/.vsterm/runtime.
# (NOT vendor/ or workspaces/ — those are regenerable and stay writable across upgrades.)
_SEED_PARTS = ("bin", "User", "specs", "extension",
               "extensions.txt", "extensions-disabled.txt", "Makefile")


def home() -> Path:
    """The shared state root: $VSTERM_HOME or ~/.vsterm."""
    return Path(os.environ.get("VSTERM_HOME") or (Path.home() / ".vsterm"))


def extensions_dir() -> Path:
    """The shared VS Code --extensions-dir (installed extensions for ALL specs)."""
    return home() / "extensions"


def cli_udd() -> Path:
    """Throwaway --user-data-dir for one-off `code` CLI ops (install/list extensions)."""
    return home() / ".cli-udd"


def runtime_dir() -> Path:
    """Where the packaged seed is materialized for a non-editable install (the effective checkout)."""
    return home() / "runtime"


def _seed_dir() -> Path:
    """The runtime tree bundled inside the wheel (present only for a built/installed package)."""
    return Path(__file__).resolve().parent / "_seed"


def _dev_checkout():
    """The real checkout next to the package (editable/dev install), or None."""
    env = os.environ.get("VSTERM_ROOT")
    if env and (Path(env) / "bin").is_dir():
        return Path(env)
    cand = Path(__file__).resolve().parent.parent  # <root>/vsterm/paths.py -> <root>
    if (cand / "bin").is_dir() and (cand / "Makefile").exists():
        return cand
    return None


def is_dev_checkout() -> bool:
    return _dev_checkout() is not None


def _pkg_version() -> str:
    try:
        from importlib.metadata import version

        return version("vsterm")
    except Exception:
        from vsterm import __version__

        return __version__


def materialize_runtime(force=False):
    """Copy the packaged seed into ~/.vsterm/runtime (a writable working tree) on first run / after an
    upgrade. No-op (returns None) when there's no seed (i.e. a dev checkout). Preserves vendor/ and
    workspaces/ across re-materialization so the managed VS Code download survives upgrades."""
    seed = _seed_dir()
    if not (seed / "bin").is_dir():
        return None  # not an installed build — nothing to materialize
    rt = runtime_dir()
    stamp = rt / ".vsterm-seed-version"
    want = _pkg_version()
    have = stamp.read_text().strip() if stamp.is_file() else None
    if not force and have == want and (rt / "bin").is_dir():
        return rt  # already materialized for this version
    rt.mkdir(parents=True, exist_ok=True)
    for part in _SEED_PARTS:
        src = seed / part
        if not src.exists():
            continue
        dst = rt / part
        if src.is_dir():
            shutil.copytree(src, dst, dirs_exist_ok=True)
        else:
            shutil.copyfile(src, dst)
    for f in (rt / "bin").iterdir():  # wheels don't reliably carry the +x bit
        if f.is_file():
            f.chmod(0o755)
    stamp.write_text(want)
    return rt


def ensure_runtime():
    """Make sure a runnable tree exists. Dev checkout → no-op; installed → materialize the seed."""
    if is_dev_checkout():
        return None
    return materialize_runtime()


def repo_root() -> Path:
    """The working tree to run from: dev checkout if present, else the materialized ~/.vsterm/runtime,
    else the read-only seed (so read-only commands still work before bootstrap), else a CWD walk."""
    dev = _dev_checkout()
    if dev is not None:
        return dev
    rt = runtime_dir()
    if (rt / "bin").is_dir():
        return rt
    seed = _seed_dir()
    if (seed / "bin").is_dir():
        return seed
    d = Path.cwd()
    for p in (d, *d.parents):
        if (p / "bin").is_dir() and (p / "Makefile").exists():
            return p
    return Path(__file__).resolve().parent.parent


def ensure(*dirs) -> None:
    """mkdir -p each path (accepts str or Path)."""
    for d in dirs:
        Path(d).mkdir(parents=True, exist_ok=True)


# --- first-run state: has `vsterm bootstrap` been run? -----------------------------------
def bootstrap_stamp() -> Path:
    return home() / ".bootstrapped"


def mark_bootstrapped() -> None:
    """Record that `vsterm bootstrap` has run (used to silence the first-run hint)."""
    stamp = bootstrap_stamp()
    stamp.parent.mkdir(parents=True, exist_ok=True)
    stamp.write_text(_pkg_version())


def bootstrapped() -> bool:
    """True once `vsterm bootstrap` has run — or if the managed VS Code is already present (so a
    pre-existing setup that predates the stamp, or one done via `make code`, isn't nagged)."""
    return bootstrap_stamp().exists() or (repo_root() / "vendor" / "code").is_dir()
