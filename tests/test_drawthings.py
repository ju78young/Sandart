"""Draw Things 연동 검사 — 진짜 서버 없이 흉내 서버로 확인한다."""
from __future__ import annotations

import base64
import io
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from PIL import Image

from sandart.drawthings import DrawThingsClient, DrawThingsError, GUIDE


def _png_b64(color=(200, 120, 40), size=(32, 48)) -> str:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


class _Handler(BaseHTTPRequestHandler):
    seen: list[dict] = []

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
        if self.path.startswith("/sdapi/v1/options"):
            self._json({"sd_model_checkpoint": "fake"})
        else:
            self._json({"status": "ok"})

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        payload = json.loads(self.rfile.read(n) or b"{}")
        _Handler.seen.append({"path": self.path, "payload": payload})
        if "img2img" in self.path:
            self._json({"images": [_png_b64((90, 60, 20))]})
        else:
            self._json({"images": [_png_b64()]})


@pytest.fixture(scope="module")
def server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def test_guide_mentions_http_api():
    assert "HTTP API Server" in GUIDE


def test_health_ok(server):
    ok, msg = DrawThingsClient(server).health()
    assert ok, msg
    assert "연결" in msg


def test_health_fails_when_offline():
    ok, msg = DrawThingsClient("http://127.0.0.1:1", timeout=1.0).health()
    assert not ok
    assert "연결" in msg or "켜져" in msg


def test_txt2img_returns_image(server):
    _Handler.seen.clear()
    img = DrawThingsClient(server).txt2img("sand art portrait", "text", width=384, height=576,
                                           steps=8, cfg_scale=5.0, seed=1)
    assert isinstance(img, Image.Image)
    assert img.size == (32, 48)
    sent = _Handler.seen[-1]
    assert "txt2img" in sent["path"]
    assert sent["payload"]["prompt"] == "sand art portrait"
    assert sent["payload"]["width"] == 384 and sent["payload"]["height"] == 576


def test_img2img_sends_photo(server):
    _Handler.seen.clear()
    photo = Image.new("RGB", (24, 24), (10, 200, 10))
    img = DrawThingsClient(server).img2img(photo, "sand art", strength=0.6, width=384, height=576)
    assert img.size == (32, 48)
    sent = _Handler.seen[-1]
    assert "img2img" in sent["path"]
    assert abs(float(sent["payload"]["denoising_strength"]) - 0.6) < 1e-6
    assert sent["payload"]["init_images"][0]


def test_error_message_is_korean():
    c = DrawThingsClient("http://127.0.0.1:1", timeout=1.0)
    with pytest.raises(DrawThingsError) as e:
        c.txt2img("x", timeout=1.0)
    assert "Draw Things" in str(e.value)
