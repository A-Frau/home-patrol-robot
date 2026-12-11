"""Record wake word clips for "Hey Claudi" on Windows.

Uses ffmpeg (DirectShow) only, no extra Python packages. Clips are 16 kHz mono
16-bit WAV, the format openWakeWord expects.

Examples (run from the repo folder):
    python wakeword/record_clips.py --list
    python wakeword/record_clips.py --mic "Mikrofon (Brio 105)" --speaker anna --count 60
    python wakeword/record_clips.py --mic "Mikrofon (Brio 105)" --speaker anna --negative 120
    python wakeword/record_clips.py --mic "Mikrofon (Brio 105)" --background 180

Folders (under wakeword/data, git-ignored):
    <speaker>/positive   "Hey Claudi" clips (wake word model + custom verifier)
    <speaker>/negative   the same person talking normally, not saying the phrase
                         (the custom verifier needs this), cut into 3 s clips
    background           TV, music, other people; one long file for false-wake tests'
"""
import argparse
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

PHRASE = "Hey Claudi"
ROOT = Path(__file__).resolve().parent
BEEP = True
READ_TEXT = """\
Read this aloud at a normal pace. If you finish early, start again or just chat.

Hey, good morning. The sky looked cloudy today, so I took the bus instead of the bike.
My friend Claudia called while I was waiting. She asked if I had seen the new robot.
I said yes, it drives around the flat and takes photos of the windows.
Later I asked Claude to help me with the code, and it found a small bug in the motor driver.
Hey, can you pass me the clay? I want to fix the little crack in the flower pot.
The cloud server at home runs Proxmox, and the robot talks to it over WiFi.
Okay, let me think. We need milk, bread, eggs, coffee and some apples for the weekend.
Hey buddy, are you hungry? Dinner is almost ready, just five more minutes.
Clouds are moving in from the west, so it might rain this evening.
I clicked the button, but nothing happened, so I restarted the app and it worked.

Guten Morgen. Heute ist es bewoelkt, und am Nachmittag soll es regnen.
Kannst du bitte das Fenster in der Kueche zumachen? Es zieht ein bisschen.
Claudia kommt am Samstag zum Abendessen, wir kochen zusammen Pad Thai.
Hey, hast du meine Schluessel gesehen? Ich glaube, sie liegen auf dem Tisch.
Der Roboter faehrt durch die Wohnung und schaut, ob alle Fenster zu sind.
"""

TIPS = [
    "normal voice",
    "a bit quieter",
    "a bit louder",
    "faster",
    "slower",
    "from further away (2 to 3 m)",
    "turned away from the mic",
    "as a question",
    "tired / bored",
    "cheerful",
]


def list_mics():
    out = subprocess.run(
        ["ffmpeg", "-hide_banner", "-list_devices", "true", "-f", "dshow", "-i", "dummy"],
        capture_output=True, text=True, errors="replace",
    ).stderr
    return re.findall(r'"([^"]+)" \(audio\)', out)


def record(mic, seconds, path):
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "dshow", "-i", f"audio={mic}",
        "-t", str(seconds), "-ac", "1", "-ar", "16000", "-sample_fmt", "s16",
        str(path),
    ]
    result = subprocess.run(cmd)
    if result.returncode != 0:
        sys.exit(f"ffmpeg failed (exit {result.returncode}). Check the mic name with --list.")


def level(path):
    """Return (seconds, peak dBFS, RMS dBFS) of a 16-bit WAV."""
    import array, math, wave
    with wave.open(str(path), "rb") as w:
        n = w.getnframes()
        a = array.array("h", w.readframes(n))
        rate = w.getframerate()
    if not a:
        return 0.0, -120.0, -120.0
    peak = max(abs(x) for x in a)
    rms = math.sqrt(sum(x * x for x in a) / len(a))
    db = lambda v: 20 * math.log10(v / 32768) if v > 0 else -120.0
    return n / rate, db(peak), db(rms)


def verdict(peak, rms):
    if rms < -60:
        return "SILENT? check the mic"
    if rms < -45:
        return "too quiet"
    if peak > -0.5:
        return "clipped (too loud)"
    return "ok"


def report(path):
    dur, peak, rms = level(path)
    v = verdict(peak, rms)
    print(f"    {path.name}: {dur:.1f} s, peak {peak:.1f} dBFS, RMS {rms:.1f} dBFS -> {v}")
    return v


def play(path):
    import winsound
    winsound.PlaySound(str(path), winsound.SND_FILENAME)


def check_all(folder):
    files = sorted(folder.rglob("*.wav"))
    if not files:
        print(f"No clips in {folder}")
        return
    groups = {}
    for f in files:
        groups.setdefault(f.parent, []).append(f)
    for d, fs in groups.items():
        bad = []
        for f in fs:
            dur, peak, rms = level(f)
            v = verdict(peak, rms)
            if v != "ok":
                bad.append(f"{f.name} ({v}, RMS {rms:.1f} dBFS)")
        print(f"{d}: {len(fs)} clips, {len(bad)} flagged")
        for b in bad:
            print(f"    {b}")


def beep():
    """Short beep that ends before recording starts, so it is not in the clip."""
    if BEEP:
        import winsound
        winsound.Beep(1200, 150)


