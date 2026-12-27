"""음성. Supertonic 을 이 프로그램 안에서 바로 부른다(따로 켜 둘 것이 없다)."""
import os

VOICE = os.getenv("DARKTALE_VOICE", "F1")
SPEED = float(os.getenv("DARKTALE_SPEED", "0.95"))
_t = None


def ready():
    """(되는가, 왜 안 되는가)"""
    try:
        from supertonic.config import get_model_cache_dir
        from supertonic.loader import has_all_onnx_modules
    except Exception as e:
        return False, f"supertonic 이 설치되지 않았어요 ({type(e).__name__})"
    d = get_model_cache_dir("supertonic-3")
    return (True, "") if d.exists() and has_all_onnx_modules(d) else (False, "목소리 파일을 아직 받지 않았어요")


def load():
    global _t
    if _t is None:
        from supertonic import TTS
        _t = TTS(model="supertonic-3", auto_download=True)
    return _t


def speak(text, path, rate=1.0):
    import numpy as np, wave
    t = load()
    wav, _ = t.synthesize(text, voice_style=t.get_voice_style(voice_name=VOICE), lang="ko",
                          speed=max(0.7, min(2.0, SPEED * rate)))
    a = (np.clip(np.asarray(wav).squeeze(), -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(int(t.sample_rate)); w.writeframes(a.tobytes())
