"""리빌·전환 효과 검사 — 프레임이 시간 순서대로 제대로 쌓이는지."""
from __future__ import annotations

import numpy as np
import pytest
from PIL import Image

from sandart import sandengine as se
from sandart.reveal import EFFECTS, SceneFrames
from tests.make_sample import sample_photo

SIZE = (180, 320)


def _target() -> Image.Image:
    return se.sand_image(sample_photo((300, 400)), SIZE, "portrait")


def test_effect_list():
    assert set(EFFECTS) == {"reveal", "sand", "blow", "zoom"}
    assert all(EFFECTS.values())


def test_frame_count_follows_duration():
    sf = SceneFrames(size=SIZE, fps=10, duration=1.0, effect="reveal",
                     target=_target(), source=sample_photo((300, 400)))
    assert sf.count() == 10


@pytest.mark.parametrize("effect", ["reveal", "sand", "blow", "zoom"])
def test_every_effect_returns_right_size(effect: str):
    sf = SceneFrames(size=SIZE, fps=6, duration=0.5, effect=effect,
                     target=_target(), source=sample_photo((300, 400)))
    f0 = sf.frame(0)
    f1 = sf.frame(sf.count() - 1)
    assert f0.size == SIZE and f1.size == SIZE
    assert f0.mode == "RGB"


def test_reveal_brightens_over_time():
    src = sample_photo((300, 400))
    sf = SceneFrames(size=SIZE, fps=20, duration=2.0, effect="reveal", target=_target(), source=src)
    means = [float(np.asarray(sf.frame(i), dtype=np.float32).mean()) for i in (0, 5, 10, 20, 30, 39)]
    assert means[-1] > means[0] + 15
    # 중간 단계가 마지막보다 어둡다(서서히 드러난다)
    assert means[1] < means[-1]
    assert means[2] < means[-1]


def test_reveal_outline_stage_has_few_bright_pixels():
    src = sample_photo((300, 400))
    sf = SceneFrames(size=SIZE, fps=20, duration=2.0, effect="reveal", target=_target(), source=src)
    early = np.asarray(sf.frame(4), dtype=np.float32).mean(axis=2)
    late = np.asarray(sf.frame(sf.count() - 1), dtype=np.float32).mean(axis=2)
    assert (early > 90).mean() < (late > 90).mean()


def test_zoom_actually_zooms():
    sf = SceneFrames(size=SIZE, fps=10, duration=1.0, effect="zoom", target=_target())
    a = np.asarray(sf.frame(0), dtype=np.float32)
    b = np.asarray(sf.frame(sf.count() - 1), dtype=np.float32)
    assert a.shape == b.shape == (SIZE[1], SIZE[0], 3)
    assert not np.allclose(a, b)


def test_subtitle_is_drawn():
    from sandart.subtitles import render_subtitle

    sub = render_subtitle("모래로 그린 얼굴", SIZE)
    assert sub is not None and sub.size == SIZE
    sf = SceneFrames(size=SIZE, fps=6, duration=1.0, effect="zoom", target=_target(), subtitle=sub)
    frame = sf.frame(3)
    bottom = np.asarray(frame, dtype=np.float32)[int(SIZE[1] * 0.75):, :, :]
    assert bottom.max() > 200      # 흰 자막이 들어갔다


def test_missing_image_raises():
    with pytest.raises(ValueError):
        SceneFrames(size=SIZE, fps=5, duration=1.0, effect="reveal")
