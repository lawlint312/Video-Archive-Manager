"""The character list's details, remembered — and never wrong because of it.

Each way the list can change is done for real on a temp library, through the
same endpoint the pages use, and the very next request has to show it. Then
the point of it: an unchanged library opens no person_info.json at all.

Also here, from the same day (2026-12-25): the configured roots are resolved
once per ten seconds instead of on every thumbnail, without delaying a change
of who may see what; and old sign-in records, alerts and sessions go.

Run:  python tests/test_charinfo.py        (from backend/)
"""
import _tmpdata  # noqa: F401  (first: never the real data/ or cache/)
import json
import pathlib
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import auth, db, main, security, settings       # noqa: E402
from app.core import alerts, charinfo, dedup, media       # noqa: E402

FAIL = []
ADMIN = {"id": 1, "role": "admin", "username": "a"}


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        FAIL.append(msg)


def chars(user=ADMIN):
    return {c["name"]: c for c in main.list_characters(user)["characters"]}


def wait_for(fn, seconds=5):
    end = time.time() + seconds
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.02)
    return False


class Counting:
    """How many person_info.json the block reads."""
    def __enter__(self):
        self.n, self.real = 0, media.load_person_info

        def counted(folder):
            self.n += 1
            return self.real(folder)
        media.load_person_info = counted
        return self

    def __exit__(self, *a):
        media.load_person_info = self.real


def library(tmp: Path):
    a, b = tmp / "A", tmp / "B"
    for r, n in ((a, "Ann"), (a, "Bea"), (a, "Cat"), (b, "Dee")):
        (r / n / "IG").mkdir(parents=True)
        (r / n / "v.mp4").write_bytes(b"x")
    (a / "Ann" / "IG" / "face.jpg").write_bytes(b"jpg")
    media.save_person_info(a / "Ann", {"aliases": ["Annie"], "tags": ["t1", "https://x.example/a"],
                                       "profile_photo": "IG/face.jpg"})
    (a / "Bea" / "cover.jpg").write_bytes(b"jpg")
    settings.save({"archive_roots": [str(a), str(b)], "inbox_paths": []})
    return a, b


def test_same_answer(a: Path):
    print("內容和直接讀的一樣，而且第二次不再讀檔案")
    charinfo.forget_all()
    with Counting() as c:
        first = chars()
    check(c.n == 4, f"第一次：每個角色讀一次（{c.n}）")
    ann, bea = first["Ann"], first["Bea"]
    check(ann["avatar"] == str(a / "Ann" / "IG" / "face.jpg") and ann["aliases"] == ["Annie"]
          and ann["tags"] == ["t1"] and ann["poster"] is None, "大頭照、別名、標籤（連結不算）")
    check(bea["avatar"] is None and bea["poster"] == str(a / "Bea" / "cover.jpg"), "沒有大頭照：用封面")
    check(set(first["Cat"]) >= {"name", "path", "merged", "paths", "avatar", "avatar_pos",
                                "aliases", "tags", "poster"}, "欄位和以前一樣")
    with Counting() as c:
        again = [chars() for _ in range(5)]
    check(c.n == 0 and all(x == first for x in again), f"再問 5 次：讀了 {c.n} 個檔案，答案相同")


