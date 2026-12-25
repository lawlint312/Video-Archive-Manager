"""First start: the administrator's password is chosen in the browser.

It used to be either `set VAM_ADMIN_PASSWORD=…` in a console before the first
start, or a random one written to the log file — both of which an ordinary
Windows user has to be told about. Now, on a database with no accounts, the
login page turns into a "create the administrator" form (2026-12-08).

Who may fill it in is the whole question: until it is done, anyone who reaches
the page could make themselves administrator. So only this machine may —
the TCP peer must be loopback and there must be no proxy header (a local
reverse proxy is also loopback, and would hand the form to the internet).
start.bat opens the browser on this machine, so the user meets the form
without doing anything.

And the address in the browser must be this machine's own name for itself. A
page from anywhere can point its own domain at 127.0.0.1 (DNS rebinding); the
request then does come from this machine's browser, over loopback, with no
proxy header — but still says that domain in `Host` (found 2026-12-25). Once
an account exists this stops mattering: cookies belong to a host name, so such
a page never has one.

Not in Docker (`VAM_IMAGE` set): there every browser is another machine
(Docker Desktop shows them all as the bridge address), so the container keeps
the random password in the log, as before.

`checks()` is the same page's second half: is what the basic features need
actually here? It says which are missing and what each one is for, instead
of a feature quietly not appearing later.
"""
from __future__ import annotations

import importlib.util
import os
import re
import shutil
import subprocess
from typing import Optional
from urllib.parse import urlsplit

FFMPEG_MIN = 8          # -drop_changed (CLAUDE.md: "要 8 以上")


def browser_setup() -> bool:
    """Is the first administrator created from the browser (vs. the log)?"""
    return not os.environ.get("VAM_IMAGE")


def local_request(peer: str, headers) -> bool:
    """May this request fill in the first-run form? This machine only."""
    from .. import security
    if headers.get("x-forwarded-for") or headers.get("forwarded") \
            or headers.get("x-real-ip"):
        return False
    if not _own_name(headers.get("host") or ""):
        return False
    return security._is_loopback(peer or "")


def _own_name(host: str) -> bool:
    """`localhost:8301`, `127.0.0.1:8301`, `[::1]:8301` — nothing else."""
    from .. import security
    try:
        name = (urlsplit("//" + host).hostname or "").rstrip(".").lower()
    except ValueError:                      # not an address at all: "["
        return False
    return name == "localhost" or name.endswith(".localhost") \
        or security._is_loopback(name)


def username_problem(name: str) -> Optional[str]:
    if not name:
        return "請輸入帳號"
    if len(name) > 64 or re.search(r"\s", name):
        return "帳號不能有空白，最多 64 個字元"
    return None


def _ffmpeg() -> dict:
    path = shutil.which("ffmpeg")
    out = {"key": "ffmpeg", "ok": False, "path": path or "", "version": ""}
    if not path:
        return out
    try:
        r = subprocess.run([path, "-hide_banner", "-version"], capture_output=True,
                           text=True, timeout=15, errors="replace")
        first = (r.stdout or "").splitlines()[0] if r.stdout else ""
    except (OSError, subprocess.SubprocessError) as e:
        out["version"] = str(e)
        return out
    out["version"] = first
    m = re.search(r"version\s+n?(\d+)\.", first)
    # a build from git says "version N-12345-g…" (no release number): trust it
    out["ok"] = (int(m.group(1)) >= FFMPEG_MIN) if m else bool(first)
    out["too_old"] = bool(m) and not out["ok"]
    return out


def checks() -> list:
    """[{key, ok, …}] for the first-run page, most important first."""
    from . import retime
    pil = importlib.util.find_spec("PIL") is not None
    box = retime.mp4box()
    return [
        _ffmpeg(),
        {"key": "pillow", "ok": pil},
        {"key": "mp4box", "ok": bool(box), "path": box or ""},
    ]
