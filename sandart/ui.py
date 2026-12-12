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
from tkinter import filedialog, font as tkfont, messagebox, ttk

from PIL import Image, ImageTk

from . import APP_NAME, DONATE_URL, REPO, __version__
from . import config
from . import loras as lora_catalog
from . import manual as manual_mod
from . import prompts as pr
from . import sandengine as se
from . import templates as tpl
from .drawthings import (AUTO_SAMPLER, DEFAULT_SIZE_PRESET, GUIDE, SAMPLER_CHOICES,
                         DrawThingsClient, DrawThingsError, ServerState, model_profile,
                         normalize_sampler, size_for, size_preset_choices, size_preset_key,
                         size_preset)
from .render import RenderError, render_project
from .reveal import DEFAULT_MOTION, EFFECTS, MOTIONS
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
            motion=self.settings.get("project", "motion") or DEFAULT_MOTION,
            normalize_audio=self.settings.get_bool("project", "normalize_audio", True),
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
        # Draw Things 상태(모델·LoRA·샘플러 목록)
        self.dt_state: ServerState | None = None
        self._models: list[str] = self._split_cache("models_cache")
        self._loras: list[str] = self._split_cache("loras_cache")
        self._samplers: list[str] = []
        self._template_busy = False
        self._pending_scene: int | None = None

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

    # ---------------------------------------------------- 설정 목록 캐시
    def _split_cache(self, key: str) -> list[str]:
        raw = self.settings.get("drawthings", key, "") or ""
        return [line.strip() for line in raw.split("\n") if line.strip()]

    def _save_cache(self, key: str, values: list[str]) -> None:
        self.settings.set("drawthings", key, "\n".join(values))
        self.settings.save()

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
        st.configure("Help.TButton", font=self._f(12, True), padding=(12, 6),
                     background=ACCENT, foreground="#1b1206", focuscolor=ACCENT)
        st.map("Help.TButton", background=[("active", "#f0b767"), ("pressed", ACCENT_DK)],
               foreground=[("disabled", "#6a5636")])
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
        ttk.Button(right, text="📖 사용 설명서", style="Help.TButton",
                   command=self.show_manual).pack(side="left", padx=(0, 10))
        ttk.Button(right, text="☕ 후원하기", style="Small.TButton",
                   command=lambda: webbrowser.open(DONATE_URL)).pack(side="left", padx=3)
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

        # 작업 모델
        mrow = ttk.Frame(c1, style="Card.TFrame")
        mrow.pack(fill="x", pady=(8, 0))
        ttk.Label(mrow, text="작업 모델", style="Card.TLabel", font=self._f(11, True),
                  width=7).pack(side="left")
        self.model_var = tk.StringVar(value=self.settings.get("drawthings", "model", ""))
        self.model_box = ttk.Combobox(mrow, textvariable=self.model_var, width=16,
                                      values=self._models)
        self.model_box.pack(side="left", fill="x", expand=True)
        self.model_box.bind("<<ComboboxSelected>>", lambda e: self._on_model())
        self.model_box.bind("<Return>", lambda e: self._on_model())
        ttk.Button(mrow, text="🔄", style="Small.TButton", width=3,
                   command=self.refresh_models).pack(side="left", padx=(4, 0))

        # 해상도 · 샘플러
        prow = ttk.Frame(c1, style="Card.TFrame")
        prow.pack(fill="x", pady=(6, 0))
        ttk.Label(prow, text="해상도", style="Card.TLabel", font=self._f(11, True),
                  width=5).pack(side="left")
        self.res_var = tk.StringVar(value=size_preset(self.settings.get("drawthings", "resolution",
                                                                       DEFAULT_SIZE_PRESET))["label"])
        self.res_box = ttk.Combobox(prow, textvariable=self.res_var, state="readonly", width=15,
                                    values=size_preset_choices())
        self.res_box.pack(side="left", fill="x", expand=True)
        self.res_box.bind("<<ComboboxSelected>>", lambda e: self._on_resolution())

        srow = ttk.Frame(c1, style="Card.TFrame")
        srow.pack(fill="x", pady=(6, 0))
        ttk.Label(srow, text="샘플러", style="Card.TLabel", font=self._f(11, True),
                  width=5).pack(side="left")
        sampler_saved = self.settings.get("drawthings", "sampler", "")
        self.sampler_var = tk.StringVar(value=sampler_saved or "Draw Things 기본값")
        self.sampler_box = ttk.Combobox(srow, textvariable=self.sampler_var, width=15,
                                        values=self._sampler_values())
        self.sampler_box.pack(side="left", fill="x", expand=True)
        self.sampler_box.bind("<<ComboboxSelected>>", lambda e: self._on_sampler())
        self.sampler_box.bind("<Return>", lambda e: self._on_sampler())

        # LoRA
        lrow = ttk.Frame(c1, style="Card.TFrame")
        lrow.pack(fill="x", pady=(6, 0))
        ttk.Label(lrow, text="LoRA", style="Card.TLabel", font=self._f(11, True),
                  width=5).pack(side="left")
        self.lora_var = tk.StringVar(value=self.settings.get("drawthings", "lora", "") or "사용 안 함")
        self.lora_box = ttk.Combobox(lrow, textvariable=self.lora_var, width=12,
                                     values=self._lora_values())
        self.lora_box.pack(side="left", fill="x", expand=True)
        self.lora_box.bind("<<ComboboxSelected>>", lambda e: self._on_lora())
        ttk.Button(lrow, text="🧩 추천 LoRA", style="Small.TButton",
                   command=self.show_lora_catalog).pack(side="left", padx=(4, 0))

        # 스텝 · CFG + 자동 설정
        arow = ttk.Frame(c1, style="Card.TFrame")
        arow.pack(fill="x", pady=(6, 0))
        self.auto_var = tk.BooleanVar(value=self.settings.get_bool("drawthings", "auto_model_settings", True))
        ttk.Checkbutton(arow, text="모델 맞춤 자동 설정", variable=self.auto_var,
                        command=self._on_auto_settings).pack(side="left")
        ttk.Label(arow, text="스텝", style="CardMuted.TLabel").pack(side="left", padx=(8, 2))
        self.steps_var = tk.StringVar(value=str(self.settings.get_int("drawthings", "steps", 24)))
        ttk.Spinbox(arow, from_=1, to=60, width=4, textvariable=self.steps_var,
                    command=self._on_numbers).pack(side="left")
        ttk.Label(arow, text="CFG", style="CardMuted.TLabel").pack(side="left", padx=(6, 2))
        self.cfg_var = tk.StringVar(value=str(self.settings.get_float("drawthings", "cfg", 5.5)))
        ttk.Spinbox(arow, from_=0.5, to=20.0, increment=0.5, width=4, textvariable=self.cfg_var,
                    command=self._on_numbers).pack(side="left")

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
        head.pack(fill="x", padx=6, pady=(8, 2))
        row1 = ttk.Frame(head)
        row1.pack(fill="x")
        ttk.Label(row1, text="스토리보드", style="H1.TLabel",
                  font=self._f(15, True)).pack(side="left")
        row2 = ttk.Frame(head)
        row2.pack(fill="x", pady=(4, 2))
        ttk.Button(row2, text="📋 템플릿", style="Help.TButton",
                   command=self.show_templates).pack(side="left")
        ttk.Button(row2, text="📂 불러오기", style="Small.TButton",
                   command=self.open_project).pack(side="left", padx=(6, 0))
        ttk.Button(row2, text="💾 저장", style="Small.TButton",
                   command=self.save_project).pack(side="left", padx=(6, 0))
        self.total_label = ttk.Label(row2, text="0장 · 0.0초", style="Muted.TLabel")
        self.total_label.pack(side="right")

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
        ttk.Button(bottom, text="✍ 이 장면을 글로 다시 만들기", style="Small.TButton",
                   command=self.regenerate_scene).pack(fill="x", pady=(0, 6))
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

        # ── 화면 움직임 · 음량 평준화 (v1.1.0)
        row5 = ttk.Frame(box, style="Panel.TFrame")
        row5.pack(fill="x", pady=(0, 6))
        ttk.Label(row5, text="화면 움직임", style="Panel.TLabel", font=self._f(11, True)).pack(side="left", padx=(0, 6))
        self.motion_var = tk.StringVar(value=MOTIONS.get(self.project.motion, MOTIONS[DEFAULT_MOTION]))
        self.motion_box = ttk.Combobox(row5, textvariable=self.motion_var, state="readonly", width=14,
                                       values=list(MOTIONS.values()))
        self.motion_box.pack(side="left")
        self.motion_box.bind("<<ComboboxSelected>>", lambda e: self._on_motion())

        row6 = ttk.Frame(box, style="Panel.TFrame")
        row6.pack(fill="x", pady=(0, 6))
        self.norm_var = tk.BooleanVar(value=bool(self.project.normalize_audio))
        ttk.Checkbutton(row6, text="음량 평준화 (-16 LUFS)", variable=self.norm_var,
                        command=self._on_normalize).pack(side="left")
        self.audio_hint = ttk.Label(row6, text="", style="Muted.TLabel")
        self.audio_hint.pack(side="left", padx=(6, 0))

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
                elif kind == "conn_state":
                    self._apply_state(payload)
                elif kind == "conn_verbose":
                    st = payload
                    if not st.ok and st.error:
                        self._set_conn(False, st.error)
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
                elif kind == "tpl_progress":
                    p, msg = payload
                    self.order_hint.configure(text=f"템플릿 준비 {int(p * 100)}% — {msg}")
                    self.make_bar.pack(fill="x", pady=(6, 0))
                    self.make_bar.configure(value=max(0, min(100, p * 100)))
                elif kind == "tpl_done":
                    self._template_done(payload)
                elif kind == "tpl_error":
                    self._template_busy = False
                    self.busy = False
                    self.order_hint.configure(text="템플릿을 만들지 못했습니다")
                    messagebox.showerror("템플릿", payload, parent=self.root)
        except queue.Empty:
            pass
        self.root.after(120, self._poll)

    def _note_render(self, text: str) -> None:
        self.render_note.configure(text=text)

    # ------------------------------------------------------ 연결 확인
    def _sampler_values(self) -> list[str]:
        vals = list(SAMPLER_CHOICES)
        for s in self._samplers:
            if s not in vals:
                vals.append(s)
        return vals

    def _lora_values(self) -> list[str]:
        vals = ["사용 안 함"]
        for name in self._loras:
            if name and name not in vals:
                vals.append(name)
        for info in lora_catalog.catalog():
            if info.trigger not in vals:
                vals.append(info.trigger)
        return vals

    def check_connection(self) -> None:
        self._set_conn(False, "확인 중…", color=MUTED)
        self.conn_note.configure(text="Draw Things 에 물어보는 중… (모델 · LoRA 목록까지)")
        self._probe(verbose=True)

    def refresh_models(self) -> None:
        self.conn_note.configure(text="작업 모델 · LoRA 목록을 새로 읽는 중…")
        self._probe(verbose=True)

    def _probe(self, verbose: bool = False) -> None:
        url = self.settings.get("drawthings", "url") or "http://127.0.0.1:7860"

        def work():
            client = DrawThingsClient(url)
            st = client.probe(timeout=8.0)
            self.queue.put(("conn_state", st))
            if verbose and not st.ok:
                self.queue.put(("conn_verbose", st))

        threading.Thread(target=work, daemon=True).start()

    def _apply_state(self, st: ServerState) -> None:
        self.dt_state = st
        self.connected = bool(st.ok)
        if st.ok:
            self.conn_badge.configure(text="●  연결됨", foreground=OK)
            note = st.message
            if st.current_model and not (self.model_var.get() or "").strip():
                self.model_var.set(st.current_model)
                self._on_model()          # 모델에 맞는 스텝·CFG·해상도까지 맞춘다
            if not st.has_models():
                note += "\n아직 모델이 없습니다 — Draw Things → Models 에서 모델을 먼저 내려받으세요."
            self.conn_note.configure(text=note)
        else:
            self.conn_badge.configure(text="●  연결 안 됨", foreground=BAD)
            msg = st.message or ""
            if len(msg) > 220:
                msg = msg[:220] + "…"
            self.conn_note.configure(
                text=(msg + "\n\nDraw Things → 설정 → [HTTP API Server] 를 켜고 다시 확인해 주세요.").strip())
        if st.models:
            self._models = list(st.models)
            self._save_cache("models_cache", self._models)
            self.model_box.configure(values=self._models)
        if st.loras:
            self._loras = list(st.loras)
            self._save_cache("loras_cache", self._loras)
            self.lora_box.configure(values=self._lora_values())
        if st.samplers:
            self._samplers = list(st.samplers)
            self.sampler_box.configure(values=self._sampler_values())

    def _set_conn(self, ok: bool, msg: str, color: str | None = None) -> None:
        self.connected = bool(ok)
        if ok:
            self.conn_badge.configure(text="●  연결됨", foreground=OK)
            self.conn_note.configure(text=msg or "AI 모래 그림을 만들 수 있습니다.")
        else:
            self.conn_badge.configure(text="●  연결 안 됨", foreground=color or BAD)
            note = msg or "Draw Things → 설정 → HTTP API Server 를 켜 주세요."
            if len(note) > 220:
                note = note[:220] + "…"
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

    # ------------------------------------------- 작업 모델 · 해상도 · 샘플러
    def _on_model(self, save_only: bool = False) -> None:
        model = (self.model_var.get() or "").strip()
        self.settings.set("drawthings", "model", model)
        self.settings.save()
        if save_only:
            return
        self._apply_model_profile()
        if not model:
            self.conn_note.configure(text="모델을 비우면 Draw Things 에서 고른 모델을 그대로 씁니다.")

    def _apply_model_profile(self) -> None:
        """'모델 맞춤 자동 설정' 이 켜져 있으면 모델에 맞는 스텝·CFG·해상도를 적용."""
        model = (self.model_var.get() or "").strip()
        if not model or not self.auto_var.get():
            self._update_size_hint()
            return
        prof = model_profile(model)
        self.steps_var.set(str(prof.steps))
        self.cfg_var.set(f"{prof.cfg:g}")
        self.res_var.set(size_preset(prof.preset)["label"])
        self.settings.set("drawthings", "steps", prof.steps)
        self.settings.set("drawthings", "cfg", f"{prof.cfg:g}")
        self.settings.set("drawthings", "resolution", prof.preset)
        self.settings.save()
        self.conn_note.configure(text=f"{prof.label} 권장값 적용 — {prof.note}")
        self._update_size_hint()

    def _on_auto_settings(self) -> None:
        self.settings.set("drawthings", "auto_model_settings", "1" if self.auto_var.get() else "0")
        self.settings.save()
        if self.auto_var.get():
            self._apply_model_profile()
        else:
            self.conn_note.configure(text="자동 설정 끔 — 스텝·CFG·해상도를 직접 고릅니다.")

    def _on_resolution(self) -> None:
        key = size_preset_key(self.res_var.get())
        self.settings.set("drawthings", "resolution", key)
        self.settings.save()
        self._update_size_hint()

    def _on_sampler(self) -> None:
        val = (self.sampler_var.get() or "").strip()
        self.settings.set("drawthings", "sampler", "" if val == "Draw Things 기본값" else val)
        self.settings.save()

    def _on_lora(self) -> None:
        val = (self.lora_var.get() or "").strip()
        self.settings.set("drawthings", "lora", "" if val == "사용 안 함" else val)
        self.settings.save()

    def _on_numbers(self) -> None:
        try:
            self.settings.set("drawthings", "steps", int(float(self.steps_var.get())))
        except Exception:
            pass
        try:
            self.settings.set("drawthings", "cfg", float(self.cfg_var.get()))
        except Exception:
            pass
        self.settings.save()

    def _update_size_hint(self) -> None:
        try:
            p = self._ai_params()
            self.conn_note.configure(text=f"생성 크기 {p['width']}×{p['height']} · 스텝 {p['steps']} · CFG {p['cfg']:g}")
        except Exception:
            pass

    def _ai_params(self) -> dict:
        """지금 설정으로 만들 때 쓸 크기·스텝·CFG·모델·샘플러·LoRA."""
        model = (self.model_var.get() or "").strip()
        res = size_preset_key(self.res_var.get())
        w, h = size_for(self.project.ratio, res, model)
        try:
            steps = int(float(self.steps_var.get()))
        except Exception:
            steps = 24
        try:
            cfg = float(self.cfg_var.get())
        except Exception:
            cfg = 5.5
        sampler = normalize_sampler(self.sampler_var.get() if hasattr(self, "sampler_var") else "")
        lora = (self.lora_var.get() or "").strip() if hasattr(self, "lora_var") else ""
        return {"width": int(w), "height": int(h), "steps": max(1, steps),
                "cfg": max(0.1, cfg), "model": model, "sampler": sampler,
                "lora": "" if lora == "사용 안 함" else lora,
                "lora_weight": self.settings.get_float("drawthings", "lora_weight", 0.8)}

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
        ai = self._ai_params()

        def work():
            try:
                if use_ai:
                    self.queue.put(("mkstatus", "Draw Things 에서 다시 그리는 중… (모델에 따라 1~3분)"))
                    st = self.client.probe(timeout=6.0)
                    if not st.ok:
                        self.queue.put(("mkstatus", "Draw Things 가 꺼져 있어 자체 변환으로 만듭니다."))
                        use_local = True
                    else:
                        use_local = False
                    if not use_local:
                        p = se.preset(preset_key)
                        prompt = p["prompt"]
                        if ai["lora"]:
                            prompt = pr.apply_lora(prompt, ai["lora"], ai["lora_weight"])
                        img = Image.open(src).convert("RGB")
                        out = self.client.img2img(
                            img, prompt, p["negative"], width=ai["width"], height=ai["height"],
                            steps=ai["steps"], cfg_scale=ai["cfg"],
                            strength=self.settings.get_float("drawthings", "strength", 0.55),
                            sampler=ai["sampler"], model=ai["model"],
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
        """전용 '글로 만들기' 창을 열어 추천 프롬프트·모델·스타일을 골라 만든다."""
        if self.busy:
            return
        if self.mode_var.get() != "ai":
            self.mode_var.set("ai")
        dlg = MakeFromTextDialog(self, self.root)
        self.root.wait_window(dlg.win)
        req = dlg.result
        if not req or not req.get("prompt"):
            return
        self._start_txt2img(req)

    def _start_txt2img(self, req: dict) -> None:
        self.busy = True
        self.make_bar.pack(fill="x", pady=(6, 0))
        self.make_bar.configure(value=5)
        self.make_note.configure(text="Draw Things 에 그림을 부탁하는 중… (모델에 따라 1~3분)")
        size = RATIOS.get(self.project.ratio, RATIOS[DEFAULT_RATIO])
        ai = self._ai_params()
        for k in ("width", "height", "steps", "cfg", "model", "sampler"):
            if req.get(k) not in (None, ""):
                ai[k] = req[k]
        prompt = req["prompt"]
        negative = req.get("negative") or pr.build_negative(req.get("style") or pr.DEFAULT_STYLE)
        preset_key = req.get("preset") or self._selected_preset_key()

        def work():
            try:
                st = self.client.probe(timeout=6.0)
                if not st.ok:
                    self.queue.put(("error",
                                    "Draw Things 가 켜져 있지 않습니다.\n\n"
                                    "Draw Things → ⚙ 설정 → [HTTP API Server] 를 켜고 다시 시도해 주세요.\n"
                                    "사진으로는 [✨ 모래 그림 만들기] 의 '자체 변환'을 쓰면 됩니다.\n\n"
                                    + (st.message or "")))
                    return
                if not st.current_model and not ai["model"]:
                    self.queue.put(("mkstatus", "Draw Things 에 모델이 선택되지 않았습니다 — 목록을 읽는 중…"))
                img = self.client.txt2img(
                    prompt, negative, width=ai["width"], height=ai["height"],
                    steps=ai["steps"], cfg_scale=ai["cfg"],
                    sampler=ai["sampler"], model=ai["model"])
                self.queue.put(("mkprogress", 80))
                layers = se.analyze(img, size, "landscape" if preset_key != "portrait" else "portrait")
                final = self._match_canvas(layers.image(outline=0.55, tone_amt=0.75, bloom=0.2), size)
                path = self._save_sand(final)
                self.queue.put(("sand_done", (path, "", False)))
            except DrawThingsError as e:
                self.queue.put(("error", "Draw Things 로 만들지 못했습니다.\n\n" + e.full()))
            except Exception as e:
                self.queue.put(("error", f"글로 그림을 만들지 못했습니다.\n{e}"))
            finally:
                self.busy = False

        threading.Thread(target=work, daemon=True).start()

    def regenerate_scene(self) -> None:
        """고른 장면의 추천 프롬프트로 [글로 만들기] 를 열어 그 장면만 새로 그린다."""
        sc = self.selected_scene()
        if sc is None:
            messagebox.showinfo("장면을 고르세요",
                                "스토리보드에서 바꿀 장면 카드를 먼저 눌러 주세요.", parent=self.root)
            return
        if self.busy:
            return
        if self.mode_var.get() != "ai":
            self.mode_var.set("ai")
        dlg = MakeFromTextDialog(self, self.root, initial_prompt=sc.name or "",
                                 title="✍ 이 장면 다시 만들기")
        self.root.wait_window(dlg.win)
        req = dlg.result
        if not req or not req.get("prompt"):
            return
        self._pending_scene = self.selected
        self._start_txt2img(req)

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
        idx = getattr(self, "_pending_scene", None)
        if idx is not None:
            self._pending_scene = None
            if 0 <= idx < len(self.project.scenes):
                self.project.scenes[idx].image = path
                if src:
                    self.project.scenes[idx].source = src
                self._thumbs.clear()
                self.selected = idx
                self.refresh_cards()
                self.load_scene_preview()
                self.make_note.configure(text="장면 그림을 새로 그렸습니다 — 미리보기에서 확인하세요.")
                self.order_hint.configure(text="장면 그림을 바꿨습니다. 자막·효과·길이는 그대로입니다.")
                return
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
            if len(name) > 22:
                name = name[:20] + "…"
            extra = f" · {sel.effect_label()} {sel.duration:.1f}초 · {name}"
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
        self.total_label.configure(text=f"{n}장 · {total:.1f}초")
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

    def _on_motion(self) -> None:
        label = self.motion_var.get()
        key = DEFAULT_MOTION
        for k, v in MOTIONS.items():
            if v == label:
                key = k
                break
        self.project.motion = key
        self.settings.set("project", "motion", key)
        self.settings.save()

    def _on_normalize(self) -> None:
        self.project.normalize_audio = bool(self.norm_var.get())
        self.settings.set("project", "normalize_audio", "1" if self.project.normalize_audio else "0")
        self.settings.save()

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
        self._on_motion()
        self._on_normalize()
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
        mode = info.get("audio_mode") or ""
        mode_label = {"loudnorm": "음량 평준화(-16 LUFS)", "dynaudnorm": "음량 평준화(기본)",
                      "plain": "기본 믹스"}.get(mode, "음악 없음")
        if hasattr(self, "audio_hint"):
            self.audio_hint.configure(text=mode_label)
        msg = (f"영상이 완성되었습니다.\n\n{Path(path).name}\n"
               f"{info.get('width')}×{info.get('height')} · {dur:.1f}초 · {size:.1f} MB\n"
               f"음악: {'들어감 — ' + mode_label if info.get('bgm') else '없음'}\n"
               f"움직임: {MOTIONS.get(info.get('motion', 'none'), '없음')}\n\n지금 열어 볼까요?")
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
        self.motion_var.set(MOTIONS.get(proj.motion, MOTIONS[DEFAULT_MOTION]))
        self.norm_var.set(bool(proj.normalize_audio))
        self.bgm_label.configure(text=Path(proj.bgm).name[:26] if proj.bgm else "없음")
        self.fade_in_var.set(f"{proj.fade_in:.1f}")
        self.fade_out_var.set(f"{proj.fade_out:.1f}")
        self.selected = 0 if proj.scenes else -1
        self.refresh_cards()
        self.load_scene_preview()
        self.order_hint.configure(text=f"불러왔습니다: {Path(path).name}")

    # ------------------------------------------------------------ 기타
    def show_manual(self, tab: str | None = None) -> None:
        """📖 사용 설명서 창(탭 6개)을 연다."""
        self._manual_win = manual_mod.show_manual(self.root, family=self.family, tab=tab)

    def show_guide(self) -> None:
        """예전 '⚙ 설정법' 버튼 → 설명서의 ① 탭으로."""
        self.show_manual(tab="drawthings")

    # ---------------------------------------------------------- 템플릿
    def show_templates(self) -> None:
        if self.busy or getattr(self, "_template_busy", False):
            return
        dlg = TemplateDialog(self, self.root)
        self.root.wait_window(dlg.win)
        tpl_key = dlg.result
        if tpl_key:
            self.apply_template(tpl_key)

    def apply_template(self, key: str) -> None:
        tpl_obj = tpl.find(key)
        if tpl_obj is None:
            return
        replace = True
        if self.project.scenes:
            replace = messagebox.askyesno(
                "템플릿 적용",
                f"지금 스토리보드에 장면 {len(self.project.scenes)}개가 있습니다.\n\n"
                f"템플릿 '{tpl_obj.title}' (장면 {tpl_obj.count}개 · {tpl_obj.ratio})을 넣습니다.\n\n"
                f"[예] 지금 장면을 지우고 템플릿으로 바꿉니다\n"
                f"[아니오] 지금 장면 뒤에 이어 붙입니다",
                parent=self.root)
        self._template_busy = True
        self.busy = True
        self.order_hint.configure(text=f"템플릿 '{tpl_obj.title}' 준비 중…")

        def work():
            try:
                size = RATIOS.get(tpl_obj.ratio, RATIOS["9:16"])
                scenes = tpl.build_scenes(tpl_obj, progress=lambda p, m: self.queue.put(("tpl_progress", (p, m))))
                self.queue.put(("tpl_done", (tpl_obj, scenes, replace)))
            except Exception as e:
                self.queue.put(("tpl_error", f"템플릿 그림을 만들지 못했습니다.\n{e}"))

        threading.Thread(target=work, daemon=True).start()

    def _template_done(self, payload) -> None:
        tpl_obj, scenes, replace = payload
        self._template_busy = False
        self.busy = False
        self.make_bar.pack_forget()
        if replace:
            self.project.scenes = list(scenes)
        else:
            self.project.scenes.extend(scenes)
        if self.project.ratio != tpl_obj.ratio:
            self.project.ratio = tpl_obj.ratio
            self.ratio_var.set(tpl_obj.ratio)
            self.settings.set("project", "ratio", tpl_obj.ratio)
            self.settings.save()
        self.selected = 0 if self.project.scenes else -1
        self.refresh_cards()
        self.load_scene_preview()
        self.update_totals()
        self.order_hint.configure(
            text=f"'{tpl_obj.title}' 장면 {len(scenes)}개를 넣었습니다 — [🎬 샌드아트 영상 만들기] 로 바로 렌더링할 수 있습니다.")

    # -------------------------------------------------------- LoRA 카탈로그
    def show_lora_catalog(self) -> None:
        dlg = LoraDialog(self, self.root)
        self.root.wait_window(dlg.win)
        if dlg.applied_trigger:
            self.lora_var.set(dlg.applied_trigger)
            self._on_lora()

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


# ==================================================================== 대화 창
class _Dialog:
    """어두운 테마를 그대로 쓰는 작은 창 도우미."""

    def __init__(self, app: "App", master: tk.Misc, title: str, size: str = "1080x760"):
        self.app = app
        self.family = app.family
        self.result = None
        self.win = tk.Toplevel(master)
        self.win.title(title)
        self.win.configure(bg=BG)
        self.win.geometry(size)
        self.win.minsize(900, 640)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        try:
            self.win.transient(master.winfo_toplevel())
        except Exception:
            pass

    def f(self, size: int = 12, bold: bool = False) -> tuple:
        return (self.family, size, "bold") if bold else (self.family, size)

    def header(self, title: str, sub: str = "") -> None:
        head = tk.Frame(self.win, bg=BG)
        head.pack(fill="x", padx=18, pady=(14, 6))
        tk.Label(head, text=title, bg=BG, fg=FG, font=self.f(17, True)).pack(anchor="w")
        if sub:
            tk.Label(head, text=sub, bg=BG, fg=MUTED, font=self.f(11), justify="left",
                     wraplength=980).pack(anchor="w", pady=(4, 0))
        tk.Frame(self.win, bg=LINE, height=1).pack(fill="x", padx=18, pady=(6, 0))

    def close(self) -> None:
        try:
            self.win.destroy()
        except Exception:
            pass


class MakeFromTextDialog(_Dialog):
    """글 설명 + 추천 프롬프트 + 모델/스타일/LoRA 로 모래 그림 만들기."""

    def __init__(self, app: "App", master: tk.Misc, initial_prompt: str = "",
                 title: str = "✍ 글로 만들기"):
        super().__init__(app, master, f"{title} — {APP_NAME}", "1100x780")
        self.idea = None
        self.initial_prompt = initial_prompt or ""
        self._build()
        self._fill_categories()
        self._select_category(0)
        if self.initial_prompt:
            self.title_label.configure(text="이 장면의 추천 프롬프트")
            self.desc_label.configure(text="템플릿이 넣어 둔 문장입니다. 그대로 만들거나 고쳐서 만드세요.")
            self.prompt_text.delete("1.0", "end")
            self.prompt_text.insert("1.0", self.initial_prompt)

    # ------------------------------------------------------------ 화면
    def _build(self) -> None:
        self.header("✍ 글로 만들기",
                    "추천 프롬프트를 고르면 영어 문장이 자동으로 채워집니다. 마음대로 고쳐도 되고, "
                    "한글로 '모래로 그린 겨울 바다' 처럼 직접 써도 됩니다.")

        top = tk.Frame(self.win, bg=PANEL)
        top.pack(fill="x", padx=16, pady=(10, 6))
        row = tk.Frame(top, bg=PANEL)
        row.pack(fill="x", padx=10, pady=8)

        tk.Label(row, text="작업 모델", bg=PANEL, fg=FG, font=self.f(11, True)).pack(side="left")
        self.model_var = tk.StringVar(value=self.app.model_var.get())
        self.model_box = ttk.Combobox(row, textvariable=self.model_var, width=26,
                                      values=self.app._models)
        self.model_box.pack(side="left", padx=(6, 4))
        self.model_box.bind("<<ComboboxSelected>>", lambda e: self._on_model())

        ttk.Button(row, text="🔄", style="Small.TButton", width=3,
                   command=self._refresh).pack(side="left", padx=(0, 12))

        tk.Label(row, text="해상도", bg=PANEL, fg=FG, font=self.f(11, True)).pack(side="left")
        self.res_var = tk.StringVar(value=self.app.res_var.get())
        ttk.Combobox(row, textvariable=self.res_var, state="readonly", width=16,
                     values=size_preset_choices()).pack(side="left", padx=(6, 12))

        tk.Label(row, text="LoRA", bg=PANEL, fg=FG, font=self.f(11, True)).pack(side="left")
        self.lora_var = tk.StringVar(value=self.app.lora_var.get())
        self.lora_box = ttk.Combobox(row, textvariable=self.lora_var, width=20,
                                     values=self.app._lora_values())
        self.lora_box.pack(side="left", padx=(6, 4))
        ttk.Button(row, text="🧩 추천 LoRA", style="Small.TButton",
                   command=self._open_lora).pack(side="left")

        self.size_note = tk.Label(top, text="", bg=PANEL, fg=MUTED, font=self.f(10), anchor="w")
        self.size_note.pack(fill="x", padx=14, pady=(0, 8))

        body = tk.Frame(self.win, bg=BG)
        body.pack(fill="both", expand=True, padx=16, pady=(4, 6))
        body.columnconfigure(0, weight=0)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)

        # ── 왼쪽: 카테고리 + 추천 프롬프트
        left = tk.Frame(body, bg=PANEL, width=330)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        left.grid_propagate(False)
        tk.Label(left, text="추천 프롬프트", bg=PANEL, fg=ACCENT, font=self.f(13, True)).pack(
            anchor="w", padx=12, pady=(10, 4))
        self.cat_var = tk.StringVar()
        self.cat_box = ttk.Combobox(left, textvariable=self.cat_var, state="readonly", width=30)
        self.cat_box.pack(fill="x", padx=12)
        self.cat_box.bind("<<ComboboxSelected>>", lambda e: self._on_category())
        self.cat_desc = tk.Label(left, text="", bg=PANEL, fg=MUTED, font=self.f(10), justify="left",
                                 wraplength=290, anchor="w")
        self.cat_desc.pack(fill="x", padx=12, pady=(4, 6))
        self.ideas_scroll = ScrollFrame(left, bg=PANEL)
        self.ideas_scroll.pack(fill="both", expand=True, padx=6, pady=(0, 8))

        # ── 오른쪽
        right = tk.Frame(body, bg=PANEL)
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)

        self.title_label = tk.Label(right, text="프롬프트를 고르세요", bg=PANEL, fg=FG,
                                    font=self.f(15, True), anchor="w", justify="left")
        self.title_label.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 0))
        self.desc_label = tk.Label(right, text="", bg=PANEL, fg=MUTED, font=self.f(11),
                                   anchor="w", justify="left", wraplength=660)
        self.desc_label.grid(row=1, column=0, sticky="ew", padx=14, pady=(4, 8))

        tk.Label(right, text="1단계 그림 프롬프트 (영어 · 고쳐도 됩니다)", bg=PANEL, fg=ACCENT,
                 font=self.f(11, True), anchor="w").grid(row=2, column=0, sticky="ew", padx=14)
        self.prompt_text = tk.Text(right, height=6, bg=FIELD, fg=FG, insertbackground=FG,
                                   font=self.f(11), wrap="word", relief="flat", padx=8, pady=6,
                                   highlightthickness=1, highlightbackground=LINE)
        self.prompt_text.grid(row=3, column=0, sticky="ew", padx=14, pady=(4, 8))

        self.motion_head = tk.Frame(right, bg=PANEL)
        self.motion_label = tk.Label(self.motion_head, text="2단계 모션 프롬프트 (I2V — Draw Things 모션 칸)",
                                     bg=PANEL, fg=ACCENT, font=self.f(11, True), anchor="w")
        self.motion_label.pack(side="left")
        self.motion_btn = ttk.Button(self.motion_head, text="📋 모션 복사", style="Small.TButton",
                                     command=self._copy_motion)
        self.motion_btn.pack(side="right")
        self.motion_text = tk.Text(right, height=4, bg="#120e0a", fg="#e8cf9f", font=self.f(11),
                                   wrap="word", relief="flat", padx=8, pady=6,
                                   highlightthickness=1, highlightbackground=LINE)

        tk.Label(right, text="추가 설명 (한글 가능 · 비워도 됩니다)", bg=PANEL, fg=MUTED,
                 font=self.f(10), anchor="w").grid(row=6, column=0, sticky="ew", padx=14, pady=(2, 0))
        self.extra_var = tk.StringVar()
        ttk.Entry(right, textvariable=self.extra_var).grid(row=7, column=0, sticky="ew", padx=14, pady=(2, 10))
        self.extra_var.trace_add("write", lambda *a: self._rebuild())

        srow = tk.Frame(right, bg=PANEL)
        srow.grid(row=8, column=0, sticky="ew", padx=14)
        tk.Label(srow, text="모래 그림 스타일", bg=PANEL, fg=FG, font=self.f(11, True)).pack(side="left")
        self.style_var = tk.StringVar(value=pr.style(
            self.app.settings.get("drawthings", "prompt_style", pr.DEFAULT_STYLE))["label"])
        style_box = ttk.Combobox(srow, textvariable=self.style_var, state="readonly", width=18,
                                 values=pr.style_choices())
        style_box.pack(side="left", padx=(6, 14))
        style_box.bind("<<ComboboxSelected>>", lambda e: self._rebuild())
        self.trigger_var = tk.BooleanVar(
            value=self.app.settings.get_bool("drawthings", "prompt_triggers", False))
        ttk.Checkbutton(srow, text="샌드아트 LoRA 트리거 단어 붙이기", variable=self.trigger_var,
                        command=self._rebuild).pack(side="left")

        self.negative_label = tk.Label(right, text="", bg=PANEL, fg=MUTED, font=self.f(10),
                                       justify="left", anchor="w", wraplength=680)
        self.negative_label.grid(row=9, column=0, sticky="ew", padx=14, pady=(10, 0))

        foot = tk.Frame(self.win, bg=BG)
        foot.pack(fill="x", padx=18, pady=(0, 12))
        ttk.Button(foot, text="✨ 모래 그림 만들기", style="Big.TButton",
                   command=self._accept).pack(side="right")
        ttk.Button(foot, text="닫기", command=self.close).pack(side="right", padx=8)
        tk.Label(foot, text="모델이 준비돼 있어야 합니다 — 안 되면 [📖 사용 설명서] ⑤ 점검표를 보세요.",
                 bg=BG, fg=MUTED, font=self.f(10)).pack(side="left")

    # ------------------------------------------------------- 카테고리·목록
    def _fill_categories(self) -> None:
        self._cats = pr.CATEGORIES
        self.cat_box.configure(values=[f"{c.icon} {c.title}" for c in self._cats])

    def _select_category(self, idx: int) -> None:
        idx = max(0, min(idx, len(self._cats) - 1))
        self.cat_idx = idx
        cat = self._cats[idx]
        self.cat_var.set(f"{cat.icon} {cat.title}")
        self.cat_desc.configure(text=cat.desc)
        for w in self.ideas_scroll.inner.winfo_children():
            w.destroy()
        for idea in cat.ideas:
            row = tk.Frame(self.ideas_scroll.inner, bg=CARD)
            row.pack(fill="x", pady=2, padx=2)
            btn = tk.Button(row, text=idea.title, bg=CARD, fg=FG, font=self.f(11, True),
                            anchor="w", relief="flat", activebackground=CARD_SEL,
                            activeforeground=ACCENT, bd=0, highlightthickness=0, padx=8, pady=4,
                            command=lambda i=idea: self._choose(i))
            btn.pack(fill="x")
            lbl = tk.Label(row, text=idea.desc, bg=CARD, fg=MUTED, font=self.f(9), justify="left",
                           anchor="w", wraplength=270)
            lbl.pack(fill="x", padx=9, pady=(0, 5))
            lbl.bind("<Button-1>", lambda e, i=idea: self._choose(i))
        self.ideas_scroll.to_top()

    def _on_category(self) -> None:
        label = self.cat_var.get()
        for i, c in enumerate(self._cats):
            if label.endswith(c.title):
                self._select_category(i)
                return

    # ------------------------------------------------------------ 프롬프트
    def _choose(self, idea) -> None:
        self.idea = idea
        self.title_label.configure(text=idea.title)
        self.desc_label.configure(text=idea.desc)
        has_motion = bool(idea.motion)
        if has_motion:
            self.motion_head.grid(row=4, column=0, sticky="ew", padx=14, pady=(0, 2))
            self.motion_text.grid(row=5, column=0, sticky="ew", padx=14, pady=(2, 2))
            self.motion_text.configure(state="normal")
            self.motion_text.delete("1.0", "end")
            self.motion_text.insert("1.0", idea.motion)
            self.motion_text.configure(state="disabled")
        else:
            for w in (self.motion_head, self.motion_text):
                w.grid_remove()
        self._rebuild()

    def _style_key(self) -> str:
        return pr.style_key(self.style_var.get())

    def _rebuild(self) -> None:
        style_key = self._style_key()
        lora = (self.lora_var.get() or "").strip()
        lora = "" if lora == "사용 안 함" else lora
        info = lora_catalog.find(lora) if lora else None
        triggers = [info.trigger] if (info and self.trigger_var.get()) else []
        prompt = pr.build_prompt(self.extra_var.get(), style_key, self.idea, triggers, lora,
                                 self.app.settings.get_float("drawthings", "lora_weight", 0.8))
        self.prompt_text.delete("1.0", "end")
        self.prompt_text.insert("1.0", prompt)
        neg = pr.build_negative(style_key, motion=bool(self.idea and self.idea.motion))
        self.negative_label.configure(text="제외(Negative): " + neg)
        self._update_size_note()

    def _update_size_note(self) -> None:
        model = (self.model_var.get() or "").strip()
        prof = model_profile(model)
        key = size_preset_key(self.res_var.get())
        w, h = size_for(self.app.project.ratio, key, model)
        steps, cfg = prof.steps, prof.cfg
        if not self.app.auto_var.get():
            steps = self.app.settings.get_int("drawthings", "steps", 24)
            cfg = self.app.settings.get_float("drawthings", "cfg", 5.5)
        self.size_note.configure(
            text=(f"{self.app.project.ratio} · {w}×{h} · 스텝 {steps} · CFG {cfg:g}  —  "
                  f"{prof.label} 권장값" + ("" if self.app.auto_var.get() else " (자동 설정 꺼짐)")))

    def _on_model(self) -> None:
        self.app.model_var.set(self.model_var.get())
        self.app._on_model()
        self._update_size_note()

    def _copy_motion(self) -> None:
        text = self.motion_text.get("1.0", "end").strip()
        if not text:
            return
        self.win.clipboard_clear()
        self.win.clipboard_append(text)
        self.motion_btn.configure(text="📋 복사됨!")

    def _open_lora(self) -> None:
        dlg = LoraDialog(self.app, self.win)
        self.win.wait_window(dlg.win)
        if dlg.applied_trigger:
            self.lora_var.set(dlg.applied_trigger)
            self.app.lora_var.set(dlg.applied_trigger)
            self.app._on_lora()
            self.lora_box.configure(values=self.app._lora_values())
            self._rebuild()

    def _refresh(self) -> None:
        self.size_note.configure(text="Draw Things 에서 모델·LoRA 목록을 읽는 중…")

        def work():
            st = DrawThingsClient(self.app.settings.get("drawthings", "url")).probe(timeout=8.0)
            self.win.after(0, lambda: self._on_refreshed(st))

        threading.Thread(target=work, daemon=True).start()

    def _on_refreshed(self, st: ServerState) -> None:
        self.app._apply_state(st)
        if st.models:
            self.model_box.configure(values=st.models)
            if not (self.model_var.get() or "").strip():
                self.model_var.set(st.current_model or st.models[0])
        if st.loras:
            self.lora_box.configure(values=self.app._lora_values())
        self.size_note.configure(text=st.message if st.ok else "연결 안 됨 — Draw Things 와 HTTP API Server 를 확인하세요.")
        self._update_size_note()

    # ------------------------------------------------------------- 결과
    def _accept(self) -> None:
        prompt = self.prompt_text.get("1.0", "end").strip()
        if not prompt:
            messagebox.showinfo("프롬프트가 비었습니다", "추천 프롬프트를 고르거나 직접 설명을 적어 주세요.",
                                parent=self.win)
            return
        style_key = self._style_key()
        model = (self.model_var.get() or "").strip()
        prof = model_profile(model)
        key = size_preset_key(self.res_var.get())
        w, h = size_for(self.app.project.ratio, key, model)
        if self.app.auto_var.get():
            steps, cfg = prof.steps, prof.cfg
        else:
            steps = self.app.settings.get_int("drawthings", "steps", 24)
            cfg = self.app.settings.get_float("drawthings", "cfg", 5.5)
        lora = (self.lora_var.get() or "").strip()
        self.app.settings.set("drawthings", "prompt_style", style_key)
        self.app.settings.set("drawthings", "prompt_triggers", "1" if self.trigger_var.get() else "0")
        self.app.settings.set("drawthings", "model", model)
        self.app.settings.set("drawthings", "resolution", key)
        self.app.settings.save()
        self.result = {
            "prompt": prompt,
            "negative": pr.build_negative(style_key, motion=bool(self.idea and self.idea.motion)),
            "style": style_key,
            "model": model,
            "width": w, "height": h, "steps": steps, "cfg": cfg,
            "sampler": normalize_sampler(self.app.sampler_var.get()),
            "lora": "" if lora == "사용 안 함" else lora,
            "preset": (self.idea.preset if self.idea else self.app._selected_preset_key()),
            "title": (self.idea.title if self.idea else ""),
        }
        self.close()


