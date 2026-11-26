import pathlib
import re

import pytest

from mosp_controller.topics import ALL_ROBOT_CONFIGURATIONS, Topics, robot_id_from_topic, validate_robot_id

SRC_DIR = pathlib.Path(__file__).parent.parent / "src" / "mosp_controller"


def test_topic_schema():
    topics = Topics("mosp01")

    assert topics.prefix == "mosp/mosp01"
    assert topics.IMU == "mosp/mosp01/sensor/imu"
    assert topics.WHEEL_RPM_LEFT == "mosp/mosp01/sensor/wheel_rpm/left"
    assert topics.MOTOR_RIGHT == "mosp/mosp01/cmd/motor/right"
    assert topics.EMERGENCY_STOP == "mosp/mosp01/cmd/platform/emergency_stop"
    assert topics.CONFIGURATION == "mosp/mosp01/state/configuration"
    assert topics.OBSTACLE == "mosp/mosp01/event/obstacle"


def test_generic_topics():
    topics = Topics("mosp01")

    assert topics.sensor("ultrasonic", "front") == "mosp/mosp01/sensor/ultrasonic/front"
    assert topics.cmd("motor", "left") == topics.MOTOR_LEFT
    assert topics.state("mode") == "mosp/mosp01/state/mode"
    assert topics.event("obstacle") == topics.OBSTACLE
    with pytest.raises(ValueError):
        topics.sensor()


def test_all_topics_belong_to_robot():
    topics_a, topics_b = Topics("mosp01"), Topics("mosp02")
    names = [name for name in vars(topics_a) if name.isupper()]

    assert names, "no topic attributes found"
    for name in names:
        assert getattr(topics_a, name).startswith("mosp/mosp01/"), name
        # topics of different robots never collide
        assert getattr(topics_a, name) != getattr(topics_b, name), name


def test_wildcards():
    topics = Topics("mosp01")

    assert topics.ALL_SENSORS == "mosp/mosp01/sensor/#"
    assert topics.ALL_PLATFORM_COMMANDS == "mosp/mosp01/cmd/platform/#"


def test_all_robot_configurations_matches_configuration_topic():
    assert ALL_ROBOT_CONFIGURATIONS == "mosp/+/state/configuration"
    assert ALL_ROBOT_CONFIGURATIONS.replace("+", "mosp01") == Topics("mosp01").CONFIGURATION


@pytest.mark.parametrize(
    "topic, robot_id",
    [
        ("mosp/mosp01/state/configuration", "mosp01"),
        ("mosp/lab-3/sensor/imu", "lab-3"),
        ("mosp/mosp01", None),          # no kind
        ("other/mosp01/sensor/imu", None),
        ("mosp/+/state/configuration", None),
        ("", None),
    ],
)
def test_robot_id_from_topic(topic: str, robot_id):
    assert robot_id_from_topic(topic) == robot_id


@pytest.mark.parametrize("robot_id", ["mosp01", "mosp_02", "lab-3", "7"])
def test_valid_robot_id(robot_id: str):
    assert validate_robot_id(robot_id) == robot_id
    assert Topics(robot_id).robot_id == robot_id


@pytest.mark.parametrize("robot_id", ["", "MOSP01", "mosp 01", "mosp/01", "mosp+", "mosp#", "<robot id>", "mösp"])
def test_invalid_robot_id(robot_id: str):
    with pytest.raises(ValueError):
        validate_robot_id(robot_id)
    with pytest.raises(ValueError):
        Topics(robot_id)


def test_no_topic_strings_outside_topics_module():
    """Topics must only be built in topics.py, so the schema can be changed in one place."""
    pattern = re.compile(r"""["'](mosp|sensors|commands)/""")
    offenders = []
    for path in SRC_DIR.rglob("*.py"):
        if path.name == "topics.py":
            continue
        for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if pattern.search(line):
                offenders.append(f"{path.relative_to(SRC_DIR)}:{line_no}: {line.strip()}")
    assert not offenders, "topic strings found, use Topics instead:\n" + "\n".join(offenders)
