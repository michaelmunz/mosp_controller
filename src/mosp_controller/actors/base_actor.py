# protocol for a base actor

import typing
from abc import ABC, abstractmethod
from ..mqtt.mqtt_data import ControlCommand
from ..mqtt.mqtt_client import BasicMQTTClient
from ..mqtt.mqtt_data import MQTTData

from ..serial_interface.serial_interface import SerialInterface
import mosp_controller.utils as utils

        

class Actor(ABC):    
    def __init__(self, serial_interface: SerialInterface, client_id: str, topics_to_subscribe: typing.List[str]):
        self.serial_interface = serial_interface        
        self.mqtt_client = MQTTActorClient(self, client_id, topics_to_subscribe)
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
            

    
    

    
class MQTTActorClient(BasicMQTTClient):
    def __init__(self, actor: Actor, client_id: str, topics_to_subscribe: typing.List[str]):
        super().__init__(client_id, topics_to_subscribe)
        self.actor = actor
        self.logger = utils.get_logger(self, client_id)



    def on_mqtt_data(self, data: MQTTData, topic: str) -> None:
        """ The callback for when a message (command) is received from the broker"""
        self.logger.debug(f"Received MQTT message: {data} from topic {topic}.")

        if not isinstance(data, ControlCommand):
            self.logger.debug("Received message is not a ControlCommand. Ignoring.")
            return 
        command = typing.cast(ControlCommand, data)
        handleded = self.actor.on_command(command)
        if handleded:
            self.logger.debug("Command was handled by the actor.")            
        else:
            self.logger.debug("Command was NOT handled by the actor.")            