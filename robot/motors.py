"""Left and right drive sides on 2x DRV8833, with a safety watchdog (Totmannschalter).

One DRV8833 board per side drives its 2 motors (front + rear) together. The board's
inputs are tied in pairs (AIN1+BIN1, AIN2+BIN2) and SLP is held at 3.3 V, so each
side needs just two PWM pins and gpiozero's Motor(..., pwm=True) drives it directly.
Wiring details in config.py. Fallback: Cytron MDD3A, same 2 pins per side, no code change.

Safety layer: everything that moves the robot (web page, later patrol and agent)
goes through Motors.drive(), so the checks here cannot be bypassed:
- watchdog: stop if no command arrives within WATCHDOG_TIMEOUT_S
- rear obstacle: "backward" is refused, and a running reverse is stopped,
  when the rear distance is below REAR_STOP_CM (or the reading is missing)
"""

import threading
import time

from gpiozero import Device, Motor

from robot import config

if config.MOCK_HARDWARE:
    from gpiozero.pins.mock import MockFactory, MockPWMPin

    Device.pin_factory = MockFactory(pin_class=MockPWMPin)


def mix_joystick(x, y):
    """Joystick (x, y) in -1..1 to (left, right) wheel speeds in -max..max.

    Inside JOYSTICK_DEADZONE counts as 0 (a thumb never rests exactly in the centre).
    Turning is scaled by JOYSTICK_TURN_GAIN so a small sideways push gives a gentle curve.
    """
    x = max(-1.0, min(1.0, float(x)))
    y = max(-1.0, min(1.0, float(y)))
    if abs(x) < config.JOYSTICK_DEADZONE:
        x = 0.0
    if abs(y) < config.JOYSTICK_DEADZONE:
        y = 0.0
    turn = x * config.JOYSTICK_TURN_GAIN
    left, right = y + turn, y - turn
    # keep the ratio between the sides when one side would go past full speed
    biggest = max(1.0, abs(left), abs(right))
    scale = config.JOYSTICK_MAX_SPEED / biggest
    return round(left * scale, 3), round(right * scale, 3)


class Motors:
    """Drive commands: forward, backward, left, right, stop.

    The watchdog stops the motors if no command arrives within
    config.WATCHDOG_TIMEOUT_S. The web page must keep sending commands
    while a button is held.

    sensors: optional robot.sensors.Sensors. Without it there is no obstacle check.
    """

    DIRECTIONS = ("forward", "backward", "left", "right", "stop")

    def __init__(self, sensors=None):
        self._sensors = sensors
        self._left = Motor(**config.LEFT_MOTOR, pwm=True)
        self._right = Motor(**config.RIGHT_MOTOR, pwm=True)
        self._lock = threading.Lock()
        self._last_command = 0.0
        self._moving = False
        self._direction = "stop"
        self._speeds = (0.0, 0.0)
        self.blocked = None          # reason the last command was refused, or None
        self._running = True
        self._watchdog = threading.Thread(target=self._watch, daemon=True)
        self._watchdog.start()

    @property
    def moving(self):
        return self._moving

    @property
    def wheel_speeds(self):
        """(left, right) as last set, -1..1, before LEFT/RIGHT_INVERTED."""
        return self._speeds

    def drive(self, direction):
        """Run a drive command. Returns False (and stops) if the safety layer refuses it."""
        s, t = config.DRIVE_SPEED, config.TURN_SPEED
        speeds = {
            "forward": (s, s),
            "backward": (-s, -s),
            "left": (-t, t),
            "right": (t, -t),
            "stop": (0.0, 0.0),
        }
        if direction not in speeds:
            raise ValueError(f"Unknown direction: {direction}")
        with self._lock:
            self._last_command = time.monotonic()
            if direction == "backward" and not self._rear_clear():
                self._halt()
                self.blocked = "rear obstacle"
                return False
            self._set(*speeds[direction])
            self._moving = direction != "stop"
            self._direction = direction
            self.blocked = None
            return True

    def drive_analog(self, x, y):
        """Joystick drive: x = turn (-1 left .. 1 right), y = speed (-1 back .. 1 forward).

        Mixed to left/right wheel speeds (Panzerlenkung / tank mix) and scaled to
        config.JOYSTICK_MAX_SPEED. Same safety layer as drive(): the watchdog needs a new
        command within WATCHDOG_TIMEOUT_S, and reversing is refused when the rear is not clear.
        Returns False (and stops) if the safety layer refuses it.
        """
        left, right = mix_joystick(x, y)
        with self._lock:
            self._last_command = time.monotonic()
            reversing = left + right < 0
            if reversing and not self._rear_clear():
                self._halt()
                self.blocked = "rear obstacle"
                return False
            self._set(left, right)
            self._moving = left != 0 or right != 0
            # "backward" makes the watchdog keep checking the rear while reversing
            self._direction = "backward" if reversing else ("analog" if self._moving else "stop")
            self.blocked = None
            return True

    def stop(self):
        self.drive("stop")

    def close(self):
        self._running = False
        self._watchdog.join(timeout=1)
        self.stop()
        self._left.close()
        self._right.close()

    # --- internal ---

    def _rear_clear(self):
        if self._sensors is None:
            return True
        return self._sensors.is_clear("rear", config.REAR_STOP_CM)

    def _halt(self):
        self._set(0.0, 0.0)
        self._moving = False
        self._direction = "stop"

    def _set(self, left, right):
        self._speeds = (left, right)
        if config.LEFT_INVERTED:
            left = -left
        if config.RIGHT_INVERTED:
            right = -right
        self._apply(self._left, left)
        self._apply(self._right, right)

    @staticmethod
    def _apply(motor, speed):
        if speed > 0:
            motor.forward(speed)
        elif speed < 0:
            motor.backward(-speed)
        else:
            motor.stop()

    def _watch(self):
        while self._running:
            time.sleep(0.05)
            with self._lock:
                if not self._moving:
                    continue
                if time.monotonic() - self._last_command > config.WATCHDOG_TIMEOUT_S:
                    self._halt()
                elif self._direction == "backward" and not self._rear_clear():
                    self._halt()
                    self.blocked = "rear obstacle"
