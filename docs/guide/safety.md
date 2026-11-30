# Safety

The `safety` node ({py:class}`~mosp_controller.nodes.safety.SafetyNode`) is the only place that
decides whether the platform may drive. It is a state machine with two states, published retained
on `state/emergency_stop`:

```mermaid
stateDiagram-v2
    [*] --> RUNNING
    RUNNING --> STOPPED: emergency stop request<br/>(GUI button, CLI "s")
    RUNNING --> STOPPED: heartbeat of an operator<br/>missing for 1 s
    STOPPED --> RUNNING: release by an operator<br/>(GUI button, CLI "f")
```

Latching
: Once stopped, the platform stays stopped until an operator releases it - also if the cause is
  gone. Repeated requests lead to one transition only.

Heartbeat (dead man's switch)
: The GUI and the CLI send a heartbeat every 200 ms on `cmd/platform/heartbeat` while they control a
  platform. If the heartbeats of an operator stop (WLAN lost, GUI crashed), the platform is stopped.
  Closing the GUI or switching to another platform signs off (`active=False`), then no stop is
  triggered. The last will of MQTT alone would be too slow: the broker notices a lost WLAN only
  after 1.5 x keepalive, i.e. up to 90 s.

Stopping and guards
: The node that decides a stop also sends it: when the safety node changes to "stopped", it first
  publishes `state/emergency_stop` and then PWM 0 to both motors (twice, in case a frame gets lost
  on the serial line). Commands that would start the motors again - e.g. the joystick of the GUI -
  are dropped by the `MotorGuard` in the `serial_bridge`: while the emergency stop is active, it
  lets only PWM 0 pass. Guards only filter, they never send commands themselves (see
  [Writing a guard](writing_a_guard.md)).

Motors off at start
: At start, the safety node sends PWM 0 to both motors as retained message. The broker delivers it
  to the `serial_bridge` whenever it (re)starts - in case the microcontroller still runs the motors
  after a crash of the Raspberry Pi.

Obstacles
: In the mode "avoid obstacles", the `obstacle_avoidance` node does not trigger an emergency stop -
  that would also prevent backing away from the obstacle. It blocks only driving forward:
  `state/forward_blocked` becomes active when an obstacle is closer than the threshold (200 mm), and
  the node stops both motors (PWM 0). Afterwards the `MotorGuard` drops forward motor commands
  (positive PWM); stopping and driving backwards pass. The block is released only when an
  ultrasonic measurement shows at least
  threshold + hysteresis (250 mm); if no measurements arrive (sensor failed), it stays blocked.

Online state
: The controller publishes `state/online` (retained, with "offline" as MQTT last will), so the GUI
  marks switched off platforms as offline.

```{warning}
The microcontroller should stop the motors itself if it receives no command for some time. That is
the only protection if the Raspberry Pi crashes while driving - it is not implemented in the
firmware yet.
```

## Testing the safety node

The node takes its time source as parameter (`clock`), so the tests check the heartbeat timeout
with a fake clock, without waiting - see `tests/test_safety.py`. The integration tests check the
whole chain with a real broker: heartbeat lost → safety stops → bridge writes PWM 0 and locks the
motors → release → motors work again.
