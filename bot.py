"""MCQ Daily bot.

Each run posts the next unused MCQ to every destination in config.json:
Telegram channels (4-slide album + quiz poll) and Instagram (@scalpelxlab
carousel via the Instagram API). Progress is recorded in state.json, and the
owner is warned privately when MCQs run low or something fails.

  python bot.py                       post for real (needs the env secrets)
  python bot.py --only instagram      post to one destination only
  python bot.py --preview             only draw the slides into out/, post nothing
  python bot.py --check               validate questions.json and print the stock
"""
import argparse
import shutil
import functools
import datetime as dt
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).parent
OUT = ROOT / "out"
IGDIR = ROOT / "ig"
W, H, M = 1080, 1350, 80
BG, INK, MUTED, CARD, LINE = "#F6F4EF", "#14171A", "#6B7278", "#FFFFFF", "#E3DFD6"
GREEN, GREEN_BG = "#178A4C", "#E4F5EA"
LETTERS = "ABCD"


@functools.lru_cache(maxsize=256)
def font(weight, size):
    return ImageFont.truetype(str(ROOT / "fonts" / f"Inter-{weight}.ttf"), size)


def wrap(draw, text, fnt, width):
    lines = []
    for para in text.split("\n"):
        line = ""
        for word in para.split():
            trial = f"{line} {word}".strip()
            if draw.textlength(trial, font=fnt) <= width or not line:
                line = trial
            else:
                lines.append(line)
                line = word
        lines.append(line)
    return lines


def text_block(draw, xy, text, weight, size, width, fill=INK, spacing=1.35, dry=False):
    """Draw wrapped text; return the y coordinate just below it."""
    fnt = font(weight, size)
    x, y = xy
    step = int(size * spacing)
    for line in wrap(draw, text, fnt, width):
        if not dry:
            draw.text((x, y), line, font=fnt, fill=fill)
        y += step
    return y


def fit(draw, text, weight, width, max_h, sizes, spacing=1.35):
    for size in sizes:
        if text_block(draw, (0, 0), text, weight, size, width, spacing=spacing, dry=True) <= max_h:
            return size
    return sizes[-1]


def one_line(draw, xy, text, weight, width, sizes, fill):
    """Draw text on one line, shrinking the font until it fits."""
    for size in sizes:
        f = font(weight, size)
        if draw.textlength(text, font=f) <= width:
            break
    draw.text(xy, text, font=f, fill=fill)


def badge(draw, d):
    name = d["badge"].upper()
    f = font("Bold", 26)
    tw = draw.textlength(name, font=f)
    draw.rounded_rectangle((M, 70, M + tw + 48, 126), 28, fill=d["accent"])
    draw.text((M + 24, 82), name, font=f, fill="#FFFFFF")


def header(draw, d, number, page):
    badge(draw, d)
    num = f"#{number:03d}"
    f2 = font("ExtraBold", 34)
    draw.text((W - M - draw.textlength(num, font=f2), 78), num, font=f2, fill=d["accent"])
    f3 = font("SemiBold", 24)
    draw.text((W - M - draw.textlength(page, font=f3), H - 92), page, font=f3, fill=MUTED)


def footer(draw, text, color=MUTED):
    one_line(draw, (M, H - 92), text, "SemiBold", W - 2 * M - 90, (24, 22, 20, 18), color)


