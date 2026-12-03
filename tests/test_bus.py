"""Tests of the message buses (InMemoryBus, MqttBus without broker) and the Node base class."""

import logging
import typing

import pytest

from mosp_controller.core import InMemoryBus, MqttBus, Node, topic_matches
from mosp_controller.mqtt.mqtt_data import MotorCommand, MQTTData, ObstacleData, UltrasonicData
from mosp_controller.topics import Topics

Received = typing.List[typing.Tuple[str, MQTTData]]


def recorder() -> typing.Tuple[Received, typing.Callable[[str, MQTTData], None]]:
    received: Received = []
    return received, lambda topic, message: received.append((topic, message))


@pytest.mark.parametrize(
    "topic_filter, topic, matches",
    [
        ("mosp/a/sensor/imu", "mosp/a/sensor/imu", True),
        ("mosp/a/sensor/imu", "mosp/a/sensor/ultrasonic", False),
        ("mosp/+/state/mode", "mosp/a/state/mode", True),
        ("mosp/a/sensor/#", "mosp/a/sensor/wheel_rpm/left", True),
        ("mosp/a/sensor/#", "mosp/a/cmd/motor/left", False),
    ],
)
def test_topic_matches(topic_filter: str, topic: str, matches: bool):
    assert topic_matches(topic_filter, topic) == matches


# --- InMemoryBus ---------------------------------------------------------------------------------


def test_in_memory_bus_delivers_to_matching_subscribers():
    bus = InMemoryBus()
    exact, on_exact = recorder()
    wildcard, on_wildcard = recorder()
    other, on_other = recorder()
    bus.subscribe("mosp/a/cmd/motor/left", on_exact)
    bus.subscribe("mosp/a/cmd/#", on_wildcard)
    bus.subscribe("mosp/b/cmd/#", on_other)

    command = MotorCommand(timestamp=1, pwm=10)
    bus.publish("mosp/a/cmd/motor/left", command)

    assert exact == [("mosp/a/cmd/motor/left", command)]
    assert wildcard == [("mosp/a/cmd/motor/left", command)]
    assert other == []
    assert bus.messages("mosp/a/cmd/motor/left") == [command]


def test_in_memory_bus_receiver_gets_a_copy():
    """Like with a real broker, the receiver gets a decoded copy, not the sent object."""
    bus = InMemoryBus()
    received, on_message = recorder()
    bus.subscribe("t", on_message)

    command = MotorCommand(timestamp=1, pwm=10)
    bus.publish("t", command)

    assert received[0][1] == command
    assert received[0][1] is not command


def test_in_memory_bus_retained_message_for_late_subscriber():
    bus = InMemoryBus()
    bus.publish("mosp/a/state/mode", MotorCommand(timestamp=1, pwm=1), retain=True)
    bus.publish("mosp/a/state/mode", MotorCommand(timestamp=2, pwm=2), retain=True)  # replaces the first
    bus.publish("mosp/a/sensor/imu", MotorCommand(timestamp=3, pwm=3))  # not retained

    received, on_message = recorder()
    bus.subscribe("mosp/a/#", on_message)

    assert received == [("mosp/a/state/mode", MotorCommand(timestamp=2, pwm=2))]


def test_in_memory_bus_unsubscribe():
    bus = InMemoryBus()
    received, on_message = recorder()
    bus.subscribe("t", on_message)
    bus.unsubscribe("t", on_message)

    bus.publish("t", MotorCommand(timestamp=1, pwm=10))

    assert received == []


def test_in_memory_bus_raises_handler_errors_by_default():
    bus = InMemoryBus()

    def broken(topic: str, message: MQTTData) -> None:
        raise RuntimeError("bug in node")

    bus.subscribe("t", broken)
    with pytest.raises(RuntimeError):
        bus.publish("t", MotorCommand(timestamp=1, pwm=10))


def test_handler_error_does_not_stop_other_handlers():
    bus = InMemoryBus(raise_errors=False)
    received, on_message = recorder()

    def broken(topic: str, message: MQTTData) -> None:
        raise RuntimeError("bug in node")

    bus.subscribe("t", broken)
    bus.subscribe("t", on_message)
    bus.publish("t", MotorCommand(timestamp=1, pwm=10))

    assert len(received) == 1


# --- MqttBus without broker ----------------------------------------------------------------------


class FakeMessageInfo:
    """Like paho's MQTTMessageInfo: wait_for_publish() waits until the broker acknowledges the message."""

    def __init__(self, events: typing.List[str], qos: int):
        self.events = events

    def wait_for_publish(self, timeout: typing.Optional[float] = None) -> None:
        self.events.append("wait_for_publish")


