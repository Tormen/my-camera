"""control = uvc: turns, zooms and focuses a USB camera with the standard requests of the USB video
class (UVC), on the device's default control endpoint.

No interface is claimed: macOS holds the camera's, and a claim ends in "Access denied". So pyusb's
backend is used directly; its Device.ctrl_transfer claims first."""

from __future__ import annotations

import array
import contextlib
import dataclasses
import fcntl
import importlib
import re
import struct
import time
from collections.abc import Callable, Generator, Iterable
from dataclasses import dataclass
from typing import Final, Literal, Protocol, cast

from my_camera import Axis, Clock, Err, Plug, Pose, Range, Section, Setting

NEEDS: Final = ("pyusb",)   # macOS offers no command for USB control requests

GET_CUR, GET_MIN, GET_MAX, GET_RES, GET_INFO, GET_DEF, SET_CUR = 0x81, 0x82, 0x83, 0x84, 0x86, 0x87, 0x01
OBSBOT: Final = "3564:"      # its cameras set the gain with the exposure, and do not say so in GET_INFO (Tiny 3)
ASKED: Final = 5            # times a setting is asked for before an impossible answer counts
CAN_BE_SET: Final = 0x02    # in GET_INFO's answer
TIMEOUT_MS: Final = 1000
SPEEDS: Final = {1: (1, 1.5), 2: (1, 12), 3: (2, 480), 4: (3, 5000), 5: (3, 10000)}     # libusb's number -> USB, Mbit/s
SLOW: Final = 6             # a push goes at a 6th of the fastest speed: slower, the Tiny 3 does not rise
GETS_GOING: Final = 0.1     # seconds of a push in which nothing moves yet
LONGEST: Final = 3.0        # seconds, for a camera nothing is known of yet
GLIDES: Final = 5.0             # seconds until the zoom has surely got to where it was sent
STOPS: Final = 5                # times a stop is sent before its failure is one
LEARN_FROM: Final = 3       # degrees: a push meant to go less says nothing, read in whole degrees


class DeviceDescriptor(Protocol):
    idVendor: int
    idProduct: int
    bcdUSB: int             # the version of USB it is made for
    speed: int | None       # it runs at now, one of SPEEDS; pyusb adds it


class Backend(Protocol):
    """What is used of pyusb's backend."""
    def enumerate_devices(self) -> Iterable[object]: ...
    def get_device_descriptor(self, dev: object) -> DeviceDescriptor: ...
    def open_device(self, dev: object) -> object: ...
    def close_device(self, dev_handle: object) -> None: ...
    def ctrl_transfer(self, dev_handle: object, bmRequestType: int, bRequest: int, wValue: int, wIndex: int,
                      data: array.array[int], timeout: int) -> int: ...


def libusb() -> Backend | None:
    """pyusb's backend; None: there is no libusb for it, or no pyusb, for the first such camera plugged in while `live` runs."""
    try:
        return cast("Backend | None", importlib.import_module("usb.backend.libusb1").get_backend())
    except ImportError:
        return None


Part = Literal["lens", "picture"]     # the camera terminal, the processing unit: what the camera does before and after its sensor


@dataclass(frozen=True)
class Knob:
    """One control of a UVC camera: its bit in the bmControls of its PART, its selector, and
    how its value is laid out; UNIT: how many of its steps are one of the numbers we print."""
    name: str
    bit: int
    selector: int
    layout: str
    unit: int = 1
    part: Part = "lens"


PANTILT: Final = Knob("pan and tilt", 11, 0x0D, "<ii", 3600)    # in 1/3600 of a degree
BY_SPEED: Final = Knob("pan and tilt by speed", 12, 0x0E, "<bBbB")   # each: which way (-1, 1; 0 stops), how fast
ZOOM: Final = Knob("zoom", 9, 0x0B, "<H")
FOCUS: Final = Knob("focus", 5, 0x06, "<H")
AUTOFOCUS: Final = Knob("autofocus", 17, 0x08, "<B")


@dataclass(frozen=True)
class Kept:
    """A setting: its KNOB, the one that hands it to the camera itself (AUTO), and that one's value for by hand."""
    knob: Knob
    auto: Knob | None = None
    by_hand: int = 0
    words: tuple[str, ...] = ()


