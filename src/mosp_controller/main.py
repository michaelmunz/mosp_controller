"""Controller of the MOSP, runs on the Raspberry Pi: command `mosp-controller`.

Creates the nodes and connects them to one shared MQTT bus:

    safety          emergency stop state machine, heartbeat watchdog of the operators
    serial_bridge   microcontroller (serial interface) <-> messages, see protocol.py
    platform        mode of the platform (state/mode), sensor frequency
    drive           driving commands -> motor commands
    + the nodes listed in [NODES] run of the configuration (e.g. obstacle detection)
"""

import argparse
import logging
import os
import shutil
import subprocess
import sys
import threading

from mosp_controller import config as config
from mosp_controller.core.mqtt_bus import MqttBus
from mosp_controller.core.node import Node
from mosp_controller.mqtt.mqtt_data import MOSPConfiguration
from mosp_controller.nodes.drive import DriveNode
from mosp_controller.nodes.guards import MotorGuard
from mosp_controller.nodes.platform_node import PlatformNode
from mosp_controller.nodes.runner import create_nodes
from mosp_controller.nodes.safety import SafetyNode
from mosp_controller.nodes.serial_bridge import SerialBridge
from mosp_controller.protocol import ACTUATORS, SENSORS
from mosp_controller.serial_interface.serial_interface import SerialInterface
from mosp_controller.topics import Topics

OS_WINDOWS = os.name == "nt"


def check_docker_broker(logger: logging.Logger) -> None:
    """Windows (development): the MQTT broker runs in Docker. Stop with an error message if it does not.

    The broker is started with start_broker.bat, not by the controller.
    """
    hint = "Start Docker Desktop and then the broker with start_broker.bat (or use --no-docker)."
    if shutil.which("docker") is None:
        logger.error(f"Docker is not installed. {hint}")
        sys.exit(1)
    # images of the running containers, one per line
    result = subprocess.run(["docker", "ps", "--format", "{{.Image}}"], capture_output=True, text=True)
    if result.returncode != 0:
        logger.error(f"Docker is not running. {hint}")
        sys.exit(1)
    if not any(image.startswith("eclipse-mosquitto") for image in result.stdout.split()):
        logger.error("No Mosquitto broker is running in Docker. Start it with start_broker.bat (or use --no-docker).")
        sys.exit(1)
    logger.debug("Mosquitto broker is running in Docker")


def describe(topics: Topics, nodes: list[Node], max_pwm: int) -> MOSPConfiguration:
    """Configuration of this MOSP, published retained for the GUI and other clients."""
    return MOSPConfiguration(
        platform_id=topics.platform_id,
        max_pwm=max_pwm,
        sensors=[
            {"sensor_id": s.name, "topic": getattr(topics, s.topic), "type": s.message_type.__name__} for s in SENSORS
        ],
        actors=[
            {"actor_id": a.name, "topics": [getattr(topics, a.topic)], "type": a.message_type.__name__}
            for a in ACTUATORS
        ],
        platform={"client_id": "platform", "topics": [topics.PLATFORM_MODE, topics.PLATFORM_DRIVE]},
        nodes=[node.name for node in nodes],
    )


def main(loglevel, config_filename: str = config.PLATFORM_CONFIG_FILE, check_broker: bool = OS_WINDOWS):
    """Start the controller: load the configuration, create the nodes and run until Ctrl+C."""
    logging.basicConfig(level=loglevel)

    # config_local.ini (written by setup_local.sh) contains the platform_id of this MOSP.
    # It belongs to the default configuration: a file given with --config is used as it is.
    local_filename = (
        config.LOCAL_CONFIG_FILE if os.path.abspath(config_filename) == config.PLATFORM_CONFIG_FILE else None
    )
    cfg = config.Configuration(config_filename, local_filename=local_filename)
    topics = Topics(cfg.platform_id)

    logger = logging.getLogger(__name__)
    logger.info(f"Starting main controller of MOSP '{topics.platform_id}' (topics: {topics.prefix}/...)")

    if check_broker:
        check_docker_broker(logger)

    if OS_WINDOWS:
        cfg.serial_port = None  # for testing without actual serial device

    # serial interface for Raspi UART (GPIO RX/TX)
    serial = SerialInterface(cfg.serial_port, cfg.baud_rate, timeout=1)

    # all nodes share one MQTT connection; state/online tells the GUI whether the controller runs
    bus = MqttBus(
        cfg.mqtt_host, cfg.mqtt_port, client_id=f"{topics.platform_id}-controller", online_topic=topics.ONLINE
    )
    nodes: list[Node] = [
        SafetyNode(bus, topics),
        SerialBridge(bus, topics, serial, guards=[MotorGuard()]),
        PlatformNode(bus, topics, frequency_hz=120),
        DriveNode(bus, topics, cfg.wheel_diameter_mm, cfg.wheel_base_mm, cfg.max_pwm, cfg.max_wheel_rpm),
    ]
    nodes += create_nodes(cfg.nodes, bus, topics)
    logger.info(f"Starting nodes: {', '.join(node.name for node in nodes)}")
    for node in nodes:
        node.start()

    # Retained: clients that connect later (e.g. the GUI) receive it as well. It is sent as soon as
    # the connection is established.
    logger.debug(f"Publishing MOSP configuration to MQTT topic '{topics.CONFIGURATION}'...")
    bus.publish(topics.CONFIGURATION, describe(topics, nodes, cfg.max_pwm), retain=True)

    bus.connect()
    serial.start_reading()

    if bus.wait_until_connected(timeout=10):
        logger.info("MQTT connection established.")
    else:
        logger.warning("No connection to the MQTT broker yet, still trying ...")

    stop = threading.Event()
    try:
        # wait with timeout: on Windows, an endless wait() cannot be interrupted with Ctrl+C
        while not stop.wait(1):
            pass
    except KeyboardInterrupt:
        logger.info("Stopping ...")
    finally:
        for node in nodes:
            node.stop()
        serial.stop_reading()
        bus.disconnect()


def cli():
    """Entry point of the command `mosp-controller` (see [project.scripts] in pyproject.toml)."""
    parser = argparse.ArgumentParser(description="MOSP controller (runs on the Raspberry Pi)")
    parser.add_argument(
        "--loglevel", type=str, default="INFO", help="Logging level (e.g., DEBUG, INFO, WARNING, ERROR)"
    )
    parser.add_argument(
        "--config",
        type=str,
        default=config.PLATFORM_CONFIG_FILE,
        help="Path to the config INI file (default: cfg/config.ini + cfg/config_local.ini)",
    )
    parser.add_argument(
        "--no-docker",
        action="store_true",
        help="Windows only: do not check that the Mosquitto broker runs in Docker (e.g. another broker is used)",
    )

    args = parser.parse_args()
    loglevel = getattr(logging, args.loglevel.upper())
    main(loglevel=loglevel, config_filename=args.config, check_broker=OS_WINDOWS and not args.no_docker)


if __name__ == "__main__":
    cli()
