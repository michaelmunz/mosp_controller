"""Message bus via an MQTT broker, see bus.py."""

import logging
import threading
import typing

import paho.mqtt.client as mqtt

from .. import utils
from ..mqtt.mqtt_data import MessageDecodeError, MQTTData, OnlineState
from .bus import MessageHandler, Subscriptions


# Subscriptions always use QoS 1. A message is delivered with the lower QoS of sender and
# subscription - so the sender decides: sensor data stays QoS 0, safety messages arrive with QoS 1.
SUBSCRIBE_QOS = 1


class MqttBus:
    """MessageBus via an MQTT broker. All nodes of a process share one MqttBus, i.e. one connection.

    Usage:
        bus = MqttBus("localhost", 1883, client_id="mosp01-nodes")
        node = ObstacleDetector(bus, topics)
        node.start()          # subscribes - possible before the connection exists
        bus.connect()         # connects in the background and reconnects automatically
        ...
        bus.disconnect()

    Threads: all handlers are called one after the other in the network thread of paho-mqtt.
    A handler must therefore not block for a long time.
    """

    def __init__(
        self, host: str, port: int, client_id: str, keepalive: int = 60, online_topic: typing.Optional[str] = None
    ):
        """Only creates the bus - the connection is established by connect().

        Args:
            host: host name or IP address of the MQTT broker
            port: port of the MQTT broker, usually 1883
            client_id: id of the connection; must be unique on the broker, two clients with the same
                id disconnect each other
            keepalive: seconds between pings to the broker
            online_topic: if given, OnlineState(online=True) is published there (retained) after
                connecting, and OnlineState(online=False) when disconnecting. online=False is also
                registered as last will, so the broker publishes it when the connection breaks off
                (crash, power or WLAN loss).
        """
        self.host = host
        self.port = port
        self.client_id = client_id
        self.keepalive = keepalive
        self.online_topic = online_topic
        self.logger = logging.getLogger(f"MqttBus<{client_id}>")
        self._subscriptions = Subscriptions(self.logger)
        self._connected = threading.Event()
        # set by paho when the connection is closed, see disconnect()
        self._disconnected = threading.Event()
        # retained messages published before the connection was established: topic -> payload
        self._pending_retained: typing.Dict[str, typing.Tuple[str, int]] = {}  # topic -> (payload, qos)
        # the last message sent with QoS 1, see disconnect()
        self._last_qos1: typing.Optional[mqtt.MQTTMessageInfo] = None
        self._lock = threading.Lock()

        self.client = mqtt.Client(client_id=client_id, callback_api_version=mqtt.CallbackAPIVersion.VERSION2)  # type: ignore
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message
        # if the broker is not reachable (yet), try again after 1 s, 2 s, 4 s, ... up to 30 s
        self.client.reconnect_delay_set(min_delay=1, max_delay=30)

    # --- connection -------------------------------------------------------------------------

    def connect(self) -> None:
        """Connect to the broker in the background. Does not fail if the broker is not reachable yet."""
        self.logger.info(f"Connecting to MQTT broker at {self.host}:{self.port} ...")
        if self.online_topic is not None:
            self.client.will_set(self.online_topic, self._online_payload(False), qos=1, retain=True)
        self.client.connect_async(self.host, self.port, self.keepalive)
        self.client.loop_start()

    def wait_until_connected(self, timeout: typing.Optional[float] = None) -> bool:
        """Block until the connection is established. Returns False on timeout."""
        return self._connected.wait(timeout)

    def is_connected(self) -> bool:
        return self._connected.is_set()

    def disconnect(self, timeout: float = 2.0) -> None:
        """Disconnect from the broker.

        Messages published before with QoS 1 (e.g. a final motor stop or heartbeat sign-off) are
        guaranteed to reach the broker: disconnect() first waits until the broker has acknowledged them.
        Messages with QoS 0 may be lost when disconnecting right after publishing them - send last
        messages that matter with QoS 1.

        Why waiting is needed: paho writes the messages and closes the connection right after. If
        messages from the broker are still unread at that moment, the operating system may reset the
        connection, and the broker loses what it has not read yet. In addition, we wait until paho
        reports the closed connection (on_disconnect) before stopping its network thread.

        Waiting for the last QoS 1 message is enough: the broker acknowledges QoS 1 messages in the
        order it received them (MQTT standard), so all earlier ones are acknowledged as well.
        """
        was_connected = self.is_connected()
        if self.online_topic is not None and was_connected:
            # a clean disconnect does not trigger the last will: report offline ourselves
            self._last_qos1 = self.client.publish(self.online_topic, self._online_payload(False), qos=1, retain=True)
        if was_connected and self._last_qos1 is not None:
            try:
                self._last_qos1.wait_for_publish(timeout)
            except (RuntimeError, ValueError):  # paho could not send it, e.g. the connection was lost before
                pass
        self._disconnected.clear()
        self.client.disconnect()
        if was_connected and not self._disconnected.wait(timeout):
            self.logger.warning("Disconnect not confirmed in time, queued messages may be lost")
        self.client.loop_stop()

    # --- MessageBus ---------------------------------------------------------------------------

    def publish(self, topic: str, message: MQTTData, retain: bool = False, qos: int = 0) -> None:
        """Publish a message.

        Without connection to the broker:
          - retained messages (states) are kept and sent after connecting - only the latest per topic
          - other messages are dropped: a command delivered seconds later (e.g. a motor PWM) would be
            dangerous, the sender has to send it again when it is still valid
        """
        payload = message.to_json()
        with self._lock:
            if not self.is_connected():
                if retain:
                    self._pending_retained[topic] = (payload, qos)
                    self.logger.debug(f"Not connected, sending later: {topic}")
                else:
                    self.logger.debug(f"Not connected, dropping message on {topic}")
                return
        self.logger.debug(f"Publishing to {topic}: {payload}")
        info = self.client.publish(topic, payload, qos=qos, retain=retain)
        if qos > 0:
            self._last_qos1 = info  # see disconnect()

    def subscribe(self, topic_filter: str, handler: MessageHandler) -> None:
        if self._subscriptions.add(topic_filter, handler) and self.is_connected():
            self.client.subscribe(topic_filter, qos=SUBSCRIBE_QOS)

    def unsubscribe(self, topic_filter: str, handler: MessageHandler) -> None:
        if self._subscriptions.remove(topic_filter, handler) and self.is_connected():
            self.client.unsubscribe(topic_filter)

    @staticmethod
    def _online_payload(online: bool) -> str:
        return OnlineState(timestamp=utils.get_current_timestamp(), online=online).to_json()

    # --- paho callbacks (network thread) --------------------------------------------------------

    def _on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        if reason_code.is_failure:
            self.logger.error(f"Connection to MQTT broker failed: {reason_code}")
            return
        self.logger.info(f"Connected to MQTT broker at {self.host}:{self.port}")
        # (re)subscribe all topic filters: after a reconnect the broker has forgotten them
        for topic_filter in self._subscriptions.topic_filters():
            self.client.subscribe(topic_filter, qos=SUBSCRIBE_QOS)
        with self._lock:
            # retained messages published while not connected
            for topic, (payload, qos) in self._pending_retained.items():
                self.client.publish(topic, payload, qos=qos, retain=True)
            self._pending_retained.clear()
            if self.online_topic is not None:
                self.client.publish(self.online_topic, self._online_payload(True), qos=1, retain=True)
            self._connected.set()

    def _on_disconnect(self, client, userdata, flags, reason_code, properties) -> None:
        self._connected.clear()
        self._disconnected.set()
        if reason_code.is_failure:
            self.logger.warning(f"Connection to MQTT broker lost ({reason_code}), reconnecting ...")

    def _on_message(self, client, userdata, msg: mqtt.MQTTMessage) -> None:
        if not msg.payload:
            return  # empty payload: a retained message was deleted
        try:
            message = MQTTData.from_json(msg.payload)
        except MessageDecodeError as e:
            # a single invalid message must not stop the bus
            self.logger.warning(f"Dropping invalid message on topic {msg.topic}: {e}")
            return
        self._subscriptions.dispatch(msg.topic, message)
