"""Ultrasonic obstacle sensors (HC-SR04), read one after another.

All HC-SR04 use the same 40 kHz frequency. If two ping at the same time, one can
hear the echo of the other (crosstalk, Übersprechen). So a single background thread
pings the sensors in turn and waits SENSOR_GAP_S between pings.

gpiozero's DistanceSensor is not used: each instance runs its own thread and pings
non-stop, so the gap between sensors cannot be controlled.
"""

import threading
import time

from robot import config

SPEED_OF_SOUND_CM_S = 34300.0  # at about 20 deg C


class UltrasonicSensor:
    """One HC-SR04. measure() sends one ping and returns cm, or None on failure."""

    def __init__(self, name, trigger, echo):
        from gpiozero import DigitalInputDevice, DigitalOutputDevice

        self.name = name
        self._trigger = DigitalOutputDevice(trigger)
        self._echo = DigitalInputDevice(echo)
        # Edge timestamps come from the pin factory (more exact than polling in Python)
        self._echo.pin.when_changed = self._on_edge
        self._factory = self._echo.pin_factory
        self._rise = None
        self._fall = None
        self._done = threading.Event()

    def _on_edge(self, ticks, state):
        if state:
            self._rise = ticks
        elif self._rise is not None:
            self._fall = ticks
            self._done.set()

    def _distance_cm(self):
        seconds = self._factory.ticks_diff(self._fall, self._rise)
        return min(seconds * SPEED_OF_SOUND_CM_S / 2.0, config.SENSOR_MAX_CM)

    def measure(self):
        if self._echo.value:          # echo stuck high: wiring problem
            return None
        self._rise = self._fall = None
        self._done.clear()
        self._trigger.on()
        time.sleep(0.00001)           # 10 us trigger pulse
        self._trigger.off()
        if not self._done.wait(config.SENSOR_ECHO_TIMEOUT_S):
            # Echo started but never ended: nothing in range. Never started: sensor failed.
            return config.SENSOR_MAX_CM if self._rise is not None else None
        return self._distance_cm()

    def close(self):
        self._trigger.close()
        self._echo.close()


class MockUltrasonicSensor:
    """Laptop stand-in. Set distance_cm in tests (None = sensor failed)."""

    def __init__(self, name, distance_cm=None):
        self.name = name
        self.distance_cm = config.SENSOR_MAX_CM if distance_cm is None else distance_cm

    def measure(self):
        time.sleep(0.002)
        return self.distance_cm

    def close(self):
        pass


class Sensors:
    """Latest distance per sensor, refreshed in the background.

    sensors: optional {name: sensor} to inject (tests). start=False: no background
    thread, call read_all() yourself.
    """

    def __init__(self, sensors=None, start=True):
        if sensors is None:
            if config.MOCK_HARDWARE:
                sensors = {name: MockUltrasonicSensor(name) for name in config.ULTRASONIC_SENSORS}
            else:
                sensors = {
                    name: UltrasonicSensor(name, cfg["trigger"], cfg["echo"])
                    for name, cfg in config.ULTRASONIC_SENSORS.items()
                }
        self._sensors = sensors
        self._lock = threading.Lock()
        self._readings = {name: (None, 0.0) for name in sensors}   # name -> (cm, time)
        self._running = start
        self._thread = None
        if start:
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()

    @property
    def names(self):
        return list(self._sensors)

    def read_all(self):
        """One round: ping each sensor in turn, never two at once."""
        for name, sensor in self._sensors.items():
            try:
                cm = sensor.measure()
            except Exception:
                cm = None
            with self._lock:
                self._readings[name] = (cm, time.monotonic())
            time.sleep(config.SENSOR_GAP_S)

    def distance(self, name):
        """Latest distance in cm, or None if missing, failed or stale."""
        with self._lock:
            cm, stamp = self._readings[name]
        if cm is None or time.monotonic() - stamp > config.SENSOR_STALE_S:
            return None
        return cm

    def distances(self):
        return {name: self.distance(name) for name in self._sensors}

    def is_clear(self, name, min_cm):
        """True if nothing is closer than min_cm. Missing data counts as blocked if fail-safe."""
        cm = self.distance(name)
        if cm is None:
            return not config.SENSOR_FAIL_SAFE
        return cm >= min_cm

    def close(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=1)
        for sensor in self._sensors.values():
            sensor.close()

    def _loop(self):
        while self._running:
            self.read_all()
