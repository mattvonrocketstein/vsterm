"""`vsterm set <name> --<field> <val>` — schema-reflected in-place spec editing."""
from vsterm import cli


def _stub(monkeypatch, spec):
    """Stub spec load + capture the write + neutralize the rebuild/running-check."""
    captured = {}
    monkeypatch.setattr("vsterm.config.load_specs", lambda here: {"specs": [dict(spec)]})
    monkeypatch.setattr("vsterm.config.write_spec",
                        lambda here, name, obj: captured.update(name=name, obj=obj) or "/p/spec.json")
    monkeypatch.setattr(cli, "_build_q", lambda: 0)
    monkeypatch.setattr(cli, "_running", lambda n: False)
    return captured


def test_set_coerces_and_writes(monkeypatch):
    cap = _stub(monkeypatch, {"name": "qa", "theme": "nord", "persist": False})
    assert cli.c_set(["qa", "--tab_heat_map", "true", "--terminals_per_quad", "2"]) == 0
    assert cap["obj"]["tab_heat_map"] is True          # bool coerced from "true"
    assert cap["obj"]["terminals_per_quad"] == 2       # int coerced
    assert cap["obj"]["theme"] == "nord"               # untouched field preserved


def test_set_bare_bool_flag_is_true(monkeypatch):
    cap = _stub(monkeypatch, {"name": "qa"})
    assert cli.c_set(["qa", "--focus_on_hover"]) == 0  # bare flag => true
    assert cap["obj"]["focus_on_hover"] is True


def test_set_supports_equals_form(monkeypatch):
    cap = _stub(monkeypatch, {"name": "qa"})
    assert cli.c_set(["qa", "--theme=dracula"]) == 0
    assert cap["obj"]["theme"] == "dracula"


def test_set_rejects_unknown_field(monkeypatch):
    _stub(monkeypatch, {"name": "qa"})
    assert cli.c_set(["qa", "--bogus", "x"]) == 2      # not in the schema


def test_set_rejects_bad_value(monkeypatch):
    _stub(monkeypatch, {"name": "qa"})
    assert cli.c_set(["qa", "--theme", "not-a-theme"]) == 2


def test_set_unknown_spec_errors(monkeypatch):
    monkeypatch.setattr("vsterm.config.load_specs", lambda here: {"specs": []})
    assert cli.c_set(["ghost", "--persist", "true"]) == 2


def test_set_help_lists_fields(monkeypatch, capsys):
    assert cli.c_set(["--help"]) == 0
    out = capsys.readouterr().out
    assert "tab_heat_map" in out and "theme" in out    # reflected from the Spec schema


def test_set_registered_in_cli():
    assert cli.REGISTRY["set"][2] is cli.c_set
