# Home Assistant: app control, joystick and voice (Sprachsteuerung)

Home Assistant (HA) runs as a VM on the home server pve2. The robot joins it in four parts:

| Part | What you get | Runs on |
|---|---|---|
| 1. MQTT bridge | Robot as a device in the HA app: buttons (forward, turn, stop, camera), sensors (state, distances, obstacle, last command) | Pi: `ha/mqtt_bridge.py`, HA: Mosquitto add-on |
| 2. Joystick page | Smooth driving with live video, also as a tab in the HA app | Pi: `/joystick` in the web app |
| 3. Voice satellite | Talk to the robot (Mikrofon), it answers out loud (Lautsprecher) | Pi: Wyoming satellite, HA: Whisper, Piper, openWakeWord |
| 4. AI agent | "Robot, drive a bit forward and look left" works in free speech | HA: scripts + Ollama (or a cloud AI) |

```
 Phone (HA app)                                     pve2: Home Assistant VM
 ┌───────────────┐   buttons / scripts     ┌──────────────────────────────────────────┐
 │ Robot card    │ ──────────────────────> │ Mosquitto (MQTT broker)                  │
 │ Joystick tab ─┼──┐                      │ Assist pipeline:                         │
 └───────────────┘  │                      │   openWakeWord → Whisper (speech → text) │
                    │                      │   → AI agent (Ollama) → scripts → MQTT   │
                    │                      │   → Piper (text → speech)                │
                    │                      └──────▲───────────────────────┬───────────┘
                    │ WebSocket                   │ MQTT              audio│ (Wyoming)
                    ▼                             │                       ▼
 Raspberry Pi 2 on the robot ┌────────────────────┴──────────┐  ┌──────────────────────┐
                             │ ha/mqtt_bridge.py             │  │ wyoming-satellite     │
                             │   ──HTTP──> robot web app ────┼─>│ USB mic, I2S speaker  │
                             │             (Motors: watchdog,│  └──────────────────────┘
                             │              rear block)      │
                             └───────────────────────────────┘
```

All robot commands from HA go through the web app's HTTP API with the header
`X-Robot-Source: ha`, so the same safety layer applies as for the drive page and the MCP
agent: watchdog (1 s), rear obstacle block, and the human override (a person on the drive
page or joystick locks HA out for 5 s after their last command; `stop` always works).

Everything in parts 1 and 2 can be tried **now, without robot parts**: run the web app in
mock mode on the laptop (or the Pi) and the robot shows up in HA.

---

## Part 1: MQTT bridge

### 1.1 Mosquitto in Home Assistant (once)

1. HA: **Settings > Add-ons > Add-on store > Mosquitto broker > Install**, then **Start**,
   and switch on **Start on boot** and **Watchdog**.
2. **Settings > People > Users > Add user**, for example `robot`, with a password. (Needs
   "Advanced mode" in your user profile to see the Users tab.) The broker accepts HA users.
3. **Settings > Devices & services**: HA offers the discovered **MQTT** integration. Click
   **Configure > Submit**.

### 1.2 Bridge on the Pi (or laptop for a test)

```bash
bash setup/install.sh            # on the Pi: adds python3-paho-mqtt and python3-websockets
cp .env.example .env             # if not done yet
nano .env                        # MQTT_HOST, MQTT_USER=robot, MQTT_PASSWORD, ROBOT_PUBLIC_URL
```

`MQTT_HOST` is the HA VM's address (`homeassistant.local` or its IP, best fixed in the
router). Then, in two terminals:

```bash
python3 -m robot.web.app         # laptop without hardware: ROBOT_MOCK=1 SENSORS_ENABLED=false python3 -m robot.web.app
python3 -m ha.mqtt_bridge
```

The bridge logs `connected to MQTT broker` and `robot web app reachable`. In HA:
**Settings > Devices & services > MQTT > Patrol Robot**.

Without a broker, `python3 -m ha.mqtt_bridge --print-discovery` shows what is sent to HA.

### 1.3 What appears in HA

| Entity | Type | Notes |
|---|---|---|
| Forward, Backward, Turn left, Turn right | button | one press drives `MQTT_BUTTON_DRIVE_S` (1 s), then stops |
| Stop | button | stops at once, also in the middle of a drive |
| Camera left / right / up / down | button | Tapo pan/tilt only (else "Last command" says "no pan/tilt") |
| State | sensor | `idle`, `moving`, `blocked`, `override`; attributes = full status |
| Distance front / front left / front right / rear | sensor (cm) | diagnostic; unknown when sensors are off |
| Moving, Obstacle ahead, Person driving | binary sensor | obstacle = a front sensor below `MQTT_OBSTACLE_CM` (30 cm) |
| Last command | sensor | e.g. `forward 1.0 s` or `backward 0.2 s, stopped: rear obstacle` |

