"""추천 프롬프트 — '글로 만들기' 창에서 골라 쓰는 모래 그림 문장 모음.

사용자는 한글 제목·설명만 보고 고르고, Draw Things 에는 영어 프롬프트가 나간다.
(그림 AI 는 영어 설명을 훨씬 잘 알아듣기 때문에 화면에는 둘을 함께 보여 준다.)

  · CATEGORIES : 카테고리 6개 × 4개 = 24개 추천 프롬프트
  · STYLES     : 모래 그림 스타일(빛·질감) 프리셋 4개
  · build_prompt() : 스타일 + 장면 설명을 한 문장으로 합친다
"""
from __future__ import annotations

from dataclasses import dataclass, field

#: 어떤 그림에도 붙는 공통 부정 프롬프트(글자·워터마크·저품질 배제)
NEGATIVE_BASE = (
    "3d render, plastic, glossy, colorful, neon, oil painting, cartoon, anime, blurry, "
    "deformed hands, extra fingers, low quality, jpeg artifacts, watermark, text, letters, "
    "logo, signature, frame"
)

#: 맥 Draw Things 샌드아트 가이드의 '공통 Negative Prompt' — 1단계 그림·2단계 I2V 모션에 같이 쓴다
COMMON_NEGATIVE = (
    "3d render, plastic, glossy, colorful, neon, water, oil painting, cartoon, anime, "
    "blurry, deformed hands, extra fingers, camera shake, zooming"
)


@dataclass(frozen=True)
class PromptIdea:
    key: str
    category: str
    title: str          # 한글 제목 — 사용자가 고르는 이름
    desc: str           # 한글 설명 — 어떤 그림인지 한 줄
    prompt: str         # 영어 프롬프트 — Draw Things 로 나가는 문장
    preset: str = "landscape"   # 모래 변환 프리셋(portrait / landscape / title)
    motion: str = ""            # 2단계 I2V(Image-to-Video) 모션 프롬프트(있으면 복사해 쓸 수 있다)


@dataclass(frozen=True)
class PromptCategory:
    key: str
    title: str
    desc: str
    icon: str
    ideas: list[PromptIdea] = field(default_factory=list)


def _idea(cat: str, key: str, title: str, desc: str, prompt: str, preset: str = "landscape",
          motion: str = "") -> PromptIdea:
    return PromptIdea(key=f"{cat}-{key}", category=cat, title=title, desc=desc, prompt=prompt,
                      preset=preset, motion=motion)


