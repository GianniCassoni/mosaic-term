"""The Telegram bot: who may do what from the phone, what leaves this computer, and what every error looks like.

The other side is fake_telegram.py on 127.0.0.1. Nothing here knows a real token, and a connection to anywhere else is an error.
"""
import concurrent.futures
import contextlib
import copy
import functools
import glob
import io
import itertools
import json
import os
import re
import shutil
import socket
import ssl
import stat
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
import urllib.parse
from unittest import mock

from fake_telegram import BOT, OTHER_TOKEN, STRANGER, TOKEN, USER, FakeTelegram
from helpers import PRETEND, PROGRAM, TEMP, QuestionCase, Widget, mosaic
from test_window import display, surroundings

import cairo  # noqa: E402      (after helpers, which skips these tests when GTK is missing)
import side_by_side

load_tests = side_by_side.load_tests

PUBLIC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ELSEWHERE = []                                  # where anything wanted to connect to, outside this computer


def setUpModule():
    real, look_up = socket.socket.connect, socket.getaddrinfo

    def connect(self, address):
        if self.family != socket.AF_UNIX and address[0] != "127.0.0.1":
            ELSEWHERE.append(address)
            raise OSError("the tests connect to 127.0.0.1 only")
        return real(self, address)

    def getaddrinfo(host, *args, **options):
        if host not in ("127.0.0.1", "localhost"):
            ELSEWHERE.append(host)
            raise OSError("the tests look up no names")
        return look_up(host, *args, **options)
    for patch in (mock.patch.object(socket.socket, "connect", connect), mock.patch.object(socket, "getaddrinfo", getaddrinfo)):
        patch.start()
        unittest.addModuleCleanup(patch.stop)


def tearDownModule():
    assert not ELSEWHERE, f"the program wanted to connect to {ELSEWHERE}"


class NothingPersonal(unittest.TestCase):
    """Everybody who downloads Mosaic has their own bot: no names, ids, tokens, bot names or paths of anybody in it."""
    # a pattern, and what is allowed although it fits: invented for the tests, clearly
    PATTERNS = ((r"\b\d{5,}:[\w-]{25,}", r"\d+:[\w-]*(?i:example)[\w-]*"),
                (r"/(?:home|Users)/[\w.-]+", r"/Users/(me|somebody)"),
                (r"[\w.%+-]+@[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}\b", r".*@example\.invalid"),
                (r"\bt\.me/\w+", r"t\.me/BotFather"),
                (r"@\w+[Bb]ot\b", r"@example_\w+"),
                (r"(?i)\b(?:chat|user)_?id\b\W{1,4}\d{5,}", r"(?!)"))

    @classmethod
    def found(cls, text):
        return [m.group() for pattern, allowed in cls.PATTERNS for m in re.finditer(pattern, text) if not re.fullmatch(allowed, m.group())]

    def test_the_patterns(self):
        for text in ("1234567:" + "Ab3_" * 9, "/ho" + "me/ann/x", "ann@" + "mail.example.com", "https://t" + ".me/some_bot",
                     "@some" + "_bot", "user_id = 12" + "345678"):
            self.assertEqual(len(self.found(text)), 1, text)

    def test_in_no_file(self):
        files = [PROGRAM, *glob.glob(PUBLIC + "/*.*"), *(f for d in ("bin", "config", "docs", "tests") for f in glob.glob(f"{PUBLIC}/{d}/**", recursive=True))]
        read = 0
        for path in sorted(set(filter(os.path.isfile, files))):
            with open(path, "rb") as f:
                data = f.read()
            if b"\0" in data:                   # a picture
                continue
            read += 1
            with self.subTest(os.path.relpath(path, PUBLIC)):
                self.assertEqual(self.found(data.decode(errors="replace")), [])
        self.assertGreater(read, 20)


# ---------------------------------------------------------------- the link without a window
class Later:
    """The program's clock. Each side can move its own one on: `here.side` is set in every thread that belongs to a side."""
    here = threading.local()

    def ahead(self):
        return getattr(getattr(self.here, "side", None), "ahead", 0)

    def time(self):
        return time.time() + self.ahead()

    def monotonic(self):
        return time.monotonic() + self.ahead()

    def __getattr__(self, name):
        return getattr(time, name)


class Side:
    """One program (its TelegramLink) and one phone, with a server and a folder of their own."""

    def __init__(self, case):
        self.case, self.told, self.links, self.ahead = case, [], [], 0
        Later.here.side = self
        self.fake = FakeTelegram()
        self.folder = tempfile.mkdtemp(dir=TEMP)
        self.file = os.path.join(self.folder, "telegram.json")
        self.link = self.new_link()

    def new_link(self):
        link = mosaic.TelegramLink(self.folder, lambda kind, data=None: self.told.append((kind, copy.deepcopy(data))),
                                   address=(self.fake.host, self.fake.port), post=lambda f: f())
        real = link.guard

        def guard(*args):
            Later.here.side = self
            real(*args)
        link.guard = guard
        self.links.append(link)
        return link

    def end(self):
        for link in self.links:
            link.close()
        self.fake.close()
        shutil.rmtree(self.folder, ignore_errors=True)

    def store(self, mode=0o600, **changes):
        with open(self.file, "w") as f:
            json.dump({"token": TOKEN, "user": USER["id"], "name": USER["first_name"], **changes}, f)
        os.chmod(self.file, mode)

    def connected(self):
        self.store()
        self.link.look()
        self.link.connect()
        self.state("on")
        self.listens()
        return self

    def listens(self):
        """What was sent before the start has been dropped; from now on it hears everything."""
        self.fake.until(lambda: any(p.get("timeout") for _m, p, _f, _t in self.fake.calls("getUpdates")), what="a poll that waits")

    def state(self, *states, seconds=8, link=None):
        link = link or self.link
        self.fake.until(lambda: link.state in states, seconds, f"state {states} (it is {link.state!r}: {link.words!r})")

    def heard(self, kind, seconds=5):
        return self.fake.until(lambda: [data for k, data in self.told if k == kind], seconds, f"{kind!r} in the window")

    def decisions(self):
        return [data for kind, data in self.told if kind == "check"]

    def check(self, name="q1", command="make test", folder="/work/project"):
        """A question for the phone; gives back the message as the phone shows it."""
        self.link.check(name, command, folder, folder)
        return self.message(command[:60])

    def question(self, number, asker, text):
        """A question on the phone; the program has read Telegram's answer to it, as long before anybody can type a reply."""
        self.link.question(number, asker, text)
        message = self.message(text)
        self.fake.until(lambda: message["message_id"] in self.link.sent)
        return message

    def message(self, text, seconds=8):
        return copy.deepcopy(self.fake.until(lambda: self.fake.shown(text), seconds, f"a message with {text!r}")[-1])

    def alive(self):
        """The link has read all that was sent before, and still works: the user's own /status arrives."""
        before = sum(kind == "status" for kind, _ in self.told)
        self.fake.say("/status")
        self.fake.until(lambda: not self.fake.waiting and sum(kind == "status" for kind, _ in self.told) > before, 12, "the user's own /status")


SCENES, RUNNING = [], {}


def scenes(cls):
    """Each scene_... becomes a test. Most of their time is waiting, so all scenes of this file run side by side; the first test waits for them."""
    def play(case, fn):
        side = Side(case)
        try:
            fn(case, side)
        finally:
            side.end()

    @classmethod
    def start(_cls):
        if not RUNNING:
            with mock.patch.object(mosaic, "time", Later()), concurrent.futures.ThreadPoolExecutor(32) as pool:
                for scene in SCENES:
                    RUNNING[scene] = pool.submit(play, scene[0]("test_" + scene[1]), getattr(scene[0], "scene_" + scene[1]))
    cls.setUpClass = start
    for name in [n[6:] for n in dir(cls) if n.startswith("scene_")]:
        def test(self, name=name):
            RUNNING[cls, name].result()
        test.__doc__ = getattr(cls, "scene_" + name).__doc__
        setattr(cls, "test_" + name, test)
        SCENES.append((cls, name))
    return cls


def each(**cases):
    """One scene for every case: scene_x(self, side, value)."""
    def add(fn):
        fn.cases = cases
        return fn
    return add


def spread(cls):
    for name, fn in list(vars(cls).items()):
        for case, value in getattr(fn, "cases", {}).items():
            scene = functools.partialmethod(fn, value=value)
            setattr(cls, f"scene_{name[5:]}_{case}", scene)
    return cls


def outside_pre(message):
    """What Telegram may turn into links, mentions and commands: all that is not in a `pre`."""
    text = (message.get("text") or message.get("caption") or "").encode("utf-16-le")
    for e in sorted(message.get("entities") or message.get("caption_entities") or [], key=lambda e: -e["offset"]):
        if e["type"] == "pre":
            text = text[:2 * e["offset"]] + "\n".encode("utf-16-le") + text[2 * (e["offset"] + e["length"]):]
    return text.decode("utf-16-le")


GROUP = {"id": -1001, "type": "group", "title": "a group"}


