"""vsterm-managed VS Code — a PRIVATE copy of the VS Code app that vsterm owns and patches, so
custom CSS (incl. per-quadrant editor-group coloring, which has no settings API) works WITHOUT
touching the system install and WITHOUT any per-window "Enable Custom CSS and JS" command.

ONE copy, shared by ALL specs: it's the application; specs differ only by their --user-data-dir
(see bin/launch). The system install is never read, written, or assumed. Cross-platform best
effort: Linux is the primary target; macOS is supported best-effort.

DOWNLOAD vs PATCH are separate workflows:
  - download is heavy + idempotent  -> gated once by `vsterm bootstrap` / `make code`.
  - patch is cheap + idempotent      -> bin/launch re-applies it on EVERY launch, so editing
    User/vsterm.css just needs a relaunch (no re-download).

CLI (via `python -m vsterm.managed_code`, wrapped by bin/managed-code):
  path      print the managed `code` CLI path (exit 1 if not set up)
  download  download + extract the app if missing  (FORCE=1 re-downloads)
  patch     (re)inline User/vsterm.css into the managed workbench.html
  setup     download + patch (one-shot)
  info      print resolved os/arch/version/paths

Pin a version with VSTERM_CODE_VERSION (default: the locally-installed `code` version when
present, else "latest" — so the managed copy matches what you run).
"""
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

from vsterm import paths
from vsterm.bootstrap import _download  # shared urllib fetcher (UA header avoids GitHub/CDN 403s)
from vsterm.console import console


def _say(style, msg):
    console.print(msg, style=style, markup=False, highlight=False)


# --- repo-relative locations (resolved at call time; repo_root may be dev/runtime/seed) --------
def _vendor():
    return paths.repo_root() / "vendor" / "code"


def _css():
    return paths.repo_root() / "User" / "vsterm.css"


def _js():
    return paths.repo_root() / "User" / "vsterm-hover.js"


def _live_css_js():
    """The renderer applier that hot-swaps CSS live (no window reload) — see User/vsterm-live-css.js."""
    return paths.repo_root() / "User" / "vsterm-live-css.js"


def _heat_js():
    """The renderer that paints tab "heat" from terminal activity — see User/vsterm-heat.js."""
    return paths.repo_root() / "User" / "vsterm-heat.js"


def _grids_js():
    """The renderer that builds the 4x4 Tabler icon-grid scaffolds — see User/vsterm-grids.js."""
    return paths.repo_root() / "User" / "vsterm-grids.js"


def _toolbox_js():
    """Shared Toolbox model (window.VSTERM_TOOLBOX) — the single source of truth the grids read; the
    extension requires the same file. Injected BEFORE vsterm-grids.js. See User/vsterm-toolbox.js."""
    return paths.repo_root() / "User" / "vsterm-toolbox.js"


# --- platform + layout detection ---------------------------------------------------------------
def _detect():
    """(os, arch, platform_token, archive). Raises RuntimeError on an unsupported OS/arch."""
    sysname = platform.system()
    if sysname == "Linux":
        osname = "linux"
    elif sysname == "Darwin":
        osname = "darwin"
    else:
        raise RuntimeError(f"managed-code: unsupported OS '{sysname}'")
    m = platform.machine().lower()
    if m in ("x86_64", "amd64"):
        arch = "x64"
    elif m in ("aarch64", "arm64"):
        arch = "arm64"
    else:
        raise RuntimeError(f"managed-code: unsupported arch '{m}'")
    if osname == "darwin":
        return osname, arch, "darwin-universal", "zip"  # universal build covers x64 + arm64
    return osname, arch, f"linux-{arch}", "targz"


def _app_paths(osname):
    """(app, code_bin, workbench.html, product.json) inside the vendored copy (layout differs by OS)."""
    vendor = _vendor()
    if osname == "darwin":
        app = vendor / "Visual Studio Code.app" / "Contents" / "Resources" / "app"
        code_bin = app / "bin" / "code"
    else:
        app = vendor / "resources" / "app"
        code_bin = vendor / "bin" / "code"
    wb = app / "out" / "vs" / "code" / "electron-sandbox" / "workbench" / "workbench.html"
    product = app / "product.json"
    return app, code_bin, wb, product


def code_path():
    """The managed `code` binary path if it's set up + executable, else None (the `path` command,
    callable in-process — used by vsterm.signal / vsterm.version instead of shelling to the wrapper)."""
    try:
        osname, _, _, _ = _detect()
    except RuntimeError:
        return None
    _, code_bin, _, _ = _app_paths(osname)
    return str(code_bin) if (code_bin.is_file() and os.access(code_bin, os.X_OK)) else None


def _resolve_version():
    ver = os.environ.get("VSTERM_CODE_VERSION", "")
    if not ver and shutil.which("code"):
        try:
            out = subprocess.run(["code", "--version"], capture_output=True, text=True, timeout=10).stdout
            ver = (out.splitlines() or [""])[0].strip()
        except Exception:
            ver = ""
    return ver or "latest"


