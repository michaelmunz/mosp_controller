"""MQTT topics of a MOSP.

All topics follow the schema

    mosp/<platform_id>/<kind>/<component>[/<detail>]

with these kinds:

    sensor  measurement from the hardware                     (published by the Raspberry Pi)
    cmd     request to a component, e.g. a motor              (published by GUI and nodes)
    state   current state, retained: new clients get it at once (published by the component itself)
    event   derived information, e.g. a detected obstacle     (published by processing nodes)

The platform_id makes it possible that several platforms share one MQTT broker.

Never write topic strings anywhere else in the code - always use a Topics object:

    topics = Topics("mosp01")
    topics.IMU                      # "mosp/mosp01/sensor/imu"
    topics.sensor("ultrasonic")     # "mosp/mosp01/sensor/ultrasonic"
"""

from typing import Optional

from .mqtt.mqtt_data import (
    AutonomousModeCommand,
    DistanceData,
    EmergencyStopCommand,
    EmergencyStopState,
    ForwardBlockedState,
    Heartbeat,
    IMUData,
    MOSPConfiguration,
    MotorCommand,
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
    "TOPIC_TABLE",
    "Topics",
    "platform_id_from_topic",
    "validate_platform_id",
]

ROOT = "mosp"

SENSOR = "sensor"
CMD = "cmd"
STATE = "state"
EVENT = "event"


# configurations of all MOSPs on the broker (retained), used by GUI and CLI to find the available MOSPs
ALL_PLATFORM_CONFIGURATIONS = f"{ROOT}/+/{STATE}/configuration"
# online state of all MOSPs on the broker (retained, last will of the controller)
ALL_PLATFORM_ONLINE_STATES = f"{ROOT}/+/{STATE}/online"


def platform_id_from_topic(topic: str) -> Optional[str]:
    """Return the platform id of a MOSP topic ("mosp/mosp01/sensor/imu" -> "mosp01"), None for other topics."""
    parts = topic.split("/")
    if len(parts) < 3 or parts[0] != ROOT or not PLATFORM_ID_PATTERN.match(parts[1]):
        return None
    return parts[1]


class Topics:
    """All MQTT topics of one MOSP, identified by its platform id."""

    def __init__(self, platform_id: str):
        self.platform_id = validate_platform_id(platform_id)
        self.prefix = f"{ROOT}/{platform_id}"

        # sensors
        self.IMU = self.sensor("imu")
        self.WHEEL_RPM_LEFT = self.sensor("wheel_rpm", "left")
        self.WHEEL_RPM_RIGHT = self.sensor("wheel_rpm", "right")
        self.ULTRASONIC = self.sensor("ultrasonic")
        self.IR_DISTANCE = self.sensor("ir_distance")
        self.ALL_SENSORS = self.sensor("#")

        # commands
        self.MOTOR_LEFT = self.cmd("motor", "left")
        self.MOTOR_RIGHT = self.cmd("motor", "right")
        self.PLATFORM_FREQUENCY = self.cmd("platform", "frequency")
        self.PLATFORM_MODE = self.cmd("platform", "mode")
        self.PLATFORM_DRIVE = self.cmd("platform", "drive")  # kinematic command (v, omega)
        self.EMERGENCY_STOP = self.cmd("platform", "emergency_stop")  # requests, decided by the safety node
        self.HEARTBEAT = self.cmd("platform", "heartbeat")  # sign of life of the operator (GUI, CLI)
        self.ALL_PLATFORM_COMMANDS = self.cmd("platform", "#")

        # states (retained)
        self.CONFIGURATION = self.state("configuration")
        self.MODE = self.state("mode")
        self.EMERGENCY_STOP_STATE = self.state("emergency_stop")
        self.FORWARD_BLOCKED = self.state("forward_blocked")
        self.ONLINE = self.state("online")

        # events
        self.OBSTACLE = self.event("obstacle")

    def sensor(self, *parts: str) -> str:
        return self._topic(SENSOR, *parts)

    def cmd(self, *parts: str) -> str:
        return self._topic(CMD, *parts)

    def state(self, *parts: str) -> str:
        return self._topic(STATE, *parts)

    def event(self, *parts: str) -> str:
        return self._topic(EVENT, *parts)

    def _topic(self, kind: str, *parts: str) -> str:
        if not parts:
            raise ValueError("A topic needs at least one part after the kind")
        return "/".join((self.prefix, kind) + parts)

    def __repr__(self) -> str:
        return f"Topics(platform_id={self.platform_id!r})"


# Message type, retained flag and meaning of every topic of Topics - used for the generated
# documentation (scripts/gen_docs.py); a test checks that it matches the class Topics.
# fmt: off
TOPIC_TABLE = [
    # attribute in Topics     message type               retained  meaning
    ("IMU",                   IMUData,                   False, "Acceleration of the platform (3 axes, raw values)"),
    ("WHEEL_RPM_LEFT",        RotationData,              False, "Speed of the left wheel in rpm"),
    ("WHEEL_RPM_RIGHT",       RotationData,              False, "Speed of the right wheel in rpm"),
    ("ULTRASONIC",            UltrasonicData,            False, "Distance measured by the ultrasonic sensor"),
    ("IR_DISTANCE",           DistanceData,              False, "Distance measured by the infrared sensor"),
    ("MOTOR_LEFT",            MotorCommand,              False, "PWM of the left motor (-max_pwm .. max_pwm); a retained 0 is sent by the safety node at start"),
    ("MOTOR_RIGHT",           MotorCommand,              False, "PWM of the right motor (-max_pwm .. max_pwm); a retained 0 is sent by the safety node at start"),
    ("PLATFORM_FREQUENCY",    PlatformFrequencyCommand,  True,  "Frequency of the sensor data sent by the microcontroller"),
    ("PLATFORM_MODE",         AutonomousModeCommand,     False, "Request to change the mode"),
    ("PLATFORM_DRIVE",        PlatformKinematicCommand,  False, "Driving command: velocity (m/s) and angular velocity (rad/s), converted by the drive node"),
    ("EMERGENCY_STOP",        EmergencyStopCommand,      False, "Request to stop or release the platform, decided by the safety node"),
    ("HEARTBEAT",             Heartbeat,                 False, "Sign of life of an operator (GUI, CLI); missing heartbeats stop the platform"),
    ("CONFIGURATION",         MOSPConfiguration,         True,  "Configuration of the platform: id, max PWM, sensors, nodes"),
    ("MODE",                  PlatformModeState,         True,  "Current mode of the platform"),
    ("EMERGENCY_STOP_STATE",  EmergencyStopState,        True,  "Whether the platform is stopped, published by the safety node"),
    ("FORWARD_BLOCKED",       ForwardBlockedState,       True,  "Whether driving forward is blocked by an obstacle (obstacle avoidance)"),
    ("ONLINE",                OnlineState,               True,  "Whether the controller runs (offline: last will of its MQTT connection)"),
    ("OBSTACLE",              ObstacleData,              False, "Obstacle closer than the detection threshold"),
]
# fmt: on
