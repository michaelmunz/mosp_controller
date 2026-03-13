import logging
import os

import docker
from serial_interface import serial_interface
import sys
from collections import deque
from actors.plattform import PlattformActor


def main():
    logging.basicConfig(level=logging.DEBUG)
    
    path_cwd = os.getcwd()    
    path_cwd = os.path.abspath(path_cwd)
    
    pythonpath =  path_cwd + r"\.env\Scripts\python"
    logging.debug(f"Using python interpreter at {pythonpath}")
    

    # start (dockerized) mosquitto broker
    client = docker.from_env()
    # get list of running containers with eclipse-mosquitto as base image
    containers = client.containers.list(filters={'ancestor': 'eclipse-mosquitto', 'status': 'running'})

    

    # check if broker is already running
    if not containers:
        logging.debug("Starting broker...")
        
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
        logging.debug("Broker already running...")


    # start serial interface
    
    # Raspi UART (GPIO RX/TX)    
    serial = serial_interface(port="/dev/ttyAMA0", baudrate=115200, timeout=1)




    serial.set_sensor()
    serial.start_reading()


    platform = PlatformActor(serial)
    
    

    # Beispiel-Kommando an dein Gerät

    # TODO: write command to device via sensor and encode via cobs
    #serial_reader.write(b"\x02\x63\x04\x90\x01\xF4\x00")





                            # --- Entfernung ---
                            if code == 0x0601:
                                dist = int.from_bytes(decoded[6:10], "little", signed=True)
                                print("Entfernung in cm", dist/58)

                            # --- Drehzahl ---
                            if code == 0x0630:
                                rev = int.from_bytes(decoded[6:10], "little", signed=True)
                                print("Drehzahl rechts", rev)

                            

if __name__ == "__main__":
    
    main()

    