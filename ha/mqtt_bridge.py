"""MQTT bridge: the robot as a device in Home Assistant (MQTT Discovery).

Like the MCP server, the bridge does not touch the hardware. It is a client of the robot's
web app (robot/web/app.py) and sends every command to its HTTP API, with the header
X-Robot-Source: ha. So the web app's safety layer (watchdog, rear obstacle block, human
override) applies to everything that comes from Home Assistant.

    Home Assistant ──MQTT──> Mosquitto add-on ──MQTT──> this bridge ──HTTP──> web app ──> motors
    (app, scripts, voice)    (broker on pve2)           (on the Pi)            (owns the GPIO pins)

What appears in Home Assistant (one device "Patrol Robot"):
- buttons: forward, backward, turn left, turn right (each drives MQTT_BUTTON_DRIVE_S),
  stop, camera left/right/up/down
- sensors: state, 4 distances, last command; binary sensors: moving, obstacle ahead,
  human override

Command topic for HA scripts and the voice assistant (JSON, see docs/home-assistant.md):
    <base>/cmd   {"action": "drive", "direction": "forward", "seconds": 1.5}
                 {"action": "stop"}
                 {"action": "look", "direction": "left"}

Run on the Pi (web app must be running):   python3 -m ha.mqtt_bridge
Laptop, no robot:  ROBOT_MOCK=1 python3 -m robot.web.app   (then the line above)
Only show the discovery message:           python3 -m ha.mqtt_bridge --print-discovery
"""

import argparse
import json
import logging
import sys
import threading
import time
import urllib.error
import urllib.request

from robot import config

log = logging.getLogger("ha.bridge")

DRIVE_DIRECTIONS = ("forward", "backward", "left", "right")
LOOK_DIRECTIONS = ("left", "right", "up", "down")
SENSOR_NAMES = ("front", "front_left", "front_right", "rear")
FRONT_SENSORS = ("front", "front_left", "front_right")
STATES = ("idle", "moving", "blocked", "override")


# --- HTTP client for the web app ---------------------------------------------------------

class RobotUnreachable(Exception):
    """No answer from the web app (down, wrong ROBOT_URL, network, timeout)."""


class RobotHTTPError(Exception):
    def __init__(self, status, detail):
        super().__init__(f"HTTP {status}: {detail}")
        self.status = status
        self.detail = detail