def countdown(n):
    for i in range(n, 0, -1):
        print(f"  {i}...", end=" ", flush=True)
        time.sleep(1)
    print()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--list", action="store_true", help="list microphones and exit")
    p.add_argument("--auto", action="store_true",
                   help="go to the next clip by itself (no Enter); bad clips are redone automatically")
    p.add_argument("--pause", type=float, default=1.5, help="seconds to read the hint in --auto mode (default 1.5)")
    p.add_argument("--no-beep", action="store_true", help="no beep before recording")
    p.add_argument("--check", action="store_true", help="check all recorded clips (silent/quiet/clipped) and exit")
    p.add_argument("--play", action="store_true", help="play each clip back after recording; keep or redo it")
    p.add_argument("--mic", help='DirectShow mic name, e.g. "Mikrofon (Brio 105)"')
    p.add_argument("--count", type=int, default=50, help="number of wake word clips (default 50)")
    p.add_argument("--seconds", type=float, default=2.0, help="length of one clip (default 2.0)")
    p.add_argument("--speaker", help="who is speaking, e.g. anna or ben (needed for clips and --negative)")
    p.add_argument("--out", help="output folder (overrides the default)")
    p.add_argument("--negative", type=int, metavar="SECONDS",
                   help="record this many seconds of the speaker talking normally, saved as 3 s clips")
    p.add_argument("--background", type=int, metavar="SECONDS",
                   help="instead of clips: record this many seconds of normal talking/TV in one file")
    args = p.parse_args()
    global BEEP
    BEEP = not args.no_beep

    if args.check:
        check_all(Path(args.out) if args.out else ROOT / "data")
        return

    mics = list_mics()
    if args.list or not args.mic:
        print("Microphones:")
        for m in mics:
            print(f'  "{m}"')
        if not args.mic and not args.list:
            print("\nPass one with --mic.")
        return
    if args.mic not in mics:
        hits = [m for m in mics if args.mic.lower() in m.lower()]
        if len(hits) != 1:
            why = "matches several mics" if hits else "matches no mic"
            print(f'"{args.mic}" {why}. Available microphones:')
            for m in (hits or mics):
                print(f'  "{m}"')
            sys.exit(1)
        args.mic = hits[0]
    print(f'Using mic: "{args.mic}"')

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    speaker = (args.speaker or "").strip().lower()
    if not args.background and not re.fullmatch(r"[a-z0-9_-]+", speaker):
        sys.exit("Pass --speaker (letters/digits only), e.g. --speaker anna")

    if args.negative:
        out = Path(args.out) if args.out else ROOT / "data" / speaker / "negative"
        out.mkdir(parents=True, exist_ok=True)
        full = out / f"_full_{stamp}.wav"
        print(f"{speaker}: talk normally for {args.negative} s (read something aloud, chat).")
        print(f"Do NOT say '{PHRASE}'. Similar words like 'cloudy' or 'Claude' are good.\n")
        print(READ_TEXT)
        input("Press Enter to start recording.")
        countdown(3)
        beep()
        print("  recording...")
        record(args.mic, args.negative, full)
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(full),
                        "-f", "segment", "-segment_time", "3", "-c", "copy",
                        str(out / f"{speaker}_neg_{stamp}_%03d.wav")], check=True)
        full.unlink()
        print(f"Saved 3 s clips in {out}")
        check_all(out)
        return

    if args.background:
        out = Path(args.out) if args.out else ROOT / "data" / "background"
        out.mkdir(parents=True, exist_ok=True)
        path = out / f"background_{stamp}.wav"
        print(f"Recording {args.background} s of background. Talk normally, play TV, but do NOT say '{PHRASE}'.")
        countdown(3)
        beep()
        print("  recording...")
        record(args.mic, args.background, path)
        report(path)
        print(f"Saved {path}")
        return

    out = Path(args.out) if args.out else ROOT / "data" / speaker / "positive"
    out.mkdir(parents=True, exist_ok=True)
    have = len(list(out.glob("*.wav")))
    print(f"{speaker}: {have} clips already in this folder, nothing gets overwritten.")
    print(f"{speaker}: {args.count} clips of {args.seconds} s into {out}")
    print("Say the phrase once per clip, after the beep/GO. Ctrl+C stops; finished clips are kept.\n")
    try:
        i = 1
        fails = 0
        while i <= args.count:
            tip = TIPS[(i - 1) % len(TIPS)]
            msg = f"[{i}/{args.count}, total {have + i}] '{PHRASE}', {tip}."
            if args.auto:
                print(msg)
                time.sleep(args.pause)
            else:
                input(msg + " Press Enter when ready.")
            countdown(2)
            beep()
            print("  GO")
            path = out / f"{speaker}_hey_claudi_{stamp}_{have + i:03d}.wav"
            record(args.mic, args.seconds, path)
            v = report(path)
            if args.auto and v != "ok":
                path.unlink()
                fails += 1
                if fails >= 3:
                    sys.exit("    3 bad clips in a row: check the mic (muted? wrong --mic?) and start again.")
                print("    not ok, recording this one again")
                continue
            fails = 0
            if args.play and args.auto:
                play(path)
            elif args.play:
                play(path)
                if input("    Enter = keep, r = redo: ").strip().lower() == "r":
                    path.unlink()
                    continue
            i += 1
    except KeyboardInterrupt:
        print("\nStopped.")
    print(f"Done. {len(list(out.glob('*.wav')))} clips in {out}")


if __name__ == "__main__":
    main()
