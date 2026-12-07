"""Score each lab/out/<folder>/*.wav set with an accent classifier (SpeechBrain ECAPA trained on
CommonAccent, 16 English accents) and write lab/out/accent_report.json.

python lab/accent_check.py FOLDER [FOLDER ...]
"""
import json
import sys
from pathlib import Path

import torch

try:
    from speechbrain.inference.classifiers import EncoderClassifier
except ImportError:
    from speechbrain.pretrained import EncoderClassifier

OUT = Path(__file__).parent / "out"
clf = EncoderClassifier.from_hparams(source="Jzuluaga/accent-id-commonaccent_ecapa", savedir="/tmp/accent-id")
enc = clf.hparams.label_encoder
labels = [enc.ind2lab[i] for i in range(len(enc.ind2lab))]
report = {}
for name in sys.argv[1:]:
    files = sorted((OUT / name).glob("l*.wav"))
    if not files:
        continue
    total = torch.zeros(len(labels))
    per = {}
    for f in files:
        lp = clf.classify_file(str(f))[0].squeeze().float()
        p = lp.exp() if lp.max() <= 0 else lp
        p = p / p.sum()
        total += p
        per[f.stem] = labels[int(p.argmax())]
    total /= len(files)
    top = sorted(zip(labels, total.tolist()), key=lambda x: -x[1])[:4]
    report[name] = {"top": [(k, round(v, 3)) for k, v in top], "per_line": per}
    print(name, report[name], flush=True)
(OUT / "accent_report.json").write_text(json.dumps(report, indent=1))
