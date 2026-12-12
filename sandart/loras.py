"""추천 샌드아트 LoRA 카탈로그 + 설치 도우미.

Draw Things 에 LoRA 를 넣으면 '모래로 그린 그림' 느낌이 크게 좋아진다.
이 모듈은 ① 어떤 LoRA 가 좋은지(기반 모델·트리거·가중치·용도) ② 모델 페이지 열기
③ 직접 파일 주소가 있는 것은 진행률을 보이며 내려받기 까지를 맡는다.

내려받은 `.safetensors` 는 사용자가 Draw Things 의 Model → Manage → Import LoRA 로
가져오면 되고, 그 안내 문구도 여기서 만든다.
"""
from __future__ import annotations

import shutil
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path


class LoraDownloadError(RuntimeError):
    pass


@dataclass(frozen=True)
class LoraInfo:
    key: str
    name: str
    repo: str               # 저장소/모델 이름
    base: str               # 기반 모델
    trigger: str            # 트리거 단어
    weight: str             # 권장 가중치
    use: str                # 용도
    page_url: str           # 모델 페이지(브라우저)
    direct_url: str = ""    # .safetensors 직접 내려받기 주소(있으면)
    size_hint: str = ""     # 파일 크기 안내

    @property
    def can_download(self) -> bool:
        return bool(self.direct_url)


LORA_CATALOG: list[LoraInfo] = [
    LoraInfo(
        key="sand-style-sdxl",
        name="Sand Style SDXL",
        repo="RalFinger/sand-style-sdxl-lora",
        base="SDXL 1.0",
        trigger="ral-sand",
        weight="0.7~0.9",
        use="반짝이는 모래 입자·역광 라이트박스 질감을 진하게",
        page_url="https://huggingface.co/RalFinger/sand-style-sdxl-lora",
        direct_url=("https://huggingface.co/RalFinger/sand-style-sdxl-lora/resolve/main/"
                    "ral-sand-sdxl.safetensors?download=true"),
        size_hint="228MB",
    ),
    LoraInfo(
        key="sdxl-sanddrawing",
        name="SDXL Sanddrawing",
        repo="civitai 185138 · SDXL Sanddrawing",
        base="SDXL 1.0",
        trigger="A sanddrawing of",
        weight="0.6~0.8",
        use="손으로 그린 모래 그림(라이트테이블) 느낌",
        page_url="https://civitai.com/models/185138/sdxl-sanddrawing",
        size_hint="Civitai 페이지에서 원클릭 Import",
    ),
    LoraInfo(
        key="sand-art-texture",
        name="Sand Art Texture",
        repo="civitai 2870463 · Sand Art Texture",
        base="SDXL 1.0 (Juggernaut XL 권장)",
        trigger="artsandtexture",
        weight="0.5~0.8",
        use="모래 알갱이 결·질감만 살리기",
        page_url="https://civitai.com/models/2870463/sand-art-texture-art-style-sdxl-lora",
        size_hint="Civitai 페이지에서 원클릭 Import",
    ),
]


def catalog() -> list[LoraInfo]:
    return list(LORA_CATALOG)


def find(key_or_name: str) -> LoraInfo | None:
    k = (key_or_name or "").strip().lower()
    for it in LORA_CATALOG:
        if k in (it.key.lower(), it.name.lower()) or k == it.trigger.lower():
            return it
    for it in LORA_CATALOG:
        if k and k in it.name.lower():
            return it
    return None


def trigger_words() -> list[str]:
    return [it.trigger for it in LORA_CATALOG]


# ------------------------------------------------------------------ 내려받기
def filename_for(info: LoraInfo) -> str:
    if info.direct_url:
        name = info.direct_url.split("?")[0].rstrip("/").split("/")[-1]
        if name.endswith(".safetensors"):
            return name
    return f"{info.key}.safetensors"


def download(info: LoraInfo, dest_dir: str | Path, progress=None,
             timeout: float = 60.0) -> Path:
    """LoRA 파일을 dest_dir 로 내려받고 경로를 돌려준다.

    progress(받은바이트, 전체바이트) — 전체 크기를 모르면 전체가 0.
    """
    if not info.direct_url:
        raise LoraDownloadError(
            f"{info.name} 은(는) 직접 내려받기 주소가 없습니다.\n"
            f"{info.page_url} 에서 'Draw Things 로 보내기'(원클릭 Import)를 쓰세요.")
    dest = Path(dest_dir).expanduser()
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / filename_for(info)
    part = target.with_suffix(target.suffix + ".part")
    req = urllib.request.Request(info.direct_url, headers={"User-Agent": "SandArt-Studio"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r, open(part, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            got = 0
            while True:
                chunk = r.read(262144)
                if not chunk:
                    break
                f.write(chunk)
                got += len(chunk)
                if progress:
                    progress(got, total)
    except urllib.error.HTTPError as e:
        part.unlink(missing_ok=True)
        raise LoraDownloadError(f"내려받기 실패 — HTTP {e.code} ({info.page_url})") from e
    except urllib.error.URLError as e:
        part.unlink(missing_ok=True)
        raise LoraDownloadError(f"내려받기 실패 — 인터넷 연결을 확인하세요: {e}") from e
    except Exception as e:
        part.unlink(missing_ok=True)
        raise LoraDownloadError(f"내려받기 실패: {e}") from e
    if part.stat().st_size < 1024:
        part.unlink(missing_ok=True)
        raise LoraDownloadError("내려받은 파일이 너무 작습니다. 주소가 만료되었을 수 있습니다.")
    shutil.move(str(part), str(target))
    return target


def import_guide(path: str | Path | None = None) -> str:
    """내려받은 뒤 Draw Things 에 넣는 방법."""
    where = f"\n파일: {path}" if path else ""
    return (
        "Draw Things 에 넣는 방법\n"
        "① Draw Things → 왼쪽 위 ≡ → Model → Manage → Import LoRA\n"
        "② 방금 내려받은 .safetensors 파일을 고릅니다.\n"
        "③ 이 앱의 [🔄] 를 눌러 LoRA 목록을 새로 읽고, 고른 뒤 [✨ 트리거 적용 & 선택] 을 누르세요."
        + where
    )


def load_guide(info: LoraInfo) -> str:
    """카탈로그 한 항목의 사용 안내(트리거·가중치)."""
    return (f"트리거 '{info.trigger}' 를 프롬프트 앞에, 가중치는 {info.weight} 로 시작하세요. "
            f"기반 모델: {info.base}")
