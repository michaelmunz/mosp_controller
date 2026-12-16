# Changelog

All notable changes of the MOSP software. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), versions follow
[Semantic Versioning](https://semver.org/) (while the version is 0.x, minor versions may contain
breaking changes).

Raspberry Pi and GUI must always run the same version.

## [Unreleased]

## [0.2.0] - 2026-12-16

GUI and Raspberry Pi must be updated together. The Raspberry Pi has to be set up again with the new
provisioning (Raspberry Pi OS Trixie, Python 3.13), see the documentation "Raspberry Pi einrichten".
Platform ids must not contain `_` anymore.

### Added

- Provisioning of the Raspberry Pi (`provisioning/`): flash Raspberry Pi OS Lite with the Raspberry
  Pi Imager (hostname = device id, user `pi`, WLAN, SSH), then run
  `uv run provisioning/setup_pi.py <IP address>` on the PC. It waits for the Pi, downloads
  `bootstrap.py` and sets up everything in idempotent steps as systemd unit `mosp-provision`:
  packages, serial interface (PL011, Bluetooth off), `.venv` and platform id, Mosquitto, the `mosp`
  service and an IP notification via ntfy.sh. Running it again updates the Pi.
- `provisioning/prepare_sd.py`: run on the PC after flashing, writes a cloud-init `vendor-data`
  to the SD card that installs the IP notification on the first boot, and shows the ntfy link
  before the Pi starts. The ntfy topic is `thu-mosp-<device id>-<random>`
- shellcheck in the pre-commit hooks, the CI and `scripts/check.py`; mypy also checks `provisioning/`

### Changed

- Python 3.13 or newer required, the Raspberry Pi must run Raspberry Pi OS Trixie (Bookworm with
  Python 3.11 is no longer supported); the CI tests only with Python 3.13
- The platform id is the hostname of the Raspberry Pi: `setup_local.sh` takes it from the hostname
  and no longer asks for it (`--id` still overrides it). Platform ids follow the rules of a
  hostname: `_` is no longer allowed, `-` not at the start or end, at most 63 characters
- The software is installed in `/opt/mosp_controller` (was `~/mosp/mosp_controller`); the unit
  `mosp.service` is created from `provisioning/templates/mosp.service` (the file in the repository
  root was removed). It waits for Mosquitto and restarts after 5 s

### Fixed

- `run.sh` stops if it cannot change into its directory (found by shellcheck)

## [0.1.1] - 2026-12-03

GUI and Raspberry Pi should be updated together.

### Added

- Stall check in the drive node: a warning is logged if a motor gets a PWM of at least 50 but its
  wheel does not turn for 1 s (points to the power of the motors, the motor driver or a cable);
  commands dropped by the `MotorGuard` are not checked

### Changed

- GUI joystick and sliders: in curves only the inner wheel slows down, it never turns backwards;
  the steering is squared for fine control around the middle; no turning on the spot anymore
  (`mix_drive`, tightest curve set by `MAX_STEERING`)
- `mosp-remote-cli` logs with level INFO by default (was DEBUG: the heartbeat flooded the console)

### Fixed

- The heartbeat sign-off of the GUI and CLI could get lost when closing them, and the platform
  stopped 1 s later: the sign-off and the final motor stop are sent with QoS 1, and
  `MqttBus.disconnect()` waits until the broker has acknowledged all QoS 1 messages

## [0.1.0] - 2026-12-03

The first version with the node architecture. Not compatible with earlier versions: the Raspberry Pi
and the GUI must be updated together, on the Raspberry Pi run `./setup_local.sh` again.

### Added

- Node architecture: message bus (`MqttBus`, `InMemoryBus` for tests) and `Node` base class; nodes
  can run on the Raspberry Pi or on a PC (`mosp-node`), configured in `[NODES] run`
- Safety node: latching emergency stop, heartbeat watchdog of the operators (GUI, CLI), emergency
  stop button available in every mode
- Table-driven serial bridge (`protocol.py`) with guards that filter commands (`MotorGuard`:
  emergency stop, forward block); the safety node stops the motors at start
- Topic schema `mosp/<platform_id>/{sensor,cmd,state,event}/...`, platform id per MOSP
  (`setup_local.sh`), several platforms can share one broker
- GUI and CLI find the platforms on the broker and show them for selection, offline platforms are
  marked; the GUI shows the actual mode and emergency stop state
- Documentation with Sphinx, published on GitHub Pages: German introduction, English developer
  guide, reference generated from the code
- Tests (unit and integration), CI on GitHub Actions, `check.bat`, pre-commit hooks, ruff (incl.
  docstrings), type checking with mypy

### Changed

- Obstacle avoidance blocks only driving forward (`state/forward_blocked`) instead of triggering an
  emergency stop, so the platform can back away; released when the ultrasonic sensor measures at
  least threshold + hysteresis (250 mm); the GUI shows the block
- Installable package built with uv; the Raspberry Pi installs with pip from `requirements-pi.txt`
- Python 3.11 or newer required (Pillow 13, which fixes security issues, needs it)
- Safety messages (emergency stop, forward block, motor stops) are sent with MQTT QoS 1
- `mosp-node` uses the broker at localhost if there is no `config_remote.ini` (on the Raspberry Pi)
- No global configuration object anymore; the ultrasonic conversion (58 us/cm) is a constant,
  setting `tof_to_cm_scaling` removed
- On Windows, `mosp-controller` no longer starts the broker; it checks that Mosquitto runs in
  Docker and stops with an error message otherwise. `start_broker.bat` starts it.
- Drive node: correct kinematics of the differential drive, driving backwards possible, the
  curve is kept when a wheel would be too fast; new setting `[PLATFORM] max_wheel_rpm`
- Messages carry their type in the JSON field `type` (was `classname`)
- Configuration files in `src/mosp_controller/cfg/`; the remote configuration contains only the
  MQTT connection

### Fixed

- A motor PWM outside -127 .. 127 flipped the direction bit of the serial frame (the motor turned
  backwards); such commands are rejected now, also `max_pwm` in the configuration is checked
- An invalid MQTT message no longer stops the receiving client
- The last message before disconnecting (e.g. the motor stop when closing the GUI) is no longer lost
- Retained states published before the connection exists are sent after connecting
- Division by zero in the ultrasonic conversion if `tof_to_cm_scaling` was missing

### Known issues

- The microcontroller does not stop the motors by itself if commands stop arriving

[Unreleased]: https://github.com/michaelmunz/mosp_controller/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/michaelmunz/mosp_controller/compare/v0.1.1...v0.2.0
[0.1.1]: https://github.com/michaelmunz/mosp_controller/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/michaelmunz/mosp_controller/releases/tag/v0.1.0
