@echo off
REM Exports the runtime dependencies from uv.lock to requirements-pi.txt.
REM The Raspberry Pi (Zero W, armv6) installs them with pip, see create_env.sh.
REM Run this after every dependency change (uv add / uv remove / uv lock --upgrade)
REM and commit requirements-pi.txt together with pyproject.toml and uv.lock.

cd /d "%~dp0"
uv export --no-default-groups --no-hashes --no-emit-project --no-header --output-file requirements-pi.txt
if errorlevel 1 (
    echo Export failed.
    exit /b 1
)
echo requirements-pi.txt updated.
