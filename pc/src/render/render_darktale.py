"""동심파괴 자막과 호흡.

기준: 채널에 올라간 '성냥팔이 소녀' (1080x1920, 24fps, 45.9초)를 전 프레임 측정한 값.
  - 본문  : 흰 글씨 42px, 줄마다 거의 검은 박스
  - 강조  : 하늘색 굵은 글씨 49px, 같은 박스 (첫 줄 / 반전 / 마지막 멘트)
  - 싱크  : 말이 시작되는 순간 켜지고 끝나는 순간 꺼진다 (오차 0.04초 이내)
  - 호흡  : 자막이 꺼진 뒤 0.67~1.04초, 평균 0.86초 동안 그림만 흐른다
"""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import config as cfg

FONTS = Path(__file__).with_name("fonts")
BODY = {"font": "NotoSansKR-Bold.otf",  "size": 42, "pitch": 62, "ink": 194, "fill": (232, 239, 245)}
EMPH = {"font": "NotoSansKR-Black.otf", "size": 49, "pitch": 72, "ink": 196, "fill": (138, 199, 234)}
BOX = (8, 12, 16, 240)
BOX_TOP = 16       # 글자 윗선에서 박스 윗변까지
BOX_X = 4          # 글자 좌우 여백
MAX_W = 900
MIN_SIZE = 34

LEAD = 0.0         # 자막은 말과 동시에 켜진다
TAIL = 0.02
GAP  = 0.86
MAX_SEC = 58.0     # 쇼츠 60초 제한


def _font(name, size):
    p = FONTS / name
    return ImageFont.truetype(str(p) if p.exists() else cfg.font_path("bold"), size)


def split_lines(text, f, max_w=MAX_W):
    """한 줄에 들어가면 한 줄, 아니면 두 줄로. 두 줄이면 길이가 비슷한 자리에서 끊되
    기준 영상처럼 아랫줄이 조금 긴 쪽을 고른다."""
    if "/" in text:                  # 이야기팀이 끊을 자리를 정해 두었으면 그대로
        a, b = (x.strip() for x in text.split("/", 1))
        return [x for x in (a, b.replace("/", " ")) if x]
    w = lambda s: f.getlength(s)
    words = text.split()
    if w(text) <= max_w * 0.72 or len(words) == 1:
        return [text]
    best = None
    for i in range(1, len(words)):
        a, b = " ".join(words[:i]), " ".join(words[i:])
        cost = max(w(a), w(b)) + (20 if w(a) > w(b) else 0)
        if a.endswith((",", ".", "?")):
            cost -= 90
        if best is None or cost < best[0]:
            best = (cost, [a, b])
    return best[1]


def subtitle_overlay(text, out_path, emphasis=False):
    st = EMPH if emphasis else BODY
    im = Image.new("RGBA", (cfg.W, cfg.H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    size = st["size"]
    while True:
        f = _font(st["font"], size)
        lines = split_lines(text, f)
        if all(f.getlength(x) <= MAX_W for x in lines) or size <= MIN_SIZE:
            break
        size -= 1
    top = f.getbbox("가")[1]
    y0 = [st["ink"] + i * st["pitch"] for i in range(len(lines))]
    box_h = st["pitch"] + 4
    spans = []
    for ln, y in zip(lines, y0):
        l, _, r, _ = f.getbbox(ln)
        x = (cfg.W - (r - l)) / 2 - l
        d.rectangle([x + l - BOX_X, y - BOX_TOP, x + r + BOX_X, y - BOX_TOP + box_h], fill=BOX)
        spans.append((x, y - top, ln))
    for x, y, ln in spans:           # 글자는 박스를 다 깐 뒤에 (아랫줄 박스가 윗줄을 덮지 않게)
        d.text((x, y), ln, font=f, fill=st["fill"] + (255,))
    im.save(out_path, "PNG")
    return out_path


def validate(scenes, total=None):
    s = sum(x["duration"] for x in scenes)
    if s > MAX_SEC:
        raise RuntimeError(f"영상 길이 {s:.1f}초 - 쇼츠 60초 제한에 걸립니다. 대본을 줄여 주세요.")
    return s
