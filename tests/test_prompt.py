"""Prompt-config serialization (vsterm.prompt) — pure, no I/O."""
import json

import pytest

from vsterm import prompt


def test_config_ext_per_backend():
    assert prompt.config_ext("starship") == "toml"
    assert prompt.config_ext("oh-my-posh") == "omp.json"


def test_unknown_backend_raises():
    with pytest.raises(ValueError):
        prompt.validate("powerlevel10k")
    with pytest.raises(ValueError):
        prompt.config_ext("nope")


def test_string_config_is_verbatim():
    raw = "add_newline = false\n[character]\nsuccess_symbol = '>'\n"
    assert prompt.config_text("starship", raw) == raw  # passed through untouched
    assert prompt.config_text("oh-my-posh", '{"blocks":[]}') == '{"blocks":[]}'


def test_ohmyposh_object_serializes_to_json():
    cfg = {"version": 2, "blocks": [{"type": "prompt"}]}
    out = prompt.config_text("oh-my-posh", cfg)
    assert json.loads(out) == cfg  # valid JSON round-trips


def test_starship_object_serializes_to_toml():
    cfg = {"add_newline": False, "character": {"success_symbol": ">"}}
    out = prompt.config_text("starship", cfg)
    # readable back as TOML (use stdlib tomllib when available, else assert key text)
    try:
        import tomllib
        assert tomllib.loads(out) == cfg
    except ModuleNotFoundError:  # py<3.11
        assert "add_newline = false" in out and "[character]" in out


def test_bad_config_type_raises():
    with pytest.raises(ValueError):
        prompt.config_text("starship", 42)


def test_builtin_toml_emitter_roundtrips():
    # the stdlib fallback used when tomli_w is absent (bin/build-specs on bare python3)
    cfg = {"add_newline": False, "command_timeout": 500, "format": "$all",
           "character": {"success_symbol": "[>](green)", "vimcmd_symbol": "[<](green)"},
           "palettes": {"nord": {"blue": "#88c0d0"}}}
    text = prompt._toml_dumps(cfg)
    try:
        import tomllib
        assert tomllib.loads(text) == cfg
    except ModuleNotFoundError:  # py<3.11: spot-check structure
        assert "[character]" in text and "[palettes.nord]" in text
        assert "add_newline = false" in text and "command_timeout = 500" in text