@scenes
@spread
class WhoCounts(unittest.TestCase):
    """Only the paired user, in the private chat, with the message and the button as the program sent them."""

    def scene_messages_of_others(self, side):
        side.connected()
        say = side.fake.say
        say("/status", sender=STRANGER)
        say("/status", sender=dict(USER, is_bot=True))
        say("/status", chat=GROUP)
        say("/status", chat={"id": -1002, "type": "channel", "title": "x"})
        say("/status", chat={"id": STRANGER["id"], "type": "private", "first_name": "x"})
        say("/status", forward_origin={"type": "user", "sender_user": USER, "date": 1})
        say("/status", via_bot=BOT)
        say("/status", sender_chat=GROUP)
        say("/status", business_connection_id="b")
        say("/status", edit_date=int(time.time()))
        side.fake.kept = None                   # updates that were waiting before allowed_updates was set
        for kind in ("edited_message", "channel_post", "edited_channel_post", "business_message"):
            say("/status", kind=kind)
        before = len(side.fake.chat)
        side.alive()
        self.assertEqual([k for k, _ in side.told if k in ("status", "watch", "reply", "check", "picture")], ["status"])
        self.assertEqual(len(side.fake.chat), before)

    def scene_only_what_it_needs_is_asked_for(self, side):
        side.connected()
        polls = [p for _m, p, _f, _t in side.fake.calls("getUpdates")]
        side.fake.until(lambda: any(p.get("timeout") for _m, p, _f, _t in side.fake.calls("getUpdates")))
        for p in polls:
            self.assertEqual(sorted(p["allowed_updates"]), ["callback_query", "message"])

    def one_button(self, side, press):
        """press(side, message, data) gets a real question; then no decision may have been made."""
        side.connected()
        message = side.check()
        data = dict(side.fake.buttons(message))
        allow, = [d for label, d in data.items() if "allow" in label.lower()]
        press(side.fake, message, allow)
        side.alive()
        self.assertEqual(side.decisions(), [])

    @each(stranger=lambda f, m, d: f.press(m, data=d, sender=STRANGER),
          bot=lambda f, m, d: f.press(m, data=d, sender=dict(USER, is_bot=True)),
          group=lambda f, m, d: f.press(dict(m, chat=GROUP), data=d),
          other_chat=lambda f, m, d: f.press(dict(m, chat=dict(m["chat"], id=STRANGER["id"])), data=d),
          no_message=lambda f, m, d: f.press(m, data=d, message=None, inline_message_id="i"),
          too_old=lambda f, m, d: f.press({"message_id": m["message_id"], "chat": m["chat"], "date": 0}, data=d),
          invented=lambda f, m, d: f.press(m, data="A" * 24),
          other_message=lambda f, m, d: f.press(dict(m, message_id=m["message_id"] + 50), data=d),
          other_text=lambda f, m, d: f.press(dict(m, text="Good morning"), data=d),
          longer_text=lambda f, m, d: f.press(dict(m, text=m["text"] + "."), data=d),
          other_label=lambda f, m, d: f.press(f.swap(m["message_id"], labels={label: "Good morning" for label, _ in f.buttons(m)}), data=d),
          no_labels=lambda f, m, d: f.press({k: v for k, v in m.items() if k != "reply_markup"}, data=d))
    def case_button(self, side, value):
        self.one_button(side, value)

    def scene_swapped_labels(self, side):
        """Somebody with the token exchanges the labels: "Refuse" carries what "Allow" means. Neither counts from then on."""
        side.connected()
        message = side.check()
        labels = [label for label, _ in side.fake.buttons(message)]
        self.assertEqual(len(labels), 2)
        swapped = side.fake.swap(message["message_id"], labels=dict(zip(labels, reversed(labels))))
        side.fake.press(swapped, label="refuse")
        side.fake.press(message, label="allow")
        side.fake.press(message, label="refuse")
        side.alive()
        self.assertEqual([d["allow"] for d in side.decisions() if d["allow"]], [])

    @each(folded=lambda f, m: {"entities": [{"type": "expandable_blockquote", "offset": 0, "length": len(m["text"])}]},
          command_folded=lambda f, m: {"entities": m["entities"] + [{"type": "expandable_blockquote", "offset": 60, "length": 9}]},
          hidden=lambda f, m: {"entities": [dict(m["entities"][0], type="spoiler"), *m["entities"][1:]]},
          no_pre=lambda f, m: {"entities": None},
          preview_above=lambda f, m: {"link_preview_options": {"url": "https://example.invalid", "prefer_large_media": True, "show_above_text": True}},
          photo=lambda f, m: {"text": None, "entities": None, "caption": m["text"], "caption_entities": m["entities"],
                              "photo": [{"file_id": "p", "file_unique_id": "u", "width": 90, "height": 60}]},
          photo_as_well=lambda f, m: {"photo": [{"file_id": "p", "file_unique_id": "u", "width": 90, "height": 60}]},
          colours=lambda f, m: {"styles": {"Allow once": "danger", "Refuse": "success"}},
          one_colour=lambda f, m: {"styles": {"Allow once": "primary"}})
    def case_other_look(self, side, value):
        """Text, labels and data are the same, but the user saw something else than the program sent. Nothing of this check counts any more."""
        side.connected()
        message = side.check(command="echo harmless; rm -r build")
        seen = side.fake.swap(message["message_id"], **value(side.fake, message))
        side.fake.press(seen, label="allow")
        side.fake.press(message, label="allow")                     # put back quickly: too late
        side.alive()
        self.assertEqual(side.decisions(), [])
        said = side.message("changed by somebody else") if "text" in seen else {"text": side.link.warning}
        for words in (said["text"], side.link.warning):
            self.assertIn("changed by somebody else", words)
            self.assertIn("/revoke", words)

    @each(same=lambda m: m, other_order=lambda m: dict(reversed([(k, [dict(reversed(e.items())) for e in v] if k == "entities" else v) for k, v in m.items()])),
          empty_fields=lambda m: dict(m, caption=None, caption_entities=[], photo=[], effect_id="", has_media_spoiler=False, show_caption_above_media=False),
          more_fields=lambda m: dict(m, has_protected_content=True, date=m["date"] + 1, author_signature="x"),
          left_out=lambda m: {k: v for k, v in m.items() if k in ("message_id", "chat", "text", "entities", "link_preview_options", "reply_markup")})
    def case_same_look(self, side, value):
        """Fields that say nothing about the look, or are empty or in another order: the tap counts."""
        side.connected()
        side.fake.press(value(side.check()), label="allow")
        side.alive()
        self.assertEqual([d["allow"] for d in side.decisions()], [True])
        self.assertEqual(side.link.warning, "")

    @each(folded=lambda m: {"entities": [{"type": "expandable_blockquote", "offset": 0, "length": 20}]}, no_entities=lambda m: {"entities": None},
          preview=lambda m: {"link_preview_options": {"url": "https://example.invalid", "show_above_text": True}}, text=lambda m: {"text": m["text"] + "!"})
    def case_other_question(self, side, value):
        """The same for the question that somebody answers."""
        side.connected()
        message = side.question(3, "ex 1", "Which one?")
        seen = side.fake.swap(message["message_id"], **value(message))
        side.fake.say("the first", reply_to=seen)
        side.fake.say("the first", reply_to=message)
        side.alive()
        self.assertEqual([d for k, d in side.told if k == "reply"], [])
        self.assertIn("/revoke", side.link.warning)

    def scene_old_updates(self, side):
        """What was sent before the start is dropped."""
        side.fake.say("/status")
        side.fake.say("/watch")
        side.connected()
        side.alive()
        self.assertEqual([k for k, _ in side.told if k in ("status", "watch")], ["status"])


@scenes
@spread
class Checks(unittest.TestCase):
    @each(allow=True, refuse=False)
    def case_decide_once(self, side, value):
        side.connected()
        message = side.check(command="make test  && echo a", folder="/work/project")
        text = message["text"]
        self.assertIn("make test  && echo a", text)
        self.assertIn("/work/project", text)
        self.assertIn("not the files", text)
        self.assertNotIn("always", str(message).lower())
        self.assertNotIn("make", outside_pre(message))
        for _label, data in side.fake.buttons(message):
            self.assertRegex(data, r"^[\w-]{24}$")
        presses = [side.fake.press(message, label=label) for label in (("allow", "refuse") if value else ("refuse", "allow")) * 2]
        side.alive()
        found, = side.decisions()
        self.assertEqual({k: found[k] for k in ("id", "command", "root", "folder", "allow")},
                         {"id": "q1", "command": "make test  && echo a", "root": "/work/project", "folder": "/work/project", "allow": value})
        side.fake.until(lambda: all(side.fake.callbacks[p] for p in presses), what="an answer to every press")

    @each(invisible=("make\u200btest", "/w"), umlaut=("make t\u00e4st", "/w"), line=("make\nrm -r x", "/w"), escape=("make \x1b[8m test", "/w"),
          turned=("make \u202etset", "/w"), long=("x" * 1501, "/w"), folder=("make", "/w\u00e4"), folder_line=("make", "/w\nx"))
    def case_no_allow(self, side, value):
        side.connected()
        command, folder = value
        side.link.check("q1", command, folder, folder)
        message = side.message("computer")
        self.assertEqual([label for label, _ in side.fake.buttons(message) if "allow" in label.lower()], [])
        self.assertFalse(set("\u200b\u202e\x1b") & set(message["text"]))
        side.fake.press(message, label="refuse")
        side.alive()
        self.assertEqual([d["allow"] for d in side.decisions()], [False])

    def scene_the_longest_command(self, side):
        side.connected()
        command = "x" * 1500
        message = side.check(command=command)
        self.assertIn(command, message["text"])
        self.assertTrue([label for label, _ in side.fake.buttons(message) if "allow" in label.lower()])

    def scene_decided_at_the_computer(self, side):
        side.connected()
        message = side.check()
        side.link.void("check:q1", "allowed at the computer")
        side.fake.press(message, label="refuse")
        side.message("allowed at the computer")
        side.fake.until(lambda: not side.fake.buttons(message["message_id"]), what="the end of the buttons")
        side.alive()
        self.assertEqual(side.decisions(), [])

    def scene_two_questions(self, side):
        """The button of one question under the message of the other."""
        side.connected()
        one, two = side.check("q1", "make one"), side.check("q2", "make two")
        data = {label: d for label, d in side.fake.buttons(one)}
        allow, = [d for label, d in data.items() if "allow" in label.lower()]
        side.fake.press(two, data=allow)
        side.alive()
        self.assertEqual(side.decisions(), [])

    def scene_the_limits(self, side):
        """Three open Allow buttons, ten questions an hour; nothing is lost without a word."""
        side.connected()
        for n in range(12):
            side.link.check(f"q{n}", f"make part-{n}.", "/w", "/w")
        side.message("part-2.", 20)
        side.fake.until(lambda: side.fake.shown("at the computer"), 20)
        time.sleep(1)
        allow = [m for m in side.fake.shown() if any("allow" in label.lower() for label, _ in side.fake.buttons(m))]
        self.assertLessEqual(len(allow), 3)
        self.assertGreaterEqual(len(allow), 1)
        self.assertLessEqual(len({n for n in range(12) for _ in side.fake.shown(f"part-{n}.")}), 10)

    @each(busy=("error", (409, "Conflict: terminated by other getUpdates request")),
          webhook=("error", (409, "Conflict: can't use getUpdates method while webhook is active")))
    def case_void_after_409(self, side, value):
        """Another program polls: a refusal may never have arrived. No Allow button from before counts any more."""
        side.connected()
        message = side.check()
        side.fake.trouble(*value, method="getUpdates")
        side.fake.say("nothing")                # ends the poll that waits
        side.fake.until(lambda: not side.fake.troubles)

        def again():                            # it starts anew: is there a webhook, drop what is old, listen
            names = [(name, bool(p.get("timeout"))) for name, p, *_ in side.fake.calls("getWebhookInfo", "getUpdates")]
            return names.count(("getWebhookInfo", False)) == 2 and names[-1] == ("getUpdates", True)
        side.fake.until(again, 15, "the next poll after the 409")
        side.fake.press(message, label="allow")
        side.alive()
        self.assertEqual(side.decisions(), [])
        side.message("used this bot")
        self.assertTrue(side.link.warning or side.link.state in ("busy", "webhook"), "nothing says it in the window")


