"""picture = rtsp: the stream of a network camera, as ffmpeg takes it over RTSP.

ffmpeg gets the address with the login in it as an ffconcat text on its standard input: on its command line
every user of this Mac could read it, and a file would stay behind after a power cut."""

from __future__ import annotations

import re
import socket
from typing import Final
from urllib.parse import quote

from my_camera import About, FilmJob, Section

ADDRESS: Final = re.compile(r"rtsp://([\w.-]+)(?::(\d+))?(/[^\s'\\@]*)?")
PATIENCE: Final = 3         # seconds a camera gets to take the connection, and later to go on sending


class Rtsp:
    def __init__(self, section: Section) -> None:
        self._url = section.get("url")
        found = ADDRESS.fullmatch(self._url)
        if not found:
            raise section.bad("086", "url", "rtsp://<camera>[:<port>]/<path>; the login has a file of its own, login_file")
        self._host, self._port, self._path = found[1], int(found[2] or 554), found[3] or "/"
        self._login = section.login()

    def about(self) -> About:
        return About(self._url, None, "")

    def absent(self) -> str | None:
        try:
            socket.create_connection((self._host, self._port), PATIENCE).close()
        except OSError as e:
            return (f"{self._host}:{self._port} does not answer: {e.strerror or e}\n"
                    "is it switched on, and this Mac in its network, or the VPN up?")
        return None

    def job(self) -> FilmJob:
        user, password = self._login.read()
        address = f"rtsp://{quote(user, safe='')}:{quote(password, safe='')}@{self._host}:{self._port}{self._path}"
        text = f"ffconcat version 1.0\nfile '{address}'\noption rtsp_transport tcp\noption timeout {PATIENCE}000000\n"
        return FilmJob(("-f", "concat", "-safe", "0", "-protocol_whitelist", "pipe,rtsp,rtp,tcp,udp", "-i", "pipe:0"), text,
                       (password,), app=False, clock="none")


def make(section: Section) -> Rtsp:
    return Rtsp(section)
