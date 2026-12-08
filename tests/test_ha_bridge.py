"""Tests for the Home Assistant MQTT bridge (ha/mqtt_bridge.py) and the joystick drive.

No broker and no hardware needed: the bridge's publish() is a fake, and the end-to-end
tests run the real web app on mock pins.

Run from the repo root:  python -m unittest discover -s tests -v
"""

import json
import os
import threading
import time
import unittest

os.environ["ROBOT_MOCK"] = "1"

from ha.mqtt_bridge import (  # noqa: E402
    Bridge,
    RobotClient,
    RobotHTTPError,
    RobotUnreachable,
    Topics,
    buttons,
    discovery_payload,
)
from robot import config  # noqa: E402
from robot.motors import Motors, mix_joystick  # noqa: E402
from robot.sensors import MockUltrasonicSensor, Sensors  # noqa: E402


class FakePublish:
    def __init__(self):
        self.messages = []           # (topic, payload, retain)

    def __call__(self, topic, payload, retain=False):
        self.messages.append((topic, payload, retain))

    def last(self, topic):
        for t, p, _ in reversed(self.messages):
            if t == topic:
                return p
        return None


class FakeAPI:
    """In-process stand-in for the web app's HTTP API."""

    base_url = "http://fake"

    def __init__(self):
        self.calls = []
        self.drive_reply = {"ok": True, "blocked": None}
        self.drive_error = None
        self.look_error = None
        self.unreachable = False
        self.status = {"moving": False, "blocked": None, "sensors_enabled": True,
                       "distances_cm": {"front": 120.4, "front_left": 25.0, "front_right": None, "rear": 80.0},
                       "override": {"active": False}, "camera": True, "mock": True}
        self.lock = threading.Lock()

    def get_json(self, path):
        if self.unreachable:
            raise RobotUnreachable("down")
        return dict(self.status)

    def post_json(self, path, body):
        with self.lock:
            self.calls.append((time.monotonic(), path, body))
        if self.unreachable:
            raise RobotUnreachable("down")
        if path == "/api/look":
            if self.look_error:
                raise self.look_error
            return {"ok": True}
        if body["direction"] == "stop":
            return {"ok": True}
        if self.drive_error:
            raise self.drive_error
        return dict(self.drive_reply)

    def drives(self, direction=None):
        return [c for c in self.calls if c[1] == "/api/drive" and (direction is None or c[2]["direction"] == direction)]


class DiscoveryTest(unittest.TestCase):
    def test_device_discovery_message(self):
        topics = Topics(base="bot", device_id="bot1", prefix="homeassistant")
        payload = discovery_payload(topics)
        self.assertEqual(topics.discovery, "homeassistant/device/bot1/config")
        self.assertEqual(payload["dev"]["identifiers"], ["bot1"])
        self.assertIn("name", payload["o"])                   # origin is required by HA
        self.assertEqual(payload["availability_topic"], "bot/availability")
        cmps = payload["cmps"]
        ids = [c["unique_id"] for c in cmps.values()]
        self.assertEqual(len(ids), len(set(ids)))
        for key in ("forward", "backward", "turn_left", "turn_right", "stop", "look_up"):
            self.assertEqual(cmps[f"bot1_{key}"]["p"], "button")
            self.assertEqual(cmps[f"bot1_{key}"]["command_topic"], f"bot/button/{key}")
        self.assertEqual(cmps["bot1_distance_rear"]["unit_of_measurement"], "cm")
        self.assertEqual(cmps["bot1_state"]["options"], ["idle", "moving", "blocked", "override"])
        json.dumps(payload)                                    # serialisable

    def test_state_payload(self):
        api = FakeAPI()
        out = Bridge.state_payload(api.status)
        self.assertEqual(out["distances"], {"front": 120, "front_left": 25, "front_right": None, "rear": 80})
        self.assertTrue(out["obstacle_ahead"])                 # front_left 25 < 30
        self.assertEqual(out["state"], "idle")
        self.assertEqual(Bridge.state_payload({**api.status, "moving": True})["state"], "moving")
        self.assertEqual(Bridge.state_payload({**api.status, "blocked": "rear obstacle"})["state"], "blocked")
        self.assertEqual(Bridge.state_payload({**api.status, "override": {"active": True}})["state"], "override")
        none = Bridge.state_payload({"distances_cm": None, "sensors_enabled": False})
        self.assertFalse(none["obstacle_ahead"])
        self.assertIsNone(none["distances"]["front"])


