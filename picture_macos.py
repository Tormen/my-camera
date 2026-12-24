"""picture = macos: a camera that macOS lists (USB or built-in), read by ffmpeg's avfoundation input.

macOS gives camera and microphone only to an app that declares them and that `open` started, so
these pictures are taken by MyCamera.app, which this module builds and signs."""

from __future__ import annotations

import functools
import os
import re
import threading
from dataclasses import dataclass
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


@dataclass(frozen=True)
class Devices:
    """The names ffmpeg lists, in its order."""
    cameras: tuple[str, ...]
    microphones: tuple[str, ...]


def devices_in(text: str) -> Devices | None:
    """The devices in the TEXT of `ffmpeg -list_devices`; None: it holds no list."""
    names: dict[str, list[str]] = {}
    section = ""
    for line in text.splitlines():
        if m := re.search(r"AVFoundation (video|audio) devices:", line):
            section = m.group(1)
            names[section] = []
        elif section and (m := re.match(r"\[[^\]]*\] \[\d+\] (.*?)(?:  \[uid:.*)?$", line)):
            names[section].append(m.group(1))
    if "video" not in names:
        return None
    return Devices(tuple(names["video"]), tuple(names.get("audio", ())))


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


class MacPicture:
    """One camera of this Mac, by the beginning of its name: a number would be another camera's
    after the next one is plugged in."""

    def __init__(self, section: Section) -> None:
        self._camera = section.camera
        self._device = ffmpeg_name(section.get("device"))
        self._sound = ffmpeg_name(section.get("sound"))
        self._size = section.get("size")
        self._framerate = section.get("framerate")
        if not self._device:
            raise section.bad("024", "device", "the beginning of a name macOS lists")
        if self._size and not re.fullmatch(r"[1-9][0-9]*x[1-9][0-9]*", self._size):
            raise section.bad("025", "size", "WIDTHxHEIGHT (1920x1080), or nothing: macOS picks")
        if self._framerate and not (re.fullmatch(r"[0-9]+(\.[0-9]+)?", self._framerate) and float(self._framerate)):
            raise section.bad("026", "framerate", "a number above 0 (30), or nothing: macOS picks")

    def about(self) -> About:
        width, _, height = self._size.partition("x")
        return About(self._device, (int(width), int(height)) if height else None, self._framerate)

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