If the web app or the bridge is down, all entities show **unavailable** (the broker's
last will marks the robot `offline`).

Battery level comes later with the INA219 (I2C is already reserved in `config.py`), and
"Start patrol" / "Go home" buttons come with phase 3, when patrol exists.

### 1.4 MQTT topics (for scripts and automations)

| Topic | Direction | Payload |
|---|---|---|
| `patrolbot/cmd` | HA → robot | `{"action": "drive", "direction": "forward", "seconds": 1.5}` (max `MQTT_MAX_DRIVE_S` = 3), `{"action": "stop"}`, `{"action": "look", "direction": "left"}` |
| `patrolbot/button/<key>` | HA → robot | `PRESS` (from the button entities) |
| `patrolbot/state` | robot → HA | JSON status every 2 s |
| `patrolbot/last_command` | robot → HA | JSON result of the last command (retained) |
| `patrolbot/availability` | robot → HA | `online` / `offline` (retained, last will) |

Test from **Settings > Devices & services > MQTT > Configure > Publish a packet**.

### 1.5 Camera in HA

**Settings > Devices & services > Add integration > MJPEG IP Camera**, name `Patrol Robot`:

- MJPEG URL: `http://patrol-robot.local:8000/stream.mjpg`
- Still image URL: `http://patrol-robot.local:8000/api/photo`

That gives `camera.patrol_robot` (live view in the card, snapshots for automations).

### 1.6 Robot card

`ha/homeassistant/dashboard-card.yaml`: camera, a 3×3 button cross and the status. In a
dashboard: **Edit > Add card > Manual**, paste it.

---

## Part 2: Joystick (smooth driving)

`http://patrol-robot.local:8000/joystick`: live video on top, a round joystick below,
speed slider and STOP.

- Up/down = speed, left/right = turn; curves work (both at once).
- The position goes over a **WebSocket** 20 times a second: one open connection instead of
  one HTTP request per command, so less delay on the Pi 2.
- Starting is ramped (about 0.4 s to full speed) so the robot does not jerk. Slowing down
  and letting go stop **at once**.
- Safety: letting go, closing or hiding the page, losing the connection = stop. The robot's
  watchdog stops it if messages stop for 1 s. Reversing is refused when the rear is not
  clear. Using the joystick counts as a person driving (human override).
- Laptop: arrow keys or WASD.
- Tuning in `config.py`: `JOYSTICK_MAX_SPEED` (0.8), `JOYSTICK_DEADZONE`, `JOYSTICK_TURN_GAIN`.

**In the HA app**: **Settings > Dashboards > Add dashboard > Webpage**, URL
`http://patrol-robot.local:8000/joystick`. It shows up as a tab in the side bar.

> If you open HA over **https** (Nabu Casa / remote URL), the browser blocks an `http`
> page inside it (mixed content). At home over `http://homeassistant.local:8123` it works.
> From outside use Tailscale (docs/remote-access.md) and open the joystick directly.

---

## Part 3: Voice satellite on the robot

The robot becomes a "voice satellite" (Sprachsatellit): it only records and plays sound.
All the heavy work (wake word, speech to text, AI, text to speech) runs in HA on pve2,
because the Pi 2 is far too slow for it.

### 3.1 Which software (important)

