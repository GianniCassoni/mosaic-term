"""The motion of the seven logo rectangles, as plain data and math. hero.svg and the film both use it.

    logo with the word Mosaic -> grid -> orchestrator -> superMosaic -> logo with the word

It works like elastic panes in one window. Not the rectangles move but their EDGES: every edge runs along the same
curve (small step back, fast middle, one small overshoot), a little later the farther it is from the prompt. Edges
that face each other lie close together, so they move together and the gap between two panes survives. Where a pair
must change from "above" to "beside", the move passes a layout in which it is both (BETWEEN). Panes that come or go
open from, or close to, zero width or height in the gap of their neighbors.

frame(t, film=False) gives the whole picture at second t. `python3 motion.py` tests the choreography.
"""
import math
import sys

sys.dont_write_bytecode = True
from style import INK, LOGO, TEXT

WIDTH, HEIGHT = 1200, 600
AREA = (100, 50, 1000, 500)                     # x, y, w, h of every stage except the logo
DELAY = 0.15 / 900                              # seconds later per unit of distance from the prompt,
CALM = 0.5                                      # and this part of it where the move passes a between layout
SETTLE = 0.2                                    # the overshoot settles this far into the rest
# The way of an edge: (time, place, curve to the next point as in keySplines), both as parts of the whole.
WAY = [(0, 0, (0.4, 0, 0.6, 1)), (0.12, -0.015, (0.55, 0, 0.3, 1)), (0.7, 1.038, (0.4, 0, 0.35, 1)), (1, 1, None)]
STEP_BACK = 6                                   # units at most, also on a long way
OVERSHOOT = {"grid": 9, "orchestrator": 7, "super": 9, "logo": 12}     # the same; less where panes land face to face
MIDWAY, BEND = 0.5, 0.12                        # a move passes its between layout here, in a bend this wide
THIN = (2, 7)                                   # a pane that comes or goes: invisible up to, fully there from this thickness
POP, STRETCH = 1.25, 0.0125                     # split: the gap opens this far first; the parent stretches at each end

# The logo at rest: 300 units high, with the word beside it, both together in the middle of the card.
LOGO_SCALE = 300 / 92
WORD = {"words": "Mosaic", "size": 150, "length": 500, "space": 66}
LOGO_LEFT = (WIDTH - 300 - WORD["space"] - WORD["length"]) / 2

# stage, seconds at rest, gap, size of the prompt. The logo's rest is cut in two by the loop point.
STAGES = [("logo", 1.1, 6 * LOGO_SCALE, LOGO_SCALE), ("grid", 1.6, 24, 4.3), ("orchestrator", 2.0, 20, 4.3),
          ("super", 2.5, 14, 3.6), ("logo", 1.8, 6 * LOGO_SCALE, LOGO_SCALE)]
MOVES = (1.45, 1.2, 1.2, 1.55)                  # seconds of the four moves
GAP = {name: gap for name, _, gap, _ in STAGES}
DURATION = round(sum(rest for _, rest, _, _ in STAGES) + sum(MOVES), 6)

LEADS, WORKERS = ("ochre", "sage", "blue"), ("mauve", "sand", "teal")
# Every worker color is three rectangles that lie on each other until superMosaic. Drawn from bottom to top.
IDS = [f"{name}{i}" for name in reversed(WORKERS) for i in (3, 2, 1)] + ["blue", "sage", "ochre", "clay"]

# Layouts that a move passes without a stop: x, y, w, h.
BETWEEN = {
    "grid": {"clay": (135, 95, 245, 188), "ochre": (404, 95, 190, 82), "sage": (404, 201, 190, 82),
             "blue": (135, 312, 190, 193), "mauve": (630, 321, 150, 80), "sand": (630, 425, 150, 80),
             "teal": (806, 321, 45, 184)},
    "logo": {"clay": (130, 80, 265, 190), "ochre": (415, 80, 180, 85), "sage": (415, 185, 180, 85),
             "blue": (415, 300, 165, 220), "mauve": (622, 300, 150, 58), "sand": (622, 376, 150, 58),
             "teal": (808, 478, 90, 48)},
}


def color_name(rect_id):
    return rect_id.rstrip("123")


def cut(start, length, gap, parts):
    """Cut a length into parts (relative sizes) with a gap between them: [(start, length), ...]."""
    unit, out = (length - gap * (len(parts) - 1)) / sum(parts), []
    for part in parts:
        out.append((start, part * unit))
        start += part * unit + gap
    return out


