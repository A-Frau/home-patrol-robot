"""Mock tests for the sensors and the motor safety layer (no hardware needed).

Run from the repo root:  python -m unittest discover -s tests -v
"""

import os
import threading
import time
import unittest

os.environ["ROBOT_MOCK"] = "1"

from robot import config  # noqa: E402
from robot.motors import Motors  # noqa: E402  (sets the mock pin factory)
from robot.sensors import (  # noqa: E402
    SPEED_OF_SOUND_CM_S,
    MockUltrasonicSensor,
    Sensors,
    UltrasonicSensor,
)


class RecordingSensor(MockUltrasonicSensor):
    """Logs when each ping starts and ends, and how many ping at once."""

    active = 0
    max_active = 0
    log = []
    lock = threading.Lock()

    def measure(self):
        cls = RecordingSensor
        with cls.lock:
            cls.active += 1
            cls.max_active = max(cls.max_active, cls.active)
            start = time.monotonic()
        time.sleep(0.005)
        with cls.lock:
            cls.active -= 1
            cls.log.append((self.name, start, time.monotonic()))
        return self.distance_cm


def mock_sensors(**distances):
    sensors = {name: MockUltrasonicSensor(name) for name in config.ULTRASONIC_SENSORS}
    for name, cm in distances.items():
        sensors[name].distance_cm = cm
    return Sensors(sensors=sensors, start=False)


class PinPlanTest(unittest.TestCase):
    def test_no_pin_conflicts(self):
        motor_pins = list(config.LEFT_MOTOR.values()) + list(config.RIGHT_MOTOR.values())
        sensor_pins = [p for s in config.ULTRASONIC_SENSORS.values() for p in (s["trigger"], s["echo"])]
        bus_pins = list(config.I2C_PINS.values()) + list(config.I2S_PINS.values())
        encoder_pins = [p for e in config.ENCODER_PINS.values() for p in e.values()]
        used = motor_pins + sensor_pins + bus_pins + encoder_pins
        self.assertEqual(len(used), len(set(used)), "a pin is used twice")
        self.assertEqual(set(config.I2C_PINS.values()), {2, 3})
        self.assertEqual(set(config.I2S_PINS.values()), {18, 19, 21})
        self.assertEqual(set(config.ULTRASONIC_SENSORS), {"front", "front_left", "front_right", "rear"})


class SensorsTest(unittest.TestCase):
    def test_sensors_ping_one_after_another(self):
        RecordingSensor.log.clear()
        RecordingSensor.max_active = 0
        sensors = Sensors(
            sensors={name: RecordingSensor(name) for name in config.ULTRASONIC_SENSORS},
            start=True,
        )
        time.sleep(0.4)
        sensors.close()
        self.assertEqual(RecordingSensor.max_active, 1, "two sensors pinged at the same time")
        log = sorted(RecordingSensor.log, key=lambda e: e[1])
        self.assertGreaterEqual(len(log), 8)
        for (_, _, end), (_, start, _) in zip(log, log[1:]):
            self.assertGreaterEqual(start - end, config.SENSOR_GAP_S * 0.9)
        order = [name for name, _, _ in log[:4]]
        self.assertEqual(order, list(config.ULTRASONIC_SENSORS))

    def test_distance_and_fail_safe(self):
        sensors = mock_sensors(rear=10.0, front=None)
        sensors.read_all()
        self.assertEqual(sensors.distance("rear"), 10.0)
        self.assertFalse(sensors.is_clear("rear", 25))
        self.assertTrue(sensors.is_clear("front_left", 25))
        self.assertIsNone(sensors.distance("front"))
        self.assertFalse(sensors.is_clear("front", 25))  # failed sensor = blocked

    def test_stale_reading_counts_as_missing(self):
        sensors = mock_sensors()
        sensors.read_all()
        self.assertIsNotNone(sensors.distance("rear"))
        old = config.SENSOR_STALE_S
        config.SENSOR_STALE_S = 0.0
        try:
            time.sleep(0.01)
            self.assertIsNone(sensors.distance("rear"))
        finally:
            config.SENSOR_STALE_S = old


class UltrasonicTimingTest(unittest.TestCase):
    """Real HC-SR04 class on gpiozero mock pins."""

    def setUp(self):
        self.sensor = UltrasonicSensor("test", trigger=4, echo=11)

    def tearDown(self):
        self.sensor.close()

    def test_echo_time_to_cm(self):
        # 1 ms echo pulse = 34300 * 0.001 / 2 = 17.15 cm
        self.sensor._on_edge(10.000, True)
        self.sensor._on_edge(10.001, False)
        self.assertAlmostEqual(self.sensor._distance_cm(), SPEED_OF_SOUND_CM_S * 0.001 / 2, places=3)

    def test_no_echo_is_failure(self):
        self.assertIsNone(self.sensor.measure())

    def test_echo_stuck_high_is_failure(self):
        self.sensor._echo.pin.drive_high()
        self.assertIsNone(self.sensor.measure())


class MotorSafetyTest(unittest.TestCase):
    def setUp(self):
        self.sensors = mock_sensors()
        self.rear = self.sensors._sensors["rear"]
        self.sensors.read_all()
        self.motors = Motors(sensors=self.sensors)

    def tearDown(self):
        self.motors.close()

    def wheels(self):
        return (self.motors._left.value, self.motors._right.value)

    def test_reverse_allowed_when_rear_clear(self):
        self.assertTrue(self.motors.drive("backward"))
        self.assertTrue(self.motors.moving)
        self.assertLess(self.wheels()[0], 0)

    def test_reverse_blocked_when_rear_close(self):
        self.rear.distance_cm = config.REAR_STOP_CM - 1
        self.sensors.read_all()
        self.assertFalse(self.motors.drive("backward"))
        self.assertEqual(self.motors.blocked, "rear obstacle")
        self.assertFalse(self.motors.moving)
        self.assertEqual(self.wheels(), (0, 0))
        # Forward and turning stay allowed
        self.assertTrue(self.motors.drive("forward"))
        self.assertIsNone(self.motors.blocked)
        self.assertTrue(self.motors.drive("left"))

    def test_reverse_blocked_when_rear_sensor_failed(self):
        self.rear.distance_cm = None
        self.sensors.read_all()
        self.assertFalse(self.motors.drive("backward"))

    def test_running_reverse_stops_when_obstacle_appears(self):
        self.assertTrue(self.motors.drive("backward"))
        self.rear.distance_cm = 10.0
        self.sensors.read_all()
        time.sleep(0.2)
        self.assertFalse(self.motors.moving)
        self.assertEqual(self.wheels(), (0, 0))
        self.assertEqual(self.motors.blocked, "rear obstacle")

    def test_watchdog_still_stops(self):
        old = config.WATCHDOG_TIMEOUT_S
        config.WATCHDOG_TIMEOUT_S = 0.2
        try:
            self.motors.drive("forward")
            time.sleep(0.4)
            self.assertFalse(self.motors.moving)
        finally:
            config.WATCHDOG_TIMEOUT_S = old



class MotorsWithoutSensorsTest(unittest.TestCase):
    def test_no_sensors_means_no_block(self):
        motors = Motors(sensors=None)
        try:
            self.assertTrue(motors.drive("backward"))
        finally:
            motors.close()


if __name__ == "__main__":
    unittest.main()
