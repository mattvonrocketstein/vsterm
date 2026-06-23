"""copy / freeze / thaw transforms + in-place JSON5 entry editing."""
import pytest

from vsterm import config, ops, scaffold

SAMPLE = """{
    // doc comment — must survive edits
    "useFolder": false,
    "specs": [
        { "name": "base", "out": "workspaces/base.code-workspace", "termsPerQuad": 1, "cwd": "/c" },
        { "name": "cmk", "out": "workspaces/cmk.code-workspace", "persist": true, "termsPerQuad": 2, "cwd": "/x", "automation": { "LHS": ["echo hi"] } },
    ],
}
"""


def _byname(text):
    return {v["name"]: v for v in config.loads(text)["specs"]}


def test_state_predicates():
    vs = _byname(SAMPLE)
    assert ops.is_thawed(vs["cmk"]) and not ops.is_frozen(vs["cmk"])
    assert ops.is_frozen(vs["base"]) and not ops.is_thawed(vs["base"])


def test_copied_entry_is_faithful_with_new_identity():
    src = _byname(SAMPLE)["cmk"]
    c = ops.copied_entry(src, "cmk2")
    assert c["name"] == "cmk2" and c["out"] == "workspaces/cmk2.code-workspace"
    assert c["persist"] is True and c["termsPerQuad"] == 2 and c["automation"] == src["automation"]


def test_thawed_entry_sets_persist_keeps_layout():
    src = _byname(SAMPLE)["base"]
    t = ops.thawed_entry(src, "base")
    assert t["persist"] is True and t["termsPerQuad"] == 1


def test_frozen_entry_bakes_capture_and_drops_persist():
    src = _byname(SAMPLE)["cmk"]
    f = ops.frozen_entry(src, "cmk", {"orientation": 0, "groups": [{}]}, [["a"]])
    assert "persist" not in f and "termsPerQuad" not in f
    assert f["layout"] == "captured" and f["editorLayout"]["orientation"] == 0 and f["groups"] == [["a"]]
    assert f["automation"] == src["automation"]  # copied through


def test_replace_spec_in_place_preserves_others_and_comments():
    src = _byname(SAMPLE)["base"]
    new = ops.thawed_entry(src, "base")
    out = scaffold.replace_spec(SAMPLE, "base", new)
    vs = _byname(out)
    assert vs["base"]["persist"] is True              # edited
    assert vs["cmk"]["termsPerQuad"] == 2             # untouched
    assert "// doc comment" in out                    # comments survive


def test_find_spec_span_handles_nested_braces_and_arrays():
    # cmk has a nested automation object + array — span must not stop early
    span = scaffold.find_spec_span(SAMPLE, "cmk")
    assert span is not None
    obj = config.loads(SAMPLE[span[0]:span[1]])
    assert obj["name"] == "cmk" and obj["automation"] == {"LHS": ["echo hi"]}


def test_replace_missing_raises():
    with pytest.raises(ValueError):
        scaffold.replace_spec(SAMPLE, "nope", {"name": "nope"})


def test_remove_spec_keeps_valid_json5_and_comments():
    out = scaffold.remove_spec(SAMPLE, "base")  # first entry
    vs = _byname(out)
    assert "base" not in vs and "cmk" in vs
    assert "// doc comment" in out

    out2 = scaffold.remove_spec(SAMPLE, "cmk")  # last entry
    assert [v["name"] for v in config.loads(out2)["specs"]] == ["base"]


def test_remove_only_entry_yields_empty_array():
    one = '{ "specs": [ { "name": "solo", "out": "o", "cwd": "c" } ] }'
    out = scaffold.remove_spec(one, "solo")
    assert config.loads(out)["specs"] == []


def test_remove_missing_raises():
    with pytest.raises(ValueError):
        scaffold.remove_spec(SAMPLE, "ghost")


def test_move_renames_in_place_preserving_position_and_others():
    # move == replace the src entry with a copied_entry under the new name
    src = _byname(SAMPLE)["base"]
    out = scaffold.replace_spec(SAMPLE, "base", ops.copied_entry(src, "base2"))
    names = [v["name"] for v in config.loads(out)["specs"]]
    assert names == ["base2", "cmk"]  # renamed in place; cmk position kept
    vs = _byname(out)
    assert vs["base2"]["out"] == "workspaces/base2.code-workspace"
    assert vs["cmk"]["termsPerQuad"] == 2 and "// doc comment" in out
