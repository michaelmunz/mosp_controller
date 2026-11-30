"""Node that turns distance measurements into obstacle events."""

from ..core.bus import MessageBus
from ..core.node import Node
from ..mqtt.mqtt_data import ObstacleData, UltrasonicData
from ..topics import Topics


class ObstacleDetector(Node):
    """Reports an obstacle for every ultrasonic measurement closer than a threshold.

    Subscribes:
        sensor/ultrasonic (UltrasonicData): distance measurements

    Publishes:
        event/obstacle (ObstacleData): measurements closer than the threshold
    """

    node_name = "obstacle_detector"

    def __init__(self, bus: MessageBus, topics: Topics, threshold_mm: int = 400):
        """Create the node.

        Args:
            bus: message bus to communicate with other nodes
            topics: topics of the platform this node belongs to
            threshold_mm: measurements closer than this are reported as obstacle
        """
        super().__init__(bus, topics)
        self.threshold_mm = threshold_mm

    def start(self) -> None:
        self.subscribe(self.topics.ULTRASONIC, self.on_ultrasonic, UltrasonicData)

    def on_ultrasonic(self, data: UltrasonicData) -> None:
        if data.dist_mm < self.threshold_mm:
            self.logger.debug(f"Obstacle detected by ultrasonic sensor at {data.dist_mm} mm")
            self.publish(self.topics.OBSTACLE, ObstacleData(distance_mm=data.dist_mm, sources=["ultrasonic"]))
