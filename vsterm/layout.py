"""Pure layout/boot-recipe logic for specs (no I/O).

This is the single source of truth for what a spec's boot does. `bin/build-specs`
imports it to write the .code-workspace files, and the pytest suite imports it to pin
the behavior. Keeping it pure (functions over data) makes both trivial.
"""
import os
import shlex

# focus the Nth editor group (1-based name); enough ordinals for any sane layout
ORDINAL = ["First", "Second", "Third", "Fourth", "Fifth", "Sixth", "Seventh", "Eighth"]

# default title-bar color for every spec (override per-spec with `color`)
DEFAULT_COLOR = ("#0e4a4a", "#d6f5f5")  # teal

# the name a plain, un-renamed terminal carries. A captured tab with any OTHER name is
# considered "owned" (it runs a tool / has automation), so the spec cwd is NOT forced on it.
DEFAULT_TERM_NAME = "bash"


def spec_colors(spec):
    """(background, foreground) for the title bar.

    Precedence: explicit spec `color` > the spec `theme`'s title bar > the default teal.
    """
    if spec.get("color"):
        return spec["color"], spec.get("colorForeground", "#ffffff")
    from vsterm.themes import theme_titlebar

    tb = theme_titlebar(spec.get("theme"))
    if tb:
        return tb
    return DEFAULT_COLOR

# reset to a clean slate before building any layout
RESET = [
    "workbench.action.terminal.killAll",
    "workbench.action.closePanel",
    "workbench.action.closeSidebar",
    "workbench.action.closeAllGroups",
]

def focus(i):
    """Focus the (i+1)th editor group (0-based i)."""
    return f"workbench.action.focus{ORDINAL[i]}EditorGroup"


def grid_commands(terms_per_quad):
    """2x2 grid; group order is column-major (NW, SW, NE, SE)."""
    cmds = list(RESET) + ["workbench.action.editorLayoutTwoByTwoGrid"]
    for i in range(4):
        cmds.append(focus(i))
        cmds.extend(["workbench.action.createTerminalEditor"] * terms_per_quad)
    cmds.append(focus(0))
    return cmds


def captured_commands(spec):
    """Rebuild a layout captured from a live instance (see vsterm.capture).

    `editorLayout` is a vscode.setEditorLayout args object; `groups` is a per-group list of
    terminal tab names. We apply the layout, then for each group create its terminals and
    restore their names (so name-based `automation` keeps working).
    """
    groups = spec.get("groups") or []
    if len(groups) > len(ORDINAL):
        raise ValueError(f"captured: max {len(ORDINAL)} groups; got {len(groups)}")
    from vsterm.config import expand_cwd

    cwd = expand_cwd(spec.get("cwd"))
    cmds = list(RESET)
    cmds.append({"command": "vscode.setEditorLayout", "args": spec["editorLayout"]})
    for i, names in enumerate(groups):
        cmds.append(focus(i))
        for j, name in enumerate(names or [None]):  # at least one terminal per group
            # First terminal fills the focused (empty) group; the rest must TAB INTO it via
            # vsterm.newTerminalInActiveGroup. Plain createTerminalEditor splits each subsequent
            # terminal into a NEW editor group (see extension.js), which scatters a multi-tab
            # group across the grid — i.e. tabs lose their editor-group association on restore.
            cmds.append(
                "workbench.action.createTerminalEditor" if j == 0
                else "vsterm.newTerminalInActiveGroup"
            )
            if name and name != DEFAULT_TERM_NAME:
                # a custom-named tab owns its context (a running tool / automation) — restore the
                # name and leave its working directory ALONE.
                cmds.append(
                    {"command": "workbench.action.terminal.renameWithArg", "args": {"name": name}}
                )
            elif cwd:
                # a default ("bash"/unnamed) tab: drop it into the spec cwd. Done per-terminal via
                # an explicit `cd` (not terminal.integrated.cwd) so that editing a FROZEN spec's
                # cwd actually moves its plain shells on the next launch.
                cmds.append(
                    {"command": "workbench.action.terminal.sendSequence",
                     "args": {"text": f"cd {shlex.quote(cwd)}\r"}}
                )
    cmds.append(focus(0))
    return cmds


