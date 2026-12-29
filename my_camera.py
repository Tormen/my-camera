"""my-camera: takes stills, films, and turns, zooms and focuses a camera that can.

A camera is a section of the config that names two modules beside this one: `picture = <kind>` is
picture_<kind>.py, where its picture comes from; `control = <kind>` is control_<kind>.py, what turns
it. This module holds everything else, and knows no make, no model and no protocol."""

from __future__ import annotations

import array
import collections
import concurrent.futures
import configparser
import contextlib
import dataclasses
import datetime
import fcntl
import hashlib
import importlib
import io
import itertools
import json
import os
import pty
import pwd
import re
import select
import shlex
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import termios
import textwrap
import threading
import time
import traceback
import types
import urllib.parse
from collections.abc import Callable, Generator, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import FrameType, TracebackType
from typing import TYPE_CHECKING, Final, Literal, NoReturn, Protocol, TextIO, Union, cast, get_args

from live_shared import LATE, Opened, Share, tee

if TYPE_CHECKING:
    from quality import Quality, Tried

SCRIPT_NAME: Final = "my-camera"
SCRIPT_VERSION: Final = "v0.23"
SCRIPT_COMMIT: Final = "129127bfe0"               # stamped at a release
HERE: Final = Path(__file__).resolve().parent
_launcher = ""                          # the file that was started (entry)
_site_conf = Path("/LINKS/default/site.conf")   # the ONE site path in this tool (tests: their own)

USAGE: Final = """\
usage: my-camera [--config FILE] [-Q] [-V] [-D [FILE]] <command> ...
       my-camera <camera> ...               the same as live <camera> ...

  list [<camera>]           each camera plugged in: at USB 2 or 3, its picture, where it looks;
                            -V: those not plugged in too, last. One camera: the sizes of its
                            picture, what it can do and its presets
  still [<camera>] [<preset>] [<what>=<value>...]
                            one picture: <base>.jpg
  film [<camera>] [<preset>] [<what>=<value>...] [--slow-mo] [--seconds N]
       [-- <command> [<arg>...]]
                            a film with sound: <base>.mp4 -- N seconds, or as long as
                            <command> runs on this terminal; one of the two is needed.
                            --slow-mo: as many pictures a second as the camera can, to be
                            played slowly; the film itself runs, and sounds, as fast as ever
  live [<camera>] [<preset>] [<what>=<value>...] [--slow-mo]
                            its picture in a window, until that is closed (q); without a camera,
                            those there are to choose from. Keys, pressed in the window or on this
                            terminal, turn the camera, zoom, change its settings and the size of its
                            picture, save presets, film and take pictures: h shows them all.
                            -V: with its angles, and at each edge how far that is from its range
  quality [<camera>...] [--try-settings] [--sample]
                            how good its picture is, measured in the middle of it: fine detail,
                            noise, brightness, what is lost in white or black. Several cameras are
                            compared: let the same thing fill the middle of each. --try-settings:
                            tries focus, sharpness, backlight and contrast for about a minute, says
                            which value shows the most detail, and leaves all as it was.
                            --sample: keeps what is measured, for cameras that are never plugged in
                            together
  quality --samples         compares them: the newest sample of each camera
  aim [<camera>] [<preset>] [<what>=<value>...]
                            turn, zoom, focus and set it; what is not named stays
  save [<camera>] <preset> [<what>...]
                            keep how the camera is now as <preset>; a new label gets the lowest
                            free number. A preset sets what it holds and leaves all else alone:
                            all, view (where it looks), picture (how that is set, and its size),
                            or single ones, as they are now or as given: pan tilt sharpness=75
                            size=3840x2160. None: all; for one that is there, what it held

  -Q  errors and warnings only   -V  more detail   -D  each command run, and FILE as its log
  --create-config [FILE]    the default config, on stdout or into a new FILE
  --run-tests [FILTER]      the tests
  --version  -h

<camera>: a [camera <name>] section of the config, or one plugged into USB that has none.
Each has a short name and <manufacturer>.<model> (or with _), as `list` shows them: reach,
logitech.reach. None: [my-camera] default, or the only one plugged in. `live` shows which
there are when several are plugged in. <preset>: its number, or its label or the
beginning of it; one with spaces in quotes.
<what>=<value>: pan=30 tilt=-10 zoom=20 focus=28 focus=auto sharpness=75 white-balance=auto
contrast=default, whatever the camera lets be set; settings=default: all of them, zoom and focus
too, then what else is named. For a picture size=3840x2160 or, at 60 a second, size=1920x1080@60,
and rotate=0, 90, 180 or 270, too. It goes before the preset's.
<base>: <films>/<YYYY-MM-DD>/<HHMMSS>-<camera>.
Network cameras (picture = rtsp, control = instar): built from INSTAR's documentation,
not tried on a real one yet.

exit: 0 done, 1 failed, 2 wrong use, 130 Ctrl-C; film -- <command>: the command's,
1 when the camera did not arrive and <command> was never started
"""

DEFAULT_CONFIG: Final = """\
# my-camera's config, one section per camera. Read from the first of these that is there:
#   $MY_CAMERA_CONFIG, --config FILE, the site's config directory, ~/.my-camera.conf,
#   /etc/my-camera.conf, /usr/local/etc/my-camera.conf
# In the site's directory my-camera.conf.GLOBAL is read before my-camera.conf, key by key.

[my-camera]
default = desk
# films =                                 # empty: films/ in my-camera's state directory

[camera desk]
picture   = macos                         # a camera macOS lists (USB, built-in)
model     =                               # its other name, <manufacturer>.<model>; empty: as found, obsbot.tiny-3
device    = OBSBOT Tiny 3 StreamCamera    # the first whose name starts so, up to a ':'
sound     = OBSBOT Tiny 3 Microphone      # empty: no sound
size      = 1920x1080                     # empty: macOS picks
framerate = 30
slow-mo   =                               # its size and rate then: 1920x1080 120; empty: as its model is known for
rotate    = 90                            # clockwise: 90, 180, 270; empty: as it comes
control   = uvc                           # turns it over USB; empty: it cannot turn
usb       = 3564:ff02
pan       =                               # for live -V, no limit: a range, and the edge of the picture a
tilt      =                               # larger angle looks to: -80 to 80, right; empty: as it reports

# A network camera; not tried on a real one yet.
# [camera entrance]
# picture    = rtsp                       # the stream of a network camera
# model      = instar.in-8415
# url        = rtsp://192.0.2.20:554/livestream/11
# login_file =                            # one line, user:password, chmod 600; empty: logins/entrance
#                                         # in my-camera's state directory
# control    = instar                     # turns INSTAR's 2K+ series (IN-8415); it keeps its own presets
# web        = http://192.0.2.20
"""


# =========================================================================
# what the rest of the tool knows of a camera: two interfaces, a module each
# =========================================================================

Axis = Literal["pan", "tilt", "zoom", "focus", "preset"]    # preset: one the camera itself keeps
AXES: Final[tuple[Axis, ...]] = get_args(Axis)
TYPED: Final[tuple[Axis, ...]] = ("pan", "tilt", "zoom", "focus")   # as <axis>=<n>; a preset is typed by its name
Value = Union[float, str]       # a preset's number is a name, never near another one


@dataclass(frozen=True)
class Range:
    """What an axis takes, in the camera's own unit."""
    low: float
    high: float
    unit: str               # "" degrees over UVC, "%" of its range: printed, never converted
    auto: bool = False      # it also takes "auto": the camera focuses by itself
    to: str = ""            # the edge of the picture, turned, that a larger value looks to; "": not known


OPPOSITE: Final = {"left": "right", "right": "left", "top": "bottom", "bottom": "top"}      # the picture's edges
EDGES: Final = ("top", "right", "bottom", "left")      # clockwise: a quarter turn moves each to the next


def turned(edge: str, quarters: int) -> str:
    """Where EDGE of the picture is once that is turned clockwise by QUARTERS; "" stays."""
    return EDGES[(EDGES.index(edge) + quarters) % 4] if edge else ""


@dataclass(frozen=True)
class Pose:
    """Where a camera looks, or is to look. None: it has no such axis, cannot say, or stays as it is."""
    pan: float | None = None
    tilt: float | None = None
    zoom: float | None = None
    focus: float | Literal["auto"] | None = None
    preset: str | None = None   # the camera's own: its number, "none" when it stands at none

    def values(self) -> dict[Axis, Value]:
        """The axes that say something, in AXES' order."""
        said: dict[Axis, Value | None] = {"pan": self.pan, "tilt": self.tilt, "zoom": self.zoom, "focus": self.focus,
                                          "preset": self.preset}
        return {axis: value for axis, value in said.items() if value is not None}


@dataclass(frozen=True)
class Setting:
    """Something of the picture a camera lets be changed, as it stands now."""
    name: str
    value: float
    low: float
    high: float
    step: float             # it takes no smaller change
    usual: float            # what the camera calls its default
    auto: bool | None       # whether the camera sets it itself; None: it never does
    words: tuple[str, ...] = ()     # what each of its values means, from 0 on
    once: str = ""          # "": the camera takes a value now, else once that is so

    def next(self, up: bool) -> float:
        """Its value one press higher, or lower: a 50th of what it takes; a quarter where that spans hundreds, as light does."""
        if self.words:
            by = self.step
        elif self.low > 0 and self.high / self.low >= 100:
            by = max(self.step, round(self.value / 4))
        else:
            by = max(self.step, round((self.high - self.low) / 50 / self.step) * self.step)
        return min(self.high, max(self.low, self.value + (by if up else -by)))

    @property
    def now(self) -> str:
        """How it stands, in a word."""
        return "auto" if self.auto else self.words[int(self.value)] if 0 <= self.value < len(self.words) else number(self.value)

    @property
    def usual_now(self) -> bool:
        """Whether it stands at its default: what the camera can set itself, it does."""
        return self.value == self.usual if self.auto is None else self.auto

    @property
    def kept(self) -> Value:
        """How it stands, for a preset: "auto", one of its words, or its value."""
        return self.now if self.auto or 0 <= self.value < len(self.words) else self.value

    def read(self, said: Value) -> float | bool:
        """What `set` takes for SAID, a value as `kept` or as it is typed; ValueError: it has no such one."""
        words = [word.replace(" ", "-") for word in self.words]
        if str(said).replace(" ", "-") in words:
            return float(words.index(str(said).replace(" ", "-")))
        if said == "default" and self.auto is None:
            return self.usual
        if said in ("auto", "default") and self.auto is not None:
            return True
        if not re.fullmatch(r"-?\d+(\.\d+)?", str(said)) or not self.low <= float(said) <= self.high:
            raise ValueError(f"{self.name} takes " + (", ".join(words) or f"{number(self.low)} to {number(self.high)}")
                             + (" or auto" if self.auto is not None else ""))
        return float(said)

    def put_to(self, said: str) -> Setting:
        """It as it will be once it is set to SAID."""
        value = self.read(said)
        return dataclasses.replace(self, auto=True) if value is True else dataclasses.replace(self, value=value, auto=None if self.auto is None else False)

    def __str__(self) -> str:
        return f"{self.name} {self.now}" + ("" if self.words or self.auto or self.once else f" ({number(self.low)} to {number(self.high)})")


@dataclass(frozen=True)
class FilmJob:
    """How ffmpeg gets a camera's picture."""
    input_args: tuple[str, ...]         # ffmpeg's arguments up to and including -i
    stdin: str | None                   # what ffmpeg reads there: an address with its login
    secrets: tuple[str, ...]            # taken out of all ffmpeg says, as written and percent-encoded
    app: bool                           # macOS wants it run by MyCamera.app
    clock: Literal["uptime", "none"]    # what the `start:` in ffmpeg's log means


@dataclass(frozen=True)
class About:
    """What the config says of a picture, camera there or not."""
    source: str                         # the device's name, or the address
    size: tuple[int, int] | None        # as the camera sends it, not yet turned; None: it picks
    framerate: str                      # "": it picks
    model: str = ""                     # <manufacturer>.<model>; "": its module cannot know


class Picture(Protocol):
    def about(self) -> About: ...
    def absent(self) -> str | None:
        """Why it is not there, further lines being hints; None: it is there."""
        ...
    def job(self) -> FilmJob: ...


class SlowMo(Protocol):
    """A picture that can be taken faster, too."""
    def slow_mo(self) -> Picture | None:
        """It at its fastest; None: this camera has nothing faster."""
        ...


class AnySize(Protocol):
    """A picture whose size and rate can be chosen."""
    def at(self, size: str, framerate: str) -> Picture:
        """It at SIZE, WIDTHxHEIGHT, and with FRAMERATE pictures a second, "": as many as the camera picks."""
        ...


@dataclass(frozen=True)
class Plug:
    """How a camera is plugged in: the USB it runs at, 0: not known, and whether it is made for MORE than that."""
    usb: int = 0
    mbits: float = 0
    more: bool = False


class Plugged(Protocol):
    """A control that knows how its camera is plugged in."""
    def plug(self) -> Plug:
        """As it is now, asked of the camera."""
        ...


class ManySizes(Protocol):
    """A control that knows in which sizes the picture can come."""
    def modes(self) -> list[str]:
        """As Camera.mode has them, the largest first."""
        ...


class Control(Protocol):
    def ranges(self) -> dict[Axis, Range]:
        """What this camera can do, asked of the camera."""
        ...
    def pose(self) -> Pose:
        """Where it looks now, read from the camera."""
        ...
    def move(self, to: Pose) -> None:
        """Sends it; None axes stay as they are. It may return before the camera has arrived."""
        ...
    def correct(self, to: Pose) -> None:
        """Brings it nearer to TO once it stands still elsewhere, in the best way this camera has: `move`
        again, when there is no other. It may take a few calls."""
        ...
    def settings(self) -> list[Setting]:
        """What else of its picture can be changed, zoom and focus among it, as it stands now."""
        ...
    def set(self, name: str, value: float | bool) -> None:
        """The setting NAME to VALUE; True: the camera sets it itself from now on, False: it stays where it is."""
        ...
    def others(self) -> str:
        """Who else may turn this camera, for the reader of a warning."""
        ...
    def presets(self) -> Presets | None:
        """Those the camera keeps itself, when they can be set from here; None: my-camera keeps them."""
        ...


class PictureModule(Protocol):
    """picture_<kind>.py"""
    def make(self, section: Section) -> Picture: ...


class PluggedModule(Protocol):
    """A picture module that finds cameras by itself."""
    def plugged(self) -> Mapping[str, Mapping[str, str]]:
        """What is plugged in now: the name its machine has for each, and the section that would describe it."""
        ...


class ControlModule(Protocol):
    """control_<kind>.py; NEEDS, when it has one: the packages it imports, by pip's names."""
    def make(self, section: Section) -> Control: ...


# =========================================================================
# errors and output
# =========================================================================

WIDTH: Final = 100


class Err(Exception):
    """The tool's one failure: a 3-digit code that finds its source line, and hints for the reader."""

    def __init__(self, code: str, text: str, rc: int = 1, *hints: str) -> None:
        super().__init__(text)
        self.code = code
        self.text = text
        self.rc = rc
        self.hints = hints


def wrapped(line: str) -> str:
    """LINE in pieces of WIDTH characters, broken at spaces only: a path stays whole."""
    if len(line) <= WIDTH:
        return line
    start = re.match(r" *([->] )?", line)
    indent = start.end() if start and start.group(1) else len(line) - len(line.lstrip(" ")) + 2
    return textwrap.fill(line, WIDTH, subsequent_indent=" " * indent, break_long_words=False, break_on_hyphens=False)


class Out:
    """All that is printed. A log file gets every line, whatever the terminal is spared."""

    def __init__(self) -> None:
        self.quiet = self.verbose = self.debug = False
        self.log: Path | None = None
        self.phase = "before anything was done"     # what a Ctrl-C interrupts, and what it leaves

    def _put(self, text: str, stream: TextIO, shown: bool) -> None:
        if self.log:
            stamp = datetime.datetime.now().isoformat(" ", "milliseconds")
            with self.log.open("a", encoding="utf-8") as f:
                f.writelines(f"{stamp} {line}\n" for line in text.split("\n"))
        if shown:
            print(text, file=stream, flush=True)

    def say(self, line: str) -> None:
        self._put(wrapped(line), sys.stdout, not self.quiet)

    def part(self, text: str) -> None:
        """A piece of a line, as a question and its answer grow: for the screen only."""
        print(text, end="", flush=True)

    def table(self, rows: Sequence[Sequence[str]]) -> None:
        widths = [max(map(len, column)) + 2 for column in zip(*rows)]
        for row in rows:
            self._put("".join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip(), sys.stdout,
                      not self.quiet)

    def detail(self, line: str) -> None:
        self._put(wrapped(f"    > {line}"), sys.stdout, self.verbose)

    def note(self, line: str) -> None:
        """Something the tool does for itself: on stderr, no part of the result."""
        self._put(wrapped(line), sys.stderr, not self.quiet)

    def command(self, argv: Sequence[str], why: str) -> None:
        """-D: the command about to run, as it could be typed, and why it runs."""
        self._put(f" >>> {shlex.join(argv)}\n{wrapped(f'    > {why}')}", sys.stderr, self.debug)

    def heard(self, asked: str, said: str) -> None:
        """-D: what was asked of a camera over the network, and what it said."""
        self._put(f" ~~~ {asked}\n{wrapped(f'   ~ {said}')}", sys.stderr, self.debug)

    def trouble(self, line: str, hints: Iterable[str]) -> None:
        """An ERROR or a WARNING: always shown."""
        self._put("\n".join(wrapped(x) for x in (line, *(f"  - {hint}" for hint in hints))), sys.stderr, True)

    def warn(self, text: str, *hints: str) -> None:
        self.trouble(f"WARNING: {text}", hints)


OUT: Final = Out()


# =========================================================================
# small helpers
# =========================================================================

def program(name: str) -> str:
    """The path of the program NAME, as this PATH finds it."""
    found = shutil.which(name)
    if found is None:
        raise Err("001", f"{name} is not on the PATH", 1, f"PATH: {os.environ.get('PATH', '')}",
                  "ffmpeg: brew install ffmpeg; mpv: brew install mpv; open and codesign are macOS's own, in /usr/bin")
    return found


def run_tool(argv: Sequence[str], why: str, limit: float | None = 60) -> subprocess.CompletedProcess[str]:
    """ARGV run to its end, its output kept: a question to another program, answered in LIMIT seconds; None: work
    that takes what it takes."""
    OUT.command(argv, why)
    try:
        return subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace",
                              timeout=limit, check=False)
    except subprocess.TimeoutExpired as e:
        raise Err("002", f"{Path(argv[0]).name} did not end in {limit:.0f} s", 1, shlex.join(argv)) from e


class Ended(KeyboardInterrupt):
    """The signal SIGNUM asked this run to end: all that a Ctrl-C cleans up and keeps is, for it too."""

    def __init__(self, signum: int) -> None:
        super().__init__(signum)
        self.signum = signum


ENDING: Final = (signal.SIGTERM, signal.SIGHUP)         # a kill, a closed terminal


def end_by_signal() -> None:
    """From now on each of ENDING ends the run as a Ctrl-C does, once. One ignored from the start, as nohup has it, stays so."""
    def ended(signum: int, _frame: FrameType | None) -> None:
        for each in ENDING:
            signal.signal(each, signal.SIG_IGN)
        raise Ended(signum)
    for each in ENDING:
        if signal.getsignal(each) != signal.SIG_IGN:
            signal.signal(each, ended)


@contextlib.contextmanager
def undisturbed() -> Generator[None]:
    """Within it no Ctrl-C and none of ENDING is heard: for what is over in seconds and would lose something."""
    before = {each: signal.signal(each, signal.SIG_IGN) for each in (signal.SIGINT, *ENDING)}
    try:
        yield
    finally:
        for each, was in before.items():
            signal.signal(each, was)


def write_atomic(file: Path, content: str, mode: int) -> None:
    """FILE as CONTENT at MODE by temp file + rename: an interrupt leaves the old file or the new one."""
    temp = file.with_name(f"{file.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        temp.write_text(content, encoding="utf-8")
        temp.chmod(mode)
        temp.replace(file)
    finally:
        temp.unlink(missing_ok=True)


def user() -> str:
    return pwd.getpwuid(os.getuid()).pw_name


def modules() -> list[Path]:
    """The files of this tool beside its launcher."""
    return sorted([HERE / "my_camera.py", HERE / "quality.py", *HERE.glob("live_*.py"), *HERE.glob("picture_*.py"), *HERE.glob("control_*.py")])


def version_line() -> str:
    """The version, and 12 hex digits over the launcher and every module: all of them run."""
    digest = hashlib.sha256()
    for file in (Path(_launcher), *modules()):
        data = file.read_bytes()
        digest.update(len(data).to_bytes(8, "big") + data)
    build = digest.hexdigest()[:12]
    stamp = f"commit {SCRIPT_COMMIT}, build {build}" if SCRIPT_COMMIT else f"build {build}, unstamped"
    return f"{SCRIPT_NAME} {SCRIPT_VERSION} ({stamp})"


# =========================================================================
# the site, the state directory
# =========================================================================

@dataclass(frozen=True)
class Site:
    """The site's values for every tool; without a site file the neutral ones."""
    data_base_dir: str = "/var/db"
    log_base_dir: str = "/var/log"
    config_search_dir: str = ""
    config_offer_dir: str = ""
    config_offer_note: str = ""

    def state(self) -> Path:
        """Where films and presets are: this user's own."""
        return Path(self.data_base_dir) / user() / SCRIPT_NAME


def read_site() -> Site:
    """The site file: plain KEY="value" lines, parsed and never run. Not there: the neutral values.
    There but unreadable, a link to nothing included: an error, as the neutral values would keep this
    user's films apart from where the site has them."""
    try:
        text = _site_conf.read_text(encoding="utf-8")
    except FileNotFoundError as e:
        if os.path.lexists(_site_conf):
            raise Err("003", f"cannot read {_site_conf} (a link to nothing): the site's directories") from e
        return Site()
    except OSError as e:
        raise Err("004", f"cannot read {_site_conf} ({e.strerror}): the site's directories") from e
    names: dict[str, str] = {}
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.strip().startswith("#"):
            continue
        m = re.fullmatch(r'([A-Za-z_][A-Za-z0-9_]*)="([^"$`]*)"', line.strip())
        if m is None:
            raise Err("005", f'{_site_conf}:{n}: not a plain KEY="value" line')
        names[m.group(1)] = m.group(2)
    return Site(data_base_dir=names.get("DATA_BASE_DIR") or Site.data_base_dir,
                log_base_dir=names.get("LOG_BASE_DIR") or Site.log_base_dir,
                config_search_dir=names.get("CONFIG_SEARCH_DIR", ""),
                config_offer_dir=names.get("CONFIG_OFFER_DIR", ""),
                config_offer_note=names.get("CONFIG_OFFER_NOTE", ""))


def make_state(site: Site) -> Path:
    """The state directory, made when it is missing: readable by its user only."""
    state = site.state()
    if not state.is_dir():
        try:
            state.mkdir(mode=0o700)
        except OSError as e:
            raise Err("006", f"cannot make {state} ({e.strerror}): films and presets are kept there", 1,
                      f"as root: install -d -m 700 -o {user()} {state.parent}") from e
    return state


# =========================================================================
# the config: its cameras
# =========================================================================

NAME: Final = re.compile(r"\w[\w.-]*")
LABEL: Final = re.compile(r"\w[^\x00-\x1f\x7f=]*")        # a preset's; = would make it an axis to aim at
SIZE: Final = re.compile(r"([1-9]\d*x[1-9]\d*)(?:@([1-9]\d*))?")      # @: pictures a second
MODEL: Final = re.compile(r"[a-z0-9][a-z0-9-]*\.[a-z0-9][a-z0-9_.-]*")      # <manufacturer>.<model>
TRANSPOSE: Final[dict[str, tuple[str, ...]]] = {     # [camera] rotate, clockwise -> ffmpeg's arguments
    "": (), "90": ("-vf", "transpose=1"), "180": ("-vf", "hflip,vflip"), "270": ("-vf", "transpose=2")}


@dataclass(frozen=True)
class Login:
    """Where the login of a network camera is: a file of one line, user:password, for its user's eyes only."""
    camera: str
    file: Path

    def read(self) -> tuple[str, str]:
        """The user and the password. Read when it is needed: a camera without one stops no other."""
        try:
            with self.file.open(encoding="utf-8") as f:
                mode, text = os.fstat(f.fileno()).st_mode, f.read()
        except (OSError, UnicodeDecodeError) as e:
            raise Err("087", f"{self.camera}: cannot read its login, {self.file}: "
                             f"{e.strerror if isinstance(e, OSError) else 'it is no text'}", 1,
                      "one line in it, user:password. Write it in an editor, never on a command line:",
                      f"mkdir -p -m 700 {self.file.parent}", f"(umask 077; ${{EDITOR:-vi}} {self.file})") from e
        if mode & 0o077:
            raise Err("088", f"{self.camera}: others can read its login", 1, f"chmod 600 {self.file}")
        user_name, colon, password = text.rstrip("\r\n").partition(":")
        if not user_name or not colon or not password or "\n" in password:
            raise Err("089", f"{self.camera}: its login is not one line user:password", 1, f"in {self.file}")
        return user_name, password


@dataclass(frozen=True)
class Section:
    """One [camera <name>] section of the config."""
    camera: str
    values: Mapping[str, str]
    state: Path                 # the state directory, where what is kept for a camera has its place
    asked: set[str] = field(default_factory=set[str])

    def get(self, key: str) -> str:
        """KEY's value, "" when it is empty or not there."""
        self.asked.add(key)
        return self.values.get(key, "").strip()

    def bad(self, code: str, key: str, want: str) -> Err:
        """The error for a value of KEY that is not what is wanted."""
        value = re.sub("//.*@", "//***@", self.get(key))        # a login typed into an address
        return Err(code, f"[camera {self.camera}] {f'{key} = {value}: it takes' if value else f'needs {key} ='} {want}", 2)

    def login(self) -> Login:
        """The camera's login, in the file login_file names, else in logins/<camera>."""
        return Login(self.camera, Path(self.get("login_file") or self.state / "logins" / self.camera).expanduser())


@dataclass(frozen=True)
class Camera:
    name: str                   # the short one
    model: str                  # the other one it goes by: <manufacturer>.<model>
    rotate: str                 # a key of TRANSPOSE
    kind: str                   # its picture's
    picture: Picture
    control: Control | None     # None: it cannot turn
    needs: tuple[str, ...]      # the packages its modules import
    presets: Presets
    bounds: Mapping[Axis, Range] = field(default_factory=dict[Axis, Range])     # what `live -V` measures it by
    other: Picture | None = None    # the one for slow motion, and while SLOW_MO is on the everyday one; None: it has none
    slow_mo: bool = False
    missing: str = ""           # the mode its model is known for, when it does not offer that now

    def toggled(self) -> Camera:
        """It with slow motion on where that is off, and off where it is on."""
        if self.other is None:
            raise Err("099", f"{self.name}: it films no faster than it does", 1, f"slow-mo in [camera {self.name}] says how, where it can")
        return dataclasses.replace(self, picture=self.other, other=self.picture, slow_mo=not self.slow_mo)

    def mode(self) -> str:
        """The size its picture comes in, not turned, and how many a second, for a preset; "": the camera picks."""
        about = self.picture.about()
        return " ".join(filter(None, ("x".join(map(str, about.size)), about.framerate))) if about.size else ""

    def at(self, mode: str) -> Camera:
        """It with its picture in MODE, one that `mode` gave; "": as it is."""
        everyday = self.toggled() if self.slow_mo else self
        for its in (self, everyday, *([everyday.toggled()] if everyday.other else [])):
            if mode in ("", its.mode()):
                return its
        if not hasattr(self.picture, "at"):
            raise Err("106", f"{self.name}: the size of its picture cannot be chosen", 2)
        size, _, framerate = mode.partition(" ")
        return dataclasses.replace(everyday, picture=cast(AnySize, everyday.picture).at(size, framerate))

    def mode_of(self, typed: str) -> str:
        """The mode TYPED, <width>x<height> or that and @<pictures a second>, means; without that: as many as now, or as it has in that size."""
        its = SIZE.fullmatch(typed)
        if not its:
            raise Err("109", f"size={typed}: it takes WIDTHxHEIGHT, as the camera sends it, not turned; with @60 for 60 pictures a second", 2)
        everyday = (self.toggled() if self.slow_mo else self).picture.about().framerate
        most = next((rate for size, _, rate in (mode.partition(" ") for mode in ([] if its[2] else self.modes())) if size == its[1]), "")
        return " ".join(filter(None, (its[1], its[2] or min(filter(None, (everyday, most)), key=float, default=""))))

    def modes(self) -> list[str]:
        """Those its picture can come in, asked of the camera; none: not known."""
        return cast(ManySizes, self.control).modes() if hasattr(self.control, "modes") else []

    def rotated(self, rotate: str) -> Camera:
        """It with its picture turned by ROTATE instead; the edges its angles look to turn along."""
        quarters = (int(rotate or 0) - int(self.rotate or 0)) // 90
        return dataclasses.replace(self, rotate=rotate, bounds={
            axis: dataclasses.replace(its, to=turned(its.to, quarters)) for axis, its in self.bounds.items()})

    def ranges(self) -> dict[Axis, Range]:
        """What it can do, asked of the camera."""
        return self.control.ranges() if self.control else {}

    def shown_ranges(self) -> dict[Axis, Range]:
        """What `live -V` measures it by: the config's where it names one, in the camera's own unit."""
        return {axis: dataclasses.replace(self.bounds.get(axis, can), unit=can.unit) for axis, can in self.ranges().items()}

    def size(self) -> str:
        """The size of its pictures as the config has it, turned; "": the camera picks."""
        size = self.picture.about().size
        if size is None:
            return ""
        width, height = reversed(size) if self.rotate in ("90", "270") else size
        return f"{width}x{height}"


@dataclass(frozen=True)
class Config:
    files: tuple[str, ...]
    cameras: tuple[Camera, ...]
    default: Camera | None      # the one meant when none is named
    films: Path | None          # None: films/ in the state directory
    state: Path                 # the state directory
    named: bool = False         # the default is by the config's word
    plugged: tuple[Camera, ...] = ()    # of each camera plugged in, the first that films with it
    why: str = ""               # why another one than the config's is the default now

    def camera(self, name: str) -> Camera | None:
        """The one with the short NAME, else the first that is of this <manufacturer>.<model>, _ or . between the two."""
        wanted = name.lower()
        return next((c for c in self.cameras if c.name.lower() == wanted), None) or next(
            (c for c in self.cameras if c.model.replace("_", ".") == wanted.replace("_", ".")), None)

    def names(self) -> str:
        return f"cameras: {', '.join(c.name for c in self.cameras)}"


def config_search_paths(site: Site) -> list[Path]:
    """Where the config is looked for after $MY_CAMERA_CONFIG and --config; the first one there wins."""
    farm = [Path(site.config_search_dir) / f"{SCRIPT_NAME}{ext}" for ext in (".conf", "")]
    return [*(farm if site.config_search_dir else []), Path.home() / f".{SCRIPT_NAME}.conf",
            Path(f"/etc/{SCRIPT_NAME}.conf"), Path(f"/usr/local/etc/{SCRIPT_NAME}.conf")]


def site_layers(folder: str) -> list[Path]:
    """The config files in the site's config directory, the common one first: told apart by the tree a
    link there leads into, as either may be linked under the plain name."""
    common = own = None
    for name in (f"{SCRIPT_NAME}.conf.GLOBAL", f"{SCRIPT_NAME}.GLOBAL", f"{SCRIPT_NAME}.conf", SCRIPT_NAME):
        file = Path(folder) / name
        if not os.path.lexists(file):
            continue
        if name.endswith(".GLOBAL") or file.is_symlink() and "/global/" in os.readlink(file):
            common = common or file
        else:
            own = own or file
    return [file for file in (common, own) if file]


def no_config(site: Site) -> Err:
    """Says where a config can be written: only places that are searched, the most common one first."""
    offer: list[tuple[Path, str]] = []
    if site.config_search_dir and site.config_offer_dir not in ("", site.config_search_dir):
        offer.append((Path(site.config_offer_dir) / f"{SCRIPT_NAME}.conf", site.config_offer_note))
    searched = config_search_paths(site)
    offer += [(p, "") for p in (Path(f"/etc/{SCRIPT_NAME}.conf"), Path.home() / f".{SCRIPT_NAME}.conf")
              if p in searched]
    return Err("007", "no config: which cameras there are is yours to say. Write one, most common place first:", 1,
               *(f"{SCRIPT_NAME} --create-config > {p}" + (f"   ({note})" if note else "") for p, note in offer))


def config_files(site: Site, named: str) -> list[Path]:
    """The config file or files in effect: $MY_CAMERA_CONFIG, else NAMED (--config), else the search."""
    for source, file in (("$MY_CAMERA_CONFIG", os.environ.get("MY_CAMERA_CONFIG", "")), ("--config", named)):
        if file:
            if not os.path.lexists(file):
                raise Err("008", f"{source}: there is no {file}", 2)
            return [Path(file)]
    layers = site_layers(site.config_search_dir) if site.config_search_dir else []
    found = layers or [p for p in config_search_paths(site) if os.path.lexists(p)][:1]
    if not found:
        raise no_config(site)
    return found


def read_config(files: Sequence[Path], state: Path) -> Config:
    """The cameras FILES describe, read in this order, key by key: a later file's value wins. What is kept for them
    is below STATE."""
    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#",), default_section="")
    for file in files:
        try:
            parser.read_string(file.read_text(encoding="utf-8"), os.fspath(file))
        except (OSError, UnicodeDecodeError) as e:
            raise Err("010", f"cannot read the config {file}: {e}") from e
        except configparser.Error as e:
            raise Err("011", " ".join(str(e).split()), 2) from e
    own: dict[str, str] = {}
    found: list[Camera] = []
    for title in parser.sections():
        kind, _, name = title.partition(" ")
        if title == SCRIPT_NAME:
            own = dict(parser[title])
        elif kind == "camera" and NAME.fullmatch(name.strip()):
            found.append(make_camera(Section(name.strip(), parser[title], state)))
            if [c.name.lower() for c in found].count(found[-1].name.lower()) > 1:
                raise Err("071", f"[{title}]: there is a camera of this name; case makes no other", 2)
        else:
            raise Err("013", f"[{title}]: a section is [{SCRIPT_NAME}] or [camera <name>]", 2,
                      f"in {', '.join(map(str, files))}", "a name: letters, digits, _ . -")
    if odd := sorted(own.keys() - {"default", "films"}):
        raise Err("014", f"[{SCRIPT_NAME}] {odd[0]}: no such key; there are default and films", 2)
    if not found:
        raise Err("015", f"no [camera <name>] section in {', '.join(map(str, files))}", 2,
                  f"{SCRIPT_NAME} --create-config shows one")
    films = Path(own["films"]).expanduser() if own.get("films") else None
    if films and not films.is_absolute():
        raise Err("072", f"[{SCRIPT_NAME}] films = {films}: a whole path, from / or ~", 2)
    config = Config(tuple(map(str, files)), tuple(found), found[0] if len(found) == 1 else None, films, state)
    if name := own.get("default", ""):
        config = dataclasses.replace(config, default=config.camera(name), named=True)
        if config.default is None:
            raise Err("016", f"[{SCRIPT_NAME}] default = {name}: no such camera", 2, config.names())
    return config


def with_plugged(config: Config) -> Config:
    """CONFIG with what is plugged in now: a camera no section describes is there too, by its own name; and the only one plugged
    in is the default when the config names none, or one that is unplugged."""
    cameras, plugged, gone = list(config.cameras), list[Camera](), False
    for kind in kinds("picture"):
        module = importlib.import_module(f"picture_{kind}")
        if not hasattr(module, "plugged"):
            continue
        try:
            there = cast(PluggedModule, module).plugged()
        except Err:                                     # no such cameras on this machine; one that is asked for says why
            continue
        for device, values in there.items():
            its = next((c for c in cameras if c.kind == kind and device.startswith(c.picture.about().source)), None)
            if its is None:
                name = new_name(values["name"], cameras)
                its = offered(make_camera(Section(name, {key: value for key, value in values.items() if key != "name"}, config.state)))
                cameras.append(its)
            plugged.append(its)
        if config.default and config.default.kind == kind:
            gone = config.default.picture.absent() is not None
    config = dataclasses.replace(config, cameras=tuple(cameras), plugged=tuple(plugged))
    only = plugged[0] if len(plugged) == 1 else None
    if only in (None, config.default) or config.named and not gone:
        return config
    unplugged = f"; {config.default.name}, the usual one, is not there" if config.default and gone else ""
    return dataclasses.replace(config, default=only, why=f"the only camera plugged in{unplugged}")


def offered(camera: Camera) -> Camera:
    """CAMERA with a picture it offers now, in the size and the rate its model is known for if that is among them: plugged in
    at USB 2 an MX Brio has no 4K, and no 60 pictures a second at 1920x1080. For what it offers instead: the largest."""
    modes = list[tuple[str, int]]()
    with contextlib.suppress(Err, ImportError):         # it cannot be asked: what it is known for, then
        modes = [(size, int(rate)) for size, _, rate in (mode.partition(" ") for mode in camera.modes())]

    def nearest(its: Camera) -> Picture:
        size, _, rate = its.mode().partition(" ")
        fast = [one for one in modes if one[1] >= int(rate or 0)]
        if not size or not fast or any(one[0] == size for one in fast):
            return its.picture
        return cast(AnySize, its.picture).at(fast[0][0], rate)
    if not modes:
        return camera
    everyday = nearest(camera)
    return dataclasses.replace(camera, picture=everyday, other=nearest(camera.toggled()) if camera.other else None,
                               missing="" if everyday is camera.picture else camera.mode())


def new_name(name: str, cameras: Sequence[Camera]) -> str:
    """NAME for a camera no config section names, or that with a number when one of CAMERAS has it."""
    taken = {c.name.lower() for c in cameras}
    return next(its for n in itertools.count(1) if (its := name if n == 1 else f"{name}-{n}") not in taken)


def make_camera(section: Section) -> Camera:
    """The camera SECTION describes, its two modules found by their kinds."""
    rotate = section.get("rotate")
    if rotate not in TRANSPOSE:
        raise section.bad("017", "rotate", "90, 180 or 270, clockwise, or nothing")
    picture = cast(PictureModule, module_of("picture", section))
    turns = cast(ControlModule, module_of("control", section)) if section.get("control") else None
    needs = tuple(itertools.chain.from_iterable(getattr(m, "NEEDS", ()) for m in (picture, turns)))
    control = turns.make(section) if turns else None
    presets = control.presets() if control else None
    its = picture.make(section)
    model = section.get("model") or its.about().model or f"{section.get('control') or section.get('picture')}.{section.camera.lower()}"
    if not MODEL.fullmatch(model):
        raise section.bad("097", "model", "<manufacturer>.<model>, in small letters: logitech.reach")
    camera = Camera(section.camera, model, rotate, section.get("picture"), its, control, needs,
                    presets or OwnPresets(section.state / "presets" / section.camera), bounds_of(section) if control else {},
                    cast(SlowMo, its).slow_mo() if hasattr(its, "slow_mo") else None)
    if odd := sorted(section.values.keys() - section.asked):
        raise Err("019", f"[camera {section.camera}] {odd[0]}: no such key for this kind of camera", 2,
                  f"it takes {', '.join(sorted(section.asked))}")
    return camera


def bounds_of(section: Section) -> dict[Axis, Range]:
    """The range `live -V` measures SECTION's camera by: its keys pan and tilt."""
    found: dict[Axis, Range] = {}
    for axis in ("pan", "tilt"):
        if text := section.get(axis):
            said = re.fullmatch(rf"(-?\d+) to (-?\d+)(?:, *({'|'.join(OPPOSITE)}))?", text)
            if not said or int(said[1]) >= int(said[2]):
                raise section.bad("077", axis, f"<low> to <high>, and an edge: -80 to 80, right ({', '.join(OPPOSITE)})")
            found[axis] = Range(int(said[1]), int(said[2]), "", to=said[3] or "")
    return found


def module_of(role: Literal["picture", "control"], section: Section) -> object:
    """The module <ROLE>_<kind>.py of the kind SECTION names for ROLE."""
    kind = section.get(role)
    if kind not in kinds(role):
        raise section.bad("020", role, f"a kind of {role} there is: {', '.join(kinds(role))}")
    return importlib.import_module(f"{role}_{kind}")


def kinds(role: Literal["picture", "control"]) -> list[str]:
    """The kinds there are of ROLE: a module each."""
    return [file.stem[len(role) + 1:] for file in modules() if file.stem.startswith(f"{role}_")]


# =========================================================================
# the tool's own python environment, for the packages a camera's modules import
# =========================================================================

def needs_of(config: Config) -> tuple[str, ...]:
    """The packages the modules of CONFIG's cameras import."""
    return tuple(itertools.chain.from_iterable(c.needs for c in config.cameras))


def enter_venv(needs: Sequence[str]) -> None:
    """Runs this command line again inside the tool's own python environment when a camera NEEDS
    packages. It is made on first use, and again when a package or its python is missing: what was
    installed is written down last, so an interrupted setup is done over."""
    venv = Path.home() / ".python.venv" / SCRIPT_NAME
    if not needs or Path(sys.prefix).resolve() == venv.resolve():
        return
    python, installed = venv / "bin" / "python", venv / "installed"
    wanted = "\n".join(sorted(set(needs))) + "\n"
    if not (os.access(python, os.X_OK) and installed.is_file() and installed.read_text() == wanted):
        OUT.phase = f"while setting up {venv}: the next run does it over"
        OUT.note(f"  setting up {venv}, once ({', '.join(needs)}: some camera of the config needs it)")
        for argv, why in (([sys.executable, "-m", "venv", "--clear", os.fspath(venv)], "a python of its own"),
                          ([os.fspath(python), "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                            *needs], "the packages the cameras' modules import")):
            OUT.command(argv, why)
            r = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)
            if r.returncode != 0:
                raise Err("035", f"cannot set up {venv} [{r.returncode}]", 1, shlex.join(argv),
                          *(r.stderr or r.stdout).strip().splitlines()[-2:])
        write_atomic(installed, wanted, 0o644)
    os.execv(python, [os.fspath(python), "-I", _launcher, *sys.argv[1:]])


# =========================================================================
# poses: in words, in numbers, as presets
# =========================================================================

NEAR: Final = 1     # two readings this close are the same place: the Tiny 3 stops 1 degree off


def number(value: Value) -> str:
    return value if isinstance(value, str) else f"{round(value, 1) + 0:g}"      # + 0: never "-0"


def pose_text(pose: Pose, ranges: Mapping[Axis, Range]) -> str:
    """POSE as it is printed everywhere, each number with the unit RANGES gives its axis."""
    units = {axis: f" {r.unit}" for axis, r in ranges.items() if r.unit}
    return " ".join(f"{axis} {number(value)}{units.get(axis, '')}"
                    for axis, value in pose.values().items()) or "it does not say"


def pose_from(values: Mapping[str, object]) -> Pose:
    """The pose of VALUES, a number per axis or focus "auto"; ValueError names what is neither."""
    numbers: dict[str, float] = {}
    for axis, value in values.items():
        if axis not in TYPED:
            raise ValueError(f"there is no {axis}, there is {', '.join(TYPED)}")
        if (axis, value) == ("focus", "auto"):
            continue
        if not re.fullmatch(r"-?\d+(\.\d+)?", str(value)):
            raise ValueError(f"{axis}={value}: {axis} takes a number" + (" or auto" if axis == "focus" else ""))
        numbers[axis] = float(str(value))
    return Pose(numbers.get("pan"), numbers.get("tilt"), numbers.get("zoom"),
                "auto" if values.get("focus") == "auto" else numbers.get("focus"))


def apart(a: Pose, b: Pose) -> list[Axis]:
    """The axes on which A and B are in different places; one that either does not say is none."""
    ours, theirs = a.values(), b.values()
    far: list[Axis] = []
    for axis in AXES:
        if axis in ours and axis in theirs:
            x, y = ours[axis], theirs[axis]
            if x != y and (isinstance(x, str) or isinstance(y, str) or abs(x - y) > NEAR):
                far.append(axis)
    return far


def only(pose: Pose, axes: Iterable[Axis]) -> Pose:
    """POSE on AXES alone."""
    return dataclasses.replace(pose, **{axis: None for axis in set(AXES) - set(axes)})


def kept(was: Pose, now: Pose) -> Pose:
    """NOW, for a preset that was WAS: an axis still in its place keeps its number. A camera that stops 1
    degree off would else take the preset along by that degree at every save."""
    here, moved = now.values(), apart(was, now)
    same = {axis: value for axis, value in was.values().items() if axis in here and axis not in moved}
    return dataclasses.replace(now, **same)


def view_text(pose: Pose, ranges: Mapping[Axis, Range]) -> str:
    """Where POSE looks, whatever preset that is; "": it says only which preset."""
    return pose_text(view, ranges) if (view := only(pose, TYPED)).values() else ""


def look_text(pose: Pose, ranges: Mapping[Axis, Range]) -> str:
    """Where a camera looks, for `list`: with the preset, when it says that it stands at one."""
    at = f" (preset {pose.preset})" if pose.preset not in (None, "none") else ""
    return pose_text(only(pose, TYPED), ranges) + at


@dataclass(frozen=True)
class Preset:
    """What is kept of a camera under a number, with a label or without one (""). It sets what it holds, and leaves all else
    as it is. 0 is the number of none: a place typed."""
    number: int
    label: str
    pose: Pose                  # what turns the camera to it: its angles, or the preset the camera keeps
    settings: Mapping[str, Value] = field(default_factory=dict[str, Value])     # zoom and focus not among them
    mode: str = ""              # its picture's, as Camera.mode has it
    reset: bool = False         # every setting goes to its default first; typed, never kept

    def __str__(self) -> str:
        return f"{self.number or ''} {self.label}".strip()

    def names(self) -> list[str]:
        """What it holds, by name."""
        return [*self.pose.values(), *self.settings, *(["size"] if self.mode else [])]

    def sets(self) -> str:
        """What it sets, in a word or two for each."""
        if len(names := self.names()) <= 3 and not self.pose.preset:
            return ", ".join(names)
        return ", ".join(filter(None, ("view" if self.pose.values() or self.pose.preset else "", "settings" if self.settings else "", "size" if self.mode else "")))

    def text(self, ranges: Mapping[Axis, Range]) -> str:
        """What it holds, in words."""
        size, _, framerate = self.mode.partition(" ")
        return "; ".join(filter(None, (view_text(self.pose, ranges), ", ".join(f"{name} {number(value)}" for name, value in self.settings.items()),
                                       size + (f" at {framerate} fps" if framerate else ""))))


class Presets(Protocol):
    """One camera's presets, whoever keeps them."""
    KEPT: str = ""              # where, for the reader of `list`; "": by my-camera
    ROOM: range | None = None   # the numbers there are; None: any
    VIEW_ONLY: bool = False     # they hold where the camera looks, and nothing of how its picture is set

    def all(self) -> list[Preset]:
        """By their numbers."""
        ...

    def save(self, preset: Preset) -> None:
        """Keeps where the camera looks now, PRESET's pose, in place of the one that has its number."""
        ...

    def get(self, name: str) -> Preset | None:
        """The preset whose number NAME is, else whose label, however its case is typed: a camera's own page
        takes a number for a label too."""
        there = self.all() if name else []
        return next((p for said in ([str(p.number) for p in there], [p.label.lower() for p in there])
                     for p, called in zip(there, said) if called == name.lower()), None)

    def begun(self, name: str) -> list[Preset]:
        """Those whose label begins with NAME, for one that is too long to be typed."""
        return [preset for preset in self.all() if name and preset.label.lower().startswith(name.lower())]

    def free(self) -> int:
        """The lowest number none has."""
        taken = {preset.number for preset in self.all()}
        return next(number for number in itertools.count(1) if number not in taken)

    def names(self) -> str:
        """Them all, for a hint: a camera that does not say them is no second error."""
        try:
            return ", ".join(map(str, self.all())) or "none"
        except Err:
            return "not known"


@dataclass(frozen=True)
class OwnPresets(Presets):
    """Those my-camera keeps itself: a file each, so that saving one never touches another."""
    folder: Path

    def all(self) -> list[Preset]:
        found: list[Preset] = []
        for file in sorted(self.folder.iterdir()) if self.folder.is_dir() else []:
            if file.suffix == ".json":
                try:
                    values = cast("dict[str, object]", json.loads(file.read_text()))
                    label, mode, settings = str(values.pop("label")), str(values.pop("size", "")), cast("dict[str, object]", values.pop("settings", {}))
                    held = {name: value for name, value in settings.items() if isinstance(value, (int, float, str))}
                    if held.keys() != settings.keys():
                        raise ValueError("each of its settings is a number or a word")
                    found.append(Preset(int(file.stem), label, pose_from(values), held, mode))
                except (ValueError, AttributeError, KeyError, TypeError) as e:
                    raise Err("036", f"{file} is no preset: {e}", 1, "correct it, or remove it and save the view again") from e
        return sorted(found, key=lambda preset: preset.number)

    def save(self, preset: Preset) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        write_atomic(self.folder / f"{preset.number}.json",
                     json.dumps({"label": preset.label, **preset.pose.values(), **({"settings": dict(preset.settings)} if preset.settings else {}),
                                 **({"size": preset.mode} if preset.mode else {})}) + "\n", 0o600)


# =========================================================================
# turning: settle, arrive
# =========================================================================

POLL: Final = 0.2               # seconds between two readings
STILL_FOR: Final = 1.0          # this long the same reading: it stands still
SETTLE_LIMIT: Final = 10.0      # a camera nobody told to turn, before it is filmed all the same
ARRIVE_LIMIT: Final = 30.0      # at 4 s for 50 degrees the Tiny 3 takes 21 s for all its 260
CORRECTIONS: Final = 5          # one in eight of its turns stopped short; past tilt -59 it takes 2 or 3


class Clock(Protocol):
    def monotonic(self) -> float: ...
    def sleep(self, seconds: float, /) -> None: ...


@dataclass(frozen=True)
class Look:
    """Where a camera was last seen to look."""
    pose: Pose
    still: bool         # it had not moved for STILL_FOR
    took: float         # seconds from the start until it looked there


def settle(control: Control, limit: float, clock: Clock = time) -> Look:
    """Reads where CONTROL looks until that stays the same for STILL_FOR, for LIMIT seconds at most."""
    start = since = clock.monotonic()
    pose = control.pose()
    while True:
        now = clock.monotonic()
        if now - since >= STILL_FOR or now - start >= limit:
            return Look(pose, now - since >= STILL_FOR, since - start)
        clock.sleep(POLL)
        seen = control.pose()
        if seen != pose:
            pose, since = seen, clock.monotonic()


def arrive(control: Control, to: Pose, clock: Clock = time) -> Look:
    """Turns CONTROL to TO and says where it came to rest. An axis that is there already is told nothing,
    one that is not read back once; standing still elsewhere it is corrected, CORRECTIONS times.
    ARRIVE_LIMIT holds for all of it."""
    start = clock.monotonic()
    here = control.pose()
    away: list[Axis] = [*(axis for axis in to.values() if axis not in here.values()), *apart(here, to)]
    if away:
        control.move(only(to, away))
    corrections = 0
    while True:
        sent = clock.monotonic() - start
        look = settle(control, ARRIVE_LIMIT - sent, clock)
        look = dataclasses.replace(look, took=sent + look.took)
        far = apart(look.pose, to)
        if not look.still or not far or corrections == CORRECTIONS:
            return look
        control.correct(only(to, far))
        corrections += 1


def check_aim(camera: Camera, to: Preset) -> Control:
    """What turns CAMERA, once it is known to be able to look where TO does: asked of the camera. A preset is a view
    it had, so its motor gets there, also past the end it reports: the Tiny 3 says -90 and goes on."""
    if camera.control is None:
        raise Err("037", f"{camera.name} cannot turn", 2, f"[camera {camera.name}] control names nothing that turns it")
    can = camera.ranges()
    for axis, value in only(to.pose, TYPED).values().items():
        if axis not in can:
            raise Err("021", f"{camera.name} cannot {axis} [it reports: {' '.join(can) or 'nothing to set'}]", 2)
        if isinstance(value, str):                      # auto
            if not can[axis].auto:
                raise Err("038", f"{camera.name} cannot focus by itself [as it reports]", 2)
        elif not to.number and not can[axis].low <= value <= can[axis].high:
            raise Err("022", f"{camera.name}: {axis} {number(value)} is outside {range_text(can[axis])} [as it reports]", 2)
    return camera.control


def check_label(config: Config, presets: Presets, number: int, label: str) -> None:
    """The preset NUMBER can have LABEL: whoever types that then means it, and nothing else."""
    if not label:
        return
    if not LABEL.fullmatch(label) or label.isdecimal():
        raise Err("056", f"save: {label}: a preset is a number from 1 on, or a label that begins with a letter or a digit, has no = "
                         "in it, and is not digits alone", 2)
    if config.camera(label):
        raise Err("059", f"save: {label} is a camera: a preset takes another label", 2, config.names())
    if (other := presets.get(label)) and other.number != number:
        raise Err("079", f"save: {label} is the label of preset {other.number}: nothing was saved", 2,
                  f"presets: {presets.names()}")
    if not other and (begun := [preset for preset in presets.begun(label) if preset.number != number]):
        raise Err("120", f"save: {label}: preset {begun[0]} begins so: nothing was saved", 2,
                  f"save over it by its number, {begun[0].number}, or take another label")


GROUPS: Final = {"all": "where it looks, and how its picture is set", "view": "only where it looks: pan, tilt, zoom, focus",
                 "picture": "only how its picture is set, and its size"}


def to_hold(camera: Camera, control: Control, words: Sequence[str], was: Preset | None) -> dict[str, str]:
    """What a preset of CAMERA is to hold, by name, with the value WORDS give it, "": as it is now. A word is a name,
    <name>=<value> or one of GROUPS. None at all: what the preset it was held, else everything."""
    if camera.presets.VIEW_ONLY:
        if words not in ((), ("view",)):
            raise Err("107", f"save: {camera.name} keeps where it looks, and nothing else", 2, camera.presets.KEPT)
        return {}
    view = [axis for axis in TYPED if axis in camera.ranges()]
    settings = control.settings()
    picture = [s.name for s in settings if s.name not in TYPED and not s.once] + (["size"] if hasattr(camera.picture, "at") else [])
    groups = {"all": [*view, *picture], "view": view, "picture": picture}
    if not words:
        return {name: "" for name in groups["all"] if not was or name in was.names()}
    found: dict[str, str] = {}
    for word in words:
        name, given, value = word.partition("=")
        name = name.replace("-", " ").lower()
        if name in groups and not given:
            found = dict.fromkeys(groups[name], "") | found
        elif name in groups["all"] and bool(given) == bool(value):
            found[name] = value
        else:
            once = next((f"{s.name}: once {s.once}" for s in settings if s.name == name and s.once), "")
            raise Err("108", f"save: {word}: {once or 'nothing a preset holds'}", 2, f"{', '.join(GROUPS)}, or one or more of "
                      f"{', '.join(n.replace(' ', '-') for n in groups['all'])}, each alone or with =<value>",
                      "a label with spaces stands in quotes")
    if size := found.get("size"):
        camera.mode_of(size)
    return found


def given(camera: Camera, values: Mapping[str, str]) -> Preset:
    """What VALUES, by name, bring CAMERA to, under no number: each checked against what the camera takes."""
    try:
        to = Preset(0, "", pose_from({name: value for name, value in values.items() if name in TYPED}),
                    mode=camera.mode_of(values["size"]) if "size" in values else "")
    except ValueError as e:
        raise Err("053", f"{e}", 2) from e
    if to.pose.values():
        check_aim(camera, to)
    others = [name for name in values if name not in (*TYPED, "size")]
    there = {s.name: s for s in camera.control.settings()} if others and camera.control else {}
    settings: dict[str, Value] = {}
    for name in others:
        if name not in there:
            raise Err("112", f"{camera.name} has no {name} to set", 2, "it has " + ", ".join(
                n.replace(" ", "-") for n in dict.fromkeys((*camera.ranges(), *there, "size", "rotate"))))
        try:
            settings[name] = there[name].put_to(values[name]).kept
        except ValueError as e:
            raise Err("110", f"{e}", 2) from e
    return dataclasses.replace(to, settings=settings)


def asked_for(config: Config, camera: Camera, words: Sequence[str], verb: str) -> tuple[Camera, Preset | None]:
    """What WORDS after a camera ask for: one preset at most, and <name>=<value>, which goes before what the preset holds.
    CAMERA with its picture in that size and turned so, and what else it is to be brought to, if anything."""
    names = [word for word in words if "=" not in word]
    pairs = [(name.replace("-", " ").lower(), value) for name, _, value in (word.partition("=") for word in words if "=" in word)]
    if len(names) > 1:
        raise Err("050", f"{verb}: {names[1]}: one camera and one preset at most", 2, config.names(), *(
            f"a value is in one word: {name}={value}" for name, value in zip(words, words[1:]) if name in TYPED))
    if len({name for name, _ in pairs}) < len(pairs):
        raise Err("052", f"{verb}: {' '.join(words)}: each once", 2)
    to, values = preset_named(config, camera, names[0]) if names else None, dict(pairs)
    rotate = values.pop("rotate", None)
    if rotate is not None:
        if (rotate := "" if rotate == "0" else rotate) not in TRANSPOSE:
            raise Err("113", f"rotate={rotate}: 0, 90, 180 or 270, clockwise", 2)
        camera = camera.rotated(rotate)
    if (settings := values.pop("settings", "default")) != "default":
        raise Err("121", f"settings={settings}: only settings=default, which brings every setting to its default", 2)
    new = dataclasses.replace(given(camera, values), reset="settings" in dict(pairs))
    if to and to.pose.preset and new.pose.values():
        raise Err("054", f"{verb}: {camera.name} turns to its own preset, or to an angle, not both", 2)
    if to:
        new = dataclasses.replace(to, pose=dataclasses.replace(to.pose, **new.pose.values()), settings={**to.settings, **new.settings}, mode=new.mode or to.mode, reset=new.reset)
    return camera.at(new.mode), new if new.pose.values() or new.settings or new.reset else None


def as_saved(camera: Camera, hold: Mapping[str, str], now: Pose, settings: Sequence[Setting], was: Preset | None) -> Preset:
    """What HOLD names, of CAMERA as it is NOW and with its SETTINGS, or with the value HOLD gives; under no number yet."""
    asked = given(camera, {name: value for name, value in hold.items() if value and name != "size"})
    look = only(kept(was.pose, now) if was else now, [axis for axis in TYPED if axis in hold])
    found = {s.name: asked.settings.get(s.name, s.kept) for s in settings if s.name in hold and s.name not in TYPED}
    return Preset(0, "", dataclasses.replace(look, **asked.pose.values()), found, camera.mode() if "size" in hold else "")


def save_view(camera: Camera, control: Control, number: int, label: str, hold: Mapping[str, str], clock: Clock = time) -> None:
    """Keeps what HOLD names of CAMERA, once it stands still, as the preset NUMBER with LABEL, and says so."""
    OUT.phase, can, room = f"while {camera.name} came to rest: nothing was saved", camera.ranges(), camera.presets.ROOM
    if room and number not in room:
        raise Err("090", f"{camera.name} keeps presets {room[0]} to {room[-1]} only: nothing was saved", 2,
                  f"it has {camera.presets.names()}", "save over one of them by its number")
    look = settle(control, SETTLE_LIMIT, clock)
    if not look.still:
        raise Err("074", f"{camera.name} still turns after {SETTLE_LIMIT:.0f} s: nothing was saved", 1, control.others())
    if not look.pose.values():
        raise Err("058", f"{camera.name} cannot say where it looks: there is nothing to save")
    was = camera.presets.get(str(number))
    its = Preset(0, "", kept(was.pose, look.pose) if was else look.pose) if camera.presets.VIEW_ONLY else (
        as_saved(camera, hold, look.pose, control.settings(), was))
    now = dataclasses.replace(its, number=number, label=label)
    if size := hold.get("size"):
        now = dataclasses.replace(now, mode=camera.mode_of(size))
    camera.presets.save(now)
    before = ": ".join(filter(None, (was.label, was.text(can)))) or "without a label" if was else ""
    OUT.say(f"  {camera.name}: preset {now} = {now.text(can)}" + (f" (was: {before})" if was else ""))


def range_text(r: Range) -> str:
    return f"{number(r.low)} to {number(r.high)}" + (f" {r.unit}" if r.unit else "") + (" or auto" if r.auto else "")


def reset(camera: Camera, control: Control) -> None:
    """Brings every setting of CAMERA, zoom and focus among them, to what the camera calls its default, and says what each was;
    where it is turned to stays. A setting that did not go there is a WARNING."""
    OUT.phase = f"while the settings of {camera.name} went back to their defaults"
    before = {setting.name: setting for setting in control.settings()}
    if not before:
        raise Err("122", f"{camera.name}: nothing of it can be set from here", 2)
    for its in before.values():
        if not its.usual_now and not its.once:
            control.set(its.name, True if its.auto is not None else its.usual)
    now = control.settings()
    changed = [f"{its.name} {before[its.name].now} -> {its.now}" for its in now if not its.once and its.now != before[its.name].now]
    OUT.say(f"  {camera.name}: settings back to their defaults: {', '.join(changed) or 'they were there already'} [read back]")
    if other := [f"{its.name} {its.now}, not {'auto' if its.auto is not None else dataclasses.replace(its, value=its.usual).now}"
                 for its in now if not its.usual_now and not its.once]:
        OUT.warn(f"{camera.name}: not all is at its default: {'; '.join(other)}", control.others())


def go_to(camera: Camera, control: Control, to: Preset, *undone: str, clock: Clock = time) -> Pose:
    """Turns CAMERA to TO by what check_aim gave, and sets what else TO holds: where it then looks. Not there: `turn`'s error,
    with what stays UNDONE; a setting the camera does not take is a WARNING."""
    if to.reset:
        reset(camera, control)
    pose = turn(camera, control, to.pose, str(to), *undone, clock=clock) if to.pose.values() else steady(camera)
    if not to.settings:
        return pose
    by = f" (preset {to})" if to.number else ""
    OUT.phase = f"while {camera.name} was set{by}"
    before = {setting.name: setting for setting in control.settings()}
    for name, value in to.settings.items():
        if (its := before.get(name)) and its.kept != value:
            with contextlib.suppress(ValueError):       # said below: it stays as it is
                control.set(name, its.read(value))
    now = {setting.name: setting.kept for setting in control.settings()}
    if changed := [f"{name} {number(its.kept)} -> {number(now[name])}" for name, its in before.items()
                   if name in to.settings and now.get(name, its.kept) != its.kept]:
        OUT.say(f"  {camera.name}: {', '.join(changed)}{by} [read back]")
    else:
        OUT.say(f"  {camera.name}: its picture was set so already{by}")
    if other := [f"{name} {number(now[name]) if name in now else 'is not there'}, not {number(value)}"
                 for name, value in to.settings.items() if now.get(name) != value]:
        OUT.warn(f"{camera.name}: not all is as {f'preset {to} has it' if to.number else 'asked'}: {'; '.join(other)}", control.others())
    return pose


def turn(camera: Camera, control: Control, to: Pose, preset: str, *undone: str, clock: Clock = time) -> Pose:
    """Turns CAMERA to TO by what check_aim gave, saying so once it is there: where it then looks.
    Not there: the error, with what stays UNDONE."""
    can = camera.ranges()
    OUT.phase = f"while {camera.name} was turning: it goes on to {pose_text(to, can)}"
    look = arrive(control, to, clock)
    off = apart(look.pose, to)
    if off or not look.still:
        off = off or list(to.values())
        raise Err("018", f"{camera.name} did not arrive: wanted {pose_text(only(to, off), can)}, "
                         f"{'it stands at' if look.still else 'it still moves, at'} "
                         f"{pose_text(only(look.pose, off), can)}", 1, *undone, control.others(),
                  *(["or two of its presets hold the same view: it names only one of them"] if "preset" in off else []))
    read = look.pose.values()
    back = ", ".join(("preset " if axis == "preset" else "") + number(read[axis]) for axis in to.values() if axis in read)
    unread = " ".join(axis for axis in to.values() if axis not in read)
    said = [*([f"read back: {back}"] if back else []), *([f"{unread} not read back"] if unread else []),
            f"{look.took:.1f} s"]
    OUT.say(f"  {camera.name}: {view_text(to, can) or view_text(look.pose, can)}" + (f" (preset {preset})" if preset else "")
            + f" [{'; '.join(said)}]")
    return look.pose


def steady(camera: Camera) -> Pose:
    """Where CAMERA looks once it stands still: some turn when their picture opens. It is filmed all the
    same when that is not known, or it still turns after SETTLE_LIMIT: a WARNING says so."""
    OUT.phase = f"while {camera.name} came to rest: nothing was taken"
    try:
        if camera.control is None or not camera.control.ranges():
            return Pose()
        look = settle(camera.control, SETTLE_LIMIT)
    except Err as e:
        OUT.warn(f"{camera.name}: where it looks is not known: {e.text}", *e.hints)
        return Pose()
    if not look.still:
        OUT.warn(f"{camera.name} still turns after {SETTLE_LIMIT:.0f} s: taken all the same", camera.control.others())
    return look.pose


def say_turned(camera: Camera, began: Pose) -> None:
    """A WARNING when CAMERA looks elsewhere than when its film BEGAN."""
    if camera.control is None or not began.values():
        return
    try:
        now = camera.control.pose()
    except Err as e:
        OUT.warn(f"{camera.name}: whether it turned during the film is not known: {e.text}", *e.hints)
        return
    if far := apart(began, now):
        was, now_at = began.values(), now.values()
        OUT.warn(f"{camera.name} turned during the film: "
                 + ", ".join(f"{axis} {number(was[axis])} -> {number(now_at[axis])}" for axis in far),
                 camera.control.others())


# =========================================================================
# recording: ffmpeg in a script of its own, for a still, a film and a live picture alike
# =========================================================================

STILL: Final = ("-r", "5", "-update", "1", "-atomic_writing", "1", "-q:v", "2")   # the last whole picture stays
# zerolatency: x264 else holds back the first pictures, 3 s of them at 5 fps, and the count this waits for
FILM: Final = ("-fps_mode", "vfr", "-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency", "-crf", "20", "-pix_fmt", "yuv420p",
               "-c:a", "aac", "-b:a", "96k")
# vfr: `tee` cannot say that an MP4 takes pictures as they come, and a Mac's camera counts as one of 1000000 a second: those
# it does not send would be made up
# written in pieces of a second and made one whole at its end: a plain MP4 has its index there alone, so nothing could be
# seen of a film while it ran, nor after a power cut
MP4: Final = "f=mp4:movflags=+hybrid_fragmented:frag_duration=1000000:flush_packets=1"
# passthrough: ffmpeg takes a Mac's camera for one of 1000000 pictures a second and else stands at the first
LIVE: Final = ("-an", "-fps_mode", "passthrough", "-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency",
               "-crf", "20", "-pix_fmt", "yuv420p", "-g", "30")
# blocksize: into a pipe that is read as it fills, macOS lets a larger piece wait for ever
# onfail: the window is closed, and a film may still be taken from its picture
PIPE: Final = "f=mpegts:blocksize=4096:onfail=ignore"
WHOLE_SECONDS: Final = ("-force_key_frames", "expr:gte(t,n_forced)")        # a picture can be shared in pieces that begin with one
Kind = Literal["still", "film", "live", "measure"]
KINDS: Final[Mapping[Kind, tuple[str, tuple[str, ...], str]]] = {     # the file's extension, how it is encoded, and by
    "still": ("jpg", STILL, ""), "film": ("mp4", FILM, MP4), "live": ("ts", LIVE, PIPE),      # what muxer, when it is shared
    "measure": ("none", ("-an", "-fps_mode", "passthrough", "-f", "null"), "")}
SETTLED: Final = 2.0            # seconds of picture until exposure and focus are right; a film's tail
FIRST_PICTURE_LIMIT: Final = 120.0      # someone may have to find the dialog on this Mac's screen
SLOW_PICTURE: Final = 6         # seconds until a wait is explained: waking takes the Tiny 3 about 4
KILL_AFTER: Final = 10          # seconds ffmpeg gets to finish its file
_COUNTED = re.compile(r"frame=\s*[1-9]")
_START = re.compile(r"^Input #0, .*?\bstart: ([0-9]+(?:\.[0-9]+)?)", re.DOTALL | re.MULTILINE)
_SIZE = re.compile(r"^Output #0, .*?\bVideo: .*?\b(\d{2,5}x\d{2,5})\b", re.DOTALL | re.MULTILINE)
_MODE_LINE = re.compile(r"\d+x\d+@|Selected pixel format|Overriding selected")
_FAILURE = re.compile(r"\b(error|invalid|unrecognized|no such|cannot|could not|not supported|not permitted|not found"
                      r"|failed|refused|denied|unauthorized|timed out|impossible)\b", re.IGNORECASE)


def uptime() -> float:
    """Seconds of this Mac's uptime: the clock macOS stamps a camera's pictures with."""
    return time.clock_gettime(time.CLOCK_UPTIME_RAW)


def job_script(ffmpeg: Sequence[str], base: Path) -> str:
    """The dash script that runs FFMPEG until <base>.stop is there or this process is gone, and then
    writes its exit status into <base>.ended. A TERM lets ffmpeg finish its file; one still running
    KILL_AFTER seconds later is killed. All it says goes into <base>.pipe, which this process reads."""
    return f"""#!/bin/dash
# {SCRIPT_NAME}'s job: one still, film or live picture
B={shlex.quote(os.fspath(base))}
trap '' PIPE                            # nobody reads any more: ffmpeg still finishes its file
kill -0 {os.getpid()} 2> /dev/null || exit 0    # ...and here the pipe would wait for a reader for ever
exec 3<&0 > "$B.pipe" 2>&1
{shlex.join(ffmpeg)} <&3 &
F=$!
n=0
while kill -0 "$F" 2> /dev/null; do
	if [ "$n" -gt 0 ] || [ -e "$B.stop" ] || ! kill -0 {os.getpid()} 2> /dev/null; then
		n=$((n + 1))
		[ "$n" -eq 1 ] && kill -TERM "$F"
		if [ "$n" -eq {KILL_AFTER * 5} ]; then
			echo "ffmpeg hung {KILL_AFTER} s after its TERM: killed"
			kill -KILL "$F"
		fi
	fi
	sleep 0.2
done
wait "$F"
echo "$?" > "$B.ended.tmp"
mv "$B.ended.tmp" "$B.ended"
"""


def without(secrets: Iterable[str], line: str) -> str:
    """LINE with every one of SECRETS taken out, as written and percent-encoded."""
    forms = {form for s in secrets if s for form in (s, urllib.parse.quote(s), urllib.parse.quote(s, safe=""))}
    for form in sorted(forms, key=len, reverse=True):
        line = line.replace(form, "***")
    return line


def failure_in(lines: Iterable[str]) -> str:
    """The first of ffmpeg's LINES that says what went wrong, not one of the modes it then lists; "": none."""
    for line in lines:
        body = re.sub(r"^\[[^\]]+ @ 0x[0-9a-fA-F]+\]\s*", "", line).strip()
        if _FAILURE.search(body) and not _MODE_LINE.match(body):
            return body
    return ""


@dataclass(frozen=True)
class Taken:
    """A finished still or film."""
    path: Path
    text: str           # its line for the reader: path, bytes, picture size, ffmpeg's exit status


class Recording:
    """One still or film being taken: ffmpeg runs from `with` on. finish() ends it and keeps the file;
    left without, it is ended too and leaves nothing -- but the log, when ffmpeg was at fault.

    Beside the picture, by its <base>: .log stays; .job, .pipe, .stop, .ended and the picture under
    way, .part, go. A live picture's .part is a pipe: whoever shows it reads it there.

    A camera that another my-camera has open is left to that one: its picture is taken from there, `others` then."""

    def __init__(self, camera: Camera, job: FilmJob, app: Path | None, state: Path, films: Path, kind: Kind, filters: str = "", reads: bool = True) -> None:
        self._camera, self._job, self._app, self._filters = camera, job, app, filters
        self._kind: Kind = kind
        self._ext = KINDS[kind][0]
        self._share, self._reads = Share(state, camera.name), reads and kind != "measure"
        self.others: Opened | None = None               # who has the camera, when it is not this one
        self._films = films
        self._lines: list[str] = []
        self._counted = threading.Event()               # the first picture
        self._listener = threading.Thread(target=self._listen, daemon=True)
        self._keep_log = False                          # when the recording is given up
        self._zero = 0.0                                # the film's beginning, on uptime()'s clock
        self.exact = False                              # ...as ffmpeg said it, not as seen from here
        self.began = datetime.datetime.now()

    def _day(self, now: datetime.datetime) -> Path:
        """The folder for what is taken NOW: made when it is not there."""
        day = self._films / now.strftime("%Y-%m-%d")
        day.mkdir(parents=True, exist_ok=True)
        return day

    def _claim(self) -> Path:
        """<films>/<day>/<time>-<camera>, or -2 and so on when that is taken; its pipe is made."""
        now = datetime.datetime.now()
        try:
            day = self._day(now)
            for n in itertools.count(1):
                base = day / (now.strftime("%H%M%S-") + self._camera.name + (f"-{n}" if n > 1 else ""))
                if not any(day.glob(f"{base.name}.*")):
                    with contextlib.suppress(FileExistsError):
                        os.mkfifo(f"{base}.pipe", 0o600)
                        return base
        except OSError as e:
            raise Err("039", f"cannot write below {self._films}: {e.strerror}") from e
        raise AssertionError("count() ends")

    def file(self, ext: str) -> Path:
        return Path(f"{self._base}.{ext}")

    def part(self) -> Path:
        """The picture under way."""
        return self.file(f"part.{self._ext}")

    def beside(self, ext: str) -> Path:
        """Where something kept of the live picture goes: named as a film that begins now."""
        now = datetime.datetime.now()                   # maybe the day after the live picture began
        try:
            day, name = self._day(now), now.strftime("%H%M%S-") + self._camera.name
        except OSError as e:
            raise Err("095", f"cannot write below {self._films}: {e.strerror}") from e
        for n in itertools.count(1):
            base = name + (f"-{n}" if n > 1 else "")
            if not any(day.glob(f"{base}.*")):
                return day / f"{base}.{ext}"
        raise AssertionError("count() ends")

    def _open(self) -> None:
        """Gets the camera, or the picture of the my-camera that has it."""
        name = self._camera.name
        OUT.phase = f"while {name} was in use: nothing was taken"
        mine = Opened(self._kind, self._camera.mode(), self._camera.rotate, bool(KINDS[self._kind][2]))
        its = self.others = self._share.enter(mine, self._reads, lambda its: OUT.say(
            f"  {name}: waits until `{SCRIPT_NAME} {'quality' if its.by == 'measure' else its.by}` is done with it"))
        if its is None:
            return
        said = [f"  {name}: `{SCRIPT_NAME} {its.by}` has it open"]
        if its.mode != mine.mode:
            said.append(f", in {its.mode or 'the size the camera picks'}, not {mine.mode or 'that'}")
        OUT.say("".join(said) + ": the picture is taken from there")
        if self._kind == "film" and its.by == "live":
            OUT.warn(f"{name}: the film has no sound: a live picture has none", "close that first for one with sound")
        self._job, self._app = FilmJob(self._share.input(), None, (), app=False, clock="none"), None

    def _command(self) -> list[str]:
        """What ffmpeg is run with."""
        turned = (int(self._camera.rotate or 0) - int(self.others.rotate or 0 if self.others else 0)) % 360
        _, encode, muxer = KINDS[self._kind]
        sound = ["-map", "0:a:0?"] if self._kind == "film" else []
        return [program("ffmpeg"), "-nostdin", "-hide_banner", *self._job.input_args, *(["-map", "0:v:0", *sound] if muxer else []),
                *(("-vf", self._filters) if self._filters else TRANSPOSE[f"{turned or ''}"]), *encode,
                *([*WHOLE_SECONDS, *tee((muxer, self.part()), *([] if self.others else [self._share.output()]))] if muxer else ["-y", os.fspath(self.part())])]

    def needed(self) -> bool:
        """Whether another my-camera films this picture, or takes a still of it."""
        return self.others is None and self._share.read()

    def __enter__(self) -> Recording:
        try:
            self._open()
            self._base = self._claim()
        except BaseException:
            self._share.leave(self.others is None)
            raise
        script = self.file("job")
        if self._kind == "live":
            os.mkfifo(self.part(), 0o600)
        ffmpeg = self._command()
        script.write_text(job_script(ffmpeg, self._base), encoding="utf-8")
        argv = [*([program("open"), "-n", "-W", os.fspath(self._app), "--args"] if self._app else ["/bin/dash"]), os.fspath(script)]
        OUT.command(ffmpeg, f"by {script}, until {self.file('stop').name} is there beside it")
        OUT.command(argv, "macOS gives the camera to an app that `open` started, never to a shell"
                    if self._job.app else "out of reach of this terminal's Ctrl-C, which is for the command")
        self._listener.start()
        self._asked = uptime()
        self._starter = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.PIPE, text=True, errors="replace", start_new_session=True)
        with contextlib.suppress(BrokenPipeError), cast(TextIO, self._starter.stdin) as stdin:
            stdin.write(self._job.stdin or "")
        return self

    def __exit__(self, kind: type[BaseException] | None, error: BaseException | None,
                 trace: TracebackType | None) -> None:
        name = self._camera.name
        try:
            if error is None and self._kind == "live" and self.others is None and self._ended() is None:
                OUT.phase = f"while another {SCRIPT_NAME} took {name}'s picture from here: that has ended too"
                self._share.wait_until_unread(lambda: OUT.say(
                    f"  {name}: stays open until the film or still that another {SCRIPT_NAME} takes of it is done"))
        finally:
            self._clear_up()

    def _clear_up(self) -> None:
        self._end()
        self._share.leave(self.others is None)
        for ext in (f"part.{self._ext}", f"part.{self._ext}.tmp", "job", "pipe", "stop", "ended", *([] if self._keep_log else ["log"])):
            self.file(ext).unlink(missing_ok=True)
        with contextlib.suppress(OSError):              # not empty: other films of the day
            self._base.parent.rmdir()

    def _listen(self) -> None:
        """What ffmpeg says, line by line as it says it, the secrets taken out before anything is kept."""
        def note(line: bytes) -> None:
            text = without(self._job.secrets, line.decode("utf-8", "replace"))
            self._lines.append(text)
            log.write(text + "\n")
            log.flush()
            if _COUNTED.search(text):
                self._counted.set()
        with self.file("pipe").open("rb", buffering=0) as pipe, self.file("log").open("w", encoding="utf-8") as log:
            rest = b""
            while piece := pipe.read(65536):
                *lines, rest = re.split(rb"[\r\n]+", rest + piece)
                for line in lines:
                    note(line)
            if rest:
                note(rest)

    def _ended(self) -> str | None:
        """ffmpeg's exit status once it has ended; "-" when its script never got to say one."""
        gone = self._starter.poll() is not None         # asked first: its last act is to write the file
        try:
            return self.file("ended").read_text().strip()
        except FileNotFoundError:
            return "-" if gone else None

    def _end(self) -> str:
        """Ends ffmpeg, waits for it and for the last it said; its exit status."""
        self.file("stop").touch()
        limit = uptime() + KILL_AFTER + 5
        while (rc := self._ended()) is None and uptime() < limit:
            time.sleep(0.05)
        self._hear_out()
        return rc or "-"

    def _hear_out(self) -> None:
        """Waits until all that was said is in the log. The pipe is opened once more: a script that
        never started leaves the listener waiting for a writer."""
        with contextlib.suppress(OSError):
            os.close(os.open(self.file("pipe"), os.O_WRONLY | os.O_NONBLOCK))
        self._listener.join(5)

    def _evidence(self) -> list[str]:
        """What ffmpeg, or what was to start it, said went wrong; and the log, which now stays."""
        self._hear_out()
        self._keep_log = True
        said = "" if self._starter.poll() is None else cast(TextIO, self._starter.stderr).read().strip()
        return [*filter(None, (failure_in(self._lines), said)), f"all ffmpeg said: {self.file('log')}"]

    def wait_first_picture(self, given_up: Callable[[], bool] = lambda: False) -> bool:
        """Waits until a picture is counted: a camera's sound may come seconds before. GIVEN_UP is asked again and
        again: once it is so, or an error it raises, ends the wait. Whether a picture came."""
        name = self._camera.name
        OUT.phase = f"while waiting for {name}'s first picture: none was taken"
        told = False
        while not self._counted.wait(0.1):
            if given_up():
                return False
            waited = uptime() - self._asked
            if (rc := self._ended()) is not None:
                hints = self._evidence()
                if not self._counted.is_set():          # else it came with the last it said
                    if given_up():
                        return False
                    raise Err("040", f"{name}: no picture, ffmpeg ended before the first one [{rc}]", 1, *hints)
            elif waited > FIRST_PICTURE_LIMIT:
                self._end()
                raise Err("041", f"{name}: no picture after {FIRST_PICTURE_LIMIT:.0f} s", 1, *self._evidence(),
                          *(["does a dialog on this Mac's screen ask to allow the camera?"] if self._job.app else []))
            elif waited > SLOW_PICTURE and not told:
                OUT.say(f"  {name}: waiting for its first picture" + (
                    " -- a first film asks on this Mac's screen to allow camera and microphone for MyCamera"
                    if self._job.app else ""))
                told = True
        now = uptime() - self.late()
        said = _START.search("\n".join(self._lines)) if self._job.clock == "uptime" else None
        self._zero = float(said.group(1)) if said else now
        self.exact = said is not None and self._asked - 1 <= self._zero <= now
        if not self.exact:
            self._zero = now
        self.began = datetime.datetime.now() - datetime.timedelta(seconds=now - self._zero)
        return True

    def late(self) -> float:
        """How many seconds the picture may be behind the camera."""
        return LATE if self.others else 0

    def said(self) -> Sequence[str]:
        """What ffmpeg has said so far, line by line."""
        return self._lines[:]

    def at(self) -> float:
        """Where the film is now, in seconds from its beginning."""
        return uptime() - self._zero

    def stamp(self, at: float) -> str:
        """AT as it is printed; "about" when the film's beginning is only known as seen from here."""
        return f"{'' if self.exact else 'about '}+{at:.1f} s"

    def run_for(self, seconds: float) -> bool:
        """Lets SECONDS more be taken; False: ffmpeg ended before."""
        end = uptime() + seconds
        while (left := end - uptime()) > 0 and self._ended() is None:
            time.sleep(min(left, 0.1))
        return self._ended() is None

    def ended_at(self) -> float | None:
        """Where the film ended by itself; None: it goes on."""
        if self._ended() is None:
            return None
        with contextlib.suppress(FileNotFoundError):
            return self.at() - (time.time() - self.file("ended").stat().st_mtime)
        return self.at()

    def why_ended(self) -> tuple[str, str]:
        """ffmpeg's exit status, and what it said went wrong; the log stays."""
        self._hear_out()
        self._keep_log = True
        return self._ended() or "-", failure_in(self._lines) or f"see {self.file('log')}"

    def finish(self) -> Taken:
        """Ends the recording and keeps its file, whatever Ctrl-C comes meanwhile."""
        part, path = self.part(), self.file(self._ext)
        with undisturbed():
            rc = self._end()
            if part.is_file() and part.stat().st_size:
                part.replace(path)
        if not path.is_file():
            raise Err("042", f"{self._camera.name}: ffmpeg wrote no picture [{rc}]", 1, *self._evidence())
        self._keep_log = True
        size = path.stat().st_size
        turned = _SIZE.search("\n".join(self._lines))
        OUT.detail(f"all ffmpeg said: {self.file('log')}")
        return Taken(path, f"  {self._camera.name}: {path} ("
                     + (f"{size / 1e6:.1f} MB" if size >= 1e6 else f"{size / 1e3:.0f} KB")
                     + (f", {turned.group(1)}" if turned else "") + f", ffmpeg [{rc}])")


@dataclass(frozen=True)
class Take:
    """What to record: a still, or a film of SECONDS, or of a COMMAND's run."""
    camera: Camera
    to: Preset | None = None
    seconds: int = 0
    command: tuple[str, ...] = ()


def mac_app(state: Path) -> Path:
    """The app a Mac's camera needs; said when it had to be built."""
    from picture_macos import camera_app
    app, why = camera_app(state)
    if why:
        OUT.say(f"  built {app}")
        OUT.say(f"    ({why}; signed ad hoc)")
    return app


def run_command(camera: Camera, command: Sequence[str]) -> int:
    """COMMAND run on this terminal to its end: its exit status, 128+N for a signal N. A Ctrl-C is the
    command's, which shares the terminal; here it only says that the film goes on."""
    def on_int(_signum: int, _frame: FrameType | None) -> None:
        with contextlib.suppress(OSError):
            os.write(2, f"\n  {camera.name}: Ctrl-C went to the command; it is filmed until it ends\n".encode())
    OUT.command(command, "what is filmed")
    before = signal.signal(signal.SIGINT, on_int)
    try:
        rc = subprocess.Popen(command).wait()
        return 128 - rc if rc < 0 else rc
    except OSError as e:
        raise Err("046", f"film: cannot start {command[0]}: {e.strerror}", 127) from e
    finally:
        signal.signal(signal.SIGINT, before)


def film_command(rec: Recording, take: Take) -> tuple[str, int]:
    """Films TAKE's command, and SETTLED seconds more: when in the film it ran, and its exit status."""
    what = f"`{shlex.join(take.command)}`"
    start = rec.at()
    rc = run_command(take.camera, take.command)
    end = rec.at()
    if (ended := rec.ended_at()) is not None:
        why, reason = rec.why_ended()
        OUT.warn(f"{take.camera.name}: the film ended at {rec.stamp(ended)}, before {what} did (ffmpeg [{why}])",
                 reason)
    rec.run_for(SETTLED + rec.late())
    return f"{what} ran from {rec.stamp(start)} to {rec.stamp(end)} of the film, rc {rc}", rc


def film_seconds(rec: Recording, take: Take) -> int:
    """Films TAKE's seconds, and SETTLED more: 0, or 1 for a film that ended before."""
    if rec.run_for(take.seconds):
        rec.run_for(SETTLED + rec.late())
        return 0
    why, reason = rec.why_ended()
    OUT.warn(f"{take.camera.name}: the film ended at {rec.stamp(rec.ended_at() or 0)}, before its "
             f"{take.seconds} s were over (ffmpeg [{why}])", reason)
    return 1


def opening(camera: Camera, site: Site, films: Path | None, kind: Kind = "still",
            filters: str = "", reads: bool = True) -> Recording:
    """CAMERA's picture, ready for `with` to open it. It is opened for a turn and for `save` too, and
    then nothing of it is kept: asleep, the Tiny 3 ignores every turn and says it looks where it sleeps.
    READS: it may be the picture of another my-camera that has the camera open."""
    if absent := camera.picture.absent():
        reason, *hints = absent.split("\n")
        raise Err("012", f"{camera.name}: {reason}", 1, *hints)
    job = camera.picture.job()
    state = make_state(site)
    return Recording(camera, job, mac_app(state) if job.app else None, state, films or state / "films", kind, filters, reads)


def record_still(take: Take, site: Site, films: Path | None) -> int:
    """Takes a still once the camera has arrived. When it was to come from the picture of a my-camera that ends meanwhile,
    the camera is opened here for it."""
    camera, turning = take.camera, check_aim(take.camera, take.to) if take.to else None
    for reads in (True, False):
        with opening(camera, site, films, reads=reads) as rec:
            rec.wait_first_picture()
            if take.to and turning:
                go_to(camera, turning, take.to, "nothing was taken")
            else:
                steady(camera)
            OUT.phase = f"while {camera.name} was taking the still: nothing was kept"
            if rec.run_for(SETTLED + rec.late()):
                OUT.say(rec.finish().text)
                return 0
            if not rec.others:
                rc, why = rec.why_ended()
                raise Err("044", f"{camera.name}: ffmpeg ended before the still was taken [{rc}]", 1, why)
    raise AssertionError("a camera that is open here gives a still or an error")


def record(take: Take, site: Site, films: Path | None) -> int:
    """Films it: 0, or the exit status of its command. The picture is opened first, then the camera
    turned, and only when it has arrived the command is started."""
    camera, name = take.camera, take.camera.name
    if take.command and not shutil.which(take.command[0]):
        raise Err("043", f"film: there is no command {take.command[0]}", 127)
    ready = opening(camera, site, films, "film")
    turning = check_aim(camera, take.to) if take.to else None
    what = f"`{shlex.join(take.command)}`"
    with ready as rec:
        rec.wait_first_picture()
        if take.to and turning:
            began = go_to(camera, turning, take.to,
                          f"{what} was not started" if take.command else "nothing was taken")
        else:
            began = steady(camera)
        OUT.phase = f"while {name} was filming: nothing was kept"
        if (ended := rec.ended_at()) is not None:
            rc, why = rec.why_ended()
            raise Err("045", f"{name}: the film ended at {rec.stamp(ended)}, before "
                             f"{what + ' was started' if take.command else 'it had begun'} (ffmpeg [{rc}])", 1, why)
        try:
            span, rc = film_command(rec, take) if take.command else ("", film_seconds(rec, take))
            taken = rec.finish()
        except KeyboardInterrupt:
            taken = rec.finish()
            OUT.phase = f"while {name} was filming: the film so far is kept, {taken.path}"
            raise
        write_atomic(rec.file("times"), "".join(f"{line}\n" for line in (
            f"film: {taken.path}", f"start: {rec.began.isoformat(timespec='milliseconds')}"
            + (" (as ffmpeg says)" if rec.exact else " (about: when the first picture was seen)"),
            *([f"command: {shlex.join(take.command)}", span] if take.command else []))), 0o644)
    OUT.say(taken.text)
    if span:
        OUT.say(f"  {name}: {span}")
    OUT.phase = f"after the film: it is kept, {taken.path}"
    say_turned(camera, began)
    return rc


def size_left(state: Path, camera: Camera) -> Path:
    """The file below STATE that holds the size CAMERA's live picture was left in; none: the config's."""
    return state / "windows" / f"{camera.name}.size"


def as_left(state: Path, camera: Camera) -> Camera:
    """CAMERA with its picture in the size `live` last showed it in, if it still offers that; else as it is."""
    try:
        mode = size_left(state, camera).read_text().strip()
        size, _, framerate = mode.partition(" ")
        if any(size == its and float(framerate or 0) <= float(most) for its, _, most in (one.partition(" ") for one in camera.modes())):
            return camera.at(mode)
    except (OSError, ValueError, Err):                  # never left in another, or it does not say what it offers now
        pass
    return camera


def leave(config: Config, state: Path, camera: Camera) -> None:
    """Writes down the size CAMERA's live picture has now, for `as_left`. It is no reason to end when that cannot be written."""
    file, usual = size_left(state, camera), config.camera(camera.name)
    if camera.slow_mo:                                  # a way to film, chosen anew each time
        return
    with contextlib.suppress(OSError):
        if usual and usual.mode() == camera.mode():
            file.unlink(missing_ok=True)
        else:
            file.parent.mkdir(exist_ok=True)
            write_atomic(file, camera.mode() + "\n", 0o600)


def live(config: Config, site: Site, camera: Camera, to: Preset | None, choose: bool) -> int:
    """Shows CAMERA's picture in a window, or that of another one chosen there, until it is closed. CHOOSE: which cameras
    there are lies over the first picture."""
    then = live_one(config, site, camera, to, choose)
    while then:
        better = None
        if then.try_settings:
            try:
                better = tried(then.camera, site, config.films).better
            except Err as e:                            # the picture comes back all the same
                OUT.warn(e.text, *e.hints)
        then = live_one(with_plugged(config), site, then.camera, then.to, False, better, then.reads)
    return 0


@dataclass(frozen=True)
class Then:
    """What `live` is to show in place of what it showed."""
    camera: Camera
    to: Preset | None = None
    reads: bool = True              # it may be the picture of another my-camera
    try_settings: bool = False      # and before that, which settings are best is looked for


def tried(camera: Camera, site: Site, films: Path | None) -> Tried:
    """`quality --try-settings`: which of CAMERA's settings show more."""
    from quality import graph, try_settings
    if camera.control is None:
        raise Err("104", f"{camera.name}: its settings cannot be changed from here", 1, f"[camera {camera.name}] control names what does")
    size = camera.picture.about().size
    with opening(camera, site, films, "measure", graph(max(size) if size else 1920)) as rec:
        rec.wait_first_picture()
        rec.run_for(SETTLED)
        OUT.phase = f"while {camera.name}'s settings were tried: they are as they were"
        return try_settings(camera, camera.control, rec)


def live_one(config: Config, site: Site, camera: Camera, to: Preset | None, choose: bool,
             better: Sequence[str] | None = None, reads: bool = True) -> Then | None:
    """Shows CAMERA's picture in a window until that is closed, bringing it to the preset TO first. Keys pressed in the
    window, and on a terminal there too, steer the camera and keep pictures. -V: with its angles. CHOOSE: the cameras to choose
    from are shown from the start. BETTER: the settings found to be, which are offered; none in it: there are none. Gives what
    is to be shown in its place, if anything."""
    from live_keys import Steering, terminal
    from live_view import View
    from live_window import Window
    name = camera.name
    program("mpv")                                      # before the camera is opened
    ready = opening(camera, site, config.films, "live", reads=reads)
    turning = check_aim(camera, to) if to else None
    try:
        ranges = camera.shown_ranges()
    except Err as e:                                    # the picture may come all the same
        OUT.warn(e.text, *e.hints)
        camera, ranges = dataclasses.replace(camera, control=None), {}
    angles = ranges if OUT.verbose and ("pan" in ranges or "tilt" in ranges) else None
    with ready as rec, tempfile.TemporaryFile("w+", errors="replace") as said, Window(
            f"{name} -- h: its keys", rec.part(), said, site.state() / "windows" / f"{name}.json") as window:
        view = View(camera, window, angles)

        def closed() -> bool:
            """Whether the window was closed; one that could not be shown is an error. What lies over the
            picture is brought up to date here, as this is asked all the time."""
            view.update()
            if window.closed():
                raise window.failure(name)
            return window.closed() == 0
        def left() -> bool:
            """`closed`, and for a picture that has ended a moment later: a window that is closed ends it."""
            if rec.ended_at() is not None:
                window.wait()
            return closed()
        if not rec.wait_first_picture(left):
            return None
        leave(config, site.state(), camera)
        if to and turning:
            with view.working(f"preset {to}" if to.number else "setting the camera"):
                go_to(camera, turning, to, "its window was closed again", clock=view)
        OUT.phase = f"while {name} was shown live"
        OUT.say(f"  {name}: live, until its window is closed (q)")
        with Steering(terminal(), config, site.state(), camera, ranges, view, window, rec) as steering:
            if choose:
                steering.offer()
            if better is not None:
                steering.offer_better(better, closed)
            while True:
                OUT.phase = f"while {name} was shown live"
                ended = rec.ended_at() is not None
                if left():
                    return None
                if ended and rec.others:
                    OUT.say(f"  {name}: `{SCRIPT_NAME} {rec.others.by}` is done with it: it is opened here")
                    return Then(camera, reads=False)
                if ended:
                    rc, why = rec.why_ended()
                    raise Err("076", f"{name}: the live picture ended (ffmpeg [{rc}])", 1, why)
                if not steering.next(closed):
                    return steering.then


# =========================================================================
# the commands
# =========================================================================

VERBS: Final = ("list", "still", "film", "live", "quality", "aim", "save")


@dataclass(frozen=True)
class Call:
    """A command line, taken apart."""
    verb: str
    words: tuple[str, ...]          # what follows the verb, options aside
    seconds: int = 0                # film: 0, none given
    slow_mo: bool = False           # film, live
    try_settings: bool = False      # quality
    sample: bool = False            # quality: what is measured is kept
    samples: bool = False           # quality: what was kept is compared
    unsaid: bool = False            # live: that is not said, it began with the camera
    command: tuple[str, ...] = ()   # film: what follows --


def pick(config: Config, words: Sequence[str]) -> tuple[Camera, tuple[str, ...]]:
    """The camera WORDS begin with, else the default one; and the words after it."""
    if words and (named := config.camera(words[0])):
        return named, tuple(words[1:])
    if config.default is None:
        raise Err("047", f"{words[0]}: no camera, and there is no default one whose preset it could be" if words
                  else "which camera?", 2, config.names(), f"[{SCRIPT_NAME}] default names the usual one")
    if config.why:
        OUT.note(f"  {config.default.name}: {config.why}")
    return config.default, tuple(words)


def preset_named(config: Config, camera: Camera, name: str) -> Preset:
    """CAMERA's preset NAME: its number, its label, or what one label alone begins with."""
    found = camera.presets.get(name)
    if found is None:
        begun = camera.presets.begun(name)
        if len(begun) == 1:
            return begun[0]
        if begun:
            raise Err("111", f"{name}: {len(begun)} presets of {camera.name} begin so", 2, ", ".join(map(str, begun)))
        raise Err("048", f"{name}: no camera, and no preset of {camera.name}", 2, config.names(),
                  f"presets of {camera.name}: {camera.presets.names()}")
    return found


@dataclass(frozen=True)
class Report:
    """What one camera said of itself."""
    camera: Camera
    absent: str | None = None
    ranges: Mapping[Axis, Range] = field(default_factory=dict[Axis, Range])
    pose: Pose | None = None
    modes: Sequence[str] = ()
    plug: Plug = Plug()
    trouble: Err | None = None      # it is there and did not say all, or that could not be asked

    def plugged(self) -> str:
        return "?" if self.trouble else "no" if self.absent else "yes"


def report(camera: Camera) -> Report:
    try:
        absent = camera.picture.absent()
        if absent or camera.control is None:
            return Report(camera, absent)
        ranges = camera.ranges()
        return Report(camera, None, ranges, camera.control.pose() if ranges else None, camera.modes(),
                      cast(Plugged, camera.control).plug() if hasattr(camera.control, "plug") else Plug())
    except Err as e:
        return Report(camera, trouble=e)


def presets_in(r: Report) -> Sequence[Preset] | None:
    """The presets of R's camera; None: the camera keeps them and is not there to say."""
    kept_there = bool(r.camera.presets.KEPT)
    return None if kept_there and (r.absent or r.trouble) else r.camera.presets.all()


def cmd_list(config: Config, site: Site, call: Call) -> int:
    """`list`: a line per camera plugged in, all asked at once, with -V every camera; one camera: more of it."""
    one = config.camera(call.words[0]) if call.words else None
    if call.words[1 if one else 0:]:
        raise Err("049", f"list: {call.words[-1]}: no camera", 2, config.names())
    OUT.phase = "while the cameras were asked: nothing was changed"
    with concurrent.futures.ThreadPoolExecutor() as pool:
        reports = list(pool.map(report, [one] if one else config.cameras))
    if one:
        list_one(reports[0], presets_in(reports[0]))
    elif OUT.verbose:
        reports.sort(key=lambda r: ("yes", "?", "no").index(r.plugged()))
        OUT.table([("PLUGGED", *COLUMNS), *((r.plugged(), *row(config, r)) for r in reports)])
    elif shown := [r for r in reports if not r.absent]:
        OUT.table([COLUMNS, *(row(config, r) for r in shown)])
    else:
        OUT.say(f"  no camera is plugged in ({SCRIPT_NAME} -V list shows those the config names)")
    for r in reports:
        about = r.camera.picture.about()
        OUT.detail(f"{r.camera.name}: {r.camera.kind}, {about.source}")
        if r.trouble:
            OUT.warn(r.trouble.text, *r.trouble.hints)
    return 0


COLUMNS: Final = ("CAMERA", "MODEL", "USB", "PICTURE", "LOOKS AT")


def row(config: Config, r: Report) -> tuple[str, ...]:
    """A camera's line in the table; "?": it could not be asked."""
    camera, unknown = r.camera, "?" if r.trouble else "-"
    fps = camera.picture.about().framerate
    return (camera.name + (" *" if camera is config.default else ""), camera.model,
            str(r.plug.usb or unknown),
            " ".join(filter(None, (camera.size() or camera.kind, fps and f"{fps} fps"))),
            look_text(r.pose, r.ranges) if r.pose else unknown)


def list_one(r: Report, presets: Sequence[Preset] | None) -> None:
    """All about one camera."""
    camera, about = r.camera, r.camera.picture.about()
    size = "x".join(map(str, about.size)) if about.size else "its own size"
    if camera.rotate:
        size += f" turned by {camera.rotate}" + (f": {camera.size()}" if about.size else "")
    there, *hints = (r.absent or "").split("\n")
    OUT.say(f"{camera.name}: {'not asked' if r.trouble else 'not there' if r.absent else 'there'}, {about.source}, "
            f"{size}" + (f", {about.framerate} fps" if about.framerate else ""))
    OUT.say(f"  model     {camera.model}")
    if camera.other:
        fast = camera.toggled()
        OUT.say(f"  slow-mo   {fast.size()}, {fast.picture.about().framerate} fps")
    if camera.missing:
        OUT.say(f"  missing   {camera.missing.replace(' ', '@')}, which it is known for")
    if r.plug.usb:
        OUT.say(f"  usb       {r.plug.usb}, {r.plug.mbits:g} Mbit/s: " + (
            "it is made for more; its own cable, in a USB 3 port, may help" if r.plug.more else "all this camera can" if r.plug.usb == 2 else "fast"))
    if r.modes:
        OUT.say(f"  sizes     {', '.join(mode.replace(' ', '@') for mode in r.modes)}")
    if r.absent:
        OUT.say(f"  why       {there}")
        for hint in hints:
            OUT.say(f"            {hint}")
    if r.pose:
        OUT.say(f"  looks at  {look_text(r.pose, r.ranges)}")
        OUT.say(f"  can       {', '.join(f'{axis} {range_text(can)}' for axis, can in r.ranges.items())}")
    elif not (r.absent or r.trouble):
        OUT.say("  can       not turn, zoom or focus")
    if presets is None:
        OUT.say(f"  presets   not known: {camera.presets.KEPT}")
        return
    if not presets:
        if camera.control and (r.absent or r.trouble or r.ranges):
            OUT.say(f"  presets   none: {SCRIPT_NAME} save {camera.name} <preset> keeps how it is now")
        return
    lines = [": ".join(filter(None, (str(preset), preset.text(r.ranges)))) for preset in presets]
    for lead, line in itertools.zip_longest(("presets",), [*filter(None, [camera.presets.KEPT]), *lines], fillvalue=""):
        OUT.say(f"  {lead:8}  {line}")


def cmd_take(config: Config, site: Site, call: Call) -> int:
    """`still`, `film` and `live`."""
    if call.verb == "film" and bool(call.seconds) == bool(call.command):
        raise Err("009", "film: how long? --seconds N, or -- <command>" + (", not both" if call.seconds else ""), 2)
    if call.unsaid and not config.camera(call.words[0]):
        raise Err("065", f"{call.words[0]}: no such command, and no camera", 2, f"{', '.join(VERBS)} -- {SCRIPT_NAME} -h explains them", config.names())
    choose = call.verb == "live" and not call.words and len(config.plugged) > 1
    if choose and (config.default is None or config.default.picture.absent()):
        config = dataclasses.replace(config, default=next(iter(config.plugged)))    # some picture for the choice to lie over
    camera, rest = pick(config, call.words)
    camera, to = asked_for(config, camera, rest, call.verb)
    if call.verb == "live" and not (to and to.mode or any(word.startswith("size=") for word in rest)):
        camera, usual = as_left(site.state(), camera), camera
        if camera is not usual:
            OUT.say(f"  {camera.name}: in {camera.mode().replace(' ', '@')}, as it was left; the key S chooses another size")
    if call.slow_mo and not camera.slow_mo:
        camera = camera.toggled()
    if call.verb == "live":
        return live(config, site, camera, to, choose)
    return (record_still if call.verb == "still" else record)(Take(camera, to, call.seconds, call.command), site, config.films)


def cmd_quality(config: Config, site: Site, call: Call) -> int:
    """`quality`: one camera's, or several cameras' one after the other."""
    from quality import Sample, compare, compare_kept, graph, keep, measure
    folder = site.state() / "samples"
    if call.samples:
        if call.words or call.sample or call.try_settings:
            raise Err("118", "quality: --samples stands alone: it compares what --sample kept", 2)
        compare_kept(folder)
        return 0
    cameras = [config.camera(word) for word in call.words]
    if None in cameras:
        raise Err("103", f"quality: {call.words[cameras.index(None)]}: no camera", 2, config.names())
    found: list[tuple[str, Quality]] = []
    for camera in dict.fromkeys(c.name for c in cameras if c) or [pick(config, ())[0].name]:
        one = cast(Camera, config.camera(camera))
        size, began, best = one.picture.about().size, time.time(), None
        if call.try_settings:
            best = tried(one, site, config.films)
            if not call.sample:
                continue
        with opening(one, site, config.films, "measure", graph(max(size) if size else 1920)) as rec:
            rec.wait_first_picture()
            OUT.phase = f"while {camera} was measured: nothing was kept"
            found.append((camera, measure(camera, rec, SETTLED)))
        if call.sample:
            now = Sample(camera, one.mode().replace(" ", "@"), began, "", found[-1][1])
            file = keep(folder, [now, *([dataclasses.replace(now, settings=" ".join(best.better), quality=best.seen)] if best and best.better else [])])
            OUT.say(f"  {camera}: sampled, {file}")
    if found:
        compare(found)
    if call.sample:
        OUT.say(f"  {SCRIPT_NAME} quality --samples compares all cameras that were sampled, the newest sample of each")
    return 0


def cmd_aim(config: Config, site: Site, call: Call) -> int:
    """`aim`: to a preset, and to the values named."""
    camera, rest = pick(config, call.words)
    if not rest:
        raise Err("051", "aim: where to? a preset, or pan=<n> tilt=<n> zoom=<n> focus=<n>|auto sharpness=<n> ...", 2,
                  f"presets of {camera.name}: {camera.presets.names()}")
    _, to = asked_for(config, camera, rest, "aim")
    if to is None:
        raise Err("114", f"aim: {' '.join(rest)}: that is for a still, film or live picture, which names it itself", 2)
    control = check_aim(camera, to)
    with opening(camera, site, config.films) as rec:
        rec.wait_first_picture()
        go_to(camera, control, to)
    if to.mode:
        OUT.say(f"  {camera.name}: its size, {to.mode.partition(' ')[0]}, is for the still, film or live picture that names the preset")
    return 0


def cmd_save(config: Config, site: Site, call: Call) -> int:
    """`save`: how the camera is now, or some of it, under a number or a label. One that is there keeps its other name."""
    camera, rest = pick(config, call.words)
    if not rest:
        raise Err("055", "save: a number or a label is needed: save [<camera>] <preset> [<what>...]", 2)
    if there := camera.presets.get(rest[0]):
        number, label = there.number, there.label
    elif re.fullmatch("[1-9][0-9]*", rest[0]):
        number, label = int(rest[0]), ""
    else:
        number, label = camera.presets.free(), rest[0].strip()
        check_label(config, camera.presets, number, label)
    control = camera.control
    if control is None or not camera.ranges():
        raise Err("057", f"{camera.name} cannot turn, zoom or focus: there is nothing to save", 2)
    hold = to_hold(camera, control, rest[1:], there)
    if size := hold.get("size"):                        # opened so: what the camera cannot do is not saved
        camera = camera.at(camera.mode_of(size))
    with opening(camera, site, config.films) as rec:
        rec.wait_first_picture()
        save_view(camera, control, number, label, hold)
    return 0


# =========================================================================
# zsh completion: what can be typed next is asked of the tool at every Tab
# =========================================================================

ZSH_COMPLETION: Final = r"""#compdef my-camera

_my-camera() {
    local dashes=$words[(i)--]
    if (( dashes < CURRENT )); then             # behind --: a command line of its own
        shift $dashes words
        (( CURRENT -= dashes ))
        _normal
        return
    fi
    case $words[CURRENT-1] in
        --config|--create-config|-D) _files ;;
    esac
    local line
    local -a whole open
    for line in ${(f)"$(my-camera diag complete ${(Q)words[2,CURRENT-1]} 2>/dev/null)"}; do
        if [[ $line == *=:* ]]; then
            open+=$line
        else
            whole+=$line
        fi
    done
    _describe 'my-camera' whole
    _describe 'axis' open -S ''
}

_my-camera "$@"
"""


def soon(ask: Callable[[], list[Preset]]) -> list[Preset]:
    """What ASK gives, or nothing: a Tab waits a second at most for a camera, and shows no error."""
    found: list[Preset] = []

    def asked() -> None:
        with contextlib.suppress(Err):
            found.extend(ask())
    asking = threading.Thread(target=asked, daemon=True)
    asking.start()
    asking.join(1)
    return found


def complete(config: Config | None, words: Sequence[str]) -> list[str]:
    """What may follow WORDS on the command line, each as `<word>:<what it is>`."""
    typed = [w for w in itertools.dropwhile(lambda w: w not in VERBS, words) if not w.startswith("-")]
    if not typed and config and (first := next((w for w in words if not w.startswith("-")), "")) and config.camera(first):
        typed = ["live", *(w for w in words if not w.startswith("-"))]
    if not typed:
        return [*(f"{c.name}:the picture of {c.model} in a window" for c in (config.cameras if config else ())), "list:each camera, what it can do, where it looks", "still:one picture",
                "film:a film of N seconds, or of a command", "live:the picture in a window; without a camera, which there are",
                "quality:how good its picture is, and with which settings", "aim:turn, zoom or focus",
                "save:keep how the camera is now as a preset", "-Q:errors only", "-V:more detail",
                "-D:each command run", "--config:this config file", "--create-config:the default config",
                "--run-tests:the tests", "--version:the version", "-h:the usage"]
    verb, *rest = typed
    named = config.camera(rest[0]) if config and rest else None
    camera = named or (config.default if config else None)
    cameras = config.cameras if config and not rest else ()
    found = [f"{c.name}:camera {c.model}" for c in cameras] + [f"{model}:camera {', '.join(c.name for c in cameras if c.model == model)}"
                                                                for model in dict.fromkeys(c.model for c in cameras)]
    if camera and verb != "list" and not rest[1 if named else 0:]:
        found += [f"{preset.label or preset.number}:preset {preset.number} of {camera.name}".replace(":", r"\:", preset.label.count(":"))
                  for preset in soon(camera.presets.all)]
    if verb == "quality":
        return [f for f in found if ":camera " in f] + [
            f"{c.name}:camera {c.model}" for c in (config.cameras if config and rest else ()) if c.name not in rest] + [
            "--try-settings:which values show the most detail", "--sample:keep what is measured, to compare it later",
            "--samples:compare all that was kept"]
    from live_keys import CHOOSES
    names = [*TYPED, *(name.replace(" ", "-") for name in CHOOSES if name not in TYPED), "size"]
    if verb == "save" and camera and camera.control and rest[1 if named else 0:]:
        found += [f"{name}:{what}" for name, what in GROUPS.items()] + [f"{name}:{name} as it is now, or {name}=<value>" for name in names]
    if verb in ("still", "film", "live", "aim") and camera and camera.control:
        used = {word.partition("=")[0] for word in rest}
        found += [f"{name}=:{name} to a value" for name in (*names, "rotate")
                  if name not in used and (verb != "aim" or name not in ("size", "rotate"))]
        found += ["settings=default:every setting to its default"] if "settings" not in used else []
    if verb == "film":
        found += ["--seconds:as many seconds", "--:film the command that follows"]
    if verb in ("film", "live") and camera and camera.other:
        found.insert(-1 if verb == "film" else len(found), "--slow-mo:as many pictures a second as it can")
    return found


def install_completion() -> None:
    """~/.zsh/completions/_my-camera, rewritten when it differs, and ~/.zshrc's fpath line, once. Best
    effort: a HOME that cannot be written never fails the run."""
    home = Path.home()
    file = home / ".zsh" / "completions" / f"_{SCRIPT_NAME}"
    with contextlib.suppress(OSError, UnicodeDecodeError):
        if not (file.is_file() and file.read_text() == ZSH_COMPLETION and file.stat().st_mode & 0o777 == 0o644):
            file.parent.mkdir(parents=True, exist_ok=True)
            write_atomic(file, ZSH_COMPLETION, 0o644)       # compinit skips a 600 file silently
            for dump in home.glob(".zcompdump*"):
                dump.unlink()                               # a cache: the next shell makes it anew
        zshrc = (home / ".zshrc").resolve()
        text = zshrc.read_text()
        if ".zsh/completions" not in text:
            line = f"# {SCRIPT_NAME}'s zsh completion\nfpath=(~/.zsh/completions $fpath)\n"
            if omz := re.search(r"^[ \t]*(source|\.) .*oh-my-zsh\.sh", text, re.MULTILINE):
                text = text[:omz.start()] + line + text[omz.start():]       # it runs compinit itself
            else:
                text += f"\n{line}autoload -Uz compinit && compinit\n"
            write_atomic(zshrc, text, zshrc.stat().st_mode & 0o7777)


# =========================================================================
# main
# =========================================================================

@dataclass
class Options:
    """What the options of a command line ask for, beside its command."""
    config: str = ""
    admin: Callable[[], int] | None = None      # --version and the like: done instead of a command


def create_config(name: str) -> int:
    """--create-config [FILE]: the default config, never over a file that is there."""
    if not name:
        print(DEFAULT_CONFIG, end="")
        return 0
    try:
        with open(name, "x", encoding="utf-8") as f:
            f.write(DEFAULT_CONFIG)
    except FileExistsError as e:
        raise Err("060", f"{name} is there: --create-config writes a new file only", 2) from e
    except OSError as e:
        raise Err("061", f"cannot write {name}: {e.strerror}") from e
    OUT.say(f"  wrote {name}: name your cameras in it")
    return 0


def show(text: str) -> Callable[[], int]:
    def shown() -> int:
        print(text)
        return 0
    return shown


def parse(argv: Sequence[str]) -> tuple[Options, Call]:
    """The command line ARGV: options stand before the command or behind it, up to a --."""
    options, words, seconds, slow_mo = Options(), list[str](), "", False
    try_settings = sample = samples = False
    left = collections.deque(argv)
    command: tuple[str, ...] | None = None

    def value(given: str, equals: str) -> str:
        """What follows an option: =VALUE, or the next word; "": nothing does."""
        return given if equals else left.popleft() if left and not left[0].startswith("-") else ""

    while left and options.admin is None:
        word = left.popleft()
        option, equals, given = word.partition("=") if word.startswith("-") else ("", "", "")
        if word == "--":
            command = tuple(left)
            break
        if word == "diag" and not words:                # its words are another command line's
            words = [word, *left]
            break
        if not option:
            words.append(word)
        elif option in ("-h", "--help"):
            options.admin = show(USAGE.rstrip("\n"))
        elif option == "--version":
            options.admin = show(version_line())
        elif option in ("-Q", "--quiet"):
            OUT.quiet = not OUT.verbose
        elif option in ("-V", "--verbose"):
            OUT.verbose, OUT.quiet = True, False
        elif option in ("-D", "--debug"):
            OUT.debug = OUT.verbose = True
            OUT.quiet = False
            if equals or left and ("/" in left[0] or left[0].endswith(".log")):
                if log := value(given, equals):
                    try:
                        open(log, "a", encoding="utf-8").close()
                    except OSError as e:
                        raise Err("073", f"-D: cannot write {log}: {e.strerror}", 2) from e
                    OUT.log = Path(log).absolute()
        elif option == "--config":
            options.config = value(given, equals)
            if not options.config:
                raise Err("062", "--config: which file?", 2)
        elif option == "--create-config":
            options.admin = lambda name=value(given, equals): create_config(name)
        elif option == "--run-tests":
            options.admin = lambda what=tuple(left): run_tests(what)
        elif option == "--slow-mo":
            slow_mo = True
        elif option == "--try-settings":
            try_settings = True
        elif option == "--sample":
            sample = True
        elif option == "--samples":
            samples = True
        elif option == "--seconds":
            seconds = value(given, equals) or "nothing"
        elif option.lstrip("-") in VERBS:
            raise Err("063", f"{word}: no such option; you mean: {SCRIPT_NAME} {option.lstrip('-')}", 2)
        else:
            raise Err("064", f"{word}: no such option", 2, f"{SCRIPT_NAME} -h lists them")
    if options.admin:
        return options, Call("", ())
    if not words:
        raise Err("115", "which command, or which camera to see live?", 2, f"{', '.join(VERBS)} -- {SCRIPT_NAME} -h explains them")
    if unsaid := words[0] not in (*VERBS, "diag"):
        words.insert(0, "live")
    if words[0] == "diag":
        return options, Call("diag", tuple(words[1:]))
    if words[0] != "film" and (seconds or command is not None):
        raise Err("066", f"{words[0]} takes no {'--seconds' if seconds else '--'}: only film does", 2)
    if slow_mo and words[0] not in ("film", "live"):
        raise Err("100", f"{words[0]} takes no --slow-mo: only film and live do", 2)
    if (its := "--try-settings" if try_settings else "--sample" if sample else "--samples" if samples else "") and words[0] != "quality":
        raise Err("105", f"{words[0]} takes no {its}: only quality does", 2)
    if seconds and not re.fullmatch(r"0*[1-9]\d*", seconds):
        raise Err("067", f"film: --seconds {seconds}: whole seconds, 1 or more", 2)
    return options, Call(words[0], tuple(words[1:]), int(seconds or 0), slow_mo=slow_mo, try_settings=try_settings, sample=sample, samples=samples, unsaid=unsaid, command=command or ())


def main(argv: Sequence[str]) -> int:
    options, call = parse(argv)
    if options.admin:
        return options.admin()
    site = read_site()
    if call.verb == "diag":
        return diag(site, options, call)
    config = read_config(config_files(site, options.config), site.state())
    enter_venv(needs_of(config))
    config = with_plugged(config)           # after that, which begins the run again: macOS is asked once
    enter_venv(needs_of(config))
    OUT.detail(f"config: {', '.join(config.files)}")
    return {"list": cmd_list, "still": cmd_take, "film": cmd_take, "live": cmd_take, "quality": cmd_quality, "aim": cmd_aim, "save": cmd_save}[call.verb](
        config, site, call)


def diag(site: Site, options: Options, call: Call) -> int:
    """`diag complete <words>`: what the completion offers; without a usable config, the commands alone."""
    if call.words[:1] != ("complete",):
        raise Err("068", "diag: there is `diag complete <words>`, which the zsh completion asks", 2)
    config = None
    with contextlib.suppress(Err):
        config = with_plugged(read_config(config_files(site, options.config), site.state()))
    print("".join(f"{line}\n" for line in complete(config, call.words[1:])), end="")
    return 0


def entry(launcher: str) -> NoReturn:
    """Called by the launcher with its own path: runs one command line, and turns every failure into
    plain lines on stderr."""
    global _launcher
    _launcher = launcher
    install_completion()
    end_by_signal()
    try:
        rc = main(sys.argv[1:])
    except Err as e:
        OUT.trouble(f"ERROR {e.code} [{e.rc}]: {e.text}", e.hints)
        rc = e.rc
    except Ended as e:
        with contextlib.suppress(OSError):              # its terminal may be gone
            OUT.trouble(f"{SCRIPT_NAME}: ended ({signal.Signals(e.signum).name}) {OUT.phase}", ())
        rc = 128 + e.signum
    except KeyboardInterrupt:
        OUT.trouble(f"{SCRIPT_NAME}: interrupted (Ctrl-C) {OUT.phase}", ())
        rc = 130
    except BrokenPipeError:             # `| head`: whoever read this has enough
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        rc = 141
    except Exception as e:              # a bug: its trace is for a file, never for the screen
        OUT.trouble(f"ERROR 069 [70]: unexpected, {OUT.phase}: {type(e).__name__}: {e}",
                    [f"the trace: {write_trace()}"])
        rc = 70
    sys.exit(rc)


def write_trace() -> Path:
    """The failure being handled, in full, in this user's log directory, else in the temp directory."""
    folder = Path(tempfile.gettempdir())
    with contextlib.suppress(Err):
        logs = Path(read_site().log_base_dir) / user()
        folder = logs if os.access(logs, os.W_OK) else folder
    file = folder / f"{SCRIPT_NAME}.trace"
    file.write_text(traceback.format_exc(), encoding="utf-8")
    return file


# =========================================================================
# tests -- --run-tests [FILTER | --list | --titles FILE]. No camera, no app, no USB device and no
# network is touched: `open` and ffmpeg are scripts, the camera on USB is what a real one answered
# =========================================================================

# An OBSBOT Tiny 3, recorded on 2026-12-22: its configuration descriptor, and its answers by selector
# and request (now, minimum, maximum, what may be done with it)
TINY3: Final = bytes.fromhex("""
    0902f002060104c001080b00020e03000509040000010e0100050d240110015100006cdc0201011224020101020000000000
    000000033a3e020c24050301900102dff700001d24060291721e9a436883466d9239bc7906ee4913010304ffff3f00000924
    0307010100020007058603100008052503100009040100010e0200060f240102b7018100070000000104000b240601050001
    000000004224070100800738040080533b0000a77600483f00151605000a854501000a8b0200b18b0200400d030015160500
    62170500801a06009a5b060020a107002a2c0a003224070200000f700800001a4f00001a4f0020fd00151605000615160500
    62170500801a06009a5b060020a107002a2c0a0042240703000005d00200002f0d0000bc3400201c00151605000a85450100
    0a8b0200b18b0200400d03001516050062170500801a06009a5b060020a107002a2c0a0032240704000005c0030000941100
    0050460080250015160500061516050062170500801a06009a5b060020a107002a2c0a0032240705008007a00500008d2700
    001a4f0060540015160500061516050062170500801a06009a5b060020a107002a2c0a0006240d0101041b24040202595559
    3200001000800000aa00389b711001000000002e240501008002680100c04b03008097060008070015160500051516050080
    1a06009a5b060020a107002a2c0a002e240502008002e001000065040000530700600900151605000515160500801a06009a
    5b060020a107002a2c0a0006240d01010407058102000200080b02020100000809040200000101000809240100012b000103
    0c2402010102000203000d0c09240302010100040e0d24060401020300000000000f09040300000102001309040301010102
    0014072401020101000b2402010203180180bb0009058205260104000007250101000000080b040202020118090404000102
    02011605240010010524010005042402020524060405070583030a000909040500020a000017070585020002000705040200
    0200
""")
TINY3_SAYS: Final[Mapping[int, Mapping[int, str]]] = {
    0x0D: {0x81: "e0a5010000000000", 0x82: "e0dbf8ff600efbff", 0x83: "20240700a0f10400", 0x86: "03"},     # pantilt
    0x0E: {0x81: "0b000b00", 0x82: "00010001", 0x83: "00500078", 0x86: "03"},     # pantilt by speed
    0x0B: {0x81: "0000", 0x82: "0000", 0x83: "6400", 0x84: "0100", 0x86: "03", 0x87: "0000"},     # zoom
    0x06: {0x81: "6400", 0x82: "0000", 0x83: "6400", 0x84: "0100", 0x86: "03", 0x87: "0000"},     # focus
    0x08: {0x81: "01", 0x82: "00", 0x83: "00", 0x84: "00", 0x86: "03", 0x87: "01"},     # focus auto
    0x0F: {0x81: "5a00", 0x82: "4cff", 0x83: "b400", 0x86: "01"},     # roll
    0x02: {0x81: "02", 0x82: "00", 0x83: "00", 0x84: "0b", 0x86: "03", 0x87: "02"},     # exposure auto
    0x04: {0x81: "4a010000", 0x82: "01000000", 0x83: "c4090000", 0x84: "01000000", 0x86: "03", 0x87: "4a010000"},     # exposure
}
# ...and its processing unit, 2026-12-26: now, least, most, step, default
TINY3_PICTURE_SAYS: Final[Mapping[int, Mapping[int, str]]] = {selector: {0x81: now, 0x82: low, 0x83: high, 0x84: step, 0x86: "03", 0x87: usual}
                                                      for selector, now, low, high, step, usual in (
    (0x01, "0900", "0000", "1200", "0100", "0900"), (0x02, "3200", "0000", "6400", "0100", "3200"), (0x03, "3200", "0000", "6400", "0100", "3200"),
    (0x04, "1300", "0100", "8000", "0100", "0100"), (0x05, "00", "00", "03", "01", "03"), (0x06, "3200", "0000", "6400", "0100", "3200"),
    (0x07, "3200", "0000", "6400", "0100", "3200"), (0x08, "3200", "0000", "6400", "0100", "3200"),
    (0x0A, "8c0a", "d007", "1027", "6400", "8813"), (0x0B, "01", "00", "00", "00", "01"))}
# Of an MX Brio plugged in at USB 2, read on 2026-12-27: its camera terminal, its processing unit and its largest JPEG frames
BRIO_USB2: Final = b"".join((
    bytes((9, 2, 200, 0, 2, 1, 0, 0x80, 0xFA)), bytes((9, 4, 0, 0, 1, 0x0E, 1, 0, 0)),
    bytes((18, 0x24, 2, 1, 1, 2, 0, 0, 0, 0, 0, 0, 0, 0, 3, 0x2E, 0x0A, 0x02)), bytes((12, 0x24, 5, 3, 1, 0, 0, 3, 0x5B, 0x17, 0, 0)),
    *(bytes((26 + 4 * len(rates), 0x24, 7, n, 0)) + struct.pack("<HH", *size) + bytes(16) + bytes((len(rates),)) + b"".join(struct.pack("<I", 10_000_000 // rate) for rate in rates)
      for n, (size, rates) in enumerate((((640, 480), (60, 30, 24)), ((1280, 720), (60, 30, 24)), ((1600, 896), (60, 30, 24)), ((1920, 1080), (30, 24, 20))), 1))))
# Constructed, not recorded: a video camera whose camera terminal lists no control, as the Logitech
# 046D:0991 was seen to have none
NO_CONTROLS: Final = bytes.fromhex("""
    09 02 24 00 01 01 00 80 fa
    09 04 00 00 01 0e 01 00 00
    12 24 02 01 01 02 00 00 00 00 00 00 00 00 03 00 00 00
""")


@contextlib.contextmanager
def alone(file: Path) -> Generator[None, None, None]:
    """No other process of a test changes FILE meanwhile: what one writes, another does not write over."""
    with file.with_suffix(".lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


class StandInUsb:
    """pyusb's backend with one camera on USB, replaying a recording. Where it looks is in FILE, so that
    every process sees the same camera: a request to turn sets `to`, and it gets there at `speed`
    degrees a second (0: at once). `drops`: how many requests to turn lose their tilt. `sleeps`: as the
    Tiny 3, while no picture is open (`awake`, made by the stand-in ffmpeg) it is at pan -81, and a
    request to turn is accepted and does nothing. As the Tiny 3, an angle takes it down to tilt -59 only,
    a speed further, and a speed's pan goes the other way round, and moves nothing in its first 0.1 s;
    `held`: no speed moves it. `stops_lost`: how many requests to stop turning get no answer. It sets the gain itself while
    the exposure is automatic, and takes the next shorter one of its own exposures, as the Tiny 3 does. `slow`: each request takes so many seconds. `glides`: the zoom gets there at so many a second, as the Tiny 3's does at 30. It ignores the number an axis was last sent (`pan_sent`, `tilt_sent`),
    wherever it looks by then. `id`: its vendor and product ID in one number, else a Tiny 3's. NOW: the time it goes by."""

    def __init__(self, file: Path, now: Callable[[], float] = time.time) -> None:
        self._file, self._time = file, now

    def _asleep(self, state: dict[str, float]) -> bool:
        return bool(state.get("sleeps")) and not self._file.with_name("awake").exists()

    def _state(self) -> dict[str, float]:
        return json.loads(self._file.read_text())

    def enumerate_devices(self) -> list[object]:
        return [] if self._state().get("gone") else [self]

    def get_device_descriptor(self, dev: object) -> StandInUsb:
        return self

    @property
    def idVendor(self) -> int:
        return int(self._state().get("id", 0x3564FF02)) >> 16

    @property
    def idProduct(self) -> int:
        return int(self._state().get("id", 0x3564FF02)) & 0xFFFF

    @property
    def bcdUSB(self) -> int:
        return 0x0210 if self._state().get("usb2") else 0x0200

    @property
    def speed(self) -> int:
        return int(self._state().get("usb", 3))

    def open_device(self, dev: object) -> object:
        return self

    def close_device(self, dev_handle: object) -> None:
        pass

    def ctrl_transfer(self, dev_handle: object, bmRequestType: int, bRequest: int, wValue: int, wIndex: int,
                      data: array.array[int], timeout: int) -> int:
        with alone(self._file):
            return self._answer(bmRequestType, bRequest, wValue, wIndex, data)

    def _answer(self, bmRequestType: int, bRequest: int, wValue: int, wIndex: int, data: array.array[int]) -> int:
        state = self._state()
        time.sleep(state.get("slow", 0))
        if state.get("silent"):
            raise OSError("[Errno 60] Operation timed out")
        config = NO_CONTROLS if state.get("no_controls") else BRIO_USB2 if state.get("usb2") else TINY3
        if (bmRequestType, bRequest, wValue) == (0x80, 0x06, 0x0200):
            answer = config[:len(data)]
        elif wIndex == 0x0300:                      # processing unit 3
            key = f"picture {wValue >> 8}"
            if bmRequestType == 0x21 and (wValue >> 8 != 0x04 or state.get("2") == 1):
                state[key] = int.from_bytes(data, "little")
            now = bytes.fromhex(TINY3_PICTURE_SAYS[wValue >> 8][0x81 if bRequest == 0x01 else bRequest])
            answer = int(state[key]).to_bytes(len(now), "little") if key in state and bRequest in (0x01, 0x81) else now
            if state.get("garbled") and bRequest in (0x81, 0x82, 0x83, 0x84, 0x87):
                state["garbled"] -= 1
                answer = b"\xe8\x9a"[:len(now)]
        elif wIndex != 0x0100:                      # camera terminal 1 of interface 0
            raise OSError("[Errno 32] Pipe error")
        elif bmRequestType == 0x21:
            self._set(state, wValue >> 8, data.tobytes())
            answer = data.tobytes()
        elif bRequest == 0x81:
            answer = self._now(state, wValue >> 8)
        elif (bRequest, wValue >> 8) == (0x86, state.get("read_only")):
            answer = b"\x01"                        # as the Tiny 3 says of its roll
        else:
            answer = bytes.fromhex(TINY3_SAYS[wValue >> 8][bRequest])
        data[:len(answer)] = array.array("B", answer)
        write_atomic(self._file, json.dumps(state), 0o644)
        return len(answer)

    def _now(self, state: dict[str, float], selector: int) -> bytes:
        if selector == 0x0B and state.get("glides") and "11" in state:
            way = state["11"] - state["zoom_from"]
            gone = min(abs(way), state["glides"] * (self._time() - state["zoom_at"]))
            return int(state["zoom_from"] + (gone if way > 0 else -gone)).to_bytes(2, "little")
        if selector != 0x0D:
            return bytes.fromhex(TINY3_SAYS[selector][0x81]) if (key := f"{selector}") not in state else \
                int(state[key]).to_bytes(len(TINY3_SAYS[selector][0x81]) // 2, "little")
        if self._asleep(state):
            return struct.pack("<ii", -81 * 3600, 0)
        now = self._time()
        for axis in ("pan", "tilt"):
            if by := state.get(f"{axis}_by"):       # turned by speed
                turned = by * max(0, now - max(state["at"], state["by_from"]))
                state[axis] = max(-143, min(143, state[axis] + turned))
                state[f"{axis}_to"] = state[axis]
            left = state[f"{axis}_to"] - state[axis]
            step = state["speed"] * (now - state["at"]) if state["speed"] else abs(left)
            state[axis] += max(-step, min(step, left))
        state["at"] = now
        return struct.pack("<ii", round(state["pan"]) * 3600, round(state["tilt"]) * 3600)

    def _set(self, state: dict[str, float], selector: int, data: bytes) -> None:
        if selector not in (0x0D, 0x0E):
            if selector == 0x0B:
                state["zoom_from"], state["zoom_at"] = int.from_bytes(self._now(state, selector), "little"), self._time()
            value = int.from_bytes(data, "little")
            state[f"{selector}"] = value if selector != 0x04 else max(its for its in (1, 10, 16, 20, 25, 31, 42, 50, 63, 100, 125, 200, 250, 330) if its <= value)
            return
        if self._asleep(state):
            return
        self._now(state, 0x0D)
        if selector == 0x0E:
            pan, pan_speed, tilt, tilt_speed = struct.unpack("<bBbB", data)
            if not pan and not tilt and state.get("stops_lost"):
                state["stops_lost"] -= 1
                write_atomic(self._file, json.dumps(state), 0o644)
                raise OSError("[Errno 60] Operation timed out")
            if not state.get("held"):
                state["pan_by"], state["tilt_by"] = pan * pan_speed * -1.5, tilt * tilt_speed * 0.78
                state["by_from"] = self._time() + 0.1
            return
        for axis, raw in zip(("pan", "tilt"), struct.unpack("<ii", data)):
            known, state[f"{axis}_sent"] = state[f"{axis}_sent"], raw / 3600
            if raw / 3600 != known and not (axis == "tilt" and state["drops"]):
                state[f"{axis}_to"] = raw / 3600 if axis == "pan" else max(-59, raw / 3600)
        state["drops"] = max(0, state["drops"] - 1)


def usb_state(pan: float = 30, tilt: float = 0, **more: float) -> str:
    """The stand-in camera looking at PAN and TILT, as its file holds it."""
    return json.dumps({"pan": pan, "tilt": tilt, "pan_to": pan, "tilt_to": tilt, "pan_sent": pan, "tilt_sent": tilt,
                       "at": time.time(), "speed": 0, "drops": 0, **more})


# What ffmpeg 9.1 lists on a Mac
DEVICES: Final = """\
[AVFoundation indev @ 0x1] AVFoundation video devices:
[AVFoundation indev @ 0x1] [0] FaceTime HD Camera  [uid:0x1]
[AVFoundation indev @ 0x1] [1] USB Camera VID:1133 PID:2449  [uid:0x2]
[AVFoundation indev @ 0x1] [2] OBSBOT Tiny 3 StreamCamera  [uid:0x3] [serial:4]
[AVFoundation indev @ 0x1] [3] Capture screen 0
[AVFoundation indev @ 0x1] AVFoundation audio devices:
[AVFoundation indev @ 0x1] [0] OBSBOT Tiny 3 Microphone  [uid:0x5]
[AVFoundation indev @ 0x1] [1] Unknown USB Audio Device  [uid:0x6]
[in#0 @ 0x2] Error opening input: Input/output error
"""
TINY_LINE: Final = "OBSBOT Tiny 3 StreamCamera  [uid:0x1200003564ff02]"
REACH_LINE: Final = "Reach (StreamCam)  [uid:0x230000046d0948] [serial:0]"
REACH_USB: Final = 0x046D0948


def plug(w: World, *cameras: str) -> None:
    """CAMERAS, as macOS 26 lists what is on USB, are plugged into the Mac of W; built in is its own camera."""
    lines = ["AVFoundation video devices:", *(f"[{n}] {name}" for n, name in enumerate(("FaceTime HD Camera  [uid:3F45E80A-0176-46F7]", *cameras))),
             "AVFoundation audio devices:", "[0] OBSBOT Tiny 3 Microphone  [uid:AppleUSBAudioEngine:x]", "[1] Reach (StreamCam)  [uid:AppleUSBAudioEngine:y]"]
    (w.folder / "devices").write_text("".join(f"[AVFoundation indev @ 0x1] {line}\n" for line in lines))


# `open -n -W <app> --args <job>` as macOS does it: the app's executable with the job
FAKE_OPEN: Final = r"""
[ "$1 $2 $4" = "-n -W --args" ] || exit 9
app=$3
shift 4
exec "$app/Contents/MacOS/MyCamera" "$@"
"""
# ffmpeg with a camera. The picture it writes is where the camera looked when it was taken (usb.json).
# From the file `how`: lag, seconds of sound before the first picture; dies, the picture after which
# it ends by itself; mute, it never gets a picture; bad, it cannot open the camera; deaf, no TERM ends it
FAKE_FFMPEG: Final = r"""
case " $* " in
*" -list_devices true "*) cat "$S/devices" >&2; exit 251 ;;
esac
# what its filters measure for `quality`: as a Reach over a desk, 2026-12-27, sharp with its lens at 20 to 26, where its
# autofocus does not take it; its picture blue, through the film that was still on its lens
measured='
import json, sys
usb, n, asked = json.load(open(sys.argv[1])), int(sys.argv[2]), sys.argv[3]
lens = 45 if usb.get("8", 1) else usb.get("6", 100)
fine = 12 / (1 + abs(lens - 26) / 10) * (1 + (usb.get("picture 8", 50) - 50) / 200) * (1 + usb.get("picture 3", 50) / 400)
black = 60 if usb.get("picture 3", 50) > 75 else 3 if abs(lens - 26) > 9 else 14      # sharp, what is dark is darker
u, v = (138, 109) if "Reach" in asked else (125, 132)
for who, says in (("noise", {"psnr.mse.y": 0.875}), ("white", {"signalstats.YAVG": 0}), ("black", {"signalstats.YAVG": black}),
                  ("seen", {"psnr.mse.y": fine ** 2, "signalstats.YAVG": 116, "signalstats.UAVG": u, "signalstats.VAVG": v})):
    print(f"[metadata@{who} @ 0x1] frame:{n}    pts:1       pts_time:0.1")
    for what, value in says.items(): print(f"[metadata@{who} @ 0x1] lavfi.{what}={value:.6f}")
'
lag=0 dies=0 ends=0 mute= bad= deaf= size=640x480 prev= shared= other= shown=1
. "$S/how"
for a; do
	[ "$prev" = -video_size ] && size=$a
	case "$prev $a" in "-i "*.m3u8) other=$a ;; esac        # the picture another one shares
	prev=$a
done
case " $* " in
*" transpose="*) size=${size#*x}x${size%x*} ;;
esac
[ "$deaf" ] || trap 'echo "Exiting normally, received signal 15." >&2; touch "$S/told"; sleep "$ends"; exit 255' TERM
case $a in "["*"|["*) shared=${a##*|\[*\]} a=${a%%|\[*} ;; esac
case $a in "["*) a=${a#\[*\]} ;; esac
[ "$other" ] || trap 'rm -f "$HOME/awake"; [ "$shared" ] && echo END > "$shared"' EXIT
if [ "$bad" ]; then
	cat "$S/bad" >&2
	exit 251
fi
cat <&0 | sed 's/^/it reads: /' >&2
[ -p "$a" ] && exec 4> "$a"             # as ffmpeg: waits for whoever reads it
printf "Input #0, avfoundation, from 'x':\n  Duration: N/A, start: %s, bitrate: N/A\n" "$("$PYTHON" -I -S -c '
import time
print(time.clock_gettime(time.CLOCK_UPTIME_RAW))')" >&2
printf "Output #0, x, to '%s':\n  Stream #0:0: Video: h264 (avc1 / 0x31637661), yuv420p, %s, q=2-31\n" "$a" "$size" >&2
sleep "$lag"
n=0
while :; do
	if [ ! "$mute" ]; then
		picture=$(cat "${other:-$HOME/usb.json}")
		case $other,$picture in ?*,|?*,END) exit 0 ;; esac
		[ "$other" ] || : > "$HOME/awake"
		n=$((n + 1))
		if [ "$shared" ]; then
			echo "$picture" > "$shared.tmp" && mv "$shared.tmp" "$shared"
		fi
		if [ ! -p "$a" ]; then
			echo "$picture" > "$a.tmp" && mv "$a.tmp" "$a"      # as -atomic_writing does
		elif [ "$shown" ] && ! echo "$picture" >&4; then
			echo "Error muxing a packet: Broken pipe" >&2
			[ "$shared" ] || exit 224
			shown=
		fi
	fi
	case " $* " in
	*" -vf crop="*metadata@seen*) "$PYTHON" -I -S -c "$measured" "$HOME/usb.json" "$n" "$*" >&2 ;;
	esac
	printf 'frame=%5d fps=0.0 q=-1.0 size=N/A time=00:00:00.00 bitrate=N/A\r' "$n" >&2
	if [ "$dies" -gt 0 ] && [ "$n" -ge "$dies" ]; then
		echo '[in#0/avfoundation @ 0x1] Error during demuxing: Input/output error' >&2
		exit 1
	fi
	sleep 0.1
done
"""
# mpv: a picture a line, kept in `shown`; what lies over them in `over`; all it is told in `told_mpv`. Its window is closed
# once `close` is there, and a line in `press` is a key pressed in it. In the file `how`: blind, it cannot open one;
# stuck, no TERM ends it; lens, it takes no picture; late=N, its picture shows what the camera was set to N seconds ago; slow=N,
# it hears nothing in its first N seconds
FAKE_MPV: Final = r"""
blind= stuck= lens= late=0 slow=0
. "$S/how"
sleep "$slow"
if [ "$blind" ]; then
	echo "Failed initializing any suitable GPU context!" >&2
	exit 1
fi
if [ "$stuck" ]; then trap '' INT TERM; fi
exec "$PYTHON" -I -S -c '
import json, os, re, select, socket, sys, time
S, lens, late, argv = sys.argv[1], sys.argv[2], float(sys.argv[3]), sys.argv[4:]
been = []
def look():
    with open(f"{S}/home/usb.json") as file: text = file.read()
    if text and (not been or been[-1][1] != text): been.append((time.monotonic(), text))
def camera():
    look()
    return json.loads([text for at, text in been if at <= time.monotonic() - late or text is been[0][1]][-1])
its = socket.socket(fileno=int(next(re.search("fd://([0-9]+)", a)[1] for a in argv if a.startswith("--input-ipc-client"))))
rest = [b"", b""]
bound = {}
def say(**what):
    its.sendall(json.dumps(what).encode() + b"\n")
def put(name, text):
    with open(f"{S}/{name}.new", "w") as file: file.write(text)
    os.replace(f"{S}/{name}.new", f"{S}/{name}")
def blur():
    # as a Tiny 3 over a desk was measured: sharp with its lens at 26, or wherever its autofocus has it
    usb = camera()
    return 4.1 if usb.get("8", 1) else 4.1 + abs(usb.get("6", 100) - 26) * 0.33
def among(value, *seen):
    # as a Tiny 3 over a desk was measured, 2026-12-27: what came at the value next below and above
    for (low, less), (high, more) in zip(seen, seen[1:]):
        if value <= high: return less + (more - less) * max(0, value - low) / (high - low)
    return seen[-1][1]
def light():
    usb = camera()
    return 115 if usb.get("2", 2) != 1 else among(usb.get("4", 330), (10, 68), (16, 86), (20, 98), (25, 109), (31, 121), (50, 147), (63, 159), (100, 180), (125, 188), (200, 201), (330, 210))
def warmth():
    usb = camera()
    return 12 if usb.get("picture 11", 1) else among(usb.get("picture 10", 5000), (2000, -48), (3000, -14), (4000, 20), (4500, 28), (5000, 35), (7000, 47), (10000, 58))
def do(told):
    c, data = told["command"], None
    with open(f"{S}/told_mpv", "a") as file: file.write(json.dumps(c) + chr(10))
    if isinstance(c, dict): put({1: "over", 2: "sign"}[c["id"]], c["data"])
    elif c[0] == "keybind": bound[c[1]] = c[2]
    elif c[0] == "observe_property": say(event="property-change", id=c[1], name=c[2], data={"w": 1080, "h": 1440})
    elif c[0] == "screenshot-to-file" and not lens: open(c[1], "w").write("a picture")
    elif c[:2] == ["set_property", "stream-record"] and c[2] and not lens: open(c[2], "w").write("a film")
    elif c == ["get_property", "vf-metadata/measured"]: data = {"lavfi.blur": f"{blur()}", "lavfi.signalstats.YAVG": f"{light()}", "lavfi.signalstats.UAVG": "121", "lavfi.signalstats.VAVG": f"{121 + warmth()}"}
    say(request_id=told.get("request_id", 0), data=data, error="error running command" if lens and ("screenshot-to-file" in c or "stream-record" in c) else "success")
while not os.path.exists(f"{S}/close"):
    look()
    for i, fd in enumerate((0, its.fileno())):
        if select.select([fd], [], [], 0.02)[0]:
            more = os.read(fd, 65536)
            if not more: sys.exit(0) if i else None
            *lines, rest[i] = (rest[i] + more).split(b"\n")
            for line in lines:
                if i: do(json.loads(line))
                else: open(f"{S}/shown", "ab").write(line + b"\n")
    if os.path.exists(f"{S}/press"):
        keys = open(f"{S}/press").read().split()
        os.remove(f"{S}/press")
        for key in keys:
            if bound.get(key, "").endswith(f"script-message key {key}"): say(event="client-message", args=["key", key])
            elif bound.get(key) == "quit": sys.exit(0)
' "$S" "$lens" "$late" "$@"
"""
NIMBIE: Final = """
[camera nimbie]
picture   = macos
device    = USB Camera VID:1133 PID:2449
sound     = Unknown USB Audio Device
size      = 1600x1200
framerate = 5
"""
HOPPER: Final = Pose(30, -10, 0, "auto")


@dataclass(frozen=True)
class Run:
    rc: int
    out: str
    err: str

    def all(self) -> str:
        return f"[{self.rc}] {self.out}{self.err}"


def stand_in_place(folder: Path) -> object:
    """Where the stand-in window stands: as the test wrote it into `stands`; None: nowhere, as on a Mac nobody is at."""
    import live_place
    file = folder / "stands"
    return live_place.Place(*json.loads(file.read_text())) if file.exists() else None


def flat(text: str) -> str:
    """TEXT on one line, one space between its words: how a line is broken depends on a path's length."""
    return " ".join(text.split())


class World:
    """A test's own Mac: HOME, site file, config, state directory, programs, and the camera on USB."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.home, self.bin, self.farm = folder / "home", folder / "bin", folder / "default"
        self.state = folder / "db" / user() / SCRIPT_NAME
        for d in (self.home, self.bin, self.farm, self.state.parent):
            d.mkdir(parents=True)
        self.site = folder / "site.conf"
        self.site.write_text(f'# the site\nDATA_BASE_DIR="{folder}/db"\nLOG_BASE_DIR="{folder}/log"\n'
                             f'CONFIG_SEARCH_DIR="{self.farm}"\n')
        self.conf = self.farm / f"{SCRIPT_NAME}.conf"
        self.conf.write_text(DEFAULT_CONFIG + NIMBIE)
        self.usb = self.home / "usb.json"
        self.usb_is(usb_state())
        (folder / "devices").write_text(DEVICES)
        self.how("")
        self.program("open", FAKE_OPEN)
        self.program("codesign", "")
        self.program("ffmpeg", FAKE_FFMPEG)
        self.program("mpv", FAKE_MPV)
        self.launcher = folder / "launcher"
        self.tool(HERE)
        self._venv()

    def tool(self, folder: Path) -> None:
        """The launcher of the tool in FOLDER, with this world's site file."""
        self.launcher.write_text(f"import sys\nfrom pathlib import Path\nsys.path[:0] = [{os.fspath(folder)!r}]\n"
                                 f"import live_place, my_camera\nmy_camera._site_conf = Path({os.fspath(self.site)!r})\n"
                                 f"live_place.place_of = lambda pid: my_camera.stand_in_place(Path({os.fspath(self.folder)!r}))\n"
                                 "live_place.screens = lambda: [live_place.Screen(0, 0, 1728, 1117, 2), live_place.Screen(1728, 0, 1920, 1080, 1)]\n"
                                 "my_camera.entry(__file__)\n")

    def _venv(self) -> None:
        """The tool's python environment as a first use leaves it, its usb package the stand-in."""
        venv = self.home / ".python.venv" / SCRIPT_NAME
        python = Path(os.path.realpath(sys.executable))
        site = venv / "lib" / f"python{sys.version_info[0]}.{sys.version_info[1]}" / "site-packages"
        (site / "usb" / "backend").mkdir(parents=True)
        (venv / "bin").mkdir()
        (venv / "bin" / "python").symlink_to(python)
        (venv / "pyvenv.cfg").write_text(f"home = {python.parent}\ninclude-system-site-packages = false\n")
        (venv / "installed").write_text("pyusb\n")
        for package in (site / "usb", site / "usb" / "backend"):
            (package / "__init__.py").touch()
        (site / "usb" / "backend" / "libusb1.py").write_text(
            "from pathlib import Path\nimport my_camera\n\ndef get_backend():\n"
            '    return my_camera.StandInUsb(Path.home() / "usb.json")\n')

    def program(self, name: str, body: str) -> None:
        file = self.bin / name
        file.write_text(f"#!/bin/dash\nS={shlex.quote(os.fspath(self.folder))}\n"
                        f"PYTHON={shlex.quote(sys.executable)}\n"
                        f"printf '%s\\n' \"{name} $*\" >> \"$S/calls\"\n{body}")
        file.chmod(0o755)

    def how(self, text: str) -> None:
        """How the stand-in ffmpeg behaves."""
        (self.folder / "how").write_text(text + "\n")

    def over(self) -> str:
        """What lies over the picture in the stand-in window; "": nothing yet."""
        file = self.folder / "over"
        return file.read_text() if file.exists() else ""

    def calls(self) -> str:
        file = self.folder / "calls"
        return file.read_text() if file.exists() else ""

    def env(self) -> dict[str, str]:
        return {"HOME": os.fspath(self.home), "PATH": f"{self.bin}:/usr/bin:/bin", "TMPDIR": os.fspath(self.folder),
                "LANG": "en_US.UTF-8"}

    def start(self, *args: str, **env: str) -> subprocess.Popen[str]:
        """The tool, as it is started from a shell; in a session of its own, so that a test's Ctrl-C can
        be sent to it and its command as a terminal does."""
        return subprocess.Popen([sys.executable, "-I", "-S", os.fspath(self.launcher), *args], env={**self.env(), **env},
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                cwd=self.folder, start_new_session=True)

    def run(self, *args: str, **env: str) -> Run:
        p = self.start(*args, **env)
        try:
            out, err = p.communicate(timeout=100)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)        # its ffmpeg ends by itself then
            raise
        return Run(p.returncode, out, err)

    def preset(self, label: str, pose: Pose, number: int = 1) -> None:
        """One of the camera desk."""
        OwnPresets(self.state / "presets" / "desk").save(Preset(number, label, pose))

    def presets(self) -> list[str]:
        """What the presets of the camera desk are called."""
        return [str(preset) for preset in OwnPresets(self.state / "presets" / "desk").all()]

    def sign(self) -> str:
        """What the stand-in window shows while the camera works; "": nothing, or that is over."""
        file = self.folder / "sign"
        return file.read_text() if file.exists() else ""

    def usb_is(self, state: str) -> None:
        """The stand-in USB camera is as STATE says, from now on."""
        with alone(self.usb):
            write_atomic(self.usb, state, 0o644)

    def looks(self) -> dict[str, float]:
        """Where the camera on USB looks: as the tool last heard it."""
        return json.loads(self.usb.read_text())

    def films(self) -> list[str]:
        """The files below films/, by name."""
        return sorted(f.name for f in (self.state / "films").rglob("*") if f.is_file() or f.is_fifo())

    def film(self, ext: str) -> str:
        """What the one film file with this extension holds; "": there is none."""
        found = list((self.state / "films").rglob(f"*.{ext}"))
        return found[0].read_text() if len(found) == 1 else ""


class Checks:
    """The checks of one test."""

    def __init__(self) -> None:
        self.failed: list[str] = []
        self.passed = 0

    def __call__(self, what: str, ok: object, seen: object = "") -> None:
        if ok:
            self.passed += 1
        else:
            self.failed.append(f"{what} -- seen: {seen}" if seen != "" else what)

    def has(self, what: str, wanted: str, seen: str) -> None:
        """SEEN holds the words of WANTED, however its lines are broken."""
        self(what, flat(wanted) in flat(seen), seen)


# ---- the config ----------------------------------------------------------------------------------

def t_config_kinds(w: World, check: Checks) -> None:
    w.conf.write_text(DEFAULT_CONFIG.replace("picture   = macos", "picture = nope"))
    r = w.run("list")
    check("an unknown kind stops the run", r.rc == 2 and r.out == "", r.all())
    check.has("...naming the kinds there are", "ERROR 020 [2]: [camera desk] picture = nope: it takes a kind of "
              "picture there is: macos, rtsp", r.err)
    w.conf.write_text(DEFAULT_CONFIG.replace("picture   = macos", "picture = ../macos"))
    check.has("a kind is a name, never a path", "ERROR 020 [2]: [camera desk] picture = ../macos:", w.run("list").err)
    w.conf.write_text(DEFAULT_CONFIG.replace("control   = uvc", "control = rtsp"))
    check.has("...a control's kinds are its own", "a kind of control there is: instar, uvc", w.run("list").err)


def t_config_layers(w: World, check: Checks) -> None:
    w.conf.write_text("[my-camera]\ndefault = nimbie\n[camera desk]\nrotate =\n" + NIMBIE)
    (w.farm / "my-camera.conf.GLOBAL").write_text(DEFAULT_CONFIG + "[camera hall]\npicture = macos\ndevice = FaceTime\n")
    r = w.run("list", "-V")
    names = sorted(re.findall(r"(?m)^(?:yes|no) +(\w+) ", r.out))
    check("the common file's cameras and this Mac's own are all there", names == ["desk", "hall", "nimbie"], r.all())
    check.has("a key of this Mac's own wins, the others stay", "desk obsbot.tiny-3 2 1920x1080 30 fps", r.out)
    check.has("...the default too", "yes nimbie * logitech.0991", r.out)
    check.has("-V names both, in the order they are read", f"config: {w.farm}/my-camera.conf.GLOBAL, {w.conf}", r.out)
    (w.farm / "my-camera.conf.GLOBAL").unlink()
    (w.folder / "global").mkdir()
    (w.folder / "global" / "c").write_text(DEFAULT_CONFIG)
    w.conf.rename(w.farm / "my-camera")
    w.conf.symlink_to(w.folder / "global" / "c")
    check.has("under the plain name, the file a link finds in the common tree is the common one", "nimbie * logitech.0991 -",
              w.run("list").out)


def t_config_search(w: World, check: Checks) -> None:
    one = "[camera {}]\npicture = macos\ndevice = FaceTime\n"
    home, named, by_env = w.home / ".my-camera.conf", w.folder / "named", w.folder / "env"
    for file, name in ((home, "home"), (named, "named"), (by_env, "env")):
        file.write_text(one.format(name))
    check.has("the site's directory comes before HOME", "desk *", w.run("list").out)
    w.conf.unlink()
    check.has("...then HOME's", "home * apple.facetime -", w.run("list").out)
    (w.home / ".my-camera.conf.GLOBAL").write_text(one.format("never"))
    check("a .GLOBAL is read in the site's directory only", "never" not in w.run("list").out)
    check.has("--config goes before the search", "named * apple.facetime -", w.run("list", f"--config={named}").out)
    check.has("$MY_CAMERA_CONFIG before all", "env * apple.facetime -",
              w.run("--config", os.fspath(named), "list", MY_CAMERA_CONFIG=os.fspath(by_env)).out)
    check.has("a named file that is not there is an error", "ERROR 008 [2]: --config: there is no /none",
              w.run("--config", "/none", "list").err)
    home.unlink()
    r = w.run("list")
    check("no config: an error", r.rc == 1, r.all())
    check.has("...offering where to write one", f"ERROR 007 [1]: no config: which cameras there are is yours to say. "
              f"Write one, most common place first: - my-camera --create-config > /etc/my-camera.conf "
              f"- my-camera --create-config > {home}", r.err)
    w.site.write_text(w.site.read_text() + 'CONFIG_OFFER_DIR="/site/etc"\nCONFIG_OFFER_NOTE="linked nightly"\n')
    check.has("...the site's own place first, with its note",
              "place first: - my-camera --create-config > /site/etc/my-camera.conf (linked nightly)", w.run("list").err)


def t_config_errors(w: World, check: Checks) -> None:
    def said(text: str) -> str:
        w.conf.write_text(text)
        return w.run("list").all()
    for what, text, wanted in (
            ("a key no module asks for", DEFAULT_CONFIG + "sise = 4\n", "019 [2]: [camera desk] sise: no such key"),
            ("a key of [my-camera]", "[my-camera]\nfilm = x\n", "014 [2]: [my-camera] film: no such key"),
            ("a section of another name", "[kamera x]\n", "013 [2]: [kamera x]: a section is"),
            ("a camera's name", "[camera a/b]\n", "013 [2]: [camera a/b]: a section is"),
            ("no camera", "[my-camera]\n", "015 [2]: no [camera <name>] section"),
            ("a default that is no camera", DEFAULT_CONFIG.replace("= desk", "= x"), "016 [2]: [my-camera] default = x"),
            ("a rotation", DEFAULT_CONFIG.replace("= 90 ", "= 45 "), "017 [2]: [camera desk] rotate = 45: it takes 90"),
            ("no device", "[camera x]\npicture = macos\n", "024 [2]: [camera x] needs device = the beginning of a name"),
            ("a size", DEFAULT_CONFIG.replace("1920x1080", "1080p"), "025 [2]: [camera desk] size = 1080p"),
            ("a framerate", DEFAULT_CONFIG.replace("= 30", "= 0"), "026 [2]: [camera desk] framerate = 0"),
            ("bounds the wrong way round", DEFAULT_CONFIG.replace("tilt      = ", "tilt = 60 to -60, top"),
             "077 [2]: [camera desk] tilt = 60 to -60, top: it takes <low> to <high>"),
            ("bounds to no edge", DEFAULT_CONFIG.replace("pan       = ", "pan = -80 to 80, up"), "077 [2]: [camera desk] pan"),
            ("a USB address", DEFAULT_CONFIG.replace("3564:ff02", "obsbot"), "029 [2]: [camera desk] usb = obsbot"),
            ("a login in the stream's address", "[camera x]\npicture = rtsp\nurl = rtsp://me:s/cr@et@192.0.2.20/11\n",
             "086 [2]: [camera x] url = rtsp://***@192.0.2.20/11: it takes rtsp://<camera>"),
            ("...in the camera's", "[camera x]\npicture = rtsp\nurl = rtsp://192.0.2.20/11\ncontrol = instar\nweb = http://me:x@192.0.2.20\n",
             "080 [2]: [camera x] web = http://***@192.0.2.20: it takes http://<camera>"),
            ("a second camera of the name", DEFAULT_CONFIG + "[camera DESK]\npicture = macos\ndevice = x\n", "071 [2]"),
            ("a films directory without its beginning", "[my-camera]\nfilms = x\n" + NIMBIE, "072 [2]: [my-camera] films = x"),
            ("no config text at all", "desk\n", "011 [2]: File contains no section headers")):
        check.has(f"{what} is refused", f"[2] ERROR {wanted}", said(text))
    check("...and nothing else is said of a camera", "ffmpeg" not in w.calls(), w.calls())


def t_site_conf(w: World, check: Checks) -> None:
    w.site.write_text("DATA_BASE_DIR=/x\n")
    check.has("a line that is not KEY=\"value\" is an error", f"ERROR 005 [1]: {w.site}:1:", w.run("list").err)
    w.site.unlink()
    w.site.symlink_to("/nowhere/site.conf")
    check.has("a link to nothing is an error", "ERROR 003 [1]: cannot read", w.run("list").err)
    w.site.unlink()
    check("no site file: the neutral place", w.run("list", "--config", os.fspath(w.conf)).rc == 0
          and Site().state() == Path("/var/db", user(), "my-camera"), Site().state())
    base = w.folder / "none"
    w.site.write_text(f'DATA_BASE_DIR="{base}"\n')
    r = w.run("--config", os.fspath(w.conf), "save", "x")
    check.has("a state directory that cannot be made: the command that makes its parent", f"ERROR 006 [1]: cannot make "
              f"{base}/{user()}/my-camera (No such file or directory): films and presets are kept there - as root: install "
              f"-d -m 700 -o {user()} {base}/{user()}", r.err)


# ---- turning -------------------------------------------------------------------------------------

class Turner:
    """A stand-in Control on a clock of its own, so that its seconds take none: it turns at SPEED degrees
    a second, DELAY after it is told; ignores the tilt of the first DROPS moves; never rests when
    RESTLESS; does not say where it looks on BLIND axes."""

    def __init__(self, pose: Pose, speed: float = 40, delay: float = 0, drops: int = 0, restless: bool = False,
                 blind: Sequence[Axis] = ()) -> None:
        self.time, self.moves = 0.0, list[Pose]()
        self._at, self._to, self._start = pose, pose, 0.0
        self._speed, self._delay, self._drops, self._restless, self._blind = speed, delay, drops, restless, blind

    def monotonic(self) -> float:
        return self.time

    def sleep(self, seconds: float, /) -> None:
        self.time += seconds

    def ranges(self) -> dict[Axis, Range]:
        return {axis: Range(-180, 180, "") for axis in AXES}

    def settings(self) -> list[Setting]:
        return []

    def set(self, name: str, value: float | bool) -> None:
        raise AssertionError(name)

    def others(self) -> str:
        return "somebody else"

    def presets(self) -> None:
        return None

    def pose(self) -> Pose:
        if self._restless:
            return Pose(pan=self.time * 5)
        step = self._speed * max(0.0, self.time - self._start)
        now = {axis: value if isinstance(value, str) or isinstance(was := self._at.values()[axis], str)
               else was + max(-step, min(step, value - was)) for axis, value in self._to.values().items()}
        return only(pose_from(now), set(AXES) - set(self._blind))

    def move(self, to: Pose) -> None:
        self.moves.append(to)
        blind, self._blind = self._blind, ()
        self._at = self.pose()
        self._blind = blind
        tilt = self._at.tilt if len(self.moves) <= self._drops or to.tilt is None else to.tilt
        self._to = dataclasses.replace(self._at, **{**to.values(), "tilt": tilt})
        if self.time >= self._start:            # else it has not even begun the last one
            self._start = self.time + self._delay

    def correct(self, to: Pose) -> None:
        self.move(to)


def t_arrive_slowly(w: World, check: Checks) -> None:
    c = Turner(Pose(-50, 0), speed=20)
    look = arrive(c, Pose(30, 10), c)
    check("it is waited for: 80 degrees at 20 a second", look.still and look.pose == Pose(30, 10), look)
    check("...told once", len(c.moves) == 1, c.moves)
    check("...and timed until it got there, not until that was sure", 4 <= look.took <= 4.4, look)
    c = Turner(Pose(0, 0), speed=40)
    look = arrive(c, Pose(pan=20), c)
    check("an axis that is not named is not turned", look.pose == Pose(20, 0) and c.moves == [Pose(pan=20)], c.moves)


def t_arrive_late_start(w: World, check: Checks) -> None:
    c = Turner(Pose(0, 0), delay=1.5)
    look = arrive(c, Pose(40, 0), c)
    check("one that stands still before it starts is not taken for arrived", look.pose == Pose(40, 0), look)


def t_arrive_dropped_tilt(w: World, check: Checks) -> None:
    c = Turner(Pose(0, 30), drops=1)            # as the Tiny 3: sent 20 and 30 more, the tilt fell short
    look = arrive(c, Pose(20, -10), c)
    check("a tilt that got lost is sent again", look.pose == Pose(20, -10) and len(c.moves) == 2, (look, c.moves))
    c = Turner(Pose(0, 30), drops=9)
    look = arrive(c, Pose(20, -10), c)
    check("...five times at most", look.still and look.pose == Pose(20, 30) and len(c.moves) == 6, (look, c.moves))
    check("...and the tilt is what did not arrive", apart(look.pose, Pose(20, -10)) == ["tilt"], look)


def t_arrive_already_there(w: World, check: Checks) -> None:
    c = Turner(Pose(20, -90, 0, "auto"))
    look = arrive(c, Pose(20, -90, 0, "auto"), c)
    check("one that is there already is told nothing", look.still and c.moves == [], c.moves)
    look = arrive(c, Pose(40, -90, 0, "auto"), c)
    check("...one that has to turn, only the axis that does", look.pose.pan == 40 and c.moves == [Pose(pan=40)], c.moves)


def t_arrive_never_still(w: World, check: Checks) -> None:
    c = Turner(Pose(0, 0), restless=True)
    look = arrive(c, Pose(20, 0), c)
    check("one that never rests is given up after 30 s", not look.still and 30 <= c.time < 31, (look, c.time))
    look = settle(c, 10, c)
    check("settle gives up at its own limit", not look.still and 40 <= c.time < 41.5, (look, c.time))


def t_arrive_blind(w: World, check: Checks) -> None:
    c = Turner(Pose(0, 0, 0, "auto"), blind=("zoom",), drops=1)
    look = arrive(c, Pose(20, 10, 50), c)
    check("an axis it cannot read back does not keep it from arriving", look.still and look.pose.pan == 20, look)
    check("...and is sent once, the one that got lost again", c.moves == [Pose(20, 10, 50), Pose(tilt=10)], c.moves)
    check("near is within 1", apart(Pose(29, -9.2), Pose(30, -10)) == [] and apart(Pose(28.9), Pose(30)) == ["pan"])
    check("a focus of its own is no number", apart(Pose(focus="auto"), Pose(focus=50)) == ["focus"])


# ---- the cameras' modules ------------------------------------------------------------------------

def t_usb_stand_in(w: World, check: Checks) -> None:
    """2026-12-23 02:28: `live angles` failed, the drawing still at tilt -93 20 s after the test had set -50: a request
    that was being answered meanwhile had written the old state over it."""
    from_test = threading.Thread(target=w.usb_is, args=(usb_state(-1, -50),))

    def meanwhile() -> float:
        if not from_test.ident:
            from_test.start()
            from_test.join(0.3)
        return time.time()
    StandInUsb(w.usb, meanwhile).ctrl_transfer(None, 0xA1, 0x81, 0x0D00, 0x0100, array.array("B", bytes(8)), 0)
    from_test.join()
    check("what a test sets while a request is answered is kept", w.looks()["tilt"] == -50, w.looks())


def t_uvc_reads(w: World, check: Checks) -> None:
    import control_uvc
    section = Section("desk", {"usb": "3564:FF02"}, w.state)
    c = control_uvc.Uvc(section, lambda: cast(control_uvc.Backend, StandInUsb(w.usb)))
    terminal = control_uvc.camera_terminal(TINY3)
    check("the Tiny 3's camera terminal is found in its descriptor", terminal == control_uvc.Terminal(0, 1, 0x023E3A, 3, 0xF7DF),
          terminal)
    check("its ranges are the ones it answers, in degrees", c.ranges() == {
        "pan": Range(-130, 130, ""), "tilt": Range(-90, 90, ""), "zoom": Range(0, 100, ""),
        "focus": Range(0, 100, "", auto=True)}, c.ranges())
    check("the recorded 108000 is 30 degrees", TINY3_SAYS[0x0D][0x81][:8] == "e0a50100" and c.pose() == HOPPER_NOW, c.pose())
    w.usb_is(usb_state(read_only=0x0B))
    c = control_uvc.Uvc(section, lambda: cast(control_uvc.Backend, StandInUsb(w.usb)))
    check("what it lists and does not let be set is no axis", list(c.ranges()) == ["pan", "tilt", "focus"], c.ranges())
    w.usb_is(usb_state(no_controls=1))
    c = control_uvc.Uvc(section, lambda: cast(control_uvc.Backend, StandInUsb(w.usb)))
    check("a camera that lists no control has no axis", c.ranges() == {} and c.pose() == Pose(), c.ranges())


def t_uvc_moves(w: World, check: Checks) -> None:
    import control_uvc
    c = control_uvc.Uvc(Section("desk", {"usb": "3564:ff02"}, w.state),
                        lambda: cast(control_uvc.Backend, StandInUsb(w.usb)))
    c.move(Pose(pan=-20))
    check("a turn of the pan alone leaves the tilt", c.pose() == Pose(-20, 0, 0, "auto"), c.pose())
    c.move(Pose(tilt=-10.5, zoom=40))
    check("...of the tilt alone the pan", c.pose() == Pose(-20, -10, 40, "auto"), c.pose())
    c.move(Pose(focus=50))
    check("a focus by number switches its own off", c.pose().focus == 50, c.pose())
    c.move(Pose(focus="auto"))
    check("...and auto on again", c.pose() == Pose(-20, -10, 40, "auto"), c.pose())


class LateClock:
    """A clock of its own, so that its seconds take none; each sleep ends LATE seconds after it should,
    as it does on a busy machine."""

    def __init__(self, late: float) -> None:
        self.now, self._late = time.time(), late

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float, /) -> None:
        self.now += seconds + self._late


def t_uvc_by_speed(w: World, check: Checks) -> None:
    import control_uvc
    def camera(late: float = 0, **more: float) -> tuple[control_uvc.Uvc, LateClock]:
        clock = LateClock(late)
        w.usb_is(usb_state(2, 0, **more))
        return control_uvc.Uvc(Section("desk", {"usb": "3564:ff02"}, w.state),
                               lambda: cast(control_uvc.Backend, StandInUsb(w.usb, clock.monotonic)), clock), clock
    c, clock = camera()
    c.move(Pose(tilt=-90))
    check("an angle takes the Tiny 3 to tilt -59 and no further", c.pose().tilt == -59, c.pose())
    look = arrive(c, Pose(-6, -90), clock)
    check("...by speed it gets to look straight down", look.still and apart(look.pose, Pose(-6, -90)) == [], look)
    c.correct(Pose(pan=-20))
    before = c.pose()
    clock.sleep(0.3)
    check("...and is stopped after every push", c.pose() == before, (before, c.pose()))
    for late in (0.04, 0.08, 0.15):         # macado, in a suite run by the daemon: tilt -92 after 9 s
        c, clock = camera(late)
        look = arrive(c, Pose(-6, -90), clock)
        check(f"...also when each push ends {late} s late", look.still and apart(look.pose, Pose(-6, -90)) == [], look)
    c, clock = camera(stops_lost=3)
    c.correct(Pose(pan=-20))
    before = c.pose()
    clock.sleep(0.3)
    check("...and is stopped when the first requests for it are lost", c.pose() == before and not w.looks()["stops_lost"], (before, c.pose()))
    c, clock = camera(read_only=0x0E)
    look = arrive(c, Pose(20, -30), clock)
    check("a camera without speeds is sent the angle", look.pose == Pose(20, -30, 0, "auto"), look)


def t_uvc_impossible(w: World, check: Checks) -> None:
    """2026-12-27, a Tiny 3 used by two programs: live showed "brightness -25880  contrast 39656  saturation 39656  hue -25880"."""
    import control_uvc
    def said() -> dict[str, float]:
        c = control_uvc.Uvc(Section("desk", {"usb": "3564:ff02"}, w.state), lambda: cast(control_uvc.Backend, StandInUsb(w.usb)))
        return {setting.name: setting.value for setting in c.settings()}
    w.usb_is(usb_state())
    right = said()
    check("as it answers when all is well", right["brightness"] == right["contrast"] == 50, right)
    for garbled in (1, 5, 12):                  # one wrong value; its range too; for longer
        w.usb_is(usb_state(garbled=garbled))
        check(f"{garbled} impossible answer(s): asked again until they make sense", said() == right, said())
    w.usb_is(usb_state(garbled=9999))
    r = w.run("save", "desk", "x", "picture")
    check.has("it never makes sense: an error, which says what came", "ERROR 119 [1]: desk: impossible answer: gain 39656, its range 39656 to 39656 - asked 5 times; "
              "does another program use the camera? -- close it, or plug the camera in anew", r.all())
    check("...and no preset keeps such a number", not list(w.state.rglob("presets/desk/*.json")), r.all())


def t_uvc_together(w: World, check: Checks) -> None:
    """2026-12-27: `aim` beside a live picture, both at the camera at once: "manchmal ist das Bild SEHR KOMISCH"."""
    import control_uvc
    w.state.mkdir(parents=True, exist_ok=True)
    w.usb_is(usb_state())
    c = control_uvc.Uvc(Section("desk", {"usb": "3564:ff02"}, w.state), lambda: cast(control_uvc.Backend, StandInUsb(w.usb)))
    with (w.state / "usb-3564-ff02.lock").open("w") as other:       # as another my-camera holds it
        fcntl.flock(other, fcntl.LOCK_EX)
        p = w.start("list", "desk")
        check("while one asks the camera, the other waits", not wait_for(lambda: p.poll() is not None, 2), p.poll())
    out, err = p.communicate(timeout=20)
    check("...and gets its answer then", p.returncode == 0 and "pan 30" in out and not err, (out, err))
    check("one after the other is as ever", c.pose() == HOPPER_NOW and len(c.settings()) > 5, c.pose())


def t_uvc_errors(w: World, check: Checks) -> None:
    w.usb_is(usb_state(gone=1))
    check.has("a camera that is not on USB", "ERROR 033 [1]: desk: no USB device 3564:ff02 - plugged in? -- else name "
              "it in [camera desk] usb", w.run("aim", "pan=1").all())
    w.usb_is(usb_state(silent=1))
    r = w.run("aim", "pan=1")
    check.has("one that does not answer", "[1] ERROR 034 [1]: desk: USB device 3564:ff02 does not answer: [Errno 60] "
              "Operation timed out - unplugged, or held by another program?", r.all())
    r = w.run("list")
    check.has("...is in the list all the same", "desk * obsbot.tiny-3 ? 1080x1920 30 fps ?", r.out)
    check.has("...the reason after it", "WARNING: desk: USB device 3564:ff02 does not answer", r.err)
    check("...and the list is done", r.rc == 0, r.rc)
    backend = w.home / ".python.venv" / SCRIPT_NAME / "lib"
    next(backend.rglob("libusb1.py")).write_text("def get_backend():\n    return None\n")
    check.has("no libusb: the error names what brings it", "ERROR 032 [1]: desk: pyusb finds no libusb, which turns a "
              "camera over USB - brew install libusb", w.run("save", "x").all())


HOPPER_NOW: Final = Pose(30, 0, 0, "auto")      # where the recorded Tiny 3 looked


def t_mac_app(w: World, check: Checks) -> None:
    w.program("codesign", 'exec /usr/bin/codesign "$@"\n')
    app = w.state / "MyCamera.app"
    r = w.run("still", "nimbie")
    check.has("a first still builds the app and says so", f"built {app} (Info.plist missing; MyCamera missing; signed ad "
              "hoc)", r.all())
    plist = (app / "Contents" / "Info.plist").read_text()
    check("it asks for camera and microphone",
          "NSCameraUsageDescription" in plist and "NSMicrophoneUsageDescription" in plist, plist)
    def signed() -> int:
        return subprocess.run(["/usr/bin/codesign", "-v", os.fspath(app)], capture_output=True, check=False).returncode
    check("its signature holds", signed() == 0)
    check("a second still builds nothing", "built" not in w.run("still", "nimbie").all())
    (app / "Contents" / "Info.plist").write_text(plist + "<!-- edited -->\n")
    check.has("an app that differs is built again", "(Info.plist differs; signed ad hoc)", w.run("still", "nimbie").out)
    check("...and signed", signed() == 0)
    subprocess.run(["/usr/bin/codesign", "--remove-signature", os.fspath(app)], check=False, capture_output=True)
    check.has("...so is one whose signature is gone", "(codesign -v [1]:", w.run("still", "nimbie").out)


def t_mac_devices(w: World, check: Checks) -> None:
    import picture_macos
    found = picture_macos.devices_in(DEVICES)
    check("the names ffmpeg lists, without what it says behind them", found == picture_macos.Devices(
        ("FaceTime HD Camera", "USB Camera VID:1133 PID:2449", "OBSBOT Tiny 3 StreamCamera", "Capture screen 0"),
        ("OBSBOT Tiny 3 Microphone", "Unknown USB Audio Device")), found)
    r = w.run("still", "nimbie")
    check("a still", r.rc == 0, r.all())
    check.has("a name goes to ffmpeg up to its first ':', which separates the sound there",
              "-f avfoundation -framerate 5 -video_size 1600x1200 -pixel_format uyvy422 -i USB Camera VID:Unknown USB "
              "Audio Device -r 5 -update 1 -atomic_writing 1 -q:v 2 -y", w.calls())
    w.conf.write_text(f"[my-camera]\nfilms = {w.folder}/elsewhere\n[camera x]\npicture = macos\ndevice = FaceTime\n"
                      "rotate = 180\n")
    r = w.run("still")
    check.has("no size, framerate and sound: none is asked for", "ffmpeg -nostdin -hide_banner -f avfoundation "
              "-pixel_format uyvy422 -i FaceTime:none -vf hflip,vflip -r 5", w.calls())
    check.has("films go where the config says", f"x: {w.folder}/elsewhere/", r.out)
    w.conf.write_text("[camera x]\npicture = macos\ndevice = FaceTime\nsound = Tuba\n")
    r = w.run("still")
    check.has("a microphone that is not there is an error, and nothing is taken", 'ERROR 027 [1]: x: no microphone whose '
              'name starts with "Tuba" - macOS lists: OBSBOT Tiny 3 Microphone, Unknown USB Audio Device', r.err)
    (w.folder / "devices").write_text("dyld: Library not loaded\n")
    check.has("an ffmpeg that lists nothing is no empty list", "ERROR 023 [1]: ffmpeg does not list this Mac's cameras "
              "[251]: dyld: Library not loaded", w.run("still").err)
    (w.bin / "ffmpeg").unlink()
    check.has("no ffmpeg: the error says what brings it", "ERROR 001 [1]: ffmpeg is not on the PATH", w.run("still").err)


NEW_PICTURE: Final = """\
from my_camera import About, FilmJob

class New:
    def __init__(self, section):
        self.secret = section.get("login")
    def about(self):
        return About("192.0.2.20", None, "")
    def absent(self):
        return None
    def job(self):
        return FilmJob(("-f", "concat", "-i", "pipe:0"), "rtsp://" + self.secret + "@192.0.2.20", (self.secret,), False,
                       "none")

def make(section):
    return New(section)
"""
NEW_CONTROL: Final = """\
from my_camera import Pose, Range

class New:
    def ranges(self):
        return {"pan": Range(0, 100, "%"), "tilt": Range(0, 100, "%")}
    def pose(self):
        return Pose(20, 50)
    def move(self, to):
        pass
    def correct(self, to):
        self.move(to)
    def others(self):
        return "its park timer"
    def presets(self):
        return None

def make(section):
    return New()
"""


def t_new_kind(w: World, check: Checks) -> None:
    folder = w.folder / "tool"
    folder.mkdir()
    for file in modules():
        shutil.copy(file, folder)
    (folder / "picture_new.py").write_text(NEW_PICTURE)
    (folder / "control_new.py").write_text(NEW_CONTROL)
    w.tool(folder)
    w.conf.write_text("[camera entrance]\npicture = new\ncontrol = new\nlogin = me:s/cret\n")
    r = w.run("list")
    check.has("a file beside the others is a new kind of camera", "entrance * new.entrance - new pan 20 % tilt 50 %", r.all())
    r = w.run("film", "--", "sh", "-c", "exit 0")
    check("...which films", r.rc == 0, r.all())
    check.has("...by no app", "ran from about +", r.out)
    check("...by no app", "open" not in w.calls(), w.calls())
    check.has("what it hands to ffmpeg is on ffmpeg's standard input", "it reads: rtsp://***@192.0.2.20", w.film("log"))
    r = w.run("aim", "pan=20", "tilt=80")
    check.has("one that stands elsewhere did not arrive", "ERROR 018 [1]: entrance did not arrive: wanted tilt 80 %, it "
              "stands at tilt 50 % - its park timer", r.err)
    check("its login is in no file and on no command line", not [f for f in w.state.rglob("*") if f.is_file()
          and "s/cret" in f.read_text(errors="replace")] and "s/cret" not in w.calls(), w.calls())
    seen = [without(("me:s/cret",), x) for x in ("rtsp://me:s/cret@x", "me%3As%2Fcret", "me%3As/cret")]
    check("...as written and percent-encoded", seen == ["rtsp://***@x", "***", "***"], seen)


class StandInstar:
    """An INSTAR IN-8415 at an address of this machine, as INSTAR documents it: `param.cgi` for one user, its
    presets with their places. It turns at SPEED percent a second (0: at once). FAULT: `refused`, it takes no
    login; `219`, it answers that to all; `strange`, it is another machine; `mute`, it never answers; `next`, it
    keeps a preset under the next number; `pushed`, somebody turns it on from every preset."""
    USER, PASSWORD = "viewer", "s/cr:et %41@"

    def __init__(self, w: World, speed: float = 0) -> None:
        import http.server
        self.fault, self.asked = "", list[str]()
        self.presets: dict[int, tuple[str, float, float]] = {1: ("door", 20, 50), 3: ("2", 70, 10)}
        self._speed, self._from, self._to, self._since = speed, (20.0, 50.0), (20.0, 50.0), time.monotonic()
        camera = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                status, text = camera._answer(self.path, self.headers.get("Authorization", ""))
                self.send_response(status)
                self.end_headers()
                self.wfile.write(text.encode())

            def log_message(self, format: str, *args: object) -> None:
                pass
        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        self.port = self._server.server_address[1]
        w.conf.write_text(f"[camera entrance]\npicture = rtsp\nurl = rtsp://127.0.0.1:{self.port}/livestream/11\n"
                          f"control = instar\nweb = http://127.0.0.1:{self.port}\n")
        self.login = w.state / "logins" / "entrance"
        self.login.parent.mkdir(parents=True)
        self.login.write_text(f"{self.USER}:{self.PASSWORD}\n")
        self.login.chmod(0o600)

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def looks(self) -> tuple[float, float]:
        """Pan and tilt, now."""
        gone = (time.monotonic() - self._since) * self._speed if self._speed else 100
        pan, tilt = (a + max(-gone, min(gone, b - a)) for a, b in zip(self._from, self._to))
        return pan, tilt

    def turn(self, pan: float, tilt: float) -> None:
        self._from, self._to, self._since = self.looks(), (pan, tilt), time.monotonic()

    def _answer(self, path: str, login: str) -> tuple[int, str]:
        self.asked.append(path)
        if self.fault == "mute":
            time.sleep(30)
        if login != "Basic dmlld2VyOnMvY3I6ZXQgJTQxQA==" or self.fault == "refused":
            return 401, "<html>401 Unauthorized</html>"
        if self.fault == "strange":
            return 200, "<html>a printer</html>"
        asked = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(path).query, keep_blank_values=True))
        said = {"cmd": asked["cmd"].lower()}
        slot = int(asked.get("index", 0))
        if self.fault.isdecimal():
            return 200, f'cmd="{said["cmd"]}";\nresponse="{self.fault}";\n'
        if asked["cmd"] == "getptzstate":
            pan, tilt = (round(x) for x in self.looks())
            at = next((n for n, (_, *place) in self.presets.items() if place == [pan, tilt]), -1)
            said |= {"pan": f"{pan}", "tilt": f"{tilt}", "zoom": "-1", "focus": "-1", "index": f"{at}"}
        elif asked["cmd"] == "gotoRelPosition":
            pan, tilt = self.looks()
            self.turn(float(asked.get("pan", pan)), float(asked.get("tilt", tilt)))
        elif (asked["cmd"], asked["act"]) == ("getptzpreset", "goto"):
            _, pan, tilt = self.presets[slot]
            self.turn(pan + (9 if self.fault == "pushed" else 0), tilt)
        elif (asked["cmd"], asked["act"]) == ("getptzpreset", "get"):
            for n in range(1, 9):
                said |= {f"set[{n}]": f"{int(n in self.presets)}", f"name[{n}]": self.presets[n][0] if n in self.presets else ""}
        elif (asked["cmd"], asked["act"]) == ("setptzpreset", "set"):
            pan, tilt = self.looks()
            self.presets[slot + (self.fault == "next")] = asked["name"], round(pan), round(tilt)
        else:
            said["response"] = "204"
        return 200, "".join(f'{key}="{value}";\n' for key, value in ({"response": "200"} | said).items())


def t_instar(w: World, check: Checks) -> None:
    camera = StandInstar(w, speed=60)
    r = w.run("list")
    check.has("an INSTAR says where it looks, in percent, and at which of its presets", "entrance * instar.entrance - rtsp "
              "pan 20 % tilt 50 % (preset 1)", r.all())
    r = w.run("list", "entrance")
    check.has("its presets are the camera's, by the names its own page gives them", "can pan 0 to 100 %, tilt 0 to 100 % "
              "presets in the camera itself, 1 to 8: its own page and app show the same 1 door 3 2", r.all())
    r = w.run("aim", "tilt=80")
    check("an angle turns that axis alone", r.rc == 0 and "/param.cgi?cmd=gotoRelPosition&tilt=80" in camera.asked, (r.all(), camera.asked))
    check.has("...and is read back", "entrance: tilt 80 % [read back: 80;", r.out)
    r = w.run("aim", "Door")
    check.has("a preset is turned to by the camera itself, which says that it is there",
              "entrance: pan 20 % tilt 50 % (preset 1 door) [read back: preset 1;", r.out)
    check("...told once", sum("act=goto" in asked for asked in camera.asked) == 1, camera.asked)
    r = w.run("aim", "2")
    check.has("a label of digits, as INSTAR's page takes it, is found", "(preset 3 2) [read back: preset 3;", r.all())
    camera.turn(30, 31)
    time.sleep(1)
    r = w.run("save", "tray")
    check.has("a new label gets the camera's lowest free number", "entrance: preset 2 tray = pan 30 % tilt 31 %", r.all())
    check("...and is in the camera, not in my-camera's files", camera.presets.get(2) == ("tray", 30, 31)
          and not (w.state / "presets").exists(), camera.presets)
    camera.turn(5, 5)
    time.sleep(1)
    check.has("at no preset, `list` names none", "looks at pan 5 % tilt 5 % can", w.run("list", "entrance").all())
    r = w.run("aim", "2")
    check.has("a number is a number before it is a label", "(preset 2 tray)", r.all())
    camera.turn(40, 41)
    r = w.run("save", "2")
    check.has("one that is saved over keeps its label", "entrance: preset 2 tray = pan 40 % tilt 41 % (was: tray)", r.all())
    r = w.run("film", "door", "--", "sh", "-c", "exit 0")
    check("a film turns it first", r.rc == 0 and "(preset 1 door)" in r.out, r.all())
    check.has("...and ffmpeg gets the address on its standard input", f"it reads: file 'rtsp://viewer:***@127.0.0.1:{camera.port}"
              "/livestream/11'", w.film("log"))
    r = w.run("-D", "list")
    check.has("-D shows what the camera is asked and what it says", f"~~~ http://127.0.0.1:{camera.port}/param.cgi?cmd=getptzstate "
              '~ HTTP 200: response="200"; cmd="getptzstate"; pan="20";', r.err)
    told = "".join((*camera.asked, w.calls(), r.all(), *(f.read_text(errors="replace") for f in w.state.rglob("*")
                                                       if f.is_file() and f != camera.login)))
    check("its password is in no address, no output, no file and on no command line",
          not re.search(r"cr:et|cr%3Aet|dmlld2Vy", told, re.IGNORECASE), told)
    camera.close()


def t_instar_is_not_there(w: World, check: Checks) -> None:
    camera = StandInstar(w)
    for fault, wanted in (("219", "ERROR 084 [1]: entrance: getptzstate: its user may not do that [response 219]"),
                          ("299", "ERROR 084 [1]: entrance: getptzstate: it refused [response 299]"),
                          ("refused", "ERROR 082 [1]: entrance: it does not take the login [HTTP 401]"),
                          ("strange", "ERROR 083 [1]: entrance: 127.0.0.1 does not answer as an INSTAR does [HTTP 200]"),
                          ("mute", "ERROR 081 [1]: entrance: 127.0.0.1 does not answer: timed out")):
        camera.fault = fault
        check.has(f"{fault}: said as what it is", wanted, w.run("aim", "pan=20").err)
    r = w.run("diag", "complete", "aim")
    check("a Tab offers the rest", "entrance:camera" in r.out and "pan=:" in r.out and r.err == "", r.all())
    began = time.monotonic()
    check("...and waits a second for a camera, no longer", soon(lambda: list[Preset]() if time.sleep(30) else []) == []
          and time.monotonic() - began < 20, time.monotonic() - began)
    camera.fault = "219"
    check.has("a call that names no place says so, whatever the camera says", "[2] ERROR 051 [2]: aim: where to? a preset, or pan=<n> "
              "tilt=<n> zoom=<n> focus=<n>|auto sharpness=<n> ... - presets of entrance: not known", w.run("aim", "entrance").all())
    r = w.run("list", "entrance")
    check.has("one that does not say its presets is listed all the same", "presets not known: in the camera itself", r.out)
    check("...with a warning", r.rc == 0 and "WARNING: entrance: getptzstate: its user" in flat(r.err), r.all())
    camera.fault = "pushed"
    r = w.run("still", "2")
    check.has("one that does not stay at its preset did not arrive, and nothing is taken", "ERROR 018 [1]: entrance did not "
              "arrive: wanted preset 3, it stands at preset none - nothing was taken - its home, park or alarm position may, or "
              "somebody on its own page or in its app - or two of its presets hold the same view", r.err)
    camera.fault = "next"
    r = w.run("save", "tray")
    check.has("one that keeps it under another number is found out", "ERROR 085 [1]: entrance: it was told to keep preset 2 "
              "tray, and has now: 1 door, 3 tray", r.err)
    camera.fault = ""
    camera.presets |= {n: (f"p{n}", 0, 0) for n in range(1, 9)}
    camera.presets[5] = ("a:b c", 0, 0)
    before = dict(camera.presets)
    for name in ("tray", "9"):
        r = w.run("save", name)
        check.has(f"save {name}: no ninth", "ERROR 090 [2]: entrance keeps presets 1 to 8 only: nothing was saved - it has 1 p1,", r.err)
    check("...and none was touched", camera.presets == before, camera.presets)
    check("a name with a colon is one word on Tab", r"a\:b c:preset 5 of entrance" in w.run("diag", "complete", "aim").out)
    for text, mode, wanted in ((None, 0, "ERROR 087 [1]: entrance: cannot read its login"), ("a:b\n", 0o644, "ERROR 088 [1]"),
                               ("onlyme\n", 0o600, "ERROR 089 [1]"), ("a:b\nc:d\n", 0o600, "ERROR 089 [1]")):
        camera.login.unlink()
        if text is not None:
            camera.login.write_text(text)
            camera.login.chmod(mode)
        r = w.run("aim", "pan=20")
        check.has(f"a login file {text!r}, {mode:o}", wanted, r.err)
        check("...what is in it is not shown", "onlyme" not in r.all() and "a:b" not in r.all(), r.all())
        if text is None:
            camera.login.touch()
    camera.close()
    r = w.run("list", "entrance")
    check.has("switched off, it is not there", f"entrance: not there, rtsp://127.0.0.1:{camera.port}/livestream/11, its own size "
              f"model instar.entrance why 127.0.0.1:{camera.port} does not answer: Connection refused", r.all())
    check("...which is no failure", r.rc == 0 and r.err == "", r.all())


def t_instar_live_keys(w: World, check: Checks) -> None:
    camera = StandInstar(w, speed=60)
    w.conf.write_text(w.conf.read_text() + "pan = 10 to 90, left\n")
    shown = read_config([w.conf], w.state).cameras[0].shown_ranges()
    check("a range of the config is in the camera's percent", shown["pan"] == Range(10, 90, "%", to="left")
          and shown["tilt"] == Range(0, 100, "%"), shown)
    w.conf.write_text(w.conf.read_text().replace("90, left", "90, right"))
    t = Terminal(w, "-V", "live")
    check("live shows its own presets", t.shows("presets: key 1: door, key 3: 2"), t.seen())
    wait_for(lambda: "help" in w.over(), 20)
    t.type("h")
    check("...h too, each by its number: the camera keeps where it looks, nothing else", wait_for(lambda: re.search(
        r"\}1\n[^\n]*\}preset door sets: view\n[^\n]*\}3\n[^\n]*\}preset 2 sets: view\n", w.over()) is not None, 20), w.over())
    check("...and nothing to reset, as it lets no setting be changed", "}reset" not in w.over(), w.over())
    t.type("3")
    check("a number turns it there", t.shows("(preset 3 2) [read back: preset 3;"), t.seen())
    t.type("\x1b[C")
    check("a cursor key by 2 percent", wait_for(lambda: camera.looks() == (72, 10)), camera.looks())
    t.type("s2tray\r")
    check("s saves the view in the camera", t.shows("presets: key 1: door, key 2: tray, key 3: 2"), t.seen())
    t.type("s9\x1b")
    check("...which has no ninth", t.shows("nothing was saved"), t.seen())
    camera.fault = "219"
    t.type("s")
    t.type("1")
    check("a camera that refuses is a WARNING, and the picture stays", t.shows("WARNING: entrance: getptzpreset: its user may not do "
          "that [response 219]"), t.seen())
    camera.fault = ""
    t.type("q")
    check("q closes it", t.ended() == "ended [0] as it was", t.seen())
    check("...and the preset is there", camera.presets.get(2) == ("tray", 72, 10) and 9 not in camera.presets, camera.presets)
    camera.close()


class StandInStream(threading.Thread):
    """A network camera's RTSP port. It asks for a Digest login and refuses that too, noting in `login` whether it was
    the right one; MUTE, it takes the connection and never says a word."""

    def __init__(self, user_name: str, password: str, mute: bool) -> None:
        super().__init__(daemon=True)
        self._user, self._password, self._mute = user_name, password, mute
        self.login = ""
        self._socket = socket.create_server(("127.0.0.1", 0))
        self.port = self._socket.getsockname()[1]
        self.start()

    def run(self) -> None:
        while True:
            talk, _ = self._socket.accept()
            threading.Thread(target=self._talk, args=(talk,), daemon=True).start()

    def _talk(self, talk: socket.socket) -> None:
        def md5(text: str) -> str:
            return hashlib.md5(text.encode(), usedforsecurity=False).hexdigest()
        with talk, contextlib.suppress(OSError):
            while asked := talk.recv(65536).decode():
                if self._mute:
                    time.sleep(60)
                method, number = asked.split()[0], re.search(r"CSeq: *(\d+)", asked)
                said = dict(re.findall(r'(\w+)="([^"]*)"', asked))
                if "response" in said:
                    ours = md5(f"{self._user}:cam:{self._password}"), "n1", md5(f"{method}:{said['uri']}")
                    self.login = "right" if (said["username"], said["response"]) == (self._user, md5(":".join(ours))) else "wrong"
                status = "200 OK" if method == "OPTIONS" else '401 Unauthorized\r\nWWW-Authenticate: Digest realm="cam", nonce="n1"'
                talk.sendall(f"RTSP/1.0 {status}\r\nCSeq: {number[1] if number else 0}\r\nContent-Length: 0\r\n\r\n".encode())


def t_rtsp_real_ffmpeg(w: World, check: Checks) -> None:
    """2026-12-22: ffmpeg 9.1 prints the whole address, password included, when a camera refuses."""
    if real_ffmpeg(w) is None:
        return check("skipped: there is no ffmpeg", True)
    w.tool(HERE)
    listed = w.run("list").out                          # 2026-12-28: this test filmed with the one real camera on the desk
    seen = subprocess.run(["ffmpeg", "-f", "avfoundation", "-list_devices", "true", "-i", ""], env=w.env(), capture_output=True, text=True, check=False)
    check("a test with the real ffmpeg sees the stand-in's cameras, never this Mac's", seen.stderr == DEVICES, (listed, seen.stderr))
    login = w.state / "logins" / "gate"
    login.parent.mkdir(parents=True)
    login.write_text(f"{StandInstar.USER}:{StandInstar.PASSWORD}\n")
    login.chmod(0o600)
    for mute, wanted in ((False, "401 Unauthorized"), (True, "Operation timed out")):
        stream = StandInStream(StandInstar.USER, StandInstar.PASSWORD, mute)
        w.conf.write_text(f"[camera gate]\npicture = rtsp\nurl = rtsp://127.0.0.1:{stream.port}/livestream/11\n")
        began = time.monotonic()
        r = w.run("still", "gate")                      # by name: alone, "still" takes the one camera that is plugged in
        log = w.film("log")
        check("a camera that never answers is given up" if mute else "a refused login is said", r.rc == 1 and wanted in r.err + log,
              (r.all(), log))
        check("...in time", time.monotonic() - began < 40, time.monotonic() - began)
        check("...the password in nothing that is shown or kept", "viewer:***@" in log and not re.search(
            r"cr:et|cr%3Aet", r.all() + log, re.IGNORECASE), (r.all(), log))
        check("...it got the right login" if not mute else "...none was sent", stream.login == ("" if mute else "right"), stream.login)
        shutil.rmtree(w.state / "films")


# ---- stills and films ----------------------------------------------------------------------------

def t_still(w: World, check: Checks) -> None:
    w.usb_is(usb_state(-46, 20, speed=60))
    w.preset("hopper", HOPPER)
    r = w.run("still", "hopper")
    check("a still", r.rc == 0 and r.err == "", r.all())
    check("...is printed as the README has it", re.search(
        rf"desk: {re.escape(os.fspath(w.state))}/films/\d{{4}}-\d\d-\d\d/\d{{6}}-desk\.jpg "
        r"\(0 KB, 1080x1920, ffmpeg \[255\]\)$", flat(r.out)), r.out)
    seen = json.loads(w.film("jpg"))
    check("it shows what the camera saw once it had arrived", (seen["pan"], seen["tilt"]) == (30, -10), seen)
    names = [name.split(".", 1)[1] for name in w.films()]
    check("beside it only what ffmpeg said stays", names == ["jpg", "log"], names)
    check.has("a rotation is ffmpeg's", "-i OBSBOT Tiny 3 StreamCamera:OBSBOT Tiny 3 Microphone -vf transpose=1 -r 5",
              w.calls())


def t_film_command(w: World, check: Checks) -> None:
    w.usb_is(usb_state(-46, 20, speed=60))
    w.preset("hopper", HOPPER)
    w.how("lag=1")
    r = w.run("film", "Hopper", "--", "sh", "-c", 'cat "$HOME/usb.json" > seen; echo "its own: $1"; sleep 1; exit 3', "x",
              "-V")
    check("a film's exit status is its command's", r.rc == 3, r.all())
    check("the command starts when the camera has arrived", json.loads((w.folder / "seen").read_text())["pan"] == 30)
    lines = r.out.splitlines()
    mine = lines.index("its own: -V") if "its own: -V" in lines else 0
    check("what follows -- is the command's, options too, and it writes to this terminal", mine > 0, r.out)
    check("the turn is said before it", re.search(r"desk: pan 30 tilt -10 zoom 0 focus auto \(preset 1 hopper\) \[read "
          r"back: 30, -10, 0, auto; 1\.\d s\]$", flat("\n".join(lines[:mine]))), r.out)
    said = re.search(r"desk: (\S+/\d{6}-desk\.mp4) \(0 KB, 1080x1920, ffmpeg \[255\]\) desk: `sh -c '.*' x -V` ran from "
                     r"\+(\d+\.\d) s to \+(\d+\.\d) s of the film, rc 3$", flat("\n".join(lines[mine + 1:])))
    check("the film and when in it the command ran, after it", said, r.out)
    if said:
        start, end = float(said.group(2)), float(said.group(3))
        # the sound began 1 s before the first picture, the turn took 1.3 s and 1 s to be sure; the command took 1 s,
        # between two times rounded to 0.1 s: 4.6 - 3.6 was less than 1 on 2026-12-23
        check("...counted from where the film begins, its sound", 3.2 <= start <= 12 and 0.85 <= end - start <= 6, r.out)
        check("...the film file is there", Path(said.group(1)).is_file())
    check("the film ends 2 s after the command", re.search(r"frame=\s+\d+", w.film("log")), w.film("log"))
    times = w.film("times")
    check("<base>.times has the film, its start on the clock and the command", re.match(
        r"film: .*\.mp4\nstart: \d{4}-\d\d-\d\dT[\d:.]+ \(as ffmpeg says\)\ncommand: sh -c .*\n`sh .* rc 3\n$", times), times)
    check("no other file stays", [n.split(".", 1)[1] for n in w.films()] == ["log", "mp4", "times"], w.films())


def t_film_seconds(w: World, check: Checks) -> None:
    began = time.monotonic()
    r = w.run("film", "nimbie", "--seconds", "1")
    took = time.monotonic() - began
    check("a film of 1 s", r.rc == 0 and r.err == "", r.all())
    check("...takes that and 2 s more", took >= 3, took)
    check.has("...with its size", "nimbie.mp4 (0 KB, 1600x1200, ffmpeg [255])", r.out)
    check("...no command is said to have run", "ran from" not in r.out and "command" not in w.film("times"), r.out)
    check.has("...with its sound, by the encoder that counts pictures at once, and none made up (2026-12-28: a film of 0 KB)", "-fps_mode vfr -c:v libx264 -preset ultrafast -tune "
              "zerolatency -crf 20 -pix_fmt yuv420p -c:a aac -b:a 96k -force_key_frames expr:gte(t,n_forced) -f tee -y [f=mp4:movflags=+hybrid_fragmented", w.calls())
    w.how("dies=5")
    r = w.run("film", "nimbie", "--seconds", "30")
    check("one that ends before its seconds are over failed", r.rc == 1 and "nimbie.mp4 (" in flat(r.out), r.all())
    check.has("...and says so", "s, before its 30 s were over (ffmpeg [1]) - Error during demuxing: Input/output error",
              r.err)


def t_film_ends_early(w: World, check: Checks) -> None:
    w.how("dies=15")
    r = w.run("film", "nimbie", "--", "sh", "-c", "sleep 5; exit 5")
    check("the exit status stays the command's", r.rc == 5, r.all())
    said = re.search(r"WARNING: nimbie: the film ended at \+(\d\.\d) s, before `sh -c 'sleep 5; exit 5'` did "
                     r"\(ffmpeg \[1\]\) - Error during demuxing: Input/output error$", flat(r.err))
    check("a film that ended before its command is a WARNING", said, r.err)
    check("...with the moment it ended, not the one it was seen", said and 1.4 <= float(said.group(1)) <= 4.6, r.err)
    check("...and what there is of it is kept", "nimbie.mp4 (0 KB" in flat(r.out), r.out)


def t_film_turned(w: World, check: Checks) -> None:
    (w.folder / "turned").write_text(usb_state(60, 0))
    r = w.run("film", "--", "cp", "turned", "home/usb.json")
    check("a camera that turned during its film fails nothing", r.rc == 0 and "desk.mp4" in r.out, r.all())
    check.has("...and is a WARNING", "WARNING: desk turned during the film: pan 30 -> 60 - its own tracking or gesture "
              "control, or another program (OBSBOT Center?)", r.err)


def t_film_not_arrived(w: World, check: Checks) -> None:
    w.usb_is(usb_state(-46, 20, drops=99, held=1))
    w.preset("hopper", HOPPER)
    r = w.run("film", "hopper", "--", "touch", "started")
    check("a camera that did not arrive is an error", r.rc == 1, r.all())
    check.has("...as the README has it", "ERROR 018 [1]: desk did not arrive: wanted tilt -10, it stands at tilt 20 "
              "- `touch started` was not started - its own tracking or gesture control, or another program (OBSBOT "
              "Center?)", r.err)
    check("the command was not started", not (w.folder / "started").exists())
    check("nothing is left of the film", w.films() == [], w.films())


def t_film_unsettled(w: World, check: Checks) -> None:
    w.usb_is(json.dumps({**json.loads(usb_state(-100, speed=6)), "pan_to": 100}))
    r = w.run("film", "--seconds", "1")
    check("a camera nobody turned and that does not rest is filmed all the same", r.rc == 0 and "desk.mp4" in r.out, r.all())
    check.has("...with a WARNING", "WARNING: desk still turns after 10 s: taken all the same", r.err)


def t_no_first_picture(w: World, check: Checks) -> None:
    (w.folder / "bad").write_text(          # ffmpeg 9.1, asked for a size the Tiny 3 does not have
        "[in#0 @ 0xa83018000] Selected pixel format (yuv420p) is not supported by the input device.\n"
        "[in#0 @ 0xa83018000] Overriding selected pixel format to use uyvy422 instead.\n"
        "[in#0 @ 0xa83018000] Selected video size (1600x1200) is not supported by the device.\n"
        "[in#0 @ 0xa83018000] Supported modes:\n"
        + "".join(f"[in#0 @ 0xa83018000]   {width}x360@[{fps}.000000 {fps}.000000]fps\n"
                  for width in range(640, 660) for fps in (15, 30))
        + "[in#0 @ 0xa82c18000] Error opening input: Input/output error\nError opening input file 1:2.\n")
    w.how("bad=1")
    r = w.run("film", "nimbie", "--", "touch", "started")
    check.has("an ffmpeg that cannot open the camera: why, not the modes it lists", "ERROR 040 [1]: nimbie: no picture, "
              "ffmpeg ended before the first one [251] - Selected video size (1600x1200) is not supported by the device. "
              "- all ffmpeg said:", r.err)
    check("the command was not started", r.rc == 1 and not (w.folder / "started").exists(), r.rc)
    check("what ffmpeg said stays, nothing else", [n.split(".", 1)[1] for n in w.films()] == ["log"], w.films())
    w.program("open", "echo 'LSOpenURLsWithRole() failed with error -10810' >&2; exit 1\n")
    r = w.run("still", "nimbie")
    check.has("an app macOS does not start", "ERROR 040 [1]: nimbie: no picture, ffmpeg ended before the first one [-] - "
              "LSOpenURLsWithRole() failed with error -10810", r.err)


def t_no_picture_in_time(w: World, check: Checks) -> None:
    w.how("mute=1")
    w.launcher.write_text(w.launcher.read_text().replace(
        "my_camera.entry", "my_camera.SLOW_PICTURE = 1\nmy_camera.FIRST_PICTURE_LIMIT = 2\nmy_camera.entry"))
    r = w.run("still", "nimbie")
    check.has("a long wait is explained", "nimbie: waiting for its first picture -- a first film asks on this "
              "Mac's screen to allow camera and microphone for MyCamera", r.out)
    check.has("one that lasts is given up, saying where to look", "ERROR 041 [1]: nimbie: no picture after 2 s - all "
              "ffmpeg said:", r.err)
    check.has("...on the screen", "- does a dialog on this Mac's screen ask to allow the camera?", r.err)
    check("...and ffmpeg is ended", "received signal 15" in w.film("log"), w.film("log"))


def t_ends_before(w: World, check: Checks) -> None:
    w.how("dies=3")
    w.preset("hopper", HOPPER)
    r = w.run("still", "nimbie")
    check.has("a still whose ffmpeg ends too soon is none", "[1] built", r.all())
    check.has("...with the reason", "ERROR 044 [1]: nimbie: ffmpeg ended before the still was taken [1] - Error during "
              "demuxing: Input/output error", r.err)
    r = w.run("film", "hopper", "--", "touch", "started")
    check("a film that ended before its command", re.search(r"ERROR 045 \[1\]: desk: the film ended at \+0\.\d s, before "
          r"`touch started` was started \(ffmpeg \[1\]\)", flat(r.err)) and r.rc == 1, r.all())
    check("...the command is not started", not (w.folder / "started").exists())
    check("of both only what ffmpeg said stays", {n.split(".", 1)[1] for n in w.films()} == {"log"}, w.films())


def t_deaf_ffmpeg(w: World, check: Checks) -> None:
    w.how("trap '' TERM\ndeaf=1")
    w.launcher.write_text(w.launcher.read_text().replace("my_camera.entry", "my_camera.KILL_AFTER = 2\nmy_camera.entry"))
    r = w.run("still", "nimbie")
    check.has("an ffmpeg that does not end when told to is killed", "1600x1200, ffmpeg [137])", r.out)
    check.has("...and the log says so", "ffmpeg hung 2 s after its TERM: killed", w.film("log"))


def real_ffmpeg(w: World) -> str | None:
    """Gives W the real ffmpeg and a camera x of its test picture, turned; its folder, None: there is none."""
    found = next((d for d in ("/opt/homebrew/bin", "/usr/local/bin") if Path(d, "ffmpeg").exists()), None)
    if found is None:
        return None
    (w.bin / "ffmpeg").rename(w.bin / "ffmpeg.stand-in")         # this Mac's own cameras are nobody's to test with
    w.program("ffmpeg", f'case " $* " in *" avfoundation "*) exec "$(dirname "$0")/ffmpeg.stand-in" "$@" ;; esac\nexec {found}/ffmpeg "$@"\n')
    folder = w.folder / "tool"
    folder.mkdir()
    for file in modules():
        shutil.copy(file, folder)
    (folder / "picture_test.py").write_text(NEW_PICTURE.replace('"-f", "concat", "-i", "pipe:0"', (    # its own test picture
        '"-re", "-f", "lavfi", "-i", "testsrc=s=64x48:r=5[out0];sine[out1]"')))
    w.tool(folder)
    w.conf.write_text("[camera x]\npicture = test\nrotate = 90\n")
    return found


def t_film_real_ffmpeg(w: World, check: Checks) -> None:
    found = real_ffmpeg(w)
    if found is None:
        return check("skipped: there is no ffmpeg", True)
    r = w.run("still", "x")
    jpg = next((w.state / "films").rglob("*.jpg"), None)
    check("the real ffmpeg takes a still, turned", r.rc == 0 and re.search(r"jpg \(\d+ KB, 48x64, ffmpeg \[255\]\)", flat(r.out)),
          r.all())
    check("...a whole one", jpg and jpg.read_bytes()[:2] == b"\xff\xd8" and jpg.read_bytes()[-2:] == b"\xff\xd9")
    r = w.run("film", "x", "--seconds", "1")
    check("...and films", r.rc == 0 and re.search(r"mp4 \(\d+ KB, 48x64, ffmpeg \[255\]\)", flat(r.out)), r.all())
    mp4 = next((w.state / "films").rglob("*.mp4"), None)
    check("...into a finished file, in one piece", mp4 and b"moov" in mp4.read_bytes() and b"moof" not in top_boxes(mp4),
          mp4 and top_boxes(mp4))
    # 2026-12-23, a film of 2 h 40 min over the DVD robot: "moov atom not found" for as long as it ran
    p = w.start("film", "x", "--seconds", "8")
    now, picture = w.folder / "now.mp4", w.folder / "now.jpg"

    def seen() -> bool:
        """A picture can be taken out of the film as it stands on the disk now, as after a power cut."""
        part = next((w.state / "films").rglob("*.part.mp4"), None)
        if part is None:
            return False
        shutil.copy(part, now)
        subprocess.run([f"{found}/ffmpeg", "-nostdin", "-v", "quiet", "-y", "-i", now, "-frames:v", "1", picture], check=False)
        return picture.exists() and picture.stat().st_size > 0 and p.poll() is None
    check("a film shows its pictures while it is made", wait_for(seen, 10), now.exists() and top_boxes(now))
    out, err = p.communicate(timeout=60)
    check("...and is finished all the same", p.returncode == 0 and "WARNING" not in err, (out, err))


def top_boxes(mp4: Path) -> list[bytes]:
    """The names of an MP4's parts, in order: `moof` is a piece of a film that is not whole."""
    data, at, names = mp4.read_bytes(), 0, list[bytes]()
    while at + 8 <= len(data):
        size = int.from_bytes(data[at:at + 4], "big")
        names.append(data[at + 4:at + 8])
        at += int.from_bytes(data[at + 8:at + 16], "big") if size == 1 else size or len(data)
    return names


def t_live(w: World, check: Checks) -> None:
    w.usb_is(usb_state(-46, 20, speed=60))
    w.preset("hopper", HOPPER)
    log = w.folder / "log"
    p = w.start("-D", os.fspath(log), "live", "hopper")
    came = wait_for(lambda: log.exists() and "live, until its window is closed (q)" in log.read_text())
    seen = len((w.folder / "shown").read_text().splitlines())
    going = wait_for(lambda: len((w.folder / "shown").read_text().splitlines()) > seen + 3)
    (w.folder / "close").touch()
    out, err = p.communicate(timeout=60)
    check("live shows the picture until its window is closed", came and going and p.returncode == 0, (p.returncode, out, err))
    check.has("...having turned to the preset first", "(preset 1 hopper) [read back: 30, -10, 0, auto;", out)
    shown = [json.loads(line) for line in (w.folder / "shown").read_text().splitlines()]
    check("...which the window shows as well", shown[0]["pan"] < 0 and shown[-1]["pan"] == 30, (shown[0], shown[-1]))
    check("nothing of it is kept", w.films() == [] and "WARNING" not in err, (w.films(), err))
    check.has("the picture is turned, without sound, each one as it comes", "-vf transpose=1 -an -fps_mode passthrough", w.calls())
    check.has("the window has the camera's name", "--title=desk -- h: its keys", w.calls())


def t_live_fails(w: World, check: Checks) -> None:
    w.how("blind=1")
    r = w.run("live", "nimbie")
    check.has("no window: what mpv said", "[1] built", r.all())
    check.has("...is the error", "ERROR 075 [1]: nimbie: mpv cannot show the picture [1] - "
              "Failed initializing any suitable GPU context!", r.err)
    check("...and nothing stays", w.films() == [], w.films())
    w.how("")
    w.usb_is(usb_state(gone=1))
    log = w.folder / "log"
    p = w.start("-D", os.fspath(log), "live")
    came = wait_for(lambda: log.exists() and "live, until" in log.read_text(), 20)
    (w.folder / "close").touch()
    _, err = p.communicate(timeout=60)
    check("a camera that cannot be turned just now is shown all the same, and that is said once", came and p.returncode == 0
          and flat(err).count("WARNING: desk: no USB device 3564:ff02") == 1, (p.returncode, err))
    (w.folder / "close").unlink()
    w.how("lag=5")                                          # 2026-12-27: another camera chosen, and closed at once
    (w.folder / "told_mpv").unlink()
    p = w.start("live", "nimbie")
    came = wait_for(lambda: (w.folder / "told_mpv").exists(), 20)
    (w.folder / "close").touch()
    out, err = p.communicate(timeout=60)
    check("a window closed before the first picture came is closed, that is all", came and p.returncode == 0 and err == "", (p.returncode, out, err))
    (w.folder / "close").unlink()
    w.how("dies=5")
    r = w.run("live", "nimbie")
    check.has("a picture that ends while its window is open", "ERROR 076 [1]: nimbie: the live picture ended (ffmpeg [1]) - "
              "Error during demuxing: Input/output error", r.err)
    check("...closes the window, and what ffmpeg said stays", [n.split(".", 1)[1] for n in w.films()] == ["log"], w.films())
    (w.folder / "calls").unlink()
    (w.bin / "mpv").unlink()
    check.has("no mpv: what brings it", "[1] ERROR 001 [1]: mpv is not on the PATH", w.run("live", "nimbie").all())
    check("...and the camera is not opened", " -i USB" not in w.calls(), w.calls())


OVER_THE_HOPPER: Final = DEFAULT_CONFIG.replace("pan       = ", "pan = -80 to 80, right").replace(
    "tilt      = ", "tilt = -60 to 60, bottom")


def t_live_foot(_w: World, check: Checks) -> None:
    """2026-12-27, the contrast of a Tiny 3 set to 0, its focus chosen: the second line at the foot was as wide as the
    window by its estimate and wider in truth, so it was broken upwards, onto the first: neither could be read."""
    from live_view import Row, Shown, drawn
    now = {"zoom": "0", "focus": "auto", "exposure": "auto", "gain": "19", "white balance": "auto", "backlight": "4", "brightness": "50",
           "contrast": "0", "saturation": "50", "hue": "50", "sharpness": "50", "flicker": "off"}
    rows = [*(Row(name[0], name, value, name == "focus") for name, value in now.items()), Row("r", "rotate", "90"), Row("T", "Text off"), Row("h", "help")]
    for wide, most in ((540, 80), (960, 144)):
        lines = drawn(Shown(settings=rows), wide).split("\n")
        plain = [re.sub(r"\{[^}]*\}", "", line) for line in lines]
        check(f"at the foot of a picture {wide} wide no line comes near its edges", len(plain) > 1 and max(map(len, plain)) <= most, plain)
        check("...each setting stands there once, in its order", re.sub(r"\s+", " ", " ".join(plain)).strip() ==
              re.sub(r"\s+", " ", " ".join(f"{'+/- ' if row.chosen else ''}{row.does} {row.now}" for row in rows)).strip(), plain)
        check("...and no line is ever broken onto the one above", all("\\q2" in line for line in lines), lines)


def t_live_angles(w: World, check: Checks) -> None:
    """2026-12-23, a Tiny 3 on its side above a DVD loader, steered by hand to pan -1 tilt -93: "hard for me:
    understand where the problematic degrees are (left right, up down ... when I look at the picture)"."""
    from live_view import GREEN, RED, YELLOW, Shown, drawn, ends, turned
    pan, tilt = Range(-80, 80, "", to="right"), Range(-60, 60, "", to="bottom")
    seen = [*ends("tilt", -93, tilt), *ends("pan", -1, pan)]
    check("each edge of the picture has its own end, and how far that is", seen == [
        ("top", "tilt -60", "33 past", RED), ("bottom", "tilt 60", "153 to go", GREEN),
        ("left", "pan -80", "79 to go", GREEN), ("right", "pan 80", "81 to go", GREEN)], seen)
    seen = [(far, colour) for _, _, far, colour in (*ends("tilt", -60, tilt), *ends("tilt", 51, tilt))]
    check("an end is no trespass, near it is yellow", seen == [("0 to go", YELLOW), ("120 to go", GREEN),
                                                               ("111 to go", GREEN), ("9 to go", YELLOW)], seen)
    can: dict[Axis, Range] = {"pan": pan, "tilt": tilt}
    def strips(shown: Shown, wide: int) -> dict[str, str]:
        """The colour of the strip along each edge; the others have none."""
        places = {"top": (0, 0, wide, 6), "bottom": (0, 714, wide, 6), "left": (0, 0, 6, 720), "right": (wide - 6, 0, 6, 720)}
        found = {(int(x), int(y), int(a), int(b)): colour for x, y, colour, a, b in re.findall(
            r"pos\((\d+),(\d+)\)\\bord0.*?\\c&H(\w+)&\\p1\}m 0 0 l (\d+) 0 \d+ (\d+)", drawn(shown, wide))}
        return {edge: found.get(place, "") for edge, place in places.items()}
    now = Pose(-1, -93)
    seen = strips(Shown(now, can), 540)
    check("the strip at the edge it is past is red, the others are green", seen == {"top": RED, "bottom": GREEN, "left": GREEN, "right": GREEN}, seen)
    seen = strips(Shown(now, can, 1), 960)
    check("a picture turned clockwise takes its edges along", seen == {"right": RED, "left": GREEN, "top": GREEN, "bottom": GREEN}, seen)
    check("...a quarter turn each time", [turned("top", n) for n in range(5)] == ["top", "right", "bottom", "left", "top"] and turned("", 1) == "")
    seen = strips(Shown(now, dict(zip(can, (Range(-130, 130, ""), Range(-90, 90, ""))))), 540)
    check("with no edges known no strip claims one", set(seen.values()) == {""}, seen)
    seen = drawn(Shown(said="a {\\b1}word"), 540)
    check("what a text says is never a command to who draws it", "a (/b1)word" in seen, seen)
    w.conf.write_text(OVER_THE_HOPPER)
    w.usb_is(usb_state(-1, -93))
    log = w.folder / "log"
    p = w.start("-D", os.fspath(log), "-V", "live")
    came = wait_for(lambda: log.exists() and "live, until" in log.read_text())
    w.usb_is(usb_state(-1, -50))
    check("-V writes the angles over the picture, and they follow the camera", came and wait_for(
        lambda: "pan -1   tilt -50" in w.over() and "10 to go" in w.over(), 20), w.over())
    w.usb_is(usb_state(-1, -50, silent=1))
    check("a camera that does not answer keeps its window, which says so", wait_for(lambda: "the camera does not answer" in w.over(), 20))
    w.usb_is(usb_state(-1, -50))
    (w.folder / "close").touch()
    out, err = p.communicate(timeout=60)
    check("...until that is closed", p.returncode == 0, (p.returncode, out, err))


def t_bounds(w: World, check: Checks) -> None:
    """The config's pan and tilt colour what `live -V` shows. "please allow the range as the motor can do it",
    "the colors that you have can stay as an orientation"."""
    w.conf.write_text(OVER_THE_HOPPER)
    check.has("list shows what the camera reports", "can pan -130 to 130, tilt -90 to 90, zoom 0 to 100", w.run("list", "desk").out)
    r = w.run("aim", "tilt=-80")
    check.has("an aim goes past them", "desk: tilt -80 [read back: -", r.all())
    before = w.looks()["tilt_sent"]
    check.has("...to what the camera reports", "[2] ERROR 022 [2]: desk: tilt -91 is outside -90 to 90 [as it reports]",
              w.run("aim", "tilt=-91").all())
    check("...which is told nothing beyond", w.looks()["tilt_sent"] == before)


class Terminal:
    """A terminal with a shell in it, which runs the tool with ARGS, then says how that ended, and whether the
    terminal is set as it was. SHELL: how it runs it."""

    def __init__(self, w: World, *args: str, shell: str = '"$@"') -> None:
        self._master, own = pty.openpty()
        script = f"trap : INT; was=$(stty -g); {shell}; echo \"ended [$?]\"; [ \"$was\" = \"$(stty -g)\" ] && echo as it was"
        self._shell = subprocess.Popen(["/bin/dash", "-c", script, "sh", sys.executable, "-I", "-S", w.launcher, *args],
                                       env=w.env(), stdin=own, stdout=own, stderr=own, cwd=w.folder, start_new_session=True,
                                       preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0))
        os.close(own)
        self._seen = ""

    def type(self, keys: str) -> None:
        os.write(self._master, keys.encode())

    def seen(self) -> str:
        """All it has shown, on one line."""
        with contextlib.suppress(OSError):                  # the shell has ended
            while self._master >= 0 and select.select([self._master], [], [], 0)[0] and (more := os.read(self._master, 4096)):
                self._seen += more.decode(errors="replace")
        return flat(self._seen)

    def shows(self, words: str, limit: float = 60) -> bool:
        return wait_for(lambda: flat(words) in self.seen(), limit)

    def ended(self, limit: float = 60) -> str:
        """How the tool ended, and how it left the terminal; "": it did not."""
        found = wait_for(lambda: [self.seen(), self._shell.poll()][1] is not None, limit) and re.search(
            r"ended \[\d+\].*", self.seen())
        with contextlib.suppress(ProcessLookupError):
            os.killpg(self._shell.pid, signal.SIGKILL)
        self._shell.wait()
        self.seen()
        os.close(self._master)
        self._master = -1
        return found[0] if found else ""


def t_keys(w: World, check: Checks) -> None:
    from live_keys import LABEL as FITS, Keys
    from live_window import Window
    master, own = pty.openpty()
    shown: list[str] = []
    class NoWindow:
        """A window in which nothing is pressed."""
        gone = True

        def pressed(self) -> list[str]:
            return []
    with Keys(own, cast("Window", NoWindow())) as keys:
        def pressed(typed: str) -> list[str]:
            os.write(master, typed.encode())
            return [key for key in iter(lambda: keys.pressed(0.2), "")]
        check("a cursor key held down is one that counts, what follows it is not lost",
              (seen := pressed("\x1b[A" * 60 + "\x1bOB" + "s1")) == ["bottom", "s", "1"], seen)
        check("with Shift it is another key, of which each press counts: it goes no further than the picture does",
              (seen := pressed("\x1b[1;2C" * 3 + "\x1b[1;2A" + "s")) == ["shift right"] * 3 + ["shift top", "s"], seen)
        check("...so is a + held down, and a cursor key after it is another", (seen := pressed("+" * 40 + "\x1b[A-")) == ["+", "top", "-"], seen)
        check("each other key counts as often as it is pressed", (seen := pressed("11q")) == ["1", "1", "q"], seen)
        check("a letter of two bytes is one", (seen := pressed("\u00e9")) == ["\u00e9"], seen)
        for typed, wanted in (("ho=\x01 p\x7fpper\r", "ho pper"), ("\r", ""), ("x\x7f\x7f\r", ""), ("ab\x1b", None), ("a\x1b[Ab\n", "ab"), ("a--b\r", "a--b")):
            os.write(master, typed.encode())
            with contextlib.redirect_stdout(io.StringIO()):
                seen = keys.answer("", FITS, lambda: False, shown.append)
            check(f"typed {typed!r}: {wanted!r}", seen == wanted, seen)
        check("what is typed is shown as it comes", shown[:3] == ["_", "h_", "ho_"], shown[:3])
        with contextlib.redirect_stdout(io.StringIO()):
            check("a question ends with the window", keys.answer("", FITS, lambda: True, shown.append) is None)
    os.close(master)
    os.close(own)


def t_live_keys(w: World, check: Checks) -> None:
    """2026-12-23: "can the preview also support cursor keys to move the camera", "s(ave) + NUMBER", "just NUMBER will
    recall the preset", "asking for a label on save, ENTER there means no label, ESC means abort the save"."""
    w.conf.write_text(OVER_THE_HOPPER)
    w.usb_is(usb_state(0, -93))
    t = Terminal(w, "-V", "live")
    check("it says its keys, and the presets", t.shows("keys, in its window or on this terminal: h shows them all, q closes it presets: none"), t.seen())
    t.type("s1hopper\rv\r")
    check("s, a number and a label save the view, past the range too", t.shows(
        "save as 1 to 9 (Esc: do not save): 1 its label (Return: none, Esc: do not save): hopper it sets a all, v view, "
        "p picture, or names: pan sharpness=75 (Return: all, Esc: do not save): v desk: preset 1 hopper = pan 0 tilt -93 zoom 0 focus auto presets: key 1: hopper saved: key 1 recalls it"), t.seen())
    for key, axis, way in (("D", "pan", -1), ("C", "pan", 1), ("B", "tilt", 1), ("A", "tilt", -1)):
        was = w.looks()[axis]
        t.type(f"\x1b[{key}")
        check(f"ESC [ {key} turns the view that way", wait_for(lambda: (w.looks()[axis] - was) * way > 0.5, 20), (was, w.looks()))
        wait_for(lambda: not w.looks().get(f"{axis}_by"))
    was = w.looks()["tilt"]
    t.type("\x1b[B" * 60)
    check("a cursor key held down turns it", wait_for(lambda: w.looks()["tilt"] > was + 1, 20), w.looks())
    time.sleep(1.5)
    at = w.looks()["tilt"]
    time.sleep(0.5)
    check("...and no longer once it is let go", w.looks()["tilt"] == at < was + 40, (was, at, w.looks()))
    away = wait_for(lambda: t.type("\x1b[B") or w.looks()["tilt"] > -70)
    t.type("1")
    check("its number turns back to it", away and t.shows("desk: pan 0 tilt -93 zoom 0 focus auto (preset 1 hopper) [read back:"), t.seen())
    check("...which is where it looks", abs(w.looks()["tilt"] + 93) <= 1.5 and abs(w.looks()["pan"]) <= 1.5, w.looks())
    t.type("s2wall\x1b")
    check("Esc at the label: nothing is saved", t.shows("wall nothing was saved") and w.presets() == ["1 hopper"], t.seen())
    t.type("s\x1b")
    check("...at the number too", t.shows("(Esc: do not save): nothing was saved") and w.presets() == ["1 hopper"], t.seen())
    t.type("s2\rv\r")
    check("Return alone: no label", t.shows("presets: key 1: hopper, key 2: a view without a label") and w.presets() == ["1 hopper", "2"], t.seen())
    check("the picture shows them as well", wait_for(lambda: "\\Nkey 2: a view without a label" in w.over(), 20), w.over())
    for typed, wanted in (("s3hopper\r", "WARNING: save: hopper is the label of preset 1: nothing was saved"),
                          ("s3desk\r", "WARNING: save: desk is a camera"), ("s312\r", "WARNING: save: 12: a preset is a number"),
                          ("s3x\r\x1b", "x it sets a all, v view, p picture, or names: pan sharpness=75 (Return: all, Esc: do not save): nothing was saved"),
                          ("s3x\rglow\r", "WARNING: save: glow: nothing a preset holds"),
                          ("5", "there is no preset 5: s and 5 save one")):
        t.type(typed)
        check(f"typed {typed!r}: {wanted}", t.shows(wanted) and w.presets() == ["1 hopper", "2"], t.seen())
    t.type("s1\r\r")
    check("a save over one says so before and after", t.shows("its label, in place of 1 hopper (Return") and t.shows("(Return: what it did,") and t.shows(
        "desk: preset 1 = pan ") and t.shows("(was: hopper: pan 0 tilt -93 zoom 0 focus auto)"), t.seen())
    check("what went wrong last stood over the picture, until the next key", "there is no preset" not in w.over(), w.over())
    t.type("q")
    check("q closes the window, and the terminal is as it was", (end := t.ended()) == "ended [0] as it was", end)
    check("nothing else of it stays", w.films() == [] and not list(w.folder.glob("tmp*")), w.films())
    # a release's own run, 2026-12-26: "none m filming until ...": the terminal echoed the m, and it was lost
    w.usb_is(json.dumps({**w.looks(), "slow": 0.02}))
    t = Terminal(w, "live")
    came = t.shows("h shows them all")
    t.type("q")
    check("a key pressed as soon as the keys are named counts", came and (end := t.ended(20)) == "ended [0] as it was", t.seen())


def t_live_keys_rotated(w: World, check: Checks) -> None:
    """2026-12-28, `my-camera obsbot dvd rotate=270`: "please have the arrow keys always work as expected relative to what I see"."""
    for rotate, right in (("rotate=270", ("pan", -1)), ("rotate=180", ("tilt", -1)), ("rotate=0", ("tilt", 1)), ("rotate=90", ("pan", 1))):
        w.conf.write_text(OVER_THE_HOPPER)
        w.usb_is(usb_state(0, -30))
        t = Terminal(w, "desk", rotate)
        t.shows("h shows them all")
        axis, way = right
        was = w.looks()[axis]
        t.type("\x1b[C")
        check(f"{rotate}: the key to the right turns the view to what is right in it", wait_for(lambda: (w.looks()[axis] - was) * way > 0.5, 20), (was, w.looks()))
        t.type("q")
        t.ended()


def ends_films(w: World) -> None:
    """The stand-in ffmpeg makes the .mp4 of a film kept in the window, too."""
    w.program("ffmpeg.real", 'for a; do :; done\necho "$*" >> "$S/calls"\ncp "$S/shown" "$a"\n')
    fake = (w.bin / "ffmpeg").read_text()
    write_atomic(w.bin / "ffmpeg", fake.replace("\ncase ", '\ncase " $* " in *" -display_rotation:v:0 "*) exec "$(dirname "$0")/ffmpeg.real" "$@" ;; esac\ncase ', 1), 0o755)


def t_live_enlarged(w: World, check: Checks) -> None:
    """2026-12-29: "is it possible to PAN when zoomed ? maybe with shift + CURSOR ?", and of a first answer that turned the
    motor: "I mean to PAN of zoomed picture -> camera does NOT move"."""
    w.conf.write_text(OVER_THE_HOPPER)
    w.usb_is(usb_state(0, -30))
    p = w.start("live", "desk")
    def press(*keys: str) -> None:
        wait_for(lambda: not (w.folder / "press").exists(), 20)
        write_atomic(w.folder / "press", " ".join(keys), 0o644)
    def shown(*wanted: float) -> bool:
        """Whether the window was last told to enlarge so many times, with that much of it to the left and above in the middle."""
        def told() -> dict[str, float]:
            return {name: float(value) for name, value in re.findall(r'"set_property", "(video-[-a-z]+)", ([-.\de]+)\]', (w.folder / "told_mpv").read_text())}
        def fits() -> bool:
            its = told()
            now = (2 ** its.get("video-zoom", 0), 0.5 - its.get("video-pan-x", 0), 0.5 - its.get("video-pan-y", 0))
            return all(abs(a - b) < 0.001 for a, b in zip(now, wanted, strict=True))
        return wait_for(fits, 10)
    stood = (wait_for(lambda: "elp" in w.over(), 20), w.looks())[1]
    press("Shift+RIGHT")
    check("all of it is shown: Shift and a cursor key say what to press first", wait_for(lambda: "Z enlarges it" in w.over(), 20), w.over())
    press("Z")
    check("Z enlarges it, the middle stays there, and the corner says so", shown(2, 0.5, 0.5) and wait_for(lambda: "shown 2x" in w.over(), 20), w.over())
    press("Shift+RIGHT", "Shift+DOWN")
    check("Shift and a cursor key move in it, to the right and down", shown(2, 0.575, 0.575), (w.folder / "told_mpv").read_text()[-600:])
    press(*["Shift+RIGHT"] * 9)
    check("...no further than there is picture", shown(2, 0.75, 0.575), (w.folder / "told_mpv").read_text()[-600:])
    press("r")
    check("...and the same place stays in the middle when the picture is turned", shown(2, 0.425, 0.75), (w.folder / "told_mpv").read_text()[-600:])
    press("Z", "Z", "Z")
    check("Z goes on to 4 times, then shows the whole again", shown(1, 0.5, 0.5) and wait_for(lambda: "shown" not in w.over(), 20), w.over())
    check("the camera stood still all the time: \"camera does NOT move\"", w.looks() == stood, (stood, w.looks()))
    press("z", "+", "Shift+LEFT")
    check("with the camera's own zoom there is nothing beside it: that is said", wait_for(lambda: "the camera's own zoom" in w.over(), 20), w.over())
    press("q")
    out, err = p.communicate(timeout=60)
    check("...without a warning", p.returncode == 0 and not err, (p.returncode, out, err))


def t_live_works(w: World, check: Checks) -> None:
    """2026-12-29, of a preset recalled while live runs: "Can you then please display a clear indication on the picture to
    indicate that it's currently working (e.g. moving hourglass symbol) ?"."""
    w.conf.write_text(OVER_THE_HOPPER)
    w.usb_is(usb_state(0, -30))
    w.preset("near", Pose(20, -50, 0, "auto"), 2)
    seen: list[str] = []
    p = w.start("live", "desk")
    def press(key: str) -> None:
        wait_for(lambda: not (w.folder / "press").exists(), 20)
        write_atomic(w.folder / "press", key, 0o644)
    def turns() -> bool:
        """Whether an hourglass was seen in two positions."""
        if (now := w.sign()) and now not in seen:
            seen.append(now)
        return len({its[1] for one in seen if (its := re.search(r"frz(-?[\d.]+)", one))}) > 1
    check("no hourglass while nothing is done", wait_for(lambda: "elp" in w.over(), 20) and not w.sign(), w.sign())
    w.usb_is(json.dumps({**w.looks(), "slow": 0.1}))        # its answers take their time, as a turn does
    press("2")
    check("a preset recalled: an hourglass turns over the picture, with what is done below it", wait_for(turns, 20)
          and all("preset 2 near" in one for one in seen), seen[:2])
    w.usb_is(json.dumps({**w.looks(), "slow": 0}))
    check("...and goes once the camera is there", wait_for(lambda: not w.sign(), 30) and abs(w.looks()["pan"] - 20) <= 1.5, (w.sign(), w.looks()))
    press("q")
    out, err = p.communicate(timeout=60)
    check("...without a word on it", p.returncode == 0 and not err, (p.returncode, out, err))


def t_live_window_keys(w: World, check: Checks) -> None:
    """2026-12-26: "I need keys in the preview to control the camera please "h" shows all available keys. Can the keys also
    work when the preview window is active ?", "a key to change portrait + landscape mode", "keys for all that the osbot
    has to offer"."""
    w.conf.write_text(OVER_THE_HOPPER + NIMBIE)
    w.usb_is(usb_state(0, -30))
    told, shown = w.folder / "told_mpv", w.folder / "shown"
    p = w.start("live")                                     # with no terminal at all
    def press(*keys: str) -> None:
        wait_for(lambda: not (w.folder / "press").exists(), 20)
        write_atomic(w.folder / "press", " ".join(keys), 0o644)
    def says(words: str) -> bool:
        return wait_for(lambda: words in w.over(), 20)
    def usb(key: str) -> float | None:
        return w.looks().get(key)
    def line() -> str:
        """The line that says how all is set, the last text over the picture, without what is ASS in it."""
        return " ".join(re.sub(r"\{[^}]*\}", "", w.over()).split())
    def stands(words: str) -> bool:
        return wait_for(lambda: words in line(), 20)
    check("how all is set stands there from the start, whatever is chosen, and how to see the keys", stands(
        "+/- zoom 0 focus auto exposure auto gain 19 white balance auto backlight 9 brightness 50 contrast 50 saturation 50 hue 50 sharpness 50 "
        "flicker off \u2190\u2191\u2193\u2192 move slow-mo off rotate 90 Text off help"), line())
    check("without -V no angles lie over it", "to go" not in w.over(), w.over())
    check("\"Where do I see the resolution in live view ?\": in its top left corner", re.search(r"an7\\pos\(14,14\)[^}]*\}1080p 1080x1920@30", w.over()) is not None, w.over())
    check("a cursor key turns the camera", (press("RIGHT"), wait_for(lambda: w.looks()["pan"] > 0.5, 20))[1], w.looks())
    press("h")
    listed = says("}turn the picture: rotate 90") and w.over()
    check("h shows every key, each setting with its own and as it stands: \"without c ...\"", listed and all(
        f"}}{key}\n" in listed and f"}}{what}" in listed for key, what in (("z", "zoom 0 (0 to 100)"), ("f", "focus auto"), ("n", "contrast 50 (0 to 100)"),
                                                                    ("l", "flicker off"), ("m", "make a film"))) and "next setting" not in listed, listed)
    letters = [line[-1] for line in (listed or "").splitlines() if re.search(r"\}[A-Za-z]$", line)]
    check("\"please sort keys\": as in the alphabet", letters == list("abBcdefghiklmnopqrRsStTuxzZ"), (letters, listed))
    grey = "\\c&HA0A0A0&}"
    check("\"please always show a but then greyed out if inactive (and explain in () behind when its active)\"",
          f"{grey}auto (active for focus, exposure, white balance)" in (listed or "") and f"{grey}a\n" in (listed or ""), listed)
    check("\"same for all other inactive keys of course\"", all(f"{grey}{line}" in (listed or "") for line in (
        "recall a preset (active once s saved one)", "gain 19 (active once exposure is by hand)", "zoom: default (active once changed)")), listed)
    check("...and only those", (listed or "").count(grey) == 10, ((listed or "").count(grey), listed))
    press("f")
    check("...and with S among the keys, in place of the corner", "}choose the size of the picture, now 1080p 1080x1920@30" in (listed or "")
          and "}1080p 1080x1920@30" not in (listed or ""), listed)
    check("a setting chosen while they are shown: they say what + - a d do to it now", says("}focus: by hand") and "}focus: more, less" in w.over(), w.over())
    press("h")
    check("...and h again takes them away", stands("rotate 90 Text off help"), line())
    press("T")
    check("T takes the text away: \"T = text off ... to toggle the on-screen status on/off\"", wait_for(lambda: line() == "", 20), line())
    press("z", "a")
    check("...what a key answers is seen all the same", stands("zoom is set by hand only") and "exposure" not in line(), line())
    press("T")
    check("...and T shows it again", stands("rotate 90 Text off help"), line())
    press("z", "+")
    check("+ zooms in", stands("zoom 2 focus") and usb("11") == 2, w.looks())
    w.usb_is(json.dumps({**w.looks(), "11": 40, "zoom_from": 40, "zoom_at": time.time(), "glides": 30}))
    time.sleep(5.1)                                         # what was sent before is over
    press("d", "+")
    check("+ while the zoom is still on its way: from where it was sent, not from where it is by then: \"the steps are completely irradical\"",
          wait_for(lambda: usb("11") == 2, 10) and stands("zoom 2 focus"), (w.looks(), line()))
    press("a")
    check("what the camera cannot do by itself is said", stands("zoom is set by hand only"), line())
    press("f", "a")
    check("a takes the focus by hand where the camera had it: \"auto-focus toggle should not blur\"", wait_for(lambda: "as sharp as it was" in line(), 60)
          and usb("8") == 0 and abs((usb("6") or 0) - 26) <= 1, (w.looks(), line()))
    press("a")
    check("...and hands it back: \"'a' does NOT toggle auto-focus (only off)\"", stands("focus auto exposure") and usb("8") == 1, (w.looks(), line()))
    held = usb("6") or 0
    press("-")
    check("- while it is automatic: by hand from then on, from where the camera had it", wait_for(lambda: usb("6") == held - 2, 20)
          and stands(f"focus {number(held - 2)} exposure") and usb("8") == 0, (held, w.looks(), line()))
    press("d")
    stands("focus auto exposure")
    press("x", "a")
    check("a takes the exposure by hand as bright as it was: \"Yes, hold them\"", says("as bright as it was") and usb("2") == 1
          and usb("4") in (25, 31), (w.looks(), line()))
    w.usb_is(json.dumps({**w.looks(), "4": 31}))
    press("x", "+")
    check("+ goes on until the camera takes it: a Tiny 3 rounds 39 back to 31", stands("exposure 42 gain"), (w.looks(), line()))
    w.usb_is(json.dumps({**w.looks(), "4": 330}))
    press("x", "+")
    check("...and says so when there is no more", says("exposure stays 330: the camera did not take "), (w.looks(), line()))
    press("d")
    stands("exposure auto")
    press("-")
    check("- takes it by hand, less light than it had", stands("exposure 20 gain") or stands("exposure 16 gain"), (w.looks(), line()))
    press("d")
    stands("exposure auto")
    press("b", "a")
    check("a takes the white balance by hand with the colours as near as it gets", says("its colours as near as it gets") and wait_for(
        lambda: usb("picture 11") == 0 and abs((usb("picture 10") or 0) - 3750) <= 200, 20), (w.looks(), line()))
    press("a")
    check("...and hands it back", stands("white balance auto") and usb("picture 11") != 0, (w.looks(), line()))
    press("x")
    press("d")
    check("d gives it back to the camera, in the way that camera has", stands("exposure auto") and usb("2") == 2, w.looks())
    press("g", "+")
    check("a gain the camera does not take is said, not claimed", says("gain stays 19: the camera did not take ") and says(
        ", it sets it itself while exposure is auto (x, then a)") and stands("gain 19"), w.over())
    press("i", "+")
    stands("brightness 52")
    press("d")
    check("d is the camera's own default", stands("brightness 50") and usb("picture 2") == 50, w.looks())
    high = set[int]()
    for key, name in (("g", "gain"), ("b", "white balance"), ("k", "backlight"), ("n", "contrast"), ("u", "saturation"), ("e", "hue"), ("p", "sharpness")):
        press(key)
        check(f"{key} chooses {name}, which stands on a background of its own", wait_for(lambda: any(name in re.sub(r"\{[^}]*\}", "", part.split("{\\3c&H000000&")[0]) for part in w.over().split("&\\bord7")[1:]), 20), w.over())
        high.add(w.over().count("\\fs17\\bord2"))
    press("l", "+")
    check("a setting of words goes by words", stands("flicker 50 Hz") and usb("picture 5") == 1, w.looks())
    high.add(w.over().count("\\fs17\\bord2"))
    check("how all is set takes three lines, whatever is chosen: \"without adding a new line\"", high == {3}, high)
    press("r")
    check("r turns the picture, and says what keeps it so", says("for film and still too: rotate = 180 in the config")
          and '["set_property", "auto-window-resize", true]\n["set_property", "video-rotate", 90]' in told.read_text(), w.over())
    before = w.looks()["pan"]
    press("DOWN")
    check("...the cursor keys go with what is seen: what was right is now below", wait_for(lambda: w.looks()["pan"] > before + 0.5, 20), w.looks())
    press("t")
    check("t keeps a picture", says("picture kept: ") and w.film("jpg") == "a picture", w.films())
    ends_films(w)
    press("m")
    check("m films, which is seen", says("filming") and wait_for(lambda: any(n.endswith(".part.ts") and (w.film("part.ts") or 1) for n in w.films()), 20), w.films())
    press("m")
    check("...and m again ends that: an .mp4, turned as the picture was seen", says("film kept: ") and wait_for(lambda: bool(w.film("mp4")), 20)
          and "-display_rotation:v:0 -90 -i" in w.calls(), (w.films(), w.calls()))
    # 2026-12-29, a 4K film of 77 s whose first whole picture came after 5.6 MB: "dimensions not set", and it stayed a .part.ts
    check("...however late its first whole picture comes", re.search(r"-probesize 500M -analyzeduration 60M .*-i ", w.calls()) is not None, w.calls())
    press("s")
    check("s asks in the window too", says("save as 1 to 9"), w.over())
    press("1", "d", "e", "s", "k", "SPACE", "(", "2", ",", ")", "ENTER", "a", "ENTER")
    check("...and takes the answer there, spaces and brackets too", says("saved: key 1 recalls it") and w.presets() == ["1 desk (2,)"], (w.presets(), w.over()))
    w.preset("near", Pose(w.looks()["pan"], w.looks()["tilt"], 60, "auto"), 2)
    press("z", "2")
    check("a view recalled: how all is set follows", stands("zoom 60"), line())
    press("+")
    check("...and + goes on from there, not from what was before", wait_for(lambda: usb("11") == 62, 20) and stands("zoom 62"), (usb("11"), line()))
    came = len(shown.read_text().splitlines())
    press("m")
    says("filming until")
    press("q")
    out, err = p.communicate(timeout=60)
    check("q in the window closes it", came and p.returncode == 0 and not err, (p.returncode, out, err))
    kept = [n.split(".", 1)[1] for n in w.films()]
    check("a film still running then is ended and kept; nothing else stays", sorted(kept) == ["jpg", "mp4", "mp4"], w.films())
    for file in ("over", "told_mpv"):
        (w.folder / file).unlink()
    w.how("lens=1")
    p = w.start("live", "nimbie")
    check("a camera that cannot be steered has only the keys of the picture", stands("rotate 0 Text off help") and (press("h"), says("take a picture"))[1]
          and "move the camera" not in w.over() and "zoom" not in w.over() and "enlarge, in this window" in w.over(), w.over())
    press("t")
    check("a picture the window does not give is said, not claimed", says("nimbie: the window gave no picture"), w.over())
    press("m")
    check("...so is a film", says("nimbie: the window does not film") and "end the film" not in w.over(), w.over())
    press("CLOSE_WIN")
    out, err = p.communicate(timeout=60)
    check("...and the window stays until it is closed", p.returncode == 0 and "WARNING: nimbie: the window gave no picture" in flat(err), (p.returncode, out, err))
    for file in ("over", "told_mpv"):
        (w.folder / file).unlink()
    w.how("")
    w.program("ffmpeg.real", 'for a; do :; done\necho half > "$a"\necho "No space left on device" >&2\nexit 1\n')
    there = {n for n in w.films() if n.endswith(".mp4")}
    p = w.start("live", "nimbie")
    stands("help")
    press("m")
    says("filming until")
    press("m")
    check("a film that cannot be made an .mp4 is said", says("nimbie: no .mp4 of the film [1]"), w.over())
    press("q")
    _, err = p.communicate(timeout=60)
    left = [n for n in w.films() if n.endswith(".part.ts")]
    check("...what came is kept and named, and no half .mp4 stays", len(left) == 1 and Path(left[0]).name in flat(err).replace(" ", "")
          and {n for n in w.films() if n.endswith(".mp4")} == there, (err, w.films()))


def t_live_window_place(w: World, check: Checks) -> None:
    """2026-12-27: "can q please remember the position of the camera window and restart it at same position"."""
    kept = w.state / "windows" / "nimbie.json"
    def shown(*stands: int, keys: Sequence[str] = ("q",)) -> str:
        """`live` with its window moved to where it STANDS, then KEYS: what mpv was started with."""
        for file in ("over", "told_mpv", "calls"):
            (w.folder / file).unlink(missing_ok=True)
        p = w.start("live", "nimbie")
        wait_for(lambda: "elp" in w.over(), 20)
        if stands:
            write_atomic(w.folder / "stands", json.dumps(stands), 0o644)
            wait_for(lambda: kept.exists() and json.loads(kept.read_text())["left"] == stands[1], 10)
        for key in keys:
            write_atomic(w.folder / "press", key, 0o644)
            wait_for(lambda: not (w.folder / "press").exists(), 20)
            time.sleep(0.8)
        p.communicate(timeout=60)
        (w.folder / "stands").unlink(missing_ok=True)
        return next((line for line in w.calls().splitlines() if line.startswith("mpv ")), "")
    check("a window never moved opens where the Mac puts it", "--geometry" not in shown(), w.calls())
    shown(0, 40, 60, 600, 800)
    check("one that was moved, closed with q, opens there again", "--screen=0 --macos-geometry-calculation=whole --geometry=1200+80+120 "
          in shown(0, 700, 60, 600, 800, keys=("CLOSE_WIN",)), w.calls())
    check("...closed with its button too", "--geometry=1200+1400+120 " in shown(1, -30, 60, 600, 800), w.calls())
    check("...on the second screen, whose points are one pixel, and over its edge", "--screen=1 --macos-geometry-calculation=whole "
          "--geometry=600+-30+60 " in shown(), w.calls())
    write_atomic(kept, json.dumps({"screen": 2, "left": 40, "top": 60, "wide": 600, "high": 800}), 0o600)
    check("a screen that is gone: where the Mac puts it", "--geometry" not in shown(), w.calls())
    write_atomic(kept, "{", 0o600)
    check("a file that says nothing is no reason not to open", "--geometry" not in (it := shown()) and it, w.calls())
    p = w.start("live", "nimbie")
    wait_for(lambda: "elp" in w.over(), 20)
    write_atomic(w.folder / "press", "r", 0o644)
    wait_for(lambda: "otate 180" in w.over(), 20)
    write_atomic(w.folder / "stands", json.dumps((0, 50, 60, 800, 600)), 0o644)
    turned = wait_for(lambda: kept.read_text() != "{", 10) and json.loads(kept.read_text())
    write_atomic(w.folder / "press", "q", 0o644)
    p.communicate(timeout=60)
    check("turned with r, it is as wide as the picture is without that", turned and (turned["wide"], turned["high"]) == (600, 800), turned)


def t_live_place(w: World, check: Checks) -> None:
    import live_place
    there = live_place.screens()
    check("this Mac's screens: each with a size and its pixels", all(s.wide > 0 and s.high > 0 and s.pixels >= 1 for s in there)
          and (not there or (there[0].left, there[0].top) == (0, 0)), there)
    check("a program that shows no window stands nowhere", live_place.place_of(os.getpid()) is None, live_place.place_of(os.getpid()))


def t_live_terminal(w: World, check: Checks) -> None:
    ways = (("a Ctrl-C", "", "\x03", "ended [130]"), ("...at a question", "", "s1hop\x03", "ended [130]"),
            ("its window closed", "", "", "ended [0]"), ("...at a question", "", "s1hop", "ended [0]"),
            ("a window that no TERM closes", "stuck=1", "q", "ended [0]"), ("a camera that is gone", "dies=30", "", "ended [1]"))
    for what, how, typed, wanted in ways:
        w.how(how)
        t = Terminal(w, "-V", "live")
        came = t.shows("presets: none")
        t.type(typed)
        if typed in ("", "s1hop") and not how:
            came = came and (not typed or t.shows("hop"))
            (w.folder / "close").touch()
        end = t.ended(40)
        check(f"{what} leaves the terminal as it was", came and end == f"{wanted} as it was", (came, end, t.seen()))
        check("...and saves nothing", w.presets() == [], w.presets())
        (w.folder / "close").unlink(missing_ok=True)
    w.how("")
    t = Terminal(w, "live")
    came = t.shows("presets: none")
    t.type("fa")
    came = came and t.shows("looking for the value") and wait_for(lambda: w.looks().get("8") == 0, 20)
    t.type("\x03")
    check("a Ctrl-C while the focus is looked for: the camera focuses by itself again", came and t.ended(20) == "ended [130] as it was"
          and w.looks()["8"] == 1, (w.looks(), t.seen()))
    t = Terminal(w, "-V", "live", shell='set -m; "$@" & wait $!')
    came = t.shows("live, until")
    (w.folder / "close").touch()
    end = t.ended(20)
    check("behind a & it takes no keys, and is not stopped for asking", came and end.startswith("ended [0]") and "Stopped" not in t.seen(),
          (end, t.seen()))


def t_live_real_ffmpeg(w: World, check: Checks) -> None:
    found = real_ffmpeg(w)
    if found is None:
        return check("skipped: there is no ffmpeg", True)
    # in mpv's place an ffmpeg that takes 10 pictures out of the pipe, and ends as a closed window does
    w.program("mpv", f'exec {found}/ffmpeg -v error -f mpegts -i pipe:0 -frames:v 10 "$S/%d.png"\n')
    r = w.run("live", "x")
    check("what the real ffmpeg sends can be shown", r.rc == 0 and (w.folder / "10.png").is_file(), r.all())
    png = (w.folder / "10.png").read_bytes() if r.rc == 0 else b""
    check("...turned", struct.unpack(">II", png[16:24] or bytes(8)) == (48, 64), png[:24])
    mpv = next((f"{folder}/mpv" for folder in ("/opt/homebrew/bin", "/usr/local/bin") if os.access(f"{folder}/mpv", os.X_OK)), "")
    if not mpv:
        return check("skipped: there is no mpv", True)
    # the real mpv, showing nothing: large pictures, which once filled the pipe and stood still at the first
    picture = w.folder / "tool" / "picture_test.py"
    picture.write_text(picture.read_text().replace("testsrc=s=64x48:r=5", "testsrc=s=1920x1440:r=30"))
    w.program("mpv", f'exec {mpv} --vo=null "$@"\n')
    t = Terminal(w, "live", "x")
    came = t.shows("h shows them all")
    t.type("m")
    came = came and t.shows("filming until m is pressed again")
    time.sleep(2)
    t.type("m")
    kept = t.shows("film kept: ") and re.search(r"film kept: (\S+\.mp4)", t.seen())
    t.type("q")
    end = t.ended()
    counted = subprocess.run([f"{found}/ffprobe", "-v", "error", "-count_packets", "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0",
                              kept[1]], capture_output=True, text=True, check=False).stdout.strip(",\n") if kept else ""
    check("the real mpv takes a large picture on and on, films it, and closes", came and end == "ended [0] as it was" and counted.isdigit() and int(counted) > 15,
          (came, end, counted, t.seen()))


# ---- one picture for several ---------------------------------------------------------------------

def opened(w: World) -> int:
    """How often the camera itself was opened for a picture."""
    return len(re.findall(r"-f avfoundation (?!-list_devices)", w.calls()))


def t_shared_beside_live(w: World, check: Checks) -> None:
    """2026-12-28: "can you make it so that the live does NOT disturb for ANY camera ?", after a still and a film beside a live
    picture had both striped."""
    w.usb_is(usb_state(30, -10))
    log = w.folder / "log"
    p = w.start("-D", os.fspath(log), "live")
    came = wait_for(lambda: log.exists() and "live, until its window is closed (q)" in log.read_text())
    r = w.run("still", "rotate=270")
    check("a still beside a live picture is taken from that", came and r.rc == 0 and "desk: `my-camera live` has it open: the picture is taken from there" in flat(r.out)
          and "-desk.jpg" in flat(r.out).replace(" ", "") and r.err == "", (came, r.all()))
    check("...the camera is opened once, and the still is turned from how live has it", opened(w) == 1
          and re.search(r"-re -live_start_index -1 -max_reload 10 -f hls -i \S+/shared/desk/picture\.m3u8 -vf hflip,vflip -r 5", flat(w.calls())), w.calls())
    film = w.start("film", "size=1280x720", "--seconds", "3")
    filming = wait_for(lambda: any(name.endswith(".part.mp4") for name in w.films()))
    (w.folder / "close").touch()
    stays = wait_for(lambda: "desk: stays open until the film or still that another my-camera takes of it is done" in flat(log.read_text()), 20)
    out, err = film.communicate(timeout=60)
    live_out, live_err = p.communicate(timeout=60)
    check("live closed meanwhile keeps the camera open until the film is whole", filming and stays and film.returncode == 0 and p.returncode == 0
          and "-desk.mp4" in flat(out).replace(" ", "") and "ended at" not in err, (filming, stays, out, err, live_out, live_err))
    check("...the size is live's, and there is no sound: it says so", ", in 1920x1080 30, not 1280x720" in flat(out) and "the film has no sound: a live picture has none" in flat(err), (out, err))
    check("...the camera was opened once still, and nothing of the sharing stays", opened(w) == 1 and sorted(f.name for f in (w.state / "shared" / "desk").iterdir()) == ["owner", "readers"], w.calls())


def t_shared_beside_film(w: World, check: Checks) -> None:
    w.usb_is(usb_state(30, -10))
    film = w.start("film", "--seconds", "12")
    filming = wait_for(lambda: any(name.endswith(".part.mp4") for name in w.films()))
    log = w.folder / "log"
    p = w.start("-D", os.fspath(log), "live")
    came = wait_for(lambda: log.exists() and "live, until its window is closed (q)" in log.read_text())
    once = opened(w)
    _, err = film.communicate(timeout=60)
    check("live beside a film shows its picture, and the film is as if alone", filming and came and once == 1 and film.returncode == 0 and err == "", (filming, came, once, err))
    here = wait_for(lambda: log.read_text().count("live, until its window is closed (q)") == 2, 30)
    (w.folder / "close").touch()
    out, err = p.communicate(timeout=60)
    check("...once the film is done, live opens the camera itself", here and opened(w) == 2 and p.returncode == 0 and "`my-camera film` is done with it: it is opened here" in flat(out)
          and "WARNING" not in err, (out, err, w.calls()))


def t_shared_ends(w: World, check: Checks) -> None:
    """2026-12-28: a still beside a film that broke off tried again and again."""
    w.usb_is(usb_state(30, -10))
    film = w.start("film", "--seconds", "1")
    filming = wait_for(lambda: any(name.endswith(".part.mp4") for name in w.films()))
    r = w.run("still")
    out, err = film.communicate(timeout=60)
    check("a still whose film ends before it is taken opens the camera itself, once that is free", filming and film.returncode == 0 and r.rc == 0
          and opened(w) == 2 and r.out.count("has it open") == 1 and "-desk" in r.out and "WARNING" not in r.err + err, (r.all(), out, err, w.calls()))


def t_shared_waits(w: World, check: Checks) -> None:
    w.usb_is(usb_state(30, -10))
    w.how("mute=1")
    still = w.start("still")
    first = wait_for(lambda: opened(w) == 1)
    second = w.start("still")
    time.sleep(2)
    check("a still shares nothing: the next one waits", first and opened(w) == 1 and second.poll() is None, w.calls())
    w.how("")
    os.killpg(still.pid, signal.SIGKILL)            # nothing it could clear up
    out, err = second.communicate(timeout=60)
    still.communicate()
    check("...says so, and has the camera once the other one is gone, however that ended", second.returncode == 0 and "desk: waits until `my-camera still` is done with it" in flat(out)
          and "-desk" in out and err == "", (out, err))


def t_shared_real_ffmpeg(w: World, check: Checks) -> None:
    found = real_ffmpeg(w)
    if found is None:
        return check("skipped: there is no ffmpeg", True)
    film = w.start("film", "x", "--seconds", "14")
    came = wait_for(lambda: any(name.endswith(".part.mp4") for name in w.films()))
    beside = w.start("film", "x", "rotate=0", "--seconds", "4")
    r = w.run("still", "x")
    out, err = beside.communicate(timeout=60)
    whole, wrong = film.communicate(timeout=60)
    def shown(text: str) -> str:
        file = re.search(r"(/\S+\.(?:mp4|jpg)) \(", flat(text).replace("- ", "-"))
        return subprocess.run([f"{found}/ffprobe", "-v", "error", "-count_packets", "-show_entries", "stream=codec_name,width,height,nb_read_packets", "-of", "csv=p=0",
                               file[1]], capture_output=True, text=True, check=False).stdout if file else ""
    its, other, still = shown(whole), shown(out), shown(r.out)
    check("a film whose picture is shared is whole, with its sound", came and film.returncode == 0 and re.match(r"h264,48,64,(7\d|8\d)\naac,", its), (its, whole, wrong))
    check("...a film beside it, turned otherwise, has the sound too", beside.returncode == 0 and re.match(r"h264,64,48,(4\d|5\d)\naac,", other), (other, out, err))
    check("...and so is a still", r.rc == 0 and still.startswith("mjpeg,48,64"), (still, r.all()))


# ---- Ctrl-C and worse ----------------------------------------------------------------------------

def ctrl_c(p: subprocess.Popen[str]) -> None:
    """A Ctrl-C as a terminal sends it: to the whole foreground group."""
    os.killpg(p.pid, signal.SIGINT)


def wait_for(what: Callable[[], object], limit: float = 60) -> bool:
    """Waits until WHAT holds: a loaded machine gets its time."""
    end = time.monotonic() + limit
    while not what():
        if time.monotonic() > end:
            return False
        time.sleep(0.05)
    return True


def t_ctrl_c_waiting(w: World, check: Checks) -> None:
    w.how("mute=1")
    p = w.start("still", "nimbie")
    check("it films", wait_for(lambda: "frame=" in w.film("log")), w.films())
    ctrl_c(p)
    out, err = p.communicate(timeout=60)
    check("a Ctrl-C while the picture is awaited: 130 and one line", p.returncode == 130 and flat(err) == (
        "my-camera: interrupted (Ctrl-C) while waiting for nimbie's first picture: none was taken"), (p.returncode, out, err))
    check("...ffmpeg was told to end, and has", (w.folder / "told").exists())
    check("...nothing is left", w.films() == [], w.films())


def t_ctrl_c_filming(w: World, check: Checks) -> None:
    p = w.start("film", "nimbie", "--seconds", "50")
    began = wait_for(lambda: re.search(r"frame=\s+[1-9]\d", w.film("log")))
    ctrl_c(p)
    _, err = p.communicate(timeout=60)
    check("a Ctrl-C ends a film of N seconds: 130", began and p.returncode == 130, (p.returncode, err))
    found = re.fullmatch(r"my-camera: interrupted \(Ctrl-C\) while nimbie was filming: the film so far is kept, "
                         r"(\S+\.mp4)", flat(err))
    check("...what there is of it is kept, and named", found and Path(found.group(1)).is_file(), err)
    shutil.rmtree(w.state / "films")
    w.how("ends=2")                                     # a review, 2026-12-26: the second one deleted the film
    p = w.start("film", "nimbie", "--seconds", "50")
    began = wait_for(lambda: re.search(r"frame=\s+[1-9]\d", w.film("log")) and w.film("part.mp4"))
    ctrl_c(p)
    asked = wait_for(lambda: list((w.state / "films").rglob("*.stop")), 10)
    time.sleep(0.5)
    ctrl_c(p)
    _, err = p.communicate(timeout=60)
    check("...after a second Ctrl-C too", began and asked and p.returncode == 130 and [n for n in w.films() if n.endswith(".mp4") and ".part" not in n],
          (p.returncode, err, w.films()))


def t_ended_by_signal(w: World, check: Checks) -> None:
    for signum in (signal.SIGTERM, signal.SIGHUP):
        p = w.start("film", "nimbie", "--seconds", "50")
        began = wait_for(lambda: re.search(r"frame=\s+[1-9]\d", w.film("log")) and w.film("part.mp4"))
        p.send_signal(signum)
        _, err = p.communicate(timeout=60)
        check(f"a {signum.name} ends a film as a Ctrl-C does: one line, {128 + signum}", began and p.returncode == 128 + signum and re.fullmatch(
            rf"my-camera: ended \({signum.name}\) while nimbie was filming: the film so far is kept, \S+\.mp4", flat(err)), (p.returncode, err))
        check("...it is kept, and nothing else is left", sorted(n.split(".", 1)[1] for n in w.films()) == ["log", "mp4"], w.films())
        shutil.rmtree(w.state / "films")
        log = w.folder / f"log.{signum.name}"
        p = w.start("-D", os.fspath(log), "live", "nimbie")
        began = wait_for(lambda: log.exists() and "live, until" in log.read_text())
        p.send_signal(signum)
        p.communicate(timeout=60)
        check("...and closes the live window, with nothing left", began and p.returncode == 128 + signum and w.films() == [], (p.returncode, w.films()))
    p = subprocess.Popen(["/usr/bin/nohup", sys.executable, "-I", "-S", os.fspath(w.launcher), "film", "nimbie", "--seconds", "1"], env=w.env(),
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=w.folder, start_new_session=True)
    began = wait_for(lambda: w.film("part.mp4"))
    p.send_signal(signal.SIGHUP)
    out, _ = p.communicate(timeout=60)
    check("under nohup a SIGHUP is none of its business", began and p.returncode == 0 and ".mp4 (" in flat(out), (p.returncode, out))


def t_live_past_midnight(w: World, check: Checks) -> None:
    rec = Recording.__new__(Recording)                  # as one that began yesterday
    films = w.folder / "films"
    vars(rec).update(_films=films, _camera=types.SimpleNamespace(name="desk"), _base=films / "2026-01-01" / "235900-desk")
    began, file = datetime.date.today(), rec.beside("jpg")
    check("a picture kept from it goes into the folder of its own day", file.parent.name in (f"{began}", f"{datetime.date.today()}")
          and file.parent.is_dir(), file)


def t_ctrl_c_live(w: World, check: Checks) -> None:
    log = w.folder / "log"
    p = w.start("-D", os.fspath(log), "live", "nimbie")
    began = wait_for(lambda: log.exists() and "live, until" in log.read_text())
    ctrl_c(p)
    _, err = p.communicate(timeout=60)
    check("a Ctrl-C closes the live window: 130 and one line", began and p.returncode == 130 and flat(err).endswith(
        "my-camera: interrupted (Ctrl-C) while nimbie was shown live"), (p.returncode, err))
    check("...ffmpeg has ended, and nothing is left", w.films() == [], w.films())


def t_ctrl_c_turning(w: World, check: Checks) -> None:
    p = w.start("aim", "tilt=-90")
    began = wait_for(lambda: json.loads(w.usb.read_text()).get("tilt_by"))
    ctrl_c(p)
    _, err = p.communicate(timeout=60)
    check("a Ctrl-C while it turns by speed", began and p.returncode == 130 and "while desk was turning" in flat(err),
          (p.returncode, err))
    check("...stops the camera, which would turn on to its end", json.loads(w.usb.read_text())["tilt_by"] == 0,
          w.usb.read_text())


def t_ctrl_c_command(w: World, check: Checks) -> None:
    p = w.start("film", "nimbie", "--", "sh", "-c", "trap 'echo it ends; exit 7' INT; touch started; while :; do sleep 0.1; done")
    began = wait_for((w.folder / "started").exists)
    ctrl_c(p)
    out, err = p.communicate(timeout=60)
    check("a Ctrl-C is the filmed command's", began and "it ends" in out and p.returncode == 7, (p.returncode, out, err))
    check.has("...the film goes on until it ends", "nimbie: Ctrl-C went to the command; it is filmed until it ends", err)
    check.has("...and is kept", "nimbie.mp4 (0 KB, 1600x1200, ffmpeg [255])", out)
    r = w.run("film", "nimbie", "--", "sh", "-c", "kill -TERM $$")
    check("a command ended by a signal: 128 and its number", r.rc == 143, r.all())


def t_killed(w: World, check: Checks) -> None:
    p = w.start("film", "nimbie", "--seconds", "50")
    began = wait_for(lambda: re.search(r"frame=\s+[1-9]", w.film("log")))
    p.kill()
    p.communicate(timeout=60)
    films = w.state / "films"
    ended = wait_for(lambda: list(films.rglob("*.ended")), 30)
    check("my-camera killed: ffmpeg ends by itself, its file finished", began and ended
          and w.film("ended") == "255\n", w.films())
    check("...under a name that is no result", [n for n in w.films() if n.endswith(".mp4")]
          == [n for n in w.films() if n.endswith(".part.mp4")] != [], w.films())
    r = w.run("still", "nimbie")
    check("...and the next run films", r.rc == 0, r.all())


# ---- the commands, as the README shows them ------------------------------------------------------

def unplug_nimbie(w: World) -> None:
    (w.folder / "devices").write_text("\n".join(
        line for line in DEVICES.splitlines() if "USB Camera" not in line and "Capture" not in line) + "\n")


def t_list(w: World, check: Checks) -> None:
    unplug_nimbie(w)
    r = w.run("list")
    check("list, as the README has it", [flat(line) for line in r.out.splitlines()] == [
        "CAMERA MODEL USB PICTURE LOOKS AT",
        "desk * obsbot.tiny-3 2 1080x1920 30 fps pan 30 tilt 0 zoom 0 focus auto"] and r.rc == 0 and r.err == "", r.all())
    starts = {tuple(m.start() for m in re.finditer(r"(?<=  )\S", line)) for line in r.out.splitlines()[:2]}
    check("...its columns stand below each other", len(starts) == 1, r.out)
    check("...it made nothing", not w.state.exists())
    w.conf.write_text(w.conf.read_text().replace("[camera desk]", "[camera gone]\npicture = macos\ndevice = Gone\n[camera desk]"))
    r = w.run("-V", "list")         # 2026-12-28: "PLUGGED as FIRST column please and sort by PLUGGED"
    check("-V: every camera, as the README has it, those plugged in first", flat(r.out[r.out.index("PLUGGED"):]).startswith(
        "PLUGGED CAMERA MODEL USB PICTURE LOOKS AT yes desk * obsbot.tiny-3 2 1080x1920 30 fps pan 30 tilt 0 zoom 0 focus auto "
        "no gone unknown.gone - macos - no nimbie logitech.0991 - 1600x1200 5 fps - "), r.all())
    w.conf.write_text("[my-camera]\ndefault = gone\n[camera gone]\npicture = macos\ndevice = Gone\n")
    check("one that is not there is not listed", "gone" not in w.run("list").out, w.run("list").all())
    w.conf.write_text(DEFAULT_CONFIG + NIMBIE)
    w.preset("hopper", HOPPER)
    w.preset("", Pose(pan=5.5), 2)
    r = w.run("list", "DESK")
    check("list <camera>, as the README has it", r.out.splitlines() == [
        "desk: there, OBSBOT Tiny 3 StreamCamera, 1920x1080 turned by 90: 1080x1920, 30 fps",
        "  model     obsbot.tiny-3",
        "  slow-mo   1080x1920, 120 fps",
        "  usb       2, 480 Mbit/s: all this camera can",
        "  sizes     3840x2160@30, 1920x1440@30, 1920x1080@60, 1280x960@30, 1280x720@60, 640x480@30,",
        "    640x360@30",
        "  looks at  pan 30 tilt 0 zoom 0 focus auto",
        "  can       pan -130 to 130, tilt -90 to 90, zoom 0 to 100, focus 0 to 100 or auto",
        "  presets   1 hopper: pan 30 tilt -10 zoom 0 focus auto",
        "            2: pan 5.5"], r.all())
    r = w.run("list", "nimbie")
    check("one that is not there: why; nothing turns it, so `save` is not advised, which refuses it", flat(r.out) == "nimbie: "
          'not there, USB Camera VID, 1600x1200, 5 fps model logitech.0991 why no camera whose name starts with "USB Camera VID" macOS lists: '
          "FaceTime HD Camera, OBSBOT Tiny 3 StreamCamera plugged in? -- else name it in [camera nimbie] device", r.out)
    w.conf.write_text(DEFAULT_CONFIG.replace("desk", "bare"))
    check.has("one without presets: how to make one", "or auto presets none: my-camera save bare <preset> keeps how it is now",
              w.run("list", "bare").out)
    w.usb_is(usb_state(no_controls=1))
    r = w.run("list", "bare")
    check("one that lets nothing be set, and is not told to save that", r.out.endswith("  can       not turn, zoom or focus\n"), r.out)
    w.usb_is(usb_state())
    w.conf.write_text(DEFAULT_CONFIG + "[camera door]\npicture = rtsp\nurl = rtsp://192.0.2.20/x\nmodel = instar.in-8415\n[camera slow]\npicture = macos\ndevice = OBSBOT Tiny 3\n")
    asked = {name: w.run("still", name) for name in ("obsbot.tiny-3", "OBSBOT_tiny-3")}
    check("each camera goes by <manufacturer>.<model> too, or <manufacturer>_<model>; of two, the first in the config", all(
        r.rc == 0 and "-desk" in flat(r.out).replace(" ", "") for r in asked.values()), {name: r.all() for name, r in asked.items()})
    check("a network camera's model is the config's", "door:camera instar.in-8415" in w.run("diag", "complete", "live").out, w.run("diag", "complete", "live").all())
    w.conf.write_text(DEFAULT_CONFIG.replace("model     =  ", "model     = Tiny"))
    check.has("...one that is none", "ERROR 097 [2]: [camera desk] model = Tiny: it takes <manufacturer>.<model>, in small letters", w.run("list").all())
    w.conf.write_text(DEFAULT_CONFIG.replace("desk", "bare"))
    check.has("an unknown camera", "ERROR 049 [2]: list: x: no camera - cameras: bare", w.run("list", "x").all())


def t_plugged(w: World, check: Checks) -> None:
    """2026-12-27: "please add a new camera model: logitech reach ! it is plugged. please have my-camera if only one camera is
    plugged automatically chose this", and "ALSO add logitech MX Brio"."""
    plug(w, TINY_LINE, REACH_LINE)
    w.usb_is(usb_state(id=REACH_USB))
    def listed() -> list[str]:
        return [flat(line) for line in w.run("list").out.splitlines()[1:]]
    check("one the config does not have is there by its own name, and can be set; with two the config's default stays", [line.split(" pan ")[0] for line in listed()] == [
        "desk * obsbot.tiny-3 ? 1080x1920 30 fps ?", "reach logitech.reach 2 1920x1080 30 fps"], listed())
    r = w.run("still", "reach")
    check("...a picture of it is taken, with its own microphone", r.rc == 0 and "-reach.jpg" in flat(r.out).replace(" ", "")
          and "-i Reach (StreamCam):Reach (StreamCam)" in w.calls(), (r.all(), w.calls()))
    check("...by <manufacturer>.<model> too: \"always have MANUFACTURER_MODEL or MANUFACTURER.MODEL selector\"", all(
        "-reach" in flat(w.run("still", name).out).replace(" ", "") for name in ("logitech.reach", "logitech_reach")), w.films())
    plug(w, REACH_LINE)
    r = w.run("still")
    check("the only one plugged in is taken, and it is said why", r.rc == 0 and "reach: the only camera plugged in; desk, the usual one, is not there" in flat(r.err)
          and "-reach.jpg" in r.out.replace("\n", "").replace(" ", ""), r.all())
    check("...list marks it", any(line.startswith("reach * logitech.reach 2") for line in listed()), listed())
    w.conf.write_text(DEFAULT_CONFIG.replace("default = desk", "default = mac") + "[camera mac]\npicture = macos\ndevice = FaceTime\n")
    r = w.run("still")
    check("the default the config names is taken while it is there", r.rc == 0 and "-mac.jpg" in r.out.replace("\n", "").replace(" ", "") and r.err == "", r.all())
    w.conf.write_text("[camera mac]\npicture = macos\ndevice = FaceTime\n")
    r = w.run("still")
    check("one that is only the first there is no such word", "reach: the only camera plugged in" in flat(r.err) and "is not there" not in r.err, r.all())
    plug(w, TINY_LINE)
    w.usb_is(usb_state())
    w.conf.write_text(DEFAULT_CONFIG)
    r = w.run("still")
    check("the default as the only one: nothing to say", r.rc == 0 and r.err == "" and "-desk.jpg" in r.out.replace("\n", "").replace(" ", ""), r.all())
    plug(w, "MX Brio  [uid:0x230000046d0944]", "Studio Display Camera  [uid:0x1000005ac1112]", "Reach (StreamCam)  [uid:0x240000046d0948]", "Desk Cam (2)  [uid:0x25000012340001]")
    check("an MX Brio in 4K, one not known here as macOS has it; Apple's own is no camera plugged in", [line.split(" ? ")[0] for line in listed()] == [
        "brio logitech.mx-brio", "reach logitech.reach", "desk-cam 1234.desk-cam"] and "logitech.mx-brio ? 3840x2160 30 fps" in "\n".join(listed()) and "desk-cam ? macos 30 fps" in "\n".join(listed()), listed())
    w.conf.write_text(DEFAULT_CONFIG + "[camera reach]\npicture = macos\ndevice = Other\n")
    check("a name the config has for another one is not taken twice", any(line.startswith("reach-2 ") for line in listed()), listed())
    r = w.run("diag", "complete", "live")
    check("Tab offers both names", {"brio:camera logitech.mx-brio", "logitech.mx-brio:camera brio"} <= set(r.out.splitlines()), r.out)
    w.conf.write_text(DEFAULT_CONFIG)
    plug(w, TINY_LINE.replace("OBSBOT", "Obsbot"))
    check("a second name of its own is short: the model", any(line.startswith("tiny-3 * obsbot.tiny-3 ") for line in listed()), listed())


def t_brio_usb2(w: World, check: Checks) -> None:
    """2026-12-27, the first MX Brio, plugged in at USB 2: "Selected video size (3840x2160) is not supported by the device"."""
    plug(w, "MX Brio  [uid:0x120000046d0944]")
    w.usb_is(usb_state(id=0x046D0944, usb2=1))
    def opened() -> list[tuple[str, str]]:
        return re.findall(r"-framerate (\d+) -video_size (\d+x\d+)", w.calls())
    r = w.run("still", "brio")
    check("the largest it offers, when it has no 4K", r.rc == 0 and opened() == [("30", "1920x1080")], (r.all(), w.calls()))
    r = w.run("film", "brio", "--slow-mo", "--seconds", "1")
    check("...and the largest at 60 for slow motion", r.rc == 0 and opened()[1:] == [("60", "1600x896")], (r.all(), w.calls()))
    r = w.run("list", "brio")
    check("list says what is missing, and what may bring it back", "missing 3840x2160@30, which it is known for usb 2, 480 Mbit/s: it is made for more; its own cable, in a USB 3 port, may help" in flat(r.out)
          and "sizes 1920x1080@30, 1600x896@60, 1280x720@60, 640x480@60" in flat(r.out) and "slow-mo 1600x896, 60 fps" in flat(r.out), r.all())
    w.usb_is(usb_state(id=0x046D0944, usb=4))
    r = w.run("list", "brio")
    check("at USB 3 nothing is missing", "missing" not in r.out and "usb 3, 5000 Mbit/s" in flat(r.out) and "3840x2160, 30 fps" in r.out, r.all())


def t_live_late(w: World, check: Checks) -> None:
    """2026-12-27, a Reach on a busy Mac: "when I turn off auto there is a whitebalance value selected which is much warmer... bug
    ??" -- a picture that came late was taken for the one at the new value: 4961 was said to match, which was 6100."""
    w.how("late=0.7")
    p = w.start("live", "desk")
    def seen(words: str) -> bool:
        return wait_for(lambda: words in w.over(), 30)
    ready = seen("\\fs17")
    write_atomic(w.folder / "press", "b a", 0o644)
    done = seen("its colours as near as it gets")
    its = w.looks()
    check("the colours stay when the white balance is taken by hand, however late the picture comes",
          ready and done and its.get("picture 11") == 0 and abs(its.get("picture 10", 0) - 3750) <= 200, (its, w.over()))
    wait_for(lambda: not (w.folder / "press").exists(), 20)
    write_atomic(w.folder / "press", "q", 0o644)
    p.communicate(timeout=60)


def t_live_slow_window(w: World, check: Checks) -> None:
    """2026-12-28, while a release was tested beside it: a window that took more than 2 s to start had lost keys and its size."""
    w.how("slow=5")
    p = w.start("live", "desk")
    ready = wait_for(lambda: "\\fs17" in w.over(), 30)
    told = (w.folder / "told_mpv").read_text()
    check("a window that starts slowly is told all the same what to pass on, and says its size", ready and '"CLOSE_WIN", "quit"' in told and "observe_property" in told
          and wait_for(lambda: w.over().count("\\fs17\\bord2") == 3, 20), (told[-300:], w.over()))
    write_atomic(w.folder / "press", "q", 0o644)
    ended = wait_for(lambda: p.poll() is not None, 20)
    (w.folder / "close").touch()
    p.communicate(timeout=60)
    check("...so q closes it", ended and p.returncode == 0, p.returncode)


def t_slow_mo(w: World, check: Checks) -> None:
    """2026-12-27: "it is confusing that the slow-mo mode is a new camera, it should rather be a setting you can toggle"."""
    plug(w, TINY_LINE, REACH_LINE)
    ends_films(w)
    def says(words: str) -> bool:
        return wait_for(lambda: words in re.sub(r"\{[^}]*\}", "", w.over()), 20)
    def press(key: str) -> None:
        wait_for(lambda: not (w.folder / "press").exists(), 20)
        write_atomic(w.folder / "press", key, 0o644)
    r = w.run("film", "desk", "--slow-mo", "--seconds", "1")
    check("--slow-mo films as fast as the model can", r.rc == 0 and "-framerate 120 -video_size 1920x1080" in w.calls(), (r.all(), w.calls()))
    (w.folder / "calls").unlink()
    r = w.run("film", "--seconds", "1", "reach", "--slow-mo")
    check("...a Reach without its own microphone, which gives noise then", r.rc == 0 and "-framerate 60 -video_size 1920x1080" in w.calls()
          and "-i Reach (StreamCam):none" in w.calls(), (r.all(), w.calls()))
    w.conf.write_text(DEFAULT_CONFIG.replace("slow-mo   =              ", "slow-mo   = 1280x720 240") + "[camera mac]\npicture = macos\ndevice = FaceTime\n")
    check.has("the config's size and rate go before; list says them", "slow-mo   720x1280, 240 fps", w.run("list", "desk").out)
    check.has("one that has nothing faster says so", "ERROR 099 [1]: mac: it films no faster than it does", w.run("film", "mac", "--slow-mo", "--seconds", "1").err)
    check.has("...and what takes no slow motion", "ERROR 100 [2]: still takes no --slow-mo", w.run("still", "--slow-mo").err)
    w.conf.write_text(DEFAULT_CONFIG.replace("slow-mo   =              ", "slow-mo   = 120        "))
    check.has("a value that is none", "ERROR 098 [2]: [camera desk] slow-mo = 120: it takes WIDTHxHEIGHT and pictures a second", w.run("list").err)
    w.conf.write_text(DEFAULT_CONFIG)
    (w.folder / "calls").unlink()
    p = w.start("live", "desk")
    check("live says how it is set", says("slow-mo off"), w.over())
    press("o")
    check("o shows the same camera with it on", says("slow-mo on") and wait_for(lambda: w.calls().count("-framerate 120") == 1, 20), (w.over(), w.calls()))
    press("o")
    check("...and off again", says("slow-mo off") and wait_for(lambda: w.calls().count("-framerate 30") == 2, 20), (w.over(), w.calls()))
    press("q")
    out, err = p.communicate(timeout=60)
    check("...and nothing went wrong", p.returncode == 0 and "WARNING" not in err and "ERROR" not in err, (out, err))


def t_quality(w: World, check: Checks) -> None:
    """2026-12-27: "if the quality feature makes sense then please built it in under the verb "quality"". The Reach of that
    day: its autofocus had missed the desk, and a blue protective film was still on its lens."""
    plug(w, TINY_LINE, REACH_LINE)
    before = json.loads(w.usb.read_text())
    r = w.run("quality")
    check("the usual camera, in a table of one", r.rc == 0 and [" ".join(row.split()) for row in r.out.splitlines()[-2:]] == [
        "CAMERA DETAIL NOISE BRIGHT WHITE BLACK COLOUR", "desk 4.7 % 1.0 % 46 % 0 % 1 % +7"], r.all())
    check("...nothing is kept, and nothing was set", w.films() == [] and json.loads(w.usb.read_text()).get("8") == before.get("8"), w.films())
    r = w.run("quality", "reach", "obsbot.tiny-3")
    check("two are compared, by either name", r.rc == 0 and "as much detail: reach and desk" in r.out and "the same thing fills" in r.out, r.all())
    check.has("a film left on a lens shows in its colours", "WARNING: reach is much bluer than desk [-29, +7] - its white balance, or a "
              "protective film still on its lens?", r.err)
    r = w.run("quality", "desk", "--try-settings")
    said = flat(r.out)
    check("--try-settings finds where the lens is sharp, which the autofocus missed", r.rc == 0 and re.search(
        r"focus auto -> 2[5-7]: detail 4.7 -> 1[12].\d %", said), r.all())
    check("...one after the other, each with the best before it", "sharpness 50 -> 100: detail" in said and "together focus 2" in said, r.all())
    check("...but not at the price of what is lost in black", "contrast 100" not in said and re.search(r"contrast \d+ -> 75:", said), r.all())
    now = w.looks()
    check("...and leaves all as it was", re.search(r"now all as it was. To keep that as a preset: my-camera save desk <preset> all focus=2[5-7] sharpness=100 contrast=75", said) and now.get("8") == 1 and (
        now.get("picture 8"), now.get("picture 3")) == (50, 50), (r.all(), now))
    p = w.start("quality", "desk", "--try-settings")
    check("while it tries", wait_for(lambda: w.looks().get("8") == 0, 30), w.looks())
    ctrl_c(p)
    out, err = p.communicate(timeout=60)
    check("a Ctrl-C puts all back, too", p.returncode == 130 and w.looks().get("8") == 1 and "they are as they were" in flat(err), (out, err, w.looks()))
    check.has("a word that is no camera", "ERROR 103 [2]: quality: hopper: no camera", w.run("quality", "hopper").err)
    check.has("what does not try settings", "ERROR 105 [2]: still takes no --try-settings", w.run("still", "--try-settings").err)
    w.conf.write_text("[camera mac]\npicture = macos\ndevice = FaceTime\n")
    check.has("a camera that has none to try", "ERROR 104 [1]: mac: its settings cannot be changed", w.run("quality", "mac", "--try-settings").err)
    w.how("dies=3")
    check.has("a picture that ends", "ERROR 101 [1]: mac: the picture ended before it was measured (ffmpeg [1])", w.run("quality", "mac").err)


def t_quality_samples(w: World, check: Checks) -> None:
    """2026-12-27: "please have "quality" be able to "--sample" one model and then I switch and then you "--sample" the other
    model and then you can compare the collected samples with "quality --samples"": one plug for two cameras."""
    plug(w, TINY_LINE)
    check.has("no sample yet: how to take one", "ERROR 117 [1]: quality --samples: there is no sample yet - my-camera quality --sample <camera> takes one", w.run("quality", "--samples").err)
    r = w.run("quality", "--sample", "desk", "--try-settings")
    check("the first one: measured, tried, and kept", r.rc == 0 and "desk: sampled, " in flat(r.out) and "my-camera quality --samples compares" in flat(r.out) and w.films() == [], r.all())
    r = w.run("quality", "--samples")
    rows = [" ".join(row.split()) for row in r.out.splitlines()]
    check("...it is there as it was and at its best", r.rc == 0 and rows[0] == "CAMERA DETAIL NOISE BRIGHT WHITE BLACK COLOUR SAMPLED SIZE" and rows[1].startswith("desk 4.7 % 1.0 % ") and
          rows[1].endswith(" 1920x1080@30") and re.match(r"desk, best 1\d\.\d % ", rows[2]) and re.search(r"desk, best: focus=2[5-7] sharpness=100 contrast=75", r.out), r.all())
    w.usb_is(usb_state(id=REACH_USB))
    plug(w, REACH_LINE)                     # the other one in its place
    r = w.run("quality", "--sample")
    check("the second one, the only one plugged in now", r.rc == 0 and "reach: sampled, " in flat(r.out), r.all())
    r = w.run("quality", "--samples")
    check("both are compared, though they were never there together", r.rc == 0 and [row.split("  ")[0] for row in r.out.splitlines()[:4]] == ["CAMERA", "desk", "desk, best", "reach"]
          and "most detail: desk, best" in r.out and "half an hour" not in r.err, r.all())
    first = sorted((w.state / "samples").glob("*-desk.json"))[0]
    first.write_text(re.sub(r'"at": [\d.]+', f'"at": {time.time() - 7200}', first.read_text()))
    check.has("samples from two hours apart: the light", "WARNING: the samples are more than half an hour apart: the light may have changed", w.run("quality", "--samples").err)
    old = first.with_name("2026-01-01_000000-desk.json")
    old.write_text(first.read_text().replace("1920x1080@30", "640x480@30"))
    check("of one camera the newest counts, whatever else was kept", "640x480" not in w.run("quality", "--samples").out)
    first.write_text("[{}]")
    check.has("a file that is none", f"ERROR 116 [1]: {first}: no sample of this version", flat(w.run("quality", "--samples").err).replace(" - ", " "))
    check.has("--samples with a camera", "ERROR 118 [2]: quality: --samples stands alone", w.run("quality", "--samples", "desk").err)
    check.has("another command", "ERROR 105 [2]: still takes no --sample: only quality does", w.run("still", "--sample").err)


def t_quality_real_ffmpeg(w: World, check: Checks) -> None:
    """The filters are ffmpeg's own business: only the real one can say whether it takes them."""
    if real_ffmpeg(w) is None:
        return check("skipped: there is no ffmpeg", True)
    r = w.run("quality", "x")
    row = r.out.splitlines()[-1].split() if r.rc == 0 else []
    check("a test picture is measured", row[:1] == ["x"] and float(row[1]) > 1 and 20 < float(row[5]) < 90, r.all())


def t_live_choose(w: World, check: Checks) -> None:
    """2026-12-27: "Else have the VIEWER also be able to list models and select with 1-9 and with cursor + Enter please on screen"."""
    plug(w, TINY_LINE, REACH_LINE)
    ends_films(w)
    def press(*keys: str) -> None:
        wait_for(lambda: not (w.folder / "press").exists(), 20)
        write_atomic(w.folder / "press", " ".join(keys), 0o644)
    def says(words: str) -> bool:
        return wait_for(lambda: words in w.over(), 20)
    def titles() -> list[str]:
        return re.findall(r"--title=(\S+)", w.calls())
    def marked() -> str:
        """The line that stands on the background of the chosen one."""
        found = re.search(rf"pos\([\d.]+,([\d.]+)\)[^\n]*c&H{'A05014'}&", w.over())
        at = float(found[1]) + 1 if found else -1
        return " ".join(re.findall(rf"pos\([\d.]+,{at:g}\)[^}}]*\}}([^\n]*)", w.over()))
    p = w.start("live")
    check("two are plugged in and none is named: they stand over the picture of the usual one, which is marked", says("which camera? 1 to 2, or ")
          and marked() == "1 desk (obsbot.tiny-3) 1080x1920 30 fps" and "}reach (logitech.reach) 1920x1080 30 fps" in w.over() and titles() == ["desk"], (marked(), w.over()))
    press("DOWN")
    check("a cursor key marks the next one", wait_for(lambda: marked().startswith("2 reach"), 20), w.over())
    press("DOWN", "DOWN", "UP", "DOWN")
    check("...round and round, each press counts", wait_for(lambda: not (w.folder / "press").exists(), 20) and wait_for(lambda: marked().startswith("2 reach"), 20), w.over())
    w.usb_is(usb_state(id=REACH_USB))
    (w.folder / "over").unlink()
    press("ENTER")
    check("Return shows it in place of the first", wait_for(lambda: titles() == ["desk", "reach"], 30) and says("\\fs17"), (titles(), w.over()))
    check("...and asks no more", "which camera?" not in w.over(), w.over())
    press("c")
    check("c shows them again, with this one marked", says("which camera?") and marked().startswith("2 reach"), w.over())
    press("ESC")
    check("Esc stays with it", wait_for(lambda: "which camera?" not in w.over(), 20) and p.poll() is None, w.over())
    press("m")
    says("filming until")
    press("c", "2")
    check("so does its own number", wait_for(lambda: not (w.folder / "press").exists(), 20) and wait_for(lambda: "which camera?" not in w.over(), 20) and len(titles()) == 2, titles())
    press("c", "9", "1")
    check("a number shows that one; one there is no camera for does nothing", wait_for(lambda: titles() == ["desk", "reach", "desk"], 30), titles())
    check("...a film under way is ended and kept", len([n for n in w.films() if re.fullmatch(r".*-reach(-\d)?\.mp4", n)]) == 1, w.films())
    (w.folder / "close").touch()
    out, err = p.communicate(timeout=60)
    check("closing the window ends it", p.returncode == 0 and "Traceback" not in err, (p.returncode, out, err))
    (w.folder / "close").unlink()
    (w.folder / "over").unlink()
    p = w.start("live", "desk")
    check("one that is named is shown and nothing asked", says("\\fs17") and "which camera?" not in w.over(), w.over())
    press("q")
    p.communicate(timeout=60)
    w.conf.write_text(DEFAULT_CONFIG)
    plug(w, TINY_LINE)
    (w.folder / "over").unlink()
    p = w.start("live")
    check("with one plugged in it is shown at once", says("\\fs17") and "which camera?" not in w.over(), w.over())
    press("c")
    check("...and c says there is no other", says("no other camera is there"), w.over())
    press("q")
    p.communicate(timeout=60)


def t_list_together(w: World, check: Checks) -> None:
    w.conf.write_text("".join(f"[camera c{n}]\npicture = macos\ndevice = FaceTime\ncontrol = uvc\nusb = 3564:ff02\n"
                              for n in range(4)))
    late = "import threading, my_camera\n_all = threading.Barrier(4)\n"
    backend = next((w.home / ".python.venv").rglob("libusb1.py"))
    backend.write_text(late + "from pathlib import Path\n\nclass Late(my_camera.StandInUsb):\n    asked = False\n"
                       "    def enumerate_devices(self):\n        if not hasattr(threading.current_thread(), 'met'):\n"
                       "            threading.current_thread().met = _all.wait(30)\n"
                       "        return super().enumerate_devices()\n\ndef get_backend():\n"
                       '    return Late(Path.home() / "usb.json")\n')
    r = w.run("list")
    check("all cameras are asked at once: each waits here for the others", r.rc == 0 and r.out.count("  apple.facetime  2 ") == 4, r.all())
    check("...macOS is asked for its cameras once", w.calls().count("-list_devices") == 1, w.calls())


def t_aim(w: World, check: Checks) -> None:
    w.usb_is(usb_state(-10, -10, speed=20))
    r = w.run("aim", "pan=30", "tilt=-10")
    check("aim, as the README has it", re.search(r"^  desk: pan 30 tilt -10 \[read back: 30, -10; 2\.\d s\]\n\Z", r.out,
                                                  re.MULTILINE) and r.rc == 0, r.all())
    check("...and nothing is left of the picture it opened", w.films() == [], w.films())
    w.preset("wall", Pose(28, focus=50))
    for name in ("wall", "WALL", "1"):
        check.has(f"aim at a preset, called {name}", "desk: pan 28 focus 50 (preset 1 wall) [read back: 28, 50;",
                  w.run("aim", "desk", name).all())
    check.has("outside what it reports", "[2] ERROR 022 [2]: desk: pan 200 is outside -130 to 130 [as it reports]",
              w.run("aim", "pan=200").all())
    r = w.run("aim", "nimbie", "pan=10")
    check.has("a camera with no control", "[2] ERROR 037 [2]: nimbie cannot turn - [camera nimbie] control names nothing",
              r.all())
    w.usb_is(usb_state(no_controls=1))
    check.has("an axis it does not report", "[2] ERROR 021 [2]: desk cannot pan [it reports: nothing to set]",
              w.run("aim", "pan=10").all())


def t_asleep(w: World, check: Checks) -> None:
    """2026-12-22, a Tiny 3 nobody had filmed with for a while: `aim pan=20 tilt=0` ended in "did not
    arrive: wanted pan 20, it stands at pan -81", three times, and `save there` kept that pan -81."""
    w.usb_is(usb_state(30, 0, sleeps=1))
    check.has("asleep, it says it looks elsewhere", "looks at pan -81 tilt 0", w.run("list", "desk").all())
    r = w.run("save", "there")
    check.has("save keeps where it looks once awake", "desk: preset 1 there = pan 30 tilt 0 zoom 0 focus auto", r.all())
    r = w.run("aim", "pan=20", "tilt=0")
    check.has("aim wakes it first", "[0] desk: pan 20 tilt 0 [read back: 20, 0;", r.all())
    w.usb_is(usb_state(0, 0, sleeps=1, pan_sent=30))
    r = w.run("aim", "pan=30", "tilt=0")        # 15:35 that day: "wanted pan 30, it stands at pan 0"
    check.has("what it was last sent it follows again", "[0] desk: pan 30 tilt 0 [read back: 30, 0;", r.all())
    check("nothing is left of the pictures", w.films() == [], w.films())
    w.usb_is(usb_state(-90, 0, sleeps=1, speed=2) .replace('"pan_to": -90', '"pan_to": 100'))
    check.has("one that does not come to rest is not saved", "[1] ERROR 074 [1]: desk still turns after 10 s: nothing "
              "was saved", w.run("save", "there").all())


def t_aim_words(w: World, check: Checks) -> None:
    before = w.usb.read_text()
    for args, wanted in (
            (("aim",), "051 [2]: aim: where to?"), (("aim", "pan=1", "pan=2"), "052 [2]: aim: pan=1 pan=2: each once"),
            (("aim", "wall", "pan=2"), "048 [2]: wall: no camera"), (("aim", "roll=2"), "112 [2]: desk has no roll to set - it has pan, tilt, zoom, focus, exposure"),
            (("aim", "pan=+5"), "053 [2]: pan=+5: pan takes a number"), (("aim", "pan=auto"), "053 [2]: pan=auto: pan takes a number"),
            (("aim", "focus=x"), "053 [2]: focus=x: focus takes a number or auto"),
            (("aim", "sharpness=101"), "110 [2]: sharpness takes 0 to 100"), (("aim", "size=1280x720"), "114 [2]: aim: size=1280x720: that is for a still"),
            (("still", "rotate=45"), "113 [2]: rotate=45: 0, 90, 180 or 270"), (("still", "size=4k"), "109 [2]: size=4k: it takes WIDTHxHEIGHT"),
            (("aim", "desk", "pan", "20"), "050 [2]: aim: 20: one camera and one preset at most - cameras: desk, nimbie - a value "
             "is in one word: pan=20"),
            (("aim", "pan=nan"), "053 [2]"), (("aim", "a", "b"), "050 [2]: aim: b: one camera"),
            (("aim", "hoper"), "048 [2]: hoper: no camera, and no preset of desk - cameras: desk, nimbie - presets of desk: none")):
        r = w.run(*args)
        check.has(f"{' '.join(args)} is refused", f"[2] ERROR {wanted}", r.all())
    check("...and nothing was turned", w.usb.read_text() == before)
    pose = pose_from({"pan": "-7.5", "focus": "auto"})
    check("a pose from words", pose == Pose(pan=-7.5, focus="auto") and pose_from({"focus": 3}) == Pose(focus=3), pose)


def t_save(w: World, check: Checks) -> None:
    r = w.run("save", "hopper", "view")
    check("save", r.out.endswith("\n  desk: preset 1 hopper = pan 30 tilt 0 zoom 0 focus auto\n") and r.rc == 0, r.all())
    check("the state directory it made is this user's alone", w.state.stat().st_mode & 0o777 == 0o700,
          oct(w.state.stat().st_mode))
    w.usb_is(usb_state(28, -10))
    r = w.run("save", "desk", "Hopper")
    check.has("saving over one says what it was, as the README has it", "desk: preset 1 hopper = pan 28 tilt -10 zoom 0 "
              "focus auto (was: hopper: pan 30 tilt 0 zoom 0 focus auto)", r.all())
    check.has("what was saved is where aim turns", "(preset 1 hopper) [read back: 28, -10, 0, auto;", w.run("aim", "hopper").out)
    check.has("a number alone needs no label", "desk: preset 3 = pan 28", w.run("save", "3").all())
    check.has("a new label gets the lowest free number", "desk: preset 2 wall = pan 28", w.run("save", "wall").all())
    check.has("saving over a number keeps its label", "desk: preset 1 hopper = pan 28", w.run("save", "1").all())
    check("...each is one preset", w.presets() == ["1 hopper", "2 wall", "3"], w.presets())
    check.has("a camera's name is no preset's", "[2] ERROR 059 [2]: save: NIMBIE is a camera", w.run("save", "desk", "NIMBIE").all())
    for name in ("../x", "0", "01", "a=b"):
        check.has(f"nor is {name}", f"[2] ERROR 056 [2]: save: {name}: a preset is a number from 1 on, or a label",
                  w.run("save", name).all())
    check.has("a name is needed", "[2] ERROR 055 [2]: save: a number or a label is needed", w.run("save").all())
    check.has("no empty word names one without a label", "[2] ERROR 048 [2]: : no camera, and no preset", w.run("aim", "").all())
    check.has("a camera that cannot turn has none", "[2] ERROR 057 [2]: nimbie cannot turn", w.run("save", "nimbie", "x").all())
    (w.state / "presets" / "desk" / "1.json").write_text('{"label": "", "pan": "left"}')
    check.has("a preset file that is none is named", "[1] ERROR 036 [1]: ", w.run("aim", "hopper").all())


def t_save_begins_alike(w: World, check: Checks) -> None:
    """2026-12-27 23:06: `aim obsbot dvd` had found "dvd-huellen (my-nimbie, my-plex)", and `save obsbot dvd ...` made a third
    preset, dvd, without a word."""
    w.preset("hopper", HOPPER)
    w.preset("dvd-huellen (my-nimbie, my-plex)", HOPPER, 2)
    r = w.run("save", "desk", "dvd", "all", "brightness=70")
    check.has("a label another begins with is an ERROR that says how to save over that one", "[2] ERROR 120 [2]: save: dvd: preset "
              "2 dvd-huellen (my-nimbie, my-plex) begins so: nothing was saved", flat(r.all()))
    check.has("...that is, by its number", "save over it by its number, 2, or take another label", flat(r.all()))
    check("...and makes none", w.presets() == ["1 hopper", "2 dvd-huellen (my-nimbie, my-plex)"], w.presets())
    check("by its number it is saved over, and keeps its label", w.run("save", "desk", "2", "all", "brightness=70").rc == 0
          and w.presets() == ["1 hopper", "2 dvd-huellen (my-nimbie, my-plex)"], w.presets())
    check("a longer label than one that is there is a new preset", w.run("save", "desk", "hopper2", "view").rc == 0
          and w.presets()[-1] == "3 hopper2", w.presets())


def t_presets_hold(w: World, check: Checks) -> None:
    """2026-12-27: "please introduce named settings presets ... and call the one for the osbot "dvd-huellen (my-nimbie,
    my-plex)"", and: "to ONLY be able to move the camera without touching the other settings"."""
    sleeves = "dvd-huellen (my-nimbie, my-plex)"
    def usb() -> list[float | None]:
        """Its sharpness, contrast, backlight and tilt."""
        return [w.looks().get(key) for key in ("picture 8", "picture 3", "picture 1", "tilt")]
    r = w.run("save", "desk", sleeves, "all", "size=3840x2160", "focus=28", "sharpness=75", "contrast=25", "backlight=0")
    check("all of it, some as given", r.rc == 0 and f"desk: preset 1 {sleeves} = pan 30 tilt 0 zoom 0 focus 28; exposure auto, white balance auto, "
          "backlight 0, brightness 50, contrast 25, saturation 50, hue 50, sharpness 75, flicker off; 3840x2160 at 30 fps" in flat(r.out), r.all())
    check("...the camera itself stays as it is", usb() == [None, None, None, 0] and "8" not in w.looks(), w.looks())
    check("...and what it is saved from came in that size: it can do that", "-video_size 3840x2160" in w.calls(), w.calls())
    check.has("list shows what it holds", f"presets 1 {sleeves}: pan 30 tilt 0 zoom 0 focus 28; exposure auto", flat(w.run("list", "desk").out))
    w.usb_is(usb_state(5, -20))
    w.run("save", "hopper", "pan", "tilt")
    check("only two of all there is: it holds those", json.loads((w.state / "presets" / "desk" / "2.json").read_text()) == {"label": "hopper", "pan": 5, "tilt": -20})
    (w.folder / "calls").unlink()
    r = w.run("still", "DVD")
    check("a still by the beginning of its label: turned, set, and in its size", r.rc == 0 and "-video_size 3840x2160" in w.calls() and re.search(
        r"desk: backlight 9 -> 0, contrast 50 -> 25, sharpness 50 -> 75 \(preset 1 dvd-huellen \(my-nimbie, my-plex\)\) \[read back\]", flat(r.out)), (r.all(), w.calls()))
    check("...as the camera has it", usb()[:3] == [75, 25, 0] and (w.looks().get("8"), w.looks().get("6")) == (0, 28), w.looks())
    check.has("a second time nothing changes", "desk: its picture was set so already (preset 1", w.run("still", "1").out)
    r = w.run("aim", "hopper")
    check("the other one turns it and touches nothing else", r.rc == 0 and usb()[:3] == [75, 25, 0] and abs((usb()[3] or 0) + 20) <= 1 and "set so" not in r.out
          and w.looks().get("8") == 0, (r.all(), w.looks()))
    r = w.run("save", "hopper")
    check("saved over, it holds what it did", "desk: preset 2 hopper = pan 5 tilt -20 (was: hopper: pan 5 tilt -20)" in flat(r.out), r.all())
    w.run("save", "light", "exposure", "white-balance", "flicker=50-Hz")
    check("one that turns nothing", json.loads((w.state / "presets" / "desk" / "3.json").read_text()) == {
        "label": "light", "settings": {"exposure": "auto", "white balance": "auto", "flicker": "50 Hz"}})
    r = w.run("aim", "light")
    check("...sets a word, too, and does not turn", r.rc == 0 and "flicker off -> 50 Hz (preset 3 light)" in r.out and "pan" not in r.out and w.looks().get("picture 5") == 1, r.all())
    check.has("a size is for a picture", "desk: its size, 3840x2160, is for the still, film or live picture that names the preset", flat(w.run("aim", "1").out))
    for words, wanted in ((("colour",), "ERROR 108 [2]: save: colour: nothing a preset holds - all, view, picture, or one or more of pan, tilt, zoom, focus, exposure, white-balance"),
                          (("gain",), "ERROR 108 [2]: save: gain: gain: once exposure is by hand"), (("size=4k",), "ERROR 109 [2]: size=4k: it takes WIDTHxHEIGHT"),
                          (("sharpness=101",), "ERROR 110 [2]: sharpness takes 0 to 100"), (("focus=soft",), "ERROR 053 [2]: focus=soft: focus takes a number"),
                          (("sharpness=auto",), "ERROR 110 [2]: sharpness takes 0 to 100"), (("sharpness=",), "ERROR 108 [2]: save: sharpness=: nothing a preset holds")):
        check.has(f"save x {' '.join(words)}", wanted, flat(w.run("save", "x", *words).err))
    w.run("save", "dvd-other", "view")
    check.has("a beginning two have", "ERROR 111 [2]: dvd: 2 presets of desk begin so", w.run("aim", "dvd").err)
    file = w.state / "presets" / "desk" / "3.json"
    file.write_text('{"label": "light", "settings": {"sharpness": 70, "glow": 3}}')
    check.has("what the camera has not is said, the rest is set", "WARNING: desk: not all is as preset 3 light has it: glow is not there, not 3", flat(w.run("aim", "light").err))
    check("...set", usb()[0] == 70, w.looks())


def t_live_preset_size(w: World, check: Checks) -> None:
    """A preset with a size of its own, by its key in `live`: the camera is opened anew, and brought to it."""
    ends_films(w)
    w.run("save", "sleeves", "all", "size=3840x2160", "sharpness=75")
    w.run("save", "hopper", "view")
    (w.folder / "calls").unlink()
    p = w.start("live", "desk")
    def press(key: str) -> None:
        wait_for(lambda: not (w.folder / "press").exists(), 20)
        write_atomic(w.folder / "press", key, 0o644)
    wait_for(lambda: "sharpness" in w.over(), 20)
    press("1")
    check("it comes in its size", wait_for(lambda: w.calls().count("-video_size 3840x2160") == 1, 20), w.calls())
    check("...and as it was set", wait_for(lambda: w.looks().get("picture 8") == 75, 20), w.looks())
    check("\"please also display the shortname like 4k there\"", wait_for(lambda: re.search(r"an7\\pos\(14,14\)[^}]*\}4K (3840x2160|2160x3840)@30", w.over()) is not None, 20), w.over())
    press("2")
    press("h")
    check("h says which there are", wait_for(lambda: all(line in w.over() for line in ("}preset sleeves sets: ", "}preset hopper sets: ")), 20), w.over())
    press("h")
    press(" ".join(("s", "3", *"big", "ENTER", *"size=1280x720", "ENTER")))
    check("single ones by name, as on the command line; a size is shown at once", wait_for(lambda: w.calls().count("-video_size 1280x720") == 1, 30)
          and json.loads((w.state / "presets" / "desk" / "3.json").read_text()) == {"label": "big", "size": "1280x720 30"}, (w.over(), w.calls()))
    wait_for(lambda: "sharpness" in w.over(), 20)
    press("q")
    out, err = p.communicate(timeout=60)
    check("one without a size leaves that alone", p.returncode == 0 and not err and w.calls().count("-video_size") == 3 and "(preset 2 hopper)" in flat(out), (out, err, w.calls()))


def live_sizes(w: World, *words: str, keys: Sequence[str] = ()) -> tuple[list[str], str]:
    """The size of each picture `live` WORDS opened until q, with KEYS pressed that open it anew, and what it said."""
    def press(some: str) -> None:
        wait_for(lambda: not (w.folder / "press").exists(), 20)
        write_atomic(w.folder / "press", some, 0o644)
    for file in ("over", "calls"):
        (w.folder / file).unlink(missing_ok=True)
    p = w.start("live", *words)
    wait_for(lambda: "sharpness" in w.over(), 20)
    if keys:
        press(" ".join(keys))
        wait_for(lambda: w.calls().count("-video_size") == 2, 20)
    press("q")
    out, err = p.communicate(timeout=60)
    return [f"{size}@{rate}" for rate, size in re.findall(r"-framerate (\d+) -video_size (\d+x\d+)", w.calls())], out + err


def t_live_as_left(w: World, check: Checks) -> None:
    """2026-12-29, with pictures of its window: "1. my-camera live 2. 2 3. q + restart as my-camera live": the preset's 4K was
    gone after that, all else of it was still there."""
    w.preset("hopper", Pose(0, -30), 1)
    write_atomic(w.state / "presets" / "desk" / "2.json", json.dumps({"label": "dvd-huellen", "pan": 4, "tilt": -20, "size": "3840x2160 30"}), 0o600)
    came, said = live_sizes(w, "desk", keys=["2"])
    check("the preset opens it anew", came[1:] == ["3840x2160@30"] and came[0] != came[1], (came, said))
    came, said = live_sizes(w, "desk")
    check("after q the next live is in the size it was left in", came == ["3840x2160@30"], (came, said))
    check.has("...and says so", "desk: in 3840x2160@30, as it was left; the key S chooses another size", flat(said))
    came, said = live_sizes(w, "desk", "hopper")
    check("a preset without a size leaves that alone", came == ["3840x2160@30"], (came, said))
    (w.folder / "calls").unlink()
    r = w.run("still", "desk")
    check("a still goes by the config", r.rc == 0 and "-video_size" in w.calls() and "3840x2160" not in w.calls(), (r.all(), w.calls()))


def t_live_left_at_60(w: World, check: Checks) -> None:
    """What `live` keeps of the size, and when it does not."""
    kept = w.state / "windows" / "desk.size"
    kept.parent.mkdir(parents=True)
    write_atomic(kept, "5000x4000 30\n", 0o600)
    usual, said = live_sizes(w, "desk")
    check("a size the camera does not have, no longer or not at this plug, is not asked of it", len(usual) == 1 and usual != ["5000x4000@30"] and "WARNING" not in said, (usual, said))
    check("in the config's size nothing is kept: a new one there counts at once", not kept.exists())
    came, said = live_sizes(w, "desk", "size=1280x720@60")
    check("a size named goes before all, and is then the one it was left in", came == ["1280x720@60"] and "as it was left" not in said
          and kept.read_text() == "1280x720 60\n", (came, said))
    came, said = live_sizes(w, "desk", keys=[":", *"size=3840x2160", "ENTER"])
    check("from 60 pictures a second to a size that has 30: those", came == ["1280x720@60", "3840x2160@30"] and "WARNING" not in said, (came, said))


def t_sizes_and_values(w: World, check: Checks) -> None:
    """2026-12-27: "the resolution is also chosable in live and on CLI right ? ALL needs to be possible in live and on CLI
    please and make [live] optional. just my-camera osbot suffices"."""
    from control_uvc import modes as modes_in
    ends_films(w)
    def press(*keys: str) -> None:
        wait_for(lambda: not (w.folder / "press").exists(), 20)
        write_atomic(w.folder / "press", " ".join(keys), 0o644)
    def says(words: str) -> bool:
        return wait_for(lambda: words in w.over(), 20)
    def opened() -> list[str]:
        """The size and the rate of each picture that was opened."""
        return [f"{size}@{rate}" for rate, size in re.findall(r"-framerate (\d+) -video_size (\d+x\d+)", w.calls())]
    w.preset("hopper", Pose(20, -10))
    r = w.run("still", "desk", "hopper", "size=3840x2160", "sharpness=75", "pan=12", "flicker=50-Hz")
    check("a still in another size, a preset and some values that go before it", r.rc == 0 and opened() == ["3840x2160@30"] and w.looks().get("picture 8") == 75
          and "desk: pan 12 tilt -10 (preset 1 hopper)" in r.out and w.looks().get("picture 5") == 1, (r.all(), w.calls(), w.looks()))
    r = w.run("film", "desk", "size=1280x720@60", "rotate=180", "--seconds", "1")
    check("a film with so many pictures a second, and turned otherwise than in the config", r.rc == 0 and opened()[1:] == ["1280x720@60"] and "-vf hflip,vflip" in w.calls(), (r.all(), w.calls()))
    r = w.run("aim", "exposure=50", "gain=30", "white-balance=default")
    check("aim sets what is not a direction, too; a gain once the exposure is by hand", r.rc == 0 and "exposure auto -> 50, gain 19 -> 30 [read back]" in flat(r.out)
          and "WARNING" not in r.err and w.looks().get("picture 4") == 30, (r.all(), w.looks()))
    r = w.run("aim", "exposure=48")
    check.has("a value the camera makes another one of is said", "WARNING: desk: not all is as asked: exposure 42, not 48", flat(r.err))
    (w.folder / "calls").unlink()
    p = w.start("desk", "size=1280x720")
    check("the camera alone, without `live`: its picture, in the size asked for", says("\\fs17") and opened() == ["1280x720@30"], (w.over(), w.calls()))
    press("S")
    check("S shows the sizes the camera has, this one marked", says("which size? 1 to 7, or ") and all(words in w.over() for words in (
        "}4K 2160x3840 30 fps", "}1080p 1080x1920 60 fps", "}360p 360x640 30 fps")) and "obsbot" not in w.over(), w.over())
    press("1")
    check("its number shows it in that", wait_for(lambda: opened() == ["1280x720@30", "3840x2160@30"], 30) and says("\\fs17"), w.calls())
    press("S", "S")
    check("S again stays", wait_for(lambda: not (w.folder / "press").exists(), 20) and wait_for(lambda: "which size?" not in w.over(), 20) and len(opened()) == 2, w.over())
    press(":", *"contrast=60", "SPACE", *"tilt=-20", "ENTER")
    check(": takes what the command line takes", wait_for(lambda: w.looks().get("picture 3") == 60 and abs(w.looks()["tilt"] + 20) <= 1, 30), (w.looks(), w.over()))
    press(":", *"hopper", "SPACE", *"size=640x480@30", "ENTER")
    check("...a preset and a size: opened anew, then turned", wait_for(lambda: opened()[2:] == ["640x480@30"], 30) and wait_for(
        lambda: abs(w.looks()["tilt"] + 10) <= 1 and abs(w.looks()["pan"] - 20) <= 1, 30), (w.looks(), w.calls()))
    says("\\fs17")
    press(":", *"glow=3", "ENTER")
    check("...what is wrong is said", says("desk has no glow to set"), w.over())
    press("q")
    out, err = p.communicate(timeout=60)
    check("...and nothing else went wrong", p.returncode == 0 and err.count("WARNING") == 1 and "ERROR" not in err, (out, err))
    check("each frame descriptor of the recording was read", modes_in(TINY3) == ["3840x2160 30", "1920x1440 30", "1920x1080 60", "1280x960 30", "1280x720 60", "640x480 30", "640x360 30"], modes_in(TINY3))
    w.conf.write_text("[camera mac]\npicture = macos\ndevice = FaceTime\n")
    (w.folder / "over").unlink()
    p = w.start("mac")
    says("help")
    press("S")
    check("a camera that does not say its sizes: how to type one", says("it does not say its sizes: type one, as : and size=1920x1080"), w.over())
    press("B")
    press("q")
    check("...nor has settings to try", p.communicate(timeout=60)[1] == "" and p.returncode == 0)


def t_reset(w: World, check: Checks) -> None:
    """2026-12-29: "please add a R(eset) to default settings", and of the keys h shows, with the presets' line cut off at the
    window's edge: "where are the presets of settings ?"."""
    w.usb_is(usb_state(20, -30))
    stand = ("zoom=40", "focus=28", "exposure=50", "gain=30", "white-balance=5000", "contrast=25", "sharpness=75", "flicker=50-Hz")
    def at_defaults(contrast: int = 50) -> bool:
        now = w.looks()
        return [now.get(key) for key in ("11", "8", "2", "picture 3", "picture 8", "picture 5")] == [0, 1, 2, contrast, 50, 3] and now.get("picture 11") != 0
    set_so = w.run("aim", *stand)
    check("all is set by hand", set_so.rc == 0 and not at_defaults(), (set_so.all(), w.looks()))
    r = w.run("aim", "settings=default", "contrast=60")
    check("settings=default brings all to the defaults, what else is named goes on from there", r.rc == 0 and at_defaults(60), (r.all(), w.looks()))
    check("...it says what each was", "contrast 25 -> 50" in flat(r.out) and "zoom 40 -> 0" in flat(r.out) and "exposure 50 -> auto" in flat(r.out), r.out)
    check("...a gain the camera then sets itself is no warning", "WARNING" not in r.err and "gain" not in r.out, r.all())
    check("...and the camera is not turned", (w.looks()["pan"], w.looks()["tilt"]) == (20, -30), w.looks())
    r = w.run("aim", "settings=5")
    check.has("another value than default is refused", "ERROR 121", r.err)
    w.run("aim", *stand)
    w.preset("dvd-huellen (my-nimbie, my-plex)", Pose(4, -20, 0, 28), 2)
    w.preset("hopper", Pose(0, -30), 1)
    p = w.start("desk")
    def says(words: str) -> bool:
        return wait_for(lambda: words in w.over(), 20)
    def press(*keys: str) -> None:
        wait_for(lambda: not (w.folder / "press").exists(), 20)
        write_atomic(w.folder / "press", " ".join(keys), 0o644)
    says("\\fs17")
    press("h")
    check("h has a line for each preset, with what it sets", says("}preset dvd-huellen (my-nimbie, my-plex) sets: view") and "}preset hopper sets: pan, tilt" in w.over(), w.over())
    wide = [(round(float(size) * 0.41 * len(words)), words) for size, words in re.findall(r"an7[^}]*\\fs([\d.]+)[^}]*\}(.+)", w.over())]
    check("...a long one is in smaller letters: none is wider than its place, a letter being 0.41 of its height as the user's window drew it",
          len(wide) > 25 and max(wide)[0] <= 426, wide)
    check("...R among them", "}reset: every setting to its default" in w.over(), w.over())
    press("R")
    check("R does the same as settings=default", says("settings back to their defaults") and wait_for(at_defaults, 20), (w.looks(), w.over()))
    check("...then has nothing to do", says("reset: every setting to its default (active once one is changed)"), w.over())
    press("q")
    out, err = p.communicate(timeout=60)
    check("...and nothing went wrong", p.returncode == 0 and not err and "contrast 25 -> 50" in flat(out), (out, err))


def t_live_better(w: World, check: Checks) -> None:
    """B in `live` is `quality --try-settings`, and offers to set what that found."""
    plug(w, TINY_LINE)
    ends_films(w)
    p = w.start("desk")
    def press(key: str) -> None:
        wait_for(lambda: not (w.folder / "press").exists(), 20)
        write_atomic(w.folder / "press", key, 0o644)
    wait_for(lambda: "sharpness" in w.over(), 20)
    press("B")
    check("the picture comes back with what is better, and asks", wait_for(lambda: "better: focus 2" in w.over() and "Set that? y, n:" in w.over(), 60), w.over())
    check("...nothing is set yet", w.looks().get("8") == 1 and w.looks().get("picture 8") == 50, w.looks())
    press("y")
    check("y sets it", wait_for(lambda: w.looks().get("8") == 0 and w.looks().get("picture 8") == 100 and w.looks().get("picture 3") == 75, 30), w.looks())
    press("q")
    out, err = p.communicate(timeout=60)
    check("...and nothing went wrong", p.returncode == 0 and err == "", (out, err))


def t_save_again(w: World, check: Checks) -> None:
    """2026-12-22 18:02, a Tiny 3 sent to tilt -59: it said -58, and `save` kept that; turned there it said
    -57. Each aim and save moved the preset another degree."""
    w.usb_is(usb_state(-3, -58))
    w.run("save", "hopper", "view")
    w.usb_is(usb_state(-3, -57))                # aim hopper: it stops 1 degree off
    check.has("a view that is the preset's still leaves its numbers", "desk: preset 1 hopper = pan -3 tilt -58 zoom 0 "
              "focus auto (was: hopper: pan -3 tilt -58 ", w.run("save", "hopper").all())
    w.usb_is(usb_state(20, -57))
    check.has("an axis turned away is saved anew, the other stays", "desk: preset 1 hopper = pan 20 tilt -58 ",
              w.run("save", "hopper").all())
    (w.state / "presets" / "desk" / "1.json").write_text("")
    check.has("a preset file that holds none: what to do about it", "1.json is no preset: ", (r := w.run("save", "hopper")).err)
    check.has("...that can work", "correct it, or remove it and save the view again", flat(r.err))


def t_save_past_its_range(w: World, check: Checks) -> None:
    """2026-12-23, a Tiny 3 above a DVD loader, its USB cable in the way of any other place: it looked at tilt
    -93, past the -90 it reports, and v0.4 refused to save that."""
    w.usb_is(usb_state(0, -93))
    check.has("a view past what the camera reports is saved as it is", "desk: preset 1 hopper = pan 0 tilt -93 zoom 0 focus auto", w.run("save", "hopper", "view").all())
    w.usb_is(usb_state(20, 0, speed=60))
    r = w.run("aim", "hopper")
    check("turned away, it is found again", r.rc == 0 and re.search(
        r"\(preset 1 hopper\) \[read back: -?[01], -9[234], 0, auto;", flat(r.out)), r.all())
    r = w.run("still", "1")
    check("...by a still too, which leaves the camera where it is", r.rc == 0 and "0.0 s]" in r.out, r.all())


def t_wrong_use(w: World, check: Checks) -> None:
    for args, wanted in (
            (("film",), "009 [2]: film: how long? --seconds N, or -- <command>\n"), ((), "115 [2]: which command, or which camera to see live?"),
            (("film", "--seconds", "2", "--", "true"), "009 [2]: film: how long? --seconds N, or -- <command>, not both"),
            (("film", "--"), "009 [2]"), (("film", "--seconds", "0"), "067 [2]: film: --seconds 0: whole seconds"),
            (("film", "--seconds"), "067 [2]"), (("still", "--seconds", "2"), "066 [2]: still takes no --seconds"),
            (("aim", "x", "--", "true"), "066 [2]: aim takes no --"), (("turn",), "065 [2]: turn: no such command, and no camera"),
            (("--still",), "063 [2]: --still: no such option; you mean: my-camera still"),
            (("still", "--fast"), "064 [2]: --fast: no such option"), (("list", "--config"), "062 [2]"),
            (("-D", "/none/log", "list"), "073 [2]: -D: cannot write /none/log"),
            (("still", "a", "b"), "050 [2]: still: b: one camera and one preset"),
            (("live", "a", "b"), "050 [2]: live: b: one camera and one preset"), (("diag", "x"), "068 [2]")):
        check.has(f"{' '.join(args) or 'no command'} is refused", f"[2] ERROR {wanted}", w.run(*args).all())
    unplug_nimbie(w)
    r = w.run("still", "nimbie")
    check.has("a camera that is not there, as the README has it", 'ERROR 012 [1]: nimbie: no camera whose name starts with '
              '"USB Camera VID" - macOS lists: FaceTime HD Camera, OBSBOT Tiny 3 StreamCamera - plugged in? -- else name it '
              "in [camera nimbie] device", r.all())
    check.has("a command that is not there is not filmed", "[127] ERROR 043 [127]: film: there is no command no-such",
              w.run("film", "desk", "--", "no-such").all())
    check("...and no camera was opened for any of this", " -i USB" not in w.calls() and "open" not in w.calls(), w.calls())
    w.conf.write_text(DEFAULT_CONFIG.replace("default = desk", "") + NIMBIE)
    check.has("two cameras and no default", "[2] ERROR 047 [2]: which camera? - cameras: desk, nimbie", w.run("still").all())
    check.has("...a word that is none of them is named", "ERROR 047 [2]: dsk: no camera, and there is no default one whose preset "
              "it could be - cameras: desk, nimbie", w.run("still", "dsk").all())


def t_command_does_not_start(w: World, check: Checks) -> None:
    w.program("no-shebang", "")
    (w.bin / "no-shebang").write_bytes(b"\0")
    r = w.run("film", "nimbie", "--", "no-shebang")
    check.has("a command the system cannot start", "[127]", r.all())
    check.has("...is an error", "ERROR 046 [127]: film: cannot start no-shebang: Exec format error", r.err)
    check("...and its film goes", w.films() == [], w.films())


# ---- the tool itself -----------------------------------------------------------------------------

def t_verbosity(w: World, check: Checks) -> None:
    plain, more = w.run("list"), w.run("-V", "list")
    check("-V shows all the plain run does, and more", all(
        any(flat(line) in flat(its) for its in more.out.splitlines()) for line in plain.out.splitlines()) and len(more.out) > len(plain.out), (plain.out, more.out))
    for args in (("list", "-Q"), ("-Q", "still", "nimbie")):
        check(f"{' '.join(args)} shows nothing but errors", w.run(*args).all() == "[0] ")
    check.has("...errors it shows", "ERROR 037", w.run("-Q", "aim", "nimbie", "pan=1").err)
    log = w.folder / "log.txt"
    r = w.run("-D", os.fspath(log), "still", "nimbie")
    check.has("-D shows each command run, and why", ">>> " + os.fspath(w.bin / "open") + " -n -W ", r.err)
    check.has("...and why", "> macOS gives the camera to an app that `open` started, never to a shell", r.err)
    text = log.read_text()
    check("...its log has it all, with the time", re.search(r"(?m)^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3}  >>> ", text)
          and "nimbie.jpg" in text, text)
    long = [line for line in (more.out + r.out + r.err).splitlines() if len(line) > WIDTH and " " in line.strip()[:WIDTH]]
    check("wrapped() breaks at spaces", wrapped("  - " + "word " * 30).splitlines()[1].startswith("    word"), long)


def t_help(w: World, check: Checks) -> None:
    r = w.run("-h")
    check("-h is the usage", r.out == USAGE and r.rc == 0, r.all())
    w.conf.unlink()
    check("...without a config too", w.run("list", "--help").out == USAGE)
    r = w.run("--create-config")
    check("--create-config prints the default config", r.out == DEFAULT_CONFIG and r.rc == 0, r.all())
    file = w.folder / "new.conf"
    check.has("...or writes it", f"wrote {file}", w.run("--create-config", os.fspath(file)).out)
    check("...as printed", file.read_text() == DEFAULT_CONFIG)
    check.has("...never over a file that is there", "[2] ERROR 060 [2]:", w.run(f"--create-config={file}").all())
    r = w.run("--config", os.fspath(file), "list")
    check.has("...and it works as it is", "desk * obsbot.tiny-3 2 1080x1920 30 fps", r.all())


def t_version(w: World, check: Checks) -> None:
    folder = w.folder / "tool"
    folder.mkdir()
    for file in (Path(_launcher), *modules()):
        shutil.copy(file, folder)
    def version(launcher: Path) -> str:
        return subprocess.run([launcher, "--version"], env={**os.environ, "HOME": os.fspath(w.home)}, capture_output=True,
                              text=True, check=False).stdout
    copy = folder / SCRIPT_NAME
    first = version(copy)
    check("--version names version and build", re.fullmatch(
        rf"my-camera {re.escape(SCRIPT_VERSION)} \((commit \w+, build [0-9a-f]{{12}}|build [0-9a-f]{{12}}, unstamped)\)\n",
        first), first)
    with (folder / "control_uvc.py").open("a") as f:
        f.write("# changed\n")
    check("a changed module is another build", version(copy) != first)
    (w.folder / "bin2").mkdir()
    (w.folder / "lib").mkdir()
    copy.rename(w.folder / "bin2" / SCRIPT_NAME)
    folder.rename(w.folder / "lib" / SCRIPT_NAME)
    (w.folder / "link").symlink_to(w.folder / "bin2" / SCRIPT_NAME)
    check("installed as bin/ and lib/, and through a link, it runs", version(w.folder / "link").startswith("my-camera "))


def t_venv(w: World, check: Checks) -> None:
    venv = w.home / ".python.venv" / SCRIPT_NAME
    planted = w.folder / "planted"
    venv.rename(planted)
    # stands for python where it makes the environment, and for that one's pip
    w.program("python", f'case " $* " in\n*" -m venv --clear "*) mkdir -p "$4" && cp -R {shlex.quote(os.fspath(planted))}/ "$4"\n'
                        f'\trm "$4/installed" "$4/bin/python"\n\tln -s "$0" "$4/bin/python" ;;\n'
                        '*" -m pip install "*) [ ! -e "$S/offline" ] || { echo "no route to pypi" >&2; exit 1; }\n'
                        '\tln -sf "$PYTHON" "$0" ;;\n*) exit 9 ;;\nesac\n')
    w.launcher.write_text(w.launcher.read_text().replace(
        "my_camera.entry", f"\nif sys.prefix != {os.fspath(venv)!r}:\n"
                           f"    sys.executable = {os.fspath(w.bin / 'python')!r}\nmy_camera.entry"))
    check("what needs no camera makes no environment", w.run("--version").err == "" and not venv.exists())
    (w.folder / "offline").touch()
    r = w.run("list")
    check.has("no way to the packages is an error, with pip's reason", "[1]", r.all())
    check.has("...with pip's reason", "ERROR 035 [1]: cannot set up", r.err)
    check.has("...from pip", "- no route to pypi", r.err)
    (w.folder / "offline").unlink()
    r = w.run("list")
    check.has("the next run does it over, and says so once", f"setting up {venv}, once (pyusb: some camera of the config "
              "needs it)", r.err)
    check("...then does what it was called for", r.rc == 0 and "desk *" in r.out, r.all())
    r = w.run("list")
    check("the run after that says nothing of it", r.err == "" and "desk *" in r.out, r.all())
    w.conf.write_text("[camera x]\npicture = macos\ndevice = FaceTime\n")
    venv.rename(w.folder / "gone")
    check("cameras that need no package need no environment", w.run("list").err == "" and not venv.exists())


def t_completion(w: World, check: Checks) -> None:
    file, zshrc = w.home / ".zsh" / "completions" / "_my-camera", w.home / ".zshrc"
    zshrc.write_text("plugins=(git)\nsource $ZSH/oh-my-zsh.sh\n")
    dump = w.home / ".zcompdump-x"
    dump.touch()
    w.run("--version")
    check("a run installs the completion, for all to read", file.read_text() == ZSH_COMPLETION
          and file.stat().st_mode & 0o777 == 0o644, oct(file.stat().st_mode))
    check("...drops zsh's old list of them", not dump.exists())
    text = zshrc.read_text()
    check("...and names its directory before oh-my-zsh is read", text.index("fpath=(~/.zsh") < text.index("source $ZSH"), text)
    dump.touch()
    w.run("--version")
    check("a second run changes nothing", zshrc.read_text() == text and dump.exists())
    zshrc.write_text("export X=1\n")
    w.run("--version")
    check("the line is looked for on every run", "autoload -Uz compinit && compinit" in zshrc.read_text(), zshrc.read_text())
    r = subprocess.run(["/bin/zsh", "-n", os.fspath(file)], capture_output=True, text=True, check=False)
    check("zsh reads it", r.returncode == 0, r.stderr)


def t_completion_words(w: World, check: Checks) -> None:
    w.preset("hopper", HOPPER)
    w.preset("", HOPPER, 2)
    def offers(*words: str) -> list[str]:
        return [line.partition(":")[0] for line in w.run("diag", "complete", *words).out.splitlines()]
    check("the cameras, then the commands", offers()[:len(VERBS) + 2] == ["desk", "nimbie", *VERBS], offers())
    others = ["exposure=", "gain=", "white-balance=", "backlight=", "brightness=", "contrast=", "saturation=", "hue=", "sharpness=", "flicker="]
    back = "settings=default"
    axes = ["pan=", "tilt=", "zoom=", "focus="]
    both = ["desk", "nimbie", "obsbot.tiny-3", "logitech.0991"]
    for words, wanted in ((("still",), [*both, "hopper", "2", *axes, *others, "size=", "rotate=", back]), (("still", "nimbie"), []),
                          (("-V", "film", "desk"), ["hopper", "2", *axes, *others, "size=", "rotate=", back, "--seconds", "--slow-mo", "--"]), (("list",), both),
                          (("aim", "desk"), ["hopper", "2", *axes, *others, back]),
                          (("aim", "pan=3"), [*axes[1:], *others, back]), (("desk", "2", "size=640x480"), [*axes, *others, "rotate=", back, "--slow-mo"]), (("save", "desk"), ["hopper", "2"]), (("quality",), [*both, "--try-settings", "--sample", "--samples"]),
                          (("quality", "desk"), ["nimbie", "--try-settings", "--sample", "--samples"])):
        check(f"after {' '.join(words)}", offers(*words) == wanted, offers(*words))
    check("no camera is asked for it: macOS says which there are", set(w.calls().splitlines()) == {"ffmpeg -hide_banner -f avfoundation -list_devices true -i "}, w.calls())
    held = offers("save", "desk", "hopper")
    check("after save and a preset, what it can hold", held[:7] == ["all", "view", "picture", "pan", "tilt", "zoom", "focus"] and {
        "white-balance", "sharpness", "size"} < set(held), held)
    w.conf.unlink()
    r = w.run("diag", "complete")
    check("without a config the commands alone, and no error", r.err == "" and offers()[:1] == ["list"], r.all())
    listed = {line.partition(":")[0] for line in complete(None, ())}
    check("every command and option of the usage is offered", all(
        name in listed for name in re.findall(r"(?m)^  ([a-z]+) |(?<=[ \[])(--?[A-Za-z-]+)(?=[ \]\n])", USAGE)
        for name in name if name and name not in ("--seconds", "--slow-mo", "--try-settings", "--sample", "--samples", "--")), listed)


ON_TAB: Final = r"""
zmodload zsh/zpty
until_seen() {                          # reads what the shell shows until it holds $1, 20 s at most
    local piece
    for _ in {1..200}; do
        while zpty -r -t z piece; do seen+=$piece; done
        [[ $seen == *$1* ]] && return
        sleep 0.1
    done
}
zpty -b z 'zsh -f -i'
zpty -w z "PATH=\$OWN_PATH; fpath=(~/.zsh/completions \$fpath); autoload -Uz compinit; compinit -u -d ~/dump"
zpty -w z "line() { print -r -- \"<\$BUFFER>\" }; zle -N line; bindkey '^T' line; print READY\$((1 + 1))"
until_seen READY2
for typed wanted in 'my-camera ' 'one picture' 'my-camera still d' '<my-camera still desk >' \
    'my-camera film desk --se' '<my-camera film desk --seconds >'; do
    seen=
    zpty -w -n z "$typed"$'\t'${${wanted:#<*}:+$'\t'}$'\x14'     # ^T: the line as it now is, which zsh redraws in bits
    until_seen $wanted
    print -r -- "[$typed] ${${(M)seen:#*$wanted*}:+offers $wanted}"
    zpty -w -n z $'\x15'
done
zpty -d z
"""


def t_completion_on_tab(w: World, check: Checks) -> None:
    w.program(SCRIPT_NAME, 'exec "$PYTHON" -I -S "$S/launcher" "$@"\n')
    w.run("--version")
    env = w.env()
    env |= {"TERM": "dumb", "OWN_PATH": env["PATH"]}       # /etc/zshenv may put an installed my-camera in front
    p = subprocess.run(["/bin/zsh", "-f", "-c", ON_TAB], env=env, capture_output=True, text=True,
                       stdin=subprocess.DEVNULL, check=False)
    check("Tab in a real zsh offers commands, cameras and options", p.stdout.splitlines() == [
        "[my-camera ] offers one picture", "[my-camera still d] offers <my-camera still desk >",
        "[my-camera film desk --se] offers <my-camera film desk --seconds >"], p.stdout + p.stderr)


def t_unexpected(w: World, check: Checks) -> None:
    presets = w.state / "presets" / "desk"
    presets.mkdir(parents=True)
    presets.chmod(0)
    logs = w.folder / "log" / user()
    logs.mkdir(parents=True)
    r = w.run("still", "hopper")
    presets.chmod(0o700)
    check("a failure nobody expected: 70, and one ERROR", r.rc == 70 and r.err.count("ERROR") == 1, r.all())
    check.has("...what it was", "ERROR 069 [70]: unexpected, before anything was done: PermissionError:", r.err)
    check.has("...where its trace is", f"- the trace: {logs}/my-camera.trace", r.err)
    check("...which is not on the screen", "Traceback" not in r.all() and "Traceback" in (logs / "my-camera.trace").read_text())
    reader, writer = os.pipe()
    os.close(reader)
    p = subprocess.run([sys.executable, "-I", "-S", w.launcher, "list"], env=w.env(), stdout=writer, stderr=subprocess.PIPE,
                       text=True, check=False)
    os.close(writer)
    check("a reader that has enough (| head) is no failure to report", p.stderr == "" and p.returncode == 141,
          (p.returncode, p.stderr))


def t_run_tests_all_reported(w: World, check: Checks) -> None:
    """2026-12-23 02:20, ada: "1 of 67 never reported": `live fails` ended while `keys` had put another stdout in place,
    and its line went there."""
    (w.folder / "two.py").write_text("""\
import contextlib, io, sys, threading, time
import my_camera
hidden = threading.Event()
def x_hides(w, check):
    with contextlib.redirect_stdout(io.StringIO()):
        hidden.set()
        time.sleep(1)
    check("", True)
def x_ends(w, check):
    check("", hidden.wait(30))
my_camera.TESTS = x_hides, x_ends
sys.exit(my_camera.run_selected(my_camera.TESTS))
""")
    r = subprocess.run([sys.executable, "-S", w.folder / "two.py"], env={**w.env(), "PYTHONPATH": os.fspath(HERE), "TESTS_JOBS": "2"},
                       capture_output=True, text=True, timeout=120)
    check("a test that ends while another has stdout redirected is reported", r.stdout.split("\n") == [
        "1..2", "ok 2 - ends", "ok 1 - hides", "# 2 checks passed, 0 failed -- 2 test(s)", ""], (r.stdout, r.stderr))


def t_run_tests(w: World, check: Checks) -> None:
    r = w.run("--run-tests", "--list")
    check("--run-tests --list: the run list, by title and function", r.out == "".join(
        f"{title(t)}\tt_{t.__name__[2:]}\n" for t in TESTS) and r.rc == 0, r.all())
    names = w.folder / "titles"
    names.write_text("the suite: codes\npose text\n")
    r = w.run("--run-tests", "--titles", os.fspath(names))
    check("--titles runs what its file lists, in TAP", sorted(re.findall(r"(?m)^ok \d+ - (.*)$", r.out)) == [
        "pose text", "the suite: codes"] and r.out.startswith("1..2\n") and r.rc == 0, r.all())
    names.write_text("no such test\npose text\n")
    r = w.run("--run-tests", "--titles", os.fspath(names))
    check("a title no test has fails the run", r.rc == 1 and "no such test" in r.out, r.all())
    r = w.run("--run-tests", "pose")
    check("a filter picks by title", re.findall(r"(?m)^ok \d+ - (.*)$", r.out) == ["pose text"] and r.rc == 0, r.all())
    check.has("a filter that finds nothing is no pass", "[1]", w.run("--run-tests", "nothing-like-it").all())
    check.has("--titles needs its file", "[2] ERROR 070 [2]:", w.run("--run-tests", "--titles").all())


def t_pose_text(w: World, check: Checks) -> None:
    percent = {"pan": Range(0, 100, "%"), "tilt": Range(0, 100, "%")}
    check("a pose in words", pose_text(Pose(29.98, -0.04, 7.25), {}) == "pan 30 tilt 0 zoom 7.2", pose_text(Pose(29.98, -0.04), {}))
    check("...with the camera's unit", pose_text(Pose(20, 50), cast("Mapping[Axis, Range]", percent)) == "pan 20 % tilt 50 %")
    check("...with nothing to say", pose_text(Pose(), {}) == "it does not say")


# ---- the source ----------------------------------------------------------------------------------

def t_suite_run_list(w: World, check: Checks) -> None:
    defined = re.findall(r"(?m)^def (t_\w+)\(", Path(__file__).read_text())
    check("every test is defined once and in the run list once", sorted(defined) == sorted(t.__name__ for t in TESTS),
          set(defined) ^ {t.__name__ for t in TESTS})


def t_suite_codes(w: World, check: Checks) -> None:
    codes = [code for file in modules() for code in re.findall(r'(?:\bErr|\.bad)\("(\d+)"|trouble\(f"ERROR (\d+) ',
                                                                             file.read_text())]
    flat_codes = [a or b for a, b in codes]
    check("every error has a code of its own, 3 digits", len(set(flat_codes)) == len(flat_codes)
          and all(len(code) == 3 for code in flat_codes), sorted(c for c in flat_codes if flat_codes.count(c) > 1))


def t_suite_nothing_private(w: World, check: Checks) -> None:
    beside = [HERE / name for name in (SCRIPT_NAME, "README.md", f"{SCRIPT_NAME}.tests.links") if (HERE / name).is_file()]
    for file in (*modules(), *beside):
        found = re.findall(r"/Users/\w+|\b(?:10|192\.168|172\.(?:1[6-9]|2\d|3[01]))(?:\.\d{1,3}){2,3}\b", file.read_text())
        check(f"{file.name} names no home and no private address", not found, found)


def t_suite_readme(w: World, check: Checks) -> None:
    readme = HERE / "README.md"
    if not readme.is_file():
        return check("skipped: an installed copy has no README", True)
    text = readme.read_text()
    check("the README has the usage as -h prints it", USAGE in text)
    config = DEFAULT_CONFIG[DEFAULT_CONFIG.index("[my-camera]"):]
    check("...and the config as --create-config prints it", config in text)


Test = Callable[[World, Checks], None]
TESTS: Final[tuple[Test, ...]] = (
    t_suite_run_list, t_suite_codes, t_suite_nothing_private, t_suite_readme,
    t_config_kinds, t_config_layers, t_config_search, t_config_errors, t_site_conf,
    t_pose_text, t_arrive_slowly, t_arrive_late_start, t_arrive_already_there, t_arrive_dropped_tilt, t_arrive_never_still, t_arrive_blind,
    t_usb_stand_in, t_uvc_reads, t_uvc_moves, t_uvc_by_speed, t_uvc_impossible, t_uvc_together, t_uvc_errors, t_mac_app, t_mac_devices, t_new_kind,
    t_instar, t_instar_is_not_there, t_instar_live_keys, t_rtsp_real_ffmpeg,
    t_still, t_film_command, t_film_seconds, t_film_ends_early, t_film_turned, t_film_not_arrived, t_film_unsettled,
    t_no_first_picture, t_no_picture_in_time, t_ends_before, t_deaf_ffmpeg, t_film_real_ffmpeg,
    t_live, t_live_fails, t_live_foot, t_live_angles, t_keys, t_live_keys, t_live_keys_rotated, t_live_works, t_live_enlarged, t_live_window_keys, t_live_late, t_live_slow_window, t_slow_mo, t_quality, t_quality_samples, t_quality_real_ffmpeg, t_live_choose, t_live_window_place, t_live_place, t_live_terminal, t_live_real_ffmpeg,
    t_shared_beside_live, t_shared_beside_film, t_shared_ends, t_shared_waits, t_shared_real_ffmpeg,
    t_ctrl_c_waiting, t_ctrl_c_filming, t_ctrl_c_live, t_ctrl_c_turning, t_ctrl_c_command, t_ended_by_signal, t_killed, t_live_past_midnight,
    t_list, t_plugged, t_brio_usb2, t_list_together, t_aim, t_asleep, t_aim_words, t_save, t_save_begins_alike, t_presets_hold, t_live_preset_size, t_live_as_left, t_live_left_at_60, t_sizes_and_values, t_reset, t_live_better, t_save_again, t_save_past_its_range, t_bounds,
    t_wrong_use, t_command_does_not_start,
    t_verbosity, t_help, t_version, t_venv, t_completion, t_completion_words, t_completion_on_tab, t_unexpected, t_run_tests, t_run_tests_all_reported)


def title(test: Test) -> str:
    """What TAP, --list, a filter and --titles call TEST; one that reads the source only is `the suite:`'s,
    which a commit gate runs every time."""
    name = test.__name__[2:].replace("_", " ")
    return f"the suite: {name[6:]}" if name.startswith("suite ") else name


def run_tests(what: Sequence[str]) -> int:
    """--run-tests [FILTER | --list | --titles FILE]."""
    if what[:1] == ("--list",):
        print("\n".join(f"{title(test)}\t{test.__name__}" for test in TESTS))
        return 0
    if what[:1] != ("--titles",):
        return run_selected([test for test in TESTS if " ".join(what) in title(test)])
    if len(what) != 2 or not Path(what[1]).is_file():
        raise Err("070", "--run-tests --titles: a file of test titles, one per line", 2)
    wanted = [line for line in Path(what[1]).read_text().splitlines() if line.strip()]
    rc = run_selected([test for test in TESTS if title(test) in wanted])
    if unknown := set(wanted) - set(map(title, TESTS)):
        print(f"# --titles: no test is called {', '.join(sorted(unknown))}")
        return 1
    return rc


def run_selected(tests: Sequence[Test]) -> int:
    """TESTS side by side, each in a world of its own, as TAP: the plan, then a line per test as it
    ends, its number the one in the run list. No test at all is no pass."""
    signal.signal(signal.SIGINT, signal.default_int_handler)    # a shell's `&` has it ignored, for a test's tool too
    out = sys.stdout            # a test may put another in its place meanwhile, for all of them
    print(f"1..{len(tests)}", flush=True)
    root = Path(tempfile.mkdtemp(prefix=f"{SCRIPT_NAME}-tests."))

    def one(test: Test) -> tuple[int, int]:
        check = Checks()
        try:
            test(World(root / test.__name__), check)
        except Exception:               # a test that dies did not pass; its trace is the finding
            check(f"it died: {traceback.format_exc()}", False)
        lines = [f"{'not ok' if check.failed else 'ok'} {TESTS.index(test) + 1} - {title(test)}",
                 *(f"#   FAIL {line}".replace("\n", "\n#        ") for line in check.failed)]
        print("\n".join(lines) + "\n", end="", flush=True, file=out)      # in one piece: others print beside it
        return check.passed, len(check.failed)

    try:
        jobs = int(os.environ.get("TESTS_JOBS") or min(os.cpu_count() or 1, 8))
        with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
            results = list(pool.map(one, tests))
    finally:
        shutil.rmtree(root, ignore_errors=True)
    passed, failed = (sum(column) for column in zip(*results)) if results else (0, 1)
    print(f"# {passed} checks passed, {failed} failed -- {len(tests)} test(s)", file=out)
    return 1 if failed else 0
