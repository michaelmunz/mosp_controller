# Architecture

## Overview

The software consists of **nodes** that communicate only via **messages** on **topics**. A node
does not know which other nodes exist or where they run - it only knows the topics. The messages
are transported by a **message bus**, normally an MQTT broker running on the Raspberry Pi.

```mermaid
flowchart LR
    MC[Microcontroller]
    subgraph Pi[Raspberry Pi: mosp-controller]
        SB[serial_bridge]
        SA[safety]
        PL[platform]
        DR[drive]
        OD[obstacle_detector]
        OA[obstacle_avoidance]
    end
    BR[(MQTT broker)]
    subgraph PC
        GUI[mosp-gui]
        OWN[own nodes<br/>mosp-node ...]
    end
    MC <-- serial --> SB
    SB & SA & PL & DR & OD & OA <--> BR
    GUI & OWN <-- WLAN --> BR
```

All nodes of the controller share **one** MQTT connection. Which optional nodes run on the
Raspberry Pi is configured in `[NODES] run` of `cfg/config.ini`; any of them can be moved to a PC
and started there with `mosp-node <name> --id <platform id>`. The table of all nodes is in the
[node reference](../generated/nodes.md).

## Building blocks

Message
: A [pydantic](https://docs.pydantic.dev) model derived from
  {py:class}`~mosp_controller.mqtt.mqtt_data.MQTTData`, sent as JSON with its type as first field:
  `{"type": "MotorCommand", "timestamp": 1700000000000, "pwm": 50}`. Message classes register
  themselves when they are defined, so the receiver can create the right class from the `type`
  field. See the [message reference](../generated/messages.md).

Topic
: `mosp/<platform_id>/<kind>/<component>[/<detail>]` with the kinds `sensor` (measurements), `cmd`
  (requests), `state` (current states, retained) and `event` (derived information). All topics of
  a platform are attributes of {py:class}`~mosp_controller.topics.Topics`, e.g.
  `Topics("mosp01").ULTRASONIC` is `"mosp/mosp01/sensor/ultrasonic"`. See the
  [topic reference](../generated/topics.md).

Message bus
: The protocol {py:class}`~mosp_controller.core.bus.MessageBus` with two implementations:
  {py:class}`~mosp_controller.core.mqtt_bus.MqttBus` (via an MQTT broker, between processes and
  computers) and {py:class}`~mosp_controller.core.in_memory_bus.InMemoryBus` (within one process,
  for tests). Nodes work with either of them unchanged.

Node
: A subclass of {py:class}`~mosp_controller.core.node.Node` that does one job. It gets the bus and
  the topics of its platform in its constructor (dependency injection), subscribes in `start()` and
  publishes messages. See [Writing a node](writing_a_node.md).

## Data flow examples

Driving with the GUI:

```mermaid
sequenceDiagram
    participant GUI as mosp-gui
    participant SB as serial_bridge
    participant MC as Microcontroller
    GUI->>SB: cmd/motor/left MotorCommand(pwm=50)
    SB->>MC: frame 0x0200 PWM 50
    MC->>SB: frame 0x0635 (wheel speed)
    SB->>GUI: sensor/wheel_rpm/left RotationData
```

Blocking forward motion in front of an obstacle (mode "avoid obstacles"):

```mermaid
sequenceDiagram
    participant SB as serial_bridge
    participant OD as obstacle_detector
    participant OA as obstacle_avoidance
    SB->>OD: sensor/ultrasonic UltrasonicData(150 mm)
    OD->>OA: event/obstacle ObstacleData(150 mm)
    OA->>SB: state/forward_blocked blocked
    OA->>SB: cmd/motor/left, cmd/motor/right PWM 0
    Note over SB: MotorGuard drops forward commands, stop and backward pass
    SB->>OA: sensor/ultrasonic UltrasonicData(300 mm)
    OA->>SB: state/forward_blocked released (distance >= threshold + hysteresis)
```

## Design patterns used

| Pattern | Where |
|---|---|
| Publish/subscribe | message bus, MQTT |
| Dependency injection | nodes get bus and topics in their constructor |
| Strategy / test double | `MqttBus` and `InMemoryBus` implement the same protocol |
| Registry | message classes register themselves (`MQTTData`), `NODES` |
| Table-driven design | serial protocol tables in `protocol.py` |
| Filter chain | guards of the serial bridge (`guards.py`) |
| State machine | emergency stop in the `safety` node |
| Template method | `Node.start()` implemented by every node |
