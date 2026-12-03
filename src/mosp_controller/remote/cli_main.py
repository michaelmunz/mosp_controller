"""Command line to control a MOSP from the PC: command `mosp-remote-cli`."""

import argparse
import logging
import sys
import threading
import typing
import uuid
from time import sleep

import mosp_controller.mqtt.mqtt_data as mqqtd
from mosp_controller import config as config
from mosp_controller import utils
from mosp_controller.core.mqtt_bus import MqttBus
from mosp_controller.topics import ALL_PLATFORM_CONFIGURATIONS, Topics, platform_id_from_topic

# time to wait for the (retained) configurations of the MOSPs after connecting
DISCOVERY_TIME_S = 2.0
# interval of the heartbeats for the safety node (it stops the platform after 1 s without heartbeat)
HEARTBEAT_INTERVAL_S = 0.2

logger = logging.getLogger(__name__)


class PlatformDirectory:
    """Collects the configurations of all MOSPs on the broker (retained on .../state/configuration)."""

    def __init__(self):
        # platform id -> configuration, filled from the network thread of the bus
        self._platforms: typing.Dict[str, mqqtd.MOSPConfiguration] = {}
        self._lock = threading.Lock()

    def on_configuration(self, topic: str, message: mqqtd.MQTTData) -> None:
        if isinstance(message, mqqtd.MOSPConfiguration) and platform_id_from_topic(topic) == message.platform_id:
            with self._lock:
                self._platforms[message.platform_id] = message

    def platform_ids(self) -> typing.List[str]:
        with self._lock:
            return sorted(self._platforms)


def show_sensor_data(topic: str, message: mqqtd.MQTTData) -> None:
    """Log received sensor data (debug level)."""
    if isinstance(message, mqqtd.SensorData):
        logger.debug(f"Received sensor data: {message.message_type} with timestamp {message.timestamp} from {topic}")


def select_platform(platforms: typing.List[str]) -> typing.Optional[str]:
    """Show the MOSPs found on the broker and let the user select one. Returns None to exit."""
    print("MOSPs found on the broker:")
    for number, platform_id in enumerate(platforms, start=1):
        print(f"  {number}: {platform_id}")
    while True:
        answer = input(f"Select MOSP [1-{len(platforms)}] (or 'x' to exit): ").strip().lower()
        if answer == "x":
            return None
        if answer.isdigit() and 1 <= int(answer) <= len(platforms):
            return platforms[int(answer) - 1]
        print("Invalid selection.")


