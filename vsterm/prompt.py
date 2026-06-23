"""Per-spec shell-prompt manager support (pure: serialization + backend metadata, no I/O).

A spec may carry `prompt: {backend, config}` to drive its terminals' prompt via a managed
prompt engine (installed under vendor/ by bin/managed-prompt; wired into every terminal by the
User/vsterm-prompt.bash rcfile — see vsterm.layout for the workspace plumbing).

Two backends, selected per spec:
  - "starship"    — config is TOML, pointed at by the STARSHIP_CONFIG env var.
  - "oh-my-posh"  — config is JSON (we emit JSON), passed via `oh-my-posh init bash --config`.

The spec's `config` is EMBEDDED (not a path). It is either a raw string (written verbatim, so
the author controls the exact file, any format, zero deps) or a structured object (serialized to
the backend's native format here). vsterm materializes it to ~/.vsterm.<spec>/prompt.<ext> at
launch (see bin/build-specs --write-prompt) and points the backend at that file.
"""
import json
import re

# backend -> file extension for the materialized config. The rcfile/launch never need the
# format name, only the path; the extension keeps the on-disk file self-describing.
BACKENDS = {
    "starship": {"ext": "toml", "fmt": "toml"},
    "oh-my-posh": {"ext": "omp.json", "fmt": "json"},
}

_BARE_KEY = re.compile(r"^[A-Za-z0-9_-]+$")


def _toml_value(v):
    if isinstance(v, bool):
        return "true" if v else "false"     # bool before int (bool subclasses int)
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, str):
        return json.dumps(v)                # JSON string escapes are valid TOML basic-string escapes
    if isinstance(v, list):
        return "[" + ", ".join(_toml_value(x) for x in v) + "]"
    raise ValueError(f"prompt: cannot serialize {type(v).__name__} to TOML")


def _toml_key(k):
    return k if _BARE_KEY.match(k) else json.dumps(k)


def _is_aot(v):  # array of tables: a non-empty list whose every item is a dict
    return isinstance(v, list) and bool(v) and all(isinstance(i, dict) for i in v)


def _toml_emit(table, path, out):
    # scalars (incl. scalar arrays) first so they belong to THIS table's header, then sub-tables
    for k, v in table.items():
        if isinstance(v, dict) or _is_aot(v):
            continue
        out.append(f"{_toml_key(k)} = {_toml_value(v)}")
    for k, v in table.items():
        if isinstance(v, dict):
            dotted = ".".join(_toml_key(p) for p in path + [k])
            out.append(f"[{dotted}]")
            _toml_emit(v, path + [k], out)
        elif _is_aot(v):
            dotted = ".".join(_toml_key(p) for p in path + [k])
            for item in v:
                out.append(f"[[{dotted}]]")
                _toml_emit(item, path + [k], out)


def _toml_dumps(d):
    """Minimal stdlib TOML emitter — covers the starship config shape (nested tables, scalars,
    bools/ints/floats, scalar arrays, arrays-of-tables). Used when `tomli_w` isn't importable
    (e.g. bin/build-specs runs on bare python3); embed a raw TOML string for anything exotic."""
    out = []
    _toml_emit(d, [], out)
    return "\n".join(out) + ("\n" if out else "")


def validate(backend):
    """Return the canonical backend name, or raise ValueError for an unknown one."""
    if backend not in BACKENDS:
        raise ValueError(
            f"prompt: unknown backend {backend!r} (expected one of {', '.join(sorted(BACKENDS))})"
        )
    return backend


def config_ext(backend):
    """File extension for a backend's materialized config (e.g. 'toml', 'omp.json')."""
    return BACKENDS[validate(backend)]["ext"]


def config_text(backend, config):
    """Serialize a spec's embedded `config` to the text written to prompt.<ext>.

    A string is passed through VERBATIM (author controls the exact file). A dict is serialized
    to the backend's native format: JSON for oh-my-posh (stdlib), TOML for starship (needs the
    optional `tomli_w` dep — otherwise a clear error pointing the author at a string config)."""
    validate(backend)
    if isinstance(config, str):
        return config
    if not isinstance(config, dict):
        raise ValueError(
            f"prompt.config must be a string (verbatim) or an object (serialized), "
            f"got {type(config).__name__}"
        )
    fmt = BACKENDS[backend]["fmt"]
    if fmt == "json":
        return json.dumps(config, indent=2)
    if fmt == "toml":
        try:
            import tomli_w  # nicer/complete serializer when available (the venv installs it)
            return tomli_w.dumps(config)
        except ImportError:
            return _toml_dumps(config)  # stdlib fallback (bin/build-specs runs on bare python3)
    raise ValueError(f"prompt: no serializer for format {fmt!r}")  # unreachable
