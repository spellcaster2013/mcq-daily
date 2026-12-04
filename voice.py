"""Voice-over for MCQ reels with Kokoro-82M (Apache-2.0, runs on CPU, no account or API key).

Three short lines per reel:
  hook      as the question appears
  answer    when the right option turns lime ("Answer: C. ...")
  take-home when the pearl panel comes up
The music is ducked under the voice.

Model files (about 350 MB) are fetched once from the kokoro-onnx GitHub release into models/.
"""
import os
import re
import urllib.request
import wave
from pathlib import Path

import numpy as np
from scipy.signal import resample_poly

ROOT = Path(__file__).parent
MODELS = Path(os.environ.get("KOKORO_DIR", ROOT / "models"))
REL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
FILES = ("kokoro-v1.0.onnx", "voices-v1.0.bin")
SR = 44100
SPEED = 1.05
_K = [None]

# ---------- text to speakable text ----------
ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10, "XI": 11, "XII": 12}
ROMAN_AFTER = r"(?:class|grade|type|stage|zone|level|phase|part|lobe|segment|nerve|cranial nerve|factor|degree|Bismuth|Clavien-Dindo)"
WORD_ACRONYMS = {"GIST", "GISTs", "ERAS", "HIPEC", "ECMO", "TIPS", "MELD", "NICE", "SIRS", "AIDS", "RECIST", "DOTATATE",
                 "FAST", "EVAR", "TEVAR", "SOFA", "NOTES", "PEEP", "CHOP", "SCARE", "MALT", "MEN", "FOLFOX", "FOLFIRI",
                 "FOLFIRINOX", "CAPOX", "MAP", "TACE", "PIPAC", "STRASS", "AMAROS", "KATHERINE", "SWOG", "NAVIGATOR",
                 "DYNAMIC", "COMBI-AD", "ACOSOG", "EORTC", "RTOG", "SPECT", "PET", "LASER", "BRCA", "HER", "KEYNOTE",
                 "DESTINY", "CREATE-X", "OlympiA", "ASA", "NOAC", "DOAC", "ARDS", "SMA", "SMV", "IMA", "IMV"}
SPELL_OUT = {"ARDS": "eigh R D S", "SMA": "S M eigh", "SMV": "S M V", "IMA": "I M eigh", "IMV": "I M V", "ASA": "eigh S eigh",
             "NOAC": "noh-ack", "DOAC": "dee-oh-ack", "BRCA": "bracka", "HER": "her", "EORTC": "E O R T C", "RTOG": "R T O G",
             "SWOG": "swog", "SPECT": "spect", "PET": "pet", "ACOSOG": "acko-sog"}
REPL = [
    (r"(\d+)\s*/\s*(\d+)\s*mm\s?Hg", r"\1 over \2"),
    (r"mm\s?Hg", " millimetres of mercury"),
    (r"cm\s?H2O", " centimetres of water"),
    (r"mL/h\b", " millilitres per hour"), (r"mL/kg/h\b", " millilitres per kilo per hour"), (r"mL/kg\b", " millilitres per kilo"),
    (r"mg/dL\b", " milligrams per decilitre"), (r"g/dL\b", " grams per decilitre"), (r"mmol/L\b", " millimoles per litre"),
    (r"U/L\b", " units per litre"), (r"ng/mL\b", " nanograms per millilitre"), (r"IEQ/kg\b", " islet equivalents per kilo"),
    (r"/µL\b", " per microlitre"), (r"/min\b", " per minute"), (r"/day\b", " a day"), (r"/h\b", " per hour"),
    (r"\bmL\b", " millilitres"), (r"\bmg\b", " milligrams"), (r"\bkg\b", " kilos"), (r"\bcm\b", " centimetres"),
    (r"\bmm\b", " millimetres"), (r"\bGy\b", " gray"), (r"\bHU\b", " Hounsfield units"), (r"\bIU\b", " units"),
    (r"(\d)\s*[–-]\s*(\d)", r"\1 to \2"), (r"%", " percent"), (r"°C", " degrees"), (r"≥", " at least "),
    (r"≤", " up to "), (r"<", " under "), (r">", " over "), (r"×", " times "), (r"→", ", then "), (r"±", " plus or minus "),
    (r"\bvs\.?\b", "versus"), (r"\be\.g\.", "for example"), (r"\bi\.e\.", "that is"), (r"\bdx\b", "diagnosis"),
    (r"PaO2\s*/\s*FiO2", "P F ratio"), (r"\bD\+\s*/\s*R−", "donor positive, recipient negative"),
    (r"\bIV\b(?!\s*(?:collapse))", "I.V."), (r"\bGA\b", "general anaesthesia"), (r"\bLA\b", "local anaesthesia"),
    (r"\bOT\b", "theatre"), (r"\bpt\b", "patient"),
    (r"&", " and "), (r"\s*/\s*", " or "), (r"(\w)–(\w)", r"\1-\2"), (r"\s*–\s*", ", "),
]


