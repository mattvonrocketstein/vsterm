"""vsterm.managed_prompt — backend paths, the release-asset URL matrix, and download/install.

Network is never touched: _download is monkeypatched to drop a fixture asset.
"""
import io
import os
import tarfile

import pytest

from vsterm import managed_prompt as mp


@pytest.fixture(autouse=True)
def _repo(tmp_path, monkeypatch):
    monkeypatch.setattr(mp.paths, "repo_root", lambda: tmp_path)
    # asset URLs read *_VERSION env; default to latest unless a test sets them
    monkeypatch.delenv("STARSHIP_VERSION", raising=False)
    monkeypatch.delenv("OMP_VERSION", raising=False)
    monkeypatch.delenv("FORCE", raising=False)
    return tmp_path


def test_bin_path_mapping(tmp_path):
    assert mp.bin_path("starship") == tmp_path / "vendor" / "starship" / "starship"
    assert mp.bin_path("oh-my-posh") == tmp_path / "vendor" / "oh-my-posh" / "oh-my-posh"


def test_bin_path_unknown_raises():
    with pytest.raises(RuntimeError):
        mp.bin_path("fish")


@pytest.mark.parametrize("osname,arch,expect", [
    ("linux", "x64", "starship-x86_64-unknown-linux-gnu.tar.gz"),
    ("linux", "arm64", "starship-aarch64-unknown-linux-musl.tar.gz"),
    ("darwin", "x64", "starship-x86_64-apple-darwin.tar.gz"),
    ("darwin", "arm64", "starship-aarch64-apple-darwin.tar.gz"),
])
def test_starship_asset_urls(osname, arch, expect):
    url = mp.asset_url("starship", osname, arch)
    assert url.endswith(f"/latest/download/{expect}")


@pytest.mark.parametrize("osname,arch,asset", [
    ("linux", "x64", "posh-linux-amd64"),
    ("linux", "arm64", "posh-linux-arm64"),
    ("darwin", "x64", "posh-darwin-amd64"),
])
def test_omp_asset_urls(osname, arch, asset):
    assert mp.asset_url("oh-my-posh", osname, arch).endswith(f"/latest/download/{asset}")


def test_asset_url_honors_pinned_version(monkeypatch):
    monkeypatch.setenv("STARSHIP_VERSION", "v1.2.3")
    url = mp.asset_url("starship", "linux", "x64")
    assert "/download/v1.2.3/" in url and "/latest/" not in url


def test_download_starship_untars_and_installs_executable(_repo, monkeypatch):
    def fake_download(url, dest):  # a tar.gz holding a single `starship` binary
        with tarfile.open(dest, "w:gz") as t:
            data = b"#!/bin/sh\necho starship\n"
            info = tarfile.TarInfo("starship")
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))

    monkeypatch.setattr(mp, "_download", fake_download)
    mp.download_one("starship", "linux", "x64")
    dest = mp.bin_path("starship")
    assert dest.is_file() and os.access(dest, os.X_OK)         # installed 0755
    assert dest.read_bytes().startswith(b"#!/bin/sh")


def test_download_omp_installs_raw_binary(_repo, monkeypatch):
    monkeypatch.setattr(mp, "_download", lambda url, dest: open(dest, "wb").write(b"OMPBINARY"))
    mp.download_one("oh-my-posh", "linux", "x64")
    dest = mp.bin_path("oh-my-posh")
    assert dest.is_file() and os.access(dest, os.X_OK)
    assert dest.read_bytes() == b"OMPBINARY"


def test_download_is_noop_when_present(_repo, monkeypatch):
    dest = mp.bin_path("starship")
    dest.parent.mkdir(parents=True)
    dest.write_text("#!/bin/sh\n")
    dest.chmod(0o755)
    monkeypatch.setattr(mp, "_download", lambda *a: pytest.fail("must not re-download a present backend"))
    mp.download_one("starship", "linux", "x64")  # no FORCE -> skip


def test_main_path_absent_is_silent_exit_1(_repo, capsys):
    assert mp.main(["path", "starship"]) == 1
    assert capsys.readouterr().out == ""
