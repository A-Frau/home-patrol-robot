"""Two DC motors on a Cytron MDD3A driver, with a safety watchdog (Totmannschalter).

The MDD3A uses two PWM pins per motor and has no enable and no standby pin,
so gpiozero's Motor(..., pwm=True) drives it directly.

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
        self.blocked = None          # reason the last command was refused, or None
        self._running = True
        self._watchdog = threading.Thread(target=self._watch, daemon=True)
        self._watchdog.start()

    @property
    def moving(self):
        return self._moving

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
