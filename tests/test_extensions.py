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


def _fake_list(monkeypatch, stdout):
    monkeypatch.setattr(extensions, "_migrate_legacy", lambda: None)
    monkeypatch.setattr(extensions, "_code_bin", lambda: "FAKE_CODE")

    class _R:
        returncode, stderr = 0, ""

    _R.stdout = stdout
    monkeypatch.setattr(extensions.subprocess, "run", lambda *a, **k: _R())


def test_freeze_writes_user_manifest_by_default(monkeypatch, tmp_path):
    # an installed user's freeze must land OUT of the repo (~/.vsterm/extensions.txt), so an upgrade
    # (which re-overlays the shipped manifest) can't clobber it.
    monkeypatch.setenv("VSTERM_HOME", str(tmp_path / "home"))
    _fake_list(monkeypatch, "a.b\nc.d\n")
    assert extensions.freeze() == 0
    assert extensions.user_manifest().read_text() == "a.b\nc.d\n"
    assert extensions.declared() == ["a.b", "c.d"]   # read back via the effective (user) manifest


def test_freeze_repo_writes_shipped_manifest(monkeypatch, tmp_path):
    monkeypatch.setenv("VSTERM_HOME", str(tmp_path / "home"))
    (tmp_path / "repo").mkdir()
    monkeypatch.setattr(extensions.paths, "repo_root", lambda: tmp_path / "repo")
    _fake_list(monkeypatch, "x.y\n")
    assert extensions.freeze(repo=True) == 0
    assert extensions.shipped_manifest().read_text() == "x.y\n"
    assert not extensions.user_manifest().exists()   # --repo targets the shipped manifest, not the user one


def test_freeze_repo_via_cli_flag(monkeypatch, tmp_path):
    monkeypatch.setenv("VSTERM_HOME", str(tmp_path / "home"))
    (tmp_path / "repo").mkdir()
    monkeypatch.setattr(extensions.paths, "repo_root", lambda: tmp_path / "repo")
    _fake_list(monkeypatch, "z.z\n")
    assert extensions.main(["freeze", "--repo"]) == 0
    assert extensions.shipped_manifest().read_text() == "z.z\n"


def test_manifest_read_prefers_user_over_shipped(monkeypatch, tmp_path):
    monkeypatch.setenv("VSTERM_HOME", str(tmp_path / "home"))
    (tmp_path / "repo").mkdir()
    monkeypatch.setattr(extensions.paths, "repo_root", lambda: tmp_path / "repo")
    extensions.shipped_manifest().write_text("shipped.ext\n")
    assert extensions.declared() == ["shipped.ext"]        # no user file -> shipped defaults
    extensions.user_manifest().parent.mkdir(parents=True, exist_ok=True)
    extensions.user_manifest().write_text("mine.ext\n")
    assert extensions.declared() == ["mine.ext"]           # user override wins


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
