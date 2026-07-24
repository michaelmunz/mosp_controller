from typing import Protocol

from pydantic import typing

from ..mqtt.mqtt_data import ControlCommand, MQTTData
from ..mqtt.mqtt_client import BasicMQTTClient
from ..mqtt.mqtt_data import ControlCommand
import mosp_controller.utils as utils


class CommandReceiver(Protocol):
    
    def on_command(self, command: ControlCommand) -> bool:
        """Handle incoming control command by writing to serial interface. 
        @return True if the command was handled, False otherwise."""
        ...


    
class MQTTCommandClient(BasicMQTTClient):
    def __init__(self, command_receiver: CommandReceiver, client_id: str, topics_to_subscribe: typing.List[str]):
        super().__init__(client_id, topics_to_subscribe)
        self.command_receiver = command_receiver
        self.logger = utils.get_logger(self, client_id)



    def on_mqtt_data(self, data: MQTTData, topic: str) -> None:
        """ The callback for when a message (command) is received from the broker"""
        self.logger.debug(f"Received MQTT message: {data} from topic {topic}.")

        if not isinstance(data, ControlCommand):
            self.logger.debug("Received message is not a ControlCommand. Ignoring.")
            return 
        command = typing.cast(ControlCommand, data)
        handleded = self.command_receiver.on_command(command)
        if handleded:
            self.logger.debug("Command was handled by the command receiver.")            
        else:
            self.logger.debug("Command was NOT handled by the command receiver.")            