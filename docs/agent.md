# Agent: MCP server (phase 5)

`agent/mcp_server.py` lets an LLM agent (for example Claude) control the robot through
[MCP](https://modelcontextprotocol.io) tools. It uses the official Python MCP SDK (`mcp` 2.x)
and the stdio transport: the MCP client starts the server as a process and talks to it over
stdin/stdout.

The MCP server does not touch the hardware. It is a client of the robot's web app
(`robot/web/app.py`) and sends every command to its HTTP API, the same endpoints the drive
page uses:

```
Claude ──stdio──> MCP server ──HTTP (LAN)──> web app on the Pi ──> Motors / Sensors / Camera
                  (laptop, pve1 or Pi)        (only owner of the GPIO pins)
```

So the web app stays running, the phone page keeps working, and the MCP server can run on
any machine in the home network (or the Pi itself).

## Tools

| Tool | What it does | API call |
|---|---|---|
| `drive(direction, duration_s=1.0)` | `forward`, `backward`, `left`, `right` (turn on the spot) for at most 2 s, then stops by itself. Returns `completed`, `driven_s`, `stopped_by` (e.g. `"rear obstacle"`, `"human override"`, `"stop tool"`) and `stop_confirmed` | `POST /api/drive` every 0.2 s, then `stop` |
| `stop()` | Stops now, also in the middle of a `drive()` | `POST /api/drive` `stop` |
| `look(direction)` | Camera pan/tilt one step (`left`, `right`, `up`, `down`), Tapo C210 only. The robot does not move | `POST /api/look` |
| `take_photo()` | Returns a JPEG and saves it in `photos/` (where the MCP server runs) with a timestamp | `GET /api/photo` |
| `read_sensors()` | The 4 HC-SR04 distances in cm and whether the rear is clear | `GET /api/status` |
| `get_status()` | Moving, why the last move was blocked, last drive, distances, camera | `GET /api/status` |

## Safety

The robot side does not change: the web app's `Motors` checks every command.

- Every move is a `POST /api/drive`, so the rear obstacle block (`REAR_STOP_CM`, fail-safe on
  missing readings) applies to every command, and a running reverse is stopped.
- `drive()` is limited to `AGENT_MAX_DRIVE_S` (2 s). Longer calls are refused before any
  request reaches the robot.
- While driving, the command is re-sent every `AGENT_HEARTBEAT_S` (0.2 s). If the MCP server,
  the network or the web app hangs, the commands stop and the robot's watchdog
  (`WATCHDOG_TIMEOUT_S`, 1 s) stops the motors.
- If one heartbeat takes longer than the watchdog timeout, the robot may already have
  stopped: the drive ends (`stopped_by: "watchdog (connection too slow)"`) instead of
  starting the robot again.
- Every `drive()` ends with a `stop` request, also on errors and cancelled calls. If that
  request fails, the result says `stop_confirmed: false` and the watchdog stops the robot.
- A test checks that `agent/mcp_server.py` imports no hardware module (`robot.motors`,
  `gpiozero`, ...).

### Human override

The person on the drive page always wins. Every `/api/drive` request names its source in
the header `X-Robot-Source`: the drive page sends `web`, the MCP server sends `agent`.
Requests without the header count as `agent`.

- Every command from `web` (drive or stop) starts a hold of `OVERRIDE_HOLD_S` (5 s, in
  `config.py`) and restarts it if one is running. The page repeats the drive command every
  300 ms while a button is held, so the agent stays out the whole time a person drives,
  and for 5 s after their last command (usually the `stop` when the button is released).
- During the hold, drive commands from `agent` are refused with HTTP 409
  `{"detail": "human override"}`. Agent `stop` is always allowed, web commands are never
  blocked.
- The MCP `drive()` ends at once: `completed: false`, `stopped_by: "human override"`, in
  the result and in the log. A new `drive()` during the hold ends the same way without
  moving the robot.
- 5 s after the person's last command the agent may drive again.
- `/api/status` shows `"override": {"active": true, "remaining_s": 3.2, "hold_s": 5.0}`,
  and the drive page shows "agent paused N s".

## Setup

1. Start the web app on the Pi as usual: `python3 -m robot.web.app`.
2. On the machine that runs the MCP server, set the robot's address in `.env`:

   ```
   ROBOT_URL=http://192.168.1.x:8000
   ```

   (`http://127.0.0.1:8000` if the MCP server runs on the Pi itself; that is the default.)
3. Install the SDK there: `pip install -r requirements.txt` (includes `mcp>=2.3,<3`).
   The server itself only uses the standard library for HTTP.

The web app has no login, so `ROBOT_URL` must only ever point into the home network or
the Tailscale VPN, never to a public address (same rule as the drive page).

## Log

Every tool call is appended as one JSON line to `logs/agent_tools.jsonl` (change with
`AGENT_LOG_FILE` in `.env`), and also written to stderr:

```json
{"ts": "2026-12-01T17:18:00.467+01:00", "tool": "drive", "args": {"direction": "forward", "duration_s": 0.5},
 "ok": true, "result": {"completed": true, "driven_s": 0.51, "stopped_by": null, "stop_confirmed": true, ...},
 "duration_ms": 512}
```

Refused calls are logged with `"ok": false` and the reason. Photos are logged by path, not
by content.

## Connect it to Claude

### Laptop, mock mode (no hardware)

Start the web app in mock mode, then register the MCP server:

```bash
ROBOT_MOCK=1 python -m robot.web.app            # terminal 1, http://127.0.0.1:8000
```

Claude Code, from the repo root (`ROBOT_URL` defaults to `http://127.0.0.1:8000`):

```bash
claude mcp add robot -- .venv/Scripts/python.exe -m agent.mcp_server
```

Claude Desktop: Settings → Developer → Edit Config, add to `claude_desktop_config.json`
(use your repo path), then restart Claude Desktop:

```json
{
  "mcpServers": {
    "robot": {
      "command": "C:\\path\\to\\home-patrol-robot\\.venv\\Scripts\\python.exe",
      "args": ["-m", "agent.mcp_server"],
      "env": { "PYTHONPATH": "C:\\path\\to\\home-patrol-robot", "ROBOT_URL": "http://127.0.0.1:8000" }
    }
  }
}
```

In mock mode `drive` moves fake pins, `take_photo` returns a placeholder image marked
`"mock": true`, and `look` returns an error ("no pan/tilt") unless the web app uses the
Tapo (`CAMERA_SOURCE=tapo`).

### The real robot

Same commands, with `ROBOT_URL` pointing at the Pi (in `.env`, or in the Claude Desktop
`env` block):

```bash
claude mcp add robot --env ROBOT_URL=http://192.168.1.x:8000 -- .venv/Scripts/python.exe -m agent.mcp_server
```

From outside home this works over Tailscale (the subnet router passes the LAN address, see
`docs/remote-access.md`). Later the MCP server can run on pve1 next to the agent loop.

Try it: "Read the sensors, then drive forward for one second and take a photo."

## Tests

```bash
python -m unittest discover -s tests -v
```

`tests/test_mcp_server.py` runs the tools through a real MCP client against a fake robot
API (a small local HTTP server with the same endpoints and rear-block rule): limits, rear
obstacle block (before and during a reverse), `stop` during `drive`, cancelled calls,
heartbeat timing, slow connection, robot unreachable, human override (409), the `agent`
header, photo, and the log. End-to-end tests run the real web app (mock pins) in the
background: driving through the MCP tools, a phone stop during an agent drive (agent
locked out for the hold, allowed again after it), a person holding a drive button longer
than the hold (agent stays out), and the override rules on the API.
Skipped if `mcp` is not installed.
