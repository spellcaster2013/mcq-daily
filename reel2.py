"""MCQ reel v2 (redesign after the six-agent review).

Frame 0 = hook + stem (no blank title card) -> options stagger in -> timer + comment prompt
-> elimination reveal + reason -> pearl "save this" panel with follow strip -> fades back to
frame 0 so the reel loops.

python reel2.py SB052-03 demo/reel_v2.mp4
"""
import json, math, random, struct, subprocess, sys, wave
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

import bot
from bot import font, text_block, options_height, LETTERS, INK, MUTED, BG, GREEN, GREEN_BG, CARD, LINE

RW, RH, FPS = 1080, 1920, 30
L, R = 80, 940                 # keep clear of Instagram's right-hand buttons
CW = R - L
TOP = 250                      # below the Reels header
SAFE_BOTTOM = 1480             # caption/username overlay starts lower down
SRC_Y = 1532
RED = "#D92D20"


# ---------- helpers ----------
def clamp(p): return 0.0 if p < 0 else 1.0 if p > 1 else p
def prog(t, a, dur): return clamp((t - a) / dur)
def out_cubic(p): return 1 - (1 - p) ** 3
def in_out(p): return 4 * p ** 3 if p < .5 else 1 - (-2 * p + 2) ** 3 / 2
def out_back(p, s=1.4): return 1 + (s + 1) * (p - 1) ** 3 + s * (p - 1) ** 2


def hexrgb(h): h = h.lstrip("#"); return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def put(fr, img, x, y, alpha=1.0, mask=None):
    if alpha <= 0.004:
        return
    if alpha >= 0.996 and mask is None:
        fr.paste(img, (round(x), round(y)))
        return
    m = mask if mask is not None else Image.new("L", img.size, 255)
    if alpha < 0.996:
        m = m.point(lambda v: int(v * alpha))
    fr.paste(img, (round(x), round(y)), m)


def canvas(color=BG):
    img = Image.new("RGB", (RW, RH), color)
    return img, ImageDraw.Draw(img)


