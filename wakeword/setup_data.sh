#!/usr/bin/env bash
# Part 2: training data for openWakeWord (about 25 GB), into ~/wakeword. Safe to re-run.
set -euo pipefail
W=~/wakeword
cd "$W"
HF=https://huggingface.co/datasets

# Precomputed negative features (~17 GB) and false-positive validation set
for f in openwakeword_features_ACAV100M_2000_hrs_16bit.npy validation_set_features.npy; do
  wget -q -c -O "$f" "$HF/davidscripka/openwakeword_features/resolve/main/$f"
  echo "done $f"
done

source venv/bin/activate
python - <<'EOF'
import os, numpy as np, scipy.io.wavfile, datasets
from tqdm import tqdm
HF = "https://huggingface.co/datasets"

def dump(name, ds, outdir, limit=None):
    os.makedirs(outdir, exist_ok=True)
    if len(os.listdir(outdir)) > 10:
        print("skip", name, flush=True); return
    ds = ds.cast_column("audio", datasets.Audio(sampling_rate=16000, mono=True))
    n = 0
    for row in tqdm(ds, desc=name, total=limit, mininterval=30):
        if limit and n >= limit: break
        a = np.asarray(row["audio"]["array"], dtype=np.float32)
        if a.ndim > 1: a = a.mean(axis=0)
        scipy.io.wavfile.write(os.path.join(outdir, f"{name}_{n:05d}.wav"), 16000,
                               (np.clip(a, -1, 1) * 32767).astype(np.int16))
        n += 1
    print("done", name, n, flush=True)

# Room impulse responses
rir = datasets.load_dataset("davidscripka/MIT_environmental_impulse_responses", split="train", streaming=True)
dump("rir", rir, "mit_rirs")

# AudioSet background sounds: one balanced-train parquet shard (~700 MB, ~2000 clips)
aset = datasets.load_dataset("parquet", data_files=f"{HF}/agkphysics/AudioSet/resolve/main/data/bal_train/09.parquet",
                             split="train", streaming=True)
dump("audioset", aset, "audioset_16k")

# Free music archive, ~3 h of music
fma = datasets.load_dataset("rudraml/fma", name="small", split="train", streaming=True)
dump("fma", fma, "fma", limit=120 * 3)
EOF
rm -rf audioset
echo "DATA OK"
du -sh "$W"