def main(loglevel, config_filename: str = config.REMOTE_CONFIG_FILE, platform_id: typing.Optional[str] = None):
    """Run the command line client: select a MOSP, then read commands from the keyboard."""
    logging.basicConfig(level=loglevel)

    remote_config = config.RemoteConfiguration(config_filename)

    logger.debug("Starting remote controller...")
    # random suffix: several clients may be connected at the same time without disconnecting each other
    operator_id = f"cli-{uuid.uuid4().hex[:8]}"
    bus = MqttBus(remote_config.mqtt_host, remote_config.mqtt_port, client_id=operator_id)
    directory = PlatformDirectory()
    bus.subscribe(ALL_PLATFORM_CONFIGURATIONS, directory.on_configuration)
    bus.connect()

    while not bus.wait_until_connected(timeout=1):
        logger.info("Waiting for MQTT connection...")
    logger.info("MQTT connection established.")

    if platform_id is None:
        sleep(DISCOVERY_TIME_S)  # the configurations are retained and arrive right after subscribing
        platforms = directory.platform_ids()
        if not platforms:
            print(f"No MOSP found on the broker {remote_config.mqtt_host}:{remote_config.mqtt_port}.")
            bus.disconnect()
            sys.exit(1)
        platform_id = select_platform(platforms)
        if platform_id is None:
            bus.disconnect()
            return

    topics = Topics(platform_id)
    logger.info(f"Controlling MOSP '{platform_id}' (topics: {topics.prefix}/...)")
    for topic in [
        # topics.IMU,
        topics.WHEEL_RPM_LEFT,
        topics.WHEEL_RPM_RIGHT,
        # topics.IR_DISTANCE,
        # topics.ULTRASONIC,
    ]:
        bus.subscribe(topic, show_sensor_data)

    # sign of life for the safety node: if it stops (e.g. the CLI crashes), the platform is stopped
    stop_heartbeat = threading.Event()

    def send_heartbeat(active: bool) -> None:
        heartbeat = mqqtd.Heartbeat(timestamp=utils.get_current_timestamp(), client_id=operator_id, active=active)
        # the sign-off (active=False) with QoS 1: if it got lost, the platform would stop 1 s later
        bus.publish(topics.HEARTBEAT, heartbeat, qos=0 if active else 1)

    def heartbeat_loop() -> None:
        while not stop_heartbeat.wait(HEARTBEAT_INTERVAL_S):
            send_heartbeat(True)

    send_heartbeat(True)
    heartbeat_thread = threading.Thread(target=heartbeat_loop, daemon=True)
    heartbeat_thread.start()

    do_loop = True
    while do_loop:
        # read commands from keyboard input until 'x' is entered, and publish them to the MQTT broker
        in_str = input("Enter a command (or 'x' to exit): ").lower()
        if in_str == "":
            continue

        cmds = in_str.split()

        if cmds[0] == "?":
            print("Available commands:")
            print("  l <pwm> - Set left motor PWM value")
            print("  r <pwm> - Set right motor PWM value")
            print("  s - Emergency stop")
            print("  f - Release the emergency stop")
            print("  x - Exit the remote controller")
        elif cmds[0] == "x":
            logger.info("Exit command received. Stopping remote controller...")
            do_loop = False
        elif cmds[0] in ("l", "r"):
            topic = topics.MOTOR_LEFT if cmds[0] == "l" else topics.MOTOR_RIGHT
            try:
                command = mqqtd.MotorCommand(timestamp=utils.get_current_timestamp(), pwm=int(cmds[1]))
            except (IndexError, ValueError):  # missing or invalid number, or out of range
                limit = mqqtd.MotorCommand.MAX_PWM
                print(f"Usage: {cmds[0]} <pwm>, pwm is a whole number from -{limit} to {limit}")
                continue
            logger.info(f"Publishing command {'left' if cmds[0] == 'l' else 'right'} motor {command.pwm}")
            bus.publish(topic, command)
        elif cmds[0] in ("s", "f"):
            active = cmds[0] == "s"
            request = mqqtd.EmergencyStopCommand(
                timestamp=utils.get_current_timestamp(), reason="manual" if active else "manual_release", active=active
            )
            bus.publish(topics.EMERGENCY_STOP, request, qos=1)  # safety message: acknowledged by the broker

    logger.info("Exiting remote controller...")
    stop_heartbeat.set()
    # Wait for the heartbeat thread first: otherwise a heartbeat it is just sending could arrive
    # after the sign-off, arm the watchdog again and trigger an emergency stop 1 s later.
    heartbeat_thread.join()
    send_heartbeat(False)  # sign off: no emergency stop
    bus.disconnect()


def cli():
    """Entry point of the command `mosp-remote-cli` (see [project.scripts] in pyproject.toml)."""
    parser = argparse.ArgumentParser(description="MOSP remote command line (send motor commands, show sensor data)")
    parser.add_argument(
        # INFO: with DEBUG every sent message is logged, e.g. the heartbeat every 200 ms
        "--loglevel",
        type=str,
        default="INFO",
        help="Logging level (e.g., DEBUG, INFO, WARNING, ERROR)",
    )
    parser.add_argument(
        "--config", type=str, default=config.REMOTE_CONFIG_FILE, help="Path to the MQTT config INI file"
    )
    parser.add_argument(
        "--id",
        dest="platform_id",
        type=str,
        default=None,
        help="Id of the MOSP to control. Default: select from the MOSPs found on the broker",
    )

    args = parser.parse_args()
    loglevel = getattr(logging, args.loglevel.upper())
    main(loglevel=loglevel, config_filename=args.config, platform_id=args.platform_id)


if __name__ == "__main__":
    cli()
