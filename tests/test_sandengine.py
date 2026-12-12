"""모래 변환 엔진 검사 — 사진이 정말 모래 그림처럼 바뀌는지 수치로 확인한다."""
from __future__ import annotations

import numpy as np
import pytest
from PIL import Image

from sandart import sandengine as se

sys_path_added = False


def _img(w: int = 360, h: int = 450) -> Image.Image:
    from tests.make_sample import sample_photo

    return sample_photo((w, h))


def test_presets_have_prompts():
    for key in ("portrait", "landscape", "title"):
        p = se.preset(key)
        assert p["label"]
        assert len(p["prompt"]) > 20
        assert "negative" in p
    assert se.preset("없는프리셋")["label"] == se.PRESETS[se.DEFAULT_PRESET]["label"]


def test_cover_crop_keeps_size_and_ratio():
    img = Image.new("RGB", (300, 500), "gray")
    out = se.cover_crop(img, (200, 200))
    assert out.size == (200, 200)
    out2 = se.cover_crop(img, (400, 200))
    assert out2.size == (400, 200)


def test_sand_image_size_and_darkness():
    img = _img()
    final = se.sand_image(img, (270, 480), "portrait")
    assert final.size == (270, 480)
    a = np.asarray(final, dtype=np.float32)
    # 모래판은 어둡고 따뜻하다 — 평균이 밝지 않고, R > G > B
    assert a.mean() < 140
    r, g, b = a[..., 0].mean(), a[..., 1].mean(), a[..., 2].mean()
    assert r > g > b


def test_outline_is_fainter_than_final():
    img = _img()
    layers = se.analyze(img, (270, 480), "portrait")
    outline = np.asarray(se.sand_image(img, (270, 480), "portrait", "outline", layers=layers), dtype=np.float32)
    final = np.asarray(layers.image(outline=1.0, tone_amt=1.0), dtype=np.float32)
    assert outline.mean() < final.mean() * 0.75
    # 윤곽선은 '선'이어야 하므로 대부분이 어둡다
    dark_ratio = float((outline.mean(axis=2) < 40).mean())
    assert dark_ratio > 0.55


def test_stage_compare_is_split():
    img = _img()
    layers = se.analyze(img, (200, 320), "portrait")
    cmp = se.sand_image(img, (200, 320), "portrait", "compare", layers=layers)
    assert cmp.size == (200, 320)
    arr = np.asarray(cmp, dtype=np.float32)
    left = arr[:, :90].mean()
    right = arr[:, 110:].mean()
    assert right > left          # 오른쪽(완성)이 더 밝다


def test_analyze_is_reproducible_with_seed():
    img = _img()
    a = se.analyze(img, (180, 300), "portrait", seed=4242)
    b = se.analyze(img, (180, 300), "portrait", seed=4242)
    assert np.allclose(a.grain, b.grain)
    assert np.allclose(a.tone, b.tone)


def test_background_cut_darkens_border():
    img = _img()
    layers = se.analyze(img, (240, 400), "portrait")
    assert float(layers.bg.max()) > 0.3          # 배경을 찾았다
    final = np.asarray(layers.image(), dtype=np.float32).mean(axis=2)
    border = final[:20, :].mean()
    center = final[160:240, 90:150].mean()
    assert center > border * 1.5


def test_face_layers_are_weighted():
    img = _img()
    layers = se.analyze(img, (240, 400), "portrait")
    assert layers.face.shape == layers.tone.shape
    assert float(layers.face.max()) > 0.2


def test_blur_softens_and_keeps_shape():
    a = np.zeros((60, 80), dtype=np.float32)
    a[30, 40] = 1.0
    b = se.blur_f(a, 4)
    assert b.shape == a.shape
    assert b[30, 40] < 1.0
    assert b[30, 40] > 0.0
    assert abs(float(b.sum()) - float(a.sum())) < 0.2


@pytest.mark.parametrize("preset_key", ["portrait", "landscape", "title"])
def test_all_presets_render(preset_key: str):
    out = se.sand_image(_img(200, 260), (160, 260), preset_key)
    assert out.mode == "RGB"
    assert out.size == (160, 260)
