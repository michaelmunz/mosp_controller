# Developer guide

This guide is for everyone who develops the MOSP software or extends it - in a student project or
in the repository itself.

- [Architecture](architecture.md): nodes, message bus, topics and how they work together
- [Safety](safety.md): emergency stop, heartbeat watchdog
- [Writing a node](writing_a_node.md): the usual way to extend the MOSP
- [Adding a sensor or actuator](adding_a_sensor.md): extending the serial protocol
- [Testing](testing.md): unit tests without hardware, integration tests with a broker
- [Development](development.md): setup, tools, checks before committing, CI
- [Provisioning](provisioning.md): how the Raspberry Pi is set up, adding a setup step
- [Decisions](decisions.md): why things are as they are

The [reference](../generated/topics.md) (topics, messages, serial protocol, nodes, API) is generated
from the code.