def option_rows(draw, q, y, size, mode, d):
    width = W - 2 * M - 140
    for i, opt in enumerate(q["options"]):
        correct = LETTERS[i] == q["answer"]
        hi = mode == "reveal" and correct
        dim = mode == "reveal" and not correct
        th = text_block(draw, (0, 0), opt, "SemiBold", size, width, dry=True)
        h = max(th + 44, 96)
        draw.rounded_rectangle((M, y, W - M, y + h), 24, fill=GREEN_BG if hi else CARD,
                               outline=GREEN if hi else LINE, width=3 if hi else 2)
        cy = y + h // 2
        draw.ellipse((M + 22, cy - 28, M + 78, cy + 28),
                     fill=GREEN if hi else (LINE if dim else d["accent"]))
        lf = font("Bold", 28)
        lw = draw.textlength(LETTERS[i], font=lf)
        draw.text((M + 50 - lw / 2, cy - 18), LETTERS[i], font=lf, fill=MUTED if dim else "#FFFFFF")
        text_block(draw, (M + 104, y + (h - th) // 2 + 4), opt, "SemiBold", size, width,
                   fill=MUTED if dim else INK)
        y += h + 18
    return y


def options_height(draw, q, size):
    width = W - 2 * M - 140
    return sum(max(text_block(draw, (0, 0), o, "SemiBold", size, width, dry=True) + 44, 96) + 18
               for o in q["options"])


def new_slide(color=BG):
    img = Image.new("RGB", (W, H), color)
    return img, ImageDraw.Draw(img)


def tag_text(q, cfg):
    if q.get("chapter"):
        return f"SABISTON 22E · {q['chapter'].upper()}"
    return f"{q['topic'].upper()}  ·  {cfg['level_tag']}"


def slide_question(q, d, cfg, number, total=4):
    img, dr = new_slide()
    header(dr, d, number, f"1 / {total}")
    one_line(dr, (M, 170), tag_text(q, cfg), "SemiBold", W - 2 * M, (24, 22, 20, 18), MUTED)
    top, bottom = 230, H - 130
    for stem_size, opt_size in ((50, 34), (46, 32), (42, 30), (38, 28), (34, 26), (30, 24)):
        need = (text_block(dr, (0, 0), q["stem"], "Bold", stem_size, W - 2 * M, dry=True)
                + 40 + options_height(dr, q, opt_size))
        if need <= bottom - top:
            break
    y = text_block(dr, (M, top), q["stem"], "Bold", stem_size, W - 2 * M)
    option_rows(dr, q, y + 40, opt_size, "ask", d)
    footer(dr, d["swipe_text"], d["accent"])
    return img


def slide_answer(q, d, cfg, number, page="2 / 4"):
    img, dr = new_slide()
    header(dr, d, number, page)
    dr.text((M, 180), "Answer", font=font("ExtraBold", 72), fill=INK)
    dr.text((M + 330, 180), q["answer"], font=font("ExtraBold", 72), fill=GREEN)
    top, bottom = 320, H - 130
    for opt_size, why_size in ((34, 38), (32, 36), (30, 34), (28, 30), (26, 28)):
        need = (options_height(dr, q, opt_size) + 60
                + text_block(dr, (0, 0), q["reason"], "SemiBold", why_size, W - 2 * M, dry=True) + 50)
        if need <= bottom - top:
            break
    y = option_rows(dr, q, top, opt_size, "reveal", d) + 30
    dr.text((M, y), "WHY", font=font("Bold", 24), fill=d["accent"])
    text_block(dr, (M, y + 44), q["reason"], "SemiBold", why_size, W - 2 * M)
    footer(dr, d.get("answer_footer", "Swipe for the explanation  →"), d["accent"])
    return img


def slide_explanation(q, d, cfg, number, page="3 / 4"):
    img, dr = new_slide()
    header(dr, d, number, page)
    dr.text((M, 180), "Explanation", font=font("ExtraBold", 64), fill=INK)
    inner = W - 2 * M - 72
    pearl_size = fit(dr, q["pearl"], "SemiBold", inner, 230, (32, 30, 28, 26, 24))
    pearl_h = text_block(dr, (0, 0), q["pearl"], "SemiBold", pearl_size, inner, dry=True) + 110
    box_top = H - 140 - pearl_h
    body_h = box_top - 300 - 30
    size = fit(dr, q["explanation"], "Regular", W - 2 * M, body_h, (38, 36, 34, 32, 30, 28, 26, 24), 1.45)
    text_block(dr, (M, 300), q["explanation"], "Regular", size, W - 2 * M, spacing=1.45)
    dr.rounded_rectangle((M, box_top, W - M, box_top + pearl_h), 28, fill=d["dark"])
    dr.text((M + 36, box_top + 30), "HIGH-YIELD PEARL", font=font("Bold", 22), fill="#FFD166")
    text_block(dr, (M + 36, box_top + 74), q["pearl"], "SemiBold", pearl_size, inner, fill="#FFFFFF")
    ref = f"Topic ref: Sabiston 22e, {q['chapter'].split(' · ')[0]}. " if q.get("chapter") else ""
    footer(dr, (ref + ("" if d.get("no_disclaimer") else cfg["disclaimer"])).strip())
    return img


def slide_cta(q, d, cfg, number):
    img, dr = new_slide(d["dark"])
    badge(dr, d)
    y = text_block(dr, (M, 330), d.get("cta_title", "Got it right?"), "ExtraBold", 92, W - 2 * M, fill="#FFFFFF", spacing=1.1)
    y = text_block(dr, (M, y + 30), d["cta_line"], "SemiBold", 42, W - 2 * M, fill="#D9DEE2", spacing=1.4)
    dr.text((M, y + 70), d["cta_label"], font=font("Bold", 26), fill="#FFD166")
    lf = font("ExtraBold", 50)
    lw = dr.textlength(d["link"], font=lf)
    dr.rounded_rectangle((M, y + 122, M + lw + 80, y + 230), 54, fill="#FFFFFF")
    dr.text((M + 40, y + 144), d["link"], font=lf, fill=d["dark"])
    dr.text((M, y + 290), d.get("cta_footer", "Save this post.  Send it to a co-resident."),
            font=font("SemiBold", 32), fill="#FFFFFF")
    if not d.get("no_disclaimer"):
        dr.text((M, H - 92), cfg["disclaimer"], font=font("SemiBold", 24), fill="#9AA4AB")
    return img


# ---- Instagram teaser carousel (question / options / Telegram CTA) ----

def slide_q_only(q, d, cfg, number, page="1 / 3"):
    img, dr = new_slide()
    header(dr, d, number, page)
    one_line(dr, (M, 170), tag_text(q, cfg), "SemiBold", W - 2 * M, (24, 22, 20, 18), MUTED)
    dr.text((M, 250), "QUESTION", font=font("Bold", 30), fill=d["accent"])
    size = fit(dr, q["stem"], "Bold", W - 2 * M, 760, (72, 66, 60, 56, 52, 48, 44, 40))
    text_block(dr, (M, 320), q["stem"], "Bold", size, W - 2 * M, spacing=1.3)
    footer(dr, "Swipe for the options  \u2192", d["accent"])
    return img


def slide_options_only(q, d, cfg, number, page="2 / 3"):
    img, dr = new_slide()
    header(dr, d, number, page)
    dr.text((M, 180), "OPTIONS", font=font("Bold", 30), fill=d["accent"])
    line = d.get("opt_line", "Answer the poll in the comments. Let's see what everyone else thinks.")
    top, bottom = 250, H - 130
    lh = text_block(dr, (0, 0), line, "ExtraBold", 44, W - 2 * M, dry=True, spacing=1.25)
    for op in (40, 38, 36, 34, 32, 30, 28):
        if options_height(dr, q, op) + 20 + lh <= bottom - top:
            break
    y = option_rows(dr, q, top, op, "ask", d)
    text_block(dr, (M, y + 24), line, "ExtraBold", 44, W - 2 * M, fill=d["accent"], spacing=1.25)
    return img


def slide_cta_teaser(q, d, cfg, number):
    dd = dict(d)
    dd.update(cta_title="Not sure which is right?",
              cta_line=f"The answer and full explanation are on our Telegram channel. Look for the post: Answer to Instagram #{number:03d}.",
              cta_label="FIND IT FREE ON TELEGRAM",
              cta_footer="Save this post.  Send it to a co-resident.")
    return slide_cta(q, dd, cfg, number)


def slide_tg_answer(q, d, cfg, number):
    """Telegram answer card for an Instagram question: big question, smaller options."""
    img, dr = new_slide()
    header(dr, d, number, "1 / 2")
    dr.text((M, 170), f"ANSWER TO INSTAGRAM  \u00b7  #{number:03d}", font=font("SemiBold", 24), fill=MUTED)
    dr.text((M, 215), "Answer", font=font("ExtraBold", 72), fill=INK)
    dr.text((M + 330, 215), q["answer"], font=font("ExtraBold", 72), fill=GREEN)
    top, bottom = 330, H - 130
    for st, op, why in ((46, 28, 30), (42, 28, 28), (38, 26, 28), (34, 26, 26), (32, 24, 26), (28, 24, 24)):
        need = (text_block(dr, (0, 0), q["stem"], "Bold", st, W - 2 * M, dry=True) + 36
                + options_height(dr, q, op) + 50
                + text_block(dr, (0, 0), q["reason"], "SemiBold", why, W - 2 * M, dry=True) + 50)
        if need <= bottom - top:
            break
    y = text_block(dr, (M, top), q["stem"], "Bold", st, W - 2 * M)
    y = option_rows(dr, q, y + 36, op, "reveal", d) + 20
    dr.text((M, y), "WHY", font=font("Bold", 24), fill=d["accent"])
    text_block(dr, (M, y + 42), q["reason"], "SemiBold", why, W - 2 * M)
    footer(dr, "Explanation on the next slide  \u2192", d["accent"])
    return img


def render_tg_answer(q, d, cfg, number):
    OUT.mkdir(exist_ok=True)
    p1 = OUT / f"igans_{number:03d}_{q['id']}_1.png"
    p2 = OUT / f"igans_{number:03d}_{q['id']}_2.png"
    slide_tg_answer(q, d, cfg, number).save(p1, optimize=True)
    slide_explanation(q, d, cfg, number, "2 / 2").save(p2, optimize=True)
    return [p1, p2]


def render(q, d, key, cfg, number):
    OUT.mkdir(exist_ok=True)
    paths = []
    if d.get("style") == "teaser":
        slides = (slide_q_only, slide_options_only, slide_cta_teaser)
    elif d.get("style") == "quiz":     # question, options; no answer, no Telegram (answers come as comment replies)
        slides = (lambda *a: slide_q_only(*a, page="1 / 2"),
                  lambda *a: slide_options_only(*a, page="2 / 2"))
    elif d.get("style") == "reveal":   # question, options (comment first), answer + why, explanation, Telegram
        slides = (lambda *a: slide_q_only(*a, page="1 / 5"),
                  lambda *a: slide_options_only(*a, page="2 / 5"),
                  lambda *a: slide_answer(*a, page="3 / 5"),
                  lambda *a: slide_explanation(*a, page="4 / 5"),
                  slide_cta)
    elif d.get("no_cta"):
        slides = (lambda *a: slide_question(*a, total=3),
                  lambda *a: slide_answer(*a, page="2 / 3"),
                  lambda *a: slide_explanation(*a, page="3 / 3"))
    elif d.get("answer_in_comment"):  # question + CTA only; answer goes in a comment later
        slides = (lambda *a: slide_question(*a, total=2), slide_cta)
    else:
        slides = (slide_question, slide_answer, slide_explanation, slide_cta)
    for i, fn in enumerate(slides, 1):
        p = OUT / f"{key}_{number:03d}_{q['id']}_{i}.png"
        fn(q, d, cfg, number).save(p, optimize=True)
        paths.append(p)
    return paths


def options_text(q):
    return "\n".join(f"{LETTERS[i]}. {o}" for i, o in enumerate(q["options"]))


def telegram_caption(q, d, cfg, number):
    where = q.get("chapter") or q["topic"]
    return (f"{d['channel_name']} #{number:03d}  |  {where}\n\n{q['stem']}\n\n{options_text(q)}"
            f"\n\nAnswer and explanation on the next slides.")


def instagram_caption(q, d, cfg, number):
    if d.get("short_caption") and d.get("no_link"):   # no Telegram line at all
        return f"Save it for revision and send it to a co-resident.\n\n{d['hashtags']}"[:2200]
    if d.get("short_caption"):   # the slides carry the question; the caption is only the nudge + hashtags
        return ("Save it for revision and send it to a co-resident.\n\n"
                + ("" if d.get("style") == "reveal" else "Want instant answers? ")
                + f"2 more MCQs daily, free on Telegram: {d['link']} (link in bio)\n\n"
                f"{d['hashtags']}")[:2200]
    where = q.get("chapter") or q["topic"]
    if d.get("style") == "teaser":
        ask = ""
    elif d.get("answer_in_comment"):
        ask = ("Vote in the poll 👆 or comment A, B, C or D.\n"
               "Answer, explanation and how many of you got it right: in the comments in 12 hours. "
               "Follow so you don't miss it.\n")
    elif d.get("poll"):
        ask = "Answer in the poll 👆 Swipe for the answer and explanation, then see how many got it right in the Poll.\n"
    else:
        ask = "Comment your answer (A, B, C or D), then swipe for the explanation.\n"
    return (f"NEET SS · INI SS Surgery MCQ #{number:03d}\n{where} (Sabiston 22e)\n\n"
            f"{q['stem']}\n\n{options_text(q)}\n\n{ask}"
            "Save it for revision and send it to a co-resident.\n\n"
            f"Want instant answers? 2 more MCQs daily, free on Telegram: {d['link']} (link in bio)\n\n"
            f"{cfg['disclaimer']}\n\n{d['hashtags']}")[:2200]


# ---------- data ----------

def load_questions():
    qs = json.loads((ROOT / "questions.json").read_text(encoding="utf-8"))
    errors, seen = [], set()
    for q in qs:
        qid = q.get("id", "?")
        if qid in seen:
            errors.append(f"{qid}: duplicate id")
        seen.add(qid)
        for key in ("subject", "topic", "stem", "options", "answer", "reason", "explanation", "pearl"):
            if not q.get(key):
                errors.append(f"{qid}: missing '{key}'")
        if len(q.get("options", [])) != 4 or len(set(q.get("options", []))) != 4:
            errors.append(f"{qid}: needs exactly 4 different options")
        if q.get("answer") not in list(LETTERS):
            errors.append(f"{qid}: answer must be A, B, C or D")
        if any(len(o) > 100 for o in q.get("options", [])):
            errors.append(f"{qid}: an option is over 100 characters (Telegram poll limit)")
        if q.get("route") not in (None, "telegram", "instagram"):
            errors.append(f"{qid}: route must be telegram or instagram")
    return qs, errors


def load_state():
    p = ROOT / "state.json"
    return json.loads(p.read_text()) if p.exists() else {"posted": {}}


def save_state(state):
    (ROOT / "state.json").write_text(json.dumps(state, indent=1))


def last_chapter(qs, d):
    """Highest Sabiston chapter already written for this destination."""
    best = (0, "")
    for q in qs:
        if q["subject"] == d["subject"] and q.get("route") == d.get("route"):
            n = q.get("chapter", "")[3:].split(" ", 1)[0]
            if n.isdigit() and int(n) > best[0]:
                best = (int(n), q["chapter"])
    return best[1] or "unknown"


def stock(qs, state, key, d):
    done = set(state["posted"].get(d.get("posted_key", key), []))
    route = d.get("route")
    return [q for q in qs if q["subject"] == d["subject"] and q.get("route") == route and q["id"] not in done]


# ---------- telegram ----------

def tg(method, token, data=None, files=None):
    import requests
    for attempt in range(4):  # retry short network drops (connection reset, timeout)
        try:
            if files:
                for f in files.values():
                    f.seek(0)
            r = requests.post(f"https://api.telegram.org/bot{token}/{method}", data=data, files=files, timeout=120)
            break
        except (requests.ConnectionError, requests.Timeout) as e:
            if attempt == 3:
                raise
            print(f"telegram {method}: network error ({e}), retrying in {10 * (attempt + 1)} s")
            time.sleep(10 * (attempt + 1))
    body = r.json()
    if not body.get("ok"):
        raise RuntimeError(f"Telegram {method} failed: {body.get('description')}")
    return body["result"]


def post_telegram(token, chat_id, q, d, cfg, number, paths):
    media, files = [], {}
    for i, p in enumerate(paths):
        files[f"f{i}"] = open(p, "rb")
        item = {"type": "photo", "media": f"attach://f{i}"}
        if i == 0:
            item["caption"] = telegram_caption(q, d, cfg, number)[:1024]
        if i in (1, 2):
            item["has_spoiler"] = True
        media.append(item)
    try:
        tg("sendMediaGroup", token, {"chat_id": chat_id, "media": json.dumps(media)}, files)
    finally:
        for f in files.values():
            f.close()
    if cfg.get("send_quiz_poll"):
        tg("sendPoll", token, {
            "chat_id": chat_id, "type": "quiz", "is_anonymous": "true",
            "question": f"#{number:03d}  Your answer?",
            "options": json.dumps([f"{LETTERS[i]}. {o}"[:100] for i, o in enumerate(q["options"])]),
            "correct_option_id": LETTERS.index(q["answer"]),
            "explanation": q["reason"][:200],
        })


def ig_permalink(ig_token, cfg, state, number):
    """Link to the Instagram post with this number (matched by its caption), or None."""
    links = state.setdefault("ig_links", {})
    if str(number) in links:
        return links[str(number)]
    if not ig_token:
        return None
    try:
        uid = os.environ.get("IG_USER_ID") or cfg.get("ig_user_id")
        res = ig_call(cfg, "GET", f"{uid}/media", fields="permalink,caption", limit=50, access_token=ig_token)
        tag = f"Surgery MCQ #{number:03d}"
        for m in res.get("data", []):
            if tag in (m.get("caption") or "")[:80] and m.get("permalink"):
                links[str(number)] = m["permalink"]
                return m["permalink"]
    except Exception as e:
        print(f"could not get Instagram link for #{number:03d}: {e}")
    return None


def share_reels(token, chat_id, cfg, qs, state, ig_token=""):
    """Link earlier Instagram reels in the Telegram channel, one line + link each.
    Reels newer than 2 h are held back, so the 10:00 post carries the previous evening's
    reel and the 19:00 post carries that morning's reel."""
    now = dt.datetime.now(dt.timezone.utc)
    byid = {x["id"]: x for x in qs}
    picked = []
    for r in state.get("reels", []):
        age = (now - dt.datetime.fromisoformat(r["at"])).total_seconds() / 3600
        if r.get("shared") or not 2 <= age <= 48:
            continue
        link = state.get("ig_links", {}).get(str(r["number"]))
        if not link and ig_token and r.get("media"):
            try:
                link = ig_call(cfg, "GET", r["media"], fields="permalink", access_token=ig_token).get("permalink")
            except Exception as e:
                print("reel link lookup failed:", e)
        if link:
            q = byid.get(r["qid"], {})
            picked.append((r, f"▶️ {q.get('hook') or q.get('topic') or 'New reel'}\n{link}"))
    picked = picked[-2:]
    if not picked or not chat_id:
        return
    tg("sendMessage", token, {"chat_id": chat_id, "text": "\n\n".join(p[1] for p in picked)})
    for r, _ in picked:
        r["shared"] = True
    save_state(state)
    print("telegram: linked reel " + ", ".join(f"#{r['number']:03d}" for r, _ in picked))


def answer_instagram(token, chat_id, cfg, qs, state, before, failed, ig_token=""):
    """Post the answer to each earlier Instagram question into the Telegram channel."""
    d = cfg["destinations"]["instagram"]  # Instagram colours, so it is not mistaken for the daily Telegram MCQ
    done = state.setdefault("ig_answered", [])
    byid = {x["id"]: x for x in qs}
    for i, qid in enumerate(before, 1):
        if qid in done or qid not in byid:
            continue
        q = byid[qid]
        try:
            paths = render_tg_answer(q, d, cfg, i)
            files, media = {}, []
            for n, p in enumerate(paths):
                files[f"f{n}"] = open(p, "rb")
                item = {"type": "photo", "media": f"attach://f{n}"}
                item["has_spoiler"] = True
                if n == 0:
                    where = q.get("chapter") or q["topic"]
                    link = ig_permalink(ig_token, cfg, state, i) or "https://www.instagram.com/scalpelxlab"
                    item["caption"] = (f"Answer to Instagram #{i:03d}  |  {where}\n"
                                       f"(Our quiz on Instagram: {link}\nNot on Instagram? Here is the question.)\n\n"
                                       f"{q['stem']}\n\n{options_text(q)}\n\n"
                                       f"Tap the images to reveal the answer and explanation.")[:1024]
                media.append(item)
            try:
                tg("sendMediaGroup", token, {"chat_id": chat_id, "media": json.dumps(media)}, files)
            finally:
                for f in files.values():
                    f.close()
            done.append(qid)
            save_state(state)
            print(f"telegram: posted answer to instagram {qid} as #{i:03d}")
        except Exception as e:
            failed.append(f"Telegram answer for Instagram #{i:03d}: {e}")


def audience_poll(token, chat_id, cfg, state, key, d):
    month = dt.date.today().strftime("%Y-%m")
    asked = state.setdefault("audience_poll", {})
    if (not cfg.get("monthly_audience_poll") or asked.get(key) == month
            or len(state["posted"].get(key, [])) < 14 * d["posts_per_day"]):
        return
    try:
        tg("sendPoll", token, {"chat_id": chat_id, "is_anonymous": "true",
                               "question": cfg["audience_poll_question"],
                               "options": json.dumps(cfg["audience_poll_options"])})
        asked[key] = month
        save_state(state)
    except Exception as e:
        print("audience poll failed:", e)


# ---------- instagram ----------

def ig_call(cfg, method, path, **params):
    import requests
    host = "graph.facebook.com" if str(params.get("access_token", "")).startswith("EA") else "graph.instagram.com"
    url = f"https://{host}/{cfg['graph_version']}/{path}"
    r = (requests.get(url, params=params, timeout=60) if method == "GET"
         else requests.post(url, data=params, timeout=60))
    body = r.json()
    if "error" in body:
        raise RuntimeError(f"Instagram {path}: {body['error'].get('message')}")
    return body


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()


def git_push():
    """Push, and if someone else pushed meanwhile, rebase onto their work and try again."""
    for attempt in range(3):
        try:
            git("push", "origin", "HEAD")
            return
        except subprocess.CalledProcessError:
            if attempt == 2:
                raise
            git("pull", "--rebase", "origin", "main")


def host_images(paths, key, number, qid):
    """Save JPEG copies under ig/, push them, and return public raw URLs."""
    IGDIR.mkdir(exist_ok=True)
    for old in IGDIR.glob("*.jpg"):  # keep only recent posts in the repo
        try:
            if int(old.name.split("_")[0]) < number - 10:
                old.unlink()
        except ValueError:
            pass
    names = []
    for i, p in enumerate(paths, 1):
        name = f"{number:03d}_{qid}_{i}.jpg"
        Image.open(p).convert("RGB").save(IGDIR / name, "JPEG", quality=92)
        names.append(name)
    git("add", "-A", "ig")
    git("commit", "-m", f"Instagram images for #{number:03d}")
    git_push()
    sha = git("rev-parse", "HEAD")
    repo = os.environ.get("GITHUB_REPOSITORY", "spellcaster2013/mcq-daily")
    urls = [f"https://raw.githubusercontent.com/{repo}/{sha}/ig/{n}" for n in names]
    import requests
    for u in urls:  # wait until GitHub serves the files
        for _ in range(12):
            if requests.head(u, timeout=20).status_code == 200:
                break
            time.sleep(5)
    return urls


def host_video(path, number, qid):
    """Commit the reel MP4 under ig/ and return its public raw URL."""
    IGDIR.mkdir(exist_ok=True)
    for old in IGDIR.glob("*.mp4"):          # keep only the last few reels in the repo
        try:
            if int(old.name.split("_")[0]) < number - 4:
                old.unlink()
        except ValueError:
            pass
    name = f"{number:03d}_{qid}_reel.mp4"
    shutil.copy(path, IGDIR / name)
    git("add", "-A", "ig")
    git("commit", "-m", f"Instagram reel for #{number:03d}")
    git_push()
    sha = git("rev-parse", "HEAD")
    repo = os.environ.get("GITHUB_REPOSITORY", "spellcaster2013/mcq-daily")
    url = f"https://raw.githubusercontent.com/{repo}/{sha}/ig/{name}"
    import requests
    for _ in range(12):
        if requests.head(url, timeout=20).status_code == 200:
            break
        time.sleep(5)
    return url


NOTES = []   # things the owner should hear about after the run


def ist_now():
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30)))


