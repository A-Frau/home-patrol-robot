"""Mix the real recordings into the openWakeWord training folders.

Run in ~/wakeword (WSL) after `train.py --generate_clips` and before `--augment_clips`.
- Holds out the last HOLDOUT positive clips per speaker for our own test (data/holdout/<speaker>).
- Copies the other positives REPEAT_POS times into positive_train (each copy gets a different
  random augmentation later, so they are not identical) and some into positive_test.
- Copies each speaker's normal-talking clips REPEAT_NEG times into negative_train.
"""
import os
import shutil, sys
from pathlib import Path

DATA = Path(os.environ["WAKEWORD_SRC"]) / "data"   # repo wakeword/ folder as seen from WSL, e.g. /mnt/c/.../wakeword
MODEL = Path("my_custom_model/hey_claudi")
HOLDOUT = 10
REPEAT_POS = 20
REPEAT_NEG = 10

speakers = [d.name for d in DATA.iterdir() if (d / "positive").is_dir()]
if not speakers:
    sys.exit("no recordings found")
hold = Path("holdout")
for sp in speakers:
    pos = sorted((DATA / sp / "positive").glob("*.wav"))
    neg = sorted((DATA / sp / "negative").glob("*.wav")) if (DATA / sp / "negative").is_dir() else []
    test, train = pos[-HOLDOUT:], pos[:-HOLDOUT]
    (hold / sp).mkdir(parents=True, exist_ok=True)
    for f in test:
        shutil.copy(f, hold / sp / f.name)
    for r in range(REPEAT_POS):
        for f in train:
            shutil.copy(f, MODEL / "positive_train" / f"real_{r:02d}_{f.name}")
    for f in train[::3]:
        shutil.copy(f, MODEL / "positive_test" / f"real_{f.name}")
    for r in range(REPEAT_NEG):
        for f in neg:
            shutil.copy(f, MODEL / "negative_train" / f"real_{r:02d}_{f.name}")
    print(f"{sp}: {len(train)} train x{REPEAT_POS}, {len(test)} held out, {len(neg)} negatives x{REPEAT_NEG}")
