"""MeloTTS (MIT, MyShell) accent voices for the voice lab.

python lab/melo_lab.py SCRIPT.json
For the American female voice writes
  lab/out/<script>_melo_<acc>/<key>.wav   the script read directly by MeloTTS
  lab/out/ref_<acc>.wav                   a ~12 s reference clip that Chatterbox clones (voice_lab.py au / us)
Runs in its own Python 3.10 venv in GitHub Actions (see .github/workflows/voice-accents.yml).
"""
import json
import sys
from pathlib import Path

from melo.api import TTS

HERE = Path(__file__).parent
OUT = HERE / "out"
SCRIPT = json.load(open(HERE.parent / sys.argv[1]))
NAME = Path(sys.argv[1]).stem
REF_TEXT = ("Good morning, everyone. Today we will walk through a short case, step by step, "
            "and then look at what the evidence actually says. Take your time, and jot down "
            "anything that surprises you. We'll come back to it at the end.")
ACCENTS = {"us": "EN-US"}            # Australian (EN-AU) was tried on 2026-12-07 and dropped

m = TTS(language="EN", device="cpu")
spk = m.hps.data.spk2id
print("speakers:", list(spk.keys()), flush=True)
OUT.mkdir(parents=True, exist_ok=True)
for acc, sid in ACCENTS.items():
    d = OUT / f"{NAME}_melo_{acc}"
    d.mkdir(parents=True, exist_ok=True)
    m.tts_to_file(REF_TEXT, spk[sid], str(OUT / f"ref_{acc}.wav"), speed=1.0, quiet=True)
    for key, text in SCRIPT:
        m.tts_to_file(text, spk[sid], str(d / f"{key}.wav"), speed=1.0, quiet=True)
    print(acc, "done", flush=True)