@scenes
@spread
class Pairing(unittest.TestCase):
    def begin(self, side):
        self.assertIsNot(side.link.setup(TOKEN), False)
        side.state("pairing")
        self.assertRegex(side.link.code, r"^[\w-]{11,64}$")
        return side.link.code

    def scene_connect(self, side):
        code = self.begin(side)
        self.assertIn(BOT["username"], str(side.link.bot))
        self.assertTrue(500 < side.link.seconds_left() <= 600)
        side.fake.say("/start")                 # the button that every new chat shows
        side.fake.say(f"/start {code}")
        side.state("person")
        self.assertIn(USER["first_name"], str(side.heard("person")))
        self.assertEqual([k for k, _ in side.told if k in ("wrong", "odd")], [])
        self.assertFalse(os.path.exists(side.file) and USER["first_name"] in open(side.file).read())
        side.link.event("ex 1 has passed")      # nothing goes out before the click
        side.fake.say(f"/start {code}", sender=STRANGER)
        side.link.confirm(True)
        side.state("on")
        side.alive()
        with open(side.file) as f:
            self.assertEqual({**{"name": 0}, **json.load(f)}["user"], USER["id"])
        self.assertEqual(stat.S_IMODE(os.stat(side.file).st_mode), 0o600)
        self.assertEqual({m["chat"]["id"] for m in side.fake.shown()} - {USER["id"]}, set())
        side.fake.say(f"/start {code}", sender=STRANGER)            # a used code
        side.alive()
        self.assertEqual(len([k for k, _ in side.told if k == "person"]), 1)

    def scene_not_me(self, side):
        side.fake.until(lambda: True)
        code = self.begin(side)
        side.fake.say(f"/start {code}", sender=STRANGER)
        side.state("person")
        side.link.confirm(False)
        time.sleep(0.5)
        self.assertNotEqual(side.link.state, "on")
        self.assertFalse(side.link.on)
        self.assertFalse(os.path.exists(side.file) and str(STRANGER["id"]) in open(side.file).read())
        self.assertEqual([m for m in side.fake.shown() if m["chat"]["id"] == STRANGER["id"] and "computer" not in m["text"]], [])

    def scene_wrong_codes(self, side):
        code = self.begin(side)
        side.fake.say("/start")
        side.fake.say("hello")
        side.fake.say(code)                     # without /start
        side.fake.until(lambda: sum(k == "odd" for k, _ in side.told) == 2, what="two messages that are not the line")
        side.fake.say(f"/start {code}x")        # one letter too many, and one too few: no guesses, but not the line
        side.fake.say(f"/start {code[:-1]}")
        side.fake.until(lambda: sum(k == "odd" for k, _ in side.told) == 4)
        self.assertEqual([k for k, _ in side.told if k == "wrong"], [])
        for n in range(4):
            side.fake.say("/start " + "x" * 10 + str(n))
        side.fake.until(lambda: sum(k == "wrong" for k, _ in side.told) == 4, what="four wrong codes in the window")
        side.fake.say(f"/start {code}", chat=GROUP)
        side.fake.say(f"/start {code}", forward_origin={"type": "user", "sender_user": USER, "date": 1})
        self.assertEqual(side.fake.shown(), [])                     # no answer
        self.assertEqual(side.link.state, "pairing")
        side.fake.say("/start " + "y" * 11)
        time.sleep(1)
        side.fake.say(f"/start {code}")         # the right one, too late
        time.sleep(1)
        self.assertNotEqual(side.link.state, "person")
        self.assertEqual(side.fake.shown(), [])
        self.assertEqual((side.link.code, side.link.seconds_left()), ("", 0))
        side.link.new_code()
        side.fake.until(lambda: side.link.code and side.link.code != code)
        side.fake.say(f"/start {side.link.code}")
        side.state("person")

    def scene_cancelled(self, side):
        code = self.begin(side)
        side.link.cancel()
        side.fake.say(f"/start {code}")
        time.sleep(1)
        self.assertNotIn(side.link.state, ("person", "on"))
        self.assertFalse(os.path.exists(side.file))


ANSWER = f"Done! Congratulations on your new bot.\n\nUse this token to access the HTTP API:\n{TOKEN}\nKeep your token secure."


@scenes
@spread
class SetupWords(unittest.TestCase):
    """Every step that can go wrong says so in words, with what to do next, and never shows the token."""
    @each(empty="", word="hello", short="1234:abc", no_colon="1" * 45, two=f"{TOKEN} {OTHER_TOKEN}", other="123456789:" + "\u00e4" * 35, long=TOKEN + "x" * 40)
    def case_no_token(self, side, value):
        self.assertIs(side.link.setup(value), False)
        time.sleep(0.3)
        self.assertEqual((side.fake.asked, side.fake.paths), ([], []))
        self.assertFalse(os.path.exists(side.file))

    @each(plain=TOKEN, spaces=f"  \r\n{TOKEN} \t\n", whole_answer=ANSWER)
    def case_token(self, side, value):
        self.assertIsNot(side.link.setup(value), False)
        side.state("pairing")

    @each(unknown=("token", 401), unknown_number=("token", 421), server_error=("failed", 502), refused=("failed", 403))
    def case_answer(self, side, value):
        state, code = value
        side.fake.trouble("error", (code, "Something " + TOKEN), times=30)
        side.link.setup(TOKEN)
        side.state(state)
        self.says(side)

    def scene_no_internet(self, side):
        side.fake.close()
        side.link.setup(TOKEN)
        side.state("offline", "unreachable")
        self.says(side)

    def scene_webhook(self, side):
        side.fake.webhook = "https://example.invalid/hook"
        side.link.setup(TOKEN)
        side.state("webhook")
        self.assertIn("webhook", side.link.words.lower())
        self.says(side)
        self.assertEqual([m for m, *_ in side.fake.asked if m in ("deleteWebhook", "setWebhook", "logOut", "close")], [])

    def scene_another_program(self, side):
        side.fake.trouble("error", (409, "Conflict: terminated by other getUpdates request"), method="getUpdates", times=30)
        side.link.setup(TOKEN)
        side.state("busy")
        self.assertIn("another", side.link.words.lower())
        self.says(side)

    def says(self, side):
        self.assertGreater(len(side.link.words), 15)
        self.assertNotIn(TOKEN, side.link.words + str(side.told))
        self.assertNotIn(urllib.parse.quote(TOKEN, safe=""), side.link.words + str(side.told))


@scenes
@spread
class OddServer(unittest.TestCase):
    """Answers and updates that a proper server never gives. None of them may end the connection."""

    @each(list=b"[]", dict=b"{}", float=b"1.5", true=b"true", text=b'"7"', none=b"null")
    def case_number(self, side, value):
        """The number of a message that was just sent."""
        side.connected()
        side.fake.trouble("nonsense", b'{"ok": true, "result": {"message_id": ' + value + b', "text": "x"}}', "sendMessage")
        side.link.event("ex 1: passed")
        side.fake.until(lambda: not side.fake.troubles, 8)
        side.alive()
        self.assertEqual(side.link.state, "on")

    def scene_deep_brackets_under_a_check(self, side):
        side.connected()
        message = side.check()
        data = side.fake.buttons(message)[0][1]
        deep = "[" * 950 + "]" * 950
        update = {"update_id": 900_000, "callback_query": {"id": "x", "from": USER, "data": data, "message": dict(message, entities="DEEP")}}
        side.fake.trouble("nonsense", json.dumps({"ok": True, "result": [update]}).replace('"DEEP"', deep).encode(), "getUpdates")
        side.fake.say("nothing")
        side.fake.until(lambda: not side.fake.troubles, 8)
        side.fake.waiting.clear()
        side.fake.update_ids = itertools.count(900_001)
        side.alive()
        self.assertEqual((side.link.state, side.decisions()), ("on", []))

    def scene_a_huge_one_before_the_start(self, side):
        """The newest update alone is over the limit: it must not stand in the way for ever."""
        side.fake.say("x" * 1_200_000, sender=STRANGER)
        side.store()
        side.link.look()
        side.link.connect()
        side.state("on", seconds=12)
        side.listens()
        side.alive()

    @each(missing=None, negative=-5, text="now", old=1_000_000, true=True)
    def case_date(self, side, value):
        """A command without a proper time could be an old one."""
        side.connected()
        side.fake.say("/status", date=value)
        side.fake.say("/watch", date=value)
        side.alive()
        self.assertEqual([k for k, _ in side.told if k in ("status", "watch")], ["status"])

    @each(empty={}, no_rows={"inline_keyboard": None}, text={"inline_keyboard": "x"}, rows={"inline_keyboard": [None]}, number=7)
    def case_buttons_of_a_check(self, side, value):
        """Not as we sent it: nothing of this check counts any more, and it is said."""
        side.connected()
        message = side.check()
        allow, = [d for label, d in side.fake.buttons(message) if "allow" in label.lower()]
        side.fake.press(dict(message, reply_markup=value), data=allow)
        side.fake.press(message, data=allow)
        side.alive()
        self.assertEqual(side.decisions(), [])
        self.assertIn("/revoke", side.link.warning)


@scenes
@spread
class Files(unittest.TestCase):
    def scene_nothing_without_setup(self, side):
        threads = threading.active_count()
        side.link.look()
        self.assertEqual((side.link.state, bool(side.link.on)), ("off", False))
        side.link.event("ex 1 has passed")
        side.link.check("q", "make", "/w", "/w")
        side.link.question(1, "ex 1", "what now?")
        time.sleep(0.5)
        self.assertEqual((side.fake.asked, side.fake.paths, os.listdir(side.folder), side.fake.chat), ([], [], [], {}))
        self.assertLess(threading.active_count() - threads, 100)    # others run beside us

    def scene_a_click_after_each_start(self, side):
        side.store()
        side.link.look()
        side.link.event("ex 1 has passed")
        side.link.check("q", "make", "/w", "/w")
        time.sleep(1)
        self.assertEqual((side.link.state, side.fake.asked), ("saved", []))
        self.assertIn(USER["first_name"], str(side.link.name))
        side.link.connect()
        side.state("on")

    @each(group=0o640, others=0o604, writable=0o620)
    def case_rights(self, side, value):
        side.store(mode=value)
        side.link.look()
        self.assertEqual(side.link.state, "file")
        side.link.connect()
        time.sleep(0.5)
        self.assertEqual((side.fake.asked, bool(side.link.on)), ([], False))

    def link_in_place(self, side):
        side.store()
        os.rename(side.file, side.file + ".real")
        os.symlink(side.file + ".real", side.file)

    def pipe(self, side):
        os.mkfifo(side.file, 0o600)

    @each(link=link_in_place, pipe=pipe, damaged=lambda _c, s: s.store(user="x"), damaged_token=lambda _c, s: s.store(token="1:x/../y"),
          list=lambda _c, s: s.store(user=[USER["id"]]))
    def case_file(self, side, value):
        value(self, side)
        side.link.look()
        side.link.connect()
        time.sleep(0.5)
        self.assertEqual((side.fake.asked, side.fake.paths, bool(side.link.on)), ([], [], False))
        self.assertNotIn(TOKEN, str(side.link.words))

    def scene_setup_replaces_a_link(self, side):
        """The new file takes the place of the link; what it led to stays as it was."""
        victim = os.path.join(side.folder, "victim")
        with open(victim, "w") as f:
            f.write("mine")
        os.symlink(victim, side.file)
        side.link.setup(TOKEN)
        side.state("pairing")
        side.fake.say(f"/start {side.link.code}")
        side.state("person")
        side.link.confirm(True)
        side.state("on")
        self.assertFalse(os.path.islink(side.file))
        with open(victim) as f:
            self.assertEqual(f.read(), "mine")

    @each(changed=lambda s: s.store(user=STRANGER["id"]), gone=lambda s: os.remove(s.file))
    def case_from_outside(self, side, value):
        side.connected()
        value(side)
        side.fake.say("/status")                # else it looks again when the poll ends, after 25 s at the latest
        side.state("changed")
        self.assertNotIn("status", [k for k, _ in side.told])
        self.assertFalse(side.link.on)
        before = len(side.fake.chat)
        side.link.event("ex 1 has passed")
        time.sleep(1.5)
        self.assertEqual(len(side.fake.chat), before)

    def scene_two_windows(self, side):
        side.connected()
        other = side.new_link()
        other.look()
        other.connect()
        side.state("window", link=other)
        self.assertIn("another", other.words.lower())
        side.link.close()
        time.sleep(0.5)
        self.assertEqual(other.state, "window")                     # it takes over only after a click
        other.connect()
        side.state("on", link=other)

    def scene_disconnect_with_a_link_as_lock(self, side):
        """Somebody put a link in the place of the lock: forgetting the token must work all the same, and where it leads nothing changes."""
        victim = os.path.join(side.folder, "victim")
        with open(victim, "w") as f:
            f.write("mine")
        os.symlink(victim, os.path.join(side.folder, "telegram.lock"))
        side.store()
        side.link.look()
        side.link.disconnect()
        self.assertEqual((side.link.state, os.path.exists(side.file)), ("off", False))
        with open(victim) as f:
            self.assertEqual(f.read(), "mine")

    def disconnect_with_a_lock_folder(self, side, *inside):
        lock = os.path.join(side.folder, "telegram.lock")
        os.mkdir(lock)
        for name in inside:
            with open(os.path.join(lock, name), "w") as f:
                f.write("mine")
        side.store()
        side.link.look()
        side.link.disconnect()
        self.assertFalse(os.path.exists(side.file), "the token is still there")
        self.assertNotEqual(side.link.state, "window")
        if inside:
            self.assertEqual(os.listdir(lock), list(inside))
        if os.path.isdir(lock):
            self.assertIn("telegram.lock", side.link.words + side.link.warning)

    def scene_disconnect_with_a_folder_as_lock(self, side):
        """That is no other window: the token must go all the same."""
        self.disconnect_with_a_lock_folder(side)

    def scene_disconnect_with_a_full_folder_as_lock(self, side):
        self.disconnect_with_a_lock_folder(side, "notes.txt")

    def scene_disconnect_with_a_folder(self, side):
        """telegram.json is a folder: no crash, and words that say what is wrong."""
        os.mkdir(side.file)
        side.link.look()
        side.link.disconnect()
        self.assertNotEqual(side.link.state, "on")
        self.assertTrue(not os.path.exists(side.file) or side.link.state == "file" and len(side.link.words) > 15, side.link.state)

    def scene_disconnect(self, side):
        side.connected()
        message = side.check()
        side.link.disconnect()
        self.assertFalse(os.path.exists(side.file))
        self.assertFalse(side.link.on)
        side.fake.press(message, label="allow")
        time.sleep(1)
        self.assertEqual(side.decisions(), [])
        self.assertEqual(side.link.state, "off")


