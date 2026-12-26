"""The window of `live`: mpv, which passes on every key pressed in it, writes over the picture, turns it, and keeps
of it what it is told to. All that my-camera knows of mpv is here."""

from __future__ import annotations

import contextlib
import json
import os
import select
import socket
import string
import subprocess
import time
from collections.abc import Callable, Generator, Mapping
from math import inf
from pathlib import Path
from typing import Final, TextIO, cast

from my_camera import OUT, Err, program

ESC: Final = "\x1b"
# mpv's name of a key -> what a terminal's key is called here (live_keys): a cursor key by the edge it is for
NAMED: Final = {"UP": "top", "DOWN": "bottom", "LEFT": "left", "RIGHT": "right", "ENTER": "\r", "KP_ENTER": "\r", "ESC": ESC,
                "BS": "\x7f", "KP_ADD": "+", "KP_SUBTRACT": "-", **{f"KP{n}": f"{n}" for n in range(10)}}
PLAIN: Final = string.ascii_letters + string.digits + "+-=_.?"
HELD: Final = {"UP", "DOWN", "LEFT", "RIGHT", "+", "-", "=", "KP_ADD", "KP_SUBTRACT"}      # go on while they are held down
CLOSES_IN: Final = 2.0          # seconds a window gets to close
ANSWERS_IN: Final = 6.0         # ...and to do what it is told: a large picture takes a second or two to write
MEASURED: Final = 720           # pixels a picture is wide while it is measured: a larger one takes too long
# what can be measured of a picture: the ffmpeg filter that does it, and the number in what that says
MEASURES: Final[Mapping[str, tuple[str, Callable[[Mapping[str, str]], float]]]] = {
    "blur": ("blurdetect", lambda says: float(says["lavfi.blur"])),                 # less: sharper
    "light": ("signalstats", lambda says: float(says["lavfi.signalstats.YAVG"])),   # more: brighter
    "warmth": ("signalstats", lambda says: float(says["lavfi.signalstats.VAVG"]) / float(says["lavfi.signalstats.UAVG"]))}  # more: redder
HIGH: Final = 720               # what is written over the picture counts it as this many lines high


