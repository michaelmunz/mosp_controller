"""Node that converts driving commands (velocity, angular velocity) into motor commands.

Kinematics of the differential drive (two wheels on one axis, distance b = wheel base)::

    v_left  = v - omega * b / 2
    v_right = v + omega * b / 2

v: velocity of the platform (m/s, positive = forward), omega: angular velocity (rad/s, positive =
counterclockwise seen from above, i.e. turning left). Example: v = 0, omega > 0 turns on the spot,
the left wheel backwards, the right wheel forwards.
"""

import math

from .. import utils
from ..core.bus import MessageBus
from ..core.node import Node
from ..mqtt.mqtt_data import MotorCommand, PlatformKinematicCommand
from ..topics import Topics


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


class DriveNode(Node):
    """Kinematics of the two-wheel differential drive: PlatformKinematicCommand -> MotorCommands.

    The PWM is assumed to be proportional to the wheel speed: max_pwm turns a wheel with
    max_wheel_rpm. This is an approximation without feedback - the real speed also depends on the
    battery, the load and the floor, and the motors do not turn at all below a minimal PWM.

    Subscribes:
        cmd/platform/drive (PlatformKinematicCommand): velocity and angular velocity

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
    ):
        """Create the node.

        Args:
            bus: message bus to communicate with other nodes
            topics: topics of the platform this node belongs to
            wheel_diameter_mm: diameter of the wheels
            wheel_base_mm: distance between the two wheels (middle of the tires)
            max_pwm: largest PWM sent to the motors
            max_wheel_rpm: revolutions per minute of a wheel at max_pwm (measured)
        """
        super().__init__(bus, topics)
        if wheel_diameter_mm <= 0 or wheel_base_mm <= 0 or max_pwm <= 0 or max_wheel_rpm <= 0:
            raise ValueError("wheel_diameter_mm, wheel_base_mm, max_pwm and max_wheel_rpm must be > 0")
        self.wheel_base_m = wheel_base_mm / 1000
        self.max_pwm = max_pwm
        # one revolution moves the wheel by its circumference (pi * diameter)
        self.max_wheel_speed = max_wheel_rpm / 60 * math.pi * wheel_diameter_mm / 1000  # m/s at max_pwm

    def start(self) -> None:
        self.subscribe(self.topics.PLATFORM_DRIVE, self.on_drive_command, PlatformKinematicCommand)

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
