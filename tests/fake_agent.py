"""A small program that looks like `claude`, `codex` or `agy` on the screen, for tests in a real window. It calls nobody and thinks nothing.

It draws the input line and the prompts in the form of the real ones (invented words), reads keys one by one as they do, and tells Mosaic what it does
through the hooks that Mosaic gave it. Every byte that it gets is noted in ~/agents/<pane>.jsonl with the
moment, and when a prompt has been drawn ("prompt") and is gone again ("free"). The test steers it through the socket
~/agents/<pane>.sock, with lines of JSON: {"screen": ..., "text": ..., "signal": ..., ...}, see `order`.
"""
import json
import os
import re
import select
import shutil
import signal
import socket
import subprocess
import sys
import termios
import time
import tty
import uuid

TOOL, HOME, PANE = os.path.basename(sys.argv[0]), os.environ["HOME"], os.environ.get("MOSAIC_PANE", "0")
RULE = "─"
PROMPTS = {
    "claude": {"permission": [RULE * 60, " Bash command", "", "    make test", "", "  Do you want to proceed?", " ❯ 1. Yes",
                              "   2. Yes, and don't ask again for: make *", "   3. No", "", " Esc to cancel · Tab to amend"],
               "menu": [RULE * 60, " Select model", "", " ❯ 1. Default (recommended)", "   2. Opus", "", " Enter to confirm · Esc to exit"]},
    "codex": {"permission": ["", "  Would you like to run the following command?", "", "  $ make test", "", "› 1. Yes, proceed (y)",
                             "  2. No, and tell Codex what to do differently (esc)", "", "  Press enter to confirm or esc to cancel"],
              "menu": ["  Select Model and Effort", "", "› 1. MODEL-A (current)  Demo model.", "  2. MODEL-B            Demo model.", "",
                       "  enter select · esc back"]}}
PROMPTS["agy"] = {"permission": ["Create file", RULE * 40, "", "~/toy/a.py  +1", "  1  + x = 1", "", "Allow creation of this file?", "> 1. Yes, allow creation",
                                 "  2. No, deny creation", "", "  ↑/↓ Navigate · tab Amend · f full diff", "esc to cancel      Toy Model"],
                  "menu": ["Accept this file edit?", "  1. Yes, accept this change", "> 2. No, reject this change", "", "esc to cancel      Toy Model"]}


