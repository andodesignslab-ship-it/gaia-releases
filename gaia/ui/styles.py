"""
Application-wide styling for GAIA.

Qt has its own stylesheet language (QSS) — a subset of CSS. This module
holds the full stylesheet as a string, plus the color palette and font
choices so non-UI code (reports, plots) can reference the same tokens.

Design direction: "field research journal." Warm paper tones, serif
display type, earth-tone accents per test. Same aesthetic as the earlier
React prototype — Qt just renders it differently.
"""

from __future__ import annotations


# -----------------------------------------------------------------------------
# Palette — single source of truth for colors
# -----------------------------------------------------------------------------

PALETTE: dict[str, str] = {
    # Surfaces
    "paper":        "#efe8d4",   # main background
    "paper_raised": "#f7f2e2",   # cards, panels
    "paper_sunk":   "#e6dec6",   # input fields, code chips

    # Text
    "ink":        "#1c1a15",
    "ink_2":      "#3d3a32",
    "ink_soft":   "#6a6758",     # muted text
    "ink_softer": "#8f8a76",     # placeholders, hints

    # Lines
    "line":        "#1c1a15",
    "line_soft":   "#c9c0a6",
    "line_softer": "#ddd5bb",

    # Earth-tone accents — one per test
    "clay":   "#a24518",
    "ochre":  "#b17c1f",
    "moss":   "#4d5f26",
    "slate":  "#3d5566",
    "rust":   "#7a2e1a",
    "forest": "#2a4a33",
    "sand":   "#8a7540",
    "bronze": "#6b4820",
    "bronze_light": "#a87c4a",

    # Semantic
    "danger": "#8a1b1b",
}


# -----------------------------------------------------------------------------
# Fonts
# -----------------------------------------------------------------------------

# Qt picks the first available family from the comma-separated list.
# We bias toward serifs/monos that ship with Windows so nothing has to
# be bundled. Users who install Fraunces/JetBrains Mono will get the
# nicer rendering automatically.
FONT_SERIF = '"Fraunces", "Cambria", "Georgia", serif'
FONT_SANS = '"Segoe UI", "Helvetica Neue", sans-serif'
FONT_MONO = '"JetBrains Mono", "Cascadia Mono", "Consolas", monospace'


# -----------------------------------------------------------------------------
# Stylesheet
# -----------------------------------------------------------------------------

# Qt Style Sheets (QSS) use CSS-like syntax but with a narrower feature
# set. Notable differences from web CSS:
#   - no cascade in the web sense; we style widget types directly
#   - no CSS variables — we substitute Python values with .format()
#   - selectors use widget class names (QPushButton, QLineEdit, etc.)
#   - custom properties via objectName (#name) or dynamic properties ([key="val"])
#
# We keep all styles in one string so it can be applied once to the
# QApplication and cascade to every widget.

