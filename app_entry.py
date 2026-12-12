"""PyInstaller 진입점 — 꾸러미 안에서도 패키지 문맥을 유지한다."""
import multiprocessing

import os

if os.environ.get("SANDART_SELFTEST"):
    from sandart.selftest import run as selftest_run

    raise SystemExit(selftest_run(os.environ["SANDART_SELFTEST"]))

from sandart.ui import run

if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(run())
