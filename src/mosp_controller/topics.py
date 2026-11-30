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

import re
from typing import Optional

ROOT = "mosp"

SENSOR = "sensor"
CMD = "cmd"
STATE = "state"
EVENT = "event"

# characters allowed in a platform id. "/", "+" and "#" would break the topic schema and MQTT wildcards.
PLATFORM_ID_PATTERN = re.compile(r"^[a-z0-9_-]+$")


def validate_platform_id(platform_id: str) -> str:
    """Return platform_id if it is valid, raise ValueError otherwise."""
    if not isinstance(platform_id, str) or not PLATFORM_ID_PATTERN.match(platform_id):
        raise ValueError(
            f"Invalid platform id '{platform_id}': only lowercase letters, digits, '_' and '-' are allowed (e.g. 'mosp01')"
        )
    return platform_id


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
