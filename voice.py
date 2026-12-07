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


TIMINGS = {}   # {"take": [(start, end), ...]} per displayed explanation word, seconds from clip start


def _raw(text, voice):
    lang = "en-gb" if voice.startswith("b") else "en-us"
    samples, sr = model().create(text, voice=voice, speed=SPEED, lang=lang)
    a = resample_poly(np.asarray(samples, dtype=np.float32), SR, sr).astype(np.float32)
    nz = np.flatnonzero(np.abs(a) > 0.01)
    return a[max(0, nz[0] - 600): nz[-1] + 1800] if len(nz) else a


_TOK = [None]


def _tok():
    if _K[0] is not None:
        return _K[0].tokenizer
    if _TOK[0] is None:
        from kokoro_onnx.tokenizer import Tokenizer
        _TOK[0] = Tokenizer()
    return _TOK[0]


def _weight(word, lang):
    ph = _tok().phonemize(spoken(word), lang)
    return len([c for c in ph if c not in "ˈˌː .,;:!?-"]) + 1.5


def say_timed(text, voice):
    """Speak text clause by clause and estimate when each displayed word is said.
    Clause starts are exact; words inside a clause share its time by phoneme count."""
    lang = "en-gb" if voice.startswith("b") else "en-us"
    words = text.split()
    chunks, cur = [], []
    for i, w in enumerate(words):
        cur.append(i)
        if re.search(r"[,;:.?!]$", w) or i == len(words) - 1:
            chunks.append(cur); cur = []
    parts, times, t = [], [], 0.0
    for ch in chunks:
        a = _raw(spoken(" ".join(words[i] for i in ch)), voice)
        dur = len(a) / SR
        ws = [_weight(words[i], lang) for i in ch]
        lead = min(0.06, dur * 0.05)
        acc = t + lead
        for wgt in ws:
            span = (dur - lead) * wgt / sum(ws)
            times.append((acc, acc + span)); acc += span
        pause = 0.28 if re.search(r"[.?!]$", words[ch[-1]]) else 0.12
        parts += [a, np.zeros(int(pause * SR), np.float32)]
        t += dur + pause
    a = np.concatenate(parts)
    a = a / (np.sqrt(np.mean(a[np.abs(a) > 0.005] ** 2)) + 1e-9) * 0.13
    return np.tanh(a * 1.3) / 1.3, times


# ---------- "human" delivery: whole sentences, real pauses, varied pace ----------
COMMA_PAUSE, COLON_PAUSE, SENTENCE_PAUSE = 0.30, 0.40, 0.55
PACE = [1.0, 0.96, 1.03, 0.98, 1.01]     # sentence-to-sentence pace drift, like a person talking
FRAME = 0.01


def _quiet_runs(a, db_below=32):
    n = len(a) // int(FRAME * SR)
    fr = a[: n * int(FRAME * SR)].reshape(n, -1)
    db = 20 * np.log10(np.sqrt(np.mean(fr ** 2, axis=1)) + 1e-9)
    quiet = db < db.max() - db_below
    runs, i = [], 0
    while i < n:
        if quiet[i]:
            j = i
            while j < n and quiet[j]:
                j += 1
            runs.append((i, j)); i = j
        else:
            i += 1
    return runs


