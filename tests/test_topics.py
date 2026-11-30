import pathlib
import re

import pytest

from mosp_controller.mqtt.mqtt_data import MQTTData, UltrasonicData
from mosp_controller.topics import (
    ALL_PLATFORM_CONFIGURATIONS,
    ALL_PLATFORM_ONLINE_STATES,
    STATE,
    Topic,
    Topics,
    TopicSpec,
    platform_id_from_topic,
    validate_platform_id,
)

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


def test_declaration_and_topic():
    topics = Topics("mosp01")

    assert isinstance(Topics.ULTRASONIC, TopicSpec)  # at the class: the declaration
    assert Topics.ULTRASONIC.message_type is UltrasonicData
    assert isinstance(topics.ULTRASONIC, Topic)  # at an instance: the topic of the platform
    assert isinstance(topics.ULTRASONIC, str)
    assert topics.ULTRASONIC.spec is Topics.ULTRASONIC
    assert topics.of(Topics.ULTRASONIC) == topics.ULTRASONIC
    assert type(str(topics.ULTRASONIC)) is str  # plain string, e.g. for logging


def test_declarations_are_complete():
    specs = Topics.specs()
    assert specs, "no topic declarations found"

    for spec in specs:
        assert spec.description, f"{spec.name} has no description"
        assert issubclass(spec.message_type, MQTTData), spec.name
        assert spec.message_type.message_type in MQTTData.registered_types(), spec.name
        # states are retained: new clients get them immediately
        if spec.kind == STATE:
            assert spec.retained, f"state {spec.name} must be retained"

    paths = [(spec.kind, spec.path) for spec in specs]
    assert len(paths) == len(set(paths)), "a topic is declared twice"


def test_topic_check():
    topics = Topics("mosp01")

    topics.ULTRASONIC.check(UltrasonicData(timestamp=1, code=1, tof_us=58, dist_mm=10))
    with pytest.raises(TypeError):
        topics.ULTRASONIC.check(MQTTData.from_json('{"type": "ObstacleData", "distance_mm": 1, "sources": []}'))


def test_all_topics_belong_to_platform():
    topics_a, topics_b = Topics("mosp01"), Topics("mosp02")

    for spec in Topics.specs():
        assert topics_a.of(spec).startswith("mosp/mosp01/"), spec.name
        # topics of different platforms never collide
        assert topics_a.of(spec) != topics_b.of(spec), spec.name


def test_wildcards():
    topics = Topics("mosp01")

    assert topics.ALL_SENSORS == "mosp/mosp01/sensor/#"
    assert topics.ALL_PLATFORM_COMMANDS == "mosp/mosp01/cmd/platform/#"


def test_all_platform_configurations_matches_configuration_topic():
    assert ALL_PLATFORM_CONFIGURATIONS == "mosp/+/state/configuration"
    assert ALL_PLATFORM_CONFIGURATIONS.replace("+", "mosp01") == Topics("mosp01").CONFIGURATION
    assert ALL_PLATFORM_ONLINE_STATES == "mosp/+/state/online"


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


@pytest.mark.parametrize("platform_id", ["mosp01", "mosp_02", "lab-3", "7"])
def test_valid_platform_id(platform_id: str):
    assert validate_platform_id(platform_id) == platform_id
    assert Topics(platform_id).platform_id == platform_id


@pytest.mark.parametrize("platform_id", ["", "MOSP01", "mosp 01", "mosp/01", "mosp+", "mosp#", "<platform id>", "mösp"])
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
