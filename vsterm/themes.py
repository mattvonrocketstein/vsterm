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


# Matrix (digital-rain) palette. Core is the canonical "Matrix Code Green" scheme — Vampire Black,
# Dark Green, Islam Green, Erin (the falling-glyph gradient; schemecolor.com/matrix-code-green) —
# fleshed out with the-matrix.nvim's wider set (foreground, comment, string-yellow, error red, and
# lighter greens). github.com/luisiacc/the-matrix.nvim
MATRIX = {
    "bg": "#0D0208",       # canonical Vampire Black — editor void
    "bg_dark": "#050505",  # nvim background_dark — sidebar/panels
    "highlight": "#232323",  # nvim highlight — line/hover
    "deep": "#003B00",     # canonical Dark Green — selection/borders/tab-active
    "mid": "#008F11",      # canonical Islam Green — buttons/badges
    "pure": "#00ff00",     # nvim green
    "erin": "#00FF41",     # canonical Erin (bright leading glyph) — primary accent/cursor
    "light": "#56ff56",    # nvim green05
    "lighter": "#93ff93",  # nvim green0 — brightest text
    "fg": "#c0ffc0",       # nvim foreground — body text
    "comment": "#6e8c6e",  # nvim comment — inactive/muted text
    "gray": "#545854",     # nvim gray3 — line numbers/inactive icons
    "yellow": "#dae900",   # nvim string — warnings / modified
    "red": "#ff0000",      # nvim error
}


def _matrix_theme():
    """A FULL Matrix workbench theme: black void background, green-gradient accents, soft-green
    text, and a green-dominant ANSI terminal. Same shape as _nord_theme(); keeps the four
    QUADRANT_KEYS (four green shades) the CSS reads. Palette sourced in MATRIX above."""
    c = MATRIX
    return {
        # quadrant drivers (Frost slot names, four green shades) NW / SW / NE / SE
        "charts.blue": c["erin"], "charts.green": c["pure"],
        "charts.purple": c["light"], "charts.orange": c["mid"],
        # editor — black void, soft-green text, bright-green cursor
        "editor.background": c["bg"], "editor.foreground": c["fg"],
        "editor.lineHighlightBackground": c["highlight"], "editor.selectionBackground": c["deep"],
        "editorCursor.foreground": c["erin"],
        "editorLineNumber.foreground": c["gray"], "editorLineNumber.activeForeground": c["mid"],
        "editorWhitespace.foreground": c["deep"],
        "editorIndentGuide.background1": c["deep"], "editorIndentGuide.activeBackground1": c["mid"],
        # tabs — green gradient over the void
        "editorGroupHeader.tabsBackground": c["bg"], "editorGroup.border": c["deep"],
        "tab.activeBackground": c["deep"], "tab.inactiveBackground": c["bg_dark"],
        "tab.activeForeground": c["lighter"], "tab.inactiveForeground": c["comment"],
        "tab.border": c["bg"], "tab.activeBorderTop": c["erin"],
        # side bar / activity bar / panel
        "sideBar.background": c["bg_dark"], "sideBar.foreground": c["fg"],
        "sideBarTitle.foreground": c["lighter"], "sideBarSectionHeader.background": c["deep"],
        "sideBarSectionHeader.foreground": c["lighter"],
        "activityBar.background": c["bg"], "activityBar.foreground": c["erin"],
        "activityBar.inactiveForeground": c["gray"],
        "activityBarBadge.background": c["mid"], "activityBarBadge.foreground": c["bg"],
        "panel.background": c["bg"], "panel.border": c["deep"],
        "panelTitle.activeForeground": c["lighter"], "panelTitle.inactiveForeground": c["comment"],
        # status bar
        "statusBar.background": c["deep"], "statusBar.foreground": c["fg"],
        "statusBar.noFolderBackground": c["deep"], "statusBar.debuggingBackground": c["mid"],
        "statusBarItem.remoteBackground": c["mid"], "statusBarItem.remoteForeground": c["bg"],
        # inputs / lists / widgets
        "input.background": c["bg_dark"], "input.foreground": c["fg"], "input.border": c["deep"],
        "dropdown.background": c["bg_dark"], "dropdown.foreground": c["fg"],
        "list.activeSelectionBackground": c["deep"], "list.activeSelectionForeground": c["lighter"],
        "list.inactiveSelectionBackground": c["bg_dark"], "list.hoverBackground": c["highlight"],
        "list.highlightForeground": c["erin"],
        "editorWidget.background": c["bg_dark"], "editorWidget.border": c["deep"],
        "quickInput.background": c["bg_dark"], "quickInput.foreground": c["fg"],
        # accents — green gradient
        "focusBorder": c["erin"], "textLink.foreground": c["erin"], "textLink.activeForeground": c["light"],
        "button.background": c["mid"], "button.foreground": c["bg"], "button.hoverBackground": c["pure"],
        "progressBar.background": c["erin"],
        # diagnostics / git
        "editorError.foreground": c["red"], "editorWarning.foreground": c["yellow"],
        "editorInfo.foreground": c["erin"], "editorHint.foreground": c["mid"],
        "gitDecoration.modifiedResourceForeground": c["yellow"],
        "gitDecoration.deletedResourceForeground": c["red"],
        "gitDecoration.untrackedResourceForeground": c["light"],
        "gitDecoration.addedResourceForeground": c["pure"],
        "gitDecoration.ignoredResourceForeground": c["gray"],
        "gitDecoration.conflictingResourceForeground": c["yellow"],
        "statusBarItem.errorBackground": c["red"], "statusBarItem.warningBackground": c["yellow"],
        # integrated terminal — green-dominant ANSI
        "terminal.background": c["bg"], "terminal.foreground": c["fg"], "terminalCursor.foreground": c["erin"],
        "terminal.ansiBlack": c["bg_dark"], "terminal.ansiBrightBlack": c["gray"],
        "terminal.ansiRed": c["red"], "terminal.ansiBrightRed": c["red"],
        "terminal.ansiGreen": c["pure"], "terminal.ansiBrightGreen": c["erin"],
        "terminal.ansiYellow": c["yellow"], "terminal.ansiBrightYellow": c["yellow"],
        "terminal.ansiBlue": c["mid"], "terminal.ansiBrightBlue": c["light"],
        "terminal.ansiMagenta": c["light"], "terminal.ansiBrightMagenta": c["lighter"],
        "terminal.ansiCyan": c["erin"], "terminal.ansiBrightCyan": c["light"],
        "terminal.ansiWhite": c["fg"], "terminal.ansiBrightWhite": c["lighter"],
    }


