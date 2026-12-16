"""Bootstrap of the MOSP setup on the Raspberry Pi, run as root (sudo python3 bootstrap.py).

Normally started by setup_pi.py on the laptop, which downloads this file first.

1. waits until the first boot is finished: cloud-init, network, synchronized clock (the Pi has no
   real time clock - with a wrong time HTTPS and git fail)
2. clones the repository to /opt/mosp_controller, or updates it on a later run
3. starts provisioning/provision.py of the cloned repository as transient systemd unit
   "mosp-provision" and shows its log until it is finished. The setup keeps running if the SSH
   connection drops; watch it again with:  sudo journalctl -fu mosp-provision
4. shows the IP address and the link of the IP notification and asks to reboot if needed

This file is downloaded alone, so it only uses the standard library and keeps short: all other
logic is in provision.py and steps/ of the cloned repository.
"""

from __future__ import annotations

import argparse
import email.utils
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

MIN_PYTHON = (3, 13)  # Raspberry Pi OS Trixie, see requires-python in pyproject.toml
REPO_URL = "https://github.com/michaelmunz/mosp_controller.git"
REPO_DIR = Path("/opt/mosp_controller")
UNIT = "mosp-provision"
REBOOT_FLAG = Path("/run/mosp-provision/reboot-required")  # same as in common.py
TOPIC_FILE = Path("/etc/mosp/ntfy-topic")  # same as in steps/s30_config.py
CHECK_URL = "http://deb.debian.org/"  # plain HTTP: works with a wrong clock

# same rules as PLATFORM_ID_PATTERN in src/mosp_controller/platform_id.py and in steps/s30_config.py
DEVICE_ID_PATTERN = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")
TOPIC_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
BRANCH_PATTERN = re.compile(r"^[A-Za-z0-9._][A-Za-z0-9._/-]*$")


class BootstrapError(Exception):
    """The bootstrap cannot continue; the message tells the user what to do."""


def log(message: str) -> None:
    """Print a message."""
    print(f">>> {message}", flush=True)


def warn(message: str) -> None:
    """Print a warning."""
    log(f"WARNING: {message}")


def is_root() -> bool:
    """True if the script runs as root."""
    if sys.platform == "win32":
        return False
    return os.geteuid() == 0


def run(command: list[str], *, capture: bool = False, check: bool = True) -> subprocess.CompletedProcess[str]:
    """Run a command; its output is shown unless capture is set."""
    sys.stdout.flush()
    return subprocess.run(command, check=check, text=True, capture_output=capture)


def output(command: list[str]) -> str:
    """Run a command and return its output (empty if it fails)."""
    return run(command, capture=True, check=False).stdout.strip()


# --- 1. wait until the first boot is finished --------------------------------------------------


def wait_for_cloud_init() -> None:
    """Wait for cloud-init, which applies the Imager settings on the first boot."""
    if not shutil.which("cloud-init"):
        return
    log("waiting for cloud-init to finish (first boot) ...")
    try:
        result = subprocess.run(["cloud-init", "status", "--wait"], capture_output=True, timeout=900)
    except subprocess.TimeoutExpired:
        warn("cloud-init is still running after 15 minutes, continuing anyway")
        return
    if result.returncode == 2:
        warn("cloud-init finished with recoverable errors, see: cloud-init status --long")
    elif result.returncode != 0:
        warn(f"cloud-init status --wait failed (exit code {result.returncode}), continuing anyway")


def http_date() -> float | None:
    """Time of the Date header of CHECK_URL as epoch seconds, None if it is not reachable."""
    try:
        with urllib.request.urlopen(urllib.request.Request(CHECK_URL, method="HEAD"), timeout=10) as response:
            header = response.headers.get("Date")
    except OSError:
        return None
    return email.utils.parsedate_to_datetime(header).timestamp() if header else None


def wait_for_network() -> None:
    """Wait until NetworkManager is online and the internet is reachable."""
    if shutil.which("nm-online"):
        log("waiting for the network ...")
        if run(["nm-online", "-q", "-t", "300"], check=False).returncode != 0:
            warn("NetworkManager reports no connection after 5 minutes")
    for attempt in range(60):
        if http_date() is not None:
            return
        if attempt == 0:
            log("waiting for the internet connection ...")
        time.sleep(5)
    raise BootstrapError(f"no internet connection ({CHECK_URL} is not reachable). Check the WLAN of the Pi.")


def clock_synchronized() -> bool:
    """True if systemd-timesyncd has synchronized the clock."""
    return output(["timedatectl", "show", "-p", "NTPSynchronized", "--value"]) == "yes"


def wait_for_clock() -> None:
    """Wait for NTP; if it is blocked in this network, set the clock from an HTTP Date header."""
    for attempt in range(90):
        if clock_synchronized():
            log(f"clock is synchronized: {time.ctime()}")
            return
        if attempt == 0:
            log("waiting for the clock to be synchronized (NTP) ...")
        time.sleep(2)
    # NTP (UDP port 123) is blocked in some networks. The Date header of an HTTP answer is precise
    # enough for HTTPS certificates and git.
    warn("the clock is not synchronized by NTP after 3 minutes (blocked in this network?)")
    now = http_date()
    if now is None:
        raise BootstrapError(f"cannot get the time from {CHECK_URL}")
    if abs(now - time.time()) > 60:
        run(["date", "-s", f"@{int(now)}"], capture=True)
        log(f"clock set from the HTTP Date header: {time.ctime()}")
    else:
        log(f"clock matches the HTTP Date header: {time.ctime()}")


