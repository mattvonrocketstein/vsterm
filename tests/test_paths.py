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
    assert paths.bin_dir() == tmp_path / "vt" / "bin"
    assert paths.launches_dir() == tmp_path / "vt" / "launches"
    assert paths.launch_sidecar("qa") == tmp_path / "vt" / "launches" / "qa.json"
    assert paths.user_specs_dir() == tmp_path / "vt" / "specs"
    assert paths.user_workspaces_dir() == tmp_path / "vt" / "workspaces"
    assert paths.user_extensions_manifest() == tmp_path / "vt" / "extensions.txt"
    assert paths.scratch_dir() == tmp_path / "vt" / "scratch"


def test_write_cli_shims_is_executable_and_execs_the_given_python(monkeypatch, tmp_path):
    monkeypatch.setenv("VSTERM_HOME", str(tmp_path / "vt"))
    d = paths.write_cli_shims(python="/opt/py/bin/python")
    assert d == tmp_path / "vt" / "bin"
    shim = d / "vsterm"
    assert os.access(shim, os.X_OK)                                  # marked executable
    body = shim.read_text()
    assert body.startswith("#!/usr/bin/env bash")
    assert 'exec "/opt/py/bin/python" -m vsterm "$@"' in body        # absolute interp, no venv activation
    assert "-m vsterm.logs" in (d / "vsterm-logs").read_text()


def test_write_cli_shims_is_idempotent(monkeypatch, tmp_path):
    monkeypatch.setenv("VSTERM_HOME", str(tmp_path / "vt"))
    paths.write_cli_shims(python="/usr/bin/python3")
    before = (paths.bin_dir() / "vsterm").stat().st_mtime_ns
    paths.write_cli_shims(python="/usr/bin/python3")                 # identical content -> no rewrite
    assert (paths.bin_dir() / "vsterm").stat().st_mtime_ns == before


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


# --- per-spec sandbox path: ~/.vsterm/sandboxes/<name>, with legacy ~/.vsterm.<name> fallback ----

def test_sandbox_new_location_honors_vsterm_home(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("VSTERM_HOME", str(tmp_path / "vt"))
    assert paths.sandbox("qa") == tmp_path / "vt" / "sandboxes" / "qa"  # fresh -> new location


def test_sandbox_falls_back_to_legacy_until_migrated(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("VSTERM_HOME", raising=False)
    legacy = tmp_path / ".vsterm.qa"
    legacy.mkdir()
    assert paths.sandbox("qa") == legacy  # legacy exists, new doesn't -> fall back
    (tmp_path / ".vsterm" / "sandboxes" / "qa").mkdir(parents=True)
    assert paths.sandbox("qa") == tmp_path / ".vsterm" / "sandboxes" / "qa"  # new wins once present


def test_sandboxes_unions_new_and_legacy(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("VSTERM_HOME", raising=False)
    (tmp_path / ".vsterm" / "sandboxes" / "glyph").mkdir(parents=True)
    (tmp_path / ".vsterm.qa").mkdir()
    (tmp_path / ".vsterm.afile").write_text("x")  # a file, not a sandbox dir — excluded
    got = dict(paths.sandboxes())
    assert set(got) == {"glyph", "qa"}
    assert got["glyph"] == tmp_path / ".vsterm" / "sandboxes" / "glyph"
    assert got["qa"] == tmp_path / ".vsterm.qa"


def test_migrate_moves_stopped_skips_running_and_reseeds(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("VSTERM_HOME", raising=False)
    stopped = tmp_path / ".vsterm.work"
    stopped.mkdir()
    (stopped / ".vsterm-seeded").write_text("")  # persist marker — must be dropped on move
    running = tmp_path / ".vsterm.live"
    running.mkdir()
    (running / "code.lock").write_text(str(os.getpid()))  # a live pid -> "running"

    moved, skipped = paths.migrate_sandboxes()
    assert moved == ["work"] and skipped == ["live"]
    new = tmp_path / ".vsterm" / "sandboxes" / "work"
    assert new.is_dir() and not (new / ".vsterm-seeded").exists()  # moved + re-seeded
    assert not stopped.exists()   # legacy moved away
    assert running.is_dir()       # running one left in place
