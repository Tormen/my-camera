"""What `live -V` lays over the picture: where the camera looks, and at each edge of the picture how far it
may still turn that way.

ffplay cannot write text, and ffmpeg's filter for it is missing from Homebrew's build. So the letters are
drawn here, into a small picture that ffplay reads again and again and scales up."""

from __future__ import annotations

import os
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Final

from my_camera import OPPOSITE, Axis, Camera, Err, Pose, Range, number

Colour = tuple[int, int, int, int]      # red, green, blue, and how little shines through
GREEN: Final[Colour] = (40, 220, 60, 255)
YELLOW: Final[Colour] = (255, 210, 0, 255)
RED: Final[Colour] = (255, 40, 40, 255)
WHITE: Final[Colour] = (255, 255, 255, 255)
PLATE: Final[Colour] = (0, 0, 0, 170)   # behind the letters

CLOSE: Final = 10           # degrees from an end: yellow
ROWS: Final = 320           # dots from top to bottom, about: a letter is 7 of them high
STRIP: Final = 4            # dots an edge's strip is wide
CELL: Final = 6, 10         # dots a letter takes, its gap included
RATE: Final = 10            # times a second ffplay reads the drawing

# A letter: its 5 columns, two hex digits each, the lowest bit on top
LETTERS: Final = {c: bytes.fromhex(columns) for c, columns in (pair.split("=") for pair in """
0=3E5149453E 1=00427F4000 2=4261514946 3=2141454B31 4=1814127F10 5=2745454539 6=3C4A494930 7=0171090503
8=3649494936 9=064949291E -=0808080808 .=0060600000 %=2313086462
A=7E1111117E B=7F49494936 C=3E41414122 D=7F4141221C E=7F49494941 F=7F09090901 G=3E4149497A H=7F0808087F
I=00417F4100 J=2040413F01 K=7F08142241 L=7F40404040 M=7F020C027F N=7F0408107F O=3E4141413E P=7F09090906
Q=3E4151215E R=7F09192946 S=4649494931 T=01017F0101 U=3F4040403F V=1F2040201F W=3F4038403F X=6314081463
Y=0708700807 Z=6151494543 _=4040404040""".split())}


class Drawing:
    """A picture of WIDTH by HEIGHT dots, clear where nothing is drawn."""

    def __init__(self, width: int, height: int) -> None:
        self.width, self.height = width, height
        self._dots = bytearray(4 * width * height)

    def box(self, x: int, y: int, width: int, height: int, colour: Colour) -> None:
        """What of it lies outside is left out."""
        left, right = max(0, x), min(self.width, x + width)
        for row in range(max(0, y), min(self.height, y + height)):
            self._dots[4 * (row * self.width + left):4 * (row * self.width + right)] = bytes(colour) * (right - left)

    def text(self, x: int, y: int, words: str, colour: Colour) -> None:
        """WORDS on a dark plate, X and Y its upper left corner; a letter there is none for stays blank."""
        wide, high = CELL
        self.box(x, y, wide * len(words) + 1, high + 1, PLATE)
        for n, letter in enumerate(words.upper()):
            for column, bits in enumerate(LETTERS.get(letter, b"")):
                for row in range(7):
                    if bits >> row & 1:
                        self.box(x + wide * n + column + 1, y + row + 2, 1, 1, colour)

    def pam(self) -> bytes:
        """The picture as a PAM file."""
        return (f"P7\nWIDTH {self.width}\nHEIGHT {self.height}\nDEPTH 4\nMAXVAL 255\nTUPLTYPE RGB_ALPHA\nENDHDR\n"
                .encode() + self._dots)


def ends(axis: Axis, value: float, can: Range) -> list[tuple[str, str, str, Colour]]:
    """Both ends of what AXIS, now at VALUE, CAN do: the edge of the picture it lies at ("": not known), the
    end, how far it is, and the colour that says so."""
    found: list[tuple[str, str, str, Colour]] = []
    for end, left, edge in ((can.low, value - can.low, OPPOSITE.get(can.to, "")), (can.high, can.high - value, can.to)):
        far = f"{number(abs(left))} past" if left < 0 else f"{number(left)} to go"
        found.append((edge, f"{axis} {number(end)}{can.unit}", far, RED if left < 0 else YELLOW if left < CLOSE else GREEN))
    return found


