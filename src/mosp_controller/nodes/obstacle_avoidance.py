"""Node that stops the platform in front of obstacles."""

from .. import utils
from ..core.bus import MessageBus
from ..core.node import Node
from ..mqtt.mqtt_data import AutonomousModeCommand, EmergencyStopCommand, ObstacleData, PlatformModeState
from ..topics import Topics


class ObstacleAvoidance(Node):
    """Triggers an emergency stop for obstacles closer than a threshold - only in the mode
    "avoid obstacles" of the platform.

    Subscribes:
        state/mode (PlatformModeState): retained, published by the platform
        event/obstacle (ObstacleData): detected obstacles

    Publishes:
        cmd/platform/emergency_stop (EmergencyStopCommand): request to stop the platform
    """

    node_name = "obstacle_avoidance"

    def __init__(self, bus: MessageBus, topics: Topics, threshold_mm: int = 200, name: str | None = None):
        """
        Args:
            bus: message bus to communicate with other nodes
            topics: topics of the platform this node belongs to
            threshold_mm: obstacles closer than this trigger an emergency stop
            name: name of this node instance, default: node_name of the class
        """
        super().__init__(bus, topics, name)
        self.threshold_mm = threshold_mm
        self.enabled = False  # until the platform reports the mode "avoid obstacles"

    def start(self) -> None:
        # the mode is retained: it is received immediately, also if this node starts later than the platform
        self.subscribe(self.topics.MODE, self.on_mode)
        self.subscribe(self.topics.OBSTACLE, self.on_obstacle)

    def on_mode(self, state: PlatformModeState) -> None:
        enabled = state.mode == AutonomousModeCommand.AVOID_OBSTACLES_MODE
        if enabled != self.enabled:
            self.logger.info(f"Obstacle avoidance {'enabled' if enabled else 'disabled'}")
        self.enabled = enabled

    def on_obstacle(self, obstacle: ObstacleData) -> None:
        if not self.enabled or obstacle.distance_mm >= self.threshold_mm:
            return
        self.logger.info(
            f"Obstacle at {obstacle.distance_mm} mm ({', '.join(obstacle.sources)}), stopping the platform"
        )
        stop = EmergencyStopCommand(timestamp=utils.get_current_timestamp(), reason="obstacle")
        self.publish(self.topics.EMERGENCY_STOP, stop)
