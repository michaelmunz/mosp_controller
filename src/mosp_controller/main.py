import argparse
import logging
import os
from time import sleep
from typing import List

from mosp_controller.sensors.imu import IMU
from mosp_controller.sensors.ultrasonic import Ultrasonic
from mosp_controller.serial_interface.serial_interface import SerialInterface
import sys
from mosp_controller.platform import Platform
from mosp_controller.actors.motor import MotorActor
from mosp_controller.sensors.rotations import Rotations

from mosp_controller import config as config
from mosp_controller.actors.base_actor import Actor
from mosp_controller.mqtt.mqtt_data import MOSPConfiguration
from mosp_controller.sensors.base_sensor import Sensor
from mosp_controller.core.mqtt_bus import MqttBus
from mosp_controller.nodes.runner import create_nodes
from mosp_controller.topics import Topics

OS_WINDOWS = False
USE_DOCKERIZED = False


if os.name == "nt":
    OS_WINDOWS = True
    USE_DOCKERIZED = True
    import docker


def main(loglevel, config_filename: str = config.PLATFORM_CONFIG_FILE, start_broker: bool = USE_DOCKERIZED):
    logging.basicConfig(level=loglevel)

    # config_local.ini (written by setup_local.sh) contains the robot_id of this MOSP.
    # It belongs to the default configuration: a file given with --config is used as it is.
    local_filename = (
        config.LOCAL_CONFIG_FILE if os.path.abspath(config_filename) == config.PLATFORM_CONFIG_FILE else None
    )
    config.Configuration.load_from_file(config_filename, local_filename=local_filename)
    topics = Topics(config.CONFIG.robot_id)

    logger = logging.getLogger(__name__)
    logger.info(f"Starting main controller of MOSP '{topics.robot_id}' (topics: {topics.prefix}/...)")

    path_cwd = os.getcwd()
    path_cwd = os.path.abspath(path_cwd)

    pythonpath = path_cwd + r"\.env\Scripts\python"
    logger.debug(f"Using python interpreter at {pythonpath}")

    if start_broker:
        logger.debug("Starting the mosquitto broker (if not already running)...")
        # start (dockerized) mosquitto broker
        try:
            client = docker.from_env()
        except docker.errors.DockerException as e:
            logger.error(f"Error initializing Docker client: {e}")
            sys.exit(1)
        # get list of running containers with eclipse-mosquitto as base image
        containers = client.containers.list(filters={"ancestor": "eclipse-mosquitto", "status": "running"})

        logger.debug(f"Found {len(containers)} running broker(s)...")

        # check if broker is already running
        if not containers:
            logger.debug("Starting broker...")

            client.containers.run(
                image="eclipse-mosquitto",
                volumes=[
                    path_cwd + "/mosquitto/config:/mosquitto/config",
                    path_cwd + "/mosquitto/data:/mosquitto/data",
                    path_cwd + "/mosquitto/log:/mosquitto/log",
                ],
                ports={"1883": 1883},
                remove=True,
                stdin_open=False,
                detach=True,
                name="mqtt_broker",
            )
        else:
            logger.debug("Broker is already running...")

    # start serial interface for Raspi UART (GPIO RX/TX)

    if OS_WINDOWS:
        config.CONFIG.serial_port = None  # for testing without actual serial device

    logger.debug("Opening serial interface...")
    serial = SerialInterface(timeout=1)

    logger.debug("Creating sensors...")

    sensors: List[Sensor] = []
    actors: List[Actor] = []

    imu = IMU(serial, sensor_id="imu", code=0x00B4, topic=topics.IMU)
    sensors.append(imu)
    rotations_left = Rotations(serial, sensor_id="rotations_left", code=0x635, topic=topics.WHEEL_RPM_LEFT)
    sensors.append(rotations_left)

    rotations_right = Rotations(serial, sensor_id="rotations_right", code=0x630, topic=topics.WHEEL_RPM_RIGHT)
    sensors.append(rotations_right)

    # ir_distance = IRDistance(serial, sensor_id="ir_distance", code=0x00B5, topic=topics.IR_DISTANCE)
    # sensors.append(ir_distance)
    us_distance = Ultrasonic(serial, sensor_id="ultrasonic", code=0x601, topic=topics.ULTRASONIC)
    sensors.append(us_distance)

    platform = Platform(serial, client_id="platform", code=0x063, topics=topics)

    logger.debug("Creating actors...")

    motor_left = MotorActor(serial, client_id="motor_left", code=0x200, command_topic=topics.MOTOR_LEFT)
    actors.append(motor_left)
    motor_right = MotorActor(serial, client_id="motor_right", code=0x201, command_topic=topics.MOTOR_RIGHT)
    actors.append(motor_right)

    # nodes: they share one MQTT connection; which nodes run here is configured in [NODES] run
    logger.info(f"Starting nodes: {', '.join(config.CONFIG.nodes) or '(none)'}")
    node_bus = MqttBus(config.CONFIG.mqtt_host, config.CONFIG.mqtt_port, client_id=f"{topics.robot_id}-nodes")
    nodes = create_nodes(config.CONFIG.nodes, node_bus, topics)
    for node in nodes:
        node.start()
    node_bus.connect()

    mosp_configuration: MOSPConfiguration = MOSPConfiguration(
        robot_id=topics.robot_id,
        max_pwm=config.CONFIG.max_pwm,
        sensors=[],
        actors=[],
        platform={},
        nodes=[node.name for node in nodes],
    )

    for s in sensors:
        sensor_info = {
            "sensor_id": s.get_client_id(),
            "topic": s.get_topic(),
            "type": type(s).__name__,
        }
        mosp_configuration.sensors.append(sensor_info)

    for a in actors:
        actor_info = {
            "actor_id": a.get_client_id(),
            "topics": a.get_command_topics(),
            "type": type(a).__name__,
        }
        mosp_configuration.actors.append(actor_info)

    mosp_configuration.platform = {
        "client_id": platform.get_client_id(),
        "topics": platform.get_command_topics(),
        "type": type(platform).__name__,
    }

    serial.start_reading()

    while not platform.is_connected():
        logger.debug("Waiting for MQTT connection...")
        sleep(1)

    logger.debug("MQTT connection established.")

    # Publish the configuration only after the connection is established, otherwise it may be lost.
    # It is retained, so clients that connect later (e.g. the GUI) receive it as well.
    mqtt_publisher = platform.command_client  # Use the platform's MQTT client to publish the configuration
    logger.debug(f"Publishing MOSP configuration to MQTT topic '{topics.CONFIGURATION}'...")
    mqtt_publisher.publish(topics.CONFIGURATION, mosp_configuration, retain=True)
    platform.publish_mode()

    # always set platform frequency! Otherwise, no sensor data will be received from the platform (IMU, rotations, distance sensors)
    platform.set_platform_frequency(120)

    while True:
        sleep(1)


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
        help="Windows only: do not start the dockerized mosquitto broker (e.g. if a broker is already running)",
    )

    args = parser.parse_args()
    loglevel = getattr(logging, args.loglevel.upper())
    main(loglevel=loglevel, config_filename=args.config, start_broker=USE_DOCKERIZED and not args.no_docker)


if __name__ == "__main__":
    cli()