def make_reel(q, d, number):
    import reel2
    pre = ROOT / "prebuilt" / f"{number:03d}_{q['id']}.mp4"
    if pre.exists():                       # a reel rendered ahead of time (e.g. with a Chatterbox voice-over)
        OUT.mkdir(exist_ok=True)
        out = OUT / f"reel_{number:03d}_{q['id']}.mp4"
        shutil.copy(pre, out)
        print(f"reel #{number:03d}: using prebuilt {pre.name}")
        return out, reel2.reel_caption(q, d), 3000
    reel2.MUSIC[0] = d.get("reel_music", "chill")
    reel2.THEME[0] = d.get("reel_theme", "lime")
    rv = d.get("reel_voice") or None                   # a voice name, or {"morning": ..., "evening": ...}
    if isinstance(rv, dict):
        rv = rv.get("morning" if ist_now().hour < 14 else "evening")
    reel2.VOICE[0] = rv
    if rv:
        import voice
        voice.TAKE[0] = d.get("reel_voice_reads", "explanation")
    OUT.mkdir(exist_ok=True)
    try:
        out, tl = reel2.build(q, d, OUT / f"reel_{number:03d}_{q['id']}.mp4")
    except Exception as e:                             # never lose a post to the voice-over
        if not rv:
            raise
        print(f"voice-over failed ({e}); posting #{number:03d} with music only")
        NOTES.append(f"Reel #{number:03d} went out without voice: {e}")
        reel2.VOICE[0] = None
        out, tl = reel2.build(q, d, OUT / f"reel_{number:03d}_{q['id']}.mp4")
    return out, reel2.reel_caption(q, d), int(min(tl["timer"] + 1.0, 3.0) * 1000)