def spread(whole, scale=440 / 92):
    """Color -> (x, y, w, h) becomes color -> (left, top, right, bottom, corner radius)."""
    return {name: (x, y, x + w, y + h, min(LOGO[name][4] * scale, w / 2, h / 2)) for name, (x, y, w, h) in whole.items()}


def layout(stage, other=None):
    """The edges of all panes at rest, each worker color as one pane. Panes that are not there have no width or no height; where they wait
    depends on the stage they come from or go to (other)."""
    gap = GAP[stage]
    left, top, width, height = AREA
    if stage == "logo":
        k = LOGO_SCALE
        return spread({name: (LOGO_LEFT + (x - 18) * k, 150 + (y - 18) * k, w * k, h * k)
                       for name, (x, y, w, h, _, _) in LOGO.items()}, k)
    if stage == "grid":
        cells = [(x, y, w, h) for y, h in cut(top, height, gap, (1, 1)) for x, w in cut(left, width, gap, (1, 1, 1))]
        whole = dict(zip(("clay", "ochre", "mauve", "blue", "sage", "sand"), cells))
        x, y, w, h = whole["sand"]
        whole["teal"] = (x + w + gap / 2, y, 0, h) if other == "logo" else (x, y + h + gap / 2, w, 0)
        return spread(whole)
    (x1, w1), (x2, w2) = cut(left, width, gap, (45, 55) if stage == "orchestrator" else (36, 64))
    rows = cut(top, height, gap, (1, 1, 1))
    whole = {"clay": (x1, top, w1, height)}
    if stage == "orchestrator":
        seam = x1 + w1 + gap / 2
        for (y, h), lead, worker in zip(rows, LEADS, WORKERS):
            whole[worker] = (x2, y, w2, h)
            whole[lead] = (seam, y, 0, h)
        if other == "grid":             # ochre and sage close to the side, blue closes below clay
            for name, (y, h) in zip(("ochre", "sage"), cut(top, height, GAP["grid"], (1, 1))):
                whole[name] = (seam, y, 0, h)
            whole["blue"] = (x1, top + height + gap / 2, w1, 0)
        return spread(whole)
    (x2, w2), (x3, w3) = cut(x2, w2, gap, (62, 38))
    for (y, h), lead, worker in zip(rows, LEADS, WORKERS):
        whole[lead] = (x2, y, w2, h)
        whole[worker] = (x3, y, w3, h)
    return spread(whole)


def holds():
    """[(stage, start of the rest, end of the rest), ...]"""
    out, t = [], 0
    for (name, rest, _, _), move in zip(STAGES, MOVES + (0,)):
        out.append((name, t, round(t + rest, 6)))
        t = round(t + rest + move, 6)
    return out


HOLDS = holds()


def bezier(p, curve):
    """Height of a cubic bezier curve at p (0..1), like the keySplines of SVG."""
    x1, y1, x2, y2 = curve
    low, high = 0.0, 1.0
    for _ in range(30):
        s = (low + high) / 2
        if 3 * s * (1 - s) ** 2 * x1 + 3 * s * s * (1 - s) * x2 + s ** 3 < p:
            low = s
        else:
            high = s
    return 3 * s * (1 - s) ** 2 * y1 + 3 * s * s * (1 - s) * y2 + s ** 3


def follow(points, t):
    """The value at t on a way of (time, value, curve to the next point) points; it stays at both ends."""
    if t <= points[0][0]:
        return points[0][1]
    for (t0, a, curve), (t1, b, _) in zip(points, points[1:]):
        if t < t1:
            return a + (b - a) * bezier((t - t0) / (t1 - t0), curve)
    return points[-1][1]


TABLE = [follow(WAY, n / 2000) for n in range(2001)]        # looked up instead of solved each time


def progress(p):
    """Place on the way (0 start, 1 end, a little beyond both) after the part p of the time."""
    if p <= 0 or p >= 1:
        return min(max(p, 0), 1)
    n = int(p * 2000)
    return TABLE[n] + (TABLE[n + 1] - TABLE[n]) * (p * 2000 - n)


def soft(value, most):
    """The value itself while it is small, never more than most."""
    return most * math.tanh(value / most)


