"""PC 제작 프로그램의 값. 고칠 일이 있으면 여기만."""
import sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

W, H = 1080, 1920
SPEC = {"darktale": {"fps": 24, "abitrate": "160k", "crf": 22}}

def font_path(weight="bold"):
    for c in (r"C:\Windows\Fonts\malgunbd.ttf", "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"):
        if Path(c).exists():
            return c
    raise RuntimeError("한글 글꼴을 찾지 못했어요. 도우미를 다시 설치해 주세요.")
