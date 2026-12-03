"""Node that converts driving commands (velocity, angular velocity) into motor commands.

Kinematics of the differential drive (two wheels on one axis, distance b = wheel base)::

    v_left  = v - omega * b / 2
    v_right = v + omega * b / 2

v: velocity of the platform (m/s, positive = forward), omega: angular velocity (rad/s, positive =
counterclockwise seen from above, i.e. turning left). Example: v = 0, omega > 0 turns on the spot,
the left wheel backwards, the right wheel forwards.

The node also checks that the wheels really turn (stall check): if a motor gets a PWM of at least
stall_min_pwm but its wheel does not turn for stall_timeout_s, a warning is logged. Then the cause is
outside the software, e.g. the power of the motors, the motor driver or a cable.
"""

import dataclasses
import functools
import math
import threading
import time
import typing

from .. import utils
from ..core.bus import MessageBus
from ..core.node import Node
from ..mqtt.mqtt_data import MotorCommand, PlatformKinematicCommand, RotationData
from ..protocol import ACTUATORS
from ..topics import Topics
from .guards import MotorGuard


def wheel_speeds(velocity: float, angular_velocity: float, wheel_base_m: float) -> tuple[float, float]:
    """Speeds of the left and right wheel in m/s (inverse kinematics, see module documentation)."""
    left = velocity - angular_velocity * wheel_base_m / 2
    right = velocity + angular_velocity * wheel_base_m / 2
    return left, right


def limit_wheel_speeds(left: float, right: float, max_speed: float) -> tuple[float, float]:
    """Scale both wheel speeds down if one of them is faster than max_speed.

    Both are scaled by the same factor: the platform drives the same curve, only slower. Clipping
    each wheel on its own would change the curve - e.g. a wide curve would become straight ahead.
    """
    largest = max(abs(left), abs(right))
    if largest <= max_speed:
        return left, right
    factor = max_speed / largest
    return left * factor, right * factor


@dataclasses.dataclass
class Wheel:
    """What the drive node knows about one wheel for the stall check."""

    name: str  # name of the motor, e.g. "motor_left"
    pwm: int = 0  # last PWM that reached the motor (not dropped by the MotorGuard)
    ok_since: float = 0.0  # last time the wheel turned or was started
    warned: bool = False  # the warning was logged already (only once per stall)


