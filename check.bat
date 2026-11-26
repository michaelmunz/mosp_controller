@echo off
REM Runs the checks of the CI locally. Run it before pushing.
REM
REM Usage:  check.bat           all checks, integration tests with a temporary Mosquitto broker (needs Docker)
REM         check.bat --quick   without integration tests
REM
REM The checks are implemented in scripts\check.py (also usable on Linux: uv run python scripts/check.py).

cd /d "%~dp0"
uv run python scripts\check.py %*
