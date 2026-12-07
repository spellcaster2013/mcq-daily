"""Second PrepX Slide ad: the real app, from a screen recording ("Lasers in general surgery"), narrated by Stella.

python ads/ad_slide2.py FRAMES_DIR VOICE_DIR out.mp4 [v|h]
  FRAMES_DIR  frames cut by ads/rec_frames.py (crops never include browser tabs or account details)
  VOICE_DIR   l1.wav ... l6.wav for lab/ad_slide2.json
  v = 9:16 (1080x1920, default), h = 16:9 (1920x1080)
Same black-and-yellow look as ad 1 (ads/ad_slide.py), whose sound and render code it reuses.
"""
import json
import sys
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ad_slide as A  # noqa: E402
import reel2  # noqa: E402
from ad_slide import TH, URL, back, clamp, ease, font, prog  # noqa: E402

FR = Path(sys.argv[1])
INDEX = json.load(open(FR / "index.json"))
LINES = dict(json.load(open(A.ROOT / "lab" / "ad_slide2.json")))
H = len(sys.argv) > 4 and sys.argv[4] == "h"
W_, H_ = (1920, 1080) if H else (1080, 1920)
YELLOW = TH["acc"]


# ---------- recording frames ----------
@lru_cache(maxsize=48)
def _load(name, i):
    return Image.open(FR / name / f"{i:04d}.jpg").convert("RGB")


def rec(name, t):
    """The recording piece `name` at recording time t (seconds), nearest cut frame."""
    ix = INDEX[name]
    i = int(round((t - ix["t0"]) * ix["fps"]))
    return _load(name, max(0, min(ix["n"] - 1, i)))


