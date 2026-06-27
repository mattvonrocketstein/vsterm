"""`vsterm <spec>` bare-name shortcut -> launch (mirrors `make <name>`); unknown name still errors.

Also: spec names that collide with a subcommand are reserved (a colliding spec would be shadowed by
the command and never launch via the shortcut), so create/copy/move reject them.
"""
import os
import subprocess
import sys

from vsterm import cli

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _spec_op(*args):
    return subprocess.run(
        [sys.executable, os.path.join(ROOT, "bin", args[0])] + list(args[1:]),
        cwd=ROOT, env={**os.environ, "PYTHONPATH": ROOT}, capture_output=True, text=True,
    )


def test_bare_spec_name_dispatches_to_launch(monkeypatch):
    monkeypatch.setattr(cli, "_spec_names", lambda: ["base", "qa", "dracula"])
    seen = {}

    def fake_launch(rest):
        seen["rest"] = rest
        return 0

    monkeypatch.setattr(cli, "c_launch", fake_launch)
    assert cli.main(["dracula", "--", "--extra"]) == 0
    assert seen["rest"] == ["dracula", "--", "--extra"]  # name + extra code args forwarded


def test_unknown_non_spec_name_is_an_error(monkeypatch):
    monkeypatch.setattr(cli, "_spec_names", lambda: ["base"])
    assert cli.main(["totally-not-a-spec"]) == 2


def test_real_command_resolves_before_spec_lookup(monkeypatch):
    # `list` is a real command, so it dispatches there and never consults the spec list
    monkeypatch.setattr(cli, "_spec_names", lambda: (_ for _ in ()).throw(AssertionError("not reached")))
    monkeypatch.setattr(cli, "_py", lambda *a: 0)  # stub the build-specs shell-out `list` runs
    assert cli.main(["list"]) == 0


# --- reserved names: a spec can't be named like a subcommand/alias ----------------------

def test_reserved_names_cover_commands_and_aliases():
    r = cli.RESERVED_NAMES
    assert {"stop", "list", "edit", "launch", "snap", "version", "build", "help"} <= r  # commands
    assert {"rm", "ed", "run", "ls", "info"} <= r                                       # aliases


def test_create_rejects_a_reserved_name():
    r = _spec_op("create-spec", "stop")
    assert r.returncode != 0
    assert "reserved" in (r.stdout + r.stderr).lower()
    assert not os.path.exists(os.path.join(ROOT, "specs", "stop.json"))  # nothing was written


def test_copy_to_a_reserved_name_is_rejected():
    r = _spec_op("spec-op", "copy", "base", "edit")
    assert r.returncode != 0
    assert "reserved" in (r.stdout + r.stderr).lower()
    assert not os.path.exists(os.path.join(ROOT, "specs", "edit.json"))
