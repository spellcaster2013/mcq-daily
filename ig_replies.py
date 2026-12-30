"""Reply to MCQ answers in the comments on @scalpelxlab.

python ig_replies.py [--dry]

Every post whose caption starts with "Surgery MCQ #NNN" is matched to its question (state.json keeps the
order the questions were posted in). Each top-level comment that names one option, as a letter ("B",
"ans c", "option D", "b) aortic isthmus") or by the option's own words, gets one reply:
  right -> a short "correct" with the reason
  wrong -> the right answer, its reason, and why the chosen option is wrong (why_not.json)
A comment is skipped once @scalpelxlab has replied under it (by hand or by this bot), so nothing has to
be remembered. Unclear comments that look like a doubt or a question go to the owner on Telegram once
(their ids are kept in state.json "ig_flagged").
--dry prints what it would do and posts nothing.
"""
import datetime as dt
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import bot  # noqa: E402
from bot import LETTERS, ig_call  # noqa: E402

MAX_REPLIES = 30          # per run; keeps well clear of Instagram's spam limits
IGNORE = [                # comments the owner said to leave alone (29 Dec 2026): MCQ number, user, start of text
    (104, "jaleswar123", "Can pls add pdf"),
    (99, "jaleswar123", "Very good collection"),
    (70, "dr_adnan_aadil_arfee", "Extraperitoneal"),
    (9, "markmburia", "Please post the answers"),
]
GAP = 4                   # seconds between replies
TAG = re.compile(r"Surgery MCQ #(\d{3})")
RIGHT = ["✅ Absolutely right!", "✅ Spot on!", "✅ Nailed it!", "✅ Correct!", "✅ That's the one!"]
WRONG = ["Close, but the answer is", "Good try! The answer is", "Not quite. The answer is",
         "Nearly! The answer is"]
DOUBT = re.compile(r"\?|\b(explain|doubt|why|how|wrong|sir|ma'?am|mam|madam|source|reference|ref|pdf|"
                   r"confus|not sure|but|isn'?t|shouldn'?t|disagree)\b", re.I)
SURE = r"(?:\s*(?:is\s+)?(?:correct|right|ans|answer|for sure|sure|obviously|definitely|final))?"
LEAD = r"(?:(?:my\s+)?(?:yes|yeah|yep|ok|okay|sure|ans(?:wer)?|option|opt|i\s+think|i\s+guess|guess|it'?s|its|it\s+is|is|should\s+be)\s*[:=\-]?\s*)*"
STOP = {"with", "from", "that", "this", "than", "into", "after", "before", "only", "more", "less", "most", "least",
        "over", "under", "about", "which", "their", "there", "when", "then", "also", "very"}

# short forms people type for an option that is written in full
ABBR = {"ptu": "propylthiouracil", "mmi": "methimazole", "rai": "radioactive iodine", "txa": "tranexamic acid",
        "ppi": "proton pump inhibitor", "lmwh": "low-molecular-weight heparin", "ufh": "unfractionated heparin",
        "ivc": "inferior vena cava", "sma": "superior mesenteric artery", "ima": "inferior mesenteric artery",
        "tme": "total mesorectal excision", "rygb": "roux-en-y gastric bypass", "hcc": "hepatocellular carcinoma"}


def clean(text):
    t = text.lower()
    t = re.sub(r"@[\w.]+", " ", t)                       # mentions
    t = re.sub(r"[^\w\s().:\-/,?']", " ", t)             # emojis and symbols
    return " ".join(t.split())


def words(s):
    return {w for w in re.findall(r"[a-z0-9]+", s.lower()) if len(w) >= 4 and w not in STOP}


