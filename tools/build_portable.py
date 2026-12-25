"""Build the Windows portable package: unzip, double-click start.bat.

Nothing to install, no administrator rights, no PATH or registry changes:

    VAM-<version>-windows-x64\\
    ├── start.bat, stop.bat, status.bat, start-*-hidden.vbs …
    ├── python\\     the embeddable Python + every package (Pillow included)
    ├── ffmpeg\\     ffmpeg.exe / ffprobe.exe 8.x and their DLLs
    ├── backend\\app, frontend\\dist, VERSION, README*, LICENSE
    ├── licenses\\   Python, FFmpeg, every pip package
    ├── wheels\\     insightface built for cp311, so 設定 → AI 功能 compiles nothing
    └── 使用說明.txt

run-server.bat finds python\\ and ffmpeg\\ next to itself and puts them first on
PATH; without them (a normal install) nothing changes. data\\ is created on
the first start, next to start.bat; 設定 → 更新 swaps the program folders and
leaves data\\, cache\\ and ai-packages\\ alone (core/updater.py).

Usage (from the project root):

    python tools/build_portable.py                       # from this working tree
    python tools/build_portable.py --src local/public-build   # a release
    python tools/build_portable.py --src local/public-build --installer
        # also VAM-<version>-windows-x64-setup.exe (Inno Setup 6: tools/installer/vam.iss)

Must run on Python 3.11 for the wheel to match the package's Python.

A release must be built from the public export: it is the copy whose names
have been replaced (CLAUDE.md, "公開版"). The working tree is for trying it out.

Downloads are cached in local/portable/downloads/. Python is pinned by hash;
FFmpeg is BtbN's "latest" 8.1 build — the same one the Docker image uses — so
its hash is recorded in licenses/THIRD-PARTY.txt instead.

Not included: MP4Box (GPAC ships an installer only; frame-timing repair is
optional and the first-run page says how to add it) and the AI packages
(~10 GB).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from email.parser import Parser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "local" / "portable"
CACHE = OUT / "downloads"

PY_VER = "3.11.9"          # the last 3.11 with Windows binaries; what VAM is developed on
PY_URL = f"https://www.python.org/ftp/python/{PY_VER}/python-{PY_VER}-embed-amd64.zip"
PY_SHA256 = "009d6bf7e3b2ddca3d784fa09f90fe54336d5b60f0e0f305c37f400bf83cfd3b"
FFMPEG_URL = ("https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/"
              "ffmpeg-n8.1-latest-win64-gpl-shared-8.1.zip")

# what a user needs; the rest of the repo (tests, sources, dev scripts) stays out
ROOT_FILES = ["VERSION", "LICENSE", "SECURITY.md", "README.md", "README.en.md",
              "README.zh-CN.md", "README-startup.txt", "start.bat", "start-lan.bat",
              "run-server.bat", "stop.bat", "status.bat", "start-hidden.vbs",
              "start-lan-hidden.vbs", "tools/needs_build.py",
              "backend/requirements.txt", "backend/requirements-ai.txt"]
# cmd.exe and wscript read these; give them Windows line endings
CRLF = (".bat", ".vbs", ".txt")

GUIDE = """\
Video Archive Manager {version}（Windows 免安裝版）
====================================================

開始使用
  1. 把整個資料夾放到你要的位置（例如 D:\\VAM）。
     不要在壓縮檔裡直接執行，要先「全部解壓縮」。
  2. 點兩下 start.bat，瀏覽器會自動打開 http://localhost:8301/
  3. 第一次會請你建立管理員帳號，接著設定兩步驟驗證（手機上的驗證 App）。
  4. 到「設定 → 資料夾與瀏覽」加入你的收藏資料夾與待分類資料夾。

  Python 與 FFmpeg 已經在這個資料夾裡，不必另外安裝，也不會改動系統設定。
  你的帳號、設定與記錄檔都在 data\\ 資料夾。

