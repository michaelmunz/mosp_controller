# Safety

The `safety` node ({py:class}`~mosp_controller.nodes.safety.SafetyNode`) is the only place that
decides whether the platform may drive. It is a state machine with two states, published retained
on `state/emergency_stop`:

```mermaid
stateDiagram-v2
    [*] --> RUNNING
    RUNNING --> STOPPED: emergency stop request<br/>(GUI button, obstacle avoidance, CLI "s")
    RUNNING --> STOPPED: heartbeat of an operator<br/>missing for 1 s
    STOPPED --> RUNNING: release by an operator<br/>(GUI button, CLI "f")
```

Latching
: Once stopped, the platform stays stopped until an operator releases it - also if the cause
  (e.g. the obstacle) is gone. Repeated requests (obstacle avoidance sends one for every
  measurement) lead to one transition only.

Heartbeat (dead man's switch)
: The GUI and the CLI send a heartbeat every 200 ms on `cmd/platform/heartbeat` while they control a
  platform. If the heartbeats of an operator stop (WLAN lost, GUI crashed), the platform is stopped.
  Closing the GUI or switching to another platform signs off (`active=False`), then no stop is
  triggered. The last will of MQTT alone would be too slow: the broker notices a lost WLAN only
  after 1.5 x keepalive, i.e. up to 90 s.

Enforcement
: The `serial_bridge` follows `state/emergency_stop`: it sets all actuators with a `safe_command`
  (the motors) to their safe state (PWM 0) and ignores their commands while stopped. At start it
  also sets the motors to 0, in case the microcontroller still runs them after a crash of the
  Raspberry Pi. Deciding (safety) and enforcing (bridge) are separated on purpose.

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
