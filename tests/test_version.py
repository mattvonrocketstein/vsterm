"""`vsterm version` data collection (vsterm.version) — structure + JSON + render, best-effort."""
import json

from vsterm import version


def test_collect_returns_serializable_structured_data():
    data = version.collect("zz_no_such_spec")  # a sandbox that doesn't exist
    # every probe is best-effort, so collect never raises and always has the shape
    for key in ("vsterm_version", "spec", "sandbox", "sandbox_exists", "running",
                "extensions_dir", "code_binary", "vscode_version", "product", "platform",
                "hardware", "extensions_installed", "extensions_declared", "sizes"):
        assert key in data
    assert data["spec"] == "zz_no_such_spec"
    assert data["sandbox"].endswith("/sandboxes/zz_no_such_spec")  # new ~/.vsterm/sandboxes location
    assert data["sandbox_exists"] is False and data["running"] is False
    assert isinstance(data["extensions_installed"], list)
    json.loads(json.dumps(data))  # JSON-serializable (what --json emits)


def test_render_produces_sectioned_text():
    text = version.render(version.collect("zz_no_such_spec"))
    assert isinstance(text, str)
    assert "=== Instance ===" in text and "=== Platform ===" in text
    assert "spec          : zz_no_such_spec" in text


def test_main_json_flag(capsys):
    rc = version.main(["zz_no_such_spec", "--json"])
    assert rc == 0
    out = capsys.readouterr().out
    assert json.loads(out)["spec"] == "zz_no_such_spec"  # stdout is clean JSON