class FakePaho:
    def __init__(self):
        self.subscribed: typing.List[str] = []
        self.subscribe_qos: typing.List[int] = []
        self.publish_qos: typing.List[int] = []
        self.unsubscribed: typing.List[str] = []
        self.published: typing.List[typing.Tuple[str, str, bool]] = []
        self.will: typing.Optional[typing.Tuple[str, str, bool]] = None
        self.on_disconnect: typing.Optional[typing.Callable] = None
        self.events: typing.List[str] = []
        self.disconnected = False

    def subscribe(self, topic: str, qos: int = 0) -> None:
        self.subscribed.append(topic)
        self.subscribe_qos.append(qos)

    def unsubscribe(self, topic: str) -> None:
        self.unsubscribed.append(topic)

    def publish(self, topic: str, payload: str, retain: bool = False, qos: int = 0) -> FakeMessageInfo:
        self.published.append((topic, payload, retain))
        self.publish_qos.append(qos)
        return FakeMessageInfo(self.events, qos)

    def will_set(self, topic: str, payload: str, qos: int = 0, retain: bool = False) -> None:
        self.will = (topic, payload, retain)

    def connect_async(self, host: str, port: int, keepalive: int) -> None:
        pass

    def loop_start(self) -> None:
        pass

    def loop_stop(self) -> None:
        self.events.append("loop_stop")

    def disconnect(self) -> None:
        self.events.append("disconnect")
        self.disconnected = True
        # like paho: report the closed connection via the on_disconnect callback
        if self.on_disconnect is not None:
            self.on_disconnect(None, None, None, ReasonCode(), None)


class ReasonCode:
    def __init__(self, failure: bool = False):
        self.is_failure = failure


class FakeMessage:
    def __init__(self, topic: str, payload: bytes):
        self.topic = topic
        self.payload = payload


def make_mqtt_bus() -> typing.Tuple[MqttBus, FakePaho]:
    bus = MqttBus("localhost", 1883, client_id="test")  # no connection: connect() is not called
    fake = FakePaho()
    bus.client = fake  # type: ignore[assignment]
    return bus, fake


def test_mqtt_bus_does_not_connect_in_constructor():
    bus = MqttBus("host.invalid", 1883, client_id="test")
    assert not bus.is_connected()


def test_mqtt_bus_subscribes_on_connect_and_reconnect():
    bus, fake = make_mqtt_bus()
    _, handler = recorder()
    bus.subscribe("a", handler)
    bus.subscribe("b/#", handler)
    bus.subscribe("a", handler)  # second handler for the same filter: subscribed only once
    assert fake.subscribed == []  # not connected yet

    bus._on_connect(None, None, None, ReasonCode(), None)
    assert fake.subscribed == ["a", "b/#"]
    assert bus.is_connected()

    bus._on_disconnect(None, None, None, ReasonCode(failure=True), None)
    assert not bus.is_connected()
    bus._on_connect(None, None, None, ReasonCode(), None)
    assert fake.subscribed == ["a", "b/#", "a", "b/#"]


def test_mqtt_bus_dispatches_decoded_messages():
    bus, _ = make_mqtt_bus()
    received, handler = recorder()
    bus.subscribe("mosp/a/cmd/#", handler)

    command = MotorCommand(timestamp=1, pwm=10)
    bus._on_message(None, None, FakeMessage("mosp/a/cmd/motor/left", command.to_json().encode()))
    bus._on_message(None, None, FakeMessage("mosp/a/cmd/motor/left", b"garbage"))  # dropped
    bus._on_message(None, None, FakeMessage("mosp/a/cmd/motor/left", b""))  # deleted retained message

    assert received == [("mosp/a/cmd/motor/left", command)]


def test_mqtt_bus_handler_error_is_logged(caplog: pytest.LogCaptureFixture):
    bus, _ = make_mqtt_bus()
    received, handler = recorder()

    def broken(topic: str, message: MQTTData) -> None:
        raise RuntimeError("bug in node")

    bus.subscribe("t", broken)
    bus.subscribe("t", handler)
    with caplog.at_level(logging.ERROR):
        bus._on_message(None, None, FakeMessage("t", MotorCommand(timestamp=1, pwm=1).to_json().encode()))

    assert len(received) == 1
    assert "bug in node" in caplog.text


def test_mqtt_bus_publish_and_unsubscribe():
    bus, fake = make_mqtt_bus()
    _, handler = recorder()
    bus.subscribe("t", handler)
    bus._on_connect(None, None, None, ReasonCode(), None)

    bus.publish("t", MotorCommand(timestamp=1, pwm=10), retain=True)
    bus.unsubscribe("t", handler)

    assert fake.published == [("t", MotorCommand(timestamp=1, pwm=10).to_json(), True)]
    assert fake.unsubscribed == ["t"]


def test_mqtt_bus_qos():
    """Subscriptions always with QoS 1, publishing with the QoS of the sender - also when sent later."""
    bus, fake = make_mqtt_bus()
    _, handler = recorder()
    bus.subscribe("t", handler)
    bus.publish("state", MotorCommand(timestamp=1, pwm=0), retain=True, qos=1)  # not connected: sent later

    bus._on_connect(None, None, None, ReasonCode(), None)
    bus.publish("t", MotorCommand(timestamp=1, pwm=10))

    assert fake.subscribe_qos == [1]
    assert fake.publish_qos == [1, 0]


# --- Node ------------------------------------------------------------------------------------------


