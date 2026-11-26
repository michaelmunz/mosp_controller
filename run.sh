#!/bin/bash
# Starts the MOSP controller on the Raspberry Pi.
# Requires the virtual environment created by ./create_env.sh
cd "$(dirname "$0")"
exec .venv/bin/mosp-controller "$@"
