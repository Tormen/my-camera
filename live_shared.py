"""One camera's picture for several my-cameras at once.

Whoever opens a camera first has it alone. A film and a live picture are written a second time meanwhile, in pieces of a
second of which only the last few stay, and whoever wants the camera's picture then reads those: two programs that open
one camera disturb each other. A lock says who has the camera, so nothing is left to clear up after a crash."""

from __future__ import annotations

import fcntl
import json
import re
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Final, TextIO

LATE: Final = 3.0       # seconds, at most, that a shared picture is behind the camera
_LOOKS_EVERY: Final = 0.1
_PIECES: Final = "f=hls:hls_time=1:hls_list_size=6:hls_flags=delete_segments+temp_file+independent_segments:onfail=ignore"


@dataclass(frozen=True)
class Opened:
    """How a my-camera has a camera open."""
    by: str             # still, film, live or measure
    mode: str           # Camera.mode of its picture
    rotate: str         # by how much that is turned
    shared: bool        # others can have the picture too


def _locked(file: TextIO, how: int) -> bool:
    try:
        fcntl.flock(file, how | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False


def tee(*outputs: tuple[str, Path]) -> list[str]:
    """ffmpeg's arguments that write one encoded picture to all OUTPUTS, each the options of its muxer and its file."""
    return ["-f", "tee", "-y", "|".join(f"[{options}]" + re.sub(r"([\\'|])", r"\\\1", f"{file}") for options, file in outputs)]


class Share:
    """The place where CAMERA's picture is shared, below the folder STATE."""

    def __init__(self, state: Path, camera: str) -> None:
        self._folder = state / "shared" / camera
        self._pieces = self._folder / "picture.m3u8"
        self._held: list[TextIO] = []       # what is locked for as long as this has the camera, or reads its picture

    def enter(self, mine: Opened, reads: bool, waits: Callable[[Opened], None]) -> Opened | None:
        """None: the camera is this one's alone from now on, as MINE says. Else how another one has it open, whose picture
        is to be read. One that shares no picture is waited for, any one unless this READS, and WAITS is told once."""
        self._folder.mkdir(parents=True, exist_ok=True)
        told = False
        while True:
            owner = (self._folder / "owner").open("a+")
            if _locked(owner, fcntl.LOCK_EX):
                self._held.append(owner)
                self._clear()
                owner.truncate(0)
                owner.write(json.dumps(asdict(mine)))
                owner.flush()
                return None
            owner.seek(0)
            said = owner.read()
            owner.close()
            its = Opened(**json.loads(said)) if said.endswith("}") else None        # else it is just being written
            if its and its.shared and reads and self._pieces.exists():
                if mine.by == "live":       # no reason for the other one to go on: this opens the camera itself then
                    return its
                readers = (self._folder / "readers").open("w")
                if _locked(readers, fcntl.LOCK_SH):
                    self._held.append(readers)
                    return its
                readers.close()             # the other one is about to end
            elif its and not (its.shared and reads) and not told:
                waits(its)
                told = True
            time.sleep(_LOOKS_EVERY)

    def output(self) -> tuple[str, Path]:
        """What `tee` is to write as well, for others to read."""
        return _PIECES, self._pieces

    def input(self) -> tuple[str, ...]:
        """ffmpeg's arguments that read the picture another one shares, as fast as it was taken: it comes a second at a time."""
        return "-re", "-live_start_index", "-1", "-max_reload", "10", "-f", "hls", "-i", f"{self._pieces}"

    def read(self) -> bool:
        """Whether a film or a still is being taken from the picture this one shares."""
        with (self._folder / "readers").open("w") as readers:
            return not _locked(readers, fcntl.LOCK_EX)

    def wait_until_unread(self, waits: Callable[[], None]) -> None:
        """Returns once nobody reads the picture any more, and then lets nobody begin to. WAITS is told once, if at all."""
        readers = (self._folder / "readers").open("w")
        self._held.append(readers)
        if not _locked(readers, fcntl.LOCK_EX):
            waits()
            while not _locked(readers, fcntl.LOCK_EX):
                time.sleep(_LOOKS_EVERY)

    def leave(self, had_it: bool) -> None:
        """The camera, or the picture of the one that has it, is no longer needed here."""
        if had_it:
            self._clear()
        while self._held:
            self._held.pop().close()

    def _clear(self) -> None:
        for file in (*self._folder.glob("*.ts"), *self._folder.glob("*.tmp"), self._pieces):
            file.unlink(missing_ok=True)
