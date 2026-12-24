"""teams.svg: who talks to whom. task.svg: the life of one task."""
from pathlib import Path

from style import (BLUE, CLAY, EDGE, INK, MAUVE, MUTED, OCHRE, PAGE, SAGE, SAND, TEAL, TEXT, TILE,
                   num, prompt, rect, svg, text)

EASE, SPEED_UP, SLOW_DOWN = ".45 0 .2 1", ".42 0 .75 .75", ".25 .25 .3 1"
MONO = 'font-family="ui-monospace, Menlo, Consolas, \'DejaVu Sans Mono\', monospace"'
PACKET_W, PACKET_H = 28, 18


def lighter(color, part=0.28):
    """The color, mixed with white."""
    return "#" + "".join(f"{round(c + (255 - c) * part):02x}" for c in bytes.fromhex(color[1:]))


def animate(attribute, loop, keys):
    """One endless SMIL animation. keys: (seconds, value) or (seconds, value, easing of the way there)."""
    keys = [(0, keys[0][1])] + [k for k in keys if k[0] > 0]
    if keys[-1][0] < loop:
        keys.append((loop, keys[-1][1]))
    values = ";".join(k[1] if isinstance(k[1], str) else num(k[1]) for k in keys)
    times = ";".join(f"{k[0] / loop:.4f}".rstrip("0").rstrip(".") for k in keys)
    splines = ";".join(k[2] if len(k) > 2 else EASE for k in keys[1:])
    return (f'<animate attributeName="{attribute}" dur="{loop}s" repeatCount="indefinite" calcMode="spline" '
            f'values="{values}" keyTimes="{times}" keySplines="{splines}"/>')


def glow_keys(color, spans, part=0.28):
    """Keys for a color that is a little lighter during each (start, end)."""
    keys = [(0, color)]
    for start, end in spans:
        keys += [(start, color), (start + 0.35, lighter(color, part)), (end, lighter(color, part)), (end + 0.6, color)]
    return keys


def line(*points):
    path = "M" + "L".join(f"{num(x)} {num(y)}" for x, y in points)
    return f'<path d="{path}" fill="none" stroke="{MUTED}" stroke-opacity=".55" stroke-width="2" stroke-linejoin="round"/>'


def tip(x, y, way):
    """A small triangle whose point is at x, y."""
    a, b = {"right": ((-9, -6), (-9, 6)), "left": ((9, -6), (9, 6)), "up": ((-6, 9), (6, 9)), "down": ((-6, -9), (6, -9))}[way]
    return f'<path d="M{num(x)} {num(y)}l{a[0]} {a[1]}L{num(x + b[0])} {num(y + b[1])}z" fill="{MUTED}"/>'


