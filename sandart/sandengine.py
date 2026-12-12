"""사진 → 모래 그림 변환 엔진.

Draw Things 같은 AI가 꺼져 있어도 앱 안에서 곧바로 모래 그림을 만들 수 있도록,
NumPy + Pillow 만으로 다음을 계산한다.

  · 윤곽선 스케치  : 사진의 윤곽(명암 경계)만 얇은 모래 선으로 뽑아 낸다.
  · 모래 입자 질감 : 여러 크기의 잡음을 겹쳐 모래알이 남긴 결을 만든다.
  · 백라이트 명암  : 두꺼운 모래(어두운 곳) → 얇은 모래(밝은 곳)로 명암을 옮기고,
                     웜골드~세피아 색으로 칠해 빛나는 모래판처럼 만든다.
  · 인물 얼굴 강조 : 살색 영역을 찾아 그 안의 눈·입·윤곽을 더 또렷하게 살린다.

계산 결과는 `SandLayers` 에 담아 두고, 리빌 애니메이션에서는 이 층의 세기만
바꿔 가며 프레임을 만든다(장면마다 무거운 계산을 되풀이하지 않는다).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from PIL import Image

# --------------------------------------------------------------------- 프리셋
PRESETS: dict[str, dict] = {
    "portrait": {
        "label": "인물 얼굴 묘사",
        "desc": "얼굴 윤곽·눈·입을 살려 사람 얼굴에 어울리는 모래 그림",
        "face": True,
        "ridge": 1.00,
        "glow": 0.30,
        "tone_pow": 1.12,
        "grain": 1.00,
        "bloom": 0.55,
        "contrast": 0.26,
        "sketch_pct": 66.0,
        "bg_cut": 0.90,
        "prompt": (
            "sand art portrait, still frame of a hand-drawn sand animation, portrait of one person, "
            "delicate facial contours drawn in glowing sand, eyes and lips clearly detailed, "
            "warm amber backlight from below, sepia gold glow, matte black background, "
            "grainy sand granules, high detail, masterpiece"
        ),
        "negative": "text, watermark, logo, extra fingers, deformed face, blurry, low quality, cartoon, 3d render",
    },
    "landscape": {
        "label": "감성 풍경",
        "desc": "산·나무·바다 같은 풍경을 부드러운 모래 빛으로",
        "face": False,
        "ridge": 0.85,
        "glow": 0.45,
        "tone_pow": 1.02,
        "grain": 1.15,
        "bloom": 0.75,
        "contrast": 0.18,
        "sketch_pct": 70.0,
        "bg_cut": 0.35,
        "prompt": (
            "sand art landscape, still frame of a sand animation, mountains and trees drawn with "
            "glowing sand on a backlit light table, warm golden and sepia tones, drifting sand dust, "
            "dark background, grainy sand texture, cinematic, high detail"
        ),
        "negative": "text, watermark, logo, blurry, low quality, cartoon, 3d render, oversaturated",
    },
    "title": {
        "label": "타이틀",
        "desc": "제목·문구를 모래 글씨처럼 도드라지게",
        "face": False,
        "ridge": 1.25,
        "glow": 0.55,
        "tone_pow": 1.30,
        "grain": 0.85,
        "bloom": 0.90,
        "contrast": 0.32,
        "sketch_pct": 60.0,
        "bg_cut": 0.55,
        "prompt": (
            "sand art title card, elegant korean calligraphy written in glowing sand, single sweeping "
            "strokes, warm amber backlight, deep black canvas, sand grains, minimal, high contrast"
        ),
        "negative": "text errors, watermark, logo, clutter, blurry, low quality, 3d render",
    },
}
DEFAULT_PRESET = "portrait"


def preset(key: str) -> dict:
    return PRESETS.get(key, PRESETS[DEFAULT_PRESET])


# ------------------------------------------------------------------ 색 그라데이션
# 두꺼운 모래(어두움) → 얇은 모래(밝음). 백라이트 모래판의 색.
WARM_STOPS = [
    (0.00, (4, 3, 2)),
    (0.12, (18, 10, 5)),
    (0.30, (52, 27, 11)),
    (0.48, (104, 57, 20)),
    (0.64, (158, 96, 36)),
    (0.78, (205, 141, 62)),
    (0.89, (235, 186, 112)),
    (0.96, (250, 226, 172)),
    (1.00, (255, 248, 226)),
]
SEPIA_STOPS = [
    (0.00, (3, 3, 3)),
    (0.14, (16, 12, 8)),
    (0.34, (46, 34, 22)),
    (0.52, (88, 66, 42)),
    (0.68, (135, 104, 68)),
    (0.82, (186, 152, 108)),
    (0.92, (226, 200, 160)),
    (1.00, (252, 240, 220)),
]


def _lut(stops) -> np.ndarray:
    xs = np.array([s[0] for s in stops], dtype=np.float32)
    lut = np.zeros((256, 3), dtype=np.float32)
    grid = np.linspace(0.0, 1.0, 256, dtype=np.float32)
    for c in range(3):
        ys = np.array([s[1][c] for s in stops], dtype=np.float32) / 255.0
        lut[:, c] = np.interp(grid, xs, ys)
    return lut


LUT_WARM = _lut(WARM_STOPS)
LUT_SEPIA = _lut(SEPIA_STOPS)


def colorize(light: np.ndarray, sepia: float = 0.0) -> np.ndarray:
    """0~1 밝기 배열 → RGB(0~1). sepia 0=웜골드, 1=세피아."""
    idx = np.clip(light, 0.0, 1.0) * 255.0
    i0 = idx.astype(np.int32)
    i1 = np.minimum(i0 + 1, 255)
    f = (idx - i0)[..., None]
    a = LUT_WARM[i0]
    b = LUT_WARM[i1]
    warm = a + (b - a) * f
    if sepia > 0.001:
        a2 = LUT_SEPIA[i0]
        b2 = LUT_SEPIA[i1]
        sep = a2 + (b2 - a2) * f
        warm = warm * (1.0 - sepia) + sep * sepia
    return warm


# ------------------------------------------------------------------ 기본 연산
def _to_f(img: Image.Image, size: tuple[int, int] | None = None) -> np.ndarray:
    im = img.convert("RGB")
    if size and im.size != size:
        im = im.resize(size, Image.LANCZOS)
    return np.asarray(im, dtype=np.float32) / 255.0


def _box_1d(a: np.ndarray, r: int, axis: int) -> np.ndarray:
    if r < 1:
        return a
    pad = [(0, 0), (0, 0)]
    pad[axis] = (r + 1, r)
    p = np.pad(a, pad, mode="edge")
    c = np.cumsum(p, axis=axis, dtype=np.float64)
    n = a.shape[axis]
    hi = [slice(None), slice(None)]
    lo = [slice(None), slice(None)]
    hi[axis] = slice(2 * r + 1, 2 * r + 1 + n)
    lo[axis] = slice(0, n)
    return ((c[tuple(hi)] - c[tuple(lo)]) / float(2 * r + 1)).astype(np.float32)


def blur_f(a: np.ndarray, sigma: float) -> np.ndarray:
    """실수 배열 흐림 — 상자 흐림 3회로 가우시안을 흉내 낸다(scipy 불필요)."""
    if sigma is None or sigma <= 0.05:
        return np.ascontiguousarray(a, dtype=np.float32)
    arr = np.ascontiguousarray(a, dtype=np.float32)
    if arr.ndim == 2:
        r = max(1, int(round(float(sigma) * 1.03)))
        out = arr
        for _ in range(3):
            out = _box_1d(out, r, 0)
            out = _box_1d(out, r, 1)
        return out
    out = arr
    for _ in range(3):
        out = _box_1d(out, max(1, int(round(float(sigma) * 1.03))), 0)
        out = _box_1d(out, max(1, int(round(float(sigma) * 1.03))), 1)
    return out


def resize_f(a: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    """(w,h) 로 크기 변경 — 실수 배열."""
    w, h = size
    if a.shape[1] == w and a.shape[0] == h:
        return a
    im = Image.fromarray(np.ascontiguousarray(a, dtype=np.float32), mode="F")
    im = im.resize((w, h), Image.BILINEAR)
    return np.asarray(im, dtype=np.float32)


def smoothstep(x: np.ndarray, lo: float, hi: float) -> np.ndarray:
    if hi <= lo:
        hi = lo + 1e-6
    t = np.clip((x - lo) / (hi - lo), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _up_noise(h: int, w: int, cell: int, rng: np.random.Generator) -> np.ndarray:
    """cell 픽셀 크기의 알갱이 잡음(부드럽게 확대)."""
    gh = max(2, int(h / cell) + 2)
    gw = max(2, int(w / cell) + 2)
    g = rng.random((gh, gw)).astype(np.float32) * 2.0 - 1.0
    return resize_f(g, (w, h))


def _smear(a: np.ndarray, steps: int = 3, axis: int = 0) -> np.ndarray:
    """한 방향으로 살짝 번진 결(모래가 붓에 쓸린 자국)."""
    acc = np.zeros_like(a)
    n = 0
    for k in range(-steps, steps + 1):
        acc += np.roll(a, k * 2, axis=axis)
        n += 1
    return acc / n


def make_texture(h: int, w: int, seed: int = 7) -> tuple[np.ndarray, np.ndarray]:
    """(모래 결, 배경 반짝임) 두 배열."""
    rng = np.random.default_rng(int(seed) & 0xFFFFFFFF)
    fine = _up_noise(h, w, 2, rng)
    mid = _up_noise(h, w, 7, rng)
    coarse = _up_noise(h, w, 26, rng)
    grain = 0.58 * fine + 0.30 * mid + 0.12 * coarse
    grain = 0.72 * grain + 0.28 * _smear(grain, 2, axis=0)
    grain = grain / (np.abs(grain).max() + 1e-6)
    spark = _up_noise(h, w, 2, np.random.default_rng((int(seed) * 2654435761) & 0xFFFFFFFF))
    spark = np.clip(spark - 0.72, 0.0, None) / 0.28
    return grain.astype(np.float32), spark.astype(np.float32)


def cover_crop(img: Image.Image, size: tuple[int, int], focus: tuple[float, float] = (0.5, 0.5)) -> Image.Image:
    """비율 유지하며 (w,h) 를 가득 채우고, focus 지점이 가운데 오게 자른다."""
    tw, th = size
    sw, sh = img.size
    scale = max(tw / sw, th / sh)
    nw, nh = max(tw, int(round(sw * scale))), max(th, int(round(sh * scale)))
    im = img.convert("RGB").resize((nw, nh), Image.LANCZOS)
    fx = min(max(focus[0], 0.0), 1.0) * nw
    fy = min(max(focus[1], 0.0), 1.0) * nh
    left = int(round(fx - tw / 2))
    top = int(round(fy - th / 2))
    left = max(0, min(left, nw - tw))
    top = max(0, min(top, nh - th))
    return im.crop((left, top, left + tw, top + th))


# ------------------------------------------------------------------ 얼굴 찾기
def background_weight(rgb: np.ndarray) -> np.ndarray:
    """배경 가중치(1=배경).

    모래 작가들은 인물만 남기고 바탕은 어둡게 둔다. 사진 가장자리와 비슷한 색이
    가장자리에서 이어지는 곳을 배경으로 보고, 그 곳의 모래를 거의 지워 버린다.
    """
    from collections import deque

    h, w = rgb.shape[:2]
    step = max(1, int(round(max(h, w) / 420.0)))
    small = rgb[::step, ::step]
    sh, sw = small.shape[:2]
    if sh < 8 or sw < 8:
        return np.zeros((h, w), dtype=np.float32)
    border = np.concatenate([small[0], small[-1], small[:, 0], small[:, -1]])
    bgc = np.median(border, axis=0)
    d = np.sqrt(((small - bgc) ** 2).sum(axis=-1))
    thr = max(0.075, float(np.percentile(d, 40)) * 1.05)
    flat = d < thr

    visited = np.zeros((sh, sw), dtype=bool)
    q: deque = deque()
    for x in range(sw):
        for y in (0, sh - 1):
            if flat[y, x] and not visited[y, x]:
                visited[y, x] = True
                q.append((y, x))
    for y in range(sh):
        for x in (0, sw - 1):
            if flat[y, x] and not visited[y, x]:
                visited[y, x] = True
                q.append((y, x))
    while q:
        y, x = q.popleft()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ny, nx = y + dy, x + dx
            if 0 <= ny < sh and 0 <= nx < sw and flat[ny, nx] and not visited[ny, nx]:
                visited[ny, nx] = True
                q.append((ny, nx))

    frac = float(visited.mean())
    if frac < 0.02 or frac > 0.72:      # 배경이 없거나, 너무 많이 지워질 것 같으면 손대지 않는다
        return np.zeros((h, w), dtype=np.float32)
    m = resize_f(visited.astype(np.float32), (w, h))
    m = blur_f(m, max(1.5, max(h, w) / 190.0))
    return smoothstep(m, 0.32, 0.78).astype(np.float32)


def skin_weight(rgb: np.ndarray) -> np.ndarray:
    """살색 영역 가중치(0~1). 얼굴이 어디쯤인지 대략 알려 준다."""
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    y = 0.299 * r + 0.587 * g + 0.114 * b
    cb = 128.0 - 0.168736 * r * 255.0 - 0.331264 * g * 255.0 + 0.5 * b * 255.0
    cr = 128.0 + 0.5 * r * 255.0 - 0.418688 * g * 255.0 - 0.081312 * b * 255.0
    m = ((cb > 74) & (cb < 140) & (cr > 128) & (cr < 184) & (y > 0.16)).astype(np.float32)
    h, w = m.shape
    m = blur_f(m, max(2.0, min(h, w) / 90.0))
    # 화면 가운데·위쪽을 조금 더 신뢰
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cxn, cyn = xx / max(w - 1, 1), yy / max(h - 1, 1)
    prior = np.exp(-(((cxn - 0.5) / 0.46) ** 2 + ((cyn - 0.42) / 0.5) ** 2))
    wgt = m * prior
    mx = float(wgt.max())
    if mx <= 1e-5:
        return np.zeros_like(wgt)
    wgt = wgt / mx
    wgt = smoothstep(wgt, 0.10, 0.85)
    return blur_f(wgt, max(3.0, min(h, w) / 45.0)).astype(np.float32)


# --------------------------------------------------------------------- 층 계산
@dataclass
class SandLayers:
    """한 장면(캔버스 한 장)의 미리 계산한 모래 층."""

    size: tuple[int, int]
    tone: np.ndarray
    ridge: np.ndarray
    ridge_wide: np.ndarray
    detail: np.ndarray
    grain: np.ndarray
    spark: np.ndarray
    face: np.ndarray
    feat: np.ndarray
    sketch: np.ndarray
    vignette: np.ndarray
    bg: np.ndarray = field(default_factory=lambda: np.zeros((1, 1), dtype=np.float32))
    rim: np.ndarray = field(default_factory=lambda: np.zeros((1, 1), dtype=np.float32))
    params: dict = field(default_factory=dict)
    seed: int = 7

    def light(self, outline: float = 1.0, tone_amt: float = 1.0,
              grain_amt: float = 1.0, bloom: float = 0.0, gain: float = 1.0) -> np.ndarray:
        """층들을 섞어 0~1 밝기 배열을 만든다.

        outline  : 윤곽선 세기(1=완성, 0=없음)
        tone_amt : 명암(모래 두께) 채움 정도 — 리빌 애니메이션의 핵심 손잡이
        grain_amt: 모래 알갱이 세기
        bloom    : 빛 번짐(마지막에 확 밝아지는 연출)
        """
        p = self.params
        lo = float(p.get("tone_lo", 0.0))
        hi = float(p.get("tone_hi", 1.0))
        tone_l = np.clip((self.tone - lo) / max(hi - lo, 1e-3), 0.0, 1.0) ** float(p.get("tone_pow", 1.1))
        # 얇은 모래(밝은 곳)는 하얗게 타지 않고 부드럽게 녹아든다
        tone_l = tone_l / (0.62 + 0.55 * tone_l)

        light = np.full(self.tone.shape, 0.028 + 0.018 * tone_amt, dtype=np.float32)
        light += tone_amt * 0.62 * tone_l
        light += outline * (p.get("ridge", 1.0) * 0.50 * self.ridge
                            + p.get("glow", 0.3) * 0.14 * self.ridge_wide)
        light += outline * 0.20 * self.feat
        light += tone_amt * 0.06 * self.detail
        if bloom > 0.0:
            glow = blur_f(np.clip(light - 0.42, 0.0, None), max(8.0, min(self.size) / 34.0))
            light = light + bloom * p.get("bloom", 0.6) * glow * 0.55

        # 모래 알갱이 — 중간 밝기에서 가장 잘 보인다
        mod = 0.55 + 0.45 * (1.0 - np.abs(np.clip(light, 0, 1) - 0.42) * 1.45).clip(0, 1)
        light = light * (1.0 + grain_amt * p.get("grain", 1.0) * 0.50 * self.grain * mod)
        # 어두운 바탕에 흩어진 모래알
        light = light + grain_amt * 0.09 * self.spark * (1.0 - np.clip(light, 0, 1))
        # 배경 비우기 — 인물만 남기고 모래판 바탕을 어둡게
        bgcut = float(p.get("bg_cut", 0.0))
        if bgcut > 0.01 and self.bg.shape == light.shape:
            light = light * (1.0 - bgcut * self.bg) + outline * 0.10 * bgcut * self.rim * 0.35
        light = light * self.vignette
        # 모서리를 넘지 않게 부드럽게 눌러 준다
        light = np.clip(light, 0.0, 1.0)
        light = light * (1.0 - 0.35 * np.clip(light - 0.72, 0.0, None))
        return np.clip(light * gain, 0.0, 1.0)

    def image(self, **kw) -> Image.Image:
        sepia = float(kw.pop("sepia", 0.0))
        rgb = colorize(self.light(**kw), sepia)
        return pil_from_float(rgb)


def pil_from_float(rgb: np.ndarray) -> Image.Image:
    return Image.fromarray(np.clip(rgb * 255.0 + 0.5, 0, 255).astype(np.uint8), "RGB")


def analyze(img: Image.Image, size: tuple[int, int], preset_key: str = DEFAULT_PRESET,
            seed: int | None = None, focus: tuple[float, float] | None = None) -> SandLayers:
    """사진 한 장을 모래 층으로 분해한다."""
    p = preset(preset_key)
    w, h = size
    smin = min(w, h)

    if focus is None:
        focus = (0.5, 0.5)
        if p["face"]:
            small = img.convert("RGB").resize((max(64, img.width // 4), max(64, img.height // 4)), Image.BILINEAR)
            sw = skin_weight(_to_f(small))
            if float(sw.max()) > 0.2:
                tot = float(sw.sum()) + 1e-6
                ys, xs = np.mgrid[0:sw.shape[0], 0:sw.shape[1]]
                cx = float((sw * xs).sum() / tot) / max(sw.shape[1] - 1, 1)
                cy = float((sw * ys).sum() / tot) / max(sw.shape[0] - 1, 1)
                focus = (min(max(cx, 0.25), 0.75), min(max(cy, 0.2), 0.7))

    canvas = cover_crop(img, (w, h), focus)
    rgb = _to_f(canvas)
    if seed is None:
        seed = int(abs(hash(rgb[::17, ::17].tobytes())) % 100000)

    gray = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]

    # 지역 대비 정규화 — 역광 사진도 모래판 위처럼 고르게
    sm_sigma = max(6.0, smin / 14.0)
    local_mean = blur_f(gray, sm_sigma)
    local_var = blur_f((gray - local_mean) ** 2, sm_sigma)
    local_std = np.sqrt(np.maximum(local_var, 1e-5))
    tone = 0.5 + (gray - local_mean) / (local_std * 3.1 + 0.06)
    tone = np.clip(tone, 0.0, 1.0)
    tone = 0.55 * tone + 0.45 * np.clip((gray - gray.min()) / (gray.max() - gray.min() + 1e-6), 0, 1)
    contrast = float(p.get("contrast", 0.2))
    tone = np.clip(0.5 + (tone - 0.5) * (1.0 + contrast * 1.6), 0.0, 1.0)
    tone = blur_f(tone, max(0.6, smin / 1400.0))

    # 윤곽 — 두 스케일의 경사
    g1 = blur_f(gray, max(0.8, smin / 900.0))
    gy, gx = np.gradient(g1)
    mag = np.hypot(gx, gy)
    mag = blur_f(mag, max(1.4, smin / 520.0))
    p99 = float(np.percentile(mag, 99.2)) + 1e-6
    ridge = np.clip(mag / p99, 0.0, 1.0) ** 0.72
    wide = blur_f(ridge, max(4.0, smin / 90.0))
    ridge_wide = np.clip(wide * 2.4, 0.0, 1.0)

    detail = gray - blur_f(gray, max(1.6, smin / 320.0))
    detail = np.clip(detail * 2.2, -1.0, 1.0)

    # 윤곽선 스케치용 선 — 얇은 주름·모공은 걸러 내고 큰 윤곽만 (DoG)
    dg1 = blur_f(gray, max(1.8, smin / 260.0))
    dg2 = blur_f(gray, max(5.0, smin / 55.0))
    dog = np.abs(dg1 - dg2)
    dog = blur_f(dog, max(0.8, smin / 1200.0))
    p_dog = float(np.percentile(dog, 99.0)) + 1e-6
    line = np.clip(dog / p_dog, 0.0, 1.0)

    grain, spark = make_texture(h, w, seed)

    # 배경(모래판 바탕) 찾기 + 가장자리 빛
    bg = background_weight(rgb)
    if float(bg.max()) > 0.05:
        subject = 1.0 - bg
        rim = np.clip((blur_f(subject, max(2.0, smin / 220.0)) - subject) * 2.4, 0.0, 1.0)
    else:
        rim = np.zeros_like(bg)

    # 얼굴 강조
    face = skin_weight(rgb) if p["face"] else np.zeros_like(tone)
    if p["face"] and float(face.max()) > 0.05:
        tone = np.clip(0.5 + (tone - 0.5) * (1.0 + 0.18 * face), 0.0, 1.0)
        ridge = np.clip(ridge * (1.0 + 0.26 * face), 0.0, 1.0)
        darks = np.clip((0.44 - tone) / 0.44, 0.0, 1.0) * ridge
        feat = np.clip(blur_f(darks * face, max(1.2, smin / 700.0)) * 2.6, 0.0, 1.0)
        feat = np.where(face > 0.12, feat, 0.0)
    else:
        feat = np.zeros_like(tone)

    # 윤곽선 스케치(1단계) — 굵은 선만 남긴 얇은 모래 자국
    thin = np.clip(line - 0.80 * blur_f(line, max(2.0, smin / 300.0)), 0.0, 1.0)
    thin = thin / (float(np.percentile(thin, 99.2)) + 1e-6)
    lo = float(np.percentile(thin, float(p.get("sketch_pct", 66.0))))
    hi = float(np.percentile(thin, 97.5))
    sketch = smoothstep(thin, lo * 0.90, max(hi * 0.95, lo + 0.02))
    sketch = np.clip(sketch * (0.72 + 0.42 * np.clip(thin, 0, 1)), 0.0, 1.0)
    sketch = sketch * (0.72 + 0.28 * (0.5 + 0.5 * grain))
    sketch = blur_f(sketch, max(0.5, smin / 2600.0))
    if float(bg.max()) > 0.05:
        sketch = sketch * (1.0 - 0.55 * bg)

    # 가장자리 비네트
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, cy = (xx / max(w - 1, 1) - 0.5) * 2.0, (yy / max(h - 1, 1) - 0.5) * 2.0
    r2 = np.sqrt(cx * cx + cy * cy)
    vignette = np.clip(1.0 - 0.42 * smoothstep(r2, 0.62, 1.55), 0.0, 1.0).astype(np.float32)

    params = dict(p)
    params["tone_lo"] = float(np.percentile(tone, 2.5))
    params["tone_hi"] = float(np.percentile(tone, 97.5))
    return SandLayers(size=(w, h), tone=tone.astype(np.float32), ridge=ridge.astype(np.float32),
                      ridge_wide=ridge_wide.astype(np.float32), detail=detail.astype(np.float32),
                      grain=grain, spark=spark, face=face.astype(np.float32),
                      feat=feat.astype(np.float32), sketch=sketch.astype(np.float32),
                      vignette=vignette, bg=bg, rim=rim.astype(np.float32),
                      params=params, seed=int(seed))


# -------------------------------------------------------------------- 공개 API
def sand_image(img: Image.Image, size: tuple[int, int] = (1080, 1920),
               preset_key: str = DEFAULT_PRESET, stage: str = "final",
               layers: SandLayers | None = None, sepia: float = 0.0, seed: int | None = None) -> Image.Image:
    """사진 → 모래 그림.

    stage = "final"   : 완성된 모래 그림
            "outline" : 희미한 모래 윤곽선 스케치(1단계)
            "compare" : 윤곽선 | 완성 반씩 비교
    """
    L = layers or analyze(img, size, preset_key, seed=seed)
    if stage == "outline":
        light = 0.55 * L.sketch * (0.70 + 0.30 * L.ridge) + 0.05 * L.ridge_wide
        light = light * L.vignette
        return pil_from_float(colorize(np.clip(light, 0, 1), sepia))
    if stage == "compare":
        out = L.image(outline=1.0, tone_amt=1.0, bloom=0.25, sepia=sepia)
        left = sand_image(img, size, preset_key, "outline", layers=L, sepia=sepia)
        w, h = out.size
        cmp = Image.new("RGB", (w, h))
        cmp.paste(left.crop((0, 0, w // 2, h)), (0, 0))
        cmp.paste(out.crop((w // 2, 0, w, h)), (w // 2, 0))
        return cmp
    return L.image(outline=1.0, tone_amt=1.0, bloom=0.30, sepia=sepia)


def thumbnail(img: Image.Image, size: tuple[int, int] = (240, 135)) -> Image.Image:
    return cover_crop(img, size)
