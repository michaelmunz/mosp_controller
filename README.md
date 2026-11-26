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
./create_env.sh                                   # creates .venv from requirements-pi.txt

# optional: start automatically at boot
sudo cp mosp.service /etc/systemd/system/
sudo systemctl enable --now mosp
```

Update later with `git pull && ./create_env.sh`.

## Run

```bash
uv run python src/main.py --loglevel DEBUG     # controller (on the Raspberry Pi)
uv run python src/gui_controller.py            # remote GUI (on the PC)
uv run pytest                                  # tests
```

On the Raspberry Pi the controller is started by the systemd service `mosp.service` via `run.sh`.

To add a dependency use `uv add <package>` (or `uv add --group gui <package>` for GUI-only packages).
