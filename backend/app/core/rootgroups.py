"""Default category per archive root (設定 → 歸檔根目錄, 2026-11-24).

A root can name one sidebar category; every character folder under it that
the user has not placed anywhere goes into that category. The rules are the
user's (2026-11-24):

  1. **Manual wins.** A character listed in a category stays there, whatever
     its root says — the library already has deliberate exceptions (two
     WEB CAM performers live under Social Media_歐美).
  2. **未分類 can be chosen too.** Moving a character to 未分類 by hand is a
     manual choice, so it is remembered (`sidebar_unsorted`) and the root's
     default no longer applies to it.
  3. **Disagreeing roots are the user's call.** A character whose folders sit
     under roots with *different* defaults is not guessed at: it stays in
     未分類 and is reported as a conflict until the user picks one. Roots
     with no default do not count — one default and one blank is not a
     disagreement.
  4. **Applied, not written.** The default is worked out every time the
     groups are read, so the 一百多位 characters already in 未分類 pick it up
     at once, and changing a root's default later moves them along with it.
     Nothing is copied into `sidebar_groups`.
  5. **Chosen from a list, never matched by name.** A root called `JAV` does
     not fall into a category called `JAV` by itself.

Pure: the caller supplies the character list and the settings.
"""
from __future__ import annotations

import os
from typing import Dict, Iterable, List, Optional, Tuple


def key(path) -> str:
    """Comparison form of a folder: case, separators and a trailing slash do
    not matter (`H:\\TikTok\\` is `h:\\tiktok`)."""
    s = os.path.normcase(os.path.normpath(str(path)))
    return s.rstrip("\\/") or s


def clean(raw, roots: Iterable[str], order: Iterable[str]) -> Dict[str, str]:
    """Keep the entries that name a configured root and an existing category.

    Stored under the root's own spelling from the archive root list, so the
    settings page finds its row again. A root removed from the list, or a
    category deleted, leaves no entry behind.
    """
    if not isinstance(raw, dict):
        return {}
    by_key = {key(r): r for r in roots if r and str(r).strip()}
    groups = set(order)
    out = {}
    for r, g in raw.items():
        if not isinstance(g, str) or g not in groups:
            continue
        root = by_key.get(key(r))
        if root is not None:
            out[root] = g
    return out


def rename(root_groups: Dict[str, str], renames) -> Dict[str, str]:
    """Follow a category rename (`{old: new}`) so the default is not lost."""
    if not isinstance(renames, dict) or not renames:
        return dict(root_groups)
    return {r: renames.get(g, g) for r, g in root_groups.items()}


def resolve(chars: Iterable[Tuple[str, List[str]]],
            root_groups: Dict[str, str],
            manual: Dict[str, List[str]],
            order: List[str],
            unsorted: Iterable[str] = (),
            aliases: Optional[Dict[str, str]] = None) -> dict:
    """Effective membership.

    `chars` is `[(name, [folder, ...])]`; a folder's root is its parent.
    `aliases` maps other spellings of a root (as resolved, e.g. a mapped
    drive's UNC share) to the configured one, so either form is recognised.

    Returns
      groups     {category: [name, ...]} — manual first, then the defaults
      defaults   {name: category} for every character with one agreed default
                 (manual or not: the UI offers "back to the root's default")
      conflicts  {name: [{"root", "group"}, ...]} roots that disagree
      auto       [name, ...] the characters placed by a default
    """
    by_key = {key(r): g for r, g in root_groups.items()}
    for other, root in (aliases or {}).items():
        g = root_groups.get(root)
        if g is not None:
            by_key.setdefault(key(other), g)

    placed = {n for g in order for n in manual.get(g, [])}
    keep_out = set(unsorted) | placed
    groups = {g: list(manual.get(g, [])) for g in order}
    defaults, conflicts, auto = {}, {}, []
    for name, paths in chars:
        seen = []                               # (root, group), one per root
        for p in paths:
            parent = os.path.dirname(os.path.normpath(str(p)))
            g = by_key.get(key(parent))
            if g is not None and all(key(parent) != key(r) for r, _ in seen):
                seen.append((parent, g))
        distinct = {g for _, g in seen}
        if len(distinct) > 1:
            conflicts[name] = [{"root": r, "group": g} for r, g in seen]
            continue
        if not distinct:
            continue
        g = distinct.pop()
        defaults[name] = g
        if name not in keep_out and g in groups:
            groups[g].append(name)
            auto.append(name)
    return {"groups": groups, "defaults": defaults,
            "conflicts": conflicts, "auto": auto}
