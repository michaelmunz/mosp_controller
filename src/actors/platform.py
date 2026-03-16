import logging
import typing
from mqtt.mqtt_data import ControlCommand, PlatformFrequencyCommand
from actors.base_actor import Actor
from serial_interface.cobs import calculate_checksum, cobs_encode
import utils

class PlatformActor(Actor):
    def __init__(self, serial_interface):
        super().__init__(serial_interface, 'Platform', topics_to_subscribe=["/commands/platform/frequency"])        
        self.ACTOR_ID_UC = 0x63  # unique ID for this actor
        self.logger = utils.get_logger(self)
        
    
    def on_command(self, command: ControlCommand) -> bool: 
        if isinstance(command, PlatformFrequencyCommand) == True:
            command = typing.cast(PlatformFrequencyCommand, command)
            self.logger.debug(f"Received PlatformFrequencyCommand: {command.frequency} Hz")
            
            # convert the command to bytes (e.g., using cobs encoding)            
            byte_data = PlatformFrequencyCommand.to_bytes(command, id=self.ACTOR_ID_UC)
            
            # send the command to the device via serial interface
            self.send_to_serial(byte_data)            
                    
            return True
        else:
            return False
        
        
            
            
            
    # write initial command to device (if needed)
    #serial.write(b"\x02\x63\x02\x28\x02\x8B\x00")
