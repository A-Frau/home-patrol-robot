"""Which Piper spelling sounds closest to the real recordings? Compares openWakeWord embeddings.
Run in ~/wakeword (venv). Needs piper clips in data/piper_cmp/<spelling>/ ."""
import os
from pathlib import Path
import numpy as np, scipy.io.wavfile
from openwakeword.utils import AudioFeatures

DATA = Path(os.environ["WAKEWORD_SRC"]) / "data"   # repo wakeword/ folder as seen from WSL, e.g. /mnt/c/.../wakeword
SPEAKERS = os.environ.get("WAKEWORD_SPEAKERS", "").split()
F = AudioFeatures(inference_framework="onnx")
L = 32000  # 2 s


def emb(f):
    sr, a = scipy.io.wavfile.read(f)
    a = a.astype(np.int16)
    if a.ndim > 1:
        a = a[:, 0]
    # centre the loudest 2 s
    if len(a) > L:
        e = np.convolve(np.abs(a.astype(float)), np.ones(1600), "same")
        c = int(np.argmax(e)); s = max(0, min(len(a) - L, c - L // 2)); a = a[s:s + L]
    a = np.pad(a, (0, max(0, L - len(a))))
    x = F.embed_clips(a[None, :], batch_size=1)[0]  # frames x 96
    v = x.mean(0)
    return v / np.linalg.norm(v)


ref = {d.name: np.array([emb(f) for f in sorted(d.glob("*.wav"))]) for d in sorted((DATA / "piper_cmp").iterdir())}
cent = {k: v.mean(0) / np.linalg.norm(v.mean(0)) for k, v in ref.items()}
for sp in SPEAKERS:
    X = np.array([emb(f) for f in sorted((DATA / sp / "positive").glob("*.wav"))])
    sims = {k: float((X @ c).mean()) for k, c in cent.items()}
    votes = {k: 0 for k in cent}
    for x in X:
        votes[max(cent, key=lambda k: x @ cent[k])] += 1
    print(sp, "mean cosine:", {k: round(v, 4) for k, v in sims.items()}, "nearest votes:", votes)

# Bias check: speech that is NOT the wake word should not systematically favour one centroid
for sp in SPEAKERS:
    X = np.array([emb(f) for f in sorted((DATA / sp / "negative").glob("*.wav"))])
    votes = {k: 0 for k in cent}
    for x in X:
        votes[max(cent, key=lambda k: x @ cent[k])] += 1
    print(sp, "NEGATIVE (control) nearest votes:", votes)
# Cross-check: half of each Piper set as centroid, other half classified
half = {k: v[::2].mean(0) for k, v in ref.items()}
for k, v in ref.items():
    ok = sum(max(half, key=lambda j: x @ half[j]) == k for x in v[1::2])
    print("piper", k, "held-out correct:", ok, "/", len(v[1::2]))
