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
from mosp_controller.remote.gui.app import GuiControllerClient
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
