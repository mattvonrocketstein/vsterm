"""Per-spec color themes — threaded into a spec's workspace settings as colorCustomizations.

Theming via User/vsterm.css is GLOBAL (one managed workbench.html shared by every spec). The
per-spec lever is the settings API: `workbench.colorCustomizations` is workspace-scoped, so it
rides in each generated .code-workspace and themes that window alone.

The editor-group QUADRANT backgrounds have no color API and must be CSS — which is global. To make
them per-spec too, the global CSS reads four "driver" theme-colors (--vscode-charts-blue/green/
purple/orange, mapped NW/SW/NE/SE) and each theme sets those four via colorCustomizations. charts.*
are real, always-present theme colors that nothing in a terminal-only window renders, so they're
safe to repurpose as quadrant drivers. A spec with no `theme` sets none of them and the CSS falls
back to its hardcoded Nord-Frost defaults — i.e. the current global look is the unthemed default.

Add a theme: drop a name -> colorCustomizations dict into THEMES. `theme: "<name>"` on a spec then
applies it. Keep the four QUADRANT_KEYS so the quadrants re-tint; add any other theme colors freely.
"""

# The four colorCustomizations slots the quadrant CSS reads (see User/vsterm.css), NW/SW/NE/SE.
QUADRANT_KEYS = ("charts.blue", "charts.green", "charts.purple", "charts.orange")

THEMES = {
    # Nord Frost — the same four hues the global CSS ships as defaults, made explicit so a spec
    # can opt in by name. (Applying it is visually identical to the unthemed default by design.)
    "nord": {
        "charts.blue": "#88c0d0",    # NW — Frost cyan (nord8)
        "charts.green": "#81a1c1",   # SW — Frost blue (nord9)
        "charts.purple": "#8fbcbb",  # NE — Frost teal (nord7)
        "charts.orange": "#5e81ac",  # SE — Frost deep blue (nord10)
    },
    # An oldschool amber-CRT palette — proof that the theme is a real per-spec parameter: set
    # `theme: "amber"` on a spec and its quadrants visibly differ from the Nord default.
    "amber": {
        "charts.blue": "#ffb000",
        "charts.green": "#ffc233",
        "charts.purple": "#cc8800",
        "charts.orange": "#ff7b00",
    },
    # Green phosphor terminal.
    "matrix": {
        "charts.blue": "#33ff33",
        "charts.green": "#9aff33",
        "charts.purple": "#33ffaa",
        "charts.orange": "#00cc44",
    },
}


# Title-bar (background, foreground) per theme — applied when a spec gives a `theme` but no
# explicit `color`. Precedence: explicit spec `color` > theme title bar > the default teal.
TITLEBARS = {
    "nord": ("#2e3440", "#88c0d0"),    # Polar Night bg, Frost-cyan text
    "amber": ("#1a1200", "#ffb000"),   # near-black bg, amber text
    "matrix": ("#04140a", "#33ff33"),  # near-black bg, phosphor-green text
}

# Friendly aliases -> canonical theme name (so `theme: "nordic"` and `theme: "nord"` both work).
ALIASES = {"nordic": "nord", "green": "matrix"}


def theme_names():
    return sorted(THEMES)


def theme_customizations(name):
    """The colorCustomizations dict for a named theme (alias-aware); {} for None/unknown
    (in which case the CSS falls back to its default Nord-Frost hues)."""
    return dict(THEMES.get(ALIASES.get(name, name) or "", {}))


def theme_titlebar(name):
    """(background, foreground) title-bar colors for a named theme, or None if none/unknown."""
    return TITLEBARS.get(ALIASES.get(name, name)) if name else None