class BridgeTest(unittest.TestCase):
    def setUp(self):
        self.pub = FakePublish()
        self.api = FakeAPI()
        self.topics = Topics(base="bot", device_id="bot1", prefix="homeassistant")
        self.bridge = Bridge(self.pub, api=self.api, topics=self.topics)

    def last_command(self):
        return json.loads(self.pub.last("bot/last_command"))

    def wait_drive(self):
        t = self.bridge._drive_thread
        if t:
            t.join(timeout=5)

    def test_connect_publishes_discovery_availability_and_state(self):
        self.bridge.on_connected()
        topics = [m[0] for m in self.pub.messages]
        self.assertEqual(topics[0], "homeassistant/device/bot1/config")
        self.assertTrue(self.pub.messages[0][2])               # retained
        self.assertEqual(self.pub.last("bot/availability"), "online")
        self.assertEqual(json.loads(self.pub.last("bot/state"))["distances"]["rear"], 80)

    def test_offline_when_web_app_down(self):
        self.bridge.poll_status()
        self.api.unreachable = True
        self.bridge.poll_status()
        self.assertEqual(self.pub.last("bot/availability"), "offline")
        n = len(self.pub.messages)
        self.bridge.poll_status()
        self.assertEqual(len(self.pub.messages), n)            # availability sent only on change

    def test_ha_restart_resends_discovery(self):
        self.bridge.handle("homeassistant/status", b"online")
        self.assertIsNotNone(self.pub.last("homeassistant/device/bot1/config"))

    def test_button_drives_for_button_time_with_heartbeat_then_stops(self):
        old = config.MQTT_BUTTON_DRIVE_S
        config.MQTT_BUTTON_DRIVE_S = 0.5
        try:
            self.bridge.handle("bot/button/forward", b"PRESS")
            self.wait_drive()
        finally:
            config.MQTT_BUTTON_DRIVE_S = old
        forwards = self.api.drives("forward")
        self.assertGreaterEqual(len(forwards), 3)
        gaps = [b[0] - a[0] for a, b in zip(forwards, forwards[1:])]
        self.assertLess(max(gaps), config.WATCHDOG_TIMEOUT_S / 2)
        self.assertEqual(self.api.calls[-1][2], {"direction": "stop"})
        result = self.last_command()
        self.assertTrue(result["ok"])
        self.assertEqual(result["direction"], "forward")

    def test_cmd_topic_drive_and_limits(self):
        self.bridge.handle("bot/cmd", json.dumps({"action": "drive", "direction": "left", "seconds": 0.3}))
        self.wait_drive()
        self.assertTrue(self.api.drives("left"))
        self.bridge.handle("bot/cmd", json.dumps({"action": "drive", "direction": "left",
                                                  "seconds": config.MQTT_MAX_DRIVE_S + 1}))
        self.assertIn("invalid", self.last_command()["summary"])
        self.bridge.handle("bot/cmd", json.dumps({"action": "drive", "direction": "up"}))
        self.assertFalse(self.last_command()["ok"])
        self.bridge.handle("bot/cmd", b"not json")
        self.assertIn("invalid", self.last_command()["summary"])
        self.bridge.handle("bot/button/self_destruct", b"PRESS")
        self.assertIn("unknown button", self.last_command()["summary"])

    def test_stop_interrupts_running_drive(self):
        self.bridge.handle("bot/cmd", json.dumps({"action": "drive", "direction": "forward", "seconds": 3}))
        time.sleep(0.3)
        started = time.monotonic()
        self.bridge.handle("bot/button/stop", b"PRESS")
        self.wait_drive()
        self.assertLess(time.monotonic() - started, 0.5)
        drive_result = [json.loads(p) for t, p, _ in self.pub.messages
                        if t == "bot/last_command" and json.loads(p)["action"] == "drive"][-1]
        self.assertEqual(drive_result["stopped_by"], "stop")
        self.assertEqual(self.api.calls[-1][2], {"direction": "stop"})

    def test_stop_also_cancels_a_drive_waiting_to_start(self):
        with self.bridge._drive_lock:                         # pretend a drive is running
            t = self.bridge.start_drive("forward", 1.0)
            self.bridge.stop()
        t.join(timeout=2)
        self.assertEqual(self.api.drives("forward"), [])

    def test_blocked_and_override_end_the_drive(self):
        self.api.drive_reply = {"ok": False, "blocked": "rear obstacle"}
        self.bridge.handle("bot/button/backward", b"PRESS")
        self.wait_drive()
        self.assertEqual(self.last_command()["stopped_by"], "rear obstacle")
        self.api.drive_error = RobotHTTPError(409, "human override")
        self.bridge.handle("bot/button/forward", b"PRESS")
        self.wait_drive()
        self.assertEqual(self.last_command()["stopped_by"], "human override")
        self.assertEqual(len(self.api.drives("forward")), 1)

    def test_look(self):
        self.bridge.handle("bot/button/look_left", b"PRESS")
        self.assertTrue(self.last_command()["ok"])
        self.api.look_error = RobotHTTPError(501, "This camera has no pan/tilt")
        self.bridge.handle("bot/cmd", json.dumps({"action": "look", "direction": "up"}))
        self.assertFalse(self.last_command()["ok"])
        self.assertIn("pan/tilt", self.last_command()["summary"])

    def test_every_button_maps_to_a_valid_command(self):
        for key, (_, _, cmd) in buttons().items():
            self.bridge.run(dict(cmd, seconds=0.05) if cmd["action"] == "drive" else cmd)
            self.wait_drive()
            self.assertTrue(self.last_command()["ok"], key)

    def test_bridge_imports_no_hardware(self):
        import ast
        from pathlib import Path

        src = Path(__file__).resolve().parent.parent / "ha" / "mqtt_bridge.py"
        names = set()
        for node in ast.walk(ast.parse(src.read_text())):
            if isinstance(node, ast.Import):
                names.update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                names.add(node.module)
        for bad in ("robot.motors", "robot.sensors", "robot.camera", "gpiozero"):
            self.assertNotIn(bad, names)


