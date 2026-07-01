# Icons

The `*-light.svg` / `*-dark.svg` pairs here are [Tabler Icons](https://tabler.io/icons)
(© Paweł Kuna, MIT License — https://github.com/tabler/tabler-icons/blob/main/LICENSE),
fetched as the `outline` set and split into light/dark stroke variants so VS Code can theme
them (a file-URI SVG isn't recolored like a built-in codicon). The extension falls back to a
codicon when a named SVG isn't present (see `icon()` in ../../extension.js), so you can add or
replace any `<name>-{light,dark}.svg` here without code changes.
