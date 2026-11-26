import argparse
import logging
from time import sleep
import typing

from mosp_controller import utils
from mosp_controller.mqtt.mqtt_client import BasicMQTTClient
import mosp_controller.mqtt.mqtt_data as mqqtd
from mosp_controller import config as config




class MQTTControlClient(BasicMQTTClient):
    def __init__(self, client_id: str, topics_to_subscribe: typing.List[str]):
        super().__init__(client_id, topics_to_subscribe)
        self.logger = utils.get_logger(self, client_id)



    def on_mqtt_data(self, data: mqqtd.MQTTData, topic: str) -> None:
        """ The callback for when a message (command) is received from the broker"""
        
        if not isinstance(data, mqqtd.SensorData):
            self.logger.debug("Received message is not a SensorData. Ignoring.")
            return 
        data = typing.cast(mqqtd.SensorData, data)
        self.logger.debug(f"Received sensor data: {data.message_type} with timestamp {data.timestamp} from topic {topic}")
        

def main(loglevel, config_filename: str = config.REMOTE_CONFIG_FILE):
    logging.basicConfig(level=loglevel)    
    logger = logging.getLogger(__name__)
    

    config.Configuration.load_from_file(config_filename)
    
    logger.debug("Starting remote controller...")
    
    topics_to_subscribe = [
        #"sensors/odometry/imu",
        "sensors/rotations/rotations_left",
        "sensors/rotations/rotations_right",
        #"sensors/distance/ir_distance",
        #"sensors/distance/ultrasonic"        
    ]
    
    mqtt_client = MQTTControlClient(client_id="RemoteController", topics_to_subscribe=topics_to_subscribe)
    
    
    while(not mqtt_client.is_connected()):
        logger.info("Waiting for MQTT connection...")
        sleep(1)
        
    logger.info("MQTT connection established. Remote controller is now receiving sensor data...")
    
    
    
    
    
    do_loop = True
    while(do_loop):
        # read commands from keyboard input until 'x' is entered, and publish them to the MQTT broker
        in_str = input("Enter a command (or 'x' to exit): ").lower()
        if in_str =="":
            continue
        
         
        cmds = in_str.split()
        
        
        if cmds[0] == '?':
            print("Available commands:")
            print("  l <pwm> - Set left motor PWM value")
            print("  r <pwm> - Set right motor PWM value")
            print("  x - Exit the remote controller")
        elif cmds[0] == 'x':
            logger.info("Exit command received. Stopping remote controller...")
            do_loop = False
        elif cmds[0] == 'l':
            pwm = int(cmds[1]) 
            logger.info(f"Publishing command left motor {pwm}")
            cmd = mqqtd.MotorCommand(timestamp=utils.get_current_timestamp(), pwm=pwm)
            mqtt_client.publish("commands/motor/motor_left", cmd)            
        elif cmds[0] == 'r':
            pwm = int(cmds[1])
            logger.info(f"Publishing command right motor {pwm}")
            cmd = mqqtd.MotorCommand(timestamp=utils.get_current_timestamp(), pwm=pwm)
            mqtt_client.publish("commands/motor/motor_right", cmd)            
            
        
            
            
    logger.info("Exiting remote controller...")
    mqtt_client.client.loop_stop()
    mqtt_client.client.disconnect()
            
    

                            

def cli():
    """Entry point of the command `mosp-remote-cli` (see [project.scripts] in pyproject.toml)."""
    parser = argparse.ArgumentParser(description="MOSP remote command line (send motor commands, show sensor data)")
    parser.add_argument('--loglevel', type=str, default='DEBUG', help='Logging level (e.g., DEBUG, INFO, WARNING, ERROR)')
    parser.add_argument('--config', type=str, default=config.REMOTE_CONFIG_FILE, help='Path to the MQTT config INI file')

    args = parser.parse_args()
    loglevel = getattr(logging, args.loglevel.upper())
    main(loglevel=loglevel, config_filename=args.config)


if __name__ == "__main__":
    cli()
