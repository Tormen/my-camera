"""control = instar: turns a network camera of INSTAR's 2K+ series (IN-8415) over HTTP and keeps its presets in the
camera, where INSTAR's own page and app show and set the same ones.

Built from INSTAR's documentation (README, "Learned") and not tried on a real one yet."""

from __future__ import annotations

import base64
import http.client
import re
from collections.abc import Mapping
from typing import Final
from urllib.parse import quote, urlencode

from my_camera import OUT, TYPED, Axis, Err, Pose, Preset, Presets, Range, Section, Setting, number, only

ADDRESS: Final = re.compile(r"http://([\w.-]+)(?::(\d+))?/?")
PATIENCE: Final = 5         # seconds
SLOTS: Final = range(1, 9)  # the numbers its presets have, in what it is asked and in what it answers
VALUE: Final = re.compile(r'(\w+(?:\[\d+\])?)="(.*?)"(?:;|$)', re.MULTILINE)
DONE: Final = "200"
NONE: Final = "-1"         # an axis it has not, or: it stands at no preset
REFUSED: Final[Mapping[str, str]] = {
    "201": "it does not know a parameter", "202": "a value is not one it takes", "204": "it does not know this command",
    "208": "a parameter is missing", "211": "its user may not do that", "213": "it is busy",
    "217": "this model cannot do that", "218": "it has blocked this Mac's address", "219": "its user may not do that"}


class Instar:
    def __init__(self, section: Section) -> None:
        found = ADDRESS.fullmatch(section.get("web"))
        if not found:
            raise section.bad("080", "web", "http://<camera>[:<port>]; the login has a file of its own, login_file")
        self.name, self._host, self._port = section.camera, found[1], int(found[2] or 80)
        self._login = section.login()
        self._can: dict[Axis, Range] = {}
        self._heard: dict[str, str] = {}        # by what was asked: the last answer, which -D shows once

    def ask(self, command: str, **values: str) -> dict[str, str]:
        """What the camera answers to COMMAND with VALUES. The login goes in a header of the request."""
        what = urlencode({"cmd": command, **values}, quote_via=quote)
        user, password = self._login.read()
        login = base64.b64encode(f"{user}:{password}".encode()).decode()
        camera = http.client.HTTPConnection(self._host, self._port, timeout=PATIENCE)
        try:
            camera.request("GET", f"/param.cgi?{what}", headers={"Authorization": f"Basic {login}"})
            answer = camera.getresponse()
            text = answer.read(65536).decode("utf-8", "replace")
        except (OSError, http.client.HTTPException) as e:
            why = getattr(e, "strerror", None) or str(e) or type(e).__name__
            raise Err("081", f"{self.name}: {self._host} does not answer: {why}", 1,
                      "is it switched on, and this Mac in its network, or the VPN up?") from e
        finally:
            camera.close()
        if self._heard.get(what) != text:
            self._heard[what] = text
            OUT.heard(f"http://{self._host}:{self._port}/param.cgi?{what}", f"HTTP {answer.status}: {' '.join(text.split())}")
        if answer.status == 401:
            raise Err("082", f"{self.name}: it does not take the login [HTTP 401]", 1, f"the login: {self._login.file}")
        said = dict(VALUE.findall(text))
        if "response" not in said:
            raise Err("083", f"{self.name}: {self._host} does not answer as an INSTAR does [HTTP {answer.status}]", 1,
                      f"is [camera {self.name}] web its address? -D shows what it said")
        if said["response"] != DONE:
            raise Err("084", f"{self.name}: {command}: {REFUSED.get(said['response'], 'it refused')} "
                             f"[response {said['response']}]", 1, f"the login: {self._login.file}")
        return said

    def ranges(self) -> dict[Axis, Range]:
        """The axes it gives a place for, in percent of its range."""
        if not self._can:
            self._can = {axis: Range(0, 100, "%") for axis in only(self.pose(), TYPED).values()}
        return self._can

    def pose(self) -> Pose:
        said = self.ask("getptzstate")

        def place(axis: str) -> float | None:
            value = said.get(axis, NONE)
            if not re.fullmatch(r"-?\d+(\.\d+)?", value):
                raise Err("091", f"{self.name}: it says {axis} is {value!r}, which is no number")
            return None if value == NONE else float(value)
        preset = place("index")
        return Pose(place("pan"), place("tilt"), place("zoom"), place("focus"), "none" if preset is None else number(preset))

    def move(self, to: Pose) -> None:
        if to.preset is not None:
            self.ask("getptzpreset", act="goto", index=to.preset)
        percent = {axis: f"{min(100, max(0, round(value)))}" for axis, value in only(to, TYPED).values().items()
                   if not isinstance(value, str)}
        if percent:
            self.ask("gotoRelPosition", **percent)

    def correct(self, to: Pose) -> None:
        self.move(to)

    def settings(self) -> list[Setting]:
        """None yet: its picture is set in its web page."""
        return []

    def set(self, name: str, value: float | bool) -> None:
        raise AssertionError(f"{name}: it said it has none")

    def others(self) -> str:
        return "its home, park or alarm position may, or somebody on its own page or in its app"

    def presets(self) -> Presets:
        return InCamera(self)


class InCamera(Presets):
    """Those an INSTAR keeps. It lists their numbers and names, not where they look."""
    ROOM: range | None = SLOTS
    VIEW_ONLY: bool = True
    KEPT: str = f"in the camera itself, {SLOTS[0]} to {SLOTS[-1]}: its own page and app show the same"

    def __init__(self, camera: Instar) -> None:
        self._camera = camera

    def all(self) -> list[Preset]:
        said = self._camera.ask("getptzpreset", act="get")
        return [Preset(slot, "".join(c for c in said.get(f"name[{slot}]", "") if c.isprintable()).strip(), Pose(preset=f"{slot}"))
                for slot in SLOTS if said.get(f"set[{slot}]") == "1"]

    def save(self, preset: Preset) -> None:
        """The camera keeps where it looks. That it did, under this number and name, is asked."""
        self._camera.ask("setptzpreset", act="set", index=f"{preset.number}", name=preset.label)
        kept = self.get(f"{preset.number}")
        if kept is None or kept.label != preset.label:
            raise Err("085", f"{self._camera.name}: it was told to keep preset {preset}, and has now: {self.names()}")


def make(section: Section) -> Instar:
    return Instar(section)
