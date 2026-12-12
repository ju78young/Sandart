"""Draw Things 로컬 HTTP API 연동.

Draw Things 를 켜면 맥 안에서 `http://127.0.0.1:7860` 로 그림을 만들어 준다.
이 모듈은 다음을 담당한다.

  ① 연결 확인 — 서버가 살아 있는지, 지금 어떤 모델이 선택돼 있는지,
     어떤 모델들이 내려받아져 있는지 (/sdapi/v1/options, /sdapi/v1/sd-models)
  ② 글자로 그리기(txt2img)
  ③ 사진을 모래 그림으로 다시 그리기(img2img)

Draw Things 가 꺼져 있으면 조용히 실패하고, 앱은 자체 모래 변환 엔진으로 이어 간다.

중요한 원칙 두 가지( v1.1.0 ):
  · 샘플러를 앱이 마음대로 정하지 않는다. 'Draw Things 기본값'이면 payload 에
    sampler_name 을 넣지 않아 Draw Things 의 현재 설정과 부딪히지 않게 한다.
  · 작업 모델을 고른 경우에만 override_settings.sd_model_checkpoint 로 넘긴다.
    (Draw Things 는 앱에서 고른 모델과 API 로 넘긴 모델이 다르면 엉뚱한 결과나
     오류를 내기 때문에, 사용자가 고른 모델을 그대로 쓴다.)
"""
from __future__ import annotations

import base64
import io
import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from PIL import Image

DEFAULT_URL = "http://127.0.0.1:7860"
GUIDE = (
    "Draw Things → 오른쪽 위 ⚙(설정) → [HTTP API Server] 켜기 → 앱을 다시 열지 않아도 바로 연결됩니다.\n"
    "포트는 기본 7860 이고, 맥에서 처음 켜면 '방화벽 허용'을 물어볼 수 있습니다."
)

#: 샘플러를 앱이 정하지 않고 Draw Things 설정을 그대로 쓰게 하는 값들
AUTO_SAMPLER = ""
AUTO_SAMPLER_WORDS = {
    "", "auto", "default", "dtd", "기본", "기본값", "draw things 기본값", "draw things default",
}
SAMPLER_CHOICES = [
    "Draw Things 기본값",
    "DPM++ 2M Karras",
    "Euler a",
    "DDIM",
    "UniPC",
]

#: 해상도 프리셋 — 모델 계열에 맞춰 안전한 크기를 고른다.
SIZE_PRESETS: dict[str, dict] = {
    "auto": {"label": "자동 (모델에 맞춤)", "desc": "모델 이름을 보고 512 / 768 중 알맞은 쪽을 고릅니다"},
    "fast": {"label": "빠름 512px", "desc": "SD 1.5 계열에 안전 · 초안·빠른 확인용", "9:16": (512, 896), "16:9": (896, 512)},
    "standard": {"label": "표준 768px", "desc": "SDXL·Flux·Qwen 계열 권장 · 화질 우선", "9:16": (768, 1344), "16:9": (1344, 768)},
}
DEFAULT_SIZE_PRESET = "auto"

#: SD 1.5 계열로 보이는 모델 이름 조각 (512 기준이 안전하다)
_BIG_MODEL_HINTS = ("sdxl", "xl", "flux", "qwen", "z-image", "z image", "juggernaut xl")

_SD15_HINTS = (
    "sd 1.5", "sd1.5", "sd_1.5", "sd-1.5", "v1-5", "v1.5", "sd15",
    "dreamshaper", "realistic vision", "counterfeit", "epicrealism",
)


class DrawThingsError(RuntimeError):
    """Draw Things 와 이야기하다 생긴 문제. code 는 HTTP 상태 코드(있으면)."""

    def __init__(self, message: str, code: int | None = None, hint: str = "") -> None:
        super().__init__(message)
        self.code = code
        self.hint = hint

    def full(self) -> str:
        msg = str(self)
        if self.hint and self.hint not in msg:
            msg = f"{msg}\n\n{self.hint}"
        return msg


