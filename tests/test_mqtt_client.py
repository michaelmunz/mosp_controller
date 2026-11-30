"""Tests of the MQTT clients without broker: the paho client is replaced by a fake."""

import logging
import queue
import threading
import typing

from mosp_controller.mqtt.mqtt_client import BasicMQTTClient
from mosp_controller.mqtt.mqtt_data import MQTTData, MotorCommand
from mosp_controller.remote.gui.app import GuiControllerClient
from mosp_controller.topics import ALL_PLATFORM_CONFIGURATIONS, Topics


class FakePahoClient:
    """Records the calls a BasicMQTTClient makes to paho."""

    def __init__(self, connected: bool = True):
        self.connected = connected
        self.subscribed: typing.List[str] = []
        self.unsubscribed: typing.List[str] = []
        self.published: typing.List[typing.Tuple[str, str]] = []

    def is_connected(self) -> bool:
        return self.connected

    def subscribe(self, topic: str) -> None:
        self.subscribed.append(topic)

    def unsubscribe(self, topic: str) -> None:
        self.unsubscribed.append(topic)

    def publish(self, topic: str, payload: str, retain: bool = False) -> None:
        self.published.append((topic, payload))


def without_broker(client: BasicMQTTClient, topics: typing.List[str], connected: bool = True) -> FakePahoClient:
    """Initialize the attributes BasicMQTTClient.__init__ would set, but with a fake paho client."""
    fake = FakePahoClient(connected)
    client.client = fake  # type: ignore[assignment]
    client.client_id = "test"
    client.topics_to_subscribe = list(topics)
    client._topics_lock = threading.Lock()
    client.logger = logging.getLogger("test")
    return fake


class RecordingClient(BasicMQTTClient):
    def __init__(self):  # does not call super().__init__, which would connect to the broker
        pass

    def on_mqtt_data(self, data: MQTTData, topic: str) -> None:
        pass


def test_subscribe_while_connected():
    client = RecordingClient()
    fake = without_broker(client, ["a"])

    client.subscribe("b")
    client.subscribe("b")  # subscribing twice has no effect

    assert fake.subscribed == ["b"]
    assert client.topics_to_subscribe == ["a", "b"]


def test_subscribe_while_disconnected_is_done_on_connect():
    client = RecordingClient()
    fake = without_broker(client, ["a"], connected=False)

    client.subscribe("b")
    assert fake.subscribed == []

    class ReasonCode:
        is_failure = False

    client.on_connect(None, None, None, ReasonCode(), None)
    assert fake.subscribed == ["a", "b"]


def test_unsubscribe():
    client = RecordingClient()
    fake = without_broker(client, ["a", "b"])

    client.unsubscribe("a")
    client.unsubscribe("not subscribed")

    assert fake.unsubscribed == ["a"]
    assert client.topics_to_subscribe == ["b"]


def test_default_topic_list_is_not_shared():
    """The default of topics_to_subscribe must not be one list shared by all clients."""
    import inspect

    default = inspect.signature(BasicMQTTClient.__init__).parameters["topics_to_subscribe"].default
    assert default is None


def make_gui_client() -> typing.Tuple[GuiControllerClient, FakePahoClient]:
    client = GuiControllerClient.__new__(GuiControllerClient)
    client._queue = queue.Queue()
    client.topics = None
    client.operator_id = "gui-test"
    fake = without_broker(client, [ALL_PLATFORM_CONFIGURATIONS])
    return client, fake


def test_gui_sends_nothing_without_selected_platform():
    client, fake = make_gui_client()

    client.send_motor(50, 50)
    client.send_platform_mode(0)
    client.send_emergency_stop("manual", True)

    assert fake.published == []


def test_gui_select_platform_subscribes_its_topics():
    client, fake = make_gui_client()
    topics = Topics("mosp01")

    client.select_platform(topics)
    client.send_motor(10, -10)

    assert set(fake.subscribed) == set(GuiControllerClient.platform_topics(topics))
    assert [topic for topic, _ in fake.published] == [topics.MOTOR_LEFT, topics.MOTOR_RIGHT]
    assert MQTTData.from_json(fake.published[1][1]) == MotorCommand(
        timestamp=MQTTData.from_json(fake.published[1][1]).timestamp,
        pwm=-10,  # type: ignore[attr-defined]
    )


def test_gui_switch_platform():
    client, fake = make_gui_client()
    old, new = Topics("mosp01"), Topics("mosp02")

    client.select_platform(old)
    client.select_platform(new)

    assert set(fake.unsubscribed) == set(GuiControllerClient.platform_topics(old))
    # signed off at the old MOSP, so its safety node does not stop it
    sign_off = [MQTTData.from_json(payload) for topic, payload in fake.published if topic == old.HEARTBEAT]
    assert [h.active for h in sign_off] == [False]  # type: ignore[attr-defined]
    assert client.topics_to_subscribe == [ALL_PLATFORM_CONFIGURATIONS] + GuiControllerClient.platform_topics(new)


def test_gui_heartbeat():
    client, fake = make_gui_client()
    client.send_heartbeat()
    assert fake.published == []  # nothing selected: no heartbeat

    topics = Topics("mosp01")
    client.select_platform(topics)
    client.send_heartbeat()

    heartbeats = [MQTTData.from_json(payload) for topic, payload in fake.published if topic == topics.HEARTBEAT]
    assert [(h.client_id, h.active) for h in heartbeats] == [("gui-test", True)]  # type: ignore[attr-defined]
