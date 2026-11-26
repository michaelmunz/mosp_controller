#!/bin/bash
# Creates the Python virtual environment .venv on the Raspberry Pi and installs
# the runtime dependencies from requirements-pi.txt with pip.
#
# pip is used instead of uv because the Pi Zero W (armv6) needs prebuilt wheels
# from piwheels.org (e.g. for pydantic-core), which uv does not use.
#
# Usage:  ./create_env.sh            create .venv (or update an existing one)
#         ./create_env.sh --clean    delete .venv first and create it from scratch
set -euo pipefail

cd "$(dirname "$0")"

if [[ "${1:-}" == "--clean" ]]; then
    echo "Removing existing .venv ..."
    rm -rf .venv
fi

# Python >= 3.10 is required (see requires-python in pyproject.toml)
if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'; then
    echo "Error: Python >= 3.10 required, found $(python3 --version)" >&2
    exit 1
fi

# python3-venv is not always installed on Raspberry Pi OS Lite
if ! python3 -c 'import venv, ensurepip' 2>/dev/null; then
    echo "Error: python3-venv is missing. Install it with: sudo apt install python3-venv" >&2
    exit 1
fi

if [[ ! -d .venv ]]; then
    echo "Creating virtual environment .venv with $(python3 --version) ..."
    python3 -m venv .venv
fi

echo "Installing dependencies from requirements-pi.txt ..."
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install \
    --extra-index-url https://www.piwheels.org/simple \
    -r requirements-pi.txt

echo
echo "Done. Start the controller with:  ./run.sh --loglevel DEBUG"
echo "Or install it as a service:       sudo cp mosp.service /etc/systemd/system/ && sudo systemctl enable --now mosp"
