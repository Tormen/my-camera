"""How good a camera's picture is: `my-camera quality`. ffmpeg measures it as it comes in, eight pictures at a
time, and nothing of it is kept."""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Final

from my_camera import OUT, SCRIPT_NAME, Camera, Control, Err, Recording, Setting, number, undisturbed

TOGETHER: Final = 8         # pictures averaged, which takes most of the noise away; what differs from that is the noise
FINE: Final = 600           # detail is what a blur by this part of the picture's width takes away: the strokes of a pen
HOLD: Final = 1.3           # seconds until a camera shows a value it was given: a lens has to travel
BETTER: Final = 1.05        # so much more detail makes another value worth it: less is within what two looks differ
LOST: Final = 3             # percent more of the picture white or black: that costs more than detail elsewhere is worth
CAST: Final = 20            # two cameras' colours further apart than this do not come from their makers' taste
TRIED: Final = ("focus", "sharpness", "backlight", "contrast")     # in this order: the lens comes first
_SAID = re.compile(r"\[metadata@(\w+) @ \w+\] (?:frame:(\d+) |lavfi\.\w+\.([\w.]+)=([\d.]+))")


@dataclass(frozen=True)
class Quality:
    """What was measured in the middle of a picture, half as wide and half as high; all in percent but the colour."""
    detail: float       # how far fine things stand out, against how bright it is
    noise: float        # how far a point differs from picture to picture, likewise; what moves counts, too
    bright: float
    white: float        # how much of it is white or black, with nothing left to see
    black: float
    colour: float       # above 0: red rather than blue

    @property
    def lost(self) -> float:
        return self.white + self.black


def graph(width: int) -> str:
    """ffmpeg's filters for a picture WIDTH wide: they say in its log what `heard` reads there."""
    def share(name: str, those: str) -> str:
        return f"lutyuv=y='if({those},255,0)',signalstats,metadata@{name}=print:key=lavfi.signalstats.YAVG,nullsink"
    return (f"crop=iw/2:ih/2,format=yuv420p,split[a][b];[a]tmix=frames={TOGETHER},framestep={TOGETHER},split=5[m][q][r][w][k];"
            f"[b]framestep={TOGETHER}[one];[r][one]psnr,metadata@noise=print:key=lavfi.psnr.mse.y,nullsink;"
            f"[w]{share('white', 'gte(val,225)')};[k]{share('black', 'lte(val,20)')};"      # 95 and 2 percent: no camera's white is all white
            f"[q]gblur=sigma={max(width / FINE, 0.5):.2f}[blurred];[m][blurred]psnr,signalstats,metadata@seen=print")


def heard(lines: Iterable[str], after: int) -> tuple[int, Quality | None]:
    """The number of the last measurement LINES begin to tell, and the first whole one above AFTER, if any."""
    told: dict[int, dict[tuple[str, str], float]] = {}
    last, now = -1, dict[str, int]()
    for line in lines:
        if said := _SAID.search(line):
            who, frame, what, value = said.groups()
            if frame:
                now[who] = int(frame)
                last = max(last, now[who])
            elif now.get(who, -1) > after:
                told.setdefault(now[who], {})[who, what] = float(value)
    for _, say in sorted(told.items()):
        try:
            light = max(say["seen", "YAVG"] - 16, 1)        # black is 16, white 235
            return last, Quality(100 * say["seen", "mse.y"] ** 0.5 / light,
                                 100 * (say["noise", "mse.y"] * TOGETHER / (TOGETHER - 1)) ** 0.5 / light, light / 2.19,
                                 say["white", "YAVG"] / 2.55, say["black", "YAVG"] / 2.55, say["seen", "VAVG"] - say["seen", "UAVG"])
        except KeyError:
            continue                                        # the rest of it is still to come
    return last, None


def measure(name: str, rec: Recording, hold: float = HOLD) -> Quality:
    """The picture of REC as it is HOLD seconds from now."""
    rec.run_for(hold)
    begun, _ = heard(rec.said(), -1)                        # pictures from before are in that one
    while True:
        if found := heard(rec.said(), begun)[1]:
            return found
        if rec.ended_at() is not None:
            rc, why = rec.why_ended()
            raise Err("101", f"{name}: the picture ended before it was measured (ffmpeg [{rc}])", 1, why)
        time.sleep(0.05)


def values(setting: Setting, parts: int) -> list[float]:
    """What is tried of SETTING, evenly spread, PARTS steps."""
    span = setting.high - setting.low
    return list(dict.fromkeys(setting.low + round(span * n / parts / setting.step) * setting.step for n in range(parts + 1)))


