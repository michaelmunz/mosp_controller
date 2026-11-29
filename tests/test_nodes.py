"""Tests of the nodes, with an InMemoryBus - no broker, no hardware."""

import pytest

from mosp_controller.core import InMemoryBus
from mosp_controller.mqtt.mqtt_data import (
    AutonomousModeCommand,
    EmergencyStopCommand,
    ObstacleData,
    PlatformModeState,
    UltrasonicData,
)
from mosp_controller.nodes import NODES, ObstacleAvoidance, ObstacleDetector
from mosp_controller.nodes.runner import create_nodes
from mosp_controller.topics import Topics

MANUAL = AutonomousModeCommand.MANUAL_MODE
AVOID = AutonomousModeCommand.AVOID_OBSTACLES_MODE


@pytest.fixture
def bus() -> InMemoryBus:
    return InMemoryBus()


@pytest.fixture
def topics() -> Topics:
    return Topics("test")


def ultrasonic(dist_mm: int) -> UltrasonicData:
    return UltrasonicData(timestamp=1, code=0x601, tof_us=dist_mm * 58 // 10, dist_mm=dist_mm)


def set_mode(bus: InMemoryBus, topics: Topics, mode: int) -> None:
    """What the platform does: publish its mode retained."""
    bus.publish(topics.MODE, PlatformModeState(timestamp=1, mode=mode), retain=True)


# --- ObstacleDetector ------------------------------------------------------------------------------


@pytest.mark.parametrize("dist_mm, is_obstacle", [(399, True), (50, True), (400, False), (2000, False)])
def test_detector_threshold(bus: InMemoryBus, topics: Topics, dist_mm: int, is_obstacle: bool):
    ObstacleDetector(bus, topics).start()

    bus.publish(topics.ULTRASONIC, ultrasonic(dist_mm))

    expected = [ObstacleData(distance_mm=dist_mm, sources=["ultrasonic"])] if is_obstacle else []
    assert bus.messages(topics.OBSTACLE) == expected


def test_detector_custom_threshold(bus: InMemoryBus, topics: Topics):
    ObstacleDetector(bus, topics, threshold_mm=100).start()

    bus.publish(topics.ULTRASONIC, ultrasonic(150))
    bus.publish(topics.ULTRASONIC, ultrasonic(99))

    assert [o.distance_mm for o in bus.messages(topics.OBSTACLE)] == [99]  # type: ignore[attr-defined]


def test_detector_only_for_own_robot(bus: InMemoryBus, topics: Topics):
    ObstacleDetector(bus, topics).start()

    bus.publish(Topics("other").ULTRASONIC, ultrasonic(100))

    assert bus.messages(topics.OBSTACLE) == []


# --- ObstacleAvoidance -----------------------------------------------------------------------------


def emergency_stops(bus: InMemoryBus, topics: Topics):
    return bus.messages(topics.EMERGENCY_STOP)


def test_avoidance_disabled_until_mode_is_known(bus: InMemoryBus, topics: Topics):
    ObstacleAvoidance(bus, topics).start()

    bus.publish(topics.OBSTACLE, ObstacleData(distance_mm=50, sources=["ultrasonic"]))

    assert emergency_stops(bus, topics) == []


def test_avoidance_stops_in_avoid_mode(bus: InMemoryBus, topics: Topics):
    ObstacleAvoidance(bus, topics).start()
    set_mode(bus, topics, AVOID)

    bus.publish(topics.OBSTACLE, ObstacleData(distance_mm=150, sources=["ultrasonic"]))
    bus.publish(topics.OBSTACLE, ObstacleData(distance_mm=250, sources=["ultrasonic"]))  # too far

    stops = emergency_stops(bus, topics)
    assert len(stops) == 1
    assert isinstance(stops[0], EmergencyStopCommand)
    assert stops[0].active and stops[0].reason == "obstacle"


def test_avoidance_not_in_manual_mode(bus: InMemoryBus, topics: Topics):
    ObstacleAvoidance(bus, topics).start()
    set_mode(bus, topics, AVOID)
    set_mode(bus, topics, MANUAL)

    bus.publish(topics.OBSTACLE, ObstacleData(distance_mm=50, sources=["ultrasonic"]))

    assert emergency_stops(bus, topics) == []


def test_avoidance_started_later_gets_retained_mode(bus: InMemoryBus, topics: Topics):
    """The node may be started after the platform, e.g. on a PC: the retained mode is delivered."""
    set_mode(bus, topics, AVOID)
    ObstacleAvoidance(bus, topics).start()

    bus.publish(topics.OBSTACLE, ObstacleData(distance_mm=50, sources=["ultrasonic"]))

    assert len(emergency_stops(bus, topics)) == 1


def test_detector_and_avoidance_together(bus: InMemoryBus, topics: Topics):
    """The chain ultrasonic -> obstacle -> emergency stop, as on the MOSP."""
    for node in create_nodes(["obstacle_detector", "obstacle_avoidance"], bus, topics):
        node.start()
    set_mode(bus, topics, AVOID)

    bus.publish(topics.ULTRASONIC, ultrasonic(300))  # obstacle, but not close enough to stop
    assert emergency_stops(bus, topics) == []

    bus.publish(topics.ULTRASONIC, ultrasonic(120))
    assert len(emergency_stops(bus, topics)) == 1


# --- registry ----------------------------------------------------------------------------------------


def test_registry_names_match_node_names():
    for name, node_class in NODES.items():
        assert node_class.node_name == name


def test_create_nodes(bus: InMemoryBus, topics: Topics):
    nodes = create_nodes(["obstacle_avoidance"], bus, topics)

    assert len(nodes) == 1 and isinstance(nodes[0], ObstacleAvoidance)
    assert nodes[0].topics is topics


def test_create_unknown_node(bus: InMemoryBus, topics: Topics):
    with pytest.raises(KeyError, match="Unknown node 'no_such_node'"):
        create_nodes(["no_such_node"], bus, topics)
