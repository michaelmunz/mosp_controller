"""Tests of the provisioning scripts (provisioning/): the logic that runs without a Raspberry Pi."""

import pathlib
import re
import shutil
import subprocess
import sys

import pytest

from mosp_controller.platform_id import PLATFORM_ID_PATTERN

PROVISIONING_DIR = pathlib.Path(__file__).parent.parent / "provisioning"
sys.path.insert(0, str(PROVISIONING_DIR))

import bootstrap  # noqa: E402
import common  # noqa: E402
import prepare_sd  # noqa: E402
import provision  # noqa: E402
import setup_pi  # noqa: E402
from steps import s15_serial, s30_config  # noqa: E402

# --- setup_pi.py (PC) ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        ("mosp01", "mosp01.local"),
        ("mosp01.local", "mosp01.local"),
        ("mosp01.lab.example.org", "mosp01.lab.example.org"),
        ("192.168.1.23", "192.168.1.23"),
        ("fe80::1", "fe80::1"),
    ],
)
def test_normalize_host(host: str, expected: str):
    assert setup_pi.normalize_host(host) == expected


@pytest.mark.parametrize(
    ("returncode", "output", "expected"),
    [
        (0, "", "ok"),
        (255, "pi@mosp01.local: Permission denied (publickey,password).", "ok"),
        (255, "ssh: Could not resolve hostname mosp01.local: Name or service not known", "resolve"),
        (255, "ssh: Could not resolve hostname mosp01.local: No such host is known. ", "resolve"),
        (255, "ssh: connect to host 192.168.1.23 port 22: Connection refused", "refused"),
        (255, "ssh: connect to host 192.168.1.23 port 22: Connection timed out", "timeout"),
        (255, "ssh: connect to host 192.168.1.23 port 22: No route to host", "timeout"),
        (255, "@@@ WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED! @@@\nHost key verification failed.", "hostkey"),
        (255, "something else", "other"),
    ],
)
def test_classify_ssh_output(returncode: int, output: str, expected: str):
    assert setup_pi.classify_ssh_output(returncode, output) == expected


def test_remote_command_downloads_then_runs_with_sudo():
    command = setup_pi.remote_command("feature/x", "my-topic", force=True)
    assert "raw.githubusercontent.com/michaelmunz/mosp_controller/feature/x/provisioning/bootstrap.py" in command
    # never pipe a download into a shell ("curl ... | sudo bash"); "||" is fine
    assert not re.search(r"(?<!\|)\|(?!\|)\s*(sudo|bash|sh|python)", command)
    assert command.splitlines()[-1] == "sudo python3 mosp-bootstrap.py --branch feature/x --ntfy-topic my-topic --force"


def test_remote_command_without_options():
    assert setup_pi.remote_command("main", "", force=False).splitlines()[-1] == (
        "sudo python3 mosp-bootstrap.py --branch main"
    )


@pytest.mark.parametrize("hint", setup_pi.HINTS.values())
def test_hints_can_be_formatted(hint: str):
    assert "{" not in hint.format(host="mosp01.local", output="x")


# --- bootstrap.py (Pi) -------------------------------------------------------------------------


def test_device_id_rule_is_the_platform_id_rule():
    assert bootstrap.DEVICE_ID_PATTERN.pattern == PLATFORM_ID_PATTERN.pattern


def test_shell_scripts_use_the_platform_id_rule():
    setup_local = (PROVISIONING_DIR.parent / "setup_local.sh").read_text(encoding="utf-8")
    shell_rule = PLATFORM_ID_PATTERN.pattern.replace("^", "").replace("$", "")
    assert shell_rule in setup_local


@pytest.mark.parametrize(
    ("hostname", "device_id"), [("mosp01", "mosp01"), ("MOSP01", "mosp01"), ("mosp-01.local", "mosp-01")]
)
def test_device_id_from_hostname(hostname: str, device_id: str):
    assert bootstrap.device_id_from_hostname(hostname) == device_id


@pytest.mark.parametrize("hostname", ["mosp_01", "-mosp", "raspberrypi!", ""])
def test_invalid_hostname(hostname: str):
    with pytest.raises(bootstrap.BootstrapError, match="not a valid device id"):
        bootstrap.device_id_from_hostname(hostname)


def test_same_patterns_on_pc_and_pi():
    assert bootstrap.TOPIC_PATTERN.pattern == setup_pi.TOPIC_PATTERN.pattern == s30_config.TOPIC_PATTERN.pattern
    assert bootstrap.BRANCH_PATTERN.pattern == setup_pi.BRANCH_PATTERN.pattern
    assert bootstrap.REBOOT_FLAG == common.REBOOT_FLAG
    assert bootstrap.TOPIC_FILE == s30_config.TOPIC_FILE
    assert prepare_sd.TOPIC_PATTERN.pattern == s30_config.TOPIC_PATTERN.pattern
    assert prepare_sd.DEVICE_ID_PATTERN.pattern == PLATFORM_ID_PATTERN.pattern
    assert prepare_sd.TOPIC_PREFIX == s30_config.TOPIC_PREFIX


