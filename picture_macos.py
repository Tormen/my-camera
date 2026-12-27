"""picture = macos: a camera that macOS lists (USB or built-in), read by ffmpeg's avfoundation input.

macOS gives camera and microphone only to an app that declares them and that `open` started, so
these pictures are taken by MyCamera.app, which this module builds and signs."""

from __future__ import annotations

import copy
import functools
import os
import re
import threading
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

from my_camera import About, Err, FilmJob, Section, program, run_tool, write_atomic

APP: Final = "MyCamera.app"
APP_FILES: Final[dict[str, tuple[str, int]]] = {
    "Contents/Info.plist": ("""\
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleExecutable</key><string>MyCamera</string>
<key>CFBundleIdentifier</key><string>local.mycamera</string>
<key>CFBundleName</key><string>MyCamera</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>LSUIElement</key><true/>
<key>NSCameraUsageDescription</key><string>Takes the stills and films my-camera is asked for.</string>
<key>NSMicrophoneUsageDescription</key><string>Records the sound of the films my-camera is asked for.</string>
</dict></plist>
""", 0o644),
    "Contents/MacOS/MyCamera": ('#!/bin/dash\nexec /bin/dash "$1"\n', 0o755),
}
# ffmpeg asks a camera for yuv420p, which none seen has, and then takes this one with a warning
PIXEL_FORMAT: Final = "uyvy422"
# A camera known here, by the beginning of its name: who made it, its short name, and the size and the rate it is filmed with
# when no config section describes it. Of another one macOS picks the size
MODELS: Final[Mapping[str, tuple[str, str, str, str]]] = {
    "Reach": ("logitech", "reach", "1920x1080", "30"), "MX Brio": ("logitech", "brio", "3840x2160", "30")}
# How a camera known here films fastest, by the beginning of its name: the size, the rate, and whether its own microphone
# works then (a Reach's gives noise at full level at 60 pictures a second)
FASTEST: Final[Mapping[str, tuple[str, str, bool]]] = {
    "OBSBOT Tiny 3": ("1920x1080", "120", True), "Reach": ("1920x1080", "60", False), "MX Brio": ("1920x1080", "60", True)}
MAKERS: Final[Mapping[str, str]] = {"046d": "logitech", "3564": "obsbot", "05ac": "apple"}      # by their USB vendor ID
APPLES: Final = ("facetime", "macbook", "imac", "studio")       # how the names of the cameras begin that are built in
APPLE: Final = "05ac:"          # a camera of its own that is on USB is built in, or into a display


@dataclass(frozen=True)
class Devices:
    """The names ffmpeg lists, in its order."""
    cameras: tuple[str, ...]
    microphones: tuple[str, ...]
    usb: Mapping[str, str] = field(default_factory=dict[str, str])      # of a camera plugged in: its vendor and product ID


def devices_in(text: str) -> Devices | None:
    """The devices in the TEXT of `ffmpeg -list_devices`; None: it holds no list."""
    names: dict[str, list[str]] = {}
    usb: dict[str, str] = {}
    section = ""
    for line in text.splitlines():
        if m := re.search(r"AVFoundation (video|audio) devices:", line):
            section = m.group(1)
            names[section] = []
        elif section and (m := re.match(r"\[[^\]]*\] \[\d+\] (.*?)(?:  \[uid:.*)?$", line)):
            names[section].append(m.group(1))
            # where it is plugged in, then its vendor and its product, in one number
            if section == "video" and (its := re.search(r"\[uid:0x[0-9a-f]+?([0-9a-f]{4})([0-9a-f]{4})\]", line)):
                usb[m.group(1)] = f"{its[1]}:{its[2]}"
    if "video" not in names:
        return None
    return Devices(tuple(names["video"]), tuple(names.get("audio", ())), {name: its for name, its in usb.items() if not its.startswith(APPLE)})


_ONE_ASKS: Final = threading.Lock()     # `list` asks for all cameras at once


