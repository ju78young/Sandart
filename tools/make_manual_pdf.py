"""샌드아트 스튜디오 v1.1.0 — PDF 사용 설명서 만들기.

    python3 tools/make_manual_pdf.py

downloads/SandArt-Studio-v1.1.0-사용설명서.pdf 와 docs/ 사본을 만든다.
글은 앱 안 설명서(sandart/manual.py)·추천 프롬프트(sandart/prompts.py)에서 그대로 가져와
앱과 PDF 가 서로 다른 말을 하지 않게 했다.
"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sandart import manual as M  # noqa: E402
from sandart import prompts as P  # noqa: E402

W, H = 1240, 1754          # A4 @150dpi
MARGIN = 88
SHOT_DIR = Path("/workspace/downloads/sandart-v110")
OUT_PDF = Path("/workspace/downloads/SandArt-Studio-v1.1.0-사용설명서.pdf")
OUT_COPY = ROOT / "docs" / "SandArt-Studio-v1.1.0-사용설명서.pdf"

INK = (32, 30, 28)
MUTED = (110, 102, 92)
ACCENT = (176, 108, 28)
ACCENT_SOFT = (255, 246, 233)
LINE = (224, 218, 208)
BG = (255, 255, 255)
CODE_BG = (246, 243, 238)

FONT_CANDIDATES = [
    (ROOT.parent / "NotoSansKR-Regular.ttf", ROOT.parent / "NotoSansKR-Bold.ttf"),
    (Path("/workspace/work/NotoSansKR-Regular.ttf"), Path("/workspace/work/NotoSansKR-Bold.ttf")),
    (Path("/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.ttf"),
     Path("/usr/share/fonts/pickle-hwp/NotoSansMonoCJKkr-Regular.ttf")),
]


def _fonts():
    for reg, bold in FONT_CANDIDATES:
        if reg.exists() and bold.exists():
            return reg, bold
    raise SystemExit("한글 글꼴을 찾지 못했습니다.")


REG_PATH, BOLD_PATH = _fonts()
def _coverage(path: Path) -> set[int]:
    try:
        from fontTools.ttLib import TTFont

        return set(TTFont(str(path)).getBestCmap() or {})
    except Exception:
        return set()


#: 글꼴에 없는 글자는 이렇게 바꿔 쓴다(이모지는 PDF 에서 네모로 보이기 때문)
REPLACE = {"⚙": "설정 ", "🔄": "새로 고침", "📋": "", "🎬": "", "✨": "", "✍": "", "📷": "",
           "🧩": "", "🔍": "", "💾": "", "📂": "", "🎵": "", "📁": "", "⬇": "", "🌐": "",
           "☕": "", "⬆": "", "✦": "", "❓": "", "🎨": ""}
_COVER = _coverage(REG_PATH) & _coverage(BOLD_PATH) or set(range(0x0020, 0xD7A4))


def safe(text: str) -> str:
    """글꼴이 모르는 글자를 지우거나 말로 바꾼다(네모 깨짐 방지)."""
    if not text:
        return ""
    out = []
    for ch in str(text):
        if ch in "\n\t " or ord(ch) in _COVER:
            out.append(ch)
        else:
            out.append(REPLACE.get(ch, ""))
    import re

    return re.sub(r" {2,}", " ", "".join(out)).replace(" ,", ",").replace("( ", "(")


_cache: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    key = ("b" if bold else "r", size)
    if key not in _cache:
        _cache[key] = ImageFont.truetype(str(BOLD_PATH if bold else REG_PATH), size)
    return _cache[key]


# ------------------------------------------------------------------ 글 배치 도우미
def wrap_text(draw: ImageDraw.ImageDraw, text: str, fnt, max_w: float) -> list[str]:
    """공백 단위로 접고, 한 단어가 너무 길면 글자 단위로 자른다(한글 대응)."""
    lines: list[str] = []
    for raw in text.split("\n"):
        words = raw.split(" ")
        line = ""
        for w in words:
            cand = (line + " " + w).strip() if line else w
            if draw.textlength(cand, font=fnt) <= max_w or not line:
                if draw.textlength(cand, font=fnt) > max_w:
                    # 단어 하나가 폭을 넘음 — 글자로 자른다
                    piece = ""
                    for ch in cand:
                        if draw.textlength(piece + ch, font=fnt) > max_w and piece:
                            lines.append(piece)
                            piece = ch
                        else:
                            piece += ch
                    line = piece
                else:
                    line = cand
            else:
                lines.append(line)
                line = w
        lines.append(line)
    return lines


class Doc:
    def __init__(self) -> None:
        self.pages: list[Image.Image] = []
        self.img: Image.Image
        self.d: ImageDraw.ImageDraw
        self.y = MARGIN
        self._page_no = 0
        self._total = 0
        self._footer_text = "샌드아트 스튜디오 v1.1.0 사용 설명서"

    # ---------------------------------------------------------- 페이지
    def new_page(self, running: str = "") -> None:
        if self._page_no:
            self._close_page()
        self._page_no += 1
        self.img = Image.new("RGB", (W, H), BG)
        self.d = ImageDraw.Draw(self.img)
        self.y = MARGIN
        self._running = running
        if running:
            self.d.text((MARGIN, MARGIN - 26), running, font=font(21), fill=ACCENT)
            self.d.line([(MARGIN, MARGIN - 4), (W - MARGIN, MARGIN - 4)], fill=LINE, width=2)
            self.y = MARGIN + 26

    def _close_page(self) -> None:
        self.d = ImageDraw.Draw(self.img)
        f = font(19)
        self.d.line([(MARGIN, H - 70), (W - MARGIN, H - 70)], fill=LINE, width=1)
        self.d.text((MARGIN, H - 58), self._footer_text, font=f, fill=MUTED)
        num = f"{self._page_no} / {self._total}"
        w = self.d.textlength(num, font=f)
        self.d.text((W - MARGIN - w, H - 58), num, font=f, fill=MUTED)
        self.pages.append(self.img)

    def space(self, px: int = 14) -> None:
        self.y += px

    def h1(self, text: str, sub: str = "") -> None:
        text, sub = safe(text), safe(sub)
        self.d.text((MARGIN, self.y), text, font=font(40, True), fill=INK)
        self.y += 56
        if sub:
            for ln in wrap_text(self.d, sub, font(23), W - 2 * MARGIN):
                self.d.text((MARGIN, self.y), ln, font=font(23), fill=MUTED)
                self.y += 33
            self.y += 4

    def h2(self, text: str) -> None:
        text = safe(text)
        self.y += 16
        self.d.rectangle([MARGIN, self.y + 4, MARGIN + 6, self.y + 34], fill=ACCENT)
        self.d.text((MARGIN + 18, self.y), text, font=font(29, True), fill=INK)
        self.y += 48

    def body(self, text: str, size: int = 24, color=INK, gap: int = 10) -> None:
        text = safe(text)
        f = font(size)
        for ln in wrap_text(self.d, text, f, W - 2 * MARGIN):
            self.d.text((MARGIN, self.y), ln, font=f, fill=color)
            self.y += int(size * 1.45)
        self.y += gap

    def bullets(self, items: list[str], size: int = 24, gap: int = 8) -> None:
        items = [safe(x) for x in items]
        f = font(size)
        for it in items:
            lines = wrap_text(self.d, it, f, W - 2 * MARGIN - 30)
            self.d.ellipse([MARGIN + 3, self.y + 10, MARGIN + 12, self.y + 19], fill=ACCENT)
            for ln in lines:
                self.d.text((MARGIN + 28, self.y), ln, font=f, fill=INK)
                self.y += int(size * 1.45)
            self.y += gap

    def note(self, text: str, warn: bool = False, size: int = 21) -> None:
        text = safe(text)
        f = font(size)
        lines = wrap_text(self.d, text, f, W - 2 * MARGIN - 44)
        h = len(lines) * int(size * 1.5) + 26
        box = [MARGIN, self.y, W - MARGIN, self.y + h]
        bg = (253, 236, 231) if warn else ACCENT_SOFT
        self.d.rectangle(box, fill=bg)
        self.d.rectangle([box[0], box[1], box[0] + 6, box[3]], fill=(196, 70, 48) if warn else ACCENT)
        ty = self.y + 13
        for ln in lines:
            self.d.text((MARGIN + 22, ty), ln, font=f, fill=INK)
            ty += int(size * 1.5)
        self.y += h + 14

    def code(self, text: str, size: int = 20) -> None:
        text = safe(text)
        f = font(size)
        lines = wrap_text(self.d, text, f, W - 2 * MARGIN - 30)
        h = len(lines) * int(size * 1.5) + 24
        self.d.rectangle([MARGIN, self.y, W - MARGIN, self.y + h], fill=CODE_BG, outline=LINE)
        ty = self.y + 12
        for ln in lines:
            self.d.text((MARGIN + 16, ty), ln, font=f, fill=(70, 60, 50))
            ty += int(size * 1.5)
        self.y += h + 14

    def table(self, header: tuple[str, ...], rows: list[tuple[str, ...]],
              widths: tuple[int, ...] | None = None, size: int = 21) -> None:
        header = tuple(safe(h) for h in header)
        rows = [tuple(safe(c) for c in r) for r in rows]
        n = len(header)
        widths = widths or tuple([1] * n)
        total = sum(widths)
        avail = W - 2 * MARGIN
        cols = [avail * w / total for w in widths]
        f = font(size)
        fb = font(size, True)
        pad = 12

        def row_height(cells, fnt) -> int:
            hgt = 1
            for c, wpx in zip(cells, cols):
                lines = wrap_text(self.d, c, fnt, wpx - 2 * pad)
                hgt = max(hgt, len(lines))
            return hgt * int(size * 1.5) + 2 * pad

        # 머리글
        hh = row_height(header, fb)
        x = MARGIN
        self.d.rectangle([MARGIN, self.y, W - MARGIN, self.y + hh], fill=(247, 241, 231))
        for i, (cell, wpx) in enumerate(zip(header, cols)):
            self.d.text((x + pad, self.y + pad), cell, font=fb, fill=ACCENT)
            if i:
                self.d.line([(x, self.y), (x, self.y + hh)], fill=LINE, width=1)
            x += wpx
        self.d.line([(MARGIN, self.y + hh), (W - MARGIN, self.y + hh)], fill=LINE, width=1)
        self.y += hh

        for r, row in enumerate(rows):
            rh = row_height(row, f)
            x = MARGIN
            if r % 2 == 1:
                self.d.rectangle([MARGIN, self.y, W - MARGIN, self.y + rh], fill=(252, 250, 247))
            for i, (cell, wpx) in enumerate(zip(row, cols)):
                lines = wrap_text(self.d, cell, f, wpx - 2 * pad)
                ty = self.y + pad
                for ln in lines:
                    self.d.text((x + pad, ty), ln, font=f, fill=INK)
                    ty += int(size * 1.5)
                if i:
                    self.d.line([(x, self.y), (x, self.y + rh)], fill=LINE, width=1)
                x += wpx
            self.y += rh
            self.d.line([(MARGIN, self.y), (W - MARGIN, self.y)], fill=LINE, width=1)
        self.y += 16

    def shot(self, path: Path, caption: str = "", max_w: int | None = None,
             max_h: int = 720) -> None:
        if not path.exists():
            return
        im = Image.open(path).convert("RGB")
        max_w = max_w or (W - 2 * MARGIN)
        scale = min(max_w / im.width, max_h / im.height, 1.0)
        im = im.resize((int(im.width * scale), int(im.height * scale)), Image.LANCZOS)
        x = MARGIN + (max_w - im.width) // 2
        self.img.paste(im, (x, self.y))
        self.d.rectangle([x - 1, self.y - 1, x + im.width, self.y + im.height], outline=(206, 198, 186))
        self.y += im.height + 10
        caption = safe(caption)
        if caption:
            f = font(19)
            w = self.d.textlength(caption, font=f)
            self.d.text((MARGIN + (W - 2 * MARGIN - w) / 2, self.y), caption, font=f, fill=MUTED)
            self.y += 32
        self.y += 6

    def save(self, total_pages: int) -> None:
        self._total = total_pages
        self._close_page()

    def write(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.pages[0].save(path, "PDF", save_all=True, append_images=self.pages[1:],
                           resolution=150.0, title="샌드아트 스튜디오 v1.1.0 사용 설명서")


# ------------------------------------------------------------------ 표지
def cover(doc: Doc) -> None:
    doc.new_page()
    d = doc.d
    d.rectangle([0, 0, W, 16], fill=ACCENT)
    y = 150
    d.text((MARGIN, y), "샌드아트 스튜디오", font=font(58, True), fill=INK)
    y += 78
    d.text((MARGIN, y), "v1.1.0 사용 설명서", font=font(40), fill=ACCENT)
    y += 74
    d.text((MARGIN, y), "사진 한 장, 문장 한 줄로 모래로 그린 영상 한 편",
           font=font(27), fill=MUTED)
    doc.y = y + 60

    doc.note("처음이면 이 순서대로 한 번만 따라 해 보세요. 그다음부터는 [템플릿] 으로 시작하는 것이 가장 빠릅니다.")
    doc.bullets([
        "① Draw Things 를 켜고 HTTP API Server 를 연다 (AI 로 그릴 때만 필요)",
        "② 왼쪽 '작업 모델' 에서 쓸 모델을 고른다 — 맥미니 M4 추천 표는 3쪽",
        "③ 사진으로 만들거나, [글로 만들기] 에서 추천 프롬프트를 고른다",
        "④ [템플릿] 으로 장면을 채우고 자막·음악·움직임을 정한다",
        "⑤ [샌드아트 영상 만들기] — 완성된 MP4 를 바로 확인한다",
    ], size=25, gap=10)
    doc.space(10)
    doc.shot(SHOT_DIR / "01_메인화면.png", "그림 1. 샌드아트 스튜디오 메인 화면 (왼쪽: 그림 준비 · 가운데: 스토리보드 · 오른쪽: 미리보기와 출력)",
             max_h=640)


def page_toc(doc: Doc) -> None:
    doc.new_page("목차")
    doc.h1("이 설명서에서 다루는 것")
    rows = [
        ("1", "Draw Things 준비 — 화면 구성 · HTTP API · 맥미니 M4 추천 모델 · LoRA", "3~4 쪽"),
        ("2", "연결은 되는데 글로 만들기가 안 될 때 — 점검표", "5 쪽"),
        ("3", "사진으로 · 글로 모래 그림 만들기 (추천 프롬프트 24 + I2V 4쌍)", "6 쪽"),
        ("4", "템플릿 · 스토리보드 · 줌 모션 · BGM 평준화로 영상 완성", "7 쪽"),
        ("5", "모래 영상 만들기 — Draw Things 2단계 I2V 워크플로", "8~9 쪽"),
        ("6", "보너스 — 고품질 클라우드 영상 AI (Higgsfield) 연동", "10 쪽"),
        ("7", "파일 위치 · 자주 묻는 것", "11 쪽"),
    ]
    doc.table(("장", "내용", "쪽"), rows, widths=(1, 9, 1.4), size=22)
    doc.h2("이 앱이 하는 세 가지")
    doc.bullets([
        "사진 → 모래 그림 : 사진의 윤곽·명암을 모래로 옮깁니다(자체 변환, 인터넷 불필요).",
        "글 → 모래 그림 : Draw Things AI 로 설명만 보고 새로 그립니다.",
        "그림 → 영상 : 장면을 이어 붙이고 자막·음악·움직임을 얹어 MP4 로 만듭니다.",
    ], size=23)
    doc.h2("화면은 세 칸입니다")
    doc.table(("칸", "하는 일"),
              [("왼쪽 · 그림 준비", "Draw Things 연결과 작업 모델, 사진 열기, 글로 만들기, 추천 LoRA, 모래 그림 만들기"),
               ("가운데 · 스토리보드", "장면 카드(그림·효과·길이·자막), 템플릿, 불러오기·저장"),
               ("오른쪽 · 미리보기와 출력", "고른 장면 미리보기, 화면 비율, 배경 음악, 움직임, 음량 평준화, 영상 만들기")],
              widths=(26, 66), size=20)
    doc.h2("준비물")
    doc.bullets([
        "맥(Apple Silicon) — 이 앱 하나면 됩니다. 글꼴과 FFmpeg 이 앱 안에 들어 있습니다.",
        "Draw Things(선택) — AI 로 다시 그리거나 글 그림을 만들 때만. App Store 에서 무료로 받습니다.",
        "시간 — 템플릿으로 3장면 영상을 만드는 데 10분 안쪽, I2V 까지 하면 장면당 몇 분 더.",
    ], size=22, gap=7)
    doc.note("맥(Apple Silicon) 전용입니다. 처음 열 때 '확인되지 않은 개발자' 안내가 나오면 앱을 오른쪽 클릭 → [열기] 로 한 번만 열어 주세요.")


def page_drawthings(doc: Doc) -> None:
    doc.new_page("1 · Draw Things 준비")
    doc.h1("Draw Things 준비", "AI 로 다시 그리려면 Draw Things 를 켜 두어야 합니다. 꺼져 있어도 앱 안의 자체 변환으로 영상은 만들 수 있습니다.")
    doc.h2("1. 설치와 화면 구성")
    doc.bullets([s for s in M.SCREEN_STEPS], size=22, gap=6)
    doc.table(M.SCREEN_TABLE_HEADER, M.SCREEN_TABLE_ROWS, widths=(24, 60), size=20)
    doc.h2("처음에 많이 하는 실수")
    doc.bullets([
        "HTTP API Server 를 켜지 않은 채 [연결 확인] 만 누른다 → '연결 안 됨' 이 나오면 설정을 다시 확인하세요.",
        "포트를 다른 번호로 바꿔 놓는다 → 이 앱의 Draw Things 주소도 같은 번호로 바꿔야 합니다(기본 7860).",
        "모델을 내려받기만 하고 '현재 모델'로 고르지 않는다 → 앱의 '작업 모델' 목록에도 그 이름이 보여야 합니다.",
    ], size=21, gap=6)


def page_drawthings2(doc: Doc) -> None:
    doc.new_page("1 · Draw Things 준비")
    doc.h2("2. HTTP API 켜기 (가장 중요)")
    doc.bullets([
        "Draw Things 오른쪽 위 ⚙(설정) → 맨 아래 [HTTP API Server] 스위치를 켭니다.",
        "포트는 7860 그대로 두세요. 바꿨다면 이 앱의 Draw Things 주소도 함께 바꿔야 합니다.",
        "맥이 '방화벽 허용'을 물으면 허용을 누릅니다(로컬 연결이라 외부에 열리지 않습니다).",
        "이 앱 왼쪽 ① 카드에서 [연결 확인] → '● 연결됨 · 모델 …' 이 나오면 준비 끝.",
    ], size=22, gap=6)
    doc.note("설정 창의 메뉴 이름은 Draw Things 판에 따라 조금 다를 수 있습니다. 'HTTP API' 라는 글자를 찾으세요.")
    doc.h2("3. 맥미니 M4 기준 — 어떤 모델을 받을까요?")
    doc.table(M.MODEL_TABLE_HEADER, M.MODEL_TABLE_ROWS, widths=(22, 30, 18, 15), size=20)
    doc.note(M.MODEL_TABLE_NOTE)
    doc.h2("4. 모델 내려받기 · 작업 모델 고르기")
    doc.bullets([
        "Draw Things 왼쪽 위 ≡ → Models 에서 이름을 검색하고 ↓ 를 누릅니다(몇 GB, 5~20분).",
        "내려받은 모델을 눌러 '현재 모델'로 선택합니다.",
        "이 앱 왼쪽 '작업 모델' 칸에 같은 이름이 보입니다. 안 보이면 [새로 고침] 을 누르세요.",
        "모델을 고르면 [모델 맞춤 자동 설정] 이 스텝·CFG·해상도를 그 모델에 맞게 채웁니다.",
    ], size=22, gap=6)
    doc.h2("5. LoRA — 모래 질감 (선택)")
    doc.table(M.LORA_TABLE_HEADER, M.LORA_TABLE_ROWS, widths=(26, 20, 14, 26), size=20)
    doc.note(M.LORA_NOTE)
    doc.body("앱 왼쪽 [추천 LoRA] 창에서 세 가지를 한 번에 할 수 있습니다 — 모델 페이지 열기 · 직접 다운로드(진행률 표시) · "
             "트리거 적용 & 선택. 내려받은 파일은 Draw Things → Model → Manage → Import LoRA 로 넣습니다.", size=22)


def page_trouble(doc: Doc) -> None:
    doc.new_page("2 · 안 될 때 점검표")
    doc.h1("연결은 되는데 글로 만들기가 안 될 때",
           "대부분은 '모델' 문제입니다. 아래 세 가지를 먼저 보고, 그래도 안 되면 표에서 증상을 찾으세요.")
    doc.h2("먼저 이 세 가지")
    doc.bullets([
        "Draw Things 에 모델이 내려받아져 있는가 (Models 화면에 ↓ 가 아니라 체크)",
        "이 앱의 '작업 모델' 에 그 모델이 선택돼 있는가",
        "해상도가 모델에 맞는가 — SD 1.5 계열이면 [빠름 512px]",
    ], size=23, gap=7)
    doc.h2("증상별 점검표")
    doc.table(M.TROUBLE_HEADER, M.TROUBLE_ROWS, widths=(28, 30, 34), size=17)
    doc.note("그래도 안 되면 '자체 변환'으로 먼저 영상을 만들어 보세요. 영상이 나오면 문제는 Draw Things 쪽에만 있습니다.")


def page_make(doc: Doc) -> None:
    doc.new_page("3 · 사진 · 글로 만들기")
    doc.h1("사진으로 · 글로 모래 그림 만들기")
    doc.h2("사진으로 만들기")
    doc.bullets([
        "왼쪽 [사진 열기] 로 사진을 고릅니다. 얼굴이 크게 나온 세로 사진이 가장 잘 나옵니다.",
        "프리셋(인물 얼굴 묘사 / 감성 풍경 / 타이틀)을 고릅니다.",
        "'자체 변환' 은 5~10초, 'Draw Things AI로 다시 그리기' 는 1~3분 걸립니다.",
        "[모래 그림 만들기] → 오른쪽에서 완성·윤곽선·비교로 확인 → [스토리보드에 장면으로 넣기].",
    ], size=22, gap=6)
    doc.h2("글로 만들기 — 추천 프롬프트")
    doc.body("전용 창에서 ① 작업 모델 · 해상도 · LoRA 를 확인하고 ② 왼쪽에서 추천 프롬프트를 고르면 "
             "③ 영어 문장이 자동으로 채워집니다. 문장은 그대로 써도 되고 고쳐도 됩니다.", size=22)
    doc.shot(SHOT_DIR / "05_글로만들기_추천프롬프트.png",
             "그림 4. [글로 만들기] 창 — 추천 프롬프트 · 1단계 그림 문장 · 2단계 모션 문장 · 스타일과 LoRA", max_h=430)
    cats = " / ".join(f"{c.title}({len(c.ideas)})" for c in P.CATEGORIES if c.key != "i2v")
    doc.body(f"추천 프롬프트 24개 — {cats}", size=21, color=MUTED)
    doc.body("모래 영상(I2V) 4쌍 — 인물 실루엣·표정 / 풍경(산·호수) / 손으로 그리는 장면 / 모래 흩어짐·엔딩. "
             "1단계 그림 문장과 2단계 모션 문장을 함께 주고 [모션 복사] 로 복사할 수 있습니다.", size=21)
    doc.h2("스타일 · LoRA 트리거 · 제외 문구")
    doc.table(("모래 그림 스타일", "느낌"),
              [(v["label"], v["desc"]) for v in P.STYLES.values()], widths=(3, 7), size=19)
    doc.code("제외(Negative) " + P.COMMON_NEGATIVE, size=17)


def page_template(doc: Doc) -> None:
    doc.new_page("4 · 템플릿 · 영상 완성")
    doc.h1("템플릿으로 시작해 영상까지",
           "[템플릿] 을 고르면 장면 그림·자막·효과·길이가 한 번에 채워집니다. 그림은 앱이 직접 그리므로 사진도 Draw Things 도 없이 바로 렌더링됩니다.")
    doc.shot(SHOT_DIR / "06_템플릿선택.png", "그림 5. 스토리보드 템플릿 5종 — 비율과 장면 수, 쓰는 곳이 함께 보입니다.", max_h=470)
    doc.h2("장면 다듬기")
    doc.bullets([
        "카드에서 효과(얼굴 윤곽 리빌 · 모래 전환 · 흩날림 · 줌인), 길이(초), 자막을 바로 고칩니다.",
        "▲▼ 순서, 복제, 빼기. 마음에 안 드는 장면은 골라서 오른쪽 [이 장면을 글로 다시 만들기] 로 그 장면만 다시 그립니다.",
    ], size=22, gap=6)
    doc.h2("줌 모션 · BGM 평준화 · 렌더링")
    doc.table(("설정", "설명"),
              [("화면 움직임", "없음 / 천천히 줌인 · 줌아웃 / 왼쪽·오른쪽 패닝 — 정지 그림에 생기를 줍니다(동영상 클립에도 적용)"),
               ("음량 평준화", "BGM 을 -16 LUFS(loudnorm)로 맞춥니다. 실패하면 dynaudnorm → 기본 믹스로 자동 폴백"),
               ("페이드 인·아웃", "음악이 시작·끝날 때 부드럽게"),
               ("영상 만들기", "장면 수에 따라 1~5분 · 결과는 ~/Documents/SandArtStudio/output")],
              widths=(3, 9), size=20)
    doc.code("영상 사양  1080×1920 (9:16) 또는 1920×1080 (16:9) · 30fps · H.264(yuv420p) + AAC 48kHz")
    doc.note("결과 창에 '음악: 들어감 — 음량 평준화(-16 LUFS)' 와 '움직임: 천천히 줌인' 이 표시되면 설정이 적용된 것입니다.")


def page_i2v(doc: Doc) -> None:
    doc.new_page("5 · 모래 영상 (I2V)")
    doc.h1("모래 영상 만들기 — Draw Things 2단계 워크플로",
           "글만으로 영상을 뽑는 방식(T2V)보다, 고품질 정지 이미지를 먼저 만들고 그 이미지를 움직이게 하는 "
           "Image-to-Video(I2V) 방식이 역광 라이트박스 질감과 고운 모래 입자를 뭉개지 않습니다.")
    doc.h2("1단계 — 기준 이미지(첫 프레임)")
    doc.bullets([
        "Draw Things 에서 FLUX.1 [dev] 또는 SDXL 계열을 고르고 16:9(1024×576 또는 896×512)로 설정합니다.",
        "역광 조명(backlit lightbox), 따뜻한 호박빛(warm amber), 위에서 내려다보는 구도(overhead top-down view)를 명시합니다.",
        "앱 [글로 만들기] 의 '모래 영상 (I2V)' 갈래에 네 가지 기준 이미지 프롬프트가 들어 있습니다.",
    ], size=21, gap=6)
    doc.h2("2단계 — I2V 설정")
    doc.table(M.I2V_SETTINGS_HEADER, M.I2V_SETTINGS_ROWS, widths=(26, 58), size=18)
    doc.h2("장면별 프롬프트 (기준 이미지 + 모션)")
    doc.body("공통 Negative Prompt — 1단계·2단계 모두에 넣습니다.", size=21)
    doc.code(P.COMMON_NEGATIVE, size=17)
    ideas = P.i2v_ideas()
    for i, idea in enumerate(ideas[:2], start=1):
        doc.body(f"{i}) {idea.title}", size=22, color=ACCENT)
        doc.code("기준 이미지: " + idea.prompt + "\n모션: " + idea.motion, size=16)


def page_i2v2(doc: Doc) -> None:
    doc.new_page("5 · 모래 영상 (I2V)")
    ideas = P.i2v_ideas()
    for i, idea in enumerate(ideas[2:], start=3):
        doc.body(f"{i}) {idea.title}", size=22, color=ACCENT)
        doc.code("기준 이미지: " + idea.prompt + "\n모션: " + idea.motion, size=16)
    doc.note(M.I2V_MEMORY_TIP, warn=True, size=19)
    doc.h2("3. 마지막 프레임으로 장면 잇기(모핑)")
    doc.bullets([f"{i}. {t}" for i, t in enumerate(M.I2V_MERGE_STEPS, start=1)], size=20, gap=5)
    doc.h2("4. 이 앱과 이어 쓰기")
    doc.body(M.I2V_APP_LINK, size=21)
    doc.shot(SHOT_DIR / "03_사용설명서_I2V.png",
             "그림 6. 앱 안 [사용 설명서] ⑤ 모래 영상(I2V) 탭", max_h=330)


def page_higgsfield(doc: Doc) -> None:
    doc.new_page("6 · 보너스")
    doc.h1("보너스 — 고품질 클라우드 영상 AI (Higgsfield)",
           "맥에서 직접 돌리는 I2V 는 메모리·시간 제약이 있습니다. 더 긴 장면이나 더 정교한 손·모래 표현이 필요할 때는 "
           "클라우드 영상 AI 를 쓰고, 마무리는 이 앱에서 합니다.")
    doc.table(("모델", "특징", "길이"),
              [("Seedance 2.5", "원테이크에 강함. 480p Draft 로 먼저 확인한 뒤 1080p/4K 로 마무리", "최대 30초"),
               ("Kling 4.0", "최대 10장 키프레임으로 스토리 순서를 제어", "최대 30초"),
               ("Veo 3.1", "손·모래 표현이 가장 자연스러움. Start & End Frame 지원", "최대 8초")],
              widths=(18, 62, 14), size=20)
    doc.h2("4단계 작업 흐름")
    doc.bullets([
        "① 정지 모래그림 2~3장을 준비합니다 — 이 앱의 [글로 만들기]·[템플릿] 또는 Draw Things 1단계 결과.",
        "② Start Frame + End Frame 에 그 그림들을 등록합니다(장면의 시작과 끝을 그림으로 고정).",
        "③ 프롬프트는 '동작'과 '고정 탑뷰(static overhead camera)' 위주로 짧게 쓰고, 480p/720p 저해상도로 먼저 테스트합니다.",
        "④ 마음에 들면 고해상도로 다시 뽑아 마지막 프레임을 이어 붙이고, 완성된 MP4 를 이 앱의 [＋ 동영상 장면] 으로 넣어 "
        "자막·BGM(음량 평준화)·장면 전환을 합칩니다.",
    ], size=22, gap=8)
    doc.note("Higgsfield 는 인터넷과 유료 크레딧이 필요한 클라우드 서비스입니다. 이 앱과 자동으로 연결되지는 않으며, "
             "영상 파일(MP4)을 주고받는 방식으로 함께 씁니다. 요금·무료 크레딧은 서비스 정책에 따라 달라집니다.", warn=True, size=20)
    doc.h2("어떤 모델을 고를까요?")
    doc.table(("하고 싶은 것", "추천", "이유"),
              [("한 번에 긴 호흡으로", "Seedance 2.5", "30초 원테이크 · 480p Draft → 1080p/4K 마무리"),
               ("여러 장면의 순서를 정확히", "Kling 4.0", "키프레임 10장까지 등록해 스토리 순서 제어"),
               ("손·모래 클로즈업", "Veo 3.1", "손가락과 모래 입자 표현이 가장 자연스러움(8초)")],
              widths=(30, 18, 48), size=19)
    doc.h2("장면별 모션 문장은 그대로 써도 됩니다")
    doc.body("이 설명서 8~9쪽의 네 가지 모션 프롬프트(인물 · 풍경 · 손 · 흩어짐)는 클라우드 모델에도 그대로 통합니다. "
             "배경 설명은 줄이고 '모래가 어떻게 움직이는지'만 남기는 것이 요령입니다.", size=21)
    doc.code("예) fine sand particles drifting slowly across the glass, static overhead camera\n"
             "예) the silhouette gradually dissolving into swirling sand dust from left to right\n"
             "예) continuous stream of sand pouring from fingertips, sand lines reshaping naturally", size=17)
    doc.note("480p/720p 로 먼저 뽑아 구도를 확인하고, 마음에 들 때만 1080p/4K 로 다시 뽑으면 크레딧을 아낄 수 있습니다. "
             "길이가 긴 장면은 '마지막 프레임'을 저장해 두었다가 다음 장면의 Start Frame 으로 쓰면 끊김이 적습니다.")


def page_files(doc: Doc) -> None:
    doc.new_page("7 · 파일 위치 · 자주 묻는 것")
    doc.h1("파일 위치와 자주 묻는 것")
    doc.table(("무엇", "어디"),
              [("만든 모래 그림", "~/Documents/SandArtStudio/images"),
               ("템플릿 기본 그림", "~/Documents/SandArtStudio/templates"),
               ("완성한 영상", "~/Documents/SandArtStudio/output"),
               ("스토리보드(.sandart)", "~/Documents/SandArtStudio/projects"),
               ("설정(모델·해상도·LoRA·모션)", "~/Documents/SandArtStudio/설정.ini")],
              widths=(30, 60), size=20)
    doc.h2("자주 묻는 것")
    doc.body("Q. Draw Things 없이도 되나요?", size=22, color=ACCENT)
    doc.body("A. 됩니다. 자체 변환은 사진의 윤곽·명암을 모래로 옮기므로 인터넷도 AI 도 필요 없습니다. "
             "템플릿 그림도 앱이 직접 그립니다.", size=21)
    doc.body("Q. 앱이 '손상된 앱'이라며 열리지 않아요.", size=22, color=ACCENT)
    doc.body("A. 처음 한 번만 앱을 오른쪽 클릭 → [열기] 로 열어 주세요. 그다음부터는 그냥 열립니다.", size=21)
    doc.body("Q. 영상 만들기가 'FFmpeg 없음' 으로 멈춰요.", size=22, color=ACCENT)
    doc.body("A. 설치 파일(dmg)을 다시 받아 주세요. 앱 안에 FFmpeg 이 들어 있습니다.", size=21)
    doc.body("Q. 자막이 네모(□□)로 보여요.", size=22, color=ACCENT)
    doc.body("A. 상태줄의 '자막 글꼴' 을 확인하세요. 맥 기본 글꼴(Apple SD 고딕 Neo)이 있으면 정상입니다.", size=21)
    doc.body("Q. 한 장면을 더 길게 하고 싶어요.", size=22, color=ACCENT)
    doc.body("A. 카드의 길이를 늘리거나, 긴 장면은 I2V·클라우드 영상으로 만들어 [＋ 동영상 장면] 으로 넣으세요.", size=21)
    doc.space(6)
    doc.shot(SHOT_DIR / "07_추천LoRA.png", "그림 7. [추천 LoRA] 창 — 페이지 열기 · 직접 다운로드 · 트리거 적용", max_h=420)
    doc.note("도움이 되었다면 커피 한 잔: buymeacoffee.com/ju78young  ·  MIT License")


PAGES = [cover, page_toc, page_drawthings, page_drawthings2, page_trouble, page_make,
         page_template, page_i2v, page_i2v2, page_higgsfield, page_files]


def build() -> None:
    doc = Doc()
    doc._total = len(PAGES)          # 페이지 번호를 처음부터 'n / 총쪽수' 로
    for fn in PAGES:
        fn(doc)
    doc.save(len(PAGES))
    doc.write(OUT_PDF)
    OUT_COPY.parent.mkdir(parents=True, exist_ok=True)
    OUT_COPY.write_bytes(OUT_PDF.read_bytes())
    print("PDF:", OUT_PDF, OUT_PDF.stat().st_size, "bytes ·", len(doc.pages), "pages")
    print("복사:", OUT_COPY)


if __name__ == "__main__":
    build()
