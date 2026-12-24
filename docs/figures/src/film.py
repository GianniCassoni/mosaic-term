"""mosaic.mp4 and mosaic.gif: the motion of hero.svg, drawn in plain Python and encoded by ffmpeg."""
import concurrent.futures
import functools
import math
import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path

import motion
from style import INK, TILE

FONTS = ["Inter", "Ubuntu", "Helvetica Neue", "DejaVu Sans", "Arial", "Liberation Sans"]
PROCESSES = 10      # that draw; ffmpeg and this program come on top
SHUTTER = .2      # motion blur: part of the frame time during which the picture is exposed
FAST = 4            # pixels per frame; slower frames stay sharp
STEP = 2.5          # pixels between two exposures at most, otherwise single copies would show
PHASES = 4          # words are placed on quarter pixels
LAST = {}           # the picture this process drew last


# ---------------------------------------------------------------- pixels
# A frame is (bytearray of rgb24, width, height). A mask is (left, top, width, coverages 0..1), left and top as seen from its origin.

def rgb(color):
    return bytes.fromhex(color.lstrip("#"))


def mix(data, at, color, alpha):
    for i in range(3):
        data[at + i] = round(data[at + i] + (color[i] - data[at + i]) * alpha)


def run(data, start, end, color, alpha):
    """Blend one color over the bytes start..end of a row."""
    if end <= start:
        return
    if alpha >= .999:
        data[start:end] = color * ((end - start) // 3)
        return
    for i in range(3):
        table = bytes(round(old + (color[i] - old) * alpha) for old in range(256))
        data[start + i:end:3] = data[start + i:end:3].translate(table)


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


def draw_mask(frame, mask, x, y, color, alpha):
    """Blend a mask with its origin at the whole pixel x, y."""
    data, width, height = frame
    left, top, columns, cover = mask
    for index, amount in enumerate(cover):
        if amount:
            row, column = divmod(index, columns)
            px, py = x + left + column, y + top + row
            if 0 <= px < width and 0 <= py < height:
                mix(data, (py * width + px) * 3, color, amount * alpha)


def draw_prompt(frame, x, y, scale, cursor):
    """The `>` of style.prompt (three points, round ends) and its cursor bar."""
    data, width, height = frame
    color, half = rgb(INK), 2.5 * scale
    points = [(x + a * scale, y + b * scale) for a, b in ((10, 12), (20, 21), (10, 30))]

    def distance(px, py, a, b):
        ax, ay, bx, by = *a, b[0] - a[0], b[1] - a[1]
        along = min(1, max(0, ((px - ax) * bx + (py - ay) * by) / (bx * bx + by * by)))
        return math.hypot(px - ax - along * bx, py - ay - along * by)

    for py in range(max(0, int(points[0][1] - half - 1)), min(height, int(points[2][1] + half + 2))):
        for px in range(max(0, int(points[0][0] - half - 1)), min(width, int(points[1][0] + half + 2))):
            near = min(distance(px + .5, py + .5, points[0], points[1]), distance(px + .5, py + .5, points[1], points[2]))
            amount = min(1, half + .5 - near)
            if amount > 0:
                mix(data, (py * width + px) * 3, color, amount)
    draw_rect(frame, x + 24 * scale, y + 27 * scale, 16 * scale, 5 * scale, 2 * scale, color, cursor)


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
    return -pad, -2 * pad, columns, [level / 255 for level in grey]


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

def draw(t, width, height):
    """The picture at second t: background to the edges, the 1200 wide picture scaled to full width and centered."""
    scale, top = width / motion.WIDTH, (height - motion.HEIGHT * width / motion.WIDTH) / 2
    picture = motion.frame(t, film=True)
    key = (repr(picture), width, height)
    if key in LAST:                                     # at rest many frames are the same
        return LAST[key]
    data = bytearray(rgb(TILE) * (width * height))
    frame = (data, width, height)
    for r in picture["rects"]:
        draw_rect(frame, r["x"] * scale, top + r["y"] * scale, r["w"] * scale, r["h"] * scale, r["r"] * scale, rgb(r["color"]), r["opacity"])
    p = picture["prompt"]
    draw_prompt(frame, p["x"] * scale, top + p["y"] * scale, p["scale"] * scale, p["cursor_opacity"])
    for item in picture["texts"]:
        if item["opacity"] > .002:
            draw_text(frame, item, scale, top)
    LAST.clear()
    LAST[key] = bytes(data)
    return LAST[key]


def places(t):
    """All edges that can be seen at second t: name -> coordinates."""
    picture = motion.frame(t, film=True)
    p = picture["prompt"]
    found = {"prompt": (p["x"], p["y"], p["x"] + 40 * p["scale"], p["y"] + 32 * p["scale"])}
    for r in picture["rects"]:
        if r["opacity"] > .002:
            found[r["id"]] = (r["x"], r["y"], r["x"] + r["w"], r["y"] + r["h"])
    for n, item in enumerate(picture["texts"]):
        if item["opacity"] > .002:
            found[n] = (item["x"], item["y"])
    return found


def exposures(t, fps, scale):
    """The moments whose average is the frame at second t: one, or 8, 16, 32 when something moves fast."""
    shutter = SHUTTER / fps
    before, after = places(t - shutter / 2), places(t + shutter / 2)
    way = scale * max(abs(a - b) for name in before.keys() & after.keys() for a, b in zip(before[name], after[name]))
    if way <= FAST * SHUTTER:
        return [t]
    count = 8
    while count < 32 and way / count > STEP:
        count *= 2
    return [t + shutter * ((n + .5) / count - .5) for n in range(count)]


def average(times, width, height, up=False):
    """Mean of the pictures at these moments (1, 2, 4, 8 ... of them), as one large number with a byte per color value.

    Two pictures at a time, all bytes at once: a + b = 2 (a & b) + (a ^ b). Half values go up and down in turn."""
    if len(times) == 1:
        return int.from_bytes(draw(times[0], width, height), "little")
    half = len(times) // 2
    a, b = average(times[:half], width, height, not up), average(times[half:], width, height, not up)
    if a == b:
        return a
    rest = ((a ^ b) & even_bytes(width * height * 3)) >> 1
    return (a | b) - rest if up else (a & b) + rest


@functools.lru_cache(None)
def even_bytes(count):
    return int.from_bytes(b"\xfe" * count, "little")


def draw_frame(job):
    """One frame as raw rgb24, with motion blur where something moves fast."""
    t, fps, width, height = job
    times = exposures(t, fps, width / motion.WIDTH)
    if len(times) == 1:
        return draw(t, width, height)
    return average(times, width, height).to_bytes(width * height * 3, "little")


# ---------------------------------------------------------------- files

def encode(pool, width, height, fps, options, target):
    """Draw all frames and write the file; it appears under its name only when it is complete."""
    count = round(motion.DURATION * fps)                # frame `count` would be frame 0 again: an exact loop
    jobs = [(i * motion.DURATION / count, fps, width, height) for i in range(count)]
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


def make_film(folder):
    missing = [name for tool, name in (("ffmpeg", "ffmpeg"), ("convert", "ImageMagick (convert)")) if not shutil.which(tool)]
    if missing:
        sys.exit(f"film: please install {' and '.join(missing)}")
    # Ending the program from outside cleans up as well; the drawing processes just stop.
    before = signal.signal(signal.SIGTERM, lambda *_: sys.exit("film: stopped"))
    pool = concurrent.futures.ProcessPoolExecutor(min(PROCESSES, os.cpu_count() or 1), None, signal.signal, (signal.SIGTERM, signal.SIG_DFL))
    try:
        text_width("Mosaic", 20, 500)                   # fails at once if there is no font or ImageMagick does not work
        encode(pool, 1920, 1080, 30, [
            "-vf", "scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int+full_chroma_inp,format=yuv420p",
            "-c:v", "libx264", "-crf", "16", "-preset", "slow", "-colorspace", "bt709", "-color_primaries", "bt709",
            "-color_trc", "bt709", "-movflags", "+faststart"], Path(folder, "mosaic.mp4"))
        encode(pool, 800, 450, 20, [
            "-filter_complex", "split[a][b];[a]palettegen=stats_mode=full[p];[b][p]paletteuse=dither=none:diff_mode=rectangle",
            "-loop", "0"], Path(folder, "mosaic.gif"))
    except RuntimeError as error:
        sys.exit(f"film: {error}")
    finally:
        pool.shutdown(cancel_futures=True)
        signal.signal(signal.SIGTERM, before)