# Dracula — the canonical upstream palette, verbatim (draculatheme.com / the Dracula spec,
# spec.draculatheme.com; MIT). The 11 core swatches plus the official terminal palette's BRIGHT
# ANSI variants and the #21222c darker surface the official VS Code theme uses for panels/black.
# We embed the palette (the reusable upstream artifact) and apply only vsterm's theme shape below.
DRACULA = {
    "bg": "#282a36",       # Background
    "current": "#44475a",  # Current Line / Selection
    "fg": "#f8f8f2",       # Foreground
    "comment": "#6272a4",  # Comment (also the bright-black ANSI)
    "cyan": "#8be9fd",
    "green": "#50fa7b",
    "orange": "#ffb86c",
    "pink": "#ff79c6",
    "purple": "#bd93f9",
    "red": "#ff5555",
    "yellow": "#f1fa8c",
    "bg_dark": "#21222c",  # darker surface / ANSI black
    # official Dracula terminal BRIGHT variants
    "bright_red": "#ff6e6e", "bright_green": "#69ff94", "bright_yellow": "#ffffa5",
    "bright_blue": "#d6acff", "bright_magenta": "#ff92df", "bright_cyan": "#a4ffff",
    "bright_white": "#ffffff",
}


def _dracula_theme():
    """A FULL Dracula workbench theme: the canonical #282a36 background, soft-white text, Dracula's
    signature cool accents (cyan/pink/purple), and its official ANSI terminal mapping (blue->purple,
    magenta->pink, with the canonical bright variants). Same shape as _nord_theme(); keeps the four
    QUADRANT_KEYS the CSS reads. All colors come from the DRACULA palette above."""
    c = DRACULA
    return {
        # quadrant drivers (NW / SW / NE / SE). Dracula reads as purple/pink/cyan on dark, so we
        # use those + the muted comment blue — NOT green/orange, which tint to green/brown over the
        # dark base and read off-brand. (green/orange still drive the ANSI terminal palette below.)
        "charts.blue": c["cyan"], "charts.green": c["pink"],
        "charts.purple": c["purple"], "charts.orange": c["comment"],
        # editor
        "editor.background": c["bg"], "editor.foreground": c["fg"],
        "editor.lineHighlightBackground": c["current"], "editor.selectionBackground": c["current"],
        "editorCursor.foreground": c["fg"],
        "editorLineNumber.foreground": c["comment"], "editorLineNumber.activeForeground": c["fg"],
        "editorWhitespace.foreground": c["current"],
        "editorIndentGuide.background1": c["current"], "editorIndentGuide.activeBackground1": c["comment"],
        # tabs
        "editorGroupHeader.tabsBackground": c["bg"], "editorGroup.border": c["bg_dark"],
        "tab.activeBackground": c["current"], "tab.inactiveBackground": c["bg_dark"],
        "tab.activeForeground": c["fg"], "tab.inactiveForeground": c["comment"],
        "tab.border": c["bg"], "tab.activeBorderTop": c["pink"],
        # side bar / activity bar / panel
        "sideBar.background": c["bg_dark"], "sideBar.foreground": c["fg"],
        "sideBarTitle.foreground": c["fg"], "sideBarSectionHeader.background": c["current"],
        "sideBarSectionHeader.foreground": c["fg"],
        "activityBar.background": c["bg"], "activityBar.foreground": c["purple"],
        "activityBar.inactiveForeground": c["comment"],
        "activityBarBadge.background": c["pink"], "activityBarBadge.foreground": c["bg"],
        "panel.background": c["bg"], "panel.border": c["comment"],
        "panelTitle.activeForeground": c["fg"], "panelTitle.inactiveForeground": c["comment"],
        # status bar
        "statusBar.background": c["bg_dark"], "statusBar.foreground": c["fg"],
        "statusBar.noFolderBackground": c["bg_dark"], "statusBar.debuggingBackground": c["red"],
        "statusBarItem.remoteBackground": c["purple"], "statusBarItem.remoteForeground": c["bg"],
        # inputs / lists / widgets
        "input.background": c["bg_dark"], "input.foreground": c["fg"], "input.border": c["comment"],
        "dropdown.background": c["bg_dark"], "dropdown.foreground": c["fg"],
        "list.activeSelectionBackground": c["current"], "list.activeSelectionForeground": c["fg"],
        "list.inactiveSelectionBackground": c["bg_dark"], "list.hoverBackground": c["current"],
        "list.highlightForeground": c["cyan"],
        "editorWidget.background": c["bg_dark"], "editorWidget.border": c["comment"],
        "quickInput.background": c["bg_dark"], "quickInput.foreground": c["fg"],
        # accents
        "focusBorder": c["purple"], "textLink.foreground": c["cyan"], "textLink.activeForeground": c["green"],
        "button.background": c["purple"], "button.foreground": c["bg"], "button.hoverBackground": c["pink"],
        "progressBar.background": c["pink"],
        # diagnostics / git
        "editorError.foreground": c["red"], "editorWarning.foreground": c["yellow"],
        "editorInfo.foreground": c["cyan"], "editorHint.foreground": c["green"],
        "gitDecoration.modifiedResourceForeground": c["yellow"],
        "gitDecoration.deletedResourceForeground": c["red"],
        "gitDecoration.untrackedResourceForeground": c["green"],
        "gitDecoration.addedResourceForeground": c["green"],
        "gitDecoration.ignoredResourceForeground": c["comment"],
        "gitDecoration.conflictingResourceForeground": c["orange"],
        "statusBarItem.errorBackground": c["red"], "statusBarItem.warningBackground": c["orange"],
        # integrated terminal — Dracula's official ANSI mapping (blue->purple, magenta->pink)
        "terminal.background": c["bg"], "terminal.foreground": c["fg"], "terminalCursor.foreground": c["fg"],
        "terminal.ansiBlack": c["bg_dark"], "terminal.ansiBrightBlack": c["comment"],
        "terminal.ansiRed": c["red"], "terminal.ansiBrightRed": c["bright_red"],
        "terminal.ansiGreen": c["green"], "terminal.ansiBrightGreen": c["bright_green"],
        "terminal.ansiYellow": c["yellow"], "terminal.ansiBrightYellow": c["bright_yellow"],
        "terminal.ansiBlue": c["purple"], "terminal.ansiBrightBlue": c["bright_blue"],
        "terminal.ansiMagenta": c["pink"], "terminal.ansiBrightMagenta": c["bright_magenta"],
        "terminal.ansiCyan": c["cyan"], "terminal.ansiBrightCyan": c["bright_cyan"],
        "terminal.ansiWhite": c["fg"], "terminal.ansiBrightWhite": c["bright_white"],
    }


