"""Shared VS Code extension set: install the declared manifest into ~/.vsterm/extensions, or freeze
the installed set back to the manifest. The Python home of bin/install-extensions +
bin/freeze-extensions.

The installed BINARIES live out of the repo (paths.extensions_dir(), the --extensions-dir shared by
all specs). The MANIFEST has two roots, mirroring specs: the user's `~/.vsterm/extensions.txt`
(out of the repo — survives upgrades; what `freeze` writes by default) takes precedence over the
SHIPPED `repo/extensions.txt` (version-controlled defaults, re-overlaid on every vsterm upgrade).
A maintainer updates the shipped defaults with `freeze --repo`.
"""
import shutil
import subprocess
import sys

from vsterm import paths
from vsterm.console import console


def shipped_manifest():
    """The DECLARED defaults shipped with vsterm (repo/runtime extensions.txt) — re-overlaid on upgrade."""
    return paths.repo_root() / "extensions.txt"


def user_manifest():
    """The user's out-of-repo manifest override (~/.vsterm/extensions.txt) — survives upgrades."""
    return paths.user_extensions_manifest()


def manifest_path():
    """The EFFECTIVE manifest to READ: the user override if present, else the shipped defaults."""
    u = user_manifest()
    return u if u.is_file() else shipped_manifest()


def declared():
    """Extension ids from the manifest (one per line; `#` comments and blank lines stripped)."""
    p = manifest_path()
    if not p.is_file():
        return []
    return [s for s in (ln.split("#", 1)[0].strip() for ln in p.read_text().splitlines()) if s]


def _code_bin():
    """The managed vsterm VS Code if set up, else $CODE / system `code` (reuses version's resolver)."""
    from vsterm.version import _code_binary

    return _code_binary(str(paths.repo_root()))


def _say(style, msg):
    console.print(msg, style=style, markup=False, highlight=False)


def _migrate_legacy():
    """One-time: move a legacy in-repo extensions/ dir to ~/.vsterm/extensions (preserving the
    already-installed set, incl. the custom-css extension). Runs while the new dir is absent OR
    empty — `bin/launch` may have created an empty one first, which must not block the move."""
    new = paths.extensions_dir()
    if new.exists() and any(new.iterdir()):
        return  # new already populated — nothing to migrate
    legacy = paths.repo_root() / "extensions"
    if not (legacy.is_dir() and not legacy.is_symlink() and any(legacy.iterdir())):
        return
    if new.exists():  # empty placeholder (e.g. from a prior launch) — clear the way for the move
        new.rmdir()
    paths.ensure(new.parent)
    shutil.move(str(legacy), str(new))
    _say("info", f"extensions: migrated legacy {legacy} -> {new}")


def install(force=True):
    """Install every declared extension into the shared extensions dir. Idempotent."""
    _migrate_legacy()
    extdir, udd = paths.extensions_dir(), paths.cli_udd()
    paths.ensure(extdir, udd)
    exts = declared()
    if not exts:
        _say("warn", f"extensions: no extensions in {manifest_path()} — nothing to install")
        return 0
    code = _code_bin()
    rc = 0
    for ext in exts:
        _say("info", f">> installing {ext}")
        cmd = [code, "--user-data-dir", str(udd), "--extensions-dir", str(extdir),
               "--install-extension", ext]
        if force:
            cmd.append("--force")
        rc = subprocess.call(cmd) or rc
    if rc == 0:
        _say("good", f"extensions: installed {len(exts)} into {extdir}")
    return rc


def freeze(repo=False):
    """Snapshot the installed set into the manifest. Default target is the USER manifest
    (~/.vsterm/extensions.txt) so an installed user's set survives upgrades; `repo=True` writes the
    SHIPPED repo/extensions.txt instead (for a maintainer committing the defaults)."""
    _migrate_legacy()
    extdir, udd = paths.extensions_dir(), paths.cli_udd()
    paths.ensure(extdir, udd)
    out = subprocess.run(
        [_code_bin(), "--user-data-dir", str(udd), "--extensions-dir", str(extdir),
         "--list-extensions"],
        capture_output=True, text=True,
    )
    if out.returncode != 0:
        _say("bad", f"extensions: `code --list-extensions` failed:\n{(out.stderr or '').strip()}")
        return out.returncode
    target = shipped_manifest() if repo else user_manifest()
    paths.ensure(target.parent)
    target.write_text(out.stdout)
    listed = [ln for ln in out.stdout.splitlines() if ln.strip()]
    _say("good", f"extensions: froze {len(listed)} -> {target}")
    for ln in listed:
        console.print(f"  {ln}", highlight=False)
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    op = argv[0] if argv else "install"
    if op in ("-h", "--help"):
        print("usage: python -m vsterm.extensions {install|freeze [--repo]|list}")
        return 0
    if op == "install":
        return install()
    if op == "freeze":
        return freeze(repo="--repo" in argv)
    if op == "list":
        for e in declared():
            print(e)
        return 0
    _say("bad", f"extensions: unknown op '{op}' (want install|freeze|list)")
    return 2


if __name__ == "__main__":
    sys.exit(main())