# --- 2. clone or update the repository ---------------------------------------------------------


def as_user(user: str, command: list[str], capture: bool = False) -> subprocess.CompletedProcess[str]:
    """Run a command as the user, with the user's home directory and without git password prompts."""
    home = output(["getent", "passwd", user]).split(":")[5]
    return run(["runuser", "-u", user, "--", "env", f"HOME={home}", "GIT_TERMINAL_PROMPT=0", *command], capture=capture)


def install_git() -> None:
    """Install git if it is missing."""
    if shutil.which("git"):
        return
    log("installing git ...")
    os.environ["DEBIAN_FRONTEND"] = "noninteractive"
    run(["apt-get", "-o", "DPkg::Lock::Timeout=900", "update"])
    run(["apt-get", "-o", "DPkg::Lock::Timeout=900", "install", "-y", "git"])


def update_repository(user: str, branch: str, force: bool) -> None:
    """Clone the repository to REPO_DIR, or update it to the branch (local changes only with force)."""
    git = ["git", "-C", str(REPO_DIR)]
    group = output(["id", "-gn", user])
    if (REPO_DIR / ".git").is_dir():
        # the repository must belong to the user, otherwise git refuses to work on it
        if output(["stat", "-c", "%U", str(REPO_DIR)]) != user:
            run(["chown", "-R", f"{user}:{group}", str(REPO_DIR)])
        changes = as_user(user, [*git, "status", "--porcelain", "--untracked-files=no"], capture=True).stdout
        if changes.strip() and not force:
            raise BootstrapError(
                f"the repository {REPO_DIR} has local changes, which an update would overwrite:\n{changes}"
                "    Save them elsewhere and run the setup again with --force."
            )
        log(f"updating {REPO_DIR} to '{branch}' ...")
        as_user(user, [*git, "remote", "set-url", "origin", REPO_URL])
        as_user(user, [*git, "fetch", "--quiet", "--depth", "1", "origin", branch])
        as_user(user, [*git, "checkout", "--quiet", "--force", "--detach", "FETCH_HEAD"])
    else:
        if REPO_DIR.exists() and any(REPO_DIR.iterdir()):
            raise BootstrapError(f"{REPO_DIR} exists, but is not a git repository. Remove it and run the setup again.")
        log(f"cloning {REPO_URL} ({branch}) to {REPO_DIR} ...")
        run(["install", "-d", "-o", user, "-g", group, str(REPO_DIR)])
        as_user(user, ["git", "clone", "--quiet", "--depth", "1", "--branch", branch, REPO_URL, str(REPO_DIR)])
    commit = as_user(user, [*git, "log", "-1", "--format=%h %cd %s", "--date=short"], capture=True).stdout.strip()
    log(f"repository at {commit}")


# --- 3. run provision.py as transient systemd unit and show its log ----------------------------


def unit_property(name: str) -> str:
    """A property of the unit, e.g. SubState or Result."""
    return output(["systemctl", "show", "-p", name, "--value", UNIT])


def unit_running() -> bool:
    """True while the setup runs."""
    return unit_property("SubState") == "running"


def start_setup(device_id: str, user: str, branch: str, ntfy_topic: str) -> None:
    """Start provision.py as transient unit, independent of this SSH session."""
    # remove the unit of an earlier run (kept by --remain-after-exit to read its result)
    run(["systemctl", "stop", UNIT], capture=True, check=False)
    run(["systemctl", "reset-failed", UNIT], capture=True, check=False)
    run([
        "systemd-run", "--quiet", f"--unit={UNIT}", "--description=MOSP provisioning", "--remain-after-exit",
        "/usr/bin/python3", "-u", str(REPO_DIR / "provisioning" / "provision.py"),
        "--device-id", device_id, "--user", user, "--repo-dir", str(REPO_DIR),
        "--branch", branch, "--ntfy-topic", ntfy_topic,
    ])  # fmt: skip


def follow_setup() -> bool:
    """Show the log of the setup until it is finished. Returns True if it succeeded."""
    log(f"the setup runs as systemd unit '{UNIT}'. If the connection drops, it keeps running:")
    log(f"connect again and watch it with:  sudo journalctl -fu {UNIT}")
    print(flush=True)
    # all messages of this run of the unit, then follow them
    invocation = unit_property("InvocationID")
    journal = subprocess.Popen(
        ["journalctl", "--quiet", "-f", "-n", "all", "-o", "cat", f"_SYSTEMD_INVOCATION_ID={invocation}"]
    )
    try:
        while unit_running():
            time.sleep(2)
        time.sleep(2)  # let journalctl print the last lines
    finally:
        journal.terminate()
        journal.wait()
    print(flush=True)
    return unit_property("Result") == "success"


