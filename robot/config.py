"""All pins and settings live here. This is the only file to change when swapping the Pi."""

import os
from pathlib import Path


def _load_env_file():
    """Read KEY=value lines from .env in the repo root (secrets stay out of git)."""
    env_file = Path(__file__).resolve().parent.parent / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_env_file()

# Run without real hardware (laptop development): ROBOT_MOCK=1
MOCK_HARDWARE = os.environ.get("ROBOT_MOCK") == "1"

# --- Motor drivers: 2x DRV8833, one board per side (BCM pin numbers) ---
# Each side has 2 motors (front + rear) that always run together:
#   channel A (AOUT1/AOUT2) -> front motor, channel B (BOUT1/BOUT2) -> rear motor.
# On each board AIN1+BIN1 are tied together ("forward" pin) and AIN2+BIN2 are tied
# together ("backward" pin), so one side still needs only 2 PWM pins.
# EEP/SLP (sleep) pin to 3.3 V = always awake. VM from the AA pack (max 10.8 V: never
# more than 6 NiMH cells). Board GND to Pi GND.
# PWM on "forward" with "backward" low turns one way, the other way round reverses.
# Both pins low = stop (coast).
# Fallback: Cytron MDD3A (3 A) if the DRV8833 cuts out under load. Same 2 pins per side
# (M1A/M1B left, M2A/M2B right), no code change.
LEFT_MOTOR = {"forward": 17, "backward": 27}   # left board  AIN1+BIN1, AIN2+BIN2
RIGHT_MOTOR = {"forward": 23, "backward": 24}  # right board AIN1+BIN1, AIN2+BIN2
# Note: 4 PWM pins means software PWM (the Pi has only 2 hardware PWM channels).
# If the motors hum or run rough, install pigpio and use its pin factory:
#   sudo apt install pigpio python3-pigpio && sudo systemctl enable --now pigpiod
#   export GPIOZERO_PIN_FACTORY=pigpio

# Flip if a wheel turns the wrong way (instead of rewiring)
LEFT_INVERTED = False
RIGHT_INVERTED = False

# Speeds from 0.0 to 1.0
DRIVE_SPEED = 0.6
TURN_SPEED = 0.45

# Joystick page (/joystick): fastest wheel speed, centre dead zone, how strongly
# a sideways push turns (1.0 = full push sideways spins on the spot at full speed)
JOYSTICK_MAX_SPEED = 0.8
JOYSTICK_DEADZONE = 0.08
JOYSTICK_TURN_GAIN = 0.7

# Safety: stop motors if no drive command arrives within this time
WATCHDOG_TIMEOUT_S = 1.0

# --- GPIO pin plan (BCM numbers), one place for all pins ---
#   2, 3          I2C: MPU-6050, later PCA9685 (arm) and INA219 (battery)
#   18, 19, 21    I2S: MAX98357A amp (BCLK, LRCLK, DIN)
#   20            kept free (I2S data in, if a I2S mic replaces the USB mic)
#   14, 15        kept free (UART: serial console, later LiDAR)
#   17, 27, 23, 24  motors (see above)
#   22/25, 5/6, 12/13, 26/16  ultrasonic trigger/echo (below)
#   7, 8, 9, 10   reserved for the 2 wheel encoders in phase 3 (SPI is not used)
#   4, 11         spare
# docs/wiring.md is generated from this file: python -m tools.gen_wiring

# Bus pins fixed by the Pi hardware (listed here for the wiring doc and the pin test)
I2C_PINS = {"SDA": 2, "SCL": 3}                    # MPU-6050 (address 0x68, AD0 to GND)
I2S_PINS = {"BCLK": 18, "LRCLK": 19, "DIN": 21}    # MAX98357A amp
# Hall encoders on the 2 rear motors (phase 3, not read by the code yet). Encoder VCC
# to 3.3 V so the A/B outputs stay 3.3 V safe.
ENCODER_PINS = {"left": {"A": 7, "B": 8}, "right": {"A": 9, "B": 10}}

# --- Ultrasonic sensors HC-SR04 (Hindernissensoren) ---
# 5 V supply. Echo goes through a 1k/2k voltage divider (5 V -> 3.3 V) before the Pi pin.
# angle_deg: direction of the beam, 0 = straight ahead, positive = to the left.
# Rear sensor: centre, mounted low, tilted ~5 deg up so the beam misses the floor.
ULTRASONIC_SENSORS = {
    "front":       {"trigger": 22, "echo": 25, "angle_deg": 0,   "tilt_deg": 0},
    "front_left":  {"trigger": 5,  "echo": 6,  "angle_deg": 30,  "tilt_deg": 0},
    "front_right": {"trigger": 12, "echo": 13, "angle_deg": -30, "tilt_deg": 0},
    "rear":        {"trigger": 26, "echo": 16, "angle_deg": 180, "tilt_deg": 5},
}
# Set SENSORS_ENABLED=false in .env while the sensors are not wired yet
# (otherwise the fail-safe below blocks reverse driving).
SENSORS_ENABLED = os.environ.get("SENSORS_ENABLED", "true").strip().lower() in ("true", "1", "yes")
# Sensors are read one after another (never at the same time) to avoid crosstalk.
SENSOR_ECHO_TIMEOUT_S = 0.05   # max wait per ping (HC-SR04 echo is at most ~38 ms)
SENSOR_GAP_S = 0.02            # pause before the next sensor pings (old echoes fade)
SENSOR_MAX_CM = 400.0          # HC-SR04 range; no echo pulse end = "nothing in range"
SENSOR_STALE_S = 0.5           # older readings count as missing
# Missing, stale or failed reading = treat as blocked (safe side)
SENSOR_FAIL_SAFE = True

