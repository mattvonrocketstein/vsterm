"""`vsterm bootstrap` — one-shot setup of everything `make init` used to do, in Python, with shared
state under ~/.vsterm. Idempotent; best-effort per step (warn + continue, like the Makefile).

Steps: process-compose, code (managed VS Code), font (Nerd Font), extensions. Prompt backends are
opt-in (--prompt / the `prompt` step). All downloads are now pure Python (urllib + tar/zip — no
curl/unzip dependency): the simple ones live here; the heavier, repo-coupled installers live in
vsterm.managed_code (download + workbench patch) and vsterm.managed_prompt (starship/oh-my-posh).
"""
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from vsterm import paths
from vsterm.console import console

DEFAULT_STEPS = ["sandboxes", "shims", "process-compose", "code", "font", "extensions"]


def _say(style, msg):
    console.print(msg, style=style, markup=False, highlight=False)


# --- platform + release-URL builders (pure; unit-tested without network) -----------------
def _plat():
    """(os, arch) release tokens, e.g. ('linux'|'darwin', 'amd64'|'arm64'|'386'|'arm')."""
    osname = platform.system().lower()  # linux / darwin
    arch = {
        "x86_64": "amd64", "amd64": "amd64",
        "aarch64": "arm64", "arm64": "arm64",
        "i386": "386", "i686": "386",
        "armv7l": "arm", "armv6l": "arm", "arm": "arm",
    }.get(platform.machine().lower(), platform.machine().lower())
    return osname, arch


def _pc_url(version="latest"):
    """process-compose release tarball URL for this platform."""
    osname, arch = _plat()
    asset = f"process-compose_{osname}_{arch}.tar.gz"
    base = "https://github.com/F1bonacc1/process-compose/releases"
    return f"{base}/latest/download/{asset}" if version == "latest" \
        else f"{base}/download/{version}/{asset}"


def _nerd_url(font="JetBrainsMono", version="latest"):
    """Nerd Font release zip URL (font.zip; arch-independent)."""
    base = "https://github.com/ryanoasis/nerd-fonts/releases"
    return f"{base}/latest/download/{font}.zip" if version == "latest" \
        else f"{base}/download/{version}/{font}.zip"


def _download(url, dest):
    """Fetch url -> dest (follows redirects; UA header so GitHub release assets don't 403)."""
    req = urllib.request.Request(url, headers={"User-Agent": "vsterm-bootstrap"})
    with urllib.request.urlopen(req) as r, open(dest, "wb") as f:
        shutil.copyfileobj(r, f)


# --- steps -------------------------------------------------------------------------------
def process_compose():
    """Install process-compose to ~/.local/bin (override $PC_BINDIR). No-op if already on PATH."""
    if shutil.which("process-compose"):
        _say("good", f">> process-compose already installed: {shutil.which('process-compose')}")
        return 0
    version = os.environ.get("PC_VERSION", "latest")
    bindir = Path(os.environ.get("PC_BINDIR") or (Path.home() / ".local" / "bin"))
    osname, arch = _plat()
    url = _pc_url(version)
    _say("info", f">> installing process-compose ({osname}/{arch}, {version}) -> {bindir}")
    bindir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        tgz = Path(tmp) / "pc.tar.gz"
        try:
            _download(url, tgz)
        except Exception as e:
            _say("bad", f"!! download failed: {url} ({e})")
            return 1
        with tarfile.open(tgz) as t:
            t.extract("process-compose", tmp)  # single named member — no traversal risk
        target = bindir / "process-compose"
        shutil.copyfile(Path(tmp) / "process-compose", target)
        target.chmod(0o755)
    _say("good", f">> installed -> {bindir / 'process-compose'}")
    if str(bindir) not in os.environ.get("PATH", "").split(os.pathsep):
        _say("warn", f"!! note: {bindir} is not on PATH — add it so shells/sandboxes find it")
    return 0