def travel(a, between, b, p, most):
    """One edge from a to b, past the between place if there is one, at progress p; it overshoots by at most `most`."""
    first = b - a if between is None else (between - a) / MIDWAY            # units per whole progress at the start
    last = b - a if between is None else (b - between) / (1 - MIDWAY)       # and at the end
    if p <= 0:
        return a + soft(first * p, STEP_BACK)
    if p >= 1:
        most = most if between is None else min(most, 0.065 * abs(b - between) + 0.001)
        return b + soft(last * (p - 1), most)
    if between is None:
        return a + (b - a) * p
    bend = min(max((p - MIDWAY + BEND) / (2 * BEND), 0), 1)                 # 0 before, 1 after the bend
    straight = between + first * (p - MIDWAY) if bend < 1 else between + last * (p - MIDWAY)
    return straight + (last - first) * BEND * bend * bend if bend < 1 else straight


def moves():
    """[(start, seconds of one edge, layout before, between layout or None, layout after, following stage), ...]"""
    out = []
    for (stage, _, start), (following, end, _) in zip(HOLDS, HOLDS[1:]):
        passing = spread(BETWEEN[following]) if following in BETWEEN else None
        out.append((start, end + SETTLE - 0.15 - start, layout(stage, following), passing, layout(following, stage), following))
    return out


PLAN = moves()


def pane(name, t):
    """Edges and corner radius of one pane (a worker color counts as one) at second t."""
    start, seconds, before, passing, after, following = max((m for m in PLAN if m[0] <= t), key=lambda m: m[0], default=PLAN[0])
    out = []
    for i in range(4):
        a, b, origin = before[name][i], after[name][i], (before["clay"][i % 2] + after["clay"][i % 2]) / 2
        late = min(max((a + b) / 2 - origin, 0) * DELAY * (CALM if passing else 1), 0.15)
        out.append(travel(a, passing and passing[name][i], b, progress((t - start - late) / seconds), OVERSHOOT[following]))
    p = min(max(progress((t - start) / seconds), 0), 1)
    return out, before[name][4] + (after[name][4] - before[name][4]) * p


def seam(name, t):
    """(gap between the three parts of a worker color, stretch of their parent as part of its height).
    A closed gap is None. Split: the parent stretches, the gap pops open too far and settles. Merge: the reverse."""
    row, gap = WORKERS.index(name) * 0.04, GAP["super"]
    shut = -2 * LOGO[name][4] * 440 / 92                    # so deep in each other that no notch shows at the sides
    pop, fall = PLAN[2][0] + 0.74 + row, PLAN[3][0] + 0.02 + row
    bump = max(math.sin(math.pi * min(max((t - at) / 0.36, 0), 1)) for at in (pop - 0.22, fall + 0.24))
    if t < pop or t > fall + 0.42:
        return None, STRETCH * bump
    opening = [(pop, shut, (0.45, 0, 0.4, 1)), (pop + 0.3, gap * POP, (0.4, 0, 0.4, 1)), (pop + 0.56, gap, None)]
    closing = [(fall, gap, (0.4, 0, 0.6, 1)), (fall + 0.14, gap * POP, (0.6, 0, 0.55, 1)), (fall + 0.42, shut, None)]
    return follow(opening if t < fall else closing, t), STRETCH * bump


def rect_at(rect_id, t):
    """(x, y, w, h, corner radius, opacity) of one rectangle at second t."""
    name = color_name(rect_id)
    (left, top, right, bottom), radius = pane(name, t)
    shown = 1
    if name in WORKERS:
        part = int(rect_id[-1]) - 1
        gap, stretch = seam(name, t)
        stretch *= bottom - top
        top, bottom = top - stretch, bottom + stretch
        if gap is None and part:                            # hidden under part 1; there a moment before the split
            shown = seam(name, t + 0.03)[0] is not None or seam(name, t - 0.03)[0] is not None
            left, top, right, bottom = left + 1, top + 1, right - 1, bottom - 1
        elif gap is not None:
            height = (bottom - top - 2 * gap) / 3
            top += part * (height + gap)
            bottom = top + height
            # corners never rounder than the parts overlap: the sides stay one line until the gap opens
            radius = min(radius, max(-gap / 2, 3 + 8 * min(max(gap / GAP["super"], 0), 1)))
    w, h = max(right - left, 0), max(bottom - top, 0)
    thin = min(max((min(w, h) - THIN[0]) / (THIN[1] - THIN[0]), 0), 1)
    return left, top, w, h, min(radius, w / 2, h / 2), shown * thin