# --- provision.py and the steps ----------------------------------------------------------------


def test_steps_are_found_in_order():
    steps = provision.find_steps()
    assert steps == sorted(steps)
    assert steps[0] == "s10_system"
    for name in steps:
        assert re.fullmatch(r"s\d\d_[a-z_]+", name)


def test_render_template():
    values = {"USER": "pi", "REPO_DIR": "/opt/mosp_controller"}
    text = "@reboot @USER@ sleep 30\nExecStart=@REPO_DIR@/run.sh\nuser@example.org"
    assert (
        common.render_template(text, values)
        == "@reboot pi sleep 30\nExecStart=/opt/mosp_controller/run.sh\nuser@example.org"
    )


def test_render_template_unknown_placeholder():
    with pytest.raises(common.StepError, match="@TYPO@"):
        common.render_template("@TYPO@", {"USER": "pi"})


@pytest.mark.parametrize("template", sorted(p.name for p in (PROVISIONING_DIR / "templates").iterdir()))
def test_templates_only_use_known_placeholders(template: str):
    ctx = common.Context(device_id="mosp01", user="pi", repo_dir=pathlib.Path("/opt/mosp_controller"), branch="main")
    # Context.template_values needs no system call, unlike Context.home
    text = (PROVISIONING_DIR / "templates" / template).read_text(encoding="utf-8")
    common.render_template(text, ctx.template_values)


def test_write_if_changed(tmp_path: pathlib.Path):
    path = tmp_path / "sub" / "file"
    assert common.write_if_changed(path, "a\n", mode=None)
    assert not common.write_if_changed(path, "a\n", mode=None)
    assert common.write_if_changed(path, "b\n", mode=None)
    assert path.read_text() == "b\n"
    assert list(path.parent.iterdir()) == [path]  # no temporary file left


CONFIG_TXT = """\
# For more options and information see http://rptl.io/configtxt
dtparam=audio=on
auto_initramfs=1

[cm4]
otg_mode=1

[all]
"""


def apply_serial_block(text: str) -> str:
    return common.replace_marked_block(text, s15_serial.BEGIN_MARKER, s15_serial.END_MARKER, s15_serial.CONFIG_BLOCK)


def test_config_block_is_appended_once():
    once = apply_serial_block(CONFIG_TXT)
    assert once.startswith(CONFIG_TXT)
    assert once.endswith(
        f"{s15_serial.BEGIN_MARKER}\n[all]\nenable_uart=1\ndtoverlay=disable-bt\n{s15_serial.END_MARKER}\n"
    )
    assert apply_serial_block(once) == once  # idempotent


def test_config_block_is_replaced():
    old = CONFIG_TXT + f"{s15_serial.BEGIN_MARKER}\nenable_uart=0\n{s15_serial.END_MARKER}\nlater=1\n"
    new = apply_serial_block(old)
    assert "enable_uart=0" not in new
    assert "later=1" in new
    assert new.count(s15_serial.BEGIN_MARKER) == 1


@pytest.mark.parametrize(
    ("cmdline", "expected"),
    [
        (
            "console=serial0,115200 console=tty1 root=PARTUUID=1234-02 rootfstype=ext4 fsck.repair=yes rootwait",
            "console=tty1 root=PARTUUID=1234-02 rootfstype=ext4 fsck.repair=yes rootwait",
        ),
        ("console=tty1 console=ttyAMA0,115200 rootwait", "console=tty1 rootwait"),
        ("console=tty1 root=/dev/mmcblk0p2 rootwait", "console=tty1 root=/dev/mmcblk0p2 rootwait"),
    ],
)
def test_remove_serial_console(cmdline: str, expected: str):
    assert s15_serial.remove_serial_console(cmdline) == expected


def test_choose_topic():
    assert s30_config.choose_topic("given", "stored", "mosp01") == "given"
    assert s30_config.choose_topic("", "stored", "mosp01") == "stored"
    generated = s30_config.choose_topic("", "", "mosp01")
    assert re.fullmatch(r"thu-mosp-mosp01-[0-9a-f]{12}", generated)
    assert generated != s30_config.choose_topic("", "", "mosp01")


def test_choose_topic_invalid():
    with pytest.raises(common.StepError):
        s30_config.choose_topic("a/b", "", "mosp01")


