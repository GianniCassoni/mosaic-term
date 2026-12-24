"""orchestrator.svg: one orchestrator and its workers. A click on + adds a worker, tasks go out, ticks come back, - removes it.

Everything is a function of time: frame(t) is the whole picture of the SVG at second t, frame(t, film=True) the one of
the film, which tells the same story between two rests on the logo. Panes move as in motion.py: every edge on its own.
`python3 orchestrator.py` tests the choreography.
"""
import itertools
import math
import sys
from pathlib import Path

sys.dont_write_bytecode = True
import motion
from hero import unseen_still
from motion import AREA, HEIGHT, LOGO_LEFT, OVERSHOOT, WIDTH, WORD, bezier, cut, follow, line, progress, soft, spread, travel
from smil import TASK, TICK, Loop, task_mark, tick_mark
from style import INK, LOGO, TEXT, num, prompt, rect, svg, text

DURATION, FILM_DURATION = 11.0, 14.0
SHIFT = 1.95                                    # the film tells the story this much later, after the logo has opened
GAP, SCALE = motion.GAP["orchestrator"], 4.3    # between panes; size of the prompt
CLAY, FOURTH = "clay", "ochre"
TEAM = ("mauve", "sand", "teal", FOURTH)        # from top to bottom

# The story, in seconds of the SVG
COME, PLUS, MINUS = 0.9, 2.1, 7.95              # the pointer appears; clicks on + and -
ADD, REMOVE = PLUS + 0.1, MINUS + 0.12          # the panes start to move
SEND, WORK, APART, WAY = 3.8, 0.75, 0.12, 0.8  # first task leaves; time to work; from one worker to the next; one trip
BACK = SEND + WAY + WORK                        # the first tick leaves
HOME = BACK + 3 * APART + WAY + 0.4             # all four ticks have been seen together and are gone
MOVE = 1.15                                     # seconds of one edge when a worker comes or goes
# The film before and after it
OPEN, CLOSE, LONG = 0.8, 11.7, 1.45             # the logo opens, closes again; seconds of one edge
BLINKS = (0.75, 3.55, 4.75, 5.95, 7.15, 9.4, 10.55)
FILM_BLINKS = (0.2, 2.4) + tuple(t + SHIFT for t in BLINKS[1:6]) + (13.3,)

# The buttons, as distance from clay's top right corner; on the line of the prompt
LINE_Y = 22 * SCALE
PLUS_X, DIGIT_X, MINUS_X = -55, -118, -181
PLACES = [(513, y) for y in (210, 270, 330, 390)]       # where the pieces of the four workers start and end in the orange pane
ARM = 9.5                                       # half a sign without its round end
SIGNS = {"minus": ((-ARM, 0), (ARM, 0)), "plus": ((-ARM, 0), (ARM, 0), (0, 0), (0, -ARM), (0, ARM))}
STROKE = 5
ARROW = ((0, 0), (0, 34), (8, 27), (13.5, 40), (19.5, 37.5), (14, 24.5), (24.5, 24.5))


# ---------------------------------------------------------------- panes

def layout(workers):
    """The edges of all panes with 3 or 4 workers; the fourth waits without height below the third."""
    left, top, width, height = AREA
    (x1, w1), (x2, w2) = cut(left, width, GAP, (45, 55))
    whole = {CLAY: (x1, top, w1, height)}
    whole[FOURTH] = (x2, top + height + GAP / 2, w2, 0)
    whole.update({name: (x2, y, w2, h) for name, (y, h) in zip(TEAM, cut(top, height, GAP, (1,) * workers))})
    # only the film shows these two: they open from and close to the edges beside the logo's place
    whole["sage"] = (x2, top - 8, w2, 0)
    whole["blue"] = (x1, top + height + GAP / 2, w1, 0)
    return spread(whole)