def post_reel(token, q, d, cfg, number, publish=True, not_before=0.0):
    """Render the MCQ reel, upload it as an Instagram Reel, and publish it."""
    ig_id = os.environ.get("IG_USER_ID") or cfg.get("ig_user_id")
    path, caption, thumb = make_reel(q, d, number)
    url = host_video(path, number, q["id"])
    box = ig_call(cfg, "POST", f"{ig_id}/media", media_type="REELS", video_url=url, caption=caption,
                  share_to_feed="true", thumb_offset=str(thumb), access_token=token)["id"]
    status = None
    for _ in range(60):                        # video processing can take a minute or two
        info = ig_call(cfg, "GET", box, fields="status_code,status", access_token=token)
        status = info.get("status_code")
        if status == "FINISHED":
            break
        if status in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram reel container {status}: {info.get('status')}")
        time.sleep(5)
    print(f"reel container {box}: {status}")
    if not publish:
        return None
    if status != "FINISHED":
        raise RuntimeError(f"Instagram reel not ready after 5 min (status {status})")
    if not_before > time.time():
        print(f"waiting {not_before - time.time():.0f}s to keep the gap between reels")
        time.sleep(not_before - time.time())
    media = ig_call(cfg, "POST", f"{ig_id}/media_publish", creation_id=box, access_token=token)["id"]
    share_reel_to_facebook(token, cfg, url, caption, number)
    share_reel_to_threads(url, caption, number)
    return media