其他
  停止              stop.bat
  有沒有在跑        status.bat
  手機、平板也要連   start-lan.bat
  開機自動啟動       見 README-startup.txt
  更新到新版         把新版解壓縮到同一個資料夾、覆蓋舊檔（data\\ 會保留）
  影格時序修復（選用）需要 GPAC：winget install GPAC.GPAC
  人臉辨識、人物偵測  見 README.md 的「AI 功能」

  若 Windows 提示「已封鎖」或「無法辨識的應用程式」：在壓縮檔上按右鍵 → 內容 →
  勾選「解除封鎖」→ 確定，再解壓縮一次。


Getting started (English)
  1. Extract the whole folder somewhere permanent (e.g. D:\\VAM) — do not run it
     from inside the zip.
  2. Double-click start.bat; your browser opens http://localhost:8301/
  3. Create the administrator account, then set up two-factor sign-in.
  4. Add your library and inbox folders in Settings → Folders & browsing.
  Python and FFmpeg are included; nothing is installed on the system. Your data
  is in data\\. To update, extract the new version over this folder.


开始使用（简体中文）
  1. 把整个文件夹解压到固定位置（例如 D:\\VAM），不要在压缩包里直接运行。
  2. 双击 start.bat，浏览器会自动打开 http://localhost:8301/
  3. 首次启动会请你创建管理员账号，接着设置两步验证。
  4. 到「设置 → 文件夹与浏览」添加收藏文件夹与待分类文件夹。
  已自带 Python 与 FFmpeg，无需另外安装，也不会改动系统设置。数据都在 data\\。
  更新时把新版解压到同一个文件夹覆盖即可。
