"""MCP server: robot tools for an LLM agent (phase 5).

Run on the Pi:      python3 -m agent.mcp_server
Run on a laptop:    ROBOT_MOCK=1 python3 -m agent.mcp_server
Transport: stdio (the MCP client starts this process, e.g. over SSH). See docs/agent.md.

Safety: the tools only use the public robot classes, the same layer as the web app:
- every move goes through Motors.drive(), so the rear obstacle block applies on each call
- drive() is limited to config.AGENT_MAX_DRIVE_S per call and stops by itself afterwards
- while driving, the command is re-sent every AGENT_HEARTBEAT_S (well below the watchdog
  timeout): if this process hangs or dies, the Motors watchdog stops the robot
- stop() always works, also while a drive() call is running
Every tool call is logged as one JSON line (timestamp, tool, arguments, result) to
config.AGENT_LOG_FILE, and to stderr. Never print to stdout: stdio is the MCP channel.

Only one process can own the GPIO pins: do not run this and the web app at the same time.
"""

import asyncio
import json
import logging
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Literal

from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from robot import config
from robot.motors import Motors
from robot.sensors import Sensors

log = logging.getLogger("agent.tools")

MOCK_PHOTO = Path(__file__).with_name("mock_photo.jpg")
MOVE_DIRECTIONS = Literal["forward", "backward", "left", "right"]
LOOK_DIRECTIONS = Literal["left", "right", "up", "down"]


class ToolLog:
    """Appends one JSON line per tool call and mirrors it to the Python log (stderr)."""

    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, tool, args, ok, result, started):
        entry = {
            "ts": datetime.now().astimezone().isoformat(timespec="milliseconds"),
            "tool": tool,
            "args": args,
            "ok": ok,
            "result": result,
            "duration_ms": round((time.monotonic() - started) * 1000),
        }
        line = json.dumps(entry, default=str)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
        log.info(line)


class Robot:
    """The hardware behind the tools. Pass your own parts in tests."""

    def __init__(self, motors=None, sensors=None, camera=None, log_file=None):
        if config.AGENT_HEARTBEAT_S >= config.WATCHDOG_TIMEOUT_S / 2:
            raise ValueError("AGENT_HEARTBEAT_S must be well below WATCHDOG_TIMEOUT_S")
        if motors is None:
            sensors = Sensors() if (sensors is None and config.SENSORS_ENABLED) else sensors
            motors = Motors(sensors=sensors)
        self.motors = motors
        self.sensors = sensors
        self.camera = camera if camera is not None else _make_camera()
        self.tool_log = ToolLog(log_file or config.AGENT_LOG_FILE)
        self._drive_lock = asyncio.Lock()
        self._stop_requested = False
        self.last_drive = None

    # --- tools (plain methods, wrapped as MCP tools in create_server) ---

    async def drive(self, direction, duration_s):
        if not 0 < duration_s <= config.AGENT_MAX_DRIVE_S:
            raise ToolError(f"duration_s must be > 0 and <= {config.AGENT_MAX_DRIVE_S}")
        async with self._drive_lock:
            self._stop_requested = False
            start = time.monotonic()
            stopped_by = None
            try:
                while True:
                    if self._stop_requested:
                        stopped_by = "stop tool"
                        break
                    # Same call as the web page: the safety layer may refuse it
                    if not self.motors.drive(direction):
                        stopped_by = self.motors.blocked or "refused"
                        break
                    remaining = duration_s - (time.monotonic() - start)
                    if remaining <= 0:
                        break
                    await asyncio.sleep(min(config.AGENT_HEARTBEAT_S, remaining))
                    if self._stop_requested:
                        stopped_by = "stop tool"
                        break
                    if not self.motors.moving:      # the watchdog thread stopped it
                        stopped_by = self.motors.blocked or "watchdog"
                        break
            finally:
                self.motors.stop()                  # also on errors and cancelled calls
            result = {
                "direction": direction,
                "requested_s": duration_s,
                "driven_s": round(time.monotonic() - start, 2),
                "completed": stopped_by is None,
                "stopped_by": stopped_by,
            }
            self.last_drive = result
            return result

    def stop(self):
        self._stop_requested = True
        self.motors.stop()
        return {"stopped": True, "moving": self.motors.moving}

    def look(self, direction):
        pan_tilt = getattr(self.camera, "pan_tilt", None)
        if pan_tilt is None:
            if config.MOCK_HARDWARE:
                return {"ok": True, "direction": direction, "mock": True, "note": "mock mode: no camera moved"}
            raise ToolError("This camera has no pan/tilt (only the Tapo C210 can look around)")
        try:
            self.camera.look(direction)
        except Exception as exc:
            raise ToolError(f"Pan/tilt failed: {exc}") from exc
        return {"ok": True, "direction": direction}

    def take_photo(self):
        jpeg, mock = self._grab_jpeg()
        photo_dir = Path(config.PHOTO_DIR)
        photo_dir.mkdir(parents=True, exist_ok=True)
        path = photo_dir / (datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:-3] + ".jpg")
        path.write_bytes(jpeg)
        info = {"path": str(path), "bytes": len(jpeg), "camera": config.CAMERA_SOURCE, "mock": mock}
        if mock:
            info["note"] = "mock mode: placeholder image, not a real photo"
        return info, jpeg

    def read_sensors(self):
        if self.sensors is None:
            return {"sensors_enabled": False, "distances_cm": None, "rear_clear": None,
                    "note": "sensors disabled (SENSORS_ENABLED=false): no obstacle data, reverse not blocked"}
        return {
            "sensors_enabled": True,
            "distances_cm": self.sensors.distances(),
            "rear_clear": self.sensors.is_clear("rear", config.REAR_STOP_CM),
            "rear_stop_cm": config.REAR_STOP_CM,
            "note": "None = no valid reading (counts as blocked)",
        }

    def get_status(self):
        return {
            "moving": self.motors.moving,
            "blocked": self.motors.blocked,
            "last_drive": self.last_drive,
            "distances_cm": self.sensors.distances() if self.sensors else None,
            "camera": bool(getattr(self.camera, "available", False)),
            "camera_source": config.CAMERA_SOURCE,
            "pan_tilt": getattr(self.camera, "pan_tilt", None) is not None,
            "max_drive_s": config.AGENT_MAX_DRIVE_S,
            "watchdog_timeout_s": config.WATCHDOG_TIMEOUT_S,
            "mock": config.MOCK_HARDWARE,
        }

    def close(self):
        self.motors.close()
        if self.sensors:
            self.sensors.close()
        if self.camera is not None and hasattr(self.camera, "close"):
            self.camera.close()

    # --- internal ---

    def _grab_jpeg(self):
        camera = self.camera
        if camera is not None and getattr(camera, "available", False):
            for frame in camera.frames():       # latest stream frame (JPEG)
                return frame, False
        if config.MOCK_HARDWARE:
            return MOCK_PHOTO.read_bytes(), True
        raise ToolError("Camera not available")


