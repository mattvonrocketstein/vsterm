"""Pin the boot-recipe behavior (the part that was painful to get right)."""
import pytest

from vsterm import layout


def _count(cmds, name):
    return sum(1 for c in cmds if c == name)


def test_grid_base_has_4_terminals():
    c = layout.commands_for({"terminals_per_quad": 1})
    assert c[:4] == layout.RESET
    assert "workbench.action.editorLayoutTwoByTwoGrid" in c
    assert _count(c, "workbench.action.createTerminalEditor") == 4


def test_grid_hka_has_8_terminals():
    c = layout.commands_for({"terminals_per_quad": 2})
    assert _count(c, "workbench.action.createTerminalEditor") == 8


def test_labels():
    assert layout.label({"terminals_per_quad": 2}) == "2x2 2/quad"
    assert layout.label({"layout": "captured", "groups": [[], [], []]}) == "captured(3)"


def test_workspace_obj_carries_cwd_and_folderOpen_boot():
    obj = layout.workspace_obj({"terminals_per_quad": 1, "cwd": "/tmp/x"})
    assert obj["settings"]["terminal.integrated.cwd"] == "/tmp/x"
    assert obj["tasks"]["tasks"][0]["runOptions"]["runOn"] == "folderOpen"
    assert obj["tasks"]["inputs"][0]["command"] == "runCommands"
    assert obj["folders"] == []


def test_venv_activates_in_all_terminals_via_env():
    obj = layout.workspace_obj({"terminals_per_quad": 1, "cwd": "/tmp/x", "venv": "/opt/ve"})
    s = obj["settings"]
    for key in ("terminal.integrated.env.linux", "terminal.integrated.env.osx"):
        env = s[key]
        assert env["VIRTUAL_ENV"] == "/opt/ve"
        assert env["PATH"] == "/opt/ve/bin:${env:PATH}"  # venv prepended -> overrides inherited
        assert env["PYTHONHOME"] is None                 # cleared


def test_venv_relative_resolves_against_cwd():
    obj = layout.workspace_obj({"terminals_per_quad": 1, "cwd": "/home/u/proj", "venv": ".venv"})
    assert obj["settings"]["terminal.integrated.env.linux"]["VIRTUAL_ENV"] == "/home/u/proj/.venv"


def test_no_venv_sets_no_terminal_env():
    obj = layout.workspace_obj({"terminals_per_quad": 1, "cwd": "/tmp/x"})
    assert not any(k.startswith("terminal.integrated.env") for k in obj["settings"])


def test_venv_false_unsets_leaked_virtualenv_vars():
    obj = layout.workspace_obj({"terminals_per_quad": 1, "cwd": "/tmp/x", "venv": False})
    env = obj["settings"]["terminal.integrated.env.linux"]
    # each venv marker set to JSON null -> VS Code removes it from the terminal env
    assert env["VIRTUAL_ENV"] is None and env["VIRTUAL_ENV_PROMPT"] is None
    assert env["_OLD_VIRTUAL_PATH"] is None and env["PYTHONHOME"] is None
    assert "PATH" not in env  # PATH is left intact (never nuked)
    assert obj["settings"]["terminal.integrated.env.osx"]["VIRTUAL_ENV"] is None  # mirrored to osx


def test_prompt_starship_sets_profile_and_env():
    obj = layout.workspace_obj(
        {"name": "qa", "terminals_per_quad": 1, "cwd": "/tmp/x",
         "prompt": {"backend": "starship", "config": {"add_newline": False}}},
        here="/repo")
    s = obj["settings"]
    assert s["terminal.integrated.defaultProfile.linux"] == "vsterm"
    assert s["terminal.integrated.profiles.linux"]["vsterm"]["args"] == \
        ["--rcfile", "/repo/User/vsterm-prompt.bash", "-i"]
    env = s["terminal.integrated.env.linux"]
    assert env["VSTERM_PROMPT_BACKEND"] == "starship"
    assert env["VSTERM_ROOT"] == "/repo"
    assert env["VSTERM_PROMPT_CONFIG"].endswith("qa/prompt.toml")  # in qa's sandbox (new or legacy)


def test_prompt_ohmyposh_backend_and_ext():
    obj = layout.workspace_obj(
        {"name": "ops", "terminals_per_quad": 1, "cwd": "/tmp/x",
         "prompt": {"backend": "oh-my-posh", "config": {"version": 2}}},
        here="/repo")
    env = obj["settings"]["terminal.integrated.env.linux"]
    assert env["VSTERM_PROMPT_BACKEND"] == "oh-my-posh"
    assert env["VSTERM_PROMPT_CONFIG"].endswith("ops/prompt.omp.json")  # in ops's sandbox


