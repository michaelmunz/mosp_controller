"""Node that blocks driving forward in front of obstacles."""

from .. import utils
from ..core.bus import MessageBus
from ..core.node import Node
from ..mqtt.mqtt_data import AutonomousModeCommand, ForwardBlockedState, ObstacleData, PlatformModeState, UltrasonicData
from ..topics import Topics
from .motors import stop_motors


class ObstacleAvoidance(Node):
    """Blocks driving forward while an obstacle is too close - only in the mode "avoid obstacles".

    - Blocked: when an obstacle closer than threshold_mm is reported.
    - Released: only when a measurement of the ultrasonic sensor shows that the way is clear again,
      i.e. a distance of at least threshold_mm + hysteresis_mm. The hysteresis prevents the block from
      switching on and off all the time at the threshold.
    - If no measurements arrive anymore (e.g. the sensor failed), the block stays: in case of doubt,
      driving forward stays blocked.

    Driving backwards and away from the obstacle is always possible. When blocking, the node stops
    both motors (PWM 0); the MotorGuard of the serial bridge then drops forward motor commands.

    Subscribes:
        state/mode (PlatformModeState): retained, published by the platform
        event/obstacle (ObstacleData): detected obstacles - block driving forward
        sensor/ultrasonic (UltrasonicData): distance measurements - release the block

    Publishes:
        state/forward_blocked (ForwardBlockedState): whether driving forward is blocked, retained
        cmd/motor/left, cmd/motor/right (MotorCommand): PWM 0 when blocking
    """

    node_name = "obstacle_avoidance"

    def __init__(self, bus: MessageBus, topics: Topics, threshold_mm: int = 200, hysteresis_mm: int = 50):
        """Create the node.

        Args:
            bus: message bus to communicate with other nodes
            topics: topics of the platform this node belongs to
            threshold_mm: obstacles closer than this block driving forward
            hysteresis_mm: driving forward is allowed again at a distance of threshold_mm + hysteresis_mm
        """
        super().__init__(bus, topics)
        self.threshold_mm = threshold_mm
        self.hysteresis_mm = hysteresis_mm
        self.enabled = False  # until the platform reports the mode "avoid obstacles"
        self.blocked = False

    @property
    def release_distance_mm(self) -> int:
        """Distance from which driving forward is allowed again."""
        return self.threshold_mm + self.hysteresis_mm

    def start(self) -> None:
        # the mode is retained: it is received immediately, also if this node starts later than the platform
        self.subscribe(self.topics.MODE, self.on_mode, PlatformModeState)
        self.subscribe(self.topics.OBSTACLE, self.on_obstacle, ObstacleData)
        self.subscribe(self.topics.ULTRASONIC, self.on_ultrasonic, UltrasonicData)
        self._publish_state(distance_mm=0)  # not blocked at start (overwrites an old retained state)

    def on_mode(self, state: PlatformModeState) -> None:
        enabled = state.mode == AutonomousModeCommand.AVOID_OBSTACLES_MODE
        if enabled != self.enabled:
            self.logger.info(f"Obstacle avoidance {'enabled' if enabled else 'disabled'}")
        self.enabled = enabled
        if not enabled and self.blocked:
            self._set_blocked(False, distance_mm=0)

    def on_obstacle(self, obstacle: ObstacleData) -> None:
        if self.enabled and not self.blocked and obstacle.distance_mm < self.threshold_mm:
            self.logger.info(f"Obstacle at {obstacle.distance_mm} mm, driving forward blocked")
            self._set_blocked(True, distance_mm=obstacle.distance_mm)

    def on_ultrasonic(self, measurement: UltrasonicData) -> None:
        if self.blocked and measurement.dist_mm >= self.release_distance_mm:
            self.logger.info(f"Way clear ({measurement.dist_mm} mm), driving forward allowed")
            self._set_blocked(False, distance_mm=0)

    def _set_blocked(self, blocked: bool, distance_mm: int) -> None:
        self.blocked = blocked
        self._publish_state(distance_mm)  # first the state: the guards of the bridge then drop forward commands
        if blocked:
            stop_motors(self)

    def _publish_state(self, distance_mm: int) -> None:
        state = ForwardBlockedState(
            timestamp=utils.get_current_timestamp(), blocked=self.blocked, distance_mm=distance_mm
        )
        self.publish(self.topics.FORWARD_BLOCKED, state, retain=True, qos=1)
