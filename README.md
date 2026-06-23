# ABOUT

vsterm:
:  VS Code, but as a dedicated terminal multiplexer.

# WHAT

This is **not** a traditional plugin or extension for vscode, and you don't need to be a vscode user.  This repo is really a bunch of automation tooling and idioms for *managing* vsterm's.  Some more terminology:

**`vsterm`**:
:  This repo, and the management tool.  It manages 1 or more stripped-down and isolated vscode *sandboxes* with a CRUD-and-snapshot type of vocabulary in a transactional way.  

Why do vsterms need management?  Well, VS Code is stubborn, especially when it comes to all these edge-cases that touch on matters of statefulness, presuming it is always singleton, config corruption and problems with mobility and reproducibility.  In summary even with `--user-data-dir ...` attempts at isolation, things get weird once you're off the happy path.  Plus:

* It takes some real convicing to turn it from an editor into a terminal.
* It takes even more convicing to freeze that setup and make it reproducible.

And besides all that, you might want isolation from any existing vscode-as-editor stuff that's going on.  So back to terminology.  An *instance* of vsterm really has two pieces called a *sandbox* and a *spec*.

**sandbox**:
:  The `--user-data-dir` ultimately, living at `~/.vsterm.<name>`.  A running instance of a spec.  Might be *disposable* and rebuilt from the spec on each launch.

**spec**:
:  A named setup, defined as data in `specs/<name>.json` (one file per spec), compiled into a generated `.code-workspace` that boots a terminal layout on open.

These two objects have different verbs, a small algebra in two families:

*Spec Operators* edit the *definition*. 

* `create` ⇄ `remove` (alias `rm`), 
* `copy`,
* `thaw`.

* `move` (alias `rename`)

*Sandbox Operators* manage the *runtime*:
`stop`, `clean`, `destroy`.

*Bridge Operators* use specs and sandboxes: 
* `launch` spec -> sandbox
* `snap` sandbox -> spec
* `freeze`

- **queries**: `list`, `stat`, `info`, `logs`.

(That split is why `remove` deletes a spec while `destroy` only drops its sandbox — and why
`snap`/`freeze` are *bridge* ops: they read a sandbox and write a spec, the inverse of `launch`.)

## Layout

| Path | Purpose |
|------|---------|
| `Makefile` | front door (`make`, `make <name>`, `make stop/<name>`, …) |
| `specs/<name>.json` | per-spec data (one file per spec): `layout`, `termsPerQuad`, `cwd` |
| `specs/defaults.json` | window-global settings shared by all specs (e.g. `useFolder`) |
| `bin/build-specs` | generator: `specs/*.json` → `workspaces/*.code-workspace` |
| `workspaces/*.code-workspace` | **GENERATED**; each carries its `folderOpen` boot + `cwd` |
| `User/{settings,keybindings,tasks}.json`, `snippets/` | shared default-profile config (symlinked into each sandbox) |
| `extensions.txt` / `extensions-disabled.txt` | shared extension set / builtins disabled per launch |
| `bin/{launch,stop,reset-state,seed-state,clean,build-specs,install-/freeze-extensions,version-info}` | lifecycle |
| `extensions/`, `.cli-udd/` | git-ignored: shared extensions install + throwaway CLI user-data-dir |

## Usage

```bash
make                  # list targets
make list             # list known specs
make stat             # status of ALL specs (state/layout/sandbox/running)
make stat/<name>      # detailed status of one spec
make build            # regenerate workspaces/ from specs/*.json
make hka              # bootstrap + launch the hka spec   (== make launch/hka)
make launch/<name>    # launch any spec
make stop/<name>      # stop just that spec's instance (clean)
make stop             # stop ALL managed instances
make clean/<name>     # prune that sandbox's regenerable caches
make destroy/<name>   # remove only the SANDBOX (definition kept; rebuilt next launch)
make remove/<name>    # delete the spec DEFINITION (entry+workspace+sandbox); alias rm/<name>
make info/<name>      # diagnostics for a sandbox
make extensions       # install extensions.txt into the shared extensions dir
```

### How a launch works (`bin/launch <name>`)
1. `sandbox = ~/.vsterm.<name>`; **symlink** shared config from `vsterm/User/` into it.
2. ensure the spec's terminal `cwd` exists.
3. `reset-state` (surgical layout wipe) + `seed-state` (hide Accounts).
4. `exec code --user-data-dir=<sandbox> --extensions-dir=vsterm/extensions <--disable-extension …> workspaces/<name>.code-workspace`.

