"""serializedGrid -> setEditorLayout recipe translation (the 'frozen' capture core)."""
import json

import pytest

from vsterm import capture


def _leaf(title, size):
    ev = json.dumps({"title": title, "titleSource": 1})
    return {"type": "leaf", "size": size,
            "data": {"editors": [{"id": "workbench.editors.terminal", "value": ev}]}}


# mirrors the real cmk shape: top branch -> [leaf, branch -> [leaf, leaf, leaf]]
GRID = {
    "orientation": 1,
    "root": {"type": "branch", "size": 799, "data": [
        _leaf("bash", 220),
        {"type": "branch", "size": 1220, "data": [
            _leaf("claude", 659), _leaf("logs", 70), _leaf("automation", 70),
        ]},
    ]},
}


def test_translation_shape_sizes_and_names():
    layout, groups = capture.serialized_grid_to_layout(GRID)
    assert layout["orientation"] == 0  # grid HORIZONTAL(1) -> setEditorLayout HORIZONTAL(0)
    top = layout["groups"]
    assert top[0] == {"size": 220}                       # first leaf
    assert top[1]["size"] == 1220 and len(top[1]["groups"]) == 3  # nested branch
    assert [g["size"] for g in top[1]["groups"]] == [659, 70, 70]
    # depth-first leaf order -> per-group terminal names (matches focusNth order)
    assert groups == [["bash"], ["claude"], ["logs"], ["automation"]]


def test_single_leaf_root():
    layout, groups = capture.serialized_grid_to_layout({"orientation": 0, "root": _leaf("only", 100)})
    assert layout == {"orientation": 1, "groups": [{}]}  # grid VERTICAL(0) -> setEditorLayout VERTICAL(1)
    assert groups == [["only"]]


def test_orientation_enum_is_inverted():
    h, _ = capture.serialized_grid_to_layout({"orientation": 1, "root": _leaf("a", 1)})
    v, _ = capture.serialized_grid_to_layout({"orientation": 0, "root": _leaf("a", 1)})
    assert h["orientation"] == 0 and v["orientation"] == 1  # grid<->GroupOrientation are inverted


def test_bad_shapes_raise():
    with pytest.raises(ValueError):
        capture.serialized_grid_to_layout({"orientation": 0})  # no root
    with pytest.raises(ValueError):
        capture.serialized_grid_to_layout({"root": {"type": "weird"}})


def test_round_trips_into_captured_recipe():
    # the captured spec must drive a valid layout recipe end-to-end
    from vsterm import layout
    editor_layout, groups = capture.serialized_grid_to_layout(GRID)
    spec = {"layout": "captured", "editorLayout": editor_layout, "groups": groups}
    cmds = layout.commands_for(spec)
    assert cmds[:4] == layout.RESET
    setlayouts = [c for c in cmds if isinstance(c, dict) and c.get("command") == "vscode.setEditorLayout"]
    assert len(setlayouts) == 1 and setlayouts[0]["args"]["orientation"] == 0
    assert cmds.count("workbench.action.createTerminalEditor") == 4
    renames = [c for c in cmds if isinstance(c, dict)
               and c.get("command") == "workbench.action.terminal.renameWithArg"]
    # "bash" is the default name, so it is NOT explicitly renamed; only the custom names are
    assert [r["args"]["name"] for r in renames] == ["claude", "logs", "automation"]
    assert layout.label(spec) == "captured(4)"
