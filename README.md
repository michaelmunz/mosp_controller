# MOSP Controller

[![CI](https://github.com/michaelmunz/mosp_controller/actions/workflows/ci.yml/badge.svg)](https://github.com/michaelmunz/mosp_controller/actions/workflows/ci.yml)
[![Docs](https://github.com/michaelmunz/mosp_controller/actions/workflows/docs.yml/badge.svg)](https://michaelmunz.github.io/mosp_controller/)

Software for the **Mobile Sensor Platform (MOSP)** of the Technische Hochschule Ulm: the controller
running on the Raspberry Pi of the platform, and the remote control (GUI and command line) for the PC.

Author: Michael Munz (michael.munz@thu.de)

The software consists of nodes that communicate via MQTT, so every node can run on the platform or
on a PC. It is used in student projects - as the software the MOSP drives with, and as an example of
a distributed system, design patterns and software engineering techniques.

## Documentation

**<https://michaelmunz.github.io/mosp_controller/>**

- [Einführung](https://michaelmunz.github.io/mosp_controller/einfuehrung/index.html) (German):
  installation, setting up the Raspberry Pi, first drive, safety
- [Developer guide](https://michaelmunz.github.io/mosp_controller/guide/index.html):
  architecture, writing a node, adding a sensor, testing, development
- Reference generated from the code: MQTT topics, messages, serial protocol, nodes, API

## Quick start (PC)

```bash
git clone https://github.com/michaelmunz/mosp_controller.git
cd mosp_controller
uv sync
cp src/mosp_controller/cfg/config_remote_example.ini src/mosp_controller/cfg/config_remote.ini
# set the IP address of the Raspberry Pi as host in config_remote.ini
uv run mosp-gui
```

Requires [uv](https://docs.astral.sh/uv/). Setting up the Raspberry Pi: flash Raspberry Pi OS Lite with the
[Raspberry Pi Imager](https://www.raspberrypi.com/software/) (hostname = device id, user `pi`, WLAN, SSH), run `uv run provisioning/prepare_sd.py` on the PC
(IP notification via ntfy.sh from the first boot on), boot the Pi, then run
`uv run provisioning/setup_pi.py <IP address>` on the PC, see the
[documentation](https://michaelmunz.github.io/mosp_controller/einfuehrung/raspberry_pi.html).

## Development

```bash
uv run pre-commit install        # once: ruff on every commit
check.bat                        # all CI checks locally before pushing (Linux: uv run python scripts/check.py)
uv run --group docs sphinx-build -W -b html docs docs/_build/html   # build the documentation
```

See the [developer guide](https://michaelmunz.github.io/mosp_controller/guide/development.html).

## License

MIT License, see [LICENSE](LICENSE).
