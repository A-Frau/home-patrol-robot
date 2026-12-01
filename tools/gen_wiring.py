"""Generate docs/wiring.md (wiring diagram + connection tables) from robot/config.py.

Usage: python -m tools.gen_wiring   (from the repo root, after changing a pin in config.py)
"""

from pathlib import Path

from robot import config

OUT = Path(__file__).resolve().parent.parent / "docs" / "wiring.md"

# BCM GPIO number -> physical pin on the 40-pin header (same on Pi 2, 3, 4, 5)
PHYS = {
    2: 3, 3: 5, 4: 7, 14: 8, 15: 10, 17: 11, 18: 12, 27: 13, 22: 15, 23: 16, 24: 18,
    10: 19, 9: 21, 25: 22, 11: 23, 8: 24, 7: 26, 0: 27, 1: 28, 5: 29, 6: 31, 12: 32,
    13: 33, 19: 35, 16: 36, 26: 37, 20: 38, 21: 40,
}
PIN_3V3 = "pin 1 or 17"
PIN_5V = "pin 2 or 4"
PIN_GND = "any GND: pin 6, 9, 14, 20, 25, 30, 34, 39"

SIDES = {"left": config.LEFT_MOTOR, "right": config.RIGHT_MOTOR}


def gpio(bcm):
    return f"GPIO{bcm} (pin {PHYS[bcm]})"


def table(header, rows):
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return "\n".join(lines)


def pin_rows():
    """One row per used or reserved BCM pin, sorted by GPIO number."""
    rows = []
    for side, pins in SIDES.items():
        rows.append((pins["forward"], f"motor {side} forward (PWM)", f"DRV8833 {side}: AIN1 + BIN1 (tied)"))
        rows.append((pins["backward"], f"motor {side} backward (PWM)", f"DRV8833 {side}: AIN2 + BIN2 (tied)"))
    for name, s in config.ULTRASONIC_SENSORS.items():
        rows.append((s["trigger"], f"HC-SR04 {name} trigger", "Trig (direct, 3.3 V is enough)"))
        rows.append((s["echo"], f"HC-SR04 {name} echo", "Echo via 1k/2k divider (5 V -> 3.3 V)"))
    for sig, bcm in config.I2C_PINS.items():
        rows.append((bcm, f"I2C {sig}", f"MPU-6050 {sig} (later also PCA9685, INA219)"))
    for sig, bcm in config.I2S_PINS.items():
        amp_pin = {"BCLK": "BCLK", "LRCLK": "LRC", "DIN": "DIN"}[sig]
        rows.append((bcm, f"I2S {sig}", f"MAX98357A {amp_pin}"))
    for side, enc in config.ENCODER_PINS.items():
        for ch, bcm in enc.items():
            rows.append((bcm, f"encoder {side} {ch} (phase 3)", f"rear-{side} motor encoder {ch}"))
    rows.append((20, "kept free", "I2S data in, if an I2S mic replaces the USB mic"))
    rows.append((14, "kept free", "UART TX (serial console, later LiDAR)"))
    rows.append((15, "kept free", "UART RX (serial console, later LiDAR)"))
    used = {r[0] for r in rows}
    rows += [(bcm, "spare", "") for bcm in (4, 11) if bcm not in used]
    rows.sort(key=lambda r: r[0])
    return [(f"GPIO{bcm}", PHYS[bcm], func, to) for bcm, func, to in rows]


