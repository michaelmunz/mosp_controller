"""Tests of the MotorGuard in the serial bridge - and of the chains with the nodes that stop the motors."""

import typing

import pytest

from mosp_controller.core import InMemoryBus
from mosp_controller.mqtt.mqtt_data import (
    AutonomousModeCommand,
    EmergencyStopCommand,
    EmergencyStopState,
    ForwardBlockedState,
    MotorCommand,
    ObstacleData,
    PlatformFrequencyCommand,
    PlatformModeState,
)
from mosp_controller.nodes.guards import MotorGuard
from mosp_controller.nodes.obstacle_avoidance import ObstacleAvoidance
from mosp_controller.nodes.safety import SafetyNode
from mosp_controller.nodes.serial_bridge import SerialBridge
from mosp_controller.topics import Topics
from tests.test_serial_bridge import FakeSerial, written_pwm

LEFT, RIGHT = 0x0200, 0x0201
BACKWARD = 0x80  # direction bit of the PWM byte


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
    node = SerialBridge(bus, topics, serial, guards=[MotorGuard()])
    node.start()
    return node


def emergency_stop(bus: InMemoryBus, topics: Topics, active: bool) -> None:
    """What the safety node publishes."""
    bus.publish(topics.EMERGENCY_STOP_STATE, EmergencyStopState(timestamp=1, active=active, reason="test"), retain=True)


def block_forward(bus: InMemoryBus, topics: Topics, blocked: bool) -> None:
    """What the obstacle avoidance publishes."""
    bus.publish(topics.FORWARD_BLOCKED, ForwardBlockedState(timestamp=1, blocked=blocked, distance_mm=150), retain=True)


def drive(bus: InMemoryBus, topics: Topics, left: int, right: typing.Optional[int] = None) -> None:
    bus.publish(topics.MOTOR_LEFT, MotorCommand(timestamp=1, pwm=left))
    if right is not None:
        bus.publish(topics.MOTOR_RIGHT, MotorCommand(timestamp=1, pwm=right))


# --- emergency stop -------------------------------------------------------------------------------------------


def test_emergency_stop_allows_only_stop(bridge: SerialBridge, bus: InMemoryBus, topics: Topics, serial: FakeSerial):
    emergency_stop(bus, topics, True)

    drive(bus, topics, 80, -80)  # dropped
    drive(bus, topics, 0, 0)  # the stop passes

    assert written_pwm(serial) == [(LEFT, 0), (RIGHT, 0)]


def test_emergency_stop_release(bridge: SerialBridge, bus: InMemoryBus, topics: Topics, serial: FakeSerial):
    emergency_stop(bus, topics, True)
    emergency_stop(bus, topics, False)

    drive(bus, topics, 80)

    assert written_pwm(serial) == [(LEFT, 80)]


def test_emergency_stop_requests_do_not_configure_the_guard(
    bridge: SerialBridge, bus: InMemoryBus, topics: Topics, serial: FakeSerial
):
    """The guard follows only the state decided by the safety node, not the requests."""
    bus.publish(topics.EMERGENCY_STOP, EmergencyStopCommand(timestamp=1, reason="test"))

    drive(bus, topics, 80)

    assert written_pwm(serial) == [(LEFT, 80)]


def test_other_actuators_are_not_affected(bridge: SerialBridge, bus: InMemoryBus, topics: Topics, serial: FakeSerial):
    emergency_stop(bus, topics, True)
    block_forward(bus, topics, True)

    bus.publish(topics.PLATFORM_FREQUENCY, PlatformFrequencyCommand(timestamp=1, frequency=40))

    assert serial.written == [b"\x63\x00\x28\x00"]


def test_guard_started_later_gets_retained_state(bus: InMemoryBus, topics: Topics, serial: FakeSerial):
    emergency_stop(bus, topics, True)
    SerialBridge(bus, topics, serial, guards=[MotorGuard()]).start()

    drive(bus, topics, 80)

    assert serial.written == []


# --- forward blocked ------------------------------------------------------------------------------------------


def test_forward_blocked_allows_stop_and_backward(
    bridge: SerialBridge, bus: InMemoryBus, topics: Topics, serial: FakeSerial
):
    block_forward(bus, topics, True)

    drive(bus, topics, 60, -40)  # forward dropped, backward passes
    drive(bus, topics, 0)

    assert written_pwm(serial) == [(RIGHT, BACKWARD | 40), (LEFT, 0)]


def test_forward_allowed_again(bridge: SerialBridge, bus: InMemoryBus, topics: Topics, serial: FakeSerial):
    block_forward(bus, topics, True)
    block_forward(bus, topics, False)

    drive(bus, topics, 60)

    assert written_pwm(serial) == [(LEFT, 60)]


def test_emergency_stop_wins_over_forward_block(
    bridge: SerialBridge, bus: InMemoryBus, topics: Topics, serial: FakeSerial
):
    block_forward(bus, topics, True)
    emergency_stop(bus, topics, True)

    drive(bus, topics, -40)  # backward would be allowed by the forward block alone

    assert serial.written == []


# --- chains: the deciding node stops the motors, the guard keeps them stopped ------------------------------------


def test_safety_stops_motors_and_guard_keeps_them_stopped(bus: InMemoryBus, topics: Topics, serial: FakeSerial):
    SafetyNode(bus, topics, check_interval_s=0).start()
    SerialBridge(bus, topics, serial, guards=[MotorGuard()]).start()
    assert sorted(written_pwm(serial)) == [(LEFT, 0), (RIGHT, 0)]  # retained stop of the safety node at start
    drive(bus, topics, 50, 50)
    serial.written.clear()

    bus.publish(topics.EMERGENCY_STOP, EmergencyStopCommand(timestamp=1, reason="test"))
    drive(bus, topics, 50, 50)  # still sent by the GUI: dropped

    assert sorted(written_pwm(serial)) == [(LEFT, 0), (LEFT, 0), (RIGHT, 0), (RIGHT, 0)]


def test_obstacle_avoidance_stops_motors_backward_works(bus: InMemoryBus, topics: Topics, serial: FakeSerial):
    SerialBridge(bus, topics, serial, guards=[MotorGuard()]).start()
    ObstacleAvoidance(bus, topics).start()
    bus.publish(
        topics.MODE, PlatformModeState(timestamp=1, mode=AutonomousModeCommand.AVOID_OBSTACLES_MODE), retain=True
    )
    drive(bus, topics, 50, 50)
    serial.written.clear()

    bus.publish(topics.OBSTACLE, ObstacleData(distance_mm=120, sources=["ultrasonic"]))
    drive(bus, topics, 50, 50)  # still sent by the GUI: dropped
    assert sorted(written_pwm(serial)) == [(LEFT, 0), (LEFT, 0), (RIGHT, 0), (RIGHT, 0)]

    serial.written.clear()
    drive(bus, topics, -50)  # back away from the obstacle
    assert written_pwm(serial) == [(LEFT, BACKWARD | 50)]
