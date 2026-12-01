"""MCP server: robot tools for an LLM agent (phase 5).

The server is a client of the robot's web app (robot/web/app.py) and talks to it over its
HTTP API at config.ROBOT_URL (ROBOT_URL in .env). The web app stays the only process that
owns the GPIO pins, so the phone page and the agent can run at the same time, and the
MCP server can run anywhere on the LAN (laptop, home server pve1, or the Pi itself).

Run:                python3 -m agent.mcp_server          (web app must be running)
Laptop, no robot:   ROBOT_MOCK=1 python3 -m robot.web.app, then the line above
Transport: stdio (the MCP client starts this process). See docs/agent.md.

Safety: the tools only call the same endpoints as the drive page, so the web app's
Motors safety layer applies to every command:
- every move is a POST /api/drive: the rear obstacle block is checked on each one
- drive() is limited to config.AGENT_MAX_DRIVE_S per call and sends "stop" afterwards
- while driving, the command is re-sent every AGENT_HEARTBEAT_S (well below the watchdog
  timeout). If this process, the network or the web app hangs, the commands stop and the
  robot's watchdog stops the motors. If one heartbeat took longer than the watchdog
  timeout (the robot may have stopped in between), the drive ends instead of restarting.
- stop() always works, also while a drive() call is running
- human override: while a person uses the drive page (and OVERRIDE_HOLD_S after their last
  command) the web app refuses agent drive commands
  (HTTP 409 "human override"); drive() then ends at once
Every tool call is logged as one JSON line (timestamp, tool, arguments, result) to
config.AGENT_LOG_FILE, and to stderr. Never print to stdout: stdio is the MCP channel.
"""

import asyncio
import json
import logging
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Literal

from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from robot import config

log = logging.getLogger("agent.tools")

MOVE_DIRECTIONS = Literal["forward", "backward", "left", "right"]
LOOK_DIRECTIONS = Literal["left", "right", "up", "down"]


class RobotUnreachable(Exception):
    """No answer from the web app (down, wrong ROBOT_URL, network, timeout)."""


class RobotHTTPError(Exception):
    """The web app answered with an error status (e.g. 501: no pan/tilt)."""

    def __init__(self, status, detail):
        super().__init__(f"HTTP {status}: {detail}")
        self.status = status
        self.detail = detail