If that sandbox's instance is **already running**, launch short-circuits at step 0: it logs
`already running (pid …)` and brings the existing window to the foreground (`xdotool`),
without re-bootstrapping. VS Code is single-instance per `--user-data-dir`, so you can't open
a second copy of the same spec — use a separate spec (or a future `@N` suffix) for that.

## Specs & layouts

Each spec is its own file `specs/<name>.json`, **JSON5** — `//` and `/* */` comments and trailing
commas are allowed. `specs/defaults.json` holds window-global settings (e.g. `useFolder`); the
shipped `base`/`notebook`/`rolling` are git-tracked, and any other spec file is personal/"site"
data, git-ignored by default. Fields: `name`, `out`, `cwd`, and a `layout` (`cwd` may use
`$HOME`/`$USER`/`~` — it's resolved to an absolute path when the workspace is generated):
- **`grid`** (default): 2×2 editor grid, `termsPerQuad` terminals per quadrant.
- **`captured`**: an exact layout (`editorLayout` = a `setEditorLayout` spec + `groups` =
  per-group terminal tab names) **captured from a live instance** — see *Frozen specs* below.
  You don't hand-write this; `make freeze/<src>` generates it.

Add a spec: add an entry (or `make create/<name>`), `make build`, then `make launch/<name>`.

**Per-spec identity:** each spec gets a **name label** in the window title
(`<name> • …`) and a **colored title bar** (`titleBar.*`), so windows are easy to tell
apart. All specs default to a teal title bar (`#0e4a4a`); override per-spec with a
`color` (hex, e.g. `"color": "#475569"`) and optionally `colorForeground`. Requires
`window.titleBarStyle: custom` (set in shared settings); the color customization merges
with the shared terminal colors rather than replacing them. (The title keeps `${rootName}`
at the end so the launch focus-matcher still works.)

**`persist: true`** opts a spec out of the boot+wipe model while still giving it a starting
layout: on **first launch** the boot **seeds** the layout from its recipe (so give a persist
spec a `layout`/`termsPerQuad` too); after that, `bin/launch` serves a **boot-stripped**
workspace and **skips `reset-state`**, with **session revival on**, so VS Code **restores your
hand-edited layout** instead of rebuilding. Re-seed with `make reseed/<name>` (or `make destroy/<name>`).
Trade-off: persist layouts live in per-machine binary state (not reproducible across clones) —
use it to drag panes around and have them stick; use the default for identical-every-launch.

### frozen vs thawed (`copy` / `freeze` / `thaw`)

Two states describe how a spec treats its layout:
- **thawed** = `persist: true` — the layout is mutable and **sticks** across launches.
- **frozen** = non-persist — the layout **reverts** to its recipe on every launch.

These operators — spec ops (`copy`, `move`, `thaw`) and the sandbox→spec **bridge** ops
(`snap`, `freeze`) — are make targets that split on `/` and call `bin/spec-op`; each
regenerates workspaces afterward:

```bash
make copy/<src>/<dest>        # duplicate the DEFINITION (stored layout; no capture, no stop)
make move/<src>/<dest>        # rename (entry + sandbox + workspace); alias: rename/<src>/<dest>
make snap/<src>[/<dest>]      # capture <src>'s CURRENT live layout -> frozen (refresh, or to <dest>)
make freeze/<src>[/<dest>]    # thawed -> frozen transition (errors if already frozen)
make thaw/<src>[/<dest>]      # frozen -> thawed: turn on persist (keeps layout as the seed)
```

`snap`/`freeze`/`thaw` take an **optional** second argument: omit it to convert **in place**, or
give a `<dest>` to leave the source untouched and write a new spec. Rules:
- `copy`: errors if `<src>` is missing (→ `make create/<src>`) or `<dest>` exists (→ `make remove/<dest>`).
  **`copy` does not capture** — it duplicates the *stored* `editorLayout`. To clone a window's
  *current* arrangement use `snap`.
- `move`: same create/remove errors; renames the entry **in place**, relocates the sandbox
  `~/.vsterm.<src>` → `…-<dest>`, and drops the stale `<src>` workspace. The source must
  be stopped (its sandbox is moved). A persist layout is keyed to the workspace path, which
  changes on rename, so the moved sandbox is marked to **re-seed** on next launch.
- `snap`: **soft-stops** a running `<src>` (flushing its current on-screen layout to disk) and
  captures it into a `layout:"captured"` recipe — works on **any** state (frozen or thawed),
  in place (refresh the snapshot) or to a new `<dest>`. `FORCE=1` captures the on-disk state
  without stopping. This is how you re-snapshot a frozen spec after rearranging it.
- `freeze`: the thawed→frozen **transition** — errors if `<src>` is already frozen (use `snap`
  to re-capture a frozen one).
- `thaw`: errors if `<src>` is **already thawed**.

The full lifecycle: **`create`** adds a spec definition and **`remove`** (alias `rm`) deletes
it (entry + generated workspace + sandbox) — they're inverses. **`destroy`** is different: it
removes only the *sandbox* (the disposable instance) and **keeps** the definition, so the spec
rebuilds on next launch. To free a name (so `copy`/`move` can reuse it), use `remove`, not `destroy`.

**`freeze` and `snap`** both read `<src>`'s editor layout (the `serializedGrid` in its sandbox
`state.vscdb`), convert it to a `layout:"captured"` recipe (`editorLayout` + per-group terminal
`groups` names), and copy `cwd`/`automation`/`color`. `freeze` additionally drops `persist`
(thawed→frozen) and refuses an already-frozen source; `snap` works on any source and is the
re-capture verb. Captured tab names are restored on boot via `renameWithArg`, so name-based
`automation` keeps working. A captured spec is just a normal non-persist spec — it rides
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
than writing a broken recipe. In-place `freeze`/`thaw` rewrites that spec's own file
(`specs/<name>.json`); other specs' files are untouched.

