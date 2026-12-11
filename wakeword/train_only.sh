#!/usr/bin/env bash
# Re-run only the training/export step (features from --augment_clips are reused), then evaluate.
set -euo pipefail
cd ~/wakeword
source venv/bin/activate
SRC=${WAKEWORD_SRC:?set WAKEWORD_SRC to the repo wakeword/ folder as seen from WSL}
tr -d '\r' < "$SRC/hey_claudi.yml" > hey_claudi.yml
cp "$SRC/evaluate.py" .
python openwakeword/openwakeword/train.py --training_config hey_claudi.yml --train_model --convert_to_tflite
ls -la my_custom_model/
python evaluate.py
echo "TRAIN DONE"