def threads_call(method, path, **params):
    import requests
    url = f"https://graph.threads.net/{path}"
    r = requests.request(method, url, timeout=60, **({"params": params} if method == "GET" else {"data": params}))
    body = r.json()
    if "error" in body:
        raise RuntimeError(f"Threads {path.split('?')[0]}: {body['error'].get('message')}")
    return body


def threads_text(caption):
    """Instagram caption cut for Threads: 500 characters, and one hashtag (Threads makes only the first a topic)."""
    lines = caption.strip().split("\n")
    if lines and lines[-1].startswith("#"):
        lines[-1] = "#neetss"
    return "\n".join(lines)[:500]


def share_reel_to_threads(url, caption, number):
    """Post the same reel on Threads. Needs the THREADS_TOKEN secret; never stops the Instagram run."""
    token = os.environ.get("THREADS_TOKEN")
    if not token:
        return None
    try:
        box = threads_call("POST", "v1.0/me/threads", media_type="VIDEO", video_url=url,
                           text=threads_text(caption), access_token=token)["id"]
        status = {}
        for _ in range(60):
            status = threads_call("GET", f"v1.0/{box}", fields="status,error_message", access_token=token)
            if status.get("status") in ("FINISHED", "ERROR", "EXPIRED"):
                break
            time.sleep(5)
        if status.get("status") != "FINISHED":
            raise RuntimeError(f"container {status.get('status')}: {status.get('error_message')}")
        tid = threads_call("POST", "v1.0/me/threads_publish", creation_id=box, access_token=token)["id"]
        print(f"threads: reel #{number:03d} posted ({tid})")
        return tid
    except Exception as e:
        print("threads failed:", e)
        NOTES.append(f"Reel #{number:03d} went to Instagram but not to Threads: {str(e)[:200]}")
        return None


