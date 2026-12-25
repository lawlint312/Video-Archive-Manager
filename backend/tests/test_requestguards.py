"""What a request may do before, and besides, being allowed in.

Found by measuring the running code on 2026-12-25, each one reproduced first:

  * a 300 MB body from nobody was read into memory (59 → 774 MB) or written to
    the temp folder in full, and only then answered 401
  * thirty wrong passwords sent at once were all checked, where five are meant
  * with a leaked password, typing it again between wrong two-factor codes
    cleared the failure count, so the (account, address) lock never closed
  * an unknown account answered in 11 ms, a real one in 50
  * an account restricted to one folder could list everybody's jobs and read
    their results — full paths of the folders it may not see
  * an `async` import endpoint did its slow work on the event loop and held up
    every other request

Run:  python tests/test_requestguards.py        (from backend/)
"""
import _tmpdata  # noqa: F401  (first: never the real data/ or cache/)
import asyncio
import inspect
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient                 # noqa: E402

from app import (auth, bodylimit, db, jobs, main,         # noqa: E402
                 security, settings)
from app.core import twofactor as tf                      # noqa: E402

FAIL = []
PW = "Str0ngPass99"


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        FAIL.append(msg)


def client(ip="192.168.1.31"):
    return TestClient(main.app, client=(ip, 5555))


def forget_attempts():
    conn = db.connect()
    conn.execute("DELETE FROM login_events")
    conn.commit()
    conn.close()


def signed_in(name, ip="192.168.1.31"):
    c = client(ip)
    r = c.post("/api/auth/login", json={"username": name, "password": PW})
    assert r.status_code == 200, r.text
    return c


def test_body_limit():
    print("請求大小：還沒登入的只收 64 KB，而且不讀就拒絕")
    big = b'{"username":"a","password":"' + b"a" * (200 << 10) + b'"}'
    js = {"Content-Type": "application/json"}
    r = client().post("/api/auth/login", content=big, headers=js)
    check(r.status_code == 413 and "64 KB" in r.json()["detail"], f"登入送 200 KB → {r.status_code} {r.json()}")
    r = client().post("/api/wiki/preview", files={"files": ("a", b"a" * (200 << 10))})
    check(r.status_code == 413, f"沒登入上傳檔案 → {r.status_code}，不是先存到硬碟再說 401")
    r = client().post("/api/wiki/preview", files={"files": ("a", b"a")},
                      headers={"Cookie": f"{main.SESSION_COOKIE}=made-up"})
    check(r.status_code == 401, "小的照舊：401")
    r = client().post("/api/wiki/preview", files={"files": ("a", b"a" * (200 << 10))},
                      headers={"Cookie": f"{main.SESSION_COOKIE}=made-up"})
    check(r.status_code == 413, "假的 cookie 不算登入")

    def pieces():
        for _ in range(40):
            yield b"a" * (10 << 10)
    r = client().post("/api/auth/login", content=pieces(), headers=js)
    check(r.status_code == 413, f"不說大小、一段一段送 → 超過就停（{r.status_code}）")

    # the body is not touched: the refusal comes before the first receive()
    async def direct():
        async def receive():
            raise AssertionError("read the body")
        sent = []

        async def send(m):
            sent.append(m)
        await main.app({"type": "http", "method": "POST", "path": "/api/auth/login",
                        "raw_path": b"/api/auth/login", "query_string": b"", "root_path": "",
                        "scheme": "http", "http_version": "1.1", "client": ("192.168.1.31", 1),
                        "server": ("x", 80),
                        "headers": [(b"content-length", b"314572800"),
                                    (b"content-type", b"application/json")]}, receive, send)
        return sent[0]["status"]
    check(asyncio.run(direct()) == 413, "300 MB：一個位元組都沒讀")

    ed = signed_in("edith")
    r = ed.post("/api/nfo/scan", json={"mode": "x", "names": ["a" * (3 << 20)]})
    check(r.status_code == 400, f"登入後 3 MB 的 JSON 照常處理（{r.status_code}）")
    r = ed.post("/api/wiki/preview", files={"files": ("a", b"a" * (2 << 20))})
    check(r.status_code == 200, f"登入後上傳 2 MB 的檔案（{r.status_code}）")
    scope = {"path": "/api/wiki/preview",
             "headers": [(b"cookie", f"x=1; {main.SESSION_COOKIE}={ed.cookies[main.SESSION_COOKIE]}".encode())]}
    check(bodylimit.limit_for(scope) == bodylimit.UPLOAD, "有「角色查詢」權限：上傳可到 1 GB")
    check(bodylimit.limit_for({**scope, "path": "/api/note"}) == bodylimit.SIGNED_IN, "其他請求 64 MB")
    vi = signed_in("vicky")
    scope["headers"] = [(b"cookie", f"{main.SESSION_COOKIE}={vi.cookies[main.SESSION_COOKIE]}".encode())]
    check(bodylimit.limit_for(scope) == bodylimit.SIGNED_IN, "沒有那個權限的帳號，上傳也只有 64 MB")


