"""vsterm.doctor — health checks + the --fix flow (report-only vs applied repairs)."""
from vsterm import doctor


def test_check_specs_flags_duplicate_and_reserved_names():
    specs = [({"name": "qa"}, "a.json"), ({"name": "qa"}, "b.json"), ({"name": "stop"}, "c.json")]
    out = doctor._check_specs(specs, [])
    assert any("duplicate spec name 'qa'" in f.msg for f in out)
    assert any("shadows a vsterm command" in f.msg and "stop" in f.msg for f in out)
    assert all(f.level == doctor.ERROR for f in out if f.level != doctor.OK)


def test_check_specs_cross_root_override_is_not_an_error():
    import os
    from vsterm import paths

    # same name in different roots = personal override of a repo demo -> info, NOT a duplicate error
    user_f = os.path.join(str(paths.user_specs_dir()), "qa.json")
    specs = [({"name": "qa"}, user_f), ({"name": "qa"}, "/repo/specs/qa.json")]
    out = doctor._check_specs(specs, [])
    assert not any(f.level == doctor.ERROR for f in out)
    assert any("override a repo demo" in f.msg and "qa" in f.msg for f in out)


def test_check_specs_same_root_duplicate_is_error():
    # two files with the same name in ONE root is genuinely ambiguous -> error
    specs = [({"name": "qa"}, "/repo/specs/a.json"), ({"name": "qa"}, "/repo/specs/b.json")]
    out = doctor._check_specs(specs, [])
    assert any(f.level == doctor.ERROR and "within one root" in f.msg for f in out)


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
    monkeypatch.setattr(doctor, "collect", lambda *a, **k: [f])
    rc = doctor.main([])  # no --fix
    out = capsys.readouterr().out
    assert "fixable: do-it" in out and not ran  # shown, not run
    assert rc == 0  # a warning alone is exit 0


def test_main_applies_fix_with_flag(monkeypatch, capsys):
    ran = []
    f = doctor.Finding(doctor.WARN, "thing", fix=lambda: (ran.append(1), (True, "repaired"))[1], fix_label="x")
    monkeypatch.setattr(doctor, "collect", lambda *a, **k: [f])
    rc = doctor.main(["--fix"])
    out = capsys.readouterr().out
    assert ran and "fixed: repaired" in out and rc == 0


def test_main_errors_exit_nonzero(monkeypatch):
    monkeypatch.setattr(doctor, "collect", lambda *a, **k: [doctor.Finding(doctor.ERROR, "broken")])
    assert doctor.main([]) == 1


# --- process-leak checks -----------------------------------------------------------------
def test_check_stale_launches_splits_leaked_from_stale(monkeypatch):
    from vsterm import procs

    recs = [
        {"name": "live", "sandbox": "/sb/live"},      # main still running -> not a problem
        {"name": "leak", "sandbox": "/sb/leak"},      # main gone, procs survive -> leaked
        {"name": "stale", "sandbox": "/sb/stale"},    # main gone, nothing left -> stale record
    ]
    monkeypatch.setattr(doctor.paths, "launches_dir", lambda: type("P", (), {"is_dir": lambda self: True})())
    monkeypatch.setattr(procs, "iter_launches", lambda: recs)
    monkeypatch.setattr(doctor.paths, "_sandbox_running", lambda sb: sb == "/sb/live")
    monkeypatch.setattr(procs, "launch_has_survivors", lambda rec: rec["name"] == "leak")

    out = doctor._check_stale_launches()
    msgs = " ".join(f.msg for f in out)
    assert "leak" in msgs and "live processes" in msgs                  # leaked finding
    assert "stale" in msgs and "stale launch record" in msgs           # stale finding
    assert all(f.level == doctor.WARN and f.fix for f in out)


def test_check_stale_launches_clean(monkeypatch):
    monkeypatch.setattr(doctor.paths, "launches_dir", lambda: type("P", (), {"is_dir": lambda self: False})())
    out = doctor._check_stale_launches()
    assert len(out) == 1 and out[0].level == doctor.OK


def test_check_stale_launches_fix_reaps_and_clears(monkeypatch):
    from vsterm import procs

    recs = [{"name": "leak", "sandbox": "/sb/leak"}]
    monkeypatch.setattr(doctor.paths, "launches_dir", lambda: type("P", (), {"is_dir": lambda self: True})())
    monkeypatch.setattr(procs, "iter_launches", lambda: recs)
    monkeypatch.setattr(doctor.paths, "_sandbox_running", lambda sb: False)
    monkeypatch.setattr(procs, "launch_has_survivors", lambda rec: True)
    monkeypatch.setattr(procs, "read_launch", lambda n: {"name": n})
    reaped, cleared = [], []
    monkeypatch.setattr(procs, "reap_launch", lambda rec: reaped.append(rec["name"]))
    monkeypatch.setattr(procs, "clear_launch", lambda n: cleared.append(n))

    out = doctor._check_stale_launches()
    ok, note = out[0].fix()
    assert ok and reaped == ["leak"] and cleared == ["leak"]


def test_check_orphan_code_processes(monkeypatch):
    from vsterm import procs

    monkeypatch.setattr(doctor.paths, "sandboxes", lambda: [("qa", "/sb/qa"), ("ghost", "/sb/ghost")])
    monkeypatch.setattr(doctor.paths, "_sandbox_running", lambda p: p == "/sb/qa")  # qa live, ghost dead
    monkeypatch.setattr(procs, "code_procs_for", lambda p: [9] if p == "/sb/ghost" else [])
    out = doctor._check_orphan_code_processes()
    assert len(out) == 1 and out[0].level == doctor.WARN and "ghost" in out[0].msg and out[0].fix


def test_check_zombies_reports_only(monkeypatch):
    from vsterm import procs

    monkeypatch.setattr(procs, "zombies", lambda: [(200, 100, "python")])
    out = doctor._check_zombies()
    assert out[0].level == doctor.WARN and out[0].fix is None          # zombies are reported, not killed


def test_deep_checks_are_opt_in(monkeypatch):
    monkeypatch.setattr(doctor, "_load_specs", lambda: ([({"name": "qa"}, "qa.json")], []))
    monkeypatch.setattr(doctor, "_CHECKS", ())                          # isolate to the deep set
    seen = {"deep": 0}
    monkeypatch.setattr(doctor, "_check_orphan_code_processes",
                        lambda: seen.__setitem__("deep", seen["deep"] + 1) or [])
    monkeypatch.setattr(doctor, "_check_zombies", lambda: [])
    monkeypatch.setattr(doctor, "_DEEP_CHECKS",
                        (doctor._check_orphan_code_processes, doctor._check_zombies))
    doctor.collect(processes=False)
    assert seen["deep"] == 0                                            # off by default
    doctor.collect(processes=True)
    assert seen["deep"] == 1                                            # on with --processes
