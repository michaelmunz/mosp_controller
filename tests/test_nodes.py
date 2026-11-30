"""Tests of the nodes, with an InMemoryBus - no broker, no hardware."""

import pytest

from mosp_controller.core import InMemoryBus
from mosp_controller.mqtt.mqtt_data import (
    AutonomousModeCommand,
    ObstacleData,
    PlatformKinematicCommand,
    PlatformModeState,
    UltrasonicData,
)
from mosp_controller.nodes import NODES, ObstacleAvoidance, ObstacleDetector
from mosp_controller.nodes.drive import DriveNode
from mosp_controller.nodes.platform_node import PlatformNode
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


def test_detector_only_for_own_platform(bus: InMemoryBus, topics: Topics):
    ObstacleDetector(bus, topics).start()

    bus.publish(Topics("other").ULTRASONIC, ultrasonic(100))

    assert bus.messages(topics.OBSTACLE) == []


# --- ObstacleAvoidance -----------------------------------------------------------------------------


def avoidance(bus: InMemoryBus, topics: Topics, threshold_mm: int = 200, hysteresis_mm: int = 50) -> ObstacleAvoidance:
    node = ObstacleAvoidance(bus, topics, threshold_mm=threshold_mm, hysteresis_mm=hysteresis_mm)
    node.start()
    return node


def blocked_states(bus: InMemoryBus, topics: Topics) -> list:
    """The published states: True = forward blocked."""
    return [state.blocked for state in bus.messages(topics.FORWARD_BLOCKED)]  # type: ignore[attr-defined]


def obstacle(bus: InMemoryBus, topics: Topics, distance_mm: int) -> None:
    bus.publish(topics.OBSTACLE, ObstacleData(distance_mm=distance_mm, sources=["ultrasonic"]))


def test_avoidance_not_blocked_at_start(bus: InMemoryBus, topics: Topics):
    avoidance(bus, topics)

    assert blocked_states(bus, topics) == [False]


def test_avoidance_disabled_until_mode_is_known(bus: InMemoryBus, topics: Topics):
    avoidance(bus, topics)

    obstacle(bus, topics, 50)

    assert blocked_states(bus, topics) == [False]


def test_avoidance_blocks_forward_in_avoid_mode(bus: InMemoryBus, topics: Topics):
    avoidance(bus, topics)
    set_mode(bus, topics, AVOID)

    obstacle(bus, topics, 250)  # too far
    obstacle(bus, topics, 150)
    obstacle(bus, topics, 140)  # still blocked: no new state

    assert blocked_states(bus, topics) == [False, True]
    assert bus.messages(topics.FORWARD_BLOCKED)[-1].distance_mm == 150  # type: ignore[attr-defined]
    # stopped once when blocking: PWM 0 to both motors, twice
    assert [m.pwm for m in bus.messages(topics.MOTOR_LEFT)] == [0, 0]  # type: ignore[attr-defined]
    assert [m.pwm for m in bus.messages(topics.MOTOR_RIGHT)] == [0, 0]  # type: ignore[attr-defined]


def test_avoidance_triggers_no_emergency_stop(bus: InMemoryBus, topics: Topics):
    """Driving backwards must stay possible - so no (latching) emergency stop."""
    avoidance(bus, topics)
    set_mode(bus, topics, AVOID)

    obstacle(bus, topics, 50)

    assert bus.messages(topics.EMERGENCY_STOP) == []


def test_avoidance_released_by_clear_measurement(bus: InMemoryBus, topics: Topics):
    """Released only when a measurement shows threshold + hysteresis (200 + 50 mm) or more."""
    avoidance(bus, topics)
    set_mode(bus, topics, AVOID)
    obstacle(bus, topics, 150)

    bus.publish(topics.ULTRASONIC, ultrasonic(210))  # above the threshold, but within the hysteresis
    bus.publish(topics.ULTRASONIC, ultrasonic(249))
    assert blocked_states(bus, topics) == [False, True]

    bus.publish(topics.ULTRASONIC, ultrasonic(250))
    assert blocked_states(bus, topics) == [False, True, False]


def test_avoidance_release_is_relative_to_threshold(bus: InMemoryBus, topics: Topics):
    avoidance(bus, topics, threshold_mm=300, hysteresis_mm=50)
    set_mode(bus, topics, AVOID)
    obstacle(bus, topics, 280)

    bus.publish(topics.ULTRASONIC, ultrasonic(340))
    assert blocked_states(bus, topics)[-1] is True

    bus.publish(topics.ULTRASONIC, ultrasonic(350))
    assert blocked_states(bus, topics)[-1] is False


def test_avoidance_stays_blocked_without_measurements(bus: InMemoryBus, topics: Topics):
    """If the sensor fails while an obstacle is close, driving forward stays blocked (fail-safe)."""
    node = avoidance(bus, topics)
    set_mode(bus, topics, AVOID)
    obstacle(bus, topics, 150)

    # no further measurements arrive

    assert node.blocked
    assert blocked_states(bus, topics) == [False, True]


