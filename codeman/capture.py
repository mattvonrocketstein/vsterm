"""Capture a live sandbox's editor layout into a reproducible text recipe.

Reads VS Code's `memento/workbench.parts.editor` (the `serializedGrid` branch/leaf tree) from
a source sandbox's workspaceStorage and converts it to a `vscode.setEditorLayout` args object
plus the per-group terminal tab names. The result is baked into a `layout:"captured"` variant
(see codeman.layout.captured_commands), so a "frozen" variant rides the normal deterministic
boot+wipe instead of replaying opaque binary state at runtime.
"""
import glob
import json
import os
import sqlite3

EDITOR_KEY = "memento/workbench.parts.editor"
TERMINAL_EDITOR_ID = "workbench.editors.terminal"


def _setlayout_orientation(grid_orientation):
    """serializedGrid uses the grid `Orientation` enum (VERTICAL=0, HORIZONTAL=1), but
    `vscode.setEditorLayout` wants `GroupOrientation` (HORIZONTAL=0, VERTICAL=1) — they're
    inverted. Without this flip the top split axis is rotated 90° (h-split becomes v-split)."""
    return 0 if grid_orientation == 1 else 1


def _leaf_titles(node):
    """Terminal tab titles in a leaf group, in tab order (None for non-terminal editors)."""
    names = []
    for e in node.get("data", {}).get("editors", []):
        if e.get("id") != TERMINAL_EDITOR_ID:
            continue
        try:
            names.append(json.loads(e["value"]).get("title"))
        except Exception:
            names.append(None)
    return names


def serialized_grid_to_layout(grid):
    """(editor_layout, groups) from a serializedGrid dict.

    editor_layout -> a `vscode.setEditorLayout` args object ({orientation, groups:[{size,...}]}).
    groups        -> depth-first list (one per leaf group) of that group's terminal tab names.
    Sizes pass through verbatim; setEditorLayout normalizes them, and nested branches alternate
    orientation (same shape codeman.layout.spiral_spec already emits).
    """
    if not isinstance(grid, dict) or "root" not in grid:
        raise ValueError("unrecognized serializedGrid (no 'root')")
    orientation = _setlayout_orientation(grid.get("orientation", 0))
    groups = []

    def to_group(node):
        kind = node.get("type")
        if kind == "leaf":
            groups.append(_leaf_titles(node))
            return {"size": node.get("size", 1)}
        if kind == "branch":
            children = node.get("data", [])
            if not children:
                raise ValueError("serializedGrid branch with no children")
            return {"size": node.get("size", 1), "groups": [to_group(c) for c in children]}
        raise ValueError(f"unrecognized serializedGrid node type {kind!r}")

    root = grid["root"]
    if root.get("type") == "leaf":
        to_group(root)  # records titles
        editor_layout = {"orientation": orientation, "groups": [{}]}
    else:
        top = to_group(root)  # branch -> {size, groups:[...]}
        editor_layout = {"orientation": orientation, "groups": top["groups"]}
    return editor_layout, groups


def read_serialized_grid(sandbox):
    """The serializedGrid dict from a sandbox's workspaceStorage, or None if absent."""
    pattern = os.path.join(sandbox, "User", "workspaceStorage", "*", "state.vscdb")
    for db in sorted(glob.glob(pattern)):
        try:
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            row = con.execute("SELECT value FROM ItemTable WHERE key=?", (EDITOR_KEY,)).fetchone()
            con.close()
        except Exception:
            continue
        if not row:
            continue
        try:
            grid = json.loads(row[0]).get("editorpart.state", {}).get("serializedGrid")
        except Exception:
            continue
        if grid:
            return grid
    return None


def capture_from_sandbox(sandbox):
    """(editor_layout, groups) captured from a sandbox; raises if no saved layout is found."""
    grid = read_serialized_grid(sandbox)
    if grid is None:
        raise ValueError(
            f"no saved editor layout in {sandbox} "
            "(launch the source at least once, then stop it so the layout flushes)"
        )
    return serialized_grid_to_layout(grid)
