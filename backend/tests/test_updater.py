"""設定 → 更新 (core/updater.py): the version check, the package checks, and
the swap script run for real on a throwaway folder.

Nothing here reaches GitHub: VAM_UPDATE_URL points the check at a server on
127.0.0.1 that this file starts. The swap runs PowerShell against a temp
"installation" whose start-hidden.vbs starts a tiny health server, so the
real swap / health wait / rollback path is exercised — never this checkout.

Run:  python tests/test_updater.py        (from backend/)
"""
import _tmpdata  # noqa: F401  (first: never the real data/ or cache/)
import base64
import hashlib
import http.server
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.core import updater   # noqa: E402

FAIL = []


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        FAIL.append(msg)


def package(version, extra=None, top="VAM-x", drop=()):
    """A zip shaped like build_portable.py's."""
    files = {"VERSION": version + "\n", "run-server.bat": "@echo off\r\n",
             "start-hidden.vbs": "' vbs\r\n", "python/python.exe": "MZ",
             "backend/app/main.py": "# main\n", "frontend/dist/index.html": "<html>"}
    files.update(extra or {})
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            if name not in drop:
                z.writestr(f"{top}/{name}" if top else name, data)
    return buf.getvalue()


def test_parse_and_view():
    print("版本比較與畫面資料")
    check(updater.parse("1.5.1") > updater.parse("1.5.0"), "1.5.1 > 1.5.0")
    check(updater.parse("v1.10.0") > updater.parse("1.9.9"), "1.10.0 > 1.9.9（數字比，不是字串比）")
    check(updater.parse("1.5") == updater.parse("1.5.0"), "1.5 = 1.5.0")
    check(updater.parse("abc") == (), "看不懂的版本號 → ()")
    saved = updater.current, updater.install_kind
    try:
        updater.current = lambda: "1.5.0"
        updater.install_kind = lambda: "portable"
        info = {"latest": "1.5.1", "asset": {"name": "a.zip", "url": "u", "size": 1, "sha256": "ab"}}
        v = updater.view(info)
        check(v["newer"] and v["can_apply"], "較新、有雜湊 → 可以安裝")
        v = updater.view({**info, "asset": {**info["asset"], "sha256": ""}})
        check(v["newer"] and not v["can_apply"], "GitHub 沒給 SHA-256 → 只給連結")
        v = updater.view({**info, "latest": "1.5.0"})
        check(not v["newer"] and not v["can_apply"], "同一版 → 沒有新版本")
        updater.install_kind = lambda: "git"
        check(not updater.view(info)["can_apply"], "git 取得的 → 不自動安裝")
    finally:
        updater.current, updater.install_kind = saved


def test_unpack(tmp: Path):
    print("\n解壓縮前後的檢查")
    z = tmp / "p.zip"

    def attempt(data, version="1.5.1"):
        z.write_bytes(data)
        try:
            return updater.unpack(z, tmp / "stage", version), ""
        except RuntimeError as e:
            return None, str(e)

    top, err = attempt(package("1.5.1"))
    check(top is not None and (top / "VERSION").exists(), f"正常的套件 {err}")
    _, err = attempt(package("1.5.1", {"../evil.txt": "x"}, top=""))
    check("跑到外面" in err, f"zip-slip：{err}")
    _, err = attempt(package("1.5.1", {"../../evil.txt": "x"}))
    check("跑到外面" in err, f"zip-slip（在資料夾裡）：{err}")
    _, err = attempt(package("1.5.1", top=""))
    check("最上層應該只有一個資料夾" in err, f"沒有包在資料夾裡：{err}")
    _, err = attempt(package("1.5.1", drop=("python/python.exe",)))
    check("python/python.exe" in err, f"缺檔案：{err}")
    _, err = attempt(package("1.5.0"))
    check("不是 1.5.1" in err, f"版本不符：{err}")
    _, err = attempt(package("1.5.1", {"data/vam.db": "x"}))
    check("不應該有 data" in err, f"套件裡有 data：{err}")
    check(not (tmp / "evil.txt").exists() and not (tmp.parent / "evil.txt").exists(),
          "被拒絕的套件沒有寫出任何東西到外面")


