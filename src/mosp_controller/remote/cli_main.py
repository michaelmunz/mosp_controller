import argparse
import logging
import sys
import threading
from time import sleep
import typing
import uuid

from mosp_controller import utils
from mosp_controller.mqtt.mqtt_client import BasicMQTTClient
import mosp_controller.mqtt.mqtt_data as mqqtd
from mosp_controller import config as config
from mosp_controller.topics import ALL_PLATFORM_CONFIGURATIONS, Topics, platform_id_from_topic

# time to wait for the (retained) configurations of the MOSPs after connecting
DISCOVERY_TIME_S = 2.0
# interval of the heartbeats for the safety node (it stops the platform after 1 s without heartbeat)
HEARTBEAT_INTERVAL_S = 0.2


class MQTTControlClient(BasicMQTTClient):
    """MQTT client of the command line: finds the MOSPs on the broker and shows received sensor data."""

    def __init__(self, remote_config: config.RemoteConfiguration):
        # platform id -> configuration, filled from the MQTT thread
        self.platforms: typing.Dict[str, mqqtd.MOSPConfiguration] = {}
        self._platforms_lock = threading.Lock()
        # random suffix: several clients may be connected at the same time without disconnecting each other
        self.operator_id = f"cli-{uuid.uuid4().hex[:8]}"
        super().__init__(
            client_id="cli",
            topics_to_subscribe=[ALL_PLATFORM_CONFIGURATIONS],
            host=remote_config.mqtt_host,
            port=remote_config.mqtt_port,
            mqtt_client_id=self.operator_id,
        )
        self.logger = utils.get_logger(self, "cli")

    def found_platforms(self) -> typing.List[str]:
        with self._platforms_lock:
            return sorted(self.platforms)

    def on_mqtt_data(self, data: mqqtd.MQTTData, topic: str) -> None:
        """The callback for when a message is received from the broker"""
        if isinstance(data, mqqtd.MOSPConfiguration):
            if platform_id_from_topic(topic) == data.platform_id:
                with self._platforms_lock:
                    self.platforms[data.platform_id] = data
            return

        if not isinstance(data, mqqtd.SensorData):
            self.logger.debug("Received message is not a SensorData. Ignoring.")
            return
        self.logger.debug(
            f"Received sensor data: {data.message_type} with timestamp {data.timestamp} from topic {topic}"
        )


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
    logging.basicConfig(level=loglevel)
    logger = logging.getLogger(__name__)

    remote_config = config.RemoteConfiguration(config_filename)

    logger.debug("Starting remote controller...")
    mqtt_client = MQTTControlClient(remote_config)

    while not mqtt_client.is_connected():
        logger.info("Waiting for MQTT connection...")
        sleep(1)
    logger.info("MQTT connection established.")

    if platform_id is None:
        sleep(DISCOVERY_TIME_S)  # the configurations are retained and arrive right after subscribing
        platforms = mqtt_client.found_platforms()
        if not platforms:
            print(f"No MOSP found on the broker {remote_config.mqtt_host}:{remote_config.mqtt_port}.")
            mqtt_client.disconnect()
            sys.exit(1)
        platform_id = select_platform(platforms)
        if platform_id is None:
            mqtt_client.disconnect()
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
        mqtt_client.subscribe(topic)

    # sign of life for the safety node: if it stops (e.g. the CLI crashes), the platform is stopped
    operator_id = mqtt_client.operator_id
    stop_heartbeat = threading.Event()

    def send_heartbeat(active: bool) -> None:
        heartbeat = mqqtd.Heartbeat(timestamp=utils.get_current_timestamp(), client_id=operator_id, active=active)
        mqtt_client.publish(topics.HEARTBEAT, heartbeat)

    def heartbeat_loop() -> None:
        while not stop_heartbeat.wait(HEARTBEAT_INTERVAL_S):
            send_heartbeat(True)

    send_heartbeat(True)
    threading.Thread(target=heartbeat_loop, daemon=True).start()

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
        elif cmds[0] == "l":
            pwm = int(cmds[1])
            logger.info(f"Publishing command left motor {pwm}")
            cmd = mqqtd.MotorCommand(timestamp=utils.get_current_timestamp(), pwm=pwm)
            mqtt_client.publish(topics.MOTOR_LEFT, cmd)
        elif cmds[0] == "r":
            pwm = int(cmds[1])
            logger.info(f"Publishing command right motor {pwm}")
            cmd = mqqtd.MotorCommand(timestamp=utils.get_current_timestamp(), pwm=pwm)
            mqtt_client.publish(topics.MOTOR_RIGHT, cmd)
        elif cmds[0] in ("s", "f"):
            active = cmds[0] == "s"
            request = mqqtd.EmergencyStopCommand(
                timestamp=utils.get_current_timestamp(), reason="manual" if active else "manual_release", active=active
            )
            mqtt_client.publish(topics.EMERGENCY_STOP, request)

    logger.info("Exiting remote controller...")
    stop_heartbeat.set()
    send_heartbeat(False)  # sign off: no emergency stop
    mqtt_client.disconnect()


def cli():
    """Entry point of the command `mosp-remote-cli` (see [project.scripts] in pyproject.toml)."""
    parser = argparse.ArgumentParser(description="MOSP remote command line (send motor commands, show sensor data)")
    parser.add_argument(
        "--loglevel", type=str, default="DEBUG", help="Logging level (e.g., DEBUG, INFO, WARNING, ERROR)"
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