@dataclass
class ServerState:
    """연결 확인 결과 — 화면의 '작업 모델' 목록을 채우는 데 그대로 쓴다."""

    ok: bool = False
    message: str = ""
    current_model: str = ""
    models: list[str] = field(default_factory=list)
    options: dict = field(default_factory=dict)
    loras: list[str] = field(default_factory=list)
    samplers: list[str] = field(default_factory=list)
    error: str = ""

    def has_models(self) -> bool:
        return bool(self.models)


# ------------------------------------------------- 모델별 권장 스텝·CFG·해상도
@dataclass(frozen=True)
class ModelProfile:
    key: str
    label: str
    steps: int
    cfg: float
    preset: str
    note: str


#: 모델 이름에 들어 있는 낱말로 '시작값'을 고른다(정답이 아니라 안전한 출발점).
MODEL_PROFILES: list[tuple[tuple[str, ...], ModelProfile]] = [
    (("turbo", "schnell", "z-image", "z image", "lcm", "lightning", "hyper"),
     ModelProfile("turbo", "터보·schnell (빠른 모델)", 8, 1.5, "standard", "8~12스텝 · CFG 1~2")),
    (("qwen",), ModelProfile("qwen", "Qwen Image", 22, 4.0, "standard", "한글 글자에 강함 · 20~26스텝")),
    (("flux",), ModelProfile("flux", "FLUX", 20, 3.0, "standard", "20스텝 전후 · 표준 768px")),
    (("sdxl", "juggernaut", "realvis", "pony"),
     ModelProfile("sdxl", "SDXL 계열", 26, 6.0, "standard", "24~30스텝 · 표준 768px")),
]

DEFAULT_PROFILE = ModelProfile("default", "일반 모델", 24, 5.5, "auto", "24스텝 · CFG 5.5")


def model_profile(model: str) -> ModelProfile:
    """선택한 모델 이름으로 스텝·CFG·해상도 프리셋의 시작값을 고른다."""
    m = (model or "").lower()
    if looks_like_sd15(m):
        return ModelProfile("sd15", "SD 1.5 계열", 24, 7.0, "fast", "20~24스텝 · 빠름 512px")
    for words, prof in MODEL_PROFILES:
        if any(w in m for w in words):
            return prof
    return DEFAULT_PROFILE


# ------------------------------------------------------------------ 해상도·모델
def size_preset(key: str) -> dict:
    return SIZE_PRESETS.get(key or DEFAULT_SIZE_PRESET, SIZE_PRESETS[DEFAULT_SIZE_PRESET])


def size_preset_choices() -> list[str]:
    return [p["label"] for p in SIZE_PRESETS.values()]


def size_preset_key(label: str) -> str:
    for k, p in SIZE_PRESETS.items():
        if p["label"] == label:
            return k
    return DEFAULT_SIZE_PRESET


def looks_like_sd15(model: str) -> bool:
    """모델 이름으로 SD 1.5 계열(512 기준이 안전한 모델)인지 짐작한다."""
    m = (model or "").lower()
    if not m:
        return False
    # 큰 모델 이름이 먼저 걸러져야 한다 (Juggernaut XL, SDXL, FLUX, Qwen, Z-Image …)
    if any(big in m for big in _BIG_MODEL_HINTS):
        return False
    return any(h in m for h in _SD15_HINTS)


def suggest_preset(model: str) -> str:
    """모델 이름으로 해상도 프리셋을 고른다(SD 1.5 계열이면 512 기준)."""
    return "fast" if looks_like_sd15(model) else "standard"


def size_for(ratio: str, preset: str = DEFAULT_SIZE_PRESET, model: str = "") -> tuple[int, int]:
    """화면 비율(9:16 · 16:9) + 해상도 프리셋 → 생성 크기."""
    key = preset or DEFAULT_SIZE_PRESET
    if key == "auto":
        key = suggest_preset(model)
    p = SIZE_PRESETS.get(key, SIZE_PRESETS["standard"])
    return p.get(ratio) or p.get("9:16") or (768, 1344)


def normalize_sampler(sampler: str) -> str:
    """'Draw Things 기본값' 같은 값을 빈 문자열(보내지 않음)로 바꾼다."""
    s = (sampler or "").strip()
    if s.lower() in AUTO_SAMPLER_WORDS:
        return AUTO_SAMPLER
    return s


