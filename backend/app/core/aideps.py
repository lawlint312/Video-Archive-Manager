"""Why face recognition / person detection cannot load — said so the user can act.

Both probes used to answer `缺少套件：ModuleNotFoundError`: the exception's
class, which says neither which package is missing nor what to do about it.
The rule (docs/decisions/faces-person.md) is that a missing dependency names
what is missing.

The basic Docker image leaves the AI packages out on purpose (they are ~10 GB);
there the useful answer is "this image has no AI, build the `ai` target", not
the first package that happened to fail. The Dockerfile sets `VAM_IMAGE`.
"""
from __future__ import annotations

import os

NO_AI_IMAGE = ("這個 Docker 映像檔不含 AI 功能（人臉辨識、人物偵測）："
               "docker-compose.yml 的 target 改成 ai 後重建")


def missing_reason(e: BaseException) -> str:
    if os.environ.get("VAM_IMAGE") == "base" and isinstance(e, ImportError):
        return NO_AI_IMAGE
    if isinstance(e, ModuleNotFoundError) and e.name:
        return f"缺少套件：{e.name.split('.')[0]}"
    # installed but failing to load (a DLL, a wrong build): the message is the
    # only clue, so keep it verbatim
    return f"缺少套件：{e.__class__.__name__}: {e}"
