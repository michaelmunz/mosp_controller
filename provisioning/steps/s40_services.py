"""Services.

- mosquitto: enabled and restarted (reads the configuration of s30_config.py)
- mosp: the controller (run.sh) as systemd service, from templates/mosp.service. Replaces the unit
  of a manual installation with the same name. If a reboot is pending (serial interface changed),
  the service is only enabled and starts after the reboot.
- IP notification: files/mosp-notify-ip.sh as /usr/local/bin/mosp-notify-ip, run by cron at boot
  (after 30 s) and every minute; it sends a message only if the IP address changed.
"""

from pathlib import Path

from common import FILES_DIR, Context, install_file, install_template, log, reboot_required, run


def apply(ctx: Context) -> None:
    """Install, enable and (re)start the services."""
    run(["systemctl", "enable", "--quiet", "mosquitto"])
    run(["systemctl", "restart", "mosquitto"])
    log("mosquitto enabled and restarted")

    if install_template(ctx, "mosp.service", Path("/etc/systemd/system/mosp.service")):
        run(["systemctl", "daemon-reload"])
    run(["systemctl", "enable", "--quiet", "mosp"])
    if reboot_required():
        # the serial port is not ready before the reboot
        run(["systemctl", "stop", "mosp"], check=False)
        log("mosp enabled, starts after the reboot")
    else:
        run(["systemctl", "restart", "mosp"])
        log("mosp enabled and restarted")

    if not install_file(FILES_DIR / "mosp-notify-ip.sh", Path("/usr/local/bin/mosp-notify-ip"), 0o755):
        log("mosp-notify-ip is up to date")
    # files in /etc/cron.d must not contain a "." in their name, otherwise cron ignores them
    if not install_template(ctx, "mosp-notify-ip.cron", Path("/etc/cron.d/mosp-notify-ip")):
        log("cron entry for mosp-notify-ip is up to date")
    run(["systemctl", "enable", "--quiet", "--now", "cron"])
