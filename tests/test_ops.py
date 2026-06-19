"""copy / freeze / thaw transforms + in-place JSON5 entry editing."""
import pytest

from codeman import config, ops, scaffold

SAMPLE = """{
    // doc comment — must survive edits
    "useFolder": false,
    "variants": [
        { "name": "base", "out": "workspaces/base.code-workspace", "termsPerQuad": 1, "cwd": "/c" },
        { "name": "cmk", "out": "workspaces/cmk.code-workspace", "persist": true, "layout": "spiral", "panes": 5, "cwd": "/x", "automation": { "LHS": ["echo hi"] } },
    ],
}
"""


def _byname(text):
    return {v["name"]: v for v in config.loads(text)["variants"]}


def test_state_predicates():
    vs = _byname(SAMPLE)
    assert ops.is_thawed(vs["cmk"]) and not ops.is_frozen(vs["cmk"])
    assert ops.is_frozen(vs["base"]) and not ops.is_thawed(vs["base"])


def test_copied_entry_is_faithful_with_new_identity():
    src = _byname(SAMPLE)["cmk"]
    c = ops.copied_entry(src, "cmk2")
    assert c["name"] == "cmk2" and c["out"] == "workspaces/cmk2.code-workspace"
    assert c["persist"] is True and c["layout"] == "spiral" and c["automation"] == src["automation"]


def test_thawed_entry_sets_persist_keeps_layout():
    src = _byname(SAMPLE)["base"]
    t = ops.thawed_entry(src, "base")
    assert t["persist"] is True and t["termsPerQuad"] == 1


def test_frozen_entry_bakes_capture_and_drops_persist():
    src = _byname(SAMPLE)["cmk"]
    f = ops.frozen_entry(src, "cmk", {"orientation": 0, "groups": [{}]}, [["a"]])
    assert "persist" not in f and "panes" not in f
    assert f["layout"] == "captured" and f["editorLayout"]["orientation"] == 0 and f["groups"] == [["a"]]
    assert f["automation"] == src["automation"]  # copied through


def test_replace_variant_in_place_preserves_others_and_comments():
    src = _byname(SAMPLE)["base"]
    new = ops.thawed_entry(src, "base")
    out = scaffold.replace_variant(SAMPLE, "base", new)
    vs = _byname(out)
    assert vs["base"]["persist"] is True          # edited
    assert vs["cmk"]["panes"] == 5                 # untouched
    assert "// doc comment" in out                 # comments survive


def test_find_variant_span_handles_nested_braces_and_arrays():
    # cmk has a nested automation object + array — span must not stop early
    span = scaffold.find_variant_span(SAMPLE, "cmk")
    assert span is not None
    obj = config.loads(SAMPLE[span[0]:span[1]])
    assert obj["name"] == "cmk" and obj["automation"] == {"LHS": ["echo hi"]}


def test_replace_missing_raises():
    with pytest.raises(ValueError):
        scaffold.replace_variant(SAMPLE, "nope", {"name": "nope"})


def test_remove_variant_keeps_valid_json5_and_comments():
    out = scaffold.remove_variant(SAMPLE, "base")  # first entry
    vs = _byname(out)
    assert "base" not in vs and "cmk" in vs
    assert "// doc comment" in out

    out2 = scaffold.remove_variant(SAMPLE, "cmk")  # last entry
    assert [v["name"] for v in config.loads(out2)["variants"]] == ["base"]


def test_remove_only_entry_yields_empty_array():
    one = '{ "variants": [ { "name": "solo", "out": "o", "cwd": "c" } ] }'
    out = scaffold.remove_variant(one, "solo")
    assert config.loads(out)["variants"] == []


def test_remove_missing_raises():
    with pytest.raises(ValueError):
        scaffold.remove_variant(SAMPLE, "ghost")


def test_move_renames_in_place_preserving_position_and_others():
    # move == replace the src entry with a copied_entry under the new name
    src = _byname(SAMPLE)["base"]
    out = scaffold.replace_variant(SAMPLE, "base", ops.copied_entry(src, "base2"))
    names = [v["name"] for v in config.loads(out)["variants"]]
    assert names == ["base2", "cmk"]  # renamed in place; cmk position kept
    vs = _byname(out)
    assert vs["base2"]["out"] == "workspaces/base2.code-workspace"
    assert vs["cmk"]["panes"] == 5 and "// doc comment" in out
