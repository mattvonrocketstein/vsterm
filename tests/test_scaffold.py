"""Scaffolding a new variant must preserve JSON5 (comments/commas) and stay parseable."""
from codeman import config, scaffold

NEW = {"name": "zztest", "out": "workspaces/zztest.code-workspace", "termsPerQuad": 1, "cwd": "/tmp/zz"}


def _check(sample):
    out = scaffold.add_variant(sample, NEW)
    cfg = config.loads(out)  # must still parse as JSON5
    names = [v["name"] for v in cfg["variants"]]
    assert names[-1] == "zztest"  # appended at the end
    return out, names


def test_append_with_trailing_comma_and_comments():
    sample = """{
    // a doc comment
    "useFolder": false,
    "variants": [
        { "name": "a", "out": "o", "cwd": "c" },
        { "name": "b", "out": "o2", "cwd": "c2" },
    ],
}
"""
    out, names = _check(sample)
    assert names == ["a", "b", "zztest"]
    assert "// a doc comment" in out  # comments preserved


def test_append_without_trailing_comma():
    sample = '{ "variants": [ { "name": "a", "out": "o", "cwd": "c" } ] }'
    _check(sample)


def test_append_to_empty_array():
    sample = '{ "variants": [] }'
    _, names = _check(sample)
    assert names == ["zztest"]


def test_nested_arrays_dont_confuse_close_detection():
    # automation arrays contain '[' / ']' — the close-finder must match the right bracket
    sample = """{
    "variants": [
        { "name": "a", "cwd": "c", "automation": { "LHS": ["echo hi"] } },
    ],
}
"""
    _, names = _check(sample)
    assert names == ["a", "zztest"]
