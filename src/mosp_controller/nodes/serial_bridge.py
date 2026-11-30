"""Node that connects the microcontroller (serial interface) with the message bus."""

import threading
import typing

from ..core.bus import MessageBus
from ..core.node import Node
from ..mqtt.mqtt_data import ControlCommand, EmergencyStopCommand
from ..protocol import ACTUATORS, SENSORS, Actuator, Sensor
from ..topics import Topics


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

    Emergency stop: the bridge is the last software stage before the hardware, so it enforces
    emergency stops. When an active EmergencyStopCommand arrives, every actuator with a safe_command
    (the motors) is brought into its safe state, and further commands for it are ignored until the
    emergency stop is released. Who triggers an emergency stop (GUI, obstacle avoidance, ...) is
    not the business of the bridge.

    Subscribes:  topics of the ACTUATORS, cmd/platform/emergency_stop
    Publishes:   topics of the SENSORS
    """

    node_name = "serial_bridge"

    def __init__(
        self,
        bus: MessageBus,
        topics: Topics,
        serial: SerialPort,
        sensors: typing.Sequence[Sensor] = SENSORS,
        actuators: typing.Sequence[Actuator] = ACTUATORS,
        name: str | None = None,
    ):
        super().__init__(bus, topics, name)
        self.serial = serial
        self.sensors = {sensor.code: sensor for sensor in sensors}
        self.actuators = list(actuators)
        self.emergency_stop_active = False
        # serial frames arrive in the serial thread, commands in the MQTT thread
        self._lock = threading.Lock()

    def start(self) -> None:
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
        self.subscribe(self.topics.EMERGENCY_STOP, self.on_emergency_stop, EmergencyStopCommand)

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
        with self._lock:
            if self.emergency_stop_active and actuator.safe_command is not None:
                self.logger.warning(f"Emergency stop active, ignoring command for {actuator.name}")
                return
            self._write(actuator, command)

    def on_emergency_stop(self, command: EmergencyStopCommand) -> None:
        with self._lock:
            if command.active:
                self.logger.warning(f"Emergency stop ({command.reason})")
                for actuator in self.actuators:
                    if actuator.safe_command is not None:
                        # sent twice: a single lost frame must not leave a motor running
                        safe = actuator.safe_command()
                        self._write(actuator, safe)
                        self._write(actuator, safe)
            elif self.emergency_stop_active:
                self.logger.info(f"Emergency stop released ({command.reason})")
            self.emergency_stop_active = command.active

    def _write(self, actuator: Actuator, command: ControlCommand) -> None:
        frame = actuator.message_type.to_bytes(command, code=actuator.code)  # type: ignore[attr-defined]
        self.logger.debug(f"{actuator.name} -> serial: {command}")
        self.serial.encode_and_write(frame)
