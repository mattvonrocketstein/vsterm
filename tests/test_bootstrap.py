"""vsterm.bootstrap — pure platform/URL builders + step dispatch (no network, no real installs)."""
from vsterm import bootstrap


def test_plat_arch_mapping(monkeypatch):
    monkeypatch.setattr(bootstrap.platform, "system", lambda: "Linux")
    monkeypatch.setattr(bootstrap.platform, "machine", lambda: "x86_64")
    assert bootstrap._plat() == ("linux", "amd64")
    monkeypatch.setattr(bootstrap.platform, "machine", lambda: "aarch64")
    assert bootstrap._plat() == ("linux", "arm64")


def test_pc_url(monkeypatch):
    monkeypatch.setattr(bootstrap.platform, "system", lambda: "Linux")
    monkeypatch.setattr(bootstrap.platform, "machine", lambda: "x86_64")
    assert bootstrap._pc_url() == (
        "https://github.com/F1bonacc1/process-compose/releases/latest/download/"
        "process-compose_linux_amd64.tar.gz"
    )
    assert "/download/v1.0.0/" in bootstrap._pc_url("v1.0.0")


def test_nerd_url():
    assert bootstrap._nerd_url() == (
        "https://github.com/ryanoasis/nerd-fonts/releases/latest/download/JetBrainsMono.zip"
    )
    assert bootstrap._nerd_url("Hack", "v3.1.1") == (
        "https://github.com/ryanoasis/nerd-fonts/releases/download/v3.1.1/Hack.zip"
    )


def test_unknown_step_short_circuits(monkeypatch):
    # validation happens before any home dir is created or step is run
    monkeypatch.setattr(bootstrap.paths, "ensure", lambda *a: (_ for _ in ()).throw(AssertionError))
    assert bootstrap.bootstrap(["nope"]) == 2


def test_bootstrap_runs_steps_in_order(monkeypatch):
    ran = []
    monkeypatch.setattr(bootstrap.paths, "ensure", lambda *a: None)
    monkeypatch.setattr(bootstrap.paths, "mark_bootstrapped", lambda: None)  # don't touch real ~/.vsterm
    monkeypatch.setitem(bootstrap.STEP_FUNCS, "font", lambda: ran.append("font") or 0)
    monkeypatch.setitem(bootstrap.STEP_FUNCS, "extensions", lambda: ran.append("ext") or 0)
    assert bootstrap.bootstrap(["font", "extensions"]) == 0
    assert ran == ["font", "ext"]


def test_bootstrap_continues_past_a_failing_step(monkeypatch):
    ran = []
    monkeypatch.setattr(bootstrap.paths, "ensure", lambda *a: None)
    monkeypatch.setattr(bootstrap.paths, "mark_bootstrapped", lambda: None)  # don't touch real ~/.vsterm
    monkeypatch.setitem(bootstrap.STEP_FUNCS, "code", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    monkeypatch.setitem(bootstrap.STEP_FUNCS, "font", lambda: ran.append("font") or 0)
    assert bootstrap.bootstrap(["code", "font"]) == 0  # best-effort: still returns 0
    assert ran == ["font"]  # the later step ran despite the earlier crash


def test_prompt_flag_appends_step(monkeypatch):
    ran = []
    monkeypatch.setattr(bootstrap.paths, "ensure", lambda *a: None)
    monkeypatch.setattr(bootstrap.paths, "mark_bootstrapped", lambda: None)  # don't touch real ~/.vsterm
    monkeypatch.setitem(bootstrap.STEP_FUNCS, "extensions", lambda: ran.append("ext") or 0)
    monkeypatch.setitem(bootstrap.STEP_FUNCS, "prompt", lambda: ran.append("prompt") or 0)
    assert bootstrap.bootstrap(["extensions"], prompt=True) == 0
    assert ran == ["ext", "prompt"]
