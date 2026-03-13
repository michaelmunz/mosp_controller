# base class for Sensor


from data import MQTTData
from abc import ABC, abstractmethod
from mqtt_sensor_client import MQTTSensorClient

class Sensor(ABC):
    def __init__(self, serial_interface, client_id):
        self.serial_interface = serial_interface
        self.client_id = client_id
        self.mqtt_client = MQTTSensorClient(client_id)
        self.serial_interface.register_sensor(self)
        
           
    @abstractmethod
    def on_sensor_data(self, code, decoded):
        pass
        
        
      
    