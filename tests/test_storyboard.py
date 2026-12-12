"""스토리보드·자막 검사."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from sandart import config
from sandart.storyboard import Project, Scene, canvas_size
from sandart.subtitles import render_caption, render_subtitle, wrap_text, _font


def test_canvas_sizes():
    assert canvas_size("9:16") == (1080, 1920)
    assert canvas_size("16:9") == (1920, 1080)
    assert canvas_size("이상한값") == (1080, 1920)


def test_scene_duration_is_clamped():
    sc = Scene.from_dict({"duration": 0.01})
    assert sc.duration >= 0.5
    sc2 = Scene.from_dict({"duration": 999})
    assert sc2.duration <= 60.0
    sc3 = Scene.from_dict({"effect": "없는효과"})
    assert sc3.effect in ("reveal", "sand", "blow", "zoom")


def test_project_add_move_remove_duplicate(tmp_path: Path):
    img = tmp_path / "a.png"
    Image.new("RGB", (20, 20), "black").save(img)
    p = Project(title="검사")
    p.add(Scene(image=str(img), subtitle="하나"))
    p.add(Scene(image=str(img), subtitle="둘"))
    p.add(Scene(image=str(img), subtitle="셋"))
    assert [s.subtitle for s in p.scenes] == ["하나", "둘", "셋"]
    assert p.total_duration() == 15.0

    j = p.move(0, 1)
    assert j == 1 and p.scenes[0].subtitle == "둘"

    i = p.duplicate(0)
    assert i == 1 and len(p.scenes) == 4 and p.scenes[1].subtitle == "둘"

    p.remove(0)
    assert len(p.scenes) == 3

    # 끝에서 더 움직이지 않는다
    assert p.move(len(p.scenes) - 1, 1) == len(p.scenes) - 1


def test_project_save_and_load(tmp_path: Path):
    img = tmp_path / "a.png"
    Image.new("RGB", (20, 20), "black").save(img)
    p = Project(title="제목", ratio="16:9", fps=24, bgm="/tmp/x.mp3", fade_in=1.5, fade_out=2.5)
    p.add(Scene(image=str(img), effect="blow", duration=3.0, subtitle="자막"))
    path = p.save(tmp_path / "proj.sandart")
    assert Path(path).exists()

    q = Project.load(path)
    assert q.title == "제목"
    assert q.ratio == "16:9"
    assert q.fps == 24
    assert len(q.scenes) == 1
    assert q.scenes[0].effect == "blow"
    assert q.scenes[0].subtitle == "자막"
    assert q.total_duration() == 3.0


def test_unusable_scene_is_skipped():
    p = Project()
    p.add(Scene(image="/없는/파일.png"))
    assert p.usable_scenes() == []


def test_wrap_text_breaks_long_korean():
    f = _font(40, config.find_korean_font())
    lines = wrap_text("아주 긴 한국어 문장을 폭에 맞춰서 여러 줄로 나누어 봅니다", f, 300)
    assert len(lines) >= 2
    assert all(len(ln) > 0 for ln in lines)


def test_subtitle_empty_is_none():
    assert render_subtitle("", (200, 300)) is None
    assert render_subtitle("   ", (200, 300)) is None


def test_subtitle_sits_at_bottom_and_is_centred():
    sub = render_subtitle("가운데 정렬 확인", (400, 600))
    assert sub is not None and sub.mode == "RGBA"
    a = np.asarray(sub)[:, :, 3]
    ys, xs = np.nonzero(a)
    assert ys.mean() > 600 * 0.6                 # 아래쪽
    assert abs(xs.mean() - 200) < 40             # 가운데


def test_caption_on_image_keeps_size():
    im = Image.new("RGB", (300, 400), (20, 20, 20))
    out = render_caption(im, "자막 얹기")
    assert out.size == im.size
    arr = np.asarray(out)
    assert arr.max() > 180


def test_project_motion_and_audio_round_trip(tmp_path: Path):
    img = tmp_path / "m.png"
    Image.new("RGB", (20, 20), "black").save(img)
    p = Project(title="감성", motion="pan_left", normalize_audio=False)
    p.add(Scene(image=str(img)))
    back = Project.from_dict(p.to_dict())
    assert back.motion == "pan_left"
    assert back.normalize_audio is False
    bad = Project.from_dict({"motion": "이상한값", "scenes": []})
    assert bad.motion == "none"
    assert bad.normalize_audio is True