THREE, FOUR, LOGOTYPE = layout(3), layout(4), motion.layout("logo")
left, top, right, _, _ = THREE["sage"]
FOLDED = dict(THREE, ochre=(left, top - 12, right, top - 12, 0))        # in the logo's moves ochre comes from the top, above sage
# Between the logo and the three workers: two columns, teal on its way from beside sand to below it.
BETWEEN = spread({"clay": (130, 75, 330, 146), "blue": (130, 247, 330, 288), "ochre": (484, 75, 290, 62), "sage": (484, 159, 290, 62),
                  "mauve": (490, 253, 270, 62), "sand": (490, 337, 270, 62), "teal": (830, 471, 125, 66)})

# start, seconds of one edge, before, between, after, overshoot in units at most
PLAN = [(ADD, MOVE, THREE, None, FOUR, 7), (REMOVE, MOVE, FOUR, None, THREE, 7)]
FILM_PLAN = ([(OPEN, LONG, LOGOTYPE, BETWEEN, FOLDED, 5.5)]
             + [(start + SHIFT, *rest) for start, *rest in PLAN]
             + [(CLOSE, LONG, FOLDED, BETWEEN, LOGOTYPE, OVERSHOOT["logo"])])


def bump(t, start, seconds=0.36):
    """0 to 1 and back to 0."""
    return math.sin(math.pi * min(max((t - start) / seconds, 0), 1)) ** 2


def answer(name, s):
    """Units by which a pane widens at story second s because something has arrived."""
    if name in TEAM:
        return 2.5 * bump(s, SEND + WAY - 0.06 + APART * TEAM.index(name))
    return max(2 * bump(s, BACK + WAY - 0.06 + APART * n, 0.3) for n in range(4)) if name == CLAY else 0


def pane(name, t, film=False):
    """(left, top, right, bottom), corner radius"""
    plan = FILM_PLAN if film else PLAN
    start, seconds, before, passing, after, most = max((m for m in plan if m[0] <= t), key=lambda m: m[0], default=plan[0])
    out, more = [], answer(name, t - SHIFT if film else t)
    for i in range(4):
        a, b, origin = before[name][i], after[name][i], (before[CLAY][i % 2] + after[CLAY][i % 2]) / 2
        late = min(max((a + b) / 2 - origin, 0) * motion.DELAY * (motion.CALM if passing else 1), 0.15)
        out.append(travel(a, passing and passing[name][i], b, progress((t - start - late) / seconds), most) + (more if i > 1 else -more))
    if name == FOURTH and passing is None:                  # opens and closes with the same round corners
        return out, FOUR[FOURTH][4]
    p = min(max(progress((t - start) / seconds), 0), 1)
    return out, before[name][4] + (after[name][4] - before[name][4]) * p


def rects_at(t, film):
    out = []
    for name in ("blue", "sage", FOURTH, "teal", "sand", "mauve", CLAY) if film else (FOURTH, "teal", "sand", "mauve", CLAY):
        (left, top, right, bottom), radius = pane(name, t, film)
        w, h = max(right - left, 0), max(bottom - top, 0)
        thin = min(max((min(w, h) - motion.THIN[0]) / (motion.THIN[1] - motion.THIN[0]), 0), 1)
        out.append({"id": name, "x": left, "y": top, "w": w, "h": h, "r": min(radius, w / 2, h / 2), "color": LOGO[name][5], "opacity": thin})
    return out


# ---------------------------------------------------------------- pointer, buttons, tasks

def fade(t, come, leave, seconds=0.18):
    """Opacity of something that is there from come to leave."""
    return min(max(min((t - come) / seconds, (leave - t) / seconds), 0), 1)


def press(s, click):
    """Size of a button around a click: it dips to 85 % and springs back."""
    return follow([(click - 0.02, 1, (0.4, 0, 0.6, 1)), (click + 0.08, 0.85, (0.4, 0, 0.4, 1)), (click + 0.26, 1.05, (0.4, 0, 0.4, 1)),
                   (click + 0.44, 1, None)], s)


def glide(a, b, bow, p):
    """Point at p (0..1) on a slightly bent way from a to b; bow is how far its middle lies beside the straight line."""
    p = bezier(p, (0.45, 0, 0.25, 1)) if 0 < p < 1 else min(max(p, 0), 1)
    (x1, y1), (x2, y2) = a, b
    length = math.hypot(x2 - x1, y2 - y1)
    side = 4 * bow * p * (1 - p) / length
    return x1 + (x2 - x1) * p + (y2 - y1) * side, y1 + (y2 - y1) * p - (x2 - x1) * side