- **wyoming-satellite** is what fits the Pi 2. It was **archived in January 2026** (no more
  updates) and replaced by
  [linux-voice-assistant](https://github.com/OHF-Voice/linux-voice-assistant). It still
  works with HA's Wyoming integration.
- linux-voice-assistant only supports **64-bit** (aarch64) and asks for a 1 GHz CPU. The
  Pi 2 v1.1 is 32-bit only; v1.2 could run a 64-bit OS but has 900 MHz. Check with
  `cat /proc/cpuinfo | grep Revision`: `a01041` / `a21041` = v1.1, `a22042` = v1.2.
- So: **wyoming-satellite now**, and switch to linux-voice-assistant if the robot gets a Pi 4.
- Wake word on the **server** (openWakeWord add-on). The satellite streams the mic sound to
  HA all the time (about 32 kB/s over WiFi) and HA listens for "Okay Nabu". The Pi 2 has
  no CPU to spare for local wake word detection, and its VAD does not run on 32-bit.

### 3.2 HA side (once)

1. Add-ons: **Whisper**, **Piper**, **openWakeWord** (all three installed and started;
   Whisper model `base-int8` or `small-int8` is fine on a CPU without GPU).
2. **Settings > Voice assistants > Add assistant**: speech-to-text Whisper, text-to-speech
   Piper, conversation agent see part 4, wake word openWakeWord `ok_nabu`.

### 3.3 Hardware on the robot

- Mic: USB microphone (or a USB sound card with mic).
- Speaker: MAX98357A I2S amp on GPIO 18/19/21 (already in the pin plan). In
  `/boot/firmware/config.txt` add `dtoverlay=max98357a` and comment out `dtparam=audio=on`,
  reboot.
- Find the device names: `arecord -L` and `aplay -L`. Test:

```bash
arecord -D plughw:CARD=Device,DEV=0 -r 16000 -c 1 -f S16_LE -t wav -d 5 test.wav
aplay   -D plughw:CARD=MAX98357A,DEV=0 test.wav
```

### 3.4 Install the satellite on the Pi

```bash
sudo apt install -y python3-venv python3-pip alsa-utils
git clone https://github.com/rhasspy/wyoming-satellite.git ~/wyoming-satellite
cd ~/wyoming-satellite && script/setup
```

Try it by hand first (put in your device names from 3.3):

```bash
script/run --name 'Patrol Robot' --uri 'tcp://0.0.0.0:10700' \
  --mic-command 'arecord -D plughw:CARD=Device,DEV=0 -r 16000 -c 1 -f S16_LE -t raw' \
  --snd-command 'aplay -D plughw:CARD=MAX98357A,DEV=0 -r 22050 -c 1 -f S16_LE -t raw'
```

HA finds it by itself (**Settings > Devices & services > Wyoming Protocol**, discovered),
or add it with host `patrol-robot.local`, port `10700`. On the satellite's device page,
pick the assistant from 3.2. Then: "Okay Nabu, what time is it?"

To start it at boot use `setup/systemd/wyoming-satellite.service` (see "Run at boot").

---

## Part 4: AI agent that can drive the robot

No training needed: the AI agent gets the robot as **tools** (HA scripts it may call).

### 4.1 Scripts and fixed sentences

1. `ha/homeassistant/scripts.yaml`: `robot_drive(direction, seconds)`, `robot_stop`,
   `robot_look(direction)`. Paste into HA's `scripts.yaml` (File editor add-on) or create
   them in **Settings > Automations & scenes > Scripts**.
2. **Settings > Voice assistants > Expose**: expose the three scripts and the sensors
   State, Obstacle ahead, Person driving, Last command. Do **not** expose the single
   buttons (fewer tools = better answers from a small model).
3. Fixed sentences that work instantly without the AI: copy
   `ha/homeassistant/custom_sentences/en/patrol_robot.yaml` to
   `<config>/custom_sentences/en/` and add `ha/homeassistant/intent_script.yaml` to
   `configuration.yaml`, restart HA. "Stop the robot", "robot forward", "robot turn left".
   In the assistant, switch on **Prefer handling commands locally**: these run first, the
   rest goes to the AI.

### 4.2 Which model (pve2: 16 GB RAM, no GPU)

- Run **Ollama** on pve2 (own LXC or VM, 8 GB RAM for it), add the **Ollama** integration
  in HA, and switch on **Control Home Assistant: Assist**.
- The model must support **tool calling** (Werkzeugaufruf), otherwise it can talk but not
  drive. Ollama lists this as "tools" on the model page. To my knowledge Gemma 3 does not
  have it in Ollama (HA then shows "does not support tools"). Good small choices with
  tools: **qwen3:4b** (switch thinking off) or **llama3.2:3b**. Gemma 3 4B can stay for
  describing camera photos later.
- Context window about 8k (more makes it slow and the prompt still has to fit).
- On CPU only, expect a few seconds to 15 s per answer. For fast and smart answers a cloud
  agent (OpenAI, Google, Anthropic integration) is the other option; the fixed sentences
  from 4.1 stay instant either way.
- System prompt: `ha/homeassistant/assist-prompt.md`.

---

## Run at boot (Autostart)

```bash
cd ~/home-patrol-robot
for s in patrol-web patrol-ha-bridge wyoming-satellite; do
  sed "s/USER/$USER/g" setup/systemd/$s.service | sudo tee /etc/systemd/system/$s.service >/dev/null
done
sudo systemctl daemon-reload
sudo systemctl enable --now patrol-web patrol-ha-bridge     # add wyoming-satellite when 3.x is done
journalctl -u patrol-ha-bridge -f                           # logs
```

## Pi 2 limits

- The bridge is one small Python process (HTTP every 2 s, MQTT); the joystick uses the
  existing web server. No extra heavy work on the Pi.
- Voice: only `arecord`/`aplay` and the satellite on the Pi; Whisper, Piper, wake word and
  the AI all run on pve2.
- The camera stream is the biggest load. If driving feels laggy, lower `CAMERA_FRAMERATE`
  or the Tapo FPS in `config.py`.
