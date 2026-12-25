"""
Face recognition: index characters' videos, then suggest a name for an unfiled
video. GPU-only by design — without CUDA the feature reports itself unavailable
and the UI disables it (CPU inference is far too slow for whole libraries).
"""
from __future__ import annotations

import sqlite3
import logging
import threading
import time
from pathlib import Path
from datetime import datetime, timezone
from collections import defaultdict
from typing import List, Optional, Callable

from .aideps import missing_reason

log = logging.getLogger("vam.faces")

SAMPLE_PCTS = [0.08, 0.20, 0.35, 0.50, 0.65, 0.80, 0.92]
MIN_FACE_PX = 60
MATCH_THRESH = 0.28

_face_app = None            # lazily-created insightface app
_deps_error: Optional[str] = None


# ── capability probing ───────────────────────────────────────────────────────

def preload_cuda() -> None:
    """Put the pip-installed CUDA/cuDNN DLLs on the search path.

    Without this, onnxruntime-gpu on Windows cannot find the DLLs that ship in
    the `nvidia-*` CUDA wheels, and **every session silently falls back to the
    CPU** — no exception, no warning, and `get_available_providers()` still
    lists CUDA because that reports what the build supports, not what a session
    managed to load. Measured here: all five buffalo_l models reported
    `CPUExecutionProvider` while the settings page said the GPU was in use.

    Idempotent and safe to call on a machine with no GPU; older onnxruntime
    releases have no such function, hence the guard.
    """
    try:
        import onnxruntime as ort
        if hasattr(ort, "preload_dlls"):
            ort.preload_dlls()
    except Exception as e:                  # never block the CPU path
        log.info("preload_dlls 沒有生效（%s），將以 CPU 執行", e.__class__.__name__)


def probe() -> dict:
    """What the server can actually do — drives the UI's enabled/disabled state.

    `gpu` keeps its old meaning — the build offers CUDA — because it is what
    `_require_faces()` gates on, and the feature demonstrably works on the CPU
    (measured: the same speed, see `preload_cuda`). Turning a working-but-slow
    setup into a hard 503 would be a worse bug than the one being fixed.

    `applied` is the new, honest field: what a real session actually got. The
    page used to infer GPU from `get_available_providers()`, which lists CUDA
    on any onnxruntime-gpu install — so it claimed acceleration while all five
    models ran on the CPU.
    """
    info = {"deps": False, "gpu": False, "providers": [], "applied": "",
            "accelerated": False, "reason": ""}
    try:
        import onnxruntime as ort      # noqa: F401
        import insightface             # noqa: F401
        import cv2                     # noqa: F401
        info["deps"] = True
        info["providers"] = list(ort.get_available_providers())
        info["gpu"] = any("CUDA" in p or "Tensorrt" in p
                          for p in info["providers"])
        preload_cuda()
        # Only a session answers this honestly. det_10g is already on disk with
        # buffalo_l, so this costs no download.
        info["applied"] = _applied(ort)
        info["accelerated"] = "CUDA" in info["applied"] \
            or "Tensorrt" in info["applied"]
        if not info["gpu"]:
            info["reason"] = "未偵測到 CUDA GPU，人臉辨識已停用"
        elif info["applied"] and not info["accelerated"]:
            info["reason"] = "CUDA 無法載入，人臉功能正以 CPU 執行"
    except Exception as e:
        info["reason"] = missing_reason(e)
    return info


_got = ("", 0.0)                 # what a session last got, and when
_got_lock = threading.Lock()


def _applied(ort) -> str:
    """The provider a real session gets; "" when the model is not here yet.

    Remembered: every page load and every face match asks, and each answer
    loaded a model onto the GPU to throw it away again (0.1–0.2 s). CUDA, once
    given, stays; the CPU is asked about again after a minute, because a full
    GPU or a driver update can be the reason.
    """
    global _got
    with _got_lock:
        name, at = _got
        if name and ("CPU" not in name or time.monotonic() - at < 60):
            return name
        try:
            det = (Path.home() / ".insightface" / "models" / "buffalo_l"
                   / "det_10g.onnx")
            if not det.exists():
                return ""
            s = ort.InferenceSession(
                str(det), providers=["CUDAExecutionProvider",
                                     "CPUExecutionProvider"])
            name = s.get_providers()[0]
        except Exception:
            name = "CPUExecutionProvider"
        _got = (name, time.monotonic())
        return name


def available() -> bool:
    p = probe()
    return p["deps"] and p["gpu"]