def button(name):
    """Center of a button while clay is at rest."""
    return THREE[CLAY][2] + {"plus": PLUS_X, "minus": MINUS_X}[name], THREE[CLAY][1] + LINE_Y


def pointer_at(s):
    """The tip of the arrow, its size and opacity: from the lower margin to +, aside and away; later from there to - and back."""
    on = {name: (button(name)[0] + 6, button(name)[1] + 8) for name in ("plus", "minus")}
    margin, aside = (512, 552), (430, 214)
    trips = [(COME, 1.0, margin, on["plus"], -16), (PLUS + 0.55, 0.6, on["plus"], aside, -8),
             (MINUS - 1.0, 0.7, aside, on["minus"], 8), (MINUS + 0.6, 0.7, on["minus"], aside, -8)]
    start, seconds, a, b, bow = max((trip for trip in trips if trip[0] <= s), key=lambda trip: trip[0], default=trips[0])
    x, y = glide(a, b, bow, (s - start) / seconds)
    opacity = max(fade(s, COME, PLUS + 1.2), fade(s, MINUS - 1.1, MINUS + 1.35))
    dip = min(press(s, PLUS), press(s, MINUS))
    return {"x": x, "y": y, "scale": min(1, 1 - (1 - dip) * 0.6), "opacity": opacity}


def road(n, p):
    """From the place of worker n in the orange pane to its own center line: along the orange pane, then across the gap."""
    x1, y1 = PLACES[n]
    x2, y2 = FOUR[TEAM[n]][0] + 84, (FOUR[TEAM[n]][1] + FOUR[TEAM[n]][3]) / 2
    return x1 + (x2 - x1) * p * p, y1 + (y2 - y1) * (1 - (1 - p) ** 2)


def pieces_at(s):
    """The tasks and ticks: a task travels to its worker and stays while it is worked on, then the tick takes its place and returns.
    The ticks wait for each other and fade together."""
    out = {}
    for n in range(4):
        go, back = SEND + APART * n, BACK + APART * n
        there, home = (min(max((s - start) / WAY, 0), 1) for start in (go, back))
        x, y = road(n, bezier(there, (0.35, 0, 0.3, 1)) if there < 1 else 1)
        done = back - 0.32                                  # the task turns into a tick
        for kind, come, leave in (("task", go - 0.08, done), ("tick", done + 0.02, HOME)):
            shown = fade(s, come, leave, 0.14)
            if kind == "tick":
                x, y = road(n, 1 - bezier(home, (0.35, 0, 0.3, 1)) if home < 1 else 0)
            out[f"{kind}{n + 1}"] = {"x": x, "y": y, "scale": 0.5 + 0.5 * shown, "opacity": shown}
    return out


def things_at(t, film):
    """Everything but panes and words, in drawing order: id -> x, y, scale, opacity (and radius for the rings)."""
    s = t - SHIFT if film else t
    (_, top, right, _), _ = pane(CLAY, t, film)
    there = fade(t, OPEN + LONG + 0.05, CLOSE + 0.02) if film else 1
    y, out = top + LINE_Y, {}
    for name, x, click in (("minus", MINUS_X, MINUS), ("plus", PLUS_X, PLUS)):
        out[name] = {"x": right + x, "y": y, "scale": press(s, click), "opacity": there}
        p = min(max((s - click) / 0.55, 0), 1)
        out["ring " + name] = {"x": right + x, "y": y, "scale": 1, "radius": 15 + 19 * bezier(p, (0.2, 0.6, 0.4, 1)) if 0 < p < 1 else 15,
                               "opacity": 0.9 * fade(s, click, click + 0.55, 0.05) * (1 - p) ** 0.7}
    out.update(pieces_at(s))
    out["pointer"] = pointer_at(s)
    return out


# ---------------------------------------------------------------- words