class _Release(http.server.BaseHTTPRequestHandler):
    release = {}
    blob = b""

    def do_GET(self):
        if self.path == "/latest":
            body = json.dumps(self.release).encode()
        elif self.path == "/asset.zip":
            body = self.blob
        else:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def test_check_and_prepare(tmp: Path):
    print("\n檢查更新與下載（本機假的 GitHub）")
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Release)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    blob = package("1.5.1")
    _Release.blob = blob
    _Release.release = {
        "tag_name": "v1.5.1", "html_url": "https://example.invalid/r", "body": "修正",
        "published_at": "2026-12-08T00:00:00Z",
        "assets": [{"name": "VAM-1.5.1-windows-x64-setup.exe", "browser_download_url": "x",
                    "size": 1, "digest": "sha256:00"},
                   {"name": "VAM-1.5.1-windows-x64.zip", "browser_download_url": base + "/asset.zip",
                    "size": len(blob), "digest": "sha256:" + hashlib.sha256(blob).hexdigest()}]}
    os.environ["VAM_UPDATE_URL"] = base + "/latest"
    saved = updater.current, updater.install_kind
    state = tmp / "update" / "latest.json"
    try:
        updater.current = lambda: "1.5.0"
        updater.install_kind = lambda: "portable"
        v = updater.check(state, auto=False)
        check(not v["latest"] and not state.exists(), "自動檢查關閉 → 不問 GitHub")
        v = updater.check(state)
        check(v["latest"] == "1.5.1" and v["can_apply"], f"問到了 v{v['latest']}")
        check(v["asset"]["name"].endswith(".zip"), "選的是 zip，不是 setup.exe")
        _Release.release = {**_Release.release, "tag_name": "v9.9.9"}
        v = updater.check(state)
        check(v["latest"] == "1.5.1", "12 小時內不再問")
        _Release.release = {**_Release.release, "tag_name": "v1.5.1"}

        steps = []
        plan = updater.prepare(state, tmp / "update", steps.append)
        check(Path(plan["stage"], "VERSION").read_text().strip() == "1.5.1",
              f"下載、比對、解壓縮：{[s['step'] for s in steps][-2:]}")
        check(plan["from"] == "1.5.0" and plan["to"] == "1.5.1", "計畫裡有新舊版本號")

        bad = json.loads(state.read_text(encoding="utf-8"))
        bad["asset"]["sha256"] = "0" * 64
        state.write_text(json.dumps(bad), encoding="utf-8")
        Path(plan["zip"]).unlink()
        try:
            updater.prepare(state, tmp / "update", steps.append)
            err = ""
        except RuntimeError as e:
            err = str(e)
        check("SHA-256 不符" in err and not Path(plan["zip"]).exists(),
              f"雜湊不符 → 刪掉、不安裝：{err[:40]}")

        os.environ["VAM_UPDATE_URL"] = "http://127.0.0.1:9/nothing"
        v = updater.check(state, force=True)
        check(bool(v["error"]) and v["latest"] == "1.5.1", f"連不上 → 記下原因、保留上次看到的：{v['error'][:40]}")
    finally:
        updater.current, updater.install_kind = saved
        os.environ.pop("VAM_UPDATE_URL", None)
        srv.shutdown()


# ── the swap script, for real ────────────────────────────────────────────────

SERVER_PY = r'''
import http.server, os, sys
root = os.path.dirname(os.path.abspath(__file__))
ver = open(os.path.join(root, "VERSION"), encoding="utf-8").read().strip()
open(os.path.join(root, "..", "pid-" + ver), "w").write(str(os.getpid()))
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200 if self.path == "/api/health" else 404)
        self.end_headers()
        self.wfile.write(ver.encode())
    def log_message(self, *a): pass
http.server.HTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
'''


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _install(dst: Path, version: str, port: int, starts: bool, final: Path = None):
    """A folder shaped like an installed VAM whose start-hidden.vbs starts
    SERVER_PY (or, for a broken version, nothing). `final`: where it will
    live once swapped in — a staged version is started from there."""
    dst.mkdir(parents=True)
    (dst / "VERSION").write_text(version + "\n", encoding="utf-8")
    (dst / "srv.py").write_text(SERVER_PY, encoding="utf-8")
    (dst / "backend").mkdir()
    (dst / "backend" / "marker.txt").write_text(version, encoding="utf-8")
    py = sys.executable.replace("python.exe", "pythonw.exe")
    vbs = ("' test launcher\r\n" if not starts else
           'CreateObject("WScript.Shell").Run """' + py + '"" ""'
           + str((final or dst) / "srv.py") + '"" ' + str(port) + '", 0, False\r\n')
    # wscript reads ANSI or UTF-16; temp paths can be anything
    (dst / "start-hidden.vbs").write_bytes(b"\xff\xfe" + vbs.encode("utf-16-le"))


def _run_swap(root: Path, stage: Path, work: Path, port: int, wait: int, retry: int = 1):
    plan = {"from": "1.5.0", "to": "1.5.1", "zip": str(work / "pkg.zip"), "stage": str(stage)}
    (work / "pkg.zip").write_bytes(b"zip")
    saved = updater.ROOT
    updater.ROOT = root
    try:
        script = updater.swap_script(plan, work, work / "update.log", 999999, str(port),
                                     wait=wait, retry=retry)
    finally:
        updater.ROOT = saved
    enc = base64.b64encode(script.encode("utf-16-le")).decode()
    r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy",
                        "Bypass", "-EncodedCommand", enc], capture_output=True, text=True,
                       errors="replace", timeout=wait + 120)
    f = work / "result.json"            # missing = the script died half-way
    res = json.loads(f.read_text(encoding="utf-8-sig")) if f.exists() else {}
    return r, res


