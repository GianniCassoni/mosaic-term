"""super.svg: how work runs through superMosaic. Planner -> team leads -> workers, and the finished ones back as ticks.

The panes stand still, only small marks travel. `python3 supermosaic.py` tests the choreography.
"""
import math
import sys
from pathlib import Path

sys.dont_write_bytecode = True
import motion
from smil import TASK, TICK, Loop, task_mark, tick_mark
from style import EDGE, INK, LOGO, num, prompt, rect, svg, text

WIDTH, HEIGHT, DURATION = 1200, 600, 12
AREA = (72, 36, 1056, 528)                      # x, y, w, h of everything
APART, INSIDE = 26, 10                          # gap between the groups; inside a group, also around its panes
PLATE = "#2a2926"                               # what a team lies on
PROMPT_SCALE = 3.6
TEAMS = (("ochre", "mauve"), ("sage", "sand"), ("blue", "teal"))
BESIDE = 60                                     # a mark stops this far inside a lead's side, next to the words
IN_WORKER = 44                                  # and this far inside a worker
MARGIN = 3                                      # a pane that receives something stretches at most this far to each side

FADE = 0.15                                     # seconds in which a mark comes or goes
EASE = (0.5, 0, 0.3, 1)                          # as in orchestrator.svg
LONG, SHORT = 0.95, 0.7                         # seconds between planner and leads, between leads and workers
START, STAGGER = 1.2, 0.12
# When the three workers of each team are done. The second team is first.
DONE = ((5.2, 5.75, 6.25), (4.9, 5.4, 5.9), (5.5, 6.1, 6.65))


# ---------------------------------------------------------------- panes

def layout():
    """(plates, panes): plates as [(x, y, w, h)], panes as {id: (x, y, w, h, radius, color)}. Proportions of layouts/super.yaml."""
    left, top, width, height = AREA
    (x1, w1), (x2, w2) = motion.cut(left, width, APART, (36, 64))
    plates, panes = [], {"planner": (x1, top, w1, height, 16, "clay")}
    for team, (y, h) in enumerate(motion.cut(top, height, APART, (1, 1, 1))):
        plates.append((x2, y, w2, h))
        (lx, lw), (wx, ww) = motion.cut(x2 + INSIDE, w2 - 2 * INSIDE, INSIDE, (62, 38))
        panes[f"lead{team}"] = (lx, y + INSIDE, lw, h - 2 * INSIDE, 10, TEAMS[team][0])
        for n, (wy, wh) in enumerate(motion.cut(y + INSIDE, h - 2 * INSIDE, INSIDE, (1, 1, 1))):
            panes[f"worker{team}{n}"] = (wx, wy, ww, wh, 8, TEAMS[team][1])
    return plates, panes


PLATES, PANES = layout()


def labels():
    """[(words, x, y of the baseline, size), ...]; the planner's stands between the ways of the marks."""
    out = []
    for name, (x, y, w, h, _, _) in PANES.items():
        words, size = {"p": ("Planner", 42), "l": ("Team lead", 32), "w": ("Worker", 24)}[name[0]]
        middle = (PLATES[1][1] + PLATES[1][3] / 2 + PLATES[2][1] + PLATES[2][3] / 2) / 2 if name == "planner" else y + h / 2
        out.append((words, x + w / 2, middle + 0.36 * size, size))
    return out


LABELS = labels()


# ---------------------------------------------------------------- marks

def travels():
    """[(kind, start, seconds, from pane, to pane, (x, y) of the start, (x, y) of the end), ...]"""
    out = []
    planner = PANES["planner"][0] + PANES["planner"][2] / 2
    for team in range(3):
        x, y, w, h, _, _ = PANES[f"lead{team}"]
        lead, middle = f"lead{team}", y + h / 2
        home, left, right = (planner, middle), (x + BESIDE, middle), (x + w - BESIDE, middle)
        out.append(("task", START + STAGGER * team, LONG, "planner", lead, home, left))
        for n in range(3):
            name = f"worker{team}{n}"
            wx, wy, _, wh, _, _ = PANES[name]
            place = (wx + IN_WORKER, wy + wh / 2)
            # all three leave together: one piece splits into three
            out.append(("task", START + LONG + 0.5 + STAGGER * team, SHORT, lead, name, right, place))
            out.append(("tick", DONE[team][n], SHORT, name, lead, place, right))
        out.append(("tick", DONE[team][2] + SHORT + 0.35, LONG, lead, "planner", left, home))
    return sorted(out, key=lambda travel: travel[1])


