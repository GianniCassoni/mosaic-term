"""mosaic.mp4, mosaic.gif and orchestrator.mp4: the motion of the figures, drawn in plain Python and encoded by ffmpeg."""
import concurrent.futures
import contextlib
import functools
import math
import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path
from typing import Callable, NamedTuple

import motion
from style import INK, TILE

FONTS = ["Inter", "Ubuntu", "Helvetica Neue", "DejaVu Sans", "Arial", "Liberation Sans"]
PROCESSES = 10      # that draw; ffmpeg and this program come on top
SHUTTER = .2      # motion blur: part of the frame time during which the picture is exposed
FAST = 4            # pixels per frame; slower frames stay sharp
STEP = 2.5          # pixels between two exposures at most, otherwise single copies would show
PHASES = 4          # words are placed on quarter pixels
LAST = {}           # the picture this process drew last, and the same without its marks


class Film(NamedTuple):
    """A choreography. frame(t) gives "rects", "prompt", "texts" and perhaps "marks"; it must be a function of a module, so that it can travel to the drawing processes."""
    frame: Callable
    width: float        # size of the picture in its own units
    height: float
    duration: float     # seconds; the end is the beginning again


# ---------------------------------------------------------------- pixels
# A frame is (bytearray of rgb24, width, height). A mask is a shape's coverage: ([(x, y, length) of fully covered runs], [(x, y, amount) of the
# other pixels]), as seen from its origin.

def rgb(color):
    return bytes.fromhex(color.lstrip("#"))


def mix(data, at, color, alpha):
    for i in range(3):
        data[at + i] = round(data[at + i] + (color[i] - data[at + i]) * alpha)


@functools.lru_cache(256)
def blend_table(value, alpha):
    """New level for each old one, when this one is blended over it."""
    return bytes(round(old + (value - old) * alpha) for old in range(256))