def _kill(tmp: Path, version: str):
    f = tmp / f"pid-{version}"
    if f.exists():
        subprocess.run(["taskkill", "/F", "/PID", f.read_text().strip()], capture_output=True)
        f.unlink()


def test_swap(tmp: Path):
    if os.name != "nt":
        print("\n換檔腳本：只在 Windows 上（PowerShell）")
        return
    print("\n換檔腳本：真的在暫存資料夾裡換一次")
    port = _free_port()
    base = tmp / "swap ok 有空白"            # spaces and Chinese in the path
    root, stage, work = base / "VAM", base / "stage" / "VAM-1.5.1", base / "work"
    _install(root, "1.5.0", port, starts=True)
    (root / "data").mkdir()
    (root / "data" / "vam.db").write_text("accounts", encoding="utf-8")
    (root / "ai-packages").mkdir()
    _install(stage, "1.5.1", port, starts=True, final=root)
    work.mkdir()
    try:
        r, res = _run_swap(root, stage, work, port, wait=30)
        check(res.get("ok") is True, f"新版回應 /api/health → 成功：{res.get('message')}")
        check((root / "VERSION").read_text().strip() == "1.5.1", "VERSION 是新的")
        check((root / "backend" / "marker.txt").read_text() == "1.5.1", "程式資料夾整個換掉")
        check((root / "data" / "vam.db").read_text(encoding="utf-8") == "accounts", "data 沒被動到")
        check((root / "ai-packages").is_dir(), "ai-packages 沒被動到")
        check((work / "backup" / "VERSION").read_text().strip() == "1.5.0", "舊版留在 backup")
        check(not (work / "pkg.zip").exists(), "成功後刪掉下載的 zip")
    finally:
        _kill(base, "1.5.1")
        _kill(base, "1.5.0")

    print("\n換檔腳本：新版起不來 → 換回舊版")
    port = _free_port()
    base = tmp / "swap rollback"
    root, stage, work = base / "VAM", base / "stage" / "VAM-1.5.1", base / "work"
    _install(root, "1.5.0", port, starts=True)
    (root / "data").mkdir()
    (root / "data" / "vam.db").write_text("accounts", encoding="utf-8")
    _install(stage, "1.5.1", port, starts=False, final=root)
    work.mkdir()
    try:
        t0 = time.time()
        r, res = _run_swap(root, stage, work, port, wait=8)
        check(res.get("ok") is False and "換回" in res.get("message", ""),
              f"沒有回應 → 失敗並換回：{res.get('message')}")
        check((root / "VERSION").read_text().strip() == "1.5.0", "VERSION 回到舊的")
        check((root / "backend" / "marker.txt").read_text() == "1.5.0", "程式資料夾回到舊的")
        check((root / "data" / "vam.db").read_text(encoding="utf-8") == "accounts", "data 沒被動到")
        time.sleep(2)
        check((base / "pid-1.5.0").exists(), "舊版重新啟動了")
        print(f"         （{time.time() - t0:.0f} 秒）")
    finally:
        _kill(base, "1.5.0")
        _kill(base, "1.5.1")