class DriveNode(Node):
    """Kinematics of the two-wheel differential drive: PlatformKinematicCommand -> MotorCommands.

    The PWM is assumed to be proportional to the wheel speed: max_pwm turns a wheel with
    max_wheel_rpm. This is an approximation without feedback - the real speed also depends on the
    battery, the load and the floor, and the motors do not turn at all below a minimal PWM.

    Stall check: the node follows all motor commands (also those of the GUI, which sends PWM values
    directly) and the measured wheel speeds. Commands the MotorGuard of the serial bridge drops
    (emergency stop, forward blocked) never reach the motor - the node asks its own MotorGuard, so
    that a wheel standing still because of them is no stall.

    Subscribes:
        cmd/platform/drive (PlatformKinematicCommand): velocity and angular velocity
        cmd/motor/left, cmd/motor/right (MotorCommand): for the stall check
        sensor/wheel_rpm/left, sensor/wheel_rpm/right (RotationData): for the stall check
        state/emergency_stop, state/forward_blocked: via its MotorGuard

    Publishes:
        cmd/motor/left (MotorCommand): PWM of the left motor
        cmd/motor/right (MotorCommand): PWM of the right motor
    """

    node_name = "drive"

    def __init__(
        self,
        bus: MessageBus,
        topics: Topics,
        wheel_diameter_mm: int,
        wheel_base_mm: int,
        max_pwm: int,
        max_wheel_rpm: int,
        stall_min_pwm: int = 50,
        stall_timeout_s: float = 1.0,
        check_interval_s: float = 0.2,
        clock: typing.Callable[[], float] = time.monotonic,
    ):
        """Create the node.

        Args:
            bus: message bus to communicate with other nodes
            topics: topics of the platform this node belongs to
            wheel_diameter_mm: diameter of the wheels
            wheel_base_mm: distance between the two wheels (middle of the tires)
            max_pwm: largest PWM sent to the motors
            max_wheel_rpm: revolutions per minute of a wheel at max_pwm (measured)
            stall_min_pwm: stall check only from this PWM on - below it, the motors may not turn
            stall_timeout_s: warn if a wheel does not turn for this time
            check_interval_s: how often the wheels are checked; 0: not automatically (for tests,
                              call check_wheels() instead)
            clock: time source in seconds - replaced by a fake clock in tests
        """
        super().__init__(bus, topics)
        if wheel_diameter_mm <= 0 or wheel_base_mm <= 0 or max_pwm <= 0 or max_wheel_rpm <= 0:
            raise ValueError("wheel_diameter_mm, wheel_base_mm, max_pwm and max_wheel_rpm must be > 0")
        self.wheel_base_m = wheel_base_mm / 1000
        self.max_pwm = max_pwm
        # one revolution moves the wheel by its circumference (pi * diameter)
        self.max_wheel_speed = max_wheel_rpm / 60 * math.pi * wheel_diameter_mm / 1000  # m/s at max_pwm

        self.stall_min_pwm = stall_min_pwm
        self.stall_timeout_s = stall_timeout_s
        self.check_interval_s = check_interval_s
        self.clock = clock
        self.guard = MotorGuard()  # the same rules as in the serial bridge
        # per motor, by the name of its topic in Topics: what the node knows about it, its actuator
        self.wheels = {"MOTOR_LEFT": Wheel("motor_left"), "MOTOR_RIGHT": Wheel("motor_right")}
        self.actuators = {a.topic: a for a in ACTUATORS if a.topic in self.wheels}
        # messages arrive in the MQTT thread, check_wheels() runs in its own thread
        self._lock = threading.Lock()

    def start(self) -> None:
        self.subscribe(self.topics.PLATFORM_DRIVE, self.on_drive_command, PlatformKinematicCommand)
        self.guard.start(self)
        self.subscribe(self.topics.MOTOR_LEFT, functools.partial(self.on_motor, "MOTOR_LEFT"), MotorCommand)
        self.subscribe(self.topics.MOTOR_RIGHT, functools.partial(self.on_motor, "MOTOR_RIGHT"), MotorCommand)
        self.subscribe(self.topics.WHEEL_RPM_LEFT, functools.partial(self.on_rpm, "MOTOR_LEFT"), RotationData)
        self.subscribe(self.topics.WHEEL_RPM_RIGHT, functools.partial(self.on_rpm, "MOTOR_RIGHT"), RotationData)
        if self.check_interval_s > 0:
            self.every(self.check_interval_s, self.check_wheels)

    def on_drive_command(self, command: PlatformKinematicCommand) -> None:
        pwm_left, pwm_right = self.motor_pwm(command.velocity, command.angular_velocity)
        timestamp = utils.get_current_timestamp()
        self.publish(self.topics.MOTOR_LEFT, MotorCommand(timestamp=timestamp, pwm=pwm_left))
        self.publish(self.topics.MOTOR_RIGHT, MotorCommand(timestamp=timestamp, pwm=pwm_right))

    def motor_pwm(self, velocity: float, angular_velocity: float) -> tuple[int, int]:
        """PWM values (left, right) for a velocity in m/s and an angular velocity in rad/s."""
        left, right = wheel_speeds(velocity, angular_velocity, self.wheel_base_m)
        left, right = limit_wheel_speeds(left, right, self.max_wheel_speed)
        return self.to_pwm(left), self.to_pwm(right)

    def to_pwm(self, wheel_speed: float) -> int:
        """PWM for a wheel speed in m/s (negative: backwards)."""
        return round(wheel_speed / self.max_wheel_speed * self.max_pwm)

    # --- stall check ----------------------------------------------------------------------------------------

    def on_motor(self, motor: str, command: MotorCommand) -> None:
        if not self.guard.allows(self.actuators[motor], command):
            return  # dropped by the serial bridge: does not reach the motor
        with self._lock:
            wheel = self.wheels[motor]
            if not self._should_turn(wheel):
                wheel.ok_since = self.clock()  # starts now: give it stall_timeout_s to turn
            wheel.pwm = command.pwm
            if not self._should_turn(wheel):
                wheel.warned = False

    def on_rpm(self, motor: str, data: RotationData) -> None:
        if data.rpm > 0:
            with self._lock:
                wheel = self.wheels[motor]
                wheel.ok_since = self.clock()
                wheel.warned = False

    def check_wheels(self) -> None:
        """Log a warning if a wheel should turn but does not. Called periodically."""
        with self._lock:
            now = self.clock()
            for wheel in self.wheels.values():
                if self._should_turn(wheel) and not wheel.warned and now - wheel.ok_since > self.stall_timeout_s:
                    wheel.warned = True
                    self.logger.warning(
                        f"{wheel.name} does not turn: PWM {wheel.pwm}, but no rotation for {self.stall_timeout_s} s"
                        " - check the power of the motors, the motor driver and the cables"
                    )

    def _should_turn(self, wheel: Wheel) -> bool:
        return abs(wheel.pwm) >= self.stall_min_pwm
