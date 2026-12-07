"""Find the smoothest Stella reading of the brand name "PrepX Slide" in the ad lines.

python lab/brand_lab.py
Each line that says the brand is read with several spellings and seeds (Stella's settings). Every take is
timed word by word with faster-whisper, and the gap inside "PrepX Slide" is measured from the audio itself
(longest quiet stretch between the start of the brand and the start of "Slide"). The take with the smallest
gap, and a short brand, wins. Writes lab/out/brand/<line>/<spelling>_<seed>.wav, lab/out/brand/best_<line>.wav
and lab/out/brand/report.json. Runs in GitHub Actions (models come from Hugging Face).
"""
import json
import re
from pathlib import Path

import numpy as np
import torch
import torchaudio as ta

HERE = Path(__file__).parent
OUT = HERE / "out" / "brand"
STELLA = dict(audio_prompt_path=str(HERE / "ref_voice1.wav"), exaggeration=0.6, cfg_weight=0.4)
LINES = {
    "ad1_l4": "In under two minutes, {B} writes the whole deck. Clinical outline, tables, flowcharts, and speaker notes.",
    "ad2_l3": "{B} plans the outline. Add what you need, like newer advances.",
}
SPELL = {"prep_x": "Prep X Slide", "prepx": "PrepX Slide", "prepex": "Prepex Slide", "hyphen": "Prep-ex Slide"}
SEEDS = [7, 11]
torch.set_num_threads(4)


def quiet_runs(a, sr, t0, t1):
    """Longest quiet stretch (s) in a[t0:t1]."""
    hop = sr // 100
    seg = a[int(t0 * sr): int(t1 * sr)]
    if len(seg) < hop:
        return 0.0
    env = np.array([np.sqrt(np.mean(seg[i:i + hop] ** 2)) for i in range(0, len(seg) - hop, hop)])
    ref = np.percentile(np.abs(a), 99) + 1e-9
    quiet = env < 0.04 * ref
    best = run = 0
    for q in quiet:
        run = run + 1 if q else 0
        best = max(best, run)
    return best / 100


def measure(path, whisper):
    segs, _ = whisper.transcribe(str(path), word_timestamps=True, language="en")
    words = [(w.word.strip().lower().strip(".,!?"), w.start, w.end) for s in segs for w in s.words]
    heard = " ".join(w for w, _, _ in words)
    i = next((k for k, w in enumerate(words) if w[0].startswith("slide")), None)
    if i is None or i == 0:
        return {"heard": heard, "ok": False}
    j = i - 1
    while j > 0 and re.fullmatch(r"(x|ex|-ex|prep|prep-)", words[j][0]) and re.match(r"prep", words[j - 1][0]):
        j -= 1
    brand = " ".join(w for w, _, _ in words[j:i])
    wav, sr = ta.load(str(path))
    a = wav.mean(0).numpy()
    gap = quiet_runs(a, sr, words[j][1], words[i][1] + 0.05)
    span = words[i][2] - words[j][1]
    return {"heard": heard, "brand_heard": brand, "ok": brand.startswith("prep"),
            "gap": round(gap, 3), "span": round(span, 3), "score": round(gap + 0.3 * span, 3)}


def main():
    from chatterbox.tts import ChatterboxTTS
    from faster_whisper import WhisperModel
    tts = ChatterboxTTS.from_pretrained(device="cpu")
    whisper = WhisperModel("small.en", device="cpu", compute_type="int8")
    report = {}
    for key, line in LINES.items():
        d = OUT / key
        d.mkdir(parents=True, exist_ok=True)
        takes = []
        for name, brand in SPELL.items():
            for seed in SEEDS:
                torch.manual_seed(seed)
                wav = tts.generate(line.format(B=brand), **STELLA)
                p = d / f"{name}_{seed}.wav"
                ta.save(str(p), wav, tts.sr)
                m = measure(p, whisper)
                m.update(take=p.name, spelling=brand, seconds=round(wav.shape[1] / tts.sr, 2))
                takes.append(m)
                print(key, m, flush=True)
        good = [t for t in takes if t["ok"]] or takes
        best = min(good, key=lambda t: t.get("score", 99))
        (OUT / f"best_{key}.wav").write_bytes((d / best["take"]).read_bytes())
        report[key] = {"best": best, "takes": takes}
    (OUT / "report.json").write_text(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