# ---- teams.svg ---------------------------------------------------------------
def make_teams(folder):
    loop, top, height = 13, 48, 464
    you, planner, lead, worker = (48, 150), (306, 210), (624, 210), (942, 210)      # x and width of the four columns
    team_h, gap, worker_h, worker_gap = 136, 28, 40, 8
    middle = top + height / 2
    wires, packets, panes = [], [], []

    def send(start, frm, to, y, color, seconds=1.1):
        """A small rectangle from under one pane to under another; panes are drawn on top. Returns when it arrives."""
        x0, x1 = (frm[0] + frm[1] - PACKET_W - 4, to[0] + 4) if frm[0] < to[0] else (frm[0] + 4, to[0] + to[1] - PACKET_W - 4)
        move = animate("x", loop, [(0, x0), (start, x0), (start + seconds, x1)])
        packets.append(rect(x0, y - PACKET_H / 2, PACKET_W, PACKET_H, color, 4, inside=move))
        return start + seconds - 0.25

    wires.append(line((you[0] + you[1], middle), (planner[0], middle)))
    at_planner = send(0.6, you, planner, middle, TEXT)
    planner_busy, you_busy = [(at_planner, at_planner + 0.9)], []
    teams = [(OCHRE, MAUVE), (SAGE, SAND), (BLUE, TEAL)]
    last_report = 0
    for t, (lead_color, worker_color) in enumerate(teams):
        y = top + t * (team_h + gap)
        wires.append(line((planner[0] + planner[1], y + team_h / 2), (lead[0], y + team_h / 2)))
        at_lead = send(2.0 + 0.12 * t, planner, lead, y + team_h / 2, CLAY)
        back = []
        for w in range(3):
            wy = y + w * (worker_h + worker_gap)
            wires.append(line((lead[0] + lead[1], wy + worker_h / 2), (worker[0], wy + worker_h / 2)))
            begin = send(3.5 + 0.12 * t + 0.08 * w, lead, worker, wy + worker_h / 2, lead_color)
            done = 5.9 + (0.0, 0.55, 0.3, 0.7, 0.15, 0.45, 0.35, 0.1, 0.8)[3 * t + w]                # they finish one after another
            back.append(send(done, worker, lead, wy + worker_h / 2, worker_color))
            panes.append(rect(worker[0], wy, worker[1], worker_h, worker_color, 8,
                              inside=animate("fill", loop, glow_keys(worker_color, [(begin, done)]))))
            panes.append(text(worker[0] + 18, wy + 28.5, "Worker", 24, INK, weight=600))
        report = 8.2 + 0.12 * t
        last_report = max(last_report, send(report, lead, planner, y + team_h / 2, lead_color))
        panes.append(rect(lead[0], y, lead[1], team_h, lead_color, 10,
                          inside=animate("fill", loop, glow_keys(lead_color, [(at_lead, at_lead + 0.9), (min(back), report)]))))
        panes.append(text(lead[0] + 20, y + 42, "Team lead", 28, INK, weight=600))
    planner_busy.append((last_report - 0.24, last_report + 0.5))
    at_you = send(9.9, planner, you, middle, CLAY)

    panes.append(rect(planner[0], top, planner[1], height, CLAY, 10, inside=animate("fill", loop, glow_keys(CLAY, planner_busy, 0.18))))
    panes.append(prompt(planner[0] + 10, top + 8, 1.0))
    panes.append(text(planner[0] + 20, top + 94, "Planner", 32, INK, weight=600))
    panes.append(rect(you[0], middle - team_h / 2, you[1], team_h, TILE, 10, f'stroke="{MUTED}" stroke-width="2"',
                      animate("stroke", loop, glow_keys(MUTED, [(at_you, at_you + 0.9)], 0.7))))
    panes.append(text(you[0] + you[1] / 2, middle + 11, "You", 32, TEXT, "middle", 600))

    def direction(y, words, way, start, end):
        shine = animate("fill", loop, [(0, MUTED), (start, MUTED), (start + 0.5, TEXT), (end, TEXT), (end + 0.6, MUTED)])
        arrow = tip(you[0] + 12, y - 8, way) if way == "right" else tip(you[0] + 3, y - 8, way)
        return arrow + text(you[0] + 26, y, words, 26, MUTED, inside=shine)

    words = [direction(top + 24, "Tasks", "right", 0.4, 4.9), direction(top + height - 6, "Reports", "left", 5.7, 11.0)]
    body = "\n".join(wires + packets + panes + words)
    Path(folder, "teams.svg").write_text(svg(
        1200, 560, "How work flows through the teams",
        "You talk to the planner. The planner gives missions to three team leads, and each team lead gives tasks to its three "
        "workers. Reports come back the same way.", body), encoding="utf-8")