def test_every_change_shows_at_once(a: Path, b: Path):
    print("\n每一種變動，下一次就看得到")
    chars()
    with Counting() as c:
        info = media.load_person_info(a / "Cat")
        info["aliases"] = ["Kitty"]
        media.save_person_info(a / "Cat", info)
        c.n = 0
        got = chars()
    check(got["Cat"]["aliases"] == ["Kitty"] and c.n == 1, f"改個資 → 只重讀那一位（{c.n}）")

    (a / "Cat" / "folder.jpg").write_bytes(b"jpg")
    (a / "Dog").mkdir()
    names = [n.format(name="Cat") for n in media.POSTER_NAMES]
    (a / "Cat" / f"{names[0]}.jpg").write_bytes(b"jpg")
    got = chars()
    check(got["Cat"]["poster"] and Path(got["Cat"]["poster"]).stem.lower() == names[0].lower(),
          f"用檔案總管放進封面 → 看得到（{Path(got['Cat']['poster'] or '-').name}）")
    check("Dog" in got, "用檔案總管新增資料夾 → 看得到")
    (a / "Cat" / f"{names[0]}.jpg").unlink()
    check(Path(chars()["Cat"]["poster"] or "-").stem.lower() != names[0].lower(), "刪掉封面 → 不再顯示它")
    missed = 0
    for i in range(20):
        (a / "Cat" / f"{names[0]}.jpg").write_bytes(b"jpg")
        missed += Path(chars()["Cat"]["poster"]).stem.lower() != names[0].lower()
        (a / "Cat" / f"{names[0]}.jpg").unlink()
        missed += Path(chars()["Cat"]["poster"] or "-").stem.lower() == names[0].lower()
    check(missed == 0, f"放進又刪掉 20 次，每次都馬上對（漏 {missed}）")
    (a / "Dog").rmdir()
    check("Dog" not in chars(), "刪掉資料夾 → 消失")

    main.rename_character(main.RenameBody(path=str(a / "Cat"), new_name="Kat"), ADMIN)
    got = chars()
    check("Cat" not in got and got["Kat"]["aliases"] == ["Kitty"], "改名 → 新名字，個資跟著")

    # in a subfolder, so the character folder's own time does not move
    chars()
    (a / "Ann" / "IG" / "face.jpg").unlink()
    main._files_changed()
    check(chars()["Ann"]["avatar"] is None, "刪掉當大頭照的照片（在子資料夾）→ 不會留下破圖")
    (a / "Ann" / "IG" / "face.jpg").write_bytes(b"jpg")
    main._files_changed()
    check(chars()["Ann"]["avatar"], "照片回來 → 大頭照也回來")
    with Counting() as c:
        main._files_changed()
        chars()
    check(c.n == 0, f"刪了不相干的檔案 → 不必整批重讀（{c.n}）")

    media.save_person_info(b / "Dee", {"aliases": ["Didi"]})
    media.save_person_info(a / "Bea", {"aliases": ["Bibi"]})
    chars()
    dedup._merge_person_info(b / "Dee" / "person_info.json", a / "Bea" / "person_info.json")
    check(sorted(chars()["Bea"]["aliases"]) == ["Bibi", "Didi"], "整合資料夾合併個資 → 看得到")


def test_edited_by_something_else(a: Path):
    print("\n別的程式直接改 person_info.json：超過一分鐘就在背景重讀")
    chars()
    p = a / "Ann" / "person_info.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    d["aliases"] = ["Changed"]
    with open(p, "r+", encoding="utf-8") as f:
        f.seek(0), json.dump(d, f), f.truncate()
    saved = charinfo.FRESH
    charinfo.FRESH = -1.0
    try:
        chars()
        ok = wait_for(lambda: charinfo._seen[charinfo._key(a / "Ann")].data["aliases"] == ["Changed"])
    finally:
        charinfo.FRESH = saved
    check(ok and chars()["Ann"]["aliases"] == ["Changed"], "這次照舊回答，下一次是新的")


def test_written_while_being_read(a: Path):
    print("\n讀到一半剛好有人存檔：不會把舊內容記住")
    charinfo.forget_all()
    real = media.load_person_info

    def slow(folder):
        old = real(folder)
        if folder.name == "Ann" and slow.first:
            slow.first = False
            media.save_person_info(folder, {**old, "aliases": ["New"]})
        return old
    slow.first = True
    media.load_person_info = slow
    try:
        chars()
    finally:
        media.load_person_info = real
    check(chars()["Ann"]["aliases"] == ["New"], "下一次是剛存的內容")


def test_scoped(a: Path, b: Path):
    print("\n受限帳號只看得到自己的資料夾")
    user = {"id": 2, "role": "viewer", "username": "v", "allowed_roots": json.dumps([str(b)])}
    chars()
    check(set(chars(user)) == {"Dee"}, f"記住的是每個資料夾，不是整份清單（{set(chars(user))}）")


