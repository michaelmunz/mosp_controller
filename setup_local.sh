#!/bin/bash
# Sets up the MOSP software on the Raspberry Pi:
#   1. stores the id of this MOSP (platform id, e.g. mosp01) in
#      src/mosp_controller/cfg/config_local.ini (ignored by git). The id is the hostname
#      of the Raspberry Pi (set in the Raspberry Pi Imager), unless --id is given.
#   2. creates the Python virtual environment .venv and installs the dependencies
#      from requirements-pi.txt (including this package) with pip
#
# Normally this script is run by the provisioning (provisioning/steps/20-app.sh), see
# docs/guide/provisioning.md. It can also be run by hand, e.g. after a git pull.
#
# pip is used instead of uv because the Pi Zero W (armv6) needs prebuilt wheels
# from piwheels.org (e.g. for pydantic-core), which uv does not use.
#
# Usage:  ./setup_local.sh                set up (or update) everything, platform id = hostname
#         ./setup_local.sh --id mosp01    use another platform id than the hostname
#         ./setup_local.sh --clean        delete .venv first and create it from scratch
set -euo pipefail

cd "$(dirname "$0")"

LOCAL_CONFIG=src/mosp_controller/cfg/config_local.ini
PLATFORM_ID=""
CLEAN=false

while [[ $# -gt 0 ]]; do
    case "$1" in
        --clean)    CLEAN=true; shift ;;
        --id)       PLATFORM_ID="${2:-}"; shift 2 ;;
        -h|--help)  sed -n '2,18p' "$0"; exit 0 ;;
        *)          echo "Unknown option: $1 (see --help)" >&2; exit 1 ;;
    esac
done

# Python >= 3.13 is required (see requires-python in pyproject.toml)
if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 13) else 1)'; then
    echo "Error: Python >= 3.13 required (Raspberry Pi OS Trixie), found $(python3 --version)" >&2
    exit 1
fi

# --- 1. platform id ---------------------------------------------------------------

# The platform id is the hostname, so it never has to be typed in. Hostnames are not case
# sensitive, platform ids are lowercase.
if [[ -z "$PLATFORM_ID" ]]; then
    PLATFORM_ID=$(hostname -s | tr '[:upper:]' '[:lower:]')
fi

# same rule as PLATFORM_ID_PATTERN in src/mosp_controller/platform_id.py (a hostname label in lowercase)
if [[ ! "$PLATFORM_ID" =~ ^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$ ]]; then
    echo "Error: invalid platform id '${PLATFORM_ID}': only lowercase letters, digits and '-'" \
         "(not at the start or end) are allowed, e.g. mosp01." >&2
    echo "Set the hostname to the id of this MOSP (sudo raspi-config, or the Raspberry Pi Imager) or use --id." >&2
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
echo "(stop the service first if it runs: sudo systemctl stop mosp)"
