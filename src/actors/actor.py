# protocol for a base actor

from typing import Protocol
from data import MQTTData

class Actor(Protocol):
    def __init__(self, serial_interface):
        ...
        
    def on_command(self, command: MQTTData) -> bool:
        ...
        
    def get_mqtt_client_id(self):
        ...