TRAVELS = travels()
TICKED = {travel[3]: travel[1] for travel in TRAVELS if travel[0] == "tick" and travel[3][0] == "w"}       # when the tick of a worker leaves


def mark_at(travel, t):
    """(x, y, scale, opacity) of one mark. It fades in before it leaves and out after it has arrived;
    a worker's task stays while it is worked on, then the tick takes its place."""
    kind, start, seconds, _, goal, (x0, y0), (x1, y1) = travel
    gone = TICKED[goal] - FADE if kind == "task" and goal in TICKED else start + seconds + FADE
    if t < start - FADE or t > gone:
        return x0, y0, 0.6, 0
    way = motion.bezier(min(max((t - start) / seconds, 0), 1), EASE)
    shown = min(max(min(t - start + FADE, gone - t) / FADE, 0), 1)
    shown = shown * shown * (3 - 2 * shown)
    return x0 + (x1 - x0) * way, y0 + (y1 - y0) * way, 0.6 + 0.4 * shown, shown


def answers():
    """{pane: [(second, seconds, units), ...]}: small stretches. The planner answers once, when it has all three."""
    out = {}
    for kind, start, seconds, _, goal, _, _ in TRAVELS:
        if goal != "planner":
            out.setdefault(goal, []).append((start + seconds - 0.05, 0.4, 2 if kind == "tick" else 2.5))
    out["planner"] = [(max(t[1] + t[2] for t in TRAVELS) + 0.05, 0.6, MARGIN)]
    return out


ANSWERS = answers()


def pane_at(name, t):
    """(x, y, w, h) at second t."""
    x, y, w, h, _, _ = PANES[name]
    more = max([units * math.sin(math.pi * motion.bezier((t - at) / seconds, (0.3, 0.3, 0.6, 1)))
                for at, seconds, units in ANSWERS[name] if at < t < at + seconds] or [0])
    return x - more, y - more, w + 2 * more, h + 2 * more


def cursor_at(t):
    """The cursor blinks while everything rests, as in hero.svg."""
    return min(motion.line([(0, 1), (off, 1), (off + 0.07, 0), (off + 0.27, 0), (off + 0.34, 1), (DURATION, 1)], t) for off in (0.4, 9.7, 10.9))


# ---------------------------------------------------------------- drawing

def make_super(folder):
    loop = Loop(DURATION)
    body = [rect(x, y, w, h, PLATE, 14, f'stroke="{EDGE}"') for x, y, w, h in PLATES]
    for name, (x, y, w, h, r, color) in PANES.items():
        track = [pane_at(name, t) for t in loop.times]
        inside = "".join(loop.animate(key, [box[n] for box in track], 0.15) for n, key in enumerate(("x", "y", "width", "height")))
        body.append(rect(x, y, w, h, LOGO[color][5], r, inside=inside))
    x, y = PANES["planner"][:2]
    body.append(prompt(x, y, PROMPT_SCALE, cursor_inside=loop.animate("opacity", [cursor_at(t) for t in loop.times], 0.02)))
    body += [text(x, y, words, size, INK, "middle") for words, x, y, size in LABELS]
    for travel in TRAVELS:
        track = [mark_at(travel, t) for t in loop.times]
        x, y, scale, _ = track[0]
        body.append(f'<g opacity="0" transform="translate({num(x)} {num(y)})">{loop.animate("opacity", [p[3] for p in track], 0.03)}'
                    f'{loop.transform("translate", [p[:2] for p in track])}'
                    f'<g transform="scale({scale})">{loop.transform("scale", [(p[2],) for p in track], 0.02)}'
                    f'{task_mark() if travel[0] == "task" else tick_mark()}</g></g>')
    desc = ("One planner, three team leads and nine workers, each team on its own plate. The planner sends a task to every team lead, and every team lead "
            "sends tasks to its three workers. Finished tasks come back as green ticks: from the workers to their lead, then from each lead to the planner.")
    Path(folder, "super.svg").write_text(svg(WIDTH, HEIGHT, "superMosaic: a planner and three teams", desc, "\n".join(body)), encoding="utf-8")


