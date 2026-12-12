"""설명서용 화면 캡처 — 가짜 Draw Things 서버를 띄워 '연결된' 화면까지 찍는다.

    python3 tools/shots_for_manual.py [출력폴더]

기본 출력: /workspace/downloads/sandart-v110  (없으면 docs/스크린샷 모음)
Xvfb 가 있는 리눅스 검수 환경에서 돌린다. 맥에서는 그냥 실제 앱을 쓰면 된다.
"""
from __future__ import annotations

import base64
import io
import json
import os
import sys
import threading
import time
import tkinter as tk
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tkinter import ttk as _ttk

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/workspace/downloads/sandart-v110")
if not Path("/workspace").exists():
    OUT = ROOT / "docs" / "screens"
OUT.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("SANDART_HOME", str(ROOT / "_home_shots"))

from PIL import Image, ImageGrab  # noqa: E402

MODELS = ["Juggernaut XL (SDXL)", "Qwen Image (q8p)", "FLUX.1 [schnell] (8-bit)",
          "Z-Image Turbo (q8p)", "sd_v1.5_f16.ckpt"]
LORAS = ["ral-sand", "artsandtexture", "sanddrawing"]
SAMPLERS = ["DPM++ 2M Karras", "Euler a", "UniPC"]


def _png(size=(768, 1344)) -> str:
    buf = io.BytesIO()
    Image.new("RGB", size, (210, 150, 70)).save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _j(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p = self.path
        if p.startswith("/sdapi/v1/options"):
            self._j({"sd_model_checkpoint": MODELS[0]})
        elif p.startswith("/sdapi/v1/sd-models"):
            self._j([{"title": m} for m in MODELS])
        elif p.startswith("/sdapi/v1/loras"):
            self._j([{"name": n} for n in LORAS])
        elif p.startswith("/sdapi/v1/samplers"):
            self._j([{"name": n} for n in SAMPLERS])
        else:
            self._j({"ok": True})

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self._j({"images": [_png()]})


# 검수 환경은 컬러 이모지를 그리지 못해 네모로 보인다 — 캡처에서만 이모지를 뺀다
STRIP = set("🎨📖✍📷✨🔍🔄📋📂💾⬆☕🎬📁🎵🧩⬇🌐🎞🕯🌅🍂🌃👤🎙⚙❓")


def _clean(text: str) -> str:
    return "".join(ch for ch in text if ch not in STRIP)


def _patch(cls):
    orig = cls.__init__

    def init(self, *a, **k):
        if isinstance(k.get("text"), str):
            k["text"] = _clean(k["text"])
        orig(self, *a, **k)

    cls.__init__ = init


for _c in (tk.Label, tk.Button, _ttk.Label, _ttk.Button, _ttk.Checkbutton, _ttk.Radiobutton):
    _patch(_c)

import sandart.manual as manual  # noqa: E402
import sandart.templates as tpl  # noqa: E402
import sandart.ui as ui  # noqa: E402
from sandart.drawthings import DrawThingsClient  # noqa: E402


def main() -> int:
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}"

    root = tk.Tk()
    app = ui.App(root)
    app.settings.set("drawthings", "url", url)
    app.settings.save()
    app.client = DrawThingsClient(url)
    root.geometry("1440x900+0+0")

    def pump(sec: float = 0.5) -> None:
        t0 = time.time()
        while time.time() - t0 < sec:
            root.update()
            time.sleep(0.02)

    def grab(win, tag: str) -> None:
        pump(0.4)
        x, y = win.winfo_rootx(), win.winfo_rooty()
        w, h = win.winfo_width(), win.winfo_height()
        im = ImageGrab.grab(xdisplay=os.environ.get("DISPLAY")).crop((x, y, x + w, y + h))
        im.save(OUT / f"{tag}.png")
        print("saved", OUT / f"{tag}.png", im.size)

    pump(0.4)
    app.check_connection()
    pump(1.4)
    app.model_var.set(MODELS[0])
    app._on_model()
    pump(0.3)

    t = tpl.find("ybs-opening")
    app.project.scenes = list(tpl.build_scenes(t))
    app.selected = 0
    app.refresh_cards()
    app.load_scene_preview()
    app.update_totals()
    app.draw_preview()
    app.make_note.configure(text="Draw Things 로 만들었습니다 — [➕ 스토리보드에 장면으로 넣기] 를 누르세요.")
    pump(0.8)
    grab(root, "01_메인화면")

    m = manual.show_manual(root, family=app.family)
    pump(0.8)
    grab(m, "02_사용설명서_DrawThings준비")
    nb = next((c for c in m.winfo_children() if c.winfo_class() == "TNotebook"), None)
    if nb is not None:
        nb.select(4)
        grab(m, "03_사용설명서_I2V")
        nb.select(5)
        grab(m, "04_사용설명서_점검표")
    m.destroy()
    pump(0.3)

    d = ui.MakeFromTextDialog(app, root)
    pump(0.5)
    d._select_category(6)
    pump(0.2)
    d._choose(ui.pr.CATEGORIES[6].ideas[0])
    grab(d.win, "05_글로만들기_추천프롬프트")
    d.close()
    pump(0.2)

    td = ui.TemplateDialog(app, root)
    grab(td.win, "06_템플릿선택")
    td.close()
    pump(0.2)

    ld = ui.LoraDialog(app, root)
    grab(ld.win, "07_추천LoRA")
    ld.close()
    pump(0.2)

    root.geometry("1280x820+0+0")
    pump(0.7)
    grab(root, "08_메인화면_1280")

    root.destroy()
    srv.shutdown()
    print("DONE —", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
