"""MQTT topics of a MOSP - the contract between the platform, the nodes, the GUI and other clients.

All topics follow the schema

    mosp/<platform_id>/<kind>/<component>[/<detail>]

with these kinds:

    sensor  measurement from the hardware                     (published by the Raspberry Pi)
    cmd     request to a component, e.g. a motor              (published by GUI and nodes)
    state   current state, retained: new clients get it at once (published by the component itself)
    event   derived information, e.g. a detected obstacle     (published by processing nodes)

The platform_id makes it possible that several platforms share one MQTT broker.

Every topic is declared exactly once, in the class Topics, together with the type of its messages,
a description and whether its messages are retained:

    class Topics:
        IMU = TopicSpec(SENSOR, "imu", IMUData, "Acceleration of the platform (3 axes)")

    Topics.IMU                     # the declaration (TopicSpec): message type, description, ...
    topics = Topics("mosp01")
    topics.IMU                     # the topic of this platform: "mosp/mosp01/sensor/imu"
    topics.IMU.spec.message_type   # IMUData

The topic of a platform is a str (so it can be used wherever a topic string is expected), which
additionally knows its declaration. Therefore the message bus can check that only messages of the
declared type are published on a topic, and a node can subscribe without naming the type again.

Never write topic strings anywhere else in the code - always use a Topics object.
"""

import dataclasses
import typing
from typing import Optional

from .mqtt.mqtt_data import (
    AutonomousModeCommand,
    DistanceData,
    EmergencyStopCommand,
    EmergencyStopState,
    Heartbeat,
    IMUData,
    MOSPConfiguration,
    MotorCommand,
    MQTTData,
    ObstacleData,
    OnlineState,
    PlatformFrequencyCommand,
    PlatformKinematicCommand,
    PlatformModeState,
    RotationData,
    UltrasonicData,
)
from .platform_id import PLATFORM_ID_PATTERN, validate_platform_id

__all__ = [
    "ALL_PLATFORM_CONFIGURATIONS",
    "ALL_PLATFORM_ONLINE_STATES",
    "PLATFORM_ID_PATTERN",
    "Topic",
    "TopicSpec",
    "Topics",
    "platform_id_from_topic",
    "validate_platform_id",
]

ROOT = "mosp"

SENSOR = "sensor"
CMD = "cmd"
STATE = "state"
EVENT = "event"

M = typing.TypeVar("M", bound=MQTTData)


@dataclasses.dataclass(frozen=True)
class TopicSpec(typing.Generic[M]):
    """Declaration of a topic, see module documentation.

    kind:         SENSOR, CMD, STATE or EVENT
    path:         rest of the topic after the kind, e.g. "wheel_rpm/left"
    message_type: the only message class allowed on this topic
    description:  what the messages mean (also used for the documentation)
    retained:     True: the broker keeps the last message and delivers it to later subscribers
    """

    kind: str
    path: str
    message_type: typing.Type[M]
    description: str
    retained: bool = False

    def __set_name__(self, owner: type, name: str) -> None:
        # name of the attribute in Topics, e.g. "IMU" (frozen dataclass: set via object.__setattr__)
        object.__setattr__(self, "name", name)

    @typing.overload
    def __get__(self, instance: None, owner: type) -> "TopicSpec[M]": ...

    @typing.overload
    def __get__(self, instance: "Topics", owner: type) -> "Topic[M]": ...

    def __get__(self, instance: Optional["Topics"], owner: type) -> "TopicSpec[M] | Topic[M]":
        """Topics.IMU returns the declaration, topics.IMU the topic of the platform (descriptor protocol)."""
        if instance is None:
            return self
        return Topic(f"{instance.prefix}/{self.kind}/{self.path}", self)

    def for_all_platforms(self) -> str:
        """Topic filter for this topic of all platforms on the broker, e.g. "mosp/+/state/online"."""
        return f"{ROOT}/+/{self.kind}/{self.path}"


class Topic(str, typing.Generic[M]):
    """A topic of one platform, e.g. "mosp/mosp01/sensor/imu" - a str that knows its declaration."""

    spec: TopicSpec[M]

    def __new__(cls, topic: str, spec: TopicSpec[M]) -> "Topic[M]":
        instance = super().__new__(cls, topic)
        instance.spec = spec
        return instance

    def check(self, message: MQTTData) -> None:
        """Raise TypeError if the message is not of the declared type of this topic."""
        if not isinstance(message, self.spec.message_type):
            raise TypeError(
                f"{type(message).__name__} must not be published on {self} "
                f"(Topics.{getattr(self.spec, 'name', '?')} expects {self.spec.message_type.__name__})"
            )