def prompt_at(t):
    """(x, y, scale) of the prompt; it sits in the top left corner of clay."""
    (left, top, _, _), _ = pane("clay", t)
    n = max((n for n, move in enumerate(PLAN) if move[0] <= t), default=0)
    p = progress((t - PLAN[n][0]) / PLAN[n][1])
    return left, top, STAGES[n][3] + (STAGES[n + 1][3] - STAGES[n][3]) * p


def blinks():
    """[(second, opacity), ...] of the cursor: one blink at every landing, then calmly; steady while panes move."""
    out = []
    for n, (_, start, end) in enumerate(HOLDS[1:]):
        if n == len(HOLDS) - 2:                             # this rest goes on after the loop point
            end += HOLDS[0][2]
        off = start + 0.08
        while off < end - 0.5:
            out += [(off, 1), (off + 0.07, 0), (off + 0.27, 0), (off + 0.34, 1)]
            off += 1.2
    out = sorted((t % DURATION, value) for t, value in out)
    return [(0, 1)] + out + [(DURATION, 1)]


def labels():
    """[(text at rest, [(second, opacity), ...], way of the rise), ...]. They come one after another as the panes
    settle, and leave together. The word beside the logo is the same in hero.svg and in the film."""
    out = []
    for stage, start, end in HOLDS:
        sizes = {"orchestrator": (40, 0, 32), "super": (38, 30, 24)}.get(stage)
        if not sizes:
            continue
        shown = [("Planner", "clay", sizes[0])]
        if stage == "super":
            shown += [("Team lead", lead, sizes[1]) for lead in LEADS]
        shown += [("Worker", f"{name}{i}", sizes[2]) for name in WORKERS for i in ((1, 2, 3) if stage == "super" else (1,))]
        for n, (words, rect_id, size) in enumerate(shown):
            x, y, w, h, _, _ = rect_at(rect_id, (start + end) / 2)
            come = start + 0.06 + 0.05 * n
            out.append(({"words": words, "x": x + w / 2, "y": y + h / 2 + 0.36 * size, "size": size, "color": INK,
                         "anchor": "middle"},
                        [(0, 0), (come, 0), (come + 0.22, 1), (end - 0.18, 1), (end, 0), (DURATION, 0)],
                        [(come, 9, (0.2, 0.6, 0.3, 1)), (come + 0.32, 0, None)]))
    come, leave = HOLDS[-1][1] - 0.4, HOLDS[0][2]
    out.append(({"words": WORD["words"], "x": LOGO_LEFT + 300 + WORD["space"], "y": HEIGHT / 2 + 0.355 * WORD["size"],
                 "size": WORD["size"], "color": TEXT, "anchor": "start", "length": WORD["length"]},
                [(0, 1), (leave, 1), (leave + 0.16, 0), (come, 0), (come + 0.26, 1), (DURATION, 1)],
                [(come, 14, (0.3, 0.3, 0.4, 1)), (come + 0.32, -0.8, (0.4, 0, 0.4, 1)), (come + 0.5, 0, None)]))
    return out


def line(points, t):
    """Straight between (second, value) points."""
    for (t0, a), (t1, b) in zip(points, points[1:]):
        if t <= t1:
            return a if a == b else a + (b - a) * (t - t0) / (t1 - t0)
    return points[-1][1]


BLINKS, LABELS = blinks(), labels()


def text_at(label, t):
    """(y, opacity) of a label. The word is up again before the loop point, so at t = 0 it stands still."""
    words, fade, rise = label
    lift = follow(rise, t) if t >= rise[0][0] or "length" not in words else 0
    return words["y"] + lift, line(fade, t)


def frame(t, film=False):
    """The whole picture at second t; the loop closes at DURATION. The film shows the same as hero.svg."""
    t %= DURATION
    rects = []
    for rect_id in IDS:
        x, y, w, h, r, opacity = rect_at(rect_id, t)
        rects.append({"id": rect_id, "x": x, "y": y, "w": w, "h": h, "r": r, "color": LOGO[color_name(rect_id)][5], "opacity": opacity})
    x, y, scale = prompt_at(t)
    texts = []
    for label in LABELS:
        y_now, opacity = text_at(label, t)
        texts.append(dict(label[0], y=y_now, opacity=opacity))
    return {"rects": rects, "prompt": {"x": x, "y": y, "scale": scale, "cursor_opacity": line(BLINKS, t)}, "texts": texts}


