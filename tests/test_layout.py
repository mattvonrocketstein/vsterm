"""Pin the boot-recipe behavior (the part that was painful to get right)."""
import pytest

from codeman import layout


def _count(cmds, name):
    return sum(1 for c in cmds if c == name)


def test_grid_base_has_4_terminals():
    c = layout.commands_for({"termsPerQuad": 1})
    assert c[:4] == layout.RESET
    assert "workbench.action.editorLayoutTwoByTwoGrid" in c
    assert _count(c, "workbench.action.createTerminalEditor") == 4


def test_grid_hka_has_8_terminals():
    c = layout.commands_for({"termsPerQuad": 2})
    assert _count(c, "workbench.action.createTerminalEditor") == 8


def test_spiral_uses_setEditorLayout_and_n_terminals():
    c = layout.commands_for({"layout": "spiral", "panes": 5})
    objs = [x for x in c if isinstance(x, dict)]
    assert len(objs) == 1 and objs[0]["command"] == "vscode.setEditorLayout"
    assert _count(c, "workbench.action.createTerminalEditor") == 5


def test_spiral_spec_leaf_count():
    def leaves(node):
        return sum(leaves(g) for g in node["groups"]) if "groups" in node else 1
    assert leaves(layout.spiral_spec(5)) == 5
    assert leaves(layout.spiral_spec(1)) == 1


def test_labels():
    assert layout.label({"termsPerQuad": 2}) == "2x2 2/quad"
    assert layout.label({"layout": "spiral", "panes": 5}) == "spiral(5)"


def test_workspace_obj_carries_cwd_and_folderOpen_boot():
    obj = layout.workspace_obj({"termsPerQuad": 1, "cwd": "/tmp/x"})
    assert obj["settings"]["terminal.integrated.cwd"] == "/tmp/x"
    assert obj["tasks"]["tasks"][0]["runOptions"]["runOn"] == "folderOpen"
    assert obj["tasks"]["inputs"][0]["command"] == "runCommands"
    assert obj["folders"] == []


def test_spiral_pane_limit_raises():
    with pytest.raises(ValueError):
        layout.commands_for({"layout": "spiral", "panes": 99})


def test_unknown_layout_raises():
    with pytest.raises(ValueError):
        layout.commands_for({"layout": "nope", "name": "x"})


def test_captured_layout_groups_without_names_still_get_a_terminal():
    v = {"layout": "captured", "editorLayout": {"orientation": 0, "groups": [{}, {}]},
         "groups": [["a"], []]}  # second group has no captured name
    c = layout.commands_for(v)
    assert _count(c, "workbench.action.createTerminalEditor") == 2  # one per group minimum


def test_captured_group_limit_raises():
    with pytest.raises(ValueError):
        layout.commands_for({"layout": "captured", "editorLayout": {}, "groups": [[]] * 99})


def test_persist_variant_keeps_boot_for_seeding_and_revives():
    # persist keeps the boot (it SEEDS the first launch) + enables session revival
    obj = layout.workspace_obj({"cwd": "/tmp/x", "persist": True, "termsPerQuad": 1})
    assert "tasks" in obj
    assert obj["settings"]["terminal.integrated.enablePersistentSessions"] is True
    assert obj["settings"]["terminal.integrated.cwd"] == "/tmp/x"


def test_nonpersist_variant_has_folderOpen_boot_and_no_persistence():
    obj = layout.workspace_obj({"cwd": "/tmp/x", "termsPerQuad": 1})
    assert obj["tasks"]["tasks"][0]["runOptions"]["runOn"] == "folderOpen"
    assert "terminal.integrated.enablePersistentSessions" not in obj["settings"]


def test_automation_injected_into_workspace_settings():
    obj = layout.workspace_obj(
        {"cwd": "/tmp/x", "termsPerQuad": 1, "automation": {"server": ["npm run dev"]}}
    )
    assert obj["settings"]["codeman.automation"] == {"server": ["npm run dev"]}


def test_no_automation_key_when_absent():
    obj = layout.workspace_obj({"cwd": "/tmp/x", "termsPerQuad": 1})
    assert "codeman.automation" not in obj["settings"]
    assert "codeman.automationFocus" not in obj["settings"]


def test_automation_focus_injected():
    obj = layout.workspace_obj(
        {"cwd": "/tmp/x", "termsPerQuad": 1,
         "automation": {"a": ["x"]}, "automationFocus": "a"}
    )
    assert obj["settings"]["codeman.automationFocus"] == "a"


def test_title_and_titlebar_color_injected():
    obj = layout.workspace_obj({"cwd": "/tmp/x", "termsPerQuad": 1, "name": "demo"})
    assert obj["settings"]["window.title"].startswith("demo")
    assert obj["settings"]["window.title"].rstrip().endswith("${rootName}")  # focus matcher relies on this
    cc = obj["settings"]["workbench.colorCustomizations"]
    assert "titleBar.activeBackground" in cc and "titleBar.activeForeground" in cc


def test_explicit_color_overrides_auto():
    bg, _ = layout.variant_colors({"name": "x", "color": "#123456"})
    assert bg == "#123456"


def test_auto_color_is_deterministic_per_name():
    assert layout.variant_colors({"name": "hka"}) == layout.variant_colors({"name": "hka"})


def test_persist_label_wraps_layout():
    assert layout.label({"persist": True, "termsPerQuad": 1}) == "persist [2x2 1/quad]"
    assert layout.label({"persist": True, "layout": "spiral", "panes": 5}) == "persist [spiral(5)]"
