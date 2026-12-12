"""스토리보드 템플릿 — 완성형 스토리보드 5종.

템플릿을 고르면 각 장면의 '기본 모래 그림'이 앱 안에서 바로 만들어집니다.
(인터넷·사진·Draw Things 없이도 되도록, 장면 그림을 코드로 그린 뒤
 모래 변환 엔진을 한 번 통과시켜 진짜 모래 그림처럼 만듭니다.)

사용자는 템플릿을 그대로 렌더링해도 되고, 마음에 안 드는 장면만
[✍ 글로 만들기] 나 [📷 사진 열기] 로 바꿔도 됩니다. 장면마다 추천 프롬프트를
함께 넣어 두어 '글로 만들기' 창을 그 문장으로 채울 수 있습니다.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from . import sandengine as se
from .storyboard import RATIOS, Scene

# ------------------------------------------------------------------ 자료 구조


@dataclass(frozen=True)
class TemplateScene:
    art: str                 # 기본 그림 종류(아래 ARTWORKS 키)
    subtitle: str            # 기본 자막
    effect: str = "reveal"   # reveal / sand / blow / zoom
    duration: float = 4.0
    preset: str = "landscape"   # 모래 변환 프리셋
    prompt: str = ""            # 추천 프롬프트(글로 다시 만들 때)


@dataclass(frozen=True)
class Template:
    key: str
    title: str
    desc: str
    ratio: str
    use: str                       # 어떤 영상에 쓰는지
    scenes: list[TemplateScene] = field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.scenes)

    def total(self) -> float:
        return sum(s.duration for s in self.scenes)


TEMPLATES: list[Template] = [
    Template(
        key="ybs-opening",
        title="윱씨라디오 쇼츠 오프닝",
        desc="마이크 → 음파 → 노을 바다로 이어지는 9:16 오프닝",
        ratio="9:16",
        use="라디오·방송 쇼츠 첫 3장면",
        scenes=[
            TemplateScene("radio_mic", "윱씨라디오", "reveal", 3.0, "portrait",
                          "a broadcast microphone in a dark radio studio, warm rim light, focused"),
            TemplateScene("radio_waves", "오늘도 당신 곁에", "blow", 3.0, "portrait",
                          "concentric sound waves radiating from a microphone, glowing rings, dark background"),
            TemplateScene("sea_sunset", "지금 만나요", "zoom", 3.5, "landscape",
                          "a quiet sea at sunset, sun touching the horizon, warm golden light, calm"),
        ],
    ),
    Template(
        key="sea-greeting",
        title="바다와 노을 감성 인사",
        desc="노을 바다 · 갈매기 · 저녁 인사 — 9:16 감성 인사말",
        ratio="9:16",
        use="명절·저녁 인사, 감성 쇼츠",
        scenes=[
            TemplateScene("sea_sunset", "안녕하세요", "reveal", 3.5, "landscape",
                          "a quiet sea at sunset, the sun touching the horizon, gentle waves, warm golden light"),
            TemplateScene("gulls_sea", "오늘 하루도", "sand", 3.5, "landscape",
                          "waves rolling onto a wet sand beach, seagulls flying low, soft morning light"),
            TemplateScene("sea_dusk", "편안한 저녁 되세요", "zoom", 4.0, "landscape",
                          "moonlight on a calm sea at dusk, silver reflections, deep blue sky, peaceful"),
        ],
    ),
    Template(
        key="memory-reveal",
        title="인물 기억 · 추모 리빌",
        desc="실루엣 → 촛불 → 새벽빛, 조용한 추모·기억 영상",
        ratio="9:16",
        use="기억·추모·감사 영상",
        scenes=[
            TemplateScene("memory_person", "그리운 이름", "reveal", 4.5, "portrait",
                          "a soft portrait of one person emerging from light, tender contours, warm amber glow"),
            TemplateScene("candle", "당신을 기억합니다", "blow", 4.0, "landscape",
                          "several candles burning warmly in the dark, soft glow, quiet gratitude"),
            TemplateScene("dawn", "고맙습니다", "zoom", 4.0, "landscape",
                          "first light of dawn over a mountain ridge, thin fog, hopeful and calm"),
        ],
    ),
    Template(
        key="event-intro",
        title="행사 · 축하 인트로",
        desc="무대 조명 → 색종이 → 사람들 → 새해 일출, 16:9 인트로",
        ratio="16:9",
        use="송년회·행사·축하 영상 인트로",
        scenes=[
            TemplateScene("stage_beams", "2026 송년의 밤", "reveal", 3.0, "landscape",
                          "stage light beams cutting through haze, empty stage, dramatic warm light"),
            TemplateScene("confetti", "함께해 주셔서 감사합니다", "blow", 3.0, "landscape",
                          "confetti falling in front of a warm stage light, celebration mood, dark background"),
            TemplateScene("crowd", "올 한 해 수고 많으셨습니다", "sand", 3.5, "portrait",
                          "silhouettes of an audience in front of a lit stage, warm backlight, celebration"),
            TemplateScene("dawn", "새해에도 좋은 일만", "zoom", 4.0, "landscape",
                          "sunrise over a calm horizon, new year morning, glowing sky, hopeful"),
        ],
    ),
    Template(
        key="rainy-essay",
        title="비 오는 날 감성 에세이",
        desc="빗방울 창 → 우산 → 골목 가로등, 9:16 에세이",
        ratio="9:16",
        use="감성 에세이·일상 쇼츠",
        scenes=[
            TemplateScene("rainy_window", "비 오는 날엔", "reveal", 3.5, "landscape",
                          "raindrops running down a dark window, warm blurred light outside, quiet mood"),
            TemplateScene("umbrella", "천천히 걸어도 괜찮아요", "sand", 3.5, "portrait",
                          "a person with an umbrella walking in the rain, backlight, wet street reflections"),
            TemplateScene("alley_lamp", "마음이 젖는 날", "zoom", 4.0, "landscape",
                          "a narrow alley after rain, a street lamp reflecting in a puddle, lonely warm light"),
        ],
    ),
]

TEMPLATE_BY_KEY = {t.key: t for t in TEMPLATES}


def templates() -> list[Template]:
    return list(TEMPLATES)


def find(key: str) -> Template | None:
    return TEMPLATE_BY_KEY.get(key)


def template_titles() -> list[str]:
    return [t.title for t in TEMPLATES]


# ------------------------------------------------------------------ 그림 그리기


def _gradient(size: tuple[int, int], top, bottom) -> np.ndarray:
    w, h = size
    t = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None, None]
    a = np.array(top, dtype=np.float32)[None, None, :]
    b = np.array(bottom, dtype=np.float32)[None, None, :]
    arr = a * (1.0 - t) + b * t
    return np.repeat(arr, w, axis=1)


def _glow(arr: np.ndarray, center: tuple[float, float], radius: float, color, strength: float = 1.0) -> None:
    """제자리에서 빛 번짐을 더한다(모래판 백라이트 느낌)."""
    h, w = arr.shape[:2]
    cx, cy = center[0] * w, center[1] * h
    ys, xs = np.mgrid[0:h, 0:w]
    d = np.sqrt((xs - cx) ** 2 + (ys - cy) ** 2) / max(radius, 1.0)
    g = np.clip(1.0 - d, 0.0, 1.0) ** 2.2 * strength
    col = np.array(color, dtype=np.float32)
    arr += g[..., None] * col[None, None, :]


def _base(size: tuple[int, int], top, bottom) -> np.ndarray:
    return _gradient(size, top, bottom)


def _finish(arr: np.ndarray, blur: float = 0.0) -> Image.Image:
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    if blur > 0:
        img = img.filter(ImageFilter.GaussianBlur(blur))
    return img


def _sea_band(arr: np.ndarray, horizon: float, dark, light) -> None:
    h, w = arr.shape[:2]
    y0 = int(horizon * h)
    t = np.linspace(0.0, 1.0, max(h - y0, 1), dtype=np.float32)[:, None, None]
    a = np.array(light, dtype=np.float32)[None, None, :]
    b = np.array(dark, dtype=np.float32)[None, None, :]
    arr[y0:, :, :] = (a * (1.0 - t) + b * t) * 0.55


def _streaks(arr: np.ndarray, horizon: float, n: int = 26, seed: int = 3, color=(255, 190, 110)) -> None:
    rng = np.random.default_rng(seed)
    h, w = arr.shape[:2]
    col = np.array(color, dtype=np.float32)
    for _ in range(n):
        y = int(horizon * h + rng.random() ** 1.6 * (h - horizon * h))
        x = int(rng.random() * w)
        length = int(rng.random() * w * 0.22) + 6
        thick = 1 + int(rng.random() * 2)
        a = 0.10 + rng.random() * 0.35
        y2 = min(y + thick, h)
        x2 = min(x + length, w)
        arr[y:y2, x:x2] += col[None, None, :] * a


def _gull(dr: ImageDraw.ImageDraw, cx: float, cy: float, s: float, color=(255, 225, 180)) -> None:
    dr.line([(cx - s, cy), (cx - s * 0.45, cy - s * 0.55), (cx, cy - s * 0.1),
             (cx + s * 0.45, cy - s * 0.55), (cx + s, cy)], fill=color, width=max(2, int(s * 0.16)))


def _person(dr: ImageDraw.ImageDraw, cx: float, base: float, s: float, color=(255, 210, 150)) -> None:
    head_r = s * 0.16
    dr.ellipse([cx - head_r, base - s * 0.86 - head_r, cx + head_r, base - s * 0.86 + head_r], fill=color)
    dr.polygon([(cx - s * 0.34, base), (cx - s * 0.20, base - s * 0.62),
                (cx + s * 0.20, base - s * 0.62), (cx + s * 0.34, base)], fill=color)


# --------------------------------------------------------------- 장면별 그림


def _art_sea_sunset(size, seed: int = 11) -> Image.Image:
    w, h = size
    arr = _base(size, (26, 34, 70), (250, 158, 74))
    _sea_band(arr, 0.56, (16, 10, 6), (140, 82, 36))
    _glow(arr, (0.5, 0.50), h * 0.30, (255, 214, 140), 1.05)
    _glow(arr, (0.5, 0.50), h * 0.085, (255, 246, 214), 1.0)
    _streaks(arr, 0.56, 30, seed)
    img = _finish(arr, blur=1.2)
    dr = ImageDraw.Draw(img)
    _gull(dr, w * 0.24, h * 0.30, w * 0.032)
    _gull(dr, w * 0.32, h * 0.24, w * 0.024)
    _gull(dr, w * 0.72, h * 0.34, w * 0.021)
    return img


def _art_gulls_sea(size, seed: int = 21) -> Image.Image:
    w, h = size
    arr = _base(size, (210, 198, 178), (240, 218, 186))
    _sea_band(arr, 0.46, (30, 24, 18), (168, 140, 104))
    _glow(arr, (0.68, 0.22), h * 0.28, (255, 240, 210), 0.55)
    _streaks(arr, 0.46, 22, seed, color=(255, 244, 220))
    img = _finish(arr, blur=1.4)
    dr = ImageDraw.Draw(img)
    for cx, cy, s in ((0.30, 0.24, 0.060), (0.46, 0.17, 0.042), (0.62, 0.28, 0.050)):
        _gull(dr, w * cx, h * cy, w * s, color=(250, 250, 244))
    # 젖은 모래 위 발자국
    for i in range(6):
        y = h * (0.90 - i * 0.018)
        dr.ellipse([w * (0.18 + i * 0.03), y, w * (0.21 + i * 0.03), y + h * 0.008], fill=(120, 104, 84))
    return img


def _art_sea_dusk(size, seed: int = 31) -> Image.Image:
    w, h = size
    arr = _base(size, (8, 12, 32), (44, 52, 86))
    _sea_band(arr, 0.5, (6, 6, 12), (60, 78, 116))
    _glow(arr, (0.62, 0.22), h * 0.10, (250, 250, 235), 0.95)
    _streaks(arr, 0.5, 26, seed, color=(190, 210, 245))
    img = _finish(arr, blur=1.6)
    dr = ImageDraw.Draw(img)
    for i in range(9):   # 달빛 길
        y = h * (0.52 + i * 0.045)
        wid = w * (0.05 + i * 0.012)
        dr.line([(w * 0.62 - wid, y), (w * 0.62 + wid, y)], fill=(228, 236, 255), width=2)
    return img


def _art_radio_mic(size, seed: int = 41) -> Image.Image:
    w, h = size
    arr = _base(size, (10, 8, 6), (24, 16, 10))
    _glow(arr, (0.5, 0.42), h * 0.34, (200, 128, 54), 0.55)
    img = _finish(arr, blur=2.0)
    dr = ImageDraw.Draw(img)
    cx = w * 0.5
    top, bottom = h * 0.33, h * 0.47
    dr.rounded_rectangle([cx - w * 0.075, top, cx + w * 0.075, bottom], radius=w * 0.075,
                         outline=(255, 214, 156), width=5)
    for i in range(5):   # 마이크 그물
        y = top + (bottom - top) * (0.2 + i * 0.15)
        dr.line([(cx - w * 0.06, y), (cx + w * 0.06, y)], fill=(226, 172, 106), width=2)
    dr.line([(cx, bottom), (cx, h * 0.78)], fill=(236, 190, 126), width=5)
    dr.arc([cx - w * 0.11, h * 0.76, cx + w * 0.11, h * 0.86], 200, 340, fill=(236, 190, 126), width=4)
    dr.line([(cx, h * 0.84), (cx, h * 0.93)], fill=(236, 190, 126), width=5)
    dr.line([(cx - w * 0.13, h * 0.93), (cx + w * 0.13, h * 0.93)], fill=(236, 190, 126), width=6)
    return img


def _art_radio_waves(size, seed: int = 51) -> Image.Image:
    w, h = size
    arr = _base(size, (8, 7, 6), (20, 14, 9))
    _glow(arr, (0.5, 0.5), h * 0.42, (196, 122, 48), 0.5)
    img = _finish(arr, blur=1.6)
    dr = ImageDraw.Draw(img)
    cx, cy = w * 0.5, h * 0.5
    dr.ellipse([cx - w * 0.055, cy - w * 0.055, cx + w * 0.055, cy + w * 0.055], outline=(255, 222, 168), width=5)
    for i, rr in enumerate((0.16, 0.26, 0.36)):
        r = w * rr
        dr.arc([cx - r, cy - r, cx + r, cy + r], -55, 55, fill=(240, 190, 120), width=4)
        dr.arc([cx - r, cy - r, cx + r, cy + r], 125, 235, fill=(240, 190, 120), width=4)
    dr.line([(cx, cy - w * 0.055), (cx, cy + h * 0.36)], fill=(236, 190, 126), width=4)
    return img


def _art_memory_person(size, seed: int = 61) -> Image.Image:
    w, h = size
    arr = _base(size, (8, 7, 6), (26, 18, 12))
    _glow(arr, (0.5, 0.36), h * 0.40, (232, 168, 92), 0.75)
    img = _finish(arr, blur=2.4)
    dr = ImageDraw.Draw(img)
    cx = w * 0.5
    _person(dr, cx, h * 0.92, h * 0.62, color=(255, 216, 158))
    # 살짝 어두운 안쪽을 덜어 얼굴처럼
    dr.ellipse([cx - w * 0.115, h * 0.30, cx + w * 0.115, h * 0.52], fill=(96, 58, 28))
    dr.ellipse([cx - w * 0.10, h * 0.315, cx + w * 0.10, h * 0.50], fill=(182, 118, 60))
    return img


def _art_candle(size, seed: int = 71) -> Image.Image:
    w, h = size
    arr = _base(size, (6, 5, 4), (18, 12, 8))
    for i, (cx, cy, r) in enumerate(((0.5, 0.46, 0.16), (0.26, 0.56, 0.12), (0.74, 0.56, 0.12))):
        _glow(arr, (cx, cy), h * r, (255, 176, 84), 0.9 - i * 0.15)
    img = _finish(arr, blur=2.6)
    dr = ImageDraw.Draw(img)
    for cx, base, hh in ((0.5, 0.78, 0.20), (0.26, 0.82, 0.14), (0.74, 0.82, 0.14)):
        dr.rectangle([w * cx - w * 0.035, h * (base - hh), w * cx + w * 0.035, h * base], fill=(238, 214, 176))
        flame = [w * cx, h * (base - hh - 0.055), w * cx + w * 0.022, h * (base - hh - 0.008),
                 w * cx, h * (base - hh), w * cx - w * 0.022, h * (base - hh - 0.008)]
        dr.polygon(flame, fill=(255, 236, 176))
    return img


def _art_dawn(size, seed: int = 81) -> Image.Image:
    w, h = size
    arr = _base(size, (14, 20, 46), (250, 170, 96))
    _glow(arr, (0.5, 0.66), h * 0.34, (255, 206, 132), 0.9)
    img = _finish(arr, blur=2.0)
    dr = ImageDraw.Draw(img)
    dr.polygon([(0, h * 0.70), (w * 0.22, h * 0.56), (w * 0.40, h * 0.66),
                (w * 0.62, h * 0.52), (w * 0.84, h * 0.66), (w, h * 0.60), (w, h), (0, h)],
               fill=(22, 16, 12))
    _gull(dr, w * 0.30, h * 0.30, w * 0.03, color=(255, 236, 196))
    _gull(dr, w * 0.40, h * 0.24, w * 0.022, color=(255, 236, 196))
    return img


def _art_stage_beams(size, seed: int = 91) -> Image.Image:
    w, h = size
    arr = _base(size, (8, 6, 6), (18, 12, 10))
    img = _finish(arr, blur=1.0)
    dr = ImageDraw.Draw(img)
    for ox, ang in ((0.12, 0.30), (0.30, 0.10), (0.70, -0.10), (0.88, -0.30)):
        dr.polygon([(w * ox, 0), (w * (ox + ang * 0.55) - w * 0.09, h),
                    (w * (ox + ang * 0.55) + w * 0.09, h)], fill=(255, 196, 120))
    img = img.filter(ImageFilter.GaussianBlur(9))
    arr2 = np.asarray(img, dtype=np.float32) + _gradient(size, (0, 0, 0), (34, 20, 12))
    img = _finish(np.clip(arr2, 0, 255), blur=1.2)
    dr = ImageDraw.Draw(img)
    dr.line([(0, h * 0.80), (w, h * 0.80)], fill=(255, 210, 150), width=4)
    dr.rectangle([0, h * 0.80, w, h], fill=(16, 11, 8))
    return img


def _art_confetti(size, seed: int = 101) -> Image.Image:
    w, h = size
    arr = _base(size, (14, 10, 8), (34, 22, 14))
    _glow(arr, (0.5, 0.15), h * 0.5, (255, 200, 120), 0.45)
    img = _finish(arr, blur=1.8)
    dr = ImageDraw.Draw(img)
    rng = np.random.default_rng(seed)
    cols = [(255, 226, 160), (240, 176, 96), (255, 250, 226), (206, 140, 70)]
    for _ in range(120):
        x, y = rng.random() * w, rng.random() * h
        s = w * (0.006 + rng.random() * 0.010)
        ang = rng.random() * 3.14
        dx, dy = np.cos(ang) * s, np.sin(ang) * s
        dr.line([(x - dx, y - dy), (x + dx, y + dy)], fill=cols[int(rng.integers(0, len(cols)))],
                width=max(2, int(s * 0.5)))
    return img


def _art_crowd(size, seed: int = 111) -> Image.Image:
    w, h = size
    arr = _base(size, (10, 8, 7), (30, 20, 13))
    _glow(arr, (0.5, 0.30), h * 0.38, (255, 190, 110), 0.6)
    img = _finish(arr, blur=2.2)
    dr = ImageDraw.Draw(img)
    for i, (cx, s, col) in enumerate(((0.18, 0.30, (14, 10, 8)), (0.38, 0.34, (20, 14, 10)),
                                      (0.60, 0.34, (14, 10, 8)), (0.82, 0.30, (20, 14, 10)))):
        _person(dr, w * cx, h * 0.98, h * s, color=col)
    return img


def _art_rainy_window(size, seed: int = 121) -> Image.Image:
    w, h = size
    arr = _base(size, (10, 12, 20), (26, 22, 26))
    _glow(arr, (0.62, 0.38), h * 0.22, (240, 168, 84), 0.7)
    _glow(arr, (0.30, 0.52), h * 0.16, (200, 140, 80), 0.4)
    img = _finish(arr, blur=3.2)
    dr = ImageDraw.Draw(img)
    rng = np.random.default_rng(seed)
    for _ in range(90):
        x, y = rng.random() * w, rng.random() * h
        ln = h * (0.01 + rng.random() * 0.035)
        dr.line([(x, y), (x + rng.normal() * 2.0, y + ln)], fill=(210, 226, 246), width=2)
    # 창틀
    dr.line([(0, h * 0.5), (w, h * 0.5)], fill=(8, 7, 7), width=max(4, int(h * 0.008)))
    dr.line([(w * 0.5, 0), (w * 0.5, h)], fill=(8, 7, 7), width=max(4, int(w * 0.008)))
    return img


def _art_umbrella(size, seed: int = 131) -> Image.Image:
    w, h = size
    arr = _base(size, (12, 14, 22), (40, 32, 30))
    _glow(arr, (0.5, 0.30), h * 0.30, (255, 196, 120), 0.65)
    img = _finish(arr, blur=2.6)
    dr = ImageDraw.Draw(img)
    cx = w * 0.5
    dr.arc([cx - w * 0.26, h * 0.34, cx + w * 0.26, h * 0.62], 180, 360, fill=(255, 222, 170), width=6)
    dr.line([(cx, h * 0.48), (cx, h * 0.72)], fill=(255, 222, 170), width=5)
    _person(dr, cx, h * 0.86, h * 0.26, color=(26, 18, 12))
    rng = np.random.default_rng(seed)
    for _ in range(70):
        x, y = rng.random() * w, rng.random() * h * 0.9
        dr.line([(x, y), (x - w * 0.01, y + h * 0.03)], fill=(190, 205, 225), width=1)
    dr.line([(0, h * 0.88), (w, h * 0.88)], fill=(120, 96, 70), width=2)
    return img


def _art_alley_lamp(size, seed: int = 141) -> Image.Image:
    w, h = size
    arr = _base(size, (8, 8, 10), (22, 18, 16))
    _glow(arr, (0.5, 0.38), h * 0.20, (255, 186, 96), 0.85)
    img = _finish(arr, blur=2.6)
    dr = ImageDraw.Draw(img)
    # 원근이 있는 골목 벽
    dr.polygon([(0, 0), (w * 0.30, h * 0.30), (w * 0.30, h * 0.72), (0, h)], fill=(14, 11, 10))
    dr.polygon([(w, 0), (w * 0.70, h * 0.30), (w * 0.70, h * 0.72), (w, h)], fill=(14, 11, 10))
    dr.ellipse([w * 0.44, h * 0.30, w * 0.56, h * 0.36], fill=(255, 232, 186))
    dr.line([(w * 0.5, h * 0.05), (w * 0.5, h * 0.31)], fill=(236, 190, 126), width=4)
    # 물웅덩이 반사
    dr.ellipse([w * 0.34, h * 0.78, w * 0.66, h * 0.88], fill=(120, 84, 46))
    dr.ellipse([w * 0.44, h * 0.80, w * 0.56, h * 0.86], fill=(236, 186, 116))
    return img


ARTWORKS = {
    "sea_sunset": _art_sea_sunset,
    "gulls_sea": _art_gulls_sea,
    "sea_dusk": _art_sea_dusk,
    "radio_mic": _art_radio_mic,
    "radio_waves": _art_radio_waves,
    "memory_person": _art_memory_person,
    "candle": _art_candle,
    "dawn": _art_dawn,
    "stage_beams": _art_stage_beams,
    "confetti": _art_confetti,
    "crowd": _art_crowd,
    "rainy_window": _art_rainy_window,
    "umbrella": _art_umbrella,
    "alley_lamp": _art_alley_lamp,
}


def artwork(name: str, size: tuple[int, int]) -> Image.Image:
    """기본 그림 한 장 — 사진 없이 코드로 그린 뒤 모래 그림으로 바꾼다."""
    fn = ARTWORKS.get(name)
    if fn is None:
        fn = _art_sea_sunset
    base = fn(size)
    preset = "portrait" if name in ("memory_person", "radio_mic", "radio_waves", "crowd", "umbrella") else "landscape"
    return se.sand_image(base, size, preset, "final")


def default_dir(template: Template) -> Path:
    from . import config

    return config.base_dir() / "templates" / template.key


def build_images(template: Template, out_dir: str | Path | None = None,
                 size: tuple[int, int] | None = None,
                 progress=None) -> list[str]:
    """템플릿의 장면 그림을 만들어 파일 경로 목록을 돌려준다(있으면 다시 쓰지 않는다)."""
    d = Path(out_dir) if out_dir else default_dir(template)
    d.mkdir(parents=True, exist_ok=True)
    if size is None:
        size = RATIOS.get(template.ratio, RATIOS["9:16"])
    paths: list[str] = []
    for i, sc in enumerate(template.scenes):
        p = d / f"scene{i + 1:02d}_{sc.art}_{size[0]}x{size[1]}.png"
        if not p.exists():
            if progress:
                progress(i / max(len(template.scenes), 1), f"기본 그림 {i + 1}/{len(template.scenes)} 그리는 중")
            artwork(sc.art, size).save(p)
        paths.append(str(p))
    if progress:
        progress(1.0, "기본 그림 준비 완료")
    return paths


def build_scenes(template: Template, out_dir: str | Path | None = None,
                 size: tuple[int, int] | None = None, progress=None) -> list[Scene]:
    """템플릿 → 스토리보드 장면 목록."""
    paths = build_images(template, out_dir, size, progress)
    scenes: list[Scene] = []
    for sc, path in zip(template.scenes, paths):
        scenes.append(Scene(kind="image", image=str(path), source="", effect=sc.effect,
                            duration=sc.duration, subtitle=sc.subtitle, preset=sc.preset,
                            name=sc.prompt))
    return scenes
