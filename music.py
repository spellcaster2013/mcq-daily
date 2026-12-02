"""Generated music bed for MCQ reels (no samples, no licensing): synth pad, bass, arp and drums,
arranged around the reel's timeline (intro, countdown build, 50:50 hold, answer drop, groove)."""
import math
import wave
import numpy as np
from scipy.signal import butter, lfilter

SR = 44100
BPM = 120
BEAT = 60 / BPM            # 0.5 s, so countdown ticks (1 s) fall on every 2nd beat
BAR = 4 * BEAT


def hz(note):              # "A3" -> Hz
    names = {"C": -9, "C#": -8, "D": -7, "D#": -6, "E": -5, "F": -4, "F#": -3, "G": -2, "G#": -1, "A": 0, "A#": 1, "B": 2}
    n, o = note[:-1], int(note[-1])
    return 440.0 * 2 ** ((names[n] + 12 * (o - 4)) / 12)


MINOR = [  # A minor: Am  F  C  G   (pad voicing, bass root)
    (["A3", "C4", "E4"], "A1"), (["A3", "C4", "F4"], "F1"), (["G3", "C4", "E4"], "C2"), (["G3", "B3", "D4"], "G1")]
MAJOR = [  # C major groove: C  G  Am  F
    (["G3", "C4", "E4"], "C2"), (["G3", "B3", "D4"], "G1"), (["A3", "C4", "E4"], "A1"), (["A3", "C4", "F4"], "F1")]


class Mix:
    def __init__(self, total):
        self.buf = np.zeros(int(SR * total) + SR)

    def add(self, t, sig, vol=1.0):
        s = int(t * SR)
        if s >= len(self.buf) or s + len(sig) <= 0:
            return
        if s < 0:
            sig, s = sig[-s:], 0
        e = min(len(self.buf), s + len(sig))
        self.buf[s:e] += vol * sig[: e - s]


def tvec(dur):
    return np.arange(int(dur * SR)) / SR


def env_ad(dur, a=0.005, tau=0.2):
    t = tvec(dur)
    return np.minimum(1, t / a) * np.exp(-t / tau)


def saw(f, dur, harm=8, detune=0.0):
    t = tvec(dur)
    out = np.zeros_like(t)
    for k in range(1, harm + 1):
        out += np.sin(2 * np.pi * f * k * (1 + detune) * t) / (k ** 1.35)
    return out


def lowpass(x, fc, order=2):
    b, a = butter(order, min(0.99, fc / (SR / 2)))
    return lfilter(b, a, x)


def highpass(x, fc, order=2):
    b, a = butter(order, fc / (SR / 2), btype="high")
    return lfilter(b, a, x)


RNG = np.random.default_rng(22)


def noise(dur):
    return RNG.uniform(-1, 1, int(dur * SR))


# ---- instruments ----
def kick(vol=1.0):
    t = tvec(0.35)
    f = 45 + 85 * np.exp(-t / 0.04)
    ph = 2 * np.pi * np.cumsum(f) / SR
    return vol * np.sin(ph) * np.exp(-t / 0.12) * np.minimum(1, t / 0.002)


def snare(vol=1.0):
    n = highpass(noise(0.2), 1500) * env_ad(0.2, 0.001, 0.06)
    t = tvec(0.2)
    body = np.sin(2 * np.pi * 190 * t) * env_ad(0.2, 0.001, 0.04)
    return vol * (0.7 * n + 0.5 * body)


def hat(vol=1.0, open_=False):
    d = 0.25 if open_ else 0.05
    return vol * highpass(noise(d), 7000) * env_ad(d, 0.001, 0.08 if open_ else 0.018)


def crash(vol=1.0):
    return vol * highpass(noise(2.2), 4000) * env_ad(2.2, 0.002, 0.6)


def pad(notes, dur, bright=1200, vol=1.0):
    sig = sum(saw(hz(n), dur, 6, 0.0) + saw(hz(n), dur, 6, 0.004) for n in notes) / (2 * len(notes))
    sig = lowpass(sig, bright)
    t = tvec(dur)
    fade = np.minimum(1, t / 0.25) * np.minimum(1, (dur - t) / 0.25)
    return vol * sig * fade


def bass(note, dur, vol=1.0):
    f = hz(note)
    sig = lowpass(saw(f, dur, 6), 400) + 0.5 * np.sin(2 * np.pi * f * tvec(dur))
    return vol * sig * env_ad(dur, 0.004, dur * 0.9)


def pluck(note, vol=1.0, tau=0.18):
    f = hz(note)
    t = tvec(0.6)
    sig = np.sin(2 * np.pi * f * t) + 0.35 * np.sin(4 * np.pi * f * t) + 0.12 * np.sin(6 * np.pi * f * t)
    return vol * sig * env_ad(0.6, 0.002, tau)


def riser(dur, vol=1.0):
    t = tvec(dur)
    p = t / dur
    f = 300 + 1500 * p ** 2
    tone = np.sin(2 * np.pi * np.cumsum(f) / SR)
    n = lowpass(noise(dur), 6000) * p
    return vol * (0.5 * tone + 0.6 * n) * p ** 2


def chime(vol=1.0):
    out = np.zeros(int(1.4 * SR))
    for j, f in enumerate((1046.5, 1318.5, 1568.0, 2093.0)):
        t = tvec(1.4 - 0.06 * j)
        s = (np.sin(2 * np.pi * f * t) + 0.25 * np.sin(4 * np.pi * f * t)) * env_ad(1.4 - 0.06 * j, 0.003, 0.45)
        o = int(0.06 * j * SR)
        e = min(len(out), o + len(s))
        out[o:e] += s[: e - o]
    return vol * out