@pytest.mark.parametrize("make_topic", [prepare_sd.new_topic, s30_config.new_topic])
def test_new_topic(make_topic):
    assert re.fullmatch(r"thu-mosp-mosp01-[0-9a-f]{12}", make_topic("mosp01"))
    long_topic = make_topic("a" * 63)
    assert len(long_topic) <= 64
    assert s30_config.TOPIC_PATTERN.match(long_topic)


# --- prepare_sd.py (PC) ------------------------------------------------------------------------

# user-data as the Raspberry Pi Imager writes it (shortened)
IMAGER_USER_DATA = """#cloud-config
hostname: "Mosp01"
manage_etc_hosts: true
timezone: "Europe/Berlin"
user:
  name: "pi"
  shell: /bin/bash
  lock_passwd: false
  passwd: "$5$secret"
ssh_pwauth: true
runcmd:
  - [ systemctl, enable, --now, ssh ]
"""


def test_read_imager_settings():
    assert prepare_sd.read_imager_settings(IMAGER_USER_DATA) == ("mosp01", "pi")
    unquoted = IMAGER_USER_DATA.replace('"Mosp01"', "lab-3").replace('name: "pi"', "name: student")
    assert prepare_sd.read_imager_settings(unquoted) == ("lab-3", "student")


@pytest.mark.parametrize(
    "user_data", ["#cloud-config\nuser:\n  name: pi\n", IMAGER_USER_DATA.replace("Mosp01", "mosp_01")]
)
def test_read_imager_settings_invalid(user_data: str):
    with pytest.raises(prepare_sd.PrepareError):
        prepare_sd.read_imager_settings(user_data)


def make_vendor_data(topic: str = "thu-mosp-mosp01-0123456789ab") -> str:
    notify = prepare_sd.NOTIFY_SCRIPT.read_text(encoding="utf-8")
    cron = prepare_sd.render(prepare_sd.CRON_TEMPLATE.read_text(encoding="utf-8"), {"USER": "pi"})
    return prepare_sd.vendor_data(topic, "pi", notify, cron)


def test_vendor_data_installs_the_files_of_the_setup():
    script = make_vendor_data()
    assert script.startswith("#!/bin/bash\n")
    assert prepare_sd.stored_topic(script) == "thu-mosp-mosp01-0123456789ab"
    # the same file as steps/s40_services.py installs, so the setup finds it up to date
    assert prepare_sd.NOTIFY_SCRIPT.read_text(encoding="utf-8").rstrip("\n") in script
    assert "* * * * *   pi  /usr/local/bin/mosp-notify-ip" in script
    assert "@" + "USER@" not in script


@pytest.mark.skipif(shutil.which("bash") is None or sys.platform == "win32", reason="needs bash")
def test_vendor_data_is_valid_bash(tmp_path: pathlib.Path):
    script = tmp_path / "vendor-data"
    script.write_text(make_vendor_data(), encoding="utf-8")
    subprocess.run(["bash", "-n", str(script)], check=True)


def test_vendor_data_rejects_invalid_topic():
    with pytest.raises(prepare_sd.PrepareError):
        make_vendor_data("a'; rm -rf /; '")


def make_boot_partition(path: pathlib.Path) -> pathlib.Path:
    (path / "cmdline.txt").write_text("console=tty1 root=PARTUUID=1234-02 rootwait\n")
    (path / "config.txt").write_text("[all]\n")
    (path / "user-data").write_text(IMAGER_USER_DATA)
    return path


def test_prepare_sd_writes_and_keeps_the_topic(tmp_path: pathlib.Path, capsys: pytest.CaptureFixture[str]):
    boot = make_boot_partition(tmp_path)
    assert prepare_sd.main([str(boot)]) == 0
    first = (boot / "vendor-data").read_bytes()
    assert b"\r" not in first
    topic = prepare_sd.stored_topic(first.decode())
    assert topic.startswith("thu-mosp-mosp01-")
    assert f"https://ntfy.sh/{topic}" in capsys.readouterr().out
    assert prepare_sd.main([str(boot)]) == 0
    assert (boot / "vendor-data").read_bytes() == first
    assert (boot / "user-data").read_text() == IMAGER_USER_DATA


def test_prepare_sd_does_not_overwrite_other_vendor_data(tmp_path: pathlib.Path):
    boot = make_boot_partition(tmp_path)
    (boot / "vendor-data").write_text("#cloud-config\n")
    assert prepare_sd.main([str(boot)]) == 1
    assert (boot / "vendor-data").read_text() == "#cloud-config\n"


def test_prepare_sd_needs_the_boot_partition(tmp_path: pathlib.Path):
    assert prepare_sd.main([str(tmp_path)]) == 1
    (tmp_path / "cmdline.txt").write_text("")
    assert prepare_sd.main([str(tmp_path)]) == 1  # no user-data: Imager settings missing