class RobotClient:
    """Blocking client for the web app's HTTP API (stdlib only, nothing extra on the Pi)."""

    def __init__(self, base_url=None, timeout_s=None):
        self.base_url = (base_url or config.ROBOT_URL).rstrip("/")
        self.timeout_s = timeout_s or config.AGENT_HTTP_TIMEOUT_S

    def get_json(self, path):
        return self._request("GET", path, None)

    def post_json(self, path, body):
        return self._request("POST", path, body)

    def _request(self, method, path, body):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base_url + path, data=data, method=method,
                                     headers={"Content-Type": "application/json", "X-Robot-Source": "ha"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            try:
                detail = json.loads(exc.read()).get("detail", exc.reason)
            except Exception:
                detail = exc.reason
            raise RobotHTTPError(exc.code, detail) from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise RobotUnreachable(f"robot not reachable at {self.base_url}: {getattr(exc, 'reason', exc)}") from None


# --- Topics and discovery ----------------------------------------------------------------

class Topics:
    def __init__(self, base=None, device_id=None, prefix=None):
        self.base = (base or config.MQTT_BASE_TOPIC).strip("/")
        self.device_id = device_id or config.MQTT_DEVICE_ID
        self.prefix = (prefix or config.MQTT_DISCOVERY_PREFIX).strip("/")
        self.availability = f"{self.base}/availability"   # online / offline (LWT)
        self.state = f"{self.base}/state"                 # JSON, see Bridge.state_payload
        self.last_command = f"{self.base}/last_command"   # JSON result of the last command
        self.cmd = f"{self.base}/cmd"                     # JSON commands (scripts, voice)
        self.discovery = f"{self.prefix}/device/{self.device_id}/config"
        self.ha_status = f"{self.prefix}/status"          # HA sends "online" after a restart

    def button(self, key):
        return f"{self.base}/button/{key}"


def buttons():
    """key -> (name, icon, command dict)"""
    out = {
        "forward": ("Forward", "mdi:arrow-up-bold", {"action": "drive", "direction": "forward"}),
        "backward": ("Backward", "mdi:arrow-down-bold", {"action": "drive", "direction": "backward"}),
        "turn_left": ("Turn left", "mdi:rotate-left", {"action": "drive", "direction": "left"}),
        "turn_right": ("Turn right", "mdi:rotate-right", {"action": "drive", "direction": "right"}),
        "stop": ("Stop", "mdi:stop-circle", {"action": "stop"}),
    }
    for d in LOOK_DIRECTIONS:
        out[f"look_{d}"] = (f"Camera {d}", f"mdi:pan-{d}", {"action": "look", "direction": d})
    return out


def discovery_payload(topics):
    """One device discovery message (HA 2024.11+): the device and all its entities."""
    uid = topics.device_id
    cmps = {}
    for key, (name, icon, _) in buttons().items():
        cmps[f"{uid}_{key}"] = {
            "p": "button", "unique_id": f"{uid}_{key}", "name": name, "icon": icon,
            "command_topic": topics.button(key), "payload_press": "PRESS",
        }
    cmps[f"{uid}_state"] = {
        "p": "sensor", "unique_id": f"{uid}_state", "name": "State", "icon": "mdi:robot",
        "device_class": "enum", "options": list(STATES),
        "state_topic": topics.state, "value_template": "{{ value_json.state }}",
        "json_attributes_topic": topics.state,
    }
    for s in SENSOR_NAMES:
        cmps[f"{uid}_distance_{s}"] = {
            "p": "sensor", "unique_id": f"{uid}_distance_{s}",
            "name": f"Distance {s.replace('_', ' ')}", "icon": "mdi:signal-distance-variant",
            "device_class": "distance", "unit_of_measurement": "cm", "state_class": "measurement",
            "suggested_display_precision": 0,
            "state_topic": topics.state, "value_template": f"{{{{ value_json.distances.{s} }}}}",
            "entity_category": "diagnostic",
        }
    cmps[f"{uid}_moving"] = {
        "p": "binary_sensor", "unique_id": f"{uid}_moving", "name": "Moving",
        "device_class": "moving", "state_topic": topics.state,
        "value_template": "{{ 'ON' if value_json.moving else 'OFF' }}",
    }
    cmps[f"{uid}_obstacle"] = {
        "p": "binary_sensor", "unique_id": f"{uid}_obstacle", "name": "Obstacle ahead",
        "icon": "mdi:wall", "state_topic": topics.state,
        "value_template": "{{ 'ON' if value_json.obstacle_ahead else 'OFF' }}",
    }
    cmps[f"{uid}_override"] = {
        "p": "binary_sensor", "unique_id": f"{uid}_override", "name": "Person driving",
        "icon": "mdi:account-arrow-right", "state_topic": topics.state,
        "value_template": "{{ 'ON' if value_json.override else 'OFF' }}",
    }
    cmps[f"{uid}_last_command"] = {
        "p": "sensor", "unique_id": f"{uid}_last_command", "name": "Last command",
        "icon": "mdi:console", "state_topic": topics.last_command,
        "value_template": "{{ value_json.summary }}", "json_attributes_topic": topics.last_command,
    }
    return {
        # short keys (dev, o, cmps, p) exactly as in the HA docs example for device discovery
        "dev": {
            "identifiers": [uid],
            "name": "Patrol Robot",
            "manufacturer": "DIY",
            "model": "Raspberry Pi 2 patrol robot",
            # "Visit" link on the device page in HA
            "configuration_url": config.ROBOT_PUBLIC_URL.rstrip("/") + "/joystick",
        },
        "o": {"name": "home-patrol-robot", "support_url": "https://github.com/A-Frau/home-patrol-robot"},
        "availability_topic": topics.availability,
        "cmps": cmps,
    }


# --- Bridge logic (no MQTT library needed here, so it can be tested without a broker) -----

class Bridge:
    """Turns MQTT messages into web app calls and web app status into MQTT messages.

    publish(topic, payload, retain=False) is the only way out; pass a fake one in tests.
    """

    def __init__(self, publish, api=None, topics=None):
        if config.AGENT_HEARTBEAT_S >= config.WATCHDOG_TIMEOUT_S / 2:
            raise ValueError("AGENT_HEARTBEAT_S must be well below WATCHDOG_TIMEOUT_S")
        self.publish = publish
        self.api = api or RobotClient()
        self.topics = topics or Topics()
        self._buttons = buttons()
        self._drive_lock = threading.Lock()      # one drive at a time
        self._stop_event = threading.Event()     # set = the running drive ends now
        self._drive_thread = None
        self._generation = 0                     # bumped by every new drive and every stop
        self.online = None

    # incoming ------------------------------------------------------------

    def subscriptions(self):
        return [self.topics.cmd, self.topics.button("+"), self.topics.ha_status]

    def on_connected(self):
        self.publish(self.topics.discovery, json.dumps(discovery_payload(self.topics)), retain=True)
        self.online = None                       # force the availability message again
        self.poll_status()

    def handle(self, topic, payload):
        """One incoming MQTT message. Never raises: errors go to the last_command topic."""
        text = payload.decode(errors="replace") if isinstance(payload, bytes) else str(payload)
        try:
            if topic == self.topics.ha_status:
                if text.strip() == "online":       # HA restarted: send discovery again
                    self.on_connected()
                return
            if topic == self.topics.cmd:
                cmd = json.loads(text)
                if not isinstance(cmd, dict):
                    raise ValueError("command must be a JSON object")
            elif topic.startswith(self.topics.base + "/button/"):
                key = topic.rsplit("/", 1)[1]
                if key not in self._buttons:
                    raise ValueError(f"unknown button {key}")
                cmd = dict(self._buttons[key][2])
            else:
                return
            self.run(cmd)
        except (ValueError, json.JSONDecodeError) as exc:
            self.report({"action": "invalid", "ok": False, "summary": f"invalid command: {exc}"})

    def run(self, cmd):
        action = cmd.get("action")
        if action == "stop":
            self.stop()
        elif action == "drive":
            direction = cmd.get("direction")
            if direction not in DRIVE_DIRECTIONS:
                raise ValueError(f"direction must be one of {', '.join(DRIVE_DIRECTIONS)}")
            seconds = float(cmd.get("seconds", config.MQTT_BUTTON_DRIVE_S))
            if not 0 < seconds <= config.MQTT_MAX_DRIVE_S:
                raise ValueError(f"seconds must be > 0 and <= {config.MQTT_MAX_DRIVE_S}")
            self.start_drive(direction, seconds)
        elif action == "look":
            direction = cmd.get("direction")
            if direction not in LOOK_DIRECTIONS:
                raise ValueError(f"direction must be one of {', '.join(LOOK_DIRECTIONS)}")
            self.look(direction)
        else:
            raise ValueError("action must be drive, stop or look")

    # actions ---------------------------------------------------------------

    def start_drive(self, direction, seconds):
        """Drive in a background thread (the MQTT loop must stay free for a stop)."""
        self._generation += 1                  # a new drive replaces the running one
        self._stop_event.set()
        t = threading.Thread(target=self.drive, args=(direction, seconds, self._generation), daemon=True)
        self._drive_thread = t
        t.start()
        return t

    def drive(self, direction, seconds, generation=None):
        """Same pattern as the MCP server: re-send every AGENT_HEARTBEAT_S, stop at the end."""
        with self._drive_lock:
            if generation is not None and generation != self._generation:
                return None                    # a stop or a newer drive came in meanwhile
            self._stop_event.clear()
            start = time.monotonic()
            last_ok = None
            stopped_by = None
            try:
                while True:
                    if self._stop_event.is_set():
                        stopped_by = "stop"
                        break
                    try:
                        reply = self.api.post_json("/api/drive", {"direction": direction})
                    except RobotHTTPError as exc:
                        stopped_by = str(exc.detail) if exc.status == 409 else f"error: {exc}"
                        break
                    except RobotUnreachable as exc:
                        stopped_by = f"error: {exc}"
                        break
                    now = time.monotonic()
                    if last_ok is not None and now - last_ok > config.WATCHDOG_TIMEOUT_S:
                        stopped_by = "watchdog (connection too slow)"
                        break
                    if not reply.get("ok"):
                        stopped_by = reply.get("blocked") or "refused"
                        break
                    last_ok = now
                    remaining = seconds - (now - start)
                    if remaining <= 0:
                        break
                    self._stop_event.wait(min(config.AGENT_HEARTBEAT_S, remaining))
            finally:
                stop_ok = self._send_stop()
            driven = round(time.monotonic() - start, 2)
            result = {
                "action": "drive", "direction": direction, "requested_s": seconds, "driven_s": driven,
                "ok": stopped_by is None, "stopped_by": stopped_by, "stop_confirmed": stop_ok,
                "summary": f"{direction} {driven} s" + (f", stopped: {stopped_by}" if stopped_by else ""),
            }
            self.report(result)
            return result

    def stop(self):
        self._generation += 1
        self._stop_event.set()
        ok = self._send_stop()
        self.report({"action": "stop", "ok": ok,
                     "summary": "stopped" if ok else "stop not confirmed (watchdog stops the robot within 1 s)"})
        return ok

    def look(self, direction):
        try:
            self.api.post_json("/api/look", {"direction": direction})
            result = {"action": "look", "direction": direction, "ok": True, "summary": f"camera {direction}"}
        except RobotHTTPError as exc:
            result = {"action": "look", "direction": direction, "ok": False, "summary": f"camera: {exc.detail}"}
        except RobotUnreachable as exc:
            result = {"action": "look", "direction": direction, "ok": False, "summary": str(exc)}
        self.report(result)
        return result

    # outgoing --------------------------------------------------------------

    def report(self, result):
        result["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        log.info("command: %s", result["summary"])
        self.publish(self.topics.last_command, json.dumps(result), retain=True)

    def poll_status(self):
        try:
            status = self.api.get_json("/api/status")
        except (RobotUnreachable, RobotHTTPError) as exc:
            self._set_online(False, str(exc))
            return None
        self._set_online(True)
        payload = self.state_payload(status)
        self.publish(self.topics.state, json.dumps(payload), retain=False)
        return payload

    @staticmethod
    def state_payload(status):
        distances = status.get("distances_cm") or {}
        distances = {s: (round(distances[s]) if distances.get(s) is not None else None) for s in SENSOR_NAMES}
        front = [distances[s] for s in FRONT_SENSORS if distances[s] is not None]
        override = bool((status.get("override") or {}).get("active"))
        if status.get("blocked"):
            state = "blocked"
        elif override:
            state = "override"
        elif status.get("moving"):
            state = "moving"
        else:
            state = "idle"
        return {
            "state": state,
            "moving": bool(status.get("moving")),
            "blocked": status.get("blocked"),
            "override": override,
            "distances": distances,
            "obstacle_ahead": bool(front) and min(front) < config.MQTT_OBSTACLE_CM,
            "sensors_enabled": bool(status.get("sensors_enabled")),
            "camera": bool(status.get("camera")),
            "mock": bool(status.get("mock")),
        }

    def _set_online(self, online, reason=None):
        if online != self.online:
            self.online = online
            self.publish(self.topics.availability, "online" if online else "offline", retain=True)
            if online:
                log.info("robot web app reachable at %s", self.api.base_url)
            else:
                log.warning("robot offline: %s", reason)

    def _send_stop(self):
        try:
            return bool(self.api.post_json("/api/drive", {"direction": "stop"}).get("ok"))
        except Exception:
            return False


# --- MQTT connection (paho-mqtt 1.6 from apt on Bookworm, or 2.x) --------------------------

def make_client(client_id):
    import paho.mqtt.client as mqtt

    try:
        return mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
    except AttributeError:  # paho-mqtt 1.x
        return mqtt.Client(client_id=client_id)


def run():
    topics = Topics()
    client = make_client(f"{topics.device_id}-bridge")
    if config.MQTT_USER:
        client.username_pw_set(config.MQTT_USER, config.MQTT_PASSWORD)
    # broker marks the robot offline if the bridge dies or loses WiFi
    client.will_set(topics.availability, "offline", retain=True)

    def publish(topic, payload, retain=False):
        client.publish(topic, payload, qos=1, retain=retain)

    bridge = Bridge(publish, topics=topics)

    def on_connect(c, userdata, flags, rc, *props):
        if getattr(rc, "is_failure", rc != 0):
            log.error("MQTT connect refused: %s (check MQTT_USER / MQTT_PASSWORD)", rc)
            return
        log.info("connected to MQTT broker %s:%s", config.MQTT_HOST, config.MQTT_PORT)
        for t in bridge.subscriptions():
            c.subscribe(t, qos=1)
        bridge.on_connected()

    def on_message(c, userdata, msg):
        bridge.handle(msg.topic, msg.payload)

    client.on_connect = on_connect
    client.on_message = on_message
    client.reconnect_delay_set(min_delay=1, max_delay=30)
    client.connect_async(config.MQTT_HOST, config.MQTT_PORT, keepalive=30)
    client.loop_start()
    log.info("bridge started: robot %s, broker %s:%s", bridge.api.base_url, config.MQTT_HOST, config.MQTT_PORT)
    try:
        while True:
            if client.is_connected():
                bridge.poll_status()
            time.sleep(config.MQTT_STATUS_INTERVAL_S)
    except KeyboardInterrupt:
        pass
    finally:
        bridge.stop()
        client.publish(topics.availability, "offline", qos=1, retain=True)
        client.loop_stop()
        client.disconnect()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Home Assistant MQTT bridge for the patrol robot")
    parser.add_argument("--print-discovery", action="store_true",
                        help="print the discovery topic and message, then exit (no broker needed)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s",
                        stream=sys.stderr)
    if args.print_discovery:
        topics = Topics()
        print(topics.discovery)
        print(json.dumps(discovery_payload(topics), indent=2))
        return
    run()


if __name__ == "__main__":
    main()