# ── model ────────────────────────────────────────────────────────────────────

def get_face_app():
    global _face_app
    if _face_app is None:
        preload_cuda()              # must precede the first session, see above
        from insightface.app import FaceAnalysis
        log.info("loading buffalo_l model")
        _face_app = FaceAnalysis(
            name="buffalo_l",
            providers=["CUDAExecutionProvider", "CPUExecutionProvider"])
        _face_app.prepare(ctx_id=0, det_size=(640, 640))
        got = [(t, m.session.get_providers()[0])
               for t, m in _face_app.models.items()
               if getattr(m, "session", None)]
        log.info("model loaded: %s", ", ".join(f"{t}={p}" for t, p in got))
    return _face_app


# ── database ─────────────────────────────────────────────────────────────────

_SCHEMA = """
CREATE TABLE IF NOT EXISTS face_index (
    id          INTEGER PRIMARY KEY,
    person_name TEXT NOT NULL,
    video_path  TEXT NOT NULL,
    embedding   BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_person ON face_index(person_name);
CREATE TABLE IF NOT EXISTS processed_videos (
    video_path  TEXT PRIMARY KEY,
    person_name TEXT NOT NULL,
    indexed_at  TEXT NOT NULL
);
"""


def open_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.executescript(_SCHEMA)
    conn.commit()
    return conn


def stats(db_path: Path) -> dict:
    if not db_path.exists():
        return {"persons": 0, "embeddings": 0}
    conn = open_db(db_path)
    try:
        persons = conn.execute(
            "SELECT COUNT(DISTINCT person_name) FROM face_index").fetchone()[0]
        embs = conn.execute("SELECT COUNT(*) FROM face_index").fetchone()[0]
        return {"persons": persons, "embeddings": embs}
    finally:
        conn.close()


# ── embeddings ───────────────────────────────────────────────────────────────

def extract_embeddings(video: Path) -> list:
    import cv2
    import numpy as np   # noqa: F401
    fa = get_face_app()
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        return []
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    if total <= 0:
        cap.release()
        return []
    out = []
    for pct in SAMPLE_PCTS:
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(total * pct))
        ok, frame = cap.read()
        if not ok:
            continue
        faces = fa.get(frame)
        if not faces:
            continue
        best = max(
            (f for f in faces
             if (f.bbox[2] - f.bbox[0]) >= MIN_FACE_PX
             and (f.bbox[3] - f.bbox[1]) >= MIN_FACE_PX
             and f.embedding is not None),
            key=lambda f: (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]),
            default=None)
        if best is not None:
            out.append(best.embedding.copy())
    cap.release()
    return out


def _blob(e):
    import numpy as np
    return e.astype(np.float32).tobytes()


def _unblob(b):
    import numpy as np
    return np.frombuffer(b, dtype=np.float32)


def _cos(a, b) -> float:
    import numpy as np
    n = np.linalg.norm(a) * np.linalg.norm(b)
    return float(np.dot(a, b) / n) if n > 1e-8 else 0.0


# ── indexing / matching ──────────────────────────────────────────────────────

def processed_paths(db_path: Path) -> set:
    """normcase'd paths of every video already looked at (with or without a
    face found) — what an index run skips."""
    import os
    if not db_path.exists():
        return set()
    conn = open_db(db_path)
    try:
        return {os.path.normcase(r[0]) for r in
                conn.execute("SELECT video_path FROM processed_videos")}
    finally:
        conn.close()


