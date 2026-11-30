import configparser
import os
from typing import List, Optional

from .platform_id import validate_platform_id


global CONFIG
CONFIG = None

# default configuration files, located in the subdirectory cfg of this package
CONFIG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cfg")
PLATFORM_CONFIG_FILE = os.path.join(CONFIG_DIR, "config.ini")  # controller on the Raspberry Pi
REMOTE_CONFIG_FILE = os.path.join(CONFIG_DIR, "config_remote.ini")  # GUI / CLI on the PC
# local settings of the Raspberry Pi (e.g. platform_id), written by setup_local.sh and ignored by git.
# Values in this file override the ones in config.ini.
LOCAL_CONFIG_FILE = os.path.join(CONFIG_DIR, "config_local.ini")


class ConfigurationError(ValueError):
    """Raised if a required configuration entry is missing or invalid."""


def _check_file_exists(filename: str) -> None:
    # configparser silently ignores missing files, which leads to confusing errors later on
    if not os.path.isfile(filename):
        hint = ""
        if os.path.abspath(filename) == REMOTE_CONFIG_FILE:
            hint = " Copy config_remote_example.ini to config_remote.ini and set the IP address of the Raspberry Pi."
        raise FileNotFoundError(f"Configuration file not found: {filename}.{hint}")


class Configuration:
    """Configuration of the controller on the Raspberry Pi (config.ini + config_local.ini).

    The loaded configuration is available as global config.CONFIG.
    """

    platform_id: str
    serial_port: str | None
    baud_rate: int | None
    mqtt_host: str | None
    mqtt_port: int | None
    tof_to_cm_scaling: int
    max_pwm: int
    wheel_base_mm: int
    wheel_diameter_mm: int
    max_wheel_rpm: int
    nodes: List[str]

    def __init__(self, filename: str, local_filename: Optional[str] = None):
        """Read the configuration from filename and, if it exists, from local_filename.

        Values in local_filename override the ones in filename.
        """
        self.config_filename = filename

        _check_file_exists(filename)

        files: List[str] = [filename]
        if local_filename is not None and os.path.isfile(local_filename):
            files.append(local_filename)

        config = configparser.ConfigParser()
        config.read(files)

        self.platform_id = self._read_platform_id(config, files)
        self.serial_port = config.get("SERIAL", "port", fallback=None)
        self.baud_rate = config.getint("SERIAL", "baud_rate", fallback=None)
        self.mqtt_host = config.get("MQTT", "host", fallback=None)
        self.mqtt_port = config.getint("MQTT", "port", fallback=None)
        # time of flight of the ultrasonic signal per cm distance (there and back) in us
        self.tof_to_cm_scaling = config.getint("SENSORS", "tof_to_cm_scaling", fallback=58)
        self.max_pwm = config.getint("PLATFORM", "max_pwm", fallback=127)
        if not 1 <= self.max_pwm <= 127:
            # 127 is the largest PWM of the serial protocol, see MotorCommand.MAX_PWM
            raise ConfigurationError(f"[PLATFORM] max_pwm must be 1 .. 127, is {self.max_pwm} (in {filename})")
        self.wheel_base_mm = config.getint("PLATFORM", "wheel_base_mm", fallback=0)
        self.wheel_diameter_mm = config.getint("PLATFORM", "wheel_diameter_mm", fallback=0)
        # revolutions per minute of a wheel at max_pwm (measured), see DriveNode
        self.max_wheel_rpm = config.getint("PLATFORM", "max_wheel_rpm", fallback=200)
        if self.max_wheel_rpm <= 0:
            raise ConfigurationError(f"[PLATFORM] max_wheel_rpm must be > 0, is {self.max_wheel_rpm} (in {filename})")
        # nodes started by the controller, comma separated
        nodes = config.get("NODES", "run", fallback="obstacle_detector, obstacle_avoidance")
        self.nodes = [name.strip() for name in nodes.split(",") if name.strip()]

        global CONFIG
        CONFIG = self

    @staticmethod
    def _read_platform_id(config: configparser.ConfigParser, files: List[str]) -> str:
        """Read the required entry platform_id from section [MOSP]."""
        platform_id = config.get("MOSP", "platform_id", fallback="").strip()
        if not platform_id:
            raise ConfigurationError(
                f"Missing entry 'platform_id' in section [MOSP] of {', '.join(files)}. "
                "On the Raspberry Pi run ./setup_local.sh."
            )
        try:
            return validate_platform_id(platform_id)
        except ValueError as e:
            raise ConfigurationError(f"{e} (in {', '.join(files)})") from e

    @staticmethod
    def load_from_file(filename: str, local_filename: Optional[str] = None) -> "Configuration":
        global CONFIG
        CONFIG = Configuration(filename, local_filename)
        return CONFIG


class RemoteConfiguration:
    """Configuration of the remote GUI / CLI on the PC (config_remote.ini).

    Contains only the connection to the MQTT broker. Everything about the MOSP itself
    (platform id, max_pwm, ...) is published by the platform on mosp/<platform_id>/state/configuration.
    """

    mqtt_host: str
    mqtt_port: int

    def __init__(self, filename: str):
        self.config_filename = filename
        _check_file_exists(filename)

        config = configparser.ConfigParser()
        config.read(filename)

        self.mqtt_host = config.get("MQTT", "host", fallback="").strip()
        self.mqtt_port = config.getint("MQTT", "port", fallback=1883)
        if not self.mqtt_host or "<" in self.mqtt_host:
            raise ConfigurationError(
                f"Missing entry 'host' in section [MQTT] of {filename}: set it to the IP address of the Raspberry Pi."
            )
