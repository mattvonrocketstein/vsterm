"""vsterm.procs — the cgroup-scope anchor + fallback reaper + launch sidecars.

Nothing real is signalled or spawned: subprocess (pgrep/ps/systemctl), os.kill, and time.sleep are
stubbed. The home dir is isolated so sidecar I/O lands under a throwaway $VSTERM_HOME.
"""
import json
import signal as _signal

import pytest

from vsterm import procs


@pytest.fixture(autouse=True)
def _isolated_home(tmp_path, monkeypatch):
    monkeypatch.setenv("VSTERM_HOME", str(tmp_path / "vsterm-home"))
    monkeypatch.setattr(procs.time, "sleep", lambda *_: None)
    return tmp_path


# --- scope naming + capability detection -------------------------------------------------
def test_scope_unit_is_per_spec():
    assert procs.scope_unit("qa") == "vsterm-qa.scope"
    assert procs.scope_unit("qa") != procs.scope_unit("qa2")


def test_can_scope_requires_systemd_run_cgv2_and_user_manager(monkeypatch):
    monkeypatch.setattr(procs.shutil, "which", lambda x: None)
    assert procs.can_scope() is False                                   # no systemd-run

    monkeypatch.setattr(procs.shutil, "which", lambda x: "/usr/bin/systemd-run")
    monkeypatch.setattr(procs.os.path, "exists", lambda p: False)
    assert procs.can_scope() is False                                   # no cgroup-v2

    monkeypatch.setattr(procs.os.path, "exists", lambda p: True)
    monkeypatch.setattr(procs, "_systemctl", lambda *a, **k: type("R", (), {"returncode": 0})())
    assert procs.can_scope() is True                                    # all three present


# --- fallback detectors ------------------------------------------------------------------
def test_code_procs_for_uses_trailing_space_pattern(monkeypatch):
    captured = {}

    def fake_run(argv, **kw):
        captured["argv"] = argv
        return type("R", (), {"stdout": "10\n11\n"})()

    monkeypatch.setattr(procs.subprocess, "run", fake_run)
    assert procs.code_procs_for("/sb/qa") == [10, 11]
    assert captured["argv"] == ["pgrep", "-f", "--", "--user-data-dir=/sb/qa "]  # trailing space


def test_zombies_parses_state_z_only(monkeypatch):
    out = "100 1 Ss bash\n200 100 Z+ python\n300 1 Zl node\n400 1 R top\n"
    monkeypatch.setattr(procs.subprocess, "run",
                        lambda *a, **k: type("R", (), {"stdout": out})())
    z = procs.zombies()
    assert z == [(200, 100, "python"), (300, 1, "node")]                # only the Z states


def test_reap_code_procs_terms_then_kills(monkeypatch):
    monkeypatch.setattr(procs, "code_procs_for", lambda sb: [42])
    monkeypatch.setattr(procs, "descendants", lambda pid: [])
    sent = []
    monkeypatch.setattr(procs.os, "kill", lambda pid, sig: sent.append((pid, sig)))
    monkeypatch.setattr(procs.os, "killpg", lambda pid, sig: None)
    n = procs.reap_code_procs("/sb/qa")
    assert n == 1
    assert (42, _signal.SIGTERM) in sent and (42, _signal.SIGKILL) in sent  # graceful then forceful


def test_reap_code_procs_noop_when_empty(monkeypatch):
    monkeypatch.setattr(procs, "code_procs_for", lambda sb: [])
    monkeypatch.setattr(procs.os, "kill", lambda *a: pytest.fail("nothing to signal"))
    assert procs.reap_code_procs("/sb/qa") == 0


