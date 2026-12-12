"""한글 자막 — 영상 위에 얹을 투명 PNG 판을 만든다.

FFmpeg 의 drawtext 대신 Pillow 로 직접 그려서 얹으면, 한글 글꼴·줄바꿈·외곽선이
어떤 환경에서도 똑같이 나온다.
"""
from __future__ import annotations

from PIL import Image, ImageDraw, ImageFont

from . import config


def _font(size: int, path: str = "") -> ImageFont.ImageFont:
    fp = path or config.find_korean_font()
    if fp:
        try:
            return ImageFont.truetype(fp, size, index=0)
        except Exception:
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                pass
    try:
        return ImageFont.load_default(size)
    except Exception:
        return ImageFont.load_default()


def wrap_text(text: str, font: ImageFont.ImageFont, max_width: int) -> list[str]:
    """글자 폭을 재어 줄바꿈(한글은 글자 단위)."""
    lines: list[str] = []
    for para in str(text).split("\n"):
        para = para.strip()
        if not para:
            continue
        cur = ""
        for ch in para:
            trial = cur + ch
            try:
                w = font.getlength(trial)
            except Exception:
                w = len(trial) * font.size * 0.6
            if w > max_width and cur:
                lines.append(cur)
                cur = ch
            else:
                cur = trial
        if cur:
            lines.append(cur)
    return lines


def render_subtitle(text: str, size: tuple[int, int], font_path: str = "",
                    color=(255, 246, 228, 255), stroke=(0, 0, 0, 215),
                    font_scale: float = 0.058, margin_scale: float = 0.085,
                    max_lines: int = 3) -> Image.Image | None:
    """자막 한 장(캔버스와 같은 크기의 RGBA). 자막이 없으면 None."""
    text = (text or "").strip()
    if not text:
        return None
    w, h = size
    fs = max(18, int(round(min(w, h) * font_scale)))
    font = _font(fs, font_path)
    lines = wrap_text(text, font, int(w * 0.86))
    if not lines:
        return None
    if len(lines) > max_lines:
        # 너무 길면 마지막 줄을 줄여 넣는다
        keep = lines[:max_lines - 1]
        rest = " ".join(lines[max_lines - 1:])
        while rest and font.getlength(rest + "…") > w * 0.86:
            rest = rest[:-1]
        keep.append(rest + "…")
        lines = keep

    lh = int(fs * 1.30)
    stroke_w = max(2, int(round(fs * 0.10)))
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    total = lh * len(lines)
    y = h - int(h * margin_scale) - total
    for ln in lines:
        try:
            tw = d.textlength(ln, font=font)
        except Exception:
            tw = len(ln) * fs * 0.6
        x = (w - tw) / 2
        d.text((x, y), ln, font=font, fill=color, stroke_width=stroke_w, stroke_fill=stroke,
               align="center")
        y += lh
    return img


def render_caption(image: Image.Image, text: str, font_path: str = "") -> Image.Image:
    """미리보기용 — 그림 위에 자막을 얹은 한 장."""
    if not (text or "").strip():
        return image
    sub = render_subtitle(text, image.size, font_path)
    if sub is None:
        return image
    base = image.convert("RGBA")
    base.alpha_composite(sub)
    return base.convert("RGB")
