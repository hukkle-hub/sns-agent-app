"""ffmpeg 합성. 스테이지/씬 단위 클립을 만들고 오디오와 함께 이어붙인다."""
import os, subprocess, shlex, shutil, sys
from pathlib import Path
import config as cfg


def _find_ffmpeg():
    """PATH 에 없으면 pip 으로 깔린 것(imageio-ffmpeg)을 쓴다. 따로 설치하라고 하지 않기 위해서다."""
    f = os.getenv("FFMPEG") or shutil.which("ffmpeg")
    if f:
        return f
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"
FFMPEG = _find_ffmpeg()

def _cmdline(args):
    if sys.platform == "win32":
        return subprocess.list2cmdline(args)
    return " ".join(shlex.quote(a) for a in args)

def run(args, what):
    # 창 없이 돈다. 안 그러면 만드는 동안 검은 창이 계속 깜빡인다
    flag = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
    r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", **flag)
    if r.returncode != 0:
        tail = (r.stderr or "").strip().splitlines()[-12:]
        raise RuntimeError(
            f"ffmpeg 실패 [{what}] rc={r.returncode}\n"
            + "\n".join(tail)
            + "\n  재현 명령: " + _cmdline(args)
        )
    return r

def concat_audio(wavs, out):
    lst = Path(out).with_suffix(".txt")
    lst.write_text("".join(f"file '{Path(w).as_posix()}'\n" for w in wavs), encoding="utf-8")
    run([FFMPEG, "-v", "error", "-y", "-f", "concat", "-safe", "0",
         "-i", str(lst), "-c", "copy", str(out)], "audio concat")
    lst.unlink(missing_ok=True)
    return out

def shot_clip(png, seconds, out, fps, subs, zoom=0.10, direction=1):
    """그림 한 장이 천천히 다가오거나 물러나고, 그 위에 자막 여러 장이 차례로 켜지고 꺼진다.
    subs: [(png, 켜지는 때, 꺼지는 때)] - 클립 안의 시각."""
    frames = max(2, round(seconds * fps)); k = f"{zoom:.3f}*on/{frames}"
    z = f"1+{k}" if direction > 0 else f"{1+zoom:.3f}-{k}"
    # 확대는 4배 크기에서 계산한다. 원본 크기로 하면 1픽셀씩 끊겨 떨려 보인다
    f = (f"[0:v]scale={cfg.W*2}:{cfg.H*2}:force_original_aspect_ratio=increase,crop={cfg.W*2}:{cfg.H*2},"
         f"zoompan=z='{z}':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={cfg.W}x{cfg.H}:fps={fps}[b0]")
    args = [FFMPEG, "-v", "error", "-y", "-i", str(png)]
    for i, (sp, a, b) in enumerate(subs):
        args += ["-i", str(sp)]
        # 프레임 번호로 켜고 끈다. 초로 하면 반올림 때문에 한 프레임씩 밀린다
        f += f";[b{i}][{i+1}:v]overlay=0:0:enable='between(n,{round(a*fps)},{max(round(a*fps), round(b*fps)-1)})'[b{i+1}]"
    f += f";[b{len(subs)}]format=yuv420p[v]"
    args += ["-filter_complex", f, "-map", "[v]", "-frames:v", str(frames), "-r", str(fps),
             "-c:v", "libx264", "-preset", "medium", "-crf", "18", str(out)]
    run(args, f"shot {Path(png).name}")
    return out

def concat_video(clips, out):
    lst = Path(out).with_suffix(".clips.txt")
    lst.write_text("".join(f"file '{Path(c).as_posix()}'\n" for c in clips), encoding="utf-8")
    run([FFMPEG, "-v", "error", "-y", "-f", "concat", "-safe", "0",
         "-i", str(lst), "-c", "copy", str(out)], "video concat")
    lst.unlink(missing_ok=True)
    return out

def mux(video, audio, out, dept):
    sp = cfg.SPEC[dept]
    args = [FFMPEG, "-v", "error", "-y", "-i", str(video)]
    if audio:
        args += ["-i", str(audio)]
    args += ["-c:v", "libx264", "-preset", "medium", "-crf", str(sp.get("crf", 21)),
             "-pix_fmt", "yuv420p", "-profile:v", "high", "-level", "4.0",
             "-r", str(sp["fps"]), "-movflags", "+faststart"]
    if audio:
        args += ["-c:a", "aac", "-b:a", sp["abitrate"], "-ar", "48000", "-ac", "1",
                 ]
    else:
        args += ["-an"]
    args += [str(out)]
    run(args, "mux")
    return out
