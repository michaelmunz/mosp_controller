"""Node that converts driving commands (velocity, angular velocity) into motor commands."""

from .. import utils
from ..core.bus import MessageBus
from ..core.node import Node
from ..mqtt.mqtt_data import MotorCommand, PlatformKinematicCommand
from ..topics import Topics


class DriveNode(Node):
    """Kinematics of the two-wheel differential drive: PlatformKinematicCommand -> MotorCommands.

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
        name: str | None = None,
    ):
        super().__init__(bus, topics, name)
        self.wheel_diameter_mm = wheel_diameter_mm
        self.wheel_base_mm = wheel_base_mm
        self.max_pwm = max_pwm

    def start(self) -> None:
        self.subscribe(self.topics.PLATFORM_DRIVE, self.on_drive_command)

    def on_drive_command(self, command: PlatformKinematicCommand) -> None:
        pwm_left, pwm_right = self.motor_pwm(command.velocity, command.angular_velocity)
        timestamp = utils.get_current_timestamp()
        self.publish(self.topics.MOTOR_LEFT, MotorCommand(timestamp=timestamp, pwm=pwm_left))
        self.publish(self.topics.MOTOR_RIGHT, MotorCommand(timestamp=timestamp, pwm=pwm_right))

    def motor_pwm(self, velocity: float, angular_velocity: float) -> tuple[int, int]:
        """PWM values (left, right) for a velocity in m/s and an angular velocity in rad/s.

        TODO: this conversion (taken over unchanged from the former Platform class) is not correct
        yet: units are mixed (m/s and mm), max_speed has no physical meaning and negative PWM values
        (driving backwards) are clipped to 0. To be replaced by a tested inverse kinematics.
        """
        max_speed = self.max_pwm * (self.wheel_diameter_mm / 1000) * 4  # in m/s
        if abs(velocity) > max_speed:
            velocity = max_speed if velocity > 0 else -max_speed

        pwm_left = int((velocity - (angular_velocity * self.wheel_base_mm / 2)) * 100)
        pwm_right = int((velocity + (angular_velocity * self.wheel_base_mm / 2)) * 100)

        pwm_left = max(0, min(self.max_pwm, pwm_left))
        pwm_right = max(0, min(self.max_pwm, pwm_right))
        return pwm_left, pwm_right
