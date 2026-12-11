#!/usr/bin/env bash
# Full training run in ~/wakeword (WSL). Logs to train.log.
set -euo pipefail
cd ~/wakeword
source venv/bin/activate
SRC=${WAKEWORD_SRC:?set WAKEWORD_SRC to the repo wakeword/ folder as seen from WSL}
tr -d '\r' < "$SRC/hey_claudi.yml" > hey_claudi.yml
cp "$SRC/add_real_clips.py" "$SRC/evaluate.py" .
T=openwakeword/openwakeword/train.py

echo "== 1/4 generate synthetic clips"; python $T --training_config hey_claudi.yml --generate_clips
echo "== 2/4 add real recordings";      python add_real_clips.py
echo "== 3/4 augment + features";       python $T --training_config hey_claudi.yml --augment_clips
echo "== 4/4 train + export";           python $T --training_config hey_claudi.yml --train_model --convert_to_tflite
ls -la my_custom_model/
echo "== evaluate";                     python evaluate.py
echo "TRAIN DONE"
