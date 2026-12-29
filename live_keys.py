"""The keys of `live`: pressed in its window, or in the terminal it was started from."""

from __future__ import annotations

import codecs
import concurrent.futures
import contextlib
import os
import re
import select
import termios
import time
import tty
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from math import inf, sqrt
from pathlib import Path
from types import TracebackType
from typing import Final

from live_view import Row, View
from live_window import ESC, Window
from my_camera import (LABEL, OPPOSITE, OUT, SCRIPT_NAME, Axis, Camera, Config, Control, Err, Pose, Preset, Range, Recording, Setting, Then, as_left, asked_for,
                       check_aim, check_label, go_to, number, pose_from, program, reset, run_tool, save_view, to_hold, turned, with_plugged)

STEP: Final = 2             # degrees a press turns it; one held down is many
SHIFT: Final = "shift "     # before the edge a cursor key is for: it was pressed with Shift
LARGEST: Final = 4          # times the window enlarges the picture at most: a 4K one is coarse from there on
PASSES: Final = 0.15        # of what the window shows, how far a press with Shift moves in the enlarged picture
CURSOR: Final = {"A": "top", "B": "bottom", "C": "right", "D": "left"}      # ESC [ A, or ESC O A: the edge it is for
ARROWS: Final = "\u2190\u2191\u2193\u2192"      # the cursor keys, as they are shown
UPRIGHT: Final[Mapping[Axis, str]] = {"pan": "right", "tilt": "top"}        # a camera whose config names no edge
# The key that chooses a setting: a letter of its name, none that does something else here
CHOOSES: Final[Mapping[str, str]] = {
    "zoom": "z", "focus": "f", "exposure": "x", "gain": "g", "white balance": "b", "backlight": "k", "brightness": "i",
    "contrast": "n", "saturation": "u", "hue": "e", "sharpness": "p", "flicker": "l"}
