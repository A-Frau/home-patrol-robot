"""Evaluate hey_claudi.onnx on held-out real clips, synthetic clips and speech/noise that must not wake it.
Uses the openWakeWord front end (AudioFeatures) + onnxruntime directly, the same way an app would.
Run in ~/wakeword after training:  python evaluate.py [model.onnx]"""
import os
import sys
from pathlib import Path
import numpy as np, scipy.io.wavfile, onnxruntime as ort
from openwakeword.utils import AudioFeatures

MODEL = sys.argv[1] if len(sys.argv) > 1 else "my_custom_model/hey_claudi.onnx"
DATA = Path(os.environ["WAKEWORD_SRC"]) / "data"   # repo wakeword/ folder as seen from WSL, e.g. /mnt/c/.../wakeword
THRESH = [0.1, 0.2, 0.3, 0.5, 0.7]
F = AudioFeatures(inference_framework="onnx")
S = ort.InferenceSession(MODEL, providers=["CPUExecutionProvider"])
INP = S.get_inputs()[0].name


def load(f):
    sr, a = scipy.io.wavfile.read(f)
    assert sr == 16000, f
    return a.astype(np.int16)


def scores(audio):
    """wake word score for every 80 ms frame (window of the last 16 embeddings)"""
    a = np.concatenate([np.zeros(16000, np.int16), audio, np.zeros(16000, np.int16)])
    e = F.embed_clips(a[None, :], batch_size=1)[0]          # frames x 96
    if len(e) < 16:
        return np.zeros(1)
    w = np.stack([e[i - 16:i] for i in range(16, len(e) + 1)]).astype(np.float32)
    return np.array([S.run(None, {INP: x[None]})[0].reshape(-1)[0] for x in w])  # model has batch size 1


def activations(s, t):
    n, last = 0, -999
    for i, v in enumerate(s):
        if v >= t and i - last > 12:
            n, last = n + 1, i
    return n


def recall(files, label):
    mx = np.array([scores(load(f)).max() for f in files])
    print(f"{label:22} n={len(mx):4} " + "  ".join(f"t{t}: {np.mean(mx >= t):4.0%}" for t in THRESH))
    return mx


def false_wakes(audio, label):
    s = scores(audio)
    hrs = len(audio) / 16000 / 3600
    print(f"{label:22} {hrs*60:6.1f} min " + "  ".join(f"t{t}: {activations(s, t)} ({activations(s, t)/hrs:.1f}/h)" for t in THRESH))


if __name__ == "__main__":
    print("== Recall (share of clips that wake it)")
    for sp in sorted(Path("holdout").iterdir()):
        recall(sorted(sp.glob("*.wav")), f"held-out {sp.name}")
    syn = sorted(p for p in Path("my_custom_model/hey_claudi/positive_test").glob("*.wav") if not p.name.startswith("real_"))[:300]
    recall(syn, "synthetic voices")

    print("== False wakes")
    for sp in sorted(p for p in DATA.iterdir() if (p / "negative").is_dir()):
        a = np.concatenate([load(f) for f in sorted((sp / "negative").glob("*.wav"))])
        false_wakes(a, f"{sp.name} talking*")
    # AudioSet shard 11 as unseen-ish background (it was also used for augmentation, so optimistic)
    bg = sorted(Path("audioset_16k/11").glob("*.wav"))[:200]
    if bg:
        false_wakes(np.concatenate([load(f) for f in bg]), "AudioSet noise*")
    neg = sorted(Path("my_custom_model/hey_claudi/negative_test").glob("*.wav"))[:400]
    if neg:
        mx = np.array([scores(load(f)).max() for f in neg])
        print(f"{'similar phrases':22} n={len(mx):4} woke: " + "  ".join(f"t{t}: {np.mean(mx >= t):4.0%}" for t in THRESH))
    print("* also seen in training, so these numbers are optimistic")
