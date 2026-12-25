"""What changed so the server can run on Linux (the Docker image, 2026-11-24;
docs/decisions/docker.md). Runs on Windows too — each part says where it
applies.

  * a move never lands on an existing file: on Linux `rename` replaces the
    target silently, and on Windows the copy that runs when `rename` refuses
    used to open the target with "wb" and write over it
  * VAM_TRUSTED_PROXIES: an HTTPS proxy in another container is believed for
    X-Forwarded-For / -Proto; nothing extra is believed by default, nor when
    the variable cannot be read
  * the mount table says which Linux paths are on a NAS (the path itself is
    just /media/…): staging for conversion depends on it

Only temporary files.

Run:  python tests/test_linux.py      (from backend/)
"""
import _tmpdata  # noqa: F401  (first: never the real data/ or cache/)
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

FAIL = []


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        FAIL.append(msg)


def test_no_overwrite(tmp: Path):
    print("搬移不會蓋掉已經存在的檔案")
    from app.core import media
    src, dst = tmp / "new.mp4", tmp / "old.mp4"
    src.write_bytes(b"new video")
    dst.write_bytes(b"the video that was already there")
    calls = []
    try:
        media.move_with_progress(src, dst, lambda *a: calls.append(a))
        raised = False
    except FileExistsError:
        raised = True
    check(raised, "同一顆磁碟（rename）：拒絕，FileExistsError")
    check(dst.read_bytes() == b"the video that was already there", "…原本的檔案一個字都沒變")
    check(src.exists(), "…來源也還在")

    # another disk: `rename` fails, the chunked copy runs — this is the path
    # that used to write over the target on Windows
    real = Path.rename

    def cross_device(self, target):
        raise OSError(18, "Invalid cross-device link")
    Path.rename = cross_device
    try:
        try:
            media.move_with_progress(src, dst, lambda *a: None)
            raised = False
        except FileExistsError:
            raised = True
    finally:
        Path.rename = real
    check(raised, "跨磁碟（複製）：同樣拒絕")
    check(dst.read_bytes() == b"the video that was already there", "…原本的檔案沒被當成半成品刪掉")
    check(src.exists(), "…來源也還在")

    free = tmp / "free.mp4"
    Path.rename = cross_device
    try:
        media.move_with_progress(src, free, lambda *a: None)
    finally:
        Path.rename = real
    check(free.read_bytes() == b"new video" and not src.exists(), "目的地沒有檔案時照常搬（複製再刪來源）")


def _request(peer, headers):
    return SimpleNamespace(client=SimpleNamespace(host=peer),
                           headers={k.lower(): v for k, v in headers.items()},
                           url=SimpleNamespace(scheme="http"))


def test_trusted_proxies():
    print("\nVAM_TRUSTED_PROXIES：另一個容器裡的 HTTPS 代理")
    from app import security, main
    fwd = {"X-Forwarded-For": "203.0.113.7", "X-Forwarded-Proto": "https"}
    saved = security._TRUSTED_PROXIES
    try:
        os.environ.pop("VAM_TRUSTED_PROXIES", None)
        security._TRUSTED_PROXIES = security._env_proxies()
        check(security.client_ip(_request("172.18.0.5", fwd), True) == "172.18.0.5",
              "沒設定：容器網路來的標頭不信（就算 trust_proxy 開著）")
        check(security.client_ip(_request("127.0.0.1", fwd), True) == "203.0.113.7",
              "本機代理照舊可信")

        os.environ["VAM_TRUSTED_PROXIES"] = "172.16.0.0/12, 10.0.0.9"
        security._TRUSTED_PROXIES = security._env_proxies()
        check(security.client_ip(_request("172.18.0.5", fwd), True) == "203.0.113.7",
              "列進去的網段：採用 X-Forwarded-For")
        check(security.client_ip(_request("10.0.0.9", fwd), True) == "203.0.113.7",
              "單一位址也可以")
        check(security.client_ip(_request("172.18.0.5", fwd), False) == "203.0.113.7",
              "列進名單就是同意，不必另外開 trust_proxy（設定頁沒有那個開關）")
        check(security.client_ip(_request("127.0.0.1", fwd), False) == "127.0.0.1",
              "本機代理照舊要 trust_proxy")
        check(security.client_ip(_request("192.168.1.20", fwd), True) == "192.168.1.20",
              "不在名單上的內網位址不能自稱別人")
        check(main._is_https(_request("172.18.0.5", fwd)), "X-Forwarded-Proto 同一套規則")
        check(not main._is_https(_request("192.168.1.20", fwd)), "…名單外的不信")

        os.environ["VAM_TRUSTED_PROXIES"] = "172.16.0.0/12, not-an-address"
        security._TRUSTED_PROXIES = security._env_proxies()
        check(security.client_ip(_request("172.18.0.5", fwd), True) == "172.18.0.5",
              "寫錯了：什麼都不多信（不是全部都信），伺服器也照常啟動")
    finally:
        os.environ.pop("VAM_TRUSTED_PROXIES", None)
        security._TRUSTED_PROXIES = saved