class JoystickMixTest(unittest.TestCase):
    def test_mix(self):
        m = config.JOYSTICK_MAX_SPEED
        self.assertEqual(mix_joystick(0, 0), (0, 0))
        self.assertEqual(mix_joystick(0.05, -0.05), (0, 0))            # dead zone
        self.assertEqual(mix_joystick(0, 1), (m, m))
        self.assertEqual(mix_joystick(0, -1), (-m, -m))
        left, right = mix_joystick(1, 0)                                # spin right
        self.assertGreater(left, 0)
        self.assertLess(right, 0)
        left, right = mix_joystick(0.5, 1)                              # curve right
        self.assertEqual(left, m)
        self.assertLess(right, left)
        self.assertGreater(right, 0)
        self.assertEqual(mix_joystick(5, 5), mix_joystick(1, 1))        # clamped


class JoystickMotorsTest(unittest.TestCase):
    def setUp(self):
        mocks = {name: MockUltrasonicSensor(name) for name in config.ULTRASONIC_SENSORS}
        self.rear = mocks["rear"]
        self.sensors = Sensors(sensors=mocks, start=False)
        self.sensors.read_all()
        self.motors = Motors(sensors=self.sensors)

    def tearDown(self):
        self.motors.close()

    def test_analog_forward_and_reverse_block(self):
        self.assertTrue(self.motors.drive_analog(0, 0.5))
        self.assertTrue(self.motors.moving)
        self.rear.distance_cm = config.REAR_STOP_CM - 1
        self.sensors.read_all()
        self.assertTrue(self.motors.drive_analog(0.3, 0.5))            # forward still fine
        self.assertTrue(self.motors.drive_analog(1, 0))                 # spin on the spot fine
        self.assertFalse(self.motors.drive_analog(0, -0.5))            # reversing refused
        self.assertEqual(self.motors.blocked, "rear obstacle")
        self.assertEqual(self.motors.wheel_speeds, (0.0, 0.0))

    def test_running_analog_reverse_stops_when_obstacle_appears(self):
        self.assertTrue(self.motors.drive_analog(0.2, -0.6))
        self.rear.distance_cm = 10.0
        self.sensors.read_all()
        time.sleep(0.2)
        self.assertFalse(self.motors.moving)

    def test_watchdog_stops_analog(self):
        old = config.WATCHDOG_TIMEOUT_S
        config.WATCHDOG_TIMEOUT_S = 0.2
        try:
            self.motors.drive_analog(0, 1)
            time.sleep(0.4)
            self.assertFalse(self.motors.moving)
        finally:
            config.WATCHDOG_TIMEOUT_S = old


