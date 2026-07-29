import argparse
import logging
import os
from time import sleep
from typing import List

from mosp_controller.controller import Controller
from mosp_controller.sensors.imu import IMU
from mosp_controller.sensors.ultrasonic import Ultrasonic
from mosp_controller.serial_interface.serial_interface import SerialInterface
import sys
from collections import deque
from mosp_controller.platform import Platform
from mosp_controller.actors.motor import MotorActor
from mosp_controller.sensors.rotations import Rotations
from mosp_controller.sensors.ir_distance import IRDistance

from mosp_controller import config as config
from src.mosp_controller.actors.base_actor import Actor
from src.mosp_controller.mqtt.mqtt_data import MOSPConfiguration
from src.mosp_controller.sensors.base_sensor import Sensor

OS_WINDOWS = False
USE_DOCKERIZED = False


if os.name == 'nt':
    OS_WINDOWS = True
    USE_DOCKERIZED = True
    import docker


def main(loglevel):
    logging.basicConfig(level=loglevel)
    # get filename of current file
    config_filename = os.path.join(os.path.dirname(__file__), "config.ini")
    
    config.Configuration.load_from_file(config_filename)
    
    
    logger = logging.getLogger(__name__)
    logger.debug("Starting main controller...")
    
    path_cwd = os.getcwd()    
    path_cwd = os.path.abspath(path_cwd)
    
    pythonpath =  path_cwd + r"\.env\Scripts\python"
    logger.debug(f"Using python interpreter at {pythonpath}")
    
    
    if OS_WINDOWS:
        logger.debug("Starting the mosquitto broker (if not already running)...")
        # start (dockerized) mosquitto broker
        try:
            client = docker.from_env()
        except docker.errors.DockerException as e:
            logger.error(f"Error initializing Docker client: {e}")
            sys.exit(1)
        # get list of running containers with eclipse-mosquitto as base image
        containers = client.containers.list(filters={'ancestor': 'eclipse-mosquitto', 'status': 'running'})

        logger.debug(f"Found {len(containers)} running broker(s)...")

        # check if broker is already running
        if not containers:
            logger.debug("Starting broker...")
            
            broker = client.containers.run(image="eclipse-mosquitto",
                                volumes=[path_cwd + "/mosquitto/config:/mosquitto/config",
                                        path_cwd + "/mosquitto/data:/mosquitto/data",
                                        path_cwd + "/mosquitto/log:/mosquitto/log"],
                                ports={"1883": 1883},
                                remove=True,
                                stdin_open=False,
                                detach=True,
                                name="mqtt_broker"
                                )
        else:
            logger.debug("Broker is already running...")


    # start serial interface for Raspi UART (GPIO RX/TX)    
    
    if OS_WINDOWS:
        config.CONFIG.serial_port = None # for testing without actual serial device
    
    logger.debug(f"Opening serial interface...")
    serial = SerialInterface(timeout=1)
    
    logger.debug("Creating sensors...")
    
    sensors : List[Sensor] = []
    actors: List[Actor] = []
    
    imu = IMU(serial, sensor_id="imu", code = 0x00B4)
    sensors.append(imu)
    rotations_left = Rotations(serial, sensor_id="rotations_left", code=0x635)
    sensors.append(rotations_left)

    rotations_right = Rotations(serial, sensor_id="rotations_right", code=0x630)
    sensors.append(rotations_right)
    
    
    # ir_distance = IRDistance(serial, sensor_id="ir_distance", code=0x00B5)
    #sensors.append(ir_distance)
    us_distance = Ultrasonic(serial, sensor_id="ultrasonic", code=0x601)    
    sensors.append(us_distance)
    
    platform = Platform(serial, client_id="platform", code=0x063)
    
    
    logger.debug("Creating actors...")   
    
    
    motor_left = MotorActor(serial, client_id="motor_left", code=0x200)
    actors.append(motor_left)
    motor_right = MotorActor(serial, client_id="motor_right", code=0x201)
    actors.append(motor_right)
    
    
    
    
    mosp_configuration: MOSPConfiguration = MOSPConfiguration(
        sensors=[],
        actors=[],
        platform={}
    )
    
    for s in sensors:
        sensor_info = {
            "sensor_id": s.get_client_id(),            
            "topic": s.get_topic(),
            "type": type(s).__name__,
        }
        mosp_configuration.sensors.append(sensor_info)
    
    
    for a in actors:
        actor_info = {
            "actor_id": a.get_client_id(),
            "topics": a.get_command_topics(),
            "type": type(a).__name__,
        }
        mosp_configuration.actors.append(actor_info)
        
        
    mosp_configuration.platform = {
        "client_id": platform.get_client_id(),
        "topics": platform.get_command_topics(),
        "type": type(platform).__name__,     
    }  
    
    
    # publish the configuration to the MQTT topic "configuration"
    
    mqtt_publisher = platform.command_client  # Use the platform's MQTT client to publish the configuration
    logger.debug("Publishing MOSP configuration to MQTT topic 'configuration'...")
    mqtt_publisher.publish("configuration", mosp_configuration)
    
    serial.start_reading()
    
    
    
    
    controller = Controller()
       
    while(not controller.is_connected()):
        logger.debug("Waiting for MQTT connection...")
        sleep(1)
        
    logger.debug("MQTT connection established.")
    
    # always set platform frequency! Otherwise, no sensor data will be received from the platform (IMU, rotations, distance sensors)
    controller.set_platform_frequency(120)    
    
    
    #controller.set_speed(motor_client_id=motor_left.get_client_id(), pwm=0)
    # controller.set_speed(motor_client_id=motor_right.get_client_id(), pwm=0)
    #sleep(1)
    
    
    #controller.set_speed(motor_client_id=motor_left.get_client_id(), pwm=100)
    #sleep(2)
    
    
    #controller.set_speed(motor_client_id=motor_left.get_client_id(), pwm=0)    
    #sleep(1)
    
    # logger.debug("Setting motor speeds...")
    
    # controller.set_speed(motor_client_id=motor_left.get_client_id(), speed=100)
    # controller.set_speed(motor_client_id=motor_right.get_client_id(), speed=100)
       
    # sleep(4)
    
    # logger.debug("Setting motor speeds to zero...")
    
    # controller.set_speed(motor_client_id=motor_left.get_client_id(), speed=0)
    # controller.set_speed(motor_client_id=motor_right.get_client_id(), speed=0)
        
    while(True):
        pass
                            

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument('--loglevel', type=str, default='INFO', help='Logging level (e.g., DEBUG, INFO, WARNING, ERROR)')
    
    args = parser.parse_args()
    loglevel = getattr(logging, args.loglevel.upper())
    main(loglevel=loglevel)
    