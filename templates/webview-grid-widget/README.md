# Webview Grid Widget — a VS Code extension template

A tiny, **build-free** VS Code extension skeleton that renders a themeable, draggable **N×M icon
grid** in a [Webview view](https://code.visualstudio.com/api/extension-guides/webview). Use it as a
starting point for any "panel of buttons/launchers/toggles" widget — clone the folder, rename a few
ids, swap the icons, and wire the clicks to your own commands.

It is completely self-contained: **no build step, no dependencies, no bundler**. Plain JavaScript +
one HTML/CSS/JS webview. Press <kbd>F5</kbd> and it runs.

```
┌───────────────────────────┐
│ GRID_WIDGET               ⌟│   ← draggable card (grab any corner)
│  ★¹  ♡²  ⚡³  🔔⁴          │
│  🔖⁵  ⚑⁶  ⌂⁷  ⚙⁸          │   NxM grid of icons, each with an index badge
│  🔍⁹  📷¹⁰ ☁¹¹ 🗀¹²        │   click a cell → message to the extension host
│  🚀¹³ 🌐¹⁴ 🗺¹⁵ 🪄¹⁶        │
└───────────────────────────┘
```

## Run it

1. Open this folder in VS Code.
2. Press <kbd>F5</kbd> (**Run Extension** — see `.vscode/launch.json`). A second "Extension
   Development Host" window opens with the extension loaded.
3. Click the **grid** icon in the Activity Bar to open the widget. Click a cell → a toast fires.
   Grab any corner handle to drag the card around the view.

No `npm install` needed. To package a `.vsix`, run `npx @vscode/vsce package`.

## Configure

Settings (under `gridWidget.*` — see `contributes.configuration` in `package.json`):

| Setting                | Default        | Meaning                                             |
| ---------------------- | -------------- | --------------------------------------------------- |
| `gridWidget.title`     | `"grid_widget"`| Label at the top of the card.                       |
| `gridWidget.columns`   | `4`            | Grid columns (1–12).                                |
| `gridWidget.rows`      | `4`            | Grid rows (1–12).                                   |
| `gridWidget.draggable` | `true`         | Show corner handles so the card can be moved.       |

Changes apply live — the host pushes new config into the open webview.

## How it fits together

Two sides, bridged by messages:

- **Host** (`extension.js`) — runs in the extension host (Node). Registers the
  `WebviewViewProvider`, builds the webview HTML with a strict CSP + nonce, injects the current
  config as `window.GRID_CONFIG`, and handles messages the widget posts back.
- **Webview** (`media/widget.js` + `widget.css`) — runs in the view's sandboxed document. Builds the
  grid, handles dragging, and calls `vscode.postMessage(...)` when a cell is clicked. Themed entirely
  with `--vscode-*` variables, so it matches the user's color theme.

```
 settings ──► extension.js ──(GRID_CONFIG / postMessage)──► widget.js ──► DOM grid
                    ▲                                            │
                    └──────────── cellActivated ◄───────────────┘
```

## Make it yours

- **Wire the clicks.** In `extension.js`, replace the demo `cellActivated` handler (which shows a
  toast) with real routing — `vscode.commands.executeCommand(...)`, open a file, hit an API, etc. The
  message carries `{ index, icon }`; add your own fields in `widget.js`.
- **Change the icons.** Edit the `ICONS` array in `media/widget.js`. Each entry is
  `{ name, d: [ ...SVG path `d` strings... ] }`. The bundled set is [Tabler Icons](https://tabler.io/icons)
  (MIT); paste any icon's path data to swap it.
- **Resize / relabel.** Use the settings above, or change the defaults in `readConfig()`.
- **Rename the extension.** Change `name`/`publisher`/`displayName` in `package.json`, the
  `gridWidget` container/view ids (package.json + `GridWidgetViewProvider.viewType` in
  `extension.js`), and the `gridWidget.*` config keys. Update `LICENSE` copyright.
- **Move the widget elsewhere.** It's contributed to the Activity Bar; retarget the
  `viewsContainers`/`views` block in `package.json` to the panel or an existing container.

## Using it in vsterm (or any VS Code)

This template is intentionally decoupled from vsterm core — it's a normal extension. To use it here:

- **Dev:** press <kbd>F5</kbd>, or launch with
  `code --extensionDevelopmentPath=/absolute/path/to/templates/webview-grid-widget`.
- **Install:** `npx @vscode/vsce package` → `code --install-extension webview-grid-widget-0.1.0.vsix`,
  or symlink the folder into your VS Code extensions dir.

It does not patch the workbench and does not depend on vsterm — so it runs the same in stock VS Code.

## License

MIT — see [LICENSE](./LICENSE). Bundled icon path data is derived from Tabler Icons (MIT).
