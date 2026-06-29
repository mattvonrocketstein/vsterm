"""Load vsterm's config as non-strict JSON (JSON5): comments + trailing commas OK.

Uses the `json5` library when importable (full JSON5). Otherwise falls back to a small,
string-aware normalizer (strip `//` and `/* */` comments + trailing commas) + stdlib json,
so config still loads on a bare system `python3` (which `make`/`bin/launch` use). The
fallback covers comments and trailing commas — the common non-strict needs; richer JSON5
(single-quoted strings, unquoted keys) requires the `json5` lib (a vsterm dependency; `make init` for dev).
"""
import glob
import json
import os
import re

from vsterm import paths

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
# Each spec is its own file: <root>/<name>.json (JSON5). Discovery spans TWO roots in precedence
# order: the personal ~/.vsterm/specs (out of the repo — survives git clean / reclone / pip install)
# FIRST, then the repo's specs/ (the shipped demos). A name in both → the personal copy wins.
# defaults.json (repo only) holds the GLOBAL, window-wide settings shared by every spec (e.g.
# useFolder). load_specs() assembles {<globals>, "specs":[...]} so every consumer (build-specs,
# layout, status, the CLI) is unchanged downstream. New specs default to the personal dir; the
# repo's specs/ is for the git-tracked shipped demos (base/notebook + defaults).
SPEC_HEADER = (
    "// vsterm spec '{name}' — JSON5 (// comments + trailing commas OK). One spec per file;\n"
    "// `vsterm build` (or a launch) regenerates its workspace. Globals live in the repo's defaults.json.\n"
)


def specs_dir(here):
    """The repo's spec root (shipped demos): <here>/specs."""
    return os.path.join(here, "specs")


def spec_roots(here):
    """Spec source roots in PRECEDENCE order: the personal ~/.vsterm/specs first (it wins a name
    collision), then the repo's specs/ (the shipped demos)."""
    return [str(paths.user_specs_dir()), specs_dir(here)]


def globals_path(here):
    return os.path.join(specs_dir(here), "defaults.json")


def spec_path(here, name, root=None):
    """Path for a NEW spec file. Defaults to the personal dir (~/.vsterm/specs) so new specs land out
    of the repo; pass root=specs_dir(here) to scaffold a repo/demo spec instead."""
    base = root or str(paths.user_specs_dir())
    return os.path.join(base, f"{name}.json")


def _under(path, parent):
    """True if `path` is inside directory `parent` (both made absolute)."""
    try:
        return os.path.commonpath([os.path.abspath(path), os.path.abspath(parent)]) == os.path.abspath(parent)
    except ValueError:  # different drives / empty — not under
        return False


def workspace_abspath(here, spec, src):
    """Absolute path of a spec's generated .code-workspace. A spec SOURCED from the personal dir
    builds to ~/.vsterm/workspaces; a repo spec to <here>/<spec['out']>. The root is derived from the
    SOURCE file location (`src`), never stored in the spec dict (write_spec dumps the whole dict, so
    an internal key would leak into the file). `out` stays the portable relative path in the file."""
    out = spec.get("out") or f"workspaces/{spec['name']}.code-workspace"
    if src and _under(src, str(paths.user_specs_dir())):
        return str(paths.user_workspaces_dir() / os.path.basename(out))
    return os.path.join(here, out)


def load_globals(here):
    """The window-global defaults from defaults.json (without any specs array)."""
    p = globals_path(here)
    g = load(p) if os.path.exists(p) else {}
    g.pop("specs", None)  # globals only — a stray specs array here is ignored
    return g


def spec_files(here):
    """Paths of every per-spec file across BOTH roots — personal (~/.vsterm/specs) FIRST, then the
    repo's specs/ — each root's `**/*.json` (defaults.json excluded) sorted. Returned user-root-first
    so positional order IS precedence (find_spec_file / iter_specs take the first match for a name).

    Discovery RECURSES into subfolders: a spec's reference name is its `name` field, not its path
    (see load_specs), so files can be organized into folders without changing how they're referenced
    (`make <name>`, snap, etc. all key on `name`)."""
    out = []
    for d in spec_roots(here):
        if not os.path.isdir(d):
            continue
        files = glob.glob(os.path.join(d, "**", "*.json"), recursive=True)
        out += sorted(p for p in files if os.path.basename(p) != "defaults.json")
    return out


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


def iter_specs(here):
    """(obj, src_path) for every spec, DEDUPED by `name` with the first root (personal ~/.vsterm/specs)
    winning a collision, sorted by name. The single discovery entry point that build-specs/load_specs
    build on; src_path lets a caller know which root a spec came from (e.g. workspace_abspath)."""
    seen = {}
    for p in spec_files(here):  # user-root files come first, so they win the `not in seen` guard
        try:
            obj = load(p)
        except Exception:
            continue  # skip an unparseable file rather than break every command
        if isinstance(obj, dict) and obj.get("name") and obj["name"] not in seen:
            seen[obj["name"]] = (obj, p)
    return sorted(seen.values(), key=lambda t: t[0]["name"])


def load_specs(here):
    """Assemble the full config from per-file specs + globals: {<globals>, "specs":[...]},
    specs sorted by name (personal-root overrides applied). The single entry point that replaced the
    old specs.json."""
    cfg = load_globals(here)
    cfg["specs"] = [obj for obj, _ in iter_specs(here)]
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


def write_spec(here, name, obj, dest_dir=None):
    """Create/replace the spec file for `name`, returning the path written.

    Updates the EXISTING file in place wherever it lives — either root, even a subfolder (so an
    in-place snap/freeze/thaw of a repo demo stays in the repo, and of a personal spec stays in
    ~/.vsterm/specs). A brand-new spec is written flat at `spec_path(here, name)` — the PERSONAL dir
    by default; pass dest_dir=specs_dir(here) to scaffold a repo/demo spec instead."""
    p = find_spec_file(here, name) or spec_path(here, name, root=dest_dir)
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
