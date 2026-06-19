"""Pure layout/boot-recipe logic for variants (no I/O).

This is the single source of truth for what a variant's boot does. `bin/build-variants`
imports it to write the .code-workspace files, and the pytest suite imports it to pin
the behavior. Keeping it pure (functions over data) makes both trivial.
"""

# focus the Nth editor group (1-based name); enough ordinals for any sane layout
ORDINAL = ["First", "Second", "Third", "Fourth", "Fifth", "Sixth", "Seventh", "Eighth"]

# default title-bar color for every variant (override per-variant with `color`)
DEFAULT_COLOR = ("#0e4a4a", "#d6f5f5")  # teal


def variant_colors(variant):
    """(background, foreground) for the title bar — explicit `color`, else the default."""
    if variant.get("color"):
        return variant["color"], variant.get("colorForeground", "#ffffff")
    return DEFAULT_COLOR

# reset to a clean slate before building any layout
RESET = [
    "workbench.action.terminal.killAll",
    "workbench.action.closePanel",
    "workbench.action.closeSidebar",
    "workbench.action.closeAllGroups",
]

PHI = 0.618  # golden-ratio split fraction for the spiral


def focus(i):
    """Focus the (i+1)th editor group (0-based i)."""
    return f"workbench.action.focus{ORDINAL[i]}EditorGroup"


def _fill(cmds, n):
    """Focus each of the n groups in order, drop a terminal in each, end on #1."""
    for i in range(n):
        cmds.append(focus(i))
        cmds.append("workbench.action.createTerminalEditor")
    cmds.append(focus(0))
    return cmds


def grid_commands(terms_per_quad):
    """2x2 grid; group order is column-major (NW, SW, NE, SE)."""
    cmds = list(RESET) + ["workbench.action.editorLayoutTwoByTwoGrid"]
    for i in range(4):
        cmds.append(focus(i))
        cmds.extend(["workbench.action.createTerminalEditor"] * terms_per_quad)
    cmds.append(focus(0))
    return cmds


def _spiral_tree(n):
    # Nest the "remainder" group recursively; nested groups lay out ORTHOGONAL to the
    # parent, so the axis auto-alternates -> a spiral. Sizes sum to 1 per level.
    if n <= 1:
        return {}
    return {"groups": [{"size": PHI}, {"size": round(1 - PHI, 3), **_spiral_tree(n - 1)}]}


def spiral_spec(n):
    return {"orientation": 0, **(_spiral_tree(n) if n > 1 else {"groups": [{}]})}


def spiral_commands(panes):
    cmds = list(RESET)
    cmds.append({"command": "vscode.setEditorLayout", "args": spiral_spec(panes)})
    return _fill(cmds, panes)


def captured_commands(variant):
    """Rebuild a layout captured from a live instance (see codeman.capture).

    `editorLayout` is a vscode.setEditorLayout args object; `groups` is a per-group list of
    terminal tab names. We apply the layout, then for each group create its terminals and
    restore their names (so name-based `automation` keeps working).
    """
    groups = variant.get("groups") or []
    if len(groups) > len(ORDINAL):
        raise ValueError(f"captured: max {len(ORDINAL)} groups; got {len(groups)}")
    cmds = list(RESET)
    cmds.append({"command": "vscode.setEditorLayout", "args": variant["editorLayout"]})
    for i, names in enumerate(groups):
        cmds.append(focus(i))
        for name in (names or [None]):  # at least one terminal per group
            cmds.append("workbench.action.createTerminalEditor")
            if name:
                cmds.append(
                    {"command": "workbench.action.terminal.renameWithArg", "args": {"name": name}}
                )
    cmds.append(focus(0))
    return cmds


def commands_for(variant):
    layout = variant.get("layout", "grid")
    if layout == "spiral":
        panes = int(variant["panes"])
        if panes > len(ORDINAL):
            raise ValueError(f"spiral: max {len(ORDINAL)} panes; got {panes}")
        return spiral_commands(panes)
    if layout == "grid":
        return grid_commands(int(variant.get("termsPerQuad", 1)))
    if layout == "captured":
        return captured_commands(variant)
    raise ValueError(f"unknown layout '{layout}' for variant '{variant.get('name')}'")


def _layout_label(variant):
    if variant.get("layout") == "spiral":
        return f"spiral({variant['panes']})"
    if variant.get("layout") == "captured":
        return f"captured({len(variant.get('groups') or [])})"
    return f"2x2 {variant.get('termsPerQuad', 1)}/quad"


def label(variant):
    base = _layout_label(variant)
    return f"persist [{base}]" if variant.get("persist") else base


def workspace_obj(variant, use_folder=False):
    """The full .code-workspace object for a variant (always includes the boot task).

    persist:true variants still carry the boot recipe — it SEEDS the layout on first
    launch. After that, bin/launch serves a boot-stripped copy (and skips reset-state)
    so VS Code restores your hand-edited layout instead of rebuilding. Persistence is
    enabled so the terminals come back too.
    """
    cwd = variant["cwd"]
    settings = {"terminal.integrated.cwd": cwd}
    if variant.get("persist"):
        # workspace-scoped override of the global enablePersistentSessions:false
        settings["terminal.integrated.enablePersistentSessions"] = True
    if variant.get("automation"):
        # name-based per-tab startup commands, read by the codeman-automation extension
        settings["codeman.automation"] = variant["automation"]
    if variant.get("automationFocus"):
        settings["codeman.automationFocus"] = variant["automationFocus"]

    # per-variant identity: name label in the title + colored title bar.
    # NOTE: keep ${rootName} at the END — bin/launch's focus matcher looks for
    # "<name> (Workspace)" in the window title.
    bg, fg = variant_colors(variant)
    settings["window.title"] = (
        f"{variant.get('name', '?')}  •  ${{activeEditorShort}}${{separator}}${{rootName}}"
    )
    settings["workbench.colorCustomizations"] = {
        "titleBar.activeBackground": bg,
        "titleBar.activeForeground": fg,
        "titleBar.inactiveBackground": bg,
        "titleBar.inactiveForeground": fg,
        "titleBar.border": bg,
    }

    obj = {"folders": ([{"path": cwd}] if use_folder else []), "settings": settings}

    obj["tasks"] = {
        "version": "2.0.0",
        "tasks": [
            {
                "label": "boot: terminal layout",
                "type": "shell",
                "command": "true ${input:buildGrid}",
                "runOptions": {"runOn": "folderOpen"},
                "problemMatcher": [],
                "presentation": {
                    "reveal": "never",
                    "focus": False,
                    "echo": False,
                    "panel": "shared",
                    "showReuseMessage": False,
                    "close": True,
                },
            }
        ],
        "inputs": [
            {
                "id": "buildGrid",
                "type": "command",
                "command": "runCommands",
                "args": {"commands": commands_for(variant)},
            }
        ],
    }
    return obj
