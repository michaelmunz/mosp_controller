"""Tests of the serial protocol tables and the SerialBridge node - without hardware and broker."""

import struct
import typing

import pytest

from mosp_controller.core import InMemoryBus
from mosp_controller.mqtt.mqtt_data import (
    EmergencyStopCommand,
    EmergencyStopState,
    IMUData,
    MotorCommand,
    PlatformFrequencyCommand,
    RotationData,
    SensorData,
    UltrasonicData,
)
from mosp_controller.nodes.serial_bridge import SerialBridge
from mosp_controller.protocol import ACTUATORS, SENSORS, Sensor
from mosp_controller.topics import Topics


class FakeSerial:
    """Replaces the SerialInterface: records written frames, injects received frames."""

    def __init__(self):
        self.clients: typing.Dict[int, typing.Any] = {}
        self.written: typing.List[bytes] = []

    def register_client(self, client: typing.Any, code: int) -> None:
        self.clients[code] = client

    def encode_and_write(self, data: bytes) -> None:
        self.written.append(data)

    def receive(self, frame: bytes) -> bool:
        """What the SerialInterface does for a received, decoded frame."""
        code = int.from_bytes(frame[0:2], "little")
        return self.clients[code].on_serial_data(frame)


CHECKSUM = b"\x00"  # the frame passed to the bridge still contains the checksum byte


def frame(code: int, timestamp: int, data: bytes) -> bytes:
    return struct.pack("<HI", code, timestamp) + data + CHECKSUM


# example frame and expected message for every message type of SENSORS
EXAMPLES: typing.Dict[type, typing.Callable[[Sensor], typing.Tuple[bytes, SensorData]]] = {
    IMUData: lambda s: (
        frame(s.code, 1000, struct.pack("<hhh", -100, 0, 16384)),
        IMUData(timestamp=1000, code=s.code, ax=-100, ay=0, az=16384),
    ),
    RotationData: lambda s: (
        frame(s.code, 2000, struct.pack("<I", 120)),
        RotationData(timestamp=2000, code=s.code, rpm=120),
    ),
    UltrasonicData: lambda s: (
        frame(s.code, 3000, struct.pack("<I", 1160)),  # 1160 us time of flight = 200 mm
        UltrasonicData(timestamp=3000, code=s.code, tof_us=1160, dist_mm=200),
    ),
}


@pytest.fixture
def topics() -> Topics:
    return Topics("test")


@pytest.fixture
def bus() -> InMemoryBus:
    return InMemoryBus()


@pytest.fixture
def serial() -> FakeSerial:
    return FakeSerial()


@pytest.fixture
def bridge(bus: InMemoryBus, topics: Topics, serial: FakeSerial) -> SerialBridge:
    node = SerialBridge(bus, topics, serial)
    node.start()
    serial.written.clear()  # frames written at start, see test_motors_stopped_at_start
    return node


# --- tables -------------------------------------------------------------------------------------------


def test_codes_and_names_are_unique():
    codes = [entry.code for entry in [*SENSORS, *ACTUATORS]]
    names = [entry.name for entry in [*SENSORS, *ACTUATORS]]
    assert len(codes) == len(set(codes)), "a code is used twice"
    assert len(names) == len(set(names)), "a name is used twice"


def test_topics_exist(topics: Topics):
    for entry in [*SENSORS, *ACTUATORS]:
        assert isinstance(getattr(topics, entry.topic, None), str), f"Topics has no attribute {entry.topic}"


def test_message_types_can_be_converted():
    for sensor in SENSORS:
        assert hasattr(sensor.message_type, "from_bytes"), f"{sensor.message_type.__name__} has no from_bytes()"
    for actuator in ACTUATORS:
        assert hasattr(actuator.message_type, "to_bytes"), f"{actuator.message_type.__name__} has no to_bytes()"


def test_every_sensor_type_has_example():
    """Guard: a new message type in SENSORS needs an example in EXAMPLES."""
    assert {sensor.message_type for sensor in SENSORS} <= set(EXAMPLES)


# --- microcontroller -> bus ----------------------------------------------------------------------------


@pytest.mark.parametrize("sensor", SENSORS, ids=lambda s: s.name)
def test_sensor_frame_is_published(bridge: SerialBridge, bus: InMemoryBus, topics: Topics, serial: FakeSerial, sensor):
    raw, expected = EXAMPLES[sensor.message_type](sensor)

    assert serial.receive(raw)

    assert bus.messages(getattr(topics, sensor.topic)) == [expected]


def test_unknown_code_is_not_handled(bridge: SerialBridge):
    assert not bridge.on_serial_data(frame(0x7FFF, 1, b""))


# --- bus -> microcontroller ----------------------------------------------------------------------------


