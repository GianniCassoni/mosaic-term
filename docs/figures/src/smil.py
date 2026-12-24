"""Turns sampled motion into short SMIL animations: few key times, straight lines between them. Also the small marks that travel."""
from style import INK, SAGE, TEXT, num

ERROR = 0.25                                    # the curves are drawn with as few straight pieces as this many units allow


def thin_out(values, error):
    """Indexes of the samples to keep, so that straight lines between them stay within error of all samples."""
    keep, stack = {0, len(values) - 1}, [(0, len(values) - 1)]
    while stack:
        a, b = stack.pop()
        slope = (values[b] - values[a]) / (b - a)
        off, worst = max(((abs(values[n] - values[a] - slope * (n - a)), n) for n in range(a + 1, b)), default=(0, 0))
        if off > error:
            keep.add(worst)
            stack += [(a, worst), (worst, b)]
    return sorted(keep)


class Loop:
    """Animations of one figure that repeats after `duration` seconds. Sample every value at self.times."""

    def __init__(self, duration, rate=240):
        self.duration, self.steps = duration, round(duration * rate)
        self.times = [n * duration / self.steps for n in range(self.steps)] + [duration]

    def timing(self, kept):
        times = ";".join(f"{n / self.steps:.5f}".rstrip("0").rstrip(".").removeprefix("0") or "0" for n in kept)
        return f'keyTimes="{times}" dur="{self.duration:g}s" repeatCount="indefinite"'

    def animate(self, name, values, error=ERROR):
        """One <animate>, or nothing if the value never changes."""
        if max(values) - min(values) < 0.005:
            return ""
        kept = thin_out(values, error)
        return f'<animate attributeName="{name}" values="{";".join(num(values[n]) for n in kept)}" {self.timing(kept)}/>'

    def transform(self, kind, points, error=ERROR):
        """The same for a transform (translate, scale) with one or two numbers."""
        kept = sorted(set().union(*(thin_out(values, error) for values in zip(*points))))
        values = ";".join(" ".join(f"{v:.3f}".rstrip("0").rstrip(".") for v in points[n]) for n in kept)
        return f'<animateTransform attributeName="transform" type="{kind}" values="{values}" {self.timing(kept)}/>'


# What travels between panes, drawn around (0, 0): a task is a small pale rectangle, a finished one a dark square with a green tick.
# The dark edge keeps both visible on every color.
TASK = {"w": 32, "h": 20, "r": 5, "fill": TEXT, "edge": INK, "edge_width": 4}
TICK = {"w": 32, "h": 32, "r": 7, "fill": INK, "points": ((-7, 0.5), (-2, 6), (7.5, -5.5)), "color": SAGE, "width": 4.5}


def task_mark():
    w, h = TASK["w"], TASK["h"]
    return (f'<rect x="{num(-w / 2)}" y="{num(-h / 2)}" width="{w}" height="{h}" rx="{TASK["r"]}" fill="{TASK["fill"]}" '
            f'stroke="{TASK["edge"]}" stroke-width="{TASK["edge_width"]}"/>')


def tick_mark():
    w, h = TICK["w"], TICK["h"]
    points = " ".join(f"{num(x)} {num(y)}" for x, y in TICK["points"])
    return (f'<rect x="{num(-w / 2)}" y="{num(-h / 2)}" width="{w}" height="{h}" rx="{TICK["r"]}" fill="{TICK["fill"]}"/>'
            f'<polyline points="{points}" fill="none" stroke="{TICK["color"]}" stroke-width="{TICK["width"]}" '
            f'stroke-linecap="round" stroke-linejoin="round"/>')
