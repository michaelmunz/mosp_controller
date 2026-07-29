import configparser


global CONFIG 
CONFIG = None


class Configuration:
    
    serial_port: str |None
    baud_rate: int |None
    mqtt_host: str |None
    mqtt_port: int |None   
    tof_to_mm_scaling: int 
    max_pwm: int | None
     
    
    def __init__(self, filename: str):
        self.config_filename = filename
        
        global CONFIG
        CONFIG = self
        
        # read configuration from file (e.g., JSON, YAML, etc.)
        config = configparser.ConfigParser()
        config.read(filename)
        
        
        self.serial_port = config.get("SERIAL", "port", fallback=None)
        self.baud_rate = config.getint("SERIAL", "baud_rate", fallback=None)
        self.mqtt_host = config.get("MQTT", "host", fallback=None)
        self.mqtt_port = config.getint("MQTT", "port", fallback=None)
        self.tof_to_mm_scaling = config.getint("SENSORS", "tof_to_mm_scaling", fallback=580)  
        self.max_pwm = config.getint("MOTOR", "max_pwm", fallback=100)  
        
        

        
    @staticmethod
    def load_from_file(filename: str):
        global CONFIG    
        CONFIG = Configuration(filename)
        return CONFIG

    