def test_roots_resolved_once(a: Path, b: Path):
    print("\n根目錄不必每張縮圖都重新解析")
    settings._resolved.clear()
    real, seen = pathlib.Path.resolve, []
    roots = {str(a), str(b)}

    def counted(self, strict=False):
        if str(self) in roots:
            seen.append(str(self))
        return real(self, strict)
    pathlib.Path.resolve = counted
    f = a / "Ann" / "v.mp4"
    try:
        got = [settings.is_allowed(f, ADMIN) for _ in range(50)]
        check(all(got) and len(seen) == 2, f"檢查 50 個檔案，兩個根目錄各解析一次（{len(seen)}）")
        check(not settings.is_allowed(a / ".." / "x.mp4", ADMIN), "範圍外照樣擋")
        saved = settings.save({"archive_roots": [str(b)]})
        check(not settings.is_allowed(f, ADMIN) and saved, "拿掉一個根目錄 → 下一個請求就擋，不必等 10 秒")
        settings.save({"archive_roots": [str(a), str(b)]})
        user = {"id": 2, "role": "viewer", "allowed_roots": json.dumps([str(a)])}
        first = settings.is_allowed(f, user)
        user["allowed_roots"] = json.dumps([str(b)])
        check(first and not settings.is_allowed(f, user), "改掉帳號的可存取範圍 → 立刻生效")
        real_time, settings.time = settings.time, type("T", (), {
            "monotonic": staticmethod(lambda t=time.monotonic() + 11: t)})
        try:
            seen.clear()
            settings.is_allowed(f, ADMIN)
            check(len(seen) == 2, "超過 10 秒 → 重新解析（對應磁碟機可能剛連上）")
        finally:
            settings.time = real_time
            settings._resolved.clear()
    finally:
        pathlib.Path.resolve = real


def test_old_records():
    print("\n清理舊紀錄")
    now = datetime.now(timezone.utc)
    ago = lambda days: (now - timedelta(days=days)).isoformat()
    uid = auth.create_user("boss", "Str0ngPass99", "admin")
    conn = db.connect()
    for t in ("login_events", "security_alerts", "alert_seen", "sessions"):
        conn.execute(f"DELETE FROM {t}")
    for d in (400, 366, 364, 1):
        conn.execute("INSERT INTO login_events (at, username, ip, ok) VALUES (?,?,?,1)", (ago(d), "boss", f"9.9.9.{d % 200}"))
    for d in (200, 100, 95):
        conn.execute("INSERT INTO security_alerts (at, kind) VALUES (?, 'x')", (ago(d),))
    conn.commit()
    token = auth.create_session(uid)
    conn.execute("INSERT INTO sessions (token_hash, user_id, created_at, expires_at) VALUES ('old',?,?,?)",
                 (uid, ago(30), ago(23)))
    # issued when sessions still lasted 30 days: refused already, so it goes too
    conn.execute("INSERT INTO sessions (token_hash, user_id, created_at, expires_at) VALUES ('long',?,?,?)",
                 (uid, ago(10), ago(-20)))
    conn.commit()
    alerts.mark_seen(conn, uid)

    main._pruned_at = 0.0
    main._prune_records()
    n = lambda t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
    check(n("login_events") == 2, f"登入紀錄：超過 365 天的刪掉，其餘留著（剩 {n('login_events')}）")
    check(n("sessions") == 1 and auth.user_for_token(token), "過期的登入刪掉，還有效的不動")
    check(n("security_alerts") == 1, "警示：全都超過 90 天，仍保留最新一筆")
    alerts.raise_alert(conn, alerts.TWOFA, "boss", "", "x")
    check(alerts.unseen_count(conn, uid) == 1, "…所以之後的新警示仍然是「未讀」")
    conn.execute("INSERT INTO login_events (at, username, ip, ok) VALUES (?, 'boss', '9.9.9.9', 1)", (ago(500),))
    conn.commit()
    main._prune_records()
    check(n("login_events") == 3, "一天只清一次")
    conn.close()
    check(security.KEEP_DAYS == 365 and alerts.KEEP_DAYS == 90, "登入紀錄 1 年、警示 90 天")


def main_():
    db.init_db()
    a, b = library(Path(tempfile.mkdtemp(dir=_tmpdata.ROOT)).resolve())
    test_same_answer(a)
    test_every_change_shows_at_once(a, b)
    test_edited_by_something_else(a)
    test_written_while_being_read(a)
    test_scoped(a, b)
    test_roots_resolved_once(a, b)
    test_old_records()
    wait_for(lambda: threading.active_count() == 1, 2)
    print(f"\n{len(FAIL)} 項失敗" if FAIL else "\n全部通過")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main_())
