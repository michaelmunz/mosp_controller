import typing
from ..mqtt.mqtt_data import AutonomousModeCommand, ControlCommand, MotorCommand, PlatformFrequencyCommand, PlatformKinematicCommand, PlatformKinematicCommand
from ..actors.base_actor import Actor
from .. import utils as utils
from ..serial_interface.serial_interface import SerialInterface

class PlatformActor(Actor):
    """Actor class for controlling a platform device via MQTT and serial interface.Acceps basic commands to set the platform frequency.
    Additionally, we can control the kinematic model of the platform (two wheel differential drive) by sending commands to the two motors. The platform actor will then convert these commands into motor commands and send them to the respective motor actors. This allows for coordinated control of the platform's movement based on high-level commands, while still leveraging the existing motor actors for low-level motor control.
    """
    def __init__(self, serial_interface: SerialInterface, code: int, client_id: str):
        super().__init__(serial_interface, client_id, topics_to_subscribe=[f"commands/general/{client_id}"])        
        self.code = code
        # self.mode = AutonomousModeCommand.MANUAL_MODE  # default mode is manual
        self.logger = utils.get_logger(self)
        
        
    def _set_mode(self, mode: int) -> None:
        """Set the autonomous mode of the platform."""
        if mode in [AutonomousModeCommand.MANUAL_MODE, AutonomousModeCommand.FULL_AUTONOMOUS_MODE, AutonomousModeCommand.AVOID_OBSTACLES_MODE]:
            if mode == AutonomousModeCommand.FULL_AUTONOMOUS_MODE:
                self.logger.warning("Platform does not yet support FULL AUTONOMOUS MODE. Mode not changed.")
            else:
                self.mode = mode
                self.logger.info(f"Platform mode set to: {mode}")
        else:
            self.logger.warning(f"Invalid mode: {mode}. Mode not changed.")
    
    def on_command(self, command: ControlCommand) -> bool: 
        if isinstance(command, PlatformFrequencyCommand) == True:
            command = typing.cast(PlatformFrequencyCommand, command)
            self.logger.debug(f"Received PlatformFrequencyCommand: {command.frequency} Hz")
            
            # convert the command to bytes (e.g., using cobs encoding)            
            byte_data = PlatformFrequencyCommand.to_bytes(command, code=self.code)
            
            # send the command to the device via serial interface
            self.send_to_serial(byte_data)            
                    
            return True
        elif isinstance(command, PlatformKinematicCommand) == True:
            command = typing.cast(PlatformKinematicCommand, command)
            self.logger.debug(f"Received PlatformKinematicCommand: velocity={command.velocity}, angular_velocity={command.angular_velocity}")
            
            self.handle_kinematic_command(command) 
                    
            return True
        
        elif isinstance(command, AutonomousModeCommand) == True:
            command = typing.cast(AutonomousModeCommand, command)
            self.logger.debug(f"Received AutonomousModeCommand: mode={command.mode}")
            
            self._set_mode(command.mode)  
                    
            return True
        
        else:
            return False
        
        
    
        
    def handle_kinematic_command(self, command: PlatformKinematicCommand) -> None:
        """Convert the kinematic command into motor commands and send them to the respective motor actors."""
        
        # Assuming a simple two-wheel differential drive model
        WHEEL_BASE = 0.135  # distance between the two wheels in meters 
        MAX_PWM = 255  # maximum PWM value 

        # Calculate PWM values for each motor
        left_motor_pwm = int((command.velocity - (command.angular_velocity * WHEEL_BASE / 2)) * 100)  
        right_motor_pwm = int((command.velocity + (command.angular_velocity * WHEEL_BASE / 2)) * 100)  

        # Limit PWM values to the maximum
        left_motor_pwm = max(0, min(MAX_PWM, left_motor_pwm))
        right_motor_pwm = max(0, min(MAX_PWM, right_motor_pwm))

        # Now send these commands to the respective motor actors via MQTT
        self.publish(f"commands/motor/left_motor", MotorCommand(timestamp=utils.get_current_timestamp(), pwm=left_motor_pwm))
        self.publish(f"commands/motor/right_motor", MotorCommand(timestamp=utils.get_current_timestamp(), pwm=right_motor_pwm))
            
            
    # write initial command to device (if needed)
    #serial.write(b"\x02\x63\x02\x28\x02\x8B\x00")
