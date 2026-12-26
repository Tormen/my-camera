"""The keys of `live`: pressed in its window, or in the terminal it was started from."""

from __future__ import annotations

import codecs
import contextlib
import os
import re
import select
import termios
import textwrap
import time
import tty
from collections.abc import Callable, Mapping
from pathlib import Path
from types import TracebackType
from typing import Final

from live_view import View, turned
from live_window import ESC, Window
from my_camera import (NAME, OPPOSITE, OUT, Axis, Camera, Config, Control, Err, Pose, Range, Recording, Setting, check_aim,
                       check_label, pose_from, program, run_tool, save_view, turn)

STEP: Final = 2             # degrees a press turns it; one held down is many
CURSOR: Final = {"A": "top", "B": "bottom", "C": "right", "D": "left"}      # ESC [ A, or ESC O A: the edge it is for
UPRIGHT: Final[Mapping[Axis, str]] = {"pan": "right", "tilt": "top"}        # a camera whose config names no edge
MORE: Final = ("+", "=")        # = : the + of a keyboard that has it there, without Shift
HELD: Final = (*OPPOSITE, *MORE, "-")       # the keys that are held down
KEY: Final = re.compile(r"\x1b[\[O][0-?]*[ -/]*([@-~])|.", re.DOTALL)       # what one key sends


def terminal() -> int | None:
    """The terminal this was started from, if its keys come here: none for a pipe, or after a `&`."""
    with contextlib.suppress(OSError):
        return 0 if os.isatty(0) and os.tcgetpgrp(0) == os.getpgrp() else None
    return None


