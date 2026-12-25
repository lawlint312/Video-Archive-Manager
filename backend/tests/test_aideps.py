"""Face recognition / person detection unavailable: the reason names what to do.

Used to be `缺少套件：ModuleNotFoundError` on every profile page of the basic
Docker image (2026-11-26) — the class of the exception, not the package.

  * a package that is not installed → its name (`缺少套件：torch`)
  * the basic Docker image (VAM_IMAGE=base) → "this image has no AI, build ai"
  * installed but failing to load → the error itself, verbatim
  * both probes (faces, personscan) say the same thing

Packages are hidden by putting None in sys.modules, which makes `import`
raise ModuleNotFoundError exactly as if they were absent. Only temporary files.

Run:  python tests/test_aideps.py      (from backend/)
"""
import _tmpdata  # noqa: F401  (first: never the real data/ or cache/)
import os
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

FAIL = []


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        FAIL.append(msg)


@contextmanager
def hidden(*mods, image=None):
    saved = {m: sys.modules.get(m, "absent") for m in mods}
    env = os.environ.get("VAM_IMAGE")
    for m in mods:
        sys.modules[m] = None
    if image is None:
        os.environ.pop("VAM_IMAGE", None)
    else:
        os.environ["VAM_IMAGE"] = image
    try:
        yield
    finally:
        for m, v in saved.items():
            if v == "absent":
                sys.modules.pop(m, None)
            else:
                sys.modules[m] = v
        if env is None:
            os.environ.pop("VAM_IMAGE", None)
        else:
            os.environ["VAM_IMAGE"] = env


def main_():
    from app.core import aideps, faces, personscan
    with tempfile.TemporaryDirectory() as td:
        data = Path(td)
        print("沒裝的套件：寫出名字")
        with hidden("torch"):
            r = personscan.probe(data)
        check(not r["deps"] and r["reason"] == "缺少套件：torch", f"人物偵測（{r['reason']}）")
        with hidden("onnxruntime"):
            r = faces.probe()
        check(not r["deps"] and r["reason"] == "缺少套件：onnxruntime", f"人臉辨識（{r['reason']}）")
        check("ModuleNotFoundError" not in r["reason"], "…不是例外的類別")

        print("\n基本版 Docker 映像檔：說要換 ai 映像檔")
        with hidden("torch", "onnxruntime", image="base"):
            p, f = personscan.probe(data), faces.probe()
        check(p["reason"] == aideps.NO_AI_IMAGE and f["reason"] == aideps.NO_AI_IMAGE,
              "兩邊都是同一句")
        check("target" in aideps.NO_AI_IMAGE and "ai" in aideps.NO_AI_IMAGE, "…寫明要改哪裡")
        with hidden("torch", image="ai"):
            r = personscan.probe(data)
        check(r["reason"] == "缺少套件：torch", "ai 映像檔裡缺套件：照常寫名字（那是真的壞了）")

        print("\n裝了但載入失敗：原話照抄")
        e = ImportError("DLL load failed while importing _C: 找不到指定的模組。")
        check(aideps.missing_reason(e) == "缺少套件：ImportError: DLL load failed while importing _C: 找不到指定的模組。",
              "ImportError 帶原本的訊息")
        sub = ModuleNotFoundError("No module named 'cv2.data'", name="cv2.data")
        check(aideps.missing_reason(sub) == "缺少套件：cv2", "子模組：寫頂層套件名（要裝的是那個）")

    print("\nGPU 狀態：問過一次就記住，不必每次載入模型")
    from types import SimpleNamespace
    made, gives = [], ["CUDAExecutionProvider"]
    ort = SimpleNamespace(InferenceSession=lambda *a, **k: made.append(1) or SimpleNamespace(
        get_providers=lambda: list(gives)))
    with tempfile.TemporaryDirectory() as td:
        saved = faces.Path, faces._got, faces.time
        clock = [1000.0]
        faces.Path = SimpleNamespace(home=lambda: Path(td))
        faces.time = SimpleNamespace(monotonic=lambda: clock[0])
        try:
            faces._got = ("", 0.0)
            check(faces._applied(ort) == "" and not made, "模型還沒下載：不知道，也不記住")
            det = Path(td) / ".insightface" / "models" / "buffalo_l" / "det_10g.onnx"
            det.parent.mkdir(parents=True)
            det.write_bytes(b"x")
            got = [faces._applied(ort) for _ in range(5)]
            check(set(got) == {"CUDAExecutionProvider"} and len(made) == 1, f"問 5 次、載入 {len(made)} 次")
            faces._got, gives[:] = ("", 0.0), ["CPUExecutionProvider"]
            faces._applied(ort), faces._applied(ort)
            check(len(made) == 2, "只拿到 CPU：一分鐘內不重問")
            clock[0], gives[:] = 1061.0, ["CUDAExecutionProvider"]
            check(faces._applied(ort) == "CUDAExecutionProvider", "…一分鐘後再問一次，GPU 空出來就用得到")
        finally:
            faces.Path, faces._got, faces.time = saved

    print(f"\n{len(FAIL)} 項失敗" if FAIL else "\n全部通過")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main_())