def try_one(control: Control, setting: Setting, look: Callable[[], Quality]) -> tuple[float | None, Quality, Quality]:
    """SETTING at its best value for detail, None when that is as it was; what is seen as it was, and at the best. It is
    left at its best. As it was is looked at before and after the others: the light changes meanwhile."""
    seen: dict[float, Quality] = {}
    focus = setting.name == "focus"
    was = look()

    def kept(q: Quality) -> bool:
        """Whether Q lost nothing. A lens cannot lose anything: what is dark is darker when it is sharp."""
        return focus or q.lost <= was.lost + LOST

    def tried(what: Iterable[float]) -> float:
        for value in what:
            if setting.low <= value <= setting.high and value not in seen and (setting.auto or value != setting.value):
                control.set(setting.name, value)
                seen[value] = look()
                OUT.detail(f"  {setting.name} {number(value)}: {line(seen[value])}")
        return max(seen, key=lambda value: seen[value].detail * kept(seen[value]))
    parts = 10 if focus else 4                              # sharp is a small part of all a lens can do
    best = tried(values(setting, parts))
    if focus:
        third = (setting.high - setting.low) / parts / 3
        best = tried(best + round(n * third / setting.step) * setting.step for n in (-2, -1, 1, 2))
    control.set(setting.name, setting.auto or setting.value)
    before, was = was, look()
    if kept(seen[best]) and seen[best].detail >= max(before.detail, was.detail) * BETTER:
        control.set(setting.name, best)
        return best, was, look()
    return None, was, was


def try_settings(camera: Camera, control: Control, rec: Recording) -> None:
    """Tries one setting after the other, each with the best of those before it; at the end all is as it was."""
    settings = {s.name: s for s in control.settings() if not s.once and not s.words}
    tried = [settings[name] for name in TRIED if name in settings]
    if not tried:
        raise Err("102", f"{camera.name}: it has none of these settings: {', '.join(TRIED)}")
    OUT.say(f"  {camera.name}: trying {', '.join(s.name for s in tried)}, about a minute; nothing should move")
    seen = first = measure(camera.name, rec, 0)
    better: list[str] = []
    try:
        for setting in tried:
            best, was, seen = try_one(control, setting, lambda: measure(camera.name, rec))
            if best is None:
                OUT.say(f"    {setting.name:10}  best as it is, {setting.now}")
            else:
                OUT.say(f"    {setting.name:10}  {setting.now} -> {number(best)}: detail {was.detail:.1f} -> {seen.detail:.1f} %")
                better.append(f"{setting.name}={number(best)}")
    finally:
        with undisturbed():
            left = put_back(control, tried)
    if left:
        OUT.warn(f"{camera.name}: not put back: {', '.join(left)}", f"{SCRIPT_NAME} live {camera.name} sets them by hand")
    if better:
        OUT.say(f"    together    {', '.join(better).replace('=', ' ')}: detail {first.detail:.1f} -> {seen.detail:.1f} %, noise "
                f"{first.noise:.1f} -> {seen.noise:.1f} %")
    if not left:
        OUT.say("    now         all as it was" + (f". To keep that as a preset: {SCRIPT_NAME} save {camera.name} <preset> all {' '.join(better)}" if better else ""))


def put_back(control: Control, tried: Sequence[Setting]) -> list[str]:
    """Sets all as it was; what could not be."""
    left: list[str] = []
    for setting in tried:
        try:
            control.set(setting.name, setting.auto or setting.value)
        except Err as e:
            left.append(f"{setting.name} {setting.now} ({e.text})")
    return left


def line(q: Quality) -> str:
    return f"detail {q.detail:.1f} %, noise {q.noise:.1f} %, white {q.white:.0f} %, black {q.black:.0f} %"


def compare(found: Sequence[tuple[str, Quality]]) -> None:
    """The table, and what follows from it for several cameras."""
    OUT.table([("CAMERA", "DETAIL", "NOISE", "BRIGHT", "WHITE", "BLACK", "COLOUR"), *(
        (name, f"{q.detail:.1f} %", f"{q.noise:.1f} %", f"{q.bright:.0f} %", f"{q.white:.0f} %", f"{q.black:.0f} %", f"{q.colour:+.0f}")
        for name, q in found)])
    if len(found) < 2:
        return
    (first, a), (second, b), *_ = sorted(found, key=lambda one: -one[1].detail)
    OUT.say(f"  most detail: {first}" if a.detail >= b.detail * BETTER else f"  as much detail: {first} and {second}")
    OUT.say("    (true only when the same thing fills the middle of each picture)")
    red, blue = max(found, key=lambda one: one[1].colour), min(found, key=lambda one: one[1].colour)
    if red[1].colour - blue[1].colour > CAST:
        OUT.warn(f"{blue[0]} is much bluer than {red[0]} [{blue[1].colour:+.0f}, {red[1].colour:+.0f}]",
                 "its white balance, or a protective film still on its lens?")
