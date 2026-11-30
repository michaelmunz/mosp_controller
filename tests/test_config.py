import pathlib

import pytest

from mosp_controller import config
from mosp_controller.config import Configuration, ConfigurationError, RemoteConfiguration

BASE_CONFIG = """
[MQTT]
host = localhost
port = 1883

[PLATFORM]
max_pwm = 127
"""


def write(path: pathlib.Path, content: str) -> str:
    path.write_text(content, encoding="utf-8")
    return str(path)


def test_platform_id_from_config_file(tmp_path: pathlib.Path):
    filename = write(tmp_path / "config.ini", BASE_CONFIG + "\n[MOSP]\nplatform_id = mosp01\n")

    configuration = Configuration.load_from_file(filename)

    assert configuration.platform_id == "mosp01"
    assert configuration.mqtt_host == "localhost"
    assert configuration.max_pwm == 127
    assert config.CONFIG is configuration


def test_local_config_overrides_config_file(tmp_path: pathlib.Path):
    filename = write(tmp_path / "config.ini", BASE_CONFIG + "\n[MOSP]\nplatform_id = mosp01\n")
    local = write(tmp_path / "config_local.ini", "[MOSP]\nplatform_id = mosp07\n")

    configuration = Configuration(filename, local_filename=local)

    assert configuration.platform_id == "mosp07"
    assert configuration.mqtt_host == "localhost"  # values not in the local file are kept


def test_missing_local_config_is_ignored(tmp_path: pathlib.Path):
    filename = write(tmp_path / "config.ini", BASE_CONFIG + "\n[MOSP]\nplatform_id = mosp01\n")

    configuration = Configuration(filename, local_filename=str(tmp_path / "does_not_exist.ini"))

    assert configuration.platform_id == "mosp01"


def test_missing_platform_id(tmp_path: pathlib.Path):
    filename = write(tmp_path / "config.ini", BASE_CONFIG)

    with pytest.raises(ConfigurationError, match="setup_local.sh"):
        Configuration(filename)


@pytest.mark.parametrize("platform_id", ["<platform id>", "MOSP 01", "mosp/01"])
def test_invalid_platform_id(tmp_path: pathlib.Path, platform_id: str):
    filename = write(tmp_path / "config.ini", BASE_CONFIG + f"\n[MOSP]\nplatform_id = {platform_id}\n")

    with pytest.raises(ConfigurationError, match="Invalid platform id"):
        Configuration(filename)


def test_missing_config_file(tmp_path: pathlib.Path):
    with pytest.raises(FileNotFoundError):
        Configuration(str(tmp_path / "missing.ini"))


def test_shipped_platform_config_has_no_platform_id():
    """config.ini contains no platform id - it is set locally by setup_local.sh in config_local.ini."""
    with pytest.raises(ConfigurationError, match="Missing entry 'platform_id'"):
        Configuration(config.PLATFORM_CONFIG_FILE)


def test_config_files_are_in_cfg_directory():
    cfg_dir = pathlib.Path(config.CONFIG_DIR)

    assert cfg_dir.name == "cfg"
    assert (cfg_dir / "config.ini").is_file()
    assert (cfg_dir / "config_remote_example.ini").is_file()
    assert pathlib.Path(config.LOCAL_CONFIG_FILE).parent == cfg_dir
    assert pathlib.Path(config.REMOTE_CONFIG_FILE).parent == cfg_dir


def test_remote_config(tmp_path: pathlib.Path):
    filename = write(tmp_path / "config_remote.ini", "[MQTT]\nhost = 192.168.1.10\nport = 1884\n")

    remote_config = RemoteConfiguration(filename)

    assert remote_config.mqtt_host == "192.168.1.10"
    assert remote_config.mqtt_port == 1884


def test_remote_config_default_port(tmp_path: pathlib.Path):
    filename = write(tmp_path / "config_remote.ini", "[MQTT]\nhost = 192.168.1.10\n")

    assert RemoteConfiguration(filename).mqtt_port == 1883