"""


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(url: str, want: str | None = None) -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    dst = CACHE / url.rsplit("/", 1)[1]
    if not dst.exists():
        print(f"  downloading {url}")
        tmp = dst.with_suffix(dst.suffix + ".part")
        with urllib.request.urlopen(url, timeout=120) as r, open(tmp, "wb") as f:
            shutil.copyfileobj(r, f, 1 << 20)
        tmp.replace(dst)
    got = sha256(dst)
    if want and got != want:
        dst.unlink()
        sys.exit(f"{dst.name}: SHA-256 {got}, expected {want} — deleted, not used")
    return dst


def copy_text(src: Path, dst: Path):
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.suffix.lower() in CRLF:
        data = src.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        dst.write_bytes(data)
    else:
        shutil.copy2(src, dst)


def python_runtime(stage: Path):
    z = fetch(PY_URL, PY_SHA256)
    py = stage / "python"
    with zipfile.ZipFile(z) as f:
        f.extractall(py)
    # The ._pth file *is* sys.path for the embeddable Python (PYTHONPATH and
    # the current directory are ignored), so the app's folder is listed here.
    pth = next(py.glob("python3*._pth"))
    # ..\ai-packages: where Settings → AI 功能 installs (core/aiinstall.py),
    # outside python\ so an update, which replaces python\, keeps it. Ahead of
    # Lib\site-packages: pip resolved it as one set, so its numpy wins.
    pth.write_text("\r\n".join([f"python{PY_VER.replace('.', '')[:3]}.zip", ".",
                                "..\\ai-packages", "Lib\\site-packages", "..\\backend",
                                "import site", ""]),
                   encoding="utf-8")
    return py


def packages(py: Path, src: Path):
    site = py / "Lib" / "site-packages"
    cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check",
           "--target", str(site), "--only-binary=:all:", "--platform", "win_amd64",
           "--python-version", "3.11", "--implementation", "cp", "--abi", "cp311",
           "-r", str(src / "backend" / "requirements.txt"), "Pillow",
           # pip itself: Settings → AI 功能 installs with it (core/aiinstall.py)
           "pip"]
    print("  pip install (win_amd64, cp311) …")
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
    shutil.rmtree(site / "bin", ignore_errors=True)       # console scripts: unused
    out = []
    for meta in sorted(site.glob("*.dist-info/METADATA")):
        m = Parser().parsestr(meta.read_text(encoding="utf-8", errors="replace"))
        lic = m.get("License-Expression") or ""
        if not lic or len(lic) > 80:
            lic = next((c.split("::")[-1].strip() for c in m.get_all("Classifier") or []
                        if c.startswith("License ::")), "") or (m.get("License") or "")[:80]
        out.append((m["Name"], m["Version"], lic.strip() or "see its dist-info"))
    return out


def ffmpeg(stage: Path):
    z = fetch(FFMPEG_URL)
    dst = stage / "ffmpeg"
    dst.mkdir()
    version = ""
    with zipfile.ZipFile(z) as f:
        for n in f.namelist():
            base = n.rsplit("/", 1)[-1]
            if "/bin/" in n and base and base != "ffplay.exe":
                (dst / base).write_bytes(f.read(n))
            elif n.endswith("/LICENSE.txt") and n.count("/") == 1:
                (stage / "licenses").mkdir(exist_ok=True)
                (stage / "licenses" / "FFmpeg-LICENSE.txt").write_bytes(f.read(n))
    r = subprocess.run([str(dst / "ffmpeg.exe"), "-hide_banner", "-version"],
                       capture_output=True, text=True, errors="replace")
    version = (r.stdout.splitlines() or [""])[0]
    if " version n8." not in version and " version 8." not in version:
        sys.exit(f"ffmpeg is not 8.x: {version!r}")
    return version, sha256(z)


INSIGHTFACE = "insightface==0.7.3"     # the pin in requirements-ai.txt
WHEELS = OUT / "wheels"


def wheels(stage: Path):
    """insightface ships only a source archive, and compiling it on Windows needs
    Microsoft C++ Build Tools — the one step of the AI install a user could
    not do from the settings page. Built here once (this machine has the
    tools), cached in local/portable/wheels/, carried in wheels\\."""
    if sys.version_info[:2] != (3, 11):
        sys.exit(f"run this with Python 3.11 (the package's), not {sys.version.split()[0]}")
    have = sorted(WHEELS.glob("insightface-0.7.3-cp311-cp311-win_amd64.whl"))
    if not have:
        print("  building the insightface wheel (needs C++ Build Tools) …")
        WHEELS.mkdir(parents=True, exist_ok=True)
        subprocess.run([sys.executable, "-m", "pip", "wheel", "--no-deps", "--no-cache-dir",
                        "-w", str(WHEELS), INSIGHTFACE], check=True)
        have = sorted(WHEELS.glob("insightface-0.7.3-cp311-cp311-win_amd64.whl"))
        if not have:
            sys.exit("the insightface wheel was not built")
    (stage / "wheels").mkdir()
    shutil.copy2(have[0], stage / "wheels" / have[0].name)
    return have[0].name, sha256(have[0])


ISCC_PLACES = [Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
               Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Inno Setup 6" / "ISCC.exe",
               Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Inno Setup 6" / "ISCC.exe"]


def installer(stage: Path, version: str):
    """The same folder as an installer (tools/installer/vam.iss)."""
    iscc = shutil.which("ISCC") or next((str(p) for p in ISCC_PLACES if p.is_file()), None)
    if not iscc:
        sys.exit("Inno Setup 6 is not installed (winget install JRSoftware.InnoSetup)")
    iss = ROOT / "tools" / "installer" / "vam.iss"
    icon = OUT / "vam.ico"
    make_icon(icon)
    print("  Inno Setup …")
    subprocess.run([iscc, "/Qp", f"/DAppVersion={version}", f"/DSourceDir={stage}",
                    f"/DOutputDir={OUT}", f"/DIconFile={icon}",
                    f"/DOutputName=VAM-{version}-windows-x64-setup", str(iss)], check=True)
    return OUT / f"VAM-{version}-windows-x64-setup.exe"


def make_icon(dst: Path):
    from PIL import Image
    # the 180 px favicon is the largest square mark; 256 is resampled from it
    im = Image.open(ROOT / "frontend" / "public" / "favicon-180.png").convert("RGBA")
    im.resize((256, 256), Image.LANCZOS).save(
        dst, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])


def frontend(src: Path):
    dist = src / "frontend" / "dist"
    if not (dist / "index.html").exists():
        print("  building the frontend …")
        npm = shutil.which("npm") or sys.exit("frontend/dist is missing and npm is not installed")
        subprocess.run([npm, "ci"], cwd=src / "frontend", check=True)
        subprocess.run([npm, "run", "build"], cwd=src / "frontend", check=True)
    return dist


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=str(ROOT),
                    help="project tree to package (a release: local/public-build)")
    ap.add_argument("--installer", action="store_true",
                    help="also build the setup .exe with Inno Setup 6")
    a = ap.parse_args()
    src = Path(a.src).resolve()
    version = (src / "VERSION").read_text(encoding="utf-8").strip()
    name = f"VAM-{version}-windows-x64"
    stage = OUT / name
    print(f"{name}  (from {src})")
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)

    py = python_runtime(stage)
    pkgs = packages(py, src)
    ff_version, ff_sha = ffmpeg(stage)
    whl, whl_sha = wheels(stage)

    shutil.copytree(src / "backend" / "app", stage / "backend" / "app",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copytree(frontend(src), stage / "frontend" / "dist")
    for rel in ROOT_FILES:
        if (src / rel).exists():
            copy_text(src / rel, stage / rel)
    (stage / "使用說明.txt").write_bytes(
        GUIDE.format(version=version).replace("\n", "\r\n").encode("utf-8-sig"))

    lic = stage / "licenses"
    lic.mkdir(exist_ok=True)
    shutil.copy2(py / "LICENSE.txt", lic / "Python-LICENSE.txt")
    lines = [f"Third-party software in {name}", "",
             f"Python {PY_VER} (embeddable)  PSF License — licenses/Python-LICENSE.txt",
             f"  {PY_URL}", f"  SHA-256 {PY_SHA256}", "",
             f"FFmpeg — {ff_version}", "  GPL v3 build: licenses/FFmpeg-LICENSE.txt",
             f"  {FFMPEG_URL}", f"  SHA-256 {ff_sha}",
             "  source: https://github.com/FFmpeg/FFmpeg  build scripts: https://github.com/BtbN/FFmpeg-Builds",
             "", "Python packages (python/Lib/site-packages, each with its license in *.dist-info):"]
    lines += [f"  {n} {v}  —  {l}" for n, v, l in pkgs]
    lines += ["", f"wheels/{whl}  MIT (code; its downloadable models are non-commercial research only)",
              f"  built from the PyPI source archive {INSIGHTFACE}; SHA-256 {whl_sha}",
              "  installed only when 設定 → AI 功能 is used, with the other packages of",
              "  backend/requirements-ai.txt (downloaded then, each with its own license)"]
    (lic / "THIRD-PARTY.txt").write_bytes(("\r\n".join(lines) + "\r\n").encode("utf-8"))

    zpath = OUT / f"{name}.zip"
    if zpath.exists():
        zpath.unlink()
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted(stage.rglob("*")):
            if f.is_file():
                z.write(f, f"{name}/{f.relative_to(stage).as_posix()}")
    size = sum(f.stat().st_size for f in stage.rglob("*") if f.is_file())
    info = {"zip": str(zpath), "zip_mb": round(zpath.stat().st_size / 2**20, 1),
            "unpacked_mb": round(size / 2**20, 1), "sha256": sha256(zpath),
            "ffmpeg": ff_version, "python": PY_VER, "packages": len(pkgs)}
    if a.installer:
        exe = installer(stage, version)
        info.update(setup=str(exe), setup_mb=round(exe.stat().st_size / 2**20, 1),
                    setup_sha256=sha256(exe))
    print(json.dumps(info, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
