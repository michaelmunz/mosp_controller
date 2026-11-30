"""Node: a building block of the MOSP software.

A node does one job, e.g. detecting obstacles. It communicates only via messages on topics -
it does not know which other nodes exist, where they run or how the messages are transported.
Therefore every node can run on the Raspberry Pi or on a PC, alone or together with others.

Example - a node that reports obstacles closer than 400 mm:

    class ObstacleDetector(Node):
        node_name = "obstacle_detector"

        def start(self) -> None:
            # call on_ultrasonic for every UltrasonicData message on the ultrasonic topic
            self.subscribe(self.topics.ULTRASONIC, self.on_ultrasonic, UltrasonicData)

        def on_ultrasonic(self, data: UltrasonicData) -> None:
            if data.dist_mm < 400:
                self.publish(self.topics.OBSTACLE, ObstacleData(distance_mm=data.dist_mm, sources=["ultrasonic"]))

Creating and starting it (done by the launcher or a test):

    node = ObstacleDetector(bus, Topics("mosp01"))
    node.start()

Everything a node needs is passed to its constructor (dependency injection): the bus to communicate
and the topics of its MOSP. A node never creates connections itself and uses no global variables -
that is why it can be tested with an InMemoryBus, without broker and without hardware.
"""

import abc
import logging
import threading
import typing

from ..mqtt.mqtt_data import MQTTData
from ..topics import Topics
from .bus import MessageBus, MessageHandler

M = typing.TypeVar("M", bound=MQTTData)


class Node(abc.ABC):
    """Base class of all nodes, see module documentation."""

    # name of the node, e.g. "obstacle_detector"; used for logging and as default client id
    node_name: typing.ClassVar[str] = "node"

    def __init__(self, bus: MessageBus, topics: Topics):
        """Create the node.

        Args:
            bus: message bus to communicate with other nodes
            topics: topics of the MOSP this node belongs to
        """
        self.bus = bus
        self.topics = topics
        self.name = self.node_name
        self.logger = logging.getLogger(f"node.{self.name}")
        self._subscriptions: typing.List[typing.Tuple[str, MessageHandler]] = []
        self._stopped = threading.Event()

    @abc.abstractmethod
    def start(self) -> None:
        """Start the node: subscribe to the topics it needs. Called once after creation."""

    def stop(self) -> None:
        """Stop the node: remove all its subscriptions and end its periodic tasks."""
        self._stopped.set()
        for topic_filter, handler in self._subscriptions:
            self.bus.unsubscribe(topic_filter, handler)
        self._subscriptions.clear()

    def every(self, interval_s: float, task: typing.Callable[[], None]) -> None:
        """Call task() every interval_s seconds until the node is stopped (e.g. to check timeouts).

        The task runs in a thread of its own, at the same time as the message handlers: protect data
        used by both with a lock.
        """

        def loop() -> None:
            while not self._stopped.wait(interval_s):
                try:
                    task()
                except Exception:
                    self.logger.exception("Error in periodic task")

        threading.Thread(target=loop, name=f"{self.name}-every-{interval_s}s", daemon=True).start()

    def subscribe(
        self,
        topic_filter: str,
        handler: typing.Callable[[M], None],
        message_type: typing.Type[M] = MQTTData,  # type: ignore[assignment]
    ) -> None:
        """Call handler(message) for every message of message_type on topics matching topic_filter.

        Messages of other types on the same topic are ignored, so the handler can rely on the type
        (a client written in another language could send anything).

        Args:
            topic_filter: a topic, e.g. ``self.topics.ULTRASONIC``, or a filter with wildcards
            handler: called with every received message of message_type
            message_type: type of the messages expected on the topic, e.g. UltrasonicData.
                Default: MQTTData, i.e. all messages.
        """

        def receive(topic: str, message: MQTTData) -> None:
            if isinstance(message, message_type):
                handler(message)
            else:
                self.logger.debug(f"Ignoring {message.message_type} on {topic}, expected {message_type.__name__}")

        self.bus.subscribe(topic_filter, receive)
        self._subscriptions.append((topic_filter, receive))

    def publish(self, topic: str, message: MQTTData, retain: bool = False, qos: int = 0) -> None:
        """Send a message, see MessageBus.publish."""
        self.bus.publish(topic, message, retain=retain, qos=qos)

    def __repr__(self) -> str:
        return f"{type(self).__name__}(name={self.name!r}, platform_id={self.topics.platform_id!r})"