# ---------------------------------------------------------------- tests

def edges(r):
    return r["x"], r["y"], r["x"] + r["w"], r["y"] + r["h"]


def apart(a, b):
    """Distance of two boxes along x and along y; negative: they share that stretch."""
    a, b = edges(a), edges(b)
    return [max(b[axis] - a[axis + 2], a[axis] - b[axis + 2]) for axis in (0, 1)]


def seen(picture):
    return [r for r in picture["rects"] if r["opacity"] > 0]


def check_hold(stage, t):
    """At rest: only the right ones, no overlaps, the same gap everywhere, straight outer edges, centered."""
    rects = seen(frame(t))
    assert len(rects) == {"logo": 7, "grid": 6, "orchestrator": 4, "super": 13}[stage], f"{stage}: {len(rects)} panes"
    assert all(r["opacity"] == 1 for r in rects), f"{stage}: a pane is half visible"
    shown = [edges(r) for r in rects]
    bounds = [pick(e[i] for e in shown) for i, pick in enumerate((min, min, max, max))]
    if stage == "logo":
        word = frame(t)["texts"][-1]
        assert word["opacity"] == 1 and word["y"] == LABELS[-1][0]["y"], "the word is not at rest"
        for r in rects:
            x, y, w, h, _, _ = LOGO[color_name(r["id"])]
            wanted = [bounds[0] + (x - 18) * LOGO_SCALE, bounds[1] + (y - 18) * LOGO_SCALE, w * LOGO_SCALE, h * LOGO_SCALE]
            assert all(abs(r[k] - v) < 1e-6 for k, v in zip("xywh", wanted)), f"{r['id']} is not as in the logo"
        bounds[2] = word["x"] + word["length"]
    assert min(bounds[0], bounds[1]) >= 40 and bounds[2] <= WIDTH - 40 and bounds[3] <= HEIGHT - 40, f"{stage}: card"
    assert abs(bounds[0] + bounds[2] - WIDTH) < 1e-6 and abs(bounds[1] + bounds[3] - HEIGHT) < 1e-6, f"{stage}: not centered"
    bounds[2] = max(e[2] for e in shown)
    for a in shown:
        for b in shown:
            assert a is b or a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1], f"{stage}: overlap"
        for axis in (0, 1):                     # right and lower neighbor, or the outer edge
            other = 1 - axis
            near = [b[axis] - a[axis + 2] for b in shown if b[axis] >= a[axis + 2]
                    and b[other] < a[other + 2] and a[other] < b[other + 2]]
            assert not near or abs(min(near) - GAP[stage]) < 1e-6, f"{stage}: gap"
            assert near or abs(a[axis + 2] - bounds[axis + 2]) < 1e-6, f"{stage}: ragged edge"


def neighbors(stage):
    """Pairs of colors with exactly the gap between them at rest: (id, id, axis)."""
    start, end = next(h[1:] for h in HOLDS[1:] if h[0] == stage)
    rects, out = seen(frame(end - 0.01)), set()
    for n, a in enumerate(rects):
        for b in rects[n + 1:]:
            space = apart(a, b)
            out |= {(a["id"], b["id"], axis) for axis in (0, 1)
                    if a["color"] != b["color"] and abs(space[axis] - GAP[stage]) < 1e-6 and space[1 - axis] < 0}
    return out


