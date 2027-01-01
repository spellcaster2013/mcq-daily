"""Post one hand-written reply under one comment. Env: NUMBER (MCQ number), COMMENTER (username), STARTS (start of the comment), MESSAGE."""
import json
import os
from pathlib import Path

from bot import ig_call
from ig_replies import pages

cfg = json.loads(Path("config.json").read_text())
state = json.loads(Path("state.json").read_text())
token = os.environ["IG_ACCESS_TOKEN"]
number, user, starts, msg = int(os.environ["NUMBER"]), os.environ["COMMENTER"].lstrip("@").lower(), os.environ["STARTS"], os.environ["MESSAGE"].strip()
me = ig_call(cfg, "GET", cfg["ig_user_id"], fields="username", access_token=token)["username"].lower()
ids = {int(k): str(v) for k, v in state.get("ig_media", {}).items()}
ids.update({int(r["number"]): str(r["media"]) for r in state.get("reels", []) if r.get("media") and int(r["number"]) not in ids})
found = [c for c in pages(cfg, f"{ids[number]}/comments", token, fields="id,text,username,replies{username}", limit=50)
         if (c.get("username") or "").lower() == user and (c.get("text") or "").startswith(starts)]
if len(found) != 1 or not msg:
    raise SystemExit(f"expected exactly one matching comment, found {len(found)}")
c = found[0]
if any((r.get("username") or "").lower() == me for r in c.get("replies", {}).get("data", [])):
    raise SystemExit("already replied to this comment; nothing posted")
res = ig_call(cfg, "POST", f"{c['id']}/replies", message=msg, access_token=token)
print("REPLIED", res.get("id"), "under", repr(c["text"]))
