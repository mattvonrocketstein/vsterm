"""vsterm-managed shell-prompt backends — PRIVATE copies of starship and/or oh-my-posh that vsterm
owns under vendor/, so per-spec prompts work without a system install. Mirrors vsterm.managed_code
(vendored, idempotent) and reuses bootstrap's curl-free urllib fetcher. Terminals pick these up via
User/vsterm-prompt.bash; a spec opts in with `prompt: {backend, config}` (see vsterm/prompt.py,
vsterm/layout.py).

CLI (via `python -m vsterm.managed_prompt`, wrapped by bin/managed-prompt):
  path <starship|oh-my-posh>   print the vendored binary path (exit 1 if absent)
  download <backend>           download one backend if missing  (FORCE=1 re-fetch)
  setup [backends...]          download the named backends (default: both)
  info                         print resolved os/arch + per-backend install state

Pin a version with STARSHIP_VERSION / OMP_VERSION (default: latest).
"""
import os
import platform
import sys
import tarfile
import tempfile
from pathlib import Path

from vsterm import paths
from vsterm.bootstrap import _download  # shared urllib fetcher (UA header avoids GitHub 403s)
from vsterm.console import console

BACKENDS = ("starship", "oh-my-posh")


def _say(style, msg):
    console.print(msg, style=style, markup=False, highlight=False)


def _vendor():
    return paths.repo_root() / "vendor"


def _detect():
    """(os, arch) as starship/omp asset tokens. Raises RuntimeError on an unsupported OS/arch."""
    sysname = platform.system()
    if sysname == "Linux":
        osname = "linux"
    elif sysname == "Darwin":
        osname = "darwin"
    else:
        raise RuntimeError(f"managed-prompt: unsupported OS '{sysname}'")
    m = platform.machine().lower()
    if m in ("x86_64", "amd64"):
        arch = "x64"
    elif m in ("aarch64", "arm64"):
        arch = "arm64"
    else:
        raise RuntimeError(f"managed-prompt: unsupported arch '{m}'")
    return osname, arch


def bin_path(backend):
    """The vendored binary path for a backend (no existence check)."""
    if backend == "starship":
        return _vendor() / "starship" / "starship"
    if backend == "oh-my-posh":
        return _vendor() / "oh-my-posh" / "oh-my-posh"
    raise RuntimeError(f"managed-prompt: unknown backend '{backend}' (starship|oh-my-posh)")


def asset_url(backend, osname, arch):
    """The GitHub release-asset URL for a backend on this OS/arch."""
    if backend == "starship":
        ver = os.environ.get("STARSHIP_VERSION", "latest")
        triple = {
            ("linux", "x64"): "x86_64-unknown-linux-gnu",
            ("linux", "arm64"): "aarch64-unknown-linux-musl",
            ("darwin", "x64"): "x86_64-apple-darwin",
            ("darwin", "arm64"): "aarch64-apple-darwin",
        }[(osname, arch)]
        asset = f"starship-{triple}.tar.gz"
        base = "https://github.com/starship/starship/releases"
        return f"{base}/latest/download/{asset}" if ver == "latest" \
            else f"{base}/download/{ver}/{asset}"
    if backend == "oh-my-posh":
        ver = os.environ.get("OMP_VERSION", "latest")
        arch_tok = {"x64": "amd64", "arm64": "arm64"}[arch]
        asset = f"posh-{osname}-{arch_tok}"
        base = "https://github.com/JanDeDobbeleer/oh-my-posh/releases"
        return f"{base}/latest/download/{asset}" if ver == "latest" \
            else f"{base}/download/{ver}/{asset}"
    raise RuntimeError(f"managed-prompt: unknown backend '{backend}'")


def _install_exe(src, dest):
    """Copy src -> dest with mode 0755 (like `install -m 0755`)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    data = Path(src).read_bytes()
    dest.write_bytes(data)
    dest.chmod(0o755)


def download_one(backend, osname, arch):
    """Download + install one backend's binary into vendor/. No-op if present (FORCE=1 re-fetches)."""
    dest = bin_path(backend)
    if dest.is_file() and os.access(dest, os.X_OK) and os.environ.get("FORCE") != "1":
        _say("info", f"managed-prompt: {backend} already installed ({dest}) — skipping (FORCE=1 to re-fetch)")
        return
    url = asset_url(backend, osname, arch)
    _say("good", f"managed-prompt: downloading {backend} ({osname}/{arch}) ...")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        if backend == "starship":  # tar.gz containing a single `starship` binary
            arc = tmp / "starship.tar.gz"
            _download(url, arc)
            with tarfile.open(arc) as t:
                t.extract("starship", tmp)
            _install_exe(tmp / "starship", dest)
        else:  # oh-my-posh: a raw binary asset
            raw = tmp / "oh-my-posh"
            _download(url, raw)
            _install_exe(raw, dest)
    _say("good", f"managed-prompt: installed {backend} -> {dest}")


def _installed(backend):
    p = bin_path(backend)
    return p.is_file() and os.access(p, os.X_OK)


# --- CLI ---------------------------------------------------------------------------------------
def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "info"
    if cmd in ("-h", "--help"):
        print("usage: managed-prompt {path <backend>|download <backend>|setup [backends...]|info}")
        return 0
    try:
        if cmd == "path":
            if len(argv) < 2:
                _say("bad", "usage: managed-prompt path <starship|oh-my-posh>")
                return 2
            p = bin_path(argv[1])
            if not _installed(argv[1]):
                return 1  # silent: callers use `|| ...` to fall back to download
            print(p)
            return 0
        osname, arch = _detect()
        if cmd == "download":
            if len(argv) < 2:
                _say("bad", "usage: managed-prompt download <backend>")
                return 2
            download_one(argv[1], osname, arch)
            return 0
        if cmd == "setup":
            targets = [a for a in argv[1:] if not a.startswith("-")] or list(BACKENDS)
            for b in targets:
                download_one(b, osname, arch)
            _say("info", "managed-prompt: a spec uses these via User/vsterm-prompt.bash when it sets a prompt")
            return 0
        if cmd == "info":
            print(f"os={osname} arch={arch}")
            for b in BACKENDS:
                p = bin_path(b)
                print(f"{b:<12} {p}{'' if _installed(b) else '  (not installed)'}")
            return 0
    except RuntimeError as e:
        _say("bad", str(e))
        return 1
    except KeyError:  # _detect produced an (os,arch) with no asset mapping
        _say("bad", f"managed-prompt: no {cmd} asset for this platform")
        return 1
    _say("bad", f"managed-prompt: unknown command '{cmd}' (path|download|setup|info)")
    return 1


if __name__ == "__main__":
    sys.exit(main())
