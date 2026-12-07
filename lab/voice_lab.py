"""Voice lab: narrate an MCQ with Chatterbox (MIT, Resemble AI).

python lab/voice_lab.py QID [variants]
  variants: comma list of b1,b2,b3 (Stella),stella,b4,au,us (default: b1,b2,b3,b4; au/us need melo_lab.py first)
Writes lab/out/<QID>_<variant>/hook.wav, answer.wav, s1.wav ... (one file per explanation sentence),
plus a joined preview <QID>_<variant>.mp3. Runs in GitHub Actions (the model comes from Hugging Face).
"""
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import torch
import torchaudio as ta

HERE = Path(__file__).parent
OUT = HERE / "out"
QID = sys.argv[1] if len(sys.argv) > 1 else "SB027-01"
WANT = (sys.argv[2] if len(sys.argv) > 2 and sys.argv[2] else "b1,b2,b3,b4").split(",")
SCRIPT = None
if QID.endswith(".json"):            # a free script: [[key, text], ...] (used for ads)
    SCRIPT = json.load(open(HERE.parent / QID))
    QID = Path(QID).stem
    q = None
else:
    q = next(x for x in json.load(open(HERE.parent / "questions.json")) if x["id"] == QID)
REF = str(HERE / "ref_voice1.wav")
VARIANTS = {   # name: (model, settings)
    "b1": ("std", dict(exaggeration=0.5, cfg_weight=0.5)),
    "b2": ("std", dict(exaggeration=0.7, cfg_weight=0.3)),
    "b3": ("std", dict(audio_prompt_path=REF, exaggeration=0.6, cfg_weight=0.4)),
    "b4": ("turbo", dict(audio_prompt_path=REF)),
    "stella": ("std", dict(audio_prompt_path=REF, exaggeration=0.6, cfg_weight=0.4)),   # Stella = b3
    # accents: clone the MeloTTS reference clips written by melo_lab.py (Australian / American female)
    "au": ("std", dict(audio_prompt_path=str(OUT / "ref_au.wav"), exaggeration=0.5, cfg_weight=0.5)),
    "us": ("std", dict(audio_prompt_path=str(OUT / "ref_us.wav"), exaggeration=0.5, cfg_weight=0.5)),
}
torch.set_num_threads(4)


def sentences(text):
    out, cur = [], []
    for i, w in enumerate(text.split()):
        cur.append(w)
        if (re.search(r"[.?!]$", w) and not re.fullmatch(r"(e\.g|i\.e|vs|Dr|approx)\.", w)) or i == len(text.split()) - 1:
            out.append(" ".join(cur)); cur = []
    return out


if SCRIPT:
    LINES = [tuple(x) for x in SCRIPT]
else:
    letter = q["answer"]
    opt = q["options"]["ABCD".index(letter)]
    LINES = [("hook", q["hook"]), ("answer", f"The answer is {letter}, {opt[0].lower() + opt[1:]}.")]
    LINES += [(f"s{i + 1}", s) for i, s in enumerate(sentences(q.get("explanation") or q["reason"]))]


def render(name, model, kw):
    torch.manual_seed(7)
    t = time.time()
    d = OUT / f"{QID}_{name}"
    d.mkdir(parents=True, exist_ok=True)
    parts = []
    for key, text in LINES:
        wav = model.generate(text, **kw)
        ta.save(str(d / f"{key}.wav"), wav, model.sr)
        parts += [wav, torch.zeros(1, int(model.sr * 0.6))]
    ta.save(str(d / "_preview.wav"), torch.cat(parts, dim=1), model.sr)
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(d / "_preview.wav"), "-c:a", "libmp3lame",
                    "-b:a", "128k", str(OUT / f"{QID}_{name}.mp3")], check=True)
    (d / "_preview.wav").unlink()
    print(f"{QID} {name}: done in {time.time() - t:.0f}s", flush=True)


std = [v for v in WANT if VARIANTS[v][0] == "std"]
if std:
    from chatterbox.tts import ChatterboxTTS
    m = ChatterboxTTS.from_pretrained(device="cpu")
    for v in std:
        render(v, m, VARIANTS[v][1])
    del m
if "b4" in WANT:
    try:
        from chatterbox.tts_turbo import ChatterboxTurboTTS
        mt = ChatterboxTurboTTS.from_pretrained(device="cpu")
        render("b4", mt, VARIANTS["b4"][1])
    except Exception as e:
        print("turbo skipped:", e)