# Safety: reverse (backward) is blocked when the rear distance is below this
REAR_STOP_CM = 25.0

# Human override: any drive command or stop from the drive page (header X-Robot-Source: web)
# blocks drive commands from the agent (X-Robot-Source: agent) for this long after the
# person's LAST command (each web command restarts the hold, so holding a drive button keeps
# the agent out). Then the agent may drive again. Requests without the header count as agent.
OVERRIDE_HOLD_S = 5.0

# --- Camera ---
# "pi"   = camera on the Pi camera port (IMX219 / Camera v2)
# "tapo" = TP-Link Tapo C210 over WiFi (RTSP video + ONVIF pan/tilt)
CAMERA_SOURCE = os.environ.get("CAMERA_SOURCE", "pi")
CAMERA_RESOLUTION = (640, 480)
CAMERA_FRAMERATE = 15

# --- Tapo C210 ---
# Login = the "camera account" created in the Tapo app, NOT your TP-Link cloud login.
# Put these in the environment or a .env file, never in git.
TAPO_HOST = os.environ.get("TAPO_HOST", "")          # e.g. 192.168.1.50 (fix it in the router)
TAPO_USER = os.environ.get("TAPO_USER", "")
TAPO_PASSWORD = os.environ.get("TAPO_PASSWORD", "")
TAPO_STREAM = os.environ.get("TAPO_STREAM", "stream2")  # stream2 = small (640x360), stream1 = 2K
TAPO_RTSP_PORT = 554
TAPO_ONVIF_PORT = 2020
TAPO_FPS = 10            # frames per second sent to the web page (saves CPU on the Pi 2)
TAPO_JPEG_QUALITY = 75
TAPO_PAN_STEP = 0.1      # one button press moves this far (ONVIF range is -1 to 1)
TAPO_TILT_STEP = 0.1
# Flip pan/tilt if a camera button moves the wrong way (set in .env: true/1/yes)
TAPO_PAN_INVERTED = os.environ.get("TAPO_PAN_INVERTED", "").strip().lower() in ("true", "1", "yes")
TAPO_TILT_INVERTED = os.environ.get("TAPO_TILT_INVERTED", "").strip().lower() in ("true", "1", "yes")
# Folder with the ONVIF WSDL files (devicemgmt.wsdl, ...). Empty = search the usual
# install places (see robot/tapo.py find_wsdl_dir).
TAPO_WSDL_DIR = os.environ.get("TAPO_WSDL_DIR", "")

# --- Agent (MCP server, agent/mcp_server.py) ---
# The MCP server is a client of the web app's HTTP API (the web app owns the GPIO pins).
# Base URL of the robot's web app, e.g. http://192.168.1.x:8000 (set in .env)
ROBOT_URL = os.environ.get("ROBOT_URL", "http://127.0.0.1:8000").rstrip("/")
# Per request; a drive heartbeat that takes longer than WATCHDOG_TIMEOUT_S ends the drive
AGENT_HTTP_TIMEOUT_S = 0.8
# One drive tool call moves at most this long, then the robot stops by itself
AGENT_MAX_DRIVE_S = 2.0
# While a drive tool runs, the command is re-sent this often (must be well below
# WATCHDOG_TIMEOUT_S): if the MCP server or the network hangs, the watchdog stops the motors
AGENT_HEARTBEAT_S = 0.2
_REPO = Path(__file__).resolve().parent.parent
# Every tool call is appended here as one JSON line (timestamp, tool, arguments, result)
AGENT_LOG_FILE = os.environ.get("AGENT_LOG_FILE", str(_REPO / "logs" / "agent_tools.jsonl"))
# Photos from take_photo, saved where the MCP server runs, named by timestamp
PHOTO_DIR = os.environ.get("PHOTO_DIR", str(_REPO / "photos"))

# --- Home Assistant MQTT bridge (ha/mqtt_bridge.py) ---
# Broker = the Mosquitto add-on in Home Assistant (user/password: an HA user made for MQTT)
MQTT_HOST = os.environ.get("MQTT_HOST", "homeassistant.local")
MQTT_PORT = int(os.environ.get("MQTT_PORT", "1883"))
MQTT_USER = os.environ.get("MQTT_USER", "")
MQTT_PASSWORD = os.environ.get("MQTT_PASSWORD", "")
# Topic root for this robot and its id in Home Assistant (change both for a 2nd robot)
MQTT_BASE_TOPIC = os.environ.get("MQTT_BASE_TOPIC", "patrolbot")
MQTT_DEVICE_ID = os.environ.get("MQTT_DEVICE_ID", "patrol_robot")
MQTT_DISCOVERY_PREFIX = os.environ.get("MQTT_DISCOVERY_PREFIX", "homeassistant")
# How often the bridge reads /api/status and publishes the sensors
MQTT_STATUS_INTERVAL_S = 2.0
# One HA button press / voice command drives this long (seconds); the command topic
# accepts up to MQTT_MAX_DRIVE_S. Re-sent every AGENT_HEARTBEAT_S like the MCP server.
MQTT_BUTTON_DRIVE_S = 1.0
MQTT_MAX_DRIVE_S = 3.0
# Front distance below this = "obstacle" binary sensor on (front, front_left, front_right)
MQTT_OBSTACLE_CM = 30.0
# URL of the joystick page as Home Assistant should open it (for the device page link)
ROBOT_PUBLIC_URL = os.environ.get("ROBOT_PUBLIC_URL", ROBOT_URL)

# --- Web server ---
WEB_HOST = "0.0.0.0"
WEB_PORT = 8000
