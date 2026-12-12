#!/bin/bash
# 샌드아트 스튜디오 — 맥에서 직접 .dmg 를 만드는 스크립트
#
#   Finder 에서 이 파일을 두 번 누르면 됩니다. (macOS · Apple Silicon)
#   만드는 데 3~8분쯤 걸리고, 끝나면 바탕화면에
#   SandArt-Studio-1.0.0-macOS-arm64.dmg 가 생깁니다.
#
# 준비물: Xcode 명령줄 도구(xcode-select --install) · 인터넷 연결

set -u
cd "$(dirname "$0")" || exit 1

VERSION="1.0.0"
FFMPEG_TAG="b6.1.1"
LOG="mac_build.log"
say() { printf "\n▶ %s\n" "$1"; }
die() { printf "\n✖ %s\n\n자세한 내용은 %s 를 열어 보세요.\n" "$1" "$LOG"; read -r -p "엔터를 누르면 닫힙니다…" _; exit 1; }

echo "샌드아트 스튜디오 — 맥 빌드 (v$VERSION)" | tee "$LOG"

say "1/8 맥 확인"
[ "$(uname)" = "Darwin" ] || die "이 스크립트는 맥에서만 됩니다."
ARCH="$(uname -m)"
echo "  아키텍처: $ARCH"
if [ "$ARCH" != "arm64" ]; then
  die "Apple Silicon(M1~M4) 맥에서만 빌드할 수 있습니다. (지금: $ARCH)"
fi
command -v xcode-select >/dev/null && xcode-select -p >/dev/null 2>&1 || die "Xcode 명령줄 도구가 필요합니다. 터미널에서 'xcode-select --install' 을 먼저 실행해 주세요."

say "2/8 파이썬 확인"
PY="$(command -v python3 || true)"
[ -n "$PY" ] || die "python3 를 찾지 못했습니다."
"$PY" -c 'import sys; print("  python", sys.version.split()[0])' || die "파이썬이 정상이 아닙니다."

say "3/8 작업 공간 준비 (.venv)"
[ -d .venv ] || "$PY" -m venv .venv || die "가상 환경을 만들지 못했습니다."
# shellcheck disable=SC1091
. .venv/bin/activate || die "가상 환경을 켜지 못했습니다."
python -m pip install --upgrade pip wheel setuptools >>"$LOG" 2>&1 || die "pip 준비 실패"
python -m pip install -r requirements.txt pyinstaller >>"$LOG" 2>&1 || die "라이브러리 설치 실패"

say "4/8 영상 도구(ffmpeg·ffprobe) 내려받기"
mkdir -p tools/ffmpeg
for t in ffmpeg ffprobe; do
  if [ ! -x "tools/ffmpeg/$t" ]; then
    url="https://github.com/eugeneware/ffmpeg-static/releases/download/${FFMPEG_TAG}/${t}-darwin-arm64.gz"
    echo "  내려받기: $url"
    curl -L --fail --retry 3 -o "tools/ffmpeg/${t}.gz" "$url" >>"$LOG" 2>&1 || die "$t 내려받기 실패 (인터넷 연결을 확인해 주세요)"
    gunzip -f "tools/ffmpeg/${t}.gz" || die "$t 압축 풀기 실패"
    chmod +x "tools/ffmpeg/$t"
  fi
done
curl -L --fail -o 오픈소스_라이선스/ffmpeg_LICENSE.txt \
  "https://github.com/eugeneware/ffmpeg-static/releases/download/${FFMPEG_TAG}/darwin-arm64.LICENSE" >>"$LOG" 2>&1 || true

say "5/8 아이콘 만들기"
rm -rf icon.iconset && mkdir icon.iconset
for s in 16 32 64 128 256 512 1024; do
  sips -z $s $s assets/icon.png --out "icon.iconset/icon_${s}x${s}.png" >/dev/null || die "아이콘 변환 실패"
done
cp icon.iconset/icon_32x32.png   icon.iconset/icon_16x16@2x.png
cp icon.iconset/icon_64x64.png   icon.iconset/icon_32x32@2x.png
cp icon.iconset/icon_256x256.png icon.iconset/icon_128x128@2x.png
cp icon.iconset/icon_512x512.png icon.iconset/icon_256x256@2x.png
cp icon.iconset/icon_1024x1024.png icon.iconset/icon_512x512@2x.png
iconutil -c icns icon.iconset -o assets/icon.icns || die "아이콘(.icns) 만들기 실패"

say "6/8 앱 만들기 (PyInstaller)"
rm -rf build dist
python -m PyInstaller --noconfirm --clean SandArt-Studio.spec >>"$LOG" 2>&1 || die "앱 빌드 실패"
[ -d "dist/SandArt-Studio.app" ] || die "앱이 만들어지지 않았습니다."
chmod +x dist/SandArt-Studio.app/Contents/Frameworks/bin/* 2>/dev/null || true

say "7/8 앱이 뜨는지 확인"
export SANDART_SELFTEST="$PWD/_selftest.json"
"dist/SandArt-Studio.app/Contents/MacOS/SandArt-Studio" >/dev/null 2>&1 || true
if [ -f "$SANDART_SELFTEST" ]; then
  python - "$SANDART_SELFTEST" <<'PY' || die "자체 검사에서 문제가 나왔습니다"
import json, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
for k in ("version", "font", "ffmpeg", "ffprobe", "tk", "sand_engine"):
    print(f"  {k}: {d.get(k)}")
bad = [k for k in ("font", "ffmpeg", "ffprobe") if not d.get(k)]
if bad or d.get("sand_engine") is not True:
    print("  문제:", bad)
    sys.exit(1)
PY
fi
rm -f "$SANDART_SELFTEST"

say "8/8 dmg 만들기"
codesign --force --deep --sign - "dist/SandArt-Studio.app" >>"$LOG" 2>&1 || echo "  (임시 서명을 건너뜁니다)"
rm -rf dist_dmg && mkdir dist_dmg
cp -R "dist/SandArt-Studio.app" dist_dmg/
ln -s /Applications dist_dmg/Applications
DMG="$HOME/Desktop/SandArt-Studio-${VERSION}-macOS-arm64.dmg"
rm -f "$DMG"
hdiutil create -volname "SandArt Studio" -srcfolder dist_dmg -ov -format UDZO "$DMG" >>"$LOG" 2>&1 || die "dmg 만들기 실패"

echo
echo "✔ 완성: $DMG"
echo "  dmg 를 열고 SandArt-Studio 를 '응용 프로그램' 으로 끌어다 놓으면 설치 끝입니다."
open -R "$DMG" 2>/dev/null || true
read -r -p "엔터를 누르면 닫힙니다…" _
