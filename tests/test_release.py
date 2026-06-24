"""vsterm.release — version bump that rewrites the single source of truth (vsterm/__init__.py)."""
import pytest

from vsterm import release


def _fake_init(tmp_path, version="0.1.0"):
    p = tmp_path / "vsterm" / "__init__.py"
    p.parent.mkdir(parents=True)
    p.write_text(f'"""vsterm — doc."""\n__version__ = "{version}"\n')
    return p


def test_set_version_rewrites_init(monkeypatch, tmp_path):
    init = _fake_init(tmp_path)
    monkeypatch.setattr(release, "init_path", lambda: init)
    assert release.set_version("1.2.3") == "1.2.3"
    assert '__version__ = "1.2.3"' in init.read_text()


def test_set_version_accepts_prerelease(monkeypatch, tmp_path):
    init = _fake_init(tmp_path)
    monkeypatch.setattr(release, "init_path", lambda: init)
    assert release.set_version("0.2.0rc1") == "0.2.0rc1"
    assert '__version__ = "0.2.0rc1"' in init.read_text()


@pytest.mark.parametrize("bad", ["", "nope", "1.2", "v1.2.3", "1.2.3 "])
def test_set_version_rejects_bad(monkeypatch, tmp_path, bad):
    init = _fake_init(tmp_path)
    monkeypatch.setattr(release, "init_path", lambda: init)
    with pytest.raises((ValueError, RuntimeError)):
        release.set_version(bad)
    assert '__version__ = "0.1.0"' in init.read_text()  # unchanged on rejection


def test_main_prints_current(monkeypatch, capsys):
    monkeypatch.setattr(release, "current", lambda: "9.9.9")
    assert release.main([]) == 0
    assert "9.9.9" in capsys.readouterr().out


def test_init_path_points_at_the_package():
    p = release.init_path()
    assert p.name == "__init__.py" and p.parent.name == "vsterm" and p.is_file()