def test_motor_command_is_written(bridge: SerialBridge, bus: InMemoryBus, topics: Topics, serial: FakeSerial):
    command = MotorCommand(timestamp=1, pwm=-50)

    bus.publish(topics.MOTOR_LEFT, command)

    assert serial.written == [MotorCommand.to_bytes(command, code=0x0200)]
    assert serial.written[0] == b"\x00\x02\xb2"  # code 0x0200, PWM 50 with direction bit 0x80


def test_frequency_command_is_written(bridge: SerialBridge, bus: InMemoryBus, topics: Topics, serial: FakeSerial):
    bus.publish(topics.PLATFORM_FREQUENCY, PlatformFrequencyCommand(timestamp=1, frequency=40))

    # reference frame "platform frequency 40 Hz", see test_cobs.py
    assert serial.written == [b"\x63\x00\x28\x00"]


def test_command_of_wrong_type_is_ignored(bridge: SerialBridge, bus: InMemoryBus, topics: Topics, serial: FakeSerial):
    bus.publish(topics.MOTOR_LEFT, PlatformFrequencyCommand(timestamp=1, frequency=40))

    assert serial.written == []


# --- emergency stop ---------------------------------------------------------------------------------------


def written_pwm(serial: FakeSerial) -> typing.List[typing.Tuple[int, int]]:
    """(code, pwm byte) of all written motor frames."""
    return [(int.from_bytes(f[0:2], "little"), f[2]) for f in serial.written]


def test_emergency_stop_stops_motors(bridge: SerialBridge, bus: InMemoryBus, topics: Topics, serial: FakeSerial):
    bus.publish(topics.EMERGENCY_STOP_STATE, EmergencyStopState(timestamp=1, active=True, reason="test"))

    # both motors to PWM 0, each sent twice
    assert sorted(written_pwm(serial)) == [(0x0200, 0), (0x0200, 0), (0x0201, 0), (0x0201, 0)]
    assert bridge.emergency_stop_active


def test_motor_commands_ignored_during_emergency_stop(
    bridge: SerialBridge, bus: InMemoryBus, topics: Topics, serial: FakeSerial
):
    bus.publish(topics.EMERGENCY_STOP_STATE, EmergencyStopState(timestamp=1, active=True, reason="test"))
    serial.written.clear()

    bus.publish(topics.MOTOR_LEFT, MotorCommand(timestamp=2, pwm=80))
    assert serial.written == []

    # actuators without safe state are not affected
    bus.publish(topics.PLATFORM_FREQUENCY, PlatformFrequencyCommand(timestamp=2, frequency=40))
    assert serial.written == [b"\x63\x00\x28\x00"]


def test_emergency_stop_release(bridge: SerialBridge, bus: InMemoryBus, topics: Topics, serial: FakeSerial):
    bus.publish(topics.EMERGENCY_STOP_STATE, EmergencyStopState(timestamp=1, active=True, reason="test"))
    bus.publish(topics.EMERGENCY_STOP_STATE, EmergencyStopState(timestamp=2, active=False, reason="release"))
    serial.written.clear()

    bus.publish(topics.MOTOR_RIGHT, MotorCommand(timestamp=3, pwm=80))

    assert written_pwm(serial) == [(0x0201, 80)]
    assert not bridge.emergency_stop_active


def test_motors_stopped_at_start(bus: InMemoryBus, topics: Topics, serial: FakeSerial):
    """After a crash of the Raspberry Pi the motors may still run: the bridge stops them at start."""
    SerialBridge(bus, topics, serial).start()

    assert sorted(written_pwm(serial)) == [(0x0200, 0), (0x0200, 0), (0x0201, 0), (0x0201, 0)]


def test_emergency_stop_requests_are_not_enforced_directly(
    bridge: SerialBridge, bus: InMemoryBus, topics: Topics, serial: FakeSerial
):
    """The bridge follows only the state of the safety node, not the requests."""
    bus.publish(topics.EMERGENCY_STOP, EmergencyStopCommand(timestamp=1, reason="test"))

    assert serial.written == [] and not bridge.emergency_stop_active


@pytest.mark.parametrize(
    "pwm, pwm_byte",
    [(0, 0x00), (1, 0x01), (127, 0x7F), (-1, 0x81), (-127, 0xFF)],
)
def test_motor_frame_encoding(pwm: int, pwm_byte: int):
    """Highest bit: direction (set for negative PWM), lower 7 bits: magnitude."""
    assert MotorCommand.to_bytes(MotorCommand(timestamp=1, pwm=pwm), code=0x0200) == bytes([0x00, 0x02, pwm_byte])


def test_motor_frame_rejects_out_of_range_pwm():
    """Even if a MotorCommand bypassed the validation, no frame with a flipped direction is sent."""
    command = MotorCommand.model_construct(timestamp=1, pwm=200)  # model_construct: no validation
    with pytest.raises(ValueError):
        MotorCommand.to_bytes(command, code=0x0200)
