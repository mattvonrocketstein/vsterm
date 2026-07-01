"""vsterm.managed_code — detection, the workbench CSS/JS patch (idempotent), and download/extract.

Network is never touched: _download is monkeypatched to drop a fixture archive.
"""
import io
import json
import os
import tarfile

import pytest

from vsterm import managed_code as mc


@pytest.fixture
def fake_tree(tmp_path, monkeypatch):
    """A repo_root with User/vsterm.css + vsterm-hover.js and a linux-layout vendored workbench."""
    monkeypatch.setattr(mc.paths, "repo_root", lambda: tmp_path)
    (tmp_path / "User").mkdir()
    (tmp_path / "User" / "vsterm.css").write_text("body { color: tokyo; }")
    (tmp_path / "User" / "vsterm-hover.js").write_text("/* hover */ console.log(1)")
    (tmp_path / "User" / "vsterm-live-css.js").write_text("/* live-css */ console.log(2)")
    (tmp_path / "User" / "vsterm-heat.js").write_text("/* heat */ console.log(3)")
    app = tmp_path / "vendor" / "code" / "resources" / "app"
    wbdir = app / "out" / "vs" / "code" / "electron-sandbox" / "workbench"
    wbdir.mkdir(parents=True)
    (wbdir / "workbench.html").write_text("<html><head><title>x</title></head><body></body></html>")
    (app / "product.json").write_text(json.dumps({
        "checksums": {"vs/code/electron-sandbox/workbench/workbench.html": "deadbeef", "other": "keep"}}))
    return tmp_path


# --- detection ---------------------------------------------------------------------------------
def test_detect_linux_x64(monkeypatch):
    monkeypatch.setattr(mc.platform, "system", lambda: "Linux")
    monkeypatch.setattr(mc.platform, "machine", lambda: "x86_64")
    assert mc._detect() == ("linux", "x64", "linux-x64", "targz")


def test_detect_darwin_is_universal_zip(monkeypatch):
    monkeypatch.setattr(mc.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(mc.platform, "machine", lambda: "arm64")
    assert mc._detect() == ("darwin", "arm64", "darwin-universal", "zip")


def test_detect_unsupported_raises(monkeypatch):
    monkeypatch.setattr(mc.platform, "system", lambda: "Plan9")
    with pytest.raises(RuntimeError):
        mc._detect()


# --- patch -------------------------------------------------------------------------------------
def test_patch_injects_css_and_js_and_drops_checksum(fake_tree, monkeypatch):
    monkeypatch.setattr(mc.platform, "system", lambda: "Linux")
    monkeypatch.setattr(mc.platform, "machine", lambda: "x86_64")
    mc.patch_workbench()
    _, _, wb, product = mc._app_paths("linux")
    html = wb.read_text()
    assert html.count('<style id="vsterm-css">') == 1
    assert "body { color: tokyo; }" in html
    assert html.count('<script id="vsterm-js"') == 1
    assert (wb.parent / "vsterm-hover.js").read_text().startswith("/* hover */")
    # live CSS hot-swap: vsterm.css served same-origin next to workbench.html + the applier injected
    assert (wb.parent / "vsterm.css").read_text() == "body { color: tokyo; }"
    assert html.count('<script id="vsterm-live-css-js"') == 1
    assert (wb.parent / "vsterm-live-css.js").read_text().startswith("/* live-css */")
    # tab-heat: served same-origin next to workbench.html + applier injected
    assert html.count('<script id="vsterm-heat-js"') == 1
    assert (wb.parent / "vsterm-heat.js").read_text().startswith("/* heat */")
    cs = json.loads(product.read_text())["checksums"]
    assert "vs/code/electron-sandbox/workbench/workbench.html" not in cs  # invalidated one removed
    assert cs["other"] == "keep"                                          # the rest untouched


def test_patch_is_idempotent(fake_tree, monkeypatch):
    monkeypatch.setattr(mc.platform, "system", lambda: "Linux")
    monkeypatch.setattr(mc.platform, "machine", lambda: "x86_64")
    mc.patch_workbench()
    mc.patch_workbench()  # re-patch must strip the prior injection, not stack a second copy
    _, _, wb, _ = mc._app_paths("linux")
    html = wb.read_text()
    assert html.count('id="vsterm-css"') == 1
    assert html.count('id="vsterm-js"') == 1
    assert html.count('id="vsterm-live-css-js"') == 1   # live-css applier not stacked either
    assert html.count('id="vsterm-heat-js"') == 1       # heat applier not stacked either
    assert html.count("</head>") == 1


def test_patch_without_js_only_injects_css(fake_tree, monkeypatch):
    (fake_tree / "User" / "vsterm-hover.js").unlink()  # no hover JS present
    monkeypatch.setattr(mc.platform, "system", lambda: "Linux")
    monkeypatch.setattr(mc.platform, "machine", lambda: "x86_64")
    mc.patch_workbench()
    _, _, wb, _ = mc._app_paths("linux")
    html = wb.read_text()
    assert 'id="vsterm-css"' in html and 'id="vsterm-js"' not in html


def test_patch_errors_when_not_downloaded(tmp_path, monkeypatch):
    monkeypatch.setattr(mc.paths, "repo_root", lambda: tmp_path)  # no vendored workbench
    monkeypatch.setattr(mc.platform, "system", lambda: "Linux")
    monkeypatch.setattr(mc.platform, "machine", lambda: "x86_64")
    with pytest.raises(RuntimeError, match="no managed workbench"):
        mc.patch_workbench()


# --- main() command surface --------------------------------------------------------------------
def test_main_path_exits_1_when_absent(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(mc.paths, "repo_root", lambda: tmp_path)
    monkeypatch.setattr(mc.platform, "system", lambda: "Linux")
    monkeypatch.setattr(mc.platform, "machine", lambda: "x86_64")
    assert mc.main(["path"]) == 1
    assert capsys.readouterr().out == ""  # silent, so `$(... || true)` captures nothing


def test_main_path_prints_when_present(fake_tree, monkeypatch, capsys):
    monkeypatch.setattr(mc.platform, "system", lambda: "Linux")
    monkeypatch.setattr(mc.platform, "machine", lambda: "x86_64")
    _, code_bin, _, _ = mc._app_paths("linux")
    code_bin.parent.mkdir(parents=True, exist_ok=True)
    code_bin.write_text("#!/bin/sh\n")
    code_bin.chmod(0o755)
    assert mc.main(["path"]) == 0
    assert capsys.readouterr().out.strip() == str(code_bin)


# --- download + strip-components-1 extract ------------------------------------------------------
def test_download_extract_strips_top_level_dir(fake_tree, monkeypatch):
    # build a fake tarball laid out like VS Code's: a single top-level dir we must strip
    def fake_download(url, dest):
        with tarfile.open(dest, "w:gz") as t:
            for name, data in [("VSCode-linux-x64/bin/code", b"#!/bin/sh\n"),
                               ("VSCode-linux-x64/resources/app/product.json", b"{}")]:
                info = tarfile.TarInfo(name)
                info.size = len(data)
                info.mode = 0o755
                t.addfile(info, io.BytesIO(data))

    monkeypatch.setattr(mc, "_download", fake_download)
    mc._download_extract("linux-x64", "targz", "1.2.3")
    vendor = fake_tree / "vendor" / "code"
    assert (vendor / "bin" / "code").is_file()                 # top-level "VSCode-linux-x64/" stripped
    assert (vendor / "resources" / "app" / "product.json").is_file()
    assert (vendor / ".vsterm-code-version").read_text().strip() == "1.2.3"
