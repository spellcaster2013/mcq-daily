"""Vertical ad reel for PrepX Slide (slide.scalpelxlab.com), in the same look as the MCQ reels.

python ads/ad_slide.py VOICE_DIR out.mp4      VOICE_DIR holds l1.wav ... l6.wav (Chatterbox lines)
python ads/ad_slide.py --kokoro out.mp4       draft with the local Kokoro voice
"""
import math
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import music  # noqa: E402
import reel2  # noqa: E402
from bot import font, wrap  # noqa: E402

RW, RH, FPS = reel2.RW, reel2.RH, reel2.FPS
L, R, CW, TOP, SRC_Y = reel2.L, reel2.R, reel2.CW, reel2.TOP, reel2.SRC_Y
SR = 44100
reel2.apply_theme("lime", {"accent": "#C3EC34"})
TH = reel2.TH
# Ad look: black with a few touches of yellow, so it stands apart from the navy-and-lime MCQ reels.
YELLOW = "#FFD60A"
TH.update(bg="#000000", card="#141414", line="#2B2B2B", muted="#9A9A9A", acc=YELLOW, on_acc="#000000",
          hot=YELLOW, clue="#2E2600")
reel2._BG_IMG[0] = Image.new("RGB", (reel2.RW, reel2.RH), "#000000")
NAVY, SLIDE_INK, SLIDE_MUTED, SLIDE_ROW = "#111111", "#1A1A1A", "#6B6B6B", "#F2F2F2"
URL = "slide.scalpelxlab.com"

LINES = {
    "l1": "Seminar tomorrow, and not a single slide ready?",
    "l2": "Type your topic, and pick your audience.",
    "l3": "Check the outline. Rename, reorder, or remove sections.",
    "l4": "In under two minutes, Prep X Slide writes the whole deck. Clinical outline, tables, flowcharts, and speaker notes.",
    "l5": "Edit it right in your browser, then download a PowerPoint that also opens in Keynote and Google Slides.",
    "l6": "Your first deck is free. Go to slide dot scalpel X lab dot com.",
}


# ---------- easing ----------
def clamp(p): return max(0.0, min(1.0, p))
def prog(t, a, d): return clamp((t - a) / d)
def ease(p): return 1 - (1 - p) ** 3
def back(p, s=1.5): return 1 + (s + 1) * (p - 1) ** 3 + s * (p - 1) ** 2


# ---------- drawing helpers ----------
def base():
    img, dr = reel2.canvas()
    reel2.brand_row(dr, "PREPX SLIDE", TH["on_acc"], TH["acc"])
    f = font("SemiBold", 30)
    t = "PrepX Slide  ·  " + URL
    dr.text(((RW - dr.textlength(t, font=f)) / 2, SRC_Y), t, font=f, fill=TH["muted"])
    return img


BASE = base()


def headline(dr, y, parts, size=78):
    """parts: [(text, colour)] on one or more lines ('\\n' inside a part breaks the line)."""
    f = font("ExtraBold", size)
    x = L
    for text, col in parts:
        for k, chunk in enumerate(text.split("\n")):
            if k:
                x, y = L, y + int(size * 1.16)
            dr.text((x, y), chunk, font=f, fill=col)
            x += dr.textlength(chunk, font=f)
    return y + int(size * 1.16)


def step_tag(dr, y, n, text):
    f = font("Bold", 30)
    dr.rounded_rectangle((L, y, L + 56, y + 56), 28, fill=TH["acc"])
    nf = font("ExtraBold", 30)
    dr.text((L + 28 - dr.textlength(str(n), font=nf) / 2, y + 9), str(n), font=nf, fill=TH["on_acc"])
    dr.text((L + 76, y + 10), text, font=f, fill=TH["acc"])


