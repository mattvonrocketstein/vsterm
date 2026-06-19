# codeman

A VS Code **sandbox manager / launcher / bootstrapper**. Define reusable *variants*
(named VS Code setups) once, and launch each in its **own isolated sandbox** — a separate
`--user-data-dir` at `~/.vscode-terminal-<variant>` (= a separate VS Code instance), so
variants run, and stop, independently.

It started life as a single isolated "terminal app" (a VS Code window that boots straight
into a grid of terminals). That config now lives here, and codeman launches it as many
independent, disposable sandboxes.

## Concepts

- **codeman** (this repo) — single-source config + a generator + lifecycle scripts. Lives
  *outside* any sandbox.
- **variant** — a named setup, defined as data in `variants/variants.json`, compiled into a
  generated `.code-workspace` that boots a terminal layout on open.
- **sandbox** — `~/.vscode-terminal-<variant>`, the variant's own `--user-data-dir`
  (separate instance). **Disposable** — rebuilt from codeman on each launch.

## Layout

| Path | Purpose |
|------|---------|
| `Makefile` | front door (`make`, `make <variant>`, `make stop/<variant>`, …) |
| `variants/variants.json` | per-variant data: `layout`, `panes`/`termsPerQuad`, `cwd` |
| `bin/build-variants` | generator: `variants.json` → `workspaces/*.code-workspace` |
| `workspaces/*.code-workspace` | **GENERATED**; each carries its `folderOpen` boot + `cwd` |
| `User/{settings,keybindings,tasks}.json`, `snippets/` | shared default-profile config (symlinked into each sandbox) |
| `extensions.txt` / `extensions-disabled.txt` | shared extension set / builtins disabled per launch |
| `bin/{launch,stop,reset-state,seed-state,clean,build-variants,install-/freeze-extensions,version-info}` | lifecycle |
| `extensions/`, `.cli-udd/` | git-ignored: shared extensions install + throwaway CLI user-data-dir |

## Usage

```bash
make                  # list targets
make list             # list known variants
make stat             # status of ALL variants (state/layout/sandbox/running)
make stat/<name>      # detailed status of one variant
make build            # regenerate workspaces/ from variants.json
make hka              # bootstrap + launch the hka variant   (== make launch/hka)
make launch/<name>    # launch any variant
make stop/<name>      # stop just that variant's instance (clean)
make stop             # stop ALL managed instances
make clean/<name>     # prune that sandbox's regenerable caches
make destroy/<name>   # remove only the SANDBOX (definition kept; rebuilt next launch)
make remove/<name>    # delete the variant DEFINITION (entry+workspace+sandbox); alias rm/<name>
make info/<name>      # diagnostics for a sandbox
make extensions       # install extensions.txt into the shared extensions dir
```

### How a launch works (`bin/launch <v>`)
1. `sandbox = ~/.vscode-terminal-<v>`; **symlink** shared config from `codeman/User/` into it.
2. ensure the variant's terminal `cwd` exists.
3. `reset-state` (surgical layout wipe) + `seed-state` (hide Accounts).
4. `exec code --user-data-dir=<sandbox> --extensions-dir=codeman/extensions <--disable-extension …> workspaces/<v>.code-workspace`.

If that sandbox's instance is **already running**, launch short-circuits at step 0: it logs
`already running (pid …)` and brings the existing window to the foreground (`xdotool`),
without re-bootstrapping. VS Code is single-instance per `--user-data-dir`, so you can't open
a second copy of the same variant — use a separate variant (or a future `@N` suffix) for that.

## Variants & layouts

`variants.json` is **JSON5** — `//` and `/* */` comments and trailing commas are allowed.
Entries: `name`, `out`, `cwd`, and a `layout`:
- **`grid`** (default): 2×2 editor grid, `termsPerQuad` terminals per quadrant.
- **`spiral`**: golden-ratio spiral of `panes` terminals (via `vscode.setEditorLayout`).
- **`captured`**: an exact layout (`editorLayout` = a `setEditorLayout` spec + `groups` =
  per-group terminal tab names) **captured from a live instance** — see *Frozen variants* below.
  You don't hand-write this; `make freeze/<src>` generates it.

Add a variant: add an entry (or `make create/<name>`), `make build`, then `make launch/<name>`.

**Per-variant identity:** each variant gets a **name label** in the window title
(`<name> • …`) and a **colored title bar** (`titleBar.*`), so windows are easy to tell
apart. All variants default to a teal title bar (`#0e4a4a`); override per-variant with a
`color` (hex, e.g. `"color": "#475569"`) and optionally `colorForeground`. Requires
`window.titleBarStyle: custom` (set in shared settings); the color customization merges
with the shared terminal colors rather than replacing them. (The title keeps `${rootName}`
at the end so the launch focus-matcher still works.)

