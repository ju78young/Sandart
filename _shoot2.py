"""변환 직후 상태(진행 막대·긴 안내문) 화면 확인."""
import os, sys, time, tkinter as tk
from pathlib import Path
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE)); os.environ.setdefault("SANDART_HOME", str(BASE/"_home_shots"))
from PIL import ImageGrab
import sandart.ui as ui
from sandart.storyboard import Scene
class MB:
    showerror=staticmethod(lambda *a, **k: None)
    showinfo=staticmethod(lambda *a, **k: None)
    askyesno=staticmethod(lambda *a, **k: False)
ui.messagebox = MB
size = sys.argv[1] if len(sys.argv)>1 else "1440x900"
root = tk.Tk(); app = ui.App(root); root.geometry(size+"+0+0")
for _ in range(40): root.update(); time.sleep(0.03)
img = str(BASE/"_samples"/"sand1.png")
app.current_image = img; app.current_source = str(BASE/"_samples"/"portrait_test.jpg")
app.img_label.configure(text="원본: portrait_test.jpg  (1122×1402)")
app.make_bar.pack(fill="x", pady=(6,0)); app.make_bar.configure(value=100)
app.make_note.configure(text="자체 변환 완료 — 이제 [➕ 스토리보드에 장면으로 넣기] 를 누르세요.")
app._set_conn(False, "Draw Things 에 연결하지 못했습니다. 앱이 켜져 있는지, 설정에서 HTTP API Server 가 켜져 있는지 확인해 주세요.")
app.project.add(Scene(image=img, source=app.current_source, subtitle="아주 긴 자막을 넣었을 때 카드 안에서 어떻게 보이는지 확인하는 문장입니다 참 길죠"))
app.project.add(Scene(image=img, effect="blow", duration=2.5, subtitle=""))
app.selected=0; app.refresh_cards(); app.load_scene_preview(); app.mode_preview.set("outline"); app.draw_preview()
app.make_bar.configure(value=42)
for _ in range(30): root.update(); time.sleep(0.03)
x,y = root.winfo_rootx(), root.winfo_rooty(); w,h = root.winfo_width(), root.winfo_height()
def grab(tag):
    im = ImageGrab.grab(xdisplay=os.environ.get("DISPLAY"))
    p2 = BASE/"_shots"/f"{tag}_{size}.png"; im.crop((x,y,x+w,y+h)).save(p2); print("saved", p2)
grab("state")
t0=time.time()
while time.time()-t0 < 40 and app._outline_busy:
    root.update(); time.sleep(0.05)
for _ in range(20): root.update(); time.sleep(0.03)
print("note:", app.preview_note.cget("text"))
grab("state2")
root.destroy()