class AgainstRealWebAppTest(unittest.TestCase):
    """End to end on mock pins: bridge -> HTTP -> web app, and joystick WebSocket -> web app."""

    def setUp(self):
        import uvicorn

        from robot.web import app as webapp

        class NoCamera:
            available = False
            pan_tilt = None

            def close(self):
                pass

        mocks = {name: MockUltrasonicSensor(name) for name in config.ULTRASONIC_SENSORS}
        self.rear = mocks["rear"]
        sensors = Sensors(sensors=mocks, start=True)
        time.sleep(0.15)
        self.webapp = webapp
        webapp.hw.update(sensors=sensors, motors=Motors(sensors=sensors), camera=NoCamera())
        webapp.override.clear()
        self.server = uvicorn.Server(uvicorn.Config(webapp.app, host="127.0.0.1", port=0, log_level="warning"))
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        while not self.server.started:
            time.sleep(0.02)
        self.port = self.server.servers[0].sockets[0].getsockname()[1]
        self.pub = FakePublish()
        self.bridge = Bridge(self.pub, api=RobotClient(f"http://127.0.0.1:{self.port}"),
                             topics=Topics(base="bot", device_id="bot1"))

    def tearDown(self):
        self.webapp.override.clear()
        self.server.should_exit = True
        self.thread.join(timeout=10)
        self.webapp.hw.clear()

    def test_bridge_drives_real_web_app(self):
        motors = self.webapp.hw["motors"]
        t = self.bridge.start_drive("forward", 0.6)
        time.sleep(0.3)
        self.assertTrue(motors.moving)
        t.join(timeout=3)
        self.assertFalse(motors.moving)
        state = self.bridge.poll_status()
        self.assertEqual(state["state"], "idle")
        self.assertEqual(self.pub.last("bot/availability"), "online")

    def test_rear_block_reaches_ha(self):
        self.rear.distance_cm = 5.0
        time.sleep(0.3)
        result = self.bridge.drive("backward", 0.5)
        self.assertEqual(result["stopped_by"], "rear obstacle")

    def test_joystick_websocket(self):
        try:
            from websockets.sync.client import connect
        except ImportError:
            self.skipTest("websockets not installed")
        motors = self.webapp.hw["motors"]
        with connect(f"ws://127.0.0.1:{self.port}/ws/drive") as ws:
            ws.send(json.dumps({"x": 0, "y": 0.5}))
            reply = json.loads(ws.recv(timeout=2))
            self.assertTrue(reply["ok"])
            self.assertGreater(reply["left"], 0)
            self.assertTrue(motors.moving)
            # a person on the joystick locks out HA / the agent
            self.assertTrue(self.webapp.override.active())
            self.assertEqual(self.bridge.drive("forward", 0.3)["stopped_by"], "human override")
            ws.send("garbage")
            self.assertFalse(json.loads(ws.recv(timeout=2))["ok"])
            self.assertFalse(motors.moving)                       # bad message = stop
            ws.send(json.dumps({"x": 0, "y": 0.5}))
            ws.recv(timeout=2)
            self.assertTrue(motors.moving)
        time.sleep(0.3)
        self.assertFalse(motors.moving)                           # connection closed = stop


if __name__ == "__main__":
    unittest.main()
