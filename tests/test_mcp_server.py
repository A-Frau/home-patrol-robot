"""Tests for the MCP server (agent/mcp_server.py) on mock pins, through a real MCP client.

Run from the repo root:  python -m unittest discover -s tests -v
Skipped if the MCP SDK is not installed (pip install "mcp>=2.3,<3").
"""

import asyncio
import json
import os
import re
import tempfile
import time
import unittest
from pathlib import Path

os.environ["ROBOT_MOCK"] = "1"

from robot import config  # noqa: E402
from robot.motors import Motors  # noqa: E402
from robot.sensors import MockUltrasonicSensor, Sensors  # noqa: E402

try:
    from mcp import Client

    from agent.mcp_server import Robot, create_server
except ImportError:  # SDK missing (e.g. on the Pi before installing it)
    Client = None


def as_dict(result):
    """Tool result as a dict (the server returns it as JSON text)."""
    return json.loads(next(c.text for c in result.content if c.type == "text"))


class FakeCamera:
    available = False
    pan_tilt = None

    def close(self):
        pass


@unittest.skipIf(Client is None, "MCP SDK not installed")
class McpServerTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_photo_dir = config.PHOTO_DIR
        config.PHOTO_DIR = str(Path(self.tmp.name) / "photos")
        self.log_file = Path(self.tmp.name) / "tools.jsonl"
        mocks = {name: MockUltrasonicSensor(name) for name in config.ULTRASONIC_SENSORS}
        self.rear = mocks["rear"]
        # background reading thread, like on the robot (readings never go stale mid-drive)
        self.sensors = Sensors(sensors=mocks, start=True)
        time.sleep(0.15)
        self.motors = Motors(sensors=self.sensors)
        self.robot = Robot(motors=self.motors, sensors=self.sensors, camera=FakeCamera(), log_file=self.log_file)
        self.server = create_server(self.robot)

    def tearDown(self):
        self.robot.close()
        config.PHOTO_DIR = self.old_photo_dir
        self.tmp.cleanup()

    async def call(self, tool, args=None):
        async with Client(self.server) as client:
            return await client.call_tool(tool, args or {})

    def log_entries(self):
        return [json.loads(line) for line in self.log_file.read_text().splitlines()]

    def wheels(self):
        return (self.motors._left.value, self.motors._right.value)

    async def set_rear(self, cm):
        self.rear.distance_cm = cm
        await asyncio.sleep(0.15)      # next sensor round

    # --- tools exist ---

    async def test_lists_the_six_tools(self):
        async with Client(self.server) as client:
            tools = {t.name for t in (await client.list_tools()).tools}
        self.assertEqual(tools, {"drive", "stop", "look", "take_photo", "read_sensors", "get_status"})

    # --- drive and safety ---

    async def test_drive_runs_then_stops(self):
        result = await self.call("drive", {"direction": "forward", "duration_s": 0.5})
        self.assertFalse(result.is_error)
        data = as_dict(result)
        self.assertTrue(data["completed"])
        self.assertGreaterEqual(data["driven_s"], 0.45)
        self.assertFalse(self.motors.moving)
        self.assertEqual(self.wheels(), (0, 0))

    async def test_drive_longer_than_limit_is_refused(self):
        result = await self.call("drive", {"direction": "forward", "duration_s": config.AGENT_MAX_DRIVE_S + 0.5})
        self.assertTrue(result.is_error)
        self.assertIsNone(self.robot.last_drive, "motors must not have been started")
        self.assertFalse(self.motors.moving)

    async def test_drive_rejects_unknown_direction(self):
        result = await self.call("drive", {"direction": "sideways", "duration_s": 0.5})
        self.assertTrue(result.is_error)
        self.assertFalse(self.motors.moving)

    async def test_reverse_blocked_by_rear_obstacle(self):
        await self.set_rear(config.REAR_STOP_CM - 5)
        result = await self.call("drive", {"direction": "backward", "duration_s": 1.0})
        data = as_dict(result)
        self.assertFalse(data["completed"])
        self.assertEqual(data["stopped_by"], "rear obstacle")
        self.assertLess(data["driven_s"], 0.1)
        self.assertEqual(self.wheels(), (0, 0))

    async def test_reverse_stops_when_obstacle_appears(self):
        task = asyncio.create_task(self.call("drive", {"direction": "backward", "duration_s": 2.0}))
        await asyncio.sleep(0.4)
        self.assertTrue(self.motors.moving)
        await self.set_rear(10.0)
        data = as_dict(await task)
        self.assertEqual(data["stopped_by"], "rear obstacle")
        self.assertLess(data["driven_s"], 1.2)
        self.assertFalse(self.motors.moving)

    async def test_stop_interrupts_drive(self):
        async with Client(self.server) as client:
            task = asyncio.create_task(client.call_tool("drive", {"direction": "forward", "duration_s": 2.0}))
            await asyncio.sleep(0.4)
            self.assertTrue(self.motors.moving)
            stop = await client.call_tool("stop", {})
            self.assertFalse(stop.is_error)
            data = as_dict(await task)
        self.assertEqual(data["stopped_by"], "stop tool")
        self.assertLess(data["driven_s"], 1.0)
        self.assertFalse(self.motors.moving)

    async def test_cancelled_drive_still_stops(self):
        task = asyncio.create_task(self.robot.drive("forward", 2.0))
        await asyncio.sleep(0.3)
        self.assertTrue(self.motors.moving)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertFalse(self.motors.moving)
        self.assertEqual(self.wheels(), (0, 0))

    async def test_heartbeat_keeps_watchdog_armed(self):
        # The drive loop must re-send well within the watchdog timeout, and a drive
        # longer than the watchdog timeout must still run to the end.
        self.assertLess(config.AGENT_HEARTBEAT_S, config.WATCHDOG_TIMEOUT_S / 2)
        old = config.WATCHDOG_TIMEOUT_S
        config.WATCHDOG_TIMEOUT_S = 0.5
        try:
            data = as_dict(await self.call("drive", {"direction": "left", "duration_s": 1.2}))
        finally:
            config.WATCHDOG_TIMEOUT_S = old
        self.assertTrue(data["completed"], data)

    async def test_watchdog_stops_if_server_hangs(self):
        # Simulate a hung server: drive once, then never send again (blocking sleep).
        old = config.WATCHDOG_TIMEOUT_S
        config.WATCHDOG_TIMEOUT_S = 0.3
        try:
            self.motors.drive("forward")
            time.sleep(0.6)
            self.assertFalse(self.motors.moving)
        finally:
            config.WATCHDOG_TIMEOUT_S = old

    def test_server_uses_only_the_public_motor_api(self):
        source = Path(__file__).resolve().parent.parent.joinpath("agent", "mcp_server.py").read_text()
        private = re.findall(r"motors\._\w+", source)
        self.assertEqual(private, [], "the MCP server must not bypass Motors.drive()")

    # --- other tools ---

    async def test_read_sensors(self):
        await self.set_rear(42.0)
        data = as_dict(await self.call("read_sensors"))
        self.assertEqual(data["distances_cm"]["rear"], 42.0)
        self.assertTrue(data["rear_clear"])
        self.assertEqual(set(data["distances_cm"]), set(config.ULTRASONIC_SENSORS))

    async def test_get_status(self):
        await self.call("drive", {"direction": "right", "duration_s": 0.2})
        data = as_dict(await self.call("get_status"))
        self.assertFalse(data["moving"])
        self.assertEqual(data["last_drive"]["direction"], "right")
        self.assertTrue(data["mock"])

    async def test_look_in_mock_mode(self):
        data = as_dict(await self.call("look", {"direction": "left"}))
        self.assertTrue(data["ok"])
        self.assertTrue(data["mock"])

    async def test_take_photo_returns_and_saves_image(self):
        result = await self.call("take_photo")
        self.assertFalse(result.is_error)
        kinds = [c.type for c in result.content]
        self.assertIn("image", kinds)
        info = as_dict(result)
        self.assertTrue(info["mock"])
        self.assertTrue(Path(info["path"]).exists())
        self.assertTrue(Path(info["path"]).read_bytes().startswith(b"\xff\xd8"))   # JPEG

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
        self.assertNotIn("\\xff", json.dumps(entries[3]))      # no image bytes in the log


if __name__ == "__main__":
    unittest.main()
