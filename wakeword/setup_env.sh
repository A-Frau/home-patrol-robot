#!/usr/bin/env bash
# Part 1: openWakeWord training environment in WSL Ubuntu 22.04 (run as the normal user).
# System packages are installed beforehand as root (see docs in wakeword/README.md).
set -euo pipefail
W=~/wakeword
mkdir -p "$W" && cd "$W"

[ -d piper-sample-generator ] || git clone https://github.com/rhasspy/piper-sample-generator
( cd piper-sample-generator && git checkout -q v2.0.0 2>/dev/null || true )
mkdir -p piper-sample-generator/models
[ -s piper-sample-generator/models/en_US-libritts_r-medium.pt ] || wget -q -O piper-sample-generator/models/en_US-libritts_r-medium.pt \
  https://github.com/rhasspy/piper-sample-generator/releases/download/v2.0.0/en_US-libritts_r-medium.pt

[ -d openwakeword ] || git clone https://github.com/dscripka/openwakeword
[ -d venv ] || python3 -m venv venv
source venv/bin/activate
pip install -q --upgrade pip wheel setuptools
pip install -q torch==2.1.2 torchaudio==2.1.2 --index-url https://download.pytorch.org/whl/cu121
pip install -q -e ./openwakeword
pip install -q piper-phonemize webrtcvad mutagen==1.47.0 torchinfo==1.8.0 torchmetrics==1.2.0 \
  speechbrain==0.5.14 audiomentations==0.33.0 torch-audiomentations==0.11.0 acoustics==0.2.6 \
  tensorflow-cpu==2.8.1 tensorflow_probability==0.16.0 onnx_tf==1.10.0 pronouncing==0.2.0 \
  datasets==2.14.6 deep-phonemizer==0.0.19 onnx onnxruntime soundfile scipy tqdm pyyaml
# tensorflow 2.8 needs these older versions
pip install -q "numpy==1.23.5" "protobuf==3.20.3" "pyarrow==14.0.2" "setuptools<70" "onnx==1.13.1"

R=openwakeword/openwakeword/resources/models
mkdir -p "$R"
for f in embedding_model.onnx embedding_model.tflite melspectrogram.onnx melspectrogram.tflite; do
  [ -s "$R/$f" ] || wget -q -O "$R/$f" "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/$f"
done

python - <<'EOF'
import torch, openwakeword, tensorflow as tf
print("torch", torch.__version__, "cuda", torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else "")
print("tensorflow", tf.__version__)
EOF
echo "ENV OK"
