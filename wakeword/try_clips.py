"""Score recorded test clips with the wake word model and the speaker verifier, like the app will.

Record on Windows first, e.g.:
    python wakeword/record_clips.py --mic "PRO X" --speaker test --count 5 --auto --out wakeword/data/try/anna
Then in WSL (~/wakeword, venv active):
    WAKEWORD_SRC=/mnt/c/.../wakeword python try_clips.py
Every sub-folder of data/try/ is one person; each clip gets a wake score, a verifier score and a verdict.
"""
import json
import os
from pathlib import Path
import numpy as np, scipy.io.wavfile, onnxruntime as ort
from openwakeword.utils import AudioFeatures

TRY = Path(os.environ["WAKEWORD_SRC"]) / "data" / "try"
MODEL = "my_custom_model/hey_claudi.onnx"
V = json.loads(Path("my_custom_model/hey_claudi_verifier.json").read_text())
WAKE_T, VER_T = 0.5, V["threshold"]
F = AudioFeatures(inference_framework="onnx")
S = ort.InferenceSession(MODEL, providers=["CPUExecutionProvider"])
INP = S.get_inputs()[0].name
mean, scale, coef = (np.array(V[k], dtype=np.float32) for k in ("mean", "scale", "coef"))


def best(audio):
    a = np.concatenate([np.zeros(16000, np.int16), audio, np.zeros(16000, np.int16)])
    a = np.pad(a, (0, (-len(a)) % 1280))
    e = F.embed_clips(a[None, :], batch_size=1)[0]
    w = np.stack([e[i - 16:i] for i in range(16, len(e) + 1)]).astype(np.float32)
    s = np.array([S.run(None, {INP: x[None]})[0].reshape(-1)[0] for x in w])
    i = int(np.argmax(s))
    z = (w[i].reshape(-1) - mean) / scale
    return float(s[i]), float(1 / (1 + np.exp(-(z @ coef + V["intercept"]))))


for person in sorted(p for p in TRY.iterdir() if p.is_dir()):
    print(f"== {person.name}")
    ok = 0
    files = sorted(person.glob("*.wav"))
    for f in files:
        sr, a = scipy.io.wavfile.read(f)
        wake, ver = best(a.astype(np.int16))
        if wake < WAKE_T:
            verdict = "no wake (model did not hear 'Hey Claudi')"
        elif ver < VER_T:
            verdict = "heard it, but voice REJECTED"
        else:
            verdict, ok = "WAKES (voice accepted)", ok + 1
        print(f"  {f.name[-12:]}  wake {wake:.2f}  voice {ver:.2f}  -> {verdict}")
    print(f"  {ok}/{len(files)} would wake the app")