def check_threads_token(cfg, state, alerts):
    """Threads tokens last 60 days: refresh weekly, and warn the owner if that stops working."""
    token = os.environ.get("THREADS_TOKEN")
    if not token:
        return
    today = dt.date.today()
    info = state.setdefault("threads_token", {})
    fp = hashlib.sha256(token.encode()).hexdigest()[:12]
    if info.get("fp") != fp:
        info.clear()
        info.update(fp=fp, since=today.isoformat(), refreshed=today.isoformat())
    if (today - dt.date.fromisoformat(info["refreshed"])).days >= 7:
        try:
            r = threads_call("GET", "refresh_access_token", grant_type="th_refresh_token", access_token=token)
            info["refreshed"] = today.isoformat()
            if r.get("access_token") == token:     # same token, 60 more days
                info["since"] = today.isoformat()
        except Exception as e:
            print("threads token refresh failed:", e)
    age = (today - dt.date.fromisoformat(info["since"])).days
    if age >= cfg["ig_token_warn_days"] and info.get("alert_on") != today.isoformat():
        alerts.append(f"Threads token is {age} days old and stops working at about 60 days. "
                      "Generate a new one and replace the THREADS_TOKEN secret.")
        info["alert_on"] = today.isoformat()


FB_SKIP = []   # set once the token turns out not to allow Page posting, so it is tried once per run


def share_reel_to_facebook(token, cfg, url, caption, number):
    """Post the same reel on the ScalpelXlab Facebook Page. Never stops the Instagram run."""
    page = cfg.get("fb_page_id")
    if not page or not str(token).startswith("EA") or FB_SKIP:
        return None
    import requests
    v = cfg["graph_version"]
    try:
        ptok = ig_call(cfg, "GET", page, fields="access_token", access_token=token).get("access_token")
        if not ptok:
            raise PermissionError("no Page access token (needs pages_manage_posts)")
        vid = ig_call(cfg, "POST", f"{page}/video_reels", upload_phase="start", access_token=ptok)["video_id"]
        r = requests.post(f"https://rupload.facebook.com/video-upload/{v}/{vid}",
                          headers={"Authorization": f"OAuth {ptok}", "file_url": url}, timeout=120).json()
        if not r.get("success"):
            raise RuntimeError(f"upload: {r}")
        ig_call(cfg, "POST", f"{page}/video_reels", upload_phase="finish", video_id=vid,
                video_state="PUBLISHED", description=caption, access_token=ptok)
        print(f"facebook: reel #{number:03d} posted on the Page (video {vid})")
        return vid
    except Exception as e:
        msg = str(e)
        FB_SKIP.append(1)
        if isinstance(e, PermissionError) or "permission" in msg.lower() or "(#200)" in msg or "(#10)" in msg:
            print("facebook: skipped, the token cannot post to the Page yet:", msg[:160])
        else:
            NOTES.append(f"Reel #{number:03d} went to Instagram but not to the Facebook Page: {msg[:200]}")
        return None


def post_instagram(token, q, d, cfg, number, paths):
    ig_id = os.environ.get("IG_USER_ID") or cfg.get("ig_user_id")
    if not ig_id:
        me = ig_call(cfg, "GET", "me", fields="user_id,username", access_token=token)
        ig_id = me.get("user_id") or me["id"]
    urls = host_images(paths, "instagram", number, q["id"])
    children = [ig_call(cfg, "POST", f"{ig_id}/media", image_url=u, is_carousel_item="true",
                        access_token=token)["id"] for u in urls]
    box_args = dict(media_type="CAROUSEL", children=",".join(children),
                    caption=instagram_caption(q, d, cfg, number), access_token=token)
    poll_on = False
    if d.get("poll"):
        poll = {f"option_{c.lower()}": c for c in LETTERS[:len(q["options"])]}
        try:
            box = ig_call(cfg, "POST", f"{ig_id}/media", poll_attachment=json.dumps(poll), **box_args)["id"]
            poll_on = True
        except Exception as e:
            print("poll not accepted, posting without it:", e)
    if not poll_on:
        box = ig_call(cfg, "POST", f"{ig_id}/media", **box_args)["id"]
    for _ in range(30):
        status = ig_call(cfg, "GET", box, fields="status_code", access_token=token).get("status_code")
        if status == "FINISHED":
            break
        if status in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram carousel container status {status}")
        time.sleep(5)
    media_id = ig_call(cfg, "POST", f"{ig_id}/media_publish", creation_id=box, access_token=token)["id"]
    return media_id, poll_on


def poll_result(token, cfg, media_id, answer):
    """Return (percent_correct, total_votes) or None."""
    try:
        r = ig_call(cfg, "GET", f"{media_id}/poll_attachment", access_token=token)
    except Exception as e:
        print("poll read failed:", e)
        return None
    print("poll result:", json.dumps(r)[:500])
    data = r.get("data", [r])
    p = data[0] if isinstance(data, list) and data else r
    a = answer.lower()
    pct = None
    for k in (f"option_{a}_votes_percentage", f"option_{a}_percentage", f"option_{a}_vote_percentage"):
        if k in p:
            pct = float(p[k])
    total = p.get("total_votes") or p.get("total_vote_count") or p.get("vote_count")
    if pct is None:
        return None
    if pct <= 1:
        pct *= 100
    return round(pct), total


def answer_comment(q, d, stats):
    i = LETTERS.index(q["answer"])
    lines = [f"✅ Answer: {q['answer']}. {q['options'][i]}"]
    if stats:
        pct, total = stats
        lines.append(f"📊 {pct}% of you got it right" + (f" ({total} votes)" if total else "") + ".")
    lines += ["", f"Why: {q['reason']}", "", q["explanation"], "", f"💎 Pearl: {q['pearl']}", "",
              f"Instant answers + 2 more MCQs daily on Telegram: {d['link']}"]
    return "\n".join(lines)[:2200]


