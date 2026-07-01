"""Shared Rich console + colored logging for vsterm's CLI tools.

`rich` is a runtime dependency (see pyproject), but `make` invokes some scripts with the
bare system `python3` (e.g. the parse-time `build-specs --names`), so importing this
module must never hard-fail: if rich is missing we degrade to plain stdout / stdlib logging.

Rich is imported LAZILY — not at module load, but on the first `console.print(...)` or the
first log record actually emitted. Importing rich (`rich.console`) costs ~60ms; the CLI
hot paths (`vsterm place`/`organize` under a UI click) that don't print stay cheap. See the
`_LazyConsole` / `_LazyLogHandler` proxies below.

Usage:
    from vsterm.console import console, get_logger
    console.print("[bold cyan]hi[/]")
    log = get_logger()
    log.info("did a thing")
"""
import logging
import re

# vsterm's palette — reused by tables, log levels, and ad-hoc markup.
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
    """Fallback console: strips rich markup and prints plainly (used when rich is absent)."""

    def print(self, *objs, **_):
        text = " ".join(_MARKUP.sub("", str(o)) for o in objs)
        print(text)


def _make_console():
    """Build the real console on FIRST use — this is where `rich` actually gets imported."""
    try:
        from rich.console import Console
        from rich.theme import Theme

        return Console(theme=Theme(THEME))
    except Exception:  # pragma: no cover - bare-python fallback
        return _PlainConsole()


class _LazyConsole:
    """Proxy that imports rich + constructs the Console only when something is first printed."""

    _real = None

    def _resolve(self):
        if _LazyConsole._real is None:
            _LazyConsole._real = _make_console()
        return _LazyConsole._real

    def print(self, *objs, **kw):
        return self._resolve().print(*objs, **kw)


# module-level singleton — importing this module does NOT import rich (that's deferred to _resolve).
console = _LazyConsole()


def _make_log_handler():
    """Build the real logging handler on FIRST emit — imports rich here, not at logger setup."""
    try:
        from rich.logging import RichHandler

        handler = RichHandler(
            console=console._resolve(), show_time=False, show_path=False, markup=True, rich_tracebacks=True
        )
        handler.setFormatter(logging.Formatter("%(message)s"))
        return handler
    except Exception:  # pragma: no cover - bare-python fallback
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
        return handler


class _LazyLogHandler(logging.Handler):
    """Defers building the RichHandler (and thus importing rich) until the first record is actually
    emitted — so a module-scope `log = get_logger(...)` stays cheap when nothing is logged."""

    _delegate = None

    def emit(self, record):
        if self._delegate is None:
            self._delegate = _make_log_handler()
        self._delegate.emit(record)


def get_logger(name="vsterm", level=logging.INFO):
    """A colored, idempotent logger. The rich handler is installed lazily (see _LazyLogHandler),
    so calling this at import time costs nothing until a record is emitted."""
    logger = logging.getLogger(name)
    if logger.handlers:  # configured already — don't double-add handlers
        return logger
    logger.setLevel(level)
    logger.propagate = False
    logger.addHandler(_LazyLogHandler())
    return logger


def _cli(argv):
    """`python -m vsterm.console <style> <message…>` — print one styled line.

    <style> is a theme key (info/good/warn/bad/muted/name/path) or any rich style. Lets
    bin/* shell scripts emit colored status lines; color auto-disables when piped/non-tty.
    The message is NOT parsed as markup, so brackets in it (e.g. "[captured(4)]") are safe.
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