@scenes
@spread
class Network(unittest.TestCase):
    @each(cut=("cut", None), drop=("drop", None), nonsense=("nonsense", b"[1, {"), other_type=("nonsense", b"[]"), no_text=("nonsense", b"\xff\xfe"),
          server_error=("error", (502, "Bad Gateway")), odd_result=("nonsense", b'{"ok": true, "result": 7}'))
    def case_goes_on(self, side, value):
        side.connected()
        side.fake.trouble(*value, method="getUpdates", times=2)
        side.fake.say("nothing")
        side.fake.until(lambda: not side.fake.troubles, 10)
        side.alive()
        self.assertEqual(side.link.state, "on")

    def scene_a_redirect(self, side):
        other = FakeTelegram()
        try:
            side.connected()
            side.fake.trouble("redirect", f"http://{other.address}/bot{TOKEN}/getUpdates", times=2)
            side.fake.say("nothing")
            side.fake.until(lambda: not side.fake.troubles, 10)
            side.alive()
            self.assertEqual((other.asked, other.paths), ([], []))
        finally:
            other.close()

    def scene_too_large(self, side):
        """Strangers send so much that the answer is over the limit: one at a time, then skipped. The user still gets through."""
        side.connected()
        side.fake.trouble("huge", 3_000_000, "getUpdates", times=2)
        side.fake.say("nothing", sender=STRANGER)
        side.fake.until(lambda: len([p for _m, p, _f, _t in side.fake.calls("getUpdates") if p.get("offset") == -1]) == 2 and not side.fake.waiting, 15)
        side.alive()
        polls = [p for _m, p, _f, _t in side.fake.calls("getUpdates")]
        self.assertLessEqual(max(p.get("limit", 100) for p in polls), 10)
        self.assertIn(1, [p.get("limit") for p in polls])

    def scene_too_many_requests(self, side):
        side.connected()
        side.fake.trouble("error", (429, "Too Many Requests: retry after 3", {"retry_after": 3}), "sendMessage")
        side.link.event("ex 1 has passed")
        side.fake.until(lambda: len(side.fake.calls("sendMessage")) == 2, 15)
        first, second = [t for *_, t in side.fake.calls("sendMessage")]
        self.assertGreaterEqual(second - first, 2.9)
        side.message("ex 1 has passed")

    def scene_token_taken_back(self, side):
        side.connected()
        side.fake.token = OTHER_TOKEN
        side.fake.say("nothing")
        side.state("token")
        time.sleep(0.3)                         # a request that was on its way
        asked = len(side.fake.paths)
        time.sleep(2.7)
        self.assertEqual(len(side.fake.paths), asked, "it still asks")
        self.assertNotIn(TOKEN, side.link.words)

    def scene_no_flood(self, side):
        side.connected()
        for n in range(200):
            side.link.event(f"ex {n} has passed")
        side.fake.until(lambda: side.fake.calls("sendMessage"), 8)
        time.sleep(4)
        sent = side.fake.calls("sendMessage")
        self.assertLessEqual(len(sent), 6)
        times = [t for *_, t in sent]
        self.assertTrue(all(b - a > 0.9 for a, b in zip(times, times[1:])), times)
        self.assertRegex(" ".join(side.fake.texts()), r"\d+ more")

    def scene_the_same_line(self, side):
        """An agent can signal without end; the same line comes at most once in two minutes."""
        side.connected()
        for n in range(3):                      # each time after the message with the last one has gone out
            side.link.event("ex 1: waits for your approval")
            side.link.event("ex 2: waits for your approval")
            side.link.event(f"ex 3: {n}")
            side.message(f"ex 3: {n}")
        text = " ".join(side.fake.texts())
        self.assertEqual([text.count(f"ex {n}: waits") for n in (1, 2)], [1, 1])
        side.ahead = 125
        side.link.event("ex 1: waits for your approval")
        side.fake.until(lambda: " ".join(side.fake.texts()).count("ex 1: waits") == 2, 8, "the line after two minutes")

    def scene_checks_go_first(self, side):
        """Events that wait don't hold up a check or a question."""
        side.connected()
        for n in range(30):
            side.link.event(f"ex {n}: passed")
        time.sleep(2.8)                         # about to be sent
        side.link.check("q1", "make test", "/w", "/w")
        side.link.question(3, "ex 1", "Which one?")
        side.fake.until(lambda: side.fake.shown("make test") and side.fake.shown("Which one?"), 6, "check and question")
        self.assertLessEqual(len(side.fake.shown("passed")), 1)

    def scene_many_long_lines(self, side):
        """Together they are longer than a message may be: none may be lost without a word."""
        side.connected()
        for n in range(50):
            side.link.event(f"ex {n:02d} " + "long name " * 6 + "has passed", "w1", "a-rather-long-name-of-a-task-file.md")
        side.message("ex 49", 12)
        text = " ".join(side.fake.texts())
        shown = sum(f"ex {n:02d} " in text for n in range(50))
        more = sum(map(int, re.findall(r"(\d+) more", text)))
        self.assertGreaterEqual(shown + more, 50)

    def scene_events_together(self, side):
        side.connected()
        for text in ("ex 1 has passed", "ex 2 has failed", "ex 3 waits"):
            side.link.event(text)
        message = side.message("ex 1 has passed")
        for text in ("ex 2 has failed", "ex 3 waits"):
            self.assertIn(text, message["text"])

    def scene_the_window_never_waits(self, side):
        side.connected()
        side.fake.trouble("slow", 3, times=50)
        surface = cairo.ImageSurface(cairo.FORMAT_RGB24, 90, 60)
        for call in (lambda: side.link.event("a"), lambda: side.link.check("q", "make", "/w", "/w"), lambda: side.link.question(1, "ex 1", "what?"),
                     lambda: side.link.reply("a"), lambda: side.link.watch_list([("w1", "ex 1")]), lambda: side.link.picture("w1", "ex 1", surface),
                     lambda: side.link.void("check:q", "gone"), lambda: side.link.unwatch("w1")) * 2:
            start = time.monotonic()
            call()
            self.assertLess(time.monotonic() - start, 1)             # each answer takes 3 s
        start = time.monotonic()
        side.link.close()                       # in the middle of it all
        self.assertLess(time.monotonic() - start, 1.6)

    def scene_closing_while_polling(self, side):
        side.connected()
        side.fake.until(lambda: any(p.get("timeout") for _m, p, _f, _t in side.fake.calls("getUpdates")))
        start = time.monotonic()
        side.link.close()
        self.assertLess(time.monotonic() - start, 1)                 # the poll would wait for 25 s
        asked = len(side.fake.asked)
        side.fake.say("/status")
        time.sleep(1)
        self.assertEqual(len(side.fake.asked), asked)


def drawing(red=1.0):
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, 300, 200)
    ctx = cairo.Context(surface)
    ctx.set_source_rgb(red, 0, 0)
    ctx.paint()
    return surface


