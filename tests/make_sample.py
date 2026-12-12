"""테스트용 그림 만들기 — 사진 파일 없이도 검사할 수 있게 도형으로 그린다."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw


def sample_photo(size: tuple[int, int] = (540, 675)) -> Image.Image:
    """얼굴처럼 밝은 가운데 + 어두운 배경 + 눈·입 자국이 있는 그림."""
    w, h = size
    img = Image.new("RGB", (w, h), (150, 150, 152))
    d = ImageDraw.Draw(img)
    # 얼굴(타원) — 살색
    cx, cy = w // 2, int(h * 0.45)
    rw, rh = int(w * 0.30), int(h * 0.34)
    d.ellipse((cx - rw, cy - rh, cx + rw, cy + rh), fill=(226, 186, 158))
    # 머리카락
    d.chord((cx - rw - 8, cy - rh - 10, cx + rw + 8, cy + rh - 40), 180, 360, fill=(38, 30, 26))
    # 눈
    for dx in (-int(rw * 0.42), int(rw * 0.42)):
        d.ellipse((cx + dx - 22, cy - int(rh * 0.22) - 12, cx + dx + 22, cy - int(rh * 0.22) + 12),
                  fill=(250, 248, 244))
        d.ellipse((cx + dx - 9, cy - int(rh * 0.22) - 9, cx + dx + 9, cy - int(rh * 0.22) + 9),
                  fill=(28, 22, 18))
    # 코·입
    d.polygon([(cx, cy - 6), (cx - 16, cy + 34), (cx + 16, cy + 34)], fill=(198, 156, 130))
    d.arc((cx - 40, cy + int(rh * 0.35), cx + 40, cy + int(rh * 0.35) + 46), 200, 340, fill=(120, 60, 55), width=7)
    # 옷깃
    d.polygon([(cx - rw, h), (cx - int(rw * 0.5), cy + rh + 30), (cx, cy + rh + 90),
               (cx + int(rw * 0.5), cy + rh + 30), (cx + rw, h)], fill=(46, 48, 56))
    return img


def write_sample(path: str | Path, size: tuple[int, int] = (540, 675)) -> str:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    sample_photo(size).save(p)
    return str(p)


if __name__ == "__main__":
    import sys

    out = sys.argv[1] if len(sys.argv) > 1 else "sample_photo.png"
    print(write_sample(out))
