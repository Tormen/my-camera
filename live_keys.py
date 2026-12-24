"""The keys of `live -V`: they are pressed in the terminal it was started from, as the window belongs to ffplay,
which tells nobody of its own."""

from __future__ import annotations

import codecs
import contextlib
import os
import re
import select
import termios
import tty
from collections.abc import Callable, Mapping
from types import TracebackType
from typing import Final

from live_angles import Angles
from my_camera import (NAME, OPPOSITE, OUT, Axis, Camera, Config, Control, Err, Pose, Range, check_aim, check_label,
                       pose_from, save_view, turn)

STEP: Final = 2             # degrees a press turns it; one held down is many
CURSOR: Final = {"A": "top", "B": "bottom", "C": "right", "D": "left"}      # ESC [ A, or ESC O A: the edge it is for
UPRIGHT: Final[Mapping[Axis, str]] = {"pan": "right", "tilt": "top"}        # a camera whose config names no edge
ESC: Final = "\x1b"
KEY: Final = re.compile(r"\x1b[\[O][0-?]*[ -/]*([@-~])|.", re.DOTALL)       # what one key sends


def terminal() -> int | None:
    """The terminal this was started from, if its keys come here: none for a pipe, or after a `&`."""
    with contextlib.suppress(OSError):
        return 0 if os.isatty(0) and os.tcgetpgrp(0) == os.getpgrp() else None
    return None


class Keys:
    """The terminal FD, within `with`: it gives each key at once and echoes none. A key pressed while the
    camera turns waits for its turn."""

    def __init__(self, fd: int) -> None:
        self._fd = fd
        self._was = termios.tcgetattr(fd)
        self._text = codecs.getincrementaldecoder("utf-8")("replace")
        self._waiting: list[str] = []

    def __enter__(self) -> Keys:
        tty.setcbreak(self._fd)
        return self

    def __exit__(self, kind: type[BaseException] | None, e: BaseException | None, trace: TracebackType | None) -> None:
        termios.tcsetattr(self._fd, termios.TCSAFLUSH, self._was)       # what is left was not meant for the shell

    def _read(self, wait: float) -> str:
        """What was typed, within WAIT seconds; "": nothing."""
        return self._text.decode(os.read(self._fd, 4096)) if select.select([self._fd], [], [], wait)[0] else ""

    def _fill(self, wait: float) -> None:
        """Waits up to WAIT seconds for a key when none is waiting, and adds what else was typed."""
        typed = self._read(0 if self._waiting else wait)
        if typed.endswith(ESC):             # Esc, or a cursor key of which the rest is on its way
            typed += self._read(0.05)
        for key in KEY.finditer(typed):
            self._waiting.append(key[0] if len(key[0]) == 1 else CURSOR.get(key[1], ""))

    def pressed(self, wait: float) -> str:
        """The next key: its letter, or for a cursor key the edge it is for; "": none, or one there is no use
        for. A cursor key held down comes faster than a camera turns: of a row of them only the last
        counts, so that the camera stops when the key is let go."""
        self._fill(wait)
        key = self._waiting.pop(0) if self._waiting else ""
        while key in OPPOSITE and self._waiting and self._waiting[0] in OPPOSITE:
            key = self._waiting.pop(0)
        return key

    def answer(self, question: str, fits: re.Pattern[str], ended: Callable[[], bool], *, one_key: bool = False) -> str | None:
        """What is typed after QUESTION, up to Return, or its first letter with ONE_KEY; one that would not
        fit is not taken. None: Esc, or ENDED, which is asked all the time."""
        OUT.part(question)
        line = ""
        try:
            while not ended():
                key = self.pressed(0.1)
                if key == ESC:
                    return None
                if key in ("\r", "\n"):
                    return line
                if key in ("\x7f", "\b"):
                    OUT.part("\b \b" if line else "")
                    line = line[:-1]
                elif len(key) == 1 and fits.fullmatch(line + key):
                    OUT.part(key)
                    line += key
                    if one_key:
                        return line
            return None
        finally:
            OUT.part("\n")


class Steering:
    """What the keys do to one camera, within `with`. While it turns, its ANGLES go on being shown."""

    def __init__(self, fd: int, config: Config, camera: Camera, ranges: Mapping[Axis, Range], angles: Angles) -> None:
        self._keys, self._config, self._camera, self._ranges, self._angles = Keys(fd), config, camera, ranges, angles
        self._last = min(9, camera.presets.ROOM[-1]) if camera.presets.ROOM else 9      # the last number a key can mean
        self._digit = re.compile(f"[1-{self._last}]")

    def __enter__(self) -> Steering:
        OUT.say(f"  in this terminal: cursor keys turn it, 1 to {self._last} recall a preset, s then 1 to {self._last} saves one, "
                "q closes")
        self._show_presets()
        self._keys.__enter__()              # last: what fails before it leaves the terminal as it is
        return self

    def __exit__(self, kind: type[BaseException] | None, e: BaseException | None, trace: TracebackType | None) -> None:
        self._keys.__exit__(kind, e, trace)

    def _show_presets(self) -> None:
        """Those a key recalls, here and in the picture."""
        self._angles.presets = [str(preset) for preset in self._camera.presets.all() if preset.number <= 9]
        OUT.say(f"  presets: {', '.join(self._angles.presets) or 'none'}")

    def next(self, ended: Callable[[], bool]) -> bool:
        """Waits a moment for a key and does what it is for; False: it is the one that closes the window. What
        goes wrong is a WARNING: the picture stays."""
        key, control = self._keys.pressed(0.1), self._camera.control
        if key == "q" or control is None:
            return False
        try:
            if key == "s":
                if saved := self._ask(ended):
                    check_label(self._config, self._camera.presets, *saved)
                    save_view(self._camera, control, *saved, clock=self._angles)
                    self._show_presets()
            elif key in OPPOSITE:
                if (step := self._step(key, control.pose())).values():
                    control.correct(step)
            elif self._digit.fullmatch(key):
                self._recall(control, key)
        except Err as e:
            OUT.warn(e.text, *e.hints)
        return True

    def _ask(self, ended: Callable[[], bool]) -> tuple[int, str] | None:
        """The number and the label to save the view as; None: it is not to be saved."""
        number = self._keys.answer(f"  save this view as 1 to {self._last} (Esc: do not save): ", self._digit, ended, one_key=True)
        there = self._camera.presets.get(number) if number else None
        label = self._keys.answer(f"  its label{f', in place of {there}' if there else ''}: letters, digits, _ . - "
                                  "(Return: none, Esc: do not save): ", NAME, ended) if number else None
        if not number or label is None:
            OUT.say("  nothing was saved")
            return None
        return int(number), label

    def _recall(self, control: Control, number: str) -> None:
        if preset := self._camera.presets.get(number):
            check_aim(self._camera, preset.pose, str(preset))
            turn(self._camera, control, preset.pose, str(preset), clock=self._angles)
        else:
            OUT.say(f"  there is no preset {number}: s and {number} save the view as that")

    def _step(self, edge: str, now: Pose) -> Pose:
        """Where the view is one STEP nearer to EDGE than NOW."""
        angles: tuple[tuple[Axis, float | None], ...] = (("pan", now.pan), ("tilt", now.tilt))
        for axis, value in angles:
            if value is not None and axis in self._ranges:
                to = self._ranges[axis].to or UPRIGHT[axis]
                if edge in (to, OPPOSITE[to]):
                    return pose_from({axis: value + (STEP if edge == to else -STEP)})
        return Pose()
