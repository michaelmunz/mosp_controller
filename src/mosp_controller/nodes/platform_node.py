"""Node that manages the state of the platform: its mode and the sensor frequency."""

from .. import utils
from ..core.bus import MessageBus
from ..core.node import Node
from ..mqtt.mqtt_data import AutonomousModeCommand, PlatformFrequencyCommand, PlatformModeState
from ..topics import Topics

SUPPORTED_MODES = (AutonomousModeCommand.MANUAL_MODE, AutonomousModeCommand.AVOID_OBSTACLES_MODE)


class PlatformNode(Node):
    """Manages the mode of the platform and sets the sensor frequency of the microcontroller.

    The mode is published retained on state/mode. Nodes depending on it (e.g. obstacle avoidance)
    and the GUI subscribe to it - the platform does not need to know them.

    Subscribes:
        cmd/platform/mode (AutonomousModeCommand): requests to change the mode

    Publishes:
        state/mode (PlatformModeState): current mode, retained
        cmd/platform/frequency (PlatformFrequencyCommand): sensor frequency, retained, once at start
    """

    node_name = "platform"

    def __init__(self, bus: MessageBus, topics: Topics, frequency_hz: int = 120, name: str | None = None):
        """
        Args:
            bus: message bus to communicate with other nodes
            topics: topics of the platform this node belongs to
            frequency_hz: frequency of the sensor data sent by the microcontroller
            name: name of this node instance, default: node_name of the class
        """
        super().__init__(bus, topics, name)
        self.frequency_hz = frequency_hz
        self.mode = AutonomousModeCommand.MANUAL_MODE

    def start(self) -> None:
        self.subscribe(self.topics.PLATFORM_MODE, self.on_mode_command)
        self.publish_mode()
        # The microcontroller sends sensor data only after the frequency was set. Retained: the
        # serial bridge receives it also if it (re)connects later.
        frequency = PlatformFrequencyCommand(timestamp=utils.get_current_timestamp(), frequency=self.frequency_hz)
        self.publish(self.topics.PLATFORM_FREQUENCY, frequency)

    def on_mode_command(self, command: AutonomousModeCommand) -> None:
        if command.mode == AutonomousModeCommand.FULL_AUTONOMOUS_MODE:
            self.logger.warning("Full autonomous mode is not supported yet, mode not changed")
        elif command.mode not in SUPPORTED_MODES:
            self.logger.warning(f"Invalid mode {command.mode}, mode not changed")
        else:
            self.mode = command.mode
            self.logger.info(f"Mode set to {self.mode}")
        # always publish the (possibly unchanged) mode, so the sender of the command sees the result
        self.publish_mode()

    def publish_mode(self) -> None:
        state = PlatformModeState(timestamp=utils.get_current_timestamp(), mode=self.mode)
        self.publish(self.topics.MODE, state)
