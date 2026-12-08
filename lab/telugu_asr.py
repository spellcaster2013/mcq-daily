"""Transcribe every Telugu take with faster-whisper and score it against the script
(character similarity), so a clean take can be picked without listening to all of them."""
import difflib, glob, json, os, sys
from faster_whisper import WhisperModel

lines = json.load(open(sys.argv[1], encoding="utf-8"))["lines"]
m = WhisperModel("medium", device="cpu", compute_type="int8")
out = []
for f in sorted(glob.glob("lab/out/telugu/*/l*.wav")):
    i = int(os.path.basename(f)[1:-4])
    segs, _ = m.transcribe(f, language="te", beam_size=5)
    txt = "".join(s.text for s in segs).strip()
    score = difflib.SequenceMatcher(None, lines[i - 1].replace(" ", ""), txt.replace(" ", "")).ratio()
    out.append({"file": f, "line": i, "score": round(score, 3), "heard": txt})
    print(f, round(score, 3), txt, flush=True)
json.dump(out, open("lab/out/telugu/asr.json", "w"), indent=1, ensure_ascii=False)
