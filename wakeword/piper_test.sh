#!/usr/bin/env bash
# Generate a few Piper clips per spelling so we can hear how "Hey Claudi" is pronounced.
set -euo pipefail
cd ~/wakeword
source venv/bin/activate
OUT=${WAKEWORD_SRC:?set WAKEWORD_SRC}/data/piper_test
mkdir -p "$OUT"
for p in "hey claudi" "hey clawdee" "hey claudie" "hey clowdee"; do
  d="$OUT/${p// /_}"
  python piper-sample-generator/generate_samples.py "$p" \
    --model piper-sample-generator/models/en_US-libritts_r-medium.pt \
    --max-samples 4 --batch-size 4 --output-dir "$d"
done
ls -R "$OUT" | head -40