**`persist: true`** opts a variant out of the boot+wipe model while still giving it a starting
layout: on **first launch** the boot **seeds** the layout from its recipe (so give a persist
variant a `layout`/`panes`/`termsPerQuad` too); after that, `bin/launch` serves a **boot-stripped**
workspace and **skips `reset-state`**, with **session revival on**, so VS Code **restores your
hand-edited layout** instead of rebuilding. Re-seed with `make reseed/<v>` (or `make destroy/<v>`).
Trade-off: persist layouts live in per-machine binary state (not reproducible across clones) —
use it to drag panes around and have them stick; use the default for identical-every-launch.

### frozen vs thawed (`copy` / `freeze` / `thaw`)

Two states describe how a variant treats its layout:
- **thawed** = `persist: true` — the layout is mutable and **sticks** across launches.
- **frozen** = non-persist — the layout **reverts** to its recipe on every launch.

Variant operations (make targets that split on `/` and call `bin/variant-op`); each
regenerates workspaces afterward:

```bash
make copy/<src>/<dest>        # duplicate the DEFINITION (stored layout; no capture, no stop)
make move/<src>/<dest>        # rename (entry + sandbox + workspace); alias: rename/<src>/<dest>
make snap/<src>[/<dest>]      # capture <src>'s CURRENT live layout -> frozen (refresh, or to <dest>)
make freeze/<src>[/<dest>]    # thawed -> frozen transition (errors if already frozen)
make thaw/<src>[/<dest>]      # frozen -> thawed: turn on persist (keeps layout as the seed)
```

`snap`/`freeze`/`thaw` take an **optional** second argument: omit it to convert **in place**, or
give a `<dest>` to leave the source untouched and write a new variant. Rules:
- `copy`: errors if `<src>` is missing (→ `make create/<src>`) or `<dest>` exists (→ `make remove/<dest>`).
  **`copy` does not capture** — it duplicates the *stored* `editorLayout`. To clone a window's
  *current* arrangement use `snap`.
- `move`: same create/remove errors; renames the entry **in place**, relocates the sandbox
  `~/.vscode-terminal-<src>` → `…-<dest>`, and drops the stale `<src>` workspace. The source must
  be stopped (its sandbox is moved). A persist layout is keyed to the workspace path, which
  changes on rename, so the moved sandbox is marked to **re-seed** on next launch.
- `snap`: **soft-stops** a running `<src>` (flushing its current on-screen layout to disk) and
  captures it into a `layout:"captured"` recipe — works on **any** state (frozen or thawed),
  in place (refresh the snapshot) or to a new `<dest>`. `FORCE=1` captures the on-disk state
  without stopping. This is how you re-snapshot a frozen variant after rearranging it.
- `freeze`: the thawed→frozen **transition** — errors if `<src>` is already frozen (use `snap`
  to re-capture a frozen one).
- `thaw`: errors if `<src>` is **already thawed**.

The full lifecycle: **`create`** adds a variant definition and **`remove`** (alias `rm`) deletes
it (entry + generated workspace + sandbox) — they're inverses. **`destroy`** is different: it
removes only the *sandbox* (the disposable instance) and **keeps** the definition, so the variant
rebuilds on next launch. To free a name (so `copy`/`move` can reuse it), use `remove`, not `destroy`.

**`freeze` and `snap`** both read `<src>`'s editor layout (the `serializedGrid` in its sandbox
`state.vscdb`), convert it to a `layout:"captured"` recipe (`editorLayout` + per-group terminal
`groups` names), and copy `cwd`/`automation`/`color`. `freeze` additionally drops `persist`
(thawed→frozen) and refuses an already-frozen source; `snap` works on any source and is the
re-capture verb. Captured tab names are restored on boot via `renameWithArg`, so name-based
`automation` keeps working. A captured variant is just a normal non-persist variant — it rides
the ordinary boot+wipe and **never replays opaque binary state at runtime**.

```bash
make freeze/cmk/cmkX   # auto-stops cmk to flush its layout, then captures it -> frozen 'cmkX'
make cmkX              # boots that exact arrangement; edits revert next launch
```

Caveats: `freeze` **auto-stops a running source** first so its layout is flushed to disk (pass
`FORCE=1` to skip that and capture the current on-disk state instead). Group order/name
placement is a best-effort depth-first match of how VS Code
numbers groups — if a terminal lands in the wrong pane, re-`freeze` after re-arranging. The
`serializedGrid` is a VS Code-internal format; capture validates it and errors cleanly rather
than writing a broken recipe. In-place `freeze`/`thaw` rewrites that one entry as a single line
(other entries and comments are preserved).

