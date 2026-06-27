"""vsterm.signal — URI building, the live-window gate, and the --all fan-out. No `code` is launched:
subprocess.run and the managed-code path are stubbed.
"""
import pytest

from vsterm import signal


# --- build_uri ---------------------------------------------------------------------------------
def test_build_uri_no_params():
    assert signal.build_uri("reload-css", []) == "vscode://vsterm.vsterm-automation/reload-css"


def test_build_uri_urlencodes_values():
    uri = signal.build_uri("command", ["id=workbench.action.reloadWindow", "arg=a b&c"])
    assert uri == ("vscode://vsterm.vsterm-automation/command"
                   "?id=workbench.action.reloadWindow&arg=a%20b%26c")  # space + & encoded


def test_build_uri_rejects_non_kv():
    with pytest.raises(ValueError, match="want k=v"):
        signal.build_uri("command", ["bogus"])


# --- poke (the live-window gate) ---------------------------------------------------------------
def test_poke_skips_when_not_running(monkeypatch):
    monkeypatch.setattr(signal.paths, "sandbox", lambda n: f"/sb/{n}")
    monkeypatch.setattr(signal.paths, "_sandbox_running", lambda sb: False)
    monkeypatch.setattr(signal.subprocess, "run", lambda *a, **k: pytest.fail("must not open-url a dead dir"))
    assert signal.poke("qa", "vscode://x/y", "/code") is False


def test_poke_opens_url_for_live_window(monkeypatch):
    monkeypatch.setattr(signal.paths, "sandbox", lambda n: f"/sb/{n}")
    monkeypatch.setattr(signal.paths, "_sandbox_running", lambda sb: True)
    calls = {}
    monkeypatch.setattr(signal.subprocess, "run", lambda argv, **k: calls.setdefault("argv", argv))
    assert signal.poke("qa", "vscode://x/y", "/code") is True
    assert calls["argv"] == ["/code", "--user-data-dir=/sb/qa", "--open-url", "vscode://x/y"]


# --- main --------------------------------------------------------------------------------------
def test_main_errors_when_managed_code_absent(monkeypatch):
    monkeypatch.setattr(signal.managed_code, "code_path", lambda: None)
    assert signal.main(["qa", "reload-css"]) == 1


def test_main_single_spec(monkeypatch):
    monkeypatch.setattr(signal.managed_code, "code_path", lambda: "/code")
    poked = []
    monkeypatch.setattr(signal, "poke", lambda name, uri, code: poked.append((name, uri)) or True)
    assert signal.main(["qa", "reload-css"]) == 0
    assert poked == [("qa", "vscode://vsterm.vsterm-automation/reload-css")]


def test_main_all_pokes_every_running_spec(monkeypatch):
    monkeypatch.setattr(signal.managed_code, "code_path", lambda: "/code")
    monkeypatch.setattr(signal.paths, "sandboxes", lambda: [("a", "/sb/a"), ("b", "/sb/b"), ("c", "/sb/c")])
    # b is down; a and c are up — --all must attempt ALL three (no short-circuit) and succeed overall
    poked = []

    def fake_poke(name, uri, code):
        poked.append(name)
        return name != "b"

    monkeypatch.setattr(signal, "poke", fake_poke)
    assert signal.main(["--all", "reload-css"]) == 0
    assert poked == ["a", "b", "c"]  # every spec attempted, not just the first live one


def test_main_all_returns_1_when_none_running(monkeypatch):
    monkeypatch.setattr(signal.managed_code, "code_path", lambda: "/code")
    monkeypatch.setattr(signal.paths, "sandboxes", lambda: [("a", "/sb/a")])
    monkeypatch.setattr(signal, "poke", lambda *a: False)
    assert signal.main(["--all", "reload-css"]) == 1


def test_main_bad_kv_returns_2(monkeypatch):
    monkeypatch.setattr(signal.managed_code, "code_path", lambda: "/code")
    assert signal.main(["qa", "command", "bogus"]) == 2