def roll(s, digit):
    """(rise, opacity) of the digit 3 or 4: the old one is gone before the new one comes from below (or above)."""
    way = 1 if digit == 3 else -1                           # adding rolls up, removing rolls down
    out = [(PLUS + 0.08, 0, 1), (PLUS + 0.2, 1, 0), (MINUS + 0.22, 1, 0), (MINUS + 0.36, 0, 1)] if digit == 3 else \
          [(PLUS + 0.22, 1, 0), (PLUS + 0.36, 0, 1), (MINUS + 0.08, 0, 1), (MINUS + 0.2, 1, 0)]
    times = [(t, far) for t, far, _ in out]
    return -14 * way * line([(0, times[0][1])] + times, s), line([(0, out[0][2])] + [(t, seen) for t, _, seen in out], s)


def words_at(t, film):
    """The labels sit in the middle of their panes and move with them."""
    s, out = t - SHIFT if film else t, []
    for n, name in enumerate((CLAY, *TEAM)):
        (left, top, right, bottom), _ = pane(name, t, film)
        size, come, leave = 40 if name == CLAY else 32, None, None
        if name == FOURTH:
            come, leave = ADD + 1.0 + (t - s), MINUS + 0.2 + (t - s)
        elif film:
            come, leave = OPEN + LONG + 0.05 * n, CLOSE + 0.02
        shown, lift = 1, 0
        if come:
            shown = min(max(min((t - come) / 0.22, (leave - t) / 0.16), 0), 1)
            lift = follow([(come, 9, (0.2, 0.6, 0.3, 1)), (come + 0.32, 0, None)], t)
        out.append({"words": "Orchestrator" if name == CLAY else "Worker", "x": (left + right) / 2, "y": (top + bottom) / 2 + 0.36 * size + lift,
                    "size": size, "color": INK, "anchor": "middle", "opacity": shown})
    (_, top, right, _), _ = pane(CLAY, t, film)
    there = fade(t, OPEN + LONG + 0.05, CLOSE + 0.02) if film else 1
    for digit in (3, 4):
        rise, shown = roll(s, digit)
        out.append({"words": str(digit), "x": right + DIGIT_X, "y": top + LINE_Y + 0.36 * 38 + rise, "size": 38, "color": INK,
                    "anchor": "middle", "opacity": shown * there})
    if film:
        come, leave = CLOSE + LONG - 0.25, OPEN             # as in motion.py
        lift = follow([(come, 14, (0.3, 0.3, 0.4, 1)), (come + 0.32, -0.8, (0.4, 0, 0.4, 1)), (come + 0.5, 0, None)], t) if t >= come else 0
        out.append({"words": WORD["words"], "x": LOGO_LEFT + 300 + WORD["space"], "y": HEIGHT / 2 + 0.355 * WORD["size"] + lift,
                    "size": WORD["size"], "color": TEXT, "anchor": "start", "length": WORD["length"],
                    "opacity": line([(0, 1), (leave, 1), (leave + 0.16, 0), (come, 0), (come + 0.26, 1)], t)})
    return out


def prompt_at(t, film):
    (left, top, _, _), _ = pane(CLAY, t, film)
    scale = SCALE
    if film:
        start, a, b = (CLOSE, SCALE, motion.LOGO_SCALE) if t >= CLOSE else (OPEN, motion.LOGO_SCALE, SCALE)
        scale = a + (b - a) * progress((t - start) / LONG)
    points = [(0, 1)]
    for off in FILM_BLINKS if film else BLINKS:
        points += [(off, 1), (off + 0.07, 0), (off + 0.27, 0), (off + 0.34, 1)]
    return {"x": left, "y": top, "scale": scale, "cursor_opacity": line(points, t)}


# ---------------------------------------------------------------- the picture

def bar(name, thing, w, h, r, color):
    k = thing["scale"]
    return {"id": name, "kind": "bar", "x": thing["x"] - w * k / 2, "y": thing["y"] - h * k / 2, "w": w * k, "h": h * k, "r": r * k,
            "color": color, "opacity": thing["opacity"]}