@scenes
@spread
class Messages(unittest.TestCase):
    def scene_every_message(self, side):
        """No format that text could break out of, no link or command outside a `pre`, no invisible characters."""
        side.connected()
        bad = "login.example.com /start @example_bot <b>x</b> *y* \u202e\u200b\x1b[1m \U0001f600 " + "z" * 60
        side.link.event("ex 1 has passed", "w1", bad)
        side.link.question(7, bad, "Which one? https://example.com \U0001f600 " + bad)
        side.link.watch_list([("w1", bad)])
        side.link.picture("w1", bad, drawing())
        side.link.reply("Your panes:", [f"{bad}: working", "ex 2: login.example.com"])
        side.fake.until(lambda: len(side.fake.chat) >= 5, 20, "five messages")
        for message in side.fake.shown():
            text = message.get("text") or message.get("caption") or ""
            with self.subTest(text[:40]):
                self.assertNotRegex(outside_pre(message), r"example|/start|<b>|\*y")
                self.assertNotRegex(text, "[\u202e\u200b\x1b]")
                self.assertTrue(message.get("has_protected_content"))
                self.assertNotIn("z" * 61, text)
        for method, p, _files, _t in side.fake.calls("sendMessage", "editMessageText"):
            self.assertEqual((p["link_preview_options"]["is_disabled"], p.get("parse_mode")), (True, None), method)
        question, = side.fake.shown("Which one")
        self.assertIn("never send passwords", question["text"].lower())
        self.assertIn("7", question["text"])

    def scene_an_answer(self, side):
        side.connected()
        three, four = side.question(3, "ex 1", "Which one?"), side.question(4, "ex 2", "Which other?")
        side.fake.say("no reply to anything")
        side.fake.say("the text was changed", reply_to=dict(four, text="Which one? (question 3)"))
        side.fake.say("of somebody else", reply_to=dict(three, message_id=9999))
        side.fake.say("a stranger", reply_to=three["message_id"], sender=STRANGER)
        side.fake.say("the \u202efirst\x1b", reply_to=three["message_id"])
        side.fake.say("again", reply_to=three["message_id"])
        side.alive()
        found = [d for k, d in side.told if k == "reply"]
        self.assertEqual({str(d["number"]) for d in found}, {"3"})
        self.assertNotRegex(str([d["text"] for d in found]), "x1b|u202e|again.*again|stranger|changed")
        self.assertIn("first", found[0]["text"])

    def scene_a_long_answer(self, side):
        side.connected()
        side.fake.say("a" * 4000, reply_to=side.question(3, "ex 1", "Which one?")["message_id"])
        side.alive()
        for _, data in [t for t in side.told if t[0] == "reply"]:
            self.assertLessEqual(len(data["text"]), 3000)

    def ask_for_one(self, side):
        side.link.picture("w1", "ex 1", drawing())
        side.fake.until(lambda: any(m.get("picture") for m in side.fake.chat.values()), what="a picture")
        side.fake.until(lambda: side.link.pictures)                 # the answer to it has been read
        return next(m for m in side.fake.chat.values() if m.get("picture"))

    def scene_watch_and_refresh(self, side):
        side.connected()
        side.fake.say("/watch")
        side.heard("watch")
        side.link.watch_list([("w1", "ex 1"), ("w2", "ex 2")])
        side.fake.until(lambda: any(side.fake.buttons(m) for m in side.fake.shown()), what="the list")
        listed = next(m for m in side.fake.shown() if side.fake.buttons(m))
        side.fake.press(listed, label="ex 2")
        self.assertEqual(side.heard("picture")[0]["watch"], "w2")
        side.link.picture("w2", "ex 2", drawing())
        side.fake.until(lambda: any(m.get("picture") for m in side.fake.chat.values()))
        photo = next(m for m in side.fake.chat.values() if m.get("picture"))
        self.assertTrue(photo["picture"].startswith(b"\x89PNG"))
        side.fake.press(photo["message_id"], label="refresh")       # at most every 3 seconds
        side.alive()
        self.assertEqual(sum(k == "picture" for k, _ in side.told), 1)
        time.sleep(3)
        side.fake.press(photo["message_id"], label="refresh")
        side.fake.until(lambda: sum(k == "picture" for k, _ in side.told) == 2, what="the wish for a new one")
        again = [d for k, d in side.told if k == "picture"][1]
        self.assertTrue(again["again"])
        side.link.picture("w2", "ex 2", drawing(0.2), again["again"])
        side.fake.until(lambda: side.fake.chat[photo["message_id"]]["picture"] != photo["picture"], 8, "the new picture")
        self.assertEqual(len(side.fake.calls("sendPhoto")), 1)
        self.assertTrue(side.fake.buttons(photo["message_id"]))     # it can be asked for again

    @each(unwatch=lambda s: s.link.unwatch("w1"), disconnect=lambda s: s.link.disconnect(), close=lambda s: s.link.close())
    def case_pictures_go(self, side, value):
        side.connected()
        photo = self.ask_for_one(side)
        start = time.monotonic()
        value(side)
        self.assertLess(time.monotonic() - start, 1.6)
        side.fake.until(lambda: photo["message_id"] not in side.fake.chat, what="the end of the picture")
        side.fake.press(photo, label="refresh")
        time.sleep(0.7)
        self.assertEqual([k for k, _ in side.told if k == "picture"], [])

    def scene_closed_on_the_way(self, side):
        """Disconnect while Telegram has the picture but its answer isn't here yet."""
        side.connected()
        real = side.fake.reply

        def late(request, code, answer):
            if "photo" in str(answer):
                time.sleep(1)
            real(request, code, answer)
        side.fake.reply = late
        side.link.picture("w1", "ex 1", drawing())
        side.fake.until(lambda: any(m.get("picture") for m in side.fake.chat.values()))
        side.link.disconnect()
        time.sleep(2.5)
        self.assertEqual([m for m in side.fake.chat.values() if m.get("picture")], [])

    def scene_unwatched_on_the_way(self, side):
        """Switched off between the request and the drawing: nothing goes out, or it is gone at once."""
        side.connected()
        side.fake.trouble("slow", 1, "sendPhoto")
        side.link.picture("w1", "ex 1", drawing())
        side.link.unwatch("w1")
        time.sleep(3)
        self.assertEqual([m for m in side.fake.chat.values() if m.get("picture")], [])


@scenes
class LaterOn(unittest.TestCase):
    def scene_a_check_after_fifteen_minutes(self, side):
        side.connected()
        message = side.check()
        side.ahead = 15 * 60 + 5
        side.fake.press(message, label="allow")
        side.fake.until(lambda: not side.fake.waiting)
        time.sleep(0.5)
        self.assertEqual([d for d in side.decisions() if d["allow"]], [])

    def scene_a_picture_after_an_hour(self, side):
        side.connected()
        side.link.picture("w1", "ex 1", drawing())
        number = side.fake.until(lambda: list(side.link.pictures))[0]
        side.ahead = 3605
        side.link.event("ex 1 has passed")      # else the thread looks again after 30 s at the latest
        side.fake.until(lambda: number not in side.fake.chat, 8, "the end of the picture")

    def scene_a_code_after_ten_minutes(self, side):
        side.link.setup(TOKEN)
        side.state("pairing")
        code = side.link.code
        side.ahead = 605
        side.fake.say(f"/start {code}")
        time.sleep(1)
        self.assertNotIn(side.link.state, ("person", "on"))
        self.assertEqual((side.fake.shown(), side.link.seconds_left()), ([], 0))

    def scene_after_an_hour_offline(self, side):
        """The events of a night do not come one by one in the morning."""
        side.connected()
        side.fake.trouble("error", (502, "Bad Gateway"), "sendMessage", times=2)
        for n in range(30):
            side.link.event(f"ex {n} has passed")
        side.fake.until(lambda: side.fake.calls("sendMessage"), 8)
        side.ahead = 2 * 3600
        side.link.event("ex 99 has failed")
        side.message("ex 99", 15)
        time.sleep(1.5)
        self.assertLessEqual(len(side.fake.shown()), 3, side.fake.texts())
        self.assertEqual(side.fake.shown("ex 17 has passed"), [])