# Tokyo Night — the canonical upstream palette, verbatim (folke/tokyonight.nvim, the `night` style;
# MIT). Deep blue-black ground with blue/purple/cyan/teal accents. We embed the palette (the reusable
# upstream artifact) and apply only vsterm's theme shape below.
TOKYONIGHT = {
    "bg": "#1a1b26",            # editor background (night)
    "bg_dark": "#16161e",       # sidebar/panels/status
    "bg_highlight": "#292e42",  # line/hover/active-tab
    "fg": "#c0caf5",            # body text
    "fg_dark": "#a9b1d6",       # dimmer text / terminal default
    "fg_gutter": "#3b4261",     # gutter / borders / selection
    "comment": "#565f89",       # inactive/muted text
    "dark3": "#545c7e",
    "black": "#15161e",         # terminal ANSI black
    "term_black": "#414868",    # terminal bright-black
    "blue": "#7aa2f7", "cyan": "#7dcfff", "teal": "#73daca", "blue1": "#2ac3de",
    "magenta": "#bb9af7", "purple": "#9d7cd8",
    "green": "#9ece6a", "yellow": "#e0af68", "orange": "#ff9e64",
    "red": "#f7768e", "red1": "#db4b4b",
}


def _tokyonight_theme():
    """A FULL Tokyo Night workbench theme: the canonical deep blue-black ground, soft text, and its
    cool blue/purple/cyan/teal accents (which also drive the quadrants — its warm green/orange would
    tint green/brown, so they stay in the ANSI terminal only). Same shape as _nord_theme(); all colors
    come from the TOKYONIGHT palette above."""
    c = TOKYONIGHT
    return {
        # quadrant drivers (NW / SW / NE / SE) — Tokyo Night's cool signature accents
        "charts.blue": c["blue"], "charts.green": c["teal"],
        "charts.purple": c["magenta"], "charts.orange": c["cyan"],
        # editor
        "editor.background": c["bg"], "editor.foreground": c["fg"],
        "editor.lineHighlightBackground": c["bg_highlight"], "editor.selectionBackground": c["fg_gutter"],
        "editorCursor.foreground": c["fg"],
        "editorLineNumber.foreground": c["fg_gutter"], "editorLineNumber.activeForeground": c["fg_dark"],
        "editorWhitespace.foreground": c["fg_gutter"],
        "editorIndentGuide.background1": c["fg_gutter"], "editorIndentGuide.activeBackground1": c["dark3"],
        # tabs
        "editorGroupHeader.tabsBackground": c["bg"], "editorGroup.border": c["bg_dark"],
        "tab.activeBackground": c["bg_highlight"], "tab.inactiveBackground": c["bg_dark"],
        "tab.activeForeground": c["fg"], "tab.inactiveForeground": c["comment"],
        "tab.border": c["bg"], "tab.activeBorderTop": c["blue"],
        # side bar / activity bar / panel
        "sideBar.background": c["bg_dark"], "sideBar.foreground": c["fg_dark"],
        "sideBarTitle.foreground": c["fg"], "sideBarSectionHeader.background": c["bg_highlight"],
        "sideBarSectionHeader.foreground": c["fg"],
        "activityBar.background": c["bg"], "activityBar.foreground": c["blue"],
        "activityBar.inactiveForeground": c["comment"],
        "activityBarBadge.background": c["blue"], "activityBarBadge.foreground": c["bg"],
        "panel.background": c["bg"], "panel.border": c["bg_highlight"],
        "panelTitle.activeForeground": c["fg"], "panelTitle.inactiveForeground": c["comment"],
        # status bar
        "statusBar.background": c["bg_dark"], "statusBar.foreground": c["fg_dark"],
        "statusBar.noFolderBackground": c["bg_dark"], "statusBar.debuggingBackground": c["red"],
        "statusBarItem.remoteBackground": c["blue"], "statusBarItem.remoteForeground": c["bg"],
        # inputs / lists / widgets
        "input.background": c["bg_dark"], "input.foreground": c["fg"], "input.border": c["fg_gutter"],
        "dropdown.background": c["bg_dark"], "dropdown.foreground": c["fg"],
        "list.activeSelectionBackground": c["bg_highlight"], "list.activeSelectionForeground": c["fg"],
        "list.inactiveSelectionBackground": c["bg_dark"], "list.hoverBackground": c["bg_highlight"],
        "list.highlightForeground": c["blue"],
        "editorWidget.background": c["bg_dark"], "editorWidget.border": c["fg_gutter"],
        "quickInput.background": c["bg_dark"], "quickInput.foreground": c["fg"],
        # accents
        "focusBorder": c["blue"], "textLink.foreground": c["blue"], "textLink.activeForeground": c["cyan"],
        "button.background": c["blue"], "button.foreground": c["bg"], "button.hoverBackground": c["blue1"],
        "progressBar.background": c["blue"],
        # diagnostics / git
        "editorError.foreground": c["red"], "editorWarning.foreground": c["yellow"],
        "editorInfo.foreground": c["blue"], "editorHint.foreground": c["teal"],
        "gitDecoration.modifiedResourceForeground": c["yellow"],
        "gitDecoration.deletedResourceForeground": c["red"],
        "gitDecoration.untrackedResourceForeground": c["green"],
        "gitDecoration.addedResourceForeground": c["green"],
        "gitDecoration.ignoredResourceForeground": c["comment"],
        "gitDecoration.conflictingResourceForeground": c["orange"],
        "statusBarItem.errorBackground": c["red"], "statusBarItem.warningBackground": c["orange"],
        # integrated terminal — canonical Tokyo Night ANSI palette
        "terminal.background": c["bg"], "terminal.foreground": c["fg_dark"], "terminalCursor.foreground": c["fg"],
        "terminal.ansiBlack": c["black"], "terminal.ansiBrightBlack": c["term_black"],
        "terminal.ansiRed": c["red"], "terminal.ansiBrightRed": c["red"],
        "terminal.ansiGreen": c["green"], "terminal.ansiBrightGreen": c["green"],
        "terminal.ansiYellow": c["yellow"], "terminal.ansiBrightYellow": c["yellow"],
        "terminal.ansiBlue": c["blue"], "terminal.ansiBrightBlue": c["blue"],
        "terminal.ansiMagenta": c["magenta"], "terminal.ansiBrightMagenta": c["magenta"],
        "terminal.ansiCyan": c["cyan"], "terminal.ansiBrightCyan": c["cyan"],
        "terminal.ansiWhite": c["fg_dark"], "terminal.ansiBrightWhite": c["fg"],
    }


