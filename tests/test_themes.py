"""vsterm.themes — the Dracula theme: canonical upstream palette + vsterm's theme shape."""
from vsterm import themes


def test_dracula_is_registered_and_full():
    assert "dracula" in themes.theme_names()
    t = themes.theme_customizations("dracula")
    for k in themes.QUADRANT_KEYS:  # all four quadrant drivers present -> quadrant tints re-color
        assert k in t
    # canonical Dracula palette, verbatim
    assert t["editor.background"] == "#282a36" and t["terminal.background"] == "#282a36"
    assert t["terminal.ansiGreen"] == "#50fa7b"      # green
    assert t["terminal.ansiBlue"] == "#bd93f9"        # Dracula maps blue -> purple
    assert t["terminal.ansiMagenta"] == "#ff79c6"     # ...and magenta -> pink
    assert t["terminal.ansiBrightCyan"] == "#a4ffff"  # official bright variant
    assert len(t) > 40  # a FULL workbench theme (like nord/matrix), not accent-only


def test_dracula_titlebar():
    assert themes.theme_titlebar("dracula") == ("#282a36", "#bd93f9")


def test_dracula_quadrant_drivers_are_four_distinct_accents():
    t = themes.theme_customizations("dracula")
    assert len({t[k] for k in themes.QUADRANT_KEYS}) == 4


def test_tokyonight_is_registered_full_and_aliased():
    assert "tokyo-night" in themes.theme_names()
    for alias in ("tokyonight", "tokyo"):  # alias-aware lookup
        assert themes.theme_customizations(alias) == themes.theme_customizations("tokyo-night")
    t = themes.theme_customizations("tokyo-night")
    for k in themes.QUADRANT_KEYS:
        assert k in t
    assert t["editor.background"] == "#1a1b26" and t["terminal.background"] == "#1a1b26"  # canonical night
    assert t["terminal.ansiBlue"] == "#7aa2f7" and t["terminal.ansiMagenta"] == "#bb9af7"
    assert len(t) > 40  # full workbench theme
    assert len({t[k] for k in themes.QUADRANT_KEYS}) == 4  # four distinct cool accents


def test_tokyonight_titlebar():
    assert themes.theme_titlebar("tokyo-night") == ("#1a1b26", "#7aa2f7")
    assert themes.theme_titlebar("tokyonight") == ("#1a1b26", "#7aa2f7")  # alias
