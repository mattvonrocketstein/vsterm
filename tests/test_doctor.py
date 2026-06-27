"""vsterm.doctor — health checks + the --fix flow (report-only vs applied repairs)."""
from vsterm import doctor


def test_check_specs_flags_duplicate_and_reserved_names():
    specs = [({"name": "qa"}, "a.json"), ({"name": "qa"}, "b.json"), ({"name": "stop"}, "c.json")]
    out = doctor._check_specs(specs, [])
    assert any("duplicate spec name 'qa'" in f.msg for f in out)
    assert any("shadows a vsterm command" in f.msg and "stop" in f.msg for f in out)
    assert all(f.level == doctor.ERROR for f in out if f.level != doctor.OK)


def test_check_specs_reports_parse_failures():
    out = doctor._check_specs([], [("bad.json", "boom")])
    assert any(f.level == doctor.ERROR and "won't parse" in f.msg for f in out)


def test_check_specs_clean():
    out = doctor._check_specs([({"name": "ok"}, "ok.json")], [])
    assert len(out) == 1 and out[0].level == doctor.OK


def test_check_orphan_sandboxes(monkeypatch):
    monkeypatch.setattr(doctor.paths, "sandboxes", lambda: [("qa", "/p/qa"), ("ghost", "/p/ghost")])
    out = doctor._check_orphan_sandboxes({"qa"})
    assert len(out) == 1 and out[0].level == doctor.WARN and "ghost" in out[0].msg
    assert out[0].fix is None  # orphans are reported, NOT auto-deleted


def test_check_workspaces_missing_is_fixable(monkeypatch, tmp_path):
    monkeypatch.setattr(doctor.paths, "repo_root", lambda: tmp_path)
    specs = [({"name": "x", "out": "workspaces/x.code-workspace"}, "x.json")]
    out = doctor._check_workspaces(specs)
    assert out[0].level == doctor.WARN and out[0].fix is not None and out[0].fix_label


def test_main_reports_fixable_without_applying(monkeypatch, capsys):
    ran = []
    f = doctor.Finding(doctor.WARN, "thing broken", fix=lambda: (ran.append(1), (True, "done"))[1],
                       fix_label="do-it")
    monkeypatch.setattr(doctor, "collect", lambda: [f])
    rc = doctor.main([])  # no --fix
    out = capsys.readouterr().out
    assert "fixable: do-it" in out and not ran  # shown, not run
    assert rc == 0  # a warning alone is exit 0


def test_main_applies_fix_with_flag(monkeypatch, capsys):
    ran = []
    f = doctor.Finding(doctor.WARN, "thing", fix=lambda: (ran.append(1), (True, "repaired"))[1], fix_label="x")
    monkeypatch.setattr(doctor, "collect", lambda: [f])
    rc = doctor.main(["--fix"])
    out = capsys.readouterr().out
    assert ran and "fixed: repaired" in out and rc == 0


def test_main_errors_exit_nonzero(monkeypatch):
    monkeypatch.setattr(doctor, "collect", lambda: [doctor.Finding(doctor.ERROR, "broken")])
    assert doctor.main([]) == 1
