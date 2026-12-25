"""Install the AI features from the settings page (face recognition, person detection).

Before: `pip install -r backend/requirements-ai.txt` in a console, and on
Windows first Microsoft C++ Build Tools, because insightface has no wheel and
compiles on install. Now: Settings → AI 功能 → one button.

  * the portable package carries `wheels/insightface-0.7.3-cp311-…whl`, built
    by tools/build_portable.py, and pip is pointed at it (`--find-links`), so
    nothing is compiled. A normal install without that folder still compiles,
    as before.
  * it refuses before downloading ~10 GB rather than after: no NVIDIA card, a
    driver older than 580 (the packages are CUDA 13), under NEED_GB free, the
    Docker image (that one is rebuilt with `target: ai` instead), no pip.
  * the person-detection model is fetched from Hugging Face and checked
    against a pinned SHA-256 (the same one Hugging Face publishes).
  * everything pip prints goes to data/logs/<time>_AI_INSTALL.txt; the page
    shows the last line. stdout and stderr are one pipe, read to the end —
    a chatty child on a full pipe hangs (CLAUDE.md).
  * the packages load only in a new process, so it ends with "restart".
  * portable package: into `ai-packages/` next to `python/`, not into
    python/Lib/site-packages — an update replaces `python/` whole and would
    take 10 GB of packages with it. The package's ._pth lists ../ai-packages
    ahead of Lib/site-packages (pip resolved it as one set, its numpy wins).
    Wheels only there: building an sdist inside the embeddable Python is
    something nobody has tried, so it fails at once with the package's name.
"""
from __future__ import annotations

import hashlib
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import Callable, Optional

ROOT = Path(__file__).resolve().parents[3]
REQUIREMENTS = ROOT / "backend" / "requirements-ai.txt"
WHEELS = ROOT / "wheels"
AI_SITE = ROOT / "ai-packages"

MODEL_URL = "https://huggingface.co/Bingsu/adetailer/resolve/main/person_yolov8m-seg.pt"
MODEL_SHA256 = "c8ab26f517173b1fe8342d336a09f443eb61cb08dcbfc78d53fff4c2547ae81e"
DRIVER_MIN = 580        # CUDA 13 (requirements-ai.txt)
NEED_GB = 12            # measured: the packages take ~10 GB once installed


def gpus() -> list:
    """[{name, driver}] from nvidia-smi; [] when there is none (or no driver)."""
    exe = shutil.which("nvidia-smi")
    if not exe and os.name == "nt":
        c = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "nvidia-smi.exe"
        exe = str(c) if c.exists() else None
    if not exe:
        return []
    try:
        r = subprocess.run([exe, "--query-gpu=name,driver_version", "--format=csv,noheader"],
                           capture_output=True, text=True, timeout=20, errors="replace")
    except (OSError, subprocess.SubprocessError):
        return []
    out = []
    for line in (r.stdout or "").splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 2 and parts[0]:
            out.append({"name": parts[0], "driver": parts[1]})
    return out


def _driver_major(v: str) -> int:
    m = re.match(r"(\d+)", v or "")
    return int(m.group(1)) if m else 0


def status(data_dir: Path) -> dict:
    from . import faces, personscan
    f, p = faces.probe(), personscan.probe(data_dir)
    g = gpus()
    free = shutil.disk_usage(ROOT).free
    st = {
        "docker": bool(os.environ.get("VAM_IMAGE")),
        "pip": importlib.util.find_spec("pip") is not None,
        "gpus": g,
        "driver_ok": any(_driver_major(x["driver"]) >= DRIVER_MIN for x in g),
        "free_gb": round(free / 2**30, 1),
        "need_gb": NEED_GB,
        "bundled_wheels": WHEELS.is_dir() and any(WHEELS.glob("insightface-*.whl")),
        "faces": {k: f.get(k) for k in ("deps", "gpu", "accelerated", "reason")},
        "person": {k: p.get(k) for k in ("deps", "model", "gpu", "reason")},
    }
    st["installed"] = bool(f.get("deps") and p.get("deps"))
    st["model"] = bool(p.get("model"))
    st["problems"] = problems(st)
    st["can_install"] = not st["problems"] and not (st["installed"] and st["model"])
    return st


