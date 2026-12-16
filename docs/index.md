# MOSP - Mobile Sensorplattform

The MOSP is a small mobile platform of the Technische Hochschule Ulm: a differential drive with two
wheels and a caster, sensors (ultrasonic, IMU, ...) and a microcontroller, controlled by a
Raspberry Pi. This documentation describes the software on the Raspberry Pi and the remote
control (GUI) on the PC.

The software is used in student projects - as the software the MOSP drives with, and as an example
of a distributed system built with MQTT, design patterns and software engineering techniques.

- **Studierende, die mit der MOSP arbeiten**, beginnen mit der [Einführung](einfuehrung/index.md) (Deutsch).
- **Developers** find the architecture and how-to guides in the [developer guide](guide/index.md).
- The **reference** is generated from the code: MQTT topics, messages, serial protocol and API.

```{toctree}
:caption: Einführung (Deutsch)
:maxdepth: 2

einfuehrung/index
einfuehrung/installation
einfuehrung/raspberry_pi
einfuehrung/erste_fahrt
einfuehrung/sicherheit
einfuehrung/naechste_schritte
```

```{toctree}
:caption: Developer guide
:maxdepth: 2

guide/index
guide/architecture
guide/safety
guide/writing_a_node
guide/adding_a_sensor
guide/writing_a_guard
guide/testing
guide/development
guide/provisioning
guide/decisions
```

```{toctree}
:caption: Reference
:maxdepth: 1

generated/topics
generated/messages
generated/protocol
generated/nodes
generated/api/index
```
