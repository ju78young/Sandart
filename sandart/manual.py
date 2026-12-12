"""사용 설명서 — 화면 안에서 여는 자세한 안내 창.

'연결은 되는데 글로 만들기가 안 된다'는 말을 듣고 만든 창이다.
① Draw Things 준비(HTTP API·모델·LoRA) ② 사진으로 만들기 ③ 글로 만들기
④ 템플릿·스토리보드·영상 ⑤ 안 될 때 점검표 — 다섯 탭으로 나눠 두었다.

글은 표(MANUAL_TABS)로 먼저 적고 화면은 그 표를 그리기만 한다.
같은 표를 PDF 설명서(tools/make_manual_pdf.py)도 함께 쓴다.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .prompts import COMMON_NEGATIVE

# 화면 색 — 앱(ui.py)과 같은 톤. 설명서는 조금 더 밝게 해 읽기 쉽게 했다.
BG = "#1b1611"
PANEL = "#251d15"
CARD = "#2f2519"
CARD_SEL = "#3d2f1f"
FG = "#f7eddb"
MUTED = "#c3b096"
ACCENT = "#e6a851"
OK = "#84ce93"
BAD = "#e2755c"
LINE = "#453522"


@dataclass(frozen=True)
class Block:
    """설명서 한 덩어리. kind = h2 / p / li / note / warn / code / table"""

    kind: str
    text: str = ""
    rows: list[tuple[str, ...]] = field(default_factory=list)
    header: tuple[str, ...] = ()
    widths: tuple[int, ...] = ()


@dataclass(frozen=True)
class Section:
    key: str
    title: str
    blocks: list[Block]


# ------------------------------------------------------------- 맥미니 M4 추천 모델
MODEL_TABLE_HEADER = ("쓰임", "추천 모델(Draw Things)", "스텝 · CFG", "해상도 프리셋")
MODEL_TABLE_ROWS = [
    ("빠른 초안 · 가벼운 생성",
     "Z-Image Turbo (q8p)\n또는 FLUX.1 [schnell] (8-bit)",
     "8~12스텝 · CFG 1~2", "표준 768px"),
    ("한글 텍스트 · 고화질 · 실사",
     "Qwen Image (q8p)\n또는 Juggernaut XL (SDXL)",
     "20~26스텝 · CFG 4~6", "표준 768px"),
    ("초경량 · 구형 맥 · 빠른 ControlNet",
     "SD 1.5 계열",
     "20~24스텝 · CFG 7", "빠름 512px"),
]
MODEL_TABLE_NOTE = (
    "맥미니 M4(통합 메모리 16GB 이상) 기준입니다. q8p 는 8비트 양자화판이라 메모리를 적게 쓰고, "
    "같은 모델이라도 q8p → q6p → q4p 순서로 더 가벼워집니다. 처음에는 '표준 768px'로 시작하고, "
    "메모리가 부족하다는 안내가 나오면 '빠름 512px'로 낮추세요."
)

# -------------------------------------------------- Draw Things 기본 화면 (가이드 1장)
SCREEN_TABLE_HEADER = ("화면 영역", "주요 기능")
SCREEN_TABLE_ROWS = [
    ("직접 설정 패널 (Settings)",
     "Base Model, 스타일 보정용 LoRA, 구도·포즈 고정용 ControlNet 선택 및 해상도·Steps·Strength 세부 조절"),
    ("중앙 캔버스 & 상단 바",
     "작업 결과물 표시 및 외부 이미지 불러오기(드래그 앤 드롭 시 자동으로 Image-to-Image 모드로 작동)"),
    ("하단 팔레트 (Image Tools)",
     "브러시·지우개·마술봉 도구로 특정 영역만 지운 뒤 프롬프트를 입력해 부분 수정(Inpainting) 수행"),
    ("우측 패널 (Version History)",
     "모든 생성·수정 내역이 트리로 기록되며, 이전 단계로 복구하거나 다중 클립을 선택해 영상으로 일괄 내보내기 지원"),
    ("외부 모델 가져오기",
     "CivitAI·Hugging Face 에서 받은 .safetensors 파일은 Model → Manage → Import 메뉴로 앱 내부에 추가"),
]
SCREEN_STEPS = [
    "AI 모델 다운로드 (좌측 Settings 패널): 최상단 Model 드롭다운을 클릭해 원하는 모델(FLUX, Qwen Image, SDXL 계열 등)을 내려받습니다. 초보자는 속도가 빠른 가벼운 모델부터 시작하는 것이 좋습니다.",
    "해상도 및 기본 수치 확인: Image Size(예: 1024×1024)와 샘플링 횟수(Steps), 프롬프트 반영 강도(Guidance Scale)를 확인합니다. 모델 선택 시 권장값이 자동 설정됩니다.",
    "프롬프트 입력 및 생성: 상단 입력창에 원하는 묘사를 영어로 적고, 하단 Negative Prompt 에 제외할 요소를 입력한 뒤 우측 [Generate] 버튼을 누릅니다.",
    "결과 확인 및 저장: 생성된 결과는 우측 Version History 에 트리 형태로 누적됩니다. 상단 저장 아이콘을 누르면 Finder 로 내보낼 수 있습니다.",
]

# ------------------------------------------------ 2단계 I2V 워크플로 (가이드 2~4장)
I2V_SETTINGS_HEADER = ("설정 항목", "권장 세팅 및 설명")
I2V_SETTINGS_ROWS = [
    ("Mac 사양별 I2V 모델",
     "16GB 통합 메모리: Wan 2.1 1.3B [I2V] (8-bit) 또는 SkyReels v2 I2V 1.3B\n"
     "24~32GB: Wan 2.2 I2V A14B (6-bit SVDQuant) 또는 Wan 2.1 14B [I2V]"),
    ("Strength (변형 강도)",
     "100% 로 고정 — 캔버스의 기준 이미지를 첫 프레임으로 삼아 자연스럽게 움직임을 만듭니다"),
    ("Image Size (해상도)",
     "초기 속도 테스트 512×288, 본 렌더링 896×512 또는 832×480 권장"),
    ("Frames (프레임 수)",
     "테스트 17~25 프레임(약 1~1.5초), 본 렌더링 49~81 프레임(약 3~5초) · 1+4n 규칙 권장"),
    ("Steps & Text Guidance",
     "Steps 20~30 (Wan 전용 CausVid LoRA 적용 시 6~10스텝으로 단축)\n"
     "Text Guidance(CFG) 3.0~5.0 — 너무 높으면 모래 입자가 부자연스럽게 일그러집니다"),
    ("모션 프롬프트 & 저장",
     "배경 설명은 줄이고 '모래의 움직임'만 영어로 입력해 생성 → 우측 히스토리에서 우클릭 → "
     "Export 로 저장 (Machine Settings 에서 H.264/H.265 지정 시 용량 절감)"),
]
I2V_MERGE_STEPS = [
    "마지막 프레임으로 이동: 중앙 캔버스 하단의 재생 타임라인 슬라이더를 맨 오른쪽 끝(마지막 프레임)으로 드래그해 정지시킵니다.",
    "현재 프레임 복사: 캔버스 상단 관리 바에서 공유/저장 아이콘을 클릭한 뒤 Copy 를 선택해 마지막 프레임을 클립보드로 복사합니다.",
    "새 캔버스에 붙여넣기: 상단 툴바의 이미지 추가 메뉴(스티커 아이콘)에서 Paste 를 선택합니다. 기존 영상의 재생 바가 사라지고 그 프레임만 단독 이미지로 배치됩니다.",
    "다음 장면 모션 생성: 좌측 Strength 가 100% 인지 확인한 뒤 다음 동작을 묘사하는 모션 프롬프트를 넣고 Generate 를 실행합니다.",
    "다중 클립 하나로 합치기: 우측 Version History 에서 Select Multiple 을 켜고 이어 붙일 클립을 순서대로 클릭 → 우클릭 → Export → Export As Video → 단일 영상 파일로 병합 저장됩니다.",
]
I2V_MEMORY_TIP = (
    "실전 품질 및 메모리 관리 팁 — 프레임을 3~4회 이상 반복 추출하면 AI 특성상 모래 질감이 뭉개지거나 "
    "색감이 붉게 타는 현상이 누적될 수 있습니다. 2~3클립마다 '모래가 완전히 흩어져 빛만 남는' 장면으로 "
    "전환한 뒤 새로 생성한 기준 이미지를 투입하세요. 또한 81프레임 이상 긴 렌더링에서는 설정 하단의 "
    "Tiled Decoding 옵션을 켜거나 무료 Server Offload 기능을 쓰면 메모리 부족·발열을 크게 줄일 수 있습니다."
)
I2V_APP_LINK = (
    "이 앱과 이어 쓰기: Draw Things 에서 만든 I2V 영상(MP4)은 스토리보드의 [＋ 동영상 장면] 으로 넣으면 "
    "화면 비율에 맞춰 잘려 들어갑니다. 그 위에 자막·음악·음량 평준화·장면 전환을 이 앱이 얹어 한 편으로 완성합니다."
)

LORA_TABLE_HEADER = ("LoRA 이름 예", "트리거 단어", "가중치", "쓰임")
LORA_TABLE_ROWS = [
    ("sand_art / ral-sand 계열", "ral-sand", "0.7~0.9", "모래 질감을 진하게"),
    ("sanddrawing 계열", "A sanddrawing of", "0.6~0.8", "손으로 그린 모래 그림 느낌"),
    ("artsandtexture 계열", "artsandtexture", "0.5~0.8", "모래 알갱이 결 살리기"),
]
LORA_NOTE = (
    "LoRA 는 '모델 위에 덧입히는 작은 부품'입니다. Draw Things 의 Models 화면에서 LoRA 를 내려받으면 "
    "이 앱의 [🔄] 를 눌렀을 때 'LoRA' 칸에 이름이 나타납니다. 고르면 프롬프트 끝에 "
    "<lora:이름:0.8> 이 붙고, 트리거 단어를 체크하면 문장 맨 앞에 들어갑니다."
)

TROUBLE_HEADER = ("증상", "원인", "이렇게 하세요")
TROUBLE_ROWS = [
    ("● 연결됨 인데 [✨ 모래 그림 만들기]·[✍ 글로 만들기] 가 실패",
     "모델이 선택되지 않았거나, Draw Things 화면의 모델과 앱에서 고른 모델이 다름",
     "왼쪽 '작업 모델'에서 실제로 쓰는 모델을 고르고 [🔄] 로 목록을 새로 고침 → 다시 시도"),
    ("HTTP 404 로 답했습니다",
     "Draw Things 판이 오래되어 A1111 호환 주소(/sdapi/v1/…)가 없음",
     "Draw Things 를 최신 판으로 업데이트 → 설정에서 HTTP API Server 다시 켜기"),
    ("HTTP 500 / 400 과 함께 긴 오류 문장",
     "해상도가 모델에 너무 큼(SD 1.5 에 768 이상), LoRA·샘플러 이름이 서버에 없음",
     "해상도를 '빠름 512px'로, 샘플러는 'Draw Things 기본값', LoRA 는 '사용 안 함'으로 두고 다시"),
    ("시간 초과(시간 안에 답하지 않았습니다)",
     "모델을 처음 불러오는 중이거나 스텝·해상도가 높음",
     "1~3분 기다렸다 다시 시도 · 스텝 20 이하 · '표준 768px' 이하"),
    ("그림을 돌려주지 않았습니다",
     "모델 다운로드가 끝나지 않았거나, 응답이 오류 문장만 담고 있음",
     "Draw Things Models 화면에서 내려받기 진행률 확인 → 앱에서 [🔄]"),
    ("검은 그림 · 엉뚱한 그림이 나옴",
     "CFG 가 너무 낮거나(터보 모델) LoRA 가 과함",
     "CFG 1~2(터보·schnell) / LoRA 가중치 0.5~0.7 로 낮추기"),
    ("한글 자막이 네모(□□)로 보임",
     "한글 글꼴을 찾지 못함",
     "상태줄의 '자막 글꼴' 확인 → 맥에 'Apple SD 고딕 Neo' 가 있는지 확인(기본 포함)"),
    ("🎬 영상 만들기 가 FFmpeg 없음 으로 멈춤",
     "FFmpeg 을 찾지 못함",
     "설치 파일(dmg)을 다시 받아 앱 안의 FFmpeg 을 쓰거나, Homebrew 로 ffmpeg 설치"),
    ("화면 비율·길이가 맞지 않음",
     "프로젝트 비율(9:16 / 16:9)과 템플릿 비율이 다름",
     "템플릿을 넣으면 비율도 함께 바뀝니다. 오른쪽 '화면 비율'을 확인하세요"),
    ("I2V 영상의 모래 질감이 뭉개지거나 색이 붉게 탐",
     "같은 장면을 3~4회 이상 이어 생성해 열화가 누적됨",
     "2~3클립마다 '빛만 남는' 장면으로 전환 후 새 기준 이미지 투입 · 81프레임 이상은 Tiled Decoding / Server Offload"),
    ("I2V 움직임이 너무 심하거나 정지 화면 같음",
     "CFG·프레임 수·모션 프롬프트가 맞지 않음",
     "Text Guidance 3.0~5.0 · Frames 49~81(1+4n) · 모션 프롬프트에는 '모래의 움직임'만 적기"),
]


MANUAL_TABS: list[Section] = [
    Section(
        key="drawthings",
        title="① Draw Things 준비",
        blocks=[
            Block("p", "샌드아트 스튜디오는 세 가지 방법으로 모래 그림을 만듭니다. ① 앱 안의 자체 변환"
                       "(인터넷·AI 없이 바로) ② 사진을 Draw Things 로 다시 그리기 ③ 글 설명만으로 새로 그리기. "
                       "②③을 쓰려면 Draw Things 를 켜 두어야 합니다."),
            Block("h2", "0. Draw Things 화면 구성 먼저 익히기"),
            Block("li", "① " + SCREEN_STEPS[0]),
            Block("li", "② " + SCREEN_STEPS[1]),
            Block("li", "③ " + SCREEN_STEPS[2]),
            Block("li", "④ " + SCREEN_STEPS[3]),
            Block("table", header=SCREEN_TABLE_HEADER, rows=SCREEN_TABLE_ROWS, widths=(26, 64)),
            Block("h2", "1. Draw Things 설치"),
            Block("li", "맥 App Store 에서 'Draw Things: AI Generation' 을 내려받아 실행합니다(무료)."),
            Block("li", "처음 열면 모델을 고르라는 화면이 나옵니다. 아래 표의 모델부터 하나 내려받으세요."),
            Block("h2", "2. 모델 내려받기 · 작업 모델 고르기"),
            Block("li", "왼쪽 위 ≡ → Models(모델 관리) 에서 이름을 검색하고 ↓ 를 누릅니다. 몇 GB 라 5~20분 걸립니다."),
            Block("li", "내려받은 모델을 눌러 '현재 모델(Current model)'로 선택합니다."),
            Block("li", "이 앱 왼쪽 '작업 모델' 칸에도 같은 이름이 보입니다. 안 보이면 [🔄] 를 누르세요."),
            Block("li", "모델 이름이 목록에 없으면 직접 입력해도 됩니다(대소문자·확장자까지 정확히)."),
            Block("h2", "3. HTTP API 켜기 (가장 중요)"),
            Block("li", "Draw Things 오른쪽 위 ⚙(설정) → 맨 아래 [HTTP API Server] 스위치를 켭니다."),
            Block("li", "포트는 7860 그대로 두세요. 바꿨다면 이 앱의 Draw Things 주소도 같이 바꿔야 합니다."),
            Block("li", "맥이 '방화벽 허용'을 물으면 허용을 누릅니다(로컬 연결이라 외부에 열리지 않습니다)."),
            Block("li", "이 앱 왼쪽 ① 카드에서 [🔍 연결 확인] → '● 연결됨 · 모델 …' 이 나오면 준비 끝."),
            Block("note", "설정 창의 메뉴 이름은 Draw Things 판(version)에 따라 조금 다를 수 있습니다. "
                          "'HTTP API' 라는 글자를 찾으면 됩니다. Draw Things 는 앱을 켜 둔 채로 두세요."),
            Block("h2", "맥미니 M4 기준 — 어떤 모델을 받을까요?"),
            Block("table", header=MODEL_TABLE_HEADER, rows=MODEL_TABLE_ROWS, widths=(24, 30, 18, 16)),
            Block("note", MODEL_TABLE_NOTE),
            Block("h2", "4. LoRA (모래 질감, 선택)"),
            Block("p", "LoRA 를 쓰면 '모래로 그린 그림' 느낌이 훨씬 진해집니다. /sdapi/v1/loras 로 목록을 읽어 "
                       "[✍ 글로 만들기] 창의 LoRA 칸을 채우고, 없으면 [🔄] 로 다시 읽습니다."),
            Block("table", header=LORA_TABLE_HEADER, rows=LORA_TABLE_ROWS, widths=(24, 20, 14, 26)),
            Block("note", LORA_NOTE),
            Block("h2", "5. '모델 맞춤 자동 설정' 이란?"),
            Block("p", "왼쪽 ① 카드의 [모델 맞춤 자동 설정] 을 켜 두면, 모델을 고를 때 스텝·CFG·해상도를 "
                       "그 모델에 맞는 시작값으로 자동으로 맞춰 줍니다(예: SD 1.5 → 512px, Juggernaut XL → 768px, "
                       "터보·schnell → 8스텝). 직접 값을 바꾸고 싶으면 이 스위치를 끄세요."),
        ],
    ),
    Section(
        key="photo",
        title="② 사진으로 만들기",
        blocks=[
            Block("h2", "1. 사진 고르기"),
            Block("li", "왼쪽 ② 카드의 [📷 사진 열기] 로 사진을 고릅니다. 얼굴이 크게 나온 사진이 가장 잘 나옵니다."),
            Block("li", "프리셋을 고릅니다 — 인물 얼굴 묘사 / 감성 풍경 / 타이틀."),
            Block("h2", "2. 자체 변환과 AI 다시 그리기"),
            Block("li", "'자체 변환' — 사진의 윤곽·명암을 모래로 옮깁니다. 5~10초, 인터넷·AI 필요 없음."),
            Block("li", "'Draw Things AI로 다시 그리기' — 사진을 AI 가 모래 그림으로 새로 그립니다. 1~3분."),
            Block("li", "'배경 비우기' 를 켜면 인물만 남기고 모래판 바탕을 어둡게 만듭니다(인물 사진에 좋음)."),
            Block("h2", "3. 모래 그림 만들기"),
            Block("li", "[✨ 모래 그림 만들기] → 오른쪽에 완성/윤곽선/비교 로 결과를 봅니다."),
            Block("li", "마음에 들면 [➕ 스토리보드에 장면으로 넣기] 로 가운데 스토리보드에 넣습니다."),
            Block("note", "세로 사진을 권합니다. 가로 사진은 가운데를 기준으로 잘려 들어갑니다."),
        ],
    ),
    Section(
        key="text",
        title="③ 글로 만들기",
        blocks=[
            Block("h2", "1. 창 열기"),
            Block("li", "왼쪽 ② 카드의 [✍ 글로 만들기] 를 누릅니다(Draw Things 가 켜져 있어야 합니다)."),
            Block("h2", "2. 화면 구성"),
            Block("li", "위쪽: 작업 모델 · 해상도 · LoRA — 지금 무엇으로 그릴지 확인하고 바꿉니다."),
            Block("li", "왼쪽: 추천 프롬프트 6갈래(바다·노을 / 라디오·방송 / 인물·실루엣 / 계절·자연 / 도시·야경 / 희망·감사), 모두 24개."),
            Block("li", "오른쪽 위: 고른 프롬프트의 한글 설명과 Draw Things 로 나갈 영어 문장(직접 고쳐도 됩니다)."),
            Block("li", "오른쪽 아래: 모래 그림 스타일 4가지(모래판 클래식 / 따뜻한 골드 / 차분한 세피아 / 고대비 실루엣)."),
            Block("li", "[✨ 모래 그림 만들기] 를 누르면 그 문장으로 그림을 만듭니다."),
            Block("h2", "3. 직접 쓰고 싶을 때"),
            Block("li", "추천 프롬프트를 고른 뒤 문장을 고쳐도 되고, 비워 두고 한글로 '모래로 그린 겨울 바다' 처럼 써도 됩니다."),
            Block("li", "한글 설명은 화면 확인용이고, 실제로는 스타일 문장 + 영어 설명이 함께 나갑니다."),
            Block("note", "처음 만든 그림이 마음에 안 들면: 추천 프롬프트를 그대로 두고 스타일만 바꿔 보세요. "
                          "같은 문장이라도 '따뜻한 골드'와 '고대비 실루엣'의 결과가 크게 다릅니다."),
        ],
    ),
    Section(
        key="video",
        title="④ 템플릿 · 영상 완성",
        blocks=[
            Block("h2", "1. 템플릿으로 시작하기"),
            Block("li", "가운데 [📋 템플릿] → 다섯 가지 완성형 스토리보드 중 하나를 고릅니다."),
            Block("li", "장면 그림·자막·효과·길이·추천 프롬프트가 한 번에 채워집니다(그림은 앱이 직접 그립니다)."),
            Block("li", "지금 스토리보드가 비어 있지 않으면 '지우고 바꾸기 / 뒤에 이어 붙이기'를 묻습니다."),
            Block("table", header=("템플릿", "비율", "장면", "쓰는 곳"),
                   rows=[("윱씨라디오 쇼츠 오프닝", "9:16", "3", "라디오·방송 쇼츠 첫 장면"),
                         ("바다와 노을 감성 인사", "9:16", "3", "명절·저녁 인사"),
                         ("인물 기억·추모 리빌", "9:16", "3", "기억·추모·감사"),
                         ("행사·축하 인트로", "16:9", "4", "송년회·행사 인트로"),
                         ("비 오는 날 감성 에세이", "9:16", "3", "감성 에세이·일상")],
                   widths=(26, 10, 6, 34)),
            Block("h2", "2. 장면 다듬기"),
            Block("li", "카드에서 효과(리빌·모래 전환·흩날림·줌인), 길이(초), 자막을 바로 고칩니다."),
            Block("li", "▲▼ 로 순서, ⎘ 로 복제, ✕ 로 빼기. 자세한 자막은 오른쪽 미리보기 아래에 보입니다."),
            Block("li", "마음에 안 드는 장면은 골라서 오른쪽 [✍ 이 장면을 글로 다시 만들기] 로 그 장면만 다시 그립니다(자막·효과·길이는 유지)."),
            Block("h2", "3. 화면 비율 · 음악 · 움직임"),
            Block("li", "화면 비율: 9:16(쇼츠) 또는 16:9(가로 영상). 템플릿을 넣으면 함께 바뀝니다."),
            Block("li", "배경 음악: [🎵 음악 고르기] · 페이드 인/아웃(초)."),
            Block("li", "음량 평준화: 켜 두면 음악이 갑자기 크거나 작지 않게 -16 LUFS 로 맞춥니다(기본 켜짐)."),
            Block("li", "화면 움직임: 없음 / 천천히 줌인 / 줌아웃 / 왼쪽·오른쪽 패닝 — 가만히 있는 그림에 생기를 줍니다."),
            Block("h2", "4. 영상 만들기"),
            Block("li", "[🎬 샌드아트 영상 만들기] → 장면 수에 따라 1~5분. 끝나면 바로 열어 볼 수 있습니다."),
            Block("li", "완성 파일: ~/Documents/SandArtStudio/output (1080×1920 또는 1920×1080, H.264 + AAC)."),
            Block("li", "스토리보드는 [💾 저장] 으로 .sandart 파일에 남겨 두면 다음에 [📂 불러오기] 로 이어서 고칠 수 있습니다."),
        ],
    ),
    Section(
        key="i2v",
        title="⑤ 모래 영상 (I2V)",
        blocks=[
            Block("p", "샌드아트 영상은 글만으로 바로 영상을 뽑는 방식(T2V)보다, ① 고품질 샌드아트 정지 이미지"
                       "(첫 프레임)를 먼저 만든 뒤 ② 이 이미지를 비디오 모델로 움직이게 하는 Image-to-Video(I2V)"
                       " 방식이 역광 라이트박스 질감과 고운 모래 입자를 뭉개지 않아 훨씬 좋습니다."),
            Block("h2", "1단계 — 샌드아트 기준 이미지(첫 프레임) 만들기"),
            Block("li", "Draw Things 좌측 Model 에서 질감 묘사가 뛰어난 FLUX.1 [dev] 또는 SDXL 계열을 고르고, 16:9 비율(1024×576 또는 896×512)로 설정합니다."),
            Block("li", "역광 조명(backlit lightbox), 따뜻한 호박빛(warm amber) 톤, 위에서 내려다보는 구도(overhead top-down view)를 명시해 기준 이미지를 완성합니다."),
            Block("li", "이 앱의 [✍ 글로 만들기] 에서 '모래 영상 (I2V)' 갈래를 고르면 아래 네 가지 기준 이미지 프롬프트가 그대로 들어갑니다."),
            Block("h2", "2단계 — Image-to-Video(I2V) 모션 변환"),
            Block("p", "완성된 샌드아트 이미지가 캔버스에 띄워진 상태에서 좌측 Model 을 비디오 생성 모델로 전환하고 아래 설정을 적용합니다."),
            Block("table", header=I2V_SETTINGS_HEADER, rows=I2V_SETTINGS_ROWS, widths=(32, 58)),
            Block("note", "I2V 는 한 장면이 3~5초입니다. 장면이 많으면 이 앱에서 이어 붙이는 것이 빠릅니다."),
            Block("h2", "3. 장면별 영어 프롬프트 (기준 이미지 + 모션)"),
            Block("p", "모든 장면의 1단계(기준 이미지)와 2단계(I2V 모션)에 공통으로 쓰는 Negative Prompt 입니다. "
                       "두 단계 모두에 넣어야 모래 질감이 플라스틱·3D 그래픽처럼 변하는 현상을 막을 수 있습니다."),
            Block("code", COMMON_NEGATIVE),
            Block("li", "① 인물(실루엣·표정·감성 연출) · ② 풍경(자연·도시·원근감 연출) · ③ 손으로 그리는 장면(Steps 25 이상 권장) · ④ 모래 흘어짐 및 장면 전환(모핑·엔딩)"),
            Block("li", "네 장면의 영어 프롬프트는 앱의 [✍ 글로 만들기] → '모래 영상 (I2V)' 에 들어 있습니다. 기준 이미지 문장은 그대로 쓰고, 모션 문장은 [📋 모션 복사] 로 복사해 Draw Things 모션 프롬프트 칸에 넣으세요."),
            Block("h2", "4. 마지막 프레임 추출 및 장면 연결(모핑)"),
            Block("p", "앞선 장면이 모래로 흘어지며 다음 장면으로 이어지는 긴 샌드아트 영상을 만들려면, 생성된 영상의 "
                       "마지막 프레임을 추출해 다음 클립의 시작 이미지로 연속 생성합니다."),
            Block("li", "1. " + I2V_MERGE_STEPS[0]),
            Block("li", "2. " + I2V_MERGE_STEPS[1]),
            Block("li", "3. " + I2V_MERGE_STEPS[2]),
            Block("li", "4. " + I2V_MERGE_STEPS[3]),
            Block("li", "5. " + I2V_MERGE_STEPS[4]),
            Block("warn", I2V_MEMORY_TIP),
            Block("note", I2V_APP_LINK),
        ],
    ),
    Section(
        key="trouble",
        title="⑤ 안 될 때 점검표",
        blocks=[
            Block("p", "'연결은 되는데 글로 만들기가 안 된다'는 대부분 모델 문제입니다. 아래 순서대로 확인하세요."),
            Block("h2", "먼저 이 세 가지"),
            Block("li", "① Draw Things 에 모델이 내려받아져 있는가 (Models 화면에 ↓ 가 아니라 체크)"),
            Block("li", "② 이 앱의 '작업 모델'에 그 모델이 선택돼 있는가"),
            Block("li", "③ 해상도가 모델에 맞는가 — SD 1.5 계열이면 '빠름 512px'"),
            Block("h2", "증상별 점검표"),
            Block("table", header=TROUBLE_HEADER, rows=TROUBLE_ROWS, widths=(30, 30, 34)),
            Block("note", "그래도 안 되면 자체 변환으로 먼저 영상을 만들어 보세요. 자체 변환은 Draw Things 와 "
                          "무관하게 동작하므로, 영상이 완성되면 나머지 문제는 Draw Things 쪽에만 있습니다."),
        ],
    ),
]

MANUAL_TITLE = "샌드아트 스튜디오 사용 설명서"
MANUAL_INTRO = ("처음이면 ① → ④ 순서대로 한 번만 따라 해 보세요. "
                "그다음부터는 [📋 템플릿] 으로 시작하는 것이 가장 빠릅니다.")


def tab_titles() -> list[str]:
    return [s.title for s in MANUAL_TABS]


def section(key: str) -> Section | None:
    for s in MANUAL_TABS:
        if s.key == key:
            return s
    return None


def plain_text(key: str | None = None) -> str:
    """탭 하나(없으면 전체)를 글자로 — 검사·미리보기용."""
    sections = [section(key)] if key else MANUAL_TABS
    out: list[str] = []
    for s in sections:
        if s is None:
            continue
        out.append(s.title)
        for b in s.blocks:
            if b.kind == "table":
                out.append(" | ".join(b.header))
                out.extend(" | ".join(r) for r in b.rows)
            else:
                out.append(b.text)
    return "\n".join(out)


# ------------------------------------------------------------------ 화면 그리기
def _tk_gui():
    """tkinter 를 쓰는 부분 — 화면 도구가 없는 환경(검사기)에서도 이 모듈은 읽힌다."""
    import tkinter as tk
    from tkinter import font as tkfont
    from tkinter import ttk

    # ------------------------------------------------------------------ 화면 그리기
    def _family(root: tk.Misc) -> str:
        try:
            fams = set(tkfont.families(root))
        except Exception:
            fams = set()
        for name in ("Apple SD Gothic Neo", "AppleGothic", "Noto Sans CJK KR", "Noto Sans KR",
                     "Malgun Gothic", "NanumGothic", "Helvetica Neue", "DejaVu Sans"):
            if name in fams:
                return name
        return "TkDefaultFont"


    class _Scroll(tk.Frame):
        """세로 스크롤 영역(설명서 본문)."""

        def __init__(self, master, bg: str = PANEL, **kw):
            super().__init__(master, bg=bg, **kw)
            self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
            self.vs = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
            self.inner = tk.Frame(self.canvas, bg=bg)
            self.canvas.configure(yscrollcommand=self.vs.set)
            self.canvas.pack(side="left", fill="both", expand=True)
            self.vs.pack(side="right", fill="y")
            self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
            self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
            self.canvas.bind("<Configure>", self._resize)
            self.canvas.bind("<Enter>", lambda e: self._wheel(True))
            self.canvas.bind("<Leave>", lambda e: self._wheel(False))

        def _resize(self, e) -> None:
            self.canvas.itemconfigure(self._win, width=e.width)

        def _wheel(self, on: bool) -> None:
            if on:
                self.canvas.bind_all("<MouseWheel>", self._on_wheel)
                self.canvas.bind_all("<Button-4>", self._on_wheel)
                self.canvas.bind_all("<Button-5>", self._on_wheel)
            else:
                for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                    self.canvas.unbind_all(seq)

        def _on_wheel(self, e) -> None:
            num = getattr(e, "num", None)
            if num == 4:
                d = -1
            elif num == 5:
                d = 1
            else:
                d = -1 if getattr(e, "delta", 0) > 0 else 1
            self.canvas.yview_scroll(d * 2, "units")


    # ------------------------------------------------------------------ 창 만들기
    def _wraps(win: tk.Misc, width: int) -> int:
        return max(380, width - 150)


    def _render_blocks(inner: tk.Frame, blocks: list[Block], fam: str, wrap: int,
                       on_label=None) -> None:
        """Block 목록을 화면에 그린다."""
        for b in blocks:
            if b.kind == "h2":
                lbl = tk.Label(inner, text=b.text, bg=PANEL, fg=ACCENT, justify="left", anchor="w",
                               font=(fam, 15, "bold"))
                lbl.pack(fill="x", padx=22, pady=(18, 6))
            elif b.kind == "p":
                lbl = tk.Label(inner, text=b.text, bg=PANEL, fg=FG, justify="left", anchor="w",
                               wraplength=wrap, font=(fam, 13))
                lbl.pack(fill="x", padx=22, pady=(2, 6))
            elif b.kind == "li":
                row = tk.Frame(inner, bg=PANEL)
                row.pack(fill="x", padx=22, pady=(1, 3))
                tk.Label(row, text="•", bg=PANEL, fg=ACCENT, font=(fam, 13, "bold")).pack(side="left",
                                                                                         anchor="n", padx=(4, 8))
                lbl = tk.Label(row, text=b.text, bg=PANEL, fg=FG, justify="left", anchor="w",
                               wraplength=wrap - 30, font=(fam, 13))
                lbl.pack(side="left", fill="x", expand=True)
            elif b.kind == "note":
                box = tk.Frame(inner, bg=CARD, highlightthickness=1, highlightbackground=LINE)
                box.pack(fill="x", padx=22, pady=(6, 8))
                bar = tk.Frame(box, bg=ACCENT, width=4)
                bar.pack(side="left", fill="y")
                lbl = tk.Label(box, text=b.text, bg=CARD, fg=MUTED, justify="left", anchor="w",
                               wraplength=wrap - 40, font=(fam, 12), padx=12, pady=9)
                lbl.pack(side="left", fill="x", expand=True)
            elif b.kind == "warn":
                box = tk.Frame(inner, bg="#3a2218", highlightthickness=1, highlightbackground=BAD)
                box.pack(fill="x", padx=22, pady=(8, 8))
                bar = tk.Frame(box, bg=BAD, width=4)
                bar.pack(side="left", fill="y")
                lbl = tk.Label(box, text=b.text, bg="#3a2218", fg="#ffd9cd", justify="left", anchor="w",
                               wraplength=wrap - 40, font=(fam, 12), padx=12, pady=9)
                lbl.pack(side="left", fill="x", expand=True)
            elif b.kind == "code":
                lbl = tk.Label(inner, text=b.text, bg="#120e0a", fg="#e8cf9f", justify="left", anchor="w",
                               wraplength=wrap - 20, font=(fam, 12), padx=12, pady=10,
                               highlightthickness=1, highlightbackground=LINE)
                lbl.pack(fill="x", padx=22, pady=(4, 8))
            elif b.kind == "table":
                _render_table(inner, b, fam, wrap)
                continue
            else:
                continue
            if on_label is not None and isinstance(lbl, tk.Label):
                on_label(lbl, 30 if b.kind in ("p", "note", "warn", "code") else 0)


    def _render_table(inner: tk.Frame, b: Block, fam: str, wrap: int) -> None:
        ncol = max(len(b.header), 1)
        widths = list(b.widths) if len(b.widths) == ncol else [1] * ncol
        total = float(sum(widths)) or 1.0
        tbl = tk.Frame(inner, bg=LINE)
        tbl.pack(fill="x", padx=22, pady=(4, 10))
        for c in range(ncol):
            tbl.columnconfigure(c, weight=max(1, int(widths[c])), uniform="")
        head = tk.Frame(tbl, bg="#33261a")
        head.grid(row=0, column=0, columnspan=ncol, sticky="ew")
        for c in range(ncol):
            head.columnconfigure(c, weight=max(1, int(widths[c])), uniform="")
            celw = max(90, int((wrap - 24) * widths[c] / total) - 18)
            tk.Label(head, text=b.header[c] if c < len(b.header) else "", bg="#33261a", fg=ACCENT,
                     font=(fam, 12, "bold"), justify="left", anchor="w", wraplength=celw,
                     padx=10, pady=7).grid(row=0, column=c, sticky="nsew")
        for r, row in enumerate(b.rows, start=1):
            bg = CARD if r % 2 else "#281f15"
            for c in range(ncol):
                celw = max(90, int((wrap - 24) * widths[c] / total) - 18)
                tk.Label(tbl, text=row[c] if c < len(row) else "", bg=bg, fg=FG, font=(fam, 11),
                         justify="left", anchor="nw", wraplength=celw, padx=10, pady=8).grid(
                    row=r, column=c, sticky="nsew", padx=(0, 1), pady=(1, 0))


    def show_manual(master: tk.Misc, family: str = "", tab: str | None = None,
                    width: int = 1160, height: int = 800) -> tk.Toplevel:
        """사용 설명서 창을 연다. tab='drawthings' 처럼 열 탭을 지정할 수 있다."""
        fam = family or _family(master)
        win = tk.Toplevel(master)
        win.title(f"📖 {MANUAL_TITLE}")
        win.configure(bg=BG)
        win.geometry(f"{width}x{height}")
        win.minsize(900, 640)

        head = tk.Frame(win, bg=BG)
        head.pack(fill="x", padx=20, pady=(14, 6))
        tk.Label(head, text="📖 " + MANUAL_TITLE, bg=BG, fg=FG, font=(fam, 18, "bold")).pack(anchor="w")
        tk.Label(head, text=MANUAL_INTRO, bg=BG, fg=MUTED, font=(fam, 12), justify="left",
                 wraplength=width - 80).pack(anchor="w", pady=(4, 0))
        tk.Frame(win, bg=LINE, height=1).pack(fill="x", padx=20, pady=(6, 0))

        st = ttk.Style(win)
        try:
            st.theme_use("clam")
        except Exception:
            pass
        st.configure("TNotebook", background=BG, bordercolor=LINE, tabmargins=(6, 6, 6, 0))
        st.configure("TNotebook.Tab", background=CARD, foreground=MUTED, padding=(11, 7),
                     font=(fam, 10, "bold"))
        st.map("TNotebook.Tab",
               background=[("selected", PANEL), ("active", CARD_SEL)],
               foreground=[("selected", ACCENT), ("active", FG)])

        nb = ttk.Notebook(win)
        nb.pack(fill="both", expand=True, padx=16, pady=(10, 4))
        wrap = _wraps(win, width)
        for sec in MANUAL_TABS:
            page = tk.Frame(nb, bg=PANEL)
            nb.add(page, text=sec.title)
            sc = _Scroll(page, bg=PANEL)
            sc.pack(fill="both", expand=True)
            labels: list[tuple[tk.Label, int]] = []
            _render_blocks(sc.inner, sec.blocks, fam, wrap,
                           on_label=lambda l, extra=0: labels.append((l, extra)))
            tk.Frame(sc.inner, bg=PANEL, height=16).pack(fill="x")

            def _resize(event, labels=labels, sc=sc):
                w = max(420, event.width - 120)
                for lbl, extra in labels:
                    try:
                        lbl.configure(wraplength=max(200, w - extra))
                    except Exception:
                        pass

            sc.canvas.bind("<Configure>", lambda e, f=sc._resize, g=_resize: (f(e), g(e)))

        if tab:
            for i, sec in enumerate(MANUAL_TABS):
                if sec.key == tab:
                    nb.select(i)
                    break

        foot = tk.Frame(win, bg=BG)
        foot.pack(fill="x", padx=18, pady=(0, 10))
        tk.Label(foot, text="이 설명서는 앱 안 [📖 사용 설명서] 에 언제든 다시 열 수 있습니다.",
                 bg=BG, fg=MUTED, font=(fam, 11)).pack(side="left")
        ttk.Button(foot, text="닫기", command=win.destroy).pack(side="right")
        try:
            win.transient(master.winfo_toplevel())
            win.lift()
            win.focus_set()
        except Exception:
            pass
        return win

    return show_manual


def show_manual(master, family: str = "", tab: str | None = None,
                width: int = 1160, height: int = 800):
    """사용 설명서 창을 연다(tkinter 는 이때 처음 불러온다)."""
    return _tk_gui()(master, family=family, tab=tab, width=width, height=height)
