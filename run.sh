#!/bin/bash
# Starts the MOSP controller on the Raspberry Pi.
# Requires the virtual environment created by ./setup_local.sh
cd "$(dirname "$0")"
exec .venv/bin/mosp-controller "$@"
