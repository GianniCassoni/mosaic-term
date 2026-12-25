"""telegram.svg: how to follow the agents from the phone, in four fields. A still picture, made to be read on a phone too."""
from pathlib import Path

from flow import line, tip
from style import CLAY, EDGE, INK, MUTED, OCHRE, PAGE, SAGE, SAND, TEXT, num, rect, svg, text

WIDTH, HEIGHT = 840, 632
LEFT, RIGHT = 44, 452                   # where the fields of the two columns start
WORDS = 24                              # nothing smaller: at 390 px this is still 11 px
PHONE, LAPTOP = (160, 190), (300, 190)
PANE_LINES = (0.72, 0.46, 0.84, 0.58)   # what an agent writes, as parts of the width
# The button in the title bar of a pane, on a grid of 14 x 14, as the program draws it
PLANE = (((0.5, 6.3), (13.5, 0.8), (4.6, 8.0)), ((13.5, 0.8), (10.3, 12.6), (6.6, 9.3)), ((5.0, 8.9), (6.0, 9.8), (5.2, 12.8)))


def group(x, y, body, scale=1):
    return f'<g transform="translate({num(x)} {num(y)}) scale({num(scale)})">{"".join(body)}</g>'


def plane(x, y, size, color):
    k = size / 14
    path = "".join("M" + "L".join(f"{num(x + a * k)} {num(y + b * k)}" for a, b in shape) + "z" for shape in PLANE)
    return f'<path d="{path}" fill="{color}"/>'


def pane(x, y, w, h, color, watched=None, bar=30):
    """A pane of Mosaic: a dark title bar in a colored rectangle; the paper plane is lit in the pane's own color.
    watched=None: before Telegram is connected there is no plane."""
    out = [rect(x, y, w, h, color, 6), rect(x + 4, y + 4, w - 8, bar, INK, 3)]
    if watched:
        out.append(plane(x + w - 48, y + (bar + 8 - 37) / 2, 37, color))
        step = (h - bar - 22) / len(PANE_LINES)
        out += [rect(x + 12, y + bar + 16 + n * step, (w - 24) * part, 7, INK, 3.5) for n, part in enumerate(PANE_LINES)]
    elif watched is False:
        out.append(plane(x + w - 34, y + (bar + 8 - 24) / 2, 24, MUTED))
    return "".join(out)


def phone(*inside):
    w, h = PHONE
    return [rect(1.5, 1.5, w - 3, h - 3, PAGE, 20, f'stroke="{MUTED}" stroke-width="3"'), rect(w / 2 - 18, 11, 36, 5, MUTED, 2.5), *inside]


def laptop(*inside):
    w, h = LAPTOP
    return [rect(13.5, 1.5, w - 27, h - 17, PAGE, 12, f'stroke="{MUTED}" stroke-width="3"'), *inside, rect(0, h - 12, w, 12, MUTED, 6)]


def key(x, y):
    """The token in the answer: a key with a long shaft."""
    return (f'<circle cx="{num(x + 11)}" cy="{num(y)}" r="8" fill="none" stroke="{INK}" stroke-width="5"/>'
            f'<path d="M{num(x + 20)} {num(y)}h56m-8 0v10m-14 -10v8" fill="none" stroke="{INK}" stroke-width="5" stroke-linecap="round"/>')


def make_telegram(folder):
    top, low = 96, 398                  # where the pictures of the two rows start
    titles = [(LEFT, top, "1", "Make a bot"), (RIGHT, top, "2", "Paste its token"), (LEFT, low, "3", "Send Mosaic's code"), (RIGHT, low, "4", "Watch a pane")]
    out = []
    for x, y, number, words in titles:
        out += [text(x, y - 24, number, 44, CLAY, weight=700), text(x + 40, y - 26, words, 28, TEXT, weight=600)]

    # 1: BotFather answers with a token
    pw, ph = PHONE
    out.append(group(LEFT, top, phone(rect(22, 32, 126, 44, OCHRE, 12), text(85, 62, "/newbot", WORDS, INK, "middle", 600), rect(12, 92, 112, 56, SAND, 12), key(29, 117))))
    out.append(text(LEFT + pw + 24, top + 63, "@BotFather", WORDS, TEXT))
    # 2: the dialog in Mosaic
    panes = [pane(24, 12, 122, 150, CLAY), pane(154, 12, 122, 71, SAGE), pane(154, 91, 122, 71, OCHRE)]
    dots = "".join(f'<circle cx="{num(76.5 + 21 * n)}" cy="57" r="5" fill="{TEXT}"/>' for n in range(8))
    dialog = [rect(42, 24, 216, 126, INK, 12, f'stroke="{MUTED}" stroke-width="2"'), rect(56, 38, 188, 38, PAGE, 8, f'stroke="{EDGE}" stroke-width="2"'), dots,
              rect(142, 92, 102, 42, CLAY, 8), text(193, 121.5, "NEXT", WORDS, INK, "middle", 700)]
    out.append(group(RIGHT, top, laptop('<g opacity=".4">', *panes, "</g>", *dialog)))
    # 3: the code, sent and right
    out.append(group(LEFT, low, phone(rect(22, 52, 126, 80, OCHRE, 12), text(85, 85, "/start", WORDS, INK, "middle", 600), text(85, 116, "7Kq2…", WORDS, INK, "middle", 600))))
    middle, tick = low + 92, LEFT + pw + 84
    out += [line((LEFT + pw + 14, middle), (tick - 16, middle)), tip(tick - 14, middle, "right"), rect(tick, middle - 36, 72, 72, SAGE, 14),
            f'<path d="M{tick + 19} {num(middle + 1)}l12 13l23 -27" fill="none" stroke="{INK}" stroke-width="9" stroke-linecap="round" stroke-linejoin="round"/>']
    # 4: the same pane on both
    small = 0.72
    out.append(group(RIGHT, low + PHONE[1] * (1 - small) / 2, laptop(pane(24, 12, 100, 71, CLAY, False), pane(24, 91, 100, 71, OCHRE, False), pane(132, 12, 144, 150, SAGE, True, 44)), small))
    out.append(group(RIGHT + 344 - pw * small, low + ph * (1 - small) / 2, phone(pane(8, 26, 144, 150, SAGE, True, 44)), small))

    # from field to field
    out += [line((LEFT + 250, top - 36), (RIGHT - 26, top - 36)), tip(RIGHT - 24, top - 36, "right"),
            line((LEFT + 360, low - 36), (RIGHT - 26, low - 36)), tip(RIGHT - 24, low - 36, "right"),
            line((RIGHT + 150, top + 204), (RIGHT + 150, top + 218), (LEFT + 13, top + 218), (LEFT + 13, low - 74)), tip(LEFT + 13, low - 70, "down")]
    Path(folder, "telegram.svg").write_text(svg(
        WIDTH, HEIGHT, "Follow your agents from your phone",
        "Four steps. 1: make a bot with @BotFather in Telegram. 2: paste its token into Mosaic. 3: send Mosaic's code to your bot. "
        "4: switch on the paper plane of a pane; then your phone can show a picture of that pane.", "\n".join(out)), encoding="utf-8")
