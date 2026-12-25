"""First start: the administrator is created in the browser, on this machine only.

  * no account and no VAM_ADMIN_PASSWORD → no account is made up; the log says
    to open http://localhost:<port>/
  * /api/setup answers "needed" until the first account exists, then never again
  * only this machine may fill it in: loopback peer, no proxy header (a local
    reverse proxy is loopback too, and would hand the form to the internet),
    and `Host` names this machine (a foreign page can aim its own domain here)
  * the password rules are the usual ones; success signs you in, and the new
    administrator still has to set up two-factor like every editor
  * two submissions cannot make two administrators
  * Docker (VAM_IMAGE) keeps the random password in the log
  * the dependency checks: FFmpeg's version is read, 7 is too old

Only temporary files: _tmpdata points the data directory at a fresh folder.

Run:  python tests/test_firstrun.py      (from backend/)
"""
import _tmpdata  # noqa: F401  (first: never the real data/ or cache/)
import logging
import os
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

FAIL = []


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        FAIL.append(msg)


def _clear_users():
    from app import db
    conn = db.connect()
    try:
        conn.execute("DELETE FROM sessions")
        conn.execute("DELETE FROM users")
        conn.commit()
    finally:
        conn.close()


def test_seed(main, auth):
    print("沒有帳號、也沒設 VAM_ADMIN_PASSWORD：不自己編密碼，請使用者用瀏覽器設定")
    lines = []
    h = logging.Handler()
    h.emit = lambda rec: lines.append(rec.getMessage())
    main.log.addHandler(h)
    try:
        main._seed_admin(password="", browser=True)
    finally:
        main.log.removeHandler(h)
    check(auth.count_users() == 0, "沒有建立任何帳號")
    check(any("http://localhost:" in ln for ln in lines), "日誌寫著要打開 http://localhost")
    check(not any("password:" in ln for ln in lines), "日誌裡沒有密碼")

    main._seed_admin(password="Env0nlyPass1", browser=True)
    check(auth.count_users() == 1, "有設 VAM_ADMIN_PASSWORD：照舊直接建立")
    _clear_users()

    os.environ["VAM_IMAGE"] = "base"
    try:
        from app.core import firstrun
        check(not firstrun.browser_setup(), "Docker（VAM_IMAGE）：不走瀏覽器設定")
    finally:
        os.environ.pop("VAM_IMAGE", None)
    check(firstrun.browser_setup(), "一般安裝：走瀏覽器設定")


