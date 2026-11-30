# Testing

```bash
uv run pytest                    # all tests; integration tests are skipped without broker
```

## Unit tests

Most tests use the {py:class}`~mosp_controller.core.in_memory_bus.InMemoryBus` instead of an MQTT
broker and fakes instead of the serial interface. They need neither hardware nor network and run
in about a second. The `InMemoryBus` behaves like the real bus as far as nodes can tell: messages
are serialized to JSON and back, wildcards and retained messages work - but delivery is immediate
and deterministic.

| File | Tests |
|---|---|
| `test_bus.py` | both buses, wildcards, retained messages, type checks, the `Node` base class |
| `test_nodes.py` | obstacle nodes, platform node, drive node |
| `test_safety.py` | emergency stop state machine, heartbeat watchdog (with a fake clock) |
| `test_serial_bridge.py` | protocol tables, reference frames for every sensor, emergency stop |
| `test_topics.py` | topic schema and declarations |
| `test_mqtt_data.py` | JSON round trip of every message type, invalid payloads |
| `test_gui_client.py` | the client of the GUI (without window) |

Guard tests make sure new code is covered: every message type needs an example in
`test_mqtt_data.py`, every sensor type an example frame in `test_serial_bridge.py`.

## Integration tests

`tests/integration` starts the controller as separate process (without serial interface) and tests
it together with the GUI client, the CLI and a node started with `mosp-node` via a real MQTT broker:
discovery, driving, the distributed obstacle → emergency stop chain, heartbeat loss, online state.

They need a running broker and are skipped otherwise:

```bash
docker run --rm -p 1883:1883 eclipse-mosquitto:2 mosquitto -c /mosquitto-no-auth.conf
MOSP_TEST_BROKER=localhost:1883 uv run pytest          # bash
$env:MOSP_TEST_BROKER="localhost:1883"; uv run pytest  # PowerShell
```

`check.bat` does this automatically, see [Development](development.md).
