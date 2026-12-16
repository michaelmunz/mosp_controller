"""Set up the Raspberry Pi of a MOSP from your PC (Windows, macOS, Linux).

Run it after flashing the SD card with the Raspberry Pi Imager and switching the Pi on:

    uv run provisioning/setup_pi.py 192.168.1.23        # IP address of the Pi (router / hotspot)
    uv run provisioning/setup_pi.py mosp01              # or hostname = device id, ".local" is added
                                                        # (only in networks that allow mDNS)

The script waits until the Pi answers via SSH (the first boot takes several minutes), connects with
"ssh -t", downloads provisioning/bootstrap.py of the repository on the Pi and starts it with sudo.
bootstrap.py sets up everything and shows the log. You are asked for the password of the user on
the Pi (from the Imager), maybe a second time by sudo.

Running it again updates the Pi to the current state of the repository. Only the standard library
is used, so "python3 provisioning/setup_pi.py ..." works as well. Needs the ssh command (OpenSSH,
included in Windows 10/11, macOS and Linux).
"""

from __future__ import annotations

import argparse
import ipaddress
import re
import shlex
import shutil
import subprocess
import sys
import time

RAW_URL = "https://raw.githubusercontent.com/michaelmunz/mosp_controller/{branch}/provisioning/bootstrap.py"
UNIT = "mosp-provision"  # systemd unit of the setup on the Pi, see bootstrap.py

TOPIC_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
BRANCH_PATTERN = re.compile(r"^[A-Za-z0-9._][A-Za-z0-9._/-]*$")

# options for every ssh call: accept the host key of a new Pi without asking, but never a changed one
SSH_OPTIONS = ["-o", "StrictHostKeyChecking=accept-new", "-o", "ServerAliveInterval=15"]

HINTS = {
    "resolve": (
        "The name '{host}' cannot be resolved.\n"
        "  - Names ending in .local (mDNS) are often blocked in university networks and do not work\n"
        "    in every network. Use the IP address of the Pi instead (router, hotspot, ntfy link).\n"
        "  - Is the hostname correct (= your device id) and is your PC in the same network?\n"
        "  - Linux: .local needs avahi and nss-mdns."
    ),
    "refused": (
        "The Pi answers, but refuses SSH connections.\n"
        "  - Was SSH enabled in the Raspberry Pi Imager? Otherwise flash the SD card again.\n"
        "  - The first boot may still be running: try again in a few minutes."
    ),
    "timeout": (
        "The Pi does not answer.\n"
        "  - Is the IP address correct (list of devices in the router or hotspot)?\n"
        "  - Is it switched on? The first boot takes several minutes.\n"
        "  - Are the WLAN name, password and country correct in the Imager? The Pi Zero W only\n"
        "    supports 2.4 GHz networks.\n"
        "  - Is your PC in the same network as the Pi?"
    ),
    "hostkey": (
        "The host key of '{host}' has changed. This is normal after flashing the SD card again.\n"
        "Remove the old key and run the script again:\n"
        "    ssh-keygen -R {host}"
    ),
    "other": "Unexpected answer of ssh:\n{output}",
}


def normalize_host(host: str) -> str:
    """Add ".local" to a plain hostname (mDNS); IP addresses and full names stay as they are."""
    try:
        ipaddress.ip_address(host)
        return host
    except ValueError:
        return host if "." in host else f"{host}.local"


def classify_ssh_output(returncode: int, output: str) -> str:
    """Classify the result of a test connection: "ok" if SSH answers, else a key of HINTS."""
    if returncode == 0 or "Permission denied" in output or "Too many authentication failures" in output:
        return "ok"  # the Pi answers, only the login failed without a password (BatchMode)
    if "REMOTE HOST IDENTIFICATION HAS CHANGED" in output or "Host key verification failed" in output:
        return "hostkey"
    if (
        "Could not resolve hostname" in output
        or "Name or service not known" in output
        or "nodename nor servname" in output
        or "No such host is known" in output
    ):
        return "resolve"
    if "Connection refused" in output:
        return "refused"
    if "timed out" in output or "No route to host" in output or "unreachable" in output:
        return "timeout"
    return "other"