# --- 4. summary and reboot ---------------------------------------------------------------------


def show_summary(device_id: str) -> None:
    """Show the IP address and the link of the IP notification."""
    addresses = output(["hostname", "-I"]).split()
    topic = TOPIC_FILE.read_text(encoding="utf-8").strip() if TOPIC_FILE.is_file() else ""
    lines = [
        f" MOSP '{device_id}' is set up.",
        "",
        f"   IP address:       {addresses[0] if addresses else 'unknown'}",
        f"   Hostname:         {device_id}.local   (does not work in every network)",
    ]
    if topic:
        lines += [
            f"   IP notification:  https://ntfy.sh/{topic}",
            "",
            " WRITE DOWN THIS LINK. Open it in the browser or subscribe to it in",
            " the ntfy app: the Pi sends its IP address there after every boot",
            " and whenever it changes.",
        ]
    print("=" * 70 + "\n" + "\n".join(lines) + "\n" + "=" * 70, flush=True)


def ask_for_reboot() -> None:
    """Reboot after a confirmation if a step requires it."""
    if not REBOOT_FLAG.is_file():
        return
    log("a reboot is required to activate the changes:")
    for reason in REBOOT_FLAG.read_text(encoding="utf-8").splitlines():
        print(f"      - {reason}")
    if not sys.stdin.isatty():
        log("reboot later with:  sudo reboot")
        return
    try:
        answer = input(">>> Press Enter to reboot now (n + Enter: reboot later with 'sudo reboot'): ")
    except EOFError:
        answer = "n"
    if answer.strip().lower().startswith("n"):
        log("not rebooted. The controller starts after the next reboot: sudo reboot")
        return
    log("rebooting in 5 seconds, the connection will be closed.")
    # delayed, so this script and the SSH session can end normally
    run(["systemd-run", "--quiet", "--on-active=5", "--unit=mosp-reboot", "/bin/systemctl", "reboot"])


# --- main --------------------------------------------------------------------------------------


def device_id_from_hostname(hostname: str) -> str:
    """The device id: the hostname in lowercase (hostnames are not case sensitive).

    Raises:
        BootstrapError: if the hostname is not a valid device id
    """
    device_id = hostname.split(".")[0].lower()
    if not DEVICE_ID_PATTERN.match(device_id):
        raise BootstrapError(
            f"the hostname '{hostname}' is not a valid device id (e.g. mosp01: lowercase letters, digits, '-').\n"
            "    Flash the SD card again with the device id as hostname, or change it with: sudo raspi-config"
        )
    return device_id


def main(argv: list[str] | None = None) -> int:
    """Run the bootstrap; returns the exit code."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--branch", default="main", help="branch or tag of the repository (default: main)")
    parser.add_argument("--ntfy-topic", default="", help="ntfy.sh topic (default: keep the stored one or generate)")
    parser.add_argument("--user", default=os.environ.get("SUDO_USER", ""), help="user that runs the controller")
    parser.add_argument("--force", action="store_true", help="overwrite local changes of the repository")
    args = parser.parse_args(argv)

    try:
        if not is_root():
            raise BootstrapError("run this script with sudo: sudo python3 bootstrap.py")
        if sys.version_info < MIN_PYTHON:
            raise BootstrapError(
                f"Python {sys.version.split()[0]} is too old, the controller needs Python >= 3.13. "
                "Flash Raspberry Pi OS Lite (32-bit) based on Debian Trixie, not the Legacy (Bookworm) version"
            )
        if not BRANCH_PATTERN.match(args.branch):
            raise BootstrapError(f"invalid branch '{args.branch}'")
        if args.ntfy_topic and not TOPIC_PATTERN.match(args.ntfy_topic):
            raise BootstrapError(f"invalid ntfy topic '{args.ntfy_topic}' (letters, digits, '_', '-')")
        if not args.user or args.user == "root" or not output(["getent", "passwd", args.user]):
            raise BootstrapError("unknown user: run the script with sudo as the normal user (e.g. pi) or use --user")
        device_id = device_id_from_hostname(socket.gethostname())

        os_name = dict(re.findall(r'^(\w+)="?([^"\n]*)"?$', Path("/etc/os-release").read_text(), re.M))
        log(f"MOSP setup of '{device_id}' on {os_name.get('PRETTY_NAME', 'unknown OS')}, user {args.user}")
        os.chdir("/")

        if unit_running():
            log("the setup is already running, showing its log")
        else:
            wait_for_cloud_init()
            wait_for_network()
            wait_for_clock()
            install_git()
            update_repository(args.user, args.branch, args.force)
            start_setup(device_id, args.user, args.branch, args.ntfy_topic)

        if not follow_setup():
            raise BootstrapError(f"the setup failed, see the messages above. Log: sudo journalctl -u {UNIT}")
        show_summary(device_id)
        ask_for_reboot()
        return 0
    except BootstrapError as error:
        print(f">>> ERROR: {error}", flush=True)
        return 1
    except subprocess.CalledProcessError as error:
        print(f">>> ERROR: command failed (exit code {error.returncode}): {' '.join(map(str, error.cmd))}", flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
