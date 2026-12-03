"""Tests of the nodes, with an InMemoryBus - no broker, no hardware."""

import math

import pytest

from mosp_controller.core import InMemoryBus
from mosp_controller.mqtt.mqtt_data import (
    AutonomousModeCommand,
    EmergencyStopState,
    ForwardBlockedState,
    MotorCommand,
    ObstacleData,
    PlatformKinematicCommand,
    PlatformModeState,
    RotationData,
    UltrasonicData,
)
from mosp_controller.nodes import NODES, ObstacleAvoidance, ObstacleDetector
from mosp_controller.nodes.drive import DriveNode, limit_wheel_speeds, wheel_speeds
from mosp_controller.nodes.platform_node import PlatformNode
from mosp_controller.nodes import runner
from mosp_controller.nodes.runner import broker_address, create_nodes
from mosp_controller.topics import Topics
from tests.test_safety import FakeClock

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
    assert bus.qos[topics.FORWARD_BLOCKED] == 1  # safety message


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


# Numbers that are easy to check by hand: a wheel with 100 mm diameter at 60 rpm (one revolution
# per second) moves by its circumference: MAX_SPEED = pi * 0.1 m/s at PWM 100.
MAX_SPEED = math.pi * 0.1


def drive_node(bus: InMemoryBus, topics: Topics, clock: FakeClock | None = None) -> DriveNode:
    return DriveNode(
        bus,
        topics,
        wheel_diameter_mm=100,
        wheel_base_mm=200,
        max_pwm=100,
        max_wheel_rpm=60,
        check_interval_s=0,  # the tests call check_wheels() themselves
        clock=clock or FakeClock(),
    )


def test_wheel_speeds():
    assert wheel_speeds(0.3, 0.0, wheel_base_m=0.2) == (0.3, 0.3)  # straight ahead
    assert wheel_speeds(0.0, 1.0, wheel_base_m=0.2) == (-0.1, 0.1)  # turning left on the spot
    assert wheel_speeds(0.3, -1.0, wheel_base_m=0.2) == pytest.approx((0.4, 0.2))  # right curve


def test_limit_wheel_speeds_keeps_the_curve():
    assert limit_wheel_speeds(0.2, 0.1, max_speed=0.5) == (0.2, 0.1)  # fast enough: unchanged
    assert limit_wheel_speeds(1.0, 0.5, max_speed=0.5) == (0.5, 0.25)  # same ratio, i.e. same curve
    assert limit_wheel_speeds(-1.0, 0.5, max_speed=0.5) == (-0.5, 0.25)


@pytest.mark.parametrize(
    "velocity, angular_velocity, expected",
    [
        (0.0, 0.0, (0, 0)),
        (MAX_SPEED / 2, 0.0, (50, 50)),  # half speed forward
        (-MAX_SPEED, 0.0, (-100, -100)),  # full speed backwards
        (0.0, MAX_SPEED / 2 / 0.1, (-50, 50)),  # turning left on the spot: wheels at half speed
        (0.0, -MAX_SPEED / 2 / 0.1, (50, -50)),  # turning right on the spot
        (10.0, 0.0, (100, 100)),  # too fast: limited to max_pwm
        (MAX_SPEED, MAX_SPEED / 0.1, (0, 100)),  # left wheel would be 0, right 2 x MAX_SPEED: scaled
    ],
)
def test_drive_motor_pwm(
    bus: InMemoryBus, topics: Topics, velocity: float, angular_velocity: float, expected: tuple[int, int]
):
    assert drive_node(bus, topics).motor_pwm(velocity, angular_velocity) == expected


def test_drive_publishes_motor_commands(bus: InMemoryBus, topics: Topics):
    drive_node(bus, topics).start()

    bus.publish(
        topics.PLATFORM_DRIVE, PlatformKinematicCommand(timestamp=1, velocity=-MAX_SPEED / 2, angular_velocity=0.0)
    )

    assert [m.pwm for m in bus.messages(topics.MOTOR_LEFT)] == [-50]  # type: ignore[attr-defined]
    assert [m.pwm for m in bus.messages(topics.MOTOR_RIGHT)] == [-50]  # type: ignore[attr-defined]


def test_drive_rejects_invalid_parameters(bus: InMemoryBus, topics: Topics):
    with pytest.raises(ValueError):
        DriveNode(bus, topics, wheel_diameter_mm=0, wheel_base_mm=200, max_pwm=100, max_wheel_rpm=60)


# --- DriveNode: stall check ---------------------------------------------------------------------------------


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def drive(bus: InMemoryBus, topics: Topics, clock: FakeClock) -> DriveNode:
    node = drive_node(bus, topics, clock)
    node.start()
    return node


