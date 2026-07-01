# ABOUT

`vsterm`: VS Code, but as a dedicated terminal multiplexer.

[![tests](https://github.com/mattvonrocketstein/vsterm/actions/workflows/tests.yml/badge.svg)](https://github.com/mattvonrocketstein/vsterm/actions/workflows/tests.yml)

---------------------------

# WHAT

This is **not** a traditional plugin or extension for vscode, and you don't need to be a vscode user.  This repo is really a bunch of automation tooling and idioms for *managing* vsterm's.  

Some more terminology:

* **`vsterm`**: A CLI tool for managing one or more vsterm instances.  An instance is a stripped-down, self-contained, and isolated vscode *sandbox* with a CRUD-and-snapshot type of vocabulary.  Sandboxes can be interacted with *transactionally*, frozen to restart from specification, or thawed to track and persist things like pane geometry.

Why do vsterms *need* management?  Well, VS Code is stubborn, especially when it comes to all these edge-cases that touch on matters of statefulness, presuming it is always singleton, config corruption and problems with mobility and reproducibility.  Even with `--user-data-dir ...` attempts at isolation, things get strange once you're off the happy path.  Besides,

1. It takes some real convincing to turn it from an editor into a terminal.
1. It takes even more convincing to freeze that setup and make it reproducible.
1.  Actually, **isolation is a feature.**  If you're already a vscode user, you don't want experimental terminal-specific config colliding with your main editor.  You also don't want a floating external *shell manager* to open editors *inside* the terminal instead of the main vscode instance.  

## CONCEPTS 

Back to terminology.  An *instance* of vsterm really has two pieces called a *sandbox* and a *spec*.

**sandbox**:
:  The `--user-data-dir` ultimately, living at `~/.vsterm/sandboxes/<name>` (legacy `~/.vsterm.<name>` is still honored until `vsterm bootstrap` migrates it).  A running instance of a spec.  Might be *disposable* and rebuilt from the spec on each launch.

**spec**:
:  A named setup, defined as data in `specs/<name>.json` (one file per spec), compiled into a generated `.code-workspace` that boots a terminal layout on open.

The operator vocabulary splits four ways, by what it touches:

* **Specfication operators:**  edit the *definition*: `create` ⇄ `remove` (alias `rm`), `copy`, `move`
  (alias `rename`), `thaw`.
* **Sandbox operators:**  manage the *runtime*: `stop`, `clean`, `destroy`.
* **Bridge operators:**  cross the two: `launch` (spec → sandbox), `snap`/`freeze` (sandbox → spec).
* **Query operators:**  `list`, `stat`, `version` (alias `info`), `logs`.

So not to get into taxonomizing, and *user workflows* can often ignore the details here, but the splits are an important mental model.  Whereas `remove` deletes a spec, `destroy` only drops its sandbox; meanwhile `snap` / `freeze` are *bridge* ops: they read a sandbox and write a spec, the inverse of `launch`.

### Workflows

Those operators compose into a handful of everyday flows (all via the `vsterm` CLI):

- **Set up once:**  `vsterm bootstrap` fetches the managed VS Code + tooling into `~/.vsterm`,
  then `vsterm base` builds and launches a shipped spec.
- **Make your own spec:**  `vsterm copy base work` (or `vsterm create work`), edit its
  `specs/work.json` (`cwd`, `theme`, `terminals_per_quad`, `automation`, …), then `vsterm work`.
- **Capture a layout you like:**  launch it, drag panes / rename tabs, then `vsterm snap work`
  freezes the *current* arrangement into a reproducible recipe — it reboots to exactly that.
- **…or let edits stick:**  `vsterm thaw work` flips the spec to *persist* (thawed): your
  hand-tuned layout is restored each launch instead of rebuilt. (frozen = identical every launch;
  thawed = mutable & sticky — see *frozen vs thawed*.)
- **Run it:**  `vsterm <name>` launches, or focuses the window if it's already up;
  `vsterm restart <name>` and `vsterm stop [name]` do the obvious. `vsterm list` / `vsterm stat`
  show what exists and what's running.
- **Automate:**  a spec's `automation` map (plus `automation_bar`) gives named tabs startup
  commands and an activity-bar menu that creates them on click — see *Name-based automation*.
- **Tidy up:**  `vsterm clean` prunes caches; `vsterm destroy <name>` drops just the sandbox
  (keeps the spec); `vsterm remove <name>` deletes the spec outright; `vsterm version <name>`
  prints diagnostics.

---------------------------

## Install

Install **straight from the repo URL** with pip, pipx, uv, or uvx; no clone, no `--editable` flag. The wheel bundles vsterm's runtime tree (the `bin/` tools, the shipped specs, `User/` config, the `extension/`), and on first run unpacks it into a writable **`~/.vsterm/runtime`:**  so a normal non-editable install is self-contained.

```bash
# Pick one:
pipx install    "git+https://github.com/mattvonrocketstein/vsterm.git"
uv tool install "git+https://github.com/mattvonrocketstein/vsterm.git"
pip install     "git+https://github.com/mattvonrocketstein/vsterm.git"   # into the active venv

# …or run ad-hoc without installing:
uvx --from "git+https://github.com/mattvonrocketstein/vsterm.git" vsterm bootstrap

# one-time bootstrap:
# managed VS Code, Nerd Font, process-compose, extensions to ~/.vsterm
vsterm bootstrap

# your workflows here
vsterm ...
```

Notes:
- Everything lives under `~/.vsterm` (override `$VSTERM_HOME`): `runtime/` (the materialized tree +
  the managed `vendor/code`), `extensions/`, and the per-spec sandboxes `~/.vsterm/sandboxes/<name>`. Upgrading
  the package re-materializes `runtime/`; `vendor/` and other downloads are preserved.
- Requires Python ≥ 3.8 and `code` on `PATH` (see **Requirements**); `rich`/`json5` install automatically.

> **Developing vsterm?** Install **editable** from a clone so the CLI runs from your working tree
> instead of `~/.vsterm/runtime` (`make init` does this plus `vsterm bootstrap` in one go):
> ```bash
> git clone https://github.com/mattvonrocketstein/vsterm.git && cd vsterm && pip install -e .
> ```
> Pin any tree explicitly with `export VSTERM_ROOT=/path/to/vsterm`.

---------------------------

## Layout

| Path | Purpose |
|------|---------|
| `Makefile` | front door (`make`, `make <name>`, `make stop/<name>`, …) |
| `specs/<name>.json` | per-spec data (one file per spec): `layout`, `terminals_per_quad`, `cwd` |
| `specs/defaults.json` | window-global settings shared by all specs (e.g. `useFolder`) |
| `bin/build-specs` | generator: `specs/*.json` → `workspaces/*.code-workspace` |
| `workspaces/*.code-workspace` | **GENERATED**; each carries its `folderOpen` boot + `cwd` |
| `User/{settings,keybindings,tasks}.json`, `snippets/` | shared default-profile config (symlinked into each sandbox) |
| `extensions.txt` / `extensions-disabled.txt` | **shipped** declared extension set / builtins disabled per launch (repo defaults; a personal `~/.vsterm/extensions.txt` overrides — `vsterm extensions freeze` writes there) |
| `bin/{launch,stop,reset-state,seed-state,clean,build-specs}` | lifecycle (diagnostics: `vsterm version [--json]`) |
| `~/.vsterm/{extensions,.cli-udd}/` | **out-of-repo** shared state: installed extensions (`--extensions-dir`) + throwaway CLI user-data-dir. Override root with `$VSTERM_HOME`. Rebuild with `vsterm extensions install`. |

---------------------------

## Usage

The `vsterm` CLI is the front end — run it with no args to list every command, grouped:

```bash
vsterm                 # help: all commands
vsterm list            # known specs (alias: ls)
vsterm stat [name]     # status — state/layout/sandbox/running (all specs if no name)
vsterm build           # regenerate workspaces from specs/*.json
vsterm set <name> …    # edit a spec field in place: vsterm set qa --theme dracula --tab_heat_map true
vsterm <name>          # bootstrap + launch a spec  (== vsterm launch <name>)
vsterm restart <name>  # stop, then launch again
vsterm stop [name]     # stop one spec's instance — or all if no name
vsterm clean [name]    # prune a sandbox's regenerable caches (all if no name)
vsterm destroy <name>  # drop only the SANDBOX (definition kept; rebuilt next launch)
vsterm remove <name>   # delete the spec DEFINITION (entry+workspace+sandbox; alias: rm)
vsterm version [name]  # version + diagnostics  (--json for machine output)
vsterm doctor          # health check  (--fix repairs; --processes sweeps leaked/zombie procs)
vsterm bootstrap       # (re)fetch the managed tooling under ~/.vsterm
vsterm extensions      # install the manifest (personal ~/.vsterm/extensions.txt, else shipped) -> ~/.vsterm/extensions
```

> Working from a clone? `make <target>` mirrors these — `make list`, `make <name>`,
> `make stop/<name>`, `make stat/<name>`, `make snap/<src>` … — and adds dev targets
> (`make init`, `make test`, `make release`). The CLI and the Makefile drive the same machinery.

### How a launch works (`bin/launch <name>`)
1. `sandbox = ~/.vsterm/sandboxes/<name>` (legacy `~/.vsterm.<name>` honored until migrated); **symlink** shared config from `vsterm/User/` into it.
2. ensure the spec's terminal `cwd` exists.
3. `reset-state` (surgical layout wipe) + `seed-state` (hide Accounts).
4. `exec code --user-data-dir=<sandbox> --extensions-dir=~/.vsterm/extensions <--disable-extension …> workspaces/<name>.code-workspace`.

If that sandbox's instance is **already running**, launch short-circuits at step 0: it logs
`already running (pid …)` and brings the existing window to the foreground (`xdotool`),
without re-bootstrapping. VS Code is single-instance per `--user-data-dir`, so you can't open
a second copy of the same spec — use a separate spec (or a future `@N` suffix) for that.

---------------------------

## Specs & layouts

Each spec is its own file, **JSON5:**  `//` and `/* */` comments and trailing commas are allowed.
Fields: `name`, `out`, `cwd`, and a `layout` (`cwd` may use `$HOME`/`$USER`/`~` — it's resolved to an
absolute path when the workspace is generated):
- **`grid`** (default): 2×2 editor grid, `terminals_per_quad` terminals per quadrant.
- **`captured`**: an exact layout (`editorLayout` = a `setEditorLayout` spec + `groups` =
  per-group terminal tab names) **captured from a live instance:**  see *Frozen specs* below.
  You don't hand-write this; `make freeze/<src>` generates it.

### Where specs live (two roots)

Discovery spans **two roots**, in precedence order:
- **`~/.vsterm/specs/`** (personal — honors `$VSTERM_HOME`) — your specs, **out of the repo** so they
  survive `git clean`, a reclone, or switching to a pip install. **`vsterm create`/`copy` write here
  by default.** This is the higher-precedence root.
- **`<repo>/specs/`** (shipped demos) — the git-tracked `base`/`notebook` + `defaults.json` (globals).
  `defaults.json` (window-global settings like `useFolder`) is read from the repo root only.

A spec is keyed on its `name` field (not the path), and discovery **recurses subfolders** in either
root. If the same `name` exists in both roots, the **personal copy wins** (override a demo without
editing it) — `vsterm doctor` reports such overrides. A personal spec's generated workspace lands in
**`~/.vsterm/workspaces/`** (repo specs keep `<repo>/workspaces/`); both are regenerable, git-ignored.

Add a personal spec: `vsterm create <name>` (→ `~/.vsterm/specs`), then `vsterm <name>`. Moving an
existing personal spec out of the repo is just `mv specs/<name>.json ~/.vsterm/specs/` — discovery
finds it in either place. Maintainers scaffold a *shipped demo* with `vsterm create <name> --repo`
(or `copy … --repo`), which targets the repo's `specs/`.

**Editing a spec:** open it in `$EDITOR` (`vsterm edit <name>`), or set fields in place from the CLI:

```bash
vsterm set qa --theme dracula --tab_heat_map true   # schema-checked; rebuilds the workspace
vsterm set qa                                        # show every settable field + current value
vsterm set --help                                    # list the fields (with types) and themes
```

The settable fields, their types, and validation come from a single typed schema
(`vsterm/spec.py`, a pydantic model) that the CLI **reflects** over — so the flags stay in sync with
what a spec actually supports. A running window **watches its own spec source file** and pops a
notification (with relaunch advice) when the definition changes, since most edits only take effect on
a fresh launch (toggle with the `vsterm.specChangeNotify` setting).

**Per-spec identity:** each spec gets a **name label** in the window title
(`<name> • …`) and a **colored title bar** (`titleBar.*`), so windows are easy to tell
apart. All specs default to a teal title bar (`#0e4a4a`); override per-spec with a
`color` (hex, e.g. `"color": "#475569"`) and optionally `colorForeground`. Requires
`window.titleBarStyle: custom` (set in shared settings); the color customization merges
with the shared terminal colors rather than replacing them. (The title keeps `${rootName}`
at the end so the launch focus-matcher still works.)

### Themes

`"theme": "<name>"` paints a window from a per-spec palette via `workbench.colorCustomizations`
(workspace-scoped — it themes that window alone, your global VS Code theme is untouched). Bundled
themes are full workbench palettes (editor / tabs / sidebar + a complete ANSI terminal) that also
recolor the four editor-group **quadrant** accents (the one per-cell color that has to be CSS — see
`vsterm/themes.py` + `User/vsterm.css`):

- **`nord`** (alias `nordic`), **`dracula`**, **`tokyo-night`** (alias `tokyonight`), **`matrix`**
  (alias `green`) — full palettes;
- **`amber`:**  accent-only (just the four quadrant tints + title bar).

Add one by dropping a `name → colorCustomizations` dict into `vsterm/themes.py:THEMES` — reuse a
canonical upstream palette (e.g. Dracula's, embedded verbatim) and add only the vsterm-specific layer.

#### Theme Gallery

| `theme: "dracula"` | `theme: "tokyo-night"` |
|:---:|:---:|
| ![dracula theme demo](docs/img/dracula-demo.png) | ![tokyo-night theme demo](docs/img/tokyo-night-demo.png) |

The **shell prompt** is a separate, accent-matched layer (a spec's `prompt` field), so the same theme
reads differently per backend. The two bundled backends, on the same themed terminals:

| `prompt`: starship | `prompt`: oh-my-posh |
|:---:|:---:|
| ![starship prompt demo](docs/img/starship-demo.png) | ![oh-my-posh prompt demo](docs/img/omp-demo.png) |

**`persist: true`** opts a spec out of the boot+wipe model while still giving it a starting
layout: on **first launch** the boot **seeds** the layout from its recipe (so give a persist
spec a `layout`/`terminals_per_quad` too); after that, `bin/launch` serves a **boot-stripped**
workspace and **skips `reset-state`**, with **session revival on**, so VS Code **restores your
hand-edited layout** instead of rebuilding. Re-seed with `make reseed/<name>` (or `make destroy/<name>`).
Trade-off: persist layouts live in per-machine binary state (not reproducible across clones) —
use it to drag panes around and have them stick; use the default for identical-every-launch.

### frozen vs thawed (`copy` / `freeze` / `thaw`)

Two states describe how a spec treats its layout:
- **thawed** = `persist: true` — the layout is mutable and **sticks** across launches.
- **frozen** = non-persist — the layout **reverts** to its recipe on every launch.

These transition verbs — spec ops (`copy`, `move`, `thaw`) and the sandbox→spec **bridge**
ops (`snap`, `freeze`) — each regenerate workspaces afterward. `snap`/`freeze`/`thaw` take an
**optional** second argument: omit it to convert **in place**, or give a `<dest>` to leave the
source untouched and write a new spec.

```bash
vsterm copy <src> <dest>      # duplicate the DEFINITION (stored layout; no capture, no stop)
vsterm move <src> <dest>      # rename (entry + sandbox + workspace); alias: rename
vsterm snap <src> [dest]      # capture <src>'s CURRENT live layout -> frozen (refresh, or to <dest>)
vsterm freeze <src> [dest]    # thawed -> frozen transition (errors if already frozen)
vsterm thaw <src> [dest]      # frozen -> thawed: turn on persist (keeps layout as the seed)
```

> Each maps to a `make <verb>/<src>[/<dest>]` target on a clone (the plain primitive); the
> `vsterm` forms of `thaw`/`snap` add the smart in-place behavior below.

> **Smart in-place `vsterm thaw <name>`** does the whole dance so your on-screen arrangement just
> sticks: `snap` the live layout (soft-stops it) → flip persist → relaunch — no manual restart, and
> the current window becomes the persisted baseline (re-running on an already-thawed spec re-baselines
> to the current layout). A stopped spec or a new `<dest>` just flips persist. Opt out with
> `--no-capture` (keep the stored recipe) or `--no-launch` (capture + persist, you relaunch).

> **Smart `vsterm snap <src> [dest]`** likewise **launches the result** after capturing a *live*
> `<src>` (soft-stopped to flush the layout) — relaunching `<src>` in place, or opening the new
> `<dest>` for a fork. `--no-launch` skips that; `--force` captures the on-disk layout without
> stopping; a snap of a stopped spec is a quiet recipe refresh (no launch).

Per-verb rules:
- `copy`: errors if `<src>` is missing (→ `vsterm create <src>`) or `<dest>` exists (→ `vsterm remove <dest>`).
  **`copy` does not capture:**  it duplicates the *stored* `editorLayout`. To clone a window's
  *current* arrangement use `snap`.
- `move`: same create/remove errors; renames the entry **in place**, relocates the sandbox
  `<src>` → `<dest>` (under `~/.vsterm/sandboxes/`), and drops the stale `<src>` workspace. The source must
  be stopped (its sandbox is moved). A persist layout is keyed to the workspace path, which
  changes on rename, so the moved sandbox is marked to **re-seed** on next launch.
- `snap`: **soft-stops** a running `<src>` (flushing its current on-screen layout to disk) and
  captures it into a `layout:"captured"` recipe — works on **any** state (frozen or thawed),
  in place (refresh the snapshot) or to a new `<dest>`. `--force` captures the on-disk state
  without stopping. This is how you re-snapshot a frozen spec after rearranging it.
- `freeze`: the thawed→frozen **transition:**  errors if `<src>` is already frozen (use `snap`
  to re-capture a frozen one).
- `thaw`: errors if `<src>` is **already thawed**.

(To free a name so `copy`/`move` can reuse it, use `remove`, not `destroy` — `destroy` keeps
the definition; see the Concepts split above.)

**`freeze` and `snap`** both read `<src>`'s editor layout (the `serializedGrid` in its sandbox
`state.vscdb`), convert it to a `layout:"captured"` recipe (`editorLayout` + per-group terminal
`groups` names), and copy `cwd`/`automation`/`color`. `freeze` additionally drops `persist`
(thawed→frozen) and refuses an already-frozen source; `snap` works on any source and is the
re-capture verb. Captured tab names are restored on boot via `renameWithArg`, so name-based
`automation` keeps working. A captured spec is just a normal non-persist spec — it rides
the ordinary boot+wipe and **never replays opaque binary state at runtime**.

```bash
vsterm freeze cmk cmkX   # auto-stops cmk to flush its layout, then captures it -> frozen 'cmkX'
vsterm cmkX              # boots that exact arrangement; edits revert next launch
```

Caveats: `freeze` **auto-stops a running source** first so its layout is flushed to disk (pass
`--force` to skip that and capture the current on-disk state instead). Group order/name
placement is a best-effort depth-first match of how VS Code
numbers groups — if a terminal lands in the wrong pane, re-`freeze` after re-arranging. The
`serializedGrid` is a VS Code-internal format; capture validates it and errors cleanly rather
than writing a broken recipe. In-place `freeze`/`thaw` rewrites that spec's own file
(`specs/<name>.json`); other specs' files are untouched.

### Name-based automation

A spec can run commands in **named** terminals via an `automation` map:

```jsonc
{ "name": "cmk", "persist": true, "layout": "grid", "terminals_per_quad": 2,
  "cwd": "/home/matt/code/...",
  "automation": { "server": ["make serve"], "logs": ["tail -f out.log"] } }
```

This is injected into the workspace settings as `vsterm.automation` and read by the
**`vsterm-automation`** extension (`extension/`, plain JS, symlinked into the shared
extensions dir by `bin/launch`). The automation is **event-driven**: it `sendText`s each
entry's commands into the terminal whose **name** matches the key **whenever that tab
appears:**  at startup, after a persisted terminal revives, or later if you open/rename one.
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
the marketplace (whose automation extensions only hook *save*). Note: VS Code exposes no per-pane
mouse-hover focus *event* (window focus is hookable via `onWindowFocus`/`onWindowBlur`); for actual
focus-follows-mouse — window **and** pane — see **Focus Follows Mouse** below.

---------------------------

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
- After editing `User/vsterm.css`, it **restyles live** — the extension watches the file and the
  managed workbench hot-swaps the CSS in place, with **no window reload, so your terminals (and
  whatever's running in them) are never restarted**. (A renderer applier, `User/vsterm-live-css.js`,
  fetches the same-origin CSS the patch serves next to `workbench.html` and swaps a `<style>` it owns;
  gated by the `vsterm.cssAutoReload` setting, default on.) The `reload-css` signal / `vsterm.reloadCss`
  command still do a full window reload — the escape hatch, and the way to apply edits to the injected
  JS. No `make code`/re-download is involved (those only handle the heavy one-time download).

The system install (`/usr/share/code`, `/Applications/Visual Studio Code.app`) is never read,
written, or assumed; nothing leaks into non-vsterm windows. The vendored copy is git-ignored and
pinned to a version vsterm controls, so a system VS Code update can't silently un-patch you.

### Focus Follows Mouse

A spec can opt into **focus-follows-mouse** with `"focus_on_hover": true`, at two levels:

- **Between windows:**  hovering a vsterm window focuses it (no click). VS Code can't do this, so
  `bin/launch` starts a small detached **`xdotool`** helper (`bin/focus-on-hover`) that activates
  the spec's window whenever the pointer is over it. X11/Xorg only, and it **degrades gracefully**:
  if `xdotool` (with `xwininfo` for absolute geometry) isn't installed, it logs a notice and is
  skipped. The helper locks onto the window id, so a relaunch's old helper exits instead of leaking.
- **Between panes:**  hovering an editor group / terminal *inside* the window focuses it. There is
  **no extension API** for "focus the group under the cursor" (extensions have no pointer or DOM
  access), so this runs in the workbench renderer: `User/vsterm-hover.js` is injected into the
  managed `workbench.html` the same way the CSS is (`bin/managed-code patch`), and on hover it
  focuses the `.editor-group-container` under the pointer. The workbench CSP is `script-src 'self'`
  (no `'unsafe-inline'`), so it's injected as an **external same-origin `<script>`**, not inline.

The pane script lives in the **shared** `workbench.html`, so it loads in every vsterm window but
**self-gates per spec**: `vsterm/layout.py` embeds an invisible zero-width marker (`FOCUS_HOVER_MARK`)
in the `window.title` of `focus_on_hover` specs, and the script no-ops unless `document.title`
carries it. A single `focus_on_hover` flag thus drives both the window helper (launch) and the pane
script (title marker).

> **Reusable on its own.** `User/vsterm-hover.js` is a self-contained ~30-line focus-follows-mouse
> component that works for **code editors too**, not just terminals. Set its `GATE = ""` (always
> on) and drop the file into any "Custom CSS and JS" loader to get pane focus-follows-mouse in an
> ordinary VS Code — no vsterm required.

Caveats: webview tabs (e.g. the Simple Browser) can't be focused this way (no inner `textarea`); the
DOM selectors are VS Code internals that may shift across versions.

## Footprint — what's shared vs per-spec

**Shared (safe):** the text config (copied from `vsterm/User` on every launch, so vsterm stays
the single source of truth), the extensions (`--extensions-dir ~/.vsterm/extensions`), and the
vsterm-managed VS Code app itself (`vendor/code`, one copy for all specs). **Not shared** (VS Code treats a user-data-dir as
single-instance, and we run specs concurrently): `globalStorage`, `workspaceStorage`,
all Chromium/V8 caches, webview state, logs. A sandbox's *precious* state is KB-scale; the
hundreds of MB are disposable caches → `make clean` / `make destroy`. Sandboxes are cheap
to recreate. (Shell history is already OS-shared via `~/.bash_history`.)

### Process lifecycle & leak cleanup

A sandbox's terminals spawn shells, and those spawn jobs — some of which `disown` or `setsid`
to outlive their pane. So *how* a window dies matters: a graceful close runs the extension's
`deactivate()` → `bin/reap-tree` (which walks the `code` process tree and kills the orphans),
but a `kill -9` or crash skips that, and a backgrounded/disowned job escapes a plain
process-group kill entirely.

To make leaks the exception rather than the rule, **`vsterm launch` anchors each instance in
its own cgroup:**  a transient `systemd --user` scope (`vsterm-<name>.scope`). A child can
`setsid`/`disown` all it likes but it **cannot leave the cgroup**, so "everything this sandbox
spawned" is exactly the scope, and tearing it down is one atomic, scoped operation that can't
touch anything else. `vsterm stop` reaps the scope after flushing state (so even `--hard` and
crash-leftovers are cleaned), and a relaunch first clears any stale scope. Where
`systemd-run`/cgroup-v2 isn't available (macOS, non-systemd Linux) launch falls back to the
plain exec + `reap-tree` path, and cleanup falls back to matching `code`'s own children by
their `--user-data-dir` tag. Each launch drops a small record under `~/.vsterm/launches/` so
stop/doctor can find what to reap. (See `vsterm/procs.py`.)

**`vsterm doctor`** is the safety net. By default it flags **stale launch records** and
**leaked process trees** (a stopped sandbox whose scope still has live processes) and `--fix`
reaps them. The opt-in **`vsterm doctor --processes`** adds the draconian whole-process-table
sweeps: orphaned `code` processes (tagged but parentless) and **zombies** (reported only —
a defunct process can't be killed, only its parent can reap it).

## Per-project process management

vsterm adopts **[process-compose](https://github.com/F1bonacc1/process-compose)** as its
per-project process manager — a single Go binary that runs a project's process set driven by a
file-based **`process-compose.yaml`**, with `depends_on` ordering, health checks, and a TUI.
`make init` installs it if missing (`bin/install-process-compose`, fetched on demand to
`~/.local/bin`; never vendored — set `PC_BINDIR`/`PC_VERSION` to override). Run `make
process-compose` to install it standalone.

Rather than running it raw in a terminal, vsterm owns process-compose as a **managed,
lifecycle-aware service** through the **`vsterm pc`** command. Per project (≈ the dir holding
`process-compose.yaml`) it runs **one detached, headless server** over a **unix socket** under
`~/.vsterm/pc/`, so:
- **no port collision:**  each project gets its own UDS (`~/.vsterm/pc/<hash(dir)>.sock`), not the
  shared TCP **8080** that `--no-server` existed only to dodge;
- **remotely controllable:**  `attach` (TUI), `down` (graceful teardown), `list`, `status` all
  reach the running stack from any terminal, unlike `--no-server`;
- **survives reloads:**  the server is detached from the window's process tree, so a Reload or
  relaunch re-attaches the live stack instead of restarting it (and the reaper won't kill it);
- **clean teardown:**  `down` is process-compose's own graceful shutdown of the supervised tree
  (it owns its children), so no orphans. `vsterm stop` runs it automatically (see below).

```text
vsterm pc up       # ensure the project's server is up (detached), then attach its TUI
vsterm pc attach   # re-attach the TUI to the already-running server
vsterm pc down     # graceful teardown + clean up the socket/sidecar
vsterm pc list     # all managed servers and whether each is live
vsterm pc status   # process list for this project's stack
```

Everything is **driven by your cwd + the file:**  `vsterm pc` walks **up** from the current
directory to the nearest `process-compose.yaml`/`.yml` and derives the server address from that
dir, so any terminal anywhere inside the project hits the same server with no port, name, or
registry to maintain. Two specs on the same project share one server. `vsterm pc up` from a dir
with no `process-compose.yaml` is a quiet no-op.

**Lifecycle is hybrid.** The detached server outlives Reload/relaunch (re-attach, no churn).
`vsterm stop <spec>` runs `pc down` for that spec's project **only if no other running spec
shares it**; `vsterm restart` = down + re-up (a fresh stack). `vsterm doctor` flags a stale
server record (sidecar present, server dead) and `--fix` clears it.

Three equivalent ways to fire `vsterm pc up` — the `automation` key is **optional**, just an
auto-trigger:

**1. Manually:**  a terminal in the project → `vsterm pc up`. Zero spec config; works in any spec.

**2. The `automation`-tab convention (zero config).** Whenever a terminal tab **named
`automation`** appears (case-insensitive, at startup or later), the `vsterm-automation` extension
runs `vsterm pc up` in it. This is one entry in the global **`vsterm.conventions`** map (tab name →
commands), shipped as a **default** in the extension's `package.json` — so it's config, applied to
every spec (the other default is **`robot` → `claude`**). Each convention runs **once per matching
tab** and **re-arms when that tab closes**; detection is purely by tab name. Override/extend it in
any workspace's settings, and re-run with **vsterm: Re-run tab conventions** (`vsterm.runConventions`).

**3. Explicit command in a named tab** via the per-spec `automation` map (the tab's `cwd` is the
spec `cwd`):

```jsonc
{ "name": "myproj", "persist": true, "cwd": "/home/matt/code/myproj",
  "automation": { "svc": ["vsterm pc up"] } }
```

## Requirements
- `code` on `PATH`.
- `python3` — for `build-specs`, `reset-state`, `seed-state`.
- `process-compose` — installed by `make init`/`make process-compose` (needs `curl`).
- `xdotool` (+ `xwininfo`) — **optional**, X11 only: used to raise an already-running spec's window
  and for the `focus_on_hover` window focus-follows-mouse. Everything else (incl. per-spec stop,
  which kills the whole separate instance cleanly) works without it.
- `systemd-run` + cgroup-v2 + a user systemd manager — **optional**, Linux only: lets launches run in
  their own cgroup so a sandbox's whole process tree is reaped as a unit (see *Process lifecycle &
  leak cleanup*). Absent it, vsterm falls back to process-tree/tag-based cleanup — nothing breaks.

## Development

vsterm is a small Python project. You shouldn't need to know the Python surface —
everything important has a `make` entrypoint:

```bash
make init     # create .venv and install vsterm (editable) + dev tools (pytest, tox)
make test     # run the smoke-test suite (pins behavior)
make tox      # run the suite in an isolated build
make logs/<name> # inspect a sandbox's VS Code logs (vsterm-logs)
VERSION=X.Y.Z make release   # see Releasing below
```

### Releasing

`VERSION=X.Y.Z make release` cuts a release in one shot. It checks the working tree is clean and
`main` is in sync with origin, runs the tests, then bumps the single source of truth
(`vsterm/__init__.py` `__version__` — surfaced everywhere: `vsterm.__version__`, `vsterm version`,
`vsterm --version`, and the wheel metadata via hatch), commits `release: vX.Y.Z`, tags `vX.Y.Z`, and
pushes. The tag triggers `.github/workflows/release.yml`, which re-verifies the tag matches
`__version__`, re-runs the suite, builds the wheel + sdist, and publishes a GitHub Release with the
artifacts attached — and `make release` **watches that run to completion** (`gh run watch`, so a CI
failure fails your release). Needs the `gh` CLI authenticated. Re-attach to an in-flight run with
`VERSION=X.Y.Z make release-watch`.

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
  output), `json5` (non-strict config), and `pydantic` (the typed Spec schema, `vsterm/spec.py`).
  The only SQL is `sqlite3` (Python stdlib).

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