def _sentence(words, voice, lang, pace):
    """One sentence spoken in one go (so the intonation flows), with comma pauses lengthened
    inside the short silences the model leaves. Returns audio and (start, end) per word."""
    text = spoken(" ".join(words))
    samples, sr = model().create(text, voice=voice, speed=SPEED * pace, lang=lang, sentence_pause=0, clause_pause=0)
    a = resample_poly(np.asarray(samples, dtype=np.float32), SR, sr).astype(np.float32)
    nz = np.flatnonzero(np.abs(a) > 0.01)
    a = a[max(0, nz[0] - 600): nz[-1] + 1800] if len(nz) else a
    ws = [_weight(w, lang) for w in words]
    dur = len(a) / SR
    # where each clause mark should fall, by phoneme share
    marks = [k for k, w in enumerate(words[:-1]) if re.search(r"[,;:]$", w)]
    runs = _quiet_runs(a)
    cuts = []                                    # (sample index, extra silence, word index)
    for k in marks:
        est = dur * sum(ws[: k + 1]) / sum(ws)
        near = [(abs((r0 + r1) / 2 * FRAME - est), r0, r1) for r0, r1 in runs if abs((r0 + r1) / 2 * FRAME - est) < 0.45]
        if not near:
            continue
        _, r0, r1 = min(near)
        want = COLON_PAUSE if words[k][-1] in ";:" else COMMA_PAUSE
        extra = want - (r1 - r0) * FRAME
        if extra > 0:
            cuts.append((int((r0 + r1) / 2 * FRAME * SR), extra, k))
    # splice the pauses in and work out word times segment by segment
    out, times, pos, seg_start_word, t_out = [], [None] * len(words), 0, 0, 0.0
    bounds = []                                   # (word range, start s, end s) in the output
    for at, extra, k in sorted(cuts):
        out.append(a[pos:at]); seg_dur = (at - pos) / SR
        bounds.append((seg_start_word, k + 1, t_out, t_out + seg_dur))
        out.append(np.zeros(int(extra * SR), np.float32))
        t_out += seg_dur + extra; pos = at; seg_start_word = k + 1
    out.append(a[pos:]); bounds.append((seg_start_word, len(words), t_out, t_out + (len(a) - pos) / SR))
    for w0, w1, s0, s1 in bounds:
        tot = sum(ws[w0:w1]) or 1
        acc = s0 + min(0.05, (s1 - s0) * 0.05)
        for k in range(w0, w1):
            span = (s1 - acc) * ws[k] / tot if k == w0 else (s1 - s0) * ws[k] / tot
            times[k] = (acc, min(s1, acc + span)); acc += span
    return np.concatenate(out), times


def align_words(a, words, lang="en-us"):
    """Estimate (start, end) of each word in a recorded sentence: clause marks are pinned to the
    nearest pause in the audio, words in between share the time by phoneme count."""
    ws = [_weight(w, lang) for w in words]
    dur = len(a) / SR
    runs = [(r0 * FRAME, r1 * FRAME) for r0, r1 in _quiet_runs(a, db_below=30) if r1 - r0 >= 4]
    lead = next((r1 for r0, r1 in runs if r0 <= 0.02), 0.0)          # leading silence
    tail = next((r0 for r0, r1 in reversed(runs) if r1 >= dur - 0.02), dur)
    bounds, w0, t0 = [], 0, lead
    for k, w in enumerate(words[:-1]):
        if not re.search(r"[,;:]$", w):
            continue
        est = t0 + (tail - t0) * sum(ws[w0:k + 1]) / sum(ws[w0:])
        near = [(abs((r0 + r1) / 2 - est), r0, r1) for r0, r1 in runs if t0 < r0 and r1 < tail and abs((r0 + r1) / 2 - est) < 0.6]
        if near:
            _, r0, r1 = min(near)
            bounds.append((w0, k + 1, t0, r0)); w0, t0 = k + 1, r1
    bounds.append((w0, len(words), t0, tail))
    times = [None] * len(words)
    for b0, b1, s0, s1 in bounds:
        tot, acc = sum(ws[b0:b1]) or 1, s0
        for k in range(b0, b1):
            span = (s1 - s0) * ws[k] / tot
            times[k] = (acc, acc + span); acc += span
    return times


def say_human(text, voice):
    lang = "en-gb" if voice.startswith("b") else "en-us"
    words = text.split()
    sents, cur = [], []
    for i, w in enumerate(words):
        cur.append(w)
        if re.search(r"[.?!]$", w) and not re.fullmatch(r"(e\.g|i\.e|vs|Dr|approx)\.", w) or i == len(words) - 1:
            sents.append(cur); cur = []
    parts, times, t = [], [], 0.0
    for si, sw in enumerate(sents):
        pace = 0.95 if si == len(sents) - 1 and len(sents) > 1 else PACE[si % len(PACE)]
        a, wt = _sentence(sw, voice, lang, pace)
        times += [(t + x, t + y) for x, y in wt]
        parts += [a, np.zeros(int(SENTENCE_PAUSE * SR), np.float32)]
        t += len(a) / SR + SENTENCE_PAUSE
    a = np.concatenate(parts[:-1])
    a = a / (np.sqrt(np.mean(a[np.abs(a) > 0.005] ** 2)) + 1e-9) * 0.13
    return np.tanh(a * 1.3) / 1.3, times


