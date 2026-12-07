"""Post a video already in the repo as an Instagram Reel on @scalpelxlab.

Usage: python post_video.py VIDEO_PATH CAPTION_FILE
The video must be committed (it is served from raw.githubusercontent.com).
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from bot import ig_call  # noqa: E402


def main():
    video, cap_file = sys.argv[1], sys.argv[2]
    cfg = json.loads((ROOT / "config.json").read_text())
    token = os.environ["IG_ACCESS_TOKEN"]
    ig_id = os.environ.get("IG_USER_ID") or cfg.get("ig_user_id")
    caption = (ROOT / cap_file).read_text().strip()
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    repo = os.environ.get("GITHUB_REPOSITORY", "spellcaster2013/mcq-daily")
    url = f"https://raw.githubusercontent.com/{repo}/{sha}/{video}"
    for _ in range(12):
        if requests.head(url, timeout=20).status_code == 200:
            break
        time.sleep(5)
    print("video:", url)
    box = ig_call(cfg, "POST", f"{ig_id}/media", media_type="REELS", video_url=url, caption=caption,
                  share_to_feed="true", thumb_offset="1500", access_token=token)["id"]
    status = None
    for _ in range(60):
        info = ig_call(cfg, "GET", box, fields="status_code,status", access_token=token)
        status = info.get("status_code")
        if status == "FINISHED":
            break
        if status in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"reel container {status}: {info.get('status')}")
        time.sleep(5)
    if status != "FINISHED":
        raise RuntimeError(f"reel not ready after 5 min (status {status})")
    media = ig_call(cfg, "POST", f"{ig_id}/media_publish", creation_id=box, access_token=token)["id"]
    link = ig_call(cfg, "GET", media, fields="permalink", access_token=token).get("permalink")
    print("published:", media, link)


if __name__ == "__main__":
    main()
