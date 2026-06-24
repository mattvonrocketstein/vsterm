"""copy / freeze / thaw pure transforms over spec entries."""
from vsterm import config, ops

SAMPLE = """{
    "specs": [
        { "name": "base", "out": "workspaces/base.code-workspace", "terminals_per_quad": 1, "cwd": "/c" },
        { "name": "cmk", "out": "workspaces/cmk.code-workspace", "persist": true, "terminals_per_quad": 2, "cwd": "/x", "automation": { "LHS": ["echo hi"] } },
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
    assert c["persist"] is True and c["terminals_per_quad"] == 2 and c["automation"] == src["automation"]


def test_thawed_entry_sets_persist_keeps_layout():
    src = _byname(SAMPLE)["base"]
    t = ops.thawed_entry(src, "base")
    assert t["persist"] is True and t["terminals_per_quad"] == 1


def test_frozen_entry_bakes_capture_and_drops_persist():
    src = _byname(SAMPLE)["cmk"]
    f = ops.frozen_entry(src, "cmk", {"orientation": 0, "groups": [{}]}, [["a"]])
    assert "persist" not in f and "terminals_per_quad" not in f
    assert f["layout"] == "captured" and f["editorLayout"]["orientation"] == 0 and f["groups"] == [["a"]]
    assert f["automation"] == src["automation"]  # copied through