def commands_for(spec):
    layout = spec.get("layout", "grid")
    if layout == "grid":
        return grid_commands(int(spec.get("termsPerQuad", 1)))
    if layout == "captured":
        return captured_commands(spec)
    raise ValueError(f"unknown layout '{layout}' for spec '{spec.get('name')}'")


def _layout_label(spec):
    if spec.get("layout") == "captured":
        return f"captured({len(spec.get('groups') or [])})"
    return f"2x2 {spec.get('termsPerQuad', 1)}/quad"


def label(spec):
    base = _layout_label(spec)
    return f"persist [{base}]" if spec.get("persist") else base


def venv_env(raw, cwd):
    """terminal.integrated.env settings that activate the venv `raw` in every terminal.

    `raw` is expanded ($HOME/$USER/~) and, if relative, resolved against the spec cwd (so
    `.venv` means <cwd>/.venv). Returns the per-platform env maps (linux+osx — vsterm is a
    POSIX tool). VIRTUAL_ENV + a <venv>/bin PATH prefix is what `activate` does for tooling;
    `${env:PATH}` keeps the inherited PATH after ours, and PYTHONHOME:null clears a stray var
    that would otherwise shadow the venv. These override the inherited environment by design."""
    from vsterm.config import expand_cwd

    path = expand_cwd(raw)
    if not os.path.isabs(path):
        path = os.path.join(cwd, path)
    env = {
        "VIRTUAL_ENV": path,
        "PATH": f"{path}/bin:${{env:PATH}}",
        "PYTHONHOME": None,  # JSON null -> VS Code removes the var from the terminal env
    }
    return {"terminal.integrated.env.linux": env, "terminal.integrated.env.osx": dict(env)}


def workspace_obj(spec, use_folder=False):
    """The full .code-workspace object for a spec (always includes the boot task).

    persist:true specs still carry the boot recipe — it SEEDS the layout on first
    launch. After that, bin/launch serves a boot-stripped copy (and skips reset-state)
    so VS Code restores your hand-edited layout instead of rebuilding. Persistence is
    enabled so the terminals come back too.
    """
    from vsterm.config import expand_cwd

    cwd = expand_cwd(spec["cwd"])  # resolve $HOME/$USER/~ — VS Code won't, so bake it in
    settings = {"terminal.integrated.cwd": cwd}
    if spec.get("venv"):
        # activate a virtualenv in EVERY terminal (all tabs, all groups). We do it via
        # terminal.integrated.env rather than `source activate` so it (a) applies uniformly
        # without per-terminal injection and (b) OVERRIDES the inherited environment: these
        # entries are merged on top of the parent env, and prepending <venv>/bin to PATH makes
        # the venv win over any VIRTUAL_ENV/PATH passed through from the shell that launched us.
        settings.update(venv_env(spec["venv"], cwd))
    if spec.get("persist"):
        # workspace-scoped override of the global enablePersistentSessions:false
        settings["terminal.integrated.enablePersistentSessions"] = True
    if spec.get("automation"):
        # name-based per-tab startup commands, read by the vsterm-automation extension
        settings["vsterm.automation"] = spec["automation"]
    if spec.get("automationFocus"):
        settings["vsterm.automationFocus"] = spec["automationFocus"]

    # per-spec identity: name label in the title + colored title bar.
    # NOTE: keep ${rootName} at the END — bin/launch's focus matcher looks for
    # "<name> (Workspace)" in the window title.
    bg, fg = spec_colors(spec)
    settings["window.title"] = (
        f"{spec.get('name', '?')}  •  ${{activeEditorShort}}${{separator}}${{rootName}}"
    )
    # `theme` (optional) supplies the base colorCustomizations — incl. the quadrant driver colors
    # the global CSS reads (see vsterm.themes); the per-spec title-bar color always wins on top.
    from vsterm.themes import theme_customizations

    custom = theme_customizations(spec.get("theme"))
    custom.update({
        "titleBar.activeBackground": bg,
        "titleBar.activeForeground": fg,
        "titleBar.inactiveBackground": bg,
        "titleBar.inactiveForeground": fg,
        "titleBar.border": bg,
    })
    settings["workbench.colorCustomizations"] = custom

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
                "args": {"commands": commands_for(spec)},
            }
        ],
    }
    return obj
