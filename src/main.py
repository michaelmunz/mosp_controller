import logging
import os
from time import sleep

import docker
from controller import Controller
from sensors.imu import IMU
from serial_interface.serial_interface import SerialInterface
import sys
from collections import deque
from actors.platform import PlatformActor


def main():
    logging.basicConfig(level=logging.DEBUG)
    
    logger = logging.getLogger(__name__)
    logger.debug("Starting main controller...")
    
    path_cwd = os.getcwd()    
    path_cwd = os.path.abspath(path_cwd)
    
    pythonpath =  path_cwd + r"\.env\Scripts\python"
    logger.debug(f"Using python interpreter at {pythonpath}")
    
    
    logger.debug("Starting the mosquitto broker (if not already running)...")
    # start (dockerized) mosquitto broker
    client = docker.from_env()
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
    
    port = "/dev/ttyAMA0"
    port = None # for testing without actual serial device
    logger.debug(f"Opening serial interface on port {port}...")
    serial = SerialInterface(port=port, baudrate=115200, timeout=1)
    

    logger.debug("Registering sensors...")
    imu = IMU(serial, sensor_id="IMU")
    
    platform = PlatformActor(serial)
    
    serial.start_reading()
    
    
    controller = Controller("Controller")
    
    while(not controller.is_connected()):
        logger.debug("Waiting for MQTT connection...")
        sleep(1)
    
    controller.set_platform_frequency(120)
    
    # Beispiel-Kommando an dein Gerät

    # TODO: write command to device via sensor and encode via cobs
    #serial_reader.write(b"\x02\x63\x04\x90\x01\xF4\x00")

    while(True):
        pass
    


"""

# --- Entfernung ---
if code == 0x0601:
    dist = int.from_bytes(decoded[6:10], "little", signed=True)
    print("Entfernung in cm", dist/58)

# --- Drehzahl ---
if code == 0x0630:
    rev = int.from_bytes(decoded[6:10], "little", signed=True)
    print("Drehzahl rechts", rev)
"""
                            

if __name__ == "__main__":
    
    main()

    