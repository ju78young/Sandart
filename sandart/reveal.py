"""장면 효과 — 한 장면의 프레임을 차례로 만들어 낸다.

효과 네 가지
  · sand   : 일반 모래 전환 — 어둑한 원본 사진 위로 모래가 덮여 간다
  · reveal : 얼굴 윤곽 → 완성 리빌 — 희미한 윤곽선이 먼저 그려지고, 이어 모래 명암이
             차오르며 눈·입·표정이 드러난다 (샌드아트의 핵심 연출)
  · blow   : 모래 흩날림 전환 — 바람에 모래가 날리며 다음 그림으로 바뀐다
  · zoom   : 부드러운 줌인 — 완성된 모래 그림을 천천히 당겨 준다

모든 프레임은 PIL 이미지(RGB)로 돌려준다.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterator

import numpy as np
from PIL import Image

from . import sandengine as se

EFFECTS = {
    "reveal": "얼굴 윤곽 리빌",
    "sand": "일반 모래 전환",
    "blow": "모래 흩날림",
    "zoom": "부드러운 줌인",
}
EFFECT_HELP = {
    "reveal": "희미한 윤곽선이 먼저 그려지고 이어 눈·입·표정이 드러납니다",
    "sand": "사진 위로 모래가 덮여 가며 모래 그림으로 바뀝니다",
    "blow": "바람에 모래가 흩날리며 그림이 나타납니다",
    "zoom": "완성된 모래 그림을 천천히 당겨 줍니다",
}
DEFAULT_EFFECT = "reveal"

#: 은은한 화면 움직임(모든 효과 위에 얹는다) — 정지 그림에 생기를 주는 용도
MOTIONS = {
    "none": "없음",
    "zoom_in": "천천히 줌인",
    "zoom_out": "천천히 줌아웃",
    "pan_left": "왼쪽으로 패닝",
    "pan_right": "오른쪽으로 패닝",
}
DEFAULT_MOTION = "none"


def _ease(p: float) -> float:
    """0~1 부드러운 가속·감속."""
    p = min(max(p, 0.0), 1.0)
    return p * p * (3.0 - 2.0 * p)


def _ease_out(p: float) -> float:
    p = min(max(p, 0.0), 1.0)
    return 1.0 - (1.0 - p) ** 2


def _turbulence(h: int, w: int, seed: int) -> np.ndarray:
    """0~1 사이의 구름 같은 잡음 — 모래가 덮이는 순서를 정한다."""
    rng = np.random.default_rng(int(seed) & 0xFFFFFFFF)
    a = se._up_noise(h, w, 34, rng)
    b = se._up_noise(h, w, 11, rng)
    c = se._up_noise(h, w, 3, rng)
    n = 0.5 * a + 0.32 * b + 0.18 * c
    n = (n - n.min()) / (float(n.max() - n.min()) + 1e-6)
    return n.astype(np.float32)


@dataclass
class SceneFrames:
    """장면 하나를 프레임 단위로 그려 주는 도구.

    무거운 계산(모래 층, 잡음)은 만들 때 한 번만 하고,
    프레임마다 필요한 섞기만 한다.
    """

    size: tuple[int, int]
    fps: int = 30
    duration: float = 5.0
    effect: str = DEFAULT_EFFECT
    target: Image.Image | None = None        # 완성된 모래 그림
    source: Image.Image | None = None        # 원본 사진(있으면 리빌에 사용)
    preset: str = se.DEFAULT_PRESET
    seed: int = 7
    subtitle: Image.Image | None = None      # 캔버스 크기 RGBA 자막
    fade: float = 0.0                        # 장면 처음/끝 페이드(초)
    motion: str = DEFAULT_MOTION             # 없음 / 줌인·줌아웃 / 패닝

    def __post_init__(self) -> None:
        w, h = self.size
        self._rgba_target: np.ndarray | None = None
        self._layers = None
        self._light_outline: np.ndarray | None = None
        self._light_full: np.ndarray | None = None
        self._photo: np.ndarray | None = None
        self._turb: np.ndarray | None = None
        self._grain: np.ndarray | None = None
        self._particles: np.ndarray | None = None
        self._prepare()

    # ------------------------------------------------------------- 준비
    def _prepare(self) -> None:
        w, h = self.size
        eff = self.effect if self.effect in EFFECTS else DEFAULT_EFFECT
        self.effect = eff

        if self.target is None and self.source is None:
            raise ValueError("장면에 그림이 없습니다.")

        target = self.target
        if target is None and self.source is not None and eff != "reveal":
            target = se.sand_image(self.source, self.size, self.preset, "final")
            self.target = target
        if target is not None:
            t = se.cover_crop(target.convert("RGB"), self.size)
            self._target_rgb = np.asarray(t, dtype=np.float32) / 255.0

        if eff == "zoom":
            # 확대를 위해 조금 크게 한 번만 만들어 둔다
            big = int(round(max(w, h) * 0.14))
            base = self.target if self.target is not None else target
            if base is None and self.source is not None:
                base = se.sand_image(self.source, self.size, self.preset, "final")
                self.target = base
            src = se.cover_crop(base.convert("RGB"), (w + big, h + big))
            self._big = np.asarray(src, dtype=np.float32) / 255.0
            self._big_size = (w + big, h + big)
            return

        # 리빌·모래 전환은 '원본 → 모래' 두 층이 필요하다
        base_src = self.source
        if base_src is None:
            base_src = self.target if self.target is not None else target
        assert base_src is not None
        self._layers = se.analyze(base_src, self.size, self.preset, seed=self.seed)
        L = self._layers
        self._light_outline = L.light(outline=0.85, tone_amt=0.0, grain_amt=0.85)
        self._light_full = L.light(outline=1.0, tone_amt=1.0, bloom=0.30)
        self._turb = _turbulence(h, w, self.seed + 11)
        self._grain = L.grain

        # 원본을 어둑하게 깔아 두는 '사진 판'
        photo = se.cover_crop(base_src.convert("RGB"), self.size)
        pr = np.asarray(photo, dtype=np.float32) / 255.0
        g = 0.299 * pr[..., 0] + 0.587 * pr[..., 1] + 0.114 * pr[..., 2]
        g = np.clip((g - 0.02) * 0.72, 0.0, 1.0)
        tint = np.array([1.0, 0.72, 0.42], dtype=np.float32)
        self._photo = (g[..., None] ** 1.15) * tint * 0.55

        # 흩날리는 모래 알갱이
        rng = np.random.default_rng((self.seed * 7919) & 0xFFFFFFFF)
        n = 520
        self._particles = np.stack([
            rng.random(n).astype(np.float32),          # y (0~1)
            rng.random(n).astype(np.float32),          # x
            rng.random(n).astype(np.float32),          # 크기
        ], axis=1)

    # ------------------------------------------------------------- 그리기
    def count(self) -> int:
        return max(2, int(round(self.duration * self.fps)))

    def frame(self, i: int) -> Image.Image:
        n = self.count()
        p = float(i) / float(max(n - 1, 1))
        if self.effect == "zoom":
            img = self._frame_zoom(p)
        elif self.effect == "blow":
            img = self._frame_blow(p)
        elif self.effect == "sand":
            img = self._frame_sand(p)
        else:
            img = self._frame_reveal(p)
        img = self._apply_motion(img, p)
        img = self._apply_fade(img, p)
        if self.subtitle is not None:
            img = self._apply_subtitle(img, p)
        return img

    def _apply_motion(self, img: Image.Image, p: float) -> Image.Image:
        """은은한 줌·패닝 — 자막을 얹기 전에 화면만 살짝 움직인다."""
        m = self.motion or DEFAULT_MOTION
        if m == "none" or m not in MOTIONS:
            return img
        w, h = self.size
        e = _ease(p)
        zoom = 0.06
        if m == "zoom_in":
            s = 1.0 - zoom * e
        elif m == "zoom_out":
            s = 1.0 - zoom * (1.0 - e)
        else:
            s = 1.0 - zoom
        cw, ch = max(2, int(round(w * s))), max(2, int(round(h * s)))
        if m == "pan_left":
            frac = 1.0 - e          # 화면이 왼쪽으로 흘러간다
        elif m == "pan_right":
            frac = e
        else:
            frac = 0.5
        x = int(round((w - cw) * frac))
        y = int(round((h - ch) * 0.5))
        return img.crop((x, y, x + cw, y + ch)).resize((w, h), Image.BILINEAR)

    def _apply_fade(self, img: Image.Image, p: float) -> Image.Image:
        if self.fade <= 0 or self.duration <= 0:
            return img
        f = self.fade / max(self.duration, 0.01)
        k = 1.0
        if p < f:
            k = p / f
        elif p > 1.0 - f:
            k = (1.0 - p) / f
        k = min(max(k, 0.0), 1.0)
        if k >= 0.999:
            return img
        a = np.asarray(img, dtype=np.float32) * k
        return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGB")

    def _apply_subtitle(self, img: Image.Image, p: float) -> Image.Image:
        assert self.subtitle is not None
        alpha = 1.0
        t_in, t_out = 0.16, 0.16
        if p < t_in:
            alpha = p / t_in
        elif p > 1.0 - t_out:
            alpha = (1.0 - p) / t_out
        alpha = min(max(alpha, 0.0), 1.0)
        sub = self.subtitle
        if alpha < 0.999:
            a = sub.getchannel("A").point(lambda v: int(v * alpha))
            sub = sub.copy()
            sub.putalpha(a)
        out = img.convert("RGBA")
        out.alpha_composite(sub)
        return out.convert("RGB")

    # ---------------------------------------------------------- 효과별
    def _fill_mask(self, order: np.ndarray, t: float, soft: float = 0.26) -> np.ndarray:
        """t 가 0→1 로 갈수록 order 가 작은 곳부터 채워지는 마스크."""
        m = 1.0 - se.smoothstep(order, t - soft, t + 0.03)
        return np.clip(m, 0.0, 1.0)

    def _fill_order(self) -> np.ndarray:
        """무엇부터 모래로 덮일지 — 밝은 곳(얼굴)부터, 어두운 곳(머리카락)은 나중에."""
        L = self._layers
        if L is None:
            return self._turb
        detail = 0.5 + 0.5 * self._grain
        return np.clip(0.42 * self._turb + 0.26 * detail + 0.32 * (1.0 - L.tone), 0.0, 1.0)

    def _frame_reveal(self, p: float) -> Image.Image:
        """1단계 윤곽선 → 2단계 모래 명암(눈·입·표정)."""
        assert self._light_outline is not None and self._light_full is not None
        L = self._layers
        assert L is not None
        w, h = self.size

        if p < 0.42:
            # 1단계 — 위에서부터 윤곽선이 그려진다
            q = p / 0.42
            order = np.clip(0.62 * self._turb + 0.38 * np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None], 0, 1)
            m = self._fill_mask(order, q * 1.30 - 0.10, 0.22)
            light = self._light_outline * m * (0.40 + 0.60 * _ease_out(q)) + 0.010 + 0.016 * q
        else:
            # 2단계 — 모래 명암이 차오르며 눈·입·표정이 완성된다
            q = (p - 0.42) / 0.58
            e = _ease(q)
            bloom = 0.42 * max(0.0, (q - 0.58) / 0.42)
            light_full = L.light(outline=1.0, tone_amt=min(1.0, 0.25 + 0.75 * e), bloom=bloom)
            w = _ease_out(min(1.0, q * 1.25))
            light = self._light_outline * (1.0 - w) + light_full * w
            # 모래가 위에서 아래로 쏟아지듯 아주 옅은 결
            band = se.smoothstep(np.linspace(0.0, 1.0, h, dtype=np.float32) + 0.35 * (1.0 - e), e * 1.2 - 0.25, e * 1.2 + 0.10)
            light = light * (0.90 + 0.13 * band)[:, None]
            light = light * (0.96 + 0.07 * self._turb)
        # 알갱이가 아주 조금씩 살아 움직이게
        k = int(p * 37) % 41
        light = light * (1.0 + 0.05 * np.roll(self._grain, k, axis=0) * (0.25 + 0.75 * p))
        return se.pil_from_float(se.colorize(np.clip(light, 0.0, 1.0)))

    def _frame_sand(self, p: float) -> Image.Image:
        """사진이 모래로 덮여 간다."""
        e = _ease(p)
        n = 0.62 * self._fill_order() + 0.38 * self._turb if self._layers is not None else self._turb
        m = self._fill_mask(np.clip(n, 0, 1), e * 1.30 - 0.12, 0.22)
        assert self._light_full is not None
        sand = se.colorize(np.clip(self._light_full, 0, 1))
        photo = self._photo
        if photo is None:
            photo = np.zeros_like(sand)
        rgb = photo * (1.0 - m[..., None]) + sand * m[..., None]
        # 넘어가는 동안 모래알이 더 살아난다
        burst = 0.22 * np.sin(np.pi * min(max(p, 0), 1))
        rgb = rgb * (1.0 + burst * self._grain[..., None])
        return se.pil_from_float(np.clip(rgb, 0.0, 1.0))

    def _frame_blow(self, p: float) -> Image.Image:
        """바람에 모래가 흩날리며 그림이 드러난다."""
        e = _ease(p)
        assert self._light_full is not None
        sand = se.colorize(np.clip(self._light_full, 0, 1))
        shift = int(round(e * self.size[1] * 0.35))
        wind = np.roll(self._turb, shift, axis=1)
        wind = np.roll(wind, -int(round(e * self.size[0] * 0.10)), axis=0)
        m = self._fill_mask(np.clip(wind, 0, 1), e * 1.30 - 0.12, 0.26)
        rgb = sand * m[..., None] * (0.35 + 0.65 * _ease_out(p))
        # 날리는 모래알
        rgb = self._add_particles(rgb, p)
        # 바탕의 옅은 빛
        rgb = rgb + (1.0 - _ease_out(p)) * 0.05 * self._grain[..., None] * (1.0 - m[..., None])
        return se.pil_from_float(np.clip(rgb, 0.0, 1.0))

    def _add_particles(self, rgb: np.ndarray, p: float) -> np.ndarray:
        h, w = rgb.shape[:2]
        pts = self._particles
        if pts is None:
            return rgb
        keep = int(len(pts) * (0.35 + 0.65 * abs(1.0 - 2.0 * p)))
        pts = pts[: max(keep, 1)]
        wind = int(round(p * w * 0.55))
        ys = ((pts[:, 0] * h + p * h * 0.35) % h).astype(np.int32)
        xs = ((pts[:, 1] * w + wind) % w).astype(np.int32)
        bright = (0.30 + 0.70 * pts[:, 2]).astype(np.float32)
        out = rgb.copy()
        for dy in range(0, 3):
            yy = np.clip(ys + dy, 0, h - 1)
            out[yy, xs] += (bright * (1.0 - dy * 0.28))[:, None] * np.array([1.0, 0.78, 0.45], dtype=np.float32)[None, :]
        return out

    def _frame_zoom(self, p: float) -> Image.Image:
        e = _ease(p)
        bw, bh = self._big_size
        w, h = self.size
        scale = 1.0 - 0.10 * e          # 크게 잡아 둔 그림에서 점점 좁게 오려 낸다
        cw, ch = int(round(bw * scale)), int(round(bh * scale))
        cx, cy = bw // 2, int(bh * 0.42)
        left = max(0, min(cx - cw // 2, bw - cw))
        top = max(0, min(cy - ch // 2, bh - ch))
        crop = self._big[top:top + ch, left:left + cw]
        img = Image.fromarray(np.clip(crop * 255.0, 0, 255).astype(np.uint8), "RGB").resize((w, h), Image.BILINEAR)
        if self._grain is not None:
            arr = np.asarray(img, dtype=np.float32) / 255.0
            k = int(p * 53) % 47
            arr = arr * (1.0 + 0.05 * np.roll(self._grain, k, axis=1)[..., None])
            img = se.pil_from_float(np.clip(arr, 0, 1))
        return img

    # ------------------------------------------------------------- 기타
    def frames(self) -> Iterator[Image.Image]:
        for i in range(self.count()):
            yield self.frame(i)
