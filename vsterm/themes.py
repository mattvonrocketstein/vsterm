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

# The 16 canonical Nord swatches (nordtheme/nord, MIT) — mirrored as CSS vars in User/vsterm.css.
# Polar Night 0-3 (backgrounds), Snow Storm 4-6 (foreground text), Frost 7-10 (accents),
# Aurora 11-15 (status/diagnostics). Indexed so the theme map below reads NORD[8] etc.
NORD = {
    0: "#2e3440", 1: "#3b4252", 2: "#434c5e", 3: "#4c566a",                    # Polar Night
    4: "#d8dee9", 5: "#e5e9f0", 6: "#eceff4",                                  # Snow Storm
    7: "#8fbcbb", 8: "#88c0d0", 9: "#81a1c1", 10: "#5e81ac",                   # Frost
    11: "#bf616a", 12: "#d08770", 13: "#ebcb8b", 14: "#a3be8c", 15: "#b48ead",  # Aurora
}


def _nord_theme():
    """A FULL per-spec Nord workbench palette — not just the quadrant accents. Polar Night
    backgrounds, Snow Storm text, Frost accents, Aurora diagnostics, and a complete Nord ANSI
    terminal palette (the surface that matters most for vsterm). Still includes the four
    QUADRANT_KEYS the CSS reads, so the 2x2 quadrant tints keep working over the Nord tab base.
    Delivered via colorCustomizations (workspace-scoped), so `theme:"nord"` themes the whole
    window without touching the user's GLOBAL color theme. (Title bar is layered separately —
    see TITLEBARS / layout.spec_colors.)"""
    c = NORD
    return {
        # quadrant drivers read by User/vsterm.css (Frost) — NW / SW / NE / SE
        "charts.blue": c[8], "charts.green": c[9], "charts.purple": c[7], "charts.orange": c[10],
        # editor — Polar Night bg, Snow Storm fg
        "editor.background": c[0], "editor.foreground": c[4],
        "editor.lineHighlightBackground": c[1], "editor.selectionBackground": c[2],
        "editorCursor.foreground": c[4],
        "editorLineNumber.foreground": c[3], "editorLineNumber.activeForeground": c[4],
        "editorWhitespace.foreground": c[2],
        "editorIndentGuide.background1": c[2], "editorIndentGuide.activeBackground1": c[3],
        # tabs — let the per-quadrant CSS tint sit over a Polar Night base
        "editorGroupHeader.tabsBackground": c[0], "editorGroup.border": c[3],
        "tab.activeBackground": c[2], "tab.inactiveBackground": c[1],
        "tab.activeForeground": c[6], "tab.inactiveForeground": c[3],
        "tab.border": c[0], "tab.activeBorderTop": c[8],
        # side bar / activity bar / panel — Polar Night surfaces, Snow Storm text
        "sideBar.background": c[1], "sideBar.foreground": c[4],
        "sideBarTitle.foreground": c[6], "sideBarSectionHeader.background": c[2],
        "sideBarSectionHeader.foreground": c[6],
        "activityBar.background": c[0], "activityBar.foreground": c[6],
        "activityBar.inactiveForeground": c[3],
        "activityBarBadge.background": c[8], "activityBarBadge.foreground": c[0],
        "panel.background": c[0], "panel.border": c[3],
        "panelTitle.activeForeground": c[6], "panelTitle.inactiveForeground": c[3],
        # status bar
        "statusBar.background": c[1], "statusBar.foreground": c[4],
        "statusBar.noFolderBackground": c[1], "statusBar.debuggingBackground": c[10],
        "statusBarItem.remoteBackground": c[8], "statusBarItem.remoteForeground": c[0],
        # inputs / lists / widgets
        "input.background": c[1], "input.foreground": c[4], "input.border": c[3],
        "dropdown.background": c[1], "dropdown.foreground": c[4],
        "list.activeSelectionBackground": c[2], "list.activeSelectionForeground": c[6],
        "list.inactiveSelectionBackground": c[1], "list.hoverBackground": c[2],
        "list.highlightForeground": c[8],
        "editorWidget.background": c[1], "editorWidget.border": c[3],
        "quickInput.background": c[1], "quickInput.foreground": c[4],
        # accents — Frost
        "focusBorder": c[8], "textLink.foreground": c[8], "textLink.activeForeground": c[7],
        "button.background": c[9], "button.foreground": c[6], "button.hoverBackground": c[10],
        "progressBar.background": c[8],
        # diagnostics / git — Aurora
        "editorError.foreground": c[11], "editorWarning.foreground": c[13],
        "editorInfo.foreground": c[8], "editorHint.foreground": c[7],
        "gitDecoration.modifiedResourceForeground": c[13],
        "gitDecoration.deletedResourceForeground": c[11],
        "gitDecoration.untrackedResourceForeground": c[14],
        "gitDecoration.addedResourceForeground": c[14],
        "gitDecoration.ignoredResourceForeground": c[3],
        "gitDecoration.conflictingResourceForeground": c[12],
        "statusBarItem.errorBackground": c[11], "statusBarItem.warningBackground": c[12],
        # integrated terminal — full Nord ANSI palette
        "terminal.background": c[0], "terminal.foreground": c[4], "terminalCursor.foreground": c[4],
        "terminal.ansiBlack": c[1], "terminal.ansiBrightBlack": c[3],
        "terminal.ansiRed": c[11], "terminal.ansiBrightRed": c[11],
        "terminal.ansiGreen": c[14], "terminal.ansiBrightGreen": c[14],
        "terminal.ansiYellow": c[13], "terminal.ansiBrightYellow": c[13],
        "terminal.ansiBlue": c[9], "terminal.ansiBrightBlue": c[9],
        "terminal.ansiMagenta": c[15], "terminal.ansiBrightMagenta": c[15],
        "terminal.ansiCyan": c[7], "terminal.ansiBrightCyan": c[8],
        "terminal.ansiWhite": c[5], "terminal.ansiBrightWhite": c[6],
    }


THEMES = {
    # Nord — a FULL per-spec workbench theme (Polar Night bg, Snow Storm text, Frost accents,
    # Aurora diagnostics, full ANSI terminal); see _nord_theme(). Previously this was only the
    # four Frost quadrant accents — now `theme:"nord"` themes the entire window.
    "nord": _nord_theme(),
    # amber / matrix remain ACCENT-ONLY (just the four quadrant drivers): they recolor the 2x2
    # quadrant tints + title bar and leave the rest to your base VS Code theme. Flesh them out
    # the same way as _nord_theme() if you want them to be full themes too.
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
