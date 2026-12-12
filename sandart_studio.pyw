"""샌드아트 스튜디오 — 직접 실행할 때 쓰는 시작 파일.

    python3 sandart_studio.pyw
"""
import multiprocessing
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import os  # noqa: E402

if os.environ.get("SANDART_SELFTEST"):
    from sandart.selftest import run as selftest_run  # noqa: E402

    raise SystemExit(selftest_run(os.environ["SANDART_SELFTEST"]))

from sandart.ui import run  # noqa: E402

if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(run())
