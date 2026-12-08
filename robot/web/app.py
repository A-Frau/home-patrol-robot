"""Web control: drive buttons + live camera stream.

Run on the Pi:      python3 -m robot.web.app
Run on a laptop:    ROBOT_MOCK=1 python3 -m robot.web.app
With the Tapo C210: CAMERA_SOURCE=tapo (and TAPO_* in .env), see docs/tapo-c210.md
Then open http://<pi-hostname>.local:8000 on the phone.
Joystick page (smooth driving, also for a Home Assistant dashboard): /joystick
"""

import json
import threading
import time
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel

from robot import config
from robot.camera import Camera
from robot.motors import Motors
from robot.sensors import Sensors

INDEX_PAGE = Path(__file__).parent / "templates" / "index.html"
JOYSTICK_PAGE = Path(__file__).parent / "templates" / "joystick.html"
# Placeholder for /api/photo in mock mode without a camera
MOCK_PHOTO = Path(__file__).parent / "mock_photo.jpg"

app = FastAPI(title="Home Patrol Robot")
hw = {}


class HumanOverride:
    """Any drive command from the drive page (source "web") locks the agent out.

    Every web command (drive or stop) restarts the hold, so the agent stays out while a
    person drives and for OVERRIDE_HOLD_S after their last command. Web commands are never
    blocked, agent stops are always allowed.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._since = None           # monotonic time of the last web command

    def note(self, source, direction):
        if source != "web":
            return
        with self._lock:
            self._since = time.monotonic()

    def remaining_s(self):
        with self._lock:
            if self._since is None:
                return 0.0
            return max(0.0, config.OVERRIDE_HOLD_S - (time.monotonic() - self._since))

    def active(self):
        return self.remaining_s() > 0

    def blocks(self, source, direction):
        return source != "web" and direction != "stop" and self.active()

    def clear(self):
        with self._lock:
            self._since = None


override = HumanOverride()


SOURCES = ("web", "agent", "ha")


def request_source(header_value):
    """'web' (a person on the drive or joystick page), 'agent' (MCP server) or 'ha'
    (Home Assistant MQTT bridge: buttons, scripts, voice/LLM). Only 'web' starts the human
    override; 'agent' and 'ha' are both blocked by it. Missing or unknown counts as agent."""
    value = (header_value or "").strip().lower()
    return value if value in SOURCES else "agent"


@app.on_event("startup")
def startup():
    if hw:  # already filled in (tests)
        return
    hw["sensors"] = Sensors() if config.SENSORS_ENABLED else None
    hw["motors"] = Motors(sensors=hw["sensors"])
    if config.CAMERA_SOURCE == "tapo":
        from robot.tapo import TapoCamera

        hw["camera"] = TapoCamera()
    else:
        hw["camera"] = Camera()


@app.on_event("shutdown")
def shutdown():
    hw["motors"].close()
    if hw["sensors"]:
        hw["sensors"].close()
    hw["camera"].close()


class DriveCommand(BaseModel):
    direction: Literal["forward", "backward", "left", "right", "stop"]


class LookCommand(BaseModel):
    direction: Literal["left", "right", "up", "down"]


@app.get("/")
def index():
    return FileResponse(INDEX_PAGE)


@app.get("/joystick")
def joystick():
    return FileResponse(JOYSTICK_PAGE)


@app.post("/api/drive")
def drive(cmd: DriveCommand, x_robot_source: str | None = Header(default=None)):
    """Drive command. Header X-Robot-Source: web (drive page) or agent (MCP server)."""
    source = request_source(x_robot_source)
    if override.blocks(source, cmd.direction):
        raise HTTPException(status_code=409, detail="human override")
    override.note(source, cmd.direction)
    ok = hw["motors"].drive(cmd.direction)
    return {"ok": ok, "direction": cmd.direction, "blocked": hw["motors"].blocked, "source": source}


@app.websocket("/ws/drive")
async def ws_drive(ws: WebSocket):
    """Joystick drive over one open connection (lower delay than one HTTP POST per command).

    The page sends {"x": -1..1, "y": -1..1} about 20 times a second while the stick is held,
    and {"x": 0, "y": 0} when it is let go. Every message counts as a person driving (human
    override). The Motors watchdog stops the robot if messages stop for WATCHDOG_TIMEOUT_S,
    and the robot stops at once when the connection closes.
    Each message is answered with {"ok", "blocked", "left", "right"}.
    """
    await ws.accept()
    motors = hw["motors"]
    try:
        while True:
            try:
                msg = json.loads(await ws.receive_text())
                x, y = float(msg.get("x", 0)), float(msg.get("y", 0))
            except (ValueError, TypeError, AttributeError):
                motors.stop()
                await ws.send_json({"ok": False, "error": "send JSON like {\"x\": 0, \"y\": 0.5}"})
                continue
            override.note("web", "joystick")
            ok = motors.drive_analog(x, y)
            left, right = motors.wheel_speeds
            await ws.send_json({"ok": ok, "blocked": motors.blocked, "left": left, "right": right})
    except WebSocketDisconnect:
        pass
    finally:
        motors.stop()


@app.post("/api/look")
def look(cmd: LookCommand):
    """Turn the camera (Tapo pan/tilt). The robot itself does not move."""
    camera = hw["camera"]
    if getattr(camera, "pan_tilt", None) is None:
        raise HTTPException(status_code=501, detail="This camera has no pan/tilt")
    try:
        camera.look(cmd.direction)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Pan/tilt failed: {exc}")
    return {"ok": True, "direction": cmd.direction}


@app.get("/api/status")
def status():
    sensors = hw["sensors"]
    return {
        "moving": hw["motors"].moving,
        "blocked": hw["motors"].blocked,
        "distances_cm": sensors.distances() if sensors else None,
        "sensors_enabled": sensors is not None,
        # same check as the reverse block in Motors (None = no sensors, reverse not blocked)
        "rear_clear": sensors.is_clear("rear", config.REAR_STOP_CM) if sensors else None,
        "rear_stop_cm": config.REAR_STOP_CM,
        "watchdog_timeout_s": config.WATCHDOG_TIMEOUT_S,
        "override": {
            "active": override.active(),
            "remaining_s": round(override.remaining_s(), 2),
            "hold_s": config.OVERRIDE_HOLD_S,
        },
        "camera": hw["camera"].available,
        "camera_source": config.CAMERA_SOURCE,
        "pan_tilt": getattr(hw["camera"], "pan_tilt", None) is not None,
        "mock": config.MOCK_HARDWARE,
    }


@app.get("/api/photo")
def photo():
    """One JPEG from the live stream (used by the agent's take_photo)."""
    camera = hw["camera"]
    if camera.available:
        for frame in camera.frames():
            return Response(content=frame, media_type="image/jpeg")
    if config.MOCK_HARDWARE:
        return Response(content=MOCK_PHOTO.read_bytes(), media_type="image/jpeg",
                        headers={"X-Mock-Photo": "1"})
    raise HTTPException(status_code=503, detail="Camera not available")


@app.get("/stream.mjpg")
def stream():
    camera = hw["camera"]
    if not camera.available:
        raise HTTPException(status_code=503, detail="Camera not available")

    def mjpeg():
        for frame in camera.frames():
            yield (
                b"--frame\r\nContent-Type: image/jpeg\r\n"
                + f"Content-Length: {len(frame)}\r\n\r\n".encode()
                + frame
                + b"\r\n"
            )

    return StreamingResponse(mjpeg(), media_type="multipart/x-mixed-replace; boundary=frame")


if __name__ == "__main__":
    import uvicorn

    # One worker only: GPIO pins can be owned by one process.
    uvicorn.run(app, host=config.WEB_HOST, port=config.WEB_PORT)
