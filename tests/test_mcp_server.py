"""Tests for the MCP server (agent/mcp_server.py), through a real MCP client.

The robot's HTTP API is mocked by a small fake web server (FakeRobotAPI) for the tool
behaviour, plus one end-to-end test against the real web app on mock pins.

Run from the repo root:  python -m unittest discover -s tests -v
Skipped if the MCP SDK is not installed (pip install "mcp>=2.3,<3").
"""

import asyncio
import json
import os
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

os.environ["ROBOT_MOCK"] = "1"

from robot import config  # noqa: E402

try:
    from mcp import Client

    from agent.mcp_server import Robot, RobotAPI, create_server
except ImportError:  # SDK missing (e.g. on the Pi before installing it)
    Client = None

JPEG = b"\xff\xd8\xff\xe0fake-jpeg\xff\xd9"
SERVER_SOURCE = Path(__file__).resolve().parent.parent / "agent" / "mcp_server.py"


def as_dict(result):
    """Tool result as a dict (the server returns it as JSON text)."""
    return json.loads(next(c.text for c in result.content if c.type == "text"))


class FakeRobotAPI:
    """Stands in for robot/web/app.py: same endpoints, same rear-block rule, records requests."""

    def __init__(self):
        self.rear_cm = 100.0
        self.moving = False
        self.blocked = None
        self.drive_delay_s = 0.0
        self.look_status = 200
        self.override = False                # simulate an active human override (409)
        self.sources = []                    # X-Robot-Source header of every request
        self.drives = []                     # (time, direction)
        api = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self, status, body, ctype="application/json", headers=None):
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                api.sources.append(self.headers.get("X-Robot-Source"))
                if self.path == "/api/status":
                    self.reply(200, api.status())
                elif self.path == "/api/photo":
                    self.reply(200, JPEG, "image/jpeg", {"X-Mock-Photo": "1"})
                else:
                    self.reply(404, {"detail": "Not Found"})

            def do_POST(self):
                api.sources.append(self.headers.get("X-Robot-Source"))
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.path == "/api/drive":
                    if api.override and body["direction"] != "stop":
                        self.reply(409, {"detail": "human override"})
                    else:
                        self.reply(200, api.drive(body["direction"]))
                elif self.path == "/api/look":
                    if api.look_status == 200:
                        self.reply(200, {"ok": True, "direction": body["direction"]})
                    else:
                        self.reply(api.look_status, {"detail": "This camera has no pan/tilt"})
                else:
                    self.reply(404, {"detail": "Not Found"})

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.closed = False

    def drive(self, direction):
        if direction != "stop":
            time.sleep(self.drive_delay_s)
        self.drives.append((time.monotonic(), direction))
        if direction == "backward" and self.rear_cm < config.REAR_STOP_CM:
            self.moving, self.blocked = False, "rear obstacle"
            return {"ok": False, "direction": direction, "blocked": self.blocked}
        self.moving, self.blocked = direction != "stop", None
        return {"ok": True, "direction": direction, "blocked": None}

    def status(self):
        distances = {name: 100.0 for name in config.ULTRASONIC_SENSORS}
        distances["rear"] = self.rear_cm
        return {"moving": self.moving, "blocked": self.blocked, "distances_cm": distances,
                "sensors_enabled": True, "rear_clear": self.rear_cm >= config.REAR_STOP_CM,
                "rear_stop_cm": config.REAR_STOP_CM, "watchdog_timeout_s": config.WATCHDOG_TIMEOUT_S,
                "camera": False, "camera_source": "pi", "pan_tilt": False, "mock": True}

    def directions(self):
        return [d for _, d in self.drives]

    def close(self):
        if not self.closed:
            self.closed = True
            self.httpd.shutdown()
            self.httpd.server_close()