class Window:
    """The picture that comes through the pipe PICTURE, in a window with TITLE, within `with`."""

    def __init__(self, title: str, picture: Path, said: TextIO) -> None:
        self._mpv, self._title, self._picture, self._said = program("mpv"), title, picture, said
        self._mine, self._its = socket.socketpair()
        self._rest = b""
        self._keys: list[str] = []
        self.wide = HIGH                # as HIGH counts
        self.gone = False               # it answers no more: closed, or about to be
        self._asked = 0
        self._answers: dict[int, dict[str, object]] = {}    # to what was asked

    def __enter__(self) -> Window:
        argv = [self._mpv, "--no-config", "--no-terminal", "--msg-level=all=error", "--profile=low-latency", "--untimed", "--no-cache",
                "--no-audio", "--osc=no", "--load-scripts=no", "--ytdl=no", "--input-default-bindings=no", "--input-media-keys=no",
                "--ontop", "--autofit-larger=90%x85%", f"--title={self._title}", "--screenshot-jpeg-quality=95",
                "--demuxer-lavf-format=mpegts", "--demuxer-lavf-probesize=200000", f"--input-ipc-client=fd://{self._its.fileno()}", "-"]
        OUT.command(argv, "the window; it reads the picture from a pipe")
        # opened for both: for reading alone it would wait here for ffmpeg, which macOS may first ask about. By its
        # name mpv cannot have the pipe: it opens a file twice to see what it is, and the first close ends ffmpeg
        pipe = os.open(self._picture, os.O_RDWR)
        try:
            self._shown = subprocess.Popen(argv, stdin=pipe, stdout=subprocess.DEVNULL, stderr=self._said, pass_fds=[self._its.fileno()])
        finally:
            os.close(pipe)
            self._its.close()
        self._mine.settimeout(CLOSES_IN)
        for key in (*NAMED, *PLAIN):
            self._tell("keybind", key, f"{'repeatable ' if key in HELD else ''}script-message key {key}")
        for key in ("CLOSE_WIN", "Meta+w", "Meta+q"):
            self._tell("keybind", key, "quit")
        self._tell("observe_property", 1, "osd-dimensions")
        return self

    def __exit__(self, *_: object) -> None:
        self._mine.close()
        self._shown.terminate()
        try:
            self._shown.wait(CLOSES_IN)
        except subprocess.TimeoutExpired:
            self._shown.kill()
            self._shown.wait()

    def fileno(self) -> int:
        """For select: readable, there may be a key."""
        return self._mine.fileno()

    def closed(self) -> int | None:
        """mpv's exit status once the window is closed."""
        self._hear()
        return self._shown.poll()

    def wait(self) -> None:
        """A moment for a window that is about to close by itself."""
        with contextlib.suppress(subprocess.TimeoutExpired):
            self._shown.wait(CLOSES_IN)

    def pressed(self) -> list[str]:
        """The keys pressed in it since the last call, as live_keys calls them."""
        self._hear()
        keys, self._keys = self._keys, []
        return keys

    def _hear(self) -> None:
        with contextlib.suppress(ConnectionError):
            while not self.gone and select.select([self._mine], [], [], 0)[0]:
                more = self._mine.recv(65536)
                self.gone = not more
                self._rest += more
        *lines, self._rest = self._rest.split(b"\n")
        for line in lines:
            said = cast("dict[str, object]", json.loads(line))
            if said.get("event") == "client-message":
                kind, *name = cast("list[str]", said["args"])
                if kind == "key" and name:
                    self._keys.append(NAMED.get(name[0], name[0]))
            elif "request_id" in said:
                self._answers[cast(int, said["request_id"])] = said
            elif said.get("event") == "property-change" and (size := cast("dict[str, float] | None", said.get("data"))) and size["h"]:
                self.wide = round(HIGH * size["w"] / size["h"])

    def _tell(self, *command: object, **named: object) -> None:
        """One command to mpv. A window just closed takes none: `closed` says so, and why."""
        with contextlib.suppress(TimeoutError, ConnectionError):
            self._mine.sendall(json.dumps({"command": named or command}).encode() + b"\n")

    def _ask(self, *command: object) -> dict[str, object] | None:
        """One command to mpv, waited for: its answer; None: it did not do it."""
        self._asked += 1
        self._answers.clear()
        with contextlib.suppress(TimeoutError, ConnectionError):
            self._mine.sendall(json.dumps({"command": command, "request_id": self._asked}).encode() + b"\n")
        limit = time.monotonic() + ANSWERS_IN
        while self._asked not in self._answers and not self.gone and time.monotonic() < limit:
            select.select([self._mine], [], [], 0.1)
            self._hear()
        answer = self._answers.get(self._asked, {})
        return answer if answer.get("error") == "success" else None

    def write_over(self, ass: str) -> None:
        """ASS, in the subtitle format of that name, WIDE by HIGH, lies over the picture from now on."""
        self._tell(name="osd-overlay", id=1, format="ass-events", data=ass, res_x=self.wide, res_y=HIGH)

    def turn(self, quarters: int) -> None:
        """Shows the picture turned clockwise by QUARTERS of a full turn."""
        self._tell("set_property", "auto-window-resize", True)      # `measured` may have ended that
        self._tell("set_property", "video-rotate", quarters * 90)

    def keep_still(self, file: Path) -> bool:
        """The picture as it is seen now, without what is written over it, into FILE; whether it is there."""
        return self._ask("screenshot-to-file", os.fspath(file), "video") is not None

    def keep_film(self, file: Path | None) -> bool:
        """All that comes from now on goes into FILE too, as it comes; None: no more of it. Whether it took that."""
        return self._ask("set_property", "stream-record", os.fspath(file) if file else "") is not None

    @contextlib.contextmanager
    def measured(self, what: str) -> Generator[Callable[[], float]]:
        """Within it one of MEASURES is taken of the picture, which is coarser for that: gives it as it is at this
        moment, infinite when that is not known."""
        by, number_in = MEASURES[what]
        def measure() -> float:
            answer = self._ask("get_property", "vf-metadata/measured") or {}
            try:
                return number_in(cast("dict[str, str] | None", answer.get("data")) or {})
            except (KeyError, ZeroDivisionError):
                return inf
        self._ask("set_property", "auto-window-resize", False)      # the window stays as large as it is
        self._ask("vf", "add", f"@measured:lavfi=[scale={MEASURED}:-2,{by}]")
        try:
            yield measure
        finally:
            self._ask("vf", "remove", "@measured")

    def failure(self, camera: str) -> Err:
        """The error for a window that could not be shown."""
        self._said.seek(0)
        return Err("075", f"{camera}: mpv cannot show the picture [{self.closed()}]", 1, *self._said.read().splitlines()[:3])
