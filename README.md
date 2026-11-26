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
./create_env.sh                                   # creates .venv, installs requirements-pi.txt and the package

# optional: start automatically at boot
sudo cp mosp.service /etc/systemd/system/
sudo systemctl enable --now mosp
```

Update later with `git pull && ./create_env.sh`.

## Run

The project is installed as package `mosp_controller` into `.venv`, which provides these commands:

```bash
uv run mosp-gui                                # remote GUI (on the PC)
uv run mosp-remote-cli                         # remote command line (on the PC)
uv run mosp-controller --loglevel DEBUG        # controller (normally on the Raspberry Pi)
uv run pytest                                  # tests
```

All commands accept `--config <file>`. The default configuration files are
`src/mosp_controller/config.ini` (controller) and `src/mosp_controller/config_remote.ini` (GUI / CLI).

Before using the GUI or CLI for the first time, create your local remote configuration:
copy `src/mosp_controller/config_remote_example.ini` to `config_remote.ini` in the same directory
and set the IP address of the Raspberry Pi as MQTT `host`. `config_remote.ini` is ignored by git.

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
tests/                   unit tests (pytest)
tools/                   standalone diagnostic scripts
```

To add a dependency use `uv add <package>` (or `uv add --group gui <package>` for GUI-only packages).
