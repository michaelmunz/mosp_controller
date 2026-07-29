# protocol for a base actor

import typing
from abc import ABC, abstractmethod
from ..mqtt.mqtt_data import ControlCommand
from ..mqtt.mqtt_command_client import CommandReceiver, MQTTCommandClient


from ..serial_interface.serial_interface import SerialInterface
import mosp_controller.utils as utils

        

class Actor(ABC, CommandReceiver):    
    def __init__(self, serial_interface: SerialInterface, client_id: str, topics_to_subscribe: typing.List[str]):
        self.serial_interface = serial_interface        
        self.mqtt_client = MQTTCommandClient(self, client_id, topics_to_subscribe)
        self.logger = utils.get_logger(self, client_id)
        
        # normally, actors should not receive sensor data, so we do not register them as sensors in the serial interface.
        # NO self.serial_interface.register_sensor(self)
        
        
    def get_client_id(self) -> str:
        return self.mqtt_client.client_id
       
    @abstractmethod
    def on_command(self, command: ControlCommand) -> bool:
        """Handle incoming control command by writing to serial interface. 
        @return True if the command was handled, False otherwise."""
        pass
    
    
    def send_to_serial(self, byte_data: bytes) -> None:
        """Write raw byte data to the serial interface."""
        self.serial_interface.encode_and_write(byte_data)  
            

    def get_command_topics(self) -> typing.List[str]:
        """Return the list of MQTT topics this actor is subscribed to."""
        return self.mqtt_client.topics_to_subscribe
    
    
    
