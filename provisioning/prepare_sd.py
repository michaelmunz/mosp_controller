"""Prepare the SD card after flashing: IP notification via ntfy.sh from the first boot on.

Run it on your PC after the Raspberry Pi Imager has written the SD card, with the card inserted
again (its partition "bootfs" is shown as a drive):

    uv run provisioning/prepare_sd.py            # finds the partition "bootfs" itself
    uv run provisioning/prepare_sd.py E:         # or give it: Windows drive, macOS /Volumes/bootfs,
                                                 # Linux e.g. /media/<user>/bootfs

The script generates the ntfy topic and shows the link right away, so you can subscribe to it
before the Pi starts. It writes the file "vendor-data" to the partition: cloud-init runs it once on
the first boot (as it applies the settings of the Imager) and installs the IP notification
(/usr/local/bin/mosp-notify-ip, run every minute by cron). The setup (setup_pi.py) keeps the
topic, so the link stays the same.

The image is not changed and the files of the Imager (user-data, network-config) are only read:
the device id (hostname) and the user name are taken from user-data. Running the script again
keeps the topic of the vendor-data it wrote before. Only the standard library is used.
"""

from __future__ import annotations

import argparse
import re
import secrets
import string
import sys
from pathlib import Path

PROVISIONING_DIR = Path(__file__).resolve().parent
NOTIFY_SCRIPT = PROVISIONING_DIR / "files" / "mosp-notify-ip.sh"
CRON_TEMPLATE = PROVISIONING_DIR / "templates" / "mosp-notify-ip.cron"

VENDOR_DATA = "vendor-data"
MARKER = "# MOSP vendor-data, written by provisioning/prepare_sd.py"
HEREDOC_END = "MOSP_END_OF_FILE"

# same rules as on the Pi (bootstrap.py, steps/s30_config.py) and src/mosp_controller/platform_id.py
DEVICE_ID_PATTERN = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")
TOPIC_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
USER_PATTERN = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
TOPIC_PREFIX = "thu-mosp-"


class PrepareError(Exception):
    """A problem the student can fix; the message says what to do."""


def new_topic(device_id: str) -> str:
    """A new random ntfy topic "thu-mosp-<device id>-<random>" (at most 64 characters).

    Same as steps/s30_config.py: the random part makes the topic secret, the device id makes it
    readable. Long device ids are shortened.
    """
    return f"{TOPIC_PREFIX}{device_id[:42]}-{secrets.token_hex(6)}"


def yaml_value(user_data: str, key: str, indented: bool = False) -> str:
    """Read a simple scalar ("key: value" or 'key: "value"') from the user-data of the Imager."""
    indent = r"[ \t]+" if indented else ""
    match = re.search(rf"^{indent}{key}:[ \t]*\"?([^\"\n]*?)\"?[ \t]*$", user_data, re.MULTILINE)
    return match.group(1).strip() if match else ""


def read_imager_settings(user_data: str) -> tuple[str, str]:
    """Device id (= hostname) and user name from the user-data of the Imager."""
    hostname = yaml_value(user_data, "hostname")
    if not hostname:
        raise PrepareError(
            "no hostname in user-data. Write the SD card again with the Imager and enter the settings\n"
            "(hostname = device id, user pi, WLAN, SSH)."
        )
    device_id = hostname.lower()
    if not DEVICE_ID_PATTERN.match(device_id):
        raise PrepareError(
            f"the hostname '{hostname}' is not a valid device id: only lowercase letters, digits and '-'\n"
            "(not at the start or end) are allowed. Write the SD card again with the correct device id."
        )
    user_block = re.search(r"^user:[ \t]*\n((?:[ \t]+.*\n?)+)", user_data, re.MULTILINE)
    user = yaml_value(user_block.group(1), "name", indented=True) if user_block else ""
    user = user or "pi"
    if not USER_PATTERN.match(user):
        raise PrepareError(f"unexpected user name '{user}' in user-data")
    return device_id, user


def stored_topic(vendor_data: str) -> str:
    """The topic of a vendor-data written by this script before (empty if there is none)."""
    match = re.search(r"^TOPIC='([A-Za-z0-9_-]{1,64})'$", vendor_data, re.MULTILINE)
    return match.group(1) if match else ""


def render(template: str, values: dict[str, str]) -> str:
    """Replace @NAME@ placeholders (as common.render_template on the Pi)."""

    def replace(match: re.Match[str]) -> str:
        if match.group(1) not in values:
            raise PrepareError(f"unknown placeholder @{match.group(1)}@")
        return values[match.group(1)]

    return re.sub(r"@([A-Z][A-Z_]*)@", replace, template)


