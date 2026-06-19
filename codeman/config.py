"""Load codeman's config as non-strict JSON (JSON5): comments + trailing commas OK.

Uses the `json5` library when importable (full JSON5). Otherwise falls back to a small,
string-aware normalizer (strip `//` and `/* */` comments + trailing commas) + stdlib json,
so config still loads on a bare system `python3` (which `make`/`bin/launch` use). The
fallback covers comments and trailing commas — the common non-strict needs; richer JSON5
(single-quoted strings, unquoted keys) requires the `json5` lib (installed via `make init`).
"""
import json
import re

_TRAILING_COMMA = re.compile(r",(\s*[}\]])")


def _strip_comments(text):
    """Remove // line and /* */ block comments, ignoring anything inside strings."""
    out = []
    i, n = 0, len(text)
    in_str = False
    quote = ""
    while i < n:
        c = text[i]
        if in_str:
            out.append(c)
            if c == "\\" and i + 1 < n:  # keep escaped char verbatim
                out.append(text[i + 1])
                i += 2
                continue
            if c == quote:
                in_str = False
            i += 1
            continue
        if c in ('"', "'"):
            in_str = True
            quote = c
            out.append(c)
            i += 1
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "/":  # line comment
            i += 2
            while i < n and text[i] not in "\r\n":
                i += 1
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "*":  # block comment
            i += 2
            while i < n and not (text[i] == "*" and i + 1 < n and text[i + 1] == "/"):
                i += 1
            i += 2
            continue
        out.append(c)
        i += 1
    return "".join(out)


def loads(text):
    try:
        import json5
    except Exception:
        json5 = None
    if json5 is not None:
        return json5.loads(text)
    return json.loads(_TRAILING_COMMA.sub(r"\1", _strip_comments(text)))


def load(path):
    with open(path) as f:
        return loads(f.read())