def index_folders(db_path: Path, folders, progress: Optional[Callable] = None,
                  stop_at: Optional[float] = None) -> dict:
    """Index every video not looked at yet. Incremental and stoppable.

    `folders` is {person: path} or a list of (person, path) — a list because
    one person can have a folder on more than one drive. The whole list of
    what is left is gathered first, so the progress has a total to count
    against (the walk is seconds; each video is about 4 s).

    Checked before every video, so a stop takes effect within one video:
    `progress.cancelled` (the job's stop button) and `stop_at` (an epoch time
    — a schedule's end of window). What is done stays done either way; the
    next run starts with what is left.
    """
    import os
    import time
    from .media import scan_videos_with_stat
    items = folders.items() if isinstance(folders, dict) else folders
    seen = processed_paths(db_path)
    todo = []
    for person, folder in items:
        root = Path(folder)
        if not root.exists():
            continue
        for video, _s, _m in scan_videos_with_stat(root):
            if os.path.normcase(str(video)) not in seen:
                todo.append((person, video))

    out = {"indexed": 0, "processed": 0, "no_face": 0, "total": len(todo),
           "seconds": 0.0, "stopped": None}
    if not todo:
        return out
    conn = open_db(db_path)
    t0 = time.time()
    try:
        for n, (person, video) in enumerate(todo):
            if progress is not None and getattr(progress, "cancelled", False):
                out["stopped"] = "cancelled"
                break
            if stop_at and time.time() >= stop_at:
                out["stopped"] = "deadline"
                break
            if progress:
                el = time.time() - t0
                progress({"person": person, "file": video.name, "done": n,
                          "total": len(todo), "indexed": out["indexed"],
                          "sec": round(el / n, 2) if n else None})
            embs = extract_embeddings(video)
            for e in embs:
                conn.execute(
                    "INSERT INTO face_index (person_name, video_path, embedding) "
                    "VALUES (?,?,?)", (person, str(video), _blob(e)))
            conn.execute(
                "INSERT OR REPLACE INTO processed_videos "
                "(video_path, person_name, indexed_at) VALUES (?,?,?)",
                (str(video), person, datetime.now(timezone.utc).isoformat()))
            conn.commit()
            out["processed"] += 1
            if embs:
                out["indexed"] += 1
            else:
                out["no_face"] += 1
    finally:
        conn.close()
        out["seconds"] = round(time.time() - t0, 1)
    return out


def index_single(db_path: Path, person: str, video: Path) -> int:
    """Index one video (used right after archiving). Returns embeddings added."""
    conn = open_db(db_path)
    try:
        already = conn.execute(
            "SELECT 1 FROM processed_videos WHERE video_path=?",
            (str(video),)).fetchone()
        if already:
            return 0
        embs = extract_embeddings(video)
        for e in embs:
            conn.execute(
                "INSERT INTO face_index (person_name, video_path, embedding) "
                "VALUES (?,?,?)", (person, str(video), _blob(e)))
        conn.execute(
            "INSERT OR REPLACE INTO processed_videos "
            "(video_path, person_name, indexed_at) VALUES (?,?,?)",
            (str(video), person, datetime.now(timezone.utc).isoformat()))
        conn.commit()
        return len(embs)
    finally:
        conn.close()


def rename_video(db_path: Path, old: Path, new: Path) -> int:
    """Repoint the index after a file is converted or moved.

    The embeddings stay valid — the pictures inside the file are the same —
    so this is a path update, not a reason to re-run recognition.
    """
    if not db_path.exists():
        return 0
    conn = open_db(db_path)
    try:
        n = conn.execute("UPDATE face_index SET video_path = ? WHERE video_path = ?",
                         (str(new), str(old))).rowcount
        conn.execute("UPDATE processed_videos SET video_path = ? WHERE video_path = ?",
                     (str(new), str(old)))
        conn.commit()
        return n
    except Exception:
        log.exception("could not repoint the face index %s -> %s", old, new)
        return 0
    finally:
        conn.close()


def forget_video(db_path: Path, video: Path) -> int:
    """Drop a deleted video's embeddings so it stops skewing future matches."""
    if not db_path.exists():
        return 0
    conn = open_db(db_path)
    try:
        n = conn.execute("DELETE FROM face_index WHERE video_path = ?",
                         (str(video),)).rowcount
        conn.execute("DELETE FROM processed_videos WHERE video_path = ?",
                     (str(video),))
        conn.commit()
        return n
    except Exception:
        log.exception("could not remove %s from the face index", video)
        return 0
    finally:
        conn.close()


def match(db_path: Path, video: Path, top_n: int = 5) -> list:
    import numpy as np
    if not db_path.exists():
        return []
    q = extract_embeddings(video)
    if not q:
        return []
    conn = open_db(db_path)
    try:
        rows = conn.execute(
            "SELECT person_name, embedding FROM face_index").fetchall()
    finally:
        conn.close()
    if not rows:
        return []

    scores = defaultdict(list)
    for person, blob in rows:
        db_emb = _unblob(blob)
        for qe in q:
            scores[person].append(_cos(qe, db_emb))

    ranked = sorted(
        ((p, float(np.mean(sorted(v, reverse=True)[:5]))) for p, v in scores.items()),
        key=lambda x: x[1], reverse=True)

    return [{"name": p, "score": round(s, 3),
             "confidence": round(min(100.0, max(0.0,
                 (s - MATCH_THRESH) / (1 - MATCH_THRESH) * 100)), 1)}
            for p, s in ranked[:top_n] if s >= MATCH_THRESH]
