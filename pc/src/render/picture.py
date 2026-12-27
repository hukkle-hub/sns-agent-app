"""그림. PC 에 깔린 ComfyUI 를 찾아 필요할 때만 켜고, 끝나면 우리가 켠 것만 끈다."""
import json, os, re, subprocess, sys, time, uuid
from pathlib import Path
import requests

URL = os.getenv("COMFY_URL", "http://127.0.0.1:8188").rstrip("/")
# 채널에 올라간 '성냥팔이 소녀' 의 화풍: 촘촘한 펜선, 어두운 갈색조, 한 군데만 따뜻한 빛
STYLE = os.getenv("DARKTALE_STYLE") or (
    "antique storybook engraving, dense fine pen and ink crosshatching, hand tinted watercolor, "
    "dark sepia and muted umber palette, deep black night shadows, one warm glowing light source, "
    "19th century fairy tale illustration, intricate linework, full scene, vertical composition, empty dark sky at the top")
NEG = os.getenv("DARKTALE_NEG") or (
    "text, letters, watermark, signature, frame, border, photo, 3d render, anime, vivid colors, neon, modern clothing, "
    "blood, gore, extra limbs, extra fingers, deformed hands, blurry, lowres")
_mine = None


def up():
    try:
        return requests.get(URL + "/system_stats", timeout=3).ok
    except requests.RequestException:
        return False


def find():
    """(ComfyUI 폴더, 거기 딸린 파이썬). 없으면 (None, None)"""
    app, home = os.getenv("APPDATA", ""), os.getenv("USERPROFILE", "")
    dirs = [os.getenv("COMFY_DIR", "")]
    for r in [r"C:\AI\StabilityMatrix", r"D:\AI\StabilityMatrix", r"C:\StabilityMatrix", r"D:\StabilityMatrix",
              os.path.join(home, "StabilityMatrix")]:
        dirs.append(os.path.join(r, "Data", "Packages", "ComfyUI"))
    dirs += [os.path.join(app, "StabilityMatrix", "Packages", "ComfyUI"), r"C:\ComfyUI", r"D:\ComfyUI",
             r"C:\ComfyUI_windows_portable\ComfyUI", r"D:\ComfyUI_windows_portable\ComfyUI"]
    for d in filter(None, dirs):
        d = Path(d)
        if not (d / "main.py").exists():
            continue
        for p in (d / "venv/Scripts/python.exe", d / ".venv/Scripts/python.exe", d.parent / "python_embeded/python.exe",
                  d / "venv/bin/python"):
            if p.exists():
                return d, p
    return None, None


def ready():
    if up():
        return True, ""
    d, _ = find()
    return (True, "") if d else (False, "ComfyUI 를 찾지 못했어요")


def start(log=print):
    global _mine
    if up():
        return
    d, py = find()
    if not d:
        raise RuntimeError("ComfyUI 를 찾지 못했어요. Stability Matrix 에서 ComfyUI 를 설치해 주세요.")
    log("ComfyUI 켜는 중")
    flag = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
    _mine = subprocess.Popen([str(py), "main.py", "--listen", "127.0.0.1", "--port", URL.rsplit(":", 1)[1]],
                             cwd=str(d), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **flag)
    for _ in range(90):
        time.sleep(2)
        if up():
            return
        if _mine.poll() is not None:
            raise RuntimeError("ComfyUI 가 켜지다 꺼졌어요. Stability Matrix 에서 한 번 켜 보고 오류를 확인해 주세요.")
    raise RuntimeError("ComfyUI 가 3분 안에 켜지지 않았어요.")


def stop():
    global _mine
    if _mine and _mine.poll() is None:
        _mine.terminate()
    _mine = None


def _model():
    r = requests.get(URL + "/object_info/CheckpointLoaderSimple", timeout=30); r.raise_for_status()
    names = r.json()["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"][0]
    if not names:
        raise RuntimeError("ComfyUI 에 그림 모델이 하나도 없어요. Stability Matrix 의 모델 브라우저에서 SDXL 모델을 하나 받아 주세요.")
    want = os.getenv("DARKTALE_MODEL", "")
    xl = [n for n in names if re.search(r"xl|pony|illustrious|noob", n, re.I) and not re.search(r"refiner|inpaint", n, re.I)]
    ok = [n for n in names if not re.search(r"refiner|inpaint", n, re.I)] or names
    pick = want if want in names else (xl or ok)[0]
    return pick, pick in xl


def draw(prompt, out, seed=1, timeout=420):
    """ComfyUI 에 한 장을 맡긴다. 처음 한 장은 모델을 읽느라 오래 걸린다."""
    wf = json.loads((Path(__file__).with_name("workflows") / "darktale.json").read_text(encoding="utf-8"))
    name, xl = _model()
    for n in wf.values():
        c, i = n["class_type"], n["inputs"]
        if c == "CheckpointLoaderSimple": i["ckpt_name"] = name
        if c == "EmptyLatentImage" and not xl: i.update(width=576, height=1024)      # SD1.5 는 크게 그리면 사람이 둘로 나온다
        if c == "KSampler":
            i["seed"] = seed
            wf[i["positive"][0]]["inputs"]["text"] = f"{prompt}, {STYLE}"
            wf[i["negative"][0]]["inputs"]["text"] = NEG
    r = requests.post(URL + "/prompt", json={"prompt": wf, "client_id": str(uuid.uuid4())}, timeout=60)
    if r.status_code != 200:
        raise RuntimeError(f"ComfyUI 가 그림 요청을 거절했어요: {r.text[:200]}")
    pid, end = r.json()["prompt_id"], time.time() + timeout
    while time.time() < end:
        h = requests.get(f"{URL}/history/{pid}", timeout=30).json().get(pid)
        if h:
            for o in h.get("outputs", {}).values():
                for m in o.get("images", []):
                    d = requests.get(URL + "/view", params={k: m.get(k, "") for k in ("filename", "subfolder", "type")}, timeout=60)
                    d.raise_for_status(); Path(out).write_bytes(d.content); return out
            e = [x[1].get("exception_message", "") for x in h.get("status", {}).get("messages", []) if x[0] == "execution_error"]
            raise RuntimeError("그림을 그리다 멈췄어요: " + (e[0].strip()[:200] if e else "결과가 없어요"))
        time.sleep(1.5)
    raise RuntimeError(f"그림 한 장이 {timeout // 60}분 넘게 걸려서 멈췄어요.")
