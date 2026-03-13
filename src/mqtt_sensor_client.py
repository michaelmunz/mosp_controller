from time import sleep
import paho.mqtt.client as mqtt
from data import SensorData
import logging
from data import MQTTData

import data
from sensors import sensor


class MQTTSensorClient:
    def __init__(self, client_id: str):
        self.client_id = client_id
        self.client = mqtt.Client(client_id=client_id, callback_api_version=mqtt.CallbackAPIVersion.VERSION2)
        self.client.on_connect = self.on_connect
        self.client.on_message = self.on_message

        host = "localhost"
        port = 1883
        # below keep_alive might be considered a bit too long.
        keepalive = 60
        self.client.connect(host, port, keepalive)
                
        self.client.loop_start()


    def subscribe_topic(self, topic):
        self.client.subscribe(topic)
        
    # The callback for when the client receives a CONNACK response from the server.
    def on_connect(self, client, userdata, flags, reason_code, properties):
        logging.debug(f"Connected with result code {reason_code}")
        # Subscribing in on_connect() means that if we lose the connection and
        # reconnect then subscriptions will be renewed.
                
        #client.subscribe("$SYS/#")

    # The callback for when a message (command) is received from the broker
    def on_message(self, client, userdata, msg):
        logging.debug(f"Received: {msg.topic} {msg.payload}")
        command: MQTTData.ControlCommand = (MQTTData.ControlCommand) MQTTData.from_json(msg.payload)
        sensor.on_command(command)
        
        
    def publish(self, topic, data):
        payload = data.to_json()
        self.client.publish(topic, payload)






    
