"""What `live` writes over the picture: what + and - change, the keys, a question -- and with -V where the camera looks, and
at each edge of the picture how far it may still turn that way."""

from __future__ import annotations

import contextlib
import threading
import time
from collections.abc import Generator, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Final

from live_window import HIGH, Window
from my_camera import OPPOSITE, Axis, Camera, Err, Pose, Range, number, turned

Colour = str                        # as ASS writes it: blue, green, red
GREEN: Final[Colour] = "3CDC28"
YELLOW: Final[Colour] = "00D2FF"
RED: Final[Colour] = "2828FF"
WHITE: Final[Colour] = "FFFFFF"
GREY: Final[Colour] = "A0A0A0"       # does nothing now
MARKED: Final[Colour] = "A05014"     # behind what is chosen

CLOSE: Final = 10                   # degrees from an end: yellow
STRIP: Final = 6                    # lines an edge's strip is wide
LINE: Final = 26                    # from one line of text to the next
SMALL: Final = 17                   # the letters of the line that says how all is set, and
WIDTH: Final = 6.6                  # at most how wide one of them is, taken over a line (measured: 6.5)
STEPS: Final = "+/-"                # the keys that change the chosen one, written before it
LETTER: Final = 0.45               # at most how wide a letter is of its height, taken over a line
GAP: Final = "  "                  # between two settings there
EDGE: Final = 5                     # what stays free left and right of them
TURNS: Final = 0.08                 # seconds from one picture of the hourglass to the next,
FASTER: Final = 9                   # degrees it turns in one, and
SHOWS: Final = 0.3                  # seconds something takes before it is shown: most keys are done at once


def ends(axis: Axis, value: float, can: Range) -> list[tuple[str, str, str, Colour]]:
    """Both ends of what AXIS, now at VALUE, CAN do: the edge of the picture it lies at ("": not known), the
    end, how far it is, and the colour that says so."""
    found: list[tuple[str, str, str, Colour]] = []
    for end, left, edge in ((can.low, value - can.low, OPPOSITE.get(can.to, "")), (can.high, can.high - value, can.to)):
        far = f"{number(abs(left))} past" if left < 0 else f"{number(left)} to go"
        found.append((edge, f"{axis} {number(end)}{can.unit}", far, RED if left < 0 else YELLOW if left < CLOSE else GREEN))
    return found


def text(x: float, y: float, corner: int, lines: Sequence[str], colour: Colour = WHITE, size: float = 22) -> str:
    """LINES at X, Y, which is the CORNER of them that a number pad has there (7: the upper left)."""
    return f"{{\\an{corner}\\pos({x:g},{y:g})\\fs{size:g}\\bord3\\shad0\\3c&H000000&\\c&H{colour}&}}" + "\\N".join(plain(line) for line in lines)


def box(x: float, y: float, width: float, height: float, colour: Colour, clear: str = "00") -> str:
    """A filled box; CLEAR: how much of the picture shines through, 00 to FF."""
    return (f"{{\\an7\\pos({x:g},{y:g})\\bord0\\shad0\\1a&H{clear}&\\c&H{colour}&\\p1}}"
            f"m 0 0 l {width:g} 0 {width:g} {height:g} 0 {height:g}{{\\p0}}")


def plain(words: str) -> str:
    """WORDS without what ASS would take for a command."""
    return words.replace("\\", "/").replace("{", "(").replace("}", ")")


@dataclass(frozen=True)
class Row:
    """A key and what it is for; for a setting its name, and how it stands now."""
    key: str
    does: str
    now: str = ""
    chosen: bool = False        # the one that + and - change
    active: str = ""            # "": it does something now, else when it does

    def written(self) -> str:
        """It in a line, in ASS: the key yellow within the name, the chosen one on a background of its own."""
        before, key, after = plain(self.does).partition(self.key)
        colour = GREY if self.active else WHITE
        name = f"{{\\c&H{colour}&}}{before}{{\\c&H{YELLOW}&}}{key}{{\\c&H{colour}&}}{after} {plain(self.now)}{{\\c&H{WHITE}&}}"
        # ASS has no background for a part of a line: an outline this wide closes to one
        return f"{{\\3c&H{MARKED}&\\bord7\\c&H{YELLOW}&}}{STEPS}{{\\c&H{WHITE}&}} {name}{{\\3c&H000000&\\bord2}}" if self.chosen else name


