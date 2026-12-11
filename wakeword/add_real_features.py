"""Give the real recordings more weight without recomputing all features.

Augments only the real training clips (REPEAT x, each copy with different random noise/echo/gain)
and appends their features to the existing positive/negative training feature files.
Run in ~/wakeword (venv). Keeps a backup of the original feature files (*.orig.npy) the first time.
"""
import os
import shutil
from pathlib import Path
import numpy as np, scipy.io.wavfile, torch, yaml
from openwakeword.data import augment_clips
from openwakeword.utils import compute_features_from_generator, AudioFeatures

REPEAT_POS, REPEAT_NEG = 150, 30
DATA = Path(os.environ["WAKEWORD_SRC"]) / "data"   # repo wakeword/ folder as seen from WSL, e.g. /mnt/c/.../wakeword
D = Path("my_custom_model/hey_claudi")
cfg = yaml.safe_load(open("hey_claudi.yml"))
bg = [str(p) for d in cfg["background_paths"] for p in Path(d).glob("*.wav")]
rir = [str(p) for d in cfg["rir_paths"] for p in Path(d).glob("*.wav")]

frames = np.load(D / "positive_features_test.npy", mmap_mode="r").shape[1]
F = AudioFeatures(inference_framework="onnx")
total_length = next(L for L in range(24000, 64001, 1000)
                    if F.embed_clips(np.zeros((1, L), np.int16)).shape[1] == frames)
print("frames", frames, "-> total_length", total_length)

pos, neg = [], []
for sp in [d.name for d in DATA.iterdir() if (d / "positive").is_dir() and (d / "negative").is_dir()]:
    files = sorted((DATA / sp / "positive").glob("*.wav"))[:-10]       # last 10 stay held out
    pos += [str(f) for f in files]
    neg += [str(f) for f in sorted((DATA / sp / "negative").glob("*.wav"))]
print(len(pos), "real positives x", REPEAT_POS, "|", len(neg), "real negatives x", REPEAT_NEG)

dev = "gpu" if torch.cuda.is_available() else "cpu"
for name, clips, rep in (("positive", pos, REPEAT_POS), ("negative", neg, REPEAT_NEG)):
    clips = clips * rep
    gen = augment_clips(clips, total_length=total_length, batch_size=16, background_clip_paths=bg, RIR_paths=rir)
    out = D / f"real_{name}_features.npy"
    compute_features_from_generator(gen, n_total=len(clips), clip_duration=total_length,
                                    output_file=str(out), device=dev, ncpu=1)
    base = D / f"{name}_features_train.npy"
    orig = D / f"{name}_features_train.orig.npy"
    if not orig.exists():
        shutil.copy(base, orig)
    a, b = np.load(orig), np.load(out)
    b = b[~np.all(b == 0, axis=(1, 2))]          # drop unfilled rows, if any
    np.save(base, np.concatenate([a, b.astype(a.dtype)]))
    print(name, "train features:", a.shape, "+", b.shape)
