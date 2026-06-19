"""Append a new variant to variants/variants.json, preserving JSON5 comments/formatting.

We edit the file TEXTUALLY (locate the `variants` array and insert before its closing `]`)
instead of parse->dump, so the doc comments, trailing commas, and hand layout survive.
"""
import json

from codeman.config import loads as _loads_jsonc


def _variants_close_index(text):
    """Index of the `]` that closes the top-level `variants` array (string/comment-aware)."""
    key = text.find('"variants"')
    if key < 0:
        raise ValueError('no "variants" key in config')
    j = text.find("[", key)
    if j < 0:
        raise ValueError('malformed "variants" array (no opening [)')
    depth = 0
    in_str = False
    quote = ""
    k, n = j, len(text)
    while k < n:
        c = text[k]
        if in_str:
            if c == "\\":
                k += 2
                continue
            if c == quote:
                in_str = False
            k += 1
            continue
        if c in ('"', "'"):
            in_str, quote = True, c
            k += 1
            continue
        if c == "/" and k + 1 < n and text[k + 1] == "/":
            k += 2
            while k < n and text[k] not in "\r\n":
                k += 1
            continue
        if c == "/" and k + 1 < n and text[k + 1] == "*":
            k += 2
            while k < n and not (text[k] == "*" and k + 1 < n and text[k + 1] == "/"):
                k += 1
            k += 2
            continue
        if c == "[":
            depth += 1
        elif c == "]":
            depth -= 1
            if depth == 0:
                return k
        k += 1
    raise ValueError('unterminated "variants" array')


def add_variant(text, variant, indent="        "):
    """Return `text` with `variant` (a dict) appended to the `variants` array."""
    close = _variants_close_index(text)
    head, tail = text[:close], text[close:]  # tail starts with the closing ']'
    stripped = head.rstrip()
    entry = json.dumps(variant)
    if stripped.endswith("["):  # empty array
        new_head = stripped + "\n" + indent + entry + ",\n    "
    else:  # normalize any existing trailing comma, then append one entry
        if stripped.endswith(","):
            stripped = stripped[:-1].rstrip()
        new_head = stripped + ",\n" + indent + entry + ",\n    "
    return new_head + tail


def _entry_spans(text):
    """(start, end) index spans of each top-level `{...}` object in the variants array."""
    open_idx = text.find("[", text.find('"variants"'))
    close_idx = _variants_close_index(text)
    spans = []
    k, n = open_idx + 1, close_idx
    in_str, quote = False, ""
    while k < n:
        c = text[k]
        if in_str:
            if c == "\\":
                k += 2
                continue
            if c == quote:
                in_str = False
            k += 1
            continue
        if c in ('"', "'"):
            in_str, quote = True, c
            k += 1
            continue
        if c == "/" and k + 1 < n and text[k + 1] == "/":
            k += 2
            while k < n and text[k] not in "\r\n":
                k += 1
            continue
        if c == "/" and k + 1 < n and text[k + 1] == "*":
            k += 2
            while k < n and not (text[k] == "*" and k + 1 < n and text[k + 1] == "/"):
                k += 1
            k += 2
            continue
        if c == "{":  # entry object — scan to its matching brace
            start, depth = k, 0
            while k < n:
                cc = text[k]
                if in_str:
                    if cc == "\\":
                        k += 2
                        continue
                    if cc == quote:
                        in_str = False
                    k += 1
                    continue
                if cc in ('"', "'"):
                    in_str, quote = True, cc
                    k += 1
                    continue
                if cc == "/" and k + 1 < n and text[k + 1] == "/":
                    k += 2
                    while k < n and text[k] not in "\r\n":
                        k += 1
                    continue
                if cc == "/" and k + 1 < n and text[k + 1] == "*":
                    k += 2
                    while k < n and not (text[k] == "*" and k + 1 < n and text[k + 1] == "/"):
                        k += 1
                    k += 2
                    continue
                if cc == "{":
                    depth += 1
                elif cc == "}":
                    depth -= 1
                    if depth == 0:
                        spans.append((start, k + 1))
                        k += 1
                        break
                k += 1
            continue
        k += 1
    return spans


def find_variant_span(text, name):
    """(start, end) of the variant object whose name == `name`, or None."""
    for s, e in _entry_spans(text):
        try:
            obj = _loads_jsonc(text[s:e])
        except Exception:
            continue
        if isinstance(obj, dict) and obj.get("name") == name:
            return (s, e)
    return None


def replace_variant(text, name, variant):
    """Return `text` with the `name` entry replaced in place (comments elsewhere preserved)."""
    span = find_variant_span(text, name)
    if span is None:
        raise ValueError(f"variant '{name}' not found")
    s, e = span
    return text[:s] + json.dumps(variant) + text[e:]


def remove_variant(text, name):
    """Return `text` with the `name` entry spliced out (its line + one adjacent comma).

    Relies on JSON5 trailing commas: we only ever consume the comma *after* the entry, which
    leaves a valid array whether the entry was first, middle, last, or only.
    """
    span = find_variant_span(text, name)
    if span is None:
        raise ValueError(f"variant '{name}' not found")
    s, e = span
    j = e  # consume trailing spaces, one comma, then the rest of the line
    while j < len(text) and text[j] in " \t":
        j += 1
    if j < len(text) and text[j] == ",":
        j += 1
    while j < len(text) and text[j] in " \t":
        j += 1
    if j < len(text) and text[j] == "\n":
        j += 1
    i = s  # drop the entry's leading indentation (keep the newline before it)
    while i > 0 and text[i - 1] in " \t":
        i -= 1
    return text[:i] + text[j:]
