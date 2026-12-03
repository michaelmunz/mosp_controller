"""Tests of the GUI client (without Tk window) with an InMemoryBus - no broker needed."""

import queue
import typing

import pytest

from mosp_controller.config import RemoteConfiguration
from mosp_controller.core import InMemoryBus
from mosp_controller.mqtt.mqtt_data import (
    EmergencyStopCommand,
    Heartbeat,
    MOSPConfiguration,
    MotorCommand,
    MQTTData,
    OnlineState,
    PlatformModeState,
    RotationData,
)
from mosp_controller.remote.gui.app import MAX_STEERING, GuiControllerClient, mix_drive
from mosp_controller.topics import Topics


class NoConfig(RemoteConfiguration):
    """Remote configuration that is not read from a file (not used with an InMemoryBus anyway)."""

    def __init__(self):
        self.mqtt_host = "unused"
        self.mqtt_port = 0


@pytest.fixture
def bus() -> InMemoryBus:
    return InMemoryBus()


@pytest.fixture
def received() -> "queue.Queue[typing.Tuple[str, MQTTData]]":
    return queue.Queue()


@pytest.fixture
def client(bus: InMemoryBus, received) -> GuiControllerClient:
    return GuiControllerClient(received, NoConfig(), bus=bus)


def drain(received) -> typing.List[typing.Tuple[str, MQTTData]]:
    items = []
    while not received.empty():
        items.append(received.get_nowait())
    return items


def rotation(rpm: int) -> RotationData:
    return RotationData(timestamp=1, code=0x635, rpm=rpm)


def test_finds_platforms_and_online_states(client: GuiControllerClient, bus: InMemoryBus, received):
    topics = Topics("mosp01")
    configuration = MOSPConfiguration(platform_id="mosp01", max_pwm=127, sensors=[], actors=[], platform={})
    bus.publish(topics.CONFIGURATION, configuration, retain=True)
    bus.publish(topics.ONLINE, OnlineState(timestamp=1, online=False), retain=True)

    items = drain(received)

    assert (topics.CONFIGURATION, configuration) in items
    assert (topics.ONLINE, OnlineState(timestamp=1, online=False)) in items


def test_heartbeat_sign_off_uses_qos_1(client: GuiControllerClient, bus: InMemoryBus):
    """The sign-off must not get lost, otherwise the platform stops 1 s after closing the GUI."""
    topics = Topics("mosp01")
    client.select_platform(topics)

    client.send_heartbeat()
    assert bus.qos[topics.HEARTBEAT] == 0  # regular heartbeat: a lost one is replaced 200 ms later
    client.send_heartbeat(active=False)
    assert bus.qos[topics.HEARTBEAT] == 1


def test_sends_nothing_without_selected_platform(client: GuiControllerClient, bus: InMemoryBus):
    client.send_motor(50, 50)
    client.send_platform_mode(0)
    client.send_emergency_stop("manual", True)
    client.send_heartbeat()

    assert bus.published == []


def test_no_platform_data_before_selection(client: GuiControllerClient, bus: InMemoryBus, received):
    bus.publish(Topics("mosp01").WHEEL_RPM_LEFT, rotation(10))

    assert drain(received) == []


def test_selected_platform(client: GuiControllerClient, bus: InMemoryBus, received):
    topics = Topics("mosp01")
    client.select_platform(topics)

    bus.publish(topics.WHEEL_RPM_LEFT, rotation(10))
    client.send_motor(10, -10)
    client.send_emergency_stop("manual", True)

    assert drain(received) == [(topics.WHEEL_RPM_LEFT, rotation(10))]
    assert [m.pwm for m in bus.messages(topics.MOTOR_LEFT)] == [10]  # type: ignore[attr-defined]
    assert [m.pwm for m in bus.messages(topics.MOTOR_RIGHT)] == [-10]  # type: ignore[attr-defined]
    stop = bus.messages(topics.EMERGENCY_STOP)
    assert len(stop) == 1 and isinstance(stop[0], EmergencyStopCommand) and stop[0].active