# In the order they are gone through; what the camera does not list is left out
EVERYDAY: Final = 60            # pictures a second; more is slow motion's
SETTINGS: Final = (
    Kept(ZOOM), Kept(FOCUS, AUTOFOCUS), Kept(Knob("exposure", 3, 0x04, "<I"), Knob("auto exposure", 1, 0x02, "<B"), 1),
    Kept(Knob("gain", 9, 0x04, "<H", part="picture")),
    Kept(Knob("white balance", 6, 0x0A, "<H", part="picture"), Knob("auto white balance", 12, 0x0B, "<B", part="picture")),
    Kept(Knob("backlight", 8, 0x01, "<H", part="picture")), Kept(Knob("brightness", 0, 0x02, "<h", part="picture")),
    Kept(Knob("contrast", 1, 0x03, "<H", part="picture")), Kept(Knob("saturation", 3, 0x07, "<H", part="picture")),
    Kept(Knob("hue", 2, 0x06, "<h", part="picture")), Kept(Knob("sharpness", 4, 0x08, "<H", part="picture")),
    Kept(Knob("flicker", 10, 0x05, "<B", part="picture"), words=("off", "50 Hz", "60 Hz", "auto")))


@dataclass(frozen=True)
class Terminal:
    """The camera's own part of the USB device: where its requests go, and which knobs it lists."""
    interface: int
    unit: int
    controls: int
    processing: int = 0             # the unit that works on the picture
    its_controls: int = 0

    def lists(self, knob: Knob) -> bool:
        return bool((self.controls if knob.part == "lens" else self.its_controls) >> knob.bit & 1)

    def where(self, knob: Knob) -> int:
        """KNOB's wIndex."""
        return (self.unit if knob.part == "lens" else self.processing) << 8 | self.interface


def camera_terminal(config: bytes) -> Terminal | None:
    """The first camera terminal in CONFIG, a whole USB configuration descriptor, with the processing unit
    beside it; None: it has none."""
    at, interface = 0, None
    found: Terminal | None = None
    while at + 2 <= len(config) and config[at] >= 2:
        d = config[at:at + config[at]]
        if d[1] == 0x04:                                        # an interface: video, its control part?
            interface = d[2] if (d[5], d[6]) == (0x0E, 0x01) else None
        elif found is None and interface is not None and d[1:3] == b"\x24\x02" and d[4:6] == b"\x01\x02":
            found = Terminal(interface, d[3], int.from_bytes(d[15:15 + d[14]], "little"))
        elif found and not found.processing and interface == found.interface and d[1:3] == b"\x24\x05":
            found = dataclasses.replace(found, processing=d[3], its_controls=int.from_bytes(d[8:8 + d[7]], "little"))
        at += len(d)
    return found


def modes(config: bytes) -> list[str]:
    """The sizes CONFIG, a whole USB configuration descriptor, offers, as my_camera.Camera.mode has them: the largest first, each
    with the most pictures a second up to EVERYDAY. Compressed streams of other kinds are not among them: macOS offers those not."""
    fastest: dict[tuple[int, int], int] = {}
    at = 0
    while at + 2 <= len(config) and config[at] >= 2:
        d = config[at:at + config[at]]
        if d[1] == 0x24 and d[2] in (0x05, 0x07) and len(d) >= 30:         # a frame, plain or as JPEG
            rates = [round(1e7 / int.from_bytes(d[n:n + 4], "little")) for n in range(26, len(d) - 3, 4)][:d[25] or 1]
            size = int.from_bytes(d[5:7], "little"), int.from_bytes(d[7:9], "little")
            if everyday := [rate for rate in rates if rate <= EVERYDAY]:
                fastest[size] = max(fastest.get(size, 0), *everyday)
        at += len(d)
    return [f"{width}x{height} {fastest[width, height]}" for width, height in sorted(fastest, key=lambda size: size[0] * size[1], reverse=True)]


