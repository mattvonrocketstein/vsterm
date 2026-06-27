"""`vsterm pc` — the vsterm-managed process-compose service.

Covers the pure path/derivation logic and the command builders (up/down) with the actual exec/
spawn boundary stubbed, so nothing real launches. Also pins the hybrid down-on-stop guard.
"""
import json
import os

import pytest

from vsterm import pc


@pytest.fixture(autouse=True)
def _isolated_home(tmp_path, monkeypatch):
    # every pc_dir()/home() lookup lands under a throwaway root
    monkeypatch.setenv("VSTERM_HOME", str(tmp_path / "vsterm-home"))
    return tmp_path


def _project(tmp_path, name="proj", yaml="process-compose.yaml"):
    d = tmp_path / name
    d.mkdir()
    (d / yaml).write_text("processes:\n  x:\n    command: sleep 1\n")
    return d


# --- derivation: keys + sockets are stable and per-project --------------------------------
def test_key_and_socket_are_stable_per_project(tmp_path):
    p = _project(tmp_path)
    assert pc._key(str(p)) == pc._key(str(p))                       # deterministic
    assert pc.socket_path(str(p)) == pc.socket_path(str(p))
    assert pc.socket_path(str(p)).endswith(".sock")
    assert pc.socket_path(str(p)) != pc.socket_path(str(_project(tmp_path, "other")))


def test_key_follows_realpath_not_spelling(tmp_path):
    p = _project(tmp_path)
    via_dotdot = str(p / "sub" / "..")
    (p / "sub").mkdir()
    assert pc._key(via_dotdot) == pc._key(str(p))                   # realpath-normalized


# --- project_dir: walks UP from cwd to the nearest yaml -----------------------------------
def test_project_dir_walks_up_to_nearest_yaml(tmp_path):
    p = _project(tmp_path)
    deep = p / "a" / "b"
    deep.mkdir(parents=True)
    assert pc.project_dir(str(deep)) == os.path.realpath(str(p))


def test_project_dir_finds_yml_variant(tmp_path):
    p = _project(tmp_path, "ymlproj", yaml="process-compose.yml")
    assert pc.project_dir(str(p)) == os.path.realpath(str(p))


def test_project_dir_none_when_no_yaml(tmp_path):
    bare = tmp_path / "bare"
    bare.mkdir()
    assert pc.project_dir(str(bare)) is None


# --- running(): a missing socket file is not-running --------------------------------------
def test_running_false_when_socket_absent(tmp_path):
    p = _project(tmp_path)
    assert pc.running(str(p)) is False


