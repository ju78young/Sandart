# 🎨 샌드아트 스튜디오 (SandArt Studio)

**사진 한 장이면, 모래로 그린 듯한 영상 한 편이 됩니다.**

맥(macOS · Apple Silicon)에서 바로 실행되는 샌드아트 영상 제작 프로그램입니다.
인물 사진을 넣으면 **① 희미한 모래 윤곽선 → ② 눈·입·표정이 드러나는 완성 얼굴** 순서로
서서히 나타나는 리빌 애니메이션을 만들어 주고, 여러 장면을 이어 자막·음악이 들어간
MP4 영상으로 완성합니다. 인터넷이나 AI가 없어도 앱 안의 변환 엔진만으로 동작합니다.

![화면](docs/스크린샷.png)

---

## ✨ 이런 것을 합니다

| 기능 | 설명 |
| --- | --- |
| **인물 얼굴 묘사 리빌** | 윤곽선 스케치가 먼저 그려지고, 이어 모래 명암·눈·표정이 차오릅니다 |
| **모래 그림 변환** | 사진을 모래알 질감·웜골드 백라이트로 바꾸고, 바탕은 모래판처럼 어둡게 비웁니다 |
| **4가지 장면 효과** | 얼굴 윤곽 리빌 · 일반 모래 전환 · 모래 흩날림 · 부드러운 줌인 |
| **스토리보드** | 장면 추가/삭제/순서 바꾸기/길이(초)/한글 자막을 카드에서 바로 |
| **동영상 클립** | 작가의 손 클로즈업 같은 mp4 를 장면으로 넣으면 화면 비율에 맞춰 잘라 씁니다 |
| **9:16 · 16:9** | 1080×1920(쇼츠) / 1920×1080 두 가지 화면 비율 |
| **자막** | 한글 글꼴 자동 탐색(Apple SD 고딕 Neo / Noto Sans KR / 나눔고딕) + 외곽선 |
| **음악** | BGM 파일을 고르고 페이드 인/아웃 (음악이 없어도 재생 호환용 무음 트랙을 넣어 줍니다) |
| **영상 만들기** | FFmpeg 로 소리 포함 MP4 완성 (앱에 FFmpeg 포함 — 따로 설치 불필요) |
| **Draw Things 연동** | 켜져 있으면 AI로 한 번 더 그려 주고(txt2img·img2img), 꺼져 있어도 자체 변환으로 진행 |
| **글로 만들기** | 사진 없이 "모래로 그린 바닷가 노을" 같은 설명만으로도 만들 수 있습니다(Draw Things) |

## 🖼 예시

| 1단계 — 모래 윤곽선 | 2단계 — 완성된 얼굴 |
| --- | --- |
| ![윤곽선](docs/윤곽선_예시.png) | ![완성](docs/모래그림_예시.png) |

---

## ⬇️ 설치

1. [Releases](../../releases) 에서 `SandArt-Studio-1.0.0-macOS-arm64.dmg` 를 내려받습니다.
2. dmg 를 열고 **SandArt-Studio** 를 `응용 프로그램` 폴더로 끌어다 놓습니다.
3. 처음 열 때 *"확인되지 않은 개발자"* 안내가 나오면 앱을 **오른쪽 클릭 → 열기** 로 한 번만 열어 주세요.
   (그 다음부터는 그냥 열립니다.)

> Apple Silicon(M1~M4) 전용입니다. Intel 맥에서는 실행되지 않습니다.

## 🚀 처음 쓰기 (5단계)

1. **① 사진 열기** — 얼굴이 잘 보이는 사진을 고릅니다. (사진 없이 **✍ 글로 만들기** 도 가능)
2. **② 모래 그림 만들기** — 프리셋(인물 얼굴 묘사 / 감성 풍경 / 타이틀)을 고르고 누릅니다. 5~10초면 완성됩니다.
3. **③ 스토리보드에 장면으로 넣기** — 카드에서 효과·길이·자막을 고칩니다.
4. **④ 비율과 음악** — 9:16 / 16:9, BGM, 페이드 인·아웃을 정합니다.
5. **⑤ 🎬 샌드아트 영상 만들기** — 완성되면 바로 열어 볼 수 있습니다.

## 🔗 Draw Things 와 함께 쓰기 (선택)

[Draw Things](https://drawthings.ai) 는 맥에서 도는 무료 AI 그림 앱입니다. 켜 두면
샌드아트 스튜디오가 사진을 AI로 한 번 더 모래 그림처럼 다시 그려 줍니다.

1. App Store 에서 **Draw Things** 설치 후 실행
2. 오른쪽 위 **⚙ 설정 → HTTP API Server** 켜기
3. 샌드아트 스튜디오에서 **[🔍 연결 확인]** → `● 연결됨`

꺼져 있어도 괜찮습니다. 앱 안의 자체 변환 엔진이 같은 일을 합니다(인터넷 필요 없음).

## 📁 파일이 저장되는 곳

| 무엇 | 어디 |
| --- | --- |
| 만든 모래 그림 | `~/Documents/SandArtStudio/images` |
| 완성한 영상 | `~/Documents/SandArtStudio/output` |
| 스토리보드 저장(`.sandart`) | `~/Documents/SandArtStudio/projects` |
| 설정 | `~/Documents/SandArtStudio/설정.ini` |

## 🎬 영상 사양

- 화면: 1080×1920(9:16) 또는 1920×1080(16:9), 30fps
- 코덱: H.264(yuv420p) + AAC — 유튜브 쇼츠·릴스·프레젠테이션에 그대로 올릴 수 있습니다
- 장면 사이는 0.6초 크로스페이드로 이어집니다

---

## 🛠 직접 빌드하기 (개발자용)

```bash
git clone https://github.com/ju78young/Sandart.git
cd SandArt-Studio
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python sandart_studio.pyw          # 실행 (macOS · Linux 모두)
python -m pytest -q                # 검사 43개
```

`.app` 만들기는 GitHub Actions(`.github/workflows/build-mac-dmg.yml`)가 맡습니다.
태그(`v1.0.0`)를 밀면 arm64 `.dmg` 를 만들어 Release 에 올립니다.

### 폴더 구성

```
sandart/
  sandengine.py   사진 → 모래 그림 (윤곽선·모래 입자·백라이트 명암·얼굴 강조)
  reveal.py       장면 효과(리빌·모래 전환·흩날림·줌인) 프레임 생성
  subtitles.py    한글 자막 그리기(줄바꿈·외곽선)
  storyboard.py   장면·프로젝트(.sandart) 저장
  render.py       FFmpeg 로 장면 이어 붙이고 음악 얹어 MP4 만들기
  drawthings.py   Draw Things HTTP API 연동
  ui.py           화면(Tkinter)
tests/            검사 43개 (엔진·효과·자막·저장·연동·실제 MP4 렌더)
```

## 💛 후원

만들어 쓰시는 데 도움이 되었다면 커피 한 잔: [buymeacoffee.com/ju78young](https://buymeacoffee.com/ju78young)

## 📄 라이선스

MIT License — `LICENSE` 를 보세요. 함께 쓰는 오픈소스는 `오픈소스_라이선스/` 에 정리해 두었습니다.