# --- download + extract ------------------------------------------------------------------------
def _download_extract(platform_token, archive, version):
    """Fetch + extract the app into vendor/code (replacing any prior copy). curl-free (urllib)."""
    vendor = _vendor()
    url = f"https://update.code.visualstudio.com/{version}/{platform_token}/stable"
    _say("good", f"managed-code: downloading VS Code ({version}, {platform_token}) ...")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        if archive == "zip":
            arc = tmp / "code.zip"
            _download(url, arc)
            shutil.rmtree(vendor, ignore_errors=True)
            vendor.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(arc) as z:
                z.extractall(vendor)  # macOS: zipfile may drop exec bits — restored below
        else:
            arc = tmp / "code.tgz"
            _download(url, arc)
            extracted = tmp / "x"
            extracted.mkdir()
            with tarfile.open(arc) as t:
                t.extractall(extracted)  # tar preserves mode + symlinks
            # drop the single top-level dir (the bash version did `tar --strip-components=1`)
            tops = list(extracted.iterdir())
            src = tops[0] if len(tops) == 1 and tops[0].is_dir() else extracted
            shutil.rmtree(vendor, ignore_errors=True)
            vendor.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(vendor))
    (vendor / ".vsterm-code-version").write_text(version + "\n")
    _say("good", f"managed-code: installed -> {vendor}")


def _ensure_download(osname, platform_token, archive):
    _, code_bin, _, _ = _app_paths(osname)
    if code_bin.is_file() and os.access(code_bin, os.X_OK) and os.environ.get("FORCE") != "1":
        _say("info", f"managed-code: already installed ({_vendor()}) — skipping download (FORCE=1 to re-download)")
        return
    _download_extract(platform_token, archive, _resolve_version())
    if archive == "zip":  # ensure the macOS code CLI is executable even if the zip dropped the bit
        _, code_bin, _, _ = _app_paths(osname)
        if code_bin.is_file():
            code_bin.chmod(code_bin.stat().st_mode | 0o755)


# --- patch (inline CSS/JS into workbench.html) -------------------------------------------------
def _write_atomic(path, data):
    """write+rename so concurrent launches re-patching the same file can't tear it (the patch is
    deterministic, so racers produce identical bytes; rename is atomic)."""
    path = Path(path)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".vsterm-tmp-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


_CSS_BLOCK = re.compile(r'\n*<!-- vsterm injected CSS -->\s*<style id="vsterm-css".*?</style>', re.S)
_JS_BLOCK = re.compile(r'\n*<!-- vsterm injected JS -->\s*<script id="vsterm-js".*?</script>', re.S)
_LIVECSS_BLOCK = re.compile(
    r'\n*<!-- vsterm injected live-css -->\s*<script id="vsterm-live-css-js".*?</script>', re.S)
_HEAT_BLOCK = re.compile(
    r'\n*<!-- vsterm injected heat -->\s*<script id="vsterm-heat-js".*?</script>', re.S)
_GRIDS_BLOCK = re.compile(
    r'\n*<!-- vsterm injected grids -->\s*<script id="vsterm-grids-js".*?</script>', re.S)
_TOOLBOX_BLOCK = re.compile(
    r'\n*<!-- vsterm injected toolbox -->\s*<script id="vsterm-toolbox-js".*?</script>', re.S)


