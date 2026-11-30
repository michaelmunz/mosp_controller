"""Serial protocol between Raspberry Pi and microcontroller: which code means what.

Every frame on the serial line starts with a 2-byte code (little endian) that identifies the sensor
or actuator. The tables below are the only place where these codes are defined - they must match
the firmware of the microcontroller. The SerialBridge node works through these tables:

    SENSORS    frame from the microcontroller -> message (MessageClass.from_bytes) -> published on topic
    ACTUATORS  message received on topic -> MessageClass.to_bytes(message, code) -> frame to the microcontroller

A new sensor needs only a message class with from_bytes() and one line in SENSORS.
Frame layout of sensor data: [code (2 bytes)] [timestamp (4 bytes)] [data] [checksum (1 byte)],
COBS encoded, see serial_interface/.
"""

import dataclasses
import typing

from .mqtt.mqtt_data import (
    ControlCommand,
    IMUData,
    MotorCommand,
    PlatformFrequencyCommand,
    RotationData,
    SensorData,
    UltrasonicData,
)


@dataclasses.dataclass(frozen=True)
class Sensor:
    """A sensor of the microcontroller.

    Attributes:
        name: name of the sensor, e.g. "imu"
        code: code of its frames in the serial protocol
        message_type: message class, decodes the frame with from_bytes()
        topic: name of the attribute in Topics with the topic the data is published on, e.g. "IMU"
    """

    name: str
    code: int
    message_type: typing.Type[SensorData]
    topic: str


@dataclasses.dataclass(frozen=True)
class Actuator:
    """An actuator of the microcontroller (or a setting of it, e.g. the platform frequency).

    Attributes:
        name: name of the actuator, e.g. "motor_left"
        code: code of its frames in the serial protocol
        message_type: message class, encodes the frame with to_bytes(message, code)
        topic: name of the attribute in Topics with the topic the commands are received on
    """

    name: str
    code: int
    message_type: typing.Type[ControlCommand]
    topic: str


# fmt: off
SENSORS: typing.List[Sensor] = [
    #      name               code    message type    topic
    Sensor("imu",             0x00B4, IMUData,        "IMU"),
    Sensor("rotations_left",  0x0635, RotationData,   "WHEEL_RPM_LEFT"),
    Sensor("rotations_right", 0x0630, RotationData,   "WHEEL_RPM_RIGHT"),
    Sensor("ultrasonic",      0x0601, UltrasonicData, "ULTRASONIC"),
    # not mounted at the moment:
    # Sensor("ir_distance",   0x00B5, DistanceData,   "IR_DISTANCE"),
]

ACTUATORS: typing.List[Actuator] = [
    #        name                  code    message type              topic
    Actuator("motor_left",         0x0200, MotorCommand,             "MOTOR_LEFT"),
    Actuator("motor_right",        0x0201, MotorCommand,             "MOTOR_RIGHT"),
    # the microcontroller sends sensor data only after the frequency was set
    Actuator("platform_frequency", 0x0063, PlatformFrequencyCommand, "PLATFORM_FREQUENCY"),
]
# fmt: on
