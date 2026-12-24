"""Databases as Antigravity (agy) writes them, with invented numbers. No part of them comes from a real file.

It needs nothing of the program, because the fake agy of the window test uses it too.
"""
import os
import sqlite3
import uuid

NEON = "gemini-4-neon"


# ---------------------------------------------------------------- protobuf
def varint(n):
    out = bytearray()
    while n > 127:
        out.append(n & 127 | 128)
        n >>= 7
    return bytes(out + bytes([n]))


def proto(*fields):
    """(number, value): a whole number, text, bytes (also an inner message) or a list of numbers (packed). As in the real thing, 0 isn't written."""
    out = b""
    for number, value in fields:
        if isinstance(value, int):
            out += varint(number << 3) + varint(value) if value else b""
            continue
        value = value.encode() if isinstance(value, str) else b"".join(map(varint, value)) if isinstance(value, list) else value
        out += varint(number << 3 | 2) + varint(len(value)) + value
    return out


def usage(new, out, cached=0, thinking=None):
    thinking = out * 2 // 3 if thinking is None else thinking
    return proto((1, 1133), (2, new), (3, out), (5, cached), (9, thinking), (10, out - thinking))


# ---------------------------------------------------------------- one conversation
class AgyTalk:
    """A conversation whose database is open, as while agy runs: what is new stands in the -wal file until close()."""

    def __init__(self, home, tables=("gen_metadata", "steps")):
        self.id, self.turn, self.steps, self.calls = str(uuid.uuid4()), str(uuid.uuid4()), 0, 0
        folder = os.path.join(home, ".gemini", "antigravity-cli", "conversations")
        os.makedirs(folder, exist_ok=True)
        self.path = os.path.join(folder, self.id + ".db")
        self.db = sqlite3.connect(self.path, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA wal_autocheckpoint=0")
        self.db.execute("PRAGMA synchronous=OFF")               # nobody needs it after a power cut, and it is much faster
        columns = {"gen_metadata": "idx INTEGER PRIMARY KEY, data BLOB, size INTEGER NOT NULL DEFAULT 0",
                   "steps": "idx INTEGER PRIMARY KEY, has_subtrajectory INTEGER NOT NULL DEFAULT 0, metadata BLOB, error_details BLOB, step_payload BLOB",
                   "parent_references": "idx INTEGER PRIMARY KEY, data BLOB"}
        for name in (*tables, "parent_references"):
            self.db.execute(f"CREATE TABLE {name} ({columns[name]})")

    def step(self, at, idx=None):
        """What agy did or said, with its time. Its content is nobody's business."""
        idx = self.steps if idx is None else idx
        self.steps = max(self.steps, idx + 1)
        nanos = round(at * 10**6) * 1000
        self.db.execute("INSERT INTO steps (idx, metadata, error_details, step_payload) VALUES (?, ?, ?, ?)", (
            idx, proto((1, proto((1, nanos // 10**9), (2, nanos % 10**9))), (12, self.turn)), b"SECRET", b"SECRET"))
        return idx

    def row(self, data):
        self.db.execute("INSERT INTO gen_metadata (idx, data) VALUES (?, ?)", (self.calls, data))
        self.calls += 1

    def record(self, used, steps, model=NEON, title="Gemini Neon (High)", packed=True):
        call = [(4, used), (9, proto((10, proto((1, 30_000), (4, 512_000))))), (17, proto((2, used)))]
        call += [(19, model)] * bool(model) + [(21, title)] * bool(title)
        return proto((1, proto(*call)), *([(2, steps)] * bool(steps) if packed else [(2, n) for n in steps]), (4, self.turn))

    def call(self, at, new=0, out=0, cached=0, **more):
        """One call of the model, made at this moment, and the two steps that came from it."""
        steps = [self.step(at + 0.4), self.step(at)]            # the earliest one counts, not the first one
        self.row(self.record(usage(new, out, cached), steps, **more))

    def unused(self, at):
        """A call that was broken off: no numbers and no model."""
        self.row(self.record(proto((1, 1133)), [self.step(at)], model=None, title=None))

    def lock(self):
        """Hold it so that nobody else can even read."""
        self.close()
        self.db = sqlite3.connect(self.path, isolation_level=None)
        self.db.execute("PRAGMA locking_mode=EXCLUSIVE")
        self.db.execute("UPDATE gen_metadata SET size = 0")

    def close(self):
        """agy has ended: everything is in the one file."""
        self.db.close()