@unittest.skipIf(Client is None, "MCP SDK not installed")
class McpServerTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_photo_dir = config.PHOTO_DIR
        config.PHOTO_DIR = str(Path(self.tmp.name) / "photos")
        self.log_file = Path(self.tmp.name) / "tools.jsonl"
        self.fake = FakeRobotAPI()
        self.robot = Robot(api=RobotAPI(self.fake.url), log_file=self.log_file)
        self.server = create_server(self.robot)

    def tearDown(self):
        self.fake.close()
        config.PHOTO_DIR = self.old_photo_dir
        self.tmp.cleanup()

    async def call(self, tool, args=None):
        async with Client(self.server) as client:
            return await client.call_tool(tool, args or {})

    def log_entries(self):
        return [json.loads(line) for line in self.log_file.read_text().splitlines()]

    # --- tools exist, no direct hardware access ---

    async def test_lists_the_six_tools(self):
        async with Client(self.server) as client:
            tools = {t.name for t in (await client.list_tools()).tools}
        self.assertEqual(tools, {"drive", "stop", "look", "take_photo", "read_sensors", "get_status"})

    def test_server_does_not_touch_the_hardware(self):
        source = SERVER_SOURCE.read_text()
        for name in ("robot.motors", "robot.sensors", "robot.camera", "robot.tapo", "gpiozero"):
            self.assertNotIn(name, source, "the MCP server must go through the web app's HTTP API")

    # --- drive and safety ---

    async def test_drive_runs_then_stops(self):
        result = await self.call("drive", {"direction": "forward", "duration_s": 0.5})
        self.assertFalse(result.is_error)
        data = as_dict(result)
        self.assertTrue(data["completed"])
        self.assertTrue(data["stop_confirmed"])
        self.assertGreaterEqual(data["driven_s"], 0.45)
        dirs = self.fake.directions()
        self.assertEqual(dirs[-1], "stop")
        self.assertGreaterEqual(dirs.count("forward"), 2, "heartbeat: command must be re-sent")
        self.assertFalse(self.fake.moving)

    async def test_drive_longer_than_limit_is_refused(self):
        result = await self.call("drive", {"direction": "forward", "duration_s": config.AGENT_MAX_DRIVE_S + 0.5})
        self.assertTrue(result.is_error)
        self.assertEqual(self.fake.drives, [], "no command may reach the robot")

    async def test_drive_rejects_unknown_direction(self):
        result = await self.call("drive", {"direction": "sideways", "duration_s": 0.5})
        self.assertTrue(result.is_error)
        self.assertEqual(self.fake.drives, [])

    async def test_reverse_blocked_by_rear_obstacle(self):
        self.fake.rear_cm = config.REAR_STOP_CM - 5
        data = as_dict(await self.call("drive", {"direction": "backward", "duration_s": 1.0}))
        self.assertFalse(data["completed"])
        self.assertEqual(data["stopped_by"], "rear obstacle")
        self.assertLess(data["driven_s"], 0.2)
        self.assertEqual(self.fake.directions(), ["backward", "stop"])

    async def test_reverse_stops_when_obstacle_appears(self):
        task = asyncio.create_task(self.call("drive", {"direction": "backward", "duration_s": 2.0}))
        await asyncio.sleep(0.5)
        self.assertTrue(self.fake.moving)
        self.fake.rear_cm = 10.0
        data = as_dict(await task)
        self.assertEqual(data["stopped_by"], "rear obstacle")
        self.assertLess(data["driven_s"], 1.0)
        self.assertFalse(self.fake.moving)

    async def test_stop_interrupts_drive(self):
        async with Client(self.server) as client:
            task = asyncio.create_task(client.call_tool("drive", {"direction": "forward", "duration_s": 2.0}))
            await asyncio.sleep(0.4)
            self.assertTrue(self.fake.moving)
            stop = await client.call_tool("stop", {})
            self.assertFalse(stop.is_error)
            data = as_dict(await task)
        self.assertEqual(data["stopped_by"], "stop tool")
        self.assertLess(data["driven_s"], 1.0)
        self.assertEqual(self.fake.directions()[-1], "stop", "drive must not restart after stop")
        self.assertFalse(self.fake.moving)

    async def test_cancelled_drive_still_stops(self):
        task = asyncio.create_task(self.robot.drive("forward", 2.0))
        await asyncio.sleep(0.3)
        self.assertTrue(self.fake.moving)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(self.fake.directions()[-1], "stop")
        self.assertFalse(self.fake.moving)

    async def test_heartbeat_well_below_watchdog(self):
        self.assertLess(config.AGENT_HEARTBEAT_S, config.WATCHDOG_TIMEOUT_S / 2)
        await self.call("drive", {"direction": "left", "duration_s": 1.2})
        times = [t for t, d in self.fake.drives if d == "left"]
        gaps = [b - a for a, b in zip(times, times[1:])]
        self.assertTrue(gaps)
        self.assertLess(max(gaps), config.WATCHDOG_TIMEOUT_S / 2)

    async def test_slow_connection_ends_drive_instead_of_restarting(self):
        # A heartbeat slower than the watchdog: the robot may have stopped, do not restart it
        old = config.WATCHDOG_TIMEOUT_S
        config.WATCHDOG_TIMEOUT_S = 0.3
        try:
            task = asyncio.create_task(self.call("drive", {"direction": "forward", "duration_s": 2.0}))
            await asyncio.sleep(0.3)
            self.fake.drive_delay_s = 0.5
            data = as_dict(await task)
        finally:
            config.WATCHDOG_TIMEOUT_S = old
        self.assertEqual(data["stopped_by"], "watchdog (connection too slow)")
        self.assertEqual(self.fake.directions()[-1], "stop")

    async def test_robot_unreachable(self):
        self.fake.close()
        result = await self.call("drive", {"direction": "forward", "duration_s": 0.5})
        self.assertTrue(result.is_error)
        self.assertIn("not reachable", result.content[0].text)
        result = await self.call("stop")
        self.assertTrue(result.is_error)
        self.assertIn("watchdog", result.content[0].text)

    async def test_human_override_ends_drive(self):
        task = asyncio.create_task(self.call("drive", {"direction": "forward", "duration_s": 2.0}))
        await asyncio.sleep(0.4)
        self.fake.override = True            # a person pressed stop on the phone
        self.fake.drive("stop")
        data = as_dict(await task)
        self.assertEqual(data["stopped_by"], "human override")
        self.assertFalse(data["completed"])
        self.assertLess(data["driven_s"], 1.0)
        self.assertFalse(self.fake.moving)
        entry = self.log_entries()[-1]
        self.assertTrue(entry["ok"])
        self.assertEqual(entry["result"]["stopped_by"], "human override")

    async def test_agent_header_on_every_request(self):
        await self.call("drive", {"direction": "forward", "duration_s": 0.2})
        await self.call("read_sensors")
        await self.call("take_photo")
        self.assertTrue(self.fake.sources)
        self.assertEqual(set(self.fake.sources), {"agent"})

    # --- other tools ---

    async def test_read_sensors(self):
        self.fake.rear_cm = 42.0
        data = as_dict(await self.call("read_sensors"))
        self.assertEqual(data["distances_cm"]["rear"], 42.0)
        self.assertTrue(data["rear_clear"])
        self.assertEqual(set(data["distances_cm"]), set(config.ULTRASONIC_SENSORS))

    async def test_get_status(self):
        await self.call("drive", {"direction": "right", "duration_s": 0.2})
        data = as_dict(await self.call("get_status"))
        self.assertFalse(data["moving"])
        self.assertEqual(data["last_drive"]["direction"], "right")
        self.assertEqual(data["robot_url"], self.fake.url)

    async def test_look(self):
        data = as_dict(await self.call("look", {"direction": "left"}))
        self.assertTrue(data["ok"])
        self.fake.look_status = 501
        result = await self.call("look", {"direction": "up"})
        self.assertTrue(result.is_error)
        self.assertIn("no pan/tilt", result.content[0].text)

    async def test_take_photo_returns_and_saves_image(self):
        result = await self.call("take_photo")
        self.assertFalse(result.is_error)
        self.assertIn("image", [c.type for c in result.content])
        info = as_dict(result)
        self.assertTrue(info["mock"])
        self.assertEqual(Path(info["path"]).read_bytes(), JPEG)

    # --- logging ---

    async def test_every_call_is_logged(self):
        await self.call("read_sensors")
        await self.call("drive", {"direction": "forward", "duration_s": 0.2})
        await self.call("drive", {"direction": "forward", "duration_s": 9})      # refused
        await self.call("take_photo")
        entries = self.log_entries()
        self.assertEqual([e["tool"] for e in entries], ["read_sensors", "drive", "drive", "take_photo"])
        for e in entries:
            self.assertRegex(e["ts"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}")
            self.assertIn("result", e)
        self.assertTrue(entries[1]["ok"])
        self.assertTrue(entries[1]["result"]["completed"])
        self.assertFalse(entries[2]["ok"])
        self.assertIn("duration_s", entries[2]["result"])
        self.assertNotIn("fake-jpeg", json.dumps(entries[3]))      # no image bytes in the log


@unittest.skipIf(Client is None, "MCP SDK not installed")
class McpAgainstRealWebAppTest(unittest.IsolatedAsyncioTestCase):
    """End to end: MCP tools -> HTTP -> real web app -> Motors safety layer (mock pins)."""

    def setUp(self):
        import uvicorn

        from robot.motors import Motors
        from robot.sensors import MockUltrasonicSensor, Sensors
        from robot.web import app as webapp

        class NoCamera:
            available = False
            pan_tilt = None

            def close(self):
                pass

        self.tmp = tempfile.TemporaryDirectory()
        self.old_photo_dir = config.PHOTO_DIR
        config.PHOTO_DIR = str(Path(self.tmp.name) / "photos")
        mocks = {name: MockUltrasonicSensor(name) for name in config.ULTRASONIC_SENSORS}
        self.rear = mocks["rear"]
        sensors = Sensors(sensors=mocks, start=True)
        time.sleep(0.15)
        self.webapp = webapp
        webapp.hw.update(sensors=sensors, motors=Motors(sensors=sensors), camera=NoCamera())
        self.uvicorn = uvicorn.Server(uvicorn.Config(webapp.app, host="127.0.0.1", port=0, log_level="warning"))
        self.thread = threading.Thread(target=self.uvicorn.run, daemon=True)
        self.thread.start()
        while not self.uvicorn.started:
            time.sleep(0.02)
        port = self.uvicorn.servers[0].sockets[0].getsockname()[1]
        self.url = f"http://127.0.0.1:{port}"
        self.log_file = Path(self.tmp.name) / "t.jsonl"
        self.robot = Robot(api=RobotAPI(self.url), log_file=self.log_file)
        self.server = create_server(self.robot)
        webapp.override.clear()
        self.old_hold = config.OVERRIDE_HOLD_S

    def http(self, method, path, body=None, source=None):
        """Raw request to the web app, like the phone page (source="web") would send it."""
        import urllib.error
        import urllib.request

        headers = {"Content-Type": "application/json"}
        if source:
            headers["X-Robot-Source"] = source
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.url + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=2) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    async def ahttp(self, *args, **kwargs):
        return await asyncio.to_thread(self.http, *args, **kwargs)

    def tearDown(self):
        config.OVERRIDE_HOLD_S = self.old_hold
        self.webapp.override.clear()
        self.uvicorn.should_exit = True          # app shutdown closes motors, sensors, camera
        self.thread.join(timeout=10)
        self.webapp.hw.clear()
        config.PHOTO_DIR = self.old_photo_dir
        self.tmp.cleanup()

    async def test_end_to_end(self):
        motors = self.webapp.hw["motors"]
        async with Client(self.server) as client:
            data = as_dict(await client.call_tool("drive", {"direction": "forward", "duration_s": 0.4}))
            self.assertTrue(data["completed"], data)
            self.assertFalse(motors.moving)

            self.rear.distance_cm = config.REAR_STOP_CM - 5
            await asyncio.sleep(0.15)
            data = as_dict(await client.call_tool("drive", {"direction": "backward", "duration_s": 1.0}))
            self.assertEqual(data["stopped_by"], "rear obstacle")
            self.assertEqual((motors._left.value, motors._right.value), (0, 0))

            sensors = as_dict(await client.call_tool("read_sensors", {}))
            self.assertFalse(sensors["rear_clear"])
            photo = await client.call_tool("take_photo", {})
            self.assertTrue(as_dict(photo)["mock"])
            look = await client.call_tool("look", {"direction": "left"})
            self.assertTrue(look.is_error)       # no pan/tilt on this camera: 501 passed through

    async def test_phone_stop_during_agent_drive(self):
        config.OVERRIDE_HOLD_S = 1.0
        motors = self.webapp.hw["motors"]
        async with Client(self.server) as client:
            task = asyncio.create_task(client.call_tool("drive", {"direction": "forward", "duration_s": 2.0}))
            await asyncio.sleep(0.4)
            self.assertTrue(motors.moving)
            status, _ = await self.ahttp("POST", "/api/drive", {"direction": "stop"}, source="web")
            self.assertEqual(status, 200)
            self.assertFalse(motors.moving)

            data = as_dict(await task)
            self.assertEqual(data["stopped_by"], "human override")
            self.assertLess(data["driven_s"], 1.0)
            self.assertFalse(motors.moving, "the agent must not restart the robot")

            _, st = await self.ahttp("GET", "/api/status")
            self.assertTrue(st["override"]["active"])
            self.assertGreater(st["override"]["remaining_s"], 0)
            self.assertEqual(st["override"]["hold_s"], 1.0)

            # A new agent drive during the hold is refused at once, nothing moves
            data = as_dict(await client.call_tool("drive", {"direction": "left", "duration_s": 1.0}))
            self.assertEqual(data["stopped_by"], "human override")
            self.assertLess(data["driven_s"], 0.2)
            self.assertFalse(motors.moving)

            # After the hold the agent may drive again
            await asyncio.sleep(1.1)
            _, st = await self.ahttp("GET", "/api/status")
            self.assertFalse(st["override"]["active"])
            data = as_dict(await client.call_tool("drive", {"direction": "forward", "duration_s": 0.3}))
            self.assertTrue(data["completed"], data)

        entries = [json.loads(line) for line in self.log_file.read_text().splitlines()]
        reasons = [e["result"].get("stopped_by") for e in entries if e["tool"] == "drive"]
        self.assertEqual(reasons, ["human override", "human override", None])

    async def test_override_rules_on_the_api(self):
        status, _ = await self.ahttp("POST", "/api/drive", {"direction": "stop"}, source="web")
        self.assertEqual(status, 200)
        # agent drive refused with 409 "human override"
        status, body = await self.ahttp("POST", "/api/drive", {"direction": "forward"}, source="agent")
        self.assertEqual((status, body["detail"]), (409, "human override"))
        # no header counts as agent
        status, _ = await self.ahttp("POST", "/api/drive", {"direction": "forward"})
        self.assertEqual(status, 409)
        # agent stop is always allowed
        status, _ = await self.ahttp("POST", "/api/drive", {"direction": "stop"}, source="agent")
        self.assertEqual(status, 200)
        # the human is never blocked
        status, body = await self.ahttp("POST", "/api/drive", {"direction": "left"}, source="web")
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(body["source"], "web")
        await self.ahttp("POST", "/api/drive", {"direction": "stop"}, source="web")
        # without a web stop there is no override
        self.webapp.override.clear()
        status, _ = await self.ahttp("POST", "/api/drive", {"direction": "forward"}, source="agent")
        self.assertEqual(status, 200)
        await self.ahttp("POST", "/api/drive", {"direction": "stop"}, source="agent")

    def test_every_web_command_refreshes_the_hold(self):
        from robot.web.app import HumanOverride

        config.OVERRIDE_HOLD_S = 0.2
        o = HumanOverride()
        self.assertFalse(o.active())
        o.note("agent", "forward")           # agent commands never start a hold
        self.assertFalse(o.active())
        o.note("web", "forward")             # a web drive command starts it (no stop needed)
        self.assertTrue(o.blocks("agent", "forward"))
        self.assertFalse(o.blocks("agent", "stop"))
        self.assertFalse(o.blocks("web", "forward"))
        # a person keeps driving for longer than the hold: the agent stays out the whole time
        for _ in range(5):
            time.sleep(0.1)
            o.note("web", "left")
            self.assertTrue(o.blocks("agent", "forward"))
        # the hold counts from the LAST web command
        time.sleep(0.15)
        self.assertTrue(o.active())
        time.sleep(0.1)
        self.assertFalse(o.blocks("agent", "forward"))

    async def test_human_holding_a_drive_button_keeps_agent_out(self):
        # The page repeats the drive command every 300 ms while a button is held, no stop
        config.OVERRIDE_HOLD_S = 0.5
        motors = self.webapp.hw["motors"]
        holding = True

        async def phone():
            while holding:
                await self.ahttp("POST", "/api/drive", {"direction": "left"}, source="web")
                await asyncio.sleep(0.3)

        task = asyncio.create_task(phone())
        try:
            await asyncio.sleep(1.0)         # longer than the hold
            async with Client(self.server) as client:
                data = as_dict(await client.call_tool("drive", {"direction": "forward", "duration_s": 1.0}))
            self.assertEqual(data["stopped_by"], "human override")
            self.assertLess(data["driven_s"], 0.2)
            _, st = await self.ahttp("GET", "/api/status")
            self.assertTrue(st["override"]["active"])
        finally:
            holding = False
            await task
        await self.ahttp("POST", "/api/drive", {"direction": "stop"}, source="web")   # button released
        self.assertFalse(motors.moving)
        await asyncio.sleep(0.6)
        async with Client(self.server) as client:
            data = as_dict(await client.call_tool("drive", {"direction": "forward", "duration_s": 0.3}))
        self.assertTrue(data["completed"], data)


if __name__ == "__main__":
    unittest.main()
