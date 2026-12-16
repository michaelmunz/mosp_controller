"""Serial interface to the microcontroller (/dev/serial0, see [SERIAL] in cfg/config.ini).

- ``enable_uart=1`` and ``dtoverlay=disable-bt`` in config.txt: /dev/serial0 is the PL011 UART on
  GPIO 14/15 instead of the mini UART. The PL011 has a larger FIFO, its own clock and full error
  detection - fewer lost bytes on the busy single core Pi Zero. Bluetooth is off.
- no Linux console on the serial port (cmdline.txt), otherwise the kernel and a login prompt write
  to the microcontroller
- the user is in the group dialout (access to the serial port)

The boot files are edited directly instead of with raspi-config, so the step works the same on
Bookworm and Trixie. Changes of the boot files need a reboot (bootstrap.py asks for it).
"""

import re
from pathlib import Path

from common import Context, StepError, log, mark_reboot_required, replace_marked_block, run, service_exists

BEGIN_MARKER = "# --- BEGIN MOSP (provisioning/steps/s15_serial.py, do not edit) ---"
END_MARKER = "# --- END MOSP ---"
# "[all]": the settings must not be limited by a model filter like [pi4] above them.
# Settings at the end of config.txt win over earlier ones.
CONFIG_BLOCK = ["[all]", "enable_uart=1", "dtoverlay=disable-bt"]

SERIAL_CONSOLE = re.compile(r"\s*\bconsole=(serial0|serial1|ttyAMA0|ttyS0)(,\d+)?")


def boot_dir() -> Path:
    """Directory of config.txt and cmdline.txt: /boot/firmware since Bookworm, /boot before."""
    for directory in (Path("/boot/firmware"), Path("/boot")):
        if (directory / "config.txt").is_file() and (directory / "cmdline.txt").is_file():
            return directory
    raise StepError("config.txt / cmdline.txt not found in /boot/firmware or /boot")


def remove_serial_console(cmdline: str) -> str:
    """Remove e.g. "console=serial0,115200" from the kernel command line (one line)."""
    return SERIAL_CONSOLE.sub("", cmdline).strip()


def update_boot_file(path: Path, new_text: str, reason: str) -> None:
    """Write a boot file if it changed (with a backup of the original) and request a reboot."""
    old_text = path.read_text(encoding="utf-8")
    if new_text == old_text:
        return
    backup = path.with_name(path.name + ".mosp-backup")
    if not backup.exists():
        backup.write_text(old_text, encoding="utf-8")
    # the boot partition is FAT: write in place, no permissions
    path.write_text(new_text, encoding="utf-8")
    log(f"updated {path} (original: {backup.name})")
    mark_reboot_required(reason)


def apply(ctx: Context) -> None:
    """Enable the PL011 UART, remove the serial console, add the user to dialout."""
    directory = boot_dir()

    config_txt = directory / "config.txt"
    text = config_txt.read_text(encoding="utf-8")
    new_text = replace_marked_block(text, BEGIN_MARKER, END_MARKER, CONFIG_BLOCK)
    if new_text == text:
        log("config.txt: UART enabled (PL011, Bluetooth off)")
    update_boot_file(config_txt, new_text, "config.txt changed (UART, Bluetooth off)")

    cmdline_txt = directory / "cmdline.txt"
    cmdline = cmdline_txt.read_text(encoding="utf-8").strip()
    new_cmdline = remove_serial_console(cmdline)
    if new_cmdline == cmdline:
        log("cmdline.txt: no serial console")
    else:
        update_boot_file(cmdline_txt, new_cmdline + "\n", "serial console removed from cmdline.txt")

    # Bluetooth: hciuart would try to use the UART, which now belongs to the MOSP
    if service_exists("hciuart.service"):
        enabled = run(["systemctl", "is-enabled", "hciuart.service"], capture=True, check=False).stdout.strip()
        if enabled == "enabled":
            run(["systemctl", "disable", "--now", "hciuart.service"])
            log("hciuart (Bluetooth) disabled")

    groups = run(["id", "-nG", ctx.user], capture=True).stdout.split()
    if "dialout" in groups:
        log(f"{ctx.user} is in group dialout")
    else:
        run(["usermod", "-aG", "dialout", ctx.user])
        log(f"{ctx.user} added to group dialout")
