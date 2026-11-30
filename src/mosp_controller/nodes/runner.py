"""Start nodes on their own, e.g. on the PC: command `mosp-node`.

    mosp-node obstacle_avoidance --id mosp01                      # broker from cfg/config_remote.ini
    mosp-node obstacle_detector obstacle_avoidance --id mosp01 --config my_config.ini

The nodes connect to the MQTT broker of the MOSP and work exactly as if they ran on the Raspberry Pi.
Without config_remote.ini (e.g. on the Raspberry Pi itself) the broker at localhost is used.
Note: do not run the same node on the Raspberry Pi at the same time, otherwise it works twice.
"""

import argparse
import logging
import os
import threading
import typing
import uuid

from .. import config
from ..core.bus import MessageBus
from ..core.mqtt_bus import MqttBus
from ..core.node import Node
from ..topics import Topics
from . import NODES


def create_nodes(names: typing.Iterable[str], bus: MessageBus, topics: Topics) -> typing.List[Node]:
    """Create the nodes with the given names (see NODES). Raises KeyError for unknown names."""
    nodes = []
    for name in names:
        if name not in NODES:
            raise KeyError(f"Unknown node '{name}', available: {', '.join(sorted(NODES))}")
        nodes.append(NODES[name](bus, topics))
    return nodes


def run(names: typing.List[str], platform_id: str, host: str, port: int, stop_event: threading.Event) -> None:
    """Run the nodes until stop_event is set."""
    logger = logging.getLogger(__name__)
    topics = Topics(platform_id)
    # random suffix: unique client id, also if the same nodes are started twice
    bus = MqttBus(host, port, client_id=f"{platform_id}-nodes-{uuid.uuid4().hex[:6]}")
    nodes = create_nodes(names, bus, topics)
    for node in nodes:
        node.start()
    bus.connect()
    logger.info(f"Running {', '.join(names)} for MOSP '{platform_id}' (Ctrl+C to stop)")
    try:
        # wait with timeout: on Windows, an endless wait() cannot be interrupted with Ctrl+C
        while not stop_event.wait(0.5):
            pass
    finally:
        for node in nodes:
            node.stop()
        bus.disconnect()


def broker_address(config_file: typing.Optional[str]) -> typing.Tuple[str, int]:
    """Host and port of the MQTT broker.

    Taken from config_file if given, otherwise from cfg/config_remote.ini (on the PC). Without
    config_remote.ini - e.g. on the Raspberry Pi, where the broker runs - localhost:1883 is used.
    """
    if config_file is None:
        if not os.path.isfile(config.REMOTE_CONFIG_FILE):
            logging.getLogger(__name__).info("No config_remote.ini found, using the broker at localhost:1883")
            return "localhost", 1883
        config_file = config.REMOTE_CONFIG_FILE
    remote_config = config.RemoteConfiguration(config_file)
    return remote_config.mqtt_host, remote_config.mqtt_port


def cli() -> None:
    """Entry point of the command `mosp-node` (see [project.scripts] in pyproject.toml)."""
    parser = argparse.ArgumentParser(description="Run MOSP nodes on their own, e.g. on the PC")
    parser.add_argument(
        "nodes", nargs="+", choices=sorted(NODES), metavar="node", help=f"one or more of: {', '.join(sorted(NODES))}"
    )
    parser.add_argument("--id", dest="platform_id", required=True, help="id of the MOSP, e.g. mosp01")
    parser.add_argument(
        "--config",
        default=None,
        help="INI file with the MQTT broker (default: cfg/config_remote.ini, if missing: localhost)",
    )
    parser.add_argument("--loglevel", default="INFO", help="Logging level (e.g., DEBUG, INFO, WARNING, ERROR)")
    args = parser.parse_args()

    logging.basicConfig(level=getattr(logging, args.loglevel.upper()))
    host, port = broker_address(args.config)
    stop_event = threading.Event()
    try:
        run(args.nodes, args.platform_id, host, port, stop_event)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    cli()
