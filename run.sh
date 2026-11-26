#!/bin/bash
# Starts the MOSP controller on the Raspberry Pi.
# Requires a virtual environment created with: uv sync --no-default-groups
cd "$(dirname "$0")"
source .venv/bin/activate
cd src
python3 main.py "$@"
