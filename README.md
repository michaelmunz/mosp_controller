# MOSP Controller

The controler software for the Mobile Sensor Platform (MOSP) 

Author: Michael Munz (michael.munz@thu.de)

This software uses MQTT for loosely coupled communication between software components.

Sensor data is received via the serial port from the microcontroller and converted into MQTT topics.

Commands are received via MQTT and sent to the microcontroller via serial communication.

The conversion between serial and MQTT data is performed in data classes using pydantic.

## Setup

The project uses [uv](https://docs.astral.sh/uv/) for Python and dependency management.
Dependencies are declared in `pyproject.toml`, exact versions are pinned in `uv.lock`.

Install uv (once):

```bash
# Linux / Raspberry Pi
curl -LsSf https://astral.sh/uv/install.sh | sh
# Windows (PowerShell)
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

Create the virtual environment `.venv` and install the dependencies:

```bash
uv sync                       # PC: runtime + GUI + test dependencies
```

After changing dependencies (`uv add`, `uv remove`, `uv lock --upgrade`) run
`export_requirements.bat` and commit `requirements-pi.txt` together with `pyproject.toml` and `uv.lock`.

### Raspberry Pi

The Pi Zero W (armv6) uses pip instead of uv, because the required prebuilt wheels
(e.g. `pydantic-core`) are only available on [piwheels.org](https://www.piwheels.org).
uv is not needed on the Pi.

```bash
sudo apt install git python3-venv
mkdir -p ~/mosp && cd ~/mosp
git clone <repository-url> mosp_controller
cd mosp_controller
./setup_local.sh                                  # asks for the id of this MOSP (e.g. mosp01),
                                                  # creates .venv, installs requirements-pi.txt and the package

# optional: start automatically at boot
sudo cp mosp.service /etc/systemd/system/
sudo systemctl enable --now mosp
```

Update later with `git pull && ./setup_local.sh` (the stored id is offered as default).

The id of the MOSP is stored in `src/mosp_controller/cfg/config_local.ini` (ignored by git), which
overrides `config.ini`. Every MOSP needs its own id, so that several platforms can share one MQTT broker.

## MQTT topics

All topics follow the schema `mosp/<platform_id>/<kind>/<component>[/<detail>]`, defined in
`src/mosp_controller/topics.py`:

| Kind | Meaning | Examples |
|---|---|---|
| `sensor` | measurement from the hardware | `mosp/mosp01/sensor/imu`, `mosp/mosp01/sensor/wheel_rpm/left` |
| `cmd` | request to a component | `mosp/mosp01/cmd/motor/left`, `mosp/mosp01/cmd/platform/emergency_stop` |
| `state` | current state (retained) | `mosp/mosp01/state/configuration`, `mosp/mosp01/state/mode`, `mosp/mosp01/state/emergency_stop`, `mosp/mosp01/state/online` |
| `event` | derived information | `mosp/mosp01/event/obstacle` |

Messages are JSON objects with the message type as first field, e.g.
`{"type": "MotorCommand", "timestamp": 1700000000000, "pwm": 50}`.

Every topic is declared once in the class `Topics`, together with the type of its messages, a
description and whether it is retained:

```python
class Topics:
    IMU = TopicSpec(SENSOR, "imu", IMUData, "Acceleration of the platform (3 axes, raw values)")
    MODE = TopicSpec(STATE, "mode", PlatformModeState, "Current mode of the platform", retained=True)


Topics.IMU  # the declaration: message type, description, retained
topics = Topics("mosp01")
topics.IMU  # the topic of this platform: "mosp/mosp01/sensor/imu"
```

The message bus checks that only messages of the declared type are published on a topic and retains
them as declared; a node subscribes without naming the type again.

## Run

The project is installed as package `mosp_controller` into `.venv`, which provides these commands:

```bash
uv run mosp-gui                                # remote GUI (on the PC)
uv run mosp-remote-cli                         # remote command line (on the PC)
uv run mosp-controller --loglevel DEBUG        # controller (normally on the Raspberry Pi)
uv run mosp-node <node> --id <platform id>        # single nodes, e.g. on the PC (see "Nodes")
uv run pytest                                  # tests
```

All commands accept `--config <file>`. The default configuration files are
`src/mosp_controller/cfg/config.ini` (controller) and `src/mosp_controller/cfg/config_remote.ini` (GUI / CLI).

Before using the GUI or CLI for the first time, create your local remote configuration:
copy `src/mosp_controller/cfg/config_remote_example.ini` to `config_remote.ini` in the same directory
and set the IP address of the MQTT broker, i.e. of the Raspberry Pi (`host`).
`config_remote.ini` is ignored by git.

The remote configuration contains only the MQTT connection. Every MOSP publishes its own
configuration (id, max PWM, sensors, ...) retained on `mosp/<platform_id>/state/configuration`.
The GUI always shows the MOSPs found on the broker in a selection list; commands are only sent
after a MOSP was selected. The CLI lists them as well, or takes the id directly: `mosp-remote-cli --id mosp01`.

On the Raspberry Pi the controller is started by the systemd service `mosp.service` via `run.sh`,
or manually with `.venv/bin/mosp-controller`.

## Nodes

A node is a building block that does one job, e.g. detecting obstacles. It communicates only via
messages on MQTT topics and does not know where the other nodes run. Therefore every node can run
on the Raspberry Pi or on a PC:

```
 Raspberry Pi                                                PC
┌─────────────────────────────────────────┐  MQTT  ┌──────────────────────────────────┐
│ mosp-controller (one MQTT connection)   │◄──────►│ mosp-gui                         │
│   serial_bridge  ◄─► microcontroller    │        │ mosp-node obstacle_avoidance ... │
│   platform, drive                       │        │   (nodes moved to the PC)        │
│   nodes from [NODES] run                │        └──────────────────────────────────┘
└─────────────────────────────────────────┘
```

| Node | Subscribes | Publishes |
|---|---|---|
| `safety` | `cmd/platform/emergency_stop`, `cmd/platform/heartbeat` | `state/emergency_stop` - decides whether the platform may drive, see [Safety](#safety) |
| `serial_bridge` | `cmd/motor/*`, `cmd/platform/frequency`, `state/emergency_stop` | `sensor/*` - translates between the serial protocol and messages, enforces emergency stops |
| `platform` | `cmd/platform/mode` | `state/mode`, sensor frequency at start |
| `drive` | `cmd/platform/drive` | `cmd/motor/left`, `cmd/motor/right` |
| `obstacle_detector` | `sensor/ultrasonic` | `event/obstacle` (distance < 400 mm) |
| `obstacle_avoidance` | `state/mode`, `event/obstacle` | `cmd/platform/emergency_stop` (in mode "avoid obstacles", distance < 200 mm) |

`safety`, `serial_bridge`, `platform` and `drive` always run in the controller on the Raspberry Pi.
In addition, the controller starts the nodes listed in `[NODES] run` of `cfg/config.ini`. To run a node on the PC
instead, remove it from the list on the Raspberry Pi (in `cfg/config_local.ini`, so the change stays
local) and start it on the PC:

```bash
uv run mosp-node obstacle_avoidance --id mosp01      # broker from cfg/config_remote.ini
```

### Adding a sensor or actuator

The serial protocol to the microcontroller is defined by two tables in `src/mosp_controller/protocol.py`.
The `serial_bridge` node works through them, there is no code per sensor:

```python
# fmt: off
SENSORS = [
    #      name               code    topic
    Sensor("imu",             0x00B4, Topics.IMU),
    Sensor("ultrasonic",      0x0601, Topics.ULTRASONIC),
    ...
]
# fmt: on
```

A new sensor needs a message class with `from_bytes()` (in `mqtt/mqtt_data.py`), a topic declaration
with this message type (in `Topics`, `topics.py`) and one line in `SENSORS` - the code must match the
firmware. Actuators work the same way with
`to_bytes()` and `ACTUATORS`; an actuator with a `safe_command` (the motors) is stopped and locked by
an emergency stop.

### Writing a node

```python
from mosp_controller.core import Node
from mosp_controller.mqtt.mqtt_data import ObstacleData, UltrasonicData


class ObstacleDetector(Node):
    node_name = "obstacle_detector"

    def start(self) -> None:
        # call on_ultrasonic for every message on the ultrasonic topic - its type
        # (UltrasonicData) is declared in Topics, so it does not need to be repeated here
        self.subscribe(self.topics.ULTRASONIC, self.on_ultrasonic)

    def on_ultrasonic(self, data: UltrasonicData) -> None:
        if data.dist_mm < 400:
            self.publish(self.topics.OBSTACLE, ObstacleData(distance_mm=data.dist_mm, sources=["ultrasonic"]))
```

A node gets everything it needs in its constructor: the message bus and the topics of its MOSP
(dependency injection). It never connects to the broker itself. This is why it can be tested with
an `InMemoryBus` - without broker and hardware, see `tests/test_nodes.py`:

```python
bus, topics = InMemoryBus(), Topics("test")
ObstacleDetector(bus, topics).start()
bus.publish(topics.ULTRASONIC, UltrasonicData(timestamp=1, code=0x601, tof_us=1160, dist_mm=200))
assert bus.messages(topics.OBSTACLE) == [ObstacleData(distance_mm=200, sources=["ultrasonic"])]
```

New nodes are added to `NODES` in `src/mosp_controller/nodes/__init__.py`, then they can be started
with `mosp-node` and listed in `[NODES] run`.

## Safety

The `safety` node is the only place that decides whether the platform may drive. It is a state
machine with two states, published retained on `state/emergency_stop`:

```
          emergency stop request (GUI button, obstacle avoidance, CLI "s")
          heartbeat of an operator missing for 1 s
 RUNNING ──────────────────────────────────────────────────────────────► STOPPED
         ◄──────────────────────────────────────────────────────────────
          release by an operator (GUI button, CLI "f")
```

- **Latching:** once stopped, the platform stays stopped until an operator releases it - also if
  the cause (e.g. the obstacle) is gone.
- **Heartbeat (dead man's switch):** the GUI and the CLI send a heartbeat every 200 ms on
  `cmd/platform/heartbeat` while they control a MOSP. If the heartbeats stop (WLAN lost, GUI crashed),
  the platform is stopped. Closing the GUI or switching to another MOSP signs off, then no stop is
  triggered. (The last will of MQTT alone would be too slow: the broker notices a lost WLAN only after
  1.5 x keepalive, i.e. up to 90 s.)
- **Enforcement:** the `serial_bridge` follows `state/emergency_stop`: it sets the motors to PWM 0 and
  ignores motor commands while stopped. At start it also sets the motors to 0, in case the
  microcontroller still runs them after a crash of the Raspberry Pi.
- **Online state:** the controller publishes `state/online` (retained, with "offline" as MQTT last will),
  so the GUI marks switched off MOSPs as offline.
- The emergency stop button of the GUI is available in every mode.

Note: the microcontroller itself should also stop the motors if it receives no command for some time -
that is the only protection if the Raspberry Pi crashes while driving.

## Project structure

```
src/mosp_controller/     Python package
  main.py                controller entry point (mosp-controller)
  core/                  node architecture: MessageBus (MqttBus, InMemoryBus) and Node base class
  nodes/                 the nodes; runner.py: mosp-node
  mqtt/                  message classes (MQTTData and subclasses)
  serial_interface/      serial interface (COBS, checksum) to the microcontroller
  protocol.py            codes of sensors and actuators in the serial protocol (tables)
  remote/                GUI (mosp-gui) and command line (mosp-remote-cli) for the PC
  cfg/                   configuration files
  topics.py              MQTT topic schema
tests/                   unit tests (pytest)
  integration/           end-to-end tests with a real MQTT broker
.github/workflows/       continuous integration (GitHub Actions)
```

To add a dependency use `uv add <package>` (or `uv add --group gui <package>` for GUI-only packages).

## Tests and continuous integration

```bash
uv run pytest                   # all tests; integration tests are skipped without broker
uv run ruff check               # lint
uv run ruff format              # format the code (checked by CI)
```

### Before committing and pushing

Install the pre-commit hooks once per clone. They run ruff (lint + format) and a few file checks
automatically on every `git commit`; a commit with errors is stopped, formatting is fixed directly
(check the changes and run `git add` + `git commit` again):

```bash
uv run pre-commit install
uv run pre-commit run --all-files    # run the hooks manually on all files
```

Before pushing, run all checks of the CI locally:

```bash
check.bat                            # Windows; integration tests with a temporary broker (needs Docker)
check.bat --quick                    # without integration tests
uv run python scripts/check.py       # Linux / Raspberry Pi
```

The integration tests in `tests/integration` start the controller as separate process and test it
together with the GUI client and the CLI via a real MQTT broker. To run them locally, start a broker
and tell the tests where it is:

```bash
docker run --rm -p 1883:1883 eclipse-mosquitto:2 mosquitto -c /mosquitto-no-auth.conf
MOSP_TEST_BROKER=localhost:1883 uv run pytest          # bash
$env:MOSP_TEST_BROKER="localhost:1883"; uv run pytest  # PowerShell
```

(In Git Bash, prefix the docker command with `MSYS_NO_PATHCONV=1`, otherwise the path of the config file is converted.)

On every push and pull request, GitHub Actions (`.github/workflows/ci.yml`) runs:

- **lint**: ruff check and ruff format, `uv.lock` matches `pyproject.toml`, `requirements-pi.txt` is up to date
- **test**: unit and integration tests on Linux with Python 3.11 and 3.13 (Raspberry Pi OS Bookworm and Trixie)
  against a Mosquitto broker
- **test-windows**: unit tests on Windows
