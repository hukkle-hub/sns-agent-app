"""PC 도우미가 부르는 곳. 인터넷이나 앱 비밀번호는 다루지 않는다 - 받은 폴더 안에서 만들기만 한다.

  python job.py health <파일>    무엇이 준비됐는지 적는다
  python job.py prepare          목소리 파일을 미리 받는다(설치할 때 한 번)
  python job.py make <폴더>      폴더의 job.json 대로 final.mp4, poster.jpg 를 만들고 status.json 에 진행을 적는다
"""
import json, os, shutil, sys, tempfile, time, traceback, zlib
from pathlib import Path
import config  # noqa: F401  (출력 글자 설정)


def put(path, obj):
    t = Path(str(path) + ".new"); t.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    for _ in range(20):                       # 도우미가 읽는 순간과 겹치면 윈도우가 잠시 막는다
        try:
            os.replace(t, path); return
        except PermissionError:
            time.sleep(0.1)


def health(path):
    import compose, picture, voice
    v, vw = voice.ready(); p, pw = picture.ready()
    f = Path(compose.FFMPEG).exists() or bool(shutil.which(compose.FFMPEG))
    put(path, {"python": True, "render": f, "tts": v, "image": p, "why": " / ".join(x for x in (vw, pw, "" if f else "ffmpeg 이 없어요") if x)})


def make(folder):
    folder = Path(folder); st = folder / "status.json"; t0 = time.time()
    say = lambda s: put(st, {"st": "making", "step": s})
    stage = Path(tempfile.mkdtemp(prefix="mfjob"))
    if sys.platform == "win32":               # 만드는 동안은 PC 가 잠들지 않게 한다. 끝나면 저절로 풀린다
        import ctypes; ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
    try:
        say("준비")
        job = json.loads((folder / "job.json").read_text(encoding="utf-8-sig"))
        import darktale_build, picture, voice
        say("음성 준비"); voice.load()
        seed = zlib.crc32(str(job["id"]).encode()) & 0x7FFFFFFF      # 한 편 안에서는 같은 씨앗: 인물이 덜 바뀐다
        def draw(prompt, out, i):
            if i == 0: say("그림 프로그램 켜는 중")
            picture.start(); picture.draw(prompt, out, seed)
        r = darktale_build.build(job["scenes"], stage, voice.speak, draw, say)
        for n in ("final.mp4", "poster.jpg"):
            shutil.copyfile(stage / n, folder / n)
        r.update(st="done", size=(folder / "final.mp4").stat().st_size, took=round(time.time() - t0)); put(st, r)
    except Exception as e:
        traceback.print_exc()
        put(st, {"st": "error", "err": str(e)[:380] or type(e).__name__})
    finally:
        try:
            import picture; picture.stop()
        except Exception:
            pass
        shutil.rmtree(stage, ignore_errors=True)


if __name__ == "__main__":
    a = sys.argv[1:] or [""]
    if a[0] == "health": health(a[1])
    elif a[0] == "prepare":
        import voice; voice.load(); voice.speak("준비됐습니다", Path(tempfile.gettempdir()) / "mf_voice.wav"); print("voice ok")
    elif a[0] == "make": make(a[1])
    else: print(__doc__)