# ------------------------------------------------------------------ 이미지 변환
def _clean_b64(s: str) -> str:
    s = (s or "").strip()
    if s.startswith("data:") and "," in s[:200]:
        s = s.split(",", 1)[1]
    s = re.sub(r"\s+", "", s)
    pad = (-len(s)) % 4
    return s + ("=" * pad)


def _b64_to_image(s: str) -> Image.Image:
    raw = base64.b64decode(_clean_b64(s), validate=False)
    return Image.open(io.BytesIO(raw)).convert("RGB")


def _b64_to_image_from_file(s: str) -> Image.Image:
    """일부 서버는 '파일 이름'을 돌려주기도 한다 — 그때는 data URI/base64 로 한 번 더 시도."""
    return _b64_to_image(s)


def _image_to_b64(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _as_image_list(imgs) -> list:
    if imgs is None:
        return []
    if isinstance(imgs, (str, dict)):
        return [imgs]
    if isinstance(imgs, (list, tuple)):
        return list(imgs)
    return []


def _looks_b64(s: str) -> bool:
    s = s.strip()
    if not s:
        return False
    if s.startswith("data:"):
        return True
    if len(s) < 24 or any(ch.isspace() for ch in s[:24]):
        return False
    return re.fullmatch(r"[A-Za-z0-9+/=\r\n]+", s) is not None


def _pick_images(data) -> list[Image.Image]:
    """응답에서 그림을 최대한 집어낸다 (A1111 / Draw Things 응답 모양 차이를 흡수)."""
    if not isinstance(data, dict):
        return []
    out: list[Image.Image] = []
    for key in ("images", "data", "image", "result"):
        for it in _as_image_list(data.get(key)):
            try:
                if isinstance(it, str):
                    if _looks_b64(it):
                        out.append(_b64_to_image(it))
                elif isinstance(it, dict):
                    for k in ("b64", "base64", "image", "data"):
                        v = it.get(k)
                        if isinstance(v, str) and _looks_b64(v):
                            out.append(_b64_to_image(v))
                            break
            except Exception:
                continue
    return out


def _response_problem(data) -> str:
    """응답이 그림 대신 오류 설명을 담고 있으면 그 문장을 뽑아낸다."""
    if not isinstance(data, dict):
        return ""
    for key in ("error", "detail", "message", "info", "reason"):
        v = data.get(key)
        if isinstance(v, str) and v.strip():
            return v.strip()[:300]
        if isinstance(v, (list, tuple)) and v:
            return str(v)[:300]
    return ""


class DrawThingsClient:
    def __init__(self, base_url: str = DEFAULT_URL, timeout: float = 20.0) -> None:
        self.base_url = (base_url or DEFAULT_URL).rstrip("/")
        self.timeout = timeout
        self._last_options: dict = {}
        self._last_models: list[str] = []

    # ------------------------------------------------------------ HTTP
    def _request(self, path: str, payload: dict | None = None, timeout: float | None = None,
                 hint: str = "") -> dict:
        url = self.base_url + path
        data = None
        headers = {"Accept": "application/json"}
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers,
                                     method="POST" if payload is not None else "GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as r:
                body = r.read().decode("utf-8", "ignore")
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "ignore")[:300]
            raise DrawThingsError(
                f"Draw Things 가 HTTP {e.code} 로 답했습니다. 응답: {body.strip() or '(내용 없음)'}",
                code=e.code, hint=hint) from e
        except urllib.error.URLError as e:
            raise DrawThingsError(
                "Draw Things 에 연결하지 못했습니다. 앱이 켜져 있는지, 설정에서 HTTP API Server 가 켜져 있는지 확인해 주세요.",
                hint=hint) from e
        except TimeoutError as e:
            raise DrawThingsError(
                "Draw Things 가 제한 시간 안에 답하지 않았습니다(시간 초과). "
                "모델을 막 내려받는 중이거나 해상도·스텝이 너무 높으면 오래 걸릴 수 있습니다.",
                hint=hint) from e
        except DrawThingsError:
            raise
        except Exception as e:  # 그 밖의 통신 문제
            raise DrawThingsError(f"Draw Things 와 이야기하지 못했습니다: {e}", hint=hint) from e
        if not body.strip():
            return {}
        try:
            parsed = json.loads(body)
            return parsed if isinstance(parsed, dict) else {"data": parsed}
        except Exception:
            return {"_raw": body[:400]}

    # -------------------------------------------------------- 연결 확인
    def probe(self, timeout: float = 6.0) -> ServerState:
        """연결 여부 + 현재 모델 + 설치된 모델 목록을 한 번에 확인한다."""
        st = ServerState()
        errors: list[str] = []
        options: dict = {}
        models: list[str] = []
        try:
            options = self._request("/sdapi/v1/options", timeout=timeout)
            if isinstance(options, dict):
                st.options = options
                cur = options.get("sd_model_checkpoint") or options.get("model") or ""
                st.current_model = str(cur).strip() if isinstance(cur, str) else ""
                # Draw Things 는 'models' 항목에 이름표를 담아 주기도 한다
                extra = options.get("models")
                if isinstance(extra, list):
                    models += [str(x) for x in extra if isinstance(x, str) and x.strip()]
        except DrawThingsError as e:
            errors.append(str(e))
            options = {}
        try:
            raw = self._request("/sdapi/v1/sd-models", timeout=timeout)
            models += _parse_model_list(raw)
        except DrawThingsError as e:
            errors.append(str(e))
        # LoRA · 샘플러 목록 — 지원하지 않는 판이면 조용히 빈 목록으로 둔다
        try:
            st.loras = _parse_name_list(self._request("/sdapi/v1/loras", timeout=timeout))
        except DrawThingsError:
            st.loras = []
        try:
            st.samplers = _parse_name_list(self._request("/sdapi/v1/samplers", timeout=timeout))
        except DrawThingsError:
            st.samplers = []
        # 중복 제거(순서 유지)
        seen: set[str] = set()
        uniq = []
        for m in models:
            if m and m not in seen:
                seen.add(m)
                uniq.append(m)
        st.models = uniq
        self._last_options = options or {}
        self._last_models = uniq

        if options or uniq:
            st.ok = True
            bits = ["Draw Things 연결됨"]
            if st.current_model:
                bits.append(f"모델 {st.current_model}")
            elif uniq:
                bits.append("모델 선택 안 됨")
            if uniq:
                bits.append(f"설치된 모델 {len(uniq)}개")
            st.message = " · ".join(bits)
            return st

        # A1111 호환 경로가 없어도 Draw Things 자체 화면이 열리면 살아 있는 것
        for path in ("/", "/health"):
            try:
                self._request(path, timeout=min(3.0, timeout))
                st.ok = True
                st.message = ("Draw Things 화면은 열려 있는데 모델 목록을 읽지 못했습니다. "
                              "설정 → [HTTP API Server] 를 켜 주세요.")
                st.error = errors[0] if errors else ""
                return st
            except DrawThingsError:
                continue
        st.ok = False
        st.error = errors[0] if errors else ""
        st.message = st.error or "Draw Things 에 연결하지 못했습니다."
        return st

    def health(self, timeout: float = 6.0) -> tuple[bool, str]:
        """(연결됨?, 사람이 읽을 설명). 설명에는 지금 선택된 모델이 들어간다."""
        st = self.probe(timeout=timeout)
        return st.ok, st.message

    def models(self) -> list[str]:
        try:
            data = self._request("/sdapi/v1/sd-models", timeout=6.0)
            self._last_models = _parse_model_list(data)
            return self._last_models
        except Exception:
            return list(self._last_models)

    def current_model(self) -> str:
        try:
            data = self._request("/sdapi/v1/options", timeout=6.0)
            cur = data.get("sd_model_checkpoint") or data.get("model") or ""
            return str(cur).strip() if isinstance(cur, str) else ""
        except Exception:
            return ""

    # ------------------------------------------------------------ 생성
    def _generation_payload(self, base: dict, sampler: str, model: str) -> dict:
        payload = dict(base)
        name = normalize_sampler(sampler)
        if name:
            payload["sampler_name"] = name
        if (model or "").strip():
            payload["override_settings"] = {"sd_model_checkpoint": model.strip()}
            payload["override_settings_restore_afterwards"] = True
        return payload

    def _generate(self, path: str, alt: str, payload: dict, timeout: float, what: str) -> Image.Image:
        hint = (
            "확인할 것: ① Draw Things 에 모델이 내려받아져 있는지 ② 왼쪽 '작업 모델'에서 그 모델이 "
            "선택돼 있는지 ③ 해상도를 '빠름 512px'(SD 1.5 계열)로 낮추면 실패가 줄어듭니다 "
            "④ 샘플러는 'Draw Things 기본값'이 가장 안전합니다."
        )
        try:
            data = self._post_with_fallback(path, alt, payload, timeout, hint=hint)
        except DrawThingsError as e:
            raise DrawThingsError(str(e), code=e.code, hint=hint) from e
        imgs = _pick_images(data)
        if not imgs:
            problem = _response_problem(data)
            extra = f"\n응답 내용: {problem}" if problem else ""
            raw = data.get("_raw") if isinstance(data, dict) else ""
            if raw:
                extra += f"\n응답 내용: {str(raw)[:200]}"
            raise DrawThingsError(
                f"Draw Things 가 {what}을 돌려주지 않았습니다.{extra}",
                hint=hint)
        return imgs[0]

    def txt2img(self, prompt: str, negative_prompt: str = "", width: int = 768, height: int = 1152,
                steps: int = 24, cfg_scale: float = 5.5, seed: int = -1,
                sampler: str = AUTO_SAMPLER, model: str = "",
                timeout: float = 600.0) -> Image.Image:
        payload = self._generation_payload({
            "prompt": prompt,
            "negative_prompt": negative_prompt,
            "width": int(width), "height": int(height),
            "steps": int(steps), "cfg_scale": float(cfg_scale),
            "seed": int(seed), "batch_size": 1, "n_iter": 1,
            "save_images": False,
        }, sampler, model)
        return self._generate("/sdapi/v1/txt2img", "/txt2img", payload, timeout, "그림")

    def img2img(self, image: Image.Image, prompt: str, negative_prompt: str = "",
                width: int = 768, height: int = 1152, steps: int = 24, cfg_scale: float = 5.5,
                strength: float = 0.55, seed: int = -1,
                sampler: str = AUTO_SAMPLER, model: str = "",
                timeout: float = 900.0) -> Image.Image:
        payload = self._generation_payload({
            "init_images": [_image_to_b64(image)],
            "prompt": prompt,
            "negative_prompt": negative_prompt,
            "width": int(width), "height": int(height),
            "steps": int(steps), "cfg_scale": float(cfg_scale),
            "denoising_strength": float(strength),
            "seed": int(seed), "batch_size": 1, "n_iter": 1,
            "save_images": False,
        }, sampler, model)
        return self._generate("/sdapi/v1/img2img", "/img2img", payload, timeout, "사진 그림")

    def _post_with_fallback(self, path: str, alt: str, payload: dict, timeout: float,
                            hint: str = "") -> dict:
        try:
            return self._request(path, payload, timeout=timeout, hint=hint)
        except DrawThingsError as e:
            if e.code == 404:
                return self._request(alt, payload, timeout=timeout, hint=hint)
            raise


def _parse_name_list(data) -> list[str]:
    """loras · samplers 응답 → 이름 목록."""
    out: list[str] = []
    if isinstance(data, dict):
        for key in ("loras", "samplers", "models", "data"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
    if not isinstance(data, list):
        return out
    for it in data:
        if isinstance(it, str):
            if it.strip():
                out.append(it.strip())
        elif isinstance(it, dict):
            name = (it.get("name") or it.get("alias") or it.get("title")
                    or it.get("model_name") or "")
            if isinstance(name, str) and name.strip():
                out.append(name.strip())
    return out


def _parse_model_list(data) -> list[str]:
    """/sdapi/v1/sd-models 응답 → 모델 이름표 목록."""
    out: list[str] = []
    if isinstance(data, dict):
        for key in ("models", "data"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
    if not isinstance(data, list):
        return out
    for m in data:
        if isinstance(m, str):
            if m.strip():
                out.append(m.strip())
            continue
        if not isinstance(m, dict):
            continue
        name = (m.get("title") or m.get("model_name") or m.get("name")
                or m.get("filename") or m.get("file") or "")
        if isinstance(name, str) and name.strip():
            out.append(name.strip())
    return out