def test_avoidance_released_when_mode_changes(bus: InMemoryBus, topics: Topics):
    avoidance(bus, topics)
    set_mode(bus, topics, AVOID)
    obstacle(bus, topics, 150)

    set_mode(bus, topics, MANUAL)
    obstacle(bus, topics, 50)

    assert blocked_states(bus, topics) == [False, True, False]


def test_avoidance_started_later_gets_retained_mode(bus: InMemoryBus, topics: Topics):
    """The node may be started after the platform, e.g. on a PC: the retained mode is delivered."""
    set_mode(bus, topics, AVOID)
    avoidance(bus, topics)

    obstacle(bus, topics, 50)

    assert blocked_states(bus, topics) == [False, True]


def test_detector_and_avoidance_together(bus: InMemoryBus, topics: Topics):
    """The chain ultrasonic -> obstacle -> forward blocked, as on the MOSP."""
    ObstacleDetector(bus, topics).start()
    avoidance(bus, topics)
    set_mode(bus, topics, AVOID)

    bus.publish(topics.ULTRASONIC, ultrasonic(300))  # obstacle, but not close enough
    assert blocked_states(bus, topics) == [False]

    bus.publish(topics.ULTRASONIC, ultrasonic(120))
    assert blocked_states(bus, topics) == [False, True]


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


# --- PlatformNode ---------------------------------------------------------------------------------------


def test_platform_publishes_mode_and_frequency_at_start(bus: InMemoryBus, topics: Topics):
    PlatformNode(bus, topics, frequency_hz=50).start()

    assert [s.mode for s in bus.messages(topics.MODE)] == [MANUAL]  # type: ignore[attr-defined]
    assert [f.frequency for f in bus.messages(topics.PLATFORM_FREQUENCY)] == [50]  # type: ignore[attr-defined]


def test_platform_mode_command(bus: InMemoryBus, topics: Topics):
    PlatformNode(bus, topics).start()

    bus.publish(topics.PLATFORM_MODE, AutonomousModeCommand(timestamp=1, mode=AVOID))

    assert bus.messages(topics.MODE)[-1].mode == AVOID  # type: ignore[attr-defined]


@pytest.mark.parametrize("mode", [AutonomousModeCommand.FULL_AUTONOMOUS_MODE, 99])
def test_platform_unsupported_mode_keeps_mode(bus: InMemoryBus, topics: Topics, mode: int):
    PlatformNode(bus, topics).start()
    bus.publish(topics.PLATFORM_MODE, AutonomousModeCommand(timestamp=1, mode=AVOID))

    bus.publish(topics.PLATFORM_MODE, AutonomousModeCommand(timestamp=2, mode=mode))

    # the unchanged mode is published again, so the sender sees the result
    assert [s.mode for s in bus.messages(topics.MODE)] == [MANUAL, AVOID, AVOID]  # type: ignore[attr-defined]


def test_platform_mode_enables_obstacle_avoidance(bus: InMemoryBus, topics: Topics):
    """Platform and obstacle avoidance only know each other via the topic state/mode."""
    PlatformNode(bus, topics).start()
    avoidance(bus, topics)

    bus.publish(topics.PLATFORM_MODE, AutonomousModeCommand(timestamp=1, mode=AVOID))
    bus.publish(topics.OBSTACLE, ObstacleData(distance_mm=50, sources=["ultrasonic"]))

    assert blocked_states(bus, topics)[-1] is True


# --- DriveNode ---------------------------------------------------------------------------------------------


def test_drive_publishes_motor_commands(bus: InMemoryBus, topics: Topics):
    DriveNode(bus, topics, wheel_diameter_mm=65, wheel_base_mm=130, max_pwm=127).start()

    bus.publish(topics.PLATFORM_DRIVE, PlatformKinematicCommand(timestamp=1, velocity=0.5, angular_velocity=0.0))

    left, right = bus.messages(topics.MOTOR_LEFT), bus.messages(topics.MOTOR_RIGHT)
    assert len(left) == 1 and len(right) == 1
    # TODO: replace by tests of the correct kinematics; the current conversion is not correct yet
    assert left[0].pwm == right[0].pwm == 50  # type: ignore[attr-defined]


def test_drive_limits_pwm(bus: InMemoryBus, topics: Topics):
    drive = DriveNode(bus, topics, wheel_diameter_mm=65, wheel_base_mm=130, max_pwm=127)

    for velocity, angular in [(100.0, 0.0), (-100.0, 0.0), (0.5, 5.0), (0.5, -5.0)]:
        left, right = drive.motor_pwm(velocity, angular)
        assert 0 <= left <= 127 and 0 <= right <= 127
