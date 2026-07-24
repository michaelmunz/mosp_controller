import typing
import utils
from mqtt.mqtt_client import BasicMQTTClient
from mqtt.mqtt_data import MQTTData

from mosp_controller.mqtt.mqtt_data import ControlCommand


class ObstacleAvoidance(BasicMQTTClient):
    def __init__(self, client_id: str, topics_to_subscribe: typing.List[str]):
        super().__init__(client_id, topics_to_subscribe)
        self.logger = utils.get_logger(self, client_id)

    def on_mqtt_data(self, data: MQTTData, topic: str) -> None:
        """ The callback for when a message (command) is received from the broker"""
        
        if not isinstance(data, ControlCommand):
            self.logger.debug("Received message is not a ControlCommand. Ignoring.")
            return 
        command = typing.cast(ControlCommand, data)
        self.logger.debug(f"Received control command: {command.classname} with timestamp {command.timestamp} from topic {topic}")