def mermaid():
    L = ["flowchart LR"]
    L.append('  PB["Power bank<br/>USB 5 V"]')
    L.append('  AA["6x AA NiMH<br/>7.2 V (8.4 V full)<br/>never alkaline, max 6 cells"]')
    L.append('  PI["Raspberry Pi 2<br/>(BCM pin numbers)"]')
    L.append('  GND(("common GND"))')
    L.append('  PB -- "micro-USB 5 V" --> PI')
    for side, pins in SIDES.items():
        d, mf, mr = f"D_{side}", f"MF_{side}", f"MR_{side}"
        enc = config.ENCODER_PINS[side]
        L.append(f'  subgraph S_{side}["{side} side"]')
        L.append(f'    {d}["DRV8833 {side}<br/>SLP/EEP to 3.3 V"]')
        L.append(f'    {mf}["front-{side} motor<br/>JGA25-370 128 rpm"]')
        L.append(f'    {mr}["rear-{side} motor<br/>JGA25-370 130 rpm + Hall encoder"]')
        L.append("  end")
        L.append(f'  PI -- "GPIO{pins["forward"]} to AIN1+BIN1<br/>GPIO{pins["backward"]} to AIN2+BIN2" --> {d}')
        L.append(f'  AA -- "+ to VM" --> {d}')
        L.append(f'  {d} -- "AOUT1/AOUT2" --> {mf}')
        L.append(f'  {d} -- "BOUT1/BOUT2" --> {mr}')
        L.append(f'  {mr} -. "encoder A GPIO{enc["A"]}, B GPIO{enc["B"]}<br/>(VCC 3.3 V, phase 3)" .-> PI')
    for name, s in config.ULTRASONIC_SENSORS.items():
        n = f"US_{name}"
        L.append(f'  {n}["HC-SR04 {name}<br/>{s["angle_deg"]} deg, 5 V"]')
        L.append(f'  PI -- "trig GPIO{s["trigger"]}" --> {n}')
        L.append(f'  {n} -- "echo via 1k/2k<br/>to GPIO{s["echo"]}" --> PI')
    i2c, i2s = config.I2C_PINS, config.I2S_PINS
    L.append('  MPU["MPU-6050 (GY-521)<br/>3.3 V, addr 0x68"]')
    L.append(f'  PI <-->|"I2C SDA GPIO{i2c["SDA"]}, SCL GPIO{i2c["SCL"]}"| MPU')
    L.append('  AMP["MAX98357A<br/>I2S amp, 5 V"]')
    L.append('  SPK["speaker 3 W 4 ohm"]')
    L.append(f'  PI -- "I2S BCLK GPIO{i2s["BCLK"]}, LRC GPIO{i2s["LRCLK"]}, DIN GPIO{i2s["DIN"]}" --> AMP')
    L.append('  AMP -- "+ / -" --> SPK')
    L.append('  MIC["USB mini mic"] -- "USB" --> PI')
    L.append('  WIFI["USB WiFi dongle"] -- "USB" --> PI')
    L.append('  CAM["IMX219 camera"] -- "CSI ribbon" --> PI')
    L.append('  TAPO["Tapo C210<br/>own USB power"] -. "WiFi only, not wired" .- PI')
    L.append('  PI --- GND')
    L.append('  D_left --- GND')
    L.append('  D_right --- GND')
    L.append('  AA -- "minus" --- GND')
    L.append("  classDef power fill:#fde2e2,stroke:#c0392b")
    L.append("  classDef ground fill:#333,color:#fff,stroke:#000")
    L.append("  classDef off fill:#eee,stroke:#999,stroke-dasharray:4")
    L.append("  class PB,AA power")
    L.append("  class GND ground")
    L.append("  class TAPO off")
    return "\n".join(L)


