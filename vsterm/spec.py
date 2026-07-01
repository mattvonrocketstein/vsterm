"""The typed Spec schema — the single source of truth for the fields a vsterm spec supports.

Spec files are still authored as lenient JSON5 (comments, trailing commas, forward-compat extras),
so this model is deliberately permissive: `extra="allow"` lets complex/un-typed fields (`prompt`,
`automation`, captured `editorLayout`/`groups`, `out`, …) pass through untouched. What it pins down
are the scalar, user-settable fields — their types, defaults, help text, and validation — so tooling
can REFLECT over them instead of hand-maintaining a parallel list. `vsterm set` is the first consumer:
it generates its flags + `--help` from `settable_fields()` and coerces/validates input via `coerce()`.

`validate_assignment=True` is what makes per-field coercion clean: assign a raw string to a field and
pydantic coerces+validates it (bool from "true"/"1", int, the `layout` Literal, the `theme` check, …).
"""
from typing import Optional, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _settable(default, description, **extra):
    """A user-settable scalar field (`vsterm set` exposes it as a flag)."""
    return Field(default, description=description, json_schema_extra={"settable": True, **extra})


class Spec(BaseModel):
    # lenient: keep unknown / complex fields (prompt, automation, captured internals) verbatim, and
    # coerce a single field on assignment so `vsterm set` can validate one value at a time.
    model_config = ConfigDict(extra="allow", validate_assignment=True)

    # identity — NOT settable here (renaming is `vsterm move`; `out` is generated)
    name: Optional[str] = Field(None, description="spec identity", json_schema_extra={"settable": False})

    # --- the user-settable scalar fields (reflected by `vsterm set`) -----------------------
    cwd: Optional[str] = _settable(None, "terminal working directory ($HOME/$USER/~ ok)")
    theme: Optional[str] = _settable(None, "color theme (run `vsterm set <name> --help` for the list)")
    terminals_per_quad: int = _settable(1, "terminals per 2×2 quadrant (grid layout)")
    layout: str = _settable("grid", "layout kind: grid | captured (captured is normally produced by snap/freeze)")
    persist: bool = _settable(False, "thawed — keep your hand-edited layout across launches")
    focus_on_hover: bool = _settable(False, "focus the pane/window under the mouse")
    tab_heat_map: bool = _settable(False, "warm tab overlay that tracks terminal activity and cools off")
    automation_bar: bool = _settable(False, "show the activity-bar Automation menu")
    automationFocus: Optional[str] = _settable(None, "name of the tab to focus after automation runs")
    browser: Optional[str] = _settable(None, "open the Simple Browser to this URL on launch")
    color: Optional[str] = _settable(None, "title-bar background color (hex, e.g. #0e4a4a)")
    colorForeground: Optional[str] = _settable(None, "title-bar text color (hex)")
    venv: Union[str, bool, None] = _settable(None, "venv path to activate in terminals (false = scrub a leaked one)")

    @field_validator("theme")
    @classmethod
    def _known_theme(cls, v):
        if v is None:
            return v
        from vsterm import themes

        valid = set(themes.theme_names()) | set(themes.ALIASES)
        if v not in valid:
            raise ValueError(f"unknown theme {v!r} — have: {', '.join(sorted(valid))}")
        return v

    @field_validator("layout")
    @classmethod
    def _known_layout(cls, v):
        if v not in ("grid", "captured"):
            raise ValueError("must be 'grid' or 'captured'")
        return v

    @field_validator("venv", mode="before")
    @classmethod
    def _venv(cls, v):
        # `--venv false` (a string from the CLI) means the BOOLEAN scrub, not a venv literally named
        # "false"; any other string is a path. (Smart-union would otherwise keep "false" as a str.)
        if isinstance(v, str) and v.strip().lower() == "false":
            return False
        return v


def settable_fields():
    """[(name, FieldInfo)] for the fields `vsterm set` exposes, in declaration order."""
    return [(n, fi) for n, fi in Spec.model_fields.items()
            if (fi.json_schema_extra or {}).get("settable")]


def is_settable(name):
    fi = Spec.model_fields.get(name)
    return bool(fi and (fi.json_schema_extra or {}).get("settable"))


def type_label(name):
    """A short CLI placeholder for a field's type (BOOL / N / grid|captured / VALUE …)."""
    ann = Spec.model_fields[name].annotation
    if name == "layout":
        return "grid|captured"
    if name == "venv":
        return "PATH|false"
    if ann is bool:
        return "BOOL"
    if ann is int:
        return "N"
    return "VALUE"


def coerce(name, raw):
    """Coerce+validate a raw CLI string for one settable field, returning the typed value.

    A bare boolean flag (`raw is None`) means True. Everything else goes through the model's
    assignment validation, so pydantic does the type coercion and runs the field validators (theme,
    layout). Raises KeyError (unknown field) or ValueError/pydantic.ValidationError (bad value)."""
    if name not in Spec.model_fields:
        raise KeyError(name)
    ann = Spec.model_fields[name].annotation
    if raw is None:
        if ann is bool:
            return True
        raise ValueError("needs a value")
    probe = Spec()  # all-defaults instance; assignment below coerces+validates the one field
    setattr(probe, name, raw)
    return getattr(probe, name)
