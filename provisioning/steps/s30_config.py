"""Configuration from the templates in provisioning/templates.

- Mosquitto accepts connections from the network (GUI on the PC), see mosquitto-mosp.conf
- ntfy.sh topic of the IP notification in /etc/mosp/ntfy-topic: the topic given to setup_pi.py,
  else the stored one (e.g. from prepare_sd.py, installed on the first boot), else a new random
  one "thu-mosp-<device id>-<random>". The topic is not in the repository because the
  repository is public: everybody who knows the topic can read the IP addresses.

The platform id (config_local.ini) is written in s20_app.py, the services are restarted in
s40_services.py.
"""

import re
import secrets
from pathlib import Path

from common import Context, StepError, install_template, log, write_if_changed

TOPIC_FILE = Path("/etc/mosp/ntfy-topic")
TOPIC_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
TOPIC_PREFIX = "thu-mosp-"  # same as in prepare_sd.py


def new_topic(device_id: str) -> str:
    """A new random topic "thu-mosp-<device id>-<random>" (at most 64 characters, as prepare_sd.py)."""
    return f"{TOPIC_PREFIX}{device_id[:42]}-{secrets.token_hex(6)}"


def choose_topic(given: str, stored: str, device_id: str) -> str:
    """The ntfy topic: the given one, else the stored one, else a new random one."""
    topic = given or stored or new_topic(device_id)
    if not TOPIC_PATTERN.match(topic):
        raise StepError(f"invalid ntfy topic '{topic}': only letters, digits, '_' and '-' are allowed")
    return topic


def apply(ctx: Context) -> None:
    """Write the Mosquitto configuration and the ntfy topic."""
    if not install_template(ctx, "mosquitto-mosp.conf", Path("/etc/mosquitto/conf.d/mosp.conf")):
        log("Mosquitto configuration is up to date")

    stored = TOPIC_FILE.read_text(encoding="utf-8").strip() if TOPIC_FILE.is_file() else ""
    topic = choose_topic(ctx.ntfy_topic, stored, ctx.device_id)
    if not write_if_changed(TOPIC_FILE, topic + "\n"):
        log("ntfy topic unchanged")
    log(f"IP notification: https://ntfy.sh/{topic}")