### Name-based automation

A variant can run commands in **named** terminals via an `automation` map:

```jsonc
{ "name": "cmk", "persist": true, "layout": "grid", "termsPerQuad": 2,
  "cwd": "/home/matt/code/...",
  "automation": { "server": ["make serve"], "logs": ["tail -f out.log"] } }
```

This is injected into the workspace settings as `codeman.automation` and read by the
**`codeman-automation`** extension (`extension/`, plain JS, symlinked into the shared
extensions dir by `bin/launch`). The automation is **event-driven**: it `sendText`s each
entry's commands into the terminal whose **name** matches the key **whenever that tab
appears** — at startup, after a persisted terminal revives, or later if you open/rename one.
It runs **once per tab** and **re-arms when the tab closes** (close it and open a new tab of
the same name → it runs again). It also adds:
- `codeman.focusTerminal` — focus a terminal by name; pass a name via a keybinding
  (`{ "key": "...", "command": "codeman.focusTerminal", "args": "server" }`) or run it with no
  arg for an interactive pick.
- `codeman.runAutomation` — re-run the map automation (+ `automationFocus`) on demand.
- `codeman.runProcessCompose` — re-run the process-compose convention in the current
  `automation` tab on demand.

Because it matches by name (not index), it survives pane reorders — it only breaks if you
rename a tab. Best paired with a `persist` variant (your renames + layout are stable).

All of this is built on one small reusable idiom in the extension,
`watchTerminalAppearance(predicate, action)` — *run an action once per matching terminal,
re-armed on close* (the latch is keyed on the terminal object, so a reopened tab is a fresh
match). The map, the focus target, and the process-compose convention are each just one call
to it.