def stroke(name, thing, points, width, color, kind="line"):
    k = thing["scale"]
    out = {"id": name, "kind": kind, "points": [(thing["x"] + x * k, thing["y"] + y * k) for x, y in points], "color": color,
           "opacity": thing["opacity"]}
    return dict(out, width=width * k) if kind == "line" else out


def marks_of(name, thing):
    """A thing as plain bars, lines and areas in absolute coordinates."""
    if name in SIGNS:
        return [stroke(name, thing, SIGNS[name], STROKE, INK)]
    if name.startswith("ring"):
        circle = [(thing["radius"] * math.cos(math.pi * n / 24), thing["radius"] * math.sin(math.pi * n / 24)) for n in range(49)]
        return [stroke(name, thing, circle, 3, INK)]
    if name.startswith("task"):
        w, h, r, edge = TASK["w"], TASK["h"], TASK["r"], TASK["edge_width"]
        return [bar(name + " edge", thing, w + edge, h + edge, r + edge / 2, TASK["edge"]),
                bar(name, thing, w - edge, h - edge, r - edge / 2, TASK["fill"])]
    if name.startswith("tick"):
        return [bar(name + " box", thing, TICK["w"], TICK["h"], TICK["r"], TICK["fill"]),
                stroke(name, thing, TICK["points"], TICK["width"], TICK["color"])]
    return [stroke("pointer", thing, ARROW, 0, TEXT, "area"),
            stroke("pointer edge", thing, ARROW + ARROW[:2], 3.5, INK)]


def frame(t, film=False):
    """The whole picture at second t; the loop closes at DURATION (film: FILM_DURATION)."""
    t %= FILM_DURATION if film else DURATION
    return {"rects": rects_at(t, film), "prompt": prompt_at(t, film), "texts": words_at(t, film),
            "marks": [mark for name, thing in things_at(t, film).items() for mark in marks_of(name, thing)]}


# ---------------------------------------------------------------- the SVG

def shape(name):
    """A thing drawn around (0, 0)."""
    def points(way):
        return " ".join(f"{num(x)} {num(y)}" for x, y in way)
    if name in SIGNS:
        return (f'<polyline points="{points(SIGNS[name])}" fill="none" stroke="{INK}" stroke-width="{STROKE}" '
                'stroke-linecap="round" stroke-linejoin="round"/>')
    if name == "pointer":
        return f'<polygon points="{points(ARROW)}" fill="{TEXT}" stroke="{INK}" stroke-width="3.5" stroke-linejoin="round"/>'
    return task_mark() if name.startswith("task") else tick_mark()


def draw_things(loop):
    out, tracks = [], [things_at(t, False) for t in loop.times]
    for name in tracks[0]:
        track = unseen_still([things[name] for things in tracks])
        first, shown = track[0], loop.animate("opacity", [thing["opacity"] for thing in track], 0.03)
        place = f'transform="translate({num(first["x"])} {num(first["y"])})" opacity="{num(first["opacity"])}"'
        move = loop.transform("translate", [(thing["x"], thing["y"]) for thing in track])
        if name.startswith("ring"):
            inside = (f'<circle r="{num(first["radius"])}" fill="none" stroke="{INK}" stroke-width="3">'
                      f'{loop.animate("r", [thing["radius"] for thing in track])}</circle>')
        else:
            inside = (f'<g transform="scale({num(first["scale"])})">{loop.transform("scale", [(thing["scale"],) for thing in track], 0.01)}'
                      f'{shape(name)}</g>')
        out.append(f"<g {place}>{move}{shown}{inside}</g>")
    return out


