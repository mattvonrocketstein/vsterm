"""`vsterm edit <name>` — open the spec's definition file in $EDITOR, then rebuild."""
from vsterm import cli


def _stub_editor(monkeypatch):
    """Capture the shell command c_edit runs, return success, and stub the rebuild."""
    captured = {}

    def fake_call(cmd, shell=False):
        captured["cmd"] = cmd
        return 0

    monkeypatch.setattr(cli.subprocess, "call", fake_call)
    monkeypatch.setattr(cli, "_build_q", lambda: captured.setdefault("built", True) and 0 or 0)
    return captured


def test_edit_opens_spec_in_editor_then_rebuilds(monkeypatch):
    monkeypatch.setenv("EDITOR", "myed --wait")  # honors $EDITOR incl. flags
    captured = _stub_editor(monkeypatch)
    assert cli.c_edit(["base"]) == 0  # base.json is a shipped spec
    assert captured["cmd"].startswith("myed --wait ")  # editor + flags preserved
    assert "base.json" in captured["cmd"]              # ...applied to the spec's file
    assert captured.get("built")                       # rebuilt afterward


def test_edit_prefers_editor_then_visual_then_vi(monkeypatch):
    monkeypatch.delenv("EDITOR", raising=False)
    monkeypatch.setenv("VISUAL", "vethere")
    captured = _stub_editor(monkeypatch)
    assert cli.c_edit(["base"]) == 0
    assert captured["cmd"].startswith("vethere ")  # falls back to $VISUAL when $EDITOR unset


def test_edit_unknown_spec_errors(monkeypatch):
    monkeypatch.setattr(cli.subprocess, "call", lambda *a, **k: 0)  # must not be reached
    assert cli.c_edit(["no_such_spec_zz"]) == 2


def test_edit_no_args_is_usage_error():
    assert cli.c_edit([]) == 2


def test_ed_is_an_alias_for_edit():
    assert cli.ALIASES["ed"] == "edit"
    assert cli.REGISTRY["edit"][2] is cli.c_edit