THEMES = {
    # Nord — a FULL per-spec workbench theme (Polar Night bg, Snow Storm text, Frost accents,
    # Aurora diagnostics, full ANSI terminal); see _nord_theme(). Previously this was only the
    # four Frost quadrant accents — now `theme:"nord"` themes the entire window.
    "nord": _nord_theme(),
    # Matrix — a FULL theme too: the canonical digital-rain green scheme; see _matrix_theme().
    "matrix": _matrix_theme(),
    # Dracula — a FULL theme: the canonical upstream palette (draculatheme.com); see _dracula_theme().
    "dracula": _dracula_theme(),
    # Tokyo Night — a FULL theme: the canonical upstream palette (tokyonight.nvim); see _tokyonight_theme().
    "tokyo-night": _tokyonight_theme(),
    # amber stays ACCENT-ONLY (just the four quadrant drivers): it recolors the 2x2 quadrant tints
    # + title bar and leaves the rest to your base VS Code theme. Flesh it out like _nord_theme()
    # / _matrix_theme() to make it a full theme too.
    "amber": {
        "charts.blue": "#ffb000",
        "charts.green": "#ffc233",
        "charts.purple": "#cc8800",
        "charts.orange": "#ff7b00",
    },
}


# Title-bar (background, foreground) per theme — applied when a spec gives a `theme` but no
# explicit `color`. Precedence: explicit spec `color` > theme title bar > the default teal.
TITLEBARS = {
    "nord": ("#2e3440", "#88c0d0"),    # Polar Night bg, Frost-cyan text
    "amber": ("#1a1200", "#ffb000"),   # near-black bg, amber text
    "matrix": ("#0D0208", "#00FF41"),  # canonical Vampire Black bg, Erin matrix-green text
    "dracula": ("#282a36", "#bd93f9"),  # Dracula background bg, signature purple text
    "tokyo-night": ("#1a1b26", "#7aa2f7"),  # Tokyo Night deep blue-black bg, signature blue text
}

# Friendly aliases -> canonical theme name (so `theme: "nordic"` and `theme: "nord"` both work).
ALIASES = {"nordic": "nord", "green": "matrix", "tokyonight": "tokyo-night", "tokyo": "tokyo-night"}


def theme_names():
    return sorted(THEMES)


def theme_customizations(name):
    """The colorCustomizations dict for a named theme (alias-aware); {} for None/unknown
    (in which case the CSS falls back to its default Nord-Frost hues)."""
    return dict(THEMES.get(ALIASES.get(name, name) or "", {}))


def theme_titlebar(name):
    """(background, foreground) title-bar colors for a named theme, or None if none/unknown."""
    return TITLEBARS.get(ALIASES.get(name, name)) if name else None
