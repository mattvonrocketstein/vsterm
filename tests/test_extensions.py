"""vsterm.extensions — manifest parsing, install/freeze command construction, legacy migration.

No network and no real `code`: subprocess is stubbed, and _migrate_legacy is neutered in the
install/freeze tests so a real in-repo extensions/ dir is never touched.
"""
from vsterm import extensions


def test_declared_parses_comments_and_blanks(monkeypatch, tmp_path):
    man = tmp_path / "extensions.txt"
    man.write_text("a.b\n  # full-line comment\n\nc.d # trailing comment\n")
    monkeypatch.setattr(extensions, "manifest_path", lambda: man)
    assert extensions.declared() == ["a.b", "c.d"]


def test_declared_missing_manifest_is_empty(monkeypatch, tmp_path):
    monkeypatch.setattr(extensions, "manifest_path", lambda: tmp_path / "nope.txt")
    assert extensions.declared() == []


def test_install_builds_forced_commands_into_extdir(monkeypatch, tmp_path):
    monkeypatch.setenv("VSTERM_HOME", str(tmp_path / "home"))
    man = tmp_path / "extensions.txt"
    man.write_text("ms-python.python\n# c\n\npublisher.ext2  # inline\n")
    monkeypatch.setattr(extensions, "manifest_path", lambda: man)
    monkeypatch.setattr(extensions, "_migrate_legacy", lambda: None)  # never touch the real repo
    monkeypatch.setattr(extensions, "_code_bin", lambda: "FAKE_CODE")
    calls = []
    monkeypatch.setattr(extensions.subprocess, "call", lambda cmd: calls.append(cmd) or 0)

    assert extensions.install() == 0
    assert [c[0] for c in calls] == ["FAKE_CODE", "FAKE_CODE"]
    extdir = str(tmp_path / "home" / "extensions")
    for cmd, ext in zip(calls, ["ms-python.python", "publisher.ext2"]):
        assert "--install-extension" in cmd and ext in cmd and "--force" in cmd
        assert cmd[cmd.index("--extensions-dir") + 1] == extdir


def test_install_empty_manifest_is_noop(monkeypatch, tmp_path):
    monkeypatch.setenv("VSTERM_HOME", str(tmp_path / "home"))
    man = tmp_path / "extensions.txt"
    man.write_text("# only comments\n")
    monkeypatch.setattr(extensions, "manifest_path", lambda: man)
    monkeypatch.setattr(extensions, "_migrate_legacy", lambda: None)
    called = []
    monkeypatch.setattr(extensions.subprocess, "call", lambda cmd: called.append(cmd) or 0)
    assert extensions.install() == 0
    assert called == []  # never invoked `code`


def test_freeze_writes_manifest_from_code_output(monkeypatch, tmp_path):
    monkeypatch.setenv("VSTERM_HOME", str(tmp_path / "home"))
    man = tmp_path / "extensions.txt"
    monkeypatch.setattr(extensions, "manifest_path", lambda: man)
    monkeypatch.setattr(extensions, "_migrate_legacy", lambda: None)
    monkeypatch.setattr(extensions, "_code_bin", lambda: "FAKE_CODE")

    class _R:
        returncode, stdout, stderr = 0, "a.b\nc.d\n", ""

    monkeypatch.setattr(extensions.subprocess, "run", lambda *a, **k: _R())
    assert extensions.freeze() == 0
    assert man.read_text() == "a.b\nc.d\n"


def test_migrate_legacy_moves_repo_dir(monkeypatch, tmp_path):
    legacy_root = tmp_path / "repo"
    (legacy_root / "extensions").mkdir(parents=True)
    (legacy_root / "extensions" / "foo").write_text("x")
    new = tmp_path / "home" / "extensions"
    monkeypatch.setattr(extensions.paths, "repo_root", lambda: legacy_root)
    monkeypatch.setattr(extensions.paths, "extensions_dir", lambda: new)

    extensions._migrate_legacy()
    assert new.is_dir() and (new / "foo").read_text() == "x"
    assert not (legacy_root / "extensions").exists()


def test_migrate_legacy_noop_when_new_populated(monkeypatch, tmp_path):
    legacy_root = tmp_path / "repo"
    (legacy_root / "extensions").mkdir(parents=True)
    (legacy_root / "extensions" / "old").write_text("x")
    new = tmp_path / "home" / "extensions"
    new.mkdir(parents=True)
    (new / "already-here").write_text("y")  # new is populated -> leave legacy alone
    monkeypatch.setattr(extensions.paths, "repo_root", lambda: legacy_root)
    monkeypatch.setattr(extensions.paths, "extensions_dir", lambda: new)

    extensions._migrate_legacy()
    assert (legacy_root / "extensions" / "old").exists()  # left in place


def test_migrate_legacy_moves_into_empty_placeholder(monkeypatch, tmp_path):
    legacy_root = tmp_path / "repo"
    (legacy_root / "extensions").mkdir(parents=True)
    (legacy_root / "extensions" / "foo").write_text("x")
    new = tmp_path / "home" / "extensions"
    new.mkdir(parents=True)  # empty placeholder (as bin/launch would create) must not block migration
    monkeypatch.setattr(extensions.paths, "repo_root", lambda: legacy_root)
    monkeypatch.setattr(extensions.paths, "extensions_dir", lambda: new)

    extensions._migrate_legacy()
    assert (new / "foo").read_text() == "x"
    assert not (legacy_root / "extensions").exists()