def make_orchestrator(folder):
    loop = Loop(DURATION)
    rects = list(zip(*(rects_at(t, False) for t in loop.times)))
    words = list(zip(*(words_at(t, False) for t in loop.times)))
    prompts = [prompt_at(t, False) for t in loop.times]
    body = []
    for track in rects:
        track = unseen_still(track)
        r = track[0]
        inside = "".join(loop.animate(name, [box[key] for box in track], error) for name, key, error in (
            ("x", "x", 0.25), ("y", "y", 0.25), ("width", "w", 0.25), ("height", "h", 0.25), ("rx", "r", 0.4), ("opacity", "opacity", 0.03)))
        body.append(rect(r["x"], r["y"], r["w"], r["h"], r["color"], r["r"], extra=f'opacity="{num(r["opacity"])}"', inside=inside))
    p = prompts[0]
    body.append(f'<g transform="translate({num(p["x"])} {num(p["y"])})">{loop.transform("translate", [(q["x"], q["y"]) for q in prompts])}'
                f'{prompt(0, 0, SCALE, cursor_inside=loop.animate("opacity", [q["cursor_opacity"] for q in prompts], 0.02))}</g>')
    for track in words:
        track = unseen_still(track)
        w = track[0]
        body.append(text(w["x"], w["y"], w["words"], w["size"], w["color"], w["anchor"], extra=f'opacity="{num(w["opacity"])}"',
                         inside=loop.animate("x", [q["x"] for q in track]) + loop.animate("y", [q["y"] for q in track])
                         + loop.animate("opacity", [q["opacity"] for q in track], 0.03)))
    body += draw_things(loop)
    desc = ("One orchestrator on the left, three workers on the right. A pointer clicks the plus button in the orchestrator: the workers make room "
            "and a fourth one opens. The orchestrator sends a task to each of the four workers, and each returns a green tick. "
            "A click on minus closes the fourth worker again.")
    picture = svg(WIDTH, HEIGHT, "Mosaic: an orchestrator and its workers", desc, "\n".join(body))
    Path(folder, "orchestrator.svg").write_text(picture, encoding="utf-8")


# ---------------------------------------------------------------- tests

def check_version(film):
    """No overlaps, everything in the card, nothing covers a word, the loop closes."""
    name, length = ("film", FILM_DURATION) if film else ("svg", DURATION)
    close, edge, free, apart, together = (1e9, 0, ""), 1e9, (1e9, 0, ""), (1e9, 0, ""), 0
    before = frame(0, film)
    for n in range(round(length * 120) + 1):
        t = n / 120
        picture = frame(t, film)
        panes, words = motion.seen(picture), [w for w in picture["texts"] if w["opacity"] > 0]
        for i, a in enumerate(panes):
            x1, y1, x2, y2 = motion.edges(a)
            edge = min(edge, x1, y1, WIDTH - x2, HEIGHT - y2)
            for b in panes[i + 1:]:
                close = min(close, (max(motion.apart(a, b)), t, f"{a['id']} and {b['id']}"))
            if words and words[-1]["words"] == WORD["words"]:
                assert x2 < words[-1]["x"] - 20, f"{a['id']} reaches the word at {t:.2f}"
        pieces, ticks = {}, 0
        for mark in picture["marks"]:
            if not mark["opacity"]:
                continue
            points = mark.get("points") or [(mark["x"], mark["y"]), (mark["x"] + mark["w"], mark["y"] + mark["h"])]
            xs, ys, more = [x for x, _ in points], [y for _, y in points], mark.get("width", 0) / 2
            box = {"x": min(xs) - more, "y": min(ys) - more, "w": max(xs) - min(xs) + 2 * more, "h": max(ys) - min(ys) + 2 * more}
            x1, y1, x2, y2 = motion.edges(box)
            assert min(x1, y1, WIDTH - x2, HEIGHT - y2) > 4, f"{mark['id']} leaves the card"
            if not mark["id"].startswith("ring"):
                for w in words:                             # about 0.62 of the size per letter
                    wide = w.get("length", 0.62 * w["size"] * len(w["words"]))
                    word = {"x": w["x"] - wide / 2, "y": w["y"] - 0.75 * w["size"], "w": wide, "h": 0.8 * w["size"]}
                    free = min(free, (max(motion.apart(box, word)), t, f"{mark['id']} and {w['words']}"))
                if not mark["id"].startswith("pointer"):
                    pieces.setdefault(mark["id"].split()[0], box)       # the first mark of a thing is its largest
                    ticks += mark["id"].endswith("box") and mark["opacity"] == 1 and abs(box["x"] + box["w"] / 2 - PLACES[0][0]) < 2
        together += (ticks == 4) / 120
        for one, two in itertools.combinations(pieces, 2):
            if one[4:] != two[4:]:                          # a tick takes the place of its own task
                apart = min(apart, (max(motion.apart(pieces[one], pieces[two])), t, f"{one} and {two}"))
        for a, b in zip(before["rects"], picture["rects"]):
            assert not (a["opacity"] and b["opacity"]) or max(abs(a[k] - b[k]) for k in "xywh") < 40, f"{a['id']} jumps at {t:.2f}"
        for a, b in zip(before["marks"], picture["marks"]):
            if a["opacity"] and b["opacity"] and "points" in a:
                assert math.dist(a["points"][0], b["points"][0]) < 25, f"{a['id']} jumps at {t:.2f}"
        before = picture
    assert close[0] > 0 and free[0] > 0 and apart[0] > 0 and edge >= 24, (close, free, apart, edge)
    assert frame(0, film) == frame(length, film), "the loop does not close"
    last, first = frame(length - 1e-4, film), frame(0, film)
    for kind in ("rects", "texts", "marks"):
        for a, b in zip(last[kind], first[kind]):
            assert abs(a["opacity"] - b["opacity"]) < 1e-3, f"{a} jumps at the loop point"
            assert not a["opacity"] or all(abs(a[k] - b[k]) < 1e-3 for k in ("x", "y", "w", "h") if k in a), f"{a} moves at the loop point"
    print(f"{name}: {length:g} s; panes at least {close[0]:.1f} units apart ({close[1]:.2f} s, {close[2]}), {edge:.0f} to the card's edge; "
          f"pieces at least {free[0]:.0f} from words ({free[1]:.2f} s, {free[2]})")
    print(f"   pieces and signs at least {apart[0]:.1f} units apart ({apart[1]:.2f} s, {apart[2]}); all four ticks home for {together:.2f} s")


