"""Pure layout/boot-recipe logic for specs (no I/O).

This is the single source of truth for what a spec's boot does. `bin/build-specs`
imports it to write the .code-workspace files, and the pytest suite imports it to pin
the behavior. Keeping it pure (functions over data) makes both trivial.
"""
import os
import shlex

# focus the Nth editor group (1-based name); enough ordinals for any sane layout
ORDINAL = ["First", "Second", "Third", "Fourth", "Fifth", "Sixth", "Seventh", "Eighth"]


def terms_per_quad(spec):
    """How many terminals per quadrant for a `grid` spec. Reads `terminals_per_quad`, falling
    back to the legacy `termsPerQuad` so a not-yet-migrated spec still works. Default 1."""
    return int(spec.get("terminals_per_quad", spec.get("termsPerQuad", 1)))

# default title-bar color for every spec (override per-spec with `color`)
DEFAULT_COLOR = ("#0e4a4a", "#d6f5f5")  # teal

# the name a plain, un-renamed terminal carries. A captured tab with any OTHER name is
# considered "owned" (it runs a tool / has automation), so the spec cwd is NOT forced on it.
DEFAULT_TERM_NAME = "bash"

# Zero-width space embedded in a focus_on_hover spec's window.title — the per-window signal the
# global pane-hover JS reads (document.title) to gate itself. Keep in sync with User/vsterm-hover.js.
FOCUS_HOVER_MARK = "\u200b"


# Zero-width NON-JOINER embedded in a `heat` spec's window.title — the per-window signal the global
# tab-heat JS reads to gate itself. A DIFFERENT codepoint than FOCUS_HOVER_MARK so a spec can carry
# both at once (both invisible). Keep in sync with User/vsterm-heat.js.
HEAT_MARK = "‌"  # ZERO WIDTH NON-JOINER (FOCUS_HOVER_MARK is ​)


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
    # close the secondary side bar (the auxiliary bar that hosts the core Chat / "Welcome to
    # Copilot" view) so it doesn't auto-open over the layout on each boot/reload.
    "workbench.action.closeAuxiliaryBar",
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
        cmds = grid_commands(terms_per_quad(spec))
    elif layout == "captured":
        cmds = captured_commands(spec)
    else:
        raise ValueError(f"unknown layout '{layout}' for spec '{spec.get('name')}'")
    if spec.get("automation_bar"):
        # RESET (start of every recipe) closed the side bar; re-open the Automation view as the
        # FINAL boot step so it survives the rebuild (the extension also reveals it, but a fresh
        # captured/grid boot would otherwise close it again). See extension.js Use 5.
        cmds.append("vsterm.automationBar.focus")
    return cmds


def _layout_label(spec):
    if spec.get("layout") == "captured":
        return f"captured({len(spec.get('groups') or [])})"
    return f"2x2 {terms_per_quad(spec)}/quad"


def label(spec):
    base = _layout_label(spec)
    return f"persist [{base}]" if spec.get("persist") else base


def venv_env_map(raw, cwd):
    """The bare terminal env vars that activate the venv `raw` (no settings keys — see venv_env).

    `raw` is expanded ($HOME/$USER/~) and, if relative, resolved against the spec cwd (so
    `.venv` means <cwd>/.venv). VIRTUAL_ENV + a <venv>/bin PATH prefix is what `activate` does for
    tooling; `${env:PATH}` keeps the inherited PATH after ours, and PYTHONHOME:null clears a stray
    var that would otherwise shadow the venv. These override the inherited environment by design."""
    from vsterm.config import expand_cwd

    path = expand_cwd(raw)
    if not os.path.isabs(path):
        path = os.path.join(cwd, path)
    return {
        "VIRTUAL_ENV": path,
        "PATH": f"{path}/bin:${{env:PATH}}",
        "PYTHONHOME": None,  # JSON null -> VS Code removes the var from the terminal env
    }


def venv_env(raw, cwd):
    """venv terminal env as the per-platform settings keys (linux+osx — vsterm is POSIX)."""
    env = venv_env_map(raw, cwd)
    return {"terminal.integrated.env.linux": env, "terminal.integrated.env.osx": dict(env)}


# the vars `source <venv>/bin/activate` exports. `venv: false` clears any that LEAKED IN from the
# launch shell (e.g. vsterm started from an already-activated venv), so the spec's terminals start
# with no virtualenv marked active.
VENV_VARS = ("VIRTUAL_ENV", "VIRTUAL_ENV_PROMPT", "_OLD_VIRTUAL_PATH", "_OLD_VIRTUAL_PS1", "PYTHONHOME")


def venv_unset_map():
    """Terminal env that clears a leaked virtualenv — each var set to JSON null, which VS Code
    treats as 'remove this variable' from the terminal environment. (PATH is deliberately left
    alone: it can't be surgically un-prepended in static config without risking an empty PATH.)"""
    return {k: None for k in VENV_VARS}


def prompt_env(prompt, name, here):
    """The bare terminal env vars that drive the managed prompt for spec `name`.

    Read by User/vsterm-prompt.bash: VSTERM_PROMPT_BACKEND selects starship/oh-my-posh, VSTERM_ROOT
    anchors the vendored binary, and VSTERM_PROMPT_CONFIG (when the spec embeds a `config`) points
    at the file vsterm materializes at launch — ~/.vsterm.<name>/prompt.<ext> (see bin/build-specs
    --write-prompt). No config -> the backend's own default."""
    from vsterm import paths
    from vsterm.prompt import config_ext, validate

    backend = validate(prompt["backend"])
    env = {"VSTERM_PROMPT_BACKEND": backend, "VSTERM_ROOT": here}
    if prompt.get("config") is not None:
        ext = config_ext(backend)
        env["VSTERM_PROMPT_CONFIG"] = str(paths.sandbox(name) / f"prompt.{ext}")
    return env


