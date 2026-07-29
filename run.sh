#!/bin/bash
cd /home/pi/mosp/mosp_controller
source .venv/bin/activate
cd src
python3 main.py $@

