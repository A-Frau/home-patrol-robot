"""Patch openWakeWord's data.py so out-of-dictionary words in our phrases use hand-written
ARPAbet pronunciations instead of the DeepPhonemizer model (its download URL now returns 403,
and we don't want an unofficial pickle mirror). Run once in ~/wakeword."""
from pathlib import Path

p = Path("openwakeword/openwakeword/data.py")
s = p.read_text()
MARK = "# HEY_CLAUDI_MANUAL_PHONES"
if MARK in s:
    print("already patched"); raise SystemExit
manual = '''    {mark}
    MANUAL = {{"claudi": "K L AO1 D IY0", "clawdee": "K L AO1 D IY0", "claudie": "K L AO1 D IY0",
              "clawd": "K L AO1 D", "claud-dee": "K L AO1 D D IY1"}}
    input_text_phones = [[MANUAL[w.lower()]] if (p == [] and w.lower() in MANUAL) else p
                         for p, w in zip(input_text_phones, input_text.split())]
'''.format(mark=MARK)
anchor = "    # Download phonemizer model for OOV words, if needed\n"
assert anchor in s, "anchor not found"
s = s.replace(anchor, manual + anchor, 1)
p.write_text(s)
print("patched")
