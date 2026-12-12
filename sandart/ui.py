"""샌드아트 스튜디오 화면(Tkinter).

세 칸으로 나눠 초보자도 순서대로 따라 하게 했다.
  왼쪽  : Draw Things 연결 · 사진을 모래 그림으로 바꾸기
  가운데: 장면 스토리보드(썸네일·효과·자막·길이·순서)
  오른쪽: 고른 장면 미리보기 · 비율/음악/출력 설정 · 영상 만들기
"""
from __future__ import annotations

import os
import queue
import sys
import threading
import time
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, font as tkfont, messagebox, simpledialog, ttk

from PIL import Image, ImageTk

from . import APP_NAME, DONATE_URL, REPO, __version__
from . import config
from . import sandengine as se
from .drawthings import GUIDE, DrawThingsClient, DrawThingsError
from .render import RenderError, render_project
from .reveal import EFFECTS
from .storyboard import DEFAULT_RATIO, RATIOS, Project, Scene
from .subtitles import render_caption

# ------------------------------------------------------------------ 색·모양
BG = "#15110c"
PANEL = "#201911"
CARD = "#2a2117"
CARD_SEL = "#40301c"
FIELD = "#100d09"
FG = "#f6ead6"
MUTED = "#bda98b"
ACCENT = "#e6a851"
ACCENT_DK = "#c07f34"
OK = "#84ce93"
BAD = "#e2755c"
LINE = "#3a2d1f"

IMAGE_TYPES = [("그림 파일", "*.jpg *.jpeg *.png *.webp *.bmp *.heic *.tif *.tiff"), ("모든 파일", "*.*")]
VIDEO_TYPES = [("동영상", "*.mp4 *.mov *.m4v *.webm"), ("모든 파일", "*.*")]
AUDIO_TYPES = [("음악", "*.mp3 *.m4a *.aac *.wav *.flac *.ogg"), ("모든 파일", "*.*")]


def pick_family(root: tk.Misc) -> str:
    try:
        fams = set(tkfont.families(root))
    except Exception:
        fams = set()
    for name in ("Apple SD Gothic Neo", "AppleGothic", "Noto Sans CJK KR", "Noto Sans KR",
                 "Malgun Gothic", "NanumGothic", "Helvetica Neue", "Helvetica", "DejaVu Sans"):
        if name in fams:
            return name
    return "TkDefaultFont"


class ScrollFrame(ttk.Frame):
    """세로로 스크롤되는 칸(내용이 길어도 잘리지 않게)."""

    def __init__(self, master, bg: str = PANEL, **kw):
        super().__init__(master, **kw)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.vs = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = ttk.Frame(self.canvas)
        self.canvas.configure(yscrollcommand=self.vs.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.vs.pack(side="right", fill="y")
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._on_inner)
        self.canvas.bind("<Configure>", self._on_canvas)
        for w in (self.canvas, self.inner):
            w.bind("<Enter>", lambda e: self._bind_wheel(True))
            w.bind("<Leave>", lambda e: self._bind_wheel(False))

    def _on_inner(self, _e=None) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas(self, e) -> None:
        self.canvas.itemconfigure(self._win, width=e.width)

    def _bind_wheel(self, on: bool) -> None:
        if on:
            self.canvas.bind_all("<MouseWheel>", self._wheel)
            self.canvas.bind_all("<Button-4>", self._wheel)
            self.canvas.bind_all("<Button-5>", self._wheel)
        else:
            self.canvas.unbind_all("<MouseWheel>")
            self.canvas.unbind_all("<Button-4>")
            self.canvas.unbind_all("<Button-5>")

    def _wheel(self, e) -> None:
        delta = 0
        if getattr(e, "num", None) == 4:
            delta = -1
        elif getattr(e, "num", None) == 5:
            delta = 1
        elif getattr(e, "delta", 0):
            delta = -1 if e.delta > 0 else 1
        self.canvas.yview_scroll(delta * 2, "units")

    def to_top(self) -> None:
        self.canvas.yview_moveto(0.0)