class TemplateDialog(_Dialog):
    """완성형 스토리보드 5종 고르기."""

    def __init__(self, app: "App", master: tk.Misc):
        super().__init__(app, master, f"📋 스토리보드 템플릿 — {APP_NAME}", "960x720")
        self.header("📋 스토리보드 템플릿",
                    "고르면 장면 그림·자막·효과·길이가 한 번에 채워집니다. 그림은 앱이 직접 그리므로 "
                    "사진이나 Draw Things 없이도 바로 [🎬 영상 만들기] 가 됩니다.")
        sf = ScrollFrame(self.win, bg=BG)
        sf.pack(fill="both", expand=True, padx=16, pady=(10, 6))
        for t in tpl.templates():
            card = tk.Frame(sf.inner, bg=CARD, highlightthickness=1, highlightbackground=LINE)
            card.pack(fill="x", pady=5, padx=2)
            body = tk.Frame(card, bg=CARD)
            body.pack(fill="x", padx=14, pady=10)
            head = tk.Frame(body, bg=CARD)
            head.pack(fill="x")
            tk.Label(head, text=t.title, bg=CARD, fg=FG, font=self.f(14, True)).pack(side="left")
            tk.Label(head, text=f"  {t.ratio} · 장면 {t.count}개 · {t.total():.1f}초",
                     bg=CARD, fg=ACCENT, font=self.f(11, True)).pack(side="left")
            ttk.Button(head, text="이 템플릿 넣기", style="Accent.TButton",
                       command=lambda k=t.key: self._pick(k)).pack(side="right")
            tk.Label(body, text=t.desc, bg=CARD, fg=FG, font=self.f(11), anchor="w",
                     justify="left", wraplength=700).pack(fill="x", pady=(6, 0))
            tk.Label(body, text=f"쓰는 곳: {t.use}   ·   자막: " +
                     " / ".join(s.subtitle for s in t.scenes if s.subtitle),
                     bg=CARD, fg=MUTED, font=self.f(10), anchor="w", justify="left",
                     wraplength=700).pack(fill="x", pady=(3, 0))
        foot = tk.Frame(self.win, bg=BG)
        foot.pack(fill="x", padx=18, pady=(0, 10))
        tk.Label(foot, text="넣은 뒤 카드에서 효과·길이·자막을 고치거나, 장면만 [✍ 글로 만들기] 로 바꿀 수 있습니다.",
                 bg=BG, fg=MUTED, font=self.f(10)).pack(side="left")
        ttk.Button(foot, text="닫기", command=self.close).pack(side="right")

    def _pick(self, key: str) -> None:
        self.result = key
        self.close()


