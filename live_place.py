"""Where a program's window stands on a Mac's screens. macOS tells that of any program's, without a permission: neither a
picture of it nor its title is asked for."""

from __future__ import annotations

import ctypes
from ctypes import POINTER, byref, c_bool, c_double, c_int32, c_long, c_uint32, c_void_p
from dataclasses import dataclass
from typing import Any, Final

FRAMEWORKS: Final = "/System/Library/Frameworks/{0}.framework/{0}"
ON_SCREEN: Final = 1            # kCGWindowListOptionOnScreenOnly
INT32: Final = 3                # kCFNumberSInt32Type
SCREENS: Final = 16             # more are not looked at


class _Rect(ctypes.Structure):
    _fields_ = [("x", c_double), ("y", c_double), ("wide", c_double), ("high", c_double)]


@dataclass(frozen=True)
class Place:
    """Where a window stands: its screen, 0 the main one, its left upper corner on that, and its size, all in points."""
    screen: int
    left: int
    top: int
    wide: int
    high: int


@dataclass(frozen=True)
class Screen:
    """One screen: where it lies among all of them and its size, in points, and how many pixels a point has."""
    left: float
    top: float
    wide: float
    high: float
    pixels: float


def _function(library: ctypes.CDLL, name: str, gives: Any, *takes: Any) -> Any:
    found = getattr(library, name)
    found.restype, found.argtypes = gives, takes
    return found


def screens() -> list[Screen]:
    """The screens in use, the main one first."""
    cg = ctypes.CDLL(FRAMEWORKS.format("CoreGraphics"))
    ids, count = (c_uint32 * SCREENS)(), c_uint32()
    _function(cg, "CGGetActiveDisplayList", c_int32, c_uint32, POINTER(c_uint32), POINTER(c_uint32))(SCREENS, ids, byref(count))
    bounds = _function(cg, "CGDisplayBounds", _Rect, c_uint32)
    mode_of = _function(cg, "CGDisplayCopyDisplayMode", c_void_p, c_uint32)
    pixels, points = (_function(cg, f"CGDisplayModeGet{what}", c_long, c_void_p) for what in ("PixelWidth", "Width"))
    release = _function(cg, "CGDisplayModeRelease", None, c_void_p)
    found: list[Screen] = []
    for number in range(count.value):
        its, mode = bounds(ids[number]), mode_of(ids[number])
        found.append(Screen(its.x, its.y, its.wide, its.high, pixels(mode) / points(mode) if mode else 1))
        release(mode)
    return found


def place_of(pid: int) -> Place | None:
    """Where the largest window of the program PID stands; None: it shows none."""
    cg, cf = (ctypes.CDLL(FRAMEWORKS.format(name)) for name in ("CoreGraphics", "CoreFoundation"))
    value = _function(cf, "CFDictionaryGetValue", c_void_p, c_void_p, c_void_p)
    number = _function(cf, "CFNumberGetValue", c_bool, c_void_p, c_long, c_void_p)
    item = _function(cf, "CFArrayGetValueAtIndex", c_void_p, c_void_p, c_long)
    rect = _function(cg, "CGRectMakeWithDictionaryRepresentation", c_bool, c_void_p, POINTER(_Rect))
    owner, where = (c_void_p.in_dll(cg, name) for name in ("kCGWindowOwnerPID", "kCGWindowBounds"))
    windows = _function(cg, "CGWindowListCopyWindowInfo", c_void_p, c_uint32, c_uint32)(ON_SCREEN, 0)
    if not windows:                 # nobody is at a screen here
        return None
    largest = _Rect()
    try:
        for n in range(_function(cf, "CFArrayGetCount", c_long, c_void_p)(windows)):
            window, its, frame = item(windows, n), c_int32(), _Rect()
            number(value(window, owner), INT32, byref(its))
            if its.value == pid and rect(value(window, where), byref(frame)) and frame.wide * frame.high > largest.wide * largest.high:
                largest = frame
    finally:
        _function(cf, "CFRelease", None, c_void_p)(windows)
    for number_of, screen in enumerate(screens() if largest.wide else []):
        x, y = largest.x - screen.left, largest.y - screen.top
        if 0 <= x + largest.wide / 2 < screen.wide and 0 <= y < screen.high:       # its middle, and the bar it is moved by
            return Place(number_of, round(x), round(y), round(largest.wide), round(largest.high))
    return None
