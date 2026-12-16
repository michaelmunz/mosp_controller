import pathlib
import re

import pytest

from mosp_controller.mqtt.mqtt_data import MQTTData
from mosp_controller.topics import ALL_PLATFORM_CONFIGURATIONS, Topics, platform_id_from_topic, validate_platform_id
from mosp_controller.topics import STATE, TOPIC_TABLE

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


def test_all_topics_belong_to_platform():
    topics_a, topics_b = Topics("mosp01"), Topics("mosp02")
    names = [name for name in vars(topics_a) if name.isupper()]

    assert names, "no topic attributes found"
    for name in names:
        assert getattr(topics_a, name).startswith("mosp/mosp01/"), name
        # topics of different platforms never collide
        assert getattr(topics_a, name) != getattr(topics_b, name), name


def test_wildcards():
    topics = Topics("mosp01")

    assert topics.ALL_SENSORS == "mosp/mosp01/sensor/#"
    assert topics.ALL_PLATFORM_COMMANDS == "mosp/mosp01/cmd/platform/#"


def test_all_platform_configurations_matches_configuration_topic():
    assert ALL_PLATFORM_CONFIGURATIONS == "mosp/+/state/configuration"
    assert ALL_PLATFORM_CONFIGURATIONS.replace("+", "mosp01") == Topics("mosp01").CONFIGURATION


@pytest.mark.parametrize(
    "topic, platform_id",
    [
        ("mosp/mosp01/state/configuration", "mosp01"),
        ("mosp/lab-3/sensor/imu", "lab-3"),
        ("mosp/mosp01", None),  # no kind
        ("other/mosp01/sensor/imu", None),
        ("mosp/+/state/configuration", None),
        ("", None),
    ],
)
def test_platform_id_from_topic(topic: str, platform_id):
    assert platform_id_from_topic(topic) == platform_id


@pytest.mark.parametrize("platform_id", ["mosp01", "lab-3", "7", "a" * 63])
def test_valid_platform_id(platform_id: str):
    assert validate_platform_id(platform_id) == platform_id
    assert Topics(platform_id).platform_id == platform_id


@pytest.mark.parametrize(
    "platform_id",
    [
        "",
        "MOSP01",
        "mosp 01",
        "mosp/01",
        "mosp+",
        "mosp#",
        "<platform id>",
        "mösp",
        "mosp_02",  # no "_": the platform id is the hostname
        "-mosp",
        "mosp-",
        "a" * 64,
    ],
)
def test_invalid_platform_id(platform_id: str):
    with pytest.raises(ValueError):
        validate_platform_id(platform_id)
    with pytest.raises(ValueError):
        Topics(platform_id)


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


def test_topic_table_matches_topics():
    """Every topic of Topics is listed in TOPIC_TABLE (used for the documentation) and vice versa."""
    topics = Topics("mosp01")
    attributes = {name for name, value in vars(topics).items() if name.isupper() and not value.endswith("#")}

    assert {row[0] for row in TOPIC_TABLE} == attributes


def test_topic_table_entries():
    topics = Topics("mosp01")
    for attribute, message_type, retained, description in TOPIC_TABLE:
        assert issubclass(message_type, MQTTData), attribute
        assert description, f"{attribute} has no description"
        # states are retained: new clients get them immediately
        if f"/{STATE}/" in getattr(topics, attribute):
            assert retained, f"state {attribute} must be retained"
