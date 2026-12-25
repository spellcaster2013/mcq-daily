"""Print follower count and per-post likes/comments/poll votes for the Instagram account."""
import json, os
from pathlib import Path
import bot

cfg = json.loads(Path("config.json").read_text())
tok = os.environ["IG_ACCESS_TOKEN"]
uid = os.environ.get("IG_USER_ID") or cfg["ig_user_id"]
if tok.startswith("EA"):  # show what the token may do (never the token itself)
    try:
        d = bot.ig_call(cfg, "GET", "debug_token", input_token=tok, access_token=tok).get("data", {})
        print("TOKEN app", d.get("app_id"), "expires", d.get("expires_at"), "scopes", ",".join(d.get("scopes", [])))
    except Exception as e:
        print("token check failed:", e)
if os.environ.get("THREADS_TOKEN"):   # reading the publishing limit also proves the token may publish
    try:
        t = os.environ["THREADS_TOKEN"]
        me = bot.threads_call("GET", "v1.0/me", fields="id,username", access_token=t)
        lim = bot.threads_call("GET", "v1.0/me/threads_publishing_limit", fields="quota_usage,config", access_token=t)
        print("THREADS", me.get("username"), json.dumps(lim.get("data")))
    except Exception as e:
        print("threads check failed:", e)
else:
    print("THREADS no token yet")
acc =bot.ig_call(cfg, "GET", uid, fields="username,followers_count,follows_count,media_count,biography,website,name", access_token=tok)
print("ACCOUNT", json.dumps(acc))
res = bot.ig_call(cfg, "GET", f"{uid}/media", fields="id,timestamp,media_type,like_count,comments_count,caption,permalink", limit=60, access_token=tok)
for m in res.get("data", []):
    poll = ""
    try:
        p = bot.ig_call(cfg, "GET", f"{m['id']}/poll_attachment", access_token=tok)
        poll = json.dumps(p)[:200]
    except Exception as e:
        poll = f"poll? {str(e)[:60]}"
    for ins in ("reach,saved,shares,total_interactions",):
        try:
            i = bot.ig_call(cfg, "GET", f"{m['id']}/insights", metric=ins, access_token=tok)
            poll += " INS " + json.dumps({x['name']: x['values'][0]['value'] for x in i.get('data', [])})
        except Exception as e:
            poll += f" ins? {str(e)[:50]}"
    print("POST", m["timestamp"], m["media_type"], "likes", m.get("like_count"), "comments", m.get("comments_count"),
          (m.get("caption") or "")[:40].replace("\n", " "), "|", poll)
