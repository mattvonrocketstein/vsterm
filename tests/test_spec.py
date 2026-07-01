"""vsterm.spec — the typed Spec schema that `vsterm set` reflects over (coercion + validation)."""
import pytest
from pydantic import ValidationError

from vsterm import spec as S


def test_settable_fields_are_reflected_and_exclude_identity():
    names = [n for n, _ in S.settable_fields()]
    assert "tab_heat_map" in names and "theme" in names and "cwd" in names
    assert "name" not in names and S.is_settable("name") is False   # identity isn't set via `set`
    assert S.is_settable("bogus") is False


def test_bool_coercion_and_bare_flag():
    assert S.coerce("persist", "true") is True
    assert S.coerce("persist", "0") is False
    assert S.coerce("tab_heat_map", None) is True                   # bare `--flag` => true


def test_int_and_theme_and_layout():
    assert S.coerce("terminals_per_quad", "3") == 3
    assert S.coerce("theme", "dracula") == "dracula"
    assert S.coerce("layout", "captured") == "captured"


def test_venv_false_is_boolean_not_string():
    assert S.coerce("venv", "false") is False                      # the scrub sentinel
    assert S.coerce("venv", ".venv") == ".venv"                    # a path stays a string


@pytest.mark.parametrize("field,bad", [
    ("theme", "not-a-theme"),
    ("layout", "sideways"),
    ("terminals_per_quad", "lots"),
])
def test_bad_values_rejected(field, bad):
    with pytest.raises((ValueError, ValidationError)):
        S.coerce(field, bad)


def test_unknown_field_raises_keyerror():
    with pytest.raises(KeyError):
        S.coerce("nope", "x")


def test_type_labels():
    assert S.type_label("persist") == "BOOL"
    assert S.type_label("terminals_per_quad") == "N"
    assert S.type_label("layout") == "grid|captured"
    assert S.type_label("venv") == "PATH|false"


def test_extra_fields_pass_through():
    # complex/unknown fields (prompt, automation, captured internals) must survive untouched
    m = S.Spec.model_validate({"name": "x", "prompt": {"backend": "starship"}, "groups": [["a"]]})
    d = m.model_dump()
    assert d["prompt"] == {"backend": "starship"} and d["groups"] == [["a"]]