def test_prompt_without_config_omits_config_var():
    obj = layout.workspace_obj(
        {"name": "qa", "terminals_per_quad": 1, "cwd": "/tmp/x", "prompt": {"backend": "starship"}},
        here="/repo")
    assert "VSTERM_PROMPT_CONFIG" not in obj["settings"]["terminal.integrated.env.linux"]


def test_prompt_without_here_raises():
    with pytest.raises(ValueError):
        layout.workspace_obj({"name": "qa", "cwd": "/tmp/x", "prompt": {"backend": "starship"}})


def test_no_prompt_sets_no_profile():
    s = layout.workspace_obj({"name": "n", "terminals_per_quad": 1, "cwd": "/tmp/x"})["settings"]
    assert not any(k.startswith("terminal.integrated.profiles") for k in s)
    assert not any(k.startswith("terminal.integrated.defaultProfile") for k in s)


def test_venv_and_prompt_coexist_in_one_env():
    obj = layout.workspace_obj(
        {"name": "qa", "terminals_per_quad": 1, "cwd": "/home/u/p", "venv": ".venv",
         "prompt": {"backend": "starship", "config": {"add_newline": False}}},
        here="/repo")
    env = obj["settings"]["terminal.integrated.env.linux"]
    assert env["VIRTUAL_ENV"] == "/home/u/p/.venv"      # venv contribution
    assert env["VSTERM_PROMPT_BACKEND"] == "starship"   # prompt contribution
    assert env["PYTHONHOME"] is None                    # venv semantics preserved


def test_unknown_layout_raises():
    with pytest.raises(ValueError):
        layout.commands_for({"layout": "nope", "name": "x"})


def test_automation_bar_reopens_view_as_final_boot_step():
    c = layout.commands_for({"terminals_per_quad": 1, "automation_bar": True})
    assert c[-1] == "vsterm.automationBar.focus"  # after RESET's closeSidebar + layout build


def test_no_automation_bar_no_focus_command():
    c = layout.commands_for({"terminals_per_quad": 1})
    assert "vsterm.automationBar.focus" not in c


def test_captured_layout_groups_without_names_still_get_a_terminal():
    v = {"layout": "captured", "editorLayout": {"orientation": 0, "groups": [{}, {}]},
         "groups": [["a"], []]}  # second group has no captured name
    c = layout.commands_for(v)
    assert _count(c, "workbench.action.createTerminalEditor") == 2  # one per group minimum


def test_captured_multi_tab_group_tabs_into_active_group():
    # a group with >1 terminal: first fills the group, the rest must tab INTO it (not split
    # new groups) — so only the FIRST is createTerminalEditor; the rest are newTerminalInActiveGroup
    v = {"layout": "captured", "editorLayout": {"orientation": 0, "groups": [{}]},
         "groups": [["a", "b", "c"]]}
    c = layout.commands_for(v)
    assert _count(c, "workbench.action.createTerminalEditor") == 1
    assert _count(c, "vsterm.newTerminalInActiveGroup") == 2
    # all three names still get restored
    renames = [x for x in c if isinstance(x, dict)
               and x.get("command") == "workbench.action.terminal.renameWithArg"]
    assert [r["args"]["name"] for r in renames] == ["a", "b", "c"]


def test_captured_cwd_applied_to_default_tabs_not_named_ones():
    # default ("bash"/unnamed) tabs are cd'd into the spec cwd; a custom-named tab is left alone
    v = {"layout": "captured", "cwd": "/tmp/work",
         "editorLayout": {"orientation": 0, "groups": [{}, {}]},
         "groups": [["bash", "claude"], [None]]}
    c = layout.commands_for(v)
    cds = [x for x in c if isinstance(x, dict)
           and x.get("command") == "workbench.action.terminal.sendSequence"]
    # two default tabs ("bash" + the unnamed one) -> two cd's; "claude" gets none
    assert len(cds) == 2
    assert all(d["args"]["text"] == "cd /tmp/work\r" for d in cds)
    # "claude" is the only tab that gets renamed; "bash" is default so it is not
    renames = [x for x in c if isinstance(x, dict)
               and x.get("command") == "workbench.action.terminal.renameWithArg"]
    assert [r["args"]["name"] for r in renames] == ["claude"]


