# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 빌드 설정 — macOS Apple Silicon(arm64) .app 을 만든다.

    python -m PyInstaller SandArt-Studio.spec --noconfirm --clean

· tools/ffmpeg/ffmpeg · ffprobe 가 있으면 앱 안(Contents/Frameworks/bin)에 함께 넣는다.
· assets 폴더(아이콘·글꼴)는 꾸러미 안 assets 로 들어간다.
"""
from pathlib import Path

ROOT = Path(SPECPATH)          # noqa: F821  (PyInstaller 가 넣어 주는 값)
datas = []
assets = ROOT / "assets"
if assets.is_dir():
    for p in assets.iterdir():
        if p.is_file() and p.suffix.lower() in (".png", ".ttf", ".otf", ".ttc", ".wav", ".txt"):
            datas.append((str(p), "assets"))

binaries = []
ffdir = ROOT / "tools" / "ffmpeg"
for name in ("ffmpeg", "ffprobe"):
    p = ffdir / name
    if p.is_file():
        binaries.append((str(p), "bin"))

icon = str(ROOT / "assets" / "icon.icns") if (ROOT / "assets" / "icon.icns").exists() else None

hiddenimports = ["PIL._tkinter_finder"]

a = Analysis(
    ["app_entry.py"],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["matplotlib", "scipy", "pandas", "pytest", "IPython", "tornado", "notebook"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="SandArt-Studio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    argv_emulation=False,
    
    icon=icon,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="SandArt-Studio",
)

app = None  # (리눅스 검사용: BUNDLE 생략)
# _skip = BUNDLE(
#     coll,
#     name="SandArt-Studio.app",
#     icon=icon,
#     bundle_identifier="com.ju78young.sandartstudio",
#     version="1.0.0",
#     info_plist={
#         "CFBundleName": "샌드아트 스튜디오",
#         "CFBundleDisplayName": "샌드아트 스튜디오",
#         "CFBundleShortVersionString": "1.0.0",
#         "CFBundleVersion": "1.0.0",
#         "NSHighResolutionCapable": True,
#         "NSRequiresAquaSystemAppearance": False,
#         "LSMinimumSystemVersion": "11.0",
#         "NSHumanReadableCopyright": "© 2026 ju78young — MIT License",
#     },
# )
