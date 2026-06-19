"""Smoke-test the shared rich console / colored logging helpers."""
import logging
import os
import subprocess
import sys

from codeman.console import console, get_logger

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_console_print_runs():
    console.print("[good]ok[/]")  # must not raise (rich or fallback)


def test_get_logger_is_idempotent():
    a = get_logger("codeman.test")
    b = get_logger("codeman.test")
    assert a is b
    assert isinstance(a, logging.Logger)
    assert a.handlers  # exactly one handler set up, reused on re-call
    assert len(a.handlers) == 1


def test_cli_prints_styled_line():
    # the `python -m codeman.console <style> <msg>` shim used by bin/launch for colored output
    r = subprocess.run(
        [sys.executable, "-m", "codeman.console", "good", "launch: starting 'cmk' [spiral(5)]"],
        cwd=ROOT, capture_output=True, text=True, check=True,
    )
    # message printed verbatim (brackets not parsed as markup); piped => no ANSI
    assert "launch: starting 'cmk' [spiral(5)]" in r.stdout
