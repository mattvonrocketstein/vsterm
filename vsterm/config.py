"""Load vsterm's config as non-strict JSON (JSON5): comments + trailing commas OK.

Uses the `json5` library when importable (full JSON5). Otherwise falls back to a small,
string-aware normalizer (strip `//` and `/* */` comments + trailing commas) + stdlib json,
so config still loads on a bare system `python3` (which `make`/`bin/launch` use). The
fallback covers comments and trailing commas — the common non-strict needs; richer JSON5
(single-quoted strings, unquoted keys) requires the `json5` lib (installed via `make init`).
"""
import glob
import json
import os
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


def expand_cwd(raw):
    """Resolve a spec's `cwd` to a concrete absolute path. Specs may store a PORTABLE cwd
    using shell-style variables ($HOME, ${HOME}, $USER) or a leading ~ so a definition is
    machine-independent (the git-tracked defaults.json ships these). We expand vars first,
    then ~, so both `$HOME/code` and `~/code` resolve. VS Code does NOT expand $HOME/~ in
    terminal.integrated.cwd, so the generated workspace must carry the expanded value."""
    return os.path.expanduser(os.path.expandvars(raw or ""))


# --- per-file specs ---------------------------------------------------------------------
# Each spec is its own file: specs/<name>.json (JSON5). specs/defaults.json holds only the
# GLOBAL, window-wide settings shared by every spec (e.g. useFolder). load_specs() assembles
# them into the same shape the old monolithic specs.json produced — {<globals>, "specs":[...]}
# — so every consumer (build-specs, layout, status, the CLI) is unchanged downstream.
# base/notebook/rolling are the git-tracked shipped set; any other spec file is personal/
# "site" data, git-ignored by default (see .gitignore).
SPEC_HEADER = (
    "// vsterm spec '{name}' — JSON5 (// comments + trailing commas OK). One spec per file;\n"
    "// `make build` (or a launch) regenerates its workspace. Globals live in defaults.json.\n"
)


def specs_dir(here):
    return os.path.join(here, "specs")


def globals_path(here):
    return os.path.join(specs_dir(here), "defaults.json")


def spec_path(here, name):
    return os.path.join(specs_dir(here), f"{name}.json")


def load_globals(here):
    """The window-global defaults from defaults.json (without any specs array)."""
    p = globals_path(here)
    g = load(p) if os.path.exists(p) else {}
    g.pop("specs", None)  # globals only — a stray specs array here is ignored
    return g


def spec_files(here):
    """Paths of every per-spec file — all specs/**/*.json except any defaults.json — sorted.

    Discovery RECURSES into subfolders: a spec's reference name is its `name` field, not its path
    (see load_specs), so you can organize spec files into folders without changing how they're
    referenced (`make <name>`, snap, etc. all key on `name`)."""
    d = specs_dir(here)
    if not os.path.isdir(d):
        return []
    files = glob.glob(os.path.join(d, "**", "*.json"), recursive=True)
    return sorted(p for p in files if os.path.basename(p) != "defaults.json")


def find_spec_file(here, name):
    """Path of the EXISTING spec file whose `name` field == `name` (searching subfolders), or None.
    Lets write/delete ops update the file where it actually lives instead of guessing a flat path."""
    for p in spec_files(here):
        try:
            obj = load(p)
        except Exception:
            continue
        if isinstance(obj, dict) and obj.get("name") == name:
            return p
    return None


def load_specs(here):
    """Assemble the full config from per-file specs + globals: {<globals>, "specs":[...]},
    specs sorted by name. The single entry point that replaced the old specs.json."""
    cfg = load_globals(here)
    specs = []
    for p in spec_files(here):
        try:
            obj = load(p)
        except Exception:
            continue  # skip an unparseable file rather than break every command
        if isinstance(obj, dict) and obj.get("name"):
            specs.append(obj)
    specs.sort(key=lambda v: v["name"])
    cfg["specs"] = specs
    return cfg


def dump_spec(obj):
    """Serialize one spec to its file text: a self-documenting JSON5 header + pretty JSON.

    ensure_ascii=False so non-ASCII (e.g. a prompt config's Nerd Font glyphs / box-drawing) is
    written as literal UTF-8 rather than \\uXXXX — astral chars otherwise become surrogate-pair
    escapes that the JSON5 loader can reload as lone surrogates, which then fail to re-encode."""
    return (
        SPEC_HEADER.format(name=obj.get("name", "?"))
        + json.dumps(obj, indent=2, ensure_ascii=False)
        + "\n"
    )


def write_spec(here, name, obj):
    """Create/replace the spec file for `name`, returning the path written.

    Updates the EXISTING file in place even if it lives in a subfolder (so an in-place snap/freeze/
    thaw doesn't orphan a nested file with a flat duplicate); a brand-new spec is written flat at
    specs/<name>.json."""
    os.makedirs(specs_dir(here), exist_ok=True)
    p = find_spec_file(here, name) or spec_path(here, name)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        f.write(dump_spec(obj))
    return p


def delete_spec(here, name):
    """Remove the spec file for `name` (searching subfolders). Returns True if a file was deleted."""
    p = find_spec_file(here, name) or spec_path(here, name)
    try:
        os.remove(p)
        return True
    except FileNotFoundError:
        return False