def test_captured_no_cwd_adds_no_cd():
    v = {"layout": "captured", "editorLayout": {"orientation": 0, "groups": [{}]},
         "groups": [["bash"]]}  # no cwd on the spec
    c = layout.commands_for(v)
    assert not any(isinstance(x, dict)
                   and x.get("command") == "workbench.action.terminal.sendSequence" for x in c)


def test_captured_group_limit_raises():
    with pytest.raises(ValueError):
        layout.commands_for({"layout": "captured", "editorLayout": {}, "groups": [[]] * 99})


def test_persist_spec_keeps_boot_for_seeding_and_revives():
    # persist keeps the boot (it SEEDS the first launch) + enables session revival
    obj = layout.workspace_obj({"cwd": "/tmp/x", "persist": True, "terminals_per_quad": 1})
    assert "tasks" in obj
    assert obj["settings"]["terminal.integrated.enablePersistentSessions"] is True
    assert obj["settings"]["terminal.integrated.cwd"] == "/tmp/x"


def test_nonpersist_spec_has_folderOpen_boot_and_no_persistence():
    obj = layout.workspace_obj({"cwd": "/tmp/x", "terminals_per_quad": 1})
    assert obj["tasks"]["tasks"][0]["runOptions"]["runOn"] == "folderOpen"
    assert "terminal.integrated.enablePersistentSessions" not in obj["settings"]


def test_automation_injected_into_workspace_settings():
    obj = layout.workspace_obj(
        {"cwd": "/tmp/x", "terminals_per_quad": 1, "automation": {"server": ["npm run dev"]}}
    )
    assert obj["settings"]["vsterm.automation"] == {"server": ["npm run dev"]}


def test_no_automation_key_when_absent():
    obj = layout.workspace_obj({"cwd": "/tmp/x", "terminals_per_quad": 1})
    assert "vsterm.automation" not in obj["settings"]
    assert "vsterm.automationFocus" not in obj["settings"]


def test_automation_focus_injected():
    obj = layout.workspace_obj(
        {"cwd": "/tmp/x", "terminals_per_quad": 1,
         "automation": {"a": ["x"]}, "automationFocus": "a"}
    )
    assert obj["settings"]["vsterm.automationFocus"] == "a"


def test_automation_bar_injected_into_workspace_settings():
    obj = layout.workspace_obj(
        {"cwd": "/tmp/x", "terminals_per_quad": 1, "automation": {"a": ["x"]}, "automation_bar": True}
    )
    assert obj["settings"]["vsterm.automationBar"] is True


def test_no_automation_bar_key_when_absent():
    obj = layout.workspace_obj({"cwd": "/tmp/x", "terminals_per_quad": 1})
    assert "vsterm.automationBar" not in obj["settings"]


def test_browser_url_injected():
    obj = layout.workspace_obj(
        {"cwd": "/tmp/x", "terminals_per_quad": 1, "browser": "https://example.com"}
    )
    assert obj["settings"]["vsterm.browser"] == "https://example.com"


def test_no_browser_key_when_absent():
    obj = layout.workspace_obj({"cwd": "/tmp/x", "terminals_per_quad": 1})
    assert "vsterm.browser" not in obj["settings"]


def test_title_and_titlebar_color_injected():
    obj = layout.workspace_obj({"cwd": "/tmp/x", "terminals_per_quad": 1, "name": "demo"})
    assert obj["settings"]["window.title"].startswith("demo")
    assert obj["settings"]["window.title"].rstrip().endswith("${rootName}")  # focus matcher relies on this
    cc = obj["settings"]["workbench.colorCustomizations"]
    assert "titleBar.activeBackground" in cc and "titleBar.activeForeground" in cc


def test_theme_injects_quadrant_driver_colors_into_color_customizations():
    obj = layout.workspace_obj({"cwd": "/tmp/x", "terminals_per_quad": 1, "name": "n", "theme": "nord"})
    cc = obj["settings"]["workbench.colorCustomizations"]
    assert cc["charts.blue"] == "#88c0d0"        # the NW quadrant driver (Frost cyan)
    assert "titleBar.activeBackground" in cc     # title-bar color still present alongside


def test_tab_heat_map_flag_adds_title_marker_and_forces_dom_renderer():
    obj = layout.workspace_obj({"cwd": "/tmp/x", "terminals_per_quad": 1, "name": "demo", "tab_heat_map": True})
    s = obj["settings"]
    assert layout.HEAT_MARK in s["window.title"]                     # gates User/vsterm-heat.js
    assert s["window.title"].rstrip().endswith("${rootName}")        # focus matcher still intact
    assert s["terminal.integrated.gpuAcceleration"] == "off"         # DOM renderer -> output observable


