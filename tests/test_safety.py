"""Tests of the safety node (emergency stop state machine, heartbeat watchdog) with a fake clock."""

import time
import typing

import pytest

from mosp_controller.core import InMemoryBus
from mosp_controller.mqtt.mqtt_data import EmergencyStopCommand, EmergencyStopState, Heartbeat, MotorCommand
from mosp_controller.nodes.safety import SafetyNode, SafetyState
from mosp_controller.nodes.guards import MotorGuard
from mosp_controller.nodes.serial_bridge import SerialBridge
from mosp_controller.topics import Topics


class FakeClock:
    """Time that only moves when the test says so."""

    def __init__(self):
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def bus() -> InMemoryBus:
    return InMemoryBus()


@pytest.fixture
def topics() -> Topics:
    return Topics("test")


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def safety(bus: InMemoryBus, topics: Topics, clock: FakeClock) -> SafetyNode:
    # check_interval_s=0: no background thread, the test calls check_heartbeats()
    node = SafetyNode(bus, topics, heartbeat_timeout_s=1.0, check_interval_s=0, clock=clock)
    node.start()
    return node


def states(bus: InMemoryBus, topics: Topics) -> typing.List[typing.Tuple[bool, str]]:
    return [(s.active, s.reason) for s in bus.messages(topics.EMERGENCY_STOP_STATE)]  # type: ignore[attr-defined]


def request(bus: InMemoryBus, topics: Topics, active: bool, reason: str) -> None:
    bus.publish(topics.EMERGENCY_STOP, EmergencyStopCommand(timestamp=1, reason=reason, active=active))


def heartbeat(bus: InMemoryBus, topics: Topics, client: str = "gui-1", active: bool = True) -> None:
    bus.publish(topics.HEARTBEAT, Heartbeat(timestamp=1, client_id=client, active=active))


# --- state machine -----------------------------------------------------------------------------------------


def test_starts_running_and_publishes_state(safety: SafetyNode, bus: InMemoryBus, topics: Topics):
    assert safety.state == SafetyState.RUNNING
    assert states(bus, topics) == [(False, "start")]


def test_request_stops_and_release_starts(safety: SafetyNode, bus: InMemoryBus, topics: Topics):
    request(bus, topics, True, "manual")
    assert safety.state == SafetyState.STOPPED

    request(bus, topics, False, "manual_release")
    assert safety.state == SafetyState.RUNNING

    assert states(bus, topics) == [(False, "start"), (True, "manual"), (False, "manual_release")]


def test_repeated_requests_publish_only_transitions(safety: SafetyNode, bus: InMemoryBus, topics: Topics):
    """E.g. obstacle avoidance sends a request for every measurement: only the first one counts."""
    for _ in range(5):
        request(bus, topics, True, "obstacle")

    assert states(bus, topics) == [(False, "start"), (True, "obstacle")]


def test_stop_is_latching(safety: SafetyNode, bus: InMemoryBus, topics: Topics):
    """The platform stays stopped until it is released - also if there is no new request."""
    request(bus, topics, True, "obstacle")
    heartbeat(bus, topics)
    safety.check_heartbeats()

    assert safety.state == SafetyState.STOPPED


def test_state_is_retained(safety: SafetyNode, bus: InMemoryBus, topics: Topics):
    """A client that connects later (e.g. the GUI) gets the current state at once."""
    request(bus, topics, True, "manual")
    received: typing.List[EmergencyStopState] = []

    bus.subscribe(topics.EMERGENCY_STOP_STATE, lambda topic, message: received.append(message))  # type: ignore[arg-type]

    assert [(s.active, s.reason) for s in received] == [(True, "manual")]


# --- heartbeat watchdog ------------------------------------------------------------------------------------


def test_no_watchdog_without_heartbeat(safety: SafetyNode, clock: FakeClock):
    """Without heartbeats (e.g. only the CLI of an old version) the watchdog is not armed."""
    clock.advance(100)
    safety.check_heartbeats()

    assert safety.state == SafetyState.RUNNING


def test_regular_heartbeats_keep_running(safety: SafetyNode, bus: InMemoryBus, topics: Topics, clock: FakeClock):
    for _ in range(20):
        heartbeat(bus, topics)
        clock.advance(0.2)
        safety.check_heartbeats()

    assert safety.state == SafetyState.RUNNING


def test_lost_heartbeat_stops(safety: SafetyNode, bus: InMemoryBus, topics: Topics, clock: FakeClock):
    heartbeat(bus, topics, "gui-1")
    clock.advance(0.9)
    safety.check_heartbeats()
    assert safety.state == SafetyState.RUNNING

    clock.advance(0.2)  # 1.1 s since the last heartbeat
    safety.check_heartbeats()

    assert safety.state == SafetyState.STOPPED
    assert states(bus, topics)[-1] == (True, "heartbeat lost: gui-1")


