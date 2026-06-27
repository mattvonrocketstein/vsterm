"""vsterm.stop — the soft/hard kill ladder + sandbox iteration. No real processes are signalled:
_pids_for and os.kill are stubbed.
"""
import signal as _signal

import pytest

from vsterm import stop


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    monkeypatch.setattr(stop.time, "sleep", lambda *_: None)


def _kill_recorder(monkeypatch):
    sent = []
    monkeypatch.setattr(stop.os, "kill", lambda pid, sig: sent.append((pid, sig)))
    return sent


def test_stop_one_false_when_nothing_running(monkeypatch):
    monkeypatch.setattr(stop.paths, "sandbox", lambda n: f"/sb/{n}")
    monkeypatch.setattr(stop, "_pids_for", lambda sb: [])
    assert stop.stop_one("qa") is False


def test_soft_signals_main_only_then_exits_clean(monkeypatch):
    monkeypatch.setattr(stop.paths, "sandbox", lambda n: "/sb/qa")
    monkeypatch.setattr(stop, "_main_pid", lambda sb: 1000)
    # alive on first scan, gone after the SIGTERM (so no SIGKILL needed)
    scans = iter([[1000, 1001, 1002], []])
    monkeypatch.setattr(stop, "_pids_for", lambda sb: next(scans))
    sent = _kill_recorder(monkeypatch)
    assert stop.stop_one("qa", "soft") is True
    assert sent == [(1000, _signal.SIGTERM)]  # MAIN only — never the renderer/helpers (would abort the flush)


def test_soft_without_lock_signals_all_pids(monkeypatch):
    monkeypatch.setattr(stop.paths, "sandbox", lambda n: "/sb/qa")
    monkeypatch.setattr(stop, "_main_pid", lambda sb: None)  # no code.lock
    scans = iter([[7, 8], []])
    monkeypatch.setattr(stop, "_pids_for", lambda sb: next(scans))
    sent = _kill_recorder(monkeypatch)
    assert stop.stop_one("qa", "soft") is True
    assert sorted(sent) == [(7, _signal.SIGTERM), (8, _signal.SIGTERM)]


def test_soft_sigkills_survivors_after_wait(monkeypatch):
    monkeypatch.setattr(stop.paths, "sandbox", lambda n: "/sb/qa")
    monkeypatch.setattr(stop, "_main_pid", lambda sb: 1000)
    # stays alive through the whole wait loop, then the final scan still shows it -> SIGKILL
    monkeypatch.setattr(stop, "_pids_for", lambda sb: [1000])
    sent = _kill_recorder(monkeypatch)
    assert stop.stop_one("qa", "soft") is True
    assert (1000, _signal.SIGTERM) in sent
    assert (1000, _signal.SIGKILL) in sent  # didn't exit in time -> force-killed


def test_hard_terms_all_then_kills(monkeypatch):
    monkeypatch.setattr(stop.paths, "sandbox", lambda n: "/sb/qa")
    scans = iter([[5, 6], [6]])  # 5 died on TERM, 6 survived -> SIGKILL
    monkeypatch.setattr(stop, "_pids_for", lambda sb: next(scans))
    sent = _kill_recorder(monkeypatch)
    assert stop.stop_one("qa", "hard") is True
    assert (5, _signal.SIGTERM) in sent and (6, _signal.SIGTERM) in sent
    assert (6, _signal.SIGKILL) in sent and (5, _signal.SIGKILL) not in sent


def test_pids_pattern_has_trailing_space(monkeypatch):
    captured = {}

    def fake_run(argv, **kw):
        captured["argv"] = argv

        class R:
            stdout = ""
        return R()

    monkeypatch.setattr(stop.subprocess, "run", fake_run)
    stop._pids_for("/sb/qa")
    assert captured["argv"] == ["pgrep", "-f", "--", "--user-data-dir=/sb/qa "]  # trailing space


def test_main_all_iterates_sandboxes(monkeypatch, capsys):
    monkeypatch.setattr(stop.paths, "sandboxes", lambda: [("a", "/sb/a"), ("b", "/sb/b")])
    stopped = []
    monkeypatch.setattr(stop, "stop_one", lambda n, mode="soft": stopped.append((n, mode)) or True)
    assert stop.main([]) == 0
    assert stopped == [("a", "soft"), ("b", "soft")]
    assert "stop: done" in capsys.readouterr().out


def test_main_parses_hard_flag(monkeypatch):
    seen = {}
    monkeypatch.setattr(stop, "stop_one", lambda n, mode="soft": seen.update(name=n, mode=mode) or True)
    stop.main(["--hard", "qa"])
    assert seen == {"name": "qa", "mode": "hard"}