CATEGORIES: list[PromptCategory] = [
    PromptCategory(
        key="sea", title="바다 · 노을", icon="🌅",
        desc="따뜻한 빛과 물결 — 인사말·감성 오프닝에 잘 어울립니다",
        ideas=[
            _idea("sea", "sunset", "노을 지는 바다",
                  "수평선으로 해가 지고 잔물결이 빛나는 장면",
                  "a quiet sea at sunset, the sun touching the horizon, gentle waves catching warm "
                  "golden light, thin clouds, calm and warm mood"),
            _idea("sea", "gulls", "파도 위 갈매기",
                  "모래 위로 파도가 밀려오고 갈매기 몇 마리가 나는 장면",
                  "waves rolling onto a wet sand beach, three seagulls flying low, sea foam, "
                  "soft morning light, wide open sky"),
            _idea("sea", "lighthouse", "등대와 밤바다",
                  "어두운 바다 위 등대 불빛이 멀리 비추는 장면",
                  "a lighthouse on a rock at night, its beam sweeping across a dark sea, "
                  "stars, distant moonlit water, quiet and lonely mood"),
            _idea("sea", "footprints", "모래사장 발자국",
                  "젖은 모래 위로 발자국이 이어지고 빛이 스며드는 장면",
                  "footprints on wet sand leading to the sea, low evening sun, shining wet surface, "
                  "gentle reflections, nostalgic mood"),
        ],
    ),
    PromptCategory(
        key="radio", title="라디오 · 방송", icon="🎙",
        desc="윱씨라디오·방송 오프닝에 쓰는 마이크와 전파 이미지",
        ideas=[
            _idea("radio", "mic", "스튜디오 마이크",
                  "어두운 스튜디오 가운데 스탠드 마이크 하나가 빛을 받는 장면",
                  "a broadcast microphone on a stand in a dark radio studio, warm rim light, "
                  "sound-proof wall panels blurred behind, focused and professional mood",
                  preset="portrait"),
            _idea("radio", "waves", "전파와 음파",
                  "마이크에서 둥근 음파가 퍼져 나가는 장면",
                  "concentric sound waves radiating from a microphone, glowing rings of light, "
                  "deep dark background, abstract and elegant", preset="portrait"),
            _idea("radio", "tower", "라디오 타워",
                  "언덕 위 송신탑과 붉은 불빛, 새벽 하늘",
                  "a radio transmission tower on a hill before sunrise, red warning lights, "
                  "thin morning mist, wide silhouette, calm blue sky"),
            _idea("radio", "headphones", "헤드폰 듣는 사람",
                  "헤드폰을 쓴 사람의 옆모습 실루엣과 따뜻한 빛",
                  "side profile silhouette of a person wearing headphones, warm backlight, "
                  "dark room, music notes faint in the air, intimate mood", preset="portrait"),
        ],
    ),
    PromptCategory(
        key="people", title="인물 · 실루엣", icon="👤",
        desc="얼굴이 잘 드러나는 인물 묘사 — 기억·추모·감사 영상에",
        ideas=[
            _idea("people", "child", "손 내미는 아이",
                  "어른에게 손을 내미는 아이의 실루엣",
                  "silhouette of a small child reaching out a hand toward the viewer, warm light "
                  "behind, simple and emotional, dark background", preset="portrait"),
            _idea("people", "couple", "부부 실루엣",
                  "노을 앞에 나란히 서 있는 두 사람의 실루엣",
                  "silhouette of an older couple standing side by side in front of a sunset, "
                  "holding hands, warm backlight, tender and quiet", preset="portrait"),
            _idea("people", "memory", "그리운 얼굴",
                  "빛에 떠오르는 한 사람의 얼굴 윤곽 — 추모·기억 영상용",
                  "a soft portrait of one person emerging from light, tender facial contours, "
                  "eyes gently closed, warm amber glow, respectful and calm", preset="portrait"),
            _idea("people", "speaker", "마이크 든 진행자",
                  "마이크를 든 진행자의 상반신 실루엣",
                  "upper body silhouette of a presenter holding a microphone, stage light from "
                  "behind, confident posture, dark background", preset="portrait"),
        ],
    ),
    PromptCategory(
        key="season", title="계절 · 자연", icon="🍂",
        desc="사계절 풍경 — 계절 인사·연말 인사에",
        ideas=[
            _idea("season", "cherry", "봄 벚꽃길",
                  "벚꽃이 흩날리는 길을 걸어가는 장면",
                  "a path lined with cherry blossom trees, petals drifting in the air, soft pink "
                  "and warm light, dreamy spring afternoon"),
            _idea("season", "autumn", "가을 단풍",
                  "붉은 단풍 숲과 그 사이로 드는 햇빛",
                  "a maple forest in autumn, red and orange leaves, sunlight streaming between "
                  "trunks, fallen leaves on the ground, warm nostalgic mood"),
            _idea("season", "winter", "겨울 눈밭 나무",
                  "눈 내리는 밤, 홀로 서 있는 나무",
                  "a single bare tree in a snow field at night, falling snow, moonlight, "
                  "quiet and still, deep blue shadows"),
            _idea("season", "pine", "여름 소나무 숲",
                  "안개 낀 소나무 숲과 길",
                  "a pine forest in summer mist, soft green light, a narrow trail, "
                  "quiet breathing forest, calm morning"),
        ],
    ),
    PromptCategory(
        key="city", title="도시 · 야경", icon="🌃",
        desc="부산·울산 야경과 골목 — 지역 소식·행사 영상에",
        ideas=[
            _idea("city", "busan", "부산 야경",
                  "바다 건너로 보이는 도시 불빛과 다리",
                  "a coastal city skyline at night seen across the water, bridge lights reflecting "
                  "on the sea, distant hills, glowing city lights"),
            _idea("city", "bridge", "야경 다리",
                  "다리 위로 차 불빛이 길게 이어지는 장면",
                  "long exposure light trails on a bridge at night, city lights blurred, "
                  "river reflection, cinematic"),
            _idea("city", "alley", "골목 가로등",
                  "비 온 뒤 골목, 가로등 불빛이 물웅덩이에 비치는 장면",
                  "a narrow alley after rain, a street lamp reflecting in a puddle, wet brick "
                  "walls, warm single light in the dark, lonely mood"),
            _idea("city", "subway", "지하철 창가",
                  "지하철 창가에 기대 바깥을 보는 사람",
                  "a person leaning on a subway window looking out, city lights passing by, "
                  "reflection on the glass, quiet evening commute", preset="portrait"),
        ],
    ),
    PromptCategory(
        key="hope", title="희망 · 감사", icon="🕯",
        desc="새해·감사 인사, 마무리 장면에",
        ideas=[
            _idea("hope", "dawn", "새벽 첫 빛",
                  "산 위로 첫 햇빛이 번지는 장면",
                  "first light of dawn spreading over a mountain ridge, thin fog in the valley, "
                  "hopeful and calm, warm gold against cool blue"),
            _idea("hope", "bird", "손 위의 새",
                  "손바닥 위에 앉은 작은 새",
                  "a small bird resting on an open palm, soft light, shallow depth, "
                  "gentle and hopeful mood", preset="portrait"),
            _idea("hope", "candle", "촛불 감사",
                  "어둠 속 촛불 여러 개가 따뜻하게 타오르는 장면",
                  "several candles burning warmly in the dark, soft glow, quiet gratitude, "
                  "shallow depth of field"),
            _idea("hope", "newyear", "새해 일출",
                  "수평선 위로 떠오르는 해와 새해 인사",
                  "sunrise over a calm sea horizon, new year morning, glowing sky, "
                  "wide open and hopeful"),
        ],
    ),
    # ── 맥 Draw Things 샌드아트 가이드(4p)의 2단계 I2V 묶음 ──
    PromptCategory(
        key="i2v", title="모래 영상 (I2V)", icon="🎞",
        desc="1단계 그림 프롬프트 + 2단계 모션 프롬프트 — Draw Things 에서 모래가 움직이는 영상으로",
        ideas=[
            _idea("i2v", "person", "인물 실루엣 · 표정 연출",
                  "옆모습 실루엣이 천천히 숨을 쉬듯 움직이는 장면 (1단계 그림 + 2단계 모션)",
                  "sand art animation on a glowing warm amber lightbox, side profile silhouette of a "
                  "young woman looking up, flowing hair drawn with delicate dark brown sand grains, "
                  "backlit studio lighting, high contrast, overhead top-down view, fine sand texture",
                  preset="portrait",
                  motion="subtle wind blowing through the sand hair, fine sand particles gently drifting "
                         "and shimmering, soft breathing motion, static overhead camera"),
            _idea("i2v", "landscape", "풍경(산·호수) · 원근감 연출",
                  "산과 호수가 모래로 겹겹이 쌓인 장면이 잔물결로 살아나는 모션 (1단계 + 2단계)",
                  "sand art illustration on an illuminated golden glass table, tranquil mountain landscape "
                  "with a calm lake and pine trees, layered sand density creating depth and shadows, "
                  "warm sepia and amber tones, top-down flat lay view, intricate sand grain details",
                  motion="gentle ripples forming on the sand lake, tiny birds drawn in sand flying across "
                         "the sky, slow drifting sand clouds, static top-down view"),
            _idea("i2v", "hand", "손으로 그리는 장면 (아티스트 퍼포먼스)",
                  "손가락에서 모래가 흘러 그림이 만들어지는 장면 — Steps 25 이상 권장 (1단계 + 2단계)",
                  "overhead shot of a sand artist's hand sprinkling fine dark sand onto a glowing warm "
                  "lightbox, half-formed silhouette of a heart and wings emerging on the glass, dramatic "
                  "rim lighting on fingers, falling sand grains in mid-air, realistic photography style",
                  motion="artist hand smoothly sweeping across the glass table, continuous stream of fine "
                         "sand pouring from fingertips, sand lines forming and reshaping naturally, "
                         "static overhead camera"),
            _idea("i2v", "ending", "모래 흩어짐 · 엔딩(모핑)",
                  "꽃 실루엣이 모래로 흘날리며 빈 모래판이 되는 마무리 장면 (1단계 + 2단계)",
                  "sand art silhouette of a blooming rose on a bright amber backlit glass, edges of the "
                  "petals starting to dissolve into loose scattered sand grains, high contrast, "
                  "minimalist composition, overhead top-down view",
                  motion="strong gentle breeze sweeping across the glass, sand silhouette gradually "
                         "dissolving and scattering into swirling sand dust from left to right, fading "
                         "into glowing empty amber light, static overhead camera"),
        ],
    ),
]