def test_swap_with_files_in_use(tmp: Path):
    """Antivirus, an indexer, an open editor: a file that cannot be moved or
    deleted. VAM is already stopped by then, so whatever happens it must be
    started again and a result written (2026-12-25: it was not, twice; and an
    old folder that could not be moved was *deleted* by the rollback)."""
    if os.name != "nt":
        return
    print("\n換檔時有檔案被占用")

    def case(name, starts, hold, wait=30, during=None):
        port = _free_port()
        base = tmp / name
        root, stage, work = base / "VAM", base / "stage" / "VAM-1.5.1", base / "work"
        _install(root, "1.5.0", port, starts=True)
        (root / "backend" / "z-only-old.txt").write_text("old", encoding="utf-8")
        _install(stage, "1.5.1", port, starts=starts, final=root)
        (work / "backup").mkdir(parents=True)
        (work / "backup" / "older.dll").write_text("x")
        held, stop = [], threading.Event()
        if hold == "backup":
            held.append(open(work / "backup" / "older.dll"))
        elif hold == "old":
            held.append(open(root / "backend" / "marker.txt"))
        elif hold == "new":
            def grab():
                f = root / "backend" / "marker.txt"
                while not stop.is_set():
                    try:
                        if f.read_text() == "1.5.1":
                            held.append(open(f))
                            return
                    except OSError:
                        pass
                    time.sleep(0.01)
            threading.Thread(target=grab, daemon=True).start()
        try:
            _r, res = _run_swap(root, stage, work, port, wait=wait)
            time.sleep(1.5)
            return root, base, res
        finally:
            stop.set()
            for h in held:
                h.close()
            _kill(base, "1.5.1")

    def version(root):
        return (root / "VERSION").read_text().strip(), (root / "backend" / "marker.txt").read_text()

    root, base, res = case("held backup", True, "backup")
    check(res.get("ok") is True and version(root) == ("1.5.1", "1.5.1"),
          f"上次的備份刪不掉 → 留著它，照樣更新：{res.get('message')}")

    root, base, res = case("held old", True, "old")
    check(res.get("ok") is False and version(root) == ("1.5.0", "1.5.0"),
          f"舊檔案搬不動 → 放棄更新，舊版一個檔都沒少：{str(res.get('message'))[:40]}")
    check((root / "backend" / "z-only-old.txt").exists(), "…搬不動的資料夾沒有被當成新的刪掉")
    check((base / "pid-1.5.0").exists(), "…舊版重新啟動了")
    _kill(base, "1.5.0")

    root, base, res = case("held new", False, "new", wait=4)
    check(res.get("ok") is False, f"新版起不來、又有檔案刪不掉 → 仍然留下結果：{res.get('message')}")
    check(version(root) == ("1.5.0", "1.5.0") and (root / "backend" / "z-only-old.txt").exists(),
          f"…逐檔換回舊版（沒換回的：{res.get('stuck')}）")
    check((base / "pid-1.5.0").exists(), "…舊版重新啟動了")
    _kill(base, "1.5.0")


def test_endpoints(tmp: Path):
    print("\nHTTP：安裝方式不對就拒絕；套件好了才交給換檔腳本")
    from fastapi.testclient import TestClient
    from app import auth, db, jobs, main
    from app.core import relaunch
    db.DB_PATH = tmp / "vam.db"
    db.init_db()
    saved = (main.UPDATE_DIR, updater.install_kind, relaunch.available,
             relaunch.detached_powershell, relaunch.exit_soon, updater.prepare)
    main.UPDATE_DIR = tmp / "upd"
    os.environ["VAM_UPDATE_URL"] = "http://127.0.0.1:9/never"   # GET /api/update checks too
    calls = []
    main.app.dependency_overrides[auth.current_user] = lambda: {
        "id": 1, "role": "admin", "username": "a"}
    try:
        c = TestClient(main.app)
        updater.install_kind = lambda: "git"
        r = c.post("/api/update/apply")
        check(r.status_code == 400 and r.json()["detail"] == "這個安裝方式不能自動更新", "git → 400")
        updater.install_kind = lambda: "portable"
        relaunch.available = lambda: True
        relaunch.detached_powershell = lambda s: calls.append(("ps", s))
        relaunch.exit_soon = lambda d=1.0: calls.append(("exit", d))
        stage = tmp / "upd" / "stage" / "VAM-1.5.1"
        updater.prepare = lambda *a, **k: {"from": "1.5.0", "to": "1.5.1",
                                           "zip": str(tmp / "z.zip"), "stage": str(stage)}
        r = c.post("/api/update/apply")
        jid = r.json().get("job_id")
        for _ in range(100):
            j = jobs.get(jid)
            if j and j["status"] != "running":
                break
            time.sleep(0.05)
        check(j["status"] == "done" and j["result"]["to"] == "1.5.1", f"工作完成：{j['status']}")
        ps = [s for k, s in calls if k == "ps"]
        check(len(ps) == 1 and str(stage).replace("'", "''") in ps[0], "換檔腳本帶著新版的資料夾")
        check(("exit", 2.0) in calls, "然後伺服器自己結束")
        r = c.get("/api/update")
        check(r.status_code == 200 and "auto" in r.json(), "GET /api/update")
    finally:
        (main.UPDATE_DIR, updater.install_kind, relaunch.available,
         relaunch.detached_powershell, relaunch.exit_soon, updater.prepare) = saved
        main.app.dependency_overrides.clear()
        os.environ.pop("VAM_UPDATE_URL", None)


def main():
    tmp = Path(tempfile.mkdtemp(prefix="upd_", dir=_tmpdata.ROOT))
    for d in ("unpack", "check", "swap", "http"):
        (tmp / d).mkdir()
    test_parse_and_view()
    test_unpack(tmp / "unpack")
    test_check_and_prepare(tmp / "check")
    test_swap(tmp / "swap")
    test_swap_with_files_in_use(tmp / "swap")
    test_endpoints(tmp / "http")
    print("\n" + (f"{len(FAIL)} 項失敗" if FAIL else "全部通過"))
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