def prompt_profile(here):
    """A bash terminal profile that sources the managed prompt rcfile. Forcing `--rcfile`
    bypasses ~/.bashrc, so the rcfile sources it back (see User/vsterm-prompt.bash)."""
    rc = os.path.join(here, "User", "vsterm-prompt.bash")
    return {"path": "bash", "args": ["--rcfile", rc, "-i"]}


def workspace_obj(spec, use_folder=False, here=None, src=None):
    """The full .code-workspace object for a spec (always includes the boot task).

    persist:true specs still carry the boot recipe — it SEEDS the layout on first
    launch. After that, bin/launch serves a boot-stripped copy (and skips reset-state)
    so VS Code restores your hand-edited layout instead of rebuilding. Persistence is
    enabled so the terminals come back too.

    `here` is the repo root (passed by bin/build-specs); required only when the spec has a
    `prompt`, whose terminal profile needs the absolute path to User/vsterm-prompt.bash.
    """
    from vsterm.config import expand_cwd

    cwd = expand_cwd(spec["cwd"])  # resolve $HOME/$USER/~ — VS Code won't, so bake it in
    settings = {"terminal.integrated.cwd": cwd}

    # terminal env is accumulated from every contributor (venv, prompt, …) and emitted ONCE,
    # since terminal.integrated.env.linux is a single key. Contributors use disjoint var names,
    # so a plain merge is collision-free. We do this via terminal.integrated.env rather than
    # `source`-ing in a shell so it applies uniformly to EVERY terminal and OVERRIDES the
    # inherited environment (entries are merged on top of the parent env).
    env = {}
    venv = spec.get("venv")
    if venv is False:
        env.update(venv_unset_map())       # `venv: false` -> scrub a leaked virtualenv
    elif venv:                             # a path string -> activate that venv
        env.update(venv_env_map(venv, cwd))
    if spec.get("prompt"):
        if here is None:
            raise ValueError("workspace_obj: spec has `prompt` but no `here` (repo root) given")
        env.update(prompt_env(spec["prompt"], spec.get("name", ""), here))
        # a per-spec bash profile sources the managed prompt rcfile; the env above tells it which
        # backend/config to use. Only set when `prompt` is present, so other specs are untouched.
        profile = {"vsterm": prompt_profile(here)}
        settings["terminal.integrated.profiles.linux"] = profile
        settings["terminal.integrated.profiles.osx"] = dict(profile)
        settings["terminal.integrated.defaultProfile.linux"] = "vsterm"
        settings["terminal.integrated.defaultProfile.osx"] = "vsterm"
    if env:
        settings["terminal.integrated.env.linux"] = env
        settings["terminal.integrated.env.osx"] = dict(env)

    if spec.get("persist"):
        # workspace-scoped override of the global enablePersistentSessions:false
        settings["terminal.integrated.enablePersistentSessions"] = True
    if spec.get("automation"):
        # name-based per-tab startup commands, read by the vsterm-automation extension
        settings["vsterm.automation"] = spec["automation"]
    if spec.get("automationFocus"):
        settings["vsterm.automationFocus"] = spec["automationFocus"]
    if spec.get("automation_bar"):
        # show the activity-bar "Automation" TreeView built from the automation map above
        # (one clickable row per tab name; greyed when that tab exists) — see extension.js
        settings["vsterm.automationBar"] = True
    if spec.get("browser"):
        # open VS Code's built-in Simple Browser to this URL on launch (read by the extension)
        settings["vsterm.browser"] = spec["browser"]
    if spec.get("tab_heat_map"):
        # tab-heat (User/vsterm-heat.js) infers activity from terminal OUTPUT in the DOM, so force
        # xterm's DOM renderer — the default GPU/canvas renderer draws to a canvas the script can't
        # observe (a background process's output would never register). Gated to heat specs only.
        settings["terminal.integrated.gpuAcceleration"] = "off"

    # identity for the extension: which spec drives this window, and the SOURCE file it came from
    # (absolute, passed by build-specs). The extension watches `vsterm.specFile` and notifies — with
    # relaunch advice — when the definition is edited (e.g. by `vsterm set`/`vsterm edit`).
    settings["vsterm.specName"] = spec.get("name")
    if src:
        settings["vsterm.specFile"] = str(src)

    # per-spec identity: name label in the title + colored title bar.
    # NOTE: keep ${rootName} at the END — bin/launch's focus matcher looks for
    # "<name> (Workspace)" in the window title.
    # A focus_on_hover spec gets an INVISIBLE marker (zero-width space) right after the name — the
    # only per-window signal the global injected hover JS (User/vsterm-hover.js) can read via
    # document.title, so pane focus-follows-mouse stays per-spec. Placed at the start so the
    # "(Workspace)" suffix the window matchers rely on is unchanged.
    bg, fg = spec_colors(spec)
    # invisible per-window markers right after the name — the only per-spec signal the globally
    # injected renderer scripts can read via document.title (so each behavior stays per-spec):
    # FOCUS_HOVER_MARK gates pane focus-follows-mouse, HEAT_MARK gates tab-heat. Both may be present.
    mark = (FOCUS_HOVER_MARK if spec.get("focus_on_hover") else "") + (HEAT_MARK if spec.get("tab_heat_map") else "")
    settings["window.title"] = (
        f"{spec.get('name', '?')}{mark}  •  ${{activeEditorShort}}${{separator}}${{rootName}}"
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