def test_remote_config_does_not_change_global_config(tmp_path: pathlib.Path):
    config.CONFIG = None
    RemoteConfiguration(write(tmp_path / "config_remote.ini", "[MQTT]\nhost = 192.168.1.10\n"))

    assert config.CONFIG is None


@pytest.mark.parametrize("content", ["[MQTT]\nport = 1883\n", "[MQTT]\nhost =\n", ""])
def test_remote_config_without_host(tmp_path: pathlib.Path, content: str):
    filename = write(tmp_path / "config_remote.ini", content)

    with pytest.raises(ConfigurationError, match="host"):
        RemoteConfiguration(filename)


def test_remote_example_must_be_edited():
    """The example still contains the placeholder for the IP address."""
    example = str(pathlib.Path(config.CONFIG_DIR) / "config_remote_example.ini")
    with pytest.raises(ConfigurationError, match="host"):
        RemoteConfiguration(example)


def test_missing_remote_config_gives_hint():
    if pathlib.Path(config.REMOTE_CONFIG_FILE).exists():
        pytest.skip("local config_remote.ini exists")
    with pytest.raises(FileNotFoundError, match="config_remote_example.ini"):
        RemoteConfiguration(config.REMOTE_CONFIG_FILE)


def test_nodes_default(tmp_path: pathlib.Path):
    filename = write(tmp_path / "config.ini", BASE_CONFIG + "\n[MOSP]\nplatform_id = mosp01\n")

    assert Configuration(filename).nodes == ["obstacle_detector", "obstacle_avoidance"]


def test_nodes_overridden_locally(tmp_path: pathlib.Path):
    """A node is moved to the PC by removing it from the list in config_local.ini."""
    filename = write(tmp_path / "config.ini", BASE_CONFIG + "\n[NODES]\nrun = obstacle_detector, obstacle_avoidance\n")
    local = write(tmp_path / "config_local.ini", "[MOSP]\nplatform_id = mosp01\n[NODES]\nrun = obstacle_detector\n")

    assert Configuration(filename, local_filename=local).nodes == ["obstacle_detector"]


def test_no_nodes(tmp_path: pathlib.Path):
    filename = write(tmp_path / "config.ini", BASE_CONFIG + "\n[MOSP]\nplatform_id = mosp01\n[NODES]\nrun =\n")

    assert Configuration(filename).nodes == []


def test_max_pwm_default(tmp_path: pathlib.Path):
    filename = write(tmp_path / "config.ini", "[MQTT]\nhost = localhost\n[MOSP]\nplatform_id = mosp01\n")

    assert Configuration(filename).max_pwm == 127


@pytest.mark.parametrize("max_pwm", [0, -5, 128, 255])
def test_max_pwm_out_of_range(tmp_path: pathlib.Path, max_pwm: int):
    filename = write(
        tmp_path / "config.ini",
        f"[MQTT]\nhost = localhost\n[MOSP]\nplatform_id = mosp01\n[PLATFORM]\nmax_pwm = {max_pwm}\n",
    )

    with pytest.raises(ConfigurationError, match="max_pwm"):
        Configuration(filename)


def test_max_wheel_rpm(tmp_path: pathlib.Path):
    base = "[MQTT]\nhost = localhost\n[MOSP]\nplatform_id = mosp01\n"
    assert Configuration(write(tmp_path / "default.ini", base)).max_wheel_rpm == 200
    assert Configuration(write(tmp_path / "set.ini", base + "[PLATFORM]\nmax_wheel_rpm = 150\n")).max_wheel_rpm == 150
    with pytest.raises(ConfigurationError, match="max_wheel_rpm"):
        Configuration(write(tmp_path / "invalid.ini", base + "[PLATFORM]\nmax_wheel_rpm = 0\n"))
