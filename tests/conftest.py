"""Shared test fixtures.

Now that `vsterm.config` reads a second, out-of-repo spec root (`~/.vsterm/specs`) and writes new
specs there by default, every test must run against a THROWAWAY `$VSTERM_HOME` — otherwise a test
that calls `write_spec`/`create-spec`/`load_specs` would read or scribble into the developer's real
`~/.vsterm`. This autouse fixture points `$VSTERM_HOME` at a per-test tmp dir; tests that need a
specific home just `monkeypatch.setenv(...)` themselves (that runs after this and wins).
"""
import pytest


@pytest.fixture(autouse=True)
def _isolated_vsterm_home(tmp_path, monkeypatch):
    monkeypatch.setenv("VSTERM_HOME", str(tmp_path / "vsterm-home"))
