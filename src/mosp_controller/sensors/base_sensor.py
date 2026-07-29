# base class for Sensor


from .. import utils as utils
import typing
from ..mqtt.mqtt_data import MQTTData
from abc import ABC, abstractmethod
from ..mqtt.mqtt_client import BasicMQTTClient
from ..mqtt.mqtt_data import MQTTData

from ..serial_interface.serial_interface import SerialInterface



class Sensor(ABC):
    def __init__(self, serial_interface: SerialInterface, client_id: str, code: int, topics_to_subscribe: typing.List[str] = []):
        self.serial_interface = serial_interface        
        self.code = code
        self.mqtt_publisher = SensorPublisher(self, client_id, topics_to_subscribe)
        self.serial_interface.register_client(self, code)
        
           
    @abstractmethod
    def on_serial_data(self, decoded: bytes) -> bool:
        """Handle incoming serial data. Return True if the data was handled, False otherwise."""
        pass
    
    def get_client_id(self) -> str:
        return self.mqtt_publisher.client_id


    @abstractmethod
    def get_topic(self) -> str:
        """Return the MQTT topic for this sensor."""
        pass


class SensorPublisher(BasicMQTTClient):
    def __init__(self, sensor: Sensor, client_id: str, topics_to_subscribe: typing.List[str] = []):
        super().__init__(client_id, topics_to_subscribe)                
        self.sensor = sensor
        
        
    def on_mqtt_data(self, data: MQTTData, topic: str) -> None:
        """ The callback for when a message is received from the broker"""
        """ Normally, sensors should not receive commands, so we can just ignore any received messages."""        
        self.logger.debug(f"Received MQTT message: {data} from topic {topic}. Ignoring since this is a sensor.")
        