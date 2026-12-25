"""Default category per archive root (2026-11-24; core/rootgroups.py).

The user's rules:
  1. manual wins — a character listed in a category stays there
  2. moving a character to 未分類 by hand is a choice the default respects
  3. roots that disagree are reported, not guessed (one default + one blank
     is not a disagreement)
  4. characters already in 未分類 pick the default up at once — applied when
     read, nothing copied into the stored lists
  5. chosen from the list, never matched by name (a root called JAV does not
     fall into a category called JAV by itself)

Plus: settings written before this feature (no keys at all) still load; a
renamed category takes its roots along, a deleted one lets them go; a root
taken off the list drops its default.

Only temporary folders and a temporary database.

Run:  python tests/test_rootgroups.py      (from backend/)
"""
import _tmpdata  # noqa: F401  (first: never the real data/ or cache/)
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

FAIL = []


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        FAIL.append(msg)


WIN = os.name == "nt"


def W(p: str) -> str:
    """A Windows path in these rules, spelled as the same folder would be on
    Linux (the Docker image): `E:/JAV/a1` becomes `/E/JAV/a1`, a share
    `//nas/share/x` becomes `/nas/share/x`. The rules are the same on both;
    a path's spelling is not."""
    if WIN:
        return p
    s = p.replace("\\", "/").lstrip("/")
    if len(s) > 1 and s[1] == ":":
        s = s[0] + s[2:]
    return "/" + s


def pure():
    from app.core import rootgroups as rg
    print("規則本身")
    if WIN:
        check(rg.key("H:\\TikTok\\") == rg.key("h:/tiktok"),
              "比對不分大小寫、斜線方向、結尾斜線")
    else:
        # Linux tells the two apart, as its filesystem does (os.path.normcase)
        check(rg.key("/H/TikTok/") == rg.key("/H/TikTok")
              and rg.key("/H/TikTok") != rg.key("/h/tiktok"),
              "Linux：比對不管結尾斜線，但分大小寫")

    roots = [W("E:\\JAV"), W("\\\\nas\\share\\Social Media_亞洲"), W("Z:\\JAV")]
    order = ["JAV", "亞洲"]
    # another spelling of the first root: other case on Windows, a trailing
    # slash on Linux (where the case is part of the name)
    other = "e:\\jav\\" if WIN else W("E:\\JAV") + "/"
    got = rg.clean({other: "JAV", W("\\\\nas\\share\\Social Media_亞洲"): "亞洲",
                    W("Q:\\gone"): "JAV", W("Z:\\JAV"): "不存在的分類"}, roots, order)
    check(got == {W("E:\\JAV"): "JAV", W("\\\\nas\\share\\Social Media_亞洲"): "亞洲"},
          f"只留清單裡的根目錄與存在的分類，鍵用清單裡的寫法（{got}）")
    check(rg.clean("junk", roots, order) == {}, "壞資料當成沒設定")

    chars = [
        ("a1", [W("E:\\JAV\\a1")]),
        ("a2", [W("E:\\JAV\\a2")]),
        ("s1", [W("\\\\nas\\share\\Social Media_亞洲\\s1")]),
        ("both", [W("E:\\JAV\\both"), W("\\\\nas\\share\\Social Media_亞洲\\both")]),
        ("half", [W("E:\\JAV\\half"), W("Z:\\JAV\\half")]),     # Z: has no default
        ("none", [W("Z:\\JAV\\none")]),
        ("gone", [W("E:\\JAV\\gone")]),
    ]
    manual = {"JAV": [], "亞洲": ["a2"]}
    r = rg.resolve(chars, got, manual, order, unsorted=["gone"])
    check("a1" in r["groups"]["JAV"] and "a1" in r["auto"], "④ 未分類的角色套用根目錄的預設")
    check("a2" in r["groups"]["亞洲"] and "a2" not in r["groups"]["JAV"],
          "① 手動放在別的分類的照舊")
    check(r["defaults"].get("a2") == "JAV", "手動的也記得它的預設（給「回到預設」用）")
    check("gone" not in r["groups"]["JAV"], "② 手動移到未分類的不被拉回去")
    check("both" in r["conflicts"] and all("both" not in m for m in r["groups"].values()),
          "③ 兩個根目錄預設不同：不猜，留在未分類並回報")
    check(sorted(o["group"] for o in r["conflicts"]["both"]) == ["JAV", "亞洲"],
          "回報兩邊各是哪個分類")
    check("half" in r["groups"]["JAV"] and "half" not in r["conflicts"],
          "一邊有預設、一邊沒有：不算不一致")
    check(all("none" not in m for m in r["groups"].values()), "沒有預設的根目錄：照舊未分類")
    check(manual == {"JAV": [], "亞洲": ["a2"]}, "不改到傳進來的手動清單")

    # a mapped drive resolves to its UNC share: either spelling is the root
    r = rg.resolve([("m", [W("\\\\host\\jav\\m")])], {W("Z:\\JAV"): "JAV"}, {"JAV": []},
                   ["JAV"], aliases={W("\\\\host\\jav"): W("Z:\\JAV")})
    check(r["groups"]["JAV"] == ["m"], "對應磁碟機解析成 UNC 也認得")

    check(rg.rename({W("E:\\JAV"): "JAV", W("F:\\x"): "亞洲"}, {"JAV": "AV"})
          == {W("E:\\JAV"): "AV", W("F:\\x"): "亞洲"}, "改名時根目錄跟著")


