"""`.jfif` photos: JPEGs under another extension (2026-11-23).

A folder of 41 `.jfif` files showed nothing — every file was a plain JPEG
(FF D8 FF E0 "JFIF"), the extension was just not in `media.IMAGE_EXT`.

  * listed as photos (`scan_photos`)
  * served full size as image/jpeg, whatever the OS's own type table says
  * the grid's downscaled copy is made from it
  * image de-duplication reads it

Only temporary files.

Run:  python tests/test_jfif.py      (from backend/)
"""
import _tmpdata  # noqa: F401  (first: never the real data/ or cache/)
import mimetypes
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

FAIL = []


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        FAIL.append(msg)


def main_():
    from PIL import Image
    from fastapi.testclient import TestClient
    from app import auth, main
    from app.core import media, photothumb

    tmp = Path(tempfile.mkdtemp(prefix="vam-jfif-"))
    folder = tmp / "Someone" / "早期"
    folder.mkdir(parents=True)
    pic = folder / "00af035f-4850-4a76-9ec7-d1ccf443fa10.jfif"
    # what such a download looks like: a baseline JPEG with the JFIF header
    Image.new("RGB", (1200, 1600), (180, 90, 40)).save(pic, format="JPEG", quality=90)
    head = pic.read_bytes()[:12]
    check(head[:4] == b"\xff\xd8\xff\xe0" and head[6:10] == b"JFIF",
          "the test file starts like the real ones (FF D8 FF E0 … JFIF)")

    print("\nlisted")
    check(pic in media.scan_photos(folder.parent), "scan_photos lists it")

    print("\nserved")
    # as on a machine whose OS has no entry for it: only VAM's own registration
    saved_types = dict(mimetypes.types_map)
    mimetypes.types_map.pop(".jfif", None)
    mimetypes.add_type("image/jpeg", ".jfif")       # what main does at import
    main.is_allowed_saved = main.is_allowed
    main.is_allowed = lambda p, u=None: True
    main.app.dependency_overrides[auth.current_user] = lambda: {"id": 1, "role": "admin"}
    try:
        c = TestClient(main.app)
        r = c.get("/api/image", params={"path": str(pic)})
        check(r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
              and r.content == pic.read_bytes(),
              f"/api/image: the file as image/jpeg ({r.status_code}, {r.headers.get('content-type')})")
        r = c.get("/api/image/thumb", params={"path": str(pic)})
        size = None
        if r.status_code == 200 and r.headers["content-type"] == "image/jpeg":
            from io import BytesIO
            size = Image.open(BytesIO(r.content)).size
        check(size is not None and min(size) == photothumb.SHORT_EDGE,
              f"/api/image/thumb: a downscaled copy ({r.status_code}, {size})")
    finally:
        main.is_allowed = main.is_allowed_saved
        main.app.dependency_overrides.clear()
        mimetypes.types_map.clear()
        mimetypes.types_map.update(saved_types)

    print("\nimage de-duplication")
    from app.core import imgdedup
    found = [p for p, _s, _m in imgdedup.scan_images(folder.parent)]
    check(pic in found, "scan_images (the de-duplication walk) includes it")
    check(imgdedup.image_hash(pic) is not None, "and can hash it")

    print("\nFAIL (%d)" % len(FAIL) if FAIL else "\nPASS")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main_())