def motor(bus: InMemoryBus, topics: Topics, pwm_left: int, pwm_right: int = 0) -> None:
    bus.publish(topics.MOTOR_LEFT, MotorCommand(timestamp=1, pwm=pwm_left))
    bus.publish(topics.MOTOR_RIGHT, MotorCommand(timestamp=1, pwm=pwm_right))


def rpm_left(bus: InMemoryBus, topics: Topics, rpm: int) -> None:
    bus.publish(topics.WHEEL_RPM_LEFT, RotationData(timestamp=1, code=0x635, rpm=rpm))


def stall_warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if "does not turn" in r.getMessage()]


def test_stall_warning_if_wheel_does_not_turn(drive, bus, topics, clock, caplog):
    motor(bus, topics, 80)
    clock.advance(0.9)
    drive.check_wheels()
    assert stall_warnings(caplog) == []  # not yet: the motor needs a moment to start

    clock.advance(0.2)
    drive.check_wheels()
    assert len(stall_warnings(caplog)) == 1
    assert "motor_left" in stall_warnings(caplog)[0] and "PWM 80" in stall_warnings(caplog)[0]


def test_stall_warning_only_once(drive, bus, topics, clock, caplog):
    motor(bus, topics, 80)
    for _ in range(5):
        clock.advance(1.1)
        drive.check_wheels()

    assert len(stall_warnings(caplog)) == 1


def test_no_stall_warning_if_wheel_turns(drive, bus, topics, clock, caplog):
    motor(bus, topics, 80)
    for _ in range(5):
        clock.advance(0.5)
        rpm_left(bus, topics, 40)
        drive.check_wheels()

    assert stall_warnings(caplog) == []


def test_no_stall_warning_below_min_pwm(drive, bus, topics, clock, caplog):
    """Below stall_min_pwm (50) the motors may not turn at all - that is no fault."""
    motor(bus, topics, 49)
    clock.advance(5)
    drive.check_wheels()

    assert stall_warnings(caplog) == []


def test_stall_warning_again_after_the_wheel_turned(drive, bus, topics, clock, caplog):
    motor(bus, topics, 80)
    clock.advance(1.1)
    drive.check_wheels()
    rpm_left(bus, topics, 40)  # turns again
    clock.advance(1.1)  # and stops again
    drive.check_wheels()

    assert len(stall_warnings(caplog)) == 2


@pytest.mark.parametrize(
    "state_topic, state, pwm",
    [
        ("EMERGENCY_STOP_STATE", EmergencyStopState(timestamp=1, active=True, reason="manual"), 80),
        ("FORWARD_BLOCKED", ForwardBlockedState(timestamp=1, blocked=True), 80),
    ],
)
def test_no_stall_warning_for_dropped_commands(drive, bus, topics, clock, caplog, state_topic, state, pwm):
    """The serial bridge drops these commands: the wheel stands still on purpose."""
    bus.publish(getattr(topics, state_topic), state, retain=True)
    motor(bus, topics, pwm)
    clock.advance(5)
    drive.check_wheels()

    assert stall_warnings(caplog) == []


def test_stall_check_driving_backwards_while_forward_blocked(drive, bus, topics, clock, caplog):
    bus.publish(topics.FORWARD_BLOCKED, ForwardBlockedState(timestamp=1, blocked=True), retain=True)
    motor(bus, topics, -80)  # backwards is allowed: the wheel must turn
    clock.advance(1.1)
    drive.check_wheels()

    assert len(stall_warnings(caplog)) == 1


# --- mosp-node: broker address -------------------------------------------------------------------------------


def test_broker_from_given_config_file(tmp_path):
    config_file = tmp_path / "broker.ini"
    config_file.write_text("[MQTT]\nhost = 192.168.1.10\nport = 1884\n", encoding="utf-8")

    assert broker_address(str(config_file)) == ("192.168.1.10", 1884)


def test_broker_localhost_without_config_remote(tmp_path, monkeypatch: pytest.MonkeyPatch):
    """On the Raspberry Pi there is no config_remote.ini: the broker runs locally."""
    monkeypatch.setattr(runner.config, "REMOTE_CONFIG_FILE", str(tmp_path / "missing.ini"))

    assert broker_address(None) == ("localhost", 1883)


def test_broker_from_config_remote(tmp_path, monkeypatch: pytest.MonkeyPatch):
    remote = tmp_path / "config_remote.ini"
    remote.write_text("[MQTT]\nhost = 10.0.0.5\n", encoding="utf-8")
    monkeypatch.setattr(runner.config, "REMOTE_CONFIG_FILE", str(remote))

    assert broker_address(None) == ("10.0.0.5", 1883)