def slide_card(w, title, kind, sub=None):
    """A 16:9 PrepX-style slide rendered as an image."""
    h = int(w * 9 / 16)
    s = w / 860
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    dr = ImageDraw.Draw(img)
    dr.rounded_rectangle((0, 0, w - 1, h - 1), int(18 * s), fill="#FFFFFF")
    if kind == "title":
        dr.rounded_rectangle((0, 0, w - 1, h - 1), int(18 * s), fill="#0B0B0B", outline="#2B2B2B", width=max(1, int(2 * s)))
        dr.rectangle((int(56 * s), int(300 * s), int(176 * s), int(306 * s)), fill=YELLOW)
        dr.text((int(56 * s), int(170 * s)), title, font=font("ExtraBold", int(64 * s)), fill="#FFFFFF")
        dr.text((int(56 * s), int(330 * s)), sub, font=font("SemiBold", int(28 * s)), fill="#D0D0D0")
        dr.text((int(56 * s), int(430 * s)), "PrepX Slide", font=font("Bold", int(22 * s)), fill="#8A8A8A")
        return img
    dr.rounded_rectangle((0, 0, w - 1, int(96 * s)), int(18 * s), fill=NAVY)
    dr.rectangle((0, int(60 * s), w - 1, int(96 * s)), fill=NAVY)
    dr.text((int(40 * s), int(24 * s)), title, font=font("Bold", int(40 * s)), fill="#FFFFFF")
    if kind == "bullets":
        y = int(138 * s)
        for b in sub:
            dr.ellipse((int(44 * s), y + int(14 * s), int(58 * s), y + int(28 * s)), fill=NAVY)
            dr.text((int(76 * s), y), b, font=font("SemiBold", int(32 * s)), fill=SLIDE_INK)
            y += int(78 * s)
    elif kind == "table":
        cols = [int(30 * s), int(250 * s), int(580 * s), int(830 * s)]
        y = int(126 * s)
        rows = sub
        for i, row in enumerate(rows):
            rh = int(70 * s)
            fill = NAVY if i == 0 else (SLIDE_ROW if i % 2 else "#FFFFFF")
            dr.rectangle((cols[0], y, cols[-1], y + rh), fill=fill)
            for j, cell in enumerate(row):
                dr.text((cols[j] + int(18 * s), y + int(18 * s)), cell,
                        font=font("Bold" if i == 0 else "SemiBold", int(26 * s)),
                        fill="#FFFFFF" if i == 0 else SLIDE_INK)
            y += rh
        dr.text((int(40 * s), y + int(22 * s)), "Speaker notes: key points flagged for checking",
                font=font("SemiBold", int(22 * s)), fill=SLIDE_MUTED)
    elif kind == "flow":
        boxes = sub
        bw, bh, gap = int(170 * s), int(96 * s), int(26 * s)
        x = int(30 * s)
        y = int(170 * s)
        for i, b in enumerate(boxes):
            dr.rounded_rectangle((x, y, x + bw, y + bh), int(14 * s), outline=NAVY, width=max(2, int(4 * s)),
                                 fill="#FFFFFF" if i < len(boxes) - 1 else "#FFF1A8")
            lines = b.split("\n")
            for k, ln in enumerate(lines):
                fz = font("Bold", int(24 * s))
                dr.text((x + (bw - dr.textlength(ln, font=fz)) / 2, y + int((26 + 30 * k - 15 * (len(lines) - 1)) * s) + int(8 * s)),
                        ln, font=fz, fill=SLIDE_INK)
            if i < len(boxes) - 1:
                ax = x + bw
                dr.line((ax + int(4 * s), y + bh // 2, ax + gap - int(4 * s), y + bh // 2), fill=NAVY, width=max(2, int(4 * s)))
                dr.polygon([(ax + gap - int(2 * s), y + bh // 2), (ax + gap - int(12 * s), y + bh // 2 - int(8 * s)),
                            (ax + gap - int(12 * s), y + bh // 2 + int(8 * s))], fill=NAVY)
            x += bw + gap
        dr.text((int(40 * s), int(330 * s)), "Flowchart: editable boxes and arrows",
                font=font("SemiBold", int(22 * s)), fill=SLIDE_MUTED)
    return img


SLIDES = [
    slide_card(860, "Carcinoma stomach", "title", "Diagnosis and management  ·  PG resident teaching"),
    slide_card(860, "How gastric cancer presents", "bullets",
               ["Dyspepsia, early satiety, weight loss", "Anaemia; dysphagia if proximal", "Virchow node or ascites when advanced"]),
    slide_card(860, "Treatment by stage", "table",
               [("Stage", "Treatment", "Key point"), ("Early (T1a)", "Endoscopic resection", "Strict criteria"),
                ("Resectable", "FLOT + D2 gastrectomy", "Perioperative"), ("Metastatic", "Systemic therapy", "Biomarker-led")]),
    slide_card(860, "Suspected gastric cancer", "flow", ["Endoscopy\n+ biopsy", "CT chest,\nabdomen", "Staging\nlaparoscopy", "MDT\nplan"]),
]


def shadowed(img, blur=26, alpha=110):
    pad = blur * 2
    sh = Image.new("RGBA", (img.width + 2 * pad, img.height + 2 * pad), (0, 0, 0, 0))
    m = Image.new("L", sh.size, 0)
    m.paste(img.split()[3].point(lambda a: alpha if a else 0), (pad, pad + 12))
    sh.putalpha(m.filter(ImageFilter.GaussianBlur(blur)))
    sh.alpha_composite(img, (pad, pad))
    return sh, pad


SLIDES_SH = [shadowed(s) for s in SLIDES]
BLANK_SH = shadowed(slide_card(860, "", "bullets", []))
CTA_SLIDE = shadowed(slide_card(560, "Carcinoma stomach", "title", "Diagnosis and management  ·  PG resident teaching"))


def paste(fr, im, x, y, alpha=1.0):
    if alpha <= 0:
        return
    if alpha < 1:
        im = im.copy()
        im.putalpha(im.split()[3].point(lambda a: int(a * alpha)))
    fr.alpha_composite(im, (int(x), int(y)))


# ---------- scenes (lt = seconds since the scene started, D = scene length, v = voice start, vd = voice length) ----------
def s_hook(fr, dr, lt, D, v, vd):
    p = ease(prog(lt, 0.0, 0.45))
    y = 420 - 30 * (1 - p)
    headline(dr, y, [("Seminar tomorrow.\n", "#FFFFFF"), ("Slides ready: ", "#FFFFFF"), ("0", TH["hot"])], 84)
    # a blank deck with a blinking placeholder
    sy = 760
    card = Image.new("RGBA", (860, 484), (0, 0, 0, 0))
    cd = ImageDraw.Draw(card)
    cd.rounded_rectangle((0, 0, 859, 483), 18, fill="#FFFFFF")
    cd.rounded_rectangle((80, 120, 780, 250), 6, outline="#B8C2D0", width=3)
    f = font("SemiBold", 40)
    t = "Click to add title"
    cd.text(((860 - cd.textlength(t, font=f)) / 2, 160), t, font=f, fill="#9AA6B6")
    cd.rounded_rectangle((160, 290, 700, 370), 6, outline="#D3DAE4", width=3)
    f2 = font("SemiBold", 28)
    t2 = "Click to add subtitle"
    cd.text(((860 - cd.textlength(t2, font=f2)) / 2, 312), t2, font=f2, fill="#B8C2D0")
    shake = 6 * math.sin(lt * 38) * max(0, 1 - abs(lt - 1.6) / 0.4) if lt > 1.2 else 0
    paste(fr, card, L + shake, sy + 40 * (1 - ease(prog(lt, 0.25, 0.5))), ease(prog(lt, 0.25, 0.4)))
    f3 = font("Bold", 34)
    t3 = "Sound familiar?"
    a = prog(lt, 1.4, 0.4)
    if a > 0:
        dr.text((L, sy + 540), t3, font=f3, fill=TH["muted"])


TOPIC = "Carcinoma stomach"


def s_topic(fr, dr, lt, D, v, vd):
    step_tag(dr, 400, 1, "TYPE A TOPIC")
    headline(dr, 480, [("Any medical or\nsurgical topic", "#FFFFFF")], 72)
    # input card
    y = 720
    dr.rounded_rectangle((L, y, R, y + 150), 26, fill=TH["card"], outline=TH["acc"] if lt > 0.3 else TH["line"], width=3)
    dr.text((L + 36, y + 22), "Topic", font=font("SemiBold", 26), fill=TH["muted"])
    n = int(len(TOPIC) * clamp((lt - 0.35) / 1.3))
    typed = TOPIC[:n]
    f = font("Bold", 48)
    dr.text((L + 36, y + 62), typed, font=f, fill="#FFFFFF")
    if int(lt * 2.4) % 2 == 0 or n < len(TOPIC):
        cx = L + 36 + dr.textlength(typed, font=f) + 6
        dr.rectangle((cx, y + 66, cx + 4, y + 116), fill=TH["acc"])
    # audience chips
    y2 = 920
    dr.text((L, y2), "Audience", font=font("SemiBold", 28), fill=TH["muted"])
    chips = ["MBBS", "PG resident", "Consultant"]
    x = L
    pick = lt > 2.0
    for i, c in enumerate(chips):
        a = ease(prog(lt, 1.2 + 0.12 * i, 0.3))
        if a <= 0:
            continue
        on = pick and i == 1
        cf = font("Bold", 32)
        w = dr.textlength(c, font=cf) + 64
        yy = y2 + 50 + 20 * (1 - a)
        dr.rounded_rectangle((x, yy, x + w, yy + 76), 38, fill=TH["acc"] if on else TH["card"],
                             outline=TH["acc"] if on else TH["line"], width=3)
        dr.text((x + 32, yy + 18), c, font=cf, fill=TH["on_acc"] if on else "#FFFFFF")
        x += w + 18
    if lt > 2.2:
        a = ease(prog(lt, 2.2, 0.35))
        y3 = 1120 + 20 * (1 - a)
        dr.text((L, y3), "Speciality", font=font("SemiBold", 28), fill=TH["muted"])
        x, yy = L, y3 + 50
        sf = font("SemiBold", 28)
        for sp in ("Surgery", "Medicine", "Paediatrics", "OBG", "Radiology", "Anaesthesia", "ENT"):
            w = dr.textlength(sp, font=sf) + 44
            if x + w > R:
                x, yy = L, yy + 70
            on = sp == "Surgery"
            dr.rounded_rectangle((x, yy, x + w, yy + 58), 29, fill=TH["clue"] if on else TH["card"],
                                 outline=TH["acc"] if on else TH["line"], width=2)
            dr.text((x + 22, yy + 13), sp, font=sf, fill=TH["acc"] if on else TH["muted"])
            x += w + 12
        dr.text((L, yy + 96), "Curriculum: India · US · UK", font=font("SemiBold", 28), fill=TH["muted"])


OUTLINE = ["Epidemiology and risk factors", "How gastric cancer presents", "Staging: TNM", "Endoscopy and imaging", "Surgery: D2 gastrectomy", "Perioperative chemotherapy"]


def s_outline(fr, dr, lt, D, v, vd):
    step_tag(dr, 400, 2, "CHECK THE OUTLINE")
    headline(dr, 480, [("Rename, reorder,\nremove. ", "#FFFFFF"), ("Your call.", TH["acc"])], 72)
    y0 = 730
    rh = 104
    swap = ease(prog(lt, 1.9, 0.6))        # "Imaging" moves above "Alvarado score"
    for i, name in enumerate(OUTLINE):
        a = ease(prog(lt, 0.15 + 0.12 * i, 0.3))
        if a <= 0:
            continue
        pos = i
        if i == 2:
            pos = 2 + swap
        elif i == 3:
            pos = 3 - swap
        y = y0 + pos * (rh + 16) + 24 * (1 - a)
        moving = i == 3 and 0 < swap < 1
        x = L + (14 if moving else 0)
        dr.rounded_rectangle((x, y, R - (0 if moving else 0), y + rh), 20,
                             fill=TH["card"], outline=TH["acc"] if (i == 3 and 1.8 < lt < 3.2) else TH["line"], width=3)
        nf = font("Bold", 30)
        dr.text((x + 30, y + 33), f"{int(round(pos)) + 1:02d}", font=nf, fill=TH["acc"])
        dr.text((x + 100, y + 30), name, font=font("SemiBold", 36), fill="#FFFFFF")
        # drag handle
        for k in range(3):
            dr.rounded_rectangle((R - 70, y + 38 + 12 * k, R - 34, y + 42 + 12 * k), 2, fill=TH["muted"])


FEATURES = ["Clinical outline", "Tables", "Flowcharts", "Speaker notes"]


def s_deck(fr, dr, lt, D, v, vd):
    step_tag(dr, 400, 3, "GET THE DECK")
    headline(dr, 480, [("Editable deck in\n", "#FFFFFF"), ("under 2 minutes", TH["acc"])], 72)
    # slides arrive one by one onto a stack
    n = len(SLIDES_SH)
    slot = max(1.0, (D - 1.2) / n)
    y_slide = 760
    for i, (im, pad) in enumerate(SLIDES_SH):
        t0 = 0.3 + i * slot
        p = prog(lt, t0, 0.55)
        if p <= 0:
            break
        e = back(p) if p < 1 else 1
        settled = lt > t0 + slot          # older slides tuck behind, slightly up and smaller
        depth = sum(1 for j in range(i + 1, n) if lt > 0.3 + j * slot + 0.3)
        scale = 1 - 0.05 * depth
        src = im if depth == 0 else BLANK_SH[0]          # behind the front slide: plain card, no half-hidden text
        im2 = src if scale == 1 else src.resize((int(src.width * scale), int(src.height * scale)), Image.LANCZOS)
        x = (RW - im2.width) / 2 + (1 - e) * 700
        y = y_slide - pad - 34 * depth
        paste(fr, im2, x, y, 1.0 if depth < 3 else 0.0)
    # feature chips light up while the voice lists them
    y = 1290
    x = L
    rows = [[], []]
    cf = font("Bold", 30)
    for k, ftxt in enumerate(FEATURES):
        w = dr.textlength(ftxt, font=cf) + 56
        if x + w > R:
            x = L; rows[0], rows[1] = rows[0], rows[1]
            y += 86
        on_at = v + vd * (0.48 + 0.13 * k)
        on = lt >= on_at
        a = ease(prog(lt, on_at - 0.15, 0.25))
        dr.rounded_rectangle((x, y, x + w, y + 70), 35, fill=TH["card"],
                             outline=TH["acc"] if a > 0 else TH["line"], width=3)
        dr.text((x + 28, y + 16), ftxt, font=cf, fill=TH["acc"] if on else TH["muted"])
        x += w + 16


def s_edit(fr, dr, lt, D, v, vd):
    headline(dr, 400, [("Edit. ", "#FFFFFF"), ("Download.\n", TH["acc"]), ("Present.", "#FFFFFF")], 84)
    im, pad = SLIDES_SH[1]
    paste(fr, im, (RW - im.width) / 2, 680 - pad)
    # live edit: a caret moves into the title and a word gets highlighted
    if lt > 0.6:
        a = ease(prog(lt, 0.6, 0.3))
        sx = (RW - im.width) / 2 + pad            # slide's left edge on the frame
        tw = dr.textlength("How gastric cancer presents", font=font("Bold", 40))
        dr.rounded_rectangle((sx + 28, 680 + 14, sx + 40 + tw + 14, 680 + 80), 8, outline=TH["acc"], width=4)
    # download button -> file chip
    y = 1210
    pressed = lt > 2.0
    bw = 520
    dr.rounded_rectangle(((RW - bw) / 2, y, (RW + bw) / 2, y + 96), 48,
                         fill=TH["acc"] if pressed else TH["card"], outline=TH["acc"], width=3)
    bf = font("Bold", 36)
    bt = "Download .pptx"
    dr.text(((RW - dr.textlength(bt, font=bf)) / 2, y + 26), bt, font=bf, fill=TH["on_acc"] if pressed else TH["acc"])
    if lt > 2.4:
        a = ease(prog(lt, 2.4, 0.4))
        f = font("SemiBold", 32)
        t = "Opens in PowerPoint · Keynote · Google Slides"
        dr.text(((RW - dr.textlength(t, font=f)) / 2, y + 130 + 20 * (1 - a)), t, font=f, fill="#FFFFFF")
        t2 = "16:9  ·  fully editable"
        dr.text(((RW - dr.textlength(t2, font=f)) / 2, y + 186 + 20 * (1 - a)), t2, font=f, fill=TH["muted"])


def s_cta(fr, dr, lt, D, v, vd):
    p = back(prog(lt, 0.0, 0.5)) if lt < 0.5 else 1
    # lime block like the take-home box
    bx0, by0, bx1, by1 = L, 430, R, 700
    dr.rounded_rectangle((bx0, by0 + 40 * (1 - p), bx1, by1 + 40 * (1 - p)), 34, fill=TH["acc"])
    f = font("ExtraBold", 84)
    dr.text((bx0 + 56, by0 + 50 + 40 * (1 - p)), "Your first deck", font=f, fill=TH["on_acc"])
    dr.text((bx0 + 56, by0 + 150 + 40 * (1 - p)), "is free.", font=f, fill=TH["on_acc"])
    a = ease(prog(lt, 0.6, 0.4))
    if a > 0:
        uf = font("ExtraBold", 64)
        w = dr.textlength(URL, font=uf)
        y = 800 + 20 * (1 - a)
        dr.rounded_rectangle(((RW - w) / 2 - 44, y, (RW + w) / 2 + 44, y + 120), 60, fill=TH["card"], outline=TH["acc"], width=4)
        dr.text(((RW - w) / 2, y + 22), URL, font=uf, fill="#FFFFFF")
    a3 = ease(prog(lt, 1.4, 0.5))
    if a3 > 0:
        im, pad = CTA_SLIDE
        paste(fr, im, (RW - im.width) / 2, 1150 - pad + 30 * (1 - a3), a3)
    a2 = ease(prog(lt, 1.1, 0.4))
    if a2 > 0:
        f2 = font("SemiBold", 34)
        for k, t in enumerate(("Sign in with Google to start", "For MBBS, PG residents and surgeons")):
            dr.text(((RW - dr.textlength(t, font=f2)) / 2, 990 + 56 * k + 16 * (1 - a2)), t, font=f2, fill=TH["muted"])


SCENES = [("l1", s_hook), ("l2", s_topic), ("l3", s_outline), ("l4", s_deck), ("l5", s_edit), ("l6", s_cta)]
MIN_LEN = {"l1": 3.0, "l2": 3.2, "l3": 3.4, "l4": 7.5, "l5": 5.0, "l6": 4.0}


def timeline(durs):
    t, rows = 0.0, []
    for key, fn in SCENES:
        v = 0.3
        D = max(MIN_LEN[key], v + durs[key] + 0.5)
        if key == "l6":
            D += 2.2                       # hold the call to action
        rows.append((key, fn, t, D, v, durs[key]))
        t += D
    return rows, t


XF = 0.3   # crossfade between scenes


def draw_scene(row, t):
    key, fn, t0, D, v, vd = row
    fr = BASE.convert("RGBA").copy()
    dr = ImageDraw.Draw(fr)
    fn(fr, dr, t - t0, D, v, vd)
    return fr


def frame(rows, t):
    for i, row in enumerate(rows):
        key, fn, t0, D, v, vd = row
        if t0 <= t < t0 + D or i == len(rows) - 1:
            cur = draw_scene(row, t)
            if i + 1 < len(rows) and t > t0 + D - XF:
                nxt = draw_scene(rows[i + 1], t)
                cur = Image.blend(cur, nxt, (t - (t0 + D - XF)) / XF)
            return cur.convert("RGB")


# ---------- sound ----------
def load_clip(path):
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    a = np.frombuffer(raw, dtype=np.float32).copy()
    nz = np.flatnonzero(np.abs(a) > 0.01)
    a = a[max(0, nz[0] - 600): nz[-1] + 1800] if len(nz) else a
    a = a / (np.sqrt(np.mean(a[np.abs(a) > 0.005] ** 2)) + 1e-9) * 0.13
    return np.tanh(a * 1.3) / 1.3


def ad_music(total, starts):
    beat = 60 / music.CHILL_BPM
    bar = 4 * beat
    m = music.Mix(total)
    m.add(0, music.crackle(total), 0.2)
    t, i = 0.0, 0
    while t < total - 0.05:
        chord, root = music.LOFI[i % 4]
        d = min(bar, total - t) + 0.2
        m.add(t, music.epiano(chord, d), 0.42)
        m.add(t, music.sub(root, min(bar, total - t)), 0.18)
        t += bar; i += 1
    t, k = starts[1], 0
    while t < total - 1.2:
        pos = k % 8
        swing = 0.07 * beat if pos % 2 else 0.0
        if pos in (0, 5):
            m.add(t, music.soft_kick(0.55))
        if pos in (2, 6):
            m.add(t, music.soft_snare(0.22))
        m.add(t + swing, music.soft_hat(0.07 if pos % 2 else 0.1))
        t += beat / 2; k += 1
    for s in starts[1:]:
        m.add(s, music.marimba("E5", 0.16))
    for j, n in enumerate(("C5", "E5", "G5", "C6")):
        m.add(starts[-1] + 0.1 + 0.1 * j, music.bell(n, 0.18))
    out = music.lowpass(m.buf[: int(total * SR)], 7000)
    n = len(out)
    fade = np.ones(n)
    fo = int(1.2 * SR)
    fade[-fo:] = np.linspace(1, 0, fo)
    out = out * fade
    return np.tanh(1.1 * out / (np.max(np.abs(out)) + 1e-9)) / np.tanh(1.1) * 0.85


def mix(bed, clips, places, duck=0.25, bed_gain=0.75):
    voice = np.zeros_like(bed)
    gate = np.zeros_like(bed)
    for key, t0 in places.items():
        a = clips[key]
        i = int(t0 * SR)
        j = min(len(bed), i + len(a))
        voice[i:j] += a[: j - i]
        gate[max(0, i - int(0.15 * SR)): min(len(bed), j + int(0.25 * SR))] = 1
    win = int(0.12 * SR)
    gate = np.convolve(gate, np.ones(win) / win, mode="same")
    out = bed * bed_gain * (1 - (1 - duck) * gate) + voice
    return out / max(1.0, float(np.max(np.abs(out))) / 0.97)


def build(clips, out):
    durs = {k: len(v) / SR for k, v in clips.items()}
    rows, total = timeline(durs)
    starts = [r[2] for r in rows]
    places = {r[0]: r[2] + r[4] for r in rows}
    audio = mix(ad_music(total, starts), clips, places)
    wav = Path(out).with_suffix(".wav")
    with wave.open(str(wav), "w") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((audio * 32000).astype(np.int16).tobytes())
    tmp = Path(out).with_name(Path(out).stem + ".part.mp4")
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                           "-s", f"{RW}x{RH}", "-r", str(FPS), "-i", "-", "-i", str(wav),
                           "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                           "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(tmp)],
                          stdin=subprocess.PIPE)
    for i in range(int(total * FPS)):
        ff.stdin.write(frame(rows, i / FPS).tobytes())
    ff.stdin.close()
    if ff.wait() == 0:
        tmp.rename(out)
    wav.unlink(missing_ok=True)
    return rows, total


def kokoro_clips():
    import voice
    voice.SPEED = 1.0
    return {k: voice.say_human(t, "af_heart")[0] for k, t in LINES.items()}


if __name__ == "__main__":
    if sys.argv[1] == "--kokoro":
        clips = kokoro_clips()
    else:
        d = Path(sys.argv[1])
        clips = {k: load_clip(d / f"{k}.wav") for k in LINES}
    rows, total = build(clips, sys.argv[2])
    print(sys.argv[2], round(total, 1), "s;", [(r[0], round(r[2], 1), round(r[3], 1)) for r in rows])