def problems(st: dict) -> list:
    """Why the button cannot be used — server strings, translated by ts()."""
    out = []
    if st["docker"]:
        out.append("Docker 版請把 docker-compose.yml 的 target 改成 ai 後重建")
        return out
    if not st["installed"]:
        if not st["pip"]:
            out.append("這個 Python 沒有 pip，無法安裝套件")
        if not st["gpus"]:
            out.append("找不到 NVIDIA 顯示卡（或沒有安裝驅動程式）")
        elif not st["driver_ok"]:
            out.append(f"顯示卡驅動程式要 {DRIVER_MIN} 版以上（目前 {st['gpus'][0]['driver']}）")
        if st["free_gb"] < NEED_GB:
            out.append(f"硬碟空間不足：需要 {NEED_GB} GB，剩 {st['free_gb']} GB")
    return out


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def portable() -> bool:
    """Running on the portable package's own Python."""
    try:
        return Path(sys.executable).resolve() == (ROOT / "python" / "python.exe").resolve()
    except OSError:
        return False


def pip_command() -> list:
    cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check",
           "--no-input", "--progress-bar", "off", "--prefer-binary",
           "-r", str(REQUIREMENTS)]
    if WHEELS.is_dir():
        cmd += ["--find-links", str(WHEELS)]
    if portable():
        # --upgrade: a second try after a cancelled one finds the folder there
        cmd += ["--target", str(AI_SITE), "--upgrade", "--only-binary=:all:"]
    return cmd


def _pip(progress: Callable, cancelled: Callable, logf) -> None:
    started = time.time()
    proc = subprocess.Popen(pip_command(), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, errors="replace", bufsize=1,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    last = ""
    done = threading.Event()

    def _watch():
        # pip is silent for minutes while torch (2.5 GB) downloads with the
        # progress bar off; a cancel checked only between lines would wait
        while not done.wait(0.5):
            if cancelled():
                proc.kill()
                return
    threading.Thread(target=_watch, daemon=True).start()
    try:
        for line in proc.stdout:
            logf.write(line)
            logf.flush()
            line = line.strip()
            if line:
                last = line
                progress({"step": "packages", "line": last[:200],
                          "elapsed": int(time.time() - started)})
            if cancelled():
                proc.kill()
                break
    finally:
        rc = proc.wait()
        done.set()
    if cancelled():
        raise RuntimeError("已取消")
    if rc != 0:
        raise RuntimeError(f"pip 失敗（代碼 {rc}）：{last}")


def _model(data_dir: Path, progress: Callable, cancelled: Callable, logf) -> None:
    from . import personscan
    dst = personscan.model_path(data_dir)
    dst.parent.mkdir(parents=True, exist_ok=True)
    part = dst.with_suffix(dst.suffix + ".part")
    logf.write(f"\nmodel: {MODEL_URL}\n")
    req = urllib.request.Request(MODEL_URL, headers={"User-Agent": "VAM"})
    with urllib.request.urlopen(req, timeout=60) as r, open(part, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        got = 0
        while True:
            if cancelled():
                break
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
            got += len(chunk)
            progress({"step": "model", "done": got, "total": total})
    if cancelled():
        part.unlink(missing_ok=True)
        raise RuntimeError("已取消")
    digest = _sha256(part)
    if digest != MODEL_SHA256:
        part.unlink(missing_ok=True)
        raise RuntimeError(f"模型檔的 SHA-256 不符（{digest}），已刪除")
    part.replace(dst)
    logf.write(f"model ok: {dst}\n")


def install(data_dir: Path, log_dir: Path, progress: Callable,
            cancelled: Callable[[], bool] = lambda: False) -> dict:
    st = status(data_dir)
    if st["problems"]:
        raise RuntimeError(st["problems"][0])
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / time.strftime("%Y-%m-%d_%H%M_AI_INSTALL.txt")
    with open(log_path, "w", encoding="utf-8") as logf:
        logf.write(" ".join(pip_command()) + "\n\n")
        if not st["installed"]:
            _pip(progress, cancelled, logf)
        if not st["model"]:
            _model(data_dir, progress, cancelled, logf)
    return {"log": str(log_path), "restart": True}
