# 함께 쓰는 오픈소스

샌드아트 스튜디오는 아래 오픈소스를 사용합니다. 각 라이선스 전문을 함께 넣어 두었습니다.

| 이름 | 쓰는 곳 | 라이선스 |
| --- | --- | --- |
| NumPy | 모래 변환 계산 | BSD 3-Clause |
| Pillow | 그림 처리·자막 | MIT-CMU (HPND) |
| FFmpeg (macOS arm64 정적 빌드) | 영상 합성(MP4) | LGPL/GPL — 아래 설명 참고 |

## FFmpeg

영상 합성에 FFmpeg(eugeneware/ffmpeg-static 의 darwin-arm64 빌드)을 앱 안에 함께 넣어
배포합니다. FFmpeg 은 LGPL 2.1 이상(빌드에 따라 GPL) 라이선스이며, 라이선스 전문과
빌드 출처는 `ffmpeg_LICENSE.txt` 에 있습니다. 앱은 FFmpeg 을 별도 프로그램으로 실행만 하며,
FFmpeg 코드를 수정하지 않았습니다.
