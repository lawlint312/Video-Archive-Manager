"""New versions: say there is one, and on the Windows package install it.

Check: GitHub's "latest release" of the public repository, at most every
CHECK_EVERY when an administrator has the page open (setting
`update_auto_check`), or when 檢查更新 is pressed. The request carries
nothing about this installation.

Install — only the Windows package (portable zip or installer), the one
layout this code can replace safely:

  1. download the release's `VAM-<v>-windows-x64.zip` into data/update/,
     and refuse it unless its SHA-256 equals the digest GitHub lists for that
     asset (a release without one is offered as a link only)
  2. unpack into data/update/stage/ — every member checked to stay inside —
     and check it: VERSION is the new number, and the files a start needs
     are there
  3. a detached PowerShell (UPDATE_PS) waits for this process to exit, moves
     each top-level item of the old version into data/update/backup/, moves
     the new one in, starts it hidden, and waits up to 90 s for /api/health.
     No answer: stop it, move everything back, start the old one. Either way
     it writes data/update/result.json, which the page reads afterwards. A
     file another program has open is retried, then worked around: whatever
     fails, the script ends with VAM started and a result written.

data\\ (accounts, settings, logs, this folder) and cache\\ are never touched:
only names that exist in the new version are moved.

A git checkout is told to `git pull`; Docker to rebuild; nothing is replaced.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable, Optional

ROOT = Path(__file__).resolve().parents[3]
REPO = "lawlint312/Video-Archive-Manager"
CHECK_EVERY = 12 * 3600
ASSET_SUFFIX = "-windows-x64.zip"
# what a start needs; an archive without them is not a VAM package
REQUIRED = ["VERSION", "run-server.bat", "start-hidden.vbs", "python/python.exe",
            "backend/app/main.py", "frontend/dist/index.html"]
# never replaced: the user's, not the program's
KEEP = ["data", "cache", "ai-packages"]
# the product id in the installer (tools/installer/vam.iss); the updater
# brings its "installed version" in 新增或移除程式 up to date
INSTALLER_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{7C1E5A9B-3D4F-4E8A-9B2C-6A1D0F3E5B74}_is1"


def api_url() -> str:
    # tests point this at a local server
    return os.environ.get("VAM_UPDATE_URL") or \
        f"https://api.github.com/repos/{REPO}/releases/latest"


def parse(v: str) -> tuple:
    m = re.match(r"v?(\d+)\.(\d+)(?:\.(\d+))?$", (v or "").strip())
    return tuple(int(x or 0) for x in m.groups()) if m else ()


def current() -> str:
    try:
        return (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def install_kind() -> str:
    """portable | git | docker | manual — what an update can do here."""
    if os.environ.get("VAM_IMAGE"):
        return "docker"
    if os.name == "nt" and (ROOT / "python" / "python.exe").is_file():
        return "portable"
    if (ROOT / ".git").exists():
        return "git"
    return "manual"


def _load(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def fetch() -> dict:
    req = urllib.request.Request(api_url(), headers={
        "Accept": "application/vnd.github+json", "User-Agent": "VAM-update-check"})
    with urllib.request.urlopen(req, timeout=15) as r:
        data = json.loads(r.read().decode("utf-8"))
    asset = None
    for a in data.get("assets") or []:
        if str(a.get("name", "")).endswith(ASSET_SUFFIX):
            d = str(a.get("digest") or "")
            asset = {"name": a["name"], "url": a.get("browser_download_url", ""),
                     "size": a.get("size", 0),
                     "sha256": d.split(":", 1)[1] if d.startswith("sha256:") else ""}
            break
    return {"tag": data.get("tag_name", ""), "latest": str(data.get("tag_name", "")).lstrip("v"),
            "url": data.get("html_url", ""), "notes": (data.get("body") or "")[:20000],
            "published": data.get("published_at", ""), "asset": asset}


def check(state: Path, force: bool = False, auto: bool = True) -> dict:
    """The newest release as last seen; asks GitHub when due (or forced)."""
    info = _load(state)
    due = time.time() - info.get("checked_at", 0) >= CHECK_EVERY
    if force or (auto and due):
        try:
            info = {**fetch(), "checked_at": time.time(), "error": ""}
        except Exception as e:                    # offline, rate limit, …
            info = {**info, "checked_at": time.time(), "error": f"{e.__class__.__name__}: {e}"}
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    return view(info)


def view(info: dict) -> dict:
    cur = current()
    newer = bool(info.get("latest")) and parse(info["latest"]) > parse(cur)
    kind = install_kind()
    asset = info.get("asset") or None
    return {"current": cur, "kind": kind, "newer": newer,
            "latest": info.get("latest", ""), "tag": info.get("tag", ""),
            "url": info.get("url", ""), "notes": info.get("notes", ""),
            "published": info.get("published", ""), "checked_at": info.get("checked_at", 0),
            "error": info.get("error", ""), "asset": asset,
            "can_apply": newer and kind == "portable" and bool(asset and asset.get("sha256"))}


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _download(url: str, dst: Path, progress: Callable, cancelled: Callable) -> None:
    part = dst.with_suffix(dst.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "VAM-update"})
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
            progress({"step": "download", "done": got, "total": total})
    if cancelled():
        part.unlink(missing_ok=True)
        raise RuntimeError("已取消")
    part.replace(dst)


def unpack(zpath: Path, stage: Path, version: str) -> Path:
    """Extract and check the package; returns its top folder inside `stage`."""
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    base = stage.resolve()
    with zipfile.ZipFile(zpath) as z:
        for m in z.infolist():
            target = (stage / m.filename).resolve()
            if target != base and base not in target.parents:
                raise RuntimeError(f"壓縮檔裡有跑到外面的路徑：{m.filename}")
        z.extractall(stage)
    tops = [p for p in stage.iterdir() if p.is_dir()]
    if len(tops) != 1:
        raise RuntimeError("不是 VAM 的更新檔（最上層應該只有一個資料夾）")
    top = tops[0]
    # the swap moves every top-level name of the package over the old one:
    # one of these would take the user's accounts, cache or AI packages
    for name in KEEP:
        if (top / name).exists():
            raise RuntimeError(f"更新檔裡不應該有 {name}")
    missing = [r for r in REQUIRED if not (top / r).exists()]
    if missing:
        raise RuntimeError(f"更新檔缺少：{'、'.join(missing)}")
    got = (top / "VERSION").read_text(encoding="utf-8").strip()
    if parse(got) != parse(version):
        raise RuntimeError(f"更新檔的版本是 {got}，不是 {version}")
    return top


def prepare(state: Path, work: Path, progress: Callable,
            cancelled: Callable[[], bool] = lambda: False) -> dict:
    """Steps 1–2. Returns what the swap needs."""
    v = view(_load(state))
    if not v["can_apply"]:
        raise RuntimeError("沒有可以自動安裝的新版本")
    a = v["asset"]
    work.mkdir(parents=True, exist_ok=True)
    zpath = work / a["name"]
    if not (zpath.exists() and _sha256(zpath) == a["sha256"]):
        zpath.unlink(missing_ok=True)
        _download(a["url"], zpath, progress, cancelled)
    progress({"step": "verify"})
    digest = _sha256(zpath)
    if digest != a["sha256"]:
        zpath.unlink(missing_ok=True)
        raise RuntimeError(f"下載的檔案 SHA-256 不符（{digest}），已刪除")
    progress({"step": "unpack"})
    top = unpack(zpath, work / "stage", v["latest"])
    return {"from": v["current"], "to": v["latest"], "zip": str(zpath), "stage": str(top)}


def _q(s: str) -> str:
    return "'" + str(s).replace("'", "''") + "'"


# how long the new version has to answer /api/health before the old one is
# put back; a cold start here is 5–15 s (jobfollow.js), the first one after
# an update a little more (Python compiles the new .py files)
HEALTH_WAIT = 90
# how long to keep trying to move or delete something another program has open
RETRY_FOR = 20

UPDATE_PS = r"""
$ErrorActionPreference = 'Stop'
$root = __ROOT__; $stage = __STAGE__; $backup = __BACKUP__; $zip = __ZIP__
$result = __RESULT__; $logf = __LOG__; $port = __PORT__
$old = __OLD__; $new = __NEW__; $regKey = __REGKEY__
function Log($m) {
  try { Add-Content -LiteralPath $logf -Encoding UTF8 -Value ("{0:yyyy-MM-dd HH:mm:ss}  {1}" -f (Get-Date), $m) } catch { }
}
function Done($ok, $msg) {
  Log "result: ok=$ok $msg (not restored: $($stuck.Count))"
  [IO.File]::WriteAllText($result, (@{ ok = $ok; from = $old; to = $new; message = $msg; stuck = $stuck.Count;
    at = (Get-Date).ToString('o') } | ConvertTo-Json), (New-Object Text.UTF8Encoding $false))
}
function StopVam {
  # anything still running from this folder (the server, an ffmpeg it left)
  Get-Process | Where-Object { $_.Path -and $_.Path.StartsWith($root + '\', 'OrdinalIgnoreCase') } |
    Stop-Process -Force -ErrorAction SilentlyContinue
  Start-Sleep -Seconds 1
}
function Healthy {
  try { (Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 "http://127.0.0.1:$port/api/health").StatusCode -eq 200 }
  catch { $false }
}
function Launch { & wscript.exe //B (Join-Path $root 'start-hidden.vbs') }
# Antivirus and the search indexer open new files for a moment; a move or a
# delete that fails then works a second later.
function Again([scriptblock]$do) {
  $end = (Get-Date).AddSeconds(__RETRY__)
  while ($true) {
    try { & $do; return } catch { if ((Get-Date) -ge $end) { throw }; Start-Sleep -Milliseconds 500 }
  }
}
# old items now in $backup, and new items now in $root: rolling back touches
# exactly those. An old item that could not be moved was never replaced — it
# must not be mistaken for a new one and deleted.
$saved = New-Object System.Collections.ArrayList
$placed = New-Object System.Collections.ArrayList
$stuck = New-Object System.Collections.ArrayList
function PutBack($b, $cur) {
  if (-not (Test-Path -LiteralPath $cur)) {
    try { Again { Move-Item -LiteralPath $b -Destination $cur }; return } catch { Log "move back failed: $($_.Exception.Message)" }
  }
  # something in there is still held open: file by file over what is left
  if (-not (Test-Path -LiteralPath $b -PathType Container)) {
    try { Copy-Item -LiteralPath $b -Destination $cur -Force } catch { [void]$stuck.Add($cur) }
    return
  }
  $base = (Get-Item -LiteralPath $b -Force).FullName
  foreach ($f in Get-ChildItem -LiteralPath $base -Recurse -File -Force) {
    $to = Join-Path $cur $f.FullName.Substring($base.Length + 1)
    try {
      [void][IO.Directory]::CreateDirectory((Split-Path -Parent $to))
      Copy-Item -LiteralPath $f.FullName -Destination $to -Force
    } catch { [void]$stuck.Add($to); Log "not restored: $to  $($_.Exception.Message)" }
  }
}
function Rollback {
  foreach ($n in $placed) {
    $cur = Join-Path $root $n
    try { Again { if (Test-Path -LiteralPath $cur) { Remove-Item -LiteralPath $cur -Recurse -Force } } }
    catch { Log "could not remove the new ${n}: $($_.Exception.Message)" }
  }
  foreach ($n in $saved) {
    try { PutBack (Join-Path $backup $n) (Join-Path $root $n) }
    catch { [void]$stuck.Add($n); Log "not restored: $n  $($_.Exception.Message)" }
  }
}

# From here VAM is down. Whatever goes wrong, this must end with it started
# again and a result written: nobody is watching.
Log "update $old -> $new in $root"
try {
  Wait-Process -Id __PID__ -Timeout 60 -ErrorAction SilentlyContinue
  StopVam
  # the previous update's backup; one that cannot be deleted is left behind
  # (and tried again next time) rather than stopping this update
  Get-ChildItem -LiteralPath (Split-Path -Parent $backup) -Directory -Filter 'backup-*' |
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
  try { Again { if (Test-Path -LiteralPath $backup) { Remove-Item -LiteralPath $backup -Recurse -Force } } }
  catch {
    Log "old backup is in use, keeping it: $($_.Exception.Message)"
    $backup = $backup + '-' + (Get-Date -Format 'yyyyMMddHHmmss')
  }
  [void][IO.Directory]::CreateDirectory($backup)
  foreach ($it in Get-ChildItem -LiteralPath $stage -Force) {
    $dst = Join-Path $root $it.Name
    if (Test-Path -LiteralPath $dst) {
      Again { Move-Item -LiteralPath $dst -Destination (Join-Path $backup $it.Name) }
      [void]$saved.Add($it.Name)
    }
    Again { Move-Item -LiteralPath $it.FullName -Destination $dst }
    [void]$placed.Add($it.Name)
  }
} catch {
  $err = $_.Exception.Message
  Log "swap failed: $err"
  Rollback
  Launch
  Done $false "換檔失敗，已換回 ${old}：$err"
  exit 1
}
Log "files swapped ($($placed.Count) items); starting $new"
Launch
$deadline = (Get-Date).AddSeconds(__WAIT__)
while ((Get-Date) -lt $deadline) {
  Start-Sleep -Seconds 2
  if (Healthy) {
    if (Test-Path "Registry::HKEY_CURRENT_USER\$regKey") {
      Set-ItemProperty -Path "Registry::HKEY_CURRENT_USER\$regKey" -Name DisplayVersion -Value $new
    }
    Remove-Item -LiteralPath $zip -Force -ErrorAction SilentlyContinue
    Done $true "已更新到 $new"
    exit 0
  }
}
Log "$new did not answer within __WAIT__ s; rolling back"
try { StopVam } catch { Log "stop failed: $($_.Exception.Message)" }
Rollback
Launch
Done $false "新版 $new 沒有在 __WAIT__ 秒內啟動，已換回 $old"
exit 1
"""


def swap_script(plan: dict, work: Path, log_path: Path, pid: int, port: str,
                wait: int = HEALTH_WAIT, retry: int = RETRY_FOR) -> str:
    vals = {"__ROOT__": _q(ROOT), "__STAGE__": _q(plan["stage"]),
            "__BACKUP__": _q(work / "backup"), "__ZIP__": _q(plan["zip"]),
            "__RESULT__": _q(work / "result.json"), "__LOG__": _q(log_path),
            "__PORT__": _q(port), "__OLD__": _q(plan["from"]), "__NEW__": _q(plan["to"]),
            "__REGKEY__": _q(INSTALLER_KEY), "__PID__": str(int(pid)),
            "__WAIT__": str(int(wait)), "__RETRY__": str(int(retry))}
    s = UPDATE_PS
    for k, v in vals.items():
        s = s.replace(k, v)
    return s


def result(work: Path) -> Optional[dict]:
    r = _load(work / "result.json")
    return r or None
