from abc import ABC, abstractmethod
import threading
import typing
import paho.mqtt.client as mqtt
from .mqtt_data import MessageDecodeError, MQTTData
import mosp_controller.utils as utils
import mosp_controller.config as config


class BasicMQTTClient(ABC):
    def __init__(
        self,
        client_id: str,
        topics_to_subscribe: typing.Optional[typing.List[str]] = None,
        host: typing.Optional[str] = None,
        port: typing.Optional[int] = None,
        mqtt_client_id: typing.Optional[str] = None,
    ):
        """
        Args:
            client_id: name of the client, e.g. "motor_left"
            topics_to_subscribe: topics subscribed on every (re)connect, see also subscribe()
            host, port: MQTT broker. Default: [MQTT] host and port of the platform configuration.
            mqtt_client_id: client id on the broker. Default: "<robot_id>-<client_id>".
        """
        self.client_id = client_id
        if host is None:
            host = config.CONFIG.mqtt_host
        if port is None:
            port = config.CONFIG.mqtt_port
        if mqtt_client_id is None:
            # client ids must be unique on the broker: two clients with the same id disconnect each other.
            # The robot id makes the ids unique if several MOSPs share one broker.
            mqtt_client_id = f"{config.CONFIG.robot_id}-{client_id}"

        self.client = mqtt.Client(client_id=mqtt_client_id, callback_api_version=mqtt.CallbackAPIVersion.VERSION2) #type: ignore
        self.client.on_connect = self.on_connect        
        self.client.on_message = self.on_message
        
        # own copy: subscribe()/unsubscribe() change the list
        self.topics_to_subscribe: typing.List[str] = list(topics_to_subscribe or [])
        self._topics_lock = threading.Lock()
        
        self.logger = utils.get_logger(self, client_id)

        # below keep_alive might be considered a bit too long.
        keepalive = 60
        
        self.logger.info(f"Connecting to MQTT broker at {host}:{port} with client ID '{mqtt_client_id}'...")
        self.client.connect(host, port, keepalive)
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
        with self._topics_lock:
            topics = list(self.topics_to_subscribe)
        for topic in topics:
            self.client.subscribe(topic)

    def subscribe(self, topic: str) -> None:
        """Subscribe to a topic now and on every reconnect."""
        with self._topics_lock:
            if topic in self.topics_to_subscribe:
                return
            self.topics_to_subscribe.append(topic)
        if self.is_connected():
            self.client.subscribe(topic)

    def unsubscribe(self, topic: str) -> None:
        """Stop receiving messages of a topic subscribed before."""
        with self._topics_lock:
            if topic not in self.topics_to_subscribe:
                return
            self.topics_to_subscribe.remove(topic)
        if self.is_connected():
            self.client.unsubscribe(topic)
        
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
        """Disconnect from the broker.

        disconnect() must come before loop_stop(): the network thread then sends the messages
        published before (e.g. a final motor stop) and the DISCONNECT. In the opposite order
        these messages may be lost.
        """
        self.client.disconnect()
        self.client.loop_stop()




