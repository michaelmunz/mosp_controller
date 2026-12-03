#!/bin/bash
# Sets up the MOSP software on the Raspberry Pi:
#   1. asks for the id of this MOSP (platform id, e.g. mosp01) and stores it in
#      src/mosp_controller/cfg/config_local.ini (ignored by git)
#   2. creates the Python virtual environment .venv and installs the dependencies
#      from requirements-pi.txt (including this package) with pip
#
# pip is used instead of uv because the Pi Zero W (armv6) needs prebuilt wheels
# from piwheels.org (e.g. for pydantic-core), which uv does not use.
#
# Usage:  ./setup_local.sh                      set up (or update) everything, asks for the platform id
#         ./setup_local.sh --id mosp01    set the platform id without asking
#         ./setup_local.sh --clean              delete .venv first and create it from scratch
set -euo pipefail

cd "$(dirname "$0")"

LOCAL_CONFIG=src/mosp_controller/cfg/config_local.ini
PLATFORM_ID=""
CLEAN=false

while [[ $# -gt 0 ]]; do
    case "$1" in
        --clean)    CLEAN=true; shift ;;
        --id)       PLATFORM_ID="${2:-}"; shift 2 ;;
        -h|--help)  sed -n '2,14p' "$0"; exit 0 ;;
        *)          echo "Unknown option: $1 (see --help)" >&2; exit 1 ;;
    esac
done

# Python >= 3.11 is required (see requires-python in pyproject.toml)
if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'; then
    echo "Error: Python >= 3.11 required, found $(python3 --version)" >&2
    exit 1
fi

# --- 1. platform id ---------------------------------------------------------------

# current platform id, if this MOSP was set up before
CURRENT_ID=$(python3 - "$LOCAL_CONFIG" <<'PY'
import configparser, sys
config = configparser.ConfigParser()
config.read(sys.argv[1])
print(config.get("MOSP", "platform_id", fallback=""))
PY
)

if [[ -z "$PLATFORM_ID" ]]; then
    if [[ -t 0 ]]; then
        read -r -p "Id of this MOSP (lowercase letters, digits, '_', '-', e.g. mosp01) [${CURRENT_ID}]: " PLATFORM_ID
    fi
    PLATFORM_ID="${PLATFORM_ID:-$CURRENT_ID}"
fi

# same rule as validate_platform_id in src/mosp_controller/topics.py
if [[ ! "$PLATFORM_ID" =~ ^[a-z0-9_-]+$ ]]; then
    echo "Error: invalid or missing platform id '${PLATFORM_ID}'. Use e.g. --id mosp01" >&2
    exit 1
fi

# update only the platform id, other local settings in the file are kept
python3 - "$LOCAL_CONFIG" "$PLATFORM_ID" <<'PY'
import configparser, sys
path, platform_id = sys.argv[1], sys.argv[2]
config = configparser.ConfigParser()
config.read(path)
if not config.has_section("MOSP"):
    config.add_section("MOSP")
config.set("MOSP", "platform_id", platform_id)
with open(path, "w") as f:
    f.write("# Local settings of this MOSP, written by setup_local.sh.\n")
    f.write("# Overrides config.ini, not committed (see .gitignore).\n\n")
    config.write(f)
PY
echo "Platform id '${PLATFORM_ID}' stored in ${LOCAL_CONFIG}"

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

# An existing .venv is only kept if it is up to date: it must use the same Python version as
# python3 (changes e.g. after an OS upgrade) and contain pip (missing e.g. if an earlier run
# was aborted). Otherwise it is deleted and created again. The packages are updated below.
venv_is_up_to_date() {
    [[ -x .venv/bin/python ]] || return 1
    [[ "$(.venv/bin/python --version 2>&1)" == "$(python3 --version 2>&1)" ]] || return 1
    .venv/bin/python -m pip --version >/dev/null 2>&1 || return 1
}

if [[ -d .venv ]] && ! venv_is_up_to_date; then
    echo "Existing .venv is outdated or incomplete, creating it again ..."
    rm -rf .venv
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
echo "Done. MOSP '${PLATFORM_ID}' uses the MQTT topics mosp/${PLATFORM_ID}/..."
echo "Start the controller with:  ./run.sh --loglevel DEBUG"
echo "Or install it as a service: sudo cp mosp.service /etc/systemd/system/ && sudo systemctl enable --now mosp"
