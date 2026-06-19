"""Shared Rich console + colored logging for codeman's CLI tools.

`rich` is a runtime dependency (see pyproject), but `make` invokes some scripts with the
bare system `python3` (e.g. the parse-time `build-variants --names`), so importing this
module must never hard-fail: if rich is missing we degrade to plain stdout / stdlib logging.

Usage:
    from codeman.console import console, get_logger
    console.print("[bold cyan]hi[/]")
    log = get_logger()
    log.info("did a thing")
"""
import logging
import re

try:
    from rich.console import Console
    from rich.logging import RichHandler
    from rich.theme import Theme

    _RICH = True
except Exception:  # pragma: no cover - rich is a declared dep; this is the bare-python path
    _RICH = False

# codeman's palette — reused by tables, log levels, and ad-hoc markup.
THEME = {
    "info": "cyan",
    "good": "green",
    "warn": "yellow",
    "bad": "bold red",
    "muted": "dim",
    "name": "bold cyan",
    "path": "yellow",
}

_MARKUP = re.compile(r"\[/?[a-zA-Z0-9 #._-]*\]")


class _PlainConsole:
    """Fallback console: strips rich markup and prints plainly."""

    def print(self, *objs, **_):
        text = " ".join(_MARKUP.sub("", str(o)) for o in objs)
        print(text)


if _RICH:
    console = Console(theme=Theme(THEME))
else:  # pragma: no cover - bare-python fallback
    console = _PlainConsole()


def get_logger(name="codeman", level=logging.INFO):
    """A colored, idempotent logger (RichHandler when available, else stdlib)."""
    logger = logging.getLogger(name)
    if logger.handlers:  # configured already — don't double-add handlers
        return logger
    logger.setLevel(level)
    logger.propagate = False
    if _RICH:
        handler = RichHandler(
            console=console, show_time=False, show_path=False, markup=True, rich_tracebacks=True
        )
        handler.setFormatter(logging.Formatter("%(message)s"))
    else:  # pragma: no cover - bare-python fallback
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    logger.addHandler(handler)
    return logger


def _cli(argv):
    """`python -m codeman.console <style> <message…>` — print one styled line.

    <style> is a theme key (info/good/warn/bad/muted/name/path) or any rich style. Lets
    bin/* shell scripts emit colored status lines; color auto-disables when piped/non-tty.
    The message is NOT parsed as markup, so brackets in it (e.g. "[spiral(5)]") are safe.
    """
    style = argv[0] if argv else "info"
    msg = " ".join(argv[1:])
    try:
        console.print(msg, style=style, markup=False, highlight=False)
    except TypeError:  # pragma: no cover - plain fallback console ignores kwargs
        console.print(msg)


if __name__ == "__main__":
    import sys

    _cli(sys.argv[1:])
