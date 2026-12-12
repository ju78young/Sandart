"""추천 LoRA 카탈로그·내려받기 검사 (진짜 서버 없이 흉내 서버)."""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from sandart import loras, prompts

PAYLOAD = b"0" * (200 * 1024)


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if "missing" in self.path:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(PAYLOAD)))
        self.send_header("Content-Type", "application/octet-stream")
        self.end_headers()
        self.wfile.write(PAYLOAD)


@pytest.fixture(scope="module")
def server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def test_catalog_has_three_sand_loras() -> None:
    items = loras.catalog()
    assert len(items) == 3
    names = [i.name for i in items]
    assert "Sand Style SDXL" in names
    assert any("Sanddrawing" in n for n in names)
    assert any("Sand Art Texture" in n for n in names)
    for it in items:
        assert it.base.startswith("SDXL")
        assert it.trigger in prompts.LORA_TRIGGER_WORDS
        assert it.weight and it.use
        assert it.page_url.startswith("https://")
    assert loras.catalog()[0].can_download          # 허깅페이스만 직접 주소
    assert not loras.catalog()[1].can_download     # Civitai 는 페이지 Import


def test_find_by_key_name_and_trigger() -> None:
    assert loras.find("sand-style-sdxl").trigger == "ral-sand"
    assert loras.find("ral-sand").key == "sand-style-sdxl"
    assert loras.find("Sand Art Texture").key == "sand-art-texture"
    assert loras.find("없는 것") is None
    assert loras.trigger_words() == [i.trigger for i in loras.catalog()]


def test_filename_and_guides() -> None:
    info = loras.catalog()[0]
    assert loras.filename_for(info).endswith(".safetensors")
    guide = loras.import_guide("/tmp/a.safetensors")
    assert "Import LoRA" in guide and "/tmp/a.safetensors" in guide
    assert info.trigger in loras.load_guide(info)


def test_download_with_progress(server, tmp_path: Path) -> None:
    info = loras.LoraInfo(key="t", name="T", repo="r", base="SDXL", trigger="ral-sand",
                          weight="0.8", use="u", page_url="https://example.com",
                          direct_url=f"{server}/ral-sand-sdxl.safetensors?download=true")
    seen: list[tuple[int, int]] = []
    path = loras.download(info, tmp_path, progress=lambda got, total: seen.append((got, total)))
    assert path.exists() and path.stat().st_size == len(PAYLOAD)
    assert path.name == "ral-sand-sdxl.safetensors"
    assert seen and seen[-1][0] == len(PAYLOAD) and seen[-1][1] == len(PAYLOAD)
    assert not list(tmp_path.glob("*.part"))          # 임시 파일이 남지 않는다


def test_download_errors(server, tmp_path: Path) -> None:
    no_direct = loras.catalog()[1]
    with pytest.raises(loras.LoraDownloadError) as e:
        loras.download(no_direct, tmp_path)
    assert "직접 내려받기 주소가 없습니다" in str(e.value)

    bad = loras.LoraInfo(key="b", name="B", repo="r", base="SDXL", trigger="x", weight="0.8",
                         use="u", page_url="https://example.com",
                         direct_url=f"{server}/missing.safetensors")
    with pytest.raises(loras.LoraDownloadError) as e2:
        loras.download(bad, tmp_path)
    assert "404" in str(e2.value)
