"""Messages sent via MQTT, as pydantic classes.

Every message is sent as JSON; the field "type" contains the class name, so the receiver can create
an object of the right class (MQTTData.from_json). Sensor data and commands for the microcontroller
also convert from and to the frames of the serial protocol (from_bytes, to_bytes).
"""

import json
from typing import Any, ClassVar, Dict, Type, TypeVar, Union

from pydantic import BaseModel, ConfigDict, Field, SerializerFunctionWrapHandler, ValidationError, model_serializer


class MessageDecodeError(ValueError):
    """Raised if a payload cannot be turned into a message (invalid JSON, unknown type, wrong fields)."""


# Registry of all message classes: message type (as sent in the "type" field) -> class.
# Filled automatically when a subclass of MQTTData is defined, see MQTTData.__pydantic_init_subclass__.
_MESSAGE_TYPES: Dict[str, Type["MQTTData"]] = {}

T = TypeVar("T", bound="MQTTData")


class MQTTData(BaseModel):
    """Base class of all messages sent via MQTT.

    Every subclass is registered automatically under its message type, which is the
    class name by default. The message type is sent as field "type" in the JSON payload,
    so the receiver knows which class to create:

        {"type": "MotorCommand", "timestamp": 1700000000000, "pwm": 50}

    To keep the protocol stable when a class is renamed, the message type can be set explicitly:

        class MotorCommand(ControlCommand):
            message_type = "MotorCommand"
    """

    # name of the message on the wire, defaults to the class name
    message_type: ClassVar[str] = "MQTTData"

    # the "type" field of an incoming payload is evaluated by from_json and ignored by the validation
    model_config = ConfigDict(extra="ignore")

    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs: Any) -> None:
        """Called by pydantic for every new subclass: registers it in the message registry."""
        super().__pydantic_init_subclass__(**kwargs)

        cls.message_type = cls.__dict__.get("message_type", cls.__name__)

        existing = _MESSAGE_TYPES.get(cls.message_type)
        # the same class may be defined again, e.g. if its module is reloaded
        if existing is not None and (existing.__module__, existing.__qualname__) != (cls.__module__, cls.__qualname__):
            raise TypeError(
                f"Message type '{cls.message_type}' of {cls.__module__}.{cls.__qualname__} "
                f"is already defined by {existing.__module__}.{existing.__qualname__}"
            )
        _MESSAGE_TYPES[cls.message_type] = cls

    @model_serializer(mode="wrap")
    def _serialize_with_type(self, handler: SerializerFunctionWrapHandler) -> Dict[str, Any]:
        """Adds the message type as first field "type" to the serialized data."""
        return {"type": self.message_type, **handler(self)}

    def to_json(self) -> str:
        return self.model_dump_json()

    @classmethod
    def from_json(cls: Type[T], json_str: Union[str, bytes, bytearray]) -> T:
        """Create a message from a JSON payload.

        The class is selected by the "type" field. If called on a subclass, e.g.
        ControlCommand.from_json(...), the message must be of that class or a subclass of it.

        Raises:
            MessageDecodeError: if the payload is not a valid message of the expected class.
        """
        try:
            json_dict: Any = json.loads(json_str)
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            raise MessageDecodeError(f"Payload is not valid JSON: {e}") from e

        if not isinstance(json_dict, dict) or "type" not in json_dict:
            raise MessageDecodeError("Payload has no 'type' field")

        message_type: object = json_dict["type"]  # type: ignore[reportUnknownVariableType]
        message_class = _MESSAGE_TYPES.get(message_type) if isinstance(message_type, str) else None
        if message_class is None:
            raise MessageDecodeError(f"Unknown message type '{message_type}'")
        if not issubclass(message_class, cls):
            raise MessageDecodeError(f"Message type '{message_type}' is not a {cls.__name__}")

        try:
            return message_class.model_validate_json(json_str)  # type: ignore[return-value]
        except ValidationError as e:
            raise MessageDecodeError(f"Invalid '{message_type}' message: {e}") from e

    @staticmethod
    def registered_types() -> Dict[str, Type["MQTTData"]]:
        """Return a copy of the registry: message type -> message class."""
        return dict(_MESSAGE_TYPES)


class SensorData(MQTTData):
    """Base class of all sensor data received from the microcontroller.

    Attributes:
        timestamp: time of the measurement in ms, from the clock of the microcontroller
        code: code of the sensor in the serial protocol, see protocol.SENSORS
    """

    timestamp: int
    code: int


class ControlCommand(MQTTData):
    """Base class of all commands, i.e. requests to a component.

    Attributes:
        timestamp: time the command was created in ms since 1970 (utils.get_current_timestamp())
    """

    timestamp: int