def patch_workbench():
    """Inline User/vsterm.css (and vsterm-hover.js, if present) into the managed workbench.html and
    drop that file's checksum from product.json (so VS Code doesn't flag the copy as "corrupt").
    Idempotent: strips any prior injection first, so re-patching never accumulates."""
    osname, _, _, _ = _detect()
    _, _, wb, product = _app_paths(osname)
    if not wb.is_file():
        raise RuntimeError("managed-code: no managed workbench.html — run 'managed-code setup'")
    css = _css()
    if not css.is_file():
        raise RuntimeError(f"managed-code: missing {css}")
    html = wb.read_text(encoding="utf-8")
    css_text = css.read_text(encoding="utf-8")
    js = _js()
    js_text = js.read_text(encoding="utf-8") if js.exists() else ""
    live = _live_css_js()
    live_text = live.read_text(encoding="utf-8") if live.exists() else ""
    heat = _heat_js()
    heat_text = heat.read_text(encoding="utf-8") if heat.exists() else ""
    grids = _grids_js()
    grids_text = grids.read_text(encoding="utf-8") if grids.exists() else ""
    toolbox = _toolbox_js()
    toolbox_text = toolbox.read_text(encoding="utf-8") if toolbox.exists() else ""
    html = _CSS_BLOCK.sub("", html)  # global: remove ALL prior injections, however laid out
    html = _JS_BLOCK.sub("", html)
    html = _LIVECSS_BLOCK.sub("", html)
    html = _HEAT_BLOCK.sub("", html)
    html = _GRIDS_BLOCK.sub("", html)
    html = _TOOLBOX_BLOCK.sub("", html)
    if "</head>" not in html:
        raise RuntimeError("managed-code patch: no </head> in workbench.html")
    # Inline baseline: correct styling on first paint (and a fallback if the live applier can't run).
    inject = f'\n<!-- vsterm injected CSS -->\n<style id="vsterm-css">\n{css_text}\n</style>\n'
    # Also serve User/vsterm.css as a same-origin FILE next to workbench.html so the live applier can
    # fetch it (connect-src 'self') and hot-swap CSS on edit WITHOUT a window reload (no shell restart).
    _write_atomic(wb.parent / "vsterm.css", css_text)
    if js_text.strip():
        # pane focus-follows-mouse (User/vsterm-hover.js). The workbench CSP is `script-src 'self'`
        # (no 'unsafe-inline'), so an inline <script> is blocked — serve it as a same-origin FILE
        # next to workbench.html and reference it relatively ('self' allows that).
        _write_atomic(wb.parent / "vsterm-hover.js", js_text)
        inject += '<!-- vsterm injected JS -->\n<script id="vsterm-js" src="./vsterm-hover.js"></script>\n'
    if live_text.strip():
        # live CSS hot-swap (User/vsterm-live-css.js): same same-origin-script trick as hover.js.
        _write_atomic(wb.parent / "vsterm-live-css.js", live_text)
        inject += ('<!-- vsterm injected live-css -->\n'
                   '<script id="vsterm-live-css-js" src="./vsterm-live-css.js"></script>\n')
    if heat_text.strip():
        # tab-heat (User/vsterm-heat.js): same same-origin-script trick; self-gates per spec.
        _write_atomic(wb.parent / "vsterm-heat.js", heat_text)
        inject += ('<!-- vsterm injected heat -->\n'
                   '<script id="vsterm-heat-js" src="./vsterm-heat.js"></script>\n')
    if toolbox_text.strip():
        # shared Toolbox model (User/vsterm-toolbox.js) — MUST load before grids.js (sets window.VSTERM_TOOLBOX).
        _write_atomic(wb.parent / "vsterm-toolbox.js", toolbox_text)
        inject += ('<!-- vsterm injected toolbox -->\n'
                   '<script id="vsterm-toolbox-js" src="./vsterm-toolbox.js"></script>\n')
    if grids_text.strip():
        # icon-grid scaffolds (User/vsterm-grids.js): same same-origin-script trick; builds DOM grids.
        _write_atomic(wb.parent / "vsterm-grids.js", grids_text)
        inject += ('<!-- vsterm injected grids -->\n'
                   '<script id="vsterm-grids-js" src="./vsterm-grids.js"></script>\n')
    _write_atomic(wb, html.replace("</head>", inject + "</head>", 1))
    try:  # remove ONLY the workbench.html checksum we invalidated; leave the rest intact
        p = json.loads(product.read_text(encoding="utf-8"))
        cs = p.get("checksums") or {}
        if cs.pop("vs/code/electron-sandbox/workbench/workbench.html", None) is not None:
            p["checksums"] = cs
            _write_atomic(product, json.dumps(p, indent=2))
    except Exception as e:
        _say("warn", f"managed-code patch: could not adjust product.json checksums ({e})")
    _say("good", "managed-code: patched workbench.html with User/vsterm.css")


# --- CLI ---------------------------------------------------------------------------------------
def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "path"
    if cmd in ("-h", "--help"):
        print("usage: managed-code {path|download|setup|patch|info}")
        return 0
    try:
        osname, arch, platform_token, archive = _detect()
    except RuntimeError as e:
        _say("bad", str(e))
        return 1
    _, code_bin, wb, product = _app_paths(osname)
    try:
        if cmd == "path":
            p = code_path()
            if not p:
                return 1  # silent: callers use `|| true` to detect "not set up"
            print(p)
            return 0
        if cmd == "download":
            _ensure_download(osname, platform_token, archive)
            return 0
        if cmd == "setup":
            _ensure_download(osname, platform_token, archive)
            patch_workbench()
            _say("info", "managed-code: bin/launch re-applies the CSS patch on every launch")
            return 0
        if cmd == "patch":
            patch_workbench()
            return 0
        if cmd == "info":
            ver = _resolve_version()
            print(f"os={osname} arch={arch} platform={platform_token} archive={archive} version={ver}")
            print(f"vendor={_vendor()}")
            installed = code_bin.is_file() and os.access(code_bin, os.X_OK)
            print(f"code_bin={code_bin}{'' if installed else '  (not installed)'}")
            print(f"workbench={wb}")
            return 0
    except RuntimeError as e:
        _say("bad", str(e))
        return 1
    _say("bad", f"managed-code: unknown command '{cmd}' (path|download|setup|patch|info)")
    return 1


if __name__ == "__main__":
    sys.exit(main())