def test_lost_heartbeat_stops_only_once(safety: SafetyNode, bus: InMemoryBus, topics: Topics, clock: FakeClock):
    heartbeat(bus, topics)
    clock.advance(2)
    safety.check_heartbeats()
    request(bus, topics, False, "manual_release")  # operator releases (e.g. after reconnecting)

    clock.advance(2)
    safety.check_heartbeats()  # the lost operator was disarmed, no second stop

    assert safety.state == SafetyState.RUNNING


def test_sign_off_disarms_watchdog(safety: SafetyNode, bus: InMemoryBus, topics: Topics, clock: FakeClock):
    heartbeat(bus, topics, active=True)
    heartbeat(bus, topics, active=False)  # GUI closed properly
    clock.advance(10)
    safety.check_heartbeats()

    assert safety.state == SafetyState.RUNNING


def test_one_of_two_operators_lost(safety: SafetyNode, bus: InMemoryBus, topics: Topics, clock: FakeClock):
    """If one operator loses the connection, it no longer controls the platform: stop."""
    for _ in range(10):
        heartbeat(bus, topics, "gui-1")
        if clock.now < 1000.5:
            heartbeat(bus, topics, "gui-2")  # gui-2 is lost after 0.5 s
        clock.advance(0.2)
        safety.check_heartbeats()

    assert states(bus, topics)[-1] == (True, "heartbeat lost: gui-2")


def test_watchdog_runs_periodically(bus: InMemoryBus, topics: Topics):
    """With check_interval_s > 0 the node checks by itself (real time, short timeout)."""
    node = SafetyNode(bus, topics, heartbeat_timeout_s=0.05, check_interval_s=0.01)
    node.start()
    try:
        heartbeat(bus, topics)
        for _ in range(100):
            if node.state == SafetyState.STOPPED:
                break
            time.sleep(0.01)
        assert node.state == SafetyState.STOPPED
    finally:
        node.stop()


# --- together with the serial bridge ---------------------------------------------------------------------


class FakeSerial:
    def __init__(self):
        self.written: typing.List[bytes] = []

    def register_client(self, client: typing.Any, code: int) -> None:
        pass

    def encode_and_write(self, data: bytes) -> None:
        self.written.append(data)


def test_lost_heartbeat_stops_motors(safety: SafetyNode, bus: InMemoryBus, topics: Topics, clock: FakeClock):
    """The whole chain: GUI heartbeat lost -> safety stops -> bridge sets the motors to 0 and locks them."""
    serial = FakeSerial()
    SerialBridge(bus, topics, serial, guards=[MotorGuard()]).start()
    heartbeat(bus, topics)
    bus.publish(topics.MOTOR_LEFT, MotorCommand(timestamp=1, pwm=80))
    serial.written.clear()

    clock.advance(2)
    safety.check_heartbeats()
    bus.publish(topics.MOTOR_LEFT, MotorCommand(timestamp=2, pwm=80))  # still sent by the GUI: locked

    assert [frame[2] for frame in serial.written] == [0, 0, 0, 0]  # both motors to 0, twice


def motor_pwms(bus: InMemoryBus, topics: Topics) -> typing.List[int]:
    return [m.pwm for m in bus.messages(topics.MOTOR_LEFT)] + [m.pwm for m in bus.messages(topics.MOTOR_RIGHT)]


def test_sends_retained_stop_at_start(safety: SafetyNode, bus: InMemoryBus, topics: Topics):
    """After a crash of the Raspberry Pi the motors may still run: the bridge gets the stop when it starts."""
    assert motor_pwms(bus, topics) == [0, 0, 0, 0]

    received = []  # a bridge that starts later gets the retained stop
    bus.subscribe(topics.MOTOR_LEFT, lambda topic, message: received.append(message.pwm))
    bus.subscribe(topics.MOTOR_RIGHT, lambda topic, message: received.append(message.pwm))
    assert received == [0, 0]


def test_stop_sends_motor_stops_after_state(safety: SafetyNode, bus: InMemoryBus, topics: Topics):
    order = []
    bus.subscribe(topics.EMERGENCY_STOP_STATE, lambda topic, message: order.append("state"))
    bus.subscribe(topics.MOTOR_LEFT, lambda topic, message: order.append(message.pwm))

    bus.publish(topics.EMERGENCY_STOP, EmergencyStopCommand(timestamp=1, reason="test"))

    order = order[order.index("state", 1) :]  # the retained messages of the start come first
    assert order == ["state", 0, 0]  # first the state, then the stop (twice)


def test_release_sends_no_motor_commands(safety: SafetyNode, bus: InMemoryBus, topics: Topics):
    bus.publish(topics.EMERGENCY_STOP, EmergencyStopCommand(timestamp=1, reason="test"))
    count = len(motor_pwms(bus, topics))

    bus.publish(topics.EMERGENCY_STOP, EmergencyStopCommand(timestamp=2, active=False, reason="release"))

    assert len(motor_pwms(bus, topics)) == count


def test_safety_messages_use_qos_1(safety: SafetyNode, bus: InMemoryBus, topics: Topics):
    request(bus, topics, True, "test")

    assert bus.qos[topics.EMERGENCY_STOP_STATE] == 1
    assert bus.qos[topics.MOTOR_LEFT] == bus.qos[topics.MOTOR_RIGHT] == 1