def check():
    for film in (False, True):
        check_version(film)
        late, length = (SHIFT, FILM_DURATION) if film else (0, DURATION)
        digits = []
        for n in range(round(length * 120)):                # never two digits at once
            shown = [w["opacity"] for w in frame(n / 120, film)["texts"] if w["words"] in "34"]
            assert min(shown) == 0, "two digits at once"
        for s, wanted, workers in ((COME, "3", 3), (SEND, "4", 4), (MINUS, "4", 4), (REMOVE + 1.25, "3", 3)):
            picture = frame(s + late, film)
            shown = [w["words"] for w in picture["texts"] if w["words"] in "34" and w["opacity"] == 1]
            assert shown == [wanted], f"digit {shown} at {s}"
            digits += shown
            panes = [r for r in motion.seen(picture) if r["id"] != CLAY]
            rows = sorted((r["y"], r["h"]) for r in panes)
            assert len(panes) == workers and all(abs(b[0] - a[0] - a[1] - GAP) < 1e-6 for a, b in zip(rows, rows[1:])), f"panes at {s}"
        for click, sign in ((PLUS, "plus"), (MINUS, "minus")):
            marks = {m["id"]: m for m in frame(click + late, film)["marks"]}
            tip, (x, y) = marks["pointer"]["points"][0], button(sign)
            assert math.dist(tip, (x, y)) < 12 and marks["pointer"]["opacity"] == 1, f"the pointer misses {sign}"
        print(f"   digits {' '.join(digits)}; tip {math.dist(tip, (x, y)):.1f} units from the middle of the sign at both clicks")
    rest = FILM_DURATION - (CLOSE + LONG + 0.25) + OPEN
    for t in (CLOSE + LONG + 0.25, FILM_DURATION - 1e-6, 0, OPEN):
        picture = frame(t, True)
        assert len(motion.seen(picture)) == 7 and picture["texts"][-1]["opacity"] == 1
        for r in picture["rects"]:
            assert all(abs(a - b) < 1e-6 for a, b in zip(motion.edges(r), LOGOTYPE[r["id"]])), f"{r['id']} is not as in the logo"
    print(f"orchestrator OK: logo and word at rest for {rest:.2f} s in the film")


if __name__ == "__main__":
    check()
