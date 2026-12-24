"""A pretended Mac on Linux: what the program asks macOS for is answered here, about this computer's real processes, in Apple's own layout.

No /proc, no O_PATH, no CLOCK_BOOTTIME, no `timeout`, xdg-open or notify-send; instead fcntl's F_GETPATH, the C functions sysctl,
proc_pidinfo and proc_listpgrppids, lsof, `open` and osascript. Nothing is ever opened or shown: `launched` holds those commands.
MOSAIC_PRETEND_MAC=1 python3 -m unittest discover -s tests   runs all tests that way.
"""
import contextlib
import ctypes
import errno
import fcntl
import os
import shutil
import struct
import subprocess
import sys
import threading
import time
from unittest import mock

F_GETPATH = 50
DESKTOP = {"open": "/usr/bin/open", "osascript": "/usr/bin/osascript"}
MISSING = ("xdg-open", "notify-send", "timeout", "gnome-open", "code")          # what a plain Mac doesn't have
real = {name: getattr(os, name) for name in ("readlink", "stat", "listdir")}
BOOTTIME, real_fcntl, real_run, real_popen, real_which = getattr(time, "CLOCK_BOOTTIME", None), fcntl.fcntl, subprocess.run, subprocess.Popen, shutil.which
BOOTED = BOOTTIME and time.time() - time.clock_gettime(BOOTTIME)                # once: a Mac always says the same about a process
_own, _present = threading.local(), None        # is this thread looking for an answer itself? the Mac that is played now


def _no_proc(path):
    if _present and not getattr(_own, "looks", False) and isinstance(path, (str, bytes, os.PathLike)):
        path = os.fsdecode(path)
        if path == "/proc" or path.startswith("/proc/"):
            _present.missed.append(path)
            raise FileNotFoundError(errno.ENOENT, "a Mac has no /proc", path)


def _hook(event, args):
    if _present and event in ("open", "os.listdir", "os.scandir") and args:
        _no_proc(args[0])


@contextlib.contextmanager
def _looking():
    before, _own.looks = getattr(_own, "looks", False), True
    try:
        yield
    finally:
        _own.looks = before


def _stat(pid):
    with open(f"/proc/{pid}/stat") as f:
        return f.read().rsplit(")", 1)[1].split()


