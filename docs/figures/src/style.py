"""Shared look of all figures: flat rounded rectangles, exactly as in logo.svg."""
from xml.sax.saxutils import escape

TILE, EDGE, PAGE = "#1f1e1c", "#363430", "#141413"
CLAY, OCHRE, SAGE, BLUE, MAUVE, SAND, TEAL = "#d97757", "#d6a75a", "#93a979", "#7092b8", "#a98bb5", "#c2b38a", "#6aa8a0"
TEXT, MUTED, INK = "#ebe7dd", "#8f8a80", TILE          # INK: words on a colored rectangle
FONT = "Inter, 'Segoe UI', 'Helvetica Neue', Ubuntu, 'DejaVu Sans', Arial, sans-serif"

# The seven rectangles of logo.svg (its viewBox is 128 x 128): name -> x, y, width, height, radius, color
LOGO = {
    "clay": (18, 18, 54, 42, 5, CLAY),
    "ochre": (78, 18, 32, 18, 4, OCHRE),
    "sage": (78, 42, 32, 18, 4, SAGE),
    "blue": (18, 66, 24, 44, 4, BLUE),
    "mauve": (48, 66, 38, 20, 4, MAUVE),
    "sand": (48, 92, 38, 18, 4, SAND),
    "teal": (92, 66, 18, 44, 4, TEAL),
}


def num(value):
    """Short number for SVG: 12.0 -> 12, 3.14159 -> 3.14."""
    return f"{value:.2f}".rstrip("0").rstrip(".")


def rect(x, y, w, h, fill, r=8, extra="", inside=""):
    head = f'<rect x="{num(x)}" y="{num(y)}" width="{num(w)}" height="{num(h)}" rx="{num(r)}" fill="{fill}"{" " + extra if extra else ""}'
    return f"{head}>{inside}</rect>" if inside else head + "/>"


def text(x, y, words, size=18, fill=TEXT, anchor="start", weight=500, extra="", inside=""):
    return (f'<text x="{num(x)}" y="{num(y)}" font-size="{num(size)}" fill="{fill}" text-anchor="{anchor}" font-weight="{weight}"'
            f'{" " + extra if extra else ""}>{escape(words)}{inside}</text>')


def prompt(x, y, scale=1.0, extra="", cursor_inside=""):
    """The logo's `>` and cursor bar; x, y is where the top left corner of its rectangle is."""
    return (f'<g transform="translate({num(x)} {num(y)}) scale({num(scale)})"{" " + extra if extra else ""}>'
            f'<path d="M10 12l10 9-10 9" fill="none" stroke="{INK}" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>'
            f'<rect x="24" y="27" width="16" height="5" rx="2" fill="{INK}">{cursor_inside}</rect></g>')


def svg(width, height, title, desc, body, css=""):
    """A whole figure on its own dark rounded card, readable on light and dark pages."""
    css = f"<style>{css}</style>" if css else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" '
            f'aria-labelledby="t d" font-family="{FONT}"><title id="t">{escape(title)}</title><desc id="d">{escape(desc)}</desc>{css}'
            f'<rect x=".5" y=".5" width="{width - 1}" height="{height - 1}" rx="24" fill="{TILE}" stroke="{EDGE}"/>\n{body}\n</svg>\n')