def vendor_data(topic: str, user: str, notify_script: str, cron: str) -> str:
    """The shell script cloud-init runs once on the first boot.

    It installs the same files as steps/s30_config.py and steps/s40_services.py, so the setup later
    finds them up to date. Without cron (not in every image), a systemd timer runs the notification
    every minute until the next reboot; the setup installs cron.
    """
    for text in (notify_script, cron):
        if HEREDOC_END in text:
            raise PrepareError(f"{HEREDOC_END} must not appear in the installed files")
    if not TOPIC_PATTERN.match(topic) or not USER_PATTERN.match(user):
        raise PrepareError("invalid topic or user name")
    return "\n".join([
        "#!/bin/bash",
        MARKER,
        "# cloud-init runs this script once, on the first boot (log: /var/log/cloud-init-output.log).",
        "# It installs the IP notification via ntfy.sh; the setup (setup_pi.py) keeps the topic.",
        f"TOPIC='{topic}'",
        f"USER_NAME='{user}'",
        "",
        "install -d -m 0755 /etc/mosp",
        '[ -s /etc/mosp/ntfy-topic ] || printf \'%s\\n\' "$TOPIC" > /etc/mosp/ntfy-topic',
        "chmod 0644 /etc/mosp/ntfy-topic",
        "",
        f"cat > /usr/local/bin/mosp-notify-ip <<'{HEREDOC_END}'",
        notify_script.rstrip("\n"),
        HEREDOC_END,
        "chmod 0755 /usr/local/bin/mosp-notify-ip",
        "",
        "if command -v cron >/dev/null && [ -d /etc/cron.d ]; then",
        f"  cat > /etc/cron.d/mosp-notify-ip <<'{HEREDOC_END}'",
        cron.rstrip("\n"),
        HEREDOC_END,
        "  chmod 0644 /etc/cron.d/mosp-notify-ip",
        "  echo 'MOSP: IP notification installed (cron)'",
        "else",
        "  systemd-run --unit=mosp-notify-ip-firstboot --uid=\"$USER_NAME\" --on-active=30s \\",
        "      --on-unit-active=60s /usr/local/bin/mosp-notify-ip",
        "  echo 'MOSP: IP notification started (no cron, until the next reboot)'",
        "fi",
        "",
    ])  # fmt: skip


def find_boot_partitions() -> list[Path]:
    """Mounted partitions that look like the boot partition of Raspberry Pi OS."""
    if sys.platform == "win32":
        candidates = [Path(f"{letter}:/") for letter in string.ascii_uppercase[2:]]
    else:
        candidates = [Path("/Volumes/bootfs"), Path("/media/bootfs")]
        for base in (Path("/media"), Path("/run/media"), Path("/mnt")):
            try:
                candidates += [p / "bootfs" for p in base.iterdir() if p.is_dir()]
            except OSError:
                pass
    found = []
    for path in candidates:
        try:
            if (path / "cmdline.txt").is_file() and (path / "config.txt").is_file():
                found.append(path)
        except OSError:  # e.g. a card reader without card
            pass
    return found


def boot_partition(given: str) -> Path:
    """The boot partition given on the command line, else the one found."""
    if given:
        path = Path(given + "/" if re.fullmatch(r"[A-Za-z]:", given) else given)
        if not (path / "cmdline.txt").is_file():
            raise PrepareError(f"{given} is not the partition 'bootfs' of a Raspberry Pi SD card (no cmdline.txt)")
        return path
    found = find_boot_partitions()
    if not found:
        raise PrepareError(
            "no SD card with the partition 'bootfs' found. Insert the card again after writing it\n"
            "(the Imager ejects it) and give the drive, e.g.: uv run provisioning/prepare_sd.py E:"
        )
    if len(found) > 1:
        names = ", ".join(str(p) for p in found)
        raise PrepareError(f"several SD cards found ({names}): give the drive as argument")
    return found[0]


def main(argv: list[str] | None = None) -> int:
    """Prepare the SD card; returns the exit code."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("drive", nargs="?", default="", help="partition 'bootfs' of the SD card (default: search)")
    parser.add_argument("--ntfy-topic", default="", help="ntfy.sh topic (default: keep the stored one or generate)")
    args = parser.parse_args(argv)
    if args.ntfy_topic and not TOPIC_PATTERN.match(args.ntfy_topic):
        parser.error(f"invalid ntfy topic '{args.ntfy_topic}' (letters, digits, '_', '-')")

    try:
        boot = boot_partition(args.drive)
        user_data_file = boot / "user-data"
        if not user_data_file.is_file():
            raise PrepareError(
                f"no user-data on {boot}: the settings of the Imager are missing (or it is not Raspberry Pi OS\n"
                "Trixie). Write the SD card again with the Imager and enter the settings."
            )
        device_id, user = read_imager_settings(user_data_file.read_text(encoding="utf-8", errors="replace"))

        target = boot / VENDOR_DATA
        existing = target.read_text(encoding="utf-8", errors="replace") if target.is_file() else ""
        if existing and MARKER not in existing:
            raise PrepareError(f"{target} exists and was not written by this script - not overwritten")
        topic = args.ntfy_topic or stored_topic(existing) or new_topic(device_id)

        notify_script = NOTIFY_SCRIPT.read_text(encoding="utf-8").replace("\r\n", "\n")
        cron = render(CRON_TEMPLATE.read_text(encoding="utf-8").replace("\r\n", "\n"), {"USER": user})
        target.write_bytes(vendor_data(topic, user, notify_script, cron).encode("utf-8"))
    except (PrepareError, OSError) as error:
        print(f"ERROR: {error}")
        return 1

    link = f"https://ntfy.sh/{topic}"
    print(f"SD card prepared for '{device_id}' (user {user}): {target}")
    print()
    print("=" * 70)
    print(f" IP notification:  {link}")
    print()
    print(" WRITE DOWN THIS LINK and open it in the browser or subscribe to it in the")
    print(" ntfy app. A few minutes after switching it on, the Pi sends 'Neue IP: ...'.")
    print(" Keep the link to yourself: everybody who knows it sees the IP address.")
    print("=" * 70)
    print()
    print("Next: eject the SD card safely, put it into the Raspberry Pi and switch it on.")
    print("Then: uv run provisioning/setup_pi.py <IP address>")
    return 0


if __name__ == "__main__":
    sys.exit(main())
