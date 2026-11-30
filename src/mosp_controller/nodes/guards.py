"""Guards: filters in the serial bridge that decide which commands reach the microcontroller.

The serial bridge asks all its guards before it writes a command. If one guard does not allow the
command, it is dropped. A guard only filters - it never sends commands itself. Stopping a motor that
is running is the job of the node that decides it (e.g. the safety node sends PWM 0).

Guards are configured by states of the system, e.g. state/emergency_stop: they subscribe to them
via the bridge in start().

    bridge = SerialBridge(bus, topics, serial, guards=[MotorGuard()])
"""

import typing

from ..mqtt.mqtt_data import ControlCommand, EmergencyStopState, ForwardBlockedState, MotorCommand
from ..protocol import Actuator

if typing.TYPE_CHECKING:
    from .serial_bridge import SerialBridge


class CommandGuard:
    """Base class of all guards, see module documentation."""

    def start(self, bridge: "SerialBridge") -> None:
        """Subscribe to the states that configure the guard, e.g. with
        ``bridge.subscribe(bridge.topics.EMERGENCY_STOP_STATE, self.on_state, EmergencyStopState)``.
        Does nothing by default.
        """

    def allows(self, actuator: Actuator, command: ControlCommand) -> bool:
        """True if the command may be written to the actuator, False to drop it."""
        raise NotImplementedError


class MotorGuard(CommandGuard):
    """Drops motor commands that are not allowed in the current state of the platform.

    - Emergency stop active: only stopping (PWM 0) is allowed.
    - Driving forward blocked by an obstacle: only stopping and driving backwards (PWM <= 0) are allowed.

    Other commands than MotorCommand are always allowed.

    Subscribes:
        state/emergency_stop (EmergencyStopState): decided by the safety node
        state/forward_blocked (ForwardBlockedState): decided by the obstacle avoidance
    """

    def __init__(self) -> None:
        self.emergency_stop_active = False
        self.forward_blocked = False

    def start(self, bridge: "SerialBridge") -> None:
        bridge.subscribe(bridge.topics.EMERGENCY_STOP_STATE, self.on_emergency_stop, EmergencyStopState)
        bridge.subscribe(bridge.topics.FORWARD_BLOCKED, self.on_forward_blocked, ForwardBlockedState)

    def on_emergency_stop(self, state: EmergencyStopState) -> None:
        self.emergency_stop_active = state.active

    def on_forward_blocked(self, state: ForwardBlockedState) -> None:
        self.forward_blocked = state.blocked

    def allows(self, actuator: Actuator, command: ControlCommand) -> bool:
        if not isinstance(command, MotorCommand):
            return True
        if self.emergency_stop_active:
            return command.pwm == 0
        if self.forward_blocked:
            return command.pwm <= 0
        return True