def test_setup(main, auth):
    print("\n/api/setup：只有這台電腦能設定，設定完就關閉")
    from fastapi.testclient import TestClient
    local = TestClient(main.app, base_url="http://localhost:8301", client=("127.0.0.1", 5000))
    lan = TestClient(main.app, client=("192.168.1.32", 5000))

    r = local.get("/api/setup").json()
    check(r.get("needed") and r.get("local") and r.get("username") == "admin",
          "本機：需要設定，預設帳號 admin")
    keys = [c["key"] for c in r.get("checks", [])]
    check(keys == ["ffmpeg", "pillow", "mp4box"], f"列出 FFmpeg／Pillow／MP4Box 有沒有裝好（{keys}）")

    r = lan.get("/api/setup").json()
    check(r.get("needed") and not r.get("local") and "checks" not in r,
          "區網的其他裝置：知道還沒設定，但看不到檢查結果")

    body = {"username": "admin", "password": "Str0ngPass99"}
    r = lan.post("/api/setup", json=body)
    check(r.status_code == 403 and auth.count_users() == 0, f"區網的其他裝置不能設定（{r.status_code}）")
    r = local.post("/api/setup", json=body, headers={"X-Forwarded-For": "203.0.113.9"})
    check(r.status_code == 403 and auth.count_users() == 0,
          "本機代理轉來的（帶 X-Forwarded-For）也不行：那可能是網際網路")
    r = local.post("/api/setup", json=body, headers={"Forwarded": "for=203.0.113.9"})
    check(r.status_code == 403, "…Forwarded 標頭也一樣")
    r = local.post("/api/setup", json=body, headers={"Host": "attacker.example:8301"})
    check(r.status_code == 403 and auth.count_users() == 0,
          "別人的網域指到 127.0.0.1（DNS rebinding）：不行")
    from app.core import firstrun
    ok = [h for h in ("localhost:8301", "127.0.0.1:8301", "[::1]:8301", "LOCALHOST", "vam.localhost:80")
          if firstrun.local_request("127.0.0.1", {"host": h})]
    check(len(ok) == 5, f"這台電腦自己的名字都可以（{ok}）")
    bad = [h for h in ("", "localhost.attacker.example", "127.0.0.1.attacker.example:8301",
                       "attacker.example", "192.168.1.5:8301", "a@b", "[")
           if firstrun.local_request("127.0.0.1", {"host": h})]
    check(not bad, f"其他的都不行（{bad}）")

    r = local.post("/api/setup", json={"username": "admin", "password": "short"})
    check(r.status_code == 400 and auth.count_users() == 0, "太弱的密碼：照一般規則擋下")
    r = local.post("/api/setup", json={"username": "  ", "password": "Str0ngPass99"})
    check(r.status_code == 400, "沒有帳號名稱：擋下")
    r = local.post("/api/setup", json={"username": "my admin", "password": "Str0ngPass99"})
    check(r.status_code == 400, "帳號有空白：擋下")

    r = local.post("/api/setup", json={"username": " boss ", "password": "Str0ngPass99"})
    check(r.status_code == 200 and r.json().get("username") == "boss", "設定成功（帳號前後空白去掉）")
    me = local.get("/api/auth/me").json()
    check(me.get("username") == "boss" and me.get("role") == "admin", "直接登入，是管理員")
    check(me.get("needs_2fa_setup") and not me.get("must_change_pw"),
          "接著照規則設定兩步驟驗證；密碼是自己選的，不必再換")

    r = local.post("/api/setup", json={"username": "evil", "password": "Str0ngPass99"})
    check(r.status_code == 409 and auth.count_users() == 1, "第二次：拒絕，不會多一個管理員")
    check(local.get("/api/setup").json() == {"needed": False}, "設定完：/api/setup 只回 needed: false")
    check(lan.get("/api/setup").json() == {"needed": False}, "…對誰都一樣")

    other = TestClient(main.app, client=("127.0.0.1", 5001))
    r = other.post("/api/auth/login", json={"username": "boss", "password": "Str0ngPass99"})
    check(r.status_code == 200, "之後用這組帳密照常登入")

    main._seed_admin(password="", browser=True)
    check(auth.count_users() == 1, "已經有帳號：重新啟動不會有任何變化")


def test_ffmpeg_version():
    print("\nFFmpeg 版本：8 以上才算裝好")
    from app.core import firstrun
    saved = (firstrun.shutil.which, firstrun.subprocess.run)
    try:
        firstrun.shutil.which = lambda n: "C:/x/ffmpeg.exe"
        for line, ok in [("ffmpeg version 7.1.1-essentials_build-www.gyan.dev", False),
                         ("ffmpeg version n8.1-7-g0a1b2c3d4e-20251201", True),
                         ("ffmpeg version 8.0.1-full_build-www.gyan.dev Copyright", True),
                         ("ffmpeg version 2025-11-20-git-4c3a2b1d0e-essentials_build", True),
                         ("ffmpeg version N-121234-g1234567890-20251201", True)]:
            firstrun.subprocess.run = lambda *a, **k: SimpleNamespace(stdout=line + "\nbuilt with gcc\n")
            r = firstrun._ffmpeg()
            check(r["ok"] == ok and r["version"] == line,
                  f"{line[:40]} → {'可以' if ok else '太舊'}")
            if not ok:
                check(r.get("too_old"), "…標明是版本太舊，不是沒裝")
        firstrun.shutil.which = lambda n: None
        r = firstrun._ffmpeg()
        check(not r["ok"] and not r["path"], "沒裝：ok 為假、沒有路徑")
    finally:
        firstrun.shutil.which, firstrun.subprocess.run = saved


def main_():
    from app import auth, db, main
    db.init_db()
    _clear_users()
    test_seed(main, auth)
    test_setup(main, auth)
    test_ffmpeg_version()
    print(f"\n{len(FAIL)} 項失敗" if FAIL else "\n全部通過")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main_())