def thunk(vol=1.0):
    t = tvec(0.3)
    f = 260 - 140 * np.minimum(1, t / 0.06)
    return vol * np.sin(2 * np.pi * np.cumsum(f) / SR) * env_ad(0.3, 0.002, 0.07)


def whoosh(vol=1.0):
    d = 0.45
    p = tvec(d) / d
    return vol * lowpass(noise(d), 2500) * np.sin(np.pi * p) ** 2


# ---- arrangement ----
def arrange(tl, n_opts=4):
    total = tl["total"]
    m = Mix(total)
    t0, t1 = tl["timer"], tl["rev"]            # countdown
    hold_end = tl["rev"] + tl["correct"]       # answer moment
    # intro: soft pad + light riser
    m.add(0, pad(MINOR[0][0], t0 + 0.2, 900), 0.22)
    m.add(0, kick(0.6), 1)
    for i in range(n_opts):                    # option entry plucks
        m.add(tl["opts"] + 0.2 * i, pluck(["E5", "G5", "A5", "C6"][i], 0.18))

    # countdown: chords per bar, build intensity over time
    bar_i, t = 0, t0
    while t < t1 - 1e-6:
        dur = min(BAR, t1 - t)
        chord, root = MINOR[bar_i % 4]
        prog_ = (t - t0) / max(1, t1 - t0)                 # 0 -> 1 across the countdown
        m.add(t, pad(chord, dur + 0.15, 900 + 1600 * prog_), 0.20)
        for b in range(int(round(dur / BEAT))):
            bt = t + b * BEAT
            m.add(bt, kick(0.75 if prog_ > 0.15 else 0.5))
            m.add(bt, bass(root, BEAT * 0.9), 0.22)
            m.add(bt + BEAT / 2, bass(root, BEAT * 0.45), 0.14)
            if prog_ > 0.1:
                m.add(bt + BEAT / 2, hat(0.18))
            if prog_ > 0.45 and b % 2 == 1:
                m.add(bt, snare(0.32))
        if prog_ > 0.3:                                  # arpeggio enters and brightens
            arp = [chord[0][:-1] + "4", chord[1][:-1] + "5", chord[2][:-1] + "5", chord[1][:-1] + "5"]
            for k in range(int(round(dur / (BEAT / 2)))):
                m.add(t + k * BEAT / 2, pluck(arp[k % 4], 0.10 + 0.08 * prog_, 0.12))
        t += BAR; bar_i += 1
    # countdown clock: soft ticks, louder last 5 s
    for k in range(int(round(t1 - t0))):
        left = (t1 - t0) - k
        m.add(t0 + k, pluck("E6" if left > 3 else "A6", 0.06 if left > 5 else 0.14, 0.03))
    # last 2 s: snare roll + riser into the end of the timer
    roll_t = t1 - 2.0
    for k in range(16):
        m.add(roll_t + k * 0.125, snare(0.12 + 0.25 * k / 16))
    m.add(t1 - 2.0, riser(2.0), 0.35)

    # 50:50 hold: drums out, tense sustained pad + heartbeat kick, thunks on eliminations
    hold = hold_end - t1
    m.add(t1, pad(["A3", "E4", "A4"], hold + 0.1, 700), 0.22)
    m.add(t1, pluck("E5", 0.0), 1)
    hb = t1
    while hb < hold_end - 0.15:
        m.add(hb, kick(0.45)); m.add(hb + 0.16, kick(0.28))
        hb += 0.5
    for e in tl["elim"].values():
        m.add(tl["rev"] + e, thunk(0.5))
    m.add(hold_end - 0.6, riser(0.6), 0.25)

    # answer: crash + chime + major chord, then a light groove to the end
    m.add(hold_end, crash(0.35)); m.add(hold_end, chime(0.32)); m.add(hold_end, kick(0.9))
    m.add(hold_end, pad(MAJOR[0][0], 1.2, 2500), 0.28)
    t, bar_i = hold_end + BEAT * 2, 0
    while t < total - 0.05:
        dur = min(BAR, total - t)
        chord, root = MAJOR[bar_i % 4]
        m.add(t, pad(chord, dur + 0.15, 1800), 0.15)
        for b in range(int(round(dur / BEAT))):
            bt = t + b * BEAT
            m.add(bt, kick(0.55)); m.add(bt + BEAT / 2, hat(0.14))
            m.add(bt, bass(root, BEAT * 0.9), 0.18)
            if b % 2 == 1:
                m.add(bt, snare(0.18))
        arp = [chord[0][:-1] + "5", chord[1][:-1] + "5", chord[2][:-1] + "5", chord[0][:-1] + "6"]
        for k in range(int(round(dur / (BEAT / 2)))):
            m.add(t + k * BEAT / 2, pluck(arp[k % 4], 0.08, 0.15))
        t += BAR; bar_i += 1
    m.add(tl["pearl"], whoosh(0.35))

    out = m.buf[: int(total * SR)]
    n = len(out)
    fade = np.ones(n); f = int(0.25 * SR); fade[-f:] = np.linspace(1, 0, f)   # clean loop point
    out = out * fade
    out = np.tanh(1.3 * out / (np.max(np.abs(out)) + 1e-9)) / np.tanh(1.3) * 0.9
    return out


def write(path, tl):
    out = arrange(tl)
    with wave.open(str(path), "w") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((out * 32000).astype(np.int16).tobytes())
