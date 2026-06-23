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
    cfg = config.load(os.path.join(ROOT, "specs", "specs.json"))
    assert isinstance(cfg.get("specs"), list) and cfg["specs"]
    for v in cfg["specs"]:
        assert v.get("name") and v.get("out") and v.get("cwd")
