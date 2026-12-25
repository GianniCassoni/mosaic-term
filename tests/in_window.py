"""For tests that need the program's real window: runs in a process of its own (python3 -c CODE PROGRAM TESTS FOLDER STEPS), on a display that nobody sees.

CODE has a function that goes step by step while GTK works: `yield 0.2` waits so long, `yield condition` until it is true (at most 20 seconds).
"""
# ruff: noqa: E402
import importlib.machinery
import importlib.util
import json
import os
import sys
import time
import traceback

sys.dont_write_bytecode = True
if os.path.basename(sys.argv[0]) != "-c":       # a file of scenes: the program comes from outside
    sys.argv.insert(1, os.environ.pop("MOSAIC_PROGRAM"))
PROGRAM, TESTS, FOLDER = sys.argv[1:4]
import gi

for name, version in (("Gtk", "3.0"), ("Gdk", "3.0"), ("Vte", "2.91"), ("GdkPixbuf", "2.0")):
    gi.require_version(name, version)
from gi.repository import Gdk, GLib, Gtk

loader = importlib.machinery.SourceFileLoader("mosaic_term", PROGRAM)
mosaic = importlib.util.module_from_spec(importlib.util.spec_from_loader("mosaic_term", loader))
loader.exec_module(mosaic)


def window():
    app, = [w for w in Gtk.Window.list_toplevels() if isinstance(w, mosaic.Mosaic)]
    return app


def words(widget):
    found = [widget.get_text()] if isinstance(widget, Gtk.Label) else []
    for child in widget.get_children() if isinstance(widget, Gtk.Container) else []:
        found += words(child)
    return found


def every(widget, kind):
    found = [widget] if isinstance(widget, kind) else []
    for child in widget.get_children() if isinstance(widget, Gtk.Container) else []:
        found += every(child, kind)
    return found


def click(window, label="", button=None, sent=False):
    """Press and let go with the mouse, as GTK gets it; sent: by another program."""
    if not button:
        button, = [b for b in every(window, Gtk.Button) if label == " ".join(words(b)) and b.get_visible()]
    for kind in (Gdk.EventType.ENTER_NOTIFY, Gdk.EventType.BUTTON_PRESS, Gdk.EventType.BUTTON_RELEASE):
        event = Gdk.Event.new(kind)
        part = event.crossing if kind == Gdk.EventType.ENTER_NOTIFY else event.button
        part.window, part.send_event, part.time = button.get_event_window(), sent, Gdk.CURRENT_TIME
        if part is not event.crossing:
            part.button = 1
        event.set_device(Gdk.Display.get_default().get_default_seat().get_pointer())
        Gtk.main_do_event(event)


def press(widget, text="", keys=()):
    """Real key presses, as GTK gets them from the display: they go to the window of `widget` and from there to what has the focus."""
    display = Gdk.Display.get_default()
    keymap = Gdk.Keymap.get_for_display(display)
    for key in [*map(Gdk.unicode_to_keyval, map(ord, text)), *keys]:
        found, where = keymap.get_entries_for_keyval(key)
        for kind in (Gdk.EventType.KEY_PRESS, Gdk.EventType.KEY_RELEASE):
            event = Gdk.Event.new(kind)
            event.key.window, event.key.time, event.key.keyval = widget.get_toplevel().get_window(), Gdk.CURRENT_TIME, key
            if found and where:
                event.key.hardware_keycode, event.key.group = where[0].keycode, where[0].group
            event.set_device(display.get_default_seat().get_keyboard())
            Gtk.main_do_event(event)


def finish(app):
    print("ALL DONE", flush=True)
    start = time.monotonic()
    app.destroy()
    print("CLOSED", round(time.monotonic() - start, 2), flush=True)


def go(run, more, state={"until": None, "end": 0}):
    try:
        test = state["until"]
        if time.monotonic() > state["end"] and callable(test):
            raise AssertionError(f"line {run.gi_frame.f_lineno}: did not come; {more()}")
        if test is None or callable(test) and test() or not callable(test) and time.monotonic() > test:
            state["until"], state["end"] = next(run), time.monotonic() + 20
            if not callable(state["until"]):
                state["until"] += time.monotonic()
    except StopIteration:
        return False
    except BaseException:
        traceback.print_exc()
        sys.stderr.flush()
        os._exit(3)
    return True


def one_by_one(scenes, prepare, more=lambda: "", seconds=20):
    """Steps that take many scenes in turn: `yield` in them works as above, but one that fails doesn't end the others. Prints how each one ended."""
    for name, scene in scenes:
        start = time.monotonic()
        try:
            for run in (prepare(), scene()):
                for wish in run:
                    end = time.monotonic() + (seconds if callable(wish) else wish)
                    while time.monotonic() < end and not (callable(wish) and wish()):
                        yield 0.01
                    if callable(wish) and not wish():
                        raise AssertionError(f"line {run.gi_frame.f_lineno}: did not come")
        except Exception:
            print("SCENE", json.dumps([name, traceback.format_exc() + more(), round(time.monotonic() - start, 1)]), flush=True)
        else:
            print("SCENE", json.dumps([name, "", round(time.monotonic() - start, 1)]), flush=True)


def play(run, layout, more=lambda: ""):
    """Start the program with this layout and take the steps. more: what else to say when something did not come."""
    GLib.timeout_add(20, go, run, more)
    sys.argv = [PROGRAM, layout, FOLDER]
    mosaic.main()