def pill(dr, x, y, text, size, fg, bg, pad=(28, 14), weight="Bold"):
    f = font(weight, size)
    w = dr.textlength(text, font=f)
    dr.rounded_rectangle((x, y, x + w + 2 * pad[0], y + size + 2 * pad[1] + 4), (size + 2 * pad[1]) // 2, fill=bg)
    dr.text((x + pad[0], y + pad[1] - 2), text, font=f, fill=fg)
    return x + w + 2 * pad[0], y + size + 2 * pad[1] + 4


def source_text(q):
    return q.get("chapter", "").replace("Ch ", "Sabiston 22e  ·  Ch ", 1)


def draw_source(dr, q, fill=MUTED):
    t = source_text(q)
    for sz in (30, 28, 26, 24, 22):
        f = font("SemiBold", sz)
        if dr.textlength(t, font=f) <= CW:
            break
    dr.text(((RW - dr.textlength(t, font=f)) / 2, SRC_Y), t, font=f, fill=fill)


def hook_text(q):
    if q.get("hook"):
        return q["hook"]
    topic = q.get("topic") or q.get("chapter", "").split("·")[-1].strip()
    return f"{topic}. One question. No Googling."


READ_WPS = 2.5      # words per second a resident reads dense clinical text on a phone
THINK = 4.0         # seconds to decide after reading


def timer_secs(q):
    """Time to read the stem and options, then think. The stem is on screen ~2 s before the timer."""
    words = len(q["stem"].split()) + sum(len(o.split()) for o in q["options"])
    return int(max(8, min(22, round(words / READ_WPS + THINK - 2))))


def stem_with_marks(dr, xy, text, size, marks, spacing=1.3):
    """Wrapped stem text with soft highlight bars behind the given phrases."""
    f = font("SemiBold", size)
    x0, y = xy
    step = int(size * spacing)
    lines = bot.wrap(dr, text, f, CW)
    # character offset of each line in the original text
    pos, spans = 0, []
    for ln in lines:
        i = text.find(ln, pos)
        spans.append(i); pos = i + len(ln)
    for li, ln in enumerate(lines):
        ly = y + li * step
        for phrase, col in marks:
            p = text.find(phrase)
            a, b = p, p + len(phrase)
            la, lb = spans[li], spans[li] + len(ln)
            s0, s1 = max(a, la), min(b, lb)
            if s0 < s1:
                xa = x0 + dr.textlength(ln[:s0 - la], font=f)
                xb = x0 + dr.textlength(ln[:s1 - la], font=f)
                dr.rounded_rectangle((xa - 6, ly - 2, xb + 6, ly + size + 10), 8, fill=col)
        dr.text((x0, ly), ln, font=f, fill=INK)
    return y + len(lines) * step


# ---------- layout ----------
def layout(q, d):
    """Pick font sizes so hook + stem + options fit above the prompt row."""
    _, dr = canvas()
    hook = hook_text(q)
    for hs, ss, os_ in ((72, 50, 46), (68, 48, 44), (64, 46, 42), (60, 46, 40), (56, 44, 40),
                        (56, 42, 38), (52, 40, 36), (48, 38, 34), (44, 34, 30)):
        y = TOP + 80
        y = text_block(dr, (L, y), hook, "ExtraBold", hs, CW, dry=True, spacing=1.18) + 28
        y = text_block(dr, (L, y), q["stem"], "SemiBold", ss, CW, dry=True, spacing=1.3) + 40
        if y + options_height(dr, q, os_) <= 1270:
            break
    return hook, hs, ss, os_


def build_layers(q, d):
    hook, hs, ss, os_ = layout(q, d)
    acc = d["accent"]
    clues = [c for c in q.get("clues", []) if c in q["stem"]]
    key = q.get("key_clue") if q.get("key_clue") and q["key_clue"] in q["stem"] else None

    def make_base(n_clues, key_on):
        b, bd = canvas()
        pill(bd, L, TOP, "NEET SS  ·  INI SS  ·  SURGERY", 26, "#FFFFFF", acc)
        yy = text_block(bd, (L, TOP + 80), hook, "ExtraBold", hs, CW, fill=acc, spacing=1.18) + 28
        marks = [(c, "#FCE8C3") for c in clues[:n_clues]] + ([(key, "#CDEFD9")] if key and key_on else [])
        yy = stem_with_marks(bd, (L, yy), q["stem"], ss, marks) + 40
        draw_source(bd, q)
        return b, yy

    base, y = make_base(0, False)
    bases = [make_base(k, False)[0] for k in range(len(clues) + 1)]
    base_key = make_base(len(clues), True)[0] if key else bases[-1]
    dr = ImageDraw.Draw(base)
    opt_y = y

    # option cards: render ask + reveal states with bot.option_rows, narrowed to x 80..940
    ask, adr = canvas(); bot.option_rows(adr, q, opt_y, os_, "ask", d)
    rev, rdr = canvas(); bot.option_rows(rdr, q, opt_y, os_, "reveal", d)
    cards, yy = [], opt_y
    for o in q["options"]:
        th = text_block(adr, (0, 0), o, "SemiBold", os_, R - L - 140, dry=True)
        h = max(th + 44, 96)
        box = (L - 4, yy - 4, R + 5, yy + h + 5)
        cards.append(dict(y=yy, h=h, box=box, ask=ask.crop(box), rev=rev.crop(box)))
        yy += h + 18
    win = LETTERS.index(q["answer"])
    # glow behind the correct card
    c = cards[win]
    g = Image.new("L", (CW + 80, c["h"] + 80), 0)
    ImageDraw.Draw(g).rounded_rectangle((40, 40, CW + 40, c["h"] + 40), 28, fill=255)
    glow = (Image.new("RGB", g.size, GREEN), g.filter(ImageFilter.GaussianBlur(18)), L - 40, c["y"] - 40)

    # header swap sprite ("ANSWER D") drawn over the chip row
    hdr = Image.new("RGB", (CW, 76), BG)
    pill(ImageDraw.Draw(hdr), 0, 0, f"ANSWER  {q['answer']}", 40, "#FFFFFF", GREEN, pad=(26, 14), weight="ExtraBold")

    # reason line under the cards
    rimg = Image.new("RGB", (CW, 300), BG)
    rh = text_block(ImageDraw.Draw(rimg), (0, 0), q["reason"], "SemiBold", 40, CW, fill=INK, spacing=1.28)
    reason = (rimg.crop((0, 0, CW, rh + 6)), yy + 6)

    # prompt row: "Comment A, B, C or D" pill (left) + timer ring (right)
    prompts = []
    for i, txt in enumerate(("Comment A, B, C or D", "Hold screen to pause", "Know it? Comment now", "Lock it in")):
        pimg = Image.new("RGB", (660, 110), BG)
        pill(ImageDraw.Draw(pimg), 0, 18, txt, 40, "#FFFFFF", RED if i == 3 else INK, pad=(30, 18))
        prompts.append(pimg)
    prompt = (prompts, L, 1330)

    left2 = sorted([LETTERS[win], LETTERS[_last_wrong(q)]])
    nimg = Image.new("RGB", (860, 120), BG)
    pill(ImageDraw.Draw(nimg), 0, 14, f"{left2[0]} or {left2[1]}. Locked in?", 46, "#FFFFFF", d["accent"], pad=(32, 18), weight="ExtraBold")
    note = (nimg, L, 1325)

    return dict(bases=bases, base_key=base_key, n_clues=len(clues), note=note, base=base, cards=cards, win=win, glow=glow, hdr=hdr, reason=reason, prompt=prompt,
                end=yy, frame0=None, pearl=(pp := pearl_panel(q, d)),
                strip=(pp.crop(STRIP_BOX[0]), STRIP_BOX[0][:2]))


STRIP_BOX = [None]


def pearl_panel(q, d):
    acc = d["accent"]
    img, dr = canvas()
    pill(dr, L, TOP, "HIGH-YIELD  \u00b7  SAVE THIS", 28, "#FFFFFF", acc)
    # take-home block: pearl in white on the brand's dark colour, so it is the first thing seen
    y = TOP + 100
    pad = 40
    inner = CW - 2 * pad
    for sz in (64, 60, 56, 52, 48, 44):
        th = text_block(dr, (0, 0), q["pearl"], "ExtraBold", sz, inner, dry=True, spacing=1.22)
        if th <= 400:
            break
    dr.rounded_rectangle((L, y, R, y + th + 2 * pad - 10), 28, fill=d.get("dark", "#2A1410"))
    text_block(dr, (L + pad, y + pad - 4), q["pearl"], "ExtraBold", sz, inner, fill="#FFFFFF", spacing=1.22)
    y += th + 2 * pad - 10 + 44
    a = q["answer"]
    y = text_block(dr, (L, y), f"Answer {a}: {q['options'][LETTERS.index(a)]}", "Bold", 44, CW, fill=GREEN, spacing=1.22) + 24
    expl = q.get("explanation") or q["reason"]
    for esz in (40, 38, 36, 34, 32, 30):
        if y + text_block(dr, (0, 0), expl, "Regular", esz, CW, dry=True, spacing=1.36) <= 1250:
            break
    y = text_block(dr, (L, y), expl, "Regular", esz, CW, fill="#3A3A3A", spacing=1.36)
    # follow strip sits right under the content (no empty gap), never below the safe zone
    fy = min(max(y + 50, 1000), 1340)
    f = font("Bold", 40)
    t = "Follow @scalpelxlab"
    dr.rounded_rectangle((L, fy, R, fy + 100), 50, fill=acc)
    STRIP_BOX[0] = (L - 10, fy - 10, R + 10, fy + 110)
    dr.text(((RW - dr.textlength(t, font=f)) / 2, fy + 25), t, font=f, fill="#FFFFFF")
    sub = "2 surgery MCQs daily  \u00b7  Save for revision"
    f2 = font("SemiBold", 30)
    dr.text(((RW - dr.textlength(sub, font=f2)) / 2, fy + 122), sub, font=f2, fill=MUTED)
    draw_source(dr, q)
    return img


def ring(left, total, d, scale=1.0):
    """Timer ring sprite, 2x supersampled."""
    S, r = 2, 80
    size = 2 * (r + 16)
    im = Image.new("RGB", (size * S, size * S), BG)
    dr = ImageDraw.Draw(im)
    c = size * S / 2
    rr = r * S * scale
    urgent = left <= 3
    col = RED if urgent else ACC_HOLDER[0]
    dr.ellipse((c - rr, c - rr, c + rr, c + rr), fill="#FFFFFF", outline=LINE, width=9 * S)
    frac = clamp(left / total)
    if frac > 0:
        dr.arc((c - rr, c - rr, c + rr, c + rr), -90, -90 + 360 * frac, fill=col, width=12 * S)
    if left > 5:
        return im.resize((size, size), Image.LANCZOS)
    n = str(max(1, math.ceil(left)))
    f = font("ExtraBold", int(78 * S * scale))
    dr.text((c - dr.textlength(n, font=f) / 2, c - 52 * S * scale), n, font=f, fill=RED if urgent else INK)
    return im.resize((size, size), Image.LANCZOS)


ACC_HOLDER = ["#B4432F"]


# ---------- timeline ----------
def _wrong_order(q):
    win = LETTERS.index(q["answer"])
    wrong = [i for i in range(4) if i != win]
    if q.get("trap") in LETTERS:            # the most tempting wrong option stays till last
        t = LETTERS.index(q["trap"]); wrong.remove(t); random.Random(q["id"]).shuffle(wrong); return wrong + [t]
    random.Random(q["id"]).shuffle(wrong)
    return wrong


def _last_wrong(q):
    return _wrong_order(q)[-1]


REVEAL_MODE = ["fifty"]
MUSIC = [False]          # True: generated music bed (music.py) instead of plain sound effects   # "fifty": 2 wrong out, pause, last wrong out | "slow": one by one


def timeline(q):
    T = timer_secs(q)
    t_opts = 0.9                       # options start
    t_timer = t_opts + 4 * 0.2 + 0.3   # timer starts once D is in
    t_rev = t_timer + T
    win = LETTERS.index(q["answer"])
    wrong = _wrong_order(q)
    if REVEAL_MODE[0] == "fifty" and T > 12:      # long wait already: keep the 50:50 hold short
        elim = {wrong[0]: 0.15, wrong[1]: 0.25, wrong[2]: 1.45}
        correct, note = 1.7, ("left2", 0.4, 1.45)
    elif REVEAL_MODE[0] == "fifty":
        elim = {wrong[0]: 0.15, wrong[1]: 0.25, wrong[2]: 2.45}
        correct, note = 2.75, ("left2", 0.45, 2.45)
    else:
        elim = {wrong[0]: 0.3, wrong[1]: 1.3, wrong[2]: 2.3}
        correct, note = 3.1, None
    t_pearl = t_rev + correct + 2.6
    t_loop = t_pearl + 4.2
    total = t_loop + 0.2
    # "bounce" outline between the two remaining cards, speeding up, landing on the answer
    bounce = []
    if REVEAL_MODE[0] == "fifty":
        t, gaps, k = 0.55, [0.3, 0.24, 0.19, 0.15, 0.12, 0.1, 0.1], 0
        seq = [wrong[2], win]
        while t < correct - 0.05:
            bounce.append((t, seq[k % 2]))
            t += gaps[min(k, len(gaps) - 1)]; k += 1
        bounce.append((correct - 0.05, win))
    n_cl = len([c for c in q.get("clues", []) if c in q["stem"]])
    clue0 = 3.0
    clue_gap = min(2.5, max(1.5, (T - 4) / max(1, n_cl)))
    return dict(T=T, opts=t_opts, timer=t_timer, rev=t_rev, pearl=t_pearl, loop=t_loop, total=total,
                elim=elim, correct=correct, note=note, bounce=bounce, clue0=t_timer + 1.0, clue_gap=clue_gap)


def frame(Ly, tl, t, d):
    cards, win = Ly["cards"], Ly["win"]
    nc = 0
    for k in range(Ly["n_clues"]):
        if t >= tl["clue0"] + k * tl["clue_gap"]:
            nc = k + 1
    fr = (Ly["base_key"] if t >= tl["rev"] + tl["correct"] else Ly["bases"][nc]).copy()
    rev_t = t - tl["rev"]

    # cards
    for i, c in enumerate(cards):
        p = out_cubic(prog(t, tl["opts"] + 0.2 * i, 0.32))
        if p <= 0:
            continue
        x0, y0 = c["box"][0], c["box"][1] + 32 * (1 - p)
        if rev_t < 0:
            put(fr, c["ask"], x0, y0, p)
            continue
        if i == win:
            pc = out_cubic(prog(rev_t, tl["correct"], 0.22))
            if pc > 0:
                gimg, gmask, gx, gy = Ly["glow"]
                put(fr, gimg, gx, gy, 0.35 * pc, gmask)
            put(fr, c["ask"], x0, y0)
            if pc > 0:
                bump = 1 + 0.04 * math.sin(math.pi * prog(rev_t, tl["correct"], 0.35))
                img = c["rev"]
                if bump > 1.001:
                    w, h = img.size
                    img = img.resize((round(w * bump), round(h * bump)), Image.BICUBIC)
                    x0 -= (img.size[0] - w) / 2; y0 -= (img.size[1] - h) / 2
                put(fr, img, x0, y0, pc)
        else:
            pd = out_cubic(prog(rev_t, tl["elim"][i], 0.4))
            put(fr, c["ask"], x0, y0)
            put(fr, c["rev"], x0, y0, pd)

    # bounce outline between the last two options
    if tl["bounce"] and 0 <= rev_t < tl["correct"] + 0.05:
        cur = None
        for bt, idx in tl["bounce"]:
            if rev_t >= bt:
                cur = idx
        if cur is not None:
            c = cards[cur]
            ImageDraw.Draw(fr).rounded_rectangle((L - 8, c["y"] - 8, R + 8, c["y"] + c["h"] + 8), 30,
                                                 outline=d["accent"], width=7)

    # header swap
    # bounce outline between the last two options
    if tl["bounce"] and 0 <= rev_t < tl["correct"] + 0.05:
        cur = None
        for bt, idx in tl["bounce"]:
            if rev_t >= bt:
                cur = idx
        if cur is not None:
            c = cards[cur]
            ImageDraw.Draw(fr).rounded_rectangle((L - 8, c["y"] - 8, R + 8, c["y"] + c["h"] + 8), 30,
                                                 outline=d["accent"], width=7)

    if rev_t >= tl["correct"]:
        put(fr, Ly["hdr"], L, TOP, out_cubic(prog(rev_t, tl["correct"], 0.25)))
    if tl["note"] and Ly.get("note"):
        _, n0, n1 = tl["note"]
        if n0 <= rev_t < n1 + 0.3:
            a = out_cubic(prog(rev_t, n0, 0.3)) * (1 - out_cubic(prog(rev_t, n1, 0.3)))
            nimg, nx, ny = Ly["note"]
            put(fr, nimg, nx, ny + 20 * (1 - out_cubic(prog(rev_t, n0, 0.3))), a)

    # prompt + timer during the countdown
    if tl["timer"] - 0.3 <= t < tl["rev"] + 0.3:
        pin = out_cubic(prog(t, tl["timer"] - 0.3, 0.3))
        pout = out_cubic(prog(t, tl["rev"], 0.25))
        a = pin * (1 - pout)
        pimgs, px, py = Ly["prompt"]
        k = min(2, int((t - tl["timer"]) // 5)) if t >= tl["timer"] else 0
        if tl["rev"] - t <= 3:
            k = len(pimgs) - 1
        put(fr, pimgs[k], px, py + 24 * (1 - pin), a)
        left = tl["rev"] - t if t >= tl["timer"] else tl["T"]
        sc = 1.0
        if 0 < left <= 3:
            ph = (3 - left) % 1.0
            sc = 1 + 0.08 * math.sin(math.pi * clamp(ph / 0.35))
        rg = ring(max(left, 0.001), tl["T"], d, sc)
        put(fr, rg, R - rg.size[0], 1330 + 55 - rg.size[1] / 2, a)

    # reason line
    if rev_t >= tl["correct"] + 0.4:
        rimg, ry = Ly["reason"]
        pr = out_cubic(prog(rev_t, tl["correct"] + 0.4, 0.35))
        put(fr, rimg, L, ry + 24 * (1 - pr), pr)

    # pearl panel slides up, then the reel fades back to frame 0 for the loop
    if t >= tl["pearl"]:
        p = in_out(prog(t, tl["pearl"], 0.4))
        y = RH * (1 - p)
        fr.paste(Ly["pearl"], (0, round(y)))
        pt = t - tl["pearl"] - 2.1
        if 0 <= pt < 0.5 and Ly.get("strip"):
            sc = 1 + 0.04 * math.sin(math.pi * pt / 0.5)
            simg, (sx, sy) = Ly["strip"]
            w, h = simg.size
            big = simg.resize((round(w * sc), round(h * sc)), Image.BICUBIC)
            fr.paste(big, (round(sx - (big.size[0] - w) / 2), round(sy - (big.size[1] - h) / 2)))
    if t >= tl["loop"]:                       # fade to plain background, then hard cut to frame 0
        fr = Image.blend(fr, Image.new("RGB", (RW, RH), BG), clamp((t - tl["loop"]) / 0.15))
    return fr


# ---------- sound ----------
SR = 44100


def tone(buf, t, f, dur, vol, tau, partials=((1, 1.0),), glide=None):
    s = int(t * SR)
    n = int(dur * SR)
    ph = 0.0
    for i in range(n):
        if s + i >= len(buf):
            break
        tt = i / SR
        ff = f if not glide else glide[0] + (glide[1] - glide[0]) * min(1, tt / 0.06)
        ph += 2 * math.pi * ff / SR
        env = min(1, tt / 0.003) * math.exp(-tt / tau)
        buf[s + i] += vol * env * sum(a * math.sin(k * ph) for k, a in partials)


def noise(buf, t, dur, vol, f0, f1, shape):
    s, n, y = int(t * SR), int(dur * SR), 0.0
    rnd = random.Random(7)
    for i in range(n):
        if s + i >= len(buf):
            break
        p = i / n
        fc = f0 + (f1 - f0) * p
        a = 1 - math.exp(-2 * math.pi * fc / SR)
        y += a * (rnd.uniform(-1, 1) - y)
        buf[s + i] += vol * shape(p) * y


def soundtrack(path, tl):
    buf = [0.0] * int(SR * tl["total"])
    # heartbeat bed
    t = 0.0
    while t < tl["total"] - 0.3:
        quiet = tl["rev"] + tl["correct"] - 0.2 <= t < tl["rev"] + tl["correct"] + 1.0
        if not quiet:
            v = 0.10 if t < tl["rev"] + tl["correct"] else 0.06
            tone(buf, t, 0, 0.35, v, 0.09, ((1, 1), (2, .3)), glide=(140, 55))
            tone(buf, t + 0.18, 0, 0.3, v * 0.6, 0.08, ((1, 1), (2, .3)), glide=(140, 55))
        t += 0.5 if tl["rev"] - 3 <= t < tl["rev"] + tl["correct"] else 1.0
    # option entry plucks
    for i in range(4):
        tone(buf, tl["opts"] + 0.2 * i, 784 * (1.12 ** i), 0.15, 0.08, 0.05, ((1, 1), (2, .2)))
    # countdown ticks
    for k in range(tl["T"]):
        tt = tl["timer"] + k
        last = tl["T"] - k <= 3
        tone(buf, tt, 2000 if last else (1600 if k % 2 == 0 else 1400), 0.08, 0.22 if last else 0.15,
             0.02 if last else 0.014, ((1, 1), (2.7, .35)))
    # riser into the reveal
    a = tl["rev"] + tl["correct"] - 0.9
    noise(buf, a, 0.85, 0.05, 400, 6000, lambda p: p * p)
    tone(buf, a, 0, 0.85, 0.05, 9, glide=(330, 1320))
    # correct chime (when the right card turns green)
    for i, e in tl["elim"].items():
        tone(buf, tl["rev"] + e, 0, 0.3, 0.16, 0.07, ((1, 1), (2, .4)), glide=(260, 120))
    c = tl["rev"] + tl["correct"]
    for j, f in enumerate((1046.5, 1318.5, 1568.0)):
        tone(buf, c + 0.06 * j, f, 1.0, 0.15, 0.35, ((1, 1), (2, .25), (3, .08)))
    tone(buf, c, 523.25, 1.0, 0.10, 0.35)
    # whoosh as the pearl panel comes up
    noise(buf, tl["pearl"], 0.4, 0.07, 300, 2500, lambda p: math.sin(math.pi * p) ** 2)
    tone(buf, tl["pearl"] + 0.35, 1318.5, 0.4, 0.09, 0.1)
    with wave.open(str(path), "w") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        k = math.tanh(1.2)
        w.writeframes(b"".join(struct.pack("<h", int(math.tanh(1.2 * v) / k * 30000)) for v in buf))


# ---------- build ----------
def build(q, d, out):
    ACC_HOLDER[0] = d["accent"]
    saved_w, bot.W = bot.W, R + L          # option cards span x 80..940
    try:
        return _build(q, d, out)
    finally:
        bot.W = saved_w


def _build(q, d, out):
    out = Path(out); out.parent.mkdir(parents=True, exist_ok=True)
    tl = timeline(q)
    Ly = build_layers(q, d)
    Ly["frame0"] = frame(Ly, tl, 0.0, d)
    wav = out.with_suffix(".wav")
    if MUSIC[0]:
        import music
        (music.write_chill if MUSIC[0] == "chill" else music.write)(wav, tl)
    else:
        soundtrack(wav, tl)
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                           "-s", f"{RW}x{RH}", "-r", str(FPS), "-i", "-", "-i", str(wav),
                           "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                           "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", str(out)],
                          stdin=subprocess.PIPE)
    for i in range(int(tl["total"] * FPS)):
        ff.stdin.write(frame(Ly, tl, i / FPS, d).tobytes())
    ff.stdin.close(); ff.wait()
    wav.unlink(missing_ok=True)
    return out, tl


if __name__ == "__main__":
    cfg = json.loads(Path("config.json").read_text())
    qs = json.loads(Path("questions.json").read_text())
    q = next(x for x in qs if x["id"] == sys.argv[1])
    o, tl = build(q, cfg["destinations"]["instagram"], sys.argv[2])
    print(o, {k: round(v, 2) for k, v in tl.items()})
