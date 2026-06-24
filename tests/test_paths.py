"""vsterm.paths — the ~/.vsterm shared-state layout (override $VSTERM_HOME) + repo-root finder."""
import os
from pathlib import Path

from vsterm import paths


def test_home_default(monkeypatch):
    monkeypatch.delenv("VSTERM_HOME", raising=False)
    assert paths.home() == Path.home() / ".vsterm"


def test_home_override_and_children(monkeypatch, tmp_path):
    monkeypatch.setenv("VSTERM_HOME", str(tmp_path / "vt"))
    assert paths.home() == tmp_path / "vt"
    assert paths.extensions_dir() == tmp_path / "vt" / "extensions"
    assert paths.cli_udd() == tmp_path / "vt" / ".cli-udd"


def test_repo_root_points_at_the_checkout():
    root = paths.repo_root()
    assert (root / "bin").is_dir() and (root / "Makefile").exists()
    assert (root / "vsterm" / "paths.py").exists()


def test_ensure_creates_nested(tmp_path):
    a, b = tmp_path / "x", tmp_path / "y" / "z"
    paths.ensure(a, b)
    assert a.is_dir() and b.is_dir()


# --- installed-mode: seed -> ~/.vsterm/runtime materialization -------------------------

def _fake_seed(tmp_path):
    seed = tmp_path / "seed"
    (seed / "bin").mkdir(parents=True, exist_ok=True)  # idempotent: _seed_dir lambda may re-invoke
    (seed / "bin" / "launch").write_text("#!/usr/bin/env bash\necho hi\n")
    (seed / "bin" / "build-specs").write_text("#!/usr/bin/env python3\n")
    (seed / "User").mkdir(exist_ok=True)
    (seed / "User" / "settings.json").write_text("{}")
    (seed / "extensions.txt").write_text("# none\n")
    return seed


def test_materialize_copies_seed_and_makes_bin_executable(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "_seed_dir", lambda: _fake_seed(tmp_path))
    monkeypatch.setattr(paths, "_dev_checkout", lambda: None)  # simulate an installed build
    monkeypatch.setattr(paths, "_pkg_version", lambda: "9.9.9")
    monkeypatch.setenv("VSTERM_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("VSTERM_ROOT", raising=False)

    rt = paths.materialize_runtime()
    assert rt == tmp_path / "home" / "runtime"
    assert (rt / "bin" / "launch").is_file() and (rt / "User" / "settings.json").is_file()
    assert (rt / "extensions.txt").is_file()
    assert os.access(rt / "bin" / "launch", os.X_OK)  # wheels drop the +x bit; we restore it
    assert (rt / ".vsterm-seed-version").read_text().strip() == "9.9.9"
    assert paths.repo_root() == rt  # resolution now points at the materialized tree


def test_materialize_is_a_versioned_noop_and_preserves_vendor(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "_seed_dir", lambda: _fake_seed(tmp_path))
    monkeypatch.setattr(paths, "_pkg_version", lambda: "1.0.0")
    monkeypatch.setenv("VSTERM_HOME", str(tmp_path / "home"))
    paths.materialize_runtime()
    vendor = tmp_path / "home" / "runtime" / "vendor"  # a heavy, regenerable artifact
    vendor.mkdir()
    (vendor / "code").write_text("BIG-DOWNLOAD")
    paths.materialize_runtime()  # same version -> no re-copy, vendor must survive
    assert (vendor / "code").read_text() == "BIG-DOWNLOAD"


def test_materialize_noop_without_a_seed(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "_seed_dir", lambda: tmp_path / "no-seed-here")
    assert paths.materialize_runtime() is None  # dev checkout / source tree


def test_ensure_runtime_is_noop_in_dev(monkeypatch):
    monkeypatch.setattr(paths, "is_dev_checkout", lambda: True)
    assert paths.ensure_runtime() is None


def test_bootstrapped_stamp_roundtrip(monkeypatch, tmp_path):
    monkeypatch.setenv("VSTERM_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(paths, "repo_root", lambda: tmp_path / "no-vendor")  # no vendor/code present
    assert paths.bootstrapped() is False  # neither stamp nor managed VS Code
    paths.mark_bootstrapped()
    assert paths.bootstrap_stamp() == tmp_path / "home" / ".bootstrapped"
    assert paths.bootstrapped() is True


def test_bootstrapped_true_when_managed_code_present(monkeypatch, tmp_path):
    monkeypatch.setenv("VSTERM_HOME", str(tmp_path / "home"))  # no stamp
    (tmp_path / "tree" / "vendor" / "code").mkdir(parents=True)
    monkeypatch.setattr(paths, "repo_root", lambda: tmp_path / "tree")
    assert paths.bootstrapped() is True  # pre-existing managed VS Code -> no nag