#: 스타일 프리셋 — 프롬프트 앞에 붙는 '모래 그림' 표현
STYLES: dict[str, dict] = {
    "classic": {
        "label": "모래판 클래식",
        "desc": "검은 모래판 위에 백라이트로 빛나는 모래 (기본)",
        "prefix": ("sand art, hand-drawn sand animation still, glowing sand on a backlit light table, "
                   "matte black background, grainy sand granules, warm amber backlight"),
        "negative": "",
    },
    "gold": {
        "label": "따뜻한 골드",
        "desc": "금빛이 강한 따뜻한 모래 그림",
        "prefix": ("sand art, golden glowing sand, rich warm amber and honey tones, backlit light "
                   "table, deep black background, sparkling sand grains"),
        "negative": "cold colors, blue tone",
    },
    "sepia": {
        "label": "차분한 세피아",
        "desc": "빛바랜 사진 같은 세피아 모래 그림",
        "prefix": ("sand art, muted sepia sand, soft faded brown light, backlit light table, "
                   "dark background, fine sand grain texture, nostalgic"),
        "negative": "saturated colors, neon",
    },
    "silhouette": {
        "label": "고대비 실루엣",
        "desc": "어둠과 빛만 남긴 강한 실루엣",
        "prefix": ("sand art, high contrast silhouette drawn in glowing sand, single warm light "
                   "source, almost black background, crisp edges, dramatic"),
        "negative": "flat lighting, pastel",
    },
}
DEFAULT_STYLE = "classic"


