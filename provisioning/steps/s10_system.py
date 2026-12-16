"""System: time zone and the Debian packages the MOSP needs.

No "apt upgrade" on purpose: the MOSPs run with the packages of the image they were flashed with
(an upgrade takes very long on the Pi Zero W). The package lists are only updated if a package has
to be installed.
"""

from common import Context, log, package_installed, run

TIMEZONE = "Europe/Berlin"

PACKAGES = [
    "git",  # clone and update the repository
    "curl",  # IP notification (mosp-notify-ip)
    "python3-venv",  # virtual environment of the controller (setup_local.sh)
    "mosquitto",  # MQTT broker
    "cron",  # runs the IP notification
]

# wait for other apt runs (e.g. automatic updates after the first boot) instead of failing
APT_OPTIONS = ["-o", "DPkg::Lock::Timeout=900", "-o", "Acquire::Retries=3"]


def apply(ctx: Context) -> None:
    """Set the time zone and install the missing packages."""
    timezone = run(["timedatectl", "show", "-p", "Timezone", "--value"], capture=True).stdout.strip()
    if timezone != TIMEZONE:
        run(["timedatectl", "set-timezone", TIMEZONE])
        log(f"time zone set to {TIMEZONE}")
    else:
        log(f"time zone is {TIMEZONE}")

    missing = [package for package in PACKAGES if not package_installed(package)]
    if not missing:
        log(f"all packages installed: {' '.join(PACKAGES)}")
        return
    log(f"installing {' '.join(missing)} (this can take several minutes on the Pi Zero) ...")
    env = {"DEBIAN_FRONTEND": "noninteractive"}
    run(["apt-get", *APT_OPTIONS, "update"], env=env)
    run(["apt-get", *APT_OPTIONS, "install", "-y", *missing], env=env)
