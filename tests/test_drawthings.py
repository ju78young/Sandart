"""Draw Things 연동 검사 — 진짜 서버 없이 흉내 서버로 확인한다.

v1.1.0 에서 늘어난 것: /sdapi/v1/options·sd-models·loras·samplers 조회,
작업 모델 override_settings, 샘플러 생략, 모델별 해상도 프리셋, 오류 안내 강화.
"""
from __future__ import annotations

import base64
import io
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from PIL import Image

from sandart import drawthings as dt
from sandart.drawthings import (DrawThingsClient, DrawThingsError, GUIDE, ServerState,
                                model_profile, normalize_sampler, size_for, size_preset_key)

MODELS = ["Juggernaut XL (SDXL)", "sd_v1.5_f16.ckpt"]


def _png_b64(color=(200, 120, 40), size=(32, 48)) -> str:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


class _Handler(BaseHTTPRequestHandler):
    seen: list[dict] = []
    fail_code = 0
    empty_images = False
    models_supported = True
    loras_supported = True
    samplers_supported = True

    def log_message(self, *a):  # 조용히
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p = self.path
        if p.startswith("/sdapi/v1/options"):
            self._json({"sd_model_checkpoint": MODELS[0], "steps": 26})
        elif p.startswith("/sdapi/v1/sd-models"):
            if not _Handler.models_supported:
                self._json({"detail": "not found"}, 404)
                return
            self._json([{"title": m, "model_name": m} for m in MODELS])
        elif p.startswith("/sdapi/v1/loras"):
            if not _Handler.loras_supported:
                self._json({"detail": "not found"}, 404)
                return
            self._json([{"name": "ral-sand", "alias": "ral-sand"},
                        {"name": "artsandtexture"}])
        elif p.startswith("/sdapi/v1/samplers"):
            if not _Handler.samplers_supported:
                self._json({"detail": "not found"}, 404)
                return
            self._json([{"name": "Euler a"}, {"name": "DPM++ 2M Karras"}])
        else:
            self._json({"status": "ok"})

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        payload = json.loads(self.rfile.read(n) or b"{}")
        _Handler.seen.append({"path": self.path, "payload": payload})
        if _Handler.fail_code:
            self._json({"error": "model not loaded", "detail": "no model"}, _Handler.fail_code)
            return
        if _Handler.empty_images:
            self._json({"images": []})
            return
        self._json({"images": [_png_b64((90, 60, 20))]})


@pytest.fixture(scope="module")
def server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


@pytest.fixture(autouse=True)
def _reset():
    _Handler.seen.clear()
    _Handler.fail_code = 0
    _Handler.empty_images = False
    _Handler.models_supported = True
    _Handler.loras_supported = True
    _Handler.samplers_supported = True
    yield


def test_guide_mentions_http_api():
    assert "HTTP API Server" in GUIDE


def test_health_ok_reports_model(server):
    ok, msg = DrawThingsClient(server).health()
    assert ok, msg
    assert "연결" in msg
    assert MODELS[0] in msg            # 연결됨 + 지금 선택된 모델


def test_probe_reads_models_loras_samplers(server):
    st = DrawThingsClient(server).probe()
    assert isinstance(st, ServerState) and st.ok
    assert st.current_model == MODELS[0]
    assert st.models == MODELS
    assert "ral-sand" in st.loras
    assert "Euler a" in st.samplers


def test_probe_survives_missing_extras(server):
    _Handler.loras_supported = False
    _Handler.samplers_supported = False
    st = DrawThingsClient(server).probe()
    assert st.ok
    assert st.loras == [] and st.samplers == []
    assert st.models == MODELS


def test_probe_without_models_endpoint_still_connected(server):
    """sd-models 가 없어도 options 가 답하면 연결로 본다(모델 목록만 비어 있음)."""
    _Handler.models_supported = False
    st = DrawThingsClient(server).probe()
    assert st.ok
    assert st.models == []
    assert st.current_model == MODELS[0]


def test_health_fails_when_offline():
    ok, msg = DrawThingsClient("http://127.0.0.1:1", timeout=1.0).health()
    assert not ok
    assert "연결" in msg or "켜져" in msg


def test_txt2img_returns_image(server):
    img = DrawThingsClient(server).txt2img("sand art portrait", "text", width=384, height=576,
                                           steps=8, cfg_scale=5.0, seed=1)
    assert isinstance(img, Image.Image)
    assert img.size == (32, 48)
    sent = _Handler.seen[-1]
    assert "txt2img" in sent["path"]
    assert sent["payload"]["prompt"] == "sand art portrait"
    assert sent["payload"]["width"] == 384 and sent["payload"]["height"] == 576