class RobotAPI:
    """Small client for the web app's HTTP API (stdlib only, no extra package on the Pi)."""

    def __init__(self, base_url=None, timeout_s=None):
        self.base_url = (base_url or config.ROBOT_URL).rstrip("/")
        self.timeout_s = timeout_s or config.AGENT_HTTP_TIMEOUT_S

    async def get(self, path):
        return await asyncio.to_thread(self._request, "GET", path, None)

    async def post(self, path, body):
        return await asyncio.to_thread(self._request, "POST", path, body)

    async def get_json(self, path):
        return json.loads((await self.get(path))[1])

    async def post_json(self, path, body):
        return json.loads((await self.post(path, body))[1])

    def _request(self, method, path, body):
        data = json.dumps(body).encode() if body is not None else None
        # X-Robot-Source: agent -> the web app applies the human override to these requests
        req = urllib.request.Request(self.base_url + path, data=data, method=method,
                                     headers={"Content-Type": "application/json", "X-Robot-Source": "agent"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                return dict(resp.headers), resp.read()
        except urllib.error.HTTPError as exc:
            try:
                detail = json.loads(exc.read()).get("detail", exc.reason)
            except Exception:
                detail = exc.reason
            raise RobotHTTPError(exc.code, detail) from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            raise RobotUnreachable(f"robot not reachable at {self.base_url}: {reason}") from None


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
    """The tool logic, on top of the web app's HTTP API. Pass your own api in tests."""

    def __init__(self, api=None, log_file=None):
        if config.AGENT_HEARTBEAT_S >= config.WATCHDOG_TIMEOUT_S / 2:
            raise ValueError("AGENT_HEARTBEAT_S must be well below WATCHDOG_TIMEOUT_S")
        self.api = api or RobotAPI()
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
            last_ok = None             # when the last accepted command came back
            stopped_by = None
            error = None
            try:
                while True:
                    if self._stop_requested:
                        stopped_by = "stop tool"
                        break
                    try:
                        # Same call as the drive page: the safety layer may refuse it
                        reply = await self.api.post_json("/api/drive", {"direction": direction})
                    except RobotHTTPError as exc:
                        if exc.status == 409:          # a person is using the drive page
                            stopped_by = str(exc.detail)
                            break
                        if last_ok is None:
                            raise ToolError(str(exc)) from None
                        stopped_by, error = "connection error", str(exc)
                        break
                    except RobotUnreachable as exc:
                        if last_ok is None:
                            raise ToolError(str(exc)) from None
                        stopped_by, error = "connection error", str(exc)
                        break
                    now = time.monotonic()
                    if last_ok is not None and now - last_ok > config.WATCHDOG_TIMEOUT_S:
                        # the watchdog may have stopped the robot in between: do not restart
                        stopped_by = "watchdog (connection too slow)"
                        break
                    if not reply.get("ok"):
                        stopped_by = reply.get("blocked") or "refused"
                        break
                    last_ok = now
                    remaining = duration_s - (now - start)
                    if remaining <= 0:
                        break
                    await asyncio.sleep(min(config.AGENT_HEARTBEAT_S, remaining))
            finally:
                # also on errors and cancelled calls; if this fails, the watchdog stops it
                stop_confirmed = await self._send_stop()
            result = {
                "direction": direction,
                "requested_s": duration_s,
                "driven_s": round(time.monotonic() - start, 2),
                "completed": stopped_by is None,
                "stopped_by": stopped_by,
                "stop_confirmed": stop_confirmed,
            }
            if error:
                result["error"] = error
            if not stop_confirmed:
                result["note"] = f"stop not confirmed: the robot's watchdog stops it within {config.WATCHDOG_TIMEOUT_S} s"
            self.last_drive = result
            return result

    async def stop(self):
        self._stop_requested = True
        try:
            reply = await self.api.post_json("/api/drive", {"direction": "stop"})
        except (RobotUnreachable, RobotHTTPError) as exc:
            raise ToolError(f"{exc}. Without drive commands the robot's watchdog stops it within "
                            f"{config.WATCHDOG_TIMEOUT_S} s.") from None
        return {"stopped": bool(reply.get("ok")), "drive_interrupted": True}

    async def look(self, direction):
        try:
            await self.api.post_json("/api/look", {"direction": direction})
        except RobotHTTPError as exc:
            raise ToolError(str(exc.detail)) from None
        except RobotUnreachable as exc:
            raise ToolError(str(exc)) from None
        return {"ok": True, "direction": direction}

    async def take_photo(self):
        try:
            headers, jpeg = await self.api.get("/api/photo")
        except (RobotUnreachable, RobotHTTPError) as exc:
            raise ToolError(str(getattr(exc, "detail", exc))) from None
        mock = {k.lower(): v for k, v in headers.items()}.get("x-mock-photo") == "1"
        photo_dir = Path(config.PHOTO_DIR)
        photo_dir.mkdir(parents=True, exist_ok=True)
        path = photo_dir / (datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:-3] + ".jpg")
        path.write_bytes(jpeg)
        info = {"path": str(path), "bytes": len(jpeg), "mock": mock}
        if mock:
            info["note"] = "mock mode: placeholder image, not a real photo"
        return info, jpeg

    async def read_sensors(self):
        status = await self._status()
        if not status.get("sensors_enabled"):
            return {"sensors_enabled": False, "distances_cm": None, "rear_clear": None,
                    "note": "sensors disabled (SENSORS_ENABLED=false): no obstacle data, reverse not blocked"}
        return {
            "sensors_enabled": True,
            "distances_cm": status.get("distances_cm"),
            "rear_clear": status.get("rear_clear"),
            "rear_stop_cm": status.get("rear_stop_cm"),
            "note": "None = no valid reading (counts as blocked)",
        }

    async def get_status(self):
        status = await self._status()
        status.update({
            "last_drive": self.last_drive,
            "max_drive_s": config.AGENT_MAX_DRIVE_S,
            "robot_url": self.api.base_url,
        })
        return status

    # --- internal ---

    async def _status(self):
        try:
            return await self.api.get_json("/api/status")
        except (RobotUnreachable, RobotHTTPError) as exc:
            raise ToolError(str(exc)) from None

    async def _send_stop(self):
        try:
            reply = await self.api.post_json("/api/drive", {"direction": "stop"})
            return bool(reply.get("ok"))
        except Exception:
            return False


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
            result = await func()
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

        Returns completed=false and stopped_by if the robot was stopped early: "rear obstacle"
        (reversing towards something), "human override" (a person is using the drive
        page: wait and ask before driving again) or "stop tool".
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
        """Take a photo with the robot camera. Saved with a timestamp, and returned."""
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
    log.info("robot web app at %s", config.ROBOT_URL)
    create_server(Robot()).run()          # stdio


if __name__ == "__main__":
    main()