def run(data, start, end, color, alpha):
    """Blend one color over the bytes start..end of a row."""
    if end <= start:
        return
    if alpha >= .999:
        data[start:end] = color * ((end - start) // 3)
        return
    for i in range(3):
        data[start + i:end:3] = data[start + i:end:3].translate(blend_table(color[i], alpha))


def draw_rect(frame, x, y, w, h, r, color, alpha=1.0):
    """A rounded rectangle at subpixel position, with antialiased edges and corners."""
    if alpha <= .002 or w <= 0 or h <= 0:
        return
    data, width, height = frame
    right, bottom, r = x + w, y + h, max(0, min(r, w / 2, h / 2))
    first, last = max(0, math.floor(x)), min(width, math.ceil(right))
    for py in range(max(0, math.floor(y)), min(height, math.ceil(bottom))):
        row, cy = py * width * 3, py + .5
        down = min(py + 1, bottom) - max(py, y)
        dy = max(y + r - cy, cy - bottom + r)           # above 0: this row goes through two corners
        cut = r - math.sqrt(max(0, max(0, r - .5) ** 2 - dy * dy)) if dy > 0 else 0        # full pixels start here
        solid_from = min(last, max(first, math.ceil(x + (min(r, cut + 1) if dy > 0 else 0))))
        solid_to = max(solid_from, min(last, math.floor(right - (min(r, cut + 1) if dy > 0 else 0))))
        run(data, row + solid_from * 3, row + solid_to * 3, color, down * alpha)
        for px in (*range(first, solid_from), *range(solid_to, last)):
            cx = px + .5
            dx = max(x + r - cx, cx - right + r)
            if dx > 0 and dy > 0:                       # in a corner: distance to the arc
                amount = min(1, max(0, r + .5 - math.hypot(dx, dy)))
            else:
                amount = (min(px + 1, right) - max(px, x)) * down
            if amount > 0:
                mix(data, row + px * 3, color, amount * alpha)


def pack(left, top, columns, cover):
    """The mask of a box full of coverages 0..1."""
    runs, edges = [], []
    for start in range(0, len(cover), columns):
        row, y, x = cover[start:start + columns], top + start // columns, 0
        if not any(row):
            continue
        while x < columns:
            if row[x] >= 1:
                begin = x
                while x < columns and row[x] >= 1:
                    x += 1
                runs.append((left + begin, y, x - begin))
            else:
                if row[x] > 0:
                    edges.append((left + x, y, row[x]))
                x += 1
    return runs, edges


def draw_mask(frame, mask, x, y, color, alpha):
    """Blend a mask with its origin at the whole pixel x, y."""
    data, width, height = frame
    runs, edges = mask
    for left, row, length in runs:
        if 0 <= y + row < height:
            start = (y + row) * width
            run(data, (start + max(0, x + left)) * 3, (start + min(width, x + left + length)) * 3, color, alpha)
    red, green, blue = color
    for left, row, amount in edges:
        px, py = x + left, y + row
        if 0 <= px < width and 0 <= py < height:
            at, amount = (py * width + px) * 3, amount * alpha
            a, b, c = data[at:at + 3]
            data[at:at + 3] = round(a + (red - a) * amount), round(b + (green - b) * amount), round(c + (blue - c) * amount)


def draw_prompt(frame, x, y, scale, cursor):
    """The `>` of style.prompt (three points, round ends) and its cursor bar."""
    points = tuple((x + a * scale, y + b * scale) for a, b in ((10, 12), (20, 21), (10, 30)))
    draw_mask(frame, line_mask(points, 5 * scale), 0, 0, rgb(INK), 1)
    draw_rect(frame, x + 24 * scale, y + 27 * scale, 16 * scale, 5 * scale, 2 * scale, rgb(INK), cursor)


# ---------------------------------------------------------------- marks
# Small shapes on top of the picture. Lines and areas become one mask each, so that opacity never shows where parts of them meet.

@functools.lru_cache(32)                               # what rests is drawn again and again while something else moves
def line_mask(points, width):
    """Coverage of a line through the points (pixels), with round ends and corners."""
    half, points = width / 2, points if len(points) > 1 else points * 2
    reach, full = half + .5, min(1, width)              # a line thinner than a pixel never covers one completely
    left, top = (math.floor(min(p[i] for p in points) - reach) for i in (0, 1))
    columns, rows = (math.ceil(max(p[i] for p in points) + reach) - low for i, low in ((0, left), (1, top)))
    cover = [0] * (columns * rows)
    for (ax, ay), (bx, by) in zip(points, points[1:]):
        dx, dy = bx - ax, by - ay
        square = dx * dx + dy * dy
        for py in range(math.floor(min(ay, by) - reach), math.ceil(max(ay, by) + reach)):
            low, high, cy = min(ax, bx) - reach, max(ax, bx) + reach, py + .5
            if abs(dy) > .001:                          # only the part of this row that is close to the segment
                middle, side = ax + (cy - ay) * dx / dy, reach * math.sqrt(square) / abs(dy)
                low, high = max(low, middle - side), min(high, middle + side)
            row = (py - top) * columns - left
            for px in range(math.floor(low), math.ceil(high)):
                cx = px + .5
                along = min(1, max(0, ((cx - ax) * dx + (cy - ay) * dy) / square)) if square else 0
                amount = min(full, reach - math.hypot(cx - ax - along * dx, cy - ay - along * dy))
                if amount > cover[row + px]:
                    cover[row + px] = amount
    return pack(left, top, columns, cover)


@functools.lru_cache(32)
def area_mask(points):
    """Exact coverage of a polygon (pixels) whose edges do not cross.

    Every edge adds, row by row, what it changes from one pixel to the next; the running sum of a row is the coverage."""
    left, top = (math.floor(min(p[i] for p in points)) for i in (0, 1))
    columns, rows = (math.ceil(max(p[i] for p in points)) - low + 2 for i, low in ((0, left), (1, top)))
    change = [0.0] * (columns * rows)
    for (ax, ay), (bx, by) in zip(points, (*points[1:], points[0])):
        if ay == by:
            continue
        sign, slope = 1 if by > ay else -1, (bx - ax) / (by - ay)
        first, last = min(ay, by), max(ay, by)
        for py in range(math.floor(first), math.ceil(last)):
            y1, y2 = max(py, first), min(py + 1, last)
            x1, x2 = sorted(ax + (y - ay) * slope - left for y in (y1, y2))
            height, row, done = sign * (y2 - y1), (py - top) * columns, 0
            start = max(0, math.floor(x1))
            for px in range(start, max(start + 1, math.ceil(x2))):
                # mean over the edge's height of the part of this pixel that lies right of the edge
                if x2 - x1 < 1e-9:
                    part = px + 1 - x1
                else:
                    a, b = max(x1, px), min(x2, px + 1)
                    part = ((b - a) * (px + 1 - (a + b) / 2) + max(0, a - x1)) / (x2 - x1)
                change[row + px] += height * (part - done)
                done = part
            change[row + max(start + 1, math.ceil(x2))] += height * (1 - done)
    cover = []
    for row in range(rows):
        total = 0
        for amount in change[row * columns:(row + 1) * columns]:
            total += amount
            cover.append(min(1, abs(total)) if abs(total) > 1e-6 else 0)
    return pack(left, top, columns, cover)


def draw_mark(frame, mark, scale, top):
    color, alpha = rgb(mark["color"]), min(1, mark["opacity"])
    if alpha <= .002:
        return
    if mark["kind"] == "bar":
        draw_rect(frame, mark["x"] * scale, top + mark["y"] * scale, mark["w"] * scale, mark["h"] * scale, mark["r"] * scale, color, alpha)
        return
    points = tuple((x * scale, top + y * scale) for x, y in mark["points"])
    if mark["kind"] == "line":
        if points and mark["width"] > 0:
            draw_mask(frame, line_mask(points, mark["width"] * scale), 0, 0, color, alpha)
    elif len(points) > 2:                               # "area"
        draw_mask(frame, area_mask(points), 0, 0, color, alpha)


# ---------------------------------------------------------------- text

@functools.lru_cache(None)
def find_font(weight):
    """The font file a browser would take for this weight: 600 is bold in families without a semibold."""
    style = "semibold" if weight >= 600 else "medium"
    for wanted in FONTS:
        if shutil.which("fc-match"):
            found = subprocess.run(["fc-match", "-f", "%{family}|%{file}", f"{wanted}:{style}"], capture_output=True, text=True).stdout
            family, _, file = found.partition("|")
            if wanted.lower() in family.lower() and os.path.isfile(file):
                return file
    for file in ("/System/Library/Fonts/Helvetica.ttc", "/Library/Fonts/Arial.ttf"):
        if os.path.isfile(file):
            return file
    raise RuntimeError("no usable font found (looked for " + ", ".join(FONTS) + ")")


def magick(*options):
    done = subprocess.run(["convert", *map(str, options)], capture_output=True)
    if done.returncode:                                 # a plain error, since it must travel back from a drawing process
        raise RuntimeError(f"ImageMagick failed: {done.stderr.decode(errors='replace').strip() or done.returncode}")
    return done.stdout


@functools.lru_cache(None)
def text_width(words, size, weight):
    """Width of the words in pixels, with the space the font leaves at both ends, as in SVG."""
    return int(magick("-font", find_font(weight), "-density", 72, "-pointsize", size * 8, f"label:{words}", "-format", "%w", "info:")) / 8


@functools.lru_cache(None)
def text_mask(words, size, weight, stretch, across, down):
    """Coverage of the words, moved by across and down quarter pixels: drawn larger, then averaged to pixels.

    stretch makes the letters wider or narrower; it is applied to their outlines, so they stay sharp."""
    pad = math.ceil(size)
    columns, rows = math.ceil(text_width(words, size, weight) * stretch) + 2 * pad, 3 * pad
    quoted = words.replace("\\", "\\\\").replace("'", "\\'")
    grey = magick("-size", f"{columns * PHASES}x{rows * PHASES}", "xc:black", "-fill", "white", "-font", find_font(weight), "-density", 72,
                  "-pointsize", size * PHASES, "-draw",
                  f"translate {pad * PHASES + across},{2 * pad * PHASES + down} scale {stretch},1 text 0,0 '{quoted}'",
                  "-scale", f"{columns}x{rows}!", "-colorspace", "Gray", "-depth", 8, "gray:-")
    if len(grey) != columns * rows or not any(grey):
        raise RuntimeError(f"ImageMagick could not draw the words {words!r}")
    return pack(-pad, -2 * pad, columns, [level / 255 for level in grey])


def draw_text(frame, item, scale, top):
    """A text of motion.frame(); with "length" (units) it is stretched to exactly this width, as textLength does in SVG."""
    words, size = item["words"], round(item["size"] * scale, 1)
    weight = item.get("weight", 600 if "length" in item else 500)
    width = natural = text_width(words, size, weight)
    if "length" in item:
        width = item["length"] * scale
    x = item["x"] * scale - width * {"start": 0, "middle": .5, "end": 1}[item["anchor"]]
    (px, across), (py, down) = (divmod(round(v * PHASES), PHASES) for v in (x, top + item["y"] * scale))
    mask = text_mask(words, size, weight, round(width / natural, 5), across, down)
    draw_mask(frame, mask, px, py, rgb(item["color"]), min(1, item["opacity"]))


# ---------------------------------------------------------------- frames

def draw(film, t, width, height):
    """The picture at second t: background to the edges, the film's own picture scaled to full width and centered."""
    scale, top = width / film.width, (height - film.height * width / film.width) / 2
    picture = film.frame(t)
    marks = [mark for mark in picture.get("marks", ()) if mark["opacity"] > .002]
    base = (repr([picture[part] for part in ("rects", "prompt", "texts")]), width, height, top)
    key = (*base, repr(marks))
    if key in LAST:                                     # at rest many frames are the same
        return LAST[key]
    below = LAST.get(base)                              # often only the marks move
    data = bytearray(below or rgb(TILE) * (width * height))
    frame = (data, width, height)
    if not below:
        for r in picture["rects"]:
            draw_rect(frame, r["x"] * scale, top + r["y"] * scale, r["w"] * scale, r["h"] * scale, r["r"] * scale, rgb(r["color"]), r["opacity"])
        p = picture["prompt"]
        draw_prompt(frame, p["x"] * scale, top + p["y"] * scale, p["scale"] * scale, p["cursor_opacity"])
        for item in picture["texts"]:
            if item["opacity"] > .002:
                draw_text(frame, item, scale, top)
        below = bytes(data)
    for mark in marks:
        draw_mark(frame, mark, scale, top)
    LAST.clear()
    LAST[base] = below
    LAST[key] = bytes(data) if marks else below
    return LAST[key]


def places(film, t):
    """All edges that can be seen at second t: name -> coordinates."""
    picture = film.frame(t)
    p = picture["prompt"]
    found = {"prompt": (p["x"], p["y"], p["x"] + 40 * p["scale"], p["y"] + 32 * p["scale"])}
    for r in picture["rects"]:
        if r["opacity"] > .002:
            found[r["id"]] = (r["x"], r["y"], r["x"] + r["w"], r["y"] + r["h"])
    for n, item in enumerate(picture["texts"]):
        if item["opacity"] > .002:
            found[n] = (item["x"], item["y"])
    for mark in picture.get("marks", ()):
        if mark["opacity"] > .002:
            if mark["kind"] not in ("bar", "line", "area"):
                raise RuntimeError(f"unknown kind of mark: {mark['kind']!r}")
            if mark["kind"] == "bar":
                edges = (mark["x"], mark["y"], mark["x"] + mark["w"], mark["y"] + mark["h"])
            else:
                edges = [value for point in mark["points"] for value in point]
            found["mark", mark["id"], len(edges)] = edges       # a line that gets more points cannot be compared
    return found


def exposures(film, t, fps, scale):
    """The moments whose average is the frame at second t: one, or 8, 16, 32 when something moves fast."""
    shutter = SHUTTER / fps
    before, after = places(film, t - shutter / 2), places(film, t + shutter / 2)
    way = scale * max(abs(a - b) for name in before.keys() & after.keys() for a, b in zip(before[name], after[name]))
    if way <= FAST * SHUTTER:
        return [t]
    count = 8
    while count < 32 and way / count > STEP:
        count *= 2
    return [t + shutter * ((n + .5) / count - .5) for n in range(count)]


def average(film, times, width, height, up=False):
    """Mean of the pictures at these moments (1, 2, 4, 8 ... of them), as one large number with a byte per color value.

    Two pictures at a time, all bytes at once: a + b = 2 (a & b) + (a ^ b). Half values go up and down in turn."""
    if len(times) == 1:
        return int.from_bytes(draw(film, times[0], width, height), "little")
    half = len(times) // 2
    a, b = average(film, times[:half], width, height, not up), average(film, times[half:], width, height, not up)
    if a == b:
        return a
    rest = ((a ^ b) & even_bytes(width * height * 3)) >> 1
    return (a | b) - rest if up else (a & b) + rest


@functools.lru_cache(None)
def even_bytes(count):
    return int.from_bytes(b"\xfe" * count, "little")


def draw_frame(job):
    """One frame as raw rgb24, with motion blur where something moves fast."""
    film, t, fps, width, height = job
    times = exposures(film, t, fps, width / film.width)
    if len(times) == 1:
        return draw(film, t, width, height)
    return average(film, times, width, height).to_bytes(width * height * 3, "little")


# ---------------------------------------------------------------- files

def encode(pool, film, width, height, fps, options, target):
    """Draw all frames and write the file; it appears under its name only when it is complete."""
    count = round(film.duration * fps)                # frame `count` would be frame 0 again: an exact loop
    jobs = [(film, i * film.duration / count, fps, width, height) for i in range(count)]
    part = target.with_name(f".{target.stem}.{os.getpid()}.part{target.suffix}")
    command = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{width}x{height}", "-r", str(fps), "-i", "-",
               *options, str(part)]
    frames = pool.map(draw_frame, jobs, chunksize=2)    # before ffmpeg starts: drawing processes must not inherit its input, or it never ends
    ffmpeg = subprocess.Popen(command, stdin=subprocess.PIPE)
    try:
        for data in frames:
            ffmpeg.stdin.write(data)
        ffmpeg.stdin.close()
        if ffmpeg.wait():
            raise RuntimeError(f"ffmpeg could not write {target.name}")
        os.replace(part, target)
    except BrokenPipeError:
        raise RuntimeError(f"ffmpeg stopped while writing {target.name}") from None
    finally:
        if ffmpeg.poll() is None:
            ffmpeg.kill()
            ffmpeg.wait()
        part.unlink(missing_ok=True)


