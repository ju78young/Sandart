"""Draw Things 로컬 HTTP API 연동.

Draw Things 를 켜면 맥 안에서 `http://127.0.0.1:7860` 로 그림을 만들어 준다.
이 모듈은 ① 연결 확인 ② 글자로 그리기(txt2img) ③ 사진을 모래 그림으로 다시 그리기
(img2img) 세 가지만 담당한다. Draw Things 가 꺼져 있으면 조용히 실패하고,
앱은 자체 모래 변환 엔진으로 이어 간다.
"""
from __future__ import annotations

import base64
import io
import json
import urllib.error
import urllib.request

from PIL import Image

DEFAULT_URL = "http://127.0.0.1:7860"
GUIDE = (
    "Draw Things → 오른쪽 위 ⚙(설정) → [HTTP API Server] 켜기 → 앱을 다시 열지 않아도 바로 연결됩니다.\n"
    "포트는 기본 7860 이고, 맥에서 처음 켜면 '방화벽 허용'을 물어볼 수 있습니다."
)


class DrawThingsError(RuntimeError):
    pass


def _b64_to_image(s: str) -> Image.Image:
    if "," in s[:64] and s.strip().startswith("data:"):
        s = s.split(",", 1)[1]
    raw = base64.b64decode(s)
    return Image.open(io.BytesIO(raw)).convert("RGB")


def _image_to_b64(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _pick_images(data) -> list[Image.Image]:
    if not isinstance(data, dict):
        return []
    imgs = data.get("images") or data.get("data") or []
    out = []
    if isinstance(imgs, dict):
        imgs = [imgs]
    for it in imgs:
        try:
            if isinstance(it, str):
                out.append(_b64_to_image(it))
            elif isinstance(it, dict) and isinstance(it.get("b64"), str):
                out.append(_b64_to_image(it["b64"]))
        except Exception:
            continue
    return out


class DrawThingsClient:
    def __init__(self, base_url: str = DEFAULT_URL, timeout: float = 20.0) -> None:
        self.base_url = (base_url or DEFAULT_URL).rstrip("/")
        self.timeout = timeout

    # ------------------------------------------------------------ HTTP
    def _request(self, path: str, payload: dict | None = None, timeout: float | None = None) -> dict:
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
            raise DrawThingsError(f"Draw Things 가 {e.code} 로 답했습니다. {body}") from e
        except urllib.error.URLError as e:
            raise DrawThingsError(
                "Draw Things 에 연결하지 못했습니다. 앱이 켜져 있는지, 설정에서 HTTP API Server 가 켜져 있는지 확인해 주세요."
            ) from e
        except Exception as e:  # 시간 초과 등
            raise DrawThingsError(f"Draw Things 와 이야기하지 못했습니다: {e}") from e
        if not body.strip():
            return {}
        try:
            return json.loads(body)
        except Exception:
            return {"_raw": body[:400]}

    # -------------------------------------------------------- 연결 확인
    def health(self) -> tuple[bool, str]:
        """(연결됨?, 사람이 읽을 설명)."""
        try:
            self._request("/sdapi/v1/options", timeout=4.0)
            return True, "Draw Things 연결됨"
        except DrawThingsError as e:
            first = str(e)
        # A1111 호환 경로가 없어도 Draw Things 자체 화면이 열리면 살아 있는 것
        for path in ("/", "/health", "/sdapi/v1/sd-models"):
            try:
                self._request(path, timeout=3.0)
                return True, "Draw Things 연결됨"
            except DrawThingsError:
                continue
        return False, first

    def models(self) -> list[str]:
        try:
            data = self._request("/sdapi/v1/sd-models", timeout=6.0)
            return [str(m.get("title") or m.get("model_name") or "") for m in data if isinstance(m, dict)]
        except Exception:
            return []

    # ------------------------------------------------------------ 생성
    def txt2img(self, prompt: str, negative_prompt: str = "", width: int = 768, height: int = 1152,
                steps: int = 24, cfg_scale: float = 5.5, seed: int = -1,
                sampler: str = "DPM++ 2M Karras", timeout: float = 600.0) -> Image.Image:
        payload = {
            "prompt": prompt,
            "negative_prompt": negative_prompt,
            "width": int(width), "height": int(height),
            "steps": int(steps), "cfg_scale": float(cfg_scale),
            "seed": int(seed), "batch_size": 1, "n_iter": 1,
            "sampler_name": sampler,
            "save_images": False,
        }
        data = self._post_with_fallback("/sdapi/v1/txt2img", "/txt2img", payload, timeout)
        imgs = _pick_images(data)
        if not imgs:
            raise DrawThingsError("Draw Things 가 그림을 돌려주지 않았습니다. 모델이 준비됐는지 확인해 주세요.")
        return imgs[0]

    def img2img(self, image: Image.Image, prompt: str, negative_prompt: str = "",
                width: int = 768, height: int = 1152, steps: int = 24, cfg_scale: float = 5.5,
                strength: float = 0.55, seed: int = -1,
                sampler: str = "DPM++ 2M Karras", timeout: float = 900.0) -> Image.Image:
        payload = {
            "init_images": [_image_to_b64(image)],
            "prompt": prompt,
            "negative_prompt": negative_prompt,
            "width": int(width), "height": int(height),
            "steps": int(steps), "cfg_scale": float(cfg_scale),
            "denoising_strength": float(strength),
            "seed": int(seed), "batch_size": 1, "n_iter": 1,
            "sampler_name": sampler,
            "save_images": False,
        }
        data = self._post_with_fallback("/sdapi/v1/img2img", "/img2img", payload, timeout)
        imgs = _pick_images(data)
        if not imgs:
            raise DrawThingsError("Draw Things 가 그림을 돌려주지 않았습니다. 모델이 준비됐는지 확인해 주세요.")
        return imgs[0]

    def _post_with_fallback(self, path: str, alt: str, payload: dict, timeout: float) -> dict:
        try:
            return self._request(path, payload, timeout=timeout)
        except DrawThingsError as e:
            if " 404 " in f" {e} " or "404" in str(e)[:40]:
                return self._request(alt, payload, timeout=timeout)
            raise
