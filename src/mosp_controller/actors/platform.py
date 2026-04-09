import typing
from ..mqtt.mqtt_data import ControlCommand, PlatformFrequencyCommand
from ..actors.base_actor import Actor
from .. import utils as utils
from ..serial_interface.serial_interface import SerialInterface

class PlatformActor(Actor):
    def __init__(self, serial_interface: SerialInterface, code: int, client_id: str):
        super().__init__(serial_interface, client_id, topics_to_subscribe=[f"commands/general/{client_id}"])        
        self.code = code

        self.logger = utils.get_logger(self)
        
    
    def on_command(self, command: ControlCommand) -> bool: 
        if isinstance(command, PlatformFrequencyCommand) == True:
            command = typing.cast(PlatformFrequencyCommand, command)
            self.logger.debug(f"Received PlatformFrequencyCommand: {command.frequency} Hz")
            
            # convert the command to bytes (e.g., using cobs encoding)            
            byte_data = PlatformFrequencyCommand.to_bytes(command, code=self.code)
            
            # send the command to the device via serial interface
            self.send_to_serial(byte_data)            
                    
            return True
        else:
            return False
        
        
            
            
            
    # write initial command to device (if needed)
    #serial.write(b"\x02\x63\x02\x28\x02\x8B\x00")
