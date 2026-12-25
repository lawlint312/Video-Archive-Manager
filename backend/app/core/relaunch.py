"""VAM restarting itself: after installing the AI packages, and for an update.

The server cannot start its own replacement while it still holds the port —
run-server.bat refuses a second copy. So a small detached PowerShell waits for
this process to exit, then runs start-hidden.vbs, and this process exits.

VAM_HOST / VAM_PORT come along in the environment (run-server.bat set them),
so a LAN-mode server comes back in LAN mode on the same port. It comes back
*hidden* whichever way it was started: a server started with start.bat leaves
its minimised console at a prompt, which is harmless.

Detached from this process tree and, where Windows allows it, from its job
object — otherwise whatever started the server (a terminal, an IDE) could take
the restarted one down with it (CLAUDE.md: why the service is never started
with Start-Process from Claude).

Windows only; Docker restarts a stopped container itself.
"""
from __future__ import annotations

import base64
import logging
import os
import subprocess
import threading
from pathlib import Path

log = logging.getLogger("vam")

ROOT = Path(__file__).resolve().parents[3]
LAUNCHER = ROOT / "start-hidden.vbs"


def available() -> bool:
    return os.name == "nt" and LAUNCHER.is_file() and not os.environ.get("VAM_IMAGE")


def _ps_quote(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def detached_powershell(script: str) -> None:
    """Run a PowerShell script outside this process tree, no window.

    -EncodedCommand (UTF-16LE base64): paths with spaces, quotes or Chinese
    survive without any quoting rules of cmd.exe in between.
    """
    enc = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    cmd = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
           "-WindowStyle", "Hidden", "-EncodedCommand", enc]
    # CREATE_NO_WINDOW (a console nobody sees), not DETACHED_PROCESS: with no
    # console at all powershell.exe exits 0 without running the script —
    # measured, and the restart then simply never happened
    base = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
    try:
        subprocess.Popen(cmd, creationflags=base | subprocess.CREATE_BREAKAWAY_FROM_JOB,
                         close_fds=True, cwd=str(ROOT))
    except OSError:
        # the job this server runs in does not allow breaking away
        subprocess.Popen(cmd, creationflags=base, close_fds=True, cwd=str(ROOT))


def restart_script(pid: int) -> str:
    return "\n".join([
        f"Wait-Process -Id {pid} -Timeout 60 -ErrorAction SilentlyContinue",
        "Start-Sleep -Seconds 1",
        # the .vbs starts run-server.bat without waiting, so this returns at once
        f"& wscript.exe //B {_ps_quote(str(LAUNCHER))}",
    ])


def exit_soon(delay: float = 1.0) -> None:
    """Leave after the current response has gone out."""
    def _go():
        logging.shutdown()
        os._exit(0)
    threading.Timer(delay, _go).start()


def restart(delay: float = 1.0) -> None:
    if not available():
        raise RuntimeError("這個安裝方式不能自動重新啟動")
    log.warning("restarting: a new copy starts after this one exits")
    detached_powershell(restart_script(os.getpid()))
    exit_soon(delay)