def reveal_instagram(token, cfg, state, qs, d, alerts, min_hours=10):
    """Comment the answer (and poll stats) on earlier posts once they are old enough."""
    pending = state.get("ig_pending", [])
    if not pending:
        return
    by_id = {q["id"]: q for q in qs}
    keep, now = [], dt.datetime.now(dt.timezone.utc)
    for p in pending:
        age = (now - dt.datetime.fromisoformat(p["at"])).total_seconds() / 3600
        q = by_id.get(p["qid"])
        if q is None or age < min_hours:
            keep.append(p) if q else None
            continue
        stats = poll_result(token, cfg, p["media"], q["answer"]) if p.get("poll") else None
        try:
            ig_call(cfg, "POST", f"{p['media']}/comments", message=answer_comment(q, d, stats),
                    access_token=token)
            print(f"instagram: answer comment added to #{p['number']:03d}")
        except Exception as e:
            p["tries"] = p.get("tries", 0) + 1
            if p["tries"] in (1, 4):
                alerts.append(f"Instagram answer comment for #{p['number']:03d} failed: {e}")
            if p["tries"] < 6:
                keep.append(p)
    state["ig_pending"] = keep


def check_ig_token(token, cfg, state, alerts):
    """Track token age; try a weekly refresh; warn the owner before it expires."""
    today = dt.date.today()
    info = state.setdefault("ig_token", {})
    fp = hashlib.sha256(token.encode()).hexdigest()[:12]
    if info.get("fp") != fp:
        info.update(fp=fp, since=today.isoformat(), refreshed=today.isoformat())
    if token.startswith("EA"):  # system-user token from Unified login never expires
        return
    if (today - dt.date.fromisoformat(info["refreshed"])).days >= 7:
        try:
            r = ig_call(cfg, "GET", "refresh_access_token", grant_type="ig_refresh_token", access_token=token)
            info["refreshed"] = today.isoformat()
            if r.get("access_token") == token:  # same token, new expiry
                info["since"] = today.isoformat()
        except Exception as e:
            print("token refresh failed:", e)
    age = (today - dt.date.fromisoformat(info["since"])).days
    if age >= cfg["ig_token_warn_days"] and state.get("token_alert_on") != today.isoformat():
        alerts.append(f"Instagram token is {age} days old and stops working at about 60 days. "
                      "Generate a new one and replace the IG_ACCESS_TOKEN secret.")
        state["token_alert_on"] = today.isoformat()


def tell_owner(token, text):
    owner = os.environ.get("OWNER_CHAT_ID")
    if token and owner:
        try:
            tg("sendMessage", token, {"chat_id": owner, "text": text})
        except Exception as e:
            print("owner alert failed:", e)
    print("[owner]", text)


def ig_answer_text(q):
    a = q["answer"]
    t = (f"\u2705 Answer: {a}. {q['options'][LETTERS.index(a)]}\n\n"
         f"{q.get('explanation') or q.get('reason', '')}\n\n")
    if q.get("pearl"):
        t += f"\U0001F4A1 High-yield: {q['pearl']}\n\n"
    t += "More daily NEET SS \u00b7 INI SS MCQs: Surgery MCQ Daily on Telegram (link in bio)"
    return t[:2200]


def ig_comment_answers(ig_token, cfg, qs, state, failed, min_minutes=60):
    """Comment the answer + explanation on Instagram posts that have been up for min_minutes."""
    todo = state.get("ig_to_answer", [])
    if not todo or not ig_token:
        return
    byid = {x["id"]: x for x in qs}
    now = dt.datetime.now(dt.timezone.utc)
    uid = os.environ.get("IG_USER_ID") or cfg.get("ig_user_id")
    keep = []
    for p in todo:
        age = (now - dt.datetime.fromisoformat(p["at"])).total_seconds() / 60
        if age < min_minutes:
            keep.append(p)
            continue
        try:
            media = p.get("media")
            if not media:  # older posts: find the media id from the saved link
                link = state.get("ig_links", {}).get(str(p["number"]))
                res = ig_call(cfg, "GET", f"{uid}/media", fields="id,permalink", limit=50, access_token=ig_token)
                media = next((m["id"] for m in res.get("data", []) if link and m.get("permalink") == link), None)
                if not media:
                    raise RuntimeError("post not found")
            ig_call(cfg, "POST", f"{media}/comments", message=ig_answer_text(byid[p["qid"]]), access_token=ig_token)
            state.setdefault("ig_commented", []).append(p["qid"])
            print(f"instagram: commented the answer on #{p['number']:03d} ({p['qid']})")
        except Exception as e:
            keep.append(p)
            failed.append(f"Instagram answer comment for #{p['number']:03d}: {e}")
    state["ig_to_answer"] = keep


def wait_for_ig_answers(state, minutes=60, cap=80):
    """Sleep until the oldest pending Instagram answer is due (at most cap minutes)."""
    todo = state.get("ig_to_answer", [])
    if not todo:
        print("nothing waiting")
        return
    now = dt.datetime.now(dt.timezone.utc)
    due = min(dt.datetime.fromisoformat(p["at"]) for p in todo) + dt.timedelta(minutes=minutes)
    wait = max(0, min((due - now).total_seconds(), cap * 60))
    print(f"waiting {int(wait // 60)} min for the Instagram answer")
    time.sleep(wait)


# ---------- main ----------

