"""Speaker verifier for the household speakers on top of hey_claudi.onnx, exported as JSON for the app.

Same features as openWakeWord's custom verifier (the 16 x 96 embedding window that is fed to the
wake word model when it fires), StandardScaler + logistic regression. Difference: besides the
speakers' own normal talking, the negatives also include "hey claudi" said by many synthetic
Piper voices, so the verifier learns "one of our speakers saying it" vs. "someone else saying it".

Run in ~/wakeword after training. Writes my_custom_model/hey_claudi_verifier.json.
"""
import os
import json, random
from pathlib import Path
import numpy as np, scipy.io.wavfile
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
import onnxruntime as ort
from openwakeword.utils import AudioFeatures

random.seed(0); np.random.seed(0)
MODEL = "my_custom_model/hey_claudi.onnx"
DATA = Path(os.environ["WAKEWORD_SRC"]) / "data"   # repo wakeword/ folder as seen from WSL, e.g. /mnt/c/.../wakeword
SPEAKERS = os.environ.get("WAKEWORD_SPEAKERS", "").split()   # e.g. "anna ben"
HOLDOUT = 10          # same split as add_real_clips.py: last 10 positive clips per speaker
WAKE_T = 0.1          # collect windows where the wake word model is at least this sure


def load(f):
    sr, a = scipy.io.wavfile.read(f)
    return a.astype(np.int16)


F = AudioFeatures(inference_framework="onnx")
S = ort.InferenceSession(MODEL, providers=["CPUExecutionProvider"])
INP = S.get_inputs()[0].name


def frame_windows(audio, shift=0):
    """(scores, windows): wake word score and flattened 16x96 embedding window for every 80 ms frame"""
    a = np.concatenate([np.zeros(16000 + shift, np.int16), audio, np.zeros(16000, np.int16)])
    a = np.pad(a, (0, (-len(a)) % 1280))            # front end needs a multiple of 1280 samples
    e = F.embed_clips(a[None, :], batch_size=1)[0]
    w = np.stack([e[i - 16:i] for i in range(16, len(e) + 1)]).astype(np.float32)
    s = np.array([S.run(None, {INP: x[None]})[0].reshape(-1)[0] for x in w])
    return s, w.reshape(len(w), -1)


def windows(audio, thresh, n_shifts=1):
    out = []
    for k in range(n_shifts):
        s, w = frame_windows(audio, shift=np.random.randint(0, 1280) if n_shifts > 1 else 0)
        out += list(w[s >= thresh])
    return out


def best_window(audio):
    s, w = frame_windows(audio)
    i = int(np.argmax(s))
    return s[i], w[i]

pos_train, pos_test, neg = [], {}, []
for sp in SPEAKERS:
    files = sorted((DATA / sp / "positive").glob("*.wav"))
    for f in files[:-HOLDOUT]:
        pos_train += windows(load(f), WAKE_T, n_shifts=3)
    pos_test[sp] = files[-HOLDOUT:]
    for f in sorted((DATA / sp / "negative").glob("*.wav")):
        neg += windows(load(f), 0.0)[::4]   # every 4th frame of normal talking

piper = sorted(Path("my_custom_model/hey_claudi/positive_test").glob("*.wav"))
piper = [p for p in piper if not p.name.startswith("real_")]
random.shuffle(piper)
piper_train, piper_test = piper[:400], piper[400:500]
for f in piper_train:
    neg += windows(load(f), WAKE_T)

X = np.array(pos_train + neg, dtype=np.float32)
y = np.array([1] * len(pos_train) + [0] * len(neg))
print(f"training windows: {len(pos_train)} positive, {len(neg)} negative")
scaler = StandardScaler().fit(X)
clf = LogisticRegression(max_iter=5000, C=0.01, class_weight="balanced").fit(scaler.transform(X), y)


def verify(feat):
    z = (feat - scaler.mean_) / scaler.scale_
    return 1 / (1 + np.exp(-(z @ clf.coef_[0] + clf.intercept_[0])))


print("== held-out test (wake score of best window, verifier score)")
res = {}
for sp, files in pos_test.items():
    res[sp] = [best_window(load(f)) for f in files]
others = [best_window(load(f)) for f in piper_test]
for t in (0.3, 0.5, 0.7):
    line = [f"verifier t={t}:"]
    for sp, r in res.items():
        line.append(f"{sp} accepted {np.mean([verify(f) >= t for _, f in r]):.0%}")
    line.append(f"other voices accepted {np.mean([verify(f) >= t for _, f in others]):.0%}")
    print("  ".join(line))

out = {
    "description": "Speaker verifier for hey_claudi (household speakers). Input: the flattened 16x96 openWakeWord "
                   "embedding window that was fed to hey_claudi.onnx at the frame where it fired (row-major, "
                   "1536 floats). score = sigmoid(dot((x - mean) / scale, coef) + intercept); accept if score >= threshold.",
    "input_frames": 16, "embedding_dim": 96,
    "mean": scaler.mean_.astype(float).round(6).tolist(),
    "scale": scaler.scale_.astype(float).round(6).tolist(),
    "coef": clf.coef_[0].astype(float).round(6).tolist(),
    "intercept": float(clf.intercept_[0]),
    "threshold": 0.5,
}
Path("my_custom_model/hey_claudi_verifier.json").write_text(json.dumps(out))
print("wrote my_custom_model/hey_claudi_verifier.json")
