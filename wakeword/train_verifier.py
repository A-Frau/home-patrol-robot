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

pos, pos_test, talk = {}, {}, []
for sp in SPEAKERS:
    files = sorted((DATA / sp / "positive").glob("*.wav"))
    pos[sp] = [w for f in files[:-HOLDOUT] for w in windows(load(f), WAKE_T, n_shifts=3)]
    pos_test[sp] = [best_window(load(f)) for f in files[-HOLDOUT:]]
    for f in sorted((DATA / sp / "negative").glob("*.wav")):
        talk += windows(load(f), 0.0)[::4]   # every 4th frame of normal talking

piper = sorted(Path("my_custom_model/hey_claudi/positive_test").glob("*.wav"))
piper = [p for p in piper if not p.name.startswith("real_")]
random.shuffle(piper)
piper_neg = [w for f in piper[:400] for w in windows(load(f), WAKE_T)]
others = [best_window(load(f)) for f in piper[400:500]]


def fit(p, n):
    X = np.array(p + n, dtype=np.float32)
    y = np.array([1] * len(p) + [0] * len(n))
    sc = StandardScaler().fit(X)
    lr = LogisticRegression(max_iter=5000, C=0.01, class_weight="balanced").fit(sc.transform(X), y)
    return sc, lr


def score(model, feat):
    sc, lr = model
    z = (feat - sc.mean_) / sc.scale_
    return 1 / (1 + np.exp(-(z @ lr.coef_[0] + lr.intercept_[0])))


def save(model, name, who):
    sc, lr = model
    out = {
        "description": f"Speaker verifier for hey_claudi ({who}). Input: the flattened 16x96 openWakeWord "
                       "embedding window that was fed to hey_claudi.onnx at the frame where it fired (row-major, "
                       "1536 floats). score = sigmoid(dot((x - mean) / scale, coef) + intercept); accept if score >= threshold.",
        "speaker": who, "input_frames": 16, "embedding_dim": 96,
        "mean": sc.mean_.astype(float).round(6).tolist(),
        "scale": sc.scale_.astype(float).round(6).tolist(),
        "coef": lr.coef_[0].astype(float).round(6).tolist(),
        "intercept": float(lr.intercept_[0]),
        "threshold": 0.5,
    }
    Path(f"my_custom_model/{name}").write_text(json.dumps(out))
    print("wrote", name)


models = {"all": fit([w for sp in SPEAKERS for w in pos[sp]], talk + piper_neg)}
for sp in SPEAKERS:   # one per person: the other speakers' wake words count as negatives
    models[sp] = fit(pos[sp], [w for o in SPEAKERS if o != sp for w in pos[o]] + talk + piper_neg)

print("== held-out test at verifier threshold 0.5 (share accepted)")
print(f"{'verifier':10}" + "".join(f"{sp:>10}" for sp in SPEAKERS) + f"{'others':>10}")
for name, m in models.items():
    row = [np.mean([score(m, f) >= 0.5 for _, f in pos_test[sp]]) for sp in SPEAKERS]
    row.append(np.mean([score(m, f) >= 0.5 for _, f in others]))
    print(f"{name:10}" + "".join(f"{v:>10.0%}" for v in row))

save(models["all"], "hey_claudi_verifier.json", "any household speaker")
for sp in SPEAKERS:
    save(models[sp], f"hey_claudi_verifier_{sp}.json", sp)