class EchoNode(Node):
    """Republishes the distance of every UltrasonicData as ObstacleData."""

    node_name = "echo"

    def start(self) -> None:
        self.subscribe(self.topics.ULTRASONIC, self.on_ultrasonic, UltrasonicData)

    def on_ultrasonic(self, data: UltrasonicData) -> None:
        self.publish(self.topics.OBSTACLE, ObstacleData(distance_mm=data.dist_mm, sources=["echo"]))


def ultrasonic(dist_mm: int) -> UltrasonicData:
    return UltrasonicData(timestamp=1, code=0x601, tof_us=dist_mm * 58 // 10, dist_mm=dist_mm)


def test_node_receives_only_its_message_type():
    bus, topics = InMemoryBus(), Topics("test")
    EchoNode(bus, topics).start()

    bus.publish(topics.ULTRASONIC, MotorCommand(timestamp=1, pwm=1))  # wrong type: ignored
    bus.publish(topics.ULTRASONIC, ultrasonic(123))

    assert bus.messages(topics.OBSTACLE) == [ObstacleData(distance_mm=123, sources=["echo"])]


def test_node_stop_removes_subscriptions():
    bus, topics = InMemoryBus(), Topics("test")
    node = EchoNode(bus, topics)
    node.start()
    node.stop()

    bus.publish(topics.ULTRASONIC, ultrasonic(123))

    assert bus.messages(topics.OBSTACLE) == []


def test_node_name():
    bus, topics = InMemoryBus(), Topics("test")

    assert EchoNode(bus, topics).name == "echo"


def test_mqtt_bus_sends_retained_messages_after_connecting():
    """States published before the connection exists are sent afterwards - the latest per topic."""
    bus, fake = make_mqtt_bus()

    bus.publish("state/mode", MotorCommand(timestamp=1, pwm=1), retain=True)
    bus.publish("state/mode", MotorCommand(timestamp=2, pwm=2), retain=True)
    bus.publish("cmd/motor/left", MotorCommand(timestamp=3, pwm=3))  # command: dropped, not sent later
    assert fake.published == []

    bus._on_connect(None, None, None, ReasonCode(), None)

    assert fake.published == [("state/mode", MotorCommand(timestamp=2, pwm=2).to_json(), True)]


def test_mqtt_bus_online_state_and_last_will():
    """The broker publishes the last will "offline" if the connection breaks off (crash, power loss)."""
    from mosp_controller.mqtt.mqtt_data import OnlineState

    bus = MqttBus("localhost", 1883, client_id="test", online_topic="mosp/a/state/online")
    fake = FakePaho()
    fake.on_disconnect = bus._on_disconnect
    bus.client = fake  # type: ignore[assignment]

    bus.connect()
    assert fake.will is not None
    topic, payload, retain = fake.will
    assert topic == "mosp/a/state/online" and retain
    assert MQTTData.from_json(payload).online is False  # type: ignore[attr-defined]

    bus._on_connect(None, None, None, ReasonCode(), None)
    online = [MQTTData.from_json(p) for t, p, r in fake.published if t == "mosp/a/state/online"]
    assert [o.online for o in online] == [True]  # type: ignore[attr-defined]
    assert isinstance(online[0], OnlineState)

    bus.disconnect()  # clean disconnect: no last will, so offline is published explicitly
    online = [MQTTData.from_json(p) for t, p, r in fake.published if t == "mosp/a/state/online"]
    assert [o.online for o in online] == [True, False]  # type: ignore[attr-defined]
    assert fake.disconnected


def test_mqtt_bus_disconnect_waits_until_queued_messages_are_sent():
    """paho may only queue a message; the network thread must not be stopped before the connection
    is closed (on_disconnect), otherwise e.g. the final heartbeat sign-off is lost."""
    import threading

    bus, fake = make_mqtt_bus()
    bus._on_connect(None, None, None, ReasonCode(), None)

    def disconnect_later() -> None:
        # paho closes the connection asynchronously, after the queued messages were written
        fake.disconnected = True
        threading.Timer(
            0.2, lambda: (fake.events.append("on_disconnect"), bus._on_disconnect(None, None, None, ReasonCode(), None))
        ).start()

    fake.disconnect = disconnect_later  # type: ignore[method-assign]
    bus.disconnect()

    assert fake.events == ["on_disconnect", "loop_stop"]


def test_mqtt_bus_disconnect_waits_for_acknowledged_qos1_messages():
    """A QoS 1 message (e.g. the heartbeat sign-off) reaches the broker before the connection is closed."""
    bus, fake = make_mqtt_bus()
    fake.on_disconnect = bus._on_disconnect
    bus._on_connect(None, None, None, ReasonCode(), None)

    bus.publish("sensor", MotorCommand(timestamp=1, pwm=1))  # QoS 0: nothing to wait for
    bus.publish("cmd/platform/heartbeat", MotorCommand(timestamp=2, pwm=0), qos=1)
    bus.disconnect()

    assert fake.events == ["wait_for_publish", "disconnect", "loop_stop"]
