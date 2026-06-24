"""JSON5 (non-strict) config loading: comments + trailing commas."""
import json
import os

from vsterm import config

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_loads_comments_and_trailing_commas():
    text = """
    {
        // line comment
        "a": 1,
        /* block
           comment */
        "b": [1, 2, 3,],   // trailing comma in array
        "c": {"x": true,}, // trailing comma in object
    }
    """
    assert config.loads(text) == {"a": 1, "b": [1, 2, 3], "c": {"x": True}}


def test_comment_markers_inside_strings_are_preserved():
    text = '{"url": "http://x/y", "note": "a /* not a comment */ b",}'
    assert config.loads(text) == {"url": "http://x/y", "note": "a /* not a comment */ b"}


def test_fallback_normalizer_is_stdlib_only():
    # the no-json5 path must produce strict JSON that stdlib can parse
    cleaned = config._TRAILING_COMMA.sub(r"\1", config._strip_comments('{"a":1, // c\n}'))
    assert json.loads(cleaned) == {"a": 1}


def test_real_specs_config_loads():
    cfg = config.load_specs(ROOT)
    assert isinstance(cfg.get("specs"), list) and cfg["specs"]
    for v in cfg["specs"]:
        assert v.get("name") and v.get("out") and v.get("cwd")


def test_load_specs_assembles_globals_plus_per_file_specs_sorted(tmp_path):
    d = tmp_path / "specs"
    d.mkdir()
    (d / "defaults.json").write_text('{ "useFolder": true }')
    (d / "zeta.json").write_text('{ "name": "zeta", "out": "o", "cwd": "/z" }')
    (d / "alpha.json").write_text('{ "name": "alpha", "out": "o", "cwd": "/a" }')
    (d / "notaspec.txt").write_text("ignored")  # non-json ignored
    cfg = config.load_specs(str(tmp_path))
    assert cfg["useFolder"] is True
    assert [v["name"] for v in cfg["specs"]] == ["alpha", "zeta"]  # sorted by name


def test_specs_in_subfolders_are_discovered_by_name(tmp_path):
    d = tmp_path / "specs"
    (d / "group").mkdir(parents=True)
    (d / "top.json").write_text('{ "name": "top", "out": "o", "cwd": "/t" }')
    (d / "group" / "nested.json").write_text('{ "name": "deep", "out": "o", "cwd": "/d" }')
    (d / "group" / "defaults.json").write_text('{ "useFolder": true }')  # any defaults.json skipped
    cfg = config.load_specs(str(tmp_path))
    # nested spec is found; reference name is the `name` field (not the path/filename)
    assert [v["name"] for v in cfg["specs"]] == ["deep", "top"]


def test_write_spec_updates_nested_file_in_place(tmp_path):
    here = str(tmp_path)
    d = tmp_path / "specs" / "team"
    d.mkdir(parents=True)
    (d / "qa.json").write_text('{ "name": "qa", "out": "o", "cwd": "/x" }')
    # an in-place update (snap/freeze/thaw) must rewrite the NESTED file, not make a flat duplicate
    p = config.write_spec(here, "qa", {"name": "qa", "out": "o2", "cwd": "/y"})
    assert p == str(d / "qa.json")
    assert not (tmp_path / "specs" / "qa.json").exists()        # no flat duplicate
    assert config.find_spec_file(here, "qa") == str(d / "qa.json")
    assert config.load_specs(here)["specs"][0]["out"] == "o2"   # updated in place


def test_new_spec_is_written_flat(tmp_path):
    here = str(tmp_path)
    (tmp_path / "specs").mkdir()
    p = config.write_spec(here, "fresh", {"name": "fresh", "out": "o", "cwd": "/f"})
    assert p == str(tmp_path / "specs" / "fresh.json")  # brand-new name -> flat default


def test_delete_spec_removes_nested_file(tmp_path):
    here = str(tmp_path)
    d = tmp_path / "specs" / "team"
    d.mkdir(parents=True)
    (d / "old.json").write_text('{ "name": "old", "out": "o", "cwd": "/o" }')
    assert config.delete_spec(here, "old") is True
    assert not (d / "old.json").exists()
    assert config.delete_spec(here, "old") is False  # already gone


def test_write_then_delete_spec_roundtrip(tmp_path):
    here = str(tmp_path)
    spec = {"name": "demo", "out": "workspaces/demo.code-workspace", "cwd": "$HOME/x"}
    path = config.write_spec(here, "demo", spec)
    assert os.path.basename(path) == "demo.json"
    assert config.loads(open(path).read())["name"] == "demo"  # header is valid JSON5
    assert [v["name"] for v in config.load_specs(here)["specs"]] == ["demo"]
    assert config.delete_spec(here, "demo") is True
    assert config.load_specs(here)["specs"] == []
    assert config.delete_spec(here, "demo") is False  # already gone
