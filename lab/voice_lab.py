"""Voice lab: render the same narration with Chatterbox (MIT, Resemble AI) for listening tests.

Runs in GitHub Actions (needs Hugging Face for the model). Writes MP3s into lab/out/.
"""
import json
import subprocess
import sys
import time
from pathlib import Path

import torch
import torchaudio as ta

HERE = Path(__file__).parent
OUT = HERE / "out"
OUT.mkdir(exist_ok=True)
QID = sys.argv[1] if len(sys.argv) > 1 else "SB027-01"
q = next(x for x in json.load(open(HERE.parent / "questions.json")) if x["id"] == QID)

letter = q["answer"]
opt = q["options"]["ABCD".index(letter)]
SCRIPT = [q["hook"], f"The answer is {letter}, {opt[0].lower() + opt[1:]}."]
SCRIPT += [s.strip() + "." for s in q["explanation"].rstrip(".").split(". ")]
REF = str(HERE / "ref_voice1.wav")
torch.set_num_threads(4)


def render(name, model, sr, pause_s, **kw):
    t = time.time()
    parts = []
    for i, s in enumerate(SCRIPT):
        wav = model.generate(s, **kw)
        parts += [wav, torch.zeros(1, int(sr * (0.9 if i < 2 else pause_s)))]
    audio = torch.cat(parts[:-1], dim=1)
    wav_path = OUT / f"{name}.wav"
    ta.save(str(wav_path), audio, sr)
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(wav_path), "-c:a", "libmp3lame", "-b:a", "128k",
                    str(OUT / f"{name}.mp3")], check=True)
    wav_path.unlink()
    print(f"{name}: {audio.shape[1] / sr:.1f}s of audio in {time.time() - t:.0f}s", flush=True)


from chatterbox.tts import ChatterboxTTS  # noqa: E402

m = ChatterboxTTS.from_pretrained(device="cpu")
render("1_chatterbox_default_voice", m, m.sr, 0.5, exaggeration=0.5, cfg_weight=0.5)
render("2_chatterbox_default_voice_expressive", m, m.sr, 0.5, exaggeration=0.7, cfg_weight=0.3)
render("3_chatterbox_voice1_clone", m, m.sr, 0.5, audio_prompt_path=REF, exaggeration=0.6, cfg_weight=0.4)
del m

try:
    from chatterbox.tts_turbo import ChatterboxTurboTTS
    mt = ChatterboxTurboTTS.from_pretrained(device="cpu")
    render("4_chatterbox_turbo_voice1_clone", mt, mt.sr, 0.5, audio_prompt_path=REF)
except Exception as e:  # turbo is optional
    print("turbo skipped:", e)