def remote_command(branch: str, ntfy_topic: str, force: bool) -> str:
    """Shell command run on the Pi: download bootstrap.py, then start it with sudo.

    The file is saved first and then run (no "curl | sudo"). If the download fails, the clock is
    probably wrong (no real time clock, NTP blocked): wait for NTP or take the time from an HTTP
    Date header, then try again.
    """
    url = shlex.quote(RAW_URL.format(branch=branch))
    arguments = ["--branch", branch]
    if ntfy_topic:
        arguments += ["--ntfy-topic", ntfy_topic]
    if force:
        arguments.append("--force")
    synchronized = '[ "$(timedatectl show -p NTPSynchronized --value)" = yes ]'
    return "\n".join([
        "cd ~ || exit 1",
        "echo '>>> downloading bootstrap.py ...'",
        f"if ! curl -fsSL --retry 3 -o mosp-bootstrap.py {url}; then",
        "  echo '>>> download failed, waiting for the clock of the Pi (no real time clock) ...'",
        f"  for _ in $(seq 60); do {synchronized} && break; sleep 2; done",
        f"  {synchronized} || sudo date -s \"$(curl -sI --max-time 10 http://deb.debian.org/"
        " | tr -d '\\r' | sed -n 's/^[Dd]ate: //p')\" >/dev/null",
        f"  curl -fsSL --retry 3 -o mosp-bootstrap.py {url} || {{ echo '>>> ERROR: cannot download"
        " bootstrap.py. Is the Pi connected to the internet? Does the branch exist?'; exit 1; }",
        "fi",
        "command -v python3 >/dev/null || { sudo apt-get update && sudo apt-get install -y python3; } || exit 1",
        f"sudo python3 mosp-bootstrap.py {shlex.join(arguments)}",
    ])  # fmt: skip


def wait_for_ssh(target: str, host: str, timeout: float) -> None:
    """Wait until the Pi answers via SSH. Exits with a hint if it does not."""
    print(f"Waiting for {host} to answer via SSH (up to {timeout / 60:.0f} minutes, the first boot takes a while) ...")
    deadline = time.monotonic() + timeout
    while True:
        result = subprocess.run(
            ["ssh", *SSH_OPTIONS, "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", target, "true"],
            capture_output=True,
            text=True,
            errors="replace",
        )
        kind = classify_ssh_output(result.returncode, result.stdout + result.stderr)
        if kind == "ok":
            print(f"{host} answers.")
            return
        if kind == "hostkey" or time.monotonic() > deadline:
            print()
            print("ERROR: " + HINTS[kind].format(host=host, output=result.stderr.strip()))
            sys.exit(1)
        print(".", end="", flush=True)
        time.sleep(5)


def main(argv: list[str] | None = None) -> int:
    """Run the setup; returns the exit code."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "host", help="IP address of the Pi (e.g. 192.168.1.23), or hostname = device id (e.g. mosp01; .local is added)"
    )
    parser.add_argument("user", nargs="?", default="pi", help="user name from the Imager (default: pi)")
    parser.add_argument("--branch", default="main", help="branch or tag of the repository (default: main)")
    parser.add_argument("--ntfy-topic", default="", help="ntfy.sh topic of the IP notification (default: generated)")
    parser.add_argument("--force", action="store_true", help="overwrite local changes of the repository on the Pi")
    parser.add_argument("--wait", type=float, default=15, help="minutes to wait for the Pi (default: 15)")
    args = parser.parse_args(argv)

    if not BRANCH_PATTERN.match(args.branch):
        parser.error(f"invalid branch '{args.branch}'")
    if args.ntfy_topic and not TOPIC_PATTERN.match(args.ntfy_topic):
        parser.error(f"invalid ntfy topic '{args.ntfy_topic}' (letters, digits, '_', '-')")
    if not shutil.which("ssh"):
        print("ERROR: the ssh command was not found. Windows: Settings > System > Optional features >")
        print("add 'OpenSSH Client'. Linux: install openssh-client.")
        return 1

    host = normalize_host(args.host)
    target = f"{args.user}@{host}"
    wait_for_ssh(target, host, args.wait * 60)

    print()
    print(f"Connecting to {target}. Enter the password of '{args.user}' (from the Imager) when asked,")
    print("maybe a second time for sudo. The setup takes 15-30 minutes on the Pi Zero W.")
    print()
    returncode = subprocess.call(
        ["ssh", "-t", *SSH_OPTIONS, target, remote_command(args.branch, args.ntfy_topic, args.force)]
    )
    print()
    if returncode == 0:
        print("Done.")
    elif returncode == 255:
        print("The SSH connection was closed. If the setup was running, it continues on the Pi.")
        print(f"Watch it with:  ssh -t {target} sudo journalctl -fu {UNIT}")
        print("or run this script again: it shows the log of a running setup.")
    else:
        print(f"The setup failed (exit code {returncode}), see the messages above.")
        print("Fix the problem and run this script again; steps that are already done are skipped.")
    return returncode


if __name__ == "__main__":
    sys.exit(main())
