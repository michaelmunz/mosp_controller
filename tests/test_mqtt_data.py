import json
import logging
import typing

import pytest

from mosp_controller.mqtt.mqtt_client import BasicMQTTClient
from mosp_controller.mqtt.mqtt_data import (
    AutonomousModeCommand,
    ControlCommand,
    DistanceData,
    EmergencyStopCommand,
    EmergencyStopState,
    Heartbeat,
    IMUData,
    MessageDecodeError,
    MOSPConfiguration,
    MotorCommand,
    MQTTData,
    ObstacleData,
    OnlineState,
    PlatformFrequencyCommand,
    PlatformKinematicCommand,
    PlatformModeState,
    RotationData,
    SensorData,
    UltrasonicData,
)

# One example per message type. If a new message type is added, test_every_message_type_has_example
# fails until an example is added here - this way every message is covered by the round trip test.
EXAMPLES: typing.List[MQTTData] = [
    SensorData(timestamp=123456789, code=42),
    ControlCommand(timestamp=123456789),
    MOSPConfiguration(
        platform_id="mosp01", max_pwm=127, sensors=[{"sensor_id": "imu"}], actors=[], platform={"client_id": "platform"}
    ),
    PlatformFrequencyCommand(timestamp=1, frequency=120),
    PlatformKinematicCommand(timestamp=1, velocity=0.2, angular_velocity=-0.5),
    AutonomousModeCommand(timestamp=1, mode=AutonomousModeCommand.AVOID_OBSTACLES_MODE),
    PlatformModeState(timestamp=1, mode=AutonomousModeCommand.MANUAL_MODE),
    MotorCommand(timestamp=1, pwm=-50),
    EmergencyStopCommand(timestamp=1, reason="manual", active=True),
    EmergencyStopState(timestamp=1, active=True, reason="obstacle"),
    Heartbeat(timestamp=1, client_id="gui-1234", active=True),
    OnlineState(timestamp=1, online=True),
    DistanceData(timestamp=1, code=0x00B5, distance_mm=250),
    RotationData(timestamp=1, code=0x635, rpm=120),
    IMUData(timestamp=1, code=0x00B4, ax=-100, ay=0, az=16384),
    UltrasonicData(timestamp=1, code=0x601, tof_us=1160, dist_mm=200),
    ObstacleData(distance_mm=180, sources=["ultrasonic"]),
]


def test_every_message_type_has_example():
    own_types = {
        name for name, cls in MQTTData.registered_types().items() if cls.__module__.startswith("mosp_controller.")
    }
    example_types = {example.message_type for example in EXAMPLES}
    assert own_types == example_types


@pytest.mark.parametrize("message", EXAMPLES, ids=lambda m: m.message_type)
def test_json_round_trip(message: MQTTData):
    json_str = message.to_json()
    restored = MQTTData.from_json(json_str)

    assert type(restored) is type(message)
    assert restored == message
    assert restored.to_json() == json_str


def test_json_contains_type_as_first_field():
    json_dict = json.loads(MotorCommand(timestamp=1, pwm=50).to_json())

    assert list(json_dict) == ["type", "timestamp", "pwm"]
    assert json_dict["type"] == "MotorCommand"


def test_from_json_on_subclass_returns_that_class():
    restored = SensorData.from_json(SensorData(timestamp=123456789, code=42).to_json())
    assert isinstance(restored, SensorData)

    restored = ControlCommand.from_json(MotorCommand(timestamp=1, pwm=10).to_json())
    assert isinstance(restored, MotorCommand)


def test_from_json_accepts_bytes():
    payload = MotorCommand(timestamp=1, pwm=10).to_json().encode("utf-8")
    assert MQTTData.from_json(payload) == MotorCommand(timestamp=1, pwm=10)


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param("not json", id="invalid JSON"),
        pytest.param(b"\xff\xfe", id="invalid UTF-8"),
        pytest.param("[1, 2, 3]", id="no JSON object"),
        pytest.param('{"timestamp": 1, "pwm": 10}', id="missing type"),
        pytest.param('{"type": "NoSuchMessage"}', id="unknown type"),
        pytest.param('{"type": "BaseModel"}', id="type is not a message"),
        pytest.param('{"type": ["MotorCommand"]}', id="type is not a string"),
        pytest.param('{"type": "MotorCommand", "timestamp": 1}', id="missing field"),
        pytest.param('{"type": "MotorCommand", "timestamp": 1, "pwm": "fast"}', id="wrong field type"),
    ],
)
def test_from_json_rejects_invalid_payload(payload: typing.Union[str, bytes]):
    with pytest.raises(MessageDecodeError):
        MQTTData.from_json(payload)


def test_from_json_rejects_message_of_other_class():
    sensor_json = SensorData(timestamp=1, code=42).to_json()
    with pytest.raises(MessageDecodeError, match="is not a ControlCommand"):
        ControlCommand.from_json(sensor_json)


def test_explicit_message_type():
    class RenamedTestMessage(MQTTData):
        message_type = "test.explicit_message_type"
        value: int

    json_str = RenamedTestMessage(value=3).to_json()

    assert json.loads(json_str)["type"] == "test.explicit_message_type"
    assert MQTTData.from_json(json_str) == RenamedTestMessage(value=3)


def test_duplicate_message_type_is_rejected():
    with pytest.raises(TypeError, match="already defined"):

        class MotorCommand(MQTTData):  # same name as the existing MotorCommand  # noqa: F811
            pwm: int


class _RecordingClient(BasicMQTTClient):
    """BasicMQTTClient without broker connection, records received messages."""

    def __init__(self):  # does not call super().__init__, which would connect to the broker
        self.logger = logging.getLogger("RecordingClient")
        self.received: typing.List[typing.Tuple[MQTTData, str]] = []

    def on_mqtt_data(self, data: MQTTData, topic: str) -> None:
        self.received.append((data, topic))


class _FakeMessage:
    def __init__(self, topic: str, payload: bytes):
        self.topic = topic
        self.payload = payload


def test_on_message_drops_invalid_message_and_keeps_working():
    client = _RecordingClient()

    client.on_message(None, None, _FakeMessage("commands/motor/motor_left", b'{"type": "NoSuchMessage"}'))  # type: ignore[arg-type]
    client.on_message(None, None, _FakeMessage("commands/motor/motor_left", b"garbage"))  # type: ignore[arg-type]
    valid = MotorCommand(timestamp=1, pwm=10)
    client.on_message(None, None, _FakeMessage("commands/motor/motor_left", valid.to_json().encode()))  # type: ignore[arg-type]

    assert client.received == [(valid, "commands/motor/motor_left")]