class Topics:
    """All MQTT topics of one MOSP, identified by its platform id."""

    # fmt: off
    # --- sensors (published by the serial bridge) -----------------------------------------------------
    IMU = TopicSpec(SENSOR, "imu", IMUData, "Acceleration of the platform (3 axes, raw values)")
    WHEEL_RPM_LEFT = TopicSpec(SENSOR, "wheel_rpm/left", RotationData, "Speed of the left wheel in rpm")
    WHEEL_RPM_RIGHT = TopicSpec(SENSOR, "wheel_rpm/right", RotationData, "Speed of the right wheel in rpm")
    ULTRASONIC = TopicSpec(SENSOR, "ultrasonic", UltrasonicData, "Distance measured by the ultrasonic sensor")
    IR_DISTANCE = TopicSpec(SENSOR, "ir_distance", DistanceData, "Distance measured by the infrared sensor")

    # --- commands -------------------------------------------------------------------------------------------
    MOTOR_LEFT = TopicSpec(CMD, "motor/left", MotorCommand, "PWM of the left motor (-max_pwm .. max_pwm)")
    MOTOR_RIGHT = TopicSpec(CMD, "motor/right", MotorCommand, "PWM of the right motor (-max_pwm .. max_pwm)")
    PLATFORM_FREQUENCY = TopicSpec(CMD, "platform/frequency", PlatformFrequencyCommand,
                                   "Frequency of the sensor data sent by the microcontroller", retained=True)
    PLATFORM_MODE = TopicSpec(CMD, "platform/mode", AutonomousModeCommand, "Request to change the mode")
    PLATFORM_DRIVE = TopicSpec(CMD, "platform/drive", PlatformKinematicCommand,
                               "Driving command: velocity and angular velocity")
    EMERGENCY_STOP = TopicSpec(CMD, "platform/emergency_stop", EmergencyStopCommand,
                               "Request to stop or release the platform, decided by the safety node")
    HEARTBEAT = TopicSpec(CMD, "platform/heartbeat", Heartbeat,
                          "Sign of life of an operator (GUI, CLI); missing heartbeats stop the platform")

    # --- states (retained) ------------------------------------------------------------------------------------
    CONFIGURATION = TopicSpec(STATE, "configuration", MOSPConfiguration,
                              "Configuration of the platform: id, max PWM, sensors, nodes", retained=True)
    MODE = TopicSpec(STATE, "mode", PlatformModeState, "Current mode of the platform", retained=True)
    EMERGENCY_STOP_STATE = TopicSpec(STATE, "emergency_stop", EmergencyStopState,
                                     "Whether the platform is stopped, published by the safety node", retained=True)
    ONLINE = TopicSpec(STATE, "online", OnlineState,
                       "Whether the controller runs (offline: last will of its MQTT connection)", retained=True)

    # --- events -------------------------------------------------------------------------------------------------
    OBSTACLE = TopicSpec(EVENT, "obstacle", ObstacleData, "Obstacle closer than the detection threshold")
    # fmt: on

    def __init__(self, platform_id: str):
        self.platform_id = validate_platform_id(platform_id)
        self.prefix = f"{ROOT}/{platform_id}"

        # topic filters with wildcards (no declarations: they match several topics)
        self.ALL_SENSORS = f"{self.prefix}/{SENSOR}/#"
        self.ALL_PLATFORM_COMMANDS = f"{self.prefix}/{CMD}/platform/#"

    def of(self, spec: TopicSpec[M]) -> Topic[M]:
        """The topic of this platform for a declaration: topics.of(Topics.IMU) is the same as topics.IMU."""
        return spec.__get__(self, type(self))

    @classmethod
    def specs(cls) -> typing.List[TopicSpec]:
        """All topic declarations, e.g. to generate the documentation."""
        return [value for value in vars(cls).values() if isinstance(value, TopicSpec)]

    def __repr__(self) -> str:
        return f"Topics(platform_id={self.platform_id!r})"


# configurations of all MOSPs on the broker (retained), used by GUI and CLI to find the available MOSPs
ALL_PLATFORM_CONFIGURATIONS = Topics.CONFIGURATION.for_all_platforms()
# online state of all MOSPs on the broker (retained, last will of the controller)
ALL_PLATFORM_ONLINE_STATES = Topics.ONLINE.for_all_platforms()


def platform_id_from_topic(topic: str) -> Optional[str]:
    """Return the platform id of a MOSP topic ("mosp/mosp01/sensor/imu" -> "mosp01"), None for other topics."""
    parts = topic.split("/")
    if len(parts) < 3 or parts[0] != ROOT or not PLATFORM_ID_PATTERN.match(parts[1]):
        return None
    return parts[1]