def spoken(text):
    t = " ".join(text.replace("\n", ". ").split())
    t = re.sub(r"\.\s*\.", ".", t)
    # roman numerals after class/grade/type... -> digits, keeping a/b suffixes ("IIIb" -> "3 B")
    t = re.sub(rf"\b({ROMAN_AFTER})\s+([IVX]+)([a-c]?)\b",
               lambda m: f"{m.group(1)} {ROMAN.get(m.group(2), m.group(2))}{(' ' + m.group(3).upper()) if m.group(3) else ''}"
               if m.group(2) in ROMAN else m.group(0), t, flags=re.I)
    for a, b in REPL:
        t = re.sub(a, b, t)
    # acronyms: keep the ones said as words, spell the rest letter by letter
    def acr(m):
        w = m.group(0)
        if w in SPELL_OUT:
            return SPELL_OUT[w]
        if w in WORD_ACRONYMS or len(w) < 2:
            return w
        return " ".join("eigh" if c == "A" else c for c in w)   # a lone "A" is read as "uh"
    t = re.sub(r"\b[A-Z][A-Z0-9]{1,6}\b", acr, t)
    return " ".join(t.split())


TAKE = ["explanation"]     # what the last line reads: "explanation" (the full text) or "takehome" (the lime box)


def lines(q):
    """The three lines spoken in a reel."""
    import reel2
    letter = q["answer"]
    opt = q["options"]["ABCD".index(letter)]
    if TAKE[0] == "explanation":
        take = q["explanation"]
    else:
        take = q.get("takehome") or q["pearl"]
    return {"hook": spoken(reel2.hook_text(q)),
            "answer": spoken(f"Answer, {letter}. {opt}."),
            "take": spoken(take)}


# ---------- synthesis ----------
def model():
    if _K[0] is None:
        MODELS.mkdir(parents=True, exist_ok=True)
        for f in FILES:
            p = MODELS / f
            if not p.exists():
                print(f"downloading {f} ...")
                urllib.request.urlretrieve(REL + f, p)
        from kokoro_onnx import Kokoro
        _K[0] = Kokoro(str(MODELS / FILES[0]), str(MODELS / FILES[1]))
    return _K[0]


def say(text, voice):
    lang = "en-gb" if voice.startswith("b") else "en-us"
    samples, sr = model().create(text, voice=voice, speed=SPEED, lang=lang)
    a = np.asarray(samples, dtype=np.float32)
    a = resample_poly(a, SR, sr).astype(np.float32)
    nz = np.flatnonzero(np.abs(a) > 0.01)                      # trim silence at the ends
    if len(nz):
        a = a[max(0, nz[0] - 800): nz[-1] + 2400]
    a = a / (np.sqrt(np.mean(a ** 2)) + 1e-9) * 0.13           # even loudness across lines
    return np.tanh(a * 1.3) / 1.3                                # soft-limit the peaks


def prepare(q, voice):
    """Synthesise the three clips; returns {name: samples at 44.1 kHz}."""
    return {k: say(v, voice) for k, v in lines(q).items()}


def durations(clips):
    return {k: len(v) / SR for k, v in clips.items()}


def place(tl, clips):
    """Start time of each clip on the reel timeline."""
    return {"hook": 0.35,
            "answer": tl["rev"] + tl["correct"] + 0.35,
            "take": tl["pearl"] + 0.45}


def mix(wav_path, tl, clips, duck=0.25, bed=0.75):
    """Lay the voice over the music wav in place, ducking the music under speech."""
    with wave.open(str(wav_path)) as w:
        sr, n = w.getframerate(), w.getnframes()
        music = np.frombuffer(w.readframes(n), dtype=np.int16).astype(np.float32) / 32768
    assert sr == SR
    voice = np.zeros_like(music)
    gate = np.zeros_like(music)
    for k, t0 in place(tl, clips).items():
        a = clips[k]
        i = int(t0 * SR)
        j = min(len(music), i + len(a))
        if j > i:
            voice[i:j] += a[: j - i]
            gate[max(0, i - int(0.15 * SR)): min(len(music), j + int(0.25 * SR))] = 1
    # smooth the gate so the music dips and recovers gently (~120 ms)
    win = int(0.12 * SR)
    gate = np.convolve(gate, np.ones(win) / win, mode="same")
    out = music * bed * (1 - (1 - duck) * gate) + voice
    out = out / max(1.0, float(np.max(np.abs(out))) / 0.97)
    with wave.open(str(wav_path), "w") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((out * 32000).astype(np.int16).tobytes())