def test_sampler_is_left_to_draw_things_by_default(server):
    DrawThingsClient(server).txt2img("x")
    payload = _Handler.seen[-1]["payload"]
    assert "sampler_name" not in payload        # Draw Things 현재 설정을 건드리지 않는다


def test_sampler_is_sent_when_chosen(server):
    DrawThingsClient(server).txt2img("x", sampler="Euler a")
    assert _Handler.seen[-1]["payload"]["sampler_name"] == "Euler a"
    DrawThingsClient(server).txt2img("x", sampler="Draw Things 기본값")
    assert "sampler_name" not in _Handler.seen[-1]["payload"]


def test_model_overrides_only_when_given(server):
    DrawThingsClient(server).txt2img("x", model="Juggernaut XL (SDXL)")
    payload = _Handler.seen[-1]["payload"]
    assert payload["override_settings"] == {"sd_model_checkpoint": "Juggernaut XL (SDXL)"}
    DrawThingsClient(server).txt2img("x", model="")
    assert "override_settings" not in _Handler.seen[-1]["payload"]


def test_img2img_sends_photo(server):
    photo = Image.new("RGB", (24, 24), (10, 200, 10))
    img = DrawThingsClient(server).img2img(photo, "sand art", strength=0.6, width=384, height=576)
    assert img.size == (32, 48)
    sent = _Handler.seen[-1]
    assert "img2img" in sent["path"]
    assert abs(float(sent["payload"]["denoising_strength"]) - 0.6) < 1e-6
    assert sent["payload"]["init_images"][0]


def test_http_error_includes_code_and_hint(server):
    _Handler.fail_code = 500
    with pytest.raises(DrawThingsError) as e:
        DrawThingsClient(server).txt2img("x")
    msg = e.value.full()
    assert "500" in msg
    assert "model not loaded" in msg          # 응답 내용을 사용자에게 보여 준다
    assert "작업 모델" in msg                 # 해결 힌트
    assert e.value.code == 500


def test_empty_images_error_mentions_model(server):
    _Handler.empty_images = True
    with pytest.raises(DrawThingsError) as e:
        DrawThingsClient(server).txt2img("x")
    assert "돌려주지 않았습니다" in str(e.value)
    assert "모델" in e.value.full()


def test_error_message_is_korean():
    c = DrawThingsClient("http://127.0.0.1:1", timeout=1.0)
    with pytest.raises(DrawThingsError) as e:
        c.txt2img("x", timeout=1.0)
    assert "Draw Things" in str(e.value)


# ------------------------------------------------------------------ 프리셋·설정
def test_size_presets() -> None:
    assert size_for("9:16", "fast") == (512, 896)
    assert size_for("16:9", "fast") == (896, 512)
    assert size_for("9:16", "standard") == (768, 1344)
    assert size_for("16:9", "standard") == (1344, 768)
    # 자동 — SD 1.5 는 512 기준, SDXL·Flux 는 768 기준
    assert size_for("9:16", "auto", "sd_v1.5_f16.ckpt") == (512, 896)
    assert size_for("9:16", "auto", "Juggernaut XL (SDXL)") == (768, 1344)
    assert size_preset_key("표준 768px") == "standard"
    assert size_preset_key("이상한값") == dt.DEFAULT_SIZE_PRESET


def test_model_profiles() -> None:
    assert model_profile("Z-Image Turbo (q8p)").preset == "standard"
    assert model_profile("Z-Image Turbo (q8p)").steps <= 12
    assert model_profile("FLUX.1 [schnell] (8-bit)").cfg <= 2.0
    assert model_profile("Qwen Image (q8p)").preset == "standard"
    assert model_profile("Juggernaut XL (SDXL)").preset == "standard"
    sd15 = model_profile("sd_v1.5_f16.ckpt")
    assert sd15.preset == "fast" and sd15.steps >= 20
    assert model_profile("").key == "default"


def test_normalize_sampler() -> None:
    assert normalize_sampler("Draw Things 기본값") == ""
    assert normalize_sampler("") == ""
    assert normalize_sampler("Euler a") == "Euler a"


def test_pick_images_handles_dict_and_data_uri() -> None:
    raw = _png_b64()
    assert dt._pick_images({"images": [raw]})
    assert dt._pick_images({"images": [{"b64": f"data:image/png;base64,{raw}"}]})
    assert dt._pick_images({"data": [raw]})
    assert dt._pick_images({"images": []}) == []
