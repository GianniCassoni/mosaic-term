"""hero.svg: the logo turns into the layouts of Mosaic and back. The motion comes from motion.py."""
from pathlib import Path

import motion
from smil import ERROR, Loop
from style import num, prompt, rect, svg, text

LOOP = Loop(motion.DURATION)
animate, transform = LOOP.animate, LOOP.transform


def unseen_still(track):
    """While a rectangle is invisible it need not move: it waits where it was, and halfway jumps to where it shows up next."""
    out, seen = list(track), [n for n, box in enumerate(track) if box["opacity"]]
    around = [seen[-1] - len(track)] + seen + [seen[0] + len(track)]        # the loop goes on at both ends
    for a, b in zip(around, around[1:]):
        for n in range(max(a + 1, 0), min(b, len(track))):
            out[n] = dict(track[(a if n < (a + b) / 2 else b) % len(track)], opacity=0)
    return out


def draw_rects(pictures):
    out = []
    for n in range(len(pictures[0]["rects"])):
        track = unseen_still([picture["rects"][n] for picture in pictures])
        r = track[0]
        inside = "".join(animate(name, [box[key] for box in track], error) for name, key, error in (
            ("x", "x", ERROR), ("y", "y", ERROR), ("width", "w", ERROR), ("height", "h", ERROR), ("rx", "r", 0.4), ("opacity", "opacity", 0.03)))
        out.append(rect(r["x"], r["y"], r["w"], r["h"], r["color"], r["r"],
                        extra="" if r["opacity"] else 'opacity="0"', inside=inside))
    return out


def draw_prompt(pictures):
    track = [picture["prompt"] for picture in pictures]
    x, y, scale = (track[0][key] for key in ("x", "y", "scale"))
    blink = animate("opacity", [p["cursor_opacity"] for p in track], 0.02)
    return (f'<g transform="translate({num(x)} {num(y)})">{transform("translate", [(p["x"], p["y"]) for p in track], ERROR)}'
            f'<g transform="scale({scale:.3f})">{transform("scale", [(p["scale"],) for p in track], 0.004)}'
            f'{prompt(0, 0, cursor_inside=blink)}</g></g>')


def draw_labels(pictures):
    out = []
    for n, label in enumerate(pictures[0]["texts"]):
        track = [picture["texts"][n] for picture in pictures]
        length = f' textLength="{label["length"]}" lengthAdjust="spacingAndGlyphs"' if "length" in label else ""
        out.append(text(label["x"], motion.LABELS[n][0]["y"], label["words"], label["size"], label["color"], label["anchor"],
                        600 if length else 500, extra=f'opacity="{num(label["opacity"])}"{length}',
                        inside=animate("opacity", [p["opacity"] for p in track], 0.03) + animate("y", [p["y"] for p in track])))
    return out


def make_hero(folder):
    pictures = [motion.frame(t) for t in LOOP.times]
    body = "\n".join(draw_rects(pictures) + [draw_prompt(pictures)] + draw_labels(pictures))
    desc = ("The logo and the word Mosaic. Its seven rectangles glide into a grid of six terminals, then into one planner with three workers, "
            "then into superMosaic: a planner, three team leads and nine workers. Then they return to the logo with the word Mosaic beside it.")
    Path(folder, "hero.svg").write_text(svg(motion.WIDTH, motion.HEIGHT, "Mosaic: one window, many terminals", desc, body),
                                       encoding="utf-8")