class MOSPConfiguration(MQTTData):
    """Represents the current configuration of a MOSP: its id, limits, sensors, actors and their topics.

    Published retained by the platform on mosp/<platform_id>/state/configuration, so the GUI and other
    clients can find all MOSPs on the broker and learn their properties.
    """

    platform_id: str  # id of the MOSP, also part of all its topics
    max_pwm: int  # maximum PWM value of the motors
    sensors: list[dict]  # List of sensors with their configuration
    actors: list[dict]  # List of actors with their configuration
    platform: dict
    nodes: list[str] = []  # names of the nodes running on the Raspberry Pi


#######
# Below are some specific data classes. They can be extended as needed.
#######


### Commands (TO serial)


class PlatformFrequencyCommand(ControlCommand):
    """Sets the frequency of the sensor data sent by the microcontroller.

    The microcontroller sends sensor data only after the frequency was set; the platform node
    sends it once at start.

    Attributes:
        frequency: frequency in Hz
    """

    frequency: int  # in Hz

    @staticmethod
    def to_bytes(command: "PlatformFrequencyCommand", code: int) -> bytes:
        code_bytes = code.to_bytes(2, "little", signed=False)
        freq = command.frequency
        freq_bytes = freq.to_bytes(2, "little", signed=False)
        data = bytearray([])
        data.extend(code_bytes)
        data.extend(freq_bytes)
        return bytes(data)


class PlatformKinematicCommand(ControlCommand):
    """Driving command for the platform, converted into motor commands by the drive node.

    Attributes:
        velocity: velocity of the platform in m/s, positive = forward
        angular_velocity: angular velocity in rad/s, positive = counterclockwise (turning left)
    """

    velocity: float  # in m/s
    angular_velocity: float  # in rad/s


class AutonomousModeCommand(ControlCommand):
    """Request to change the mode of the platform, processed by the platform node.

    The resulting mode is published by the platform node as PlatformModeState.

    Attributes:
        mode: MANUAL_MODE (0), FULL_AUTONOMOUS_MODE (1, not supported yet) or AVOID_OBSTACLES_MODE (2)
    """

    MANUAL_MODE: ClassVar[int] = 0
    FULL_AUTONOMOUS_MODE: ClassVar[int] = 1
    AVOID_OBSTACLES_MODE: ClassVar[int] = 2

    mode: int


class PlatformModeState(MQTTData):
    """Current mode of the platform, published retained by the platform on mosp/<platform_id>/state/mode.

    Nodes that depend on the mode (e.g. obstacle avoidance) and the GUI subscribe to it - also when
    they are started later or run on another computer.

    Attributes:
        mode: one of the modes defined in AutonomousModeCommand (MANUAL_MODE, ...)
    """

    timestamp: int
    mode: int


class MotorCommand(ControlCommand):
    """Sets the PWM of one motor (cmd/motor/left or cmd/motor/right).

    Attributes:
        pwm: -MAX_PWM .. MAX_PWM; the sign is the direction of rotation, 0 stops the motor.
            Values outside this range are rejected: a MotorCommand with pwm=200 cannot be created.
    """

    # The serial protocol sends the PWM in one byte: 7 bits for the magnitude, the highest bit for
    # the direction. A larger magnitude would flip the direction bit - the motor would turn backwards.
    MAX_PWM: ClassVar[int] = 127

    pwm: int = Field(ge=-MAX_PWM, le=MAX_PWM)

    @staticmethod
    def to_bytes(command: "MotorCommand", code: int) -> bytes:
        code_bytes = code.to_bytes(2, "little", signed=False)
        pwm = command.pwm
        # checked again here: an out of range value must never turn into a wrong direction
        if not -MotorCommand.MAX_PWM <= pwm <= MotorCommand.MAX_PWM:
            raise ValueError(f"PWM {pwm} out of range -{MotorCommand.MAX_PWM} .. {MotorCommand.MAX_PWM}")

        if pwm < 0:
            pwm = -pwm  # Take absolute value for PWM magnitude
            pwm |= 0x80  # Set the highest bit to indicate clockwise rotation

        pwm_bytes = pwm.to_bytes(1, "little", signed=False)
        data = bytearray([])
        data.extend(code_bytes)
        data.extend(pwm_bytes)
        return bytes(data)


class EmergencyStopCommand(ControlCommand):
    """Request to stop the platform immediately (active=True) or to release the stop (active=False).

    Sent on cmd/platform/emergency_stop by the GUI, the CLI, ... The safety node
    decides and publishes the result as EmergencyStopState.
    """

    reason: str  # Reason for the emergency stop, e.g., "obstacle detected", "manual stop", etc.
    active: bool = True  # Flag to indicate if the emergency stop is active. Default is True.


class EmergencyStopState(MQTTData):
    """Current emergency stop state, published retained by the safety node on state/emergency_stop.

    The MotorGuard of the serial bridge lets only PWM 0 pass while active, the GUI shows it.

    Attributes:
        active: True while the platform is stopped
        reason: why it was stopped or released, e.g. "manual", "obstacle", "heartbeat lost: gui-1234"
    """

    timestamp: int
    active: bool
    reason: str


