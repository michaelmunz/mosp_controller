import configparser


global CONFIG 
CONFIG = None


class Configuration:
    
    serial_port: str |None
    baud_rate: int
    mqtt_host: str
    mqtt_port: int
    
    
    @staticmethod
    def load_from_file(filename: str):
        global CONFIG    
        CONFIG = Configuration(filename)
        return CONFIG
    
    
    def __init__(self, filename: str):
        self.config_filename = filename
        
        global CONFIG
        CONFIG = self
        
        # read configuration from file (e.g., JSON, YAML, etc.)
        config = configparser.ConfigParser()
        config.read(filename)
        
        
        self.serial_port = config["SERIAL"]["port"]  
        self.baud_rate = int(config["SERIAL"]["baud_rate"])  
        self.mqtt_host = config["MQTT"]["host"]
        self.mqtt_port = int(config["MQTT"]["port"])
        
        