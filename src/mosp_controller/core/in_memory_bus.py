"""Message bus without broker, for tests, see bus.py."""

import logging
import typing

from ..mqtt.mqtt_data import MQTTData
from .bus import MessageHandler, Subscriptions, topic_matches


class InMemoryBus:
    """MessageBus that delivers messages directly within one process - no broker needed.

    Behaves like MqttBus as far as nodes can tell: messages are sent as JSON and decoded again
    (so a message that cannot be serialized fails here as well), wildcards and retained messages
    work. Messages are delivered immediately and synchronously, which makes tests deterministic:

        bus = InMemoryBus()
        detector = ObstacleDetector(bus, Topics("test"))
        detector.start()
        bus.publish(topics.ULTRASONIC, UltrasonicData(...))
        assert bus.messages(topics.OBSTACLE) == [ObstacleData(...)]

    Exceptions in handlers are raised by default, so a test fails where the error happens.
    """

    def __init__(self, raise_errors: bool = True):
        self._subscriptions = Subscriptions(logging.getLogger("InMemoryBus"), raise_errors=raise_errors)
        self._retained: typing.Dict[str, str] = {}
        # all published messages in order: (topic, message), for assertions in tests
        self.published: typing.List[typing.Tuple[str, MQTTData]] = []
        # QoS of the last message per topic, for assertions in tests (delivery is always reliable here)
        self.qos: typing.Dict[str, int] = {}

    def publish(self, topic: str, message: MQTTData, retain: bool = False, qos: int = 0) -> None:
        payload = message.to_json()  # like MqttBus: the message must be serializable
        self.published.append((topic, MQTTData.from_json(payload)))
        self.qos[topic] = qos
        if retain:
            self._retained[topic] = payload
        for handler in self._subscriptions.matching_handlers(topic):
            # every receiver gets its own copy, as with a real broker
            self._subscriptions.call(handler, topic, MQTTData.from_json(payload))

    def subscribe(self, topic_filter: str, handler: MessageHandler) -> None:
        self._subscriptions.add(topic_filter, handler)
        # like a broker: deliver the retained messages matching the new subscription
        for topic, payload in list(self._retained.items()):
            if topic_matches(topic_filter, topic):
                self._subscriptions.call(handler, topic, MQTTData.from_json(payload))

    def unsubscribe(self, topic_filter: str, handler: MessageHandler) -> None:
        self._subscriptions.remove(topic_filter, handler)

    # --- helpers for tests ------------------------------------------------------------------------

    def messages(self, topic: str) -> typing.List[MQTTData]:
        """All messages published on a topic so far."""
        return [message for published_topic, message in self.published if published_topic == topic]

    def clear(self) -> None:
        """Forget the published messages (retained messages are kept)."""
        self.published.clear()