def test_no_heat_means_no_marker_or_gpu_key():
    s = layout.workspace_obj({"cwd": "/tmp/x", "terminals_per_quad": 1, "name": "demo"})["settings"]
    assert layout.HEAT_MARK not in s["window.title"]
    assert "terminal.integrated.gpuAcceleration" not in s


def test_heat_and_focus_hover_markers_coexist():
    s = layout.workspace_obj(
        {"cwd": "/tmp/x", "terminals_per_quad": 1, "name": "demo",
         "tab_heat_map": True, "focus_on_hover": True})["settings"]
    assert layout.HEAT_MARK in s["window.title"] and layout.FOCUS_HOVER_MARK in s["window.title"]
    assert layout.HEAT_MARK != layout.FOCUS_HOVER_MARK              # distinct codepoints
    assert s["window.title"].rstrip().endswith("${rootName}")


def test_spec_identity_injected_for_the_extension():
    # the extension watches vsterm.specFile and labels its notice with vsterm.specName
    s = layout.workspace_obj({"cwd": "/tmp/x", "terminals_per_quad": 1, "name": "demo"},
                             src="/home/u/.vsterm/specs/demo.json")["settings"]
    assert s["vsterm.specName"] == "demo"
    assert s["vsterm.specFile"] == "/home/u/.vsterm/specs/demo.json"
    # no src -> name still present, file omitted (older/queryless callers)
    s2 = layout.workspace_obj({"cwd": "/tmp/x", "terminals_per_quad": 1, "name": "demo"})["settings"]
    assert s2["vsterm.specName"] == "demo" and "vsterm.specFile" not in s2


def test_nord_is_a_full_theme_amber_is_accent_only():
    from vsterm import themes
    nord = themes.theme_customizations("nord")
    # full workbench surfaces, mapped to the right Nord groups
    assert nord["editor.background"] == themes.NORD[0]      # Polar Night
    assert nord["editor.foreground"] == themes.NORD[4]      # Snow Storm
    assert nord["terminal.ansiRed"] == themes.NORD[11]      # Aurora
    assert nord["terminal.ansiGreen"] == themes.NORD[14]    # Aurora
    assert nord["charts.blue"] == themes.NORD[8]            # Frost quadrant driver still present
    assert len(nord) > 50
    # amber stays accent-only (just the four quadrant drivers)
    assert set(themes.theme_customizations("amber")) == set(themes.QUADRANT_KEYS)


def test_matrix_is_a_full_theme_from_canonical_palette():
    from vsterm import themes
    m = themes.theme_customizations("matrix")
    assert m["editor.background"] == themes.MATRIX["bg"] == "#0D0208"   # canonical Vampire Black
    assert m["editor.foreground"] == themes.MATRIX["fg"]               # nvim soft-green fg
    assert m["editorCursor.foreground"] == "#00FF41"                   # canonical Erin
    assert m["terminal.ansiGreen"] == themes.MATRIX["pure"]            # green-dominant ANSI
    assert m["charts.blue"] == "#00FF41"                               # quadrant driver still present
    assert len(m) > 50                                                  # full theme, not accent-only
    # the `green` alias resolves to matrix
    assert themes.theme_customizations("green") == m


def test_no_theme_adds_no_chart_colors():
    cc = layout.workspace_obj({"cwd": "/tmp/x", "terminals_per_quad": 1, "name": "n"})["settings"][
        "workbench.colorCustomizations"]
    assert not any(k.startswith("charts.") for k in cc)  # unthemed -> CSS falls back to Nord


def test_theme_titlebar_used_when_no_explicit_color():
    from vsterm.themes import theme_titlebar

    assert layout.spec_colors({"name": "n", "theme": "nord"}) == theme_titlebar("nord")


def test_explicit_color_beats_theme_titlebar():
    bg, _ = layout.spec_colors({"name": "n", "theme": "nord", "color": "#123456"})
    assert bg == "#123456"


def test_explicit_color_overrides_auto():
    bg, _ = layout.spec_colors({"name": "x", "color": "#123456"})
    assert bg == "#123456"


def test_auto_color_is_deterministic_per_name():
    assert layout.spec_colors({"name": "hka"}) == layout.spec_colors({"name": "hka"})


def test_persist_label_wraps_layout():
    assert layout.label({"persist": True, "terminals_per_quad": 1}) == "persist [2x2 1/quad]"
    assert layout.label({"persist": True, "layout": "captured", "groups": [[], []]}) == "persist [captured(2)]"
