@echo off
REM Windows (development): starts the Mosquitto MQTT broker in Docker (container mqtt_broker, port 1883),
REM configured by mosquitto\config\mosquitto.conf. mosp-controller does not start it, it only checks
REM that it runs. Stop the broker with:  docker stop mqtt_broker

cd /d "%~dp0"

docker info >nul 2>&1
if errorlevel 1 (
    echo Docker is not running. Start Docker Desktop first.
    exit /b 1
)

REM docker ps -q prints the id of the container if it runs, nothing otherwise
for /f %%i in ('docker ps -q --filter "name=mqtt_broker"') do (
    echo Broker is already running.
    exit /b 0
)

docker run -d --rm --name mqtt_broker -p 1883:1883 ^
    -v "%cd%\mosquitto\config:/mosquitto/config" ^
    -v "%cd%\mosquitto\data:/mosquitto/data" ^
    -v "%cd%\mosquitto\log:/mosquitto/log" ^
    eclipse-mosquitto:2
if errorlevel 1 (
    echo Starting the broker failed.
    exit /b 1
)
echo Broker started on port 1883.