def pick(text, options):
    """The option a comment names (A-D), or None when it names none or more than one."""
    t = clean(text).strip(" .,:;-!?")
    if not t:
        return None
    same = [LETTERS[i] for i, o in enumerate(options) if clean(o).strip(" .,:;-!?") == t]      # the option typed out
    if len(same) == 1 and len(t) > 1:
        return same[0]
    m = re.fullmatch(LEAD + r"\(?([a-d])\)?" + SURE, t)
    if m:
        return m.group(1).upper()
    m = re.match(LEAD + r"\(?([a-d])\)?\s*[).:\-]?\s+(.{3,})$", t)          # "b) abdominal aorta"
    if m:
        letter, rest = m.group(1).upper(), m.group(2)
        own = words(options[LETTERS.index(letter)])
        said = words(rest)
        if said and len(said & own) >= max(1, len(said) // 2):
            return letter
        return None                                                          # letter and words disagree
    named = set(re.findall(r"\b(?:option|opt|ans|answer)\s*(?:is\s+)?[:=\-]?\s*\(?([a-d])(?=\s*(?:$|[).:,\-]|sir\b|mam\b|maam\b))", t))   # "MEN2 option B"
    loose = set(re.findall(r"\b([b-d])\b", t))
    if len(named) == 1 and loose <= named and len(t) <= 60 and not DOUBT.search(text) \
            and not re.search(r"\b(not|no|or|vs|except|never|rule|exclude|eliminate|cant|can't)\b|n't\b", t):
        return named.pop().upper()
    if len(t) <= 60 and not DOUBT.search(text) \
            and not re.search(r"\b(not|no|or|vs|except|never|rule|exclude|eliminate|avoid|cant|can't)\b|n't\b", t):
        full = [ABBR[w] for w in re.findall(r"[a-z0-9]+", t) if w in ABBR]     # "P in pregnancy so PTU"
        hit = {LETTERS[i] for i, o in enumerate(options) for f in full if f in clean(o)}
        if len(hit) == 1:
            return hit.pop()
    said = words(t)                                                          # the option's own words
    if not said:
        return None
    hits = [LETTERS[i] for i, o in enumerate(options)
            if clean(o).strip(" .") in t or (said <= words(o) and len(said) >= 1 and len(t) >= 6)]
    if len(hits) != 1:
        return None
    rest = t.replace(clean(options[LETTERS.index(hits[0])]).strip(" ."), " ")   # "not X", "X or Y": not a clear answer
    if re.search(r"\b(not|or|vs|except|never|avoid|exclude|eliminate|cant|can't)\b|n't\b", rest):
        return None
    return hits[0]


def reply_text(q, letter, user, cid, why):
    a = q["answer"]
    opt = q["options"][LETTERS.index(a)].rstrip(".")
    if len(opt) > 1 and opt[1].islower():
        opt = opt[0].lower() + opt[1:]
    k = int(hashlib.md5(cid.encode()).hexdigest(), 16)
    reason = q["reason"].strip()
    if letter == a:
        msg = f"{RIGHT[k % len(RIGHT)]} {a}, {opt}. {reason}"
    else:
        msg = f"{WRONG[k % len(WRONG)]} {a}, {opt}. {reason}"
        note = why.get(q["id"], {}).get(letter)
        if note:
            msg += f"\nWhy not {letter}: {note.strip()}"
    return f"@{user} {msg}"[:1000]


def pages(cfg, path, token, **params):
    """All items of a Graph API list (follows the 'after' cursor)."""
    out, after = [], None
    for _ in range(10):
        p = dict(params, access_token=token)
        if after:
            p["after"] = after
        res = ig_call(cfg, "GET", path, **p)
        out += res.get("data", [])
        after = res.get("paging", {}).get("cursors", {}).get("after") if res.get("paging", {}).get("next") else None
        if not after:
            break
    return out


def main():
    dry = "--dry" in sys.argv
    cfg = json.loads((ROOT / "config.json").read_text())
    state = json.loads((ROOT / "state.json").read_text())
    qs = {q["id"]: q for q in json.loads((ROOT / "questions.json").read_text())}
    why = json.loads((ROOT / "why_not.json").read_text()) if (ROOT / "why_not.json").exists() else {}
    token = os.environ["IG_ACCESS_TOKEN"]
    tg_token = os.environ.get("TELEGRAM_BOT_TOKEN")
    uid = os.environ.get("IG_USER_ID") or cfg["ig_user_id"]
    me = ig_call(cfg, "GET", uid, fields="username", access_token=token)["username"].lower()
    posted = state["posted"].get("instagram", [])
    flagged = state.setdefault("ig_flagged", [])
    n_flag0 = len(flagged)

    media = pages(cfg, f"{uid}/media", token, fields="id,caption,comments_count,permalink,media_type,timestamp",
                  limit=50)
    after_min = int(cfg["destinations"].get("carousel", {}).get("answer_comment_after", 0) or 0)
    now = dt.datetime.now(dt.timezone.utc)
    sent = seen = 0
    full = "--full" in sys.argv or now.minute < 15
    by_media = {v: int(k) for k, v in state.get("ig_media", {}).items()}
    for r in state.get("reels", []):                        # every posted reel, by media id
        if r.get("media") and r.get("number"):
            by_media.setdefault(str(r["media"]), int(r["number"]))
    by_link = {v: int(k) for k, v in state.get("ig_links", {}).items()}
    listed = {m["id"] for m in media}                       # posts the media list leaves out are fetched by id
    extra = {str(r["media"]): int(r["number"]) for r in state.get("reels", [])[-80:] if r.get("media")}
    extra.update({v: int(k) for k, v in state.get("ig_media", {}).items()})
    for mid in extra:
        if mid not in listed:
            try:
                info = ig_call(cfg, "GET", mid, fields="id,caption,comments_count,permalink,media_type,timestamp",
                               access_token=token)
            except Exception as e:
                print(f"[extra] {mid} failed: {e}")
                continue
            print(f"[extra] #{extra[mid]:03d} {mid} comments={info.get('comments_count')}")
            media.append(info)
    for m in media:
        tag = TAG.search((m.get("caption") or "")[:80])
        number = int(tag.group(1)) if tag else by_media.get(m["id"]) or by_link.get(m.get("permalink"))
        if not number:
            if m.get("comments_count"):
                print(f"[nomatch] {m['id']} {m.get('permalink')} comments={m.get('comments_count')}")
            continue
        if not 1 <= number <= len(posted) or posted[number - 1] not in qs:
            continue
        q = qs[posted[number - 1]]
        try:
            age = (now - dt.datetime.strptime(m["timestamp"], "%Y-%m-%dT%H:%M:%S%z")).total_seconds() / 60
        except (KeyError, ValueError):
            age = 0
        # question-only carousels: comment the answer once the post is an hour old (checked for 3 days)
        due = after_min and m.get("media_type") == "CAROUSEL_ALBUM" and after_min <= age <= 3 * 24 * 60
        # Instagram's comments_count is often 0 for reels that do have comments, so every post is read once an hour
        # (and the recent ones every run); the rest only when the count says there is something
        if not (m.get("comments_count") or due or full or age <= 3 * 24 * 60):
            continue
        comments = pages(cfg, f"{m['id']}/comments", token, fields="id,text,username,replies{username}", limit=50)
        if due and not any((c.get("username") or "").lower() == me and "Answer:" in (c.get("text") or "")
                           for c in comments):
            print(f"#{number:03d}: answer comment {'would be ' if dry else ''}added")
            if not dry:
                try:
                    ig_call(cfg, "POST", f"{m['id']}/comments", message=bot.ig_answer_text(q), access_token=token)
                except Exception as e:
                    print("answer comment failed:", e)
        if m.get("comments_count") or comments:
            print(f"[scan] #{number:03d} {m.get('media_type')} count={m.get('comments_count')} fetched={len(comments)}")
        for c in comments:
            user = (c.get("username") or "").lower()
            if not user or user == me:
                continue
            if any((r.get("username") or "").lower() == me for r in c.get("replies", {}).get("data", [])):
                continue
            seen += 1
            letter = pick(c.get("text", ""), q["options"])
            if letter is None and any(number == n and user == u and c.get("text", "").startswith(t)
                                      for n, u, t in IGNORE):
                seen -= 1
                continue
            if letter is None:
                print(f"[unclear] #{number:03d} @{c.get('username')}: {c.get('text', '')[:120]!r} (answer {q['answer']})")
                if c["id"] not in flagged and (DOUBT.search(c.get("text", "")) or
                                               len(set(re.findall(r"\b[a-d]\b", clean(c.get("text", ""))))) > 1):
                    msg = (f"Instagram comment on MCQ #{number:03d} needs you (answer {q['answer']}):\n"
                           f"@{c.get('username')}: {c.get('text', '')[:300]}\n{m.get('permalink', '')}")
                    print("[flag]", msg.replace("\n", " | "))
                    if not dry:
                        bot.tell_owner(tg_token, msg)
                        flagged.append(c["id"])
                continue
            if sent >= MAX_REPLIES:
                continue
            text = reply_text(q, letter, c.get("username"), c["id"], why)
            print(f"#{number:03d} @{c.get('username')}: {c.get('text', '')[:60]!r} -> {letter} "
                  f"({'right' if letter == q['answer'] else 'wrong'})\n    {text}")
            if dry:
                sent += 1
                continue
            try:
                ig_call(cfg, "POST", f"{c['id']}/replies", message=text, access_token=token)
                sent += 1
                time.sleep(GAP)
            except Exception as e:
                print("reply failed:", e)
                if "limit" in str(e).lower() or "block" in str(e).lower():
                    bot.tell_owner(tg_token, f"Instagram stopped the MCQ comment replies for now: {e}")
                    break
    print(f"{len(media)} posts checked, {seen} comments waiting, {sent} {'would be ' if dry else ''}replied")

    # remind the owner once a day when the coming week's Instagram questions have no "why not" lines yet
    upcoming = [q["id"] for q in qs.values() if q.get("route") == "instagram" and q["id"] not in posted][:28]
    missing = [i for i in upcoming if i not in why]
    today = time.strftime("%Y-%m-%d")
    if missing and state.get("why_not_alert") != today:
        msg = (f"{len(missing)} of the next {len(upcoming)} Instagram MCQs have no 'why not' lines for the comment "
               f"replies (first: {missing[0]}). Ask Claude to add them to why_not.json.")
        print("[owner]", msg)
        if not dry:
            bot.tell_owner(tg_token, msg)
            state["why_not_alert"] = today
            flagged.append("")          # make sure the state gets saved below
    if not dry and len(flagged) > n_flag0:
        state["ig_flagged"] = [f for f in flagged if f][-500:]
        (ROOT / "state.json").write_text(json.dumps(state, indent=1))
        bot.git("add", "state.json")
        bot.git("commit", "-m", "Record flagged Instagram comments / reminders")
        bot.git_push()


if __name__ == "__main__":
    main()