def build_stylesheet() -> str:
    """Return the full QSS stylesheet with palette values substituted."""
    p = PALETTE
    return f"""
    /* ------------------------------------------------------------------ */
    /* Base                                                                */
    /* ------------------------------------------------------------------ */
    QWidget {{
        background-color: {p["paper"]};
        color: {p["ink"]};
        font-family: {FONT_SANS};
        font-size: 13px;
    }}

    QMainWindow {{
        background-color: {p["paper"]};
    }}

    /* ------------------------------------------------------------------ */
    /* Header                                                              */
    /* ------------------------------------------------------------------ */
    #header {{
        background-color: {p["paper"]};
        border-bottom: 1px solid {p["line"]};
    }}

    #wordmark {{
        font-family: {FONT_SERIF};
        font-size: 22px;
        font-weight: 500;
        letter-spacing: 4px;
        color: {p["ink"]};
    }}

    #tagline {{
        font-family: {FONT_MONO};
        font-size: 9px;
        letter-spacing: 1px;
        color: {p["ink_soft"]};
    }}

    #metaKey {{
        font-family: {FONT_MONO};
        font-size: 9px;
        letter-spacing: 1px;
        color: {p["ink_softer"]};
    }}

    #metaVal {{
        font-family: {FONT_MONO};
        font-size: 10px;
        color: {p["ink"]};
    }}

    /* ------------------------------------------------------------------ */
    /* Typography helpers                                                  */
    /* ------------------------------------------------------------------ */
    #eyebrow {{
        font-family: {FONT_MONO};
        font-size: 10px;
        letter-spacing: 2px;
        color: {p["clay"]};
    }}

    #display {{
        font-family: {FONT_SERIF};
        font-size: 56px;
        font-weight: 400;
        color: {p["ink"]};
    }}

    #lede {{
        font-family: {FONT_SERIF};
        font-size: 15px;
        font-style: italic;
        color: {p["ink_soft"]};
    }}

    #sectionTitle {{
        font-family: {FONT_SERIF};
        font-size: 22px;
        font-weight: 400;
        color: {p["ink"]};
    }}

    /* ------------------------------------------------------------------ */
    /* Buttons                                                             */
    /* ------------------------------------------------------------------ */
    QPushButton {{
        background-color: {p["ink"]};
        color: {p["paper"]};
        border: 1px solid {p["ink"]};
        padding: 8px 18px;
        font-family: {FONT_SANS};
        font-size: 13px;
        font-weight: 500;
    }}

    QPushButton:hover {{
        background-color: {p["clay"]};
        border-color: {p["clay"]};
    }}

    QPushButton:disabled {{
        background-color: {p["paper_sunk"]};
        color: {p["ink_softer"]};
        border-color: {p["line_soft"]};
    }}

    /* Secondary button — set objectName("secondary") in code */
    QPushButton#secondary {{
        background-color: transparent;
        color: {p["ink"]};
        border: 1px solid {p["line"]};
    }}

    QPushButton#secondary:hover {{
        background-color: {p["ink"]};
        color: {p["paper"]};
    }}

    /* Ghost / link-style — set objectName("ghost") */
    QPushButton#ghost {{
        background-color: transparent;
        color: {p["ink_soft"]};
        border: 0;
        padding: 4px 8px;
        font-size: 11px;
    }}

    QPushButton#ghost:hover {{
        color: {p["clay"]};
    }}

    /* ------------------------------------------------------------------ */
    /* Inputs                                                              */
    /* ------------------------------------------------------------------ */
    QLineEdit, QDateEdit, QSpinBox, QDoubleSpinBox, QComboBox, QTextEdit {{
        background-color: {p["paper_raised"]};
        border: 1px solid {p["line_soft"]};
        padding: 8px 12px;
        min-height: 22px;
        color: {p["ink"]};
        selection-background-color: {p["clay"]};
        selection-color: {p["paper"]};
    }}

    QLineEdit:focus, QDateEdit:focus, QSpinBox:focus,
    QDoubleSpinBox:focus, QComboBox:focus, QTextEdit:focus {{
        border-color: {p["ink"]};
    }}

    QLineEdit[placeholderText] {{
        color: {p["ink_softer"]};
    }}

    /* ------------------------------------------------------------------ */
    /* Project cards (in the registry list)                                */
    /* ------------------------------------------------------------------ */
    #projectCard {{
        background-color: {p["paper_raised"]};
        border: 1px solid {p["line"]};
    }}

    #projectCard:hover {{
        border: 2px solid {p["clay"]};
    }}

    #projectCode {{
        font-family: {FONT_MONO};
        font-size: 10px;
        letter-spacing: 1px;
        color: {p["ink_soft"]};
        background-color: {p["paper_sunk"]};
        border: 1px solid {p["line_soft"]};
        padding: 2px 8px;
    }}

    #projectTitle {{
        font-family: {FONT_SERIF};
        font-size: 20px;
        font-weight: 400;
        color: {p["ink"]};
    }}

    #projectMeta {{
        font-family: {FONT_SANS};
        font-size: 12px;
        color: {p["ink_2"]};
    }}

    #statusDot {{
        font-family: {FONT_MONO};
        font-size: 9px;
        letter-spacing: 1px;
        color: {p["moss"]};
    }}

    /* ------------------------------------------------------------------ */
    /* Empty state                                                         */
    /* ------------------------------------------------------------------ */
    #emptyTitle {{
        font-family: {FONT_SERIF};
        font-size: 28px;
        color: {p["ink"]};
    }}

    #emptyLede {{
        font-family: {FONT_SERIF};
        font-size: 15px;
        font-style: italic;
        color: {p["ink_soft"]};
    }}

    /* ------------------------------------------------------------------ */
    /* Scrollbars — keep them unobtrusive                                  */
    /* ------------------------------------------------------------------ */
    QScrollBar:vertical {{
        background: {p["paper"]};
        width: 10px;
        margin: 0;
    }}

    QScrollBar::handle:vertical {{
        background: {p["line_soft"]};
        min-height: 24px;
    }}

    QScrollBar::handle:vertical:hover {{
        background: {p["ink_soft"]};
    }}

    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0;
    }}

    /* ------------------------------------------------------------------ */
    /* License dialog                                                       */
    /* ------------------------------------------------------------------ */





    QPushButton#primaryBtn {{
        background-color: {p["ink"]};
        color: {p["paper"]};
        border: 1px solid {p["ink"]};
        padding: 8px 18px;
        font-size: 13px;
        font-weight: 500;
    }}

    QPushButton#primaryBtn:hover {{
        background-color: {p["clay"]};
        border-color: {p["clay"]};
    }}

    QPushButton#primaryBtn:disabled {{
        background-color: {p["paper_sunk"]};
        color: {p["ink_softer"]};
        border-color: {p["line_soft"]};
    }}

    QPushButton#secondaryBtn {{
        background-color: transparent;
        color: {p["ink"]};
        border: 1px solid {p["line"]};
        padding: 8px 18px;
        font-size: 13px;
        font-weight: 500;
    }}

    QPushButton#secondaryBtn:hover {{
        background-color: {p["ink"]};
        color: {p["paper"]};
    }}

    /* License status badge in header */


    """