def build():
    out = []
    w = out.append
    w("# Wiring (Schaltplan)\n")
    w("<!-- Generated by tools/gen_wiring.py from robot/config.py. Do not edit by hand:")
    w("     change the pins in config.py and run `python -m tools.gen_wiring`. -->\n")
    w("All GPIO numbers are BCM numbers (as in `config.py`); the physical header pin is in brackets.\n")
    w("## Rules\n")
    w("- Two separate power sources: the **power bank** feeds only the Pi (and what hangs on its 5 V / 3.3 V pins), "
      "the **6x AA NiMH pack** feeds only the motor drivers (VM).")
    w("- **All GND connected** (Pi GND, both DRV8833 GND, AA pack minus). **Never connect the plus lines** "
      "(Pi 5 V and AA plus stay apart). The AA pack does not power or charge the Pi or the power bank.")
    w("- DRV8833 VM max 10.8 V: never alkaline, never more than 6 cells.")
    w("- HC-SR04 echo is 5 V: always through the 1k/2k voltage divider (Spannungsteiler). "
      "A direct echo wire can damage the Pi pin.")
    w("- Wire with the power off. Lift the robot (wheels free) for the first motor test.\n")
    w("## Diagram\n")
    w("Solid = wired now, dotted = later or not wired.\n")
    w("```mermaid")
    w(mermaid())
    w("```\n")
    w("## Pi GPIO pins\n")
    w(table(["BCM", "Header pin", "Function", "Connects to"], pin_rows()))
    w("")
    w("## Power and GND\n")
    w(table(["From", "To", "Notes"], [
        ("Power bank USB 5 V", "Pi 2 micro-USB", "Pi on its own supply; 2 A port or more (amp peaks)"),
        ("AA pack + (7.2 to 8.4 V)", "DRV8833 left VM, DRV8833 right VM",
         "on/off switch in this line recommended"),
        ("AA pack -", "DRV8833 left GND, DRV8833 right GND", ""),
        (f"Pi GND ({PIN_GND})", "DRV8833 left GND, DRV8833 right GND",
         "common GND, so the PWM signals have a reference"),
        (f"Pi 3.3 V ({PIN_3V3})", "both DRV8833 SLP/EEP, MPU-6050 VCC, encoder VCC (phase 3)", ""),
        (f"Pi 5 V ({PIN_5V})", "4x HC-SR04 VCC, MAX98357A Vin", "from the power bank through the Pi"),
        ("Pi 5 V and AA +", "-", "**never connected**"),
    ]))
    w("")
    w("## Motor drivers: 2x DRV8833 (one board per side)\n")
    w("Boards labelled IN1..IN4 / OUT1..OUT4: IN1 = AIN1, IN2 = AIN2, IN3 = BIN1, IN4 = BIN2, EEP = SLP.\n")
    rows = []
    for side, pins in SIDES.items():
        rows += [
            (side, "AIN1 + BIN1 (tied)", gpio(pins["forward"]), "forward PWM"),
            (side, "AIN2 + BIN2 (tied)", gpio(pins["backward"]), "backward PWM"),
            (side, "SLP / EEP", "Pi 3.3 V", "always awake"),
            (side, "VM", "AA pack +", "max 10.8 V"),
            (side, "GND", "AA pack - and Pi GND", "common GND"),
            (side, "AOUT1 / AOUT2", f"front-{side} motor", "128 rpm, no encoder"),
            (side, "BOUT1 / BOUT2", f"rear-{side} motor M+ / M-", "130 rpm, with encoder"),
        ]
    w(table(["Board", "DRV8833 pin", "Connects to", "Notes"], rows))
    w("")
    w("Both motors of one side get the same signal. If one of them turns the wrong way, "
      "swap that motor's two wires on AOUT/BOUT (code cannot fix it, the inputs are tied). "
      "If a whole side turns the wrong way, set `LEFT_INVERTED` / `RIGHT_INVERTED` in `config.py`.\n")
    w("Fallback Cytron MDD3A: same 2 pins per side (M1A/M1B left, M2A/M2B right), no code change.\n")
    w("## Rear motor encoders (phase 3)\n")
    w("The 2 rear JGA25-370 have a 6-wire cable: M+, M- (to the DRV8833), encoder VCC, GND, A, B. "
      "Wire colours vary, check the label on the encoder board.\n")
    rows = []
    for side, enc in config.ENCODER_PINS.items():
        rows += [
            (f"rear-{side}", "M+ / M-", f"DRV8833 {side} BOUT1 / BOUT2"),
            (f"rear-{side}", "encoder VCC", "Pi 3.3 V (keeps A/B at 3.3 V)"),
            (f"rear-{side}", "encoder GND", "Pi GND"),
            (f"rear-{side}", "A", gpio(enc["A"])),
            (f"rear-{side}", "B", gpio(enc["B"])),
        ]
    w(table(["Motor", "Wire", "Connects to"], rows))
    w("")
    w("## Ultrasonic sensors: 4x HC-SR04\n")
    w("Read one after another by `robot/sensors.py` (no crosstalk). Echo divider per sensor:\n")
    w("```")
    w("HC-SR04 Echo ---[ 1k ]---+--- Pi GPIO (echo)")
    w("                         |")
    w("                       [ 2k ]")
    w("                         |")
    w("                        GND        5 V x 2k / 3k = 3.3 V")
    w("```\n")
    rows = []
    for name, s in config.ULTRASONIC_SENSORS.items():
        place = f"{s['angle_deg']} deg" + (f", tilted {s['tilt_deg']} deg up" if s["tilt_deg"] else "")
        rows.append((name, place, gpio(s["trigger"]), f"{gpio(s['echo'])} via 1k/2k", "5 V", "GND"))
    w(table(["Sensor", "Direction", "Trig", "Echo", "VCC", "GND"], rows))
    w("")
    w("## Gyro: MPU-6050 (GY-521) on I2C\n")
    w(table(["MPU-6050 pin", "Connects to"], [
        ("VCC", "Pi 3.3 V"),
        ("GND", "Pi GND"),
        ("SDA", gpio(config.I2C_PINS["SDA"])),
        ("SCL", gpio(config.I2C_PINS["SCL"])),
        ("AD0", "GND (address 0x68)"),
        ("INT, XDA, XCL", "not connected"),
    ]))
    w("")
    w("Enable I2C with `sudo raspi-config` (Interface Options). Check with `i2cdetect -y 1` (shows 68).\n")
    w("## Audio: MAX98357A on I2S + speaker, USB mic\n")
    w(table(["MAX98357A pin", "Connects to"], [
        ("Vin", "Pi 5 V"),
        ("GND", "Pi GND"),
        ("BCLK", gpio(config.I2S_PINS["BCLK"])),
        ("LRC", gpio(config.I2S_PINS["LRCLK"])),
        ("DIN", gpio(config.I2S_PINS["DIN"])),
        ("SD", "not connected (mono mix of left + right)"),
        ("GAIN", "not connected (9 dB)"),
        ("speaker + / -", "3 W 4 ohm speaker (never to GND)"),
    ]))
    w("")
    w("USB mini microphone: any Pi USB port. GPIO 20 stays free in case an I2S mic replaces it.\n")
    w("## Other connections\n")
    w(table(["Part", "Connection", "Notes"], [
        ("IMX219 camera", "CSI camera port (15-pin ribbon)", "no GPIO"),
        ("USB WiFi dongle", "Pi USB port", "RTL8188EUS"),
        ("Tapo C210", "not wired", "WiFi only, own USB power; RTSP + ONVIF over the LAN"),
    ]))
    w("")
    return "\n".join(out)


if __name__ == "__main__":
    OUT.write_text(build(), encoding="utf-8", newline="\n")
    print(f"wrote {OUT}")