# ---------- Chatterbox (MIT, Resemble AI): expressive, human-sounding ----------
CB = {}
CB_STYLES = {   # the styles picked from the voice lab samples
    "b1": dict(exaggeration=0.5, cfg_weight=0.5),
    "b2": dict(exaggeration=0.7, cfg_weight=0.3),                                   # its own voice, expressive
    "b3": dict(audio_prompt_path=str(ROOT / "lab" / "ref_voice1.wav"), exaggeration=0.6, cfg_weight=0.4),  # voice 1
}
CB_STYLES["stella"] = CB_STYLES["b3"]      # "Stella": the female voice (B3), named by the owner


def light(text):
    """Chatterbox reads plain English well; only fix numerals, units and symbols."""
    t = " ".join(text.replace("\n", ". ").split())
    t = re.sub(rf"\b({ROMAN_AFTER})\s+([IVX]+)([a-c]?)\b",
               lambda m: f"{m.group(1)} {ROMAN.get(m.group(2), m.group(2))}{(' ' + m.group(3).upper()) if m.group(3) else ''}"
               if m.group(2) in ROMAN else m.group(0), t, flags=re.I)
    for a, b in REPL:
        t = re.sub(a, b, t)
    return " ".join(t.split())


def sentence_groups(text):
    words, out, cur = text.split(), [], []
    for i, w in enumerate(words):
        cur.append(w)
        if (w[-1] in ".?!" and w not in ("e.g.", "i.e.", "vs.", "Dr.")) or i == len(words) - 1:
            out.append(cur); cur = []
    return out


def _trim(a):
    nz = np.flatnonzero(np.abs(a) > 0.01)
    return a[max(0, nz[0] - 600): nz[-1] + 1800] if len(nz) else a


def _norm(a):
    a = a / (np.sqrt(np.mean(a[np.abs(a) > 0.005] ** 2)) + 1e-9) * 0.13
    return np.tanh(a * 1.3) / 1.3


def _cb_say(text, style, seed):
    import torch
    if "m" not in CB:
        torch.set_num_threads(os.cpu_count() or 4)
        from chatterbox.tts import ChatterboxTTS
        CB["m"] = ChatterboxTTS.from_pretrained(device="cpu")
    m, said = CB["m"], light(text)
    for attempt in range(3):           # re-roll the rare take that runs on or cuts short
        torch.manual_seed(seed + attempt)
        wav = m.generate(said, **CB_STYLES[style])
        a = _trim(resample_poly(wav.squeeze(0).numpy().astype(np.float32), SR, m.sr).astype(np.float32))
        per_char = len(a) / SR / max(1, len(said))
        if 0.025 <= per_char <= 0.11:
            break
        print(f"chatterbox: retake ({per_char:.3f} s/char): {said[:50]}")
    return a


def _cb_prepare(q, style):
    import hashlib
    import reel2
    seed = int(hashlib.md5(q["id"].encode()).hexdigest()[:6], 16)
    letter = q["answer"]
    opt = q["options"]["ABCD".index(letter)]
    if len(opt) > 1 and opt[1].islower():
        opt = opt[0].lower() + opt[1:]
    hook = _cb_say(reel2.hook_text(q), style, seed)
    ans = _cb_say(f"The answer is {letter}, {opt}.", style, seed + 1)
    parts, times, t = [], [], 0.0
    groups = sentence_groups(q.get("explanation") or q["reason"])
    for i, g in enumerate(groups):
        a = _cb_say(" ".join(g), style, seed + 10 * (i + 1))
        times += [(t + x, t + y) for x, y in align_words(a, g)]
        parts.append(a); t += len(a) / SR
        if i < len(groups) - 1:
            parts.append(np.zeros(int(0.55 * SR), np.float32)); t += 0.55
    TIMINGS["take"] = times
    return {"hook": _norm(hook), "answer": _norm(ans), "take": _norm(np.concatenate(parts))}


def prepare(q, voice):
    """Synthesise the three clips; returns {name: samples at 44.1 kHz}."""
    TIMINGS.clear()
    if voice.startswith("chatterbox:"):
        return _cb_prepare(q, voice.split(":", 1)[1])
    ln = lines(q)
    clips = {k: say(ln[k], voice) for k in ("hook", "answer")}
    if TAKE[0] == "explanation":
        clips["take"], TIMINGS["take"] = say_timed(q.get("explanation") or q["reason"], voice)
    else:
        clips["take"] = say(ln["take"], voice)
    return clips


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