class App:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.settings = config.Settings()
        config.ensure_base_dir()
        self.family = pick_family(root)
        self.font_path = config.find_korean_font()
        self.client = DrawThingsClient(self.settings.get("drawthings", "url") or "http://127.0.0.1:7860")
        self.queue: queue.Queue = queue.Queue()
        self.project = Project(
            title=self.settings.get("project", "filename") or "샌드아트",
            ratio=self.settings.get("project", "ratio") or DEFAULT_RATIO,
            fps=self.settings.get_int("project", "fps", 30) or 30,
            bgm=self.settings.get("project", "bgm") or "",
            fade_in=self.settings.get_float("project", "fade_in", 2.0),
            fade_out=self.settings.get_float("project", "fade_out", 3.0),
            bgm_volume=self.settings.get_float("project", "bgm_volume", 1.0),
        )
        self.selected = -1
        self.current_image: str = ""
        self.current_source: str = ""
        self.preview_mode = "final"
        self._preview_cache: dict[str, Image.Image] = {}
        self._thumbs: dict[str, ImageTk.PhotoImage] = {}
        self._cards: list[dict] = []
        self.busy = False
        self.connected = False
        self._outline_busy = False

        root.title(f"{APP_NAME} v{__version__}")
        root.configure(bg=BG)
        w, h = self._start_size()
        root.geometry(f"{w}x{h}")
        root.minsize(1240, 780)

        self._style()
        self._header()
        self._statusbar()
        self._body()
        self.refresh_cards()
        self.update_totals()
        self._set_conn(False, "아직 확인 안 함")
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.bind("<Command-o>" if sys.platform == "darwin" else "<Control-o>", lambda e: self.open_project())
        root.bind("<Command-s>" if sys.platform == "darwin" else "<Control-s>", lambda e: self.save_project())
        root.after(150, self._poll)
        self._update_ffmpeg_label()

    # ------------------------------------------------------------- 기본
    def _start_size(self) -> tuple[int, int]:
        try:
            ws = str(self.settings.get("general", "window", "1440x900"))
            w, h = (int(v) for v in ws.lower().split("x"))
            if w < 1240 or h < 780:
                raise ValueError
            return w, h
        except Exception:
            return 1440, 900

    def _f(self, size: int = 12, bold: bool = False) -> tuple:
        return (self.family, size, "bold") if bold else (self.family, size)

    def _style(self) -> None:
        st = ttk.Style(self.root)
        try:
            st.theme_use("clam")
        except Exception:
            pass
        st.configure(".", font=self._f(12), background=BG, foreground=FG)
        st.configure("TFrame", background=BG)
        st.configure("Panel.TFrame", background=PANEL)
        st.configure("Card.TFrame", background=CARD)
        st.configure("TLabel", background=BG, foreground=FG, font=self._f(12))
        st.configure("Panel.TLabel", background=PANEL, foreground=FG)
        st.configure("Card.TLabel", background=CARD, foreground=FG)
        st.configure("Muted.TLabel", background=PANEL, foreground=MUTED, font=self._f(10))
        st.configure("Empty.TLabel", background=BG, foreground=MUTED, font=self._f(12))
        st.configure("CardMuted.TLabel", background=CARD, foreground=MUTED, font=self._f(10))
        st.configure("H1.TLabel", background=BG, foreground=FG, font=self._f(18, True))
        st.configure("H2.TLabel", background=PANEL, foreground=ACCENT, font=self._f(13, True))
        st.configure("CardH2.TLabel", background=CARD, foreground=ACCENT, font=self._f(12, True))
        st.configure("Badge.TLabel", background=PANEL, foreground=MUTED, font=self._f(11, True))
        st.configure("TButton", font=self._f(12), background=CARD, foreground=FG,
                     bordercolor=LINE, focuscolor=ACCENT, padding=(10, 6), relief="flat")
        st.map("TButton",
               background=[("active", CARD_SEL), ("pressed", ACCENT_DK), ("disabled", PANEL)],
               foreground=[("disabled", MUTED)])
        st.configure("Accent.TButton", background=ACCENT, foreground="#1b1206",
                     font=self._f(13, True), padding=(12, 9))
        st.map("Accent.TButton", background=[("active", "#f0b767"), ("pressed", ACCENT_DK)],
               foreground=[("disabled", "#6a5636")])
        st.configure("Big.TButton", background=ACCENT, foreground="#1b1206",
                     font=self._f(14, True), padding=(12, 12))
        st.map("Big.TButton", background=[("active", "#f0b767"), ("pressed", ACCENT_DK)],
               foreground=[("disabled", "#6a5636")])
        st.configure("Small.TButton", font=self._f(10), padding=(6, 4), background=CARD, foreground=FG)
        st.map("Small.TButton", background=[("active", CARD_SEL)])
        st.configure("TRadiobutton", background=PANEL, foreground=FG, font=self._f(11),
                     indicatorcolor=FIELD, focuscolor=PANEL)
        st.map("TRadiobutton", background=[("active", PANEL)],
               foreground=[("disabled", MUTED)], indicatorcolor=[("selected", ACCENT)])
        st.configure("TCheckbutton", background=PANEL, foreground=FG, font=self._f(11),
                     indicatorcolor=FIELD, focuscolor=PANEL)
        st.map("TCheckbutton", background=[("active", PANEL)], indicatorcolor=[("selected", ACCENT)])
        st.configure("TEntry", fieldbackground=FIELD, foreground=FG, insertcolor=FG,
                     bordercolor=LINE, lightcolor=LINE, darkcolor=LINE, padding=4)
        st.map("TEntry", fieldbackground=[("focus", "#1a140d")])
        st.configure("TCombobox", fieldbackground=FIELD, background=CARD, foreground=FG,
                     arrowcolor=ACCENT, bordercolor=LINE, padding=3, arrowsize=15)
        st.map("TCombobox", fieldbackground=[("readonly", FIELD)], foreground=[("readonly", FG)],
               selectbackground=[("readonly", FIELD)], selectforeground=[("readonly", FG)])
        st.configure("TSpinbox", fieldbackground=FIELD, foreground=FG, arrowcolor=ACCENT,
                     bordercolor=LINE, padding=(4, 3), arrowsize=15)
        st.configure("TProgressbar", background=ACCENT, troughcolor=FIELD, bordercolor=LINE,
                     lightcolor=ACCENT, darkcolor=ACCENT, thickness=12)
        for name in ("TScrollbar", "Vertical.TScrollbar", "Horizontal.TScrollbar"):
            st.configure(name, background=CARD, troughcolor=PANEL, arrowcolor=MUTED,
                         bordercolor=PANEL, lightcolor=CARD, darkcolor=CARD, width=12)
            st.map(name, background=[("active", ACCENT_DK)])
        st.configure("TSeparator", background=LINE)
        st.configure("TPanedwindow", background=BG)
        self.root.option_add("*TCombobox*Listbox.background", FIELD)
        self.root.option_add("*TCombobox*Listbox.foreground", FG)
        self.root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
        self.root.option_add("*TCombobox*Listbox.selectForeground", "#1b1206")
        self.root.option_add("*TCombobox*Listbox.font", self._f(11))

    # ------------------------------------------------------------ 헤더
    def _header(self) -> None:
        bar = ttk.Frame(self.root)
        bar.pack(side="top", fill="x", padx=14, pady=(12, 6))
        left = ttk.Frame(bar)
        left.pack(side="left")
        ttk.Label(left, text="🎨", font=self._f(20)).pack(side="left", padx=(0, 6))
        ttk.Label(left, text="샌드아트 스튜디오", style="H1.TLabel").pack(side="left")
        ttk.Label(left, text=f"  v{__version__}", style="Muted.TLabel").pack(side="left", padx=(4, 0))

        right = ttk.Frame(bar)
        right.pack(side="right")
        ttk.Button(right, text="☕ 후원하기", style="Small.TButton",
                   command=lambda: webbrowser.open(DONATE_URL)).pack(side="left", padx=3)
        ttk.Button(right, text="❓ Draw Things 설정법", style="Small.TButton",
                   command=self.show_guide).pack(side="left", padx=3)
        ttk.Button(right, text="⬆ 업데이트 확인", style="Small.TButton",
                   command=self.check_update).pack(side="left", padx=3)
        ttk.Separator(self.root, orient="horizontal").pack(fill="x", padx=14, pady=(4, 6))

    # ------------------------------------------------------------ 본문
    def _body(self) -> None:
        pw = ttk.Panedwindow(self.root, orient="horizontal")
        pw.pack(fill="both", expand=True, padx=12, pady=(0, 6))
        left = ttk.Frame(pw, style="Panel.TFrame", width=336)
        mid = ttk.Frame(pw)
        right = ttk.Frame(pw, style="Panel.TFrame", width=352)
        pw.add(left, weight=0)
        pw.add(mid, weight=1)
        pw.add(right, weight=0)
        self._left(left)
        self._middle(mid)
        self._right(right)

    # ------------------------------------------------------- 왼쪽 패널
    def _card(self, parent, title: str, sub: str = "") -> ttk.Frame:
        outer = ttk.Frame(parent, style="Card.TFrame")
        outer.pack(fill="x", padx=10, pady=4)
        inner = ttk.Frame(outer, style="Card.TFrame")
        inner.pack(fill="both", expand=True, padx=12, pady=8)
        ttk.Label(inner, text=title, style="CardH2.TLabel").pack(anchor="w")
        if sub:
            ttk.Label(inner, text=sub, style="CardMuted.TLabel", wraplength=278,
                      justify="left").pack(anchor="w", pady=(2, 6))
        return inner

    def _left(self, parent: ttk.Frame) -> None:
        head = ttk.Frame(parent, style="Panel.TFrame")
        head.pack(fill="x", padx=12, pady=(10, 0))
        ttk.Label(head, text="그림 준비", style="H2.TLabel").pack(anchor="w")
        foot = ttk.Frame(parent, style="Panel.TFrame")
        foot.pack(side="bottom", fill="x", padx=12, pady=(6, 10))
        ttk.Button(foot, text="➕ 스토리보드에 장면으로 넣기", style="Accent.TButton",
                   command=self.add_current_scene).pack(fill="x")
        sf = ScrollFrame(parent, bg=PANEL)
        sf.pack(fill="both", expand=True)
        self.left_scroll = sf

        # 1 ── Draw Things 연결
        c1 = self._card(sf.inner, "1 · Draw Things 연결",
                        "AI로 다시 그리려면 켜 주세요. (꺼져 있어도 자체 변환 가능)")
        row = ttk.Frame(c1, style="Card.TFrame")
        row.pack(fill="x")
        self.conn_badge = ttk.Label(row, text="●  확인 안 함", style="Badge.TLabel")
        self.conn_badge.pack(side="left")
        ttk.Button(row, text="🔍 연결 확인", style="Small.TButton",
                   command=self.check_connection).pack(side="right")
        self.conn_note = ttk.Label(c1, text="", style="CardMuted.TLabel", wraplength=272, justify="left")
        self.conn_note.pack(anchor="w", pady=(6, 0))

        # 2 ── 사진 → 모래 그림
        c2 = self._card(sf.inner, "2 · 사진 → 모래 그림", "사진을 윤곽선부터 드러나는 모래 그림으로 바꿉니다.")
        rowb = ttk.Frame(c2, style="Card.TFrame")
        rowb.pack(fill="x")
        ttk.Button(rowb, text="📷 사진 열기", style="TButton", command=self.open_image).pack(
            side="left", fill="x", expand=True)
        ttk.Button(rowb, text="✍ 글로 만들기", style="TButton", command=self.make_from_text).pack(
            side="left", padx=(6, 0))
        self.img_label = ttk.Label(c2, text="아직 고른 사진이 없습니다", style="CardMuted.TLabel",
                                   wraplength=272, justify="left")
        self.img_label.pack(anchor="w", pady=(6, 8))

        prow = ttk.Frame(c2, style="Card.TFrame")
        prow.pack(fill="x", pady=(2, 6))
        ttk.Label(prow, text="프리셋", style="Card.TLabel", font=self._f(11, True)).pack(side="left", padx=(0, 6))
        self.preset_var = tk.StringVar(value=se.preset(self.settings.get("sand", "preset")).get("label", "인물 얼굴 묘사"))
        self.preset_box = ttk.Combobox(prow, textvariable=self.preset_var, state="readonly",
                                       values=[p["label"] for p in se.PRESETS.values()], width=18)
        self.preset_box.pack(side="left", fill="x", expand=True)
        self.preset_box.bind("<<ComboboxSelected>>", lambda e: self._on_preset())

        self.mode_var = tk.StringVar(value="engine")
        ttk.Radiobutton(c2, text="자체 변환 (바로 · 인터넷 필요 없음)", value="engine",
                        variable=self.mode_var).pack(anchor="w")
        ttk.Radiobutton(c2, text="Draw Things AI로 다시 그리기", value="ai",
                        variable=self.mode_var).pack(anchor="w", pady=(0, 4))

        self.bgcut_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(c2, text="배경 비우기 (모래판처럼 어둡게)", variable=self.bgcut_var).pack(anchor="w", pady=(2, 8))

        ttk.Button(c2, text="✨ 모래 그림 만들기", style="Accent.TButton",
                   command=self.make_sand).pack(fill="x")
        self.make_bar = ttk.Progressbar(c2, mode="determinate", maximum=100)
        self.make_note = ttk.Label(c2, text="사진을 고르면 이 자리에 진행 상황이 보입니다",
                                   style="CardMuted.TLabel", wraplength=272, justify="left")
        self.make_note.pack(anchor="w", pady=(6, 0))

    # ------------------------------------------------------- 가운데 칸
    def _middle(self, parent: ttk.Frame) -> None:
        head = ttk.Frame(parent)
        head.pack(fill="x", padx=6, pady=(10, 4))
        ttk.Label(head, text="장면 스토리보드", style="H1.TLabel", font=self._f(15, True)).pack(side="left")
        self.total_label = ttk.Label(head, text="0장 · 0.0초", style="Muted.TLabel")
        self.total_label.pack(side="left", padx=(10, 0))
        ttk.Button(head, text="📂 불러오기", style="Small.TButton",
                   command=self.open_project).pack(side="right", padx=3)
        ttk.Button(head, text="💾 저장", style="Small.TButton",
                   command=self.save_project).pack(side="right", padx=3)

        wrap = ttk.Frame(parent)
        wrap.pack(fill="both", expand=True, padx=6, pady=(0, 4))
        self.cards_scroll = ScrollFrame(wrap, bg=BG)
        self.cards_scroll.pack(fill="both", expand=True)
        self.cards_box = self.cards_scroll.inner
        self.cards_box.configure(style="TFrame")

        self.empty_label = ttk.Label(
            self.cards_box,
            text="아직 장면이 없습니다.\n\n왼쪽 ② 에서 사진을 골라 [✨ 모래 그림 만들기] 를 누르고,\n[➕ 스토리보드에 장면으로 넣기] 를 눌러 주세요.",
            style="Empty.TLabel", justify="center")
        self.empty_label.pack(pady=40)

        foot = ttk.Frame(parent)
        foot.pack(fill="x", padx=6, pady=(0, 6))
        ttk.Button(foot, text="＋ 그림 장면", style="TButton",
                   command=self.add_current_scene).pack(side="left", padx=(0, 6))
        ttk.Button(foot, text="＋ 동영상 장면", style="TButton",
                   command=self.open_clip).pack(side="left")
        self.order_hint = ttk.Label(foot, text="카드의 ▲▼ 로 순서를 바꿉니다",
                                    style="Muted.TLabel")
        self.order_hint.pack(side="right", padx=(8, 0))

    # -------------------------------------------------------- 오른쪽 칸
    def _right(self, parent: ttk.Frame) -> None:
        head = ttk.Frame(parent, style="Panel.TFrame")
        head.pack(side="top", fill="x", padx=12, pady=(10, 2))
        ttk.Label(head, text="미리보기 · 출력", style="H2.TLabel").pack(anchor="w")

        # ── 맨 아래: 영상 만들기 (창이 작아져도 항상 보이게 먼저 자리잡는다)
        bottom = ttk.Frame(parent, style="Panel.TFrame")
        bottom.pack(side="bottom", fill="x", padx=12, pady=(4, 10))
        ttk.Button(bottom, text="🎬 샌드아트 영상 만들기", style="Big.TButton",
                   command=self.make_video).pack(fill="x")
        self.render_bar = ttk.Progressbar(bottom, mode="determinate", maximum=100)
        self.render_bar.pack(fill="x", pady=(6, 2))
        self.render_note = ttk.Label(bottom, text="", style="Muted.TLabel", wraplength=316, justify="left")
        self.render_note.pack(anchor="w")
        ttk.Button(bottom, text="📁 결과 폴더 열기", style="Small.TButton",
                   command=self.open_output_folder).pack(anchor="w", pady=(6, 0))

        # ── 출력 설정
        box = ttk.Frame(parent, style="Panel.TFrame")
        box.pack(side="bottom", fill="x", padx=12, pady=(2, 2))
        ttk.Separator(box, orient="horizontal").pack(fill="x", pady=(0, 6))
        row1 = ttk.Frame(box, style="Panel.TFrame")
        row1.pack(fill="x")
        ttk.Label(row1, text="화면 비율", style="Panel.TLabel", font=self._f(11, True)).pack(side="left", padx=(0, 8))
        self.ratio_var = tk.StringVar(value=self.project.ratio)
        for val, txt in (("9:16", "9:16 세로"), ("16:9", "16:9 가로")):
            ttk.Radiobutton(row1, text=txt, value=val, variable=self.ratio_var,
                            command=self._on_ratio).pack(side="left", padx=(0, 8))

        row2 = ttk.Frame(box, style="Panel.TFrame")
        row2.pack(fill="x", pady=(6, 0))
        ttk.Label(row2, text="배경 음악", style="Panel.TLabel", font=self._f(11, True)).pack(side="left", padx=(0, 6))
        ttk.Button(row2, text="🎵 음악 고르기", style="Small.TButton",
                   command=self.choose_bgm).pack(side="left")
        self.bgm_label = ttk.Label(row2, text="없음", style="Muted.TLabel")
        self.bgm_label.pack(side="left", padx=6)

        row3 = ttk.Frame(box, style="Panel.TFrame")
        row3.pack(fill="x", pady=(6, 0))
        ttk.Label(row3, text="페이드 인", style="Muted.TLabel").pack(side="left")
        self.fade_in_var = tk.StringVar(value=f"{self.project.fade_in:.1f}")
        ttk.Spinbox(row3, from_=0.0, to=10.0, increment=0.5, width=5, textvariable=self.fade_in_var,
                    command=self._on_fade).pack(side="left", padx=(4, 10))
        ttk.Label(row3, text="아웃", style="Muted.TLabel").pack(side="left")
        self.fade_out_var = tk.StringVar(value=f"{self.project.fade_out:.1f}")
        ttk.Spinbox(row3, from_=0.0, to=10.0, increment=0.5, width=5, textvariable=self.fade_out_var,
                    command=self._on_fade).pack(side="left", padx=4)
        ttk.Label(row3, text="초", style="Muted.TLabel").pack(side="left")

        row4 = ttk.Frame(box, style="Panel.TFrame")
        row4.pack(fill="x", pady=(6, 8))
        ttk.Label(row4, text="파일 이름", style="Panel.TLabel", font=self._f(11, True)).pack(side="left", padx=(0, 6))
        self.name_var = tk.StringVar(value=self.project.title)
        ttk.Entry(row4, textvariable=self.name_var).pack(side="left", fill="x", expand=True)

        # ── 미리보기 (남는 자리를 차지하며 창 크기에 맞춰 줄어든다)
        prev_wrap = ttk.Frame(parent, style="Panel.TFrame")
        prev_wrap.pack(side="top", fill="both", expand=True, padx=12, pady=(6, 0))
        self.preview = tk.Canvas(prev_wrap, width=320, height=240, bg="#0b0906",
                                 highlightthickness=1, highlightbackground=LINE, bd=0)
        self.preview.pack(fill="both", expand=True)
        self.preview.bind("<Configure>", lambda e: self.draw_preview())

        modes = ttk.Frame(parent, style="Panel.TFrame")
        modes.pack(side="top", fill="x", padx=12, pady=(6, 0))
        self.mode_preview = tk.StringVar(value="final")
        for val, txt in (("final", "완성"), ("outline", "윤곽선"), ("compare", "비교")):
            ttk.Radiobutton(modes, text=txt, value=val, variable=self.mode_preview,
                            command=self._on_preview_mode).pack(side="left", padx=(0, 10))
        self.preview_note = ttk.Label(parent, text="", style="Muted.TLabel", wraplength=316, justify="left")
        self.preview_note.pack(side="top", anchor="w", padx=12, pady=(2, 4))

    # ------------------------------------------------------------ 상태줄
    def _statusbar(self) -> None:
        bar = ttk.Frame(self.root, style="Panel.TFrame")
        bar.pack(side="bottom", fill="x")
        self.status_left = ttk.Label(bar, text="", style="Panel.TLabel", font=self._f(10))
        self.status_left.pack(side="left", padx=12, pady=5)
        self.status_right = ttk.Label(bar, text="", style="Muted.TLabel")
        self.status_right.pack(side="right", padx=12, pady=5)

    def _update_ffmpeg_label(self) -> None:
        ff = config.ffmpeg_info()
        font = config.font_label(self.font_path)
        ok = "FFmpeg 준비됨" if ff["ok"] else "FFmpeg 없음 — 영상 만들기 불가"
        self.status_left.configure(text=f"{ok}   ·   자막 글꼴 {font}   ·   v{__version__}")

    # ------------------------------------------------------------- 큐
    def _poll(self) -> None:
        try:
            while True:
                kind, payload = self.queue.get_nowait()
                if kind == "status":
                    self._note_render(payload)
                elif kind == "progress":
                    self.render_bar.configure(value=max(0, min(100, payload * 100)))
                elif kind == "mkstatus":
                    self.make_note.configure(text=payload)
                elif kind == "mkprogress":
                    self.make_bar.configure(value=max(0, min(100, payload * 100)))
                elif kind == "connected":
                    ok, msg = payload
                    self._set_conn(ok, msg)
                elif kind == "sand_done":
                    self._sand_done(*payload)
                elif kind == "preview":
                    self._set_preview_images(payload)
                elif kind == "render_done":
                    self._render_done(payload)
                elif kind == "render_error":
                    self.busy = False
                    self._note_render("영상을 만들지 못했습니다.")
                    messagebox.showerror("영상 만들기", payload, parent=self.root)
                elif kind == "error":
                    messagebox.showerror("문제가 생겼습니다", payload, parent=self.root)
        except queue.Empty:
            pass
        self.root.after(120, self._poll)

    def _note_render(self, text: str) -> None:
        self.render_note.configure(text=text)

    # ------------------------------------------------------ 연결 확인
    def check_connection(self) -> None:
        self._set_conn(False, "확인 중…", color=MUTED)
        url = self.settings.get("drawthings", "url") or "http://127.0.0.1:7860"

        def work():
            client = DrawThingsClient(url)
            ok, msg = client.health()
            self.queue.put(("connected", (ok, msg)))

        threading.Thread(target=work, daemon=True).start()

    def _set_conn(self, ok: bool, msg: str, color: str | None = None) -> None:
        self.connected = bool(ok)
        if ok:
            self.conn_badge.configure(text="●  연결됨", foreground=OK)
            self.conn_note.configure(text="AI 모래 그림을 만들 수 있습니다.")
        else:
            self.conn_badge.configure(text="●  연결 안 됨", foreground=color or BAD)
            note = "Draw Things → 설정 → HTTP API Server 를 켜 주세요."
            if msg and msg not in ("아직 확인 안 함", "확인 중…"):
                note = msg if len(msg) < 150 else note
            self.conn_note.configure(text=note)

    # ----------------------------------------------------- 사진 열기
    def open_image(self) -> None:
        init = self.settings.get("general", "last_image_dir") or str(Path.home())
        path = filedialog.askopenfilename(title="사진 열기", initialdir=init, filetypes=IMAGE_TYPES)
        if not path:
            return
        self.settings.set("general", "last_image_dir", str(Path(path).parent))
        self.settings.save()
        self.load_image(path)

    def load_image(self, path: str) -> None:
        try:
            im = Image.open(path)
            im.load()
        except Exception as e:
            messagebox.showerror("사진 열기", f"사진을 열지 못했습니다.\n{e}", parent=self.root)
            return
        self.current_image = ""
        self.current_source = path
        self._preview_cache.clear()
        name = Path(path).name
        self.img_label.configure(text=f"원본: {name}  ({im.width}×{im.height})")
        self._set_preview_images({"source": im.convert("RGB")})
        self.mode_preview.set("source")
        self.make_note.configure(text="[✨ 모래 그림 만들기] 를 눌러 주세요.")

    # ----------------------------------------------------- 모래 만들기
    def _selected_preset_key(self) -> str:
        label = self.preset_var.get()
        for k, p in se.PRESETS.items():
            if p["label"] == label:
                return k
        return se.DEFAULT_PRESET

    def _on_preset(self) -> None:
        self.settings.set("sand", "preset", self._selected_preset_key())
        self.settings.save()

    def make_sand(self) -> None:
        if self.busy:
            return
        if not self.current_source or not Path(self.current_source).exists():
            messagebox.showinfo("사진 필요", "먼저 [📷 사진 열기] 로 사진을 골라 주세요.", parent=self.root)
            return
        self.busy = True
        self.make_bar.pack(fill="x", pady=(6, 0))
        self.make_bar.configure(value=0)
        self.make_note.configure(text="모래 그림을 만드는 중…")
        src = self.current_source
        preset_key = self._selected_preset_key()
        ratio = self.project.ratio
        size = RATIOS.get(ratio, RATIOS[DEFAULT_RATIO])
        use_ai = (self.mode_var.get() == "ai")
        want_bg_cut = bool(self.bgcut_var.get())

        def work():
            try:
                if use_ai:
                    self.queue.put(("mkstatus", "Draw Things 에서 다시 그리는 중… (모델에 따라 1~3분)"))
                    ok, msg = self.client.health()
                    if not ok:
                        self.queue.put(("mkstatus", "Draw Things 가 꺼져 있어 자체 변환으로 만듭니다."))
                        use_local = True
                    else:
                        use_local = False
                    if not use_local:
                        p = se.preset(preset_key)
                        img = Image.open(src).convert("RGB")
                        w, h = (768, 1344) if ratio == "9:16" else (1344, 768)
                        out = self.client.img2img(
                            img, p["prompt"], p["negative"], width=w, height=h,
                            steps=self.settings.get_int("drawthings", "steps", 24),
                            cfg_scale=self.settings.get_float("drawthings", "cfg", 5.5),
                            strength=self.settings.get_float("drawthings", "strength", 0.55),
                        )
                        # AI 그림도 앱 색감·질감으로 한 번 더 다듬는다
                        layers = se.analyze(out, size, "landscape" if preset_key != "portrait" else "portrait")
                        ai_img = layers.image(outline=0.55, tone_amt=0.75, bloom=0.2)
                        ai_img = self._match_canvas(ai_img, size)
                        self.queue.put(("mkprogress", 90))
                        path = self._save_sand(ai_img)
                        self.queue.put(("sand_done", (path, src, use_local)))
                        return
                # 자체 변환
                self.queue.put(("mkstatus", "윤곽선을 뽑고 모래 입자를 입히는 중…"))
                self.queue.put(("mkprogress", 25))
                img = Image.open(src).convert("RGB")
                layers = se.analyze(img, size, preset_key)
                self.queue.put(("mkprogress", 65))
                if not want_bg_cut:
                    layers.params = dict(layers.params)
                    layers.params["bg_cut"] = 0.0
                final = layers.image(outline=1.0, tone_amt=1.0, bloom=0.28)
                self.queue.put(("mkprogress", 78))
                outline = se.sand_image(img, size, preset_key, "outline", layers=layers)
                path = self._save_sand(final)
                self.queue.put(("mkprogress", 95))
                self.queue.put(("sand_done", (path, src, True, outline)))
            except DrawThingsError as e:
                self.queue.put(("mkstatus", "AI 실패 — 자체 변환으로 만듭니다."))
                try:
                    img = Image.open(src).convert("RGB")
                    layers = se.analyze(img, size, preset_key)
                    final = layers.image(outline=1.0, tone_amt=1.0, bloom=0.28)
                    outline = se.sand_image(img, size, preset_key, "outline", layers=layers)
                    path = self._save_sand(final)
                    self.queue.put(("sand_done", (path, src, True, outline)))
                except Exception as e2:
                    self.queue.put(("error", f"모래 그림을 만들지 못했습니다.\n{e2}"))
            except Exception as e:
                self.queue.put(("error", f"모래 그림을 만들지 못했습니다.\n{e}"))

        threading.Thread(target=work, daemon=True).start()

    def make_from_text(self) -> None:
        """글 설명만으로 모래 그림 만들기(Draw Things txt2img)."""
        if self.busy:
            return
        if self.mode_var.get() != "ai":
            self.mode_var.set("ai")
        text = simpledialog.askstring(
            "글로 만들기 (Draw Things)",
            "어떤 모래 그림을 만들까요?\n(예: 모래로 그린 바닷가 노을과 갈매기)",
            parent=self.root)
        if not text or not text.strip():
            return
        self.busy = True
        self.make_bar.pack(fill="x", pady=(6, 0))
        self.make_bar.configure(value=5)
        self.make_note.configure(text="Draw Things 에 그림을 부탁하는 중… (모델에 따라 1~3분)")
        preset_key = self._selected_preset_key()
        size = RATIOS.get(self.project.ratio, RATIOS[DEFAULT_RATIO])

        def work():
            try:
                ok, msg = self.client.health()
                if not ok:
                    self.queue.put(("error", "Draw Things 가 켜져 있지 않습니다.\n\n"
                                             "Draw Things → 설정 → HTTP API Server 를 켜고 다시 시도해 주세요.\n"
                                             "사진으로는 [✨ 모래 그림 만들기] 의 '자체 변환'을 쓰면 됩니다."))
                    self.busy = False
                    return
                p = se.preset(preset_key)
                w, h = (768, 1344) if self.project.ratio == "9:16" else (1344, 768)
                prompt = f"{p['prompt']}, {text.strip()}"
                img = self.client.txt2img(
                    prompt, p["negative"], width=w, height=h,
                    steps=self.settings.get_int("drawthings", "steps", 24),
                    cfg_scale=self.settings.get_float("drawthings", "cfg", 5.5))
                self.queue.put(("mkprogress", 80))
                layers = se.analyze(img, size, "landscape" if preset_key != "portrait" else "portrait")
                final = self._match_canvas(layers.image(outline=0.55, tone_amt=0.75, bloom=0.2), size)
                path = self._save_sand(final)
                self.queue.put(("sand_done", (path, "", False)))
            except DrawThingsError as e:
                self.queue.put(("error", f"Draw Things 로 만들지 못했습니다.\n{e}"))
            except Exception as e:
                self.queue.put(("error", f"글로 그림을 만들지 못했습니다.\n{e}"))
            finally:
                self.busy = False

        threading.Thread(target=work, daemon=True).start()

    def _match_canvas(self, img: Image.Image, size: tuple[int, int]) -> Image.Image:
        return se.cover_crop(img, size)

    def _save_sand(self, img: Image.Image) -> str:
        d = config.base_dir() / "images"
        d.mkdir(parents=True, exist_ok=True)
        path = d / f"모래_{time.strftime('%Y%m%d_%H%M%S')}.png"
        img.save(path)
        return str(path)

    def _sand_done(self, path: str, src: str, local: bool, outline: Image.Image | None = None) -> None:
        self.busy = False
        self.make_bar.configure(value=100)
        self.current_image = path
        try:
            final = Image.open(path).convert("RGB")
        except Exception:
            final = None
        images = {}
        if final is not None:
            images["final"] = final
        if outline is not None:
            images["outline"] = outline
        if src:
            try:
                images["source"] = Image.open(src).convert("RGB")
            except Exception:
                pass
        if images:
            self._set_preview_images(images)
        self.mode_preview.set("compare" if "outline" in images else "final")
        self.make_note.configure(
            text=("자체 변환 완료 — 이제 [➕ 스토리보드에 장면으로 넣기] 를 누르세요."
                  if local else "Draw Things 로 만들었습니다 — [➕ 스토리보드에 장면으로 넣기] 를 누르세요."))
        self.draw_preview()

    # -------------------------------------------------------- 미리보기
    def _set_preview_images(self, images: dict) -> None:
        for k, v in images.items():
            self._preview_cache[k] = v
        self.draw_preview()

    def _ensure_outline(self) -> None:
        """'윤곽선'을 보려는데 아직 없으면 뒤에서 만들어 둔다."""
        if "outline" in self._preview_cache or self._outline_busy:
            return
        src = self.current_source if (self.current_source and Path(self.current_source).exists()) else ""
        fin = self._preview_cache.get("final")
        if not src and fin is None:
            return
        self._outline_busy = True
        size = self.project.size()
        preset_key = self._selected_preset_key()
        self.preview_note.configure(text="1단계 윤곽선을 만드는 중…")

        def work():
            try:
                base = Image.open(src) if src else fin
                img = se.sand_image(base, size, preset_key, "outline")
                self.queue.put(("preview", {"outline": img}))
            except Exception:
                pass
            finally:
                self._outline_busy = False

        threading.Thread(target=work, daemon=True).start()

    def _on_preview_mode(self) -> None:
        self.preview_mode = self.settings.get("general", "preview_mode") or "final"
        self.preview_mode = self.mode_preview.get()
        self.draw_preview()

    def draw_preview(self) -> None:
        c = self.preview
        c.delete("all")
        w = max(c.winfo_width(), 200)
        h = max(c.winfo_height(), 200)
        mode = self.mode_preview.get()
        if mode in ("outline", "compare"):
            self._ensure_outline()
        img: Image.Image | None = None
        note = ""
        if mode == "compare":
            fin = self._preview_cache.get("final")
            out = self._preview_cache.get("outline")
            if fin is not None and out is not None:
                f2 = se.cover_crop(fin, (w, h))
                o2 = se.cover_crop(out, (w, h))
                img = Image.new("RGB", (w, h))
                img.paste(o2.crop((0, 0, w // 2, h)), (0, 0))
                img.paste(f2.crop((w // 2, 0, w, h)), (w // 2, 0))
                note = "왼쪽: 1단계 윤곽선  ·  오른쪽: 완성"
            elif fin is not None:
                img = se.cover_crop(fin, (w, h))
        elif mode == "outline":
            out = self._preview_cache.get("outline")
            if out is not None:
                img = se.cover_crop(out, (w, h))
                note = "1단계 — 희미한 모래 윤곽선"
            else:
                fin = self._preview_cache.get("final")
                if fin is not None:
                    img = se.cover_crop(fin, (w, h))
                    note = "윤곽선을 만드는 중…" if self._outline_busy else "윤곽선이 없어 완성 그림을 보여 줍니다"
        elif mode == "source":
            src = self._preview_cache.get("source")
            if src is not None:
                img = se.cover_crop(src, (w, h))
                note = "원본 사진"
        else:
            fin = self._preview_cache.get("final") or self._preview_cache.get("source")
            if fin is not None:
                img = se.cover_crop(fin, (w, h))

        if img is None:
            c.create_text(w // 2, h // 2, text="사진을 열고 모래 그림을 만들면\n여기에 보입니다",
                          fill=MUTED, font=self._f(11), justify="center")
            self.preview_note.configure(text="")
            return
        if mode == "compare":
            c.create_line(w // 2, 0, w // 2, h, fill=ACCENT, width=1)
        self._photo = ImageTk.PhotoImage(img)
        c.create_image(0, 0, image=self._photo, anchor="nw")
        sel = self.selected_scene()
        extra = ""
        if sel is not None:
            name = Path(sel.image).name if sel.image else "(없음)"
            if len(name) > 30:
                name = name[:27] + "…"
            extra = f" · {sel.effect_label()} {sel.duration:.1f}초\n{name}"
        self.preview_note.configure(text=(note + extra).strip(" ·"))

    # ------------------------------------------------------- 스토리보드
    def selected_scene(self) -> Scene | None:
        if 0 <= self.selected < len(self.project.scenes):
            return self.project.scenes[self.selected]
        return None

    def thumb_for(self, path: str, size=(104, 104)) -> ImageTk.PhotoImage | None:
        key = f"{path}|{size}"
        if key in self._thumbs:
            return self._thumbs[key]
        try:
            im = Image.open(path).convert("RGB")
        except Exception:
            return None
        im = se.cover_crop(im, size)
        ph = ImageTk.PhotoImage(im)
        self._thumbs[key] = ph
        return ph

    def refresh_cards(self) -> None:
        for w in self.cards_box.winfo_children():
            if w is not self.empty_label:
                w.destroy()
        self._cards = []
        if not self.project.scenes:
            self.empty_label.pack(pady=40)
            self.selected = -1
            self.update_totals()
            return
        self.empty_label.pack_forget()
        for i, sc in enumerate(self.project.scenes):
            self._make_card(i, sc)
        self.update_totals()
        self.select_scene(min(max(self.selected, 0), len(self.project.scenes) - 1))

    def _make_card(self, i: int, sc: Scene) -> None:
        sel = (i == self.selected)
        card = tk.Frame(self.cards_box, bg=(CARD_SEL if sel else CARD), highlightthickness=1,
                        highlightbackground=(ACCENT if sel else LINE))
        card.pack(fill="x", pady=5, padx=2)
        body = tk.Frame(card, bg=(CARD_SEL if sel else CARD))
        body.pack(fill="both", expand=True, padx=8, pady=8)

        left = tk.Frame(body, bg=(CARD_SEL if sel else CARD))
        left.pack(side="left")
        num = tk.Label(left, text=f"{i + 1}", bg=(CARD_SEL if sel else CARD), fg=ACCENT,
                       font=self._f(12, True))
        num.pack(anchor="w")
        ph = self.thumb_for(sc.image, (104, 104)) if sc.image else None
        holder = tk.Frame(left, bg="#0b0906", width=104, height=104)
        holder.pack(pady=(2, 0))
        holder.pack_propagate(False)
        thumb = tk.Label(holder, bg="#0b0906", bd=0, highlightthickness=0)
        if ph is not None:
            thumb.configure(image=ph)
        else:
            thumb.configure(text="동영상" if sc.kind == "video" else "", fg=MUTED, font=self._f(9))
        thumb.place(relx=0.5, rely=0.5, anchor="center")

        right = tk.Frame(body, bg=(CARD_SEL if sel else CARD))
        right.pack(side="left", fill="both", expand=True, padx=(10, 0))

        top = tk.Frame(right, bg=(CARD_SEL if sel else CARD))
        top.pack(fill="x")
        kind = "동영상" if sc.kind == "video" else "그림"
        tk.Label(top, text=kind, bg=(CARD_SEL if sel else CARD), fg=MUTED,
                 font=self._f(10)).pack(side="left", padx=(0, 8))
        var_e = tk.StringVar(value=sc.effect_label())
        cb = ttk.Combobox(top, textvariable=var_e, state="readonly", width=20,
                          values=list(EFFECTS.values()))
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", lambda e, idx=i, v=var_e: self._set_effect(idx, v.get()))
        tk.Label(top, text=" 길이", bg=(CARD_SEL if sel else CARD), fg=MUTED,
                 font=self._f(10)).pack(side="left", padx=(8, 0))
        var_d = tk.StringVar(value=f"{sc.duration:.1f}")
        sp = ttk.Spinbox(top, from_=0.5, to=60.0, increment=0.5, width=6, textvariable=var_d,
                         command=lambda idx=i, v=var_d: self._set_duration(idx, v.get()))
        sp.pack(side="left")
        sp.bind("<FocusOut>", lambda e, idx=i, v=var_d: self._set_duration(idx, v.get()))
        tk.Label(top, text="초", bg=(CARD_SEL if sel else CARD), fg=MUTED,
                 font=self._f(10)).pack(side="left")

        mid = tk.Frame(right, bg=(CARD_SEL if sel else CARD))
        mid.pack(fill="x", pady=(6, 0))
        tk.Label(mid, text="자막", bg=(CARD_SEL if sel else CARD), fg=MUTED,
                 font=self._f(10)).pack(side="left", padx=(0, 6))
        var_s = tk.StringVar(value=sc.subtitle)
        ent = ttk.Entry(mid, textvariable=var_s)
        ent.pack(side="left", fill="x", expand=True)
        var_s.trace_add("write", lambda *a, idx=i, v=var_s: self._set_subtitle(idx, v.get()))

        bot = tk.Frame(right, bg=(CARD_SEL if sel else CARD))
        bot.pack(fill="x", pady=(6, 0))
        ttk.Button(bot, text="▲", style="Small.TButton", width=3,
                   command=lambda idx=i: self._move(idx, -1)).pack(side="left", padx=(0, 4))
        ttk.Button(bot, text="▼", style="Small.TButton", width=3,
                   command=lambda idx=i: self._move(idx, 1)).pack(side="left", padx=(0, 4))
        ttk.Button(bot, text="⎘ 복제", style="Small.TButton",
                   command=lambda idx=i: self._duplicate(idx)).pack(side="left", padx=(0, 4))
        ttk.Button(bot, text="✕ 빼기", style="Small.TButton",
                   command=lambda idx=i: self._remove(idx)).pack(side="left")
        # 파일 이름은 카드가 좁아질 때 잘리므로, 오른쪽 미리보기 설명에 보여 준다

        for w in (card, body, left, right, top, mid, bot, num, thumb):
            w.bind("<Button-1>", lambda e, idx=i: self.select_scene(idx))
        self._cards.append({"frame": card, "body": body, "index": i})

    def select_scene(self, i: int) -> None:
        if i == self.selected:
            return
        self.selected = i
        for c in self._cards:
            sel = (c["index"] == i)
            bg = CARD_SEL if sel else CARD
            c["frame"].configure(bg=bg, highlightbackground=(ACCENT if sel else LINE))
            c["body"].configure(bg=bg)
            for child in c["body"].winfo_children():
                try:
                    child.configure(bg=bg)
                except Exception:
                    pass
                for sub in child.winfo_children():
                    try:
                        sub.configure(bg=bg)
                    except Exception:
                        pass
        self.load_scene_preview()

    def load_scene_preview(self) -> None:
        sc = self.selected_scene()
        if sc is None:
            return
        imgs = {}
        try:
            if sc.image:
                imgs["final"] = Image.open(sc.image).convert("RGB")
        except Exception:
            pass
        if sc.source and Path(sc.source).exists():
            try:
                imgs["source"] = Image.open(sc.source).convert("RGB")
            except Exception:
                pass
        if imgs:
            self._preview_cache.clear()
            self._set_preview_images(imgs)

    def _set_effect(self, i: int, label: str) -> None:
        for k, v in EFFECTS.items():
            if v == label:
                self.project.scenes[i].effect = k
                break
        if i == self.selected:
            self.update_totals()

    def _set_duration(self, i: int, val: str) -> None:
        try:
            d = float(str(val).replace(",", "."))
        except Exception:
            return
        self.project.scenes[i].duration = max(0.5, min(60.0, d))
        self.update_totals()

    def _set_subtitle(self, i: int, text: str) -> None:
        if 0 <= i < len(self.project.scenes):
            self.project.scenes[i].subtitle = text

    def _move(self, i: int, step: int) -> None:
        j = self.project.move(i, step)
        if j != i:
            self.selected = j
            self.refresh_cards()

    def _duplicate(self, i: int) -> None:
        self.selected = self.project.duplicate(i)
        self.refresh_cards()

    def _remove(self, i: int) -> None:
        if 0 <= i < len(self.project.scenes):
            self.project.remove(i)
            self.selected = max(0, i - 1)
            self.refresh_cards()

    def update_totals(self) -> None:
        n = len(self.project.scenes)
        total = self.project.total_duration()
        w, h = self.project.size()
        self.total_label.configure(text=f"{n}장 · {total:.1f}초 · {w}×{h}")
        self.status_right.configure(
            text=f"장면 {n}개 · 총 {total:.1f}초 · {self.project.ratio}")

    # -------------------------------------------------------- 장면 넣기
    def add_current_scene(self) -> None:
        if not self.current_image:
            messagebox.showinfo("그림 필요",
                                "먼저 왼쪽에서 사진을 골라 [✨ 모래 그림 만들기] 로 모래 그림을 만들어 주세요.",
                                parent=self.root)
            return
        sc = Scene(kind="image", image=self.current_image, source=self.current_source,
                   effect="reveal", duration=5.0, subtitle="", preset=self._selected_preset_key())
        self.project.add(sc)
        self.selected = len(self.project.scenes) - 1
        self.refresh_cards()
        self.load_scene_preview()
        self.order_hint.configure(text="장면을 넣었습니다 — 카드에서 효과·길이·자막을 고쳐 보세요.")

    def open_clip(self) -> None:
        init = self.settings.get("general", "last_video_dir") or str(Path.home())
        path = filedialog.askopenfilename(title="동영상 클립 넣기", initialdir=init, filetypes=VIDEO_TYPES)
        if not path:
            return
        self.settings.set("general", "last_video_dir", str(Path(path).parent))
        self.settings.save()
        sc = Scene(kind="video", image=path, source="", effect="zoom", duration=4.0, subtitle="")
        self.project.add(sc)
        self.selected = len(self.project.scenes) - 1
        self.refresh_cards()
        self.order_hint.configure(text="동영상 클립을 넣었습니다 — 화면 비율에 맞춰 자동으로 잘립니다.")

    # ------------------------------------------------------------ 설정
    def _on_ratio(self) -> None:
        self.project.ratio = self.ratio_var.get()
        self.settings.set("project", "ratio", self.project.ratio)
        self.settings.save()
        self.update_totals()
        self.draw_preview()

    def choose_bgm(self) -> None:
        init = self.settings.get("general", "last_bgm_dir") or str(Path.home())
        path = filedialog.askopenfilename(title="배경 음악 고르기", initialdir=init, filetypes=AUDIO_TYPES)
        if not path:
            return
        self.project.bgm = path
        self.settings.set("project", "bgm", path)
        self.settings.set("general", "last_bgm_dir", str(Path(path).parent))
        self.settings.save()
        self.bgm_label.configure(text=Path(path).name[:26])

    def _on_fade(self) -> None:
        try:
            self.project.fade_in = max(0.0, float(self.fade_in_var.get()))
        except Exception:
            self.project.fade_in = 2.0
        try:
            self.project.fade_out = max(0.0, float(self.fade_out_var.get()))
        except Exception:
            self.project.fade_out = 3.0
        self.settings.set("project", "fade_in", self.project.fade_in)
        self.settings.set("project", "fade_out", self.project.fade_out)
        self.settings.save()

    # ------------------------------------------------------- 영상 만들기
    def make_video(self) -> None:
        if self.busy:
            return
        scenes = self.project.usable_scenes()
        if not scenes:
            messagebox.showinfo("장면이 없습니다",
                                "스토리보드에 장면을 하나 이상 넣어 주세요.", parent=self.root)
            return
        if not config.find_tool("ffmpeg"):
            messagebox.showerror("FFmpeg 없음",
                                 "FFmpeg 을 찾지 못해 영상을 만들 수 없습니다.\n설치 파일을 다시 받아 주세요.",
                                 parent=self.root)
            return
        self._on_fade()
        self.project.bgm = self.project.bgm or self.settings.get("project", "bgm")
        title = (self.name_var.get() or "샌드아트").strip().replace("/", "_")
        self.project.title = title
        out_dir = config.base_dir() / "output"
        out_dir.mkdir(parents=True, exist_ok=True)
        out = out_dir / f"{title}_{time.strftime('%Y%m%d_%H%M%S')}.mp4"
        self.busy = True
        self.render_bar.configure(value=0)
        self._note_render("영상을 만드는 중… (장면 수에 따라 1~5분)")

        project = Project.from_dict(self.project.to_dict())

        def prog(p: float, msg: str) -> None:
            self.queue.put(("progress", p))
            self.queue.put(("status", msg))

        def work():
            try:
                info = render_project(project, out, progress=prog)
                self.queue.put(("render_done", info))
            except RenderError as e:
                self.queue.put(("render_error", str(e)))
            except Exception as e:
                self.queue.put(("render_error", f"영상을 만들지 못했습니다.\n{e}"))

        threading.Thread(target=work, daemon=True).start()

    def _render_done(self, info: dict) -> None:
        self.busy = False
        self.render_bar.configure(value=100)
        path = info.get("path", "")
        dur = info.get("duration", 0)
        size = info.get("size", 0) / (1024 * 1024)
        self._note_render(f"완성! {Path(path).name}  ({dur:.1f}초 · {size:.1f}MB)")
        self.last_output = path
        msg = (f"영상이 완성되었습니다.\n\n{Path(path).name}\n"
               f"{info.get('width')}×{info.get('height')} · {dur:.1f}초 · {size:.1f} MB\n"
               f"음악: {'들어감' if info.get('bgm') else '없음'}\n\n지금 열어 볼까요?")
        if messagebox.askyesno("샌드아트 영상 완성", msg, parent=self.root):
            self.play_file(path)

    def play_file(self, path: str) -> None:
        try:
            if sys.platform == "darwin":
                os.system(f'open "{path}"')
            elif os.name == "nt":
                os.startfile(path)  # type: ignore[attr-defined]
            else:
                os.system(f'xdg-open "{path}" >/dev/null 2>&1 &')
        except Exception:
            pass

    def open_output_folder(self) -> None:
        config.open_folder(config.base_dir() / "output")

    # --------------------------------------------------------- 프로젝트
    def save_project(self) -> None:
        if not self.project.scenes:
            messagebox.showinfo("저장할 장면 없음", "장면을 먼저 넣어 주세요.", parent=self.root)
            return
        d = config.base_dir() / "projects"
        d.mkdir(parents=True, exist_ok=True)
        path = filedialog.asksaveasfilename(title="스토리보드 저장", initialdir=str(d),
                                            defaultextension=".sandart",
                                            initialfile=f"{self.project.title}.sandart",
                                            filetypes=[("샌드아트 프로젝트", "*.sandart"), ("모든 파일", "*.*")])
        if not path:
            return
        try:
            self.project.title = (self.name_var.get() or self.project.title).strip()
            saved = self.project.save(path)
            self.order_hint.configure(text=f"저장했습니다: {Path(saved).name}")
        except Exception as e:
            messagebox.showerror("저장", f"저장하지 못했습니다.\n{e}", parent=self.root)

    def open_project(self) -> None:
        d = config.base_dir() / "projects"
        path = filedialog.askopenfilename(title="스토리보드 불러오기", initialdir=str(d),
                                          filetypes=[("샌드아트 프로젝트", "*.sandart"), ("모든 파일", "*.*")])
        if not path:
            return
        try:
            proj = Project.load(path)
        except Exception as e:
            messagebox.showerror("불러오기", f"불러오지 못했습니다.\n{e}", parent=self.root)
            return
        self.project = proj
        self.ratio_var.set(proj.ratio)
        self.name_var.set(proj.title)
        self.bgm_label.configure(text=Path(proj.bgm).name[:26] if proj.bgm else "없음")
        self.fade_in_var.set(f"{proj.fade_in:.1f}")
        self.fade_out_var.set(f"{proj.fade_out:.1f}")
        self.selected = 0 if proj.scenes else -1
        self.refresh_cards()
        self.load_scene_preview()
        self.order_hint.configure(text=f"불러왔습니다: {Path(path).name}")

    # ------------------------------------------------------------ 기타
    def show_guide(self) -> None:
        messagebox.showinfo(
            "Draw Things 설정법",
            "① App Store 에서 Draw Things 를 설치하고 엽니다.\n"
            "② 오른쪽 위 ⚙(설정) → 아래쪽 [HTTP API Server] 를 켭니다.\n"
            "③ 이 화면에서 [🔍 연결 확인] 을 눌러 '연결됨' 이 나오면 준비 끝.\n\n"
            "· 처음 그림을 만들 때 모델을 내려받느라 몇 분 걸릴 수 있습니다.\n"
            "· Draw Things 가 꺼져 있어도 이 앱의 '자체 변환'으로 모래 그림을 만들 수 있습니다.\n\n"
            + GUIDE,
            parent=self.root)

    def check_update(self) -> None:
        import json
        import urllib.request

        def work():
            try:
                req = urllib.request.Request(
                    f"https://api.github.com/repos/{REPO}/releases/latest",
                    headers={"Accept": "application/vnd.github+json", "User-Agent": "SandArt-Studio"})
                with urllib.request.urlopen(req, timeout=15) as r:
                    data = json.loads(r.read().decode("utf-8", "ignore"))
                tag = str(data.get("tag_name", "")).lstrip("v")
                url = data.get("html_url", f"https://github.com/{REPO}/releases")
                def cmp(a: str, b: str) -> int:
                    try:
                        pa = [int(x) for x in a.split(".")]
                        pb = [int(x) for x in b.split(".")]
                        return (pa > pb) - (pa < pb)
                    except Exception:
                        return 0
                if tag and cmp(tag, __version__) > 0:
                    self.root.after(0, lambda: messagebox.showinfo(
                        "새 버전",
                        f"새 버전 v{tag} 이 있습니다.\n지금 쓰는 버전: v{__version__}\n\n{url}",
                        parent=self.root))
                else:
                    self.root.after(0, lambda: messagebox.showinfo(
                        "업데이트 확인", f"지금이 가장 새 버전입니다. (v{__version__})", parent=self.root))
            except Exception:
                self.root.after(0, lambda: messagebox.showinfo(
                    "업데이트 확인", "인터넷에 연결하지 못해 확인하지 못했습니다.", parent=self.root))

        threading.Thread(target=work, daemon=True).start()

    def on_close(self) -> None:
        try:
            self.settings.set("general", "window", f"{self.root.winfo_width()}x{self.root.winfo_height()}")
            self.settings.set("project", "filename", self.name_var.get())
            self.settings.save()
        except Exception:
            pass
        self.root.destroy()


def run() -> int:
    root = tk.Tk()
    App(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
