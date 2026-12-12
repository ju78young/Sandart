"""경로·설정·도구(ffmpeg)·한글 글꼴 찾기.

묶인 앱(.app)은 꾸러미 안이 읽기 전용이므로, 실제로 쓰는 폴더는
`~/Documents/SandArtStudio` 를 쓴다.
"""
from __future__ import annotations

import configparser
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

from . import APP_NAME

APP_DIR_NAME = "SandArtStudio"


# ---------------------------------------------------------------- 기본 경로
def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_dir() -> Path:
    """꾸러미 안의 읽기 전용 자원(assets, tools)이 있는 곳."""
    if is_frozen():
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        return base
    return Path(__file__).resolve().parent.parent


def base_dir() -> Path:
    """사용자 자료를 쓰는 폴더."""
    env = os.environ.get("SANDART_HOME")
    if env:
        return Path(env).expanduser()
    return Path.home() / "Documents" / APP_DIR_NAME


def ensure_base_dir() -> Path:
    d = base_dir()
    for sub in ("", "projects", "images", "output", "work"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    return d


def settings_path() -> Path:
    return base_dir() / "설정.ini"


# ------------------------------------------------------------------ 설정값
DEFAULTS = {
    "general": {
        "last_image_dir": "",
        "last_video_dir": "",
        "last_bgm_dir": "",
        "output_dir": "",
        "update_check": "1",
        "window": "1440x900",
    },
    "drawthings": {
        "url": "http://127.0.0.1:7860",
        "steps": "24",
        "cfg": "5.5",
        "strength": "0.55",
        # v1.1.0 — 작업 모델·해상도 프리셋·샘플러·LoRA·자동 설정
        "model": "",
        "resolution": "auto",
        "sampler": "",
        "auto_model_settings": "1",
        "lora": "",
        "lora_weight": "0.8",
        "models_cache": "",
        "loras_cache": "",
        "prompt_style": "classic",
        "prompt_triggers": "0",
    },
    "project": {
        "ratio": "9:16",
        "fps": "30",
        "bgm": "",
        "fade_in": "2.0",
        "fade_out": "3.0",
        "bgm_volume": "1.0",
        "filename": "샌드아트",
        # v1.1.0 — 은은한 줌/패닝 모션, 음악 음량 평준화
        "motion": "none",
        "normalize_audio": "1",
    },
    "sand": {
        "preset": "portrait",
    },
}


class Settings:
    """설정.ini 를 읽고 쓴다(없으면 기본값)."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path else settings_path()
        self.cp = configparser.ConfigParser()
        for sec, vals in DEFAULTS.items():
            self.cp[sec] = dict(vals)
        self.load()

    def load(self) -> None:
        try:
            if self.path.exists():
                self.cp.read(self.path, encoding="utf-8")
        except Exception:
            pass
        for sec, vals in DEFAULTS.items():
            if sec not in self.cp:
                self.cp[sec] = dict(vals)
            for k, v in vals.items():
                if k not in self.cp[sec]:
                    self.cp[sec][k] = v

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "w", encoding="utf-8") as f:
                self.cp.write(f)
        except Exception:
            pass

    def get(self, sec: str, key: str, default: str = "") -> str:
        try:
            return self.cp.get(sec, key)
        except Exception:
            return default

    def get_int(self, sec: str, key: str, default: int = 0) -> int:
        try:
            return int(float(self.cp.get(sec, key)))
        except Exception:
            return default

    def get_float(self, sec: str, key: str, default: float = 0.0) -> float:
        try:
            return float(self.cp.get(sec, key))
        except Exception:
            return default

    def get_bool(self, sec: str, key: str, default: bool = False) -> bool:
        try:
            v = self.cp.get(sec, key).strip().lower()
        except Exception:
            return default
        return v in ("1", "true", "yes", "on", "y")

    def set(self, sec: str, key: str, value) -> None:
        if sec not in self.cp:
            self.cp[sec] = {}
        self.cp[sec][key] = str(value)


# -------------------------------------------------------------------- ffmpeg
def _bundled_ffmpeg_dirs() -> list[Path]:
    dirs: list[Path] = []
    if is_frozen():
        exe = Path(sys.executable).resolve()
        # .app/Contents/MacOS/SandArt-Studio → .app/Contents/Frameworks/bin
        contents = exe.parent.parent
        dirs += [contents / "Frameworks" / "bin", exe.parent, contents / "Resources" / "tools" / "ffmpeg"]
        dirs.append(Path(getattr(sys, "_MEIPASS", exe.parent)) / "tools" / "ffmpeg")
    root = resource_dir()
    dirs += [root / "tools" / "ffmpeg", root / "tools", root.parent / "tools" / "ffmpeg"]
    return dirs


def find_tool(name: str) -> str:
    """ffmpeg / ffprobe 실행 파일 경로. 없으면 빈 문자열."""
    exe = name + (".exe" if platform.system() == "Windows" else "")
    for d in _bundled_ffmpeg_dirs():
        p = d / exe
        if p.exists() and os.access(p, os.X_OK):
            return str(p)
    # imageio-ffmpeg 에 딸린 정적 ffmpeg
    if name == "ffmpeg":
        try:
            import imageio_ffmpeg

            p = imageio_ffmpeg.get_ffmpeg_exe()
            if p and Path(p).exists():
                return str(p)
        except Exception:
            pass
    p = shutil.which(name)
    return p or ""


def ffmpeg_info() -> dict:
    ff = find_tool("ffmpeg")
    fp = find_tool("ffprobe")
    info = {"ffmpeg": ff, "ffprobe": fp, "version": "", "ok": bool(ff)}
    if ff:
        try:
            out = subprocess.run([ff, "-hide_banner", "-version"], capture_output=True, text=True, timeout=20)
            line = (out.stdout or "").splitlines()[0] if out.stdout else ""
            info["version"] = line.replace("ffmpeg version ", "").split(" ")[0]
        except Exception:
            pass
    return info


# ------------------------------------------------------------------ 한글 글꼴
FONT_CANDIDATES = [
    # macOS
    "/System/Library/Fonts/AppleSDGothicNeo.ttc",
    "/System/Library/Fonts/Supplemental/AppleGothic.ttf",
    "/Library/Fonts/AppleSDGothicNeo.ttc",
    "/System/Library/Fonts/Supplemental/NotoSansKR-Regular.ttf",
    "/Library/Fonts/NanumGothic.ttf",
    "/System/Library/Fonts/Supplemental/NanumGothic.ttf",
    # Linux (테스트 환경)
    "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.otf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansKR-Regular.ttf",
    "/usr/share/fonts/opentype/unifont/unifont.otf",
]


def find_korean_font() -> str:
    """자막·썸네일에 쓸 한글 글꼴 파일 경로."""
    env = os.environ.get("SANDART_FONT")
    if env and Path(env).exists():
        return env
    bundled = resource_dir() / "assets" / "fonts"
    if bundled.is_dir():
        for name in ("NotoSansKR-Bold.ttf", "NotoSansKR-Regular.ttf", "NanumGothic.ttf"):
            p = bundled / name
            if p.exists():
                return str(p)
    for p in FONT_CANDIDATES:
        if Path(p).exists():
            return p
    # 시스템 글꼴 폴더 훑기
    for root in ("/System/Library/Fonts", "/Library/Fonts", os.path.expanduser("~/Library/Fonts"),
                 "/usr/share/fonts", os.path.expanduser("~/.fonts")):
        rp = Path(root)
        if not rp.is_dir():
            continue
        for pat in ("*Gothic*", "*GothicNeo*", "NotoSans*KR*", "Nanum*"):
            for p in sorted(rp.rglob(pat))[:4]:
                if p.suffix.lower() in (".ttf", ".ttc", ".otf"):
                    return str(p)
    return ""


def font_label(path: str) -> str:
    if not path:
        return "글꼴 없음(기본 글꼴 사용)"
    name = Path(path).name
    pretty = {
        "AppleSDGothicNeo.ttc": "Apple SD 고딕 Neo",
        "AppleGothic.ttf": "Apple 고딕",
        "NotoSansCJK-Regular.ttc": "Noto Sans CJK KR",
        "NotoSansKR-Regular.ttf": "Noto Sans KR",
        "NotoSansCJKkr-Regular.otf": "Noto Sans CJK KR",
        "wqy-zenhei.ttc": "WenQuanYi Zen Hei",
        "NanumGothic.ttf": "나눔고딕",
    }
    return pretty.get(name, name)


# --------------------------------------------------------------------- 기타
def open_folder(path: str | Path) -> None:
    p = str(path)
    try:
        if platform.system() == "Darwin":
            subprocess.Popen(["open", p])
        elif platform.system() == "Windows":
            os.startfile(p)  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", p])
    except Exception:
        pass


def app_title() -> str:
    return APP_NAME