def http(tmp: Path):
    print("\n端點")
    from fastapi.testclient import TestClient
    from app import auth, db, main
    from app import settings as app_settings
    from app.core import media

    db.init_db()
    A, B, C = tmp / "JAV", tmp / "Social Media_亞洲", tmp / "Other"
    for root, names in ((A, ["a1", "a2", "shared", "JAV"]), (B, ["b1", "shared"]),
                        (C, ["c1"])):
        for n in names:
            (root / n).mkdir(parents=True)
    # as written before this feature: no root_groups / sidebar_unsorted at all
    old = {"archive_roots": [str(A), str(B), str(C)], "inbox_paths": [],
           "sidebar_groups": {"JAV": [], "亞洲": ["a2"]},
           "sidebar_group_order": ["JAV", "亞洲"]}
    conn = db.connect()
    conn.execute("INSERT INTO app_settings (id, data) VALUES (1, ?) "
                 "ON CONFLICT(id) DO UPDATE SET data = excluded.data",
                 (json.dumps(old, ensure_ascii=False),))
    conn.commit()
    conn.close()
    app_settings._cached["cfg"] = None
    media.forget_names()

    admin = {"id": 1, "role": "admin", "allowed_roots": None, "username": "t"}
    main.app.dependency_overrides[auth.current_user] = lambda: admin
    main.app.dependency_overrides[auth.require_admin] = lambda: admin
    c = TestClient(main.app)
    try:
        g = c.get("/api/groups").json()
        check(g["groups"] == old["sidebar_groups"] and g["defaults"] == {}
              and g["unsorted"] == [],
              "舊的設定（沒有這兩個鍵）照常讀得到，沒有預設")
        check("JAV" not in g["groups"]["JAV"],
              "⑤ 名叫 JAV 的根目錄不會自己對到 JAV 分類")

        r = c.post("/api/settings", json={"root_groups": {
            str(A) + os.sep: "JAV", str(B): "亞洲", str(C): "沒有這個分類",
            str(tmp / "不在清單"): "JAV"}})
        stored = app_settings.get()["root_groups"]
        check(r.status_code == 200 and stored == {str(A): "JAV", str(B): "亞洲"},
              f"設定只存清單裡的根目錄與存在的分類（{stored}）")
        check(app_settings.get()["sidebar_groups"] == old["sidebar_groups"],
              "④ 套用不寫進存下的分類清單")

        g = c.get("/api/groups").json()
        check(sorted(g["groups"]["JAV"]) == ["JAV", "a1"], f"JAV 根目錄的未分類角色進 JAV（{g['groups']['JAV']}）")
        check(sorted(g["groups"]["亞洲"]) == ["a2", "b1"],
              "① a2 手動在亞洲，照舊；b1 套用亞洲")
        check(g["manual"] == old["sidebar_groups"], "回應另外帶著手動的部分（編輯器寫回用）")
        check("shared" in g["conflicts"] and len(g["conflicts"]["shared"]) == 2,
              "③ shared 兩邊預設不同，列為要使用者決定")
        check(all("c1" not in m for m in g["groups"].values()), "沒有預設的根目錄照舊未分類")

        # the sidebar's 設定分類 → 未分類 on a1
        r = c.post("/api/groups", json={"groups": g["manual"], "order": g["order"],
                                        "unsorted": ["a1"]}).json()
        check("a1" not in r["groups"]["JAV"] and r["unsorted"] == ["a1"],
              "② 手動移到未分類：記下來，預設不再套用")
        check(r["defaults"].get("a1") == "JAV", "還記得它的預設是什麼")
        # moving the sidebar again without `unsorted` keeps it
        r = c.post("/api/groups", json={"groups": r["manual"], "order": r["order"]}).json()
        check(r["unsorted"] == ["a1"], "沒帶 unsorted 的寫入保留原本的")
        # a1 into 亞洲 by hand: no longer "chosen 未分類"
        man = {"JAV": [], "亞洲": ["a2", "a1"]}
        r = c.post("/api/groups", json={"groups": man, "order": r["order"],
                                        "unsorted": ["a1"]}).json()
        check(r["unsorted"] == [] and "a1" in r["groups"]["亞洲"],
              "放進分類就不再算「選了未分類」")
        # shared: the user decides
        man = {"JAV": ["shared"], "亞洲": ["a2", "a1"]}
        r = c.post("/api/groups", json={"groups": man, "order": r["order"]}).json()
        check("shared" in r["groups"]["JAV"], "③ 使用者替 shared 選了 JAV 就照選的")

        # rename JAV → AV: the root follows
        man = {"AV": ["shared"], "亞洲": ["a2", "a1"]}
        r = c.post("/api/groups", json={"groups": man, "order": ["AV", "亞洲"],
                                        "renames": {"JAV": "AV"}}).json()
        check(app_settings.get()["root_groups"] == {str(A): "AV", str(B): "亞洲"},
              "改名：根目錄的預設跟著新名字")
        check("JAV" in r["groups"]["AV"], "改名後預設照樣套用")
        # delete 亞洲: its root lets go, its characters go back to 未分類
        r = c.post("/api/groups", json={"groups": {"AV": ["shared"]},
                                        "order": ["AV"]}).json()
        check(app_settings.get()["root_groups"] == {str(A): "AV"},
              "刪除分類：以它為預設的根目錄改成不指定")
        check("b1" not in sum(r["groups"].values(), []), "那些角色回到未分類")

        # a root taken off the list drops its default
        c.post("/api/settings", json={"archive_roots": [str(B), str(C)]})
        check(app_settings.get()["root_groups"] == {},
              "從清單移除根目錄：它的預設一起拿掉")

        groups, order = main.effective_groups(admin)
        check(order == ["AV"], "effective_groups 給伺服器端（charscope）用")
    finally:
        main.app.dependency_overrides.clear()


def main_():
    pure()
    http(Path(tempfile.mkdtemp(prefix="vam-rootgroups-")))
    print("\nFAIL (%d)" % len(FAIL) if FAIL else "\nPASS")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main_())
