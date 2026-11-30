"""Serial protocol between Raspberry Pi and microcontroller: which code means what.

Every frame on the serial line starts with a 2-byte code (little endian) that identifies the sensor
or actuator. The tables below are the only place where these codes are defined - they must match
the firmware of the microcontroller. The SerialBridge node works through these tables:

    SENSORS    frame from the microcontroller -> message (MessageClass.from_bytes) -> published on topic
    ACTUATORS  message received on topic -> MessageClass.to_bytes(message, code) -> frame to the microcontroller

The message class of an entry is the one declared for its topic (topics.py). A new sensor needs a
message class with from_bytes(), a topic declaration in Topics and one line in SENSORS.
Frame layout of sensor data: [code (2 bytes)] [timestamp (4 bytes)] [data] [checksum (1 byte)],
COBS encoded, see serial_interface/.
"""

import dataclasses
import typing

from . import utils
from .mqtt.mqtt_data import ControlCommand, MotorCommand, SensorData
from .topics import Topics, TopicSpec


@dataclasses.dataclass(frozen=True)
class Sensor:
    """A sensor of the microcontroller.

    Attributes:
        name: name of the sensor, e.g. "imu"
        code: code of its frames in the serial protocol
        topic: declaration of the topic the data is published on, e.g. Topics.IMU. Its message type
            decodes the frame with from_bytes().
    """

    name: str
    code: int
    topic: TopicSpec

    @property
    def message_type(self) -> typing.Type[SensorData]:
        return self.topic.message_type  # type: ignore[return-value]


@dataclasses.dataclass(frozen=True)
class Actuator:
    """An actuator of the microcontroller (or a setting of it, e.g. the platform frequency).

    Attributes:
        name: name of the actuator, e.g. "motor_left"
        code: code of its frames in the serial protocol
        topic: declaration of the topic the commands are received on, e.g. Topics.MOTOR_LEFT.
            Its message type encodes the frame with to_bytes(message, code).
        safe_command: for actuators that must stop on an emergency stop: creates the command that
            brings the actuator into a safe state (e.g. motor PWM 0). While the emergency stop is
            active, all other commands for this actuator are ignored. None: not affected by
            emergency stops.
    """

    name: str
    code: int
    topic: TopicSpec
    safe_command: typing.Optional[typing.Callable[[], ControlCommand]] = None

    @property
    def message_type(self) -> typing.Type[ControlCommand]:
        return self.topic.message_type  # type: ignore[return-value]


def motor_stop() -> MotorCommand:
    return MotorCommand(timestamp=utils.get_current_timestamp(), pwm=0)


# The message type of each entry is the one declared for its topic in topics.py.
# fmt: off
SENSORS: typing.List[Sensor] = [
    #      name               code    topic
    Sensor("imu",             0x00B4, Topics.IMU),
    Sensor("rotations_left",  0x0635, Topics.WHEEL_RPM_LEFT),
    Sensor("rotations_right", 0x0630, Topics.WHEEL_RPM_RIGHT),
    Sensor("ultrasonic",      0x0601, Topics.ULTRASONIC),
    # not mounted at the moment:
    # Sensor("ir_distance",   0x00B5, Topics.IR_DISTANCE),
]

ACTUATORS: typing.List[Actuator] = [
    #        name                  code    topic                      safe state
    Actuator("motor_left",         0x0200, Topics.MOTOR_LEFT,         motor_stop),
    Actuator("motor_right",        0x0201, Topics.MOTOR_RIGHT,        motor_stop),
    # the microcontroller sends sensor data only after the frequency was set
    Actuator("platform_frequency", 0x0063, Topics.PLATFORM_FREQUENCY),
]
# fmt: on