# ---- task.svg ----------------------------------------------------------------
def make_task(folder):
    loop, top, height = 17, 56, 144
    file, worker, check, passed, lead = (48, 250), (363, 150), (578, 160), (803, 110), (978, 174)     # x and width, gaps of 65
    middle, low, low_h = top + height / 2, 264, 64
    low_middle = low + low_h / 2

    def center(box):
        return box[0] + box[1] / 2

    def leaves(box):
        return box[0] + box[1] - 20

    def enters(box):
        return box[0] + 20

    # the way of the small rectangle: seconds, center x, center y, easing of the way there. Under a pane it hops to the next edge.
    way = [(0, leaves(file), middle), (0.8, leaves(file), middle), (1.9, enters(worker), middle),
           (2.4, enters(worker), middle), (2.5, leaves(worker), middle), (3.1, leaves(worker), middle), (4.2, enters(check), middle),
           (4.7, enters(check), middle), (4.8, center(check), top + height - 16), (5.3, center(check), top + height - 16),
           (6.2, center(check), low + 16), (6.4, center(check), low + 16), (6.5, enters(check), low_middle),        # first run fails
           (6.8, enters(check), low_middle), (7.8, center(worker), low_middle, SPEED_UP),
           (8.5, center(worker), top + height - 16, SLOW_DOWN),
           (8.9, center(worker), top + height - 16), (9.0, leaves(worker), middle), (9.7, leaves(worker), middle), (10.8, enters(check), middle),
           (11.2, enters(check), middle), (11.3, leaves(check), middle), (11.8, leaves(check), middle), (12.9, enters(passed), middle),
           (13.0, enters(passed), middle), (13.1, leaves(passed), middle), (13.4, leaves(passed), middle), (14.5, enters(lead), middle)]
    xs = [(k[0], k[1] - PACKET_W / 2, *k[3:]) for k in way]
    ys = [(k[0], k[2] - PACKET_H / 2, *k[3:]) for k in way]
    colors = [(0, TEXT)]
    for second, color in ((2.4, MAUVE), (4.7, CLAY), (8.9, MAUVE), (11.2, SAGE)):                         # changes while under a pane
        colors += [(second, colors[-1][1]), (second + 0.1, color)]
    hide = [(0, "1"), (15.5, "1"), (15.6, "0"), (16.8, "0"), (loop, "1")]
    packet = rect(xs[0][1], ys[0][1], PACKET_W, PACKET_H, TEXT, 4, inside=(
        animate("x", loop, xs) + animate("y", loop, ys) + animate("fill", loop, colors) + animate("opacity", loop, hide)))

    wires = [line((a[0] + a[1], middle), (b[0], middle)) + tip(b[0] - 3, middle, "right")
             for a, b in ((file, worker), (worker, check), (check, passed), (passed, lead))]
    wires.append(line((center(check), top + height), (center(check), low)) + tip(center(check), low - 3, "down"))
    wires.append(line((check[0], low_middle), (center(worker), low_middle), (center(worker), top + height)) + tip(center(worker), top + height + 3, "up"))
    wires.append(line((check[0] + check[1], low_middle), (center(lead), low_middle), (center(lead), top + height)) + tip(center(lead), top + height + 3, "up"))

    def pane(box, y, h, color, words, small="", spans=(), part=0.28, ink=INK):
        body = rect(box[0], y, box[1], h, color, 10, inside=animate("fill", loop, glow_keys(color, spans, part)) if spans else "")
        body += text(center(box), y + h / 2 + (-4 if small else 8), words, 24, ink, "middle", 600)
        return body + (text(center(box), y + h / 2 + 26, small, 20, ink, "middle") if small else "")

    panes = [rect(file[0], top, file[1], height, PAGE, 10, f'stroke="{MUTED}" stroke-width="2"'),
             text(file[0] + 20, top + 37, "Task file", 24, TEXT, weight=600)]
    for i, words in enumerate(("Goal: fix login", "Files: src/login/", "Check: npm test")):
        panes.append(text(file[0] + 20, top + 70 + 27 * i, words, 20, MUTED, extra=MONO))
    panes += [pane(worker, top, height, MAUVE, "Worker", "does the task", [(1.6, 3.1), (8.2, 9.7)]),
              pane(check, top, height, EDGE, "Check runs", "npm test", [(3.9, 5.3), (10.5, 11.8)], 0.14, TEXT),
              pane(passed, top, height, SAGE, "Passed", "", [(12.6, 13.5)]),
              pane(lead, top, height, OCHRE, "Team lead", "gets the report", [(14.2, 15.4)]),
              pane(check, low, low_h, CLAY, "Failed", "", [(5.9, 6.9)])]
    words = [text(center(worker) - 22, low_middle - 5, "Back to the worker,", 20, TEXT, "end"),
             text(center(worker) - 22, low_middle + 22, "at most twice", 20, TEXT, "end"),
             text(check[0] + check[1] + 24, low_middle + 32, "Still failing: the team lead steps in", 20, TEXT),
             text(file[0], 384, "You approve each check command before it first runs.", 20, MUTED)]
    body = "\n".join(wires + [packet] + panes + words)
    Path(folder, "task.svg").write_text(svg(
        1200, 420, "The life of a task",
        "A task file goes to a worker. When the worker reports, the check command runs. Passed: the report goes to the team lead. "
        "Failed: the task goes back to the worker, at most twice; then the team lead steps in.", body), encoding="utf-8")