def interp(anchors, x):
    """Piecewise-linear map through [(x, y), ...]."""
    if x <= anchors[0][0]:
        return anchors[0][1]
    for (x0, y0), (x1, y1) in zip(anchors, anchors[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / max(1e-9, x1 - x0)
    return anchors[-1][1]


_MASKS = {}


def framed(fr, im, x, y, w=None, alpha=1.0, radius=22):
    """Paste a recording frame with rounded corners and a soft shadow; returns its box."""
    if w and w != im.width:
        im = im.resize((int(w), round(w * im.height / im.width)), Image.LANCZOS)
    key = (im.size, radius)
    if key not in _MASKS:
        m = Image.new("L", im.size, 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, im.width - 1, im.height - 1), radius, fill=255)
        pad = 52
        sh = Image.new("RGBA", (im.width + 2 * pad, im.height + 2 * pad), (0, 0, 0, 0))
        sm = Image.new("L", sh.size, 0)
        sm.paste(m.point(lambda a: 120 if a else 0), (pad, pad + 14))
        sh.putalpha(sm.filter(ImageFilter.GaussianBlur(26)))
        _MASKS[key] = (m, sh, pad)
    m, sh, pad = _MASKS[key]
    x, y = int(x), int(y)
    if alpha < 1:
        m = m.point(lambda a: int(a * alpha))
        sh = sh.copy()
        sh.putalpha(sh.split()[3].point(lambda a: int(a * alpha)))
    fr.alpha_composite(sh, (x - pad, y - pad))
    fr.paste(im, (x, y), m)
    return x, y, x + im.width, y + im.height


# ---------- layout: 9:16 puts text on top and the app below; 16:9 puts text left and the app right ----------
if H:
    TX, TW = 110, 700                 # text column
    AX, AW, AY, AH = 870, 940, 150, 820  # app area
else:
    TX, TW = A.L, A.R - A.L
    AX, AW, AY, AH = 60, 960, 650, 860


def base():
    if not H:
        return A.BASE
    img = Image.new("RGB", (W_, H_), "#000000")
    dr = ImageDraw.Draw(img)
    f = reel2.brand_font(46)
    x = TX
    for part, col in (("Scalpel", reel2.BRAND_CREAM), ("X", reel2.BRAND_GOLD), ("Lab", reel2.BRAND_CREAM)):
        dr.text((x, 58), part, font=f, fill=col)
        x += dr.textlength(part, font=f)
    cf = font("Bold", 24)
    cw = dr.textlength("PREPX SLIDE", font=cf) + 48
    reel2.pill(dr, W_ - 110 - cw, 66, "PREPX SLIDE", 24, TH["on_acc"], YELLOW, pad=(24, 12))
    sf = font("SemiBold", 28)
    dr.text((TX, H_ - 82), "PrepX Slide  ·  " + URL, font=sf, fill=TH["muted"])
    return img


def headline(dr, y, parts, size):
    f = font("ExtraBold", size)
    x = TX
    for text, col in parts:
        for k, chunk in enumerate(text.split("\n")):
            if k:
                x, y = TX, y + int(size * 1.16)
            dr.text((x, y), chunk, font=f, fill=col)
            x += dr.textlength(chunk, font=f)
    return y + int(size * 1.16)


def step_tag(dr, y, n, text):
    f = font("Bold", 30)
    dr.rounded_rectangle((TX, y, TX + 56, y + 56), 28, fill=YELLOW)
    nf = font("ExtraBold", 30)
    dr.text((TX + 28 - dr.textlength(str(n), font=nf) / 2, y + 9), str(n), font=nf, fill=TH["on_acc"])
    dr.text((TX + 76, y + 10), text, font=f, fill=YELLOW)


def text_top():
    return 330 if H else 400


def place(im, max_h=None, w=None):
    """Top-left for an app frame of image size, centred in the app area."""
    w = w or min(AW, im.width)
    h = round(w * im.height / im.width)
    if max_h and h > max_h:
        w, h = round(w * max_h / h), max_h
    if H:
        return AX + (AW - w) / 2, AY + (AH - h) / 2, w
    return (W_ - w) / 2, AY, w


def lead_in(lt):
    """App frame rises in at the start of each scene."""
    e = ease(prog(lt, 0.05, 0.45))
    return 40 * (1 - e), e


# ---------- scenes (lt = seconds since the scene started, D = its length, v = voice start, vd = voice length) ----------
def s_hook(fr, dr, lt, D, v, vd):
    y = text_top() - (40 if H else 0)
    p = ease(prog(lt, 0.0, 0.4))
    yy = headline(dr, y + 24 * (1 - p), [("Lasers in\ngeneral surgery.\n", "#FFFFFF"), ("30 slides.", YELLOW)], 66 if H else 76)
    im = rec("title", 141.0)
    x, y0, w = place(im)
    if not H:
        y0 = yy + 50
    z = 1.06 - 0.06 * ease(prog(lt, 0.0, 2.5))            # slow settle
    w2 = w * z
    framed(fr, im, x - (w2 - w) / 2, y0 - (w2 - w) * 9 / 32, w2, alpha=ease(prog(lt, 0.1, 0.4)))
    a = ease(prog(lt, v + vd * 0.55, 0.4))
    if a > 0:
        f = font("Bold", 40)
        t = "Watch it get made  →"
        ty = (yy + 30) if H else (y0 + w * 9 / 16 + 70)
        dr.text((TX, ty + 16 * (1 - a)), t, font=f, fill=YELLOW if a >= 1 else TH["muted"])


SETUP_CAM = [(8.4, 0), (9.2, 0), (9.8, 446), (10.7, 446), (11.1, 230), (12.6, 230), (13.1, 446), (13.8, 446)]


def s_setup(fr, dr, lt, D, v, vd):
    step_tag(dr, text_top(), 1, "SET IT UP")
    headline(dr, text_top() + 80, [("Speciality, curriculum,\n", "#FFFFFF"), ("audience.", YELLOW)], 60 if H else 66)
    t = 8.4 + 5.4 * clamp(lt / max(0.1, D - 0.25))
    full = rec("setup", t)                               # 960 x 1246: the whole left panel
    win_h = 780 if H else 800
    top = interp(SETUP_CAM, t)
    # ease the camera between holds
    top = min(full.height - win_h, max(0, top))
    im = full.crop((0, int(top), full.width, int(top) + win_h))
    dy, a = lead_in(lt)
    x, y, w = place(im)
    framed(fr, im, x, y + dy, w, alpha=a)




def s_outline(fr, dr, lt, D, v, vd):
    step_tag(dr, text_top(), 2, "SHAPE THE OUTLINE")
    yy = headline(dr, text_top() + 80, [("Add what\n" if H else "Add what ", "#FFFFFF"), ("you need.", YELLOW)], 72)
    if lt < 0.8:
        im = rec("build", 17 + 34 * lt / 0.8)
    else:
        im = rec("outline", interp([(0.8, 55.0), (1.6, 57.0), (2.0, 61.0), (D - 0.6, 66.0), (D, 67.6)], lt))
    dy, a = lead_in(lt)
    x, y, w = place(im)
    box = framed(fr, im, x, y + dy, w, alpha=a)
    # the added section, echoed as a chip once it is typed
    a2 = ease(prog(lt, D - 0.75, 0.35))
    if a2 > 0:
        f = font("Bold", 34)
        t = "+  newer advances"
        tw = dr.textlength(t, font=f) + 60
        cx, cy = (TX, yy + 40) if H else ((W_ - tw) / 2, box[3] + 40)
        dr.rounded_rectangle((cx, cy + 14 * (1 - a2), cx + tw, cy + 72 + 14 * (1 - a2)), 36,
                             fill=TH["clue"], outline=YELLOW, width=3)
        dr.text((cx + 30, cy + 14 + 14 * (1 - a2)), t, font=f, fill=YELLOW)


def s_write(fr, dr, lt, D, v, vd):
    step_tag(dr, text_top(), 3, "IT WRITES THE DECK")
    headline(dr, text_top() + 80, [("Every slide written.\n", "#FFFFFF"), ("Images found.", YELLOW)], 60 if H else 66)
    t = 69.0 + 58.5 * clamp(lt / max(0.1, D - 0.2))
    im = rec("write", t)                                  # 960 x 827
    dy, a = lead_in(lt)
    x, y, w = place(im, max_h=AH if H else 830)
    framed(fr, im, x, y + dy, w, alpha=a)


def s_themes(fr, dr, lt, D, v, vd):
    step_tag(dr, text_top(), 4, "PICK A THEME")
    headline(dr, text_top() + 80, [("One tap.\n", "#FFFFFF"), ("New look.", YELLOW)], 76)
    t = 131.4 + 26.4 * clamp(lt / max(0.1, D - 0.2))
    im = rec("themes", t)                                 # 960 x 701: theme strip + slide preview
    dy, a = lead_in(lt)
    x, y, w = place(im)
    if not H:
        y = 700
    framed(fr, im, x, y + dy, w, alpha=a)


def _download(fr, dr, lt, D, v, vd):
    headline(dr, text_top() - (0 if H else 0), [("Download.\n", YELLOW), ("Present.", "#FFFFFF")], 84)
    title = rec("title", 141.0)
    btn = rec("buttons", 141.0)                           # Present / Animated .html / Download .pptx
    if H:
        tx, ty, tw = AX + (AW - 900) / 2, AY + 80, 900
    else:
        tx, ty, tw = (W_ - 960) / 2, 640, 960
    framed(fr, title, tx, ty, tw)
    bw = tw
    bh = round(bw * btn.height / btn.width)
    by = ty + tw * 9 / 16 + 40
    framed(fr, btn, tx, by, bw, radius=14)
    if lt > 0.5:                                          # ring on "Download .pptx"
        k = ease(prog(lt, 0.5, 0.3))
        x0, x1 = tx + bw * 0.622, tx + bw * 0.992
        dr.rounded_rectangle((x0 - 8 * k, by - 8 * k, x1 + 8 * k, by + bh + 8 * k), 16, outline=YELLOW, width=5)
    f = font("SemiBold", 32)
    t = "Opens in PowerPoint · Keynote · Google Slides"
    dr.text(((tx + (tw - dr.textlength(t, font=f)) / 2) if not H else TX, (by + bh + 50) if not H else text_top() + 260),
            t, font=f, fill="#FFFFFF")


def _free_h(fr, dr, lt, D, v, vd):
    p = back(prog(lt, 0.0, 0.5)) if lt < 0.5 else 1
    bx0, by0, bx1, by1 = TX, 230, TX + 740, 470
    dr.rounded_rectangle((bx0, by0 + 40 * (1 - p), bx1, by1 + 40 * (1 - p)), 34, fill=YELLOW)
    f = font("ExtraBold", 76)
    dr.text((bx0 + 50, by0 + 42 + 40 * (1 - p)), "Your first deck", font=f, fill=TH["on_acc"])
    dr.text((bx0 + 50, by0 + 132 + 40 * (1 - p)), "is free.", font=f, fill=TH["on_acc"])
    a = ease(prog(lt, 0.6, 0.4))
    if a > 0:
        uf = font("ExtraBold", 56)
        w = dr.textlength(URL, font=uf)
        y = 540 + 20 * (1 - a)
        dr.rounded_rectangle((TX, y, TX + w + 88, y + 108), 54, fill=TH["card"], outline=YELLOW, width=4)
        dr.text((TX + 44, y + 20), URL, font=uf, fill="#FFFFFF")
    a2 = ease(prog(lt, 1.1, 0.4))
    if a2 > 0:
        f2 = font("SemiBold", 32)
        for k, t in enumerate(("Sign in with Google to start", "For MBBS, PG residents and surgeons")):
            dr.text((TX, 720 + 52 * k + 16 * (1 - a2)), t, font=f2, fill=TH["muted"])
    framed(fr, rec("title", 141.0), AX + (AW - 900) / 2, AY + (AH - 506) / 2, 900)


def s_cta(fr, dr, lt, D, v, vd):
    """'Download the PowerPoint.' first, then the free-deck call to action."""
    t_switch = v + vd * 0.32
    k = clamp((lt - t_switch) / 0.3)
    if k < 1:
        _download(fr, dr, lt, D, v, vd)
    if k > 0:
        fb = BASE.convert("RGBA").copy()
        db = ImageDraw.Draw(fb)
        if H:
            _free_h(fb, db, lt - t_switch, D - t_switch, v, vd)
        else:
            A.s_cta(fb, db, lt - t_switch, D - t_switch, v, vd)
        fr.paste(fb if k >= 1 else Image.blend(fr, fb, k))


SCENES = [("l1", s_hook), ("l2", s_setup), ("l3", s_outline), ("l4", s_write), ("l5", s_themes), ("l6", s_cta)]
MIN_LEN = {"l1": 3.2, "l2": 3.6, "l3": 4.4, "l4": 4.8, "l5": 4.0, "l6": 4.4}

BASE = base()
_t = rec("title", 141.0).resize((560, 315), Image.LANCZOS).convert("RGBA")
_m = Image.new("L", _t.size, 0)
ImageDraw.Draw(_m).rounded_rectangle((0, 0, 559, 314), 14, fill=255)
_t.putalpha(_m)
A.CTA_SLIDE = A.shadowed(_t)
A.SCENES, A.MIN_LEN, A.LINES = SCENES, MIN_LEN, LINES
A.BASE, A.RW, A.RH = BASE, W_, H_

if __name__ == "__main__":
    d = Path(sys.argv[2])
    clips = {k: A.load_clip(d / f"{k}.wav") for k in LINES}
    rows, total = A.build(clips, sys.argv[3])
    print(sys.argv[3], round(total, 1), "s;", [(r[0], round(r[2], 1), round(r[3], 1)) for r in rows])