def _make_camera():
    if config.CAMERA_SOURCE == "tapo":
        from robot.tapo import TapoCamera

        return TapoCamera()
    from robot.camera import Camera

    return Camera()


def create_server(robot):
    """MCP server with the 6 robot tools. Each call is logged with timestamp and result."""
    server = MCPServer(
        name="home-patrol-robot",
        instructions=(
            "Tools for a small home robot (skid steering, camera, 4 ultrasonic sensors). "
            "Move in short steps: drive() runs at most a few seconds, then stops by itself. "
            "Check read_sensors() before driving; reverse is refused near rear obstacles. "
            "Call stop() if anything looks wrong."
        ),
    )

    async def logged(tool, args, func):
        started = time.monotonic()
        try:
            result = func()
            if asyncio.iscoroutine(result):
                result = await result
        except ToolError as exc:
            robot.tool_log.write(tool, args, False, str(exc), started)
            raise
        except Exception as exc:
            robot.tool_log.write(tool, args, False, f"{type(exc).__name__}: {exc}", started)
            raise ToolError(f"{tool} failed: {exc}") from exc
        logged_result = result[0] if tool == "take_photo" else result
        robot.tool_log.write(tool, args, True, logged_result, started)
        return result

    @server.tool()
    async def drive(direction: MOVE_DIRECTIONS, duration_s: float = 1.0) -> dict:
        """Drive for duration_s seconds (max 2), then stop. left/right turn on the spot.

        Returns completed=false and stopped_by if the safety layer stopped the robot early
        (e.g. "rear obstacle" when reversing towards something, or "stop tool").
        """
        args = {"direction": direction, "duration_s": duration_s}
        return await logged("drive", args, lambda: robot.drive(direction, duration_s))

    @server.tool()
    async def stop() -> dict:
        """Stop the motors now. Also interrupts a running drive()."""
        return await logged("stop", {}, robot.stop)

    @server.tool()
    async def look(direction: LOOK_DIRECTIONS) -> dict:
        """Turn the camera one step (pan/tilt, Tapo C210 only). The robot does not move."""
        return await logged("look", {"direction": direction}, lambda: robot.look(direction))

    @server.tool(structured_output=False)
    async def take_photo() -> list:
        """Take a photo with the robot camera. Saved on the robot with a timestamp, and returned."""
        info, jpeg = await logged("take_photo", {}, robot.take_photo)
        return [info, Image(data=jpeg, format="jpeg")]

    @server.tool()
    async def read_sensors() -> dict:
        """Distances of the 4 ultrasonic sensors in cm (front, front_left, front_right, rear)."""
        return await logged("read_sensors", {}, robot.read_sensors)

    @server.tool()
    async def get_status() -> dict:
        """Robot state: moving, why the last move was blocked, last drive, distances, camera."""
        return await logged("get_status", {}, robot.get_status)

    return server


def main():
    logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    robot = Robot()
    try:
        create_server(robot).run()          # stdio
    finally:
        robot.close()


if __name__ == "__main__":
    main()