**Drift detection:** if, after a revive window (~10s), a configured map tab name never matched
a live terminal (or `automationFocus` isn't found), the extension pops a **warning
notification** listing the offenders (with a *Re-run* action) — so a renamed/removed tab is
caught loudly instead of silently doing nothing. You can also use `codeman.automationFocus` to
refocus a terminal by name once it appears.

## Footprint — what's shared vs per-variant

**Shared (safe):** the text config (symlinked from `codeman/User`) and the extensions
(`--extensions-dir codeman/extensions`). **Not shared** (VS Code treats a user-data-dir as
single-instance, and we run variants concurrently): `globalStorage`, `workspaceStorage`,
all Chromium/V8 caches, webview state, logs. A sandbox's *precious* state is KB-scale; the
hundreds of MB are disposable caches → `make clean` / `make destroy`. Sandboxes are cheap
to recreate. (Shell history is already OS-shared via `~/.bash_history`.)

## Per-project process management

codeman adopts **[process-compose](https://github.com/F1bonacc1/process-compose)** as its
per-project process manager — a single Go binary that runs a project's process set in the
**foreground** (no daemon), driven by a file-based **`process-compose.yaml`**, with
`depends_on` ordering, health checks, and a TUI. `make init` installs it if missing
(`bin/install-process-compose`, fetched on demand to `~/.local/bin`; never vendored — set
`PC_BINDIR`/`PC_VERSION` to override). Run `make process-compose` to install it standalone.

Because a variant's `cwd` is its per-project "home", process-compose finds that project's
`process-compose.yaml` automatically. There are two ways to boot a project's stack:

**1. The `automation`-tab convention (zero config).** **Whenever** a terminal tab
**named `automation`** appears (case-insensitive — `Automation`, `AUTOMATION` all match) — at
startup or any time later — the `codeman-automation` extension checks the project `cwd` for a
`process-compose.y(a)ml` and, if present, starts the stack in that tab with
`process-compose --no-server up`. It pops an **information notification at every stage** (tab
found → config found → starting → complete), and a **warning** if no config file is there. It
runs **once per `automation` tab** and **re-arms when that tab closes** (close it — which kills
the foreground `up` — and open a new `automation` tab → it runs again); the tab does **not**
have to exist at startup. No `automation` map entry needed — detection is purely by tab name.
Re-run it manually with **codeman: Re-run process-compose in automation tab**
(`codeman.runProcessCompose`).

> **Port isolation:** process-compose's control server defaults to TCP **8080**
> (`--port`/`PC_PORT_NUM`), so several variants running stacks at once would collide. The
> convention sidesteps that with **`--no-server`** — no control server, so nothing binds a
> port. Trade-off: there's no remote control surface (`process-compose attach`/`process list`/
> `down` from another terminal); the in-tab TUI is the control surface, and closing the tab
> stops the stack. If you want the HTTP API for a project, run it yourself with an explicit
> `--port`/`PC_PORT_NUM`.

**2. Explicit command in a named tab** via the `automation` map (the tab's `cwd` is the
variant `cwd`):

```jsonc
{ "name": "myproj", "persist": true, "cwd": "/home/matt/code/myproj",
  "automation": { "svc": ["process-compose up"] } }
```

## Requirements
- `code` on `PATH`.
- `python3` — for `build-variants`, `reset-state`, `seed-state`.
- `process-compose` — installed by `make init`/`make process-compose` (needs `curl`).
- No `xdotool` needed: per-variant stop kills the whole separate instance cleanly (no
  "window terminated" dialog).

## Development

codeman is a small Python project. You shouldn't need to know the Python surface —
everything important has a `make` entrypoint:

```bash
make init     # create .venv and install codeman (editable) + dev tools (pytest, tox)
make test     # run the smoke-test suite (pins behavior)
make tox      # run the suite in an isolated build
make logs/<v> # inspect a sandbox's VS Code logs (codeman-logs)
```

Structure:
- `codeman/layout.py` — pure boot-recipe logic (grid + spiral); the single source of
  truth that both `bin/build-variants` and the tests use.
- `codeman/capture.py` — converts a live sandbox's saved editor layout (`serializedGrid`) into a
  `captured` recipe; used by `freeze`.
- `codeman/ops.py` + `bin/variant-op` — the `copy`/`freeze`/`thaw` variant transforms
  (`codeman/scaffold.py` does the JSON5-preserving append + in-place replace).
- `codeman/config.py` — loads `variants.json` as **JSON5** (comments + trailing commas).
  Uses the `json5` lib when present; falls back to a stdlib normalizer so config still loads
  on a bare `python3` (which `make`/`bin/launch` use).
- `codeman/console.py` — shared **rich** console + colored logging (`console`, `get_logger`),
  with a plain fallback. `make list` renders a colored variant table; shell scripts emit
  colored status lines via `python -m codeman.console <style> <msg>` (e.g. `bin/launch`).
- `codeman/logs.py` — the `codeman-logs` tool (a `[project.scripts]` entrypoint).
- `tests/` — pytest smoke tests: `test_layout` (recipe), `test_cli` (build-variants),
  `test_state` (surgical reset + seed), `test_config` (JSON5), `test_console`. Run via `make test`.
- `pyproject.toml` / `tox.ini` — packaging + test config. **Runtime deps:** `rich` (colored
  output) and `json5` (non-strict config). The only SQL is `sqlite3` (Python stdlib).

Pattern for new tooling: put reusable logic in the `codeman` package, expose it as a
`[project.scripts]` entrypoint and a `make` target, and add a smoke test to lock it in.

## Quirks / hard-won notes
- **Boot+wipe is authoritative.** Each `.code-workspace` builds its layout on `folderOpen`
  via a single `runCommands` (sequential ⇒ blocking). `reset-state` runs first so a restored
  layout can't fight it.
- **`reset-state` is surgical.** It deletes only `memento/workbench.parts.editor` +
  `terminal.integrated.layoutInfo` from the sandbox's `workspaceStorage` (and clears
  `Backups/`), preserving the rest of that sandbox's memory. Full wipe only as a python-less
  fallback.
- **`enablePersistentSessions: false`.** It only stops terminal *process* revival, not the
  editor *layout* memento (that's `reset-state`'s job). Turning it on only helps across
  reloads (which don't run `reset-state`) and reintroduces duplicate-grid — leave it off.
- **`Ctrl+<num>` reading order.** 2×2 groups are numbered column-major; `keybindings.json`
  remaps `ctrl+2`/`ctrl+3` so 1/2/3/4 = NW/NE/SW/SE.
- **Spiral fill is imperfect.** `setEditorLayout` builds a correct 5-group spiral, but
  `focusNth`+create over empty custom-layout groups can over-tab (extra terminals). Grid
  layouts are solid; spiral is usable-but-rough.
- **"Your Code installation appears to be corrupt"** = VS Code's integrity check firing
  because the **global** app files are checksum-modified (typically a Custom-CSS/tabscolor
  extension patched `/usr/share/code`). It shows in every fresh profile. `seed-state`
  suppresses it per-sandbox via `integrityService.dontShowPrompt` (keyed to the installed
  commit, so a real update re-checks). The *real* fix is global (un-patch / reinstall code)
  and out of codeman's scope.
- **Generated `.code-workspace` files are committed** (so a fresh clone runs without
  generating first), but regenerate after editing `variants.json` or `bin/build-variants`.
