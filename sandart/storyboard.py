"""스토리보드 — 장면 목록과 프로젝트 저장(.sandart 파일 = JSON)."""
from __future__ import annotations

import copy
import json
import uuid
from dataclasses import dataclass, field, asdict
from pathlib import Path

from .reveal import DEFAULT_EFFECT, DEFAULT_MOTION, EFFECTS, MOTIONS

RATIOS = {"9:16": (1080, 1920), "16:9": (1920, 1080)}
DEFAULT_RATIO = "9:16"


def canvas_size(ratio: str) -> tuple[int, int]:
    return RATIOS.get(ratio, RATIOS[DEFAULT_RATIO])


@dataclass
class Scene:
    """스토리보드 한 칸.

    kind   : "image" (모래 그림·로컬 사진) 또는 "video" (mp4 클립)
    image  : 보여 줄 그림 파일
    source : 그 그림을 만든 원본 사진(있으면 '리빌'에서 처음 상태로 쓴다)
    effect : reveal / sand / blow / zoom
    """

    kind: str = "image"
    image: str = ""
    source: str = ""
    effect: str = DEFAULT_EFFECT
    duration: float = 5.0
    subtitle: str = ""
    preset: str = "portrait"
    name: str = ""
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])

    def usable(self) -> bool:
        return bool(self.image) and Path(self.image).exists()

    def effect_label(self) -> str:
        return EFFECTS.get(self.effect, EFFECTS[DEFAULT_EFFECT])

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Scene":
        known = {k: d[k] for k in cls.__dataclass_fields__ if k in d}  # type: ignore[attr-defined]
        sc = cls(**known)
        sc.duration = max(0.5, min(60.0, float(sc.duration)))
        if sc.effect not in EFFECTS:
            sc.effect = DEFAULT_EFFECT
        if sc.kind not in ("image", "video"):
            sc.kind = "image"
        return sc


@dataclass
class Project:
    title: str = "샌드아트"
    ratio: str = DEFAULT_RATIO
    fps: int = 30
    bgm: str = ""
    fade_in: float = 2.0
    fade_out: float = 3.0
    bgm_volume: float = 1.0
    motion: str = DEFAULT_MOTION      # 은은한 줌·패닝(없음 / zoom_in / zoom_out / pan_left / pan_right)
    normalize_audio: bool = True      # BGM 음량 평준화(loudnorm)
    scenes: list[Scene] = field(default_factory=list)
    path: str = ""

    # ---------------------------------------------------------------- 장면
    def add(self, scene: Scene, index: int | None = None) -> Scene:
        if index is None or index >= len(self.scenes):
            self.scenes.append(scene)
        else:
            self.scenes.insert(max(0, index), scene)
        return scene

    def remove(self, index: int) -> Scene | None:
        if 0 <= index < len(self.scenes):
            return self.scenes.pop(index)
        return None

    def move(self, index: int, step: int) -> int:
        j = index + step
        if 0 <= index < len(self.scenes) and 0 <= j < len(self.scenes):
            self.scenes[index], self.scenes[j] = self.scenes[j], self.scenes[index]
            return j
        return index

    def duplicate(self, index: int) -> int:
        if 0 <= index < len(self.scenes):
            sc = copy.deepcopy(self.scenes[index])
            sc.id = uuid.uuid4().hex[:8]
            self.scenes.insert(index + 1, sc)
            return index + 1
        return index

    # ---------------------------------------------------------------- 계산
    def size(self) -> tuple[int, int]:
        return canvas_size(self.ratio)

    def total_duration(self) -> float:
        return sum(max(0.5, s.duration) for s in self.scenes)

    def usable_scenes(self) -> list[Scene]:
        return [s for s in self.scenes if s.usable()]

    # ---------------------------------------------------------------- 저장
    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("path", None)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Project":
        scenes = [Scene.from_dict(s) for s in d.get("scenes", [])]
        p = cls(
            title=str(d.get("title", "샌드아트")),
            ratio=str(d.get("ratio", DEFAULT_RATIO)),
            fps=int(d.get("fps", 30) or 30),
            bgm=str(d.get("bgm", "")),
            fade_in=float(d.get("fade_in", 2.0)),
            fade_out=float(d.get("fade_out", 3.0)),
            bgm_volume=float(d.get("bgm_volume", 1.0)),
            motion=str(d.get("motion", DEFAULT_MOTION)),
            normalize_audio=bool(d.get("normalize_audio", True)),
            scenes=scenes,
        )
        if p.ratio not in RATIOS:
            p.ratio = DEFAULT_RATIO
        if p.fps not in (24, 25, 30):
            p.fps = 30
        if p.motion not in MOTIONS:
            p.motion = DEFAULT_MOTION
        return p

    def save(self, path: str | Path) -> str:
        p = Path(path)
        if p.suffix.lower() not in (".sandart", ".json"):
            p = p.with_suffix(".sandart")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        self.path = str(p)
        return str(p)

    @classmethod
    def load(cls, path: str | Path) -> "Project":
        p = Path(path)
        data = json.loads(p.read_text(encoding="utf-8"))
        proj = cls.from_dict(data)
        proj.path = str(p)
        return proj