def check_moves(steps=240):
    """Nothing slides over anything else, gaps last, nothing leaves the card or touches the word."""
    close, tight, land, edge = (1e9, 0, ""), (1e9, 0, ""), (1e9, 0, ""), 1e9
    for (stage, _, start), (following, end, _) in zip(HOLDS, HOLDS[1:]):
        lasting, least = neighbors(stage) & neighbors(following), min(GAP[stage], GAP[following])
        final = neighbors(following)
        for n in range(round((end + 0.6 - start) * steps) + 1):
            t = start + n / steps
            picture = frame(t)
            rects = {r["id"]: r for r in seen(picture)}
            word = picture["texts"][-1]
            for i, a in enumerate(rects.values()):
                x1, y1, x2, y2 = edges(a)
                edge = min(edge, x1, y1, WIDTH - x2, HEIGHT - y2)
                assert not word["opacity"] or x2 < word["x"] - 20, f"{a['id']} reaches the word at {t:.2f}"
                for b in list(rects.values())[i + 1:]:
                    if a["color"] != b["color"]:
                        close = min(close, (max(apart(a, b)), t, f"{a['id']} and {b['id']}"))
            for one, two, axis in lasting:
                if one in rects and two in rects:
                    tight = min(tight, (apart(rects[one], rects[two])[axis] / least, t, f"{one} and {two}"))
            if t >= end - 0.25:
                for one, two, axis in final:
                    if one in rects and two in rects:
                        land = min(land, (apart(rects[one], rects[two])[axis] / GAP[following], t, f"{one} and {two}"))
    print(f"no overlap: different colors stay at least {close[0]:.1f} units apart ({close[1]:.2f} s, {close[2]})")
    print(f"narrowest gap on landing {land[0]:.0%} of the one at rest ({land[1]:.2f} s, {land[2]})")
    print(f"lasting gaps: at least {tight[0]:.0%} of the smaller one ({tight[1]:.2f} s, {tight[2]}); distance to the card's edge {edge:.1f}")
    assert close[0] > 0, "rectangles slide over each other"
    assert tight[0] >= 0.5, "a gap closes on the way"
    assert land[0] >= 0.5, "a gap nearly closes on landing"
    assert edge >= 24, "too close to the edge of the card"


def check_bounce():
    """Every edge that moves goes beyond its goal once, by 2-7 % of its way (capped on long ways), and then only comes back."""
    shares, units = [], []
    for start, seconds, before, passing, after, following in PLAN:
        for name in LOGO:
            for i in range(4):
                goal = after[name][i]
                whole, last = goal - before[name][i], goal - (passing or before)[name][i]
                way = last if whole * last < 0 else max(whole, last, key=abs)       # last: it turns round on the way
                if min(abs(way), abs(last)) < 20:
                    continue
                beyond = [(pane(name, start + n / 120)[0][i] - goal) / way for n in range(round((seconds + 0.16) * 120))]
                top = beyond.index(max(beyond))
                shares.append(beyond[top])
                units.append(beyond[top] * abs(way))
                least = 0.02 * min(1, 300 / abs(way))       # ways over 300 units: at least 6 units instead
                assert least <= beyond[top] <= 0.07, f"{name} overshoots {beyond[top]:.1%} on the way to {following}"
                assert all(a >= b - 1e-9 >= -2e-9 for a, b in zip(beyond[top:], beyond[top + 1:])), f"{name} wobbles"
    print(f"overshoot {min(shares):.1%} to {max(shares):.1%} of the way, at most {max(units):.1f} units, one bounce")


def check():
    for n, (stage, start, end) in enumerate(HOLDS):
        ready = start + (0 if n == 0 else 0.55 if stage == "logo" else SETTLE + 0.02)
        for t in (ready, (ready + end) / 2, end):
            check_hold(stage, min(t, DURATION - 1e-6))
    still = HOLDS[-1][2] - HOLDS[-1][1] - 0.55 + HOLDS[0][2]
    assert still >= 2, "the word is not long enough to read"
    check_moves()
    check_bounce()
    assert frame(0) == frame(DURATION) and frame(0) == frame(DURATION, film=True)
    near, first = frame(DURATION - 1e-4), frame(0)
    for a, b in zip(near["rects"], first["rects"]):
        assert all(abs(a[k] - b[k]) < 1e-6 for k in ("x", "y", "w", "h", "r", "opacity")), "jump at the loop point"
    assert all(near["prompt"][k] == first["prompt"][k] for k in first["prompt"]) and first["prompt"]["cursor_opacity"] == 1
    now = first
    for n in range(1, round(DURATION * 120) + 1):
        then = frame(n / 120)
        for a, b in zip(now["rects"], then["rects"]):
            if color_name(a["id"]) not in WORKERS:          # their parts change unseen under each other
                assert not (a["opacity"] and b["opacity"]) or max(abs(a[k] - b[k]) for k in "xywh") < 25, f"{a['id']} jumps at {n / 120:.2f}"
        p, clay = then["prompt"], then["rects"][-1]
        assert clay["w"] > 44 * p["scale"] and clay["h"] > 36 * p["scale"], f"prompt too large at {n / 120:.2f}"
        now = then
    print(f"motion OK: {DURATION:g} s, logo and word at rest for {still:.2f} s, rests " +
          ", ".join(f"{name} {start:.2f}-{end:.2f}" for name, start, end in HOLDS))


if __name__ == "__main__":
    check()
