"""設定 → AI 功能 (core/aiinstall.py): what blocks the button, the pip command,
and the model download — without installing anything.

pip is never run for real here (that is ~10 GB); `_pip` is run against a
stand-in command that prints like pip and exits. The model download is served
from 127.0.0.1 with the hash swapped for the test file's.

Run:  python tests/test_aiinstall.py        (from backend/)
"""
import _tmpdata  # noqa: F401  (first: never the real data/ or cache/)
import hashlib
import http.server
import io
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.core import aiinstall   # noqa: E402

FAIL = []


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        FAIL.append(msg)


def st(**kw):
    base = {"docker": False, "pip": True, "gpus": [{"name": "RTX 2070", "driver": "610.74"}],
            "driver_ok": True, "free_gb": 50.0, "installed": False}
    return {**base, **kw}


def test_problems():
    print("按鈕什麼時候不能按")
    check(aiinstall.problems(st()) == [], "顯示卡、驅動、空間、pip 都有 → 沒有問題")
    p = aiinstall.problems(st(docker=True, pip=False, gpus=[]))
    check(len(p) == 1 and "docker-compose.yml" in p[0], f"Docker → 只講重建映像檔：{p}")
    p = aiinstall.problems(st(gpus=[]))
    check(p == ["找不到 NVIDIA 顯示卡（或沒有安裝驅動程式）"], f"沒有顯示卡：{p}")
    p = aiinstall.problems(st(gpus=[{"name": "GTX 1080", "driver": "566.36"}], driver_ok=False))
    check(len(p) == 1 and "566.36" in p[0] and str(aiinstall.DRIVER_MIN) in p[0], f"驅動太舊：{p}")
    p = aiinstall.problems(st(free_gb=3.2))
    check(len(p) == 1 and "3.2" in p[0], f"空間不足：{p}")
    p = aiinstall.problems(st(pip=False))
    check(p == ["這個 Python 沒有 pip，無法安裝套件"], f"沒有 pip：{p}")
    p = aiinstall.problems(st(installed=True, gpus=[], free_gb=0))
    check(p == [], "套件已經裝好（只差模型）→ 不再要求顯示卡與空間")
    check(aiinstall._driver_major("610.74") == 610 and aiinstall._driver_major("") == 0, "驅動版本號")


def test_pip_command(tmp: Path):
    print("\npip 指令")
    saved = aiinstall.WHEELS, aiinstall.ROOT, aiinstall.AI_SITE
    try:
        aiinstall.WHEELS = tmp / "none"
        cmd = aiinstall.pip_command()
        check("--find-links" not in cmd and "--target" not in cmd,
              "一般安裝：沒有 wheels 資料夾、不是免安裝版 → 照舊 pip install -r")
        check(cmd[-2:] == ["-r", str(aiinstall.REQUIREMENTS)] or "-r" in cmd, "讀 requirements-ai.txt")
        (tmp / "wheels").mkdir()
        aiinstall.WHEELS = tmp / "wheels"
        cmd = aiinstall.pip_command()
        check(cmd[cmd.index("--find-links") + 1] == str(tmp / "wheels"), "有 wheels → --find-links")
        # pretend this Python is the package's own
        fake = tmp / "pkg"
        (fake / "python").mkdir(parents=True)
        aiinstall.ROOT = fake
        aiinstall.AI_SITE = fake / "ai-packages"
        real = sys.executable
        sys.executable = str(fake / "python" / "python.exe")
        try:
            check(aiinstall.portable(), "判斷得出免安裝版的 Python")
            cmd = aiinstall.pip_command()
        finally:
            sys.executable = real
        check(cmd[cmd.index("--target") + 1] == str(fake / "ai-packages"),
              "免安裝版 → 裝進 ai-packages（更新時不會被換掉）")
        check("--only-binary=:all:" in cmd and "--upgrade" in cmd, "只收 wheel；重試時覆蓋")
    finally:
        aiinstall.WHEELS, aiinstall.ROOT, aiinstall.AI_SITE = saved


