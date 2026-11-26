#!/bin/bash
# Sets up the MOSP software on the Raspberry Pi:
#   1. asks for the id of this MOSP (robot id, e.g. mosp01) and stores it in
#      src/mosp_controller/cfg/config_local.ini (ignored by git)
#   2. creates the Python virtual environment .venv and installs the dependencies
#      from requirements-pi.txt (including this package) with pip
#
# pip is used instead of uv because the Pi Zero W (armv6) needs prebuilt wheels
# from piwheels.org (e.g. for pydantic-core), which uv does not use.
#
# Usage:  ./setup_local.sh                      set up (or update) everything, asks for the robot id
#         ./setup_local.sh --id mosp01    set the robot id without asking
#         ./setup_local.sh --clean              delete .venv first and create it from scratch
set -euo pipefail

cd "$(dirname "$0")"

LOCAL_CONFIG=src/mosp_controller/cfg/config_local.ini
ROBOT_ID=""
CLEAN=false

while [[ $# -gt 0 ]]; do
    case "$1" in
        --clean)    CLEAN=true; shift ;;
        --id)       ROBOT_ID="${2:-}"; shift 2 ;;
        -h|--help)  sed -n '2,14p' "$0"; exit 0 ;;
        *)          echo "Unknown option: $1 (see --help)" >&2; exit 1 ;;
    esac
done

# Python >= 3.10 is required (see requires-python in pyproject.toml)
if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'; then
    echo "Error: Python >= 3.10 required, found $(python3 --version)" >&2
    exit 1
fi

# --- 1. robot id ---------------------------------------------------------------

# current robot id, if this MOSP was set up before
CURRENT_ID=$(python3 - "$LOCAL_CONFIG" <<'PY'
import configparser, sys
config = configparser.ConfigParser()
config.read(sys.argv[1])
print(config.get("MOSP", "robot_id", fallback=""))
PY
)

if [[ -z "$ROBOT_ID" ]]; then
    if [[ -t 0 ]]; then
        read -r -p "Id of this MOSP (lowercase letters, digits, '_', '-', e.g. mosp01) [${CURRENT_ID}]: " ROBOT_ID
    fi
    ROBOT_ID="${ROBOT_ID:-$CURRENT_ID}"
fi

# same rule as validate_robot_id in src/mosp_controller/topics.py
if [[ ! "$ROBOT_ID" =~ ^[a-z0-9_-]+$ ]]; then
    echo "Error: invalid or missing robot id '${ROBOT_ID}'. Use e.g. --id mosp01" >&2
    exit 1
fi

# update only the robot id, other local settings in the file are kept
python3 - "$LOCAL_CONFIG" "$ROBOT_ID" <<'PY'
import configparser, sys
path, robot_id = sys.argv[1], sys.argv[2]
config = configparser.ConfigParser()
config.read(path)
if not config.has_section("MOSP"):
    config.add_section("MOSP")
config.set("MOSP", "robot_id", robot_id)
with open(path, "w") as f:
    f.write("# Local settings of this MOSP, written by setup_local.sh.\n")
    f.write("# Overrides config.ini, not committed (see .gitignore).\n\n")
    config.write(f)
PY
echo "Robot id '${ROBOT_ID}' stored in ${LOCAL_CONFIG}"

# --- 2. virtual environment -----------------------------------------------------

if [[ "$CLEAN" == true ]]; then
    echo "Removing existing .venv ..."
    rm -rf .venv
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
echo "Done. MOSP '${ROBOT_ID}' uses the MQTT topics mosp/${ROBOT_ID}/..."
echo "Start the controller with:  ./run.sh --loglevel DEBUG"
echo "Or install it as a service: sudo cp mosp.service /etc/systemd/system/ && sudo systemctl enable --now mosp"
