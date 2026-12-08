"""Telugu narration with free open-source TTS (samples only, posts nothing).

Engines:
  parler : AI4Bharat Indic Parler-TTS (Apache-2.0), Telugu speakers Lalitha / Prakash
  mms    : Meta MMS-TTS Telugu (VITS)
Writes lab/out/telugu/<engine>_<speaker>_s<seed>/lN.wav
Usage: python lab/telugu_tts.py lab/telugu_delim.json parler|mms
"""
import json, os, sys, time
import numpy as np
import soundfile as sf
import torch

script = json.load(open(sys.argv[1], encoding="utf-8"))
engine = sys.argv[2]
lines = script["lines"]
root = os.path.join("lab", "out", "telugu")
os.makedirs(root, exist_ok=True)
log = []

def save(folder, i, audio, sr):
    d = os.path.join(root, folder)
    os.makedirs(d, exist_ok=True)
    sf.write(os.path.join(d, f"l{i}.wav"), audio.astype(np.float32), sr)
    dur = len(audio) / sr
    log.append({"take": folder, "line": i, "sec": round(dur, 2),
                "s_per_char": round(dur / len(lines[i - 1]), 4)})
    print(folder, i, round(dur, 2), flush=True)

if engine == "parler":
    from parler_tts import ParlerTTSForConditionalGeneration
    from transformers import AutoTokenizer
    mid = "ai4bharat/indic-parler-tts"
    model = ParlerTTSForConditionalGeneration.from_pretrained(mid).eval()
    tok = AutoTokenizer.from_pretrained(mid)
    dtok = AutoTokenizer.from_pretrained(model.config.text_encoder._name_or_path)
    sr = model.config.sampling_rate
    speakers = {
        "Lalitha": "Lalitha speaks in a warm, clear and expressive voice at a moderate pace, "
                   "like a news explainer. The recording is very high quality, close-sounding, with no background noise.",
        "Prakash": "Prakash speaks in a clear, confident voice at a moderate pace, like a news explainer. "
                   "The recording is very high quality, close-sounding, with no background noise.",
    }
    jobs = [("Lalitha", 7), ("Lalitha", 11), ("Prakash", 7)]
    for spk, seed in jobs:
        d = dtok(speakers[spk], return_tensors="pt")
        for i, line in enumerate(lines, 1):
            torch.manual_seed(seed)
            p = tok(line, return_tensors="pt")
            t = time.time()
            with torch.no_grad():
                g = model.generate(input_ids=d.input_ids, attention_mask=d.attention_mask,
                                   prompt_input_ids=p.input_ids, prompt_attention_mask=p.attention_mask)
            save(f"parler_{spk}_s{seed}", i, g.cpu().numpy().squeeze(), sr)
            print("  took", round(time.time() - t, 1), "s", flush=True)
elif engine == "mms":
    from transformers import VitsModel, AutoTokenizer
    mid = "facebook/mms-tts-tel"
    model = VitsModel.from_pretrained(mid).eval()
    tok = AutoTokenizer.from_pretrained(mid)
    print("uroman needed:", getattr(tok, "is_uroman", None))
    for seed in (7, 11):
        for i, line in enumerate(lines, 1):
            text = line
            if getattr(tok, "is_uroman", False):
                import uroman as ur
                text = ur.Uroman().romanize_string(line)
            torch.manual_seed(seed)
            ids = tok(text, return_tensors="pt")
            with torch.no_grad():
                w = model(**ids).waveform
            save(f"mms_s{seed}", i, w.squeeze().numpy(), model.config.sampling_rate)

json.dump(log, open(os.path.join(root, f"log_{engine}.json"), "w"), indent=1, ensure_ascii=False)
