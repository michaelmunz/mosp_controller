import configparser
import os


global CONFIG
CONFIG = None

# default configuration files, located next to this module
CONFIG_DIR = os.path.dirname(os.path.abspath(__file__))
PLATFORM_CONFIG_FILE = os.path.join(CONFIG_DIR, "config.ini")         # controller on the Raspberry Pi
REMOTE_CONFIG_FILE = os.path.join(CONFIG_DIR, "config_remote.ini")    # GUI / CLI on the PC


class Configuration:
    
    serial_port: str |None
    baud_rate: int |None
    mqtt_host: str |None
    mqtt_port: int |None   
    tof_to_cm_scaling: int 
    max_pwm: int 
    wheel_base_mm: int
    wheel_diameter_mm: int
     
    
    def __init__(self, filename: str):
        self.config_filename = filename
        
        global CONFIG
        CONFIG = self
        
        # configparser silently ignores missing files, which leads to confusing errors later on
        if not os.path.isfile(filename):
            hint = ""
            if os.path.abspath(filename) == REMOTE_CONFIG_FILE:
                hint = " Copy config_remote_example.ini to config_remote.ini and set the IP address of the Raspberry Pi."
            raise FileNotFoundError(f"Configuration file not found: {filename}.{hint}")

        # read configuration from file (e.g., JSON, YAML, etc.)
        config = configparser.ConfigParser()
        config.read(filename)
        
        
        self.serial_port = config.get("SERIAL", "port", fallback=None)
        self.baud_rate = config.getint("SERIAL", "baud_rate", fallback=None)
        self.mqtt_host = config.get("MQTT", "host", fallback=None)
        self.mqtt_port = config.getint("MQTT", "port", fallback=None)
        self.tof_to_cm_scaling = config.getint("SENSORS", "tof_to_cm_scaling", fallback=0)  
        self.max_pwm = config.getint("PLATFORM", "max_pwm", fallback=0)
        self.wheel_base_mm = config.getint("PLATFORM", "wheel_base_mm", fallback=0)
        self.wheel_diameter_mm = config.getint("PLATFORM", "wheel_diameter_mm", fallback=0) 

        
    @staticmethod
    def load_from_file(filename: str):
        global CONFIG    
        CONFIG = Configuration(filename)
        return CONFIG

    