from data import MQTTData, PlatformFrequencyCommand
from actors.actor import Actor
from cobs import calculate_checksum, cobs_encode

class PlattformActor(Actor):
    def __init__(self, serial_interface, mqtt_sensor_client):
        self.serial_interface = serial_interface
        self.mqtt_client = mqtt_sensor_client                
        self.serial_interface.register_sensor(self)
        
        self.actor_id_uc = 0x63  # unique ID for this actor
        
    
    def on_command(self, command: MQTTData) -> bool: 
        if isinstance(command, PlatformFrequencyCommand) == True:
            id = self.actor_id_uc
            freq = command.frequency    
            freq_bytes = freq.to_bytes(2, "little", signed=False)
            id_bytes = id.to_bytes(2, "little", signed=False)
            data = bytearray([])
            data.extend(id_bytes)
            data.extend(freq_bytes)
            self.serial_interface.encode_and_write(data)  
                    
            return True
        else:
            return False
            
            
            
    # write initial command to device (if needed)
    #serial.write(b"\x02\x63\x02\x28\x02\x8B\x00")