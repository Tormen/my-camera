"""What `live` writes over the picture: what + and - change, the keys, a question -- and with -V where the camera looks, and
at each edge of the picture how far it may still turn that way."""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Final

from live_window import HIGH, Window
from my_camera import OPPOSITE, Axis, Camera, Err, Pose, Range, number

Colour = str                        # as ASS writes it: blue, green, red
GREEN: Final[Colour] = "3CDC28"
YELLOW: Final[Colour] = "00D2FF"
RED: Final[Colour] = "2828FF"
WHITE: Final[Colour] = "FFFFFF"

CLOSE: Final = 10                   # degrees from an end: yellow
EDGES: Final = ("top", "right", "bottom", "left")      # clockwise: a quarter turn moves each to the next
STRIP: Final = 6                    # lines an edge's strip is wide
LINE: Final = 26                    # from one line of text to the next


def turned(edge: str, quarters: int) -> str:
    """Where EDGE of the picture is once that is turned clockwise by QUARTERS; "" stays."""
    return EDGES[(EDGES.index(edge) + quarters) % 4] if edge else ""


def ends(axis: Axis, value: float, can: Range) -> list[tuple[str, str, str, Colour]]:
    """Both ends of what AXIS, now at VALUE, CAN do: the edge of the picture it lies at ("": not known), the
    end, how far it is, and the colour that says so."""
    found: list[tuple[str, str, str, Colour]] = []
    for end, left, edge in ((can.low, value - can.low, OPPOSITE.get(can.to, "")), (can.high, can.high - value, can.to)):
        far = f"{number(abs(left))} past" if left < 0 else f"{number(left)} to go"
        found.append((edge, f"{axis} {number(end)}{can.unit}", far, RED if left < 0 else YELLOW if left < CLOSE else GREEN))
    return found


def text(x: float, y: float, corner: int, lines: Sequence[str], colour: Colour = WHITE) -> str:
    """LINES at X, Y, which is the CORNER of them that a number pad has there (7: the upper left)."""
    lines = [line.replace("\\", "/").replace("{", "(").replace("}", ")") for line in lines]      # no commands to ASS
    return f"{{\\an{corner}\\pos({x:g},{y:g})\\fs22\\bord3\\shad0\\3c&H000000&\\c&H{colour}&}}" + "\\N".join(lines)


def box(x: float, y: float, width: float, height: float, colour: Colour, clear: str = "00") -> str:
    """A filled box; CLEAR: how much of the picture shines through, 00 to FF."""
    return (f"{{\\an7\\pos({x:g},{y:g})\\bord0\\shad0\\1a&H{clear}&\\c&H{colour}&\\p1}}"
            f"m 0 0 l {width:g} 0 {width:g} {height:g} 0 {height:g}{{\\p0}}")


@dataclass(frozen=True)
class Shown:
    """All that is written over the picture."""
    pose: Pose | None = None                # None: the camera does not answer
    ranges: Mapping[Axis, Range] | None = None      # None: its angles are not wanted
    quarters: int = 0                       # the picture is shown turned by
    presets: Sequence[str] = ()             # which key recalls which view
    foot: str = ""                          # what + and - change, or a question
    said: str = ""                          # what the last key did
    keys: Sequence[tuple[str, str]] = ()    # each with what it does, while they are asked for
    filming: bool = False


def drawn(shown: Shown, wide: int) -> str:
    """SHOWN for a picture WIDE by HIGH, in ASS."""
    found: list[str] = []
    if shown.ranges is not None:
        found += angles(shown.pose, shown.ranges, shown.quarters, wide)
    if shown.filming:
        found.append(text(wide - 14, 14, 9, ["filming"], RED))
    bottom = HIGH - 14
    found.append(text(wide / 2, bottom, 2, [line for line in (shown.said, shown.foot) if line]))
    if shown.presets:
        found.append(text(14, bottom - 3 * LINE, 1, shown.presets))
    if shown.keys:
        high, top = LINE * len(shown.keys), (HIGH - LINE * len(shown.keys)) / 2
        width = min(wide, 520)
        left = (wide - width) / 2
        found.append(box(left, top - 14, width, high + 28, "000000", "30"))
        for n, (key, does) in enumerate(shown.keys):        # line by line: an empty one is not as high in ASS
            found += [text(left + 150, top + n * LINE, 9, [key], YELLOW), text(left + 166, top + n * LINE, 7, [does])]
    return "\n".join(found)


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
                "top": (wide / 2, STRIP + 4, 8, (0, 0, wide, STRIP)), "bottom": (wide * 0.75, HIGH - STRIP - 3 * LINE, 2, (0, HIGH - STRIP, wide, STRIP)),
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