def style(key: str) -> dict:
    return STYLES.get(key or DEFAULT_STYLE, STYLES[DEFAULT_STYLE])


def style_choices() -> list[str]:
    return [s["label"] for s in STYLES.values()]


def style_key(label: str) -> str:
    for k, s in STYLES.items():
        if s["label"] == label:
            return k
    return DEFAULT_STYLE


def all_ideas() -> list[PromptIdea]:
    return [idea for cat in CATEGORIES for idea in cat.ideas]


def find_idea(key: str) -> PromptIdea | None:
    for idea in all_ideas():
        if idea.key == key:
            return idea
    return None


def build_prompt(text: str, style_key: str = DEFAULT_STYLE, idea: PromptIdea | None = None,
                 triggers: list[str] | None = None, lora: str = "",
                 lora_weight: float = 0.8) -> str:
    """트리거 단어 + 스타일 문장 + 장면 설명 → Draw Things 로 보낼 한 문장."""
    body = (idea.prompt if idea is not None else "") or ""
    extra = (text or "").strip()
    if body and extra and extra not in body:
        body = f"{body}, {extra}"
    elif not body:
        body = extra
    prefix = style(style_key)["prefix"]
    parts = []
    if triggers:
        parts.append(", ".join(t.strip() for t in triggers if t and t.strip()))
    parts.append(prefix)
    if body:
        parts.append(body)
    out = ", ".join(p for p in parts if p)
    if lora and lora.strip():
        out = f"{out}, <lora:{lora.strip()}:{max(0.0, min(1.5, float(lora_weight))):.2f}>"
    return out


def build_negative(style_key: str = DEFAULT_STYLE, motion: bool = False) -> str:
    """부정 프롬프트. motion=True(I2V) 면 가이드의 '공통 Negative Prompt'를 그대로 앞에 둔다."""
    extra = style(style_key).get("negative", "")
    base = COMMON_NEGATIVE if motion else NEGATIVE_BASE
    return f"{base}, {extra}" if extra else base


def category_titles() -> list[str]:
    return [f"{c.icon} {c.title}" for c in CATEGORIES]


def count() -> int:
    return len(all_ideas())


def scene_ideas() -> list[PromptIdea]:
    """1단계 그림만 있는 추천 프롬프트(6갈래 × 4 = 24)."""
    return [i for c in CATEGORIES if c.key != "i2v" for i in c.ideas]


def i2v_ideas() -> list[PromptIdea]:
    """1단계 그림 + 2단계 모션 묶음(4개)."""
    return [i for c in CATEGORIES if c.key == "i2v" for i in c.ideas]


# ---------------------------------------------------------------- LoRA 도움말
#: 모래 질감 LoRA 에서 흔히 쓰는 '트리거 단어' — LoRA 를 쓸 때 같이 넣으면 효과가 살아난다.
LORA_TRIGGER_WORDS = ["ral-sand", "A sanddrawing of", "artsandtexture"]

DEFAULT_LORA_WEIGHT = 0.8


def apply_lora(prompt: str, name: str, weight: float = DEFAULT_LORA_WEIGHT) -> str:
    """프롬프트 뒤에 `<lora:이름:가중치>` 태그를 붙인다(A1111/Draw Things 공통 표기)."""
    name = (name or "").strip()
    if not name:
        return prompt
    if "<lora:" in prompt:
        return prompt
    w = max(0.0, min(1.5, float(weight)))
    return f"{(prompt or '').strip()}, <lora:{name}:{w:.2f}>"
