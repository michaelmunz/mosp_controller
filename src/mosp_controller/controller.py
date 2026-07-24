import logging
import typing

from mosp_controller.mqtt.mqtt_client import BasicMQTTClient
from mosp_controller.mqtt.mqtt_data import PlatformFrequencyCommand, MQTTData, MotorCommand
import mosp_controller.utils as utils

class Controller(BasicMQTTClient):
    def __init__(self, topics_to_subscribe: typing.List[str]= []):
        super().__init__("Controller", topics_to_subscribe)
        self.logger = utils.get_logger(self)
                
    def on_mqtt_data(self, data: MQTTData, topic: str) -> None:
        """ The callback for when a message (command) is received from the broker"""
        self.logger.debug(f"Received: {data.classname} from topic {topic}")
        # we can ignore any received messages in the controller for now, since the controller is only used to send commands to the platform.
        return 
        
    def set_platform_frequency(self, frequency: int) -> None:
        """Set the platform frequency by sending a command via MQTT"""
        # create a command object (e.g., PlatformFrequencyCommand) and publish it to the appropriate MQTT topic
        
        command = PlatformFrequencyCommand(timestamp = utils.get_current_timestamp(), frequency=frequency)
        self.logger.debug(f"Setting platform frequency command: {frequency} Hz")
        
        self.publish('commands/platform/frequency', command, retain=True)
        
        
    def set_speed(self, motor_client_id: str, pwm: int) -> None:        
        command = MotorCommand(timestamp = utils.get_current_timestamp(), pwm=pwm)        
        self.publish(f"commands/motor/{motor_client_id}", command)
        
        