# --- up(): builds the detached UDS server command, idempotent on a live server ------------
def test_up_spawns_detached_uds_server_then_attaches(tmp_path, monkeypatch):
    p = _project(tmp_path)
    monkeypatch.setattr(pc, "pc_bin", lambda: "process-compose")
    monkeypatch.setattr(pc, "running", lambda project: False)       # not up yet
    spawned = {}

    def fake_popen(argv, **kw):
        spawned["argv"] = argv
        spawned["cwd"] = kw.get("cwd")
        spawned["new_session"] = kw.get("start_new_session")
        return object()

    execd = {}
    monkeypatch.setattr(pc.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(pc.time, "sleep", lambda *_: None)          # don't wait for the socket
    monkeypatch.setattr(pc.os, "execvp", lambda f, a: execd.setdefault("argv", a))

    pc.up(str(p))

    sock = pc.socket_path(str(p))
    assert spawned["argv"] == ["process-compose", "up", "-D", "-U", "-u", sock]
    assert spawned["cwd"] == str(p)
    assert spawned["new_session"] is True                          # decoupled from this terminal
    assert execd["argv"] == ["process-compose", "attach", "-U", "-u", sock]
    assert json.loads(pc._sidecar(str(p)).read_text())["dir"] == str(p)  # sidecar recorded


def test_up_is_noop_spawn_when_already_running(tmp_path, monkeypatch):
    p = _project(tmp_path)
    monkeypatch.setattr(pc, "pc_bin", lambda: "process-compose")
    monkeypatch.setattr(pc, "running", lambda project: True)        # already up
    monkeypatch.setattr(pc.subprocess, "Popen",
                        lambda *a, **k: pytest.fail("must not respawn a live server"))
    execd = {}
    monkeypatch.setattr(pc.os, "execvp", lambda f, a: execd.setdefault("argv", a))

    pc.up(str(p))
    assert execd["argv"][:2] == ["process-compose", "attach"]      # just re-attaches


def test_up_no_project_is_quiet_noop(tmp_path, monkeypatch):
    monkeypatch.setattr(pc.subprocess, "Popen",
                        lambda *a, **k: pytest.fail("nothing to start"))
    monkeypatch.setattr(pc.os, "execvp", lambda f, a: pytest.fail("nothing to attach"))
    assert pc.up(str(tmp_path / "bare-dir-no-yaml")) == 0


# --- down(): graceful teardown command + sidecar/socket cleanup ---------------------------
def test_down_builds_down_command_and_cleans_up(tmp_path, monkeypatch):
    p = _project(tmp_path)
    monkeypatch.setattr(pc, "pc_bin", lambda: "process-compose")
    monkeypatch.setattr(pc, "running", lambda project: True)
    pc.paths.ensure(pc.paths.pc_dir())
    sock = pc.socket_path(str(p))
    open(sock, "w").close()                                         # pretend a socket exists
    pc._sidecar(str(p)).write_text(json.dumps({"dir": str(p), "socket": sock}))
    ran = {}
    monkeypatch.setattr(pc.subprocess, "run",
                        lambda argv, **k: ran.setdefault("argv", argv))

    pc.down(str(p))

    assert ran["argv"] == ["process-compose", "down", "-U", "-u", sock]
    assert not os.path.exists(sock)                                # socket removed
    assert not pc._sidecar(str(p)).exists()                        # sidecar removed


# --- the hybrid down-on-stop guard in cli._pc_down_after_stop -----------------------------
def test_stop_does_not_down_project_shared_by_another_running_spec(tmp_path, monkeypatch):
    """Two specs share one project dir. Stopping one must NOT down the server while the other runs."""
    from vsterm import cli

    proj = _project(tmp_path)
    specs = {
        "a": {"name": "a", "cwd": str(proj)},
        "b": {"name": "b", "cwd": str(proj)},
    }
    monkeypatch.setattr(cli, "ROOT", str(tmp_path))
    monkeypatch.setattr("vsterm.config.load_specs", lambda here: {"specs": list(specs.values())})
    monkeypatch.setattr("vsterm.config.expand_cwd", lambda raw: raw)
    # both sandboxes exist; spec "b" is still running
    monkeypatch.setattr(cli.paths, "sandboxes", lambda: [("a", "/x/a"), ("b", "/x/b")])
    monkeypatch.setattr(cli, "_running", lambda n: n == "b")
    monkeypatch.setattr("vsterm.pc.running", lambda project: True)
    downed = []
    monkeypatch.setattr("vsterm.pc.down", lambda project: downed.append(project))

    cli._pc_down_after_stop(["a"])                                 # stop only "a"
    assert downed == []                                            # "b" still uses the project


def test_stop_downs_project_when_no_other_running_spec_uses_it(tmp_path, monkeypatch):
    from vsterm import cli

    proj = _project(tmp_path)
    specs = {"a": {"name": "a", "cwd": str(proj)}}
    monkeypatch.setattr(cli, "ROOT", str(tmp_path))
    monkeypatch.setattr("vsterm.config.load_specs", lambda here: {"specs": list(specs.values())})
    monkeypatch.setattr("vsterm.config.expand_cwd", lambda raw: raw)
    monkeypatch.setattr(cli.paths, "sandboxes", lambda: [("a", "/x/a")])
    monkeypatch.setattr(cli, "_running", lambda n: False)
    monkeypatch.setattr("vsterm.pc.running", lambda project: True)
    downed = []
    monkeypatch.setattr("vsterm.pc.down", lambda project: downed.append(project))

    cli._pc_down_after_stop(["a"])
    assert downed == [os.path.realpath(str(proj))]                 # the unshared project is torn down
