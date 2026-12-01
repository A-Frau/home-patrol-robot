# Agent: MCP server (phase 5)

`agent/mcp_server.py` lets an LLM agent (for example Claude) control the robot through
[MCP](https://modelcontextprotocol.io) tools. It uses the official Python MCP SDK (`mcp` 2.x)
and the stdio transport: the MCP client starts the server as a process and talks to it over
stdin/stdout.

## Tools

| Tool | What it does |
|---|---|
| `drive(direction, duration_s=1.0)` | `forward`, `backward`, `left`, `right` (turn on the spot) for at most 2 s, then stops by itself. Returns `completed`, `driven_s` and `stopped_by` (e.g. `"rear obstacle"`, `"stop tool"`) |
| `stop()` | Stops now, also in the middle of a `drive()` |
| `look(direction)` | Camera pan/tilt one step (`left`, `right`, `up`, `down`), Tapo C210 only. The robot does not move |
| `take_photo()` | Returns a JPEG and saves it on the robot in `photos/` with a timestamp |
| `read_sensors()` | The 4 HC-SR04 distances in cm and whether the rear is clear |
| `get_status()` | Moving, why the last move was blocked, last drive, distances, camera |

## Safety

The tools only use the public robot classes, the same layer as the web page:

- Every move goes through `Motors.drive()`, so the rear obstacle block (`REAR_STOP_CM`,
  fail-safe on missing readings) applies to every command, and a running reverse is stopped.
- `drive()` is limited to `AGENT_MAX_DRIVE_S` (2 s). Longer calls are refused without moving.
- While driving, the command is re-sent every `AGENT_HEARTBEAT_S` (0.2 s). If the server
  hangs or dies, the commands stop and the motor watchdog (`WATCHDOG_TIMEOUT_S`, 1 s) stops
  the robot. A cancelled or failed call always ends with `stop`.
- A test checks that the server never calls private `Motors` methods.

Only one process can own the GPIO pins: **stop the web app before starting the MCP server**
(and the other way round).

## Log

Every tool call is appended as one JSON line to `logs/agent_tools.jsonl` (change with
`AGENT_LOG_FILE` in `.env`), and also written to stderr:

```json
{"ts": "2026-12-01T17:18:00.467+01:00", "tool": "drive", "args": {"direction": "forward", "duration_s": 0.5},
 "ok": true, "result": {"completed": true, "driven_s": 0.51, "stopped_by": null, ...}, "duration_ms": 512}
```

Refused calls are logged with `"ok": false` and the reason. Photos are logged by path, not
by content.

## Install

Laptop (mock mode): `pip install -r requirements.txt` (includes `mcp>=2.3,<3`).

Pi: `mcp` is not in apt. In the repo on the Pi:

```bash
pip install --break-system-packages "mcp>=2.3,<3"
```

Not tested on the Pi 2 yet: if pip starts building a package from source (slow on ARMv7),
stop and check piwheels or apt for that dependency first.

## Connect it to Claude

### Laptop, mock mode (no hardware)

Claude Code, from the repo root:

```bash
claude mcp add robot --env ROBOT_MOCK=1 -- .venv/Scripts/python.exe -m agent.mcp_server
```

Claude Desktop: Settings → Developer → Edit Config, add to `claude_desktop_config.json`
(use your repo path), then restart Claude Desktop:

```json
{
  "mcpServers": {
    "robot": {
      "command": "C:\\path\\to\\home-patrol-robot\\.venv\\Scripts\\python.exe",
      "args": ["-m", "agent.mcp_server"],
      "env": { "PYTHONPATH": "C:\\path\\to\\home-patrol-robot", "ROBOT_MOCK": "1", "CAMERA_SOURCE": "pi" }
    }
  }
}
```

In mock mode `drive` moves fake pins, `take_photo` returns a placeholder image marked
`"mock": true`, and `look` answers without moving anything (unless `CAMERA_SOURCE=tapo`
in `.env`: then the real Tapo turns).

### The real robot, over SSH

The client starts the server on the Pi through SSH; stdio goes through the SSH connection.
Needs SSH key login (no password prompt) and the web app stopped:

```bash
claude mcp add robot -- ssh <user>@192.168.1.x "cd ~/home-patrol-robot && python3 -m agent.mcp_server"
```

Claude Desktop: `"command": "ssh"`, `"args": ["<user>@192.168.1.x", "cd ~/home-patrol-robot && python3 -m agent.mcp_server"]`.

From outside home this works the same over Tailscale (see `docs/remote-access.md`). Nothing
is opened to the internet: there is no network port, only SSH.

Try it: "Read the sensors, then drive forward for one second and take a photo."

## Tests

```bash
python -m unittest discover -s tests -v
```

`tests/test_mcp_server.py` runs the tools through a real MCP client on mock pins: limits,
rear obstacle block (before and during a reverse), `stop` during `drive`, cancelled calls,
watchdog, photo, and the log. Skipped if `mcp` is not installed.