MORE: Final = ("+", "=")        # = : the + of a keyboard that has it there, without Shift
HELD: Final = (*OPPOSITE, *MORE, "-")       # the keys that are held down
TRIES: Final = 4            # presses a camera may round back to where it was, as an OBSBOT its exposure, till one is no use
HOLDS: Final[Mapping[str, str]] = {"a": "all", "v": "view", "p": "picture"}        # what a preset is to hold, in a letter
LINE: Final = re.compile(r"[^\x00-\x1f\x7f]*")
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
            with contextlib.suppress(termios.error):    # closed meanwhile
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
            edge = CURSOR.get(key[1], "") if len(key[0]) > 1 else ""
            self._waiting.append(key[0] if len(key[0]) == 1 else f"{SHIFT}{edge}" if edge and key[0].endswith(f";2{key[1]}") else edge)

    def pressed(self, wait: float, *, held: bool = True) -> str:
        """The next key: its letter, or for a cursor key the edge it is for, after SHIFT with that; "": none, or one there is no use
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


# a film begins between two whole pictures, and nothing is known of it before the first: up to a second of 4K, which is more
# than the 5 MB ffmpeg looks through by itself
TO_ITS_FIRST: Final = ("-probesize", "500M", "-analyzeduration", "60M")


def with_name(size: str) -> str:
    """SIZE, WIDTHxHEIGHT, behind the name people know it by, after its shorter side: "4K 2160x3840", "1080p 1920x1080"; "" stays."""
    if not size:
        return ""
    lines = min(int(side) for side in size.split("x"))
    return f"{'4K' if lines == 2160 else f'{lines}p'} {size}"


@dataclass(frozen=True)
class Kept:
    """What stays the same in the picture when a setting is taken by hand."""
    measure: str        # one of live_window's MEASURES
    so: str             # as it is said
    near: float         # so much off, as a part of it, no eye sees, or the camera's own steps are no finer
    rests: float        # it changes by less from look to look once the camera has come to rest


KEPT: Final[Mapping[str, Kept]] = {
    "focus": Kept("blur", "as sharp as it was", 0.04, 0.02), "exposure": Kept("light", "as bright as it was", 0.07, 0.02),
    "white balance": Kept("warmth", "its colours as near as it gets", 0.03, 0.005)}


LATE: Final = (0.3, 0.8, 1.5)       # seconds a picture may come late: the first on a Mac at rest, later ones when that was too soon


def least(look: Callable[[float], float], now: Setting, wanted: float, near: float) -> tuple[float, float]:
    """The value of NOW's setting where LOOK gives no more than WANTED, or the least, and how far off that is, as a part of
    it: downhill from where it is, by ever smaller steps."""
    best, its, step = round(now.value), look(now.value), round(now.high - now.low) // 4
    while step and wanted * (1 + near) < its < inf:
        for value in (best - step, best + step):
            if now.low <= value <= now.high and (there := look(value)) < its:
                best, its = value, there
                break
        else:
            step //= 2
    return best, max(0.0, its / wanted - 1) if wanted < inf else inf


def same(look: Callable[[float], float], now: Setting, wanted: float, near: float) -> tuple[float, float]:
    """The value of NOW's setting where LOOK gives WANTED, and how far off that is, as a part of it. LOOK gives more for a
    higher value, so half of what is left goes with each look; the first is at the value it had by hand."""
    low, high, value = max(now.low, now.step), now.high, now.value
    best, least_off = value, inf
    while wanted < inf:
        its = look(value)
        if (off := abs(its / wanted - 1)) < least_off:
            best, least_off = value, off
        low, high = (value, high) if its < wanted else (low, value)
        value = round(sqrt(low * high) / now.step) * now.step       # as light goes: twice, and twice again
        if least_off <= near / 4 or not low < value < high or high < 1.05 * low:
            break
    return best, least_off


def once(setting: Setting) -> str:
    """When the camera takes a value for SETTING; "": now."""
    return f"once {setting.once}" if setting.once else ""


class Steering:
    """What the keys do to one camera and to its picture in WINDOW, within `with`. While it turns, VIEW goes on being
    up to date. A film still running at the end is ended and kept."""

    def __init__(self, fd: int | None, config: Config, state: Path, camera: Camera, ranges: Mapping[Axis, Range], view: View, window: Window,
                 rec: Recording) -> None:
        self._keys, self._config, self._state, self._camera, self._ranges = Keys(fd, window), config, state, camera, ranges
        self._view, self._window, self._rec = view, window, rec
        self._last = min(9, camera.presets.ROOM[-1]) if camera.presets.ROOM else 9      # the last number a key can mean
        self._digit = re.compile(f"[1-{self._last}]")
        self._settings: list[Setting] = []
        self._chosen = 0                    # of the settings, the one + and - change
        self._quarters = 0                  # the picture is shown turned by
        self._times = 1                     # ...and enlarged, in the window alone,
        self._middle = (0.5, 0.5)           # with this place of it in the middle: from its left and its top
        self._film: Path | None = None      # under way
        self._offered: list[Camera] = []    # the cameras to choose from, while they are shown
        self._marked = 0                    # of them
        self.then: Then | None = None       # what is to be shown in place of this

    def __enter__(self) -> Steering:
        self._keys.__enter__()              # first: a key pressed as soon as it is named counts
        try:
            OUT.say("  keys, in its window or on this terminal: h shows them all, q closes it")
            self._show_settings()
            self._show_presets()
        except Err as e:                    # the picture is there all the same
            OUT.warn(e.text, *e.hints)
        except BaseException as e:          # what fails here leaves the terminal as it was
            self._keys.__exit__(type(e), e, e.__traceback__)
            raise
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
        self._view.set(asked="", size=self._size() + (f"  shown {self._times}x" if self._times > 1 else ""), settings=[
            *(Row(CHOOSES[setting.name], setting.name, setting.now, setting is self._now(), once(setting)) for setting in self._settings),
            *([Row(ARROWS, f"{ARROWS} move")] if self._turns() else []), *([Row("o", "slow-mo", "on" if self._camera.slow_mo else "off")] if self._camera.other else []), Row("r", "rotate", str(self._rotate())), Row("T", "Text off"), Row("h", "help")])
        if self._view.shown.keys:
            self._view.set(keys=self._all_keys())

    def _now(self) -> Setting:
        """The setting that + and - change."""
        return self._settings[self._chosen]

    def _turns(self) -> bool:
        return "pan" in self._ranges or "tilt" in self._ranges

    def _rotate(self) -> int:
        """By how much the camera's own picture is turned here, clockwise."""
        return (int(self._camera.rotate or 0) + self._quarters * 90) % 360

    def _size(self) -> str:
        """The size of its picture as the config turns it, and how many come in a second; "": the camera picks."""
        return "@".join(filter(None, (with_name(self._camera.size()), self._camera.picture.about().framerate))) if self._camera.size() else ""

    def _enlarge(self, times: int, across: float, down: float) -> None:
        """Shows the picture TIMES as large, with the place ACROSS and DOWN in the middle, or as near as there is picture for it."""
        half = 0.5 / times
        self._times, self._middle = times, (min(1 - half, max(half, across)), min(1 - half, max(half, down)))
        self._window.enlarge(times, *self._middle)

    def _pass(self, edge: str) -> None:
        """Moves in the enlarged picture towards EDGE; the camera stands still."""
        if self._times == 1:
            zoomed = any(setting.name == "zoom" and setting.value > setting.low for setting in self._settings)
            self._say("the camera's own zoom sends no more than this: z and d end it, then Z enlarges here" if zoomed else "all of the picture is shown: Z enlarges it")
            return
        far, (across, down) = PASSES / self._times, self._middle
        self._enlarge(self._times, across + far * ((edge == "right") - (edge == "left")), down + far * ((edge == "bottom") - (edge == "top")))

    def _all_keys(self) -> list[Row]:
        """Each key this camera has a use for, with what it does; each setting it has, and how that stands. The signs
        first, then the letters as in the alphabet."""
        kept = [preset for preset in self._camera.presets.all() if preset.number <= self._last] if self._turns() else []
        found = [Row(ARROWS, "cursor keys: move the camera"), *(Row(
            f"{preset.number}", f"preset {preset.label or preset.number} sets: {preset.sets()}") for preset in kept), *([] if kept else [
                Row(f"1 to {self._last}", "recall a preset", active="once s saved one")]), Row(
                    "s", "save as a preset: all, or only the view or the settings")] if self._turns() else []
        if self._settings:
            now = self._now()
            found += [Row(CHOOSES[setting.name], str(setting), chosen=setting is now, active=once(setting)) for setting in self._settings]
            found.append(Row("+  -", f"{now.name}: more, less", active=once(now)))
            if now.auto is not None:
                found.append(Row("a", f"{now.name}: {'by hand' if now.auto else 'auto'}"))
            elif by_itself := [setting.name for setting in self._settings if setting.auto is not None]:
                found.append(Row("a", "auto", active=f"for {', '.join(by_itself)}"))
            found.append(Row("d", f"{now.name}: default", active=once(now) or ("" if now.value != now.usual or now.auto is False else "once by hand" if now.auto else "once changed")))
        if self._camera.other:
            fps = self._camera.toggled().picture.about().framerate
            found.append(Row("o", f"slow-mo: {'off' if self._camera.slow_mo else 'on'}, {fps} pictures a second"))
        found.append(Row(f"\u21e7{ARROWS}", "move in the picture", active="" if self._times > 1 else "after Z"))
        found += [Row("Z", f"enlarge, in this window only: {self._times}x"), Row("r", f"turn the picture: rotate {self._rotate()}"),
                *([Row("R", "reset: every setting to its default", active="" if any(not setting.usual_now for setting in self._settings if not setting.once) else "once one is changed")] if self._settings else []),
                Row("m", "end the film" if self._film else "make a film, without sound; m again ends it"),
                Row("t", "take a picture"), Row("c", "choose another camera"), Row("S", "choose the size of the picture" + (f", now {its}" if (its := self._size()) else "")),
                Row(":", "type what to set, as on the command line"), *([Row("B", "look for the best settings, about a minute")] if self._settings else []), Row("T", f"text over the picture: {'off' if self._view.shown.text else 'on'}"), Row("h", "hide these keys"), Row("q", "close")]
        return sorted(found, key=lambda row: (row.key.lower(), row.key.isupper()) if row.key.isalpha() else ("", False))

    def next(self, ended: Callable[[], bool]) -> bool:
        """Waits a moment for a key and does what it is for; False: it is the one that closes the window. What
        goes wrong is a WARNING: the picture stays."""
        key = self._keys.pressed(0.1, held=not self._offered)      # there each press of a cursor key counts
        if key == "q":
            return False
        if key:
            self._view.set(said="")
        try:
            if self._offered:
                return self._choose(key)
            if key == "c":
                self.offer()
            elif key == "S":
                self._offer_sizes()
            elif key == ":":
                self._type(ended)
            elif key == "B" and not self._camera.control:
                self._say("nothing of it can be set from here")
            elif key == "B":
                self.then = Then(self._camera, try_settings=True)
                self._say("looking for the best settings: the picture is back in about a minute")
            self._picture(key)
            if not self.then and (control := self._camera.control):
                self._steer(control, key, ended)
            if self.then and self._rec.needed():
                self.then = None
                self._say(f"another {SCRIPT_NAME} takes a film or a still from this picture: once that is done")
            if self.then:
                return False
        except Err as e:
            OUT.warn(e.text, *e.hints)
            self._view.set(said=e.text)
        return True

    def offer(self) -> None:
        """Shows the cameras that are there now, to choose one."""
        def absent(camera: Camera) -> str | None:
            return camera.picture.absent()
        cameras = with_plugged(self._config).cameras
        with concurrent.futures.ThreadPoolExecutor() as pool:       # one in the network may take its time
            found = [as_left(self._state, camera) for camera, why in zip(cameras, pool.map(absent, cameras)) if why is None]
        names = [camera.name for camera in found]
        if names in ([], [self._camera.name]):
            self._say("no other camera is there")
            return
        self._offered, self._marked = found, names.index(self._camera.name) if self._camera.name in names else 0
        OUT.say(f"  cameras: {', '.join(f'key {n}: {name}' if n <= 9 else name for n, name in enumerate(names, 1))}")
        self._show_offered()

    def _offer_sizes(self) -> None:
        """Shows the sizes this camera's picture can come in, to choose one."""
        modes = self._camera.modes()
        if not modes:
            self._say("it does not say its sizes: type one, as : and size=1920x1080")
            return
        self._offered = [self._camera.at(mode) for mode in modes]
        now = self._camera.mode().partition(" ")[0]
        self._marked = next((n for n, mode in enumerate(modes) if mode.partition(" ")[0] == now), 0)
        OUT.say(f"  sizes: {', '.join(f'key {n}: {mode}' if n <= 9 else mode for n, mode in enumerate((m.replace(' ', '@') for m in modes), 1))}")
        self._show_offered()

    def _sizes_offered(self) -> bool:
        """Whether what is offered is this camera, in its sizes."""
        return all(camera.name == self._camera.name for camera in self._offered)

    def _show_offered(self) -> None:
        sizes = self._sizes_offered()
        rows = [Row(f"{n}" if n <= 9 else "", " ".join(filter(None, (*(() if sizes else (camera.name, f"({camera.model})")), with_name(camera.size()) if sizes else camera.size(),
                                                                      (fps := camera.picture.about().framerate) and f"{fps} fps"))),
                    chosen=n == self._marked + 1) for n, camera in enumerate(self._offered, 1)]
        self._view.set(keys=rows, asked=f"which {'size' if sizes else 'camera'}? 1 to {min(9, len(rows))}, or \u2191 \u2193 and Return (later: {'S' if sizes else 'c'})")

    def offer_better(self, better: Sequence[str], ended: Callable[[], bool]) -> None:
        """Offers to set what was found to be BETTER; none: says so."""
        if not better:
            self._say("no other settings show more than these")
            return
        if self._keys.answer(f"better: {', '.join(better).replace('=', ' ')}. Set that? y, n: ", re.compile("[yn]"), ended,
                             lambda text: self._view.set(asked=text), one_key=True) == "y":
            self._bring(*asked_for(self._config, self._camera, better, "live"))
        self._show_settings()

    def _type(self, ended: Callable[[], bool]) -> None:
        """Asks for what a command line takes after the camera, and does that."""
        try:
            line = self._keys.answer("set, as sharpness=75 size=1920x1080 or a preset (Esc: nothing): ", LINE, ended,
                                     lambda text: self._view.set(asked=text))
            if line and line.strip():
                whole = "=" not in line and self._camera.presets.get(line.strip())
                self._bring(*asked_for(self._config, self._camera, [line.strip()] if whole else line.split(), "live"))
        finally:
            self._show_settings()

    def _bring(self, camera: Camera, to: Preset | None) -> None:
        """Brings this camera to TO; when CAMERA has its picture in another size, or turned otherwise, it is opened anew first."""
        control = check_aim(camera, to) if to else None
        if (camera.mode(), camera.rotate) != (self._camera.mode(), self._camera.rotate):
            self.then = Then(camera, to)
        elif to and control:
            with self._view.working(f"preset {to}" if to.number else "setting the camera"):
                go_to(camera, control, to, clock=self._view)

    def _choose(self, key: str) -> bool:
        """What KEY does while the cameras are shown; False: another one is chosen."""
        if key in ("top", "bottom"):
            self._marked = (self._marked + (1 if key == "bottom" else -1)) % len(self._offered)
            self._show_offered()
            return True
        if key in ("\r", "\n") or key.isdecimal() and 0 < int(key) <= len(self._offered):
            its = self._offered[int(key) - 1 if key.isdecimal() else self._marked]
            if its.name != self._camera.name or self._sizes_offered() and its.mode() != self._camera.mode():
                self.then = Then(its)
                return False
        elif key not in (ESC, "c", "S"):
            return True
        self._offered = []
        self._view.set(keys=(), asked="")
        return True

    def _picture(self, key: str) -> None:
        """What KEY does to the picture, whatever camera it comes from."""
        if key in ("h", "?", ESC):
            self._view.set(keys=() if self._view.shown.keys or key == ESC else self._all_keys())
        elif key == "T":
            self._view.set(text=not self._view.shown.text)
            OUT.say(f"  text over the picture: {'on' if self._view.shown.text else 'off, T shows it again'}")
            if self._view.shown.keys:
                self._view.set(keys=self._all_keys())
        elif key == "Z":
            self._enlarge(self._times % LARGEST + 1, *self._middle)
            self._show_settings()
        elif key.startswith(SHIFT):
            self._pass(key.removeprefix(SHIFT))
        elif key == "r":
            self._quarters = (self._quarters + 1) % 4
            self._window.turn(self._quarters)
            self._enlarge(self._times, 1 - self._middle[1], self._middle[0])        # the same place of it, turned along
            self._view.set(quarters=self._quarters)
            self._show_settings()
            self._say(f"for film and still too: rotate = {self._rotate() or ''}".rstrip() + " in the config" if self._quarters else "as the config has it")
        elif key == "o":
            self.then = Then(self._camera.toggled())
        elif key == "t":
            file = self._rec.beside("jpg")
            if self._window.keep_still(file):
                self._say(f"picture kept: {file.name}")
                OUT.say(f"    {file}")
            else:
                raise Err("092", f"{self._camera.name}: the window gave no picture", 1)
        elif key == "m" and self._film:
            self._end_film()
            self._show_settings()
        elif key == "m":
            file = self._rec.beside("part.ts")
            if not self._window.keep_film(file):
                raise Err("096", f"{self._camera.name}: the window does not film", 1, f"into {file}")
            self._film = file
            self._view.set(filming=True)
            self._show_settings()
            self._say(f"filming until m is pressed again: {self._film}")

    def _end_film(self) -> None:
        """Ends the film under way and makes the .mp4 of it, turned as the picture is shown now."""
        part, self._film = self._film, None
        self._view.set(filming=False)
        self._window.keep_film(None)
        if part is None or not part.exists():
            raise Err("093", f"{self._camera.name}: no film came, it was ended too soon", 1)
        file = part.with_name(part.name.replace(".part.ts", ".mp4"))
        under_way = file.with_suffix(".part.mp4")       # by its own name only once it is whole
        try:
            with self._view.working("finishing the film"):
                done = run_tool([program("ffmpeg"), "-nostdin", "-hide_banner", "-loglevel", "error", *TO_ITS_FIRST, "-display_rotation:v:0", f"{-90 * self._quarters}",
                         "-i", os.fspath(part), "-c", "copy", "-movflags", "+faststart", os.fspath(under_way)], "the film as it came, in an .mp4", limit=None)
            if done.returncode:
                raise Err("094", f"{self._camera.name}: no .mp4 of the film [{done.returncode}]", 1, *done.stderr.splitlines()[:2], f"as it came: {part}")
            under_way.replace(file)
        finally:
            under_way.unlink(missing_ok=True)
        part.unlink()
        self._say(f"film kept: {file}")

    def _steer(self, control: Control, key: str, ended: Callable[[], bool]) -> None:
        """What KEY does to the camera."""
        if key == "s":
            try:
                if saved := self._ask(ended):
                    with self._view.working(f"saving preset {saved[0]}"):
                        save_view(self._camera, control, *saved, clock=self._view)
                    self._show_presets()
                    self._say(f"saved: key {saved[0]} recalls it")
                    if saved[2].get("size") and (its := self._camera.presets.get(f"{saved[0]}")):
                        self._recall(f"{its.number}")          # a size the camera cannot do shows at once
            finally:
                self._show_settings()
        elif key in OPPOSITE:
            if (step := self._step(turned(key, -self._quarters), control.pose())).values():
                control.correct(step)
        elif self._digit.fullmatch(key):
            self._recall(key)
        elif key == "R":
            try:
                with self._view.working("back to the defaults"):
                    reset(self._camera, control)
                self._view.set(said="settings back to their defaults")
            finally:
                self._show_settings()
        elif self._settings and (key in (*MORE, "-", "a", "d") or key in CHOOSES.values()):
            self._change(control, key)

    def _change(self, control: Control, key: str) -> None:
        """What KEY does to the chosen setting, or which one it chooses."""
        now, sent = self._now(), None
        if key in CHOOSES.values():
            its = [n for n, setting in enumerate(self._settings) if CHOOSES[setting.name] == key]
            if not its:
                self._say(f"this camera has no {next(name for name, its_key in CHOOSES.items() if its_key == key)} to set")
                return
            self._chosen = its[0]
        elif key == "d":
            sent = now.usual if now.auto is None else None
            control.set(now.name, True if sent is None else sent)
        elif key != "a":
            if now.auto:
                now = replace(now, value=self._hold(control, now), auto=False)
            further = sent = now.next(key != "-")
            for _ in range(TRIES):
                control.set(now.name, further)
                if next(its.value for its in control.settings() if its.name == now.name) != now.value:
                    break
                further = replace(now, value=further).next(key != "-")
        elif now.auto is None:
            self._say(f"{now.name} is set by hand only")
        elif now.auto:
            self._hold(control, now)
        else:
            control.set(now.name, True)
        self._show_settings()
        if sent not in (None, now.value) and (stays := self._now()).value == now.value:
            itself = any(setting.name == "exposure" and setting.auto for setting in self._settings) and stays.name == "gain"
            self._say(f"{stays.name} stays {stays.now}: the camera did not take {replace(stays, value=sent).now}"
                      + (", it sets it itself while exposure is auto (x, then a)" if itself else ""))

    def _hold(self, control: Control, now: Setting) -> float:
        """Takes a setting by hand where the camera has it, and gives that value. The camera does not say it, and goes to
        the value it last had by hand: when the picture is not the same there, the one where it is is looked for."""
        kept, seen, best, off = KEPT[now.name], dict[float, float](), now.value, inf
        self._say(f"{now.name} by hand: looking for the value the camera had it at")
        try:
            with self._view.working(f"{now.name} by hand"), self._window.measured(kept.measure) as measure:
                def look(value: float, late: float) -> float:
                    """The measure at VALUE, once the picture has come to rest there; it may come so LATE after the camera was set."""
                    control.set(now.name, value)
                    self._view.sleep(late)
                    was, its, looks = inf, measure(), 1
                    while abs(its - was) > kept.rests * its and looks < 9:
                        self._view.sleep(0.1)
                        was, its, looks = its, measure(), looks + 1
                    seen[value] = its
                    return its
                limit = time.monotonic() + 1
                while (wanted := measure()) == inf and time.monotonic() < limit:
                    self._view.sleep(0.1)
                for late in LATE:
                    def soon(value: float, late: float = late) -> float:
                        return look(value, late)
                    best, off = (least if kept.measure == "blur" else same)(soon, now, wanted, kept.near)
                    thought = seen.get(best, inf)
                    if off == inf or abs(look(best, LATE[-1]) / thought - 1) <= kept.near:
                        break                   # else it had judged pictures from before the camera was set: over again, slower
            control.set(now.name, best)
            best = next(setting.value for setting in control.settings() if setting.name == now.name)    # as the camera rounds it
        except BaseException:                   # a Ctrl-C too: later films would be blurred, or dark
            with contextlib.suppress(Err):
                control.set(now.name, True)
            raise
        self._say(f"{now.name} {number(best)} by hand, {kept.so}" if off <= kept.near else f"{now.name} by hand: + and - until it is right")
        return best

    def _ask(self, ended: Callable[[], bool]) -> tuple[int, str, Mapping[str, str]] | None:
        """The number and the label to save as, and what of the camera; None: nothing is to be saved."""
        def show(text: str) -> None:
            self._view.set(asked=text)
        number = self._keys.answer(f"save as 1 to {self._last} (Esc: do not save): ", self._digit, ended, show, one_key=True)
        there = self._camera.presets.get(number) if number else None
        label = self._keys.answer(f"its label{f', in place of {there}' if there else ''} "
                                  "(Return: none, Esc: do not save): ", LABEL, ended, show) if number else None
        if label:
            check_label(self._config, self._camera.presets, int(number or 0), label := label.strip())
        what = "" if self._camera.presets.VIEW_ONLY else self._keys.answer(
            f"it sets a all, v view, p picture, or names: pan sharpness=75 (Return: {'what it did' if there else 'all'}, Esc: do not save): ",
            LINE, ended, show) if label is not None else None
        if not number or label is None or what is None or not self._camera.control:
            self._say("nothing was saved")
            return None
        return int(number), label, to_hold(self._camera, self._camera.control, tuple(HOLDS.get(word, word) for word in what.split()), there)

    def _recall(self, number: str) -> None:
        if preset := self._camera.presets.get(number):
            try:
                self._bring(self._camera.at(preset.mode), preset)
            finally:
                self._show_settings()                   # its zoom and focus
        else:
            self._say(f"there is no preset {number}: s and {number} save one")

    def _step(self, edge: str, now: Pose) -> Pose:
        """Where the view is one STEP nearer to EDGE than NOW."""
        angles: tuple[tuple[Axis, float | None], ...] = (("pan", now.pan), ("tilt", now.tilt))
        for axis, value in angles:
            if value is not None and axis in self._ranges:
                to = self._ranges[axis].to or turned(UPRIGHT[axis], int(self._camera.rotate or 0) // 90)
                if edge in (to, OPPOSITE[to]):
                    return pose_from({axis: value + (STEP if edge == to else -STEP)})
        return Pose()
