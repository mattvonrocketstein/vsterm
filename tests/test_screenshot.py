"""vsterm.screenshot — window selection (pure) + capture guard rails. No X/xdotool needed."""
from vsterm import screenshot


def test_select_prefers_the_workspace_window():
    udd = "/home/u/.vsterm/sandboxes/qa"
    cands = [
        ("100", f"/x/code --user-data-dir={udd} a", "code"),
        ("200", f"/x/code --user-data-dir={udd} a", "qa (Workspace)"),
    ]
    assert screenshot._select_window(udd, cands) == "200"


def test_select_falls_back_to_first_udd_match():
    udd = "/u/sandboxes/qa"
    cands = [("100", f"code --user-data-dir={udd} x", "code"),
             ("200", "code --user-data-dir=/other y", "other (Workspace)")]
    assert screenshot._select_window(udd, cands) == "100"  # only the udd match; no Workspace title


def test_select_no_match_returns_none():
    cands = [("1", "code --user-data-dir=/u/sandboxes/other z", "x")]
    assert screenshot._select_window("/u/sandboxes/qa", cands) is None


def test_select_respects_token_boundary():
    # the trailing-space token must keep `.../r2` from matching `.../r2x`
    cands = [("1", "code --user-data-dir=/u/sandboxes/r2x z", "r2x (Workspace)")]
    assert screenshot._select_window("/u/sandboxes/r2", cands) is None


def test_capture_errors_when_tools_missing(monkeypatch):
    monkeypatch.setattr(screenshot.shutil, "which", lambda t: None)
    assert screenshot.capture("qa") == 1  # xdotool / import absent


def test_capture_errors_when_no_sandbox(monkeypatch, tmp_path):
    monkeypatch.setattr(screenshot.shutil, "which", lambda t: f"/usr/bin/{t}")  # tools present
    monkeypatch.setattr(screenshot.paths, "sandbox", lambda n: tmp_path / "missing")
    assert screenshot.capture("qa") == 1


def test_main_usage_and_help():
    assert screenshot.main([]) == 2
    assert screenshot.main(["--help"]) == 0
