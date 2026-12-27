"""동심파괴 영상 조립. 줄마다 음성을 재고, 그 길이로 자막과 그림을 맞춘다."""
import array, shutil, subprocess, wave
from pathlib import Path
import compose, config as cfg, render_darktale as rd

FPS = cfg.SPEC["darktale"]["fps"]
SOUND = 0.012          # 이보다 작으면 말이 아니라고 본다 (최대 음량 대비가 아닌 절대값)


def _read(path):
    with wave.open(str(path), "rb") as w:
        if w.getsampwidth() != 2:
            raise RuntimeError(f"음성이 16비트가 아닙니다: {path}")
        ch, fr = w.getnchannels(), w.getframerate()
        a = array.array("h"); a.frombytes(w.readframes(w.getnframes()))
    return (a[::ch] if ch > 1 else a), fr


def _write(path, a, fr):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(fr); w.writeframes(a.tobytes())


def speech_bounds(a, fr, thr=SOUND):
    """10ms 창으로 본 말의 시작과 끝(샘플 번호)."""
    n = max(1, fr // 100); lim = int(thr * 32767)
    on = [i for i in range(0, len(a), n) if max(map(abs, a[i:i + n]), default=0) > lim]
    return (on[0], min(len(a), on[-1] + n)) if on else (0, len(a))


def fit_audio(path, last=False):
    """앞뒤 무음을 잘라 말과 자막이 같은 순간에 시작하게 하고, 뒤에 호흡을 붙인다.
    길이는 프레임 단위로 맞춘다 - 안 그러면 줄마다 어긋남이 쌓인다."""
    a, fr = _read(path)
    s, e = speech_bounds(a, fr)
    a = a[s:e]; sec = len(a) / fr
    if sec < 0.2:
        raise RuntimeError(f"음성이 비었습니다: {path}")
    frames = round((rd.LEAD + sec + rd.TAIL + (0.35 if last else rd.GAP)) * FPS)
    dur = frames / FPS
    lead = array.array("h", bytes(2 * round(rd.LEAD * fr)))
    out = lead + a
    out.extend([0] * max(0, round(dur * fr) - len(out)))
    _write(path, out[:round(dur * fr)], fr)
    return sec, dur


def check_sync(final, scenes, work):
    """완성본에서 소리를 다시 뽑아, 자막이 켜지고 꺼지는 때와 실제 말소리를 대조한다."""
    w = Path(work) / "check.wav"
    compose.run([compose.FFMPEG, "-v", "error", "-y", "-i", str(final), "-vn", "-ac", "1", "-ar", "24000",
                 "-c:a", "pcm_s16le", str(w)], "sync check")
    a, fr = _read(w); t = 0.0; early = late = 0.0; bad = []
    for i, sc in enumerate(scenes):
        s, e = speech_bounds(a[round(t * fr):round((t + sc["duration"]) * fr)], fr)
        on, off = s / fr - sc["sub_in"], sc["sub_out"] - e / fr      # 자막이 먼저 켜진 시간 / 늦게 꺼진 시간
        early, late = max(early, abs(on)), max(late, abs(off))
        if abs(on) > 0.12 or abs(off) > 0.15:
            bad.append(f"{i+1}번 줄")
        t += sc["duration"]
    return {"ok": not bad, "early": round(early, 3), "late": round(late, 3), "note": ", ".join(bad)}


def build(scenes, stage, synth, draw, progress=lambda s: None):
    """scenes: [{text, emphasis, prompt, shot?}]  ->  stage/final.mp4, stage/poster.jpg
    synth(text, wav_path, rate) 음성을 만든다. draw(prompt, png_path, i) 그림을 만든다."""
    stage = Path(stage); n = len(scenes)
    for x in ("images", "subs"):
        (stage / x).mkdir(parents=True, exist_ok=True)

    # 1) 음성. 전체가 너무 길거나 짧으면 말 빠르기를 한 번만 조절한다
    rate = 1.0
    for turn in range(2):
        for i, sc in enumerate(scenes):
            progress(f"음성 {i+1}/{n}")
            w = stage / f"v{i+1}.wav"
            synth(" ".join(sc["text"].replace("/", " ").split()), w, rate)
            sec, dur = fit_audio(w, last=i == n - 1)
            sc.update(wav=str(w), speech=round(sec, 3), duration=dur,
                      sub_in=0.0, sub_out=round(rd.LEAD + sec + rd.TAIL, 3))
        total = sum(s["duration"] for s in scenes); talk = sum(s["speech"] for s in scenes)
        want = 52.0 if total > 54.0 else 40.0 if total < 38.0 else None
        if turn or not want:
            break
        rate = min(1.18, max(0.88, talk / max(1.0, want - (total - talk))))
    rd.validate(scenes)

    # 2) 그림. 같은 shot 번호가 이어지면 한 장을 이어 쓴다 (기준 영상은 10줄에 5~6장)
    shots = []
    for i, sc in enumerate(scenes):
        k = sc.get("shot", i + 1)
        if shots and shots[-1]["k"] == k:
            shots[-1]["scenes"].append(sc)
        else:
            shots.append({"k": k, "scenes": [sc]})
    made = {}
    for j, sh in enumerate(shots):
        if sh["k"] in made:
            sh["png"] = made[sh["k"]]; continue
        progress(f"그림 {j+1}/{len(shots)}")
        p = stage / "images" / f"shot{j+1}.png"
        draw(sh["scenes"][0].get("prompt") or sh["scenes"][0]["text"], p, j)
        sh["png"] = made[sh["k"]] = str(p)

    # 3) 자막과 조립
    progress("영상 조립")
    clips, t = [], 0
    for i, sc in enumerate(scenes):
        sc["sub"] = str(rd.subtitle_overlay(sc["text"], stage / "subs" / f"s{i+1}.png", bool(sc.get("emphasis"))))
    for j, sh in enumerate(shots):
        subs, t = [], 0.0
        for sc in sh["scenes"]:
            subs.append((sc["sub"], t + sc["sub_in"], t + sc["sub_out"])); t += sc["duration"]
        clips.append(compose.shot_clip(sh["png"], t, stage / f"clip{j+1}.mp4", FPS, subs, direction=1 if j % 2 == 0 else -1))
    v = compose.concat_video(clips, stage / "video.mp4")
    au = compose.concat_audio([s["wav"] for s in scenes], stage / "voice.wav")
    final = compose.mux(v, au, stage / "final.mp4", "darktale")

    # 4) 완성본으로 싱크를 다시 잰다. 어긋났으면 내보내지 않는다
    progress("싱크 검사")
    sync = check_sync(final, scenes, stage)
    if not sync["ok"]:
        raise RuntimeError(f"자막과 음성이 어긋났습니다: {sync['note']} (켜짐 {sync['early']}초, 꺼짐 {sync['late']}초)")
    k = scenes[0]["duration"] * 0.4
    compose.run([compose.FFMPEG, "-v", "error", "-y", "-ss", f"{k:.2f}", "-i", str(final), "-frames:v", "1",
                 "-vf", "scale=540:-2", "-q:v", "4", str(stage / "poster.jpg")], "poster")
    return {"sec": round(sum(s["duration"] for s in scenes), 2), "shots": len(made), "sync": sync, "rate": round(rate, 3)}
