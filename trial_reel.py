"""Instagram TRIAL reels (shown to non-followers first). Separate from the MCQ queue: nothing here
touches questions.json, state.json or the #NNN numbering, and nothing goes to Telegram/Facebook/Threads.

  python trial_reel.py render  trial/T001_x.json              -> trial/T001_x.mp4 (Stella voice)
  python trial_reel.py publish trial/T001_x.json MANUAL       -> trial reel (MANUAL or SS_PERFORMANCE)
The mp4 must be committed before publishing (it is served from raw.githubusercontent.com).
"""
import json
import os
import sys
import time
from pathlib import Path

import bot
import reel2

cfg = json.loads(Path("config.json").read_text())
d = cfg["destinations"]["instagram"]
src = Path(sys.argv[2])
mp4 = src.with_suffix(".mp4")

if sys.argv[1] == "render":
    import voice
    reel2.MUSIC[0] = d.get("reel_music", "chill")
    reel2.THEME[0] = d.get("reel_theme", "lime")
    reel2.VOICE[0] = os.environ.get("REEL_VOICE", d["reel_voice"]) or None
    voice.TAKE[0] = d.get("reel_voice_reads", "explanation")
    out, tl = reel2.build(json.loads(src.read_text()), d, mp4)
    print(out, "seconds:", tl["total"])
else:
    strategy = sys.argv[3] if len(sys.argv) > 3 else "MANUAL"
    assert strategy in ("MANUAL", "SS_PERFORMANCE")
    token, uid = os.environ["IG_ACCESS_TOKEN"], cfg["ig_user_id"]
    repo = os.environ.get("GITHUB_REPOSITORY", "spellcaster2013/mcq-daily")
    url = f"https://raw.githubusercontent.com/{repo}/{bot.git('rev-parse', 'HEAD')}/{mp4}"
    box = bot.ig_call(cfg, "POST", f"{uid}/media", media_type="REELS", video_url=url,
                      caption=src.with_suffix(".txt").read_text().strip(), thumb_offset="1000",
                      trial_params=json.dumps({"graduation_strategy": strategy}), access_token=token)["id"]
    status = {}
    for _ in range(60):
        status = bot.ig_call(cfg, "GET", box, fields="status_code,status", access_token=token)
        if status.get("status_code") in ("FINISHED", "ERROR", "EXPIRED"):
            break
        time.sleep(5)
    if status.get("status_code") != "FINISHED":
        raise SystemExit(f"trial reel container: {status}")
    media = bot.ig_call(cfg, "POST", f"{uid}/media_publish", creation_id=box, access_token=token)["id"]
    print("TRIAL published:", media, bot.ig_call(cfg, "GET", media, fields="permalink", access_token=token).get("permalink"))
