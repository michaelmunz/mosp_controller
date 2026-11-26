from abc import ABC, abstractmethod
from time import sleep
import typing
import paho.mqtt.client as mqtt
from .mqtt_data import MessageDecodeError, MQTTData
import mosp_controller.utils as utils
import mosp_controller.config as config


class BasicMQTTClient(ABC):
    def __init__(self, client_id: str, topics_to_subscribe: typing.List[str] = []):        
        self.client_id = client_id
        self.client = mqtt.Client(client_id=client_id, callback_api_version=mqtt.CallbackAPIVersion.VERSION2) #type: ignore
        self.client.on_connect = self.on_connect        
        self.client.on_message = self.on_message
        
        self.topics_to_subscribe = topics_to_subscribe
        
        self.logger = utils.get_logger(self, client_id)

        # below keep_alive might be considered a bit too long.
        keepalive = 60
        
        
        self.logger.info(f"Connecting to MQTT broker at {config.CONFIG.mqtt_host}:{config.CONFIG.mqtt_port} with client ID '{client_id}'...")
        self.client.connect(config.CONFIG.mqtt_host, config.CONFIG.mqtt_port, keepalive)
        self.client.loop_start()
        
    def get_client_id(self):
        return self.client_id


       
    
    def on_connect(self, client, userdata, flags, reason_code, properties):
        """ The callback for when the client receives a CONNACK response from the server."""
        if reason_code.is_failure:
            self.logger.error(f"Failed to connect to MQTT broker. Reason code: {reason_code}")
            return
        else:
            self.logger.info(f"Connected with result code {reason_code}")
                
        #client.subscribe("$SYS/#")       
        
        # Subscribing in on_connect() means that if we lose the connection and
        # reconnect then subscriptions will be renewed.         
        for topic in self.topics_to_subscribe:
            self.client.subscribe(topic)
        
    def is_connected(self):
        return self.client.is_connected()

    
    def on_message(self, client: typing.Any, userdata: typing.Any, msg: mqtt.MQTTMessage) -> None:
        self.logger.debug(f"Received: {msg.topic} {msg.payload}")
        # A single invalid message must not stop the client: paho re-raises exceptions
        # from callbacks, which would end the network thread of this client.
        try:
            data = MQTTData.from_json(msg.payload)
        except MessageDecodeError as e:
            self.logger.warning(f"Dropping invalid message on topic {msg.topic}: {e}")
            return
        self.on_mqtt_data(data, msg.topic)

    @abstractmethod
    def on_mqtt_data(self, data: MQTTData, topic: str) -> None:
        """Handle incoming MQTT data. This method will be called by on_message after decoding the payload."""
        pass
           
                 
    def publish(self, topic: str, data: MQTTData, retain: bool = False) -> None:
        payload = data.to_json()        
        self.logger.debug(f"Publishing data to topic {topic}: {payload}")
        self.client.publish(topic, payload, retain=retain)


    def disconnect(self) -> None:        
        self.client.loop_stop()
        self.client.disconnect()




