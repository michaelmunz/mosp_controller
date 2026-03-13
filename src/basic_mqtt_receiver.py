import paho.mqtt.client as mqtt
import logging

from data import SensorData, MQTTData, ControlCommand
from typing import cast


class BasicMQTTReceiver:
    
    def __init__(self):
        
        self.client = mqtt.Client(client_id="basic_receiver", callback_api_version=mqtt.CallbackAPIVersion.VERSION2)
        self.client.on_connect = self.on_connect
        self.client.on_message = self.on_message

        host = "localhost"
        port = 1883
        # below keep_alive might be considered a bit too long.
        keepalive = 60
        self.client.connect(host, port, keepalive)
    
    
    # The callback for when the client receives a CONNACK response from the server.
    def on_connect(self, client, userdata, flags, reason_code, properties):
        logging.debug(f"Connected with result code {reason_code}")
        # Subscribing in on_connect() means that if we lose the connection and
        # reconnect then subscriptions will be renewed.

        
        client.subscribe("data/sensor_sim/#")
        client.subscribe("control/#")

    # The callback for when a PUBLISH message is received from the server.
    def on_message(self, client, userdata, msg):
        payload: str = msg.payload.decode('utf-8')
        logging.debug(f"Received: {msg.topic} {payload}")

        mqtt_data = MQTTData.from_json(payload)
        
        if isinstance(mqtt_data, SensorData):
            data: SensorData = cast(SensorData, mqtt_data)
            logging.debug(f">> Sensor data: {data}")
        
        elif isinstance(mqtt_data, ControlCommand):
            ctrl: ControlCommand = cast(ControlCommand, mqtt_data)
            logging.debug(f">> Control command: {ctrl}")
            
            
        else:
            logging.debug(f">>Other MQTT data: {mqtt_data}")




def main() -> None:
    
    logging.debug("Starting basic receiver...")
    mqtt_client = BasicReceiver()
    
    logging.debug("Looping forever...")
    mqtt_client.client.loop_forever()
    
    
if __name__ == "__main__":
    logging.basicConfig(level=logging.DEBUG)
    main()