def draw(pose: Pose | None, ranges: Mapping[Axis, Range], width: int, height: int, presets: Sequence[str] = ()) -> Drawing:
    """POSE and what RANGES leaves of it; None: the camera does not answer. PRESETS: at the lower left."""
    drawing = Drawing(width, height)
    wide, high = CELL
    angles: tuple[tuple[Axis, float | None], ...] = (("pan", pose.pan), ("tilt", pose.tilt)) if pose else ()
    values: dict[Axis, float] = {axis: value for axis, value in angles if value is not None}
    now = "  ".join(f"{axis} {number(value)}{ranges[axis].unit}" for axis, value in values.items())
    middle: list[tuple[str, Colour]] = [(now or "the camera does not answer", WHITE if now else RED)]
    for axis, value in values.items():
        for edge, end, far, colour in ends(axis, value, ranges[axis]):
            if not edge:
                middle.append((f"{end} - {far}", colour))
                continue
            upright = edge in ("left", "right")
            drawing.box(width - STRIP if edge == "right" else 0, height - STRIP if edge == "bottom" else 0,
                        STRIP if upright else width, height if upright else STRIP, colour)
            top = {"top": STRIP + 2, "bottom": height - STRIP - 2 - 2 * high}.get(edge, height // 2 - high)
            for n, words in enumerate((end, far)):
                size = wide * len(words) + 1
                x = {"left": STRIP + 2, "right": width - STRIP - 2 - size}.get(edge, (width - size) // 2)
                drawing.text(x, top + n * high, words, colour)
    for n, (words, colour) in enumerate(middle):
        drawing.text((width - wide * len(words)) // 2, STRIP + 6 + (2 + n) * high, words, colour)
    for n, words in enumerate(reversed(presets)):
        drawing.text(STRIP + 2, height - STRIP - 6 - (3 + n) * high, words, WHITE)
    return drawing


class Angles:
    """The drawing of one camera, in a file of FOLDER that is there, and whole, from the first moment on. As a
    clock it goes on being drawn while a turn waits."""

    def __init__(self, camera: Camera, ranges: Mapping[Axis, Range], folder: Path) -> None:
        self._camera, self._ranges = camera, ranges
        self._file = folder / "angles.pam"
        width, _, height = (camera.size() or ("1080x1920" if camera.rotate in ("90", "270") else "1920x1080")).partition("x")
        self._width, self._height = int(width), int(height)
        self.presets: Sequence[str] = ()
        self._shown: tuple[Pose | None, Sequence[str]] | None = None
        self.update()

    def monotonic(self) -> float:
        return time.monotonic()

    def sleep(self, seconds: float, /) -> None:
        self.update()
        time.sleep(seconds)

    def update(self) -> None:
        """Asks the camera where it looks and draws it, when that or the presets have changed."""
        try:
            pose = self._camera.control.pose() if self._camera.control else None
        except Err:
            pose = None
        if (now := (pose, self.presets)) != self._shown:
            dot = max(1, self._height // ROWS)
            new = self._file.with_suffix(".new")
            new.write_bytes(draw(pose, self._ranges, self._width // dot, self._height // dot, self.presets).pam())
            os.replace(new, self._file)
            self._shown = now

    def filter(self) -> str:
        """ffplay's filter that lays the drawing over the picture, scaled to its size, which the config need
        not say. It ends with the picture (shortest): the drawing never does."""
        return (f"[in]split[picture][size];movie={self._file}:f=image2:format_opts='loop=1\\:framerate={RATE}'[dots];"
                "[dots][size]scale=w=rw:h=rh:flags=neighbor:shortest=1[angles];[picture][angles]overlay=shortest=1[out]")