def devices() -> Devices:
    """What macOS has now, asked once a run, by whichever camera is first."""
    with _ONE_ASKS:
        return _listed()


@functools.lru_cache(maxsize=1)
def _listed() -> Devices:
    r = run_tool([program("ffmpeg"), "-hide_banner", "-f", "avfoundation", "-list_devices", "true", "-i", ""],
                 "the cameras and microphones macOS lists; this opens none and needs no permission")
    found = devices_in(r.stderr)
    if found is None:
        last = (r.stderr.strip().splitlines() or ["it said nothing"])[-1]
        raise Err("023", f"ffmpeg does not list this Mac's cameras [{r.returncode}]: {last}")
    return found


def ffmpeg_name(name: str) -> str:
    """NAME as ffmpeg takes it: up to a ':', which separates the camera from the microphone there."""
    return name.split(":", 1)[0].strip()


def model_name(device: str, usb: str = "") -> str:
    """The camera macOS calls DEVICE, on USB under the vendor and product ID USB, as <manufacturer>.<model>: "OBSBOT Tiny 3
    StreamCamera" is obsbot.tiny-3. One macOS has no name for goes by its product ID."""
    if ids := re.match(r"USB Camera VID:(\d+) PID:(\d+)", device):
        vendor, model = f"{int(ids[1]):04x}", f"{int(ids[2]):04x}"
        return f"{MAKERS.get(vendor, vendor)}.{model}"
    words = re.findall(r"[a-z0-9_-]+", device.partition(" (")[0].lower())
    first, vendor = words[0] if words else "", usb.partition(":")[0]
    maker = next((its for model, (its, *_) in MODELS.items() if device.startswith(model)), "") or MAKERS.get(vendor, vendor) or (
        first if first in MAKERS.values() else "apple" if first in APPLES else "unknown")
    named = words[1:] if first == maker else words
    while len(named) > 1 and named[-1] in ("camera", "streamcamera"):
        named.pop()
    return f"{maker}.{'-'.join(named) or 'camera'}"


class MacPicture:
    """One camera of this Mac, by the beginning of its name: a number would be another camera's
    after the next one is plugged in."""

    def __init__(self, section: Section) -> None:
        self._camera = section.camera
        self._device = ffmpeg_name(section.get("device"))
        self._model = model_name(section.get("device"))
        self._sound = ffmpeg_name(section.get("sound"))
        self._size = section.get("size")
        self._framerate = section.get("framerate")
        self._fastest = section.get("slow-mo")
        if not self._device:
            raise section.bad("024", "device", "the beginning of a name macOS lists")
        if self._size and not re.fullmatch(r"[1-9][0-9]*x[1-9][0-9]*", self._size):
            raise section.bad("025", "size", "WIDTHxHEIGHT (1920x1080), or nothing: macOS picks")
        if self._framerate and not (re.fullmatch(r"[0-9]+(\.[0-9]+)?", self._framerate) and float(self._framerate)):
            raise section.bad("026", "framerate", "a number above 0 (30), or nothing: macOS picks")
        if self._fastest and not re.fullmatch(r"[1-9][0-9]*x[1-9][0-9]* +[1-9][0-9]*", self._fastest):
            raise section.bad("098", "slow-mo", "WIDTHxHEIGHT and pictures a second (1920x1080 120), or nothing: as its model is known for")

    def about(self) -> About:
        width, _, height = self._size.partition("x")
        return About(self._device, (int(width), int(height)) if height else None, self._framerate, self._model)

    def at(self, size: str, framerate: str) -> MacPicture:
        its = copy.copy(self)
        its._size, its._framerate = size, framerate
        return its

    def slow_mo(self) -> MacPicture | None:
        """It at its fastest, to be played slowly; None: not known for this one."""
        known = next((its for model, its in FASTEST.items() if self._device.startswith(model)), None)
        if not known and not self._fastest:
            return None
        fast = copy.copy(self)
        fast._size, fast._framerate = self._fastest.split() if self._fastest else known[:2] if known else ("", "")
        if known and not known[2] and self._sound.startswith(self._device.partition(" (")[0]):
            fast._sound = ""
        return fast

    def absent(self) -> str | None:
        cameras = devices().cameras
        if any(name.startswith(self._device) for name in cameras):
            return None
        return (f'no camera whose name starts with "{self._device}"\n'
                f"macOS lists: {', '.join(cameras) or 'none'}\n"
                f"plugged in? -- else name it in [camera {self._camera}] device")

    def job(self) -> FilmJob:
        microphones = devices().microphones
        if self._sound and not any(name.startswith(self._sound) for name in microphones):
            raise Err("027", f'{self._camera}: no microphone whose name starts with "{self._sound}"', 1,
                      f"macOS lists: {', '.join(microphones) or 'none'}",
                      f"name it in [camera {self._camera}] sound; empty: no sound")
        mode = [*(["-framerate", self._framerate] if self._framerate else []),
                *(["-video_size", self._size] if self._size else [])]
        return FilmJob(input_args=("-f", "avfoundation", *mode, "-pixel_format", PIXEL_FORMAT,
                                   "-i", f"{self._device}:{self._sound or 'none'}"),
                       stdin=None, secrets=(), app=True, clock="uptime")


