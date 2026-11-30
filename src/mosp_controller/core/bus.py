"""Message bus: the only way nodes communicate with each other.

A node never talks to another node directly. It publishes messages on topics and subscribes to
topics, the bus delivers the messages (publish/subscribe pattern). Which bus is used is decided by
whoever creates the nodes (dependency injection):

    MqttBus       messages go via an MQTT broker, so nodes can run in different processes and on
                  different computers (Raspberry Pi, PC)
    InMemoryBus   messages are delivered directly within one process, without broker - for tests

Both implement the protocol MessageBus, so a node works with either of them unchanged.
"""

import logging
import threading
import typing

import paho.mqtt.client as mqtt

from ..mqtt.mqtt_data import MQTTData
from ..topics import Topic

# function called for every received message: handler(topic, message)
MessageHandler = typing.Callable[[str, MQTTData], None]


class MessageBus(typing.Protocol):
    """Interface of a message bus, see module documentation."""

    def publish(self, topic: str, message: MQTTData, retain: typing.Optional[bool] = None) -> None:
        """Send a message to all subscribers of the topic.

        retain=True: the bus keeps the last message of the topic and delivers it to everyone who
        subscribes later (used for states like the platform mode). Default: as declared for the topic
        (see topics.py), False for plain topic strings.

        Raises TypeError if the message is not of the type declared for the topic.
        """
        ...

    def subscribe(self, topic_filter: str, handler: MessageHandler) -> None:
        """Call handler(topic, message) for every message on topics matching topic_filter.

        topic_filter may contain the MQTT wildcards "+" (one level) and "#" (all remaining levels).
        """
        ...

    def unsubscribe(self, topic_filter: str, handler: MessageHandler) -> None:
        """Stop calling a handler registered with subscribe()."""
        ...


def prepare_publish(topic: str, message: MQTTData, retain: typing.Optional[bool]) -> bool:
    """Check the message against the declaration of the topic and return whether to retain it.

    Used by all buses, so every publisher (nodes, GUI, CLI, tests) is checked the same way.
    """
    if isinstance(topic, Topic):
        topic.check(message)
        if retain is None:
            return topic.spec.retained
    return bool(retain)


def topic_matches(topic_filter: str, topic: str) -> bool:
    """True if topic matches topic_filter (with MQTT wildcards "+" and "#")."""
    return mqtt.topic_matches_sub(topic_filter, topic)


class Subscriptions:
    """The subscriptions of a bus: topic filter -> handlers. Used by MqttBus and InMemoryBus.

    Thread-safe, as handlers may be added from one thread while messages arrive in another.
    """

    def __init__(self, logger: logging.Logger, raise_errors: bool = False):
        """raise_errors=False: an exception in a handler is logged and the other handlers are still called."""
        self._handlers: typing.Dict[str, typing.List[MessageHandler]] = {}
        self._lock = threading.Lock()
        self._logger = logger
        self._raise_errors = raise_errors

    def add(self, topic_filter: str, handler: MessageHandler) -> bool:
        """Add a handler. Returns True if the topic filter is new (and must be subscribed at the broker)."""
        with self._lock:
            handlers = self._handlers.setdefault(topic_filter, [])
            is_new = not handlers
            handlers.append(handler)
            return is_new

    def remove(self, topic_filter: str, handler: MessageHandler) -> bool:
        """Remove a handler. Returns True if the topic filter has no handlers anymore."""
        with self._lock:
            handlers = self._handlers.get(topic_filter, [])
            if handler in handlers:
                handlers.remove(handler)
            if handlers:
                return False
            self._handlers.pop(topic_filter, None)
            return True

    def topic_filters(self) -> typing.List[str]:
        with self._lock:
            return list(self._handlers)

    def matching_handlers(self, topic: str) -> typing.List[MessageHandler]:
        with self._lock:
            return [
                handler
                for topic_filter, handlers in self._handlers.items()
                if topic_matches(topic_filter, topic)
                for handler in handlers
            ]

    def dispatch(self, topic: str, message: MQTTData) -> None:
        """Call all handlers subscribed to a filter matching the topic."""
        for handler in self.matching_handlers(topic):
            self.call(handler, topic, message)

    def call(self, handler: MessageHandler, topic: str, message: MQTTData) -> None:
        """Call one handler; an exception is logged (or raised, if raise_errors is set)."""
        try:
            handler(topic, message)
        except Exception:
            if self._raise_errors:
                raise
            # one faulty node must not stop the others
            self._logger.exception(f"Error in handler for topic {topic}")