class Uvc:
    """One USB camera, by its vendor and product ID. The device is opened for each question and
    closed after it, so that nothing is held while a film runs."""

    def __init__(self, section: Section, backend: Callable[[], Backend | None] = libusb, clock: Clock = time) -> None:
        self._camera = section.camera
        self._usb = section.get("usb").lower()
        self._backend = backend
        self._clock = clock
        self._terminal: Terminal | None = None
        self._modes: list[str] = []
        self._ranges: dict[Axis, Range] | None = None
        self._state, self._plug = section.state, Plug()
        # degrees a second of a push, < 0: it lowers the number, as the pan of a Tiny 3 does; learned
        self._rate: dict[Axis, float] = {"pan": -15, "tilt": 15}
        self._zoom_sent: tuple[float, float] | None = None          # to where, and when
        self._pushed: dict[Axis, tuple[float, float]] = {}          # from where, and for how long, < 0: the other way
        if not re.fullmatch(r"[0-9a-f]{4}:[0-9a-f]{4}", self._usb):
            raise section.bad("029", "usb", "<vendor>:<product>, four hex digits each (3564:ff02)")

    def others(self) -> str:
        return "its own tracking or gesture control, or another program (OBSBOT Center?)"

    def presets(self) -> None:
        """The requests of the USB video class know none; an OBSBOT's own are its maker's to set."""

    def ranges(self) -> dict[Axis, Range]:
        if self._ranges is None:
            with self._opened() as ask:
                self._ranges = self._asked_ranges(ask)
        return self._ranges

    def pose(self) -> Pose:
        can = self.ranges()
        with self._opened() as ask:
            pan, tilt = ask.get(GET_CUR, PANTILT) if "pan" in can else (None, None)
            zoom = ask.get(GET_CUR, ZOOM)[0] if "zoom" in can else None
            focus = ask.get(GET_CUR, FOCUS)[0] if "focus" in can else None
            if "focus" in can and can["focus"].auto and ask.get(GET_CUR, AUTOFOCUS)[0]:
                return Pose(pan, tilt, zoom, "auto")
            return Pose(pan, tilt, zoom, focus)

    def settings(self) -> list[Setting]:
        found: list[Setting] = []
        with self._opened() as ask:
            for kept in SETTINGS:
                if ask.can_set(kept.knob):
                    value, low, high, step, usual = self._believed(ask, kept.knob)
                    if kept.knob is ZOOM and self._zoom_sent and self._clock.monotonic() - self._zoom_sent[1] < GLIDES:
                        value = self._zoom_sent[0]              # a Tiny 3 says where it is on its way there
                    auto = ask.get(GET_CUR, kept.auto)[0] != kept.by_hand if kept.auto and ask.can_set(kept.auto) else None
                    found.append(Setting(kept.knob.name, value, low, high, max(1, step), usual, auto, kept.words))
        if self._usb.startswith(OBSBOT) and any(setting.name == "exposure" and setting.auto for setting in found):
            return [dataclasses.replace(setting, once="exposure is by hand") if setting.name == "gain" else setting for setting in found]
        return found

    def plug(self) -> Plug:
        if self._terminal is None:
            with self._opened():
                pass
        return self._plug

    def _believed(self, ask: Asker, knob: Knob) -> tuple[float, ...]:
        """How KNOB stands: its value, least, most, step and default. A Tiny 3 that two programs used at once said the
        same impossible number for all of its picture's settings, and the right ones later: so it is asked again."""
        value = low = high = step = usual = 0.0
        for n in range(ASKED):
            if n:
                self._clock.sleep(0.2)
            value, low, high, step, usual = (ask.get(request, knob)[0] for request in (GET_CUR, GET_MIN, GET_MAX, GET_RES, GET_DEF))
            if low <= value <= high and 0 <= step <= max(1, high - low):
                return value, low, high, step, usual
        raise Err("119", f"{self._camera}: impossible answer: {knob.name} {value:g}, its range {low:g} to {high:g}", 1,
                  f"asked {ASKED} times; does another program use the camera? -- close it, or plug the camera in anew")

    def modes(self) -> list[str]:
        """The sizes its picture can come in, as Camera.mode has them."""
        with self._opened():
            return self._modes

    def set(self, name: str, value: float | bool) -> None:
        kept = next(kept for kept in SETTINGS if kept.knob.name == name)
        with self._opened() as ask:
            if kept.auto and ask.can_set(kept.auto):
                # by itself: as the camera comes, else the way the class has for a fixed lens (exposure's 8)
                itself = next((usual for usual in ask.get(GET_DEF, kept.auto) if usual != kept.by_hand), 8 if kept.by_hand else 1)
                ask.set(kept.auto, itself if value is True else kept.by_hand)
            if not isinstance(value, bool):
                ask.set(kept.knob, value)
                if kept.knob is ZOOM:
                    self._zoom_sent = value, self._clock.monotonic()

    def move(self, to: Pose) -> None:
        can = self.ranges()
        self._pushed.clear()
        with self._opened() as ask:
            if to.pan is not None or to.tilt is not None:       # one request holds both
                pan, tilt = ask.get(GET_CUR, PANTILT)
                # Where it is comes first: the Tiny 3 ignores the value it last followed, also when it has
                # moved since, as it does in its sleep
                ask.set(PANTILT, pan, tilt)
                ask.set(PANTILT, pan if to.pan is None else to.pan, tilt if to.tilt is None else to.tilt)
            if to.zoom is not None:
                ask.set(ZOOM, to.zoom)
                self._zoom_sent = to.zoom, self._clock.monotonic()
            if to.focus == "auto":
                ask.set(AUTOFOCUS, 1)
            elif to.focus is not None:
                if can["focus"].auto:
                    ask.set(AUTOFOCUS, 0)
                ask.set(FOCUS, to.focus)

    def correct(self, to: Pose) -> None:
        """By speed, one push for each axis, where the camera can. An angle does not take the Tiny 3 past
        tilt -59; by speed it goes on, straight down and beyond."""
        with self._opened() as ask:
            fastest = ask.get(GET_MAX, BY_SPEED) if ask.can_set(BY_SPEED) else ()
        if not fastest:
            self.move(to)
            return
        if to.pan is not None:
            self._push("pan", to.pan, int(fastest[1]))
        if to.tilt is not None:
            self._push("tilt", to.tilt, int(fastest[3]))
        if (rest := dataclasses.replace(to, pan=None, tilt=None)).values():
            self.move(rest)

    def _push(self, axis: Axis, to: float, fastest: int) -> None:
        """Turns AXIS towards TO by one push, as long as it takes. How far a second gets it, and which way
        is up, a camera does not say, and the way changes with how it is mounted: the last push told."""
        with self._opened() as ask:
            now = ask.get(GET_CUR, PANTILT)[0 if axis == "pan" else 1]
            if axis in self._pushed:
                before, lasted = self._pushed.pop(axis)
                if abs(lasted * self._rate[axis]) >= LEARN_FROM:
                    self._rate[axis] = (now - before) / lasted if abs(now - before) > 1 else -self._rate[axis]
            lasts = max(-LONGEST, min(LONGEST, (to - now) / self._rate[axis]))
            self._pushed[axis] = now, lasts
            way, fast = (1 if lasts > 0 else -1), max(1, fastest // SLOW)
            try:
                ask.set(BY_SPEED, *((way, fast, 0, 0) if axis == "pan" else (0, 0, way, fast)))
                self._clock.sleep(GETS_GOING + abs(lasts))
            finally:                                            # a Ctrl-C too: it would turn on to its end
                self._stop(ask)

    def _stop(self, ask: Asker) -> None:
        """No more turning by speed; asked again when the camera does not answer, as one does now and then."""
        for left in reversed(range(STOPS)):
            try:
                ask.set(BY_SPEED, 0, 0, 0, 0)
                return
            except OSError:
                if not left:
                    raise
                self._clock.sleep(0.1)

    def _asked_ranges(self, ask: Asker) -> dict[Axis, Range]:
        """The axes the camera lists and lets be set, each with the limits it reports."""
        can = ask.can_set
        found: dict[Axis, Range] = {}
        axes: tuple[tuple[Knob, tuple[Axis, ...]], ...] = (
            (PANTILT, ("pan", "tilt")), (ZOOM, ("zoom",)), (FOCUS, ("focus",)))
        for knob, names in axes:
            if can(knob):
                lows, highs = ask.get(GET_MIN, knob), ask.get(GET_MAX, knob)
                for name, low, high in zip(names, lows, highs):
                    found[name] = Range(low, high, "", auto=name == "focus" and can(AUTOFOCUS))
        return found

    @contextlib.contextmanager
    def _alone(self) -> Generator[None]:
        """Other processes of this user's my-camera wait meanwhile: a Tiny 3 asked by two at once mixes its answers up."""
        if not self._state.is_dir():                            # no picture, no preset: nobody else is at it
            yield
            return
        with (self._state / f"usb-{self._usb.replace(':', '-')}.lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    @contextlib.contextmanager
    def _opened(self) -> Generator[Asker]:
        """The device, open and nobody else's; every failure of USB inside becomes the tool's error."""
        with self._alone(), self._found() as ask:
            yield ask

    @contextlib.contextmanager
    def _found(self) -> Generator[Asker]:
        backend = self._backend()
        if backend is None:
            raise Err("032", f"{self._camera}: pyusb finds no libusb, which turns a camera over USB", 1,
                      "brew install libusb")
        try:
            device = next((d for d in backend.enumerate_devices() if self._is_mine(backend, d)), None)
            if device is None:
                raise Err("033", f"{self._camera}: no USB device {self._usb}", 1,
                          f"plugged in? -- else name it in [camera {self._camera}] usb")
            handle = backend.open_device(device)
            try:
                if self._terminal is None:
                    config = config_descriptor(backend, handle)
                    self._terminal, self._modes = camera_terminal(config) or Terminal(0, 0, 0), modes(config)
                    about = backend.get_device_descriptor(device)
                    runs, mbits = SPEEDS.get(about.speed or 0, (0, 0))
                    # 2.1 is what one made for USB 3 calls itself at USB 2
                    self._plug = Plug(runs, mbits, more=runs == 2 and about.bcdUSB > 0x0200)
                yield Asker(backend, handle, self._terminal)
            finally:
                backend.close_device(handle)
        except OSError as e:                                    # pyusb's USBError is one
            raise Err("034", f"{self._camera}: USB device {self._usb} does not answer: {e}", 1,
                      "unplugged, or held by another program?") from e

    def _is_mine(self, backend: Backend, device: object) -> bool:
        d = backend.get_device_descriptor(device)
        return f"{d.idVendor:04x}:{d.idProduct:04x}" == self._usb


def config_descriptor(backend: Backend, handle: object) -> bytes:
    """The device's whole configuration descriptor: its first 9 bytes say how long it is."""
    def read(size: int) -> bytes:
        data = array.array("B", bytes(size))
        return data[:backend.ctrl_transfer(handle, 0x80, 0x06, 0x0200, 0, data, TIMEOUT_MS)].tobytes()
    return read(int.from_bytes(read(9)[2:4], "little"))


@dataclass(frozen=True)
class Asker:
    """The requests to one open camera, in the numbers we print."""
    backend: Backend
    handle: object
    terminal: Terminal

    def _transfer(self, kind: int, request: int, knob: Knob, data: array.array[int]) -> None:
        self.backend.ctrl_transfer(self.handle, kind, request, knob.selector << 8, self.terminal.where(knob), data, TIMEOUT_MS)

    def can_set(self, knob: Knob) -> bool:
        return self.terminal.lists(knob) and bool(self.info(knob) & CAN_BE_SET)

    def info(self, knob: Knob) -> int:
        data = array.array("B", bytes(1))
        self._transfer(0xA1, GET_INFO, knob, data)
        return data[0]

    def get(self, request: int, knob: Knob) -> tuple[float, ...]:
        data = array.array("B", bytes(struct.calcsize(knob.layout)))
        self._transfer(0xA1, request, knob, data)
        return tuple(value / knob.unit for value in struct.unpack(knob.layout, data.tobytes()))

    def set(self, knob: Knob, *values: float) -> None:
        raw = struct.pack(knob.layout, *(round(value * knob.unit) for value in values))
        self._transfer(0x21, SET_CUR, knob, array.array("B", raw))


def make(section: Section) -> Uvc:
    """The control a config section with `control = uvc` names."""
    return Uvc(section)