### Name-based automation

A spec can run commands in **named** terminals via an `automation` map:

```jsonc
{ "name": "cmk", "persist": true, "layout": "grid", "termsPerQuad": 2,
  "cwd": "/home/matt/code/...",
  "automation": { "server": ["make serve"], "logs": ["tail -f out.log"] } }
```

This is injected into the workspace settings as `vsterm.automation` and read by the
**`vsterm-automation`** extension (`extension/`, plain JS, symlinked into the shared
extensions dir by `bin/launch`). The automation is **event-driven**: it `sendText`s each
entry's commands into the terminal whose **name** matches the key **whenever that tab
appears** — at startup, after a persisted terminal revives, or later if you open/rename one.
It runs **once per tab** and **re-arms when the tab closes** (close it and open a new tab of
the same name → it runs again). It also adds:
- `vsterm.focusTerminal` — focus a terminal by name; pass a name via a keybinding
  (`{ "key": "...", "command": "vsterm.focusTerminal", "args": "server" }`) or run it with no
  arg for an interactive pick.
- `vsterm.runAutomation` — re-run the map automation (+ `automationFocus`) on demand.
- `vsterm.runConventions` — re-run the global tab conventions (e.g. `automation`, `robot`)
  for the current tabs on demand.

Because it matches by name (not index), it survives pane reorders — it only breaks if you
rename a tab. Best paired with a `persist` spec (your renames + layout are stable).

All of this is built on one small reusable idiom in the extension,
`watchTerminalAppearance(predicate, action)` — *run an action once per matching terminal,
re-armed on close* (the latch is keyed on the terminal object, so a reopened tab is a fresh
match). The map, the focus target, and the global conventions are each just one call
to it.