def test_pip_runner(tmp: Path):
    print("\n執行 pip：輸出全部記下來、最後一行給畫面、失敗照抄")
    saved = aiinstall.pip_command
    try:
        # chatty on both pipes, like pip; stderr must not fill and hang
        script = ("import sys\n"
                  "for i in range(3000): print('Collecting pkg%d' % i); sys.stderr.write('warn %d\\n' % i)\n"
                  "print('ERROR: No matching distribution found for torch==9'); sys.exit(1)\n")
        aiinstall.pip_command = lambda: [sys.executable, "-c", script]
        seen = []
        log = io.StringIO()
        t0 = time.time()
        try:
            aiinstall._pip(seen.append, lambda: False, log)
            err = ""
        except RuntimeError as e:
            err = str(e)
        check(time.time() - t0 < 30, "沒有卡在管線上")
        check(err.startswith("pip 失敗（代碼 1）") and "No matching distribution" in err,
              f"失敗訊息照抄 pip 的最後一行：{err[:60]}")
        check(log.getvalue().count("warn ") == 3000, "stderr 也進了紀錄檔")
        check(seen and seen[-1]["step"] == "packages", "進度回報")

        # silent, like pip downloading torch: the cancel must not wait for a line
        aiinstall.pip_command = lambda: [sys.executable, "-c", "import time; time.sleep(60)"]
        stop = {"v": False}
        threading.Timer(0.5, lambda: stop.update(v=True)).start()
        t0 = time.time()
        try:
            aiinstall._pip(lambda p: None, lambda: stop["v"], io.StringIO())
            err = ""
        except RuntimeError as e:
            err = str(e)
        took = time.time() - t0
        check(err == "已取消" and took < 5, f"取消 → 馬上結束沒有輸出的 pip（{took:.1f} 秒）")
    finally:
        aiinstall.pip_command = saved


class _Model(http.server.BaseHTTPRequestHandler):
    blob = b"\x00" * 300000

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Length", str(len(self.blob)))
        self.end_headers()
        self.wfile.write(self.blob)

    def log_message(self, *a):
        pass


def test_model(tmp: Path):
    print("\n下載人物偵測模型")
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Model)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    saved = aiinstall.MODEL_URL, aiinstall.MODEL_SHA256
    from app.core import personscan
    data = tmp / "data"
    try:
        aiinstall.MODEL_URL = f"http://127.0.0.1:{srv.server_address[1]}/m.pt"
        aiinstall.MODEL_SHA256 = hashlib.sha256(_Model.blob).hexdigest()
        steps = []
        aiinstall._model(data, steps.append, lambda: False, io.StringIO())
        dst = personscan.model_path(data)
        check(dst.exists() and dst.stat().st_size == len(_Model.blob), f"存到 {dst.relative_to(tmp)}")
        check(steps[-1]["done"] == steps[-1]["total"], "進度到 100%")
        dst.unlink()
        aiinstall.MODEL_SHA256 = "0" * 64
        try:
            aiinstall._model(data, steps.append, lambda: False, io.StringIO())
            err = ""
        except RuntimeError as e:
            err = str(e)
        check("SHA-256 不符" in err and not dst.exists()
              and not dst.with_suffix(dst.suffix + ".part").exists(), f"雜湊不符 → 不留任何檔案：{err[:30]}")
    finally:
        aiinstall.MODEL_URL, aiinstall.MODEL_SHA256 = saved
        srv.shutdown()


def test_status(tmp: Path):
    print("\n狀態（這台機器上真的探一次，只讀）")
    s = aiinstall.status(tmp / "data")
    keys = {"docker", "pip", "gpus", "driver_ok", "free_gb", "need_gb", "bundled_wheels",
            "faces", "person", "installed", "model", "problems", "can_install"}
    check(keys <= set(s), f"欄位齊全：{sorted(keys - set(s))}")
    check(isinstance(s["problems"], list), f"problems：{s['problems']}")
    print(f"         顯示卡 {s['gpus']}，套件 {s['installed']}，模型 {s['model']}")


def main():
    tmp = Path(tempfile.mkdtemp(prefix="ai_", dir=_tmpdata.ROOT))
    test_problems()
    test_pip_command(tmp)
    test_pip_runner(tmp)
    test_model(tmp)
    test_status(tmp)
    print("\n" + (f"{len(FAIL)} 項失敗" if FAIL else "全部通過"))
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