# ---------------------------------------------------------------- tests

def overlap(a, b):
    return min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]) > 0 and min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]) > 0


def inside(a, b):
    return a[0] >= b[0] and a[1] >= b[1] and a[0] + a[2] <= b[0] + b[2] and a[1] + a[3] <= b[1] + b[3]


def word_box(label):
    """Generous box around a label: 0.62 of the size for each letter."""
    words, x, y, size = label
    wide = 0.62 * size * len(words)
    return x - wide / 2, y - 0.8 * size, wide, 1.05 * size


def check():
    card, words = (24, 24, WIDTH - 48, HEIGHT - 48), [word_box(label) for label in LABELS]
    assert all(any(inside(word, pane[:4]) for pane in PANES.values()) for word in words), "a label is wider than its pane"
    most, nearest = 0, 1e9
    for step in range(DURATION * 120 + 1):
        t = step / 120
        panes = {name: pane_at(name, t) for name in PANES}
        boxes = list(panes.items())
        for n, (a, box) in enumerate(boxes):
            assert inside(box, card), f"{a} leaves the card at {t:.2f}"
            home = [plate for plate in PLATES if overlap(plate, box)]
            assert not home if a == "planner" else len(home) == 1 and inside(box, home[0]), f"{a} is not on its plate at {t:.2f}"
            assert not any(overlap(box, other) for _, other in boxes[n + 1:]), f"{a} overlaps at {t:.2f}"
        marks = []
        for travel in TRAVELS:
            x, y, scale, opacity = mark_at(travel, t)
            if opacity:
                look = TASK if travel[0] == "task" else TICK
                w, h = look["w"] + look.get("edge_width", 0), look["h"] + look.get("edge_width", 0)
                marks.append((travel, (x - w * scale / 2, y - h * scale / 2, w * scale, h * scale)))
        most = max(most, len(marks))
        for n, (travel, mark) in enumerate(marks):
            assert not any(overlap(mark, word) for word in words), f"a mark covers a word at {t:.2f}"
            for other, box in marks[n + 1:]:                # only the tasks of one lead start on the same spot
                assert travel[:4] == other[:4] or not overlap(mark, box), f"two marks overlap at {t:.2f}"
    assert most <= 9, f"{most} marks at once"
    for travel in TRAVELS:
        _, start, seconds, source, goal, _, _ = travel
        for name, moment in ((source, start), (goal, start + seconds)):
            px, py, pw, ph, _, _ = PANES[name]
            x, y, _, opacity = mark_at(travel, moment)
            assert opacity == 1 and min(abs(x - px - pw / 2), abs(y - py - ph / 2)) < 1e-6 and px < x < px + pw, f"mark misses {name}"
    arrive = {}
    for kind, start, seconds, source, goal, _, _ in TRAVELS:                     # nobody passes on what it does not have yet
        arrive.setdefault((kind, goal), []).append(start + seconds)
    for kind, start, _, source, goal, _, _ in TRAVELS:
        needed = arrive.get(("task" if source[0] == "w" else kind, source), []) if source != "planner" else []
        assert all(start >= moment for moment in needed), f"{source} is too early for {goal}"
    for name in PANES:
        assert pane_at(name, 0) == pane_at(name, DURATION) == PANES[name][:4], "jump at the loop point"
    assert all(mark_at(travel, t)[3] == 0 for travel in TRAVELS for t in (0, DURATION)) and cursor_at(0) == cursor_at(DURATION) == 1
    first, last = TRAVELS[0][1], max(travel[1] + travel[2] for travel in TRAVELS)
    print(f"superMosaic OK: {DURATION} s, marks travel {first:.2f}-{last:.2f} s, at most {most} at once, "
          f"rest {DURATION - ANSWERS['planner'][0][0] - ANSWERS['planner'][0][1] + first - FADE:.2f} s over the loop point")


if __name__ == "__main__":
    check()
