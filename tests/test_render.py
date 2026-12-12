"""영상 합성 검사 — 진짜 MP4 를 만들어 ffprobe 로 확인한다."""
from __future__ import annotations

from pathlib import Path

import pytest

from sandart import config, render
from sandart.storyboard import Project, Scene
from sandart import sandengine as se

pytestmark = pytest.mark.skipif(not config.find_tool("ffmpeg"), reason="FFmpeg 이 없습니다")

FROM_SAMPLE = None


def _scene_image(tmp: Path, name: str, size=(1080, 1920)) -> str:
    from tests.make_sample import sample_photo

    p = tmp / name
    se.sand_image(sample_photo((300, 400)), size, "portrait").save(p)
    return str(p)


def test_render_two_scenes_with_bgm(tmp_path: Path):
    img = _scene_image(tmp_path, "a.png")
    src = tmp_path / "src.png"
    from tests.make_sample import sample_photo

    sample_photo((300, 400)).save(src)
    bgm = tmp_path / "bgm.m4a"
    import subprocess

    subprocess.run([config.find_tool("ffmpeg"), "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "sine=frequency=220:duration=6", str(bgm)], check=True)

    p = Project(title="검사영상", ratio="9:16", fps=12, bgm=str(bgm), fade_in=0.3, fade_out=0.3)
    p.add(Scene(image=img, source=str(src), effect="reveal", duration=1.0, subtitle="첫 장면"))
    p.add(Scene(image=img, effect="zoom", duration=1.0, subtitle="두 번째 장면"))
    out = tmp_path / "out.mp4"
    info = render.render_project(p, out, cross_fade=0.3)

    assert out.exists() and out.stat().st_size > 5000
    assert info["ok"] and info["scenes"] == 2
    assert info["width"] == 1080 and info["height"] == 1920
    assert info["vcodec"] == "h264"
    assert info["has_audio"], "음악이 들어가지 않았습니다"
    assert 1.4 <= info["duration"] <= 2.2, info["duration"]


def test_render_without_bgm_adds_silent_track(tmp_path: Path):
    img = _scene_image(tmp_path, "b.png")
    p = Project(title="무음", ratio="16:9", fps=12)
    p.add(Scene(image=img, effect="sand", duration=0.8))
    out = tmp_path / "silent.mp4"
    info = render.render_project(p, out)
    assert out.exists()
    assert info["width"] == 1920 and info["height"] == 1080
    assert info["has_audio"]     # 플레이어 호환용 무음 트랙


def test_render_video_clip_scene(tmp_path: Path):
    # 먼저 짧은 클립을 하나 만들고, 그 클립을 장면으로 넣는다
    img = _scene_image(tmp_path, "c.png")
    p1 = Project(title="clip", ratio="9:16", fps=12)
    p1.add(Scene(image=img, effect="zoom", duration=0.8))
    clip = tmp_path / "clip.mp4"
    render.render_project(p1, clip)

    p2 = Project(title="with-clip", ratio="9:16", fps=12)
    p2.add(Scene(kind="video", image=str(clip), effect="zoom", duration=0.8, subtitle="작가의 손"))
    out = tmp_path / "with_clip.mp4"
    info = render.render_project(p2, out)
    assert out.exists()
    assert info["duration"] > 0.5


def test_render_without_scenes_raises(tmp_path: Path):
    p = Project(title="빈 것")
    with pytest.raises(render.RenderError):
        render.render_project(p, tmp_path / "none.mp4")


def test_ffprobe_reads_own_output(tmp_path: Path):
    img = _scene_image(tmp_path, "d.png")
    p = Project(title="probe", ratio="9:16", fps=12)
    p.add(Scene(image=img, effect="blow", duration=0.6))
    out = tmp_path / "probe.mp4"
    render.render_project(p, out)
    info = render.ffprobe_info(out)
    assert info["fps"].startswith("12")
    assert info["duration"] > 0.3


# ------------------------------------------------ v1.1.0 — 모션·음량 평준화
def test_audio_chain_modes():
    p = Project(title="x", bgm_volume=0.8, fade_in=0.5, fade_out=0.5)
    loud = render._audio_chain(10.0, p, "loudnorm")
    assert "loudnorm=I=-16" in loud and "aresample=48000" in loud
    assert "volume=0.80" in loud and "afade=t=in" in loud and "afade=t=out" in loud
    dyn = render._audio_chain(10.0, p, "dynaudnorm")
    assert "dynaudnorm" in dyn and "loudnorm" not in dyn
    plain = render._audio_chain(10.0, p, "plain")
    assert "loudnorm" not in plain and "dynaudnorm" not in plain


def test_video_motion_filter():
    assert render._video_motion_filter("none", 320, 180, 12, 2.0) == ""
    zoom = render._video_motion_filter("zoom_in", 320, 180, 12, 2.0)
    assert "zoompan" in zoom and "s=320x180" in zoom
    pan = render._video_motion_filter("pan_left", 320, 180, 12, 2.0)
    assert "crop=320:180" in pan and "iw-ow" in pan


def test_render_with_motion_and_loudnorm(tmp_path: Path):
    img = _scene_image(tmp_path, "m.png")
    bgm = tmp_path / "bgm2.m4a"
    import subprocess

    subprocess.run([config.find_tool("ffmpeg"), "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "sine=frequency=330:duration=6", str(bgm)], check=True)
    p = Project(title="모션", ratio="9:16", fps=12, bgm=str(bgm), fade_in=0.3, fade_out=0.3,
                motion="zoom_in", normalize_audio=True)
    p.add(Scene(image=img, effect="reveal", duration=1.0, subtitle="천천히 줌"))
    p.add(Scene(image=img, effect="sand", duration=1.0, subtitle="두 번째"))
    out = tmp_path / "motion.mp4"
    info = render.render_project(p, out, cross_fade=0.3)
    assert out.exists() and info["ok"]
    assert info["motion"] == "zoom_in"
    assert info["audio_mode"] == "loudnorm", info.get("audio_mode")
    assert info["bgm"] and info["has_audio"]


def test_render_motion_on_video_clip(tmp_path: Path):
    img = _scene_image(tmp_path, "v.png")
    p1 = Project(title="clip", ratio="16:9", fps=12)
    p1.add(Scene(image=img, effect="zoom", duration=0.8))
    clip = tmp_path / "vclip.mp4"
    render.render_project(p1, clip)

    p2 = Project(title="pan", ratio="16:9", fps=12, motion="pan_right", normalize_audio=False)
    p2.add(Scene(kind="video", image=str(clip), effect="zoom", duration=0.8, subtitle="패닝"))
    out = tmp_path / "pan.mp4"
    info = render.render_project(p2, out)
    assert out.exists() and info["ok"]
    assert info["motion"] == "pan_right"
    assert info["duration"] > 0.5