def test_heartbeat(client: GuiControllerClient, bus: InMemoryBus):
    topics = Topics("mosp01")
    client.select_platform(topics)

    client.send_heartbeat()

    heartbeats = bus.messages(topics.HEARTBEAT)
    assert len(heartbeats) == 1 and isinstance(heartbeats[0], Heartbeat)
    assert heartbeats[0].client_id == client.operator_id and heartbeats[0].active


def test_switch_platform(client: GuiControllerClient, bus: InMemoryBus, received):
    old, new = Topics("mosp01"), Topics("mosp02")
    client.select_platform(old)
    client.select_platform(new)

    # signed off at the old platform, so its safety node does not stop it
    assert [h.active for h in bus.messages(old.HEARTBEAT)] == [False]  # type: ignore[attr-defined]

    # only data of the new platform is received
    bus.publish(old.WHEEL_RPM_LEFT, rotation(1))
    bus.publish(new.WHEEL_RPM_LEFT, rotation(2))
    assert drain(received) == [(new.WHEEL_RPM_LEFT, rotation(2))]

    client.send_motor(5, 5)
    assert bus.messages(old.MOTOR_LEFT) == []
    assert bus.messages(new.MOTOR_LEFT) == [MotorCommand(timestamp=bus.messages(new.MOTOR_LEFT)[0].timestamp, pwm=5)]  # type: ignore[attr-defined]


def test_retained_state_of_selected_platform_is_received(client: GuiControllerClient, bus: InMemoryBus, received):
    """E.g. the mode and the emergency stop state: received immediately after selecting the platform."""
    topics = Topics("mosp01")
    bus.publish(topics.MODE, PlatformModeState(timestamp=1, mode=2), retain=True)

    client.select_platform(topics)

    assert (topics.MODE, PlatformModeState(timestamp=1, mode=2)) in drain(received)


# --- mixing of the joystick position -------------------------------------------------------------


@pytest.mark.parametrize("y", [1.0, 0.5, -0.7])
def test_mix_drive_straight(y: float):
    assert mix_drive(0.0, y) == (y, y)


def test_mix_drive_right_curve_slows_the_right_wheel():
    left, right = mix_drive(0.5, 1.0)
    assert left == 1.0
    assert right == pytest.approx(1 - MAX_STEERING * 0.25)  # steering squared


def test_mix_drive_left_curve_slows_the_left_wheel():
    left, right = mix_drive(-0.5, 1.0)
    assert right == 1.0
    assert left == pytest.approx(1 - MAX_STEERING * 0.25)


def test_mix_drive_full_steering_is_the_tightest_curve():
    assert mix_drive(1.0, 1.0) == pytest.approx((1.0, 1 - MAX_STEERING))


@pytest.mark.parametrize("x", [-1.0, -0.7, -0.2, 0.2, 0.7, 1.0])
@pytest.mark.parametrize("y", [1.0, 0.3, -0.3, -1.0])
def test_mix_drive_inner_wheel_never_turns_backwards(x: float, y: float):
    left, right = mix_drive(x, y)
    # both wheels turn in the direction of the throttle
    assert left * y > 0 and right * y > 0
    assert abs(left) <= 1 and abs(right) <= 1


def test_mix_drive_no_turning_on_the_spot():
    assert mix_drive(1.0, 0.0) == (0.0, 0.0)
    assert mix_drive(-1.0, 0.0) == (0.0, 0.0)


def test_mix_drive_backwards_curve():
    """Backwards with steering right: the right wheel is the inner one, like reversing a car."""
    left, right = mix_drive(1.0, -1.0)
    assert left == -1.0
    assert right == pytest.approx(-(1 - MAX_STEERING))


def test_mix_drive_clamps_values_outside_the_joystick():
    assert mix_drive(2.0, 3.0) == mix_drive(1.0, 1.0)
