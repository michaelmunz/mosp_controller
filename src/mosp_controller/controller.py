import logging
import typing

from mosp_controller.mqtt.mqtt_client import BasicMQTTClient
from mosp_controller.mqtt.mqtt_data import PlatformFrequencyCommand, MQTTData
import mosp_controller.utils as utils

class Controller(BasicMQTTClient):
    def __init__(self, client_id: str, topics_to_subscribe: typing.List[str]= []):
        super().__init__(client_id, topics_to_subscribe)
        self.logger = utils.get_logger(self)
                
    def on_mqtt_data(self, data: MQTTData) -> None:
        """ The callback for when a message (command) is received from the broker"""
        self.logger.debug(f"Received: {data.classname}")
        # we can ignore any received messages in the controller for now, since the controller is only used to send commands to the platform.
        return 
        
    def set_platform_frequency(self, frequency: int) -> None:
        """Set the platform frequency by sending a command via MQTT"""
        # create a command object (e.g., PlatformFrequencyCommand) and publish it to the appropriate MQTT topic
        # get current timestamp in milliseconds       
        
        timestamp = utils.get_current_timestamp()
        
        command = PlatformFrequencyCommand(timestamp=timestamp, frequency=frequency)
        self.logger.debug(f"Setting platform frequency command: {frequency} Hz")
        
        self.publish('/commands/platform/frequency', command, retain=True)
        
        