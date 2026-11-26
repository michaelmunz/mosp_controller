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

All topics follow the schema `mosp/<robot_id>/<kind>/<component>[/<detail>]`, defined in
`src/mosp_controller/topics.py`:

| Kind | Meaning | Examples |
|---|---|---|
| `sensor` | measurement from the hardware | `mosp/mosp01/sensor/imu`, `mosp/mosp01/sensor/wheel_rpm/left` |
| `cmd` | request to a component | `mosp/mosp01/cmd/motor/left`, `mosp/mosp01/cmd/platform/emergency_stop` |
| `state` | current state (retained) | `mosp/mosp01/state/configuration` |
| `event` | derived information | `mosp/mosp01/event/obstacle` |

Messages are JSON objects with the message type as first field, e.g.
`{"type": "MotorCommand", "timestamp": 1700000000000, "pwm": 50}`.

## Run

The project is installed as package `mosp_controller` into `.venv`, which provides these commands:

```bash
uv run mosp-gui                                # remote GUI (on the PC)
uv run mosp-remote-cli                         # remote command line (on the PC)
uv run mosp-controller --loglevel DEBUG        # controller (normally on the Raspberry Pi)
uv run pytest                                  # tests
```

All commands accept `--config <file>`. The default configuration files are
`src/mosp_controller/cfg/config.ini` (controller) and `src/mosp_controller/cfg/config_remote.ini` (GUI / CLI).

Before using the GUI or CLI for the first time, create your local remote configuration:
copy `src/mosp_controller/cfg/config_remote_example.ini` to `config_remote.ini` in the same directory
and set the IP address of the MQTT broker, i.e. of the Raspberry Pi (`host`).
`config_remote.ini` is ignored by git.

The remote configuration contains only the MQTT connection. Every MOSP publishes its own
configuration (id, max PWM, sensors, ...) retained on `mosp/<robot_id>/state/configuration`.
The GUI always shows the MOSPs found on the broker in a selection list; commands are only sent
after a MOSP was selected. The CLI lists them as well, or takes the id directly: `mosp-remote-cli --id mosp01`.

On the Raspberry Pi the controller is started by the systemd service `mosp.service` via `run.sh`,
or manually with `.venv/bin/mosp-controller`.

## Project structure

```
src/mosp_controller/     Python package
  main.py                controller entry point (mosp-controller)
  mqtt/                  MQTT clients and message classes
  serial_interface/      serial protocol (COBS, checksum) to the microcontroller
  sensors/ actors/       serial <-> MQTT adapters for sensors and motors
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
