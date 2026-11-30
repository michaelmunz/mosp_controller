"""Node that connects the microcontroller (serial interface) with the message bus."""

import threading
import typing

from ..core.bus import MessageBus
from ..core.node import Node
from ..mqtt.mqtt_data import ControlCommand, EmergencyStopState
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
    emergency stops. The safety node decides, the bridge follows its state on state/emergency_stop:
    when it becomes active, every actuator with a safe_command (the motors) is brought into its safe
    state, and further commands for it are ignored until the state is inactive again.
    At start, the bridge also brings these actuators into their safe state: after a crash of the
    Raspberry Pi, the microcontroller may still run the motors with the last PWM value.

    Subscribes:
        cmd/... (ControlCommand): the topic of every entry of protocol.ACTUATORS
        state/emergency_stop (EmergencyStopState): decided by the safety node

    Publishes:
        sensor/... (SensorData): the topic of every entry of protocol.SENSORS
    """

    node_name = "serial_bridge"

    def __init__(
        self,
        bus: MessageBus,
        topics: Topics,
        serial: SerialPort,
        sensors: typing.Sequence[Sensor] = SENSORS,
        actuators: typing.Sequence[Actuator] = ACTUATORS,
    ):
        super().__init__(bus, topics)
        self.serial = serial
        self.sensors = {sensor.code: sensor for sensor in sensors}
        self.actuators = list(actuators)
        self.emergency_stop_active = False
        # serial frames arrive in the serial thread, commands in the MQTT thread
        self._lock = threading.Lock()

    def start(self) -> None:
        with self._lock:
            self._write_safe_commands()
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
        self.subscribe(self.topics.EMERGENCY_STOP_STATE, self.on_emergency_stop, EmergencyStopState)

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

    def on_emergency_stop(self, state: EmergencyStopState) -> None:
        with self._lock:
            if state.active:
                self.logger.warning(f"Emergency stop ({state.reason})")
                self._write_safe_commands()
            elif self.emergency_stop_active:
                self.logger.info(f"Emergency stop released ({state.reason})")
            self.emergency_stop_active = state.active

    def _write_safe_commands(self) -> None:
        """Bring all actuators with a safe_command into their safe state (call with self._lock held)."""
        for actuator in self.actuators:
            if actuator.safe_command is not None:
                # sent twice: a single lost frame must not leave a motor running
                safe = actuator.safe_command()
                self._write(actuator, safe)
                self._write(actuator, safe)

    def _write(self, actuator: Actuator, command: ControlCommand) -> None:
        frame = actuator.message_type.to_bytes(command, code=actuator.code)  # type: ignore[attr-defined]
        self.logger.debug(f"{actuator.name} -> serial: {command}")
        self.serial.encode_and_write(frame)
