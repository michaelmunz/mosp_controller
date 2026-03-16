# MOSP Controller

The controler software for the Mobile Sensor Platform (MOSP) 

Author: Michael Munz (michael.munz@thu.de)

This software uses MQTT for loosely coupled communication between software components.

Sensor data is received via the serial port from the microcontroller and converted into MQTT topics.

Commands are received via MQTT and sent to the microcontroller via serial communication.

The conversion between serial and MQTT data is performed in data classes using pydantic.