def procargs(path, args, env=()):
    """What KERN_PROCARGS2 gives: the number of arguments; the program's path, filled up with NULs to 8 bytes; the arguments; the environment."""
    path = os.fsencode(path) + b"\0"
    return struct.pack("=i", len(args)) + path.ljust(-(-len(path) // 8) * 8, b"\0") + b"".join(os.fsencode(a) + b"\0" for a in (*args, *env))


def bsdinfo(pid, group, start, size=136):
    """struct proc_bsdinfo: the numbers that matter here, and something else than 0 in between."""
    out = bytearray(b"\x11" * 136)
    struct.pack_into("=I", out, 12, pid)
    struct.pack_into("=I", out, 100, group)
    struct.pack_into("=QQ", out, 120, int(start), int(start % 1 * 1e6))
    return bytes(out[:size])


def vnodepathinfo(folder, size=2352):
    """struct proc_vnodepathinfo: the current folder at 152, the root folder at 1328."""
    out = bytearray(b"\x11" * 2352)
    for at, path in ((152, os.fsencode(folder)), (1328, b"/")):
        out[at:at + 1024] = path[:1023].ljust(1024, b"\0")
    return bytes(out[:size])


def _object(arg):
    """The ctypes thing behind a pointer, byref() or array."""
    return arg._obj if hasattr(arg, "_obj") else arg.contents if hasattr(arg, "contents") else arg


def _number(arg):
    return getattr(arg, "value", arg)


class _Function:
    """argtypes, restype and errcheck can be set, as with a function of a real library."""

    def __init__(self, fn):
        self.fn = fn

    def __call__(self, *args):
        with _looking():
            try:
                return self.fn(*args)
            except (OSError, IndexError, ValueError):
                return self.fn.failed


def _fails_with(value):
    def mark(fn):
        fn.failed = value
        return fn
    return mark


class Library:
    """The C library of the Mac. Everything that it doesn't have here is an AttributeError, as with ctypes."""

    def __init__(self, mac):
        @_fails_with(-1)
        def sysctl(name, count, out, size, _new, _length):
            name = [int(n) for n in _object(name)][:_number(count)]
            if name == [1, 8]:                                              # KERN_ARGMAX
                data = struct.pack("=i", 1 << 20)
            elif len(name) == 3 and name[:2] == [1, 49]:                    # KERN_PROCARGS2
                data = mac.procargs(name[2])
            else:
                raise OSError(errno.EINVAL, "not played")
            room = _object(size)
            if out is not None:
                if len(data) > room.value and len(name) == 3:               # too small a buffer is no error: the END of the data, so
                    data = data[:4] + data[4 - room.value:]                 # mostly the environment
                ctypes.memmove(out, data, len(data))
                room.value = len(data)
            else:
                room.value = len(data) - (mac.grown if len(name) == 3 else 0)
            return 0

        @_fails_with(0)
        def proc_pidinfo(pid, flavor, _arg, out, size):
            data = {3: mac.bsdinfo, 9: mac.vnodepathinfo}[_number(flavor)](_number(pid))
            if _number(size) < {3: 136, 9: 2352}[_number(flavor)]:
                return 0
            ctypes.memmove(out, data, len(data))
            return len(data)

        @_fails_with(0)
        def proc_listpgrppids(group, out, size):
            pids = mac.group(_number(group))
            if out is None:
                return len(pids) + 20
            pids = pids[:_number(size) // 4]
            ctypes.memmove(out, struct.pack(f"={len(pids)}i", *pids), 4 * len(pids))
            return len(pids)
        self.sysctl, self.proc_pidinfo, self.proc_listpgrppids = map(_Function, (sysctl, proc_pidinfo, proc_listpgrppids))


class Mac:
    """with Mac(mosaic) as mac: the program thinks that it runs on a Mac. The functions below can be replaced by a test."""

    def __init__(self, mosaic):
        self.mosaic, self.library = mosaic, Library(self)
        self.launched, self.commands, self.missed, self.lsof_asked = [], [], [], []     # desktop; all others; looks at /proc; lsof
        self.lsof_text = None                   # recorded output instead of the real files
        self.grown = 0                          # so much longer are the arguments than a moment ago, when their size was asked
        self.undo = []

    # what the system knows
    def procargs(self, pid):
        with open(f"/proc/{pid}/cmdline", "rb") as f, open(f"/proc/{pid}/environ", "rb") as e:
            args, env = f.read().split(b"\0")[:-1], e.read().split(b"\0")[:-1]
        return procargs(real["readlink"](f"/proc/{pid}/exe"), args, env)

    def bsdinfo(self, pid):
        fields = _stat(pid)
        return bsdinfo(pid, int(fields[2]), BOOTED + int(fields[19]) / os.sysconf("SC_CLK_TCK"))

    def vnodepathinfo(self, pid):
        return vnodepathinfo(real["readlink"](f"/proc/{pid}/cwd"))

    def group(self, group):
        found = []
        for pid in filter(str.isdigit, real["listdir"]("/proc")):
            with contextlib.suppress(OSError, IndexError):
                found += [int(pid)] * (int(_stat(pid)[2]) == group)
        return found[::-1]                      # in no special order

    def files(self, pid):
        out = []
        for fd in real["listdir"](f"/proc/{pid}/fd"):
            with contextlib.suppress(OSError):
                out.append((fd, real["readlink"](f"/proc/{pid}/fd/{fd}")))
        return out

    def path_of(self, fd):
        """F_GETPATH."""
        name = real["readlink"](f"/proc/self/fd/{fd}")
        return name[:-len(" (deleted)")] if name.endswith(" (deleted)") else name

    # what the program calls
    def fcntl(self, fd, command, arg=0):
        if command != F_GETPATH:
            return real_fcntl(fd, command, arg)
        with _looking():
            path = os.fsencode(self.path_of(fd if isinstance(fd, int) else fd.fileno()))
        assert len(arg) >= 1024, "F_GETPATH writes up to 1024 bytes"
        return path + b"\0" + bytes(arg)[len(path) + 1:]

    def run(self, *args, **options):
        command = args[0] if args else options["args"]
        if isinstance(command, str) or os.path.basename(command[0]) != "lsof":
            return real_run(*args, **options)
        self.lsof_asked.append((list(command), threading.current_thread() is threading.main_thread()))
        text, code = self.lsof_text, 0
        if text is None:
            with _looking():
                try:
                    pid = command[command.index("-p") + 1]
                    text = f"p{pid}\n" + "".join(f"f{fd}\nn{name}\n" for fd, name in self.files(pid))
                except OSError:
                    text, code = "", 1
        as_text = any(options.get(k) for k in ("text", "universal_newlines", "encoding", "errors"))
        return subprocess.CompletedProcess(command, code, text if as_text else text.encode(), "" if as_text else b"")

    def popen(self, *args, **options):
        command = args[0] if args else options["args"]
        name = os.path.basename(command[0]) if not isinstance(command, str) else ""
        for path in (command if isinstance(command, str) else command[0], str(options.get("cwd") or "")):
            _no_proc(path)
        if name in DESKTOP:
            self.launched.append(list(command))
            command = ["true"]
            return real_popen(command, stdin=subprocess.DEVNULL, stdout=options.get("stdout"), stderr=options.get("stderr"))
        if name in MISSING or name == "lsof":
            raise FileNotFoundError(errno.ENOENT, "a Mac has no such program, or it must be asked with run()", name)
        self.commands.append((command, options))
        return real_popen(*args, **options)

    def which(self, name, *args, **options):
        return DESKTOP.get(name) or (None if name in MISSING else real_which(name, *args, **options))

    def __enter__(self):
        global _present
        assert _present is None and sys.platform == "linux"
        for patch in (mock.patch.object(self.mosaic, "MAC", True), mock.patch.object(fcntl, "F_GETPATH", F_GETPATH, create=True),
                      mock.patch.object(fcntl, "fcntl", self.fcntl), mock.patch.object(subprocess, "run", self.run),
                      mock.patch.object(subprocess, "Popen", self.popen), mock.patch.object(shutil, "which", self.which),
                      mock.patch.object(ctypes, "CDLL", lambda *_args, **_options: self.library),
                      *(mock.patch.object(os, name, self.careful(real[name])) for name in ("readlink", "stat"))):
            patch.start()
            self.undo.append(patch.stop)
        for module, name in ((os, "O_PATH"), (time, "CLOCK_BOOTTIME")):
            value = getattr(module, name)
            delattr(module, name)
            self.undo.append(lambda module=module, name=name, value=value: setattr(module, name, value))
        self.forget()
        _present = self
        return self

    def __exit__(self, *_error):
        global _present
        _present = None
        while self.undo:
            self.undo.pop()()
        self.forget()

    def forget(self):
        """The program keeps the library that it has loaded."""
        vars(getattr(self.mosaic, "mac_call", self)).pop("lib", None)

    @staticmethod
    def careful(function):
        def look(path, *args, **options):
            _no_proc(path)
            return function(path, *args, **options)
        return look


sys.addaudithook(_hook)                         # sees open(), os.open, listdir and scandir, also inside the standard library
