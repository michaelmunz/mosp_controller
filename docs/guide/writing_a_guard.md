# Writing a guard

A guard is a filter in the serial bridge. Before the bridge writes a command to the microcontroller,
it asks all its guards. If one of them does not allow the command, it is dropped (and logged as a
warning).

```{mermaid}
flowchart LR
    N[nodes, GUI] -- cmd/... --> SB[serial_bridge]
    SB --> G1{MotorGuard}
    G1 -- allowed --> G2{other guard}
    G2 -- allowed --> MC[microcontroller]
    G1 -- dropped --> X[ ]
    G2 -- dropped --> X
    style X fill:none,stroke:none
```

Rules for guards:

- A guard **only filters**. It never sends commands. If something must be stopped, the node that
  decides it sends the stop (e.g. the safety node sends PWM 0) - after publishing its state, so the
  guard already drops other commands when the stop arrives.
- A guard is configured by **states** of the system (`state/...`), not by requests. The
  `MotorGuard`, for example, follows `state/emergency_stop` of the safety node, not the button
  requests on `cmd/platform/emergency_stop`.
- A guard must let the **safe command** pass (e.g. PWM 0), otherwise nothing could stop the motors.

## Example: limit the speed

A guard that allows at most half of the maximum PWM while the platform is in a "slow" state:

```python
from mosp_controller.mqtt.mqtt_data import ControlCommand, MotorCommand, SlowModeState
from mosp_controller.nodes.guards import CommandGuard
from mosp_controller.protocol import Actuator


class SpeedLimitGuard(CommandGuard):
    """Drops motor commands faster than half speed while the slow mode is active."""

    def __init__(self):
        self.slow = False

    def start(self, bridge):
        # subscribe via the bridge: the guard gets the state on the bus of the bridge
        bridge.subscribe(bridge.topics.SLOW_MODE, self.on_slow_mode, SlowModeState)

    def on_slow_mode(self, state: SlowModeState) -> None:
        self.slow = state.active

    def allows(self, actuator: Actuator, command: ControlCommand) -> bool:
        if not isinstance(command, MotorCommand) or not self.slow:
            return True
        return abs(command.pwm) <= MotorCommand.MAX_PWM // 2
```

(`SlowModeState` and `SLOW_MODE` do not exist - they would be added as described in
[Adding a sensor](adding_a_sensor.md) and the topic table.)

The guard is added where the bridge is created, in `main.py`:

```python
SerialBridge(bus, topics, serial, guards=[MotorGuard(), SpeedLimitGuard()])
```

A guard is not bound to the bridge: `start(node)` accepts any node. The drive node, for example,
uses its own `MotorGuard` to know which motor commands really reach the motors (for its stall check).

## Testing a guard

Test it with the `InMemoryBus` and the `FakeSerial` of `tests/test_serial_bridge.py`: publish the
state, publish commands, and check which frames were written. See `tests/test_guards.py`.
