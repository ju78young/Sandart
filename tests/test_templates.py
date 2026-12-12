"""스토리보드 템플릿 검사 — 5종 구성과 기본 그림 생성."""
from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from sandart import templates as tp
from sandart.storyboard import Project, Scene


def test_five_templates_with_scenes() -> None:
    items = tp.templates()
    assert len(items) == 5
    keys = {t.key for t in items}
    assert len(keys) == 5
    for t in items:
        assert t.title and t.desc and t.use
        assert t.ratio in ("9:16", "16:9")
        assert t.count >= 3
        assert 6.0 <= t.total() <= 20.0
        for sc in t.scenes:
            assert sc.art in tp.ARTWORKS, sc.art
            assert sc.effect in ("reveal", "sand", "blow", "zoom")
            assert 0.5 <= sc.duration <= 60.0
            assert sc.subtitle
            assert sc.prompt and sc.prompt.isascii()


def test_template_names_cover_requests() -> None:
    titles = " ".join(t.title for t in tp.templates())
    for word in ("윱씨라디오", "바다", "추모", "행사", "비"):
        assert word in titles


def test_find_and_titles() -> None:
    t = tp.find("ybs-opening")
    assert t is not None and t.ratio == "9:16"
    assert tp.find("없는키") is None
    assert tp.template_titles() == [x.title for x in tp.templates()]


@pytest.mark.parametrize("art", sorted(tp.ARTWORKS))
def test_each_artwork_is_generated_as_sand_image(art: str) -> None:
    img = tp.artwork(art, (180, 320))
    assert isinstance(img, Image.Image)
    assert img.size == (180, 320)
    assert img.mode == "RGB"


def test_build_scenes_creates_files(tmp_path: Path) -> None:
    t = tp.find("memory-reveal")
    scenes = tp.build_scenes(t, out_dir=tmp_path, size=(180, 320))
    assert len(scenes) == t.count
    for sc, tsc in zip(scenes, t.scenes):
        assert isinstance(sc, Scene)
        assert Path(sc.image).exists()
        im = Image.open(sc.image)
        assert im.size == (180, 320)
        assert sc.effect == tsc.effect and sc.subtitle == tsc.subtitle
        assert sc.duration == tsc.duration and sc.preset == tsc.preset
        assert sc.name == tsc.prompt          # 추천 프롬프트를 장면에 남겨 둔다
    # 두 번째 호출은 같은 파일을 다시 쓰지 않는다(캐시)
    first = [Path(s.image).stat().st_mtime for s in scenes]
    again = tp.build_scenes(t, out_dir=tmp_path, size=(180, 320))
    assert [Path(s.image).stat().st_mtime for s in again] == first


def test_template_project_round_trip(tmp_path: Path) -> None:
    t = tp.find("event-intro")
    scenes = tp.build_scenes(t, out_dir=tmp_path / "imgs", size=(160, 90))
    p = Project(title="행사", ratio=t.ratio, scenes=scenes)
    path = p.save(tmp_path / "t.sandart")
    back = Project.load(path)
    assert back.ratio == "16:9"
    assert [s.subtitle for s in back.scenes] == [s.subtitle for s in scenes]
    assert back.total_duration() == pytest.approx(sum(sc.duration for sc in scenes))
