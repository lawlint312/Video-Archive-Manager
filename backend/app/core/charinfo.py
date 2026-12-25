"""What the character list shows of each folder, remembered between requests.

`/api/characters` opened every character's `person_info.json` on the NAS, and
looked for the avatar and the cover, each time a page asked — 0.9 s typically,
several times that behind other traffic (274 slow-request lines by
2026-12-25). Almost none of it changes between two requests.

The *folders* are never answered from here: `media.list_characters` lists the
roots every time (~50 ms for all 33), so a new, renamed or removed folder, and
whose roots an account may see, are always as of now. Only what is inside a
folder is remembered, and it is read again when

  * the folder's modification time changed — a file directly in it was added,
    removed or renamed (a cover dropped in with Explorer). Asked of the
    folder itself, one stat each: the time that comes free with listing its
    parent missed 20 of 40 changes on NTFS, which writes it there late, and
    the stat none (0.09 ms each on a local disk);
  * VAM wrote its `person_info.json` (`forget`, called by the writers);
  * VAM moved or deleted files (`recheck`) — only whether the avatar is still
    there, which may be in a subfolder and leave the time above alone;
  * it is over a minute old: answered as it is, and read again behind the
    scenes. That covers the one thing nothing above sees, a
    `person_info.json` edited in place by another program; it shows on the
    next load.

In memory only: a restart reads everything once.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from pathlib import Path
from typing import Optional

from . import media

log = logging.getLogger("vam")

FRESH = 60.0

_lock = threading.Lock()
_seen: dict = {}            # folder key → _Entry
_forgot: dict = {}          # folder key → tick of the last forget()
_tick = 0
_files_gen = 0              # bumped by recheck()
_refreshing = False


class _Entry:
    __slots__ = ("mtime", "at", "gen", "photo", "data")

    def __init__(self, mtime, at, gen, photo, data):
        self.mtime, self.at, self.gen = mtime, at, gen
        self.photo, self.data = photo, data


def _key(folder) -> str:
    return os.path.normcase(str(folder))


def _read(folder: Path, name: str) -> tuple:
    """(chosen photo as stored, what the list shows) — from the folder itself."""
    info = media.load_person_info(folder)
    photo = info.get("profile_photo", "")
    out = {"avatar": None,
           "avatar_pos": info.get("profile_photo_pos") or {"x": 50, "y": 50, "zoom": 1},
           # free of charge here (person_info is already open) and it lets the
           # sidebar find 星川優子 when you type "Yuko Hoshikawa"
           "aliases": [a for a in info.get("aliases", []) if str(a).strip()],
           # Also free, and it is what makes tags worth having: the home grid
           # can filter on them and the editor can offer every tag already in
           # use, without a second endpoint. Links are dropped -- nobody
           # filters characters by a URL.
           "tags": media.split_tags(info.get("tags"))[0],
           "poster": None}
    if photo and (folder / photo).exists():
        out["avatar"] = str(folder / photo)
    # Fallback picture for the ones with no chosen 大頭照. Only looked for when
    # there is no avatar — it can never win, so scanning anyway would be a
    # pointless scandir each. Always returned regardless of any group setting:
    # whether to *use* it is the frontend's decision, and making the answer
    # depend on group settings would mean a settings change silently
    # invalidating a response nothing re-fetches.
    if not out["avatar"]:
        fp = media.folder_poster(folder, name)
        if fp is not None:
            out["poster"] = str(fp)
    return photo, out


def _load(folder: Path, name: str, mtime) -> dict:
    k = _key(folder)
    with _lock:
        began, gen = _tick, _files_gen
    photo, data = _read(folder, name)
    with _lock:
        # written while this was reading: may be the old content, so the
        # answer is used once and not kept
        if mtime is not None and _forgot.get(k, 0) <= began:
            _seen[k] = _Entry(mtime, time.monotonic(), gen, photo, data)
    return data


def _photo_still_right(folder: Path, e: _Entry) -> bool:
    return not e.photo or (folder / e.photo).exists() == bool(e.data["avatar"])


def _changed_at(folder: Path):
    try:
        return os.stat(folder).st_mtime_ns
    except OSError:
        return None                     # read it, and remember nothing


def attach(chars: list) -> None:
    """Add avatar, avatar_pos, aliases, tags and poster to each character."""
    old = []
    for c in chars:
        folder = Path(c["path"])
        mtime = _changed_at(folder)     # before reading: a change after it shows
        with _lock:
            e, gen = _seen.get(_key(folder)), _files_gen
        if e and mtime is not None and e.mtime == mtime:
            if e.gen == gen or _photo_still_right(folder, e):
                e.gen = gen
                c.update(e.data)
                if time.monotonic() - e.at > FRESH:
                    old.append((folder, c["name"], mtime))
                continue
        c.update(_load(folder, c["name"], mtime))
    if old:
        _refresh_later(old)


def _refresh_later(items: list) -> None:
    global _refreshing
    with _lock:
        if _refreshing:
            return
        _refreshing = True

    def run():
        global _refreshing
        try:
            with media.LIBRARY_WALK:    # not alongside the count and search walks
                for folder, name, mtime in items:
                    _load(folder, name, mtime)
        except Exception:
            log.exception("character details refresh failed")
        finally:
            with _lock:
                _refreshing = False
    threading.Thread(target=run, daemon=True).start()


def forget(folder) -> None:
    """This folder's `person_info.json` was just written."""
    global _tick
    k = _key(folder)
    with _lock:
        _tick += 1
        _forgot[k] = _tick
        _seen.pop(k, None)


def recheck() -> None:
    """Files moved or went: an avatar may have been one of them."""
    global _files_gen
    with _lock:
        _files_gen += 1


def forget_all() -> None:
    """For the tests."""
    global _tick
    with _lock:
        _tick += 1
        _seen.clear()
