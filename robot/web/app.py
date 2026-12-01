"""Web control: drive buttons + live camera stream.

Run on the Pi:      python3 -m robot.web.app
Run on a laptop:    ROBOT_MOCK=1 python3 -m robot.web.app
With the Tapo C210: CAMERA_SOURCE=tapo (and TAPO_* in .env), see docs/tapo-c210.md
Then open http://<pi-hostname>.local:8000 on the phone.
"""

from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel

from robot import config
from robot.camera import Camera
from robot.motors import Motors
from robot.sensors import Sensors

INDEX_PAGE = Path(__file__).parent / "templates" / "index.html"
# Placeholder for /api/photo in mock mode without a camera
MOCK_PHOTO = Path(__file__).parent / "mock_photo.jpg"

app = FastAPI(title="Home Patrol Robot")
hw = {}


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


@app.post("/api/drive")
def drive(cmd: DriveCommand):
    ok = hw["motors"].drive(cmd.direction)
    return {"ok": ok, "direction": cmd.direction, "blocked": hw["motors"].blocked}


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