class Keys:
    """The keys pressed in WINDOW and, within `with`, on the terminal FD: that gives each key at once and echoes none.
    A key pressed while the camera turns waits for its turn."""

    def __init__(self, fd: int | None, window: Window) -> None:
        self._fd, self._window = fd, window
        self._was = termios.tcgetattr(fd) if fd is not None else None
        self._text = codecs.getincrementaldecoder("utf-8")("replace")
        self._waiting: list[str] = []

    def __enter__(self) -> Keys:
        if self._fd is not None:
            tty.setcbreak(self._fd)
        return self

    def __exit__(self, kind: type[BaseException] | None, e: BaseException | None, trace: TracebackType | None) -> None:
        if self._fd is not None and self._was is not None:
            termios.tcsetattr(self._fd, termios.TCSAFLUSH, self._was)       # what is left was not meant for the shell

    def _read(self, wait: float) -> str:
        """What was typed on the terminal, within WAIT seconds; "": nothing."""
        return (self._text.decode(os.read(self._fd, 4096)) if self._fd is not None and select.select([self._fd], [], [], wait)[0] else "")

    def _fill(self, wait: float) -> None:
        """Waits up to WAIT seconds for a key when none is waiting, and adds what else was pressed."""
        if not self._waiting:
            asked = [*([] if self._fd is None else [self._fd]), *([] if self._window.gone else [self._window])]
            if asked:
                select.select(asked, [], [], wait)
            else:
                time.sleep(wait)
        self._waiting += self._window.pressed()
        typed = self._read(0)
        if typed.endswith(ESC):             # Esc, or a cursor key of which the rest is on its way
            typed += self._read(0.05)
        for key in KEY.finditer(typed):
            self._waiting.append(key[0] if len(key[0]) == 1 else CURSOR.get(key[1], ""))

    def pressed(self, wait: float, *, held: bool = True) -> str:
        """The next key: its letter, or for a cursor key the edge it is for; "": none, or one there is no use
        for. With HELD, a key held down comes faster than a camera turns: of a row of cursor keys, or of + and -,
        only the last counts, so that the camera stops when the key is let go."""
        self._fill(wait)
        key = self._waiting.pop(0) if self._waiting else ""
        while held and key in HELD and self._waiting and self._waiting[0] in HELD and (key in OPPOSITE) == (self._waiting[0] in OPPOSITE):
            key = self._waiting.pop(0)
        return key

    def answer(self, question: str, fits: re.Pattern[str], ended: Callable[[], bool], show: Callable[[str], None], *,
               one_key: bool = False) -> str | None:
        """What is typed after QUESTION, up to Return, or its first letter with ONE_KEY; one that would not
        fit is not taken. SHOW gets what stands there so far. None: Esc, or ENDED, which is asked all the time."""
        OUT.part(f"  {question}")
        line = ""
        try:
            while not ended():
                show(f"{question}{line}_")
                key = self.pressed(0.1, held=False)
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
    """What the keys do to one camera and to its picture in WINDOW, within `with`. While it turns, VIEW goes on being
    up to date. A film still running at the end is ended and kept."""

    def __init__(self, fd: int | None, config: Config, camera: Camera, ranges: Mapping[Axis, Range], view: View, window: Window,
                 rec: Recording) -> None:
        self._keys, self._config, self._camera, self._ranges = Keys(fd, window), config, camera, ranges
        self._view, self._window, self._rec = view, window, rec
        self._last = min(9, camera.presets.ROOM[-1]) if camera.presets.ROOM else 9      # the last number a key can mean
        self._digit = re.compile(f"[1-{self._last}]")
        self._settings: list[Setting] = []
        self._chosen = 0                    # of the settings, the one + and - change
        self._quarters = 0                  # the picture is shown turned by
        self._film: Path | None = None      # under way

    def __enter__(self) -> Steering:
        OUT.say("  keys, in its window or on this terminal: h shows them all, q closes it")
        try:
            self._show_settings()
            self._show_presets()
        except Err as e:                    # the picture is there all the same
            OUT.warn(e.text, *e.hints)
        self._keys.__enter__()              # last: what fails before it leaves the terminal as it is
        return self

    def __exit__(self, kind: type[BaseException] | None, e: BaseException | None, trace: TracebackType | None) -> None:
        self._keys.__exit__(kind, e, trace)
        if self._film:
            self._end_film()

    def _say(self, text: str) -> None:
        """TEXT here, and over the picture until the next key."""
        OUT.say(f"  {text}")
        self._view.set(said=text)

    def _show_presets(self) -> None:
        """Which key recalls which, here and, with the angles, over the picture."""
        found = [f"key {preset.number}: {preset.label or 'a view without a label'}" for preset in self._camera.presets.all() if preset.number <= 9]
        self._view.set(presets=found if self._view.shown.ranges is not None else ())
        OUT.say(f"  presets: {', '.join(found) or 'none'}")

    def _show_settings(self) -> None:
        """What can be changed, as it stands now, and which of it + and - change."""
        self._settings = self._camera.control.settings() if self._camera.control else []
        self._view.set(foot=f"{f'+ -  {self._settings[self._chosen]}     ' if self._settings else ''}h: all keys")

    def _all_keys(self) -> list[tuple[str, str]]:
        """Each key this camera has a use for, with what it does."""
        turns = "pan" in self._ranges or "tilt" in self._ranges
        some = ", ".join(setting.name for setting in self._settings)
        return [*([("cursor keys", "turn the camera"), (f"1 to {self._last}", "recall a preset"), ("s", "save this view as a preset")] if turns else []),
                *([("+  -", "more, less of what stands below"), ("c", "the next setting:")] if some else []),
                *([("", line) for line in textwrap.wrap(some, 36)]),
                *([("a", "by itself, or by hand"), ("d", "its default")] if some else []),
                ("r", "turn the picture: portrait, landscape"), ("f", "film, without sound; again: end it"), ("t", "take a picture"),
                ("h", "these keys"), ("q", "close")]

    def next(self, ended: Callable[[], bool]) -> bool:
        """Waits a moment for a key and does what it is for; False: it is the one that closes the window. What
        goes wrong is a WARNING: the picture stays."""
        key = self._keys.pressed(0.1)
        if key == "q":
            return False
        if key:
            self._view.set(said="")
        try:
            self._picture(key)
            if control := self._camera.control:
                self._steer(control, key, ended)
        except Err as e:
            OUT.warn(e.text, *e.hints)
            self._view.set(said=e.text)
        return True

    def _picture(self, key: str) -> None:
        """What KEY does to the picture, whatever camera it comes from."""
        if key in ("h", "?", ESC):
            self._view.set(keys=() if self._view.shown.keys or key == ESC else self._all_keys())
        elif key == "r":
            self._quarters = (self._quarters + 1) % 4
            self._window.turn(self._quarters)
            self._view.set(quarters=self._quarters)
            rotate = (int(self._camera.rotate or 0) + self._quarters * 90) % 360
            self._say(f"for film and still too: rotate = {rotate or ''}".rstrip() + " in the config" if self._quarters else "as the config has it")
        elif key == "t":
            file = self._rec.beside("jpg")
            if self._window.keep_still(file):
                self._say(f"picture kept: {file.name}")
                OUT.say(f"    {file}")
            else:
                raise Err("092", f"{self._camera.name}: the window gave no picture", 1)
        elif key == "f" and self._film:
            self._end_film()
        elif key == "f":
            self._film = self._rec.beside("part.ts")
            self._window.keep_film(self._film)
            self._view.set(filming=True)
            self._say(f"filming until f is pressed again: {self._film}")

    def _end_film(self) -> None:
        """Ends the film under way and makes the .mp4 of it, turned as the picture is shown now."""
        part, self._film = self._film, None
        self._view.set(filming=False)
        self._window.keep_film(None)
        if part is None or not part.exists():
            raise Err("093", f"{self._camera.name}: no film came, it was ended too soon", 1)
        file = part.with_name(part.name.replace(".part.ts", ".mp4"))
        done = run_tool([program("ffmpeg"), "-nostdin", "-hide_banner", "-loglevel", "error", "-display_rotation:v:0", f"{-90 * self._quarters}",
                         "-i", os.fspath(part), "-c", "copy", "-movflags", "+faststart", os.fspath(file)], "the film as it came, in an .mp4")
        if done.returncode:
            raise Err("094", f"{self._camera.name}: no .mp4 of the film [{done.returncode}]", 1, *done.stderr.splitlines()[:2], f"as it came: {part}")
        part.unlink()
        self._say(f"film kept: {file}")

    def _steer(self, control: Control, key: str, ended: Callable[[], bool]) -> None:
        """What KEY does to the camera."""
        if key == "s":
            try:
                if saved := self._ask(ended):
                    check_label(self._config, self._camera.presets, *saved)
                    save_view(self._camera, control, *saved, clock=self._view)
                    self._show_presets()
                    self._say(f"saved: key {saved[0]} recalls it")
            finally:
                self._show_settings()
        elif key in OPPOSITE:
            if (step := self._step(turned(key, -self._quarters), control.pose())).values():
                control.correct(step)
        elif self._digit.fullmatch(key):
            self._recall(control, key)
        elif key in (*MORE, "-", "a", "c", "d") and self._settings:
            self._change(control, key)

    def _change(self, control: Control, key: str) -> None:
        """What KEY does to the chosen setting, or chooses the next."""
        now = self._settings[self._chosen]
        if key == "c":
            self._chosen = (self._chosen + 1) % len(self._settings)
        elif key == "d":
            control.set(now.name, now.usual if now.auto is None else True)
        elif key != "a":
            control.set(now.name, now.next(key != "-"))
        elif now.auto is None:
            self._say(f"{now.name} is set by hand only")
        else:
            control.set(now.name, not now.auto)
        self._show_settings()

    def _ask(self, ended: Callable[[], bool]) -> tuple[int, str] | None:
        """The number and the label to save the view as; None: it is not to be saved."""
        def show(text: str) -> None:
            self._view.set(foot=text)
        number = self._keys.answer(f"save this view as 1 to {self._last} (Esc: do not save): ", self._digit, ended, show, one_key=True)
        there = self._camera.presets.get(number) if number else None
        label = self._keys.answer(f"its label{f', in place of {there}' if there else ''}: letters, digits, _ . - "
                                  "(Return: none, Esc: do not save): ", NAME, ended, show) if number else None
        if not number or label is None:
            self._say("nothing was saved")
            return None
        return int(number), label

    def _recall(self, control: Control, number: str) -> None:
        if preset := self._camera.presets.get(number):
            check_aim(self._camera, preset.pose, str(preset))
            turn(self._camera, control, preset.pose, str(preset), clock=self._view)
        else:
            self._say(f"there is no preset {number}: s and {number} save the view as that")

    def _step(self, edge: str, now: Pose) -> Pose:
        """Where the view is one STEP nearer to EDGE than NOW."""
        angles: tuple[tuple[Axis, float | None], ...] = (("pan", now.pan), ("tilt", now.tilt))
        for axis, value in angles:
            if value is not None and axis in self._ranges:
                to = self._ranges[axis].to or UPRIGHT[axis]
                if edge in (to, OPPOSITE[to]):
                    return pose_from({axis: value + (STEP if edge == to else -STEP)})
        return Pose()