class LoraDialog(_Dialog):
    """추천 샌드아트 LoRA — 페이지 열기 · 직접 내려받기 · 트리거 적용."""

    def __init__(self, app: "App", master: tk.Misc):
        super().__init__(app, master, f"🧩 추천 샌드아트 LoRA — {APP_NAME}", "1000x740")
        self.applied_trigger = ""
        self.header("🧩 추천 샌드아트 LoRA",
                    "모래 질감을 확실히 살려 주는 LoRA 3종입니다. [🌐 모델 페이지 열기] 로 받거나, "
                    "직접 주소가 있는 것은 [⬇ 직접 다운로드] 로 내려받아 Draw Things 에 Import 하세요.")
        sf = ScrollFrame(self.win, bg=BG)
        sf.pack(fill="both", expand=True, padx=16, pady=(10, 6))
        for info in lora_catalog.catalog():
            card = tk.Frame(sf.inner, bg=CARD, highlightthickness=1, highlightbackground=LINE)
            card.pack(fill="x", pady=5, padx=2)
            body = tk.Frame(card, bg=CARD)
            body.pack(fill="x", padx=14, pady=10)
            tk.Label(body, text=info.name, bg=CARD, fg=FG, font=self.f(14, True)).pack(anchor="w")
            tk.Label(body, text=f"{info.repo}  ·  기반 {info.base}  ·  트리거 '{info.trigger}'  ·  "
                                f"가중치 {info.weight}  ·  {info.size_hint}",
                     bg=CARD, fg=ACCENT, font=self.f(10, True), anchor="w", justify="left",
                     wraplength=900).pack(anchor="w", pady=(3, 2))
            tk.Label(body, text=info.use, bg=CARD, fg=MUTED, font=self.f(10), anchor="w",
                     justify="left", wraplength=900).pack(anchor="w")
            btns = tk.Frame(body, bg=CARD)
            btns.pack(fill="x", pady=(8, 0))
            ttk.Button(btns, text="🌐 모델 페이지 열기", style="Small.TButton",
                       command=lambda i=info: webbrowser.open(i.page_url)).pack(side="left")
            dl = ttk.Button(btns, text="⬇ 직접 다운로드", style="Small.TButton",
                            command=lambda i=info: self._download(i))
            dl.pack(side="left", padx=6)
            if not info.can_download:
                dl.state(["disabled"])
            ttk.Button(btns, text="✨ 트리거 적용 & 선택", style="Small.TButton",
                       command=lambda i=info: self._apply(i)).pack(side="left", padx=6)
            if not info.can_download:
                tk.Label(btns, text="Civitai 는 페이지에서 'Draw Things' 원클릭 Import 를 쓰세요",
                         bg=CARD, fg=MUTED, font=self.f(9)).pack(side="left", padx=8)

        bottom = tk.Frame(self.win, bg=PANEL)
        bottom.pack(fill="x", padx=16, pady=(0, 6))
        self.status = tk.Label(bottom, text=lora_catalog.import_guide(""), bg=PANEL, fg=MUTED,
                               font=self.f(10), justify="left", anchor="w", wraplength=940)
        self.status.pack(fill="x", padx=10, pady=(8, 4))
        self.bar = ttk.Progressbar(bottom, mode="determinate", maximum=100)
        self.bar.pack(fill="x", padx=10, pady=(0, 8))

        foot = tk.Frame(self.win, bg=BG)
        foot.pack(fill="x", padx=18, pady=(0, 10))
        tk.Label(foot, text="내려받은 파일은 .safetensors 그대로 두세요. 모델 폴더로 옮기면 Draw Things 가 못 찾을 수 있습니다.",
                 bg=BG, fg=MUTED, font=self.f(10)).pack(side="left")
        ttk.Button(foot, text="닫기", command=self.close).pack(side="right")

    def _apply(self, info) -> None:
        self.applied_trigger = info.trigger
        self.app.lora_var.set(info.trigger)
        self.app._on_lora()
        messagebox.showinfo(
            "트리거 적용",
            f"LoRA '{info.name}' 의 트리거 '{info.trigger}' 를 골랐습니다.\n\n"
            f"· 왼쪽 'LoRA' 칸과 '글로 만들기' 창에 이 이름이 들어갑니다.\n"
            f"· 프롬프트 맨 앞에 '{info.trigger}' 가 붙고, 끝에 <lora:…> 태그가 붙습니다.\n"
            f"· 가중치는 {info.weight} 에서 시작하세요.\n\n"
            + lora_catalog.import_guide(""),
            parent=self.win)

    def _download(self, info) -> None:
        start = Path.home() / "Downloads"
        init = str(start if start.exists() else config.base_dir())
        folder = filedialog.askdirectory(title=f"{info.name} 내려받을 폴더", initialdir=init,
                                         parent=self.win)
        if not folder:
            return
        self.status.configure(text=f"{info.name} 내려받는 중… ({info.size_hint})")
        self.bar.configure(value=0)

        def prog(got: int, total: int) -> None:
            pct = (got / total * 100) if total else 0
            self.win.after(0, lambda: self._progress(got, total, pct))

        def work():
            try:
                path = lora_catalog.download(info, folder, progress=prog)
                self.win.after(0, lambda: self._done(path))
            except Exception as e:
                self.win.after(0, lambda: self._failed(str(e)))

        threading.Thread(target=work, daemon=True).start()

    def _progress(self, got: int, total: int, pct: float) -> None:
        if total:
            self.bar.configure(value=max(0, min(100, pct)))
            self.status.configure(text=f"내려받는 중… {got / (1024 * 1024):.1f}MB / "
                                       f"{total / (1024 * 1024):.1f}MB ({pct:.0f}%)")
        else:
            self.status.configure(text=f"내려받는 중… {got / (1024 * 1024):.1f}MB")

    def _done(self, path: Path) -> None:
        self.bar.configure(value=100)
        self.status.configure(text=f"내려받기 완료: {path}\n" + lora_catalog.import_guide(path))
        try:
            config.open_folder(path.parent)
        except Exception:
            pass
        messagebox.showinfo("LoRA 내려받기 완료",
                            f"{path.name} 을(를) 내려받았습니다.\n\n" + lora_catalog.import_guide(path),
                            parent=self.win)

    def _failed(self, msg: str) -> None:
        self.bar.configure(value=0)
        self.status.configure(text="내려받지 못했습니다 — " + msg)
        messagebox.showerror("LoRA 내려받기", msg, parent=self.win)


def run() -> int:
    root = tk.Tk()
    App(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
