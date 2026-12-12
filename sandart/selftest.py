"""묶인 앱이 정말 뜨는지 확인하는 자체 검사 (창을 열지 않는다).

    SANDART_SELFTEST=/tmp/selftest.json  샌드아트\\ 스튜디오.app/Contents/MacOS/SandArt-Studio

결과를 JSON 으로 남기고 종료한다. 빌드 자동화가 이 파일을 검사한다.
"""
from __future__ import annotations

import json
import os
import platform
import sys
from pathlib import Path


def run(path: str) -> int:
    info: dict = {"frozen": bool(getattr(sys, "frozen", False)),
                  "platform": platform.system().lower(),
                  "machine": platform.machine(),
                  "python": sys.version.split()[0],
                  "executable": sys.executable}
    try:
        from . import config, __version__

        info["version"] = __version__
        base = config.ensure_base_dir()
        info["BASE"] = str(base)
        try:
            probe = base / "selftest.txt"
            probe.write_text("ok", encoding="utf-8")
            info["writable"] = probe.exists()
            probe.unlink(missing_ok=True)
        except Exception:
            info["writable"] = False
        st = config.Settings(base / "자체검사_설정.ini")
        st.set("general", "selftest", "1")
        st.save()
        info["settings"] = (base / "자체검사_설정.ini").exists()
        if info["settings"]:
            (base / "자체검사_설정.ini").unlink(missing_ok=True)

        font = config.find_korean_font()
        info["font"] = font
        info["font_label"] = config.font_label(font)
        info["ffmpeg"] = config.find_tool("ffmpeg")
        info["ffprobe"] = config.find_tool("ffprobe")

        try:
            import tkinter

            info["tk"] = str(tkinter.TkVersion)
        except Exception as e:
            info["tk"] = f"없음: {e}"

        try:
            import numpy
            import PIL

            info["numpy"] = numpy.__version__
            info["pillow"] = PIL.__version__
        except Exception as e:
            info["numpy"] = f"없음: {e}"

        # 모래 변환 엔진이 묶인 앱 안에서 실제로 도는지 (작은 크기 1장)
        try:
            from PIL import Image

            from . import sandengine as se

            im = Image.new("RGB", (120, 160), (180, 160, 140))
            out = se.sand_image(im, (120, 160), "portrait")
            info["sand_engine"] = out.size == (120, 160)
        except Exception as e:
            info["sand_engine"] = f"실패: {e}"

        # v1.1.0 — 추천 프롬프트 · 템플릿 · LoRA · 설명서가 꾸러미 안에 들어왔는지
        try:
            from . import loras, manual, prompts, templates

            info["prompts"] = prompts.count()
            info["i2v_prompts"] = len(prompts.i2v_ideas())
            info["lora_catalog"] = len(loras.catalog())
            info["manual_tabs"] = len(manual.tab_titles())
            tpls = templates.templates()
            info["templates"] = len(tpls)
            art = templates.artwork("sea_sunset", (48, 64))
            info["template_art"] = art.size == (48, 64)
        except Exception as e:
            info["modules"] = f"실패: {e}"
    except Exception as e:                     # 어떤 경우에도 결과를 남긴다
        info["error"] = f"{type(e).__name__}: {e}"

    try:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        print("자체검사 파일을 쓰지 못했습니다:", e, file=sys.stderr)
    print(json.dumps(info, ensure_ascii=False))
    return 0