def test_parallel_guesses():
    print("\n同時送出很多次猜測")
    forget_attempts()
    codes, bar = [], threading.Barrier(24)

    def guess():
        c = client("203.0.113.9")
        bar.wait()
        codes.append(c.post("/api/auth/login",
                            json={"username": "edith", "password": "Wrong1xx"}).status_code)
    settings.save({"lan_only": False})
    ts = [threading.Thread(target=guess) for _ in range(24)]
    [x.start() for x in ts]
    [x.join() for x in ts]
    checked = codes.count(401)
    check(1 <= checked <= security.FREE_TRIES,
          f"24 次同時送，只驗了 {checked} 次密碼（上限 {security.FREE_TRIES}），其餘 429")
    check(not security._in_flight, "結束後沒有留下佔位")
    r = client("192.168.1.77").post("/api/auth/login", json={"username": "edith", "password": PW})
    check(r.status_code == 200, "本人從別的位址照樣登得進來")
    forget_attempts()
    ok = [client("192.168.1.77").post("/api/auth/login", json={"username": "edith", "password": PW}).status_code
          for _ in range(8)]
    check(set(ok) == {200}, "一次一次登入不受影響")


def test_password_does_not_clear_wrong_codes():
    print("\n密碼外洩、不知道驗證碼：重打密碼不會把失敗次數歸零")
    forget_attempts()
    uid = auth.get_user_by_name("vicky")["id"]
    secret = tf.new_secret()
    auth.set_totp(uid, secret=secret)
    c, tried, last = client("203.0.113.5"), 0, 0
    while last != 429 and tried < 20:
        if tried % 3 == 0:                  # the password again, every third code
            r = c.post("/api/auth/login", json={"username": "vicky", "password": PW})
            ticket = r.json()["ticket"]
        last = c.post("/api/auth/login/2fa", json={"ticket": ticket, "code": "000000"}).status_code
        tried += last != 429
    check(tried == security.FREE_TRIES, f"猜了 {tried} 次就鎖住")
    conn = db.connect()
    wait, why = security.throttle_reason(conn, "vicky", "203.0.113.5")
    row = conn.execute("SELECT ok FROM login_events WHERE reason = ?", (security.PASSWORD_ONLY,)).fetchone()
    conn.close()
    check(wait and wait > 30 and why == "帳號+位址", f"是「帳號+位址」那條鎖（{why}，{wait} 秒）")
    check(row and row["ok"] == 1, "登入紀錄寫著「密碼正確，等待兩步驟驗證」")

    forget_attempts()
    main._TICKETS.clear()
    for _ in range(3):
        client("192.168.1.31").post("/api/auth/login", json={"username": "vicky", "password": "Wrong1xx"})
    t = client("192.168.1.31").post("/api/auth/login", json={"username": "vicky", "password": PW}).json()["ticket"]
    r = client("192.168.1.31").post("/api/auth/login/2fa", json={"ticket": t, "code": tf.code_now(secret)})
    conn = db.connect()
    left = security.recent_failures(conn, "vicky", "192.168.1.31")
    conn.close()
    check(r.status_code == 200 and left == 0, "真的登入成功（兩步都過）才清掉先前的失敗")
    auth.set_totp(uid, secret=None)


def test_unknown_account_costs_the_same():
    print("\n帳號不存在：花一樣的時間")
    forget_attempts()
    ran, real = [], auth.verify_password
    auth.verify_password = lambda h, p: ran.append(h[:9]) or real(h, p)
    try:
        client().post("/api/auth/login", json={"username": "edith", "password": "Wrong1xx"})
        client().post("/api/auth/login", json={"username": "nobody", "password": "Wrong1xx"})
    finally:
        auth.verify_password = real
    check(ran == ["$argon2id"] * 2, f"兩邊都真的跑了一次 argon2（{ran}）")
    check(auth.check_login("nobody", PW) == (None, False), "不存在的帳號永遠不會通過")


