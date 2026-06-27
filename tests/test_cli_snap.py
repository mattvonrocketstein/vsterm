"""Smart `vsterm snap` orchestration — capture then launch the result (live snap), plain otherwise."""
from vsterm import cli


def _spy(monkeypatch, running):
    calls = []
    monkeypatch.setattr(cli, "_running", lambda name: running)
    monkeypatch.setattr(cli, "_py", lambda *a: calls.append(("py", *a)) or 0)
    monkeypatch.setattr(cli, "_sh", lambda *a: calls.append(("sh", *a)) or 0)
    monkeypatch.setattr(cli, "_build_q", lambda: calls.append(("build",)) or 0)
    return calls


def _has(calls, *prefix):
    return any(c[: len(prefix)] == prefix for c in calls)


def test_live_inplace_recaptures_and_relaunches_src(monkeypatch):
    calls = _spy(monkeypatch, running=True)
    assert cli.c_snap(["cmk"]) == 0
    snap, launch = ("py", "spec-op", "snap", "cmk"), ("sh", "launch", "cmk")
    assert snap in calls and launch in calls
    assert calls.index(snap) < calls.index(launch)  # capture -> relaunch


def test_live_fork_launches_dest(monkeypatch):
    calls = _spy(monkeypatch, running=True)
    assert cli.c_snap(["cmk", "cmkX"]) == 0
    assert _has(calls, "py", "spec-op", "snap", "cmk", "cmkX")
    assert _has(calls, "sh", "launch", "cmkX")          # opens the new spec, not src
    assert not _has(calls, "sh", "launch", "cmk")


def test_force_is_forwarded_and_still_launches(monkeypatch):
    calls = _spy(monkeypatch, running=True)
    assert cli.c_snap(["cmk", "cmkX", "--force"]) == 0
    assert _has(calls, "py", "spec-op", "snap", "cmk", "cmkX", "--force")
    assert _has(calls, "sh", "launch", "cmkX")


def test_no_launch_skips_the_relaunch(monkeypatch):
    calls = _spy(monkeypatch, running=True)
    assert cli.c_snap(["cmk", "--no-launch"]) == 0
    assert _has(calls, "py", "spec-op", "snap", "cmk")  # flag stripped from the spec-op args
    assert not _has(calls, "py", "spec-op", "snap", "cmk", "--no-launch")
    assert not _has(calls, "sh", "launch")


def test_stopped_src_is_a_plain_refresh_no_launch(monkeypatch):
    calls = _spy(monkeypatch, running=False)
    assert cli.c_snap(["cmk"]) == 0
    assert _has(calls, "py", "spec-op", "snap", "cmk")
    assert not _has(calls, "sh", "launch")  # nothing live to land back in — maintenance refresh