def lines_of(rows: Sequence[Row], wide: int) -> list[str]:
    """ROWS beside each other, in as many lines as a picture WIDE needs."""
    lines: list[list[Row]] = [[]]
    for row in rows:
        said = GAP.join(f"{f'{STEPS} ' if r.chosen else ''}{r.does} {r.now}" for r in (*lines[-1], row))
        if lines[-1] and len(said) * WIDTH > wide - 2 * EDGE:
            lines.append([])
        lines[-1].append(row)
    return [GAP.join(row.written() for row in line) for line in lines]


@dataclass(frozen=True)
class Shown:
    """All that is written over the picture."""
    pose: Pose | None = None                # None: the camera does not answer
    ranges: Mapping[Axis, Range] | None = None      # None: its angles are not wanted
    quarters: int = 0                       # the picture is shown turned by
    presets: Sequence[str] = ()             # which key recalls which view
    settings: Sequence[Row] = ()            # how all that a key changes stands now
    size: str = ""                          # of the picture, and how many come in a second
    asked: str = ""                         # a question, in place of them
    said: str = ""                          # what the last key did
    keys: Sequence[Row] = ()                # every key, while they are asked for
    filming: bool = False
    text: bool = True                       # False: none of what stands there all the time, but that it films


def drawn(shown: Shown, wide: int) -> str:
    """SHOWN for a picture WIDE by HIGH, in ASS."""
    found: list[str] = []
    if not shown.text:
        shown = replace(shown, ranges=None, settings=(), presets=(), size="")
    if shown.ranges is not None:
        found += angles(shown.pose, shown.ranges, shown.quarters, wide)
    if shown.filming:
        found.append(text(wide - 14, 14, 9, ["filming"], RED))
    if shown.size and not shown.keys:                       # they say it too, with the key that changes it
        found.append(text(14, 14, 7, [shown.size], size=SMALL))
    bottom = HIGH - 14
    if shown.asked:
        found.append(text(wide / 2, bottom, 2, [shown.asked]))
        bottom -= LINE
    elif not shown.keys:                                    # they say it too
        lines = lines_of(shown.settings, wide)
        bottom -= len(lines) * (SMALL + 4)
        # \q2: a line that is wider all the same is cut off, and never broken onto the one above
        found += [f"{{\\q2\\an2\\pos({wide / 2:g},{bottom + n * (SMALL + 4):g})\\fs{SMALL}\\bord2\\shad0\\3c&H000000&\\c&H{WHITE}&}}{line}"
                  for n, line in enumerate(lines, 1)]
    if shown.said:
        found.append(text(wide / 2, bottom, 2, [shown.said]))
    if shown.presets and not shown.keys:
        found.append(text(14, bottom - 2 * LINE, 1, shown.presets))
    if shown.keys:
        line = min(LINE, (HIGH - 40) // len(shown.keys))        # many stand closer
        high, top = line * len(shown.keys), (HIGH - line * len(shown.keys)) / 2 - 8
        width = min(wide, 520)
        left = (wide - width) / 2
        found.append(box(left, top - 10, width, high + 20, "000000", "30"))
        for n, row in enumerate(shown.keys):
            if row.chosen:
                found.append(box(left, top + n * line - 1, width, line, MARKED, "30"))
            does = f"{row.does} (active {row.active})" if row.active else row.does
            size = min(22, line - 1)
            fits = min(size, (width - 94 - EDGE) / (LETTER * len(does)))      # a long one in smaller letters, none cut off
            found += [text(left + 80, top + n * line, 9, [row.key], GREY if row.active else YELLOW, size),
                      text(left + 94, top + n * line + (size - fits) / 2, 7, [does], GREY if row.active else WHITE, round(fits, 1))]
    return "\n".join(found)


def hourglass(degrees: float, at: str, wide: int) -> str:
    """An hourglass turned by DEGREES in the middle of a picture WIDE by HIGH, with what is being done, AT, below it: in ASS."""
    x, y = wide / 2, HIGH / 2
    glass = "m 0 0 l 64 0 64 8 58 8 36 48 58 88 64 88 64 96 0 96 0 88 6 88 28 48 6 8 0 8"
    size = min(24, (wide - 40) / (LETTER * max(1, len(at))))
    return "\n".join((box(x - 70, y - 70, 140, 140, "000000", "50"),
                      f"{{\\an5\\pos({x:g},{y:g})\\frz{-degrees:g}\\bord0\\shad0\\1c&H{YELLOW}&\\p1}}{glass}{{\\p0}}",
                      text(x, y + 78, 8, [at], size=round(size, 1))))


def angles(pose: Pose | None, ranges: Mapping[Axis, Range], quarters: int, wide: int) -> list[str]:
    """POSE and what RANGES leaves of it."""
    looks: tuple[tuple[Axis, float | None], ...] = (("pan", pose.pan), ("tilt", pose.tilt)) if pose else ()
    values: dict[Axis, float] = {axis: value for axis, value in looks if value is not None and axis in ranges}
    now = "   ".join(f"{axis} {number(value)}{ranges[axis].unit}" for axis, value in values.items())
    found, middle = [text(wide / 2, 3 * LINE, 8, [now or "the camera does not answer"], WHITE if now else RED)], 4
    for axis, value in values.items():
        for its_edge, end, far, colour in ends(axis, value, ranges[axis]):
            edge = turned(its_edge, quarters)
            if not edge:
                found.append(text(wide / 2, middle * LINE, 8, [f"{end} - {far}"], colour))
                middle += 1
                continue
            x, y, corner, strip = {
                "top": (wide / 2, STRIP + 4, 8, (0, 0, wide, STRIP)), "bottom": (wide * 0.75, HIGH - 7 * LINE, 2, (0, HIGH - STRIP, wide, STRIP)),
                "left": (STRIP + 6, HIGH / 2, 4, (0, 0, STRIP, HIGH)), "right": (wide - STRIP - 6, HIGH / 2, 6, (wide - STRIP, 0, STRIP, HIGH))}[edge]
            found += [box(*strip, colour), text(x, y, corner, [end, far], colour)]
    return found


class View:
    """What lies over the picture in WINDOW, kept up to date. As a clock it goes on being so while a turn waits."""

    def __init__(self, camera: Camera, window: Window, ranges: Mapping[Axis, Range] | None) -> None:
        self._camera, self._window = camera, window
        self.shown = Shown(ranges=ranges)
        self._last = ""

    def set(self, **changed: object) -> None:
        self.shown = replace(self.shown, **changed)     # pyright: ignore[reportArgumentType]  # the fields of Shown, by name

    @contextlib.contextmanager
    def working(self, at: str) -> Generator[None]:
        """While this lasts an hourglass turns over the picture, with what the camera is AT: it takes seconds, and no key
        is answered before it is done. It turns in a thread, as nothing else goes on while the camera is asked."""
        done, began = threading.Event(), time.monotonic()

        def turn() -> None:
            wait = SHOWS
            while not done.wait(wait):
                wait = TURNS
                self._window.write_over(hourglass((time.monotonic() - began) / TURNS * FASTER % 360, at, self._window.wide), layer=2)
        turning = threading.Thread(target=turn, daemon=True)
        turning.start()
        try:
            yield
        finally:
            done.set()
            turning.join()
            self._window.write_over("", layer=2)

    def monotonic(self) -> float:
        return time.monotonic()

    def sleep(self, seconds: float, /) -> None:
        self.update()
        time.sleep(seconds)

    def update(self) -> None:
        """Asks the camera where it looks, when that is shown, and writes what has changed."""
        if self.shown.ranges is not None:
            try:
                self.set(pose=self._camera.control.pose() if self._camera.control else None)
            except Err:
                self.set(pose=None)
        if (now := drawn(self.shown, self._window.wide)) != self._last:
            self._window.write_over(now)
            self._last = now
