"""영상 합성 — 장면들을 이어 붙이고, 자막·음악을 얹어 MP4 한 편으로 만든다.

FFmpeg 은 ① 앱 안에 넣은 것 ② imageio-ffmpeg ③ 시스템 것 순서로 찾는다.
장면이 그림이면 Pillow 로 프레임을 그려 FFmpeg 에 파이프로 밀어 넣고,
동영상 클립이면 FFmpeg 이 직접 화면 비율에 맞춰 잘라 쓴다.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Callable

from PIL import Image

from . import config
from .reveal import SceneFrames
from .storyboard import Project, Scene
from .subtitles import render_subtitle

Progress = Callable[[float, str], None]


class RenderError(RuntimeError):
    pass


def _noop(_p: float, _m: str) -> None:
    return None


def ffprobe_info(path: str | Path) -> dict:
    """영상 정보(길이·화면 크기·코덱·소리 유무)."""
    fp = config.find_tool("ffprobe")
    if not fp:
        return {}
    cmd = [fp, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        data = json.loads(out.stdout or "{}")
    except Exception:
        return {}
    info: dict = {"path": str(path), "duration": 0.0, "width": 0, "height": 0,
                  "vcodec": "", "acodec": "", "has_audio": False, "size": 0}
    try:
        fmt = data.get("format", {})
        info["duration"] = float(fmt.get("duration", 0.0))
        info["size"] = int(float(fmt.get("size", 0)))
        for st in data.get("streams", []):
            if st.get("codec_type") == "video" and not info["vcodec"]:
                info["vcodec"] = st.get("codec_name", "")
                info["width"] = int(st.get("width", 0))
                info["height"] = int(st.get("height", 0))
                info["fps"] = st.get("r_frame_rate", "")
            elif st.get("codec_type") == "audio":
                info["has_audio"] = True
                info["acodec"] = st.get("codec_name", "")
    except Exception:
        pass
    return info


def _run(cmd: list[str], stdin_data: bytes | None = None, timeout: int = 1800) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(cmd, input=stdin_data, capture_output=True, timeout=timeout)
    except FileNotFoundError as e:
        raise RenderError(f"FFmpeg 을 찾지 못했습니다: {e}") from e
    except subprocess.TimeoutExpired as e:
        raise RenderError("영상 만드는 시간이 너무 오래 걸려 멈췄습니다.") from e


def _err(res: subprocess.CompletedProcess) -> str:
    msg = (res.stderr or b"").decode("utf-8", "ignore").strip().splitlines()
    return "\n".join(msg[-8:]) if msg else f"FFmpeg 오류(코드 {res.returncode})"


def _project_size(project: Project) -> tuple[int, int]:
    w, h = project.size()
    if w % 2:
        w -= 1
    if h % 2:
        h -= 1
    return w, h


# ------------------------------------------------------------------ 장면 → 클립
def _render_image_clip(scene: Scene, project: Project, out: Path, size: tuple[int, int],
                       progress: Progress, base_p: float, span: float) -> Path:
    ff = config.find_tool("ffmpeg")
    w, h = size
    fps = max(1, int(project.fps))
    target = Image.open(scene.image).convert("RGB") if scene.image else None
    source = Image.open(scene.source).convert("RGB") if scene.source and Path(scene.source).exists() else None
    sub = render_subtitle(scene.subtitle, size)
    sf = SceneFrames(size=size, fps=fps, duration=max(0.5, float(scene.duration)),
                     effect=scene.effect, target=target, source=source,
                     preset=scene.preset or "portrait", subtitle=sub,
                     fade=0.0, motion=project.motion)
    n = sf.count()
    cmd = [ff, "-y", "-hide_banner", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
           "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
           "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for i in range(n):
            img = sf.frame(i)
            if img.size != (w, h):
                img = img.resize((w, h), Image.BILINEAR)
            proc.stdin.write(img.tobytes())
            if i % 5 == 0:
                progress(base_p + span * (i / max(n, 1)), "그림 장면을 그리는 중")
        proc.stdin.close()
    except BrokenPipeError:
        pass
    err = proc.stderr.read() if proc.stderr else b""
    code = proc.wait()
    if code != 0:
        raise RenderError("그림 장면을 영상으로 만들지 못했습니다.\n" + err.decode("utf-8", "ignore")[-600:])
    return out


def _video_motion_filter(motion: str, w: int, h: int, fps: int, dur: float) -> str:
    """비디오 클립에 은은한 줌·패닝을 거는 FFmpeg 필터(없으면 빈 문자열)."""
    if not motion or motion == "none":
        return ""
    n = max(2, int(round(dur * fps)))
    if motion in ("zoom_in", "zoom_out"):
        z = f"1+0.06*on/{n}" if motion == "zoom_in" else f"1.06-0.06*on/{n}"
        return (f"scale={w * 2}:{h * 2}:flags=bicubic,"
                f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                f"d=1:s={w}x{h}:fps={fps}")
    sw, sh = int(w * 1.06) // 2 * 2, int(h * 1.06) // 2 * 2
    expr = ("(iw-ow)*(1-t/{d:.3f})" if motion == "pan_left" else "(iw-ow)*(t/{d:.3f})").format(d=dur)
    return (f"scale={sw}:{sh}:force_original_aspect_ratio=increase,"
            f"crop={w}:{h}:x='{expr}':y='(ih-oh)/2'")


def _render_video_clip(scene: Scene, project: Project, out: Path, size: tuple[int, int],
                       progress: Progress, base_p: float, span: float) -> Path:
    ff = config.find_tool("ffmpeg")
    w, h = size
    fps = max(1, int(project.fps))
    dur = max(0.5, float(scene.duration))
    progress(base_p, "동영상 클립을 맞추는 중")
    base_vf = (f"scale={w}:{h}:force_original_aspect_ratio=increase,"
               f"crop={w}:{h},setsar=1,fps={fps}")
    motion_vf = _video_motion_filter(project.motion, w, h, fps, dur)

    def _encode(vf: str, target: Path) -> subprocess.CompletedProcess:
        cmd = [ff, "-y", "-hide_banner", "-loglevel", "error",
               "-stream_loop", "-1", "-t", f"{dur:.3f}", "-i", str(scene.image),
               "-an", "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
               "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(target)]
        return _run(cmd)

    vf = f"{base_vf},{motion_vf}" if motion_vf else base_vf
    res = _encode(vf, out)
    if (res.returncode != 0 or not out.exists()) and motion_vf:
        # 이 FFmpeg 판이 모션 필터를 모를 수 있다 — 모션 없이 한 번 더
        res = _encode(base_vf, out)
    if res.returncode != 0 or not out.exists():
        raise RenderError("동영상 클립을 쓰지 못했습니다.\n" + _err(res))

    sub = render_subtitle(scene.subtitle, size)
    if sub is None:
        return out
    sub_path = out.with_name(out.stem + "_sub.png")
    sub.save(sub_path)
    out2 = out.with_name(out.stem + "_sub.mp4")
    fade = min(0.5, dur / 4.0)
    filt = (f"[1:v]format=rgba,fade=in:st=0:d={fade:.2f}:alpha=1,"
            f"fade=out:st={max(0.0, dur - fade):.2f}:d={fade:.2f}:alpha=1[s];"
            f"[0:v][s]overlay=0:0:format=auto[v]")
    cmd2 = [ff, "-y", "-hide_banner", "-loglevel", "error", "-i", str(out), "-loop", "1",
            "-t", f"{dur:.3f}", "-i", str(sub_path), "-filter_complex", filt,
            "-map", "[v]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out2)]
    res2 = _run(cmd2)
    if res2.returncode != 0 or not out2.exists():
        return out          # 자막만 못 얹은 경우 — 영상은 살린다
    return out2


# -------------------------------------------------------------------- 이어 붙이기
def _concat_xfade(clips: list[Path], durs: list[float], out: Path, size: tuple[int, int],
                  fps: int, cross: float) -> bool:
    ff = config.find_tool("ffmpeg")
    if len(clips) < 2 or cross <= 0.01:
        return False
    w, h = size
    cmd = [ff, "-y", "-hide_banner", "-loglevel", "error"]
    for c in clips:
        cmd += ["-i", str(c)]
    parts = []
    for i in range(len(clips)):
        parts.append(f"[{i}:v]settb=AVTB,fps={fps},scale={w}:{h},format=yuv420p[v{i}]")
    last = "v0"
    acc = 0.0
    for i in range(1, len(clips)):
        acc += durs[i - 1] - cross
        label = f"x{i}" if i < len(clips) - 1 else "vout"
        parts.append(f"[{last}][v{i}]xfade=transition=fade:duration={cross:.3f}:offset={max(acc, 0):.3f}[{label}]")
        last = label
    graph = ";".join(parts)
    cmd += ["-filter_complex", graph, "-map", f"[{last}]", "-an",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)]
    res = _run(cmd)
    return res.returncode == 0 and out.exists()


def _concat_plain(clips: list[Path], out: Path, temp: Path) -> bool:
    ff = config.find_tool("ffmpeg")
    lst = temp / "concat.txt"
    lines = []
    for c in clips:
        p = str(c).replace("'", "'\\''")
        lines.append(f"file '{p}'")
    lst.write_text("\n".join(lines), encoding="utf-8")
    cmd = [ff, "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0",
           "-i", str(lst), "-c", "copy", str(out)]
    res = _run(cmd)
    return res.returncode == 0 and out.exists()


# ------------------------------------------------------------------- 음악 얹기
#: 음량 평준화 방식 — 앞에서부터 시도하고, 안 되면 다음으로 넘어간다.
#:  loudnorm : EBU R128 기준(-16 LUFS)으로 맞춘다(방송·유튜브에 가장 안전)
#:  dynaudnorm: 피크만 부드럽게 다듬는다(오래된 FFmpeg 에서도 거의 된다)
#:  plain    : 예전과 같은 단순 믹스
AUDIO_MODES = ("loudnorm", "dynaudnorm", "plain")


def _audio_chain(total: float, project: Project, mode: str) -> str:
    vol = max(0.0, min(2.0, float(project.bgm_volume)))
    fi = max(0.0, float(project.fade_in))
    fo = max(0.0, float(project.fade_out))
    out_at = max(0.0, total - fo)
    af = [f"atrim=0:{total:.3f}"]
    if mode == "loudnorm":
        # I=-16 LUFS, 트루피크 -1.5 dBTP — 유튜브·방송 권장 범위
        af.append("loudnorm=I=-16:TP=-1.5:LRA=11")
        af.append("aresample=48000")
    elif mode == "dynaudnorm":
        af.append("dynaudnorm=f=250:g=15:p=0.9")
    af.append(f"volume={vol:.2f}")
    if fi > 0:
        af.append(f"afade=t=in:st=0:d={min(fi, total / 2):.2f}")
    if fo > 0:
        af.append(f"afade=t=out:st={out_at:.3f}:d={min(fo, total / 2):.2f}")
    return ",".join(af)


def _add_bgm(video: Path, out: Path, bgm: str, total: float, project: Project) -> str:
    """음악을 얹는다. 성공하면 쓴 방식('loudnorm' 등)을, 실패하면 '' 을 돌려준다."""
    ff = config.find_tool("ffmpeg")
    if not bgm or not Path(bgm).exists():
        return ""
    modes = AUDIO_MODES if getattr(project, "normalize_audio", True) else ("plain",)
    for mode in modes:
        cmd = [ff, "-y", "-hide_banner", "-loglevel", "error",
               "-i", str(video), "-stream_loop", "-1", "-i", str(bgm),
               "-filter_complex", f"[1:a]{_audio_chain(total, project, mode)}[a]",
               "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
               "-ar", "48000", "-shortest", "-movflags", "+faststart", str(out)]
        res = _run(cmd)
        if res.returncode == 0 and out.exists():
            return mode
        try:
            out.unlink(missing_ok=True)
        except Exception:
            pass
    return ""


def _silent_audio(video: Path, out: Path, total: float) -> bool:
    """음악이 없어도 플레이어 호환을 위해 무음 소리를 넣어 둔다."""
    ff = config.find_tool("ffmpeg")
    cmd = [ff, "-y", "-hide_banner", "-loglevel", "error", "-i", str(video),
           "-f", "lavfi", "-t", f"{total:.3f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
           "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "128k",
           "-shortest", "-movflags", "+faststart", str(out)]
    res = _run(cmd)
    return res.returncode == 0 and out.exists()


# ------------------------------------------------------------------- 공개 함수
def render_project(project: Project, out_path: str | Path, progress: Progress | None = None,
                   cross_fade: float = 0.6) -> dict:
    """프로젝트 → MP4. 끝나면 결과 정보(dict)를 돌려준다."""
    progress = progress or _noop
    scenes = project.usable_scenes()
    if not scenes:
        raise RenderError("영상으로 만들 장면이 없습니다. 그림을 먼저 넣어 주세요.")
    ff = config.find_tool("ffmpeg")
    if not ff:
        raise RenderError("FFmpeg 을 찾지 못했습니다. 설치 파일을 다시 받아 주세요.")

    size = _project_size(project)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cross = max(0.0, float(cross_fade))
    durs = [max(0.5, float(s.duration)) for s in scenes]
    if len(scenes) == 1:
        cross = 0.0
    elif cross > min(durs) * 0.4:
        cross = min(durs) * 0.4

    temp = Path(tempfile.mkdtemp(prefix="sandart_"))
    clips: list[Path] = []
    try:
        n = len(scenes)
        for i, sc in enumerate(scenes):
            base_p = 0.05 + 0.75 * (i / n)
            span = 0.75 / n
            clip = temp / f"clip_{i:02d}.mp4"
            progress(base_p, f"{i + 1}/{n}번째 장면 만드는 중")
            if sc.kind == "video":
                clip = _render_video_clip(sc, project, clip, size, progress, base_p, span)
            else:
                clip = _render_image_clip(sc, project, clip, size, progress, base_p, span)
            if not clip.exists():
                raise RenderError(f"{i + 1}번째 장면을 만들지 못했습니다.")
            clips.append(clip)

        progress(0.82, "장면을 이어 붙이는 중")
        joined = temp / "joined.mp4"
        ok = False
        if cross > 0.01 and len(clips) > 1:
            ok = _concat_xfade(clips, durs, joined, size, max(1, int(project.fps)), cross)
        if not ok:
            ok = _concat_plain(clips, joined, temp)
        if not ok or not joined.exists():
            raise RenderError("장면을 이어 붙이지 못했습니다.")

        total = float(ffprobe_info(joined).get("duration") or (sum(durs) - cross * (len(clips) - 1)))
        progress(0.90, "음악을 얹는 중" + (" (음량 평준화)" if getattr(project, "normalize_audio", True) else ""))
        mixed = temp / "mixed.mp4"
        audio_mode = _add_bgm(joined, mixed, project.bgm, total, project)
        used_bgm = bool(audio_mode)
        if not used_bgm:
            silent = temp / "silent.mp4"
            if _silent_audio(joined, silent, total):
                mixed = silent
            else:
                mixed = joined

        progress(0.96, "마무리 중")
        shutil.move(str(mixed), str(out_path))
        info = ffprobe_info(out_path)
        progress(1.0, "완성!")
        info.update({
            "ok": True,
            "scenes": len(scenes),
            "bgm": bool(used_bgm),
            "audio_mode": audio_mode or "",
            "motion": getattr(project, "motion", "none"),
            "requested_total": sum(durs),
            "cross_fade": cross,
        })
        return info
    finally:
        shutil.rmtree(temp, ignore_errors=True)
