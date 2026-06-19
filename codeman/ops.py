"""Pure variant transforms for the copy / freeze / thaw operations.

State vocabulary:
  - thawed = persist:true   (layout is mutable and sticks across launches)
  - frozen = NOT persist    (layout reverts to its recipe every launch)

freeze captures a thawed variant's live layout into a `captured` (non-persist) recipe.
thaw flips a frozen variant to persist (its current recipe becomes the seed).
"""
import copy as _copy


def is_thawed(v):
    return bool(v.get("persist"))


def is_frozen(v):
    return not is_thawed(v)


def _rebased(src, name):
    v = _copy.deepcopy(src)
    v["name"] = name
    v["out"] = f"workspaces/{name}.code-workspace"
    return v


def copied_entry(src, name):
    """A faithful duplicate under a new name (state unchanged)."""
    return _rebased(src, name)


def thawed_entry(src, name):
    """Frozen -> thawed: keep the layout as the seed, turn on persist."""
    v = _rebased(src, name)
    v["persist"] = True
    return v


def frozen_entry(src, name, editor_layout, groups):
    """Thawed -> frozen: bake the captured layout, drop persist + recipe-kind fields."""
    v = _rebased(src, name)
    v.pop("persist", None)
    v.pop("panes", None)
    v.pop("termsPerQuad", None)
    v["layout"] = "captured"
    v["editorLayout"] = editor_layout
    v["groups"] = groups
    return v