def plugged() -> dict[str, dict[str, str]]:
    """The cameras plugged into this Mac now, asked afresh: the name macOS has for each, and the section that would describe
    it, with its short name as `name`. Such a camera is turned, zoomed and set over USB as far as it can be."""
    with _ONE_ASKS:
        _listed.cache_clear()
    now, found = devices(), dict[str, dict[str, str]]()
    for name, usb in now.usb.items():
        own = ffmpeg_name(name).partition(" (")[0]          # as its microphone's name begins, too
        model = model_name(name, usb)
        _, short, size, framerate = next((its for known, its in MODELS.items() if name.startswith(known)), ("", model.partition(".")[2], "", "30"))
        found[name] = {"name": short, "picture": "macos", "model": model, "device": ffmpeg_name(name), "size": size, "framerate": framerate, "control": "uvc", "usb": usb,
                       "sound": next((ffmpeg_name(sound) for sound in now.microphones if sound.startswith(own)), "")}
    return found


def make(section: Section) -> MacPicture:
    """The camera a config section with `picture = macos` names."""
    return MacPicture(section)


def camera_app(state: Path) -> tuple[Path, str]:
    """STATE/MyCamera.app and why it was built just now ("": it was there). It is written when a file
    of it is missing or differs, and signed ad hoc then or when its signature does not verify. A
    rebuilt app is a new one to macOS: its first film asks again for camera and microphone."""
    app = state / APP
    reasons: list[str] = []
    for rel, (content, mode) in APP_FILES.items():
        file = app / rel
        why = ""
        try:
            if file.read_text(encoding="utf-8") != content or file.stat().st_mode & 0o777 != mode:
                why = f"{file.name} differs"
        except (OSError, ValueError):
            why = f"{file.name} missing"
        if why:
            reasons.append(why)
            file.parent.mkdir(parents=True, exist_ok=True)
            write_atomic(file, content, mode)
    if not reasons:
        r = run_tool([program("codesign"), "-v", os.fspath(app)], "is the app as it was signed?")
        if r.returncode == 0:
            return app, ""
        reasons.append(f"codesign -v [{r.returncode}]: {(r.stderr.strip().splitlines() or [''])[-1]}")
    r = run_tool([program("codesign"), "-s", "-", "--force", "--deep", os.fspath(app)],
                 "macOS gives the camera to a signed app; ad hoc is enough on the Mac that built it")
    if r.returncode != 0:
        raise Err("028", f"codesign could not sign {app} [{r.returncode}]: {r.stderr.strip()}")
    return app, "; ".join(reasons)
