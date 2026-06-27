"""Version bump for `make release` — rewrites the single source of truth, vsterm/__init__.py.

`python -m vsterm.release` prints the current version; `python -m vsterm.release X.Y.Z` validates and
sets it. The Makefile `release` target wraps this with tests, a git commit + tag + push; the tagged
push then drives `.github/workflows/release.yml`, which builds the wheel/sdist and publishes the
GitHub Release (watched to completion by `make release-watch`).
"""
import re
import sys

# lenient: X.Y.Z with an optional PEP 440 / pre-release suffix (e.g. 1.2.3, 0.2.0rc1, 1.0.0.dev1).
_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+([.\-+a-zA-Z0-9]*)$")


def init_path():
    from vsterm import paths

    return paths.repo_root() / "vsterm" / "__init__.py"


def current():
    from vsterm import __version__

    return __version__


def set_version(version):
    """Validate `version` and rewrite __version__ in vsterm/__init__.py. Returns the version."""
    if not _VERSION_RE.match(version):
        raise ValueError(f"bad version '{version}' — want X.Y.Z (optionally with a suffix)")
    p = init_path()
    text = p.read_text()
    new, n = re.subn(r"""(__version__\s*=\s*)["'][^"']*["']""", r'\1"%s"' % version, text)
    if n != 1:
        raise RuntimeError(f"could not find a single __version__ assignment in {p}")
    p.write_text(new)
    return version


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(current() if not argv else "usage: python -m vsterm.release [X.Y.Z]")
        return 0
    try:
        v = set_version(argv[0])
    except Exception as e:
        print(f"release: {e}", file=sys.stderr)
        return 2
    print(f"release: version -> {v}  ({init_path()})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