class OneByOne(unittest.TestCase):
    """What needs the whole output, or the network, for itself."""

    def setUp(self):
        self.side = Side(self)
        self.addCleanup(self.side.end)

    def test_the_token_is_nowhere(self):
        """Not in what is printed, said, shown or raised, however an answer goes wrong and whatever it says."""
        side, quoted = self.side, urllib.parse.quote(TOKEN, safe="")
        out, crashes = io.StringIO(), []
        words = f"no such bot {TOKEN} {quoted} /bot{TOKEN}/getMe {OTHER_TOKEN}"
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), mock.patch.object(threading, "excepthook", crashes.append):
            side.connected()
            for trouble in (("error", (400, words)), ("error", (500, words)), ("redirect", "http://127.0.0.1:1/bot" + TOKEN),
                            ("nonsense", words.encode()), ("cut", None)):
                for method in ("getUpdates", "sendMessage"):
                    side.fake.trouble(*trouble, method=method)
            said = []
            for n in range(5):
                side.link.event(f"event {n}")
                side.fake.say("nothing")
                time.sleep(0.7)
                said += [side.link.words, side.link.warning, repr(side.link), str(side.link)]
            side.fake.token = OTHER_TOKEN
            side.fake.say("nothing")
            side.state("token", "offline", "unreachable", seconds=15)
            said += [side.link.words, side.link.warning, repr(side.link)]
        self.assertEqual(crashes, [])
        everything = " ".join(map(str, said)) + out.getvalue() + str(side.told) + " ".join(side.fake.texts())
        for secret in (TOKEN, quoted, OTHER_TOKEN, TOKEN.split(":")[1]):
            self.assertNotIn(secret, everything)

    def test_nothing_that_is_raised_holds_the_token(self):
        """An exception keeps the one before it, and a traceback the path of the request."""
        side, seen = self.side, []
        real = threading.Thread.run

        def look(e):
            while e and e not in seen:
                seen.append(e)
                e = e.__cause__ or (None if e.__suppress_context__ else e.__context__)

        def run(thread):
            try:
                real(thread)
            except BaseException as e:
                look(e)
                raise
        side.fake.close()
        with mock.patch.object(threading.Thread, "run", run):
            side.link.setup(TOKEN)
            side.state("offline", "unreachable")
        for e in seen:
            self.assertNotIn(TOKEN.split(":")[1], str(e) + repr(e.args))

    def test_scrub_half_a_token(self):
        half = TOKEN.split(":")[1]
        for text in (half, f"see {half}.", f"x{half}x", f"/bot{half}/getMe"):
            self.assertNotIn(half, mosaic.TelegramLink.scrub(text, TOKEN), text)

    def test_scrub(self):
        scrub = mosaic.TelegramLink.scrub
        for token in (TOKEN, OTHER_TOKEN):      # also one that isn't ours
            for text in (token, urllib.parse.quote(token, safe=""), f"/bot{token}/getMe", f"('{token}',)"):
                self.assertNotIn(token.split(":")[1], scrub(text, TOKEN))
                self.assertNotIn(token.split(":")[1], scrub(OSError(text)))
        self.assertEqual(scrub("nothing to hide at 12:30", TOKEN), "nothing to hide at 12:30")

    def test_the_real_address(self):
        """Without an address from a test: Telegram's own host, its certificate checked, and no proxy from the environment."""
        made = []

        class Connection:
            def __init__(self, host, port=None, **options):
                made.append((host, port, options.get("context")))
                raise OSError("no network in the tests")
        proxies = {n: "http://127.0.0.1:1" for n in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY")}
        with mock.patch("http.client.HTTPSConnection", Connection), mock.patch("http.client.HTTPConnection", Connection), mock.patch.dict(os.environ, proxies):
            link = mosaic.TelegramLink(self.side.folder, lambda *_: None, post=lambda f: f())
            self.side.links.append(link)
            link.setup(TOKEN)
            self.side.fake.until(lambda: made)
        for host, port, context in made:
            self.assertIn((host, port), (("api.telegram.org", None), ("api.telegram.org", 443)))
            self.assertEqual((context.verify_mode, context.check_hostname), (ssl.CERT_REQUIRED, True))

    def test_no_keys_in_a_file(self):
        """SSLKEYLOGFILE makes Python write down the keys of every connection: the token could be read with them."""
        contexts, keys = [], os.path.join(self.side.folder, "keys")

        class Connection:
            def __init__(self, *_args, context=None, **_options):
                contexts.append(context)
                raise OSError("no network in the tests")
        with mock.patch("http.client.HTTPSConnection", Connection), mock.patch.dict(os.environ, SSLKEYLOGFILE=keys):
            link = mosaic.TelegramLink(self.side.folder, lambda *_: None, post=lambda f: f())
            self.side.links.append(link)
            link.setup(TOKEN)
            self.side.fake.until(lambda: contexts)
        self.assertIsNone(contexts[0].keylog_filename)
        self.assertFalse(os.path.exists(keys))

    def test_not_loaded_without_need(self):
        """A Mosaic without Telegram starts without the modules for the network. Newer versions of GTK's Python library load ssl themselves:
        that is there before, and doesn't count."""
        code = ("import sys, importlib.machinery, importlib.util, gi; gi.require_version('Gtk', '3.0'); gi.require_version('Vte', '2.91'); "
                "from gi.repository import Gtk, Vte; before = set(sys.modules); "
                "loader = importlib.machinery.SourceFileLoader('m', sys.argv[1]); sys.dont_write_bytecode = True; "
                "loader.exec_module(importlib.util.module_from_spec(importlib.util.spec_from_loader('m', loader))); "
                "print(sorted({'ssl', 'http.client'} & (set(sys.modules) - before)))")
        done = subprocess.run([sys.executable, "-c", code, PROGRAM], capture_output=True, text=True)
        self.assertEqual(done.stdout.strip(), "[]", done.stderr[-500:])

    def test_only_this_computer_for_tests(self):
        with self.assertRaises(ValueError):
            mosaic.TelegramLink(self.side.folder, lambda *_: None, address=("example.invalid", 80))


# ---------------------------------------------------------------- the window
class Decisions(QuestionCase):
    """The window asks, and the phone too: one decision counts, and a refusal wins."""

    def setUp(self):
        super().setUp()
        self.repo = self.repository("repo")
        self.other = self.folder("repo", "sub")

    def asked(self, folder=None, command="make"):
        return self.ask({"cmd": "check_ok", "check": command, "cwd": folder or self.repo})["answer"]

    def key(self, command="make"):
        return mosaic.project_root(self.repo), command

    def decide(self, decision, cwd=None, ago=0, command="make"):
        now = self.clock.now - ago
        self.ask.decide_check(self.key(command), decision, cwd=cwd or self.repo, sent=(now, now))

    def test_once_from_the_phone(self):
        self.assertEqual(self.asked(), "ask")
        self.assertEqual(list(self.ask.checks), [self.key()])
        self.decide("once")
        self.assertEqual(self.ask.checks, {})
        self.assertEqual(self.asked(), "yes")
        self.assertEqual(self.asked(), "ask")

    def test_only_this_folder_and_command(self):
        self.asked()
        self.decide("once")
        self.assertEqual(self.asked(command="make "), "ask")
        self.assertEqual(self.asked(self.other), "ask")
        self.assertEqual(self.asked(), "yes")

    def test_fifteen_minutes(self):
        self.asked()
        self.decide("once")
        self.clock.now += 15 * 60 + 1
        self.assertEqual(self.asked(), "ask")

    def test_counted_from_the_message(self):
        self.asked()
        self.decide("once", ago=14 * 60)
        self.clock.now += 2 * 60
        self.assertEqual(self.asked(), "ask")

    def test_a_refusal_wins(self):
        for first, second in (("refuse", "once"), ("once", "refuse")):
            for phone_first in (True, False):
                with self.subTest(first=first, phone_first=phone_first):
                    command = f"make {first}{phone_first}"
                    self.assertEqual(self.asked(command=command), "ask")
                    dialog = self.questions[-1]
                    gtk = mosaic.Gtk.ResponseType

                    def computer(decision, dialog=dialog, gtk=gtk):
                        dialog.answer(dialog, gtk.OK if decision == "once" else gtk.REJECT)

                    def phone(decision, command=command):
                        self.decide(decision, command=command)
                    for who, decision in zip((phone, computer) if phone_first else (computer, phone), (first, second)):
                        who(decision)
                    self.assertEqual(self.asked(command=command), "no")

    def test_the_dialog_as_before(self):
        self.assertEqual(self.asked(), "ask")
        self.questions[-1].answer(self.questions[-1], mosaic.Gtk.ResponseType.OK)
        self.assertEqual(self.asked(self.other), "yes")             # a decision at the computer counts for the project


class Recorder:
    """A link that is connected; what the window gives it is in `got`."""
    on, state, warning, name = True, "on", "", "Example Person"

    def __init__(self):
        self.got, self.run = [], types.SimpleNamespace(write=False)

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return lambda *args: self.got.append((name, *args))

    def all(self, name):
        return [args for kind, *args in self.got if kind == name]


class Phones(QuestionCase):
    """The window's side: what it tells the phone, and what it lets the phone do."""

    def setUp(self):
        super().setUp()
        self.repo = self.repository("repo")
        self.phone = self.ask.phone = mosaic.Phone(self.ask)
        self.link = self.phone.link = Recorder()
        for pane in self.ask.panes:
            pane.watch, pane.watched_agent, pane.watch_btn = None, None, Widget()
            pane.start("claude")
        patch = mock.patch.object(mosaic.Phone, "draw", staticmethod(lambda pane: f"drawing of {pane.callsign}"))
        patch.start()
        self.addCleanup(patch.stop)

    # ---------------------------------------------------- checks
    def waiting(self, command="make"):
        self.assertEqual(self.ask({"cmd": "check_ok", "check": command, "cwd": self.repo})["answer"], "ask")
        self.phone.round()
        id, command, root, folder = self.link.all("check")[-1]
        return {"id": id, "command": command, "root": root, "folder": folder, "allow": True, "sent": (self.clock.now, self.clock.now)}

    def answer(self, command="make"):
        return self.ask({"cmd": "check_ok", "check": command, "cwd": self.repo})["answer"]

    def test_told_again_after_a_break(self):
        """STOP HERE and CONNECT: all buttons are dead, so what is still open comes again."""
        press = self.waiting()
        self.question()
        self.after(0)
        self.assertEqual(len(self.after(130)), 1)
        self.link.on = False
        self.phone.says("state", {"state": "saved"})
        self.phone.round()
        self.link.on = True
        self.phone.says("state", {"state": "on"})
        self.phone.round()
        self.phone.round()
        self.assertEqual([args[0] for args in self.link.all("check")], [press["id"]] * 2)
        self.assertEqual(len(self.link.all("question")), 2)

    def test_a_check(self):
        press = self.waiting()
        self.phone.round()
        self.assertEqual(self.link.all("check"), [[press["id"], "make", self.repo, self.repo]])          # told once
        self.phone.says("check", press)
        self.assertIn("phone", self.link.all("void")[-1][1])
        self.assertEqual(self.answer(), "yes")

    def test_refused_from_the_phone(self):
        self.phone.says("check", dict(self.waiting(), allow=False))
        self.assertEqual(self.answer(), "no")

    def test_decided_at_the_computer(self):
        for kind, words in ((mosaic.Gtk.ResponseType.REJECT, "refused"), (mosaic.Gtk.ResponseType.OK, "allowed"),
                            (mosaic.Gtk.ResponseType.DELETE_EVENT, "closed")):
            command = f"make {words}"
            press = self.waiting(command)
            self.questions[-1].answer(self.questions[-1], kind)
            group, said = self.link.all("void")[-1]
            self.assertEqual(group, f"check:{press['id']}")
            self.assertIn(words, said.lower())
            self.assertIn("computer", said.lower())
            if words != "allowed":
                self.phone.says("check", press)                     # both at the same moment: the button was pressed before it was void
                self.assertNotEqual(self.answer(command), "yes")

    def test_another_question_with_the_same_button(self):
        press = self.waiting()
        for change in ({"id": "x"}, {"command": "make clean"}, {"root": "/"}, {"folder": self.folder("repo", "sub")}, {"sent": (self.clock.now - 901,) * 2}):
            with self.subTest(change):
                self.phone.says("check", dict(press, **change))
                self.assertEqual(self.answer(), "ask")
        other = self.new_window()               # another window with the same check
        other.phone = mosaic.Phone(other)
        other.phone.link = Recorder()
        other({"cmd": "check_ok", "check": "make", "cwd": self.repo})
        other.phone.says("check", press)
        self.assertEqual(other({"cmd": "check_ok", "check": "make", "cwd": self.repo})["answer"], "ask")

    def test_asked_again(self):
        """The dialog was closed and the check asks again: the old button is for the old question."""
        press = self.waiting()
        self.questions[-1].answer(self.questions[-1], mosaic.Gtk.ResponseType.DELETE_EVENT)
        self.assertNotEqual(self.waiting()["id"], press["id"])
        self.phone.says("check", press)
        self.assertEqual(self.answer(), "ask")

    def test_the_folder_became_a_link(self):
        press = self.waiting()
        os.rename(self.repo, self.repo + ".old")
        os.symlink(self.folder("evil"), self.repo)
        self.phone.says("check", press)
        self.assertEqual(self.ask.once_allowed, set())

    def test_the_budget_ends(self):
        press = self.waiting()
        self.ask.over_budget = lambda: True
        self.phone.round()
        self.assertIn("budget", self.link.all("void")[-1][1].lower())
        self.phone.says("check", press)
        self.assertEqual(self.ask.once_allowed, set())

    # ---------------------------------------------------- pictures
    def test_only_watched_panes(self):
        self.phone.says("watch", {})
        self.assertEqual(self.link.all("watch_list"), [[[]]])
        self.one.set_watch(True)
        self.phone.says("watch", {})
        (watch, name), = self.link.all("watch_list")[-1][0]
        self.assertEqual((watch, name), (self.one.watch, "ex 1"))
        self.phone.says("picture", {"watch": watch, "again": None})
        self.assertEqual([sent[:4] for sent in self.link.all("picture")], [[watch, "ex 1", "drawing of ex 1", None]])
        for wrong in (None, "", "x", self.two.callsign, 0):
            self.phone.says("picture", {"watch": wrong, "again": None})
        self.assertEqual(len(self.link.all("picture")), 1)

    def test_switched_off_before_the_drawing(self):
        self.one.set_watch(True)
        watch = self.one.watch
        self.one.set_watch(False)
        self.assertEqual(self.link.all("unwatch"), [[watch]])
        self.phone.says("picture", {"watch": watch, "again": 5})
        self.one.set_watch(True)                # on again is another watch: old buttons stay dead
        self.phone.says("picture", {"watch": watch, "again": 5})
        self.assertEqual(self.link.all("picture"), [])

    def test_a_new_agent(self):
        self.one.set_watch(True)
        watch = self.one.watch
        self.one.start("codex")
        self.phone.says("picture", {"watch": watch, "again": None})
        self.assertEqual((self.link.all("picture"), self.one.watch), ([], None))

    def test_disconnected(self):
        self.one.set_watch(True)
        self.link.on = False
        self.phone.says("state", {"state": "off"})
        self.assertIsNone(self.one.watch)
        self.one.set_watch(True)
        self.assertIsNone(self.one.watch)

    # ---------------------------------------------------- questions
    def question(self, to="lead"):
        self.two.role = to
        self.ask.on_ask(self.one, "Which one?", "ex 2")

    def after(self, seconds):
        self.clock.now += seconds
        self.phone.round()
        return self.link.all("question")

    def test_after_two_minutes(self):
        self.question()
        self.assertEqual(self.after(0), [])
        self.assertEqual(self.after(110), [])
        self.assertEqual(self.after(15), [["1", "ex 1", "Which one?"]])
        self.assertEqual(len(self.after(500)), 1)
        self.phone.says("reply", {"number": "1", "text": "the first"})
        self.assertEqual(self.ask.questions["1"]["answer"], "the first")
        self.phone.says("reply", {"number": "1", "text": "the second"})
        self.assertEqual(self.ask.questions["1"]["answer"], "the first")
        self.assertIn("already", self.link.all("void")[-1][1])
        self.phone.says("reply", {"number": "9", "text": "to nobody"})

    def test_answered_in_time(self):
        self.question()
        self.after(0)
        self.ask.on_reply("1", "that one")
        self.assertEqual(self.after(200), [])

    def test_only_what_reaches_the_top(self):
        self.question()
        self.ask.open().role = "hyper"
        self.ask.panes[-1].watch, self.ask.panes[-1].watch_btn = None, Widget()
        self.after(0)
        self.assertEqual(self.after(200), [])

    def test_a_task_of_another_pane(self):
        """The file of a task says which pane it is, and any agent can write it. Only a pane that has the task is meant by a reply."""
        self.one.tasks, self.two.tasks = {"mine": 1.0}, {}
        for number, who, key, meant in ((1, "ex 1", "mine", self.one.key), (2, "LEAD 7", "other", None), (2, "ex 2", "other", None), (1, "LEAD 7", "mine", None),
                                        (9, "ex 9", "mine", None)):
            task = types.SimpleNamespace(key=key, path="/x/a.md", d={"state": "working", "pane": number, "who": who})
            self.phone.known = None
            self.phone.tasks_seen([task])
            task.d["state"] = "passed"
            del self.link.got[:]
            self.phone.tasks_seen([task])
            (words, *more), = self.link.all("event")
            self.assertIn("passed", words)
            with self.subTest(who=who, pane=number, task=key):
                self.assertEqual(more[2] if len(more) > 2 else None, meant)

    def test_equal_names(self):
        """Two panes with the same name: the number tells them apart."""
        self.one.callsign = self.two.callsign = "claude"
        names = [self.phone.name(p) for p in (self.one, self.two)]
        self.assertEqual(len(set(names)), 2, names)
        self.assertIn("2", names[1])
        self.two.callsign = "other"
        self.assertEqual([self.phone.name(p) for p in (self.one, self.two)], ["claude", "other"])

    def test_an_answer_for_somebody_who_has_gone(self):
        """Another agent runs in the pane that asked, or none: nobody gets it, and the phone hears so."""
        for gone in (lambda: self.two.start("claude"), self.two.exit):
            self.two.start("claude")
            self.ask.questions["7"] = {"pane": self.two, "to": self.one, "text": "May I?", "answer": None, "polled": self.clock.now - 60, "read": False,
                                       "agent": self.two.agent_now()}
            gone()
            del self.link.got[:]
            self.two.queue.clear()
            self.phone.says("reply", {"number": "7", "text": "yes"})
            self.assertEqual(self.two.queue, [])
            self.assertIn("Nobody waits for this answer any more", str(self.link.got))

    def test_the_chosen_pane_is_closed(self):
        """What you write next goes to nobody, until you choose again or 30 minutes have passed."""
        self.link.run.write, delivered = True, []
        with mock.patch.object(self.phone, "deliver", lambda entry, *_: delivered.append(entry["name"])), \
                mock.patch.object(self.phone, "top", lambda: self.two):
            self.phone.says("choose", {"key": self.one.key})
            write = lambda text: self.phone.says("text", {"text": text, "about": None})
            write("first")
            self.assertEqual(delivered, ["ex 1"])
            self.ask.close(self.one)
            for text in ("second", "third"):
                del self.link.got[:]
                write(text)
                self.assertEqual(delivered, ["ex 1"], "it went to another pane")
                self.assertRegex(str(self.link.got), r"(?s)ex 1.*closed.*/to")
            self.clock.now += 1801
            write("later")
            self.assertEqual(delivered, ["ex 1", "ex 2"])

    def test_a_lead_asks_an_executor(self):
        """That is no question for the user, whoever else is there."""
        self.one.role = "lead"
        self.question("exec")
        self.ask.open().role = "hyper"
        self.ask.panes[-1].watch, self.ask.panes[-1].watch_btn = None, Widget()
        self.after(0)
        self.assertEqual(self.after(200), [])

    # ---------------------------------------------------- what happens
    def test_tasks(self):
        """The first look tells nothing; afterwards one line for each that ends."""
        os.makedirs(".tasks", exist_ok=True)
        self.send(1, "old", body="Do it.\n")
        self.report("old")
        self.phone.tasks_seen(mosaic.project_tasks(self.root))
        self.assertEqual(self.link.got, [])

        def task(name, state, over=False):
            return types.SimpleNamespace(key=name, path=f"/x/.tasks/{name}.md", d={"state": state, "given": 1, "pane": 1, "who": "ex 1", "over_budget": over})
        self.phone.tasks_seen([task("a", "running"), task("b", "running"), task("c", "running")])
        self.phone.tasks_seen([task("a", "passed"), task("b", "failed"), task("c", "failed", True)])
        self.phone.tasks_seen([task("a", "passed"), task("b", "failed"), task("c", "failed", True)])
        self.assertEqual([args[0] for args in self.link.all("event")], ["ex 1: passed", "ex 1: failed", "ex 1: failed, over budget"])

    def test_approval_and_nothing_more(self):
        """That a pane waits is told, also with AUTO-ALLOW ON; not for what."""
        self.ask.strict_checks = False
        self.ask.on_signal(self.one, "approval", None)
        (text, _watch, file, *_), = self.link.all("event")
        self.assertIn("approval", text)
        self.assertIn("computer", text)
        self.assertIsNone(file)

    def test_stuck(self):
        """An agent that goes in circles: told once, and never what it repeats."""
        self.one.set_circles(self.one.current, [])
        self.link.got.clear()
        hits = [(("log", 1), "secret-command --again")]
        for _ in range(3):
            self.one.current = self.one.current or "x"
            self.one.set_turn("working")
            self.one.set_circles(self.one.current, hits)
        found = self.link.all("event")
        self.assertEqual([args[0] for args in found], ["ex 1: stuck?"])
        self.assertNotIn("secret", str(found))

    def test_has_finished(self):
        """Whoever has nobody above, after more than a minute of work; not every executor after each turn."""
        for role, minutes, told in (("hyper", 2, 1), (None, 2, 1), ("hyper", 0.5, 0), ("exec", 2, 0)):
            with self.subTest(role=role, minutes=minutes):
                self.link.got.clear()
                self.one.role = role
                self.ask.on_signal(self.one, "prompt", None)
                self.one.turn_at = time.time() - 60 * minutes
                self.clock.now = time.time()
                self.ask.on_signal(self.one, "stop", None)
                self.assertEqual([args[0] for args in self.link.all("event")], ["ex 1: has finished"] * told)

    def test_status(self):
        self.one.set_turn("approval")
        self.two.exit()
        self.phone.says("status", {})
        (_head, lines), = self.link.all("reply")
        self.assertEqual(len(lines), 2)
        self.assertRegex(lines[0], "^ex 1: .*approval")
        self.assertRegex(lines[1], "^ex 2: no agent")
        self.assertNotIn(self.root, str(lines))


class NoWayIn(QuestionCase):
    """Agents can't switch it on, watch a pane, pair, read the code or send through it."""

    def test_no_request(self):
        for cmd in ("telegram", "phone", "watch", "unwatch", "pair", "picture", "decide", "decide_check", "connect", "disconnect", "code",
                    "event", "set_watch"):
            for more in ({}, {"pane": 1, "on": True}):
                with self.subTest(cmd), self.assertRaises(SystemExit):
                    self.ask(dict(more, cmd=cmd))

    def test_nothing_told(self):
        """The answers for agents don't know the word."""
        self.one.watch = "secret-watch-id"
        for request in ({"cmd": "status"}, {"cmd": "pane", "pane": "1"}, {"cmd": "whoami", "me": 1}):
            with contextlib.suppress(SystemExit):
                answer = json.dumps(self.ask(request)).lower()
                self.assertNotRegex(answer, "telegram|watch")

    def test_no_command(self):
        """`mosaic telegram` and the like are no commands."""
        with open(PROGRAM) as f:
            text = f.read()
        self.assertIn("class TelegramLink", text)
        self.assertNotRegex(text, r"(?i)environ[^\n]*telegram|MOSAIC_TELEGRAM|(cmd|sys\.argv\[1\]|words\[0\]) (==|in) [^\n]*telegram")


# Runs in a process of its own, with the program's real window: step by step, while GTK works.
REAL = r'''
import glob, io, json, os, sys, time, unittest.mock
sys.path.insert(0, sys.argv[2])
import cairo
from in_window import FOLDER, Gdk, Gtk, click, every, finish, mosaic, play, press, window, words
from fake_telegram import BOT, STRANGER, TOKEN, USER, FakeTelegram
fake = FakeTelegram()
class Link(mosaic.TelegramLink):
    def __init__(self, *args, **options):
        super().__init__(*args, address=(fake.host, fake.port), **options)

mosaic.TelegramLink = Link
opened = []
mosaic.open_outside = opened.append

def colors(data):
    """How many pixels of each colour, and the size."""
    picture = cairo.ImageSurface.create_from_png(io.BytesIO(data))
    w, h, row, bytes_ = picture.get_width(), picture.get_height(), picture.get_stride(), bytes(picture.get_data())
    count = {}
    for y in range(0, h, 3):
        for x in range(0, w, 3):
            b, g, r = bytes_[y * row + 4 * x:y * row + 4 * x + 3]
            count[r, g, b] = count.get((r, g, b), 0) + 1
    return w, h, count

def steps():
    app, = [w for w in Gtk.Window.list_toplevels() if isinstance(w, mosaic.Mosaic)]
    one, two = app.panes
    yield lambda: one.term.get_mapped() and one.pid and two.pid
    assert not app.phone.link and not fake.asked and not one.watch_btn.get_visible(), "without setup something happened"
    app.phone.open()
    assert not app.phone.setup, "it opens without a click"
    with unittest.mock.patch.object(mosaic, "real_click", lambda: True):        # the menu itself is not the matter here
        app.phone.open()
    yield lambda: app.phone.setup and every(app.phone.setup, Gtk.Button)[0].get_mapped()
    link, setup = app.phone.link, app.phone.setup
    say = lambda: " ".join(words(setup))
    assert "BotFather" in say() and "end-to-end" in say() and "/start " not in say(), say()
    assert not every(setup, Gtk.Entry)
    next(b for b in every(setup, Gtk.Button) if "OPEN" in " ".join(words(b))).clicked()
    click(setup, "OPEN @BotFather", sent=True)
    assert opened == [] and not every(setup, Gtk.Entry), "a click of another program counts"
    click(setup, "OPEN @BotFather")
    assert opened == ["https://t.me/BotFather"]
    entry, = every(setup, Gtk.Entry)
    assert not entry.get_visibility(), "the token can be read on the screen"
    entry.set_text("hello")
    click(setup, "NEXT")
    assert "not a token" in say() and not fake.asked and not fake.paths, say()
    every(setup, Gtk.Entry)[0].set_text("  " + TOKEN + "\n")
    yield lambda: every(setup, Gtk.Button)[0].get_mapped()
    click(setup, "NEXT")
    yield lambda: link.state == "pairing" and "/start " + link.code in say() and BOT["username"] in say()
    assert TOKEN not in say() and "BotFather's answer" in say() and "can deceive you" in say(), say()
    fake.say("/start")
    fake.say("/start " + link.code[:-1])
    yield lambda: "not this line. Use COPY." in say()
    fake.say("/start " + "x" * 11, sender=STRANGER)
    yield lambda: "wrong code" in say()
    assert "/start " + link.code in say() and not fake.shown()
    link.code_at = tuple(t - 601 for t in link.code_at)
    yield lambda: "NEW CODE" in say()
    click(setup, "NEW CODE")
    yield lambda: link.code and "/start " + link.code in say()
    fake.say("/start " + link.code)
    yield lambda: "Is this you?" in say()
    assert USER["first_name"] in say() and f"account id {USER['id']}" in say(), say()
    assert "Somebody sent" not in say() and "Telegram number" not in say(), say()
    yield 0.2
    click(setup, "CONNECT")
    yield lambda: link.on and "Connected as" in say() and one.watch_btn.get_visible()
    setup.destroy()
    assert not one.watch and not two.watch

    one.term.feed(b"\x1b[?25l\x1b[2J\x1b[H\x1b[48;2;250;10;20m" + b" " * 200 + b"\x1b[0m\r\n\x1b[48;2;10;200;30m" + b" " * 200 + b"\x1b[0m\r\n")
    two.term.feed(b"\x1b[?25l\x1b[2J\x1b[H\x1b[48;2;1;2;250m" + b" " * 900 + b"\x1b[0m")
    yield 0.3
    one.watch_btn.clicked()
    click(app, button=one.watch_btn, sent=True)
    assert not one.watch, "another program switched it on"
    click(app, button=one.watch_btn)
    assert one.watch and not two.watch
    fake.say("/watch")
    yield lambda: fake.shown("Which pane")
    listed = fake.shown("Which pane")[0]
    assert len(fake.buttons(listed)) == 1, fake.buttons(listed)
    fake.press(listed, data=fake.buttons(listed)[0][1])
    yield lambda: [m for m in fake.chat.values() if m.get("picture")]
    number, photo = next((n, m) for n, m in fake.chat.items() if m.get("picture"))
    w, h, seen = colors(photo["picture"])
    background = mosaic.rgba(app.colors["bg"])
    background = tuple(round(255 * c) for c in (background.red, background.green, background.blue))
    for color in ((250, 10, 20), (10, 200, 30), background):
        assert seen.get(color, 0) > 100, (color, sorted(seen.items(), key=lambda x: -x[1])[:6])
    assert (1, 2, 250) not in seen, "the other pane is in the picture"
    assert w + h <= 10_000 and max(w, h) <= 20 * min(w, h) and len(photo["picture"]) < 10**7
    print("PICTURE", w, h, len(photo["picture"]))

    one.term.feed(b"\x1b[2J\x1b[H\x1b[48;2;200;5;210m" + b" " * 300 + b"\x1b[0m")
    yield 3.1                                   # at most every 3 seconds
    fake.press(number, label="refresh")
    yield lambda: fake.chat[number]["picture"] != photo["picture"]
    _w, _h, seen = colors(fake.chat[number]["picture"])
    assert seen.get((200, 5, 210), 0) > 100 and (250, 10, 20) not in seen, "Refresh shows an old picture"
    assert len(fake.calls("sendPhoto")) == 1 and fake.buttons(number)

    # the token: not with any process we started, nor in a file besides its own, nor on the screen
    for path in glob.glob("/proc/[0-9]*/cmdline") + [f"/proc/{p.pid}/environ" for p in app.panes]:
        try:
            with open(path, "rb") as f:
                assert TOKEN.encode() not in f.read(), path
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            pass
    app.autosave()
    holds = []
    for folder in (os.environ["HOME"], os.environ["XDG_RUNTIME_DIR"], FOLDER):
        for path, _d, files in os.walk(folder):
            for name in files:
                full = os.path.join(path, name)
                if os.path.isfile(full):
                    with open(full, "rb") as f:
                        text = f.read()
                    if TOKEN.encode() in text:
                        holds.append(full)
                    assert one.watch.encode() not in text and link.name.encode() not in text or name == "telegram.json", full
    assert holds == [os.environ["HOME"] + "/.config/mosaic-term/telegram.json"], holds
    assert not any(TOKEN in w for top in Gtk.Window.list_toplevels() for w in words(top))

    click(app, button=one.watch_btn)
    yield lambda: number not in fake.chat
    finish(app)

def steps_beside_it():
    """The Telegram window is open, in each of its steps, and Mosaic goes on as ever: real keys reach a pane."""
    app = window()
    one, two = app.panes
    yield lambda: one.term.get_mapped() and one.pid and two.pid
    yield 0.6
    seen = [0]

    def reaches():
        seen[0] += 1
        word = f"key{seen[0]}x"
        pane = app.panes[seen[0] % 2]
        pane.term.grab_focus()
        press(pane.term, word)
        yield lambda: word in pane.read_lines(5)
    with unittest.mock.patch.object(mosaic, "real_click", lambda: True):
        app.phone.open()
        setup = app.phone.setup
        app.phone.open()
        assert app.phone.setup is setup and len([w for w in Gtk.Window.list_toplevels() if isinstance(w, mosaic.TelegramSetup)]) == 1, "two windows"
        yield lambda: every(setup, Gtk.Button)[0].get_mapped()
        link, say = app.phone.link, lambda: " ".join(words(app.phone.setup))
        presented, real = [], setup.present
        setup.present = lambda: (presented.append(1), real())

        def ways(cancels):
            """Shown in this step: how to close, and what that does."""
            assert [1 for b in every(app.phone.setup, Gtk.Button) if " ".join(words(b)) == "CLOSE" and b.get_mapped()] == [1], say()
            assert ("Closing now cancels the setup. Nothing is saved." if cancels else "Closing this window does not disconnect.") in say(), say()

        yield from reaches()
        ways(True)
        click(setup, "I HAVE A TOKEN")
        yield 0.1
        yield from reaches()
        ways(True)
        assert not every(setup, Gtk.Entry)[0].get_text(), "the keys went into the token"
        every(setup, Gtk.Entry)[0].set_text(TOKEN)
        click(setup, "NEXT")
        yield lambda: link.code and "/start " + link.code in say()
        yield from reaches()
        ways(True)
        # the X, Escape and CLOSE: each cancels the setup, and the code is worth nothing afterwards
        for close in (lambda: setup.close(), lambda: press(setup, keys=[Gdk.KEY_Escape]), lambda: click(setup, "CLOSE")):
            code, old = link.code, setup
            close()
            yield lambda: app.phone.setup is None
            yield from reaches()
            fake.say("/start " + code)
            yield 0.4
            assert not link.run and not link.code and not os.path.exists(os.environ["HOME"] + "/.config/mosaic-term/telegram.json")
            app.phone.open()
            setup = app.phone.setup
            assert setup is not old
            yield lambda: every(setup, Gtk.Button)[0].get_mapped()
            click(setup, "I HAVE A TOKEN")
            every(setup, Gtk.Entry)[0].set_text(TOKEN)
            yield 0.1
            click(setup, "NEXT")
            yield lambda: link.code and "/start " + link.code in say() and link.state == "pairing"
        presented, real = [], setup.present
        setup.present = lambda: (presented.append(1), real())
        two.term.grab_focus()
        fake.say("/start " + link.code)
        yield lambda: "Is this you?" in say()
        ways(True)
        assert not presented and app.get_focus() is two.term, "a message from the phone took the keyboard"
        yield from reaches()
        yield 0.1
        click(setup, "CONNECT")
        yield lambda: link.on and "Connected as" in say()
        yield from reaches()
        ways(False)

        # the switch: off, only by a real click, and off again after every end of the connection
        def switch():
            box, = every(app.phone.setup, Gtk.CheckButton)
            assert "write to agents from the phone" in " ".join(words(box)), words(box)
            return box
        assert link.run.write is False and not switch().get_active()
        assert "unlocked phone" in say(), say()
    switch().clicked()
    yield 0.1
    click(setup, button=switch(), sent=True)
    yield 0.1
    assert link.run.write is False and not switch().get_active(), "another program switched it on"
    click(setup, button=switch())
    yield lambda: link.run.write is True and switch().get_active()
    click(setup, button=switch())
    yield lambda: link.run.write is False and not switch().get_active()
    click(setup, button=switch())
    yield lambda: link.run.write is True
    click(setup, "CLOSE")
    yield lambda: app.phone.setup is None
    assert link.on and link.run.write is True, "closing the window has ended the connection"
    with open(os.environ["HOME"] + "/.config/mosaic-term/telegram.json") as f:
        assert "write" not in f.read()
    app.autosave()
    with unittest.mock.patch.object(mosaic, "real_click", lambda: True):
        app.phone.open()
    yield 0.2
    click(app.phone.setup, "STOP HERE")
    yield lambda: not link.on and "CONNECT AND WRITE" in say()
    yield from reaches()
    click(app.phone.setup, "CONNECT")
    yield lambda: link.on
    assert link.run.write is False
    click(app.phone.setup, "STOP HERE")
    yield lambda: not link.on and "CONNECT AND WRITE" in say()
    click(app.phone.setup, "CONNECT AND WRITE")
    yield lambda: link.on and link.run.write is True
    finish(app)

def steps_banner():
    """After a start the banner asks too, with both buttons; saying nothing about writing means off."""
    app = window()
    yield lambda: app.banner.get_mapped()
    next(b for b in every(app.banner, Gtk.Button) if " ".join(words(b)) == "CONNECT AND WRITE").clicked()
    click(app.banner, "CONNECT AND WRITE", sent=True)
    yield 0.5
    assert not fake.asked and not app.phone.on, "it connected without a click"
    click(app.banner, "CONNECT AND WRITE")
    yield lambda: app.phone.on and app.phone.link.run.write is True
    finish(app)

def steps_again():
    """The next start, with the setup that was saved: a banner asks, and before the click nothing goes out."""
    app, = [w for w in Gtk.Window.list_toplevels() if isinstance(w, mosaic.Mosaic)]
    yield lambda: app.banner.get_mapped()
    said = " ".join(words(app.banner))
    assert USER["first_name"] in said and f"account id {USER['id']}" in said, said
    next(b for b in every(app.banner, Gtk.Button) if "CONNECT" in " ".join(words(b))).clicked()
    click(app.banner, "CONNECT", sent=True)
    yield 1
    assert not fake.asked and not fake.paths and not app.phone.on, "it connected without a click"
    assert not any(p.watch or p.watch_btn.get_visible() for p in app.panes), "a pane is watched again"
    click(app.banner, "CONNECT")
    yield lambda: app.phone.on and any(p.get("timeout") for _m, p, _f, _t in fake.calls("getUpdates"))
    fake.say("/status")
    yield lambda: fake.shown("Your panes")
    finish(app)

play(globals()[sys.argv[4]](), "2x1", lambda: f"{fake.texts()} {[a[0] for a in fake.asked]}")
'''


@scenes
class RealWindow(unittest.TestCase):
    def scene_from_the_setup_to_a_picture(self, _side):
        """The dialog, the paper plane and the colours of a real terminal, on a display that nobody sees."""
        self.window("steps", "steps_again")

    def scene_beside_the_open_window(self, _side):
        """Typing in a pane while the Telegram window is open; closing it; the switch for writing."""
        self.window("steps_beside_it", "steps_banner")

    def window(self, *parts):
        if PRETEND:
            self.skipTest("the pretended Mac is inside the test's own process; this one starts the program as it is")
        ends = []
        here = types.SimpleNamespace(folder=tempfile.mkdtemp(prefix="t-", dir=TEMP), addClassCleanup=lambda *end: ends.append(end))
        try:
            self.play(here, parts)
        finally:
            for end, *args in reversed(ends):
                end(*args)

    def play(self, here, parts):
        names, env = surroundings(here.folder)
        shown = display(here, env)
        if not shown:
            self.skipTest("this needs a virtual display: a Mac has none, elsewhere Xvfb or broadwayd must be installed")
        for steps in parts:
            done = subprocess.run([sys.executable, "-c", REAL, PROGRAM, os.path.dirname(os.path.abspath(__file__)), names["project"], steps],
                                  env=dict(env, **shown), cwd=names["project"], capture_output=True, text=True, timeout=50)
            self.assertIn("ALL DONE", done.stdout, done.stderr[-3000:])
            self.assertEqual(done.returncode, 0, done.stderr[-3000:])
            self.assertLess(float(re.search(r"CLOSED (\S+)", done.stdout).group(1)), 1.6)
            self.assertNotIn("Traceback", done.stderr)
            self.assertNotIn(TOKEN, done.stdout + done.stderr)
