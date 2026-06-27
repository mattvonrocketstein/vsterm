"""Smart `vsterm thaw` orchestration — capture + relaunch a live in-place thaw, plain otherwise.

Shell-outs are stubbed (recorded). The `_is_persist` stub is STATEFUL: it models that `spec-op snap`
rewrites the spec as a frozen recipe (ops.frozen_entry drops persist) and `spec-op thaw` flips it back
on — so a live thaw always ends persisting, even when it started thawed.
"""
from vsterm import cli


def _spy(monkeypatch, running, persist=False, snap_ok=True):
    calls = []
    state = {"persist": persist}

    def py(*a):
        calls.append(("py", *a))
        if a[:2] == ("spec-op", "snap"):
            if not snap_ok:
                return 1                 # capture failed -> spec untouched (persist unchanged)
            state["persist"] = False     # snap bakes a FROZEN captured recipe
        elif a[:2] == ("spec-op", "thaw"):
            state["persist"] = True       # thaw flips persist on
        return 0

    monkeypatch.setattr(cli, "_running", lambda name: running)
    monkeypatch.setattr(cli, "_is_persist", lambda name: state["persist"])
    monkeypatch.setattr(cli, "_py", py)
    monkeypatch.setattr(cli, "_sh", lambda *a: calls.append(("sh", *a)) or 0)
    monkeypatch.setattr(cli, "_build_q", lambda: calls.append(("build",)) or 0)
    return calls


def _has(calls, *prefix):
    return any(c[: len(prefix)] == prefix for c in calls)


def test_live_frozen_inplace_snaps_thaws_relaunches(monkeypatch):
    calls = _spy(monkeypatch, running=True, persist=False)
    assert cli.c_thaw(["cmk"]) == 0
    snap, thaw, launch = ("py", "spec-op", "snap", "cmk"), ("py", "spec-op", "thaw", "cmk"), ("sh", "launch", "cmk")
    assert snap in calls and thaw in calls and launch in calls
    assert calls.index(snap) < calls.index(thaw) < calls.index(launch)  # capture -> persist -> relaunch


def test_live_already_persist_still_ends_persisting(monkeypatch):
    # cmk already thawed + running: snap re-freezes it, so thaw must run again to restore persist.
    calls = _spy(monkeypatch, running=True, persist=True)
    assert cli.c_thaw(["cmk"]) == 0
    assert _has(calls, "py", "spec-op", "snap", "cmk")
    assert _has(calls, "py", "spec-op", "thaw", "cmk")  # re-flips persist after snap dropped it
    assert _has(calls, "sh", "launch", "cmk")


def test_stopped_frozen_inplace_just_flips_persist(monkeypatch):
    calls = _spy(monkeypatch, running=False, persist=False)
    assert cli.c_thaw(["cmk"]) == 0
    assert _has(calls, "py", "spec-op", "thaw", "cmk")
    assert not _has(calls, "py", "spec-op", "snap")     # nothing live to capture
    assert not _has(calls, "sh", "launch")              # don't open a stopped spec


def test_stopped_already_persist_is_a_noop(monkeypatch):
    calls = _spy(monkeypatch, running=False, persist=True)
    assert cli.c_thaw(["cmk"]) == 0
    assert calls == []  # already thawed, nothing live — just a notice


def test_no_capture_does_not_touch_window(monkeypatch):
    calls = _spy(monkeypatch, running=True, persist=False)
    assert cli.c_thaw(["cmk", "--no-capture"]) == 0
    assert not _has(calls, "py", "spec-op", "snap")     # no capture
    assert _has(calls, "py", "spec-op", "thaw", "cmk")  # flag stripped from positionals; still flips
    assert not _has(calls, "sh", "launch")              # window left running, applies on next launch


def test_no_launch_captures_but_skips_relaunch(monkeypatch):
    calls = _spy(monkeypatch, running=True, persist=False)
    assert cli.c_thaw(["cmk", "--no-launch"]) == 0
    assert _has(calls, "py", "spec-op", "snap", "cmk")
    assert _has(calls, "py", "spec-op", "thaw", "cmk")
    assert not _has(calls, "sh", "launch")


def test_thaw_to_dest_is_plain(monkeypatch):
    calls = _spy(monkeypatch, running=True, persist=False)
    assert cli.c_thaw(["cmk", "cmkX"]) == 0
    assert _has(calls, "py", "spec-op", "thaw", "cmk", "cmkX")
    assert not _has(calls, "py", "spec-op", "snap")     # dest fork doesn't capture the live window
    assert not _has(calls, "sh", "launch")


def test_snap_failure_falls_back_to_plain_thaw(monkeypatch):
    calls = _spy(monkeypatch, running=True, persist=False, snap_ok=False)
    assert cli.c_thaw(["cmk"]) == 0
    assert _has(calls, "py", "spec-op", "snap", "cmk")  # attempted
    assert _has(calls, "py", "spec-op", "thaw", "cmk")  # still thaws (from existing recipe)
    assert _has(calls, "sh", "launch", "cmk")           # and still relaunches