**Drift detection:** if, after a revive window (~10s), a configured map tab name never matched
a live terminal (or `automationFocus` isn't found), the extension pops a **warning
notification** listing the offenders (with a *Re-run* action) — so a renamed/removed tab is
caught loudly instead of silently doing nothing. You can also use `vsterm.automationFocus` to
refocus a terminal by name once it appears.

### Event hooks (`vsterm.events`)

For lifecycle events beyond tab-appearance, the extension reads a `vsterm.events` map (set in
`User/settings.json` or per-spec) and wires each event to a list of actions:

```jsonc
"vsterm.events": {
  "onWindowFocus":   ["command:vsterm.runConventions"],
  "onTerminalClose": ["echo a terminal closed"],
  "onStartup":       ["command:vsterm.focusTerminal LHS"]
}
```

Events: `onStartup`, `onWindowFocus`, `onWindowBlur`, `onTerminalOpen`, `onTerminalClose`,
`onTerminalFocus`. Each action is a string — `command:<id> [arg]` runs a VS Code command (one
optional string arg); anything else (optionally `send:`-prefixed) is sent into the **active**
terminal. This fills the gap left by VS Code (whose only declarative trigger is `folderOpen`) and
the marketplace (whose automation extensions only hook *save*). Note: per-pane mouse-hover focus
has no API, but **window** focus does — `onWindowFocus`/`onWindowBlur` are the hookable focus events.

## Custom terminal CSS

`User/vsterm.css` styles terminals (focused pane gets a `#00ffaa` left border; unfocused panes
dim to 0.5) and gives each editor group its own tab-bar accent (column-major NW/SW/NE/SE:
teal/amber/violet/coral) so each quadrant of the 2×2 grid is identifiable at a glance — there's
no per-group color API, so this is done by grid position in CSS.

VS Code can't load custom CSS itself, and extensions have no access to the workbench DOM, so the
only place CSS can be injected is the app's `workbench.html`. Rather than patch the **global**
install (which needs root, reverts on every VS Code update, requires a per-window "Enable Custom
CSS" command, and leaks into non-vsterm windows), vsterm keeps its **own** copy of the VS Code
app and inlines the CSS into *that*:

- `make code` (→ `bin/managed-code setup`) downloads a private VS Code into `vendor/code/`
  (OS/arch auto-detected — Linux primary, macOS best-effort), then inlines `User/vsterm.css`
  into its `workbench.html` and drops that one file's `product.json` checksum (so the copy
  isn't flagged "corrupt"). **One copy, shared by all specs.**
- `bin/launch` runs `vendor/code/bin/code` automatically when present (else falls back to the
  system `code`), and **re-applies the CSS patch on every launch** (cheap, idempotent, atomic).
  A brand-new spec needs **no** post-launch step — it inherits the patched app.
- After editing the CSS, just **relaunch the spec** and reload the window — no `make code`, no
  re-download. `make code` (and `make init`) only handle the heavy one-time download.

The system install (`/usr/share/code`, `/Applications/Visual Studio Code.app`) is never read,
written, or assumed; nothing leaks into non-vsterm windows. The vendored copy is git-ignored and
pinned to a version vsterm controls, so a system VS Code update can't silently un-patch you.

## Footprint — what's shared vs per-spec

**Shared (safe):** the text config (copied from `vsterm/User` on every launch, so vsterm stays
the single source of truth), the extensions (`--extensions-dir vsterm/extensions`), and the
vsterm-managed VS Code app itself (`vendor/code`, one copy for all specs). **Not shared** (VS Code treats a user-data-dir as
single-instance, and we run specs concurrently): `globalStorage`, `workspaceStorage`,
all Chromium/V8 caches, webview state, logs. A sandbox's *precious* state is KB-scale; the
hundreds of MB are disposable caches → `make clean` / `make destroy`. Sandboxes are cheap
to recreate. (Shell history is already OS-shared via `~/.bash_history`.)

## Per-project process management

vsterm adopts **[process-compose](https://github.com/F1bonacc1/process-compose)** as its
per-project process manager — a single Go binary that runs a project's process set in the
**foreground** (no daemon), driven by a file-based **`process-compose.yaml`**, with
`depends_on` ordering, health checks, and a TUI. `make init` installs it if missing
(`bin/install-process-compose`, fetched on demand to `~/.local/bin`; never vendored — set
`PC_BINDIR`/`PC_VERSION` to override). Run `make process-compose` to install it standalone.

Because a spec's `cwd` is its per-project "home", process-compose finds that project's
`process-compose.yaml` automatically. There are two ways to boot a project's stack:

**1. The `automation`-tab convention (zero config).** **Whenever** a terminal tab
**named `automation`** appears (case-insensitive — `Automation`, `AUTOMATION` all match) — at
startup or any time later — the `vsterm-automation` extension starts the stack in that tab with
`process-compose --no-server up`. This is one entry in the global **`vsterm.conventions`** map
(tab name → commands, matched case-insensitively), shipped as a **default** in the extension's
`package.json` — so it's config, not hardcoded, and applies to every spec. The other default is
**`robot` → `claude`** (a tab named `robot` launches Claude Code). Each convention runs **once
per matching tab** and **re-arms when that tab closes** (close the `automation` tab — which kills
the foreground `up` — and open a new one → it runs again); the tab does **not** have to exist at
startup. No `automation` map entry needed — detection is purely by tab name. Override or extend
the map in any workspace's settings, and re-run it manually with **vsterm: Re-run tab
conventions** (`vsterm.runConventions`).

> **Port isolation:** process-compose's control server defaults to TCP **8080**
> (`--port`/`PC_PORT_NUM`), so several specs running stacks at once would collide. The
> convention sidesteps that with **`--no-server`** — no control server, so nothing binds a
> port. Trade-off: there's no remote control surface (`process-compose attach`/`process list`/
> `down` from another terminal); the in-tab TUI is the control surface, and closing the tab
> stops the stack. If you want the HTTP API for a project, run it yourself with an explicit
> `--port`/`PC_PORT_NUM`.

**2. Explicit command in a named tab** via the `automation` map (the tab's `cwd` is the
spec `cwd`):

```jsonc
{ "name": "myproj", "persist": true, "cwd": "/home/matt/code/myproj",
  "automation": { "svc": ["process-compose up"] } }
```

## Requirements
- `code` on `PATH`.
- `python3` — for `build-specs`, `reset-state`, `seed-state`.
- `process-compose` — installed by `make init`/`make process-compose` (needs `curl`).
- No `xdotool` needed: per-spec stop kills the whole separate instance cleanly (no
  "window terminated" dialog).

## Development

vsterm is a small Python project. You shouldn't need to know the Python surface —
everything important has a `make` entrypoint:

```bash
make init     # create .venv and install vsterm (editable) + dev tools (pytest, tox)
make test     # run the smoke-test suite (pins behavior)
make tox      # run the suite in an isolated build
make logs/<name> # inspect a sandbox's VS Code logs (vsterm-logs)
```

Structure:
- `vsterm/layout.py` — pure boot-recipe logic (grid + captured); the single source of
  truth that both `bin/build-specs` and the tests use.
- `vsterm/capture.py` — converts a live sandbox's saved editor layout (`serializedGrid`) into a
  `captured` recipe; used by `freeze`.
- `vsterm/ops.py` + `bin/spec-op` — the `copy`/`freeze`/`thaw` spec transforms; `spec-op`
  reads/writes the per-spec files (`copy`/`move`/`remove` create/rename/delete `specs/<name>.json`).
- `vsterm/config.py` — the per-file spec layer: `load_specs()` assembles `specs/*.json` + the
  `defaults.json` globals; `write_spec`/`delete_spec` create/remove one file; `expand_cwd`
  resolves `$HOME`/`~`. Parses **JSON5** (comments + trailing commas) via the `json5` lib when
  present, else a stdlib normalizer so config still loads on a bare `python3` (`make`/`bin/launch`).
- `vsterm/console.py` — shared **rich** console + colored logging (`console`, `get_logger`),
  with a plain fallback. `make list` renders a colored spec table; shell scripts emit
  colored status lines via `python -m vsterm.console <style> <msg>` (e.g. `bin/launch`).
- `vsterm/logs.py` — the `vsterm-logs` tool (a `[project.scripts]` entrypoint).
- `tests/` — pytest smoke tests: `test_layout` (recipe), `test_cli` (build-specs),
  `test_state` (surgical reset + seed), `test_config` (JSON5), `test_console`. Run via `make test`.
- `pyproject.toml` / `tox.ini` — packaging + test config. **Runtime deps:** `rich` (colored
  output) and `json5` (non-strict config). The only SQL is `sqlite3` (Python stdlib).

Pattern for new tooling: put reusable logic in the `vsterm` package, expose it as a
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
- **"Your Code installation appears to be corrupt"** = VS Code's integrity check firing
  because the **global** app files are checksum-modified (typically a Custom-CSS/tabscolor
  extension patched `/usr/share/code`). It shows in every fresh profile. `seed-state`
  suppresses it per-sandbox via `integrityService.dontShowPrompt` (keyed to the installed
  commit, so a real update re-checks). The *real* fix is global (un-patch / reinstall code)
  and out of vsterm's scope.
- **Generated `.code-workspace` files are committed** (so a fresh clone runs without
  generating first), but regenerate after editing `specs/<name>.json` or `bin/build-specs`.
