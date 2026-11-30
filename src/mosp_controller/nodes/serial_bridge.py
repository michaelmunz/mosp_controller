"""Node that connects the microcontroller (serial interface) with the message bus."""

import typing

from ..core.bus import MessageBus
from ..core.node import Node
from ..mqtt.mqtt_data import ControlCommand
from ..protocol import ACTUATORS, SENSORS, Actuator, Sensor
from ..topics import Topics
from .guards import CommandGuard


class SerialPort(typing.Protocol):
    """What the bridge needs from the serial interface (implemented by SerialInterface)."""

    def register_client(self, client: typing.Any, code: int) -> None:
        """Call client.on_serial_data(frame) for every received frame with this code."""
        ...

    def encode_and_write(self, data: bytes) -> None:
        """Add checksum, COBS-encode and send a frame."""
        ...


class SerialBridge(Node):
    """Translates between the serial protocol of the microcontroller and messages on the bus.

    The bridge only translates, as defined by the tables in protocol.py:

    - frames of the SENSORS are decoded and published on their topic
    - commands for the ACTUATORS are encoded and sent to the microcontroller

    Guards: before a command is written, the bridge asks all its guards (see guards.py). If one of
    them does not allow the command, it is dropped - e.g. the MotorGuard drops motor commands during
    an emergency stop. The bridge itself knows nothing about emergency stops or obstacles.

    Subscribes:
        cmd/... (ControlCommand): the topic of every entry of protocol.ACTUATORS

    Publishes:
        sensor/... (SensorData): the topic of every entry of protocol.SENSORS
    """

    node_name = "serial_bridge"

    def __init__(
        self,
        bus: MessageBus,
        topics: Topics,
        serial: SerialPort,
        guards: typing.Sequence[CommandGuard] = (),
        sensors: typing.Sequence[Sensor] = SENSORS,
        actuators: typing.Sequence[Actuator] = ACTUATORS,
    ):
        """
        Args:
            bus: message bus to communicate with other nodes
            topics: topics of the platform this node belongs to
            serial: serial interface to the microcontroller
            guards: filters that decide which commands are written, e.g. [MotorGuard()]
            sensors: table of the sensors, default: protocol.SENSORS
            actuators: table of the actuators, default: protocol.ACTUATORS
        """
        super().__init__(bus, topics)
        self.serial = serial
        self.guards = list(guards)
        self.sensors = {sensor.code: sensor for sensor in sensors}
        self.actuators = list(actuators)

    def start(self) -> None:
        for guard in self.guards:
            guard.start(self)
        for code in self.sensors:
            self.serial.register_client(self, code)
        for actuator in self.actuators:
            # "actuator=actuator": every lambda keeps its own actuator. Without it, all lambdas would
            # use the variable of the loop and thus the last actuator (late binding in Python).
            self.subscribe(
                getattr(self.topics, actuator.topic),
                lambda command, actuator=actuator: self.on_command(actuator, command),
                actuator.message_type,
            )

    # --- microcontroller -> bus ---------------------------------------------------------------------

    def get_client_id(self) -> str:
        """Name used by the serial interface for logging."""
        return self.name

    def on_serial_data(self, frame: bytes) -> bool:
        """Called by the serial interface (serial thread) for every frame of a registered code."""
        code = int.from_bytes(frame[0:2], "little", signed=False)
        sensor = self.sensors.get(code)
        if sensor is None:
            return False
        message = sensor.message_type.from_bytes(frame)  # type: ignore[attr-defined]
        self.publish(getattr(self.topics, sensor.topic), message)
        return True

    # --- bus -> microcontroller -----------------------------------------------------------------------

    def on_command(self, actuator: Actuator, command: ControlCommand) -> None:
        for guard in self.guards:
            if not guard.allows(actuator, command):
                self.logger.warning(f"{type(guard).__name__} drops command for {actuator.name}: {command}")
                return
        frame = actuator.message_type.to_bytes(command, code=actuator.code)  # type: ignore[attr-defined]
        self.logger.debug(f"{actuator.name} -> serial: {command}")
        self.serial.encode_and_write(frame)