def test_jobs_belong_to_someone(tmp: Path):
    print("\n背景工作只給開始它的帳號（與管理員）看")
    forget_attempts()
    ed = signed_in("edith")
    boss, eva = signed_in("boss", "192.168.1.20"), signed_in("eva", "192.168.1.32")
    uid = auth.get_user_by_name("edith")["id"]
    go = threading.Event()

    def task(progress):
        progress("hidden.mp4")
        go.wait(20)
        return {"rows": [r"X:\Secret\hidden.mp4"]}
    boss_id = auth.get_user_by_name("boss")["id"]
    theirs = jobs.start(task, kind="dedup", label="重複掃描", owner=boss_id)
    mine = jobs.start(task, kind="dedup", label="重複掃描", owner=uid)
    nobodys = jobs.start(task, kind="dedup", label="重複掃描")
    ids = lambda c: {j["id"] for j in c.get("/api/jobs").json()["jobs"]}
    check(ids(ed) == {mine}, "工作清單只列自己的")
    check(ids(boss) == {theirs, mine, nobodys}, "管理員看得到全部")
    check(ed.post(f"/api/jobs/{theirs}/cancel").status_code == 404, "不能取消別人的")
    check(ed.post(f"/api/jobs/{mine}/cancel").status_code == 200, "可以取消自己的")
    go.set()
    time.sleep(0.3)
    paths = sorted({r.path for r in main.app.routes
                    if "/job/{job_id}" in getattr(r, "path", "")} - {"/api/profile/similar/job/{job_id}"})
    seen = {p: [c.get(p.replace("{job_id}", j)).status_code for c, j in
                ((ed, theirs), (ed, nobodys), (eva, mine), (ed, mine), (boss, mine))] for p in paths}
    wrong = {p: s for p, s in seen.items() if s != [404, 404, 404, 200, 200]}
    check(len(paths) >= 9 and not wrong, f"{len(paths)} 個工作端點：別人的 404、自己的與管理員 200 {wrong or ''}")

    # one folder, one hash scan: whoever may open the folder follows it
    a, b = tmp / "A" / "Ann", tmp / "B" / "Bea"
    a.mkdir(parents=True), b.mkdir(parents=True)
    settings.save({"archive_roots": [str(a.parent), str(b.parent)]})
    auth.update_user(auth.get_user_by_name("eva")["id"], allowed_roots=[str(a.parent)])
    eva = signed_in("eva", "192.168.1.32")
    j1 = boss.post("/api/profile/similar/scan", json={"folder": str(a)}).json()["job_id"]
    j2 = boss.post("/api/profile/similar/scan", json={"folder": str(b)}).json()["job_id"]
    got = [eva.get(f"/api/profile/similar/job/{j}").status_code for j in (j1, j2, theirs)]
    check(got == [200, 404, 404], f"相似掃描跟著資料夾走：看得到的資料夾 200、其他 404（{got}）")


def test_nothing_slow_on_the_event_loop():
    print("\n會等硬碟的端點不能是 async")
    slow = [r.path for r in main.app.routes
            if getattr(r, "endpoint", None) and inspect.iscoroutinefunction(r.endpoint)]
    # /api/roots/progress reads memory and one row; it is async so that it can
    # answer while every worker thread waits for a NAS
    check(slow == ["/api/roots/progress"], f"async 端點：{slow}")


def main_():
    db.init_db()
    auth.TWOFA_ENFORCED = False
    for name, role in (("boss", "admin"), ("edith", "editor"), ("eva", "editor"), ("vicky", "viewer")):
        auth.create_user(name, PW, role)
    settings.save({"archive_roots": [], "inbox_paths": []})
    test_body_limit()
    test_parallel_guesses()
    test_password_does_not_clear_wrong_codes()
    test_unknown_account_costs_the_same()
    test_jobs_belong_to_someone(Path(tempfile.mkdtemp(dir=_tmpdata.ROOT)))
    test_nothing_slow_on_the_event_loop()
    print(f"\n{len(FAIL)} 項失敗" if FAIL else "\n全部通過")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main_())