MOUNTINFO = """\
22 1 0:21 / / rw,relatime - overlay overlay rw,lowerdir=/x
30 22 0:40 / /proc rw,nosuid - proc proc rw
41 22 0:50 / /media/nas rw,relatime - cifs //192.168.1.x/share rw,vers=3.0
42 22 8:1 /srv/inbox /media/inbox rw,relatime - ext4 /dev/sda1 rw
43 41 0:51 / /media/nas/deep rw,relatime - ext4 /dev/sdb1 rw
44 22 0:52 / /media/My\\040Videos rw - nfs4 nas:/v rw
45 22 0:53 / /data rw - 9p drvfs rw
"""


def test_mounts(tmp: Path):
    print("\nLinux 的掛載表：哪些路徑在 NAS 上")
    from app.core import localstage as ls
    f = tmp / "mountinfo"
    f.write_text(MOUNTINFO, encoding="utf-8")
    saved = ls.MOUNTINFO
    ls.MOUNTINFO = str(f)
    try:
        check(ls._mount_of("/media/nas/JAV/a.mp4") == ("/media/nas", "cifs"), "CIFS 掛載裡的檔案")
        check(ls._mount_of("/media/nas/deep/x") == ("/media/nas/deep", "ext4"),
              "掛在 NAS 底下的另一顆碟：最長的那個掛載點")
        check(ls._mount_of("/media/nasty/x")[0] == "/", "名字開頭一樣不算在裡面（/media/nas vs /media/nasty）")
        check(ls._mount_of("/media/My Videos/a")[1] == "nfs4", "掛載點有空白（掛載表寫成 \\040）")
        if os.name != "nt":
            check(ls.is_remote("/media/nas/JAV/a.mp4"), "CIFS 算網路")
            check(ls.is_remote("/media/My Videos/a"), "NFS 算網路")
            check(not ls.is_remote("/media/inbox/a.mp4"), "本機的 ext4 不算")
            check(not ls.is_remote("/data/x"), "Docker Desktop 分享的 Windows 磁碟（9p）不算")
            check(ls._volume("/media/inbox/a") != ls._volume("/media/nas/a"),
                  "不同掛載點是不同的磁碟（暫存資料夾才會被用上）")
            check(ls._volume("/media/inbox/a") == ls._volume("/media/inbox/b"), "同一個掛載點是同一顆")
        else:
            check(ls.is_remote(r"\\host\share\a.mp4"), "Windows：UNC 照舊算網路")
        ls.MOUNTINFO = str(tmp / "missing")
        check(ls._mount_of("/media/nas/a") == ("/", ""), "讀不到掛載表：當成本機，不出錯")
    finally:
        ls.MOUNTINFO = saved


def test_path_gate(tmp: Path):
    print("\n路徑檢查在 Linux 上也放行根目錄裡的檔案")
    # Every file in the first container was "path not allowed": the guard
    # against UNC paths compared drives, and a Linux path has none.
    from app import settings
    root, other = tmp / "root", tmp / "other"
    (root / "char").mkdir(parents=True)
    other.mkdir()
    inside, outside = root / "char" / "a.mp4", other / "b.mp4"
    inside.write_bytes(b"x")
    outside.write_bytes(b"x")
    saved = (settings.roots_for, settings.get_cached)
    try:
        settings.roots_for = lambda user=None: [root.resolve()]
        settings.get_cached = lambda ttl=2.0: {"archive_roots": [str(root)], "inbox_paths": []}
        ok = settings.path_gate({"id": 1})
        check(ok(inside), "根目錄裡的檔案：放行")
        check(not ok(outside), "根目錄外的檔案：擋下")
        check(not ok(root / ".." / "other" / "b.mp4"), "用 .. 跳出去：擋下")
        check(not ok(Path("//attacker.invalid/x/a.mp4")), "//host/share 形式：照樣擋下")
        if os.name != "nt":
            check(not ok(Path("/etc/hostname")), "Linux：系統檔案擋下")
    finally:
        settings.roots_for, settings.get_cached = saved


def test_windows_path_hint():
    print("\nDocker 版填了 Windows 路徑：原本的錯誤照舊，另外告訴頁面要怎麼做")
    from fastapi.testclient import TestClient
    from app import auth, main
    admin = {"id": 1, "role": "admin", "allowed_roots": None, "username": "t"}
    main.app.dependency_overrides[auth.require_admin] = lambda: admin
    try:
        c = TestClient(main.app)
        r = c.post("/api/settings/paths_check",
                   json={"paths": ["Q:\\VAM-not-here", "\\\\nohost.invalid\\x", "/no/such/vam"]}).json()["paths"]
        win, unc, lin = r["Q:\\VAM-not-here"], r["\\\\nohost.invalid\\x"], r["/no/such/vam"]
        check(not win["ok"] and win["error"], f"作業系統的原話照舊（{win['error'][:60]}）")
        if os.name != "nt":
            check(win.get("windows_path") and unc.get("windows_path"),
                  "Linux：磁碟機代號與 \\\\host 路徑都帶提示")
            check(not lin.get("windows_path"), "Linux 路徑不存在：不帶提示")
        else:
            check(not win.get("windows_path") and not lin.get("windows_path"),
                  "Windows：Windows 路徑本來就該認得，不帶提示")
    finally:
        main.app.dependency_overrides.clear()


def main_():
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        test_windows_path_hint()
        test_path_gate(tmp)
        test_no_overwrite(tmp)
        test_trusted_proxies()
        test_mounts(tmp)
    print(f"\n{len(FAIL)} 項失敗" if FAIL else "\n全部通過")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main_())