def nerd_font():
    """Install a Nerd Font into ~/.local/share/fonts/vsterm-nerd (a fontconfig-scanned path, so
    Electron/VS Code find it). Idempotent. Override $NERD_FONT / $NERD_FONT_VERSION; FORCE=1 reinstalls."""
    font = os.environ.get("NERD_FONT", "JetBrainsMono")
    version = os.environ.get("NERD_FONT_VERSION", "latest")
    force = os.environ.get("FORCE") == "1"
    dest = Path.home() / ".local" / "share" / "fonts" / "vsterm-nerd"
    marker = dest / f".{font}.installed"
    if marker.is_file() and not force:
        _say("good", f">> Nerd Font '{font}' already installed ({dest}) — FORCE=1 to reinstall")
        return 0
    url = _nerd_url(font, version)
    _say("info", f">> downloading Nerd Font '{font}' ({version})")
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        zpath = Path(tmp) / "font.zip"
        try:
            _download(url, zpath)
        except Exception as e:
            _say("bad", f"!! download failed: {url} ({e})")
            return 1
        with zipfile.ZipFile(zpath) as z:
            members = [n for n in z.namelist() if n.lower().endswith(".ttf")] or z.namelist()
            for n in members:
                name = os.path.basename(n)
                if not name:  # skip directory entries
                    continue
                with z.open(n) as src, open(dest / name, "wb") as out:
                    shutil.copyfileobj(src, out)
    marker.touch()
    if shutil.which("fc-cache"):
        subprocess.run(["fc-cache", "-f", str(dest)], capture_output=True)
    _say("good", f">> installed Nerd Font '{font}' -> {dest}")
    return 0


def managed_code():
    """Download + patch the managed VS Code (vsterm.managed_code: curl-free urllib + testable patch)."""
    from vsterm import managed_code as mc

    return mc.main(["setup"])


def managed_prompt():
    """Download the managed prompt backends (starship + oh-my-posh) via vsterm.managed_prompt."""
    from vsterm import managed_prompt as mp

    return mp.main(["setup"])


def extensions():
    """Install the shared extension set into ~/.vsterm/extensions."""
    from vsterm import extensions as ext_mod

    return ext_mod.install()


def sandboxes():
    """Consolidate legacy ~/.vsterm.<name> sandboxes into ~/.vsterm/sandboxes/ (stopped ones only)."""
    moved, skipped = paths.migrate_sandboxes()
    if moved:
        _say("good", f">> consolidated {len(moved)} sandbox(es) into {paths.home() / 'sandboxes'}: "
                     f"{', '.join(moved)} (persist specs re-seed on next launch)")
    if skipped:
        _say("warn", f">> left {len(skipped)} running sandbox(es) in place — stop them to migrate: "
                     f"{', '.join(skipped)}")
    if not (moved or skipped):
        _say("info", ">> sandboxes: nothing to consolidate")
    return 0


def cli_shims():
    """Write the stable `vsterm`/`vsterm-logs` shims into ~/.vsterm/bin (on spec terminals' PATH)."""
    d = paths.write_cli_shims()
    _say("good", f">> cli shims in {d} (vsterm, vsterm-logs)")
    return 0


STEP_FUNCS = {
    "sandboxes": sandboxes,
    "shims": cli_shims,
    "process-compose": process_compose,
    "code": managed_code,
    "font": nerd_font,
    "extensions": extensions,
    "prompt": managed_prompt,
}


def bootstrap(steps=None, prompt=False):
    """Run setup steps in order, best-effort (a failing step warns and the rest continue)."""
    steps = list(steps or DEFAULT_STEPS)
    if prompt and "prompt" not in steps:
        steps.append("prompt")
    unknown = [s for s in steps if s not in STEP_FUNCS]
    if unknown:
        _say("bad", f"bootstrap: unknown step(s) {', '.join(unknown)} (valid: {', '.join(STEP_FUNCS)})")
        return 2
    paths.ensure(paths.home())
    _say("info", f"bootstrap: {' '.join(steps)}  (home: {paths.home()})")
    failed = []
    for s in steps:
        try:
            if STEP_FUNCS[s]() not in (0, None):
                failed.append(s)
        except Exception as e:  # best-effort: one step's failure must not abort the rest
            _say("warn", f"bootstrap: step '{s}' failed ({e}) — continuing")
            failed.append(s)
    paths.mark_bootstrapped()  # record that setup ran (silences the first-run hint)
    if failed:
        _say("warn", f"bootstrap: completed with issues in: {', '.join(failed)}")
    else:
        _say("good", "bootstrap: all steps complete")
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("-h", "--help"):
        print("usage: vsterm bootstrap [step…] [--prompt]")
        print(f"  steps (default: {' '.join(DEFAULT_STEPS)}): {', '.join(STEP_FUNCS)}")
        return 0
    prompt = "--prompt" in argv
    steps = [a for a in argv if not a.startswith("-")]
    return bootstrap(steps or None, prompt=prompt)


if __name__ == "__main__":
    sys.exit(main())
