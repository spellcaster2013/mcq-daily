"""Cut the PrepX Slide screen recording into the frames the second ad needs.

python ads/rec_frames.py RECORDING.mov OUT_DIR
For each piece: decode [t0, t1] at `fps` samples per second of recording, crop a fixed window
(full-resolution pixels) and resize it to `width`, save OUT_DIR/<name>/NNNN.jpg and OUT_DIR/index.json.
Windows are cropped below the browser bar and the site header and above the "You have N Gems." line,
so browser tabs and account details never show (nothing is painted over).
"""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

SRC, OUT = sys.argv[1], Path(sys.argv[2])
W0, H0 = 3024, 1964
# name: (t0, t1, samples per second, crop box in full-res px, output width)
PIECES = {
    "setup":   (8.4, 13.8, 30, (236, 460, 1276, 1810), 960),    # left panel: curriculum, audience, deck length, Build outline
    "build":   (17.0, 51.0, 4, (1310, 380, 2710, 1320), 960),    # outline being laid out
    "outline": (53.5, 68.0, 15, (1310, 380, 2710, 1320), 960),   # outline, then "newer advances" added
    "write":   (69.0, 127.5, 8, (1300, 380, 2740, 1620), 960),   # cards being written, images found
    "themes":  (131.4, 158.0, 10, (752, 490, 2752, 1950), 960),  # theme strip and the slide preview
    "title":   (141.0, 141.1, 10, (760, 832, 2744, 1946), 1200), # Operating Theatre title slide
    "buttons": (141.0, 141.1, 10, (1920, 390, 2752, 480), 1200), # Present / Animated .html / Download .pptx
}


def balance_visible(im):
    """True if the gem-balance line ('You have 💎 N Gems.') is in the frame: its number is the only
    cyan-blue text in the left part of these panels. Used to check the crops, never to paint over."""
    a = np.asarray(im).astype(np.int16)
    w = a.shape[1]
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    hit = (b - g > 25) & (b > 150) & (r < 70)
    hit[:, int(w * 0.45):] = False
    ys = np.nonzero(hit)[0]
    return len(ys) >= 40 and ys.max() - ys.min() <= 60


CHECK = {"build", "outline", "write"}


def cut(name, t0, t1, fps, box, width):
    d = OUT / name
    d.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-loglevel", "error", "-ss", str(t0), "-t", str(t1 - t0), "-i", SRC,
           "-vf", f"fps={fps}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    n, size = 0, W0 * H0 * 3
    while True:
        buf = p.stdout.read(size)
        if len(buf) < size:
            break
        im = Image.frombuffer("RGB", (W0, H0), buf).crop(box)
        if name in CHECK and balance_visible(im):
            print(f"  WARNING {name} frame {n}: gem balance line in the crop", flush=True)
        im = im.resize((width, round(width * im.height / im.width)), Image.LANCZOS)
        im.save(d / f"{n:04d}.jpg", quality=90)
        n += 1
    p.wait()
    print(name, n, "frames", flush=True)
    return {"t0": t0, "fps": fps, "n": n, "box": box}


index = {name: cut(name, *spec) for name, spec in PIECES.items()}
(OUT / "index.json").write_text(json.dumps(index, indent=1))