def main():
    cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--only", "--subject", dest="only", choices=list(cfg["destinations"]) + ["answers", "igcomments", "reeltest"])
    ap.add_argument("--wait-ig", action="store_true")
    args = ap.parse_args()
    if args.wait_ig:
        wait_for_ig_answers(load_state())
        return

    qs, errors = load_questions()
    state = load_state()
    state.setdefault("posted", {})
    tg_token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    ig_token = os.environ.get("IG_ACCESS_TOKEN", "")
    if args.only == "reeltest":               # upload the next reel to Instagram WITHOUT publishing it
        dd = cfg["destinations"]["instagram"]
        nq = stock(qs, state, "instagram", dd)[0]
        post_reel(ig_token, nq, dd, cfg, len(state["posted"].get("instagram", [])) + 1, publish=False)
        return
    keys = ([] if args.only in ("answers", "igcomments") else [args.only]) if args.only else [k for k, v in cfg["destinations"].items() if v.get("enabled", True) and not v.get("manual_only")]

    if errors:
        tell_owner(tg_token, "MCQ bot stopped: questions.json has problems.\n" + "\n".join(errors[:15]))
        sys.exit(1)
    if args.check:
        for k, d in cfg["destinations"].items():
            if not d.get("enabled", True):
                continue
            left = len(stock(qs, state, k, d))
            print(f"{k}: {left} unused MCQs = {left // d['posts_per_day']} days")
        return

    failed, low, alerts = [], [], []
    ig_before = list(state["posted"].get("instagram", []))
    for k in keys:
        d = cfg["destinations"][k]
        ist_today = dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).date().isoformat()
        if ist_today in d.get("skip_dates", []) and not args.preview:
            print(f"{d['channel_name']}: skipped today ({ist_today}) by skip_dates")
            continue
        if d["kind"] == "instagram" and not ig_token and not args.preview:
            print("instagram: not connected yet (no IG_ACCESS_TOKEN), skipped")
            continue
        last_reel = 0.0
        for rep in range(int(d.get("per_run", 1))):
            left = stock(qs, state, k, d)
            pk = d.get("posted_key", k)          # carousels share the Instagram numbering and queue
            number = len(state["posted"].get(pk, [])) + 1
            if not left:
                failed.append(f"{d['channel_name']}: no MCQs left, nothing posted")
                break
            q = left[0]
            is_reel = d["kind"] == "instagram" and d.get("format") == "reel"
            paths = [] if is_reel and not args.preview else render(q, d, k, cfg, number)
            if is_reel and args.preview:
                print(f"{k}: reel preview {make_reel(q, d, number)[0]}")
            if args.preview:
                print(f"{k}: drew {q['id']} as #{number:03d}")
                continue
            try:
                if d["kind"] == "telegram":
                    chat_id = os.environ.get(d["chat_id_env"], "")
                    if not (tg_token and chat_id):
                        raise RuntimeError(f"secret TELEGRAM_BOT_TOKEN or {d['chat_id_env']} is missing")
                    if rep:
                        time.sleep(int(d.get("gap_seconds", 5)))
                    post_telegram(tg_token, chat_id, q, d, cfg, number, paths)
                else:
                    check_ig_token(ig_token, cfg, state, alerts)
                    check_threads_token(cfg, state, alerts)
                    if d.get("answer_in_comment"):
                        reveal_instagram(ig_token, cfg, state, qs, d, alerts)
                    if is_reel:
                        gap = int(d.get("gap_seconds", 300)) if rep else 0
                        media_id, poll_on = post_reel(ig_token, q, d, cfg, number, not_before=last_reel + gap), False
                        last_reel = time.time()
                        state.setdefault("ig_answered", []).append(q["id"])   # reel shows the answer itself
                        state.setdefault("reels", []).append(
                            {"number": number, "qid": q["id"], "media": media_id,
                             "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")})
                    else:
                        media_id, poll_on = post_instagram(ig_token, q, d, cfg, number, paths)
                        if d.get("answer_in_slides") or d.get("no_tg_answer"):   # no "Answer to Instagram" post on Telegram
                            state.setdefault("ig_answered", []).append(q["id"])
                        if d.get("pre_comment"):
                            try:
                                ig_call(cfg, "POST", f"{media_id}/comments", message=d["pre_comment"],
                                        access_token=ig_token)
                                print(f"{k}: engagement comment added")
                            except Exception as e:
                                alerts.append(f"Instagram #{number:03d}: engagement comment not added: {e}")
                    state.setdefault("ig_media", {})[str(number)] = media_id   # post -> MCQ number, for comment replies
                    try:  # grab the post link right away, so the Telegram answer can point to it
                        pl = ig_call(cfg, "GET", media_id, fields="permalink", access_token=ig_token).get("permalink")
                        if pl:
                            state.setdefault("ig_links", {})[str(number)] = pl
                    except Exception as e:
                        print(f"could not read the Instagram link yet: {e}")
                    if d.get("comment_answer_after") and not is_reel:
                        state.setdefault("ig_to_answer", []).append(
                            {"media": media_id, "qid": q["id"], "number": number,
                             "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")})
                    if d.get("answer_in_comment"):
                        state.setdefault("ig_pending", []).append(
                            {"media": media_id, "qid": q["id"], "number": number, "poll": poll_on,
                             "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")})
                state["posted"].setdefault(pk, []).append(q["id"])
                save_state(state)
                print(f"{k}: posted {q['id']} as #{number:03d}")
                if d["kind"] == "telegram":
                    audience_poll(tg_token, os.environ.get(d["chat_id_env"]), cfg, state, k, d)
            except Exception as e:
                failed.append(f"{d['channel_name']}: {e}")
                break
        if d["kind"] == "telegram" and d.get("share_reels") and not args.preview and tg_token:
            try:
                share_reels(tg_token, os.environ.get(d["chat_id_env"], ""), cfg, qs, state, ig_token)
            except Exception as e:
                failed.append(f"{d['channel_name']}: reel link not sent: {e}")
        left = stock(qs, state, k, d)
        days = len(left) // d["posts_per_day"]
        if left and not d.get("posted_key") and days <= cfg["low_stock_days"] and state.get("low_alerts", {}).get(k) != dt.date.today().isoformat():
            low.append(f"{d['channel_name']}: {len(left)} MCQs left (about {days} days). Last chapter written: {last_chapter(qs, d)}")
            state.setdefault("low_alerts", {})[k] = dt.date.today().isoformat()

    if args.preview:
        return
    sd = cfg["destinations"].get("surgery", {})
    if sd.get("answers_ig") and ("surgery" in keys or "instagram" in keys or args.only == "answers") and tg_token and os.environ.get(sd["chat_id_env"]):
        answer_instagram(tg_token, os.environ[sd["chat_id_env"]], cfg, qs, state, state["posted"].get("instagram", []), failed, ig_token)
    if ig_token and args.only != "answers":
        ig_comment_answers(ig_token, cfg, qs, state, failed,
                           int(cfg["destinations"].get("instagram", {}).get("comment_answer_after", 60)))
    today = dt.date.today().isoformat()
    if failed:
        tell_owner(tg_token, "MCQ bot problem:\n" + "\n".join(failed))
    for a in alerts + NOTES:
        tell_owner(tg_token, a)
    if low:  # once a day per destination until the stock is topped up
        tell_owner(tg_token, "⚠️ MCQs running low. Ask Claude to write the next batch.\n\n" + "\n".join(low))
    save_state(state)
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
