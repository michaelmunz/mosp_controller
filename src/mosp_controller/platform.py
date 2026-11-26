import typing

from .obstacle_detector import ObstacleDetector

from .obstacle_avoidance import ObstacleAvoidance
from .mqtt.mqtt_data import AutonomousModeCommand, ControlCommand, MotorCommand, PlatformFrequencyCommand, PlatformKinematicCommand, EmergencyStopCommand
from .mqtt.mqtt_command_client import MQTTCommandClient
from . import utils as utils
from .serial_interface.serial_interface import SerialInterface
from . import config
from .topics import Topics
class Platform():
    """ class for controlling a platform device via MQTT and serial interface.Accepts basic commands to set the platform frequency.
    Additionally, we can control the kinematic model of the platform (two wheel differential drive) by sending commands to the two motors. The platform actor will then convert these commands into motor commands and send them to the respective motor actors. This allows for coordinated control of the platform's movement based on high-level commands, while still leveraging the existing motor actors for low-level motor control.
    """
    def __init__(self, serial_interface: SerialInterface, code: int, client_id: str, topics: Topics):         
        self.topics = topics
        self.command_client = MQTTCommandClient(self, client_id=client_id, topics_to_subscribe=[topics.ALL_PLATFORM_COMMANDS])        
        self.serial_interface = serial_interface
        self.code = code
        
        self.logger = utils.get_logger(self)
        self.obstacle_avoidance = ObstacleAvoidance(client_id="obstacle_avoidance", topics=topics)
        self.obstacle_detector = ObstacleDetector(client_id="obstacle_detector", topics=topics)
        
        self._set_mode(AutonomousModeCommand.MANUAL_MODE)
        
        
    def is_connected(self) -> bool:
        """Check if the platform is connected to the broker."""
        return self.command_client.is_connected()
    
    def get_client_id(self) -> str:
        return self.command_client.client_id
        
    def _set_mode(self, mode: int) -> None:
        """Set the autonomous mode of the platform."""
        if mode in [AutonomousModeCommand.MANUAL_MODE, AutonomousModeCommand.FULL_AUTONOMOUS_MODE, AutonomousModeCommand.AVOID_OBSTACLES_MODE]:
            if mode == AutonomousModeCommand.FULL_AUTONOMOUS_MODE:
                self.logger.warning("Platform does not yet support FULL AUTONOMOUS MODE. Mode not changed.")
            else:
                self.mode = mode                
                self.logger.info(f"Platform mode set to: {mode}")
            if mode == AutonomousModeCommand.AVOID_OBSTACLES_MODE:
                self.obstacle_avoidance.enable(True)
            else:
                self.obstacle_avoidance.enable(False)
        else:
            self.logger.warning(f"Invalid mode: {mode}. Mode not changed.")
    
    def on_command(self, command: ControlCommand) -> bool: 
        if isinstance(command, PlatformFrequencyCommand):
            command = typing.cast(PlatformFrequencyCommand, command)
            self.logger.debug(f"Received PlatformFrequencyCommand: {command.frequency} Hz")
            
            # convert the command to bytes (e.g., using cobs encoding)            
            byte_data = PlatformFrequencyCommand.to_bytes(command, code=self.code)
            
            # send the command to the device via serial interface
            self.send_to_serial(byte_data)            
                    
            return True
        elif isinstance(command, PlatformKinematicCommand):
            command = typing.cast(PlatformKinematicCommand, command)
            self.logger.debug(f"Received PlatformKinematicCommand: velocity={command.velocity}, angular_velocity={command.angular_velocity}")
            
            self.handle_kinematic_command(command) 
                    
            return True
        
        
        elif isinstance(command, AutonomousModeCommand):
            command = typing.cast(AutonomousModeCommand, command)
            self.logger.debug(f"Received AutonomousModeCommand: mode={command.mode}")
            
            self._set_mode(command.mode)  
                    
            return True
        
        elif isinstance(command, EmergencyStopCommand):
            command = typing.cast(EmergencyStopCommand, command)
            
            self.logger.debug(f"Received EmergencyStopCommand: reason={command.reason}, active: {command.active}")
            
            self.command_client.publish(self.topics.MOTOR_LEFT, command)
            self.command_client.publish(self.topics.MOTOR_RIGHT, command)
            
            return True
        else:
            return False
        
    
    def send_to_serial(self, byte_data: bytes) -> None:
        """Write raw byte data to the serial interface."""
        self.serial_interface.encode_and_write(byte_data)  
    
        
    def handle_kinematic_command(self, command: PlatformKinematicCommand) -> None:
        """Convert the kinematic command into motor commands and send them to the respective motor actors."""

        # TODO: this conversion is not correct yet: units are mixed (m/s and mm), max_speed has no
        #  physical meaning and negative PWM values (driving backwards) are clipped to 0.
        #  To be replaced by a tested function inverse_kinematics(v, omega, wheel_radius, wheel_base).

        # v=r/2(wr+wl) = d/2(wr+wl) => wr+wl = 2v/d. 
        # assume mw=wl (straight line) => w = v/d. 
        # convert to PWM: max pwm corresponds to max speed.
        
        max_speed = config.CONFIG.max_pwm * (config.CONFIG.wheel_diameter_mm / 1000) * 4  # in m/s
        if abs(command.velocity) > max_speed:
            command.velocity = max_speed if command.velocity > 0 else -max_speed

        

        # Calculate PWM values for each motor
        motor_pwm_left = int((command.velocity - (command.angular_velocity * config.CONFIG.wheel_base_mm / 2)) * 100)  
        motor_pwm_right = int((command.velocity + (command.angular_velocity * config.CONFIG.wheel_base_mm / 2)) * 100)  

        # Limit PWM values to the maximum
        motor_pwm_left = max(0, min(config.CONFIG.max_pwm, motor_pwm_left))
        motor_pwm_right = max(0, min(config.CONFIG.max_pwm, motor_pwm_right))

        # Now send these commands to the respective motor actors via MQTT
        self.command_client.publish(self.topics.MOTOR_LEFT, MotorCommand(timestamp=utils.get_current_timestamp(), pwm=motor_pwm_left))
        self.command_client.publish(self.topics.MOTOR_RIGHT, MotorCommand(timestamp=utils.get_current_timestamp(), pwm=motor_pwm_right))


    def set_platform_frequency(self, frequency: int) -> None:
        """Set the platform frequency by sending a command via MQTT"""
        # create a command object (e.g., PlatformFrequencyCommand) and publish it to the appropriate MQTT topic
        
        command = PlatformFrequencyCommand(timestamp = utils.get_current_timestamp(), frequency=frequency)
        self.logger.debug(f"Setting platform frequency command: {frequency} Hz")
        
        self.command_client.publish(self.topics.PLATFORM_FREQUENCY, command, retain=True)
        



    # write initial command to device (if needed)
    #serial.write(b"\x02\x63\x02\x28\x02\x8B\x00")
    
    
    
    def get_command_topics(self) -> typing.List[str]:
        """Return the list of MQTT topics this platform is subscribed to."""
        return self.command_client.topics_to_subscribe