class ForwardBlockedState(MQTTData):
    """Whether driving forward is blocked by an obstacle.

    Published retained by the obstacle avoidance on state/forward_blocked. The MotorGuard of the serial bridge drops forward motor commands while
    blocked, stopping and driving backwards are still possible.

    Attributes:
        blocked: True while an obstacle is closer than the threshold of the obstacle avoidance
        distance_mm: distance of the obstacle that caused the block (0 if not blocked)
    """

    timestamp: int
    blocked: bool
    distance_mm: int = 0


class Heartbeat(MQTTData):
    """Sign of life of an operator (GUI, CLI) that controls the platform.

    Sent periodically on cmd/platform/heartbeat. If the heartbeats of an operator stop, the safety node stops the platform.

    Attributes:
        client_id: unique id of the operator
        active: False to sign off (e.g. when closing the GUI) - no emergency stop is triggered then
    """

    timestamp: int
    client_id: str
    active: bool = True


class OnlineState(MQTTData):
    """Whether the controller of a MOSP is running, published retained on state/online.

    "online=False" is the last will of the MQTT connection: the broker publishes it when the
    connection breaks off, so it is also correct after a crash or power loss.
    """

    timestamp: int
    online: bool


################################################################
## Sensor Data (FROM serial)


# each packet has the following structure:
# [code (2 bytes)] [timestamp (4 bytes)] [data (variable length)] [checksum (1 byte)] [0x00 (1 byte)]
class DistanceData(SensorData):
    """Distance measured by the infrared distance sensor.

    Attributes:
        distance_mm: distance in mm
    """

    distance_mm: int

    @staticmethod
    def from_bytes(bytes_data: bytes) -> "DistanceData":
        code = int.from_bytes(bytes_data[0:2], "little", signed=False)
        timestamp = int.from_bytes(bytes_data[2:6], "little", signed=False)
        dist_mm = int(int.from_bytes(bytes_data[6:10], "little", signed=False) * 10 / 58)  # convert to mm
        return DistanceData(timestamp=timestamp, distance_mm=dist_mm, code=code)


class RotationData(SensorData):
    """Speed of a wheel, measured by the microcontroller.

    Attributes:
        rpm: revolutions per minute (no direction)
    """

    rpm: int

    @staticmethod
    def from_bytes(bytes_data: bytes) -> "RotationData":
        code = int.from_bytes(bytes_data[0:2], "little", signed=False)
        timestamp = int.from_bytes(bytes_data[2:6], "little", signed=False)
        rpm = int.from_bytes(bytes_data[6:10], "little", signed=False)
        return RotationData(timestamp=timestamp, rpm=rpm, code=code)


class IMUData(SensorData):
    """Acceleration measured by the inertial measurement unit (IMU).

    Attributes:
        ax: acceleration in x direction, raw value of the sensor
        ay: acceleration in y direction, raw value of the sensor
        az: acceleration in z direction, raw value of the sensor
    """

    ax: int
    ay: int
    az: int

    @staticmethod
    def from_bytes(bytes_data: bytes) -> "IMUData":
        code = int.from_bytes(bytes_data[0:2], "little", signed=False)
        timestamp = int.from_bytes(bytes_data[2:6], "little", signed=False)
        # IMU measurements
        ax_val = int.from_bytes(bytes_data[6:8], "little", signed=True)
        ay_val = int.from_bytes(bytes_data[8:10], "little", signed=True)
        az_val = int.from_bytes(bytes_data[10:12], "little", signed=True)
        return IMUData(timestamp=timestamp, ax=ax_val, ay=ay_val, az=az_val, code=code)


class UltrasonicData(SensorData):
    """Distance measured by the ultrasonic sensor.

    Attributes:
        tof_us: time of flight of the ultrasonic signal (there and back) in us
        dist_mm: distance in mm, calculated from tof_us
    """

    # time of flight per cm distance: the signal travels there and back (2 cm) with the speed of
    # sound (343 m/s at 20 °C) - 2 cm / 343 m/s = 58 us
    US_PER_CM: ClassVar[int] = 58

    tof_us: int
    dist_mm: int  # distance in mm, calculated from tof_us

    @staticmethod
    def from_bytes(bytes_data: bytes) -> "UltrasonicData":
        code = int.from_bytes(bytes_data[0:2], "little", signed=False)
        timestamp = int.from_bytes(bytes_data[2:6], "little", signed=False)
        tof_us = int.from_bytes(bytes_data[6:10], "little", signed=False)
        dist_mm = tof_us * 10 // UltrasonicData.US_PER_CM  # convert to mm
        return UltrasonicData(timestamp=timestamp, tof_us=tof_us, dist_mm=dist_mm, code=code)


class ObstacleData(MQTTData):
    """Obstacle detected, published by the obstacle detector on event/obstacle.

    Attributes:
        distance_mm: The distance to the nearest obstacle in millimeters.
    """

    distance_mm: int
    sources: list[str]  # sources of the obstacle data, e.g., "ultrasonic", "ir_distance", etc.
