"""Tests of main.py: the check that the MQTT broker runs in Docker (Windows development)."""

import logging
import subprocess
import typing

import pytest

from mosp_controller import main

LOGGER = logging.getLogger("test")


def fake_docker(monkeypatch: pytest.MonkeyPatch, returncode: int = 0, images: str = "") -> None:
    """Replace the docker command: `docker ps` returns returncode and prints the images."""
    monkeypatch.setattr(main.shutil, "which", lambda name: "docker")

    def run(args: typing.List[str], **kwargs) -> subprocess.CompletedProcess:
        return subprocess.CompletedProcess(args, returncode, stdout=images, stderr="")

    monkeypatch.setattr(main.subprocess, "run", run)


def test_broker_running(monkeypatch: pytest.MonkeyPatch):
    fake_docker(monkeypatch, images="nginx:latest\neclipse-mosquitto:2\n")

    main.check_docker_broker(LOGGER)  # no exit


@pytest.mark.parametrize(
    "returncode, images, message",
    [
        (1, "", "Docker is not running"),
        (0, "nginx:latest\n", "No Mosquitto broker is running"),
        (0, "", "No Mosquitto broker is running"),
    ],
)
def test_broker_not_running(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, returncode: int, images: str, message: str
):
    fake_docker(monkeypatch, returncode, images)

    with pytest.raises(SystemExit), caplog.at_level(logging.ERROR):
        main.check_docker_broker(LOGGER)

    assert message in caplog.text
    assert "start_broker.bat" in caplog.text


def test_docker_not_installed(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture):
    monkeypatch.setattr(main.shutil, "which", lambda name: None)

    with pytest.raises(SystemExit), caplog.at_level(logging.ERROR):
        main.check_docker_broker(LOGGER)

    assert "Docker is not installed" in caplog.text