@contextlib.contextmanager
def drawing_processes():
    """The pool that draws; whatever goes wrong ends in one clear line and leaves no process behind."""
    missing = [name for tool, name in (("ffmpeg", "ffmpeg"), ("convert", "ImageMagick (convert)")) if not shutil.which(tool)]
    if missing:
        sys.exit(f"film: please install {' and '.join(missing)}")
    # Ending the program from outside cleans up as well; the drawing processes just stop.
    before = signal.signal(signal.SIGTERM, lambda *_: sys.exit("film: stopped"))
    pool = concurrent.futures.ProcessPoolExecutor(min(PROCESSES, os.cpu_count() or 1), None, signal.signal, (signal.SIGTERM, signal.SIG_DFL))
    try:
        text_width("Mosaic", 20, 500)                   # fails at once if there is no font or ImageMagick does not work
        yield pool
    except RuntimeError as error:
        sys.exit(f"film: {error}")
    finally:
        pool.shutdown(cancel_futures=True)
        signal.signal(signal.SIGTERM, before)


def write_mp4(pool, film, target):
    encode(pool, film, 1920, 1080, 30, [
        "-vf", "scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int+full_chroma_inp,format=yuv420p",
        "-c:v", "libx264", "-crf", "16", "-preset", "slow", "-colorspace", "bt709", "-color_primaries", "bt709",
        "-color_trc", "bt709", "-movflags", "+faststart"], target)


def write_gif(pool, film, target):
    encode(pool, film, 800, 450, 20, [
        "-filter_complex", "split[a][b];[a]palettegen=stats_mode=full[p];[b][p]paletteuse=dither=none:diff_mode=rectangle",
        "-loop", "0"], target)


def make_film(folder):
    film = Film(functools.partial(motion.frame, film=True), motion.WIDTH, motion.HEIGHT, motion.DURATION)
    with drawing_processes() as pool:
        write_mp4(pool, film, Path(folder, "mosaic.mp4"))
        write_gif(pool, film, Path(folder, "mosaic.gif"))


def make_orchestrator_film(folder):
    import orchestrator                                 # before the pool starts, so that its processes know it

    film = Film(functools.partial(orchestrator.frame, film=True), orchestrator.WIDTH, orchestrator.HEIGHT, orchestrator.FILM_DURATION)
    with drawing_processes() as pool:
        write_mp4(pool, film, Path(folder, "orchestrator.mp4"))