# --- launch sidecars ---------------------------------------------------------------------
def test_record_and_read_launch_roundtrip_scope():
    rec = procs.record_launch("qa", "/sb/qa", "/ws/qa.code-workspace", anchor="scope", focus_pid=77)
    assert rec["anchor"] == "scope" and rec["scope_unit"] == "vsterm-qa.scope" and rec["focus_pid"] == 77
    on_disk = json.loads(procs.paths.launch_sidecar("qa").read_text())
    assert on_disk == rec
    assert procs.read_launch("qa") == rec
    assert [r["name"] for r in procs.iter_launches()] == ["qa"]


def test_record_launch_pgroup_has_no_scope_unit():
    rec = procs.record_launch("work", "/sb/work", anchor="pgroup")
    assert "scope_unit" not in rec and "focus_pid" not in rec


def test_clear_launch_removes_the_record():
    procs.record_launch("qa", "/sb/qa", anchor="pgroup")
    procs.clear_launch("qa")
    assert procs.read_launch("qa") is None
    assert procs.iter_launches() == []


# --- survivors + reap dispatch (scope vs fallback) ---------------------------------------
def test_launch_has_survivors_scope_uses_scope_active(monkeypatch):
    monkeypatch.setattr(procs, "scope_active", lambda n: True)
    assert procs.launch_has_survivors({"name": "qa", "anchor": "scope", "sandbox": "/sb/qa"}) is True
    monkeypatch.setattr(procs, "scope_active", lambda n: False)
    monkeypatch.setattr(procs, "code_procs_for", lambda sb: [])
    assert procs.launch_has_survivors({"name": "qa", "anchor": "scope", "sandbox": "/sb/qa"}) is False


def test_launch_has_survivors_fallback_uses_tagged_code_and_focus(monkeypatch):
    monkeypatch.setattr(procs, "code_procs_for", lambda sb: [5])
    assert procs.launch_has_survivors({"anchor": "pgroup", "sandbox": "/sb/qa"}) is True
    monkeypatch.setattr(procs, "code_procs_for", lambda sb: [])
    monkeypatch.setattr(procs, "_alive", lambda pid: True)
    assert procs.launch_has_survivors({"anchor": "pgroup", "sandbox": "/sb/qa", "focus_pid": 9}) is True


def test_reap_launch_scope_kills_scope(monkeypatch):
    monkeypatch.setattr(procs, "scope_active", lambda n: True)
    killed = []
    monkeypatch.setattr(procs, "kill_scope", lambda n: killed.append(n))
    monkeypatch.setattr(procs, "reap_code_procs", lambda sb, **k: 0)
    n = procs.reap_launch({"name": "qa", "anchor": "scope", "sandbox": "/sb/qa"})
    assert killed == ["qa"] and n == 1


def test_reap_launch_fallback_reaps_tagged_code_and_focus(monkeypatch):
    monkeypatch.setattr(procs, "reap_code_procs", lambda sb, **k: 3)
    monkeypatch.setattr(procs, "_alive", lambda pid: True)
    sent = []
    monkeypatch.setattr(procs.os, "kill", lambda pid, sig: sent.append((pid, sig)))
    n = procs.reap_launch({"anchor": "pgroup", "sandbox": "/sb/qa", "focus_pid": 9})
    assert (9, _signal.SIGTERM) in sent and n == 4                      # 3 code procs + the focus helper


# --- the record-launch CLI bin/launch calls ----------------------------------------------
def test_cli_record_launch_writes_sidecar():
    rc = procs.main(["record-launch", "qa", "--sandbox", "/sb/qa", "--anchor", "scope", "--focus-pid", "5"])
    assert rc == 0
    rec = procs.read_launch("qa")
    assert rec["sandbox"] == "/sb/qa" and rec["anchor"] == "scope" and rec["focus_pid"] == 5


def test_cli_can_scope_exit_code(monkeypatch):
    monkeypatch.setattr(procs, "can_scope", lambda: True)
    assert procs.main(["can-scope"]) == 0
    monkeypatch.setattr(procs, "can_scope", lambda: False)
    assert procs.main(["can-scope"]) == 1
