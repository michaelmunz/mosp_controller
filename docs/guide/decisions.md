# Decisions

Short records of important decisions and their reasons (architecture decision records).

## MQTT instead of ROS 2

**Decision:** the components communicate via MQTT.
**Reasons:** ROS 2 is too heavy for a Raspberry Pi Zero W and has a steep learning curve for
students from the first semester. MQTT is simple, available for every language, and tools like
MQTT Explorer show all messages without writing code. The node architecture gives the same benefit
that matters here: components can run on the platform or on a PC.

## pip on the Raspberry Pi, uv on the PC

**Decision:** the Raspberry Pi installs the dependencies with pip from `requirements-pi.txt`.
**Reasons:** the Pi Zero W has an armv6 processor. Prebuilt packages (e.g. `pydantic-core`) exist
only on piwheels.org, which uv does not use. `requirements-pi.txt` is exported from `uv.lock`, so
both use the same versions; the CI checks that it is up to date.

## Provisioning with scripts instead of an own image

**Decision:** students flash the official Raspberry Pi OS Lite with the Raspberry Pi Imager
(hostname = device id, user, WLAN, SSH) and run `provisioning/setup_pi.py`, which sets up the Pi
from the repository. See [Provisioning](provisioning.md).
**Reasons:** an own image has to be rebuilt and distributed for every change and gets old; the
scripts are versioned with the code, reviewed and tested like it. The Imager already handles the
personal settings (passwords, WLAN), so no secrets are needed in the public repository. The
provisioning is written in Python (standard library only) instead of shell: it is easier to read
and maintain, is checked by ruff and mypy, its logic is unit tested, and one script works on
Windows, macOS and Linux.

## Only Python 3.13 (Raspberry Pi OS Trixie)

**Decision:** the controller needs Python >= 3.13, so the Raspberry Pi must run Raspberry Pi OS
Trixie; Bookworm (Python 3.11) is not supported. `bootstrap.py` stops with a clear message on an
older system.
**Reasons:** on the Pi the `.venv` uses the Python of the system, and Trixie is the current release
offered by the Imager. One Python version keeps the CI and the provisioning simple (no differences
between `firstrun.sh` and cloud-init). piwheels builds the armv6 wheels (pydantic-core) for Trixie.

## The platform id is the hostname

**Decision:** the platform id is the hostname of the Raspberry Pi and follows the rules of a
hostname (lowercase letters, digits, `-`; no `_`).
**Reasons:** the id is entered only once, in the Imager - students never type it again, and the
name in the network matches the name in the GUI.

## One process, one MQTT connection on the Raspberry Pi

**Decision:** all nodes of the controller share one `MqttBus`.
**Reasons:** every connection costs memory and a thread on the single core Pi Zero. Nodes can still
run in separate processes or on a PC, as they only depend on the `MessageBus` protocol.

## Latching emergency stop, decided by the safety node

**Decision:** an emergency stop stays active until an operator releases it. Only the safety node
decides.
**Reasons:** a stop that releases itself when the cause is gone (e.g. an obstacle moved) makes the
platform start unexpectedly.

## Guards in the serial bridge only filter, the deciding node stops

**Decision:** the serial bridge asks its guards (e.g. `MotorGuard`) before it writes a command and
drops it if one of them does not allow it. Guards are configured by states (`state/emergency_stop`,
`state/forward_blocked`) and never send commands. The node that decides a stop (safety node,
obstacle avoidance) sends PWM 0 itself, after its state.
**Reasons:** the bridge stays a translator and knows nothing about emergency stops or obstacles; new
rules are new guard classes. The filter sits at the last software stage before the hardware, so no
node can bypass it. Rejected alternatives: the bridge itself turning commands into stops (it had to
know modes and states), and a separate node between the nodes and the bridge (one more hop, and
nodes could still publish to the bridge directly).

## Heartbeat in addition to the MQTT last will

**Decision:** operators send a heartbeat every 200 ms; the platform stops after 1 s without.
**Reasons:** the broker detects a lost WLAN only after 1.5 x keepalive (up to 90 s with the
default of 60 s) - far too late for a driving platform.

## Retained messages are kept while offline, commands are dropped

**Decision:** the `MqttBus` sends retained messages (states) published before the connection
existed after connecting; other messages are dropped while not connected.
**Reasons:** states must not get lost (e.g. the mode at start), but a motor command delivered
seconds later would be dangerous.

## Obstacle avoidance blocks only driving forward

**Decision:** an obstacle does not trigger an emergency stop, it only blocks driving forward
(`state/forward_blocked`, filtered by the `MotorGuard`). The block is released only by a
measurement of at least threshold + hysteresis.
**Reasons:** a latching emergency stop also blocked backing away from the obstacle, and released
again it was triggered by the next measurement. Releasing after a time without obstacle reports
would release the block if the sensor fails while an obstacle is close - releasing only on a clear
measurement is fail-safe.

## Topics as plain strings

**Decision:** the topics are plain strings, attributes of `Topics`. A node states the message type
it expects when subscribing. The message types of the topics are listed in a simple table
(`TOPIC_TABLE`) for the documentation.
**Reasons:** an earlier version declared every topic with its message type (descriptors, a `str`
subclass, type checks in the bus). It was elegant, but too much advanced Python for students who
should learn MQTT: a topic should look like what it is - a string.

## Sphinx for the documentation

**Decision:** Sphinx with Markdown (MyST), generated reference pages, published on GitHub Pages.
**Reasons:** Sphinx is the de facto standard for Python documentation; Markdown is known from the
README; generating the reference from the code keeps it up to date.