class Agent:
    def __init__(self):
        self.sid, self.text, self.screen, self.said = str(uuid.uuid4()), "", "box", "● Done."
        self.confirm = self.hooks = True        # does it tell that it got a prompt; does it have today's hooks
        self.echo = 0                           # seconds until a paste is seen on the screen
        self.on_paste = self.on_enter = None    # an order to follow at that moment
        self.answer = "All good."               # what it says at the end of a turn; None: it goes on working
        self.ahead = 0                          # the clock of the test
        self.tight = False                      # Codex' status line without an empty line above it
        self.rows = None                        # another form of its prompt than the usual one
        self.every, self.turned = 0, 0          # a spinner that turns every so many seconds, 0: none
        self.later, self.pasting, self.pasted = [], None, ""
        self.prompt = False                     # is one on the screen
        os.makedirs(HOME + "/agents", exist_ok=True)
        self.notes = open(f"{HOME}/agents/{PANE}.jsonl", "a")
        if TOOL == "claude":
            for folder in ("/.claude/projects/x", "/.claude/sessions"):
                os.makedirs(HOME + folder, exist_ok=True)
            with open(f"{HOME}/.claude/sessions/{os.getpid()}.json", "w") as f:
                json.dump({"sessionId": self.sid}, f)
            self.log = open(f"{HOME}/.claude/projects/x/{self.sid}.jsonl", "a")
        else:
            os.makedirs(HOME + "/.codex/sessions/2026/01/02", exist_ok=True)
            self.log = open(f"{HOME}/.codex/sessions/2026/01/02/rollout-2026-01-02T03-04-05-{self.sid}.jsonl", "a")

    def note(self, kind, text=""):
        self.notes.write(json.dumps([kind, text, time.monotonic()]) + "\n")
        self.notes.flush()

    # ------------------------------------------------------------ to Mosaic
    def tell(self, event, sid=None, **more):
        """As the real ones do: Claude through the hooks of its settings, Codex through `notify`, only when a turn ends."""
        sid = sid or self.sid
        if not self.hooks:                      # the program that an older Mosaic had: no word about its hooks
            word = {"UserPromptSubmit": "prompt", "Stop": "stop", "SessionStart": "start", "Notification": "approval"}.get(event)
            return self.forge(word, sid) if word else None
        if TOOL == "claude" and "--settings" in sys.argv:
            with open(os.path.expanduser(sys.argv[sys.argv.index("--settings") + 1])) as f:
                groups = json.load(f)["hooks"].get(event, [])
            for hook in [h for g in groups for h in g["hooks"]]:
                subprocess.run(hook["command"], shell=True, input=json.dumps({"session_id": sid, "hook_event_name": event, **more}), text=True)
        elif TOOL == "codex" and event == "Stop":
            notify = json.loads(re.search(r"notify=(\[.*?\])", " ".join(sys.argv[1:])).group(1))
            subprocess.run(notify + [json.dumps({"type": "agent-turn-complete", "thread-id": sid})])

    def forge(self, event, sid=None, **more):
        """What any agent could send to the socket by itself."""
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as c:
            c.settimeout(2)
            c.connect(os.environ["MOSAIC_SOCKET"])
            c.sendall((json.dumps({"cmd": "signal", "from": int(PANE), "event": event, "session": sid or self.sid, **more}) + "\n").encode())
            c.recv(100)

    def write(self, **line):
        now = time.time() + self.ahead
        line["timestamp"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(now)) + f".{int(now % 1 * 1000):03d}Z"
        self.log.write(json.dumps(line) + "\n")
        self.log.flush()

    def finish(self):
        """The end of a turn, with everything around the last answer that is not the answer."""
        text = self.answer
        if TOOL == "claude":
            def said(words, reason="end_turn", side=False, kind="text", **more):
                self.write(type="assistant", isSidechain=side, sessionId=self.sid, message={
                    "id": uuid.uuid4().hex, "role": "assistant", "stop_reason": reason, "content": [{"type": kind, kind: words}]}, **more)
            said("BETWEEN two tools", "tool_use")
            self.write(type="user", isSidechain=False, message={"role": "user", "content": [{"type": "tool_result", "content": "TOOL result"}]})
            said("THINKING", kind="thinking")
            said(text)
            said("of a SUBAGENT", side=True)
            said("API error", isApiErrorMessage=True)
        else:
            self.write(type="response_item", payload={"type": "message", "role": "assistant", "phase": "commentary",
                                                      "content": [{"type": "output_text", "text": "BETWEEN two tools"}]})
            self.write(type="event_msg", payload={"type": "task_complete", "last_agent_message": text})
        self.said, self.screen = "● Done.", "box"
        self.draw()
        self.tell("Stop")

    # ------------------------------------------------------------ the screen
    def draw(self):
        wide = shutil.get_terminal_size().columns
        lines = [*self.said.split("\n"), ""]
        if self.screen in ("permission", "menu"):
            lines = self.rows or PROMPTS[TOOL][self.screen]
        else:
            if self.screen == "working":
                lines = ["• Working (12s • esc to interrupt)", ""] if TOOL == "codex" else ["✶ Gesticulating… (12s)", ""]
            shown = self.text
            if len(shown) > (1000 if TOOL == "codex" else 800):
                shown = f"[Pasted Content {len(shown)} chars]" if TOOL == "codex" else "[Pasted text #1]"
            room = wide - 3
            box = [part[i:i + room] for part in shown.split("\n") for i in range(0, len(part) or 1, room)]
            if TOOL == "codex":
                lines += ["", "› " + (box[0] or "Ask Codex to do anything"), *("  " + b for b in box[1:]), *([] if self.tight else [""]), "  ? for shortcuts"]
            else:
                lines += [RULE * (wide - 1), (">" if TOOL == "agy" else "❯") + "\xa0" + box[0], *("  " + b for b in box[1:]), RULE * (wide - 1), "  ? for shortcuts"]
        out = "\x1b[?25l\x1b[2J\x1b[H" + "\r\n".join(line[:wide] for line in lines)
        if TOOL == "codex" and self.screen in ("box", "working"):
            last = next(i for i, line in enumerate(lines) if line.startswith("› ")) + (len(box) - 1)
            out += f"\x1b[{last + 1};{3 + len(box[-1])}H"
        sys.stdout.write(out + "\x1b[?25h")
        sys.stdout.flush()
        if self.prompt != (self.screen in ("permission", "menu")):
            self.prompt = not self.prompt
            self.note("prompt" if self.prompt else "free")

    # ------------------------------------------------------------ what comes in
    def order(self, o):
        for name in ("text", "screen", "said", "confirm", "hooks", "echo", "on_paste", "on_enter", "answer", "ahead", "later", "every", "rows", "tight"):
            if name in o:
                setattr(self, name, o[name])
        if "fill" in o:                         # so many lines of old output
            sys.stdout.write("\x1b[?2004h" + "".join(f"old line {n}\r\n" for n in range(o["fill"])))
        self.draw()
        if "signal" in o:
            self.tell(o["signal"], o.get("sid"), **o.get("more", {}))
        if "forge" in o:
            self.forge(o["forge"], o.get("sid"), **o.get("more", {}))
        if o.get("finish"):
            self.finish()
        if o.get("exit"):
            sys.stdout.write("\x1b[2J\x1b[H\x1b[?2004l")
            sys.exit(0)

    def key(self, key):
        self.note("key", key)
        if self.screen in ("permission", "menu"):
            if key in "\r\n123yn\x1b":
                self.note("ANSWERED", key)
        elif key == "\r":
            self.submit()
        elif key in ("\x7f", "\b"):
            self.text = self.text[:-1]
        elif key == "\x1b":
            self.note("escape")                 # it only closes a list: it goes on as before
        elif key >= " ":
            self.text += key
        self.draw()

    def submit(self):
        if self.on_enter:
            order, self.on_enter = self.on_enter, None
            return self.order(order)
        if not self.text:
            return
        self.note("submit", self.text)
        self.text = ""
        self.screen = "working"
        self.draw()
        if self.confirm:
            self.tell("UserPromptSubmit")
        if self.answer is not None:
            self.later.append((time.monotonic() + 0.3, self.finish))

    def paste(self, text):
        text = text.replace("\r", "\n")         # so the terminal sends the ends of lines
        self.note("paste", text)
        if self.screen in ("permission", "menu"):
            return

        def show():
            self.text += text
            if self.on_paste:
                order, self.on_paste = self.on_paste, None
                return self.order(order)
            self.draw()
        if self.echo:
            self.later.append((time.monotonic() + self.echo, show))
        else:
            show()

    def read(self, text):
        while text:
            if self.pasting is None:
                if text.startswith("\x1b[200~"):
                    self.pasting, text = "", text[6:]
                else:
                    self.key(text[0])
                    text = text[1:]
            else:
                self.pasting += text
                text = ""
                if "\x1b[201~" in self.pasting:
                    done, text = self.pasting.split("\x1b[201~", 1)
                    self.pasting = None
                    self.paste(done)

    def run(self):
        path = f"{HOME}/agents/{PANE}.sock"
        if os.path.exists(path):
            os.remove(path)
        orders = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        orders.bind(path)
        orders.listen(5)
        signal.signal(signal.SIGWINCH, lambda *_: self.draw())
        old = termios.tcgetattr(0)
        tty.setraw(0)
        sys.stdout.write("\x1b[?2004h")
        try:
            self.draw()
            self.tell("SessionStart")
            self.note("ready", self.sid)
            while True:
                ready, _, _ = select.select([0, orders], [], [], min(0.05, self.every or 1))
                if 0 in ready:
                    data = os.read(0, 65536)
                    if not data:
                        return
                    while True:                 # a character may be cut in two
                        try:
                            text = data.decode()
                            break
                        except UnicodeDecodeError:
                            data += os.read(0, 1)
                    self.read(text)
                if orders in ready:
                    with orders.accept()[0] as c, c.makefile() as f:
                        for line in f:
                            self.order(json.loads(line))
                            c.sendall(b"ok\n")
                now = time.monotonic()
                if self.every and now - self.turned >= self.every * 0.9:
                    self.turned = now
                    sys.stdout.write("\x1b7\x1b[1;50H" + "✶✸✹✺"[int(now / self.every) % 4] + "\x1b8")
                    sys.stdout.flush()
                due, self.later = [f for at, f in self.later if at <= now], [x for x in self.later if x[0] > now]
                for f in due:
                    f()
        finally:
            termios.tcsetattr(0, termios.TCSADRAIN, old)


if __name__ == "__main__":
    if TOOL == "agy" and len(sys.argv) > 1:     # Mosaic also asks it for its limits and models
        sys.exit(1)
    Agent().run()
