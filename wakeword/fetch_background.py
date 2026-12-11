"""Download background noise for openWakeWord training without the `datasets` library
(the old datasets 2.14 pinned for TensorFlow 2.8 can't read the current parquet metadata).

AudioSet: four balanced-train parquet shards -> audioset_16k/*.wav
(FMA skipped, see below)
Run inside ~/wakeword with the venv active.
"""
import io, os, subprocess, sys, urllib.request
import numpy as np, pyarrow.parquet as pq, scipy.io.wavfile, soundfile as sf

HF = "https://huggingface.co"


def api_files(repo, path):
    import json
    with urllib.request.urlopen(f"{HF}/api/datasets/{repo}/tree/main/{path}") as r:
        return [x["path"] for x in json.load(r) if x["type"] == "file" and x["path"].endswith(".parquet")]


def fetch(repo, path, dest):
    if not os.path.exists(dest) or os.path.getsize(dest) == 0:
        subprocess.run(["wget", "-q", "-c", "-O", dest, f"{HF}/datasets/{repo}/resolve/main/{path}"], check=True)
    return dest


def to16k(raw):
    try:
        a, sr = sf.read(io.BytesIO(raw), dtype="float32", always_2d=True)
        a = a.mean(axis=1)
        if sr != 16000:
            import scipy.signal
            a = scipy.signal.resample_poly(a, 16000, sr)
        return a
    except Exception:
        p = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", "pipe:0", "-ac", "1", "-ar", "16000", "-f", "s16le", "pipe:1"],
                           input=raw, capture_output=True)
        return np.frombuffer(p.stdout, dtype=np.int16).astype(np.float32) / 32768


def dump(parquet, outdir, name, limit=None):
    os.makedirs(outdir, exist_ok=True)
    if len(os.listdir(outdir)) > 10:
        print("skip", name); return
    t = pq.ParquetFile(parquet)
    col = next(f.name for f in t.schema_arrow if f.name == "audio" or "audio" in f.name)
    n = 0
    for batch in t.iter_batches(columns=[col], batch_size=64):
        for item in batch.column(0).to_pylist():
            raw = item["bytes"] if isinstance(item, dict) else item
            if not raw:
                continue
            a = to16k(raw)
            if len(a) < 16000:
                continue
            scipy.io.wavfile.write(f"{outdir}/{name}_{n:05d}.wav", 16000, (np.clip(a, -1, 1) * 32767).astype(np.int16))
            n += 1
            if limit and n >= limit:
                print("done", name, n); return
    print("done", name, n)


if __name__ == "__main__":
    os.makedirs("downloads", exist_ok=True)
    # Four balanced shards (500 clips of 10 s each, ~5.5 h; AudioSet also contains music and TV-like sound).
    # FMA is skipped: rudraml/fma is a script-based dataset that the pinned datasets version cannot load.
    for shard in ("08", "09", "10", "11"):
        p = fetch("agkphysics/AudioSet", f"data/bal_train/{shard}.parquet", f"downloads/audioset_{shard}.parquet")
        dump(p, f"audioset_16k/{shard}", f"audioset{shard}")
    sys.exit(0)
