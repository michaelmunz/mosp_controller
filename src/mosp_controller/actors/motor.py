import typing
from ..mqtt.mqtt_data import ControlCommand, EmergencyStopCommand, MotorCommand
from ..actors.base_actor import Actor
from .. import utils as utils
from ..serial_interface.serial_interface import SerialInterface

class MotorActor(Actor):
    def __init__(self, serial_interface: SerialInterface, code: int, client_id: str, command_topic: str):
        super().__init__(serial_interface, client_id, topics_to_subscribe=[command_topic])        
        self.code = code
        self.logger = utils.get_logger(self)
        self.is_emergency_stop_active = False  # Flag to indicate if emergency stop is active
    
    def on_command(self, command: ControlCommand) -> bool: 
        if isinstance(command, MotorCommand) == True:
            if self.is_emergency_stop_active:
                self.logger.warning("Emergency stop is active. Ignoring motor command.")
                return True  # Return True to indicate that the command was handled, even if ignored.
            command = typing.cast(MotorCommand, command)
            self.logger.debug(f"Received MotorCommand: {command.pwm}")
            self._handle_motor_command(command)        
            return True
        
        elif isinstance(command, EmergencyStopCommand) == True:
            command = typing.cast(EmergencyStopCommand, command)
            
            self.logger.debug(f"Received EmergencyStopCommand: reason={command.reason}, active: {command.active}")
            if command.active:            
                self._handle_motor_command(MotorCommand(timestamp=utils.get_current_timestamp(), pwm=0))
                self._handle_motor_command(MotorCommand(timestamp=utils.get_current_timestamp(), pwm=0))
                self.is_emergency_stop_active = True
            else:
                self.is_emergency_stop_active = False
            
            return True
        else:
            return False
        
        
    def _handle_motor_command(self, command: MotorCommand) -> None:
        """Send the motor command to the device via serial interface."""
        # convert the command to bytes (e.g., using cobs encoding)            
        byte_data = MotorCommand.to_bytes(command, code=self.code)
        
        # send the command to the device via serial interface
        self.send_to_serial(byte_data)            
        
            
            
    # write initial command to device (if needed)
    #serial.write(b"\x02\x63\x02\x28\x02\x8B\x00")
