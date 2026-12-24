"""layouts.svg: the built-in layouts as small logo-style tiles, read from the real layout files."""
from pathlib import Path

from style import BLUE, CLAY, EDGE, MAUVE, MUTED, OCHRE, PAGE, SAGE, SAND, TEAL, TEXT, num, prompt, rect, svg, text

WIDTH, HEIGHT = 1200, 340
TILE_W, TILE_H, TILE_Y, STEP, LEFT = 204, 164, 49, 229, 40     # five tiles in one row
PAD, GAP = 11, 5
LOOP, TURN, MOVE = 15, 3, 1.1      # seconds: whole loop, one tile's turn, one way of its movement
EASE = ".45 0 .2 1"

LEADS = {1: OCHRE, 2: SAGE, 3: BLUE}
WORKERS = {1: MAUVE, 2: SAND, 3: TEAL}

# file (None: the plain grid, which needs no file), name, line below, how far the main divider moves in percent
TILES = [
    (None, "Grid", "Any size up to 6 × 6", 9),
    ("orchestrator", "Orchestrator", "Planner, 3 workers", 13),
    ("super", "superMosaic", "Planner, 3 teams", 11),
    ("blackboard", "Blackboard", "Live board, 2 teams", -11),
    ("paper", "Paper", "Agent beside the PDF", -12),
]


# ---------------------------------------------------------------- reading the files

def find_layouts(figures):
    places = [Path(figures, "../../config/layouts"), Path(figures, "../../../layouts")]
    for place in places:
        if all((place / f"{name}.yaml").is_file() for name, *_ in TILES if name):
            return place
    raise SystemExit("layouts: no folder with the layout files found, looked in config/layouts and layouts")


def value(raw):
    """A YAML value as used in the layout files: [1, 2], {a: b, c: d}, number or word."""
    raw = raw.strip()
    if raw.startswith("["):
        return [value(part) for part in raw[1:-1].split(",")]
    if raw.startswith("{"):
        return {key.strip(): value(rest) for key, rest in (part.split(":", 1) for part in raw[1:-1].split(","))}
    return int(raw) if raw.isdigit() else raw


def read_yaml(source):
    """The small part of YAML that the layout files use: nested maps, and lists of maps."""
    lines = []
    for line in source.splitlines():
        line = line.split(" #")[0].rstrip()
        if line.strip() and not line.lstrip().startswith("#"):
            lines.append((len(line) - len(line.lstrip()), line.strip()))

    def block(indent):
        if lines[0][1].startswith("- "):
            items = []
            while lines and lines[0][0] == indent and lines[0][1].startswith("- "):
                rest = lines[0][1][2:].strip()
                if rest.startswith("{"):
                    lines.pop(0)
                    items.append(value(rest))
                else:                                   # "- key: ..." starts a map two columns further in
                    lines[0] = (indent + 2, rest)
                    items.append(block(indent + 2))
            return items
        result = {}
        while lines and lines[0][0] == indent and not lines[0][1].startswith("- "):
            key, rest = lines.pop(0)[1].split(":", 1)
            result[key] = value(rest) if rest.strip() else block(lines[0][0])
        return result

    return block(0)


# ---------------------------------------------------------------- shapes

def grid(columns, rows):
    colors = [CLAY, OCHRE, SAGE, BLUE, MAUVE, SAND]
    column = [{"split": "rows", "panes": [{"fill": colors[r * columns + c]} for r in range(rows)]} for c in range(columns)]
    return {"split": "columns", "panes": column}


def panes_of(node):
    return [leaf for child in node["panes"] for leaf in panes_of(child)] if "panes" in node else [node]


def color(pane, has_planner):
    if "fill" in pane:
        return pane["fill"]
    if pane.get("view") in ("board", "pdf"):
        return TEXT                                     # a document, not a terminal
    if pane.get("role") == "exec":
        return WORKERS[pane["team"]]
    if pane.get("role") == "lead" and has_planner:
        return LEADS[pane["team"]]
    return CLAY                                         # the planner, or the only agent


def place(node, x, y, w, h, shift=0):
    """Rectangles of all panes in order; shift moves the first divider of the outermost split (percent)."""
    if "panes" not in node:
        return [(x, y, w, h)]
    children = node["panes"]
    sizes = list(node.get("sizes") or [100 / len(children)] * len(children))
    sizes[0] += shift
    sizes[1] -= shift
    across = node["split"] == "columns"
    room = (w if across else h) - GAP * (len(children) - 1)
    boxes, at = [], x if across else y
    for child, size in zip(children, sizes):
        length = room * size / sum(sizes)
        boxes += place(child, at, y, length, h) if across else place(child, x, at, w, length)
        at += length + GAP
    return boxes


# ---------------------------------------------------------------- drawing

def slide(attribute, rest, moved, turn):
    """Once per loop: from rest to moved and back; every tile has its own turn."""
    if abs(rest - moved) < .01:
        return ""
    start = turn * TURN + .5
    times = [0, start, start + MOVE, start + MOVE + .3, start + 2 * MOVE + .3, LOOP]
    values = [rest, rest, moved, moved, rest, rest]
    return (f'<animate attributeName="{attribute}" dur="{LOOP}s" repeatCount="indefinite" calcMode="spline" '
            f'keyTimes="{";".join(f"{t / LOOP:.4f}".rstrip("0").rstrip(".") for t in times)}" '
            f'values="{";".join(map(num, values))}" keySplines="{";".join([EASE] * 5)}"/>')


def tile(node, x, turn, shift):
    leaves = panes_of(node)
    has_planner = any(leaf.get("role") == "hyper" for leaf in leaves)
    inner = (x + PAD, TILE_Y + PAD, TILE_W - 2 * PAD, TILE_H - 2 * PAD)
    parts = [rect(x, TILE_Y, TILE_W, TILE_H, PAGE, 16, f'stroke="{EDGE}"')]
    cursor = ""
    for leaf, rest, moved in zip(leaves, place(node, *inner), place(node, *inner, shift)):
        fill = color(leaf, has_planner)
        inside = "".join(slide(name, a, b, turn) for name, a, b in zip(("x", "y", "width", "height"), rest, moved))
        parts.append(rect(*rest, fill, 4, inside=inside))
        if fill == CLAY:
            cursor = prompt(rest[0], rest[1])
    return "\n".join(parts + [cursor])


def make_layouts(folder):
    source = find_layouts(folder)
    body = []
    for turn, (name, title, line, shift) in enumerate(TILES):
        node = read_yaml((source / f"{name}.yaml").read_text(encoding="utf-8"))["layout"] if name else grid(3, 2)
        x = LEFT + turn * STEP
        body.append(tile(node, x, turn, shift))
        body.append(text(x + TILE_W / 2, TILE_Y + TILE_H + 46, title, 24, anchor="middle"))
        body.append(text(x + TILE_W / 2, TILE_Y + TILE_H + 78, line, 20, MUTED, "middle", 400))
    Path(folder, "layouts.svg").write_text(svg(
        WIDTH, HEIGHT, "Built-in layouts",
        "Five window layouts: a plain grid, a planner with three workers, superMosaic with a planner and three teams, "
        "Blackboard with a live board and two teams, and Paper with an agent beside the PDF. "
        "One after the other, their main divider moves and returns.", "\n".join(body)), encoding="utf-8")
